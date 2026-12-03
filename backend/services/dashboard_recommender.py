"""Deterministic dashboard blueprints assembled from existing profile and chart services."""

from __future__ import annotations

from typing import Any

import pandas as pd
from hashlib import sha256

from services.chart_recommender import ChartRecommender
from services.data_profiler import DataProfiler


class DashboardRecommender:
    VERSION = 1
    INDUSTRIES = {
        "general_business", "banking_finance", "retail_ecommerce", "manufacturing",
        "healthcare", "education", "technology", "logistics_supply_chain", "other",
    }
    PURPOSES = {
        "executive_management", "financial_performance", "sales_marketing", "operational_performance",
        "customer_analytics", "human_resources", "data_quality", "inventory_supply_chain",
        "project_performance", "custom_analytical",
    }
    OBJECTIVES = {
        "performance_monitoring": "monitor_kpis", "trend_analysis": "analyze_trends",
        "category_comparison": "compare_categories", "financial_analysis": "financial_contributions",
        "distribution_analysis": "analyze_distributions", "relationship_analysis": "identify_relationships",
        "operational_monitoring": "compare_categories", "data_exploration": "explore_data",
        "category_ranking": "rank_categories", "hierarchical_analysis": "analyze_hierarchy",
        "target_vs_actual": "analyze_target_vs_actual",
    }
    AUDIENCES = {"senior_management", "department_managers", "business_analysts", "operational_employees", "custom"}
    DETAILS = {"executive_summary", "balanced", "detailed"}
    LAYOUTS = {"recommended", "kpi_first", "executive_overview", "analytical_grid", "detailed_reporting", "blank"}
    THEMES = {"Corporate Light", "Executive Dark", "BOC Banking", "Modern Analytics", "Minimal Professional", "High Contrast", "Custom Company Theme"}

    @classmethod
    def recommend(cls, frame: pd.DataFrame, *, dataset_id: str, dataset_view: str = "transformed",
                  industry: str = "general_business", purpose: str = "executive_management",
                  industry_label: str | None = None, objectives: list[str] | None = None,
                  audience: str = "senior_management", audience_label: str | None = None,
                  detail: str = "balanced", layout: str = "recommended", theme: str = "Corporate Light",
                  measures: list[dict] | None = None) -> dict[str, Any]:
        cls._validate(industry, purpose, objectives or [], audience, detail, layout, theme, dataset_view)
        profile = DataProfiler.profile_dataframe(frame, category_limit=10, column_limit=None)
        columns = {item["name"]: item for item in profile["columns"]}
        high_uniqueness = {
            name for name, item in columns.items()
            if item.get("is_potential_identifier") or (
                len(frame) >= 3 and item.get("unique_count", 0) >= 3
                and item.get("unique_count", 0) / max(1, len(frame)) >= 0.98
                and item.get("semantic_type") == "numeric_string"
            )
        }
        normalized_objectives = cls._normalize_objectives(objectives or ["performance_monitoring", "category_comparison", "trend_analysis"])
        chart_objectives = list(dict.fromkeys(normalized_objectives))
        chart_candidates = ChartRecommender.recommend(frame, objectives=chart_objectives, measures=measures,
                                                        profile=profile, dataset_view=dataset_view)["recommendations"]
        chart_candidates = [item for item in chart_candidates if item.get("measure") not in high_uniqueness]
        chart_candidates = cls._deduplicate_charts(chart_candidates)

        kpis = cls._kpis(frame, profile, measures or [], high_uniqueness)
        for item in kpis:
            item["configuration"]["dataset_view"] = dataset_view
        # An industry or purpose preference changes ranking deterministically without assuming any field semantics.
        for item in chart_candidates:
            item["suitability_score"] = max(0, min(100, item["suitability_score"] + cls._context_adjustment(item, industry, purpose)))
            item["dashboard_component_type"] = "chart"
            item["component_id"] = f"chart-{sha256(item['id'].encode('utf-8')).hexdigest()[:10]}"
            item["required_fields"] = [name for name in (item.get("dimension"), item.get("measure"), item.get("series")) if name]
            item["requires_user_confirmation"] = True
            item["analytical_purpose"] = item.get("objective")
            item["configuration"]["dataset_view"] = dataset_view
            item["configuration"]["title"] = item.get("suggested_title")
        chart_candidates.sort(key=lambda candidate: (-candidate["suitability_score"], candidate["chart_type"], candidate["id"]))

        count_limit = {"executive_summary": 4, "balanced": 6, "detailed": 9}[detail]
        chart_limit = max(1, count_limit - min(len(kpis), 3))
        selected_charts = cls._interleave_chart_objectives(chart_candidates, chart_limit)
        components = []
        for index, kpi in enumerate(kpis[:3]):
            components.append({
                "component_id": f"kpi-{index + 1}", "component_type": "kpi", "title": kpi["title"],
                "configuration": kpi["configuration"], "analytical_purpose": "performance_monitoring",
                "explanation": kpi["explanation"], "supporting_evidence": kpi["evidence"],
                "required_fields": kpi["required_fields"], "requires_user_confirmation": kpi["requires_user_confirmation"],
                "limitations": kpi["limitations"], "accepted": True,
            })
        for candidate in selected_charts:
            components.append({
                "component_id": candidate["component_id"], "component_type": "chart", "title": candidate["suggested_title"],
                "configuration": candidate["configuration"], "analytical_purpose": candidate["analytical_purpose"],
                "explanation": candidate["explanation"], "supporting_evidence": candidate["supporting_evidence"],
                "required_fields": candidate["required_fields"], "requires_user_confirmation": True,
                "limitations": candidate.get("warnings", []), "suitability_score": candidate["suitability_score"], "accepted": True,
            })
        if layout == "blank": components = []
        if layout == "kpi_first" or purpose == "executive_management":
            components.sort(key=lambda component: 0 if component["component_type"] == "kpi" else 1)
        placements = cls._placements(components, layout)
        warnings = []
        if not frame.shape[0]: warnings.append("The selected dataset view has no rows; chart previews will be empty.")
        if "target_vs_actual" in (objectives or []):
            warnings.append("Target-versus-actual charts require user-confirmed actual and target fields. Dashboard-wide recommendations will not infer target semantics.")
        if not kpis: warnings.append("No non-constant numeric fields are available for a metric KPI. Add a KPI after confirming the metric meaning.")
        if any(field["is_potential_identifier"] for field in profile["columns"]):
            warnings.append("Potential identifiers were excluded from additive KPI recommendations.")
        if any(name not in profile["potential_identifier_columns"] for name in high_uniqueness):
            warnings.append("Numeric-string fields with at least 3 values and at least 98% uniqueness are excluded from additive KPI candidates as a small-sample identifier safeguard; review their meaning manually.")
        summary = {
            "row_count": int(len(frame)), "column_count": int(len(frame.columns)),
            "numerical_measures": profile["numeric_columns"], "categorical_dimensions": profile["categorical_columns"],
            "date_fields": profile["date_columns"], "calculated_measures": [item.get("name") for item in measures or [] if item.get("name")], "quality_score": profile["data_quality"]["score"],
            "quality_grade": profile["data_quality"]["grade"], "issue_count": len(profile["potential_issues"]),
            "issue_types": sorted({issue["issue_type"] for issue in profile["potential_issues"]}), "view": dataset_view,
        }
        return {
            "version": cls.VERSION, "dataset_id": dataset_id, "dataset_view": dataset_view,
            "preferences": {"industry": industry, "industry_label": industry_label, "purpose": purpose, "objectives": objectives or [], "audience": audience, "audience_label": audience_label, "detail": detail, "layout": layout, "theme": theme},
            "dataset_summary": summary,
            "title": cls._title(purpose, industry, industry_label), "description": cls._description(purpose, industry, industry_label, audience),
            "sections": cls._sections(purpose), "components": components, "layout": placements,
            "global_filters": cls._global_filters(profile), "warnings": warnings,
            "candidate_count": len(chart_candidates), "score_note": "Base suitability is Phase 3's weighted mean (type 30%, objective 25%, readability/cardinality 20%, missing impact 10%, observations 10%, backend support 5%). Dashboard ranking then adds 3 points for KPI charts for executive/financial purposes, 2 for line trend charts, and 1 for bar/line/table charts for a non-general industry; final scores are clamped to 0–100. These are heuristic rankings, not probabilities. Industry changes priority only and never supplies missing business semantics.",
        }

    @classmethod
    def report_recommendations(cls, dashboard: dict[str, Any], *, industry: str = "general_business", audience: str = "senior_management") -> dict[str, Any]:
        charts = dashboard.get("charts") or []
        layout = dashboard.get("layout") or {}
        metadata = layout.get("dashboard_config", {}) if isinstance(layout, dict) else {}
        industry = metadata.get("industry", industry)
        audience = metadata.get("audience", audience)
        purpose = metadata.get("purpose", "custom_analytical")
        components = charts
        has_kpi = any(item.get("chart_type") == "kpi" or item.get("component_type") == "kpi" for item in components)
        has_time = any(item.get("date_granularity") or item.get("objective") == "analyze_trends" for item in components)
        has_table = any(item.get("component_type") != "text" and item.get("chart_type") in {"table", "summary_table", "pivot_table"} for item in components)
        has_financial = any(chart.get("objective") == "financial_contributions" for chart in charts)
        candidates = [{"type": "executive_summary", "title": "Executive Summary Report", "when": True, "sections": ["Executive overview", "Selected KPI summary", "Key dashboard visualizations"]}]
        candidates.append({"type": "business_performance", "title": "Business Performance Report", "when": bool(charts), "sections": ["Performance indicators", "Category comparisons", "Supporting data tables"]})
        if has_financial and purpose == "financial_performance":
            candidates.append({"type": "financial_performance", "title": "Financial Performance Report", "when": True, "sections": ["Confirmed financial measures", "Period comparisons where configured", "Supporting visualizations"]})
        if has_time:
            candidates.append({"type": "operational_efficiency", "title": "Trend and Operations Report", "when": True, "sections": ["Time-series analysis", "Operational comparisons", "Data coverage notes"]})
        purpose_reports = {
            "sales_marketing": ("sales_performance", "Sales Performance Report", ["Sales measures available in the dashboard", "Category comparisons", "Configured time trends"]),
            "customer_analytics": ("customer_analytics", "Customer Analytics Report", ["Selected customer analytics", "Available segment comparisons", "Dashboard tables"]),
            "human_resources": ("workforce_analytics", "Workforce Analytics Report", ["Selected workforce measures", "Available category comparisons", "Data coverage notes"]),
            "data_quality": ("data_quality_assessment", "Data Quality Assessment Report", ["Dataset quality overview", "Configured quality indicators", "Data limitations"]),
        }
        if purpose in purpose_reports:
            report_type, title, sections = purpose_reports[purpose]
            candidates.append({"type": report_type, "title": title, "when": True, "sections": sections})
        if has_financial:
            candidates.append({"type": "revenue_expense_analysis", "title": "Revenue and Expense Analysis", "when": True, "sections": ["User-confirmed financial contributions", "Category contribution analysis", "Configured financial visualizations"]})
        candidates.append({"type": "custom_analytical", "title": "Custom Analytical Report", "when": True, "sections": ["User-selected narrative", "Selected dashboard components", "Methodology and limitations"]})
        report_types = [item for item in candidates if item.pop("when")]
        for item in report_types:
            item.update({
                "explanation": "Suggested from the saved dashboard purpose, fields, and component types; it does not infer business conclusions.",
                "kpi_references": [chart.get("title") or chart.get("y_axis") for chart in charts if chart.get("chart_type") == "kpi"] if has_kpi else [],
                "chart_references": [chart.get("title") or chart.get("chart_type") for chart in charts if chart.get("chart_type") not in {"table", "summary_table", "pivot_table"}],
                "table_references": [chart.get("title") or chart.get("chart_type") for chart in charts if chart.get("chart_type") in {"table", "summary_table", "pivot_table"}] if has_table else [],
                "comparison_periods": "Use configured dashboard time filters only; no period comparison is inferred.",
                "orientation": "landscape" if len(charts) > 3 or has_table else "portrait",
                "layout": "executive_summary" if audience == "senior_management" else "analytical_detail",
                "branding": metadata.get("branding", {}), "limitations": ["Report generation and export are a Phase 5 capability."],
            })
        return {"version": 1, "dashboard_id": dashboard.get("id"), "recommendations": report_types, "generation_available": False}

    @staticmethod
    def _validate(industry, purpose, objectives, audience, detail, layout, theme, view):
        checks = ((industry, DashboardRecommender.INDUSTRIES, "industry"), (purpose, DashboardRecommender.PURPOSES, "purpose"), (audience, DashboardRecommender.AUDIENCES, "audience"), (detail, DashboardRecommender.DETAILS, "detail"), (layout, DashboardRecommender.LAYOUTS, "layout"), (theme, DashboardRecommender.THEMES, "theme"))
        for value, choices, label in checks:
            if value not in choices: raise ValueError(f"Unsupported {label}: {value}")
        if view not in {"original", "transformed"}: raise ValueError("Dataset view must be original or transformed")
        DashboardRecommender._normalize_objectives(objectives)

    @staticmethod
    def _normalize_objectives(objectives):
        """Accept the wizard's public preference keys and chart-engine objective keys."""
        reverse = {value: value for value in DashboardRecommender.OBJECTIVES.values()}
        reverse.update(DashboardRecommender.OBJECTIVES)
        unknown = set(objectives) - set(reverse)
        if unknown:
            raise ValueError(f"Unsupported analytical objectives: {', '.join(sorted(unknown))}")
        return [reverse[item] for item in objectives]

    @staticmethod
    def _kpis(frame, profile, measures, excluded_identifiers):
        result = [{"title": "Record count", "configuration": {"version": 1, "chart_type": "kpi", "dataset_view": "transformed", "aggregation": "count", "title": "Record count", "kpi_metric": "row_count"}, "explanation": "Counts all records in the selected dataset view; this is a dataset measure, not a business performance metric.", "evidence": {"rows": int(len(frame))}, "required_fields": [], "requires_user_confirmation": False, "limitations": []}]
        columns = {item["name"]: item for item in profile["columns"]}
        candidates = [name for name in profile["numeric_columns"] if name in columns and not columns[name]["is_constant"] and name not in excluded_identifiers]
        if candidates:
            field = candidates[0]
            result.append({"title": f"Average {field}", "configuration": {"version": 1, "chart_type": "kpi", "dataset_view": "transformed", "y_axis": field, "aggregation": "avg", "title": f"Average {field}"}, "explanation": "Average is offered as a descriptive statistic; confirm whether the field has a meaningful business interpretation.", "evidence": {"unique_values": columns[field]["unique_count"], "missing_percentage": columns[field]["missing_percentage"]}, "required_fields": [field], "requires_user_confirmation": True, "limitations": ["No business meaning or currency is inferred."]})
            result.append({"title": f"Median {field}", "configuration": {"version": 1, "chart_type": "kpi", "dataset_view": "transformed", "y_axis": field, "aggregation": "median", "title": f"Median {field}"}, "explanation": "Median is a robust descriptive summary; confirm the field's business meaning before using it as a performance KPI.", "evidence": {"unique_values": columns[field]["unique_count"], "missing_percentage": columns[field]["missing_percentage"]}, "required_fields": [field], "requires_user_confirmation": True, "limitations": ["No business meaning or currency is inferred."]})
        for measure in (measures or [])[:2]:
            name, formula = measure.get("name"), str(measure.get("formula", ""))
            if name and any(token in formula.upper() for token in ("SUM(", "AVG(", "MEAN(", "COUNT(", "MIN(", "MAX(", "MEDIAN(", "STD(", "DISTINCT_COUNT(")):
                result.append({"title": name, "configuration": {"version": 1, "chart_type": "kpi", "dataset_view": "transformed", "y_axis": name, "aggregation": "avg", "title": name}, "explanation": f"Uses the user's saved calculated measure formula: {formula}. Confirm its interpretation before using it as a KPI.", "evidence": {"formula": formula}, "required_fields": [name], "requires_user_confirmation": True, "limitations": ["Formula evaluation follows the existing restricted calculated-measure engine."]})
        return result

    @staticmethod
    def _deduplicate_charts(items):
        seen, result = set(), []
        for item in items:
            key = (item["chart_type"], item.get("dimension"), item.get("measure"), item.get("series"))
            if key not in seen:
                seen.add(key); result.append(item)
        return result

    @staticmethod
    def _interleave_chart_objectives(items, limit):
        """Select high-ranked charts across objectives before repeating one."""
        grouped = {}
        for item in items:
            grouped.setdefault(item.get("objective", "explore_data"), []).append(item)
        objective_order = sorted(grouped, key=lambda key: (-grouped[key][0]["suitability_score"], key))
        result = []
        while len(result) < limit and any(grouped.values()):
            for objective in objective_order:
                if grouped[objective] and len(result) < limit:
                    result.append(grouped[objective].pop(0))
        return result

    @staticmethod
    def _context_adjustment(item, industry, purpose):
        score = 0
        if item.get("chart_type") == "kpi" and purpose in {"executive_management", "financial_performance"}: score += 3
        if item.get("chart_type") == "line" and item.get("objective") == "analyze_trends": score += 2
        if industry != "general_business" and item.get("chart_type") in {"bar", "line", "table"}: score += 1
        return score

    @staticmethod
    def _placements(components, layout):
        result = []
        for index, component in enumerate(components):
            is_kpi = component["component_type"] == "kpi"
            width = 3 if is_kpi else (12 if layout == "detailed_reporting" and component.get("configuration", {}).get("chart_type") == "table" else 6)
            result.append({"i": component["component_id"], "x": (index * width) % 12, "y": (index // max(1, 12 // width)) * (2 if is_kpi else 4), "w": min(width, 12), "h": 2 if is_kpi else 4})
        return result

    @staticmethod
    def _global_filters(profile):
        columns = {item["name"]: item for item in profile["columns"]}
        return [{"column": name, "type": columns[name]["semantic_type"], "scope": "all_compatible", "enabled": False} for name in profile["categorical_columns"][:8] + profile["date_columns"][:3] + profile["numeric_columns"][:3]]

    @staticmethod
    def _title(purpose, industry, industry_label=None):
        titles = {"executive_management": "Executive Overview", "financial_performance": "Financial Performance", "sales_marketing": "Sales and Marketing Overview", "operational_performance": "Operational Performance", "customer_analytics": "Customer Analytics", "human_resources": "Workforce Analytics", "data_quality": "Data Quality Overview", "inventory_supply_chain": "Supply Chain Overview", "project_performance": "Project Performance", "custom_analytical": "Analytical Dashboard"}
        industry_names = {"general_business": "", "banking_finance": "Banking and Finance", "retail_ecommerce": "Retail and E-commerce", "manufacturing": "Manufacturing", "healthcare": "Healthcare", "education": "Education", "technology": "Technology", "logistics_supply_chain": "Logistics and Supply Chain", "other": industry_label or "Custom Industry"}
        prefix = industry_label or industry_names[industry]
        return f"{prefix} · {titles[purpose]}" if prefix else titles[purpose]

    @staticmethod
    def _description(purpose, industry, industry_label, audience):
        domain = industry_label or industry.replace("_", " ")
        return f"Dataset-driven {purpose.replace('_', ' ')} workspace for {audience.replace('_', ' ')} in {domain}. Recommended measures require review where business meaning is uncertain."

    @staticmethod
    def _sections(purpose):
        return [{"id": "overview", "title": "Overview", "purpose": purpose}, {"id": "analysis", "title": "Analysis", "purpose": "Explore supporting patterns and comparisons"}]
