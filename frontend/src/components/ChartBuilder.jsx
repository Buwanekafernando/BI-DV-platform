import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import {
  Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, ComposedChart, Funnel, FunnelChart,
  LabelList, Legend, Line, LineChart, Pie, PieChart, ReferenceLine, ResponsiveContainer,
  Scatter, ScatterChart, Tooltip, Treemap, XAxis, YAxis, ZAxis,
} from "recharts";
import api from "../services/api";
import { CHART_THEMES, CHART_TYPES, OBJECTIVES } from "./chartThemes";
import { createChartTitle, isLegacyGeneratedChartTitle } from "../utils/chartTitle";
import "./ChartBuilder.css";

const AGGREGATIONS = [["sum", "Sum"], ["avg", "Average"], ["median", "Median"], ["min", "Minimum"], ["max", "Maximum"], ["count", "Count"], ["distinct_count", "Distinct count"], ["std", "Std. deviation"], ["percent_of_total", "% of total"], ["none", "No aggregation"]];
const DIMENSION_CHARTS = new Set(["bar", "horizontal_bar", "grouped_bar", "stacked_bar", "stacked_bar_100", "line", "area", "stacked_area", "combo", "dual_axis", "pie", "donut", "treemap", "funnel", "waterfall", "target_actual", "pivot_table", "box_plot"]);
const SERIES_CHARTS = new Set(["grouped_bar", "stacked_bar", "stacked_bar_100", "stacked_area", "pivot_table"]);
const NUMBER_FORMATS = ["number", "currency", "percent"];

function safeFilename(value) { return (value || "chart").replace(/[^\w.-]+/g, "_").slice(0, 80) || "chart"; }
function saveBlob(blob, filename) { const url = URL.createObjectURL(blob); const link = document.createElement("a"); link.href = url; link.download = filename; link.click(); URL.revokeObjectURL(url); }
function csvCell(value) { let text = value == null ? "" : String(value); if (typeof value === "string" && /^[\s]*[=+@-]/.test(text)) text = `'${text}`; return `"${text.replaceAll('"', '""')}"`; }
function formatValue(value, format = {}) {
  if (typeof value !== "number" || !Number.isFinite(value)) return value == null ? "—" : String(value);
  const decimals = Math.max(0, Math.min(8, Number(format.decimals ?? 2)));
  if (format.type === "currency") return new Intl.NumberFormat(undefined, { style: "currency", currency: format.currency || "LKR", maximumFractionDigits: decimals }).format(value);
  if (format.type === "percent") return `${(format.percent_points ? value : value * 100).toFixed(decimals)}%`;
  if (format.abbreviate && Math.abs(value) >= 1_000_000) return `${(value / 1_000_000).toFixed(decimals)}M`;
  if (format.abbreviate && Math.abs(value) >= 1_000) return `${(value / 1_000).toFixed(decimals)}K`;
  return value.toLocaleString(undefined, { maximumFractionDigits: decimals });
}

function BoxPlot({ data, color }) {
  if (!data.length) return null;
  const width = Math.max(420, data.length * 85); const height = 290; const values = data.flatMap(row => [row.min, row.max]).filter(Number.isFinite);
  const low = Math.min(...values); const high = Math.max(...values); const span = high - low || 1; const y = v => height - 44 - ((v - low) / span) * (height - 86);
  return <div className="viz-scroll"><svg width={width} height={height} role="img" aria-label="Box plot"><line x1="40" x2={width - 15} y1={height - 44} y2={height - 44} stroke="#CBD5E1" />{data.map((d, i) => { const cx = 70 + i * 85; return <g key={d.category}><line x1={cx} x2={cx} y1={y(d.min)} y2={y(d.max)} stroke={color} strokeWidth="2"/><line x1={cx - 8} x2={cx + 8} y1={y(d.min)} y2={y(d.min)} stroke={color}/><line x1={cx - 8} x2={cx + 8} y1={y(d.max)} y2={y(d.max)} stroke={color}/><rect x={cx - 18} y={y(d.q3)} width="36" height={Math.max(2, y(d.q1) - y(d.q3))} fill={`${color}33`} stroke={color}/><line x1={cx - 18} x2={cx + 18} y1={y(d.median)} y2={y(d.median)} stroke={color} strokeWidth="2"/><text x={cx} y={height - 18} textAnchor="middle" fontSize="10" fill="#475569">{String(d.category).slice(0, 10)}</text></g>; })}</svg></div>;
}

function ChartBuilder({ datasetId, datasetName, chartId, onUpdate, onDirty, initialConfig, filters: externalFilters, onInteract, dashboardMode = false, allowEdit = true, dashboardPalette, dashboardColors, isExporting = false }) {
  const hydrated = useRef(false); const requestId = useRef(0); const canvasRef = useRef(null);
  const [fields, setFields] = useState([]); const [measures, setMeasures] = useState([]); const [search, setSearch] = useState("");
  const [fieldsLoading, setFieldsLoading] = useState(Boolean(datasetId)); const [loadedDatasetName, setLoadedDatasetName] = useState("");
  const [config, setConfig] = useState(() => ({ version: 1, chart_type: "bar", dataset_view: "transformed", aggregation: "avg", secondary_aggregation: "avg", x_axis: "", y_axis: "", series: "", title: "", subtitle: "", palette: "Corporate Blue", colors: {}, filters: [], sort_order: "desc", top_n: 20, bins: 20, settings: {}, ...(initialConfig || {}) }));
  const [recommendations, setRecommendations] = useState([]); const [objective, setObjective] = useState(""); const [rows, setRows] = useState([]); const [warnings, setWarnings] = useState([]); const [metadata, setMetadata] = useState({});
  const [loading, setLoading] = useState(false); const [recommendationLoading, setRecommendationLoading] = useState(false); const [error, setError] = useState(""); const [chartDataError, setChartDataError] = useState(""); const [activeTab, setActiveTab] = useState("recommendations");
  const [filterColumn, setFilterColumn] = useState(""); const [filterOperator, setFilterOperator] = useState("eq"); const [filterValue, setFilterValue] = useState(""); const [filterValue2, setFilterValue2] = useState("");
  const [compact, setCompact] = useState(Boolean(dashboardMode));
  const [renderedSignature, setRenderedSignature] = useState("");

  useEffect(() => {
    if (initialConfig && !hydrated.current) { setConfig(prev => ({ ...prev, ...initialConfig, title_mode: initialConfig.title_mode || (isLegacyGeneratedChartTitle(initialConfig) ? "auto" : "custom"), series: initialConfig.series || initialConfig.sub_group || "", settings: { ...prev.settings, ...(initialConfig.settings || {}) }, colors: initialConfig.colors || {} })); hydrated.current = true; }
  }, [initialConfig]);

  useEffect(() => {
    if (!initialConfig?.palette && dashboardPalette) setConfig(previous => ({ ...previous, palette: dashboardPalette, custom_palette: dashboardPalette === "Custom" ? dashboardColors : previous.custom_palette }));
  }, [dashboardPalette, dashboardColors, initialConfig?.palette]);

  useEffect(() => {
    if (!datasetId) return undefined;
    const controller = new AbortController();
    setFields([]); setMeasures([]); setRows([]); setError(""); setChartDataError(""); setFieldsLoading(true);
    Promise.all([
      api.get(`/datasets/${datasetId}/profile`, { params: { view: config.dataset_view }, signal: controller.signal }),
      api.get(`/datasets/${datasetId}`, { signal: controller.signal }),
    ])
      .then(([profile, dataset]) => {
        setFields(profile.data.columns || []);
        setLoadedDatasetName(dataset.data.name || "");
        try { setMeasures(dataset.data.measures ? JSON.parse(dataset.data.measures) : []); }
        catch { setMeasures([]); setError("Saved calculated measures could not be parsed. Review them in Data Modeling."); }
      })
      .catch(err => { if (err.name !== "CanceledError" && err.name !== "AbortError") setError(err.response?.data?.detail || "Dataset fields could not be loaded."); })
      .finally(() => { if (!controller.signal.aborted) setFieldsLoading(false); });
    return () => controller.abort();
  }, [datasetId, config.dataset_view]);

  useEffect(() => {
    if (!datasetId) { setFields([]); setMeasures([]); setFieldsLoading(false); }
  }, [datasetId]);

  useEffect(() => {
    if (!dashboardMode || compact) return undefined;
    const closeOnEscape = event => { if (event.key === "Escape") setCompact(true); };
    window.addEventListener("keydown", closeOnEscape);
    return () => window.removeEventListener("keydown", closeOnEscape);
  }, [dashboardMode, compact]);

  const loadRecommendations = useCallback(async (signal) => {
    if (!datasetId) return;
    setRecommendationLoading(true);
    try { const response = await api.get(`/charts/${datasetId}/recommendations`, { params: { objective: objective || undefined, view: config.dataset_view }, signal }); setRecommendations(response.data.recommendations || []); }
    catch (err) { if (err.name !== "CanceledError" && err.name !== "AbortError") setError(err.response?.data?.detail || "Chart recommendations could not be generated."); }
    finally { setRecommendationLoading(false); }
  }, [datasetId, objective, config.dataset_view]);

  useEffect(() => { const controller = new AbortController(); loadRecommendations(controller.signal); return () => controller.abort(); }, [loadRecommendations]);

  const effectiveFilters = useMemo(() => {
    const own = [...(config.filters || [])];
    Object.entries(externalFilters || {}).forEach(([column, selection]) => own.push(selection && typeof selection === "object" && "operator" in selection ? { column, ...selection } : { column, operator: "eq", value: selection }));
    return own;
  }, [config.filters, externalFilters]);

  const requestSignature = useMemo(() => JSON.stringify({ datasetId, config, filters: effectiveFilters }), [datasetId, config, effectiveFilters]);
  const generatedTitle = createChartTitle(config, fields);
  useEffect(() => {
    if (config.title_mode === "auto" && config.title !== generatedTitle) setConfig(previous => ({ ...previous, title: generatedTitle }));
  }, [config.title, config.title_mode, generatedTitle]);

  const refreshChart = useCallback(async (signal) => {
    if (!datasetId) { setRows([]); setMetadata({}); setRenderedSignature(requestSignature); return; }
    const type = config.chart_type;
    if (type !== "heatmap" && type !== "table" && !(type === "kpi" && config.kpi_metric === "row_count") && !config.y_axis) { setRows([]); setMetadata({}); setLoading(false); setChartDataError(""); setRenderedSignature(requestSignature); return; }
    if (DIMENSION_CHARTS.has(type) && !["kpi", "gauge", "box_plot"].includes(type) && !config.x_axis) { setRows([]); setMetadata({}); setLoading(false); setChartDataError(""); setRenderedSignature(requestSignature); return; }
    if (["scatter", "bubble"].includes(type) && !config.x_axis) { setRows([]); setMetadata({}); setLoading(false); setChartDataError(""); setRenderedSignature(requestSignature); return; }
    const current = ++requestId.current; setLoading(true); setError(""); setChartDataError("");
    try {
      const payload = { ...config, filters: effectiveFilters, top_n: Number(config.top_n || 20), bins: Number(config.bins || 20), limit: type === "scatter" || type === "bubble" ? 2000 : 500 };
      const response = await api.post(`/charts/${datasetId}/data`, payload, { signal });
      if (current !== requestId.current) return;
      setRows(response.data.data || []); setWarnings(response.data.warnings || []); setMetadata(response.data.metadata || {}); setRenderedSignature(requestSignature);
    } catch (err) { if (err.name !== "CanceledError" && err.name !== "AbortError" && current === requestId.current) { const message = err.response?.data?.detail || "Chart data could not be generated."; setRows([]); setError(message); setChartDataError(message); setRenderedSignature(requestSignature); } }
    finally { if (current === requestId.current) setLoading(false); }
  }, [datasetId, config, effectiveFilters, requestSignature]);

  useEffect(() => { const controller = new AbortController(); const timer = setTimeout(() => refreshChart(controller.signal), 160); return () => { clearTimeout(timer); controller.abort(); }; }, [refreshChart]);

  useEffect(() => {
    if (!onUpdate) return;
    onUpdate({ ...config, sub_group: config.series || "", secondary_y_axis: config.secondary_y_axis || "" }, chartId);
  }, [config, onUpdate, chartId]);

  const update = (key, value) => { onDirty?.(); setConfig(prev => ({ ...prev, [key]: value })); };
  const updateSetting = (key, value) => { onDirty?.(); setConfig(prev => ({ ...prev, settings: { ...prev.settings, [key]: value } })); };
  const palette = config.palette === "Custom" && config.custom_palette?.length ? config.custom_palette : (CHART_THEMES[config.palette] || CHART_THEMES["Corporate Blue"]);
  const visibleFields = fields.filter(field => field.name.toLowerCase().includes(search.toLowerCase()));
  const isTable = ["table", "summary_table", "pivot_table"].includes(config.chart_type);
  const numberFieldOptions = fields.filter(field => ["integer", "decimal", "numeric_string"].includes(field.semantic_type) && !field.is_potential_identifier && !field.is_constant);
  const dimensionFieldOptions = fields.filter(field => !field.is_potential_identifier && !field.is_constant && field.semantic_type !== "identifier");
  const xAxisOptions = ["scatter", "bubble"].includes(config.chart_type) ? numberFieldOptions : dimensionFieldOptions;
  const chartLabel = CHART_TYPES.find(([key]) => key === config.chart_type)?.[1] || config.chart_type;
  const displayTitle = config.title_mode === "auto" ? generatedTitle : (config.title || generatedTitle);
  const exportState = renderedSignature !== requestSignature || loading ? "loading" : chartDataError ? "error" : rows.length ? "ready" : "empty";
  const measureLabel = measures.find(item => item.name === config.y_axis)?.name || config.y_axis;
  const allNumericKeys = rows.length ? Object.keys(rows[0]).filter(key => key !== "category" && typeof rows[0][key] === "number") : [];
  const valueFormat = { ...config.format, percent_points: config.aggregation === "percent_of_total" || config.chart_type === "stacked_bar_100" };
  const stableColor = key => { let hash = 0; for (const character of String(key)) hash = (hash * 31 + character.charCodeAt(0)) >>> 0; return palette[hash % palette.length]; };
  const colorFor = key => config.colors?.[key] || stableColor(key);
  const conditionalColor = (value, category) => {
    const rule = config.conditional_formatting || {};
    if (rule.type === "positive_negative" && typeof value === "number") return value >= 0 ? rule.positive_color || "#059669" : rule.negative_color || "#BE123C";
    if (rule.type === "threshold" && typeof value === "number" && Number.isFinite(Number(rule.threshold))) return value >= Number(rule.threshold) ? rule.above_color || "#059669" : rule.below_color || "#BE123C";
    if (rule.type === "category" && category && config.colors?.[String(category)]) return config.colors[String(category)];
    return colorFor(String(category ?? "value"));
  };
  const formattedTooltip = ({ active, payload, label }) => active && payload?.length ? <div className="viz-tooltip"><strong>{String(label ?? payload[0]?.name ?? "")}</strong>{payload.map(item => <div key={item.dataKey}><i style={{ background: item.color }} />{item.name}: {formatValue(Number(item.value), valueFormat)}</div>)}</div> : null;
  const fieldSelect = (label, key, choices = fields) => <label className="viz-control"><span>{label}</span><select disabled={fieldsLoading || choices.length === 0} value={config[key] || ""} onChange={event => update(key, event.target.value)}><option value="">{fieldsLoading ? "Loading fields…" : choices.length ? "Select field" : "No compatible fields"}</option>{choices.map(field => <option key={field.name} value={field.name}>{field.name}{field.semantic_type === "calculated measure" ? " · calculated measure" : ""}</option>)}</select></label>;

  const applyRecommendation = recommendation => {
    onDirty?.();
    setConfig(prev => ({ ...prev, ...(recommendation.configuration || {}), title: recommendation.suggested_title || prev.title, title_mode: "auto", series: recommendation.series || "", colors: prev.colors || {} }));
    setActiveTab("configure");
  };
  const addFilter = () => {
    if (!filterColumn || filterValue === "") return;
    const selected = fields.find(field => field.name === filterColumn);
    const parseValue = value => selected && ["integer", "decimal", "numeric_string"].includes(selected.semantic_type) ? Number(value) : value;
    if (filterOperator === "between" && filterValue2 === "") return;
    const value = filterOperator === "between" ? [parseValue(filterValue), parseValue(filterValue2)] : parseValue(filterValue);
    update("filters", [...(config.filters || []), { column: filterColumn, operator: filterOperator, value }]);
    setFilterValue(""); setFilterValue2("");
  };

  const exportCsv = () => {
    if (!rows.length) return;
    const headers = Object.keys(rows[0]); const content = [headers.map(csvCell).join(","), ...rows.map(row => headers.map(header => csvCell(row[header])).join(","))].join("\r\n");
    saveBlob(new Blob(["\uFEFF", content], { type: "text/csv;charset=utf-8" }), `${safeFilename(config.title)}-chart-data.csv`);
  };
  const exportSvg = () => {
    const svg = canvasRef.current?.querySelector("svg"); if (!svg) return;
    const copy = svg.cloneNode(true); copy.setAttribute("xmlns", "http://www.w3.org/2000/svg");
    const title = document.createElementNS("http://www.w3.org/2000/svg", "text"); title.setAttribute("x", "12"); title.setAttribute("y", "22"); title.setAttribute("fill", "#172033"); title.setAttribute("font-size", "16"); title.setAttribute("font-weight", "700"); title.textContent = config.title || "Chart"; copy.insertBefore(title, copy.firstChild);
    saveBlob(new Blob([new XMLSerializer().serializeToString(copy)], { type: "image/svg+xml;charset=utf-8" }), `${safeFilename(config.title)}.svg`);
  };
  const exportPng = async () => { if (!canvasRef.current) return; const { default: html2canvas } = await import("html2canvas"); const canvas = await html2canvas(canvasRef.current, { backgroundColor: config.settings?.background || "#ffffff", scale: 2 }); canvas.toBlob(blob => blob && saveBlob(blob, `${safeFilename(config.title)}.png`)); };

  const renderChart = () => {
    const type = config.chart_type; const pointType = ["scatter", "bubble"].includes(type);
    const axisX = type === "histogram" ? "bin" : type === "heatmap" ? "x" : type === "box_plot" ? "category" : type === "waterfall" || type === "funnel" || type === "treemap" ? "category" : type === "kpi" || type === "gauge" ? null : "category";
    if (["table", "summary_table", "pivot_table"].includes(type)) {
      const columns = rows.length ? Object.keys(rows[0]) : [];
      return <div className="viz-table-wrap"><table className="viz-data-table"><thead><tr>{columns.map(key => <th key={key}>{key}</th>)}</tr></thead><tbody>{rows.slice(0, 300).map((row, i) => <tr key={i}>{columns.map(key => <td key={key}>{formatValue(row[key], config.format)}</td>)}</tr>)}</tbody></table></div>;
    }
    if (type === "box_plot") return <BoxPlot data={rows} color={palette[0]} />;
    if (type === "heatmap") {
      const size = Math.max(2, Math.round(Math.sqrt(rows.length)));
      return <div className="viz-heatmap" style={{ gridTemplateColumns: `repeat(${size}, minmax(48px, 1fr))` }}>{rows.map((cell, i) => { const intensity = Math.min(1, Math.abs(cell.value || 0)); const positive = (cell.value || 0) >= 0; const backgroundColor = positive ? `rgba(13,148,136,${0.1 + intensity * 0.8})` : `rgba(190,24,93,${0.1 + intensity * 0.8})`; return <div key={`${cell.x}-${cell.y}-${i}`} title={`${cell.x} × ${cell.y}: ${Number(cell.value).toFixed(3)}`} style={{ backgroundColor, color: intensity > .55 ? "white" : "#0F172A" }}>{Number(cell.value).toFixed(2)}<small>{cell.x} / {cell.y}</small></div>; })}</div>;
    }
    if (["kpi", "gauge"].includes(type)) { const value = rows[0]?.value; const target = rows[0]?.target ?? Number(config.target_value || 0); const pct = target > 0 ? Math.max(0, Math.min(100, value / target * 100)) : 0; return <div className="viz-kpi"><div className="viz-kpi-value">{formatValue(value, config.format)}</div><span>{config.kpi_metric === "row_count" ? "records" : `${config.aggregation} of ${measureLabel || "selected measure"}`}</span>{type === "gauge" && <div className="viz-gauge"><div style={{ width: `${pct}%` }} /></div>}{type === "gauge" && <small>{target ? `${pct.toFixed(1)}% of user-defined target` : "Configure a positive target value"}</small>}</div>; }
    if (type === "pie" || type === "donut") return <ResponsiveContainer width="100%" height="100%"><PieChart><Tooltip content={formattedTooltip}/><Legend verticalAlign={config.legend?.position === "top" ? "top" : "bottom"} /> <Pie data={rows} dataKey="value" nameKey="category" innerRadius={type === "donut" ? "52%" : 0} outerRadius="76%" label={Boolean(config.data_labels?.visible)} isAnimationActive={!isExporting} onClick={point => onInteract?.(config.x_axis, point.category)}>{rows.map((row, i) => <Cell key={`${row.category}-${i}`} fill={config.colors?.[String(row.category)] || palette[i % palette.length]}/>)}</Pie></PieChart></ResponsiveContainer>;
    if (type === "treemap") return <ResponsiveContainer width="100%" height="100%"><Treemap isAnimationActive={!isExporting} data={rows.map(row => ({ ...row, name: row.category, size: Math.max(0, row.value) }))} dataKey="size" stroke="#fff" content={<TreemapCell palette={palette}/>} /></ResponsiveContainer>;
    if (type === "funnel") return <ResponsiveContainer width="100%" height="100%"><FunnelChart><Tooltip content={formattedTooltip}/><Funnel data={rows} dataKey="value" nameKey="category" isAnimationActive={!isExporting}>{rows.map((row, i) => <Cell key={row.category} fill={config.colors?.[String(row.category)] || palette[i % palette.length]}/>)}<LabelList dataKey="category" position="right"/></Funnel></FunnelChart></ResponsiveContainer>;
    if (pointType) return <ResponsiveContainer width="100%" height="100%"><ScatterChart><CartesianGrid strokeDasharray="3 3"/><XAxis type="number" dataKey="x" name={config.x_axis} label={{ value: config.axes?.x_title || config.x_axis, position: "insideBottom", offset: -8 }}/><YAxis type="number" dataKey="y" name={config.y_axis} label={{ value: config.axes?.y_title || config.y_axis, angle: -90, position: "insideLeft" }}/>{type === "bubble" && <ZAxis type="number" dataKey="size" range={[50, 500]} /> }<Tooltip content={formattedTooltip} cursor={{ strokeDasharray: "3 3" }}/><Scatter isAnimationActive={!isExporting} data={rows} fill={palette[0]} onClick={point => onInteract?.(config.x_axis, point?.payload?.x)}/></ScatterChart></ResponsiveContainer>;
    if (type === "waterfall") return <ResponsiveContainer width="100%" height="100%"><BarChart data={rows}><CartesianGrid strokeDasharray="3 3"/><XAxis dataKey="category"/><YAxis/><Tooltip content={formattedTooltip}/><Legend/><Bar isAnimationActive={!isExporting} dataKey="start" stackId="wf" fill="transparent" name="Start"/><Bar isAnimationActive={!isExporting} dataKey="increase" stackId="wf" fill="#059669" name="Increase"/><Bar isAnimationActive={!isExporting} dataKey="decrease" stackId="wf" fill="#BE123C" name="Decrease"/></BarChart></ResponsiveContainer>;
    if (type === "histogram") return <ResponsiveContainer width="100%" height="100%"><BarChart data={rows}><CartesianGrid strokeDasharray="3 3"/><XAxis dataKey="bin"/><YAxis/><Tooltip content={formattedTooltip}/><Bar isAnimationActive={!isExporting} dataKey="count" fill={palette[0]}>{rows.map(row => <Cell key={row.bin} fill={colorFor("count")}/>)}</Bar></BarChart></ResponsiveContainer>;
    const referenceValues = rows.map(row => row.value).filter(value => typeof value === "number" && Number.isFinite(value));
    const referenceMethod = config.reference_line?.method;
    const automaticReference = referenceMethod === "mean" && referenceValues.length ? referenceValues.reduce((sum, value) => sum + value, 0) / referenceValues.length : referenceMethod === "median" && referenceValues.length ? [...referenceValues].sort((left, right) => left - right)[Math.floor(referenceValues.length / 2)] : null;
    const referenceValue = config.reference_line?.value ?? automaticReference;
    const horizontal = type === "horizontal_bar";
    const common = <><CartesianGrid strokeDasharray="3 3" vertical={false} horizontal={config.axes?.gridlines !== false}/>{config.axes?.x_visible !== false && <XAxis dataKey={horizontal ? undefined : axisX} type={horizontal ? "number" : undefined} domain={horizontal && config.axes?.x_domain ? config.axes.x_domain : undefined} tick={{ fontSize: Number(config.axes?.font_size || 11), fill: config.axes?.font_color || "#475569" }} angle={Number(config.axes?.x_rotation || 0)} textAnchor={Number(config.axes?.x_rotation || 0) ? "end" : "middle"} height={Number(config.axes?.x_rotation || 0) ? 70 : 42} label={config.axes?.x_title ? { value: config.axes.x_title, position: "insideBottom", offset: -8 } : undefined}/>} {config.axes?.y_visible !== false && <YAxis yAxisId="left" dataKey={horizontal ? "category" : undefined} type={horizontal ? "category" : undefined} width={horizontal ? 110 : 60} domain={config.axes?.y_domain || undefined} tickFormatter={value => formatValue(value, valueFormat)} label={config.axes?.y_title ? { value: config.axes.y_title, angle: -90, position: "insideLeft" } : undefined}/>} {["combo", "dual_axis"].includes(type) && <YAxis yAxisId="right" orientation="right"/>}<Tooltip content={formattedTooltip}/>{config.legend?.visible !== false && <Legend verticalAlign={config.legend?.position === "top" ? "top" : config.legend?.position === "middle" ? "middle" : "bottom"} />}{referenceValue != null && (horizontal ? <ReferenceLine x={Number(referenceValue)} xAxisId={0} stroke="#B91C1C" strokeDasharray="6 4" label={config.reference_line?.label || referenceMethod || "Reference"}/> : <ReferenceLine y={Number(referenceValue)} yAxisId="left" stroke="#B91C1C" strokeDasharray="6 4" label={config.reference_line?.label || referenceMethod || "Reference"}/>)}</>;
    if (["line", "area", "stacked_area", "combo", "dual_axis"].includes(type)) { const Chart = type === "area" || type === "stacked_area" ? AreaChart : ["combo", "dual_axis"].includes(type) ? ComposedChart : LineChart; return <ResponsiveContainer width="100%" height="100%"><Chart data={rows}>{common}{["combo", "dual_axis"].includes(type) ? <><Bar isAnimationActive={!isExporting} yAxisId="left" dataKey="value" fill={colorFor("value")} name={measureLabel}/><Line isAnimationActive={!isExporting} yAxisId="right" type="monotone" dataKey="secondary_value" stroke={colorFor(config.secondary_y_axis)} name={config.secondary_y_axis}/></> : rows.length && allNumericKeys.map(key => type === "area" || type === "stacked_area" ? <Area isAnimationActive={!isExporting} key={key} type="monotone" dataKey={key} stroke={colorFor(key)} fill={colorFor(key)} fillOpacity={Number(config.settings?.area_opacity ?? .24)} stackId={type === "stacked_area" ? "area" : undefined}/> : <Line isAnimationActive={!isExporting} key={key} type="monotone" dataKey={key} stroke={colorFor(key)} strokeWidth={Number(config.settings?.line_width || 2)} dot={Boolean(config.settings?.markers)} name={key === "value" ? measureLabel : key}/> )}</Chart></ResponsiveContainer>; }
    const Chart = BarChart;
    const keys = type === "target_actual" ? ["actual", "target"] : type === "waterfall" ? ["increase", "decrease"] : allNumericKeys;
    return <ResponsiveContainer width="100%" height="100%"><Chart data={rows} layout={horizontal ? "vertical" : "horizontal"} onClick={event => { const row = event?.activePayload?.[0]?.payload; if (row && config.x_axis) onInteract?.(config.x_axis, row.category); }}>{common}{keys.map(key => <Bar isAnimationActive={!isExporting} key={key} dataKey={key} fill={colorFor(key)} name={key === "value" ? measureLabel : key} stackId={type === "stacked_bar" || type === "stacked_bar_100" ? "stack" : undefined} onClick={event => config.x_axis && onInteract?.(config.x_axis, event?.category)}>{(type === "bar" || type === "horizontal_bar") && rows.map(row => <Cell key={`${row.category}-${key}`} fill={conditionalColor(row[key], row.category)}/>)}{config.data_labels?.visible && <LabelList dataKey={key} position={horizontal ? "right" : "top"}/>}</Bar>)}</Chart></ResponsiveContainer>;
  };

  if (dashboardMode && compact) return <div className="dashboard-chart-compact">
    <div ref={canvasRef} className="viz-canvas dashboard-viz-canvas" data-export-state={exportState} data-export-error={chartDataError} style={{ background: config.settings?.background || "var(--dash-surface, #fff)", color: config.settings?.font_color || "var(--dash-text, #0F172A)" }}>
      <div className="viz-canvas-title"><div><h3>{displayTitle || "Chart"}</h3>{config.subtitle && <p>{config.subtitle}</p>}</div><span>{chartLabel}</span></div>
      {loading ? <div className="viz-state">Loading chart data…</div> : error ? <div className="viz-state viz-error">{error}</div> : !rows.length ? <div className="viz-state">No chart data is available for this configuration.</div> : <div className="viz-renderer">{renderChart()}</div>}
      {warnings.map(warning => <div className="viz-inline-warning" key={warning}>{warning}</div>)}
    </div>
    {allowEdit && <button className="dashboard-chart-edit" onClick={() => { setCompact(false); setActiveTab("configure"); }}>Edit visualization</button>}
  </div>;

  const studio = <div className="visualization-studio">
    <header className="viz-header"><div><div className="viz-eyebrow">DATA VISUALIZATION STUDIO</div><h2>{displayTitle || "Visualization Studio"}</h2><p>Dataset: <strong>{datasetName || loadedDatasetName || datasetId}</strong> · {config.dataset_view === "original" ? "Original uploaded data" : "Approved transformed data"}</p></div><div className="viz-header-actions"><select aria-label="Dataset version" value={config.dataset_view} onChange={event => update("dataset_view", event.target.value)}><option value="transformed">Approved transformed data</option><option value="original">Original uploaded data</option></select>{dashboardMode && <button type="button" onClick={() => setCompact(true)}>Done editing</button>}<button type="button" onClick={exportCsv} disabled={!rows.length}>Export data CSV</button><button type="button" onClick={exportSvg} disabled={!rows.length || isTable}>Export SVG</button><button type="button" onClick={exportPng} disabled={!rows.length}>Export PNG</button></div></header>
    <div className="viz-studio-grid">
      <aside className="viz-panel viz-fields"><div className="viz-panel-head"><h3>Fields</h3><span>{fieldsLoading ? "Loading…" : `${fields.length} columns`}</span></div><input aria-label="Search dataset fields" placeholder="Search fields" value={search} onChange={event => setSearch(event.target.value)}/><div className="viz-field-list">{fieldsLoading ? <div className="viz-state" role="status">Loading fields for {datasetName || loadedDatasetName || "selected dataset"}…</div> : fields.length ? visibleFields.map(field => <button type="button" className="viz-field" key={field.name} onClick={() => update(["categorical", "boolean", "datetime", "text"].includes(field.semantic_type) ? "x_axis" : "y_axis", field.name)}><span className="viz-field-icon">{["integer", "decimal", "numeric_string"].includes(field.semantic_type) ? "#" : field.semantic_type === "datetime" ? "◷" : "Aa"}</span><span><strong>{field.name}</strong><small>{field.semantic_type} · {field.unique_count ?? 0} unique</small></span></button>) : <div className="viz-state">No fields are available in this dataset view.</div>}{measures.map(measure => <button type="button" className="viz-field viz-measure" key={measure.name} onClick={() => update("y_axis", measure.name)}><span className="viz-field-icon">ƒx</span><span><strong>{measure.name}</strong><small>Calculated measure</small></span></button>)}</div></aside>
      <main className="viz-main">
        <div className="viz-tabs"><button className={activeTab === "recommendations" ? "active" : ""} onClick={() => setActiveTab("recommendations")}>Recommended</button><button className={activeTab === "configure" ? "active" : ""} onClick={() => setActiveTab("configure")}>Build chart</button><button className={activeTab === "data" ? "active" : ""} onClick={() => setActiveTab("data")}>Data preview</button></div>
        {activeTab === "recommendations" && <section className="viz-recommendations"><div className="viz-section-heading"><div><h3>Recommended visualizations</h3><p>Deterministic suggestions based on the selected dataset view.</p></div><select value={objective} onChange={event => setObjective(event.target.value)}><option value="">All analytical objectives</option>{OBJECTIVES.map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></div>{recommendationLoading ? <div className="viz-state">Calculating recommendations…</div> : !recommendations.length ? <div className="viz-state">No suitable chart recommendations are available for this dataset.</div> : <div className="viz-recommendation-grid">{recommendations.slice(0, 18).map(item => <article className="viz-recommendation" key={item.id}><div className="viz-rec-top"><span className="viz-rec-icon">▥</span><span className="viz-score">{item.suitability_score}/100</span></div><h4>{item.suggested_title}</h4><strong>{CHART_TYPES.find(([type]) => type === item.chart_type)?.[1] || item.chart_type}</strong><p>{item.explanation}</p><small>{item.dimension ? `Dimension: ${item.dimension}` : "Dataset level"}{item.measure ? ` · Measure: ${item.measure}` : ""}{item.aggregation ? ` · ${item.aggregation}` : ""}</small>{item.warnings?.map(warning => <small className="viz-warning-text" key={warning}>ⓘ {warning}</small>)}<button type="button" onClick={() => applyRecommendation(item)}>Preview recommendation</button></article>)}</div>}</section>}
        {activeTab === "configure" && <div className="viz-config-view"><div className="viz-inline-config"><label>Chart title<input value={config.title_mode === "auto" ? "" : (config.title || "")} onChange={event => { onDirty?.(); setConfig(prev => ({ ...prev, title: event.target.value, title_mode: event.target.value ? "custom" : "auto" })); }} placeholder={generatedTitle}/></label><label>Chart type<select value={config.chart_type} onChange={event => update("chart_type", event.target.value)}>{CHART_TYPES.map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></label></div><div className="viz-inline-config"><label>Subtitle<input value={config.subtitle || ""} onChange={event => update("subtitle", event.target.value)} placeholder="Optional context"/></label><label>Aggregation<select value={config.aggregation} onChange={event => update("aggregation", event.target.value)}>{AGGREGATIONS.map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></label></div>
          <div ref={canvasRef} className="viz-canvas" data-export-state={exportState} data-export-error={chartDataError} style={{ background: config.settings?.background || "#fff", color: config.settings?.font_color || "#0F172A" }}><div className="viz-canvas-title"><div><h3>{displayTitle || "Chart preview"}</h3>{config.subtitle && <p>{config.subtitle}</p>}</div><span>{chartLabel}</span></div>{loading ? <div className="viz-state">Loading chart data…</div> : error ? <div className="viz-state viz-error">{error}{/unavailable in the selected dataset view/i.test(error) && <button onClick={() => setActiveTab("configure")}>Repair field selection</button>}</div> : rows.length ? <div className="viz-renderer">{renderChart()}</div> : <div className="viz-state">Select compatible fields to preview this visualization.</div>}{warnings.map(warning => <div className="viz-inline-warning" key={warning}>ⓘ {warning}</div>)}<div className="viz-chart-meta">{metadata.rows_analyzed != null && `${Number(metadata.rows_analyzed).toLocaleString()} rows analyzed`}{metadata.sampled && " · deterministic sample"}{metadata.dataset_view && ` · ${metadata.dataset_view} view`}</div></div>
          <div className="viz-canvas-actions"><button type="button" onClick={exportPng} disabled={!rows.length}>Download PNG</button><button type="button" onClick={exportSvg} disabled={!rows.length || isTable}>Download SVG</button><button type="button" onClick={exportCsv} disabled={!rows.length}>Download aggregated CSV</button></div>
          <details className="viz-filter"><summary>Chart filters and limits</summary><div className="viz-inline-config"><label>Field<select value={filterColumn} onChange={event => setFilterColumn(event.target.value)}><option value="">Select filter field</option>{fields.map(field => <option key={field.name} value={field.name}>{field.name}</option>)}</select></label><label>Condition<select value={filterOperator} onChange={event => setFilterOperator(event.target.value)}><option value="eq">Equals</option><option value="ne">Does not equal</option><option value="gt">Greater than</option><option value="lt">Less than</option><option value="gte">At least</option><option value="lte">At most</option><option value="between">Between</option></select></label><label>Value<input type={fields.find(field => field.name === filterColumn)?.semantic_type === "datetime" ? "date" : ["integer", "decimal", "numeric_string"].includes(fields.find(field => field.name === filterColumn)?.semantic_type) ? "number" : "text"} value={filterValue} onChange={event => setFilterValue(event.target.value)} /></label>{filterOperator === "between" && <label>End value<input type={fields.find(field => field.name === filterColumn)?.semantic_type === "datetime" ? "date" : ["integer", "decimal", "numeric_string"].includes(fields.find(field => field.name === filterColumn)?.semantic_type) ? "number" : "text"} value={filterValue2} onChange={event => setFilterValue2(event.target.value)}/></label>}<button type="button" onClick={addFilter} disabled={!filterColumn || !filterValue}>Add filter</button><label>Top / bottom N<input type="number" min="1" max="500" value={config.top_n} onChange={event => update("top_n", event.target.value)}/></label><label>Sort<select value={config.sort_order || "desc"} onChange={event => update("sort_order", event.target.value)}><option value="desc">Descending</option><option value="asc">Ascending</option><option value="data_order">Source order</option></select></label></div>{(config.filters || []).map((filter, index) => <div className="viz-active-filter" key={`${filter.column}-${index}`}>{filter.column} {filter.operator} {Array.isArray(filter.value) ? filter.value.join(" – ") : String(filter.value)}<button type="button" aria-label={`Remove ${filter.column} filter`} onClick={() => update("filters", config.filters.filter((_, filterIndex) => filterIndex !== index))}>Remove</button></div>)}{["line", "area", "stacked_area", "combo", "dual_axis"].includes(config.chart_type) && <label className="viz-control">Date granularity<select value={config.date_granularity || ""} onChange={event => update("date_granularity", event.target.value || null)}><option value="">Auto / none</option>{["day", "week", "month", "quarter", "year"].map(v => <option key={v}>{v}</option>)}</select></label>}</details>
        </div>}
        {activeTab === "data" && <div className="viz-preview-panel"><h3>Chart data preview</h3><p>These values are the bounded chart result after aggregation and filters.</p>{rows.length ? <div className="viz-table-wrap"><table className="viz-data-table"><thead><tr>{Object.keys(rows[0]).map(key => <th key={key}>{key}</th>)}</tr></thead><tbody>{rows.slice(0, 500).map((row, i) => <tr key={i}>{Object.keys(rows[0]).map(key => <td key={key}>{formatValue(row[key], config.format)}</td>)}</tr>)}</tbody></table></div> : <div className="viz-state">Configure chart fields to view the chart result.</div>}</div>}
      </main>
      <aside className="viz-panel viz-settings"><div className="viz-panel-head"><h3>Format & fields</h3>{fieldsLoading && <small role="status">Loading dataset metadata…</small>}</div>{DIMENSION_CHARTS.has(config.chart_type) && config.chart_type !== "kpi" && config.chart_type !== "gauge" && fieldSelect(config.chart_type === "box_plot" ? "Optional grouping dimension" : "Dimension / X-axis", "x_axis", xAxisOptions)}{["scatter", "bubble"].includes(config.chart_type) && fieldSelect("X-axis", "x_axis", numberFieldOptions)}{config.chart_type !== "table" && config.chart_type !== "heatmap" && fieldSelect("Measure / Y-axis", "y_axis", [...numberFieldOptions, ...measures.map(measure => ({ name: measure.name, semantic_type: "calculated measure" }))])}{SERIES_CHARTS.has(config.chart_type) && fieldSelect("Series / grouping", "series", dimensionFieldOptions.filter(field => field.name !== config.x_axis))}{["combo", "dual_axis"].includes(config.chart_type) && config.series && <div className="viz-inline-warning" role="alert">This saved combination chart contains a series grouping that its data path does not support. <button type="button" onClick={() => update("series", "")}>Clear legacy grouping</button></div>}{["bubble"].includes(config.chart_type) && fieldSelect("Bubble size", "size_field", numberFieldOptions)}{config.chart_type === "target_actual" && fieldSelect("Target field", "target_field", numberFieldOptions)}{config.chart_type === "combo" && fieldSelect("Secondary measure", "secondary_y_axis", numberFieldOptions)}{config.chart_type === "pivot_table" && fieldSelect("Column dimension", "column_field", dimensionFieldOptions.filter(field => field.name !== config.x_axis))}
        {config.chart_type === "histogram" && <label className="viz-control">Histogram bins<input type="number" min="5" max="100" value={config.bins || 20} onChange={event => update("bins", event.target.value)}/></label>}{["gauge"].includes(config.chart_type) && <label className="viz-control">User-defined target<input type="number" value={config.target_value || ""} onChange={event => update("target_value", event.target.value)}/></label>}{config.chart_type === "funnel" && <label className="viz-control">Stage order (comma separated)<input value={(config.stage_order || []).join(", ")} onChange={event => update("stage_order", event.target.value.split(",").map(value => value.trim()).filter(Boolean))}/></label>}
        <label className="viz-control">Color palette<select value={config.palette || "BOC Banking"} onChange={event => update("palette", event.target.value)}>{Object.keys(CHART_THEMES).map(name => <option key={name}>{name}</option>)}<option value="Custom">Custom colors</option></select></label><label className="viz-control">Chart background<input type="color" value={config.settings?.background || "#ffffff"} onChange={event => updateSetting("background", event.target.value)}/></label><label className="viz-control">Value format<select value={config.format?.type || "number"} onChange={event => update("format", { ...config.format, type: event.target.value })}>{NUMBER_FORMATS.map(format => <option key={format}>{format}</option>)}</select></label>{config.format?.type === "currency" && <label className="viz-control">Currency<select value={config.format?.currency || "LKR"} onChange={event => update("format", { ...config.format, currency: event.target.value })}>{["LKR", "USD", "EUR"].map(currency => <option key={currency}>{currency}</option>)}</select></label>}
        <label className="viz-control">Decimal places<input type="number" min="0" max="8" value={config.format?.decimals ?? 2} onChange={event => update("format", { ...config.format, decimals: Number(event.target.value) })}/></label><label className="viz-check"><input type="checkbox" checked={Boolean(config.data_labels?.visible)} onChange={event => update("data_labels", { ...config.data_labels, visible: event.target.checked })}/>Show data labels</label><label className="viz-check"><input type="checkbox" checked={config.legend?.visible !== false} onChange={event => update("legend", { ...config.legend, visible: event.target.checked })}/>Show legend</label>
        <details><summary>Axis and reference line</summary><label className="viz-control">X-axis title<input value={config.axes?.x_title || ""} onChange={event => update("axes", { ...config.axes, x_title: event.target.value })}/></label><label className="viz-control">Y-axis title<input value={config.axes?.y_title || ""} onChange={event => update("axes", { ...config.axes, y_title: event.target.value })}/></label><label className="viz-control">X label rotation<input type="number" min="-90" max="90" value={config.axes?.x_rotation || 0} onChange={event => update("axes", { ...config.axes, x_rotation: Number(event.target.value) })}/></label><label className="viz-control">Y-axis minimum<input type="number" value={config.axes?.y_domain?.[0] ?? ""} onChange={event => update("axes", { ...config.axes, y_domain: [event.target.value === "" ? "auto" : Number(event.target.value), config.axes?.y_domain?.[1] ?? "auto"] })}/></label><label className="viz-control">Y-axis maximum<input type="number" value={config.axes?.y_domain?.[1] === "auto" ? "" : config.axes?.y_domain?.[1] ?? ""} onChange={event => update("axes", { ...config.axes, y_domain: [config.axes?.y_domain?.[0] ?? "auto", event.target.value === "" ? "auto" : Number(event.target.value)] })}/></label><label className="viz-check"><input type="checkbox" checked={config.axes?.gridlines !== false} onChange={event => update("axes", { ...config.axes, gridlines: event.target.checked })}/>Show gridlines</label><label className="viz-control">Reference method<select value={config.reference_line?.method || "value"} onChange={event => update("reference_line", { ...config.reference_line, method: event.target.value, label: event.target.value === "value" ? config.reference_line?.label || "Reference" : event.target.value })}><option value="value">User-defined value</option><option value="mean">Average</option><option value="median">Median</option></select></label>{(!config.reference_line?.method || config.reference_line?.method === "value") && <label className="viz-control">Reference value<input type="number" value={config.reference_line?.value ?? ""} onChange={event => update("reference_line", { ...config.reference_line, method: "value", value: event.target.value === "" ? null : Number(event.target.value), label: config.reference_line?.label || "Reference" })}/></label>}<label className="viz-control">Reference label<input value={config.reference_line?.label || ""} onChange={event => update("reference_line", { ...config.reference_line, label: event.target.value })}/></label></details>
        <details><summary>Series and category colors</summary>{allNumericKeys.map(key => <label className="viz-color-row" key={`series-${key}`}>{key}<input type="color" value={config.colors?.[key] || colorFor(key)} onChange={event => update("colors", { ...config.colors, [key]: event.target.value })}/></label>)}{rows.slice(0, 12).map((row, index) => { const key = String(row.category ?? row.name ?? index); return <label className="viz-color-row" key={`category-${key}`}>{key}<input type="color" value={config.colors?.[key] || stableColor(key)} onChange={event => update("colors", { ...config.colors, [key]: event.target.value })}/></label>; })}<button type="button" className="viz-reset" onClick={() => setConfig(prev => ({ ...prev, colors: {} }))}>Reset palette colors</button></details>
        <details><summary>Conditional formatting</summary><label className="viz-control">Rule<select value={config.conditional_formatting?.type || "none"} onChange={event => update("conditional_formatting", { ...config.conditional_formatting, type: event.target.value })}><option value="none">None</option><option value="threshold">Threshold</option><option value="positive_negative">Positive / negative</option></select></label>{config.conditional_formatting?.type === "threshold" && <><label className="viz-control">Threshold value<input type="number" value={config.conditional_formatting?.threshold ?? 0} onChange={event => update("conditional_formatting", { ...config.conditional_formatting, threshold: Number(event.target.value) })}/></label><label className="viz-color-row">At or above<input type="color" value={config.conditional_formatting?.above_color || "#059669"} onChange={event => update("conditional_formatting", { ...config.conditional_formatting, above_color: event.target.value })}/></label><label className="viz-color-row">Below<input type="color" value={config.conditional_formatting?.below_color || "#BE123C"} onChange={event => update("conditional_formatting", { ...config.conditional_formatting, below_color: event.target.value })}/></label></>}{config.conditional_formatting?.type === "positive_negative" && <><label className="viz-color-row">Positive<input type="color" value={config.conditional_formatting?.positive_color || "#059669"} onChange={event => update("conditional_formatting", { ...config.conditional_formatting, positive_color: event.target.value })}/></label><label className="viz-color-row">Negative<input type="color" value={config.conditional_formatting?.negative_color || "#BE123C"} onChange={event => update("conditional_formatting", { ...config.conditional_formatting, negative_color: event.target.value })}/></label></>}</details>
      </aside>
    </div>
  </div>;
  if (!dashboardMode) return studio;
  return createPortal(<div className="dashboard-chart-editor-layer"><button type="button" className="dashboard-chart-editor-backdrop" aria-label="Close chart editor" onClick={() => setCompact(true)} /><section className="dashboard-chart-editor-dialog" role="dialog" aria-modal="true" aria-label="Edit dashboard chart">{studio}</section></div>, document.body);
}

function TreemapCell({ x, y, width, height, name, index = 0, palette = [] }) { return <g><rect x={x} y={y} width={width} height={height} style={{ fill: palette[index % palette.length], stroke: "#fff", strokeWidth: 2 }} /><text x={x + 6} y={y + 18} fill="#fff" fontSize={12}>{String(name).slice(0, 18)}</text></g>; }

export default ChartBuilder;
