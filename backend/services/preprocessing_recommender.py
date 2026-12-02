"""Explainable preprocessing suggestions derived from Phase 1 profiles."""

from __future__ import annotations

from difflib import SequenceMatcher
from typing import Any

import pandas as pd

from services.data_profiler import DataProfiler


class PreprocessingRecommender:
    @classmethod
    def recommend(cls, frame: pd.DataFrame) -> dict[str, Any]:
        profile = DataProfiler.profile_dataframe(frame, column_limit=None)
        recommendations: list[dict[str, Any]] = []
        rows = len(frame)

        def add(code, issue, column, count, percentage, technique, alternatives, explanation, evidence, params, impact, risk, applicable=True, affected_unit="records"):
            recommendations.append({
                "id": f"{code}:{column or 'dataset'}", "issue_type": issue, "column": column,
                "affected_record_count": int(count), "affected_percentage": percentage,
                "affected_unit": affected_unit,
                "technique": technique, "alternatives": alternatives, "explanation": explanation,
                "supporting_evidence": evidence, "suggested_parameters": params, "potential_impact": impact,
                "risk_level": risk, "manual_review_required": True,
                "applicable": bool(applicable),
            })

        for column in profile["columns"]:
            name = column["name"]
            missing = int(column["missing_count"])
            semantic = column["semantic_type"]
            numeric = semantic in {"numeric", "numeric_string"} or column.get("statistics", {}).get("mean") is not None
            if missing:
                is_identifier = column.get("is_potential_identifier", False)
                skew = column.get("statistics", {}).get("skewness") if numeric else None
                outliers = column.get("statistics", {}).get("iqr_outlier_count", 0) if numeric else 0
                alternatives = ["mode", "constant", "leave_missing"]
                params = {"column": name, "method": "median" if numeric else "mode"}
                if numeric:
                    alternatives = ["mean", "median", "mode", "constant", "knn", "leave_missing"]
                    if skew is not None and abs(skew) < 1 and not outliers:
                        params["method"] = "mean"
                        reason = "The numerical distribution is approximately symmetric and no IQR outliers were detected, so the observed mean is a transparent baseline."
                    else:
                        params["method"] = "median"
                        reason = "Median imputation is less sensitive to skew and extreme observations than mean imputation."
                else:
                    reason = "Mode preserves an observed category; review the affected values before applying, especially for high-cardinality columns."
                if is_identifier:
                    params["method"] = "constant"
                    params["value"] = ""
                    reason = "This column looks identifier-like; imputing a statistical value could fabricate identifiers, so no fill is preferred without domain review."
                add("missing", "missing_values", name, missing, column["missing_percentage"],
                    "manual_review" if is_identifier else f"impute_{params['method']}", alternatives, reason,
                    {"semantic_type": semantic, "unique_count": column["unique_count"], "skewness": skew, "iqr_outlier_count": outliers},
                    params, "Fills missing cells; changes completeness and may alter distributions.", "high" if is_identifier or column["missing_percentage"] > 20 else "medium", not is_identifier)

            if semantic == "mixed":
                evidence = column.get("type_detection", {})
                add("mixed", "mixed_type", name, evidence.get("mixed_value_count", 0),
                    round(evidence.get("mixed_value_count", 0) * 100 / max(1, column["count"]), 2),
                    "convert_type", ["normalize_text", "leave_unchanged"],
                    "Values do not consistently match one inferred numeric or date pattern. Inspect failed rows before conversion; invalid values are never coerced silently.",
                    evidence, {"column": name, "target_type": "text"}, "A safe type conversion may make column operations more predictable.", "medium")

            if semantic == "numeric_string" and not column.get("is_potential_identifier", False):
                add("numeric_string", "numeric_values_stored_as_text", name, column["count"], 100,
                    "convert_type", ["keep_text", "inspect_locale"],
                    "Values consistently parse as numbers but are physically stored as text. Conversion enables numeric analysis; inspect locale separators and failed-value previews first.",
                    {"valid_numeric_count": column["count"], "physical_type": column["physical_type"]},
                    {"column": name, "target_type": "numeric", "allow_failures": False},
                    "Changes physical representation; identifier-like columns are excluded to protect leading zeros.", "medium")

            invalid_dates = int((column.get("date_analysis") or {}).get("invalid_date_count", 0))
            if semantic == "datetime" and invalid_dates:
                add("invalid_dates", "invalid_dates", name, invalid_dates,
                    round(invalid_dates * 100 / max(1, column["count"]), 2), "convert_type",
                    ["provide_date_format", "leave_as_text"],
                    "Some date-like values did not parse. Specify the source format and preview failed rows before accepting conversion.",
                    column["date_analysis"], {"column": name, "target_type": "datetime", "allow_failures": False},
                    "Valid values become timestamps; failed conversions block approval.", "medium")

            if numeric:
                outliers = int(column.get("statistics", {}).get("iqr_outlier_count", 0))
                if outliers:
                    add("outliers", "statistical_outliers", name, outliers,
                        round(outliers * 100 / max(1, column["count"]), 2), "flag_outliers",
                        ["z_score", "review_only", "clip_after_review"],
                        "The Phase 1 IQR fence identifies observations for review. Outliers are not assumed to be invalid and are never removed automatically.",
                        {"iqr_outlier_count": outliers, "iqr": column["statistics"].get("iqr"), "outlier_preview": column["statistics"].get("outlier_observations", [])},
                        {"column": name, "method": "iqr"}, "Adds an indicator column without changing original values.", "high")

            if column.get("category_format_analysis", {}).get("affected_row_count", 0):
                analysis = column["category_format_analysis"]
                add("category_format", "inconsistent_category_formatting", name, analysis["affected_row_count"],
                    round(analysis["affected_row_count"] * 100 / max(1, rows), 2), "normalize_text",
                    ["trim", "lowercase", "uppercase", "title_case", "manual_mapping"],
                    "Values differ only in surrounding whitespace or case patterns. Normalization can combine categories, so confirm that case is not meaningful.",
                    analysis, {"column": name, "trim": True, "collapse_whitespace": True, "case": "lower"},
                    "May merge differently-cased categories; values remain reviewable in the preview.", "medium")

            if semantic in {"categorical", "text"}:
                observed = column.get("distribution", {}).get("values", [])
                labels = [str(item.get("value", "")) for item in observed]
                candidates = []
                for left_index, left in enumerate(labels):
                    for right in labels[left_index + 1:]:
                        a, b = left.casefold().strip(), right.casefold().strip()
                        if a and b and a != b:
                            similarity = SequenceMatcher(None, a, b).ratio()
                            if similarity >= .88:
                                candidates.append({"value_a": left, "value_b": right, "similarity_ratio": round(similarity, 3)})
                                if len(candidates) >= 10: break
                    if len(candidates) >= 10: break
                if candidates:
                    add("similar_categories", "potential_category_spelling_variants", name, len(candidates), None,
                        "manual_mapping", ["review_suggestions", "leave_unchanged"],
                        "Text values are similar by character sequence. Suggestions are not calibrated probabilities; no categories are merged automatically.",
                        {"method": "difflib.SequenceMatcher normalized character ratio ≥ 0.88", "candidate_pairs": candidates},
                        {"column": name, "mapping": {}}, "A manually approved mapping may combine categories.", "medium", False, "candidate_pairs")

        duplicates = int(profile["duplicate_row_count"])
        if duplicates:
            add("duplicates", "duplicate_rows", None, duplicates, profile["duplicate_row_percentage"],
                "drop_duplicates", ["keep_first", "keep_last", "review_only"],
                "Rows are exact matches across all columns. Identical transactions may be legitimate, so removal always requires confirmation.",
                {"definition": "Exact equality across all columns", "duplicate_row_count": duplicates},
                {"keep": "first"}, "Removes repeated rows and changes row totals and aggregates.", "high")

        return {
            "rows_analyzed": rows,
            "statistics_scope": profile.get("statistics_scope", "exact"),
            "data_quality": profile["data_quality"],
            "issue_count": len(profile["potential_issues"]),
            "recommendations": recommendations,
            "note": "Suggestions are deterministic statistical rules, not calibrated probabilities. They do not establish business correctness and nothing is applied automatically.",
        }
