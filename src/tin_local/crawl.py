"""Polite sitemap and robots discovery with bounded concurrency."""

import asyncio
import os
import xml.etree.ElementTree as ET
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup

from tin_local.net import UA, async_site_client, is_challenged

__all__ = ["UA", "crawl"]


# Polite defaults: hosts with bot protection (e.g. Vercel) start challenging an
# IP after a burst of uncached requests. Tune with env if a host allows more.
CONCURRENCY = int(os.environ.get("TIN_LOCAL_CONCURRENCY", "2"))
DELAY_SECONDS = float(os.environ.get("TIN_LOCAL_DELAY", "0.75"))
# Stop crawling once the host firewall has challenged this many requests.
CHALLENGE_LIMIT = 3


async def crawl(base: str, limit: int = 150) -> tuple[dict, list[dict]]:
    challenged = 0
    async def get(url):
        try:
            # Each request has an isolated client so cookies never affect later URLs.
            async with async_site_client(follow_redirects=True, timeout=20) as client:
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
    semaphore = asyncio.Semaphore(CONCURRENCY)

    async def page(url):
        nonlocal challenged
        async with semaphore:
            if challenged >= CHALLENGE_LIMIT:
                return {"url": url, "challenged": True, "skipped": True}
            await asyncio.sleep(DELAY_SECONDS)
            response = await get(url)
            if isinstance(response, Exception):
                return {"url": url, "error": str(response)}
            if is_challenged(response):
                challenged += 1
                return {"url": url, "challenged": True, "status": response.status_code}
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
