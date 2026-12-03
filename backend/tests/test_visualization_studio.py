import unittest

import numpy as np
import pandas as pd

from services.chart_recommender import ChartRecommender
from services.visualization_service import VisualizationError, VisualizationService


class VisualizationStudioTests(unittest.TestCase):
    def setUp(self):
        self.frame = pd.DataFrame({
            "period": pd.to_datetime(["2025-01-01", "2025-01-01", "2025-02-01", "2025-02-01"]),
            "segment": ["A", "B", "A", "B"],
            "amount": [10.0, 20.0, 30.0, 40.0],
            "target": [12.0, 18.0, 28.0, 42.0],
            "ratio": [0.2, 0.4, 0.6, 0.8],
            "constant": [1, 1, 1, 1],
        })

    def test_recommendations_are_deterministic_and_use_live_fields(self):
        first = ChartRecommender.recommend(self.frame, objective="compare_categories")
        second = ChartRecommender.recommend(self.frame, objective="compare_categories")
        self.assertEqual(first, second)
        self.assertTrue(first["recommendations"])
        self.assertTrue(all(0 <= item["suitability_score"] <= 100 for item in first["recommendations"]))
        self.assertTrue(all(item["dimension"] in self.frame.columns for item in first["recommendations"] if item["dimension"]))
        self.assertFalse(any(item["measure"] == "constant" for item in first["recommendations"]))

    def test_pie_recommendations_are_for_nonnegative_counts_not_sums(self):
        frame = self.frame.copy()
        frame["amount"] = [-2, 4, 6, -1]
        response = ChartRecommender.recommend(frame, objective="understand_proportions")
        self.assertTrue(all(item["aggregation"] == "count" for item in response["recommendations"]))
        composition = [item for item in response["recommendations"] if item["chart_type"] in {"pie", "donut"}]
        self.assertTrue(composition)
        self.assertTrue(all(any("row-count" in warning or "row counts" in warning.lower() for warning in item["warnings"]) for item in composition))

    def test_recommendations_can_be_limited_to_selected_fields(self):
        frame = self.frame.copy()
        frame["amount"] = [10.0, 20.0, 10.0, 20.0]
        response = ChartRecommender.recommend(frame, objective="compare_categories", selected_columns=["segment", "amount"])
        self.assertTrue(response["recommendations"])
        self.assertTrue(all(item["dimension"] in {None, "segment"} for item in response["recommendations"]))
        self.assertTrue(all(item["measure"] in {None, "amount"} for item in response["recommendations"]))
        with self.assertRaisesRegex(ValueError, "unavailable"):
            ChartRecommender.recommend(self.frame, selected_columns=["not_a_real_field"])

    def test_recommendation_scores_use_observed_category_cardinality(self):
        frame = pd.DataFrame({"small_group": ["a", "b"] * 40, "large_group": [f"group-{i % 10}" for i in range(80)], "value": np.tile([2, 5, 3, 9, 4, 6, 8, 1], 10)})
        response = ChartRecommender.recommend(frame, objective="compare_categories")
        scores = {item["dimension"]: item["suitability_score"] for item in response["recommendations"] if item["chart_type"] == "bar" and item["measure"] == "value"}
        self.assertGreater(scores["small_group"], scores["large_group"])

    def test_broad_recommendations_interleave_objectives_and_chart_families(self):
        count = 240
        frame = pd.DataFrame({
            "period": pd.date_range("2025-01-01", periods=count, freq="D"),
            "segment": [f"segment-{index % 4}" for index in range(count)],
            "region": [f"region-{index % 3}" for index in range(count)],
            "measure_a": [float(index % 30 + 1) for index in range(count)],
            "measure_b": [float((index % 30 + 1) * 2) for index in range(count)],
        })
        recommendations = ChartRecommender.recommend(frame)["recommendations"][:18]
        self.assertGreaterEqual(len({item["objective"] for item in recommendations}), 5)
        self.assertGreaterEqual(len({item["chart_type"] for item in recommendations}), 4)

    def test_composition_rejects_average_aggregation(self):
        with self.assertRaisesRegex(VisualizationError, "not meaningful slice sizes"):
            VisualizationService.build(self.frame, {"chart_type": "pie", "x_axis": "segment", "y_axis": "amount", "aggregation": "avg"})

    def test_capability_manifest_and_explicit_target_actual_mapping(self):
        self.assertIn("series_required", VisualizationService.CHART_CAPABILITIES["stacked_bar_100"]["roles"])
        self.assertIn("target_field", VisualizationService.CHART_CAPABILITIES["target_actual"]["roles"])
        frame = self.frame.copy()
        frame["amount"] = [10.0, 20.0, 10.0, 20.0]
        frame["target"] = [12.0, 18.0, 12.0, 18.0]
        response = ChartRecommender.recommend(frame, objective="analyze_target_vs_actual", selected_columns=["segment", "amount", "target"])
        recommendation = next(item for item in response["recommendations"] if item["chart_type"] == "target_actual")
        self.assertEqual(recommendation["configuration"]["target_field"], "target")
        self.assertTrue(recommendation["configuration"]["requires_user_confirmation"])
        self.assertTrue(any("tentative" in warning for warning in recommendation["warnings"]))

    def test_all_26_declared_chart_types_have_live_data_paths(self):
        frame = pd.DataFrame({
            "category": ["A", "A", "B", "B", "C", "C"],
            "series": ["X", "Y", "X", "Y", "X", "Y"],
            "amount": [10, 12, 20, 25, 30, 35],
            "amount2": [8, 11, 17, 22, 28, 31],
            "target": [9, 13, 18, 24, 32, 34],
        })
        configs = {
            "bar": {"x_axis": "category", "y_axis": "amount"},
            "horizontal_bar": {"x_axis": "category", "y_axis": "amount"},
            "grouped_bar": {"x_axis": "category", "y_axis": "amount", "series": "series"},
            "stacked_bar": {"x_axis": "category", "y_axis": "amount", "series": "series"},
            "stacked_bar_100": {"x_axis": "category", "y_axis": "amount", "series": "series"},
            "line": {"x_axis": "category", "y_axis": "amount"},
            "area": {"x_axis": "category", "y_axis": "amount"},
            "stacked_area": {"x_axis": "category", "y_axis": "amount", "series": "series"},
            "combo": {"x_axis": "category", "y_axis": "amount", "secondary_y_axis": "amount2"},
            "dual_axis": {"x_axis": "category", "y_axis": "amount", "secondary_y_axis": "amount2"},
            "pie": {"x_axis": "category", "y_axis": "amount"},
            "donut": {"x_axis": "category", "y_axis": "amount"},
            "treemap": {"x_axis": "category", "y_axis": "amount"},
            "histogram": {"x_axis": "amount", "bins": 5},
            "box_plot": {"x_axis": "category", "y_axis": "amount"},
            "scatter": {"x_axis": "amount", "y_axis": "amount2"},
            "bubble": {"x_axis": "amount", "y_axis": "amount2", "size_field": "target"},
            "heatmap": {"numeric_columns": ["amount", "amount2", "target"]},
            "kpi": {"kpi_metric": "row_count", "aggregation": "count"},
            "gauge": {"y_axis": "amount", "target_value": 200},
            "waterfall": {"x_axis": "category", "y_axis": "amount"},
            "funnel": {"x_axis": "category", "y_axis": "amount"},
            "target_actual": {"x_axis": "category", "y_axis": "amount", "target_field": "target"},
            "table": {"columns": ["category", "amount"]},
            "summary_table": {"x_axis": "category", "y_axis": "amount"},
            "pivot_table": {"x_axis": "category", "series": "series", "y_axis": "amount"},
        }
        self.assertEqual(set(configs), VisualizationService.CHART_TYPES)
        self.assertEqual(set(configs), set(VisualizationService.CHART_CAPABILITIES))
        for chart_type, fields in configs.items():
            with self.subTest(chart_type=chart_type):
                result = VisualizationService.build(frame, {"chart_type": chart_type, "aggregation": "sum", "top_n": 20, **fields})
                self.assertIn("data", result)
                self.assertIn("columns", result)

    def test_grouped_aggregation_filter_sort_and_percentage(self):
        result = VisualizationService.build(self.frame, {"chart_type": "bar", "x_axis": "segment", "y_axis": "amount", "aggregation": "sum", "sort_order": "asc", "top_n": 10})
        self.assertEqual(result["data"], [{"category": "A", "value": 40.0}, {"category": "B", "value": 60.0}])
        percent = VisualizationService.build(self.frame, {"chart_type": "bar", "x_axis": "segment", "y_axis": "amount", "aggregation": "percent_of_total", "sort_order": "asc"})
        np.testing.assert_allclose([row["value"] for row in percent["data"]], [40, 60])
        counted = VisualizationService.build(self.frame, {"chart_type": "donut", "x_axis": "segment", "aggregation": "count"})
        self.assertEqual([row["value"] for row in counted["data"]], [2, 2])
        filtered = VisualizationService.build(self.frame, {"chart_type": "bar", "x_axis": "segment", "y_axis": "amount", "aggregation": "sum", "filters": [{"column": "segment", "operator": "eq", "value": "A"}]})
        self.assertEqual(filtered["data"], [{"category": "A", "value": 40.0}])

    def test_chart_calculation_does_not_mutate_source_frame(self):
        original = self.frame.copy()
        VisualizationService.build(self.frame, {"chart_type": "bar", "x_axis": "segment", "y_axis": "amount", "aggregation": "avg", "filters": [{"column": "segment", "operator": "eq", "value": "A"}]})
        pd.testing.assert_frame_equal(self.frame, original)

    def test_chart_validation_rejects_removed_columns_and_negative_pie_values(self):
        with self.assertRaisesRegex(VisualizationError, "unavailable"):
            VisualizationService.build(self.frame, {"chart_type": "bar", "x_axis": "removed", "y_axis": "amount"})
        frame = self.frame.copy()
        frame["amount"] = [-1, 2, 3, 4]
        with self.assertRaisesRegex(VisualizationError, "negative"):
            VisualizationService.build(frame, {"chart_type": "pie", "x_axis": "segment", "y_axis": "amount", "aggregation": "sum"})

    def test_heatmap_excludes_constant_numeric_fields(self):
        result = VisualizationService.build(self.frame, {"chart_type": "heatmap"})
        self.assertNotIn("constant", result["columns"])
        self.assertGreaterEqual(len(result["columns"]), 2)
        self.assertEqual(result["metadata"]["correlation_method"], "pearson")

    def test_histogram_and_bounded_scatter_use_actual_values(self):
        histogram = VisualizationService.build(self.frame, {"chart_type": "histogram", "x_axis": "amount", "bins": 5})
        self.assertEqual(sum(row["count"] for row in histogram["data"]), 4)
        scatter = VisualizationService.build(self.frame, {"chart_type": "scatter", "x_axis": "amount", "y_axis": "ratio", "limit": 2})
        self.assertEqual(len(scatter["data"]), 2)
        self.assertTrue(scatter["metadata"]["sampled"])

    def test_series_percent_and_targets_are_validated(self):
        result = VisualizationService.build(self.frame, {"chart_type": "stacked_bar_100", "x_axis": "period", "series": "segment", "y_axis": "amount", "aggregation": "sum"})
        self.assertTrue(np.isclose(result["data"][0]["A"], 10 / 30 * 100))
        with self.assertRaisesRegex(VisualizationError, "user-selected"):
            VisualizationService.build(self.frame, {"chart_type": "target_actual", "x_axis": "segment", "y_axis": "amount"})

    def test_aggregate_calculated_measure_uses_safe_formula_and_grouping(self):
        measures = [{"name": "Average Amount per Target", "formula": "SUM(amount) / SUM(target)"}]
        result = VisualizationService.build(self.frame, {"chart_type": "bar", "x_axis": "segment", "y_axis": "Average Amount per Target", "aggregation": "avg"}, measures=measures)
        self.assertTrue(np.isclose(result["data"][0]["value"], 1.0))
        recommendations = ChartRecommender.recommend(self.frame.drop(columns=["amount", "target", "ratio", "constant"]), objective="monitor_kpis", measures=measures)
        self.assertEqual(recommendations["recommendations"][0]["measure"], "Average Amount per Target")
        malicious = [{"name": "Unsafe", "formula": "__import__('os').system('echo bad')"}]
        with self.assertRaises(VisualizationError):
            VisualizationService.build(self.frame, {"chart_type": "kpi", "y_axis": "Unsafe", "aggregation": "avg"}, measures=malicious)


if __name__ == "__main__":
    unittest.main()
