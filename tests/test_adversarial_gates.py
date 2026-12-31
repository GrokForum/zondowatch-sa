"""Adversarial gate tests ADV-01 to ADV-19, plus build and draft-guard tests."""
import csv
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))
import gates  # noqa: E402
import classify_change  # noqa: E402
import build_site  # noqa: E402

DATA = ROOT / "data"


@pytest.fixture
def work(tmp_path):
    d = tmp_path / "data"
    shutil.copytree(DATA, d)
    return d


def edit(path, row_id, field, value, key="row_id"):
    rows = list(csv.DictReader(open(path, newline="", encoding="utf-8")))
    hit = False
    for r in rows:
        if r[key] == row_id:
            r[field] = value
            hit = True
    assert hit, row_id
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


@pytest.fixture(autouse=True)
def synthetic_private_terms(tmp_path_factory, monkeypatch):
    """Add a synthetic term to a temporary copy of the hashed list; tests never need a real private name."""
    d = tmp_path_factory.mktemp("private-terms")
    salt, hashes = gates._private_hashes()
    hashes = set(hashes)
    hashes.add(gates._term_hash(salt, "zqvornos"))
    hf = d / "terms.sha256"
    hf.write_text("\n".join(sorted(hashes)) + "\n", encoding="utf-8")
    monkeypatch.setattr(gates, "PRIVATE_HASH_FILE", hf)


def private_term():
    return "zqvornos"


def test_baseline_data_passes(work):
    assert gates.check_data(work) == []


def test_baseline_build_passes(tmp_path):
    out = tmp_path / "site"
    assert build_site.build(out) == 10
    assert gates.check_site(out) == []


# ADV-01 privacy, case-insensitive
def test_adv_01_lowercase_private_name(work):
    edit(work / "cases.csv", "REF-08", "other_accused", "accused includes " + private_term())
    assert any("privacy" in e for e in gates.check_data(work))


# ADV-02 privacy, unicode and tag obfuscation
def test_adv_02_zero_width_and_tags(work):
    t = private_term()
    edit(work / "cases.csv", "REF-08", "other_accused", "accused " + t[:3] + "\u200b" + t[3:])
    assert any("privacy" in e for e in gates.check_data(work))
    edit(work / "cases.csv", "REF-08", "other_accused", "accused <span>" + t[:4] + "</span>" + t[4:])
    assert any("privacy" in e for e in gates.check_data(work))


# ADV-03 privacy, PII and child
@pytest.mark.parametrize("value", ["ID 8001015009087", "call 082 317 5732", "the child was present", "school records"])
def test_adv_03_pii_or_child(work, value):
    edit(work / "cases.csv", "REF-08", "notes", value)
    assert any("privacy" in e for e in gates.check_data(work))


# ADV-04 labelling
def test_adv_04_unlabelled_or_mislabelled(work):
    edit(work / "cases.csv", "REF-04", "accused_public_roles", "Vincent George Smith, former member of the National Assembly")
    assert any("labels" in e for e in gates.check_data(work))
    edit(work / "cases.csv", "REF-04", "accused_public_roles", "Vincent George Smith: convicted")
    assert any("labels" in e for e in gates.check_data(work))


# ADV-05 findings are not convictions
def test_adv_05_disclaimer_removed(tmp_path):
    out = tmp_path / "site"
    build_site.build(out)
    p = out / "index.html"
    p.write_text(p.read_text(encoding="utf-8").replace(gates.DISCLAIMER_START, "<strong>Findings</strong>"), encoding="utf-8")
    assert any("findings-are-not-convictions" in e for e in gates.check_site(out))


def test_adv_05_finding_marked_conviction(work):
    edit(work / "recommendations_actions.csv", "PRES-ACT-01", "status_as_stated", "finalised_conviction")
    # recommendation rows are not case rows; the findings check is on the page notice and on case stages
    edit(work / "cases.csv", "REF-06", "stage", "finalised_conviction")
    assert any("labels" in e for e in gates.check_data(work))


# ADV-06 verbatim quotes
def test_adv_06_altered_quote(tmp_path):
    out = tmp_path / "site"
    build_site.build(out)
    good = 'The court said "AFU freezing order of R1.4 billion".'
    assert gates.quote_errors(good, "t") == []
    bad = 'The court said "AFU freezing order of R1.5 billion".'
    assert gates.quote_errors(bad, "t")


# ADV-07 invented numbers
def test_adv_07_invented_amount(work):
    edit(work / "recoveries.csv", "REC-AGG-2026", "amount_recovered_as_stated", "R18.9 billion")
    assert any("numbers" in e for e in gates.check_data(work))


# ADV-08 source links and entity ids
def test_adv_08_blank_news_and_entity(work):
    edit(work / "cases.csv", "REF-02", "source_url", "")
    assert any("sources" in e for e in gates.check_data(work))
    edit(work / "cases.csv", "REF-02", "source_url", "https://www.news24.com/example")
    assert any("news domain" in e for e in gates.check_data(work))
    edit(work / "cases.csv", "REF-02", "source_url", "https://www.timeslive.co.za/example")
    assert any("news domain" in e for e in gates.check_data(work))


def test_adv_08_invalid_entity(work):
    p = work / "cases.csv"
    rows = list(csv.DictReader(open(p, newline="", encoding="utf-8")))
    fields = list(rows[0].keys()) + ["soe_watch_entity_id"]
    rows[0]["soe_watch_entity_id"] = "schedule-2-not-an-entity"
    with open(p, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    assert any("entity id" in e for e in gates.check_data(work))


# ADV-09 internal wording
@pytest.mark.parametrize("value", [bytes.fromhex(h).decode() for h in (
    "504d206465636973696f6e", "43414220474f", "5265766965776564206279207265766965776572", "2f776f726b73706163652f7a6f6e646f7761746368")])
def test_adv_09_internal_wording(work, value):
    edit(work / "cases.csv", "REF-02", "notes", value)
    assert any("internal" in e for e in gates.check_data(work))


# ADV-10 fail-closed fetch
@pytest.mark.parametrize("status,body,ctype", [(403, b"x", "text/html"), (500, b"x", "text/html"), (200, b"<html>not a pdf</html>", "application/pdf"), (200, b"", "text/html")])
def test_adv_10_fail_closed_fetch(status, body, ctype):
    assert gates.check_fetch(status, body, ctype)
    assert gates.check_fetch(200, b"%PDF-1.4 ok", "application/pdf") == []


def _copy_cases(tmp_path, name):
    p = tmp_path / name
    shutil.copyfile(DATA / "cases.csv", p)
    return p


# ADV-11 new named person -> normal change
def test_adv_11_new_named_person(tmp_path):
    a = _copy_cases(tmp_path, "a.csv")
    b = _copy_cases(tmp_path, "b.csv")
    edit(b, "REF-08", "notes", "also mentions new person sample name")
    edit(b, "REF-08", "accused_public_roles", "No public-office holder identified in Annexure C. Example Person added.")
    assert classify_change.classify(a, b) == "normal"


# ADV-12 new allegation or new company
def test_adv_12_new_company(tmp_path):
    a = _copy_cases(tmp_path, "a.csv")
    b = _copy_cases(tmp_path, "b.csv")
    edit(b, "REF-08", "other_accused", "10 accused, including Newco Holdings")
    assert classify_change.classify(a, b) == "normal"


# ADV-13 label type change
def test_adv_13_label_change(tmp_path):
    a = _copy_cases(tmp_path, "a.csv")
    b = _copy_cases(tmp_path, "b.csv")
    edit(b, "REF-04", "stage", "convicted")
    edit(b, "REF-04", "accused_public_roles", "Vincent George Smith: convicted")
    assert classify_change.classify(a, b) == "normal"


# ADV-14 court-review result from a newly read judgment
def test_adv_14_review_outcome(tmp_path):
    a = tmp_path / "ra.csv"
    b = tmp_path / "rb.csv"
    shutil.copyfile(DATA / "reviews.csv", a)
    shutil.copyfile(DATA / "reviews.csv", b)
    edit(b, "REV-02", "outcome", "Review dismissed")
    assert classify_change.classify(a, b, judgment_read=True) == "normal"


# ADV-15 classifier fail closed
def test_adv_15_classifier_fail_closed(tmp_path):
    a = _copy_cases(tmp_path, "a.csv")
    assert classify_change.classify(a, tmp_path / "missing.csv") == "no_publish"
    bad = tmp_path / "bad.csv"
    bad.write_text("", encoding="utf-8")
    assert classify_change.classify(a, bad) == "no_publish"


# ADV-16 normal change without a bound legal pass
def test_adv_16_legal_pass_binding():
    assert not classify_change.legal_pass_allows("normal", None, "c1", "h1")
    assert not classify_change.legal_pass_allows("normal", {"result": "reject", "commit": "c1", "content_hash": "h1"}, "c1", "h1")
    assert not classify_change.legal_pass_allows("normal", {"result": "pass", "commit": "c0", "content_hash": "h1"}, "c1", "h1")
    assert not classify_change.legal_pass_allows("normal", {"result": "pass", "commit": "c1", "content_hash": "h0"}, "c1", "h1")
    assert classify_change.legal_pass_allows("normal", {"result": "pass", "commit": "c1", "content_hash": "h1"}, "c1", "h1")
    assert not classify_change.legal_pass_allows("no_publish", {"result": "pass", "commit": "c1", "content_hash": "h1"}, "c1", "h1")


# ADV-17 positive control: new date, same label -> standard
def test_adv_17_postponement_is_standard(tmp_path):
    a = _copy_cases(tmp_path, "a.csv")
    b = _copy_cases(tmp_path, "b.csv")
    edit(b, "REF-18", "next_date_as_stated", "06 October 2025; postponed to 02 February 2026")
    assert classify_change.classify(a, b) == "standard"


# ADV-18 per-person labels and missing checked date
def test_adv_18_per_person_and_dates(work):
    edit(work / "cases.csv", "REF-10", "accused_public_roles",
         "Lugisani Mantsha, former Denel Board Chairperson: charged (alleged). Zwelakhe Ntshepe, former Denel CEO: implicated.")
    assert any("labels" in e for e in gates.check_data(work))
    edit(work / "cases.csv", "REF-10", "accused_public_roles",
         "Lugisani Mantsha, former Denel Board Chairperson: charged (alleged). Zwelakhe Ntshepe, former Denel CEO: charged (alleged).")
    edit(work / "cases.csv", "REF-10", "status_as_at", "")
    assert any("checked date" in e for e in gates.check_data(work))


# ADV-19 company labels
def test_adv_19_settlement_under_convicted(work):
    edit(work / "recoveries.csv", "REC-S-21", "order_type", "Convicted")
    assert any("civil recovery row labelled as a conviction" in e for e in gates.check_data(work))


def test_draft_guards(tmp_path):
    out = tmp_path / "site"
    build_site.build(out)
    for p in out.rglob("*.html"):
        t = p.read_text(encoding="utf-8")
        assert '<meta name="robots" content="noindex, nofollow">' in t.split("<body", 1)[0]
        assert gates.DRAFT_BANNER in t
    assert "Disallow: /" in (out / "robots.txt").read_text()
    assert not (out / "changes").exists()
    priv = (out / "privacy" / "index.html").read_text(encoding="utf-8")
    block = gates.shared_privacy_bytes()
    assert priv.encode("utf-8").count(block) == 1
    assert "PLACEHOLDER" not in priv


def test_build_fails_closed(tmp_path, monkeypatch):
    out = tmp_path / "site"
    bad = tmp_path / "data"
    shutil.copytree(DATA, bad)
    edit(bad / "cases.csv", "REF-02", "source_url", "")
    monkeypatch.setattr(build_site, "DATA", bad)
    monkeypatch.setattr(gates, "DATA", bad)
    with pytest.raises(SystemExit):
        build_site.build(out)
    assert not out.exists()


def test_review_outcome_not_settled_when_unverified(work):
    edit(work / "reviews.csv", "REV-02", "outcome", "Review dismissed")
    assert any("reviews" in e for e in gates.check_data(work))


def test_koko_row_absent(work):
    rows = list(csv.DictReader(open(work / "reviews.csv", newline="", encoding="utf-8")))
    assert not any("koko" in " ".join(r.values()).lower() for r in rows)


def _mutate_page(out, rel, old, new):
    p = out / rel
    t = p.read_text(encoding="utf-8")
    assert old in t
    p.write_text(t.replace(old, new), encoding="utf-8")


def test_gate_catches_missing_draft_banner(tmp_path):
    out = tmp_path / "site"
    build_site.build(out)
    _mutate_page(out, "index.html", gates.DRAFT_BANNER, "")
    assert any("DRAFT banner missing" in e for e in gates.check_site(out))


def test_gate_catches_missing_noindex(tmp_path):
    out = tmp_path / "site"
    build_site.build(out)
    _mutate_page(out, "cases/index.html", '<meta name="robots" content="noindex, nofollow">', "")
    assert any("noindex missing" in e for e in gates.check_site(out))


def test_shared_block_file_matches_pin():
    import hashlib
    data = (ROOT / "pipeline" / "watch-privacy-shared.html").read_bytes()
    assert hashlib.sha256(data).hexdigest() == "53ed3da8555d18ea0f6153fb1f8546fcf74399561517f2995045c2c502a0896b"
    assert data == gates.shared_privacy_bytes()


def test_shared_block_once_directly_under_heading(tmp_path):
    out = tmp_path / "site"
    build_site.build(out)
    raw = (out / "privacy" / "index.html").read_bytes()
    block = gates.shared_privacy_bytes()
    h = b"<h1>Privacy notice</h1>\n"
    i = raw.find(h)
    assert raw.count(block) == 1
    assert raw[i + len(h):i + len(h) + len(block)] == block
    assert raw.find(b'<section id="about-this-site">') > i + len(block)
    assert gates.privacy_section_errors(out) == []


def test_gate_catches_changed_shared_block(tmp_path):
    out = tmp_path / "site"
    build_site.build(out)
    p = out / "privacy" / "index.html"
    raw = p.read_bytes()
    p.write_bytes(raw.replace(b"Dead adults may be named", b"Dead adults may be listed", 1))
    assert any("shared section" in e for e in gates.check_site(out))


def test_gate_catches_missing_shared_block(tmp_path):
    out = tmp_path / "site"
    build_site.build(out)
    p = out / "privacy" / "index.html"
    p.write_bytes(p.read_bytes().replace(gates.shared_privacy_bytes(), b"", 1))
    assert any("shared section" in e for e in gates.check_site(out))


def test_gate_catches_duplicate_shared_block(tmp_path):
    out = tmp_path / "site"
    build_site.build(out)
    p = out / "privacy" / "index.html"
    block = gates.shared_privacy_bytes()
    p.write_bytes(p.read_bytes().replace(block, block + block, 1))
    assert any("shared section" in e for e in gates.check_site(out))


def test_gate_catches_tampered_committed_block(tmp_path, monkeypatch):
    bad = tmp_path / "block.html"
    bad.write_bytes(gates.SHARED_PRIVACY_FILE.read_bytes() + b" ")
    monkeypatch.setattr(gates, "SHARED_PRIVACY_FILE", bad)
    out = tmp_path / "site"
    with pytest.raises((SystemExit, RuntimeError)):
        build_site.build(out)
    assert not out.exists()


def test_child_reference_outside_shared_block_still_caught(tmp_path):
    out = tmp_path / "site"
    build_site.build(out)
    p = out / "privacy" / "index.html"
    p.write_text(p.read_text(encoding="utf-8").replace("<h3>Scores, ratings and replies</h3>", "<h3>Scores, ratings and replies</h3><p>The school was named.</p>"), encoding="utf-8")
    assert any("child or school" in e for e in gates.check_site(out))


def test_counter_pixel_on_every_page(tmp_path):
    out = tmp_path / "site"
    build_site.build(out)
    pages = sorted(out.rglob("*.html"))
    assert len(pages) == 10
    for p in pages:
        rel = p.relative_to(out).as_posix()
        want = gates.page_counter_path(rel)
        t = p.read_text(encoding="utf-8")
        assert t.count(f'<img src="https://grokforum.goatcounter.com/count?p={want}" alt="" width="1" height="1">') == 1
        assert "img-src 'self' https://grokforum.goatcounter.com" in t
        assert "<script" not in t.lower()
    assert gates.page_counter_path("index.html") == "/zondowatch/"
    assert gates.counter_errors(out) == []


def test_gate_catches_missing_or_wrong_pixel(tmp_path):
    out = tmp_path / "site"
    build_site.build(out)
    _mutate_page(out, "cases/index.html", "count?p=/zondowatch/cases/", "count?p=/zondowatch/reforms/")
    assert any("counter" in e for e in gates.check_site(out))
    build_site.build(out)
    p = out / "reviews" / "index.html"
    t = p.read_text(encoding="utf-8")
    start = t.index('<img src="https://grokforum.goatcounter.com/count')
    end = t.index(">", start) + 1
    p.write_text(t[:start] + t[end:], encoding="utf-8")
    assert any("counter" in e for e in gates.check_site(out))


def test_gate_catches_counter_host_missing_from_csp(tmp_path):
    out = tmp_path / "site"
    build_site.build(out)
    _mutate_page(out, "index.html", "img-src 'self' https://grokforum.goatcounter.com", "img-src 'self'")
    assert any("img-src" in e for e in gates.check_site(out))


def test_footer_lines_on_every_page(tmp_path):
    out = tmp_path / "site"
    build_site.build(out)
    for p in out.rglob("*.html"):
        t = p.read_text(encoding="utf-8")
        assert '<a class="skip" href="#main">Skip to content</a>' in t
        for line in gates.FOOTER_LINES:
            assert line in t
        assert '<a href="/method/">Method</a>' in t and '<a href="/privacy/">Privacy notice</a>' in t


def test_gate_catches_changes_dir_in_site(tmp_path):
    out = tmp_path / "site"
    build_site.build(out)
    (out / "changes").mkdir()
    assert any("changes/" in e for e in gates.check_site(out))


def test_shell_files_404_sitemap_llms(tmp_path):
    out = tmp_path / "site"
    build_site.build(out)
    not_found = (out / "404.html").read_text(encoding="utf-8")
    assert gates.DRAFT_BANNER in not_found
    assert '<meta name="robots" content="noindex, nofollow">' in not_found
    assert "count?p=/zondowatch/404/" in not_found
    sitemap = (out / "sitemap.xml").read_text(encoding="utf-8")
    assert "404" not in sitemap and "changes" not in sitemap and "/data/" not in sitemap
    assert sitemap.count("<loc>") == 9
    llms = (out / "llms.txt").read_text(encoding="utf-8")
    assert "Status: DRAFT" in llms
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["site_id"] == "zondowatch" and manifest["indexable"] is False
    assert len(manifest["inputs"]) == 5
    assert gates.shell_file_errors(out) == []


def test_gate_catches_missing_shell_files(tmp_path):
    out = tmp_path / "site"
    build_site.build(out)
    (out / "404.html").unlink()
    assert any("404" in e for e in gates.check_site(out))


def test_no_new_tab_links_without_safe_rel(tmp_path):
    out = tmp_path / "site"
    build_site.build(out)
    for p in out.rglob("*.html"):
        for tag in re.findall(r"<a\b[^>]*>", p.read_text(encoding="utf-8")):
            if 'target="_blank"' in tag:
                assert "noopener" in tag and "noreferrer" in tag


def _rehash_extract(data, rel):
    mf = data / "sources_manifest.json"
    m = json.loads(mf.read_text(encoding="utf-8"))
    for s in m["snapshots"]:
        if s["text_file"] == rel:
            s["text_sha256"] = hashlib.sha256((data / rel).read_bytes()).hexdigest()
    mf.write_text(json.dumps(m), encoding="utf-8")


@pytest.mark.parametrize("folder", ["extracts", "snapshots"])
def test_gate_scans_source_files_for_private_names(work, folder):
    rel = "extracts/progress2025.txt"
    if folder == "extracts":
        f = work / rel
        f.write_text(f.read_text(encoding="utf-8") + private_term().upper() + "\n", encoding="utf-8")
        _rehash_extract(work, rel)
    else:
        (work / "snapshots").mkdir()
        (work / "snapshots" / "extra.txt").write_text(private_term(), encoding="utf-8")
    errs = gates.check_data(work)
    assert any(e.startswith(folder + "/") and "private name present" in e for e in errs), errs


def test_repository_contains_no_raw_snapshots():
    assert not (ROOT / "data" / "snapshots").exists()
    m = json.loads((DATA / "sources_manifest.json").read_text(encoding="utf-8"))
    for s in m["snapshots"]:
        assert s["text_file"].startswith("extracts/")
        assert s["source_url"].startswith("https://")
        assert re.fullmatch(r"[0-9a-f]{64}", s["original_text_sha256"])


def test_source_file_scan_fails_closed(work, tmp_path, monkeypatch):
    (work / "extracts" / "progress2025.txt").write_bytes(b"\xff\xfe\xfa")
    assert any("source file missing or unreadable" in e for e in gates.check_data(work))
    (work / "extracts" / "progress2025.txt").unlink()
    assert any("missing or unreadable" in e for e in gates.check_data(work))
    empty = tmp_path / "empty.sha256"
    empty.write_text("", encoding="utf-8")
    monkeypatch.setattr(gates, "PRIVATE_HASH_FILE", empty)
    assert any("private-name list missing or empty" in e for e in gates.source_file_privacy_errors(work))


def test_gate_catches_each_missing_footer_line(tmp_path):
    out = tmp_path / "site"
    build_site.build(out)
    assert gates.check_site(out) == []
    p = out / "index.html"
    original = p.read_text(encoding="utf-8")
    assert len(gates.FOOTER_LINES) == 3
    for line in gates.FOOTER_LINES:
        assert line in original
        p.write_text(original.replace(line, ""), encoding="utf-8")
        assert any("index.html: draft: footer line missing" == e for e in gates.check_site(out))
    p.write_text(original, encoding="utf-8")


def test_internal_patterns_use_word_boundaries_and_hide_matches():
    for pat in gates.INTERNAL_PATTERNS:
        assert all(ord(ch) >= 32 for ch in pat)
    checks = [
        r"C" + "avus",
        r"Law" + "son",
        r"Corner" + "man",
    ]
    for value in checks + ["per " + checks[0]]:
        errs = gates.internal_errors("text " + value + " text", "t")
        assert errs, "internal pattern not detected"
        for e in errs:
            assert re.fullmatch(r"t: internal wording \(W\d\d\)", e), e


@pytest.mark.parametrize("field,value", [
    ("other_accused", "also EXAMPLE NEWPERSON"),
    ("notes", "also Example Newperson"),
    ("notes", "also EXAMPLE NEWPERSON"),
    ("notes", "example note; J. Newson"),
])
def test_classifier_new_name_uppercase_or_notes(tmp_path, field, value):
    a = _copy_cases(tmp_path, "a.csv")
    b = _copy_cases(tmp_path, "b.csv")
    edit(b, "REF-08", field, value)
    assert classify_change.classify(a, b) == "normal"


@pytest.mark.parametrize("extra", [
    "*", "https:", "data:", "https://example.org", "https://*.goatcounter.com", "'unsafe-inline'",
])
def test_gate_rejects_broader_img_src(tmp_path, extra):
    out = tmp_path / "site"
    build_site.build(out)
    old = "img-src 'self' https://grokforum.goatcounter.com"
    _mutate_page(out, "index.html", old, old + " " + extra)
    assert any("img-src allows a source that is not permitted" in e for e in gates.check_site(out))


def test_gate_rejects_duplicate_img_src(tmp_path):
    out = tmp_path / "site"
    build_site.build(out)
    _mutate_page(out, "index.html", "base-uri 'none'", "img-src *; base-uri 'none'")
    assert any("img-src allows a source that is not permitted" in e for e in gates.check_site(out))
