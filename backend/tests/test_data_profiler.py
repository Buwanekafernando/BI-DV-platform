import json
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

from services.data_profiler import DataProfiler


class DataProfilerTests(unittest.TestCase):
    def column(self, profile, name):
        return next(item for item in profile["columns"] if item["name"] == name)

    def test_numeric_statistics_histogram_and_outliers(self):
        profile = DataProfiler.profile_dataframe(pd.DataFrame({"measure": [1, 2, 3, 4, 100]}))
        stats = self.column(profile, "measure")["statistics"]
        self.assertEqual(stats["count"], 5)
        self.assertEqual(stats["mean"], 22)
        self.assertEqual(stats["median"], 3)
        self.assertEqual(stats["quartiles"]["q1"], 2)
        self.assertEqual(stats["quartiles"]["q3"], 4)
        self.assertEqual(stats["iqr_outlier_count"], 1)
        self.assertEqual(stats["outlier_observations"][0]["value"], 100)
        self.assertEqual(sum(stats["histogram"]["counts"]), 5)
        self.assertEqual(profile["data_quality"]["score"], 100)

    def test_missing_empty_duplicate_and_quality_components(self):
        frame = pd.DataFrame({"amount": [1, None, 1, 3], "group": ["A", "", "A", "B"]})
        profile = DataProfiler.profile_dataframe(frame)
        self.assertEqual(profile["missing_value_count"], 2)
        self.assertEqual(profile["duplicate_row_count"], 1)
        # Two missing cells share a single row, so they affect one incomplete row.
        self.assertEqual(profile["complete_row_count"], 3)
        self.assertEqual(profile["incomplete_row_count"], 1)
        self.assertEqual(profile["data_quality"]["components"]["completeness"], 75)
        self.assertEqual(profile["data_quality"]["components"]["row_uniqueness"], 75)
        self.assertEqual(profile["data_quality"]["score"], 75)
        missing_issue = next(issue for issue in profile["potential_issues"] if issue["scope"] == "dataset")
        self.assertEqual(missing_issue["issue_type"], "missing_values")
        self.assertEqual(missing_issue["affected_count"], 2)
        self.assertEqual(missing_issue["affected_percentage"], 25)
        self.assertEqual(missing_issue["affected_unit"], "cells")
        self.assertTrue(missing_issue["detection_method"])
        self.assertEqual(missing_issue["supporting_statistics"]["total_cells"], 8)

    def test_semantic_types_dates_constants_and_identifier_candidates(self):
        frame = pd.DataFrame({
            "numeric_text": [str(value) for value in range(9)] + ["invalid"],
            "status_flag": ["yes", "no"] * 5,
            "event_time": [
                "2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05",
                "2024-01-06", "2024-01-07", "2024-01-08", "2024-01-09", "bad",
            ],
            "fixed": ["only"] * 10,
            "reference": [f"ref-{value}" for value in range(10)],
        })
        profile = DataProfiler.profile_dataframe(frame)
        self.assertEqual(self.column(profile, "numeric_text")["semantic_type"], "numeric_string")
        self.assertEqual(self.column(profile, "status_flag")["semantic_type"], "boolean")
        date_column = self.column(profile, "event_time")
        self.assertEqual(date_column["semantic_type"], "datetime")
        self.assertEqual(date_column["date_analysis"]["invalid_date_count"], 1)
        date_issue = next(issue for issue in profile["potential_issues"] if issue["issue_type"] == "invalid_dates")
        self.assertEqual(date_issue["affected_count"], 1)
        self.assertEqual(date_issue["affected_percentage"], 10)
        self.assertIn("date_valid_ratio", date_issue["supporting_statistics"])
        self.assertTrue(self.column(profile, "fixed")["is_constant"])
        self.assertFalse(self.column(profile, "reference")["is_potential_identifier"])

    def test_high_cardinality_identifier_threshold(self):
        frame = pd.DataFrame({"reference": [f"ref-{value}" for value in range(50)]})
        column = self.column(DataProfiler.profile_dataframe(frame), "reference")
        self.assertTrue(column["is_potential_identifier"])
        self.assertTrue(column["is_high_cardinality"])

    def test_mixed_type_issue_reports_exact_nonmatching_values(self):
        profile = DataProfiler.profile_dataframe(pd.DataFrame({"mixed_value": ["1", "2", "unknown"]}))
        column = self.column(profile, "mixed_value")
        issue = next(issue for issue in profile["potential_issues"] if issue["issue_type"] == "mixed_type")
        self.assertEqual(column["semantic_type"], "mixed")
        self.assertEqual(issue["affected_count"], 1)
        self.assertEqual(issue["affected_percentage"], 33.33)
        self.assertEqual(issue["supporting_statistics"]["type_consistency_ratio"], 2 / 3)

    def test_non_finite_values_are_signaled_and_excluded_from_numeric_statistics(self):
        profile = DataProfiler.profile_dataframe(pd.DataFrame({"measure": [1.0, np.inf, 3.0]}))
        column = self.column(profile, "measure")
        issue = next(issue for issue in profile["potential_issues"] if issue["issue_type"] == "non_finite_values")
        self.assertEqual(column["statistics"]["count"], 2)
        self.assertEqual(column["statistics"]["mean"], 2)
        self.assertEqual(issue["affected_count"], 1)
        self.assertEqual(issue["affected_percentage"], 33.33)

    def test_profile_reader_respects_cell_limit_before_loading_full_file(self):
        calls = []

        def fake_read_csv(_path, *, low_memory=False, nrows=None):
            calls.append(nrows)
            if nrows == 0:
                return pd.DataFrame(columns=["left", "right"])
            return pd.DataFrame({"left": [1, 2, 3], "right": [4, 5, 6]})

        with patch.object(DataProfiler, "MAX_PROFILE_CELLS", 4), \
                patch.object(DataProfiler, "MAX_PROFILE_ROWS", 100), \
                patch("services.data_profiler.pd.read_csv", side_effect=fake_read_csv):
            with self.assertRaisesRegex(DataProfiler.ProfileLimitExceeded, "dataset cells"):
                DataProfiler.profile_dataset("synthetic.csv")
        self.assertEqual(calls, [0, 3])

    def test_category_distribution_and_format_variants(self):
        profile = DataProfiler.profile_dataframe(pd.DataFrame({"segment": ["Retail", " retail ", "RETAIL", "Online"]}), category_limit=2)
        column = self.column(profile, "segment")
        self.assertEqual(len(column["distribution"]["values"]), 2)
        self.assertEqual(column["category_format_analysis"]["affected_row_count"], 3)
        self.assertEqual(column["statistics"]["maximum_text_length"], 8)

    def test_correlations_are_bounded_and_have_pair_counts(self):
        x = np.arange(1, 11, dtype=float)
        frame = pd.DataFrame({"x": x, "positive": 2 * x, "negative": -x, "constant": np.ones(10)})
        result = DataProfiler.correlation_analysis(frame, method="both")
        self.assertAlmostEqual(result["methods"]["pearson"]["x"]["positive"], 1.0)
        self.assertAlmostEqual(result["methods"]["spearman"]["x"]["negative"], -1.0)
        self.assertEqual(result["pairwise_observation_counts"]["x"]["positive"], 10)
        self.assertTrue(any(pair["direction"] == "negative" for pair in result["strong_correlations"]["pearson"]))
        self.assertIsNone(result["methods"]["pearson"]["x"]["constant"])

    def test_empty_small_and_json_finite_responses(self):
        frames = (pd.DataFrame(), pd.DataFrame({"empty": pd.Series(dtype=float)}), pd.DataFrame({"single": [1]}))
        for frame in frames:
            result = DataProfiler.profile_dataframe(frame)
            self.assertTrue(json.dumps(result, allow_nan=False))
            self.assertIn("data_quality", result)

    def test_large_profiles_limit_categories_and_sample_correlations(self):
        rows = 60_000
        frame = pd.DataFrame({
            "left": np.arange(rows, dtype=float),
            "right": np.arange(rows, dtype=float) * 3,
            "label": [f"category-{index}" for index in range(rows)],
        })
        result = DataProfiler.profile_dataframe(frame, category_limit=7)
        label = self.column(result, "label")
        self.assertEqual(len(label["distribution"]["values"]), 7)
        self.assertEqual(len(label["sample_values"]), 5)
        correlations = DataProfiler.correlation_analysis(frame)
        self.assertTrue(correlations["methodology"]["sampled"])
        self.assertEqual(correlations["methodology"]["sample_rows"], DataProfiler.CORRELATION_SAMPLE_ROWS)


if __name__ == "__main__":
    unittest.main()
