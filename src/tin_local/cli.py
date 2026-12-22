"""Command line entry point."""

import asyncio
import json
import subprocess
from pathlib import Path

import typer

from tin_local import agents, report, store, summarize
from tin_local.config import load_site
from tin_local.crawl import crawl
from tin_local.workflows import (
    architecture,
    bing,
    brief,
    domain_move,
    google_visibility,
    mentions,
    prompt_panel,
    search_console,
    site_health,
    visibility,
)
from tin_local.workflows.api import FetchError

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
    limit: int = typer.Option(42, min=1, help="Maximum prompts; services and languages are interleaved."),
):
    s = load_site(site)
    rows = prompt_panel.generate(s, limit=limit)
    p = prompt_panel.save_panel(s, rows, regenerate)
    typer.echo(f"{len(json.loads(p.read_text()))} prompts; {p}")


@app.command("search-console")
def gsc(site: str = typer.Option(...), fetch: bool = typer.Option(False, "--fetch")):
    directory = Path("data") / site / "gsc"
    if fetch:
        try:
            search_console.fetch(load_site(site), directory)
        except FetchError as exc:
            raise typer.BadParameter(str(exc)) from None
    result = search_console.analyze(directory)
    store.save(site, "search-console", result)
    typer.echo(f"Analyzed {len(result['rows'])} rows")


@app.command("google-visibility")
def google_cmd(
    site: str = typer.Option(...),
    days: int = typer.Option(28, min=1, max=365),
    recent: bool = typer.Option(False, "--recent"),
):
    """Compare Google Web and generative AI performance. Use --recent for preliminary data."""
    try:
        result = google_visibility.run(load_site(site), days, recent)
    except FetchError as exc:
        raise typer.BadParameter(str(exc)) from None
    store.save(site, "google-visibility", result)
    path = report.write(site, "google-visibility", result)
    typer.echo(f"Google visibility report: {path}")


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
    if not result["results"]:
        raise typer.BadParameter(f"No usable answers. See {p}")
    if result["failures"]:
        typer.echo(f"Partial panel: {len(result['results'])}/{result['requested']} answered.")
    typer.echo(f"Brand share {result['brand_share']:.1%}; report: {p}")
    if result["failures"]:
        raise typer.BadParameter("Partial panel saved. Check VISIBILITY.md before comparing.")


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


@app.command("bing")
def bing_cmd(site: str = typer.Option(...)):
    try:
        result = bing.run(load_site(site), Path("data") / site / "bing")
    except FetchError as exc:
        raise typer.BadParameter(str(exc)) from None
    store.save(site, "bing", result)
    path = report.write(site, "bing", result)
    typer.echo(f"Bing report: {path}")


@app.command("monthly")
def monthly(
    site: str = typer.Option(...),
    agent: str = typer.Option("codex"),
    max_prompts: int = typer.Option(42),
    summary_language: summarize.Language = summarize.Language.en,
):
    """Run all monthly checks and report any failed steps."""
    steps = {
        "site-health": lambda: health(site, limit=150, psi=False),
        "search-console": lambda: gsc(site, fetch=True),
        "google-visibility": lambda: google_cmd(site, days=28, recent=False),
        "bing": lambda: bing_cmd(site),
        "visibility": lambda: visibility_cmd(site, agent, max_prompts, timeout=120),
        "brief": lambda: weekly(site, github_issues=None, yes=False),
    }
    results = {}
    try:
        key = summarize.api_key()
        if key:
            previous = summarize.snapshot(site)
        else:
            results["summary"] = "Skipped (no Bedrock key configured)"
    except Exception as exc:  # noqa: BLE001 - optional summary must not block checks
        key = ""
        results["summary"] = f"Failed ({type(exc).__name__})"

    succeeded = False
    for name, run in steps.items():
        try:
            run()
        except Exception as exc:  # noqa: BLE001 - isolate independent monthly steps
            # Unexpected exceptions can contain private URLs or agent output.
            reason = str(exc) if isinstance(exc, typer.BadParameter) else type(exc).__name__
            results[name] = f"Failed ({reason})"
            typer.echo(f"{name}: {results[name]}", err=True)
        else:
            results[name] = "Succeeded"
            succeeded = True
    if key:
        try:
            current = summarize.snapshot(site, results)
            summary = summarize.generate(key, summary_language, previous, current)
            store.save(site, "monthly-summary", summary)
            output = report.write(site, "monthly-summary", summary)
            results["summary"] = f"Wrote {output}"
        except Exception as exc:  # noqa: BLE001 - never print credentials or response bodies
            results["summary"] = f"Failed ({type(exc).__name__})"
    typer.echo(f"Monthly summary: {results['summary']}")
    path = report.write(site, "monthly", results)
    typer.echo(f"Monthly report: {path}")
    if not succeeded:
        raise typer.Exit(1)
