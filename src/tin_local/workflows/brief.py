"""Summarize current workflow results and regressions."""

import json
from pathlib import Path


def generate(site):
    base = Path("data") / site
    actions = []
    for wf in (
        "site-health",
        "visibility",
        "search-console",
        "architecture",
        "mentions",
        "domain-move",
    ):
        f = base / wf / "latest.json"
        if f.exists():
            d = json.loads(f.read_text())
            findings = d.get("findings", [])
            actions.extend(
                (
                    x.get("severity", "medium"),
                    f"{wf}: {x.get('check', 'finding')} — {x.get('detail', '')}",
                )
                for x in findings[:5]
            )
    actions.sort(key=lambda x: {"high": 0, "medium": 1, "low": 2}.get(x[0], 3))
    text = "# Weekly brief\n\n" + "\n".join(
        f"{i}. **{sev}** {msg}" for i, (sev, msg) in enumerate(actions[:5], 1)
    )
    p = Path("reports") / site / "WEEKLY_BRIEF.md"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text or "# Weekly brief\n\nNo workflow runs yet.\n")
    return p
