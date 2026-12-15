"""FastAPI app for integration contract v1. Run from backend/:
    python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
"""
from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Callable

from fastapi import FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from .alerts import AlertEngine
from .live import install as install_live
from .config import BACKEND_DIR, Settings
from .dataset import DatasetSchemaError, ReplayRecord, read_replay_jsonl
from .errors import ApiError
from .model_adapter import ModelAdapter, build_adapter
from .replay import ReplayEngine
from .schemas import (AlertsResponse, AssetsResponse, Floor, Health, HistoryResponse, ReplayResponse)
from .store import Store

log = logging.getLogger("tracker")
MOCK_FLOOR_PATH = BACKEND_DIR / "data" / "fixtures" / "floor_illustrative.json"


def _load_floor(path: Path) -> Floor:
    return Floor.model_validate_json(Path(path).read_text(encoding="utf-8"))


def create_app(settings: Settings | None = None,
               adapter_factory: Callable[[Settings, Floor], ModelAdapter] | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        cfg = settings or Settings.from_env()
        logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
        log.info("startup: model_mode=%s dataset=%s", cfg.model_mode, cfg.dataset_path.name)
        mock_floor = _load_floor(MOCK_FLOOR_PATH)  # illustrative geometry, kept separate from real geometry

        floor: Floor | None
        floor_error: str | None = None
        if cfg.model_mode == "mock":
            floor = mock_floor
        else:
            try:
                floor = _load_floor(cfg.floor_path)
                if floor.geometry_source == "illustrative":
                    floor, floor_error = None, "FLOOR_PATH points to illustrative geometry; trained mode needs verified dataset geometry"
            except Exception as exc:
                floor, floor_error = None, f"floor metadata unavailable ({type(exc).__name__})"
            if floor_error:
                log.warning("floor: %s", floor_error)

        records: list[ReplayRecord] = []
        try:
            records = read_replay_jsonl(cfg.dataset_path)
        except (FileNotFoundError, DatasetSchemaError) as exc:
            log.error("dataset unavailable: %s", type(exc).__name__)

        adapter = (adapter_factory or (lambda c, f: build_adapter(c.model_mode, c.model_path, f)))(cfg, mock_floor)
        store = Store(cfg.history_limit, cfg.alert_limit)
        engine = ReplayEngine(records, adapter, store, AlertEngine(cfg.restricted_room_ids),
                              asset_id=cfg.asset_id, floor_id=floor.floor_id if floor else "floor-1",
                              interval_seconds=cfg.replay_interval_seconds)
        app.state.settings, app.state.floor, app.state.floor_error = cfg, floor, floor_error
        app.state.engine, app.state.store, app.state.adapter = engine, store, adapter
        cleanup = asyncio.create_task(app.state.live.cleanup())
        try:
            yield
        finally:
            cleanup.cancel()
            await asyncio.gather(cleanup, return_exceptions=True)
            app.state.live.sessions.clear()
            await engine.shutdown()
            log.info("shutdown complete")

    app = FastAPI(title="6G-Ready Smart Asset Tracker - Backend (PoC)", version="1.0.0", lifespan=lifespan,
                  description="Integration contract v1. Mock mode is ILLUSTRATIVE, not ML inference.")

    # ------------------------------------------------------------ error envelope
    def _err(status: int, code: str, message: str) -> JSONResponse:
        return JSONResponse(status_code=status, content={"error": {"code": code, "message": message}})

    @app.exception_handler(ApiError)
    async def _api_error(_: Request, exc: ApiError):
        return _err(exc.status_code, exc.code, exc.message)

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError):
        parts = [f"{'.'.join(str(p) for p in e.get('loc', []))}: {e.get('msg', 'invalid')}" for e in exc.errors()[:3]]
        return _err(422, "validation_error", "; ".join(parts) or "invalid request")

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException):
        codes = {404: "not_found", 405: "method_not_allowed"}
        return _err(exc.status_code, codes.get(exc.status_code, "http_error"), str(exc.detail))

    @app.exception_handler(Exception)
    async def _unhandled(_: Request, exc: Exception):
        log.error("unhandled error: %s", type(exc).__name__)
        return _err(500, "internal_error", "internal server error")

    # ------------------------------------------------------------ routes
    @app.get("/health", response_model=Health, tags=["health"])
    async def health(request: Request):
        e: ReplayEngine = request.app.state.engine
        ok = e.dataset_ready and e.adapter.ready
        return Health(status="ok" if ok else "degraded", model_mode=e.adapter.mode, dataset_ready=e.dataset_ready)

    @app.get("/api/v1/floor", response_model=Floor, tags=["floor"])
    async def get_floor(request: Request):
        if request.app.state.floor is None:
            raise ApiError(503, "floor_unavailable", request.app.state.floor_error or "floor metadata unavailable")
        return request.app.state.floor

    @app.get("/api/v1/assets", response_model=AssetsResponse, tags=["assets"])
    async def get_assets(request: Request):
        return AssetsResponse(items=request.app.state.store.latest(), replay_status=request.app.state.engine.status)

    @app.get("/api/v1/assets/{asset_id}/history", response_model=HistoryResponse, tags=["assets"])
    async def get_history(asset_id: str, request: Request, limit: int = Query(100, ge=1, le=1000)):
        st: Store = request.app.state.store
        if asset_id != request.app.state.settings.asset_id and not st.knows(asset_id):
            raise ApiError(404, "asset_not_found", f"unknown asset: {asset_id}")
        return HistoryResponse(items=st.history(asset_id, limit))

    @app.get("/api/v1/alerts", response_model=AlertsResponse, tags=["alerts"])
    async def get_alerts(request: Request, limit: int = Query(50, ge=1, le=200)):
        return AlertsResponse(items=request.app.state.store.alerts(limit))

    @app.post("/api/v1/replay/start", response_model=ReplayResponse, tags=["replay"])
    async def replay_start(request: Request):
        return ReplayResponse(replay_status=await request.app.state.engine.start())

    @app.post("/api/v1/replay/stop", response_model=ReplayResponse, tags=["replay"])
    async def replay_stop(request: Request):
        return ReplayResponse(replay_status=await request.app.state.engine.stop())

    @app.post("/api/v1/replay/reset", response_model=ReplayResponse, tags=["replay"])
    async def replay_reset(request: Request):
        return ReplayResponse(replay_status=await request.app.state.engine.reset())

    install_live(app)
    return app


app = create_app()
