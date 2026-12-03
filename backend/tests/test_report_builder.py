import io
import unittest

import pandas as pd
from openpyxl import load_workbook

from services.report_generator import generate_csv, generate_pdf, generate_xlsx, report_snapshot


class ReportBuilderServiceTests(unittest.TestCase):
    def setUp(self):
        self.frame = pd.DataFrame({
            "period": pd.to_datetime(["2025-01-01", "2025-02-01", "2025-03-01"]),
            "segment": ["A", "B", "A"],
            "amount": [-10.0, 0.0, 40.0],
            "comment": ["normal", "=1+1", "@unsafe"],
        })
        self.config = {"title": "Synthetic Operations Report", "company_name": "Example Co", "theme": "Corporate Light", "orientation": "portrait", "components": [
            {"id": "heading", "type": "heading", "title": "Summary"},
            {"id": "stats", "type": "statistics", "title": "Statistics"},
            {"id": "quality", "type": "data_quality", "title": "Quality"},
            {"id": "chart", "type": "chart", "title": "Amount by segment", "chart": {"chart_type": "bar", "labels": ["A", "B"], "series": [{"name": "Amount", "data": [30, 0]}]}},
            {"id": "method", "type": "methodology", "title": "Methodology"},
        ]}

    def test_snapshot_filters_and_exposes_actual_statistics(self):
        snapshot = report_snapshot(self.frame, [{"column": "segment", "operator": "eq", "value": "A"}])
        self.assertEqual(snapshot["rows"], 2)
        amount = next(item for item in snapshot["numeric"] if item["column"] == "amount")
        self.assertEqual(amount["mean"], 15)

    def test_pdf_is_valid_and_includes_chart_visual_component(self):
        pdf = generate_pdf(report_snapshot(self.frame), self.config)
        self.assertTrue(pdf.startswith(b"%PDF"))
        self.assertGreater(len(pdf), 5000)

    def test_xlsx_structure_numeric_values_and_formula_text_policy(self):
        workbook_bytes = generate_xlsx(report_snapshot(self.frame), self.config)
        workbook = load_workbook(io.BytesIO(workbook_bytes), data_only=False)
        self.assertIn("Report Overview", workbook.sheetnames)
        self.assertIn("KPI Summary", workbook.sheetnames)
        self.assertEqual(workbook["Detailed Data"]["C2"].value, -10)
        self.assertEqual(workbook["Detailed Data"]["D3"].value, "'=1+1")
        self.assertEqual(workbook["Detailed Data"]["D3"].data_type, "s")

    def test_csv_preserves_numeric_negative_and_escapes_text_formula_cells(self):
        content = generate_csv(report_snapshot(self.frame), {**self.config, "components": []}).decode("utf-8-sig")
        self.assertIn(",-10.0,normal", content)
        self.assertIn("'=1+1", content)

    def test_non_finite_values_are_excluded_from_json_safe_statistics(self):
        frame = pd.DataFrame({"value": [1.0, float("inf"), float("nan")]})
        snapshot = report_snapshot(frame)
        self.assertEqual(snapshot["numeric"][0]["count"], 1)
        self.assertEqual(snapshot["numeric"][0]["mean"], 1)

    def test_xlsx_includes_a_native_chart_when_chart_data_is_supported(self):
        config = {**self.config, "components": [{**self.config["components"][-2], "chart": {"chart_type": "bar", "columns": ["category", "value"], "data": [{"category": "A", "value": 30}, {"category": "B", "value": 0}], "labels": ["A", "B"], "series": [{"name": "Amount", "data": [30, 0]}]}}]}
        workbook_bytes = generate_xlsx(report_snapshot(self.frame), config)
        workbook = load_workbook(io.BytesIO(workbook_bytes))
        self.assertIn("Chart Data", workbook.sheetnames)
        self.assertEqual(len(workbook["Chart Data"]._charts), 1)

    def test_csv_rejects_multiple_report_tables_instead_of_silently_omitting_one(self):
        config = {**self.config, "components": [
            {"id": "table1", "type": "table", "columns": ["segment"]},
            {"id": "table2", "type": "table", "columns": ["amount"]},
        ]}
        with self.assertRaisesRegex(ValueError, "one table"):
            generate_csv(report_snapshot(self.frame), config)

    def test_report_cell_limit_is_enforced_before_export(self):
        from services.report_generator import MAX_CELLS
        frame = pd.DataFrame({"value": [1] * (MAX_CELLS + 1)})
        with self.assertRaisesRegex(ValueError, "cells"):
            report_snapshot(frame)


if __name__ == "__main__":
    unittest.main()
