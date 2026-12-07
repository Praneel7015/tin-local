# Adapted from tin-computer/tin workflow_packages/organic.mention_backlinks/PROMPT.md @3313c10 (Apache-2.0). Modified: report-only discovery; never contacts sites.
import re

import httpx

from tin_local.agents import ask


def normalize(value):
    return re.sub(r"[^a-z0-9]", "", value.lower())


def run(site, agent="codex", timeout=120):
    names = ", ".join(site.brand_names)
    prompt = f"Use web search to find public web pages mentioning {names} or advocate {names}. Return URLs and whether each links to {site.url}. Do not contact anyone."
    ans = ask(prompt, agent=agent, web_search=True, timeout=timeout)
    citations = list(site.citation_urls) + list(site.nap.get("citation_urls", []))
    found = []
    for url in citations:
        try:
            from bs4 import BeautifulSoup

            from tin_local.net import site_client

            with site_client(follow_redirects=True, timeout=15) as client:
                response = client.get(str(url))
            soup = BeautifulSoup(response.text, "html.parser")
            text = normalize(soup.get_text(" ", strip=True))
            expected = {key: normalize(str(value)) for key, value in site.nap.items() if key != "citation_urls" and value}
            observed = {key: key for key in expected if expected[key] in text}
            found.append({"url":str(url), "matches": observed, "missing": [k for k in expected if k not in observed]})
        except (httpx.HTTPError, OSError, ValueError) as exc:
            found.append({"url":str(url), "error":str(exc)})
    return {"answer": ans.text, "outreach_candidates": [], "nap_checks": found}
