from datetime import datetime
from decimal import Decimal

import pytest

from studio import market

H10 = b"""
<p>Release Date: November 30, 2026</p>
<table>
<tr><th>COUNTRY</th><th>CURRENCY</th><th>Nov. 25</th><th>Nov. 26</th><th>Nov. 27</th></tr>
<tr><th>SOUTH KOREA</th><th>WON</th><td>1346.72</td><td>ND</td><td>1332.74</td></tr>
</table>
"""


def test_morning_uses_release_and_observation_dates(monkeypatch):
    as_of = datetime.fromisoformat("2026-12-01T12:30:00+09:00")
    monkeypatch.setattr(market, "get", lambda url: H10)
    monkeypatch.setattr(market, "collect", lambda *a, **kw: ([], ["한국경제: 403"]))
    monkeypatch.delenv("OPENDART_API_KEY", raising=False)
    monkeypatch.delenv("STUDIO_RESEARCH_CONFIG", raising=False)
    pair, errors = market.market_brief(as_of, "morning")
    news, story = pair
    assert news.chart_labels == ["11/25", "11/27"]
    assert "13.98원 하락" in story.detail
    assert "뉴욕 정오" in story.detail
    assert "20261130" in str(news.url)
    assert len(story.cards) == 5 and story.cards[0].show_chart
    assert "-13.98원  (-1.04%)" in story.cards[1].body
    assert "1,332,740원" in story.cards[2].body
    assert "11/26" in story.cards[3].body
    assert "12/01 06:15" in story.cards[4].body
    assert errors == ["한국경제: 403"]
    assert market.market_brief(as_of.replace(day=2), "morning")[0] is None


def test_krx_requires_permission_and_correct_trade_date(monkeypatch):
    cutoff = datetime.fromisoformat("2026-12-01T17:00:00+09:00")
    monkeypatch.setenv("KRX_API_KEY", "fixture")
    monkeypatch.delenv("STUDIO_KRX_PERMISSION_URL", raising=False)
    assert market.krx_close(cutoff) is None
    monkeypatch.setenv("STUDIO_KRX_PERMISSION_URL", "https://example.com/permission")
    monkeypatch.setattr(market, "get", lambda url, **kw:
                        b'{"OutBlock_1":[{"IDX_NM":"\xec\xbd\x94\xec\x8a\xa4\xed\x94\xbc","BAS_DD":"20261130"}]}')
    with pytest.raises(ValueError, match="거래일"):
        market.krx_close(cutoff)


def test_fed_weekend_has_no_observation():
    as_of = datetime.fromisoformat("2026-12-01T07:30:00+09:00")
    _, points = market.parse_h10(H10, as_of)
    assert [value for _, value in points] == [Decimal("1346.72"), Decimal("1332.74")]
