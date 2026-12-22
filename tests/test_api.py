import csv
import json
from datetime import date
from pathlib import Path
from unittest.mock import Mock

import pytest
import respx
from typer.testing import CliRunner

from tin_local import cli, store
from tin_local.workflows import bing, search_console


@pytest.fixture(autouse=True)
def workspace(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for key in ("TIN_GSC_SERVICE_ACCOUNT", "TIN_BING_API_KEY_FILE", "TIN_BING_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    Path("sites").mkdir()
    Path("sites/demo.toml").write_text('name="Demo"\nurl="https://example.org"\n')


def invoke(*args):
    return CliRunner().invoke(cli.app, [*args, "--site", "demo"])


def test_window():
    assert search_console.date_window(date(2024, 3, 3)) == ("2024-02-02", "2024-02-29")


@respx.mock
def test_fetch(monkeypatch):
    monkeypatch.setenv("TIN_GSC_SERVICE_ACCOUNT", "/fake/key.json")
    auth = Mock(return_value=Mock(token="fake-token"))
    monkeypatch.setattr(
        search_console.service_account.Credentials, "from_service_account_file", auth
    )
    base = "https://www.googleapis.com/webmasters/v3/sites/sc-domain%3Aexample.org"
    query = respx.post(base + "/searchAnalytics/query")

    def response(request):
        import httpx

        dim = json.loads(request.content)["dimensions"][0]
        return httpx.Response(
            200,
            json={
                "rows": [
                    {"keys": [dim], "clicks": 3, "impressions": 100, "ctr": 0.03, "position": 6}
                ]
            },
        )

    query.mock(side_effect=response)
    respx.get(base + "/sitemaps").respond(json={"sitemap": []})
    directory = Path("data/demo/gsc")
    directory.mkdir(parents=True)
    start, end = search_console.date_window(date.today())
    for dim in ("Page", "Query"):
        (directory / f"{dim}.csv").write_text(
            f"{dim},Clicks,Impressions,CTR,Position\n{dim.lower()},5,120,4%,7\n"
        )
    result = invoke("search-console", "--fetch")
    assert result.exit_code == 0, result.output
    auth.assert_called_once_with(
        "/fake/key.json", scopes=["https://www.googleapis.com/auth/webmasters.readonly"]
    )
    auth.return_value.refresh.assert_called_once()
    for call, (dim, name) in zip(
        query.calls, [("Page", "pages"), ("Query", "queries")], strict=True
    ):
        assert call.request.headers["Authorization"] == "Bearer fake-token"
        assert json.loads(call.request.content) == {
            "dimensions": [dim.lower()],
            "startDate": start,
            "endDate": end,
            "rowLimit": 1000,
        }
        with (directory / f"{date.today()}-{name}.csv").open() as f:
            assert list(csv.reader(f)) == [
                [dim, "Clicks", "Impressions", "CTR", "Position"],
                [dim.lower(), "3", "100", "0.03", "6"],
            ]
    assert json.loads((directory / f"{date.today()}-sitemaps.json").read_text()) == {"sitemap": []}
    data = store.latest("demo", "search-console")
    assert not data["lost_queries"] and not data["new_queries"]
    assert [r["clicks_delta"] for r in data["comparison"]] == [-2, -2]


@respx.mock
def test_bing(monkeypatch):
    Path("key").write_text("dummy-key\n")
    monkeypatch.setenv("TIN_BING_API_KEY_FILE", "key")
    for method in ("GetPageStats", "GetQueryStats", "GetCrawlStats", "GetUrlSubmissionQuota"):
        value = (
            {"DailyQuota": 5} if method.endswith("Quota") else [{"Clicks": 3, "Impressions": 12}]
        )
        respx.get(
            f"{bing.BASE}/{method}",
            params={"siteUrl": "https://example.org/", "apikey": "dummy-key"},
        ).respond(json={"d": value})
    result = invoke("bing")
    assert result.exit_code == 0, result.output
    assert len(list(Path("data/demo/bing").glob(f"{date.today()}-*.json"))) == 4
    summary = store.latest("demo", "bing")
    assert summary["pages_clicks"] == 3
    assert summary["queries_impressions"] == 12
    assert "DailyQuota = 5" in Path("reports/demo/BING.md").read_text()


@respx.mock
def test_bing_error(monkeypatch):
    monkeypatch.setenv("TIN_BING_API_KEY", "dummy-key")
    respx.get(f"{bing.BASE}/GetQueryStats").respond(403, text="dummy-key")
    result = invoke("bing")
    assert result.exit_code and "403" in result.output
    assert "dummy-key" not in result.output


@pytest.mark.parametrize(
    ("args", "variable"),
    [(("bing",), "TIN_BING_API_KEY"), (("search-console", "--fetch"), "TIN_GSC_SERVICE_ACCOUNT")],
)
def test_missing_credentials(args, variable):
    result = invoke(*args)
    assert result.exit_code and variable in result.output


@pytest.mark.parametrize("fail_all", [False, True])
def test_monthly(monkeypatch, fail_all):
    failure = Mock(side_effect=RuntimeError("private"))
    monkeypatch.setattr(cli, "health", failure)
    visibility = Mock(side_effect=RuntimeError if fail_all else None)
    monkeypatch.setattr(cli, "visibility_cmd", visibility)
    if fail_all:
        monkeypatch.setattr(cli, "weekly", failure)
    result = invoke("monthly")
    assert result.exit_code == int(fail_all), result.output
    visibility.assert_called_once_with("demo", "codex", 42, timeout=120)
    report = Path("reports/demo/MONTHLY.md").read_text()
    assert "TIN_GSC_SERVICE_ACCOUNT" in report and "TIN_BING_API_KEY" in report
    assert "private" not in report
    assert report.count("Failed") == (6 if fail_all else 4)
    assert Path("reports/demo/WEEKLY_BRIEF.md").exists() != fail_all


BEDROCK = "https://bedrock-runtime.ap-south-1.amazonaws.com/model/global.amazon.ergo-1.0/converse"


@pytest.fixture
def monthly_checks(monkeypatch):
    def visibility(site, *args, **kwargs):
        store.save(
            site,
            "visibility",
            {
                "brand_share": 1,
                "results": [
                    {
                        "prompt": {"service": "property"},
                        "score": {"brand_mentioned": True},
                        "answer": "raw answer",
                    }
                ],
            },
        )

    monkeypatch.setattr(cli, "visibility_cmd", visibility)
    monkeypatch.setattr(cli, "health", Mock(side_effect=RuntimeError))
    monkeypatch.setattr(cli, "bing_cmd", lambda site: store.save(site, "bing", {"pages_clicks": 4}))
    monkeypatch.setattr(
        cli,
        "gsc",
        lambda site, fetch: store.save(
            site,
            "search-console",
            {
                "rows": [
                    {"Page": "/", "clicks": 5, "impressions": 20},
                    {"Query": "property", "clicks": 5, "impressions": 20},
                ],
            },
        ),
    )


@respx.mock
def test_summary_without_key(monthly_checks):
    result = invoke("monthly")
    assert result.exit_code == 0
    assert "no Bedrock key configured" in result.output
    assert not respx.calls
    assert store.latest("demo", "monthly-summary") is None


@respx.mock
def test_summary(monthly_checks, monkeypatch, tmp_path):
    token = tmp_path.name
    key_file = tmp_path / "token"
    key_file.write_text(token + "\n")
    monkeypatch.setenv("TIN_BEDROCK_API_KEY_FILE", str(key_file))
    store.save("demo", "site-health", {"findings": [{"check": "canonical"}]})
    store.save("demo", "bing", {"pages_clicks": 2})
    usage = {"inputTokens": 45, "outputTokens": 25}
    content = [
        {"reasoningContent": {"reasoningText": {"text": "private reasoning"}}},
        {"text": "# నెలవారీ"},
        {"text": "సారాంశం"},
    ]
    route = respx.post(BEDROCK).respond(
        json={
            "output": {"message": {"content": content}},
            "usage": usage,
        }
    )
    result = invoke("monthly", "--summary-language", "te")
    assert result.exit_code == 0, result.output
    assert route.call_count == 1
    request = route.calls[0].request
    assert request.headers["Authorization"] == f"Bearer {token}"
    assert request.extensions["timeout"]["read"] == 120
    body = json.loads(request.content)
    assert body["inferenceConfig"]["maxTokens"] == 8000
    assert "Telugu" in body["system"][0]["text"]
    assert "Rule 36" in body["system"][0]["text"]
    evidence = json.loads(body["messages"][0]["content"][0]["text"])
    assert evidence["previous"]["bing"]["pages_clicks"] == 2
    assert evidence["previous"]["site-health"]["findings"]["canonical"]["count"] == 1
    current = evidence["current"]
    assert current["site-health"] is None
    assert current["bing"]["pages_clicks"] == 4
    assert current["search-console"]["export_totals"]["pages"]["clicks"] == 5
    assert current["visibility"]["services"]["property"] == {"mentions": 1, "prompts": 1}
    assert "raw answer" not in str(body)
    saved = store.latest("demo", "monthly-summary")
    assert saved["usage"] == usage
    assert saved["summary"] == "# నెలవారీ\nసారాంశం"
    assert Path("reports/demo/MONTHLY_SUMMARY.md").read_text() == saved["summary"] + "\n"
    assert "private reasoning" not in str(saved)
    assert token not in str(saved) + result.output + str(body)


@respx.mock
def test_summary_http_error(monthly_checks, monkeypatch, tmp_path):
    monkeypatch.setenv("AWS_BEARER_TOKEN_BEDROCK", tmp_path.name)
    route = respx.post(BEDROCK).respond(403, text=tmp_path.name)
    result = invoke("monthly")
    assert result.exit_code == 0
    assert route.calls[0].request.headers["Authorization"] == f"Bearer {tmp_path.name}"
    report = Path("reports/demo/MONTHLY.md").read_text()
    assert "Failed (HTTPStatusError)" in report
    assert tmp_path.name not in result.output + report
    assert store.latest("demo", "monthly-summary") is None


@respx.mock
def test_google_visibility(monkeypatch):
    monkeypatch.setattr(search_console, "token", lambda: "dummy")
    Path("sites/demo.toml").write_text('name="Demo"\nurl="https://example.org"\nbrand_names=["GS Law Firm"]\n')
    base = "https://www.googleapis.com/webmasters/v3/sites/sc-domain%3Aexample.org"
    calls = respx.post(base + "/searchAnalytics/query")

    def response(request):
        import httpx

        body = json.loads(request.content)
        dims = body.get("dimensions", [])
        assert body["dataState"] == "all"
        if dims == ["query"]:
            assert "scope" not in body
            assert "GS[ .-]*Law[ .-]*Firm" in body["dimensionFilterGroups"][0]["filters"][0]["expression"]
            return httpx.Response(200, json={})
        ai = body.get("scope") == "generativeAi"
        if dims:
            assert dims == ["page"] and ai
        row = {"keys": ["https://example.org/"], "impressions": 2 if ai else 20, "clicks": 0}
        return httpx.Response(200, json={"rows": [row]})

    calls.mock(side_effect=response)
    result = invoke("google-visibility", "--days", "5", "--recent")
    assert result.exit_code == 0, result.output
    assert calls.call_count == 4
    md = Path("reports/demo/GOOGLE_VISIBILITY.md").read_text()
    assert "Web including AI | 20" in md and "Generative AI | 2" in md
    assert "No rows reported" in md and "preliminary" in md
    assert "dummy" not in md


@pytest.mark.parametrize(
    ("agent", "endpoint", "payload"),
    [
        (
            "openai",
            "https://api.openai.com/v1/responses",
            {"output": [{"content": [{"type": "output_text", "text": "Example",
             "annotations": [{"type": "url_citation", "url": "https://example.org/"}]}]}]},
        ),
        (
            "anthropic",
            "https://api.anthropic.com/v1/messages",
            {"content": [{"type": "text", "text": "Example",
             "citations": [{"url": "https://example.org/"}]}]},
        ),
    ],
)
@respx.mock
def test_citation_without_inline_link(monkeypatch, agent, endpoint, payload):
    from tin_local import agents

    monkeypatch.setenv(f"{agent.upper()}_API_KEY", "dummy")
    respx.post(endpoint).respond(json=payload)
    answer = agents.ask("public example", agent=agent, web_search=True)
    assert answer.cited_urls == ["https://example.org/"]
