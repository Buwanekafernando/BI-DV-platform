import { useEffect, useState } from "react";
import api from "../services/api";

function DatasetList({ onSelect }) {
    const [datasets, setDatasets] = useState([]);
    const [loading, setLoading] = useState(true);

    const handleDelete = async (id) => {
        if (!window.confirm("Are you sure you want to delete this dataset?")) return;

        try {
            await api.delete(`/datasets/${id}`);
            setDatasets((current) => current.filter((dataset) => dataset.id !== id));
        } catch (error) {
            console.error("Failed to delete dataset", error);
            window.alert("Failed to delete dataset. Please try again.");
        }
    };

    useEffect(() => {
        api.get("/datasets/")
            .then((response) => setDatasets(response.data))
            .catch((error) => console.error("Failed to fetch datasets", error))
            .finally(() => setLoading(false));
    }, []);

    if (loading) return <div role="status">Loading datasets...</div>;

    return (
        <div className="dataset-list">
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
