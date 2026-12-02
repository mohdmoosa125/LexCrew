Claude-as-writer through LexCrew's MCP tools, searching on its own (up to 6 searches per question), on the 74 NEW questions. Blind grading, developer's not a lawyer's.

- GOOD 61 / WEAK 12 / BAD 1 -> **82% GOOD** (one fixed search per question was 36 / 23 / 15 = 49%)
- 30 answers improved, none got worse.
- Causes of the 13 not GOOD: DATA 8 (State rent Acts, RBI and insurance rules, Income-tax Act, DPDP/SPDI Rules), RETRIEVAL 2 (N39 rural multiplier, N66 Shia rule), WRITING 3 (N37 POCSO s.9(p), N56 review of Katta Sujatha Reddy, N75 undertrial vs convict)
- Tables: claude_writer_ms/grade_N01-N38.md, claude_writer_ms/grade_N39-N75.md
- Caveat: 6 of the 74 questions were used to check the family-law search fix on 2026-12-02. The sealed fresh set (eval_rag/fresh_questions.jsonl, 50 questions) is the final test.
