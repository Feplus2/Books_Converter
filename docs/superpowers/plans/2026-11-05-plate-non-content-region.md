# Plate Non-Content Region Evidence Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 为 VLM 候选的空白页/装饰边缘提供可审计的 `non_content_region` 处置，不把无来源块的区域误当正文图版，也不以删除、强行配对或重跑 OCR 冒充修复。

**Architecture:** 在现有 `verify(domain_evidence)` 与 `_plate_gate` 内增加窄处置：仅 `image_without_source_block + source_blocks=[] + img_path=None + 合法千分位 bbox` 可进入 `non_content_region`。真实图版仍走 `keep` 和实际图片 hash。原始 metadata、图片和待审记录不改写，证据只说明区域已复核、不是独立正文图版。

**Tech Stack:** 现有 `bca/diagnose_tools.py`、`bca/evidence.py`、BCA `render_page`、unittest、真实 VLM 暂存产物。

**Spec:** `docs/BCA-研发闭环.md` §0/§5.1/§6、`_regress/agent-runs/bca-quality-gates-001/vlm-real-samples/qinhan/p098/vlm/metadata.json`、`_regress/agent-runs/bca-quality-gates-001/vlm-real-samples/izuno/p002/vlm/metadata.json`。

## Global Constraints

- 只有 `record.reason == "image_without_source_block"`、显式 `source_blocks == []`、存在 `img_path` 且其值为 `None`、`sha256 is None`、bbox 为有限数值且 `0<=x0<x1<=1000`、`0<=y0<y1<=1000` 时，才可接受 `non_content_region`。缺任一条件保持 `plate_evidence_pending`。合法 JSON 超大整数也不得抛 `OverflowError`。
- 证据 `kind=pseudo_text`、`action=non_content_region`、真实页图 path+sha256+对应 page、`note` 含 `pairing_reviewed`，并携带与待审记录数值相等的千分位 `bbox`。无来源块允许 `block_id=None`；该动作不得绑定任何实际块 id，其他 pseudo_text 证据仍须精确块 id。同页不同区域不得共用一条证据；接受例外与 pending 都记录实际 bbox。
- 不改原始 metadata、`plate_evidence` 记录、图像或原书结构。接受的是“非内容区域”的处置，不是确认其为图版、删除其记录或豁免其他图片/页。
- 真实图版仍须 `action=keep`、`block_id` 对应 `source_blocks[].block_index`、真实图 path+sha256 与 record hash 相同、`note` 含 `pairing_reviewed`。拒绝页图不得把真实图版也判为非内容。
- 新证据不新增工具、协议、Agent 内核或依赖。实验只在 `_regress`，用户书库只读，不调用 OCR/API、不 commit/push。
- 失败方向一律不动作：错页、错 hash、无 bbox、非法 bbox、错误 source_blocks/reason/img_path、错误块 id、缺 `pairing_reviewed` 均不得放行。

## Review Focus

- 真实书页/照片与 `keep` 仍能正确通过，不因新动作而误拒绝（Task 1/2）。
- p98 右侧空白书页、izuno p2 右下装饰边缘可记 `non_content_region`，不绑定正文块（Task 1/2）。
- 有 source_blocks 的候选、非空 `img_path`、缺失/非法/反向 bbox 不得被当成无内容区域（Task 1）。
- 非 `image_without_source_block` 原因、错页、错 hash、缺 `pairing_reviewed`、误填实际块 id 不得放行（Task 1）。
- 真实 `vlm-hybrid + vlm/` 产物应触发图版门；其他非 Popo `contd` 不可用与 plate 证据审查不得互相放行（Task 2）。

---

### Task 1: `non_content_region` 证据与默认门禁

**Files:**
- Modify: `bca/diagnose_tools.py`（`_evidence_index`、`_plate_gate`）
- Test: `tests/test_bca_diagnose.py`、`tests/test_bca_evidence.py`
- Modify: `bca/README.md`（`verify.domain_evidence` 的动作与边界）

**Interfaces:**
- Consumes: 现有 `checked_page_evidence`、`_match_evidence`、`plate_evidence` 记录与真实页图 artifact。
- Produces: `action=non_content_region`；接受时返回 `plate_non_content_region` 的 `accepted_exception`，而非把区域标为合法 plate。

- [x] **Step 1: 先写失败测试。** 在 `PlateGateTest` 覆盖合法空白/装饰区域接受、实际块 id 拒绝、错误 reason/source_blocks/img_path、缺失或非法 bbox、错页、缺 `pairing_reviewed`。保留现有 keep/hash 正反例。运行 `tests/test_bca_diagnose.py`，确认新断言因动作尚不存在而失败，不通过删反例变绿。

- [x] **Step 2: 最小实现证据入口。** `_evidence_index` 只对 `action=non_content_region` 允许 `block_id=None`，若给出实际块 id 必须拒绝；其他动作仍按原精确块要求。不得让 `None` 成为通用块匹配通配符。

- [x] **Step 3: 实现 `_plate_gate` 的窄分流。** 仅 Global Constraints 指定的记录可匹配 `non_content_region`。校验 bbox 的数值、有限性、顺序与千分位范围；页图 path/hash/page 由共享 helper 校验，note 必须含 `pairing_reviewed`。接受时记 `plate_non_content_region`，其他情况保留 pending，不删除 metadata 或记录。

- [x] **Step 4: 运行相关测试并检查失败方向。** `tests/test_bca_diagnose.py`、`tests/test_bca_evidence.py`、`tests/test_bca_contract.py`、`tests/test_bca_pseudo_text.py`。同时验证有效 `keep`、错误 artifact hash、缺来源块与非内容区域不会互相放行。

- [x] **Step 5: 独立评审。** 提供实际 diff、RED→GREEN、动作/反例清单。评审通过后才能进入真实页证据；若评审要求删块、直接修改原 metadata 或降低 hash/页码要求，不得照做。

### Task 2: p98 与伊豆 p2 的真实证据、验收与文档

**Files:**
- Create only in `_regress/agent-runs/bca-quality-gates-001/plate-non-content-region/`: 页图、证据 JSON、探针与报告
- Modify: `FIXLOG.md`、`HANDOFF.md`、`wiki/03-verification.md`、`docs/BCA-收敛看板-2026-11-01.md`

**Interfaces:**
- Consumes: Task 1 的 `non_content_region` 与现有 `_plate_gate`、两本样本原始 `source_pdf`、metadata、图片。
- Produces: 两本样本的可重放证据与 `plate-gate-after.json`；不修改原始 `plate-gate.json` 或 metadata。

- [x] **Step 1: 用真实 `source_pdf` 裁剪待审区域。** p98 `[513.3,137.0,895.0,491.1]/1000`、izuno p2 `[861.7,667.4,1000.0,942.4]/1000`，以 `render_page` 写到任务 `run_dir`。逐张亲读：右侧空白书页、右下装饰边缘。复制原始 `p0097_0.png`/`p0001_0.png` 到 run_dir 用作 keep 证据，保持 hash 与 metadata 一致。

- [x] **Step 2: 构造并实际调用证据门。** 每页真实图版用 `keep`（对应 `block_index=0`、图片与 record hash 一致）；多余区域用 `non_content_region`（`block_id=None`、对应页 crop+sha256、精确 bbox、note 含 `pairing_reviewed`）。断言没有 `plate_evidence_pending` 未决，且每个非内容处置都有 `plate_non_content_region` accepted exception。不得只手写 accepted=true。原真实图版为 pending_review，只保留 info，不消费 keep；另用明确标注的暂存副本进入 pending_evidence 验证有效 keep 与反向探针，不改原记录。

- [x] **Step 3: 验收真实输出。** 保存 `plate-gate-after.json`，亲读两页的 crop、真实图版与接受记录。明确 `plate` 域可接受不等于 `contd` 的裸 `vlm` 模型可用，也不等于整本 EPUB/verify 通过。运行根 AGENTS 强制链与全 BCA 测试面，记录任何既有失败。

- [x] **Step 4: 独立评审与文档收尾。** 审查真实 `source_pdf`、crop、hash、路径、证据动作和原记录未变性。登记 FIXLOG 下一病例，更新当前 HANDOFF/wiki/看板。不得宣称 12/12 正例、75 正常版式或 OCR 类问题收敛；p98/p2 只证明这一处置路径成立。

- [x] **Step 5: 保留原始证据并清理临时文件。** 保留原始 metadata、旧 gate、r0 证据和真实 crop；不得删除反例或覆盖旧结果。无需提交 commit；仅清理本 Agent 新建且不再需要的工作文件，原始输入和证据必须保留。
