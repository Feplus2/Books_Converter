# 01 管线设计全景与规则系统解剖

> 调查卷宗（内部工作稿），2026-10-17。依据：源码、wiki、FIXLOG 与真实产物；
> 只读调查，未改任何源码。引用格式 `文件:行号 函数名`；标「推测」处为推断，
> 未实证。本文件解释设计、不给改动建议。

## 0. 先给非专家的一张地图

**这段话回答什么问题：这套系统到底怎么把一本扫描 PDF 变成一本有章节树的电子书？**

把整条管线想成一家出版社的流水线：

1. **Stage 1 是"速记员"**：把 PDF 每页的图变成文字块，附上位置（bbox）和引擎自己的
   版式判断（谁是标题、谁是表格）。三个速记员（MinerU / PaddleOCR-VL / VLM）录出的
   笔记格式统一，叫 `content_list`。
2. **Stage 2 是"结构编辑"**：决定"哪些字是章、哪些是节、哪一页属于哪一章"。
   它是整条管线唯一真正复杂的地方。它不信速记员说"这是标题"，而是拿"印刷目录"
   当法律条文去核对正文；核不上的宁可不当标题（正文段落内容永远保留）。
3. **Stage 3 是"排版工"**：只看 Stage 2 的判决书（`popo_blocks.json` +
   `structure.json`），按层级切章、生成 EPUB 的嵌套目录，并把同一份结构导出成
   Markdown / TeX。
4. **Stage 4 是"翻译"**（可选）：按阅读顺序分批翻译，产出 `translations.json`。

**关键事实：代码里的执行顺序是 Stage 1 → Stage 2 → Stage 4 → Stage 3**
（`pipeline.py:296-538`：翻译在 `pipeline.py:381-409`，EPUB 在 `411-538`）。
原因是译文必须作为输入参与 EPUB/MD/TeX 的渲染，翻译不是"成品之后的附属动作"。
wiki 与 README 的流水线示意把 Stage 3 画在 Stage 4 前面，见 F 节。

**Stage 2 的心智模型**：目录条目是"法律"，正文标题块是"嫌疑人"，Stage 2 是法庭。
证据等级是固定的：**锚点（与目录匹配）> 引擎已判标题/几何位置 > LLM 局部投票 >
编号形状先验**。每条守卫失效时的默认判决都是"不动作"——不锁、不晋升、不合并、
不删内容（AGENTS.md 铁律 0；全仓库注释反复引用）。

## A. 四级管线与三个数据契约

### A.1 四级一句话职责

| 阶段 | 一句话职责 | 主要产物 | 代码入口 |
|---|---|---|---|
| Stage 1 | 逐页解析，产出统一的块列表 | `<work_dir>/<engine>/…content_list.json`、`images/` | `ocr_provider.get_provider`（`ocr_provider.py:75`） |
| Stage 2 | 用目录锚点+形状栈重建标题层级 | `popo_blocks.json` + `structure.json` | `stage2_hybrid.analyze_structure_hybrid` / `stage2_vlm.analyze_structure_vlm` |
| Stage 3 | 线性切章、嵌套 nav、三格式导出 | `<书名>.epub`，再复制进 `epub/ md/ tex/` | `generate_epub`（`stage3_epub.py:1513`）、`export_book`（`stage3_export.py:802`） |
| Stage 4 | 分批全文翻译 + 译名表 | `translations.json` | `translate_book`（`stage4_translate.py:159`） |

### A.2 三个契约：字段、谁写、谁读

**（1）content_list（Stage 1 → 全下游）**：每块有 `type`（text/title/image/table/
header/footer/page_number/aside_text/page_footnote/equation…）、`text`、`text_level`
（引擎标题层级）、`bbox`（0–1000 千分位 xyxy）、`page_idx`（0 起）。写入者：
`stage1_mineru.py`/`stage1_paddleocr.py`/`stage1_vlm.py`。读者：`popo/convert.py`
（归一化）、`stage2_common.py`（目录页码修复/目录页识别）、`stage3_epub.py`
（图片文件、脚注文本）、`stage4_translate.py`（翻译条目按 content_list 索引编号）。

**（2）popo_blocks（Stage 2 标注块 → Stage 3 唯一结构输入）**：由
`popo/convert.py:49 content_list_to_pages` 把 content_list 转成按页分组的块：
`type`/`content`/`bbox`（0–1 浮点）/`page`（**1 起**）/`source_id`
（`{book}:{content_list索引}`，`popo/convert.py:73`；译文按它取回）/`source_label`/
`title_level`/`id`（阅读顺序）。Stage 2 追加 `level`（最终层级）、`level_raw`
（首票备份）、`contd`（跨页拼接目标）、`image`（图注归属）、`table_merge`、
`_anchored`（锚定锁死）、`rescued`、`_pos_anchor`/`_pos_num`（泛名书签位置锚定）、
`_fm_rule`（词表锚定）。写入者：`finish_structure`（`stage2_common.py:2266`）
或 `analyze_structure_vlm`。读者：`stage3_epub._render_popo_body`、`stage3_export.build_units`、
`popo.build_tree`（只建 QC 用树）、`qc_book.py`。
注意：`title_level` 字段**写了无人读**（`popo/convert.py:88` 写入；全仓库无读取点，
stage3 里的 `title_levels` 局部变量来自 `block["level"]` 而非该键）——wiki/01:85 的
说法与代码一致。

**（3）structure.json（Stage 2 → Stage 3/QC）**：`engine`、`metadata`、
`front_matter`/`back_matter`（`{type,label,page_start,page_end,keep}`）、`toc_entries`
（`[{text,level,page}]`，**page 是印刷页码**）、`toc_source`（`outline`/None，
VLM 路径为 `vlm`，见 F 节）、`tree`（仅 QC）、`popo_blocks_file`；VLM 路径另有
`cross_check`（只报告不动作）。写入者：`pipeline.py:362` 调用 `save_structure`；
翻译后 `pipeline.py:404` 再写一次以补 `title_zh`。读者：Stage 4 读 metadata；
Stage 3 `generate_epub` 读 `engine` 决定走哪条渲染路径（`stage3_epub.py:1555`）、
`_body_range` 读前后页边界（`stage3_epub.py:933`）；`stage3_export.build_units`
从磁盘重读（`stage3_export.py:57`）；`qc_book.py` 读全量。

**（4）translations.json（Stage 4 → Stage 3）**：`{"translations": {key: 译文},
"glossary": {…}}`。key 是 content_list 索引（caption 带 `.capN`）。写入者
`translate_book`（每批完成即落盘，`stage4_translate.py:229-231`）；读者
`stage3_epub._translation_of`（`stage3_epub.py:607`，按 `source_id` 查，逐级回退）
与 `stage3_export.build_units`（`stage3_export.py:72-81`，嵌套/平铺两形兼容，
查不中回退原文——病例 061）。

### A.3 三引擎的能力边界与 Stage 2 分流

| 引擎 | Stage 1 能力边界 | 给下游的结构信息 | Stage 2 路径 |
|---|---|---|---|
| MinerU 云 | 版面分析强（跨页表合并、rowspan 最好），免费 1000 页/日；跨页表最强 | `text_level` 是真层级 1..N | `stage2_hybrid`（DeepSeek 文本标注 + 规则收尾） |
| PaddleOCR-VL 云 | 整页识别、图注绑定准、速度快（≈0.5 s/页）；跨页续表弱 | `text_level` 一律打 1（`stage1_layout.py:222`），相当于没有层级 | 同上 |
| VLM 逐页直读 | 多模态，版式语义/脚注/目录先验是一等公民；成本最高（≈3 元/本、≈3 s/页） | 自己给 `text_level` 1–5、图文配对、目录先验（SQLite） | `stage2_vlm`（薄编排，不再重打标） |

分流点在 `pipeline.py:338-361`：`engine == "vlm"` 走 `analyze_structure_vlm`，否则走
`analyze_structure_hybrid`。**为什么 VLM 要另起编排器**：规则版 `finish_structure`
的前提是"输入缺页漏标、结构靠猜"，所以有目录检测、页码救援、合成标题等一整套
"救济"；VLM 输入已经由视觉模型逐页判过，救济规则反而会制造"反向救援"误伤
（`stage2_vlm.py:4-19` 自述）。因此 stage2_vlm 复用共享层但**严禁合成动作**
（不调用 `_rescue_by_page`，`stage2_vlm.py:18-19`），目录先验直接作锚
（`stage2_vlm.py:585-604`），并用 `_cross_check` 只报告不动作（`stage2_vlm.py:484`）。

## B. finish_structure：顺序即语义

**这段话回答什么问题：为什么 Stage 2 收尾的步骤顺序不能调换？每一步在保护什么？**

`finish_structure`（`stage2_common.py:2266-2414`）的实际顺序：

```
_drop_duplicate_pages（重页丢弃）
→ _light_metadata_pass（metadata/前后页/toc_entries，唯一"读目录"的 LLM 调用）
→ pdf_toc 清洗（已弃用，pipeline 恒传 None，stage2_common.py:2302-2308）
→ 规则目录兜底（LLM 0 条 + 本地探到目录页 → _rule_toc_extract）
→ _repair_toc_pages（真实印刷页码 + 目录页集合）→ _detect_toc_pages_by_entries
→ 目录页降格集只取 ≤25 页
→ 伪造目录硬兜底
→ _fix_front_matter_toc
→ _calibrate_levels（目录页降格→锚点救援→图注过滤→形状栈→运行头收敛→缩写去重）
→ _anchor_generic_outline（泛名书签位置锚定）
→ _rescue_by_page（页码救援/合成）
→ _dedup_anchored_titles（目录序三明治查重）
→ _veto_junk_titles（无锚垃圾否决）
→ _sink_unanchored_plain（无编号无锚标题下沉）
→ _global_level_pass（LLM 全局定级）
→ _anchor_frontmatter_lexicon（前后页词表锚定，最后一步）
→ 写 popo_blocks.json → popo.build_tree（仅 QC）
```

顺序的理由按"证据必须先清洗、后使用"排列：

1. **重页丢弃最先**：重复扫描页会污染后面所有统计（偏移投票、标题密度、目录页
   命中数），必须在任何计数前去掉（`stage2_common.py:2281`）。
2. **轻量兜底在块标注之后**：LLM 判断后页边界时需要"全书标题列表"
   （`popo_titles`，`stage2_common.py:2292-2297`），这是"结构模型先看一遍正文"的
   结果，顺序反了就没有依据。
3. **目录页码修复在伪造判定之前**：LLM 给的页码可能整体瞎编（数字与条目分离的
   目录版式），先用同页数字块按 y 坐标重配（`_repair_toc_pages`，
   `stage2_common.py:1190`），伪造指纹才比得准；同时它顺带产出目录页集合
   `toc_pages`，供下一步降格用。
4. **目录页 ≤25 页的过滤必须在降格前**：章首 mini-TOC 与全局目录同形，若不限
   书首，真章题会被降格成正文、下一页运行头再顶替（病例 023，`stage2_common.py:2329-2334`）。
5. **伪造目录判定必须早于一切锚定**：假条目一旦进锚点表，会以最高优先级把错误
   层级锁死，形状栈/字号阶梯全部跳过（病例 017/019，`stage2_common.py:2336-2358`）。
6. **救援必须在查重/否决/下沉之前**：系列块（如"答学友问 1..12"）依赖救援先把
   首项锚上，后项才有参照；下沉若先执行，会把系列首项压错地方（病例 008 追记，
   `stage2_common.py:2379-2381` 注释）。
7. **全局定级倒数第二**：它要看到"已经被救援、查重、否决、下沉清洗过"的标题表，
   否则会给垃圾标题定级；且锚定块锁死跳过（`stage2_common.py:2124-2135`）。
8. **词表锚定最后**：病例 028 的拍板——前言/序/版权页这类印刷目录常不收的条目，
   由词表规则兜底，执行后不再被任何机制覆盖（`stage2_common.py:2389-2392`）。

### B.1 锚点匹配的 6 条优先级（`_match_anchor`，`stage2_common.py:724`）

输入假设：目录条目与正文标题块都先过 `_normalize_title`（`stage2_common.py:482`）
归一化（剥上标/装饰前缀/HTML 标签/LaTeX 命令、去 $ 与空白、弯直引号统一、全半角
括号统一、编号句点归一、casefold）。判断依据逐级降落：

1. **精确命中**：归一化键相等；另有 `_PROBLEM_PREFIX_RE` 剥离键补精确
   （"Problem 3.1. X" → "X"，病例 024）。
2. **块是锚点前缀**（如"第一章" → "第一章 民法概念论"）：要求块键 ≥3 字符或含
   CJK——单字母 'A' 曾前缀命中 'Acknowledgments'（病例 019/021）。
3. **块是锚点尾部**（分隔页模式，取最短）：通用小节词（Summary/Exercises…）
   禁止尾配，防'Exercises'尾配'12 Solutions to exercises'（`_GENERIC_TAIL_WORDS`，
   `stage2_common.py:707`）。
4. **锚点是块的前缀**（目录被截断）：限锚 ≥6 字符，防'1.1'误配'1.1.2'（病例 006）。
5. **块是锚点子串**：限块 ≥8 字符且**须覆盖锚长 ≥40%**——单词块 'Depression'
   曾子串命中 41 字符分区条目、锁成幻影 L1（病例 021）。
6. **模糊兜底**：有界编辑距离（<8 容 1，否则容 2），**超限返回 limit+1 必须拒绝**
   ——旧版 best_dist=3 曾照单全收，'total'/'1._____' 全部命中退化锚 'vi.'
   （病例 019）。另有系列守卫：块=锚点+数字/字母后缀是系列另一项，不得模糊命中
   （病例 008）；日期强键命中后若余部不同→歧义→不动作（`stage2_common.py:798-811`）。

**失效方向**：全部优先级走完仍不匹配 → 返回 None，不强行配。这是"宁可漏，不可错"。

### B.2 形状栈（`_calibrate_levels`，`stage2_common.py:844-1166`）

输入假设：分块 LLM 的首票层级只有"局部相对意义"，跨块会漂移（病例 019 背景）。
判断依据：编号形状（第X编/第X章/一、/（一）/1./罗马/字母…，`_SHAPE_PATTERNS`，
`stage2_common.py:535`）在全书的相对深度稳定。锚定形状的排名键取目录真实 level；
未锚定形状按编号次序外推（锚定 level + 0.5 + 微偏移）。然后经典大纲栈推理：
同形同级（兄弟替换）、新深形 +1（嵌套）、浅形回弹出栈；锚定块把栈重置到真实层级
（`stage2_common.py:1047-1084`）。**失效方向**：没有锚点时用首票/形状历史值；
栈空时取"同形状历史值，否则首票"（`stage2_common.py:1081-1082`）——不凭空造层级。

同一函数里还有三道顺序敏感的小守卫：目录页标题降格（`:868-884`）、锚点救援
（`:886-939`，噪声类型 header/footer/page_number/aside_text/discarded 永不晋升，
纯文本块须过位置闸门：已锚定标题估计"印刷页→扫描页"偏移 ±8 页；引擎已标标题
的块豁免闸门）、图注几何过滤（`:945-995`，锚得上的绝不动）、运行头收敛
（`:1086-1104`，同文更早出现且 y2≤10% 的页首块降回正文，病例 009/011 阈值从 8% 放
到 10%）、同页同文/缩写去重（`:1111-1163`）。

### B.3 救援/合成（`_rescue_by_page`，`stage2_common.py:1843`）

输入假设：目录条目是可靠的，但正文里可能没有对应块（章扉页竖排/美术字被 OCR
整块漏识别，病例 001/006）或 OCR 错字超出文本阈值。判断依据：已锚定标题的
"扫描页 − 印刷页"偏移投票；取**局部偏移**（最近邻）而非全局—扫描件可能丢印刷页。
**合成标题块只对章级条目、只插稀疏页（≤4 块，像章扉页），节级只晋升不合成**；
**偏移票众数 <3 直接放弃救援**（票分散=目录页码被 LLM 瞎编，合成只会造幻影，
病例 001）。失效方向：不救、不合成。

### B.4 查重（目录序三明治，`_dedup_anchored_titles`，`stage2_common.py:1543`）

输入假设：同一个目录条目可能对应多个正文标题块（章题页 + 章首页重复、运行头
OCR 变体）。判断依据：**看锚点身份，不看显示文本**——译文措辞差异会让显示层
查重失效（'梅兰妮'/'梅琳达'，病例 021）。择优方法：以"唯一命中锚点的块"为可信
骨架，把候选块的阅读位置夹到骨架相邻锚点的目录序区间（三明治）里，落在区间外
即幻影（如引用框把第 26 章全文引在第 13/14 章之间）。一致者优先，平级留阅读顺序
首个。**失效方向**：只把多余块降回正文（type=text, level=-1），文本不丢；骨架太
稀无从判定时留首个（`stage2_common.py:1599-1600`）。

### B.5 否决器（`_veto_junk_titles`，`stage2_common.py:1627`）

输入假设：无锚、无编号的短标题若真是章/节，目录里一定有它。判断依据：单字母/
单 CJK 字/署名行/单个英文词（索引字头 'A'/'I'/'V'、'马克·诺布尔博士 著'，病例
021）；运行页眉形态（"第X章 … （第 N 页）"）任何形状都降。**豁免**：锚定块；
复发 ≥3 的相同短标题（'Summary'/'Exercises' 是教科书章末固定小节，病例 021 追记）。
**失效方向**：只降格不删，真小节退化为正文段落，内容零丢失。

### B.6 下沉（`_sink_unanchored_plain`，`stage2_common.py:1678`）

输入假设："目录里没有的标题不许浮到章级"。判断依据：无编号、无锚的标题必须严格
深于前面最近的锚定章（+1 级）；再从字号阶梯 `_height_ladder_map`（`stage2_common.py:1500`，
按 bbox 高度聚类、仅用锚定块标定 rank→level）拿"只许加深、不许上浮"的几何修正。
**失效方向**：无锚定时不动；几何只加深。

### B.7 全局定级（`_global_level_pass`，`stage2_common.py:2118`）

输入假设：局部投票会漂移，但把"清洗后的全书标题表"（ID/页/形状/锚定/文本）
一次交给 LLM 可以收口。判断依据：prompt 的 6 条规则（同形同级、无编号更深、
序列连续、跳级≤1、前后页与章同级、拿不准给更深），输出 `[[ID, level]]`；
锚定块锁死、无编号块受下沉底线钳制、层级钳 1..8（`_apply_global_levels`，
`stage2_common.py:2092`）。**失效方向**：调用/解析异常 → 保持现有层级（安全降级，
`stage2_common.py:2158-2160`）。

### B.8 前后页词表（`_anchor_frontmatter_lexicon`，`stage2_common.py:2225`）

输入假设：印刷目录通常不收前言/序/版权页/后记；这些条目每本书都有，形态固定。
判断依据：归一化全等或"词表词+括号署名"（'前言（贾彦德）'）+ 页区约束（首章前/
末章后）；词表刻意保守（导言/Introduction/附录/参考文献/目录不收）。
**失效方向**：不在词表/不在页区一律不碰；目录页上的罗列行跳过；同页 ≥2 命中
整页跳过（Contents 页会同时列出 Dedication/Acknowledgments，病例 028）。

## C. 设计→病例→机制：12 个守卫的真实来历

| # | 设计/守卫 | 病例 | 它防止的灾难（若不设它会怎样） | 失效方向 |
|---|---|---|---|---|
| 1 | 目录提取截断/窗口（`_PAGE_CHARS`=4000、`_find_toc_page` 扩窗、大目录拆分重试） | 003、019、029 | 目录被单页字符截断丢 11–19 章；目录被前页推到采样窗外→LLM 按 prompt 输出 []，锚点体系全灭 | LLM 空手→规则目录兜底；探不到目录页→维持原窗 |
| 2 | `_build_anchors` 弱键拒收 + 双形态键 | 001、019、022 | 退化条目 'VI.' 当锚点吞掉 4–7 字符短块；标题以年份结尾时剥尾把年份吃掉导致永远锚不上 | 丢弃退化条目→回退形状栈 |
| 3 | `_match_anchor` 6 级优先 + 超限拒绝 + 系列守卫 + 40% 覆盖率 | 006、019、021、024、024 追记、031 | 幻影 L1；子串误配分区条目；'答学友问1' 模糊命中父锚点；公式/HTML 工件标题锚不上 | 不匹配→交给后续守卫 |
| 4 | 锚点救援位置闸门 ±8 页（`_calibrate_levels`） | 019 | 章内"章节摘要表"逐条命中锚点被晋升→目录乱序/重复章 | 不晋升 |
| 5 | 救援噪声类型闸门 | 023 | 真章题被降格后，下一页运行头（header）顶替成章标题（"电影播了十分钟才标开头"） | 噪声永不晋升 |
| 6 | 目录页降格只取 ≤25 页 | 023 | 章首 mini-TOC 被当目录页→真章题降格、nav 吞章 | 深页不降格 |
| 7 | 伪造目录硬兜底（两识别器都没找到目录页 / ≥80% 页码全等） | 017 | LLM 拿标题列表编造假目录，假条目把错误层级锁死 | 丢弃→形状栈+编号先验 |
| 8 | `_repair_toc_pages` + 救援众数 <3 放弃 | 001、003 | 页码分离版式下 LLM 编等差页码→按错误偏移合成 8 个幻影标题块 | 放弃救援、不合成 |
| 9 | `_dedup_anchored_titles` 目录序三明治 | 021 | 同章"编号版+无编号版"双条目进 nav；引用框/量表表头锁成幻影分区 | 多余块降正文，内容不丢 |
| 10 | `_veto_junk_titles` + 复发豁免 | 021、021 追记 | 索引字头/署名行/量表表头上目录；初版误杀每章复发的 Summary/Exercises | 只降格不删 |
| 11 | `_sink_unanchored_plain` + 字号阶梯只下沉 | 008、010 | 篇内小标题吸附到章级；几何聚类误分把标题抬浅 | 只加深不上浮 |
| 12 | `_anchor_generic_outline` + `_normalize_generic_outline_levels` | 022、022 追记 | 纯泛名书签 'Chapter N' 文本锚定全灭→层级平铺；章题被标 header/level=0 时丢失、裸章题无章号 | 只锁书签页页顶候选；无候选不动 |

此外还有：`_anchor_frontmatter_lexicon`（病例 028，outline 弃用后前言/序的免费真值）、
`_global_level_pass`（病例 011，A/B 实测刘擎 0 调整、民法总论 105 调整）、
`_fix_orphan_series`（病例 009，先救后罚，2 起跳保守不罚）、
`_rule_toc_extract`（病例 030，GLM 内容过滤 1301 拒答时的最后一张网，0→44 条）。

## D. LLM 在链路里的确切位置

**这段话回答什么问题：LLM 到底做哪几件事？为什么不让它直接定全书结构？**

### D.1 五处 `chat_create`（`llm_thinking.py:47`，统一思考参数协商）

| # | 调用点 | prompt 目标 | 输出契约 | 失败后果 |
|---|---|---|---|---|
| 1 | `stage2_hybrid._deepseek_generate`（`stage2_hybrid.py:35`，一行程/一块） | 4 项局部判断：跨页拼接、标题层级、图文关联、跨页表格合并；system prompt 显式规定 `<|id|>…<|level|>` 格式（`:64-101`） | 拼接对/图注对、`id→level`、并入标记列表 | 单分块失败→该块结果空；全部失败→RuntimeError→pipeline 降级 `_fallback_structure`（`pipeline.py:766`） |
| 2 | `stage2_common._light_metadata_pass`（`stage2_common.py:366`） | 书首 ≤15 页 + 书尾 5 页采样：metadata + 前后页 + `toc_entries`；prompt 明确"采样中无目录页必须输出 []"（`:40-86`） | JSON 对象；大目录截断时拆两个紧凑调用重试（`:381-407`） | 降级 `_fallback_metadata`；toc 空→规则兜底/无目录路径 |
| 3 | `stage2_common._global_level_pass`（`stage2_common.py:2146`） | 全书标题表统一层级 | JSON `[[ID, level]]`，只含无锚标题 | 解析失败→保持现有层级 |
| 4 | `stage4_translate._translate_batch`（`stage4_translate.py:110`） | 一批 ≤6000 字符 + 前一条上下文 + 滚动译名表，整批文学翻译 | `{"translations": {"1":…}, "terms": {…}}` | 重试 3 次→拆半；仍失败保留原文 |
| 5 | `stage4_translate.translate_book` 书名翻译（`stage4_translate.py:252`） | 译书名 | 纯文本 | 异常静默，退回原文名 |

**事实**：这 5 处是"源调用点"；实际每本书的调用次数随编排器不同：VLM 引擎只调
`_light_metadata_pass` 这 1 处（`stage2_vlm.py:595`），Hybrid 引擎则另有 4 类分块任务
+ 全局定级。**例子**：`stage2_hybrid` 的 system prompt 花了大量篇幅约束格式，
因为 DeepSeek 没见过 popo 微调模型的 `<|id|>` 约定，不显式规定就会写散文
（`stage2_hybrid.py:38-40` 注释）。另：VLM 引擎的视觉模型调用走
`vlm_client.py:138` 直接 `client.chat.completions.create`（多模态输入，不是文本
`chat_create` 链路；wiki/06:94 亦说明该路径需自建）。

### D.2 为什么当年放弃"整本书交给 LLM"（v3→v4→现行）

PROJECT.md 的 v3 方案（`PROJECT.md:270` 起）是 Pass 1 把全书塞给 DeepSeek 输出完整
`structure.json`、Pass 2 碎片化候选再问。v4 文档开头即写"放弃'全书塞给 DeepSeek'
的 v3 构想"（`PROJECT.md:3`），理由链是：

1. **token 浪费大、准确率有限**（`PROJECT.md:294`）：全书一次输出结构，模型既要读
   又要写全书标题表，注意力与输出预算都不够；碎片化 Pass 2 又"无上下文，无法判断"
   （`:295`）。
2. **专用模型在专门任务上更强**：Popo 的标题层级重建 TEDS 53.7→90.6 一类指标
   （`PROJECT.md:13-18`），四个子任务正好覆盖跨页拼接/表格/图注/层级。
3. **MinerU 云 API 不提供 Popo**，只能本地 4B 部署（`PROJECT.md:20-24`），这条后来
   也解释了为何仓库最终回到"云端文本 LLM 做局部判断"的 Hybrid。
4. **成本与不确定性**：v3 认为"LLM 成本可忽略，时间才是瓶颈"（`PROJECT.md:281`），
   但真正的顾虑是**不确定性不可验证**——LLM 给的整书结构没有可当场核对的真值；
   而目录条目 + 锚点匹配每一步都能算命中率、能写单元测试（病例 019 的 QC 25/25
   全绿却成品稀碎，正是"只看 LLM 自评"的反面教材）。
5. **可验证性**：现行架构把 LLM 限制在"局部问题"上（`stage2_hybrid.py:8-11` 自述
   "LLM 回答局部问题，代码拼装全局结构"），全局结构由确定性规则拼装，因此每条
   规则都能被 FIXLOG 病例和测试钉住。

### D.3 哪些理由今天可能已过时（推测）

- **上下文窗口**：v3 时代的"全书塞不下/输出预算不够"顾虑，在今天的长上下文模型上
  已部分失效；但"一次输出全书结构≠可验证"这一条不随模型变强而消失（推测）。
- **成本**：现行 Hybrid 一本书 Stage 2 实测 ≈0.14 s/页（`pipeline.py:102` 的估算口径），
  翻译才是大头；若换更强模型做全局结构，成本增量可能仍可接受（推测，未实测）。
- **本地 4B Popo**：PROJECT.md v4 的 Popo 本地路线在当前 pipeline 里已不是默认路径
  （默认是 `stage2_hybrid`），这与"GPU/部署门槛"有关（推测；仓库内未见 4B 推理的
  当前实测数据）。
- **不变的部分**：无论模型多强，"目录是真值、锚点可核对、失败方向=不动作"这套
  工程约束仍然成立——这是本仓库真正的资产，而不是某个模型。

## E. Stage 3 切章/nav 与 Stage 4 翻译的硬护栏

**这段话回答什么问题：Stage 3 按什么规则把标题流切成章和目录？翻译怎么保证不错位？**

### E.1 Stage 3 的硬规则

1. **spine/partition 由目录词形决定，不由绝对 level 决定**。`_spine_from_toc`
   （`stage3_epub.py:62`）扫目录条目：命 `_PARTITION_HINT`（第X编/篇/卷/部、part/
   volume、`I. …`、`Section IV`）的是分区层，命 `_CHAPTER_HINT`（第X章/chapter、
   `12. …`）的是章层。多级编号 `1.1`/`5.5.1` 有 `(?!\d)` 负向前瞻，**永不触发
   章词形**（`stage3_epub.py:54-58`；病例 023 曾因此把 5.1–5.9 全压平）。
   无目录时回退：取最小标题层级，若顶层过半是分区词形则章层再深一级
   （`stage3_epub.py:1099-1112`）。
2. **线性切章**：遍历标注块，`level ≤ partition` → divider（编分隔页）；
   `level ≤ spine` → chapter（新 xhtml）；更深 → 章内 h 标签，`h{min(level-spine+2,6)}`
   （`stage3_epub.py:1243-1289`）。EPUB 的 nav 最多 3 层（`_emit_popo_body` 文档串，
   `stage3_epub.py:1373`）：编 Section 套章 Link，章下有节时用 Section(href)+子链接。
3. **章级判重只许同 kind 合并**：`_similar`（去标点/大小写后互为包含）只在
   divider←divider 或 chapter←chapter 时合并。病例 022：'STRUCTURE' 分区页与
   'Crystal structure' 章仅一词重合，跨 kind 包含会把四个 Part 首章全吞进分区页；
   病例 028：章标题以 'Part III: The Dance' 收尾时，裸分区词 'PART III' 会反向吞章。
4. **`_body_range`**（`stage3_epub.py:933`）：正文 = front_matter 最后一项
   `page_end+1` 到 back_matter 最早 `page_start-1`；当 `toc_source == "outline"` 时，
   泛名条目的最小页码可回收正文起点（防 LLM 前页分类把分区扉页划进 front_matter，
   病例 022）。注意：outline 先验已弃用（病例 028），该回收分支在当前 pipeline 里
   基本不触发，见 F 节。
5. **章号显示**：泛名书签位置锚定的裸章题（'Thermal properties'）由 Stage 3 补
   `N.` 前缀（`_pos_num`，`stage3_epub.py:1237-1241`，display-only，译文同样前置）；
   裸标题经 `_enrich_title` 用目录完整文字富化（`stage3_epub.py:995`）。
6. **`epub3_pages` 关闭**：管线不产 pagebreak 锚点，开启时 ebooklib 会把脚注回链
   收进 page-list（`fnref_*` 进目录，病例 019）。

### E.2 Stage 4 的护栏

1. **批响应 1..N 全覆盖**（`stage4_translate.py:124-135`）：只接受每批每条都有非空
   译文的响应，缺号/非字典即抛错→重试→拆半递归（`:145-153`）。病例 020：旧版按
   序号静默映射，模型合并短碎片导致整批后移错位，并写进 `translations.json`
   断点缓存扩散；修复后 206 条 nav（含幻影）收敛到 129 条。
2. **断点续翻按 content_list 索引对齐**（`:180-192`）：每批完成即落盘
   `{"translations","glossary"}`；重跑只翻新条目。前提是 Stage 1 缓存不变；
   结构重跑改变块集合时旧译文会错位（wiki/01 的既有告诫）。
3. **失败即保留原文**：批翻译最终失败返回 `{}`（`:155-156`），导出层
   `_translation_of` 查不中回退原文（`stage3_epub.py:607`），绝不产出可疑映射。
   相关契约病例 061/062：`stage3_export.build_units` 对嵌套/平铺两种落盘形态兼容、
   译文命名/双出由 `LANG_SUFFIX`（`stage3_export.py:31`）与 pipeline 的
   `--export-lang` 决定，文件名恒以原文书名为基准（`pipeline.py:429-448`）。

## F. 文档与代码漂移清单（核对结果）

**这段话回答什么问题：wiki/README/PROJECT 里哪些说法已经对不上当前代码？**

1. **wiki 索引漏页**：`wiki/00-index.md:7-16` 只列 01–08，但仓库有
   `wiki/09-stage2-vlm.md`、`wiki/10-todo-v2.md`（且 README 已引用 wiki/09）。
2. **`toc_source` 取值**：wiki/01:98 写 `toc_source`（`'outline'|None`），但
   `stage2_vlm.py:604,658` 会写 `"vlm"`；`_body_range` 只识别 `"outline"`
   （`stage3_epub.py:950`），因此 VLM 路径的正文起点回收不会触发。
3. **代码行号引用过期**：wiki/01:54 称引擎键控缓存目录在 `pipeline.py:630`，实际
   630 行是 `_cleanup_root_exports` 内部；work_dir 的创建在 `pipeline.py:260-261`，
   缓存加载在 `pipeline.py:734 _load_stage1_cache`。
4. **PROJECT.md v4 已过时**：`PROJECT.md:37` 说 Stage 2 是 `stage2_popo.py` + 本地 4B
   Popo 推理，`PROJECT.md:47` 说每页采样 800 字符；实际代码无 `stage2_popo.py`，
   默认编排是 `stage2_hybrid.py`（云端文本 LLM 四项标注），`_PAGE_CHARS = 4000`
   （`stage2_common.py:37`）。"已落地"的架构描述停留在 v4 当天。
5. **流水线顺序**：README:11-16 与 wiki/01:5-34 画的是 Stage 1→2→3→4，代码实际
   执行 1→2→**4**→3（翻译先于装订，`pipeline.py:381-411`）；这影响对"翻译失败是否
   影响 EPUB"的理解（翻译异常被吞，EPUB 照出原文，`pipeline.py:405-407`）。
6. **"七层嵌套"的口径**：README:75-76 说七层嵌套目录全部归位；实际 EPUB nav
   最多 3 层（`_emit_popo_body` 注释，`stage3_epub.py:1373`），七层只体现在正文
   h 标签（最多 h6）与内部 level；nav 的编→章→子标题是展示口径。
7. **`finish_structure` 步骤列表**：wiki/02:42-68 的顺序块末尾停在
   `_global_level_pass → 写 popo_blocks.json → build_tree`，漏了最后执行的
   `_anchor_frontmatter_lexicon`（`stage2_common.py:2389-2392`，病例 028 的关键机制；
   wiki/02:12 正文里提到但步骤图未列）。

## G. 未解问题与置信度

- **高置信**：A/B/C/E/F 的代码坐标与病例均来自源码与 FIXLOG 原文互证；数据契约
  的"谁写谁读"已逐处 grep 确认。
- **中置信**：`stage2_vlm` 的交叉校验在实际 VLM 全量跑中的报告量未实测（本轮只读
  代码）；`_body_range` 的 outline 回收分支当前是否完全死代码，取决于是否还有
  调用方注入 `pdf_toc`（pipeline 恒 None，但没有全仓库穷举所有入口）。
- **推测（未实证）**：D.3 关于"长上下文模型能否替代锚点+规则"的判断；"本地 4B
  Popo 为何退出默认路径"的部署原因。
- **未覆盖（属其他卷宗）**：《圣殿》目录条目 0 条的具体失效点见 02 号卷宗；
  页眉泄漏机制见 05 号；VLM 直读目录页实证见 06 号。
