#!/usr/bin/env python3
"""Classify a candidate data update as a standard change or a normal change.

Fail closed: any error, unknown class, or conflicting input returns "no_publish".
Standard change: status updates to rows that are already cleared, with the same
label type, same named people and same companies.
Normal change: a new named person, a new allegation, a new company in an
accusation, settlement or restriction, a change of label type, or a court-review
result that depends on reading a judgment.
"""
import csv
import re
import unicodedata
from urllib.parse import unquote

LABEL_TYPES = [
    "convicted on plea (s 105a)", "charged (alleged)", "struck off the roll", "commission finding",
    "review dismissed", "set aside on review", "review pending", "civil settlement", "civil recovery",
    "restraint order", "supplier restriction", "convicted", "acquitted", "withdrawn", "referred",
]


def _rows(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _key(row):
    return row.get("row_id") or row.get("id") or row.get("case_id")


def _labels(row):
    text = " ".join(str(v or "") for k, v in row.items() if k not in ("notes",)).lower()
    found = set()
    for lab in LABEL_TYPES:
        if lab in text:
            found.add(lab)
            text = text.replace(lab, " ")
    return found


def _names(row):
    """Capitalised word sequences in every field, including notes, regardless of letter case.
    Returns pairs, plus sequences of initials, so uppercase and title-case names are both found."""
    found = set()
    word = r"[^\W\d_](?:[^\W\d_]|['’-])*"
    for k, v in row.items():
        text = unicodedata.normalize("NFKC", str(v or ""))
        text = "".join(ch for ch in text if unicodedata.category(ch) != "Cf")
        if k == "source_url" or (k or "").endswith("_url"):
            text = unquote(text)
        previous = None
        prev_end = 0
        for m in re.finditer(word, text):
            w = m.group(0)
            between = text[prev_end:m.start()].replace(".", "", 1) if previous and len(previous) == 1 else text[prev_end:m.start()]
            if w[0].isupper():
                if previous is not None and between.isspace():
                    found.add((previous + " " + w).casefold())
                previous = w
            else:
                previous = None
            prev_end = m.end()
    return found


def _companies(row):
    text = " ".join(str(v or "") for v in row.values())
    return {c.casefold().strip() for c in re.findall(r"\b([A-Z][\w&' -]+?\s(?:\(Pty\)\sLtd|Ltd|CC|Company|Holdings))\b", text)}


def classify(previous_csv, candidate_csv, judgment_read=False):
    try:
        prev = {_key(r): r for r in _rows(previous_csv)}
        cand = {_key(r): r for r in _rows(candidate_csv)}
        if None in prev or None in cand or not cand:
            return "no_publish"
        reasons = []
        for k, row in cand.items():
            if k not in prev:
                reasons.append("new row")
                continue
            old = prev[k]
            if _labels(row) != _labels(old):
                reasons.append("label type changed")
            if _names(row) - _names(old):
                reasons.append("new named person")
            if _companies(row) - _companies(old):
                reasons.append("new company")
            if "review" in " ".join(str(v) for v in row.values()).lower() and judgment_read and row != old:
                reasons.append("court-review result from a newly read judgment")
        if set(prev) - set(cand):
            reasons.append("row removed")
        return "normal" if reasons else "standard"
    except Exception:
        return "no_publish"


def legal_pass_allows(change_class, legal_pass, commit, content_hash):
    """A normal change publishes only with a legal pass bound to the same commit and content hash."""
    if change_class == "standard":
        return True
    if change_class != "normal":
        return False
    if not legal_pass or legal_pass.get("result") != "pass":
        return False
    return legal_pass.get("commit") == commit and legal_pass.get("content_hash") == content_hash
