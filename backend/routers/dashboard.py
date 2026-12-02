from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from typing import List
import json
import re

from models.db_models import User, Dashboard
from models.schemas import DashboardCreate, DashboardRecommendationRequest
from utils.auth import get_current_user
from database import get_db
from utils.dataset_manager import DatasetManager
from services.visualization_service import VisualizationService
from services.dashboard_recommender import DashboardRecommender
from services.data_profiler import DataProfiler

router = APIRouter(prefix="/dashboards", tags=["Dashboard"])
ALLOWED_DASHBOARD_THEMES = {"Corporate Light", "Executive Dark", "BOC Banking", "Modern Analytics", "Minimal Professional", "High Contrast", "Custom Company Theme"}


def _validate_dashboard_payload(payload: DashboardCreate):
    name = payload.name.strip()
    if not name or len(name) > 120:
        raise HTTPException(status_code=422, detail="Dashboard name must contain 1 to 120 characters")
    if len(payload.charts) > 100:
        raise HTTPException(status_code=422, detail="A dashboard may contain at most 100 components")
    try:
        serialized = json.dumps({"filters": payload.filters or {}, "charts": [chart.model_dump() for chart in payload.charts], "layout": payload.layout or {}}, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail="Dashboard configuration must contain finite JSON values") from exc
    if len(serialized.encode("utf-8")) > 262_144:
        raise HTTPException(status_code=413, detail="Dashboard configuration exceeds the 256 KiB limit")
    layout = payload.layout or {}
    if isinstance(layout, dict):
        grid = layout.get("grid", [])
        if not isinstance(grid, list) or len(grid) > 100:
            raise HTTPException(status_code=422, detail="Dashboard grid may contain at most 100 components")
        theme = layout.get("theme", {})
        if isinstance(theme, dict) and theme.get("name") and theme["name"] not in ALLOWED_DASHBOARD_THEMES:
            raise HTTPException(status_code=422, detail="Unsupported dashboard theme")
        custom = theme.get("custom", {}) if isinstance(theme, dict) else {}
        if isinstance(custom, dict):
            for key in ("accent", "secondary", "background", "surface", "text", "border"):
                color = custom.get(key)
                if color is not None and (not isinstance(color, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", color)):
                    raise HTTPException(status_code=422, detail=f"Custom theme {key} must be a valid HEX color")
            if custom.get("shadow") not in {None, "none", "soft", "medium"}:
                raise HTTPException(status_code=422, detail="Custom theme shadow must be none, soft, or medium")
            if custom.get("font_family") not in {None, "system", "Inter", "Arial", "Georgia"}:
                raise HTTPException(status_code=422, detail="Unsupported dashboard font family")
            palette = custom.get("chart_palette", [])
            if palette and (not isinstance(palette, list) or len(palette) > 12 or any(not isinstance(color, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", color) for color in palette)):
                raise HTTPException(status_code=422, detail="Custom chart colors must be up to 12 valid HEX colors")
    return name


@router.post("/recommendations/{dataset_id}")
def recommend_dashboard(dataset_id: str, request: DashboardRecommendationRequest,
                        current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    dataset = DatasetManager.verify_dataset_access(db, dataset_id, current_user)
    try:
        frame = VisualizationService.load_view(dataset, request.dataset_view)
        measures = json.loads(dataset.measures) if dataset.measures else []
        return DashboardRecommender.recommend(
            frame, dataset_id=dataset_id, dataset_view=request.dataset_view, industry=request.industry,
            industry_label=request.industry_label, purpose=request.purpose, objectives=request.objectives,
            audience=request.audience, audience_label=request.audience_label,
            detail=request.detail, layout=request.layout, theme=request.theme, measures=measures,
        )
    except DataProfiler.ProfileLimitExceeded as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Dataset file not found") from exc
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Could not generate dashboard recommendations: {exc}") from exc


@router.get("/{dashboard_id}/report-recommendations")
def report_recommendations(dashboard_id: str, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    dashboard = db.query(Dashboard).filter(Dashboard.id == dashboard_id, Dashboard.user_id == current_user.id).first()
    if not dashboard:
        raise HTTPException(status_code=404, detail="Dashboard not found")
    try:
        stored = json.loads(dashboard.layout) if dashboard.layout else {}
        return DashboardRecommender.report_recommendations({
            "id": str(dashboard.id), "charts": json.loads(dashboard.charts) if dashboard.charts else [], "layout": stored,
        })
    except (ValueError, TypeError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=422, detail="Dashboard configuration is invalid") from exc

@router.post("/", status_code=201)
def save_dashboard(
    dashboard_in: DashboardCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    try:
        DatasetManager.verify_dataset_access(db, dashboard_in.dataset_id, current_user)
        validated_name = _validate_dashboard_payload(dashboard_in)
        # Create new Dashboard instance
        new_dashboard = Dashboard(
            user_id=current_user.id,
            dataset_id=dashboard_in.dataset_id,
            name=validated_name,
            # Serialize JSON fields as they are defined as String columns in the model
            filters=json.dumps(dashboard_in.filters) if dashboard_in.filters else None,
            charts=json.dumps([c.dict() for c in dashboard_in.charts]) if dashboard_in.charts else None,
            layout=json.dumps(dashboard_in.layout) if dashboard_in.layout else None
        )
        
        db.add(new_dashboard)
        db.commit()
        db.refresh(new_dashboard)
        
        return {"dashboard_id": str(new_dashboard.id)}
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail=f"Database error: {str(e)}"
        )

@router.get("/")
def list_dashboards(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    dashboards = db.query(Dashboard).filter(Dashboard.user_id == current_user.id).order_by(Dashboard.created_at.desc()).all()
    
    # Return basic metadata for listing
    result = []
    for dashboard in dashboards:
        try:
            layout = json.loads(dashboard.layout) if dashboard.layout else {}
        except (TypeError, json.JSONDecodeError):
            layout = {}
        config = layout.get("dashboard_config", {}) if isinstance(layout, dict) else {}
        theme = layout.get("theme", {}) if isinstance(layout, dict) else {}
        result.append({
            "id": str(dashboard.id), "name": dashboard.name, "dataset_id": str(dashboard.dataset_id),
            "created_at": dashboard.created_at, "purpose": config.get("purpose", "custom_analytical"),
            "industry": config.get("industry", "general_business"),
            "theme": theme.get("name", "Corporate Light") if isinstance(theme, dict) else "Corporate Light",
        })
    return result

@router.put("/{dashboard_id}", status_code=200)
def update_dashboard(
    dashboard_id: str,
    dashboard_in: DashboardCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    dashboard = db.query(Dashboard).filter(
        Dashboard.id == dashboard_id,
        Dashboard.user_id == current_user.id
    ).first()
    
    if not dashboard:
        raise HTTPException(status_code=404, detail="Dashboard not found")
    DatasetManager.verify_dataset_access(db, dashboard_in.dataset_id, current_user)
    validated_name = _validate_dashboard_payload(dashboard_in)
        
    try:
        dashboard.name = validated_name
        dashboard.dataset_id = dashboard_in.dataset_id
        dashboard.filters = json.dumps(dashboard_in.filters) if dashboard_in.filters else None
        dashboard.charts = json.dumps([c.dict() for c in dashboard_in.charts]) if dashboard_in.charts else None
        dashboard.layout = json.dumps(dashboard_in.layout) if dashboard_in.layout else None
        
        db.commit()
        db.refresh(dashboard)
        return {"dashboard_id": str(dashboard.id), "message": "Updated successfully"}
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail=f"Database error: {str(e)}"
        )

@router.delete("/{dashboard_id}", status_code=204)
def delete_dashboard(
    dashboard_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    dashboard = db.query(Dashboard).filter(
        Dashboard.id == dashboard_id,
        Dashboard.user_id == current_user.id
    ).first()
    
    if not dashboard:
        raise HTTPException(status_code=404, detail="Dashboard not found")
        
    try:
        db.delete(dashboard)
        db.commit()
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail=f"Database error: {str(e)}"
        )
    return None


@router.post("/{dashboard_id}/duplicate", status_code=201)
def duplicate_dashboard(dashboard_id: str, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    source = db.query(Dashboard).filter(Dashboard.id == dashboard_id, Dashboard.user_id == current_user.id).first()
    if not source:
        raise HTTPException(status_code=404, detail="Dashboard not found")
    copy = Dashboard(user_id=current_user.id, dataset_id=source.dataset_id, name=f"{source.name} (copy)", filters=source.filters, charts=source.charts, layout=source.layout)
    try:
        db.add(copy)
        db.commit()
        db.refresh(copy)
        return {"dashboard_id": str(copy.id), "name": copy.name}
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=500, detail="Dashboard could not be duplicated") from exc

@router.get("/{dashboard_id}")
def get_dashboard(
    dashboard_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    dashboard = db.query(Dashboard).filter(
        Dashboard.id == dashboard_id,
        Dashboard.user_id == current_user.id
    ).first()
    
    if not dashboard:
        raise HTTPException(status_code=404, detail="Dashboard not found")
        
    # Prepare response with parsed JSON
    return {
        "id": str(dashboard.id),
        "dataset_id": str(dashboard.dataset_id),
        "name": dashboard.name,
        "filters": json.loads(dashboard.filters) if dashboard.filters else {},
        "charts": json.loads(dashboard.charts) if dashboard.charts else [],
        "layout": json.loads(dashboard.layout) if dashboard.layout else {},
        "created_at": dashboard.created_at
    }
