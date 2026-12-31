from __future__ import annotations

import threading
from typing import Any

import uvicorn
from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from collector import collect_and_store, reparse_all_posts
from config import DOCS_DIR, WEB_HOST, WEB_PORT
from db import build_analytics_payload, init_db
from exporter import export_dashboard_json, sync_to_github

app = FastAPI(title="清艙機票追蹤與降價趨勢報表", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

_crawl_lock = threading.Lock()


@app.on_event("startup")
def _startup() -> None:
    init_db()


@app.get("/api/status")
def api_status() -> dict[str, Any]:
    return {
        "mode": "local_live",
        "busy": _crawl_lock.locked(),
    }


@app.get("/api/dashboard")
def api_dashboard() -> dict[str, Any]:
    return build_analytics_payload()


@app.post("/api/crawl/latest")
def api_crawl_latest(push: bool = Query(default=False)) -> dict[str, Any]:
    if not _crawl_lock.acquire(blocking=False):
        return {"status": "busy", "message": "目前正在執行抓取任務，請稍候..."}
    try:
        crawl_res = collect_and_store(mode="latest")
        export_res = export_dashboard_json()
        sync_res = sync_to_github() if push else {"status": "skipped"}
        return {"crawl": crawl_res, "export": export_res, "github_sync": sync_res}
    finally:
        _crawl_lock.release()


@app.post("/api/crawl/backfill")
def api_crawl_backfill(
    max_rounds: int = Query(default=15, ge=3, le=60),
    target_days: int = Query(default=30, ge=3, le=180),
    push: bool = Query(default=False),
) -> dict[str, Any]:
    if not _crawl_lock.acquire(blocking=False):
        return {"status": "busy", "message": "目前正在執行抓取任務，請稍候..."}
    try:
        crawl_res = collect_and_store(mode="backfill", max_rounds=max_rounds, target_days=target_days)
        export_res = export_dashboard_json()
        sync_res = sync_to_github() if push else {"status": "skipped"}
        return {"crawl": crawl_res, "export": export_res, "github_sync": sync_res}
    finally:
        _crawl_lock.release()


@app.post("/api/reparse")
def api_reparse() -> dict[str, Any]:
    res = reparse_all_posts()
    export_res = export_dashboard_json()
    return {"reparse": res, "export": export_res}


@app.post("/api/sync-github")
def api_sync_github() -> dict[str, Any]:
    export_res = export_dashboard_json()
    sync_res = sync_to_github()
    return {"export": export_res, "github_sync": sync_res}


@app.get("/")
def serve_index() -> FileResponse:
    return FileResponse(DOCS_DIR / "index.html")


# Serve docs/ assets (styles.css, app.js, data/dashboard.json)
DOCS_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/", StaticFiles(directory=str(DOCS_DIR), html=True), name="docs")


if __name__ == "__main__":
    uvicorn.run("app:app", host=WEB_HOST, port=WEB_PORT, reload=False)
