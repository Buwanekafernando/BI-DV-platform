#  Data Visualization and BI Platform

A self-service analytics application built with React, FastAPI, pandas, and SQLAlchemy, using PostgreSQL for application metadata. Users can upload CSV datasets, inspect profiles, prepare data, define measures, create charts, and save dashboards.

## Requirements

- Python 3.9 or newer
- Node.js 18 or newer
- PostgreSQL 13 or newer

## Backend setup

1. Create and activate a Python virtual environment in `backend`.
2. Install packages with `pip install -r requirements.txt` from `backend`.
3. Create a PostgreSQL role and database. See [backend setup instructions](backend/README.md#postgresql-prerequisites).
4. Copy `backend/.env.example` to `backend/.env`; configure `DATABASE_URL` for PostgreSQL and retain a unique `SECRET_KEY` of at least 32 characters.
5. From `backend`, initialize the verified database with `python init_db.py --expected-database boc_bi_platform`.
6. From `backend`, start the API with `python -m uvicorn main:app --host 127.0.0.1 --port 8000`.

The API runs at `http://127.0.0.1:8000`; interactive documentation is at `/docs`. Startup does not create or alter tables. The guarded initializer creates missing mapped tables only and does not migrate existing records.

## Frontend setup

1. Copy `frontend/.env.example` to `frontend/.env.local` and configure `VITE_API_BASE_URL` if the API is not at its default address.
2. From `frontend`, run `npm install` and `npm.cmd run dev` (the Windows command used in the development environment).

Vite prints the local frontend address. `npm.cmd run build` creates a production build and `npm.cmd run lint` runs ESLint.

The interface uses a neutral enterprise brand by default. Optional deployment-level branding can be configured in `frontend/.env.local` with `VITE_APP_NAME`, `VITE_COMPANY_NAME`, `VITE_BRAND_PRIMARY`, `VITE_BRAND_ACCENT`, and `VITE_COMPANY_LOGO_URL`. Logo URLs are limited by the frontend to HTTPS PNG, JPEG, or WebP, or a base64 raster data URL up to 2 MB. SVG and HTML logos are not accepted. Dashboard themes, including BOC Banking, are selected and saved per dashboard.

## Data and generated files

New uploads and generated reports are local files under the backend storage directories and are ignored by Git. Existing tracked CSV samples are preserved. Do not add credentials or customer datasets to commits. The application preserves uploaded source CSV files when applying saved transformation definitions.

The PostgreSQL database contains no migrated MSSQL records. Transferring old records requires access to the original SQL Server database or a backup and a separately planned, verified data transfer.

## Current scope

The dashboard workspace supports guided and manual creation, dataset-driven blueprints, saved themes/layouts/filters, and dashboard-based report recommendations. Report recommendations are blueprints only; report generation is planned for Phase 5. Existing share behavior remains unchanged.

## Dashboard workspace (Phase 4)

Use **Create dashboard** to open the guided wizard or select Manual canvas. The wizard profiles the selected authorized dataset view, applies deterministic preference-aware chart ranking, and presents editable component suggestions before opening an unsaved dashboard draft. The draft is only persisted when **Save dashboard** is selected. Themes, layout, purpose, filters, and branding metadata are versioned inside the existing dashboard JSON fields; no database schema change is required. Existing dashboard layout JSON remains readable.

The API adds `POST /dashboards/recommendations/{dataset_id}` for in-memory blueprints, `POST /dashboards/{dashboard_id}/duplicate`, and `GET /dashboards/{dashboard_id}/report-recommendations`. These endpoints require authentication and ownership checks. Report recommendation responses are blueprint metadata only; no PDF, Excel, or report files are generated in Phase 4.
