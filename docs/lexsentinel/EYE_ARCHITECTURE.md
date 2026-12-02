# The Eye: watching official sources

Updated 2026-12-01 (milestone 3). **Built: the adapter interface, the India Code adapter, discovery-only scans
from saved pages.** Not built: live automatic access to any site (see "India Code: what the site allows").

## What the Eye does

It notices new or changed law at official sources and records each finding in `lexsentinel_source_items` (inside
the existing `judgments.db`, like every LexSentinel table), with every change in `lexsentinel_history`. It never
downloads into the library, never changes a library document and never rebuilds an index. A person reviews each
finding (`python -m lexsentinel eye review <item> confirmed|not_relevant|wrong --by <name>`); a finding a person
wants added goes through the existing collection road (Verified → lawyer review ticket → the library's own ingestion).

Classes: **new**, **potential_amendment**, **unchanged**, **possible_duplicate**, **uncertain_identity**,
**source_retrieval_failure**.

## Code

```
lexsentinel/sources/base.py       Observation; SnapshotTransport (saved pages); LiveTransport (permission, official host,
                                  10 s minimum gap, timeout, retries with doubling waits, page cap); SourceAdapter
lexsentinel/sources/indiacode.py  India Code: list pages, the "Recent Updated Acts" list, item pages, saved PDFs (sha256)
lexsentinel/sources/__init__.py   ADAPTERS = {"indiacode": IndiaCode}: a new source is one module and one line here
lexsentinel/eye.py                the coordinator: compare with the library, classify, record, history; run lock; due check
```

Adding e-Gazette, the Supreme Court or a High Court: write a `SourceAdapter` subclass whose `observe(transport)`
returns `Observation`s (title, year, official id, dates as printed, URL, file name/size, sha256 when the file is
available), add its rules under `sources` in `source_policy.json`, and list it in `ADAPTERS`. The coordinator,
the classes, the persistence and the review do not change. (Judgment sources will need their own `classify`
comparison against `cases`; the hook is `eye.classify`.)

## India Code: what the site allows (checked 2026-12-01)

| | Finding |
|---|---|
| Site | indiacode.gov.in, a DSpace 7 JavaScript app; pages need a browser. The old indiacode.nic.in only says "migrated". |
| robots.txt | Answers "Internal Server Error": no published crawl rules. No sitemap, no RSS. |
| **Terms of Use** | "**Not use any automated means to access the Portal for any purpose without our express written permission**" (https://indiacode.gov.in/info/term-of-use). Personal, non-commercial download is allowed. |
| Official API | "IndiaCode Legislative APIs on API Setu" (https://indiacode.gov.in/info/api-access). The API Setu directory pages are not readable without signing in; registration at partners.apisetu.gov.in. Endpoints, limits and cost: not yet known. |
| Authenticity | Legislative Department; the terms say the PDFs are "exact reproduction of officially adopted text" and the Acts are kept up to date with amendments. Repealed Acts (IPC, CrPC 1973, Evidence Act 1872) are no longer listed. |
| New Acts | Central Laws collection sorted by date issued, newest first (`/collections/69a0c1fb-...?spc.sf=dc.date.issued&spc.sd=DESC`): Act number, title, enactment date, `/act/<uuid>` link. 848 Acts, 10 per page. |
| Amendments | Home page "Recent Updated Acts" → View More: title and "Submission Date", newest first, ~43 pages. |
| Details | Item page `/items/<uuid>`: Act Year, Enact Date, Published date, Act Number, Department, Ministry, Title, Long Title, PDF name and size. |

**Decision (D23):** automatic access is off (`source_policy.json`, `sources.indiacode.automated_access_permitted: false`,
with the quoted reason). The Eye reads pages a person saved. Two ways to switch on live monitoring, both the
owner's decision: (1) register for the IndiaCode API on API Setu and write a `fetch` for it; (2) ask the
Legislative Department for written permission for a weekly browser check. Either way, record the reference in
`permission_reference`; `LiveTransport` refuses to run without it.

`C:\LexCrew_Librarian\fetch_act.py` (an earlier browser fetcher, not part of LexSentinel) is automated access
too; under these terms it should not be used without that permission.

## How to scan now

1. In a browser, open the India Code pages above (Central Laws newest first; Recent Updated Acts; any Act's item
   page) and save each one (Ctrl+S, "Webpage, complete" or "Text"). Optionally download an Act's PDF beside it.
2. `python -m lexsentinel eye scan --source indiacode --snapshots <that folder>` (add `--incremental` to skip pages
   already read; `--if-due` to scan only after `scan_every_days`).
3. `python -m lexsentinel eye report`; the Coverage page lists pending findings.

## Change detection

- A held Act is a potential amendment when the source's update date is later than the library's copies
  (`source_policy.json` `library.acts_obtained`, 2026-11-18: the file dates of the Act PDFs; the manifest's
  2026-06-01 is not the download date), when the official PDF's sha256 differs from the library copy's, or when
  the file name, size, date or Act number changed since the Eye last saw it.
- Titles written differently from the library's (another spelling) are "uncertain identity" with the library Act
  named, never "new".

## e-Gazette and the Supreme Court (not built)

| | e-Gazette of India | Supreme Court of India |
|---|---|---|
| Site | egazette.gov.in (reachable 2026-11-30) | sci.gov.in; AWS Open Data copy of its judgments |
| Before building | read its terms and robots.txt the same way; find its search-by-date pages | the same; some search pages have a CAPTCHA: never bypass it. The AWS bucket is public (CC-BY-4.0) and was already used for the library |
| Likely adapter | list notices by date; S.O./G.S.R. number, ministry, date, PDF | list judgments by date; neutral citation, parties, date, PDF; compare with `cases` |
