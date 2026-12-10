"""FastAPI app: live MJPEG video, event stream, entry log API and the dashboard page."""

from __future__ import annotations

import asyncio
import json
import queue
import time
from collections.abc import AsyncIterator
from pathlib import Path

import cv2
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, Response, StreamingResponse
from pydantic import BaseModel

from vision_ai.engine import Engine
from vision_ai.locker import LockConfig
from vision_ai.source import check_source
from vision_ai.store import EntryStore

STATIC = Path(__file__).resolve().parent / "static"


class SourceBody(BaseModel):
    source: str


class SettingsBody(BaseModel):
    min_reads: int | None = None
    cooldown_s: float | None = None
    min_confidence: float | None = None
    require_valid: bool | None = None


def _start_of_day() -> float:
    t = time.localtime()
    return time.mktime((t.tm_year, t.tm_mon, t.tm_mday, 0, 0, 0, 0, 0, -1))


def create_app(engine: Engine, store: EntryStore) -> FastAPI:
    app = FastAPI(title="VISION AI", version="0.1.0")

    @app.get("/", response_class=HTMLResponse)
    def index() -> str:
        return (STATIC / "index.html").read_text(encoding="utf-8")

    @app.get("/api/status")
    def status() -> dict:
        src = engine.source.status() if engine.source else None
        cfg = engine.locker.config
        return {
            "camera": src.__dict__ if src else None,
            "engine": {
                "infer_ms": round(engine.stats.infer_ms, 1),
                "detect_fps": round(engine.stats.detect_fps, 1),
                "reads": engine.stats.reads,
                "last_read": engine.stats.last_read,
                "uptime_s": int(time.time() - engine.stats.started),
            },
            "settings": {
                "min_reads": cfg.min_reads,
                "cooldown_s": cfg.cooldown_s,
                "min_confidence": cfg.min_confidence,
                "require_valid": cfg.require_valid,
            },
        }

    @app.get("/api/entries")
    def entries(limit: int = 100, q: str = "") -> list[dict]:
        return store.list(limit=limit, query=q)

    @app.get("/api/entries.csv")
    def entries_csv() -> Response:
        return Response(
            store.to_csv(),
            media_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="vision-ai-entries.csv"'},
        )

    @app.get("/api/stats")
    def stats() -> dict:
        return store.stats(_start_of_day())

    @app.post("/api/source")
    def set_source(body: SourceBody) -> dict:
        if not body.source.strip():
            raise HTTPException(400, "Enter a camera address.")
        engine.set_source(body.source.strip())
        return {"ok": True, "label": engine.source.label if engine.source else ""}

    @app.post("/api/source/test")
    async def test_source(body: SourceBody) -> dict:
        if not body.source.strip():
            raise HTTPException(400, "Enter a camera address.")
        return await asyncio.to_thread(check_source, body.source.strip())

    @app.post("/api/settings")
    def settings(body: SettingsBody) -> dict:
        cfg: LockConfig = engine.locker.config
        if body.min_reads is not None:
            cfg.min_reads = max(1, min(body.min_reads, 10))
        if body.cooldown_s is not None:
            cfg.cooldown_s = max(0.0, min(body.cooldown_s, 3600.0))
        if body.min_confidence is not None:
            cfg.min_confidence = max(0.0, min(body.min_confidence, 1.0))
        if body.require_valid is not None:
            cfg.require_valid = body.require_valid
        return {"ok": True}

    @app.delete("/api/entries")
    def clear_entries() -> dict:
        store.clear()
        return {"ok": True}

    @app.get("/snapshots/{name}")
    def snapshot(name: str) -> FileResponse:
        path = (engine.snapshot_dir / Path(name).name).resolve()
        if engine.snapshot_dir.resolve() not in path.parents or not path.is_file():
            raise HTTPException(404, "Snapshot not found")
        return FileResponse(path, media_type="image/jpeg")

    @app.get("/video")
    async def video() -> StreamingResponse:
        async def frames() -> AsyncIterator[bytes]:
            while True:
                frame = await asyncio.to_thread(engine.frame_with_overlay)
                if frame is None:
                    await asyncio.sleep(0.2)
                    continue
                h, w = frame.shape[:2]
                if w > 960:
                    frame = cv2.resize(frame, (960, int(h * 960 / w)))
                ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 75])
                if ok:
                    yield b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + buf.tobytes() + b"\r\n"
                await asyncio.sleep(1 / 15)

        return StreamingResponse(frames(), media_type="multipart/x-mixed-replace; boundary=frame")

    @app.get("/events")
    async def events() -> StreamingResponse:
        q = engine.subscribe()

        async def stream() -> AsyncIterator[str]:
            try:
                yield "retry: 2000\n\n"
                idle = 0.0
                while True:
                    try:
                        event = q.get_nowait()
                    except queue.Empty:
                        await asyncio.sleep(0.25)
                        idle += 0.25
                        if idle >= 15:
                            idle = 0
                            yield ": ping\n\n"
                        continue
                    idle = 0
                    yield f"data: {json.dumps(event)}\n\n"
            finally:
                engine.unsubscribe(q)

        return StreamingResponse(stream(), media_type="text/event-stream")

    return app
