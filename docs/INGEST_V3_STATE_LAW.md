# Adding State law to the library: sandbox v3 (started 2026-12-01)

This is a sandbox test. **The live library (`data_v2`, `corpus`) and the running app were not touched.**

## What is being added

- **Count:** 9,487 legislation PDFs from the GitHub repo `mohdmoosa125/data`, commit `5f4bdbd`.
- **Sources:** official Government sites only.
- **Copies:** the sandbox works on copies. The originals stay in `C:\Data`.

| Kind | PDFs |
|---|---|
| State Acts (24 States/UTs; most from West Bengal, Uttar Pradesh, Karnataka, MP, Bihar) | 7,114 |
| Central Acts not already in the library (mostly amendment Acts) | 1,277 |
| State Ordinances | 898 |
| Constitution amendment Acts and Orders | 104 |
| State Regulations (Union Territories) | 63 |
| Central Ordinances | 24 |
| Central Regulations | 7 |

**Left out:**
- Laws already in the library: matched by title and year, 394 documents.
- 248 "bundles": PDFs that hold many laws in one file, such as yearly Ordinance volumes, the Puducherry Code volumes and the Meghalaya Acts collections. They are listed in `C:\Data\ingest-ready\bundles_not_ingested.csv` and need splitting before they can be ingested.
- Law Commission Reports, law books and IGNOU course material. They are not Acts, and the parser only knows Acts and Notifications.
- Court judgments.

## Sandbox folders

| Folder | What it is |
|---|---|
| `corpus_v3_sandbox\` | The 863 current Act PDFs plus the new ones. `_sources.csv` maps each file to its official URL, jurisdiction and kind. |
| `data_v3_sandbox\` | A copy of `data_v2`, then run through the library's own `legal-rag ingest`. |
| `configs_v3_sandbox\` | A copy of `C:\RAG System\configs` with the setting changes below. The original configs are unchanged. |
| `data_v3_sandbox_ingest.log` | The ingest log. |

## File names carry the jurisdiction and kind

A new PDF is named:
```
<official title>__<Jurisdiction>-<Kind>-<first 8 of SHA-256>_EN.pdf
```
For example: `Agrarian_Reforms_Act,_1976_(Jammu_and_Kashmir)__JammuandKashmir-StateAct-d52a4a82_EN.pdf`.

- **Title:** when a PDF has no clear title in its text, the library uses the file name as the title. The tag after `__` is removed from it by the settings below.
- **State name:** if the official title does not name the State, it is added in brackets, so the State is visible in answers.
- **Tag:** the full file name, including the tag, is kept with every chunk and shown in citations.

## Setting changes (`configs_v3_sandbox\hierarchy_schema.yaml`, `classification:` only)

| Setting | Change | Why |
|---|---|---|
| `act_evidence.enacting_formula_any_case` | New: "Be it enacted" in any capitalisation | State gazettes write "Be it enacted by the Legislature…", not "BE it enacted". |
| `act_evidence.state_act_number` | New: "U.P. Act No. 5 of 2018", "(West Bengal Act XII of 2003)", "Bihar Act 12, 2024" | The State Act number line. |
| `act_evidence.ordinance_promulgation` / `regulation_promulgation` | New | Ordinances and Regulations are promulgated, not enacted, but they have sections like an Act. |
| `title_must_match` | Rejects "The following Act of the … Legislative Assembly received the assent…", "Short title and commencement", "The Schedule ___", Gazette and Notification lines | These were being taken as titles. |
| `file_name_suffix` | Also removes the `__<tag>` | Keeps the tag out of the title. |

## Test results

**Trial:** 60 mixed documents (13 jurisdictions, every kind).
- **Classification:** before the setting changes, 37 of the 60 were wrongly classed as Notifications (no sections). After: 55 Acts and 5 Notifications.
- **Titles:** 55 of the 60 titles now come from the official title.

**The 863 documents already in the library:** after the setting changes, type, title, year and status are identical. Their chunks are byte-identical to `data_v2` (863 of 863).

## Code changes in `C:\RAG System` (owner-approved 2026-12-01; both off unless a config turns them on)

Both changes are switched on in `configs_v3_sandbox` (`drop_legacy_indic_layer: true`, `bare_number_alone: true`, and `bare_section_first_char` widened).

**Trial with both changes (60 new documents, plus the 863 existing ones re-extracted from scratch):**
- **Existing documents:** still identical.
- **Section numbers:** found in 45 of 52 new Acts (it was about half).
- **Garbled chunks:** 0.2%, down from 1.4%.
- **Tests:** all unit tests pass, including 3 new ones.

The two problems they fix:

## The problems before the code changes (kept for the record)

1. **Hindi pages of Uttar Pradesh and Bihar gazettes stay as gibberish.**
   - **Why:** these PDFs are scans whose publisher added an English OCR layer over the Hindi pages.
   - **What the library does:** it detects the pages as Devanagari, and its Hindi OCR runs. It then keeps the old layer, because it accepts Hindi OCR only when Tesseract is at least 80% sure (`extract.py`, "keep the better text"). Gazette scans rarely reach 80%.
   - **Effect:** in the trial, about a quarter of UP chunks were gibberish. The English half of each Act is fine.
2. **About half of State Acts get no section numbers.**
   - **Why:** their gazettes print section headings as margin notes, or number sections "1-(1)" instead of "1.". `structure.py` and `section_start` expect the India Code layout.
   - **Effect:** these Acts are still searched by their full text, but citations say "Para N" instead of "S. N".

## Before switching the app to this library

Follow the rules in `CLAUDE.md`:
1. Back up `data_v2`.
2. Stop the app.
3. Point `LEGAL_RAG_DATA_DIR` / `CORPUS_DIR` / `CONFIG_DIR` at the v3 folders, or copy them over the v2 ones.
4. Run `legal-rag index --variant full`.
5. Run the tests and `eval_rag/run_eval.py`.

The index step embeds every new chunk on the GPU, so do not run it while the app is answering questions.
