import io
import json
import os

from PIL import Image

from studio.models import Channel
from studio.samples import sample
from studio.web import app


def test_dashboard_cover_registration(tmp_path, monkeypatch):
    monkeypatch.setenv("STUDIO_DB", str(tmp_path / "runs.sqlite3"))
    monkeypatch.setenv("STUDIO_OUTPUT", str(tmp_path / "out"))
    client = app.test_client()
    news, story = sample(Channel.ai)
    response = client.get("/")
    assert response.status_code == 200
    assert b'action="/covers"' in response.data
    buf = io.BytesIO()
    Image.new("RGB", (200, 150), "#fc4535").save(buf, "PNG")
    data = dict(article_url=str(news.url), channel="ai", role="person",
                source_url="https://example.com/photo", rights_holder="Fixture",
                license="CC BY", license_url="https://creativecommons.org/licenses/by/4.0/",
                commercial_use="on", relevant="on", edits_allowed="on")
    def submit(payload):
        return client.post("/covers", data={**data, "photo": (io.BytesIO(payload), "photo.png")})
    assert submit(buf.getvalue()).status_code == 400
    data["additional_rights_cleared"] = "on"
    assert submit(b"invalid").status_code == 400
    make = dict(channel="ai", intent="sample", title=story.title, detail=story.detail,
                action=story.action, theme="ai", duration="10", music="silent")
    if os.getenv("STUDIO_MEDIA_TEST"):
        assert client.post("/", data=make).status_code == 303
    response = submit(buf.getvalue())
    assert response.status_code == 303
    assert "사진을 등록했습니다." in client.get(response.location).get_data(as_text=True)
    if os.getenv("STUDIO_MEDIA_TEST"):
        assert client.post("/", data=make).status_code == 303
        outputs = list((tmp_path / "out").glob("*/licenses.json"))
        assert len(outputs) == 2
        assert any(json.loads(p.read_text(encoding="utf-8"))["external_media"] for p in outputs)
