#!/usr/bin/env python3
"""Build the ZondoWatch SA draft site from data/*.csv.

Usage: python3 pipeline/build_site.py [output_dir]   (default: build/site)
Standard library only. Static HTML and CSS, no scripts. Fails closed: if any gate
fails, the output directory is removed and the exit code is 1.
"""
import csv
import hashlib
import html
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gates  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
SITE_NAME = "ZondoWatch SA"

DRAFT = gates.DRAFT_BANNER
NAV = [("/", "Home"), ("/method/", "Method"), ("/privacy/", "Privacy"),
       ("/recommendations/", "Recommendations"), ("/reforms/", "Reforms"), ("/cases/", "Cases"),
       ("/recoveries/", "Recoveries"), ("/reviews/", "Reviews"), ("/corrections/", "Corrections")]
DISCLAIMER = ('<div class="notice" role="note"><p><strong>Commission findings are not criminal convictions.</strong> '
              'The Judicial Commission of Inquiry into Allegations of State Capture was a commission of inquiry, not a court. '
              'Its findings and recommendations do not bind the President or any court, and they can be taken on review in the High Court. '
              'A person who has been charged with an offence is presumed innocent until proved guilty in a court. '
              'Each entry shows its status, the date that status was checked, and a link to the official source.</p></div>')
FOOTER = (
    '<footer><p>Status labels: Commission finding, Referred, Charged (alleged), On trial, Convicted, Convicted on plea (s 105A), '
    'Acquitted, Withdrawn, Struck off the roll. Civil recoveries, settlements and restraint orders are not criminal convictions '
    '(<a href="/method/">Method</a>). <a href="/privacy/">Privacy notice</a>.</p>\n'
    '<p><a href="https://watch.grokforum.site/" rel="noopener noreferrer">Part of the Watch network — watch.grokforum.site</a></p>\n'
    '<p>Software: AGPL-3.0. Data and text: CC BY-SA 4.0.</p>\n'
    '<p><abbr title="Errors and omissions excepted">E&amp;OE</abbr>. Findings are subject to the source data. Our methodology is '
    'published on the <a href="/method/">Method</a> page. Report errors to <a href="mailto:privacy@grokforum.site">privacy@grokforum.site</a>; '
    'confirmed errors will be retracted.</p></footer>'
)
CSS = """body{font-family:system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;line-height:1.5;margin:0;color:#1b1b1b;background:#fff}
.skip{position:absolute;left:-9999px}
.skip:focus{position:static}
.draft{background:#fff4d6;border-bottom:2px solid #c98a00;padding:.5rem 1rem}
.notice{border:1px solid #888;padding:.5rem 1rem;margin:1rem 0}
header,main,footer{max-width:72rem;margin:0 auto;padding:0 1rem}
.brand{font-weight:700;font-size:1.2rem}
nav ul{list-style:none;padding:0;display:flex;gap:1rem;flex-wrap:wrap}
table{border-collapse:collapse;width:100%;margin:1rem 0;font-size:.92rem}
th,td{border:1px solid #ccc;padding:.35rem .5rem;text-align:left;vertical-align:top}
th{background:#f3f3f3}
footer{border-top:1px solid #ccc;margin-top:2rem;padding-top:1rem;font-size:.9rem}
"""


def e(v):
    return html.escape(str(v or ""), quote=True)


def rows(name):
    with open(DATA / name, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def src(url, date):
    if not url:
        return "No primary source found"
    links = [u.strip() for u in url.split(";") if u.strip()]
    return " ".join(f'<a href="{e(u)}" rel="noopener noreferrer">Source{"" if len(links) == 1 else " " + str(i + 1)}</a>'
                    for i, u in enumerate(links)) + f" ({e(date)})"


def table(headers, body_rows):
    h = "".join(f'<th scope="col">{e(x)}</th>' for x in headers)
    b = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in body_rows)
    return f"<table><thead><tr>{h}</tr></thead><tbody>{b}</tbody></table>"


def page(path, title, body):
    nav = "".join(f'<li><a href="{h}"{" aria-current=\"page\"" if h == path else ""}>{e(t)}</a></li>' for h, t in NAV)
    return f"""<!doctype html>
<html lang="en-ZA">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'self'; img-src 'self' https://grokforum.goatcounter.com; base-uri 'none'; form-action 'none'">
<meta name="referrer" content="no-referrer">
<link rel="stylesheet" href="/assets/site.css">
<title>DRAFT · {e(title)} · {SITE_NAME}</title>
</head>
<body>
<a class="skip" href="#main">Skip to content</a>
{DRAFT}
<header><p class="brand"><a href="/">{SITE_NAME}</a></p>
<nav aria-label="Site"><ul>{nav}</ul></nav></header>
<main id="main">
{DISCLAIMER}
{body}
</main>
{FOOTER}
{pixel(path)}
</body>
</html>
"""


def pixel(path):
    return f'<img src="https://grokforum.goatcounter.com/count?p=/zondowatch{path}" alt="" width="1" height="1">'


def build(out: Path) -> int:
    if out.exists():
        shutil.rmtree(out)
    rec = rows("recommendations_actions.csv")
    reforms = rows("reforms.csv")
    cases = rows("cases.csv")
    recov = rows("recoveries.csv")
    reviews = rows("reviews.csv")
    actions = [r for r in rec if r["item_type"] == "presidential_response_action"]

    home = f"""<h1>{SITE_NAME}</h1>
<p>A draft record of what happened after the State Capture Commission: the President's response and its 60 actions, legislative reforms, criminal matters, asset recoveries, and court reviews of the Commission's findings.</p>
<ul>
<li><a href="/recommendations/">Recommendations and actions</a>: {len(actions)} actions in the President's Response Plan.</li>
<li><a href="/reforms/">Reforms</a>: {sum(1 for r in reforms if r['item_type'] == 'legislative_reform')} legislative items listed in Annexure B of the July 2025 progress report, plus one additional measure.</li>
<li><a href="/cases/">Cases</a>: {len(cases)} entries on criminal matters.</li>
<li><a href="/recoveries/">Recoveries</a>: {len(recov)} entries on recoveries, settlements and restraint orders.</li>
<li><a href="/reviews/">Reviews</a>: {len(reviews)} entries on court reviews of the report.</li>
</ul>
<p>Latest aggregate status: 57% of the 60 actions completed or substantially completed, 18% on track, and 25% delayed or requiring further action (SAnews, 9 December 2026). Recoveries linked to state capture: R17.2 billion, including R3.505 billion by the SIU, R8.290 billion by the Asset Forfeiture Unit and R5.400 billion by SARS (SAnews, 9 December 2026).</p>
"""
    rec_body = "<h1>Recommendations and actions</h1><p>Status is the category given in Annexure A of the Presidency progress report, as at 31 March 2025, unless a later development is shown.</p>" + table(
        ["Item", "Title", "Status", "As at", "Later development", "Source"],
        [[e(r["row_id"]), e(r["title"]), e(r["status_as_stated"]), e(r["status_as_at"]),
          e(r["later_development"]) + (" " + src(r["later_development_source_url"], r["later_development_as_at"]) if r["later_development_source_url"] else ""),
          src(r["source_url"], r["source_date"])] for r in rec])
    ref_body = "<h1>Reforms</h1><p>Annexure B of the Presidency progress report (May 2025) lists 17 numbered legislative items and one additional measure.</p>" + table(
        ["No.", "Legislation", "Status", "As at", "Later development", "Source"],
        [[e(r["item_number"]), e(r["title"]), e(r["status_as_stated"]), e(r["status_as_at"]),
          e(r["later_development"]) + (" " + src(r["later_development_source_url"], r["later_development_as_at"]) if r["later_development_source_url"] else ""),
          src(r["source_url"], r["source_date"])] for r in reforms])
    case_body = "<h1>Cases</h1><p>Criminal matters. A person who is charged is presumed innocent until proved guilty.</p>" + table(
        ["Matter", "Case reference", "People named, with status", "Other accused", "Stage", "Detail", "Court", "Next date as stated", "Checked", "Source"],
        [[e(r["matter"]), e(r["case_ref"]), e(r["accused_public_roles"]), e(r["other_accused"]), e(r["stage"]),
          e(r["stage_detail"]), e(r["court"]), e(r["next_date_as_stated"]), e(r["status_as_at"]), src(r["source_url"], r["source_date"])] for r in cases])
    recov_body = "<h1>Recoveries</h1><p>Civil recoveries, settlements, restraint and preservation orders. These are not criminal convictions. Amounts are shown as printed in the source.</p>" + table(
        ["Body", "Matter", "Type", "Recovered, as stated", "Restraint or preservation, as stated", "Period", "Source"],
        [[e(r["body"]), e(r["matter"]), e(r["order_type"]), e(r["amount_recovered_as_stated"]), e(r["restraint_or_preservation_as_stated"]),
          e(r["period_or_as_at"]), src(r["source_url"], r["source_date"])] for r in recov])
    rev_body = "<h1>Reviews of the Commission report</h1><p>Outcomes are shown only as far as they have been checked against the court record. An unverified outcome is not a ruling.</p>" + table(
        ["Matter", "Applicant", "Court", "Case number", "Judgment date", "Outcome", "Outcome status", "Source"],
        [[e(r["matter"]), e(r["applicant_as_recorded"]), e(r["court"]), e(r["case_number"]), e(r["judgment_date"]),
          e(r["outcome"]), e(r["outcome_status"]), src(r["source_url"], r["source_date"])] for r in reviews])
    method = """<h1>Method</h1>
<p>Every entry links to a primary source, such as the President's Response, a Presidency progress report, an official statement, a court record or a document tabled in Parliament. Media reports are used only to find a primary document. If a figure is not found in a primary source, it is left blank.</p>
<h2>Status labels</h2>
<p>Commission findings are findings of an investigative inquiry, not criminal convictions. Criminal matters use the labels Referred, Charged (alleged), On trial, Convicted, Convicted on plea (s 105A), Acquitted, Withdrawn and Struck off the roll. Civil recoveries, settlements, restraint orders and supplier restrictions are shown separately and are not criminal convictions.</p>
<h2>Reviews</h2>
<p>Where a court review of a finding has not been checked against the judgment, the outcome is marked unverified.</p>
<h2>Changes</h2>
<p>Routine updates from approved sources are published by the checked build only when every check passes. Changes to tools, checks, page design or method are made separately and reviewed before use.</p>
"""
    shared = gates.shared_privacy_bytes().decode("utf-8")
    privacy = f"""<h1>Privacy notice</h1>
{shared}<section id="about-this-site">
<h2>About this site</h2>

<h3>What this site is</h3>
<p>ZondoWatch SA is a draft record of what happened after the Judicial Commission of Inquiry into Allegations of State Capture: the President's response and its actions, legislative reforms, criminal matters, asset recoveries, and court reviews of the Commission's findings. Commission findings are not criminal convictions. Our methodology is published on the <a href="/method/">Method</a> page.</p>

<h3>Sources</h3>
<ul>
<li>The reports of the Commission.</li>
<li>The President's Response to the Commission's recommendations (October 2022) and the Presidency's progress reports on its implementation.</li>
<li>Official statements of the National Prosecuting Authority and its Investigating Directorate.</li>
<li>Annual reports, presentations and statements of the Special Investigating Unit and the Asset Forfeiture Unit.</li>
<li>Records of Parliament and documents tabled in Parliament.</li>
<li>Court judgments and records.</li>
</ul>
<p>Media reports are used only to find a primary document, and are not cited as a source.</p>

<h3>What this site publishes and holds</h3>
<p>Tables of actions, reforms, matters, recoveries and court reviews, each with a status label, the date the status was checked, and a link to the official source. The same records are available as downloadable CSV files. Amounts are shown as printed in the source.</p>

<h3>Names and masking on this site</h3>
<ul>
<li>The shared privacy rules above apply.</li>
<li>The site names politicians, public officials and executives of public entities in their public roles, companies already named in public court or commission records, and people convicted by a court.</li>
<li>Private people who are accused are not named. Entries give counts or descriptions instead.</li>
<li>No identity numbers, addresses, phone numbers or personal email addresses are published.</li>
</ul>

<h3>Scores, ratings and replies</h3>
<p>This site does not publish scores or ratings.</p>

<h3>Visitor counter on this site</h3>
<p>This site uses the GoatCounter visitor counter on every page. No view count is shown on the pages.</p>

<h3>How long information stays</h3>
<p>Each build replaces the published pages. Earlier versions stay in the site's public repository history. E-mail sent to <a href="mailto:privacy@grokforum.site">privacy@grokforum.site</a> is kept in that mailbox while the request is handled.</p>

<h3>Corrections on this site</h3>
<p>If you are named on this site, or represent a person or organisation named here, you may ask for a correction or removal, or send a reply. Please include the page link and, if you rely on one, a copy or link to the official record. If a correction is justified, we will correct or remove the entry. See <a href="/corrections/">Corrections</a>. Write to <a href="mailto:privacy@grokforum.site">privacy@grokforum.site</a>.</p>
</section>
"""
    not_found = """<h1>Page not found</h1>
<p>There is no page at this address. Go to the <a href="/">home page</a>, or see the <a href="/method/">Method</a> page.</p>
"""
    corrections = """<h1>Corrections</h1>
<p>If you are named on this site, or represent a person or organisation named here, you may ask for a correction or send a reply by writing to <a href="mailto:privacy@grokforum.site">privacy@grokforum.site</a>. Please include the page link and, if you rely on one, a copy or link to the court order, acquittal, withdrawal notice or other official record. If a correction is justified, we will correct or remove the entry and tell you what we changed and why. If you ask, we will publish your reply alongside the entry.</p>
"""
    pages = {
        "index.html": page("/", "Home", home),
        "recommendations/index.html": page("/recommendations/", "Recommendations", rec_body),
        "reforms/index.html": page("/reforms/", "Reforms", ref_body),
        "cases/index.html": page("/cases/", "Cases", case_body),
        "recoveries/index.html": page("/recoveries/", "Recoveries", recov_body),
        "reviews/index.html": page("/reviews/", "Reviews", rev_body),
        "method/index.html": page("/method/", "Method", method),
        "privacy/index.html": page("/privacy/", "Privacy", privacy),
        "corrections/index.html": page("/corrections/", "Corrections", corrections),
        "404.html": page("/404/", "Page not found", not_found),
    }
    for rel, content in pages.items():
        fp = out / rel
        fp.parent.mkdir(parents=True, exist_ok=True)
        fp.write_text(content, encoding="utf-8")
    (out / "assets").mkdir(parents=True, exist_ok=True)
    (out / "assets" / "site.css").write_text(CSS, encoding="utf-8")
    (out / "robots.txt").write_text("User-agent: *\nDisallow: /\n", encoding="utf-8")
    manifest = {
        "schema": "zondowatch.manifest/v1", "name": SITE_NAME, "status": "DRAFT", "indexable": False,
        "data_as_of": "2026-12-29", "methodology_url": "/method/", "privacy_url": "/privacy/",
        "licence_code": "AGPL-3.0", "licence_data": "CC BY-SA 4.0", "contact": "privacy@grokforum.site",
        "pages": ["/", "/recommendations/", "/reforms/", "/cases/", "/recoveries/", "/reviews/", "/method/", "/privacy/", "/corrections/"],
    }
    manifest["site_id"] = "zondowatch"
    manifest["inputs"] = [
        {"path": "data/" + name, "sha256": hashlib.sha256((DATA / name).read_bytes()).hexdigest()}
        for name in ["recommendations_actions.csv", "reforms.csv", "cases.csv", "recoveries.csv", "reviews.csv"]
    ]
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    base = "https://zondowatch.grokforum.site"
    listed = [path for path in ["/", "/recommendations/", "/reforms/", "/cases/", "/recoveries/", "/reviews/", "/method/", "/privacy/", "/corrections/"]]
    sitemap = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for path in listed:
        sitemap += ["  <url>", f"    <loc>{base}{path}</loc>", "    <lastmod>2026-12-29</lastmod>", "  </url>"]
    sitemap.append("</urlset>")
    (out / "sitemap.xml").write_text("\n".join(sitemap) + "\n", encoding="utf-8")
    llms = f"""# {SITE_NAME}

> Draft record of what happened after the Judicial Commission of Inquiry into Allegations of State Capture: the President's response and its actions, legislative reforms, criminal matters, asset recoveries, and court reviews of the Commission's findings. Commission findings are not criminal convictions.

- Status: DRAFT (not indexed; robots.txt Disallow: /; noindex, nofollow)
- Licence: Software: AGPL-3.0. Data and text: CC BY-SA 4.0. Official and third-party source material remains under its own terms.
- Static HTML with no scripts. Findings are subject to the source data (E&OE).
- Data as of: 2026-12-29
- Contact: privacy@grokforum.site

## Pages

- Home: {base}/
- Recommendations and actions: {base}/recommendations/
- Reforms: {base}/reforms/
- Cases: {base}/cases/
- Recoveries: {base}/recoveries/
- Reviews: {base}/reviews/
- Method: {base}/method/
- Privacy: {base}/privacy/
- Corrections: {base}/corrections/
- Sitemap: {base}/sitemap.xml
"""
    (out / "llms.txt").write_text(llms, encoding="utf-8")
    for name in ["recommendations_actions.csv", "reforms.csv", "cases.csv", "recoveries.csv", "reviews.csv"]:
        (out / "data").mkdir(exist_ok=True)
        shutil.copyfile(DATA / name, out / "data" / name)
    errors = gates.check_data(DATA) + gates.check_site(out)
    if errors:
        shutil.rmtree(out)
        print("\n".join(errors))
        raise SystemExit("gates failed; output removed")
    return len(pages)


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "build" / "site"
    n = build(target)
    print(f"built {n} pages")
