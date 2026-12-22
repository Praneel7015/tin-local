"""Local agent CLI adapters; invocations run outside any target site repository."""

import os
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass

import httpx


@dataclass
class AgentAnswer:
    text: str
    cited_urls: list[str]
    agent: str
    model: str
    duration: float


def available() -> dict[str, bool]:
    return {"claude": shutil.which("claude") is not None, "codex": shutil.which("codex") is not None,
            "agy": shutil.which("agy") is not None, "anthropic": bool(os.getenv("ANTHROPIC_API_KEY")),
            "openai": bool(os.getenv("OPENAI_API_KEY")), "gemini": bool(os.getenv("GEMINI_API_KEY"))}


def ask(
    prompt: str, *, agent: str = "codex", web_search: bool = False, timeout: int = 120
) -> AgentAnswer:
    if agent in {"anthropic", "openai", "gemini", "api"}:
        agent = next((x for x in ("openai", "anthropic", "gemini") if agent == x and available()[x]), None) if agent != "api" else next((x for x in ("openai", "anthropic", "gemini") if available()[x]), None)
        if not agent:
            raise RuntimeError("No API agent key is configured")
        start = time.monotonic()
        key = os.environ[{"openai":"OPENAI_API_KEY", "anthropic":"ANTHROPIC_API_KEY", "gemini":"GEMINI_API_KEY"}[agent]]
        with httpx.Client(timeout=timeout) as client:
            if agent == "openai":
                model = os.getenv("OPENAI_MODEL", "gpt-4.1-mini")
                body = {"model": model, "input": prompt, "tools": [{"type":"web_search"}] if web_search else []}
                response = client.post("https://api.openai.com/v1/responses", headers={"Authorization":f"Bearer {key}"}, json=body)
                response.raise_for_status(); data=response.json()
                text = "".join(x.get("text", "") for item in data.get("output", []) for x in item.get("content", []) if x.get("type") == "output_text")
                urls = [
                    a["url"] for item in data.get("output", []) for x in item.get("content", [])
                    for a in x.get("annotations", []) if a.get("type") == "url_citation" and a.get("url")
                ]
            elif agent == "anthropic":
                model = os.getenv("ANTHROPIC_MODEL", "claude-3-5-haiku-latest")
                tools = [{"type":"web_search_20250305","name":"web_search","max_uses":5}] if web_search else []
                response=client.post("https://api.anthropic.com/v1/messages",headers={"x-api-key":key,"anthropic-version":"2023-06-01"},json={"model":model,"max_tokens":2048,"messages":[{"role":"user","content":prompt}],"tools":tools}); response.raise_for_status(); data=response.json()
                text="\n".join(x.get("text","") for x in data.get("content",[]) if x.get("type")=="text")
                urls = [
                    a["url"] for x in data.get("content", []) if x.get("type") == "text"
                    for a in x.get("citations", []) if a.get("url")
                ]
            else:
                model=os.getenv("GEMINI_MODEL","gemini-2.0-flash")
                tools=[{"google_search":{}}] if web_search else []
                response=client.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}",json={"contents":[{"parts":[{"text":prompt}]}],"tools":tools}); response.raise_for_status(); data=response.json()
                text="\n".join(p.get("text","") for p in data.get("candidates",[{}])[0].get("content",{}).get("parts",[])); urls=[]
        return AgentAnswer(text, urls, agent, model, time.monotonic()-start)
    cmds = {
        "claude": ["claude", "-p", prompt, "--allowedTools", "WebSearch"],
        # --search is a top-level codex option; it must precede the exec subcommand.
        "codex": ["codex", "--search", "exec", "--skip-git-repo-check", prompt],
        "agy": ["agy", f"-p={prompt}"],
    }
    if agent not in cmds or not shutil.which(agent):
        raise RuntimeError(f"Agent unavailable: {agent}")
    cmd = cmds[agent]
    if not web_search:
        if agent == "codex": cmd = ["codex", "exec", "--skip-git-repo-check", prompt]
        if agent == "agy": cmd = ["agy", f"-p={prompt}"]
    if not web_search and agent == "claude":
        cmd = ["claude", "-p", prompt]
    start = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="tin-local-") as cwd:
        p = subprocess.run(
            cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout, check=False,
            stdin=subprocess.DEVNULL,  # codex waits on an open stdin
        )
    if p.returncode:
        raise RuntimeError(p.stderr.strip() or f"{agent} exited {p.returncode}")
    return AgentAnswer(p.stdout, [], agent, "default", time.monotonic() - start)
