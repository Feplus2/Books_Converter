# BCA Facsimile and Continuity Evidence Guards Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 为影印页 OCR 与跨页连续性问题建立可复算的跨书基线、确定性写守卫和只读检查，达到“通用能力已实现”，再据此设计修复 playbook，不提前宣布类问题收敛。

**Architecture:** 先在 `_regress` 固定圣殿、秦汉和负例真值；产品侧只添加失败方向为拒绝写入／少报的守卫与检查。`contd` 不在缺少证据时自动重连，影印文字不在没有页图证据时自动删除；判断性修复留给后续 BCA playbook。

**Tech Stack:** Python 3.13、现有 `bca` / `stage3_epub` / `qc_book`、unittest、PyMuPDF、既有 `_regress` 证据。

**Spec:** `docs/BCA-研发闭环.md`、根 `HANDOFF.md` 当前类问题台账、`_regress/agent-runs/bca-review-fix-001/qinhan/REPORT.md`、`_regress/agent-runs/bca-ocr-clean-001/REPORT.md`。Task 8 另以 `docs/superpowers/specs/2026-11-05-contd-body-range-design.md` 为范围与降级契约。

## Global Constraints

- 不修改任何既有书数据；真书只在 `_regress` 新建副本或只读复用。用户书库只读，不 commit/push。
- `popo_remove` 不自动重连 `contd`；只能拒绝或经显式授权清理悬空指针。
- `pseudo_text` 新增形态只报候选，不自动删字；合法繁体引用、繁体书、图注、目录、诗歌、表格、页脚注间隔必须保留为负例。
- 不在本计划改 `stage2_hybrid` 的 `contd=tgt_id+1`，先通过对照测试确定语义，不把未知当 bug。
- 不把“只读检查已实现”写成“默认门禁已接入”或“类问题已收敛”。

## Review Focus

- 秦汉修复前没有 image 块的几何盲区：Task 1 基线与 Task 5 测试必须覆盖，不能只测 image_overlap。
- 合法繁体正文／繁体书：Task 5 必须有负例，script_mix 只能产生待审候选。
- `popo_remove` all-or-nothing：Task 2 要求未授权 dangling 时无快照、无归档、无写盘。
- 仅隔 page_footnote 的正常续段：Task 3/4 必须保持，75 条无例外证据的链不得变成缺陷，2333 子标题边界单列 review。
- hybrid/VLM 的 contd id 语义未定型：Task 3 只表征与检查，不擅自改 ID 或合并行为。

---

### Task 1: 跨书真值基线与页图亲读

**Files:**
- Create: `_regress/agent-runs/bca-facsimile-contd-001/scripts/build_baseline.py`
- Create: `_regress/agent-runs/bca-facsimile-contd-001/baseline/baseline.json`
- Create: `_regress/agent-runs/bca-facsimile-contd-001/baseline/PAGE-READING.md`

**Interfaces:**
- Produces: `baseline.json` 含 `facsimile_positive`、`continuity_positive`、`layout_negative`、`source_hashes`；后续测试只引用页/区域/文本证据，不引用会变化的块 id。

- [ ] **Step 1: 复算历史证据**

从秦汉 archive/chain-scan、圣殿 removed catalog 和 11 本普扫矩阵生成基线。复算历史“影印 16 块”、真断句 3、仅隔 page_footnote 的正常链 76；按内容类别区分影印转录、书上自印图注和合并源，任何数字与原始证据不符时停止并查明，不追平报告。

- [ ] **Step 2: 亲读代表页图**

至少读秦汉全部 16 块所在页、3 个断句页、圣殿删/留对照页，以及合法繁体引用和普通正文负例。PAGE-READING 记录可见证据、不可判定项和源文件哈希；不能仅引用历史 Agent 结论。

- [ ] **Step 3: 冻结检测设计边界**

明确哪些信号只产生 medium 候选、哪些既有信号可为 high、哪些必须页图复核。没有页图证据支持的“繁体=伪文字”规则一律剔除。

### Task 2: `contd` 写入与删块守卫

**Files:**
- Modify: `bca/mutate_tools.py`
- Modify: `bca/mutate_tools.py` 中 `popo_remove` 的 `@tool` 参数声明
- Test: `tests/test_bca_mutate_tools.py`

**Interfaces:**
- Produces: `_checked_contd(value, popo_ids)`、`_dangling_contd(blocks, removed_ids)`；`popo_remove(..., clear_contd=false)` 新增可选布尔参数，默认保持拒绝风险的安全行为。

- [ ] **Step 1: 写失败测试**

覆盖：非 int、负数非 -1、不存在 id 的 update/insert 全拒绝；remove dry_run 返回 dangling；未传 `clear_contd=true` 的 apply 拒绝且文件哈希、快照目录、archive 均不变；显式授权后仅把指向已删块的 `contd` 置 -1。

- [ ] **Step 2: 运行确认失败**

Run: `.venv/Scripts/python.exe tests/test_bca_mutate_tools.py`
Expected: 新增用例 FAIL，既有用例结果单独记录。

- [ ] **Step 3: 实现最小守卫**

校验集中在写通道；清除引用与删块在同一原子写和同一快照／审计中完成，不新增“自动寻找下一块”的逻辑。模块 docstring 与工具契约同步。

- [ ] **Step 4: 运行通过**

Run: 上述测试 + `tests/test_bca_contract.py`
Expected: 全部 PASS。

### Task 3: `contd_chain` 只读检查与渲染表征测试

**Files:**
- Modify: `bca/scan_tools.py`
- Modify: `bca/README.md`
- Test: `tests/test_bca_scan_contd_chain.py`
- Test: `tests/test_stage3_merge.py`
- Test: `tests/test_bca_contract.py`

**Interfaces:**
- Produces: `readability_scan(checks=["contd_chain"])`，候选 kind 为 `dangling`（high）、`blocked`（high）、`unsupported`（medium）；只报，不写盘。

- [ ] **Step 1: 写失败检查与表征测试**

`dangling` 指不存在块；`blocked` 指 contd 声明跨 image/table/title 而当前渲染会 flush；`unsupported` 指源块已句末且 `_should_merge=False`。渲染表征测试固定：直连 id 合并、跳 page_footnote 可合并、跨 image 当前不合并、悬空不崩。不得把这些表征测试改成尚未实现的理想行为。

- [ ] **Step 2: 实现 scanner 并注册第 15 项 check**

复用阅读序与 popo id；更新 `_READABILITY_CHECKS`、参数说明、bca README 和 contract 中 14→15 的断言。失败时返回可解释候选而非自动修复。

- [ ] **Step 3: 运行通过**

Run: 新增 scanner/merge 测试 + `test_bca_scan_tools.py` + `test_bca_scan_extra.py` + `test_bca_contract.py`
Expected: 全部 PASS。

### Task 4: `paragraph_continuation` 邻接上下文分层

**Files:**
- Modify: `bca/scan_tools.py` 中 `_paragraph_continuation_impl`
- Test: `tests/test_bca_scan_extra.py`

**Interfaces:**
- Keeps: `_paragraph_continuation(text)` 纯函数签名不变。
- Produces: 候选附加 `next_block`、`between`、`blocked_by`、`page_gap`、`classification`；分类包括 `real_break_suspect`、`layout_normal`、`chapter_boundary`。

- [ ] **Step 1: 写失败的分层测试**

正例：跨页续句中间为 image+image_caption；负例：仅 page_footnote、“见下表：”+table、标题边界、目录短行、孤公式、诗歌。`layout_normal` 不进入待修 candidates，只进 counts。

- [ ] **Step 2: 实现最小邻接分析**

保留原尾部信号；新增阅读序上下文与渲染归属复核，不自动合并。`declared_contd` 目标与下一正文块不同但**第二遍归并后**已经同段的，保持 review；只有源/目标最终 owner 确实不同才允许 real_break_suspect，helper 不可用同样 review。冒号引导的首个非 passive image/table（可隔 page_footnote）属 layout_normal，不能因后续正文跨页而翻转。短图注、已句末且最终不同段的声明和非归一化 bbox 不升级；句末按语言标点，不借用合并启发式；`next_text` 只是首个可连接块，不等于已确认续文。

- [ ] **Step 3: 运行通过并对拍秦汉 97 链与补充合并证据**

Expected: 测试 PASS；75 条无例外证据的仅 page_footnote 链归为 layout_normal（有信号与无信号分别计数），2333 因有 text 子标题边界单列 review；chain-scan 中的 2 条真断句进入 real_break_suspect。第 3 条以 `43-merges-apply.json` 补充验证：其声明目标在渲染模型里已经与源同段，故先列内容污染 review，待影印证据升级，不谎称它在 97 链内，也不把 next_text 冒充正确续文；其余未裁决候选不伪报 precision=100%。另需 izuno 的同段回捞和 hanyu 的图表引导语两类跨书负例。

### Task 5: 影印信号验证与页图求证输入（按实测改向）

**Files:**
- Create: `_regress/agent-runs/bca-facsimile-contd-001/evidence/facsimile-signal-research.md`
- Modify: `bca/scan_tools.py` 中 pseudo_text 的证据字段（只注解既有候选，不新增检测 kind）
- Test: `tests/test_bca_pseudo_text.py`
- Modify: `bca/README.md`

**Interfaces:**
- Produces: 既有候选的 `plate_context` / `_pseudo_script_mix(text, language)` 观察证据；不生成新的 `facsimile_transcript` 候选、置信度或删除依据。原“plate_split + script_mix 检出 12 条”的方案已由真数据否决。

- [ ] **Step 1: 在实现任何新检测前证明可分性**

prefix 中 8/12 正例页没有 image 块；plate_split 召回上限 5/12，其中只有 2 条是真正同版拆分，另 3 条是邻接别的图版。放宽阈值在其它书产生 0–304 条普通正文候选；繁体门限会把普通正文、繁体书及日文书误报。几何、字密度、长宽比和传统字比例均不能形成可靠判据。报告：`evidence/facsimile-signal-research.md`，45 个输入 hash 已复核，禁止用修复时新插入的 image 块反推检测。

- [ ] **Step 2: 只保留无动作的证据注解**

`_pseudo_script_mix` 只报告字形计数/比例，不生成候选、不得升 confidence、不得删除；zh-Hant / ja 直接不提供该观察信号。既有 pseudo_text 候选可附同页 image 数、overlap、plate_context 供后续页图复核排序，不能因此增加或减少候选。其它 6 kind 行为与已有假阳性账保持不变，任何处置仍须页图证据。

- [ ] **Step 3: 将真实识别放在页图工作流另案验证**

单元测试只验证“既有候选与计数不变、注解不是门禁、负例不新增”。不得宣称 12 条检出、召回率或类问题收敛。下一 playbook 必须以实际页图上的图版矩形与文字关系为输入，先覆盖 12 正例、1072/table594/3 图注和全书负例，再谈检测、处置与默认门禁；缺失这些页图证据前，类问题保持开放。

### Task 6: 真书回归与下一阶段输入

**Files:**
- Create: `_regress/agent-runs/bca-facsimile-contd-001/REPORT.md`
- Modify: `FIXLOG.md`
- Modify: `HANDOFF.md`
- Modify: `docs/BCA-收敛看板-2026-11-01.md`

**Interfaces:**
- Produces: 下一修复 playbook 所需的候选清单、误报清单、contd 语义结论和默认门禁设计输入。

- [ ] **Step 1: 跑强制相关测试链**

Run AGENTS 指定结构、merge、export、footnote、BCA scan/mutate/contract 相关套件。
Expected: 全部 PASS；任何既有失败与本轮新增失败分开记录。

- [ ] **Step 2: 真书与亲读回归**

秦汉、圣殿及至少一本无目录／有 PDF 书签／中文异型书只读复跑检查；对比候选，不修改原书。亲读 12 条正例、1072/table 594/3 条图注排除项、3 断句和新增候选代表页。

- [ ] **Step 3: 如实更新文档**

状态只能是“通用能力已实现”；列出默认验收门禁与 BCA 页图 playbook 尚未完成的部分，再制定后续实施计划。FIXLOG 记录实际召回、误报、未决语义，不能只写测试全绿。


### Task 7: 无资产图版不得在巡检中冒充段内图

**起点证据**：`contd-inline-image-review.md` R4/M-1 实测，缺资产时渲染为两个 `<p>`，巡检却记 `inline_image + contd_join`，源/目标 owner 相同。`stage3_epub._render_popo_body` 仅在 `image_html` 非空时尝试内联，巡检 `_contd_paragraph_map` 没有资产前置。

**目标**：让 `contd_chain` 与 `paragraph_continuation` 共用的渲染模型在图片分支上遵循同一资产可达性，不让无资产图被记成段内图。`body_start/body_end` 的切片差异另列 Task 8，不在本任务混入。

**边界**：
- 直接资产只认 stage3 `_popo_asset_path` 接受的 workdir 内真实文件；非法绝对路径、`..`、不存在文件不得通过。
- 保留渲染的旧回退：`source_id` 末段整数索引到 `content_list`，其 `img_path`/`image_path` 非空时可形成 image_html。不要误删这条路径，也不要用不存在的 content_list 假装它有图。
- 直接 asset 无效时仍允许合法的旧回退，与渲染一致。无法取得 stage1/content_list、source_id 异常或找不到路径时不内联，不抛整书异常。
- 共用 helper 应保持现有调用兼容；不得新增工具、Agent 内核、依赖或修改 stage3。`_contd_post_pass` 的无资产消失后可能重新合并的既有行为不扩大改写。
- 仅改 `bca/scan_tools.py`、`tests/test_bca_scan_contd_chain.py`，必要时 `tests/test_bca_scan_extra.py` 与 `bca/README.md`；实验文件限 `_regress`，不改真书原件、不调用 OCR/API、不 commit/push。

- [x] Step 1：先写失败测试。长续句 + contd + 无资产 image + 续文，当前巡检 total=0 应改为 blocked；保留同句末/表格负例。合法直接 asset 正例须创建真实文件，不能只写字符串。
- [x] Step 2：覆盖 `source_id` 回退、直接 asset 无效但回退可用、非法 asset、坏 source_id/缺 content_list。必要调整原正例的 fixture 以提供真实资产，但不得改变原断言或删除反例。
- [x] Step 3：最小实现资产可达性并接入两个检查共用的渲染模型，运行 `test_bca_scan_contd_chain.py`、`test_bca_scan_extra.py`、`test_bca_scan_tools.py`、`test_bca_diagnose.py`、`test_bca_contract.py`、`test_stage3_merge.py`，记录 RED→GREEN。
- [x] Step 4：baci/defend/born 只读比较候选，原本有资产的行为不得改变。以 baci 的真实续文和图片构造**隔离派生缺图样本**（明确禁用直接 asset 与回退），验证 scan blocked 与实际渲染断段一致；不得把派生样本说成原书缺陷，也不得修改原书 binding/结构/图片。
- [x] Step 5：独立评审、强制链、实际 EPUB 亲读和文档同步。注明这只关闭 M-1 的资产部分，body 切片、孤儿题注、数字单位与类问题收敛仍未完成。


### Task 8: 巡检的段落归属必须尊重实际 body 渲染范围

**Files:**
- Modify: `bca/scan_tools.py`（范围解析与两个检查的共同入口）
- Modify only for the discovered provider-name coupling: `bca/diagnose_tools.py`（`_plate_gate` 按 Stage 1 产物目录名判定 VLM）
- Test: `tests/test_bca_scan_contd_chain.py`、`tests/test_bca_scan_extra.py`
- Test: `tests/test_bca_diagnose.py`（合法引擎夹具、structure=hybrid + vlm/ 目录的证据链）
- Modify if the public scope text changes: `bca/README.md`
- Create only in `_regress`: 对照探针、真实 EPUB 和验收证据

**Interfaces:**
- `_contd_body_scope(ctx, helpers)` 返回 `{available, blocks, toc_entries, body_start, body_end, model, notes}`；`blocks` 只含 body 内块，供 contd_targets、标题层级回退、段落回看与资产判断。
- `_contd_render_groups(ordered, helpers, unit_levels, assets=None)` 保持四元返回；第四项仍是第一遍节点身份。它只消费 `scope.blocks`，不恢复 `_contd_post_pass` 或单元归并。
- `_contd_asset_model(ctx)` 保持 direct asset／`source_id` 回退；`_contd_unit_levels` 的输入仅为 `scope.blocks`。
- `contd_chain` 保留全书 `by_id/index_of` 识别目标，`target_found` 不因目标在 body 外而变成 false。`paragraph_continuation` 保留全书邻接证据，owner 只来自 body 模型。

**边界与降级：**
- `total_pages` 严格按 Stage 1 `content_list` 的最大 `page_idx+1`，复用 stage3 `_body_range`；不得用 popo 最大页或 len(content_list) 替代。
- 目标在 body 外时 owner 为空，不得给出同段/layout_normal；contd_chain 可以报 blocked，但 why 必须指出实际范围，而不是“目标不存在”。跨 front/body/back 同样不得拼接。
- Stage 1 缺失时 `available=false, owners={}, model=unavailable:stage1_missing`；contd_chain 只报可确定的 dangling，不猜 blocked/unsupported。paragraph 的 owner 派生判断只 review，不自动重连。
- Stage 1 文件存在但 `content_list=[]` 不是“缺失”；按真实 `_body_range` 的返回处理，不能伪造成全书。非法 page_idx/非 Popo 引擎同样明确不可用，不套用 Popo 模型。
- `_contd_render_helpers` 增加 `_body_range` 引用以共享生产规则。依赖不可用时保持既有少报/review，不能用默认全书范围替代。

- [x] **Step 1：先写公共失败测试并运行 RED。** 对照真实 `_render_popo_body`，覆盖 body 外目标、body 外源、front/body/back 跨界、无目录时只用 body 标题回退、缺 Stage 1、空清单、非法 page_idx、非 Popo 引擎。合法 direct contd、rule_join、直接 asset、旧回退与无资产图片必须各有正负例；不得删现有反例或把目标改回 body 内凑绿。
- [x] **Step 2：实现 `_contd_body_scope` 并接入两个检查。** 全书候选取证与 body 渲染归属分离，不把目标过滤成 dangling；保留真实 owner 身份和资产可达性。模型不可用时输出明确 model/notes，不抛整书异常或假装正常。
- [x] **Step 3：运行相关测试。** `tests/test_bca_scan_contd_chain.py`、`test_bca_scan_extra.py`、`test_bca_scan_tools.py`、`test_bca_diagnose.py`、`test_bca_contract.py`、`test_stage3_merge.py`，保存 RED→GREEN、实际命令和输出。
- [x] **Step 4：真书与真实产物对照。** 复算 baci/defend/born/izuno 候选和默认 verify，区分范围修正与误报。用包含 body 外目标的独立小书跑 `render_outputs`，读最终 EPUB 的 XHTML：body 内不得出现“源与范围外目标同段”的证据。QC 与原书输入保持不动，新 blocked 不得被旧 keep 或缺 owner 自动放行。
- [x] **Step 5：独立评审与收尾。** 主 Agent 跑根 AGENTS 强制链、全 BCA 测试面、QC 和实际 EPUB 亲读，独立评审后同步 FIXLOG/HANDOFF/wiki/看板。只声明范围对齐能力已实现；front/back 无完整模型、旧引擎和类问题收敛仍未完成，不 commit/push。


### Task 9: 移除 Popo 巡检中不存在的第二遍段落归并（先于 Task 8）

**起点证据**：`contd-asset-boundary/probe-post-pass.json`。真实 `_render_popo_body` 输出 `<p>源句</p><p>中间段+声明目标</p>`，但 `_contd_post_pass` 将源/中间/目标全归 p:1。生产调用 `_render_popo_body → _emit_popo_body` 不调用 `_merge_broken_paragraphs`；FIXLOG 018 也明确它只挂旧引擎。当前 owner 可因此漏报 blocked。

**边界**：
- Popo 巡检只复现 `_render_popo_body` 的块级段落状态机，不调用旧引擎 `_merge_broken_paragraphs`。不得修改或删除 stage3 中仍服务旧引擎的函数。
- 保持 `_contd_render_groups` 返回形状与现有调用兼容；若保留 post_groups 名称，只能是第一遍节点身份的兼容映射，或另立明确的旧引擎入口，不能冒充 Popo 生产路径。
- 正反例须对照真实 `_render_popo_body` HTML，而不是只比较 owner。覆盖回退页码、普通 direct contd、rule_join、图版硬边界、句末与短标题负例。
- 仅改 `bca/scan_tools.py`、相关测试和必要 README；不改 stage3/Agent 内核/OCR，不改原书，不 commit/push。

- [x] Step 1：把 `probe-post-pass` 的反例写成公共 `readability_scan` 失败测试：真实渲染为两段，contd_chain 当前漏报 blocked，paragraph_continuation 也应从假 review 恢复适当候选。另保留 qinhan 2333/saint 50 的合法 rule_join。
- [x] Step 2：最小消除 Popo 的虚假第二遍归并，更新 render_model 名称/说明和所有受影响测试；不得通过删真实样本或放宽 blocked 定义通过。
- [x] Step 3：跑 contd_chain、scan_extra、scan_tools、diagnose、contract、stage3_merge，以及根强制链；复算 baci/defend/born/izuno 候选变化，逐条区分修复与误报。
- [x] Step 4：独立评审与真实产物亲读。旧评审的“第二遍与渲染一致”结论须纠正，Task 8 的 body 对齐另行处理。
