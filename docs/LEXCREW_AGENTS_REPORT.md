# LexCrew Agents Report

As of 2026-12-02

## Summary

LexCrew answers Indian-law questions with two teams of agents:

- **Nine chatbot agents** that answer a question.
- **Five LexSentinel agents** that look after the library.

Everything runs on this computer. Every chatbot agent uses the local model `qwen3:8b` through Ollama, and no paid service is used. The library holds 863 Acts and 38,404 Supreme Court judgments.

The idea behind the design is that the model reads language, but code takes every decision that must not vary. That is why:

- most agents check the model's work with fixed rules;
- every point must quote its source word for word;
- risky answers go to a lawyer.

On the last test (104 questions, 2 December), 42% of answers were fully correct and 34% partly correct. These grades are the developer's, not a lawyer's. The 90% target is not met yet.

## How a question travels through the agents

A question passes through up to nine agents. Nexus, the supervisor, decides each next step.

```mermaid
flowchart TD
    P[Person asks<br/>in English or Hinglish] --> N[Nexus - supervisor<br/>understands and routes]
    N -->|same question approved before| S[Saved answer] --> D[Answer delivered<br/>with citations]
    N -->|both at once| L[LexScan<br/>searches 863 Acts]
    N -->|both at once| C[CaseTrace<br/>searches 38,404 judgments]
    L --> I[Insight<br/>writes up to 6 quoted points]
    C --> I
    I --> O[Counterpoint<br/>does each point fit the case?]
    O --> V[CiteProof<br/>is each quote supported?]
    O -.->|weak points go back, at most 2 rounds| I
    V -.->|weak points go back, at most 2 rounds| I
    V --> R[RiskShield<br/>risky? send to a lawyer]
    R --> W[Scribe<br/>plain-words answer, re-checked]
    W --> Q[Lawyer review<br/>every answer, for now]
    Q --> D
```

1. **Saved answer:** if a lawyer approved the same question before, that answer is reused and no research runs.
2. **Research:** otherwise both researchers search at the same time.
3. **Points and checks:** Insight writes quoted points, and three checkers test them. Weak points go back to Insight at most twice.
4. **Nexus stays in charge:** every agent reports back to Nexus. Nexus can also ask the person for missing facts, or stop with "cannot answer".

## The chatbot agents, one by one

Each agent exists because an earlier version made a specific mistake. The table says what each one fixes and how.

| Agent | Why it was created | What it does | Uses the model? | Code |
| --- | --- | --- | --- | --- |
| Nexus (supervisor) | The model's reading of a question changes from run to run, so fixed decisions must be made by code | Reads the question. Code finds the place, the date and the law's own words for everyday crime terms. Splits the question into up to 4 parts and asks the person if facts are missing. Sends out both researchers. Sets aside laws that do not fit (regional Acts; IPC and CrPC for events after 1 July 2024). Refuses foreign law. Hands out every next step. | Yes, to read the question | `agents/nexus/` |
| LexScan (Acts researcher) | To find the exact law in 863 Acts | Searches by meaning and by keyword. Returns whole sections, because a condition often sits in the next piece. Follows "section X" cross-references. Keeps at most 6 results. | Code only | `agents/lexscan/researchers.py` |
| CaseTrace (judgments researcher) | To find Supreme Court support in 38,404 judgments | Searches the judgments and cleans scanned text. Labels each sentence as facts, argument, reasoning or holding. Keeps at most 5 results. | Only to translate the question | `agents/casetrace/` |
| Insight (analyst) | Every point must name its source and copy its words | Writes up to 6 numbered points (P1, P2...), each with a quote of at least 25 characters. In a repair round it fixes only the points named. | Yes | `agents/insight/analysis.py` |
| CiteProof (citation checker) | To catch points the sources do not support | Code checks that the source exists, the quote is really in it and the numbers match. The model then gives one of five verdicts, from supported to contradicted. Judgment points are checked twice. | Yes, after code checks | `agents/insight/analysis.py` |
| Counterpoint (opposing counsel) | A true point can fit the wrong person or situation | Marks each point as answers, related, wrong situation or off topic. Code lists left-out provisos, time limits and punishments. Its objections are final. | Yes | `agents/counterpoint/opposing.py` |
| RiskShield (compliance) | Arrest, custody, violence, sexual offences, self-harm and running deadlines need a lawyer | Two separate nets, word rules and a model screen; either can send the answer to a lawyer. Adds helplines. If the model is down, the answer is held. | Yes, plus word rules | `agents/riskshield/compliance.py` |
| Scribe (answer writer) | People need a plain answer that adds nothing to the law | Rewrites each checked point in plain words, up to 4 tries, and checks each rewrite again. If all tries fail, it uses the checked words. Fixed shape: short answer, details, important points, citations kept apart. Refuses an answer whose points do not answer the question. | Yes | `agents/scribe/answer_writer.py` |
| Lawyer Review | A lawyer must sign off risky answers | Pauses the answer and opens a ticket on the `/lawyer` page. An approved answer is saved and reused only for the same question, place and period, if it is under 180 days old and on the same library version. | No | `agents/lawyer_review/` |

The app also has five small helper steps that are not agents: start a new turn, ask the person, explain, deliver, and "cannot answer". The web search step inside each researcher is not connected yet.

## LexSentinel: the agents that look after the library

LexSentinel keeps the chatbot's library complete and current. It was built because nobody tracked three things:

- which laws the library's own documents cite but the library does not hold;
- which copies are out of date;
- which judgments are no longer good law.

It runs beside the chatbot, never inside it. The chatbot never imports it, and keeps working if LexSentinel is stopped or broken.

**One-library rule (set by the owner, 2026-12-01).** LexCrew is the only legal RAG system. LexSentinel reuses the chatbot's storage, indexes and ingestion, and has no database of its own. Its tables, all named `lexsentinel_*`, live inside the existing judgment database. It stores only ids, pointers and decisions, never law text.

### The team (one LangGraph graph, `lexsentinel/team.py`)

| Agent | Why it exists | What it does | Uses the model? |
| --- | --- | --- | --- |
| Cataloguer and Extractor | The library's own documents show what law it needs | Reads every document once, finds every citation by fixed rules, and writes each in one comparable form | No |
| Gap Finder | A failed look-up is not proof that a law is missing | Gives every citation one of six results (available, potentially missing, ambiguous, unresolved, unsupported, extraction failure). Keeps the to-do list with its full history. | No |
| Second Opinion | Some citations are unclear | Asks the model which candidate a citation means. The answer is saved only as a suggestion. | Yes, suggestions only |
| Maintainer | Official sources change | Checks the permitted official sources that are due, then rebuilds the timeline | No |
| Health Analyst | The owner needs one view of library health | Writes the report, the citation graph and samples for hand checks | No |

### The six abilities ("pillars")

1. **Roots** finds gaps from what the library itself cites.
2. **The Eye** watches official sources, but only to discover. Supreme Court open data is the only live source. India Code is blocked by its Terms of Use. e-Gazette is read from PDFs already saved.
3. **The Verifier** checks a new file automatically: official source, fingerprint, not already held, readable text, right law. It certifies nothing by itself.
4. **The Immune System** reads how later judgments treat earlier ones and raises alerts. All 46 known overruled judgments raise one. Only a person records a judgment's standing.
5. **The Time Machine** answers which law, and which words, applied on a given date.
6. **The Knowledge Engine** runs the cycle observe, analyse, test, repair, validate. The model writes repairs on a separate branch, and they are never merged without the owner. The Coverage page shows the result at http://127.0.0.1:8765/coverage.

### How a missing law gets into the library

Discovered → Source found → Retrieved → Verified → Staged → Approved → Ingested

An item moves one stage at a time and cannot skip ahead.

1. **Source found:** only official sites pass this stage.
2. **Verified and Staged:** a named person must sign each. Any name starting `ai:`, `model:` or `bot:` is refused.
3. **Approved:** a lawyer approves on the `/lawyer` page.
4. **Ingested:** a person stops the app and runs the library's own ingestion. "Ingested" is set only after a check sees that the library really holds the document.

## Safety rules the agents must follow

The agents are allowed to read, suggest and check. The decisions that matter stay with code or a person.

**Chatbot agents**

- No point without a source: every point quotes its source word for word, and code checks the quote is really there.
- The model can never add a law, number or section that is not in the sources.
- A model failure is never a legal "no". It is marked "unavailable", and the answer is held or goes to a lawyer.
- Foreign-law questions are refused by code.
- IPC, CrPC 1973 and the Evidence Act are set aside unless the event was before 1 July 2024.
- Repairs are limited to at most 2 rounds of point repair and 2 full redos. After that, the case goes to a lawyer.
- Right now every answer goes to a lawyer first (`REVIEW_EVERYTHING`, a demo setting).

**LexSentinel agents may never**

- verify, stage, approve or ingest a document by themselves;
- change whether a judgment is still good law;
- let the model change any status (the model only suggests);
- fetch from India Code (its Terms of Use forbid automated access without permission);
- create a second database or index, or store law text;
- merge a code repair without the owner.

## Current status

All agents work end to end. The main gaps are:

- answer accuracy;
- the missing link from chatbot misses to LexSentinel;
- decisions waiting for a person.

| Area | State | Number |
| --- | --- | --- |
| Chatbot answers (104-question test, qwen3:8b) | Works, accuracy below target | 42% fully correct, 34% partly, 15% wrong, 9% wrongly refused. Developer grades; no lawyer grades yet |
| Library coverage (LexSentinel Roots) | Works | 57.5% of all citations point to something held (78.9% of those clear enough to check) |
| Laws added through LexSentinel | Done | IPC, CrPC 1973, Constitution |
| LexSentinel tests | Pass | 156 automated + 35 real-library cases |
| Chatbot-to-LexSentinel "missing law" link | Not connected | Planned; waiting for the owner's approval of the plan |
| Web search inside the researchers | Not connected | |
| Real ingestion of an approved document | Never run for real | |

**Top laws still missing:**

| Law | Citing documents | Note |
| --- | --- | --- |
| Indian Evidence Act 1872 | 3,278 | No official PDF on this computer |
| Industrial Disputes Act 1947 | 1,563 | |
| Land Acquisition Act 1894 | 1,493 | |

**Waiting for a person**

- [ ] Sign "verified" for item 1, the Industrial Disputes Act 1947. Its checks passed; it is historical law, repealed from 21 November 2025.
- [ ] Approve or change the plan for the chatbot-to-LexSentinel link.
- [ ] Decide whether LexSentinel's model should be `qwen2.5:14b`. The 7b model failed the repair drill; 14b passed.
- [ ] Get India Code permission or an API Setu registration.
- [ ] Review the 46 overruled-judgment alerts, 12 possibly out-of-date copies and 96 citation conflicts.
- [ ] Decide whether to install LexSentinel's scheduled task.
- [ ] Turn off "every answer to a lawyer" after the demo.
