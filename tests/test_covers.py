import hashlib
import json
import os
import subprocess
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from studio.covers import select_cover
from studio.models import Channel
from studio.render import build
from studio.samples import sample


class CoverTests(unittest.TestCase):
    def test_cover_selection_and_fallback(self):
        news, _ = sample(Channel.ai)
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            manifest = directory / "covers.json"
            Image.new("RGB", (400, 240), "red").save(directory / "cover.png")
            asset = {
                "source_url": "https://example.com/photo.png",
                "rights_holder": "Test Photographer",
                "license_url": "https://creativecommons.org/licenses/by/4.0/",
                "checked_at": datetime.now(UTC).isoformat(),
                "kind": "image",
                "license": "CC BY",
                "commercial_use": True,
                "edits_allowed": True,
                "additional_rights_cleared": True,
                "sha256": hashlib.sha256((directory / "cover.png").read_bytes()).hexdigest(),
            }
            article = {"article_url": str(news.url), "role": "article", "file": "cover.png", "asset": asset}
            person = {**article, "role": "person"}
            with patch.dict(os.environ, {"STUDIO_COVERS": str(manifest)}):
                manifest.write_text(json.dumps([article, person]), encoding="utf-8")
                self.assertEqual(select_cover(news).role, "person")
                other, _ = sample(Channel.market)
                self.assertIsNone(select_cover(other))
                unapproved = {**person, "asset": {**asset, "additional_rights_cleared": False}}
                manifest.write_text(json.dumps([article, unapproved]), encoding="utf-8")
                self.assertEqual(select_cover(news).role, "article")
                (directory / "cover.png").write_bytes(b"tampered")
                self.assertIsNone(select_cover(news))

    @unittest.skipUnless(os.getenv("STUDIO_MEDIA_TEST"), "Requires FFmpeg and a Korean font")
    def test_cover_in_video_thumbnail_and_credits(self):
        news, story = sample(Channel.ai)
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            photo = directory / "photo.png"
            Image.new("RGB", (320, 200), (226, 22, 48)).save(photo)
            asset = {
                "source_url": "https://example.com/photo.png",
                "rights_holder": "Test Photographer",
                "license_url": "https://creativecommons.org/licenses/by/4.0/",
                "checked_at": datetime.now(UTC).isoformat(),
                "kind": "image",
                "license": "CC BY",
                "commercial_use": True,
                "edits_allowed": True,
                "additional_rights_cleared": True,
                "sha256": hashlib.sha256(photo.read_bytes()).hexdigest(),
            }
            manifest = directory / "covers.json"
            entry = {"article_url": str(news.url), "role": "person", "file": photo.name, "asset": asset}
            manifest.write_text(json.dumps([entry, {**entry, "scene": 3}]), encoding="utf-8")
            with patch.dict(os.environ, {"STUDIO_COVERS": str(manifest)}):
                build(news, story, directory)
            with Image.open(directory / "thumbnail.png") as image:
                self.assertEqual(image.getpixel((480, 750)), (226, 22, 48))
            self.assertEqual((directory / "thumbnail.png").read_bytes(),
                             (directory / "scene_01.png").read_bytes())
            self.assertIn("Test Photographer", (directory / "caption.txt").read_text(encoding="utf-8"))
            licenses = json.loads((directory / "licenses.json").read_text(encoding="utf-8"))
            self.assertEqual([item["scene"] for item in licenses["external_media"]], [1, 3])
            self.assertTrue(all(item["edited"] for item in licenses["external_media"]))
            with Image.open(directory / "scene_03.png") as image:
                self.assertEqual(image.getpixel((480, 750)), (226, 22, 48))
            frame = subprocess.run(["ffmpeg", "-v", "error", "-ss", "1", "-i", str(directory / "video.mp4"),
                                    "-vf", "crop=2:2:480:750", "-frames:v", "1",
                                    "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                                   capture_output=True, check=True).stdout
            self.assertGreater(frame[0], 180)
            self.assertLess(frame[1], 60)
