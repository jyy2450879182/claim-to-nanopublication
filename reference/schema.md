# 数据格式

坐标单位为 PDF 点，`bbox = [x0, y0, x1, y1]`，原点左上；页码从 1 开始（物理页）。

## candidates.json（prepare.py 产出）

```json
{
  "schema": "nanopub/candidates/1.0",
  "documents": [{
    "id": "d01", "path": "...", "title": "...", "authors": ["..."],
    "byline": {"page": 1, "bbox": [...], "quote": "..."},
    "year": 2017, "identifiers": {"doi": "", "arxiv_id": "1706.03762"},
    "pages": 15, "sha256": "...", "sections": [{"title": "...", "page": 2, "level": 1}]
  }],
  "sentences": [{
    "id": "s0002", "doc": "d01", "page": 1,
    "bbox": [143.9, 489.7, 469.8, 521.5],
    "block_bbox": [143.6, 413.3, 469.8, 576.1],
    "char_start": 0, "char_end": 122,
    "section": "Introduction", "text": "...",
    "hints": {"metrics": ["BLEU"], "datasets": ["WMT 2014"], "numbers": ["28.4"], "our_model": true},
    "score": 9
  }]
}
```

要点：

- `bbox` 是**句子级**（覆盖该句的行框并集），`block_bbox` 是整段，保留以便对照。
- `char_start/char_end` 是句子在段落文本中的字符区间。
- `hints` 只是提示；实体类型与关系方向必须由 Agent 判断。

## assertions.json（build.py 产出）

```json
{
  "schema": "nanopub/assertions/1.0",
  "case_id": "...",
  "predicates": {"achieves": "方法/系统取得某指标数值", "...": "..."},
  "assertions": [{
    "id": "np:02b2b0d2835b2fbc",
    "assertion": {
      "subject": {"name": "Transformer", "type": "method", "span": "Our model"},
      "predicate": "achieves",
      "object": {"name": "28.4 BLEU", "type": "measurement", "span": "28.4 BLEU"},
      "qualifiers": {"metric": "BLEU", "value": "28.4", "dataset": "WMT 2014"}
    },
    "evidence": {
      "document": "d01", "page": 1, "bbox": [...], "section": "...",
      "sentence_id": "s0002", "sentence": "（完整句）", "quote": "（最小片段）",
      "char_start": 0, "char_end": 79, "granularity": "clause"
    },
    "provenance": {
      "document_id": "d01", "title": "...", "authors": ["..."], "year": 2017,
      "doi": "", "arxiv_id": "1706.03762", "sha256": "..."
    },
    "confidence": "high",
    "limitations": "only WMT 2014 English-to-German"
  }],
  "stats": {"documents": 1, "candidates": 47, "assertions_kept": 4,
            "assertions_rejected": 1, "duplicates_merged": 0},
  "status": {"state": "ok", "reasons": []}
}
```

`id` 由 `document + sentence_id + subject + predicate + object` 的 SHA-1 生成：同一断言重复抽取时 ID 稳定，便于增量与去重。

## nanopubs.trig

每条断言三个命名图：

```trig
ex:np-<hash> {                      # 断言图
  ex:assertion-<hash> a np:Assertion ;
    ex:subject "Transformer" ; ex:subjectType "method" ;
    ex:predicate "achieves" ;
    ex:object "28.4 BLEU" ; ex:objectType "measurement" .
}
ex:np-<hash>_prov {                 # 来源图
  ex:assertion-<hash> prov:wasDerivedFrom ex:doc-d01 ;
    ex:quote "..." ; ex:page 1 ;
    ex:bbox "143.9,489.7,469.8,521.5" ;
    ex:charStart 0 ; ex:charEnd 79 ;
    ex:documentSha256 "..." .
}
ex:np-<hash>_pubinfo {              # 发布信息图
  ex:np-<hash> a np:Nanopublication ;
    np:hasAssertion ex:assertion-<hash> ;
    np:hasProvenance ex:np-<hash>_prov ;
    dct:creator "literature-nanopub skill" ; dct:created "..." ;
    ex:sourceTitle "..." ; ex:sourceYear 2017 ;
    ex:doi "" ; ex:arxivId "1706.03762" ; ex:confidence "high" .
}
```

`export.py` 会做结构自检（括号配平、前缀声明、存在 `np:Nanopublication`）；`validate.py` 会再检查一次。

## assertions.tsv（22 列）

```
id  subject  subject_type  predicate  object  object_type  metric  value  dataset
document  page  bbox  char_start  char_end  quote  title  authors  year
doi  arxiv_id  confidence  limitations
```

制表符分隔，无引号包裹；字段内的制表符/换行已在导出时替换为空格，保证一行一条。

## rejected.jsonl

```json
{"index": 4, "sentence_id": "s0002", "subject": "Transformer",
 "predicate": "achieves", "object": "99.9 BLEU",
 "reason": "metric/value not found in sentence"}
```
