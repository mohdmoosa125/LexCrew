"""What every official-source adapter shares.

A Transport fetches pages. Two kinds exist:

  SnapshotTransport  reads pages a PERSON saved from the official site into a folder (allowed by the
                     sites' terms as personal use). No network. This is the mode used today.
  LiveTransport      fetches pages itself. It refuses to run unless source_policy.json records that the
                     source permits automated access ("automated_access_permitted": true, with a reference
                     to the written permission or the API registration). India Code's Terms of Use forbid
                     automated access without express written permission, so for India Code it is off.

Every live request goes through the same rules: only the source's own official host, a minimum gap
between requests, a timeout, a few retries with growing waits, and a cap on pages per scan.
"""
from __future__ import annotations

import hashlib
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from urllib.parse import urlparse

from .. import config


class NotPermitted(Exception):
    """The source does not allow this access. Nothing was fetched."""


class RetrievalFailed(Exception):
    """The source could not be read after the allowed retries."""


@dataclass
class Observation:
    """One document as a source shows it. Only what the source states; nothing is guessed."""
    source: str
    item_id: str                     # the source's own identifier, or "title|year" when it shows none
    kind: str = "act"
    title: str | None = None
    act_number: str | None = None
    year: int | None = None
    enacted: str | None = None       # dates exactly as the source prints them (dd-mm-yyyy or "Sep 1, 2026")
    published: str | None = None
    updated: str | None = None       # when the source last changed this document ("Submission Date")
    url: str | None = None
    file_name: str | None = None
    file_size: str | None = None
    sha256: str | None = None        # only when the file itself was available
    evidence: dict = field(default_factory=dict)   # where it was seen: page, capture time, the line read

    def as_dict(self):
        return asdict(self)


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def source_rules(name: str) -> dict:
    return (config.policy().get("sources") or {}).get(name) or {}


class SnapshotTransport:
    """Pages saved by a person: *.txt (page text), *.html or *.htm, and the PDFs they downloaded."""
    live = False

    def __init__(self, folder: Path):
        self.folder = Path(folder)
        if not self.folder.is_dir():
            raise RetrievalFailed(f"no snapshot folder at {self.folder}")

    def pages(self) -> list[tuple[str, str]]:
        """(file name, visible text) for every saved page, in name order."""
        out = []
        for path in sorted(self.folder.iterdir()):
            if path.suffix.lower() in (".txt", ".html", ".htm"):
                raw = path.read_text(encoding="utf-8", errors="replace")
                out.append((path.name, visible_text(raw) if path.suffix.lower() != ".txt" else raw))
        return out

    def files(self) -> list[Path]:
        return sorted(p for p in self.folder.iterdir() if p.suffix.lower() == ".pdf")


def visible_text(html: str) -> str:
    """The words a visitor sees in a saved HTML page (scripts, styles and tags removed); links kept as 'LINKS href text'."""
    import re
    html = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", html)
    links = [f"LINKS {h} {re.sub(r'<[^>]+>', ' ', t).strip()}" for h, t in
             re.findall(r'(?is)<a\b[^>]*href="([^"]+)"[^>]*>(.*?)</a>', html)]
    text = re.sub(r"<[^>]+>", " ", html)
    import html as entities
    return " ".join(entities.unescape(text).split()) + "\n" + "\n".join(" ".join(entities.unescape(l).split()) for l in links)


class LiveTransport:
    """Fetches pages from the official host itself, under the source's written rules."""
    live = True

    def __init__(self, name: str, fetch, clock=time.monotonic, sleep=None):
        """fetch(url, timeout) -> page text. Given by the adapter (a browser, or an official API client)."""
        self.rules = source_rules(name)
        if not self.rules.get("automated_access_permitted"):
            raise NotPermitted(f"{name}: automated access is not permitted (source_policy.json). "
                               f"{self.rules.get('why', '')}".strip())
        if not self.rules.get("permission_reference"):
            raise NotPermitted(f"{name}: record the written permission or API registration in source_policy.json first")
        self.name, self.fetch, self.clock = name, fetch, clock
        self.sleep = sleep or (lambda seconds: time.sleep(seconds))      # looked up when used
        self.hosts = set(self.rules.get("hosts") or [])
        self.gap = float(self.rules.get("min_seconds_between_requests", 10))
        self.timeout = float(self.rules.get("timeout_seconds", 60))
        self.retries = int(self.rules.get("retries", 2))
        self.max_pages = int(self.rules.get("max_pages_per_scan", 5))
        self.requests, self.last = 0, None

    def get(self, url: str) -> str:
        host = (urlparse(url).hostname or "").lower()
        if host not in self.hosts:
            raise NotPermitted(f"{host} is not an official host of {self.name}")
        if self.requests >= self.max_pages:
            raise NotPermitted(f"{self.name}: page limit for one scan reached ({self.max_pages})")
        error = None
        for attempt in range(self.retries + 1):
            if self.last is not None:                        # polite: never faster than the source allows
                wait = self.gap * (2 ** attempt if attempt else 1) - (self.clock() - self.last)
                if wait > 0:
                    self.sleep(wait)
            self.last = self.clock()
            self.requests += 1
            try:
                return self.fetch(url, self.timeout)
            except Exception as failure:                     # timeout, connection, server error
                error = failure
                config.log.warning("event=source_retry source=%s attempt=%d url=%s error=%r", self.name, attempt + 1, url, failure)
                if self.requests >= self.max_pages:
                    break
        raise RetrievalFailed(f"{url}: {error!r}")


def http_get(url: str, timeout: float) -> bytes:
    """A plain HTTPS GET for sources that permit automated access. Identifies itself plainly; no cookies, no tricks."""
    import urllib.request
    request = urllib.request.Request(url, headers={"User-Agent": "LexSentinel legal-library maintenance (python-urllib)"})
    with urllib.request.urlopen(request, timeout=timeout) as reply:
        return reply.read()


class SourceAdapter:
    """One official source. Subclasses say what to read and how to understand it."""
    name = "?"
    official_hosts: tuple[str, ...] = ()

    def __init__(self, previous_state=None, today=None):
        """previous_state: what the adapter saved after the last finished scan (file fingerprints), or None."""
        self.previous_state = previous_state

    def file_state(self) -> str | None:
        """Saved after a finished scan and handed back next time (None: the adapter needs nothing)."""
        return None

    def observe(self, transport) -> tuple[list[Observation], list[str]]:
        """(observations, problems). Must never raise for one bad page: report it as a problem and go on."""
        raise NotImplementedError
