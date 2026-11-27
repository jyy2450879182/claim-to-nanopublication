#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Validate atomic assertions and turn them into nanopublication records.

The agent splits a claim into subject / predicate / object; this script refuses
anything the paper does not support and trims the evidence to the smallest clause
window that still contains both terms. Every kept assertion carries
  assertion + evidence (page, bbox, char offsets, minimal quote) + provenance.

Usage:
  python3 build.py --candidates work/candidates.json --assertions assertions.json --out out/
"""

import argparse
import hashlib
import json
import os
import re
import sys

PREDICATES = {
    "achieves": "方法/系统取得某指标数值",
    "evaluated_on": "方法在某数据集或任务上被评测",
    "outperforms": "前者在同一条件下优于后者",
    "uses": "前者使用后者（组件、数据、工具）",
    "part_of": "前者是后者的组成部分",
    "improves": "相对基线带来提升（方向由 qualifiers 说明）",
    "reduces": "相对基线降低某指标（如错误率）",
    "causes": "前者导致后者（因果，需实验证据）",
    "correlates_with": "两者相关（非因果）",
    "supports": "证据支持某结论",
    "contradicts": "证据与某结论冲突",
    "is_a": "类型归属",
    "has_property": "具有某属性或数值",
    "authored_by": "作者关系",
    "published_in": "发表场所/期刊",
    "cites": "引用关系",
}
CLAUSE_SPLIT = re.compile(r"[,;:]\s+|\s+(?:and|while|whereas|but|which|that)\s+")
SENT_END = re.compile(r"[.!?]\s*$")


def norm(text):
    t = (text or "").strip().lower()
    t = re.sub(r"^(?:the|a|an)\s+", "", t)
    t = re.sub(r"[^\w\u4e00-\u9fff\- ]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def occurs(term, text):
    n = norm(term)
    return bool(n) and n in norm(text)


def minimal_span(sentence, terms):
    """Smallest text window that contains every term.

    1. clause window: the run of clauses that covers all terms;
    2. tighten: from the earliest term start to the latest term end inside it.
    The result is always a substring of the sentence, so the reader can locate it
    by character offsets.
    """
    bounds = [0] + [m.end() for m in CLAUSE_SPLIT.finditer(sentence)] + [len(sentence)]
    clauses = [(bounds[i], bounds[i + 1]) for i in range(len(bounds) - 1)]
    hits = [i for i, (a, b) in enumerate(clauses)
            if any(occurs(t, sentence[a:b]) for t in terms if t)]
    lo, hi = (min(hits), max(hits)) if hits else (0, len(clauses) - 1)
    start, end = clauses[lo][0], clauses[hi][1]

    positions = []
    for t in terms:
        n = norm(t)
        if not n:
            continue
        idx = sentence.lower().find(t.strip().lower())
        if idx < 0:
            # fall back to the first token of the term
            token = n.split()[0] if n.split() else ""
            idx = sentence.lower().find(token) if token else -1
        if idx >= 0 and start <= idx < end:
            positions.append((idx, idx + len(t.strip())))
    if positions:
        start = min(p[0] for p in positions)
        end = max(p[1] for p in positions)
        # expand to word boundaries so the quote does not start/end mid-token
        while start > 0 and sentence[start - 1].isalnum():
            start -= 1
        while end < len(sentence) and sentence[end].isalnum():
            end += 1
    while start < end and sentence[start] in " ,;:":
        start += 1
    while end > start and sentence[end - 1] in " ,;:":
        end -= 1
    return start, end


def assertion_id(doc_id, sentence_id, subject, predicate, obj):
    raw = "|".join([doc_id, sentence_id, norm(subject), predicate, norm(obj)])
    return "np:" + hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def build(candidates, assertions_doc):
    sentences = {s["id"]: s for s in candidates["sentences"]}
    documents = {d["id"]: d for d in candidates["documents"]}
    kept, rejected = [], []

    for idx, item in enumerate(assertions_doc.get("assertions") or []):
        reason = None
        sid = item.get("sentence_id")
        sentence = sentences.get(sid)
        subject = (item.get("subject") or "").strip()
        predicate = (item.get("predicate") or "").strip()
        obj = (item.get("object") or "").strip()
        # what the paper literally says may differ from the canonical name
        subject_span = (item.get("subject_span") or subject).strip()
        object_span = (item.get("object_span") or obj).strip()
        if sentence is None:
            reason = "unknown sentence_id"
        elif not subject or not predicate or not obj:
            reason = "empty subject/predicate/object"
        elif predicate not in PREDICATES:
            reason = "predicate not in controlled vocabulary: %s" % predicate
        elif not occurs(subject_span, sentence["text"]):
            reason = "subject not found in sentence"
        elif len(subject) > 120 or len(obj) > 160:
            reason = "subject/object too long to be atomic"
        elif SENT_END.search(obj):
            reason = "object looks like a full sentence, not an atomic object"
        else:
            quals = item.get("qualifiers") or {}
            if predicate == "achieves":
                metric = (quals.get("metric") or "").strip()
                value = str(quals.get("value") or "").strip()
                if not metric or not value:
                    reason = "achieves needs qualifiers.metric and qualifiers.value"
                elif not occurs(metric, sentence["text"]) or value not in sentence["text"]:
                    reason = "metric/value not found in sentence"
            elif not occurs(object_span, sentence["text"]):
                reason = "object not found in sentence"

        if reason:
            rejected.append({"index": idx, "sentence_id": sid, "subject": subject,
                             "predicate": predicate, "object": obj, "reason": reason})
            continue

        # Evidence must show both ends of the assertion. For achieves the object is a
        # measurement, so the metric name and the value are the terms that matter.
        terms = [subject_span]
        if predicate == "achieves":
            quals = item.get("qualifiers") or {}
            terms += [str(quals.get("metric") or ""), str(quals.get("value") or "")]
        else:
            terms.append(object_span)
        start, end = minimal_span(sentence["text"], [t for t in terms if t])
        quote = sentence["text"][start:end].strip()
        # a user-supplied quote must be a real substring; otherwise use the computed span
        given = (item.get("evidence_quote") or "").strip()
        if given and given in sentence["text"]:
            start = sentence["text"].index(given)
            end = start + len(given)
            quote = given

        doc = documents.get(sentence["doc"], {})
        record = {
            "id": assertion_id(sentence["doc"], sid, subject, predicate, obj),
            "assertion": {
                "subject": {"name": subject, "type": item.get("subject_type") or "concept",
                            "span": subject_span},
                "predicate": predicate,
                "object": {"name": obj, "type": item.get("object_type") or "concept",
                           "span": object_span},
                "qualifiers": item.get("qualifiers") or {},
            },
            "evidence": {
                "document": sentence["doc"],
                "page": sentence["page"],
                "bbox": sentence["bbox"],
                "section": sentence.get("section", ""),
                "sentence_id": sid,
                "sentence": sentence["text"],
                "quote": quote,
                "char_start": start,
                "char_end": end,
                "granularity": "clause" if (end - start) < len(sentence["text"]) else "sentence",
            },
            "provenance": {
                "document_id": sentence["doc"],
                "title": doc.get("title", ""),
                "authors": doc.get("authors", []),
                "year": doc.get("year"),
                "doi": (doc.get("identifiers") or {}).get("doi", ""),
                "arxiv_id": (doc.get("identifiers") or {}).get("arxiv_id", ""),
                "sha256": doc.get("sha256", ""),
            },
            "confidence": item.get("confidence") or "high",
            "limitations": item.get("limitations") or "",
        }
        kept.append(record)

    # de-duplicate identical (subject, predicate, object) within a document
    seen, unique, duplicates = set(), [], 0
    for rec in kept:
        a = rec["assertion"]
        key = (rec["evidence"]["document"], norm(a["subject"]["name"]), a["predicate"],
               norm(a["object"]["name"]))
        if key in seen:
            duplicates += 1
            continue
        seen.add(key)
        unique.append(rec)

    return unique, rejected, duplicates


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--candidates", default="/app/output/candidates.json")
    ap.add_argument("--assertions", default="/app/output/assertions.json")
    ap.add_argument("--out", default="/app/output")
    args = ap.parse_args(argv)

    if not os.path.isfile(args.candidates):
        print(json.dumps({"status": {"state": "failed",
                                     "reasons": ["candidates.json missing; run prepare.py first"]}},
                         ensure_ascii=False))
        return 2
    with open(args.candidates, encoding="utf-8-sig") as fh:
        candidates = json.load(fh)
    assertions_doc = {}
    if os.path.isfile(args.assertions):
        with open(args.assertions, encoding="utf-8-sig") as fh:
            assertions_doc = json.load(fh)
    elif args.assertions:
        # a path was given but the file is absent: run with zero assertions rather than
        # silently pretending success
        print(json.dumps({"status": {"state": "failed",
                                     "reasons": ["assertions.json not found: %s" % args.assertions]}},
                         ensure_ascii=False))
        return 2

    kept, rejected, duplicates = build(candidates, assertions_doc)
    os.makedirs(args.out, exist_ok=True)
    payload = {
        "schema": "nanopub/assertions/1.0",
        "case_id": candidates.get("case_id", ""),
        "documents": candidates.get("documents", []),
        "predicates": PREDICATES,
        "assertions": kept,
        "stats": {"documents": len(candidates.get("documents") or []),
                  "candidates": len(candidates.get("sentences") or []),
                  "assertions_kept": len(kept),
                  "assertions_rejected": len(rejected),
                  "duplicates_merged": duplicates},
        "status": {"state": "ok" if kept else "partial",
                   "reasons": [] if kept else ["no assertion passed validation"]},
    }
    with open(os.path.join(args.out, "assertions.json"), "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=1)
    with open(os.path.join(args.out, "rejected.jsonl"), "w", encoding="utf-8") as fh:
        for row in rejected:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    if rejected:
        payload["status"]["reasons"].append("%d assertion(s) rejected" % len(rejected))

    print(json.dumps({"kept": len(kept), "rejected": len(rejected),
                      "duplicates": duplicates, "status": payload["status"],
                      "out": os.path.abspath(os.path.join(args.out, "assertions.json"))},
                     ensure_ascii=False, indent=1))
    return 0 if kept else 4


if __name__ == "__main__":
    sys.exit(main())
