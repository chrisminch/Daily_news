import hashlib
import os
import re
import shutil
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from .covers import select_cover
from .music import approved_track
from .render import DEFAULT_DURATION, build, select_body_photos


def connect():
    path = Path(os.getenv("STUDIO_DB", "state/studio.sqlite3"))
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=30)
    db.row_factory = sqlite3.Row
    db.execute("""CREATE TABLE IF NOT EXISTS runs (
        id TEXT PRIMARY KEY, channel TEXT, started TEXT, status TEXT, detail TEXT
    )""")
    db.execute("""CREATE TABLE IF NOT EXISTS usage (
        id INTEGER PRIMARY KEY, logged_at TEXT, model TEXT, input_tokens INTEGER,
        output_tokens INTEGER, estimated_usd REAL
    )""")
    db.commit()
    return db


def usage(model, input_tokens, output_tokens):
    input_price = os.getenv("OPENAI_INPUT_PER_MILLION")
    output_price = os.getenv("OPENAI_OUTPUT_PER_MILLION")
    cost = ((input_tokens * float(input_price) + output_tokens * float(output_price)) / 1e6
            if input_price and output_price else None)
    with closing(connect()) as db, db:
        db.execute("INSERT INTO usage VALUES (NULL,?,?,?,?,?)",
                   (datetime.now(UTC).isoformat(), model, input_tokens, output_tokens, cost))


def public_text(story):
    text = " ".join((story.title, story.detail, story.action, story.description, *story.hashtags, story.outlook))
    text += " " + " ".join(f"{card.headline} {card.body}" for card in story.cards)
    if re.search(r"\b(?:sk-[\w-]{12,}|gh[pousr]_[\w]{12,}|github_pat_[\w]+|AKIA[A-Z0-9]{16})\b"
                 r"|[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}|\b01[016789][ -]?\d{3,4}[ -]?\d{4}\b", text):
        raise ValueError("게시 문구에서 비밀정보 또는 개인정보 패턴이 발견됐습니다.")
    for name, value in os.environ.items():
        if name.endswith(("_API_KEY", "_TOKEN", "_SECRET")) and len(value) >= 8 and value in text:
            raise ValueError("게시 문구에 환경 변수 값이 포함되어 있습니다.")


def produce(news, story, duration=DEFAULT_DURATION, theme=None, music="original"):
    public_text(story)
    base = Path(os.getenv("STUDIO_OUTPUT", "output")).resolve()
    base.mkdir(parents=True, exist_ok=True)
    identity = str(news.url)
    cover = select_cover(news)
    photos = None
    if news.edition:
        identity += f"|{news.edition}|{news.published.date()}"
    if news.sample:
        identity += story.model_dump_json() + str((duration, theme, music))
        if music == "original":
            track = approved_track(news.channel)
            identity += str(track[1]) if track else "channel-score-v1"
        if cover:
            identity += cover.asset.model_dump_json()
        photos = select_body_photos(news, story, duration)
        for scene, photo in sorted(photos.items()):
            identity += f"|{scene}|{photo.asset.model_dump_json()}"
    key = hashlib.sha256(identity.encode()).hexdigest()[:24]
    destination = base / key
    with closing(connect()) as db:
        with db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute("SELECT status FROM runs WHERE id=?", (key,)).fetchone()
            if existing and existing["status"] in ("ready", "approved", "rejected"):
                return key, "duplicate"
            if existing and existing["status"] == "running":
                return key, "running"
            db.execute("INSERT OR REPLACE INTO runs VALUES (?,?,?,?,?)",
                       (key, news.channel, datetime.now(UTC).isoformat(), "running", news.title))
        try:
            with TemporaryDirectory(dir=base) as tmp:
                stage = Path(tmp) / "bundle"
                stage.mkdir()
                build(news, story, stage, duration, theme, music, cover, photos=photos)
                if destination.exists():
                    shutil.rmtree(destination)
                stage.replace(destination)
            with db:
                db.execute("UPDATE runs SET status='ready' WHERE id=?", (key,))
        except Exception as error:
            with db:
                db.execute("UPDATE runs SET status='error', detail=? WHERE id=?",
                           (type(error).__name__, key))
            raise
    return key, "ready"
