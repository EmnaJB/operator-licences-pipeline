"""Entry point: python -m pipeline.main

For each regional CSV: check if it is a new release -> download -> validate -> load.
Exit code 0 = success, 1 = something failed (so cron / GitHub Actions / Azure marks the run as failed).
"""
import logging
import sys

from pipeline.alert import send_alert
from pipeline.config import Config
from pipeline.extract import download, file_name_from_url, remote_headers
from pipeline.load import check_row_drop, get_engine, last_release, load_release
from pipeline.report import build_report, print_report
from pipeline.transform import transform

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("pipeline")


def process_file(engine, cfg: Config, url: str) -> str:
    name = file_name_from_url(url)
    previous = last_release(engine, name)

    # 1) Cheap check: same ETag as last time -> the file has not changed, skip the download.
    if previous and not cfg.force_reload:
        headers = remote_headers(url, cfg.http_timeout)
        if headers["etag"] and headers["etag"] == previous["etag"]:
            log.info("%s: no new release (same ETag), skipping", name)
            return "skipped"

    # 2) Download and compare the content hash (works even without ETag).
    dl = download(url, cfg.http_timeout)
    if previous and dl.sha256 == previous["sha256"] and not cfg.force_reload:
        log.info("%s: no new release (same content hash), skipping", name)
        return "skipped"

    # 3) New release: validate, protect against a broken export, then load.
    df = transform(dl.content, dl.file_name, dl.sha256)
    check_row_drop(previous["row_count"] if previous else None, len(df), cfg.max_row_drop_pct, name)
    rows = load_release(engine, df, dl.file_name, url, dl.sha256, dl.etag, dl.last_modified)
    log.info("%s: NEW release loaded, %d rows", name, rows)
    return "loaded"


def run(cfg: Config) -> int:
    engine = get_engine(cfg.database_url)
    failures = []
    for url in cfg.source_urls:
        try:
            process_file(engine, cfg, url)
        except Exception as exc:                    # keep going with the other regions...
            log.exception("FAILED: %s", file_name_from_url(url))
            failures.append(f"{file_name_from_url(url)}: {exc}")

    print_report(build_report(engine, cfg.valid_statuses, cfg.goods_licence_prefix))

    if failures:                                    # ...but the run as a whole FAILS LOUDLY
        message = "Operator licence pipeline FAILED:\n" + "\n".join(failures)
        log.error(message)
        send_alert(cfg.alert_webhook_url, message)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(run(Config()))
