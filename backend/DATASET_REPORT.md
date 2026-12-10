# DATASET_REPORT

## Status: **BLOCKED - primary dataset not audited**

The audit of the real datasets could not be performed because the execution environment has no route to the
dataset hosts. Nothing below claims anything about the real data; no column, unit, anchor or license was assumed.

### Evidence (actual command output, 2026-12-07)
```
$ curl -sS -m 15 https://data.mendeley.com/datasets/3v9mcsvcd2/1
curl: (6) Could not resolve host: data.mendeley.com
$ curl -sS -m 15 https://zenodo.org/records/19076975
curl: (6) Could not resolve host: zenodo.org
$ curl -sS -m 15 https://archive.ics.uci.edu/dataset/435/ble-rssi-dataset-for-indoor-localization-and-navigation
curl: (6) Could not resolve host: archive.ics.uci.edu
```

### What must be done on a machine with internet access (spec step 1)
1. Download the primary dataset manually from https://data.mendeley.com/datasets/3v9mcsvcd2/1 into `data/raw/` (never commit).
2. `python scripts/audit_dataset.py data/raw/<file> --out audit_primary.md` and paste the result below.
3. Record: source URL, version, **license**, file names, SHA256, row counts, headers, types, coordinate units, anchor ids,
   room labels, timestamp/session/device/orientation availability, missing values + sentinel values, duplicates,
   inconsistent labels, invalid coordinates, RSSI ranges, anchor metadata, floor geometry (rooms/polygons?).
4. Share with the ML lead BEFORE cleaning; then write the mapping JSON and run `prepare_dataset.py`.
5. Supplementary candidates (Zenodo 19076975, UCI 435) are audited separately; never merge building-specific fingerprints.

### Fixture audit (tool verification only - SYNTHETIC data, not a dataset result)
Fixture: `data/fixtures/raw_fixture.csv` (12 rows, synthetic, labelled FIXTURE). Output of `scripts/audit_dataset.py`
is saved in `evidence/fixture_audit.md`; preparation report in `data/fixtures/replay_fixture.report.json`
(12 rows in -> 11 records; 1 dropped `no_valid_rssi`; RSSI issues: sentinel 4, non_numeric 1, out_of_range 1).

### Limitations of the current canonical input
It is the synthetic fixture. Its labels, coordinates and room ids are invented for testing and mean nothing physically.
