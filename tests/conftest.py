"""Puts the project, core/ and every agents/<name>/ on the import path for the tests."""
import sys as _sys
from pathlib import Path as _Path
_HOME = _Path(__file__).resolve().parents[1]
_sys.path[1:1] = [str(_p) for _p in [_HOME, _HOME / "core", *sorted((_HOME / "agents").glob("*"))]
                  if _p.is_dir() and str(_p) not in _sys.path]      # the project, core/ and every agents/<name>/

collect_ignore = ["manual"]        # tests/manual: scripts that need Ollama, run by hand
