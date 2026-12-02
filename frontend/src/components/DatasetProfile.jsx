import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
    Bar, BarChart, CartesianGrid, Cell, Pie, PieChart, ResponsiveContainer,
    Tooltip, XAxis, YAxis,
} from "recharts";
import api from "../services/api";
import "./DatasetProfile.css";

const TABS = ["Overview", "Column Analysis", "Data Quality", "Distributions", "Correlations", "Data Preview"];
const PALETTE = ["#005b7f", "#e0a900", "#208879", "#7256a6", "#dc7654", "#5781b4", "#7c8b45", "#bb5c83"];
const EMPTY_COLUMNS = [];
const number = (value) => value == null || Number.isNaN(Number(value)) ? "—" : new Intl.NumberFormat().format(value);
const percent = (value) => value == null ? "—" : `${Number(value).toFixed(1)}%`;
const bytes = (value) => {
    if (value == null) return "—";
    const units = ["B", "KB", "MB", "GB"];
    let size = Number(value);
    let unit = 0;
    while (size >= 1024 && unit < units.length - 1) { size /= 1024; unit += 1; }
    return `${size.toFixed(unit === 0 ? 0 : 1)} ${units[unit]}`;
};

function DatasetProfile({ datasetId }) {
    const [profile, setProfile] = useState(null);
    const [tab, setTab] = useState("Overview");
    const [view, setView] = useState("original");
    const [loading, setLoading] = useState(false);
    const [error, setError] = useState("");
    const [search, setSearch] = useState("");
    const [sort, setSort] = useState({ key: "name", direction: "asc" });
    const [selectedColumnName, setSelectedColumnName] = useState("");
    const [correlation, setCorrelation] = useState(null);
    const [correlationMethod, setCorrelationMethod] = useState("pearson");
    const [comparison, setComparison] = useState(null);
    const [preview, setPreview] = useState(null);
    const [tabLoading, setTabLoading] = useState(false);
    const [tabError, setTabError] = useState("");
    const [distributionColumn, setDistributionColumn] = useState("");
    const [downloadError, setDownloadError] = useState("");
    const profileRequest = useRef(0);

    const loadProfile = useCallback(async (append = false, offset = 0, requestVersion) => {
        if (!datasetId) return;
        const requestId = requestVersion ?? ++profileRequest.current;
        setLoading(true);
        setError("");
        try {
            const response = await api.get(`/datasets/${datasetId}/profile`, {
                params: { view, bins: 20, category_limit: 10, column_offset: offset, column_limit: 100 },
            });
            if (requestId !== profileRequest.current) return;
            setProfile((previous) => append && previous ? {
                ...response.data,
                columns: [...previous.columns, ...response.data.columns],
            } : response.data);
            if (response.data.columns.length) {
                setSelectedColumnName((current) => append ? (current || response.data.columns[0].name) : response.data.columns[0].name);
            }
        } catch (err) {
            if (requestId === profileRequest.current) setError(err.response?.data?.detail || "Could not load the dataset profile. Please try again.");
        } finally {
            if (requestId === profileRequest.current) setLoading(false);
        }
    }, [datasetId, view]);

    useEffect(() => {
        profileRequest.current += 1;
        setProfile(null); setPreview(null); setCorrelation(null); setComparison(null); setSelectedColumnName("");
        setError(""); setTabError(""); setSearch(""); setDistributionColumn("");
        void loadProfile(false, 0, profileRequest.current);
        return () => { profileRequest.current += 1; };
    }, [datasetId, view, loadProfile]);

    useEffect(() => {
        if (!datasetId || tab !== "Correlations") return;
        let cancelled = false;
        api.get(`/datasets/${datasetId}/profile/correlations`, { params: { method: "both", view } })
            .then((response) => { if (!cancelled) setCorrelation(response.data); })
            .catch((err) => { if (!cancelled) setTabError(err.response?.data?.detail || "Could not calculate correlations."); })
            .finally(() => { if (!cancelled) setTabLoading(false); });
        return () => { cancelled = true; };
    }, [datasetId, tab, view]);

    useEffect(() => {
        if (!datasetId || tab !== "Data Preview") return;
        let cancelled = false;
        api.get(`/datasets/${datasetId}/preview`, { params: { view, limit: 50 } })
            .then((response) => { if (!cancelled) setPreview(response.data); })
            .catch((err) => { if (!cancelled) setTabError(err.response?.data?.detail || "Could not load the data preview."); })
            .finally(() => { if (!cancelled) setTabLoading(false); });
        return () => { cancelled = true; };
    }, [datasetId, tab, view]);

    useEffect(() => {
        if (!datasetId || tab !== "Data Quality") return;
        let cancelled = false;
        api.get(`/datasets/${datasetId}/profile/comparison`)
            .then((response) => { if (!cancelled) setComparison(response.data); })
            .catch((err) => { if (!cancelled) setTabError(err.response?.data?.detail || "Could not compare the original and transformed profile."); })
            .finally(() => { if (!cancelled) setTabLoading(false); });
        return () => { cancelled = true; };
    }, [datasetId, tab]);

    const columns = profile?.columns || EMPTY_COLUMNS;
    const filteredColumns = useMemo(() => {
        const filtered = columns.filter((column) => column.name.toLowerCase().includes(search.toLowerCase()));
        return [...filtered].sort((a, b) => {
            const left = a[sort.key] ?? "";
            const right = b[sort.key] ?? "";
            const comparison = typeof left === "number" && typeof right === "number"
                ? left - right : String(left).localeCompare(String(right));
            return sort.direction === "asc" ? comparison : -comparison;
        });
    }, [columns, search, sort]);
    const selectedColumn = columns.find((column) => column.name === selectedColumnName) || columns[0];
    const distribution = columns.find((column) => column.name === distributionColumn) || columns[0];

    const downloadSummary = async (format) => {
        setDownloadError("");
        try {
            const response = await api.get(`/datasets/${datasetId}/profile/export`, {
                params: { format, view }, responseType: "blob",
            });
            const url = URL.createObjectURL(response.data);
            const link = document.createElement("a");
            link.href = url;
            link.download = `profiling-summary-${datasetId}.${format}`;
            link.click();
            URL.revokeObjectURL(url);
        } catch (err) {
            setDownloadError(err.response?.data?.detail || "Could not export the profiling summary.");
        }
    };

    const toggleSort = (key) => setSort((current) => ({
        key,
        direction: current.key === key && current.direction === "asc" ? "desc" : "asc",
    }));

    if (!datasetId) return null;
    if (loading && (!profile || profile.view !== view)) return <div className="profile-state" role="status"><span className="profile-spinner" />Calculating dataset profile…</div>;
    if (error && (!profile || profile.view !== view)) return <div className="profile-state profile-error" role="alert"><strong>Profile unavailable</strong><span>{error}</span><button className="btn btn-secondary" onClick={() => loadProfile(false)}>Retry</button></div>;
    if (!profile || profile.view !== view) return null;

    const quality = profile.data_quality || {};
    const components = quality.components || {};
    const score = quality.score;
    const selectedHistogram = selectedColumn?.statistics?.histogram;
    const distributionHistogram = distribution?.statistics?.histogram;
    const distributionRows = distribution?.distribution?.values || [];
    const missingRows = [...columns].sort((a, b) => (b.missing_percentage || 0) - (a.missing_percentage || 0)).slice(0, 12);

    return (
        <section className="profile-workspace" aria-label="Dataset profiling workspace">
            <div className="profile-heading">
                <div>
                    <div className="profile-eyebrow">DATASET INTELLIGENCE</div>
                    <h1>Profile &amp; quality</h1>
                    <p>Explore structure, consistency and statistical patterns calculated from this dataset.</p>
                </div>
                <div className="profile-actions">
                    <label className="profile-view-label" htmlFor="profile-view">Dataset view</label>
                    <select id="profile-view" value={view} onChange={(event) => { setCorrelation(null); setPreview(null); setTabError(""); setTabLoading(["Correlations", "Data Preview"].includes(tab)); setView(event.target.value); }} className="form-input">
                        <option value="original">Original dataset</option>
                        <option value="transformed">Saved transformations</option>
                    </select>
                    <button className="btn btn-secondary" onClick={() => downloadSummary("json")}>Export JSON</button>
                    <button className="btn btn-secondary" onClick={() => downloadSummary("csv")}>Export CSV</button>
                </div>
            </div>
            {downloadError && <div className="profile-inline-error" role="alert">{downloadError}</div>}
            {error && <div className="profile-inline-error" role="alert">{error}<button onClick={() => loadProfile(false)}>Refresh</button></div>}

            <div className="profile-tabs" role="tablist" aria-label="Profile sections">
                {TABS.map((name) => <button
                    key={name}
                    id={`profile-tab-${name.replaceAll(" ", "-").toLowerCase()}`}
                    role="tab"
                    aria-selected={tab === name}
                    className={tab === name ? "profile-tab active" : "profile-tab"}
                    onClick={() => { if (name === tab) return; setTab(name); setTabError(""); setTabLoading(["Correlations", "Data Preview", "Data Quality"].includes(name)); }}
                >{name}</button>)}
            </div>

            <div className="profile-tab-content" role="tabpanel" aria-labelledby={`profile-tab-${tab.replaceAll(" ", "-").toLowerCase()}`}>
                {tab === "Overview" && <>
                    <div className="profile-kpi-grid">
                        <Kpi label="Rows" value={number(profile.total_rows)} detail={`${number(profile.complete_row_count)} complete`} />
                        <Kpi label="Columns" value={number(profile.total_columns)} detail={`${number(profile.column_type_counts?.numerical || 0)} numerical`} />
                        <Kpi label="Missing values" value={number(profile.missing_value_count)} detail={percent(profile.missing_value_percentage)} tone={profile.missing_value_count ? "amber" : "green"} />
                        <Kpi label="Duplicate rows" value={number(profile.duplicate_row_count)} detail={percent(profile.duplicate_row_percentage)} tone={profile.duplicate_row_count ? "amber" : "green"} />
                        <Kpi label="File / memory" value={bytes(profile.file_size_bytes)} detail={`${bytes(profile.estimated_memory_bytes)} estimated in memory`} />
                    </div>
                    <div className="profile-overview-grid">
                        <article className="profile-panel profile-score-panel">
                            <PanelTitle title="Dataset health" subtitle="Structural quality indicators only" />
                            <div className="profile-score-row">
                                <div className="profile-score-ring" style={{ "--score": `${score || 0}%` }} aria-label={`Data quality score ${score ?? "unavailable"} out of 100`}>
                                    <strong>{score == null ? "—" : score}</strong><span>/ 100</span>
                                </div>
                                <div><span className={`profile-grade grade-${quality.grade || "unavailable"}`}>{quality.grade || "Unavailable"}</span><p>{quality.methodology?.limitations}</p></div>
                            </div>
                            <QualityBars components={components} />
                        </article>
                        <article className="profile-panel">
                            <PanelTitle title="Detected column types" subtitle="Semantic types inferred from values" />
                            {Object.values(profile.column_type_counts || {}).some(Boolean) ? <div className="profile-type-chart">
                                <ResponsiveContainer width="100%" height={220}>
                                    <PieChart><Pie data={Object.entries(profile.column_type_counts).filter(([, count]) => count > 0).map(([name, value]) => ({ name: humanize(name), value }))} dataKey="value" nameKey="name" innerRadius={55} outerRadius={82} paddingAngle={2}>
                                        {Object.entries(profile.column_type_counts).filter(([, count]) => count > 0).map((entry, index) => <Cell key={entry[0]} fill={PALETTE[index % PALETTE.length]} />)}
                                    </Pie><Tooltip formatter={(value) => [value, "Columns"]} /></PieChart>
                                </ResponsiveContainer>
                                <div className="profile-legend">{Object.entries(profile.column_type_counts).filter(([, count]) => count > 0).map(([name, count], index) => <span key={name}><i style={{ background: PALETTE[index % PALETTE.length] }} />{humanize(name)} <b>{count}</b></span>)}</div>
                            </div> : <EmptyState title="No columns to classify" detail="Upload a CSV with a header row to see inferred types." />}
                        </article>
                    </div>
                    <article className="profile-panel">
                        <PanelTitle title="Potential issues" subtitle={`${profile.potential_issues.length} signals found · review context before drawing conclusions`} />
                        <IssueList issues={profile.potential_issues.slice(0, 8)} />
                    </article>
                    <p className="profile-method-note">Statistics are exact across all rows except where the profile explicitly identifies sampling. Memory is estimated by pandas. Outliers are statistical observations, not data validity decisions.</p>
                </>}

                {tab === "Column Analysis" && <div className="profile-column-layout">
                    <article className="profile-panel profile-column-table-panel">
                        <PanelTitle title="Columns" subtitle={`${number(profile.total_columns)} columns · ${columns.length} loaded`} />
                        <input aria-label="Search columns" className="form-input profile-search" value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search columns…" />
                        <div className="profile-table-wrap"><table className="data-table profile-table">
                            <thead><tr>
                                <SortHeader label="Column" onClick={() => toggleSort("name")} />
                                <SortHeader label="Semantic type" onClick={() => toggleSort("semantic_type")} />
                                <SortHeader label="Missing" onClick={() => toggleSort("missing_percentage")} />
                                <SortHeader label="Unique" onClick={() => toggleSort("unique_count")} />
                            </tr></thead>
                            <tbody>{filteredColumns.map((column) => <tr key={column.name} className={selectedColumn?.name === column.name ? "selected" : ""} onClick={() => setSelectedColumnName(column.name)}>
                                <td><strong>{column.name}</strong>{column.quality_indicators.length > 0 && <span className="profile-table-dot" title={column.quality_indicators.join(", ")}>•</span>}</td>
                                <td><span className="profile-type-pill">{humanize(column.semantic_type)}</span></td>
                                <td>{number(column.missing_count)} <small>{percent(column.missing_percentage)}</small></td>
                                <td>{number(column.unique_count)}</td>
                            </tr>)}</tbody>
                        </table></div>
                        {!filteredColumns.length && <EmptyState title="No matching columns" detail="Try another search term." />}
                        {profile.column_pagination?.has_more && <button className="btn btn-secondary profile-load-more" onClick={() => loadProfile(true, profile.column_pagination.offset + profile.column_pagination.returned)} disabled={loading}>{loading ? "Loading…" : "Load more columns"}</button>}
                    </article>
                    <ColumnDetails column={selectedColumn} histogram={selectedHistogram} />
                </div>}

                {tab === "Data Quality" && <>
                    <article className="profile-panel">
                        <PanelTitle title={`Quality score: ${score == null ? "Unavailable" : `${score} / 100`}`} subtitle="The score combines available structural dimensions with disclosed weights." />
                        <QualityBars components={components} />
                        <details className="profile-methodology"><summary>Scoring formula and limitations</summary><p>{quality.methodology?.formula}</p><ul>{Object.entries(quality.methodology || {}).filter(([key]) => !["formula", "weights", "limitations"].includes(key)).map(([key, value]) => <li key={key}><strong>{humanize(key)}:</strong> {typeof value === "string" ? value : JSON.stringify(value)}</li>)}</ul><p>{quality.methodology?.limitations}</p></details>
                    </article>
                    <article className="profile-panel"><PanelTitle title="Before and after saved transformations" subtitle="Both views are recalculated from the source file; transformations run on an in-memory copy." />
                        {tabLoading ? <LoadingState label="Comparing profile quality…" /> : tabError ? <ErrorState message={tabError} /> : comparison ? <><div className="profile-comparison-grid"><ComparisonSnapshot title="Original source" snapshot={comparison.before} /><ComparisonSnapshot title="Saved transformations" snapshot={comparison.after} /><div className="profile-comparison-changes"><strong>Change summary</strong><span>Quality score: {comparison.changes.quality_score_delta == null ? "not comparable" : `${comparison.changes.quality_score_delta > 0 ? "+" : ""}${comparison.changes.quality_score_delta} points`}</span><span>Missing values: {signed(comparison.changes.missing_value_delta)}</span><span>Duplicate rows: {signed(comparison.changes.duplicate_row_delta)}</span><span>Rows / columns: {signed(comparison.changes.row_delta)} / {signed(comparison.changes.column_delta)}</span><span>Added columns: {comparison.changes.added_columns.join(", ") || "None"}</span><span>Removed columns: {comparison.changes.removed_columns.join(", ") || "None"}</span></div></div>{!comparison.has_saved_transformations && <p className="profile-method-note">No saved transformations are configured. Both snapshots therefore describe the same source data.</p>}</> : <EmptyState title="Comparison unavailable" detail="A comparison will appear when saved transformations are available." />}
                    </article>
                    <article className="profile-panel"><PanelTitle title="Detected data quality signals" subtitle="Signals are descriptive and do not change source data." /><IssueList issues={profile.potential_issues} /></article>
                    <article className="profile-panel"><PanelTitle title="Column indicators" subtitle="Review missingness, constants, cardinality and inferred type consistency." />
                        <div className="profile-table-wrap"><table className="data-table profile-table"><thead><tr><th>Column</th><th>Type</th><th>Missing</th><th>Indicators</th></tr></thead><tbody>{columns.map((column) => <tr key={column.name}><td>{column.name}</td><td>{humanize(column.semantic_type)}</td><td>{number(column.missing_count)} ({percent(column.missing_percentage)})</td><td>{column.quality_indicators.length ? column.quality_indicators.map(humanize).join(" · ") : <span className="profile-good">No detected structural issue</span>}</td></tr>)}</tbody></table></div>
                    </article>
                </>}

                {tab === "Distributions" && <>
                    <article className="profile-panel profile-distribution-toolbar"><div><PanelTitle title="Column distribution" subtitle="Select a loaded column to inspect its values." /></div><select aria-label="Distribution column" className="form-input" value={distribution?.name || ""} onChange={(event) => setDistributionColumn(event.target.value)}>{columns.map((column) => <option key={column.name} value={column.name}>{column.name} · {humanize(column.semantic_type)}</option>)}</select></article>
                    <div className="profile-distribution-grid">
                        <article className="profile-panel"><PanelTitle title={distribution?.semantic_type === "integer" || distribution?.semantic_type === "decimal" || distribution?.semantic_type === "numeric_string" ? "Numerical histogram" : "Value frequency"} subtitle={distribution?.name || "No column selected"} />
                            {distributionHistogram?.counts?.length ? <Histogram data={distributionHistogram} /> : distributionRows.length ? <FrequencyChart rows={distributionRows} /> : <EmptyState title="No distribution available" detail="This column has no non-missing values to chart." />}
                            {distribution?.semantic_type === "datetime" && <TemporalTable rows={distribution.date_analysis?.temporal_distribution || []} />}
                        </article>
                        <article className="profile-panel"><PanelTitle title="Missing values by column" subtitle="Highest missing-value percentages in the currently loaded columns." />{missingRows.length ? <ResponsiveContainer width="100%" height={300}><BarChart data={missingRows} layout="vertical" margin={{ left: 16, right: 20 }}><CartesianGrid strokeDasharray="3 3" horizontal={false} /><XAxis type="number" domain={[0, 100]} unit="%" /><YAxis type="category" dataKey="name" width={100} tick={{ fontSize: 11 }} /><Tooltip formatter={(value) => [`${Number(value).toFixed(1)}%`, "Missing"]} /><Bar dataKey="missing_percentage" fill="#d09a00" radius={[0, 5, 5, 0]} /></BarChart></ResponsiveContainer> : <EmptyState title="No columns available" detail="There are no column statistics to display." />}</article>
                    </div>
                    {distribution?.statistics?.box_plot && <article className="profile-panel"><PanelTitle title="Box plot" subtitle="Quartiles, median and observed range. IQR fences flag values for review." /><BoxPlotSummary summary={distribution.statistics.box_plot} /><div className="profile-box-summary">{Object.entries(distribution.statistics.box_plot).map(([label, value]) => <Kpi key={label} label={humanize(label)} value={number(value)} />)}</div><p className="profile-method-note">Potential outliers: {number(distribution.statistics.iqr_outlier_count)} using {distribution.statistics.outlier_method}. Preview is limited to {distribution.statistics.outlier_observation_limit} row observations per column.</p></article>}
                </>}

                {tab === "Correlations" && <>
                    <article className="profile-panel"><div className="profile-panel-head"><PanelTitle title="Correlation matrix" subtitle="Pairwise numeric associations. Association does not establish causation." /><label className="profile-control">Method<select className="form-input" value={correlationMethod} onChange={(event) => setCorrelationMethod(event.target.value)}><option value="pearson">Pearson</option><option value="spearman">Spearman</option></select></label></div>
                        {tabLoading ? <LoadingState label="Calculating correlations…" /> : tabError ? <ErrorState message={tabError} /> : correlation?.view === view && correlation?.columns?.length ? <CorrelationHeatmap data={correlation} method={correlationMethod} /> : <EmptyState title="No eligible numeric columns" detail="At least two numeric columns with sufficient paired observations are needed for correlations." />}
                    {correlation?.view === view && correlation?.methodology?.sampled && <p className="profile-method-note">Correlation uses a deterministic sample of {number(correlation.methodology.sample_rows)} of {number(correlation.methodology.source_rows)} rows. Pairwise observation counts refer to the analyzed rows.</p>}
                    </article>
                    {correlation?.view === view && correlation?.strong_correlations?.[correlationMethod]?.length > 0 && <article className="profile-panel"><PanelTitle title="Strong associations" subtitle="Absolute correlation of 0.70 or greater." /><div className="profile-strong-pairs">{correlation.strong_correlations[correlationMethod].map((pair) => <div key={`${pair.column_a}-${pair.column_b}`}><strong>{pair.column_a}</strong><span>↔</span><strong>{pair.column_b}</strong><b>{pair.correlation.toFixed(2)}</b><small>{humanize(pair.direction)} · {number(pair.pairwise_observations)} paired rows</small></div>)}</div></article>}
                </>}

                {tab === "Data Preview" && <article className="profile-panel"><PanelTitle title={`${view === "original" ? "Original" : "Transformed"} data preview`} subtitle="A maximum of 50 rows is shown. Preview values are read-only." />
                    {tabLoading ? <LoadingState label="Loading preview…" /> : tabError ? <ErrorState message={tabError} /> : preview?.view === view && preview?.columns?.length ? <><div className="profile-table-wrap"><table className="data-table profile-table preview-table"><thead><tr>{preview.columns.map((column) => <th key={column}>{column}</th>)}</tr></thead><tbody>{preview.data.map((row, index) => <tr key={index}>{preview.columns.map((column) => <td key={column}>{formatCell(row[column])}</td>)}</tr>)}</tbody></table></div><div className="profile-preview-foot">Showing {number(preview.data.length)} of {number(preview.total_rows)} rows{preview.truncated ? " · preview limited to 50 rows" : ""}</div></> : <EmptyState title="No preview rows" detail="This dataset has no rows to preview." />}
                </article>}
            </div>
            {loading && profile && <div className="profile-refreshing" role="status"><span className="profile-spinner small" />Refreshing profile…</div>}
        </section>
    );
}

function Kpi({ label, value, detail, tone }) {
    return <article className={`profile-kpi ${tone ? `tone-${tone}` : ""}`}><span>{label}</span><strong>{value}</strong>{detail && <small>{detail}</small>}</article>;
}

function PanelTitle({ title, subtitle }) { return <div className="profile-panel-title"><h2>{title}</h2>{subtitle && <p>{subtitle}</p>}</div>; }

function QualityBars({ components }) {
    return <div className="profile-quality-bars">{Object.entries(components).map(([name, value]) => <div key={name} className="profile-quality-item"><div><span>{humanize(name)}</span><strong>{value == null ? "Not measurable" : `${Number(value).toFixed(1)}%`}</strong></div><div className="profile-progress"><span style={{ width: `${value == null ? 0 : Math.max(0, Math.min(100, value))}%` }} /></div></div>)}</div>;
}

function IssueList({ issues }) {
    if (!issues?.length) return <EmptyState title="No structural signals detected" detail="No missingness, duplicate rows, or other configured checks were triggered." />;
    return <div className="profile-issues">{issues.map((issue, index) => <article key={`${issue.issue_type || issue.code}-${issue.column || index}`} className={`profile-issue severity-${issue.severity}`}>
        <span className="profile-issue-mark" aria-label={issue.severity}>{issue.severity === "warning" ? "!" : "i"}</span>
        <div><strong>{humanize(issue.issue_type || issue.code)}{issue.column ? ` · ${issue.column}` : ""}</strong><p>{issue.explanation || issue.message}</p></div>
        <b className="profile-issue-count">{number(issue.affected_count)} {issue.affected_unit || ""}<small>{percent(issue.affected_percentage)}</small></b>
        <details className="profile-issue-details"><summary>Detection method and evidence</summary><p>{issue.detection_method}</p>{Object.keys(issue.supporting_statistics || {}).length > 0 && <pre>{JSON.stringify(issue.supporting_statistics, null, 2)}</pre>}</details>
    </article>)}</div>;
}

function ColumnDetails({ column, histogram }) {
    if (!column) return <article className="profile-panel"><EmptyState title="Select a column" detail="Choose a column to see its detailed statistics." /></article>;
    return <article className="profile-panel profile-column-details"><PanelTitle title={column.name} subtitle={`${humanize(column.semantic_type)} · physical ${column.physical_type}`} />
        <div className="profile-detail-tags">{column.quality_indicators.map((item) => <span key={item} className="profile-type-pill warning">{humanize(item)}</span>)}</div>
        <div className="profile-detail-grid"><Detail label="Non-missing" value={number(column.count)} /><Detail label="Missing" value={`${number(column.missing_count)} · ${percent(column.missing_percentage)}`} /><Detail label="Unique" value={number(column.unique_count)} /><Detail label="Cardinality" value={percent(column.cardinality_ratio == null ? null : column.cardinality_ratio * 100)} /></div>
        {column.statistics?.mean != null && <><div className="profile-detail-grid"><Detail label="Mean" value={number(column.statistics.mean)} /><Detail label="Median" value={number(column.statistics.median)} /><Detail label="Mode" value={(column.statistics.mode || []).map(number).join(", ") || "—"} /><Detail label="Range" value={`${number(column.statistics.minimum)} – ${number(column.statistics.maximum)}`} /><Detail label="Std. deviation" value={number(column.statistics.standard_deviation)} /><Detail label="Variance" value={number(column.statistics.variance)} /><Detail label="Skewness" value={number(column.statistics.skewness)} /><Detail label="Kurtosis" value={number(column.statistics.kurtosis)} /><Detail label="Zeros / negatives" value={`${number(column.statistics.zero_count)} / ${number(column.statistics.negative_count)}`} /><Detail label="IQR outliers" value={number(column.statistics.iqr_outlier_count)} /></div><PercentileTable values={column.statistics.percentiles} /><BoxPlotSummary summary={column.statistics.box_plot} />{histogram && <Histogram data={histogram} compact />}</>}
        {column.date_analysis && <div className="profile-detail-grid"><Detail label="Earliest" value={column.date_analysis.earliest || "—"} /><Detail label="Latest" value={column.date_analysis.latest || "—"} /><Detail label="Invalid dates" value={number(column.date_analysis.invalid_date_count)} /><Detail label="Format consistency" value={percent(column.date_analysis.date_format_consistency == null ? null : column.date_analysis.date_format_consistency * 100)} /><Detail label="Detection sample" value={`${number(column.type_detection?.date_detection_sample_size)} values · ${percent(column.type_detection?.date_detection_sample_ratio == null ? null : column.type_detection.date_detection_sample_ratio * 100)} parsed`} /></div>}
        {column.statistics?.average_text_length != null && <div className="profile-detail-grid"><Detail label="Min text length" value={number(column.statistics.minimum_text_length)} /><Detail label="Avg text length" value={number(column.statistics.average_text_length)} /><Detail label="Max text length" value={number(column.statistics.maximum_text_length)} /><Detail label="Format variants" value={number(column.category_format_analysis?.inconsistent_value_count)} /></div>}
        {column.distribution?.values?.length > 0 && <div className="profile-top-values"><h3>Most frequent values</h3>{column.distribution.values.map((row) => <div key={String(row.value)}><span>{String(row.value)}</span><b>{number(row.count)}</b><small>{percent(row.percentage)}</small></div>)}</div>}
        {column.statistics?.outlier_observations?.length > 0 && <div className="profile-top-values"><h3>Outlier observations for review</h3>{column.statistics.outlier_observations.slice(0, 8).map((row) => <div key={row.row_index}><span>Row {number(row.row_index + 1)}</span><b>{number(row.value)}</b><small>source row</small></div>)}</div>}
        <p className="profile-detection-note">{column.type_detection?.reason}</p>
    </article>;
}

function Detail({ label, value }) { return <div className="profile-detail"><span>{label}</span><strong>{value}</strong></div>; }
function ComparisonSnapshot({ title, snapshot }) { return <div className="profile-comparison-snapshot"><h3>{title}</h3><strong>{snapshot.data_quality.score == null ? "—" : `${snapshot.data_quality.score} / 100`}</strong><span>{number(snapshot.total_rows)} rows · {number(snapshot.total_columns)} columns</span><span>{number(snapshot.missing_value_count)} missing · {number(snapshot.duplicate_row_count)} duplicates</span></div>; }
function PercentileTable({ values }) { return <div className="profile-percentiles"><h3>Percentiles</h3>{Object.entries(values || {}).map(([key, value]) => <span key={key}>P{key}<b>{number(value)}</b></span>)}</div>; }
function BoxPlotSummary({ summary }) {
    if (!summary) return null;
    const min = Number(summary.whisker_minimum ?? summary.minimum);
    const max = Number(summary.whisker_maximum ?? summary.maximum);
    const span = max - min || 1;
    const position = (value) => `${Math.max(0, Math.min(100, ((Number(value) - min) / span) * 100))}%`;
    return <div className="profile-boxplot" role="img" aria-label={`Box plot: minimum ${summary.minimum}, first quartile ${summary.q1}, median ${summary.median}, third quartile ${summary.q3}, maximum ${summary.maximum}`}>
        <div className="profile-boxplot-track"><span className="profile-boxplot-whisker" style={{ left: position(min), width: `${Math.max(0, Number(position(max).slice(0, -1)) - Number(position(min).slice(0, -1)))}%` }} /><span className="profile-boxplot-cap" style={{ left: position(min) }} /><span className="profile-boxplot-cap" style={{ left: position(max) }} /><span className="profile-boxplot-box" style={{ left: position(summary.q1), width: `${Math.max(1, Number(position(summary.q3).slice(0, -1)) - Number(position(summary.q1).slice(0, -1)))}%` }} /><span className="profile-boxplot-median" style={{ left: position(summary.median) }} /></div>
        <div className="profile-boxplot-labels"><span>Whisker {number(min)}</span><span>Q1 {number(summary.q1)}</span><span>Median {number(summary.median)}</span><span>Q3 {number(summary.q3)}</span><span>Whisker {number(max)}</span></div>
    </div>;
}
function SortHeader({ label, onClick }) { return <th><button className="profile-sort-button" onClick={onClick}>{label}<span aria-hidden="true">↕</span></button></th>; }
function Histogram({ data, compact = false }) {
    const rows = data.counts.map((count, index) => ({ bin: `${short(data.bin_edges[index])}–${short(data.bin_edges[index + 1])}`, count }));
    return <div className={compact ? "profile-chart compact" : "profile-chart"}><ResponsiveContainer width="100%" height={compact ? 190 : 280}><BarChart data={rows} margin={{ left: 0, right: 12, bottom: 24 }}><CartesianGrid strokeDasharray="3 3" vertical={false} /><XAxis dataKey="bin" tick={{ fontSize: 10 }} angle={-25} textAnchor="end" interval="preserveStartEnd" /><YAxis allowDecimals={false} tick={{ fontSize: 10 }} /><Tooltip formatter={(value) => [value, "Rows"]} /><Bar dataKey="count" fill="#087a86" radius={[4, 4, 0, 0]} /></BarChart></ResponsiveContainer></div>;
}
function FrequencyChart({ rows }) { return <ResponsiveContainer width="100%" height={280}><BarChart data={rows} margin={{ left: 0, right: 12, bottom: 36 }}><CartesianGrid strokeDasharray="3 3" vertical={false} /><XAxis dataKey="value" tick={{ fontSize: 10 }} angle={-25} textAnchor="end" interval={0} /><YAxis allowDecimals={false} tick={{ fontSize: 10 }} /><Tooltip formatter={(value, name, item) => [`${value} (${percent(item.payload.percentage)})`, "Rows"]} /><Bar dataKey="count" fill="#005b7f" radius={[4, 4, 0, 0]} /></BarChart></ResponsiveContainer>; }
function TemporalTable({ rows }) { return <div className="profile-temporal">{rows.map((row) => <span key={row.period}>{row.period}<b>{number(row.count)}</b></span>)}</div>; }
function CorrelationHeatmap({ data, method }) {
    const matrix = data.methods?.[method] || {};
    const columns = data.columns || [];
    return <div className="profile-heatmap-wrap"><table className="profile-heatmap"><thead><tr><th aria-label="Column" />{columns.map((column) => <th key={column} title={column}>{column}</th>)}</tr></thead><tbody>{columns.map((row) => <tr key={row}><th title={row}>{row}</th>{columns.map((column) => {
        const value = matrix[row]?.[column];
        const count = data.pairwise_observation_counts?.[row]?.[column];
        const strength = value == null ? 0 : Math.abs(value);
        const positive = value >= 0;
        const color = value == null ? "#f2f4f6" : positive ? `rgba(0, 112, 110, ${0.12 + strength * 0.68})` : `rgba(177, 76, 89, ${0.12 + strength * 0.68})`;
        return <td key={column} style={{ background: color, color: strength > 0.62 ? "#fff" : "#24313c" }} title={`${row} × ${column}: ${value == null ? "not available" : value.toFixed(3)} · ${number(count)} paired rows`}>{value == null ? "—" : value.toFixed(2)}</td>;
    })}</tr>)}</tbody></table></div>;
}
function EmptyState({ title, detail }) { return <div className="profile-empty"><strong>{title}</strong><span>{detail}</span></div>; }
function LoadingState({ label }) { return <div className="profile-state" role="status"><span className="profile-spinner" />{label}</div>; }
function ErrorState({ message }) { return <div className="profile-inline-error" role="alert">{message}</div>; }
function humanize(value) { return String(value || "").replaceAll("_", " ").replace(/\b\w/g, (letter) => letter.toUpperCase()); }
function short(value) { return new Intl.NumberFormat(undefined, { notation: "compact", maximumFractionDigits: 2 }).format(value); }
function signed(value) { return value > 0 ? `+${number(value)}` : number(value); }
function formatCell(value) { if (value == null) return "—"; if (typeof value === "object") return JSON.stringify(value); return String(value); }

export default DatasetProfile;
