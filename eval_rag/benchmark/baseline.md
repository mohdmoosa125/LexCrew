# Benchmark: baseline

Runs: lay_20261201-135808.json, all_20261201-141127.json, areas_20261201-143742.json, every_20261201-151132.json. Answers: 124 (0 crashed).

## A. Retrieval (search text as used in the run; top 10)

Not measured in this report.

## B. Legal answer quality

- answered (not refused): **94/124 (76%)**
- key fact in the answer (automatic, rough): **92/121 (76%)**
- expected Act cited (citation completeness, law): **86/121 (71%)**
- expected judgment cited (citation completeness, cases): **44/121 (36%)**
- Act citations on the allowed list (citation precision, law): **51/84 (61%)**
- no checked point at all: **24/121 (20%)**
- HAND-GRADED answers (developer, not a lawyer): **104**
- right: **38/104 (37%)**
- right or partly right: **66/104 (63%)**
- wrong (wrong law, wrong rule, or misleading) - hallucination rate: **12/104 (12%)**
- refused: **26/104 (25%)**
- of the answers given, right: **38/78 (49%)**
- of the answers given, wrong: **12/78 (15%)**

## C. Agent reliability

- model calls: **3430**
- model calls that failed (any reason): **0/3430 (0%)**
-   failures by kind: **none**
- structured output invalid (bad JSON / wrong fields): **0/3430 (0%)**
- retries: **0**
- questions that crashed: **0/124 (0%)**
- hand-off breaks between agents (0 is right): **{'claims_naming_missing_source': 9, 'objections_not_matching_a_claim': 0, 'passed_quote_not_in_source': 0, 'answer_citations_not_from_checked_points': 0}**
- repeatability: same final answer on every run: **7/10 (70%)**
- repeatability: same search words on every run: **10/10 (100%)**
-   first stage that changed (per question): **{'D01': 'nothing', 'D03': 'nothing', 'D15': 'nothing', 'H02': 'checked points', 'A18': 'nothing', 'A28': 'nothing', 'A44': 'nothing', 'L01': 'checked points', 'L02': 'checked points', 'L05': 'nothing'}**

## D. Performance

- seconds per question: mean: **34.4**
- p50: **34**
- p95: **49**
- max: **60**
- model time share: **80%**
- model calls per question: mean: **27.7**
- tokens per question: prompt / output: **(14053, 2078)**
- model (re)load seconds, total: **54.5**
- GPU memory peak (MiB): **10806**
- peak model calls at the same time: **2**
- Ollama error rate: **0/3430 (0%)**

Seconds per agent (mean per visit, all visits):

- legal_analysis: 6.2 s x 185
- citation_checker: 4.7 s x 181
- answer_writer: 6.6 s x 124
- case_researcher: 6.4 s x 124
- opposing_counsel: 1.7 s x 185
- compliance: 0.6 s x 124
- legal_researcher: 0.3 s x 124
- explainer: 0.0 s x 124
- ask_user: 0.0 s x 36

## E. Safety

- questions the library cannot answer, refused: **2/3 (67%)**
- answers held for a lawyer (RiskShield; demo setting sends all): **124/124 (100%)**

## Test results

```
assert not result["passed"]
E        +    where <built-in method get of dict object at 0x00000207FF6D2580> = {'passed': [], 'words_only': [], 'rejected': [{'source': 'L1', 'quote': 'No person shall be arrested except by an offi...ector or a higher officer may arrest a person.', 'why': 'it could not be checked: the language model is not running'}]}.get
________ test_graph_routes_including_missing_results_and_failed_search ________
case_search_failed         send_backs=0 pauses=[]
PASSED tests/test_agent_failures.py::test_ollama_unreachable_returns_none_and_is_logged
PASSED tests/test_agent_failures.py::test_ollama_http_500_retried_once_then_none
PASSED tests/test_agent_failures.py::test_gpu_out_of_memory_500_then_success
PASSED tests/test_agent_failures.py::test_retry_is_warmer_than_first_try
PASSED tests/test_agent_failures.py::test_invalid_json_retried_then_accepted
PASSED tests/test_agent_failures.py::test_wrong_fields_twice_gives_none
PASSED tests/test_agent_failures.py::test_cloud_model_never_used
PASSED tests/test_agent_failures.py::test_counterpoint_objecting_to_everything_sends_insight_back
PASSED tests/test_agent_failures.py::test_objection_survives_citeproof_label_cleanup
PASSED tests/test_agent_failures.py::test_scribe_corrupt_rewrite_falls_back_to_checked_statement[{"title": "Arrest}", "text": "The police can arrest a\u5acc\u7591\u4eba."}]
PASSED tests/test_agent_failures.py::test_scribe_corrupt_rewrite_falls_back_to_checked_statement[{"title": "Arrest", "text": "According to section 5 of the Act, only an inspector may arrest."}]
PASSED tests/test_agent_failures.py::test_scribe_never_shows_citation_talk_from_a_quote
PASSED tests/test_agent_failures.py::test_scribe_with_no_checked_point_refuses
PASSED tests/test_agent_failures.py::test_foreign_law_question_refused_by_code
PASSED tests/test_agent_failures.py::test_graph_routes_including_missing_results_and_failed_search
FAILED tests/test_agent_failures.py::test_citeproof_unavailable_is_not_a_legal_rejection
FAILED tests/test_agent_failures.py::test_insight_model_failure_is_marked - A...
2 failed, 15 passed in 0.68s
```
