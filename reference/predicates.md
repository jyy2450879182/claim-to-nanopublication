# 受控谓词表

16 种谓词，覆盖论文里最常见、且能被单句直接支撑的断言类型。**新增谓词必须同时更新本文件与 `scripts/build.py` 的 `PREDICATES`**，否则校验会拒绝。

| 谓词 | 含义 | 原文触发词（示例） | qualifiers |
|---|---|---|---|
| `achieves` | 取得某指标数值 | achieves / reaches / obtains / reports | `metric`、`value`（必填），`dataset` |
| `evaluated_on` | 在某数据集/任务上评测 | evaluated on / tested on / trained on | `dataset`、`split` |
| `outperforms` | 优于对比方法 | outperforms / surpasses / better than | `margin`、`dataset`、`metric` |
| `uses` | 使用方法/组件/数据 | uses / based on / built on / employs | `role` |
| `part_of` | 是某系统的组成部分 | is part of / is a component of | — |
| `improves` | 相对基线带来提升 | improves / gains / boosts | `relative_to`、`metric`、`value` |
| `reduces` | 相对基线降低某指标 | reduces / lowers / cuts | `relative_to`、`metric`、`value` |
| `causes` | 因果（需实验证据） | causes / leads to / results in | `evidence_type` |
| `correlates_with` | 相关（非因果） | correlates / is associated with | `coefficient` |
| `supports` | 证据支持某结论 | supports / confirms / is consistent with | — |
| `contradicts` | 与某结论冲突 | contradicts / challenges / is inconsistent with | — |
| `is_a` | 类型归属 | is a / refers to / denotes | — |
| `has_property` | 具有某属性/数值 | has / exhibits / is characterized by | `property`、`value` |
| `authored_by` | 作者关系 | 由 `prepare.py` 从元数据生成 | — |
| `published_in` | 发表场所 | published in / appeared at | `venue`、`year` |
| `cites` | 引用关系 | cites / builds upon | — |

## 为什么是受控的

下游要按谓词聚合（"所有 achieves 断言"、"所有优于基线的结论"）。自由文本关系会让聚合失效，也会让"关系方向"无法校验。

## 方向约定

- `outperforms`：**前者优于后者**。原文说 "A outperforms B" 才能写 `A → B`；"B is outperformed by A" 要转成 `A → B`。
- `uses`：**使用者 → 被使用**。
- `causes`：**原因 → 结果**。
- `improves` / `reduces`：**改进方 → 基线**，方向与数值放在 `qualifiers`。

## 反例

| 写法 | 问题 |
|---|---|
| `subject: "本文"` | 不是论文中的实体，无法回到原文 |
| `object: "效果更好"` | 不可判断真假，缺指标与对比对象 |
| `predicate: "related_to"` | 不在词表，且没有证据边界 |
| `object: "（整句结论）"` | 不是原子命题，应以句号结尾被拒 |
