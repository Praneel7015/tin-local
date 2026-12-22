"""Read property totals, AI pages and branded Web queries without mixing scopes."""

import re
from datetime import date, timedelta
from urllib.parse import quote

import httpx

from tin_local.config import Site
from tin_local.workflows import search_console
from tin_local.workflows.api import FetchError, request


def run(site: Site, days: int = 28, recent: bool = False) -> dict:
    end = date.today() - timedelta(days=1 if recent else 3)
    start = end - timedelta(days=days - 1)
    prop = site.gsc_property or f"sc-domain:{site.url.host}"
    url = f"https://www.googleapis.com/webmasters/v3/sites/{quote(prop, safe='')}/searchAnalytics/query"
    params = {
        "startDate": start.isoformat(),
        "endDate": end.isoformat(),
        "type": "web",
        "dataState": "all" if recent else "final",
    }
    result = {"property": prop, **params}
    names = [*site.brand_names, site.url.host]
    pattern = "|".join(r"[ .-]*".join(map(re.escape, name.split())) for name in names if name)
    brand_filter = {"dimension": "query", "operator": "includingRegex", "expression": pattern}
    # AI scope does not support grouping by query or average position.
    reports = {
        "web": {},
        "ai": {"scope": "generativeAi"},
        "ai_pages": {"scope": "generativeAi", "dimensions": ["page"]},
        "brand_queries": {
            "dimensions": ["query"],
            "dimensionFilterGroups": [{"filters": [brand_filter]}],
        },
    }
    with httpx.Client(
        headers={"Authorization": f"Bearer {search_console.token()}"}, timeout=30
    ) as c:
        for key, options in reports.items():
            response = request(c, "POST", url, json={**params, **options, "rowLimit": 1000})
            rows = response.get("rows", [])
            try:
                for row in rows:
                    if not all(isinstance(row[k], (float, int)) for k in ("impressions", "clicks")):
                        raise ValueError
                    if "dimensions" in options and not isinstance(row["keys"][0], str):
                        raise ValueError
                result[key] = sorted(rows, key=lambda row: -row["impressions"])
            except (KeyError, TypeError, ValueError, IndexError):
                raise FetchError(f"Invalid Search Console {key} rows") from None
    return result


def markdown(data: dict) -> str:
    lines = [
        f"# Google visibility for {data['property']}",
        "",
        f"{data['startDate']} through {data['endDate']} (Pacific time).",
        "Includes preliminary data." if data["dataState"] == "all" else "Final data only.",
        "",
        "| Search scope | Impressions | Clicks |",
        "| --- | ---: | ---: |",
    ]
    for key, label in (("web", "Web including AI"), ("ai", "Generative AI")):
        values = data[key]
        metrics = f"{values[0]['impressions']} | {values[0]['clicks']}" if values else "— | —"
        lines.append(f"| {label} | {metrics} |")
    lines.extend(
        [
            "",
            (
                "AI impressions can include a link without a recommendation. "
                "A dash means Google returned no row."
            ),
        ]
    )
    for key, label in (
        ("ai_pages", "Generative AI pages"),
        ("brand_queries", "Branded Web queries"),
    ):
        lines.extend(["", f"## {label}", ""])
        if not data[key]:
            lines.append("No rows reported.")
        if data[key]:
            lines += ["| Page or query | Impressions | Clicks |", "| --- | ---: | ---: |"]
        for row in data[key][:25]:
            label = row["keys"][0].replace("|", "&#124;")
            lines.append(f"| {label} | {row['impressions']} | {row['clicks']} |")
    lines.extend(
        [
            "",
            (
                "Query data can omit low-volume searches. "
                "Google does not expose the AI queries in this API. "
                "Page counts can overlap. Use the property totals above."
            ),
        ]
    )
    return "\n".join(lines) + "\n"
