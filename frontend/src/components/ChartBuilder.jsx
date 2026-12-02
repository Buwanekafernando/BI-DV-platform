import { useCallback, useEffect, useState } from "react";
import {
    BarChart, Bar, LineChart, Line, PieChart, Pie, Cell,
    XAxis, YAxis, Tooltip, CartesianGrid, ResponsiveContainer, Legend,
    AreaChart, Area, ComposedChart, FunnelChart, Funnel, LabelList
} from "recharts";
import api from "../services/api";

const COLORS = [
    "#004F71", // BOC Blue
    "#651D32", // Maroon
    "#F8C301", // Amber
    "#0088FE", "#00C49F", "#FFBB28", "#FF8042", "#8884d8", "#82ca9d", "#ffc658"
];

function ChartBuilder({ datasetId, chartId, onUpdate, initialConfig, filters: externalFilters, onInteract }) {
    const [title, setTitle] = useState("");
    const [viewMode, setViewMode] = useState(false);
    const [columns, setColumns] = useState([]);
    const [xAxis, setXAxis] = useState("");
    const [yAxis, setYAxis] = useState("");
    const [subGroup, setSubGroup] = useState("");
    const [secondaryYAxis, setSecondaryYAxis] = useState("");
    const [aggregation, setAggregation] = useState("sum");
    const [chartType, setChartType] = useState("bar");
    const sortOrder = "desc";
    const [isStacked, setIsStacked] = useState(false);
    const [bins, setBins] = useState(10);
    const [useConditionalFormatting, setUseConditionalFormatting] = useState(false);
    const [chartData, setChartData] = useState([]);
    const [loading, setLoading] = useState(false);
    const [error, setError] = useState("");
    const [initialized, setInitialized] = useState(false);
    const [measures, setMeasures] = useState([]);

    useEffect(() => {
        if (!datasetId) return;

        api.get(`/datasets/${datasetId}/profile`)
            .then(res => {
                setColumns(res.data.columns);
            })
            .catch(err => console.error("Failed to load columns", err));

        api.get(`/datasets/${datasetId}`)
            .then(res => {
                if (res.data.measures) {
                    setMeasures(JSON.parse(res.data.measures));
                }
            })
            .catch(err => console.error("Failed to load measures", err));
    }, [datasetId]);

    // Hydrate state from initialConfig
    useEffect(() => {
        if (initialConfig && !initialized) {
            if (initialConfig.title) setTitle(initialConfig.title);
            if (initialConfig.x_axis) setXAxis(initialConfig.x_axis);
            if (initialConfig.y_axis) setYAxis(initialConfig.y_axis);
            if (initialConfig.sub_group) setSubGroup(initialConfig.sub_group);
            if (initialConfig.secondary_y_axis) setSecondaryYAxis(initialConfig.secondary_y_axis);
            if (initialConfig.aggregation) setAggregation(initialConfig.aggregation);
            if (initialConfig.chart_type) setChartType(initialConfig.chart_type);
            if (initialConfig.is_stacked !== undefined) setIsStacked(initialConfig.is_stacked);
            if (initialConfig.bins) setBins(initialConfig.bins);

            // If we have a valid config and title, start in View Mode
            if (initialConfig.title && initialConfig.x_axis && initialConfig.y_axis) {
                setViewMode(true);
            }

            setInitialized(true);
        }
    }, [initialConfig, initialized]);

    const generateChart = useCallback(async () => {
        if (!xAxis || !yAxis) {
            // Only show error if we are engaged in editing, not initial load
            if (!viewMode) setError("Please select both X and Y axes");
            return;
        }

        // Validation: Check if aggregation is valid for the selected Y column
        const yCol = columns.find(c => c.name === yAxis);
        const yMeasure = measures.find(m => m.name === yAxis);
        const isNumeric = yMeasure || (yCol && (yCol.dtype === 'int64' || yCol.dtype === 'float64'));

        if (!isNumeric && aggregation !== 'count') {
            setError(`Cannot apply '${aggregation}' on non-numeric column '${yAxis}'. Please use 'Count'.`);
            return;
        }

        setError("");
        setLoading(true);

        try {
            // Map UI state to backend QueryRequest
            const groupBy = [xAxis];
            if (subGroup) groupBy.push(subGroup);

            const aggregations = [{ column: yAxis, function: aggregation }];
            if (secondaryYAxis) aggregations.push({ column: secondaryYAxis, function: aggregation });

            const payload = {
                group_by: groupBy,
                aggregations: aggregations,
                sort_by: [
                    { column: yMeasure ? yAxis : `${yAxis}_${aggregation}`, order: sortOrder }
                ],
                filters: externalFilters ? Object.entries(externalFilters).map(([k, v]) => ({
                    column: k, operator: "eq", value: v
                })) : [],
                limit: 1000, // Increased limit for detailed charts
                is_histogram: chartType === "histogram",
                histogram_bins: bins
            };

            const response = await api.post(`/query/${datasetId}`, payload);
            setChartData(response.data.data);
        } catch (err) {
            setError("Failed to generate chart. Ensure your data supports the selected aggregation.");
            console.error(err);
        } finally {
            setLoading(false);
        }
    }, [aggregation, bins, chartType, columns, datasetId, externalFilters, measures, secondaryYAxis, sortOrder, subGroup, viewMode, xAxis, yAxis]);

    // Auto-generate chart when configuration, columns, or external filters are ready.
    useEffect(() => {
        if (initialized && columns.length > 0 && xAxis && yAxis) {
            generateChart();
        }
    }, [initialized, columns, xAxis, yAxis, generateChart]);

    // Sync state back to parent for saving.
    useEffect(() => {
        if (onUpdate) {
            onUpdate({
                title,
                chart_type: chartType,
                x_axis: xAxis,
                y_axis: yAxis,
                sub_group: subGroup,
                secondary_y_axis: secondaryYAxis,
                aggregation,
                is_stacked: isStacked,
                bins,
            }, chartId);
        }
    }, [title, chartType, xAxis, yAxis, subGroup, secondaryYAxis, aggregation, isStacked, bins, onUpdate, chartId]);

    const handleDone = () => {
        if (!title.trim()) {
            alert("Please enter a Chart Title before finishing.");
            return;
        }
        if (!xAxis || !yAxis) {
            alert("Please configure the X and Y axes.");
            return;
        }
        if (chartData.length === 0) {
            alert("Please generate the chart first.");
            return;
        }
        setViewMode(true);
    };

    // The backend returns keys like "value_sum"
    const handleChartClick = (data) => {
        if (onInteract && data && data.activePayload && data.activePayload[0]) {
            const point = data.activePayload[0].payload;
            onInteract(xAxis, point[xAxis]);
        }
    };

    const getBarColor = (value, avg) => {
        if (!useConditionalFormatting) return COLORS[0];
        return value >= avg ? "#4caf50" : "#ff5252"; // Green for above avg, Red for below
    };

    const isYMeasure = measures.some(m => m.name === yAxis);
    const dataKeyY = isYMeasure ? yAxis : `${yAxis}_${aggregation}`;
    const avgValue = chartData.reduce((acc, curr) => acc + (curr[dataKeyY] || 0), 0) / (chartData.length || 1);

    return (
        <div className="card" style={{ padding: viewMode ? 'var(--spacing-lg)' : 'var(--spacing-lg)' }}>
            {/* Header / Title Area */}
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", marginBottom: "var(--spacing-lg)" }}>
                <div>
                    {viewMode ? (
                        <h3 style={{ margin: 0, fontSize: '1.25rem', fontWeight: 700, color: 'var(--color-secondary-maroon)' }}>{title}</h3>
                    ) : (
                        <div className="form-group" style={{ minWidth: '300px' }}>
                            <label className="form-label">Chart Title <span style={{ color: "var(--color-secondary-maroon)" }}>*</span></label>
                            <input
                                type="text"
                                className="form-input"
                                value={title}
                                onChange={(e) => setTitle(e.target.value)}
                                placeholder="e.g. Sales by Department"
                                style={{ width: "100%" }}
                            />
                        </div>
                    )}
                </div>

                {/* Action Icons / Toggle View */}
                <div style={{ display: 'flex', gap: 'var(--spacing-sm)' }} data-html2canvas-ignore>
                    {viewMode ? (
                        <>
                            <button onClick={() => setViewMode(false)} className="btn btn-secondary" style={{ padding: '0.4rem 0.8rem', fontSize: '0.8rem' }}>
                                ✏️ Edit
                            </button>
                            <button className="btn btn-secondary" style={{ padding: '0.4rem 0.8rem', fontSize: '0.8rem' }}>
                                📥 Export
                            </button>
                        </>
                    ) : null}
                </div>
            </div>

            {/* Configuration Controls - Hidden in View Mode */}
            {!viewMode && (
                <div style={{
                    display: "grid",
                    gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))",
                    gap: "var(--spacing-md)",
                    marginBottom: "var(--spacing-lg)",
                    background: "var(--color-background-soft)",
                    padding: "var(--spacing-md)",
                    borderRadius: "var(--radius-md)",
                    border: "1px solid var(--color-border-light)"
                }}>
                    <div className="form-group">
                        <label className="form-label">Chart Type</label>
                        <select value={chartType} onChange={e => setChartType(e.target.value)} className="form-input">
                            <option value="bar">Bar Chart</option>
                            <option value="line">Line Chart</option>
                            <option value="area">Area Chart</option>
                            <option value="pie">Pie Chart</option>
                            <option value="table">Table</option>
                            <option value="kpi">KPI Card</option>
                            <option value="histogram">Histogram</option>
                            <option value="funnel">Funnel Chart</option>
                            <option value="dual_axis">Dual Axis (Bar+Line)</option>
                        </select>
                    </div>
                    <div className="form-group">
                        <label className="form-label">X-Axis (Group By)</label>
                        <select value={xAxis} onChange={e => setXAxis(e.target.value)} className="form-input">
                            <option value="">Select Column</option>
                            {columns.map(col => (
                                <option key={col.name} value={col.name}>{col.name}</option>
                            ))}
                        </select>
                    </div>
                    {["bar", "line", "area"].includes(chartType) && (
                        <div className="form-group">
                            <label className="form-label">Sub-Group (Legend)</label>
                            <select value={subGroup} onChange={e => setSubGroup(e.target.value)} className="form-input">
                                <option value="">None</option>
                                {columns.map(col => (
                                    <option key={col.name} value={col.name}>{col.name}</option>
                                ))}
                            </select>
                        </div>
                    )}
                    <div className="form-group">
                        <label className="form-label">Y-Axis (Value)</label>
                        <select value={yAxis} onChange={e => setYAxis(e.target.value)} className="form-input">
                            <option value="">Select Column</option>
                            <optgroup label="Raw Columns">
                                {columns.map(col => (
                                    <option key={col.name} value={col.name}>{col.name}</option>
                                ))}
                            </optgroup>
                            {measures.length > 0 && (
                                <optgroup label="Calculated Measures">
                                    {measures.map(m => (
                                        <option key={m.name} value={m.name}>{m.name}</option>
                                    ))}
                                </optgroup>
                            )}
                        </select>
                    </div>
                    {chartType === "dual_axis" && (
                        <div className="form-group">
                            <label className="form-label">Secondary Y-Axis</label>
                            <select value={secondaryYAxis} onChange={e => setSecondaryYAxis(e.target.value)} className="form-input">
                                <option value="">Select Column</option>
                                {columns.map(col => (
                                    <option key={col.name} value={col.name}>{col.name}</option>
                                ))}
                            </select>
                        </div>
                    )}
                    <div className="form-group">
                        <label className="form-label">Aggregation</label>
                        <select
                            value={aggregation}
                            onChange={e => setAggregation(e.target.value)}
                            className="form-input"
                            disabled={measures.some(m => m.name === yAxis)}
                        >
                            <option value="sum">Sum</option>
                            <option value="avg">Average</option>
                            <option value="count">Count</option>
                            <option value="min">Min</option>
                            <option value="max">Max</option>
                        </select>
                    </div>

                    <div className="form-group" style={{ display: 'flex', flexDirection: 'row', alignItems: 'center', gap: 'var(--spacing-md)', alignSelf: 'flex-end' }}>
                        {chartType === "histogram" && (
                            <div className="form-group" style={{ marginBottom: 0 }}>
                                <label className="form-label">Bins</label>
                                <input type="number" value={bins} onChange={e => setBins(parseInt(e.target.value))} className="form-input" min="2" max="100" style={{ width: '60px' }} />
                            </div>
                        )}

                        {chartType === "bar" && subGroup && (
                            <label className="form-label" style={{ display: 'flex', alignItems: 'center', gap: 'var(--spacing-xs)', cursor: 'pointer', marginBottom: 0 }}>
                                <input type="checkbox" checked={isStacked} onChange={e => setIsStacked(e.target.checked)} />
                                Stacked
                            </label>
                        )}

                        <label className="form-label" style={{ display: 'flex', alignItems: 'center', gap: 'var(--spacing-xs)', cursor: 'pointer', marginBottom: 0 }}>
                            <input type="checkbox" checked={useConditionalFormatting} onChange={e => setUseConditionalFormatting(e.target.checked)} />
                            Colors
                        </label>
                    </div>

                    <div style={{ display: 'flex', alignItems: 'flex-end', gap: 'var(--spacing-sm)', gridColumn: '1 / -1', justifyContent: 'flex-end', marginTop: 'var(--spacing-sm)' }}>
                        <button onClick={generateChart} disabled={loading} className="btn btn-secondary">
                            {loading ? "Generating..." : "Refresh Preview"}
                        </button>
                        <button onClick={handleDone} className="btn btn-primary">
                            Finish & View
                        </button>
                    </div>
                </div>
            )}

            {error && <div className="message-box message-error">{error}</div>}

            <div style={{
                marginTop: viewMode ? "10px" : "30px",
                minHeight: "350px",
                // Remove border/dashed style in view mode for cleaner export
                border: viewMode ? "none" : "1px dashed var(--border-color)",
                padding: viewMode ? "0" : "20px",
                borderRadius: "var(--radius-md)"
            }}>
                {chartData.length > 0 && <div style={{ fontSize: '12px', color: 'var(--color-text-muted)', marginBottom: '10px' }}>Loaded {chartData.length} records</div>}
                {chartData.length > 0 ? (
                    <ResponsiveContainer width="100%" height={400}>
                        {(() => {
                            if (chartType === "table") {
                                return (
                                    <div style={{ maxHeight: "400px", overflow: "auto" }}>
                                        <table className="data-table" style={{ width: "100%", borderCollapse: "collapse" }}>
                                            <thead>
                                                <tr>
                                                    {Object.keys(chartData[0]).map(col => (
                                                        <th key={col} style={{ textAlign: "left", padding: "12px", borderBottom: "2px solid var(--border-color)", position: "sticky", top: 0, background: "white" }}>{col}</th>
                                                    ))}
                                                </tr>
                                            </thead>
                                            <tbody>
                                                {chartData.slice(0, 100).map((row, i) => (
                                                    <tr key={i} style={{ borderBottom: "1px solid var(--border-color)" }}>
                                                        {Object.values(row).map((val, j) => (
                                                            <td key={j} style={{ padding: "10px" }}>{typeof val === 'number' ? val.toLocaleString() : String(val)}</td>
                                                        ))}
                                                    </tr>
                                                ))}
                                            </tbody>
                                        </table>
                                    </div>
                                );
                            }

                            if (chartType === "kpi") {
                                const kpiValue = chartData[0][dataKeyY];
                                return (
                                    <div style={{ height: "100%", display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center" }}>
                                        <h1 style={{ fontSize: "4rem", color: COLORS[0], margin: 0 }}>{typeof kpiValue === 'number' ? kpiValue.toLocaleString() : kpiValue}</h1>
                                        <p style={{ fontSize: "1.2rem", color: "var(--color-text-muted)" }}>{isYMeasure ? 'CALCULATED MEASURE' : aggregation.toUpperCase()} of {yAxis}</p>
                                    </div>
                                );
                            }

                            if (chartType === "histogram") {
                                const histKey = `${yAxis}_count`;
                                return (
                                    <BarChart data={chartData}>
                                        <CartesianGrid strokeDasharray="3 3" />
                                        <XAxis dataKey={yAxis} />
                                        <YAxis />
                                        <Tooltip />
                                        <Bar dataKey={histKey} fill={COLORS[0]} />
                                    </BarChart>
                                );
                            }

                            if (chartType === "pie") {
                                return (
                                    <PieChart>
                                        <Pie
                                            data={chartData}
                                            dataKey={dataKeyY}
                                            nameKey={xAxis}
                                            cx="50%"
                                            cy="50%"
                                            outerRadius={150}
                                            label
                                        >
                                            {chartData.map((entry, index) => (
                                                <Cell key={`cell-${index}`} fill={COLORS[index % COLORS.length]} />
                                            ))}
                                        </Pie>
                                        <Tooltip />
                                        <Legend />
                                    </PieChart>
                                );
                            }

                            const subKeys = subGroup && chartData.length > 0 ? Object.keys(chartData[0]).filter(k => k !== xAxis) : [dataKeyY];

                            if (chartType === "bar") {
                                return (
                                    <BarChart data={chartData} onClick={handleChartClick}>
                                        <CartesianGrid strokeDasharray="3 3" />
                                        <XAxis dataKey={xAxis} />
                                        <YAxis />
                                        <Tooltip cursor={{ fill: 'rgba(0,0,0,0.05)' }} />
                                        <Legend />
                                        {subKeys.map((key, idx) => (
                                            <Bar
                                                key={key}
                                                dataKey={key}
                                                stackId={isStacked ? "a" : undefined}
                                                fill={subGroup ? COLORS[idx % COLORS.length] : COLORS[0]}
                                                name={subGroup ? key : `${aggregation.toUpperCase()} of ${yAxis}`}
                                            >
                                                {!subGroup && chartData.map((entry, index) => (
                                                    <Cell key={`cell-${index}`} fill={getBarColor(entry[dataKeyY], avgValue)} />
                                                ))}
                                            </Bar>
                                        ))}
                                    </BarChart>
                                );
                            }

                            if (chartType === "funnel") {
                                return (
                                    <FunnelChart>
                                        <Tooltip />
                                        <Funnel
                                            dataKey={dataKeyY}
                                            data={chartData}
                                            isAnimationActive
                                        >
                                            <LabelList position="right" fill="#888" dataKey={xAxis} stroke="none" />
                                        </Funnel>
                                    </FunnelChart>
                                );
                            }

                            if (chartType === "dual_axis") {
                                return (
                                    <ComposedChart data={chartData}>
                                        <CartesianGrid strokeDasharray="3 3" />
                                        <XAxis dataKey={xAxis} />
                                        <YAxis yAxisId="left" />
                                        <YAxis yAxisId="right" orientation="right" />
                                        <Tooltip />
                                        <Legend />
                                        <Bar yAxisId="left" dataKey={dataKeyY} fill={COLORS[0]} name={`${aggregation.toUpperCase()} of ${yAxis}`} />
                                        {secondaryYAxis && (
                                            <Line yAxisId="right" type="monotone" dataKey={`${secondaryYAxis}_${aggregation}`} stroke={COLORS[1]} name={`${aggregation.toUpperCase()} of ${secondaryYAxis}`} />
                                        )}
                                    </ComposedChart>
                                );
                            }

                            if (chartType === "area") {
                                return (
                                    <AreaChart data={chartData}>
                                        <CartesianGrid strokeDasharray="3 3" />
                                        <XAxis dataKey={xAxis} />
                                        <YAxis />
                                        <Tooltip />
                                        <Legend />
                                        {subKeys.map((key, idx) => (
                                            <Area
                                                key={key}
                                                type="monotone"
                                                dataKey={key}
                                                stroke={COLORS[idx % COLORS.length]}
                                                fill={COLORS[idx % COLORS.length]}
                                                fillOpacity={0.3}
                                                name={subGroup ? key : `${aggregation.toUpperCase()} of ${yAxis}`}
                                                stackId={isStacked ? "1" : undefined}
                                            />
                                        ))}
                                    </AreaChart>
                                );
                            }

                            if (chartType === "line") {
                                return (
                                    <LineChart data={chartData} onClick={handleChartClick}>
                                        <CartesianGrid strokeDasharray="3 3" />
                                        <XAxis dataKey={xAxis} />
                                        <YAxis />
                                        <Tooltip />
                                        <Legend />
                                        {subKeys.map((key, idx) => (
                                            <Line
                                                key={key}
                                                type="monotone"
                                                dataKey={key}
                                                stroke={COLORS[idx % COLORS.length]}
                                                strokeWidth={2}
                                                name={subGroup ? key : `${aggregation.toUpperCase()} of ${yAxis}`}
                                            />
                                        ))}
                                    </LineChart>
                                );
                            }

                            return null;
                        })()}
                    </ResponsiveContainer>
                ) : (
                    <div style={{ height: "400px", display: "flex", alignItems: "center", justifyContent: "center", color: "var(--color-text-muted)", flexDirection: "column" }}>
                        <span style={{ fontSize: "3rem", marginBottom: "1rem" }}>📊</span>
                        <p>Configure options and click "Generate View" to preview</p>
                    </div>
                )}
            </div>
        </div>
    );
}

export default ChartBuilder;

