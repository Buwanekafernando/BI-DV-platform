import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import api from "../services/api";
import TransformPanel from "./TransformPanel";
import "./DataPreparation.css";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { formatProfileNumber, formatProfileScore, profileScoreWidth } from "../utils/profileFormat";

const formatNumber = (value) => formatProfileNumber(value);
const formatPercent = (value) => {
    const parsed = typeof value === "number" ? value : Number(value);
    return value == null || !Number.isFinite(parsed) ? "Not available" : `${parsed.toFixed(1)}%`;
};

function recommendationStep(item) {
    const params = { ...item.suggested_parameters };
    if (item.issue_type === "duplicate_rows") return { type: "drop_duplicates", params, description: "Remove exact duplicate rows" };
    if (item.issue_type === "inconsistent_category_formatting") return { type: "normalize_text", params, description: `Normalize ${item.column}` };
    if (item.issue_type === "missing_values") return { type: "impute", params, description: `${params.method || "mode"} imputation for ${item.column}` };
    if (item.issue_type === "statistical_outliers") return { type: "flag_outliers", params, description: `Flag IQR outliers in ${item.column}` };
    if (item.issue_type === "mixed_type") return { type: "convert_type", params: { column: item.column, target_type: "numeric", allow_failures: false }, description: `Convert ${item.column}` };
    return null;
}

function DataPreparation({ datasetId, datasetName }) {
    const [profile, setProfile] = useState(null);
    const [transformedProfile, setTransformedProfile] = useState(null);
    const [recommendations, setRecommendations] = useState([]);
    const [recommendationsError, setRecommendationsError] = useState("");
    const [history, setHistory] = useState([]);
    const [selected, setSelected] = useState({});
    const [params, setParams] = useState({});
    const [steps, setSteps] = useState([]);
    const [originalPreview, setOriginalPreview] = useState(null);
    const [preview, setPreview] = useState(null);
    const [duplicateColumns, setDuplicateColumns] = useState([]);
    const [duplicateAnalysis, setDuplicateAnalysis] = useState(null);
    const [conversionWarnings, setConversionWarnings] = useState([]);
    const [loading, setLoading] = useState(Boolean(datasetId));
    const [error, setError] = useState("");
    const [success, setSuccess] = useState("");
    const [activeSection, setActiveSection] = useState("overview");
    const [datasetView, setDatasetView] = useState("transformed");
    const workspaceRequest = useRef(0);

    const loadWorkspace = useCallback(async () => {
        if (!datasetId) {
            setProfile(null); setTransformedProfile(null); setRecommendations([]); setHistory([]);
            setRecommendationsError("");
            setOriginalPreview(null); setPreview(null); setLoading(false);
            setError("Select a dataset to analyze its data quality and preparation options.");
            return;
        }
        const requestNumber = ++workspaceRequest.current;
        setLoading(true); setError("");
        const results = await Promise.allSettled([
            api.get(`/datasets/${datasetId}/profile?view=original`),
            api.get(`/datasets/${datasetId}/profile?view=transformed`),
            api.get(`/data-prep/${datasetId}/recommendations?view=${datasetView}`),
            api.get(`/data-prep/${datasetId}/history`),
            api.get(`/datasets/${datasetId}/preview?view=original&limit=20`),
            api.get(`/datasets/${datasetId}/preview?view=transformed&limit=20`),
        ]);
        if (requestNumber !== workspaceRequest.current) return;

        const failures = [];
        const apply = (index, setter, select) => {
            const result = results[index];
            if (result.status === "fulfilled") setter(select(result.value.data));
            else failures.push(result.reason?.response?.data?.detail || "A dataset analysis request failed.");
        };
        apply(0, setProfile, data => data);
        apply(1, setTransformedProfile, data => data);
        if (results[2].status === "fulfilled") {
            setRecommendations(results[2].value.data.recommendations || []);
            setRecommendationsError("");
        } else {
            setRecommendations([]);
            setRecommendationsError(results[2].reason?.response?.data?.detail || "Preprocessing recommendations could not be loaded.");
        }
        apply(3, data => { setHistory(data); setSteps(data); }, data => data.transformations || []);
        apply(4, setOriginalPreview, data => data);
        apply(5, setPreview, data => data);
        setError([...new Set(failures)].join(" "));
        setLoading(false);
    }, [datasetId, datasetView]);

    useEffect(() => {
        setProfile(null); setTransformedProfile(null); setRecommendations([]); setRecommendationsError(""); setHistory([]); setSteps([]);
        setOriginalPreview(null); setPreview(null); setSelected({}); setParams({}); setError("");
        void loadWorkspace();
        return () => { workspaceRequest.current += 1; };
    }, [loadWorkspace]);

    const selectedRecommendations = useMemo(() => recommendations.filter((item) => selected[item.id]), [recommendations, selected]);
    const activeProfile = datasetView === "original" ? profile : transformedProfile;
    const toggleRecommendation = (item) => {
        setSelected((current) => ({ ...current, [item.id]: !current[item.id] }));
        setParams((current) => ({ ...current, [item.id]: current[item.id] || item.suggested_parameters }));
    };

    const queueSelected = () => {
        const chosen = selectedRecommendations.map((item) => {
            const base = recommendationStep(item);
            if (!base) return null;
            return { ...base, params: { ...base.params, ...(params[item.id] || {}) }, id: item.id };
        }).filter(Boolean);
        if (!chosen.length) { setError("The selected suggestions need manual review and cannot be queued automatically."); return; }
        setSteps((current) => [...current, ...chosen]); setSelected({}); setSuccess(`${chosen.length} step${chosen.length === 1 ? "" : "s"} added to the review sequence. Preview before saving.`); setError("");
    };

    const previewSteps = async (nextSteps = steps) => {
        setLoading(true); setError(""); setSuccess("");
        try {
            const result = await api.post(`/data-prep/${datasetId}/preview`, { transformations: nextSteps });
            setPreview({ data: result.data.data, columns: result.data.columns, total_rows: result.data.total_rows, truncated: result.data.truncated, source_row_numbers: result.data.source_row_numbers, changed_value_preview: result.data.changed_value_preview });
            setConversionWarnings(result.data.conversion_warnings || []);
            setProfile((current) => current ? { ...current, pendingPreviewSummary: result.data.summary } : current);
            setSuccess("Preview calculated with the same transformation engine used when saving.");
            setActiveSection("preview");
        } catch (requestError) { setError(requestError.response?.data?.detail || "Transformation preview failed. No definitions were saved."); }
        finally { setLoading(false); }
    };

    const saveSteps = async () => {
        if (!window.confirm("Apply and save this reviewed transformation sequence? The original uploaded file will remain unchanged.")) return;
        setLoading(true); setError(""); setSuccess("");
        try {
            await api.put(`/data-prep/${datasetId}/save`, { transformations: steps });
            setSuccess("Approved transformation definitions saved. Recalculating profile and comparison…");
            await loadWorkspace();
            setActiveSection("comparison");
        } catch (requestError) { setError(requestError.response?.data?.detail || "Could not save transformations. Existing saved steps remain unchanged."); }
        finally { setLoading(false); }
    };

    const undo = async () => {
        if (!history.length) return;
        setLoading(true); setError("");
        try { await api.post(`/data-prep/${datasetId}/undo`); await loadWorkspace(); setSuccess("The most recent saved step was undone."); }
        catch (requestError) { setError(requestError.response?.data?.detail || "Could not undo the latest step."); }
        finally { setLoading(false); }
    };

    const reset = async () => {
        if (!window.confirm("Reset all saved transformations and show the original uploaded dataset? This cannot be undone.")) return;
        setLoading(true); setError("");
        try { await api.post(`/data-prep/${datasetId}/reset`); await loadWorkspace(); setSuccess("Transformation history reset. The original upload was preserved."); }
        catch (requestError) { setError(requestError.response?.data?.detail || "Could not reset transformations."); }
        finally { setLoading(false); }
    };

    const analyzeDuplicates = async () => {
        setLoading(true); setError("");
        try {
            const key = duplicateColumns.length ? `?columns=${encodeURIComponent(duplicateColumns.join(","))}` : "";
            const result = await api.get(`/data-prep/${datasetId}/duplicates${key}`); setDuplicateAnalysis(result.data);
        } catch (requestError) { setError(requestError.response?.data?.detail || "Duplicate analysis failed."); }
        finally { setLoading(false); }
    };

    const removeStep = (index) => setSteps((current) => current.filter((_, position) => position !== index));
    const editStep = (index) => setSteps((current) => {
        const edited = window.prompt("Edit transformation parameters as JSON", JSON.stringify(current[index]?.params || {}));
        if (edited == null) return current;
        try { const params = JSON.parse(edited); return current.map((step, position) => position === index ? { ...step, params } : step); }
        catch { window.alert("Enter valid JSON parameters."); return current; }
    });
    const moveStep = (index, offset) => setSteps((current) => {
        const destination = index + offset; if (destination < 0 || destination >= current.length) return current;
        const copy = [...current]; [copy[index], copy[destination]] = [copy[destination], copy[index]]; return copy;
    });
    const exportCsv = async () => {
        try {
            const result = await api.get(`/data-prep/${datasetId}/export.csv`, { responseType: "blob" });
            const url = URL.createObjectURL(result.data); const link = document.createElement("a"); link.href = url; link.download = "cleaned-dataset.csv"; link.click(); URL.revokeObjectURL(url);
        } catch (requestError) { setError(requestError.response?.data?.detail || "Cleaned dataset export failed."); }
    };

    const sections = [
        ["overview", "Overview"], ["recommendations", "Recommendations"], ["manual", "Manual transformations"],
        ["preview", "Transformation preview"], ["history", "History"], ["comparison", "Comparison"], ["cleaned", "Cleaned preview"],
    ];

    return <main className="prep-workspace">
        <header className="prep-header"><div><span className="prep-eyebrow">DATA WORKSPACE</span><h1>Data preparation</h1><p>Review detected issues, preview changes, and save only the transformations you approve.</p></div><div className="prep-version">Source data preserved</div></header>
        <nav className="prep-nav" aria-label="Preparation sections">{sections.map(([key, label]) => <button key={key} className={activeSection === key ? "active" : ""} onClick={() => setActiveSection(key)}>{label}</button>)}</nav>
        {loading && activeProfile && <div className="prep-loading" role="status">Updating dataset analysis…</div>}
        {error && <div className="prep-alert prep-error" role="alert">{error}{datasetId && <button className="prep-button" onClick={loadWorkspace} disabled={loading}>Retry</button>}</div>}{success && <div className="prep-alert prep-success" role="status">{success}</div>}
        {!datasetId ? <WorkspaceState title="Choose a dataset" message="Select an authorized dataset from the application header before opening Data Preparation." /> : loading && !activeProfile ? <WorkspaceState title="Analyzing dataset" message="Loading the selected dataset profile, recommendations, and preview." loading /> : !activeProfile ? <WorkspaceState title="Dataset analysis unavailable" message="The profile could not be loaded. Review the error above and retry." retry={loadWorkspace} /> : <>
        <div className="prep-dataset-context"><div><span>Selected dataset</span><strong>{datasetName || datasetId}</strong><small>Preparation is based on the {datasetView} dataset view.</small></div><label>Dataset view<select aria-label="Dataset view for preparation analysis" value={datasetView} onChange={event => setDatasetView(event.target.value)}><option value="transformed">Current transformed view</option><option value="original">Original uploaded data</option></select></label></div>
        {activeSection === "overview" && <section className="prep-kpi-grid">
            <Kpi label="Rows" value={activeProfile?.total_rows} note={`${formatNumber(activeProfile?.total_columns)} columns`} />
            <Kpi label="Quality score" displayValue={formatProfileScore(activeProfile?.data_quality?.score)} note={activeProfile?.data_quality?.score == null ? "Score is unavailable for this dataset view" : "Same Phase 1 scoring method"} />
            <Kpi label="Missing values" value={activeProfile?.missing_value_count} note={formatPercent(activeProfile?.missing_value_percentage)} />
            <Kpi label="Duplicate rows" value={activeProfile?.duplicate_row_count} note="Review before removal" />
            <article className="prep-panel prep-span"><h2>Data quality dimensions</h2><div className="prep-dimensions">{Object.entries(activeProfile?.data_quality?.components || {}).map(([name, value]) => <div key={name}><span>{name.replaceAll("_", " ")}</span><strong>{formatProfileScore(value)}</strong><div className="prep-meter"><i style={{ width: profileScoreWidth(value) }} /></div></div>)}</div><p className="prep-note">Scores describe structural quality only. They do not measure business accuracy. An unusual value is not treated as invalid by itself.</p></article>
        </section>}
        {activeSection === "recommendations" && <section className="prep-section"><div className="prep-section-head"><div><h2>Intelligent recommendations</h2><p>Rules and statistics based on this dataset’s Phase 1 profile. Nothing is applied automatically.</p></div><button className="prep-button primary" onClick={queueSelected} disabled={!selectedRecommendations.length}>Add selected to review sequence ({selectedRecommendations.length})</button></div>
            {recommendationsError ? <WorkspaceState title="Recommendations unavailable" message={recommendationsError} retry={loadWorkspace} /> : recommendations.length === 0 ? <Empty>No actionable structural issues were detected in this view.</Empty> : recommendations.map((item) => <article className={`prep-recommendation risk-${item.risk_level}`} key={item.id}>
                <label className="prep-rec-select"><input type="checkbox" checked={Boolean(selected[item.id])} onChange={() => toggleRecommendation(item)} disabled={!item.applicable} /><span /></label>
                <div className="prep-rec-content"><div className="prep-rec-heading"><div><span className={`prep-risk risk-${item.risk_level}`}>{item.risk_level} risk</span><h3>{item.technique.replaceAll("_", " ")}{item.column ? ` · ${item.column}` : ""}</h3></div><strong>{formatNumber(item.affected_record_count)} {item.issue_type === "duplicate_rows" ? "rows" : "records"} · {formatPercent(item.affected_percentage)}</strong></div>
                    <p>{item.explanation}</p><details><summary>Why this suggestion · supporting evidence</summary><pre>{JSON.stringify(item.supporting_evidence, null, 2)}</pre><p>{item.potential_impact}</p><p><b>Alternatives:</b> {item.alternatives.join(", ")}</p></details>
                    {item.applicable && selected[item.id] && item.issue_type === "missing_values" && <div className="prep-inline-controls"><label>Method<select value={params[item.id]?.method || "mode"} onChange={(event) => setParams((current) => ({ ...current, [item.id]: { ...current[item.id], method: event.target.value } }))}><option value="mean">Mean</option><option value="median">Median</option><option value="mode">Mode</option><option value="constant">User-defined constant</option><option value="knn">KNN (optional)</option></select></label>{params[item.id]?.method === "constant" && <label>Fill value<input value={params[item.id]?.value ?? ""} onChange={(event) => setParams((current) => ({ ...current, [item.id]: { ...current[item.id], value: event.target.value } }))} /></label>}</div>}
                    {item.manual_review_required && <small>Manual review required · suggested values are editable before preview.</small>}
                </div>
            </article>)}
            <DuplicateTool columns={activeProfile?.columns || []} selected={duplicateColumns} setSelected={setDuplicateColumns} result={duplicateAnalysis} onAnalyze={analyzeDuplicates} />
        </section>}
        {activeSection === "manual" && <section className="prep-section"><div className="prep-section-head"><div><h2>Manual transformations</h2><p>Build explicit, ordered steps. Invalid operations are reported instead of silently skipped.</p></div></div><TransformPanel columns={activeProfile?.columns || []} onAddStep={(step) => setSteps((current) => [...current, step])} phaseTwo /><StepList steps={steps} removeStep={removeStep} moveStep={moveStep} editStep={editStep} /></section>}
        {activeSection === "preview" && <section className="prep-section"><div className="prep-section-head"><div><h2>Transformation preview</h2><p>Preview the full sequence from the original source. Preview does not save or alter the uploaded file.</p></div><div className="prep-actions"><button className="prep-button" onClick={() => previewSteps()} disabled={loading}>Preview sequence</button><button className="prep-button primary" onClick={saveSteps} disabled={loading || !steps.length}>Approve and save</button></div></div>
            {conversionWarnings.map((warning) => <div className="prep-alert prep-error" role="alert" key={`${warning.step_index}-${warning.column}`}><strong>{warning.column}: {formatNumber(warning.failed_count)} failed conversions</strong><p>{warning.note}</p><ul>{warning.affected_rows.map((row) => <li key={row.row}>Row {row.row}: {row.original_value}</li>)}</ul><p>Use Edit on that step and explicitly set <code>allow_failures: true</code> only if converting those values to missing is intended.</p></div>)}
            {profile?.pendingPreviewSummary && <Summary summary={profile.pendingPreviewSummary} />}
            <SideBySide before={originalPreview} after={preview} />
        </section>}
        {activeSection === "history" && <section className="prep-section"><div className="prep-section-head"><div><h2>Transformation history</h2><p>Saved definitions are replayed from the unchanged original file.</p></div><div className="prep-actions"><button className="prep-button" onClick={undo} disabled={!history.length || loading}>Undo last saved step</button><button className="prep-button danger" onClick={reset} disabled={!history.length || loading}>Reset to original</button></div></div><StepList steps={history} readOnly /></section>}
        {activeSection === "comparison" && <section className="prep-section"><div className="prep-section-head"><div><h2>Before and after</h2><p>Quality components use the Phase 1 formula for both dataset views.</p></div><button className="prep-button" onClick={loadWorkspace}>Refresh comparison</button></div>{profile && transformedProfile && <><div className="prep-compare-grid"><QualitySnapshot title="Original upload" score={profile.data_quality?.score} components={profile.data_quality?.components} rows={profile.total_rows} missing={profile.missing_value_count} duplicates={profile.duplicate_row_count} issues={profile.potential_issues?.length} /><QualitySnapshot title="Current transformed view" score={transformedProfile.data_quality?.score} components={transformedProfile.data_quality?.components} rows={transformedProfile.total_rows} missing={transformedProfile.missing_value_count} duplicates={transformedProfile.duplicate_row_count} issues={transformedProfile.potential_issues?.length} /></div><QualityDimensionsChart before={profile.data_quality?.components || {}} after={transformedProfile.data_quality?.components || {}} /><IssueComparison original={profile.potential_issues || []} transformed={transformedProfile.potential_issues || []} /></>}<p className="prep-note">Scores describe structural quality and do not establish business accuracy. Unusual values are not automatically invalid.</p></section>}
        {activeSection === "cleaned" && <section className="prep-section"><div className="prep-section-head"><div><h2>Cleaned dataset preview</h2><p>Preview reflects saved transformations. CSV text beginning with spreadsheet formula characters is escaped during export.</p></div><button className="prep-button primary" onClick={exportCsv}>Export transformed CSV</button></div><DataTable data={preview} /></section>}
        </>}
    </main>;
}

function Kpi({ label, value, displayValue, note }) { return <article className="prep-kpi"><span>{label}</span><strong>{displayValue ?? formatNumber(value)}</strong><small>{note}</small></article>; }
function Empty({ children }) { return <div className="prep-empty">{children}</div>; }
function WorkspaceState({ title, message, loading = false, retry }) { return <section className="prep-workspace-state" role={loading ? "status" : undefined}><div className={loading ? "prep-loading-indicator" : "prep-empty-mark"}>{loading ? <span /> : "!"}</div><h2>{title}</h2><p>{message}</p>{retry && <button className="prep-button primary" onClick={retry}>Retry analysis</button>}</section>; }
function StepList({ steps, removeStep, moveStep, editStep, readOnly = false }) { return <article className="prep-panel"><h3>{readOnly ? "Saved steps" : `Review sequence · ${steps.length} steps`}</h3>{!steps.length ? <Empty>No transformations in this sequence.</Empty> : <ol className="prep-step-list">{steps.map((step, index) => <li key={step.id || `${step.type}-${index}`}><div><span>{index + 1}</span><strong>{step.description || step.type.replaceAll("_", " ")}</strong><code>{JSON.stringify(step.params)}</code></div>{!readOnly && <div className="prep-actions"><button aria-label="Move step up" onClick={() => moveStep(index, -1)}>↑</button><button aria-label="Move step down" onClick={() => moveStep(index, 1)}>↓</button><button aria-label="Edit step parameters" onClick={() => editStep(index)}>Edit</button><button aria-label="Remove step" onClick={() => removeStep(index)}>Remove</button></div>}</li>)}</ol>}</article>; }
function Summary({ summary }) { return <div className="prep-summary-grid">{["before", "after"].map((key) => <article key={key}><span>{key === "before" ? "Before preview" : "After preview"}</span><strong>{formatNumber(summary[key].rows)} rows · {formatNumber(summary[key].columns)} columns</strong><small>Missing {formatNumber(summary[key].missing_values)} · duplicates {formatNumber(summary[key].duplicate_rows)} · quality {formatProfileScore(summary[key].data_quality?.score)}</small></article>)}<article><span>Changes</span><strong>{formatNumber(summary.changed_cells)} changed cells</strong><small>{summary.rows_added ? `${formatNumber(summary.rows_added)} rows added · ` : ""}{summary.rows_removed ? `${formatNumber(summary.rows_removed)} rows removed · ` : ""}{formatNumber(summary.removed_columns?.length)} columns removed · {formatNumber(summary.added_columns?.length)} added</small></article>{summary.numeric_statistic_changes?.length > 0 && <article className="prep-summary-stats"><span>Changed numeric statistics</span>{summary.numeric_statistic_changes.slice(0, 8).map((item) => <small key={item.column}><b>{item.column}:</b> {Object.entries(item.metrics).map(([metric, values]) => `${metric} ${values.before ?? "—"} → ${values.after ?? "—"}`).join(" · ")}</small>)}</article>}</div>; }
function DataTable({ data, changedCells = new Set(), rowNumbers = [] }) { if (!data?.columns?.length || !data.data?.length) return <Empty>No preview rows are available.</Empty>; return <div className="prep-table-scroll"><table className="prep-table"><thead><tr>{data.columns.map((column) => <th key={column}>{column}</th>)}</tr></thead><tbody>{data.data.slice(0, 20).map((row, index) => { const rowNumber = rowNumbers[index] || index + 1; return <tr key={`${rowNumber}-${index}`}>{data.columns.map((column) => <td className={changedCells.has(`${rowNumber}:${column}`) ? "prep-changed-value" : ""} key={column}>{row[column] == null ? "—" : String(row[column])}</td>)}</tr>; })}</tbody></table><small>Showing up to 20 of {formatNumber(data.total_rows)} rows. Highlighted cells differ from the original source.</small></div>; }
function SideBySide({ before, after }) { const changedCells = new Set((after?.changed_value_preview || []).map((change) => `${change.row_number}:${change.column}`)); const originalRows = before?.data?.map((_, index) => index + 1) || []; return <div className="prep-side-by-side"><article className="prep-panel"><h3>Original values</h3><DataTable data={before} changedCells={changedCells} rowNumbers={originalRows} /></article><article className="prep-panel"><h3>Proposed values</h3><DataTable data={after} changedCells={changedCells} rowNumbers={after?.source_row_numbers || []} /></article></div>; }
function QualitySnapshot({ title, score, components, rows, missing, duplicates, issues }) { return <article className="prep-panel"><h3>{title}</h3><strong className="prep-score">{formatProfileScore(score)}<small>{score == null ? "" : " / 100"}</small></strong><p>{formatNumber(rows)} rows · {formatNumber(missing)} missing cells · {formatNumber(duplicates)} duplicate rows · {formatNumber(issues)} detected issues</p>{Object.entries(components || {}).map(([key, value]) => <p className="prep-component" key={key}><span>{key.replaceAll("_", " ")}</span><b>{formatProfileScore(value)}</b></p>)}</article>; }
function QualityDimensionsChart({ before, after }) { const data = Object.keys(before).map((key) => ({ dimension: key.replaceAll("_", " "), Original: before[key], Transformed: after[key] })).map(item => ({ ...item, Original: Number.isFinite(item.Original) ? item.Original : null, Transformed: Number.isFinite(item.Transformed) ? item.Transformed : null })).filter((item) => item.Original != null || item.Transformed != null); return <article className="prep-panel"><h3>Quality dimension comparison</h3>{data.length ? <div className="prep-chart" role="img" aria-label="Grouped bar chart comparing original and transformed data quality dimensions"><ResponsiveContainer width="100%" height={250}><BarChart data={data} margin={{ top: 10, right: 20, left: 0, bottom: 10 }}><CartesianGrid strokeDasharray="3 3" /><XAxis dataKey="dimension" tick={{ fontSize: 11 }} /><YAxis domain={[0, 100]} /><Tooltip formatter={(value) => value == null ? "Unavailable" : `${value}/100`} /><Bar dataKey="Original" fill="#b58a2a" radius={[4, 4, 0, 0]} /><Bar dataKey="Transformed" fill="#277887" radius={[4, 4, 0, 0]} /></BarChart></ResponsiveContainer></div> : <Empty>No comparable quality dimensions are available.</Empty>}</article>; }
function IssueComparison({ original, transformed }) { const key = (issue) => `${issue.code}:${issue.column || "dataset"}`; const oldKeys = new Set(original.map(key)); const introduced = transformed.filter((issue) => !oldKeys.has(key(issue))); return <div className="prep-compare-grid"><article className="prep-panel"><h3>Remaining transformed issues</h3>{transformed.length ? transformed.slice(0, 30).map((issue, index) => <p className="prep-component" key={`${key(issue)}-${index}`}><span>{issue.column || "Dataset"} · {issue.explanation}</span><b>{formatNumber(issue.affected_count)} {issue.affected_unit}</b></p>) : <Empty>No structural issues were detected.</Empty>}</article><article className="prep-panel"><h3>Newly introduced issue types</h3>{introduced.length ? introduced.map((issue, index) => <p className="prep-component" key={`${key(issue)}-${index}`}><span>{issue.column || "Dataset"} · {issue.explanation}</span><b>{formatNumber(issue.affected_count)} {issue.affected_unit}</b></p>) : <p>No new issue types were detected in the transformed view.</p>}</article></div>; }
function DuplicateTool({ columns, selected, setSelected, result, onAnalyze }) { return <article className="prep-panel prep-duplicate-tool"><h3>Duplicate review</h3><p>Analyze exact duplicate rows or repeated key values. Identical transactions may be valid.</p><label>Optional key columns<select multiple value={selected} onChange={(event) => setSelected(Array.from(event.target.selectedOptions, (option) => option.value))}>{columns.map((column) => <option key={column.name} value={column.name}>{column.name}</option>)}</select></label><button className="prep-button" onClick={onAnalyze}>Analyze selected key</button>{result && <p><strong>{formatNumber(result.duplicate_row_count)} duplicate rows in {formatNumber(result.duplicate_group_count)} groups</strong>{result.truncated ? " · preview limited" : ""}</p>}</article>; }

export default DataPreparation;
