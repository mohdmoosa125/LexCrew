"""Is LexCrew able to answer right now? Read-only checks, no question is sent to any agent.

    & "C:\\RAG System\\.venv\\Scripts\\python.exe" health.py          plain report, exit code 0 = healthy
    & "C:\\RAG System\\.venv\\Scripts\\python.exe" health.py --json

`check()` returns the same as a dict, so the web app can serve it as a health endpoint.
"""
import sys as _sys
from pathlib import Path as _Path
_HOME = _Path(__file__).resolve().parents[1]
_sys.path[1:1] = [str(_p) for _p in [_HOME, _HOME / "core", *sorted((_HOME / "agents").glob("*"))]
                  if _p.is_dir() and str(_p) not in _sys.path]      # the project, core/ and every agents/<name>/
import json
import sqlite3
import subprocess
import sys
from pathlib import Path

import llm

ROOT = Path(__file__).resolve().parents[1]
GPU_HEADROOM_MIB = 1500         # below this much free memory, a second model or the reranker may not fit


def ollama():
    try:
        tags = llm._request(f"{llm.address()}/api/tags")
        loaded = llm._request(f"{llm.address()}/api/ps")
    except (OSError, ValueError) as error:
        return {"ok": False, "detail": llm._why(error)}
    model = llm.settings("ANALYSIS")["model"]
    have = {m["name"] for m in tags.get("models", [])}
    running = {m["name"]: m for m in loaded.get("models", [])}
    return {"ok": model in have, "model": model, "downloaded": model in have, "loaded_in_gpu": model in running,
            "context": (running.get(model) or {}).get("context_length"),
            "detail": "" if model in have else f"run: ollama pull {model}"}


def gpu():
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=memory.used,memory.total", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=10).stdout.split(",")
        used, total = int(out[0]), int(out[1])
    except (OSError, ValueError, IndexError, subprocess.SubprocessError) as error:
        return {"ok": None, "detail": f"nvidia-smi not readable: {error}"}
    return {"ok": total - used >= GPU_HEADROOM_MIB, "used_mib": used, "total_mib": total,
            "detail": "" if total - used >= GPU_HEADROOM_MIB else "graphics card nearly full"}


def libraries():
    out = {}
    meta = ROOT / "library" / "acts" / "indexes" / "full" / "index_meta.json"
    try:
        m = json.loads(meta.read_text(encoding="utf-8"))
        out["acts"] = {"ok": m.get("chunk_count", 0) > 0, "pieces": m.get("chunk_count"), "built": m.get("built_at")}
    except (OSError, ValueError) as error:
        out["acts"] = {"ok": False, "detail": str(error)}
    db = ROOT / "library" / "judgments" / "judgments.db"
    try:
        with sqlite3.connect(f"file:{db}?mode=ro", uri=True) as con:
            out["judgments"] = {"ok": True, "cases": con.execute("SELECT COUNT(*) FROM cases").fetchone()[0]}
    except sqlite3.Error as error:
        out["judgments"] = {"ok": False, "detail": str(error)}
    return out


def check():
    parts = {"ollama": ollama(), "gpu": gpu(), **libraries(),
             "queue": {"ok": True, "parallel_model_calls": llm._parallel()}}
    return {"healthy": all(p["ok"] is not False for p in parts.values()), **parts}


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    report = check()
    if "--json" in sys.argv:
        print(json.dumps(report, indent=1))
    else:
        print("HEALTHY" if report["healthy"] else "NOT HEALTHY")
        for name, part in report.items():
            if name != "healthy":
                mark = {True: "ok ", False: "BAD", None: "?  "}[part["ok"]]
                print(f"  {mark} {name:10} " + ", ".join(f"{k}={v}" for k, v in part.items() if k != "ok" and v not in ("", None)))
    sys.exit(0 if report["healthy"] else 1)


if __name__ == "__main__":
    main()
