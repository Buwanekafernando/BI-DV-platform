"""Read-only, dataset-driven profiling for uploaded CSV files."""

from __future__ import annotations

import math
import os
import warnings
from typing import Any, Dict, Iterable, List, Optional

import numpy as np
import pandas as pd
from config import settings


class DataProfiler:
    """Calculate deterministic descriptive and quality statistics."""

    NUMERIC_PARSE_THRESHOLD = settings.PROFILE_NUMERIC_PARSE_THRESHOLD
    DATE_PARSE_THRESHOLD = settings.PROFILE_DATE_PARSE_THRESHOLD
    HIGH_CARDINALITY_MIN_UNIQUE = settings.PROFILE_HIGH_CARDINALITY_MIN_UNIQUE
    HIGH_CARDINALITY_RATIO = settings.PROFILE_HIGH_CARDINALITY_RATIO
    IDENTIFIER_MIN_VALUES = settings.PROFILE_IDENTIFIER_MIN_VALUES
    IDENTIFIER_UNIQUENESS_RATIO = settings.PROFILE_IDENTIFIER_UNIQUENESS_RATIO
    CORRELATION_MAX_COLUMNS = settings.PROFILE_CORRELATION_MAX_COLUMNS
    CORRELATION_SAMPLE_ROWS = settings.PROFILE_CORRELATION_SAMPLE_ROWS
    MAX_PROFILE_ROWS = settings.PROFILE_MAX_ROWS
    MAX_PROFILE_COLUMNS = settings.PROFILE_MAX_COLUMNS
    MAX_PROFILE_CELLS = settings.PROFILE_MAX_CELLS
    OUTLIER_PREVIEW_LIMIT = 20
    QUALITY_WEIGHTS = {
        "completeness": 0.40,
        "row_uniqueness": 0.25,
        "type_consistency": 0.20,
        "format_validity": 0.15,
    }
    BOOLEAN_TOKENS = {"true", "false", "yes", "no", "y", "n", "1", "0"}

    class ProfileLimitExceeded(ValueError):
        """Raised when an in-memory profile would exceed configured bounds."""

    @classmethod
    def profile_dataset(
        cls,
        file_path: str,
        *,
        bins: int = 20,
        category_limit: int = 10,
        column_offset: int = 0,
        column_limit: Optional[int] = 100,
        transformations: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        """Read and profile a complete CSV. Expensive correlation work is separate."""
        try:
            header = pd.read_csv(file_path, low_memory=False, nrows=0)
            column_count = len(header.columns)
            if column_count > cls.MAX_PROFILE_COLUMNS:
                raise cls.ProfileLimitExceeded(
                    f"Profiling is limited to {cls.MAX_PROFILE_COLUMNS:,} columns in the current in-memory configuration"
                )
            cell_limited_rows = cls.MAX_PROFILE_CELLS // max(1, column_count)
            rows_to_read = min(cls.MAX_PROFILE_ROWS, cell_limited_rows)
            df = pd.read_csv(file_path, low_memory=False, nrows=rows_to_read + 1)
        except pd.errors.EmptyDataError:
            df = pd.DataFrame()
        cls._check_profile_size(df)
        if transformations:
            from services.transformation_service import TransformationService
            df = TransformationService.apply_transformations(df.copy(), transformations)
        return cls.profile_dataframe(
            df,
            file_size_bytes=os.path.getsize(file_path) if os.path.exists(file_path) else 0,
            bins=bins,
            category_limit=category_limit,
            column_offset=column_offset,
            column_limit=column_limit,
        )

    @classmethod
    def profile_dataframe(
        cls,
        df: pd.DataFrame,
        *,
        file_size_bytes: Optional[int] = None,
        bins: int = 20,
        category_limit: int = 10,
        column_offset: int = 0,
        column_limit: Optional[int] = 100,
    ) -> Dict[str, Any]:
        """Profile an in-memory dataframe without modifying it."""
        cls._check_profile_size(df)
        bins = max(5, min(int(bins), 50))
        category_limit = max(1, min(int(category_limit), 50))
        column_offset = max(0, int(column_offset))
        if column_limit is not None:
            column_limit = max(1, min(int(column_limit), 200))

        row_count, column_count = df.shape
        missing_masks = {column: cls._missing_mask(df[column]) for column in df.columns}
        total_missing = sum(int(mask.sum()) for mask in missing_masks.values())
        complete_mask = pd.Series(True, index=df.index, dtype=bool)
        for mask in missing_masks.values():
            complete_mask &= ~mask

        duplicate_rows = int(df.duplicated(keep="first").sum()) if row_count else 0
        column_profiles = [
            cls._profile_column(df, column, missing_masks[column], bins, category_limit)
            for column in df.columns
        ]

        numeric_columns = [
            c["name"] for c in column_profiles
            if c["semantic_type"] in {"integer", "decimal", "numeric_string"}
        ]
        categorical_columns = [
            c["name"] for c in column_profiles if c["semantic_type"] == "categorical"
        ]
        date_columns = [c["name"] for c in column_profiles if c["semantic_type"] == "datetime"]
        boolean_columns = [c["name"] for c in column_profiles if c["semantic_type"] == "boolean"]
        text_columns = [c["name"] for c in column_profiles if c["semantic_type"] == "text"]
        identifier_columns = [c["name"] for c in column_profiles if c["is_potential_identifier"]]
        constant_columns = [c["name"] for c in column_profiles if c["is_constant"]]
        high_cardinality_columns = [c["name"] for c in column_profiles if c["is_high_cardinality"]]

        issues = cls._dataset_issues(
            column_profiles, row_count, column_count, total_missing, duplicate_rows
        )
        quality = cls._quality_score(
            row_count=row_count,
            column_count=column_count,
            missing_count=total_missing,
            duplicate_count=duplicate_rows,
            column_profiles=column_profiles,
        )
        memory_bytes = int(df.memory_usage(index=True, deep=True).sum())
        page_end = None if column_limit is None else column_offset + column_limit
        returned_columns = column_profiles[column_offset:page_end]

        return cls._json_safe({
            "total_rows": int(row_count),
            "total_columns": int(column_count),
            "file_size_bytes": int(file_size_bytes or 0),
            "estimated_memory_bytes": memory_bytes,
            "memory_estimate_method": "pandas deep memory_usage; approximate for object-backed values",
            "statistics_scope": "Exact counts and descriptive statistics across accepted rows; date-type detection samples up to 1,000 representative values per column; correlation details are returned separately.",
            "column_type_counts": {
                "numerical": len(numeric_columns),
                "categorical": len(categorical_columns),
                "date": len(date_columns),
                "boolean": len(boolean_columns),
                "text": len(text_columns),
                "potential_identifier": len(identifier_columns),
            },
            "numeric_columns": numeric_columns,
            "categorical_columns": categorical_columns,
            "date_columns": date_columns,
            "boolean_columns": boolean_columns,
            "text_columns": text_columns,
            "potential_identifier_columns": identifier_columns,
            "constant_columns": constant_columns,
            "high_cardinality_columns": high_cardinality_columns,
            "missing_value_count": total_missing,
            "missing_value_percentage": cls._percent(total_missing, row_count * column_count),
            "duplicate_row_count": duplicate_rows,
            "duplicate_row_percentage": cls._percent(duplicate_rows, row_count),
            "complete_row_count": int(complete_mask.sum()),
            "incomplete_row_count": int(row_count - complete_mask.sum()),
            "data_quality": quality,
            "potential_issues": issues,
            "columns": returned_columns,
            "column_pagination": {
                "offset": column_offset,
                "limit": column_limit,
                "returned": len(returned_columns),
                "total": column_count,
                "has_more": column_offset + len(returned_columns) < column_count,
            },
        })

    @classmethod
    def correlation_analysis(
        cls,
        df: pd.DataFrame,
        *,
        method: str = "both",
    ) -> Dict[str, Any]:
        """Return Pearson/Spearman matrices, pair counts, and strong pairs."""
        if method not in {"pearson", "spearman", "both"}:
            raise ValueError("method must be pearson, spearman, or both")
        cls._check_profile_size(df)

        numeric_series: Dict[str, pd.Series] = {}
        for column in df.columns:
            series = df[column]
            if pd.api.types.is_bool_dtype(series.dtype):
                continue
            converted = pd.to_numeric(series, errors="coerce")
            converted = converted.replace([np.inf, -np.inf], np.nan)
            original_count = int(series.notna().sum())
            valid_count = int(converted.notna().sum())
            if original_count and valid_count / original_count >= cls.NUMERIC_PARSE_THRESHOLD:
                numeric_series[str(column)] = converted

        names = list(numeric_series)[:cls.CORRELATION_MAX_COLUMNS]
        matrix_frame = pd.DataFrame({name: numeric_series[name] for name in names})
        sample_used = len(matrix_frame) > cls.CORRELATION_SAMPLE_ROWS
        if sample_used:
            matrix_frame = matrix_frame.sample(
                n=cls.CORRELATION_SAMPLE_ROWS, random_state=42
            ).sort_index()

        methods = [method] if method != "both" else ["pearson", "spearman"]
        matrices: Dict[str, Any] = {}
        strong_pairs: Dict[str, List[Dict[str, Any]]] = {}
        counts = matrix_frame.notna().astype("int64").T.dot(
            matrix_frame.notna().astype("int64")
        )

        for correlation_method in methods:
            correlations = matrix_frame.corr(method=correlation_method, min_periods=3)
            correlations = correlations.where(np.isfinite(correlations), None)
            matrices[correlation_method] = correlations.to_dict(orient="index")
            pairs = []
            for left_index, left in enumerate(names):
                for right in names[left_index + 1:]:
                    value = correlations.loc[left, right]
                    if pd.notna(value) and abs(float(value)) >= 0.70:
                        pairs.append({
                            "column_a": left,
                            "column_b": right,
                            "correlation": float(value),
                            "direction": "positive" if value > 0 else "negative",
                            "strength": "strong",
                            "pairwise_observations": int(counts.loc[left, right]),
                        })
            strong_pairs[correlation_method] = pairs

        return cls._json_safe({
            "methods": matrices,
            "columns": names,
            "pairwise_observation_counts": counts.to_dict(orient="index"),
            "strong_correlations": strong_pairs,
            "methodology": {
                "pearson": "Linear association of numeric values.",
                "spearman": "Rank association; useful for monotonic relationships.",
                "strong_threshold": 0.70,
                "sampled": sample_used,
                "sample_rows": len(matrix_frame),
                "source_rows": len(df),
                "max_columns": cls.CORRELATION_MAX_COLUMNS,
                "note": "Correlation describes association and does not establish causation.",
            },
        })

    @classmethod
    def _profile_column(
        cls,
        df: pd.DataFrame,
        name: str,
        missing_mask: pd.Series,
        bins: int,
        category_limit: int,
    ) -> Dict[str, Any]:
        series = df[name]
        values = series.loc[~missing_mask]
        nonmissing_count = len(values)
        unique_count = int(values.nunique(dropna=True))
        unique_ratio = unique_count / nonmissing_count if nonmissing_count else 0.0
        physical_type = str(series.dtype)
        parsed = cls._detect_semantic_type(series, values, unique_count)
        numeric_values = parsed.pop("_numeric_values", None)
        boolean_values = parsed.pop("_boolean_values", None)
        date_values = parsed.pop("_date_values", None)
        semantic_type = parsed["semantic_type"]
        non_finite_count = int(np.isinf(numeric_values).sum()) if numeric_values is not None else 0
        is_constant = nonmissing_count > 0 and unique_count == 1
        is_high_cardinality = (
            unique_count >= cls.HIGH_CARDINALITY_MIN_UNIQUE
            and unique_ratio >= cls.HIGH_CARDINALITY_RATIO
        )
        is_identifier = (
            unique_count >= cls.IDENTIFIER_MIN_VALUES
            and unique_ratio >= cls.IDENTIFIER_UNIQUENESS_RATIO
        )
        profile: Dict[str, Any] = {
            "name": str(name),
            "physical_type": physical_type,
            "dtype": physical_type,  # Retained for existing frontend consumers.
            "semantic_type": semantic_type,
            "type_detection": parsed,
            "count": int(nonmissing_count),
            "missing_count": int(missing_mask.sum()),
            "missing_percentage": cls._percent(int(missing_mask.sum()), len(series)),
            "empty_value_count": cls._empty_count(series),
            "unique_count": unique_count,
            "cardinality_ratio": round(unique_ratio, 6),
            "is_constant": is_constant,
            "is_high_cardinality": is_high_cardinality,
            "is_potential_identifier": is_identifier,
            "non_finite_value_count": non_finite_count,
            "sample_values": [cls._json_safe_value(v) for v in values.head(5).tolist()],
            "quality_indicators": [],
            "statistics": None,
            "distribution": None,
            "date_analysis": None,
        }

        indicators: List[str] = []
        if profile["missing_count"]:
            indicators.append("missing_values")
        if is_constant:
            indicators.append("constant")
        if is_high_cardinality:
            indicators.append("high_cardinality")
        if is_identifier:
            indicators.append("potential_identifier")
        if semantic_type == "mixed":
            indicators.append("mixed_type")
        if non_finite_count:
            indicators.append("non_finite_values")
        if parsed.get("invalid_date_count", 0):
            indicators.append("invalid_dates")
        profile["quality_indicators"] = indicators

        if semantic_type in {"integer", "decimal", "numeric_string"}:
            numeric = numeric_values.dropna()
            profile["statistics"] = cls._numeric_statistics(numeric, series, bins)
            profile["distribution"] = profile["statistics"]["histogram"]
        elif semantic_type == "datetime":
            profile["date_analysis"] = cls._date_statistics(
                {**parsed, "date_values": date_values}, values, category_limit,
                int(missing_mask.sum()),
            )
            profile["distribution"] = profile["date_analysis"].get("temporal_distribution", [])
        elif semantic_type == "boolean":
            bool_values = boolean_values
            profile["distribution"] = cls._value_distribution(
                bool_values, category_limit, len(bool_values)
            )
            profile["statistics"] = {
                "true_count": int((bool_values == True).sum()),  # noqa: E712
                "false_count": int((bool_values == False).sum()),  # noqa: E712
            }
        else:
            profile["distribution"] = cls._value_distribution(
                values, category_limit, nonmissing_count
            )
            if semantic_type in {"categorical", "text", "identifier", "mixed"}:
                profile["statistics"] = cls._text_statistics(values)
                profile["category_format_analysis"] = cls._category_format_analysis(values)
                if profile["category_format_analysis"]["inconsistent_value_count"]:
                    profile["quality_indicators"].append("inconsistent_category_format")
            if semantic_type == "mixed" and parsed.get("date_like"):
                profile["date_analysis"] = cls._date_statistics(
                    {**parsed, "date_values": date_values}, values, category_limit,
                    int(missing_mask.sum()),
                )
            if semantic_type == "mixed" and numeric_values is not None and numeric_values.notna().any():
                profile["numeric_candidate_statistics"] = cls._numeric_statistics(
                    numeric_values.dropna(), series, bins
                )

        profile["potential_outlier_count"] = (
            profile["statistics"].get("iqr_outlier_count", 0)
            if semantic_type in {"integer", "decimal", "numeric_string"} and profile["statistics"]
            else 0
        )
        return profile

    @classmethod
    def _detect_semantic_type(
        cls,
        series: pd.Series,
        values: pd.Series,
        unique_count: int,
    ) -> Dict[str, Any]:
        if not len(values):
            return {"semantic_type": "empty", "reason": "No non-missing values."}

        if pd.api.types.is_bool_dtype(series.dtype):
            bool_series = values.astype("boolean")
            return {
                "semantic_type": "boolean", "reason": "Physical boolean dtype.",
                "_boolean_values": bool_series,
            }

        normalized = values.astype("string").str.strip().str.casefold()
        tokens = set(normalized.dropna().unique().tolist())
        if len(tokens) == 2 and tokens.issubset(cls.BOOLEAN_TOKENS):
            boolean_values = normalized.map({
                "true": True, "yes": True, "y": True, "1": True,
                "false": False, "no": False, "n": False, "0": False,
            }).astype("boolean")
            return {
                "semantic_type": "boolean", "reason": "Values match a standard two-state boolean vocabulary.",
                "_boolean_values": boolean_values,
            }

        numeric = pd.to_numeric(values, errors="coerce")
        numeric_ratio = float(numeric.notna().mean()) if len(numeric) else 0.0
        physical_numeric = pd.api.types.is_numeric_dtype(series.dtype)

        if physical_numeric and unique_count == 2 and set(numeric.dropna().unique().tolist()).issubset({0, 1}):
            bool_values = numeric.map({0: False, 1: True}).astype("boolean")
            return {
                "semantic_type": "boolean", "reason": "Numeric values contain only 0 and 1.",
                "_boolean_values": bool_values,
            }

        date_result = cls._parse_dates(values)
        date_ratio = date_result["sample_valid_ratio"]
        if date_result["date_like"] and date_ratio >= cls.DATE_PARSE_THRESHOLD:
            return {
                "semantic_type": "datetime", "reason": "At least the configured share of date-like values parse as timestamps.",
                "_date_values": date_result["parsed"],
                "invalid_date_count": int(date_result["invalid_count"]),
                "date_valid_ratio": date_result["valid_ratio"],
                "date_detection_sample_ratio": date_ratio,
                "date_detection_sample_size": date_result["sample_size"],
                "date_like": True,
            }

        if physical_numeric or numeric_ratio >= cls.NUMERIC_PARSE_THRESHOLD:
            inferred_string = not physical_numeric
            semantic = "numeric_string" if inferred_string else (
                "integer" if pd.api.types.is_integer_dtype(series.dtype) else "decimal"
            )
            if inferred_string and pd.api.types.is_integer_dtype(numeric.dropna().dtype):
                semantic = "numeric_string"
            return {
                "semantic_type": semantic,
                "reason": "Physical numeric dtype." if not inferred_string else "At least the configured share of values parse numerically.",
                "_numeric_values": numeric,
                "numeric_valid_ratio": numeric_ratio,
                "format_validity_ratio": numeric_ratio if inferred_string else 1.0,
            }

        if (
            0 < numeric_ratio < cls.NUMERIC_PARSE_THRESHOLD
            or (date_result["date_like"] and date_ratio < cls.DATE_PARSE_THRESHOLD)
        ):
            numeric_valid_count = int(numeric.notna().sum())
            date_valid_count = int(date_result["parsed"].notna().sum())
            consistent_value_count = max(numeric_valid_count, date_valid_count)
            consistency = consistent_value_count / len(values)
            return {
                "semantic_type": "mixed", "reason": "Values contain a partial numeric or date-like pattern.",
                "_numeric_values": numeric,
                "numeric_valid_ratio": numeric_ratio,
                "mixed_value_count": int(len(values) - consistent_value_count),
                "_date_values": date_result["parsed"],
                "invalid_date_count": int(date_result["invalid_count"]),
                "date_valid_ratio": date_result["valid_ratio"],
                "date_detection_sample_ratio": date_ratio,
                "date_detection_sample_size": date_result["sample_size"],
                "date_like": date_result["date_like"],
                "type_consistency_ratio": consistency,
            }

        if pd.api.types.is_datetime64_any_dtype(series.dtype):
            parsed = pd.to_datetime(values, errors="coerce", utc=True)
            return {
                "semantic_type": "datetime", "reason": "Physical datetime dtype.",
                "_date_values": parsed, "invalid_date_count": int(parsed.isna().sum()),
                "date_valid_ratio": float(parsed.notna().mean()),
            }

        average_length = float(values.astype("string").str.len().mean())
        if average_length >= 80:
            semantic = "text"
        elif unique_count >= cls.IDENTIFIER_MIN_VALUES and unique_count / len(values) >= cls.IDENTIFIER_UNIQUENESS_RATIO:
            semantic = "identifier"
        else:
            semantic = "categorical"
        return {"semantic_type": semantic, "reason": "Inferred from value cardinality and text length."}

    @staticmethod
    def _missing_mask(series: pd.Series) -> pd.Series:
        mask = series.isna()
        if pd.api.types.is_object_dtype(series.dtype) or pd.api.types.is_string_dtype(series.dtype):
            mask = mask | series.astype("string").str.strip().eq("").fillna(False)
        return mask

    @staticmethod
    def _empty_count(series: pd.Series) -> int:
        if not (pd.api.types.is_object_dtype(series.dtype) or pd.api.types.is_string_dtype(series.dtype)):
            return 0
        return int(series.astype("string").str.strip().eq("").fillna(False).sum())

    @classmethod
    def _numeric_statistics(cls, numeric: pd.Series, original: pd.Series, bins: int) -> Dict[str, Any]:
        numeric = numeric.replace([np.inf, -np.inf], np.nan).dropna()
        count = len(numeric)
        if not count:
            return {"count": 0, "histogram": {"bin_edges": [], "counts": []}}

        q = numeric.quantile([0.01, 0.05, 0.10, 0.25, 0.50, 0.75, 0.90, 0.95, 0.99])
        q1, q3 = float(q.loc[0.25]), float(q.loc[0.75])
        iqr = q3 - q1
        lower, upper = q1 - 1.5 * iqr, q3 + 1.5 * iqr
        outlier_mask = (numeric < lower) | (numeric > upper)
        inliers = numeric.loc[~outlier_mask]
        indexed_numeric = pd.to_numeric(original, errors="coerce")
        indexed_numeric = indexed_numeric.replace([np.inf, -np.inf], np.nan)
        indexed_outliers = indexed_numeric[(indexed_numeric < lower) | (indexed_numeric > upper)]
        histogram_counts, edges = np.histogram(numeric.to_numpy(dtype=float), bins=bins)
        std = float(numeric.std(ddof=1)) if count > 1 else None
        skew = float(numeric.skew()) if count >= 3 else None
        kurtosis = float(numeric.kurt()) if count >= 4 else None
        zscore_eligible = count >= 8 and std is not None and std > 0 and skew is not None and abs(skew) <= 2
        zscore_count = None
        if zscore_eligible:
            zscore_count = int((numeric.sub(numeric.mean()).abs().div(std) > 3).sum())

        modes = numeric.mode(dropna=True).head(5).tolist()
        observations = [
            {"row_index": cls._json_safe_value(index), "value": float(value)}
            for index, value in indexed_outliers.head(cls.OUTLIER_PREVIEW_LIMIT).items()
        ]
        return {
            "count": int(count),
            "mean": float(numeric.mean()),
            "median": float(numeric.median()),
            "mode": [cls._json_safe_value(v) for v in modes],
            "minimum": float(numeric.min()),
            "maximum": float(numeric.max()),
            "standard_deviation": std,
            "variance": float(numeric.var(ddof=1)) if count > 1 else None,
            "quartiles": {"q1": q1, "q2": float(q.loc[0.50]), "q3": q3},
            "interquartile_range": float(iqr),
            "percentiles": {str(int(p * 100)): float(q.loc[p]) for p in q.index},
            "skewness": skew,
            "kurtosis": kurtosis,
            "zero_count": int((numeric == 0).sum()),
            "negative_count": int((numeric < 0).sum()),
            "iqr_outlier_count": int(outlier_mask.sum()),
            "finite_value_count": int(count),
            "outlier_method": "IQR fences: Q1 - 1.5 * IQR and Q3 + 1.5 * IQR",
            "outlier_bounds": {"lower": lower, "upper": upper},
            "outlier_observations": observations,
            "outlier_observation_limit": cls.OUTLIER_PREVIEW_LIMIT,
            "z_score_analysis": {
                "eligible": zscore_eligible,
                "threshold": 3,
                "outlier_count": zscore_count,
                "reason": None if zscore_eligible else "Requires at least 8 observations, non-zero standard deviation, and absolute skewness no greater than 2.",
            },
            "histogram": {
                "bin_edges": [float(edge) for edge in edges.tolist()],
                "counts": [int(value) for value in histogram_counts.tolist()],
                "bins": int(bins),
            },
            "box_plot": {
                "minimum": float(numeric.min()),
                "q1": q1,
                "median": float(q.loc[0.50]),
                "q3": q3,
                "maximum": float(numeric.max()),
                "whisker_minimum": float(inliers.min()) if len(inliers) else float(numeric.min()),
                "whisker_maximum": float(inliers.max()) if len(inliers) else float(numeric.max()),
                "lower_iqr_fence": lower,
                "upper_iqr_fence": upper,
            },
        }

    @classmethod
    def _value_distribution(cls, values: Iterable[Any], limit: int, denominator: int) -> Dict[str, Any]:
        series = values if isinstance(values, pd.Series) else pd.Series(list(values))
        counts = series.value_counts(dropna=True).head(limit)
        rows = [
            {
                "value": cls._json_safe_value(value),
                "count": int(count),
                "percentage": cls._percent(int(count), denominator),
            }
            for value, count in counts.items()
        ]
        return {
            "kind": "categorical",
            "values": rows,
            "limit": limit,
            "unique_count": int(series.nunique(dropna=True)),
            "other_count": max(0, int(series.notna().sum()) - sum(row["count"] for row in rows)),
        }

    @staticmethod
    def _text_statistics(values: pd.Series) -> Dict[str, Any]:
        if not len(values):
            return {"minimum_text_length": None, "maximum_text_length": None, "average_text_length": None}
        lengths = values.astype("string").str.len().dropna()
        return {
            "minimum_text_length": int(lengths.min()) if len(lengths) else None,
            "maximum_text_length": int(lengths.max()) if len(lengths) else None,
            "average_text_length": float(lengths.mean()) if len(lengths) else None,
        }

    @staticmethod
    def _category_format_analysis(values: pd.Series) -> Dict[str, Any]:
        strings = values.astype("string").dropna()
        normalized = strings.str.strip().str.casefold()
        groups = pd.DataFrame({"raw": strings, "normalized": normalized})
        variants = groups.groupby("normalized", dropna=False)["raw"].nunique()
        inconsistent = set(variants[variants > 1].index.tolist())
        affected = groups[groups["normalized"].isin(inconsistent)]
        examples = []
        for key in sorted(inconsistent)[:10]:
            raw_values = groups.loc[groups["normalized"] == key, "raw"].drop_duplicates().head(5).tolist()
            examples.append({"normalized_value": str(key), "variants": [str(v) for v in raw_values]})
        return {
            "inconsistent_value_count": int(affected["raw"].nunique()),
            "affected_row_count": int(len(affected)),
            "examples": examples,
            "method": "Values that differ only by leading/trailing whitespace or letter case are grouped for review.",
        }

    @classmethod
    def _parse_dates(cls, values: pd.Series) -> Dict[str, Any]:
        if pd.api.types.is_datetime64_any_dtype(values.dtype):
            parsed = pd.to_datetime(values, errors="coerce", utc=True)
            valid_ratio = float(parsed.notna().mean()) if len(values) else 0
            return {"parsed": parsed, "valid_ratio": valid_ratio, "sample_valid_ratio": valid_ratio, "sample_size": len(values), "invalid_count": int(parsed.isna().sum()), "date_like": True}
        text = values.astype("string").str.strip()
        sample = text
        if len(sample) > 1000:
            positions = np.linspace(0, len(sample) - 1, 1000, dtype=int)
            sample = sample.iloc[positions]
        date_pattern = r"(?:\d{1,4}[-/]\d{1,2}[-/]\d{1,4}|\d{4}[-/]\d{1,2}|\d{1,2}:\d{2})"
        date_like = bool(sample.str.contains(date_pattern, regex=True, na=False).mean() >= 0.5) if len(sample) else False
        if not date_like:
            empty = pd.Series(pd.NaT, index=values.index, dtype="datetime64[ns]")
            return {"parsed": empty, "valid_ratio": 0.0, "sample_valid_ratio": 0.0, "sample_size": len(sample), "invalid_count": len(values), "date_like": False}
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            parsed_sample = pd.to_datetime(sample, errors="coerce", utc=True)
        sample_valid_ratio = float(parsed_sample.notna().mean()) if len(parsed_sample) else 0.0
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            parsed = pd.to_datetime(text, errors="coerce", utc=True)
        return {
            "parsed": parsed,
            "valid_ratio": float(parsed.notna().mean()) if len(parsed) else 0.0,
            "sample_valid_ratio": sample_valid_ratio,
            "sample_size": len(sample),
            "invalid_count": int(parsed.isna().sum()),
            "date_like": date_like,
        }

    @classmethod
    def _date_statistics(
        cls, parsed: Dict[str, Any], values: pd.Series, category_limit: int, missing_count: int
    ) -> Dict[str, Any]:
        date_values = parsed["date_values"]
        valid = date_values.dropna()
        raw_strings = values.astype("string").dropna()
        format_patterns = raw_strings.str.replace(r"\d", "9", regex=True).value_counts()
        format_denominator = int(format_patterns.sum())
        dominant_format_ratio = (
            float(format_patterns.iloc[0] / format_denominator) if format_denominator else None
        )
        temporal = []
        if len(valid):
            period_values = valid.dt.tz_localize(None) if getattr(valid.dt, "tz", None) is not None else valid
            periods = period_values.dt.to_period("M").astype(str).value_counts().sort_index()
            temporal = [
                {"period": str(period), "count": int(count)}
                for period, count in periods.tail(max(12, category_limit)).items()
            ]
        return {
            "earliest": valid.min().isoformat() if len(valid) else None,
            "latest": valid.max().isoformat() if len(valid) else None,
            "date_range_days": int((valid.max() - valid.min()).days) if len(valid) > 1 else 0,
            "valid_date_count": int(len(valid)),
            "invalid_date_count": int(parsed["invalid_date_count"]),
            "date_format_consistency": dominant_format_ratio,
            "observed_format_patterns": int(len(format_patterns)),
            "temporal_distribution": temporal,
            "missing_date_count": int(missing_count),
        }

    @classmethod
    def _dataset_issues(
        cls,
        columns: List[Dict[str, Any]],
        rows: int,
        column_count: int,
        missing: int,
        duplicates: int,
    ) -> List[Dict[str, Any]]:
        issues: List[Dict[str, Any]] = []
        total_cells = rows * column_count

        def add(code, severity, scope, column, message, count, denominator, unit, method, support=None):
            issues.append(cls._issue(
                code, severity, scope, column, message, count,
                denominator=denominator, affected_unit=unit,
                detection_method=method, supporting_statistics=support,
            ))

        if missing:
            add("missing_values", "warning", "dataset", None,
                "Missing or whitespace-only values were found.", missing, total_cells, "cells",
                "Pandas missing-value detection plus strings that are empty after trimming whitespace.",
                {"rows": rows, "columns": column_count, "total_cells": total_cells})
        if duplicates:
            add("duplicate_rows", "warning", "dataset", None,
                "Duplicate rows were found; they are reported for review.", duplicates, rows, "rows",
                "Exact row equality across all columns; the first occurrence is not counted as a duplicate.",
                {"duplicate_definition": "Exact equality across all dataset columns."})
        for column in columns:
            name = column["name"]
            count = column["count"]
            if column["missing_count"]:
                add("missing_values", "warning", "column", name,
                    "Missing or whitespace-only values were found in this column.", column["missing_count"], rows, "rows",
                    "Pandas missing-value detection plus strings that are empty after trimming whitespace.",
                    {"empty_value_count": column["empty_value_count"]})
            if column["is_constant"]:
                add("constant_column", "info", "column", name,
                    "This column has one distinct non-missing value.", count, rows, "rows",
                    "Exact distinct count among non-missing values equals one.",
                    {"unique_count": column["unique_count"]})
            if column["is_high_cardinality"]:
                add("high_cardinality", "info", "column", name,
                    "This column has high cardinality relative to its row count.", count, rows, "rows",
                    f"Unique count is at least {cls.HIGH_CARDINALITY_MIN_UNIQUE} and unique/non-missing ratio is at least {cls.HIGH_CARDINALITY_RATIO:.2f}.",
                    {"unique_count": column["unique_count"], "cardinality_ratio": column["cardinality_ratio"]})
            if column["is_potential_identifier"]:
                add("potential_identifier", "info", "column", name,
                    "High uniqueness suggests this may be an identifier; confirm its meaning.", count, rows, "rows",
                    f"At least {cls.IDENTIFIER_MIN_VALUES} unique values and unique/non-missing ratio is at least {cls.IDENTIFIER_UNIQUENESS_RATIO:.2f}.",
                    {"unique_count": column["unique_count"], "cardinality_ratio": column["cardinality_ratio"]})
            if column.get("non_finite_value_count", 0):
                add("non_finite_values", "warning", "column", name,
                    "Non-finite numeric values are excluded from numerical summaries.", column["non_finite_value_count"], count, "values",
                    "Numerical infinity checks after semantic type parsing.",
                    {"non_finite_value_count": column["non_finite_value_count"]})
            detection = column.get("type_detection", {})
            if "mixed_type" in column["quality_indicators"]:
                add("mixed_type", "warning", "column", name,
                    "Values show mixed type patterns.", detection.get("mixed_value_count", 0), count, "values",
                    "The non-missing numeric or date parse candidate with the highest valid count is treated as the dominant type pattern.",
                    {key: detection.get(key) for key in ("type_consistency_ratio", "numeric_valid_ratio", "date_valid_ratio")})
            if "invalid_dates" in column["quality_indicators"]:
                add("invalid_dates", "warning", "column", name,
                    "Some non-missing values did not parse as dates.", detection.get("invalid_date_count", 0), count, "values",
                    "Date-like values are parsed with pandas; the configured date detection threshold determines whether the column is classified as a date candidate.",
                    {key: detection.get(key) for key in ("date_valid_ratio", "date_detection_sample_ratio", "date_detection_sample_size")})
            if "inconsistent_category_format" in column["quality_indicators"]:
                formatting = column.get("category_format_analysis", {})
                add("inconsistent_category_format", "warning", "column", name,
                    "Category values differ by case or surrounding whitespace.", formatting.get("affected_row_count", 0), rows, "rows",
                    formatting.get("method", "Values are grouped by trimmed, case-insensitive representation."),
                    {key: formatting.get(key) for key in ("inconsistent_value_count", "examples")})
            if column.get("potential_outlier_count", 0):
                statistics = column.get("statistics") or {}
                add("statistical_outliers", "info", "column", name,
                    "Potential statistical outliers are shown for review; this is not a validity judgment.", column["potential_outlier_count"], statistics.get("finite_value_count"), "values",
                    statistics.get("outlier_method", "IQR fences at 1.5 times the interquartile range."),
                    {"outlier_bounds": statistics.get("outlier_bounds"), "z_score_analysis": statistics.get("z_score_analysis")})
        if rows == 0:
            add("empty_dataset", "warning", "dataset", None,
                "The dataset contains no data rows.", 0, None, "rows", "Exact row count equals zero.")
        if column_count == 0:
            add("no_columns", "warning", "dataset", None,
                "The dataset contains no columns.", 0, None, "columns", "Exact column count equals zero.")
        return issues

    @classmethod
    def _quality_score(
        cls,
        *,
        row_count: int,
        column_count: int,
        missing_count: int,
        duplicate_count: int,
        column_profiles: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        total_cells = row_count * column_count
        components: Dict[str, Optional[float]] = {
            "completeness": 100 * (total_cells - missing_count) / total_cells if total_cells else None,
            "row_uniqueness": 100 * (row_count - duplicate_count) / row_count if row_count else None,
            "type_consistency": None,
            "format_validity": None,
        }
        mixed = [c.get("type_detection", {}).get("type_consistency_ratio") for c in column_profiles if c["semantic_type"] == "mixed"]
        mixed = [float(value) for value in mixed if value is not None]
        if mixed:
            components["type_consistency"] = 100 * sum(mixed) / len(mixed)
        format_rates = []
        for column in column_profiles:
            detection = column.get("type_detection", {})
            if column["semantic_type"] == "datetime":
                rate = detection.get("date_valid_ratio")
            elif column["semantic_type"] == "mixed" and detection.get("date_like"):
                rate = detection.get("date_valid_ratio")
            elif column["semantic_type"] == "numeric_string":
                rate = detection.get("format_validity_ratio")
            else:
                rate = None
            if rate is not None:
                format_rates.append(float(rate))
        if format_rates:
            components["format_validity"] = 100 * sum(format_rates) / len(format_rates)

        available = {key: value for key, value in components.items() if value is not None}
        total_weight = sum(cls.QUALITY_WEIGHTS[key] for key in available)
        score = (
            sum(value * cls.QUALITY_WEIGHTS[key] for key, value in available.items()) / total_weight
            if total_weight else None
        )
        if score is None:
            grade = "unavailable"
        elif score >= 90:
            grade = "strong"
        elif score >= 75:
            grade = "good"
        elif score >= 60:
            grade = "review"
        else:
            grade = "attention"
        return {
            "score": round(score, 1) if score is not None else None,
            "grade": grade,
            "components": {key: round(value, 1) if value is not None else None for key, value in components.items()},
            "weights": cls.QUALITY_WEIGHTS,
            "available_dimensions": list(available),
            "methodology": {
                "formula": "Weighted mean of available dimensions; available weights are renormalized to sum to 1.",
                "weights": cls.QUALITY_WEIGHTS,
                "completeness": "100 * (total_cells - missing_or_empty_cells) / total_cells; total_cells = rows * columns; whitespace-only strings count as empty.",
                "row_uniqueness": "100 * (rows - duplicate_rows_after_first_occurrence) / rows; duplicate rows use exact equality across all columns.",
                "type_consistency": "Unweighted mean of each mixed column's dominant numeric/date parse share over non-missing values; unavailable when there are no mixed columns.",
                "format_validity": "Unweighted mean of successful parse/non-missing ratios for inferred date and numeric-string columns; unavailable when neither type is present.",
                "unavailable_dimensions": "Excluded and remaining weights renormalized. Empty denominators are unavailable.",
                "thresholds": {
                    "numeric_parse_ratio": cls.NUMERIC_PARSE_THRESHOLD,
                    "date_parse_ratio": cls.DATE_PARSE_THRESHOLD,
                    "high_cardinality_min_unique": cls.HIGH_CARDINALITY_MIN_UNIQUE,
                    "high_cardinality_unique_ratio": cls.HIGH_CARDINALITY_RATIO,
                    "identifier_min_unique": cls.IDENTIFIER_MIN_VALUES,
                    "identifier_unique_ratio": cls.IDENTIFIER_UNIQUENESS_RATIO,
                    "outlier_iqr_multiplier": 1.5,
                    "z_score_threshold": 3,
                    "z_score_minimum_observations": 8,
                },
                "limitations": "Measures structural completeness and detectable consistency only; it does not measure business correctness. Outliers do not reduce the score.",
            },
        }

    @classmethod
    def _issue(
        cls,
        code: str,
        severity: str,
        scope: str,
        column: Optional[str],
        message: str,
        count: int,
        *,
        denominator: Optional[int],
        affected_unit: str,
        detection_method: str,
        supporting_statistics: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        return {
            "issue_type": code,
            "code": code,
            "severity": severity,
            "scope": scope,
            "column": column,
            "affected_count": int(count),
            "affected_percentage": cls._percent(int(count), denominator or 0),
            "affected_unit": affected_unit,
            "detection_method": detection_method,
            "explanation": message,
            "message": message,
            "supporting_statistics": supporting_statistics or {},
        }

    @staticmethod
    def _percent(numerator: int, denominator: int) -> Optional[float]:
        return round(100 * numerator / denominator, 2) if denominator else None

    @classmethod
    def _check_profile_size(cls, df: pd.DataFrame) -> None:
        if len(df.columns) > cls.MAX_PROFILE_COLUMNS:
            raise cls.ProfileLimitExceeded(
                f"Profiling is limited to {cls.MAX_PROFILE_COLUMNS:,} columns in the current in-memory configuration"
            )
        if len(df) > cls.MAX_PROFILE_ROWS:
            raise cls.ProfileLimitExceeded(
                f"Profiling is limited to {cls.MAX_PROFILE_ROWS:,} rows in the current in-memory configuration"
            )
        if len(df) * len(df.columns) > cls.MAX_PROFILE_CELLS:
            raise cls.ProfileLimitExceeded(
                f"Profiling is limited to {cls.MAX_PROFILE_CELLS:,} dataset cells in the current in-memory configuration"
            )

    @classmethod
    def _json_safe(cls, value: Any) -> Any:
        if isinstance(value, dict):
            return {str(key): cls._json_safe(item) for key, item in value.items()}
        if isinstance(value, (list, tuple)):
            return [cls._json_safe(item) for item in value]
        if isinstance(value, np.ndarray):
            return cls._json_safe(value.tolist())
        if isinstance(value, (np.integer,)):
            return int(value)
        if isinstance(value, (np.floating, float)):
            return float(value) if math.isfinite(float(value)) else None
        if isinstance(value, (np.bool_,)):
            return bool(value)
        if value is pd.NA or value is pd.NaT:
            return None
        if isinstance(value, pd.Timestamp):
            return value.isoformat()
        if isinstance(value, (str, int, bool)) or value is None:
            return value
        if hasattr(value, "item"):
            try:
                return cls._json_safe(value.item())
            except (ValueError, TypeError):
                pass
        return str(value)

    @classmethod
    def _json_safe_value(cls, value: Any) -> Any:
        return cls._json_safe(value)

    @classmethod
    def get_row_count(cls, file_path: str) -> int:
        """Legacy helper retained for existing callers."""
        return int(pd.read_csv(file_path).shape[0])
