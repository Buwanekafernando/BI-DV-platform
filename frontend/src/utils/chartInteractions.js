export function resolveChartClick(mode, { column, value, dashboardMode = false } = {}) {
  if (mode === "highlight") return { type: "highlight", value: String(value) };
  if (mode === "cross_filter_dashboard" && dashboardMode && column) return { type: "dashboard_filter", column, value };
  return { type: "none" };
}
