"""Bounded, deterministic report data preparation and document exports."""

from __future__ import annotations

import csv
import base64
import io
import math
import re
from xml.sax.saxutils import escape as xml_escape
import os
from datetime import datetime, timezone
from typing import Any

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    Image, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle,
    KeepTogether,
)

try:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.utils import get_column_letter
    from openpyxl.chart import BarChart, LineChart, AreaChart, PieChart, Reference
    from openpyxl.drawing.image import Image as XlsxImage
except ImportError:  # XLSX stays unavailable with a clear error if dependency is absent.
    Workbook = None


MAX_ROWS = 100_000
MAX_COLUMNS = 200
MAX_FILE_BYTES = 25 * 1024 * 1024
MAX_CELLS = 2_000_000
MAX_CHARTS = 20
THEMES = {
    "Corporate Light": ("#1E3A8A", "#0D9488", "#FFFFFF"),
    "Executive Dark": ("#0F172A", "#06B6D4", "#FFFFFF"),
    "BOC Banking": ("#CA8A04", "#171717", "#FFFFFF"),
    "Modern Analytics": ("#065F46", "#10B981", "#FFFFFF"),
    "Minimal Professional": ("#334155", "#64748B", "#FFFFFF"),
    "High Contrast": ("#000000", "#0072B2", "#FFFFFF"),
    "Custom Company Theme": ("#1E3A8A", "#0D9488", "#FFFFFF"),
}


def _json_scalar(value: Any) -> Any:
    if value is None or pd.isna(value):
        return None
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating, float)):
        number = float(value)
        return number if math.isfinite(number) else None
    if isinstance(value, (np.bool_,)):
        return bool(value)
    if isinstance(value, (pd.Timestamp, datetime)):
        return value.isoformat()
    return value if isinstance(value, (str, int, bool)) else str(value)


def _apply_filters(frame: pd.DataFrame, filters: list[dict[str, Any]]) -> pd.DataFrame:
    result = frame
    for condition in filters or []:
        field = condition.get("column") or condition.get("field")
        operator = condition.get("operator", "equals")
        value = condition.get("value")
        if field not in result.columns:
            raise ValueError(f"Filter field is unavailable: {field}")
        series = result[field]
        if operator in {"equals", "eq"}:
            if pd.api.types.is_bool_dtype(series):
                mask = series == (value if isinstance(value, bool) else str(value).casefold() == "true")
            else:
                mask = series.astype(str) == str(value)
        elif operator in {"not_equals", "ne"}:
            mask = series.astype(str) != str(value)
        elif operator == "in":
            mask = series.astype(str).isin([str(item) for item in value or []])
        elif operator == "contains":
            mask = series.astype(str).str.contains(str(value), case=False, regex=False, na=False)
        elif operator in {"greater_than", "gt", "gte", "less_than", "lt", "lte", "between"}:
            numeric = pd.to_numeric(series, errors="coerce")
            date_filter = isinstance(value, str) and re.match(r"^\d{4}-\d{2}-\d{2}", value)
            comparable = pd.to_datetime(series, errors="coerce") if date_filter else numeric
            target = pd.to_datetime(value) if date_filter else float(value)
            if operator in {"greater_than", "gt"}:
                mask = comparable > target
            elif operator == "gte":
                mask = comparable >= target
            elif operator in {"less_than", "lt"}:
                mask = comparable < target
            elif operator == "lte":
                mask = comparable <= target
            else:
                bounds = value if isinstance(value, list) else [condition.get("min"), condition.get("max")]
                if len(bounds) != 2:
                    raise ValueError("Between filters require two bounds")
                if all(isinstance(bound, str) and re.match(r"^\d{4}-\d{2}-\d{2}", bound) for bound in bounds):
                    dates = pd.to_datetime(series, errors="coerce")
                    mask = dates.between(pd.to_datetime(bounds[0]), pd.to_datetime(bounds[1]))
                else:
                    mask = numeric.between(float(bounds[0]), float(bounds[1]))
        elif operator in {"is_missing", "missing"}:
            mask = series.isna() | series.astype("string").str.strip().eq("").fillna(False)
        elif operator == "is_not_missing":
            mask = series.notna() & series.astype("string").str.strip().ne("").fillna(False)
        else:
            raise ValueError(f"Unsupported report filter operator: {operator}")
        result = result.loc[mask]
    return result


def report_snapshot(frame: pd.DataFrame, filters: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Materialize bounded report data once so every section shares one snapshot."""
    if len(frame) > MAX_ROWS or len(frame.columns) > MAX_COLUMNS or frame.size > MAX_CELLS:
        raise ValueError(f"Report generation is limited to {MAX_ROWS:,} rows, {MAX_COLUMNS} columns and {MAX_CELLS:,} cells")
    selected = _apply_filters(frame, filters or []).copy()
    numeric = selected.select_dtypes(include=["number"])
    summaries = []
    for name in numeric.columns[:100]:
        values = pd.to_numeric(numeric[name], errors="coerce").replace([np.inf, -np.inf], np.nan).dropna()
        if values.empty:
            continue
        summaries.append({
            "column": str(name), "count": int(values.size), "missing": int(selected[name].isna().sum()),
            "mean": _json_scalar(values.mean()), "median": _json_scalar(values.median()),
            "min": _json_scalar(values.min()), "max": _json_scalar(values.max()),
            "std": _json_scalar(values.std()), "unique": int(values.nunique()),
            "q1": _json_scalar(values.quantile(.25)), "q3": _json_scalar(values.quantile(.75)),
            "skewness": _json_scalar(values.skew()) if len(values) >= 3 else None,
        })
    categories = []
    for name in selected.columns:
        if name in numeric.columns:
            continue
        counts = selected[name].astype("string").fillna("(missing)").value_counts(dropna=False).head(20)
        categories.append({"column": str(name), "values": [{"value": str(key), "count": int(count)} for key, count in counts.items()]})
    correlations = []
    correlation_fields = list(numeric.columns[:20])
    if len(correlation_fields) > 1:
        correlation = selected[correlation_fields].corr(method="pearson", min_periods=3)
        for left_index, left in enumerate(correlation_fields):
            for right in correlation_fields[left_index + 1:]:
                value = correlation.loc[left, right]
                paired = int(selected[[left, right]].dropna().shape[0])
                if pd.notna(value): correlations.append({"left": str(left), "right": str(right), "correlation": _json_scalar(value), "observations": paired})
    dates = []
    for name in selected.columns:
        if pd.api.types.is_datetime64_any_dtype(selected[name]):
            values = selected[name].dropna()
            if len(values): dates.append({"column": str(name), "earliest": values.min().isoformat(), "latest": values.max().isoformat(), "valid_count": int(len(values))})
    quality = {
        "missing_cells": int(selected.isna().sum().sum()),
        "missing_percentage": _json_scalar(selected.isna().to_numpy().mean() * 100) if selected.size else 0.0,
        "duplicate_rows": int(selected.duplicated().sum()),
        "duplicate_percentage": _json_scalar(selected.duplicated().mean() * 100) if len(selected) else 0.0,
    }
    return {"frame": selected, "created_at": datetime.now(timezone.utc), "rows": int(len(selected)),
            "columns": int(len(selected.columns)), "numeric": summaries, "categories": categories,
            "correlations": correlations, "dates": dates, "quality": quality}


def generate_pdf(snapshot: dict[str, Any], config: dict[str, Any]) -> bytes:
    output = io.BytesIO()
    page_size = landscape(A4) if config.get("orientation") == "landscape" else A4
    primary, accent, surface = THEMES.get(config.get("theme", "Corporate Light"), THEMES["Corporate Light"])
    custom = config.get("custom_colors") or {}
    if config.get("theme") == "Custom Company Theme":
        primary = custom.get("primary", primary)
        accent = custom.get("accent", custom.get("secondary", accent))
        surface = custom.get("background", surface)
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(name="ReportTitle", parent=styles["Title"], textColor=colors.HexColor(primary), alignment=TA_CENTER, fontSize=24, leading=29))
    story = []
    company = config.get("company_name") or "Enterprise Analytics"
    if config.get("logo_data"):
        logo_payload = config["logo_data"].split(",", 1)[1]
        story.append(Image(io.BytesIO(base64.b64decode(logo_payload)), width=42*mm, height=21*mm, kind="proportional"))
    story.extend([Paragraph(_safe_paragraph(company), styles["Heading3"]), Spacer(1, 16), Paragraph(_safe_paragraph(config["title"]), styles["ReportTitle"])])
    if config.get("description"):
        story.append(Paragraph(_safe_paragraph(config["description"]), styles["BodyText"]))
    if config.get("business_purpose"):
        story.append(Paragraph(f"Purpose: {_safe_paragraph(config['business_purpose'])}", styles["BodyText"]))
    if config.get("audience"):
        story.append(Paragraph(f"Audience: {_safe_paragraph(config['audience'].replace('_', ' '))} · Detail: {_safe_paragraph(config.get('detail_level', 'standard'))}", styles["BodyText"]))
    if config.get("confidentiality"):
        story.append(Paragraph(_safe_paragraph(config["confidentiality"]), styles["Heading3"]))
    story.extend([Spacer(1, 10), Paragraph(f"Generated {snapshot['created_at'].strftime('%Y-%m-%d %H:%M UTC')} · {snapshot['rows']:,} records · {snapshot['columns']:,} fields", styles["BodyText"]), PageBreak()])
    components = config.get("components") or [{"id": "summary", "type": "statistics", "title": "Dataset Summary"}, {"id": "findings", "type": "findings", "title": "Key Findings"}, {"id": "quality", "type": "data_quality", "title": "Data Quality"}]
    frame: pd.DataFrame = snapshot["frame"]
    chart_count = 0
    for component in components:
        kind = component["type"]
        if kind == "page_break":
            story.append(PageBreak()); continue
        title = component.get("title") or kind.replace("_", " ").title()
        if kind in {"heading", "text"}:
            story.append(Paragraph(_safe_paragraph(title if kind == "heading" else component.get("text", "")), styles["Heading2"] if kind == "heading" else styles["BodyText"]))
            story.append(Spacer(1, 8)); continue
        if kind in {"statistics", "findings", "data_quality"}:
            story.append(Paragraph(_safe_paragraph(title), styles["Heading2"]))
            if kind == "statistics":
                data = [["Field", "Count", "Mean", "Median", "Q1", "Q3", "Minimum", "Maximum"]]
                data += [[item["column"], item["count"], item["mean"], item["median"], item["q1"], item["q3"], item["min"], item["max"]] for item in snapshot["numeric"]]
                if len(data) == 1: data.append(["No numeric fields available", "", "", "", "", "", "", ""])
            elif kind == "data_quality":
                data = [["Measure", "Value"], ["Rows", snapshot["rows"]], ["Columns", snapshot["columns"]], ["Missing cells", snapshot["quality"]["missing_cells"]], ["Missing cells (%)", round(snapshot["quality"]["missing_percentage"], 2)], ["Duplicate rows", snapshot["quality"]["duplicate_rows"]], ["Duplicate rows (%)", round(snapshot["quality"]["duplicate_percentage"], 2)]]
            else:
                data = [["Evidence-based summary"]]
                if snapshot["numeric"]:
                    top = max(snapshot["numeric"], key=lambda item: item["mean"])
                    data.append([f"{top['column']} has the highest mean among summarized numerical fields ({top['mean']}). This is descriptive evidence and does not establish business significance."])
                else:
                    data.append(["No numerical fields were available for this summary."])
            table = Table(data, repeatRows=1, hAlign="LEFT")
            table.setStyle(_table_style(primary, accent))
            story.append(KeepTogether([table, Spacer(1, 15)]))
            if kind == "statistics" and snapshot["categories"]:
                story.append(Paragraph("Category Frequencies (top 20 per field)", styles["Heading3"]))
                category_data = [["Field", "Category", "Count"]]
                category_data.extend([[item["column"], value["value"], value["count"]] for item in snapshot["categories"] for value in item["values"][:20]])
                category_table = Table(category_data, repeatRows=1, hAlign="LEFT")
                category_table.setStyle(_table_style(primary, accent, compact=True))
                story.append(category_table)
                for date_info in snapshot.get("dates", []):
                    story.append(Paragraph(_safe_paragraph(f"{date_info['column']} spans {date_info['earliest']} to {date_info['latest']} ({date_info['valid_count']:,} valid observations)."), styles["BodyText"]))
            if kind == "findings" and snapshot.get("correlations"):
                strongest = max(snapshot["correlations"], key=lambda item: abs(item["correlation"]))
                story.append(Paragraph(_safe_paragraph(f"The strongest absolute Pearson correlation among evaluated numerical field pairs is {strongest['correlation']:.3f} between {strongest['left']} and {strongest['right']} (n={strongest['observations']}). This is an association measure and does not establish causation."), styles["BodyText"]))
            story.append(Spacer(1, 15)); continue
        if kind in {"kpi", "table"}:
            fields = component.get("columns") or list(frame.columns[:12])
            invalid = [field for field in fields if field not in frame.columns]
            if invalid: raise ValueError(f"Report component {title} references unavailable fields: {', '.join(invalid)}")
            if kind == "kpi":
                metric = component.get("chart") or {}
                rows = metric.get("data", [])
                value = rows[0].get("value") if rows else None
                display_value = _safe_paragraph(value) if value is not None else "Not available — no finite metric value in this report scope"
                story.append(KeepTogether([Paragraph(_safe_paragraph(title), styles["Heading2"]), Paragraph(f"<font size='22' color='{primary}'><b>{display_value}</b></font>", styles["BodyText"]), Spacer(1, 14)]))
            else:
                story.append(Paragraph(_safe_paragraph(title), styles["Heading2"]))
                data = [fields] + [[_safe_cell(value) for value in row] for row in frame[fields].head(100).itertuples(index=False, name=None)]
                table = Table(data, repeatRows=1, hAlign="LEFT")
                table.setStyle(_table_style(primary, accent, compact=True))
                story.append(table)
            story.append(Spacer(1, 14)); continue
        if kind == "chart":
            chart_count += 1
            if chart_count > MAX_CHARTS: raise ValueError(f"Reports support at most {MAX_CHARTS} charts")
            # Backend visualization results are included as table data to preserve actual numbers and avoid DOM captures.
            chart = component.get("chart") or {}
            labels = chart.get("labels") or []
            series = chart.get("series") or []
            if chart.get("chart_type") in {"kpi", "gauge"}:
                rows = chart.get("data", [])
                value = rows[0].get("value") if rows else None
                if value is None:
                    story.append(KeepTogether([Paragraph(_safe_paragraph(title), styles["Heading2"]), Paragraph("Metric is not available for the current report scope.", styles["BodyText"]), Spacer(1, 14)])); continue
                story.append(KeepTogether([Paragraph(_safe_paragraph(title), styles["Heading2"]), Paragraph(f"<font size='22' color='{primary}'><b>{value}</b></font>", styles["BodyText"]), Spacer(1, 14)])); continue
            if not labels or not series:
                story.append(Paragraph(_safe_paragraph(title), styles["Heading2"]))
                story.append(Paragraph("This chart has no exportable data. Configure valid fields and regenerate the report.", styles["BodyText"]))
            else:
                if chart.get("chart_type") in {"table", "summary_table", "pivot_table"}:
                    story.append(Paragraph(_safe_paragraph(title), styles["Heading2"]))
                    columns = chart.get("columns", [])[:30]
                    rows = chart.get("data", [])[:101]
                    table_data = [[str(column) for column in columns]]
                    table_data.extend([[_safe_cell(row.get(column)) for column in columns] for row in rows])
                    chart_table = Table(table_data or [["No rows available"]], repeatRows=1, hAlign="LEFT")
                    chart_table.setStyle(_table_style(primary, accent, compact=True))
                    story.append(chart_table)
                    story.append(Spacer(1, 14))
                    continue
                image = _chart_image(chart, primary, accent, landscape(page_size)[0] / (72 * 1.3))
                if image is None:
                    raise ValueError(f"Chart component {title} could not be rendered from its validated data")
                story.append(KeepTogether([Paragraph(_safe_paragraph(title), styles["Heading2"]), Image(image, width=landscape(page_size)[0] - 34*mm, height=landscape(page_size)[0] / 2.2, kind="proportional"), Spacer(1, 14)]))
            story.append(Spacer(1, 14)); continue
        if kind == "methodology":
            story.append(Paragraph(_safe_paragraph(title), styles["Heading2"]))
            story.append(Paragraph("Statistics are calculated from the selected dataset view and report filters. Means and medians exclude non-finite numeric values. Category summaries are limited to the 20 most frequent values; tables are limited to 100 rows. Correlation is descriptive and does not establish causation. No business accuracy or causal interpretation is inferred.", styles["BodyText"]))
            story.append(Spacer(1, 14))
    doc = SimpleDocTemplate(output, pagesize=page_size, rightMargin=17*mm, leftMargin=17*mm, topMargin=20*mm, bottomMargin=18*mm, title=config["title"], author=config.get("author") or company)
    doc.build(story, onFirstPage=lambda canvas, doc: _pdf_footer(canvas, doc, company, accent, config["title"]), onLaterPages=lambda canvas, doc: _pdf_footer(canvas, doc, company, accent, config["title"]))
    data = output.getvalue()
    if not data.startswith(b"%PDF") or len(data) > MAX_FILE_BYTES:
        raise ValueError("Generated PDF failed validation or exceeds the 25 MiB limit")
    return data


def _table_style(primary: str, accent: str, compact: bool = False) -> TableStyle:
    return TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(primary)),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 7 if compact else 9),
        ("LEADING", (0, 0), (-1, -1), 9 if compact else 11),
        ("BACKGROUND", (0, 1), (-1, -1), colors.white),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F1F5F9")]),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor(accent)),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ])


def _chart_image(chart: dict[str, Any], primary: str, accent: str, width_inches: float):
    labels = chart.get("labels", [])[:100]
    series = chart.get("series", [])[:8]
    if not labels or not series:
        return None
    figure, axis = plt.subplots(figsize=(max(5, min(10, width_inches)), 3.7), dpi=140)
    chart_type = str(chart.get("chart_type", "bar"))
    palette = chart.get("palette") or [primary, accent, "#0891B2", "#7C3AED", "#EAB308", "#64748B"]
    series_colors = chart.get("series_colors") or {}
    category_colors = chart.get("category_colors") or {}
    colors_map = chart.get("colors") or {}
    positions = np.arange(len(labels))
    valid_series = []
    for index, item in enumerate(series):
        values = item.get("data", [])
        padded = [float(value) if value is not None and math.isfinite(float(value)) else np.nan for value in values[:len(labels)]]
        padded += [np.nan] * max(0, len(labels) - len(padded))
        name = str(item.get("name", f"Series {index + 1}"))
        color = chart.get("single_color") or series_colors.get(name) or colors_map.get(f"series:{name}") or colors_map.get(name) or palette[index % len(palette)]
        valid_series.append((name, np.asarray(padded), color))
    try:
        if chart_type in {"pie", "donut"}:
            values = np.nan_to_num(valid_series[0][1], nan=0.0)
            if (values < 0).any() or values.sum() <= 0:
                raise ValueError("composition chart values must be non-negative and total greater than zero")
            axis.pie(values, labels=labels, colors=[category_colors.get(str(label)) or colors_map.get(f"category:{label}") or colors_map.get(str(label)) or palette[i % len(palette)] for i, label in enumerate(labels)], autopct="%1.1f%%", startangle=90)
            if chart_type == "donut":
                axis.add_artist(plt.Circle((0, 0), 0.55, fc="white"))
        elif chart_type in {"scatter", "bubble"}:
            metadata = chart.get("metadata", {})
            x_field, y_field = metadata.get("x_field"), metadata.get("y_field")
            rows = chart.get("data", [])
            if not x_field or not y_field:
                raise ValueError("Scatter and bubble exports require validated X and Y fields")
            sizes = [max(12, float(row.get(metadata.get("size_field")) or 0)) for row in rows] if chart_type == "bubble" else 30
            axis.scatter([row.get(x_field) for row in rows], [row.get(y_field) for row in rows], s=sizes, alpha=.7, color=primary)
            axis.set_xlabel(chart.get("axes", {}).get("x_title") or x_field)
            axis.set_ylabel(chart.get("axes", {}).get("y_title") or y_field)
        elif chart_type == "box_plot":
            boxes = [{"label": str(row.get("category", "All")), "whislo": row["min"], "q1": row["q1"], "med": row["median"], "q3": row["q3"], "whishi": row["max"], "fliers": []} for row in chart.get("data", []) if all(row.get(key) is not None for key in ("min", "q1", "median", "q3", "max"))]
            if not boxes: raise ValueError("Box plot export has no complete five-number summaries")
            axis.bxp(boxes, showfliers=False, patch_artist=True, boxprops={"facecolor": accent, "alpha": .65})
            axis.set_ylabel(chart.get("axes", {}).get("y_title") or "Value")
        elif chart_type == "waterfall":
            rows = chart.get("data", [])
            starts = [float(row.get("start", 0) or 0) for row in rows]
            increases = [float(row.get("increase", 0) or 0) for row in rows]
            decreases = [float(row.get("decrease", 0) or 0) for row in rows]
            axis.bar(positions[:len(rows)], increases, bottom=starts, color="#059669", label="Increase")
            axis.bar(positions[:len(rows)], decreases, bottom=starts, color="#BE123C", label="Decrease")
            axis.set_xticks(positions[:len(rows)], labels[:len(rows)], rotation=35, ha="right")
            axis.legend(loc="best")
        elif chart_type == "treemap":
            weights = np.nan_to_num(valid_series[0][1], nan=0.0)
            if (weights < 0).any() or weights.sum() <= 0: raise ValueError("Treemap requires non-negative values with a positive total")
            left = 0.0
            for index, (label, weight) in enumerate(zip(labels, weights)):
                width = float(weight / weights.sum())
                tile_color = category_colors.get(str(label)) or colors_map.get(f"category:{label}") or palette[index % len(palette)]
                axis.add_patch(plt.Rectangle((left, 0), width, 1, facecolor=tile_color, edgecolor="white"))
                axis.text(left + width / 2, .5, str(label)[:18], ha="center", va="center", color="white", fontsize=8, wrap=True)
                left += width
            axis.set_xlim(0, 1); axis.set_ylim(0, 1); axis.axis("off")
        elif chart_type == "heatmap":
            matrix = np.full((len(labels), len(labels)), np.nan)
            label_index = {str(label): index for index, label in enumerate(labels)}
            lookup = {str(item.get("name")): item.get("data", []) for item in series}
            # Correlation heatmap results are emitted as x/y/value points.
            rows = chart.get("data", [])
            if rows and all("x" in row and "y" in row for row in rows):
                for row in rows:
                    if str(row["x"]) in label_index and str(row["y"]) in label_index:
                        matrix[label_index[str(row["y"])], label_index[str(row["x"])]] = float(row.get("value", 0))
            else:
                raise ValueError("Heatmap export requires correlation matrix cells")
            image = axis.imshow(matrix, cmap="coolwarm", vmin=-1, vmax=1, aspect="auto")
            axis.set_xticks(np.arange(len(labels)), labels, rotation=35, ha="right")
            axis.set_yticks(np.arange(len(labels)), labels)
            figure.colorbar(image, ax=axis, fraction=0.046, pad=0.04)
        elif chart_type in {"line", "area", "stacked_area", "combo", "dual_axis"}:
            second_axis = axis.twinx() if chart_type == "dual_axis" and len(valid_series) > 1 else axis
            for index, (name, values, color) in enumerate(valid_series):
                target = second_axis if chart_type == "dual_axis" and index == 1 else axis
                if chart_type in {"area", "stacked_area"}:
                    bottom = np.zeros(len(values))
                    if chart_type == "stacked_area":
                        for _, previous, _ in valid_series[:index]: bottom += np.nan_to_num(previous)
                    opacity = float(chart.get("settings", {}).get("area_opacity", .35))
                    target.fill_between(positions, bottom, bottom + values, alpha=max(0, min(1, opacity)), label=name, color=color)
                    target.plot(positions, bottom + values, color=color, linewidth=float(chart.get("settings", {}).get("line_width", 2)))
                elif chart_type == "combo" and index > 0:
                    target.bar(positions, values, alpha=.45, label=name, color=color)
                else:
                    target.plot(positions, values, marker="o", label=name, color=color, linewidth=float(chart.get("settings", {}).get("line_width", 2)))
            axis.set_xticks(positions, labels, rotation=35, ha="right")
            axis.legend(loc="best")
            if second_axis is not axis: second_axis.set_ylabel("Secondary measure")
        else:
            width = 0.8 / max(1, len(valid_series))
            for index, (name, values, color) in enumerate(valid_series):
                bar_colors = [category_colors.get(str(label)) or colors_map.get(f"category:{label}") or color for label in labels] if len(valid_series) == 1 else color
                if chart_type in {"stacked_bar", "stacked_bar_100"}:
                    bottom = np.zeros(len(values))
                    for _, previous, _ in valid_series[:index]: bottom += np.nan_to_num(previous)
                    axis.bar(positions, values, bottom=bottom, label=name, color=color)
                elif chart_type in {"horizontal_bar", "funnel"}:
                    axis.barh(positions, values, label=name, color=bar_colors)
                else:
                    axis.bar(positions - 0.4 + width * (index + 0.5), values, width=width, label=name, color=bar_colors)
            if chart_type in {"horizontal_bar", "funnel"}:
                axis.set_yticks(positions, labels); axis.invert_yaxis()
            else:
                axis.set_xticks(positions, labels, rotation=35, ha="right")
            if len(valid_series) > 1: axis.legend(loc="best")
        if chart_type not in {"pie", "donut"}:
            axis.set_ylabel(chart.get("axes", {}).get("y_title") or "Value")
            axis.set_xlabel(chart.get("axes", {}).get("x_title") or "")
            number_format = chart.get("format", {})
            if number_format.get("type") == "percent": axis.yaxis.set_major_formatter(lambda value, _: f"{value:g}%")
            elif number_format.get("type") == "currency" and number_format.get("currency") in {"LKR", "USD", "EUR"}:
                symbol = {"LKR": "LKR ", "USD": "$", "EUR": "€"}[number_format["currency"]]
                axis.yaxis.set_major_formatter(lambda value, _: f"{symbol}{value:,.0f}")
            axis.grid(axis="y", alpha=0.2)
        figure.tight_layout()
        buffer = io.BytesIO(); figure.savefig(buffer, format="png", bbox_inches="tight", facecolor="white"); buffer.seek(0)
        return buffer
    except Exception:
        return None
    finally:
        plt.close(figure)


def _safe_cell(value: Any) -> Any:
    if value is None or pd.isna(value): return ""
    if isinstance(value, (float, np.floating)) and not math.isfinite(float(value)): return ""
    return str(value)[:1000]


def _safe_paragraph(value: Any) -> str:
    return xml_escape(_safe_plain(value)[:12000])


def _safe_plain(value: Any) -> str:
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", str(value))


def _pdf_footer(canvas, doc, company: str, accent: str, report_title: str) -> None:
    canvas.saveState()
    canvas.setFillColor(colors.HexColor(accent)); canvas.setFont("Helvetica", 8)
    canvas.drawString(doc.leftMargin, doc.pagesize[1] - 11*mm, _safe_plain(report_title)[:120])
    canvas.setStrokeColor(colors.HexColor(accent)); canvas.setLineWidth(.4)
    canvas.line(doc.leftMargin, doc.pagesize[1] - 14*mm, doc.pagesize[0] - doc.rightMargin, doc.pagesize[1] - 14*mm)
    canvas.drawString(doc.leftMargin, 10*mm, company[:80])
    canvas.drawRightString(doc.pagesize[0] - doc.rightMargin, 10*mm, f"Page {doc.page}")
    canvas.restoreState()


def generate_xlsx(snapshot: dict[str, Any], config: dict[str, Any]) -> bytes:
    if Workbook is None: raise RuntimeError("XLSX export is unavailable because openpyxl is not installed")
    output = io.BytesIO(); workbook = Workbook(); overview = workbook.active; overview.title = "Report Overview"
    overview.append([config["title"]]); overview.append(["Company", config.get("company_name") or "Enterprise Analytics"]); overview.append(["Author", config.get("author") or ""]); overview.append(["Audience", config.get("audience", "business_analysts")]); overview.append(["Detail level", config.get("detail_level", "standard")]); overview.append(["Purpose", config.get("business_purpose") or ""]); overview.append(["Confidentiality", config.get("confidentiality") or ""]); overview.append(["Generated (UTC)", snapshot["created_at"].isoformat()]); overview.append(["Rows", snapshot["rows"]]); overview.append(["Columns", snapshot["columns"]]); overview.append(["Dataset view", config.get("dataset_view", "transformed")])
    _style_sheet(overview, config.get("theme", "Corporate Light"))
    if config.get("logo_data"):
        logo_payload = config["logo_data"].split(",", 1)[1]
        logo = XlsxImage(io.BytesIO(base64.b64decode(logo_payload)))
        logo.width = 190; logo.height = 70
        overview.add_image(logo, "D2")
    kpis = workbook.create_sheet("KPI Summary"); kpis.append(["Field", "Count", "Mean", "Median", "Minimum", "Maximum", "Standard deviation"])
    for item in snapshot["numeric"]: kpis.append([item["column"], item["count"], item["mean"], item["median"], item["min"], item["max"], item["std"]])
    _style_sheet(kpis, config.get("theme", "Corporate Light"))
    quality = workbook.create_sheet("Data Quality"); quality.append(["Measure", "Value"])
    for key, value in snapshot["quality"].items(): quality.append([key.replace("_", " ").title(), value])
    _style_sheet(quality, config.get("theme", "Corporate Light"))
    categories = workbook.create_sheet("Category Frequency"); categories.append(["Field", "Value", "Count"])
    for item in snapshot["categories"]:
        for value in item["values"]: categories.append([item["column"], value["value"], value["count"]])
    _style_sheet(categories, config.get("theme", "Corporate Light"))
    correlations = workbook.create_sheet("Correlation Analysis"); correlations.append(["Field A", "Field B", "Pearson r", "Pairwise observations", "Interpretation note"])
    for item in snapshot.get("correlations", []): correlations.append([item["left"], item["right"], item["correlation"], item["observations"], "Association only; correlation does not establish causation."])
    _style_sheet(correlations, config.get("theme", "Corporate Light"))
    chart_sheet = workbook.create_sheet("Chart Data")
    chart_count = 0
    for component in config.get("components", []):
        if component.get("type") not in {"chart", "kpi"}: continue
        chart = component.get("chart") or {}; data = chart.get("data", []); columns = chart.get("columns", [])
        if not data: continue
        chart_count += 1
        if chart_count > MAX_CHARTS: raise ValueError(f"Reports support at most {MAX_CHARTS} chart tables")
        chart_type = chart.get("chart_type")
        start = chart_sheet.max_row + 2 if chart_sheet.max_row else 1
        chart_sheet.cell(start, 1, component.get("title") or f"Chart {chart_count}")
        native_types = {"bar", "horizontal_bar", "grouped_bar", "stacked_bar", "stacked_bar_100", "line", "area", "pie", "donut"}
        if chart_type in native_types and chart.get("labels") and chart.get("series"):
            headers = ["Category"] + [item.get("name", f"Series {index + 1}") for index, item in enumerate(chart["series"])]
            for column_index, value in enumerate(headers, 1): chart_sheet.cell(start + 1, column_index, value)
            for row_index, label in enumerate(chart["labels"], start + 2):
                chart_sheet.cell(row_index, 1, _xlsx_cell(label))
                for column_index, series in enumerate(chart["series"], 2):
                    values = series.get("data", [])
                    chart_sheet.cell(row_index, column_index, _xlsx_cell(values[row_index - start - 2] if row_index - start - 2 < len(values) else None))
            data_ref = Reference(chart_sheet, min_col=2, max_col=len(headers), min_row=start + 1, max_row=start + 1 + len(chart["labels"]))
            category_ref = Reference(chart_sheet, min_col=1, min_row=start + 2, max_row=start + 1 + len(chart["labels"]))
            native = PieChart() if chart_type in {"pie", "donut"} else LineChart() if chart_type == "line" else AreaChart() if chart_type == "area" else BarChart()
            native.add_data(data_ref, titles_from_data=True); native.set_categories(category_ref); native.title = component.get("title") or chart_type.replace("_", " ").title()
            if chart_type == "donut": native.holeSize = 55
            if isinstance(native, BarChart):
                native.type = "bar" if chart_type == "horizontal_bar" else "col"
                if chart_type in {"stacked_bar", "stacked_bar_100"}: native.grouping = "percentStacked" if chart_type == "stacked_bar_100" else "stacked"
            chart_sheet.add_chart(native, f"G{start}")
        else:
            headers = columns or list(data[0].keys())
            for column_index, value in enumerate(headers, 1): chart_sheet.cell(start + 1, column_index, str(value))
            for row_index, row in enumerate(data, start + 2):
                for column_index, value in enumerate(headers, 1): chart_sheet.cell(row_index, column_index, _xlsx_cell(row.get(value)))
    _style_sheet(chart_sheet, config.get("theme", "Corporate Light"))
    details = workbook.create_sheet("Detailed Data"); details.append([str(column) for column in snapshot["frame"].columns])
    for row in snapshot["frame"].itertuples(index=False, name=None):
        details.append([_xlsx_cell(value) for value in row])
    details.freeze_panes = "A2"; details.auto_filter.ref = details.dimensions; _style_sheet(details, config.get("theme", "Corporate Light"))
    for name, sheet in (("Statistical Analysis", kpis), ("Detailed Data", details)):
        if sheet.max_row > 1: sheet.auto_filter.ref = sheet.dimensions
    workbook.save(output); data = output.getvalue()
    if len(data) > MAX_FILE_BYTES: raise ValueError("Generated workbook exceeds the 25 MiB limit")
    return data


def _xlsx_cell(value: Any) -> Any:
    if value is None or pd.isna(value): return None
    if isinstance(value, str):
        cleaned = value[:32000]
        return f"'{cleaned}" if cleaned.lstrip().startswith(("=", "+", "-", "@")) else cleaned
    if isinstance(value, (np.integer,)): return int(value)
    if isinstance(value, (np.floating, float)) and not math.isfinite(float(value)): return None
    if isinstance(value, (np.floating, np.bool_)): return value.item()
    if isinstance(value, pd.Timestamp): return value.to_pydatetime()
    return value


def _style_sheet(sheet, theme: str) -> None:
    primary, _, _ = THEMES.get(theme, THEMES["Corporate Light"])
    sheet.freeze_panes = "A2"
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor=primary.lstrip("#"))
        cell.alignment = Alignment(vertical="center")
    for column in sheet.columns:
        width = min(42, max(12, max((len(str(cell.value or "")) for cell in list(column)[:101]), default=12) + 2))
        sheet.column_dimensions[get_column_letter(column[0].column)].width = width


class ReportGenerator:
    """Compatibility facade for the previous file-based report helper."""

    @staticmethod
    def generate_csv_report(file_path: str, output_filename: str, filters=None) -> str:
        frame = pd.read_csv(file_path, low_memory=False)
        normalized = [item.model_dump() if hasattr(item, "model_dump") else item for item in (filters or [])]
        snapshot = report_snapshot(frame, normalized)
        target = os.path.abspath(output_filename)
        os.makedirs(os.path.dirname(target) or ".", exist_ok=True)
        with open(target, "wb") as output:
            output.write(generate_csv(snapshot, {"title": "Data Export"}))
        return target

    @staticmethod
    def generate_pdf_report(file_path: str, output_filename: str, title: str, chart_configs=None, filters=None) -> str:
        frame = pd.read_csv(file_path, low_memory=False)
        normalized = [item.model_dump() if hasattr(item, "model_dump") else item for item in (filters or [])]
        snapshot = report_snapshot(frame, normalized)
        components = [{"id": "summary", "type": "statistics", "title": "Dataset Summary"}, {"id": "quality", "type": "data_quality", "title": "Data Quality"}, {"id": "methodology", "type": "methodology", "title": "Methodology"}]
        target = os.path.abspath(output_filename)
        os.makedirs(os.path.dirname(target) or ".", exist_ok=True)
        with open(target, "wb") as output:
            output.write(generate_pdf(snapshot, {"title": title, "company_name": "Enterprise Analytics", "theme": "Corporate Light", "orientation": "portrait", "components": components}))
        return target


def generate_csv(snapshot: dict[str, Any], config: dict[str, Any]) -> bytes:
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    components = [item for item in config.get("components", []) if item.get("type") in {"table", "chart"}]
    if len(components) > 1:
        raise ValueError("CSV contains one table. Select a single table or chart component, or use Excel for multiple report tables.")
    if components and components[0].get("type") == "chart":
        chart = components[0].get("chart") or {}
        columns = chart.get("columns", [])
        rows = chart.get("data", [])
        if not columns:
            raise ValueError("The selected chart has no aggregated data to export")
        writer.writerow(columns)
        for row in rows:
            writer.writerow([_csv_cell(row.get(column), pd.Series([row.get(column)]).dtype) for column in columns])
    else:
        frame = snapshot["frame"]
        columns = components[0].get("columns") if components else None
        columns = columns or list(frame.columns)
        missing = [field for field in columns if field not in frame.columns]
        if missing: raise ValueError(f"CSV table references unavailable fields: {', '.join(missing)}")
        writer.writerow(columns)
        for row in frame[columns].itertuples(index=False, name=None):
            writer.writerow([_csv_cell(value, frame[columns].dtypes.iloc[index]) for index, value in enumerate(row)])
    data = output.getvalue().encode("utf-8-sig")
    if len(data) > MAX_FILE_BYTES: raise ValueError("Generated CSV exceeds the 25 MiB limit")
    return data


def _csv_cell(value: Any, dtype) -> Any:
    if value is None or pd.isna(value): return ""
    if pd.api.types.is_numeric_dtype(dtype): return _safe_cell(value)
    text = str(value)
    return f"'{text}" if text.lstrip().startswith(("=", "+", "-", "@")) else text
