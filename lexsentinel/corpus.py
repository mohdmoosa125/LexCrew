"""Read the chatbot's legal library. Read-only: nothing here can change a document or an index.

Three stores, each read the way the chatbot reads it:
  Acts            data_v2/, through the earlier project's own chunk store (legal_rag, C:/RAG System)
  Judgments       judgments_aws/index/judgments.db, opened with SQLite's read-only mode
  Judgments 2026  judgments_all/*.jsonl, the earlier 1,017 judgments of 2026

Documents keep their original ids: a judgment's case_id as stored; an Act's file name with "act:" in front.
A store that is missing or damaged is reported and skipped; the others are still read.
"""
from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

from . import config


@dataclass(frozen=True)
class Doc:
    doc_id: str
    store: str                      # acts | judgments | judgments_2026
    kind: str                       # act | notification | judgment
    title: str
    year: int | None
    date: str | None
    fingerprint: str                # changes when the document's text changes
    extra: dict = field(default_factory=dict, compare=False)


class Unavailable(Exception):
    """A store cannot be read right now. The caller records it and carries on."""


def _lines(path: Path, problems: list, name: str):
    """The records of a .jsonl file; a damaged line is reported and skipped."""
    with open(path, encoding="utf-8") as handle:
        for number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                yield json.loads(line)
            except ValueError as error:
                problems.append((f"{name}:{number}", "read", f"damaged line: {error}"))


class Acts:
    store = "acts"

    def __init__(self, paths: config.Paths):
        self.paths, self.problems, self._chunks = paths, [], None
        self.file = paths.acts_dir / "documents" / "documents.jsonl"

    def documents(self) -> list[Doc]:
        if not self.file.is_file():
            raise Unavailable(f"no Acts list at {self.file}")
        docs = []
        for d in _lines(self.file, self.problems, self.file.name):
            try:
                docs.append(Doc(f"act:{d['source_file']}", self.store, d.get("document_type") or "act",
                                d.get("act_title") or d["source_file"], d.get("act_year"), None,
                                f"{d.get('sha256')}:{self.chunker_hash()}",
                                {"sha256": d.get("sha256"), "status": d.get("status"), "source_file": d["source_file"]}))
            except (KeyError, TypeError) as error:
                self.problems.append((self.file.name, "read", f"record without a file name: {error!r}"))
        return docs

    def chunker_hash(self) -> str:
        if self.paths.chunker_hash is None:
            from legal_rag import wiring
            self.paths.chunker_hash = wiring.active_chunker_hash(wiring.load_settings())
        return self.paths.chunker_hash

    def chunks(self):
        """The chunk store the chatbot itself reads (kept in memory, never written)."""
        if self._chunks is None:
            try:
                from legal_rag.adapters.jsonl_chunkstore import JsonlChunkStore
                self._chunks = JsonlChunkStore.load(self.paths.acts_dir, self.chunker_hash())
            except Exception as error:                      # missing project, changed config, damaged file
                raise Unavailable(f"the Acts could not be read: {error}") from error
        return self._chunks

    def pieces(self) -> dict[str, list]:
        """doc_id -> [(where, text, footnotes)] for every Act."""
        by_doc: dict[str, list] = {}
        for c in self.chunks():
            by_doc.setdefault(f"act:{c.source_file}", []).append((f"{c.chunk_id}, page {c.page_start}", c.text, None))
        return by_doc

    def sections(self) -> dict[str, set]:
        """Act title -> the section numbers the library's copy has."""
        from .normalize import section
        found: dict[str, set] = {}
        for c in self.chunks():
            if c.section_no:
                found.setdefault(c.act_title, set()).add(section(c.section_no))
        return found


class Judgments:
    store = "judgments"

    def __init__(self, paths: config.Paths):
        self.path, self.problems = Path(paths.judgments_db), []

    def connect(self) -> sqlite3.Connection:
        if not self.path.is_file():
            raise Unavailable(f"no judgment library at {self.path}")
        try:
            db = sqlite3.connect(f"{self.path.resolve().as_uri()}?mode=ro", uri=True)     # read-only: writes fail
            db.execute("SELECT 1 FROM cases LIMIT 1")
            return db
        except sqlite3.Error as error:
            raise Unavailable(f"the judgment library could not be opened: {error}") from error

    def cases(self):
        """(case_id, details) for every judgment. Cheap: does not touch the text."""
        db = self.connect()
        try:
            for case_id, data in db.execute("SELECT case_id, data FROM cases"):
                try:
                    yield case_id, json.loads(data)
                except ValueError as error:
                    self.problems.append((case_id, "read", f"damaged case details: {error}"))
        finally:
            db.close()

    def documents(self) -> list[Doc]:
        db = self.connect()
        try:
            spans = {case_id: (lo, hi, n) for case_id, lo, hi, n in
                     db.execute("SELECT case_id, MIN(id), MAX(id), COUNT(*) FROM chunks GROUP BY case_id")}
        finally:
            db.close()
        docs = []
        for case_id, c in self.cases():
            lo, hi, n = spans.get(case_id, (0, -1, 0))
            first = str(c.get("date") or "")[:4]
            year = int(first) if first.isdigit() else (int(c["year"]) if str(c.get("year") or "").isdigit() else None)
            docs.append(Doc(case_id, self.store, "judgment", c.get("title") or case_id, year, c.get("date"),
                            f"{lo}-{hi}-{n}-{c.get('words')}",
                            {"lo": lo, "hi": hi, "neutral": c.get("neutral_citation"), "report": c.get("report_citation")}))
        return docs

    def pieces(self, lo: int, hi: int):
        """(case_id, where, text, footnotes) for the pieces numbered lo..hi."""
        db = self.connect()
        try:
            rows = db.execute("SELECT id, case_id, json_extract(data,'$.text'), json_extract(data,'$.footnotes'), "
                              "json_extract(data,'$.paragraph'), json_extract(data,'$.page_start'), court_text "
                              "FROM chunks WHERE id BETWEEN ? AND ? ORDER BY id", (lo, hi))
            for piece, case_id, text, notes, paragraph, page, court_text in rows:
                try:
                    notes = json.loads(notes) if notes else None
                except ValueError:
                    notes = None
                headnote = ", headnote" if court_text == 0 else ""           # the reporter's summary, not the court's words
                yield case_id, f"piece {piece}, para {paragraph}, page {page}{headnote}", text or "", notes
        finally:
            db.close()


class Judgments2026:
    store = "judgments_2026"

    def __init__(self, paths: config.Paths):
        self.folder, self.problems = Path(paths.old_judgments), []

    def cases(self):
        file = self.folder / "cases.jsonl"
        if not file.is_file():
            raise Unavailable(f"no earlier judgments at {file}")
        for c in _lines(file, self.problems, file.name):
            if c.get("case_id"):
                yield c["case_id"], c

    def documents(self) -> list[Doc]:
        return [Doc(case_id, self.store, "judgment", c.get("title") or case_id, (int(str(c.get("date"))[:4]) if str(c.get("date") or "")[:4].isdigit() else None),
                    c.get("date"), f"{c.get('paragraphs')}-{c.get('pages')}-{c.get('source_file')}",
                    {"neutral": c.get("neutral_citation"), "report": None})
                for case_id, c in self.cases()]

    def pieces(self) -> dict[str, list]:
        by_doc: dict[str, list] = {}
        file = self.folder / "paragraphs.jsonl"
        if not file.is_file():
            raise Unavailable(f"no earlier judgment text at {file}")
        for p in _lines(file, self.problems, file.name):
            where = f"para {p.get('paragraph')}, page {p.get('page_start')}"
            by_doc.setdefault(p.get("case_id"), []).append((where, p.get("text") or "", p.get("footnotes") or None))
        return by_doc


def stores(paths: config.Paths):
    return [Acts(paths), Judgments(paths), Judgments2026(paths)]


class Lookup:
    """Titles and passages, read from the library at the moment a person asks to see them.
    LexSentinel stores neither: it keeps a document's id and where in it a reference was found."""

    def __init__(self, paths: config.Paths):
        self.paths = paths
        self._acts = self._old = self._db = self._chunks = self._old_text = None

    def _judgments(self):
        if self._db is None:
            self._db = Judgments(self.paths).connect()
        return self._db

    def title(self, doc_id: str) -> str:
        try:
            if doc_id.startswith("act:"):
                if self._acts is None:
                    self._acts = {d.doc_id: d.title for d in Acts(self.paths).documents()}
                return self._acts.get(doc_id, doc_id)
            row = self._judgments().execute("SELECT json_extract(data,'$.title'), json_extract(data,'$.date') "
                                            "FROM cases WHERE case_id=?", (doc_id,)).fetchone()
            if row:
                return f"{row[0]} ({row[1]})"
        except (Unavailable, sqlite3.Error):
            pass
        try:
            if self._old is None:
                self._old = {case_id: f"{c.get('title')} ({c.get('date')})" for case_id, c in Judgments2026(self.paths).cases()}
            return self._old.get(doc_id, doc_id)
        except Unavailable:
            return doc_id

    def passage(self, doc_id: str, where: str) -> str:
        """The text of the piece a reference was found in ('' if it cannot be read)."""
        try:
            if where.startswith("piece "):
                row = self._judgments().execute("SELECT json_extract(data,'$.text') FROM chunks WHERE id=?",
                                                (int(where.split()[1].rstrip(",")),)).fetchone()
                return row[0] if row else ""
            if doc_id.startswith("act:"):
                if self._chunks is None:
                    self._chunks = Acts(self.paths).chunks()
                chunk = self._chunks.get(where.rsplit(", page", 1)[0])
                return chunk.text if chunk else ""
            if self._old_text is None:
                self._old_text = {(doc, w): text for doc, pieces in Judgments2026(self.paths).pieces().items()
                                  for w, text, _ in pieces}
            return self._old_text.get((doc_id, where), "")
        except (Unavailable, sqlite3.Error, ValueError, IndexError):
            return ""

    def close(self):
        if self._db is not None:
            self._db.close()
            self._db = None
