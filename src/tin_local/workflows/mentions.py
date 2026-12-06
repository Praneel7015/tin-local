# Adapted from tin-computer/tin workflow_packages/organic.mention_backlinks/PROMPT.md @3313c10 (Apache-2.0). Modified: report-only discovery; never contacts sites.
from tin_local.agents import ask


def run(site, agent="codex", timeout=120):
    names = ", ".join(site.brand_names)
    prompt = f"Use web search to find public web pages mentioning {names} or advocate {names}. Return URLs and whether each links to {site.url}. Do not contact anyone."
    ans = ask(prompt, agent=agent, web_search=True, timeout=timeout)
    return {"answer": ans.text, "outreach_candidates": []}
