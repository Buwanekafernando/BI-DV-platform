import { useCallback, useEffect, useState } from "react";
import api from "../services/api";

function DatasetList({ onSelect, onChanged }) {
    const [datasets, setDatasets] = useState([]);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState("");

    const loadDatasets = useCallback(async () => {
        setLoading(true); setError("");
        try {
            const response = await api.get("/datasets/");
            setDatasets(Array.isArray(response.data) ? response.data : []);
        } catch (requestError) {
            setError(requestError.response?.data?.detail || "Your authorized datasets could not be loaded.");
        } finally { setLoading(false); }
    }, []);

    const handleDelete = async (id) => {
        if (!window.confirm("Are you sure you want to delete this dataset?")) return;

        try {
            await api.delete(`/datasets/${id}`);
            setDatasets((current) => current.filter((dataset) => dataset.id !== id));
            onChanged?.();
        } catch (error) {
            console.error("Failed to delete dataset", error);
            setError(error.response?.data?.detail || "Dataset deletion failed. No dataset was removed.");
        }
    };

    useEffect(() => {
        void loadDatasets();
    }, [loadDatasets]);

    if (loading) return <div role="status">Loading datasets...</div>;

    return (
        <div className="dataset-list">
            {error && <div className="dashboard-list-error" role="alert">{error} <button className="btn btn-secondary" onClick={loadDatasets}>Retry</button></div>}
            {datasets.length > 0 ? (
                <ul style={{ listStyle: "none", padding: 0, margin: 0 }}>
                    {datasets.map((dataset) => {
                        const uploadedAt = dataset.uploaded_at || dataset.created_at;
                        return (
                            <li key={dataset.id} style={{ marginBottom: "8px" }}>
                                <div style={{ display: "flex", alignItems: "stretch", gap: "8px" }}>
                                    <button
                                        onClick={() => onSelect(dataset.id)}
                                        className="btn btn-secondary"
                                        style={{ flex: 1, justifyContent: "flex-start", textAlign: "left", display: "flex", alignItems: "center" }}
                                    >
                                        <span aria-hidden="true" style={{ marginRight: "8px", fontSize: "1.2rem" }}>▤</span>
                                        <span>
                                            <span style={{ display: "block", fontWeight: 600 }}>{dataset.name}</span>
                                            <span style={{ display: "block", fontSize: "0.8rem", color: "var(--color-text-muted)" }}>
                                                {uploadedAt ? `Uploaded on ${new Date(uploadedAt).toLocaleDateString()}` : "Upload date unavailable"}
                                            </span>
                                        </span>
                                    </button>
                                    <button
                                        onClick={() => handleDelete(dataset.id)}
                                        className="btn btn-secondary"
                                        title={`Delete ${dataset.name}`}
                                    >
                                        Delete
                                    </button>
                                </div>
                            </li>
                        );
                    })}
                </ul>
            ) : (
                <p style={{ color: "var(--color-text-muted)", fontStyle: "italic" }}>No uploaded datasets found.</p>
            )}
        </div>
    );
}

export default DatasetList;
