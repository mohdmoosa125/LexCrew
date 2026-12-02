"""Read-only audit of the judgment stores: structure, metadata, chunk quality, vectors. Samples chunks for speed."""
import json, sys, sqlite3, collections, re, statistics, os, random
sys.stdout.reconfigure(encoding="utf-8")
C = collections.Counter
A = r"c:/agentic AI/library/judgments"
db = sqlite3.connect(f"file:{A}/judgments.db?mode=ro", uri=True)
ncase = db.execute("select count(*) from cases").fetchone()[0]
nchunk, maxid = db.execute("select count(*), max(id) from chunks").fetchone()
rows = os.path.getsize(f"{A}/vectors.f16") // (768 * 2)
print(f"== AWS LIBRARY: cases {ncase} | chunks {nchunk} (max id {maxid}) | vector rows {rows} | rows match ids: {rows == maxid + 1 or rows == maxid}")
print(" by court:", db.execute("select court_level, count(*) from cases group by 1").fetchall())
print(" keyword index rows:", db.execute("select count(*) from words_docsize").fetchone()[0])
cases = [(cid, yr, json.loads(d)) for cid, yr, d in db.execute("select case_id, year, data from cases")]
print(" case fields:", sorted(cases[0][2].keys()))
f = lambda k: sum(not c.get(k) for _, _, c in cases)
print(f" cases missing: title {f('title')} | date {f('date')} | neutral citation {f('citation')} | report citation {f('report_citation')} | bench/judges {f('judges') if 'judges' in cases[0][2] else 'field absent'}")
years = C((yr // 10) * 10 for _, yr, _ in cases if yr)
print(" by decade:", dict(sorted(years.items())))
cit = C(c.get("citation") for _, _, c in cases if c.get("citation"))
print(" neutral citations used by more than one case:", sum(k > 1 for k in cit.values()))
tt = C((c.get("title"), (c.get("date") or "")[:10]) for _, _, c in cases)
print(" same title + date twice:", sum(k > 1 for k in tt.values()))
per = dict(db.execute("select case_id, count(*) from chunks group by 1"))
n = sorted(per.values())
print(f" chunks per case: median {statistics.median(n)}, p5 {n[len(n)//20]}, p95 {n[len(n)*19//20]}, max {n[-1]} | cases with NO chunks: {ncase - len(per)} | cases with under 3 chunks: {sum(v < 3 for v in n)}")
court = db.execute("select court_text, count(*) from chunks group by 1").fetchall()
print(" chunks marked court's own text (1) vs not (0):", court)
random.seed(1)
ids = random.sample(range(1, maxid), 60000)
sample = []
for i in range(0, len(ids), 900):
    q = ",".join(map(str, ids[i:i + 900]))
    sample += [(ct, json.loads(d)) for ct, d in db.execute(f"select court_text, data from chunks where id in ({q})")]
print(f"\n== CHUNK QUALITY (random sample of {len(sample)})")
print(" chunk fields:", sorted(sample[0][1].keys()))
S = len(sample)
p = lambda n: f"{n} ({100 * n / S:.1f}%)"
print(" paragraph number missing:", p(sum(c.get("paragraph") is None for _, c in sample)),
      "| marked unreliable:", p(sum(not c.get("paragraph_reliable") for _, c in sample)))
seg = C(s["kind"] for _, c in sample for s in c.get("segments", []))
print(" segment kinds inside chunks:", dict(seg))
print(" chunks with NO segments:", p(sum(not c.get("segments") for _, c in sample)),
      "| mostly quotation (>50%):", p(sum((c.get("quoted_share") or 0) > 0.5 for _, c in sample)),
      "| containing headnote text:", p(sum(any(s["kind"] == "headnote" for s in c.get("segments", [])) for _, c in sample)))
L = sorted(len(c["text"]) for _, c in sample)
print(f" text length: median {statistics.median(L):.0f}, p5 {L[S//20]}, p95 {L[S*19//20]}, max {L[-1]} | under 80 chars: {p(sum(l < 80 for l in L))}")
margin = re.compile(r"(?<=[a-z,;]) [A-H] (?=[a-z(])")
hyph = re.compile(r"[a-z]- [a-z]")
runhead = re.compile(r"SUPREME COURT REPORTS|\[\d{4}\] \d+ S\.C\.R\.")
garble = lambda t: sum(ch.isalpha() or ch.isspace() for ch in t) / max(len(t), 1) < 0.80
print(" with law-report margin letters (A-H) inside sentences:", p(sum(bool(margin.search(c["text"])) for _, c in sample)))
print(" with page headers of the law report inside the text:", p(sum(bool(runhead.search(c["text"])) for _, c in sample)))
print(" with words broken by a hyphen and space:", p(sum(bool(hyph.search(c["text"])) for _, c in sample)))
print(" heavily garbled (under 80% letters/spaces):", p(sum(garble(c["text"]) for _, c in sample)))
start_mid = sum(bool(re.match(r"\s*[a-z]", c["text"])) for _, c in sample)
end_mid = sum(not re.search(r"[.?!:;\"'”’)\]]\s*$", c["text"]) for _, c in sample)
print(" chunk STARTS in the middle of a sentence:", p(start_mid), "| ENDS in the middle of a sentence:", p(end_mid))
arg = re.compile(r"(learned )?(senior )?counsel|submitted that|contended|argued|it (is|was) (submitted|urged|contended)", re.I)
print(" court-text chunks that read as a party's argument:", p(sum(bool(ct) and bool(arg.search(c["text"][:300])) for ct, c in sample)),
      "| flagged looks_like_argument in store:", "field absent" if "looks_like_argument" not in sample[0][1] else p(sum(bool(c.get("looks_like_argument")) for _, c in sample)))
hold = re.compile(r"\bwe (hold|are of the (considered )?(view|opinion))|\bit is (held|declared)|\bwe (therefore|accordingly|thus) (hold|direct|declare)|\bin our (considered )?(view|opinion)\b", re.I)
print(" chunks with the court's own holding words (we hold / in our view ...):", p(sum(bool(hold.search(c["text"])) for _, c in sample)))
print(" metadata that would mark a HOLDING, RATIO or OUTCOME:", [k for k in sample[0][1] if re.search(r"hold|ratio|outcome|dispos|role|section_type", k)] or "none")
print(" overruled list (whole judgments):", len(json.load(open(f"{A}/overruled.json", encoding="utf-8"))))

print("\n== EARLIER 2026 SET (judgments_index)")
P = r"c:/agentic AI/library/judgments_2026_index/chunks.jsonl"
ch = [json.loads(l) for l in open(P, encoding="utf-8")]
import numpy as np
v = np.load(r"c:/agentic AI/library/judgments_2026_index/vectors.npy", mmap_mode="r")
print(f" chunks {len(ch)} | vectors {v.shape} | match: {len(ch) == v.shape[0]} | cases {len({c['case_id'] for c in ch})}"
      f" | no paragraph: {sum(c.get('paragraph') is None for c in ch)} | no citation: {sum(not c.get('citation') for c in ch)} | no title: {sum(not c.get('title') for c in ch)}")
both = {c.get("citation") for c in ch if c.get("citation")} & set(cit)
print(" 2026-set judgments also in the AWS library (same neutral citation):", len(both))
