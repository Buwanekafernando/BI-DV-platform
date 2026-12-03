"""Backward-compatible dashboard PDF download routed through report generation."""

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from database import get_db
from models.db_models import Report, User
from models.schemas import ReportGenerateRequest
from routers.reports import generate_report
from services.dashboard_service import get_dashboard
from utils.auth import get_current_user

router = APIRouter(prefix="/export")


@router.get("/dashboard/{dashboard_id}/pdf")
def export_dashboard_pdf(
    dashboard_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    dashboard = get_dashboard(dashboard_id, user)
    if not dashboard:
        raise HTTPException(404, "Dashboard not found")
    charts = dashboard.get("charts") or []
    components = [
        {"id": "summary", "type": "statistics", "title": "Dashboard Data Summary"},
        {"id": "quality", "type": "data_quality", "title": "Data Quality"},
    ]
    for index, item in enumerate(charts):
        component_type = item.get("component_type")
        if component_type in {"text", "filter"}:
            if component_type == "text":
                components.append({"id": str(item.get("component_id") or item.get("id") or f"text-{index}"), "type": "text", "title": item.get("title"), "text": item.get("text_content", "")})
            continue
        if len([part for part in components if part["type"] in {"chart", "kpi"}]) >= 20:
            raise HTTPException(422, "Legacy dashboard PDF export supports at most 20 visual components; use the Report Builder to select report contents")
        kind = "kpi" if component_type == "kpi" or item.get("chart_type") == "kpi" else "chart"
        components.append({"id": str(item.get("component_id") or item.get("id") or f"visual-{index}"), "type": kind, "title": item.get("title"), "chart": item})
    dataset_id = str(dashboard["dataset_id"])
    views = {item.get("chart", {}).get("dataset_view") for item in components if item.get("type") in {"chart", "kpi"}}
    if len(views) > 1:
        raise HTTPException(422, "Dashboard charts use mixed dataset views; resolve them in the Report Builder before export")
    view = next(iter(views), "transformed") or "transformed"
    request = ReportGenerateRequest(
        title=dashboard.get("name") or "Dashboard Report",
        source_type="dashboard", dashboard_id=dashboard_id, dataset_id=dataset_id,
        dataset_view=view, format="pdf", theme=(dashboard.get("layout") or {}).get("theme", {}).get("name", "Corporate Light"),
        components=components,
    )
    generated = generate_report(request, user, db)
    report = db.query(Report).filter(Report.id == generated["report_id"], Report.dashboard_id == dashboard_id).first()
    if report is None or not Path(report.file_path).is_file():
        raise HTTPException(500, "Generated report file is unavailable")
    return FileResponse(report.file_path, filename=Path(report.file_path).name, media_type="application/pdf")
