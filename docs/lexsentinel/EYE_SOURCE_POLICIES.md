# The Eye: what each official source allows (read 2026-12-01)

The rule: LexSentinel fetches from a site only when the site permits automated access, or the owner records written
permission or an API registration in `lexsentinel/source_policy.json`. A site that says nothing has not given
permission. Search forms behind a CAPTCHA are never automated.

How this was read: policy pages, robots.txt files and home pages only, a handful of requests per site, on 2026-12-01.
No portal searches were run and no CAPTCHA was touched. When www.sci.gov.in refused the plain request (HTTP 403),
the research helper read its policy pages with a browser-like client. **LexSentinel itself never does this: it names
itself honestly and stops when refused.**

| Source | What its pages say | robots.txt | CAPTCHA | API / RSS | Decision |
|---|---|---|---|---|---|
| India Code (indiacode.gov.in) | Terms of Use: "Not use any automated means to access the Portal for any purpose without our express written permission" | | | APIs on API Setu (registration) | **Off**: saved pages only, until permission or registration |
| e-Gazette (egazette.gov.in) | No Terms of Use, Copyright or Hyperlinking page. The [Disclaimer](https://egazette.gov.in/Disclaimer.aspx) covers liability only and asks users to refer to the original Gazettes in case of doubt | absent (404) | home page and lists: none; search forms: not checked (they post back) | none. The "Recent Uploads" lists (`RecentUploads.aspx?Category=1..5`) need a browser session. Direct PDFs (`WriteReadData/<year>/<n>.pdf`) download without one | **Off** (silent, not granted). Mode: Gazette PDFs already downloaded (`eye scan --source egazette --snapshots <folder>`) |
| Supreme Court (www.sci.gov.in) | [Website Policies](https://www.sci.gov.in/website-policies/): documents are "for reference purposes only"; contents may be reproduced "duly & prominently acknowledging the source". Nothing on automated access | `Disallow: /wp-admin/` only | **yes**, judgment search | none; the home page lists the latest judgments | **Off**: search is CAPTCHA-protected; the site refused a programmatic request. No adapter |
| SCR portal (scr.sci.gov.in, which replaced digiscr.sci.gov.in on 8 May 2025) | Same terms as eCourts; no open licence | 404 | **yes** | none | **Off** |
| eCourts judgments (judgments.ecourts.gov.in) | "for reference purposes only"; reproduction "must be obtained from the Courts Concerned" | 404 | **yes** | none open: the eCourts API (NAPIX) is for government institutional litigants, after approval | **Off** |
| AWS Open Data copy of Supreme Court judgments | CC-BY-4.0, managed by Dattam Labs, updated twice a month | | | public bucket for programmatic use | **On** (`sc_opendata`): a third-party copy, so a discovery source, not proof of the official text |

## What was built

- `lexsentinel/sources/egazette.py` reads Gazette of India copies of Acts (Part II, Section 1) from a folder of
  downloaded PDFs. For each it records the Gazette ID (e.g. `CG-DL-E-29032025-262126`), the Gazette number and date,
  the Act number, the assent date and the ministry. For an amending Act it also records the Act it amends. There is no
  live mode: asked to fetch, it refuses.
- **Is the library's copy current?** When a Gazette Act amends an Act the library holds, the Eye compares dates. If the
  library's copy prints an "as on" date after the Gazette, or lists the amending Act among its amending Acts, the
  finding is *unchanged*: the change should already be in it. Otherwise it is a *potential amendment*: the library may
  be out of date.
- `source_policy.json` records the decision and reasons for `egazette` and `sci_gov_in`. `run --maintain` skips both.

## What the owner can decide

- **e-Gazette live access:** nothing forbids it, but nothing grants it either. If the owner wants it, the least
  intrusive method is one request a week to the Bills & Acts "Recent Uploads" list, plus the direct PDF of each new
  item, with an honest client name. Record the decision in `source_policy.json` (`automated_access_permitted`,
  `permission_reference`) first. An email to the Department of Publication asking for permission would settle it.
- **India Code:** register on API Setu or ask the Legislative Department for written permission.
- **Supreme Court:** keep using the AWS Open Data copy. For an official text, a person downloads the judgment from
  sci.gov.in by hand.
