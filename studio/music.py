"""Original instrumental cues and optional licensed PCM WAV substitutions."""
import hashlib
import json
import math
import os
import random
import sys
import wave
from array import array
from pathlib import Path

RATE = 24000
CUES = {
    "market": ("궤도", 74, [(62, 65, 69, 76), (60, 65, 69, 74), (65, 69, 72, 79), (64, 67, 71, 74)]),
    "running": ("스타트 라인", 124, [(65, 69, 72, 76), (67, 71, 74, 77), (64, 67, 72, 76)]),
    "camping": ("주말 준비", 108, [(62, 66, 69, 73), (62, 67, 71, 74), (64, 69, 73, 76)]),
    "travel": ("아침 산책", 114, [(60, 64, 67, 74), (64, 67, 71, 74), (65, 69, 72, 76)]),
    "ai": ("신호", 96, [(64, 67, 71, 74), (62, 66, 69, 73), (62, 67, 71, 74)]),
}


def synthesize(path, seconds, channel, silent):
    name, bpm, chords = CUES[channel]
    mix = array("f", [0]) * (RATE * seconds)
    beat = 60 / bpm
    rng = random.Random(73)

    def note(start, midi, length, gain, soft=False):
        offset = round(start * RATE)
        omega = math.tau * 440 * 2 ** ((midi - 69) / 12)
        for n in range(min(round(length * RATE), len(mix) - offset)):
            t = n / RATE
            envelope = min(1, t / (0.14 if soft else 0.008), (length-t)/0.045)
            fundamental = math.sin(omega*t)
            partials = .30*math.sin(2*omega*t) + .14*math.sin(3*omega*t)
            mix[offset+n] += gain * envelope * math.exp(-t * (1.4 if soft else 5.5)) * (
                fundamental + partials * math.exp(-4*t))

    if not silent:
        for bar in range(math.ceil(seconds / (4*beat))):
            start = bar * 4*beat
            chord = chords[bar % len(chords)]
            if channel == "market":
                for i, pitch in enumerate(chord[1:]):
                    note(start + .06*i, pitch, 3.8*beat, .034 + .012*min(bar, 3), True)
                for i, pitch in enumerate((0, 2, 1, 3, 2, 1)):
                    note(start + (0, .75, 1.5, 2, 2.75, 3.5)[i]*beat, chord[pitch], 1.4*beat, .13)
            else:
                for at in (0, 1.5, 2.5, 3.5):
                    for i, pitch in enumerate(chord[:3]):
                        note(start + at*beat + i*.013, pitch, .34, .059)
                for at, i in ((.5, 2), (1, 3), (2, 1), (3.25, 2)):
                    note(start + at*beat, chord[i] + (12 if bar % 2 else 0), .46, .115)
                for i in range(8):
                    offset = round((start + i*beat/2)*RATE)
                    last = 0
                    for n in range(min(1100, len(mix)-offset)):
                        noise = rng.uniform(-1, 1)
                        mix[offset+n] += (noise-last)*.026*math.exp(-n/205)*min(1,n/30)
                        last = noise

    frames = array("h")
    for i, dry in enumerate(mix):
        fade = min(1, i/(RATE*.04), (len(mix)-i)/(RATE*.55))
        for delay in (int(RATE*.093), int(RATE*.147)):
            echo = mix[i-delay] * .19 if i >= delay else 0
            frames.append(round(32767*fade*(dry+echo)))
    if sys.byteorder == "big":
        frames.byteswap()
    with wave.open(str(path), "wb") as wav:
        wav.setparams((2, 2, RATE, 0, "NONE", "not compressed"))
        wav.writeframes(frames.tobytes())


def approved_track(channel):
    manifest = os.getenv("STUDIO_MUSIC_MANIFEST")
    if not manifest:
        return None
    directory = Path(manifest).resolve().parent
    entry = json.loads(Path(manifest).read_text(encoding="utf-8")).get(channel)
    if entry is None:
        return None
    if not all(entry.get(key) is True for key in ("commercial_use", "video_sync")):
        raise ValueError("외부 음원의 상업적 이용과 영상 동기화 권한을 확인하세요.")
    if not all(isinstance(entry.get(k), str) and entry[k].strip()
               for k in ("file", "sha256", "credit", "license_url")):
        raise ValueError("음원 파일, SHA-256, 크레딧과 라이선스 근거가 필요합니다.")
    path = (directory / entry["file"]).resolve()
    if path.parent != directory or path.suffix.lower() != ".wav":
        raise ValueError("음원 목록과 같은 폴더의 WAV를 지정하세요.")
    with path.open("rb") as source:
        if hashlib.file_digest(source, "sha256").hexdigest() != entry["sha256"]:
            raise ValueError("승인한 음원이 변경되었습니다.")
    return path, {k: entry[k] for k in ("sha256", "credit", "license_url", "commercial_use", "video_sync")}
