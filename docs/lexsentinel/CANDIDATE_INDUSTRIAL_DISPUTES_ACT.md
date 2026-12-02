# Candidate for the law library: The Industrial Disputes Act, 1947 (collection item 1)

Prepared by LexSentinel on 2026-12-01. **Nothing has been approved or ingested.** The full record:
`python -m lexsentinel queue evidence 1`.

## Why this document

- The library does not hold it. **1,563 Supreme Court judgments in the library cite it** (6,340 references), for
  example *Rajasthan SRTC v. Krishna Kant* (1995) and *LIC v. D. J. Bahadur* (1980). It is the second most-cited
  missing Act (the first, the Indian Evidence Act 1872, has no official copy on this computer).
- Without it the chatbot cannot show the words of s.2A, s.25F, s.33C and the other sections those judgments discuss.

## Where it comes from (provenance)

| | |
|---|---|
| Official source | https://www.labour.gov.in/static/uploads/2025/06/cb8f0f7945404bf95ecb48a22fa339e0.pdf (Ministry of Labour and Employment, a `.gov.in` site on the official list) |
| File on this computer | `C:\Data\2 Central Acts\the-industrial-disputes-act-1947__labour13790-d774e8dd__bilingual.pdf`, from the owner's archive. **Not downloaded again.** |
| sha256 | `f9a4cf7ebd67f330f92e54d08161c4e74ba4f43039e0f978c776d1270d7cc60b`: the same now, at retrieval, and in the archive's `INDEX.csv` (which records the same address) |
| Kept safe by | git in `C:\Data` (blob `2a2587471e87d45b7b9e26b9d5ea96f83d096a3b`, commit `abeac75`, 2026-11-30, remote github.com/mohdmoosa125/data) |
| What it is | India Code's consolidated text (PDF author "INDIA CODE", made 2020-02-19), 54 pages, English. **No "as on" date is printed**, so any amendment made after early 2020 may be missing. |

## Legal status (from the library's own text)

- **Repealed with effect from 21 November 2025** by the Industrial Relations Code, 2020, s.104(1)(c). The date comes
  from the commencement footnote in the library's copy of the Code: "21st day of November, 2025 — vide Notification
  No. S.O. 5320(E), dated 21st November, 2025, see Gazette of India, Extraordinary, Part II, sec. 3(ii)".
- **Savings:** s.104(2) keeps things done under the old Act; s.104(3) applies s.6 of the General Clauses Act, 1897;
  s.104(1A) keeps tribunals working until the Code's own bodies function.
- So this is a **historical law**, like the IPC and the CrPC already in the library. It is needed to read judgments
  decided before 21 November 2025 and pending matters saved by s.104. It must not be presented as current law.
  `law-at "Industrial Disputes Act, 1947" 2A 2025-12-01` answers "Industrial Relations Code"; for 2024 it answers the
  1947 Act.

## Verifier (automatic checks; they certify nothing)

| Check | Result |
|---|---|
| Official source | pass: labour.gov.in |
| Fingerprint unchanged | pass |
| Not already in the library | pass |
| Readable PDF with text | pass: 54 pages |
| Identity | pass: "ACT NO. 14 OF 1947"; title words and year match the gap |
| Jurisdiction | pass: central (enacted before 1950, "It is hereby enacted as follows", and it "extends to the whole of India") |
| Dates as printed | assent 11 March 1947; "shall come into force on the first day of April, 1947" |

## What happens next (each step needs a person)

1. **A person checks and signs verification**, for example by comparing a few sections with the labour.gov.in copy:
   `python -m lexsentinel queue advance 1 verified --by "<name>" --note "<what was checked>"`
2. Staging: `python -m lexsentinel queue advance 1 staged --file "<the same file>" --by "<name>"`
3. Lawyer approval: `python -m lexsentinel queue request-approval 1 --by "<name>"` puts a ticket on the /lawyer page.
4. Only after approval: stop the app, then `python -m lexsentinel queue ingest 1 --run`. The file is copied to
   `corpus\The_Industrial_Disputes_Act,_1947_EN.pdf` and the library's own `legal-rag ingest` and
   `legal-rag index --variant full` run. Back up `data_v2` first, as before. Then `lexsentinel resolve` and
   `queue advance 1 ingested`, which runs the post-ingestion check.

Points for the reviewing lawyer: the text has no printed date, so it may lack post-2020 amendments, and the Act is
repealed. Whether the chatbot should label it "repealed 21 Nov 2025" in answers is a decision for the owner.
