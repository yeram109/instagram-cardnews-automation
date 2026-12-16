"""로컬 카드뉴스 웹 서버 (FastAPI)."""

from __future__ import annotations

from pathlib import Path

from dotenv import load_dotenv
from contextlib import asynccontextmanager

from fastapi import Body, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image, UnidentifiedImageError

load_dotenv()

from renderer import IMAGE_EXTS  # noqa: E402
from web import jobs  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = Path(__file__).resolve().parent / "static"
THEMES = ["info", "life", "tech"]
MAX_IMAGE_BYTES = 20 * 1024 * 1024

# StaticFiles 는 마운트 시점에 디렉터리가 있어야 하므로 먼저 만든다
jobs.RUNS_DIR.mkdir(exist_ok=True)


@asynccontextmanager
async def lifespan(app: FastAPI):
    jobs.cleanup_old_runs()
    yield


app = FastAPI(title="카드뉴스 생성기", lifespan=lifespan)

# 캐시 헤더가 없으면 브라우저가 app.js · index.html 을 짐작으로 캐시해 두고,
# 코드를 업데이트한 뒤에도 예전 화면이 새 API 를 부르다 깨진다.
# no-cache 는 매번 서버에 확인만 하라는 뜻이라 바뀌지 않았으면 304 로 끝난다.
NO_CACHE = {"Cache-Control": "no-cache"}


class NoCacheStaticFiles(StaticFiles):
    def file_response(self, *args, **kwargs):
        response = super().file_response(*args, **kwargs)
        response.headers.update(NO_CACHE)
        return response


# 렌더된 HTML이 참조하는 테마 CSS
app.mount("/static/themes", NoCacheStaticFiles(directory=str(ROOT / "themes")), name="themes")
# 잡 산출물 (HTML · 업로드 이미지 · PNG · ZIP)
app.mount("/runs", NoCacheStaticFiles(directory=str(jobs.RUNS_DIR)), name="runs")


VERSIONED_ASSETS = ("style.css", "app.js")


@app.get("/")
def index() -> HTMLResponse:
    # no-cache 헤더가 생기기 전에 받아 둔 app.js 는 브라우저가 서버에 묻지도 않고
    # 계속 쓴다. 주소에 파일 버전을 붙이면 예전 캐시와 다른 주소가 되어 새로 받는다.
    html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
    for name in VERSIONED_ASSETS:
        version = (STATIC_DIR / name).stat().st_mtime_ns
        html = html.replace(f'"/static/{name}"', f'"/static/{name}?v={version}"')
    return HTMLResponse(html, headers=NO_CACHE)


@app.post("/api/jobs")
async def create_job(
    theme: str = Form(...),
    topic: str = Form(...),
    text: str = Form(...),
    use_unsplash: str = Form("false"),
    images: list[UploadFile] = File(default=[]),
) -> JSONResponse:
    if theme not in THEMES:
        raise HTTPException(400, f"테마는 {', '.join(THEMES)} 중 하나여야 합니다.")
    if not topic.strip():
        raise HTTPException(400, "제목을 입력해주세요.")
    if not text.strip():
        raise HTTPException(400, "본문 텍스트를 입력해주세요.")

    job = jobs.create_job(
        theme=theme,
        topic=topic.strip(),
        text=text.strip(),
        use_unsplash=use_unsplash.lower() == "true",
    )

    # 업로드 순서대로 slide1(커버) → slide2 → ... 로 매핑한다
    try:
        slot = 1
        for upload in images:
            if not upload.filename:
                continue
            ext = Path(upload.filename).suffix.lower()
            if ext not in IMAGE_EXTS:
                raise HTTPException(400, f"지원하지 않는 이미지 형식입니다: {upload.filename}")
            data = await upload.read()
            if len(data) > MAX_IMAGE_BYTES:
                raise HTTPException(400, f"이미지가 너무 큽니다 (20MB 초과): {upload.filename}")
            dest = job.images_dir / f"slide{slot}{ext}"
            dest.write_bytes(data)
            try:
                with Image.open(dest) as img:
                    img.verify()
            except (UnidentifiedImageError, OSError):
                raise HTTPException(400, f"이미지를 읽을 수 없습니다: {upload.filename}")
            slot += 1
    except HTTPException:
        jobs.discard_job(job)
        raise

    jobs.submit_generate(job)
    return JSONResponse({"job_id": job.id})


@app.get("/api/jobs/{job_id}")
def job_status(job_id: str) -> JSONResponse:
    job = jobs.get_job(job_id)
    if job is None:
        raise HTTPException(404, "존재하지 않는 작업입니다.")
    return JSONResponse(job.to_dict())


@app.post("/api/jobs/{job_id}/feedback")
def regenerate(job_id: str, feedback: str = Form(...)) -> JSONResponse:
    job = jobs.get_job(job_id)
    if job is None:
        raise HTTPException(404, "존재하지 않는 작업입니다.")
    if job.status in ("running", "exporting"):
        raise HTTPException(409, "이미 작업이 진행 중입니다.")
    if not feedback.strip():
        raise HTTPException(400, "피드백 내용을 입력해주세요.")
    jobs.submit_generate(job, feedback=feedback.strip())
    return JSONResponse({"job_id": job.id})


@app.post("/api/jobs/{job_id}/retry")
def retry(job_id: str) -> JSONResponse:
    """실패한 생성을 같은 입력(업로드한 사진 · 원문 · 직전 피드백)으로 다시 실행한다."""
    job = jobs.get_job(job_id)
    if job is None:
        raise HTTPException(404, "존재하지 않는 작업입니다.")
    if job.status != "error" or job.last_action != "generate":
        raise HTTPException(409, "생성에 실패한 작업만 다시 시도할 수 있습니다.")
    jobs.submit_generate(job, feedback=job.last_feedback)
    return JSONResponse({"job_id": job.id})


@app.post("/api/jobs/{job_id}/text")
def edit_text(job_id: str, payload: dict = Body(...)) -> JSONResponse:
    """편집한 텍스트를 반영해 다시 렌더링한다 (Claude 재호출 없음)."""
    job = jobs.get_job(job_id)
    if job is None:
        raise HTTPException(404, "존재하지 않는 작업입니다.")
    if job.status in ("running", "exporting"):
        raise HTTPException(409, "이미 작업이 진행 중입니다.")

    try:
        jobs.apply_text_edit(job, payload)
    except ValueError as exc:
        raise HTTPException(400, str(exc))

    return JSONResponse(job.to_dict())


@app.post("/api/jobs/{job_id}/images")
def reorder_images(job_id: str, payload: dict = Body(...)) -> JSONResponse:
    """이미지가 있는 슬라이드끼리 사진을 맞바꿔 다시 렌더링한다 (텍스트는 그대로)."""
    job = jobs.get_job(job_id)
    if job is None:
        raise HTTPException(404, "존재하지 않는 작업입니다.")
    if job.status in ("running", "exporting"):
        raise HTTPException(409, "이미 작업이 진행 중입니다.")

    try:
        jobs.reorder_images(job, payload.get("order"))
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    except (OSError, RuntimeError) as exc:
        raise HTTPException(500, f"사진 순서를 바꾸지 못했습니다 (원래 순서로 되돌렸습니다): {exc}")

    return JSONResponse(job.to_dict())


@app.post("/api/jobs/{job_id}/export")
def export(job_id: str, request: Request) -> JSONResponse:
    job = jobs.get_job(job_id)
    if job is None:
        raise HTTPException(404, "존재하지 않는 작업입니다.")
    if job.status != "ready":
        raise HTTPException(409, "아직 미리보기가 준비되지 않았습니다.")
    base_url = str(request.base_url).rstrip("/")
    jobs.submit_export(job, base_url)
    return JSONResponse({"job_id": job.id})


# 프런트엔드 정적 파일 (마운트 순서상 마지막에 둔다)
app.mount("/static", NoCacheStaticFiles(directory=str(STATIC_DIR)), name="static")
