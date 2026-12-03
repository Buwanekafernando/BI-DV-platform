import asyncio
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

from fastapi import HTTPException

from routers.charts import get_chart_capabilities, get_chart_recommendations


class Query:
    def __init__(self, value): self.value = value
    def filter(self, *_): return self
    def first(self): return self.value


class DB:
    def __init__(self, dataset): self.dataset = dataset
    def query(self, _): return Query(self.dataset)


class ChartRecommendationRouteTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "synthetic.csv"
        self.path.write_text("segment,amount,target\nA,10,12\nB,20,18\nA,10,12\nB,20,18\n", encoding="utf-8")
        self.owner = uuid4()
        self.dataset = SimpleNamespace(id=str(uuid4()), user_id=self.owner, file_path=str(self.path), transformations=None, measures="[]")
        self.db = DB(self.dataset)

    def tearDown(self): self.temp.cleanup()

    def test_selected_fields_and_objective_reach_recommendation_service(self):
        result = asyncio.run(get_chart_recommendations(
            dataset_id=self.dataset.id, objective="analyze_target_vs_actual", objectives=None,
            selected_columns=["segment", "amount", "target"], view="original",
            current_user=SimpleNamespace(id=self.owner), db=self.db,
        ))
        recommendation = next(item for item in result["recommendations"] if item["chart_type"] == "target_actual")
        self.assertEqual(recommendation["configuration"]["dataset_view"], "original")
        self.assertEqual(recommendation["configuration"]["target_field"], "target")

    def test_recommendation_endpoint_retains_dataset_ownership_check(self):
        with self.assertRaises(HTTPException) as raised:
            asyncio.run(get_chart_recommendations(
                dataset_id=self.dataset.id, objective=None, objectives=None, selected_columns=None,
                view="transformed", current_user=SimpleNamespace(id=uuid4()), db=self.db,
            ))
        self.assertEqual(raised.exception.status_code, 403)

    def test_capability_manifest_is_versioned_and_covers_supported_charts(self):
        result = asyncio.run(get_chart_capabilities())
        self.assertEqual(result["version"], 1)
        self.assertIn("bubble", result["chart_types"])
        self.assertIn("size_numeric", result["chart_types"]["bubble"]["roles"])


if __name__ == "__main__":
    unittest.main()
