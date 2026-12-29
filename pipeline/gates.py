#!/usr/bin/env python3
"""ZondoWatch SA gates. Standard library only. Every gate fails closed.

Gates:
  privacy      case-insensitive, Unicode-normalised, zero-width and tag stripped
  labels       findings are not convictions; every named person carries one status label
  internal     no internal wording, role names or box paths on public surfaces
  sources      every row has an https primary source and a date; paused news domains blocked
  numbers      every Rand figure in data appears in a pinned source snapshot
  quotes       every quoted string attributed to a source matches a pinned snapshot
  reviews      court-review results are not shown as settled unless verified
  draft        draft guards, shared header and footer on every page
  privacy_section  shared privacy block matches the pinned hash, byte for byte, once, under the heading
  counter      one visitor-counter pixel per page with its own path; counter host allowed in img-src
"""
import csv
import hashlib
import html
from html.parser import HTMLParser
import json
import re
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"

ALLOWED_LABELS = {
    "Commission finding", "Referred", "Charged (alleged)", "On trial", "Convicted",
    "Convicted on plea (s 105A)", "Acquitted", "Withdrawn", "Struck off the roll",
    "Civil recovery", "Civil settlement", "Restraint order", "Supplier restriction",
    "Review applicant", "Review pending", "Review dismissed", "Set aside on review",
}
STAGE_VALUES = {
    "", "charged (alleged)", "convicted", "acquitted", "withdrawn", "struck off the roll", "referred",
}
BLOCKED_DOMAINS = (
    "news24.com", "timeslive.co.za", "sundaytimes.timeslive.co.za", "businesslive.co.za",
    "sowetanlive.co.za", "iol.co.za", "citizen.co.za", "netwerk24.com", "moneyweb.co.za",
    "biznews.com", "rapport.co.za",
)
def _decode(h):
    return bytes.fromhex(h).decode("utf-8")


# Blocked wording, stored encoded so the list itself does not spell the blocked phrases.
_INTERNAL_ENCODED = [
    "5c62504d206465636973696f6e5c62",
    "5c624341425c62",
    "5c6243414220474f5c62",
    "5c626f776e6572206f766572726964655c62",
    "5c626f776e6572206465636973696f6e5c62",
    "5c625246432d5b412d5a5d",
    "5c627065722043617675735c62",
    "5c6272656c617965642062795c62",
    "5c624c6177736f6e5c62",
    "5c6243617675735c62",
    "5c62436f726e65726d616e5c62",
    "5c625a6f6e646f576174636820534120626f745c62",
    "2f776f726b73706163652f",
    "2f686f6d652f626f782f",
    "2f637572736f722f",
    "5c627665726966795f7072696d6172795c62",
    "5c6271756575656420666f725c62",
    "5c6257617665203120766572696669636174696f6e5c62",
    "5c62746f2062652076657269666965645c62",
    "5c626472616674696e67206e6f74655c62",
    "5c6272657669657765725c62",
]
INTERNAL_PATTERNS = [_decode(h) for h in _INTERNAL_ENCODED]
# Names of private accused and respondents that must not appear. Stored as salted hashes
# so the list itself does not publish the names.
PRIVATE_HASH_FILE = ROOT / "pipeline" / "private_terms.sha256"
SALT_FILE = ROOT / "pipeline" / "private_terms.salt"

PII_PATTERNS = [
    ("sa_id", re.compile(r"\b\d{13}\b")),
    ("phone", re.compile(r"(?:\+27|\b0)(?:\s?\d){9}\b")),
    ("email", re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.]+\b")),
    ("street", re.compile(r"\b\d{1,5}\s+[A-Z][a-z]+\s+(?:Street|St|Road|Rd|Avenue|Ave|Drive|Crescent)\b")),
]
CHILD_PATTERN = re.compile(r"\b(child|children|minor|school|learner|pupil)\b", re.I)
ALLOWED_EMAILS = {"privacy@grokforum.site"}


def normalise(text: str) -> str:
    text = html.unescape(text)
    text = unicodedata.normalize("NFKC", text)
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Cf")
    text = re.sub(r"<[^>]+>", "", text)
    return text


def visible_text(page: str) -> str:
    page = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", page)
    return normalise(page)


def _private_hashes():
    if not PRIVATE_HASH_FILE.exists() or not SALT_FILE.exists():
        raise RuntimeError("privacy term list missing")
    salt = SALT_FILE.read_text(encoding="utf-8").strip()
    hashes = {ln.strip() for ln in PRIVATE_HASH_FILE.read_text(encoding="utf-8").splitlines() if ln.strip()}
    return salt, hashes


def _term_hash(salt: str, term: str) -> str:
    return hashlib.sha256((salt + "|" + term.casefold()).encode("utf-8")).hexdigest()


def privacy_errors(text: str, where: str) -> list:
    errors = []
    norm = normalise(text)
    low = norm.casefold()
    salt, hashes = _private_hashes()
    words = re.findall(r"[^\W\d_]+(?:['-][^\W\d_]+)*", low)
    grams = set(words)
    for n in (2, 3):
        grams.update(" ".join(words[i:i + n]) for i in range(len(words) - n + 1))
    for g in grams:
        if _term_hash(salt, g) in hashes:
            errors.append(f"{where}: privacy: private name present")
            break
    for name, pat in PII_PATTERNS:
        for m in pat.finditer(norm):
            if name == "email" and m.group(0).lower() in ALLOWED_EMAILS:
                continue
            errors.append(f"{where}: privacy: {name} pattern")
            break
    if CHILD_PATTERN.search(norm):
        errors.append(f"{where}: privacy: child or school reference")
    return errors


def read_rows(path: Path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


DATA_FILES = ["recommendations_actions.csv", "reforms.csv", "cases.csv", "recoveries.csv", "reviews.csv"]


def source_file_privacy_errors(data_dir: Path) -> list:
    """Scan every source extract and any snapshot with the private-name blocklist. Fail closed."""
    data_dir = Path(data_dir)
    out = []

    def scan(text: str, where: str) -> list:
        errs = list(privacy_errors(text, where))
        # Also check words joined by underscores, digits or hyphens, case-insensitively.
        salt, hashes = _private_hashes()
        words = re.findall(r"[^\W\d_]+", normalise(text).casefold())
        for i, w in enumerate(words):
            for n in (1, 2, 3):
                if i + n <= len(words) and _term_hash(salt, " ".join(words[i:i + n])) in hashes:
                    msg = f"{where}: privacy: private name present"
                    if msg not in errs:
                        errs.append(msg)
                    return errs + internal_errors(text, where)
        return errs + internal_errors(text, where)

    try:
        salt, hashes = _private_hashes()
        if not salt or not hashes:
            return ["privacy: private-name list missing or empty"]
        manifest = json.loads((data_dir / "sources_manifest.json").read_text(encoding="utf-8"))
        snaps = manifest["snapshots"]
        if not isinstance(snaps, list) or not snaps:
            return ["sources_manifest.json: no source extracts listed"]
        if (data_dir / "snapshots").exists():
            out.append("snapshots/: raw source snapshots must not be kept with the published data")
        files = set()
        base = data_dir.resolve()
        for snap in snaps:
            rel = snap.get("text_file", "")
            parts = Path(rel).parts
            if not rel or Path(rel).is_absolute() or ".." in parts:
                out.append("sources_manifest.json: invalid source extract path")
                continue
            fp = data_dir / rel
            if parts[0] != "extracts":
                out.append(f"{rel}: source file is not a published extract")
            files.add(fp)
        for folder in ("snapshots", "extracts"):
            d = data_dir / folder
            if d.is_symlink():
                out.append(f"{folder}/: symbolic link not permitted")
            elif d.exists():
                for fp in sorted(d.rglob("*")):
                    if fp.is_symlink() or fp.is_file():
                        files.add(fp)
        for fp in sorted(files):
            rel = fp.relative_to(data_dir).as_posix()
            if fp.is_symlink():
                out.append(f"{rel}: symbolic link not permitted")
                continue
            if not fp.is_file() or base not in fp.resolve().parents:
                out.append(f"{rel}: privacy: source file missing or unreadable")
                continue
            try:
                text = fp.read_text(encoding="utf-8")
            except (OSError, UnicodeError):
                out.append(f"{rel}: privacy: source file missing or unreadable")
                continue
            out += scan(text, rel)
        mp = data_dir / "sources_manifest.json"
        out += scan(mp.read_text(encoding="utf-8"), "sources_manifest.json")
    except Exception:
        out.append("privacy: source files could not be checked")
    return out


def check_data(data_dir: Path = None) -> list:
    data_dir = Path(data_dir) if data_dir else DATA
    errors = []
    for name in DATA_FILES:
        p = data_dir / name
        if not p.exists():
            errors.append(f"{name}: missing data file")
            continue
        rows = read_rows(p)
        for i, row in enumerate(rows, 2):
            where = f"{name}:{i}"
            joined = " | ".join(v or "" for v in row.values())
            errors += privacy_errors(joined, where)
            errors += internal_errors(joined, where)
            errors += source_errors(row, where, name)
            errors += label_errors(row, where, name)
            errors += review_errors(row, where, name)
            errors += recovery_errors(row, where, name)
    errors += number_errors(data_dir)
    errors += source_file_privacy_errors(data_dir)
    return errors


def internal_errors(text: str, where: str) -> list:
    norm = normalise(text)
    out = []
    for idx, pat in enumerate(INTERNAL_PATTERNS, 1):
        if re.search(pat, norm, re.I if "decision" in pat or "note" in pat else 0):
            out.append(f"{where}: internal wording (W{idx:02d})")
    return out


def source_errors(row: dict, where: str, name: str) -> list:
    out = []
    url = (row.get("source_url") or "").strip()
    date = (row.get("source_date") or "").strip()
    gap_row = (row.get("verification") or "") == "not_found"
    if not url:
        if not gap_row:
            out.append(f"{where}: sources: missing source_url")
    elif not url.startswith("https://"):
        out.append(f"{where}: sources: source_url is not https")
    for u in re.findall(r"https?://[^\s;]+", " ".join(v or "" for v in row.values())):
        host = u.split("/")[2].lower()
        if any(host == d or host.endswith("." + d) for d in BLOCKED_DOMAINS):
            out.append(f"{where}: sources: news domain not permitted")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
        out.append(f"{where}: sources: missing or invalid source_date")
    eid = (row.get("soe_watch_entity_id") or "").strip()
    if eid:
        valid = set(json.loads((DATA / "entity_ids.json").read_text(encoding="utf-8"))["ids"])
        for e in eid.split(";"):
            if e.strip() and e.strip() not in valid:
                out.append(f"{where}: sources: invalid entity id")
    return out


PERSON_SPLIT = re.compile(r";\s*")


def label_errors(row: dict, where: str, name: str) -> list:
    out = []
    if name != "cases.csv":
        return out
    stage = (row.get("stage") or "").strip()
    if stage not in STAGE_VALUES:
        out.append(f"{where}: labels: unknown stage '{stage}'")
    people = (row.get("accused_public_roles") or "").strip()
    if people and ":" not in people and not people.lower().startswith(("no ", "accused not named")):
        out.append(f"{where}: labels: named person without a status label")
    if people:
        known = [a.lower() for a in ALLOWED_LABELS] + ["charges withdrawn", "re-enrolment pending", "deceased"]
        for sentence in re.split(r"\.\s+", people):
            s = sentence.strip()
            if not s or ":" not in s:
                continue
            if s.lower().startswith(("no ", "accused not named")):
                continue
            if not any(k in s.lower() for k in known):
                out.append(f"{where}: labels: named person without a recognised status label")
    detail = " ".join([row.get("stage_detail") or "", people])
    if stage == "charged (alleged)" and re.search(r"\b(convicted|guilty)\b", people, re.I):
        out.append(f"{where}: labels: charged person described as convicted or guilty")
    if stage in ("charged (alleged)", "struck off the roll", "withdrawn") and re.search(r"\bconvicted\b", row.get("stage_detail") or "", re.I):
        # allow only if the detail is about another matter; otherwise flag
        out.append(f"{where}: labels: conviction wording on a row that is not a conviction")
    if stage == "convicted" and not (row.get("source_url") and row.get("status_as_at")):
        out.append(f"{where}: labels: conviction without source or checked date")
    if not (row.get("status_as_at") or "").strip():
        out.append(f"{where}: labels: missing checked date")
    return out


def recovery_errors(row: dict, where: str, name: str) -> list:
    if name != "recoveries.csv":
        return []
    kind = (row.get("order_type") or "").lower()
    if re.search(r"\b(convicted|conviction|guilty)\b", kind):
        return [f"{where}: labels: civil recovery row labelled as a conviction"]
    return []


def review_errors(row: dict, where: str, name: str) -> list:
    out = []
    if name != "reviews.csv":
        return out
    status = (row.get("outcome_status") or "").strip()
    if status not in {"unverified", "pending_verification", "not_found", "verified"}:
        out.append(f"{where}: reviews: missing outcome_status")
    if status != "verified" and re.search(r"\b(dismissed|set aside|upheld|granted)\b", row.get("outcome") or "", re.I):
        if "not verified" not in (row.get("outcome") or "").lower() and "reported" not in (row.get("outcome") or "").lower():
            out.append(f"{where}: reviews: unverified outcome stated as settled")
    if re.search(r"\bkoko\b", " ".join(row.values()), re.I):
        out.append(f"{where}: reviews: review with no court record listed")
    return out


RAND = re.compile(r"R\s?\d[\d\s,.]*\d|\bR\s?\d")


def _norm_amount(s: str) -> str:
    return re.sub(r"\s+", "", s).rstrip(".,")


def number_errors(data_dir: Path) -> list:
    manifest_path = data_dir / "sources_manifest.json"
    if not manifest_path.exists():
        return ["sources_manifest.json: missing"]
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    corpus = []
    for snap in manifest["snapshots"]:
        p = data_dir / snap["text_file"]
        if not p.exists():
            return [f"{snap['text_file']}: source extract missing"]
        digest = hashlib.sha256(p.read_bytes()).hexdigest()
        if digest != snap["text_sha256"]:
            return [f"{snap['text_file']}: source extract hash mismatch"]
        corpus.append(re.sub(r"\s+", "", p.read_text(encoding="utf-8")))
    joined = "\n".join(corpus)
    out = []
    for name in DATA_FILES:
        p = data_dir / name
        if not p.exists():
            continue
        for i, row in enumerate(read_rows(p), 2):
            for field, val in row.items():
                if not val or field in ("notes",):
                    continue
                for m in RAND.finditer(val):
                    amt = _norm_amount(m.group(0))
                    if len(re.sub(r"\D", "", amt)) < 1:
                        continue
                    if amt.replace("R", "R", 1) not in joined and amt not in joined:
                        out.append(f"{name}:{i}: numbers: amount {amt} not found in pinned sources")
    return out


QUOTE = re.compile(r"\"([^\"]{12,})\"|“([^”]{12,})”")


def quote_errors(text: str, where: str, data_dir: Path = DATA) -> list:
    manifest = json.loads((data_dir / "sources_manifest.json").read_text(encoding="utf-8"))
    corpus = " ".join(
        re.sub(r"\s+", " ", (data_dir / s["text_file"]).read_text(encoding="utf-8")) for s in manifest["snapshots"]
    )
    corpus_n = normalise(corpus).replace("’", "'").replace("“", '"').replace("”", '"')
    out = []
    for m in QUOTE.finditer(normalise(text)):
        q = (m.group(1) or m.group(2)).replace("’", "'")
        if q not in corpus_n:
            out.append(f"{where}: quotes: quoted text not found in pinned sources")
    return out


DRAFT_BANNER = '<div class="draft" role="note"><p><strong>DRAFT.</strong> This site is an unfinished draft and is not published. It is not indexed. Every fact carries a source and a label.</p></div>'
DISCLAIMER_START = "<strong>Commission findings are not criminal convictions.</strong>"
FOOTER_LINES = [
    '<a href="https://watch.grokforum.site/" rel="noopener noreferrer">Part of the Watch network — watch.grokforum.site</a>',
    "<p>Software: AGPL-3.0. Data and text: CC BY-SA 4.0.</p>",
    "confirmed errors will be retracted.</p>",
]
SHARED_PRIVACY_FILE = ROOT / "pipeline" / "watch-privacy-shared.html"
PINNED_PRIVACY_SHA256 = "53ed3da8555d18ea0f6153fb1f8546fcf74399561517f2995045c2c502a0896b"
PRIVACY_HEADING = "<h1>Privacy notice</h1>\n"


def shared_privacy_bytes() -> bytes:
    """The committed shared block, only if it matches the pinned hash. Fails closed otherwise."""
    data = SHARED_PRIVACY_FILE.read_bytes()
    if hashlib.sha256(data).hexdigest() != PINNED_PRIVACY_SHA256:
        raise RuntimeError("shared privacy block does not match the pinned hash")
    return data


def _without_shared_block(page_bytes: bytes) -> bytes:
    """Remove the exact pinned shared block before content checks that the block itself would trip
    (it states the rule about children, and quotes the counter service's own policy)."""
    try:
        block = shared_privacy_bytes()
    except Exception:
        return page_bytes
    return page_bytes.replace(block, b"")


def privacy_section_errors(site: Path) -> list:
    out = []
    try:
        block = shared_privacy_bytes()
    except Exception as exc:
        return [f"privacy: {exc}"]
    page = site / "privacy" / "index.html"
    if not page.exists():
        return ["privacy/index.html: missing"]
    raw = page.read_bytes()
    if raw.count(block) != 1:
        out.append("privacy: shared section must appear byte for byte, once")
    heading = PRIVACY_HEADING.encode("utf-8")
    h = raw.find(heading)
    if h < 0 or raw[h + len(heading):h + len(heading) + len(block)] != block:
        out.append("privacy: shared section must sit directly under the privacy heading")
    i = raw.find(block)
    k = raw.find(b'<section id="about-this-site">')
    if k < 0:
        out.append("privacy: about-this-site section missing")
    elif i >= 0 and k < i + len(block):
        out.append("privacy: about-this-site section must follow the shared section")
    if k < 0 or b'href="/method/"' not in raw[k:]:
        out.append("privacy: about-this-site section must link the methodology")
    if b"PLACEHOLDER" in raw:
        out.append("privacy: placeholder text still present")
    for other in sorted(site.rglob("*.html")):
        if other != page and block in other.read_bytes():
            out.append(f"{other.relative_to(site).as_posix()}: privacy: shared section must appear only on /privacy/")
    return out


COUNTER_HOST = "https://grokforum.goatcounter.com"


def page_counter_path(rel: str) -> str:
    if rel == "index.html":
        return "/zondowatch/"
    if rel.endswith("/index.html"):
        return "/zondowatch/" + rel[: -len("index.html")]
    if rel == "404.html":
        return "/zondowatch/404/"
    return "/zondowatch/" + rel


class _CSPParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.policies = []

    def handle_starttag(self, tag, attrs):
        if tag.lower() == "meta":
            a = {k.lower(): (v or "") for k, v in attrs}
            if a.get("http-equiv", "").strip().lower() == "content-security-policy":
                self.policies.append(a.get("content", ""))


def _csp_policies(t: str) -> list:
    parser = _CSPParser()
    parser.feed(t)
    parser.close()
    return parser.policies


def counter_errors(site: Path) -> list:
    out = []
    for p in sorted(site.rglob("*.html")):
        rel = p.relative_to(site).as_posix()
        t = p.read_text(encoding="utf-8")
        want = f'<img src="{COUNTER_HOST}/count?p={page_counter_path(rel)}" alt="" width="1" height="1">'
        if t.count(want) != 1 or t.count("/count?p=") != 1:
            out.append(f"{rel}: counter: expected exactly one pixel for this page")
        if "goatcounter.com/counter/" in t or "<script" in t.lower():
            out.append(f"{rel}: counter: badge or script not permitted")
        m = re.search(r'Content-Security-Policy" content="([^"]*)"', t)
        csp = m.group(1) if m else ""
        policies = _csp_policies(t)
        img = [d for d in csp.split(";") if d.strip() and d.strip().split()[0].lower() == "img-src"]
        if not img or COUNTER_HOST not in img[0].split():
            out.append(f"{rel}: counter: img-src does not allow the counter host")
        allowed_images = {"'self'", COUNTER_HOST}
        if len(policies) != 1:
            out.append(f"{rel}: counter: expected exactly one Content Security Policy")
        for policy in policies or [csp]:
            directives = [d.strip().split() for d in policy.split(";") if d.strip()]
            images = [d for d in directives if d[0].lower() == "img-src"]
            defaults = [d for d in directives if d[0].lower() == "default-src"]
            if len(images) != 1 or set(images[0][1:]) - allowed_images:
                out.append(f"{rel}: counter: img-src allows a source that is not permitted")
            if len(defaults) != 1 or defaults[0][1:] != ["'none'"]:
                out.append(f"{rel}: counter: default-src must be 'none'")
    return out



def shell_file_errors(site: Path) -> list:
    out = []
    if not (site / "404.html").exists():
        out.append("site: custom 404.html missing")
    sm = site / "sitemap.xml"
    if not sm.exists():
        out.append("site: sitemap.xml missing")
    else:
        s = sm.read_text(encoding="utf-8")
        if "404" in s or "changes" in s or "/data/" in s:
            out.append("sitemap.xml: lists 404, changes or raw data")
    ll = site / "llms.txt"
    if not ll.exists() or "Status: DRAFT" not in ll.read_text(encoding="utf-8"):
        out.append("site: llms.txt missing or does not state the draft status")
    for p in sorted(site.rglob("*.html")):
        rel = p.relative_to(site).as_posix()
        for tag in re.findall(r"<a\b[^>]*>", p.read_text(encoding="utf-8")):
            if 'target="_blank"' in tag and not ("noopener" in tag and "noreferrer" in tag):
                out.append(f"{rel}: new-tab link without rel noopener noreferrer")
    return out


def check_site(site: Path) -> list:
    out = []
    pages = sorted(site.rglob("*.html"))
    if not pages:
        return ["site: no pages"]
    for p in pages:
        rel = p.relative_to(site).as_posix()
        t = p.read_text(encoding="utf-8")
        head = t.split("<body", 1)[0]
        if not re.search(r'<meta name="robots" content="noindex, nofollow">', head):
            out.append(f"{rel}: draft: noindex missing")
        if DRAFT_BANNER not in t:
            out.append(f"{rel}: draft: DRAFT banner missing")
        if '<a class="skip" href="#main">Skip to content</a>' not in t:
            out.append(f"{rel}: draft: skip link missing")
        for line in FOOTER_LINES:
            if line not in t:
                out.append(f"{rel}: draft: footer line missing")
        if DISCLAIMER_START not in t:
            out.append(f"{rel}: labels: findings-are-not-convictions notice missing")
        checked = _without_shared_block(p.read_bytes()).decode("utf-8")
        text = visible_text(checked)
        out += privacy_errors(checked, rel)
        out += internal_errors(text, rel)
        out += quote_errors(text, rel)
    robots = site / "robots.txt"
    if not robots.exists() or "User-agent: *" not in robots.read_text() or "Disallow: /" not in robots.read_text():
        out.append("robots.txt: missing or not Disallow: /")
    if (site / "changes").exists():
        out.append("site: changes/ must not be in the site build")
    if (site / "README.md").exists():
        out.append("site: README.md must not be in the site build")
    out += privacy_section_errors(site)
    out += counter_errors(site)
    out += shell_file_errors(site)
    return out


def check_fetch(status: int, body: bytes, content_type: str = "") -> list:
    """Fail-closed fetch check. Returns errors; any error means no publish."""
    if status != 200:
        return [f"fetch: HTTP {status}"]
    if not body:
        return ["fetch: empty body"]
    if "pdf" in content_type.lower() and not body.startswith(b"%PDF"):
        return ["fetch: malformed PDF"]
    return []


if __name__ == "__main__":
    import sys
    errs = check_data()
    site = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "build" / "site"
    if site.exists():
        errs += check_site(site)
    for e in errs:
        print(e)
    print(f"{len(errs)} error(s)")
    sys.exit(1 if errs else 0)
