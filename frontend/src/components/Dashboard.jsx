import { lazy, Suspense, useCallback, useState } from "react";
import api from "../services/api";
import FilterPanel from "./FilterPanel";

const ChartBuilder = lazy(() => import("./ChartBuilder"));

function Dashboard({ datasetId, initialData }) {
    const [charts, setCharts] = useState(() => (initialData?.charts || []).map((chart, index) => ({
        ...chart,
        id: chart.id ?? `restored-${index}`,
    })));
    const [filters, setFilters] = useState(() => initialData?.filters || {});
    const dashboardName = initialData?.name || "Sales Overview";
    const [dashboardId, setDashboardId] = useState(() => initialData?.id || null);

    const addChart = () => {
        setCharts([...charts, {
            id: crypto.randomUUID(),
            chart_type: "bar",
            x_axis: "",
            y_axis: "",
            aggregation: "sum",
            title: ""
        }]);
    };

    const updateChart = useCallback((config, id) => {
        setCharts(prev => prev.map(chart => chart.id === id ? { ...chart, ...config } : chart));
    }, []);

    const handleChartInteract = (column, value) => {
        // Cross-filtering / Drill-down logic
        // Update dashboard-wide filters when a chart point is clicked
        setFilters(prev => ({
            ...prev,
            [column]: value
        }));
    };

    const clearFilters = () => setFilters({});

    const downloadAsPNG = async () => {
        const canvas = document.getElementById("dashboard-canvas");
        if (!canvas) return;

        try {
            const { default: html2canvas } = await import("html2canvas");
            const image = await html2canvas(canvas, {
                useCORS: true,
                backgroundColor: "#ffffff",
                scale: 2 // Higher quality
            });
            const link = document.createElement("a");
            link.href = image.toDataURL("image/png");
            link.download = `${dashboardName || "dashboard"}.png`;
            link.click();
        } catch (e) {
            console.error("Failed to export PNG", e);
            alert("Failed to export PNG image");
        }
    };

    const saveDashboard = async () => {
        const payload = {
            name: dashboardName,
            dataset_id: datasetId,
            filters: filters,
            charts: charts.map(c => {
                const savedConfig = { ...c };
                delete savedConfig.id;
                return savedConfig;
            }),
            layout: { columns: 2 }
        };

        try {
            if (dashboardId) {
                await api.put(`/dashboards/${dashboardId}/`, payload);
                alert("Dashboard updated successfully! Preparing download...");
            } else {
                const res = await api.post("/dashboards/", payload);
                setDashboardId(res.data.dashboard_id);
                alert("Dashboard saved successfully! Preparing download...");
            }
            // Automatically trigger download after save
            setTimeout(downloadAsPNG, 500);
        } catch (e) {
            console.error("Failed to save dashboard", e);
            alert("Failed to save dashboard: " + (e.response?.data?.detail || "Unknown error"));
        }
    };


    return (
        <div className="dashboard-container">
            <div className="dashboard-toolbar" style={{
                display: "flex",
                justifyContent: "space-between",
                alignItems: "center",
                padding: "20px",
                background: "var(--color-background-surface)",
                borderRadius: "var(--radius-md)",
                marginBottom: "20px",
                flexWrap: "wrap",
                gap: "10px"
            }}>
                <FilterPanel filters={filters} setFilters={setFilters} />
                <div style={{ display: 'flex', gap: '10px' }}>
                    {Object.keys(filters).length > 0 && (
                        <button onClick={clearFilters} className="btn btn-outline" style={{ color: 'var(--color-error)' }}>🧹 Clear Filters</button>
                    )}
                    <button onClick={addChart} className="btn btn-primary">➕ Add Chart</button>
                    <button onClick={downloadAsPNG} className="btn btn-primary">🖼️ Download PNG</button>
                    <button onClick={saveDashboard} className="btn btn-success">💾 Save Dashboard</button>
                </div>
            </div>

            <div id="dashboard-canvas"
                className="dashboard-canvas"
                style={{
                    display: "grid",
                    gridTemplateColumns: "repeat(auto-fit, minmax(400px, 1fr))",
                    gap: "20px",
                    minHeight: "500px",
                    padding: "20px",
                    border: "2px dashed var(--border-color)",
                    borderRadius: "var(--radius-md)",
                    backgroundColor: "white"
                }}
            >
                {charts.length === 0 && (
                    <div style={{ gridColumn: "1 / -1", display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", color: "var(--color-text-muted)", height: "100%" }}>
                        <p style={{ fontSize: "1.2rem", marginBottom: "1rem" }}>Your canvas is empty.</p>
                        <p>Click <strong>Add Chart</strong> to start building your dashboard.</p>
                    </div>
                )}

                {charts.map(chart => (
                    <div key={chart.id} className="chart-card" style={{
                        position: 'relative',
                        background: "white",
                        borderRadius: "var(--radius-md)",
                        boxShadow: "var(--shadow-md)",
                        padding: "20px",
                        border: "1px solid var(--border-color)"
                    }}>
                        <div
                            data-html2canvas-ignore
                            style={{ position: 'absolute', top: '10px', right: '10px', zIndex: 10 }}
                        >
                            <button
                                onClick={() => setCharts(charts.filter(c => c.id !== chart.id))}
                                style={{
                                    color: "var(--color-error)",
                                    background: "rgba(255,0,0,0.1)",
                                    border: "none",
                                    borderRadius: "50%",
                                    width: "28px",
                                    height: "28px",
                                    display: "flex",
                                    alignItems: "center",
                                    justifyContent: "center",
                                    cursor: "pointer",
                                    fontSize: "14px"
                                }}
                                title="Remove Chart"
                            >✖</button>
                        </div>
                        <Suspense fallback={<div style={{ minHeight: 300, display: "grid", placeItems: "center", color: "#64748b" }}>Loading visualization tools…</div>}>
                        <ChartBuilder
                            datasetId={datasetId}
                            chartId={chart.id}
                            filters={filters}
                            initialConfig={chart}
                            onUpdate={updateChart}
                            onInteract={handleChartInteract}
                        />
                        </Suspense>
                    </div>
                ))}
            </div>

            {/* Removed ExportButtons for now as it needs a saved dashboard ID */}
        </div>
    );
}

export default Dashboard;
