import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

from fastapi import HTTPException

from models.schemas import DashboardCreate, DashboardRecommendationRequest
from routers.dashboard import recommend_dashboard, save_dashboard


class Query:
    def __init__(self, dataset): self.dataset = dataset
    def filter(self, *_): return self
    def first(self): return self.dataset


class DB:
    def __init__(self, dataset): self.dataset = dataset; self.created = None
    def query(self, _): return Query(self.dataset)
    def add(self, item): self.created = item
    def commit(self): pass
    def refresh(self, _): pass
    def rollback(self): pass


class DashboardRouteTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "dynamic.csv"
        self.path.write_text("period,segment,measure\n2025-01-01,A,2\n2025-02-01,B,4\n2025-03-01,A,6\n", encoding="utf-8")
        self.owner = uuid4()
        self.dataset = SimpleNamespace(id=str(uuid4()), user_id=self.owner, file_path=str(self.path), transformations=None, measures=None)
        self.db = DB(self.dataset)
        self.user = SimpleNamespace(id=self.owner)

    def tearDown(self): self.temp.cleanup()

    def test_recommendation_endpoint_reuses_dataset_and_checks_ownership(self):
        result = recommend_dashboard(self.dataset.id, DashboardRecommendationRequest(dataset_view="original", purpose="data_quality"), self.user, self.db)
        self.assertEqual(result["dataset_summary"]["row_count"], 3)
        self.assertEqual(result["dataset_view"], "original")
        with self.assertRaises(HTTPException) as raised:
            recommend_dashboard(self.dataset.id, DashboardRecommendationRequest(), SimpleNamespace(id=uuid4()), self.db)
        self.assertEqual(raised.exception.status_code, 403)

    def test_save_requires_owned_dataset_and_serializes_versioned_json_fields(self):
        request = DashboardCreate(name="Synthetic", dataset_id=self.dataset.id, filters={}, charts=[], layout={"version": 1, "theme": {"name": "Corporate Light"}})
        response = save_dashboard(request, self.user, self.db)
        self.assertTrue(response["dashboard_id"])
        self.assertEqual(self.db.created.user_id, self.owner)
        self.assertIn('"version": 1', self.db.created.layout)
        stranger = SimpleNamespace(id=uuid4())
        with self.assertRaises(HTTPException) as raised:
            save_dashboard(request, stranger, self.db)
        self.assertEqual(raised.exception.status_code, 403)


if __name__ == "__main__":
    unittest.main()
