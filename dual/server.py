"""Serve the Zyntalic launcher, the A/B Lab (/astra/) and the Verse (/verse/).

The Verse files live in verse_site/ and are deployed from GitHub
(kugguk2022/zyntalic-verse-daily, workflow deploy-space). Its daily evolution is read
by the browser from the dataset kugguk/zyntalic-verse-archive, so it changes without
redeploys. If verse_site/ is missing, Verse links forward to the lab.
"""

from pathlib import Path

import gradio as gr
import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from app import demo

ROOT = Path(__file__).resolve().parent
VERSE = ROOT / "verse_site"
HAS_VERSE = (VERSE / "verse" / "index.html").is_file()
server = FastAPI(title="Zyntalic Dual")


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
    uvicorn.run(server, host="0.0.0.0", port=7860)
