import { useCallback, useEffect, useRef, useState } from "react";
import api from "../services/api";
import "./MeasureBuilder.css";

function MeasureBuilder({ datasetId, datasetName }) {
    const [measures, setMeasures] = useState([]);
    const [name, setName] = useState("");
    const [formula, setFormula] = useState("");
    const [category, setCategory] = useState("General");
    const [description, setDescription] = useState("");
    const [editingIndex, setEditingIndex] = useState(null);
    const [previewData, setPreviewData] = useState(null);
    const [loading, setLoading] = useState(false);
    const [infoLoading, setInfoLoading] = useState(Boolean(datasetId));
    const [columnsLoading, setColumnsLoading] = useState(Boolean(datasetId));
    const [error, setError] = useState("");
    const [fieldError, setFieldError] = useState("");
    const [success, setSuccess] = useState("");
    const [columns, setColumns] = useState([]);
    const [fieldSearch, setFieldSearch] = useState("");
    const [loadedDatasetName, setLoadedDatasetName] = useState("");
    const [datasetView, setDatasetView] = useState("transformed");
    const dataRequest = useRef(null);

    const visibleColumns = columns.filter(column => column.name.toLowerCase().includes(fieldSearch.toLowerCase()));

    const loadDataset = useCallback(async (signal) => {
        if (!datasetId) {
            setMeasures([]); setLoadedDatasetName(""); setInfoLoading(false);
            return;
        }
        setInfoLoading(true); setError("");
        try {
            const response = await api.get(`/datasets/${datasetId}`, { signal });
            if (signal?.aborted) return;
            setLoadedDatasetName(response.data.name || "");
            try {
                const saved = response.data.measures ? JSON.parse(response.data.measures) : [];
                if (!Array.isArray(saved)) throw new Error("Saved measures must be a list.");
                setMeasures(saved);
            } catch (parseError) {
                setMeasures([]);
                setError(`Saved calculated measures could not be read: ${parseError.message}`);
            }
        } catch (requestError) {
            if (requestError.name !== "CanceledError" && requestError.name !== "AbortError") {
                setError(requestError.response?.data?.detail || "Dataset details could not be loaded. Retry the request.");
            }
        } finally {
            if (!signal?.aborted) setInfoLoading(false);
        }
    }, [datasetId]);

    const loadColumns = useCallback(async (signal) => {
        if (!datasetId) {
            setColumns([]); setColumnsLoading(false);
            return;
        }
        setColumns([]); setColumnsLoading(true); setFieldError("");
        try {
            const response = await api.get(`/datasets/${datasetId}/profile`, { params: { view: datasetView }, signal });
            if (!signal?.aborted) setColumns(response.data.columns || []);
        } catch (requestError) {
            if (requestError.name !== "CanceledError" && requestError.name !== "AbortError") {
                setFieldError(requestError.response?.data?.detail || "Dataset columns could not be loaded. Retry the profile request.");
            }
        } finally {
            if (!signal?.aborted) setColumnsLoading(false);
        }
    }, [datasetId, datasetView]);

    useEffect(() => {
        setMeasures([]); setLoadedDatasetName(""); setPreviewData(null); setName(""); setFormula(""); setEditingIndex(null); setFieldSearch("");
        const controller = new AbortController();
        void loadDataset(controller.signal);
        return () => controller.abort();
    }, [loadDataset]);

    useEffect(() => {
        setColumns([]); setPreviewData(null);
        const controller = new AbortController();
        void loadColumns(controller.signal);
        return () => controller.abort();
    }, [loadColumns]);

    const fetchPreview = useCallback(async (currentMeasures, view = datasetView) => {
        if (!datasetId) { setError("Select a dataset before previewing calculated measures."); return false; }
        dataRequest.current?.abort();
        const controller = new AbortController();
        dataRequest.current = controller;
        setLoading(true); setError(""); setSuccess("");
        try {
            const response = await api.post(`/data-modeling/${datasetId}/preview`, { measures: currentMeasures, view }, { signal: controller.signal });
            if (controller.signal.aborted) return false;
            if (!Array.isArray(response.data?.columns) || !Array.isArray(response.data?.data)) {
                throw new Error("The preview response did not contain a valid tabular result.");
            }
            setPreviewData(response.data);
            return true;
        } catch (requestError) {
            if (requestError.name !== "CanceledError" && requestError.name !== "AbortError") {
                setError(requestError.response?.data?.detail || requestError.message || "Measure preview failed. Review the formula and field types.");
            }
            return false;
        } finally {
            if (!controller.signal.aborted) setLoading(false);
        }
    }, [datasetId, datasetView]);

    const insertColumn = (columnName) => {
        const token = /^[A-Za-z_][A-Za-z0-9_]*$/.test(columnName) ? columnName : `\`${columnName.replaceAll("`", "")}\``;
        setFormula(current => {
            const trimmed = current.trimEnd();
            const needsSpace = /[\w)]$/.test(trimmed) || trimmed.endsWith("`");
            return `${current}${needsSpace ? " " : ""}${token}`;
        });
        setPreviewData(null); setError("");
    };

    const submitMeasure = async () => {
        const cleanName = name.trim();
        const cleanFormula = formula.trim();
        if (!cleanName || !cleanFormula) { setError("Enter both a measure name and a formula."); return; }
        if (cleanName.length > 120) { setError("Measure names must be 120 characters or fewer."); return; }
        if (columns.some(column => column.name === cleanName)) { setError("A raw dataset column already uses this name."); return; }
        if (measures.some((measure, index) => measure.name === cleanName && index !== editingIndex)) { setError(`A measure named “${cleanName}” already exists.`); return; }
        const candidate = { name: cleanName, formula: cleanFormula, category, description: description.trim() || undefined };
        const proposed = editingIndex === null ? [...measures, candidate] : measures.map((measure, index) => index === editingIndex ? candidate : measure);
        if (!await fetchPreview(proposed)) return;
        setMeasures(proposed); setName(""); setFormula(""); setCategory("General"); setDescription(""); setEditingIndex(null);
        setSuccess("Formula validated against the selected dataset view. Save measures to make them available to charts.");
    };

    const editMeasure = (index) => {
        const measure = measures[index];
        setEditingIndex(index); setName(measure.name); setFormula(measure.formula); setCategory(measure.category || "General"); setDescription(measure.description || "");
        setPreviewData(null); setError(""); setSuccess("");
    };

    const removeMeasure = async (index) => {
        const proposed = measures.filter((_, itemIndex) => itemIndex !== index);
        if (!await fetchPreview(proposed)) return;
        setMeasures(proposed);
        if (editingIndex === index) { setEditingIndex(null); setName(""); setFormula(""); setDescription(""); }
        setSuccess("Measure removed from the draft. Save to update the dataset definition.");
    };

    const saveMeasures = async () => {
        if (!await fetchPreview(measures)) return;
        setLoading(true); setError(""); setSuccess("");
        try {
            await api.put(`/data-modeling/${datasetId}/save`, { measures, view: datasetView });
            setSuccess("Measures saved. They are now available in chart and dashboard field selectors.");
        } catch (requestError) {
            setError(requestError.response?.data?.detail || "Measures could not be saved. The previous saved definitions remain in place.");
        } finally { setLoading(false); }
    };

    if (!datasetId) return <section className="page-container card measure-empty-state"><h1>Data modeling</h1><p>Select an authorized dataset from the application header to load its fields and measures.</p></section>;

    return (
        <section className="page-container measure-workspace">
            <header className="measure-header"><div><span className="eyebrow">DATA MODELING</span><h1>Measure &amp; Modeling Builder</h1><p>Dataset: <strong>{datasetName || loadedDatasetName || datasetId}</strong>. Formulas use a restricted arithmetic and aggregate evaluator.</p></div><div className="measure-header-controls"><label>Dataset view<select aria-label="Measure dataset view" value={datasetView} onChange={event => setDatasetView(event.target.value)}><option value="transformed">Current transformed view</option><option value="original">Original uploaded data</option></select></label><button onClick={() => fetchPreview(measures)} disabled={loading || infoLoading} className="btn btn-secondary">{loading ? "Evaluating…" : "Run preview"}</button><button onClick={saveMeasures} disabled={loading || infoLoading || columnsLoading} className="btn btn-primary">Save measures</button></div></header>

            {error && <div className="message-box message-error" role="alert">{error}</div>}{fieldError && <div className="message-box message-error" role="alert">{fieldError}<button className="btn btn-secondary" onClick={() => loadColumns()}>Retry columns</button></div>}{success && <div className="message-box message-success" role="status">{success}</div>}

            <div className="measure-context"><strong>{columnsLoading ? "Loading dataset columns…" : `${columns.length} fields available`}</strong><span>Column list and preview use the {datasetView} dataset view.</span>{infoLoading && <span role="status">Loading saved measures…</span>}</div>
            <div className="measure-layout">
                <div className="measure-editor card">
                    <h2>{editingIndex === null ? "Create a calculated measure" : "Edit calculated measure"}</h2>
                    <div className="measure-form-grid">
                        <label>Measure name<input value={name} onChange={event => setName(event.target.value)} placeholder="Descriptive measure name" maxLength={120} /></label>
                        <label>Category<select value={category} onChange={event => setCategory(event.target.value)}><option>General</option><option>Financial</option><option>Marketing</option><option>Operations</option></select></label>
                    </div>
                    <label>Description (optional)<input value={description} onChange={event => setDescription(event.target.value)} placeholder="Explain what this measure represents" /></label>
                    <label>Formula<textarea value={formula} onChange={event => { setFormula(event.target.value); setPreviewData(null); }} placeholder="Example: Units * `Unit Price` or SUM(Units)" spellCheck="false" /></label>
                    <p className="measure-hint">Supported aggregates: SUM, AVG, COUNT, MIN, MAX. Row-level arithmetic supports +, −, ×, ÷ and parentheses. Functions and Python expressions are not executed.</p>
                    <div className="measure-form-actions"><button className="btn btn-primary" onClick={submitMeasure} disabled={loading || infoLoading || columnsLoading}>{loading ? "Validating…" : editingIndex === null ? "Validate and add" : "Validate changes"}</button>{editingIndex !== null && <button className="btn btn-secondary" onClick={() => { setEditingIndex(null); setName(""); setFormula(""); setDescription(""); }}>Cancel edit</button>}</div>
                    <section className="measure-fields"><div><h3>Available {datasetView} fields</h3><span>Click a field to insert its name into the formula.</span></div>{columnsLoading ? <div className="measure-loading" role="status">Loading columns…</div> : columns.length ? <><input className="measure-field-search" type="search" aria-label="Search available dataset columns" placeholder="Search columns" value={fieldSearch} onChange={event => setFieldSearch(event.target.value)} /><div className="measure-field-list">{visibleColumns.map(column => <button type="button" key={column.name} onClick={() => insertColumn(column.name)} disabled={loading} title={`Insert ${column.name}`}><strong>{column.name}</strong><small>{column.semantic_type || column.dtype || "unknown type"} · {column.unique_count ?? "?"} unique</small></button>)}</div>{!visibleColumns.length && <div className="measure-loading">No columns match this search.</div>}</> : <div className="measure-loading">{fieldError ? "Column metadata is unavailable." : "No columns are available in this dataset view."}</div>}</section>
                </div>

                <aside className="measure-defined card"><div className="measure-defined-heading"><h2>Defined measures</h2><span>{measures.length}</span></div>{infoLoading ? <div className="measure-loading" role="status">Loading saved measures…</div> : !measures.length ? <div className="measure-loading">No measures defined for this dataset.</div> : <div className="measure-list">{measures.map((measure, index) => <article key={`${measure.name}-${index}`}><div><span className="badge badge-primary">{measure.category || "General"}</span><strong>{measure.name}</strong><code>{measure.formula}</code>{measure.description && <p>{measure.description}</p>}</div><div className="measure-item-actions"><button className="btn btn-secondary" onClick={() => editMeasure(index)} disabled={loading}>Edit</button><button className="btn btn-secondary" onClick={() => removeMeasure(index)} disabled={loading}>Remove</button></div></article>)}</div>}</aside>
            </div>

            <section className="measure-preview card"><div><h2>Execution preview</h2><p>Preview evaluates the current measure definitions over a bounded sample from the selected dataset view.</p></div>{previewData ? <div className="measure-table-scroll"><table className="data-table"><thead><tr>{previewData.columns.map(column => <th key={column}>{column}{measures.some(measure => measure.name === column) && <small>Calculated</small>}</th>)}</tr></thead><tbody>{previewData.data.slice(0, 20).map((row, index) => <tr key={index}>{previewData.columns.map(column => <td key={column}>{row[column] == null ? "—" : typeof row[column] === "number" ? row[column].toLocaleString(undefined, { maximumFractionDigits: 4 }) : String(row[column])}</td>)}</tr>)}</tbody></table></div> : <div className="measure-loading">Validate a formula or run preview to see actual dataset results.</div>}</section>
        </section>
    );
}

export default MeasureBuilder;
