import calendar
import html
import json
import re
import time
from collections import Counter
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qsl, urlencode, urlsplit

import feedparser
import httpx

from .diagnostics import error_fields, record
from .models import News

FEEDS = (
    ("OpenAI", "https://openai.com/news/rss.xml", "openai.com"),
    ("Google", "https://blog.google/innovation-and-ai/technology/ai/rss/", "blog.google"),
    ("NVIDIA", "https://blogs.nvidia.com/feed/", "blogs.nvidia.com"),
    ("MCP Python SDK", "https://api.github.com/repos/modelcontextprotocol/python-sdk/releases?per_page=20", "github.com"),
    ("MCP TypeScript SDK", "https://api.github.com/repos/modelcontextprotocol/typescript-sdk/releases?per_page=20", "github.com"),
)


class SourceUnavailable(RuntimeError):
    pass


def get(url, **kwargs):
    host = urlsplit(url).hostname
    for attempt in range(1, 4):
        start = time.monotonic()
        try:
            response = httpx.get(url, timeout=15, follow_redirects=False, **kwargs)
            response.raise_for_status()
        except httpx.HTTPError as error:
            fields = error_fields(error)
            status = fields["status"]
            retry = attempt < 3 and (status is None or status in (408, 429) or status >= 500)
            delay = 2 ** (attempt - 1) if retry else 0
            record("http_attempt", host=host, attempt=attempt, retry_in_seconds=delay,
                   elapsed_ms=round((time.monotonic() - start) * 1000), **fields)
            if not retry:
                raise
            time.sleep(delay)
        else:
            record("http_attempt", host=host, attempt=attempt, status=response.status_code,
                   retry_in_seconds=0, elapsed_ms=round((time.monotonic() - start) * 1000))
            return response.content


def source_entries(endpoint):
    payload = get(endpoint)
    if urlsplit(endpoint).hostname != "api.github.com":
        feed = feedparser.parse(payload)
        if feed.version not in ("rss20", "atom10", "rss10", "rss091u", "rss092"):
            raise ValueError("지원되는 피드가 없습니다.")
        return feed.entries

    releases = json.loads(payload)
    if not isinstance(releases, list) or not all(isinstance(release, dict) for release in releases):
        raise ValueError("GitHub Releases 응답이 목록이 아닙니다.")
    return [{
        "link": release.get("html_url") or "",
        "published_parsed": (datetime.fromisoformat(release["published_at"]).utctimetuple()
                             if release.get("published_at") and not release.get("draft") else None),
        "title": release.get("name") or release.get("tag_name") or "",
        "summary": release.get("body") or "",
    } for release in releases]


def collect(channel, now=None, *, feeds=FEEDS, since=None, metadata_only=False, allow_empty=False):
    now = now or datetime.now(UTC)
    since = since or now - timedelta(hours=24)
    seen = set()
    news, errors = [], []
    success = 0
    record("collection_start", channel=channel, since=since.isoformat(), through=now.isoformat())
    for publisher, endpoint, host in feeds:
        source = {"publisher": publisher, "feed_path": urlsplit(endpoint).path}
        record("feed_start", **source)
        before = len(news)
        rejected = Counter()
        try:
            entries = source_entries(endpoint)
            for entry in entries:
                published = entry.get("published_parsed") or entry.get("updated_parsed")
                if not published:
                    rejected["missing_date"] += 1
                    continue
                date = datetime.fromtimestamp(calendar.timegm(published), UTC)
                link = urlsplit(entry.get("link", ""))
                if date <= since:
                    rejected["before_window"] += 1
                    continue
                if date > now:
                    rejected["after_window"] += 1
                    continue
                if (link.scheme != "https" or link.netloc.lower() not in host.split(",")
                    or (host == "github.com" and not link.path.startswith("/modelcontextprotocol/"))):
                    rejected["untrusted_link"] += 1
                    continue
                query = urlencode([(k, v) for k, v in parse_qsl(link.query)
                                   if not k.lower().startswith("utm_") and k.lower() not in ("fbclid", "gclid")])
                canonical = link._replace(query=query, fragment="").geturl()
                title = re.sub(r"\s+", " ", entry.get("title", "")).strip()
                if not title:
                    rejected["missing_title"] += 1
                    continue
                if canonical in seen or title.casefold() in seen:
                    rejected["duplicate"] += 1
                    continue
                # Official feed summaries are passed for analysis only.
                facts = "" if metadata_only else html.unescape(re.sub(r"<[^>]*>", " ", entry.get("summary", "")))[:2500].strip()
                if not metadata_only and len(facts) < 40:
                    rejected["insufficient_summary"] += 1
                    continue
                seen.update((canonical, title.casefold()))
                news.append(News(channel=channel, title=title, facts=facts, published=date,
                                 collected=now, url=canonical, publisher=publisher,
                                 license="재사용 권한 미확인 · 기사 원문 및 미디어 재사용 금지"))
        except (httpx.HTTPError, ValueError) as error:
            fields = error_fields(error)
            errors.append(f'{publisher}: {fields["status"] or fields["error"]}')
            record("feed_error", **source, **fields)
        else:
            success += 1
            record("feed_result", **source, received=len(entries), accepted=len(news) - before,
                   rejected=dict(rejected))
    record("collection_result", channel=channel, feeds_ok=success, feeds_failed=len(errors), accepted=len(news))
    if not success and not allow_empty:
        raise SourceUnavailable(" / ".join(errors))
    return news, errors
