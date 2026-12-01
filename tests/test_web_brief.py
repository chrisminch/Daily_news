from types import SimpleNamespace as Row

import pytest

from studio.web_brief import SearchNotVerified, checked_report


def response(*, search_status="completed", annotations=True):
    citations = [Row(type="url_citation", url="https://example.com/market", title="Market")] if annotations else []
    return Row(status="completed", output_text="시장 브리핑", output=[
        Row(type="web_search_call", status=search_status, action=Row(type="search")),
        Row(type="message", content=[Row(type="output_text", annotations=citations)]),
    ])


def test_web_brief_requires_completed_search_and_citations():
    assert checked_report(response()) == ("시장 브리핑", {"https://example.com/market": "Market"})
    with pytest.raises(SearchNotVerified):
        checked_report(response(search_status="failed"))
    with pytest.raises(SearchNotVerified):
        checked_report(response(annotations=False))
