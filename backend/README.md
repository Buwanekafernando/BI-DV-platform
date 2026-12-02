# Backend

FastAPI service for dataset upload and profiling, queries, chart data, data preparation, measures, dashboards, and reports.

## PostgreSQL prerequisites

- Python 3.9 or newer.
- PostgreSQL 13 or newer and a database role with permission to connect and create tables in the selected database.
- PostgreSQL must be running locally or reachable from the backend.

Install PostgreSQL using your operating system's package or installer. Create a dedicated database and login role (example commands in `psql`):

```sql
CREATE ROLE boc_bi_user LOGIN PASSWORD 'set-a-local-password';
CREATE DATABASE boc_bi_platform OWNER boc_bi_user;
```

Use a strong local password and grant only the privileges needed for the development database. Do not use the PostgreSQL superuser for the application.

## Configure and initialize

From this directory:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Set `DATABASE_URL` in `.env` to:

```text
postgresql+psycopg://boc_bi_user:YOUR_PASSWORD@localhost:5432/boc_bi_platform
```

URL-encode reserved characters in the password. Keep a unique `SECRET_KEY` of at least 32 characters; changing it invalidates existing login tokens. Do not commit `.env` or credentials.

Initialize only after confirming the intended database name:

```powershell
python init_db.py --expected-database boc_bi_platform
```

The initializer requires a PostgreSQL URL and verifies the requested database against both the URL and PostgreSQL's `current_database()`. It creates missing mapped tables only; it never drops, replaces, or alters tables or records. Application startup does not initialize tables automatically. This is not a schema migration. If tables already exist, inspect and back up the database before deciding how to proceed.

## Run the backend

```powershell
python -m uvicorn main:app --host 127.0.0.1 --port 8000
```

The API is at `http://127.0.0.1:8000`; OpenAPI documentation is at `/docs`. `/health` is a process health check and does not prove database connectivity.

## Run the frontend

In another terminal:

```powershell
cd ..\frontend
npm install
npm run dev
```

Vite prints the local frontend address. Set `VITE_API_BASE_URL` in `frontend/.env.local` if the API uses a different address. On the company Windows development laptop, run `npm.cmd run dev`; run `npm.cmd run build` and `npm.cmd run lint` for frontend checks.

## Configuration and data

See `.env.example`. `DATABASE_URL` and `SECRET_KEY` are required. Uploads are limited by `MAX_UPLOAD_SIZE` (default 50 MiB). Profiling defaults to 500,000 rows, 500 columns, and 10 million cells per request; bounds and inference thresholds can be configured with `PROFILE_*`. Correlation matrices are capped at 30 numeric columns and use a deterministic 50,000-row sample above that size. Other profile statistics use all rows within the accepted bounds.

## Profiling methods

Profiling is read-only. Each column reports its pandas physical type separately from the inferred semantic type. Counts and descriptive statistics use all rows accepted by the configured row, column, and cell limits. Category distributions return the most frequent values only (10 by default, configurable up to 50); previews are capped at 50 rows, and column details are paginated. File size is the uploaded CSV size; memory is a pandas deep-memory estimate and may vary with Python object representation.

Semantic inference uses a 90% numeric parse threshold for numeric strings and an 80% date parse threshold. Date-likeness is checked on up to 1,000 evenly spaced values; once a column is treated as date-like, parsing and statistics use all accepted values. Boolean strings use recognized two-state tokens. High cardinality requires at least 50 unique values and a unique/non-missing ratio of at least 0.50. Identifier candidates require at least 20 unique values and a ratio of at least 0.98. These thresholds are configurable. Mixed-type issues identify values that do not match the dominant numeric or date parse candidate.

The overall data quality score is the weighted mean of available dimensions, with the remaining weights renormalized to total 1:

- Completeness (40% weight): `100 × (rows × columns − missing/empty cells) / (rows × columns)`. Nulls and whitespace-only strings are missing. Zero-cell datasets have no completeness score.
- Row uniqueness (25%): `100 × (rows − duplicate rows after their first occurrence) / rows`. Duplicate rows use exact equality over all columns. Empty datasets have no row uniqueness score.
- Type consistency (20%): the unweighted mean of dominant parse shares for mixed-type columns, over their non-missing values. It is unavailable when no columns are classified as mixed.
- Format validity (15%): the unweighted mean of successful parse ratios for inferred date and numeric-string columns. It is unavailable when neither type is present.

Unavailable dimensions are excluded and the remaining weights are renormalized. The grade labels are `strong` (90–100), `good` (75–89.9), `review` (60–74.9), and `attention` (below 60). The score measures structural completeness and detectable consistency; it does not measure business correctness. Statistical outliers do not reduce the score.

Numeric outliers use Tukey IQR fences (`Q1 − 1.5 × IQR`, `Q3 + 1.5 × IQR`). Z-score counts are shown only with at least 8 finite values, non-zero standard deviation, and absolute skewness no greater than 2; the threshold is `|z| > 3`. Outliers are informational observations for review. Pearson and Spearman correlations use pairwise complete observations, require at least 3 paired values, and report strong associations at `|r| ≥ 0.70`; correlation does not establish causation. Correlation uses a deterministic sample of up to 50,000 rows if the dataset is larger than that.

Each potential issue includes a stable issue type/code, severity, scope, affected column when applicable, count, percentage and unit, detection method, explanation, and supporting statistics. Dataset-wide missingness percentages use cells; column-level missingness and row issues use rows; parse issues use non-missing values. This structure is intended for later preprocessing recommendations and does not apply any changes.

## Intelligent preprocessing

Data preparation reuses `DataProfiler.profile_dataframe` to generate deterministic suggestions from the current dataset view. Recommendation objects include an identifier, issue type, affected field/count/percentage, technique and alternatives, evidence, rule explanation, impact, risk, and an explicit manual-review flag. Suggestions are not calibrated probabilities or business validation.

The API exposes `GET /data-prep/{dataset_id}/recommendations`, `GET /data-prep/{dataset_id}/duplicates?columns=field_a,field_b&limit=50`, `POST /data-prep/{dataset_id}/preview`, `PUT /data-prep/{dataset_id}/save`, `GET /data-prep/{dataset_id}/history`, `POST /data-prep/{dataset_id}/undo`, `POST /data-prep/{dataset_id}/reset`, and `GET /data-prep/{dataset_id}/export.csv`.

Preview and saved definitions use the same `TransformationService` and are replayed from the original CSV. The upload is never rewritten. Supported operations include mean/median/mode/constant and optional KNN imputation, duplicate handling, safe type conversion with explicit failure approval, text normalization and category mappings, missing indicators, ordered fill, filters, sorting, clipping, rounding, scaling, log transforms, and outlier flags. Invalid columns, parameters, conversions, and unsupported steps return explicit errors. The full sequence is validated before save, so a failed step does not leave a partially saved history. Draft reordering is permitted, and preview/save validates the reordered sequence.

KNN requires the optional `scikit-learn` package and is limited to 20,000 rows and 20 numeric features. Isolation Forest is also optional, uses at most 10,000 rows and 10 numeric features, median-fills its feature matrix, fixes `random_state=42` and `n_jobs=1`, defaults to `contamination="auto"`, and only creates an outlier flag. No ML package was added as a mandatory dependency. Category near-match suggestions use `difflib.SequenceMatcher` at a normalized ratio threshold of 0.88; they require a manual mapping and never merge categories automatically.

CSV exports prefix a single quote to text cells whose first non-whitespace character is `=`, `+`, `-`, or `@`, reducing spreadsheet formula execution risk. Numeric typed fields retain their numeric representation. Exports use the existing in-memory row/cell limits.

The database stores metadata; uploaded CSV files and generated reports remain in the backend storage directories. Keep them backed up separately. Existing CSV samples are preserved. A PostgreSQL database starts with no MSSQL records; transferring old MSSQL records requires access to the original database or a backup and a separately planned, verified data transfer.

## Troubleshooting

- `connection refused`: confirm the PostgreSQL service is running and the host/port are correct.
- `password authentication failed`: verify role credentials and PostgreSQL authentication configuration.
- `database does not exist`: create the database first and match its name in `DATABASE_URL` and `--expected-database`.
- `permission denied`: grant the application role database connect and schema/table creation privileges for this development setup.
- Driver import error: activate the backend virtual environment and install `requirements.txt`; the project uses SQLAlchemy 2.x and psycopg 3.
- Tables are missing: run the guarded `init_db.py` command against the verified target database.

## Dashboard builder

Dashboard recommendation endpoint: `POST /dashboards/recommendations/{dataset_id}`. The request includes `dataset_view`, `industry`, `purpose`, `objectives`, `audience`, `detail`, `layout`, and `theme`. It returns a versioned, unsaved blueprint with dataset summary, KPI/chart suggestions, explanations, evidence, warnings, and placements. Saving continues through `POST /dashboards/` or `PUT /dashboards/{dashboard_id}`, using the existing `charts`, `filters`, and `layout` JSON columns. Older `layout: {columns: ...}` values remain readable.

Dashboard management adds `POST /dashboards/{dashboard_id}/duplicate`; report recommendations are read with `GET /dashboards/{dashboard_id}/report-recommendations`. Both remain owner-scoped. Report recommendations do not generate or persist reports; Phase 5 owns report generation.
