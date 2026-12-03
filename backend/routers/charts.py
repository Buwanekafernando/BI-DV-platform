from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session
from database import get_db
from models.db_models import User
from models.schemas import ChartRequest, ChartResponse, VisualizationRequest
from utils.auth import get_current_user
from utils.dataset_manager import DatasetManager
from services.chart_formatter import ChartFormatter
from services.visualization_service import VisualizationError, VisualizationService
from services.chart_recommender import ChartRecommender
from services.data_profiler import DataProfiler

router = APIRouter(prefix="/charts", tags=["Charts"])


@router.get("/capabilities")
async def get_chart_capabilities():
    """Return the field roles and data-path capabilities used by chart editors."""
    return {"version": 1, "chart_types": VisualizationService.CHART_CAPABILITIES}


@router.get("/{dataset_id}/recommendations")
async def get_chart_recommendations(
    dataset_id: str,
    objective: str | None = None,
    objectives: list[str] | None = Query(default=None),
    selected_columns: list[str] | None = Query(default=None),
    view: str = "transformed",
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    dataset = DatasetManager.verify_dataset_access(db, dataset_id, current_user)
    try:
        frame = VisualizationService.load_view(dataset, view)
        import json
        measures = json.loads(dataset.measures) if dataset.measures else []
        return ChartRecommender.recommend(frame, objective=objective, objectives=objectives,
                                          selected_columns=selected_columns, measures=measures, dataset_view=view)
    except DataProfiler.ProfileLimitExceeded as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Dataset file not found") from exc
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Could not generate chart recommendations: {exc}") from exc


@router.post("/{dataset_id}/data")
async def get_visualization_data(
    dataset_id: str,
    request: VisualizationRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    dataset = DatasetManager.verify_dataset_access(db, dataset_id, current_user)
    try:
        frame = VisualizationService.load_view(dataset, request.dataset_view)
        config = request.model_dump(exclude={"dataset_view", "version"})
        import json
        measures = json.loads(dataset.measures) if dataset.measures else []
        result = VisualizationService.build(frame, config, measures=measures)
        result["metadata"]["dataset_view"] = request.dataset_view
        result["metadata"]["configuration_version"] = request.version
        return result
    except VisualizationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except DataProfiler.ProfileLimitExceeded as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Dataset file not found") from exc
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Could not generate chart data: {exc}") from exc

@router.post("/{dataset_id}/bar", response_model=ChartResponse)
async def get_bar_chart(
    dataset_id: str,
    request: ChartRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get bar chart data"""
    dataset = DatasetManager.verify_dataset_access(db, dataset_id, current_user)
    
    try:
        chart_data = ChartFormatter.prepare_bar_chart(dataset.file_path, request)
        return chart_data
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error generating bar chart: {str(e)}"
        )

@router.post("/{dataset_id}/line", response_model=ChartResponse)
async def get_line_chart(
    dataset_id: str,
    request: ChartRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get line chart data"""
    dataset = DatasetManager.verify_dataset_access(db, dataset_id, current_user)
    
    try:
        chart_data = ChartFormatter.prepare_line_chart(dataset.file_path, request)
        return chart_data
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error generating line chart: {str(e)}"
        )

@router.post("/{dataset_id}/pie", response_model=ChartResponse)
async def get_pie_chart(
    dataset_id: str,
    request: ChartRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get pie chart data"""
    dataset = DatasetManager.verify_dataset_access(db, dataset_id, current_user)
    
    try:
        chart_data = ChartFormatter.prepare_pie_chart(dataset.file_path, request)
        return chart_data
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error generating pie chart: {str(e)}"
        )

@router.post("/{dataset_id}/scatter", response_model=ChartResponse)
async def get_scatter_chart(
    dataset_id: str,
    request: ChartRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get scatter plot data"""
    dataset = DatasetManager.verify_dataset_access(db, dataset_id, current_user)
    
    try:
        chart_data = ChartFormatter.prepare_scatter_chart(dataset.file_path, request)
        return chart_data
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error generating scatter plot: {str(e)}"
        )

@router.post("/{dataset_id}/heatmap", response_model=ChartResponse)
async def get_heatmap(
    dataset_id: str,
    request: ChartRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get correlation heatmap data"""
    dataset = DatasetManager.verify_dataset_access(db, dataset_id, current_user)
    
    try:
        chart_data = ChartFormatter.prepare_heatmap(dataset.file_path, request)
        return chart_data
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error generating heatmap: {str(e)}"
        )
