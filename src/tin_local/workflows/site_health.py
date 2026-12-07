# Adapted from tin-computer/tin src/tin_lite/organic_audit_checks.py @3313c10 (Apache-2.0). Modified: local bounded crawl and compact deterministic findings.
import json
import os
from collections import Counter
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup

from tin_local.crawl import crawl
from tin_local.net import async_site_client, is_challenged


async def run(site, limit=150, psi=False):
    files, pages = await crawl(str(site.url).rstrip("/"), min(limit, 150))
    findings = []
    blocked = [page for page in pages if page.get("challenged")]
    if blocked:
        findings.append(
            {
                "severity": "high",
                "check": "audit_blocked",
                "detail": (
                    f"The host firewall challenged or skipped {len(blocked)} of {len(pages)} requests "
                    "(x-vercel-mitigated / cf-mitigated / 429). Those pages were not audited. "
                    "Wait for the block to expire and re-run, lower TIN_LOCAL_CONCURRENCY, or add a "
                    "firewall bypass rule for this IP while auditing."
                ),
            }
        )
        pages = [page for page in pages if not page.get("challenged")]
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
    async with async_site_client(follow_redirects=True, timeout=15) as client:
        for path in ("/llms.txt", "/llms-full.txt"):
            try:
                response = await client.get(urljoin(str(site.url).rstrip("/") + "/", path.lstrip("/")))
                if response.status_code >= 400:
                    findings.append(
                        {
                            "severity": "low",
                            "check": "llms_file",
                            "url": urljoin(str(site.url).rstrip("/") + "/", path.lstrip("/")),
                            "detail": f"HTTP {response.status_code}",
                        }
                    )
            except httpx.HTTPError as exc:
                findings.append(
                    {
                        "severity": "low",
                        "check": "llms_file",
                        "url": urljoin(str(site.url).rstrip("/") + "/", path.lstrip("/")),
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
        p["page_weight_bytes"] = len(p.get("html", "").encode())
        if p["page_weight_bytes"] > 2_000_000:
            findings.append({"severity":"low", "url":u, "check":"page_weight", "detail":f"HTML is {p['page_weight_bytes']} bytes"})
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
            elif tag == "title" and not 30 <= len(value) <= 60:
                findings.append({"severity":"low", "url":u, "check":"title_length", "detail":f"Title is {len(value)} characters; recommended 30–60"})
            elif tag == "description" and not 70 <= len(value) <= 160:
                findings.append({"severity":"low", "url":u, "check":"description_length", "detail":f"Description is {len(value)} characters; recommended 70–160"})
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
    # Locale redirect probe uses stateless independent requests and config languages.
    prefixes = {"te": "te", "hi": "hi", "en": "en"}
    language_urls = {lang: prefixes.get(lang, lang) for lang in site.languages}
    samples = [p["url"] for p in pages if "/te/" not in p["url"] and "/hi/" not in p["url"] and "/en/" not in p["url"]][:5]
    async with async_site_client(follow_redirects=False, timeout=15) as client:
        for u in samples:
            for headers in ({"Accept-Language": "te-IN,te;q=0.9"}, {"Accept-Language": "hi-IN"}, {"Cookie": "NEXT_LOCALE=te"}):
                try:
                    response = await client.get(u, headers=headers)
                    if is_challenged(response):
                        continue
                    location = response.headers.get("location", "")
                    redirected = urljoin(u, location)
                    lang = next((code for code, prefix in language_urls.items() if code != "en" and f"/{prefix}/" in redirected), None)
                    if 300 <= response.status_code < 400 and redirected != u and lang:
                        findings.append({"severity": "high", "check": "locale_redirects", "url": u, "detail": "Automatic language redirect: crawlers/users may not get the URL they requested.", "target": redirected})
                except httpx.HTTPError:
                    continue
    successful_final = [p for p in pages if p.get("status") == 200 and not p.get("redirect_chain") and not p.get("error")]
    page_by_url = {p["url"]: p for p in successful_final}
    checked_images: set[str] = set()
    for p in successful_final:
        soup = BeautifulSoup(p.get("html", ""), "html.parser")
        alternates = soup.select('link[rel="alternate"][hreflang]')
        for alt in alternates:
            if alt.get("hreflang") == "x-default":
                continue
            target = urljoin(p["url"], alt.get("href", ""))
            peer = page_by_url.get(target)
            if peer:
                peer_soup = BeautifulSoup(peer.get("html", ""), "html.parser")
                reciprocal = any(urljoin(peer["url"], x.get("href", "")) == p["url"] for x in peer_soup.select('link[rel="alternate"][hreflang]'))
                if not reciprocal:
                    findings.append({"severity":"medium", "check":"hreflang_reciprocity", "url":p["url"], "detail":f"{target} does not link back"})
        image = soup.find("meta", property="og:image")
        if image and image.get("content"):
            image_url = urljoin(p["url"], image["content"])
            # Each distinct image once, and at most 10 per run, to stay polite.
            if image_url in checked_images or len(checked_images) >= 10:
                continue
            checked_images.add(image_url)
            try:
                async with async_site_client(timeout=12, follow_redirects=True) as client:
                    res = await client.head(image_url)
                    if res.status_code >= 400 or not res.headers.get("content-type", "").startswith("image/"):
                        res = await client.get(image_url)
                    if is_challenged(res):
                        continue
                    if res.status_code >= 400 or not res.headers.get("content-type", "").startswith("image/"):
                        findings.append({"severity":"medium", "check":"og_image", "url":p["url"], "detail":f"Unreachable or non-image response: {image_url} ({res.status_code}, {res.headers.get('content-type')})"})
            except httpx.HTTPError as exc:
                findings.append({"severity":"medium", "check":"og_image", "url":p["url"], "detail":str(exc)})
    if getattr(site, "indexnow_key", None):
        key_url = urljoin(str(site.url).rstrip("/") + "/", site.indexnow_key + ".txt")
        try:
            async with async_site_client(timeout=10) as client:
                key_response = await client.get(key_url)
            if key_response.status_code != 200 or key_response.text.strip() != site.indexnow_key:
                findings.append({"severity":"medium", "check":"indexnow_key", "url":key_url, "detail":"Key file missing or contents do not match indexnow_key"})
        except httpx.HTTPError as exc:
            findings.append({"severity":"medium", "check":"indexnow_key", "url":key_url, "detail":str(exc)})
    pagespeed = []
    if psi:
        key = os.getenv("PSI_API_KEY")
        async with async_site_client(timeout=60) as client:
            for page in successful_final[:10]:
                try:
                    response = await client.get("https://www.googleapis.com/pagespeedonline/v5/runPagespeed", params={"url":page["url"], "strategy":"mobile", "category":"performance", **({"key":key} if key else {})})
                    response.raise_for_status(); data=response.json(); audits=data.get("lighthouseResult",{}).get("audits",{}); loading=data.get("loadingExperience",{}).get("metrics",{})
                    page["psi"]={"performance_score":data.get("lighthouseResult",{}).get("categories",{}).get("performance",{}).get("score"), "lcp":loading.get("LARGEST_CONTENTFUL_PAINT_MS",{}).get("percentile"), "cls":loading.get("CUMULATIVE_LAYOUT_SHIFT_SCORE",{}).get("percentile"), "inp":loading.get("INTERACTION_TO_NEXT_PAINT",{}).get("percentile"), "lab_lcp":audits.get("largest-contentful-paint",{}).get("numericValue")}
                    cls = page["psi"]["cls"]
                    # PSI reports field CLS x100; origin_fallback means the field data is site-wide.
                    page["psi"].update(cls=cls / 100 if cls is not None else None, field_scope="origin" if data.get("loadingExperience", {}).get("origin_fallback") else "page")
                    pagespeed.append({"url": page["url"], **page["psi"]})
                except (httpx.HTTPError, ValueError) as exc:
                    findings.append({"severity":"low", "check":"pagespeed", "url":page["url"], "detail":str(exc)})
    titles = Counter(p.get("title", "") for p in successful_final if p.get("title"))
    findings += [
        {"severity": "low", "check": "duplicate_title", "detail": t, "count": n}
        for t, n in titles.items()
        if n > 1
    ]
    descriptions = Counter()
    for p in successful_final:
        soup = BeautifulSoup(p.get("html", ""), "html.parser")
        meta = soup.find("meta", attrs={"name": "description"})
        if meta and meta.get("content"):
            descriptions[meta["content"].strip()] += 1
    findings += [{"severity":"low", "check":"duplicate_description", "detail": text, "count": count} for text,count in descriptions.items() if count > 1]
    categories = {k: sum(x["check"] == k for x in findings) for k in {x["check"] for x in findings}}
    groups = {
        "crawl": {"http", "redirect_chain", "canonical", "robots_ai_bot"},
        "indexing": {"noindex", "hreflang_reciprocity", "hreflang_x_default", "indexnow_key"},
        "content": {"title", "title_length", "description", "description_length", "duplicate_title", "duplicate_description", "h1", "faq_visibility", "jsonld"},
        "assets": {"og_image", "llms_file", "page_weight"},
    }
    scores = {name: max(0, 100 - 10 * sum(f["check"] in checks for f in findings)) for name, checks in groups.items()}
    scores["technical"] = max(0, 100 - len(findings) * 4)
    return {
        "pages_checked": len(pages),
        "findings": findings,
        "category_counts": categories,
        "robots": files["robots"],
        "scores": scores,
        "pagespeed": pagespeed,
    }
