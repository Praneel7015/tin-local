# Adapted from tin-computer/tin src/tin_lite/organic_audit_checks.py @3313c10 (Apache-2.0). Modified: local bounded crawl and compact deterministic findings.
import json
from collections import Counter
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup

from tin_local.crawl import crawl


async def run(site, limit=150):
    files, pages = await crawl(str(site.url).rstrip("/"), min(limit, 150))
    findings = []
    robots_txt = files.get("robots", "")
    for bot in (
        "GPTBot",
        "OAI-SearchBot",
        "ClaudeBot",
        "PerplexityBot",
        "Google-Extended",
        "Bingbot",
    ):
        if bot.lower() not in robots_txt.lower():
            findings.append(
                {
                    "severity": "low",
                    "check": "robots_ai_bot",
                    "detail": f"No explicit robots.txt group for {bot}",
                }
            )
    async with httpx.AsyncClient(follow_redirects=True, timeout=15) as client:
        for path in ("/llms.txt", "/llms-full.txt"):
            try:
                response = await client.get(str(site.url).rstrip("/") + path)
                if response.status_code >= 400:
                    findings.append(
                        {
                            "severity": "low",
                            "check": "llms_file",
                            "url": str(site.url) + path,
                            "detail": f"HTTP {response.status_code}",
                        }
                    )
            except httpx.HTTPError as exc:
                findings.append(
                    {
                        "severity": "low",
                        "check": "llms_file",
                        "url": str(site.url) + path,
                        "detail": str(exc),
                    }
                )
    for p in pages:
        u = p["url"]
        if p.get("redirect_chain"):
            findings.append(
                {
                    "severity": "medium",
                    "url": u,
                    "check": "redirect_chain",
                    "detail": " -> ".join(
                        f"{hop['status']} {hop['url']}"
                        for hop in p["redirect_chain"]
                        + [{"status": p["status"], "url": p.get("final_url", u)}]
                    ),
                }
            )
        if p.get("error") or p.get("status") != 200:
            findings.append(
                {
                    "severity": "high",
                    "url": u,
                    "check": "http",
                    "detail": p.get("error") or p.get("status"),
                }
            )
            continue
        soup = BeautifulSoup(p.get("html", ""), "html.parser")
        alternates = soup.select('link[rel="alternate"][hreflang]')
        known_urls = {page["url"] for page in pages} | {
            page.get("final_url", page["url"]) for page in pages
        }
        for alt in alternates:
            target = urljoin(p.get("final_url", u), alt.get("href", ""))
            peer = next(
                (
                    page
                    for page in pages
                    if target in {page["url"], page.get("final_url", page["url"])}
                ),
                None,
            )
            if not peer and target not in known_urls:
                findings.append(
                    {
                        "severity": "low",
                        "url": u,
                        "check": "hreflang_target",
                        "detail": f"Target absent from checked sitemap: {target}",
                    }
                )
        if alternates and not any(a.get("hreflang") == "x-default" for a in alternates):
            findings.append(
                {
                    "severity": "low",
                    "url": u,
                    "check": "hreflang_x_default",
                    "detail": "Missing x-default alternate",
                }
            )
        canon = soup.find("link", rel=lambda x: x and "canonical" in x)
        final_url = p.get("final_url", u)
        if not canon or urljoin(final_url, canon.get("href", "")) != final_url:
            findings.append(
                {
                    "severity": "medium",
                    "url": u,
                    "check": "canonical",
                    "detail": "Missing or non-self canonical",
                }
            )
        for tag, selector in (
            ("title", soup.title),
            ("description", soup.find("meta", attrs={"name": "description"})),
        ):
            value = (
                selector.get_text(strip=True)
                if tag == "title" and selector
                else selector.get("content", "")
                if selector
                else ""
            )
            if not value:
                findings.append({"severity": "medium", "url": u, "check": tag, "detail": "Missing"})
        if len(soup.find_all("h1")) != 1:
            findings.append(
                {
                    "severity": "low",
                    "url": u,
                    "check": "h1",
                    "detail": f"Found {len(soup.find_all('h1'))}; expected one",
                }
            )
        for s in soup.find_all("script", type="application/ld+json"):
            try:
                data = json.loads(s.string or s.get_text())
                if isinstance(data, dict) and data.get("@type") in ("FAQPage", ["FAQPage"]):
                    visible = soup.get_text(" ", strip=True).lower()
                    for item in data.get("mainEntity", []):
                        question = item.get("name", "") if isinstance(item, dict) else ""
                        if question and question.lower() not in visible:
                            findings.append(
                                {
                                    "severity": "low",
                                    "url": u,
                                    "check": "faq_visibility",
                                    "detail": f"FAQ question absent from visible text: {question}",
                                }
                            )
            except (ValueError, TypeError):
                findings.append(
                    {"severity": "medium", "url": u, "check": "jsonld", "detail": "Invalid JSON-LD"}
                )
        robots = (soup.find("meta", attrs={"name": "robots"}) or {}).get("content", "")
        if "noindex" in robots.lower():
            findings.append(
                {
                    "severity": "high",
                    "url": u,
                    "check": "noindex",
                    "detail": "Sitemap URL is noindex",
                }
            )
        og = soup.find("meta", property="og:image")
        if og and og.get("content"):
            p["og_image"] = urljoin(u, og["content"])
    titles = Counter(p.get("title", "") for p in pages if p.get("title"))
    findings += [
        {"severity": "low", "check": "duplicate_title", "detail": t, "count": n}
        for t, n in titles.items()
        if n > 1
    ]
    categories = {k: sum(x["check"] == k for x in findings) for k in {x["check"] for x in findings}}
    return {
        "pages_checked": len(pages),
        "findings": findings,
        "category_counts": categories,
        "robots": files["robots"],
        "scores": {"technical": max(0, 100 - len(findings) * 4)},
    }
