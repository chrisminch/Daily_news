import json
import os
from datetime import UTC, datetime, time, timedelta
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import httpx
from bs4 import BeautifulSoup
from pydantic import AwareDatetime, BaseModel, HttpUrl, TypeAdapter
from openai import APIError
from pypdf import PdfReader
from pypdf.errors import PyPdfError

from .collect import collect, get
from .diagnostics import error_fields, record
from .models import Channel, News, NewsCard, Reference, Story

SEOUL = ZoneInfo("Asia/Seoul")
NEW_YORK = ZoneInfo("America/New_York")
FED = "https://www.federalreserve.gov"
H10_URL = FED + "/releases/h10/current/"
FED_TERMS = FED + "/disclaimer.htm"
DART_API = "https://opendart.fss.or.kr/api/list.json"
DART_TERMS = "https://opendart.fss.or.kr/intro/terms.do"
KRX_APIS = "https://data-dbg.krx.co.kr/svc/apis/"
KRX_REFERENCE = "https://openapi.krx.co.kr/contents/OPP/INFO/service/OPPINFO004.cmd"
FEEDS = (
    *(("매일경제", f"https://www.mk.co.kr/rss/{code}/", "www.mk.co.kr,mk.co.kr")
      for code in ("30100041", "50200011", "50100032")),
    *(("한국경제", f"https://www.hankyung.com/feed/{section}", "www.hankyung.com,hankyung.com")
      for section in ("economy", "finance", "international")),
    ("매일경제TV", "https://mmoney.mk.co.kr/rss/tv/vod/1000003", "mmoney.mk.co.kr"),
)
RESEARCH_DOMAINS = ("samsungpop.com", "miraeasset.com", "shinhansec.com", "kiwoom.com",
                    "nhqv.com", "namuh.com", "hanaw.com")


def edition_window(now, edition):
    today = now.astimezone(SEOUL).date()
    close = datetime.combine(today, time(17), SEOUL)
    morning = datetime.combine(today, time(7, 30), SEOUL)
    edition = edition or ("close" if now >= close else "morning")
    cutoff = close if edition == "close" else morning
    if now < cutoff:
        cutoff -= timedelta(days=1)
    start = (cutoff.replace(hour=7, minute=30) if edition == "close"
             else cutoff.replace(hour=17, minute=0) - timedelta(days=1))
    return edition, start, cutoff


def parse_h10(data, as_of):
    dom = BeautifulSoup(data, "html.parser")
    release_tag = dom.find(string=lambda text: text and "Release Date:" in text)
    if not release_tag:
        raise ValueError("H.10 발표일 누락")
    published = datetime.strptime(release_tag.split("Release Date:", 1)[1].strip(), "%B %d, %Y")
    published = published.replace(hour=16, minute=15, tzinfo=NEW_YORK)
    if published > as_of or as_of - published > timedelta(days=9):
        return None
    country = dom.find(string=lambda text: text and text.strip() == "SOUTH KOREA")
    if not country:
        raise ValueError("H.10 한국 원화 행 누락")
    table = country.find_parent("table")
    headers = [c.get_text(" ", strip=True) for c in table.find("tr").find_all(["th", "td"])]
    cells = [c.get_text(" ", strip=True) for c in country.find_parent("tr").find_all(["th", "td"])]
    if headers[:2] != ["COUNTRY", "CURRENCY"] or cells[:2] != ["SOUTH KOREA", "WON"]:
        raise ValueError("H.10 환율표 헤더 불일치")
    days = []
    for label, value in zip(headers[2:], cells[2:], strict=True):
        if value.upper() in ("ND", "N/A", ""):
            continue
        observed = datetime.strptime(f'{label.replace(".", "")} {published.year}', "%b %d %Y").date()
        if observed > published.date():
            observed = observed.replace(year=published.year - 1)
        number = Decimal(value.replace(",", ""))
        if not number.is_finite() or number <= 0 or (days and observed <= days[-1][0]):
            raise ValueError("H.10 환율값 또는 날짜 순서 오류")
        days.append((observed, number))
    if len(days) < 2:
        raise ValueError("H.10 관측값 부족")
    return published, days


class ResearchEntry(BaseModel):
    publisher: str
    url: HttpUrl
    terms_url: HttpUrl
    published: AwareDatetime
    automated_access: bool = False
    analysis_allowed: bool = False
    attribution_allowed: bool = False


def research(as_of, since, *, extract=False):
    path = os.getenv("STUDIO_RESEARCH_CONFIG")
    if not path:
        record("market_source_skipped", source="research", reason="not_configured")
        return []
    entries = TypeAdapter(list[ResearchEntry]).validate_json(Path(path).read_bytes())
    result = []
    for item in sorted(entries, key=lambda row: row.published, reverse=True):
        if item.terms_url.scheme != "https" or not since < item.published <= as_of or not (
            item.automated_access and item.analysis_allowed and item.attribution_allowed
        ):
            continue
        url = urlsplit(str(item.url))
        hostname = url.hostname or ""
        if url.scheme != "https" or url.username or url.password or not any(
            hostname == domain or hostname.endswith("." + domain) for domain in RESEARCH_DOMAINS
        ):
            raise ValueError("승인된 증권사 HTTPS 도메인이 필요합니다.")
        text = ""
        if extract:
            body = get(str(item.url))
            if len(body) > 12_000_000 or not body.startswith(b"%PDF-"):
                raise ValueError("공식 PDF 응답을 확인할 수 없습니다.")
            pdf = PdfReader(BytesIO(body))
            text = " ".join(page.extract_text() or "" for page in pdf.pages[:3])[:6000].strip()
            if not text:
                raise ValueError("리포트에서 분석할 텍스트를 찾을 수 없습니다.")
        result.append((Reference(publisher=item.publisher, url=item.url, published=item.published,
                                 kind="research", rights="운영자 확인 · 분석·출처 표시",
                                 terms_url=item.terms_url), text))
        if len(result) == 3:
            break
    return result


def disclosures(cutoff):
    key = os.getenv("OPENDART_API_KEY")
    if not key:
        record("market_source_skipped", source="opendart", reason="missing_api_key")
        return []
    results = []
    for code in ("00126380", "00164779"):
        payload = json.loads(get(DART_API, params={
            "crtfc_key": key, "corp_code": code, "bgn_de": (cutoff.date() - timedelta(days=1)).strftime("%Y%m%d"),
            "end_de": cutoff.strftime("%Y%m%d"), "last_reprt_at": "Y", "page_count": 100,
        }))
        code_from_provider = payload.get("status")
        match = code_from_provider in ("000", "013")
        record("market_source_result", source="opendart", status=code_from_provider if match else None,
               reason="received" if match else "provider_error", count=len(payload.get("list") or []))
        if code_from_provider == "013":
            continue
        if not match:
            raise ValueError("OpenDART 응답 오류")
        for item in payload["list"]:
            day = datetime.strptime(item["rcept_dt"], "%Y%m%d").date()
            receipt = item["rcept_no"]
            if day != cutoff.date() - timedelta(days=1) or not receipt.isascii() or not receipt.isdigit() or len(receipt) != 14:
                continue
            # The list API provides dates only. Link the previous complete calendar day.
            results.append(Reference(
                publisher="OpenDART", url=f"https://dart.fss.or.kr/dsaf001/main.do?rcpNo={receipt}",
                published=datetime.combine(day, time(), SEOUL), kind="official",
                rights="공시 원문 링크 · 접수일 기준", terms_url=DART_TERMS,
            ))
    return results


def krx_close(cutoff):
    key = os.getenv("KRX_API_KEY")
    rights = os.getenv("STUDIO_KRX_PERMISSION_URL")
    if not (key and rights):
        record("market_source_skipped", source="krx", reason="credentials_or_permission_missing")
        return None
    rights_url = TypeAdapter(HttpUrl).validate_python(rights)
    if rights_url.scheme != "https" or rights_url.username or rights_url.password or rights_url.query:
        raise ValueError("공개 가능한 KRX 사용 승인 근거 URL이 필요합니다.")
    if cutoff.weekday() >= 5:
        record("market_source_skipped", source="krx", reason="weekend", trade_date=cutoff.date().isoformat())
        return None

    day = cutoff.strftime("%Y%m%d")
    specs = (
        ("idx/kospi_dd_trd", "IDX_NM", "코스피", "CLSPRC_IDX", "코스피"),
        ("idx/kosdaq_dd_trd", "IDX_NM", "코스닥", "CLSPRC_IDX", "코스닥"),
        ("sto/stk_bydd_trd", "ISU_CD", "005930", "TDD_CLSPRC", "삼성전자"),
        ("sto/stk_bydd_trd", "ISU_CD", "000660", "TDD_CLSPRC", "SK하이닉스"),
    )
    cache = {}
    facts = []
    for endpoint, identifier, name, field, label in specs:
        if endpoint not in cache:
            payload = json.loads(get(KRX_APIS + endpoint, params={"basDd": day}, headers={"AUTH_KEY": key}))
            cache[endpoint] = payload["OutBlock_1"]
        rows = cache[endpoint]
        record("market_source_result", source="krx", dataset=endpoint, trade_date=day, count=len(rows))
        if not rows:
            return None
        row = next((row for row in rows if row.get(identifier, "").strip() == name), None)
        if not row or row.get("BAS_DD") != day:
            raise ValueError("KRX 거래일 또는 종목 불일치")
        value = Decimal(row[field].replace(",", ""))
        change = Decimal(row["FLUC_RT"].replace(",", ""))
        if not value.is_finite() or value <= 0 or not change.is_finite():
            raise ValueError("KRX 종가 또는 등락률 오류")
        unit = "원" if field == "TDD_CLSPRC" else ""
        facts.append(f"{label} {value:,.0f}{unit} ({change:+.2f}%)" if unit
                     else f"{label} {value:,.2f} ({change:+.2f}%)")
    return facts, str(rights_url)


def exchange_rate_cards(published, points):
    latest_day, latest = points[-1]
    previous_day, previous = points[-2]
    change = latest - previous
    change_percent = (change / previous) * 100
    local_release = published.astimezone(SEOUL)
    gaps = [
        left_day + timedelta(days=offset)
        for (left_day, _), (right_day, _) in zip(points, points[1:])
        for offset in range(1, (right_day - left_day).days)
        if (left_day + timedelta(days=offset)).weekday() < 5
    ]
    if gaps:
        dates = ", ".join(day.strftime("%m/%d") for day in gaps)
        observation = NewsCard(headline="숫자가 비어 있는 날", body=f"{dates} 연준 표에 수치 없음\n발표된 관측값만 비교")
    else:
        observation = NewsCard(headline="환율 숫자를 읽는 법", body="달러 1개당 원화 금액\n수치가 내리면 달러 환산액도 감소")
    first_day, first = points[0]
    return [
        NewsCard(headline="지난주 원·달러 흐름", body="뉴욕 정오 관측값 · 원", show_chart=True),
        NewsCard(headline="직전 관측일 대비", body=f"{change:+,.2f}원 ({change_percent:+.2f}%)\n"
                 f"{previous_day:%m/%d} → {latest_day:%m/%d}"),
        NewsCard(headline="주간 첫 관측일 대비", body=f"{latest - first:+,.2f}원\n"
                 f"{first_day:%m/%d} → {latest_day:%m/%d}"),
        observation,
        NewsCard(headline="1,000달러를 환산하면", body=f"{latest * 1000:,.0f}원\n"
                 f"{latest_day:%m/%d} 관측값 적용 · 수수료 제외"),
        NewsCard(headline="환율표의 기준", body="1달러당 원화 금액\n미 연준 뉴욕 정오 매입환율"),
        NewsCard(headline="마지막 관측", body=f"{latest_day:%m/%d} 뉴욕 정오"),
        NewsCard(headline="한국시간 발표", body=f"{local_release:%m/%d %H:%M}"),
    ]


def closing_cards(facts):
    cards = []
    for label, fact in zip(("코스피", "코스닥", "삼성전자", "SK하이닉스"), facts, strict=True):
        price, change = fact.removeprefix(label).strip().split(" (", 1)
        cards.extend((
            NewsCard(headline=f"{label} 종가", body=price),
            NewsCard(headline=f"{label} 등락률", body=change.rstrip(")") + "\n직전 거래일 종가 대비"),
        ))
    return cards


def market_brief(now=None, edition=None, analyze_outlook=None):
    now = now or datetime.now(UTC)
    edition, since, cutoff = edition_window(now, edition)
    record("market_window", edition=edition, since=since.isoformat(), through=cutoff.isoformat())
    headlines, errors = collect(Channel.market, cutoff, feeds=FEEDS, since=since,
                                metadata_only=True, allow_empty=True)
    tokens = ("코스피", "코스닥", "증시", "삼성전자", "하이닉스") if edition == "close" else (
        "환율", "원화", "달러", "연준", "외환", "미국 증시")
    headlines.sort(key=lambda item: (-sum(token in item.title for token in tokens),
                                    -item.published.timestamp()))
    refs = [Reference(publisher=item.publisher, url=item.url, published=item.published,
                      kind="media", rights="기사 출처 링크", terms_url=(
                          "https://www.hankyung.com/feed" if "한국경제" in item.publisher
                          else "https://mmoney.mk.co.kr/rss" if "TV" in item.publisher
                          else "https://www.mk.co.kr/rss/"))
            for item in headlines]
    # Retain up to two links per publisher so one RSS feed cannot dominate all context.
    media = []
    for ref in refs:
        if sum(r.publisher == ref.publisher for r in media) < 2:
            media.append(ref)
    try:
        media.extend(disclosures(cutoff))
    except (ValueError, KeyError, httpx.HTTPError) as error:
        record("market_source_error", source="opendart", **error_fields(error))
        errors.append("OpenDART 공시 조회 오류")
    if edition == "close":
        data = krx_close(cutoff)
        if not data:
            if cutoff.weekday() < 5:
                message = ("KRX 당일 종가 응답 없음" if os.getenv("KRX_API_KEY") and
                           os.getenv("STUDIO_KRX_PERMISSION_URL") else "KRX 인증키 또는 게시 권한 근거 미설정")
                errors.append(message)
            return None, errors
    else:
        data = parse_h10(get(H10_URL), cutoff)
        selected = bool(data and data[0] > since)
        record("market_source_result", source="fed_h10", count=len(data[1]) if data else 0,
               release=data[0].isoformat() if data else None,
               reason="usable" if selected else "no_release_in_window")
        if not selected:
            return None, errors
    outlook = ""
    try:
        reports = research(cutoff, since, extract=analyze_outlook is not None)
        media.extend(ref for ref, _ in reports)
        record("market_source_result", source="research", count=len(reports),
               analysis_enabled=analyze_outlook is not None)
        if reports and analyze_outlook:
            outlook = analyze_outlook(reports)
    except (ValueError, OSError, KeyError, PyPdfError, httpx.HTTPError, APIError) as error:
        record("market_source_error", source="research", **error_fields(error))
        errors.append("승인된 증권사 리서치 조회·분석 오류")
    if edition == "close":
        facts, terms = data
        title = "국내 증시 마감"
        news = News(channel=Channel.market, title=title, facts="", published=cutoff, collected=now,
                    url=KRX_REFERENCE, publisher="한국거래소", license=terms, edition=edition,
                    references=media)
        story = Story(title=f"{cutoff:%m/%d} {title}", detail="\n".join(facts[:2]),
                      action="\n".join(facts[2:]),
                      description=f"{cutoff:%Y-%m-%d} KRX 종가 기준. " + " · ".join(facts),
                      hashtags=["#경제브리핑", "#코스피", "#코스닥"],
                      importance=8, confidence=10, usefulness=8, outlook=outlook,
                      cards=closing_cards(facts))
        return (news, story), errors
    published, points = data
    latest_day, latest = points[-1]
    prev_day, prev = points[-2]
    change = latest - prev
    direction = "상승" if change > 0 else "하락" if change < 0 else "보합"
    title = f"원·달러 {latest:,.2f}원"
    detail = f"{latest_day:%m/%d} 뉴욕 정오 기준\n직전 관측일 대비 " + (
        "보합" if not change else f"{abs(change):,.2f}원 {direction}")
    action = f"{published:%m/%d} 미국 발표\n연준 H.10 주간 공개 자료"
    description = (f"미국 연준 H.10 기준 {latest_day:%Y-%m-%d} 뉴욕 정오 원·달러 환율은 "
                   f"{latest:,.2f}원입니다. 직전 관측일인 {prev_day:%m/%d}에는 {prev:,.2f}원이었습니다. "
                   f"자료 발표일은 미국 동부시간 {published:%Y-%m-%d}입니다.")
    src = f"{FED}/releases/h10/{published:%Y%m%d}/"
    news = News(channel=Channel.market, title=title, facts="", published=published, collected=now,
                url=src, publisher="미국 연방준비제도 H.10", license=FED_TERMS, edition=edition,
                chart=[float(value) for _, value in points],
                chart_labels=[day.strftime("%m/%d") for day, _ in points],
                references=media)
    story = Story(title=title, detail=detail, action=action, description=description,
                  hashtags=["#경제브리핑", "#환율", "#미국연준"], importance=8, confidence=10,
                  usefulness=8, outlook=outlook, cards=exchange_rate_cards(published, points))
    return (news, story), errors
