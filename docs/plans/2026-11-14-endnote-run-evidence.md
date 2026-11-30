# 注节证据补充 text note run 判定：最小提案

状态：**Proposed，未实施**。2026-11-14。仅讨论注节证据与 Stage2 类型恢复，不调整长度上限、章域过滤、自动绑定或 GUI。

## 已复现的两层独立断点

第三书原普通草稿 p276 的注 1–4：

- BCA 库存 `_text_note_item` 对 1052 的 1363 字返回 false，1050／1051／1053 通过；`_detect_text_note_runs` 对这四块返回 `runs=[]`。因此原“1200 上限使库存断 run”仅解释这一层。
- `stage2_common._text_note_candidate` 明确不设注文长度上限，不能把同一长度归因外推为 Stage2 的唯一根因。对原 Popo 的只读内存副本，1／2／3 编号均正常，y0=.388/.515/.549，`_note_refs_before=[]`，`_note_run_has_page_note_evidence=false`，`_classify_text_note_runs` 返回 0，四块仍为 text。
- Stage1 idx1757 是 `header`：`Notes to Chapter 4`；idx1752 是同页 `Chapter 4 Three Models of Democratic Meritocracy`。原页顶部确为 Notes to Chapter 4，连续编号注节真实存在，不能按普通编号列表处理。

证据：Kimi run `case289-note-blocks.json`、`case289-note-page-blocks.json`、`case289-stage1-page276.json`、`case289-note-triage/{inventory-run,stage2-run,page_p276}.json/png`。

## 最小提案

在 `_note_run_has_page_note_evidence` 增加一个保守的注节证据来源，而不是降低长度或 y0 阈值：

1. 仅在 Stage1 原始块中存在与页内既有章级标题相吻合的 `Notes to Chapter N` header 时，把该页视为候选注节。章号必须一致；普通 Notes 字样、正文中的 Notes、别的章号、缺 header 或缺章级标题不触发。
2. 注文仍须满足完整连续编号、类型与现有尾界要求。缺失／歧义／来源不完整保持不动作；不依据 header 单独特征批量改型。
3. 原始 header 已被 Popo 过滤，需从既有 Stage1 content_list 构造可选证据映射并显式传入；不得按 y 重排原始块，也不得把缺失原始数据当作无注节。无新映射时旧行为逐字不变。
4. 只恢复有完整证据的注文身份与后续三格式输出，不自动绑定、不过滤跨章候选、不改文字或整树。病例196的章域过滤仍是另一项未批准提案。

## 验证与代价

- 先用上述真实 p276 形状取得 RED，再补正反例：长注不因字数被排除；章号一致且注节证据完整才允许恢复。header 缺失、章号不符、非章级标题、残缺 run、普通编号列表、歧义身份均不动作。
- 跑脚注工具、Stage2 注文、三格式与完整强制链，真实第三书复核默认 BCA 与独立 fresh。不得把候选类型恢复当作绑定完成或注文类闭环。
- 这是新增来源证据及接口语义，不是单行阈值调整。批准前不改生产代码、不批量改型、不写 bindings。源 OCR 重复和病例196的章域过滤分别保留独立处置。
