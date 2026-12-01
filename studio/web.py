import hashlib
import hmac
from datetime import UTC, datetime
import os
from contextlib import closing
from pathlib import Path

from flask import Flask, abort, redirect, render_template_string, request, send_from_directory

from PIL import Image

from .covers import MAX_IMAGE_BYTES, CoverApproval, register_cover
from .cli import run_live
from .models import Channel, LABELS, Story
from .render import DEFAULT_DURATION, SCENE_BOUNDS, THEMES
from .samples import sample
from .state import connect, produce

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = MAX_IMAGE_BYTES + 64_000
PAGE = """<!doctype html><html lang="ko"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Daily News Studio</title><style>
body{font:16px system-ui;background:#101825;color:#eff5ff;margin:0 auto;padding:24px;max-width:1000px}
a{color:#a5caff}nav{display:flex;gap:16px;flex-wrap:wrap}section,article{background:#1b283c;
border-radius:12px;padding:20px;margin:14px 0}input,textarea,select,button{font:inherit;padding:8px}
textarea{display:block;width:95%;margin:8px 0 14px}video{width:min(100%,300px);display:block}
button{margin:6px}li{margin:8px}
</style><h1>Daily News Studio</h1><nav>{% for key,label in labels.items() %}
<a href="/?channel={{key}}">{{label}}</a>{% endfor %}</nav>
<section><h2>{{labels[channel]}}</h2><form method="post">
<input type="hidden" name="channel" value="{{channel}}">
<label>제목<textarea name="title" required maxlength="140">{{story.title}}</textarea></label>
<label>주요 정보<textarea name="detail" required maxlength="140">{{story.detail}}</textarea></label>
<label>활용 및 조건<textarea name="action" required maxlength="140">{{story.action}}</textarea></label>
<label>테마 <select name="theme">{% for key in themes %}<option {% if key == channel %}selected{% endif %}>{{key}}</option>{% endfor %}</select></label>
<label>길이 <select name="duration">{% for seconds in durations %}<option value="{{seconds}}" {% if seconds == default_duration %}selected{% endif %}>{{seconds}}초</option>{% endfor %}</select></label>
<label>음원 <select name="music"><option value="original">채널별 BGM</option><option value="silent">무음</option></select></label>
{% if channel == 'market' %}<label>경제 브리핑 <select name="edition">
<option value="">자동</option><option value="morning">07:30 오전</option><option value="close">17:00 마감</option>
</select></label>{% endif %}
<button name="intent" value="sample">샘플 영상 생성</button><button name="intent" value="live">즉시 수집</button>
</form></section>
<section><details {% if cover_message %}open{% endif %}><summary>첫 장면 사진 등록</summary>
{% if cover_message %}<p role="status">{{cover_message}}</p>{% endif %}
<form action="/covers" method="post" enctype="multipart/form-data">
<input type="hidden" name="channel" value="{{channel}}">
<p><label>기사 URL <input type="url" required name="article_url" value="{{article_url}}"></label>
<small>현재 샘플 주소입니다. 실제 기사에는 원본 기사 주소를 입력하세요.</small></p>
<label>사진 유형 <select name="role"><option value="person">기사에 등장하는 인물</option>
<option value="article">기사 대표 이미지</option></select></label>
<p><label>사진 파일 <input name="photo" id="photo" type="file" required
accept="image/jpeg,image/png,image/webp"></label></p>
<img id="selected-photo" alt="선택한 사진 미리보기" hidden style="max-width:100%;max-height:260px">
<p><label>사진 원본 URL <input type="url" required name="source_url"></label></p>
<p><label>저작권자 <input required maxlength="160" name="rights_holder"></label></p>
<p><label>라이선스 <select name="license">{% for name in licenses %}<option>{{name}}</option>{% endfor %}</select></label>
<label>라이선스 근거 URL <input type="url" name="license_url" required></label></p>
{% for key,label in checks.items() %}<p><label><input type="checkbox" name="{{key}}" required> {{label}}</label></p>{% endfor %}
<button>사진 승인 및 등록</button></form></details></section>
<script>
const photo = document.getElementById("photo"), preview = document.getElementById("selected-photo");
photo.addEventListener("change", () => {
  if (preview.src) URL.revokeObjectURL(preview.src);
  preview.hidden = !photo.files.length;
  if (photo.files.length) preview.src = URL.createObjectURL(photo.files[0]);
});
</script>
<h2>실행 이력</h2>{% for row in rows %}
<article>{{row.started}} · {{row.status}} · {{row.detail}}
{% if row.status in ['ready','approved','rejected'] %}
<p><a href="/bundle/{{row.id}}/thumbnail.png">카드 미리보기</a>
<a href="/bundle/{{row.id}}/video.mp4?download=1">MP4 다운로드</a>
<a href="/bundle/{{row.id}}/caption.txt">게시글 보기 및 복사</a>
{% if row.id in market_blogs %}<a href="/bundle/{{row.id}}/blog.md">블로그 초안</a>{% endif %}</p>
<video controls preload="none" src="/bundle/{{row.id}}/video.mp4"></video>
<form method="post"><input type="hidden" name="channel" value="{{channel}}">
<input type="hidden" name="id" value="{{row.id}}">
<button name="intent" value="approved">승인</button><button name="intent" value="rejected">반려</button></form>
{% endif %}</article>{% endfor %}<h2>API 비용 기록</h2><ul>{% for row in costs %}
<li>{{row.logged_at}} · {{row.model}} · {{row.input_tokens}} / {{row.output_tokens}} 토큰
· {{row.estimated_usd if row.estimated_usd is not none else '단가 미설정'}}</li>{% endfor %}</ul></html>"""


@app.before_request
def local_only():
    if request.remote_addr not in ("127.0.0.1", "::1"):
        abort(403)
    if request.method == "POST":
        origin = request.headers.get("Origin")
        if origin and not hmac.compare_digest(origin, request.host_url.rstrip("/")):
            abort(403)


@app.route("/", methods=["GET", "POST"])
def dashboard():
    try:
        channel = Channel(request.values.get("channel", "ai"))
    except ValueError:
        abort(400)
    news, story = sample(channel)
    with closing(connect()) as db:
        if request.method == "POST":
            intent = request.form.get("intent")
            if intent == "live":
                duration = request.form.get("duration", DEFAULT_DURATION, type=int)
                if duration not in SCENE_BOUNDS:
                    abort(400)
                if request.form.get("edition") not in (None, "", "morning", "close"):
                    abort(400)
                run_live(channel, duration, request.form.get("edition") or None)
            elif intent in ("approved", "rejected"):
                with db:
                    db.execute("UPDATE runs SET status=? WHERE id=? AND channel=? "
                               "AND status IN ('ready','approved','rejected')",
                               (intent, request.form.get("id"), channel))
            elif intent == "sample":
                try:
                    update = {name: request.form[name] for name in ("title", "detail", "action")}
                    edited = Story.model_validate(story.model_dump() | update)
                    theme = request.form.get("theme")
                    if theme not in THEMES:
                        abort(400)
                    produce(news, edited, int(request.form["duration"]), theme, request.form["music"])
                except (ValueError, KeyError):
                    abort(400)
            else:
                abort(400)
            return redirect(f"/?channel={channel}", code=303)
        rows = db.execute("SELECT * FROM runs WHERE channel=? ORDER BY started DESC LIMIT 20", (channel,)).fetchall()
        costs = db.execute("SELECT * FROM usage ORDER BY id DESC LIMIT 10").fetchall()
    base = Path(os.getenv("STUDIO_OUTPUT", "output"))
    market_blogs = {row["id"] for row in rows if (base / row["id"] / "blog.md").is_file()}
    return render_template_string(PAGE, market_blogs=market_blogs, channel=channel, durations=SCENE_BOUNDS, default_duration=DEFAULT_DURATION,
                                  labels=LABELS, story=story, themes=THEMES,
                                  rows=rows, costs=costs, article_url=str(news.url), checks=CHECKS,
                                  licenses=("official-permission", "CC BY", "CC0", "Public Domain"),
                                  cover_message="사진을 등록했습니다." if request.args.get("saved") else "")


CHECKS = {
    "relevant": "기사와 사진의 관련성을 확인했습니다.",
    "commercial_use": "상업적 게시 권한을 확인했습니다.",
    "edits_allowed": "편집 권한을 확인했습니다.",
    "additional_rights_cleared": "초상권 및 추가 권리를 확인했습니다.",
}


@app.post("/covers")
def save_cover():
    form = request.form
    if any(form.get(key) != "on" for key in CHECKS):
        abort(400, "기사 관련성과 사진 사용 권리를 모두 확인해 주세요.")
    try:
        channel = Channel(form["channel"])
        data = request.files["photo"].stream.read(MAX_IMAGE_BYTES + 1)
        if len(data) > MAX_IMAGE_BYTES:
            abort(413)
        entry = CoverApproval(article_url=form["article_url"], role=form["role"],
                           asset=dict(source_url=form["source_url"], rights_holder=form["rights_holder"],
                                      license_url=form["license_url"], license=form["license"],
                                      kind="image", checked_at=datetime.now(UTC), commercial_use=True,
                                      edits_allowed=True, additional_rights_cleared=True,
                                      sha256=hashlib.sha256(data).hexdigest()))
        register_cover(entry, data)
    except (ValueError, KeyError, OSError, Image.DecompressionBombError):
        abort(400, "기사 주소, 사진 형식 및 라이선스 정보를 확인해 주세요.")
    return redirect(f"/?channel={channel}&saved=1", code=303)


@app.get("/bundle/<key>/<filename>")
def artifact(key, filename):
    import re
    if not re.fullmatch("[a-f0-9]{24}", key) or filename not in {
        "video.mp4", "thumbnail.png", "caption.txt", "scene_01.png", "scene_02.png",
        "scene_03.png", "scene_04.png", "scene_05.png", "scene_06.png", "scene_07.png", "scene_08.png", "scene_09.png",
        "subtitles.srt", "sources.json", "licenses.json", "report.md", "blog.md",
    }:
        abort(404)
    return send_from_directory(Path(os.getenv("STUDIO_OUTPUT", "output")).resolve() / key,
                               filename, as_attachment=request.args.get("download") == "1")
