import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import GridLayout from "react-grid-layout/legacy";
import "react-grid-layout/css/styles.css";
import "react-resizable/css/styles.css";
import api from "../services/api";
import { DASHBOARD_THEMES, THEME_NAMES, resolveDashboardTheme } from "./dashboardThemes";
import { BRANDING } from "../config/branding";
import "./DashboardBuilder.css";
import "./DashboardBuilderCustom.css";
import "./DashboardBrand.css";
import "./DashboardDescription.css";

const ChartBuilder = lazy(() => import("./ChartBuilder"));
const CUSTOM_CHART_DEFAULTS = ["#1E3A8A", "#2563EB", "#0D9488", "#0891B2", "#60A5FA", "#14B8A6"];

function readLayout(data) {
  const raw = data?.layout || {};
  if (Array.isArray(raw)) return { grid: raw, dashboardConfig: {}, theme: { name: "Corporate Light" } };
  return { grid: Array.isArray(raw.grid) ? raw.grid : [], dashboardConfig: raw.dashboard_config || {}, theme: raw.theme || { name: "Corporate Light" } };
}

function contrastRatio(foreground, background) {
  const luminance = color => {
    const channels = color.slice(1).match(/.{2}/g)?.map(channel => parseInt(channel, 16) / 255) || [0, 0, 0];
    const linear = channels.map(value => value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4);
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2];
  };
  const values = [luminance(foreground), luminance(background)].sort((a, b) => b - a);
  return (values[0] + 0.05) / (values[1] + 0.05);
}
const validHex = value => typeof value === "string" && /^#[0-9a-f]{6}$/i.test(value);

function Dashboard({ datasetId, initialData }) {
  const restored = useMemo(() => readLayout(initialData), [initialData]);
  const [charts, setCharts] = useState(() => (initialData?.charts || []).map((chart, index) => ({ ...chart, id: chart.id ?? chart.component_id ?? `restored-${index}` })));
  const [filters, setFilters] = useState(() => initialData?.filters || {});
  const [dashboardName, setDashboardName] = useState(() => initialData?.name || "Untitled dashboard");
  const [dashboardId, setDashboardId] = useState(() => initialData?.id || null);
  const [dashboardConfig, setDashboardConfig] = useState(() => restored.dashboardConfig);
  const [theme, setTheme] = useState(() => restored.theme);
  const [grid, setGrid] = useState(() => restored.grid);
  const [fields, setFields] = useState([]);
  const [editMode, setEditMode] = useState(() => !initialData?.id);
  const [dirty, setDirty] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [reportRecommendations, setReportRecommendations] = useState([]);
  const [filterField, setFilterField] = useState("");
  const [filterOperator, setFilterOperator] = useState("eq");
  const [filterValue, setFilterValue] = useState("");
  const [filterValue2, setFilterValue2] = useState("");
  const [gridWidth, setGridWidth] = useState(1200);
  const [fullscreen, setFullscreen] = useState(false);
  const [undoStack, setUndoStack] = useState([]);
  const [redoStack, setRedoStack] = useState([]);
  const canvasRef = useRef(null);
  const resizeRef = useRef(null);
  const gridEditSnapshot = useRef(null);

  useEffect(() => {
    const controller = new AbortController();
    api.get(`/datasets/${datasetId}/profile?view=transformed`, { signal: controller.signal }).then(response => setFields(response.data.columns || [])).catch(err => { if (err.name !== "CanceledError") setError(err.response?.data?.detail || "Dataset fields could not be loaded."); });
    return () => controller.abort();
  }, [datasetId]);

  useEffect(() => {
    const element = resizeRef.current;
    if (!element) return undefined;
    const observer = new ResizeObserver(entries => setGridWidth(Math.max(320, entries[0].contentRect.width)));
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  const paletteTheme = resolveDashboardTheme(theme);
  const shadowValues = { none: "none", soft: "0 3px 12px #0f172a10", medium: "0 8px 24px #0f172a20" };
  const fontValues = { system: "system-ui, sans-serif", Inter: "Inter, system-ui, sans-serif", Arial: "Arial, sans-serif", Georgia: "Georgia, serif" };
  const themeStyle = { "--dash-bg": validHex(theme.custom?.background) ? theme.custom.background : paletteTheme.background, "--dash-surface": validHex(theme.custom?.surface) ? theme.custom.surface : paletteTheme.surface, "--dash-text": validHex(theme.custom?.text) ? theme.custom.text : paletteTheme.text, "--dash-muted": paletteTheme.muted, "--dash-border": validHex(theme.custom?.border) ? theme.custom.border : paletteTheme.border, "--dash-accent": validHex(theme.custom?.accent) ? theme.custom.accent : paletteTheme.accent, "--dash-secondary": validHex(theme.custom?.secondary) ? theme.custom.secondary : paletteTheme.muted, "--dash-shadow": shadowValues[theme.custom?.shadow || "soft"], "--dash-font": fontValues[theme.custom?.font_family || "system"], colorScheme: paletteTheme.appearance };
  const dashboardPalette = theme.name === "Custom Company Theme" ? "Custom" : paletteTheme.palette;
  const dashboardColors = Array.isArray(theme.custom?.chart_palette) && theme.custom.chart_palette.length ? theme.custom.chart_palette.filter(validHex).slice(0, 12) : CUSTOM_CHART_DEFAULTS;
  const contrastWarning = theme.name === "Custom Company Theme" && (contrastRatio(themeStyle["--dash-text"], themeStyle["--dash-bg"]) < 4.5 || contrastRatio(themeStyle["--dash-text"], themeStyle["--dash-surface"]) < 4.5);
  const pushUndo = useCallback(next => { setUndoStack(stack => [...stack.slice(-19), { charts, grid }]); setRedoStack([]); setCharts(next); setDirty(true); }, [charts, grid]);

  const addChart = () => {
    const id = crypto.randomUUID();
    const next = [...charts, { id, component_id: id, chart_type: "bar", x_axis: "", y_axis: "", aggregation: "avg", dataset_view: "transformed", title: "New chart", inherit_dashboard_theme: true }];
    pushUndo(next);
    setGrid(current => [...current, { i: id, x: 0, y: current.reduce((bottom, item) => Math.max(bottom, item.y + item.h), 0), w: 6, h: 8 }]);
  };
  const addText = () => {
    const id = crypto.randomUUID();
    pushUndo([...charts, { id, component_id: id, component_type: "text", chart_type: "table", title: "Section heading", text_content: "Add a heading or explanatory text", palette: paletteTheme.palette }]);
    setGrid(current => [...current, { i: id, x: 0, y: current.reduce((bottom, item) => Math.max(bottom, item.y + item.h), 0), w: 12, h: 2 }]);
  };
  const updateChart = useCallback((config, id) => {
    setCharts(prev => prev.map(chart => chart.id === id ? { ...chart, ...config } : chart));
  }, []);
  const handleLayoutChange = next => { setGrid(next); if (editMode) setDirty(true); };
  const beginGridEdit = () => { gridEditSnapshot.current = { charts, grid }; };
  const completeGridEdit = next => {
    if (gridEditSnapshot.current && JSON.stringify(gridEditSnapshot.current.grid) !== JSON.stringify(next)) {
      setUndoStack(stack => [...stack.slice(-19), gridEditSnapshot.current]);
      setRedoStack([]);
    }
    gridEditSnapshot.current = null;
    setGrid(next);
    setDirty(true);
  };
  const removeComponent = id => { pushUndo(charts.filter(chart => chart.id !== id)); setGrid(current => current.filter(item => item.i !== id)); };
  const handleChartInteract = (column, value) => { setFilters(previous => ({ ...previous, [column]: value })); setDirty(true); };
  const addFilter = () => {
    if (!filterField || filterValue === "") return;
    let value = filterValue;
    if (["between", "in"].includes(filterOperator)) value = filterOperator === "between" ? [filterValue, filterValue2] : filterValue.split(",").map(item => item.trim()).filter(Boolean);
    else if (["gt", "lt", "gte", "lte"].includes(filterOperator)) value = Number(filterValue);
    setFilters(previous => ({ ...previous, [filterField]: { operator: filterOperator, value } }));
    setDirty(true);
  };
  const clearFilters = () => { setFilters({}); setDirty(true); };

  const saveDashboard = async () => {
    setError(""); setNotice("");
    const payload = {
      name: dashboardName.trim() || "Untitled dashboard", dataset_id: datasetId, filters,
      charts: charts.map(chart => { const saved = { ...chart, component_id: chart.component_id || chart.id }; delete saved.id; return saved; }),
      layout: { version: 1, grid, dashboard_config: dashboardConfig, theme },
    };
    try {
      if (dashboardId) await api.put(`/dashboards/${dashboardId}`, payload);
      else { const response = await api.post("/dashboards/", payload); setDashboardId(response.data.dashboard_id); }
      setDirty(false); setNotice("Dashboard saved.");
    } catch (err) { setError(err.response?.data?.detail || "Dashboard could not be saved."); }
  };
  const loadReportRecommendations = async () => {
    if (!dashboardId) { setNotice("Save this dashboard to request report recommendations."); return; }
    try { const response = await api.get(`/dashboards/${dashboardId}/report-recommendations`); setReportRecommendations(response.data.recommendations || []); }
    catch (err) { setError(err.response?.data?.detail || "Report recommendations could not be loaded."); }
  };
  const exportPNG = async () => {
    if (!canvasRef.current) return;
    try {
      const { default: html2canvas } = await import("html2canvas");
      const image = await html2canvas(canvasRef.current, { useCORS: true, backgroundColor: themeStyle["--dash-bg"], scale: 2 });
      const link = document.createElement("a"); link.href = image.toDataURL("image/png"); link.download = `${dashboardName || "dashboard"}.png`; link.click();
    } catch { setError("PNG export failed. Try again after the dashboard has finished rendering."); }
  };
  const toggleFullscreen = async () => {
    try {
      if (!document.fullscreenElement) { await canvasRef.current?.requestFullscreen(); setFullscreen(true); }
      else { await document.exitFullscreen(); setFullscreen(false); }
    } catch { setError("Fullscreen mode is not available in this browser."); }
  };
  const undo = () => { const previous = undoStack.at(-1); if (!previous) return; setRedoStack(stack => [...stack, { charts, grid }]); setCharts(previous.charts); setGrid(previous.grid); setUndoStack(stack => stack.slice(0, -1)); setDirty(true); };
  const redo = () => { const next = redoStack.at(-1); if (!next) return; setUndoStack(stack => [...stack, { charts, grid }]); setCharts(next.charts); setGrid(next.grid); setRedoStack(stack => stack.slice(0, -1)); setDirty(true); };
  const themeNames = THEME_NAMES;

  return <section className={`dashboard-builder ${fullscreen ? "is-fullscreen" : ""}`} style={themeStyle}>
    <header className="dashboard-builder-header"><div className="dashboard-title-block"><label className="dashboard-name-label">Dashboard title<input value={dashboardName} onChange={event => { setDashboardName(event.target.value); setDirty(true); }} disabled={!editMode} /></label><p>{dashboardConfig.purpose?.replaceAll("_", " ") || "Custom analytical dashboard"} · {dashboardConfig.industry_label || dashboardConfig.industry?.replaceAll("_", " ") || "General business"}{dirty && <span className="unsaved-badge">Unsaved changes</span>}</p></div><div className="dashboard-header-actions">{initialData?.id && <button className="btn btn-secondary" onClick={loadReportRecommendations}>Recommended reports</button>}<button className="btn btn-secondary" onClick={() => setEditMode(value => !value)}>{editMode ? "View mode" : "Edit dashboard"}</button><button className="btn btn-secondary" onClick={toggleFullscreen}>{fullscreen ? "Exit presentation" : "Present"}</button>{editMode && <button className="btn btn-primary" onClick={saveDashboard}>Save dashboard</button>}</div></header>
    {error && <div className="dashboard-builder-message error" role="alert">{error}<button onClick={() => setError("")}>Dismiss</button></div>}{notice && <div className="dashboard-builder-message">{notice}<button onClick={() => setNotice("")}>Dismiss</button></div>}
    <div className="dashboard-controls">
      <label>Theme<select value={theme.name || "Corporate Light"} onChange={event => { setTheme(current => ({ ...current, name: event.target.value })); setDirty(true); }} disabled={!editMode}>{themeNames.map(name => <option key={name}>{name}</option>)}</select></label>
      {editMode && <label className="dashboard-company-label">Company display name<input value={dashboardConfig.branding?.company_name || BRANDING.companyName} onChange={event => { setDashboardConfig(current => ({ ...current, branding: { ...current.branding, company_name: event.target.value.slice(0, 100) } })); setDirty(true); }} /></label>}
      {theme.name === "Custom Company Theme" && editMode && <div className="custom-theme-controls">{[["accent", "Primary accent"], ["secondary", "Secondary accent"], ["background", "Dashboard background"], ["surface", "Card background"], ["text", "Text color"], ["border", "Border color"]].map(([key, label]) => <label key={key}>{label}<input aria-label={label} type="color" value={theme.custom?.[key] || DASHBOARD_THEMES["Custom Company Theme"][key] || "#172033"} onChange={event => { setTheme(current => ({ ...current, custom: { ...current.custom, [key]: event.target.value } })); setDirty(true); }} /></label>)}<label>Shadow<select value={theme.custom?.shadow || "soft"} onChange={event => { setTheme(current => ({ ...current, custom: { ...current.custom, shadow: event.target.value } })); setDirty(true); }}><option value="none">None</option><option value="soft">Soft</option><option value="medium">Medium</option></select></label><label>Typography<select value={theme.custom?.font_family || "system"} onChange={event => { setTheme(current => ({ ...current, custom: { ...current.custom, font_family: event.target.value } })); setDirty(true); }}><option value="system">System</option><option value="Inter">Inter</option><option value="Arial">Arial</option><option value="Georgia">Georgia</option></select></label>{dashboardColors.map((color, index) => <label key={`chart-${index}`}>Chart color {index + 1}<input aria-label={`Chart color ${index + 1}`} type="color" value={color} onChange={event => { const next = [...dashboardColors]; next[index] = event.target.value; setTheme(current => ({ ...current, custom: { ...current.custom, chart_palette: next } })); setDirty(true); }} /></label>)}</div>}
      {contrastWarning && <div className="dashboard-builder-message error" role="status">Custom text and background colors have a contrast ratio below 4.5:1. Choose higher-contrast colors for readable text.</div>}
      {editMode && <><button className="btn btn-secondary" onClick={addChart}>Add chart</button><button className="btn btn-secondary" onClick={addText}>Add text / heading</button><button className="btn btn-secondary" onClick={undo} disabled={!undoStack.length}>Undo</button><button className="btn btn-secondary" onClick={redo} disabled={!redoStack.length}>Redo</button></>}
      <button className="btn btn-secondary" onClick={exportPNG}>Export PNG</button>
    </div>
    <section className="dashboard-filter-bar"><div className="filter-bar-title"><strong>Dashboard filters</strong><span>Applied to compatible charts and KPIs; chart-level filters are combined with these conditions.</span></div>{editMode && <div className="dashboard-filter-controls"><select aria-label="Filter field" value={filterField} onChange={event => setFilterField(event.target.value)}><option value="">Select a field</option>{fields.map(field => <option key={field.name} value={field.name}>{field.name} · {field.semantic_type}</option>)}</select><select aria-label="Filter operator" value={filterOperator} onChange={event => setFilterOperator(event.target.value)}><option value="eq">is</option><option value="ne">is not</option><option value="contains">contains text</option><option value="in">is one of</option><option value="gt">greater than</option><option value="gte">at least</option><option value="lt">less than</option><option value="lte">at most</option><option value="between">between</option></select><input aria-label="Filter value" value={filterValue} onChange={event => setFilterValue(event.target.value)} placeholder={filterOperator === "in" ? "Value1, Value2" : "Value"} />{filterOperator === "between" && <input aria-label="Filter upper value" value={filterValue2} onChange={event => setFilterValue2(event.target.value)} placeholder="To" />}<button className="btn btn-secondary" onClick={addFilter}>Apply filter</button></div>}{Object.entries(filters).length > 0 && <div className="active-filter-chips">{Object.entries(filters).map(([column, item]) => <button key={column} onClick={() => { const next = { ...filters }; delete next[column]; setFilters(next); setDirty(true); }}>{column} {item?.operator || "is"} {Array.isArray(item?.value) ? item.value.join(" – ") : item?.value ?? item} ×</button>)}<button onClick={clearFilters}>Reset all</button></div>}</section>
    <div className="dashboard-canvas-frame" ref={canvasRef}>
      <div className="dashboard-canvas-heading"><div className="dashboard-brand-lockup">{BRANDING.logoUrl && <img src={BRANDING.logoUrl} alt={`${dashboardConfig.branding?.company_name || BRANDING.companyName} logo`} />}<div><strong>{dashboardConfig.branding?.company_name || BRANDING.companyName}</strong><span className="eyebrow">{dashboardConfig.audience_label || dashboardConfig.audience?.replaceAll("_", " ") || "Business workspace"}</span><h2>{dashboardName}</h2>{editMode ? <textarea className="dashboard-description-editor" aria-label="Dashboard description" value={dashboardConfig.description || ""} maxLength={300} placeholder="Describe this dashboard" onChange={event => { setDashboardConfig(current => ({ ...current, description: event.target.value })); setDirty(true); }} /> : <p>{dashboardConfig.description || "Explore the measures and patterns available in the selected dataset."}</p>}</div></div><span className="dashboard-theme-pill">{theme.name || "Corporate Light"}</span></div>
      {charts.length === 0 ? <div className="dashboard-empty"><strong>Your dashboard canvas is empty</strong><p>{editMode ? "Add a chart or text block, or return to guided creation for dataset-driven recommendations." : "No components have been saved to this dashboard."}</p>{editMode && <button className="btn btn-primary" onClick={addChart}>Add your first chart</button>}</div> : <div className="dashboard-grid-container" ref={resizeRef}><GridLayout className="dashboard-grid" layout={grid.length ? grid : charts.map((chart, index) => ({ i: chart.id, x: index % 2 * 6, y: Math.floor(index / 2) * 4, w: 6, h: chart.component_type === "kpi" ? 3 : 8 }))} cols={12} rowHeight={36} width={gridWidth} margin={[16, 16]} containerPadding={[0, 0]} onLayoutChange={handleLayoutChange} onDragStart={beginGridEdit} onDragStop={layout => completeGridEdit(layout)} onResizeStart={beginGridEdit} onResizeStop={layout => completeGridEdit(layout)} isDraggable={editMode} isResizable={editMode} draggableHandle=".dashboard-component-handle" compactType="vertical">
        {charts.map(chart => <article className={`dashboard-component ${chart.component_type === "kpi" ? "kpi-component" : ""}`} key={chart.id} data-grid={grid.find(item => item.i === chart.id)} style={{ background: "var(--dash-surface)", borderColor: "var(--dash-border)" }}>
          <div className="dashboard-component-toolbar dashboard-component-handle"><span>{chart.title || chart.component_type || "Chart"}</span>{editMode && <div><button title="Duplicate component" onClick={() => { const id = crypto.randomUUID(); pushUndo([...charts, { ...chart, id, component_id: id, title: `${chart.title || "Component"} copy` }]); setGrid(current => [...current, { ...(current.find(item => item.i === chart.id) || { x: 0, y: 0, w: 6, h: 8 }), i: id, y: current.reduce((bottom, item) => Math.max(bottom, item.y + item.h), 0) }]); }}>Duplicate</button><button title="Remove component" onClick={() => removeComponent(chart.id)}>Remove</button></div>}</div>
          {chart.component_type === "text" ? <div className="dashboard-text-component">{editMode ? <><input aria-label="Text block title" value={chart.title || ""} onChange={event => { updateChart({ title: event.target.value }, chart.id); setDirty(true); }} /><textarea aria-label="Text block content" value={chart.text_content || ""} onChange={event => { updateChart({ text_content: event.target.value }, chart.id); setDirty(true); }} /></> : <><h3>{chart.title}</h3><p>{chart.text_content}</p></>}</div> : <Suspense fallback={<div className="dashboard-component-state">Loading chart…</div>}><ChartBuilder datasetId={datasetId} chartId={chart.id} filters={filters} initialConfig={chart} dashboardPalette={chart.inherit_dashboard_theme || !chart.palette ? dashboardPalette : undefined} dashboardColors={dashboardColors} onUpdate={updateChart} onDirty={() => setDirty(true)} onInteract={handleChartInteract} dashboardMode /></Suspense>}
        </article>)}
      </GridLayout></div>}
    </div>
    {reportRecommendations.length > 0 && <section className="report-recommendations"><div><span className="eyebrow">PHASE 5 FOUNDATION</span><h3>Recommended report blueprints</h3><p>These suggestions reflect this saved dashboard. Report generation and export are not available in this phase.</p></div><div className="report-blueprint-grid">{reportRecommendations.map(item => <article key={item.type}><strong>{item.title}</strong><p>{item.explanation}</p><small>Suggested sections: {item.sections.join(" · ")}</small><small>Orientation: {item.orientation}</small>{item.limitations.map(limitation => <small key={limitation}>{limitation}</small>)}</article>)}</div></section>}
  </section>;
}

export default Dashboard;
