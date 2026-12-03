"""EXTRACT: download one CSV and compute a fingerprint to detect new releases."""
import hashlib
import logging
from dataclasses import dataclass
from urllib.parse import unquote

import requests

log = logging.getLogger(__name__)


@dataclass
class Download:
    url: str
    file_name: str
    content: bytes
    sha256: str
    etag: str | None
    last_modified: str | None


def file_name_from_url(url: str) -> str:
    return unquote(url.rsplit("/", 1)[-1])


def remote_headers(url: str, timeout: int) -> dict:
    """Cheap HEAD request: ETag / Last-Modified tell us if the file changed, without downloading it."""
    resp = requests.head(url, timeout=timeout, allow_redirects=True)
    resp.raise_for_status()
    return {"etag": resp.headers.get("ETag"), "last_modified": resp.headers.get("Last-Modified")}


def download(url: str, timeout: int) -> Download:
    log.info("Downloading %s", file_name_from_url(url))
    resp = requests.get(url, timeout=timeout)
    resp.raise_for_status()                       # HTTP 4xx/5xx -> exception -> pipeline fails loudly
    if not resp.content:
        raise ValueError(f"Empty file downloaded from {url}")
    return Download(
        url=url,
        file_name=file_name_from_url(url),
        content=resp.content,
        sha256=hashlib.sha256(resp.content).hexdigest(),
        etag=resp.headers.get("ETag"),
        last_modified=resp.headers.get("Last-Modified"),
    )
