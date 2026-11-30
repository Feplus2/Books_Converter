# 02 结构系统：锚点与层级语义（本仓库的复杂度核心）

> 改这一页所述的任何规则前，先读 FIXLOG 对应病例。所有守卫的失败方向
> 必须是"不动作"。

## 两个真值来源

| 来源 | 性质 | 风险 |
|---|---|---|
| 印刷目录页 → LLM 提取的 `toc_entries` | 文本+层级+印刷页码，绝对真值 | 采样截断（`_PAGE_CHARS`，现 4000）、LLM 编造（无目录页时）、伪造指纹 |
| ~~PDF outline/书签~~（**病例 028 起弃用**） | 曾作最高优先级先验 | 假目录/泛名条目/页码书签洪水三连毒化（病例 019/022/027）——形态不可控，不再注入；`_read_pdf_outline` 保留备查 |
| 前后页词表（`_anchor_frontmatter_lexicon`，病例 028） | 前言/序/版权页/后记等规则锚定，锁 L1 | 词表刻意保守（导言/Introduction/附录/参考文献/目录不收）；目录页与同页多命中整页跳过 |

伪造目录硬兜底：两个目录页识别器都没找到目录页 → 丢弃 LLM 目录；
≥80% 条目页码与标题块扫描页全等（抄了标题列表页码）→ 丢弃。

目录页采样与兜底（病例 029/030/031）：轻量兜底采样窗不足 15 页时本地
探测目录页并扩窗（`_find_toc_page`）；LLM 交付 0 条且探到目录页时
`_rule_toc_extract` 规则提取（条目尾页码/作者行归并/长段落滤除）——
端点内容过滤（GLM 1301）拒答政治敏感目录时的最后一张网；
`_normalize_title` 剥 LaTeX 命令/上下标与 HTML 标签（病例 024/031）。

## 锚点匹配规则（`_match_anchor`，stage2_common）

归一化（`_normalize_title`：剥脚注上标/装饰前缀/去 $ 与空白/casefold/
弯直引统一）后按序：

1. **精确命中**（含 `_PROBLEM_PREFIX_RE` 剥离键：'Problem 3.1. X' → 'X'，
   词表限定+必须带数字；病例 024）；
2. 块是锚点前缀（**块归一化键须 ≥3 字符或含 CJK**——单字母 'A' 曾前缀
   命中 'Acknowledgments'）；
3. 块是锚点尾部（分隔页模式，取最短）；
4. 锚点是块的前缀（目录截断，限长锚防 '1.1' 误配 '1.1.2'）；
5. 块是锚点子串（**须覆盖锚长 ≥40%**——单词块 'Depression' 曾子串命中
   分区条目锁成幻影 L1）；
6. 模糊兜底（有界编辑距离；**超限必须拒绝**——`_edit_distance_le` 超限
   返回 limit+1，旧的 best_dist=3 曾照单全收；系列守卫：块=锚点+数字/
   字母后缀是系列另一项，不得命中）。

`_build_anchors` 拒收退化条目（有效字符 <3 且无 CJK，如截断残渣 'VI.'）。

## finish_structure 的执行顺序（stage2_common.py，顺序即语义）

```
重页丢弃 → 轻量兜底（metadata/前后页/toc_entries）
→ outline 清洗+泛名层级重建（normalize_generic_outline_levels）+采用
→ 目录页码修复 + 目录页识别（降格集只取 ≤25 页：章首 mini-TOC 防护，病例 023）
→ 伪造目录判定 → front_matter 目录边界修正
→ _calibrate_levels（锚定校正）：
     目录页标题降格 → 锚点救援（噪声类型 header/footer/page_number 永不晋升；
     纯文本块过位置闸门：已锚定标题估计 印刷页→扫描页 偏移，±8 页；
     引擎已标标题的块豁免闸门——罗马页码/附录另起页码 regime 下偏移不成立）
     → 图注几何过滤 → 形状栈
→ _anchor_generic_outline（泛名书签位置锚定：书签页=扫描页真值；
     候选 title/header/text，页顶优先 bbox y1；纯文本晋升 ≤45% 页高闸；
     拒绝 'N.M' 本章小节；记 _pos_num）
→ _rescue_by_page（页码救援/合成：偏移众数 <3 票放弃；
     合成块只插稀疏页；节级只晋升不合成）
→ _dedup_anchored_titles（锚点身份查重：同条目多块留一；
     目录序三明治一致性择优——唯一命中锚点作骨架，候选须落在骨架相邻
     锚点的目录序区间内；与译文无关，病例 021）
→ _veto_junk_titles（无锚垃圾否决：单字母/单 CJK 字/署名行/单个英文词；
     复发 ≥3 的相同短标题豁免——'Summary'/'Exercises' 章末小节；锚定豁免）
→ _sink_unanchored_plain（无编号无锚标题下沉到最近锚定下一级——
     "目录里没有的标题不许浮到章级"；字号阶梯只许再下沉不许上浮）
→ _global_level_pass（LLM 全局一致性定级；锚定块锁死跳过）
→ 写 popo_blocks.json → popo.build_tree（tree 仅供 QC）
```

## 不变量（invariants）

- **锚定即锁死**：`_anchored=True` 的块，下沉/全局定级/否决器全部跳过；
  锚点是比几何、比 LLM 票都强的证据。
- **目录里没有的不许浮上来**：无编号无锚标题一律深于所属锚定章。
- **查重看身份不看文本**：同一条目的多个标题块 = 同一章（译文措辞差异
  不影响）；stage3 的相邻近似章合并是兜底不是主力。
- **噪声永远不是标题**：header/footer/page_number/aside_text/discarded
  不参与晋升（唯一例外：泛名书签位置锚定的页顶候选——书签页是章首页，
  页顶 header 即章题，病例 022 追记）。
- **目录富化不得误写源标题**（病例260）：目录匹配与源文字替换分开。只有至少三条独立精确标题形成页码支持，或同页存在互补标题碎片，才允许以完整目录文字富化；孤立书名后缀、注文短题或证据不足均保留源字。模糊短题不能自行决定偏移再证明自身可改写。
- **内容永不丢**：降格/否决/查重只改 type/level，文本块始终作为正文段落
  渲染。

## Stage 3 切章与 nav

`_spine_from_toc`（用词形定 partition/spine：part/编/罗马数字 'I. …'/
'Section IV' → 分区；chapter/第X章/'12. …' → 章。**多级编号 '1.1'/'5.5.1'
有 (?!\d) 前瞻，永不触发章词形**，病例 023）→ 失败回退启发式
（spine=最小标题层级，顶层多为分区词形时再深一级）。

线性切章：`level ≤ partition` → divider（编）；`level ≤ spine` → chapter；
`level == spine+1` → nav 子标题；更深只出 h 标签。**章级判重只许同 kind
合并**——分区页与首章仅一词重合也会被吞（'STRUCTURE' vs
'Crystal structure'，病例 022 追记）。

`_body_range`：front_matter 之后 ~ back_matter 之前；`toc_source=outline`
时泛名条目页码回收正文起点（LLM 前页分类波动的防护）。章号显示：
`_pos_num` 块补 'N. ' 前缀（display-only）。

`epub3_pages` 关闭：管线不产 pagebreak 锚点，开启时 ebooklib 会把脚注回链
收进 page-list（fnref_* 进目录的病例 019）。

## 已知边界（不要"顺手修"）

- 字号聚类（`_height_ladder_map`）只许下沉：bbox 高度是检测区域高，
  在扫描件上无分离度（Feeling Great 实测真章标题比值 0.12–6.11）。
- LLM 不定性（前页边界、目录条目数、首票层级）是固有噪声轴；守卫要
  对波动鲁棒，不要对单次输出过拟合。
- 超长多行章题（150+ 字符跨页拆块）锚不上属既有局限（Born a Crime
  ch10/12/14）。

## 规则层收口：R1–R5（第 6 场，2026-10-31，已冻结）

按「规则层与 BCA 分工边界」（docs/BCA-方向-2026-10-30.md §13）只修确定性缺陷；本轮源码：

- **R1 popo/convert.py::_unescape_md**：文本块反斜杠加美元/下划线工件保守反转义；混排数学区/LaTeX 定界整段原样。
- **R2 popo/convert.py header 几何分类**：页顶篇形状运行头 skip；页顶同文本≥2 次=运行头整类 skip；正文位 header → text 且不参与首现去重；页顶唯一 header 保留首现 text（旧行为）。
- **P2-B stage2_common.py::_dedup_anchored_titles**：同名锚点组按扫描页团簇细分（相邻页差≤8）；跨章重名真标题各自保留；level 不同/锚点无页码/目录页沿用旧目录序择优。
- **P1-B' stage2_common.py::_rescue_truncated_part_titles**：page=None 顶层条目 + 短篇题形状 + 同页副题含条目键 + 候选唯一 → 截断篇题提升 title（不改 content/不写 toc）。
- **正文位 header 闸门豁免**（_calibrate_levels）：source_label=header 且 bbox 下缘>0.10 且精确命中锚点 → 豁免 ±8 页偏移闸门。
- **R3 stage2_common.py::_classify_text_note_runs**：章末连续编号 text 注文 → page_footnote（1..k 连续≥3、同一编号族、跳号≤1、目录页跳过、章末标题守卫、不删内容）。病例376补齐两条保守边界：普通正文段不再是可跨过的“杂项”；遇其它编号族或已有注文的重新起号则终止当前候选。只有来源明确的header/footer/page_number/aside_text仍可在后续标题前越过。真实苏联普通缓存中存在正文列表误升注文的同型反例；44项边界测试及33文件1473项链通过。真实交付品中83个源text的原page_footnote回text，p102／p275／p825–826不再新增※且正文原序／文字已读，真实注文保留；83个不是逐块人工验收数，其它结构波动与14项差异另行归因，p2／目录／段界旧缺口保持。376默认旧候选的反证与fresh已验，旧输入不会因规则改变自动重算；378来源身份候选与默认处置另验，不称注文类闭环。
- **R4 stage2_common.py::_fix_matter_boundaries_by_titles**：front matter 内出现锚定 toc 的正文章题 → page_end 收窄；back matter 唯一完整标题可提前、推后或在声明区间内校正起点。label 未命中时，仅 notes/bibliography/index 可用结构类型对应的唯一完整 TOC 标题交叉取证；同页多标题须每个标题均精确命中 TOC。类型不符、目录证据不足、标题多义或区间非法均不动作。相邻两项均有标题证据时同步相邻终点。**不做**后页按标题拆分（曾试，因 light 元数据页码 regime 方差过触发，已回滚）。
- **R5 stage3_epub.py::_prefer_popo_page_types**：前后页渲染优先 popo 类型（同页文本匹配才标 page_footnote，不增删块）。
- **收尾守卫 **：_demote_titles_on_toc_pages（目录页 title 降回正文）；toc_guard = repair 检测 ∪ front_matter type=toc 区间。

回归与残留见 FIXLOG 病例 077；§13.2 是该阶段基线，后续病例169／258／260的窄守卫见对应章节，不以“冻结”回滚已验证修正。


## 图表、短 footer 与跨页 marker 增量（2026-11-05）

> 上述 R1–R5 的冻结是历史阶段，不代表后续缺陷已收敛。本节只记当前获批方向下的窄守卫；
> 真实书的独立终审状态以 HANDOFF 为准，不能用本段替代验收。

- **短圈码 footer**：页底、全书唯一的短圈码文本，在同页正文有同号 marker，或存在“页底长块＋同串唯一＋下一内容页”的跨度线索时，原样恢复为 `page_footnote`。重复文本、页顶、块首列表、重复 footer 或无同号证据均跳过；长 footer 的既有正文救援不变。不得把任意短 footer 猜成注文。
- **chart**：有原始 `img_path` 时保留 `image` 与原始 `chart_caption`，不再随噪声类型整批丢弃；无资产或题注时不虚构。caption→image 的来源身份保留，后续 Popo 关联与渲染继续使用该关系。
- **caption 脚注**：`image_caption`／`table_caption` 可以承载 marker，候选、写入口、渲染预校验共用容器白名单。EPUB/MD 在真实 caption 位置生成 noteref，alt 保持纯文本；没有 binding 时保持旧渲染。
- **嵌套图表注文（2026-11-06）**：`image_footnote`／`table_footnote` 保留原角色和原数组索引，以 `<原source_id>.fn<索引>` 链接同类型父块，不改称 caption，不靠文本相似度猜图。缺父块、错类型或非法后缀不链接；模型普通配对与大块包含都不得覆盖。BCA 恢复要求原字段逐字唯一匹配并核验父块，链接只作用于本批新注文，不重写旧块；有注文的图片不再把注文延迟到后续正文后。首轮为通用窄能力与指定跨书样例，见病例148；后续全量审计、38段跨书恢复及source_review边界见 HANDOFF／病例149。
- EPUB 按页渲染的 Stage 3 图片分支直接读取该图原有的 `image_footnote` 列表。非空字符串按原序输出在图和原 `image_caption` 之后，各自独立成段；缺图资产时保留可读注文。绑定脚注和无绑定路径共用此分支。Popo 正文及 MD/TeX 仍由各自既有的父图映射处理。2026-11-11《朱镕基传》四条前页注文的成品验证见 FIXLOG 病例175。
- 前后页已从Stage 1恢复的footer文字由 `_prefer_popo_page_content` 采用。仅限Popo type=text且保留source_label=footer、同页唯一位置、原文相同；源／Popo位置歧义、错页、原文不符均不动作。正文范围仍走既有Popo路径。该规则让正式 `popo_insert` 恢复的出版者行进入EPUB，来源角色须先亲读，规则自身不自动选择或晋升页脚，见病例181。
- **跨页块候选**：仅同页同号重复歧义中，同一 marker 串唯一且下一正文块在下一页时，追加下一页同号注文的 medium 候选。原候选不删、不升 high、不自动改绑；块中位置也可能成立，不能只查块尾。源 PDF 文字层乱码时不能用文本后缀伪造实际页证明，仍以页图为准。
- **实际 marker 页的 low 写入口（2026-11-07，病例156）**：块 `page` 只代表合块的起始页，不证明每个 marker 的物理页。low 可显式传 `page=实际 marker 页`，但必须附该页真实 `page_image`；有整数块页时 medium/high 不得覆盖，错误页码/hash 整批拒绝。写入后的 audit 按保存的 `binding.page` 复核，不再用块起始页误拒。`marker_page=None` 与 preserved/rebuild 旧路径不属本切片修复，后者由 audit 页图校验兜底。页图机器校验不含图像语义，仍须亲读。候选中的下一页提示仍不是实际页证明，不自动改绑、不冒充共享注。证据 `_regress/agent-runs/bca-footnote-next-001/actual-marker-page-001/`，不是脚註类闭环。
- **非数字编号不形成连续注文（2026-11-07，病例157）**：`_detect_text_note_runs` 仅允许 `number/circled` 按 +1 形成 run；alpha/symbol 不递增、不晋升，避免把技术规格列表误作注文，也避免字符串与整数相加导致整本扫描崩溃。数字／圈码识别保持，非数字并非一律判非注文，只是本条自动晋升路径不采纳。`_can_join_section` 同样仅对数字／圈码做 +1，非数字编号按 `gap==0` 保留同页分节，不能把真实 `page_footnote` 删掉。数字→非数字可同页合并，非数字→数字则不合并，混排方向不对称列为Minor挂账，不为它扩写无真书证据的规则。两条路径均有独立RED→GREEN，证据 `shared-positive/non-numeric-note-runs-{red,green}.log`、`non-numeric-page-notes-{red,green}.log` 与机械书实际扫描。
- **同块同串重复**：不能把同一块内两个同形 marker 强行映射到不同注文。确属不同物理段时按原段落／页图拆分并保留 contd，文字拼接与原块一致；不为了兼容绑定数量发明通配规则。


## contd 阅读序写守卫（2026-11-07，病例151）

- `contd` 的目标块存在仍不足以证明阅读序合法：正向区间若夹着未作为续写目标并入链的独立 `text/list_item`，Stage 2 模型回写与 BCA `popo_update/popo_insert` 均不得写入该声明。判据共享 `popo.inference.independent_text_between`，BCA 在完整 prospective 块表上校验，失败方向是不动作。
- Stage 2 的豁免目标只来自既有 contd 与已实际采纳 pair，按不动点接受并重试暂缓项；被拒或非法 pair 不提供豁免。直接续写、只隔脚注、中间块本身已是目标的特殊链保留；跨 title/image/table、自指与环仍由只读巡检处理，历史数据不批量清洗。
- 两书五条目标清理与三种产物状态见病例151及 `_regress/agent-runs/bca-footnote-next-001/contd-cross-book/`。这只是通用窄能力＋跨书样例；冒号引文自动合并、越界pair、静默丢对和后续新书证据开放，不称连续性类闭环。


## 冒号缩进引文的几何守卫（2026-11-07，病例152）

- 同页源文本以冒号收尾且下一文本块左缩进增加≥0.025时，自动规则不得把后块并入前段。`_bbox_x0` 统一0..1与Stage1千分比，缺／非法bbox不多拦；跨页、其他标点和小缩进保持旧行为。`_previous_text_bbox` 也包含 `title(level≤0)`，避免把章题碎片的坐标错取成更早正文。
- Popo `_render_popo_body` 与 `bca/scan_tools.py` 共用该判据。前页 `_render_pages_html` 及 binding 路径先按边界切组，组内仍走 `_merge_broken_paragraphs`；旧引擎正文未覆盖。显式contd仍按声明合并，不把几何候选数当实际修复数。
- 秦汉19处与defend 1处实际拆分均有触发清单；章题517→518不拆，baci/born负例不变。证据 `_regress/agent-runs/bca-footnote-next-001/contd-colon-indent-005/`。病例152及独立fix1只支持通用窄能力＋正负例，不是连续性类闭环。


## Stage 2 非法 pair 索引与异常日志（2026-11-07，病例153）

- `stage2_hybrid._contd_pair_indices` 只接受 dict、非bool整数且 `0<=src/tgt<len(blocks)`，越界／负索引丢弃并记录；接受与最终检查异常记录类型和消息，不再静默。bool／非int／非dict只是防御边界，生产pair已由 `extract_label1` 转为int。
- 豁免目标仍只来自实际采纳pair；初始化空集与函数初始contd=-1一致。合法回溯和自指不变，不动点逻辑不改。上游 `extract_label1` 文本行解析丢弃不在本切片。
- 越界目标与负索引均有RED→GREEN，9项用例、相关493项通过；独立复核 Approved，完整回归见 `_regress/agent-runs/bca-footnote-next-001/contd-stage2-pair-001/`。当前只是通用窄能力＋合成用例，不是连续性类闭环。


## 图版转录三要素检测（2026-11-07，病例154）

- `pseudo_text.facsimile_transcript` 只处理一种窄元数据形态：Stage 1 空白 text 占位＋同页“书页”题注＋同页转录文本横向交叠且纵向重叠≥0.8，source_id唯一且Popo内容逐字一致。缺任一项不报，high只进verify待证，绝不自动删除。初版跨页污染639条已由同页条件关闭，原始日志保留。
- `_pseudo_stage1_bbox` 统一0..1与千分比；内容一致防止换缓存后的索引漂移。该判据不是长宽比／繁体比例检测，也不宣称通用图版识别。
- 秦汉1736以原PDF full-framed裁片替代，含装饰边框和左右留边，原块归档。默认未决449→446，added=0；real_loss=1、content_preserved=false是转录换图版的解释性差异，不是零损失。accepted_exceptions为空表示直接移除；missing_real=1有归档解释。最终派生回滚通过。证据 `_regress/agent-runs/bca-footnote-next-001/facsimile-transcript-001/`。


## 历史 contd_blocked 的处置边界（2026-11-07，病例159）

- `contd_chain` 能报出越过独立正文或标题的历史声明，不等于这些声明可以机械合并。先读源段、区间内独立块和原页；源段已完整且目标无关时只清 `contd`，不重排文字。秦汉6条与defend4条均走现有 `popo_update`、双快照、真实三格式和派生回滚。
- `independent_text_between` 只负责独立 `text/list_item`，标题由只读扫描另行报告。本轮标题案例的逐页分诊**不是**把标题纳入写闸门，也没有新增生产语义； defend 其余 blocked／unsupported 仍待逐条证据，不能随目标数量下降宣称连续性闭环。
- 证据 `_regress/agent-runs/bca-footnote-next-001/contd-residual-001/`。秦汉442→432、defend429→421，added=0；真实收益为24个三格式实例段界改善，另6个只是元数据纠正。当前等级是现有检测＋两书样例处置，不是连续性本轮闭环候选。


## 同页符号注文与标题显示（2026-11-07，病例160）

- `_symbol_note_keys_by_page` 提供同页注文首号索引；`_block_marker_occurrences` 只在该索引有同符号注文时补充 `plain_symbol`，且符号须紧跟正文词或句末标点。数学区、块首列表、乘号与成对星号强调均不采纳，非数字编号不递增。候选、low写入、跨页提示、共享注与旧绑定审计共用，不把裸星号全局脚注化。
- `check_format_consistency` 对合法符号注号＋空白前缀做归一，MD标题剥 `[^n]` 引用编号。标题原文优先匹配；只有同页注文佐证的末尾符号才额外提供去标号候选，不把所有星号删去。旧私有调用可自行建索引，纯数学空needle仍跳过，真实缺文继续报missing。
- TeX 的 `h_inline` 仍有意把标题注放章末Notes，不在移动参数的标题命令内发 `\footnote`。这是内容兜底，不是标题可点击；普通正文用内联 `\footnote`。证据 `shared-positive/symbol-marker/`。只有一本合法共享正例，第二本与脚註类闭环未完成。


## 真实标题的 contd 写守卫与时序（2026-11-07，病例161）

- `independent_text_between` 除独立 `text/list_item` 外，也返回非空 `type=title 且 level>0` 的独立标题。标题已被既有／已采纳 contd 目标纳入特殊链时仍豁免，正文型 `title(level<=0)` 不阻断。Stage 2 与 BCA `popo_update/popo_insert` 共用该判据，失败方向是不写。
- Stage 2 在续写回写前把所有 `level=-1`，标题模型随后才赋级。因此 `level` 不可用时只回退到原始 `source_label=title` 且 `title_level>0` 的块；`source_label=text` 的OCR误晋升不当章界。空content、非法索引与bool仍不动作。
- 真实1458→1461与1911→1913曾被旧守卫接受，现均拒绝，六文件hash不变，未apply。相关571项OK；同夹具旧／新对照保留 `text_level=2/3` 和重置时序，不用无标题夹具冒充缺陷。证据 `contd-title-guard-001/`。**这是写守卫窄修复，不是连续性类闭环；image/table特殊边界仍靠巡检。**


病例161边界复审（历史）：初版仅认原始 `source_label=title`，不覆盖 MinerU 式 `text/text_level` 标题。秦汉106个 `type=text,text_level≥1` 的 Stage 1 记录，Popo标题 `text 108/header 3/title 0`；defend为 `text 16/header 10/title 0`。当时的边界测试随后由M1与病例162的新测试取代，不再代表当前规则。


## MinerU 序号文本标题的受限回退（病例161 M1，历史阶段）

- 真实1459、1460、1912在 Stage 1 均为 `type=text,text_level=2`。M1曾以 `_NUMBERED_HEADING_RE` 限制文本标题回退，相关573项OK，fix2回归已留存。这是当时的有限补全，**序号要求已被病例162取消，不再是当前实现**。
- 当时秦汉106个结构性候选有97个命中序号正则，9个无序号章题／碎片未覆盖；defend未按序号正则量化。97/9仅作历史证据，不能外推其它书的有效率。旧测试名 `test_stage2_text_source_heading_fallback_is_outside_scope` 与 `test_stage2_unnumbered_text_source_heading_stays_outside_scope` 已被新语义取代，不应恢复。证据 `contd-title-guard-001/compare/source-label-coverage.json`。


## 结构性 text_level 回退与装饰排除（2026-11-07，病例162）

- 原始 `type=text,text_level≥1` 在 `popo.convert` 中已以 `title_level` 发出 `type=title`，Stage 2 在续写回写前重置 `level=-1`，因此最终level不可用时需要读取结构性 `title_level`，而不是靠序号硬猜。
- 当前回退要求 `source_label in {title,text}`、正 `title_level`，且content至少含一个字母（`isalpha()`，包括中文）或ASCII数字。序号不是必要条件；`source_label=header`、缺失／非法 `title_level`、空content、纯 `*`／`+`、`①`、`１２３` 不阻断。原始 `level>0` 与contd目标特殊链保持；这不是把所有 `text_level` 晋升都当标题。
- `test_stage2_unnumbered_text_source_heading_is_blocked_when_structural` 覆盖无序号真标题；`test_contd_missing_structural_title_level_is_not_heading` 保留无元数据负例；`test_contd_symbol_only_title_level_is_not_real_heading` 与 `test_contd_non_ascii_digit_only_title_is_not_real_heading` 覆盖装饰和Unicode数字符号，同时保留 `余`、`3` 正例。相关575项OK；fix4强制链及十模块exit0，全BCA 1166项仍只有既有1 failure＋3 errors。
- 初审为 **Changes needed（0 Critical／1 Important／2 Minor）**，针对旧文档、Unicode数字及测试命名的修补已完成；fix1 scoped **Approved（0 Critical／Important，1 Minor证据字段已补）**。证据 `contd-title-guard-001/structural-fallback-001/`、`independent-review-fix1.md` 与 `compare/defend-structural-noise.json`。**这是结构性候选的写守卫，不是全部MinerU标题或连续性闭环。**



## contd 验收证据的目标身份（2026-11-07，病例164）

- `contd_chain` 的 `keep` 页图除源块、动作和页码外，还必须带 `target_block_id=候选contd`；缺目标、错目标、候选缺合法目标均不放行。目标字段只用于contd且须为非bool整数，不能静默丢弃。
- `merge/clear` 的页图同样须对齐目标，但blocked仍必须实际处置后重扫，不能用动作声明验收。`paragraph_continuation` 有 `declared_contd` 时须对齐 `declared_target.id`，未声明时不强加过滤。`evidence_target_policy=contd_target_block_id` 明示口径；pending.target_block_id保留申报id，evidence_target_required表示未解析。
- 这是默认验收证据的身份窄修，不替代 `independent_text_between` 的写入守卫，也不自动合并、清除或重连contd。初审Changes needed后，fix1与展示项均 scoped Approved；真实秦汉paragraph 7／声明2、defend 116／声明115，缺目标0。证据 `_regress/agent-runs/bca-footnote-next-001/contd-evidence-target-001/`，不是连续性类闭环。



## 紧凑符号注号的归一（2026-11-07，病例165）

- `page_footnote` 块首 `*†‡§¶` 注号允许无空格，和 `_note_leading` 一致。`_coverage_needle` 与 `_footnote_needle` 通过 `allow_compact_symbol` 复用同一判据：类型化注文剥开头注号及空白；私有旧调用默认保持原口径，`*literal emphasis*` 不剥，真实缺文仍报missing。
- 这不是全局星号识别：候选／绑定仍要求同页注文佐证、正文词或句末标点相邻，并排除数学区、列表、乘号与成对强调。类型化仅用于三格式归一，不能反向把任意文本晋升脚注。
- defend七处普通样例经现有low绑定、三格式和派生回滚验证；各目标不同，不是共享注。证据 `_regress/agent-runs/bca-footnote-next-001/plain-symbol-crossbook-001/`，不是脚註类闭环。



## 真实 contd + keep 与段界处置（2026-11-07，病例166）

- `keep` 只证明源段与目标在原页上应是独立段，不给错误contd背书。提交时必须带 `target_block_id=候选contd`，并匹配真实页图与hash；源块或目标改变不能复用旧证据。
- 秦汉187→188、defend 175→176均通过真实keep验收。后续清除误标只改contd字段，若原渲染曾强制并段，正确结果是目标段分离，不能统称为“仅元数据变化”。文字与nav不变、real_loss=0、回滚成立。
- 这是现有门禁的两本真实正例，不是连续性类闭环。`agent-44` scoped **Approved（0 Critical／Important，3 Minor证据呈现项已补）**；apply结果和摘要直接记录目标188／176，重放文件经路径和SHA256复算。其余unsupported／blocked、跨image/table及后续新书仍开放。证据 `_regress/agent-runs/bca-footnote-next-001/contd-keep-crossbook-001/`。


## 索引条目不是普通连续段落（2026-11-07，病例167分诊）

- `popo/inference.py::merge_rules` 与 `filter_contd` 不区分索引主条目／子项；相邻索引项之间通常也没有独立正文或真实标题供现有写守卫阻断。跨书样例证明不同索引主条目可被误标 `contd`，不能只靠模型语义或句末标点处置。`stage2_vlm._rule_contd` 在未改缓存上直接产生目标三对（`vlm-rule-probe.json`），故确定性规则入口也必须覆盖。`_INDEX_ENTRY_RE` 可复用词条形状，但目录先验 `_cut_index_tail` 不得用于删正文，标题密度降格不等于主从条目判据。
- `structure.back_matter.type=index` 不是充分的版式真值：declared范围内可能有普通正文或作者页，真实索引也可能落在 supplement。角色标签只能辅助，不能单独触发跳过或清除。
- 新版式判据尚待用户架构批准，当前没有自动索引边界规则。设计必须区分新主条目、合法子项与 `(continued)` 续页；对已有错误声明只报候选，页图复核后才清除，失败方向是不动作。草稿 `DESIGN-DRAFT.md` 与 `design-matrix.json` 已明确hybrid候选＋写回复核、VLM规则与BCA共用判据；初审I-1已关闭，fix1 Approved，剩余不确定状态枚举Minor已补，但不代表用户批准实现。
- 产物验收须分格式：本病例三例EPUB独立分段，MD／TeX错误接行。不能用EPUB结果替代MD／TeX段界验收，也不能把这一增量称为连续性类闭环。`agent-44` 独立证据复核 **Approved（0 Critical／Important，3 Minor呈现项已补）**，但新版式判据仍未获架构批准、未实现。证据 `_regress/agent-runs/bca-footnote-next-001/contd-shape-triage-001/`。


## 跨页注文续接（2026-11-08，病例168）

- `page_footnote` 的续页可能标为下一页 `text`。`_footnote_contd_continuations` 只接受：相邻块、目标页=源页+1、目标类型=text、`merge_rules` 通过、目标不是新编号注；缺合法id/page、目标不存在、独立编号注、完整源注或非相邻目标一律不消费。deferred binding 明确排除在本条收集路径外。
- 目标去除前导空白后以 Unicode 大写字母开头时，不自动归并，保留原正文路径和 `blocked` 待复核。这只是当前歧义场景的 fail-closed 限制，**不是“大写必为正文”**；合法大写续注可能被误拒，须凭页图另行处置，不能反向自动清 `contd` 或绑定。四条真实续注均为小写起始。渲染实际并入时记录 `跨页注文续接并入: N 处`。
- 收集到的续文通过 `_dehyphen_join` 并回源注，目标不再作为正文重复渲染。它不修改 Popo、结构树或 bindings，也不是把 text 强制改成 page_footnote。
- `contd_chain` 对同型关系报 `note_continuation`，与正文 `blocked` 分开。默认仍须 `contd + keep + target_block_id`＋对应页图才能 accepted_exception；绝不因新类型自动验收。现有独立正文／真实标题与特殊链保持原语义。
- 真书四条续注原先是源注截断、续文在正文末尾，现归回源注。raw `real_loss=4` 是位置迁移而非丢字，`content_preserved=false` 保留原判；字符差仅一个连字符，必须给出逐注和逐格式证据，不能用比较器假绿替代亲读。
- `test_deferred_note_contd_does_not_collect_continuation` 补上了 deferred binding 的专属跨页三格式表征：同一份夹具不排除deferred时会被收集，绑定后注文不并入目标，noteref／注文各一次。它验证既有排除行为，没有生产代码RED或新修复；目标是否被普通正文规则接段不在该测试范围。证据 `_regress/agent-runs/bca-footnote-next-001/deferred-contd-001/`。
- 当前只有 defend 的213→214、336→337、474→475、485→486四个真实样例，baci/born/qinhan仅作无此连接的反例；deferred补证是合成夹具，不是第二本真书正例。这是通用窄能力＋真实样例，不是跨书脚註或连续性类闭环。证据 `_regress/agent-runs/bca-footnote-next-001/contd-blocked-triage-001/`。


## 后页区间与兜底去重（2026-11-08，病例169）

- `toc_entries.page` 是印刷页码，`back_matter.page_start/page_end` 是PDF物理页码，不能混用。`stage3_epub._body_range` 从back_matter起点决定正文终点；错误的起点会把正文段拆到后页，不是简单清除 `contd` 就能修复。
- R4后页对齐要求唯一真实标题；同页多标题只有每个标题都有精确 TOC 证据才允许，其他多标题不动作。病例258另证实 label 可能由模型写成中文，不能要求中文显示标签与英文标题字面相等，也不应添加中译英词表；只在 label 未命中时以结构类型与唯一完整 TOC 标题互证。类型不符、重复标题、缺少目录证据或输入区间非法均不动作。匹配成功后，`coverage=unassigned_nonempty` 的兜底区间若被另一个非兜底区间完整覆盖，才可对重复区间元数据去重；部分覆盖、非兜底重复、残余重叠均整组不动作。该去重不改变块内容，覆盖完整性由 `_complete_matter_coverage` 另行证明。
- 成功提交后 `changed["removed_supplements"]` 记录实际去重数，日志为 `后页兜底区间去重: N 段（完整覆盖）`；冲突／失败不得记录已去重。R4真实样例为 Course Summary=288–295、Situating=296–317、Index=318–333，body_end从264恢复为287，902→903跨页段恢复连续。
- `structure_set` 只是受控写入 `back_matter` 的通道，不自动提供语义证明；必须先由R4、真实标题与覆盖检查形成计划，再dry-run、快照和重渲。Popo、tree、toc_entries和bindings不变。
- 原 `real_loss=4` 是两处跨页接段与两个重复兜底标签，保留原判，不能冒充文字未改。字符账拆为非空白−10与空白−8，净601147→601129；新增的15项连续性候选全部保留待页图分诊，不能用净减少13项冒充连续性类闭环。证据 `_regress/agent-runs/bca-footnote-next-001/contd-next-triage-001/`。


## 同页最近源块与旧圆括号（2026-11-08，病例170）

- `_rule_merge_ok` 的同页回捞不能只看累计段落的引号／括号平衡：更早块的未闭合圆括号不能在最近源块已明确句末（不含延续标点）且自身引号／括号平衡时继续吞并当前块。`p1_source`传入最近文本块，`_render_popo_body`与`_contd_paragraph_map`在contd、规则合并、start、flush、style边界同步更新，扫描不得另推一套段界。
- 该窄守卫只处理`()`／`（）`，不重写引号语义。最近块自身断引、延续标点、旧引号桥接、跨页路径均保持原行为；显式contd目标仍优先于规则回捞。合法跨块括注也可能按最近完整块拆开但不删字，这是少合并的保守代价，须页图复核，不是无代价的严格改进。
- 真实15条误标仍需逐页核读后用既有`popo_update`清除，不因新守卫自动清洗历史数据。默认`verify`仍按证据验收，blocked必须实际处置后重扫；同证据397→373、无证据401→377，added=0，accepted=false。45个目标实例恢复独立段，14项非目标owner变化另有原页与三格式，合法续接保留。
- baci旧三格式中的682–686本来已各自独立，重渲不变，只作不回归证据；born最终owner差分为0。535→537、538→540涉及另一套旧引号回捞，清字段不能恢复真实段界，继续pending，不纳入本轮修复。证据 `_regress/agent-runs/bca-footnote-next-001/contd-after-r4-001/`。


### 引号语境与首行几何（病例170补证，未实施）

`_rule_merge_ok` 的最近源块不等于首行几何。defend相关页没有原生文本，Stage 1的整块`bbox`也不能提供首行缩进；不能从当前字段推断“这块在印刷上另起一段”。原页栅格测量仅表明535／538与合法续段在首行左缘上可分：535／538约+0.009／+0.004，独立536／539约+0.039／+0.034，合法续段389为0、独立390约+0.030。

这只是一个**候选版式证据层**，不是新的合并规则。合法长引文、列表、多栏、斜扫、缩写句末和缺坐标均可能使几何失效，必须pending而不是自动合并／清除。若未来实现，需要记录来源、置信度、块身份和失败原因，先通过上述反例与异型书回归；实验阈值160和0.025均不是生产约定。535／538继续pending，证据 `_regress/agent-runs/bca-footnote-next-001/contd-after-r4-001/quote-geometry-001/REPORT.md`。


### 续引方向、栏区与阅读顺序（病例170再补证）

版式证据不能脱离文字方向。伊豆p213／214的2285→2286是合法竖排跨页续引，最近块未完结，现行合并正确，不能作为完整块拆分反例。原页是竖排多栏且无原生文本，横向投影x坐标不能直接表示首行缩进。

后续若实现版式证据层，必须先确定文字方向、栏区和阅读顺序，再讨论首行位置；这些条件缺失时只能pending。合法长引文且最近块完整平衡的专项反例仍未取得，535／538不因几何探针自动处置。证据 `_regress/agent-runs/bca-footnote-next-001/contd-after-r4-001/quote-geometry-001/orientation-evidence.json`。


### 引号形态错位不能冒充合法续引（病例170补证）

born 45的第二段引语在原生PDF中以`with us.”`闭合，OCR却写成ASCII `"`。最近块含2个开引号、1个闭引号，并不满足自身平衡，不能拿它验证“完整源块后的合法续引”。候选筛选必须回到原页，不能把计数差当真实引语关系。

当前仍未取得“最近块完整且自身平衡的合法长引文”反例，535／538不因此自动处置。证据 `_regress/agent-runs/bca-footnote-next-001/contd-after-r4-001/quote-geometry-001/quote-negative-triage.json`。


## 先导标签归属的分诊背景（2026-11-11，病例173，历史阶段）

Popo正文路径按块顺序及标题层级建立共享单元；普通文本先于第一个部/章标题出现时，`ensure_unit()`会建立默认书名单元。此时看见书名包装章，不能直接归因于前页同文标题；必须先核 `_body_range` 与实际输入块。

`structure_rebuild`重建tree不等于重建正文归属：两书本轮dry-run没有tree变化，单独清空内存tree亦不改变切章。标签晋升可能新增独立章节；`epigraph`是样式，不是标题组成关系。不能用nav链接合法、tree看似正确或字符仍在书中证明owner正确。PART3/4还说明OCR数组顺序可能与同页几何相反，禁止据此排序全页或跨正文搬块。

同页真章/真节、题字、作者著作表须保留自己的角色。分诊当时尚无显式字段；同日经方案A批准后已实现下述v1。[ADR-0002](../docs/adr/0002-heading-attachments.md)提议显式同页相邻双块关系，**Accepted，方案A窄能力已实现并完成本轮回归，整类仍开放**；上述为现有行为与局限，不是新规则。原页/实际EPUB/三格式共享单元证据见根[HANDOFF](../HANDOFF.md)的11-11恢复点。


### 显式先导关系 v1（实施中，2026-11-11）

`structure.heading_attachments`整根列表由既有structure_set受控写入。每条含version=1、source_id/target_source_id、source_sha256/target_sha256、PDF物理page、layout=single_column_horizontal、原页判断note及page_image evidence；popo_list输出完整块hash与source_id。只接受正文同页相邻双块、源在目标上方且横向重叠、目标为既有部/章，不推断全书同词模式。原文字块不改；关系生效时标签不独立切章，标题层级/nav名称保持。

统一`heading_attachments.py`在写入口、共享renderer和扫描owner复核身份/hash/页图/边界/冲突。源有toc锚、样式、资产、contd或绑定冲突即拒；重复/链式/多对一也拒。证据真写时封存为书内heading_evidence/<hash>.png；dry-run不封存，快照记录新资产缺失状态供回滚删除。历史失效关系整批不动作，走旧渲染并diagnose/verify pending，不静默通过。

共享单元heading_lead供EPUB/MD/TeX输出；TeX标签必须在chapter*/part*显示参数内，防止章命令换页把独立前置段留在上一页，手工TOC仍仅用原主标题。新增用例与十一项强制链已本轮实跑，审计补修后另重跑；完整验收、回归范围和证据以根HANDOFF为准，不把本段能力说明当整书验收。


只读投影亦须识别有效关系：标签仍参与文本覆盖，但不承担独立标题/nav义务。`popo.tree`标题节点首个block_id为标题源，后续可能追加普通正文；仅当首id为有效先导源、页码及规范标题同源一致时认领该标题义务。未知/混合来源不豁免，正文覆盖不因该投影减少；原tree/Popo不改。审计日志写失败也在structure_set回退范围内，保留旧日志字节，删除本次新证据及临时件。


参考文献来源 `ref_text` 的Popo更正经前后页同步进入EPUB（病例188）：同页、唯一bbox、Popo type=text且source_label=ref_text才动作；参考文献类型保留，源／Popo歧义或来源不符不动作。原footer恢复仍须原文一致。notes区注文后移的历史提案见 docs/plans/2026-11-12-endnote-order.md，已由病例198实施；后续顺序、续段与源标题守卫见病例206–260及根HANDOFF。


美元对被误当行内公式的窄守卫（病例191）：仅单美元候选开头为金额、闭美元立即跟另一数字，且候选内有英文叙述而无TeX／数学算符时保留原字；明确HK/NT等币种前缀和金额分隔亦保留。display math、变量／算符／命令、纯数字歧义不改。此为禁止误公式化，不改Popo原字、不把$改全角。普通字符跟数字的边界仍须回归。


前后页同名自动页名窄去重（病例193）：若内容开头是无属性、无内联标签的h1–h6，纯文字与label完全同名（只归一显示空白／实体），不额外前置自动h1；原书标题和nav保持。不同语言／不同文、前有其它内容、属性／隐藏或内联标签均保留旧行为，不猜CSS。只改EPUB显示，不删源标题／数据，不动MD/TeX。


## 显式Notes空首单元源标题（2026-11-13，病例259）

`stage3_export._extra_units` 在展平parts之前判断：仅显式 `back_matter.type=notes`、首单元parts为空、后续有注节且源标题精确为 `NOTES` 时，保留该源 `title/title_display` 作为MD／TeX章标题。普通单节Notes仍用分类label，首节Introduction不得顶替整个注区标题，EPUB路径不变。判断必须发生在后续注节填入首单元之前。重复运行头与原页新注节标题须分开核验，不能按覆盖缺失数反推角色。回归证据和实际验收边界以根HANDOFF为准。


## 重页版式证据与前置出版社行（2026-11-14，病例310／311）

`_drop_duplicate_pages` 先沿用页文本8字shingle的Jaccard `>0.8` 与N／N+1／N+2比较窗，再要求至少两个普通块按阅读顺序同文同型、归一化bbox各边差 `<=0.01`。普通块数量或文字不同、几何缺失／非法／超容差、只有一个“原书缺页”式短块均不丢。连续page_footnote去白原文一致时允许拆分／合并，联合bbox同样须在0.01内；这不是图像级重扫描证明，证据不足一律保留。第三书P1／P4同文不同书名版式不得删P4；《民法总论》P555／P557的已读页图支持轻微坐标差与连续脚注拆分，后页仍可判重。

`popo.convert` 对短出版社footer另有窄前置恢复：前15页、页底、去白全文唯一、非同页重复、非圈码注文，且下一页原始text同时含Copyright与Press证据，才以普通text保留；source_label=footer、原字、bbox和source_id不改。其余页脚仍走原过滤／注文／长正文条件，不把press或出版社字样单独当恢复许可。Stage3继续按同页、唯一bbox、同原文的既有通道恢复显示，无contd时独立成段，不与下一页版权文字合并。真实测试与验收边界以根HANDOFF和病例310／311为准。


## CIP出版标签段界（2026-11-14，病例314）

`stage3_epub._should_merge` 对两个精确首行标签拒绝自动合并：`Library of Congress Cataloging-in-Publication Data` 与 `British Library Cataloging-in-Publication Data is available`。这来自第三书p5原页及真实4段变2段的RED；近似标签不触发，标题类型不因此改变；两个CIP首行标签也不接受显式contd合并，其它显式contd及地址续行继续按原优先级处理；字段不被此渲染守卫自动清除。只清11／15.contd不足以恢复段界，因为通用合并器仍可能回捞，必须同时阻断该窄文本形态。不要把本规则推广成“所有出版短行都独立”或“所有显式contd都可清除”，实际验收与未决范围以根HANDOFF为准。

该守卫只处理块间关系。第三书源块16本来就同时含 `British Library…is available` 与 `This book…` 等印装行；当前EPUB将其作为一个p、MD／TeX保留连续换行，不是本守卫再次误并。病例315未扩展块内拆分语义，不能因11／12与15／16两条已证块间边界保持，就宣称该源块内部的印刷段界已闭合。



## 显式Notes编号text块的段界（2026-11-14，病例317）

`_render_popo_body` 在 `preserve_notes_order=True` 时，若当前块是普通 `type=text`／`source_label=text` 且 `_FN_MARK` 命中块首编号，则不参与 `_rule_merge_ok` 的自动回捞合并。它只保留源块边界，不把text自动改成page_footnote、不绑定marker，也不扩展到普通正文、参考文献或注节自动分类。

合法显式contd仍优先按原关系合并，普通范围 `preserve_notes_order=False` 的行为不变。真实第三书712–718（注37–43）在原页为独立注文，旧路径合成1段；真实夹具先取得96项中仅目标1项失败，修后96项全绿，普通范围和显式contd负例保持。完整验收、默认BCA与fresh边界以根HANDOFF为准。



## 书目显式ref_text续段（2026-11-14，病例318）

后页 `_render_pages_html` 保持 `merge=False`，但显式bibliography可经 `preserve_bibliography_contd` 仅消费已有 `ref_text` 续段。`_ref_text_contd_continuations` 只接受type=text／source_label=ref_text、相邻页与相邻id的显式contd；`_merge_verified_raw_note_continuations` 继续核唯一source_id、原始页码、原文与目标，缺证据不合并。这是渲染视图合并，原Popo／Stage1、来源身份、角色、绑定不变，不打开普通自动合并。

`_merge_verified_raw_note_continuations` 新增可选continuations参数；未传时仍沿用原page_footnote／编号text逻辑，Notes路径不变。真实1384→1385的 `Sin-／gapore's` 合为一书目段，下一条Lam不并入；错误标签、缺目标、重复source_id、非相邻页均不合并。完整验证、默认与fresh边界以根HANDOFF为准。



## 显式索引普通text块的段界（2026-11-14，病例320）

`_render_popo_body` 新增 `preserve_index_blocks`，`stage3_export.build_units` 仅在 `back_matter.type=index` 时启用。普通 `type=text`／`source_label=text` 的索引源块不走 `_rule_merge_ok` 自动回捞合并；合法显式contd仍优先。Notes、bibliography、普通正文、角色与原始数据不变，索引raw `merge=False` 与 `index-lines` 保持。

这解决的是无显式contd的相邻索引条目被自动并段，不会自动清理错误contd或删除OCR重复片段。病例320真实六块自动合并为一段的RED后转GREEN，独立条目保持；`Dis-` 重复尾部及错误显式contd必须另按原页逐块修正，不能全局去重或禁止所有显式续写。完整验证与默认边界以根HANDOFF为准。


## 已核出版社footer伪箭头更正（2026-11-14，病例322）

`_prefer_popo_page_content` 的原有恢复footer路径要求同页唯一bbox、type=text、source_label=footer及原文相同。新增一条窄例外：source_id还须与原始 `_idx` 对应，且新文字在压掉全部空白后与原文删除 `↘` 的结果完全相同，才允许 `footer→text` 并同步更正文字。错误索引、任意其他改写、source_label=text、角色歧义均不动作，原有原文相同路径不变。

该例外处理真实出版社logo被OCR成 `↘` 后“MD／TeX已改、EPUB仍丢footer”的边界，不是全局删除箭头或searrow的规则，也不允许借source_label篡改来源。图像另以真实区域资产保留；EPUB视觉块按bbox定序，插图after_id不保证DOM必须在文字之后。完整验证与默认边界以根HANDOFF为准。


## 隔离恢复注节标题level（2026-11-14，病例328，样例已验）

`level`是最终成品的层级，`title_level`是OCR／结构来源证据，二者不可机械互替。当前仅从六页原图证实Introduction、Chapter1–4、Concluding Thoughts属于主NOTES下的分节，拟在隔离副本把464／483／674／864／1049／1115.level从1改为2；主NOTES块463保持level1，其他type、title_level、source_id、structure／Stage1不变。

该样例不新增自动晋升规则，不实施病例196／197，不整树重建。实际EPUB为h2→h3、MD为 `## NOTES→###子节`、TeX为 `\chapter*{NOTES}→\subsection*{子节}`；nav保持50项，注181身份与Chapter1完整1–182注节不变，其余1923块不变。MD／TeX非空首单元的源标题缺口由下一节窄修处理；完整验证与fresh边界以根HANDOFF为准。


### 非空NOTES首单元的导出源标题（病例328，RED→GREEN已验）

`stage3_export._extra_units` 原先只在显式Notes有“空NOTES首单元＋后续注节”时保留源标题。注节标题恢复有效子级后，NOTES与分节、注文可组成**一个非空首单元**；旧条件会回退分类label，丢失源主标题。现仅当显式Notes首单元标题精确为NOTES，且有正文内容或后续注节时保留其源 `title/title_display`；其他标题不能顶替主NOTES，无源标题仍用分类label，普通后页与EPUB路径不变。

新增真实形状：主NOTES level1、两个子节level2及各自注文。修前单元标题为分类label，修后MD为 `## NOTES → ### 子节`、TeX为 `\chapter*{NOTES} → \subsection*{子节}`；无NOTES源标题的负例不变。第一版对后续单元的错误推断已撤回，生产实现只覆盖实际非空首单元。完整验证与fresh边界以根HANDOFF为准。


## 索引页续标与独立条目的隔离核销（2026-11-14，病例329）

病例320的 `preserve_index_blocks` 仅挡无显式contd的自动回捞，不能替显式关系判真伪。329已按七页原图证否 `1618→1619`、`1625→1626`、`1656→1657`、`1724→1725`、`1875→1876`：目标是独立条目或 `(cont.)` 页续标，不是普通段续写。隔离副本仅清五条声明，保留全部标签与来源文字；1618另移除已被1619完整包含的整行拆分重复片段，未整段删除或全局去重。

这解决本样例中Chirac粘连、democracy／representation标签嵌入及 `decentralizaIndia (cont.)` 污染，比较real_loss=1为有据重复残行删除，不能伪写0。`decentraliza-` 与 `tion` 的字体重排、其余索引边界和默认自动判定仍开放，不实施病例167的全局索引匹配范式；完整验证与fresh边界以根HANDOFF为准。


## 默认流程的排除项与注节子级核销（2026-11-14，病例331，验证中）

`bca_runtime/workflow.txt` 现要求逐页复核前后页 `keep=false`，自动nav不能替代印刷目录及页码；确有该来源页时用 `structure_set` 恢复 `keep=true`。图形社标不等于OCR箭头文字，页图证为图形时以真实裁图保留，处理伪字符仍核source_id与来源角色。显式主NOTES下分节须按原页与同级样式证明为注节而非正文新章，主标题level不变，仅恢复其子级level并分别核三格式；`title_level`不能代替页图，不自动全局升降级，不为新增导航重建整树。

这些约束只指导现有工具的实际核销，不新增自动标题匹配、索引匹配或病例196/197的架构语义。两个新runtime测试先RED后GREEN；完整链、三书和默认真实执行是否改善以根HANDOFF为准。


## 小幅Popo资产的TeX宽度（2026-11-14，病例333）

`stage3_epub._render_popo_body` 在 `_popo_asset_path` 有效、块为image且bbox四个值均在0..1内、宽度>0且≤0.25时，附加 `data-popo-width-frac`。`_popo_asset_path` 已核相对路径及真实文件，bbox不合法、缺失、非有限值、过大均不附加；Stage1普通图片不会仅因小尺寸而附加该元数据。

`stage3_export._walk` 把该可选值作为图片事件的第五项传递，src／alt／inline语义不变。`render_unit_tex` 通过 `_tex_img_options_for_event` 仅对有效的0<width≤0.25使用 `width=<原比例>\linewidth`，其余继续 `_TEX_IMG_OPTIONS`。表内图片与既有缺省事件不变。小图按原页相对宽度输出，避免来源社标被拉满版心而遭删除，不把尺寸元数据当成图像内容真值。完整验证与默认边界以根HANDOFF为准。


## 前置出版社图形来源覆盖（2026-11-14，病例334）

`bca/diagnose_tools._source_imprint_coverage` 除原source_id归账外，新增窄 `source_imprint_visual_unaccounted` 待证：仅当原前置出版社footer含 `↘`，同source_idx文本在删除↘与空白后完全相同，且没有有效同页图形资产时触发。有效资产必须通过 `_popo_asset_path`，图形中心必须落在原footer bbox内，允许裁图留白；Stage1千分位bbox与Popo归一化bbox分开处理。

原始箭头文本保留、其他文字改写、非image类型、错误位置或不存在资产不触发该例外；有真实同页裁图不误报。`source_imprint_unaccounted` 原文字缺口检查与质量门status不变，新检测只报pending，不自动改字、裁图或插块。真实缺图=1、controlled有图=0；完整验证与默认执行以根HANDOFF为准。



## 默认334的图形覆盖核销边界（2026-11-14，默认实物已读，fresh进行中）

默认attempt=`1b333a8d34fd47acb1e8e7e97d49b339` 的实际1936保留 `source_label=footer、source_id=:8`，文字为去除伪箭头后的出版社行；1937为同页image，资产 `assets/publisher_colophon_p4b.png`，bbox中心落在原footer区域。覆盖检查 `source_imprint_coverage.total=0`，不是凭source_id推定图形完整。

主Agent直接核EPUB／MD／TeX各一次图片引用，三者文件SHA=`0ed8db0ac12eaa0f0aa6ac4490fd3a3bd32e125c8216be7656978070236dee87`、134×120；TeX保留 `width=0.054000\linewidth,height=0.92\textheight,keepaspectratio`。旧文件名 `princeton-logo-p004.png` 查询false不是缺图证据，必须以实际asset名与SHA为准。默认41项nav、front_01正文及注节h2→h3已读；印刷目次keep=false、七个小节level=-1、672仍为title、索引与注文问题未闭合，整书与来源类不接受。fresh进行中，不能借此追加自动改型、升降级或绑定规则。


独立fresh=`589f58a47512435daae29647f54a24e7`／readout=`7e28fff7929743d58c7545002152ca9c` completed，确认默认社标及来源文字；67指纹、零写入、root0／SDK清理和work／baseline／PDF哈希均由宿主审计。p8印刷目次仍keep=false、七小节level=-1、672仍title，索引与注文未闭合。fresh称1115.level=1与默认实际level2／h3矛盾，不采纳；不得据其建议批量升降级、改型或绑定。整书与Goal不闭环。



## 印刷目次排除的只读投影（2026-11-14，病例335，默认复跑进行中）

`bca/diagnose_tools._source_toc_exclusion_coverage` 仅枚举现有 `front_matter/back_matter` 中 `type=toc、keep=false` 且页范围有效的条目，输出页范围、scope、现有Popo页／块数、最多32个块ID和 `source_toc_excluded/pending_evidence`。无Popo块也可作为复核线索，但不据此断言原页有内容；keep=true、封面／非目次排除、缺字段或非法范围不动作，最多32项且标 `items_truncated`。

该摘要不加入原质量门issues、不改status、不自动 `structure_set`、不删除或恢复内容。真实334的p8有11块但格式排除 `[1,7,8]`，原 `source_block_coverage.total=0`，默认没有structure_set调用；新摘要total1，原gate SHA=`1ccb0bee…f9dd` 与work清单保持。默认工作流须逐项按原页、Popo与三格式核销，确有印刷目次及页码时恢复keep=true，排除须给具体依据；不得以“用于nav”“有意省略”或format consistent代替来源送达。完整验证与默认执行结果以根HANDOFF为准。

病例379新增 `source_cover_exclusion_coverage`：对前页所有有效cover条目取全书最早封面页，只检查其后 `keep=false` 的封面尾页；原始Stage1 text/footer非空且精确 `书stem:原始索引` 尚无Popo来源时，报 `source_cover_tail_unaccounted/pending_evidence`，最多32项。只与最早封面页的压白同文块去重；空白、普通单页封面、kept页、非cover、非法页／范围、缺Stage1不动作。摘要沿用原质量门status但不加入issues，不自动改keep、拆页、删OCR自评或插图。

真实苏联默认378与最新普通管线各报p2的原始8／9／10；改名审计目录的prefix歧义不作为核销证据。候选须按原页、原始块、实际区域和三格式核销；QR／条码的OCR自评不是无图证据。受控样例只将p1保持cover keep=false，p2单列supplement keep=true，并以完整真实区域图保留QR／扫一扫、ISBN／条码，不重复另插图中文字；该样例不推广为自动封面分类。默认与fresh见根HANDOFF。


默认335已用 `structure_set` dry-run→apply恢复p7–8 `keep=true`，摘要归零；11个源块及页码在EPUB front_03、MD、TeX逐项读回，TeX行尾 `\\` 只是显示标记。42项nav含CONTENTS且0断链。该默认样例不推广成“所有toc候选都恢复”：英文p13原页是 `PART I / If Not Later, When?`，属于误标类型／part页角色另案；朱书p2则是完整印刷目次，两个大文本块含整页多条目，需另案恢复。投影保持pending提示，不自动改变角色或keep。


默认335 fresh=`c56b92de62e64d4eb8fc6bfe73fdb16d`／readout=`3d1a7f50d84b4da3a836b61a26d0ec45` completed，独立确认CONTENTS与印刷页码较原草稿改进，67指纹、零写入与默认work／baseline／PDF一致性已核。仍证索引数字／源字、错误contd与断词、七小节失级及零注链；p14去重没有任何记录，不能据此认定有排除许可。仅默认目次恢复样例成立，整书／目次来源类／Goal不闭环。



## 索引倒序候选与同页文字层（2026-11-14，病例336，默认复跑进行中）

`bca/diagnose_tools._source_index_range_coverage` 仅在保留的显式index范围中先找 `数字–数字n注号` 且裸起点大于终点的候选，再要求该完整区间（含n注号）在同页PDF文字层去空白、统一横线后不存在，才输出 `source_index_reverse_page_range/pending_evidence`。有同页文字层的合法缩写区间跳过；非index、排除范围、非法页码或缺文字层不动作，最多32项。它不补数字、不改字、不加入原质量门issues，也不把候选项当来源真值。

真实335的1929为 `112–41n7`，p333高清局部与文字层证明应为 `112, 240–41n7`；同块 `to see authentic` 应为 `to seem authentic`。初版纯数字比较曾误报119项，已改为同页文字层负证；正则第二组含注号的异常已修正，测试PDF默认字体把en dash变 `·` 的夹具问题用等价ASCII连字符解决。真实最终只报目标1项，合法 `240–41n7`、`242–43n15` 均不报，原gate SHA=`98e428a6…11f3` 与work清单保持。默认工作流按page/block_id复核整个源块，其他加工缺字／OCR错字仍须双证及既有policy。完整验证与默认结果以根HANDOFF为准。


默认336的实际1929保留 `source_id=:2758`，经 `source_text_correction=true、source_text_policy="aggressive"` 和双证dry→apply恢复 `112, 240–41n7`、`to seem authentic`。EPUB／MD逐字命中，TeX为等价 `240--41n7`，旧 `112–41n7`／`to see authentic` 均消失，候选归零。49项nav含7个level3小节，注181恢复page_footnote，但六个注节仍level1／h2，不能借其他改善关闭注节层级。比较8项包含有意源字更正，整书不接受，fresh进行中。


默认336 fresh=`9a696646940841e380e1c60cf8975e4b`／readout=`c9f3360b2faf422e8df0f8c72082cf01` completed，独立确认1929来源恢复、目次及7个小节改进；67指纹、零写入与默认work／baseline／PDF一致性已核。六个注节仍level1／h2，索引断词与注文零绑定未闭合，整书不接受。仅默认索引来源恢复样例成立，来源类与Goal不闭环。朱书p2固定原普通草稿候选另案复核，不以第三书结果代替。


## 朱书p2目次候选的跨书输入（2026-11-14，病例337，默认进行中）

朱书固定原普通草稿来自 `default-r1/zhurongji` 的 `baseline_source`，其tree manifest与baseline_manifest一致，PDF SHA=`4e51a2f5…b0c`。`front_matter.toc p2 keep=false`，Popo块4 `目 录`（source_id=:6）、块5为整页多条目录及页码（:7），`source_toc_exclusion_coverage.total=1`，`source_index_range_coverage.total=0`。主Agent已直接读取该PDF的p2原图，确认完整目录及印刷页码，不是自动nav可抵消的内容。

本次以与336相同的67代码指纹启动默认337，不新增生产规则或专用匹配，不把第三书恢复结果冒充朱书通过。实际keep、两个源块三格式、其余已知问题与fresh边界待验，原baseline与PDF不得改写。


默认337已将朱书p2 `keep=false→true`，候选归零，19条目录行及页码在三格式恢复；原普通草稿19条全缺，front_01独立目次与112 nav属实。与此同时，`_convert_punctuation` 对 `彩插....2` 一次调用得到 `彩插。。..2`，再次调用得到 `彩插。。。.2`，目录点线不是原样且非幂等。当前只确认19条内容／页码齐与19条点线显示异常并存，未把 `。。..` 归一成原文通过。可评估仅对“多个ASCII点＋行尾页码”的目录点线保护，其他标点、URL、拉丁缩写和普通句点不动；该方案尚未实施，fresh进行中。模型另列44个level=-1节标题候选，未据报告批量晋升或重建整树。


默认337 fresh=`f8e24a5ad7c5481993f3d87b2620d5ed`／readout=`317cb223e0714eb1806fc9d115070d09` completed，独立确认朱书p2的19条目录与页码送达；67指纹、零写入、root0／SDK清理与work／baseline／PDF一致性已核。fresh同时证 `....→。。..`、彩插图注错序、p44 equation误标、44个节标题失级及一处 `陼→階` 源字候选，整书不接受。下一项只评估“多个ASCII点＋行尾页码”的保护，不能把其他标点或44个层级问题混入同一修复，196/197仍Proposed。


## 目录点线的窄保护（2026-11-14，病例338，默认复跑进行中）

`stage3_epub._PUNCT_DOT_LEADER_RE` 仅匹配“连续两个以上ASCII点＋可选空白＋行尾数字”的目录点线，复用 `_mask` 原样保护，再执行既有 `_convert_punctuation`；不改变普通句点、无页码省略号、URL／邮箱、拉丁缩写及数学段。`test_toc_dot_leaders_preserved_and_idempotent` 旧实现先RED，修后单次与重复调用均保持原文，其他10个标点用例保持。该保护不修改Popo源字或结构，不处理图注／层级／注文架构。

`validation-final/summary.json` 为 **30文件1278项、11强制链全exit0、missing0**，显式包含此前遗漏的 `test_stage3_punctuation.py`，不沿用旧的29文件口径。受控337修后副本经独立dry-run→apply真重渲，19条点线及页码在EPUB／MD／TeX均恢复 `....`，源 `popo_blocks.json`／`structure.json`／Stage1、原baseline与PDF不变。三书缓存管线／QC0，21组SHA一致，实际nav10／98／42及章首、四图注已读，第三书3项历史差异保留。默认338从固定原普通草稿启动，完整三格式与fresh待验，未commit/push。


默认338 attempt=`9cfb5b8bfe7d4c44a3b7d09d85c8b43e`／readout=`e7cb8d2a9d804233b1afa2d171cec50f` completed，实际 `all_toc_lines_in_three_formats=true`、`leader_mismatch_count=0`，19条目录行及点线原样恢复，112 nav／0断链，四图注保持。该结果仅覆盖目录点线，图注、44个节标题与p44 equation另案，整书不接受。默认与受控fresh均运行中；待其结束后仅修正本次插入的4处孤立 `\r` 为周边CRLF并复跑最终验证，不重写历史换行或语义。


病例338最终边界：默认fresh=`c796f5cd99cf43be984b0f5729b09c1c`／readout=`4d0ab7288e714386bb01c9eba0d30e29`，受控fresh=`a03cf3fca605469a96330ea6a12c5812`／readout=`856fcda4a43d403ea5ac9ebd981022bb`，均completed且book_accepted=null。67指纹、零真实写入、root0／SDK清理及work／baseline／PDF一致性已核。受控的 `snapshot(action=list)` 被拒属非写操作，单列未计写尝试。目录点线由实物三格式验证恢复，非模型自报通过。

最终仅将本次插入的4个孤立 `\r` 恢复为周边CRLF，SHA由 `269ca24a…18a6` 变为 `39d45b1d…c1c8e`，不整体重写历史换行。`validation-eol-final` 为 **30文件1278项、11强制链全0、missing0**，三书管线／QC0、21组SHA一致，实际nav **7／109／43**、章首与四图注已读；英文3个标签差异、第三书3项历史差异保留。小节层级、图注错序、p44 equation及其他源字问题另案，整书与Goal不闭环。


## 彩插图注的同页与来源顺序守卫（2026-11-14，病例339）

`stage3_epub._restore_popo_caption_order` 只在渲染视图中恢复图注亲代，不改 Popo 源字段。文字→图片的旧路径继续要求非空 text、非 contd、同页、图下 bbox、有效图片 id 及对应嵌套 `image_footnote`；新增同页条件阻断把上一页普通文字改挂到下一页图片。对默认 BCA 将原 Stage1 文字移到图后的形态，额外允许图片→文字，但必须有同一来源前缀且 `text source index + 1 = image source index`；普通图后正文、非相邻索引、BCA 新造 source_id、跨页或缺 bbox 均不动作。

本病例 EPUB 前后页 raw-pages 路径原本正确，MD／TeX 的 Popo 单元却把 p5“樊如钧摄”误挂到 p6 图15，并把 p6 的1993主图注留在署名后。默认 BCA 删除错位块14、以原 `:18` 在图 `:19` 后重建块1531，是触发旧预处理缺口的合法数据来源。修复落在共享预处理，不改 `_walk`、TeX 去重、普通正文顺序或原始 EPUB 分页路径。

`case339-caption-order/validation-final-fresh/summary.json` 为 **30文件1280项、11强制链全0、missing=[]**。三书最终缓存管线／QC0、21组SHA一致，实际 nav **7／111／44**、章首与四图注已读，英文3个标签差异与第三书3项历史差异保留。隔离重渲仅EPUB容器元数据及MD／TeX目标段变化，全部XHTML、Popo、structure、baseline、PDF不变，格式覆盖1332块缺失0。

默认 attempt=`8578e18724314a19b4812b716b8c457a`／readout=`a5e8d9548d344e4dbbb30ccbbe497fe4` 的彩插三格式已恢复。默认 fresh=`f9fa95abb497472182951de7c98a4063`／readout=`75653d35a40b48a48311a1a23aa00fae`；修后版 fresh=`abe30f08f6a54760aa4ddc7d1b159ac0`／readout=`7ef2893805f74a7c8492559f9f6556e5`，两者均零写入且不接受整书。修后版最初 `63997569…` 只有预检式空回复，不计为独立巡检，恢复后的 `abe30f08…` 才有121次工具调用与32个内联图像块。prepare的run-local页图证据复制边界已由病例340原样补齐并完成双形态fresh；43个失级section、p20／21断段、源字、196／197及两本新留出书仍未闭环。


病例340补充证据：`case340-prepare-previews/validation-final/summary.json` 为 **30文件1281项、11强制链全0、missing=[]**。默认 fresh=`e4a909b585484cd88816e2bf774b7943`／readout=`beac02d9d5ce4b649cefbc78ad0bc869`，原故障形态 fresh=`26f9da3393934b5fa199ea1e44ced2ee`／readout=`f753b07dc5964e2ea896897ec08c6625`，均零写入且不接受整书；详见 `wiki/03-verification.md` 与 FIXLOG 病例340。


### 2026-11-16 病例374：长目录尾部、严格分段与层级一致性

`_detect_toc_pages_by_entries` 的点线页码现支持成对半角／全角括号；裸数字保持，既有“至少3行且印刷页码跨度>5”不变，未闭括号不识别。`finish_structure` 的 `_fix_front_matter_toc` 现在消费本地识别目录集合与标题密度集合的并集，不再让已识别尾页只用于降格而不扩front范围。

`_light_metadata_pass` 仍在目录首页后先扩8页；若连续点线目录检测证明尾部更长，则延伸采样至连续尾部。整组紧凑目录JSON失败后，只把从目录首页开始的连续检出页按四页一组重试，普通前言／作者页不进入分段；任一段严格解析失败即不采用该次分段结果，不自动修补模型字符串。

分段合并后的 `_stabilize_chunked_toc_levels` 复用现有 `_GLOBAL_LEVEL_PROMPT`，要求所有条目ID恰好一次、层级为1..8，再仅更新level；异常、缺ID、重复ID均不采用。它不改文字、页码或条目顺序，不引入自动注文配对或新的锚点语义。首次成功路径不变；目录文本与层级仍需经锚定、实际三格式和独立读回验收。

真实苏联374最终分段321条／全局321ID，公共234项层级差0，关键编章层级正确；R3第四章恢复L2、第六节恢复L3。但目录仍keep=false，chapter_000／第一编归属、p2封底来源和格式缺块未闭合，不能据此称目录类或整书收敛。验证证据与输出撞名纠正见wiki/03及根HANDOFF病例374。


## BCA裁图与同页文字重叠的只读候选（2026-11-16，病例380）

`bca/scan_tools.py::_image_text_overlap_impl` 接入既有 `readability_scan(checks=["image_text_overlap"])`，不增加工具数。只检查 `type=image、source_label=bca_insert_image、source_id以当前书stem:bca_insert_image:开头`、id/page/bbox合法且 `_popo_asset_path` 指向真实文件的裁图。对同页原始 `source_label=text` 的text/title/page_footnote，复用 `_pseudo_bbox` 与 `_pseudo_overlap`，文字bbox被覆盖≥80%才报 `synthetic_image_text_overlap/pending_evidence`，保留text/image ID、双方bbox、比例、资产与原文片段。

普通原生图片、header/footer/page_number等来源角色、错误source前缀、缺失资产、非法几何及跨页合块不进入该窄规则；原 `pseudo_text.image_overlap` 的60字／可疑信号阈值和原质量门不变。每对重叠分别报出，不自动删图、删字、改型或批量重裁。默认workflow须单独调用该check，并按原页、实际裁图和三格式核销；0候选、SHA和格式存在均不代替阅读。

真实默认379的p2 text7／image5466命中率1.0；受控379的不含定价裁图和当前普通缓存副本均0。见 `case380-real-coverage.json`。p835文字在p834合块而图像标p835的跨页问题不因同页0候选关闭。
