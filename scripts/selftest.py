#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""End-to-end self-test: mini paper -> candidates -> assertions -> nanopubs -> validate.

Runs fully offline. Usage:
  python3 scripts/selftest.py [--workdir DIR]
"""

import argparse
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))

MINI = [
    "We propose a retrieval model called RetrieverX for open-domain question answering.",
    "RetrieverX achieves 91.2 F1 on the SQuAD dataset.",
    "RetrieverX outperforms the BiEncoder baseline on SQuAD by 4.1 F1.",
    "We train RetrieverX with a dual encoder and a cross encoder reranker.",
]


def build_pdf(path):
    import pymupdf
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((60, 80), "Mini retrieval paper (generated for self-test)", fontsize=14)
    y = 120
    for line in MINI:
        page.insert_text((60, y), line, fontsize=10)
        y += 18
    doc.save(path)


def run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--workdir", default="")
    args = ap.parse_args(argv)
    work = args.workdir or os.path.join(os.path.dirname(HERE), "examples", "mini", "_run")
    os.makedirs(work, exist_ok=True)
    steps = []

    pdf = os.path.join(work, "mini.pdf")
    try:
        build_pdf(pdf)
        steps.append({"step": "build_pdf", "ok": True, "detail": pdf})
    except Exception as exc:
        print(json.dumps({"pass": False, "steps": [{"step": "build_pdf", "ok": False,
                                                    "detail": str(exc)}]}, ensure_ascii=False, indent=1))
        return 1

    r = run([sys.executable, os.path.join(HERE, "prepare.py"), "--pdf", pdf, "--out", work])
    steps.append({"step": "prepare", "ok": r.returncode == 0, "detail": (r.stdout or r.stderr)[-200:]})

    candidates_path = os.path.join(work, "candidates.json")
    if not os.path.isfile(candidates_path):
        print(json.dumps({"pass": False, "steps": steps}, ensure_ascii=False, indent=1))
        return 1
    with open(candidates_path, encoding="utf-8") as fh:
        candidates = json.load(fh)

    def sid(fragment):
        for s in candidates["sentences"]:
            if fragment.lower() in s["text"].lower():
                return s["id"]
        return None

    assertions = []
    if sid("achieves 91.2"):
        assertions.append({"sentence_id": sid("achieves 91.2"), "subject": "RetrieverX",
                           "subject_span": "RetrieverX", "subject_type": "method",
                           "predicate": "achieves", "object": "91.2 F1",
                           "object_type": "measurement",
                           "qualifiers": {"metric": "F1", "value": "91.2", "dataset": "SQuAD"},
                           "confidence": "high", "limitations": "SQuAD only"})
    if sid("outperforms"):
        assertions.append({"sentence_id": sid("outperforms"), "subject": "RetrieverX",
                           "subject_span": "RetrieverX", "subject_type": "method",
                           "predicate": "outperforms", "object": "BiEncoder",
                           "object_span": "BiEncoder", "object_type": "method",
                           "qualifiers": {"metric": "F1", "value": "4.1"}, "confidence": "high"})
    # deliberately unsupported assertion: must be rejected
    if sid("achieves 91.2"):
        assertions.append({"sentence_id": sid("achieves 91.2"), "subject": "RetrieverX",
                           "subject_span": "RetrieverX", "predicate": "achieves",
                           "object": "99.9 F1", "object_type": "measurement",
                           "qualifiers": {"metric": "F1", "value": "99.9"}})

    path = os.path.join(work, "assertions.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({"assertions": assertions}, fh, ensure_ascii=False, indent=1)
    steps.append({"step": "assertions_fixture", "ok": len(assertions) >= 2,
                  "detail": "%d assertions (one deliberately bad)" % len(assertions)})

    r = run([sys.executable, os.path.join(HERE, "build.py"),
             "--candidates", candidates_path, "--assertions", path, "--out", work])
    steps.append({"step": "build", "ok": r.returncode == 0, "detail": (r.stdout or r.stderr)[-200:]})

    r = run([sys.executable, os.path.join(HERE, "export.py"),
             "--assertions", os.path.join(work, "assertions.json"), "--out", work])
    steps.append({"step": "export", "ok": r.returncode == 0, "detail": (r.stdout or r.stderr)[-200:]})

    r = run([sys.executable, os.path.join(HERE, "validate.py"), "--out", work])
    steps.append({"step": "validate", "ok": r.returncode == 0, "detail": (r.stdout or r.stderr)[-300:]})

    ok = all(s["ok"] for s in steps)
    print(json.dumps({"pass": ok, "workdir": work, "steps": steps}, ensure_ascii=False, indent=1))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
