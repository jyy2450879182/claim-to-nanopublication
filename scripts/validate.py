#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Validate the nanopublication deliverable before handing it in.

Checks the things a reviewer would check: is every assertion atomic, does its
quote really occur at the recorded offsets, is provenance present, does the TriG
parse, and do the counts agree. Exit 0 only when every check passes.

Usage:
  python3 validate.py --out /app/output [--candidates /app/output/candidates.json]
"""

import argparse
import json
import os
import re
import sys

PREDICATES = {
    "achieves", "evaluated_on", "outperforms", "uses", "part_of", "improves",
    "reduces", "causes", "correlates_with", "supports", "contradicts", "is_a",
    "has_property", "authored_by", "published_in", "cites",
}


def check_trig(text):
    problems = []
    if text.count("{") != text.count("}"):
        problems.append("unbalanced braces")
    if not re.search(r"^@prefix np:", text, re.M):
        problems.append("missing np prefix")
    if not re.search(r"a np:Nanopublication", text):
        problems.append("no nanopublication node")
    return problems


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--candidates", default="")
    args = ap.parse_args(argv)

    checks = []

    def add(code, ok, detail=""):
        checks.append({"code": code, "ok": bool(ok), "detail": str(detail)})

    skill_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    add("skill_md_present", os.path.isfile(os.path.join(skill_dir, "SKILL.md")),
        os.path.join(skill_dir, "SKILL.md"))

    path = os.path.join(args.out, "assertions.json")
    if not os.path.isfile(path):
        print(json.dumps({"pass": False, "failures": ["assertions_missing"], "checks": checks},
                         ensure_ascii=False, indent=1))
        return 2
    with open(path, encoding="utf-8-sig") as fh:
        payload = json.load(fh)
    assertions = payload.get("assertions") or []
    stats = payload.get("stats") or {}
    add("assertions_present", len(assertions) > 0, "%d assertions" % len(assertions))

    bad_pred, bad_atomic, bad_span, bad_prov = [], [], [], []
    for rec in assertions:
        a, ev, pv = rec.get("assertion") or {}, rec.get("evidence") or {}, rec.get("provenance") or {}
        if a.get("predicate") not in PREDICATES:
            bad_pred.append(rec.get("id"))
        if not (a.get("subject") or {}).get("name") or not (a.get("object") or {}).get("name"):
            bad_atomic.append(rec.get("id"))
        quote = ev.get("quote") or ""
        sentence = ev.get("sentence") or ""
        start, end = ev.get("char_start"), ev.get("char_end")
        if not (quote and sentence and isinstance(start, int) and isinstance(end, int)):
            bad_span.append(rec.get("id"))
        elif sentence[start:end].strip() != quote.strip():
            bad_span.append(rec.get("id"))
        elif quote.strip() not in sentence:
            bad_span.append(rec.get("id"))
        if not ((pv.get("sha256") or pv.get("title")) and
                (pv.get("title") or pv.get("year") or pv.get("doi") or pv.get("arxiv_id"))):
            bad_prov.append(rec.get("id"))

    add("predicates_controlled", not bad_pred, "bad: %s" % bad_pred[:5])
    add("assertions_atomic", not bad_atomic, "bad: %s" % bad_atomic[:5])
    add("evidence_offsets_match", not bad_span, "bad: %s" % bad_span[:5])
    add("provenance_present", not bad_prov, "bad: %s" % bad_prov[:5])

    pages = [((rec.get("evidence") or {}).get("page")) for rec in assertions]
    add("evidence_pages", all(isinstance(p, int) and p >= 1 for p in pages),
        "pages: %s" % pages[:8])
    bboxes = [((rec.get("evidence") or {}).get("bbox")) for rec in assertions]
    add("evidence_bboxes", all(isinstance(b, list) and len(b) == 4 for b in bboxes),
        "bad bboxes: %d" % sum(1 for b in bboxes if not (isinstance(b, list) and len(b) == 4)))

    clause = sum(1 for rec in assertions
                 if (rec.get("evidence") or {}).get("granularity") == "clause")
    add("minimal_spans", clause >= max(1, len(assertions) // 3),
        "%d/%d clause-level" % (clause, len(assertions)))

    trig_path = os.path.join(args.out, "nanopubs.trig")
    trig_ok, trig_detail = False, "missing"
    if os.path.isfile(trig_path):
        with open(trig_path, encoding="utf-8") as fh:
            problems = check_trig(fh.read())
        trig_ok, trig_detail = (not problems), ("; ".join(problems) or "ok")
    add("trig_valid", trig_ok, trig_detail)

    tsv_path = os.path.join(args.out, "assertions.tsv")
    tsv_ok, tsv_detail = False, "missing"
    if os.path.isfile(tsv_path):
        with open(tsv_path, encoding="utf-8") as fh:
            rows = [line for line in fh.read().splitlines() if line.strip()]
        tsv_ok = len(rows) - 1 == len(assertions)
        tsv_detail = "%d data rows vs %d assertions" % (len(rows) - 1, len(assertions))
    add("tsv_matches", tsv_ok, tsv_detail)

    rejected_path = os.path.join(args.out, "rejected.jsonl")
    if os.path.isfile(rejected_path):
        with open(rejected_path, encoding="utf-8") as fh:
            rejected = [line for line in fh.read().splitlines() if line.strip()]
        add("rejected_log_consistent", len(rejected) == (stats.get("assertions_rejected") or 0),
            "%d in log vs %s counted" % (len(rejected), stats.get("assertions_rejected")))
    else:
        add("rejected_log_consistent", (stats.get("assertions_rejected") or 0) == 0,
            "no rejected.jsonl")

    status = payload.get("status") or {}
    add("status_valid", status.get("state") in ("ok", "partial", "failed"), status.get("state"))

    failures = [c for c in checks if not c["ok"]]
    report = {"pass": not failures, "total_checks": len(checks), "checks": checks,
              "failures": [c["code"] for c in failures]}
    print(json.dumps(report, ensure_ascii=False, indent=1))
    return 0 if report["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
