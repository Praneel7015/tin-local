"""Polite sitemap and robots discovery with bounded concurrency."""

import asyncio
import xml.etree.ElementTree as ET
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup

UA = "tin-local/0.1 (https://github.com/tin-computer/tin-local)"


async def crawl(base: str, limit: int = 150) -> tuple[dict, list[dict]]:
    async with httpx.AsyncClient(
        headers={"User-Agent": UA}, follow_redirects=True, timeout=20
    ) as c:

        async def get(u):
            try:
                return await c.get(u)
            except httpx.HTTPError as e:
                return e

        robots = await get(urljoin(base, "/robots.txt"))
        smurl = urljoin(base, "/sitemap.xml")
        hint = []
        if not isinstance(robots, Exception) and robots.status_code < 400:
            hint = [
                l.split(":", 1)[1].strip()
                for l in robots.text.splitlines()
                if l.lower().startswith("sitemap:")
            ]
        urls = []
        for sm in hint or [smurl]:
            r = await get(sm)
            if isinstance(r, Exception) or r.status_code >= 400:
                continue
            try:
                root = ET.fromstring(r.text)
            except ET.ParseError:
                continue
            locations = [
                element.text.strip()
                for element in root.iter()
                if element.tag.endswith("loc") and element.text
            ]
            if root.tag.endswith("sitemapindex"):
                for child in locations[:10]:
                    cr = await get(child)
                    if not isinstance(cr, Exception) and cr.status_code < 400:
                        try:
                            child_root = ET.fromstring(cr.text)
                            urls += [
                                element.text.strip()
                                for element in child_root.iter()
                                if element.tag.endswith("loc") and element.text
                            ]
                        except ET.ParseError:
                            continue
            else:
                urls += locations
        urls = list(dict.fromkeys(u for u in urls if u.startswith(base)))[:limit]
        sem = asyncio.Semaphore(4)

        async def page(u):
            async with sem:
                await asyncio.sleep(0.1)
                r = await get(u)
                if isinstance(r, Exception):
                    return {"url": u, "error": str(r)}
                h = (
                    BeautifulSoup(r.text, "html.parser")
                    if "html" in r.headers.get("content-type", "")
                    else BeautifulSoup("", "html.parser")
                )
                return {
                    "url": u,
                    "final_url": str(r.url),
                    "redirect_chain": [
                        {
                            "status": response.status_code,
                            "url": str(response.url),
                            "location": response.headers.get("location"),
                        }
                        for response in r.history
                    ],
                    "status": r.status_code,
                    "headers": dict(r.headers),
                    "html": r.text,
                    "title": h.title.get_text(strip=True) if h.title else "",
                }

        pages = await asyncio.gather(*(page(u) for u in urls))
        return {
            "robots": robots.text
            if not isinstance(robots, Exception) and robots.status_code < 400
            else "",
            "sitemap": smurl,
        }, list(pages)
