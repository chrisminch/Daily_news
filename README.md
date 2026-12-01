# Daily News Studio

네이버 클립과 인스타그램 릴스에 수동 게시할 1080×1920 한글 카드 영상을 만드는 Python 3.11 프로젝트입니다.

## 설치 및 실행

FFmpeg와 ffprobe를 PATH에 추가합니다. Linux에서는 배포판의 `ffmpeg`, `fonts-noto-cjk` 패키지를 설치합니다. Windows에서는 FFmpeg를 설치하고, OFL로 배포되는 Noto Sans KR 폰트 파일 경로를 `STUDIO_FONT`에 지정합니다. Linux에서도 다른 폰트를 쓸 때는 해당 경로를 지정하세요. `.env.example`을 `.env`로 복사해 로컬 설정을 지정할 수 있습니다.

```sh
python -m pip install -r requirements.txt
python -m studio.cli sample --channel all
python -m studio.cli serve
python -m pytest -q
```

브라우저에서 http://127.0.0.1:3000 을 열어 채널 선택, 샘플 자막 편집, 재생, 승인 및 다운로드를 할 수 있습니다. 게시할 때는 MP4와 caption.txt를 사용하세요. 샘플 영상은 기능 검증용 문구와 예시 수치를 표시합니다. 로컬 서버는 루프백 주소에 바인딩합니다.

`STUDIO_MEDIA_TEST=1`을 환경 변수로 설정해 pytest를 실행하면 두 채널을 실제 FFmpeg로 인코딩하고 ffprobe로 검사합니다. `STUDIO_TEST_OUTPUT=output/samples`를 추가로 설정하면 영상과 관련 파일이 지정된 경로에 남습니다. CLI의 `--duration`은 기본 25초이며 10, 15, 30초도 선택할 수 있습니다. 기본 경제 브리핑은 표지와 후속 카드 8장을 각각 2.8초씩 표시하며 총 25.2초입니다.

## 구성과 연결 범위

- `studio.collect`는 공식 AI RSS, GitHub Releases API, 경제 언론사 RSS의 게시 시각, URL 및 중복을 확인합니다.
- `studio.market`는 경제 수치를 공식 출처에서 확인하고, 언론 보도·공시·리서치 링크를 함께 기록합니다.
- `studio.llm`은 OpenAI Structured Outputs 및 Pydantic 검증을 사용합니다. `OPENAI_API_KEY`를 로컬 .env 또는 GitHub Secrets에 등록하세요. 모델별 단가를 직접 설정하면 추정 비용을 기록합니다.
- `studio.licenses`는 사람이 확인한 미디어 권리 기록을 검증합니다. 승인된 사진과 WAV를 영상에 넣을 수 있습니다. 기본 그래픽과 음원은 프로그램에서 생성합니다.
- `studio.state`는 SQLite에 실행, 사용량, 승인 및 중복 기록을 저장합니다. 현재 제작물에는 게시글, 출처 및 라이선스 JSON, PNG 카드와 썸네일, SRT, 보고서, MP4가 포함됩니다.

## API 키 없이 운영하기

```sh
python -m studio.cli live --channel ai
python -m studio.cli live --channel market --edition morning
```

기본 실행은 공식 RSS와 공개 GitHub Releases를 수집하고, 원문 제목·출처·확인된 날짜로
한국어 안내 문구를 구성합니다. 화면에 표시되는 원문 제목은 원래 언어를 사용합니다.
경제는 확인된 공개 데이터를 직접 계산해 카드뉴스로 만듭니다. 새로 확인된 자료가 있으면
블로그 초안, 카드 PNG, 자막, MP4를 `output/`에 저장합니다.

- **로컬 Ollama**는 `127.0.0.1:11434`에서 실행하고, 설치한 모델 이름을 `OLLAMA_MODEL`에
  넣습니다. `STUDIO_ANALYSIS=auto`는 설정된 Ollama로 한국어 요약을 만들고, 로컬 호출이나
  응답 검증에 실패하면 원문 제목 기반으로 전환합니다. `ollama` 모드는 오류를 보고합니다.
- **GitHub Actions**의 수동 `live` 실행은 `source`를 기본값으로 사용합니다.
  `STUDIO_ANALYSIS=source`는 Ollama 없이도 실행되는 원문 기반 모드입니다.
- **OpenAI 분석**은 `STUDIO_ANALYSIS=openai`와 `OPENAI_API_KEY`를 설정해 사용할 수
  있습니다. 검색 전용 `web-brief`에도 키가 필요합니다.

## 웹 검색 브리핑

```sh
python -m studio.cli web-brief --channel market --edition morning
```

GitHub Actions 수동 실행에서도 `web-brief`를 선택할 수 있습니다. OpenAI Responses API에
실시간 웹 검색을 지정하며, 완료된 검색 호출과 원문 인용이 있는 경우에만
`output/web-brief/`에 브리핑을 저장합니다. `OPENAI_API_KEY`에 검색 가능 모델의 API 키를
설정하세요. `OPENAI_WEB_MODEL`로 모델을 지정할 수 있습니다. 검색 상태와 실패 단계는
진단 아티팩트에 기록됩니다.

## 수집 진단

```sh
python -m studio.cli diagnose --channel all
```

GitHub Actions의 수동 실행에서 `diagnose` 모드를 선택할 수도 있습니다. 이 모드는
RSS와 금융 데이터 수집 경로를 조회하며 OpenAI 분석이나 영상 인코딩을 실행하지 않습니다.
수집과 제작을 함께 실행하려면 `live`를 선택하세요.

`state/diagnostics/`에 채널 실행 단위의 JSONL 기록이 생성됩니다. GitHub Actions에서는
실패한 실행에서도 진단 아티팩트를 내려받을 수 있습니다. 기록에는 HTTP 상태 코드,
응답 시간, 시도 번호와 대기 시간, 피드 수신 건수와 채택·제외 사유별 건수, 분석 시작 여부와
실패 단계가 들어갑니다. `STUDIO_DIAGNOSTICS`로 로컬 기록 경로를 변경할 수 있습니다.

- `collection_error`는 수집 단계 실패를 뜻합니다.
- `no_new_information`은 조회한 자료에서 새 브리핑 후보가 발견되지 않은 경우입니다.
- `analysis_error`와 `render_error`는 각각 분석과 제작 단계의 실패입니다.
- `partial_error`는 일부 출처에서 오류가 발생한 경우입니다.

## 경제 브리핑

```sh
python -m studio.cli live --channel market --edition morning
python -m studio.cli live --channel market --edition close
```

GitHub Actions에서 브리핑을 수동으로 실행할 수 있습니다. 오전판은 한국시간 전날
17:00부터 07:30까지, 마감판은 당일 07:30부터 17:00까지의 기사를 조회합니다. 결과물에 `blog.md`가
포함됩니다. 자료 누락이나 네트워크 오류는 실행 이력에 남습니다.

- 매일경제 경제·증권·기업경영, 한국경제 경제·증권·국제, 매일경제TV 증권 RSS를 조회합니다.
  기사 제목은 관련도 확인에 쓰고, 게시물에 관련 링크와 출처를 남깁니다.
- 오전판은 미국 연준 H.10이 해당 시간대에 새로 공표된 경우 원·달러 환율과 실제 관측일로
  카드를 만듭니다. H.10은 주간 발표이며 미국 뉴욕 정오 관측값입니다.
- 마감판은 별도 게시 권한을 확보한 KRX 데이터로 코스피·코스닥·삼성전자·SK하이닉스 당일
  종가를 검증합니다. `KRX_API_KEY`와 공개 가능한 승인 근거인 `STUDIO_KRX_PERMISSION_URL`을
  함께 설정합니다. 휴장일이나 당일 종가가 없는 실행에서는 이전 종가를 사용하지 않습니다.
- `OPENDART_API_KEY`로 삼성전자·SK하이닉스의 직전 달력일 공시 링크를 추가합니다. 공시검색
  API에 접수 시각이 없어 날짜만 표시합니다.
- 분석 및 출처 표시가 승인된 PDF는 `STUDIO_RESEARCH_CONFIG`의 아래 JSON 형식으로 등록합니다.
  `OPENAI_API_KEY`를 설정하면 PDF 앞 세 페이지를 참고해 블로그의 별도 전망 문단을 만들 수
  있습니다. GitHub Actions의 시크릿 이름은 `STUDIO_RESEARCH_CONFIG_JSON`입니다.
- 외국인·기관 수급, 미국 지수·개별주, 유럽 시세와 미국 선물은 적용 가능한 데이터 계약과
  연동이 남아 있습니다. KIND, ECOS, FRED, SEC, BLS의 별도 어댑터도 현재 연결 범위 밖입니다.

```json
[
  {
    "publisher": "증권사명",
    "url": "https://증권사-공식-도메인/보고서.pdf",
    "terms_url": "https://이용-승인-근거",
    "published": "2026-12-01T06:00:00+09:00",
    "automated_access": true,
    "analysis_allowed": true,
    "attribution_allowed": true
  }
]
```

## 첫 장면과 썸네일 사진

`STUDIO_COVERS`에 편집자가 검토한 JSON 목록 경로를 지정합니다. 항목에는 기사 URL인
`article_url`, 사진 유형인 `role` (`person` 또는 `article`), 같은 폴더에 둔 이미지
파일명인 `file`, `studio.models.MediaAsset` 형식의 `asset`이 들어갑니다. `scene`을
생략하면 표지에 적용됩니다. 본문 사진에는 `scene`에 2~9 중 해당 장면 번호를 적으세요.
차트 장면은 전용 차트 레이아웃을 사용합니다.

- 기사 URL이 정확히 일치하는 사진만 선택합니다. 해당 기사에 실제로 등장하는 인물 사진을
  `person`으로 등록하면 기사 대표 사진보다 먼저 검토합니다. 인물이 기사와 관련되는지는
  편집자가 확인합니다.
- 파일은 JPEG, PNG, WebP 정지 이미지로 준비합니다. `asset.sha256`에 확인한 파일의 SHA-256을
  넣고, `source_url`, `rights_holder`, `license`, `license_url`, `checked_at`과 상업적 이용,
  편집 및 초상권 등 추가 권리 확인 결과를 기록합니다. 검토한 파일과 기록은 로컬에 보관합니다.
- 사진은 비율을 유지해 크롭하고 첫 장면과 썸네일의 제목 뒤에 배치합니다. 크레딧은 `caption.txt`와
  `licenses.json`에 기록됩니다. 적합한 사진이 없으면 텍스트 카드를 생성합니다.

관리 화면에서 **첫 장면 사진 등록**을 열면 JSON 작성 없이 승인할 수 있습니다. 기사 URL,
원본 사진, 저작권자 및 라이선스 근거를 입력하고 사진 미리보기와 권리를 확인하세요.
같은 기사와 유형에 새 사진을 등록하면 다음 제작에 적용됩니다. 샘플은 사진이나 크레딧이
바뀌면 새 묶음으로 생성됩니다. 이미 제작한 실제 기사는 중복 생성 방지 기록을 유지합니다.
등록한 파일은 실행 DB 옆의 별도 로컬 SQLite 파일에 저장됩니다. GitHub Actions에서
로컬 사진을 사용하려면 러너에 해당 사진 자료를 별도로 제공해야 합니다.

## 채널별 BGM

기본 음원은 프로그램이 직접 연주합니다. 경제는 느린 건반 아르페지오와 오르간 화음을,
AI는 분명한 리듬의 짧은 코드와 셰이커를 사용합니다. 관리 화면에서
무음도 선택할 수 있습니다.

음악 플러그인에서 만든 곡은 상업 게시 및 영상 동기화가 허용된 파일을 PCM WAV로
내보내고 선택적으로 가져올 수 있습니다. `STUDIO_MUSIC_MANIFEST`에 아래 형식의 로컬 JSON
경로를 지정하세요. WAV는 목록과 같은 폴더에 두고 영상 길이 이상의 파일을 준비합니다.
채널 키는 ai와 market입니다. 목록에 없는 채널은 자체 음원을
사용합니다. 승인 정보는 licenses.json에, 크레딧과 이용 근거는 caption.txt에 남습니다.

```json
{
  "market": {
    "file": "market.wav",
    "sha256": "검토한 WAV 파일의 SHA-256",
    "credit": "곡명 및 제작자",
    "license_url": "해당 음원에 적용되는 이용약관 URL",
    "commercial_use": true,
    "video_sync": true
  }
}
```
