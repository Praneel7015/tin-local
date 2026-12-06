"""Local agent CLI adapters; invocations run outside any target site repository."""

import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass


@dataclass
class AgentAnswer:
    text: str
    cited_urls: list[str]
    agent: str
    model: str
    duration: float


def available() -> dict[str, bool]:
    return {name: shutil.which(name) is not None for name in ("claude", "codex", "agy")}


def ask(
    prompt: str, *, agent: str = "codex", web_search: bool = False, timeout: int = 120
) -> AgentAnswer:
    cmds = {
        "claude": ["claude", "-p", prompt, "--allowedTools", "WebSearch"],
        "codex": ["codex", "exec", "--search", prompt],
        "agy": ["agy", f"-p={prompt}"],
    }
    if agent not in cmds or not shutil.which(agent):
        raise RuntimeError(f"Agent unavailable: {agent}")
    cmd = cmds[agent]
    if not web_search and agent == "claude":
        cmd = ["claude", "-p", prompt]
    start = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="tin-local-") as cwd:
        p = subprocess.run(
            cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout, check=False
        )
    if p.returncode:
        raise RuntimeError(p.stderr.strip() or f"{agent} exited {p.returncode}")
    return AgentAnswer(p.stdout, [], agent, "default", time.monotonic() - start)
