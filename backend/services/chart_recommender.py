"""Heuristic, explainable chart suggestions based on live dataset profiles."""

from __future__ import annotations

from typing import Any

import pandas as pd

from services.data_profiler import DataProfiler


class ChartRecommender:
    OBJECTIVES = {
        "compare_categories", "analyze_trends", "understand_proportions", "analyze_distributions",
        "identify_relationships", "monitor_kpis", "analyze_composition", "financial_contributions",
        "analyze_process_stages", "explore_data",
    }
    SCORE_WEIGHTS = {"type_compatibility": 30, "objective_compatibility": 25, "readability": 20, "missing_impact": 10, "observations": 10, "backend_support": 5}

    @classmethod
    def recommend(cls, frame: pd.DataFrame, *, objective: str | None = None, objectives: list[str] | None = None,
                  measures: list[dict] | None = None, profile: dict[str, Any] | None = None) -> dict[str, Any]:
        if objective and objective not in cls.OBJECTIVES:
            raise ValueError(f"Objective must be one of: {', '.join(sorted(cls.OBJECTIVES))}")
        if objective and objectives is not None:
            raise ValueError("Pass either objective or objectives, not both")
        requested = set(objectives) if objectives is not None else ({objective} if objective else cls.OBJECTIVES)
        unknown = requested - cls.OBJECTIVES
        if unknown: raise ValueError(f"Objectives must be selected from: {', '.join(sorted(cls.OBJECTIVES))}")
        profile = profile or DataProfiler.profile_dataframe(frame, category_limit=20, column_limit=None)
        correlations = DataProfiler.correlation_analysis(frame, method="pearson") if "identify_relationships" in requested and len(profile["numeric_columns"]) >= 2 else None
        columns = {item["name"]: item for item in profile["columns"]}
        dimensions = [name for name, item in columns.items() if item["semantic_type"] in {"categorical", "boolean", "datetime", "text"} and not item["is_constant"] and not item["is_potential_identifier"]]
        numeric = [name for name, item in columns.items() if item["semantic_type"] in {"integer", "decimal", "numeric_string"} and not item["is_constant"] and not item["is_potential_identifier"]]
        aggregate_measures = [measure["name"] for measure in measures or [] if measure.get("name") and measure.get("formula") and measure["name"] not in frame.columns and any(token in measure["formula"].upper() for token in ("SUM(", "AVG(", "MEAN(", "COUNT(", "MIN(", "MAX(", "MEDIAN(", "STD("))]
        chart_measures = numeric + aggregate_measures
        dates = [name for name in profile["date_columns"] if name in columns]
        rows = len(frame)
        recommendations = []

        def add(chart_type, purpose, dimension=None, measure=None, aggregation="count", series=None, *, type_score=100, objective_score=100, readability=100, warnings=None, evidence=None, extra=None):
            base = {
                "type_compatibility": type_score,
                "objective_compatibility": objective_score,
                "readability": readability,
                "missing_impact": 100,
                "observations": min(100, round(rows / 10)) if rows else 0,
                "backend_support": 100,
            }
            if dimension in columns:
                missing = columns[dimension]["missing_percentage"] or 0
                base["missing_impact"] = max(0, round(100 - min(100, missing)))
            if measure in columns:
                missing = columns[measure]["missing_percentage"] or 0
                base["missing_impact"] = min(base["missing_impact"], max(0, round(100 - min(100, missing))))
            weighted = sum(base[key] * weight for key, weight in cls.SCORE_WEIGHTS.items()) / sum(cls.SCORE_WEIGHTS.values())
            score = max(0, min(100, round(weighted)))
            config = {"version": 1, "chart_type": chart_type, "dataset_view": "transformed", "objective": purpose, "x_axis": dimension, "y_axis": measure, "aggregation": aggregation, "series": series, "title_mode": "auto", "top_n": 12, "sort_order": "desc"}
            if extra: config.update(extra)
            title = cls._suggested_title(chart_type, dimension, measure, aggregation, columns)
            recommendations.append({
                "id": f"{chart_type}:{purpose}:{dimension or 'all'}:{measure or 'count'}:{series or 'none'}",
                "chart_type": chart_type, "suggested_title": title, "objective": purpose,
                "dimension": dimension, "measure": measure, "x_axis": dimension, "y_axis": measure,
                "aggregation": aggregation, "series": series, "date_granularity": None,
                "sort_order": "desc", "top_n": 12, "suitability_score": score,
                "score_components": base, "score_formula": "Weighted mean of component scores using score_weights; heuristic ranking, not a probability.",
                "explanation": cls._explanation(chart_type, purpose, dimension, measure, aggregation, columns),
                "supporting_evidence": cls._evidence(dimension, measure, columns, correlations),
                "warnings": warnings or [], "configuration": config,
            })

        if "compare_categories" in requested:
            for dimension in dimensions[:8]:
                cardinality = columns[dimension]["unique_count"]
                for measure in chart_measures[:8]:
                    agg = "avg"
                    note = ["Average is used as a conservative default; confirm additive meaning before switching to sum."]
                    add("bar", "compare_categories", dimension, measure, agg, warnings=note,
                        readability=100 if cardinality <= 20 else 75,
                        extra={"sorting": "desc", "top_n": 12})
                    if cardinality <= 10:
                        add("grouped_bar", "compare_categories", dimension, measure, agg,
                            series=next((candidate for candidate in dimensions if candidate != dimension and columns[candidate]["unique_count"] <= 8), None),
                            readability=100 if cardinality <= 8 else 75,
                            warnings=note)
            for dimension in dimensions[:6]:
                add("bar", "compare_categories", dimension, None, "count", readability=100 if columns[dimension]["unique_count"] <= 20 else 65)

        if "analyze_trends" in requested:
            for dimension in dates + [name for name in numeric if name not in dates][:4]:
                for measure in chart_measures[:8]:
                    if dimension == measure: continue
                    add("line", "analyze_trends", dimension, measure, "avg",
                        warnings=[] if dimension in dates or pd.api.types.is_numeric_dtype(frame[dimension]) else ["A trend needs meaningful order; categorical fields are not recommended as time axes."],
                        readability=100 if dimension in dates else 70,
                        extra={"date_granularity": "month" if dimension in dates else None, "sort_order": "data_order"})

        if "understand_proportions" in requested or "analyze_composition" in requested:
            for dimension in dimensions:
                count = columns[dimension]["unique_count"]
                if count <= 8:
                    add("donut", "understand_proportions" if "understand_proportions" in requested else "analyze_composition", dimension, None, "count", readability=100 if count <= 6 else 80,
                        warnings=["Category shares are based on row counts; they are not business amounts."])
                    add("pie", "understand_proportions", dimension, None, "count", readability=100 if count <= 6 else 75,
                        warnings=["Pie charts are restricted to eight categories and show non-negative row-count shares, not business amounts."])
                if count <= 30:
                    add("treemap", "analyze_composition", dimension, None, "count", readability=90)

        if "analyze_distributions" in requested:
            for measure in numeric[:8]:
                add("histogram", "analyze_distributions", None, measure, "none", readability=100,
                    extra={"bins": 20})
                add("box_plot", "analyze_distributions", None, measure, "none", readability=85)
                for dimension in dimensions[:3]:
                    add("box_plot", "analyze_distributions", dimension, measure, "none", readability=80 if columns[dimension]["unique_count"] <= 20 else 60)

        if "identify_relationships" in requested:
            for index, left in enumerate(numeric[:10]):
                for right in numeric[index + 1:10]:
                    corr = None
                    if correlations:
                        corr = correlations["methods"]["pearson"].get(left, {}).get(right)
                    evidence = {"pearson_correlation": corr, "interpretation": "Association does not establish causation."}
                    add("scatter", "identify_relationships", left, right, "none", type_score=100,
                        objective_score=100, readability=85, evidence=evidence,
                        warnings=["Points are limited and deterministically sampled for large datasets.", "Correlation does not establish causation."])

        if "monitor_kpis" in requested:
            for measure in chart_measures[:8]:
                add("kpi", "monitor_kpis", None, measure, "avg", warnings=["Average is a conservative default; choose a different aggregation only when its meaning is clear."])

        if "financial_contributions" in requested:
            for dimension in dimensions[:6]:
                for measure in numeric[:4]:
                    add("waterfall", "financial_contributions", dimension, measure, "sum", objective_score=85,
                        warnings=["Sum is shown because the financial-contribution objective was explicitly selected; confirm that the measure represents additive contributions.", "Negative values are shown as decreases; this chart does not infer targets."])

        if "analyze_process_stages" in requested:
            for dimension in dimensions:
                if columns[dimension]["unique_count"] <= 12:
                    for measure in numeric[:4]:
                        add("funnel", "analyze_process_stages", dimension, measure, "sum", readability=85,
                            warnings=["Supply or confirm an explicit stage order; source row order is not treated as process order."])

        if "explore_data" in requested:
            add("table", "explore_data", None, None, "none", readability=100,
                warnings=["Tabular preview is bounded to prevent unbounded responses."])
            if len(numeric) >= 2:
                add("heatmap", "identify_relationships", None, None, "none", readability=85,
                    warnings=["Pearson correlation excludes constant columns and can be sampled for large datasets.", "Correlation does not establish causation."])

        # Remove duplicates across broad objective selection, retain the strongest deterministic candidate.
        deduplicated = {}
        for item in recommendations:
            key = (item["chart_type"], item["objective"], item["dimension"], item["measure"], item["series"])
            if key not in deduplicated or item["suitability_score"] > deduplicated[key]["suitability_score"]:
                deduplicated[key] = item
        results = sorted(deduplicated.values(), key=lambda item: (-item["suitability_score"], item["chart_type"], item["dimension"] or "", item["measure"] or ""))[:100]
        return {
            "rows_analyzed": rows, "columns_analyzed": len(frame.columns), "dataset_profile": {"numeric_columns": profile["numeric_columns"], "categorical_columns": profile["categorical_columns"], "date_columns": profile["date_columns"], "constant_columns": profile["constant_columns"], "potential_identifier_columns": profile["potential_identifier_columns"]},
            "objective": objective, "recommendations": results, "score_weights": cls.SCORE_WEIGHTS,
            "score_formula": "Score = round(sum(component_score * component_weight) / sum(component_weights)); type compatibility 30%, objective compatibility 25%, readability/cardinality 20%, missing impact 10%, observations 10%, backend data-path support 5%. Scores are heuristic rankings, not calibrated probabilities.",
            "note": "Recommendations use current dataset statistics and available chart data paths. They do not infer business targets or establish business meaning.",
        }

    @staticmethod
    def _suggested_title(chart_type, dimension, measure, aggregation, columns):
        label = lambda value: str(value or "").replace("_", " ").strip()
        dimension_label, measure_label = label(dimension), label(measure)
        aggregation_label = {
            "sum": "Total", "avg": "Average", "median": "Median", "min": "Minimum",
            "max": "Maximum", "count": "Count of", "distinct_count": "Distinct count of",
            "std": "Standard deviation of", "percent_of_total": "Share of", "none": "",
        }.get(aggregation, label(aggregation).title())
        if chart_type == "histogram": return f"{measure_label or 'Measure'} Distribution"
        if chart_type == "box_plot": return f"{measure_label or 'Measure'} Distribution" + (f" by {dimension_label}" if dimension_label else "")
        if chart_type == "heatmap": return "Correlation Heatmap"
        if chart_type == "scatter": return f"{measure_label} vs {dimension_label}" if dimension_label and measure_label else "Scatter Plot"
        if chart_type == "bubble": return f"Bubble Plot of {measure_label} by {dimension_label}" if dimension_label and measure_label else "Bubble Plot"
        if chart_type in {"pie", "donut"} and dimension_label and not measure_label:
            return f"{'Pie' if chart_type == 'pie' else 'Donut'} Composition of {dimension_label}"
        if chart_type == "treemap" and dimension_label and not measure_label:
            return f"Treemap Composition of {dimension_label}"
        if chart_type == "waterfall" and dimension_label and measure_label:
            return f"Waterfall: {aggregation_label} {measure_label} by {dimension_label}"
        if chart_type == "funnel" and dimension_label and measure_label:
            return f"Funnel: {aggregation_label} {measure_label} by {dimension_label}"
        if chart_type in {"kpi", "gauge"}:
            if aggregation == "count" and not measure_label: return "Record Count"
            return " ".join(part for part in (aggregation_label, measure_label) if part) or "Key Metric"
        if chart_type in {"table", "summary_table", "pivot_table"}:
            return f"{dimension_label} Summary" if dimension_label else "Dataset Summary"
        if aggregation == "count" and not measure_label:
            return f"Record Count by {dimension_label}" if dimension_label else "Record Count"
        if not measure_label:
            return f"Explore {dimension_label}" if dimension_label else "Dataset Overview"
        value = " ".join(part for part in (aggregation_label, measure_label) if part)
        if not dimension_label: return value
        date_axis = columns.get(dimension, {}).get("semantic_type") == "datetime"
        relation = "over" if chart_type in {"line", "area", "stacked_area", "combo", "dual_axis"} and date_axis else "by"
        return f"{value} {relation} {dimension_label}"

    @staticmethod
    def _explanation(chart_type, objective, dimension, measure, aggregation, columns):
        if measure and measure not in columns:
            return f"Uses the saved calculated measure {measure}, evaluated from its explicit aggregate formula. Confirm the formula's analytical meaning."
        if chart_type == "pie" or chart_type == "donut": return f"Shows row-count composition across the {columns[dimension]['unique_count']} observed categories in {dimension}."
        if chart_type == "histogram": return f"Shows the observed numeric distribution of {measure} using 20 histogram bins."
        if chart_type == "box_plot": return f"Shows quartiles and spread for {measure}; unusual values remain observations for review."
        if chart_type == "scatter": return f"Plots paired observations for {dimension} and {measure} to explore relationships; it does not imply causation."
        if chart_type == "kpi": return f"Summarizes {measure} with the conservative {aggregation} aggregation; confirm its business meaning."
        if chart_type == "heatmap": return "Shows pairwise Pearson associations for eligible numeric columns; correlation does not establish causation."
        if chart_type == "table": return "Provides a bounded view of actual dataset values for exploration."
        if aggregation == "count" and dimension: return f"Counts observed rows in each of the {columns[dimension]['unique_count']} categories of {dimension}."
        if dimension and measure: return f"Compares {aggregation} {measure} across {columns[dimension]['unique_count']} observed values of {dimension}."
        return f"Supports the selected {objective.replace('_', ' ')} objective using available dataset fields."

    @staticmethod
    def _evidence(dimension, measure, columns, correlations):
        evidence = {}
        if dimension in columns:
            item = columns[dimension]
            evidence["dimension"] = {"semantic_type": item["semantic_type"], "unique_count": item["unique_count"], "missing_percentage": item["missing_percentage"]}
        if measure in columns:
            item = columns[measure]
            evidence["measure"] = {"semantic_type": item["semantic_type"], "unique_count": item["unique_count"], "missing_percentage": item["missing_percentage"], "skewness": (item.get("statistics") or {}).get("skewness")}
        if correlations and dimension in correlations["columns"] and measure in correlations["columns"]:
            evidence["pearson_correlation"] = correlations["methods"]["pearson"].get(dimension, {}).get(measure)
        return evidence
