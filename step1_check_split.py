"""Step 1: look at how an Act was split, before any AI model touches it.

Read-only. Uses the processed chunks in data_v2 (the copy with the English BNSS).

    python step1_check_split.py "Negotiable Instruments Act" 138
    python step1_check_split.py "Nagarik Suraksha Sanhita" 173
"""
import json
import sys
from pathlib import Path

CHUNKS = Path(__file__).parent / "data_v2" / "chunks" / "708468c80129" / "chunks.jsonl"


def find(act: str, section: str) -> list[dict]:
    act, section = act.casefold(), section.casefold()
    with CHUNKS.open(encoding="utf-8") as lines:
        rows = (json.loads(line) for line in lines)
        return [
            r for r in rows
            if act in (r["act_title"] or "").casefold()
            and str(r["section_no"] or "").casefold() == section
        ]


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    found = find(sys.argv[1], sys.argv[2])
    if not found:
        raise SystemExit("No chunk matches that Act name and section number.")
    for r in found:
        print("=" * 90)
        print(r["provision_path"])
        print(f"file: {r['source_file']} | PDF pages {r['page_start']}-{r['page_end']} "
              f"| part {r['part_index']} of {r['part_count']}")
        print("-" * 90)
        print(r["text"])
    print("=" * 90)
    print(f"{len(found)} chunk(s). Compare them with the PDF: is anything missing, "
          "cut in the middle, or mixed with footnotes?")


if __name__ == "__main__":
    main()
