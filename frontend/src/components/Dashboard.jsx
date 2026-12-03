import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import GridLayout from "react-grid-layout/legacy";
import "react-grid-layout/css/styles.css";
import "react-resizable/css/styles.css";
import api from "../services/api";
import { DASHBOARD_THEMES, THEME_NAMES, resolveDashboardTheme } from "./dashboardThemes";
import { BRANDING } from "../config/branding";
import { getDashboardExportScale, synchronizePresentationMode, waitForDashboardAssets, waitForDashboardCharts } from "../utils/dashboardExport";
import "./DashboardBuilder.css";
import "./DashboardBuilderCustom.css";
import "./DashboardBrand.css";
import "./DashboardDescription.css";

const ChartBuilder = lazy(() => import("./ChartBuilder"));
const CUSTOM_CHART_DEFAULTS = ["#1E3A8A", "#2563EB", "#0D9488", "#0891B2", "#60A5FA", "#14B8A6"];

function DashboardSlicer({ chart, charts, fields, filters, canEdit, onUpdate, onValueChange }) {
  const setup = chart.filter_config || {};
  const field = fields.find(item => item.name === setup.column);
  const active = filters[`slicer:${chart.id}`];
  const semantic = field?.semantic_type;
  const control = setup.control === "auto"
    ? semantic === "datetime" ? "date_range" : ["integer", "decimal", "numeric_string"].includes(semantic) ? "number_range" : semantic === "boolean" ? "boolean" : semantic === "text" ? "text" : "select"
    : setup.control || "select";
  const controlChoices = semantic === "datetime"
    ? [["auto", "Automatic date range"], ["date_range", "Date range"]]
    : ["integer", "decimal", "numeric_string"].includes(semantic)
      ? [["auto", "Automatic number range"], ["number_range", "Number range"]]
      : semantic === "boolean"
        ? [["auto", "Automatic boolean"], ["boolean", "Boolean"]]
        : semantic === "categorical"
          ? [["auto", "Automatic single select"], ["select", "Single select"], ["multi", "Multi-select"], ["text", "Search categories"]]
          : [["auto", "Automatic text search"], ["text", "Text search"]];
  const categories = field?.distribution?.values || [];
  const updateSetup = patch => onUpdate({ filter_config: { ...setup, ...patch } });
  const saveValue = (value, operator = "eq") => {
    const applyTo = setup.apply_to === "selected" ? setup.selected_components || [] : undefined;
    if (setup.apply_to === "selected" && !applyTo.length) { onValueChange(null); return; }
    onValueChange(value === "" || (Array.isArray(value) && (!value.length || value.some(item => item === ""))) ? null : { column: setup.column, operator, value, apply_scope: setup.apply_to || "all", ...(applyTo ? { apply_to: applyTo } : {}) });
  };
  const updateRange = (index, value) => {
    const existing = Array.isArray(active?.value) ? active.value : ["", ""];
    const next = [...existing]; next[index] = value;
    if (!next[0] || !next[1]) { onValueChange(null); return; }
    const numeric = control === "number_range";
    saveValue(numeric ? next.map(Number) : next, "between");
  };
  return <div className="dashboard-slicer-content">
    {canEdit ? <input className="dashboard-slicer-title" aria-label="Filter title" value={chart.title || "Dashboard filter"} onChange={event => onUpdate({ title: event.target.value })} /> : <strong>{chart.title || field?.name || "Dashboard filter"}</strong>}
    {canEdit && <><label>Dataset field<select value={setup.column || ""} onChange={event => { updateSetup({ column: event.target.value }); onValueChange(null); }}><option value="">Choose a field</option>{fields.filter(item => item.semantic_type !== "identifier").map(item => <option key={item.name} value={item.name}>{item.name} · {item.semantic_type}</option>)}</select></label><label>Control<select value={setup.control || "auto"} onChange={event => updateSetup({ control: event.target.value })} disabled={!field}>{controlChoices.map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label><label>Filter scope<select value={setup.apply_to || "all"} onChange={event => updateSetup({ apply_to: event.target.value })}><option value="all">All compatible components</option><option value="selected">Selected components</option></select></label>{setup.apply_to === "selected" && <label>Components<select multiple value={setup.selected_components || []} onChange={event => { updateSetup({ selected_components: [...event.target.selectedOptions].map(option => option.value) }); onValueChange(null); }}>{charts.filter(item => item.id !== chart.id && !["filter", "text"].includes(item.component_type)).map(item => <option key={item.id} value={item.id}>{item.title || item.component_type || item.chart_type}</option>)}</select></label>}</>}
    {!field ? <small className="dashboard-slicer-hint">{setup.column ? "This field is unavailable in the selected dataset view. Choose a replacement." : "Choose a dataset field to configure this slicer."}</small> : control === "date_range" || control === "number_range" ? <div className="dashboard-slicer-range"><input aria-label={`${chart.title || field.name} range start`} type={control === "date_range" ? "date" : "number"} value={active?.value?.[0] ?? ""} onChange={event => updateRange(0, event.target.value)} /><input aria-label={`${chart.title || field.name} range end`} type={control === "date_range" ? "date" : "number"} value={active?.value?.[1] ?? ""} onChange={event => updateRange(1, event.target.value)} /></div> : control === "boolean" || semantic === "boolean" ? <select aria-label={chart.title || field.name} value={String(active?.value ?? "")} onChange={event => saveValue(event.target.value === "true" ? true : event.target.value === "false" ? false : "")}><option value="">All values</option><option value="true">True</option><option value="false">False</option></select> : control === "multi" ? <select aria-label={chart.title || field.name} multiple value={Array.isArray(active?.value) ? active.value.map(String) : []} onChange={event => saveValue([...event.target.selectedOptions].map(option => option.value), "in")}>{categories.map(item => <option key={String(item.value)} value={String(item.value)}>{String(item.value)}</option>)}</select> : control === "text" || semantic === "text" ? <input aria-label={chart.title || field.name} type="search" value={active?.value ?? ""} onChange={event => saveValue(event.target.value, "contains")} placeholder={`Search ${field.name}`} /> : <select aria-label={chart.title || field.name} value={String(active?.value ?? "")} onChange={event => saveValue(event.target.value)}><option value="">All values</option>{categories.map(item => <option key={String(item.value)} value={String(item.value)}>{String(item.value)}</option>)}</select>}
    {active && <button type="button" className="dashboard-slicer-clear" onClick={() => onValueChange(null)}>Clear filter</button>}
  </div>;
}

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
const nextPaint = () => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
const downloadName = value => `${String(value || "dashboard").replace(/[\\/:*?"<>|]+/g, "_").trim().slice(0, 100) || "dashboard"}.png`;

function Dashboard({ datasetId, datasetName, initialData, onStartGuided, onCreateReport }) {
  const restored = useMemo(() => readLayout(initialData), [initialData]);
  const [charts, setCharts] = useState(() => (initialData?.charts || []).map((chart, index) => ({ ...chart, id: chart.id ?? chart.component_id ?? `restored-${index}` })));
  const [filters, setFilters] = useState(() => initialData?.filters || {});
  const [dashboardName, setDashboardName] = useState(() => initialData?.name || "Untitled dashboard");
  const [dashboardId, setDashboardId] = useState(() => initialData?.id || null);
  const [dashboardConfig, setDashboardConfig] = useState(() => restored.dashboardConfig);
  const [theme, setTheme] = useState(() => restored.theme);
  const [grid, setGrid] = useState(() => restored.grid);
  const [fields, setFields] = useState([]);
  const [fieldsLoading, setFieldsLoading] = useState(Boolean(datasetId));
  const [fieldError, setFieldError] = useState("");
  const [loadedDatasetName, setLoadedDatasetName] = useState("");
  const [fieldReload, setFieldReload] = useState(0);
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
  const [presentationMode, setPresentationMode] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [undoStack, setUndoStack] = useState([]);
  const [redoStack, setRedoStack] = useState([]);
  const canvasRef = useRef(null);
  const dashboardRef = useRef(null);
  const exportInProgress = useRef(false);
  const presentationRef = useRef(false);
  const resizeRef = useRef(null);
  const gridEditSnapshot = useRef(null);
  const canEdit = editMode && !presentationMode;
  presentationRef.current = presentationMode;

  const exitPresentation = useCallback(async () => {
    setPresentationMode(false);
    try {
      if (document.fullscreenElement) await document.exitFullscreen();
    } catch {
      setError("The browser could not exit fullscreen. The dashboard has returned to normal application mode; use the browser fullscreen control if needed.");
    }
  }, []);

  useEffect(() => {
    const dashboardElement = dashboardRef.current;
    const syncFullscreen = () => {
      setPresentationMode(current => synchronizePresentationMode(current, document.fullscreenElement, dashboardElement));
    };
    const handleFullscreenError = () => {
      setError("Fullscreen was denied by the browser. Presentation mode remains available with its in-app exit control.");
    };
    const handleEscapeFallback = event => {
      if (event.key === "Escape" && presentationRef.current && !document.fullscreenElement) void exitPresentation();
    };
    document.addEventListener("fullscreenchange", syncFullscreen);
    document.addEventListener("fullscreenerror", handleFullscreenError);
    window.addEventListener("keydown", handleEscapeFallback);
    return () => {
      document.removeEventListener("fullscreenchange", syncFullscreen);
      document.removeEventListener("fullscreenerror", handleFullscreenError);
      window.removeEventListener("keydown", handleEscapeFallback);
      if (document.fullscreenElement === dashboardElement) void document.exitFullscreen().catch(() => {});
    };
  }, [exitPresentation]);

  useEffect(() => {
    const controller = new AbortController();
    setFields([]); setFilterField(""); setFieldsLoading(true); setFieldError("");
    Promise.all([
      api.get(`/datasets/${datasetId}/profile?view=transformed`, { signal: controller.signal }),
      api.get(`/datasets/${datasetId}`, { signal: controller.signal }),
    ]).then(([profile, dataset]) => {
      setFields(profile.data.columns || []);
      setLoadedDatasetName(dataset.data.name || "");
    }).catch(err => {
      if (err.name !== "CanceledError" && err.name !== "AbortError") setFieldError(err.response?.data?.detail || "Dataset fields could not be loaded.");
    }).finally(() => { if (!controller.signal.aborted) setFieldsLoading(false); });
    return () => controller.abort();
  }, [datasetId, fieldReload]);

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
    const next = [...charts, { id, component_id: id, chart_type: "bar", x_axis: "", y_axis: "", aggregation: "avg", dataset_view: "transformed", title: "", title_mode: "auto", inherit_dashboard_theme: true }];
    pushUndo(next);
    setGrid(current => [...current, { i: id, x: 0, y: current.reduce((bottom, item) => Math.max(bottom, item.y + item.h), 0), w: 6, h: 8 }]);
  };
  const addText = () => {
    const id = crypto.randomUUID();
    pushUndo([...charts, { id, component_id: id, component_type: "text", chart_type: "table", title: "Section heading", text_content: "Add a heading or explanatory text", palette: paletteTheme.palette }]);
    setGrid(current => [...current, { i: id, x: 0, y: current.reduce((bottom, item) => Math.max(bottom, item.y + item.h), 0), w: 12, h: 2 }]);
  };
  const addKpi = () => {
    const id = crypto.randomUUID();
    pushUndo([...charts, { id, component_id: id, component_type: "kpi", chart_type: "kpi", kpi_metric: "row_count", aggregation: "count", dataset_view: "transformed", title: "Record Count", title_mode: "auto", inherit_dashboard_theme: true }]);
    setGrid(current => [...current, { i: id, x: 0, y: current.reduce((bottom, item) => Math.max(bottom, item.y + item.h), 0), w: 4, h: 4, minW: 2, minH: 3 }]);
  };
  const addSlicer = () => {
    const id = crypto.randomUUID();
    pushUndo([...charts, { id, component_id: id, component_type: "filter", title: "Dashboard filter", filter_config: { column: "", control: "auto", multiple: false, apply_to: "all", selected_components: [] } }]);
    setGrid(current => [...current, { i: id, x: 0, y: current.reduce((bottom, item) => Math.max(bottom, item.y + item.h), 0), w: 3, h: 3, minW: 2, minH: 2 }]);
  };
  const updateChart = useCallback((config, id) => {
    setCharts(prev => prev.map(chart => chart.id === id ? { ...chart, ...config } : chart));
  }, []);
  const handleLayoutChange = next => { if (presentationMode) return; setGrid(next); if (editMode) setDirty(true); };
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
  const removeComponent = id => {
    const nextCharts = charts.filter(chart => chart.id !== id).map(chart => chart.component_type === "filter"
      ? { ...chart, filter_config: { ...(chart.filter_config || {}), selected_components: (chart.filter_config?.selected_components || []).filter(componentId => componentId !== id) } }
      : chart);
    pushUndo(nextCharts);
    setGrid(current => current.filter(item => item.i !== id));
    setFilters(current => {
      const next = { ...current }; delete next[`slicer:${id}`];
      Object.entries(next).forEach(([key, selection]) => {
        if (selection?.apply_to) {
          const applyTo = selection.apply_to.filter(componentId => componentId !== id);
          if (selection.apply_scope === "selected" && !applyTo.length) delete next[key];
          else next[key] = { ...selection, apply_to: applyTo };
        }
      });
      return next;
    });
  };
  const handleChartInteract = (column, value) => { setFilters(previous => ({ ...previous, [column]: value })); setDirty(true); };
  const addFilter = () => {
    if (!filterField || filterValue === "") return;
    const numericField = ["integer", "decimal", "numeric_string"].includes(selectedFilterField?.semantic_type);
    let value = filterValue;
    if (["between", "in"].includes(filterOperator)) {
      value = filterOperator === "between" ? [filterValue, filterValue2] : filterValue.split(",").map(item => item.trim()).filter(Boolean);
      if (numericField) value = value.map(Number);
    } else if (numericField && ["gt", "lt", "gte", "lte"].includes(filterOperator)) value = Number(filterValue);
    setFilters(previous => ({ ...previous, [filterField]: { operator: filterOperator, value } }));
    setDirty(true);
  };
  const clearFilters = () => { setFilters({}); setDirty(true); };
  const selectedFilterField = fields.find(field => field.name === filterField);
  const categoryFilterOptions = selectedFilterField?.distribution?.values || [];
  const numericFilterField = ["integer", "decimal", "numeric_string"].includes(selectedFilterField?.semantic_type);
  const dateFilterField = selectedFilterField?.semantic_type === "datetime";
  const availableFilterOperators = dateFilterField
    ? [["eq", "is"], ["ne", "is not"], ["gt", "after"], ["gte", "on or after"], ["lt", "before"], ["lte", "on or before"], ["between", "between"]]
    : numericFilterField
      ? [["eq", "is"], ["ne", "is not"], ["gt", "greater than"], ["gte", "at least"], ["lt", "less than"], ["lte", "at most"], ["between", "between"], ["in", "is one of"]]
      : [["eq", "is"], ["ne", "is not"], ["contains", "contains text"], ["in", "is one of"]];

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
    if (!canvasRef.current || exportInProgress.current) return;
    exportInProgress.current = true;
    setExporting(true); setError(""); setNotice("");
    let exportHost;
    try {
      const { default: html2canvas } = await import("html2canvas");
      await nextPaint();
      await waitForDashboardCharts(canvasRef.current, { expectedComponentIds: charts.map(chart => String(chart.id)) });
      const source = canvasRef.current;
      const sourceWidth = Math.ceil(Math.max(source.scrollWidth, source.getBoundingClientRect().width));
      const sourceHeight = Math.ceil(Math.max(source.scrollHeight, source.getBoundingClientRect().height));

      exportHost = document.createElement("div");
      exportHost.className = "dashboard-export-host";
      const themedShell = document.createElement("section");
      themedShell.className = "dashboard-builder dashboard-export-shell";
      Object.entries(themeStyle).forEach(([key, value]) => themedShell.style.setProperty(key, value));
      themedShell.style.width = `${sourceWidth + 40}px`;
      themedShell.style.padding = "20px";
      const clone = source.cloneNode(true);
      clone.classList.add("dashboard-export-content");
      clone.style.width = `${sourceWidth}px`;
      clone.style.height = "auto";
      clone.style.overflow = "visible";
      clone.querySelectorAll(".dashboard-component-toolbar, .dashboard-chart-edit, .react-resizable-handle, .dashboard-empty-actions").forEach(node => node.remove());
      clone.querySelectorAll(".dashboard-text-component").forEach(block => {
        const title = block.querySelector("input");
        const content = block.querySelector("textarea");
        if (title) { const heading = document.createElement("h3"); heading.textContent = title.value; title.replaceWith(heading); }
        if (content) { const paragraph = document.createElement("p"); paragraph.textContent = content.value; content.replaceWith(paragraph); }
      });
      clone.querySelectorAll("button").forEach(button => button.remove());
      clone.querySelectorAll(".dashboard-description-editor").forEach(node => node.remove());
      const description = dashboardConfig.description || "Explore the measures and patterns available in the selected dataset.";
      if (description) {
        const brandDetails = clone.querySelector(".dashboard-brand-lockup > div");
        if (brandDetails && !brandDetails.querySelector("p")) { const paragraph = document.createElement("p"); paragraph.textContent = description; brandDetails.append(paragraph); }
      }
      const activeFilters = Object.entries(filters);
      if (activeFilters.length) {
        const summary = document.createElement("div");
        summary.className = "dashboard-active-filter-summary dashboard-export-filter-summary";
        summary.setAttribute("aria-label", "Active dashboard filters");
        const heading = document.createElement("strong"); heading.textContent = "Active filters"; summary.append(heading);
        activeFilters.forEach(([column, selection]) => {
          const operator = selection && typeof selection === "object" ? (selection.operator || "is") : "is";
          const value = selection && typeof selection === "object" ? selection.value : selection;
          const display = Array.isArray(value) ? value.join(" – ") : String(value ?? "");
          const item = document.createElement("span");
          item.textContent = `${selection?.column || column} ${operator} ${display}`;
          summary.append(item);
        });
        clone.querySelector(".dashboard-canvas-heading")?.after(summary);
      }
      themedShell.append(clone);
      exportHost.append(themedShell);
      document.body.append(exportHost);
      await waitForDashboardAssets(themedShell);
      const width = Math.ceil(Math.max(sourceWidth, clone.scrollWidth, clone.getBoundingClientRect().width));
      const height = Math.ceil(Math.max(sourceHeight, clone.scrollHeight, clone.getBoundingClientRect().height));
      const scale = getDashboardExportScale(width, height);

      const image = await html2canvas(clone, {
        useCORS: true,
        allowTaint: false,
        backgroundColor: themeStyle["--dash-bg"],
        scale,
        width,
        height,
        windowWidth: Math.max(document.documentElement.clientWidth, width + 40),
        windowHeight: Math.max(document.documentElement.clientHeight, height + 40),
        scrollX: 0,
        scrollY: 0,
        onclone: clonedDocument => {
          clonedDocument.querySelectorAll("*, *::before, *::after").forEach(node => {
            if (node.style) { node.style.animation = "none"; node.style.transition = "none"; }
          });
        },
      });
      if (!image.width || !image.height) throw new Error("The dashboard image renderer returned an empty image.");
      const blob = await new Promise(resolve => image.toBlob(resolve, "image/png"));
      if (!blob) throw new Error("The browser could not encode the rendered dashboard as PNG.");
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a"); link.href = url; link.download = downloadName(dashboardName); link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      setNotice(`Dashboard image exported at ${image.width} × ${image.height} pixels.`);
    } catch (exportError) {
      setError(`Dashboard PNG export was not completed: ${exportError.message || "A dashboard component could not be rendered."}`);
    } finally {
      exportHost?.remove();
      exportInProgress.current = false;
      setExporting(false);
    }
  };
  const enterPresentation = async () => {
    if (presentationMode) return;
    setError(""); setPresentationMode(true);
    try {
      const dashboard = dashboardRef.current;
      if (!dashboard?.requestFullscreen) throw new Error("Fullscreen is not supported by this browser.");
      await dashboard.requestFullscreen();
    } catch (requestError) {
      setError(`Browser fullscreen could not be opened. Presentation remains available in the dashboard window. ${requestError.message || ""}`.trim());
    }
  };
  const undo = () => { const previous = undoStack.at(-1); if (!previous) return; setRedoStack(stack => [...stack, { charts, grid }]); setCharts(previous.charts); setGrid(previous.grid); setUndoStack(stack => stack.slice(0, -1)); setDirty(true); };
  const redo = () => { const next = redoStack.at(-1); if (!next) return; setUndoStack(stack => [...stack, { charts, grid }]); setCharts(next.charts); setGrid(next.grid); setRedoStack(stack => stack.slice(0, -1)); setDirty(true); };
  const themeNames = THEME_NAMES;

  return <section ref={dashboardRef} className={`dashboard-builder ${presentationMode ? "is-presentation" : ""}`} style={themeStyle}>
    {presentationMode ? <header className="dashboard-presentation-header"><div>{BRANDING.logoUrl && <img src={BRANDING.logoUrl} alt="" />}<strong>{dashboardConfig.branding?.company_name || BRANDING.companyName}</strong><span>{theme.name || "Corporate Light"}</span></div><button type="button" className="btn btn-secondary" onClick={exitPresentation}>Exit presentation</button></header> : <header className="dashboard-builder-header"><div className="dashboard-title-block"><label className="dashboard-name-label">Dashboard title<input value={dashboardName} onChange={event => { setDashboardName(event.target.value); setDirty(true); }} disabled={!editMode} /></label><p>{dashboardConfig.purpose?.replaceAll("_", " ") || "Custom analytical dashboard"} · {dashboardConfig.industry_label || dashboardConfig.industry?.replaceAll("_", " ") || "General business"}{dirty && <span className="unsaved-badge">Unsaved changes</span>}</p><small className="dashboard-dataset-label">Dataset: <strong>{datasetName || loadedDatasetName || datasetId}</strong> · Current filters use the transformed view</small></div><div className="dashboard-header-actions">{initialData?.id && <button className="btn btn-secondary" onClick={loadReportRecommendations}>Recommended reports</button>}{initialData?.id && onCreateReport && <button className="btn btn-secondary" onClick={onCreateReport}>Create report</button>}<button className="btn btn-secondary" onClick={() => setEditMode(value => !value)}>{editMode ? "View mode" : "Edit dashboard"}</button><button className="btn btn-secondary" onClick={enterPresentation}>Present</button>{editMode && <button className="btn btn-primary" onClick={saveDashboard}>Save dashboard</button>}</div></header>}
    {exporting && <div className="dashboard-export-progress" role="status" aria-live="polite"><span className="dashboard-export-spinner" />Preparing the complete dashboard image…</div>}
    {error && <div className="dashboard-builder-message error" role="alert">{error}<button onClick={() => setError("")}>Dismiss</button></div>}{notice && <div className="dashboard-builder-message">{notice}<button onClick={() => setNotice("")}>Dismiss</button></div>}
    {!presentationMode && <div className="dashboard-controls">
      <label>Theme<select value={theme.name || "Corporate Light"} onChange={event => { setTheme(current => ({ ...current, name: event.target.value })); setDirty(true); }} disabled={!editMode}>{themeNames.map(name => <option key={name}>{name}</option>)}</select></label>
      {editMode && <label className="dashboard-company-label">Company display name<input value={dashboardConfig.branding?.company_name || BRANDING.companyName} onChange={event => { setDashboardConfig(current => ({ ...current, branding: { ...current.branding, company_name: event.target.value.slice(0, 100) } })); setDirty(true); }} /></label>}
      {theme.name === "Custom Company Theme" && editMode && <div className="custom-theme-controls">{[["accent", "Primary accent"], ["secondary", "Secondary accent"], ["background", "Dashboard background"], ["surface", "Card background"], ["text", "Text color"], ["border", "Border color"]].map(([key, label]) => <label key={key}>{label}<input aria-label={label} type="color" value={theme.custom?.[key] || DASHBOARD_THEMES["Custom Company Theme"][key] || "#172033"} onChange={event => { setTheme(current => ({ ...current, custom: { ...current.custom, [key]: event.target.value } })); setDirty(true); }} /></label>)}<label>Shadow<select value={theme.custom?.shadow || "soft"} onChange={event => { setTheme(current => ({ ...current, custom: { ...current.custom, shadow: event.target.value } })); setDirty(true); }}><option value="none">None</option><option value="soft">Soft</option><option value="medium">Medium</option></select></label><label>Typography<select value={theme.custom?.font_family || "system"} onChange={event => { setTheme(current => ({ ...current, custom: { ...current.custom, font_family: event.target.value } })); setDirty(true); }}><option value="system">System</option><option value="Inter">Inter</option><option value="Arial">Arial</option><option value="Georgia">Georgia</option></select></label>{dashboardColors.map((color, index) => <label key={`chart-${index}`}>Chart color {index + 1}<input aria-label={`Chart color ${index + 1}`} type="color" value={color} onChange={event => { const next = [...dashboardColors]; next[index] = event.target.value; setTheme(current => ({ ...current, custom: { ...current.custom, chart_palette: next } })); setDirty(true); }} /></label>)}</div>}
      {contrastWarning && <div className="dashboard-builder-message error" role="status">Custom text and background colors have a contrast ratio below 4.5:1. Choose higher-contrast colors for readable text.</div>}
      {editMode && <><button className="btn btn-secondary" onClick={addChart}>Add visualization</button><button className="btn btn-secondary" onClick={addKpi}>Add KPI</button><button className="btn btn-secondary" onClick={addSlicer}>Add filter / slicer</button><button className="btn btn-secondary" onClick={addText}>Add text</button><button className="btn btn-secondary" onClick={undo} disabled={!undoStack.length}>Undo</button><button className="btn btn-secondary" onClick={redo} disabled={!redoStack.length}>Redo</button></>}
      <button className="btn btn-secondary" onClick={exportPNG} disabled={exporting}>{exporting ? "Preparing PNG…" : "Export PNG"}</button>
    </div>}
    {!presentationMode && <section className="dashboard-filter-bar"><div className="filter-bar-title"><strong>Dashboard filters</strong><span>Applied to compatible charts and KPIs; chart-level filters are combined with these conditions.</span>{fieldsLoading && <span role="status">Loading dataset fields…</span>}{fieldError && <span className="dashboard-filter-error" role="alert">{fieldError} <button type="button" onClick={() => setFieldReload(value => value + 1)}>Retry fields</button></span>}{!fieldsLoading && !fieldError && !fields.length && <span>No compatible filter fields are available.</span>}</div>{canEdit && <div className="dashboard-filter-controls"><select aria-label="Filter field" value={filterField} onChange={event => { setFilterField(event.target.value); setFilterOperator("eq"); setFilterValue(""); setFilterValue2(""); }} disabled={fieldsLoading || Boolean(fieldError) || !fields.length}><option value="">Select a field</option>{fields.map(field => <option key={field.name} value={field.name}>{field.name} · {field.semantic_type}</option>)}</select><select aria-label="Filter operator" value={filterOperator} onChange={event => setFilterOperator(event.target.value)}>{availableFilterOperators.map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select>{selectedFilterField?.semantic_type === "boolean" ? <select aria-label="Filter value" value={filterValue} onChange={event => setFilterValue(event.target.value)}><option value="">Choose true or false</option><option value="true">True</option><option value="false">False</option></select> : ["categorical", "text"].includes(selectedFilterField?.semantic_type) && categoryFilterOptions.length && ["eq", "ne"].includes(filterOperator) ? <select aria-label="Filter value" value={filterValue} onChange={event => setFilterValue(event.target.value)}><option value="">Choose a value</option>{categoryFilterOptions.map(item => <option key={String(item.value)} value={String(item.value)}>{String(item.value)}</option>)}</select> : <input aria-label="Filter value" type={selectedFilterField?.semantic_type === "datetime" ? "date" : ["integer", "decimal", "numeric_string"].includes(selectedFilterField?.semantic_type) ? "number" : "text"} value={filterValue} onChange={event => setFilterValue(event.target.value)} placeholder={filterOperator === "in" ? "Value1, Value2" : "Value"} />}{filterOperator === "between" && <input aria-label="Filter upper value" type={dateFilterField ? "date" : numericFilterField ? "number" : "text"} value={filterValue2} onChange={event => setFilterValue2(event.target.value)} placeholder="To" />}<button className="btn btn-secondary" onClick={() => { if (!filterField || filterValue === "") { setError("Choose a filter field and enter a value before applying the filter."); return; } if (numericFilterField && ["gt", "gte", "lt", "lte", "between"].includes(filterOperator) && !Number.isFinite(Number(filterValue))) { setError("Enter a valid numeric filter value."); return; } if (numericFilterField && filterOperator === "between" && !Number.isFinite(Number(filterValue2))) { setError("Enter a valid upper numeric filter value."); return; } setError(""); addFilter(); }} disabled={fieldsLoading || !filterField}>Apply filter</button></div>}{Object.entries(filters).length > 0 && <div className={presentationMode ? "dashboard-active-filter-summary" : "active-filter-chips"}>{presentationMode ? Object.entries(filters).map(([column, item]) => <span key={column}>{item?.column || column} {item?.operator || "is"} {Array.isArray(item?.value) ? item.value.join(" – ") : item?.value ?? item}</span>) : <>{Object.entries(filters).map(([column, item]) => <button key={column} onClick={() => { const next = { ...filters }; delete next[column]; setFilters(next); setDirty(true); }}>{item?.column || column} {item?.operator || "is"} {Array.isArray(item?.value) ? item.value.join(" – ") : item?.value ?? item} ×</button>)}<button onClick={clearFilters}>Reset all</button></>}</div>}</section>}
    <div className="dashboard-canvas-frame" ref={canvasRef}>
      <div className="dashboard-canvas-heading"><div className="dashboard-brand-lockup">{BRANDING.logoUrl && <img src={BRANDING.logoUrl} alt={`${dashboardConfig.branding?.company_name || BRANDING.companyName} logo`} />}<div><strong>{dashboardConfig.branding?.company_name || BRANDING.companyName}</strong><span className="eyebrow">{dashboardConfig.audience_label || dashboardConfig.audience?.replaceAll("_", " ") || "Business workspace"}</span><h2>{dashboardName}</h2>{canEdit ? <textarea className="dashboard-description-editor" aria-label="Dashboard description" value={dashboardConfig.description || ""} maxLength={300} placeholder="Describe this dashboard" onChange={event => { setDashboardConfig(current => ({ ...current, description: event.target.value })); setDirty(true); }} /> : <p>{dashboardConfig.description || "Explore the measures and patterns available in the selected dataset."}</p>}</div></div><span className="dashboard-theme-pill">{theme.name || "Corporate Light"}</span></div>
      {presentationMode && Object.entries(filters).length > 0 && <div className="dashboard-active-filter-summary" aria-label="Active dashboard filters"><strong>Active filters</strong>{Object.entries(filters).map(([column, item]) => <span key={column}>{item?.column || column} {item?.operator || "is"} {Array.isArray(item?.value) ? item.value.join(" - ") : item?.value ?? item}</span>)}</div>}
      {charts.length === 0 ? <div className="dashboard-empty"><strong>Your dashboard canvas is empty</strong><p>{canEdit ? "Start with a dataset-driven guided blueprint or build this dashboard manually." : "No components have been saved to this dashboard."}</p>{canEdit && <div className="dashboard-empty-actions"><button className="btn btn-primary" onClick={onStartGuided}>Guided dashboard recommendations</button><button className="btn btn-secondary" onClick={addChart}>Add your first chart</button></div>}</div> : <div className="dashboard-grid-container" ref={resizeRef}><GridLayout className="dashboard-grid" layout={grid.length ? grid : charts.map((chart, index) => ({ i: chart.id, x: index % 2 * 6, y: Math.floor(index / 2) * 4, w: 6, h: chart.component_type === "kpi" ? 3 : 8 }))} cols={12} rowHeight={36} width={gridWidth} margin={[16, 16]} containerPadding={[0, 0]} onLayoutChange={handleLayoutChange} onDragStart={beginGridEdit} onDragStop={layout => completeGridEdit(layout)} onResizeStart={beginGridEdit} onResizeStop={layout => completeGridEdit(layout)} isDraggable={canEdit} isResizable={canEdit} draggableHandle=".dashboard-component-handle" compactType="vertical">
        {charts.map(chart => <article className={`dashboard-component ${chart.component_type === "kpi" ? "kpi-component" : ""} ${chart.component_type === "filter" ? "slicer-component" : ""}`} key={chart.id} data-grid={grid.find(item => item.i === chart.id)} data-component-id={chart.id} data-component-kind={chart.component_type === "text" ? "text" : chart.component_type === "filter" ? "filter" : "chart"} data-component-title={chart.title || chart.component_type || "Chart"} style={{ background: "var(--dash-surface)", borderColor: "var(--dash-border)" }}>
          {!presentationMode && <div className="dashboard-component-toolbar dashboard-component-handle"><span>{chart.title || chart.component_type || "Chart"}</span>{canEdit && <div><button title="Duplicate component" onClick={() => { const id = crypto.randomUUID(); pushUndo([...charts, { ...chart, id, component_id: id, title: `${chart.title || "Component"} copy` }]); setGrid(current => [...current, { ...(current.find(item => item.i === chart.id) || { x: 0, y: 0, w: 6, h: 8 }), i: id, y: current.reduce((bottom, item) => Math.max(bottom, item.y + item.h), 0) }]); }}>Duplicate</button><button title="Remove component" onClick={() => removeComponent(chart.id)}>Remove</button></div>}</div>}
          {chart.component_type === "text" ? <div className="dashboard-text-component">{canEdit ? <><input aria-label="Text block title" value={chart.title || ""} onChange={event => { updateChart({ title: event.target.value }, chart.id); setDirty(true); }} /><textarea aria-label="Text block content" value={chart.text_content || ""} onChange={event => { updateChart({ text_content: event.target.value }, chart.id); setDirty(true); }} /></> : <><h3>{chart.title}</h3><p>{chart.text_content}</p></>}</div> : chart.component_type === "filter" ? <DashboardSlicer chart={chart} charts={charts} fields={fields} filters={filters} canEdit={canEdit} onUpdate={patch => { updateChart(patch, chart.id); setDirty(true); }} onValueChange={selection => { setFilters(current => { const next = { ...current }; if (selection == null) delete next[`slicer:${chart.id}`]; else next[`slicer:${chart.id}`] = selection; return next; }); setDirty(true); }} /> : <Suspense fallback={<div className="dashboard-component-state">Loading chart…</div>}><ChartBuilder datasetId={datasetId} datasetName={datasetName || loadedDatasetName} chartId={chart.id} filters={filters} initialConfig={chart} dashboardPalette={chart.inherit_dashboard_theme || !chart.palette ? dashboardPalette : undefined} dashboardColors={dashboardColors} onUpdate={updateChart} onDirty={() => setDirty(true)} onInteract={handleChartInteract} dashboardMode allowEdit={canEdit} isExporting={exporting} /></Suspense>}
        </article>)}
      </GridLayout></div>}
    </div>
    {!presentationMode && reportRecommendations.length > 0 && <section className="report-recommendations"><div><span className="eyebrow">PHASE 5 FOUNDATION</span><h3>Recommended report blueprints</h3><p>These suggestions reflect this saved dashboard. Report generation and export are not available in this phase.</p></div><div className="report-blueprint-grid">{reportRecommendations.map(item => <article key={item.type}><strong>{item.title}</strong><p>{item.explanation}</p><small>Suggested sections: {item.sections.join(" · ")}</small><small>Orientation: {item.orientation}</small>{item.limitations.map(limitation => <small key={limitation}>{limitation}</small>)}</article>)}</div></section>}
  </section>;
}

export default Dashboard;
