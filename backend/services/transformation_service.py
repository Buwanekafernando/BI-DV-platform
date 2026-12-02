"""Validated, deterministic transformations shared by preview and query paths."""

from __future__ import annotations

import re
import ast
from typing import Any, Dict, List

import numpy as np
import pandas as pd


class TransformationError(ValueError):
    """A transformation cannot be safely applied to the current frame."""


class TransformationService:
    LEGACY_TYPES = {"rename", "drop", "type_convert", "filter", "sort", "derived_column"}
    SAFE_TYPES = {
        "impute", "drop_rows", "drop_columns", "drop_duplicates", "convert_type",
        "normalize_text", "replace_values", "add_missing_indicator", "clip", "round",
        "scale", "log_transform", "flag_outliers", "fill_ordered", "map_categories",
    }

    @classmethod
    def apply_transformations(cls, df: pd.DataFrame, transformations: List[Dict[str, Any]] | None) -> pd.DataFrame:
        result = df.copy()
        for index, step in enumerate(transformations or []):
            try:
                result = cls.apply_step(result, step)
            except Exception as exc:
                label = step.get("description") or step.get("type", "unknown")
                raise TransformationError(f"Step {index + 1} ({label}) failed: {exc}") from exc
        return result

    @classmethod
    def apply_step(cls, df: pd.DataFrame, step: Dict[str, Any]) -> pd.DataFrame:
        if not isinstance(step, dict) or not isinstance(step.get("params", {}), dict):
            raise TransformationError("Transformation step must contain a type and parameter object")
        kind, params = step.get("type"), step.get("params", {})
        if kind not in cls.LEGACY_TYPES | cls.SAFE_TYPES:
            raise TransformationError(f"Unsupported transformation type: {kind}")
        result = df.copy()

        def require_column(column):
            if not isinstance(column, str) or column not in result.columns:
                raise TransformationError(f"Column not found: {column}")
            return column

        if kind == "rename":
            mapping = params.get("columns") or {}
            if not mapping or any(source not in result.columns for source in mapping):
                raise TransformationError("Rename requires existing source columns")
            if len(set(mapping.values())) != len(mapping.values()) or any(not str(name).strip() for name in mapping.values()):
                raise TransformationError("New column names must be non-empty and unique")
            collisions = (set(mapping.values()) & set(result.columns)) - set(mapping)
            if collisions:
                raise TransformationError(f"Rename would overwrite columns: {', '.join(collisions)}")
            return result.rename(columns=mapping)

        if kind in {"drop", "drop_columns"}:
            columns = params.get("columns") or ([params["column"]] if params.get("column") else [])
            if not columns or any(column not in result.columns for column in columns):
                raise TransformationError("Select one or more existing columns to remove")
            return result.drop(columns=columns)

        if kind == "drop_rows":
            where = params.get("where", "missing")
            columns = params.get("columns") or ([params.get("column")] if params.get("column") else list(result.columns))
            if any(column not in result.columns for column in columns):
                raise TransformationError("Row removal references an unknown column")
            mask = result[columns].isna().any(axis=1) if where == "any_missing" else result[columns].isna().all(axis=1)
            return result.loc[~mask]

        if kind == "drop_duplicates":
            subset = params.get("columns") or params.get("subset")
            if subset and any(column not in result.columns for column in subset):
                raise TransformationError("Duplicate key contains an unknown column")
            return result.drop_duplicates(subset=subset, keep=params.get("keep", "first"))

        if kind in {"type_convert", "convert_type"}:
            column = require_column(params.get("column"))
            dtype = params.get("dtype", params.get("target_type"))
            before_valid = result[column].notna()
            if dtype in {"numeric", "float", "decimal", "integer", "int"}:
                text = result[column].astype("string").str.strip()
                decimal = params.get("decimal_separator", ".")
                thousands = params.get("thousands_separator")
                if not isinstance(decimal, str) or len(decimal) != 1 or (thousands is not None and (not isinstance(thousands, str) or len(thousands) != 1 or thousands == decimal)):
                    raise TransformationError("Decimal and thousands separators must be distinct single characters")
                if thousands:
                    text = text.str.replace(thousands, "", regex=False)
                if decimal != ".":
                    text = text.str.replace(decimal, ".", regex=False)
                converted = pd.to_numeric(text, errors="coerce")
                if dtype in {"integer", "int"}:
                    fractional = converted.notna() & (converted % 1 != 0)
                    if fractional.any():
                        raise TransformationError(f"{int(fractional.sum())} values are not whole numbers")
                    converted = converted.astype("Int64")
            elif dtype in {"datetime", "date", "timestamp"}:
                converted = pd.to_datetime(result[column], errors="coerce", format=params.get("format"), dayfirst=params.get("dayfirst", False))
            elif dtype in {"boolean", "bool"}:
                mapping = {str(key).casefold(): value for key, value in (params.get("mapping") or {"true": True, "false": False, "yes": True, "no": False, "1": True, "0": False}).items()}
                converted = result[column].map(lambda value: mapping.get(str(value).strip().casefold()) if pd.notna(value) else pd.NA).astype("boolean")
            elif dtype in {"text", "str", "string"}:
                converted = result[column].astype("string")
            else:
                raise TransformationError("Target type must be numeric, integer, datetime, boolean, or text")
            failures = int((before_valid & converted.isna()).sum())
            if failures and not params.get("allow_failures", False):
                raise TransformationError(f"Conversion would turn {failures} existing values into missing values; review failures before accepting")
            result[column] = converted
            return result

        if kind == "impute":
            column = require_column(params.get("column"))
            method = params.get("method", "median")
            values = result[column]
            missing = values.isna() | values.astype("string").str.strip().eq("").fillna(False)
            if not missing.any():
                return result
            if method == "mean":
                fill_value = pd.to_numeric(values, errors="coerce").mean()
            elif method == "median":
                fill_value = pd.to_numeric(values, errors="coerce").median()
            elif method == "mode":
                modes = values[~missing].mode(dropna=True)
                if modes.empty: raise TransformationError("No observed value is available for mode imputation")
                fill_value = modes.iloc[0]
            elif method == "constant": fill_value = params.get("value", "")
            elif method == "knn":
                result[column] = cls._knn_impute(result, column, missing)
                return result
            else: raise TransformationError("Unsupported imputation method")
            if pd.isna(fill_value): raise TransformationError("No valid value is available for this imputation")
            result.loc[missing, column] = fill_value
            return result

        if kind == "fill_ordered":
            column = require_column(params.get("column"))
            if params.get("order_by"):
                order = params["order_by"]
                if order not in result.columns: raise TransformationError(f"Order column not found: {order}")
                result = result.sort_values(order, kind="stable")
            return result.assign(**{column: result[column].ffill() if params.get("direction", "forward") == "forward" else result[column].bfill()})

        if kind in {"normalize_text", "replace_values", "map_categories"}:
            column = require_column(params.get("column"))
            values = result[column].astype("string")
            if kind == "replace_values": return result.assign(**{column: result[column].replace(params.get("mapping", {}))})
            if kind == "map_categories": return result.assign(**{column: result[column].map(lambda value: params.get("mapping", {}).get(str(value), value))})
            if params.get("empty_to_missing", False): values = values.mask(values.str.strip().eq(""))
            if params.get("trim", True): values = values.str.strip()
            if params.get("collapse_whitespace", False): values = values.str.replace(r"\s+", " ", regex=True)
            case = params.get("case", "preserve")
            if case == "upper": values = values.str.upper()
            elif case == "lower": values = values.str.lower()
            elif case == "title": values = values.str.title()
            elif case != "preserve": raise TransformationError("Case must be preserve, upper, lower, or title")
            return result.assign(**{column: values})

        if kind == "add_missing_indicator":
            column = require_column(params.get("column")); name = params.get("name") or f"{column}_was_missing"
            if name in result.columns: raise TransformationError(f"Indicator column already exists: {name}")
            return result.assign(**{name: (result[column].isna() | result[column].astype("string").str.strip().eq("").fillna(False)).astype("int8")})

        if kind == "clip":
            column = require_column(params.get("column")); values = pd.to_numeric(result[column], errors="coerce")
            lower, upper = params.get("lower"), params.get("upper")
            if lower is None and upper is None: raise TransformationError("At least one clipping bound is required")
            result[column] = values.clip(lower=lower, upper=upper)
            return result

        if kind == "round":
            column = require_column(params.get("column")); result[column] = pd.to_numeric(result[column], errors="raise").round(int(params.get("decimals", 0))); return result

        if kind == "scale":
            column = require_column(params.get("column")); values = pd.to_numeric(result[column], errors="coerce")
            method = params.get("method", "standard")
            if method == "standard": denom = values.std(ddof=0); result[column] = (values - values.mean()) / denom if denom else 0
            elif method == "minmax":
                span = values.max() - values.min(); result[column] = (values - values.min()) / span if span else 0
            elif method == "robust":
                spread = values.quantile(.75) - values.quantile(.25); result[column] = (values - values.median()) / spread if spread else 0
            else: raise TransformationError("Scaling method must be standard, minmax, or robust")
            return result

        if kind == "log_transform":
            column = require_column(params.get("column")); values = pd.to_numeric(result[column], errors="coerce")
            if (values.dropna() <= 0).any(): raise TransformationError("Log transform requires strictly positive values")
            result[column] = np.log(values); return result

        if kind == "flag_outliers":
            column = require_column(params.get("column")); values = pd.to_numeric(result[column], errors="coerce")
            name = params.get("name") or f"{column}_outlier"
            if name in result.columns: raise TransformationError(f"Flag column already exists: {name}")
            if params.get("method", "iqr") == "iqr":
                q1, q3 = values.quantile(.25), values.quantile(.75); spread = q3-q1
                mask = (values < q1-1.5*spread) | (values > q3+1.5*spread)
            elif params.get("method") == "iforest":
                if len(result) > 10_000: raise TransformationError("Isolation Forest is limited to 10,000 rows")
                feature_columns = params.get("features") or list(result.select_dtypes(include=["number"]).columns)
                if column not in feature_columns: feature_columns.append(column)
                if len(feature_columns) > 10: raise TransformationError("Isolation Forest is limited to 10 numeric features")
                if any(feature not in result.columns for feature in feature_columns): raise TransformationError("Isolation Forest feature selection contains an unknown column")
                try:
                    from sklearn.ensemble import IsolationForest
                except ImportError as exc: raise TransformationError("Isolation Forest requires the optional scikit-learn package") from exc
                features = result[feature_columns].apply(pd.to_numeric, errors="coerce")
                features = features.fillna(features.median()).fillna(0)
                contamination = params.get("contamination", "auto")
                if contamination != "auto" and not 0.001 <= float(contamination) <= 0.5: raise TransformationError("Isolation Forest contamination must be auto or between 0.001 and 0.5")
                estimator = IsolationForest(contamination=contamination, random_state=42, n_estimators=100, n_jobs=1)
                mask = pd.Series(estimator.fit_predict(features) == -1, index=result.index)
            else:
                deviation = values.std(ddof=0); mask = ((values-values.mean()).abs()/deviation > float(params.get("threshold", 3))) if deviation else pd.Series(False,index=values.index)
            return result.assign(**{name: mask.fillna(False).astype("int8")})

        if kind == "filter":
            column = require_column(params.get("column")); operator=params.get("operator"); value=params.get("value")
            comparisons={"eq":lambda s:s==value,"ne":lambda s:s!=value,"gt":lambda s:s>value,"lt":lambda s:s<value,"contains":lambda s:s.astype("string").str.contains(str(value),case=False,na=False,regex=False)}
            if operator not in comparisons: raise TransformationError("Unsupported filter operator")
            return result.loc[comparisons[operator](result[column])]

        if kind == "sort":
            column=require_column(params.get("column")); return result.sort_values(column,ascending=bool(params.get("ascending",True)),kind="stable")

        if kind == "derived_column":
            name=params.get("name"); formula=params.get("formula","")
            if not name or name in result.columns or not re.fullmatch(r"[\w .`()+*/%\-]+",formula): raise TransformationError("Derived columns require a new name and arithmetic-only expression")
            aliases = {}
            def alias_for(column):
                if column not in result.columns: raise TransformationError(f"Unknown column in expression: {column}")
                alias = f"column_{len(aliases)}"; aliases[alias] = column; return alias
            def replace_backtick(match): return alias_for(match.group(1))
            formula = re.sub(r"`([^`]+)`", replace_backtick, formula)
            for existing in sorted(result.columns, key=len, reverse=True):
                if not str(existing).isidentifier() and str(existing) in formula:
                    alias = alias_for(existing)
                    formula = re.sub(rf"(?<![\w]){re.escape(str(existing))}(?![\w])", alias, formula)
            try:
                tree = ast.parse(formula, mode="eval")
                def evaluate(node):
                    if isinstance(node, ast.Expression): return evaluate(node.body)
                    if isinstance(node, ast.Name) and node.id in aliases: return result[aliases[node.id]]
                    if isinstance(node, ast.Name) and node.id in result.columns: return result[node.id]
                    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)): return node.value
                    if isinstance(node, ast.BinOp) and type(node.op) in {ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod, ast.Pow}:
                        left, right = evaluate(node.left), evaluate(node.right)
                        operation = {ast.Add: lambda a,b:a+b, ast.Sub:lambda a,b:a-b, ast.Mult:lambda a,b:a*b, ast.Div:lambda a,b:a/b, ast.FloorDiv:lambda a,b:a//b, ast.Mod:lambda a,b:a%b, ast.Pow:lambda a,b:a**b}[type(node.op)]
                        return operation(left, right)
                    if isinstance(node, ast.UnaryOp) and type(node.op) in {ast.UAdd, ast.USub}:
                        value = evaluate(node.operand); return value if isinstance(node.op, ast.UAdd) else -value
                    raise TransformationError("Derived formulas allow only numeric columns, constants, and arithmetic operators")
                result[name] = evaluate(tree)
            except (SyntaxError, TypeError, ZeroDivisionError, OverflowError) as exc:
                raise TransformationError(f"Invalid arithmetic expression: {exc}") from exc
            return result

        raise TransformationError(f"Unsupported transformation type: {kind}")

    @staticmethod
    def _knn_impute(frame: pd.DataFrame, column: str, missing: pd.Series) -> pd.Series:
        if len(frame) > 20_000: raise TransformationError("KNN imputation is limited to 20,000 rows")
        numeric = frame.select_dtypes(include=["number"]).copy()
        if column not in numeric or numeric.shape[1] < 2: raise TransformationError("KNN requires a numeric target and at least one numeric feature")
        if numeric.shape[1] > 20: raise TransformationError("KNN is limited to 20 numerical features")
        try:
            from sklearn.impute import KNNImputer
        except ImportError as exc: raise TransformationError("KNN requires the optional scikit-learn package") from exc
        imputer = KNNImputer(n_neighbors=min(5, max(1, int((~missing).sum()))))
        transformed = imputer.fit_transform(numeric)
        position = list(numeric.columns).index(column)
        output = frame[column].copy()
        output.loc[missing] = transformed[missing.to_numpy(), position]
        return output
