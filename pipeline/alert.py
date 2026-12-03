"""Optional alert to Teams/Slack when the pipeline fails. The webhook URL is a secret (env var)."""
import logging

import requests

log = logging.getLogger(__name__)


def send_alert(webhook_url: str | None, message: str) -> None:
    if not webhook_url:
        return
    try:
        requests.post(webhook_url, json={"text": message}, timeout=10)
    except requests.RequestException:
        log.exception("Could not send the alert")   # never hide the original error
