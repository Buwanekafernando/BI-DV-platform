import test from "node:test";
import assert from "node:assert/strict";
import { createChartTitle, isLegacyGeneratedChartTitle } from "../src/utils/chartTitle.js";
import { getDashboardExportScale, synchronizePresentationMode, waitForDashboardCharts } from "../src/utils/dashboardExport.js";

test("generated titles describe aggregation and chart type", () => {
  assert.equal(createChartTitle({ chart_type: "bar", x_axis: "Segment", y_axis: "Account_Balance", aggregation: "avg" }), "Average Account Balance by Segment");
  assert.equal(createChartTitle({ chart_type: "bar", x_axis: "Month", y_axis: "Revenue", aggregation: "sum" }), "Total Revenue by Month");
  assert.equal(createChartTitle({ chart_type: "table", aggregation: "count" }), "Dataset Summary");
  assert.equal(createChartTitle({ chart_type: "kpi", aggregation: "count" }), "Record Count");
  assert.equal(createChartTitle({ chart_type: "histogram", y_axis: "Account_Balance" }), "Account Balance Distribution");
  assert.equal(createChartTitle({ chart_type: "scatter", x_axis: "Units", y_axis: "Revenue", aggregation: "none" }), "Revenue vs Units");
  assert.equal(createChartTitle({ chart_type: "donut", x_axis: "Segment", aggregation: "count" }), "Donut Composition of Segment");
  assert.equal(isLegacyGeneratedChartTitle({ objective: "monitor_kpis", chart_type: "kpi", aggregation: "avg", y_axis: "Account_Balance", title: "Distribution of Account_Balance" }), true);
  assert.equal(isLegacyGeneratedChartTitle({ objective: "monitor_kpis", chart_type: "kpi", aggregation: "avg", y_axis: "Account_Balance", title: "Executive Balance Snapshot" }), false);
});

test("export scale stays within configured pixel and dimension limits", () => {
  const scale = getDashboardExportScale(6000, 10000);
  assert.ok(scale <= 2);
  assert.ok(6000 * 10000 * scale * scale <= 32000000 + 1);
  assert.throws(() => getDashboardExportScale(0, 100), /dimensions/);
});

test("fullscreen transitions synchronize repeated enter, escape, and exit-button cycles", () => {
  const dashboard = {};
  let state = false;
  for (let cycle = 0; cycle < 3; cycle += 1) {
    state = synchronizePresentationMode(state, dashboard, dashboard);
    assert.equal(state, true);
    state = synchronizePresentationMode(state, null, dashboard);
    assert.equal(state, false);
  }
  state = synchronizePresentationMode(true, {}, dashboard);
  assert.equal(state, true);
  state = synchronizePresentationMode(state, null, dashboard);
  assert.equal(state, false);
});

test("dashboard export readiness rejects incomplete chart results", async () => {
  const makeChart = state => {
    const component = { dataset: { componentTitle: "Average balance" }, getBoundingClientRect: () => ({ width: 640, height: 300 }) };
    const svg = { getBoundingClientRect: () => ({ width: 640, height: 280 }) };
    const renderer = { querySelector: () => svg };
    const chart = {
      dataset: { exportState: state, exportError: "The data request failed." },
      querySelector: selector => selector === ".viz-renderer" && state === "ready" ? renderer : null,
      closest: () => component,
    };
    component.querySelector = selector => selector === "[data-export-state]" ? chart : null;
    return component;
  };
  const containerFor = state => ({ querySelectorAll: selector => selector === '[data-component-kind="chart"]' ? [makeChart(state)] : [] });
  assert.equal(await waitForDashboardCharts(containerFor("ready")), 1);
  await assert.rejects(waitForDashboardCharts(containerFor("error")), /Average balance: The data request failed/);
});
