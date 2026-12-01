from datetime import UTC, datetime
import json

import httpx

from studio import cli, collect
from studio.diagnostics import run_log
from studio.models import Channel


def test_http_status_retry_without_logging_credentials(tmp_path, monkeypatch):
    monkeypatch.setenv("STUDIO_DIAGNOSTICS", str(tmp_path))
    statuses = iter([429, 200])
    pauses = []

    def get(url, **kwargs):
        request = httpx.Request("GET", url, params=kwargs["params"])
        return httpx.Response(next(statuses), request=request, content=b"fixture response")

    monkeypatch.setattr(collect.httpx, "get", get)
    monkeypatch.setattr(collect.time, "sleep", pauses.append)
    with run_log("test") as path:
        assert collect.get("https://example.com/quotes", params={"api_key": "fixture-secret"}) == b"fixture response"
    data = path.read_text()
    events = [json.loads(line) for line in data.splitlines()]
    assert [event["status"] for event in events] == [429, 200]
    assert [event["retry_in_seconds"] for event in events] == [1, 0]
    assert pauses == [1]
    assert "fixture-secret" not in data and "fixture response" not in data


def test_diagnose_distinguishes_no_items_and_collection_failure(tmp_path, monkeypatch):
    monkeypatch.setenv("STUDIO_DIAGNOSTICS", str(tmp_path))
    monkeypatch.setenv("STUDIO_DB", str(tmp_path / "test.sqlite3"))
    monkeypatch.setattr(cli, "collect", lambda channel: ([], []))
    assert cli.run_live(Channel.ai, diagnose=True) == "no_new_information"

    def fail(channel):
        raise collect.SourceUnavailable("fixture unavailable")

    monkeypatch.setattr(cli, "collect", fail)
    assert cli.run_live(Channel.ai, diagnose=True) == "collection_error"
    reports = [[json.loads(line) for line in path.read_text().splitlines()] for path in tmp_path.glob("*.jsonl")]
    assert any(row["event"] == "run_error" and row["stage"] == "collection"
               for report in reports for row in report)
    assert all(row["event"] != "openai_request" for report in reports for row in report)


def test_github_releases_reports_raw_and_accepted_counts(tmp_path, monkeypatch):
    monkeypatch.setenv("STUDIO_DIAGNOSTICS", str(tmp_path))
    payload = [{
        "html_url": "https://github.com/modelcontextprotocol/python-sdk/releases/tag/v1",
        "name": "v1", "draft": draft, "published_at": "2026-12-01T06:00:00Z",
        "body": "A release note with sufficient content for the analysis stage.",
    } for draft in (False, True)]
    monkeypatch.setattr(collect, "get", lambda url: json.dumps(payload).encode())
    with run_log("github") as path:
        items, errors = collect.collect(Channel.ai, datetime(2026, 12, 1, 7, tzinfo=UTC),
                                        feeds=(collect.FEEDS[-2],))
    assert len(items) == 1 and not errors
    result = next(row for row in map(json.loads, path.read_text().splitlines()) if row["event"] == "feed_result")
    assert (result["received"], result["accepted"]) == (2, 1)
