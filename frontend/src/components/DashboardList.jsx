import { useEffect, useMemo, useState } from "react";
import api from "../services/api";
import DashboardWizard from "./DashboardWizard";

function DashboardList({ onSelect, openCreate = false, preferredDatasetId, onCreateHandled }) {
  const [dashboards, setDashboards] = useState([]);
  const [query, setQuery] = useState("");
  const [sort, setSort] = useState("recent");
  const [typeFilter, setTypeFilter] = useState("all");
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState("");

  const refresh = () => api.get("/dashboards/").then(response => setDashboards(response.data || [])).catch(err => setError(err.response?.data?.detail || "Failed to load dashboards."));
  useEffect(() => { refresh(); }, []);
  const visible = useMemo(() => dashboards.filter(item => item.name.toLowerCase().includes(query.toLowerCase()) && (typeFilter === "all" || item.purpose === typeFilter)).sort((a, b) => sort === "name" ? a.name.localeCompare(b.name) : new Date(b.created_at || 0) - new Date(a.created_at || 0)), [dashboards, query, sort, typeFilter]);

  const loadDashboard = async id => {
    try { const response = await api.get(`/dashboards/${id}`); onSelect(id, response.data); }
    catch (err) { setError(err.response?.data?.detail || "Dashboard could not be loaded."); }
  };
  const deleteDashboard = async id => {
    if (!window.confirm("Delete this dashboard? This cannot be undone.")) return;
    try { await api.delete(`/dashboards/${id}`); setDashboards(current => current.filter(item => item.id !== id)); }
    catch (err) { setError(err.response?.data?.detail || "Dashboard could not be deleted."); }
  };
  const duplicateDashboard = async id => {
    try { await api.post(`/dashboards/${id}/duplicate`); await refresh(); }
    catch (err) { setError(err.response?.data?.detail || "Dashboard could not be duplicated."); }
  };
  if (creating || openCreate) return <DashboardWizard preferredDatasetId={preferredDatasetId} onCancel={() => { setCreating(false); onCreateHandled?.(); }} onCreate={draft => onSelect(null, draft)} />;

  return <section className="dashboard-list-container">
    <div className="dashboard-list-heading"><div><span className="eyebrow">YOUR WORKSPACE</span><h2>Dashboards</h2><p>Open a saved dashboard or create a new guided or manual workspace.</p></div><button className="btn btn-primary" onClick={() => setCreating(true)}>Create dashboard</button></div>
    <div className="dashboard-list-controls"><input aria-label="Search dashboards" placeholder="Search dashboards" value={query} onChange={event => setQuery(event.target.value)} /><select aria-label="Filter dashboards by purpose" value={typeFilter} onChange={event => setTypeFilter(event.target.value)}><option value="all">All purposes</option>{[["executive_management", "Executive Management"], ["financial_performance", "Financial Performance"], ["sales_marketing", "Sales and Marketing"], ["operational_performance", "Operational Performance"], ["customer_analytics", "Customer Analytics"], ["human_resources", "Human Resources"], ["data_quality", "Data Quality"], ["inventory_supply_chain", "Inventory and Supply Chain"], ["project_performance", "Project Performance"], ["custom_analytical", "Custom Analytical"]].map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select><select aria-label="Sort dashboards" value={sort} onChange={event => setSort(event.target.value)}><option value="recent">Recently created</option><option value="name">Name A–Z</option></select></div>
    {error && <div role="alert" className="dashboard-list-error">{error}</div>}
    {visible.length ? <div className="dashboard-list-grid">{visible.map(dashboard => <article className="dashboard-list-card" key={dashboard.id}><button className="dashboard-open" onClick={() => loadDashboard(dashboard.id)}><span className="dashboard-list-icon">▦</span><strong>{dashboard.name}</strong><small>{dashboard.purpose?.replaceAll("_", " ")} · {dashboard.theme} · {dashboard.created_at ? new Date(dashboard.created_at).toLocaleDateString() : "Saved dashboard"}</small></button><div className="dashboard-list-actions"><button onClick={() => duplicateDashboard(dashboard.id)}>Duplicate</button><button onClick={() => deleteDashboard(dashboard.id)}>Delete</button></div></article>)}</div> : <div className="dashboard-list-empty"><strong>{query || typeFilter !== "all" ? "No matching dashboards" : "No saved dashboards yet"}</strong><span>Create a guided blueprint from an authorized dataset, or start with a blank canvas.</span></div>}
  </section>;
}

export default DashboardList;
