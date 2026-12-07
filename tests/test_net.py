import httpx

from tin_local import net


def test_parse_headers_keeps_last_block():
    raw = "HTTP/1.1 100 Continue\r\n\r\nHTTP/2 307\r\nlocation: /te/bail\r\nx-vercel-mitigated: challenge\r\n\r\n"
    status, headers = net._parse_headers(raw)
    assert status == 307
    assert ("location", "/te/bail") in headers
    assert ("x-vercel-mitigated", "challenge") in headers


def test_curl_args_send_ua_and_skip_encoding_headers(tmp_path):
    request = httpx.Request("HEAD", "https://example.com/a", headers={"User-Agent": net.UA, "Accept-Encoding": "gzip"})
    args = net._curl_args(request, 10, str(tmp_path / "h"), str(tmp_path / "b"))
    assert "--head" in args
    assert any(a.lower() == f"user-agent: {net.UA}".lower() for a in args)
    assert not any(a.lower().startswith("accept-encoding") for a in args)
    assert args[-1] == "https://example.com/a"


def test_transport_selection(monkeypatch):
    monkeypatch.setenv("TIN_LOCAL_TRANSPORT", "httpx")
    assert not isinstance(net.site_client()._transport, net.CurlTransport)
    monkeypatch.setenv("TIN_LOCAL_TRANSPORT", "auto")
    monkeypatch.setattr(net.shutil, "which", lambda _: "/usr/bin/curl")
    assert isinstance(net.site_client()._transport, net.CurlTransport)


def test_is_challenged():
    req = httpx.Request("GET", "https://example.com/")
    assert net.is_challenged(httpx.Response(403, headers={"x-vercel-mitigated": "challenge"}, request=req))
    assert net.is_challenged(httpx.Response(403, headers={"cf-mitigated": "challenge"}, request=req))
    assert net.is_challenged(httpx.Response(429, request=req))
    assert not net.is_challenged(httpx.Response(403, request=req))
    assert not net.is_challenged(httpx.Response(200, request=req))
