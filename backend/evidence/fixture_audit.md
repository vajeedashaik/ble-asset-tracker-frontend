### File `raw_fixture.csv`

- SHA256: `68cf8f1446c16c133520e63c684247647756acbc91992cab180433834255d07a`
- Rows: 12
- Exact duplicate rows (flagged, not dropped): 0
- Headers (9): ts, device, session, rssi_a1, rssi_a2, rssi_a3, x, y, room

| column | kind | empty | distinct | min | max | most common values (value, count) |
|---|---|---|---|---|---|---|
| ts | text | 0 | 12 |  |  | [('2026-01-01T10:00:00Z', 1), ('2026-01-01T10:00:02Z', 1), ('2026-01-01T10:00:04Z', 1), ('2026-01-01T10:00:06Z', 1), ('2026-01-01T10:00:08Z', 1)] |
| device | text | 0 | 1 |  |  | [('tag-F', 12)] |
| session | text | 0 | 1 |  |  | [('sess-F1', 12)] |
| rssi_a1 | numeric | 0 | 11 | -82.0 | 100.0 | [(100.0, 2), (-60.0, 1), (-62.0, 1), (-65.0, 1), (-70.0, 1)] |
| rssi_a2 | numeric | 0 | 12 | -76.0 | 100.0 | [(-75.0, 1), (-74.0, 1), (-70.0, 1), (-66.0, 1), (-62.0, 1)] |
| rssi_a3 | numeric | 0 | 12 | -300.0 | 100.0 | [(-80.0, 1), (-81.0, 1), (-79.0, 1), (-74.0, 1), (-70.0, 1)] |
| x | numeric | 0 | 11 | 1.5 | 9.0 | [(7.0, 2), (2.0, 1), (2.5, 1), (3.0, 1), (4.5, 1)] |
| y | numeric | 0 | 10 | 1.5 | 6.5 | [(4.0, 2), (3.0, 2), (2.0, 1), (2.5, 1), (3.5, 1)] |
| room | text | 0 | 2 |  |  | [('R1', 6), ('R2', 6)] |

Review the most common values of RSSI columns manually to identify sentinel values; this script never assumes them.
