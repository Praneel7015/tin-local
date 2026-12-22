import asyncio
import shutil
from pathlib import Path

import httpx
import respx
from pydantic import HttpUrl

from tin_local.agents import AgentAnswer
from tin_local.config import Site, load_site
from tin_local.crawl import crawl
from tin_local.workflows import (
    architecture,
    brief,
    mentions,
    search_console,
    site_health,
)
from tin_local.workflows.prompt_panel import generate
from tin_local.workflows.visibility import score


def test_panel():
    assert len(generate(load_site("gslawfirm"))) == 36


def test_visibility_score():
    s = load_site("gslawfirm")
    r = score(AgentAnswer("GS Law Firm https://sunitha.sindhole.com", [], "fake", "test", 0), s)
    assert r["brand_mentioned"] and r["domain_cited"]


def test_visibility_run_with_fake_agent(monkeypatch):
    from tin_local.workflows import visibility
    monkeypatch.setattr(visibility, "ask", lambda prompt, **kwargs: AgentAnswer("GS Law Firm", [], "fake", "test", 0))
    result=visibility.run(load_site("gslawfirm"), [{"prompt":"legal help"}], max_prompts=1)
    assert result["brand_share"] == 1.0 and result["results"][0]["score"]["brand_mentioned"]


@respx.mock
def test_crawler_does_not_persist_locale_cookie():
    respx.get("https://sample.test/robots.txt").mock(return_value=httpx.Response(200, text=""))
    respx.get("https://sample.test/sitemap.xml").mock(return_value=httpx.Response(200, text='<urlset><url><loc>https://sample.test/</loc><loc>https://sample.test/page</loc></url></urlset>'))
    calls = []
    def page(request):
        calls.append(request.headers.get("cookie"))
        return httpx.Response(200, text="<title>Same</title>", headers={"content-type":"text/html", **({"set-cookie":"NEXT_LOCALE=te"} if request.url.path == "/" else {})})
    respx.get("https://sample.test/").mock(side_effect=page)
    respx.get("https://sample.test/page").mock(side_effect=page)
    _, pages = asyncio.run(crawl("https://sample.test", 10))
    assert len(pages) == 2 and all(not p["redirect_chain"] for p in pages)
    assert calls == [None, None]


@respx.mock
def test_locale_redirects_detected():
    def root_response(request):
        if request.headers.get("accept-language") or request.headers.get("cookie"):
            lang=request.headers.get("accept-language", "")
            return httpx.Response(307, headers={"location":"/te/" if "te" in lang or "NEXT_LOCALE=te" in request.headers.get("cookie", "") else "/hi/"})
        return httpx.Response(200, text='<title>A</title><meta name="description" content="A"><h1>A</h1><link rel="canonical" href="https://sample.test/">', headers={"content-type":"text/html"})
    respx.get("https://sample.test/").mock(side_effect=root_response)
    respx.get("https://sample.test/robots.txt").mock(return_value=httpx.Response(200, text="User-agent: *"))
    respx.get("https://sample.test/sitemap.xml").mock(return_value=httpx.Response(200, text='<urlset><url><loc>https://sample.test/</loc></url></urlset>'))
    for prefix in ("te", "hi"):
        respx.get(f"https://sample.test/{prefix}/").mock(return_value=httpx.Response(200, text="<h1>localized</h1>", headers={"content-type":"text/html"}))
    respx.get("https://sample.test/llms.txt").mock(return_value=httpx.Response(404))
    respx.get("https://sample.test/llms-full.txt").mock(return_value=httpx.Response(404))
    s = Site(name="x", url=HttpUrl("https://sample.test"), languages=["en","te","hi"])
    result = asyncio.run(site_health.run(s, 10))
    assert len([f for f in result["findings"] if f["check"] == "locale_redirects"]) == 3


def test_config_local_override_merge(tmp_path):
    (tmp_path / "sites").mkdir()
    (tmp_path / "sites/x.toml").write_text('name="x"\nurl="https://example.test"\n[nap]\nname="Base"\nlocality="City"\n')
    (tmp_path / "sites/x.local.toml").write_text('[nap]\nphone="123"\nstreet="1 Main"\n')
    site=load_site("x", tmp_path)
    assert site.nap == {"name":"Base", "locality":"City", "phone":"123", "street":"1 Main"}


def test_search_console_comparison_fixture(tmp_path):
    shutil.copy(Path("tests/fixtures/gsc-previous.csv"), tmp_path / "01.csv")
    shutil.copy(Path("tests/fixtures/gsc-current.csv"), tmp_path / "02.csv")
    result=search_console.analyze(tmp_path)
    assert result["new_queries"] == ["fake new query"]
    assert result["lost_queries"] == ["fake lost query"]
    assert result["pages_losing_clicks"][0]["clicks_delta"] == -3


def test_architecture_graph():
    pages=[{"url":"https://x/","html":"<a href='/a'>A</a>"},{"url":"https://x/a","html":"<a href='/'>Home</a>"},{"url":"https://x/orphan","html":""}]
    result=architecture.analyze(pages,"https://x/")
    assert result["orphan_pages"] == ["https://x/orphan"]
    assert result["depth"]["https://x/a"] == 1


def test_nap_normalization():
    assert mentions.normalize("GS Law Firm, Kondapur!") == "gslawfirmkondapur"


@respx.mock
def test_domain_move_aliases():
    from tin_local.workflows.domain_move import run
    respx.get("https://old.test/").mock(return_value=httpx.Response(301, headers={"location":"https://new.test/"}))
    respx.get("https://old.test/robots.txt").mock(return_value=httpx.Response(301, headers={"location":"https://new.test/robots.txt"}))
    respx.get("https://old.test/sitemap.xml").mock(return_value=httpx.Response(308, headers={"location":"https://new.test/sitemap.xml"}))
    respx.get("https://new.test/").mock(return_value=httpx.Response(200, text='<link rel="canonical" href="https://new.test/">'))
    site=Site(name="x",url=HttpUrl("https://new.test"),aliases=[HttpUrl("https://old.test")])
    result=run(site)
    assert len(result["checks"]) == 3 and all(x["single_hop_301"] for x in result["checks"])


def test_brief_regression_diff(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    base=tmp_path/"data/x/site-health"; base.mkdir(parents=True)
    (base/"latest.json").write_text('{"findings":[{"severity":"high","check":"http","detail":"bad"}]}')
    path=brief.generate("x")
    assert "**high**" in path.read_text() and "bad" in path.read_text()


def test_brief_detects_new_regression(tmp_path, monkeypatch):
    import json
    monkeypatch.chdir(tmp_path)
    base=tmp_path/"data/x/site-health"; base.mkdir(parents=True)
    (base/"20260101.json").write_text(json.dumps({"scores":{"technical":90},"findings":[]}))
    (base/"20260102.json").write_text(json.dumps({"scores":{"technical":70},"findings":[{"severity":"high","check":"http","detail":"bad"}]}))
    (base/"latest.json").write_text((base/"20260102.json").read_text())
    path=brief.generate("x")
    assert "regression" in path.read_text()


@respx.mock
def test_site_health_basic():
    respx.get("https://sample.test/robots.txt").mock(return_value=httpx.Response(200, text="User-agent: *"))
    respx.get("https://sample.test/sitemap.xml").mock(return_value=httpx.Response(200, text='<urlset><url><loc>https://sample.test/</loc></url></urlset>'))
    respx.get("https://sample.test/").mock(return_value=httpx.Response(200, text='<title>A</title><meta name="description" content="A"><h1>A</h1><link rel="canonical" href="https://sample.test/">', headers={"content-type":"text/html"}))
    for path in ("llms.txt", "llms-full.txt"):
        respx.get(f"https://sample.test/{path}").mock(return_value=httpx.Response(200))
    s=Site(name="x",url=HttpUrl("https://sample.test"),languages=["en"])
    result=asyncio.run(site_health.run(s,1))
    assert result["pages_checked"] == 1 and not any(f["check"] == "http" for f in result["findings"])


@respx.mock
def test_firewall_challenge_stops_crawl_and_is_reported(monkeypatch):
    from tin_local import crawl as crawl_module

    monkeypatch.setattr(crawl_module, "DELAY_SECONDS", 0)
    monkeypatch.setattr(crawl_module, "CONCURRENCY", 1)
    locs = "".join(f"<url><loc>https://sample.test/p{i}</loc></url>" for i in range(8))
    respx.get("https://sample.test/robots.txt").mock(return_value=httpx.Response(200, text="User-agent: *"))
    respx.get("https://sample.test/sitemap.xml").mock(return_value=httpx.Response(200, text=f"<urlset>{locs}</urlset>"))
    page_route = respx.get(url__regex=r"https://sample\.test/p\d").mock(
        return_value=httpx.Response(403, headers={"x-vercel-mitigated": "challenge"}, text="challenge")
    )
    for path in ("llms.txt", "llms-full.txt"):
        respx.get(f"https://sample.test/{path}").mock(return_value=httpx.Response(200))
    s = Site(name="x", url=HttpUrl("https://sample.test"), languages=["en"])
    result = asyncio.run(site_health.run(s, 8))
    # Circuit breaker: stops after CHALLENGE_LIMIT challenged requests.
    assert page_route.call_count == crawl_module.CHALLENGE_LIMIT
    checks = [f["check"] for f in result["findings"]]
    assert "audit_blocked" in checks
    # Challenged pages are not reported as site errors.
    assert "http" not in checks and "title" not in checks
    assert result["pages_checked"] == 0


def test_panel_keeps_every_language():
    site = load_site("gslawfirm")
    languages = {row["language"] for row in generate(site)}
    assert languages == set(site.languages)


def test_search_console_percentage_ctr(tmp_path):
    (tmp_path / "01.csv").write_text("Top queries,Clicks,Impressions,CTR,Position\nfake query,1,200,0.50%,7.5\n")
    result = search_console.analyze(tmp_path)
    assert result["rows"][0]["ctr"] == 0.005
    assert len(result["low_ctr"]) == 1 and len(result["striking_distance"]) == 1


def test_architecture_home_without_trailing_slash():
    pages=[{"url":"https://x/","html":"<a href='/a'>A</a>"},{"url":"https://x/a","html":"<a href='/'>Home</a>"}]
    result=architecture.analyze(pages,"https://x")
    assert result["depth"]["https://x/a"] == 1
    assert result["orphan_pages"] == []


def test_panel_intents_distinct_in_every_language():
    rows = generate(load_site("gslawfirm"))
    for lang in {r["language"] for r in rows}:
        group = [r for r in rows if r["language"] == lang]
        assert len({r["prompt"] for r in group}) == len(group)


def test_brief_search_console_identity(tmp_path, monkeypatch):
    import json
    monkeypatch.chdir(tmp_path)
    d = tmp_path / "data" / "s" / "search-console"
    d.mkdir(parents=True)
    def run(delta):
        return {"pages_losing_clicks": [{"key": "q", "clicks_delta": delta}]}
    (d / "01.json").write_text(json.dumps(run(-20)))
    (d / "02.json").write_text(json.dumps(run(-10)))
    (d / "latest.json").write_text(json.dumps(run(-10)))
    text = brief.generate("s").read_text()
    assert "new regression" not in text and "worsened" not in text
    assert "losing_clicks q clicks -10" in text
    (d / "02.json").write_text(json.dumps(run(-30)))
    (d / "latest.json").write_text(json.dumps(run(-30)))
    assert "worsened: losing_clicks q clicks -30 (was clicks -20)" in brief.generate("s").read_text()


def test_report_escapes_pipe_and_marks_origin_data(tmp_path, monkeypatch):
    from tin_local import report
    monkeypatch.chdir(tmp_path)
    p = report.write("s", "site-health", {"findings": [], "pagespeed": [{"url": "https://x/?a=1|2", "performance_score": 0.9, "field_scope": "origin", "cls": 0.04}]})
    row = next(line for line in p.read_text().splitlines() if line.startswith("| https"))
    assert "a=1\\|2" in row and "site-wide" in row and row.count(" | ") == 6


def test_brief_search_console_uses_latest_row_and_top_pages():
    d = {"striking_distance": [{"Top queries": "q", "position": 15.0}, {"Top queries": "q", "position": 10.0}],
         "low_ctr": [{"Top pages": "/a", "ctr": 0.01, "impressions": 200}, {"Top pages": "/b", "ctr": 0.015, "impressions": 200}]}
    out = brief.to_findings("search-console", d)
    assert [x["detail"] for x in out if x["check"] == "striking_distance"] == ["position 10.0"]
    assert {x["url"] for x in out if x["check"] == "low_ctr"} == {"/a", "/b"}


def test_search_console_latest_row_wins_before_filters(tmp_path):
    import os
    old, new = tmp_path / "01.csv", tmp_path / "02.csv"
    old.write_text("Top queries,Clicks,Impressions,CTR,Position\nq,0,200,0.5%,15\n")
    new.write_text("Top queries,Clicks,Impressions,CTR,Position\nq,20,200,10%,1\n")
    os.utime(old, (1, 1))
    result = search_console.analyze(tmp_path)
    assert result["striking_distance"] == [] and result["low_ctr"] == []


def test_panel_spreads_across_services_and_languages():
    site = load_site("gslawfirm")
    rows = generate(site, limit=len(site.services) * len(site.languages))
    assert {r["service"] for r in rows} == set(site.services)
    assert {r["language"] for r in rows} == set(site.languages)
    assert len({r["intent"] for r in rows}) > 1


def test_visibility_distinguishes_aliases_and_mentions():
    s = load_site("gslawfirm")
    answer = AgentAnswer("https://gslawfirm.in.test/?q=gslawfirm.in", [], "fake", "test", 0)
    assert not score(answer, s)["domain_cited"]
    answer.cited_urls = ["https://sunitha.sindhole.com/bail"]
    r = score(answer, s)
    assert r["alias_cited"] and not r["primary_cited"]
    answer.cited_urls = ["https://gslawfirm.in/"]
    r = score(answer, s)
    assert r["primary_cited"] and not r["brand_mentioned"]


def test_partial_visibility_does_not_count_failures_as_absence(monkeypatch):
    from tin_local.workflows import visibility

    answers = iter(["GS Law Firm", "", None, None, None, "skipped"])

    def fake(prompt, **kwargs):
        value = next(answers)
        if value is None:
            raise RuntimeError("private provider text")
        return AgentAnswer(value, [], "fake", "test", 0)

    monkeypatch.setattr(visibility, "ask", fake)
    data = visibility.run(load_site("gslawfirm"), [{"prompt": "test"}] * 6)
    assert data["brand_share"] == 1 and len(data["results"]) == 1
    assert len(data["failures"]) == 4 and data["skipped"] == 1
    assert "private provider text" not in str(data)


@respx.mock
def test_health_parses_each_page_once(monkeypatch):
    from unittest.mock import Mock

    async def pages(*args):
        return {"robots": ""}, [
            {"url": "https://example.org/" + lang, "status": 200,
             "html": '<link rel="alternate" hreflang="te" href="/te">'
                     '<meta name="description" content="Shared">'}
            for lang in ["en", "te"]
        ]

    parser = Mock(wraps=site_health.BeautifulSoup)
    monkeypatch.setattr(site_health, "BeautifulSoup", parser)
    monkeypatch.setattr(site_health, "crawl", pages)
    respx.route().respond(200)
    result = asyncio.run(site_health.run(Site(name="x", url="https://example.org")))
    assert parser.call_count == 2
    assert result["category_counts"]["duplicate_description"] == 1
    assert result["category_counts"]["hreflang_reciprocity"] == 1
