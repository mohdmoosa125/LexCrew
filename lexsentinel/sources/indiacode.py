"""India Code (indiacode.gov.in, Legislative Department, Ministry of Law and Justice).

Facts checked on 2026-12-01 (see docs/lexsentinel/EYE_ARCHITECTURE.md):
  * The site is a JavaScript app (DSpace 7); its pages need a browser. robots.txt answers "Internal Server Error";
    there is no sitemap and no RSS feed.
  * Its Terms of Use forbid "any automated means to access the Portal for any purpose without our express written
    permission". Official APIs are offered on API Setu ("IndiaCode Legislative APIs"), which needs registration.
  * So today this adapter reads pages a person saved (SnapshotTransport). A LiveTransport only runs once the
    permission or API registration is recorded in source_policy.json.

Pages it understands (by their visible text):
  * Central Laws, newest first: "<Act Number> <Title, Year> <dd-mm-yyyy enactment date>", with links /act/<uuid>
  * Recent Updated Acts (home > View More): "<Title, Year> Submission Date: <Mon D, YYYY>"
  * An Act's item page: Act Year, Enact Date, Published date, Act Number, Ministry, Title, the PDF name and size
  * Downloaded PDFs: their sha256, matched to an item page by file name
"""
from __future__ import annotations

import re

from .base import Observation, SourceAdapter, sha256_of

SITE = "https://indiacode.gov.in"
YEAR = r"(?:1[6-9]|20)\d\d"
TITLE = rf"The\s.+?\b{YEAR}"
LIST_ROW = re.compile(rf"(?:^|\s)(?P<num>\d{{1,4}})\s+(?P<title>{TITLE})\s+(?P<date>\d{{2}}-\d{{2}}-\d{{4}})(?=\s|$)")
LINK = re.compile(r"^LINKS\s+(?P<href>/(?:act|items)/(?P<uuid>[0-9a-f-]{36}))\s+(?P<title>.+)$", re.M)
SUBMITTED = re.compile(r"Submission Date:\s*")
DATE_WORDS = re.compile(r"^(?P<date>[A-Z][a-z]{2}\s+\d{1,2},\s+\d{4})\s*")
TITLE_AT_END = re.compile(rf"(?P<title>{TITLE})\s*$")
ITEM_FIELDS = {
    "year": re.compile(r"Act Year\s+(\d{4})"),
    "enacted": re.compile(r"Enact Date\s+(\d{2}-\d{2}-\d{4})"),
    "published": re.compile(r"Published date:\s*(\d{2}-\d{2}-\d{4})"),
    "act_number": re.compile(r"Act Number\s+(\d{1,4})"),
    "ministry": re.compile(r"Ministry Name\s+(.+?)\s+Jurisdiction\b"),
    "department": re.compile(r"Department Name\s+(.+?)\s+Ministry Name\b"),
    "title": re.compile(r"Title:\s+(.+?)\s+Long Title\b"),
}
PDF = re.compile(r"(?P<name>[A-Za-z0-9_\-]+\.pdf)\s+(?P<size>\d[\d.,]*\s*[KMG]B)")
CAPTURED = re.compile(r"Captured\s+(\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2})\s+from\s+(\S+)")
ITEM_URL = re.compile(r"/(?:items|act)/([0-9a-f-]{36})")


def tidy(title: str) -> str:
    return " ".join(title.replace("’", "'").split()).strip(" ,.")


def title_key(title: str) -> str:
    """Comparable form of a title, used only to join two pages' views of the same Act."""
    return re.sub(r"[^a-z0-9]+", " ", tidy(title).casefold()).strip()


def year_in(title: str) -> int | None:
    found = re.findall(YEAR, title or "")
    return int(found[-1]) if found else None


class IndiaCode(SourceAdapter):
    name = "indiacode"
    official_hosts = ("indiacode.gov.in",)

    def observe(self, transport):
        found: dict[str, Observation] = {}
        problems: list[str] = []
        by_title: dict[str, str] = {}

        def merge(obs: Observation):
            key = title_key(obs.title or obs.item_id)
            have = found.get(obs.item_id)
            if have is None and "|" in obs.item_id:          # no id of its own: join the entry with this title
                have = found.get(by_title.get(key, ""))
            if have is None and "|" not in obs.item_id:      # a real id: it may complete an entry seen without one
                other = found.get(by_title.get(key, ""))
                have = other if other is not None and "|" in other.item_id else None
            if have is None:
                found[obs.item_id] = obs
                by_title.setdefault(key, obs.item_id)
                return
            for name, value in obs.as_dict().items():        # a second page adds what the first did not show
                if name == "evidence":
                    have.evidence.setdefault("pages", []).extend(value.get("pages", []))
                    for detail, said in value.items():       # ministry, department: what the other page added
                        if detail != "pages" and said and not have.evidence.get(detail):
                            have.evidence[detail] = said
                elif value and not getattr(have, name):
                    setattr(have, name, value)
            if have.item_id.count("|") and not obs.item_id.count("|"):   # a real id replaces a "title|year" key
                found[obs.item_id] = found.pop(have.item_id)
                have.item_id = obs.item_id
                by_title[key] = obs.item_id

        files = {p.name.lower(): p for p in transport.files()}
        for page, text in transport.pages():
            captured = CAPTURED.search(text)
            where = {"page": page, "captured": captured.group(1) if captured else None,
                     "url": captured.group(2) if captured else None}
            try:
                seen = self._page(text, where, files)
            except Exception as error:                       # one unreadable page never stops the scan
                problems.append(f"{page}: could not be read: {error!r}")
                continue
            if not seen:
                problems.append(f"{page}: no Act found on this page (layout changed, or not an India Code page?)")
            for obs in seen:
                merge(obs)
        return list(found.values()), problems

    def _page(self, text, where, files):
        links = {title_key(m["title"]): (m["uuid"], SITE + m["href"]) for m in LINK.finditer(text)}
        body = LINK.sub("", text)
        out = []
        if "Item Metadata" in body or "Act Year" in body:
            out.append(self._item(body, where, files))
        elif "Submission Date:" in body:
            out += self._updated(body, where, links)
        else:
            for m in LIST_ROW.finditer(body):
                title = tidy(m["title"])
                uuid, url = links.get(title_key(title), (None, None))
                out.append(Observation(self.name, uuid or f"{title_key(title)}|{year_in(title)}", "act", title, m["num"],
                                       year_in(title), enacted=m["date"], url=url,
                                       evidence={"pages": [{**where, "read": " ".join(m.group(0).split())}]}))
        return out

    def _updated(self, body, where, links):
        out = []
        parts = SUBMITTED.split(body)
        for before, after in zip(parts, parts[1:]):
            title_match = TITLE_AT_END.search(DATE_WORDS.sub("", before, count=1).strip())
            date = DATE_WORDS.match(after)
            if not title_match or not date:
                continue                                     # the first entry cut off by the capture, page furniture
            title = tidy(title_match["title"])
            if len(title) > 300:
                continue
            uuid, url = links.get(title_key(title), (None, None))
            out.append(Observation(self.name, uuid or f"{title_key(title)}|{year_in(title)}", "act", title,
                                   year=year_in(title), updated=date["date"], url=url,
                                   evidence={"pages": [{**where, "read": f"{title} Submission Date: {date['date']}"}]}))
        return out

    def _item(self, body, where, files):
        values = {k: (rx.search(body).group(1).strip() if rx.search(body) else None) for k, rx in ITEM_FIELDS.items()}
        title = tidy(values["title"] or "")
        pdf = PDF.search(body)
        uuid = ITEM_URL.search(where.get("url") or "")
        obs = Observation(self.name, uuid.group(1) if uuid else f"{title_key(title)}|{values['year']}", "act", title or None,
                          values["act_number"], int(values["year"]) if values["year"] else year_in(title),
                          enacted=values["enacted"], published=values["published"],
                          url=f"{SITE}/items/{uuid.group(1)}" if uuid else where.get("url"),
                          file_name=pdf["name"] if pdf else None, file_size=pdf["size"] if pdf else None,
                          evidence={"pages": [{**where, "read": "item page"}],
                                    "ministry": values["ministry"], "department": values["department"]})
        if obs.file_name and obs.file_name.lower() in files:  # the person also downloaded the official PDF
            obs.sha256 = sha256_of(files[obs.file_name.lower()])
        return obs
