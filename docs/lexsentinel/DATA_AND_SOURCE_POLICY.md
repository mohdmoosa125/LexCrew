# LexSentinel: data and source policy

## One library

There is one legal library: the stores the chatbot answers from. LexSentinel reads them and never copies them.

| LexSentinel keeps | LexSentinel does not keep |
|---|---|
| the id of each library document and when it was last read | the text of any Act or judgment |
| each citation as written in the text (one short line) | the passage around a citation |
| a pointer to where it was found (document id, piece number) | titles of documents the library holds |
| its decision, the reason, and the history of changes | embeddings, vectors, a search index |
| for a document being collected: its web address, file fingerprint, who checked it | the document itself (the file stays where the person put it) |

All of it is in tables named `lexsentinel_*` inside the existing `judgments_aws/index/judgments.db`.
When a person asks to see a gap, the passage and titles are read from the library at that moment.

## Sources

The list is in `lexsentinel/source_policy.json`. Edit that file to change it.

- **Official** (may supply a document): India Code, e-Gazette, the Supreme Court, eCourts, the Legislative
  Department, other `.gov.in` and `.nic.in` sites, and the AWS Open Data copy of Supreme Court judgments.
- **Discovery only** (may tell us a document exists, never supply it): Indian Kanoon, PRS, LiveLaw, Bar and
  Bench, SCC Online, Casemine, Wikipedia and the like.
- **Anything else** is unknown and treated as discovery only.

A document from a non-official site cannot go past "Source Found". This is enforced in code and tested.

## Verification

For each candidate document LexSentinel records: the web address, the site, when it was retrieved, the sha256
fingerprint of the file, who verified it and what they checked. Before verification and again before
ingestion the fingerprint is recomputed. If the file changed, the step is refused.

- A named person verifies. A language model cannot.
- Approval is a ticket in the chatbot's lawyer review queue. An approved ticket for that exact file is required.
- "Ingested" is set only when the library is seen to hold the document, after the library's own ingestion ran.
- LexSentinel never invents a publication or commencement date. A notification without a date is "unresolved".

## Legal safety

- "Potentially missing" is a finding to check, not a fact. The report says so.
- A judgment is never deleted or marked bad by LexSentinel. Status changes are recorded and reviewable.
- Commentary and AI text are never treated as law. The model's output is a suggestion, labelled as such.
- High Court and foreign judgments are counted and left out of the queue, as the owner decided.

## Privacy

The optional chatbot signal (`signals.record`, not connected yet) keeps only the name of a law, such as
"Section 302, Indian Penal Code". It refuses text that does not look like a legal reference and never stores a
question or anything about the person. LexSentinel does not read `review_queue/` tickets other than the ones it
filed itself.

## Websites

The Roots MVP downloads nothing. When fetching is built (Phase 2 and 3): follow each site's terms and robots
file, go slowly, identify the client plainly, and use the public pages only. An earlier test found that the new
India Code site needs a real browser, and that probing its hidden interfaces is not acceptable.
