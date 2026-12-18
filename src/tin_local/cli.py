"""Command line entry point."""

import asyncio
import json
import subprocess
from pathlib import Path

import typer

from tin_local import agents, report, store
from tin_local.config import load_site
from tin_local.crawl import crawl
from tin_local.workflows import (
    architecture,
    brief,
    domain_move,
    mentions,
    prompt_panel,
    search_console,
    site_health,
    visibility,
)

app = typer.Typer(no_args_is_help=True)


@app.command("agents")
def agents_cmd(action: str = typer.Argument("check")):
    if action != "check":
        raise typer.BadParameter("supported action: check")
    for n, ok in agents.available().items():
        typer.echo(f"{n}: {'available' if ok else 'not found'}")


@app.command("site-health")
def health(site: str = typer.Option(...), limit: int = typer.Option(150), psi: bool = typer.Option(False, "--psi")):
    s = load_site(site)
    result = asyncio.run(site_health.run(s, min(limit, 150), psi=psi))
    store.save(site, "site-health", result)
    p = report.write(site, "site-health", result)
    typer.echo(
        f"Checked {result['pages_checked']} pages; {len(result['findings'])} findings. Report: {p}"
    )


@app.command("prompt-panel")
def panel(
    site: str = typer.Option(...),
    regenerate: bool = typer.Option(False),
    limit: int = typer.Option(36, help="Maximum prompts; services and languages are interleaved."),
):
    s = load_site(site)
    rows = prompt_panel.generate(s, limit=limit)
    p = prompt_panel.save_panel(s, rows, regenerate)
    typer.echo(f"{len(rows)} prompts; {p}")


@app.command("search-console")
def gsc(site: str = typer.Option(...)):
    result = search_console.analyze(Path("data") / site / "gsc")
    store.save(site, "search-console", result)
    typer.echo(f"Analyzed {len(result['rows'])} rows")


@app.command("visibility")
def visibility_cmd(
    site: str = typer.Option(...),
    agent: str = typer.Option("codex"),
    max_prompts: int = typer.Option(12),
    timeout: int = typer.Option(120),
):
    s = load_site(site)
    panel_path = Path("sites") / f"{site}.panel.json"
    if not panel_path.exists():
        raise typer.BadParameter("Run prompt-panel first")
    prompts = json.loads(panel_path.read_text())
    result = visibility.run(s, prompts, agent=agent, max_prompts=max_prompts, timeout=timeout)
    store.save(site, "visibility", result)
    p = report.write(site, "visibility", result)
    typer.echo(f"Brand share {result['brand_share']:.1%}; report: {p}")


@app.command("mentions")
def mentions_cmd(
    site: str = typer.Option(...),
    agent: str = typer.Option("codex"),
    timeout: int = typer.Option(120),
):
    result = mentions.run(load_site(site), agent=agent, timeout=timeout)
    store.save(site, "mentions", result)
    typer.echo(result["answer"])


@app.command("architecture")
def architecture_cmd(site: str = typer.Option(...), limit: int = typer.Option(150)):
    s = load_site(site)
    _, pages = asyncio.run(crawl(str(s.url).rstrip("/"), min(limit, 150)))
    result = architecture.analyze(pages, str(s.url).rstrip("/"))
    store.save(site, "architecture", result)
    typer.echo(json.dumps(result, indent=2))


@app.command("domain-move")
def move(site: str = typer.Option(...)):
    s = load_site(site)
    result = domain_move.run(s)
    store.save(site, "domain-move", result)
    typer.echo(json.dumps(result, indent=2))


@app.command("brief")
def weekly(
    site: str = typer.Option(...),
    github_issues: str | None = typer.Option(None),
    yes: bool = typer.Option(False),
):
    p = brief.generate(site)
    typer.echo(f"Wrote {p}")
    if github_issues:
        if "/" not in github_issues:
            raise typer.BadParameter("use owner/repo")
        result = store.latest(site, "site-health") or {}
        seen = set()
        for finding in result.get("findings", []):
            if finding.get("severity") != "high":
                continue
            title = f"[{finding.get('check')}] {finding.get('url', site)}"
            if title in seen:
                continue
            seen.add(title)
            existing = subprocess.run(["gh", "issue", "list", "--repo", github_issues, "--state", "open", "--json", "title"], capture_output=True, text=True, check=False)
            if existing.returncode == 0 and any(x.get("title") == title for x in json.loads(existing.stdout or "[]")):
                continue
            body = finding.get("detail", "")
            if yes:
                create = ["gh", "issue", "create", "--repo", github_issues, "--title", title, "--body", body]
                # The label is optional: create it if missing, else file the issue unlabelled.
                labelled = subprocess.run(["gh", "label", "create", "tin-local", "--repo", github_issues, "--force"], capture_output=True, text=True, check=False).returncode == 0
                subprocess.run(create + (["--label", "tin-local"] if labelled else []), check=True)
            else:
                typer.echo(f"Would create: {title}\n{body}")
        if not yes:
            typer.echo("Dry run: pass --yes to create issues.")
