"""Claude answer-writer (optional): Claude writes the answer from LexCrew's OWN retrieved sources.

Switched on only when BOTH are set in the environment before the app starts:
    LEXCREW_WRITER=claude
    ANTHROPIC_API_KEY=<your key>          (read from the environment only; never written to any file)
Optional: LEXCREW_CLAUDE_MODEL (default claude-opus-5-5), LEXCREW_CLAUDE_EFFORT (default high),
          LEXCREW_CLAUDE_TIMEOUT seconds (default 180).

What it does: takes the law sections and judgment passages LexScan and CaseTrace found (trimmed the same way as the
MCP server, mcp_server/server.py), sends them with the MCP server's answer rules to Claude, and asks for a fixed JSON
answer: a short answer, points (each with its source label and a word-for-word quote), and what is not covered.
Code then checks every point: its source label must be one that was sent, and its quote must appear word for word in
that source's text. A point that fails is dropped. If no point passes, the answer is a clean refusal.
The usual Scribe guard (answer_writer.guard_unsupported_law) then removes any Act named that is not a source.

Any API error, timeout, refusal or missing key raises ClaudeWriterError; the graph then falls back to the local
agents (Insight, Counterpoint, CiteProof, Scribe) and adds a warning. Note: with this writer ON, the question and
the retrieved legal text are sent to Anthropic's servers (it is a paid service).
"""
import importlib.util
import json
import os
import re
import sys
from pathlib import Path

import answer_writer

DEFAULT_MODEL = "claude-opus-5-5"
DEFAULT_EFFORT = "high"
DEFAULT_TIMEOUT = 180.0
MAX_POINTS = 6
MIN_QUOTE_CHARS = 20
# models that take the server-side refusal fallback (beta); for any other model it is left out
FALLBACK_MODELS = {"claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5", "claude-fable-5-1", "claude-fable-5-2"}
FALLBACK_BETA = "server-side-fallback-2026-07-01"

_SERVER = Path(__file__).resolve().parents[2] / "mcp_server" / "server.py"


class ClaudeWriterError(Exception):
    """The Claude writer could not be used. The message is ours (never the key, never the API's raw text)."""


# ------------------------------------------------------------------ switches

def wanted():
    """The owner asked for the Claude writer (LEXCREW_WRITER=claude). The key is checked when it runs."""
    return os.environ.get("LEXCREW_WRITER", "").strip().casefold() == "claude"


def has_key():
    return bool(os.environ.get("ANTHROPIC_API_KEY", "").strip())


def enabled():
    return wanted() and has_key()


def model():
    return os.environ.get("LEXCREW_CLAUDE_MODEL", "").strip() or DEFAULT_MODEL


def _timeout():
    try:
        return float(os.environ.get("LEXCREW_CLAUDE_TIMEOUT") or DEFAULT_TIMEOUT)
    except ValueError:
        return DEFAULT_TIMEOUT


# ------------------------------------------------------------------ the MCP server's rules and trimming (one copy)

def _server():
    """mcp_server/server.py, loaded by path (its rules and its trim are the single source of truth)."""
    loaded = sys.modules.get("lexcrew_mcp_server")
    if loaded is None:
        spec = importlib.util.spec_from_file_location("lexcrew_mcp_server", _SERVER)
        loaded = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(loaded)
        sys.modules["lexcrew_mcp_server"] = loaded
    return loaded


# ------------------------------------------------------------------ the sources Claude may use

def sources_of(state):
    """[{"id", "kind", "name", "label", "text", "full"}] from the researchers' hits, trimmed like server.py.
    Web results are left out: the answer comes from the library only."""
    server = _server()
    out = []
    for h in ((state.get("legal_result") or {}).get("hits")) or []:
        if h.get("origin") == "web" or not (h.get("text") or "").strip() or not h.get("act"):
            continue
        text, _ = server._trim(h["text"], server.ACT_TEXT_CHARS, h.get("match_at") or 0)
        name = f"{h['act']}, section {h['section']}" if h.get("section") else h["act"]
        label = name + (f": {h['heading']}" if h.get("heading") else "")
        if h.get("replaced"):
            label += " (OLD CODE: replaced on 1 July 2024; applies only to events before that date)"
        out.append({"id": f"L{len(out) + 1}", "kind": "law", "name": name, "label": label, "text": text,
                    "full": h["text"]})
    n = 0
    for h in ((state.get("case_result") or {}).get("hits")) or []:
        if h.get("origin") == "web" or not (h.get("text") or "").strip():
            continue
        n += 1
        text, _ = server._trim(h["text"], server.CASE_TEXT_CHARS)
        title = h.get("title") or h.get("source_file") or "Supreme Court judgment"
        bits = [b for b in (h.get("citation"), h.get("date")) if b]
        name = f"Supreme Court of India, {title}" + (f", {h['citation']}" if h.get("citation") else "")
        label = title + (f" ({', '.join(str(b) for b in bits)})" if bits else "")
        if h.get("paragraph") is not None:
            label += f", paragraph {h['paragraph']}"
        role = h.get("role") or ("argument" if h.get("looks_like_argument") else "")
        if role:
            label += f"; role: {role}" + (" (what a party argued, NOT what the Court decided)"
                                          if role == "argument" else "")
        out.append({"id": f"C{n}", "kind": "judgment", "name": name, "label": label, "text": text,
                    "full": h["text"]})
    return out


# ------------------------------------------------------------------ the request

SCHEMA = {
    "type": "object",
    "properties": {
        "short": {"type": "string"},
        "points": {"type": "array", "items": {
            "type": "object",
            "properties": {"title": {"type": "string"}, "text": {"type": "string"},
                           "source": {"type": "string"}, "quote": {"type": "string"}},
            "required": ["title", "text", "source", "quote"],
            "additionalProperties": False}},
        "not_covered": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["short", "points", "not_covered"],
    "additionalProperties": False,
}


def system_prompt():
    return f"""You write answers for LexCrew, a legal assistant for Indian law, for a person who is not a lawyer.

{_server().answer_rules()}
In this setting the tools have already run: the SOURCES in the user message are everything they returned. Use
nothing else.

Output (JSON):
- short: the direct answer to the question in 1 to 3 plain sentences, keeping any condition it depends on.
  If no source fits, say plainly that the library does not hold the law on this, and give no points.
- points: at most {MAX_POINTS}. Each point is one legal statement in plain English (1 to 3 sentences):
  title: 2 to 5 words naming the topic.
  text: the statement. Keep every condition, exception, time limit and number; keep "may" as may.
  source: the label of the ONE source it comes from, exactly as given (for example "L1" or "C2").
  quote: words copied EXACTLY, character for character, from that source's text (one continuous piece of at least
  a few words, no "..." inside), that support the statement. Points whose quote is not found word for word in
  the source are thrown away by code.
- not_covered: any part of the question the sources do not answer (empty list if none).
Do not write the disclaimer yourself; it is added by code."""


def user_message(state, sources):
    case = state.get("case_file") or {}
    question = answer_writer.case_question(case)
    lines = [f"QUESTION: {question}"]
    if case.get("question") and case["question"] != question:
        lines.append(f"QUESTION AS SEARCHED: {case['question']}")
    if case.get("date_words") or case.get("date"):
        lines.append(f"WHEN: {case.get('date_words') or case.get('date')}")
    if case.get("place"):
        lines.append(f"PLACE: {case['place']}")
    parts = case.get("parts") or []
    if len(parts) > 1:
        lines.append("PARTS OF THE QUESTION:\n" + "\n".join(f"- {p}" for p in parts))
    notes = [w for w in state.get("warnings") or [] if isinstance(w, str)]
    if notes:
        lines.append("NOTES FROM THE SEARCH:\n" + "\n".join(f"- {w}" for w in notes))
    lines.append("SOURCES:")
    for s in sources:
        lines.append(f"[{s['id']}] {s['label']}\n{s['text']}")
    return "\n\n".join(lines)


def _client():
    import anthropic                                    # only when the writer is used
    return anthropic.Anthropic(timeout=_timeout(), max_retries=2)   # key from ANTHROPIC_API_KEY (environment)


def call_claude(system, user):
    """Claude's JSON reply as a dict. Raises ClaudeWriterError for anything that makes it unusable."""
    import anthropic
    name = model()
    extra = {"betas": [FALLBACK_BETA], "fallbacks": "default"} if name in FALLBACK_MODELS else {}
    try:
        response = _client().beta.messages.create(
            model=name,
            max_tokens=16000,
            system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": user}],
            output_config={"effort": os.environ.get("LEXCREW_CLAUDE_EFFORT", "").strip() or DEFAULT_EFFORT,
                           "format": {"type": "json_schema", "schema": SCHEMA}},
            **extra,
        )
    except anthropic.AuthenticationError:
        raise ClaudeWriterError("the API key was not accepted") from None
    except anthropic.PermissionDeniedError:
        raise ClaudeWriterError("the API key may not use this model") from None
    except anthropic.NotFoundError:
        raise ClaudeWriterError(f"model {name} was not found") from None
    except anthropic.RateLimitError:
        raise ClaudeWriterError("rate limit reached") from None
    except anthropic.BadRequestError:
        raise ClaudeWriterError("the request was refused as invalid") from None
    except anthropic.APITimeoutError:
        raise ClaudeWriterError("the request timed out") from None
    except anthropic.APIStatusError as error:
        raise ClaudeWriterError(f"server error {error.status_code}") from None
    except anthropic.APIConnectionError:
        raise ClaudeWriterError("could not reach the Claude API") from None
    if response.stop_reason == "refusal":
        raise ClaudeWriterError("Claude declined to answer")
    if response.stop_reason == "max_tokens":
        raise ClaudeWriterError("the answer was cut off")
    text = next((b.text for b in response.content if getattr(b, "type", "") == "text"), "")
    try:
        value = json.loads(text)
    except (TypeError, ValueError):
        raise ClaudeWriterError("the reply was not valid JSON") from None
    if not isinstance(value, dict) or not isinstance(value.get("points"), list):
        raise ClaudeWriterError("the reply did not have the fields asked for")
    return value


# ------------------------------------------------------------------ code checks

_SAME = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"', "–": "-", "—": "-",
                       "―": "-", " ": " "})


def _norm(text):
    """Only spacing, curly quotes and dash shapes are evened out; the words themselves must match exactly."""
    text = re.sub(r"\[fn\d+\]", "", str(text or "")).translate(_SAME)
    return " ".join(text.split())


def quote_found(quote, source):
    """Is the quote word for word in the source text that was sent (or in the source's full text)?"""
    q = _norm(quote).strip(" \"'")
    if len(q) < MIN_QUOTE_CHARS:
        return False
    return any(q in _norm(t) for t in (source["text"], source["full"]))


def checked_points(reply, sources):
    """(points kept, [why each other point was dropped])."""
    by_id = {s["id"]: s for s in sources}
    kept, dropped = [], []
    for p in reply.get("points") or []:
        if not isinstance(p, dict):
            dropped.append("not a point")
            continue
        sid = str(p.get("source") or "").strip().strip("[]")
        text = " ".join(str(p.get("text") or "").split())
        source = by_id.get(sid)
        if not text:
            dropped.append("empty point")
        elif source is None:
            dropped.append(f"unknown source label {sid[:10]!r}")
        elif not quote_found(p.get("quote"), source):
            dropped.append(f"quote not found word for word in {sid}")
        elif any(k["text"] == text for k, _ in kept):
            dropped.append("repeated point")
        else:
            kept.append(({"title": " ".join(str(p.get("title") or "").split())[:60], "text": text,
                          "source": answer_writer.citation_name(source["name"]),
                          "quote": _norm(p["quote"]).strip(" \"'")}, source))
    return kept[:MAX_POINTS], dropped


# ------------------------------------------------------------------ the written answer

def write_with_claude(state):
    """The written answer, in the same shape as answer_writer.rewrite(). Raises ClaudeWriterError when Claude cannot
    be used (the graph then falls back to the local agents)."""
    case = state.get("case_file") or {}
    if case.get("foreign"):                                 # code decides, as in answer_writer
        return {**answer_writer.refusal(f"the question is about the law of {case['foreign']}"),
                "short": f"I can only answer questions about Indian law, and this asks about the law of "
                         f"{case['foreign']}.", "writer": "claude"}
    if not has_key():
        raise ClaudeWriterError("ANTHROPIC_API_KEY is not set")
    sources = sources_of(state)
    if not sources:
        return {**answer_writer.refusal("no library source to write from"), "writer": "claude"}

    reply = call_claude(system_prompt(), user_message(state, sources))
    kept, dropped = checked_points(reply, sources)
    if not kept:
        why = "no point's quote was found word for word in its source" if dropped else "Claude found no point"
        return {**answer_writer.refusal(why), "writer": "claude", "dropped_points": len(dropped),
                "dropped_why": dropped}

    points = [p for p, _ in kept]
    short = " ".join(str(reply.get("short") or "").split())
    names = [s["name"] for _, s in kept] + [p["source"] for p in points]
    short, guarded, guard_removed = answer_writer.guard_unsupported_law(short, points, names, state.get("warnings"))
    kept = [kept[i] for i, _ in guarded]
    points = [p for _, p in guarded]
    if not points:
        return {**answer_writer.refusal("every point named a law that was not among its sources"),
                "writer": "claude", "guard_removed": guard_removed}
    if not short.strip():
        short = answer_writer.PLEASE_READ

    not_covered = [" ".join(str(x).split()) for x in reply.get("not_covered") or [] if str(x).strip()]
    checked = {"conditions": False, "may_not_answer": bool(not_covered)}
    notes = answer_writer.cautions(state, checked, [])
    for part in not_covered[:3]:
        notes.insert(0, f'This does not answer: "{part}"')
    citations = []
    for p in points:
        entry = next((c for c in citations if c["name"] == p["source"]), None)
        if entry is None:
            entry = {"name": p["source"], "quotes": []}
            citations.append(entry)
        if p["quote"] not in entry["quotes"]:
            entry["quotes"].append(p["quote"])
    return {"version": answer_writer.VERSION, "short": short, "points": points, "important": notes,
            "citations": citations, "unsimplified": 0, "short_from": "claude", "short_source": "",
            "short_quote": "", "dropped_points": len(dropped), "dropped_why": dropped,
            "coverage": [{"part": part, "covered": False} for part in not_covered],
            "guard_removed": guard_removed, "writer": "claude", "model": model()}
