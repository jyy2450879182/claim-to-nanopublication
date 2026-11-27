#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Export assertions as nanopublications (TriG), a flat TSV, and a readable summary.

The TriG follows the nanopublication shape: one named graph for the assertion,
one for provenance, one for publication info. It is written by hand (no RDF
library required) and syntax-checked before being written.

Usage:
  python3 export.py --assertions /app/output/assertions.json --out /app/output
"""

import argparse
import json
import os
import re
from collections import Counter


def esc(text):
    return str(text or "").replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")


def trig_literal(value):
    if isinstance(value, (int, float)):
        return '"%s"' % value
    return '"%s"' % esc(value)


def grams(payload):
    """Build the TriG text for every assertion."""
    out = [
        "@prefix np: <http://www.nanopub.org/nschema#> .",
        "@prefix prov: <http://www.w3.org/ns/prov#> .",
        "@prefix dct: <http://purl.org/dc/terms/> .",
        "@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .",
        "@prefix ex: <https://example.org/nanopub/> .",
        "",
    ]
    created = "2026-01-01T00:00:00Z"
    for rec in payload.get("assertions", []):
        aid = rec["id"].split(":")[-1]
        a = rec["assertion"]
        ev = rec["evidence"]
        pv = rec["provenance"]
        np_uri = "ex:np-%s" % aid
        a_uri = "ex:assertion-%s" % aid
        source = "ex:doc-%s" % re.sub(r"[^A-Za-z0-9]+", "-", pv.get("document_id") or "d")

        out.append("%s {" % np_uri)
        out.append("  %s a np:Assertion ;" % a_uri)
        out.append('    ex:subject %s ;' % trig_literal(a["subject"]["name"]))
        out.append('    ex:subjectType %s ;' % trig_literal(a["subject"]["type"]))
        out.append('    ex:predicate %s ;' % trig_literal(a["predicate"]))
        out.append('    ex:object %s ;' % trig_literal(a["object"]["name"]))
        out.append('    ex:objectType %s .' % trig_literal(a["object"]["type"]))
        out.append("}")
        out.append("")

        out.append("%s_prov {" % np_uri)
        out.append("  %s prov:wasDerivedFrom %s ;" % (a_uri, source))
        out.append('    ex:quote %s ;' % trig_literal(ev["quote"]))
        out.append("    ex:page %s ;" % ev["page"])
        out.append('    ex:bbox %s ;' % trig_literal(",".join(str(v) for v in ev["bbox"])))
        out.append("    ex:charStart %d ;" % ev["char_start"])
        out.append("    ex:charEnd %d ;" % ev["char_end"])
        out.append('    ex:documentSha256 %s .' % trig_literal(pv.get("sha256", "")))
        out.append("}")
        out.append("")

        out.append("%s_pubinfo {" % np_uri)
        out.append("  %s a np:Nanopublication ;" % np_uri)
        out.append("    np:hasAssertion %s ;" % a_uri)
        out.append('    np:hasProvenance %s_prov ;' % np_uri)
        out.append('    dct:creator %s ;' % trig_literal("literature-nanopub skill"))
        out.append('    dct:created %s ;' % trig_literal(created))
        out.append('    ex:sourceTitle %s ;' % trig_literal(pv.get("title", "")))
        out.append('    ex:sourceYear %s ;' % trig_literal(pv.get("year") or ""))
        out.append('    ex:doi %s ;' % trig_literal(pv.get("doi", "")))
        out.append('    ex:arxivId %s ;' % trig_literal(pv.get("arxiv_id", "")))
        out.append('    ex:confidence %s .' % trig_literal(rec.get("confidence", "")))
        out.append("}")
        out.append("")
    return "\n".join(out)


def check_trig(text):
    """Cheap structural check: balanced braces, declared prefixes, non-empty graphs."""
    problems = []
    if text.count("{") != text.count("}"):
        problems.append("unbalanced braces")
    graphs = re.findall(r"^(\S+) \{$", text, re.M)
    if not graphs:
        problems.append("no named graphs found")
    for prefix in ("np:", "prov:", "dct:"):
        if "@prefix %s" % prefix not in text:
            problems.append("missing prefix %s" % prefix.strip(":"))
    return problems


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--assertions", default="/app/output/assertions.json")
    ap.add_argument("--out", default="/app/output")
    args = ap.parse_args(argv)

    if not os.path.isfile(args.assertions):
        print(json.dumps({"status": {"state": "failed",
                                     "reasons": ["assertions.json not found"]}}, ensure_ascii=False))
        return 2
    with open(args.assertions, encoding="utf-8-sig") as fh:
        payload = json.load(fh)

    os.makedirs(args.out, exist_ok=True)

    trig = grams(payload)
    problems = check_trig(trig)
    with open(os.path.join(args.out, "nanopubs.trig"), "w", encoding="utf-8") as fh:
        fh.write(trig)

    rows = []
    for rec in payload.get("assertions", []):
        a, ev, pv = rec["assertion"], rec["evidence"], rec["provenance"]
        q = a.get("qualifiers") or {}
        rows.append([
            rec["id"], a["subject"]["name"], a["subject"]["type"], a["predicate"],
            a["object"]["name"], a["object"]["type"],
            q.get("metric", ""), q.get("value", ""), q.get("dataset", ""),
            ev["document"], ev["page"], ",".join(str(v) for v in ev["bbox"]),
            ev["char_start"], ev["char_end"], ev["quote"],
            pv.get("title", ""), "; ".join(pv.get("authors") or []),
            pv.get("year") or "", pv.get("doi", ""), pv.get("arxiv_id", ""),
            rec.get("confidence", ""), rec.get("limitations", ""),
        ])
    header = ["id", "subject", "subject_type", "predicate", "object", "object_type",
              "metric", "value", "dataset", "document", "page", "bbox",
              "char_start", "char_end", "quote", "title", "authors", "year",
              "doi", "arxiv_id", "confidence", "limitations"]
    with open(os.path.join(args.out, "assertions.tsv"), "w", encoding="utf-8", newline="") as fh:
        fh.write("\t".join(header) + "\n")
        for row in rows:
            fh.write("\t".join(str(c).replace("\t", " ").replace("\n", " ") for c in row) + "\n")

    stats = payload.get("stats") or {}
    preds = Counter(r[3] for r in rows)
    granularity = Counter(rec["evidence"]["granularity"] for rec in payload.get("assertions", []))
    with_prov = sum(1 for r in rows if r[15] and (r[17] or r[18] or r[19]))
    lines = ["# 断言与 Nanopublication 导出", ""]
    lines.append("- 文档 %d 篇 · 断言 %d 条（拒绝 %d，去重 %d）"
                 % (stats.get("documents", 0), stats.get("assertions_kept", 0),
                    stats.get("assertions_rejected", 0), stats.get("duplicates_merged", 0)))
    lines.append("- 证据粒度：从句级 %d 条 / 整句级 %d 条"
                 % (granularity.get("clause", 0), granularity.get("sentence", 0)))
    lines.append("- 来源完整（标题+年份或标识符）：%d/%d" % (with_prov, len(rows)))
    lines.append("- TriG 结构检查：%s" % ("通过" if not problems else "; ".join(problems)))
    lines.append("")
    lines.append("| 关系 | 条数 |")
    lines.append("|---|---|")
    for k, v in preds.most_common():
        lines.append("| %s | %d |" % (k, v))
    lines.append("")
    lines.append("## 示例断言")
    lines.append("")
    for rec in payload.get("assertions", [])[:8]:
        a, ev = rec["assertion"], rec["evidence"]
        lines.append("- **%s** `%s` **%s**" % (a["subject"]["name"], a["predicate"], a["object"]["name"]))
        lines.append("  > %s" % ev["quote"][:160])
        lines.append("  （p%s，字符 %d–%d，%s）" % (ev["page"], ev["char_start"], ev["char_end"],
                                              ev["granularity"]))
    with open(os.path.join(args.out, "summary.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")

    print(json.dumps({"assertions": len(rows), "trig": os.path.abspath(os.path.join(args.out, "nanopubs.trig")),
                      "trig_problems": problems, "tsv": os.path.abspath(os.path.join(args.out, "assertions.tsv"))},
                     ensure_ascii=False, indent=1))
    return 0 if not problems else 5


if __name__ == "__main__":
    raise SystemExit(main())
