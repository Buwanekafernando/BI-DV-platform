"""Authorized report recommendation, preview, generation and history APIs."""

from __future__ import annotations

import json
import os
import re
import uuid
import base64
import binascii
from pathlib import Path

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import FileResponse, Response
from sqlalchemy.orm import Session
from sqlalchemy import or_

from config import settings
from database import get_db
from models.db_models import Dashboard, Dataset, Report, User
from models.schemas import ReportGenerateRequest
from services.data_profiler import DataProfiler
from services.report_generator import generate_csv, generate_pdf, generate_xlsx, report_snapshot
from services.visualization_service import VisualizationError, VisualizationService
from utils.auth import get_current_user
from utils.dataset_manager import DatasetManager

router = APIRouter(prefix="/reports", tags=["Reports"])
ALLOWED_THEMES = {"Corporate Light", "Executive Dark", "BOC Banking", "Modern Analytics", "Minimal Professional", "High Contrast", "Custom Company Theme"}
ALLOWED_COMPONENTS = {"heading", "text", "kpi", "chart", "table", "statistics", "findings", "page_break", "methodology", "data_quality"}
REPORT_TEMPLATES = [
    ("executive_summary", "Executive Summary Report"), ("financial_performance", "Financial Performance Report"),
    ("sales_performance", "Sales Performance Report"), ("customer_analytics", "Customer Analytics Report"),
    ("operational_performance", "Operational Performance Report"), ("risk_analysis", "Risk Analysis Report"),
    ("hr_analytics", "HR Analytics Report"), ("inventory_analysis", "Inventory Analysis Report"),
    ("data_quality", "Data Quality Report"), ("comparative_analysis", "Comparative Analysis Report"),
    ("trend_analysis", "Trend Analysis Report"), ("detailed_analytical", "Detailed Analytical Report"),
    ("custom_business", "Custom Business Report"),
]
FORMAT_MIME = {"pdf": "application/pdf", "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "csv": "text/csv; charset=utf-8"}


def _source(db: Session, user: User, request: ReportGenerateRequest):
    if request.source_type == "dashboard":
        if not request.dashboard_id:
            raise HTTPException(422, "dashboard_id is required for a dashboard report")
        dashboard = db.query(Dashboard).filter(Dashboard.id == request.dashboard_id, Dashboard.user_id == user.id).first()
        if dashboard is None:
            raise HTTPException(404, "Dashboard not found")
        dataset = DatasetManager.verify_dataset_access(db, str(dashboard.dataset_id), user)
        try:
            charts = json.loads(dashboard.charts) if dashboard.charts else []
            dashboard_filters = json.loads(dashboard.filters) if dashboard.filters else {}
            layout = json.loads(dashboard.layout) if dashboard.layout else {}
        except (TypeError, json.JSONDecodeError) as exc:
            raise HTTPException(422, "Saved dashboard configuration is invalid") from exc
        return dataset, dashboard, charts, dashboard_filters, layout
    if not request.dataset_id:
        raise HTTPException(422, "dataset_id is required for a dataset report")
    return DatasetManager.verify_dataset_access(db, request.dataset_id, user), None, [], {}, {}


def _combine_filters(filters: list[dict], dashboard_filters: dict) -> list[dict]:
    result = list(filters or [])
    if isinstance(dashboard_filters, list):
        result.extend(item for item in dashboard_filters if isinstance(item, dict) and item.get("enabled", True))
    elif isinstance(dashboard_filters, dict):
        result.extend(item for item in dashboard_filters.get("filters", []) if isinstance(item, dict) and item.get("enabled", True))
        for field, value in dashboard_filters.items():
            if field == "filters" or str(field).startswith("slicer:") or not isinstance(value, dict) or "value" not in value:
                continue
            operator = {"eq": "eq", "ne": "ne", "gt": "gt", "lt": "lt", "gte": "gte", "lte": "lte"}.get(value.get("operator"), value.get("operator", "eq"))
            result.append({"column": field, "operator": operator, "value": value.get("value")})
    return result


def _scoped_chart_filters(filters: list[dict], dashboard_filters: dict, chart_id: str) -> list[dict]:
    result = list(filters)
    if not isinstance(dashboard_filters, dict):
        return result
    for key, selection in dashboard_filters.items():
        if not str(key).startswith("slicer:") or not isinstance(selection, dict):
            continue
        scope = selection.get("apply_scope", "all")
        applies = scope != "selected" or chart_id in (selection.get("apply_to") or [])
        if applies and selection.get("column"):
            operator = {"eq": "eq", "ne": "ne", "gt": "gt", "lt": "lt", "gte": "gte", "lte": "lte", "between": "between", "in": "in", "contains": "contains"}.get(selection.get("operator"), "eq")
            result.append({"column": selection["column"], "operator": operator, "value": selection.get("value")})
    return result


def _load_snapshot(dataset: Dataset, request: ReportGenerateRequest, filters: list[dict]):
    try:
        frame = VisualizationService.load_view(dataset, request.dataset_view)
        period = request.reporting_period or {}
        start, end = period.get("start"), period.get("end")
        if start or end:
            if not request.date_field or request.date_field not in frame.columns:
                raise ValueError("Select an available date field before applying a reporting period")
            parsed = pd.to_datetime(frame[request.date_field], errors="coerce")
            valid = parsed.dropna()
            if valid.empty:
                raise ValueError("The selected reporting date field has no valid dates in this dataset view")
            if start and end and pd.to_datetime(start) > pd.to_datetime(end):
                raise ValueError("Reporting period start must be on or before the end date")
            filters.append({"column": request.date_field, "operator": "between", "value": [start or valid.min().strftime("%Y-%m-%d"), end or valid.max().strftime("%Y-%m-%d")]})
        snapshot = report_snapshot(frame, filters)
        if request.date_field:
            scoped = pd.to_datetime(snapshot["frame"][request.date_field], errors="coerce").dropna()
            if len(scoped):
                snapshot.setdefault("dates", []).append({"column": request.date_field, "earliest": scoped.min().isoformat(), "latest": scoped.max().isoformat(), "valid_count": int(len(scoped))})
        return snapshot
    except (VisualizationError, ValueError, FileNotFoundError, DataProfiler.ProfileLimitExceeded) as exc:
        raise HTTPException(422, f"Report data could not be prepared: {exc}") from exc


def _validate_request(request: ReportGenerateRequest):
    if request.report_type not in {kind for kind, _ in REPORT_TEMPLATES}:
        raise HTTPException(422, "Unsupported report type")
    if request.theme not in ALLOWED_THEMES:
        raise HTTPException(422, "Unsupported report theme")
    if len(request.components) > 60:
        raise HTTPException(422, "A report may contain at most 60 components")
    if len(json.dumps(request.model_dump(mode="json"), allow_nan=False).encode("utf-8")) > 1_048_576:
        raise HTTPException(413, "Report configuration exceeds 1 MiB")
    if request.custom_colors:
        if len(request.custom_colors) > 5 or any(key not in {"primary", "secondary", "background", "text", "accent"} or not re.fullmatch(r"#[0-9a-fA-F]{6}", value) for key, value in request.custom_colors.items()):
            raise HTTPException(422, "Custom report colors must use supported color keys and six-digit HEX values")
    if request.logo_data:
        match = re.fullmatch(r"data:image/(png|jpeg);base64,([A-Za-z0-9+/=]+)", request.logo_data)
        if not match:
            raise HTTPException(422, "Company logos must be uploaded as PNG or JPEG image data")
        try:
            raw = base64.b64decode(match.group(2), validate=True)
            if len(raw) > 512 * 1024:
                raise ValueError("logo too large")
            from PIL import Image as PillowImage
            import io
            with PillowImage.open(io.BytesIO(raw)) as image:
                if image.format not in {"PNG", "JPEG"} or image.width > 3000 or image.height > 1500:
                    raise ValueError("unsupported logo dimensions")
                image.verify()
        except (ValueError, binascii.Error, OSError, ImportError) as exc:
            raise HTTPException(422, "Company logo is invalid, too large, or has unsupported dimensions") from exc
    for component in request.components:
        if component.type not in ALLOWED_COMPONENTS:
            raise HTTPException(422, f"Unsupported report component type: {component.type}")
        if component.type in {"chart", "kpi"} and not component.chart:
            raise HTTPException(422, f"{component.type.title()} component {component.id} has no metric or chart configuration")


def _chart_table_data(dataset: Dataset, request: ReportGenerateRequest, components: list, filters: list[dict], dashboard_filters: dict | None = None, source_frame: pd.DataFrame | None = None):
    charts = []
    measures = json.loads(dataset.measures) if dataset.measures else []
    for component in components:
        if component.type not in {"chart", "kpi"}:
            continue
        config = dict(component.chart or {})
        chart_view = config.get("dataset_view", request.dataset_view)
        if chart_view != request.dataset_view:
            raise HTTPException(422, f"Chart component {component.title or component.id} uses a different dataset view; resolve it before generation")
        existing = config.get("filters") or []
        chart_id = str(config.get("component_id") or config.get("id") or component.id.removeprefix("dashboard-"))
        config["filters"] = existing + _scoped_chart_filters([], dashboard_filters or {}, chart_id)
        try:
            frame = source_frame if source_frame is not None else VisualizationService.load_view(dataset, chart_view)
            result = VisualizationService.build(frame, config, measures=measures)
        except (VisualizationError, ValueError, FileNotFoundError) as exc:
            raise HTTPException(422, f"Chart component {component.title or component.id} could not be generated: {exc}") from exc
        if result.get("warnings"):
            failures = [warning for warning in result["warnings"] if "No rows" not in warning]
            if failures:
                raise HTTPException(422, f"Chart component {component.title or component.id}: {failures[0]}")
        data = result.get("data", [])
        label_field = next((name for name in ("label", "category", "bin", "x") if data and name in data[0]), None)
        if label_field is None and data:
            label_field = next((name for name in result.get("columns", []) if name in data[0]), None)
        labels = [row.get(label_field, str(index)) for index, row in enumerate(data)] if label_field else [str(index) for index in range(len(data))]
        if result.get("chart_type") == "heatmap":
            labels = list(dict.fromkeys(str(row.get("x")) for row in data))
        series_names = []
        for row in data:
            for key in row:
                if key != label_field and key not in {"y", "min", "max", "q1", "q3", "median"} and key not in series_names:
                    series_names.append(key)
        if not series_names:
            value_key = next((name for name in ("value", "count", "frequency") if data and name in data[0]), None)
            if value_key is None:
                value_key = next((name for name in result.get("columns", []) if data and name in data[0] and name != label_field), "value")
            series_names = [value_key]
        series = [{"name": str(name), "data": [_json_num(row.get(name)) for row in data]} for name in series_names]
        charts.append({"id": component.id, "title": component.title or config.get("title") or config.get("chart_type", "Chart"), "chart_type": result.get("chart_type"), "columns": result.get("columns", []), "data": data, "metadata": result.get("metadata", {}), "labels": labels, "series": series, "colors": config.get("colors", {}), "category_colors": config.get("category_colors", {}), "series_colors": config.get("series_colors", {}), "single_color": config.get("single_color"), "palette": config.get("custom_palette", []), "axes": config.get("axes", {}), "format": config.get("format", {}), "settings": config.get("settings", {}), "legend": config.get("legend", {})})
    return charts


def _json_num(value):
    try:
        number = float(value)
        return number if pd.notna(number) and abs(number) != float("inf") else None
    except (TypeError, ValueError):
        return None


def _filename(title: str, report_id: str, fmt: str):
    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", title).strip("-._")[:60] or "report"
    return f"{slug}-{report_id}.{fmt}"


@router.get("/recommendations/dataset/{dataset_id}")
def recommend_dataset_reports(dataset_id: str, view: str = "transformed", current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    dataset = DatasetManager.verify_dataset_access(db, dataset_id, current_user)
    if view not in {"original", "transformed"}:
        raise HTTPException(422, "Dataset view must be original or transformed")
    try:
        frame = VisualizationService.load_view(dataset, view)
        profile = DataProfiler.profile_dataframe(frame, category_limit=12)
        has_dates = bool(profile.get("date_columns"))
        has_numeric = bool(profile.get("numeric_columns"))
        recommendations = [
            {"id": "executive_summary", "report_type": "executive_summary", "title": f"{dataset.name} — Executive Summary", "purpose": "Concise dataset overview for management.", "audience": "Senior management", "rationale": "Every authorized dataset supports a bounded record and data-quality overview.", "sections": ["overview", "statistics", "data_quality", "methodology"], "evidence": {"rows": int(len(frame)), "columns": int(len(frame.columns)), "dataset_view": view}, "available_information": ["Dataset size", "Data quality indicators", *(["Numerical summaries"] if has_numeric else []), *(["Date fields"] if has_dates else [])], "missing_information": [], "warnings": ["Business meaning and accuracy are not inferred from column names."]},
            {"id": "detailed_analysis", "report_type": "detailed_analytical", "title": f"{dataset.name} — Detailed Analysis", "purpose": "Descriptive statistical and category analysis.", "audience": "Business analysts", "rationale": "Uses detected numeric and categorical fields from this dataset.", "sections": ["overview", "statistics", "findings", "data_quality", "methodology"], "evidence": {"numeric_fields": len(profile.get("numeric_columns", [])), "categorical_fields": len(profile.get("categorical_columns", [])), "date_fields": len(profile.get("date_columns", []))}, "available_information": ["Descriptive statistics", "Category frequencies", "Data quality"], "missing_information": [], "warnings": ["Summaries are descriptive; correlations do not establish causality."]},
        ]
        if has_dates:
            recommendations.append({"id": "trend_analysis", "report_type": "trend_analysis", "title": f"{dataset.name} — Trend Analysis", "purpose": "Summarize observations ordered by available date fields.", "audience": "Business analysts", "rationale": "At least one date-like field is available for explicit time analysis.", "sections": ["overview", "charts", "statistics", "methodology"], "evidence": {"date_fields": profile["date_columns"]}, "available_information": ["Date coverage", "Time-series charts can be selected in the editor"], "missing_information": [], "warnings": ["No forecast or causal explanation is generated."]})
        available_templates = [{"report_type": kind, "title": label, "requires_user_confirmation": kind in {"financial_performance", "sales_performance", "risk_analysis", "hr_analytics", "inventory_analysis"}, "limitations": ["Domain-specific calculations require user-confirmed field mappings and business semantics."] if kind in {"financial_performance", "sales_performance", "risk_analysis", "hr_analytics", "inventory_analysis"} else []} for kind, label in REPORT_TEMPLATES]
        return {"version": 1, "dataset_id": dataset_id, "dataset_view": view, "score_kind": "rule_based_suitability_not_probability", "recommendations": recommendations, "available_templates": available_templates}
    except (ValueError, FileNotFoundError, DataProfiler.ProfileLimitExceeded) as exc:
        raise HTTPException(422, f"Could not recommend reports: {exc}") from exc


@router.get("/recommendations/dashboard/{dashboard_id}")
def recommend_dashboard_reports(dashboard_id: str, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    dashboard = db.query(Dashboard).filter(Dashboard.id == dashboard_id, Dashboard.user_id == current_user.id).first()
    if dashboard is None:
        raise HTTPException(404, "Dashboard not found")
    dataset = DatasetManager.verify_dataset_access(db, str(dashboard.dataset_id), current_user)
    try:
        charts = json.loads(dashboard.charts) if dashboard.charts else []
        layout = json.loads(dashboard.layout) if dashboard.layout else {}
        purpose = (layout.get("dashboard_config") or {}).get("purpose", "custom_analytical")
        industry = (layout.get("dashboard_config") or {}).get("industry", "general_business")
        view = next((item.get("dataset_view") for item in charts if item.get("dataset_view") in {"original", "transformed"}), "transformed")
        frame = VisualizationService.load_view(dataset, view)
        profile = DataProfiler.profile_dataframe(frame, category_limit=12)
        component_types = [str(item.get("component_type", item.get("chart_type", "chart"))) for item in charts]
        sections = ["overview"]
        if any(kind in {"kpi", "chart"} for kind in component_types): sections.append("dashboard_visuals")
        if profile.get("numeric_columns"): sections.append("statistics")
        sections.extend(["data_quality", "methodology"])
        recommendations = [
            {"id": "dashboard_executive", "report_type": "executive_summary", "title": f"{dashboard.name} — Executive Summary", "purpose": f"A concise briefing based on the saved {purpose.replace('_', ' ')} dashboard.", "audience": "Senior management", "rationale": "Uses the authorized dashboard configuration, its dataset and available summary evidence.", "sections": sections, "dashboard_evidence": {"dashboard_id": str(dashboard.id), "industry": industry, "purpose": purpose, "components": len(charts), "component_types": component_types, "dataset_view": view}, "available_information": ["Dashboard components", "Dataset statistics", "Data quality indicators"], "missing_information": ["Business targets are not configured unless supplied in the dashboard."], "warnings": ["Calculated values are regenerated from the current source data at report generation time."]},
            {"id": "dashboard_detailed", "report_type": "detailed_analytical", "title": f"{dashboard.name} — Detailed Analysis", "purpose": "Detailed descriptive analysis supporting the dashboard.", "audience": "Business analysts", "rationale": "Combines selected dashboard visuals with statistics from its selected dataset view.", "sections": ["overview", "dashboard_visuals", "statistics", "findings", "data_quality", "methodology"], "dashboard_evidence": {"dashboard_id": str(dashboard.id), "charts": len([item for item in charts if item.get("component_type") in {"chart", "kpi"}]), "numeric_fields": len(profile.get("numeric_columns", [])), "date_fields": len(profile.get("date_columns", []))}, "available_information": ["Dashboard chart configurations", "Descriptive statistics", "Quality indicators"], "missing_information": [], "warnings": ["The report uses one explicit dataset view; charts configured for another view must be resolved."]},
        ]
        if profile.get("date_columns"):
            recommendations.append({"id": "dashboard_trend", "report_type": "trend_analysis", "title": f"{dashboard.name} — Trend Analysis", "purpose": "Explore temporal patterns using available date fields.", "audience": "Business analysts", "rationale": "Profiled dataset includes date-like fields.", "sections": ["overview", "dashboard_visuals", "statistics", "methodology"], "dashboard_evidence": {"date_fields": profile["date_columns"], "dataset_view": view}, "available_information": ["Date fields", "Saved dashboard visuals"], "missing_information": [], "warnings": ["No forecast or causal explanation is generated."]})
        available_templates = [{"report_type": kind, "title": label, "requires_user_confirmation": kind in {"financial_performance", "sales_performance", "risk_analysis", "hr_analytics", "inventory_analysis"}, "limitations": ["Domain-specific calculations require user-confirmed field mappings and business semantics."] if kind in {"financial_performance", "sales_performance", "risk_analysis", "hr_analytics", "inventory_analysis"} else []} for kind, label in REPORT_TEMPLATES]
        return {"version": 1, "dashboard_id": str(dashboard.id), "dataset_id": str(dataset.id), "dataset_view": view, "score_kind": "rule_based_suitability_not_probability", "recommendations": recommendations, "available_templates": available_templates}
    except (ValueError, TypeError, json.JSONDecodeError, FileNotFoundError, DataProfiler.ProfileLimitExceeded) as exc:
        raise HTTPException(422, "Dashboard report recommendations could not be prepared") from exc


@router.post("/preview")
def preview_report(request: ReportGenerateRequest, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _validate_request(request)
    dataset, dashboard, charts, dashboard_filters, layout = _source(db, current_user, request)
    filters = _combine_filters(request.filters, dashboard_filters if request.source_type == "dashboard" and request.include_dashboard_filters else {})
    snapshot = _load_snapshot(dataset, request, filters)
    chart_components = request.components
    chart_data = _chart_table_data(dataset, request, chart_components, filters, dashboard_filters if request.source_type == "dashboard" and request.include_dashboard_filters else {}, snapshot["frame"])
    return {"version": 1, "title": request.title, "source": {"type": request.source_type, "dataset_id": str(dataset.id), "dataset_name": dataset.name, "dashboard_id": str(dashboard.id) if dashboard else None, "dataset_view": request.dataset_view}, "generated_at": snapshot["created_at"].isoformat(), "summary": {key: value for key, value in snapshot.items() if key != "frame"}, "chart_data": chart_data, "warnings": ["Report preview uses one bounded in-memory data snapshot. Details are calculated at generation time."]}


@router.post("/generate", status_code=201)
def generate_report(request: ReportGenerateRequest, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _validate_request(request)
    dataset, dashboard, _, dashboard_filters, _ = _source(db, current_user, request)
    filters = _combine_filters(request.filters, dashboard_filters if request.source_type == "dashboard" and request.include_dashboard_filters else {})
    snapshot = _load_snapshot(dataset, request, filters)
    charts = _chart_table_data(dataset, request, request.components, filters, dashboard_filters if request.source_type == "dashboard" and request.include_dashboard_filters else {}, snapshot["frame"])
    config = request.model_dump(mode="json")
    for component in config.get("components", []):
        if component.get("type") in {"chart", "kpi"}:
            match = next((item for item in charts if item["id"] == component["id"]), None)
            component["chart"] = match or {}
    try:
        if request.format == "pdf":
            content = generate_pdf(snapshot, config)
        elif request.format == "xlsx":
            content = generate_xlsx(snapshot, config)
        else:
            content = generate_csv(snapshot, config)
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(422, str(exc)) from exc
    report_id = str(uuid.uuid4())
    filename = _filename(request.title, report_id, request.format)
    report_dir = Path(settings.REPORT_DIR).resolve()
    report_dir.mkdir(parents=True, exist_ok=True)
    path = (report_dir / filename).resolve()
    if path.parent != report_dir:
        raise HTTPException(422, "Unsafe report filename")
    if request.source_type != "dashboard" or dashboard is None:
        # Dataset-only reports can be downloaded directly; the existing reports table
        # requires a dashboard_id, so there is no schema-safe durable history link.
        from urllib.parse import quote
        return Response(content=content, media_type=FORMAT_MIME[request.format], headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}", "X-Report-History": "not-persisted-schema-limitation"})
    try:
        path.write_bytes(content)
        report = Report(id=report_id, dashboard_id=str(dashboard.id), report_type=request.format, file_path=str(path))
        db.add(report)
        db.commit()
        db.refresh(report)
    except Exception as exc:
        db.rollback()
        path.unlink(missing_ok=True)
        raise HTTPException(500, "Report generation failed; no report record was retained") from exc
    return {"report_id": report_id, "title": request.title, "format": request.format, "created_at": report.created_at, "download_url": f"/reports/{report_id}/download", "bytes": len(content), "source": {"dataset_id": str(dataset.id), "dashboard_id": str(dashboard.id), "dataset_view": request.dataset_view}}


@router.get("/")
def list_reports(current_user: User = Depends(get_current_user), db: Session = Depends(get_db), q: str | None = Query(default=None, max_length=120)):
    query = db.query(Report).join(Dashboard).filter(Dashboard.user_id == current_user.id)
    if q:
        query = query.filter(or_(Report.report_type.ilike(f"%{q}%"), Report.file_path.ilike(f"%{q}%")))
    reports = query.order_by(Report.created_at.desc()).limit(200).all()
    return [{"report_id": str(item.id), "dashboard_id": str(item.dashboard_id), "name": Path(item.file_path).stem.removesuffix(f"-{item.id}"), "report_type": item.report_type, "created_at": item.created_at, "download_url": f"/reports/{item.id}/download"} for item in reports]


@router.get("/{report_id}/download")
def download_report(report_id: str, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    report = db.query(Report).join(Dashboard).filter(Report.id == report_id, Dashboard.user_id == current_user.id).first()
    if report is None:
        raise HTTPException(404, "Report not found")
    root = Path(settings.REPORT_DIR).resolve()
    path = Path(report.file_path).resolve()
    if path.parent != root or not path.is_file():
        raise HTTPException(404, "Report file not found")
    suffix = path.suffix.lower().lstrip(".")
    return FileResponse(path, filename=path.name, media_type=FORMAT_MIME.get(suffix, "application/octet-stream"))


@router.delete("/{report_id}", status_code=204)
def delete_report(report_id: str, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    report = db.query(Report).join(Dashboard).filter(Report.id == report_id, Dashboard.user_id == current_user.id).first()
    if report is None:
        raise HTTPException(404, "Report not found")
    root = Path(settings.REPORT_DIR).resolve()
    path = Path(report.file_path).resolve()
    if path.parent == root:
        path.unlink(missing_ok=True)
    db.delete(report); db.commit()
    return Response(status_code=204)


@router.post("/{dashboard_id}/pdf", status_code=201)
def legacy_generate_pdf(dashboard_id: str, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Backward-compatible endpoint using a structured default report."""
    dashboard = db.query(Dashboard).filter(Dashboard.id == dashboard_id, Dashboard.user_id == current_user.id).first()
    if dashboard is None:
        raise HTTPException(404, "Dashboard not found")
    payload = ReportGenerateRequest(title=dashboard.name, format="pdf", source_type="dashboard", dashboard_id=dashboard_id,
                                    dataset_id=str(dashboard.dataset_id), components=[{"id": "overview", "type": "statistics"}, {"id": "quality", "type": "data_quality"}, {"id": "methodology", "type": "methodology"}])
    return generate_report(payload, current_user, db)
