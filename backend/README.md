# Backend

FastAPI service for dataset upload and profiling, queries, chart data, data preparation, measures, dashboards, and reports.

## Setup

1. Create/activate a Python virtual environment and install `requirements.txt`.
2. Copy `.env.example` to `.env`.
3. Set `DATABASE_URL` to the existing SQL Server database and set a unique random `SECRET_KEY` of at least 32 characters. The database driver must match the configured ODBC driver name.
4. Run `uvicorn main:app --reload` from this directory.

The API is available at `http://127.0.0.1:8000`; OpenAPI documentation is at `/docs`.

The application startup calls SQLAlchemy `Base.metadata.create_all`. This may create missing mapped tables; it does not modify existing table definitions and is not a migration. Do not run against a production database without first confirming the configured SQL Server target.

## Configuration

See `.env.example` for supported settings. `DATABASE_URL` and `SECRET_KEY` are required. Uploads are limited by `MAX_UPLOAD_SIZE` (bytes; default 50 MiB). Keep local `.env` files, new uploaded datasets, and generated reports untracked. Existing tracked CSV samples are preserved.
