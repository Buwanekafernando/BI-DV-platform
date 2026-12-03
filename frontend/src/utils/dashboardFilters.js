/** Return only dashboard filters that apply to this chart and combine with its own conditions. */
export function buildChartFilters(chartFilters = [], dashboardFilters = {}, chartId) {
  const result = [...chartFilters];
  Object.entries(dashboardFilters || {}).forEach(([key, selection]) => {
    if (selection?.apply_scope === "selected" && !selection.apply_to?.includes(chartId)) return;
    const column = selection?.column || key;
    if (key.startsWith("slicer:") && !selection?.column) return;
    result.push(selection && typeof selection === "object" && "operator" in selection
      ? { column, ...selection }
      : { column, operator: "eq", value: selection });
  });
  return result;
}
