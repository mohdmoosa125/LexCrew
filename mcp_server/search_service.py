"""The LexCrew MCP tools over plain local HTTP, for benchmark agents that cannot attach an MCP server (2026-12-02).
Same functions as the MCP server (server.py); the search models load once and are shared by every caller.

    python -B mcp_server/search_service.py          -> http://127.0.0.1:8770

GET /search_acts?q=...&k=6      GET /search_judgments?q=...&k=5      GET /get_section?act=...&section=...
GET /related_sections?act=...&section=...      GET /law_on_date?q=...      GET /answer_rules
"""
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))
import server  # noqa: E402

LOCK = threading.Lock()          # one search at a time on the one graphics card
TOOLS = {
    "/search_acts": lambda a: server.search_acts(a["q"], int(a.get("k", 6))),
    "/search_judgments": lambda a: server.search_judgments(a["q"], int(a.get("k", 5))),
    "/get_section": lambda a: server.get_section(a["act"], a["section"]),
    "/related_sections": lambda a: server.related_sections(a["act"], a["section"]),
    "/law_on_date": lambda a: server.law_on_date(a["q"]),
    "/answer_rules": lambda a: server.answer_rules(),
}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        url = urlparse(self.path)
        tool = TOOLS.get(url.path)
        args = {k: v[0] for k, v in parse_qs(url.query).items()}
        try:
            if tool is None:
                raise KeyError(f"unknown tool {url.path}; tools: {sorted(TOOLS)}")
            with LOCK:
                body, code = tool(args), 200
        except Exception as e:  # noqa: BLE001
            body, code = {"error": repr(e)}, 400
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    server.get_researchers()                    # load the models before accepting calls
    print("LexCrew search service on http://127.0.0.1:8770", flush=True)
    ThreadingHTTPServer(("127.0.0.1", 8770), Handler).serve_forever()
