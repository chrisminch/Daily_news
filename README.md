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

`STUDIO_MEDIA_TEST=1`을 환경 변수로 설정해 pytest를 실행하면 5개 채널을 실제 FFmpeg로 인코딩하고 ffprobe로 검사합니다. `STUDIO_TEST_OUTPUT=output/samples`를 추가로 설정하면 영상과 관련 파일이 지정된 경로에 남습니다. CLI의 `--duration`은 10, 15, 30초를 지원합니다.

## 구성과 연결 범위

- `studio.collect`는 공식 AI RSS/Atom의 게시 시각 및 출처를 검사합니다. 라이브 피드는 배포 환경의 접근 조건에 따라 실패할 수 있습니다. Anthropic, 경제 시황, 러닝, 캠핑, 여행의 라이브 데이터 어댑터는 제공업체의 API 및 게시 권한 확인이 필요합니다. 이들 채널은 샘플 모드를 제공하고 라이브 실행에서는 연결 오류를 반환합니다.
- `studio.llm`은 OpenAI Structured Outputs 및 Pydantic 검증을 사용합니다. `OPENAI_API_KEY`를 로컬 .env 또는 GitHub Secrets에 등록하세요. 모델별 단가를 직접 설정하면 추정 비용을 기록합니다.
- `studio.licenses`는 사람이 확인한 미디어 권리 기록을 검증합니다. 외부 미디어 다운로드와 영상 합성은 아직 연결되지 않았으며 현재 카드와 음원은 프로그램에서 생성합니다.
- `studio.state`는 SQLite에 실행, 사용량, 승인 및 중복 기록을 저장합니다. 현재 제작물에는 게시글, 출처 및 라이선스 JSON, PNG 카드와 썸네일, SRT, 보고서, MP4가 포함됩니다.
