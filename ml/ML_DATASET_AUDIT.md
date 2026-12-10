# ML dataset audit: Indoor Environment Dataset Based on RSSI Collected with Bluetooth Devices

Every number here was computed from the downloaded files by `bleloc.dataset` / `bleloc.eda`. The raw
numbers are in `reports/metrics/eda_stats.json`. Nothing in this document is estimated or invented.

## 1. Source and licence

| Item | Value |
|---|---|
| Title | Indoor Environment Dataset Based on RSSI Collected with Bluetooth Devices |
| Publisher | Mendeley Data, dataset `3v9mcsvcd2`, version 1 |
| DOI | 10.17632/3v9mcsvcd2.1 |
| Author | Yuri Assayag |
| Published | 2024-04-17 |
| Licence | CC BY 4.0. Redistribution is allowed with attribution. The files are still not committed because of repo-size policy. |
| Files | 11 per-device CSVs (`104D`, `10B2`, `10CE`, `1210`, `1211`, `1212`, `121B`, `121D`, `1F61`, `2055`, `20B5`) + `APS_Positions.txt` |
| Integrity | SHA-256 of all 12 files matches the published checksums (`bleloc.dataset.PUBLISHED_SHA256`); verified on every load |
| Local path | `backend/data/raw/mendeley_3v9mcsvcd2/` (gitignored) |

Download it manually from the DOI page (the site uses a browser challenge, so scripted download is not possible). Then unzip it into the path above. See `ml/README.md`.

## 2. Schema (verified)

Every CSV has the same header:
`WAP11,WAP5,WAP3,WAP1,WAP9,WAP12,WAP8,WAP10,WAP6,WAP7,WAP4,WAP2,WAP14,WAP15,WAP13,LABEL,X,Y,DEVICE,ROOM_ID`

| Column(s) | Meaning | Role |
|---|---|---|
| `WAP1`..`WAP15` | RSSI (dBm, integer) from 15 BLE anchors | **features**. Canonical order: numeric WAP1..WAP15 |
| `LABEL` | reference-point id `<room>_<row>_<col>` | evaluation grouping only, never a feature |
| `X`, `Y` | reference-point coordinates | regression target |
| `ROOM_ID` | room label | classification target |
| `DEVICE` | 4-hex receiver id (read as **string**: `104D` etc.) | evaluation grouping only, never a feature |
| `APS_Positions.txt` | `{'WAPn': [x, y]}` anchor positions | parsed with a regex (never `eval`), used by baselines and the floor plot |

**Missing data:**
- Missing columns: none. Null cells: none.
- Timestamps, days, sessions and sequence ids: **not present**. Temporal and session plots were not produced, and no trajectories exist in the data.

## 3. Size and coverage

- 15,881 rows, 15 anchors, 11 devices, 14 rooms, **160** reference points (the dataset text implies 150; 160 were counted).
- 160 unique labels and 160 unique (X, Y) pairs. LABEL → ROOM_ID and LABEL → (X, Y) are both one-to-one and consistent.
- X range is 1.4 to 43.3 and Y range is 1.5 to 22.5. **The unit is not stated in the dataset.** Anchor positions and grid spacing (≈2 units) fit a metre scale, so we treat the unit as metres and label it that way everywhere.
- Rows per device: 104D 1454, 10B2 1421, 10CE 1440, 1210 1414, 1211 1427, 1212 1440, 121B 1474, 121D 1468, 1F61 1445, 2055 1464, 20B5 1434.
- Every device covers all 160 reference points, with about 9 samples per point per device (88–110 rows per point overall).
- Rows are stored contiguously by label, in the same label order for every device.

| Room | rows | reference points |
|---|---:|---:|
| 16 | 1584 | 15 |
| 39 | 846 | 9 |
| 40 | 845 | 9 |
| 41 | 1179 | 12 |
| 43 | 1178 | 12 |
| 45 | 1161 | 12 |
| 46 | 1193 | 12 |
| 47 | 1194 | 12 |
| 51 | 1203 | 12 |
| 53 | 1211 | 12 |
| 57 | 769 | 8 |
| 61 | 668 | 7 |
| 62 | 773 | 8 |
| 63 | 2077 | 20 |

The classes are moderately imbalanced (668 to 2077 rows). Because of this, macro-F1 is reported next to accuracy.

## 4. RSSI quality

- Values are integers from -105 to -57. **-105 is the "not detected" sentinel**: it makes up 71.6 % of all cells. No observed value lies between -105 and -102; the weakest real reading is -101.
- Missing share per anchor ranges from 61.6 % (WAP5) to 92.2 % (WAP12). WAP12 is only seen in 1,231 rows, and its median observed value is -93 dBm.
- Visible anchors per row: mean 4.26, range 0–11. Distribution: 0:6, 1:532, 2:2675, 3:3106, 4:2956, 5:2535, 6:2029, 7:1090, 8:556, 9:273, 10:98, 11:25.
- 6 rows have **no** anchor visible. They are excluded from training and evaluation, and the predictor raises `InvalidInputError` for all-missing input.
- Duplicates:
  - 107 exact duplicate rows, all within a single file. They are kept and flagged, because repeated RSSI at a stationary point is plausible.
  - 483 rows are duplicates when the device column is ignored.
  - Duplicates cannot leak across the device-holdout split because device is the grouping key.
- Mean observed RSSI differs by up to 2.32 dB between devices. Mean visible anchors per device ranges from 3.94 to 4.54. This is why the primary evaluation holds out whole devices.

## 5. Coverage and blind spots

Three reference points average fewer than 2 visible anchors: `57_2_2`, `63_1_15`, `63_2_15`. Predictions near these points rest on very little evidence. See `reports/figures/eda/12_spatial_coverage.png`.

## 6. What the dataset does NOT provide (and what we did about it)

| Missing | Consequence |
|---|---|
| Room polygons / floor plan | The backend dataset floor (`backend/data/floors/mendeley_3v9mcsvcd2_floor.json`) has `rooms: []` and only published anchors. Bounds are the bounding box of the published coordinates plus a 1-unit display margin. No room boundaries were invented. Room membership comes only from the classifier. |
| Coordinate unit | Treated as metres and stated as such in the model card, metadata and figures. |
| Timestamps, sessions, motion | No temporal validation is possible. Smoothing is evaluated **only on simulated trajectories** built from real held-out fingerprints, and every result is labelled SIMULATED. |
| Multiple days / environments | There is no cross-day or cross-building evaluation. Device holdout is the strongest generalisation test available. |
| Anchor TX power / hardware | The trilateration path-loss model is fitted on the training data, not taken from a datasheet. |

## 7. Implications for modelling

1. Missing values dominate. The missing-value strategy (fixed -110 fill vs training-median fill, with or without indicators) is chosen by cross-validation on the development devices, not by assumption.
2. Rows from one device at one point are near-copies. A random row split leaks, so it is reported only as an optimistic diagnostic. The primary test holds out 3 whole devices (`104D`, `121D`, `20B5`, chosen with seed 42). A position-holdout scenario (30 reference points never seen) measures interpolation to new locations.
3. Room labels follow fixed reference points, so room accuracy and coordinate error are reported separately.

## 8. EDA figures (`reports/figures/eda/`)

| File | Shows |
|---|---|
| 01_rssi_per_anchor.png | observed RSSI distribution per anchor (sentinel excluded) |
| 02_missing_values.png | missing share per anchor and visible-anchor histogram |
| 03_04_room_and_position_counts.png | rows per room and per reference point |
| 05_06_positions_and_anchors.png | reference-point scatter and published anchor positions |
| 07_rssi_correlation.png | anchor-to-anchor RSSI correlation |
| 08_rssi_by_room.png | signal strength by room |
| 09_device_variation.png | device-wise RSSI variation |
| 12_spatial_coverage.png | mean visible anchors per reference point (blind spots) |

Figures 10 and 11 (temporal and session variation) are **not produced**: the dataset has no such fields.
