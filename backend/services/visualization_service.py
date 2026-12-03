"""Bounded, validated chart data generation for the Visualization Studio."""

from __future__ import annotations

import json
import os
import ast
import re
from typing import Any

import numpy as np
import pandas as pd

from config import settings
from services.data_profiler import DataProfiler
from services.modeling_service import ModelingService
from services.transformation_service import TransformationService
from utils.validators import apply_filters
from models.schemas import FilterCondition


class VisualizationError(ValueError):
    """A chart configuration cannot be evaluated safely for this dataset."""


class VisualizationService:
    CHART_TYPES = {
        "bar", "horizontal_bar", "grouped_bar", "stacked_bar", "stacked_bar_100",
        "line", "area", "stacked_area", "combo", "dual_axis", "pie", "donut", "histogram",
        "box_plot", "scatter", "bubble", "heatmap", "kpi", "gauge", "funnel",
        "waterfall", "table", "summary_table", "pivot_table", "treemap", "target_actual",
    }
    AGGREGATIONS = {"sum", "avg", "median", "min", "max", "count", "distinct_count", "std", "percent_of_total", "none"}
    POINT_LIMIT = 2000
    CHART_CAPABILITIES = {
        "bar": {"roles": ["dimension", "measure"], "aggregation": True},
        "horizontal_bar": {"roles": ["dimension", "measure"], "aggregation": True},
        "grouped_bar": {"roles": ["dimension", "measure", "series_optional"], "aggregation": True},
        "stacked_bar": {"roles": ["dimension", "measure", "series_optional"], "aggregation": True},
        "stacked_bar_100": {"roles": ["dimension", "measure", "series_required"], "aggregation": True},
        "line": {"roles": ["ordered_dimension", "measure"], "aggregation": True},
        "area": {"roles": ["ordered_dimension", "measure"], "aggregation": True},
        "stacked_area": {"roles": ["ordered_dimension", "measure", "series_optional"], "aggregation": True},
        "combo": {"roles": ["dimension", "measure", "secondary_measure"], "aggregation": True},
        "dual_axis": {"roles": ["dimension", "measure", "secondary_measure"], "aggregation": True},
        "pie": {"roles": ["dimension", "measure_optional_for_count"], "aggregation": True},
        "donut": {"roles": ["dimension", "measure_optional_for_count"], "aggregation": True},
        "treemap": {"roles": ["dimension", "measure_optional_for_count"], "aggregation": True},
        "histogram": {"roles": ["numeric_field", "bins"], "aggregation": False},
        "box_plot": {"roles": ["measure", "dimension_optional"], "aggregation": False},
        "scatter": {"roles": ["x_numeric", "y_numeric", "series_optional"], "aggregation": False},
        "bubble": {"roles": ["x_numeric", "y_numeric", "size_numeric", "series_optional"], "aggregation": False},
        "heatmap": {"roles": ["numeric_columns"], "aggregation": False},
        "kpi": {"roles": ["measure_optional_for_row_count"], "aggregation": True},
        "gauge": {"roles": ["measure", "positive_target"], "aggregation": True},
        "funnel": {"roles": ["ordered_dimension", "measure"], "aggregation": True},
        "waterfall": {"roles": ["ordered_dimension", "additive_measure"], "aggregation": True},
        "table": {"roles": ["selected_columns"], "aggregation": False},
        "summary_table": {"roles": ["dimension", "measure"], "aggregation": True},
        "pivot_table": {"roles": ["row_dimension", "column_dimension", "measure"], "aggregation": True},
        "target_actual": {"roles": ["dimension", "actual_measure", "target_field"], "aggregation": True},
    }

    @classmethod
    def load_view(cls, dataset, view: str = "transformed") -> pd.DataFrame:
        if view not in {"original", "transformed"}:
            raise VisualizationError("Dataset view must be original or transformed")
        if not os.path.exists(dataset.file_path):
            raise FileNotFoundError("Dataset file not found on disk")
        try:
            header = pd.read_csv(dataset.file_path, low_memory=False, nrows=0)
            column_count = len(header.columns)
            if column_count > DataProfiler.MAX_PROFILE_COLUMNS:
                raise DataProfiler.ProfileLimitExceeded(f"Chart data is limited to {DataProfiler.MAX_PROFILE_COLUMNS:,} columns")
            row_limit = min(DataProfiler.MAX_PROFILE_ROWS, DataProfiler.MAX_PROFILE_CELLS // max(1, column_count))
            frame = pd.read_csv(dataset.file_path, low_memory=False, nrows=row_limit + 1)
        except pd.errors.EmptyDataError:
            frame = pd.DataFrame()
        DataProfiler._check_profile_size(frame)
        if view == "transformed" and dataset.transformations:
            frame = TransformationService.apply_transformations(frame, json.loads(dataset.transformations))
        if dataset.measures:
            frame = ModelingService.apply_measures(frame, json.loads(dataset.measures))
        return frame

    @classmethod
    def build(cls, frame: pd.DataFrame, config: dict[str, Any], measures: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        chart_type = config.get("chart_type")
        if chart_type not in cls.CHART_TYPES:
            raise VisualizationError(f"Unsupported chart type: {chart_type}")
        aggregation = config.get("aggregation", "sum")
        secondary_aggregation = config.get("secondary_aggregation", aggregation)
        if aggregation not in cls.AGGREGATIONS or secondary_aggregation not in cls.AGGREGATIONS:
            raise VisualizationError("Unsupported aggregation")
        if frame.empty and chart_type != "table":
            return {"chart_type": chart_type, "columns": [], "data": [], "warnings": ["No rows are available for this chart."], "metadata": {"rows_analyzed": 0}}
        df = frame.copy()
        filters = config.get("filters") or []
        if filters:
            try:
                normalized = []
                for item in filters:
                    condition = item if isinstance(item, FilterCondition) else FilterCondition(**item)
                    if condition.column not in df.columns:
                        raise VisualizationError(f"Filter column '{condition.column}' is unavailable in the selected dataset view")
                    values = condition.value if isinstance(condition.value, list) else [condition.value]
                    date_filter = pd.api.types.is_datetime64_any_dtype(df[condition.column]) or any(isinstance(value, str) and re.match(r"^\d{4}-\d{2}-\d{2}", value) for value in values)
                    numeric_filter = pd.api.types.is_numeric_dtype(df[condition.column]) or any(isinstance(value, (int, float)) and not isinstance(value, bool) for value in values)
                    if date_filter:
                        df[condition.column] = pd.to_datetime(df[condition.column], errors="coerce")
                        parsed = [pd.to_datetime(value, errors="coerce") for value in values]
                        value = parsed if isinstance(condition.value, list) else parsed[0]
                    elif numeric_filter:
                        df[condition.column] = pd.to_numeric(df[condition.column], errors="coerce")
                        value = [float(v) for v in values] if isinstance(condition.value, list) else float(values[0])
                    else:
                        value = condition.value
                    normalized.append(FilterCondition(column=condition.column, operator=condition.operator, value=value))
                df = apply_filters(df, normalized)
            except Exception as exc: raise VisualizationError(f"Invalid chart filter: {exc}") from exc
        if df.empty:
            return {"chart_type": chart_type, "columns": [], "data": [], "warnings": ["No rows match the selected filters."], "metadata": {"rows_analyzed": len(frame)}}

        x, y = config.get("x_axis"), config.get("y_axis")
        series = config.get("series") or config.get("sub_group")
        secondary = config.get("secondary_y_axis")
        size_field = config.get("size_field")
        measure_definition = next((measure for measure in (measures or []) if measure.get("name") == y), None)
        is_aggregate_measure = bool(measure_definition and cls._is_aggregate_formula(measure_definition.get("formula", "")))
        warnings: list[str] = []
        for column in (x, y, series, secondary, size_field, config.get("target_field")):
            if column and column not in df.columns and not (column == y and is_aggregate_measure):
                raise VisualizationError(f"Column '{column}' is unavailable in the selected dataset view. Update the chart configuration.")
        cls._validate_capability(chart_type, config, df, is_aggregate_measure)

        if chart_type == "heatmap":
            numeric = [column for column in (config.get("numeric_columns") or []) if column in df.columns and pd.api.types.is_numeric_dtype(df[column])]
            if not numeric:
                numeric = list(df.select_dtypes(include=["number"]).columns[:30])
            numeric = [column for column in numeric if df[column].nunique(dropna=True) > 1]
            if len(numeric) < 2:
                raise VisualizationError("Correlation heatmaps require at least two non-constant numeric columns")
            corr = DataProfiler.correlation_analysis(df[numeric], method="pearson")
            matrix = corr["methods"]["pearson"]
            return {"chart_type": chart_type, "columns": numeric, "data": [{"x": left, "y": right, "value": matrix[left][right]} for left in numeric for right in numeric], "warnings": [corr["methodology"]["note"]], "metadata": {"correlation_method": "pearson", "pairwise_observation_counts": corr["pairwise_observation_counts"], "correlation_sampled": corr["methodology"]["sampled"]}}

        if chart_type == "table":
            columns = [column for column in (config.get("tooltip_fields") or config.get("columns") or list(df.columns)) if column in df.columns]
            limit = min(int(config.get("limit", 500)), 5000)
            return {"chart_type": chart_type, "columns": columns, "data": _safe_records(df[columns].head(limit)), "warnings": [], "metadata": {"total_rows": len(df), "limit": limit, "truncated": len(df) > limit}}

        if chart_type in {"scatter", "bubble"}:
            if not x or not y: raise VisualizationError("Scatter and bubble charts require numerical X and Y fields")
            x_values, y_values = pd.to_numeric(df[x], errors="coerce"), pd.to_numeric(df[y], errors="coerce")
            valid = x_values.notna() & y_values.notna()
            point_frame = pd.DataFrame({"x": x_values[valid], "y": y_values[valid]}, index=df.index[valid])
            if series: point_frame["series"] = df.loc[valid, series].astype("string").fillna("(missing)")
            if chart_type == "bubble":
                if not size_field: raise VisualizationError("Bubble charts require a size field")
                point_frame["size"] = pd.to_numeric(df.loc[valid, size_field], errors="coerce")
                point_frame = point_frame.dropna(subset=["size"])
                if (point_frame["size"] < 0).any(): raise VisualizationError("Bubble size values must be non-negative")
            point_frame["_source_row"] = point_frame.index.map(lambda index: int(index)+1 if isinstance(index, (int, np.integer)) else str(index))
            limit = min(int(config.get("limit", cls.POINT_LIMIT)), cls.POINT_LIMIT)
            sampled = len(point_frame) > limit
            if sampled: point_frame = point_frame.sample(limit, random_state=42).sort_index()
            if len(point_frame) < len(df): warnings.append(f"Showing {len(point_frame):,} of {int(valid.sum()):,} eligible observations; points are bounded and deterministically sampled when needed.")
            return {"chart_type": chart_type, "columns": list(point_frame.columns), "data": _safe_records(point_frame.drop(columns=["_source_row"])), "warnings": warnings, "metadata": {"source_rows": len(df), "valid_observations": int(valid.sum()), "sampled": sampled, "sample_rows": len(point_frame), "max_points": limit, "x_field": x, "y_field": y, "size_field": size_field, "color_field": series, "source_row_numbers": point_frame["_source_row"].tolist()}}

        if chart_type == "histogram":
            if not x and not y: raise VisualizationError("Histogram requires a numerical field")
            field = x or y
            values = pd.to_numeric(df[field], errors="coerce").dropna().to_numpy()
            if not len(values): raise VisualizationError("Histogram requires numeric observations")
            counts, edges = np.histogram(values, bins=int(config.get("bins", 20)))
            data = [{"bin": f"{edges[i]:,.4g} to {edges[i+1]:,.4g}", "lower": float(edges[i]), "upper": float(edges[i+1]), "count": int(count)} for i, count in enumerate(counts)]
            return {"chart_type": chart_type, "columns": ["bin", "count"], "data": data, "warnings": [], "metadata": {"field": field, "observations": int(len(values)), "bins": len(data)}}

        if chart_type in {"box_plot"}:
            if not y: raise VisualizationError("Box plot requires a numerical measure")
            values = pd.to_numeric(df[y], errors="coerce")
            groups = df[x].astype("string").fillna("(missing)") if x else pd.Series(["All"] * len(df), index=df.index)
            grouped = []
            for label, indexes in groups.groupby(groups, sort=False).groups.items():
                group = values.loc[indexes].dropna()
                if len(group): grouped.append({"category": str(label), "min": float(group.min()), "q1": float(group.quantile(.25)), "median": float(group.median()), "q3": float(group.quantile(.75)), "max": float(group.max()), "count": len(group)})
            if x and len(grouped) > min(int(config.get("top_n", 20)), 30): grouped = grouped[:min(int(config.get("top_n", 20)), 30)]; warnings.append("Box plot categories are limited to 30 for readability.")
            return {"chart_type": chart_type, "columns": ["category", "min", "q1", "median", "q3", "max"], "data": grouped, "warnings": warnings, "metadata": {"measure": y, "group_by": x, "outliers_included_in_whisker_range": True}}

        if not y and chart_type not in {"pivot_table"} and aggregation != "count":
            raise VisualizationError(f"{chart_type.replace('_', ' ').title()} requires a measure field")
        if is_aggregate_measure and aggregation == "none" and chart_type not in {"kpi", "gauge"}:
            raise VisualizationError("Aggregate calculated measures cannot be plotted as unaggregated rows")
        if chart_type not in {"kpi", "gauge", "box_plot"} and not x:
            raise VisualizationError(f"{chart_type.replace('_', ' ').title()} requires a dimension field")

        if chart_type in {"kpi", "gauge"}:
            if chart_type == "kpi" and config.get("kpi_metric") == "row_count" and y is None:
                return {"chart_type": chart_type, "columns": ["value"], "data": [{"value": int(len(df))}], "warnings": [], "metadata": {"measure": "row_count", "aggregation": "count_rows"}}
            if is_aggregate_measure:
                values = cls._evaluate_aggregate_measure(df, measure_definition["formula"], [])
                value = _finite(values["value"].iloc[0]) if not values.empty else None
                target = config.get("target_value")
                if chart_type == "gauge" and (target is None or float(target) <= 0): raise VisualizationError("Gauge requires a positive user-supplied target value")
                return {"chart_type": chart_type, "columns": ["value", "target"], "data": [{"value": value, "target": target}], "warnings": ["Calculated measure formula is evaluated using its explicit aggregate functions."], "metadata": {"measure": y, "aggregation": "as_defined", "target_is_user_supplied": target is not None}}
            summary_values = pd.to_numeric(df[y], errors="coerce")
            invalid = int((df[y].notna() & summary_values.isna()).sum())
            if aggregation not in {"count", "distinct_count"} and invalid:
                raise VisualizationError(f"Measure '{y}' contains {invalid:,} values that cannot be interpreted numerically")
            value = cls._aggregate(summary_values if aggregation not in {"count", "distinct_count"} else df[y], aggregation)
            target = config.get("target_value")
            if chart_type == "gauge" and (target is None or float(target) <= 0): raise VisualizationError("Gauge requires a positive user-supplied target value")
            return {"chart_type": chart_type, "columns": ["value", "target"], "data": [{"value": value, "target": target}], "warnings": warnings, "metadata": {"measure": y, "aggregation": aggregation, "target_is_user_supplied": target is not None}}

        if chart_type in {"target_actual"}:
            target_field = config.get("target_field")
            if not target_field: raise VisualizationError("Target-versus-actual requires a user-selected target field")
            actual_values = pd.to_numeric(df[y], errors="coerce")
            target_values = pd.to_numeric(df[target_field], errors="coerce")
            if (df[y].notna() & actual_values.isna()).any() or (df[target_field].notna() & target_values.isna()).any():
                raise VisualizationError("Actual and target fields must contain numeric values")
            work = df.assign(__actual=actual_values, __target=target_values)
            actual_agg = config.get("aggregation", "sum")
            target_agg = config.get("secondary_aggregation", "avg")
            if actual_agg not in cls.AGGREGATIONS or actual_agg == "none" or target_agg not in cls.AGGREGATIONS or target_agg == "none":
                raise VisualizationError("Actual and target aggregations must be supported summary operations")
            actual = work.groupby(x, dropna=False)["__actual"].agg(cls._agg_name(actual_agg))
            target = work.groupby(x, dropna=False)["__target"].agg(cls._agg_name(target_agg))
            grouped = pd.concat([actual.rename("actual"), target.rename("target")], axis=1).reset_index()
            grouped = grouped.rename(columns={x: "category"})
            return {"chart_type": chart_type, "columns": ["category", "actual", "target"], "data": _safe_records(grouped.head(config.get("top_n", 20))), "warnings": warnings, "metadata": {"actual_field": y, "target_field": target_field, "target_source": "user-selected dataset field"}}

        if chart_type == "pivot_table":
            rows = config.get("row_field") or x
            columns_field = config.get("column_field") or series
            if not rows or not columns_field: raise VisualizationError("Pivot table requires row and column dimensions")
            if is_aggregate_measure:
                grouped = cls._evaluate_aggregate_measure(df, measure_definition["formula"], [rows, columns_field])
                grouped = grouped.pivot(index=rows, columns=columns_field, values="value").fillna(0).reset_index()
                return {"chart_type": chart_type, "columns": [str(c) for c in grouped.columns], "data": _safe_records(grouped.head(config.get("top_n", 100))), "warnings": [], "metadata": {"row_field": rows, "column_field": columns_field, "measure": y, "aggregation": "as_defined"}}
            pivot_values = pd.to_numeric(df[y], errors="coerce")
            if (df[y].notna() & pivot_values.isna()).any(): raise VisualizationError(f"Measure '{y}' contains non-numeric values")
            grouped = df.assign(__value=pivot_values).groupby([rows, columns_field], dropna=False)["__value"].agg(cls._agg_name(aggregation)).unstack(columns_field, fill_value=0).reset_index()
            return {"chart_type": chart_type, "columns": [str(c) for c in grouped.columns], "data": _safe_records(grouped.head(config.get("top_n", 100))), "warnings": warnings, "metadata": {"row_field": rows, "column_field": columns_field, "measure": y, "aggregation": aggregation}}

        group_fields = [x] + ([series] if series and series != x else [])
        group_frame = df.copy()
        if config.get("date_granularity"):
            if not pd.api.types.is_datetime64_any_dtype(group_frame[x]):
                parsed = pd.to_datetime(group_frame[x], errors="coerce")
            else: parsed = group_frame[x]
            granularity = config["date_granularity"]
            if granularity not in {"day", "week", "month", "quarter", "year"}: raise VisualizationError("Date granularity must be day, week, month, quarter, or year")
            period_map = {"day": "D", "week": "W", "month": "M", "quarter": "Q", "year": "Y"}
            group_frame["__date_bucket"] = parsed.dt.to_period(period_map[granularity]).astype("string")
            group_fields[0] = "__date_bucket"
        if aggregation == "none":
            if len(group_frame) > int(config.get("limit", 500)): warnings.append("Raw rows are limited by the configured response cap.")
            return {"chart_type": chart_type, "columns": list(group_frame.columns), "data": _safe_records(group_frame.head(min(int(config.get("limit", 500)), 5000))), "warnings": warnings, "metadata": {"aggregation": "none", "total_rows": len(group_frame)}}

        if chart_type == "waterfall" and aggregation not in {"sum", "none"}:
            raise VisualizationError("Waterfall chart requires a sum aggregation of explicit contributions")
        if is_aggregate_measure:
            grouped = cls._evaluate_aggregate_measure(group_frame, measure_definition["formula"], group_fields)
        elif y is None and aggregation == "count":
            grouped_values = group_frame.groupby(group_fields, dropna=False, sort=False).size()
        else:
            values = group_frame[y]
            if aggregation not in {"count", "distinct_count"}:
                converted = pd.to_numeric(values, errors="coerce")
                invalid = int((values.notna() & converted.isna()).sum())
                if invalid:
                    raise VisualizationError(f"Measure '{y}' contains {invalid:,} values that cannot be interpreted numerically")
                values = converted.replace([np.inf, -np.inf], np.nan)
            grouped_values = group_frame.assign(__chart_value=values).groupby(group_fields, dropna=False, sort=False)["__chart_value"].agg(cls._agg_name(aggregation))
        if not is_aggregate_measure:
            grouped = grouped_values.reset_index()
            grouped = grouped.rename(columns={group_fields[0]: "category", y or 0: "value", "__chart_value": "value"})
        elif group_fields:
            grouped = grouped.rename(columns={group_fields[0]: "category"})

        # Present a wide series structure so grouped and stacked chart renderers can preserve color mappings.
        if series and series in group_fields:
            series_column = series
            wide = grouped.pivot(index="category", columns=series_column, values="value").reset_index()
            wide.columns = [str(column) for column in wide.columns]
            grouped = wide

        value_columns = [column for column in grouped.columns if column != "category"]
        if chart_type in {"pie", "donut", "treemap"}:
            if series: raise VisualizationError("Composition charts accept one measure and one category; remove the series field")
            if chart_type in {"pie", "donut"} and aggregation not in {"count", "distinct_count", "sum", "percent_of_total"}:
                raise VisualizationError("Pie and donut charts need non-negative part-to-whole values. Average, median, minimum, maximum and standard deviation are not meaningful slice sizes; use a bar chart instead.")
            if y is not None and pd.to_numeric(df[y], errors="coerce").lt(0).any():
                raise VisualizationError(f"{chart_type} cannot represent negative observations accurately")
            values = pd.to_numeric(grouped["value"], errors="coerce")
            if (values.dropna() < 0).any(): raise VisualizationError(f"{chart_type} cannot represent negative values accurately")
            if chart_type in {"pie", "donut"} and len(grouped) > 12:
                raise VisualizationError("Pie and donut charts are limited to 12 categories; use a bar chart or Top N")

        if chart_type == "stacked_bar_100":
            if not series: raise VisualizationError("100% stacked bars require a series field")
            if (grouped[value_columns].fillna(0) < 0).any().any(): raise VisualizationError("100% stacked bars do not support negative values")
            totals = grouped[value_columns].sum(axis=1).replace(0, np.nan)
            grouped[value_columns] = grouped[value_columns].div(totals, axis=0) * 100

        if aggregation == "percent_of_total" and chart_type != "stacked_bar_100":
            numeric_values = grouped[value_columns].apply(pd.to_numeric, errors="coerce").fillna(0)
            if (numeric_values < 0).any().any():
                raise VisualizationError("Percentage of total requires non-negative values")
            total = numeric_values.to_numpy(dtype=float).sum()
            if total <= 0:
                raise VisualizationError("Percentage of total requires a positive grand total")
            grouped[value_columns] = numeric_values.div(total) * 100

        if chart_type == "waterfall":
            values = pd.to_numeric(grouped["value"], errors="coerce").fillna(0)
            previous = values.cumsum().shift(fill_value=0)
            cumulative = values.cumsum()
            grouped["start"] = np.where(values < 0, cumulative, previous)
            grouped["end"] = cumulative
            grouped["increase"] = np.maximum(values, 0)
            grouped["decrease"] = np.maximum(-values, 0)

        if chart_type == "funnel":
            if (pd.to_numeric(grouped["value"], errors="coerce").dropna() < 0).any(): raise VisualizationError("Funnel values must be non-negative")
            stage_order = config.get("stage_order") or []
            if stage_order:
                rank = {str(stage): index for index, stage in enumerate(stage_order)}
                grouped["_stage_rank"] = grouped["category"].astype(str).map(rank).fillna(len(rank))
                grouped = grouped.sort_values("_stage_rank", kind="stable").drop(columns="_stage_rank")

        sort_order = config.get("sort_order", "desc")
        if sort_order not in {"asc", "desc", "data_order"}: raise VisualizationError("Sort order must be asc, desc, or data_order")
        if chart_type == "line" and (config.get("date_granularity") or pd.api.types.is_datetime64_any_dtype(df[x]) or pd.api.types.is_numeric_dtype(df[x])):
            grouped = grouped.sort_values("category", ascending=True, kind="stable")
        elif sort_order != "data_order" and not series and chart_type not in {"funnel", "waterfall"}:
            grouped = grouped.sort_values("value", ascending=sort_order == "asc", kind="stable")
        top_n = int(config.get("top_n", 20))
        if chart_type in {"funnel", "waterfall"} and len(grouped) > min(top_n, 30):
            grouped = grouped.head(min(top_n, 30))
            warnings.append(f"Results are limited to {min(top_n, 30)} categories; source or configured stage order is preserved.")
        elif chart_type not in {"funnel", "waterfall"} and len(grouped) > top_n:
            grouped = grouped.head(top_n)
            warnings.append(f"Results are limited to the top {top_n} categories for readability.")
        if chart_type == "line" and not config.get("date_granularity") and not pd.api.types.is_numeric_dtype(df[x]) and not pd.api.types.is_datetime64_any_dtype(df[x]):
            if sort_order != "data_order":
                grouped = grouped.sort_values("value", ascending=sort_order == "asc", kind="stable")
            warnings.append("This X-axis is categorical; points are displayed in category order, not as a verified time trend.")

        if chart_type in {"combo", "dual_axis"}:
            if not secondary: raise VisualizationError("Combination chart requires a second measure")
            if series: raise VisualizationError("Combination charts currently support one dimension and two measures; remove the series field")
            secondary_values = pd.to_numeric(group_frame[secondary], errors="coerce")
            if (group_frame[secondary].notna() & secondary_values.isna()).any(): raise VisualizationError(f"Secondary measure '{secondary}' contains non-numeric values")
            secondary_group = group_frame.assign(__secondary=secondary_values).groupby(group_fields, dropna=False, sort=False)["__secondary"].agg(cls._agg_name(secondary_aggregation)).reset_index()
            secondary_group = secondary_group.rename(columns={group_fields[0]: "category", secondary: "secondary_value"})
            grouped = grouped.merge(secondary_group, on="category", how="left")
        if chart_type in {"bar", "horizontal_bar", "grouped_bar", "stacked_bar", "stacked_bar_100", "line", "area", "stacked_area", "combo", "dual_axis", "pie", "donut", "funnel", "waterfall", "target_actual", "treemap", "pivot_table", "summary_table"}:
            columns = [str(column) for column in grouped.columns]
            return {"chart_type": chart_type, "columns": columns, "data": _safe_records(grouped), "warnings": warnings, "metadata": {"dimension": x, "measure": y, "series": series, "aggregation": aggregation, "rows_analyzed": len(df), "rows_returned": len(grouped), "date_granularity": config.get("date_granularity"), "sort_order": sort_order}}
        raise VisualizationError(f"Chart type '{chart_type}' does not have an implemented data path")

    @classmethod
    def _validate_capability(cls, chart_type: str, config: dict[str, Any], frame: pd.DataFrame, aggregate_measure: bool) -> None:
        roles = cls.CHART_CAPABILITIES.get(chart_type, {}).get("roles", [])
        x, y = config.get("x_axis"), config.get("y_axis")
        series = config.get("series") or config.get("sub_group")
        secondary = config.get("secondary_y_axis")
        required = {
            "dimension": x,
            "ordered_dimension": x,
            "measure": y,
            "additive_measure": y,
            "actual_measure": y,
            "x_numeric": x,
            "y_numeric": y,
            "series_required": series,
            "secondary_measure": secondary,
            "size_numeric": config.get("size_field"),
            "target_field": config.get("target_field"),
            "row_dimension": config.get("row_field") or x,
            "column_dimension": config.get("column_field") or series,
        }
        for role, value in required.items():
            if role in roles and not value:
                if role == "target_field":
                    raise VisualizationError("Target-versus-actual requires a user-selected target field.")
                label = role.replace("_", " ").removesuffix(" field")
                raise VisualizationError(f"{chart_type.replace('_', ' ').title()} requires a {label} field.")
        numeric_roles = {"x_numeric": x, "y_numeric": y, "size_numeric": config.get("size_field")}
        for role, column in numeric_roles.items():
            if role in roles and column in frame.columns:
                values = pd.to_numeric(frame[column], errors="coerce")
                if values.notna().sum() == 0:
                    raise VisualizationError(f"Field '{column}' must contain numeric observations for this chart role.")
        if "measure" in roles or "additive_measure" in roles or "actual_measure" in roles:
            if y in frame.columns and not aggregate_measure and config.get("aggregation", "sum") not in {"count", "distinct_count"}:
                values = pd.to_numeric(frame[y], errors="coerce")
                if frame[y].notna().any() and values.notna().sum() == 0:
                    raise VisualizationError(f"Field '{y}' must contain numeric observations for this chart measure.")
        if "positive_target" in roles:
            try:
                if float(config.get("target_value")) <= 0:
                    raise ValueError
            except (TypeError, ValueError):
                raise VisualizationError("Gauge requires a positive user-defined target value.")

    @classmethod
    def _aggregate(cls, values, aggregation: str):
        if aggregation == "sum": return _finite(values.sum())
        if aggregation == "avg": return _finite(values.mean())
        if aggregation == "median": return _finite(values.median())
        if aggregation == "min": return _finite(values.min())
        if aggregation == "max": return _finite(values.max())
        if aggregation == "count": return int(values.count())
        if aggregation == "distinct_count": return int(values.nunique(dropna=True))
        if aggregation == "std": return _finite(values.std())
        if aggregation == "percent_of_total": return _finite(values.sum())
        if aggregation == "none": raise VisualizationError("No aggregation is not valid for a single-value summary")
        raise VisualizationError(f"Unsupported aggregation: {aggregation}")

    @staticmethod
    def _agg_name(aggregation):
        return {"avg": "mean", "distinct_count": "nunique", "percent_of_total": "sum"}.get(aggregation, aggregation)

    @staticmethod
    def _is_aggregate_formula(formula: str) -> bool:
        return bool(re.search(r"\b(SUM|AVG|MEAN|COUNT|MIN|MAX|MEDIAN|STD|DISTINCT_COUNT)\s*\(", str(formula), re.IGNORECASE))

    @classmethod
    def _evaluate_aggregate_measure(cls, frame: pd.DataFrame, formula: str, group_fields: list[str]) -> pd.DataFrame:
        """Evaluate aggregate measure formulas with a restricted arithmetic AST; never execute code."""
        if not re.fullmatch(r"[\w .`()+*/%\-]+", formula):
            raise VisualizationError("Calculated measure formula contains unsupported syntax")
        aliases: dict[str, str] = {}
        expression = formula
        for column in sorted((str(column) for column in frame.columns), key=len, reverse=True):
            alias = f"__field_{len(aliases)}"
            if not column.isidentifier():
                expression = expression.replace(f"`{column}`", alias)
                expression = re.sub(rf"(?<![\w]){re.escape(column)}(?![\w])", alias, expression)
                aliases[alias] = column
            else:
                def replace_identifier(match):
                    token = match.group(0)
                    if token.upper() in {"SUM", "AVG", "MEAN", "COUNT", "MIN", "MAX", "MEDIAN", "STD", "DISTINCT_COUNT"}:
                        return token
                    return alias
                expression = re.sub(rf"(?<![\w]){re.escape(column)}(?![\w])", replace_identifier, expression)
                aliases[alias] = column
        try:
            tree = ast.parse(expression, mode="eval")
        except SyntaxError as exc:
            raise VisualizationError("Calculated measure formula is not valid arithmetic") from exc
        grouped_ids = frame.groupby(group_fields, dropna=False, sort=False).ngroup() if group_fields else pd.Series(0, index=frame.index)
        group_labels = frame[group_fields].copy() if group_fields else pd.DataFrame(index=[0])
        if group_fields:
            group_labels["__group_id"] = grouped_ids
            group_labels = group_labels.drop_duplicates("__group_id").sort_values("__group_id").reset_index(drop=True)

        def evaluate(node):
            if isinstance(node, ast.Expression): return evaluate(node.body)
            if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)): return node.value
            if isinstance(node, ast.Name) and node.id in aliases: return frame[aliases[node.id]]
            if isinstance(node, ast.BinOp) and type(node.op) in {ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod, ast.Pow}:
                left, right = evaluate(node.left), evaluate(node.right)
                if isinstance(left, pd.Series): left = pd.to_numeric(left, errors="coerce")
                if isinstance(right, pd.Series): right = pd.to_numeric(right, errors="coerce")
                operation = {ast.Add: lambda a,b:a+b, ast.Sub:lambda a,b:a-b, ast.Mult:lambda a,b:a*b, ast.Div:lambda a,b:a/b, ast.FloorDiv:lambda a,b:a//b, ast.Mod:lambda a,b:a%b, ast.Pow:lambda a,b:a**b}[type(node.op)]
                return operation(left, right)
            if isinstance(node, ast.UnaryOp) and type(node.op) in {ast.UAdd, ast.USub}:
                value = evaluate(node.operand); return value if isinstance(node.op, ast.UAdd) else -value
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id.upper() in {"SUM", "AVG", "MEAN", "COUNT", "MIN", "MAX", "MEDIAN", "STD", "DISTINCT_COUNT"} and len(node.args) == 1 and not node.keywords:
                values = evaluate(node.args[0])
                if not isinstance(values, pd.Series): raise VisualizationError("Aggregate functions must reference a numeric column or arithmetic expression")
                method = {"SUM": "sum", "AVG": "mean", "MEAN": "mean", "COUNT": "count", "MIN": "min", "MAX": "max", "MEDIAN": "median", "STD": "std", "DISTINCT_COUNT": "nunique"}[node.func.id.upper()]
                if method in {"count", "nunique"}:
                    safe_values = values
                else:
                    safe_values = pd.to_numeric(values, errors="coerce")
                    if int((values.notna() & safe_values.isna()).sum()):
                        raise VisualizationError("Numeric aggregate measure references contain non-numeric values")
                    safe_values = safe_values.replace([np.inf, -np.inf], np.nan)
                work = pd.DataFrame({"__group_id": grouped_ids, "__value": safe_values})
                grouped = work.groupby("__group_id", dropna=False)["__value"]
                return getattr(grouped, method)()
            raise VisualizationError("Calculated measure formulas allow only known aggregate functions and arithmetic")

        if not cls._is_aggregate_formula(formula): raise VisualizationError("Calculated measure does not contain an aggregate function")
        value = evaluate(tree)
        if isinstance(value, pd.Series):
            result = value.rename("value").reset_index()
            result = result.rename(columns={result.columns[0]: "__group_id"})
            if group_fields:
                result = group_labels.merge(result, on="__group_id", how="left").drop(columns="__group_id")
            else:
                result = pd.DataFrame({"value": [value.iloc[0] if not value.empty else None]})
        else:
            result = group_labels.drop(columns="__group_id", errors="ignore").copy() if group_fields else pd.DataFrame(index=[0])
            result["value"] = value
        result["value"] = pd.to_numeric(result["value"], errors="coerce").replace([np.inf, -np.inf], np.nan)
        if group_fields:
            result = result.rename(columns={group_fields[0]: "category"})
        return result


def _finite(value):
    if value is None or pd.isna(value): return None
    result = float(value)
    return result if np.isfinite(result) else None


def _safe_records(frame: pd.DataFrame) -> list[dict[str, Any]]:
    if frame.empty: return []
    # Date objects, numpy scalars, and non-finite values are serialized consistently.
    return json.loads(frame.to_json(orient="records", date_format="iso", double_precision=10))
