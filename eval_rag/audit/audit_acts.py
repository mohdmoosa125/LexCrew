"""Read-only audit of the Acts store (data_v2): documents, hierarchy, chunks, vector and keyword index."""
import json, sys, collections, re, hashlib, sqlite3, os, statistics
sys.stdout.reconfigure(encoding="utf-8")
R = r"c:/agentic AI/library/acts"
C = collections.Counter
docs = {d["source_file"]: d for d in map(json.loads, open(f"{R}/documents/documents.jsonl", encoding="utf-8"))}
diag = {d["source_file"]: d for d in map(json.loads, open(f"{R}/provisions/structure_diagnostics.jsonl", encoding="utf-8"))}
meta = json.load(open(f"{R}/indexes/full/index_meta.json"))
chunks = [json.loads(l) for l in open(f"{R}/chunks/{meta['chunker_hash']}/chunks.jsonl", encoding="utf-8")]
pdfs = sum(f.lower().endswith(".pdf") for f in os.listdir(r"c:/agentic AI/library/acts_pdfs"))
print(f"== A. DOCUMENTS: {len(docs)} | corpus PDFs: {pdfs}")
print(" by type:", dict(C(d["document_type"] for d in docs.values())))
print(" by hierarchy schema:", dict(C(d["hierarchy_schema"] for d in docs.values())))
print(" by status:", dict(C(d["status"] for d in docs.values())))
for d in docs.values():
    if d["status"] != "ok":
        print("   NOT OK:", d["source_file"][:60], "|", d["status"], "|", d["reason"])
odd = [d for d in docs.values() if not d["act_title"] or re.search(r"^\W|\.pdf|_", d["act_title"])
       or len(d["act_title"]) > 120 or d["act_title"].islower()]
print(f" odd titles: {len(odd)}")
for d in odd[:12]:
    print("   ", repr(d["act_title"][:90]), "<-", d["source_file"][:50])
noyear = [d for d in docs.values() if not d["act_year"] or not (1800 <= int(d["act_year"]) <= 2026)]
print(f" missing/implausible year: {len(noyear)}", [(d["act_title"][:40], d["act_year"]) for d in noyear[:6]])
titles = C((d["act_title"], d["act_year"]) for d in docs.values())
print(" same title+year in two files:", [(t, n) for t, n in titles.items() if n > 1][:8])
by_doc = collections.defaultdict(list)
for c in chunks:
    by_doc[c["source_file"]].append(c)
print(" documents with no chunks:", [f[:50] for f in docs if f not in by_doc][:10],
      "| chunk files not in documents:", [f for f in by_doc if f not in docs][:5])

print("\n== B. HIERARCHY (documents typed as Acts)")
acts = [d for d in docs.values() if d["document_type"] == "act"]
zero = [d for d in acts if diag.get(d["source_file"], {}).get("sections", 0) == 0]
print(f" Acts: {len(acts)} | with NO section found: {len(zero)}")
for d in zero[:15]:
    print("   ", d["act_title"][:60], "| pages", d["page_count"], "| schema", d["hierarchy_schema"],
          "| mode", diag.get(d["source_file"], {}).get("mode"))
warn = C(w.split(":")[0][:60] for d in diag.values() for w in d.get("warnings", []))
print(" parser warnings:", dict(warn.most_common(8)))
gaps, dups, few = [], [], []
for d in acts:
    nums = diag.get(d["source_file"], {}).get("section_numbers", [])
    ints = [int(m.group()) for n in nums if (m := re.match(r"\d+", str(n)))]
    if not ints:
        continue
    missing = sorted(set(range(1, max(ints) + 1)) - set(ints))
    if len(missing) > max(3, 0.15 * max(ints)):
        gaps.append((d["act_title"][:55], len(set(ints)), max(ints), len(missing)))
    c = C(map(str, nums))
    rep = [n for n, k in c.items() if k > 1]
    if len(rep) > max(2, 0.1 * len(nums)):
        dups.append((d["act_title"][:55], len(rep), len(nums)))
    if d["page_count"] >= 20 and len(set(ints)) < d["page_count"] / 6:
        few.append((d["act_title"][:55], d["page_count"], len(set(ints))))
print(f" Acts with many MISSING section numbers (>15% of the range): {len(gaps)}")
for g in sorted(gaps, key=lambda g: -g[3])[:15]:
    print("    %-55s found %d of 1..%d (missing %d)" % g)
print(f" Acts with many REPEATED section numbers: {len(dups)}")
for g in sorted(dups, key=lambda g: -g[1])[:10]:
    print("    %-55s %d repeated of %d" % g)
print(f" long Acts with very few sections for their size: {len(few)}")
for g in sorted(few, key=lambda g: -g[1])[:10]:
    print("    %-55s %d pages, %d sections" % g)

print(f"\n== C. CHUNKS: {len(chunks)} (index says {meta['chunk_count']})")
print(" by document type:", dict(C(c["document_type"] for c in chunks)))
actc = [c for c in chunks if c["document_type"] == "act"]
print(f" Act chunks: {len(actc)} | with section number: {sum(c['section_no'] is not None for c in actc)}"
      f" | in a schedule: {sum(c['schedule'] is not None for c in actc)}"
      f" | neither (preamble/unplaced): {sum(c['section_no'] is None and c['schedule'] is None for c in actc)}")
sec = [c for c in actc if c["section_no"] is not None]
print(f" section chunks without a heading: {sum(not c['section_heading'] for c in sec)}"
      f" | without chapter: {sum(c['chapter_no'] is None for c in sec)}"
      f" | heading_context missing: {sum(not c['heading_context'] for c in chunks)}")
print(" chunk title differs from its document's title:",
      sum(c["act_title"] != docs[c["source_file"]]["act_title"] for c in chunks if c["source_file"] in docs),
      "| type differs:", sum(c["document_type"] != docs[c["source_file"]]["document_type"] for c in chunks if c["source_file"] in docs))
L = sorted(len(c["text"]) for c in chunks)
print(f" text length (chars): median {statistics.median(L):.0f}, p5 {L[len(L)//20]}, p95 {L[len(L)*19//20]}, max {L[-1]}"
      f" | under 40 chars: {sum(l < 40 for l in L)} | over 2500: {sum(l > 2500 for l in L)}")


def junk(t):
    return len(t) >= 60 and sum(ch.isalpha() for ch in t) / len(t) < 0.55


j = [c for c in chunks if junk(c["text"])]
print(f" chunks that look like OCR junk / tables (letters < 55%): {len(j)}", dict(C(c["act_title"][:40] for c in j).most_common(5)))
ids = C(c["chunk_id"] for c in chunks)
texts = C(hashlib.md5(c["text"].encode()).hexdigest() for c in chunks if len(c["text"]) > 200)
print(f" duplicate chunk ids: {sum(k > 1 for k in ids.values())} | long chunks with identical text: {sum(k - 1 for k in texts.values() if k > 1)}")
parts = collections.defaultdict(set)
for c in chunks:
    parts[(c["source_file"], c["provision_path"], c["part_count"])].add(c["part_index"])
print(" provisions split into parts with a part MISSING:", sum(len(s) != k[2] for k, s in parts.items() if k[2]))
print(" page_start > page_end:", sum((c["page_start"] or 0) > (c["page_end"] or 0) for c in chunks))
longh = [c for c in sec if c["section_heading"] and len(c["section_heading"]) > 160]
print(f" section headings longer than 160 chars (text swallowed into the heading): {len({(c['source_file'], c['section_no']) for c in longh})} sections")
numh = [c for c in sec if c["section_heading"] and re.match(r"^[\d(]", c["section_heading"])]
print(f" headings starting with a number/bracket: {len({(c['source_file'], c['section_no']) for c in numh})} sections")

print("\n== D. INDEXES")
con = sqlite3.connect(f"file:{R}/indexes/full/chroma/chroma.sqlite3?mode=ro", uri=True)
n = con.execute("select count(*) from embeddings").fetchone()[0]
eids = {r[0] for r in con.execute("select embedding_id from embeddings")}
cids = set(ids)
print(f" Chroma vectors: {n} | chunk ids: {len(cids)} | vectors without a chunk: {len(eids - cids)} | chunks without a vector: {len(cids - eids)}")
print(" Chroma collections:", con.execute("select name, dimension from collections").fetchall())
keys = [r[0] for r in con.execute("select distinct key from embedding_metadata limit 40")]
print(" metadata stored with each vector:", keys)
b = json.load(open(f"{R}/indexes/full/bm25/chunk_ids.json"))
print(f" keyword index ids: {len(b)} | not in chunks: {len(set(b) - cids)} | chunks not in keyword index: {len(cids - set(b))}")
sha = hashlib.sha256(open(f"{R}/chunks/{meta['chunker_hash']}/chunks.jsonl", "rb").read()).hexdigest()
print(" embedding model:", meta["embedding_model"], "| dim", meta["dim"], "| chunk file matches the index's fingerprint:", sha == meta["chunks_sha256"])
