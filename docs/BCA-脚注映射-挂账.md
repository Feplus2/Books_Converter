# 挂账：脚注/尾注 marker ↔ 注文映射（BCA 高价值场景）

> 2026-10-30 用户提出：**「sup↔注文编号映射，过去靠纯规则基本不可能，现在有 BCA 完全可能实现。」**
> 本文件把想法固化为设计草案 + 工具愿望 + 验收口径，供后续排期（当前挂账，不阻塞现有轮次）。

## 0. 为什么纯规则几乎不可能

1. **标记形态多**：`$^{①}$`、裸 `^{26}`、`<sup>`、`[1]`、`1.`、`*`、`†`、`a)`、`(注)`……引擎/书籍/语言各不相同；
2. **编号 regime 多**：按页重置、按章重置、全书连续、罗马数字/圈码/字母混用；同一本书不同章还可能混用；
3. **同名/重号**：不同页都有 `①`；同页多个标记；正文里数字/上标还可能不是脚注（年份、公式、序数）；
4. **注文位置多**：页脚注（page_footnote）、章末注、书末注（如 defend 的 26 在正文 p163 的「注释」节）、
   图注/表注、前言/后记注（前后页渲染路径与正文不同）；
5. **损坏/缺失**：OCR 把标记认丢/认错、注文块被 convert 丢掉、marker 在标题里（P3a 次级缺口，未转 noteref）、
   翻译后标点/编号变化；
6. **规则只能做「同页+同形状+同顺序」的贪心配对**（现有 `claim_footnotes` 即此），拿不准时只能不动作——
   这正是「失败方向=不动作」下的能力天花板。

## 1. 为什么 BCA 可以做

- BCA 手上已有：页图（真值）、Stage1 原始块、popo 块表、EPUB/md/tex 产物、exam/verify、diff/rollback；
- 可以「像人一样」：先清点所有 marker 和所有注文，再按上下文/页图/编号连续性**提出候选配对并给证据**，
  拿不准的标 `needs_human`，而不是硬配；
- 判卷器可扩展出机械不变量（链接图/覆盖率/悬空/重复），让 BCA 的映射**可验收**；
- 最差情况也只是「不链接但保留注文」（内容不丢），不会比现在更差。

## 2. 任务定义（建议）

给定一本书的 popo_blocks（或重建后的块表），产出 binding 计划：

```
marker 出现处（text/title block id, 页, 字符位置）
  → 目标注文（page_footnote/note block id, 页/章末/书末）
  + confidence（high/medium/low）
  + evidence（同页/编号连续/注文开头编号/页图核对/周围文本）
```

约束：
- 一对一或**多对一**（同一注文可被多个 marker 引用，如「同前注」）；
- 未引用注文**保留**（不删、不隐藏，渲染为无回链注释）；
- 拿不准 → 不绑定（保留现状），不造悬空链接；
- 任何删减禁止（铁律 0）。

## 3. 建议工具（下一批 backlog）

| 工具 | 作用 |
|---|---|
| `footnote_inventory` | 清点全书 marker（含形态/位置/是否已链接）与注文块（页/章/书末），输出结构化清单 |
| `footnote_candidates` | 为每个 marker 生成候选注文（同页/同章/文末 + 编号/形状证据），给 confidence |
| `footnote_bind` | dry-run 显示 binding 计划与风险；真写只改「渲染映射/链接数据」，不动正文内容；带备份/回滚 |
| `footnote_audit` | 链接图检查：每个 marker 是否有目标、目标是否存在、是否重复、是否有未引用注文、内容是否丢 |
| `endnote_pair`（2026-11-01 并入 `footnote_candidates(mode=endnote)`） | 书末注专用（defend 的 26 类）：按编号+注释节文本配对，跨页允许 |
| `page_image_check` | 拿不准时裁页图给 VLM 核对 marker/编号（成本可控，只对低置信项） |

## 4. 实现形态建议（不破坏现有管线）

- **不改 artifacts 语义就不改**：优先在渲染前传入 `binding_map`（工具参数），无 map 时退回现有规则（失败方向=不动作）；
- 若必须落盘：popo 文本块加 `note_markers:[{marker, target_id}]`、注文块加 `note_id`，读取端做向后兼容（缺字段=旧行为）；
- 渲染层：正文/标题/前后页统一用 binding 生成 noteref/backlink；**标题脚注**（P3a 次级缺口）顺带补齐；
- BCA loop：新增 strategy `footnote_bind`（detect=inventory 有漏配/低置信；plan=bind dry-run→apply→render→audit），
  失败/低置信 → escalate（给用户清单：哪页哪个 marker 拿不准）。

## 5. 判卷器扩展（需单独一轮 exam 改动）

新增 prop check `footnote_link_audit`：
- marker 无链接（可能漏配）→ finding；
- 链接目标不存在/重复目标 → finding（悬空/错配）；
- 注文块未被任何 marker 引用 → info（不判失败，保留）；
- 内容丢失（注文文本不在产物）→ 失败。
失败方向=少报：拿不准 marker 是否真脚注时不报。

## 6. 验收样例（真实书）

- baci：前页 7 条注文（本轮 P5 已补内容、无 noteref）→ 补成可点击链接；标题 ①（P3a 次级缺口）；
- defend：前后页 9 条 + 书末注 26（front_04/back_00 的裸 `^{26}` 本轮已转 sup，但未链到注文）；
- born：单条注释，简单正例；
- 翻译书：编号/标点变化后仍能配对。

## 7. 状态与优先级

- **挂账**（用户 2026-10-30 明确「值得探讨，值得挂账」）；
- **2026-10-30 第四场进展**：defend 全书 13 个章末/后记注区 241 条 text 型注文已改 `page_footnote` 并以 EPUB aside / md·tex 章末 Notes 呈现（内容全在、无 noteref、无悬空链接）；
  `marker ↔ 注文编号绑定 + 可点击链接`仍挂账（本轮只解决「注文形态」，未做映射）。
- 依赖：先完成规则层修复（B）或产品化决策；若做，建议单独一轮（涉及渲染契约/链接，改动面中等）；
- 预期收益：**EPUB 脚注从「有内容无链接/偶发错配」变成「可点击、可验收」**，是 BCA 展示「读得懂书」的高价值场景。

## 8. 本轮实施口径（2026-10-31 晚，用户批准启动专项）

> 目标：把“marker ↔ 注文绑定”做成可验收的数据层能力；先工具 + 渲染 + 审计，再挑真书试点。
> 失败方向：无 binding 文件 = 旧行为；证据不足不绑定；任何写操作 dry_run + 备份 + 回滚。

### 8.1 新 artifact：footnote_bindings.json（workdir 根目录，可选）

JSON 结构（version/bindings/unbound/notes_unreferenced）：

- bindings[]: marker_block_id, page, marker, note_block_id, confidence(high|medium|low), evidence{kind: same_page|numbering|endnote|page_image, detail}
- unbound[]: marker_block_id, page, marker, reason
- notes_unreferenced[]: note block ids

- 不修改 popo 正文内容；只新增“链接映射”数据。无文件 = 走现有规则（同页贪心配对）。
- 多 marker 可指向同一注文（同前注）；一个 marker 只能有一个目标。
- 渲染层只消费 binding，不猜。

### 8.2 工具面（bca/footnote_tools.py，只读优先）

| 工具 | 说明 |
|---|---|
| footnote_inventory | 清点 marker（块 id/页/形态/上下文/当前规则是否已链）与注文（页脚注/章末/书末；块 id/页/编号）；返回结构化清单 |
| footnote_candidates | 为 marker 生成候选注文：同页 + 编号连续 + 注文开头编号 + 上下文/页图证据；给 confidence；只读 |
| footnote_bind | 校验 binding 批次（marker 存在、注文存在、id 合法、无重复/冲突）→ dry_run 展示 → 真写 footnote_bindings.json（备份旧文件 + 审计） |
| footnote_audit | 检查链接图：marker 无目标 / 目标不存在 / 重复绑定冲突 / 未引用注文 / 渲染产物链接覆盖（可选） |
| footnote_candidates(mode=endnote) | 章末/书末注专用：按编号 + 注释节文本配对，跨页允许（原 endnote_pair，2026-11-01 工具合并） |

### 8.3 渲染层

- stage3_epub：generate_epub 读取 workdir/footnote_bindings.json（不存在则 None → 旧行为）；_render_popo_body 用 binding 生成 noteref/回链（含标题内 marker，补 P3a 次级缺口）。
- stage3_export：md 的 [^id] 引用与定义按 binding；TeX 保持 footnote 自动编号，章末/书末注用列表，不造跨页链接。
- exam：可选 footnote_link_audit prop（覆盖率/悬空/重复/未引用；失败方向=少报）；本轮优先数据层 audit。

### 8.4 验收样例（试点书）

- defend：章末/书末注 26 条 + 前后页 9 条（注文已是 page_footnote，仍未链接）。
- baci：前页 7 条注文 + 标题内 ①（P3a）。
- born：单条注释（简单正例）。
- 回归：hanyu/liuqing/izuno 无 binding 文件时输出逐字节不变（或仅既有规则等价）。


## 9. 当前验证状态（2026-11-05）

前八节保留工具与渲染层的设计过程，不表示 backlog 仍未实现。当前准确接口以
`bca/README.md`、`verify` 工具说明和 `wiki/03-verification.md` 为准。

已实现的通用能力：

- 六类未绑处置轴、独立编号证据轴、text 目标写前拒绝、页图 artifact 的真实路径／哈希／页码校验；
- low 必须有 marker 页页图，medium/high 声明页图也必须校验；既有 low 或坏 artifact 不得绕过新入口假绿；
- `footnote_high_confidence_bind` 只处理唯一 high 且 page_footnote 目标，全书分批、截断即停、原子写入；
- 默认快照包含可选 footnote_bindings，后建文件回滚删除、既有文件恢复并保留 pre-rollback；
- 页级未引用注文逐条要求 continuation/no_marker_in_source，已引用跨页注只提示；OCR 漏号必须实际恢复；
- `1 The …` 这类空格分号注号的跨格式检查误报已修，未降低内容覆盖要求。

真书证据（全部在 `_regress/agent-runs/bca-quality-gates-001/` 隔离副本）：

- baci：0→121 绑定，exam NO_CHANGE，221390 字前后相等、real_loss=0；19 未绑和 19 页级待证仍在；
- defend：0→114 绑定，exam NO_CHANGE，601255 字前后相等、real_loss=0；78 未绑和 27 页级待证仍在；
- hanyu：0→88 绑定，270033 字前后相等、real_loss=0；67 未绑和 18 页级待证仍在；
- qinhan：无唯一 high 候选可自动接受，244 未绑、46 多源、48 页级待证，必须页图纠正而非猜绑；
- hanyu p19 页图有 ① 而 popo 漏号；qinhan p143→p144 有真实错号/页归属，均不得用共享注或续注名义放行。

**仍未关闭**：中低置信和共享注的页图处置、全书 OCR 错号恢复、文本完整性门禁、
Stage 2 `--skip-mineru` 跨书回归与完整产物亲读。 Unlimited-OCR 缺 AK/SK、MinerU 4.0
未接入、参考侧 842 字未比和首末删字盲区不能由绑定数量掩盖。上述结果不是“脚注类已收敛”。


## 已绑错配与物理页盲区（2026-11-06）

- `binding.page` 目前仍主要记录块起始页，不保证是 marker 的实际物理页；`medium/high + same_page` 的说明性证据也不要求强制页图。故**已绑不等于已证**，单 claimant 的语义错配可能同时避开 `note_multi_source` 与 unbound 统计。不要用覆盖率、无悬空或 `note_content_lost=0` 替代语义复核。
- 已验证的易错样例：p418 的块1931④⑤对应1936/1937；跨到p419的块1932④⑤对应1942/1943，⑥对应1944。v2 曾把1932④⑤错挂到1936/1937，虽链接和计数全绿仍被独立评审退回；v3 已按页图和实际EPUB/MD语境纠正并获 Approved（`independent-review-v3.md`）。该案例只证明这一块，不证明其他已绑映射。
- `note_multi_source` 已改为逐 claimant 证据；同块多 marker 必须另带对应 marker，缺 marker 不放行，空 slot 也保持待证提示。块级旧证据在跨块单 claimant 时仍兼容，不应被误认为已覆盖所有物理页语义。
- 当时秦汉仍有323未绑、45页级待证、40 contd、1 pseudo 未决（共409），全书 `verify.accepted=false`；raw `real_loss=8` 是8处有页图的结构字符修正，未清零。合法共享注的真书正例、后续≥2本无需手工兜底证据仍缺，脚两类未收敛。最新计数与证据见下节病例149。

## 病例149后续证据（2026-11-06）

- **嵌套注文全量审计与38段恢复**：原始 `.fn` 索引、类型和父块缺一不可；cap 前漏映射总数可见。`missing_binding`／唯一父块 `wrong_parent` 分别走 restore/relink；`wrong_type`、歧义、缺父和非法值只能 `nested_note_source_review`。秦汉18、baci20经原页复核和 `popo_insert` 恢复，原块与377／152 bindings不变；baci 41→21只移除目标20条，秦汉其它454未决不变。Task 1/2 scoped Approved，三格式/nav/链接/回滚通过。
- **共享注仍未取得跨书正例**：60项门禁与证据契约测试通过，但138组原始候选只在秦汉3个历史副本，70组目标为text；note223和minfa p181已证伪。扩展只读搜索的134个实际多源slot组同样全来自秦汉历史副本，19份扩展bindings也只有秦汉存在多源组，当前原样保留的共享组为0；秦汉p72/73、p77、p166/167与hanyu p386/p425等已核页证伪。`shared-positive/not-found.json` 保留完整范围：未逐组亲读134组，不能用合成fixture冒充至少两本合法真书样例，也不能把“未找到”写成“共享注不存在”。
- **双缓存来源**：BCA 现优先 `stage1_engine.json`，再回退 structure.engine 与旧目录。`discover_stage1()["engine"]` 仍是 Stage 2 别名，source_id 的真实源看 `dir/content_list_path`。minfa 证明旧目录顺序会误取 MinerU，正确源是 PaddleOCR；通用契约先RED后83项GREEN。
- **跨书注文漏号**：秦汉p15/p45、minfa p448/p498 原页注文①存在，Stage 1／Popo漏字。四块各只补一个①，正文不改，low绑定后秦汉377→379、minfa 0→2；verify秦汉454→452、minfa 1105→1103，均只移除目标2条且added=0。比较器每书real_loss=2均为占位符※→原页①，旧注全文保留、净字数不变，不能写成零损失。minfa34处标点归一化尚无同代码A/B，不归收益。派生回滚成立，缺bindings时新文件被删除。
- **当前级别**：通用窄能力＋真实跨书样例，不是脚註类本轮闭环候选或收敛。秦汉当前452未决=321未绑＋45页级＋62 unsupported＋9 blocked＋14 paragraph＋1 pseudo，QC2未锚＋1空章；minfa qc_exit=0仍有黄灯。十一项强制链与相关563项通过，全 BCA 1142项仍只有既有1 failure＋3 errors。证据 `_regress/agent-runs/bca-footnote-next-001/`。


## 裸符号脚注与一本合法共享正例（2026-11-07，病例160）

- 新增 `plain_symbol` 只处理同页注文首号佐证的裸 `*†‡§¶`，须紧跟正文词或句末标点；数学区、块首列表、乘号与成对星号强调不采纳，非数字编号不递增。候选、low写入、跨页提示、共享注与旧绑定审计共用 `_symbol_note_keys_by_page`／`_block_marker_occurrences`，并非把所有星号都视为脚注。
- 《Feeling Great》p20一处普通星号注、p164两个量表标题共用一条2004版权注，已按原页建立3条low bindings，未绑44→41、未决72→69，added=0；Popo与structure不变。EPUB／MD分别共享 `fn_3`／`[^3]`，逐claimant证据接受，缺一条或错页仍pending，派生回滚成立。**这是第一本合法共享真书正例，Task 3仍缺第二本，不能写跨书闭环。**
- TeX 的标题注现有行为仍是章末Notes全文兜底，**不在标题移动参数内发 `\footnote`，不是标题可点击**；p20普通正文为内联脚注。格式检查已同步合法符号注号、MD `[^n]` 与受同页证据约束的标题变体，实际缺文仍报missing。
- 相关578项OK，强制链及十模块exit0，全BCA 1164项仍只有既有1 failure＋3 errors。同代码增量real_loss=1对应两个未绑注占位符※及注文归位，保留content_preserved=false；旧EPUB另一条real_loss不属本轮。整书verify仍fail、69未决且缺toc/recall金标，QC exit1。证据 `_regress/agent-runs/bca-footnote-next-001/shared-positive/symbol-marker/`。



## 共享注实际 marker 页门禁（2026-11-07，病例163）

- `agent-44` 初审 **Changes needed（0 Critical／2 Important／1 Minor）**：共享slot未消费 `binding.page`，合法跨页marker证据可能被拒；注文页又可替代marker页，与Task 3冲突。当前 `marker_slots` 同时给 `page=block_page`、`block_page` 和 `actual_marker_page`（有效binding.page优先，块页兜底）；`verify` 逐claimant只接受实际marker页，注文页不再替代，缺证／非法页不放行。
- 两项独立RED证明注文页误放行和p6误拒；修后p6接受、p5／p20拒绝。61项契约、373项相关测试OK；旧pending字段与汇总页列表已保留。
- 《Feeling Great》p164已亲读，1187／1197→1201逐claimant接受，缺证或错页pending，72→69、added=0、accepted=false，hash不变、未apply／重渲。跨页形态是合成契约反例，**不是第二本真书**；合法共享正例仍只有1本，Task 3未闭环。强制链及十模块exit0，全BCA 1169项仍只有既有1 failure＋3 errors；fix1及展示项 scoped 均 **Approved（0 Critical／Important）**，pending.page=actual_marker_page，evidence_page_policy明确执行口径，expected_pages仅保留旧汇总展示。证据 `_regress/agent-runs/bca-footnote-next-001/shared-positive/gate-review-001/`。



## 跨书普通符号注与紧凑注号（2026-11-07，病例165）

- defend七处 `plain_symbol` 经逐页证明均为普通校勘／异文／手稿注，目标不同，**不增加共享正例本数**。现有low绑定0→7，未决422→415，added=0，accepted=false，Popo／structure不变，QC exit0；派生回滚恢复原五文件并删除新bindings。
- 603 `*“...` 无空格曾被归一误报缺文。`_coverage_needle` 与 `_footnote_needle` 现仅在已类型化page_footnote上剥块首注号及空白；私有旧调用与 `*literal emphasis*` 保留，真实缺文继续报missing。符号4项、相关380项OK；格式54项仅既有normalize NameError，全BCA **1177项**仍只有既有1 failure＋3 errors。
- 七组三格式语境、href和注文均已亲读。EPUB旧自动链接175/308/687/825/896，新增602/926；MD新增602。real_loss=0、content_preserved=true，chars −1仅一个※占位符归位。旧重复定义不归新增，不按7条绑定推断链接增量。
- 证据 `_regress/agent-runs/bca-footnote-next-001/plain-symbol-crossbook-001/`。**这只是普通符号注跨书样例与归一窄修复，合法共享正例仍只有1本，Task 3和总Goal未完成**；独立复核 **Approved（0 Critical／Important，3 Minor证据呈现项已补）**。


2026-11-12只读尾注分诊（病例196，非修复）：第三书697正文marker，库存671逻辑注文=198 page_footnote＋473 text_run，不能把198说成全书注文总数。endnote默认60页范围得182候选，改本次请求400得697，均medium／high=0。六个章域的1号都指向引言note465/p214；开发端亲读p16/29/78/214/216/233，第一／二章应分别对p216和p233的本章1号，而非引言视频注，已得跨章错配反例，不是合法共享注第二本。

仅在隔离副本dry-run：引言正确同号与故意跨章错对均通过结构校验（written=false），text目标676被明确拒绝。结构干跑不是语义验收，不能丢掉竞争警告或把medium批量套到所有章节。未bind、未改型、未改变默认60、全文件SHA保持、无新增API/OCR／模型／渲染或代码测试；代码链仍引用此前865项，不冒充本案重跑。证据当前run的endnote-feasibility.json、endnote-dryrun-boundary.json与endnote-feasibility/source-pages。

下一步先给正文章域→尾注章域的可复核范围证据及同号跨章负例，再决定策略提示／现有显式绑定／新归属契约，不能先提高置信度或把全部page_footnote改text。通用自动归属若改变匹配语义仍需提案批准；单样例合法绑定也不等于类关闭。


### 2026-11-12 尾注识别库存与源OCR重复（病例197，只读）

病例196的671是当前工具识别出的逻辑注文数，不是原书全部真实注文金标。开发端亲读PDF p233/249/276：181号注是普通注文，却保留title；第四章1/2/3号都是真注，第三条1363字符超过 `_text_note_item` 的1200上限，打断 `_detect_text_note_runs`，使前两条不足3连也不进入库存，4号恢复被识别。显式notes区按数字开头扫描共43个未进入库存的疑点（含已核样例），只有上述选定样例核原页，不能把43全部判真或自动改型。现有守卫漏识别时不自动绑定，失败方向保持不动作；未放宽上限/连数或匹配规则。

p249纸书151号只一条，Stage1 raw index1460已把150和151合进同框，index1461又独立151；普通草稿与当前Popo828/829均原样继承，实际EPUB两次“151. See Chan”。这是源OCR重叠重复存续，不是本轮BCA新造，不能无原页证据删整块150或全局去重。证据 `evidence/endnote-domain-gaps.json`、`endnote-feasibility/domain-source-pages/`。原冻结全SHA保持；没有改数据/生产代码、API/模型/重渲/新测试。下一步按源重复、块角色、长度断run、章域归属分别举证；新自动识别语义先提案，当前三待批契约不扩大。
