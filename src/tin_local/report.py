"""Markdown report output."""

from pathlib import Path


def write(site, workflow, result):
    p = Path("reports") / site / f"{workflow.upper().replace('-', '_')}.md"
    p.parent.mkdir(parents=True, exist_ok=True)
    if workflow == "monthly-summary":
        p.write_text(result["summary"] + "\n", encoding="utf-8")
        return p
    if workflow in ("bing", "monthly"):
        lines = [f"# {workflow.title()}: {site}", ""]
        for key, value in result.items():
            label = key.replace("_", " ").capitalize() if workflow == "bing" else key
            if isinstance(value, dict):
                value = ", ".join(f"{k} = {v}" for k, v in value.items() if k != "__type")
            lines.append(f"- **{label}** {value}")
        p.write_text("\n".join(lines) + "\n")
        return p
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
    if result.get("pagespeed"):
        lines += ["", "## PageSpeed (mobile)", "", "| URL | Score | Field data | LCP ms (field) | CLS (field) | INP ms (field) | LCP ms (lab) |", "|---|---|---|---|---|---|---|"]
        for m in result["pagespeed"]:
            url = str(m["url"]).replace("|", "\\|")
            scope = "site-wide" if m.get("field_scope") == "origin" else "this page"
            lines.append(f"| {url} | {m.get('performance_score')} | {scope} | {m.get('lcp')} | {m.get('cls')} | {m.get('inp')} | {m.get('lab_lcp')} |")
    p.write_text("\n".join(lines) + "\n")
    return p
