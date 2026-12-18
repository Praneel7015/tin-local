"""Bing Webmaster snapshots."""

import json
import os
from datetime import date
from pathlib import Path

import httpx

from tin_local.config import Site
from tin_local.workflows.api import FetchError, request

BASE = "https://ssl.bing.com/webmaster/api.svc/json"
METHODS = {
    "queries": "GetQueryStats",
    "pages": "GetPageStats",
    "crawl": "GetCrawlStats",
    "quota": "GetUrlSubmissionQuota",
}


def api_key() -> str:
    path = os.getenv("TIN_BING_API_KEY_FILE")
    try:
        key = Path(path).read_text() if path else os.getenv("TIN_BING_API_KEY", "")
    except (OSError, UnicodeError):
        raise FetchError("Cannot read TIN_BING_API_KEY_FILE") from None
    if not key.strip():
        raise FetchError("Set TIN_BING_API_KEY_FILE or TIN_BING_API_KEY")
    return key.strip()


def run(site: Site, directory: Path) -> dict:
    url = str(site.bing_site) if site.bing_site else str(site.url).rstrip("/") + "/"
    params = {"siteUrl": url, "apikey": api_key()}
    stamp = date.today().isoformat()
    directory.mkdir(parents=True, exist_ok=True)
    summary = {"site_url": url, "date": stamp}
    with httpx.Client(timeout=30) as client:
        for name, method in METHODS.items():
            payload = request(client, "GET", f"{BASE}/{method}", params=params)
            value = payload.get("d")
            if not isinstance(value, dict if name == "quota" else list):
                raise FetchError(f"{method} returned unexpected data")
            (directory / f"{stamp}-{name}.json").write_text(json.dumps(payload, indent=2))
            if name == "quota":
                summary[name] = value
            else:
                summary[f"{name}_rows"] = len(value)
                if name in ("queries", "pages"):
                    for metric in ("Clicks", "Impressions"):
                        summary[f"{name}_{metric.lower()}"] = sum(
                            row.get(metric) or 0 for row in value
                        )
    return summary
