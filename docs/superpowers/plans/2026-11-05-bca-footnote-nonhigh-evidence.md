# BCA 非 high 脚注的页图证实、绑定与默认门禁计划

> 日期：2026-11-05。执行方式：`superpowers:executing-plans`，主 Agent 内联实施，最后一次 fresh 全量评审；不逐任务派实现者/评审。
>
> 目标：用现有 BCA 工具闭环 baci 的 19 个非 high marker 与 19 个无本页 marker 的未引用注文页，并把可复用处置留在默认工具与 verify，而非只增加某本书的 binding 数。

## 已核实起点

- 当前暂存书：`cross-book-current/baci/output/baci`；真值 PDF：`cross-book-current/baci/input/baci.pdf`；已有 121 条唯一 high binding，正文 221542→221542、`real_loss=[]`，不是从零重建。
- 当前门禁有 19 个 `unbound_marker`，全部 `candidate_available`。按块起始页，14 个是重复①竞争同一注文；后续原页证明每组后一个①实际在下一物理页，**不是7组合法共享注**。旧证据另指出 5 组下一页普通页脚注待核；章末分类收紧后只有 2 组仍有该候选，另外 3 组的注节不再生成候选，只能作为历史线索重新读页，不得恢复旧的自动 high。没有 high 可批量晋升。
- 当前另有 19 个 `footnote_page_without_markers` 未决页，共 21 个 note id；其中 5 页正是上述下一页单条注文。其余须区分合法续注、页图确无 marker、或真实漏号，不能凭统计数放行。
- `footnote_bind` 已支持 medium + `page_image` 数组，marker 页与注文页都可校验；`verify` 已支持 `footnote_shared/shared_note` 与逐注文 `continuation/no_marker_in_source`。当前没有证据支持新增工具、永久晋升规则或 Agent 内核。

## Global Constraints

- 原复发书、异型书和负例都服务于类问题；不得把 baci 的 19 个候选全部预设为正确。每条必须页图证实或明确 defer；不能按唯一 high、编号相同、最近注节、文本相似度或覆盖率强绑。
- 既有 121 条 binding 只保留，不重建、不改写；新绑定保持 medium，不因人工核看伪称规则 high。页图 artifact 必须在本次 run_dir 内，path/sha256/page 经 `checked_page_evidence` 校验。
- 共享注须逐 claimant 提供 `footnote_shared + shared_note`；续注须逐 note id 对齐 `note_block_id` 与 page。合法无 marker 观测必须附具体 note，不能用“整页看过”豁免整本书。
- 只写 `_regress` 暂存副本；用户书库只读；不调用 OCR/API、不读密钥、不改 GUI/DSH、不 commit/push。原始 audit、候选、bindings、图像与处置前 verify 均保留，不覆盖成“当前”。
- 若发现产品代码缺陷，先登记 Ruling、补最小失败测试再修；没有代码变化就不制造测试或永久规则。任何守卫失败方向均为不动作。
- 本计划不声称脚注类已收敛；qinhan 的 327 未绑、48 页待证和 12 共享注仍是独立开放面。

## Review Focus

- 同页重复①是否确实为合法共享注，还是不同注文被合并、OCR 重号或误检 marker；不得为了消 14 个未绑而共享同一注。
- 下一页单条注文是否就是前页 marker 的页脚注，而不是下一章/下一条同号注；检查前后页正文与注文语义。
- 未引用注文页是否随正确绑定变为跨页 info，还是仍需 continuation/no_marker_in_source；每个 note id 单独处置，不能把 19 页当 19 条注文。
- 既有 121 binding、正文、三格式注文和链接是否不变坏；共享注新增后 `note_multi_source` 是否用对应 claimant 的页图证据验收，而不是绕过。
- 新工具/新规则是否真有必要；不能把可由现有 medium/verify 完成的工作包装成架构升级。

## Task 1：重算当前未决与生成只读证据

**Files**
- Create `_regress/agent-runs/bca-quality-gates-001/footnote-nonhigh-evidence/` 内脚本、ledger、原始 audit/candidates、页图与 hashes。

**Steps**
- [x] 用生产 `footnote_audit` / `footnote_candidates` 从当前 workdir 重算，保存原始返回；确认 121 existing、19 unbound、19 note-page issues 的实际当前值，若不同则保留新事实并解释。
- [x] 从当前候选提取 14 个同页重复①与 5 个下一页最近单条候选，同时保留其它竞争候选作反例，不只保存“想要的答案”。
- [x] 用 `render_page` 渲染 12 个 marker 页、19 个未决注文页及必要的相邻页，保存真实 path/hash/page。记录原始 bindings、structure、popo、PDF hash；不得修改输入。
- [x] 生成 `triage.json`：每 slot 的 marker、文本、所有候选、当前分组、待读页；每页全部未引用 note id，不能按 19 页误写成 19 注文。

## Task 1A：跨页块 marker 的保守候选定位（原页反证后新增）

**Files**
- Modify `bca/footnote_tools.py`（仅候选提示，不写 binding）
- Test `tests/test_bca_footnote_tools.py`
- Modify `bca/README.md`（候选边界）

**Steps**
- [x] 先写失败测试：同起始页的重复①，后一个位于可能跨页块且下一正文块在下一页时，当前只给原页注文。真实 p479 反例证明 marker 可在块中部，不能只查块尾；同串多次出现、下一页不符或普通唯一 marker 不触发。
- [x] 最小实现阅读序提示：只在同页同号重复的既有歧义分支，增加下一物理页同号注文候选。原候选保留、全部 medium，不自动改绑、不伪造 page_image 或 high。
- [x] 跑 footnote/agent/contract/stage3_bind 相关测试，复算 baci：7 个后移 marker 各多一个下一页 medium 候选，7 个前置 marker 不新增；合法共享注反例仍保留原目标。
- [x] 明确 PDF 文字层乱码，不能声称文本后缀唯一定位；该提示只是召回辅助，实际页仍由页图决定。

## Task 1B：短 footer、chart 与 caption 全链路（剩余页分诊后新增）

**Files**
- Modify `popo/convert.py`、`bca/footnote_tools.py`、`stage3_epub.py`
- Test `tests/test_convert_rules.py`、`tests/test_bca_footnote_tools.py`、`tests/test_stage3_footnote_bind.py`

**Steps**
- [x] 短圈码 footer：同页同号，或“页底长块＋同串唯一＋下一内容页”时才原样恢复为 page_footnote；页顶、重复、块首列表、同文重复均跳过。保留长 footer 旧行为。
- [x] `chart` 有原始 img_path 时保留 image 与 chart_caption，缺资产/题注则不虚构。候选、写入口与 `_prepare_footnote_bindings` 接受 image/table caption；实际 caption 在 EPUB/MD 中生成 noteref，alt 仍是纯文本。
- [x] RED→GREEN：span 3 例、convert 36 例、footnote 105 例及 caption 干跑/渲染反例通过；真实 footer 只恢复 baci:1705，defend/izuno/born/qinhan 不新增。
- [x] 复算真实 5 个 chart 与 caption 的资产、文本、source_id、页码，保持原始输入 hash；预演并应用恢复后再做最终候选与绑定验收。

## Task 1C：真实来源恢复与写入计划

**Steps**
- [x] `popo_insert` 原样恢复 baci:1705（page_footnote）；从 5 个 chart 原块恢复图像与原始 chart_caption，显式保留 caption→image 关联，不重跑 Stage2、不改既有块 id。
- [x] 从 Stage1 原文恢复 3 个分部标题被剥掉的 marker；p89 唯一缺失文本以清晰页图经 `popo_insert_text` 恢复，不调用 OCR。p196/p207 两个带数字的章节小标题按同类标题层级改回 title，不当无号注文。
- [x] 生成并亲读 `reviewed-bindings.json`：19 个原非 high + 2 个原 caption + 5 个恢复 caption + p89 + 3 个分部标题，共 30 条 medium binding。没有证据的项 defer；既有 121 条逐身份保留。
- [x] p90/91 的同块同串两个①按原物理段拆分并恢复 contd，新增第31条 medium；拆分前后全文 hash 一致，不扩 occurrence 通配协议。p262 的未编号续文不强绑。
- [x] 没有真实共享注就不产 shared_note；没有续注就不产 continuation/no_marker_in_source。先修原始分类和容器，再让 verify 通过引用关系消除待决，不能用豁免掩盖。

## Task 2：逐页亲读与处置证据

**Files**
- Create 本任务 `reviewed-bindings.json`、`note-page-evidence.json`、`page-review.md`。

**Steps**
- [x] 主 Agent 逐页读图，记录每个 marker 的 bind/defer、目标注文、竞争候选为何不成立、实际页码与观察；没有证据的项保持 defer。
- [x] 为可证配对构造 medium binding，附候选原有证据与 page_image artifact。页图须覆盖实际 marker 与注文；若 marker 与注文在同一物理页，一份页图即可，不能只证明块起始页。共享注至少覆盖实际共同页。
- [x] 为每个多源注文的每个 claimant 构造 `footnote_shared/shared_note`；为剩余未决 note id 分别构造 continuation 或 no_marker_in_source，必要时补读前一页。不能拿 bind 的 page_image 自动充当 verify 的 shared/continuation 证据。
- [x] 在写入前调用 `footnote_bind(dry_run=true)` 整批验证，保留实际返回；任何错误均整批不 apply。最终 fresh 独立评审须逐条检查证据，不只看数量。

## Task 3：真实写入、三格式与默认门禁

**Files**
- Create 本任务快照、dry-run/apply 返回、渲染与内容守恒、链接图、verify 及 QC 输出。

**Steps**
- [x] 记录处置前 bindings hash 与 verify；只对 reviewed-bindings 中已证项执行现有 `footnote_bind`，保留快照/审计，不 rebuild 既有 121。
- [x] 用 `render_outputs(export_lang=orig)` 重渲三格式，比较修改前后同语言内容；逐条检查正文 real_loss、注文保留、EPUB/MD 链接、共享注双向锚点并亲读实际 XHTML/MD。
- [x] 显式重放已有 contd 证据、逐 claimant 的 shared_note 与逐 note id 的页级证据，实际调用 `verify`；未决项按真实结果保留，不能为 pass 猜补。
- [x] 跑 `qc_book`、脚注/契约/stage3_bind 相关测试、根 AGENTS 十一项和全 BCA 测试面。记录既有失败，不冒充全仓全绿。
- [x] 只读复算 defend/izuno/born/qinhan 等异型书的既有 high 与候选，证明没有误伤合法章末注/列表编号或既有 binding；本轮生产改动以 `final-code.diff` 和实际源函数为准，不把样例恢复冒充类问题收敛。

## Task 4：独立终审与文档同步

**Files**
- Create 本任务独立评审与最终证据索引。
- Modify `FIXLOG.md`、`HANDOFF.md`、`wiki/03-verification.md`、`docs/BCA-收敛看板-2026-11-01.md`；涉及工具语义才改 `bca/README.md`，ADR 无选型变化则不硬改。

**Steps**
- [x] fresh reviewer 检查本计划、全部 diff/ledger、实际页图、每条 bind/defer、shared/continuation 证据、原输入未变性和默认 verify，不代写修复答案。
- [x] Critical/Important 先复现并修复再复审；Minor 记录，不无限扩张。运行最终验证并读实际产物。
- [x] 登记 FIXLOG 下一病例，更新固定当前入口；区分“样例已修复/通用能力已实现/本轮闭环候选/类已收敛”。
- [x] 保留原始输入、反例、处置前报告和全部证据；只清理本任务确认无用的临时文件，不删失败证据，不 commit/push。
