# BCA Footnote Evidence and OCR Comparison Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 复算脚注未绑根因、消除“绑定成功但渲染忽略／低覆盖仍通过”的口径缺口，并用同页切片 OCR 对照决定下一阶段应增强输入还是页图求证。

**Architecture:** 先用现有 Stage 1/popo/binding 证明责任层，再做同 PDF、同页、只换 Stage 1 引擎的单变量实验。页图是 marker 真值；任何引擎多出的编号都不能自证正确。并行补齐只读审计，绑定与渲染契约不一致时选择失败不动作。

**Tech Stack:** 现有 MinerU 缓存、`unlimited_ocr`、`vlm`、BCA footnote tools、PyMuPDF、unittest。

**Spec:** `docs/BCA-研发闭环.md`、`docs/BCA-修复边界与责任分层.md`、`_regress/agent-runs/bca-review-fix-001/qinhan/REPORT.md`

## Global Constraints

- 不整本重跑，不用 `--max-pages` 假装限制 Stage 1；每个选中原书页单独切片、独立 workdir，不调用 Stage 2/3。
- 不覆盖旧缓存，不使用 `--skip-mineru` 的跨引擎回退；实验输出只在 `_regress/agent-runs/bca-footnote-ocr-001/`。
- 首轮比较现有 MinerU 基线、Unlimited-OCR、VLM。MinerU 4.0 未接入主链路，不通过 `MINERU_MODEL=standard` 冒充 4.0；确需本地 4.0 时另立适配实验。
- 密钥只由现有配置或用户授权入口提供，不输出、不写入日志；外部调用失败如实记录，不切换秘密端点绕过。
- 引擎输出不是 marker 真值；全部 10 页必须页图亲读，检查漏号与虚增号。
- 本计划不自动换默认 OCR 引擎，不宣布脚两类已收敛，不 commit/push。

## Review Focus

- 秦汉 Stage 1 已缺号，不能误修成 BCA 算法问题：Task 1 必须复算并保留原始证据。
- 非连续页拼一份 PDF 会破坏原页映射：Task 3 必须一页一 PDF并保存 original_page。
- VLM 可能补出不存在的 marker：Task 4 必须同时算 precision/recall 并亲读页图。
- text 型注文 bind 后渲染静默忽略：Task 2 必须在写入口失败，不扩大渲染语义。
- `unbound_by_cause` 不能变成新的“解释后即自动通过”：Task 2 只提供证据，Task 5 仍需明确后续处置。

---

### Task 1: 脚注跨书基线与责任层复算

**Files:**
- Create: `_regress/agent-runs/bca-footnote-ocr-001/scripts/build_baseline.py`
- Create: `_regress/agent-runs/bca-footnote-ocr-001/baseline/baseline.json`
- Create: `_regress/agent-runs/bca-footnote-ocr-001/baseline/PAGE-READING.md`

**Interfaces:**
- Produces: `baseline.json` 含 qinhan/baci/defend 的 bound、unbound、cause、Stage1-vs-popo 编号缺失和源哈希；`selected_pages` 恰好 10 页，覆盖无号、错号、混排和正常页。

- [ ] **Step 1: 复算秦汉 456/244 与 Stage1 缺号**

验证 17 无候选、223 仅跨页、4 同页未写及 228/244 与同页注文编号相关；若数据版本不同，保存实际结果并解释，不强行追平历史 227。对照 Stage1 775 条中无开头编号数量与 popo 791 条数量。

- [ ] **Step 2: 复算正例与负例**

记录 baci 146/0、defend 139/54、hanyu 列表编号负例、无 binding 的 hanyu/liuqing/izuno 回归基线；无法从原始产物确认的数字标 unknown。

- [ ] **Step 3: 选 10 页并亲读**

选择恰好 10 页：同页注文缺号至少 3 页、注文编号与正文 marker 不符或编号 regime 混排至少 3 页、正常对照至少 1 页，其余从 244 未绑难例中补足。PAGE-READING 逐页记录正文 marker、注文开头编号、续注、混排和不可判定处，作为 OCR precision/recall 真值。

### Task 2: 审计原因分类与 text-target 失败闸门

**Files:**
- Modify: `bca/footnote_tools.py`
- Modify: `exam/footnote_link_audit.py`
- Test: `tests/test_bca_footnote_tools.py`
- Test: `tests/test_stage3_footnote_bind.py`
- Test: `tests/test_stage3_footnote_bind.py`（`TestExamFootnoteLinkAudit`）

**Interfaces:**
- Produces: `footnote_audit.counts.unbound_by_cause={low_conf,candidate_available,no_page_footnote,notes_unnumbered,number_mismatch,no_candidate}`（六类互斥，和=未绑总数；fix round 1 增补 `candidate_available` 承接「已有候选尚未绑定」，原五类不能准确表达）；`counts.unbound_page_numbering={no_page_footnote,notes_unnumbered,number_mismatch,same_number_numbered}` 为与六类正交的页级编号旁轴（对照 Task 1 baseline 的 16/73/155，不参与分区）；`unbound_markers_with_candidates` 在 report_unbound=all 时仍正确；text 型目标在 bind 校验期明确拒绝。
- 分区规则：`low_conf` 仅同页候选全 low；仍有候选（同页或跨页，含 high）归 `candidate_available`；无候选且无 page_footnote 才 `no_page_footnote`；无候选且整页注文均无号才 `notes_unnumbered`；无候选且有号但无同形严格匹配才 `number_mismatch`；无候选但同页确有同形同号注文（含列表编号跳过）才 `no_candidate`。`candidate_available` 只是处置提示：不是自动绑定，也不豁免未绑 marker。

- [ ] **Step 1: 写失败测试**

覆盖 report_unbound=all/with_candidates 两种模式、六类原因（其中编号问题须区分“整页注文丢号”和“有号但不符”，并覆盖“有 high 候选未绑”与“真无候选”两条正反例）、页级编号旁轴、text 型目标整批拒绝且 bindings 文件不变；无 binding 的现有渲染行为保持。另加 p15 反例：同页唯一 low 候选在 `max_candidates=5` 时不得被 5 条跨页 medium 候选挤到消失，且 `max_candidates=1` 仍返回最强首候选。

- [ ] **Step 2: 实现最小审计与写闸门**

原因分类只根据现有证据，不用文本猜测补配。候选排序／截断必须保留同页证据的可见性，不能让跨页 medium 占满 cap（保位替换只从第二位起，不动首候选）；不改变 high/medium/low 的语义和绑定决策。text target 在消费层扩展前不得再“写成功但静默忽略”。`exam/footnote_link_audit` 增加可选 `min_coverage`，默认 None 保持旧判定；报告覆盖率与未绑原因，但不自动把原因当豁免。exam 的编号口径复用 `bca.footnote_tools`（`_note_leading`/`_marker_key`/`_marker_occurrences`/`_occurrence_flags`，含块首与紧邻圈码少报守卫），不另写第三套；exam 无候选层，只报 data-side 4 类（`no_page_footnote/notes_unnumbered/number_mismatch/same_number_unbound`），不复制 `low_conf`/`candidate_available`/`no_candidate`。

- [ ] **Step 3: 运行通过**

Run: footnote tools、stage3 footnote bind、相关 exam 测试及 `test_bca_contract.py`
Expected: 全部 PASS。

### Task 3: 同页切片 OCR 单变量对照

**Files:**
- Create: `_regress/agent-runs/bca-footnote-ocr-001/scripts/run_ocr_comparison.py`
- Create: `_regress/agent-runs/bca-footnote-ocr-001/pages/page-XXX.pdf`
- Create: `_regress/agent-runs/bca-footnote-ocr-001/runs/<engine>/page-XXX/`
- Create: `_regress/agent-runs/bca-footnote-ocr-001/evidence/ocr-raw-metrics.json`

**Interfaces:**
- Consumes: Task 1 的 `selected_pages` 与原书只读 PDF。
- Produces: 每页每引擎 `{original_page,engine,notes,numbered_notes,body_markers,elapsed_ms,error,source_hash}`；每页独立缓存，无 Stage2/3。

- [ ] **Step 1: 物理切片**

用 PyMuPDF 对 10 个 original_page 各生成一份单页 PDF，保存源 PDF 与切片哈希。绝不把非连续页合成一份后按切片页码比较。

- [ ] **Step 2: 跑现有 MinerU 基线**

只在这些单页上调用 `get_provider("mineru").parse(...)`，验证当前引擎与历史 Stage1 的缺号形态是否一致；输出独立目录。失败不阻止其它引擎，但需记录。

- [ ] **Step 3: 跑 Unlimited-OCR 与 VLM**

Unlimited 用 `get_provider("unlimited_ocr").parse(...)`；VLM 用 `VlmProvider.parse(..., start_page=0, end_page=1)`，每页全新 workdir，避免 SQLite 跳过。记录原始派生 content_list、耗时和错误；不修改产品代码来“改善”结果。

### Task 4: 页图真值评分与路线裁决

**Files:**
- Create: `_regress/agent-runs/bca-footnote-ocr-001/scripts/score_ocr.py`
- Create: `_regress/agent-runs/bca-footnote-ocr-001/evidence/ocr-score.json`
- Create: `_regress/agent-runs/bca-footnote-ocr-001/REPORT.md`

**Interfaces:**
- Produces: 每引擎 `marker_precision/marker_recall/numbered_note_recall/content_loss/false_markers` 与逐页证据；下一阶段分支 `input_upgrade_candidate` 或 `page_evidence_required`。

- [ ] **Step 1: 用同一尺子计算指标**

统一按 original_page、注文首部 marker、正文 marker 与 Task 1 页图真值比较；VLM 合成 bbox 不做几何评分。多出的编号计 false marker，不能当作召回提升。

- [ ] **Step 2: 亲读全部 10 页对照输出**

核查漏号、错号、虚增号、footer 误归类和正文缺失；任何内容差异不能仅用“数量更多”判优。

- [ ] **Step 3: 裁决下一阶段**

只有当引擎在页图真值上 recall 提升且 precision 不降低、无未解释正文损失时，才列为 input_upgrade_candidate，并另写 ADR/扩大回归；否则进入 page_evidence_required，设计 `footnote_page_check` 与复核门禁。MinerU 4.0 是否值得另测必须根据本结果说明，不预设。

### Task 5: 回归与后续闭环计划

**Files:**
- Modify: `FIXLOG.md`
- Modify: `HANDOFF.md`
- Modify: `docs/BCA-收敛看板-2026-11-01.md`
- Create: `docs/superpowers/plans/2026-11-05-bca-footnote-next.md`

**Interfaces:**
- Produces: 下一阶段精确 playbook/算法/默认门禁计划，区分输入升级与页图求证，不再以 65% 覆盖配“pass”。

- [ ] **Step 1: 跑相关验证链**

Run AGENTS 指定 stage3 footnote/export、BCA footnote/contract、exam 相关测试；真书 baci/defend 保持绑定结果，hanyu/liuqing/izuno 无 binding 产物不变。

- [ ] **Step 2: 更新证据与状态**

HANDOFF 只能写“根因与通用审计已实现 / OCR 对照完成”，不能写脚两类闭环候选，直到后续 playbook、默认门禁和跨书验证完成。

- [ ] **Step 3: 写后续计划并自审**

后续计划必须含：高/中置信处置、未绑页图复核、默认验收门、跨书正负例、内容守恒和实际成本。若 OCR 无提升，不得把“原因已分类”当成问题已解决。
