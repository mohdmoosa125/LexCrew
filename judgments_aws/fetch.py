"""Download Supreme Court and High Court judgments from AWS Open Data (free, no account, CC-BY-4.0).

Only Python's own library is used. Every download can be stopped and started again:
a half-finished file carries on from where it stopped.

    python fetch.py plan        how much will be downloaded (nothing is downloaded)
    python fetch.py sc-meta     Supreme Court case details (parquet), every year
    python fetch.py sc-pdf      Supreme Court English judgments (PDFs in .tar bundles), every year
    python fetch.py hc-meta     High Court case details (parquet), 2021-2025, all courts
    python fetch.py hc-pdf      High Court judgments: about 1 GB per court, spread over 2021-2025
    python fetch.py all         all four, in that order

Sources
    s3://indian-supreme-court-judgments   https://registry.opendata.aws/indian-supreme-court-judgments/
    s3://indian-high-court-judgments      https://registry.opendata.aws/indian-high-court-judgments/
"""
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).parent
RAW = ROOT.parent / "library" / "judgments_raw"
SC = "indian-supreme-court-judgments"
HC = "indian-high-court-judgments"
HC_YEARS = range(2021, 2026)
HC_BYTES_PER_COURT = 1_000_000_000          # "1 GB from each state"
THREADS = 4

COURTS = {   # court code in the dataset -> name
    "1_12": "Jammu & Kashmir and Ladakh", "2_5": "Himachal Pradesh", "3_22": "Punjab & Haryana",
    "5_15": "Uttarakhand", "7_26": "Delhi", "8_9": "Rajasthan", "9_13": "Allahabad", "10_8": "Patna",
    "11_24": "Sikkim", "14_25": "Manipur", "16_20": "Tripura", "17_21": "Meghalaya", "18_6": "Gauhati",
    "19_16": "Calcutta", "20_7": "Jharkhand", "21_11": "Orissa", "22_18": "Chhattisgarh",
    "23_23": "Madhya Pradesh", "24_17": "Gujarat", "27_1": "Bombay", "28_2": "Andhra Pradesh",
    "29_3": "Karnataka", "32_4": "Kerala", "33_10": "Madras", "36_29": "Telangana",
}


def url(bucket, key):
    return f"https://{bucket}.s3.amazonaws.com/{urllib.parse.quote(key)}"


def listing(bucket, prefix):
    """Every (key, size) under a prefix."""
    found, token = [], None
    while True:
        address = f"https://{bucket}.s3.amazonaws.com/?list-type=2&prefix={urllib.parse.quote(prefix)}&max-keys=1000"
        if token:
            address += "&continuation-token=" + urllib.parse.quote(token)
        page = fetch_text(address)
        found += [(k, int(s)) for k, s in re.findall(r"<Key>([^<]*)</Key>.*?<Size>(\d+)</Size>", page)]
        more = re.search(r"<NextContinuationToken>([^<]*)", page)
        if not more:
            return found
        token = more[1]


def fetch_text(address, tries=5):
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(address, timeout=60) as reply:
                return reply.read().decode()
        except OSError:
            if attempt == tries - 1:
                raise
            time.sleep(2 ** attempt)


def download(bucket, key, target, upto=None, tries=8):
    """Save bytes 0..upto-1 of an object (all of it when upto is None). Carries on a half-done file."""
    target.parent.mkdir(parents=True, exist_ok=True)
    for attempt in range(tries):
        have = target.stat().st_size if target.exists() else 0
        if upto is not None and have >= upto:
            return have
        headers = {}
        if have or upto is not None:
            headers["Range"] = f"bytes={have}-" + ("" if upto is None else str(upto - 1))
        try:
            request = urllib.request.Request(url(bucket, key), headers=headers)
            with urllib.request.urlopen(request, timeout=120) as reply, open(target, "ab") as out:
                if have and reply.status != 206:        # server ignored the range: start again
                    out.truncate(0)
                while block := reply.read(1 << 20):
                    out.write(block)
            if upto is None:
                return target.stat().st_size
        except urllib.error.HTTPError as error:
            if error.code == 416:                       # already complete
                return target.stat().st_size
            if attempt == tries - 1:
                raise
            time.sleep(2 ** attempt)
        except OSError:
            if attempt == tries - 1:
                raise
            time.sleep(2 ** attempt)
    return target.stat().st_size


def share_out(budget, sizes):
    """Split a byte budget over several files fairly. A small file gives its unused share to the others."""
    shares, left = {}, budget
    order = sorted(sizes, key=sizes.get)
    for i, name in enumerate(order):
        fair = left // (len(order) - i)
        shares[name] = min(sizes[name], fair)
        left -= shares[name]
    return shares


# ------------------------------------------------------------------ the four jobs

def sc_meta_jobs():
    return [(SC, k, RAW / "sc" / "meta" / (k.split("/")[2] + ".parquet"), None, s)
            for k, s in listing(SC, "metadata/parquet/") if k.endswith(".parquet")]


def sc_pdf_jobs():
    jobs = []
    for k, s in listing(SC, "data/tar/"):
        if "/english/" in k and k.endswith(".tar"):
            year = k.split("/")[2]
            jobs.append((SC, k, RAW / "sc" / "tar" / year / Path(k).name, None, s))
    return jobs


def hc_meta_jobs():
    jobs = []
    for year in HC_YEARS:
        for k, s in listing(HC, f"metadata/parquet/year={year}/"):
            if k.endswith(".parquet"):
                jobs.append((HC, k, RAW / "hc" / "meta" / Path(*k.split("/")[2:]), None, s))
    return jobs


def hc_pdf_jobs():
    tars = {}
    for year in HC_YEARS:
        for k, s in listing(HC, f"data/tar/year={year}/"):
            if k.endswith(".tar"):
                tars[k] = s
    jobs = []
    for court in COURTS:
        mine = {k: s for k, s in tars.items() if f"/court={court}/" in k}
        by_year = {}
        for k, s in mine.items():
            by_year.setdefault(k.split("/")[2], {})[k] = s
        year_shares = share_out(HC_BYTES_PER_COURT, {y: sum(v.values()) for y, v in by_year.items()})
        for year, files in by_year.items():
            for k, share in share_out(year_shares[year], files).items():
                if share:
                    whole = share == files[k]
                    jobs.append((HC, k, RAW / "hc" / "tar" / Path(*k.split("/")[2:]), None if whole else share, share))
    return jobs


JOBS = {"sc-meta": sc_meta_jobs, "sc-pdf": sc_pdf_jobs, "hc-meta": hc_meta_jobs, "hc-pdf": hc_pdf_jobs}

FAST_HOST = {SC: "indian-supreme-court-judgments.s3.dualstack.ap-south-1.amazonaws.com",
             HC: "indian-high-court-judgments.s3.dualstack.ap-south-1.amazonaws.com"}
PIECE = 16 * 1024 * 1024
FAST_THREADS = 12


def fetch_piece(bucket, key, piece, start, end, tries=10):
    """Bytes start..end (inclusive) into their own small file; carries on a half-done piece."""
    want = end - start + 1
    for attempt in range(tries):
        have = piece.stat().st_size if piece.exists() else 0
        if have >= want:
            return
        request = urllib.request.Request(f"https://{FAST_HOST[bucket]}/{urllib.parse.quote(key)}",
                                         headers={"Range": f"bytes={start + have}-{end}"})
        try:
            with urllib.request.urlopen(request, timeout=60) as reply, open(piece, "ab") as out:
                while block := reply.read(1 << 18):
                    out.write(block)
        except OSError:
            if attempt == tries - 1:
                raise
            time.sleep(min(2 ** attempt, 30))


def run_fast(name):
    """Same files as `run`, but each file is cut into 16 MB pieces fetched 12 at a time.
    A file only reaches its full size when every piece is in, so readers never see half a file."""
    from concurrent.futures import as_completed
    jobs = JOBS[name]()
    todo = [j for j in jobs if j[3] is None and not (j[2].exists() and j[2].stat().st_size == j[4])]
    left = sum(j[4] - (j[2].stat().st_size if j[2].exists() else 0) for j in todo)
    print(f"{name} (fast): {len(todo)} files to finish, {left / 1e9:.2f} GB, {FAST_THREADS} connections", flush=True)
    started, got = time.time(), 0
    waiting = {}
    with ThreadPoolExecutor(FAST_THREADS) as pool:
        futures = {}
        for bucket, key, target, _, size in todo:            # oldest years first, so they finish in order
            target.parent.mkdir(parents=True, exist_ok=True)
            have = target.stat().st_size if target.exists() else 0
            pieces = []
            for n, start in enumerate(range(have, size, PIECE)):
                end = min(start + PIECE, size) - 1
                piece = target.with_name(f"{target.name}.piece{n:05d}")
                pieces.append(piece)
                futures[pool.submit(fetch_piece, bucket, key, piece, start, end)] = (target, end - start + 1)
            waiting[target] = [pieces, len(pieces), size]
        for future in as_completed(futures):
            target, length = futures[future]
            future.result()
            got += length
            waiting[target][1] -= 1
            if waiting[target][1] == 0:                        # all pieces in: join them onto the file
                pieces, _, size = waiting.pop(target)
                with open(target, "ab") as out:
                    for piece in pieces:
                        out.write(piece.read_bytes())
                for piece in pieces:
                    piece.unlink()
                if target.stat().st_size != size:
                    raise OSError(f"{target}: expected {size} bytes, got {target.stat().st_size}")
                rate = got / max(time.time() - started, 1)
                print(f"  done {target.relative_to(ROOT)} | {got / 1e9:.2f} / {left / 1e9:.2f} GB "
                      f"({rate / 1e6:.1f} MB/s, about {(left - got) / max(rate, 1) / 60:.0f} min left)", flush=True)
    manifest = [{"key": k, "file": str(Path("raw") / t.relative_to(RAW)), "bytes": s, "whole_object": True, "object_bytes": s}
                for _, k, t, upto, s in jobs if upto is None]
    (RAW / f"manifest_{name}.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    print(f"{name}: finished", flush=True)


def run(name):
    jobs = JOBS[name]()
    total = sum(j[4] for j in jobs)
    print(f"{name}: {len(jobs)} files, {total / 1e9:.2f} GB", flush=True)
    done, started = 0, time.time()
    manifest = []

    def one(job):
        bucket, key, target, upto, size = job
        got = download(bucket, key, target, upto)
        complete = upto is None and got == size
        if upto is None and got != size:
            raise OSError(f"{key}: expected {size} bytes, got {got}")
        return {"key": key, "file": str(Path("raw") / target.relative_to(RAW)), "bytes": got,
                "whole_object": complete, "object_bytes": size if upto is None else None}

    with ThreadPoolExecutor(THREADS) as pool:
        for record in pool.map(one, jobs):
            manifest.append(record)
            done += record["bytes"]
            rate = done / max(time.time() - started, 1)
            print(f"  {done / 1e9:6.2f} / {total / 1e9:.2f} GB  ({rate / 1e6:.1f} MB/s)  {record['file']}", flush=True)
    out = RAW / f"manifest_{name}.json"
    out.write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    print(f"{name}: finished, list written to {out.relative_to(ROOT)}", flush=True)


def plan():
    for name, make in JOBS.items():
        jobs = make()
        print(f"{name:8} {len(jobs):5} files  {sum(j[4] for j in jobs) / 1e9:7.2f} GB", flush=True)
        if name == "hc-pdf":
            for court, label in COURTS.items():
                mine = sum(j[4] for j in jobs if f"/court={court}/" in j[1])
                print(f"           {label:28} {mine / 1e9:5.2f} GB")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    what = sys.argv[1] if len(sys.argv) > 1 else ""
    if what == "plan":
        plan()
    elif what == "all":
        for name in JOBS:
            run(name)
    elif what in JOBS:
        run(what)
    elif what.endswith("-fast") and what[:-5] in JOBS:
        run_fast(what[:-5])
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
