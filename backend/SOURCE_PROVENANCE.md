# Native project services and source provenance

Inspected on 15 October 2026. Source was read through the connected GitHub account. No upstream repository or existing deployment was changed.

## EcoAnalyzer

The supplied live error path `/mount/src/image-processing-/app.py` identifies `Punith-0/Image-Processing-` as the deployed source. The default branch is `main`.

- Repository: https://github.com/Punith-0/Image-Processing-
- UI: `app.py`, Git blob `a61079496facfaeef22bac7715c02489932f939c`.
- Index formulas: `scripts/vegetaive_indices.py`, blob `397b709e324b23dc31bad65381149c8eb6d2e144`.
- Classification: `scripts/classify_region.py`, blob `485e72293b4f74f875936a9ad443accb5e9553ff`.
- Metrics: `scripts/metrics.py`, blob `70af7db23891a7a4d9ed1b6a9df488f534c4d925`.
- Requirements: `requirements.txt`, blob `0e4d2e9c9f9f346e319619d9f921b7a9dbc84f66`.

The legacy Streamlit startup failure has a concrete cause: `app.py` imports `rasterio` while its requirements omit that dependency. The new native service does not import Streamlit and loads Rasterio only when a TIFF is submitted. The legacy app was left untouched, as requested.

`projects/ecoanalyzer.py` implements real image processing: JPG/PNG/TIFF input, original CLAHE enhancement, seven index formulas, adaptive four-class segmentation, NDVI/NDWI water and vegetation overlays, a 50-bin histogram, regional percentages, index statistics and PNG downloads. The prior Streamlit UI exposed NDVI and NDWI; the other formulas already existed in its source and are now also returned.

Intentional corrections at the input boundary:

- All decoded images use a consistent BGR internal convention. Rasterio's RGB band order is explicitly converted, preventing the prior mixed RGB/BGR interpretation.
- A PNG transparency channel is never silently treated as NIR. TIFF band 4 is used as NIR only when the user confirms it; the user also chooses RGB or BGR band order.
- Upload sizes, pixel counts and batch totals are bounded; invalid files return explicit errors.
- Results identify ordinary RGB indices as approximations. NDMI is also an approximation because the original source does not provide a SWIR band.
- The source's relative thresholds are preserved. These are heuristic image classes, not independently validated land-cover predictions.
- A TIFF nodata warning is shown where applicable. The inherited algorithm still counts all pixels; cropping nodata is necessary for interpretation.

Function contract:

```python
analyze_image(data: bytes, filename: str, nir=False, band_order='rgb') -> dict
analyze_images([(filename, data), ...], nir=False, band_order='rgb') -> dict
```

Each result has `filename`, `width`, `height`, `mode`, `metrics`, `indices`, `thresholds`, `histogram` (`counts`, `bins`), `original_png`, `result_png`, `classification_png`, and `warnings`. The three PNG fields are data URLs usable in images or download links. The batch wrapper returns `{"results": [...]}` with independent per-file errors.

Runtime packages: NumPy, opencv-python-headless, Pillow, and Rasterio for TIFF. No external image service is involved. Per-file limits: 12 MB and 2,000,000 pixels. Batch limits: eight files and 24 MB total.

## Imperium CBC / DynamicIQ

Candidate public sources:

- https://github.com/Punith-0/Imperium-Spoof
- https://github.com/Punith-0/Imperium-Spoof-1

Both default branches are `main`; both call the application **DynamicIQ**, built by **Team IMPERIUM**. Their Streamlit `app.py` blob is identical (`42b96ca34812b412f82962ce4047e64b8259b876`). Their helpers, schemas and criteria are identical. The exact GitHub repository connected to `imperiumcbc.streamlit.app` has not been independently confirmed by deployment settings. The newer `Imperium-Spoof` analyzer is used for this native port; its prompt omits a trailing incomplete coaching sentence present in the other repository.

- Analyzer: `Imperium-Spoof/analyzer.py`, blob `9a72c4b8f256d336a46d115ed6e979583fd8c657`.
- Helpers: `helpers.py`, blob `4c8423aec2b75e69a4ada95ef8548c56c497b1b9`.
- Contracts: `schemas.py`, blob `de17777fd32579c768fee2f915ddd41afb82a2c4`.
- Default criteria: `criteria.json`, blob `19cb484623f83b983d81df106726120397b3e23e`.

`projects/imperium.py` retains the real upstream analysis pipeline: JSON/CSV/TXT input normalization, missing-turn markers, Pydantic contracts, exact quote verification, unsupported finding rejection, issue outcomes, customer-turn sentiment, risk flags, criterion scoring, evidence offsets, JSON reports, formula-safe CSV, and deterministic keyword demonstration. The offline demonstration never claims to be AI or a benchmark; all QA statuses and issue outcomes remain unknown.

AI mode preserves the upstream Groq Chat Completions transport with structured outputs. It requires an explicitly configured server key and model. The native service never reads `.env` itself or returns credentials. Missing transcript content prevents AI analysis, and unknown completeness prevents absence-based failures from counting as failures. No paid or live provider request was used to verify this port.

Function contract:

```python
parse_transcripts(data: bytes, filename: str, confirm_complete=False) -> list[Conversation]
load_conversations(data: bytes, filename: str) -> list[Conversation]
default_criteria() -> list[Criterion]
load_criteria(text: str) -> list[Criterion]
analyze(call, criteria, mode='demo', api_key='', model='...') -> dict
analyze_transcripts(data, filename, mode='demo', api_key='', model='',
                    criteria_json=None, confirm_complete=False) -> dict
report_csv(report: dict) -> bytes
set_review(report, finding_id, decision='pending', notes='') -> dict
mark_review(report, status, notes=None) -> dict
```

The batch wrapper returns `reports`, `conversation_count`, `mode`, and `provider`. Each report contains `analysis`, `metrics`, `warnings`, `rejected_findings`, `evidence_offsets`, `transcript`, `reviews`, and `review_notes`, plus generation metadata. Finding IDs are `issues:0`, `quality_checks:0`, `sentiment:0`, and `risk_flags:0`, etc. Review decisions are `pending`, `accepted`, or `rejected`; review status is `pending` or `done`. Reviewing does not silently alter the generated score. Done reports reject edits until reopened.

The hub must enforce authorization and persist reports per user or explicitly assigned project scope. The pure service deliberately does not reuse the upstream globally shared `reports/` folder. Conversation queue, criteria controls, evidence highlighting, saved decisions, done/reopen workflow, and report downloads are responsibilities of the hub UI and backend.

Runtime packages: Pydantic 2 and requests. Input limits inherited from source: 10 MB, 500 calls, 200 turns and 40,000 characters per conversation. The batch AI wrapper additionally limits one request to 10 calls; a single-call workflow is preferable for hosting timeouts.

## Verification and licensing

Offline verification passed 13 regression tests, including all seven index formulas against the actual upstream source for both RGB and NIR arrays, exact region classification parity, real PNG processing, alpha/NIR handling, upload boundaries, quote rejection, gap-aware scoring, review locks and CSV injection protection. TIFF decoding itself was not executed because Rasterio was not installed in the available local Python runtime at this stage. No live AI provider test was run.

GitHub reports no declared license for any of the three repositories. They are publicly viewable source, but that alone does not grant an open-source license. The code is adapted for the repository owner's requested hub; a license should be explicitly chosen by the rights holder before describing redistribution terms. Public repository timestamps are not project completion dates. Individual contributors and actual completion dates remain unconfirmed and must not be inferred from commit authors or repository creation dates.

## Final integration verification
On 16 October 2026, Rasterio 1.5.2 was installed into the isolated local dependency folder. Authenticated four-band GeoTIFF decoding and expected NIR NDVI were tested successfully; the earlier TIFF verification gap above is now resolved. The final hub uses custom keyword patterns as literal text to prevent regex denial of service; reviewed upstream expressions retain their original behavior. See VALIDATION.md for the current test and browser results.

