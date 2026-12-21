# File 08 verification · 22 December 2026

Artifact revision `4985e086e7ae343b376afdacc835a0c688b06fc2`. From repo root with Python 3.12, ReportLab 4.1.0 and pypdf, run

```sh
SOURCE_DATE_EPOCH=1797897600 python3 docs/final-exam/submission/sources/build_08.py
python3 docs/final-exam/submission/sources/validate_19.py
```

Two builds produced identical bytes. The epoch fixes metadata. The downloaded PDF matched locally. Expected and observed four pages, embedded source links, M0 plus twelve forecast months, 12 burnup rows (5 FINAL), 18 daily records and 15 events. These are offline checks. No hosted test, recipient approval, verified spend or effort is implied.

## SHA-256

- `bf5853b320d45ca23fdcb44ab44df95321804f21513af3c8425b982033b29dbc`  `submission/08-financial-and-resource-management-report.pdf`
- `271f8f757e372f74a8aa43dad649f1d4fb9802660930c685b47793c5194c1e2a`  `submission/sources/08-financial-resource-management-report.md`
- `e45d703297ab9481639aa71564c9baae1a5d76d266b35810847758bf2e1073b5`  `submission/sources/build_08.py`
- `ac842d135b1f3c53036eb99bdf9cf51d092680f1eb87087d43868dec13a9c29e`  `submission/sources/validate_19.py`
- `4b062813fad20c8465d2dcabf6e95c9ec44dec21c1f8f28f952717aadf47d4f4`  `finance/FORECAST.csv`
- `af0f8dcfcc94476b027f208692cc6b447840b08ddcc0127b94b13420e0702eed`  `monitoring/BURNUP.csv`
- `09ef9fd11c3c4384117a19fab701733709edd10d09f4603aef556f817830076e`  `monitoring/DAILY_PERFORMANCE.csv`
- `5d0c5c241e182fa4b9f455afecb0b86303fd880710dde3d4d3ad9c7fb5701b59`  `contributions/TEAM_CONTRIBUTION.md`
