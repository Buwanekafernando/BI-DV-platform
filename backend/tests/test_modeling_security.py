import tempfile
import unittest

import pandas as pd

from models.schemas import AggregationRequest, AggregationType, QueryRequest
from services.query_engine import QueryEngine


class SafeMeasureEvaluationTests(unittest.TestCase):
    def test_aggregate_measure_evaluates_from_precomputed_aggregations(self):
        frame = pd.DataFrame({"Revenue_sum": [120.0], "Units_sum": [30.0]})
        result = QueryEngine._evaluate_aggregate_measures(
            frame,
            [{"name": "Average unit value", "formula": "SUM(Revenue) / SUM(Units)"}],
        )
        self.assertEqual(result.loc[0, "Average unit value"], 4.0)

    def test_aggregate_measure_rejects_calls_and_unknown_names(self):
        frame = pd.DataFrame({"Revenue_sum": [120.0]})
        with self.assertRaisesRegex(ValueError, "allow only supported aggregate calls"):
            QueryEngine._evaluate_aggregate_measures(
                frame,
                [{"name": "Unsafe", "formula": "SUM(Revenue) + __import__('os').getcwd()"}],
            )
        with self.assertRaisesRegex(ValueError, "Aggregate input is unavailable"):
            QueryEngine._evaluate_aggregate_measures(
                frame,
                [{"name": "Missing", "formula": "SUM(Unknown)"}],
            )

    def test_query_engine_supports_arithmetic_inside_aggregate_using_safe_parser(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".csv", encoding="utf-8", newline="", delete=False) as source:
            source.write("Unit Price,Quantity\n2,3\n4,5\n")
            path = source.name
        try:
            query = QueryRequest(aggregations=[AggregationRequest(column="Extended total", function=AggregationType.SUM)])
            result = QueryEngine.execute_query(
                path,
                query,
                measures=[{"name": "Extended total", "formula": "SUM(`Unit Price` * Quantity)"}],
            )
            self.assertEqual(result["data"][0]["Extended total"], 26)
        finally:
            import os
            os.unlink(path)

    def test_query_engine_rejects_unsafe_arithmetic_inside_aggregate(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".csv", encoding="utf-8", newline="", delete=False) as source:
            source.write("amount\n10\n")
            path = source.name
        try:
            query = QueryRequest(aggregations=[AggregationRequest(column="Unsafe", function=AggregationType.SUM)])
            with self.assertRaises(ValueError):
                QueryEngine.execute_query(
                    path,
                    query,
                    measures=[{"name": "Unsafe", "formula": "SUM(__import__('os').getcwd())"}],
                )
        finally:
            import os
            os.unlink(path)


if __name__ == "__main__":
    unittest.main()
