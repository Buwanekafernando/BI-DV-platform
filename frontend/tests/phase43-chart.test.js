import test from "node:test";
import assert from "node:assert/strict";
import { resolveChartClick } from "../src/utils/chartInteractions.js";
import { buildChartFilters } from "../src/utils/dashboardFilters.js";
import { waitForDashboardCharts } from "../src/utils/dashboardExport.js";

test("chart clicks are display-only unless an explicit supported mode is selected", () => {
  assert.deepEqual(resolveChartClick(undefined, { column: "Segment", value: "Retail", dashboardMode: true }), { type: "none" });
  assert.deepEqual(resolveChartClick("none", { column: "Segment", value: "Retail", dashboardMode: true }), { type: "none" });
  assert.deepEqual(resolveChartClick("cross_filter_dashboard", { column: "Segment", value: "Retail", dashboardMode: false }), { type: "none" });
  assert.deepEqual(resolveChartClick("cross_filter_dashboard", { column: "Segment", value: "Retail", dashboardMode: true }), { type: "dashboard_filter", column: "Segment", value: "Retail" });
  assert.deepEqual(resolveChartClick("highlight", { column: "Segment", value: "Retail", dashboardMode: true }), { type: "highlight", value: "Retail" });
});

test("dashboard and chart filters combine while selected-component slicers stay scoped", () => {
  const filters = buildChartFilters(
    [{ column: "Amount", operator: "gt", value: 10 }],
    {
      Segment: { operator: "eq", value: "Retail" },
      "slicer:one": { column: "Region", operator: "in", value: ["East", "West"], apply_scope: "selected", apply_to: ["chart-1"] },
      "slicer:two": { column: "Date", operator: "between", value: ["2025-01-01", "2025-02-01"], apply_scope: "selected", apply_to: [] },
    },
    "chart-1",
  );
  assert.deepEqual(filters, [
    { column: "Amount", operator: "gt", value: 10 },
    { column: "Segment", operator: "eq", value: "Retail" },
    { column: "Region", operator: "in", value: ["East", "West"], apply_scope: "selected", apply_to: ["chart-1"] },
  ]);
});

test("dashboard export accepts explicit empty results and validates current component identities", async () => {
  const state = { dataset: { exportState: "empty-data", exportError: "" }, querySelector: selector => selector === ".viz-state" ? { textContent: "No observations match the current filters." } : null };
  const component = { dataset: { componentTitle: "Filtered chart", componentId: "chart-1" }, getBoundingClientRect: () => ({ width: 640, height: 300 }), querySelector: selector => selector === "[data-export-state]" ? state : null };
  state.closest = () => component;
  const container = { querySelectorAll: selector => selector === '[data-component-kind="chart"]' || selector === "[data-component-id]" ? [component] : [] };
  assert.equal(await waitForDashboardCharts(container, { expectedComponentIds: ["chart-1"] }), 1);
  await assert.rejects(waitForDashboardCharts({ querySelectorAll: selector => selector === '[data-component-kind="chart"]' ? [component] : [] }, { expectedComponentIds: ["missing-chart"], timeoutMs: 5, pollMs: 1 }), /Dashboard component missing-chart is missing/);
});
