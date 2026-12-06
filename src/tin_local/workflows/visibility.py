# Adapted from tin-computer/tin src/tin_lite/ai_visibility.py @3313c10 (Apache-2.0). Modified: simple local agent scoring and persisted raw answers.
import re

from tin_local.agents import ask


def score(answer, site):
    text = answer.text.lower()
    names = [x.lower() for x in site.brand_names]
    mentioned = next((n for n in names if n in text), None)
    domains = [str(site.url).split("//")[-1].rstrip("/")] + [
        str(a).split("//")[-1].rstrip("/") for a in site.aliases
    ]
    cited = [d for d in domains if d in text]
    return {
        "brand_mentioned": bool(mentioned),
        "domain_cited": bool(cited),
        "first_position": text.find(mentioned) if mentioned else None,
        "cited_domains": re.findall(r"https?://[^\s)]+", text),
    }


def run(site, prompts, agent="codex", max_prompts=12, timeout=120):
    rows = []
    for prompt in prompts[:max_prompts]:
        ans = ask(prompt["prompt"], agent=agent, web_search=True, timeout=timeout)
        rows.append(
            {"prompt": prompt, "answer": ans.text, "score": score(ans, site), "agent": agent}
        )
    return {
        "results": rows,
        "brand_share": sum(r["score"]["brand_mentioned"] for r in rows) / len(rows) if rows else 0,
    }
