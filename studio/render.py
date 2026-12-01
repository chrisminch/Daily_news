import json
import os
import shutil
import subprocess
import wave
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps
from zoneinfo import ZoneInfo

from .covers import select_cover
from .music import CUES, approved_track, synthesize
from .models import LABELS, News, Story

THEMES = {
    "ai": ("#09182d", "#7abaff", "#f0f6ff"),
    "market": ("#171510", "#f5c66c", "#fff8e8"),
}


def font_path():
    if path := os.getenv("STUDIO_FONT"):
        return path
    path = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"
    if Path(path).is_file():
        return path
    raise RuntimeError("STUDIO_FONT에 상업적으로 사용할 수 있는 한글 폰트 경로를 지정하세요.")


def text_block(draw, message, y, width, height, size, color):
    for pixels in range(size, 29, -3):
        font = ImageFont.truetype(font_path(), pixels)
        rows = []
        for paragraph in message.splitlines():
            line = ""
            for char in paragraph:
                if line and font.getlength(line + char) > width:
                    rows.append(line.rstrip())
                    line = ""
                line += char if line or not char.isspace() else ""
            rows.append(line)
        step = int(pixels * 1.36)
        if len(rows) * step <= height:
            for index, row in enumerate(rows):
                draw.text((96, y + index * step), row, fill=color, font=font)
            return
    raise ValueError("카드 문구를 줄여 주세요.")


def render_cards(news, story, destination, theme=None, cover=None):
    background, accent, foreground = THEMES[theme or news.channel]
    for index, message in enumerate((story.title, story.detail, story.action), 1):
        image = Image.new("RGB", (1080, 1920), background)
        draw = ImageDraw.Draw(image)
        draw.rounded_rectangle((96, 260, 244, 273), radius=6, fill=accent)
        label = LABELS[news.channel] + (" · 샘플" if news.sample else "")
        text_block(draw, label, 305, 800, 110, 44, accent)
        if index == 1 and cover:
            photo = ImageOps.fit(cover.image, (1080, 950), Image.Resampling.LANCZOS)
            image.paste(photo, (0, 350), photo)
            tint = Image.new("RGB", (1080, 425), background)
            mask = Image.linear_gradient("L").resize(tint.size)
            image.paste(tint, (0, 875), mask)
            text_block(draw, message, 1120, 780, 285, 76, foreground)
        else:
            text_block(draw, message, 510, 780, 665 if not news.chart or index != 2 else 515,
                       100 if index == 1 else 76, foreground)
        if news.chart and index == 2 and len(news.chart) > 1:
            lo, hi = min(news.chart), max(news.chart)
            points = [(100 + i * 760 / (len(news.chart) - 1),
                       1300 - 210 * (v - lo) / (hi - lo or 1))
                      for i, v in enumerate(news.chart)]
            if news.chart_labels:
                draw.line((100, 1305, 860, 1305), fill=accent, width=2)
                for (x, y), label in zip(points, news.chart_labels):
                    draw.ellipse((x - 6, y - 6, x + 6, y + 6), fill=accent)
                    draw.text((x, 1325), label, font=ImageFont.truetype(font_path(), 28),
                              fill=foreground, anchor="mt")
            draw.line(points, fill=accent, width=8)
        footer = "출처 · " + news.publisher if index == 3 else ("핵심 소식" if index == 1 else "주요 정보")
        text_block(draw, footer, 1450, 780, 112, 38, accent)
        image.save(destination / f"scene_{index:02}.png")


def timestamp(seconds):
    return f"00:00:{seconds:02},000"


DEFAULT_DURATION = 25
SCENE_BOUNDS = {
    10: (0, 3, 7, 10),
    15: (0, 5, 10, 15),
    25: (0, 7, 17, 25),
    30: (0, 9, 21, 30),
}
_AUTO_COVER = object()


def build(news: News, story: Story, destination: Path, duration=DEFAULT_DURATION, theme=None, music="original",
          cover=_AUTO_COVER):
    if duration not in SCENE_BOUNDS or music not in ("original", "silent"):
        raise ValueError("지원하지 않는 길이 또는 음원입니다.")
    bounds = SCENE_BOUNDS[duration]
    if cover is _AUTO_COVER:
        cover = select_cover(news)
    render_cards(news, story, destination, theme, cover)
    shutil.copyfile(destination / "scene_01.png", destination / "thumbnail.png")
    lines = (story.title, story.detail, story.action)
    (destination / "subtitles.srt").write_text(
        "\n".join(f"{i+1}\n{timestamp(bounds[i])} --> {timestamp(bounds[i+1])}\n{line}\n"
                  for i, line in enumerate(lines)), encoding="utf-8")
    audio = destination / "background.wav"
    track = approved_track(news.channel) if music == "original" else None
    if track:
        path, rights = track
        with wave.open(str(path), "rb") as src:
            count = duration * src.getframerate()
            if src.getnframes() < count:
                raise ValueError("외부 음원의 길이가 영상보다 짧습니다.")
            with wave.open(str(audio), "wb") as dest:
                dest.setparams(src.getparams())
                dest.writeframes(src.readframes(count))
        music_credit = rights["credit"] + " · " + rights["license_url"]
    else:
        synthesize(audio, duration, news.channel, music == "silent")
        music_credit = "무음" if music == "silent" else "자체 제작 · " + CUES[news.channel][0]
        rights = {"credit": music_credit}
    args = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-filter_complex_threads", "1"]
    filters = []
    for i in range(3):
        frames = (bounds[i+1] - bounds[i]) * 30
        args += ["-i", str(destination / f"scene_{i+1:02}.png")]
        motion = ("z='1.0+on*0.00017':x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2'",
                  "z=1.035:x='(iw-iw/zoom)*on/" + str(frames) + "':y='(ih-ih/zoom)/2'",
                  "z=1:x=0:y=0")[i]
        filters.append(f"[{i}:v]zoompan={motion}:d={frames}:s=1080x1920:fps=30,"
                       f"format=yuv420p,setsar=1,fade=in:s=0:n=7,fade=out:s={frames-7}:n=7[v{i}]")
    filters.append("[v0][v1][v2]concat=n=3:v=1:a=0[v]")
    args += ["-i", str(audio), "-filter_complex", ";".join(filters), "-map", "[v]", "-map", "3:a",
             "-c:v", "libx264", "-threads", "2", "-preset", "veryfast", "-crf", "20",
             "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart", str(destination / "video.mp4")]
    if track:
        args[-1:-1] = ["-af", f"highpass=f=90,loudnorm=I=-22:TP=-2:LRA=9,afade=t=out:st={duration-.5}:d=0.5", "-ar", "48000"]
    try:
        subprocess.run(args, check=True, capture_output=True, text=True, timeout=240)
    finally:
        audio.unlink(missing_ok=True)
    credit = "Pillow 자체 제작 카드 · " + music_credit
    if cover:
        asset = cover.asset
        credit += (f"\n사진: {asset.rights_holder} · {asset.source_url} "
                   f"({asset.license} · {asset.license_url}, 크기 조정, 자르기 및 카드에 배치)")
    (destination / "caption.txt").write_text(
        f"{story.title}\n\n{story.description}\n\n{' '.join(story.hashtags)}\n\n"
        f"출처: {news.publisher} {news.url}\n크레딧: {credit}\n", encoding="utf-8")
    if news.edition:
        groups = (
            ("언론 보도", "media"),
            ("기업 공시", "official"),
            ("증권사 리서치", "research"),
        )
        links = ""
        for heading, kind in groups:
            rows = [f"- [{ref.publisher} ({ref.published.astimezone(ZoneInfo('Asia/Seoul')):%Y-%m-%d})]({ref.url})"
                    for ref in news.references if ref.kind == kind]
            if rows:
                links += f"\n## {heading}\n\n" + "\n".join(rows) + "\n"
        block = f"\n## 전망\n\n{story.outlook}\n" if story.outlook else ""
        (destination / "blog.md").write_text(
            f"# {story.title}\n\n## 확인된 수치\n\n{story.description}\n"
            f"{block}\n## 데이터 출처\n\n[{news.publisher}]({news.url})\n{links}", encoding="utf-8")
    (destination / "sources.json").write_text(
        json.dumps([news.model_dump(mode="json")], ensure_ascii=False, indent=2), encoding="utf-8")
    (destination / "licenses.json").write_text(
        json.dumps({"visuals": "cover_photo" if cover else "original", "audio": "licensed" if track else music, "audio_details": rights,
                    "external_media": [cover.asset.model_dump(mode="json")] if cover else []},
                   ensure_ascii=False, indent=2), encoding="utf-8")
    (destination / "report.md").write_text(
        f"# {story.title}\n\n- 채널: {LABELS[news.channel]}\n- 재생 시간: {duration}초\n"
        f"- 샘플: {news.sample}\n- 출처: {news.url}\n", encoding="utf-8")
