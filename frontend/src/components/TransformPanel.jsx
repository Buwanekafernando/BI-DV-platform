import { useState } from "react";

const TYPES = [
    ["impute", "Fill missing values"], ["drop_duplicates", "Remove exact duplicates"],
    ["convert_type", "Convert data type"], ["normalize_text", "Normalize text"],
    ["map_categories", "Map categories"], ["add_missing_indicator", "Add missing indicator"],
    ["replace_values", "Replace selected values"], ["fill_ordered", "Forward / backward fill"],
    ["drop_rows", "Remove rows with missing values"], ["derived_column", "Create calculated column"],
    ["flag_outliers", "Flag outliers"], ["clip", "Clip numeric values"],
    ["round", "Round numeric values"], ["scale", "Scale numeric values"],
    ["log_transform", "Log transformation"], ["rename", "Rename column"],
    ["drop", "Remove column"], ["filter", "Filter rows"], ["sort", "Sort rows"],
];

function TransformPanel({ onAddStep, columns = [], phaseTwo = false }) {
    const [type, setType] = useState("impute");
    const [column, setColumn] = useState("");
    const [method, setMethod] = useState("median");
    const [value, setValue] = useState("");
    const [extra, setExtra] = useState("");
    const [error, setError] = useState("");

    const handleAdd = () => {
        setError("");
        if (["impute", "convert_type", "normalize_text", "map_categories", "add_missing_indicator", "flag_outliers", "clip", "round", "scale", "log_transform", "filter", "sort", "fill_ordered", "drop_rows", "replace_values"].includes(type) && !column) {
            setError("Select a column for this transformation."); return;
        }
        let params = { column };
        if (type === "impute") params = { ...params, method, ...(method === "constant" ? { value } : {}) };
        if (type === "convert_type") params = { ...params, target_type: method, ...(method === "datetime" && extra ? { format: extra } : {}), ...(method === "numeric" && value ? { decimal_separator: value } : {}), ...(method === "numeric" && extra ? { thousands_separator: extra } : {}), allow_failures: false };
        if (type === "normalize_text") params = { ...params, trim: true, collapse_whitespace: true, case: method, empty_to_missing: value === "true" };
        if (type === "map_categories") {
            try { params = { ...params, mapping: JSON.parse(extra || "{}") }; }
            catch { setError("Category mapping must be valid JSON, for example {\"old\": \"new\"}."); return; }
        }
        if (type === "replace_values") {
            try { params = { ...params, mapping: JSON.parse(extra || "{}") }; }
            catch { setError("Replacement values must be valid JSON, for example {\"old\": \"new\"}."); return; }
        }
        if (type === "fill_ordered") params = { column, direction: method, ...(extra ? { order_by: extra } : {}) };
        if (type === "drop_rows") params = { column, where: method };
        if (type === "add_missing_indicator") params.name = extra || undefined;
        if (type === "flag_outliers") params = { ...params, method, ...(method === "zscore" ? { threshold: Number(value || 3) } : {}), ...(method === "iforest" ? { contamination: value || "auto" } : {}), name: extra || undefined };
        if (type === "clip") { params.lower = value === "" ? null : Number(value); params.upper = extra === "" ? null : Number(extra); }
        if (type === "round") params.decimals = Number(value || 0);
        if (type === "scale") params.method = method;
        if (type === "drop_duplicates") params = { keep: method === "all" ? false : method, ...(column ? { columns: [column] } : {}) };
        if (type === "rename") params = { columns: { [column]: value } };
        if (type === "drop") params = { columns: [column] };
        if (type === "filter") params = { column, operator: method, value };
        if (type === "sort") params = { column, ascending: method !== "descending" };
        if (type === "derived_column") params = { name: value, formula: extra };
        onAddStep({ type, params, description: `${type.replaceAll("_", " ")}${column ? ` · ${column}` : ""}` });
        setValue(""); setExtra("");
    };

    const needsColumn = type !== "drop_duplicates";
    return <section className="prep-panel prep-transform-form">
        <h3>Build a manual step</h3>
        <div className="prep-form-grid">
            <label>Transformation<select value={type} onChange={(event) => { setType(event.target.value); setError(""); }}>
                {(phaseTwo ? TYPES : TYPES.filter(([key]) => ["rename", "drop", "filter", "sort"].includes(key))).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
            </select></label>
            {needsColumn && !["derived_column"].includes(type) && <label>Column<select value={column} onChange={(event) => setColumn(event.target.value)}><option value="">Select a column</option>{columns.map((item) => <option key={item.name} value={item.name}>{item.name}</option>)}</select></label>}
            {type === "impute" && <label>Method<select value={method} onChange={(event) => setMethod(event.target.value)}><option value="mean">Mean</option><option value="median">Median</option><option value="mode">Mode</option><option value="constant">Constant</option><option value="knn">KNN (optional)</option></select></label>}
            {type === "impute" && method === "constant" && <label>Fill value<input value={value} onChange={(event) => setValue(event.target.value)} /></label>}
            {type === "convert_type" && <>
                <label>Target type<select value={method} onChange={(event) => setMethod(event.target.value)}>
                    <option value="numeric">Decimal number</option><option value="integer">Integer</option><option value="boolean">Boolean</option><option value="datetime">Date or timestamp</option><option value="text">Text</option>
                </select></label>
                {method === "datetime" && <label>Date format (optional)<input placeholder="%Y-%m-%d" value={extra} onChange={(event) => setExtra(event.target.value)} /></label>}
                {method === "numeric" && <><label>Decimal separator<input maxLength="1" placeholder=". (default)" value={value} onChange={(event) => setValue(event.target.value)} /></label><label>Thousands separator<input maxLength="1" placeholder="Optional" value={extra} onChange={(event) => setExtra(event.target.value)} /></label></>}
            </>}
            {type === "normalize_text" && <><label>Letter case<select value={method} onChange={(event) => setMethod(event.target.value)}><option value="preserve">Preserve case</option><option value="lower">Lowercase</option><option value="upper">Uppercase</option><option value="title">Title case</option></select></label><label>Empty text<select value={value} onChange={(event) => setValue(event.target.value)}><option value="false">Keep as text</option><option value="true">Normalize to missing</option></select></label></>}
            {type === "map_categories" && <label>Mapping JSON<input placeholder={'{"Retail ": "Retail"}'} value={extra} onChange={(event) => setExtra(event.target.value)} /></label>}
            {type === "replace_values" && <label>Replacement mapping JSON<input placeholder={'{"old": "new"}'} value={extra} onChange={(event) => setExtra(event.target.value)} /></label>}
            {type === "fill_ordered" && <><label>Fill direction<select value={method} onChange={(event) => setMethod(event.target.value)}><option value="forward">Forward</option><option value="backward">Backward</option></select></label><label>Optional order-by column<input placeholder="Leave blank to use existing row order" value={extra} onChange={(event) => setExtra(event.target.value)} /></label></>}
            {type === "drop_rows" && <label>Remove rows<select value={method} onChange={(event) => setMethod(event.target.value)}><option value="any_missing">with any missing value in this column</option><option value="all_missing">when this column is missing</option></select></label>}
            {type === "derived_column" && <><label>New column name<input value={value} onChange={(event) => setValue(event.target.value)} /></label><label>Arithmetic expression<input placeholder="Amount * Quantity" value={extra} onChange={(event) => setExtra(event.target.value)} /></label></>}
            {type === "drop_duplicates" && <><label>Duplicate key<select value={column} onChange={(event) => setColumn(event.target.value)}><option value="">All columns (exact rows)</option>{columns.map((item) => <option key={item.name} value={item.name}>{item.name}</option>)}</select></label><label>Keep<select value={method} onChange={(event) => setMethod(event.target.value)}><option value="first">First row</option><option value="last">Last row</option><option value="all">Remove all duplicate rows</option></select></label></>}
            {type === "flag_outliers" && <><label>Method<select value={method} onChange={(event) => setMethod(event.target.value)}><option value="iqr">IQR · 1.5 fences</option><option value="zscore">Z score</option><option value="iforest">Isolation Forest (optional)</option></select></label>{method !== "iqr" && <label>{method === "iforest" ? "Contamination (auto or 0.001–0.5)" : "Z score threshold"}<input value={value} placeholder={method === "iforest" ? "auto" : "3"} onChange={(event) => setValue(event.target.value)} /></label>}<label>Output column (optional)<input value={extra} onChange={(event) => setExtra(event.target.value)} /></label></>}
            {type === "clip" && <><label>Lower bound<input type="number" value={value} onChange={(event) => setValue(event.target.value)} /></label><label>Upper bound<input type="number" value={extra} onChange={(event) => setExtra(event.target.value)} /></label></>}
            {type === "round" && <label>Decimal places<input type="number" min="0" max="12" value={value} onChange={(event) => setValue(event.target.value)} /></label>}
            {type === "scale" && <label>Method<select value={method} onChange={(event) => setMethod(event.target.value)}><option value="standard">Standard (Z score)</option><option value="minmax">Min-Max</option><option value="robust">Robust (median / IQR)</option></select></label>}
            {type === "add_missing_indicator" && <label>Output column (optional)<input value={extra} onChange={(event) => setExtra(event.target.value)} /></label>}
            {type === "rename" && <label>New column name<input value={value} onChange={(event) => setValue(event.target.value)} /></label>}
            {type === "filter" && <><label>Condition<select value={method} onChange={(event) => setMethod(event.target.value)}><option value="eq">Equals</option><option value="ne">Not equals</option><option value="gt">Greater than</option><option value="lt">Less than</option><option value="contains">Contains</option></select></label><label>Value<input value={value} onChange={(event) => setValue(event.target.value)} /></label></>}
            {type === "sort" && <label>Order<select value={method} onChange={(event) => setMethod(event.target.value)}><option value="ascending">Ascending</option><option value="descending">Descending</option></select></label>}
            <button className="prep-button primary" type="button" onClick={handleAdd}>Add to review sequence</button>
        </div>
        {error && <p className="prep-inline-error" role="alert">{error}</p>}
    </section>;
}

export default TransformPanel;
