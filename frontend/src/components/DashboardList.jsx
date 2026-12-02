import { lazy, Suspense, useEffect, useState } from "react";
import api from "../services/api";

const GridDashboard = lazy(() => import("./GridDashboard"));

function DashboardList({ onSelect, datasetId }) {
    const [dashboards, setDashboards] = useState([]);

    useEffect(() => {
        api.get("/dashboards")
            .then((response) => setDashboards(response.data))
            .catch((error) => console.error("Failed to load dashboards", error));
    }, []);

    const loadDashboard = async (dashboardId) => {
        try {
            const response = await api.get(`/dashboards/${dashboardId}`);
            onSelect(dashboardId, response.data);
        } catch (error) {
            console.error("Failed to load dashboard", error);
            window.alert("Failed to load dashboard. Please try again.");
        }
    };

    const handleDelete = async (id) => {
        if (!window.confirm("Are you sure you want to delete this dashboard?")) return;

        try {
            await api.delete(`/dashboards/${id}`);
            setDashboards((current) => current.filter((dashboard) => dashboard.id !== id));
        } catch (error) {
            console.error("Failed to delete dashboard", error);
            window.alert("Failed to delete dashboard");
        }
    };

    return (
        <div className="dashboard-list-container">
            {dashboards.length > 0 ? (
                <ul style={{ listStyle: "none", padding: 0, margin: 0 }}>
                    {dashboards.map((dashboard) => (
                        <li key={dashboard.id} style={{ marginBottom: "8px" }}>
                            <div style={{ display: "flex", alignItems: "stretch", gap: "8px" }}>
                                <button
                                    onClick={() => loadDashboard(dashboard.id)}
                                    className="btn btn-secondary"
                                    style={{ flex: 1, justifyContent: "flex-start", textAlign: "left" }}
                                >
                                    <span aria-hidden="true" style={{ marginRight: "8px" }}>▦</span>
                                    {dashboard.name}
                                </button>
                                <button
                                    onClick={() => handleDelete(dashboard.id)}
                                    className="btn btn-secondary"
                                    title={`Delete ${dashboard.name}`}
                                >
                                    Delete
                                </button>
                            </div>
                        </li>
                    ))}
                </ul>
            ) : (
                <p style={{ color: "var(--color-text-muted)", fontStyle: "italic" }}>No saved dashboards found.</p>
            )}

            {datasetId && (
                <div style={{ marginTop: "20px", borderTop: "1px solid var(--border-color)", paddingTop: "20px" }}>
                    <Suspense fallback={<p style={{ color: "#64748b" }}>Loading dashboard grid…</p>}>
                        <GridDashboard datasetId={datasetId} />
                    </Suspense>
                </div>
            )}
        </div>
    );
}

export default DashboardList;
