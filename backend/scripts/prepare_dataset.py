"""Prepare the canonical replay JSONL from a raw table + source-column mapping. Deterministic.
Usage (from backend/):
    python scripts/prepare_dataset.py --raw data/raw/x.csv --mapping data/fixtures/mapping_fixture.json --out data/processed/replay.jsonl
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.dataset import DatasetSchemaError, load_mapping, prepare, write_jsonl  # noqa: E402


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--raw", required=True)
    p.add_argument("--mapping", required=True)
    p.add_argument("--out", required=True)
    a = p.parse_args()
    try:
        records, report = prepare(Path(a.raw), load_mapping(Path(a.mapping)))
    except (DatasetSchemaError, FileNotFoundError, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    write_jsonl(records, Path(a.out))
    rep_path = Path(a.out).with_suffix(".report.json")
    rep_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2, sort_keys=True))
    print(f"\nwrote {len(records)} records -> {a.out}\nwrote report -> {rep_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
