"""Audit a raw dataset file. Read-only. Usage (from backend/):
    python scripts/audit_dataset.py data/raw/<file>.csv [--out audit.md]
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.dataset import DatasetSchemaError, audit, audit_markdown  # noqa: E402


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("raw")
    p.add_argument("--out", help="write Markdown to this path (default: stdout)")
    p.add_argument("--json", action="store_true", help="print JSON instead of Markdown")
    a = p.parse_args()
    try:
        res = audit(Path(a.raw))
    except (DatasetSchemaError, FileNotFoundError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    text = json.dumps(res, indent=2) if a.json else audit_markdown(res)
    if a.out:
        Path(a.out).write_text(text + "\n", encoding="utf-8")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
