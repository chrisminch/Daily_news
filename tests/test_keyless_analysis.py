import json

import httpx

from studio import cli, llm
from studio.models import Channel
from studio.samples import sample


def test_live_ai_without_keys_uses_verified_source(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("OLLAMA_MODEL", raising=False)
    monkeypatch.delenv("STUDIO_ANALYSIS", raising=False)
    monkeypatch.setenv("STUDIO_DB", str(tmp_path / "runs.sqlite3"))
    monkeypatch.setenv("STUDIO_DIAGNOSTICS", str(tmp_path))
    news, _ = sample(Channel.ai)
    news = news.model_copy(update={"sample": False})
    monkeypatch.setattr(cli, "collect", lambda channel: ([news], []))
    drafts = []

    def produce(item, story, duration):
        drafts.append(story)
        return "test-id", "ready"

    monkeypatch.setattr(cli, "produce", produce)
    assert cli.run_live(Channel.ai) == "collected"
    assert drafts[0].title == news.title
    assert "한국시간" in drafts[0].description
    assert "SourceProvider" in next(tmp_path.glob("*.jsonl")).read_text()


def test_ollama_uses_local_json_schema(monkeypatch):
    news, story = sample(Channel.ai)
    client_class = httpx.Client

    def handler(request):
        assert str(request.url) == "http://127.0.0.1:11434/api/chat"
        payload = json.loads(request.content)
        assert payload["model"] == "installed-model"
        assert payload["stream"] is False
        assert "title" in payload["format"]["properties"]
        return httpx.Response(200, json={"done": True, "message": {"content": story.model_dump_json()}})

    monkeypatch.setattr(llm.httpx, "Client", lambda **kwargs: client_class(
        transport=httpx.MockTransport(handler), **kwargs))
    monkeypatch.setenv("STUDIO_ANALYSIS", "auto")
    monkeypatch.setenv("OLLAMA_MODEL", "installed-model")
    assert llm.select_provider().analyze(news) == story
