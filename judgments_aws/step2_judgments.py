"""Step 2: split Supreme Court judgments into numbered paragraphs.

No AI model is used. It reads the PDFs and writes only into judgments_v1/.

    uv run --python 3.12 --with "pymupdf==2.1.*" python step2_judgments.py          (20 sample files)
    uv run --python 3.12 --with "pymupdf==2.1.*" python step2_judgments.py --all    (every file)
"""
import collections
import glob
import json
import os
import random
import re
import statistics
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "library" / "judgments_2026_pdfs"
OUT = ROOT / "judgments_v1"

HEADING = re.compile(r"^(J ?U ?D ?G ?(E ?)?M ?E ?N ?T|O ?R ?D ?E ?R)S?\s*[.:]?$")
AUTHOR = re.compile(r"^([A-Z][A-Za-z.' ]{2,40}?), ?(C\.? ?J\.? ?I\.?|C\.? ?J\.?|J\.)\s*[.:]?$")
SIGNATURE = re.compile(r"[….]{3,}.{0,25}?\b(C\.?J\.?I|J)\b\.?")
NUMBER = re.compile(r"^(\d{1,3})\s?[.)](?!\d)\s*(.*)$")
DATE = re.compile(r"(January|February|March|April|May|June|July|August|September|October|November|December)"
                  r".{0,12}20\d\d|\b\d{1,2}[./-]\d{1,2}[./-]20\d\d\b", re.IGNORECASE)
CONTENTS = re.compile(r"\.{5,}\s*[\dIVXivx\-– ]+$")
WORD = re.compile(r"[A-Za-z0-9ऀ-ॿ]+")


# ------------------------------------------------------------------ reading a page

def footnote_line_y(page):
    """Word-made PDFs draw a short rule (about 2 inches) above the footnotes."""
    found = [
        d["rect"].y0 for d in page.get_drawings()
        if 135 <= d["rect"].width <= 155 and d["rect"].height < 2.5 and d["rect"].y0 > page.rect.height * 0.35
    ]
    return max(found) if found else None


def rows_of(page, page_no):
    """Join the pieces that share a printed line, left to right."""
    pieces = []
    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines", []):
            spans = [s for s in line["spans"] if s["text"].strip()]
            if not spans or max(s["size"] for s in spans) < 6:      # digital-signature stamp
                continue
            if line["bbox"][1] >= page.rect.height - 72:            # running footer, page number
                continue
            pieces.append((line["bbox"], line["spans"]))
    pieces.sort(key=lambda p: ((p[0][1] + p[0][3]) / 2, p[0][0]))

    grouped = []
    for box, spans in pieces:
        if grouped:
            top, bottom = grouped[-1]["top"], grouped[-1]["bottom"]
            overlap = min(bottom, box[3]) - max(top, box[1])
            if overlap > 0.5 * min(bottom - top, box[3] - box[1]):
                grouped[-1]["parts"].append((box, spans))
                continue
        grouped.append({"top": box[1], "bottom": box[3], "parts": [(box, spans)]})

    rows = []
    for g in grouped:
        spans = [s for box, ss in sorted(g["parts"], key=lambda p: p[0][0]) for s in ss]
        sizes = collections.Counter()
        for s in spans:
            sizes[round(s["size"], 1)] += len(s["text"].strip())
        size = sizes.most_common(1)[0][0]
        text, markers, bold, chars = "", [], 0, 0
        previous_end = None
        for s in spans:
            t = s["text"]
            gap = previous_end is None or s["bbox"][0] - previous_end > 1.0
            previous_end = s["bbox"][2]
            small = s["flags"] & 1 or s["size"] < size * 0.75
            if small and t.strip().isdigit() and text.strip():
                markers.append(int(t.strip()))
                text += f"[fn{t.strip()}] "
                continue
            if gap and text and not text.endswith(" ") and not t.startswith(" "):
                text += " "
            text += t
            chars += len(t.strip())
            bold += len(t.strip()) if s["flags"] & 16 else 0
        text = " ".join(text.split())
        if not text or set(text) <= {"_", " "}:
            continue
        first = spans[0]
        rows.append({
            "page": page_no, "x": min(p[0][0] for p in g["parts"]), "y": g["top"], "size": size,
            "text": text, "markers": markers, "bold": chars > 0 and bold / chars > 0.9,
            "starts_small": first["size"] < size * 0.85 and first["text"].strip().isdigit(),
        })
    return rows


def read_pdf(path):
    body, footnotes = [], collections.defaultdict(dict)
    with pymupdf.open(path) as doc:
        pages = [(rows_of(p, i), footnote_line_y(p), p.rect.height) for i, p in enumerate(doc, 1)]
        total_pages = doc.page_count
        raw_first = doc[0].get_text()
    sizes = collections.Counter()
    for rows, _, _ in pages:
        for r in rows:
            sizes[r["size"]] += len(r["text"])
    body_size = sizes.most_common(1)[0][0]

    # drop headers that repeat on many pages
    repeats = collections.Counter(re.sub(r"\d+", "#", r["text"]) for rows, _, _ in pages for r in rows if r["y"] < 60)
    running = {k for k, v in repeats.items() if v > max(2, total_pages * 0.4)}

    for rows, rule_y, height in pages:
        rows = [r for r in rows if not (r["y"] < 60 and re.sub(r"\d+", "#", r["text"]) in running)]
        start = None
        if rule_y is not None:                  # an underlined heading is as wide as a footnote rule,
            first_below = next((r for r in rows if r["y"] >= rule_y - 1), None)     # so require small print
            if first_below is None or not (first_below["size"] <= body_size - 1.5 or first_below["starts_small"]):
                rule_y = None
        for i, r in enumerate(rows):
            below_rule = rule_y is not None and r["y"] >= rule_y - 1
            looks_like = (
                r["y"] > height * 0.55 and r["x"] < 135 and re.match(r"^(\[fn)?\d{1,3}\b(?!\.)", r["text"])
                and (r["size"] <= body_size - 1.5 or r["starts_small"])
            )
            if below_rule or looks_like:
                start = i
                break
        if start is None:
            body += rows
            continue
        body += rows[:start]
        current = None
        for r in rows[start:]:
            m = re.match(r"^(\d{1,3})\s+(.*)$", r["text"])
            if m:
                current = int(m[1])
                footnotes[r["page"]][current] = m[2]
            elif current is not None:
                footnotes[r["page"]][current] += " " + r["text"]
            else:                       # a footnote carried over from the previous page
                footnotes[r["page"]][0] = (footnotes[r["page"]].get(0, "") + " " + r["text"]).strip()
    return body, footnotes, body_size, total_pages, raw_first


# ------------------------------------------------------------------ finding the structure

def split_parts(rows):
    """cover | part (judgment or order) | signature | part | signature ..."""
    starts = [i for i, r in enumerate(rows) if HEADING.match(r["text"])]
    authors = [i for i, r in enumerate(rows) if AUTHOR.match(r["text"])]
    candidates = [i for i in starts[:1] + authors[:1]]
    first = min(candidates) if candidates else 0
    cover, parts, signatures = rows[:first], [], []
    current, signing = {"heading": None, "author": None, "rows": []}, False
    waited, dated = 0, False
    for r in rows[first:]:
        text = r["text"]
        is_opening = HEADING.match(text) or AUTHOR.match(text)
        if SIGNATURE.search(text) and (current["rows"] or signing):
            if not signing:
                parts.append(current)
                current, signing = {"heading": None, "author": None, "rows": []}, True
            waited, dated = 0, False
            signatures.append(r)
            continue
        if signing and not is_opening:
            if waited < 12 and not dated:           # names, place and date
                waited, dated = waited + 1, bool(DATE.search(text))
                signatures.append(r)
                continue
            signing = False
            current["after_signature"] = True
        if is_opening:
            signing = False
            if current.get("after_signature") and any("SUPREME COURT OF INDIA" in x["text"] for x in current["rows"][:8]):
                signatures.extend(current["rows"])      # keep the words, but not as paragraphs
                current = {"heading": None, "author": None, "rows": []}
            if current["rows"]:
                parts.append(current)
                current = {"heading": None, "author": None, "rows": []}
            if HEADING.match(text):
                current["heading"] = text.replace(" ", "").strip(".:")
            else:
                current["author"] = AUTHOR.match(text)[1].strip()
            continue
        current["rows"].append(r)
    if current["rows"]:
        parts.append(current)
    return cover, parts, signatures


def chain_length(numbers):
    last = length = 0
    for n in numbers:
        if last < n <= last + 3:
            last, length = n, length + 1
    return length


def numbering_style(rows):
    """Left position and type size this judgment uses for its OWN paragraph numbers.

    Long quotations and tables can outweigh the court's text, so the type size
    most common on the page cannot be trusted for this.
    """
    found = [(r["x"], r["size"], int(NUMBER.match(r["text"])[1])) for r in rows if NUMBER.match(r["text"])]
    best, best_score = (None, None), (0, 0, 0)
    for size in sorted({s for _, s, _ in found}):
        same_size = [(x, n) for x, s, n in found if abs(s - size) <= 0.6]
        for x in sorted({round(x) for x, _ in same_size}):
            near = [n for fx, n in same_size if abs(fx - x) <= 12]
            score = (chain_length(near), size, -x)
            if score > best_score:
                best, best_score = (x, size), score
    return best


def looks_like_heading(row, mostly_bold):
    text = row["text"]
    if len(text) > 90 or text[-1] in ".;,\"”'" or row["markers"]:
        return False
    letters = [c for c in text if c.isalpha()]
    if not letters:
        return False
    capitals = sum(c.isupper() for c in letters) / len(letters)
    return capitals > 0.8 or (row["bold"] and not mostly_bold)


def paragraphs_of(part, part_no, body_size, mostly_bold, warnings):
    rows = [r for r in part["rows"] if not CONTENTS.search(r["text"])]
    margin, number_size = numbering_style(rows)
    number_size = number_size or body_size
    text_columns = [r["x"] for r in rows if margin is not None and abs(r["x"] - margin) > 12
                    and margin < r["x"] < margin + 75 and r["size"] >= number_size - 0.5]
    text_column = statistics.mode([round(x) for x in text_columns]) if text_columns else (margin or 90)

    paragraphs, last, section = [], 0, None
    shift = 0                                   # how far the margin has moved on later pages
    page_left = {}
    for r in rows:
        if r["size"] >= number_size - 1.0:
            page_left[r["page"]] = min(r["x"], page_left.get(r["page"], r["x"]))
    current = {"number": None, "rows": [], "section": None}
    for i, r in enumerate(rows):
        m = NUMBER.match(r["text"])
        accept = False
        if m and margin is not None and r["size"] >= number_size - 1.0 and (
            abs(r["x"] - margin) <= 12
            # a quotation is never printed to the LEFT of the court's own numbers
            or (margin - 45 <= r["x"] < margin and last < int(m[1]) <= last + 3)
            # moved to the right: accept only the very next number, at the page's left edge
            or (r["x"] <= margin + 30 and int(m[1]) == last + 1 and r["x"] <= page_left.get(r["page"], 0) + 3)
        ):
            n = int(m[1])
            if last < n <= last + 3:
                accept = True
                if n != last + 1 and last:
                    warnings.append(f"part {part_no}: numbering jumps from {last} to {n}")
            elif n == 1 and last >= 3:          # numbering restarts, e.g. "Part II"
                later = [int(NUMBER.match(x["text"])[1]) for x in rows[i + 1:]
                         if NUMBER.match(x["text"]) and abs(x["x"] - margin) <= 12 and x["size"] >= number_size - 1.0]
                accept = 2 in later and (last + 1 not in later or later.index(2) < later.index(last + 1))
        if accept:
            headings = []
            while current["rows"] and len(headings) < 3 and looks_like_heading(current["rows"][-1], mostly_bold):
                headings.insert(0, current["rows"].pop()["text"])
            if current["rows"]:
                paragraphs.append(current)
            if headings:
                section = " / ".join(headings)
            last = int(m[1])
            shift = r["x"] - margin if abs(r["x"] - margin) > 12 else 0
            current = {"number": last, "rows": [], "section": section}
            r = {**r, "text": m[2], "quoted": False}
            if r["text"]:
                current["rows"].append(r)
            continue
        quoted = margin is not None and (
            (r["size"] <= number_size - 0.9 and r["x"] - shift > margin + 30) or r["x"] - shift > text_column + 22
        )
        current["rows"].append({**r, "quoted": quoted})
    if current["rows"]:
        paragraphs.append(current)
    return paragraphs


# ------------------------------------------------------------------ case details

def tidy_party(lines):
    text = " ".join(lines)
    text = re.sub(r"[….]*\s*(APPELLANT|RESPONDENT|PETITIONER|Appellant|Respondent|Petitioner)\s*(\(\s*[Ss]\s*\)|S\b|s\b)?",
                  " ", text)
    return " ".join(text.split()).strip(" .…-–")


def parties(cover):
    lines = [r["text"] for r in cover]
    for i, line in enumerate(lines):
        if re.fullmatch(r"(VERSUS|Versus|versus|VS\.?|Vs\.?|V/S)", line.strip()):
            before = []
            for prior in reversed(lines[:i]):
                prior = tidy_party([prior])
                if not prior:
                    continue
                if re.search(r"(OF\s*\d{4}|No\.?s?\b|NO\.?S?\b|JURISDICTION|REPORTABLE|\bIN\b$|\]|\)$)", prior) or len(before) == 7:
                    break
                before.insert(0, prior)
            after = []
            for later in lines[i + 1:]:
                if re.match(r"^(WITH|AND|WRIT|CIVIL|CRIMINAL|SPECIAL|\()", later) or len(after) == 7:
                    break
                after.append(later)
                if re.search(r"(?i)respondent", later):
                    break
            return tidy_party(before), tidy_party(after)
    return "", ""


def describe(name, cover, signatures, raw_first, total_pages):
    m = re.match(r"SC_(\d\d)-(\d\d)-(\d{4})_(\d+)_(\d{4})_(.+?)_No\.-(\d+)(?:-(\d+))?_-_(\d{4})", name)
    prefix = re.match(r"SC_(\d\d)-(\d\d)-(\d{4})_", name)       # the date is there even for odd file names
    date, case_number = (f"{prefix[3]}-{prefix[2]}-{prefix[1]}" if prefix else None), None
    if m:
        case_number = f"{m[6].replace('_', ' ')} No. {int(m[7])} of {m[9]}"
    citation = re.search(r"\b(20\d\d)\s*INSC\s*(\d+)", raw_first)
    appellant, respondent = parties(cover)
    judges = []
    for r in signatures:
        for found in re.findall(r"[\(\[]\s*([A-Z][A-Za-z.' ]{4,45}?)\s*[\)\]]", r["text"]):
            judge = " ".join(found.split())
            if judge.upper() not in [j.upper() for j in judges]:
                judges.append(judge)
    cover_text = " ".join(r["text"] for r in cover)
    return {
        "case_id": f"{citation[1]} INSC {citation[2]}" if citation else Path(name).stem,
        "neutral_citation": f"{citation[1]} INSC {citation[2]}" if citation else None,
        "case_number": case_number,
        "title": f"{appellant} v. {respondent}" if appellant and respondent else None,
        "date": date,
        "judges": judges,
        "reportable": None if "REPORTABLE" not in cover_text.upper() else
                      not re.search(r"NON\s*[-–]?\s*REPORTABLE", cover_text.upper()),
        "court": "Supreme Court of India",
        "source_file": name,
        "pages": total_pages,
    }


# ------------------------------------------------------------------ one judgment

def process(path):
    body, footnotes, body_size, total_pages, raw_first = read_pdf(path)
    cover, parts, signatures = split_parts(body)
    case = describe(os.path.basename(path), cover, signatures, raw_first, total_pages)
    warnings = []
    mostly_bold = sum(r["bold"] for r in body) > 0.5 * len(body)
    records, author = [], None
    for part_no, part in enumerate(parts, 1):
        appendix = part.get("after_signature", False)
        author = None if appendix else part["author"] or author
        for p in paragraphs_of(part, part_no, body_size, mostly_bold, warnings):
            rows = p["rows"]
            notes = {}
            for r in rows:
                for n in r["markers"]:
                    if n in footnotes.get(r["page"], {}):
                        notes[str(n)] = footnotes[r["page"]][n]
            segments = []
            for r in rows:
                kind = "quote" if r.get("quoted") else "court"
                if segments and segments[-1]["kind"] == kind:
                    segments[-1]["text"] += " " + r["text"]
                else:
                    segments.append({"kind": kind, "text": r["text"]})
            records.append({
                "case_id": case["case_id"], "part": part_no,
                "part_type": "AFTER SIGNATURE (annexure, not the court's reasoning)" if appendix else part["heading"],
                "court_text": not appendix,
                "author": author, "paragraph": p["number"], "section": p["section"],
                "page_start": rows[0]["page"], "page_end": rows[-1]["page"],
                "text": " ".join(s["text"] for s in segments), "segments": segments, "footnotes": notes,
            })

    numbered = [r for r in records if r["paragraph"] is not None]
    if not case["title"]:
        warnings.append("party names not found")
    if not case["judges"]:
        warnings.append("judges not found in the signature block")
    if not numbered:
        warnings.append("no numbered paragraphs found")
    long_ones = [r["paragraph"] for r in records if len(r["text"].split()) > 900]
    if long_ones:
        warnings.append(f"very long paragraph(s), check for a missed number: {long_ones[:8]}")

    for r in records:
        if r["paragraph"] is None or not r["court_text"]:
            continue
        own = " ".join(s["text"] for s in r["segments"] if s["kind"] == "court")
        inside = {int(n) for n in re.findall(r"(?<=[.:;] )(\d{1,3})\. (?=[A-Z])", own)}
        if {r["paragraph"] + 1, r["paragraph"] + 2} <= inside:
            warnings.append(f"paragraphs after {r['paragraph']} may be merged into it")

    printed = collections.Counter()
    with pymupdf.open(path) as doc:
        for page in doc:
            for w in page.get_text("words"):
                if w[1] < page.rect.height - 72:
                    printed.update(WORD.findall(w[4]))
    output = collections.Counter()
    for r in records:
        output.update(WORD.findall(r["text"] + " " + (r["section"] or "")))
    for r in cover + signatures:
        output.update(WORD.findall(r["text"]))
    for page in footnotes.values():
        for number, note in page.items():
            output.update(WORD.findall(f"{number} {note}"))
    for part in parts:
        output.update(WORD.findall(f"{part['heading'] or ''} {part['author'] or ''}"))
        output.update(w for r in part["rows"] if CONTENTS.search(r["text"]) for w in WORD.findall(r["text"]))
    missing = sum((printed - output).values())
    case.update(
        paragraphs=len(records), numbered_paragraphs=len(numbered), parts=len(parts),
        words_missing_percent=round(100 * missing / max(sum(printed.values()), 1), 1), warnings=warnings,
    )
    return case, records


def sample_files():
    """The same 20 files every time: two per month, mixed case types."""
    files = sorted(glob.glob(os.path.join(str(SOURCE), "*.pdf")))
    by_month = collections.defaultdict(list)
    for f in files:
        by_month[re.match(r"SC_\d\d-(\d\d)-", os.path.basename(f))[1]].append(f)
    rng, pick = random.Random(20), []
    for i, month in enumerate(sorted(by_month)):
        for kind in (["C.A.", "Crl.A."] if i % 3 else ["Crl.A.", "W.P."]):
            pool = by_month[month]
            choices = [f for f in pool if f"_{kind}" in f and f not in pick] or [f for f in pool if f not in pick]
            pick.append(rng.choice(choices))
    return pick


def review_page(case, records):
    lines = [
        f"# {case['title'] or case['source_file']}", "",
        f"- Citation: {case['neutral_citation']}  |  {case['case_number']}  |  {case['date']}",
        f"- Judges: {', '.join(case['judges']) or 'NOT FOUND'}  |  Reportable: {case['reportable']}",
        f"- PDF: library/judgments_2026_pdfs/{case['source_file']} ({case['pages']} pages)",
        f"- Warnings: {'; '.join(case['warnings']) or 'none'}", "",
        "Lines starting with `>` were read as quotations, not as this court's own words.", "",
    ]
    part = None
    for r in records:
        if r["part"] != part:
            part = r["part"]
            lines += ["", f"## Part {part}: {r['part_type'] or 'opinion'} ({r['author'] or 'author not stated'})", ""]
        label = f"Para {r['paragraph']}" if r["paragraph"] is not None else "Unnumbered text"
        section = f" · {r['section']}" if r["section"] else ""
        lines += [f"### {label} (page {r['page_start']}){section}", ""]
        for s in r["segments"]:
            lines += [("> " if s["kind"] == "quote" else "") + s["text"], ""]
        for n, note in r["footnotes"].items():
            lines += [f"_fn{n}: {note}_", ""]
    return "\n".join(lines)


def safe_process(path):
    try:
        return process(path)
    except Exception as error:                      # one bad file must not stop the run
        return {"source_file": os.path.basename(path), "warnings": [f"FAILED: {error!r}"]}, []


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    everything = "--all" in sys.argv
    out = ROOT / "library" / "judgments_2026" if everything else OUT        # the checked sample is left alone
    files = sorted(glob.glob(os.path.join(str(SOURCE), "*.pdf"))) if everything else sample_files()
    (out if everything else out / "review").mkdir(parents=True, exist_ok=True)
    cases, paragraphs = [], []
    with ProcessPoolExecutor(max_workers=min(12, os.cpu_count() or 2)) as pool:
        for number, (case, records) in enumerate(pool.map(safe_process, files), 1):
            cases.append(case)
            paragraphs += records
            if everything:
                if number % 100 == 0 or number == len(files):
                    print(f"{number}/{len(files)} judgments", flush=True)
                continue
            if not records:
                continue
            name = f"{number:02d}_{re.sub(r'[^A-Za-z0-9]+', '_', case['case_id'])}.md"
            (out / "review" / name).write_text(review_page(case, records), encoding="utf-8")
            print(f"{number:02d} {case['case_id']:<16} pages {case['pages']:>3} | paras {case['numbered_paragraphs']:>3} "
                  f"| parts {case['parts']} | judges {len(case['judges'])} | missing {case['words_missing_percent']}% "
                  f"| {'; '.join(case['warnings']) or 'ok'}")
    for name, rows in (("cases.jsonl", cases), ("paragraphs.jsonl", paragraphs)):
        (out / name).write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    clean = sum(not c["warnings"] for c in cases)
    print(f"\n{len(cases)} judgments, {len(paragraphs)} paragraph records, {clean} with no warnings -> {out}")


if __name__ == "__main__":
    main()
