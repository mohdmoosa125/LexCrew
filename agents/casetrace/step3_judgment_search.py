"""Step 3: make the judgment paragraphs searchable. This is the Case Researcher's library.

Runs fully on this computer. Use the Python of the earlier project, which already
has the models and libraries:

    set PY="C:/RAG System/.venv/Scripts/python.exe"
    %PY% step3_judgment_search.py build
    %PY% step3_judgment_search.py search "can a complaint dismissed for default be restored"
"""
import sys as _sys
from pathlib import Path as _Path
_HOME = _Path(__file__).resolve().parents[2]
_sys.path[1:1] = [str(_p) for _p in [_HOME, _HOME / "core", *sorted((_HOME / "agents").glob("*"))]
                  if _p.is_dir() and str(_p) not in _sys.path]      # the project, core/ and every agents/<name>/
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

os.environ.setdefault("HF_HUB_OFFLINE", "1")          # never download, never phone home

import numpy as np

import llm

ROOT = Path(__file__).resolve().parents[2]      # agents/casetrace/ -> project
SOURCE = ROOT / "library" / "judgments_2026"
INDEX = ROOT / "library" / "judgments_2026_index"

EMBED_MODEL = ("intfloat/multilingual-e5-base", "d128750597153bb5987e10b1c3493a34e5a4502a")
RERANK_MODEL = ("BAAI/bge-reranker-v2-m3", "953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e")
MAX_BODY_TOKENS = 360       # leaves room for the case heading inside e5's 512
MIN_WORDS = 8               # "Leave granted." is not worth searching
WORD = re.compile(r"[a-z0-9]+|[ऀ-ॿ]+")
STOP = set("the a an of to in on and or is are was were be been by for with that this it as at from which has have had "
           "not no any such under its his her their we he she they them ki ka ke hai mein se ko par kya".split())


def read_jsonl(path):
    with open(path, encoding="utf-8") as lines:
        return [json.loads(line) for line in lines]


def words_for_keywords(text):
    return [w for w in WORD.findall(text.casefold()) if w not in STOP]


# ------------------------------------------------------------------ cutting to size

def pieces_of(record, count):
    """Cut a long paragraph at sentence ends. Every piece remembers court words vs quotation."""
    units = []
    for segment in record["segments"]:
        for sentence in re.split(r"(?<=[.;:?!])\s+(?=[A-Z0-9“\"(\[])", segment["text"]):
            words = sentence.split()
            if count(sentence) > MAX_BODY_TOKENS:                 # one enormous sentence
                for i in range(0, len(words), 150):
                    units.append((segment["kind"], " ".join(words[i:i + 150])))
            elif sentence:
                units.append((segment["kind"], sentence))
    pieces, current, size = [], [], 0
    for kind, sentence in units:
        tokens = count(sentence)
        if current and size + tokens > MAX_BODY_TOKENS:
            pieces.append(current)
            current, size = [], 0
        current.append((kind, sentence))
        size += tokens
    if current:
        pieces.append(current)
    for piece in pieces:
        segments = []
        for kind, sentence in piece:
            if segments and segments[-1]["kind"] == kind:
                segments[-1]["text"] += " " + sentence
            else:
                segments.append({"kind": kind, "text": sentence})
        yield segments


def make_chunks(count):
    cases = {c["case_id"]: c for c in read_jsonl(SOURCE / "cases.jsonl") if "case_id" in c}
    unreliable = {
        c["case_id"] for c in cases.values()
        if any(w.startswith(("part ", "no numbered", "paragraphs after")) for w in c["warnings"])
        or (c["pages"] >= 8 and c["numbered_paragraphs"] < c["pages"] * 0.5)
    }
    chunks, skipped = [], 0
    for record in read_jsonl(SOURCE / "paragraphs.jsonl"):
        if len(record["text"].split()) < MIN_WORDS:
            skipped += 1
            continue
        case = cases[record["case_id"]]
        parts = list(pieces_of(record, count))
        for number, segments in enumerate(parts, 1):
            text = " ".join(s["text"] for s in segments)
            total = max(len(text.split()), 1)
            chunks.append({
                "case_id": case["case_id"], "title": case["title"], "citation": case["neutral_citation"],
                "case_number": case["case_number"], "date": case["date"], "judges": case["judges"],
                "source_file": case["source_file"], "paragraph": record["paragraph"], "part": record["part"],
                "section": record["section"], "page_start": record["page_start"], "page_end": record["page_end"],
                "piece": number, "pieces": len(parts), "text": text, "segments": segments,
                "quoted_share": round(sum(len(s["text"].split()) for s in segments if s["kind"] == "quote") / total, 2),
                "court_text": record["court_text"], "paragraph_reliable": case["case_id"] not in unreliable,
                "footnotes": record["footnotes"],
            })
    return chunks, skipped, len(unreliable)


def heading_of(chunk):
    return " | ".join(x for x in (chunk["title"], chunk["citation"], chunk["section"]) if x)[:220]


# ------------------------------------------------------------------ build

def load_embedder():
    import torch
    from sentence_transformers import SentenceTransformer

    model = SentenceTransformer(EMBED_MODEL[0], revision=EMBED_MODEL[1], device="cpu", local_files_only=True)
    if torch.cuda.is_available():
        model.half()
        model.to("cuda")
    model.max_seq_length = 512
    return model


def build():
    import bm25s

    model = load_embedder()
    tokenizer = model.tokenizer
    count = lambda text: len(tokenizer(text, add_special_tokens=False, verbose=False)["input_ids"])
    chunks, skipped, unreliable = make_chunks(count)
    print(f"{len(chunks)} searchable pieces ({skipped} tiny paragraphs skipped; "
          f"{unreliable} judgments marked 'paragraph numbers may be coarse')", flush=True)

    INDEX.mkdir(exist_ok=True)
    passages = [f"passage: {heading_of(c)}\n{c['text']}" for c in chunks]
    vectors = model.encode(passages, batch_size=64, normalize_embeddings=True, convert_to_numpy=True,
                           show_progress_bar=False).astype("float16")
    np.save(INDEX / "vectors.npy", vectors)
    print("meaning index written", flush=True)

    keyword = bm25s.BM25()
    keyword.index(
        [words_for_keywords(f"{heading_of(c)} {c['text']} {' '.join(c['footnotes'].values())}") for c in chunks],
        show_progress=False,
    )
    keyword.save(str(INDEX / "bm25"))
    with open(INDEX / "chunks.jsonl", "w", encoding="utf-8") as out:
        for c in chunks:
            out.write(json.dumps(c, ensure_ascii=False) + "\n")
    print(f"keyword index written -> {INDEX}")


# ------------------------------------------------------------------ search

HINGLISH = set("hai hain ka ki ke ko se mein nahi nahin kya kaise kab kyun mujhe meri mera aur toh bhi "
               "kar karna hota hoti sakte sakta par wale walon".split())


ARGUMENT = re.compile(
    r"learned (senior |additional |amicus )?(counsel|solicitor|attorney|advocate)|on behalf of (the )?"
    r"(appellant|respondent|petitioner|accused|state|union)|(it|he|she) (is|was|has been|further) "
    r"(further )?(submitted|contended|argued|urged)|per contra|"
    r"(appellant|respondent|petitioner)s?(\(s\))? (would |further )?(submit|contend|argue)", re.IGNORECASE)


# ---- what each sentence of a judgment passage is (rules, read at search time; nothing is stored or re-indexed)
ROLE_RULES = [      # first match wins
    ("holding", re.compile(r"\b(we are |we find ourselves )?unable to (accept|agree|countenance|sustain)\b|"
                           r"\bcannot (be )?(accept(ed)?|sustain(ed)?|countenanced|agreed? with)\b|"
                           r"\b(is|are|stands?|must be) (rejected|repelled|negatived|overruled)\b|"
                           r"\bno (merit|substance|force) in\b|\bwe do not (accept|agree|find)\b|"
                           r"\b(is|are) (not )?(acceptable|tenable|sustainable|well[- ]founded)\b", re.IGNORECASE)),
    ("dissent", re.compile(r"\bI (respectfully |am unable to |regret (that )?I )?(dissent|disagree|differ)\b|"
                           r"\bdissenting (opinion|judgment)\b|\bminority (view|opinion)\b", re.IGNORECASE)),
    ("argument", ARGUMENT),
    ("argument", re.compile(r"\b(submits?|submitted|contends?|contended|argues?|argued|urged|pleaded) that\b|"
                            r"\b(the )?(case|stand|plea|contention|submission|grievance) of the (appellant|respondent|"
                            r"petitioner|prosecution|defence|accused|state|revenue|assessee)\b|"
                            r"\breliance (is|was|has been) placed\b|\bit (is|was) (also |further )?(submitted|contended|"
                            r"argued|urged)\b", re.IGNORECASE)),
    ("order", re.compile(r"\b(appeals?|petitions?|applications?|writ petitions?) (is|are|stands?|stand) (hereby |accordingly )?"
                         r"(allowed|dismissed|disposed|rejected)\b|\b(is|are) (hereby )?(set aside|quashed|restored|"
                         r"remanded|acquitted)\b|\bno order as to costs\b|\bordered accordingly\b|\bwe (hereby )?"
                         r"(direct|order) that\b", re.IGNORECASE)),
    ("holding", re.compile(r"\bwe (hold|declare|conclude|find)\b|\bwe (therefore|accordingly|thus|hence),? (hold|declare|"
                           r"conclude)\b|\bwe are (of|clearly of) the (considered |firm |clear )?(view|opinion)\b|"
                           r"\bin our (considered |firm )?(view|opinion|judgment)\b|\bit is (hereby )?(held|declared)\b|"
                           r"\bwe have no (hesitation|doubt)\b|\b(it is|the law is) (now )?(well|firmly|trite)[- ]?"
                           r"(settled|established)\b|\bthe (settled )?(legal )?position (is|that emerges)\b", re.IGNORECASE)),
    ("issue", re.compile(r"\b(question|issue|point)s? (that|which)? ?(arises?|falls?|for (our )?(consideration|determination))\b|"
                         r"\bthe (short|only|core|main) (question|issue|point)\b", re.IGNORECASE)),
    ("procedural history", re.compile(r"\bthe (High Court|trial court|Sessions (Judge|Court)|Tribunal|learned (single )?judge|"
                                      r"division bench|appellate (court|authority)) (has |had )?(held|dismissed|allowed|"
                                      r"convicted|acquitted|rejected|affirmed|confirmed|reversed|granted|refused)\b|"
                                      r"\baggrieved by\b|\bspecial leave\b|\b(this|the present) appeal (arises|is directed)\b|"
                                      r"\bleave granted\b", re.IGNORECASE)),
    ("facts", re.compile(r"\bthe (prosecution case|facts|factual (matrix|background))\b|\bbriefly stated\b|\b(FIR|complaint) "
                         r"was (lodged|registered|filed)\b|\bP\.?W\.?[- ]?\d+\b|\bthe deceased\b|\bon \d{1,2}[./-]\d{1,2}[./-]\d{2,4}\b",
                         re.IGNORECASE)),
]
CONTINUES_ARGUMENT = re.compile(r"^\s*(he|she|they|according to (him|her|them)|further(more)?|moreover|"
                                r"in support|in this (regard|connection)|lastly|secondly|thirdly|alternatively)\b", re.IGNORECASE)
SENTENCE_END = re.compile(r"(?<=[.?!;])\s+(?=[\"“(]?[A-Z0-9])")


NOT_AN_END = re.compile(r"(\b(v|vs|No|Nos|Mr|Mrs|Ms|Dr|Hon|Art|Arts|Sec|Secs|cl|para|paras|p|pp|ibid|viz|i\.e|e\.g|etc)"
                        r"|\b[A-Z])\.$", re.IGNORECASE)


def sentences(text):
    """Split a passage into sentences without breaking at \"v.\", \"No.\", \"Mr.\" or initials (\"A.K. Sikri\")."""
    out = []
    for piece in (p for p in SENTENCE_END.split(text or "") if p.strip()):
        if out and NOT_AN_END.search(out[-1].rstrip()):
            out[-1] = f"{out[-1]} {piece}"
        else:
            out.append(piece)
    return out


def sentence_roles(text):
    """[(sentence, role)] for a passage. A sentence after a party's argument that carries on ("He further ...",
    "According to him ...") is still that argument until the court speaks again."""
    out, in_argument = [], False
    for sentence in sentences(text):
        role = next((name for name, rule in ROLE_RULES if rule.search(sentence)), None)
        if role is None:
            role = "argument" if in_argument and CONTINUES_ARGUMENT.search(sentence) else "reasoning"
        in_argument = role == "argument"
        out.append((sentence, role))
    return out


def passage_roles(chunk):
    """Structured role data for one judgment passage: its main role, whether the court's own holding words are in
    it, and how much of it is a party's argument (by characters, over the WHOLE passage)."""
    rows = sentence_roles(chunk.get("text") or "")
    total = sum(len(s) for s, _ in rows) or 1
    share = {}
    for sentence, role in rows:
        share[role] = share.get(role, 0) + len(sentence) / total
    section = (chunk.get("section") or "").casefold()
    if any(w in section for w in ("submission", "contention", "argument")):
        share["argument"] = max(share.get("argument", 0), 0.6)
    main = max(share, key=share.get) if share else "reasoning"
    return {"role": main, "has_holding": share.get("holding", 0) > 0, "argument_share": round(share.get("argument", 0), 2),
            "shares": {k: round(v, 2) for k, v in share.items()}}


def role_of_quote(text, quote):
    """The role of the sentence(s) of `text` that a quote comes from ("" if it cannot be placed)."""
    fold = lambda s: " ".join(s.split()).casefold()
    wanted = fold(quote)[:60]
    for sentence, role in sentence_roles(text):
        if wanted and wanted in fold(sentence):
            return role
    return ""


def looks_like_argument(chunk):
    """The passage is mostly a party's case, not the court's view (the whole passage is read, not its opening)."""
    return passage_roles(chunk)["argument_share"] >= 0.5


def adds_law(question, translation):
    """Code check on the model: no new numbers, and no 'Act' or 'Section' the person never mentioned."""
    new_numbers = set(re.findall(r"\d+", translation)) - set(re.findall(r"\d+", question))
    asked = question.casefold()
    new_act = re.search(r"\bAct\b", translation) and not re.search(r"\bact\b|अधिनियम|एक्ट|kanoon|कानून", asked)
    new_section = re.search(r"(?i)\bsection\b", translation) and not re.search(r"section|धारा|dhara", asked)
    return bool(new_numbers or new_act or new_section)


TRANSLATOR = ("You are a translator. Translate the user's Hindi or Hinglish into plain English. "
              "Translate only what is written. Never add a law, a section number or a fact. ")


TRANSLATION = {"type": "object", "properties": {"english": {"type": "string", "maxLength": 600}}, "required": ["english"]}


def translate(query):
    """The Ollama model chosen for CASE on the Settings page (qwen2.5:7b unless changed), through llm.ask like
    every other agent (one queue, retry, logging, keep-alive). Raises ValueError when the model cannot be used."""
    reply = llm.ask("CASE", TRANSLATOR + 'Reply in JSON: {"english": "<the translation>"}.', query, TRANSLATION)
    if reply is None:
        raise ValueError("the translation model is not available")
    return reply["english"]


def in_english(query):
    """The judgments are in English. Turn a Hindi or Hinglish question into English."""
    words = re.findall(r"[a-z]+", query.casefold())
    if not re.search(r"[ऀ-ॿ]", query) and sum(w in HINGLISH for w in words) < 2:
        return query
    try:
        answer = re.sub(r"^[\s#*\d.)\-\"]+", "", translate(query)).strip().strip('"')
    except (OSError, KeyError, ValueError) as error:            # model not reachable: search as typed
        print(f"(could not translate: {error}; searching as typed)", file=sys.stderr)
        return query
    if not answer or adds_law(query, answer):
        print("(translation added something that was not asked, or failed; searching as typed)", file=sys.stderr)
        return query
    return answer

class JudgmentSearch:
    """Meaning search + keyword search, merged, then re-ordered by a reranker."""

    def __init__(self, embed_query=None, rerank=None):
        """The two functions can be passed in so another part of the system shares its loaded models."""
        import bm25s

        self.chunks = read_jsonl(INDEX / "chunks.jsonl")
        self.vectors = np.load(INDEX / "vectors.npy").astype("float32")
        self.keyword = bm25s.BM25.load(str(INDEX / "bm25"))
        self.embed_query = embed_query or self._own_embedder()
        self.rerank = rerank or self._own_reranker()

    @staticmethod
    def _own_embedder():
        model = load_embedder()
        return lambda text: model.encode([f"query: {text}"], normalize_embeddings=True, convert_to_numpy=True)[0]

    @staticmethod
    def _own_reranker():
        import torch
        from sentence_transformers import CrossEncoder

        model = CrossEncoder(RERANK_MODEL[0], revision=RERANK_MODEL[1], max_length=512,
                             device="cuda" if torch.cuda.is_available() else "cpu", local_files_only=True)
        if torch.cuda.is_available():
            model.model.half()
        return lambda query, passages: model.predict([(query, p) for p in passages], batch_size=16,
                                                     show_progress_bar=False)

    def search(self, query, k=5, per_case=2, include_annexures=False):
        query = self.last_query = in_english(query)
        vector = np.asarray(self.embed_query(query), dtype="float32")
        by_meaning = np.argsort(self.vectors @ vector)[::-1][:60]
        words = words_for_keywords(query)
        by_words = []
        if words:
            found, scores = self.keyword.retrieve([words], k=60, show_progress=False)
            by_words = [int(i) for i, s in zip(found[0], scores[0]) if s > 0]
        fused = {}
        for ranking in (by_meaning, by_words):
            for rank, index in enumerate(ranking):
                fused[int(index)] = fused.get(int(index), 0) + 1 / (60 + rank)
        candidates = [i for i in sorted(fused, key=fused.get, reverse=True)
                      if include_annexures or self.chunks[i]["court_text"]][:40]
        scores = self.rerank(
            query, [f"{heading_of(self.chunks[i])}\n{self.chunks[i]['text']}" for i in candidates])
        results, seen = [], {}
        for score, index in sorted(zip(scores, candidates), reverse=True):
            chunk = self.chunks[index]
            if seen.get(chunk["case_id"], 0) >= per_case:
                continue
            seen[chunk["case_id"]] = seen.get(chunk["case_id"], 0) + 1
            results.append({**chunk, "score": float(score), "looks_like_argument": looks_like_argument(chunk)})
            if len(results) == k:
                break
        return results


def show(result):
    place = f"para {result['paragraph']}" if result["paragraph"] is not None else "unnumbered text"
    if not result["paragraph_reliable"]:
        place += " (number may be coarse, check the page)"
    voice = "mostly quotation" if result["quoted_share"] > 0.5 else "partly quotation" if result["quoted_share"] > 0.1 \
        else "court's text"
    if result["looks_like_argument"]:
        voice += " | MAY BE A PARTY'S ARGUMENT, not the decision"
    print(f"\n[{result['score']:.2f}] {result['title'] or result['source_file']}")
    print(f"       {result['citation']} | {result['date']} | {place} | page {result['page_start']} | {voice}")
    print(f"       {result['text'][:320]}...")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) >= 2 and sys.argv[1] == "build":
        build()
    elif len(sys.argv) >= 3 and sys.argv[1] == "search":
        searcher, asked = JudgmentSearch(), " ".join(sys.argv[2:])
        results = searcher.search(asked)
        if searcher.last_query != asked:
            print(f"searched in English as: {searcher.last_query}")
        if not results or results[0]["score"] < 0.1:
            print("\nNothing in these judgments looks relevant. Closest, for information only:")
        for result in results:
            show(result)
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
