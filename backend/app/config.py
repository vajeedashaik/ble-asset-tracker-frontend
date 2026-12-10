"""Runtime configuration (environment variables / .env). No secrets are used."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent


def _resolve(p: str) -> Path:
    path = Path(p)
    return path if path.is_absolute() else BACKEND_DIR / path


@dataclass(frozen=True)
class Settings:
    dataset_path: Path
    floor_path: Path
    model_mode: str = "mock"            # "mock" | "trained"
    model_path: Path | None = None      # only used when model_mode == "trained"
    replay_interval_seconds: float = 2.0
    history_limit: int = 1000
    alert_limit: int = 200
    restricted_room_ids: frozenset[str] = field(default_factory=frozenset)
    asset_id: str = "demo-01"

    @staticmethod
    def from_env() -> "Settings":
        load_dotenv(BACKEND_DIR / ".env", override=False)
        mode = os.getenv("MODEL_MODE", "mock").strip().lower()
        if mode not in ("mock", "trained"):
            raise ValueError("MODEL_MODE must be 'mock' or 'trained'")
        model_path = os.getenv("MODEL_PATH", "").strip()
        restricted = frozenset(
            r.strip() for r in os.getenv("RESTRICTED_ROOM_IDS", "").split(",") if r.strip()
        )
        s = Settings(
            dataset_path=_resolve(os.getenv("DATASET_PATH", "data/fixtures/replay_fixture.jsonl")),
            floor_path=_resolve(os.getenv("FLOOR_PATH", "data/fixtures/floor_illustrative.json")),
            model_mode=mode,
            model_path=_resolve(model_path) if model_path else None,
            replay_interval_seconds=float(os.getenv("REPLAY_INTERVAL_SECONDS", "2")),
            history_limit=int(os.getenv("HISTORY_LIMIT", "1000")),
            alert_limit=int(os.getenv("ALERT_LIMIT", "200")),
            restricted_room_ids=restricted,
            asset_id=os.getenv("ASSET_ID", "demo-01").strip() or "demo-01",
        )
        if s.replay_interval_seconds < 0 or s.history_limit < 1 or s.alert_limit < 1:
            raise ValueError("REPLAY_INTERVAL_SECONDS must be >= 0; HISTORY_LIMIT and ALERT_LIMIT >= 1")
        return s
