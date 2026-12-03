"""LOAD: write a file's rows into the database in ONE transaction (all or nothing).

Each CSV is a full snapshot of one region, so a new release REPLACES that region's rows.
Delete + insert inside one transaction makes the load idempotent: running it twice gives
the same result, and a failure half-way leaves the old data untouched.
"""
from datetime import datetime, timezone

import pandas as pd
from sqlalchemy import (
    Column,
    DateTime,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    create_engine,
    delete,
    func,
    insert,
    select,
)
from sqlalchemy.engine import Engine

metadata = MetaData()

licence_records = Table(
    "licence_records", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("geographic_region", String(100)),
    Column("licence_number", String(20), index=True),
    Column("licence_type", String(50)),
    Column("operator_name", Text),
    Column("operator_type", String(100)),
    Column("correspondence_address", Text),
    Column("oc_address", Text),
    Column("transport_manager", Text),
    Column("vehicles_authorised", Integer),
    Column("trailers_authorised", Integer),
    Column("vehicles_specified", Integer),
    Column("trailers_specified", Integer),
    Column("director_or_partner", Text),
    Column("licence_status", String(50)),
    Column("continuation_date", String(20)),
    Column("company_reg_number", String(20)),
    Column("source_file", String(200), index=True),
    Column("release_sha256", String(64)),
)

# One row per file we processed: this is how we recognise a NEW release next time.
file_releases = Table(
    "file_releases", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("file_name", String(200), index=True),
    Column("url", Text),
    Column("sha256", String(64)),
    Column("etag", String(200)),
    Column("last_modified", String(100)),
    Column("row_count", Integer),
    Column("loaded_at", DateTime(timezone=True)),
)


class RowCountDropError(Exception):
    """A new release has far fewer rows than the previous one: probably a broken export."""


def get_engine(database_url: str) -> Engine:
    engine = create_engine(database_url, future=True)
    metadata.create_all(engine)                    # creates tables on first run
    return engine


def last_release(engine: Engine, file_name: str):
    with engine.connect() as conn:
        return conn.execute(
            select(file_releases).where(file_releases.c.file_name == file_name)
            .order_by(file_releases.c.id.desc()).limit(1)
        ).mappings().first()


def check_row_drop(previous_rows: int | None, new_rows: int, max_drop_pct: float, file_name: str) -> None:
    if previous_rows and new_rows < previous_rows * (1 - max_drop_pct / 100):
        raise RowCountDropError(
            f"{file_name}: {new_rows} rows vs {previous_rows} last time "
            f"(more than {max_drop_pct}% drop). Not loading; please investigate.")


def load_release(engine: Engine, df: pd.DataFrame, file_name: str, url: str, sha256: str,
                 etag: str | None, last_modified: str | None) -> int:
    rows = df.to_dict(orient="records")
    with engine.begin() as conn:                   # one transaction: commit all, or roll back all
        conn.execute(delete(licence_records).where(licence_records.c.source_file == file_name))
        conn.execute(insert(licence_records), rows)
        conn.execute(insert(file_releases).values(
            file_name=file_name, url=url, sha256=sha256, etag=etag, last_modified=last_modified,
            row_count=len(rows), loaded_at=datetime.now(timezone.utc)))
    return len(rows)


def total_rows(engine: Engine) -> int:
    with engine.connect() as conn:
        return conn.execute(select(func.count()).select_from(licence_records)).scalar_one()
