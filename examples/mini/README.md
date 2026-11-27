# 最小示例（示意数据）

本目录不含二进制 PDF：示例论文由 `scripts/selftest.py` 现场生成，避免把示例文件误当成正式案例。

```bash
python3 scripts/selftest.py     # 生成小论文 → prepare → 断言 → build → export → validate
```

`assertions.example.json` 展示 Agent 第二步该产出的形状，其中：

- 前两条是合法断言（会通过校验并进入 TriG）；
- 第三条故意写了原文没有的 `99.9 F1`，会被拒绝并出现在 `rejected.jsonl` —— 用来演示"编造进不了结果"。

`sentence_id` 只能配合同一次 `prepare.py` 生成的 `candidates.json` 使用，换论文必须重生成。
