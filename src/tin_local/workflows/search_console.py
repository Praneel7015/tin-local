# Adapted from tin-computer/tin workflow_packages/organic.content_efficacy/main.py @3313c10 (Apache-2.0). Modified: CSV export comparisons without hosted analytics.
import csv
import json
import os
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import quote

import httpx
from google.auth.exceptions import GoogleAuthError
from google.auth.transport.requests import Request
from google.oauth2 import service_account

from tin_local.config import Site
from tin_local.workflows.api import FetchError, request


def date_window(today: date) -> tuple[str, str]:
    end = today - timedelta(days=3)
    return (end - timedelta(days=27)).isoformat(), end.isoformat()


def token() -> str:
    path = os.getenv("TIN_GSC_SERVICE_ACCOUNT")
    if not path:
        raise FetchError("Set TIN_GSC_SERVICE_ACCOUNT to a service-account JSON key path")
    try:
        credentials = service_account.Credentials.from_service_account_file(
            path, scopes=["https://www.googleapis.com/auth/webmasters.readonly"]
        )
        credentials.refresh(Request())
    except (OSError, ValueError, GoogleAuthError, TypeError, AttributeError):
        raise FetchError("Could not authenticate with TIN_GSC_SERVICE_ACCOUNT") from None
    return credentials.token


def fetch(site: Site, directory: Path) -> None:
    today = date.today()
    start, end = date_window(today)
    prop = site.gsc_property or f"sc-domain:{site.url.host}"
    base = f"https://www.googleapis.com/webmasters/v3/sites/{quote(prop, safe='')}"
    headers = {"Authorization": f"Bearer {token()}"}
    with httpx.Client(headers=headers, timeout=30) as client:
        exports = {}
        for dimension, suffix in (("page", "pages"), ("query", "queries")):
            payload = request(
                client,
                "POST",
                f"{base}/searchAnalytics/query",
                json={
                    "startDate": start,
                    "endDate": end,
                    "dimensions": [dimension],
                    "rowLimit": 1000,
                },
            )
            try:
                exports[suffix] = [
                    [dimension.title(), "Clicks", "Impressions", "CTR", "Position"],
                    *[
                        [
                            row["keys"][0],
                            row["clicks"],
                            row["impressions"],
                            row["ctr"],
                            row["position"],
                        ]
                        for row in payload.get("rows", [])
                    ],
                ]
            except (KeyError, IndexError, TypeError):
                raise FetchError(f"Invalid Search Console {dimension} rows") from None
        sitemaps = request(client, "GET", f"{base}/sitemaps")
    directory.mkdir(parents=True, exist_ok=True)
    for suffix, rows in exports.items():
        with (directory / f"{today}-{suffix}.csv").open("w", newline="", encoding="utf-8") as f:
            csv.writer(f).writerows(rows)
    (directory / f"{today}-sitemaps.json").write_text(json.dumps(sitemaps, indent=2))


def keyrow(r):
    return r.get("Page") or r.get("Top pages") or r.get("Top queries") or r.get("Query") or ""


def to_ratio(value):
    """CTR as a ratio; Search Console exports it as '1.23%' or 0.0123."""
    text = str(value or 0).strip()
    return float(text[:-1]) / 100 if text.endswith("%") else float(text)


def analyze(directory):
    base = Path(directory)
    histories = {}
    # Oldest export first, so later rows are the more recent observations.
    for f in sorted(base.glob("*.csv"), key=lambda p: p.stat().st_mtime):
        try:
            with f.open(encoding="utf-8-sig", newline="") as stream:
                reader = csv.DictReader(stream)
                pages = {"Page", "Top pages"}.intersection(reader.fieldnames or [])
                histories.setdefault("page" if pages else "query", []).append(list(reader))
        except OSError:
            pass
    rows = [row for history in histories.values() for export in history for row in export]
    norm = []
    for r in rows:
        try:
            clicks = float(r.get("Clicks", 0))
            impr = float(r.get("Impressions", 0))
            pos = float(r.get("Position", 0))
            ctr = to_ratio(r.get("CTR", 0))
        except ValueError:
            continue
        norm.append({**r, "clicks": clicks, "impressions": impr, "position": pos, "ctr": ctr})
    # Keep only the latest observation per page or query before filtering, so an
    # older export cannot keep a finding alive after the newer one improves.
    latest = {}
    for i, r in enumerate(norm):
        latest[("Page" in r or "Top pages" in r, keyrow(r) or f"__row{i}")] = r
    norm = list(latest.values())
    comparisons = []
    new_queries = []
    lost_queries = []
    for dimension, history in histories.items():
        previous = history[-2] if len(history) >= 2 else []
        old = {keyrow(r): r for r in previous if keyrow(r)}
        current = {keyrow(r): r for r in history[-1] if keyrow(r)}
        if dimension == "query":
            new_queries = [k for k in current if k not in old]
            lost_queries = [k for k in old if k not in current]
        for k, row in current.items():
            try:
                oldrow = old.get(k, {})
                comparisons.append(
                    {
                        "key": k,
                        "clicks_delta": float(row.get("Clicks", 0))
                        - float(oldrow.get("Clicks", 0)),
                        "impressions_delta": float(row.get("Impressions", 0))
                        - float(oldrow.get("Impressions", 0)),
                    }
                )
            except ValueError:
                continue
    return {
        "striking_distance": [r for r in norm if 5 <= r["position"] <= 20 and r["impressions"] > 0],
        "low_ctr": [r for r in norm if r["impressions"] >= 100 and r["ctr"] < 0.02],
        "rows": norm,
        "comparison": comparisons,
        "new_queries": new_queries,
        "lost_queries": lost_queries,
        "pages_losing_clicks": [x for x in comparisons if x["clicks_delta"] < 0],
    }
