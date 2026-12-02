import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

from fastapi import HTTPException

from models.schemas import DataProfileResponse
from routers.datasets import compare_profile_views, export_dataset_profile, profile_correlations, profile_dataset, preview_dataset_rows


class FakeQuery:
    def __init__(self, dataset):
        self.dataset = dataset

    def filter(self, *conditions):
        return self

    def first(self):
        return self.dataset


class FakeDB:
    def __init__(self, dataset):
        self.dataset = dataset

    def query(self, model):
        return FakeQuery(self.dataset)


class DatasetProfileRouteTests(unittest.TestCase):
    def setUp(self):
        self.owner_id = uuid4()
        self.dataset_id = str(uuid4())
        self.temp_dir = tempfile.TemporaryDirectory()
        csv_path = Path(self.temp_dir.name) / "dynamic-columns.csv"
        csv_path.write_text("count,segment\n1,North\n2,South\n", encoding="utf-8")
        self.dataset = SimpleNamespace(
            id=self.dataset_id,
            user_id=self.owner_id,
            file_path=str(csv_path),
            name="dynamic-columns.csv",
            transformations=None,
        )
        self.db = FakeDB(self.dataset)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_authenticated_owner_can_profile_dynamic_columns(self):
        result = asyncio.run(profile_dataset(
            self.dataset_id,
            view="original",
            bins=20,
            category_limit=10,
            column_offset=0,
            column_limit=100,
            current_user=SimpleNamespace(id=self.owner_id),
            db=self.db,
        ))
        validated = DataProfileResponse(**result)
        self.assertEqual(validated.total_rows, 2)
        self.assertEqual(validated.numeric_columns, ["count"])
        self.assertEqual(validated.categorical_columns, ["segment"])

    def test_profile_response_validates_structured_quality_issues(self):
        Path(self.dataset.file_path).write_text(
            "count,segment\n1,North\n,South\n3,\n", encoding="utf-8"
        )
        result = asyncio.run(profile_dataset(
            self.dataset_id,
            view="original",
            bins=20,
            category_limit=10,
            column_offset=0,
            column_limit=100,
            current_user=SimpleNamespace(id=self.owner_id),
            db=self.db,
        ))
        validated = DataProfileResponse(**result)
        issue = next(item for item in validated.potential_issues if item.issue_type == "missing_values")
        self.assertEqual(issue.scope, "dataset")
        self.assertEqual(issue.affected_count, 2)
        self.assertEqual(issue.affected_percentage, 33.33)
        self.assertTrue(issue.detection_method)

    def test_non_owner_is_denied_profile_access(self):
        with self.assertRaises(HTTPException) as raised:
            asyncio.run(profile_dataset(
                self.dataset_id,
                current_user=SimpleNamespace(id=uuid4()),
                db=self.db,
            ))
        self.assertEqual(raised.exception.status_code, 403)

    def test_correlation_endpoint_returns_pair_counts_and_enforces_ownership(self):
        Path(self.dataset.file_path).write_text(
            "measure_a,measure_b\n1,2\n2,4\n3,6\n", encoding="utf-8"
        )
        result = asyncio.run(profile_correlations(
            self.dataset_id,
            method="both",
            view="original",
            current_user=SimpleNamespace(id=self.owner_id),
            db=self.db,
        ))
        self.assertAlmostEqual(result["methods"]["pearson"]["measure_a"]["measure_b"], 1.0)
        self.assertEqual(result["pairwise_observation_counts"]["measure_a"]["measure_b"], 3)

        with self.assertRaises(HTTPException) as raised:
            asyncio.run(profile_correlations(
                self.dataset_id,
                current_user=SimpleNamespace(id=uuid4()),
                db=self.db,
            ))
        self.assertEqual(raised.exception.status_code, 403)

    def test_preview_is_bounded_and_uses_uploaded_headers(self):
        result = asyncio.run(preview_dataset_rows(
            self.dataset_id,
            view="original",
            limit=1,
            current_user=SimpleNamespace(id=self.owner_id),
            db=self.db,
        ))
        self.assertEqual(result["columns"], ["count", "segment"])
        self.assertEqual(len(result["data"]), 1)
        self.assertTrue(result["truncated"])

    def test_transformed_profile_is_recalculated_without_mutating_source(self):
        source_path = Path(self.dataset.file_path)
        original_bytes = source_path.read_bytes()
        self.dataset.transformations = json.dumps([{
            "type": "rename",
            "params": {"columns": {"count": "measure"}},
        }])
        result = asyncio.run(profile_dataset(
            self.dataset_id,
            view="transformed",
            bins=20,
            category_limit=10,
            column_offset=0,
            column_limit=100,
            current_user=SimpleNamespace(id=self.owner_id),
            db=self.db,
        ))
        self.assertEqual(result["numeric_columns"], ["measure"])
        self.assertEqual(source_path.read_bytes(), original_bytes)

    def test_comparison_and_json_export_include_structured_quality(self):
        comparison = asyncio.run(compare_profile_views(
            self.dataset_id,
            current_user=SimpleNamespace(id=self.owner_id),
            db=self.db,
        ))
        self.assertFalse(comparison["has_saved_transformations"])
        self.assertEqual(comparison["changes"]["quality_score_delta"], 0)
        exported = asyncio.run(export_dataset_profile(
            self.dataset_id,
            format="json",
            view="original",
            current_user=SimpleNamespace(id=self.owner_id),
            db=self.db,
        ))
        payload = json.loads(exported.body)
        self.assertIn("data_quality", payload)
        self.assertEqual(payload["columns"][0]["name"], "count")


if __name__ == "__main__":
    unittest.main()
