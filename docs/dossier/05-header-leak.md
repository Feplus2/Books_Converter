# 05 页眉泄漏（窜入正文）机制与语料量化

> 调查范围：只读代码 + 只读产物证据，未改任何源码/配置，未跑转换。
> 证据脚本与原始数据：`_regress/header-leak/scan.py`、`scan_result.json`（51 个工作目录全量扫描）、`match.py`（content_list↔popo_blocks 引擎配对校验）、`verify.py`/`context.py`（md/EPUB 逐条核对）。
> 运行命令：`$env:PYTHONIOENCODING='utf-8'; .venv/Scripts/python.exe _regress/header-leak/scan.py`
> 结论以代码与实跑证据为准，wiki/FIXLOG 只作交叉印证。

## 0. 结论（先给答案）

1. **页眉的主泄漏通道不是 Stage3 渲染，而是 `popo/convert.py` 的"页眉每种文本首次出现保留为 text"**（`popo/convert.py:146-163`）。header 在这一步被洗成 `type=text`、`source_label=header`，之后所有"噪声类型不晋升/不渲染"的守卫（`stage2_common.py:911-914`；`stage3_epub.py:712、860`）**全部认不出它**。
2. 保留后的 text 块进入正文流，唯一的出口是"恰好命中目录锚点被晋升为标题"；没锚上（无目录书、页眉≠任何目录条目、页码偏移闸门拒绝）就**没有下一步"降回噪声"的动作**——`_dedup_anchored_titles`（`stage2_common.py:1543`）与 `_sink_unanchored_plain`（1678）都只遍历 `type=="title"`，对 text 完全无操作。于是它被 Stage3 的 Popo 渲染路径当普通段落输出（`stage3_epub.py:1221-1360`）。
3. 语料量级【事实，含重复工作目录】：51 个工作目录中 content_list 共 **15,979 个 header 块**、去重后 **3,720 种页眉文本**；popo_blocks 里仍残留 **2,941 个 header 来源块**，其中 **2,788 个仍是 `type=text`**（会渲染成 `<p>`），仅 153 个被晋升为 title。**38/51 个目录至少存在 1 条残留**。极端书：德意志意识形态 1,173 条、机械设计手册 460 条。
4. 用户"频繁窜进来"的两个直接放大器：① 页眉文本带页码/编号变体（"圣殿 1959-1961…" 短横 vs "1959—1961" 破折号；"11-4/11-5/11-7"），`re.sub(r"\s+","",htext)` 这个去重键挡不住变体，**每种变体各留一条**；② 页眉文本打断 Stage3 的跨页续段拼接（contd），把下一页的正文半句吸进页眉行（《圣殿》前言第 19 行）。
5. 与用户观感对应的两种形态要分开：**（i）正文中间插入一行页眉**（《圣殿》md:357、EPUB chapter_001 p25；机械手册 md:187 的 "11-4"）；（ii）**章首与真标题重影/重复一次**（《圣殿》"序篇·追逐梦想/01/序篇" 三行压在 "### 追逐梦想" 之前；汉语语义学 p18 章题在正文里又出现一次）。

## 1. header 的完整生命周期（Stage1 → Stage2 → EPUB）

### 1.1 文字版状态转移图

```
[引擎原始块]
 ├─ PaddleOCR-VL label: header/footer/number/aside_text
 │    → stage1_layout.py:29-36 映射为 content_list type: header/footer/page_number/aside_text
 │    → stage1_layout.py:157-160 写入 text（header_image 置空）
 ├─ MinerU content_list: 原生 type=header/footer/page_number/aside_text
 └─ VLM 引擎: _to_content_list() 生成 type=header（stage1_vlm.py:939-960）
      ├─ _demote_running_heads(): 页首前两块中"剥号后命中书眉候选/标题频次≥3"→ 降 header（stage1_vlm.py:241-269）
      └─ _head_is_running(): 书眉==当前章题且 printed_page>目录页 → 不发射 header（stage1_vlm.py:596-609）
              │
              ▼
[popo/convert.py:146-163]  type in _SKIP_TYPES（header/footer/page_number/aside_text/...）
   ├─ header：text 去空白后作 key，**全书记住"首次出现"**
   │     ├─ 形如"第X编/篇/卷/部|Part…"（_PART_HEADER:28-32）→ emit("title")  ← 编名直接捞回
   │     └─ 其余 → emit("text")，source_label 仍为 "header"（:151-161）
   ├─ footer/page_number/aside_text/discarded/chart：无首现通道，直接丢弃（:25, :146, :162）
   └─ 其他未知类型 → 当正文 text（:165-167）
              │
              ▼
[stage2_*]  blocks 进入 finish_structure（stage2_hybrid.py:139-160 调 content_list_to_pages；stage2_vlm.py:83-149 自行映射）
   ├─ _calibrate_levels 锚点救援（stage2_common.py:908-939）
   │     ├─ 911-914：**只有 type 还是 header/footer/... 才被拦住**——已被 convert 洗成 text 的页眉不受此保护
   │     ├─ 925-927：精确命中锚点且长度≤64（或引擎已标 title）才进入候选
   │     ├─ 931-934：非 title 块要求 |扫描页-(印刷页+偏移)|≤8 页，运行头通常远离章首页 → 被拒
   │     └─ 935-936：命中则 type=title、level=锚点层级（"首现页眉=章首页标题"的合法通道）
   ├─ _anchor_generic_outline（1799-1829）：泛名书签页候选 title/header/text，页顶优先；纯文本须 y1≤45%
   ├─ _dedup_anchored_titles（1543）/ _veto_junk_titles（1627）/**只处理 title**
   ├─ _sink_unanchored_plain（1678-1712）：titled = type=="title" 的块（1687-1688），**text 不参与下沉**
   ├─ _global_level_pass（2118）：只给标题定级
   ├─ _anchor_frontmatter_lexicon（2225-2262）：只在前/后页区、只认 title/text，可把"序/前言/后记"页眉晋升 L1（圣殿 p10 "前言"就是这样被救的）
   ├─ 写 popo_blocks.json（2394-2396）——**此处仍是 text**
   └─ popo.build_tree（2400）：tree.py:72-76 按 source_label 把 text"还原"为 header——但只作用于 deepcopy 出来的 tree（tree.py:66），**tree 仅供 QC，不回写 popo_blocks，也不参与 EPUB/md 渲染**
              │
              ▼
[stage3_epub.py]
   ├─ 旧版 content_list 渲染路径：header/footer/... 直接跳过（712-715、859-861）
   └─ Popo 渲染路径（本书主路径，popo_blocks 存在时走这里，1677-1679）：
        _render_popo_body 只按页过滤（1034-1036），**没有噪声类型过滤器**；
        type≠title 的块一律落入文本流程（1337-1360）→ header 来源的 text 被输出为 <p>
        contd 续段合并（1039、1345-1347）：若续段前插入了一条页眉 text，续段会并进页眉行；
        规则合并兜底（1348-1355，_rule_merge_ok:471-486）
              │
              ▼
         EPUB（chapter_XXX.xhtml 的 <p>）/ Markdown（stage3_export.py:58-110 复用 popo_blocks）
```

**一句话**：header 在 Stage1 是噪声、在 convert 里被"赦免"一次、在 Stage2 只有"晋升"一个出口、在 Stage3 因类型已变 text 而正常渲染。泄漏 = 赦免后没被晋升、也没有任何"降回噪声"的兜底。

### 1.2 为什么这是"设计缺口"而不是某个守卫写错

- **内容永不丢**的不变量（wiki/02:80-81）与 `popo/convert.py:147-150` 注释是一体两面：保留首现本意是救"章节首页标题被引擎误标成 header"（病例 004 的"参考文献"、病例 022 追记的 CM ch2 "Amorphous structure"）。这个判断本身合理。
- 缺口在于：**"首现保留"只做了 type 层面的赦免，没有配套的"事后审判"**。救回来的块要么被锚点收编（title），要么就永远躺在 text 里。`_sink`、`_dedup`、`_veto` 都只治理 title，Stage3 又不认识 source_label。
- 直接后果就是用户看到的两种观感，而不是"偶尔漏一条"。

## 2. 语料实证（6 本，中/英、PaddleOCR/MinerU/VLM、有/无目录）

统计口径：header 块数与唯一文本取自 content_list（引擎配对已用 `match.py` 校验：popo_blocks 的 header 来源文本能在该引擎 content_list 的 header 集合中找到，匹配率见备注）；"残留"= popo_blocks 中 `source_label=header` 且 `type=text` 的块数（未扣前/后页，属上界）。表内路径均只读访问。

| 书（工作目录） | 引擎/语言/目录 | content_list header 块/唯一文本 | popo 残留(text/title) | 产出现象（抽查） |
|---|---|---|---|---|
| 《圣殿》`D:\My_Library\圣殿\圣殿 1959-1961 信阳大饥荒沉思录 (张向持)` | PaddleOCR+hybrid / zh / **toc=0** | 333 / 14 | **13 text** / 1 title | md 10/13 条可逐行复现；见 §2.1 |
| `The German Ideology`（REG 同名目录） | PaddleOCR+hybrid / en / toc=111 | **2756 / 1173** | **1173 text** / 0 | 全书页眉（书名+页码变体）每变体留一条；popo_blocks 层面 1173 条 text（EPUB 未逐条核对，标上界） |
| 《机械设计手册 润滑与密封》`_regress\vlm-lab\out-mineru\jixie` | MinerU+hybrid / zh / **toc=0** | 540 / 463 | **460 text** / 1 | md:187 `11-4`、md:226 `11-5`、md:185 `$\sqrt{2}=5-1$`、38 处 `续表` 均单独成段（页眉带页码） |
| `QFT`（`_regress\QFT\…`） | MinerU+hybrid / en / toc=112 | 288 / 85 | **68 text** / 4 | p14 `xiv Notation`、p18 `2 Introduction`、p19 `1.1 Overview` 等页眉首现均为 text；4 条 "12.2 Chapter 2 267" 被误升 title（页眉+页码幻影） |
| 《民法总论》`D:\My_Library\民法总论\…` | PaddleOCR+hybrid / zh / toc=173 | 535 / 29（配对 0.85） | **33 text** / 6 title | p25 `第一章 民法概念论`、p32 `012 民法总论`、p9 `简目003`、p13 `详目003` 仍为 text；6 个"第X编"页眉被 `_PART_HEADER` 捞成 title |
| 《汉语语义学》`_regress\汉语语义学\汉语语义学(贾彦德)` | MinerU+hybrid / zh / toc=72 | 423 / 20 | **18 text** / 2 title | p18 块序列末尾 `第一章…`(source=header, text) 紧跟在真节标题 `二 传统语义学`(title) 后 → 章名在正文重复一次 |
| `vlm-hybrid` 的 8 个工作目录（QFT/Born a Crime/民法总论/feeling_great…） | VLM+stage2_vlm / en,zh | 有 header 输出 | **0** / — | `stage2_vlm._annotated_blocks` 直接丢弃 header/page_number（stage2_vlm.py:89-90、148）→ **VLM 路径无"首现保留"通道**；其泄漏风险在 Stage1（见 §3-A） |

### 2.1 《圣殿》专项（用户这次点名）

【事实】content_list 中这些页眉**确实是 `type=header`（PaddleOCR 没有漏标）**，page_idx 7/8/12 是 `圣殿 1959-1961：信阳大饥荒沉思录`、page_idx 17 是 `序篇·追逐梦想`（脚本核对）。但 convert 的 key 只去空白（`popo/convert.py:154`），于是：

- `md\chapters\04-01序篇.md:25-29`（P18）：三条独立页眉行 `序篇·追逐梦想` / `01` / `序篇`，紧接真标题 `### 追逐梦想` → "章首三行页眉压标题"。
- 同文件 `:357`、`:6612`（P25 变体 `圣殿 1959—1961：信阳大饥荒沉思录`）插在正文两段对话之间；EPUB `EPUB/chapter_001.xhtml` p25 同样位置复现（上一段"当晚，路宪文把商城…"，下一段"路宪文再问…"）。**这正是用户说的"圣殿 1959-1961…"页眉窜进正文**——且与 p9 的短横版本是两个去重 key，所以各留一条。
- `md\chapters\02-前言.md:19`（P9）：`圣殿 1959-1961：信阳大饥荒沉思录中央纪委二次全会上的讲话）`——页眉把上一页未完结段落的续段（popo_blocks id=50 的 `contd=52`，id=52 就是这句）吸进了自己这一行。机制：id=51 的 header 来源 text 插在 contd 对之间，Stage3 见 `open_para` 还是页眉、id=52 又在 `contd_targets` 里，就直接 `_dehyphen_join`（stage3_epub.py:1039、1345-1347）。**这是页眉泄漏里观感最坏的一种：页眉+正文半句合体。**
- `md:3231/3239`（P96）`中篇·地狱门前` 各出现一次（页眉 + 篇首页标题同文，各留一条变体）；`:4439/4447`（P250）`下篇 · 希望不灭` 同；`:6769`（P364）`后记：漫漫十年为"一谏"`。
- `md:11`（目录页文字）`165 "涌泉"不薄滴水缘——粮站站长"盗粮"救官03 中篇 04 下篇`：目录页（P16-17）未被识别为目录页，目录条目文本作为正文块漏进正文——**同类"本该消失的东西留在正文"**，但机制不同（front_matter 识别/降格，不属 header 通道），单列挂 task-2。

结论：**《圣殿》toc=0（无锚点）是页眉残留不被收编的根本原因**。同一本书两个工作目录（LIB 原库 vs _regress 副本）都复现，排除偶发。

### 2.2 观感差异：中间插一行 vs 重复一次

- **正文中间插一行**（更刺眼）：圣殿 md:357；机械手册 md:187 的 `11-4`、md:226 `11-5`、38 处 `续表`——页眉是页码/续表标记，被读者当成正文乱码。
- **章首重复一次 / 重影**：圣殿 P18 三行页眉 + 真标题；汉语语义学 P18 真节标题后又来一条章名；QFT 4 条"12.2 Chapter 2 267"页眉被误升成标题（`_PART_HEADER` 不匹配；是 `_anchor_generic_outline`/救援误判或引擎畸形标题，具体待查）。
- **重复章/空章**（机制 C）：FIXLOG 病例 006 已登记"运行头=章名的书会有跨页重复标题与空章"（FIXLOG.md:126-127）；本轮《民法总论》EPUB 4 个 part_* 文件只有 h1、无 `<p>`（part_000/004/008/010），是篇扉页正常形态还是页眉晋升造成的空壳**未人眼核实（待确认）**。

### 2.3 全局量级

51 个工作目录（含同一书多份副本，含引擎混配，`qc_book.py:44-46` 已警告此陷阱）：header 块 15,979、唯一页眉文本 3,720、popo 残留 header 来源块 2,941、其中 text 2,788、promoted 153、含残留目录 38 个。**页眉泄漏不是边角料，是系统性的**。

## 3. 归因分类（A-D）

### A. 引擎类型标注错误（页眉被标成 text/aside_text，或页眉与正文混在同一块）

- 【代码事实】hybrid 路径**没有任何本地页眉检测器**：stage1_layout.py 只按引擎 label 映射（:29-36、157-160），convert 只按 type 分流（:25、146-167）。唯一的页眉形态检测长在 VLM 路径：`_demote_running_heads`（stage1_vlm.py:241-269，仅前两块、仅"剥号命中候选/title_freq≥3"）、`_head_is_running`（:596-609，仅当书眉==当前章题且 printed_page 已入章内）。
- 【文档病例】FIXLOG 病例 033 追记（FIXLOG.md:977-981）：GLM 把书眉塞进正文块（`012 民法总论`）污染正文并截断跨页合并 → 才有了 `_demote_running_heads`；病例 042 续（:1269-1270）：`第三章 习题 3-1（第 132 页）` 式页眉幻影被晋升 L1。
- 【本轮语料】未自动定量出"引擎漏标 header 且已泄漏"的干净实例（扫描器对"页顶重复 text"的信号不够特异，误报多为 `于是`/`data` 一类正文词）；本条置信度中，只有 FIXLOG 病例支撑。**结论：A 类在 hybrid 上无兜底，且不可用现有产物可靠量化。**

### B. 被 convert 保留为 text 后，没被锚点收编，也没下沉/过滤（**主因，占绝大多数**）

- 代码链：`popo/convert.py:146-163` 保留 → `_calibrate_levels` 救援失败（无目录 toc=0，或页眉不在 ±8 页闸门，stage2_common.py:931-934）→ `_dedup`/`_veto`/`_sink` 只看 title（1543、1627、1687-1688）→ `_anchor_frontmatter_lexicon` 只覆盖前/后页区（2236-2245）→ 写 popo_blocks（2394-2396）→ Stage3 Popo 渲染文本流程（1221-1360）。
- 实例：圣殿 13 条（含 p9/p25 两个书名前缀变体）；德意志 1173 条；机械手册 460 条；民法总论 33 条；高数 63 条；城市与国家财富 15 条。产物证据见 §2 表与 `_regress/header-leak/scan_result.json` 的 `hdr_leaks`。
- **放大器**：去重键只有 `re.sub(r"\s+","",htext)`（convert.py:154），页眉带页码/短横-破折号/续页标记就成新变体。机械手册 540 块→463 种文本（页眉=页码本身）；圣殿 14 种中 2 种是同一书名页眉（P9 短横、P25 破折号）。

### C. 标题去重/空章/章名页机制副作用

- `_sink_unanchored_plain` 只把"无锚 title"压深，对 text 不动作（1678-1712）——这是"保留为 text"能长期存活的结构原因。
- `_anchor_generic_outline` 允许 header 作候选（1799-1829，唯一例外），页顶优先、纯文本 y1≤45% 闸——这是正确的例外通道，但只对"泛名书签条目"生效，普通书无用。
- 章首同文重复：VLM 有 `_head_is_running` 抑制，hybrid 没有等价机制 → 页眉=章名的书在章首页不可避免多一条 text（圣殿/汉语语义学实例）。FIXLOG 011（:236-239）"民法总论全章节重复"是同类病，当年只修了阈值（y2 0.08→0.10），且修的是 VLM 的 `_demote_running_heads` 阈值，hybrid 不受益。
- 已知副作用（文献）：病例 006 残留"跨页重复标题与空章"；病例 023：真章题被目录页降格后，下一页运行头被救援顶上——"电影播了十分钟才标开头"（FIXLOG.md:678-701），后来靠"救援跳过噪声类型"（911-914）挡住；但该闸门对 **convert 已洗白的页眉无效**（这正是 B 的根因）。

### D. 页眉本身是章名/书名（运行头 running head）与章首页标题同文 → 重复一次

- 圣殿 P18 页眉 `序篇·追逐梦想` 与真标题 `追逐梦想`（前缀差异，非完全同文）、`上篇·大难临头` vs `大难临头`、`中篇·地狱门前` 页眉与篇首页标题同文（md:3231/3239 各一）。
- 汉语语义学 P18：真节标题 `二 传统语义学`（title）之后，章名页眉 `第一章 语义研究的发展与现状`（text）仍然出现在同页正文——**读者在同一页看到"二 传统语义学"后突然一行"第一章…"**。
- 机理【推测，基于代码】：该页眉精确命中目录锚点，但 b.page=18、锚点印刷页≈1，`page_offset` 闸门（931-934）判 |18-(1+0)|=17>8 拒绝晋升；拒绝后无"降噪"动作，于是留 text。这是"闸门把噪声挡在标题之外，却把它留在正文里"的典型。

## 4. 修复方向（按风险从低到高；本轮不改代码）

对齐铁律 0（失败方向=不动作）与"内容永不丢"（wiki/02:80-81）：**任何方案都只改类型/渲染，不删文本，不确定时保持现状。**

### 方案 1（最低风险，优先做）：在写 popo_blocks 前加"header 来源 text 的事后审判"

位置：`stage2_common.finish_structure` 末尾、`_anchor_frontmatter_lexicon` 之后、写文件（2394）之前。只处理 `source_label=="header"` 且 `type=="text"` 且未被 `_anchored`/`_fm_rule` 的块，满足以下之一才 `type="header"`（渲染层已跳过，stage3_epub.py:712/860；Popo 路径需在 `_render_popo_body` 加同款 skip，或统一在 1034 的过滤里加一行）：
(1) 文本归一化后与"全书已存在的 title 文本"相同或是其短变体（剥页码/标点/破折号）；(2) 与书名归一化文本高相似；(3) 页顶单行且为纯页码/编号形态（`11-4`、`01`、`续表`）+ 同族变体在全书 ≥3 次。
- 为什么符合"不动作"：不删内容、不改层级、不参与晋升；只把"本来该在渲染层消失的噪声"退回噪声类型。误判代价=少一条正文行（且该行文本仍保留在 popo_blocks 可回溯），不会产生幻影标题/错章。
- 风险：圣殿这类 toc=0 的书写，章首页眉（如"上篇·大难临头"）可能承担结构标题作用，降噪后篇名丢失 → 需把 (1) 限定为"与已有 title 同文/变体"，无 title 可比时不动作。

### 方案 2（低-中风险）：升级 convert 的首现去重键，按"页眉族"而非精确文本

`popo/convert.py:151-160`：key 改为 `_norm_head_key(htext)`——剥首尾页码、统一 `-/-/—`、去空白、casefold。效果：圣殿 P9/P25 两个书名页眉收敛为 1 条；机械手册 463 种收敛到 51 族（`hdr_families` 实测）。仍只保留每族第一条并交给后续锚点，不删内容。
- 失败方向：归一化只影响"是否保留首现"，最坏情况是少保留一条本可作为标题的页眉 → 后续救援少一次机会（不动作），不会误晋升。
- 风险：族键过粗可能把两个真标题并掉，故只做"页眉通道"的键，正文/标题不动。

### 方案 3（中风险）：把 VLM 的运行头思想泛化到 hybrid（形态检测器）

在 Stage2 增加离线检测：同文本跨 ≥3 页、每次都在页顶（y1≤10%）、长度≤40、且不是已锚定 title → 这些页在后续标记为 header 来源/噪声；章首页（首次出现页 == 锚点目录页或全文首次）**不降**，以避免误伤病例 004 的"章首页标题被标 header"通道。
- 失败方向：阈值保守+只降不删+只在"多页重复"时动作；单次出现不动作。
- 风险：病例 006 已知"运行头=章名"书，跨页重复标题可能被误降；必须结合"首次出现页不降"（同 `_head_is_running` 的 printed_page 判定思想，stage1_vlm.py:596-609）与锚点存在性双条件。需要真书回归（CMP/BAC/民法总论/圣殿）+ 新测试。

### 方案 4（中风险，独立问题）：Stage3 contd 合并时先跳过 header 来源块

`stage3_epub.py:1345-1347`：若 `open_para` 来自 `source_label=="header"` 的块，遇到 contd 续段时应先 flush 页眉行再合并续段，避免《圣殿》02-前言.md:19 那种"页眉+半句正文"合体。失败方向=不合并（宁可断段，符合 `_rule_merge_ok` 的保守设计）。
- 需要改合并语义 → 必须补测试 + 真书回归，风险高于方案 1/2。

### 可用信号与陷阱

可用信号（按可靠性）：`source_label`（popo_blocks 里仍在，最可靠）> 跨页重复（≥3 页）> 页顶 bbox y（y1≤8-10%）> 与书名/章名归一化相似度（剥数字/破折号/标点）> 奇偶页交替（左右页眉）> 字号/字高（扫描件上不可靠，wiki/02:102-105 已证）。
陷阱：① 章首页页眉可能就是真章题（病例 004 的合法晋升通道），不能一刀切；② 页眉带页码变体，精确文本去重一定失效；③ 页眉=书名/篇名的书，"降噪"可能丢掉真实篇名（圣殿）；④ 目录页/罗列页把多个标题放一起会被误当页眉（`_anchor_frontmatter_lexicon` 的"同页≥2 命中整页跳过"是样板，stage2_common.py:2251-2255）；⑤ 竖排/日语/装饰前缀会绕开归一化。

## 5. 未解问题与置信度

- 【未解】2,788 条残留只在 popo_blocks 层面确认；逐条人眼核对最终 EPUB 渲染只做了圣殿（10/13 条在 md 复现）与机械手册（抽查 6 条），其余按代码路径推断，**全局精确渲染数可能低于 2,788（前/后页 keep 区、body_range 外的块不渲染）**。置信度：机制高，数量中。
- 【未解】A 类（引擎漏标 header）本轮没有可自动量化的干净实例，只有 FIXLOG 043/033 病例；若要修 A，建议先用 VLM 的 `_demote_running_heads`/`_head_is_running` 信号在 hybrid 上做离线标注试验。
- 【未解】《圣殿》toc=0、目录页文本漏进正文（md:11）属于目录重建主线，task-2 深入；本报告只把它列为"同类残留"并给交叉证据。
- 【未解】《民法总论》4 个无正文的 part_* 是否页眉晋升副作用，需人眼读原 PDF 篇扉页确认。
- 【建议】方案 1+2 可先做小规模真书试验（圣殿/机械手册/民法总论/汉语语义学），不改任何现有语义，验证后再进强制验证链。

置信度：header 生命周期与 B 类机制 **高**；C/D 类定性 **中高**；全局数量 **中**；A 类与修复效果 **中/未验证**。
