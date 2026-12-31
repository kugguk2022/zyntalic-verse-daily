"""Serve the Zyntalic launcher, the A/B Lab (/astra/) and the Verse (/verse/).

Live agent replies come from verse_live.py (HF Inference, Space secret HF_TOKEN, capped).
The Verse files live in verse_site/ and are deployed from GitHub
(kugguk2022/zyntalic-verse-daily, workflow deploy-space). Its daily evolution is read
by the browser from the dataset kugguk/zyntalic-verse-archive, so it changes without
redeploys. If verse_site/ is missing, Verse links forward to the lab.
"""

import json
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

import gradio as gr
import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

import verse_live
from app import demo

ROOT = Path(__file__).resolve().parent
VERSE = ROOT / "verse_site"
HAS_VERSE = (VERSE / "verse" / "index.html").is_file()
server = FastAPI(title="Zyntalic Dual")


@server.middleware("http")
async def audit_api(request: Request, call_next):
    path = request.url.path
    group = {"/api/verse/turn": "verse.turn", "/api/verse/status": "verse.status"}.get(path)
    if not group and path.startswith("/astra/"):
        group = "lab"
    if not group and path.startswith("/api/"):
        group = "other.api"
    if not group:
        return await call_next(request)
    started = time.monotonic()
    event = {"event": "dual.http", "id": uuid.uuid4().hex, "route": group,
             "utc": datetime.now(timezone.utc).isoformat(), "status": 500,
             "method": request.method if request.method in ("GET", "POST", "OPTIONS") else "other"}
    request.state.audit = event
    try:
        response = await call_next(request)
        response.headers["X-Dual-Request-ID"] = event["id"]
        event["status"] = response.status_code
        return response
    finally:
        event["ms_to_headers"] = round((time.monotonic() - started) * 1000)
        print(json.dumps(event), flush=True)


@server.get("/", include_in_schema=False)
def launcher():
    page = "launcher.html" if HAS_VERSE else "launcher-lab-only.html"
    if not (ROOT / page).is_file():
        page = "launcher.html"
    return FileResponse(ROOT / page, media_type="text/html")


@server.get("/launcher-art.webp", include_in_schema=False)
def launcher_art():
    return FileResponse(ROOT / "launcher-art.webp", media_type="image/webp")


@server.get("/zebracorn-mark.svg", include_in_schema=False)
def zebracorn_mark():
    return FileResponse(ROOT / "zebracorn-mark.svg", media_type="image/svg+xml")


@server.get("/astra", include_in_schema=False)
def astra_slash():
    return RedirectResponse("./astra/", status_code=308)


@server.get("/api/verse/status", include_in_schema=False)
def verse_status():
    return verse_live.BUDGET.status()


@server.post("/api/verse/turn", include_in_schema=False)
async def verse_turn(request: Request):
    try:
        raw = bytearray()
        async for chunk in request.stream():
            if len(raw) + len(chunk) > 160_000:
                return JSONResponse({"detail": "request too large"}, status_code=413)
            raw.extend(chunk)
        body = json.loads(raw)
    except (ValueError, RecursionError):
        return JSONResponse({"detail": "invalid JSON"}, status_code=400)
    ip = verse_live.client_ip(request.headers.get("x-forwarded-for"), request.client.host if request.client else None)
    prompt = body.get("prompt") if isinstance(body, dict) else None
    try:
        from starlette.concurrency import run_in_threadpool
        return await run_in_threadpool(verse_live.turn, prompt, ip, audit=request.state.audit)
    except verse_live.BadRequest as e:
        return JSONResponse({"detail": str(e)}, status_code=400)
    except verse_live.LimitReached as e:
        return JSONResponse({"detail": str(e)}, status_code=429)
    except verse_live.ProviderDown as e:        # an outage: the page stops asking and evolves locally
        return JSONResponse({"detail": str(e), "code": "provider_down"}, status_code=503)
    except verse_live.Upstream as e:            # one unusable reply: the page retries next turn
        return JSONResponse({"detail": str(e), "code": "bad_reply"}, status_code=502)


@server.get("/verse", include_in_schema=False)
def verse_slash(request: Request):
    query = f"?{request.url.query}" if request.url.query else ""
    return RedirectResponse(("/verse/" if HAS_VERSE else "/astra/") + query, status_code=307)


if HAS_VERSE:
    server.mount("/verse", StaticFiles(directory=VERSE / "verse", html=True), name="verse")
    if (VERSE / "sample").is_dir():
        server.mount("/sample", StaticFiles(directory=VERSE / "sample"), name="sample")
else:
    @server.get("/verse/", include_in_schema=False)
    def verse_missing():
        return RedirectResponse("/astra/", status_code=307)


server = gr.mount_gradio_app(server, demo, path="/astra", ssr_mode=False)

if __name__ == "__main__":
    uvicorn.run(server, host="0.0.0.0", port=7860, access_log=False)
