from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, status
from sqlalchemy.orm import Session
from typing import List
import os
import uuid
from pathlib import Path
from database import get_db


from models.db_models import User, Dataset
from models.schemas import DatasetUploadResponse, DatasetMetadata, DataProfileResponse
from utils.auth import get_current_user
from utils.dataset_manager import DatasetManager
from utils.validators import validate_csv_file
from config import settings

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
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get data profiling results for a dataset"""
    dataset = DatasetManager.verify_dataset_access(db, dataset_id, current_user)
    
    try:
        if not os.path.exists(dataset.file_path):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Dataset file not found on disk"
            )
        profile = DataProfiler.profile_dataset(dataset.file_path)
        profile["dataset_id"] = dataset_id
        return profile
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error profiling dataset: {str(e)}"
        )

@router.delete("/{dataset_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_dataset(
    dataset_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Delete a dataset"""
    DatasetManager.delete_dataset(db, dataset_id, current_user)
    return None
