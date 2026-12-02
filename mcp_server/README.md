# LexCrew MCP server

This lets Claude (Claude Desktop or Claude Code) use LexCrew's own law library. LexCrew does the **finding**: its
Acts search (LexScan) and its Supreme Court judgment search (CaseTrace), both on this computer. Claude does the
**reading and writing**, so the small local model is no longer needed to write the answer.

Nothing is copied or rebuilt. Every tool calls the chatbot's existing search code (`agents/lexscan/researchers.py`,
`judgments_aws/search.py`) and Nexus's date and wording rules (`agents/nexus/jallad_brain.py`). Nothing in the
library is changed. The search models (about 3 GB of memory) load on the first search and then stay loaded.

## One-time install (needed: the `mcp` package is not in the venv yet)

```
"C:\RAG System\.venv\Scripts\python.exe" -m pip install "mcp[cli]"
```

## Add it to Claude Desktop

Edit `%APPDATA%\Claude\claude_desktop_config.json` and add (then restart Claude Desktop):

```json
{
  "mcpServers": {
    "lexcrew": {
      "command": "C:\\RAG System\\.venv\\Scripts\\python.exe",
      "args": ["C:\\agentic AI\\mcp_server\\server.py"]
    }
  }
}
```

## Add it to Claude Code

```
claude mcp add lexcrew -- "C:\RAG System\.venv\Scripts\python.exe" "C:\agentic AI\mcp_server\server.py"
```

## The tools

| Tool | What it gives back |
|---|---|
| `answer_rules()` | The rules for answering (only from returned sources, cite every statement, old codes only before 1 July 2024, say "not in the library", plain English, not legal advice). Read first. |
| `search_acts(question, k=6)` | `{sections: [{act, section, heading, text (max 3000 chars), trimmed, score}], notes}`. At most 6. |
| `search_judgments(question, k=5)` | `{judgments: [{title, citation, date, paragraph, text (max 2000 chars), trimmed, role, score, leading_for}], notes}`. At most 5. |
| `get_section(act, section)` | The whole section from the library (`found`, act, section, heading, text, page, file). `act` may be a short name: BNS, BNSS, BSA, IPC, CrPC, CPC. |
| `related_sections(act, section)` | The sections of the same Act that this section points to, with their text. |
| `law_on_date(question)` | Which criminal codes apply (IPC/CrPC/Evidence Act before 1 July 2024, BNS/BNSS/BSA from then), from the date in the question. |

`notes` carry the library's own warnings: "NOT IN THE LAW LIBRARY: ...", old codes set aside, weak matches only,
foreign law.

## Good to know

- Do not run it while the graphics card is busy with another big job (evaluation, indexing); the search uses it.
- It needs neither Ollama nor the web app. It can run at the same time as the web app, but each loads its own
  copy of the search models.
- Tests (offline, no models): `"C:\RAG System\.venv\Scripts\python.exe" -B -m pytest tests/test_mcp_server.py -q -p no:cacheprovider`

## Claude writer (optional, in the web app)

The web app can let Claude write the answer instead of the local model. LexCrew still does all the searching;
Claude gets only the law sections and judgment passages LexScan and CaseTrace found (trimmed as above), with the
rules from `answer_rules()`. Code then keeps only points whose quote is found word for word in its source, and the
usual Scribe check removes any Act named that was not a source. RiskShield (lawyer review, helplines) still runs.
Insight, Counterpoint and CiteProof are skipped. Code: `agents/scribe/claude_writer.py`.

**Switch it on** (in the same PowerShell window, before starting the app; the key is never saved to a file):

```powershell
$env:ANTHROPIC_API_KEY = "<your key>"
$env:LEXCREW_WRITER = "claude"
.\start_demo.bat
```

The console prints `Claude writer ON (claude-opus-5-5)`. Optional: `$env:LEXCREW_CLAUDE_MODEL` (another Claude
model), `$env:LEXCREW_CLAUDE_EFFORT` (low / medium / high; default high), `$env:LEXCREW_CLAUDE_TIMEOUT` (seconds,
default 180). To switch it off, close the window (or remove `LEXCREW_WRITER`) and start again.

**Cost and privacy:** it is a paid service. Each question sends the question and up to about 20,000 characters of
legal text to Anthropic; with Claude Opus 5.5 ($4 per million input tokens, $20 per million output, thinking
included) that is roughly 3 to 10 US cents per answer. With the writer on, questions leave this computer.

**Fallback:** if there is no key, the API is down, the request times out, or Claude declines, the answer is written
by the local agents exactly as before, and the answer says so in its "Important" list. With `LEXCREW_WRITER` unset,
nothing changes. Tests (offline, the API is never called): `tests/test_claude_writer.py`.
