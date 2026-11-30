# 01 架构与数据契约

## 四级管线

```
PDF ──▶ Stage 1 解析引擎（云端 OCR/版面分析）
        ├─ mineru（MinerU 云，支持 强制/自动 OCR；自动模式对 born-digital 用文本层）
        ├─ paddleocr（PaddleOCR-VL 云，永远整页识别；ocr 开关被忽略）
        ├─ vlm（多模态模型逐页直读，stage1_vlm：GLM 转写+脚注重建、
        │       同模型图片粗框+光栅重裁、SQLite 状态断点续跑、目录先验；
        │       调研/实验/选型见 wiki/06，T0–T6 全绿）
        └─ unlimited_ocr（百度智能云「文档解析（Unlimited-OCR）」异步任务：
                提交→轮询→下载 JSON→content_list；≤500 页/35MB 双天花板分片；
                调研与接入记录见 wiki/11）
        产出（落盘 <work_dir>/<engine>/）：
          {stem}_content_list.json   MinerU 风格块列表（契约）
          {stem}.md                  引擎直出 markdown（留档）
          images/                    裁切好的图片
          ──▶ Stage 2 结构重建（按引擎分流）
                ├─ 规则引擎 → stage2_hybrid + stage2_common：
                │    LLM 分块标注（contd 跨页拼接 / 标题层级 / 图文关联 / 跨页表格）
                │    + 锚点层级系统（见 02）+ 轻量兜底（metadata/前后页/目录条目）
                └─ vlm → stage2_vlm（薄编排，设计稿 wiki/09）：本地映射
                     （text_level/图文配对直连）+ 规则版 contd + 目录先验直接
                     作锚 + 共享匹配器/形状栈/降格守卫 + 交叉校验报告；
                     无 DeepSeek 重打标、无目录检测、无救援合成
                产出：popo_blocks.json + structure.json
          ──▶ Stage 3 EPUB 装订（stage3_epub）
                线性切章 → 嵌套 nav → MathML/尾注/封面
                产出：根级 <书名>.epub → _deliver 复制进 epub/
                └─ 平行导出（stage3_export，--format epub,md,tex 多选）：
                   复用 _render_popo_body 单元判定，HTML parts →
                   Markdown（GFM/Pandoc、单文件/分章）与 TeX（xelatex 完整
                   文档/片段）；公式经 alttext 回收 LaTeX，图片共用 images/
          ──▶ Stage 4 翻译（可选，stage4_translate，--translate zh）
                DeepSeek 分批+上下文+译名表；translations.json 断点续翻
```

### 产物目录契约（病例 049 起）

`<输出目录>/<书名>/`（work_dir 兼任缓存根与交付根）终态只留交付物 + 缓存：

```
├── epub/<书名>.epub   电子书成品
├── md/                Markdown（index.md + chapters/ 分章 + images/）
├── tex/               TeX + images/（默认完整文档可 xelatex 直接编译，
│                      首行 % !TeX program = xelatex magic comment 防
│                      pdflatex 误编译；片段模式头部带「不能直接编译」
│                      注释警告块，见 FIXLOG 病例 056）
├── vlm/ mineru/ paddleocr/
                     Stage 1 引擎缓存（按引擎名各存一份：vlm=逐页视觉模型，
                     mineru/paddleocr=规则引擎族，三者互不通用；重跑提速，可整个删）
└── structure.json / popo_blocks.json / translations.json
                     Stage 2/4 小缓存（复跑与 qc_book 需要）
```

缓存目录**按引擎键控**（`work_dir / <engine>`，pipeline.py:630）而非按
"规则/VLM" 家族合并——同一本书换引擎 A/B 时两份缓存必须共存互踩不得
（FIXLOG 047 的 MinerU/Paddle 对照实验即依赖这一点）。

`_deliver` 全部格式复制成功后，pipeline 自动清理根级中间产物
（`<书名>.epub/.tex/.md`、`<书名>_md/`、根级 `images/`、`cover.jpg`——
它们与交付副本字节相同，且每跑必从引擎缓存/PDF 重建，重跑不依赖）。
任一格式导出/交付失败则不清理（失败方向 = 不动作）。

### Stage 3 渲染一致性（2026-10-30 收拢）

正文单元本就同源：`stage3_export.build_units` 直接复用 `stage3_epub._render_popo_body`。
但此前有三处各干各的，导致「同书 EPUB 与 md/tex 说法不一」：

1. **前后页**：EPUB 走 `_render_pages_html` 并把 `page_footnote` 当噪音丢弃（P5，FIXLOG 069）；
   导出层前后页走 popo 单元渲染器 → md/tex 有注文、EPUB 没有。现在 `_render_pages_html`
   收集并渲染页脚注（编号+注文，**不造 noteref/悬空链接**），与 md/tex 内容对齐。
2. **标题显示**：EPUB 的 `<title>`/nav/ncx 与 md/tex 标题曾用 raw title，正文 h2 却已清洗
   （P3a/P3b，FIXLOG 067）。现在共享 `stage3_epub._display_title()`：`$^{①}$`→①、
   白名单裸 `^{26}`→26、剥 HTML；数学区、非白名单、转义 $ 混排原样（失败方向=不动）。
   `_convert_latex_sup` 同步支持裸上标白名单（P3b）。
   后页非 Notes 的首单元若已有真实源标题，MD/TeX 保留其 `title/title_display`，
   不再被分类 label 覆盖；无源标题仍以 label 兜底。前页、Notes 与 EPUB 的
   `_matter_content_with_label` 路径不变（病例239）。
3. **封面**：`ensure_cover_asset()` 统一「已有根 cover.jpg → 旧 md/tex images → PDF 首页提取」，
   EPUB 渲染与 md/tex 导出共用同一 `<work_dir>/cover.jpg` 契约。

校验：`tests/test_stage3_render_consistency.py` + BCA 工具 `check_format_consistency`
（EPUB/md/tex 文本/标题/脚注/封面对照）。注意：三格式序列化仍有固有差异
（front matter 英文页、TOC 行、表格渲图等），全量 `consistent=false` 只作 review 信号；
`bca_agent` 只把「脚注缺失/封面不一致/格式读失败」当关键不变量回滚。

### 新对话段与断引续接的优先级（2026-11-12，病例205）

`_should_merge` 与同页 `_rule_merge_ok` 先识别“完整句之后、以引号重新起首的新对话段”，
再判断断引续接，避免混合 curly/直引号被累计段的未闭合状态吞掉整组对白。下一块不以
引号起首的合法歌词、跨页断引续行仍合并。该优先级不修改源引号，失败方向是不合并。
病例240另将句末标点后的直双引号＋1–3位注号计作弯开双引号的闭合证据，防止该OCR
形态造成永久未闭合状态；无注号的混合引号、真实 `contd` 与普通直引号路径不放宽。

### 三位注号显示（2026-11-13，病例241）

`_fn_marker_of` 的 `_FN_MARK` 接受1–3位数字编号；旧两位上限会把真实三位page_footnote
注号误当无编号并增加「※」。四位编号仍不识别；显式Notes的 `preserve_source` 原文输出、
已有绑定与未绑注文不改型，不能据此推断可自动建立注文链接。

### 显式跨页注文续段（2026-11-13，病例243）

`_footnote_contd_continuations` 仅消费已有 `contd`、相邻跨页目标及原有合并判据。
大写续段若源注有未闭合引号可接回；否则大写守卫保持，未声明候选与完整前注后的
独立大写段不自动拼接。直接删大写守卫已被既有负例否决，未采用。
`_prefer_popo_page_types` 还接受raw `ref_text` 与已核page_footnote对齐，续段合并后
保留注文显示身份；不匹配ref_text不动作，不改普通参考文献或绑定（病例244）。

### 显式Notes的text编号续段（2026-11-13，病例250）

raw `_merge_verified_raw_note_continuations` 在显式Notes内才允许带真实编号的text源注；
仍要求 `contd`、相邻跨页、原 `merge_rules` 与原 `_idx` 身份一致。无编号text、非Notes、
延迟绑定目标不动作，源JSON不改型。大写续句除未闭合引号外，源句以定冠词 `the` 截断时
也可接回；其他非终止源句不能仅因大写起首而合并，既有独立段负例保持。MD/TeX原有
`contd` 合并路径不变（病例250）。

### 显式Notes合并标题去重（2026-11-13，病例251）

`_suppress_merged_note_heading_lines` 仅在显式Notes raw路径生效：前一title已完整包含
下一text行的归一化后缀，且该行 `_idx` 没有独立Popo来源时，跳过重复显示。完整标题文字
保留；不同文本、独立来源、非Notes不动作，不改源JSON、tree或MD/TeX。不能按标题文本
全局去重（病例251）。

### 显式索引换行（2026-11-13，病例245）

仅 `back_matter.type=index` 时，含原始换行的raw文本段加 `p.index-lines`，CSS使用
`white-space: pre-line` 保留换行。普通HTML空白折叠曾使索引行在视觉显示中粘连；
不按逗号猜条目，不改书目、普通正文或绑定，MD/TeX原输出不变。

### 合法绑定与页图证据路径（2026-11-13，病例246–248）

合法 `footnote_bind` 将注文延迟到marker所在单元渲染一次，原显式Notes位置不重复；
不能为使Notes编号外观一致而撤销已证绑定，也不按编号自动配对或实施章域过滤。
页图 `evidence.path` 相对运行时的 `run/book`，可携带形式为 `work/<书>/_bca_evidence/...`；
不是整个run，也不重复 `book/`。病例248仅修正该路径，配对、SHA与源结构不变；
从冻结副本新建run后证据校验仍通过。这是隔离数据样例，不是新渲染或自动绑定语义。
p14另按原页将单块text/level-1恢复为title/level1，不推广为全书半书名规则或整树重建。
病例252另以原页证明Chapter2的176→676；仅将text注文的首号保留并纠正为page_footnote，
再与已有41→465合并，其他marker不自动配对或批量改型。

### 源字恢复与同块更新边界（2026-11-13，病例253）

aggressive源字通道仅按原页证据修改对应块，不能批量替换美元符或装饰符。
同一Popo块的多处原文恢复须合并为一次全文更新；分别提交原始全文会让后一编辑覆盖
前一恢复（病例253辅助生成器反例，不是render或快照回写）。源JSON的其它字段、结构与
bindings保持；TeX的 `--` 为en dash，MD单块近似覆盖缺失须实读正文及清洗结果区分，不能先归因段合并。

### MD货币与公式清理边界（2026-11-13，病例254）

`bca/format_tools.py::_clean_md` 的 `_MATH_SEG_RE` 会把两个货币 `$` 之间的正文误作数学区
删除。真实MD中前段含 `$50 million`、后段含 `$2 per day`，块126全文存在却被误报缺失；
这不是段合并或导出丢字。现仅在该检查器内用临时占位符保护数字后紧跟已核语境的货币符：
`million`、`billion`、`in`、`per day`、`a year/month` 和 `, compared`，两轮公式清理后恢复。
`$2x^2+3x$` 等数学区仍删除，不保留所有 `$…$`，新单位没有真实证据不扩充。
只改变覆盖检查，不改变Popo、结构、绑定或三格式发射。

### 注文候选的章域与目标身份边界（2026-11-13，病例255只读分诊）

显式Notes使24个注节均为 `book_end`，并不提供章域归属。当前默认424条候选全部跨章；
默认endnote的183条也全部跨章，全部medium。`text_run` 可以出现在只读候选中，但
`footnote_bind` 仍只消费 `page_footnote`，不可渲染目标会在写入前整批拒绝。
零默认候选的512个marker须分为：191个同章已类型化但超过60页、305个同章text注文、
16个同章无精确注文。不能统一扩距离或批量改型。章域自动过滤仍为Proposed，未实施；
实际绑定时继续按原页逐条证明，不能将candidate_available当成可绑或同章证据。

### 跨页续写模型回写的候选关系校验（2026-11-13，病例256）

`popo.inference._contd_candidate_pairs` 复用原 `filter_contd` 的候选遍历和顺序，额外返回
供回写校验的源→目标关系。`stage2_hybrid._contd_pair_indices` 原先只检查数组范围，
模型越约返回完整句pair也能写入contd。现仅前向 `source < target` 必须属于原候选关系；
既有短且未终止的续写以及backwards/self行为保留，不能把所有pair机械改为候选过滤。
真实普通管线原4条跨页完整句误声明均被新守卫拒绝，`unsupported` 降为0；旧副本的16条
声明不自动清洗，注文被动块与后续段界另案。这只限制模型回写，不改 `merge_rules` 的
文本判据、原候选prompt、结构树、绑定或渲染合并语义。

### 货币反转义、注号与三格式覆盖（2026-11-13，病例257）

`popo.convert._unescape_md` 原遇到任意未转义 `$` 就整段不动作，连 `$^{59}$` 也阻止货币
反转义。现仅排除显式上标记号后判断真实数学区，数字前的 `\$` 还原为 `$`；真实 `$x$`
和 LaTeX 定界仍整段不动。`stage3_epub._mathmlify` 的货币守卫另接受紧随的1–3位显式注号，
共享定界符从 `m.end()-1` 起算，避免 `$130 million. $^{59}$` 被误转公式。
`bca/format_tools._protect_currency_signs` 在 `_clean_md`、`_coverage_needle` 和 `_tex_to_text`
使用独立哨兵保护已核货币语境，比较后恢复；公式清理、真实缺文报告与真实数学负例保持。
这是源层机械反转义、显示守卫与只读覆盖检查的窄修，不改源事实、章域、绑定或整树。

### 英文句点、MathML 上标与格式归一（2026-11-12，病例207）

`_NUMERIC_SUP_END` 在原有中文句末标点之外接受英文句点，并识别 LaTeX `<sup>` 与
MathML `alttext` 中的 1–3 位数字上标；普通数字、年份和真正公式仍不拦截。`_should_merge`
与同页 `_rule_merge_ok` 共用该判据，避免英文句末注号后的新段被误并。病例249补齐三位注号，
并让 `popo.inference.merge_rules` 同样不把完整句末显式注号送入续段候选；既有显式
`contd` 不被该守卫全局推翻，错误声明须凭原页单独处理。
`bca/format_tools.py` 共享 HTML `<sup>` 剥离；正文覆盖初次匹配未命中时，只按当前块的
上标值窄归一，不能整书删除数字，真实缺失仍报 missing。该增量不覆盖三位上标或裸数字，
不据此关闭连续性类问题。

### 显式 notes 与章末注的原位输出（2026-11-12，病例206）

`stage3_export.build_units` 给显式 `back_matter.type=notes` 或有章界证据的 `chapter_end`
注节设置内部 `notes_in_place`。MD/TeX 遇到该单元的 `orphanfn` 时按事件原位置和原编号
输出，不再统一收集到单元末尾；普通同页脚注、appendix/book_end 未证范围与无标记单元
仍走旧兜底。正文区 Notes 不依赖 back matter 标签，也不按标题字符串猜；注节分析失败
退回旧行为。TeX 先初始化单元标题，再发射原位注文，避免 NOTES 标题落到注文之后。
该路径只修输出位置，不能修复已被改型/折叠/删除的注文身份；后者由病例204写守卫负责。

### 图注几何顺序与跨格式一致性（2026-11-12，病例211）

当相邻text块的bbox明确位于图片下方、图片有非空嵌套注文且双方bbox完整时，
`_render_pages_html` 和 `_render_popo_body` 只在渲染视图中把该文字作为图caption，
形成图→图注→图片署名。缺证据、文字在图上、标题或非相邻块均保持原序，不改源数据。
这是处理Stage1数组顺序与页面几何冲突的窄通道，不是全书按bbox重排。

### 章末注文原位输出与合并去重（2026-11-12，病例215–216）

已有 `chapter_end` 范围的未绑定注文在EPUB按事件原位输出并跳过旧兜底；普通页脚注、
绑定注文与unresolved范围不改变。显式notes若已把无号续段并入Popo注文，则只有原 `_idx`
已从Popo消失、原文是合并注文精确后缀且页码相邻时才抑制Stage1重复；其它文字不去重。
`popo_blocks` 为可选参数，旧调用与非notes路径保持，避免把文字存在性当结构守恒。

### 默认来源完整性清单不得过滤非正文角色（2026-11-12，病例208）

`bca_runtime` 的 whole-book 与 source-coverage 共用来源工作流。`stage1(mode=list)` 不得用
`types=["text"]` 缩减清单，否则出版者行等 header/footer/aside 会在判断前被排除。每个所查
前后页在报账前必须做 `popo_diff_stage1`，逐条归因 `stage1_only`，再核实际 XHTML 与三格式；
不能仅凭 Popo 已有 ID 宣称整页完整。这是通用提示约束，不是新的确定性验收门；页图语义和
是否恢复仍由 BCA 判断。既有 `popo_insert` 能在证据成立时恢复原 footer，无需改 source_label。
默认r2已自主恢复p9出版者行与p264 EAN，fresh未发现确证来源文字丢失；这只是当前样例，
不是来源完整性类闭环。保守源字策略也可能保留OCR误读：病例209的 `PART I` 经PDF文字层证实
应为 `PART 1`，须走显式源字更正并同步heading_attachment哈希，不能把“未改原字”一律当作正确。

### 风格通道（style channel，2026-10-31 第 5 场，FIXLOG 074）

书里的特殊排版（章首提要框/诗歌/书信体/长引文…）原先一律退化为普通段落。第 5 场加了一条
**模型可传达、渲染器可支持**的通道——规则不猜版式，由模型读页图判断语义后标注：

- **数据面**：popo_blocks 新增两个**可选**字段（旧产物零影响）：
  `style`（语义风格名，白名单见 `popo/styles.py`，首批只有 `epigraph`）；
  `style_group`（分组；连续同 `(style, group)` 的文本块合成一个容器；缺组=单块自成一组）。
- **写通道**：`bca.popo_update` 字段白名单增加这两个字段（未知 style 非空→拒绝写盘；空串/null=清除；
  不改 content 不需要 evidence；dry_run/快照/审计不变）。不新增工具。
- **渲染**（三端共用 `popo/styles.py` 判定，避免说法不一）：
  EPUB `<div class="epigraph">` + 逐行 `<p class="epigraph-line">`（CSS 居中/斜体/细边框/无缩进）；
  TeX `center+fbox+minipage{0.85\linewidth}+centering+itshape` 居中方框（模板零新宏包）；
  md `>` 引用块逐行。未知 style → 普通段落（逐字节同旧行为）；合法 style + 非法/缺组 → 单块成组（内容不丢）。
  组内读序：同页且 bbox 有效时按 y0 升序（p212 实测 OCR 块序与垂直序相反）。
- **扩展位**：verse / letter / quote_block 已在词汇表登记语义、**未实现渲染**（不做半成品）；
  标题特殊显示（title_style）另案。词汇表/判断依据/验收读法：`docs/BCA-风格词汇.md`。
- 回归：`tests/test_style_channel.py`（36）+ defend 11 组 43 块活任务（内容零改，见验收包第五场）。

### TeX 成对引号显示层（2026-10-30 第四场，FIXLOG 071）

`stage3_export` 的 TeX 发射器新增英文成对引号窄守卫：`_tex_escape(quotes=True)` 用于标题/heading/TOC/caption/
脚注/孤儿尾注/`	itle`/`author`；正文 `_emit_tokens_tex` 先统计整段 ASCII 引号总数，偶数才跨 math 占位符状态机
交替转换 LaTeX 开/闭引号，奇数整段不动作、数学区不碰（失败方向=不动作）。只影响 tex→PDF 显示，md/EPUB 发射器不动。
回归：`tests/test_stage3_export.py`（含 19 条引号用例）；真书 defend PDF 首屏引号成对、全文无 ASCII 直引号；
残留奇数引号段落（源文缺引号）按铁律 0 保留并登记为验收残留。

## LLM 调用约定

所有 chat.completions 调用必须经 `llm_thinking.chat_create` 包装（5 处：
stage2_hybrid ×1、stage2_common ×2、stage4_translate ×2）——思考参数进程级
协商：能关则关（thinking:disabled），端点拒绝（400/1210）则降
reasoning_effort=low（对齐 SageRead reasoning-map.ts 恒思考模型取最低档的
口径），仍拒则不下发思考参数。**不拦任何模型**（恒思考模型慢但可用）；
并发下旧模式请求的迟到拒绝只重发不再降档（病例 025）。

## 关键数据契约

### content_list（Stage 1 → 下游的块契约）

每块：`type`（text/title/image/table/header/footer/page_number/aside_text/
image_caption/table_caption/page_footnote…）、`text`、`text_level`
（引擎标题层级；MinerU 是真层级 1..N，PaddleOCR 只有 0/1 二值——
`stage1_layout.py` 一律打 1）、`bbox`（0–1000 千分位）、`page_idx`（0 起）。

### popo_blocks（Stage 2 的标注块，stage3 的唯一输入）

在 content_list 基础上由 `popo/convert.py` 归一化：`type`/`content`/`bbox`
（0–1 浮点）/`page`（**1 起**）/`source_id`（`{book}:{content_list索引}`，
译文查找靠它）/`source_label`/`title_level`（引擎层级，**写了无人读**）、
`id`（阅读顺序）。Stage 2 追加标注：`level`（LLM 首票→锚点校正）、
`level_raw`、`contd`/`image`/`table_merge`、`_anchored`、`rescued`、
`_pos_anchor`/`_pos_num`（泛名书签位置锚定标记）。
第 5 场起另有**可选**风格字段 `style`/`style_group`（由 BCA 模型读页图后标注，不是规则产物；
缺省=普通渲染），见下"风格通道"。

> ⚠️ `source_id` 必须与 `content` 同步：锚点富化/合成改写 content 时若保留
> 旧 source_id，译文会取回原文本的译文（病例 019 的幻影'抑郁'分区即
> 富化改写 + 旧 source_id 取错译文的合谋）。

### structure.json

`engine`、`metadata`、`front_matter`/`back_matter`（[{type,label,page_start,
page_end,keep}]）、`toc_entries`（[{text,level,page}]，**page 是印刷页码**；
outline 来源时是扫描页）、`toc_source`（'outline'|None——outline 页码才能
用于正文起点回收）、`tree`（仅 QC 用，stage3 不读）、`popo_blocks_file`。

## 工作目录与 CLI

`work_dir = 输出目录 / PDF词干`；`--skip-mineru` 复用 Stage 1 缓存、
`--skip-deepseek` 复用 structure.json、`--translate zh` 开 Stage 4、
`--headless` JSON 进度（sidecar 协议见 README/集成文档）。

## Stage 4 翻译要点

- 批响应**必须 1..N 全覆盖**，缺号/跳号抛错走 重试→拆半；失败方向=保留
  原文（病例 020：缺号静默收编导致整批错位并经续翻缓存扩散）。
- `translations.json` 断点续翻按 content_list 索引对齐——**引擎缓存不变
  才可续翻**；结构重跑若改变了块集合，先删 translations.json 再跑。
- 落盘形态 `{"translations": {key: 译文}, "glossary": {…}}`（嵌套）；导出层
  （stage3_export.build_units）嵌套/平铺两形兼容读取，查无译文回退原文
  （病例 061：曾按平铺直读 → md/tex 译文导出静默退回原文）。


## 开发端BCA宿主（2026-11-11，已批准实现）

`bca_runtime/` 是独立可选开发入口，复用DSH及现有30个BCA工具，保存单书副本、真实起始草稿、会话与封存自验。用户已批准[具体范围](../docs/plans/2026-11-11-dsh-dev-mvp.md)；旧 `bca_agent` 固定策略和主转换入口继续独立。GUI默认BCA、发布打包与OS级网络／凭据边界不包含在此阶段，真实完成度见根HANDOFF。


2026-11-12获批显示语义：只有明确back_matter.type=notes的未绑定page_footnote在原位输出原编号，不改普通页脚注/绑定规则。header/aside显式显示用Popo的matter_text来源绑定记录与书内页图资产；无标记或来源/摘要/范围/资产失效一律不采用，不扩大自动过滤救援。详见根HANDOFF、bca/README及病例198–200。


### 英文TeX的CJK字体回退（2026-11-13，病例265）

英文 `_TEX_PREAMBLE_EN` 的CJK字体回退顺序为 SimSun → Microsoft YaHei → Yu Gothic → Noto Sans CJK SC，避免优先Yu Gothic时简体中文字形缺失；日文模板仍优先Yu Gothic。该选择只改变字体，不改源文字或目录标签。实际验收须编译并读PDF页，不能只凭模板存在或编译exit0判断字体与排版正确；真实缺字记录、顺序测试和编译页见根HANDOFF病例265。EPUB的 `white-space: pre-line` 不替代TeX换行验证。


### 英文matter的源标题显示（2026-11-13，病例267）

`stage3_epub._matter_display_label` 只在英文书、角色label含中文、且页首存在无内联标记的纯ASCII源标题时，以源标题作为显示标题与nav标签；随后既有 `_matter_content_with_label` 精确去重，不删除源标题。`stage3_export._extra_units` 前页以同一窄条件保留源标题；后页原有源标题路径不变。没有源标题、中文源标题、非英文书或不确定形状均保持旧label，不从文字翻译或猜标题。显式 `toc` 中首块若为 `type=text` 且 `title_level/text_level=2` 的精确 `CONTENTS`，`_explicit_toc_source_title` 仅取这个源字；`_promote_matter_source_title` 只在页首普通段落与其精确同文时改成显示 `h2`。缺少区间、层级或精确文字证据时不改显示，Popo类型和结构树不变。真实RED／GREEN及三格式证据见根HANDOFF病例267。


### 显式索引与印刷目次的跨格式换行（2026-11-13，病例268）

EPUB `_render_pages_html` 的 `preserve_index_lines` 除显式后页index外，也仅对显式前页toc启用；带 `index-lines` 的段落是既有普通段合并的硬边界。MD/TeX `_extra_units` 只给显式index/toc中含原始换行的普通段落加同类标记，`_walk` 以 `p_lines` 发射：Markdown行末两空格，TeX `\\`。不按逗号猜条目，不改普通段、参考文献、其它front matter、源JSON、绑定或合并规则。测试、真实编译和读页证据以根HANDOFF病例268为准。


### 跨页数字注号后的词边界（2026-11-13，病例269）

Popo显式contd使用 `_dehyphen_join`，旧逻辑只看末字符，遇到 `</sup>` 会把后续英文词直接拼上。现只在句末标点＋可选闭引号＋1–3位数字上标后接ASCII字母时补一个空格；普通断词、CJK、英文序数与合并判据不改。合法205→206证明空格必要；p80的180→181却是独立段，须另案清contd，不能用空格修复掩盖错误段界。真实RED／GREEN与回归证据见根HANDOFF病例269。


### 显式书目区的ref_text段界（2026-11-13，病例271）

`_render_popo_body` 新增 `preserve_ref_text_blocks`，仅 `_extra_units` 对显式 `back_matter.type=bibliography` 传入。该区间内的 `source_label=ref_text` 不走自动规则合并，但显式 `contd` 的跨页续接仍照常；其它source_label、正文、普通前后页与绑定不变。真实p318–320书目证明8个块应为7段而非1段，测试和实际三格式见根HANDOFF病例271。


### MD／TeX的序数上标占位（2026-11-13，病例272）

`_inline_html_to_text` 仅对白名单 `st/nd/rd/th` 的 `<sup>` 生成 `SUP` 占位，并去掉数字与该占位之间多余空格；MD发射 `<sup>`，TeX发射 `\textsuperscript`。数字注号保持原显示，不把普通 `<sup>` 全部改变，也不改源文字、脚注绑定或数学占位。真实 `21 $^{st}$` 源块的RED／GREEN与三格式验证见根HANDOFF病例272。

EPUB的ref_text默认分支也只对白名单 `st/nd/rd/th` 调用既有 `_convert_latex_sup`；`$^{7}$` 等其他原始标记不变。分支补齐不推广为任意LaTeX清洗或上标语义推断。


### 无源标题的英文角色标签（2026-11-13，病例274）

`_matter_display_label` 在英文书、中文角色label且无可用英文源标题时，仅对显式 `copyright` 与 `dedication` 分别回退为 `Copyright`、`Dedication`。这两个词是既有结构角色的英文显示名，不是翻译或改写书籍源文字。未知角色、非英文书、已有源标题与不能确认的形状不进入该回退；Popo、结构树、绑定与源JSON不变。MD／TeX `_extra_units` 前页用同一白名单角色显示，不以书名、页正文或其他标签猜源标题。验证证据及实际比较中角色label替换的保留差异见根HANDOFF病例274。


### 显式目次源块与未解析contd边界（2026-11-13，病例276）

`_render_pages_html` 及其binding路径在显式toc的merge路径给普通text/paragraph来源块加 `index-lines`，不再只给块内已有换行的段落加类，使裸 `<p>` 不被 `_merge_broken_paragraphs` 自动拼接。显式index仍走merge=false，只在含原始换行时加该类，其它前后页不改。`_promote_matter_source_title` 与 `_matter_display_label` 仅额外接受这个已知类，保证显式CONTENTS仍能提升为h2；其它class不因此放宽。raw路径不读取显式contd，不能借本修复新增raw合并语义；Popo的合法显式contd继续按原路径续接。

Popo自动规则合并前，当前块有未解析contd，或最近文本块有未解析contd时均不动作；缺失目标及目标落在当前渲染范围外都不能借用自动规则续接。合法目标和其它source_label／普通前言的合并判据不变，源JSON与结构树不改。


### 显式恢复footer的段界（2026-11-13，病例277）

`_prefer_popo_page_content` 在原有“Popo已恢复为text、source_label=footer、同页唯一bbox且原文相同”分支保留无contd的边界标记。`_render_pages_html` 与binding路径据此加 `no_indent`，使恢复footer不被 `_merge_broken_paragraphs` 续到下一页正文；普通页脚仍不按形状猜内容，合法contd不改变原raw处理。`_render_popo_body` 对当前恢复footer与最近恢复footer均无contd时都禁止自动规则拼接；合法显式contd优先，普通source_label=text不变。源JSON、结构树、文字和既有binding不改，版权页其它段与装饰符不属于此窄修。


### 精确OCR失败提示检测（2026-11-13，病例282）

`bca/scan_tools.py` 的pseudo_text增加 `ocr_failure_notice`：仅当整段文字归一为已核的 `The image is too blurry to recognize any text content.` 时产生high待核候选，近似句、附加正文、无图text和其它OCR文字不命中。detail明确要求页图复核，检查本身不自动删除、不改源块；实际清理仍由既有popo_remove按指定块、证据与备份完成。此信号不是图片区域推断或全局失败句删除规则。


### 前后页已核正文角色同步（2026-11-13，病例287）

编号注文由 `_numbered_note_identities` 保护首号、独立目标和类型；误标为page_footnote的无号正文可依真实页图恢复text，不是删插绕过。`_prefer_popo_page_content` 只在raw块原为page_footnote、同页唯一bbox、原始 `_idx` 与source_id末段吻合、原文精确一致，且Popo当前为text、source_label仍为page_footnote时，把raw渲染视图恢复为text。真实注文、source_label不符、索引／文字／位置不符或重复歧义均不动作；不改Popo、source_label、源字或整树。该分支用于raw前后页同步，不能把MD／TeX的Popo路径变化当作同一缺陷。真实对照与验证边界见根HANDOFF病例287。


### 已核页眉的源顺序（2026-11-14，病例288）

有效 `matter_text` 记录的原始type=header，且同页全部普通正文都在其bbox下方时，`apply_reviewed_text` 在转text前设置 `_matter_header_first`。两个raw渲染入口只据此稳定保持该块先行；不做整页y排序，普通header、aside_text、跨页块、缺失或重叠bbox以及无标记输入不动作。Popo显式插入顺序、Stage1原索引、源文字和绑定不改。该标记只表达已核来源的位置，不允许模型自报位置或绕过来源身份校验。真实价格行样例与后置负例见根HANDOFF病例288。


### 前后页已删除原始文字／代码块的回执同步（2026-11-29，病例431）

EPUB raw前后页与MD／TeX的Popo路径是两条独立数据源路径：`_render_pages_html`消费Stage1渲染副本，`_extra_units`消费当前Popo。`_suppress_superseded_raw_blocks`现沿用既有图／表删除回执，增加raw `text`／`code`：只在显式keep且非noise页、当前Popo未恢复同一source_id时，依 `removed_blocks_*.jsonl` 抑制唯一原块。原始索引、页码、raw类型、归一化bbox及convert口径原文全符才动作；`text`用 `_unescape_md` 对齐，代码读 `code_body`，不是模糊文本匹配。

`_removed_raw_text_matches`对恢复块、重复身份、文字／类型／位置不符、缺账或坏账一律不动作。函数只改raw渲染副本，不改Stage1、Popo、structure、baseline或正文，不扩大到header、ref_text、其他角色或Agent内核。恢复同source_id时保留raw原文；被合法裁图替代的代码块只去旧`<pre>`，裁图及相邻原文保持。格式检查的跨页同文匹配可能掩盖独立缺口，不能用计数归零代替实际XHTML差分与原页证据。
