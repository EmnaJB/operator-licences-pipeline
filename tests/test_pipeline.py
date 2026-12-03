"""Tests use a small FAKE sample file and a temporary SQLite database: no internet, no real DB."""
import hashlib
from pathlib import Path
from unittest.mock import patch

import pytest

from pipeline.config import Config
from pipeline.extract import Download
from pipeline.load import (
    RowCountDropError,
    check_row_drop,
    get_engine,
    load_release,
    total_rows,
)
from pipeline.main import run
from pipeline.report import build_report
from pipeline.transform import DataValidationError, transform

SAMPLE = (Path(__file__).parent / "fixtures" / "sample_licences.csv").read_bytes()
URL = "https://example.test/OLBSLicenceReport_Wales.csv"


def fake_download(content: bytes = SAMPLE):
    return Download(url=URL, file_name="OLBSLicenceReport_Wales.csv", content=content,
                    sha256=hashlib.sha256(content).hexdigest(), etag=None, last_modified=None)


@pytest.fixture
def engine(tmp_path):
    return get_engine(f"sqlite:///{tmp_path / 'test.db'}")


# ---------- TRANSFORM: validation fails loudly
def test_valid_file_is_transformed():
    df = transform(SAMPLE, "f.csv", "abc")
    assert len(df) == 6
    assert df["vehicles_specified"].dtype.kind == "i"


def test_missing_column_fails():
    broken = SAMPLE.replace(b"LicenceStatus", b"Status")
    with pytest.raises(DataValidationError, match="missing columns"):
        transform(broken, "f.csv", "abc")


def test_empty_file_fails():
    header_only = SAMPLE.splitlines()[0] + b"\n"
    with pytest.raises(DataValidationError, match="no rows"):
        transform(header_only, "f.csv", "abc")


def test_negative_vehicles_fails():
    broken = SAMPLE.replace(b",5,2,4,1,", b",5,2,-4,1,", 1)
    with pytest.raises(DataValidationError, match="negative"):
        transform(broken, "f.csv", "abc")


# ---------- LOAD: idempotent
def test_loading_same_file_twice_gives_same_rows(engine):
    df = transform(SAMPLE, "OLBSLicenceReport_Wales.csv", "abc")
    load_release(engine, df, "OLBSLicenceReport_Wales.csv", URL, "abc", None, None)
    load_release(engine, df, "OLBSLicenceReport_Wales.csv", URL, "abc", None, None)
    assert total_rows(engine) == 6


def test_big_row_drop_is_blocked():
    with pytest.raises(RowCountDropError):
        check_row_drop(previous_rows=1000, new_rows=100, max_drop_pct=20, file_name="f.csv")


# ---------- REPORT: deduplicate licences before summing
def test_hgv_total_counts_each_licence_once(engine):
    df = transform(SAMPLE, "OLBSLicenceReport_Wales.csv", "abc")
    load_release(engine, df, "OLBSLicenceReport_Wales.csv", URL, "abc", None, None)
    report = build_report(engine, ["lsts_valid"], "O")
    # OG...1 has 4 vehicles (3 rows, counted ONCE) + OG...2 has 2. Revoked OG...3 and PSV PG...4 excluded.
    assert report["hgv_vehicles_specified_valid"] == 6
    assert report["naive_sum_without_dedup (wrong)"] == 14     # 4+4+4+2: the trap
    assert report["rows_in_database"] == 6


# ---------- MAIN: new-release detection and loud failure
def test_second_run_with_same_file_is_skipped(tmp_path):
    cfg = Config(database_url=f"sqlite:///{tmp_path / 'db.db'}", source_urls=[URL])
    with patch("pipeline.main.download", return_value=fake_download()), \
         patch("pipeline.main.remote_headers", return_value={"etag": None, "last_modified": None}):
        assert run(cfg) == 0
        assert run(cfg) == 0          # same content hash -> skipped, still success
    assert total_rows(get_engine(cfg.database_url)) == 6


def test_download_error_makes_run_fail(tmp_path):
    cfg = Config(database_url=f"sqlite:///{tmp_path / 'db.db'}", source_urls=[URL])
    with patch("pipeline.main.download", side_effect=ConnectionError("site down")):
        assert run(cfg) == 1          # exit code 1 = failed loudly
