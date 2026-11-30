from datetime import UTC, datetime

from .models import Channel, News, Story

SAMPLES = {
    Channel.ai: ("MCP 도구를 연결하기 전 확인할 세 가지", "도구 입력 형식과 접근 범위를 먼저 확인하세요.",
                 "Python 테스트에서 실패 응답과 시간 초과를 점검하세요.", []),
    Channel.market: ("가상 지수로 보는 등락 흐름", "예시 수치 100에서 출발해 104로 마감했습니다.",
                     "실제 거래에서는 거래일과 종가 기준을 함께 확인하세요.", [100, 102, 101, 103, 104]),
    Channel.running: ("265mm 러닝화 구매 전 체크", "샘플 목록에서는 재고와 배송비를 함께 비교합니다.",
                      "할인 적용 후 결제 금액을 확인하세요.", []),
    Channel.camping: ("캠핑용 텐트 가격 비교 기준", "구성품을 확인해 동일한 조건으로 가격을 비교합니다.",
                       "배송비와 설치 공간을 구매 전에 확인하세요.", []),
    Channel.travel: ("나트랑 숙박 조건 확인법", "예시에서는 조식, 세금, 취소 가능 여부를 비교합니다.",
                      "예약 화면에서 총 숙박 요금과 날짜를 재확인하세요.", []),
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
