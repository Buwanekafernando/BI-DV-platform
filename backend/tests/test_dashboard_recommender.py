import unittest

import pandas as pd

from services.dashboard_recommender import DashboardRecommender
from services.visualization_service import VisualizationService


class DashboardRecommenderTests(unittest.TestCase):
    def setUp(self):
        self.frame = pd.DataFrame({
            "period": pd.to_datetime(["2025-01-01", "2025-02-01", "2025-03-01", "2025-04-01"]),
            "segment": ["A", "B", "A", "C"],
            "amount_value": [10.0, 12.0, 18.0, 25.0],
            "record_key": ["0001", "0002", "0003", "0004"],
        })

    def recommend(self, **changes):
        args = {"dataset_id": "dataset-1", "industry": "general_business", "purpose": "executive_management", "objectives": ["performance_monitoring", "trend_analysis"], "audience": "senior_management", "detail": "balanced", "layout": "recommended", "theme": "Corporate Light", "dataset_view": "original"}
        args.update(changes)
        return DashboardRecommender.recommend(self.frame, **args)

    def test_blueprint_is_deterministic_and_uses_dynamic_fields(self):
        first = self.recommend()
        second = self.recommend()
        self.assertEqual(first, second)
        serialized = str(first)
        self.assertIn("amount_value", serialized)
        self.assertFalse(any(item.get("configuration", {}).get("y_axis") == "record_key" for item in first["components"]))
        self.assertTrue(all(item.get("configuration", {}).get("dataset_view") == "original" for item in first["components"] if item.get("component_type") == "chart"))
        self.assertEqual(first["dataset_summary"]["view"], "original")
        self.assertEqual(first["version"], 1)

    def test_preferences_change_layout_theme_and_recommendation_priorities(self):
        result = self.recommend(industry="healthcare", purpose="operational_performance", audience="business_analysts", detail="detailed", layout="detailed_reporting", theme="Executive Dark")
        self.assertEqual(result["preferences"]["industry"], "healthcare")
        self.assertEqual(result["preferences"]["theme"], "Executive Dark")
        self.assertTrue(result["title"].startswith("Healthcare"))
        self.assertGreaterEqual(len(result["components"]), 1)
        self.assertTrue(any(item["suitability_score"] >= 0 for item in result["components"] if "suitability_score" in item))

    def test_only_safe_row_count_is_unconfirmed_and_no_target_is_invented(self):
        result = self.recommend()
        count = next(item for item in result["components"] if item["component_type"] == "kpi")
        self.assertEqual(count["configuration"]["kpi_metric"], "row_count")
        self.assertFalse(count["requires_user_confirmation"])
        self.assertFalse(any("target_value" in item["configuration"] for item in result["components"]))

    def test_row_count_kpi_data_path_counts_rows_without_a_measure(self):
        result = VisualizationService.build(self.frame, {"chart_type": "kpi", "aggregation": "count", "kpi_metric": "row_count"})
        self.assertEqual(result["data"], [{"value": 4}])

    def test_text_contains_dashboard_filter_uses_literal_matching(self):
        result = VisualizationService.build(self.frame, {"chart_type": "table", "filters": [{"column": "segment", "operator": "contains", "value": "a"}]})
        self.assertEqual(len(result["data"]), 2)

    def test_blank_layout_and_small_empty_dataset_are_supported(self):
        blank = self.recommend(layout="blank")
        self.assertEqual(blank["components"], [])
        empty = DashboardRecommender.recommend(pd.DataFrame(), dataset_id="empty", layout="blank")
        self.assertEqual(empty["dataset_summary"]["row_count"], 0)
        self.assertTrue(empty["warnings"])

    def test_report_recommendations_are_blueprints_only_and_reference_dashboard_content(self):
        dashboard = {"id": "dash-1", "charts": [{"chart_type": "kpi", "title": "Average amount_value"}, {"chart_type": "line", "title": "Trend", "objective": "analyze_trends"}, {"chart_type": "waterfall", "title": "Contribution", "objective": "financial_contributions"}, {"chart_type": "table", "title": "Details"}], "layout": {"dashboard_config": {"purpose": "financial_performance", "industry": "banking_finance", "audience": "senior_management"}, "theme": {"name": "BOC Banking"}}}
        result = DashboardRecommender.report_recommendations(dashboard)
        self.assertFalse(result["generation_available"])
        self.assertTrue(any(item["type"] == "financial_performance" for item in result["recommendations"]))
        self.assertTrue(any(item["type"] == "operational_efficiency" for item in result["recommendations"]))
        self.assertTrue(all(item["chart_references"] for item in result["recommendations"]))

    def test_invalid_preferences_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "Unsupported industry"):
            self.recommend(industry="banking column")

    def test_dashboard_wizard_and_chart_engine_objective_keys_are_accepted(self):
        wizard = self.recommend(objectives=["category_comparison", "trend_analysis"])
        chart_engine = self.recommend(objectives=["compare_categories", "analyze_trends"])
        self.assertEqual(wizard["preferences"]["objectives"], ["category_comparison", "trend_analysis"])
        self.assertTrue(wizard["components"])
        self.assertTrue(chart_engine["components"])


if __name__ == "__main__":
    unittest.main()
