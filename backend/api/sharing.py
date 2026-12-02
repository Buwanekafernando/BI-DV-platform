import json

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from database import get_db
from models.db_models import Dashboard, DashboardShare, User
from utils.auth import get_current_user

router = APIRouter(prefix="/share")


@router.post("/dashboard")
def share_dashboard(
    data: dict,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    dashboard = db.query(Dashboard).filter(
        Dashboard.id == data["dashboard_id"], Dashboard.user_id == user.id
    ).first()
    recipient = db.query(User).filter(User.id == data["user_id"]).first()
    if not dashboard or not recipient:
        raise HTTPException(status_code=404, detail="Dashboard or recipient not found")

    db.add(
        DashboardShare(
            dashboard_id=dashboard.id,
            shared_with_user_id=recipient.id,
            permission=data.get("permission", "view"),
        )
    )
    db.commit()
    return {"status": "shared"}


@router.get("/dashboard")
def get_shared_dashboards(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    dashboards = (
        db.query(Dashboard)
        .join(DashboardShare, DashboardShare.dashboard_id == Dashboard.id)
        .filter(DashboardShare.shared_with_user_id == user.id)
        .all()
    )
    return [
        {
            "id": str(dashboard.id),
            "user_id": str(dashboard.user_id) if dashboard.user_id else None,
            "dataset_id": str(dashboard.dataset_id),
            "name": dashboard.name,
            "filters": json.loads(dashboard.filters) if dashboard.filters else None,
            "charts": json.loads(dashboard.charts) if dashboard.charts else None,
            "layout": json.loads(dashboard.layout) if dashboard.layout else None,
            "created_at": dashboard.created_at,
        }
        for dashboard in dashboards
    ]
