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
2. From `frontend`, run `npm install` and `npm run dev`.

Vite prints the local frontend address. `npm run build` creates a production build and `npm run lint` runs ESLint.

## Data and generated files

New uploads and generated reports are local files under the backend storage directories and are ignored by Git. Existing tracked CSV samples are preserved. Do not add credentials or customer datasets to commits. The application preserves uploaded source CSV files when applying saved transformation definitions.

The PostgreSQL database contains no migrated MSSQL records. Transferring old records requires access to the original SQL Server database or a backup and a separately planned, verified data transfer.

## Current scope

The repository is an active development project. Some advanced analytics, sharing, and report-generation paths are incomplete; consult the implementation before relying on those features in production.
