"""Polite sitemap and robots discovery with bounded concurrency."""

import asyncio
import xml.etree.ElementTree as ET
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup

UA = "tin-local/0.1 (https://github.com/tin-computer/tin-local)"


async def crawl(base: str, limit: int = 150) -> tuple[dict, list[dict]]:
    async def get(url):
        try:
            # Each request has an isolated client so cookies never affect later URLs.
            async with httpx.AsyncClient(headers={"User-Agent": UA}, follow_redirects=True, timeout=20) as client:
                return await client.get(url)
        except httpx.HTTPError as exc:
            return exc

    robots = await get(urljoin(base, "/robots.txt"))
    sitemap_url = urljoin(base, "/sitemap.xml")
    hints = []
    if not isinstance(robots, Exception) and robots.status_code < 400:
        hints = [line.split(":", 1)[1].strip() for line in robots.text.splitlines() if line.lower().startswith("sitemap:")]
    urls = []
    for sitemap in hints or [sitemap_url]:
        response = await get(sitemap)
        if isinstance(response, Exception) or response.status_code >= 400:
            continue
        try:
            root = ET.fromstring(response.text)
        except ET.ParseError:
            continue
        locations = [element.text.strip() for element in root.iter() if element.tag.endswith("loc") and element.text]
        if root.tag.endswith("sitemapindex"):
            for child in locations[:10]:
                child_response = await get(child)
                if isinstance(child_response, Exception) or child_response.status_code >= 400:
                    continue
                try:
                    child_root = ET.fromstring(child_response.text)
                    urls.extend(element.text.strip() for element in child_root.iter() if element.tag.endswith("loc") and element.text)
                except ET.ParseError:
                    continue
        else:
            urls.extend(locations)
    urls = list(dict.fromkeys(url for url in urls if url.startswith(base)))[:limit]
    if not urls:
        urls = [urljoin(base.rstrip("/") + "/", "")]
    semaphore = asyncio.Semaphore(4)

    async def page(url):
        async with semaphore:
            await asyncio.sleep(0.1)
            response = await get(url)
            if isinstance(response, Exception):
                return {"url": url, "error": str(response)}
            soup = BeautifulSoup(response.text, "html.parser") if "html" in response.headers.get("content-type", "") else BeautifulSoup("", "html.parser")
            return {
                "url": url,
                "final_url": str(response.url),
                "redirect_chain": [{"status": item.status_code, "url": str(item.url), "location": item.headers.get("location")} for item in response.history],
                "status": response.status_code,
                "headers": dict(response.headers),
                "html": response.text,
                "title": soup.title.get_text(strip=True) if soup.title else "",
            }

    pages = await asyncio.gather(*(page(url) for url in urls))
    return {"robots": robots.text if not isinstance(robots, Exception) and robots.status_code < 400 else "", "sitemap": sitemap_url}, list(pages)
