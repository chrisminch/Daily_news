import json
import os
import shutil
import subprocess
import wave
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps
from zoneinfo import ZoneInfo

from .covers import select_cover, select_scene_photos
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


def render_cards(news, story, destination, theme=None, cover=None, *, expanded=False, photos=None):
    background, accent, foreground = THEMES[theme or news.channel]
    cards = story.cards if expanded else []
    photos = photos or {}
    messages = [story.title, *(card.headline for card in cards)] if cards else [
        story.title, story.detail, story.action]
    for index, message in enumerate(messages, 1):
        card = cards[index-2] if cards and index > 1 else None
        chart = card.show_chart if card else index == 2
        image = Image.new("RGB", (1080, 1920), background)
        draw = ImageDraw.Draw(image)
        draw.rounded_rectangle((96, 260, 244, 273), radius=6, fill=accent)
        label = LABELS[news.channel] + (" · 샘플" if news.sample else "")
        text_block(draw, label, 305, 800, 110, 44, accent)
        selected_photo = cover if index == 1 else photos.get(index)
        if selected_photo:
            photo = ImageOps.fit(selected_photo.image, (1080, 950), Image.Resampling.LANCZOS)
            image.paste(photo, (0, 400), photo)
            tint = Image.new("RGB", (1080, 475), background)
            mask = Image.linear_gradient("L").resize(tint.size)
            if index > 1:
                mask = mask.point([round(255 * (level / 255) ** 0.55) for level in range(256)])
            image.paste(tint, (0, 875), mask)
            if card:
                text_block(draw, message, 1000, 810, 125, 52, accent)
                lead, _, supporting = card.body.partition("\n")
                text_block(draw, lead, 1125, 800, 150, 69, foreground)
                text_block(draw, supporting, 1325, 800, 113, 43, foreground)
            else:
                text_block(draw, message, 1120, 780, 285, 76, foreground)
            if index > 1:
                draw.rounded_rectangle((80, 420, 245, 477), radius=8, fill=background)
                text_block(draw, "자료 사진", 422, 800, 55, 30, foreground)
        elif card:
            text_block(draw, message, 485, 810, 195, 70, accent)
            if chart:
                text_block(draw, card.body, 680, 800, 245, 54, foreground)
            else:
                lead, _, supporting = card.body.partition("\n")
                text_block(draw, lead, 725, 800, 210, 70, foreground)
                text_block(draw, supporting, 1000, 800, 355, 53, foreground)
        else:
            text_block(draw, message, 510, 780, 665 if not news.chart or index != 2 else 515,
                       100 if index == 1 else 76, foreground)
        if chart and len(news.chart) > 1:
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
            if card and len(points) <= 5:
                value_font = ImageFont.truetype(font_path(), 36)
                for (x, y), value in zip(points, news.chart):
                    draw.text((x, y - 32), f"{value:,.2f}", font=value_font, fill=foreground,
                              anchor="ms", stroke_width=3, stroke_fill=background)
        if index == len(messages):
            text_block(draw, "출처 · " + news.publisher, 1450, 780, 112, 38, accent)
        elif not cards:
            text_block(draw, "핵심 소식" if index == 1 else "주요 정보", 1450, 780, 112, 38, accent)
        image.save(destination / f"scene_{index:02}.png")


def timestamp(frame):
    seconds, milliseconds = divmod(round(frame * 1000 / FPS), 1000)
    return f"00:00:{seconds:02},{milliseconds:03}"


FPS = 30
DEFAULT_DURATION = 25
BRIEFING_CARD_FRAMES = 84  # 2.8 seconds at 30 fps
SCENE_BOUNDS = {
    10: (0, 3, 7, 10),
    15: (0, 5, 10, 15),
    25: (0, 7, 17, 25),
    30: (0, 9, 21, 30),
}
_AUTO_COVER = object()


def select_body_photos(news, story, duration):
    if story.cards and duration >= 25:
        scenes = {index for index, card in enumerate(story.cards, 2) if not card.show_chart}
    else:
        scenes = {3} if news.chart else {2, 3}
    return select_scene_photos(news, scenes)


def build(news: News, story: Story, destination: Path, duration=DEFAULT_DURATION, theme=None, music="original",
          cover=_AUTO_COVER, *, photos=None):
    if duration not in SCENE_BOUNDS or music not in ("original", "silent"):
        raise ValueError("지원하지 않는 길이 또는 음원입니다.")
    expanded = bool(story.cards) and duration >= 25
    if expanded:
        scene_count = len(story.cards) + 1
        if duration == DEFAULT_DURATION and scene_count == 9:
            bounds = tuple(i * BRIEFING_CARD_FRAMES for i in range(scene_count + 1))
        else:
            bounds = tuple(round(i * duration * FPS / scene_count) for i in range(scene_count + 1))
        lines = [story.title, *(f"{card.headline}\n{card.body}" for card in story.cards)]
    else:
        bounds = tuple(int(seconds * FPS) for seconds in SCENE_BOUNDS[duration])
        lines = [story.title, story.detail, story.action]
    clip_seconds = bounds[-1] / FPS
    if cover is _AUTO_COVER:
        cover = select_cover(news)
    if photos is None:
        photos = select_body_photos(news, story, duration)
    render_cards(news, story, destination, theme, cover, expanded=expanded, photos=photos)
    media = {1: cover, **photos} if cover else photos
    shutil.copyfile(destination / "scene_01.png", destination / "thumbnail.png")
    (destination / "subtitles.srt").write_text(
        "\n".join(f"{i+1}\n{timestamp(bounds[i])} --> {timestamp(bounds[i+1])}\n{line}\n"
                  for i, line in enumerate(lines)), encoding="utf-8")
    audio = destination / "background.wav"
    track = approved_track(news.channel) if music == "original" else None
    if track:
        path, rights = track
        with wave.open(str(path), "rb") as src:
            rate = src.getframerate()
            if src.getnframes() < round(min(duration, clip_seconds) * rate):
                raise ValueError("외부 음원의 길이가 영상보다 짧습니다.")
            count = min(round(clip_seconds * rate), src.getnframes())
            track_seconds = count / rate
            with wave.open(str(audio), "wb") as dest:
                dest.setparams(src.getparams())
                dest.writeframes(src.readframes(count))
        music_credit = rights["credit"] + " · " + rights["license_url"]
    else:
        synthesize(audio, clip_seconds, news.channel, music == "silent")
        music_credit = "무음" if music == "silent" else "자체 제작 · " + CUES[news.channel][0]
        rights = {"credit": music_credit}
    args = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-filter_complex_threads", "1"]
    filters = []
    for i in range(len(lines)):
        frames = bounds[i+1] - bounds[i]
        args += ["-i", str(destination / f"scene_{i+1:02}.png")]
        motion = ("z='1.0+on*0.00017':x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2'",
                  "z=1.035:x='(iw-iw/zoom)*on/" + str(frames) + "':y='(ih-ih/zoom)/2'",
                  "z=1:x=0:y=0")[min(i, 2)]
        fade = "" if expanded else f",fade=in:s=0:n=7,fade=out:s={frames-7}:n=7"
        filters.append(f"[{i}:v]zoompan={motion}:d={frames}:s=1080x1920:fps={FPS},"
                       f"format=yuv420p,setsar=1{fade}[v{i}]")
    inputs = "".join(f"[v{i}]" for i in range(len(lines)))
    filters.append(f"{inputs}concat=n={len(lines)}:v=1:a=0[v]")
    args += ["-i", str(audio), "-filter_complex", ";".join(filters), "-map", "[v]", "-map", f"{len(lines)}:a",
             "-c:v", "libx264", "-threads", "2", "-preset", "veryfast", "-crf", "20",
             "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart", str(destination / "video.mp4")]
    if track:
        audio_filter = (
            "highpass=f=90,loudnorm=I=-22:TP=-2:LRA=9,"
            f"afade=t=out:st={track_seconds - .5:.3f}:d=0.5,"
            f"apad=whole_dur={clip_seconds:.3f}"
        )
        args[-1:-1] = ["-af", audio_filter, "-ar", "48000"]
    try:
        subprocess.run(args, check=True, capture_output=True, text=True, timeout=240)
    finally:
        audio.unlink(missing_ok=True)
    credit = "Pillow 자체 제작 카드 · " + music_credit
    for scene, photo in sorted(media.items()):
        asset = photo.asset
        credit += (f"\n사진 {scene:02d} · {asset.rights_holder} · {asset.source_url} "
                   f"({asset.license_url}, 비율 유지 크롭 및 카드에 배치)")
    (destination / "caption.txt").write_text(
        f"{story.title}\n\n{story.description}\n\n{' '.join(story.hashtags)}\n\n"
        f"출처: {news.publisher} {news.url}\n크레딧: {credit}\n", encoding="utf-8")
    if not news.sample:
        groups = (
            ("언론 보도", "media"),
            ("공식 자료·기업 공시", "official"),
            ("증권사 리서치", "research"),
        )
        links = ""
        for heading, kind in groups:
            rows = [f"- [{ref.publisher} ({ref.published.astimezone(ZoneInfo('Asia/Seoul')):%Y-%m-%d})]({ref.url})"
                    for ref in news.references if ref.kind == kind]
            if rows:
                links += f"\n## {heading}\n\n" + "\n".join(rows) + "\n"
        block = f"\n## 전망\n\n{story.outlook}\n" if story.outlook else ""
        heading = "확인된 수치" if news.edition else "브리핑"
        (destination / "blog.md").write_text(
            f"# {story.title}\n\n## {heading}\n\n{story.description}\n"
            f"{block}\n## 데이터 출처\n\n[{news.publisher}]({news.url})\n{links}", encoding="utf-8")
    (destination / "sources.json").write_text(
        json.dumps([news.model_dump(mode="json")], ensure_ascii=False, indent=2), encoding="utf-8")
    (destination / "licenses.json").write_text(
        json.dumps({"visuals": "cover_photo" if cover else ("scene_photos" if photos else "original"), "audio": "licensed" if track else music, "audio_details": rights,
                    "external_media": [
                        {"scene": scene, **photo.asset.model_dump(mode="json")}
                        for scene, photo in sorted(media.items())
                    ]},
                   ensure_ascii=False, indent=2), encoding="utf-8")
    (destination / "report.md").write_text(
        f"# {story.title}\n\n- 채널: {LABELS[news.channel]}\n- 재생 시간: {clip_seconds:g}초\n"
        f"- 샘플: {news.sample}\n- 출처: {news.url}\n", encoding="utf-8")
