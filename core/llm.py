"""One place where every agent talks to its language model: Ollama on this computer, nothing else.

Every agent uses qwen2.5:7b unless the .env file (or the Settings page) gives it another Ollama model.
No API keys, no outside services: questions and legal text never leave this computer.

The file is read again whenever it changes, so no restart is needed after editing it or after
changing a model on the Settings page.
"""
import collections
import copy
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]      # core/ -> project
ENV_FILE = Path(os.environ.get("NYAYA_ENV_FILE") or ROOT / ".env")

# setting name in .env -> (agent's name, what that agent does with a model)
AGENTS = {
    "JALLAD": ("Nexus", "understands the question and checks the laws found"),
    "CASE": ("CaseTrace", "turns Hindi or Hinglish into English before searching judgments"),
    "ANALYSIS": ("Insight", "writes the draft points"),
    "OPPOSING": ("Counterpoint", "attacks the points"),
    "CITATION": ("CiteProof", "checks that sources support what is said"),
    "COMPLIANCE": ("RiskShield", "screens for risk"),
    "WRITER": ("Scribe", "writes the final answer in plain words"),
}

DEFAULT_MODEL = "qwen2.5:7b"
DEFAULT_ADDRESS = "http://127.0.0.1:11434"
MODEL_NAME = re.compile(r"[A-Za-z0-9._:/\-]{1,120}")
CLOUD_MODEL = re.compile(r"[:\-]cloud$")             # Ollama "cloud" models run on someone else's computer
_cache = (None, {})
_writing = threading.Lock()
# every model call, for the benchmark and tracing: agent, start, seconds, attempt, outcome, tokens. In memory only,
# capped, and never the question or the reply (agents' prompts can hold what a person typed).
CALLS = collections.deque(maxlen=5000)


def _parallel():
    """How many model calls may run at once. Default 1: one 12 GB card, one 7B model, and two agents asking at
    the same moment only made both slower (and risked running out of memory). Set OLLAMA_PARALLEL in .env."""
    try:
        return max(1, int(read_env().get("OLLAMA_PARALLEL") or os.environ.get("OLLAMA_PARALLEL") or 1))
    except ValueError:
        return 1


QUEUE_LIMIT = 600                   # seconds a call may wait for its turn before it counts as unavailable


# ------------------------------------------------------------------ the .env file

def read_env():
    global _cache
    try:
        stamp = (str(ENV_FILE), ENV_FILE.stat().st_mtime_ns, ENV_FILE.stat().st_size)
    except OSError:
        return {}
    if _cache[0] != stamp:
        values = {}
        for line in ENV_FILE.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, _, value = line.partition("=")
                values[key.strip().upper()] = value.strip().strip('"').strip("'")
        _cache = (stamp, values)
    return _cache[1]


def write_env(changes):
    """Set some lines of .env, keeping every comment and every other line as it was."""
    global _cache
    if any("\n" in value or "\r" in value for value in changes.values()):
        raise ValueError("a setting cannot contain a line break")
    with _writing:
        lines = ENV_FILE.read_text(encoding="utf-8-sig").splitlines() if ENV_FILE.exists() else []
        missing = dict(changes)
        for number, line in enumerate(lines):
            found = re.match(r"\s*([A-Za-z0-9_]+)\s*=", line)
            name = found.group(1).upper() if found else None
            if name in changes:
                lines[number] = f"{name}={changes[name]}"
                missing.pop(name, None)
        lines += [f"{name}={value}" for name, value in missing.items() if value]
        part = ENV_FILE.with_name(ENV_FILE.name + ".part")        # ignored by git like every .env.* file
        part.write_text("\n".join(lines) + "\n", encoding="utf-8")
        os.replace(part, ENV_FILE)
        _cache = (None, {})


_slots = threading.BoundedSemaphore(_parallel())       # the model-call queue (read once, at start)


# ------------------------------------------------------------------ which model an agent uses

def address():
    """Where Ollama listens. Only an address on this computer is accepted."""
    base = (read_env().get("OLLAMA_URL") or DEFAULT_ADDRESS).rstrip("/")
    return base if runs_here({"model": "", "base_url": base}) else DEFAULT_ADDRESS


def settings(agent):
    """The Ollama model one agent uses. Its own line wins over the shared one."""
    env = read_env()
    model = env.get(f"{agent}_MODEL") or env.get("LLM_MODEL") or DEFAULT_MODEL
    if CLOUD_MODEL.search(model):
        model = DEFAULT_MODEL
    return {"provider": "ollama", "model": model, "base_url": address()}


def runs_here(s):
    """True only if the text never leaves this computer."""
    if CLOUD_MODEL.search(s["model"]):
        return False
    return urlparse(s["base_url"]).hostname in ("127.0.0.1", "localhost", "::1")


def is_local(agent):
    return runs_here(settings(agent))


def describe():
    return "\n".join(f"  {agent:11} ollama     {settings(agent)['model']:28} this computer" for agent in AGENTS)


def check_model(model):
    if not MODEL_NAME.fullmatch(model):
        raise ValueError("that model name has characters that are not allowed")
    if CLOUD_MODEL.search(model):
        raise ValueError("cloud models send text outside this computer; choose a downloaded model")


def choose(agent, model):
    """Save one agent's model."""
    if agent not in AGENTS:
        raise ValueError("unknown agent")
    check_model(model)
    write_env({f"{agent}_MODEL": model})


# ------------------------------------------------------------------ talking to Ollama

def fits(value, schema):
    """Does a reply have the fields and types asked for?"""
    kind = schema.get("type")
    if "enum" in schema:
        return value in schema["enum"]
    if kind == "object":
        return isinstance(value, dict) and all(
            key in value and fits(value[key], schema["properties"][key]) for key in schema.get("required", []))
    if kind == "array":
        return isinstance(value, list) and all(fits(item, schema["items"]) for item in value)
    expected = {"string": str, "boolean": bool, "integer": int}.get(kind)
    return expected is None or isinstance(value, expected)


def _request(url, body=None):
    headers = {"Content-Type": "application/json", "User-Agent": "legal-assistant-demo"}
    request = urllib.request.Request(url, None if body is None else json.dumps(body).encode(), headers)
    with urllib.request.urlopen(request, timeout=180) as reply:
        return json.load(reply)


def _reply(s, system, user, schema, temperature=0, seed=1, record=None):
    if not runs_here(s):
        raise ValueError("only models on this computer are allowed")
    body = {"model": s["model"], "stream": False, "format": schema, "keep_alive": "15m",
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "options": {"temperature": temperature, "seed": seed, "num_ctx": 12288, "num_predict": 1500}}
    if s["model"].startswith("qwen3"):          # qwen3 thinks aloud by default: slow, and it eats the reply length
        body["think"] = False
    answer = _request(f"{s['base_url']}/api/chat", body)
    if record is not None:                      # Ollama's own counts and timings (nanoseconds)
        record.update(prompt_tokens=answer.get("prompt_eval_count"), output_tokens=answer.get("eval_count"),
                      load_seconds=round((answer.get("load_duration") or 0) / 1e9, 3))
    content = answer["message"]["content"]
    value = json.loads(re.sub(r"^\s*```(?:json)?|```\s*$", "", content.strip()))
    if not fits(value, schema):
        raise ValueError("the reply did not have the fields asked for")
    return value


def _why(error):
    if isinstance(error, urllib.error.HTTPError):
        meaning = {404: "that model is not downloaded (run: ollama pull <model>)"}
        return f"error {error.code}: {meaning.get(error.code, error.reason)}"
    if isinstance(error, urllib.error.URLError):
        return "could not reach Ollama (is it running?)"
    if isinstance(error, json.JSONDecodeError):
        return "the reply was not in the form asked for"
    return str(error)


FIRST_TEMPERATURE = 0      # the first attempt is repeatable: the same question gives the same reply run to run,
FIRST_SEED = 42            # so the effect of a fix can be measured in one run (a caller may pass its own values)


_SAME = collections.OrderedDict()   # (model, prompts, schema, temperature, seed) -> the first-attempt reply
_SAME_MOST = 2048
_same_lock = threading.Lock()
REUSED = {"calls": 0}


def _same_key(s, system, user, schema, temperature, seed):
    return (s["model"], s.get("base_url"), system, user, json.dumps(schema, sort_keys=True), temperature, seed)


def ask(agent, system, user, schema, temperature=None, seed=None):
    """One structured answer, or None if the model cannot be used. Callers treat None as unsafe.

    2026-12-02: a reply to exactly the same request (model, both prompts, schema, temperature, seed) is reused.
    At temperature 0 with a fixed seed the model gives the same reply anyway; the benchmark audit found 6 of the
    47 calls per question were such repeats (mostly CiteProof re-checking a repaired point whose text did not
    change). Only a successful first attempt is kept; retries are never reused."""
    s = settings(agent)
    temperature = FIRST_TEMPERATURE if temperature is None else temperature
    seed = FIRST_SEED if seed is None else seed
    key = _same_key(s, system, user, schema, temperature, seed)
    with _same_lock:
        if key in _SAME:
            _SAME.move_to_end(key)
            REUSED["calls"] += 1
            return copy.deepcopy(_SAME[key])
    for attempt in range(2):            # one retry: a busy graphics card or a malformed reply is often a one-off
        record = {"agent": agent, "start": time.time(), "attempt": attempt + 1}
        if not _slots.acquire(timeout=QUEUE_LIMIT):         # the queue: one model call at a time by default
            _done(record, "queue_timeout")
            print(f"({agent} model unavailable: waited {QUEUE_LIMIT} s for the graphics card)", file=sys.stderr)
            return None
        record["wait"] = round(time.time() - record["start"], 3)
        record["_held"] = True
        try:                            # at temperature 0 the retry would repeat the same reply (or the same
                                        # endless loop, "token repeat limit reached"), so it is a little warmer
            value = _reply(s, system, user, schema, max(temperature, 0.3) if attempt else temperature,
                           seed=1 + attempt if attempt else seed, record=record)
            _done(record, "ok")
            if not attempt:
                with _same_lock:
                    _SAME[key] = copy.deepcopy(value)
                    while len(_SAME) > _SAME_MOST:
                        _SAME.popitem(last=False)
            return value
        except urllib.error.HTTPError as error:
            _done(record, f"http_{error.code}")
            if error.code < 500 or attempt:
                print(f"({agent} model unavailable: {_why(error)[:200]})", file=sys.stderr)
                return None
            time.sleep(3)
        except (OSError, ValueError, KeyError, IndexError, TypeError) as error:
            _done(record, "unreachable" if isinstance(error, urllib.error.URLError) else
                  "timeout" if isinstance(error, TimeoutError) else
                  "bad_json" if isinstance(error, json.JSONDecodeError) else
                  "wrong_fields" if isinstance(error, ValueError) else type(error).__name__)
            if attempt or isinstance(error, urllib.error.URLError):
                print(f"({agent} model unavailable: {_why(error)[:200]})", file=sys.stderr)
                return None
        except Exception as error:      # anything else (a reply cut off mid-way...): free the slot, report it
            _done(record, type(error).__name__)
            print(f"({agent} model unavailable: {type(error).__name__})", file=sys.stderr)
            return None
    return None


def _done(record, outcome):
    """Close one call: free its place in the queue (if it had one) and log it. seconds includes the wait."""
    if record.pop("_held", False):
        _slots.release()
    record.update(outcome=outcome, seconds=round(time.time() - record["start"], 3))
    CALLS.append(record)


def test(model):
    """Send one fixed question (nothing anyone typed) to see whether a model works."""
    check_model(model)
    s = {"provider": "ollama", "model": model, "base_url": address()}
    schema = {"type": "object", "properties": {"capital": {"type": "string"}}, "required": ["capital"]}
    started = time.time()
    try:
        value = _reply(s, "Answer in JSON.", "What is the capital of India?", schema)
    except (OSError, ValueError, KeyError, IndexError, TypeError) as error:
        return {"ok": False, "message": _why(error)[:200]}
    return {"ok": True, "message": f"it answered \"{str(value['capital'])[:40]}\" in {time.time() - started:.1f} seconds"}


def models():
    """The models downloaded in Ollama right now."""
    try:
        names = [m["name"] for m in _request(f"{address()}/api/tags")["models"]]
    except (OSError, KeyError, TypeError) as error:
        raise ValueError(_why(error)[:200]) from None
    other_kinds = re.compile(r"embed|whisper|tts|transcri|moderation|image|audio|rerank|guard", re.IGNORECASE)
    return sorted(name for name in names
                  if MODEL_NAME.fullmatch(name) and not other_kinds.search(name) and not CLOUD_MODEL.search(name))
