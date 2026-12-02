"""The Continuous Testing Engine: run the test suites, compare with RECORDED BASELINES, report REGRESSIONS.

A pass/fail answer says little about a library that changes and a model that wobbles. Each suite here produces
numbers ("metrics"); a person records them once as the baseline (`record_baseline`, with their name); every later
run is compared with that baseline and says in plain English what got worse.

    from lexsentinel import testing, config
    testing.run(config.Paths(), tier="quick")                     # about two minutes, no model needed
    testing.run(config.Paths(), tier="full")                      # also the chatbot's own model tests + fingerprints
    testing.record_baseline(config.Paths(), by="a person's name") # after an approved change

What it may touch:
  - it READS the library (read-only SQLite connections, file hashes);
  - it WRITES only two of LexSentinel's own tables: lexsentinel_test_runs (one row per suite per run) and
    lexsentinel_baselines (only in record_baseline);
  - every program it starts against the real library gets LEXSENTINEL_READONLY=1.
The one exception is the unit suite (`pytest lexsentinel/tests`): those tests build their own throw-away library in a
temp folder and must be able to write to it, so they cannot run read-only. When the code under test is an isolated
copy (a git worktree with a patch), the unit suite is instead told that the library is inside that copy, where there
is none, so it cannot find the real one.

Suites: lexsentinel_unit, lexsentinel_real, immune_benchmark, roots_coverage, library_invariants, index_consistency,
api_health (quick tier); chatbot:<script> for each script in ops_policy.json and retrieval (full tier).
"""
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ElementTree
from pathlib import Path

from . import config, store

QUICK = ("lexsentinel_unit", "lexsentinel_real", "immune_benchmark", "roots_coverage", "library_invariants",
         "index_consistency", "api_health")
TABLES = ("cases", "chunks", "bundles")                    # the library's judgment tables (never written from here)
COVERAGE_DROP = 0.5                                        # percentage points
HEALTH_TIMEOUT = 180                                       # seconds; health.py answers in a few
GUARD = "LEXSENTINEL_TESTRUN"                              # set for every pytest this engine starts
POSSIBLE = "possible regression (model variation?)"
NO_BASELINE = "no baseline recorded"
AFTER_INGESTION = ("A change is only expected after an approved ingestion; a person then re-records the baseline "
                   "(testing.record_baseline).")
RETRIEVAL_WHY = ("not built: eval_rag/benchmark/baseline.json holds no retrieval figures (its report says 'A. Retrieval: "
                 "Not measured'), so there is nothing recorded to compare with; and eval_rag/retrieval_bench.py loads the "
                 "embedding and reranking models on the graphics card and writes a file into eval_rag/results")
INVARIANT_NAMES = {
    "cases_rows": "the number of judgments (table cases)", "chunks_rows": "the number of judgment pieces (table chunks)",
    "bundles_rows": "the number of judgment bundles (table bundles)",
    "acts_documents_sha256": "the list of Acts (data_v2/documents/documents.jsonl)",
    "acts_chunker_hash": "the Acts piece set the search index names (chunker_hash)",
    "acts_chunks_sha256": "the Acts pieces file (chunks.jsonl)",
    "acts_index_built_from": "the pieces file the Acts search index was built from",
    "acts_index_matches_pieces": "whether the Acts search index was built from the current pieces file",
    "cases_fingerprint": "the content of the judgments table (cases)",
    "chunks_fingerprint": "the content of the judgment pieces table (chunks)",
    "bundles_fingerprint": "the content of the bundles table",
}


# ------------------------------------------------------------------ the regression rules (pure)

def compare(suite, baseline_metrics, metrics):
    """What got worse since the baseline, as plain-English sentences. Nothing is read or written here.
    A sentence that starts with "possible regression (model variation?)" is a warning, not a firm regression."""
    base, now = baseline_metrics or {}, metrics or {}
    if suite in ("lexsentinel_unit", "lexsentinel_real"):
        return _compare_tests(suite, base, now)
    if suite == "immune_benchmark":
        return _compare_immune(base, now)
    if suite == "roots_coverage":
        return _compare_coverage(base, now)
    if suite == "library_invariants":
        return _compare_invariants(base, now)
    if suite.startswith("chatbot:"):
        return _compare_figures(suite, base, now)
    return []                                              # index_consistency, api_health, retrieval: judged on their own


def firm(message):
    return not message.startswith(POSSIBLE)


def _compare_tests(suite, base, now):
    before, after, out = base.get("tests") or {}, now.get("tests") or {}, []
    bad = ("failed", "error")
    for test, was in sorted(before.items()):
        if was != "passed":
            continue
        got = after.get(test)
        if got is None:
            out.append(f"{suite}: {test} passed in the baseline and is no longer there")
        elif got in bad:
            out.append(f"{suite}: {test} passed in the baseline and now {'fails' if got == 'failed' else 'ends in an error'}")
        elif got == "skipped":
            out.append(f"{suite}: {test} passed in the baseline and is now skipped (it no longer runs)")
    for test, got in sorted(after.items()):
        if got in bad and before.get(test) not in ("passed", "failed", "error"):
            what = "a new test" if test not in before else "a test that was skipped in the baseline"
            out.append(f"{suite}: {test} ({what}) {'fails' if got == 'failed' else 'ends in an error'}")
    return out


def _compare_immune(base, now):
    if "alerted" not in base or "alerted" not in now or now["alerted"] >= base["alerted"]:
        return []
    lost = sorted(set(now.get("missed") or []) - set(base.get("missed") or []))
    return [f"immune_benchmark: {now['alerted']} of {now.get('known')} known overruled judgments raise an alert; the baseline "
            f"had {base['alerted']} of {base.get('known')}" + (f". No longer alerted: {', '.join(lost[:10])}" if lost else "")]


def _compare_coverage(base, now):
    out = []
    for key, name in (("coverage_percent", "citation coverage (all citations)"),
                      ("coverage_of_checkable_percent", "citation coverage (citations clear enough to check)")):
        was, got = base.get(key), now.get(key)
        if was is None or got is None:
            continue
        if was - got > COVERAGE_DROP:
            out.append(f"roots_coverage: {name} fell from {was}% to {got}%, a drop of {round(was - got, 2)} points "
                       f"(more than {COVERAGE_DROP} is a regression)")
    return out


def _compare_invariants(base, now):
    out = []
    for key, was in sorted(base.items()):
        name = INVARIANT_NAMES.get(key, key)
        if key not in now:
            if not key.endswith("_fingerprint"):           # fingerprints are only taken in the full tier
                out.append(f"library_invariants: {name} could not be read this time (the baseline has {_short(was)})")
            continue
        if now[key] != was:
            out.append(f"library_invariants: {name} changed (baseline {_short(was)}, now {_short(now[key])}). {AFTER_INGESTION}")
    return out


def _short(value):
    text = str(value)
    return text if len(text) <= 16 else text[:12] + "..."


def direction(label):
    """'up' when a higher figure is worse (wrong things accepted), 'down' when a lower one is, None when unknown."""
    low = label.lower()
    if "accepted" in low:
        return "up"
    if "kept" in low or "removed" in low or "worded correctly" in low:
        return "down"
    return None


def _compare_figures(suite, base, now):
    out = []
    if now.get("exit_code") not in (0, None) and base.get("exit_code") == 0:
        out.append(f"{suite}: the script ended with exit code {now['exit_code']}; in the baseline it ended normally")
    for label, was in sorted(base.items()):
        way = direction(label)
        if way is None or not _figure(was):
            continue
        got = now.get(label)
        if not _figure(got):
            out.append(f"{suite}: the figure '{label}' is no longer printed (baseline {was[0]} of {was[1]})")
            continue
        # count what went wrong, so a test set that grew or shrank is still compared fairly
        worse = (got[0] - was[0]) if way == "up" else ((got[1] - got[0]) - (was[1] - was[0]))
        if worse <= 0:
            continue
        text = f"{suite}: '{label}' was {was[0]} of {was[1]} in the baseline and is now {got[0]} of {got[1]}"
        out.append(f"{POSSIBLE}: {text}" if worse == 1 else text)
    return out


def _figure(value):
    return isinstance(value, (list, tuple)) and len(value) == 2 and all(isinstance(v, int) for v in value)


# ------------------------------------------------------------------ reading a script's printed figures

FIGURE = re.compile(r"(\d+)\s+of\s+(\d+)")
PREFIX = re.compile(r"^\s*([^:|]{1,60}):\s+(?=\S)")


def figures(text):
    """Every "N of M" a test script printed, with its label: {label: [n, m]}.

    "wrong sentences accepted: 0 of 10 | sound sentences kept: 6 of 7"     two labels
    "first set: sound points kept 2 of 4 | planted errors removed 8 of 8"  "first set: sound points kept", "first set: planted ..."
    "references: 3 of 3 worded correctly, widened rewrites rejected"       "references worded correctly"
    """
    out = {}
    for line in (text or "").splitlines():
        if not FIGURE.search(line):
            continue
        prefix = ""
        head = PREFIX.match(line)
        if head and not FIGURE.match(line, head.end()):      # "first set: sound points kept 2 of 4": a name for the line
            prefix, line = head.group(1).strip(), line[head.end():]
        for part in line.split("|"):
            end = 0
            for m in FIGURE.finditer(part):
                before = part[end:m.start()].strip(" \t,;:.-")
                after = re.split(r"[,;|.]|\d+\s+of\s+\d+", part[m.end():], maxsplit=1)[0].strip(" \t:-")
                end = m.end()
                label = before
                if after and direction(before) is None:
                    label = f"{before} {after}".strip()
                if prefix:
                    label = f"{prefix}: {label}" if label else prefix
                label = label or "figure"
                name, n = label, 2
                while name in out:
                    name, n = f"{label} #{n}", n + 1
                out[name] = [int(m.group(1)), int(m.group(2))]
    return out


# ------------------------------------------------------------------ starting other programs

class _Run:
    """What one call of run() shares between its suites."""

    def __init__(self, paths, tier, code_root, runner):
        self.paths, self.tier, self.runner = paths, tier, runner
        self.code_root = Path(code_root) if code_root else config.ROOT
        self.project = config.LIBRARY_ROOT                  # the real project folder: the chatbot's programs and .env
        self.isolated = self.code_root.resolve() != Path(config.LIBRARY_ROOT).resolve()   # a copy of the code elsewhere
        try:
            self.policy = config.ops_policy()
        except (OSError, ValueError):
            self.policy = {}
        self.cache = {}

    def timeout(self, name, default):
        return int((self.policy.get("timeouts_seconds") or {}).get(name) or default)

    def env(self, readonly=True, real=False, library=None):
        env = dict(os.environ)
        env.update(PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")
        for name in ("LEXSENTINEL_REAL", "LEXSENTINEL_READONLY"):
            env.pop(name, None)
        if self.isolated or library is not None:
            env["LEXSENTINEL_LIBRARY_ROOT"] = str(library if library is not None else self.project)
        if readonly:
            env["LEXSENTINEL_READONLY"] = "1"
        if real:
            env["LEXSENTINEL_REAL"] = "1"
        return env

    def call(self, command, cwd, env, timeout):
        """(finished process, None) or (None, why it did not finish). Never raises for a program's own failure."""
        try:
            return self.runner([str(c) for c in command], cwd=str(cwd), env=env, timeout=timeout, capture_output=True,
                               text=True, encoding="utf-8", errors="replace"), None
        except subprocess.TimeoutExpired:
            return None, f"timed out after {timeout} seconds"
        except (OSError, subprocess.SubprocessError) as error:
            return None, f"could not be started: {error!r}"[:300]

    def library_db(self):
        """A read-only connection to the library's database (SQLite itself refuses any write on it)."""
        db = sqlite3.connect(f"{Path(self.paths.db).resolve().as_uri()}?mode=ro", uri=True, timeout=60)
        db.row_factory = sqlite3.Row
        return db

    def rows(self, db, table):
        key = f"rows:{table}"
        if key not in self.cache:
            self.cache[key] = db.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
        return self.cache[key]


def _result(own, metrics=None, why=None):
    return {"own": own, "metrics": metrics or {}, "why": why}


# ------------------------------------------------------------------ suites 1 and 2: pytest

def read_junit(path):
    """{test: passed | failed | error | skipped} from the report pytest wrote."""
    tests = {}
    for case in ElementTree.parse(path).getroot().iter("testcase"):
        name = f"{case.get('classname')}::{case.get('name')}" if case.get("classname") else case.get("name")
        kinds = {child.tag for child in case}
        tests[name] = "error" if "error" in kinds else "failed" if "failure" in kinds else "skipped" if "skipped" in kinds else "passed"
    return tests


def inside_test_run():
    """True inside a pytest that this engine started: such a run must never start the test suites again."""
    return os.environ.get(GUARD) == "1"


def _pytest(run, target, real):
    if inside_test_run():
        return _result("not_run", why="already inside a test run")
    if not (run.code_root / target).exists():
        return _result("not_run", why=f"{target} is not in {run.code_root}")
    folder = Path(tempfile.mkdtemp(prefix="lexsentinel_tests_"))
    try:
        report = folder / "junit.xml"
        command = [sys.executable, "-B", "-m", "pytest", target, "-q", "-p", "no:cacheprovider", "--junitxml", report]
        if real:
            env = run.env(readonly=True, real=True)
        else:                                               # unit tests write to their own temp library (see module text)
            env = run.env(readonly=False, library=run.code_root if run.isolated else None)
        env[GUARD] = "1"                                    # the tests it runs may call this engine: no nesting
        done, why = run.call(command, run.code_root, env, run.timeout("pytest", 1800))
        if done is None:
            return _result("fail", why=why)
        try:
            tests = read_junit(report)
        except (OSError, ElementTree.ParseError):
            tail = " ".join(((getattr(done, "stderr", "") or "") + (getattr(done, "stdout", "") or "")).split())[-300:]
            return _result("fail", why=f"pytest wrote no report (exit code {getattr(done, 'returncode', None)}): {tail}")
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    count = lambda kind: sum(1 for v in tests.values() if v == kind)          # noqa: E731
    metrics = {"passed": count("passed"), "failed": count("failed"), "errors": count("error"), "skipped": count("skipped"),
               "tests": tests}
    if metrics["failed"] or metrics["errors"]:
        broken = sorted(t for t, v in tests.items() if v in ("failed", "error"))
        return _result("fail", metrics, f"{len(broken)} test(s) do not pass: {', '.join(broken[:5])}")
    if not tests:
        return _result("fail", metrics, "pytest found no tests")
    if real and not metrics["passed"]:
        return _result("not_run", metrics, "every real-library test was skipped")
    return _result("pass", metrics)


def suite_lexsentinel_unit(run):
    return _pytest(run, "lexsentinel/tests", real=False)


def suite_lexsentinel_real(run):
    return _pytest(run, "lexsentinel/tests/test_real_library.py", real=True)


# ------------------------------------------------------------------ suite 3: the Immune System's recall

IMMUNE_SCRIPT = ("import json, sqlite3, sys\n"
                 "from pathlib import Path\n"
                 "from lexsentinel import immune\n"
                 "db = sqlite3.connect(Path(sys.argv[1]).resolve().as_uri() + '?mode=ro', uri=True)   # read-only\n"
                 "db.row_factory = sqlite3.Row\n"
                 "known = json.loads(open(sys.argv[2], encoding='utf-8').read())\n"
                 "print(json.dumps(immune.check_against(db, list(known))))\n")


def suite_immune_benchmark(run):
    """How many judgments of the known-overruled list raise an alert. Runs the code in code_root, read-only."""
    known = Path(run.paths.judgments_db).with_name("overruled.json")
    if not known.is_file():
        return _result("not_run", why=f"the list of known overruled judgments is not at {known}")
    if not Path(run.paths.db).is_file():
        return _result("fail", why="the library's database cannot be read")
    done, why = run.call([sys.executable, "-B", "-c", IMMUNE_SCRIPT, Path(run.paths.db).resolve(), known], run.code_root,
                         run.env(readonly=True),
                         run.timeout("step", 3600))
    if done is None:
        return _result("fail", why=why)
    try:
        got = json.loads((done.stdout or "").strip().splitlines()[-1])
        metrics = {"known": int(got["known"]), "alerted": int(got["alerted"]), "missed": list(got["missed"])}
    except (ValueError, KeyError, IndexError, TypeError):
        tail = " ".join((getattr(done, "stderr", "") or "").split())[-300:]
        return _result("fail", why=f"the check gave no result (exit code {getattr(done, 'returncode', None)}): {tail}")
    return _result("pass", metrics)


# ------------------------------------------------------------------ suite 4: citation coverage (Roots)

def suite_roots_coverage(run):
    """The same figures the coverage page shows (coverage_pages.py), from lexsentinel_mentions."""
    try:
        db = run.library_db()
    except sqlite3.Error as error:
        return _result("fail", why=f"the library's database cannot be read: {error}")
    try:
        rows = db.execute("SELECT m.status, SUM(m.count) FROM lexsentinel_mentions m JOIN lexsentinel_docs d USING(doc_id) "
                          "WHERE d.present=1 AND COALESCE(m.status,'') != 'self' GROUP BY m.status").fetchall()
    except sqlite3.Error as error:
        return _result("not_run", why=f"the citation tables cannot be read ({error}); has 'lexsentinel run' been done?")
    finally:
        db.close()
    refs = {r[0]: r[1] or 0 for r in rows}
    total, available = sum(refs.values()), refs.get("available", 0)
    checkable = available + refs.get("potentially_missing", 0)
    if not total:
        return _result("not_run", why="no citations are recorded yet; run 'lexsentinel run' first")
    return _result("pass", {"total": total, "available": available, "checkable": checkable,
                            "coverage_percent": round(100 * available / total, 2),
                            "coverage_of_checkable_percent": round(100 * available / checkable, 2) if checkable else None})


# ------------------------------------------------------------------ suite 5: the library must not change by itself

def file_sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def table_fingerprint(db, table):
    """sha256 over every row of a table, ordered by its first column. Read-only; about a minute on the real library."""
    digest = hashlib.sha256()
    for row in db.execute(f'SELECT * FROM "{table}" ORDER BY 1'):
        for value in row:
            digest.update(b"\x00" if value is None else value if isinstance(value, bytes) else str(value).encode("utf-8"))
            digest.update(b"\x1f")
        digest.update(b"\x1e")
    return digest.hexdigest()


def _acts_files(paths):
    acts = Path(paths.acts_dir)
    meta_file = acts / "indexes" / "full" / "index_meta.json"
    meta = json.loads(meta_file.read_text(encoding="utf-8")) if meta_file.is_file() else None
    chunks = acts / "chunks" / str((meta or {}).get("chunker_hash") or paths.chunker_hash) / "chunks.jsonl"
    return acts / "documents" / "documents.jsonl", meta, chunks


def suite_library_invariants(run):
    metrics, wrong = {}, []
    try:
        db = run.library_db()
        try:
            for table in TABLES:
                metrics[f"{table}_rows"] = run.rows(db, table)
            if run.tier == "full" and (run.policy.get("testing") or {}).get("full_fingerprint", True):
                for table in TABLES:
                    metrics[f"{table}_fingerprint"] = table_fingerprint(db, table)
        finally:
            db.close()
    except sqlite3.Error as error:
        wrong.append(f"the judgment tables cannot be read: {error}")
    try:
        documents, meta, chunks = _acts_files(run.paths)
        if documents.is_file():
            metrics["acts_documents_sha256"] = file_sha256(documents)
        else:
            wrong.append(f"the list of Acts is not at {documents}")
        if meta is None:
            wrong.append("the Acts search index has no index_meta.json")
        else:
            metrics["acts_chunker_hash"] = meta.get("chunker_hash")
            metrics["acts_index_built_from"] = meta.get("chunks_sha256")
            if chunks.is_file():
                metrics["acts_chunks_sha256"] = file_sha256(chunks)
                metrics["acts_index_matches_pieces"] = metrics["acts_chunks_sha256"] == meta.get("chunks_sha256")
                if not metrics["acts_index_matches_pieces"]:
                    wrong.append("the Acts search index was not built from the current pieces file (run 'legal-rag index' again)")
            else:
                wrong.append(f"the Acts pieces file is not at {chunks}")
    except (OSError, ValueError) as error:
        wrong.append(f"the Acts store cannot be read: {error}")
    return _result("fail" if wrong else "pass", metrics, "; ".join(wrong) or None)


# ------------------------------------------------------------------ suite 6: stores and indexes are in step

def index_constants(run):
    """DIM and the bytes per number, read from judgments_aws/index.py as text (the file is not run)."""
    for root in (run.code_root, config.ROOT, run.project):
        source = Path(root) / "judgments_aws" / "index.py"
        if source.is_file():
            text = source.read_text(encoding="utf-8", errors="replace")
            dim = re.search(r"^DIM\s*=\s*(\d+)", text, re.M)
            width = re.search(r"size\s*==\s*pieces\s*\*\s*DIM\s*\*\s*(\d+)", text)
            if dim and width:
                return int(dim.group(1)), int(width.group(1))
    return None


def suite_index_consistency(run):
    constants = index_constants(run)
    if constants is None:
        return _result("not_run", why="the vector size rule could not be read from judgments_aws/index.py")
    dim, width = constants
    metrics, wrong = {"dim": dim}, []
    try:
        db = run.library_db()
        try:
            pieces = run.rows(db, "chunks")
        finally:
            db.close()
        vectors = Path(run.paths.judgments_db).with_name("vectors.f16")
        size = vectors.stat().st_size if vectors.exists() else 0
        metrics.update(pieces=pieces, vector_bytes=size, expected_vector_bytes=pieces * dim * width)
        if size != pieces * dim * width:
            wrong.append(f"judgment vectors and pieces are out of step: the vectors file has {size} bytes, "
                         f"{pieces} pieces need {pieces * dim * width}")
    except sqlite3.Error as error:
        wrong.append(f"the judgment pieces cannot be counted: {error}")
    try:
        documents, _, chunks = _acts_files(run.paths)
        listed = [json.loads(line)["source_file"] for line in documents.read_text(encoding="utf-8").splitlines() if line.strip()]
        have = set()
        with open(chunks, encoding="utf-8") as handle:
            for line in handle:
                if line.strip():
                    have.add(json.loads(line).get("source_file"))
        without = sorted(name for name in listed if name not in have)
        metrics.update(acts_documents=len(listed), acts_documents_with_pieces=len(listed) - len(without),
                       acts_documents_without_pieces=without[:20])
        if without:
            wrong.append(f"{len(without)} Act document(s) have no pieces: {', '.join(without[:5])}")
    except (OSError, ValueError, KeyError) as error:
        wrong.append(f"the Acts store cannot be read: {error!r}")
    return _result("fail" if wrong else "pass", metrics, "; ".join(wrong) or None)


# ------------------------------------------------------------------ suite 7: is the chatbot able to answer

def health(run):
    """health.py --json, once per run: {"report": {...}} or {"why": "..."}."""
    if "health" in run.cache:
        return run.cache["health"]
    script = Path(run.project) / "core" / "health.py"
    if not script.is_file():
        out = {"missing": True, "why": f"health.py is not in {run.project}"}
    else:
        done, why = run.call([sys.executable, "-B", "core/health.py", "--json"], run.project, run.env(readonly=True),
                             min(HEALTH_TIMEOUT, run.timeout("step", HEALTH_TIMEOUT)))
        if done is None:
            out = {"why": why}
        else:
            try:
                text = done.stdout or ""
                out = {"report": json.loads(text[text.index("{"):])}
            except ValueError:
                out = {"why": f"health.py gave no report (exit code {getattr(done, 'returncode', None)})"}
    run.cache["health"] = out
    return out


def ollama_down(run):
    """Why the model cannot be used right now, or None when it can."""
    got = health(run)
    if "report" not in got:
        return got["why"]
    ollama = got["report"].get("ollama") or {}
    if ollama.get("ok"):
        return None
    return f"Ollama cannot be used: {ollama.get('detail') or 'no detail given'}"


def suite_api_health(run):
    got = health(run)
    if "report" not in got:
        return _result("not_run" if got.get("missing") else "fail", why=got["why"])
    report = got["report"]
    part = lambda name: report.get(name) or {}                                  # noqa: E731
    metrics = {"healthy": report.get("healthy"), "ollama_ok": part("ollama").get("ok"), "model": part("ollama").get("model"),
               "gpu_ok": part("gpu").get("ok"), "acts_ok": part("acts").get("ok"), "acts_pieces": part("acts").get("pieces"),
               "judgments_ok": part("judgments").get("ok"), "cases": part("judgments").get("cases")}
    wrong = [f"{name}: {part(name).get('detail') or 'not readable'}" for name in ("acts", "judgments") if part(name).get("ok") is not True]
    if wrong:
        return _result("fail", metrics, "the chatbot's library check failed: " + "; ".join(wrong))
    down = ollama_down(run)
    if down:
        return _result("not_run", metrics, down + " (the libraries are readable)")
    return _result("pass", metrics)


# ------------------------------------------------------------------ suite 8: the chatbot's own model tests (full tier)

def chatbot_suite(script):
    def suite(run):
        if not (Path(run.project) / script).is_file():
            return _result("not_run", why=f"{script} is not in {run.project}")
        down = ollama_down(run)
        if down:
            return _result("not_run", why=f"needs the model. {down}")
        timeout = run.timeout("chatbot_test", 900)
        done, why = run.call([sys.executable, "-B", script], run.project, run.env(readonly=True), timeout)
        if done is None:
            return _result("fail", why=why)
        code = getattr(done, "returncode", None)
        metrics = {"exit_code": code, **figures(done.stdout)}       # the printed text itself is not kept
        return _result("pass" if code == 0 else "fail", metrics, None if code == 0 else f"the script ended with exit code {code}")
    return suite


def suite_retrieval(run):
    return _result("not_run", why=RETRIEVAL_WHY)


SUITES = {"lexsentinel_unit": suite_lexsentinel_unit, "lexsentinel_real": suite_lexsentinel_real,
          "immune_benchmark": suite_immune_benchmark, "roots_coverage": suite_roots_coverage,
          "library_invariants": suite_library_invariants, "index_consistency": suite_index_consistency,
          "api_health": suite_api_health}


def suite_names(tier="quick", policy=None):
    names = list(QUICK)
    if tier == "full":
        if policy is None:
            try:
                policy = config.ops_policy()
            except (OSError, ValueError):
                policy = {}
        names += [f"chatbot:{script}" for script in (policy.get("testing") or {}).get("chatbot_scripts") or []]
        names.append("retrieval")
    return names


# ------------------------------------------------------------------ the engine

def baselines(db):
    """{suite: {"metrics": ..., "recorded_at": ..., "recorded_by": ...}}; empty when none can be read."""
    try:
        rows = db.execute("SELECT suite, recorded_at, recorded_by, metrics FROM lexsentinel_baselines").fetchall()
    except sqlite3.Error:
        return {}
    return {r[0]: {"recorded_at": r[1], "recorded_by": r[2], "metrics": json.loads(r[3] or "{}")} for r in rows}


def run(paths, tier="quick", code_root=None, cycle_id=None, record=True, only=None, runner=subprocess.run):
    """Run the suites of a tier and compare each with its recorded baseline. See the module text for what is touched."""
    if tier not in ("quick", "full"):
        raise ValueError("tier is 'quick' or 'full'")
    state = _Run(paths, tier, code_root, runner)
    names = suite_names(tier, state.policy)
    if only is not None:
        wanted = set(only)
        unknown = sorted(n for n in wanted if n not in names and n != "chatbot")
        if unknown:
            raise ValueError(f"no such suite in the {tier} tier: {', '.join(unknown)}")
        names = [n for n in names if n in wanted or ("chatbot" in wanted and n.startswith("chatbot:"))]
    writable = record and not store.readonly()
    db, known = None, {}
    try:
        db = store.open_db(paths) if writable else state.library_db()
        known = baselines(db)
    except (sqlite3.Error, store.NoLibrary, store.ReadOnly, OSError) as error:
        config.log.warning("event=testing_no_database error=%r", error)
        db = None
    result = {"outcome": "pass", "tier": tier, "code_root": str(state.code_root), "started": store.now(), "suites": {},
              "regressions": [], "recorded": False}
    try:
        for name in names:
            started, clock = store.now(), time.time()
            function = SUITES.get(name) or (chatbot_suite(name.split(":", 1)[1]) if name.startswith("chatbot:") else suite_retrieval)
            try:
                got = function(state)
            except Exception as error:                       # one broken suite never stops the others
                config.log.exception("event=test_suite_crashed suite=%s", name)
                got = _result("fail", why=f"the suite itself broke: {error!r}"[:300])
            entry = {"outcome": got["own"], "metrics": got["metrics"], "regressions": [],
                     "why_not_run": got["why"] if got["own"] == "not_run" else None, "note": None, "seconds": 0.0}
            notes = [got["why"]] if got["why"] and got["own"] == "fail" else []
            if got["own"] != "not_run":
                if name in known:
                    entry["regressions"] = compare(name, known[name]["metrics"], got["metrics"])
                    if any(firm(r) for r in entry["regressions"]):
                        entry["outcome"] = "regression"
                    notes.append(f"compared with the baseline of {known[name]['recorded_at']} by {known[name]['recorded_by']}")
                else:
                    notes.append(NO_BASELINE)
            entry["note"] = "; ".join(notes) or None
            entry["seconds"] = round(time.time() - clock, 1)
            result["suites"][name] = entry
            result["regressions"] += entry["regressions"]
            if writable and db is not None:
                kept = dict(entry["metrics"])
                if entry["why_not_run"] or entry["note"]:
                    kept["_note"] = entry["why_not_run"] or entry["note"]
                with db:
                    db.execute("INSERT INTO lexsentinel_test_runs(cycle_id, suite, tier, code_root, started, finished, outcome, "
                               "metrics, regressions) VALUES(?,?,?,?,?,?,?,?,?)",
                               (cycle_id, name, tier, str(state.code_root), started, store.now(), entry["outcome"],
                                json.dumps(kept, ensure_ascii=False), json.dumps(entry["regressions"], ensure_ascii=False)))
                result["recorded"] = True
            config.log.info("event=test_suite suite=%s outcome=%s seconds=%s", name, entry["outcome"], entry["seconds"])
    finally:
        if db is not None:
            db.close()
    outcomes = {s["outcome"] for s in result["suites"].values()}
    result["outcome"] = ("regression" if "regression" in outcomes else "fail" if "fail" in outcomes
                         else "incomplete" if "not_run" in outcomes else "pass")
    result["finished"] = store.now()
    return result


def record_baseline(paths, by, suites=None, tier="quick"):
    """A person records today's figures as the baseline every later run is compared with.
    Only a suite that really ran and produced figures is recorded; the others keep their earlier baseline."""
    by = (by or "").strip()
    if not by:
        raise ValueError("say who records the baseline (by=...)")
    if store.readonly():
        raise store.ReadOnly("recording a baseline writes, and this is a read-only run")
    done = run(paths, tier=tier, record=False, only=suites)
    stamp, recorded, skipped = store.now(), [], {}
    db = store.open_db(paths)
    try:
        with db:
            for name, entry in done["suites"].items():
                if entry["outcome"] == "not_run" or not entry["metrics"]:
                    skipped[name] = entry["why_not_run"] or entry["note"] or "it produced no figures"
                    continue
                old = db.execute("SELECT recorded_at, recorded_by FROM lexsentinel_baselines WHERE suite=?", (name,)).fetchone()
                db.execute("INSERT OR REPLACE INTO lexsentinel_baselines(suite, recorded_at, recorded_by, metrics) VALUES(?,?,?,?)",
                           (name, stamp, by, json.dumps(entry["metrics"], ensure_ascii=False)))
                store.record(db, "baseline", name, "recorded", f"{old[0]} by {old[1]}" if old else None, stamp, actor=by,
                             note=f"tier {tier}; the suite's own result was '{entry['outcome']}'")
                recorded.append(name)
    finally:
        db.close()
    config.log.info("event=baseline_recorded by=%s suites=%s", by, ",".join(recorded))
    return {"recorded": recorded, "skipped": skipped, "by": by, "at": stamp, "tier": tier,
            "outcomes": {name: entry["outcome"] for name, entry in done["suites"].items()}}


def latest(db):
    """The most recent run of each suite, for a status page."""
    try:
        rows = db.execute("SELECT test_id, cycle_id, suite, tier, code_root, started, finished, outcome, metrics, regressions "
                          "FROM lexsentinel_test_runs WHERE test_id IN (SELECT MAX(test_id) FROM lexsentinel_test_runs "
                          "GROUP BY suite) ORDER BY suite").fetchall()
    except sqlite3.Error:
        return []
    names = ("test_id", "cycle_id", "suite", "tier", "code_root", "started", "finished", "outcome", "metrics", "regressions")
    out = []
    for row in rows:
        entry = dict(zip(names, row))
        entry["metrics"] = json.loads(entry["metrics"] or "{}")
        entry["regressions"] = json.loads(entry["regressions"] or "[]")
        out.append(entry)
    return out
