"""HTTP clients for fetching the audited site.

Some hosts (for example Vercel with Bot Protection enabled) answer Python's
TLS client with ``403`` + ``x-vercel-mitigated: challenge`` while letting
``curl`` through. The site checks must see what real browsers and crawlers
see, so by default requests to the audited site go through the system
``curl`` binary (still sending tin-local's own, honest User-Agent). httpx keeps
handling redirects, history and timeouts on top of it.

Set ``TIN_LOCAL_TRANSPORT=httpx`` to use httpx's native transport (tests do
this so ``respx`` can mock requests), or ``curl`` to require curl.
"""

from __future__ import annotations

import asyncio
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import httpx

UA = "tin-local/0.1 (+https://github.com/Praneel7015/tin-local)"

# Headers curl manages itself, or that would make curl return a body httpx
# then tries to decode a second time.
_SKIP_HEADERS = {"host", "content-length", "accept-encoding", "connection", "transfer-encoding"}


def _curl_args(request: httpx.Request, timeout: float, header_file: str, body_file: str) -> list[str]:
    args = ["curl", "--silent", "--show-error", "--max-time", str(timeout), "--dump-header", header_file, "--output", body_file]
    method = request.method.upper()
    if method == "HEAD":
        args.append("--head")
    elif method != "GET":
        args += ["--request", method]
    for name, value in request.headers.items():
        if name.lower() not in _SKIP_HEADERS:
            args += ["--header", f"{name}: {value}"]
    content = request.read()
    if content:
        args += ["--data-binary", "@-"]
    args.append(str(request.url))
    return args


def _parse_headers(raw: str) -> tuple[int, list[tuple[str, str]]]:
    # --dump-header may hold several blocks (e.g. "100 Continue"); keep the last.
    blocks = [block for block in raw.replace("\r\n", "\n").split("\n\n") if block.strip().startswith("HTTP/")]
    if not blocks:
        raise httpx.RemoteProtocolError("curl returned no HTTP response headers")
    lines = blocks[-1].strip().split("\n")
    status = int(lines[0].split()[1])
    headers = []
    for line in lines[1:]:
        if ":" in line:
            name, value = line.split(":", 1)
            headers.append((name.strip(), value.strip()))
    return status, headers


def _run_curl(request: httpx.Request, timeout: float) -> httpx.Response:
    with tempfile.TemporaryDirectory(prefix="tin-local-") as tmp:
        header_file, body_file = str(Path(tmp, "h")), str(Path(tmp, "b"))
        args = _curl_args(request, timeout, header_file, body_file)
        content = request.read() or None
        result = subprocess.run(args, input=content, capture_output=True, timeout=timeout + 5, check=False)
        if result.returncode != 0:
            message = result.stderr.decode(errors="replace").strip() or f"curl exited {result.returncode}"
            if result.returncode == 28:
                raise httpx.ReadTimeout(message, request=request)
            raise httpx.ConnectError(message, request=request)
        status, headers = _parse_headers(Path(header_file).read_text(errors="replace"))
        body = Path(body_file).read_bytes() if Path(body_file).exists() else b""
        headers = [(name, value) for name, value in headers if name.lower() not in {"content-encoding", "transfer-encoding", "content-length"}]
        return httpx.Response(status, headers=headers, content=body, request=request)


def _timeout_for(request: httpx.Request, default: float = 20.0) -> float:
    timeout = request.extensions.get("timeout") or {}
    values = [value for value in timeout.values() if value]
    return float(max(values)) if values else default


class CurlTransport(httpx.BaseTransport):
    def handle_request(self, request: httpx.Request) -> httpx.Response:
        return _run_curl(request, _timeout_for(request))


class AsyncCurlTransport(httpx.AsyncBaseTransport):
    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        await request.aread()
        return await asyncio.to_thread(_run_curl, request, _timeout_for(request))


def _use_curl() -> bool:
    mode = os.environ.get("TIN_LOCAL_TRANSPORT", "auto").lower()
    if mode == "httpx":
        return False
    if mode == "curl":
        if not shutil.which("curl"):
            raise RuntimeError("TIN_LOCAL_TRANSPORT=curl but curl is not installed")
        return True
    return shutil.which("curl") is not None


def _with_defaults(kwargs: dict[str, Any]) -> dict[str, Any]:
    headers = {"User-Agent": UA, **(kwargs.pop("headers", None) or {})}
    return {"headers": headers, "timeout": 20, **kwargs}


def site_client(**kwargs: Any) -> httpx.Client:
    """A sync client for requests to the audited site."""
    kwargs = _with_defaults(kwargs)
    if _use_curl():
        kwargs["transport"] = CurlTransport()
    return httpx.Client(**kwargs)


def async_site_client(**kwargs: Any) -> httpx.AsyncClient:
    """An async client for requests to the audited site."""
    kwargs = _with_defaults(kwargs)
    if _use_curl():
        kwargs["transport"] = AsyncCurlTransport()
    return httpx.AsyncClient(**kwargs)


def is_challenged(response: httpx.Response) -> bool:
    """True when a host firewall/bot-protection answered instead of the site.

    Such responses say nothing about the page itself, so audits must not report
    them as site errors.
    """
    vercel = response.headers.get("x-vercel-mitigated", "").lower()
    cloudflare = response.headers.get("cf-mitigated", "").lower()
    return vercel in {"challenge", "deny"} or cloudflare == "challenge" or response.status_code == 429
