# Parsing accuracy audit — Phase 3.1

Status: in progress. The manuscript behind the reported 11 citations / 4 figures / 6 tables has not been located in this workspace. Those counts are preliminary and **are not yet ground truth**.

## Read-only root-cause trace (2026-12-09)

The current PostgreSQL database contains two `sample` uploads and no structured extraction rows; the configured local manuscript storage contains no files. No identifiable copy of the reported manuscript was found in the project. Its individual entities cannot yet be compared to predictions.

| Stage | Citation trace | Figure and table trace | Finding |
| --- | --- | --- | --- |
| Original → PDF parser | `pdfplumber` creates page/line/word blocks and `pypdf` reads metadata. | Embedded raster images are recorded separately. PDF vector art and table regions are not classified. | Layout is heuristic; the original case is unavailable for page-level inspection. |
| Original → DOCX parser | OOXML paragraphs and runs retain structural paths. | OOXML tables are recorded; embedded images are separate. | A DOCX table **and its caption** can both enter the `tables` list, inflating that count. |
| Structure → detector | Regex matches numeric and author-year markers in any non-heading block outside recognized `references` sections. Each regex match is counted as one citation. | Caption regex requires a line-start `Figure/Fig./Table` followed by an Arabic or `S` number. | A missing references heading can count bibliography labels as citations. `[number]` in unrelated text can be counted. Roman numerals, `Supplementary Figure`, and some subfigure forms are missed. |
| Normalization | Source `original_text` and normalized text are stored separately; detectors use `original_text`. | Same. | Normalization does not explain these counts. |
| Persistence | Worker stores the full typed document in a local versioned JSON sidecar and a JSONB summary using `len(document.citations/figures/tables)`. | Same. | No entity is intentionally dropped by persistence; actual case cannot be checked without its extraction. |
| API → frontend | Summary endpoint returns stored counts; UI displays `summary.citations` as “Citations”. | UI displays stored `figures` and `tables`. | The frontend does not recalculate counts, but the citation label conflates groups, occurrences, and unique cited references. |

The reported 19 versus 11 could be a **definition mismatch**, false positive markers, bibliography leakage, or a combination. The reported figure/table misses are consistent with caption-only PDF detection, but cannot be assigned to individual pages without the source. No stage-specific numerical attribution is claimed yet.

## Baseline before implementation changes

The existing two synthetic fixtures passed `pytest -q tests/test_parsing.py` (9 passed). `python -m scripts.benchmark_parsing` measured 102.3 ms and 2.76 MiB peak Python allocations for its double-column PDF; 15.3 ms and 1.21 MiB for its DOCX. Its tiny synthetic entity sets score 1.0, illustrating why that benchmark did not detect the reported errors. `tracemalloc` excludes native allocator memory and whole-process RSS.

## Engine comparison plan

| Engine | Current status | Relevant capability | Current decision |
| --- | --- | --- | --- |
| pdfplumber | Installed and used | Word/character coordinates and optional geometric table finder | Benchmark current coordinate output and its table finder locally. |
| pypdf | Installed for metadata | Independent text extraction and metadata; no semantic table/figure model | Use as a text cross-check, not an entity oracle. |
| GROBID | Not installed | Scientific references, in-text citation links, structure, figure/table captions | Desk assessment first; do not send manuscripts to a hosted instance. An offline Docker evaluation requires a justified image and resource budget. |
| Docling | Not installed | Layout, reading order, tables, figures, captions | Desk assessment first; model artifacts require separate licensing review and offline provisioning before any private-document evaluation. |

The detailed comparison, ten-document ground truth, entity-level before/after scores, and unresolved case analysis will be added as evidence is produced. Acceptance targets are 95% entity F1 for bibliography, citations, figures and tables, and 98% anchor localization on the held-out set. Targets are not results.
