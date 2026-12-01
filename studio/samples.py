from datetime import UTC, datetime

from .models import Channel, News, Story

SAMPLES = {
    Channel.ai: ("MCP 도구를 연결하기 전 확인할 세 가지", "도구 입력 형식과 접근 범위를 먼저 확인하세요.",
                 "Python 테스트에서 실패 응답과 시간 초과를 점검하세요.", []),
    Channel.market: ("가상 지수로 보는 등락 흐름", "예시 수치 100에서 출발해 104로 마감했습니다.",
                     "실제 거래에서는 거래일과 종가 기준을 함께 확인하세요.", [100, 102, 101, 103, 104]),

}


def sample(channel):
    title, detail, action, chart = SAMPLES[channel]
    now = datetime.now(UTC)
    return (
        News(channel=channel, title=title, facts=detail, chart=chart, published=now, collected=now,
             url="https://example.invalid/sample/" + channel, publisher="스튜디오 샘플",
             license="original", sample=True),
        Story(title=title, detail=detail, action=action, description="기능 확인용 샘플입니다. " + detail,
              hashtags=["#데일리뉴스스튜디오", "#샘플"], importance=5, confidence=5, usefulness=5),
    )
