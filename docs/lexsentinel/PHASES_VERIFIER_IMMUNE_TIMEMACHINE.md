# Verifier, Immune System, Time Machine (built 2026-12-01, milestone 4)

## The Verifier (`lexsentinel/verify.py`)

`python -m lexsentinel verify <item>`. Deterministic checks on a retrieved file, stored in `lexsentinel_verifications`:
source on the official list; sha256 unchanged since retrieval; a real PDF with text; identity (Act: title words + year +
"ACT NO. n OF yyyy"; judgment: both parties on the first pages); jurisdiction ("BE it enacted by Parliament" or a State
legislature); assent date and commencement wording **as printed** (never guessed); not already in the library (sha256).
Outcome pass / fail / needs a person. `queue advance <item> verified` now requires a record that is not "fail", and a
named person.

**Post-ingestion** (`ingest.verify_after`): the library's document list has the exact sha256, the file is cut into
pieces, and `indexes/full/index_meta.json` was built from exactly the current chunk file. `ingested` requires it.
Checked on the real library: IPC (662 pieces) and Constitution (1,079 pieces) pass; an unknown file fails.

## The Immune System (`lexsentinel/immune.py`, `extract.treatments`)

Treatment words in the same sentence as a citation: overruled, partly overruled, not good law / per incuriam, reversed,
doubted, referred to a larger bench, distinguished, affirmed, followed / relied on. Attributed to the citation nearest
before the word, or the one after "overruling". Negations skipped. Headnote (reporter's summary) kept apart from the
court's words. Table `lexsentinel_treatments` (per judgment, per citation, per treatment, with the place).

- `immune alerts`: strong (2+ judgments, or court + headnote), single judgment, headnote only, questioned.
- `immune impact <id>`: who cites it; who **relied on it after** it was said to be overruled; the passages (pieces).
- `immune review <id> <status> --by <person>`: the ONLY way a standing is recorded (`lexsentinel_precedent_status`), with history.

Real library: overruled said 1,158 times in 828 judgments; followed 32,378. Recall against the 46 in
`judgments_aws/index/overruled.json`: **43 alerted (93%)**. Missed: ADM Jabalpur (Puttaswamy names it without a report
citation) and two others. Precision needs a person: "reversed" often describes appeal history (e.g. Surajpal Singh), and
a sentence can name the wrong one of two related judgments. Holding vs. passing remark is NOT decided by the code.

## The Time Machine (`lexsentinel/timemachine.py`)

`python -m lexsentinel timeline build`, then `python -m lexsentinel law-at "<law>" <section> <YYYY-MM-DD>`.

Events (append-only table `lexsentinel_law_events`, guarded against UPDATE/DELETE/DROP):
- assented: 783 Acts, from the printed date under the Act number;
- commenced: 593, the commencement clause as printed; a date only if one is printed;
- repealed_by: 131, from repeal sections such as BNS s.358, BNSS s.531, BSA s.170, with whether a savings clause is present;
- recorded facts (`legal_facts.json` "commencements"): BNS, BNSS, BSA from 2024-07-01 (Gazette numbers still to be confirmed).

Section maps: 2,047 rows from `C:\Legal RAG\Legal-Rag-ver_4\data\mappings\mapping.csv` (IPC to BNS, CrPC to BNSS,
IEA to BSA, Income-tax 1961 to 2025), with relation and confidence. Assent, commencement and repeal dates are kept apart.

**Not available yet:** Gazette publication dates and amendment effective dates (need the e-Gazette source); versions of
an Act's text over time (the library holds one copy per Act; an old Act and its replacement are both kept).

Checked on the real library: IPC 302 on 2020-03-15 gives IPC 302; on 2025-01-10 gives BNS 103 (savings clause noted);
CrPC 438 on 2024-08-01 gives BNSS 482; Evidence Act 65B on 2025-02-01 gives BSA 63 (before July 2024: the IEA, which
the library does not hold).

## Since milestone 5 (2026-12-01)
- `verify <item>` and `queue evidence <item>` are commands.
- The Immune System also links a case named without a citation, and an unlinked parallel citation, under the limits
  in DECISIONS D40, D41 and D44; all 46 known overruled judgments raise an alert.
- The Time Machine reads commencement footnotes and list-style repeals, and keeps dated copies of an Act's text
  (`law-text`, DECISIONS D35 to D37).
- Current numbers are in IMPLEMENTATION_STATUS.md.
