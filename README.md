# Instagram Card News Automation

원문 글을 넣으면 인스타그램 카드뉴스(1080×1350 PNG 7~8장)를 만들어 주는 도구입니다.
서포터즈 활동으로 매주 카드뉴스를 올려야 해서, 글 요약부터 디자인 · 캡처까지 반복되는 작업을 자동화하려고 만들었습니다.

Claude Code CLI가 슬라이드 문구를 쓰고, Jinja2 HTML 템플릿으로 렌더링한 뒤, Playwright로 PNG를 캡처합니다.

<br>

![웹 UI 데모 — 사진 업로드, 테마 · 내용 입력, 생성, 커버와 2번 사진 맞바꾸기](assets/demo.gif)

<sub>사진을 올리고 내용을 넣어 생성한 뒤, 커버와 2번 슬라이드의 사진을 맞바꾸는 장면입니다. 실제로는 Claude가 문구를 쓰는 데 20~40초 걸리는데, 녹화에서는 이 대기 시간을 줄였습니다.</sub>

<br>

> 실제로 올린 카드뉴스 — 테마 `tech` / 주제: AWS 기업탐방 2탄

| 커버 | 본문 1 | 본문 2 | 본문 3 |
|------|--------|--------|--------|
| ![slide_01](assets/slide_01.jpg) | ![slide_02](assets/slide_02.jpg) | ![slide_03](assets/slide_03.jpg) | ![slide_04](assets/slide_04.jpg) |

| 본문 4 | 본문 5 | 요약 | CTA |
|--------|--------|------|-----|
| ![slide_05](assets/slide_05.jpg) | ![slide_06](assets/slide_06.jpg) | ![slide_07](assets/slide_07.jpg) | ![slide_08](assets/slide_08.jpg) |

사진이 있는 슬라이드는 사진을 카드 전면에 깔고, 사진이 없는 본문 5는 텍스트 전용 레이아웃으로 만들어집니다.

<br>

## 주요 기능

- **슬라이드 문구 자동 생성** — 원문을 분석해 커버 훅 문구 · 본문 · 요약을 JSON으로 생성하고, 분량에 따라 본문 장수(4~5장)도 정합니다.
- **로컬 웹 UI** — 이미지 업로드 · 테마 선택 · 미리보기 · 텍스트 직접 수정 · 이미지 순서 바꾸기 · ZIP 다운로드를 브라우저 한 화면에서 처리합니다.
- **피드백 재생성** — 미리보기를 보고 "더 짧게" 같은 피드백을 주면 Claude가 반영해 다시 씁니다.
- **이미지 비율별 레이아웃 자동 선택** — 가로 사진은 밴드형, 세로 · 정방형 사진은 전면 배경형으로 배치합니다. 휴대폰 사진의 EXIF 회전도 반영합니다.
- **Unsplash 이미지 자동 삽입** — 이미지가 없는 슬라이드는 Claude가 만든 검색어로 Unsplash에서 채울 수 있습니다.
- **테마 3종** — `info` (딥 퍼플) / `life` (웜 코럴) / `tech` (나이트 블루)
- **CLI 모드** — 웹 UI 없이 터미널에서 생성 → 미리보기 → PNG 변환까지 할 수 있습니다.

<br>

## 동작 방식

```
원문 텍스트 ─┐
             ▼
  [generator.py]      Claude Code CLI 호출 → 슬라이드 문구 JSON
             │
             ▼
  [image_fetcher.py]  직접 넣은 이미지 우선, 빈 슬라이드는 Unsplash 검색
             │
             ▼
  [renderer.py]       이미지 비율로 레이아웃 선택 → Jinja2 템플릿 + 테마 CSS → 슬라이드별 HTML
             │
             ▼
  미리보기 · 피드백 재생성 · 텍스트 직접 수정
             │
             ▼
  [capture.py]        Playwright(Chromium)로 1080×1350 PNG 캡처
```

웹 UI(`web/`)는 같은 모듈을 FastAPI 서버에서 호출합니다. 작업마다 `runs/<작업ID>/` 폴더를 따로 쓰고, Claude 호출과 PNG 캡처는 워커 스레드 하나에서 차례로 실행됩니다.

**기술 스택** — Python · Claude Code CLI · Jinja2 · Playwright · Pillow · FastAPI · Vanilla JS

<br>

## 빠른 시작

[Claude Code CLI](https://github.com/anthropics/claude-code)가 설치되어 로그인된 상태여야 합니다.

```bash
pip install -r requirements.txt
playwright install chromium
python run_web.py
```

브라우저에서 `http://127.0.0.1:8000` 이 열립니다. CLI 사용법, Unsplash 설정, 이미지 · 레이아웃 규칙은 **[사용 가이드](docs/USAGE.md)** 에 있습니다.

<br>

## 테마

| `info` | `life` | `tech` |
|--------|--------|--------|
| ![info](assets/theme_info.jpg) | ![life](assets/theme_life.jpg) | ![tech](assets/theme_tech.jpg) |
| 딥 퍼플 #1A1A2E / #7F77DD | 웜 코럴 #FFF8F5 / #D85A30 | 나이트 블루 #0F1923 / #378ADD |

<br>

## 프로젝트 구조

```
.
├── main.py            # CLI 진입점
├── run_web.py         # 웹 UI 로컬 서버 실행
├── generator.py       # Claude Code CLI로 슬라이드 문구 생성
├── image_fetcher.py   # Unsplash 이미지 다운로드
├── renderer.py        # 레이아웃 선택 + Jinja2 HTML 렌더링
├── capture.py         # Playwright PNG 캡처
├── web/
│   ├── app.py         # FastAPI 라우트 (업로드 · 생성 · 텍스트 수정 · 내보내기)
│   ├── jobs.py        # 작업 저장소 + 워커 스레드
│   └── static/        # 프런트엔드 (index.html · app.js · style.css)
├── templates/         # 슬라이드 HTML 템플릿 (cover · body · summary · cta)
├── themes/            # 테마별 CSS 변수 (info · life · tech)
├── assets/            # README 미리보기 이미지 · 데모 GIF
├── docs/
│   ├── USAGE.md       # 사용 가이드
│   └── original-spec.md  # 개발 전 초기 기획서
└── requirements.txt
```

실행 중에 생기는 `images/`, `output/`, `runs/`, `.env` 는 git에 포함되지 않습니다.

<br>

## 개발 기록

- **2026.06** — CLI 파이프라인 (Claude 문구 생성 → HTML → PNG), 테마 3종, 피드백 재생성, Unsplash 연동
- **2026.08** — 가로 사진용 밴드 레이아웃
- **2026.09** — 로컬 웹 UI, 휴대폰 사진 EXIF 회전 반영
- **2026.10** — 미리보기에서 텍스트 직접 수정
- **2026.12** — 미리보기에서 슬라이드끼리 사진 맞바꾸기, 포트폴리오용 코드 · 문서 정리

처음 계획과 실제 구현이 어떻게 달라졌는지는 [초기 기획서](docs/original-spec.md) 맨 위에 정리해 두었습니다.
