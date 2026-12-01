import hashlib
import logging
import os
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path, PurePath
from typing import Literal

from PIL import Image, ImageOps
from pydantic import BaseModel, Field, HttpUrl, TypeAdapter

from .licenses import MediaLicenseValidator
from .models import MediaAsset, News

MAX_IMAGE_BYTES = 12 * 1024 * 1024


class CoverApproval(BaseModel):
    article_url: HttpUrl
    role: Literal["person", "article"]
    asset: MediaAsset


class CoverEntry(CoverApproval):
    file: str = Field(min_length=1)
    scene: int = Field(1, ge=1, le=9)


@dataclass(frozen=True)
class Cover:
    asset: MediaAsset
    role: str
    image: Image.Image


def load_cover(entry: CoverEntry, directory: Path) -> Cover:
    if PurePath(entry.file).name != entry.file or entry.file in (".", ".."):
        raise ValueError("사진은 커버 목록과 같은 디렉터리에 두어야 합니다.")
    path = (directory / entry.file).resolve()
    if path.parent != directory.resolve() or not path.is_file():
        raise ValueError("커버 사진 파일을 확인할 수 없습니다.")
    with path.open("rb") as file:
        data = file.read(MAX_IMAGE_BYTES + 1)
    return decode_cover(entry.asset, entry.role, data)


def decode_cover(asset, role, data):
    MediaLicenseValidator().approve(asset)
    if asset.kind != "image" or asset.source_url.query or asset.license_url.query:
        raise ValueError("커버에는 확인된 이미지와 공개용 출처 URL이 필요합니다.")
    if len(data) > MAX_IMAGE_BYTES or hashlib.sha256(data).hexdigest() != asset.sha256:
        raise ValueError("커버 파일 크기 또는 검토한 파일의 해시가 일치하지 않습니다.")
    with Image.open(BytesIO(data), formats=["JPEG", "PNG", "WEBP"]) as source:
        if source.width * source.height > 24_000_000 or getattr(source, "is_animated", False):
            raise ValueError("커버에는 2400만 픽셀 이하의 정지 사진을 사용하세요.")
        image = ImageOps.exif_transpose(source).convert("RGBA")
    return Cover(asset.model_copy(update={"edited": True}), role, image)


def library_path():
    return Path(os.getenv("STUDIO_DB", "state/studio.sqlite3")).with_suffix(".covers.sqlite3")


def open_library():
    path = library_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=30)
    db.execute("""CREATE TABLE IF NOT EXISTS covers (
        url TEXT, role TEXT, metadata TEXT NOT NULL, photo BLOB NOT NULL, PRIMARY KEY(url, role)
    )""")
    return db


def register_cover(entry: CoverApproval, data: bytes):
    decode_cover(entry.asset, entry.role, data)
    with closing(open_library()) as db, db:
        db.execute("INSERT OR REPLACE INTO covers VALUES (?,?,?,?)",
                   (str(entry.article_url), entry.role, entry.asset.model_dump_json(), data))


def manifest_entries(news):
    manifest = os.getenv("STUDIO_COVERS")
    if not manifest:
        return []
    path = Path(manifest)
    try:
        entries = TypeAdapter(list[CoverEntry]).validate_json(path.read_bytes())
    except (OSError, ValueError):
        logging.warning("승인 커버 목록을 읽을 수 없어 텍스트 카드로 계속합니다.")
        return []
    return [(entry, path.parent) for entry in entries if entry.article_url == news.url]


def select_cover(news: News) -> Cover | None:
    entries = manifest_entries(news)
    path = library_path()
    for role in ("person", "article"):
        if path.is_file():
            with closing(open_library()) as db:
                row = db.execute("SELECT metadata, photo FROM covers WHERE url=? AND role=?",
                                 (str(news.url), role)).fetchone()
            if row:
                try:
                    return decode_cover(MediaAsset.model_validate_json(row[0]), role, row[1])
                except (ValueError, OSError, Image.DecompressionBombError):
                    logging.warning("등록한 사진의 검증에 실패했습니다.")
        for entry, directory in entries:
            if entry.scene != 1 or entry.role != role:
                continue
            try:
                return load_cover(entry, directory)
            except (OSError, ValueError, Image.DecompressionBombError) as error:
                logging.warning("승인 커버를 건너뜁니다 (%s).", type(error).__name__)
    return None


def select_scene_photos(news: News, scenes: set[int]) -> dict[int, Cover]:
    if not scenes:
        return {}
    photos = {}
    for entry, directory in manifest_entries(news):
        if entry.scene not in scenes or entry.scene in photos:
            continue
        try:
            photos[entry.scene] = load_cover(entry, directory)
        except (OSError, ValueError, Image.DecompressionBombError) as error:
            logging.warning("본문 사진을 건너뜁니다 (%s).", type(error).__name__)
    return photos
