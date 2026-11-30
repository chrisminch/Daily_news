import hashlib
import json
import wave

import pytest

from studio.music import approved_track, synthesize


def test_channel_music_and_silence(tmp_path):
    tracks = set()
    for channel in ("ai", "market", "running", "camping", "travel"):
        path = tmp_path / "test.wav"
        synthesize(path, 1, channel, False)
        with wave.open(str(path)) as wav:
            assert wav.getnchannels() == 2
            frames = wav.readframes(wav.getframerate())
            assert any(frames)
            tracks.add(frames)
    assert len(tracks) == 5
    synthesize(path, 1, "travel", True)
    with wave.open(str(path)) as wav:
        assert not any(wav.readframes(wav.getnframes()))


def test_external_music_requires_matching_approval(tmp_path, monkeypatch):
    manifest = tmp_path / "tracks.json"
    monkeypatch.setenv("STUDIO_MUSIC_MANIFEST", str(manifest))
    path = tmp_path / "test.wav"
    synthesize(path, 1, "market", False)
    entry = dict(file=path.name, sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                 credit="Fixture", license_url="https://example.com/terms", commercial_use=True,
                 video_sync=False)
    manifest.write_text(json.dumps({"market": entry}))
    with pytest.raises(ValueError):
        approved_track("market")
    entry["video_sync"] = True
    manifest.write_text(json.dumps({"market": entry}))
    assert approved_track("market")[0] == path
    assert approved_track("travel") is None
    path.write_bytes(b"changed")
    with pytest.raises(ValueError):
        approved_track("market")
