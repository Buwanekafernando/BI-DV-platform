"""Safely create missing application tables in an explicitly verified PostgreSQL database."""

import argparse
from urllib.parse import urlsplit

from sqlalchemy import inspect, text

from config import settings
from database import Base, engine
from models import db_models  # noqa: F401 - register all mapped tables with Base.metadata


def initialize_database(expected_database: str) -> None:
    if engine.dialect.name != "postgresql":
        raise RuntimeError("Refusing initialization: DATABASE_URL is not PostgreSQL")

    configured_database = urlsplit(settings.DATABASE_URL).path.lstrip("/").split("?", 1)[0]
    with engine.begin() as connection:
        actual_database = connection.execute(text("SELECT current_database()")).scalar_one()
        if not expected_database or actual_database != expected_database or configured_database != expected_database:
            raise RuntimeError(
                "Refusing initialization: expected database name must match both DATABASE_URL "
                "and PostgreSQL current_database()"
            )

        existing = set(inspect(connection).get_table_names())
        expected_tables = set(Base.metadata.tables)
        missing = sorted(expected_tables - existing)
        print(f"Verified PostgreSQL database: {actual_database}")
        print(f"Existing application tables: {len(existing & expected_tables)}")
        if not missing:
            print("All mapped tables already exist; no changes made.")
            return

        print(f"Creating missing tables only: {', '.join(missing)}")
        Base.metadata.create_all(bind=connection, checkfirst=True)
        print("Initialization complete. Existing tables and records were not dropped or replaced.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--expected-database",
        required=True,
        help="Exact PostgreSQL database name to verify before creating missing tables",
    )
    initialize_database(parser.parse_args().expected_database)
