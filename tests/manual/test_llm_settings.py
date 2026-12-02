"""Check the .env rules, and a real answer from Ollama on this computer (needs it running).

    & "C:\\RAG System\\.venv\\Scripts\\python.exe" test_llm_settings.py
"""
import sys as _sys
from pathlib import Path as _Path
_HOME = _Path(__file__).resolve().parents[2]
_sys.path[1:1] = [str(_p) for _p in [_HOME, _HOME / "core", *sorted((_HOME / "agents").glob("*"))]
                  if _p.is_dir() and str(_p) not in _sys.path]      # the project, core/ and every agents/<name>/
import sys
import tempfile
from pathlib import Path

import llm

SCHEMA = {"type": "object", "properties": {"capital": {"type": "string"}}, "required": ["capital"]}


def with_env(text):
    folder = Path(tempfile.mkdtemp())
    llm.ENV_FILE = folder / ".env"
    llm.ENV_FILE.write_text(text, encoding="utf-8")
    llm._cache = (None, {})


def main():
    sys.stdout.reconfigure(encoding="utf-8")

    with_env("")
    assert llm.settings("WRITER") == {"provider": "ollama", "model": "qwen2.5:7b", "base_url": "http://127.0.0.1:11434"}
    with_env("LLM_MODEL=qwen3:8b\nWRITER_MODEL=llama3.1:8b\n")
    assert llm.settings("WRITER")["model"] == "llama3.1:8b" and llm.settings("ANALYSIS")["model"] == "qwen3:8b"
    # nothing may leave this computer: outside addresses and cloud models are refused
    with_env("OLLAMA_URL=https://far.example\nWRITER_MODEL=gpt-oss:120b-cloud\n")
    assert llm.settings("WRITER") == {"provider": "ollama", "model": "qwen2.5:7b", "base_url": "http://127.0.0.1:11434"}
    assert all(llm.is_local(agent) for agent in llm.AGENTS)
    for bad in ("gpt-oss:120b-cloud", "has space"):
        try:
            llm.choose("WRITER", bad)
            raise AssertionError(f"accepted {bad}")
        except ValueError:
            pass
    llm.choose("WRITER", "qwen2.5:7b")
    assert llm.read_env()["WRITER_MODEL"] == "qwen2.5:7b"
    assert llm.fits({"capital": "x"}, SCHEMA) and not llm.fits({"town": "x"}, SCHEMA) and not llm.fits({"capital": 3}, SCHEMA)
    print("settings rules: all checks passed")

    with_env("LLM_MODEL=qwen2.5:7b\n")
    reply = llm.ask("JALLAD", "Answer in JSON.", "What is the capital of India?", SCHEMA)
    print(f"ollama: {reply}")
    assert reply and "delhi" in reply["capital"].lower()
    with_env("OLLAMA_URL=http://127.0.0.1:9\n")
    assert llm.ask("JALLAD", "s", "u", SCHEMA) is None
    print("unreachable Ollama: handled, returns nothing")


if __name__ == "__main__":
    main()
