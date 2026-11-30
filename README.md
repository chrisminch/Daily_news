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

`STUDIO_MEDIA_TEST=1`을 환경 변수로 설정해 pytest를 실행하면 5개 채널을 실제 FFmpeg로 인코딩하고 ffprobe로 검사합니다. `STUDIO_TEST_OUTPUT=output/samples`를 추가로 설정하면 영상과 관련 파일이 지정된 경로에 남습니다. CLI의 `--duration`은 기본 25초이며 10, 15, 30초도 선택할 수 있습니다. 25초 영상의 세 장면은 각각 7초, 10초, 8초입니다.

## 구성과 연결 범위

- `studio.collect`는 공식 AI RSS/Atom의 게시 시각 및 출처를 검사합니다. 라이브 피드는 배포 환경의 접근 조건에 따라 실패할 수 있습니다. Anthropic, 경제 시황, 러닝, 캠핑, 여행의 라이브 데이터 어댑터는 제공업체의 API 및 게시 권한 확인이 필요합니다. 이들 채널은 샘플 모드를 제공하고 라이브 실행에서는 연결 오류를 반환합니다.
- `studio.llm`은 OpenAI Structured Outputs 및 Pydantic 검증을 사용합니다. `OPENAI_API_KEY`를 로컬 .env 또는 GitHub Secrets에 등록하세요. 모델별 단가를 직접 설정하면 추정 비용을 기록합니다.
- `studio.licenses`는 사람이 확인한 미디어 권리 기록을 검증합니다. 외부 미디어 다운로드와 영상 합성은 아직 연결되지 않았으며 현재 카드와 음원은 프로그램에서 생성합니다.
- `studio.state`는 SQLite에 실행, 사용량, 승인 및 중복 기록을 저장합니다. 현재 제작물에는 게시글, 출처 및 라이선스 JSON, PNG 카드와 썸네일, SRT, 보고서, MP4가 포함됩니다.

## 첫 장면과 썸네일 사진

`STUDIO_COVERS`에 편집자가 검토한 JSON 목록 경로를 지정합니다. 항목에는 기사 URL인
`article_url`, 사진 유형인 `role` (`person` 또는 `article`), 같은 폴더에 둔 이미지
파일명인 `file`, `studio.models.MediaAsset` 형식의 `asset`이 들어갑니다.

- 기사 URL이 정확히 일치하는 사진만 선택합니다. 해당 기사에 실제로 등장하는 인물 사진을
  `person`으로 등록하면 기사 대표 사진보다 먼저 검토합니다. 인물이 기사와 관련되는지는
  편집자가 확인합니다.
- 파일은 JPEG, PNG, WebP 정지 이미지로 준비합니다. `asset.sha256`에 확인한 파일의 SHA-256을
  넣고, `source_url`, `rights_holder`, `license`, `license_url`, `checked_at`과 상업적 이용,
  편집 및 초상권 등 추가 권리 확인 결과를 기록합니다. 검토한 파일과 기록은 로컬에 보관합니다.
- 사진은 첫 장면과 썸네일에 비율을 유지해 배치합니다. 크레딧은 `caption.txt`와
  `licenses.json`에 기록됩니다. 적합한 사진이 없으면 텍스트 카드를 생성합니다.

관리 화면에서 **첫 장면 사진 등록**을 열면 JSON 작성 없이 승인할 수 있습니다. 기사 URL,
원본 사진, 저작권자 및 라이선스 근거를 입력하고 사진 미리보기와 권리를 확인하세요.
같은 기사와 유형에 새 사진을 등록하면 다음 제작에 적용됩니다. 샘플은 사진이나 크레딧이
바뀌면 새 묶음으로 생성됩니다. 이미 제작한 실제 기사는 중복 생성 방지 기록을 유지합니다.
등록한 파일은 실행 DB 옆의 별도 로컬 SQLite 파일에 저장됩니다. GitHub Actions에서
로컬 사진을 사용하려면 러너에 해당 사진 자료를 별도로 제공해야 합니다.

## 채널별 BGM

기본 음원은 프로그램이 직접 연주합니다. 경제는 느린 건반 아르페지오와 오르간 화음을,
러닝·캠핑·여행은 채널별 템포의 짧은 코드와 셰이커 리듬을 사용합니다. 관리 화면에서
무음도 선택할 수 있습니다.

음악 플러그인에서 만든 곡은 상업 게시 및 영상 동기화가 허용된 파일을 PCM WAV로
내보내고 선택적으로 가져올 수 있습니다. `STUDIO_MUSIC_MANIFEST`에 아래 형식의 로컬 JSON
경로를 지정하세요. WAV는 목록과 같은 폴더에 두고 영상 길이 이상의 파일을 준비합니다.
채널 키는 ai, market, running, camping, travel입니다. 목록에 없는 채널은 자체 음원을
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
