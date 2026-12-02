import csv
import json
import os
import uuid
from io import StringIO
from pathlib import Path
from typing import List, Literal, Optional

import pandas as pd
from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile, status
from sqlalchemy.orm import Session
from database import get_db


from models.db_models import User, Dataset
from models.schemas import DatasetUploadResponse, DatasetMetadata, DataProfileResponse
from utils.auth import get_current_user
from utils.dataset_manager import DatasetManager
from utils.validators import validate_csv_file
from config import settings
from services.data_profiler import DataProfiler
from services.transformation_service import TransformationService

router = APIRouter(prefix="/datasets", tags=["Datasets"])

@router.post("/upload/", response_model=DatasetUploadResponse, status_code=status.HTTP_201_CREATED)
async def upload_dataset(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Upload a CSV dataset"""
    original_filename = Path(file.filename or "").name
    if not original_filename.lower().endswith(".csv"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only CSV files are allowed"
        )

    # Generate unique dataset ID
    dataset_id = str(uuid.uuid4())
    file_path = os.path.join(settings.UPLOAD_DIR, f"{dataset_id}.csv")

    # Enforce the configured limit while streaming so oversized requests are
    # rejected before they can consume unbounded disk space.
    bytes_written = 0
    max_size = settings.MAX_UPLOAD_SIZE
    try:
        with open(file_path, "xb") as destination:
            while chunk := await file.read(1024 * 1024):
                bytes_written += len(chunk)
                if bytes_written > max_size:
                    raise HTTPException(
                        status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                        detail=f"File size exceeds the {max_size // (1024 * 1024)}MB limit"
                    )
                destination.write(chunk)

        validate_csv_file(file_path, max_size)

        dataset = Dataset(
            id=dataset_id,
            user_id=str(current_user.id),
            name=original_filename,
            file_path=file_path,
            schema_json=None  # Will be updated during profiling
        )

        db.add(dataset)
        db.commit()
        db.refresh(dataset)
    except HTTPException:
        db.rollback()
        if os.path.exists(file_path):
            os.remove(file_path)
        raise
    except Exception as e:
        db.rollback()
        if os.path.exists(file_path):
            os.remove(file_path)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Unable to save dataset: {str(e)}"
        )

    return DatasetUploadResponse(
        dataset_id=dataset_id,
        name=original_filename,
        message="File uploaded successfully"
    )

@router.get("/", response_model=List[DatasetMetadata])
async def list_datasets(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """List all datasets for current user"""
    datasets = DatasetManager.get_user_datasets(db, current_user.id)
    return datasets

@router.get("/{dataset_id}", response_model=DatasetMetadata)
async def get_dataset(
    dataset_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get dataset metadata"""
    dataset = DatasetManager.verify_dataset_access(db, dataset_id, current_user)
    return dataset

@router.get("/{dataset_id}/profile", response_model=DataProfileResponse)
async def profile_dataset(
    dataset_id: str,
    view: Literal["original", "transformed"] = Query("original"),
    bins: int = Query(20, ge=5, le=50),
    category_limit: int = Query(10, ge=1, le=50),
    column_offset: int = Query(0, ge=0),
    column_limit: int = Query(100, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Profile an owned dataset, optionally applying its saved transformations in memory."""
    dataset = DatasetManager.verify_dataset_access(db, dataset_id, current_user)
    try:
        if not os.path.exists(dataset.file_path):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Dataset file not found on disk"
            )
        transformations = _saved_transformations(dataset) if view == "transformed" else None
        profile = DataProfiler.profile_dataset(
            dataset.file_path,
            bins=bins,
            category_limit=category_limit,
            column_offset=column_offset,
            column_limit=column_limit,
            transformations=transformations,
        )
        profile["dataset_id"] = dataset_id
        profile["view"] = view
        return profile
    except DataProfiler.ProfileLimitExceeded as e:
        raise HTTPException(status_code=413, detail=str(e))
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error profiling dataset: {str(e)}"
        )


@router.get("/{dataset_id}/profile/correlations")
async def profile_correlations(
    dataset_id: str,
    method: Literal["pearson", "spearman", "both"] = Query("both"),
    view: Literal["original", "transformed"] = Query("original"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return bounded correlation matrices for numeric columns."""
    dataset = DatasetManager.verify_dataset_access(db, dataset_id, current_user)
    try:
        df = _load_profile_dataframe(dataset, view)
        result = DataProfiler.correlation_analysis(df, method=method)
        result["dataset_id"] = dataset_id
        result["view"] = view
        return result
    except HTTPException:
        raise
    except DataProfiler.ProfileLimitExceeded as e:
        raise HTTPException(status_code=413, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error calculating correlations: {str(e)}")


@router.get("/{dataset_id}/profile/comparison")
async def compare_profile_views(
    dataset_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Compare read-only quality summaries before and after saved transformations."""
    dataset = DatasetManager.verify_dataset_access(db, dataset_id, current_user)
    try:
        original = _load_profile_dataframe(dataset, "original")
        transformed = original.copy()
        transformations = _saved_transformations(dataset)
        if transformations:
            transformed = TransformationService.apply_transformations(transformed, transformations)
        before = DataProfiler.profile_dataframe(original, column_limit=None)
        after = DataProfiler.profile_dataframe(transformed, column_limit=None)
        before_columns = {column["name"]: column for column in before["columns"]}
        after_columns = {column["name"]: column for column in after["columns"]}
        shared_names = before_columns.keys() & after_columns.keys()
        return {
            "dataset_id": dataset_id,
            "has_saved_transformations": bool(transformations),
            "transformation_count": len(transformations),
            "before": _comparison_snapshot(before),
            "after": _comparison_snapshot(after),
            "changes": {
                "quality_score_delta": _numeric_delta(after["data_quality"]["score"], before["data_quality"]["score"]),
                "row_delta": after["total_rows"] - before["total_rows"],
                "column_delta": after["total_columns"] - before["total_columns"],
                "missing_value_delta": after["missing_value_count"] - before["missing_value_count"],
                "duplicate_row_delta": after["duplicate_row_count"] - before["duplicate_row_count"],
                "added_columns": sorted(after_columns.keys() - before_columns.keys()),
                "removed_columns": sorted(before_columns.keys() - after_columns.keys()),
                "column_missing_changes": [
                    {
                        "column": name,
                        "before": before_columns[name]["missing_count"],
                        "after": after_columns[name]["missing_count"],
                        "delta": after_columns[name]["missing_count"] - before_columns[name]["missing_count"],
                    }
                    for name in sorted(shared_names)
                    if before_columns[name]["missing_count"] != after_columns[name]["missing_count"]
                ],
            },
            "note": "The before view uses the uploaded source. The after view applies only saved transformations in memory; the source file is unchanged.",
        }
    except HTTPException:
        raise
    except DataProfiler.ProfileLimitExceeded as e:
        raise HTTPException(status_code=413, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error comparing profile views: {str(e)}")


@router.get("/{dataset_id}/preview")
async def preview_dataset_rows(
    dataset_id: str,
    view: Literal["original", "transformed"] = Query("original"),
    limit: int = Query(50, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return a bounded preview for the profiling workspace."""
    dataset = DatasetManager.verify_dataset_access(db, dataset_id, current_user)
    try:
        df = _load_profile_dataframe(dataset, view)
        preview = json.loads(df.head(limit).to_json(orient="records", date_format="iso"))
        return {
            "dataset_id": dataset_id,
            "view": view,
            "columns": [str(column) for column in df.columns],
            "data": preview,
            "total_rows": int(len(df)),
            "preview_limit": limit,
            "truncated": len(df) > limit,
        }
    except HTTPException:
        raise
    except DataProfiler.ProfileLimitExceeded as e:
        raise HTTPException(status_code=413, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error previewing dataset: {str(e)}")


@router.get("/{dataset_id}/profile/export")
async def export_dataset_profile(
    dataset_id: str,
    format: Literal["json", "csv"] = Query("json"),
    view: Literal["original", "transformed"] = Query("original"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Download a structured profiling summary; no raw dataset rows are exported."""
    dataset = DatasetManager.verify_dataset_access(db, dataset_id, current_user)
    try:
        df = _load_profile_dataframe(dataset, view)
        summary = DataProfiler.profile_dataframe(
            df,
            file_size_bytes=os.path.getsize(dataset.file_path),
            column_offset=0,
            column_limit=None,
        )
        summary.update({"dataset_id": dataset_id, "dataset_name": dataset.name, "view": view})
        filename = f"profiling-summary-{dataset_id}.{format}"
        if format == "json":
            content = json.dumps(summary, ensure_ascii=False, allow_nan=False, indent=2)
            return Response(
                content=content,
                media_type="application/json",
                headers={"Content-Disposition": f'attachment; filename="{filename}"'},
            )

        output = StringIO(newline="")
        writer = csv.DictWriter(output, fieldnames=[
            "dataset_id", "dataset_name", "view", "total_rows", "total_columns",
            "quality_score", "quality_components", "column_name", "physical_type",
            "semantic_type", "count", "missing_count", "missing_percentage",
            "unique_count", "quality_indicators", "statistics", "distribution",
            "date_analysis", "potential_issues", "dataset_issues",
        ])
        writer.writeheader()
        base = {
            "dataset_id": dataset_id,
            "dataset_name": dataset.name,
            "view": view,
            "total_rows": summary["total_rows"],
            "total_columns": summary["total_columns"],
            "quality_score": summary["data_quality"]["score"],
            "quality_components": json.dumps(summary["data_quality"]["components"], ensure_ascii=False),
        }
        for column in summary["columns"]:
            writer.writerow({
                **base,
                "column_name": column["name"],
                "physical_type": column["physical_type"],
                "semantic_type": column["semantic_type"],
                "count": column["count"],
                "missing_count": column["missing_count"],
                "missing_percentage": column["missing_percentage"],
                "unique_count": column["unique_count"],
                "quality_indicators": json.dumps(column["quality_indicators"], ensure_ascii=False),
                "statistics": json.dumps(column["statistics"], ensure_ascii=False, allow_nan=False),
                "distribution": json.dumps(column["distribution"], ensure_ascii=False, allow_nan=False),
                "date_analysis": json.dumps(column["date_analysis"], ensure_ascii=False, allow_nan=False),
                "potential_issues": json.dumps(
                    [issue for issue in summary["potential_issues"] if issue.get("column") == column["name"]],
                    ensure_ascii=False,
                ),
                "dataset_issues": json.dumps(
                    [issue for issue in summary["potential_issues"] if issue.get("scope") == "dataset"],
                    ensure_ascii=False,
                ),
            })
        return Response(
            content=output.getvalue(),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    except HTTPException:
        raise
    except DataProfiler.ProfileLimitExceeded as e:
        raise HTTPException(status_code=413, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error exporting profiling summary: {str(e)}")


def _saved_transformations(dataset: Dataset) -> list:
    if not dataset.transformations:
        return []
    return json.loads(dataset.transformations)


def _load_profile_dataframe(dataset: Dataset, view: str) -> pd.DataFrame:
    if not os.path.exists(dataset.file_path):
        raise HTTPException(status_code=404, detail="Dataset file not found on disk")
    try:
        df = pd.read_csv(
            dataset.file_path,
            low_memory=False,
            nrows=DataProfiler.MAX_PROFILE_ROWS + 1,
        )
    except pd.errors.EmptyDataError:
        df = pd.DataFrame()
    if view == "transformed":
        transformations = _saved_transformations(dataset)
        if transformations:
            df = TransformationService.apply_transformations(df.copy(), transformations)
    DataProfiler._check_profile_size(df)
    return df


def _comparison_snapshot(profile: dict) -> dict:
    return {
        "total_rows": profile["total_rows"],
        "total_columns": profile["total_columns"],
        "missing_value_count": profile["missing_value_count"],
        "missing_value_percentage": profile["missing_value_percentage"],
        "duplicate_row_count": profile["duplicate_row_count"],
        "complete_row_count": profile["complete_row_count"],
        "incomplete_row_count": profile["incomplete_row_count"],
        "data_quality": profile["data_quality"],
    }


def _numeric_delta(after: Optional[float], before: Optional[float]) -> Optional[float]:
    if after is None or before is None:
        return None
    return round(after - before, 1)

@router.delete("/{dataset_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_dataset(
    dataset_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Delete a dataset"""
    DatasetManager.delete_dataset(db, dataset_id, current_user)
    return None
