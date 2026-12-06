"""FastMCP stdio tools for local workflow results."""

from mcp.server.fastmcp import FastMCP

from tin_local.config import load_site
from tin_local.store import latest
from tin_local.workflows import prompt_panel

mcp = FastMCP("tin-local")


@mcp.tool()
def list_runs(site: str) -> list[str]:
    from pathlib import Path

    return [str(p) for p in (Path("data") / site).glob("*/*.json") if p.name != "latest.json"]


@mcp.tool()
def get_report(site: str, workflow: str) -> str:
    from pathlib import Path

    p = Path("reports") / site / f"{workflow.upper().replace('-', '_')}.md"
    return p.read_text() if p.exists() else "Report not found"


@mcp.tool()
def compare_runs(site: str, workflow: str) -> dict:
    return latest(site, workflow) or {"error": "No run found"}


@mcp.tool()
def make_prompt_panel(site: str) -> list[dict]:
    return prompt_panel.generate(load_site(site))


def main():
    mcp.run(transport="stdio")
