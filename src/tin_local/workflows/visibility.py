# Adapted from tin-computer/tin src/tin_lite/ai_visibility.py @3313c10 (Apache-2.0). Modified: simple local agent scoring and persisted raw answers.
import re
import subprocess
from urllib.parse import urlsplit

import httpx

from tin_local.agents import ask


def score(answer, site):
    # A host in a query string, email address or third-party slug isn't a citation.
    pattern = r"""https?://[^\s)<>"']+"""
    urls = list(
        dict.fromkeys([*answer.cited_urls, *re.findall(pattern, answer.text, re.IGNORECASE)])
    )
    hosts = set()
    for url in urls:
        try:
            parts = urlsplit(url)
            if parts.scheme in {"http", "https"} and parts.hostname:
                hosts.add(parts.hostname)
        except ValueError:
            continue
    text = re.sub(pattern, " ", answer.text, flags=re.IGNORECASE)
    matches = [
        m.start()
        for name in site.brand_names
        if name
        for m in [re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", text, re.IGNORECASE)]
        if m
    ]
    primary = site.url.host in hosts
    alias = any(a.host in hosts for a in site.aliases)
    return {
        "brand_mentioned": bool(matches),
        "domain_cited": primary or alias,
        "primary_cited": primary,
        "alias_cited": alias,
        "first_position": min(matches, default=None),
        "cited_domains": urls,
    }


def run(site, prompts, agent="codex", max_prompts=12, timeout=120):
    # Adapted from tin-computer/tin ai_visibility_run.py @4c12ac1.
    # Exclude missing answers from shares and stop after repeated provider failures.
    selected = prompts[:max_prompts]
    rows, failures = [], []
    consecutive_failures = 0
    for prompt in selected:
        try:
            ans = ask(prompt["prompt"], agent=agent, web_search=True, timeout=timeout)
        except (httpx.HTTPError, subprocess.TimeoutExpired, RuntimeError, OSError) as exc:
            failures.append({"prompt": prompt, "reason": type(exc).__name__})
            consecutive_failures += 1
            if consecutive_failures == 3:
                break
            continue
        consecutive_failures = 0
        if not ans.text.strip() and not ans.cited_urls:
            failures.append({"prompt": prompt, "reason": "no_answer"})
            continue
        rows.append(
            {
                "prompt": prompt,
                "answer": ans.text,
                "score": score(ans, site),
                "agent": ans.agent,
                "model": ans.model,
            }
        )
    return {
        "requested": len(selected),
        "failures": failures,
        "skipped": len(selected) - len(rows) - len(failures),
        "results": rows,
        "brand_share": sum(r["score"]["brand_mentioned"] for r in rows) / len(rows)
        if rows
        else None,
    }
