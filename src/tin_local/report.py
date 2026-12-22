"""Markdown report output."""

from pathlib import Path


def write(site, workflow, result):
    p = Path("reports") / site / f"{workflow.upper().replace('-', '_')}.md"
    p.parent.mkdir(parents=True, exist_ok=True)
    if workflow == "google-visibility":
        from tin_local.workflows.google_visibility import markdown

        p.write_text(markdown(result), encoding="utf-8")
        return p
    if workflow == "visibility":
        rows = result["results"]
        lines = ["# Prompt visibility", "", f"Answers checked: {len(rows)}"]
        if result.get("failures"):
            from collections import Counter

            reasons = Counter(f["reason"] for f in result["failures"])
            lines.append(f"- Skipped: {result['skipped']}")
            lines.extend(f"- {reason}: {count}" for reason, count in reasons.items())
        for key, title in (
            ("brand_mentioned", "Name matches"),
            ("primary_cited", "Links to the current site"),
            ("alias_cited", "Links to previous or alternate hosts"),
        ):
            lines.append(f"- {title}: {sum(bool(r['score'].get(key)) for r in rows)}")
        lines += ["", "These are sampled answers. Verify identities and recommendations manually.", ""]
        for row in rows:
            score = row["score"]
            if score["brand_mentioned"] or score["domain_cited"]:
                lines.append(f"- {row['agent']} · {row['prompt']['prompt']}")
                lines.extend(f"  - {url}" for url in score["cited_domains"])
        p.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return p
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
