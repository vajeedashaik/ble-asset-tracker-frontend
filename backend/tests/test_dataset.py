import json
import shutil
from pathlib import Path

import pytest

from app.dataset import (DatasetSchemaError, load_mapping, normalize_rssi, prepare, read_replay_jsonl,
                         sha256_file, write_jsonl, audit)
from tests.helpers import FIXTURES

RAW = FIXTURES / "raw_fixture.csv"
MAP = FIXTURES / "mapping_fixture.json"


def test_b02_prepare_twice_identical_and_raw_unchanged(tmp_path):
    before = sha256_file(RAW)
    m = load_mapping(MAP)
    r1, rep1 = prepare(RAW, m)
    r2, rep2 = prepare(RAW, m)
    write_jsonl(r1, tmp_path / "a.jsonl")
    write_jsonl(r2, tmp_path / "b.jsonl")
    assert (tmp_path / "a.jsonl").read_bytes() == (tmp_path / "b.jsonl").read_bytes()
    assert rep1 == rep2
    assert sha256_file(RAW) == before  # raw file untouched
    # source references preserved: dropped all-sentinel row (data row 9) leaves a gap
    rows = [r.source_row[0] for r in r1]
    assert rows == [1, 2, 3, 4, 5, 6, 7, 8, 10, 11, 12]
    assert rep1["dropped_rows"] == {"no_valid_rssi": 1}
    assert [r.sample_id for r in r1][:2] == ["s000001", "s000002"]


def test_b03_missing_required_column_fails_clearly(tmp_path):
    bad = tmp_path / "bad.csv"
    bad.write_text("ts,rssi_a1\n2026-01-01T00:00:00Z,-60\n", encoding="utf-8")
    with pytest.raises(DatasetSchemaError) as e:
        prepare(bad, load_mapping(MAP))
    assert "rssi_a2" in str(e.value) and "missing required columns" in str(e.value)


def test_b03_invalid_values_reported_and_sentinel_is_null():
    records, rep = prepare(RAW, load_mapping(MAP))
    iss = rep["rssi_value_issues"]
    assert iss["non_numeric"] == 1 and iss["out_of_range"] == 1 and iss["sentinel"] == 4
    assert rep["rssi_issue_examples"]["non_numeric"] == ["abc"]
    # row 6 had sentinel 100 for A1 -> JSON null, never 0
    r6 = next(r for r in records if r.source_row == [6])
    assert r6.rssi["A1"] is None and r6.rssi["A2"] == -60.0
    line = json.dumps(r6.model_dump(), allow_nan=False)
    assert '"A1": null' in line
    assert all(v != 0 for r in records for v in r.rssi.values() if v is not None)


def test_normalize_rssi_rules():
    m = {"missing_sentinels": [100, -200], "rssi_valid_range": [-127, -1]}
    assert normalize_rssi("-70", m) == -70.0
    assert normalize_rssi("100", m) is None and normalize_rssi("-200", m) is None
    assert normalize_rssi("nan", m) is None and normalize_rssi("inf", m) is None
    assert normalize_rssi("0", m) is None  # outside valid range and never coerced to a real reading
    assert normalize_rssi("", m) is None and normalize_rssi("x", m) is None


def test_no_timestamps_is_labelled_non_chronological(tmp_path):
    f = tmp_path / "nt.csv"
    f.write_text("a,b\n-60,-70\n-61,-71\n", encoding="utf-8")
    mp = tmp_path / "m.json"
    mp.write_text(json.dumps({"format": "wide", "anchor_columns": {"A1": "a", "A2": "b"}}), encoding="utf-8")
    recs, rep = prepare(f, load_mapping(mp))
    assert rep["chronological"] is False and "NON-CHRONOLOGICAL" in rep["replay_order"]
    assert all(r.source_timestamp is None and r.session_id is None for r in recs)  # nothing fabricated


def test_naive_timestamp_not_assumed_utc(tmp_path):
    f = tmp_path / "t.csv"
    f.write_text("t,a\n2026-01-01 10:00:00,-60\n2026-01-01T10:00:01Z,-61\n", encoding="utf-8")
    mp = tmp_path / "m.json"
    mp.write_text(json.dumps({"format": "wide", "anchor_columns": {"A1": "a"}, "timestamp_column": "t"}), encoding="utf-8")
    recs, rep = prepare(f, load_mapping(mp))
    assert recs[0].source_timestamp is None and rep["invalid_timestamps"] == 1
    assert recs[1].source_timestamp == "2026-01-01T10:00:01.000Z"
    assert rep["chronological"] is False


def test_long_format_pivots_only_by_observation_id(tmp_path):
    f = tmp_path / "long.csv"
    f.write_text("obs,anchor,rssi,x\n1,A1,-60,1\n1,A2,-70,1\n2,A1,-61,2\n2,A2,100,2\n3,A1,-62,3\n3,A1,-63,3\n", encoding="utf-8")
    mp = tmp_path / "m.json"
    mp.write_text(json.dumps({"format": "long", "observation_column": "obs", "anchor_column": "anchor",
                              "rssi_column": "rssi", "anchor_ids": ["A1", "A2"],
                              "label_columns": {"true_x": "x"}, "missing_sentinels": [100]}), encoding="utf-8")
    recs, rep = prepare(f, load_mapping(mp))
    assert [r.rssi for r in recs] == [{"A1": -60.0, "A2": -70.0}, {"A1": -61.0, "A2": None}]
    assert rep["dropped_rows"] == {"duplicate_anchor_in_observation": 1}
    assert recs[0].source_row == [1, 2]


def test_replay_jsonl_roundtrip_and_bad_line(tmp_path):
    recs, _ = prepare(RAW, load_mapping(MAP))
    write_jsonl(recs, tmp_path / "r.jsonl")
    assert read_replay_jsonl(tmp_path / "r.jsonl") == recs
    (tmp_path / "bad.jsonl").write_text('{"nope": 1}\n', encoding="utf-8")
    with pytest.raises(DatasetSchemaError):
        read_replay_jsonl(tmp_path / "bad.jsonl")


def test_audit_reports_headers_sha_and_sentinel_candidates():
    a = audit(RAW)
    assert a["rows"] == 12 and a["sha256"] == sha256_file(RAW)
    assert a["headers"][:3] == ["ts", "device", "session"]
    assert a["columns"]["rssi_a1"]["most_common_values"][0] == (100.0, 2)  # sentinel visible, not assumed
    assert a["columns"]["rssi_a2"]["non_numeric_examples"] == ["abc"]
