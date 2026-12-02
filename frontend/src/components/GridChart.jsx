import { lazy, Suspense } from "react";
import "../styles/grid.css";

const ChartBuilder = lazy(() => import("./ChartBuilder"));

function GridChart({ datasetId }) {
  return (
    <div style={{ border: "1px solid #ccc", height: "100%" }}>
      <div className="chart-header" style={{ cursor: "move", padding: "8px" }}>
        Chart
      </div>
      <Suspense fallback={<div style={{ padding: 16 }}>Loading chart…</div>}>
        <ChartBuilder datasetId={datasetId} />
      </Suspense>
    </div>
  );
}

export default GridChart;
