import json
import shutil
import subprocess
from datetime import UTC, datetime

import httpx
import pytest

from studio import collect, state
from studio.licenses import MediaLicenseValidator
from studio.models import Channel, MediaAsset
from studio.samples import sample


def test_licenses_fail_closed():
    asset = MediaAsset(source_url="https://example.com/photo.jpg", rights_holder="Owner",
                       license_url="https://creativecommons.org/licenses/by/4.0/",
                       checked_at=datetime.now(UTC), kind="image", license="CC BY", sha256="a"*64)
    with pytest.raises(ValueError):
        MediaLicenseValidator().approve(asset)
    MediaLicenseValidator().approve(asset.model_copy(update={
        "commercial_use": True, "edits_allowed": True, "additional_rights_cleared": True,
    }))


def test_source_failure_is_not_empty(monkeypatch):
    def fail(url):
        raise httpx.ConnectError("offline")
    monkeypatch.setattr(collect, "get", fail)
    with pytest.raises(collect.SourceUnavailable):
        collect.collect(Channel.ai)


def test_duplicate_and_privacy(tmp_path, monkeypatch):
    monkeypatch.setenv("STUDIO_DB", str(tmp_path / "db.sqlite"))
    monkeypatch.setenv("STUDIO_OUTPUT", str(tmp_path / "output"))
    monkeypatch.setattr(state, "build", lambda *args, **kwargs: None)
    news, story = sample(Channel.ai)
    key, status = state.produce(news, story)
    assert status == "ready"
    assert state.produce(news, story) == (key, "duplicate")
    with pytest.raises(ValueError):
        state.produce(news, story.model_copy(update={"description": "private@example.com"}))


@pytest.mark.parametrize("channel", list(Channel))
def test_mp4(channel, tmp_path):
    import os
    from pathlib import Path
    if not os.getenv("STUDIO_MEDIA_TEST"):
        pytest.skip("Set STUDIO_MEDIA_TEST=1 to encode and probe MP4")
    assert shutil.which("ffprobe")
    monkeypatch_output = os.getenv("STUDIO_TEST_OUTPUT")
    if monkeypatch_output:
        tmp_path = Path(monkeypatch_output) / channel
        tmp_path.mkdir(parents=True, exist_ok=True)
    state.build(*sample(channel), tmp_path)
    probe = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format",
                            "-of", "json", str(tmp_path / "video.mp4")],
                           check=True, capture_output=True, text=True)
    metadata = json.loads(probe.stdout)
    video, audio = metadata["streams"]
    assert (video["width"], video["height"], video["r_frame_rate"]) == (1080, 1920, "30/1")
    assert (video["codec_name"], audio["codec_name"]) == ("h264", "aac")
    assert float(metadata["format"]["duration"]) == pytest.approx(25, abs=0.05)
    assert {file.name for file in tmp_path.iterdir()} == {
        "video.mp4", "thumbnail.png", "scene_01.png", "scene_02.png", "scene_03.png",
        "caption.txt", "subtitles.srt", "sources.json", "licenses.json", "report.md",
    }
