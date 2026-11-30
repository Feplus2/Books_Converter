# BCA 三类缺陷的默认验收门禁实施计划

> 执行方式：superpowers:subagent-driven-development / executing-plans；不执行 git commit/push。
>
> 目标：把已复审的检测能力接入现有 `verify`，使验收能区分通过、明确缺陷和待页图求证，不再把“候选减少／已分类／有绑定”当成“已解决”。本计划属于用户已批准的三类共性缺陷闭环，不新建 Agent 内核、不接入 DSH、不改变正式 GUI。

## 边界与证据

- 当前已 Approved：DSH 退出证据、续段共享渲染与观察注解、OCR 对照与裁决、脚注六类处置/编号轴及 text-target 写闸门、contd 写守卫和 contd_chain。
- 默认门禁尚未实现。OCR 的 `page_evidence_required` 是实验路线，不是默认 OCR 引擎或文本完整性门禁。842 字参考侧未比、VLM 多处改写、影印 prefix 8/12 页无 image 都是不能掩盖的限制。
- 不自动选择续写目标、不自动删除伪文字、不把 medium/low 候选当已验证配对；正常 page_footnote 间隔、图表引导、合法共享注、章末注、诗歌、列表、表格和图注必须保留。
- 实验数据只在 `_regress`；用户书库只读；不改 GUI、不引入新依赖。先单测，后真书回归、QC 和亲读。
- 规格：`docs/BCA-研发闭环.md` §6.1、根 AGENTS、`docs/BCA-修复边界与责任分层.md`、相关 SDD ledger。

## Task 1：页图证据契约与脚注审计补全

**Files**
- Create `bca/evidence.py`
- Modify `bca/footnote_tools.py`
- Modify `bca/diagnose_tools.py`（只放共享证据 helper 的使用点，不写门禁）
- Tests `tests/test_bca_footnote_tools.py`、`tests/test_bca_evidence.py`

**接口**
- `checked_page_evidence(ctx, raw, expected_kind) -> normalized`：只接受 `kind=page_image`、非空 `path` 和 `sha256`；路径必须在本任务 `run_dir` 内，文件真实存在且哈希一致。`page` 必须为正整数；`kind` 必须匹配预期类别。越界、缺失、非字符串、哈希不符均抛 `BcaError(needs_human=True)`，不读取用户库。
- `footnote_audit.counts` 增加 `markers_total`、`markers_bound`、`marker_coverage`；沿用 BCA `_marker_slots` 与 bound_map，不混用 exam 少报分母。
- 新增 `note_multi_source`（medium）：同一 note_block_id 被多个不同 marker slot 绑定。合法共享注不自动判错，但在门禁中必须给出页图证据。

**验证**
- 缺文件/越界/错误哈希/错误 kind 全拒绝；有效 artifact 可复用。
- p143 652②→654 与另一同号 marker 同绑 654 时产生 note_multi_source；合法共享注也产生同类候选而非自动拒绝。
- 六类处置轴和编号轴分区仍与未绑总数一致，coverage 分母不被 bindings 数量偷换。

## Task 2：verify 的三域质量门

**Files**
- Modify `bca/diagnose_tools.py`
- Modify `bca/evidence.py`
- Tests `tests/test_bca_diagnose.py`、`tests/test_bca_contract.py`

**接口**
- `verify(..., domain_evidence=[{kind,block_id,action,page,path,sha256,note?}])`，可选；缺省不传不豁免。
- 新增返回 `quality_gate={status,issues,unresolved,accepted_exceptions}`：`status=pass|fail|pending_evidence`；`accepted = 原 exam 比较结果 && status == "pass"`。
- `footnote`：`note_multi_source` 要求共享注的页图证据；缺失 marker/note、marker 不在块中、marker 多目标直接 fail；未绑 marker 按原因要求真实绑定或明确的 not_a_marker/continuation 证据。合法跨页/章末注不被一刀切。
- `contd`：dangling 直接 fail；blocked 要求清除/重连证据；real_break_suspect 要求合并或保留的页图证据。layout_normal/chapter_boundary 不阻塞。
- `pseudo_text`：高置信候选需要保留/删除的页图证据；已有 `char_run/ngram_loop` 假阳性不得自动删。观察注解不产生新门禁候选。
- `domain_evidence` 统一调用 Task 1 的 artifact 校验；每个 issue 身份要由 kind + block_id（以及 marker/note id）对齐，不能拿“全书看过”放行所有块。

**验证**
- 无 marker/无候选/无 contd 风险才给空域通过，不是无条件 PASS。
- p144 型同号多源默认 pending_evidence，附合法共享注证据才能通过；真实错绑不能因伪造 hash 或路径放行。
- 默认 unresolved 一律 `accepted=false`，同时保持原 `require_fixed` 语义。
- 任何新门均不修改书籍数据；缺少 helper、bindings 或渲染信息时 fail closed。

## Task 3：不确定脚注写入的页图闸门

**Files**
- Modify `bca/footnote_tools.py`
- Modify `bca/evidence.py`
- Tests `tests/test_bca_footnote_tools.py`

**接口**
- `confidence=low` 的绑定必须提供合法 `evidence.kind=page_image` + 路径/哈希；medium 的确定性 numbering/endnote 仍按原规则，不能全局禁用合法章末注。
- 若 medium 的 evidence 自带 page_image，必须同样校验，不能让伪路径混过。
- dry_run 和 apply 都在写前整批验证；任何一条失败不写盘、不拍快照。

**验证**
- low 无 artifact/错误 hash/越界均整批拒绝且 bindings 字节不变；合法 low 可写。
- 合法 medium numbering/endnote 不写 artifact 仍按原行为；错误 page_image 拒绝。

## Task 4：真书回归、门禁接入证据与文档

**Files**
- Create `_regress/agent-runs/bca-quality-gates-001/`（全部暂存副本、报告和页图）
- Modify `FIXLOG.md`、`HANDOFF.md`、`docs/BCA-收敛看板-2026-11-01.md`、`bca/README.md`、`wiki/03-verification.md`
- Create `docs/superpowers/plans/2026-11-05-bca-footnote-next.md`

**验证**
- 至少覆盖 qinhan 难例、baci 正例、defend 跨页/章末注、hanyu 列表负例、izuno 渲染回捞、以及无 binding/无 marker 的负例；不把只读扫描当渲染回归。
- 用 `verify` 的实际调用证明：已知错绑/断链默认被拒绝，合法共享注/正常版式可经 artifact 放行，未知项明确 pending，不静默 pass。
- 运行 AGENTS 指定结构、merge、export、footnote、BCA scan/mutate/contract 套件和 qc_book；记录任何既有隔离异常，不掩盖。
- 亲读 EPUB nav、章首归属、注文锚点、代表页图与对应候选；比较修改前后文本，所有损失有解释。
- 文档只能按实际级别写“通用能力已实现/本轮闭环候选”；默认门禁没有跑通的类不能标收敛，fix1 旧口径不得冒充当前事实。

## 后续（不在本计划伪装完成）

- 页图驱动的影印矩形识别与 OCR 脚注复原；按页证据进行合法 source_text_correction，禁止借模型输出改写成更通顺的文字。
- OCR 首末行交叉核验与绝对页边界；缺省裁决 scope 必须 fail closed，不能因漏写 scope 跨引擎放行。
- 默认产品沙盒、取消/进度/GUI 与另一种宿主选型，另行 ADR；当前 rc2 不接产品。
