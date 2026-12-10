"""Dataset audit, canonical preparation and replay-input loading.

Design rules (from the spec): never impute/scale/augment; never invent timestamps, sessions or
trajectories; flag suspicious values instead of silently dropping; keep ground-truth labels
separate from inference features; keep source row references; raw files are only ever read.
"""
from __future__ import annotations

import hashlib
import json
import math
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd
from pydantic import BaseModel, ConfigDict, field_validator

from .schemas import validate_rssi_map, validate_utc_iso

DEFAULT_RSSI_RANGE = (-127.0, -1.0)
_EMPTY_TOKENS = {"", "nan", "null", "none", "na", "n/a"}


class DatasetSchemaError(ValueError):
    """Raised when the raw file does not match the declared source-column mapping."""


class ReplayRecord(BaseModel):
    """One canonical replay sample. true_* are evaluation labels and must never reach the model."""
    model_config = ConfigDict(extra="forbid")
    sample_id: str
    source_timestamp: str | None = None
    source_device_id: str | None = None
    session_id: str | None = None
    rssi: dict[str, float | None]
    true_x: float | None = None
    true_y: float | None = None
    true_room_id: str | None = None
    source_row: list[int]

    @field_validator("rssi")
    @classmethod
    def _rssi(cls, v):
        return validate_rssi_map(v)

    @field_validator("source_timestamp")
    @classmethod
    def _ts(cls, v):
        return None if v is None else validate_utc_iso(v)

    @field_validator("true_x", "true_y")
    @classmethod
    def _lbl(cls, v):
        if v is not None and not math.isfinite(v):
            raise ValueError("label must be finite")
        return v


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_table(path: Path) -> pd.DataFrame:
    """Read a raw table as strings (no silent coercion). CSV/TSV/TXT, or XLSX if openpyxl exists."""
    suffix = path.suffix.lower()
    if suffix in (".csv", ".txt"):
        return pd.read_csv(path, dtype=str, keep_default_na=False)
    if suffix == ".tsv":
        return pd.read_csv(path, sep="\t", dtype=str, keep_default_na=False)
    if suffix in (".xlsx", ".xls"):
        try:
            return pd.read_excel(path, dtype=str, keep_default_na=False)
        except ImportError as exc:
            raise DatasetSchemaError("reading Excel needs openpyxl (pip install openpyxl)") from exc
    raise DatasetSchemaError(f"unsupported file type: {suffix}")


# ---------------------------------------------------------------- mapping

def load_mapping(path: Path) -> dict[str, Any]:
    with open(path, encoding="utf-8") as f:
        m = json.load(f)
    fmt = m.get("format", "wide")
    if fmt not in ("wide", "long"):
        raise DatasetSchemaError("mapping.format must be 'wide' or 'long'")
    if fmt == "wide" and not m.get("anchor_columns"):
        raise DatasetSchemaError("wide mapping needs 'anchor_columns' {anchor_id: column}")
    if fmt == "long":
        for k in ("observation_column", "anchor_column", "rssi_column"):
            if not m.get(k):
                raise DatasetSchemaError(f"long mapping needs '{k}'")
    m.setdefault("missing_sentinels", [])
    m.setdefault("rssi_valid_range", list(DEFAULT_RSSI_RANGE))
    return m


def _required_columns(m: dict[str, Any]) -> list[str]:
    cols: list[str] = []
    if m["format"] == "wide":
        cols += list(m["anchor_columns"].values())
    else:
        cols += [m["observation_column"], m["anchor_column"], m["rssi_column"]]
    for key in ("timestamp_column", "device_column", "session_column", "sample_id_column"):
        if m.get(key):
            cols.append(m[key])
    cols += [c for c in (m.get("label_columns") or {}).values() if c]
    return cols


# ---------------------------------------------------------------- value normalisation

class _Issues:
    def __init__(self) -> None:
        self.rssi: Counter[str] = Counter()
        self.rssi_examples: dict[str, list[str]] = {}
        self.timestamp_invalid = 0
        self.label_invalid = 0

    def rssi_issue(self, kind: str, raw: str) -> None:
        self.rssi[kind] += 1
        ex = self.rssi_examples.setdefault(kind, [])
        if len(ex) < 5 and raw not in ex:
            ex.append(raw)


def normalize_rssi(raw: str, m: dict[str, Any], issues: _Issues | None = None) -> float | None:
    """Return dBm or None. Sentinel -> None (documented), invalid/out-of-range -> None (counted)."""
    s = str(raw).strip()
    if s.lower() in _EMPTY_TOKENS:
        if issues:
            issues.rssi_issue("empty", s)
        return None
    try:
        v = float(s)
    except ValueError:
        if issues:
            issues.rssi_issue("non_numeric", s)
        return None
    if not math.isfinite(v):
        if issues:
            issues.rssi_issue("non_finite", s)
        return None
    if v in [float(x) for x in m["missing_sentinels"]]:
        if issues:
            issues.rssi_issue("sentinel", s)
        return None
    lo, hi = m["rssi_valid_range"]
    if not lo <= v <= hi:
        if issues:
            issues.rssi_issue("out_of_range", s)
        return None
    return v


def _norm_ts(raw: str | None, issues: _Issues) -> str | None:
    if raw is None or str(raw).strip().lower() in _EMPTY_TOKENS:
        return None
    s = str(raw).strip()
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        issues.timestamp_invalid += 1
        return None
    if dt.tzinfo is None:  # never assume a timezone
        issues.timestamp_invalid += 1
        return None
    return dt.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _norm_float(raw: str | None, issues: _Issues) -> float | None:
    if raw is None or str(raw).strip().lower() in _EMPTY_TOKENS:
        return None
    try:
        v = float(str(raw).strip())
    except ValueError:
        issues.label_invalid += 1
        return None
    if not math.isfinite(v):
        issues.label_invalid += 1
        return None
    return v


def _opt_str(raw: str | None) -> str | None:
    if raw is None:
        return None
    s = str(raw).strip()
    return None if s.lower() in _EMPTY_TOKENS else s


# ---------------------------------------------------------------- preparation

def prepare(raw_path: Path, mapping: dict[str, Any]) -> tuple[list[ReplayRecord], dict[str, Any]]:
    """Convert a raw table to canonical replay records + a preparation report."""
    raw_path = Path(raw_path)
    df = read_table(raw_path)
    missing = [c for c in _required_columns(mapping) if c not in df.columns]
    if missing:
        raise DatasetSchemaError(f"missing required columns in {raw_path.name}: {missing}")

    issues = _Issues()
    dropped: Counter[str] = Counter()
    labels = mapping.get("label_columns") or {}

    def lab(row: Any, key: str) -> str | None:
        col = labels.get(key)
        return row[col] if col else None

    records: list[ReplayRecord] = []

    if mapping["format"] == "wide":
        anchor_cols: dict[str, str] = mapping["anchor_columns"]
        for i, row in enumerate(df.to_dict("records"), start=1):
            rssi = {a: normalize_rssi(row[c], mapping, issues) for a, c in anchor_cols.items()}
            if all(v is None for v in rssi.values()):
                dropped["no_valid_rssi"] += 1
                continue
            records.append(_build(row, mapping, rssi, [i], len(records) + 1, issues, lab))
        anchor_ids = list(anchor_cols)
    else:
        obs_col, anc_col, val_col = (mapping[k] for k in ("observation_column", "anchor_column", "rssi_column"))
        groups: dict[str, list[tuple[int, dict]]] = {}
        for i, row in enumerate(df.to_dict("records"), start=1):
            groups.setdefault(row[obs_col], []).append((i, row))  # dict preserves first-seen order
        anchor_ids = list(mapping.get("anchor_ids") or sorted({r[anc_col] for r in df.to_dict("records")}))
        for obs, rows in groups.items():
            anchors_seen = [r[anc_col] for _, r in rows]
            if len(set(anchors_seen)) != len(anchors_seen):
                dropped["duplicate_anchor_in_observation"] += 1
                continue
            meta_cols = [c for c in (mapping.get("timestamp_column"), mapping.get("device_column"),
                                     mapping.get("session_column"), *labels.values()) if c]
            if any(len({r[c] for _, r in rows}) > 1 for c in meta_cols):
                dropped["inconsistent_observation_metadata"] += 1
                continue
            rssi = {a: None for a in anchor_ids}
            for _, r in rows:
                if r[anc_col] in rssi:
                    rssi[r[anc_col]] = normalize_rssi(r[val_col], mapping, issues)
                else:
                    issues.rssi_issue("unknown_anchor", r[anc_col])
            if all(v is None for v in rssi.values()):
                dropped["no_valid_rssi"] += 1
                continue
            records.append(_build(rows[0][1], mapping, rssi, [i for i, _ in rows], len(records) + 1, issues, lab))

    ts = [r.source_timestamp for r in records]
    chronological = bool(ts) and all(t is not None for t in ts) and ts == sorted(ts)
    dup = int(df.duplicated().sum())
    report = {
        "raw_file": raw_path.name,
        "raw_sha256": sha256_file(raw_path),
        "rows_in": int(len(df)),
        "records_out": len(records),
        "dropped_rows": dict(dropped),
        "rssi_value_issues": dict(issues.rssi),
        "rssi_issue_examples": issues.rssi_examples,
        "invalid_timestamps": issues.timestamp_invalid,
        "invalid_label_values": issues.label_invalid,
        "exact_duplicate_rows_flagged_not_dropped": dup,
        "anchor_ids": anchor_ids,
        "missing_sentinels": mapping["missing_sentinels"],
        "rssi_valid_range": mapping["rssi_valid_range"],
        "chronological": chronological,
        "replay_order": "source timestamp order" if chronological else
                        "source ROW order, NON-CHRONOLOGICAL (no usable monotonic timestamps)",
        "source_row_definition": "1-based data-row number, header excluded",
    }
    return records, report


def _build(row, m, rssi, src_rows, n, issues, lab) -> ReplayRecord:
    sid = _opt_str(row[m["sample_id_column"]]) if m.get("sample_id_column") else None
    return ReplayRecord(
        sample_id=sid or f"s{n:06d}",
        source_timestamp=_norm_ts(row[m["timestamp_column"]], issues) if m.get("timestamp_column") else None,
        source_device_id=_opt_str(row[m["device_column"]]) if m.get("device_column") else None,
        session_id=_opt_str(row[m["session_column"]]) if m.get("session_column") else None,
        rssi=rssi,
        true_x=_norm_float(lab(row, "true_x"), issues),
        true_y=_norm_float(lab(row, "true_y"), issues),
        true_room_id=_opt_str(lab(row, "true_room_id")),
        source_row=src_rows,
    )


def write_jsonl(records: list[ReplayRecord], out_path: Path) -> None:
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", encoding="utf-8", newline="\n") as f:
        for r in records:
            f.write(json.dumps(r.model_dump(), ensure_ascii=False, allow_nan=False) + "\n")


def read_replay_jsonl(path: Path) -> list[ReplayRecord]:
    path = Path(path)
    out: list[ReplayRecord] = []
    with open(path, encoding="utf-8") as f:
        for n, line in enumerate(f, start=1):
            if not line.strip():
                continue
            try:
                out.append(ReplayRecord.model_validate_json(line))
            except Exception as exc:  # report the line, not the content
                raise DatasetSchemaError(f"{path.name}: invalid record on line {n}: {type(exc).__name__}") from exc
    return out


# ---------------------------------------------------------------- audit

def audit(path: Path, top: int = 5) -> dict[str, Any]:
    """Describe a raw table without assuming anything about it (no cleaning, no mapping)."""
    path = Path(path)
    df = read_table(path)
    cols: dict[str, Any] = {}
    for c in df.columns:
        s = df[c]
        empty = int(s.str.strip().str.lower().isin(_EMPTY_TOKENS).sum())
        num = pd.to_numeric(s, errors="coerce")
        numeric_share = float(num.notna().mean()) if len(s) else 0.0
        info: dict[str, Any] = {"empty_or_nullish": empty, "distinct": int(s.nunique())}
        if numeric_share >= 0.9:
            nn = num.dropna()
            info.update(kind="numeric", numeric_share=round(numeric_share, 4),
                        non_numeric_examples=sorted(set(s[num.isna()]))[:5])
            if len(nn):
                info.update(min=float(nn.min()), max=float(nn.max()), mean=float(nn.mean()))
                info["most_common_values"] = [(float(k), int(v)) for k, v in nn.value_counts().head(top).items()]
        else:
            info.update(kind="text", most_common_values=[(str(k), int(v)) for k, v in s.value_counts().head(top).items()])
        cols[c] = info
    return {
        "file": path.name,
        "sha256": sha256_file(path),
        "rows": int(len(df)),
        "headers": list(df.columns),
        "exact_duplicate_rows": int(df.duplicated().sum()),
        "columns": cols,
    }


def audit_markdown(a: dict[str, Any]) -> str:
    lines = [f"### File `{a['file']}`", "", f"- SHA256: `{a['sha256']}`", f"- Rows: {a['rows']}",
             f"- Exact duplicate rows (flagged, not dropped): {a['exact_duplicate_rows']}",
             f"- Headers ({len(a['headers'])}): {', '.join(a['headers'])}", "",
             "| column | kind | empty | distinct | min | max | most common values (value, count) |",
             "|---|---|---|---|---|---|---|"]
    for c, i in a["columns"].items():
        lines.append(f"| {c} | {i['kind']} | {i['empty_or_nullish']} | {i['distinct']} | {i.get('min','')} | "
                     f"{i.get('max','')} | {i.get('most_common_values','')} |")
    lines += ["", "Review the most common values of RSSI columns manually to identify sentinel values; "
              "this script never assumes them."]
    return "\n".join(lines)
