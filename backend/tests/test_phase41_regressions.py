import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pandas as pd
from models.schemas import DatasetMeasuresUpdate
from routers.data_modeling import preview_measures
from services.preprocessing_recommender import PreprocessingRecommender
from services.visualization_service import VisualizationService


class _Query:
    def __init__(self, dataset):
        self.dataset = dataset

    def filter(self, *_):
        return self

    def first(self):
        return self.dataset


class _DB:
    def __init__(self, dataset):
        self.dataset = dataset

    def query(self, _):
        return _Query(self.dataset)


class Phase41RegressionTests(unittest.TestCase):
    def test_chart_recommendation_titles_reflect_aggregation_and_visual_type(self):
        from services.chart_recommender import ChartRecommender

        columns = {
            "Account_Balance": {"semantic_type": "decimal"},
            "Segment": {"semantic_type": "categorical"},
        }
        self.assertEqual(ChartRecommender._suggested_title("bar", "Segment", "Account_Balance", "avg", columns), "Average Account Balance by Segment")
        self.assertEqual(ChartRecommender._suggested_title("bar", "Segment", "Revenue", "sum", columns), "Total Revenue by Segment")
        self.assertEqual(ChartRecommender._suggested_title("histogram", None, "Account_Balance", "none", columns), "Account Balance Distribution")
        self.assertEqual(ChartRecommender._suggested_title("kpi", None, "Account_Balance", "avg", columns), "Average Account Balance")
        self.assertEqual(ChartRecommender._suggested_title("kpi", None, None, "count", columns), "Record Count")
        self.assertEqual(ChartRecommender._suggested_title("scatter", "Units", "Revenue", "none", columns), "Revenue vs Units")
        self.assertEqual(ChartRecommender._suggested_title("donut", "Segment", None, "count", columns), "Donut Composition of Segment")

    def test_recommendations_handle_semantic_columns_without_numeric_statistics(self):
        frame = pd.DataFrame({
            "amount": [10.0, None, 14.0, 16.0, 18.0],
            "active": [True, False, True, False, True],
            "event_date": ["2026-01-01", "invalid", "2026-01-03", "2026-01-04", "2026-01-05"],
        })

        result = PreprocessingRecommender.recommend(frame)

        self.assertTrue(any(item["column"] == "amount" and item["issue_type"] == "missing_values" for item in result["recommendations"]))
        self.assertTrue(any(item["column"] == "event_date" and item["issue_type"] == "invalid_dates" for item in result["recommendations"]))
        self.assertIsInstance(result["data_quality"]["score"], (int, float))

    def test_measure_preview_respects_original_and_transformed_dataset_view(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "values.csv"
            path.write_text("amount,label\n1,first\n,missing\n3,last\n", encoding="utf-8")
            owner = uuid4()
            dataset = SimpleNamespace(
                id=str(uuid4()), user_id=owner, file_path=str(path),
                transformations=json.dumps([{"type": "impute", "params": {"column": "amount", "method": "median"}}]),
            )
            db = _DB(dataset)
            user = SimpleNamespace(id=owner)

            original = asyncio.run(preview_measures(dataset.id, DatasetMeasuresUpdate(measures=[], view="original"), user, db))
            transformed = asyncio.run(preview_measures(dataset.id, DatasetMeasuresUpdate(measures=[], view="transformed"), user, db))

            self.assertTrue(pd.isna(original["data"][1]["amount"]))
            self.assertEqual(transformed["data"][1]["amount"], 2.0)
            self.assertEqual(path.read_text(encoding="utf-8"), "amount,label\n1,first\n,missing\n3,last\n")

    def test_all_supported_chart_types_have_a_valid_data_path_for_dynamic_fields(self):
        frame = pd.DataFrame({
            "Period": pd.to_datetime(["2026-01-01", "2026-01-01", "2026-02-01", "2026-02-01", "2026-03-01", "2026-03-01"]),
            "Segment": ["North", "South"] * 3,
            "Series": ["A", "B"] * 3,
            "Units": [1, 2, 3, 4, 5, 6],
            "Value": [10, 15, 12, 18, 16, 20],
            "Target": [11, 14, 13, 17, 17, 19],
            "Size": [2, 3, 4, 5, 6, 7],
        })
        shared = {"version": 1, "dataset_view": "transformed", "aggregation": "sum", "x_axis": "Segment", "y_axis": "Value", "top_n": 20, "stage_order": ["North", "South"]}
        configs = {
            "bar": {}, "horizontal_bar": {}, "grouped_bar": {"series": "Series"},
            "stacked_bar": {"series": "Series"}, "stacked_bar_100": {"series": "Series"},
            "line": {"x_axis": "Period"}, "area": {"x_axis": "Period"},
            "stacked_area": {"x_axis": "Period", "series": "Series"},
            "combo": {"x_axis": "Period", "secondary_y_axis": "Target", "secondary_aggregation": "avg"},
            "dual_axis": {"x_axis": "Period", "secondary_y_axis": "Target", "secondary_aggregation": "avg"},
            "pie": {}, "donut": {}, "treemap": {},
            "histogram": {"x_axis": None, "y_axis": "Value", "bins": 6},
            "box_plot": {},
            "scatter": {"x_axis": "Units", "y_axis": "Value", "aggregation": "none"},
            "bubble": {"x_axis": "Units", "y_axis": "Value", "aggregation": "none", "size_field": "Size"},
            "heatmap": {"x_axis": None, "y_axis": None},
            "kpi": {"x_axis": None, "y_axis": "Value", "aggregation": "avg"},
            "gauge": {"x_axis": None, "y_axis": "Value", "aggregation": "avg", "target_value": 25},
            "waterfall": {}, "funnel": {}, "target_actual": {"target_field": "Target"},
            "table": {"x_axis": None, "y_axis": None},
            "summary_table": {}, "pivot_table": {"column_field": "Series", "series": "Series"},
        }

        self.assertEqual(set(configs), VisualizationService.CHART_TYPES)
        for chart_type, options in configs.items():
            with self.subTest(chart_type=chart_type):
                response = VisualizationService.build(frame, {**shared, "chart_type": chart_type, **options})
                self.assertTrue(response["data"])


if __name__ == "__main__":
    unittest.main()
