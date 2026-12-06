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
            history = sorted((base / wf).glob("*.json")) if (base / wf).exists() else []
            history = [item for item in history if item.name != "latest.json"]
            if len(history) >= 2:
                previous = json.loads(history[-2].read_text())
                for category, score in d.get("scores", {}).items():
                    old_score = previous.get("scores", {}).get(category)
                    if old_score is not None and score < old_score:
                        actions.append(("high", f"{wf}: regression — {category} score fell from {old_score} to {score}"))
                old_findings = {(x.get("check"), x.get("url"), x.get("detail")) for x in previous.get("findings", [])}
                for finding in findings:
                    key = (finding.get("check"), finding.get("url"), finding.get("detail"))
                    if key not in old_findings:
                        actions.append((finding.get("severity", "medium"), f"{wf}: new regression — {key[0]} {key[1] or ''} {key[2] or ''}"))
                old_share = previous.get("brand_share")
                new_share = d.get("brand_share")
                if old_share is not None and new_share is not None and new_share < old_share:
                    actions.append(("high", f"{wf}: visibility share fell from {old_share:.1%} to {new_share:.1%}"))
    actions.sort(key=lambda x: {"high": 0, "medium": 1, "low": 2}.get(x[0], 3))
    text = "# Weekly brief\n\n" + "\n".join(
        f"{i}. **{sev}** {msg}" for i, (sev, msg) in enumerate(actions[:5], 1)
    )
    p = Path("reports") / site / "WEEKLY_BRIEF.md"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text or "# Weekly brief\n\nNo workflow runs yet.\n")
    return p
