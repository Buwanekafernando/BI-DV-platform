import io
import json
import os
import re
from typing import Optional

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.orm import Session
from database import get_db
from models.db_models import User, Dataset
from models.schemas import DatasetTransformUpdate
from utils.auth import get_current_user
from utils.dataset_manager import DatasetManager
from services.transformation_service import TransformationService, TransformationError
from services.data_profiler import DataProfiler
from services.preprocessing_recommender import PreprocessingRecommender
from config import settings
import json

router = APIRouter(prefix="/data-prep", tags=["Data Preparation"])


def _load_frame(dataset: Dataset) -> pd.DataFrame:
    if not os.path.exists(dataset.file_path):
        raise HTTPException(status_code=404, detail="Dataset file not found on disk")
    try:
        header = pd.read_csv(dataset.file_path, low_memory=False, nrows=0)
        column_count = len(header.columns)
        if column_count > DataProfiler.MAX_PROFILE_COLUMNS:
            raise DataProfiler.ProfileLimitExceeded(f"Data preparation is limited to {DataProfiler.MAX_PROFILE_COLUMNS:,} columns")
        row_limit = min(DataProfiler.MAX_PROFILE_ROWS, DataProfiler.MAX_PROFILE_CELLS // max(1, column_count))
        frame = pd.read_csv(dataset.file_path, low_memory=False, nrows=row_limit + 1)
    except pd.errors.EmptyDataError:
        frame = pd.DataFrame()
    DataProfiler._check_profile_size(frame)
    return frame


def _saved_steps(dataset: Dataset) -> list[dict]:
    try:
        steps = json.loads(dataset.transformations) if dataset.transformations else []
    except (TypeError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=500, detail="Saved transformation history is invalid") from exc
    if not isinstance(steps, list):
        raise HTTPException(status_code=500, detail="Saved transformation history must be a list")
    return steps


def _preview_summary(original: pd.DataFrame, transformed: pd.DataFrame) -> dict:
    old_profile = DataProfiler.profile_dataframe(original, column_limit=None)
    new_profile = DataProfiler.profile_dataframe(transformed, column_limit=None)
    old_columns, new_columns = set(original.columns), set(transformed.columns)
    old_column_profiles = {item["name"]: item for item in old_profile["columns"]}
    new_column_profiles = {item["name"]: item for item in new_profile["columns"]}
    statistic_changes = []
    for name in sorted(old_columns & new_columns):
        old_stats = old_column_profiles[name].get("statistics") or {}
        new_stats = new_column_profiles[name].get("statistics") or {}
        metrics = {metric: {"before": old_stats.get(metric), "after": new_stats.get(metric)} for metric in ("mean", "median", "standard_deviation", "minimum", "maximum")}
        metrics = {metric: values for metric, values in metrics.items() if values["before"] != values["after"] and (values["before"] is not None or values["after"] is not None)}
        if metrics: statistic_changes.append({"column": name, "metrics": metrics})
    return {
        "before": {"rows": len(original), "columns": len(original.columns), "missing_values": old_profile["missing_value_count"], "duplicate_rows": old_profile["duplicate_row_count"], "data_quality": old_profile["data_quality"]},
        "after": {"rows": len(transformed), "columns": len(transformed.columns), "missing_values": new_profile["missing_value_count"], "duplicate_rows": new_profile["duplicate_row_count"], "data_quality": new_profile["data_quality"]},
        "row_delta": len(transformed)-len(original),
        "rows_added": max(0, len(transformed)-len(original)),
        "rows_removed": max(0, len(original)-len(transformed)),
        "added_columns": sorted(new_columns-old_columns), "removed_columns": sorted(old_columns-new_columns),
        "changed_cells": _changed_cell_count(original, transformed),
        "numeric_statistic_changes": statistic_changes[:100],
        "quality_score_delta": (new_profile["data_quality"]["score"]-old_profile["data_quality"]["score"] if new_profile["data_quality"]["score"] is not None and old_profile["data_quality"]["score"] is not None else None),
    }


def _changed_cell_count(before: pd.DataFrame, after: pd.DataFrame) -> int:
    shared = before.columns.intersection(after.columns)
    common_index = before.index.intersection(after.index)
    if not len(shared) or not len(common_index): return 0
    left, right = before.loc[common_index, shared], after.loc[common_index, shared]
    equal = left.eq(right) | (left.isna() & right.isna())
    return int((~equal).to_numpy().sum())


@router.get("/{dataset_id}/recommendations")
async def get_preprocessing_recommendations(dataset_id: str, view: str = Query("transformed", pattern="^(original|transformed)$"), current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    dataset = DatasetManager.verify_dataset_access(db, dataset_id, current_user)
    try:
        original = _load_frame(dataset)
        current = TransformationService.apply_transformations(original, _saved_steps(dataset)) if view == "transformed" else original
        result = PreprocessingRecommender.recommend(current)
        result["view"] = view
        return {"dataset_id": dataset_id, **result}
    except (DataProfiler.ProfileLimitExceeded, TransformationError) as exc:
        raise HTTPException(status_code=413 if isinstance(exc, DataProfiler.ProfileLimitExceeded) else 422, detail=str(exc))
    except HTTPException: raise
    except Exception as exc: raise HTTPException(status_code=500, detail=f"Unable to generate recommendations: {exc}")


@router.get("/{dataset_id}/duplicates")
async def duplicate_analysis(dataset_id: str, columns: Optional[str] = None, limit: int = Query(50, ge=1, le=100), current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    dataset = DatasetManager.verify_dataset_access(db, dataset_id, current_user)
    try:
        frame = TransformationService.apply_transformations(_load_frame(dataset), _saved_steps(dataset))
        subset = [name for name in columns.split(",") if name] if columns else None
        if subset and any(name not in frame.columns for name in subset): raise HTTPException(status_code=422, detail="Duplicate key contains an unknown column")
        duplicated = frame.duplicated(subset=subset, keep=False)
        groups = frame.loc[duplicated].groupby(subset or list(frame.columns), dropna=False, sort=False).size().reset_index(name="group_size") if duplicated.any() else pd.DataFrame()
        preview = json.loads(frame.loc[duplicated].head(limit).to_json(orient="records", date_format="iso"))
        return {"dataset_id": dataset_id, "key_columns": subset, "duplicate_row_count": int(frame.duplicated(subset=subset).sum()), "duplicate_group_count": int(len(groups)), "groups": json.loads(groups.head(100).to_json(orient="records")) if len(groups) else [], "preview_limit": limit, "preview": preview, "truncated": int(duplicated.sum()) > limit or len(groups)>100}
    except HTTPException: raise
    except DataProfiler.ProfileLimitExceeded as exc: raise HTTPException(status_code=413, detail=str(exc))
    except Exception as exc: raise HTTPException(status_code=422, detail=f"Unable to analyze duplicates: {exc}")

@router.post("/{dataset_id}/preview")
async def preview_transformations(
    dataset_id: str,
    transform_update: DatasetTransformUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Preview transformations on a dataset without saving"""
    dataset = DatasetManager.verify_dataset_access(db, dataset_id, current_user)
    
    try:
        original = _load_frame(dataset)
        proposed = [step.model_dump(exclude_none=True) for step in transform_update.transformations]
        result = original.copy()
        conversion_warnings = []
        for index, step in enumerate(proposed):
            kind = step.get("type")
            params = step.get("params", {})
            if kind in {"convert_type", "type_convert"} and not params.get("allow_failures", False):
                diagnostic_step = {**step, "params": {**params, "allow_failures": True}}
                diagnostic_result = TransformationService.apply_step(result, diagnostic_step)
                column = params.get("column")
                if column in result.columns and column in diagnostic_result.columns:
                    affected = result[column].notna() & diagnostic_result[column].isna()
                    count = int(affected.sum())
                    if count:
                        conversion_warnings.append({
                            "step_index": index, "column": column, "failed_count": count,
                            "affected_rows": [{"row": int(row)+1, "original_value": str(result.loc[row, column])} for row in result.index[affected][:20]],
                            "note": "Preview shows invalid conversions as missing for inspection only. Saving still requires explicit allow_failures=true approval.",
                        })
                result = diagnostic_result
            else:
                result = TransformationService.apply_step(result, step)
        limit = min(100, max(1, int(getattr(transform_update, "preview_limit", 50))))
        preview_rows = json.loads(result.head(limit).to_json(orient="records", date_format="iso"))
        source_row_numbers = [int(index)+1 if isinstance(index, int) else str(index) for index in result.head(limit).index]
        changed_value_preview = []
        shared_columns = original.columns.intersection(result.columns)
        for index in result.head(limit).index:
            if index not in original.index: continue
            for column in shared_columns:
                before_value, after_value = original.loc[index, column], result.loc[index, column]
                before_missing, after_missing = bool(pd.isna(before_value)), bool(pd.isna(after_value))
                equal = before_missing and after_missing if before_missing or after_missing else bool(before_value == after_value)
                if not equal:
                    changed_value_preview.append({"row_number": int(index)+1 if isinstance(index, int) else str(index), "column": str(column), "before": None if pd.isna(before_value) else str(before_value), "after": None if pd.isna(after_value) else str(after_value)})
                    if len(changed_value_preview) >= 200: break
            if len(changed_value_preview) >= 200: break
        changed = []
        for column in original.columns.intersection(result.columns):
            mask = ~(original[column].eq(result[column]) | (original[column].isna() & result[column].isna())) if len(original) == len(result) else pd.Series(False, index=result.index)
            if mask.any(): changed.append({"column": column, "affected_rows": int(mask.sum())})
        return {"data": preview_rows, "total_rows": len(result), "columns": [str(c) for c in result.columns], "preview_limit": limit, "truncated": len(result)>limit, "source_row_numbers": source_row_numbers, "summary": _preview_summary(original, result), "changed_values": changed, "changed_value_preview": changed_value_preview, "conversion_warnings": conversion_warnings}
    except DataProfiler.ProfileLimitExceeded as e:
        raise HTTPException(status_code=413, detail=str(e))
    except (TransformationError, ValueError, TypeError) as e:
        raise HTTPException(status_code=422, detail=str(e))
    except Exception as e:
        raise HTTPException(
            status_code=422,
            detail=f"Error previewing transformations: {str(e)}"
        )

@router.put("/{dataset_id}/save")
async def save_transformations(
    dataset_id: str,
    transform_update: DatasetTransformUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Save transformation steps to the dataset"""
    dataset = DatasetManager.verify_dataset_access(db, dataset_id, current_user)
    
    try:
        steps = [step.model_dump(exclude_none=True) for step in transform_update.transformations]
        # Saved definitions are replayed from the preserved source on every request.
        TransformationService.apply_transformations(_load_frame(dataset), steps)
        dataset.transformations = json.dumps(steps, ensure_ascii=False, allow_nan=False)
        db.commit()
        return {"message": "Transformations saved successfully"}
    except DataProfiler.ProfileLimitExceeded as e:
        db.rollback()
        raise HTTPException(status_code=413, detail=str(e))
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=422,
            detail=f"Error saving transformations: {str(e)}"
        )


@router.get("/{dataset_id}/history")
async def transformation_history(dataset_id: str, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    dataset = DatasetManager.verify_dataset_access(db, dataset_id, current_user)
    return {"dataset_id": dataset_id, "transformations": _saved_steps(dataset), "count": len(_saved_steps(dataset))}


@router.post("/{dataset_id}/undo")
async def undo_last_transformation(dataset_id: str, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    dataset = DatasetManager.verify_dataset_access(db, dataset_id, current_user)
    steps = _saved_steps(dataset)
    if not steps: raise HTTPException(status_code=409, detail="There is no saved transformation to undo")
    removed = steps.pop()
    try:
        TransformationService.apply_transformations(_load_frame(dataset), steps)
        dataset.transformations = json.dumps(steps, ensure_ascii=False, allow_nan=False); db.commit()
        return {"message": "Last transformation removed", "removed": removed, "transformations": steps}
    except Exception as exc:
        db.rollback(); raise HTTPException(status_code=422, detail=f"Unable to undo transformation: {exc}")


@router.post("/{dataset_id}/reset")
async def reset_transformations(dataset_id: str, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    dataset = DatasetManager.verify_dataset_access(db, dataset_id, current_user)
    dataset.transformations = json.dumps([]); db.commit()
    return {"message": "Transformation history reset; original upload remains unchanged", "transformations": []}


@router.get("/{dataset_id}/export.csv")
async def export_cleaned_dataset(dataset_id: str, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    dataset = DatasetManager.verify_dataset_access(db, dataset_id, current_user)
    try:
        frame = TransformationService.apply_transformations(_load_frame(dataset), _saved_steps(dataset))
        output = io.StringIO(newline="")
        safe = frame.copy()
        for column in safe.select_dtypes(include=["object", "string"]).columns:
            safe[column] = safe[column].map(lambda value: "'"+value if isinstance(value, str) and re.match(r"^\s*[=+@\-]", value) else value)
        safe.to_csv(output, index=False, na_rep="")
        return Response(output.getvalue(), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="{os.path.splitext(dataset.name)[0]}-cleaned.csv"', "X-CSV-Formula-Policy": "Text fields beginning with =, +, -, or @ after whitespace are prefixed with a single quote to reduce spreadsheet formula execution risk."})
    except (TransformationError, DataProfiler.ProfileLimitExceeded) as exc:
        raise HTTPException(status_code=422 if isinstance(exc, TransformationError) else 413, detail=str(exc))
