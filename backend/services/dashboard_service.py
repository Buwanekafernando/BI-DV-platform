import json

from database import execute_query, fetch_all, fetch_one


def _user_id(user):
    return str(user.id if hasattr(user, "id") else user["id"])


def save_dashboard(dashboard, user):
    query = """
        INSERT INTO dashboards (user_id, name, dataset_id, filters, charts, layout)
        VALUES (:user_id, :name, :dataset_id, :filters, :charts, :layout)
        RETURNING id
    """
    rows = execute_query(
        query,
        {
            "user_id": _user_id(user),
            "name": dashboard.name,
            "dataset_id": dashboard.dataset_id,
            "filters": json.dumps(dashboard.filters) if dashboard.filters else None,
            "charts": json.dumps([c.dict() for c in dashboard.charts]) if dashboard.charts else None,
            "layout": json.dumps(dashboard.layout) if dashboard.layout else None,
        },
    )
    return {"dashboard_id": str(rows[0][0])}


def list_dashboards(user):
    return fetch_all(
        """
        SELECT id, name, created_at
        FROM dashboards
        WHERE user_id = :user_id
        ORDER BY created_at DESC
        """,
        {"user_id": _user_id(user)},
    )


def get_dashboard(dashboard_id, user):
    row = fetch_one(
        """
        SELECT *
        FROM dashboards
        WHERE id = :dashboard_id AND user_id = :user_id
        """,
        {"dashboard_id": dashboard_id, "user_id": _user_id(user)},
    )
    if row:
        for field in ("filters", "charts", "layout"):
            row[field] = json.loads(row[field]) if row[field] else None
    return row
