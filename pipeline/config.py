"""All settings come from environment variables (12-factor config).

Nothing secret is hard-coded: DATABASE_URL and ALERT_WEBHOOK_URL are read from the
environment, which is filled by a local .env file, GitHub Actions secrets, or Azure Key Vault.
"""
import os
from dataclasses import dataclass, field

BASE = "https://content.mgmt.dvsacloud.uk/olcs.app.prod.dvsa.aws/data-gov-uk-export/"
REGIONS = [
    "East of England",
    "London and the South East of England",
    "North East of England",
    "North West of England",
    "Scotland",
    "Wales",
    "West Midlands",
    "West of England",
]
DEFAULT_URLS = [BASE + "OLBSLicenceReport_" + r.replace(" ", "%20") + ".csv" for r in REGIONS]


def _list(name: str, default: list[str]) -> list[str]:
    raw = os.getenv(name)
    if not raw:
        return default
    return [item.strip() for item in raw.split(",") if item.strip()]


@dataclass(frozen=True)
class Config:
    database_url: str = field(default_factory=lambda: os.getenv(
        "DATABASE_URL", "sqlite:///operator_licences.db"))
    source_urls: list[str] = field(default_factory=lambda: _list("SOURCE_URLS", DEFAULT_URLS))
    valid_statuses: list[str] = field(default_factory=lambda: _list("VALID_STATUSES", ["lsts_valid"]))
    goods_licence_prefix: str = field(default_factory=lambda: os.getenv("GOODS_LICENCE_PREFIX", "O"))
    max_row_drop_pct: float = field(default_factory=lambda: float(os.getenv("MAX_ROW_DROP_PCT", "20")))
    http_timeout: int = field(default_factory=lambda: int(os.getenv("HTTP_TIMEOUT", "120")))
    force_reload: bool = field(default_factory=lambda: os.getenv("FORCE_RELOAD", "false").lower() == "true")
    alert_webhook_url: str | None = field(default_factory=lambda: os.getenv("ALERT_WEBHOOK_URL") or None)
