"""Where things are, and the rules LexSentinel follows. Nothing here opens a file for writing."""
import sys as _sys
from pathlib import Path as _Path
_HOME = _Path(__file__).resolve().parents[1]
_sys.path[1:1] = [str(_p) for _p in [_HOME, _HOME / "core", *sorted((_HOME / "agents").glob("*"))]
                  if _p.is_dir() and str(_p) not in _sys.path]      # the project, core/ and every agents/<name>/
import json
import logging
import os
import sys
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

sys.dont_write_bytecode = True                  # like researchers.py: leave the earlier project's folder untouched

ROOT = Path(__file__).resolve().parent.parent
# where the library's data is. Normally the project folder; an isolated copy of the code (a git worktree used by
# the testing and repair engine) is pointed at the real library with this, and then runs read-only
LIBRARY_ROOT = Path(os.environ.get("LEXSENTINEL_LIBRARY_ROOT") or ROOT)
OPS_POLICY_FILE = Path(os.environ.get("LEXSENTINEL_OPS_POLICY") or Path(__file__).with_name("ops_policy.json"))
LAW_PROJECT = Path(os.environ.get("LEGAL_RAG_PROJECT_ROOT") or "C:/RAG System")
THIS_YEAR = date.today().year
MIN_DOCS_FOR_VARIANT = 3      # a dated Act name must be cited by this many documents before it counts as a real Act
POLICY_FILE = Path(os.environ.get("LEXSENTINEL_POLICY") or Path(__file__).with_name("source_policy.json"))

STATUSES = ("available", "potentially_missing", "ambiguous", "unresolved", "unsupported", "extraction_failure")
log = logging.getLogger("lexsentinel")


@dataclass
class Paths:
    """The library's stores. LexSentinel has no store of its own: its working tables (all named
    lexsentinel_*) are added to the library's existing judgment database, and nowhere else."""
    acts_dir: Path = field(default_factory=lambda: LIBRARY_ROOT / "library" / "acts")
    corpus_dir: Path = field(default_factory=lambda: LIBRARY_ROOT / "library" / "acts_pdfs")
    judgments_db: Path = field(default_factory=lambda: LIBRARY_ROOT / "library" / "judgments" / "judgments.db")
    old_judgments: Path = field(default_factory=lambda: LIBRARY_ROOT / "library" / "judgments_2026")
    judgment_pdfs: Path = field(default_factory=lambda: LIBRARY_ROOT / "library" / "judgments_2026_pdfs")   # where step2_judgments.py reads PDFs
    chunker_hash: str | None = None             # None: the hash the chatbot itself uses right now
    state_db: Path | None = None                # tests and dry runs only. The command line never sets it.

    @property
    def db(self) -> Path:
        """Where the lexsentinel_* tables are: the library's own database."""
        return Path(self.state_db or self.judgments_db)

    @property
    def log_file(self) -> Path:
        return self.db.with_name("lexsentinel.log")


def use_law_project(paths: Paths) -> None:
    """Point the earlier project's code at the same folders researchers.py uses."""
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    os.environ.setdefault("LEGAL_RAG_PROJECT_ROOT", str(LAW_PROJECT))
    os.environ.setdefault("LEGAL_RAG_DATA_DIR", str(paths.acts_dir))
    os.environ.setdefault("LEGAL_RAG_CORPUS_DIR", str(paths.corpus_dir))


_library = None


def pattern_library():
    """The chatbot's own rules for spotting Acts and sections (configs/legal_patterns.yaml)."""
    global _library
    if _library is None:
        from legal_rag import wiring
        _library = wiring.load_pattern_library(wiring.load_settings())
    return _library


def leading():
    """judgments_aws/leading.py: the chatbot's own rules for matching a cited case to a judgment."""
    folder = str(ROOT / "judgments_aws")
    if folder not in sys.path:
        sys.path.insert(0, folder)
    import leading as module
    return module


def policy() -> dict:
    return json.loads(POLICY_FILE.read_text(encoding="utf-8"))


def start_logging(paths: Paths, verbose: bool = False) -> None:
    """One line per event, key=value, to the screen and to lexsentinel.log beside the library's database."""
    if log.handlers:
        return
    shape = logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%Y-%m-%d %H:%M:%S")
    screen = logging.StreamHandler(sys.stderr)
    screen.setFormatter(shape)
    log.addHandler(screen)
    try:
        to_file = logging.FileHandler(paths.log_file, encoding="utf-8")
        to_file.setFormatter(shape)
        log.addHandler(to_file)
    except OSError as error:
        log.warning("event=log_file_unavailable error=%r", error)
    log.setLevel(logging.DEBUG if verbose else logging.INFO)


def ops_policy() -> dict:
    return json.loads(OPS_POLICY_FILE.read_text(encoding="utf-8"))


# Data moved into library/ on 2026-12-01. Paths recorded before that (append-only history) are mapped here.
MOVED = {"data_v2": "library/acts", "corpus": "library/acts_pdfs", "judgments_aws/index": "library/judgments",
         "judgments_aws/raw": "library/judgments_raw", "judgments_aws/processed": "library/judgments_processed",
         "judgments_all": "library/judgments_2026", "judgments_index": "library/judgments_2026_index",
         "data/SC Judgments": "library/judgments_2026_pdfs"}


# The owner's archive C:\Data moved to library/source_data on 2026-12-02.
ARCHIVE_MOVED = {"C:/Data": ROOT / "library" / "source_data"}


def relocated(path):
    """The file's place now: the recorded path if it still exists, else the same file inside library/."""
    path = Path(path)
    if path.exists():
        return path
    text = path.as_posix()
    for old, new in ARCHIVE_MOVED.items():
        if text.casefold() == old.casefold():
            return Path(new)
        if text.casefold().startswith(old.casefold() + "/"):
            return Path(new) / text[len(old) + 1:]
    try:
        rest = path.resolve().relative_to(ROOT.resolve())
    except ValueError:
        return path
    text = rest.as_posix()
    for old, new in MOVED.items():
        if text == old or text.startswith(old + "/"):
            return ROOT / (new + text[len(old):])
    return path
