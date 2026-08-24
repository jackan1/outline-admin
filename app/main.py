from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import router
from app.config import get_settings
from app.db import init_db

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("outline-admin")


@asynccontextmanager
async def lifespan(_: FastAPI):
    await init_db()
    yield


app = FastAPI(title="Outline Admin", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(router)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


def _mount_frontend(application: FastAPI) -> None:
    from fastapi.responses import FileResponse, RedirectResponse
    from fastapi.staticfiles import StaticFiles

    s = get_settings()
    dist = os.path.abspath(s.frontend_dist)
    index_html = os.path.join(dist, "index.html")
    if not os.path.isfile(index_html):
        @application.get("/", include_in_schema=False)
        async def root_redirect():  # type: ignore[no-untyped-def]
            return RedirectResponse("http://localhost:5173")
        return

    assets_dir = os.path.join(dist, "assets")
    if os.path.isdir(assets_dir):
        application.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

    @application.get("/{full_path:path}", include_in_schema=False)
    async def spa(full_path: str):  # type: ignore[no-untyped-def]
        candidate = os.path.realpath(os.path.join(dist, full_path))
        if (
            full_path
            and candidate.startswith(dist + os.sep)
            and os.path.isfile(candidate)
        ):
            return FileResponse(candidate)
        return FileResponse(index_html)


_mount_frontend(app)
