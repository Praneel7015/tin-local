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
    assert report.count("Failed") == (5 if fail_all else 3)
    assert Path("reports/demo/WEEKLY_BRIEF.md").exists() != fail_all
