import calendar
import os
import re
import time
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

import feedparser
import httpx

from .models import News

FEEDS = (
    ("OpenAI", "https://openai.com/news/rss.xml", "openai.com"),
    ("Google", "https://blog.google/technology/ai/rss/", "blog.google"),
    ("NVIDIA", "https://blogs.nvidia.com/feed/", "blogs.nvidia.com"),
    ("MCP Python SDK", "https://github.com/modelcontextprotocol/python-sdk/releases.atom", "github.com"),
    ("MCP TypeScript SDK", "https://github.com/modelcontextprotocol/typescript-sdk/releases.atom", "github.com"),
)


class SourceUnavailable(RuntimeError):
    pass


def get(url):
    for attempt in range(3):
        try:
            response = httpx.get(url, timeout=18, follow_redirects=False)
            response.raise_for_status()
            return response.content
        except httpx.HTTPError:
            if attempt == 2:
                raise
            time.sleep(2 ** attempt)


def collect(channel, now=None):
    if channel != "ai":
        raise SourceUnavailable("이 채널에는 이용 조건을 확인한 데이터 제공 연결이 필요합니다.")
    now = now or datetime.now(UTC)
    seen = set()
    news, errors = [], []
    success = 0
    for publisher, endpoint, host in FEEDS:
        try:
            feed = feedparser.parse(get(endpoint))
            if feed.version not in ("rss20", "atom10", "rss10", "rss091u", "rss092"):
                raise ValueError("지원되는 피드가 없습니다.")
            success += 1
            for entry in feed.entries:
                published = entry.get("published_parsed")
                if not published:
                    continue
                date = datetime.fromtimestamp(calendar.timegm(published), UTC)
                link = urlsplit(entry.get("link", ""))
                if not now - timedelta(hours=24) <= date <= now or link.scheme != "https":
                    continue
                if link.netloc.lower() != host:
                    continue
                if host == "github.com" and not link.path.startswith("/modelcontextprotocol/"):
                    continue
                canonical = link._replace(query="", fragment="").geturl()
                title = re.sub(r"\s+", " ", entry.get("title", "")).strip()
                if not title or canonical in seen or title.casefold() in seen:
                    continue
                # Official feed summaries are passed for analysis only.
                facts = re.sub(r"<[^>]*>", " ", entry.get("summary", ""))[:2500].strip()
                if len(facts) < 40:
                    continue
                seen.update((canonical, title.casefold()))
                news.append(News(channel=channel, title=title, facts=facts, published=date,
                                 collected=now, url=canonical, publisher=publisher,
                                 license="재사용 권한 미확인 · 기사 원문 및 미디어 재사용 금지"))
        except (httpx.HTTPError, ValueError) as error:
            errors.append(f"{publisher}: {type(error).__name__}")
    if not success:
        raise SourceUnavailable(" / ".join(errors))
    return news, errors
