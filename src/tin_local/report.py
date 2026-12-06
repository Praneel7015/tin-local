"""Markdown report output."""

from pathlib import Path


def write(site, workflow, result):
    p = Path("reports") / site / f"{workflow.upper().replace('-', '_')}.md"
    p.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        f"# {workflow.replace('-', ' ').title()}: {site}",
        "",
        f"Pages checked: {result.get('pages_checked', 'n/a')}",
        f"Findings: {len(result.get('findings', []))}",
        "",
    ]
    for f in result.get("findings", []):
        lines.append(
            f"- **{f.get('severity', 'info')}** {f.get('check')}: {f.get('url', '')} {f.get('detail', '')}"
        )
    if not result.get("findings"):
        lines.append("No findings.")
    p.write_text("\n".join(lines) + "\n")
    return p
