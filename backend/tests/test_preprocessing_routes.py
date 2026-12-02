import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

from fastapi import HTTPException

from models.schemas import DatasetTransformUpdate, TransformationStep
from routers.data_preparation import get_preprocessing_recommendations, preview_transformations, save_transformations, undo_last_transformation, reset_transformations


class Query:
    def __init__(self, dataset): self.dataset = dataset
    def filter(self, *_): return self
    def first(self): return self.dataset


class DB:
    def __init__(self, dataset): self.dataset = dataset
    def query(self, _): return Query(self.dataset)
    def commit(self): pass
    def rollback(self): pass


class PreprocessingRoutesTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "synthetic.csv"
        self.path.write_text("amount,category\n1,Retail\n,Retail \n100,Retail\n", encoding="utf-8")
        self.owner = uuid4()
        self.dataset = SimpleNamespace(id=str(uuid4()), user_id=self.owner, file_path=str(self.path), name="synthetic.csv", transformations=None)
        self.db = DB(self.dataset)
        self.user = SimpleNamespace(id=self.owner)

    def tearDown(self): self.temp.cleanup()

    def test_recommendation_and_preview_are_owned_read_only_and_explicit(self):
        result = asyncio.run(get_preprocessing_recommendations(self.dataset.id, "transformed", self.user, self.db))
        self.assertTrue(any(item["issue_type"] == "missing_values" for item in result["recommendations"]))
        original_bytes = self.path.read_bytes()
        request = DatasetTransformUpdate(transformations=[TransformationStep(type="impute", params={"column": "amount", "method": "median"})])
        preview = asyncio.run(preview_transformations(self.dataset.id, request, self.user, self.db))
        self.assertEqual(preview["summary"]["before"]["missing_values"], 1)
        self.assertEqual(preview["summary"]["after"]["missing_values"], 0)
        self.assertTrue(preview["changed_value_preview"])
        self.assertEqual(preview["changed_value_preview"][0]["column"], "amount")
        self.assertIsNone(self.dataset.transformations)
        self.assertEqual(self.path.read_bytes(), original_bytes)

    def test_preview_discloses_invalid_conversion_rows_and_save_requires_explicit_approval(self):
        request = DatasetTransformUpdate(transformations=[TransformationStep(type="convert_type", params={"column": "category", "target_type": "numeric", "allow_failures": False})])
        preview = asyncio.run(preview_transformations(self.dataset.id, request, self.user, self.db))
        warning = preview["conversion_warnings"][0]
        self.assertEqual(warning["failed_count"], 3)
        self.assertEqual(warning["affected_rows"][0]["original_value"], "Retail")
        self.assertIsNone(self.dataset.transformations)
        with self.assertRaises(HTTPException) as raised:
            asyncio.run(save_transformations(self.dataset.id, request, self.user, self.db))
        self.assertEqual(raised.exception.status_code, 422)
        self.assertIsNone(self.dataset.transformations)

    def test_save_rejects_failed_step_without_changing_existing_history(self):
        self.dataset.transformations = json.dumps([{"type": "impute", "params": {"column": "amount", "method": "median"}}])
        request = DatasetTransformUpdate(transformations=[TransformationStep(type="drop", params={"columns": ["not_a_column"]})])
        with self.assertRaises(HTTPException) as raised:
            asyncio.run(save_transformations(self.dataset.id, request, self.user, self.db))
        self.assertEqual(raised.exception.status_code, 422)
        self.assertIn("impute", self.dataset.transformations)

    def test_undo_and_reset_only_update_the_existing_definitions(self):
        self.dataset.transformations = json.dumps([
            {"type": "impute", "params": {"column": "amount", "method": "median"}},
            {"type": "normalize_text", "params": {"column": "category", "case": "lower"}},
        ])
        undone = asyncio.run(undo_last_transformation(self.dataset.id, self.user, self.db))
        self.assertEqual(len(undone["transformations"]), 1)
        reset = asyncio.run(reset_transformations(self.dataset.id, self.user, self.db))
        self.assertEqual(reset["transformations"], [])
        self.assertEqual(json.loads(self.dataset.transformations), [])

    def test_recommendations_enforce_dataset_ownership(self):
        stranger = SimpleNamespace(id=uuid4())
        with self.assertRaises(HTTPException) as raised:
            asyncio.run(get_preprocessing_recommendations(self.dataset.id, "transformed", stranger, self.db))
        self.assertEqual(raised.exception.status_code, 403)


if __name__ == "__main__":
    unittest.main()
