const aggregationNames = {
  sum: "Total",
  avg: "Average",
  mean: "Average",
  median: "Median",
  min: "Minimum",
  max: "Maximum",
  count: "Count of",
  distinct_count: "Distinct count of",
  std: "Standard deviation of",
  percent_of_total: "Share of",
  none: "",
};

export function displayFieldName(name) {
  return String(name || "").replaceAll("_", " ").replace(/([a-z0-9])([A-Z])/g, "$1 $2").trim();
}

export function isLegacyGeneratedChartTitle(config = {}) {
  if (!config.objective || !config.title) return false;
  const aggregation = String(config.aggregation || "sum");
  const oldAggregationNames = { avg: "Avg", mean: "Mean", sum: "Sum", median: "Median", min: "Min", max: "Max", count: "Count", distinct_count: "Distinct_Count", std: "Std", percent_of_total: "Percent_Of_Total", none: "None" };
  const aggregationLabel = oldAggregationNames[aggregation] || aggregation;
  const measure = config.y_axis || "";
  const dimension = config.x_axis || "";
  const expected = measure && dimension
    ? `${aggregationLabel} ${measure} by ${dimension}`
    : measure ? `Distribution of ${measure}` : `Explore ${dimension || "dataset"}`;
  return config.title === expected;
}

export function createChartTitle(config = {}, fields = []) {
  const type = config.chart_type;
  const dimension = displayFieldName(config.x_axis);
  const measure = displayFieldName(config.y_axis);
  const field = fields.find(item => item.name === config.x_axis);
  const aggregation = config.aggregation || "sum";
  const aggregateLabel = aggregationNames[aggregation] ?? displayFieldName(aggregation);

  if (type === "heatmap") return "Correlation Heatmap";
  if (type === "histogram") return `${measure || "Measure"} Distribution`;
  if (type === "box_plot") return `${measure || "Measure"} Distribution${dimension ? ` by ${dimension}` : ""}`;
  if (type === "scatter") return dimension && measure ? `${measure} vs ${dimension}` : "Scatter Plot";
  if (type === "bubble") return dimension && measure ? `Bubble Plot of ${measure} by ${dimension}` : "Bubble Plot";
  if (["pie", "donut"].includes(type) && dimension && !measure) return `${type === "pie" ? "Pie" : "Donut"} Composition of ${dimension}`;
  if (type === "treemap" && dimension && !measure) return `Treemap Composition of ${dimension}`;
  if (type === "waterfall" && dimension && measure) return `Waterfall: ${aggregationNames[aggregation] || "Total"} ${measure} by ${dimension}`;
  if (type === "funnel" && dimension && measure) return `Funnel: ${aggregationNames[aggregation] || "Total"} ${measure} by ${dimension}`;
  if (["kpi", "gauge"].includes(type)) {
    if (!measure && aggregation === "count") return "Record Count";
    return [aggregateLabel, measure].filter(Boolean).join(" ") || "Key Metric";
  }
  if (["table", "summary_table", "pivot_table"].includes(type)) return dimension ? `${dimension} Summary` : "Dataset Summary";
  if (!measure && aggregation === "count") return dimension ? `Record Count by ${dimension}` : "Record Count";
  if (!measure) return dimension ? `Explore ${dimension}` : "Dataset Overview";
  const value = [aggregateLabel, measure].filter(Boolean).join(" ");
  if (!dimension) return value;
  if (["line", "area", "stacked_area", "combo", "dual_axis"].includes(type) && field?.semantic_type === "datetime") return `${value} over ${dimension}`;
  if (aggregation === "percent_of_total" || type === "stacked_bar_100") return `${value} by ${dimension}`;
  return `${value} by ${dimension}`;
}
