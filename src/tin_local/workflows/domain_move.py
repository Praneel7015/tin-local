"""Checks legacy alias redirects and target canonicals."""

from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup

from tin_local.net import site_client


def run(site, paths=("/", "/robots.txt", "/sitemap.xml")):
    out = []
    with site_client(follow_redirects=False, timeout=15) as c:
        for alias in site.aliases:
            for path in paths:
                old = str(alias).rstrip("/") + path
                expected = str(site.url).rstrip("/") + path
                try:
                    r = c.get(old)
                    good = (
                        # 308 is permanent like 301 (Vercel uses it); key name kept for compatibility.
                        r.status_code in (301, 308)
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
