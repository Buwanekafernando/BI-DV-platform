import unittest

import pandas as pd

from services.preprocessing_recommender import PreprocessingRecommender
from services.transformation_service import TransformationError, TransformationService


class TransformationServiceTests(unittest.TestCase):
    def test_imputation_methods_and_sequential_preview(self):
        source = pd.DataFrame({"amount": [1.0, None, 3.0], "label": ["A", "", "B"]})
        steps = [
            {"type": "impute", "params": {"column": "amount", "method": "median"}},
            {"type": "normalize_text", "params": {"column": "label", "trim": True, "empty_to_missing": True, "case": "lower"}},
        ]
        result = TransformationService.apply_transformations(source, steps)
        self.assertEqual(result["amount"].tolist(), [1.0, 2.0, 3.0])
        self.assertEqual(result["label"].iloc[0], "a")
        self.assertTrue(pd.isna(result["label"].iloc[1]))
        self.assertTrue(pd.isna(source["amount"].iloc[1]))

    def test_conversion_reports_failures_and_keeps_identifier_zeros(self):
        source = pd.DataFrame({"code": ["001", "002"], "measure": ["1.2", "bad"]})
        result = TransformationService.apply_step(source, {"type": "convert_type", "params": {"column": "code", "target_type": "text"}})
        self.assertEqual(result["code"].tolist(), ["001", "002"])
        with self.assertRaisesRegex(TransformationError, "1 existing values"):
            TransformationService.apply_step(source, {"type": "convert_type", "params": {"column": "measure", "target_type": "numeric"}})
        allowed = TransformationService.apply_step(source, {"type": "convert_type", "params": {"column": "measure", "target_type": "numeric", "allow_failures": True}})
        self.assertTrue(pd.isna(allowed["measure"].iloc[1]))

    def test_locale_number_explicit_date_boolean_and_identifier_formats(self):
        frame = pd.DataFrame({"amount": ["1.234,50", "20,00"], "date": ["31/12/2024", "01/01/2025"], "flag": ["yes", "FALSE"], "code": ["001", "010"]})
        numeric = TransformationService.apply_step(frame, {"type": "convert_type", "params": {"column": "amount", "target_type": "numeric", "decimal_separator": ",", "thousands_separator": "."}})
        dates = TransformationService.apply_step(numeric, {"type": "convert_type", "params": {"column": "date", "target_type": "datetime", "format": "%d/%m/%Y"}})
        boolean = TransformationService.apply_step(dates, {"type": "convert_type", "params": {"column": "flag", "target_type": "boolean"}})
        self.assertAlmostEqual(boolean["amount"].iloc[0], 1234.5)
        self.assertEqual(str(boolean["date"].iloc[0].date()), "2024-12-31")
        self.assertEqual(boolean["flag"].tolist(), [True, False])
        self.assertEqual(boolean["code"].tolist(), ["001", "010"])

    def test_explicit_row_removal_ordered_fill_and_category_mapping(self):
        frame = pd.DataFrame({"order": [2, 1, 3], "value": [None, 5.0, None], "category": ["Retail ", "retail", "Online"]})
        filled = TransformationService.apply_step(frame, {"type": "fill_ordered", "params": {"column": "value", "direction": "forward", "order_by": "order"}})
        self.assertEqual(filled["value"].tolist(), [5.0, 5.0, 5.0])
        mapped = TransformationService.apply_step(frame, {"type": "map_categories", "params": {"column": "category", "mapping": {"Retail ": "Retail", "retail": "Retail"}}})
        self.assertEqual(mapped["category"].tolist(), ["Retail", "Retail", "Online"])
        removed = TransformationService.apply_step(frame, {"type": "drop_rows", "params": {"columns": ["value"], "where": "any_missing"}})
        self.assertEqual(len(removed), 1)

    def test_duplicate_selection_and_review(self):
        frame = pd.DataFrame({"key": ["a", "a", "b"], "value": [1, 2, 1]})
        exact = TransformationService.apply_step(frame, {"type": "drop_duplicates", "params": {"keep": "first"}})
        key_based = TransformationService.apply_step(frame, {"type": "drop_duplicates", "params": {"columns": ["key"], "keep": "last"}})
        self.assertEqual(len(exact), 3)
        self.assertEqual(key_based["value"].tolist(), [2, 1])

    def test_legacy_saved_definitions_remain_supported_but_expression_is_restricted(self):
        frame = pd.DataFrame({"Unit Price": [2, 4], "units": [3, 5]})
        legacy = [
            {"type": "rename", "params": {"columns": {"units": "quantity"}}},
            {"type": "derived_column", "params": {"name": "Revenue", "formula": "Unit Price * quantity"}},
        ]
        result = TransformationService.apply_transformations(frame, legacy)
        self.assertEqual(result["Revenue"].tolist(), [6, 20])
        with self.assertRaises(TransformationError):
            TransformationService.apply_step(frame, {"type": "derived_column", "params": {"name": "bad", "formula": "__import__('os').system('whoami')"}})

    def test_invalid_steps_fail_the_whole_sequence_without_partial_result(self):
        frame = pd.DataFrame({"x": [1, 2]})
        with self.assertRaisesRegex(TransformationError, "Step 2"):
            TransformationService.apply_transformations(frame, [
                {"type": "round", "params": {"column": "x", "decimals": 0}},
                {"type": "drop", "params": {"columns": ["missing"]}},
            ])
        self.assertEqual(frame["x"].tolist(), [1, 2])

    def test_outlier_flag_scale_and_log_domain_validation(self):
        frame = pd.DataFrame({"value": [1, 2, 3, 4, 100]})
        flagged = TransformationService.apply_step(frame, {"type": "flag_outliers", "params": {"column": "value"}})
        self.assertEqual(flagged["value_outlier"].sum(), 1)
        scaled = TransformationService.apply_step(frame, {"type": "scale", "params": {"column": "value", "method": "robust"}})
        self.assertTrue(abs(float(scaled["value"].median())) < 1e-10)
        with self.assertRaisesRegex(TransformationError, "strictly positive"):
            TransformationService.apply_step(pd.DataFrame({"value": [0, 1]}), {"type": "log_transform", "params": {"column": "value"}})

    def test_recommendations_are_data_driven_and_explainable(self):
        result = PreprocessingRecommender.recommend(pd.DataFrame({"measure": [1.0, None, 100.0], "category": [" Retail", "retail", "Online"]}))
        missing = next(item for item in result["recommendations"] if item["issue_type"] == "missing_values")
        self.assertEqual(missing["technique"], "impute_median")
        self.assertIn("Median imputation", missing["explanation"])
        category = next(item for item in result["recommendations"] if item["issue_type"] == "inconsistent_category_formatting")
        self.assertTrue(category["manual_review_required"])
        self.assertIn("not calibrated probabilities", result["note"])


if __name__ == "__main__":
    unittest.main()
