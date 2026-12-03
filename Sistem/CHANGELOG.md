# Changelog

## 2026-11-29 — Recall and scale-aware follow-up

- New MOPAD multiscale operating point: 164 → 94 false negatives on 1,704 reference centers; 120-photo real mosaic 151 → 80.
- Compared three- and four-source training, hard-negative verification, scale routing, and a trained stride-4 P2 head; rejected variants that failed validation/reused-test gates.
- Added optional visual-scale hints, source-specific models, visible lower-score review candidates and non-destructive reanalysis from saved inputs.
- Re-evaluated real instance mask recall on 668 Trees v3 polygons and actual Palangka photos. [Experiment report](docs/RECALL_RESEARCH.md).

## 2026-11-29 - Simplified modelling-first workspace

- Adopted PorsiLoop-owned visual tokens and locally served Jakarta/DM Sans fonts; one upload and one result view.
- Added mosaic-first inference for compatible verified groups up to 25 MP, with valid-coverage masking and 20% overlapping tiles.
- Added native-resolution mosaic exports, per-photo count details, and support for preassembled PNG with alpha no-data.
- Reused-test comparison on 120 MOPAD crops: point F1 83.13% to 90.43%; see [research results](docs/MOSAIC_RESEARCH.md).
- Added a real Palangka relative-mosaic example and updated research documentation. No new model training or field validation is claimed.

## 2026-11-27 — Research workspace source snapshot

- Unified multi-image and GeoTIFF analysis in one local workspace.
- Added persisted projects, queued processing, pause/resume, retry, and exact duplicate handling.
- Improved conservative placement of compatible photographs and separation when correspondence is insufficient.
- Interactive crown/point/coverage layers, area statistics, PNG export and printable area reports.
- Added offline project and frontend contract tests and clearer public documentation.
- Replaced fixed demo sign-in credentials with isolated, randomly generated local demo identities; operational accounts cannot use demonstration role buttons.

This release is a research prototype and a source snapshot. It is not a hosted service or a release of the trained model, manuscript or raw research data.
