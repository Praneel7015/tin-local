"""Review upstream main in a private bare cache. Never check out or execute upstream files."""

import argparse
import os
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
URL = "https://github.com/tin-computer/tin.git"
PIN = ROOT / "upstream-main.txt"
AREAS = (
    "src/tin_lite/organic*",
    "src/tin_lite/ai_visibility*",
    "src/tin_lite/prompt_panel*",
    "src/tin_lite/*search_console*",
    "src/tin_lite/*brief*",
    "workflow_packages/organic.*",
    "codex_procedures/organic.*",
    "tests/test_organic*",
    "tests/test_ai_visibility*",
    "tests/test_prompt_panel*",
    "docs/ai-visibility*",
    "docs/organic*",
)


def git(cache, *args):
    return subprocess.run(
        ["git", "-C", str(cache), *args],
        check=True,
        timeout=180,
        text=True,
        capture_output=True,
        env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
    ).stdout.strip()


def review(cache, base, head):
    if not all(re.fullmatch("[a-f0-9]{40}", sha) for sha in (base, head)):
        raise ValueError("Expected two full commit IDs")
    if git(cache, "merge-base", base, head) != base:
        raise ValueError("Upstream history diverged. Inspect manually before updating the pin.")
    if base == head:
        return f"Up to date with tin-computer/tin main at {head}.\n"
    span = f"{base}..{head}"
    count = git(cache, "rev-list", "--count", span)
    changes = git(cache, "diff", "--name-status", span, "--", *AREAS)
    subjects = git(cache, "log", "--format=%h %s", span, "--", *AREAS)
    return (
        f"# Tin upstream review\n\n{count} commits since {base}\n\n"
        f"[Full comparison](https://github.com/tin-computer/tin/compare/{base}...{head})\n\n"
        f"## Related commits\n\n{subjects or 'None'}\n\n## Related paths\n\n{changes or 'None'}\n"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--since", help="Override the reviewed revision for this comparison only")
    args = parser.parse_args()
    cache = ROOT / "data" / "upstream.git"
    cache.mkdir(parents=True, exist_ok=True)
    if not (cache / "HEAD").exists():
        git(cache, "init", "--bare")
        git(cache, "remote", "add", "origin", URL)
    if git(cache, "remote", "get-url", "origin") != URL:
        raise ValueError("Unexpected origin in upstream cache")
    git(
        cache,
        "fetch",
        "--filter=blob:none",
        "--no-tags",
        "origin",
        "+refs/heads/main:refs/remotes/origin/main",
    )
    head = git(cache, "rev-parse", "refs/remotes/origin/main")
    result = review(cache, args.since or PIN.read_text().strip(), head)
    report = ROOT / "reports" / "UPSTREAM.md"
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(result)
    print(result)


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as exc:
        raise SystemExit(f"Git failed. {exc.stderr.strip()}") from None
