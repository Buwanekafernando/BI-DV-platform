# BOC Data Visualization and BI Platform

A self-service analytics application built with React, FastAPI, pandas, SQLAlchemy, and Microsoft SQL Server. Users can upload CSV datasets, inspect profiles, prepare data, define measures, create charts, and save dashboards.

## Requirements

- Python 3.9 or newer
- Node.js 18 or newer
- Microsoft SQL Server and the matching Microsoft ODBC Driver

## Backend setup

1. Create and activate a Python virtual environment.
2. Install backend packages: `pip install -r requirements.txt` from the `backend` directory.
3. Copy `backend/.env.example` to `backend/.env` and configure `DATABASE_URL` for the existing SQL Server database. Set `SECRET_KEY` to a unique random value of at least 32 characters.
4. Start from the `backend` directory with `uvicorn main:app --reload`.

The API runs at `http://127.0.0.1:8000`; interactive documentation is at `/docs`. Startup uses SQLAlchemy `create_all`, which creates missing mapped tables but does not alter existing table definitions. No migration is run.

## Frontend setup

1. Copy `frontend/.env.example` to `frontend/.env.local` and configure `VITE_API_BASE_URL` if the API is not at its default address.
2. From the `frontend` directory, run `npm install` and `npm run dev`.

Vite prints the local frontend address after startup. `npm run build` creates a production build and `npm run lint` runs ESLint.

## Data and generated files

New uploads and generated reports are local files under the backend storage directories and are ignored by Git. Existing tracked CSV samples are preserved. Do not add credentials or customer datasets to commits. The application preserves uploaded source CSV files when applying saved transformation definitions.

## Current scope

The repository is an active development project. Some advanced analytics, sharing, and report-generation paths are incomplete; consult the implementation before relying on those features in production.
