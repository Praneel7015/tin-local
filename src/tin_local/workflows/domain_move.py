"""Checks legacy alias redirects and target canonicals."""

from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup

from tin_local.crawl import UA


def run(site, paths=("/", "/robots.txt", "/sitemap.xml")):
    out = []
    with httpx.Client(headers={"User-Agent": UA}, follow_redirects=False, timeout=15) as c:
        for alias in site.aliases:
            for path in paths:
                old = str(alias).rstrip("/") + path
                expected = str(site.url).rstrip("/") + path
                try:
                    r = c.get(old)
                    good = (
                        r.status_code == 301
                        and urljoin(old, r.headers.get("location", "")) == expected
                    )
                    row = {
                        "url": old,
                        "status": r.status_code,
                        "target": r.headers.get("location"),
                        "single_hop_301": good,
                    }
                    if path == "/":
                        t = c.get(str(site.url))
                        soup = BeautifulSoup(t.text, "html.parser")
                        can = soup.find("link", rel=lambda x: x and "canonical" in x)
                        row["canonical_ok"] = bool(
                            can
                            and urljoin(str(site.url), can.get("href", ""))
                            .rstrip("/")
                            == str(site.url).rstrip("/")
                        )
                    out.append(row)
                except httpx.HTTPError as e:
                    out.append({"url": old, "error": str(e)})
    return {"checks": out}
