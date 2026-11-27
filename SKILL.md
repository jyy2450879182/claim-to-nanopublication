---
name: claim-to-nanopublication
description: 把论文段落拆成可独立判断真假的原子断言，为每条断言绑定最小证据片段（页码、bbox、字符偏移、原文），并输出可机器读取的 Nanopublication（TriG）与 TSV。Agent 负责拆解，脚本负责证据校验与导出；原文没说的断言进不了结果。当任务要求"拆断言/绑定证据/追溯来源/导出结构化知识单元"时使用。
---

# 断言拆解与 Nanopublication 导出

把"一段结论"变成"一条条能判断真假、能回到原文的断言"：

```
论文段落 ──prepare──▶ 候选句（带 id / page / bbox / 字符偏移）
                        │
                   Agent 拆解：subject / predicate / object + 限定条件
                        ▼
              build：原文校验（实体必须逐字出现）+ 最小证据片段裁剪
                        ▼
        export：nanopubs.trig（断言图 + 来源图 + 发布信息图）+ assertions.tsv
```

## 何时使用

- 要把论文结论拆成原子断言，并给出可核对的证据位置。
- 要输出机器可读的结构（Nanopublication / TriG / TSV）供下游使用。
- 要追溯"这条结论出自哪篇论文、哪一页、哪一句、哪个字符区间"。

不适用：只需要全文解析（用解析类 Skill）；需要回答开放问题（用问答类）。

## 四步流程

```bash
# 1. 解析 PDF，产出候选句（带定位）
python3 scripts/prepare.py --case /input/case.json --out /app/output

# 2. Agent 读 candidates.json，写 assertions.json（格式见下）

# 3. 校验断言 + 裁剪最小证据 + 去重
python3 scripts/build.py --candidates /app/output/candidates.json \
        --assertions /app/output/assertions.json --out /app/output

# 4. 导出 TriG/TSV/摘要，并自检
python3 scripts/export.py   --assertions /app/output/assertions.json --out /app/output
python3 scripts/validate.py --out /app/output
```

## 第 2 步：assertions.json 格式

```json
{
  "assertions": [
    {
      "sentence_id": "s0002",
      "subject": "Transformer", "subject_span": "Our model", "subject_type": "method",
      "predicate": "achieves",
      "object": "28.4 BLEU", "object_span": "28.4 BLEU", "object_type": "measurement",
      "qualifiers": {"metric": "BLEU", "value": "28.4", "dataset": "WMT 2014"},
      "confidence": "high",
      "limitations": "only WMT 2014 English-to-German"
    }
  ]
}
```

| 字段 | 约束 |
|---|---|
| `sentence_id` | 必须来自 `candidates.json` |
| `subject` / `object` | 规范名（落库用）；`subject_span` / `object_span` 是论文里的原文写法（校验用）。省略 span 时直接用 name 校验 |
| `predicate` | 受控词表，见 `reference/predicates.md` |
| `qualifiers` | `achieves` 必须给 `metric` 与 `value`；其余可选 `dataset` / `condition` |
| `confidence` | `high` / `medium` / `low`，表示证据强度而非模型自信 |
| `limitations` | 适用范围（数据集、语言对、模型规模），写进导出 |

**原子性要求**：一条断言只表达一个可判断真假的命题。`object` 不能是整句（以句号结尾会被拒），长度上限 160 字符。

## 输出

| 文件 | 内容 |
|---|---|
| `assertions.json` | 通过校验的断言：assertion / evidence / provenance / confidence |
| `nanopubs.trig` | 每条断言一个纳米出版：`np:Assertion` 图 + `prov:` 来源图 + `dct:` 发布信息图 |
| `assertions.tsv` | 22 列扁平表，供表格工具/下游程序直接读取 |
| `summary.md` | 计数、关系分布、证据粒度、来源完整率、示例 |
| `rejected.jsonl` | 被拒断言与原因（审计用） |
| `candidates.json` | 候选句原始材料（含 hints） |

### evidence 里有什么

```json
{
  "document": "d01", "page": 3, "bbox": [143.9, 489.7, 469.8, 521.5],
  "section": "3.1 Encoder and Decoder Stacks",
  "sentence_id": "s0002",
  "sentence": "（完整句）",
  "quote": "（最小充分片段）",
  "char_start": 0, "char_end": 79,
  "granularity": "clause"
}
```

- `bbox` 是**句子级**：由覆盖该句的行框取并集，不是整段。
- `quote` 默认自动裁剪到"同时包含主语和宾语的最短从句窗口"，`granularity=clause`；无法裁剪时退回整句并标 `sentence`。
- `char_start/char_end` 是 `quote` 在 `sentence` 中的字符区间，`validate.py` 会逐条核对 `sentence[start:end] == quote`。

### provenance 里有什么

`document_id / title / authors / year / doi / arxiv_id / sha256`。

- `year`：优先取首页版权/会议行的年份，否则由 arXiv 编号前缀推断。
- `sha256` 是源 PDF 的哈希，用于"同一篇论文的版本是否变了"。
- 标识符从**清洗前**的首页文本抓取——arXiv 戳记常在页边被当噪声剔除，先抓后剔。

## 校验规则（会被拒绝的情况）

| 情况 | 原因码 |
|---|---|
| `sentence_id` 不存在 | `unknown sentence_id` |
| subject/object 为空 | `empty subject/predicate/object` |
| predicate 不在词表 | `predicate not in controlled vocabulary` |
| `subject_span` 不在句中 | `subject not found in sentence` |
| 非 `achieves` 且 `object_span` 不在句中 | `object not found in sentence` |
| `achieves` 缺 metric/value，或数值不在句中 | `achieves needs qualifiers...` / `metric/value not found in sentence` |
| object 像整句、或过长 | `object looks like a full sentence` / `too long to be atomic` |

全部写入 `rejected.jsonl`，并计入 `stats.assertions_rejected`——不静默丢弃。

## 状态与边界

- `status.state`：`ok`（有通过校验的断言）/ `partial`（有拒绝或无候选）/ `failed`（输入缺失）。
- 扫描件无文字层、加密 PDF：`prepare.py` 记录 warning，断言只覆盖可读文档。
- 复合句拆不开时：保留为一条并在 `limitations` 标注"合取条件"，不硬拆成语义不完整的片段。

## 依赖

Python ≥3.8；PyMuPDF ≥1.23（缺失时降级 pdfplumber → pypdf → pdftotext）。运行期不联网，不写 `/app/output` 之外目录。

## 最小示例

```bash
python3 scripts/selftest.py        # 生成小论文 → prepare → 断言 → build → export → validate
```

`examples/mini/assertions.example.json` 是**示意输入**，其中的 `sentence_id` 只能配合同一次 `prepare` 生成的结果使用。

## 方法与创新

- **断言与证据同一份校验**：实体必须逐字出现在所引句子中，`char_start/char_end` 必须与 quote 对齐——"编造断言"在结构上写不出来。
- **最小证据片段**：按从句窗口自动裁剪，比"整句当证据"更贴近"最小充分"的要求，并保留可复核的字符区间。
- **来源链路完整**：断言 → 句子 → 页码/bbox → 论文 → 年份/标识符/哈希，四跳都可查。
- **受控词表**：16 种谓词，避免自由文本关系导致下游无法聚合。

## 限制

- 只处理句子能直接支撑的断言；需要跨句推理的结论不建断言。
- 图表内数值只在其文字被解析到时才可用（图形本身不识别）。
- 中文论文的谓词映射依赖受控词表的中文触发词，覆盖有限；未做自动翻译对齐。
