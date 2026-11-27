#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Stage 1 of the knowledge graph: turn PDFs into relation candidates.

The parser gives every block a page and bbox, so each candidate sentence already
carries its evidence. Sentences are scored and capped: the agent reads a compact
list instead of a whole paper, which keeps the run inside its request budget.

Usage:
  python3 prepare.py --pdf paper.pdf --out work/
  python3 prepare.py --case /input/case.json --out /app/output
  python3 prepare.py --pdf a.pdf --pdf b.pdf --out work/ --max-sentences 200

Writes: candidates.json (sentences + vocab + document metadata), candidates.md
"""

import argparse
import glob
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import parse_pdf as P

SCHEMA = "nanopub/candidates/1.0"

METRICS = [
    "BLEU", "METEOR", "ROUGE-L", "ROUGE", "F1", "accuracy", "top-1 accuracy",
    "top-5 accuracy", "perplexity", "PPL", "mAP", "AP", "AUC", "WER", "CER",
    "PSNR", "SSIM", "IoU", "exact match", "EM", "MRR", "nDCG", "MSE", "RMSE",
    "MAE", "R2", "Spearman", "Pearson", "pass@1", "pass@k",
]
DATASETS = [
    "ImageNet", "CIFAR-10", "CIFAR-100", "MNIST", "COCO", "MS COCO", "GLUE",
    "SuperGLUE", "SQuAD", "SQuAD 2.0", "SQuAD v1.1", "WMT 2014", "WMT14",
    "WMT 2016", "WMT16", "PTB", "WikiText-103", "WikiText-2", "Penn Treebank",
    "BooksCorpus", "Wikipedia", "LibriSpeech", "Cityscapes", "PASCAL VOC",
    "ADE20K", "Kinetics", "UCF101", "HMDB51", "MMLU", "GSM8K", "HumanEval",
    "MATH", "TriviaQA", "Natural Questions", "HotpotQA", "MS MARCO",
    "Yelp", "IMDB", "AG News", "SNLI", "MNLI", "QQP", "QNLI", "SST-2",
    "CoLA", "STS-B", "MRPC", "RTE", "WNLI", "WikiSQL", "Spider", "WSJ",
]
TASKS = [
    "machine translation", "text classification", "question answering",
    "natural language inference", "sentiment analysis", "named entity recognition",
    "image classification", "object detection", "semantic segmentation",
    "language modeling", "text generation", "summarization", "parsing",
    "speech recognition", "retrieval", "reranking", "pre-training", "fine-tuning",
]
RELATIONS = [
    {"type": "achieves", "source": "method", "target": "finding",
     "meaning": "方法在某数据集上取得某指标数值"},
    {"type": "evaluated_on", "source": "method", "target": "dataset",
     "meaning": "方法在该数据集上被训练/评测"},
    {"type": "outperforms", "source": "method", "target": "method",
     "meaning": "前者在同一条件下优于后者（方向必须与原文一致）"},
    {"type": "uses", "source": "method", "target": "method",
     "meaning": "前者使用/构建于后者（组件或骨干）"},
    {"type": "part_of", "source": "method", "target": "method",
     "meaning": "前者是后者的一部分（如 encoder 之于 Transformer）"},
    {"type": "authored_by", "source": "document", "target": "researcher",
     "meaning": "论文作者"},
]

REL_VERBS = re.compile(
    r"\b(achiev\w*|obtain\w*|reach\w*|report\w*|outperform\w*|surpass\w*|exceed\w*|"
    r"improv\w*|reduc\w*|evaluat\w*|train\w*|test\w*|benchmark\w*|propos\w*|"
    r"introduc\w*|present\w*|us(e|es|ing)|based on|built on|employ\w*)\b", re.I)
NUMBER_RE = re.compile(r"\b\d{1,3}(?:\.\d{1,2})?\b")
SENT_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9(\[])")


def sentences(text):
    """Split into (char_offset, sentence) pairs."""
    out, start = [], 0
    for m in SENT_SPLIT.finditer(text):
        piece = text[start:m.start()]
        lead = len(piece) - len(piece.lstrip())
        if piece.strip():
            out.append((start + lead, piece.strip()))
        start = m.start()
    tail = text[start:]
    lead = len(tail) - len(tail.lstrip())
    if tail.strip():
        out.append((start + lead, tail.strip()))
    return out


def sentence_bbox(block, start, end):
    """Union of the line boxes that overlap [start, end) inside the block text."""
    lines = block.get("line_boxes") or []
    if not lines:
        return block["bbox"]
    boxes, offset = [], 0
    for text, bbox in lines:
        seg_start, seg_end = offset, offset + len(text)
        if seg_end > start and seg_start < end:
            boxes.append(bbox)
        offset = seg_end + 1          # blocks join lines with a single space
    if not boxes:
        return block["bbox"]
    box = list(boxes[0])
    for b in boxes[1:]:
        box = [min(box[0], b[0]), min(box[1], b[1]), max(box[2], b[2]), max(box[3], b[3])]
    return [round(v, 1) for v in box]


def hits(sentence, vocab):
    return [v for v in vocab if re.search(r"(?<![\w-])" + re.escape(v) + r"(?![\w])", sentence, re.I)]


def find_pdfs(case, case_path, explicit):
    if explicit:
        return list(explicit), "cli"
    case_dir = os.path.dirname(os.path.abspath(case_path)) if case_path else "."
    dirs = ["/input", "./input", case_dir]
    declared = []

    def walk(node):
        if isinstance(node, dict):
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)
        elif isinstance(node, str) and node.lower().endswith(".pdf"):
            declared.append(node)

    walk(case or {})
    found = []
    for raw in declared:
        if os.path.isfile(raw):
            found.append(raw)
            continue
        for base in dirs:
            cand = os.path.join(base, raw)
            if os.path.isfile(cand):
                found.append(cand)
                break
    if found:
        return found, "case.json"
    for base in dirs:
        hits_ = sorted(glob.glob(os.path.join(base, "*.pdf"))) + \
            sorted(glob.glob(os.path.join(base, "*/*.pdf")))
        if hits_:
            return hits_, "scan"
    return [], "missing"


ORG_HINT = re.compile(
    r"(University|Institute|Department|College|Laborator|Research|School|Academy|"
    r"Google|Microsoft|Meta|OpenAI|Inc\.|Ltd|Brain|AI\b)", re.I)
NAME_OK = re.compile(r"^[A-Z][\w'’\-\.]+(?:\s+[A-Z][\w'’\-\.]*){1,3}$")


def clean_authors(authors):
    out = []
    for raw in authors or []:
        name = re.sub(r"[∗†‡\d]", "", raw).strip(" ,;")
        if not name or "@" in name or len(name) > 60:
            continue
        if ORG_HINT.search(name):
            continue
        if not NAME_OK.match(name):
            continue
        if name not in out:
            out.append(name)
    return out


def byline_of(doc):
    """The block that carries the author list, used as evidence for authored_by."""
    page_one = [b for b in (doc.get("blocks") or []) if b["page"] == 1]
    for block in page_one:
        if re.search(r"(University|Institute|Department|@|∗|†)", block["text"]):
            return {"page": block["page"], "bbox": block["bbox"], "quote": block["text"][:200]}
    for block in page_one:
        if 40 <= len(block["text"]) <= 400:
            return {"page": block["page"], "bbox": block["bbox"], "quote": block["text"][:200]}
    return None


YEAR_RE = re.compile(r"\b(19|20)\d{2}\b")


def year_of(doc, meta):
    """Publication year: explicit year on page 1, else the arXiv id prefix."""
    arxiv = (meta.get("arxiv_id") or "").strip()
    page_one = " ".join(b["text"] for b in (doc.get("blocks") or []) if b["page"] == 1)
    candidates = YEAR_RE.findall(page_one)
    years = [int(m.group(0)) for m in YEAR_RE.finditer(page_one)]
    if years:
        # prefer a year in a copyright / proceedings line, else the largest plausible
        for m in YEAR_RE.finditer(page_one):
            ctx = page_one[max(0, m.start() - 40):m.end() + 20]
            if re.search(r"(©|copyright|proceedings|conference|published)", ctx, re.I):
                return int(m.group(0))
        plausible = [y for y in years if 1990 <= y <= 2030]
        if plausible:
            return max(plausible)
    if len(arxiv) >= 4 and arxiv[:2].isdigit():
        return 2000 + int(arxiv[:2])
    return None


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--pdf", action="append", default=[])
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--max-sentences", type=int, default=220)
    ap.add_argument("--topic", default="")
    args = ap.parse_args(argv)

    case = {}
    if os.path.isfile(args.case):
        try:
            with open(args.case, encoding="utf-8-sig") as fh:
                case = json.load(fh)
        except Exception:
            case = {}

    pdfs, how = find_pdfs(case, args.case, args.pdf)
    documents, candidates, warnings = [], [], []
    if not pdfs:
        warnings.append("no PDF found (checked case.json, /input and the case directory)")

    for idx, path in enumerate(pdfs[:20]):
        doc_id = "d%02d" % (idx + 1)
        try:
            doc = P.parse(path)
        except Exception as exc:
            warnings.append("parse failed for %s: %s" % (path, exc))
            continue
        meta = doc.get("metadata") or {}
        title = meta.get("title") or ""
        if not title.strip():
            # no heading-style title detected: fall back to the first substantial line
            for block in doc.get("blocks") or []:
                if block["page"] == 1 and 8 <= len(block["text"].strip()) <= 200 \
                        and block["type"] in ("heading", "paragraph"):
                    title = block["text"].strip()
                    break
        documents.append({
            "id": doc_id, "path": os.path.abspath(path),
            "title": title,
            "authors": clean_authors(meta.get("authors")),
            "byline": byline_of(doc),
            "year": year_of(doc, meta),
            "identifiers": {"doi": meta.get("doi") or "",
                            "arxiv_id": meta.get("arxiv_id") or ""},
            "pages": doc.get("input", {}).get("pages"),
            "sha256": (doc.get("input") or {}).get("sha256", ""),
            "status": (doc.get("status") or {}).get("state"),
            "sections": [{"title": s["title"], "page": s["page"], "level": s["level"]}
                         for s in (doc.get("sections") or [])][:40],
        })
        for block in doc.get("blocks") or []:
            if block["type"] in ("figure_text", "table_text"):
                continue
            section = ""
            for sec in doc.get("sections") or []:
                if sec["page"] <= block["page"]:
                    section = sec["title"]
            for offset, sent in sentences(block["text"]):
                if len(sent) < 25 or len(sent) > 600:
                    continue
                metrics = hits(sent, METRICS)
                datasets = hits(sent, DATASETS)
                numbers = NUMBER_RE.findall(sent)
                verbs = bool(REL_VERBS.search(sent))
                score = 0
                if verbs:
                    score += 2
                if metrics:
                    score += 2
                if datasets:
                    score += 2
                if numbers:
                    score += 1
                if re.search(r"\bour\s+(model|method|approach|system)", sent, re.I):
                    score += 2
                if re.search(r"\bpropose\b|\bwe introduce\b", sent, re.I):
                    score += 2
                if score < 3:
                    continue
                candidates.append({
                    "id": "s%04d" % (len(candidates) + 1),
                    "doc": doc_id,
                    "page": block["page"],
                    "bbox": sentence_bbox(block, offset, offset + len(sent)),
                    "block_bbox": block["bbox"],
                    "char_start": offset,
                    "char_end": offset + len(sent),
                    "section": section,
                    "text": sent,
                    "hints": {"metrics": metrics, "datasets": datasets,
                              "numbers": numbers[:4],
                              "our_model": bool(re.search(r"\bour\s+(model|method|approach)", sent, re.I))},
                    "score": score,
                })

    candidates.sort(key=lambda c: -c["score"])
    candidates = candidates[:args.max_sentences]

    payload = {
        "schema": SCHEMA,
        "case_id": case.get("case_id") or case.get("caseId") or "",
        "topic": args.topic,
        "documents": documents,
        "vocab": {"metrics": METRICS, "datasets": DATASETS, "tasks": TASKS,
                  "relations": RELATIONS,
                  "entity_types": ["method", "dataset", "metric", "task",
                                   "researcher", "finding", "material"]},
        "sentences": candidates,
        "stats": {"documents": len(documents), "candidates": len(candidates),
                  "pdf_located_by": how},
        "warnings": warnings,
    }
    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, "candidates.json"), "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=1)

    lines = ["# 候选句（供抽取三元组）", "",
             "- 文档 %d 篇 · 候选句 %d 条" % (len(documents), len(candidates)),
             "- 每条都带 `id / page / bbox / section`，抽取结果必须引用 `id`", ""]
    for sent in candidates[:40]:
        lines.append("- `%s` (p%d, %s) %s" % (sent["id"], sent["page"],
                                              sent["section"][:30] or "-", sent["text"][:160]))
    with open(os.path.join(args.out, "candidates.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")

    print(json.dumps({"candidates": len(candidates), "documents": len(documents),
                      "out": os.path.abspath(os.path.join(args.out, "candidates.json")),
                      "warnings": warnings}, ensure_ascii=False, indent=1))
    return 0 if candidates else 3


if __name__ == "__main__":
    sys.exit(main())
