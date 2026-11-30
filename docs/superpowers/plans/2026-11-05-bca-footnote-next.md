# BCA Footnote Next Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在现有 30 工具与 Loop v0 边界内，补齐嵌套注文的默认漏映射门禁、合法共享注的真书证据和漏号页图恢复链，而不把高置信样例或绑定数量误称为脚註类闭环。

**Architecture:** 先由 `footnote_audit` 对 Stage 1 嵌套字段做只读全量对账，再由默认 `verify` 消费发现；恢复只走现有 `popo_insert`、`popo_update`、`footnote_bind` 与快照／渲染链。合法共享注按每个 claimant 的实际物理页举证；漏号按已裁决的 `page_evidence_required` 路线处理，不预设换 OCR，不重写 Agent 内核。

**Tech Stack:** Python 3.13、`unittest`、PyMuPDF、BeautifulSoup、现有 `bca`／`bca_agent`／Stage 1–3 代码与 `_regress` 隔离副本；不新增依赖。

**Spec:** `docs/BCA-研发闭环.md`、`docs/BCA-脚注映射-挂账.md`、`docs/superpowers/plans/2026-11-05-bca-footnote-evidence-ocr.md`

## Global Constraints

- 正式工具面保持 **30 个**，不新增 Agent 内核、GUI、DSH 或依赖；ADR-0001 继续 **Proposed**，不改正式宿主路线。
- 只写 `_regress` 暂存副本；`D:/My_Library` 既有内容只读，不读取或打印密钥，不执行 git commit/push。计划模板中的 commit 步骤由用户的明确禁止覆盖，统一省略。
- 每个写操作先 dry-run、显式快照、all-or-nothing，再 apply；原 Stage 1、原正文和非目标 bindings 不得被改写。失败方向一律是“不动作”，不能靠删 pending、解绑或豁免凑通过。
- 不自动处理 low/medium、共享注或 text 目标；唯一 high 自动策略不扩权。low 的证据驱动写操作只能由开发端 coding Agent 在已核页图后执行，不能升级为 Loop 自动猜测。
- OCR 的既有裁决是 `page_evidence_required`：VLM 编号召回提升伴随正文改写，MinerU 首号未提升，Unlimited 当时缺凭据、MinerU 4.0 未接入。本计划不默认调用新 OCR／模型；确需外部调用时另行取得用户授权并限定页与预算，未执行不得写成通过。
- 每轮先 RED 后 GREEN，保留反例、原始错误版本和 hash；必须亲读实际 EPUB／MD／TeX 与 nav，不能把 QC、链接数量或 `real_loss=0` 单独当作语义正确。
- 同步 FIXLOG、HANDOFF、`wiki/03-verification.md`、收敛看板及受影响工具文档；只有满足 `docs/BCA-研发闭环.md` §6.1 的全部条件才写“本轮闭环候选”，后续 ≥2 本新书无需手工兜底才谈“类问题已收敛”。

## Review Focus

- 空项、非字符串、同字段重复文本及父块缺失／错型可能让 `.fn` 被压缩、错绑或漏报：Task 1 Step 1 必须用原始索引、逐字内容和父类型反例钉住。
- 缺 Stage 1、过期 18／20 计数或 cap 截断可能形成“零漏映射”假象：Task 1 Step 1/4 必须失败关闭并重算全量，Task 2 Step 1 必须拒绝陈旧计划。
- 合法共享注与“同号错绑”不能只靠 note_id 或块起始页区分：Task 3 Step 1–3 必须逐 claimant、逐实际页、逐 marker 验证，缺一项不得接受。
- 漏号恢复可能误改原文、选 text 目标或把 low 伪升 high：Task 4 Step 1–3 必须限制源字更正 diff 和 low/page_footnote 路径；替换错误字符的损失不得写成 0。
- 新增原文、旧 bindings、跨代产物和真实删除可能混淆：Task 2 Step 3、Task 4 Step 3、Task 5 Step 1 必须做同代码 A/B、非目标 hash 与三格式亲读，不能沿用旧基线或把 added 当 loss。

---

## 已核实起点与旧任务处置

- `footnote_high_confidence_bind` 已存在并通过 21 项 Agent＋34 项契约测试；唯一 high 策略、失效映射重建、章末分类守卫、共享注逐 claimant 门禁及嵌套注文映射均已实现并有独立评审，**不重复立项**。
- 嵌套注文当前能力只是窄能力＋样例：秦汉 21 个非空字段／22 段，已恢复 4 段、缺 18 段；baci 20 个非空字段／21 段，已恢复 1 段、缺 20 段。当前 38 个缺失值均无同字段重复文本或缺父块；执行时仍须重算，不能把此计数当永久常量。
- defend／born／izuno 的嵌套字段为 0，可作负例；当前复核的五本暂存书均没有现成 `note_block_id` 多源绑定候选。合法共享注必须另找证据，不能用合成 fixture 冒充真书正例。
- 旧文件中的 Task A–F 多数已实施，证据保留在 FIXLOG／HANDOFF 和对应 `_regress` 目录；本文件自本次更新起只驱动下述剩余脚註任务。影印、完整连续性、前后页覆盖与 DSH 不并入本计划，避免一份计划混杂多个子系统。

### Task 1: 嵌套注文的全量漏映射审计与默认门禁

**Files:**
- Modify: `bca/footnote_tools.py`（`footnote_audit`）
- Modify: `bca/diagnose_tools.py`（`_footnote_gate`）
- Test: `tests/test_bca_footnote_tools.py`
- Test: `tests/test_bca_diagnose.py`
- Test: `tests/test_bca_contract.py`
- Create: `_regress/agent-runs/bca-footnote-next-001/nested-gate/audit.py`
- Create: `_regress/agent-runs/bca-footnote-next-001/nested-gate/nested-restore-plan.json`

**Interfaces:**
- Consumes: Stage 1 `image_footnote`／`table_footnote` 数组，Popo 的精确 `source_id=<book>:<idx>.fn<原索引>`、父块 `source_id` 和 `image` 引用；不改用文本相似度。
- Produces: `findings[].kind="nested_note_unmapped"`，字段含 `note_type/source_id/parent_source_id/parent_block_id/page/content/reason`；`counts.nested_unmapped_total` 为 cap 前全量。`reason` 限定为 `missing_binding/wrong_parent/wrong_type/missing_parent/parent_type_mismatch/ambiguous_parent/ambiguous_content/invalid_value`。
- `parent_block_id` 仅在唯一、同类型真实父块存在时为整数，否则为 `null`；空串／`None` 不占索引，非字符串非空值报 `invalid_value`。同字段重复文本不妨碍 convert 按索引映射，但无现成映射时恢复须报 `ambiguous_content`，不能猜 `.fn`。
- `verify` 对可唯一恢复的 `missing_binding` 给 `required_action=["nested_note_restore"]`，对唯一父块下的 `wrong_parent` 给 `nested_note_relink`，其余给 `nested_note_source_review`；恢复后重扫消除对应 finding。Stage 1 不可用或审计被 cap 截断必须失败，不得返回嵌套漏映射为 0。

- [x] **Step 1: 写失败测试**

新增 `NestedFootnoteAuditTest` 与 `NestedFootnoteGateTest`，至少固定以下断言：

```python
# 原数组 ["", "瓦文"] 的 source_id 必须是 book:0.fn1，不得压缩为 fn0。
# 两个不同索引的嵌套注文保留各自类型；table_footnote 不得挂到 image。
# 缺父块、重复父块、父块错型、同字段重复文本均不得生成可自动恢复计划。
# 空数组/空串不出 finding；非字符串非空值报 invalid_value。
# 缺 Stage 1 不得得到 nested_unmapped_total == 0。
# 有映射时无 finding；无嵌套字段的旧书返回 nested_unmapped_total == 0。
# 已有 fn source_id 但 image 指向错误父块时必须报 wrong_parent，不得算成功。
# 另一种 *_footnote 块不得冒充期望 note_type；wrong_type 只能 source_review。
# 默认 verify 对缺失唯一映射给 nested_note_restore，错型/歧义给 nested_note_source_review。
```

- [x] **Step 2: 运行 RED**

Run: `PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -m unittest tests.test_bca_footnote_tools.NestedFootnoteAuditTest tests.test_bca_diagnose.NestedFootnoteGateTest -v`

Expected: FAIL，因为当前审计没有 `nested_note_unmapped`／`nested_unmapped_total`，默认门禁也不会给出上述 action。

- [x] **Step 3: 实现只读审计与默认消费**

在现有 `footnote_audit` 内对账，不新增工具，不自动改块。只有精确嵌套 source_id、预期 note_type 与正确 image 父引用同时成立才算已映射；caption、相似文本或错父块不能顶替。`verify` 只消费审计发现，不把 source 字段本身当作恢复成功的证明。保持既有 findings、bindings 和 30 工具契约兼容，必要时只补充契约字段说明。

- [x] **Step 4: 运行 GREEN 与真书只读对账**

Run: 上述 RED 命令，再跑 `tests.test_bca_footnote_tools tests.test_bca_diagnose tests.test_bca_contract tests.test_convert_rules`。

Expected: 全部 PASS；`nested-gate/audit.py` 对当前隔离数据输出秦汉 18、baci 20，defend／born／izuno 为 0，并产生 38 条 `restorable`、0 条歧义的 `nested-restore-plan.json`；若输入已变则保存新计数和差异，不强追 18／20。两本输入 hash 不变。

- [x] **Step 5: scoped 只读评审**

核对索引、类型、重复文本、缺父块、cap、Stage 1 缺失与默认 action；有 Important 先回到 Step 1，未关闭不得进入全量恢复。

### Task 2: 用现有安全链完成两书嵌套注文恢复与三格式回归

**Files:**
- Create: `_regress/agent-runs/bca-footnote-next-001/nested-restore/prepare_restore.py`
- Create: `_regress/agent-runs/bca-footnote-next-001/nested-restore/apply_restore.py`
- Create: `_regress/agent-runs/bca-footnote-next-001/nested-restore/verify_restore.py`
- Create: `_regress/agent-runs/bca-footnote-next-001/nested-restore/evidence/{baseline,page-images,apply,compare,rollback}/`
- Modify only if a new defect is proven first: `bca/mutate_tools.py`
- Test only with that defect: `tests/test_bca_mutate_tools.py`

**Interfaces:**
- Consumes: Task 1 的 `nested-restore-plan.json` 与 scoped 评审结论。
- Produces: 每条恢复 `{stage1_idx,field_index,source_id,parent_id,type,content,page,evidence_hash}`；六文件基线、dry-run/apply、三格式对照、verify、回滚及未恢复清单。优先复用 `popo_insert`，不写旁路 JSON 脚本。

- [x] **Step 1: 复核计划并逐页读证据**

按原始 `source_id` 找父块，禁止 `idx+1` 猜父 id。对待恢复 38 段逐一读取对应原 PDF 页图并记录 hash；确认原文、字段类型及父块关系，不能用 source 字段自证真伪。模糊、错号、OCR 噪声或归属存疑者移入 `needs_review`，不进入 apply。若计划不是当前 hash 或父块不唯一，整批停止。

- [x] **Step 2: dry-run、显式快照与受控 apply**

每项 `set.type` 保持原嵌套类型，content 逐字等于字段值，`position.after_id=真实父块id`；同父多条按原数组顺序。先核对 dry-run 的 `.fn`、source_label、image 和顺序，再分别对两书 structure／popo／bindings／EPUB／MD／TeX 拍快照并 apply。任何一项错误整批不写；不重复插入已存在的 5 条样例。

- [x] **Step 3: 三格式、内容守恒与默认门禁复验**

重渲 EPUB／MD／TeX，逐条检查图／表后注文位置与同父顺序，读 nav 并检查链接。断言原块删除新增后逐字段相同、377／152 bindings hash 不变、原文字无未解释损失；新增原文须逐条对应 Stage 1，不把 `real_added` 误报为丢失。默认 `nested_note_unmapped` 应清零或只剩逐条挂账，秦汉其他 454、baci 其他 21 个未决不能因本任务增加或冒充减少。QC 既有红灯保留。

- [x] **Step 4: 派生回滚与 scoped 评审**

在派生副本恢复六文件并核 hash，真实暂存书保持修复后状态。评审重点查是否有重复恢复、错父块、原块被改、caption 化、用计数代替亲读；Important 未关闭则本任务不通过。

### Task 3: 取得合法共享注的跨书真书正例并验证逐 claimant 门禁

**Files:**
- Test: `tests/test_bca_diagnose.py`
- Test: `tests/test_bca_evidence.py`
- Create: `_regress/agent-runs/bca-footnote-next-001/shared-positive/discover_shared.py`
- Create: `_regress/agent-runs/bca-footnote-next-001/shared-positive/verify_shared.py`
- Create: `_regress/agent-runs/bca-footnote-next-001/shared-positive/{selection,evidence,verify}/`
- Modify only after a reproduced gate defect: `bca/diagnose_tools.py`、`bca/evidence.py`

**Interfaces:**
- Consumes: 现有 `note_multi_source`／`marker_slots`、`footnote_shared` 证据契约和真实 bindings；不自动创建 low/medium 映射。
- Produces: 每个 claimant `{block_id,marker,note_block_id,actual_marker_page,page_image,sha256,note_number_status}`；`verify(domain_evidence=[kind=footnote_shared,action=shared_note,...])` 的逐 claimant 接受／拒绝证据。找不到两本合法样例时输出 `not_found`，不得伪造完成。

**只读预调查（2026-11-06，未启动实施）**：已扫描16个明确真实工作区，138组多源绑定全在秦汉历史数据，其它受检书没有现成多源组。qinhan note223 已核 p61/p62：p61《孟子·尽心下》支持直接引文，p62辛俞故事却对应《国语·晋语八》（id227），该多源组是错绑而非合法共享。minfa p181 的②完整来源与③“同上注”是独立编号条目，也不能合并。当前未找到至少两本合格正例，证据 `_regress/agent-runs/bca-footnote-next-001/shared-positive/not-found.json`；这是受检范围内的 not_found，不是宣称共享注不存在，也未对138组逐组亲读。

- [x] **Step 1: 先运行并补齐门禁反例**

现有合法逐 claimant、同块多 marker、缺 marker、编号 mismatch、实际页不符均须有测试。合法无号共享可以凭逐 claimant 页图接受；编号 mismatch 不得豁免；仅一条 claimant 证据不能清整组。若发现新缺口，先写 RED 再最小修复；若现有测试已覆盖，不新增重复生产代码。

- [ ] **Step 2: 只读寻找至少两本合法共享注**

在隔离语料中找同一 page_footnote 被至少两个真实 marker 引用的实例。每个 claimant 都必须在页图上指向同一注文；编号 match 或确属无号共享，text 目标、编号 mismatch、只凭同号／同前注字样／块起始页者排除。保存原 PDF、页图、binding 和每 claimant 的 hash，记录实际物理页而非只读块 page。现有五本无候选只能作为阴性事实，不能据此宣布“共享注不存在”。

- [ ] **Step 3: 逐项提交 verify 并做缺失对照**

按 `kind=footnote_shared, action=shared_note` 提交每项证据；同块多 claimant 必须带对应 marker。先证明证据齐全时接受，再移除任一 claimant 或替换实际页／hash，必须回到 pending。若找不到至少两本，保留 `not_found` 和搜索范围，Task 3 不标完成，也不用 fixture 代替真书。

- [ ] **Step 4: 独立核页与边界登记**

评审至少逐条复核两个 claimant 的实际页与注文归属，区分“合法多对一”与“同号错绑”。只证明所读实例；共享注门禁即使获批，也不等于脚两类闭环。

### Task 4: 按 page_evidence_required 恢复两本书的真实漏号

**Files:**
- Modify after reproduced source-engine defect: `bca/context.py`
- Test only if existing tools are deficient: `tests/test_bca_footnote_tools.py`、`tests/test_bca_mutate_tools.py`、`tests/test_bca_contract.py`
- Create: `_regress/agent-runs/bca-footnote-next-001/marker-recovery/select_cases.py`
- Create: `_regress/agent-runs/bca-footnote-next-001/marker-recovery/apply_cases.py`
- Create: `_regress/agent-runs/bca-footnote-next-001/marker-recovery/verify_cases.py`
- Create: `_regress/agent-runs/bca-footnote-next-001/marker-recovery/{selection,evidence,apply,compare,rollback}/`

**Interfaces:**
- Consumes: 当前 `verify` 的 `unbound_marker`、真实未引用注文和原 PDF；不使用 OCR 数量当 marker 真值。
- Produces: 每例 `{book,marker_block_id,actual_marker_page,marker,note_block_id,source_diff,binding_confidence=low,page_image,sha256}`，以及目标 unbound 消除、原其他未决保留、三格式与内容差异。共享注、text 目标、合法续注和页图无 marker 者不得进入此路径。

**实施核实（2026-11-06，已 scoped Approved）**：真实合格样例是 `page_footnote` 块首漏①，而非正文漏号。秦汉 p15/p45、minfa p448/p498 均有原页与正确 Stage 1 记录，正文①保留不动，只在四个注文块首各恢复一个①。minfa 双缓存另证 `stage1_engine.json` 必须优先于 structure 的 Stage2 别名，`bca/context.py` 已按 RED→GREEN 做通用窄修。low 绑定级页图字段用 `detail`；原 bindings 不存在时以默认源快照记录缺失，另拍产物快照，逆序回滚删除新文件。比较器把未绑注占位符※→①报为 real_loss，必须逐条读旧段全文解释，不能改比较器凑零。证据在 `marker-recovery/{selection,apply,compare,rollback}/`。

- [x] **Step 1: 从当前未决中选择至少两本书的正例**

选页图上确有 marker、Popo 漏号或误号、且同号 page_footnote 目标可确定的案例；缺 Stage 1 编号不等于可直接补写。保存原始块、实际 marker 页、注文目标和候选证据。若找不到第二本合适样例，记录缺口，不把同一本书两页冒充跨书。

- [x] **Step 2: 先 dry-run 源字更正，再 dry-run low 绑定**

缺失 marker 只补回页图原字符，使用 `popo_update(source_text_correction=true, source_text_policy="aggressive", reason/evidence, dry_run=true)`； apply 仍需该轮用户授权、显式快照和保守最小 diff。`footnote_bind` 只用 `confidence=low`＋真实 marker 页 `page_image`，不得自动升 high／medium，不得绑 text。若替换错字而非新增，单独列出原字符差异，不能要求 real_loss=0。若工具现有行为已满足，不改生产代码；否则先补失败测试。

- [x] **Step 3: apply、三格式与内容／链接守恒**

核对源字 diff 只含获批 marker，非目标 bindings 不变，再绑定、重渲、读 EPUB／MD／TeX 与 nav。目标 unbound 必须因真实块＋binding 重扫而消失，不能用 `not_a_marker`／continuation 豁免。比较器、QC、链接与 `verify` 均运行；新增字符恢复可要求无原内容丢失，替换错字的差异必须逐条解释。派生回滚证明可恢复。

- [x] **Step 4: scoped 评审与成本记录**

记录每例页图数、工具调用、人工判断点和失败原因，证明复用的是同一检测／恢复路径而非记答案。实际页、目标类型或证据不符者保持未决，不能为了两本指标放宽。

### Task 5: 完整验证、独立评审与文档收口

**Files:**
- Modify: `FIXLOG.md`
- Modify: `HANDOFF.md`
- Modify: `wiki/03-verification.md`
- Modify: `docs/BCA-收敛看板-2026-11-01.md`
- Modify if contract changed: `bca/README.md`
- Create: `_regress/agent-runs/bca-footnote-next-001/verification-summary.json`

**Interfaces:**
- Consumes: Tasks 1–4 的代码、真实产物、未决清单和 scoped 评审。
- Produces: 可复跑的测试／真书证据索引、剩余边界及准确的“样例／通用能力／本轮闭环候选”分级；不改变 ADR 状态。

- [x] **Step 1: 跑强制链、相关套件与全 BCA**

Run: AGENTS 指定的十一项测试文件，另跑 convert、mutate、footnote、diagnose、contract、stage3 footnote/export 与全 BCA discover。记录实际计数及既有 1 failure＋3 errors，新增失败必须归因，不能写“全仓全绿”。若完整 Stage 2 需要联网模型，先另取用户授权；未执行完整 Stage 2/3 时必须明确列为未验证项，不能用缓存渲染冒充已完成。

- [x] **Step 2: 真书、异型书与负例终验**

至少覆盖秦汉、baci 和一个无嵌套字段的异型负例；有共享注／漏号正例的书必须再核其原始页、实际 EPUB／MD／TeX、nav、链接、QC、verify 和内容差异。无嵌套字段不得误报，旧无 binding 行为不得被强制改变。保存输入／输出 hash 与派生回滚证据。

- [x] **Step 3: 独立复核与自审**

逐项检查：默认门禁确实执行、无自动 low/medium／共享／text 路径、未绑没有被豁免、Stage 1 缺失没有假零、真实正例不是 fixture、原文字与非目标 bindings 未被修改。Important 先 RED→GREEN 再 scoped re-review；不得因测试多或 reviewer 一句话跳过亲读。

- [x] **Step 4: 同步文档并给出准确等级**

FIXLOG 病例顺延，HANDOFF 更新当前事实和剩余未决，wiki 与看板记录通用规则及证据，工具契约变化同步 README。若共享注真书仍不足、漏号跨书未完成、默认门禁未接入或完整 Stage 2/3 未验证，明确保留开放，不写“本轮闭环候选”，更不写“类问题已收敛”。
