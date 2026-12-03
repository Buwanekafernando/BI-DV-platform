import { lazy, Suspense, useCallback, useEffect, useMemo, useState } from "react";
import api from "../services/api";
import "./ReportBuilder.css";

const ChartBuilder = lazy(() => import("./ChartBuilder"));

const DEFAULT_COMPONENTS = [
  { id: "cover", type: "heading", title: "Executive Summary" },
  { id: "overview", type: "statistics", title: "Dataset Overview" },
  { id: "findings", type: "findings", title: "Key Findings" },
  { id: "quality", type: "data_quality", title: "Data Quality" },
  { id: "methodology", type: "methodology", title: "Methodology and Limitations" },
];
const REPORT_TYPES = ["executive_summary", "financial_performance", "sales_performance", "customer_analytics", "operational_performance", "risk_analysis", "hr_analytics", "inventory_analysis", "data_quality", "comparative_analysis", "trend_analysis", "detailed_analytical", "custom_business"];

export default function ReportBuilder({ initialDashboardId = "", initialDatasetId = "" }) {
  const [datasets, setDatasets] = useState([]);
  const [dashboards, setDashboards] = useState([]);
  const [reports, setReports] = useState([]);
  const [sourceType, setSourceType] = useState(initialDashboardId ? "dashboard" : "dataset");
  const [datasetId, setDatasetId] = useState(initialDatasetId || "");
  const [dashboardId, setDashboardId] = useState(initialDashboardId || "");
  const [datasetView, setDatasetView] = useState("transformed");
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [reportType, setReportType] = useState("custom_business");
  const [audience, setAudience] = useState("business_analysts");
  const [detailLevel, setDetailLevel] = useState("standard");
  const [businessPurpose, setBusinessPurpose] = useState("");
  const [confidentiality, setConfidentiality] = useState("");
  const [companyName, setCompanyName] = useState("");
  const [author, setAuthor] = useState("");
  const [logoData, setLogoData] = useState("");
  const [theme, setTheme] = useState("Corporate Light");
  const [customColors, setCustomColors] = useState({ primary: "#1E3A8A", secondary: "#0D9488", background: "#FFFFFF", text: "#172033" });
  const [orientation, setOrientation] = useState("portrait");
  const [format, setFormat] = useState("pdf");
  const [components, setComponents] = useState(DEFAULT_COMPONENTS);
  const [dashboardCharts, setDashboardCharts] = useState([]);
  const [dateFields, setDateFields] = useState([]);
  const [datasetColumns, setDatasetColumns] = useState([]);
  const [dateField, setDateField] = useState("");
  const [periodStart, setPeriodStart] = useState("");
  const [periodEnd, setPeriodEnd] = useState("");
  const [includeDashboardFilters, setIncludeDashboardFilters] = useState(true);
  const [recommendations, setRecommendations] = useState([]);
  const [templates, setTemplates] = useState([]);
  const [preview, setPreview] = useState(null);
  const [previewPage, setPreviewPage] = useState(0);
  const [editingChartId, setEditingChartId] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  const selectedDataset = useMemo(() => datasets.find(item => item.id === datasetId), [datasets, datasetId]);
  const previewPageCount = Math.max(1, Math.ceil(components.length / 5));
  const editingChart = components.find(item => item.id === editingChartId && ["chart", "kpi"].includes(item.type));
  const updateReportChart = useCallback((configuration, chartId) => {
    setComponents(current => current.map(item => item.id === chartId ? { ...item, chart: configuration } : item));
  }, []);

  async function loadSources() {
    setLoading(true); setError("");
    try {
      const [datasetResponse, dashboardResponse, reportResponse] = await Promise.all([
        api.get("/datasets/"), api.get("/dashboards/"), api.get("/reports/"),
      ]);
      setDatasets(Array.isArray(datasetResponse.data) ? datasetResponse.data : []);
      setDashboards(Array.isArray(dashboardResponse.data) ? dashboardResponse.data : []);
      setReports(Array.isArray(reportResponse.data) ? reportResponse.data : []);
    } catch (requestError) { setError(requestError.response?.data?.detail || "Report sources could not be loaded."); }
    finally { setLoading(false); }
  }

  useEffect(() => { void loadSources(); }, []);

  useEffect(() => {
    if (initialDashboardId) { setSourceType("dashboard"); setDashboardId(initialDashboardId); }
    else if (initialDatasetId) { setSourceType("dataset"); setDatasetId(initialDatasetId); }
  }, [initialDashboardId, initialDatasetId]);

  useEffect(() => {
    let active = true;
    async function loadDashboard() {
      setDashboardCharts([]); setRecommendations([]); setTemplates([]); setPreview(null);
      if (!dashboardId) return;
      setLoading(true); setError("");
      try {
        const [dashboard, recommendation] = await Promise.all([
          api.get(`/dashboards/${dashboardId}`), api.get(`/reports/recommendations/dashboard/${dashboardId}`),
        ]);
        if (!active) return;
        setDatasetId(dashboard.data.dataset_id);
        setDashboardCharts(Array.isArray(dashboard.data.charts) ? dashboard.data.charts : []);
        setRecommendations(recommendation.data.recommendations || []);
        setTemplates(recommendation.data.available_templates || []);
        const visualComponents = (dashboard.data.charts || []).filter(item => ["chart", "kpi", "table"].includes(item.component_type || (item.chart_type === "kpi" ? "kpi" : "chart")));
        setComponents([
          ...DEFAULT_COMPONENTS.slice(0, 1),
          ...visualComponents.map((chart, index) => ({ id: `dashboard-${chart.id || chart.component_id || index}`, type: "chart", title: chart.title || chart.chart_type || `Visualization ${index + 1}`, chart })),
          ...DEFAULT_COMPONENTS.slice(1),
        ]);
        setTitle(`${dashboard.data.name} Report`);
      } catch (requestError) { if (active) setError(requestError.response?.data?.detail || "Dashboard configuration could not be loaded."); }
      finally { if (active) setLoading(false); }
    }
    void loadDashboard();
    return () => { active = false; };
  }, [dashboardId]);

  useEffect(() => {
    let active = true;
    async function loadRecommendations() {
      if (sourceType !== "dataset" || !datasetId) return;
      setRecommendations([]); setTemplates([]); setPreview(null);
      try {
        const response = await api.get(`/reports/recommendations/dataset/${datasetId}`, { params: { view: datasetView } });
        if (active) { setRecommendations(response.data.recommendations || []); setTemplates(response.data.available_templates || []); }
      } catch (requestError) { if (active) setError(requestError.response?.data?.detail || "Report recommendations are unavailable."); }
    }
    void loadRecommendations();
    return () => { active = false; };
  }, [sourceType, datasetId, datasetView]);

  useEffect(() => {
    let active = true;
    setDateFields([]); setDateField(""); setDatasetColumns([]);
    if (!datasetId) return () => { active = false; };
    api.get(`/datasets/${datasetId}/profile`, { params: { view: datasetView, column_limit: 200 } })
      .then(response => {
        if (active) {
          setDateFields(Array.isArray(response.data.date_columns) ? response.data.date_columns : []);
          setDatasetColumns(Array.isArray(response.data.columns) ? response.data.columns.map(column => column.name).filter(Boolean) : []);
        }
      })
      .catch(requestError => { if (active) setError(requestError.response?.data?.detail || "Date fields could not be loaded; date filtering is unavailable."); });
    return () => { active = false; };
  }, [datasetId, datasetView]);

  const payload = () => ({
    title: title.trim() || "Business Report", description, source_type: sourceType,
    dataset_id: datasetId || undefined, dashboard_id: sourceType === "dashboard" ? dashboardId : undefined,
    dataset_view: datasetView, format, orientation, theme, components,
    include_dashboard_filters: includeDashboardFilters, custom_colors: theme === "Custom Company Theme" ? customColors : undefined, date_field: dateField || undefined,
    reporting_period: periodStart || periodEnd ? { start: periodStart || undefined, end: periodEnd || undefined } : undefined,
    report_type: reportType, company_name: companyName || undefined, author: author || undefined, logo_data: logoData || undefined,
    audience, detail_level: detailLevel, business_purpose: businessPurpose || undefined, confidentiality: confidentiality || undefined,
  });

  async function loadPreview() {
    setLoading(true); setError(""); setMessage("");
    try { const response = await api.post("/reports/preview", payload()); setPreview(response.data); }
    catch (requestError) { setError(requestError.response?.data?.detail || "Report preview could not be prepared."); }
    finally { setLoading(false); }
  }

  async function generate() {
    setLoading(true); setError(""); setMessage("");
    try {
      const response = await api.post("/reports/generate", payload(), { responseType: sourceType === "dataset" ? "blob" : "json" });
      if (sourceType === "dataset") {
        const url = URL.createObjectURL(response.data); const link = document.createElement("a");
        link.href = url; link.download = `${(title || "business-report").replace(/[^\w.-]+/g, "-")}.${format}`;
        document.body.appendChild(link); link.click(); link.remove(); URL.revokeObjectURL(url);
        setMessage("Report downloaded. Dataset-only history is unavailable with the current database schema.");
      } else {
        setMessage(`Report generated. ${response.data.bytes.toLocaleString()} bytes.`);
        await loadSources();
      }
    } catch (requestError) {
      let detail = requestError.response?.data?.detail;
      if (requestError.response?.data instanceof Blob) {
        try { detail = JSON.parse(await requestError.response.data.text()).detail; } catch { /* Keep the generic retry message for non-JSON errors. */ }
      }
      setError(typeof detail === "string" ? detail : "Report generation failed. Please retry after resolving the report configuration.");
    } finally { setLoading(false); }
  }

  async function downloadReport(report) {
    setError("");
    try {
      const response = await api.get(report.download_url, { responseType: "blob" });
      const url = URL.createObjectURL(response.data); const link = document.createElement("a");
      link.href = url; link.download = `${report.report_type}-${report.report_id}.${report.report_type}`;
      document.body.appendChild(link); link.click(); link.remove(); URL.revokeObjectURL(url);
    } catch (requestError) { setError(requestError.response?.data?.detail || "The report download failed or is no longer available."); }
  }

  async function deleteReport(report) {
    if (!window.confirm("Delete this generated report?")) return;
    try { await api.delete(`/reports/${report.report_id}`); setReports(current => current.filter(item => item.report_id !== report.report_id)); }
    catch (requestError) { setError(requestError.response?.data?.detail || "Report could not be deleted."); }
  }

  function applyRecommendation(item) {
    setReportType(item.report_type);
    setBusinessPurpose(item.purpose || "");
    if (item.audience) setAudience(item.audience.toLowerCase().replaceAll(" ", "_"));
    setTitle(item.title); setDescription(item.purpose);
    const reportSections = item.sections.map((section, index) => {
      const type = ({ overview: "statistics", dashboard_visuals: "findings", charts: "statistics" })[section] || section;
      return { id: `${item.id}-${index}`, type, title: section.replaceAll("_", " ").replace(/^./, char => char.toUpperCase()) };
    });
    if (sourceType === "dashboard") {
      const visuals = components.filter(component => component.type === "chart");
      setComponents([...reportSections.slice(0, 1), ...visuals, ...reportSections.slice(1)]);
    } else setComponents(reportSections);
    setMessage(`Applied ${item.report_type.replaceAll("_", " ")} starting structure. Review sections before generating.`);
  }

  function applyTemplate(item) {
    setReportType(item.report_type);
    setBusinessPurpose(item.purpose || "");
    setTitle(selectedDataset ? `${selectedDataset.name} — ${item.title}` : item.title);
    setComponents(DEFAULT_COMPONENTS);
    if (item.requires_user_confirmation) setMessage(`${item.title} selected. Confirm field meaning and domain-specific calculations before adding them.`);
    else setMessage(`${item.title} selected. Review the report sections before generating.`);
  }

  async function refreshRecommendations() {
    if (!datasetId) return;
    setLoading(true); setError("");
    try {
      const endpoint = sourceType === "dashboard" && dashboardId ? `/reports/recommendations/dashboard/${dashboardId}` : `/reports/recommendations/dataset/${datasetId}`;
      const response = await api.get(endpoint, { params: sourceType === "dataset" ? { view: datasetView } : undefined });
      setRecommendations(response.data.recommendations || []); setTemplates(response.data.available_templates || []);
    } catch (requestError) { setError(requestError.response?.data?.detail || "Recommendations could not be refreshed."); }
    finally { setLoading(false); }
  }

  function toggleDashboardChart(chart, index) {
    const id = `dashboard-${chart.id || chart.component_id || index}`;
    setComponents(current => current.some(item => item.id === id)
      ? current.filter(item => item.id !== id)
      : [...current, { id, type: chart.component_type === "kpi" ? "kpi" : "chart", title: chart.title || chart.chart_type || `Visualization ${index + 1}`, chart }]);
  }

  function addComponent(type) {
    const id = crypto.randomUUID();
    const component = { id, type, title: type.replaceAll("_", " ").replace(/^./, char => char.toUpperCase()) };
    if (type === "chart" || type === "kpi") { component.chart = { version: 1, chart_type: type === "kpi" ? "kpi" : "bar", kpi_metric: type === "kpi" ? "row_count" : undefined, dataset_view: datasetView, x_axis: "", y_axis: "", aggregation: type === "kpi" ? "count" : "sum", filters: [], settings: {} }; setEditingChartId(id); }
    setComponents(current => [...current, component]);
  }

  function selectLogo(file) {
    setLogoData("");
    if (!file) return;
    if (!new Set(["image/png", "image/jpeg"]).has(file.type) || file.size > 512 * 1024) {
      setError("Choose a PNG or JPEG logo smaller than 512 KiB."); return;
    }
    const reader = new FileReader();
    reader.onload = () => { if (typeof reader.result === "string") setLogoData(reader.result); };
    reader.onerror = () => setError("The selected logo could not be read.");
    reader.readAsDataURL(file);
  }

  return <div className="report-workspace">
    <header className="report-workspace-heading"><div><span className="report-eyebrow">REPORTING WORKSPACE</span><h1>Enterprise Report Builder</h1><p>Create structured reports from an authorized dataset or saved dashboard.</p></div><button type="button" className="report-secondary" onClick={loadSources} disabled={loading}>Refresh library</button></header>
    {error && <div className="report-alert error" role="alert">{error} <button type="button" onClick={sourceType === "dashboard" ? () => setDashboardId(id => `${id}`) : loadSources}>Retry</button></div>}
    {message && <div className="report-alert success" role="status">{message}</div>}
    <div className="report-builder-grid">
      <section className="report-config-panel">
        <h2>Configure report</h2>
        <label>Start from<select value={sourceType} onChange={event => { setSourceType(event.target.value); setPreview(null); }}><option value="dataset">Dataset</option><option value="dashboard">Saved dashboard</option></select></label>
        {sourceType === "dataset" ? <label>Authorized dataset<select value={datasetId} onChange={event => { setDatasetId(event.target.value); setTitle(datasets.find(item => item.id === event.target.value)?.name || ""); }}><option value="">Choose dataset</option>{datasets.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label> : <label>Saved dashboard<select value={dashboardId} onChange={event => setDashboardId(event.target.value)}><option value="">Choose dashboard</option>{dashboards.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label>}
        <label>Dataset version<select value={datasetView} onChange={event => setDatasetView(event.target.value)}><option value="transformed">Approved transformed data</option><option value="original">Original uploaded data</option></select></label>
        {dateFields.length > 0 && <><label>Reporting date field<select value={dateField} onChange={event => setDateField(event.target.value)}><option value="">All available dates</option>{dateFields.map(field => <option key={field} value={field}>{field}</option>)}</select></label>{dateField && <div className="report-form-row"><label>From<input type="date" value={periodStart} onChange={event => setPeriodStart(event.target.value)} /></label><label>To<input type="date" value={periodEnd} onChange={event => setPeriodEnd(event.target.value)} /></label></div>}</>}
        {sourceType === "dashboard" && <label className="report-checkbox"><input type="checkbox" checked={includeDashboardFilters} onChange={event => setIncludeDashboardFilters(event.target.checked)} />Include active dashboard filters</label>}
        {selectedDataset && <div className="report-source-note"><strong>{selectedDataset.name}</strong><span>Report calculations use the {datasetView} view.</span></div>}
        <label>Report title<input maxLength={160} value={title} onChange={event => setTitle(event.target.value)} placeholder="Enter report title" /></label>
        <label>Report type<select value={reportType} onChange={event => setReportType(event.target.value)}>{REPORT_TYPES.map(type => <option key={type} value={type}>{type.replaceAll("_", " ").replace(/^./, char => char.toUpperCase())}</option>)}</select></label>
        <div className="report-form-row"><label>Audience<select value={audience} onChange={event => setAudience(event.target.value)}>{[["senior_management", "Senior management"], ["department_managers", "Department managers"], ["business_analysts", "Business analysts"], ["operational_employees", "Operational employees"], ["custom", "Custom audience"]].map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label><label>Detail level<select value={detailLevel} onChange={event => setDetailLevel(event.target.value)}><option value="brief">Brief</option><option value="standard">Standard</option><option value="comprehensive">Comprehensive</option></select></label></div>
        <label>Business purpose<input maxLength={500} value={businessPurpose} onChange={event => setBusinessPurpose(event.target.value)} placeholder="Optional purpose or decision context" /></label>
        <label>Confidentiality label<input maxLength={80} value={confidentiality} onChange={event => setConfidentiality(event.target.value)} placeholder="Optional label" /></label>
        <label>Description<textarea maxLength={1000} value={description} onChange={event => setDescription(event.target.value)} placeholder="Optional context for readers" /></label>
        <div className="report-form-row"><label>Format<select value={format} onChange={event => setFormat(event.target.value)}><option value="pdf">PDF</option><option value="xlsx">Excel workbook</option><option value="csv">CSV data</option></select></label><label>Page<select value={orientation} onChange={event => setOrientation(event.target.value)}><option value="portrait">A4 portrait</option><option value="landscape">A4 landscape</option></select></label></div>
        <label>Theme<select value={theme} onChange={event => setTheme(event.target.value)}>{["Corporate Light", "Executive Dark", "BOC Banking", "Modern Analytics", "Minimal Professional", "High Contrast", "Custom Company Theme"].map(item => <option key={item}>{item}</option>)}</select></label>
        {theme === "Custom Company Theme" && <div className="report-custom-colors">{Object.entries(customColors).map(([key, color]) => <label key={key}>{key}<input type="color" value={color} onChange={event => setCustomColors(current => ({ ...current, [key]: event.target.value }))} /></label>)}<button type="button" onClick={() => setCustomColors({ primary: "#1E3A8A", secondary: "#0D9488", background: "#FFFFFF", text: "#172033" })}>Reset colors</button></div>}
        <div className="report-form-row"><label>Company display name<input maxLength={120} value={companyName} onChange={event => setCompanyName(event.target.value)} placeholder="Optional company name" /></label><label>Report author<input maxLength={120} value={author} onChange={event => setAuthor(event.target.value)} placeholder="Optional author" /></label></div>
        <label>Company logo (PNG/JPEG, max 512 KiB)<input type="file" accept="image/png,image/jpeg" onChange={event => selectLogo(event.target.files?.[0])} /></label>{logoData && <div className="report-logo-preview"><img src={logoData} alt="Report logo preview" /><button type="button" onClick={() => setLogoData("")}>Remove logo</button></div>}
        <div className="report-form-actions"><button type="button" className="report-secondary" disabled={loading || !datasetId} onClick={loadPreview}>Preview data</button><button type="button" className="report-primary" disabled={loading || !datasetId || !title.trim()} onClick={generate}>{loading ? "Generating…" : `Generate ${format.toUpperCase()}`}</button></div>
      </section>
      <section className="report-editor-panel">
        <div className="report-panel-title"><div><h2>Recommendations and sections</h2><p>Generated values are evidence-based and editable; review the source scope before export.</p></div><button type="button" className="report-secondary" onClick={refreshRecommendations} disabled={loading || !datasetId}>Refresh recommendations</button></div>
        <div className="report-recommendations-list">{recommendations.map(item => <article key={item.id} className="report-recommendation-card"><div><strong>{item.title}</strong><span>{item.purpose}</span><small>{item.rationale}</small><small>{(item.warnings || []).join(" ")}</small></div><button type="button" onClick={() => applyRecommendation(item)}>Use structure</button></article>)}{!recommendations.length && !loading && <p className="report-empty">Select a dataset or dashboard to see relevant report structures.</p>}</div>
        {templates.length > 0 && <details className="report-template-list"><summary>Other report templates</summary>{templates.map(item => <div key={item.report_type}><span><strong>{item.title}</strong>{item.requires_user_confirmation && <small>Requires confirmed business field mappings</small>}</span><button type="button" onClick={() => applyTemplate(item)}>Choose</button></div>)}</details>}
        <div className="report-component-toolbar"><h3>Report contents</h3>{["heading", "text", "kpi", "chart", "table", "statistics", "findings", "data_quality", "methodology", "page_break"].map(type => <button type="button" key={type} onClick={() => addComponent(type)}>+ {type.replaceAll("_", " ")}</button>)}</div>
        {sourceType === "dashboard" && <div className="report-chart-selector"><strong>Dashboard visualizations</strong>{dashboardCharts.filter(item => ["chart", "kpi", "table"].includes(item.component_type || (item.chart_type === "kpi" ? "kpi" : "chart"))).map((chart, index) => { const id = `dashboard-${chart.id || chart.component_id || index}`; return <label key={id}><input type="checkbox" checked={components.some(item => item.id === id)} onChange={() => toggleDashboardChart(chart, index)} />{chart.title || chart.chart_type || `Component ${index + 1}`}</label>; })}</div>}
        {components.filter(item => item.type === "table").map(item => <fieldset className="report-column-picker" key={`columns-${item.id}`}><legend>{item.title || "Table"} columns</legend>{datasetColumns.map(column => <label key={column}><input type="checkbox" checked={(item.columns || []).includes(column)} onChange={event => setComponents(current => current.map(component => component.id === item.id ? { ...component, columns: event.target.checked ? [...new Set([...(component.columns || []), column])] : (component.columns || []).filter(value => value !== column) } : component))} />{column}</label>)}</fieldset>)}
        {components.filter(item => item.type === "table").map(item => <fieldset className="report-column-picker" key={`columns-${item.id}`}><legend>{item.title || "Table"} columns</legend>{datasetColumns.map(column => <label key={column}><input type="checkbox" checked={(item.columns || []).includes(column)} onChange={event => setComponents(current => current.map(component => component.id === item.id ? { ...component, columns: event.target.checked ? [...new Set([...(component.columns || []), column])] : (component.columns || []).filter(value => value !== column) } : component))} />{column}</label>)}</fieldset>)}
        <ol className="report-component-list">{components.map((item, index) => <li key={item.id}><span className="report-component-grip">{index + 1}</span><div className="report-component-editor"><label>Title<input value={item.title || ""} onChange={event => setComponents(current => current.map(component => component.id === item.id ? { ...component, title: event.target.value } : component))} /></label>{item.type === "text" && <label>Text<textarea maxLength={12000} value={item.text || ""} onChange={event => setComponents(current => current.map(component => component.id === item.id ? { ...component, text: event.target.value } : component))} /></label>}</div><span className="report-component-kind">{item.type}</span><div className="report-component-actions">{["chart", "kpi"].includes(item.type) && <button type="button" onClick={() => setEditingChartId(item.id)}>Configure</button>}<button type="button" aria-label={`Move ${item.title} up`} disabled={!index} onClick={() => setComponents(current => { const next = [...current]; [next[index - 1], next[index]] = [next[index], next[index - 1]]; return next; })}>↑</button><button type="button" aria-label={`Move ${item.title} down`} disabled={index === components.length - 1} onClick={() => setComponents(current => { const next = [...current]; [next[index + 1], next[index]] = [next[index], next[index + 1]]; return next; })}>↓</button><button type="button" aria-label={`Duplicate ${item.title || item.type}`} onClick={() => setComponents(current => [...current.slice(0, index + 1), { ...item, id: crypto.randomUUID() }, ...current.slice(index + 1)])}>Copy</button><button type="button" aria-label={`Remove ${item.title || item.type}`} onClick={() => setComponents(current => current.filter(component => component.id !== item.id))}>Remove</button></div></li>)}</ol>
        {preview && <div className="report-preview-region"><div className="report-preview-card"><div><strong>Data preview · {preview.summary.rows.toLocaleString()} rows</strong><span>{preview.source.dataset_name} · {preview.source.dataset_view}</span></div><p>{preview.summary.columns} columns · {preview.summary.quality.missing_cells.toLocaleString()} missing cells · {preview.summary.quality.duplicate_rows.toLocaleString()} duplicate rows</p><small>{preview.warnings[0]}</small></div><div><div className="report-preview-pagination"><button type="button" disabled={!previewPage} onClick={() => setPreviewPage(page => Math.max(0, page - 1))}>Previous page</button><span>Page {previewPage + 1} of {previewPageCount}</span><button type="button" disabled={previewPage >= previewPageCount - 1} onClick={() => setPreviewPage(page => Math.min(previewPageCount - 1, page + 1))}>Next page</button></div><div className="report-page-preview" aria-label="Report page preview"><small>PAGE {previewPage + 1} · A4 {orientation}</small><h2>{previewPage === 0 ? (title || "Untitled report") : "Report sections"}</h2><p>{previewPage === 0 ? (description || selectedDataset?.name || "Report preview based on the selected source and current configuration.") : `${preview.source.dataset_name} · ${preview.source.dataset_view} data`}</p><hr />{components.slice(previewPage * 5, previewPage * 5 + 5).map(item => <section key={item.id}><strong>{item.title || item.type}</strong>{item.type === "text" && <p>{item.text || "User-authored commentary"}</p>}{item.type === "statistics" && <p>{preview.summary.rows.toLocaleString()} rows · {preview.summary.columns} fields · {preview.summary.numeric.length} numerical summaries</p>}{item.type === "data_quality" && <p>{preview.summary.quality.missing_cells.toLocaleString()} missing cells · {preview.summary.quality.duplicate_rows.toLocaleString()} duplicate rows</p>}{item.type === "chart" && <p>Chart data prepared for export</p>}{item.type === "table" && <p>Selected data table · pagination applied on export</p>}</section>)}<footer>{theme} · {new Date(preview.generated_at).toLocaleString()}</footer></div></div></div>}
      </section>
    </div>
    {editingChart && <div className="report-chart-editor-overlay"><section role="dialog" aria-modal="true" aria-label="Configure report chart"><header><div><strong>Configure report chart</strong><span>Changes apply to this report draft only.</span></div><button type="button" onClick={() => setEditingChartId("")}>Done</button></header><Suspense fallback={<div className="report-empty">Loading visualization editor…</div>}><ChartBuilder datasetId={datasetId} datasetName={selectedDataset?.name || "Selected dataset"} chartId={editingChart.id} initialConfig={editingChart.chart} onUpdate={updateReportChart} onDirty={() => setPreview(null)} /></Suspense></section></div>}
    <section className="report-history"><div><h2>Generated report history</h2><p>Only saved-dashboard reports are persisted because the existing report table requires a dashboard association.</p></div>{reports.length ? <div className="report-history-list">{reports.map(report => <article key={report.report_id}><div><strong>{report.name || report.report_type.replaceAll("_", " ")}</strong><span>{report.report_type.toUpperCase()} · {new Date(report.created_at).toLocaleString()}</span></div><button type="button" onClick={() => downloadReport(report)}>Download</button><button type="button" onClick={() => deleteReport(report)}>Delete</button></article>)}</div> : <p className="report-empty">No generated reports are available in your account.</p>}</section>
    {loading && <div className="report-progress" role="status"><span className="report-spinner" />Preparing report data…</div>}
  </div>;
}
