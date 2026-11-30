# FIXLOG — 兜底策略病例登记

每本"翻车"书一条病例，格式固定：

> **书目 / 引擎** | 现象 → 根因链 → 修补点（文件：函数）→ 回归测试 → 状态

阅读指南：结构判断的修补只落在三层——
**适配器层**（stage1_*：把引擎脾气翻译成契约，只动文本形态）、
**契约信任层**（stage2_common：凡 LLM 输出皆首票，真值来自几何与投票）、
**系统层**（路径/打包/分片，与内容无关）。
每条守卫的失败方向必须是"不动作"，不是"乱动作"。

> 文档定位（2026-11-05）：本文件是**追加式病例史**，不是当前状态总入口。
> 单病例“已修复 / 已验证”不等于该缺陷类已收敛，更不等于全项目稳定；
> 当前开放类、重开结论与下一步看根 `HANDOFF.md` 和收敛看板。

---

## 病例 001｜必须保卫社会 / PaddleOCR — 幻影章节

- **现象**：EPUB 被切成 20+ 章，章名错乱重复（'one 7 JANUARY 1976' 出现在错误页）。
- **根因链**：目录页码被排成独立 aside_text 数字块（与条目分离）→
  LLM 提取 toc_entries 配对不上，瞎编等差页码（真实 1/23/43… 编成 1/17/33…）→
  `_rescue_by_page` 偏移投票全乱 → 按错误偏移在正文合成 8 个幻影标题块。
- **修补**（stage2_common.py）：
  - `_repair_toc_pages`（新）：条目块与数字块按 bbox y 坐标同行重配真实页码
    （dy≤25 千分位贪心，支持罗马数字→置空，因其与正文偏移 regime 不同）；
  - `_rescue_by_page`：偏移众数 <3 票直接放弃救援（票分散 = 页码不可信）；
    已满足判定加"完整键精确命中即满足"（强证据不看位置）；
  - `_build_anchors`：剥尾页码保留完整形态（'1976' 不是页码是年份）；
    恰好两级且高层级 ≤2 个无编号条目 → 收敛到多数层级（防 LLM 拔高前言）；
  - `_calibrate_levels`：目录页标题降格（toc_pages 由 repair 识别：
    ≥3 条目命中 + ≥3 数字块）；同页同文标题去重（含锚点富化后的重复）；
  - `_normalize_title`：加 casefold（'FOREWORD' ↔ 'Foreword: …'）。
- **回归**：tests/test_stage2_toc.py — repair_* / rescue_* / anchor_* /
  calibrate_* 共 10 例；本书重跑树 = one–eleven 平铺、零幻影。
- **状态**：已修复并验证。

## 病例 002｜必须保卫社会 / 系统层 — 文件名尾空格

- **现象**：`--skip-mineru` 重跑时 FileNotFoundError: 工作目录找不到。
- **根因**：PDF 文件名 '...(David Macey) .pdf' 词干以空格结尾，Windows 建目录
  时静默剥离，后续按原名 iterdir 失败。
- **修补**：pipeline.py / app.py 统一 `stem.rstrip(" .")`。
- **回归**：本书重跑通过。**状态**：已修复。

## 病例 003｜民法总论 / PaddleOCR — 轻量兜底截断 + 转义污染 + 目录多形态

- **现象**：首跑只剩 15 个平章，编层级丢失；二跑 53 章过度切分（目录条目 +
  列表项混进树）。
- **根因链**（四个独立问题）：
  1. 目录 ~200 条，`_light_metadata_pass` 单次响应超 max_tokens 截断 →
     toc_entries 全丢 → 0 锚点；
  2. 固定 200 页分片 → 3 片排队 48 分钟；
  3. PaddleOCR 输出 markdown 转义（'1\. 要件'、214 处 '\]'）→ 编号形状检测
     失效 → 列表项被投成 L1；
  4. 简目（独立条目）+ 详目（点线页码 blob 块）并存，目录页识别单一形态
     覆盖不了；且初版按行识别误杀章首页（章+本章节标题，形似小目录）。
- **修补**：
  - stage2_common：轻量兜底失败拆两个紧凑重试（`_LIGHT_META_PROMPT` +
    `_LIGHT_TOC_PROMPT` 数组格式只采样书首）；
  - stage1_paddleocr：`_chunk_pages` 按平均页体积自适应（≤45MB/≤1000 页，
    本书单任务 709s，提速 4 倍）；`_MD_ESCAPE_RE` 数学区外解转义；
  - stage2_common：`_detect_toc_pages_by_entries`（新）：条目行命中 ≥3 +
    （数字行 ≥3 或占比 ≥50%）+ **印刷页码跨度 >30**（章首页跨度≈0 不误杀）+
    邻页扩展（长目录残余页）。
- **回归**：tests 新增 parse_toc_array / unescape / detect_toc_pages_* 6 例；
  终验 **21 单元（6 编 15 章）与 MinerU 基准完全一致**。
- **状态**：已修复并验证。残留 cosmetic：'Default Title' 空章（popo 占位）、
  第六编 重复一章（页眉被 _PART_HEADER 捞回，与真章扉页相邻同名）。

---

## 已知边界（不是 bug，暂不接）

- LLM 标题投票有 ±1 轮波动（同一本书两跑标题数差几个）——锚点+形状栈
  吸收大部分，残余为散文小标题被投成 L1（内容无损）。
- LLM 提取的目录**层级**仍可能错（两级目录收敛只兜"拔高前言"一种形态）。
- 页码与条目同行但 y 错位 >25 千分位的目录版式，重配会漏。

## 当前回归资产

- 单元测试：`tests/test_stage2_toc.py`（23 例，每例对应真实病例场景，
  运行 `python tests/test_stage2_toc.py`）
- 结构体检表：`qc_book.py <work_dir>...`（内容完整=红：非空块缺失/
  目录条目未锚上/幻影合成块；结构瑕疵=黄：重复标题/空章/降级 metadata；
  自动配套 content_list 与 popo_blocks 的引擎版本）
- 基准书目（结构真值）：
  - 民法总论（561p，七层深目录）：**21 单元 = 6 编 15 章，874+ 页脚注**
    （MinerU / PaddleOCR 双引擎须一致）
  - 必须保卫社会（328p，英文，页码分离目录）：one–eleven 平铺、0 幻影
  - teoh2010flame（21p 论文，跨页大表）：5 章、11 HTML 表、上下标残留 0

## 病例 004｜刘擎西方现代思想讲义 / PaddleOCR — 后页节标题三连丢

- **现象**：'答学友问'、'参考文献'、'人名索引' 三个后页节标题未锚上。
- **根因链**（三种独立的匹配缺口）：
  1. '答学友问' 正文块是 '答学友问1'（差 1 字），模糊匹配门槛 len≥6 把它挡在门外；
  2. '人名索引 $^{①}$' 的上标脚注标记进了归一化键；
  3. '参考文献' 的正文标题只以 header 形态出现（PaddleOCR 把章节首页的
     标题行当页眉），popo/convert.py 丢弃全部非编名 header。
- **修补**：`_match_anchor` 模糊门槛 len≥4；`_normalize_title` 剥 `$^{...}$`
  与法式装饰前缀 '— X. —'；popo/convert.py 页眉每种文本首次出现保留为
  text（交锚点晋升裁决，编名仍直接捞回为标题）。
- **顺带**：同页缩写标题去重（'21 | 阿伦特Ⅱ' vs 完整章名，去标点+前导
  编号后前缀判定，同级弃缩写）——解决章占位页的"空章"问题。
- **回归**：anchor 52/55 → **55/55**，黄牌及以下。
- **状态**：已修复并验证。

## 病例 005｜Naissance de la clinique / PaddleOCR — 装饰前缀幻影

- **现象**：页码救援在 P194 合成 '— X. — La crise des flèvres' 幻影标题。
- **根因**：目录条目带法式装饰前缀 '— X. —'，且 OCR 把 'flèvres' 识成
  'fièvres'（l/i 一字之差）——真实块 'la crise des fièvres' 距离 >2 锚不上。
- **修补**：`_normalize_title` 剥装饰前缀后距离=1，模糊命中，幻影消失。
- **回归**：anchor 13/13、synth=0。**状态**：已修复并验证。

## 病例 006｜Condensed Matter Physics / PaddleOCR — 详目与截断条目

- **现象**：详目页（blob 形态，单页只覆盖一章小节）未被目录页识别；
  4 个小节标题未锚上。
- **根因**：
  1. 目录页识别的印刷页跨度门槛 30 太严——详目单页跨度仅 ~22；
     章首页跨度≈0 才是误判源 → 门槛降至 5（章首页依旧安全）；
  2. 轻量兜底紧凑重试的响应里末尾条目被 LLM 截断（'9.2.1 Kau'），
     前缀规则只覆盖"块是锚点前缀"，不覆盖反向。
- **修补**：跨度门槛 30→5；`_match_anchor` 加"锚点是块的前缀"
  （限锚点 ≥6 字符，防 '1.1' 误配 '1.1.2'）。
- **回归**：未锚 4 条全部锚上（168/172 → 172/172 待终验）。
- **已知残留**（黄牌，内容无损）：运行头=章名的书会有跨页重复标题与
  空章（缩写去重只管同页）；'CHAPITRE VIII' 多页重复章名同类。
- **状态**：已修复，终验中。

## 病例 007｜伊豆の踊子（竖排日语）/ PaddleOCR — 能力边界

- **现象**：竖排全书。体检仅黄牌：metadata 完整（川端康成/偕成社/ja），
  34/34 标题锚定，5 个 'image' 空章（插页被投成标题）。
- **结论**：PaddleOCR-VL 对竖排日语的支持超出预期，正文可转；
  'image' 空章与假名连浊误差属引擎层边界，结构层不硬修。
- **状态**：记录在案，不接。

## 病例 008｜刘擎 + 全语料 / 结构层级深化（几何证据 + 下沉约束）

- **背景**：用户指出两类"能用但不好用"——CMP 图注被误判为标题造成层级紊乱；
  刘擎篇内无编号小标题（'思想内在于现实'）吸附到讲次同级。
- **机制修复**（证据优先级：锚点 > 几何 > LLM 首票）：
  1. **图注/表注位置过滤**（`_calibrate_levels`）：与图块 x 重叠、垂直紧贴
     （图注在图下/表注在表上 ≤3% 页高）、字号不明显大于正文的标题候选
     降回正文；锚得上的绝不动。
  2. **无编号无锚标题下沉**（`_sink_unanchored_plain`）：无编号标题若真是
     编/章级目录里一定有它，锚不上就必须严格深于所属锚定章。
- **连锁暴露的四个纠缠问题**：
  1. 斜杠页码（'xxx / 060'）未剥 → 目录页识别失效、目录整份混进树
     （24 个空章）→ `_TRAIL_PAGE_RE` 统一剥点线/空格/斜杠/破折号；
  2. 系列守卫：'答学友问1..12' 全部模糊命中父锚点 '答学友问' 逃过下沉
     → 块=锚点+数字/字母后缀时禁止模糊命中；
  3. 下沉必须在**页码救援之后**（系列块依赖救援先锚定首项）；
  4. 模糊上限不对称：LLM 笔误让条目比正文长（'PRÉSPACE' vs 'PRÉFACE'）
     → 上限按两者较长者定（<8 容 1，否则容 2）。
- **QC 同步**：page_fuzzy 位置晋升视为满足（系列块的合法锚定方式）。
- **回归**：刘擎空章 24→1、55/55 锚定、答学友问系列正确嵌套；
  单元测试 32/32。
- **状态**：已修复并验证。25 45  23

## 病例 009｜全语料 / 目录页识别升级 + 运行头收敛 + 孤儿编号

- **目录页识别第三判据**（用户提议的"页码特征"落地）：点线引导行
  （'xxx …… 60'、'xxx ..... 153'）几乎只出现在目录/索引页，≥3 行且
  页码跨度 >5 即判目录页——与引擎和条目文本都无关，是最本质的判据。
  罗马数字页码在 `_repair_toc_pages` 已处理（置空不参与偏移）。
- **运行头收敛**：同一标题文本在更早页面已出现、本块位于页首（y2≤8%）
  → 页眉重复降回正文（锚点视为已被首次出现消费）。CMP 跨页重复标题
  的主要来源。
- **孤儿编号先救后罚**（`_fix_orphan_series`）：某编号家族全书无 '1'
  且系列 ≥3 起跳 → 几乎必是列表项误判（'4.' 孤挂层级顶）；先在附近
  ±3 页找 '1' 晋升救回，找不到才把整个系列降回正文。2 起跳保守不罚。
- **运行头规则的一个教训**：初版"锚定块不动"使规则完全失效（运行头
  与章名同文，也能锚上）——锚点必须视为被首次出现消费。
- **回归**：单元测试 35/35；全语料终验见当轮汇报。
- **状态**：已修复并验证。

### 病例 009 终验结果（2026-08-03）

- 必须保卫社会：🟢 全绿；刘擎 55/55（空章 1）；民法总论 165/165；
  伊豆 26/26；Naissance 13/13。
- CMP 重复标题 31→0（运行头收敛生效），但体检新红 4 条未锚——排查结论
  **非本轮回归**：'10 Crystal dynamics' 等 2 条在 content_list 中根本不存在
  （PaddleOCR 漏识别章头，正文内容完好；稠密章首页按设计不合成标题）；
  '13 Electrons in the periodic potential' 同；'A.6 Elements of statistical
  mechanics' 是印刷目录与正文标题的真实措辞差异（目录多 'Elements of'，
  编辑距离 9 超出模糊上限）。三条均属**引擎层边界**，结构层不接。
  本轮 toc_entries 191 条（LLM 抽取波动，上轮 172 条不含这 4 条）。

## 已知边界（更新）

- 章头被 OCR 整块漏识别且首页稠密：内容完好但标题不进目录
  （稠密页不合成是有意取舍——插错位置比缺标题更糟）。
- 印刷目录与正文标题措辞差异大（'Elements of statistical mechanics' vs
  'Statistical mechanics'）：超出模糊匹配上限，需更松的语义匹配，暂不接。
- 完整几何判别（垂直留白/对齐偏离/字号聚类定层级）尚未实现；
  已落地的是图注位置过滤与页首运行头收敛两个几何点。

## 病例 010｜全语料 / 字号阶梯（pdf-craft 方案的几何判别）

- **背景**：完整几何判别的落地。调研 pdf-craft（AGPL）后确认其核心武器
  是 `split_by_cv` 字号聚类——它不读 PDF 文本层（全书光栅化），"字号"
  就是 bbox 高度，与我们 bbox-only 输入同构。居中/留白/对齐它一律没用，
  证明那些不是必需品。**按算法思想重写，未搬代码**。
- **实现**（stage2_common.py）：
  - `_split_by_cv`：变异系数阈值 + 最大间隔二分，把标题块高度（bbox
    高，0..1，标题通常单行一块无需多行聚合）聚成字高档位（rank 0 最大）；
  - `_height_ladder_map`：用**锚定标题的真实层级**标定每个档位 →
    rank→level 映射（无锚定的档位向更浅的借一级）；
  - 接入 `_sink_unanchored_plain`：无编号无锚标题在下沉硬约束
    （不得浅于所属锚定章+1）之上，按字高档位**只许加深、不许上浮**——
    字大的小标题停在本章下一级，字小的继续沉。max_cv=0.1（宁细勿粗，
    误分只会在保守方向）。
- **回归**：单元测试 37/37；全语料终验见当轮汇报。
- **状态**：已实现并验证。

### 几何判别最终清单（三轮沉淀）

| 特征 | 用途 | 状态 |
|---|---|---|
| bbox 位置邻接（图下/表上） | 图注/表注过滤 | ✅ 病例 008 |
| 页首位置 + 前文同名 | 运行头收敛 | ✅ 病例 009 |
| bbox 高度聚类（split_by_cv） | 无锚标题层级差异化 | ✅ 病例 010 |
| 垂直留白/对齐偏离 | 评估后放弃（pdf-craft 也不用） | ❌ 不接 |

## 病例 011｜全局一致性定级（LLM 收口）+ 运行头阈值修正

- **全局一致性定级**（`_global_level_pass`，stage2_common，开关
  `GLOBAL_LEVEL_PASS`）：确定性规则把候选标题列表洗干净后，把全书
  标题表（ID/页/形状/锚定/文本）交给 LLM 一次定级，替代分块局部投票
  的漂移。锚定锁死、无编号标题受下沉底线钳制、层级钳 1..8、失败
  自动保持现有层级（安全降级）。
- **A/B 验证**：刘擎 0 调整（LLM 完全同意确定性路径——最强佐证）、
  CMP 30 调整（锚定 168/168 不变）、民法总论 105 调整（空章 6→13 后
  回落，见下）。
- **运行头阈值修正**：民法总论出现全章节重复，根因是页眉 y2=0.084
  恰好超过 0.08 阈值（本轮 LLM 投票波动使更多页眉被投成标题，暴露了
  阈值盲区）→ 放宽到 0.10，15 章零重复恢复基准。教训：**几何阈值
  必须留足 OCR 抖动余量，且要在多本书上标定**。
- **回归**：单元测试 39/39。
- **状态**：已实现并验证。

## 病例 012｜发版回归（高等数学/Born a Crime/城市与国家财富）— 匹配层收尾

- **现象**：发版回归 3 本全管线，4 条目录条目未锚上。
- **根因与修补**（全部是标题键归一化缺口，`_normalize_title`）：
  1. 公式节标题：目录写 `$f(x)=..$型`，正文是 equation 块
     `$$ 一、f(x)=.. 型 $$` → 剥 `$` 定界符对齐；
  2. LaTeX 排版命令：正文 `\left[ \right]`、目录裸括号 → 剥 `\left/\right`
     （残余 1↔i 一字 OCR 误差由模糊匹配兜住）；
  3. 弯直引号：正文大写直撇号、目录弯撇号（Born a Crime ch14 长标题）
     → 弯引号统一为直引；
  4. 超短尾部：章名碎块 'RUN'（3 字母）对 'Chapter 1: Run' →
     尾部匹配 len≥4 放宽到 ≥3。
- **边界（不接）**：Born a Crime 'Dedication' 正文无标题块（引擎漏识，
  内容完好）；高等数学/Born a Crime 各剩 1 条未锚属此类引擎边界。
- **回归**：单元测试 40/40；高等数学 140/140、Born a Crime 21/22
  （'Chapter 1: Run' 锚上）、城市与国家财富 16/16。
- **状态**：已修复并验证。


## 病例 016｜高等数学 / stage3 — 公式不居中复燃：双 display 属性 + 正则跨段吞并

- **现象**：8/15 修复后用户跑回归仍报"公式不居中、标题 heading level 不对
  （TOC 是对的）"。审计新 EPUB：2726 处 block 看似正常，但 257 处独占段落的
  显示公式仍 inline 贴左；且章标题（h2.chapter-title）与节标题（h2）同级，
  节标题渲染成居中大字与章视觉平级。
- **根因链（四条独立缺陷，层层掩盖）**：
  1. **双 display 属性**（`_latex_to_mathml`）：latex2mathml 的 convert()
     自带 `display="inline"`（标签尾部），我们再插一份 `alttext+display`
     → `<math alttext display="inline" xmlns display="inline">`。ebooklib
     序列化去重后 inline 胜出——promote 替换第一个属性后仍被第二个抵消，
     升格全部落空（$$ 定界公式的 block 同病）；
  2. **正则跨段吞并**（`_P_LONE_MATH_RE`）：math 部分 `.*?</math>` 懒惰匹配
     允许跨 `</p>`——前段 math 的 post 超长匹配失败时回溯扩展到**后段的**
     `</math>`，形成跨段大匹配；repl 按前段 latex 判定不合格即整体原样
     返回，**后段（如 '(1) f(x)=\left\{...' 例题）永远失去单独匹配机会**。
     此 bug 单段调用永不暴露（单测全绿、探针全升、整文却漏），且反向造成
     误升（大匹配判定通过时连带升格前段的行内引用公式）；
  3. **pre 过严**：`_PUNCT_NUM_RE` 剥空才放行——"解/证/双曲正弦/例1设"等
     短叙述前缀的整段显示公式 74 处贴左（附录习题答案重灾区）；
  4. **标题层级映射**：popo 路径 `h{min(level,6)}` 直用结构层级，节与章
     撞 h2（章标题固定 h2）。
- **修补**（stage3_epub.py）：
  - `_latex_to_mathml`：替换 latex2mathml 自带 display 的**值**，不再另插；
  - `_P_LONE_MATH_RE`：math 部分改 tempered token `(?:(?!</p>).)*?` 禁跨段，
    `replace(..., 1)` 改全量替换（防御双属性残留）；
  - pre 放宽：`[^<$]{0,12}` + 剥标点数字编号后 ≤4 字放行（post 保持严格，
    行文行内引用一律被 post 挡住）；`_PUNCT_NUM_RE` 补圈号 ①-⑳ ㈠-㈩；
  - 标题层级：章内标题按相对章深度偏移（节 → h3、小节 → h4，两条渲染
    路径同规）；CSS h3 改居中（贴合原书节标题居中排版）。
- **回归**：新增 tests/test_stage3_promote.py 12 例（含双 display、跨段吞并
  场景——后者复现整文/单段分歧）；结构单测 40/40；高数重跑 block 2726→
  3223（误升消退后净升 497）、独段 inline 257→156（残余=短答案行不该升）、
  '(1) f(x)' 段升 block、章 h2/节 h3 层级正确、QC formula_artifacts 0。
- **边界（不接）**：multi_math 13 处——同一公式被引擎拆成两块（block 主体
  已居中，"+C" 尾巴 inline 残留），合并 MathML 过于脆弱，记引擎层边界。
- **状态**：已修复并验证。

### 病例 016 补记（同日二轮）——第五连环：CSS 破坏 UA 的 block math 布局

- **现象**：上述修复全部落地、EPUB 文件验证无误后，用户在 SageRead 实例里
  看到的公式**仍然全部贴左**（截图实证）。
- **排查**（CDP 穿透 foliate 的 closed shadow root 实测 computed style）：
  block 公式的 `text-align: center` 已生效，但**视觉贴左**——因为
  DEFAULT_CSS 写了 `math[display="block"] { display: block; }`，把 UA
  样式表的 `display: block math`（MathML Core 的块级数学布局，内容自动
  水平居中）覆盖成普通块盒，数学内容 shrink-to-fit 贴左；text-align 管
  不到数学布局内部。A/B 实证：把 display 恢复 `block math` 后整页公式
  即刻居中。
- **修补**：
  - 转换侧（stage3_epub.py DEFAULT_CSS）：删除 `display: block` 声明，
    保留 text-align:center 作冗余保险——新产物不再破坏 UA 布局；
  - 阅读侧（SageRead `utils/style.ts` 注入样式）：显式
    `math[display="block"] { display: block math; text-align: center; }`
    ——**存量旧产物无需重转**，注入样式统一兜底（SageRead commit 同步）。
- **教训**：EPUB 文件级验证（解包看 HTML/CSS）与渲染级验证（阅读器实测）
  必须都过——本案文件完全正确、渲染却是坏的；"315/315 居中"的验证当时
  只抽查了 display 属性，没看最终像素。
- **回归**：实例内打开未重转的 v1.3.2 版高数（旧 CSS），注入样式兜底后
  习题区行列式/分式/编号公式全部居中，节标题层级正确。
- **状态**：已修复并验证（exe/zip 重打，Release v1.3.2 资产已更新）。


## 病例 015｜高等数学 / MinerU—stage3 — 显示公式被降级 inline 贴左

- **现象**：8/15 干净重跑后用户仍报"块级公式不居中"（对照外部 z-lib 图片版
  居中）。DOM 实测 display=block 的公式全部精确居中——不居中的根本不是
  它们：审计发现 **840 处显示型公式（例题 y=frac…;、定义域映射、推导链）
  被标 display="inline"**，独占段落却按行内排，吃 2em 首行缩进贴左、行内
  字号。
- **根因链**：MinerU 把显示公式以单 \$…\$ 定界输出；_mathmlify 的行内分支
  照单全收转 display="inline"。（8/4 paddleocr 脏解析事件修复后，同一本书
  剩余的"不居中"观感即源于此——与阅读器无关。）
- **修补**（stage3_epub.py）：`promote_lone_display_math` 段落级后处理——
  整段唯一数学区 + LaTeX 含显示结构命令（frac/left/sum/…）且长于 25 字符
  + 前后仅标点/编号 → 升 display="block"；叙述前缀（"双曲正弦"/"例 1 设"/
  "，即…"）的行内引用不动。四个内容发射点（正文/前置/后置/ch_html）接线。
- **回归**：高等数学重跑，block 2008→2726（升格 718 处），剩余 183 处
  独段 inline 均带叙述前缀属正确行内；应用内实测第一章 315 个可见块级
  公式 315 居中 0 偏心；升格判定单测 6 例全绿。
- **状态**：已修复并验证（exe 已重打同步双实例 binaries）。

## 病例 013｜QFT 两本书 / 打包 — 全书公式退化为 LaTeX 源码

- **现象**：A Modern Introduction to QFT / QFT and the Standard Model
  转出的 EPUB 全书公式都是 `<code class="latex">` 裸 LaTeX 源码（阅读器
  原样显示源码）；同期高等数学（外部 EPUB，前缀式 MathML）渲染正常，
  排除阅读器侧嫌疑。
- **根因链**：latex2mathml 的符号表 `unimathsymbols.txt` 是包内数据文件，
  `symbols_parser` 运行时 open 读取；`books_converter_cli.spec` 的
  hiddenimports 只收模块不收数据文件 → frozen exe 里符号表缺失 →
  每条公式转 MathML 都 FileNotFoundError，被 `_latex_to_mathml` 的
  `except Exception` 吞成 None → `_mathmlify` 全量走 `<code>` 兜底。
  无公式书不触发，此前未暴露。
- **修补**（books_converter_cli.spec）：`datas=collect_data_files('latex2mathml')`
  （与 papers_converter_cli.spec 收 pypinyin 数据同款方案）。
- **回归**：archive_viewer 确认新 exe 含 unimathsymbols.txt；旧 exe 从
  staging 重跑复现（chapter_004: 0 MathML/126 code），新 exe 同 staging
  重跑（全书 16609 MathML/1 兜底）；两本坏书已从 staging 重跑 stage3
  并原位替换 book.epub，应用内 foliate 实测 1108 math/1044 渲染/0 兜底。
- **状态**：已修复并验证（exe 已同步 SageRead 双实例 binaries）。

## 病例 014｜QFT 两本书 / stage3 — 表格·表注·图注·标题里的公式漏转

- **现象**：正文段落公式已渲染（病例 013 修复后），但表格单元格、表注/
  图注、章节标题里的公式仍是裸 `$…$` 源码（如 h4 "26.3 $e^{+}e^{-}
  \rightarrow$ hadrons"、td "$\left(\frac{1}{2},0\right)$"）。
- **根因链**：`_mathmlify` 只挂在正文段落渲染路径（_render_popo_body 的
  seg 处理）；标题（`<hN id>`/chapter-title/part-title 四处发射点）、图注/
  表注（caption_map/small/strong）、表体（MinerU HTML 原样透传）、列表项
  均未过公式转换。旧 `_render_block_to_html` 路径同病。
- **修补**（stage3_epub.py）：
  - 上述全部发射点补 `_mathmlify`（alt 属性除外——属性值不能放 MathML）；
  - equation 块兼容 latex/text 字段形态：纯 LaTeX 也尝试转 MathML，
    失败才退 `<code class="latex">`；
  - DEFAULT_CSS 表格改 `width: fit-content; max-width: 100%;
    margin: 1em auto`（窄表按自然宽度居中，宽表占满列宽——旧版
    width:100% 把所有表拉满整行）。
- **补丁（同日二轮）**：前置/后置物质走旧路径 `_render_block_to_html`——首轮批量
  补丁脚本因末对断言失败在写盘前退出，该路径的图注/表注/表体补丁未落盘
  （高等数学回归实测附录图注裸 $y=rctan x$）；Edit 补齐后高等数学
  11212 MathML、Standard Model 47/16/25 无回归。GUI spec 同步补
  latex2mathml hiddenimport+数据文件（GUI 版同病）。
- **回归**：两本 QFT 书从 staging 重跑（--skip-mineru --skip-deepseek），
  EPUB 内 td math 47/41、注 16/31、标题 25/5，裸 $ 清零；应用内 foliate
  实测单元格/注/标题 MathML 渲染、表格与 block 公式均居中。
- **状态**：已修复并验证（exe 已重打同步双实例 binaries）。

## 病例 017｜Calculus Made Easy（Gutenberg 公版书）/ stage2 — 无目录书 LLM 编造假目录，层级毒化

- **现象**：born-digital 公版书无印刷目录页，轻量元数据 pass 的 LLM
  不返回空 toc_entries，而是拿 prompt 附带的【全书标题列表】编造一份
  假目录（page 直接抄标题块的扫描页码）。假条目经锚点以最高优先级锁死
  错误层级，形状栈/字号阶梯全被跳过，文档树结构散架。
- **根因链**：LLM 面对"提取目录"指令不会空手而归——采样页里没有目录页，
  就拿现成的标题列表拼一份；且 page 抄扫描页（真目录应给印刷页，与扫描页
  通常有非零偏移），形成确定性的伪造指纹。
- **修补**：
  - stage2_common.py `finish_structure` 伪造目录双判定硬兜底：
    判定一（主）两个目录页识别器均未命中 → 判定无印刷目录，丢弃 LLM
    toc_entries；判定二（双保险）`_forged_toc_fingerprint`——≥5 条可比对
    且 ≥80% 条目页码与标题块扫描页完全相等 → 丢弃。丢弃后回退
    形状栈+编号先验路径；
  - `_LIGHT_PROMPT` / `_LIGHT_TOC_PROMPT` 软约束：无目录页必须输出 []，
    严禁编造（软约束不足以依赖，故需硬兜底）；
  - `setdefault` → `or` 防御：LLM 把字段输出成 null 时 setdefault 挡不住
    （None 不是缺失键）；
  - pipeline.py `_read_pdf_outline`：fitz get_toc 读取 PDF 书签
    （born-digital PDF 的免费结构真值，1 起物理页码与扫描页同 regime），
    经 stage2_hybrid 透传 `pdf_toc`，非空时取代 LLM toc_entries 且不参与
    伪造判定；扫描本无书签 → 返回 []，原流程不变；
  - qc_book.py 连带：无目录书不再当硬错误，降为黄牌提示。
- **回归**：tests/test_stage2_toc.py 新增伪造指纹用例，全套 41/41 +
  stage3 12/12 绿；伪造条目回放走丢弃路径实测通过；Calculus Made Easy
  （Gutenberg #33283）60 页重转目录两级正确、477 MathML 居中。
- **状态**：已修复并验证（源码路径；exe 重打与 SageRead 同步随下次发版进行）。

## 病例 018｜必须保卫社会 / PaddleOCR — 跨页段落切断未合并

- **现象**：EPUB 中一个段落被按页切成多个 `<p>`：上一页段落以文字或逗号结尾
  （无句末标点），下一页开头小写字母接续句中。SageRead 书籍对照翻译侧实测
  暴露：章首目录式短行五行本是一句，模型翻译时把碎片合并重分段导致译文错位
  （SageRead 侧已另行加固批响应逐条校验，见 docs/book-translation-plan.md）。
- **根因链**（2026-08-29 调研，未修）：Stage1 按页出块（段落边界=页内视觉块
  边界）→ 跨页合并唯一判定源是 stage2_hybrid LLM 标注 `contd`
  （_SYS_CONTD 无"下段小写起首"线索、解析失败静默丢）→ `filter_contd`
  （popo/inference.py:239-240）遇 title/equation 块 break，页眉挡住候选对
  → stage3_epub.py:1051 合并要求 open_para 仍开着，页首 title/image/table/
  孤儿 caption 均会重置 open_para，contd 标对了也静默不并 → 正则兜底
  `_merge_broken_paragraphs`（stage3_epub.py:233-259）只挂在旧引擎
  `_render_chapter_html` 路径，生产 popo/hybrid 路径完全不经过。
- **修补点**（方案已定，择期实施）：
  1. 首选：把 Papers_Converter 的规则合并（content_processor.py
     `_merge_paragraph_fragments`：前块无终止标点 + 后块小写/开括号起首或
     前块逗号/虚词结尾 → 并；跨页与隔图表情景齐备）移植为 popo 路径兜底，
     挂在 stage3_epub.py `_render_popo_body` contd 分支之后规则回捞；
  2. `filter_contd` 不在页首 title 块处 break（至少跨过运行头）；
     `_SYS_CONTD` 补小写续接线索；
  3. qc_book.py 加段落级检查（页末无终止标点+次页首小写未合并对计数）。
- **回归**：待实施时补——规则合并单测（对照 Papers 侧信号集）+ 本书
  chapter_001 章首五行合为一段的回放用例。
- **实施记录**（2026-08-30，修补点 1 落地；2/3 未做，仍挂账）：
  - `_BROKEN_P`/`_merge_if_broken` 废弃，`_merge_broken_paragraphs` 重写为
    扫描制（`_P_TAG` 段内允许任意内联标记——旧 `[^<]` 形态下含行内公式/
    sup/em 的段完全不参与合并，高数产物 10252 个 `<math>` 段全被跳过）；
    带 class 的段（no_indent 图注/footnote）是硬边界，不参与也不被跨过。
  - 判定重构为信号制 `_should_merge`：合并 =（p1 非句末标点收尾 OR p2
    小写续行 OR p2 极短碎片）AND NOT 公式例外（p1/p2 任一为零叙述字
    孤公式段——高数实测 p2 孤公式 1953 处、p1 孤公式 637 处，不加闸
    即大规模跨公式误并）AND NOT 既有三护栏（脚注尾/编号短段/疑似标题，
    疑似标题双向）AND NOT 短段碎片闸（p1 <10 可见字且无标点收尾）。
    `_SENTENCE_END` 补 ASCII `.` 与全角 `：；`（旧漏 `.` 致英文句号收尾
    段落被判"未完结"，模拟实测 40 处误并）。
  - popo 生产路径兜底：`_render_popo_body` contd 分支后挂 `_rule_merge_ok`
    ——跨页用完整信号体系；同页仅小写续行强信号（同页相邻块多为有意分段，
    版权页/目录行/页脚注释行实测）；链长上限 `_MERGE_CHAIN_MAX=6`。
  - 拼接 `_join_inners` 口径同 `_dehyphen_join`：断词去连字符、英-英补
    空格、中文直拼；前页/分隔页引言（前言散文）经 `_render_pages_html`
    合并，后页传 `merge=False`（索引/习题答案/积分表"无标点短行成排"是
    误并重灾区——必须保卫社会索引 291 段被并掉 136、高数答案区条目互粘，
    实测后切除）。
- **回归**：tests/test_stage3_merge.py 新增 25 例（合并/拼接/公式例外/
  护栏/链闸），全套 25/25 + promote 12/12 + toc 41/41 绿。
  真前基线对拍（同源码 stash 来回）：必须保卫社会 `<p>` 1330→1063
  （-267=正文 256+前页 11），高数 8006→7977（-29=正文 26+前页 3），
  两书 block math 3180→3180/0→0 不变、后页与索引零改动。
  合并点随机抽 20 人工读：18 完全正确，2 处判定正确但拼接残留 OCR
  无连字符断词空格（"knowledge edge"/"app paratus"，PaddleOCR 丢连字符，
  判定层无法还原）。未并的"无标点收尾"点抽 10 全属例外（孤公式 4、
  同页页脚注释行 4、图注/编号 2）。
- **已知残留**：① 无连字符断词（OCR 丢 `-`）合并后留空格；② 同页中文
  碎行不并（无小写信号，保守）；③ 诗歌/信件等无标点成排体裁若 p1 ≥10
  字且非标题形状仍可能误并（链长 6 兜底）；④ 修补点 2（filter_contd
  跨页首 title）与 3（qc 段落级检查）未做。
- **状态**：已修复并验证（2026-08-30；与 SageRead 翻译侧各自独立生效）。

### 追记（2026-08-31）｜高数 TOC 稀碎疑案——合并改动洗清，真凶是病例017 的 PDF 书签先验

- **现象**：用户用最新代码重转《高等数学》（MinerU+hybrid），EPUB 导航
  目录从 72 条（章/节两级）碎成 191 条扁平垃圾条目（"一、映射／1"
  "习题1-2／26" 等印刷目录页行带页码尾巴），正文标题也带"／页码"。
- **洗清合并**：同一份 stage2 产物（structure.json + popo_blocks.json）
  灌进新旧两版 stage3_epub.py 对拍，nav TOC 逐字节相同（各 191 条）——
  本病例的合并改动不背锅；合并本来就把 h 标签当中间断链硬边界
  （test_non_adjacent_not_merged），本轮另补 test_heading_tag_not_swallowed
  锁死。
- **根因链**：该 PDF 自带第三方自制书签，形态为"标题／页码"（全角／+
  印刷页码）且 level 全 1 → 病例017（463572a）引入的 `_read_pdf_outline`
  把 PDF 书签当"确定性真值"**无条件取代** LLM toc_entries，伪造目录硬
  兜底又被 `not pdf_toc` 守卫跳过 → `_TRAIL_PAGE_RE` 不含全角／剥不掉
  页码尾巴 → 锚点富化 `b["content"]=m[2]` 把脏书签文本写进正文标题块
  → `_spine_from_toc` 见全平层级把 174 个书签行全切成章。旧版（08-17）
  转换早于 463572a，LLM 从印刷目录页提取的条目干净带层级，故 TOC 正常。
- **修复**：stage2_common 新增 `_sanitize_pdf_toc`（≥80% 条目带"／页码"
  尾巴即整体拒收，回退 LLM 目录提取；零散尾巴逐条剥除），挂在
  finish_structure 采用 pdf_toc 之前；`_TRAIL_PAGE_RE` 与 stage3
  `_build_toc_lookup` 的展示清洗同步补全角／。`not pdf_toc` 守卫保留
  （合法 PDF 书签的 page 本就是物理页，过指纹判定必误伤）。
- **回归**：tests 27/27（merge，+2）+ 44/44（toc，+3）+ 12/12（promote）
  绿；真实脏书签（198 条，即事故 structure.json 的 toc_entries 真身）
  注入重跑 stage2+stage3：书签被拒收（日志"193/198 条带页码尾巴"），
  LLM 目录 144 条层级 1/2/3 干净，nav 72 条与旧版逐条一致（仅 4 条前页/
  附录标签措辞差异，LLM 固有波动），正文 h2/h3/h4/h5 层级正常、全书无
  "／页码"残留；合并函数零改动（git diff 仅触及 _build_toc_lookup 一行
  正则与 stage2），必须保卫社会 267 处合并无回吐机制。

## 病例 019｜Feeling Great / PaddleOCR — 目录采样截断 + 退化锚点毒化全书层级

- **现象**：544 页英文书转换成品目录稀碎——nav ~108 条混入 '1. _____'
  （填空行）/'总计'/'我说：'/'钦定四庫全書'（PaddleOCR 幻读块）等垃圾 L1 章；
  真第 11–19 章从目录消失；同章出现'编号版+无编号版'双条目；fnref_* 脚注
  回链混进目录。QC 却报 anchor_hit 25/25 全绿。
- **根因链**（六个独立缺陷叠加，均为 stage2/stage3 自身逻辑，与 OCR 无关——
  实测 PaddleOCR 章首块 text_level=1 与两页印刷目录识别均完好）：
  1. `_PAGE_CHARS=800` 截断：两页印刷目录 1263/953 字符被腰斩 → toc_entries
     缺 11–19 章与 Section II，并产生退化条目 'VI.'（无文字无页码）；
  2. `_match_anchor` 模糊兜底 off-by-one：`best_dist` 起始 3，而
     `_edit_distance_le` 超限返回 limit+1（短锚点=2）仍被接受 → 所有 4–7
     字符短块（total/1._____/•mania/isaid:/欽定四庫全書）全部模糊命中 'vi.'；
  3. 锚点救援无视觉证据闸门：纯文本块命中即晋升并 `_anchored` 锁死，
     124 处救援混入全部垃圾；垃圾 L1 再污染 `_sink_unanchored_plain`/
     全局定级的"最近锚定块"地板 → 真 12 章被压到 L3 掉出 nav，
     13 章靠前一个垃圾锚洗地板反而幸存（层级扭曲具有系统性）；
  4. `extract_label2` 接受合同外 level=0 → 第 18 章成"是标题但所有
     level>0 过滤都看不见"的僵尸块，被 stage3 当正文并入上一章；
  5. `_spine_from_toc` 只认 part/chapter/第X章词形，英文 'I. …'/'1. …'
     纯数字目录全失配 → spine 回退启发式=最小层级 1 → 垃圾 L1 全部开章；
  6. 跨页近似重复零去重（'4 Karen's' vs '4. Karen's' 标点之差）+ subs
     分支无条件 append + ebooklib `epub3_pages` 默认把 noteref 回链收进
     page-list。
  7. QC 虚绿的机制：`_light_metadata_pass` 只检查"toc 里的条目是否锚上"，
     缺失章不在 toc 里就永远不可见；且复用同一个有 off-by-one 的
     `_match_anchor` 批自己的卷子。
- **修补**：
  - stage2_common：`_PAGE_CHARS` 800→4000；`_build_anchors` 拒收有效字符
    <3 且无 CJK 的退化键；`_match_anchor` 模糊候选必须 d≤limit（超限即弃）；
    `_SHAPE_PATTERNS` 新增 num_bar（'12 | Title' 竖线编号，否则按 plain
    被下沉机制误压）；`_calibrate_levels` 救援加**位置闸门**——已锚定标题
    估计印刷页→扫描页偏移，纯文本块须落在预测 ±8 页内（杀 CliffsNotes
    精华章里逐条命中锚点的章节摘要表交叉引用）；引擎已标标题的块豁免闸门
    （前置页罗马页码/附录另起页码 regime 下全局偏移本不成立——
    'Acknowledgments' ix、刘擎'补充讲解' 289→371 两道误杀实测追回）。
  - popo/inference：`extract_label2` 拒收 level=0（块保持推理前状态，
    交锚点救援兜底）。
  - stage3_epub：`_PARTITION_HINT` 补罗马数字分区（'I. …'/'Section IV'）、
    `_CHAPTER_HINT` 补纯数字编号章（'12. …'）；`_similar` 判重去标点/
    大小写（跨页近似重复合并）；subs 分支补相邻判重；`write_epub` 关
    `epub3_pages`（管线本就不产 pagebreak 锚点）。
  - qc_book：新增"孤儿章节标题"反向校验——正文章节编号形状的标题块无
    目录条目对应即报（显式'第X章/Chapter'红、纯数字黄），专杀"锚定全绿
    但成品缺章"的盲区。
- **回归**：tests/test_structure_rescue.py 新增 24 例（截断/退化锚/模糊
  off-by-one 正反例/level=0/spine 词形/num_bar/位置闸门与豁免），
  既有套件 toc 44/44、merge OK、promote OK 全绿。
  真书验证（--skip-mineru 复用缓存）：Feeling Great 目录条目 29→43 全量、
  partition=1/spine=2 正确识别、锚定 38/38、nav 主干 33 章+6 分区有序完整、
  垃圾条目清零、fnref 清零；刘擎西方现代思想讲义既有红牌'答学友问未锚上'
  转为 55/55 全锚定；伊豆の踊子（无目录页书）新旧 nav 等价无回归。
- **残留**（引擎已标标题块不参与位置闸门，属视觉证据优先的既定取舍）：
  书末索引/推荐页里被 VLM 标成标题的分区名（'III. …'/'V. …'）与正文
  '26. Let's Be Specific' 引用框，共约 6/217 条 nav 错位/重复。
- **状态**：已修复并验证（2026-09-03）。SageRead sidecar exe 需择期重打
  （binaries/books_converter-x86_64-pc-windows-msvc.exe 仍为旧码）。

## 病例 020｜Feeling Great / stage4 — 批响应缺号静默收编 → 整批译文错位并经续翻缓存扩散

- **现象**：病例 019 结构修复后的成品的章题译文错位——'11 | The Great
  Escape' 章题显示为 '2. ___'、'10 | …' 块译文为 '1. 全或无思维。…'
  （别块的译文）；整章从 nav 消失（译文垃圾化后被相似判重吞并）。
- **根因链**：`_translate_batch` 按序号 1..N 静默映射批响应，模型合并
  短碎片/跳号时响应条数 < 批条数，其后所有条目映射整体后移错位；
  错位译文写入 translations.json 断点缓存，续翻/重跑无条件复用 →
  结构修复后的二跑仍继承毒化译文（SageRead 侧 018 已加固同款校验，
  本书侧漏网）。
- **修补**（stage4_translate.py `_translate_batch`）：只接受 1..N 全覆盖
  且非空的批响应；缺号/非字典即抛错进既有 重试→拆半 自救链；
  失败方向 = 保留原文，绝不产出可疑映射。
- **回归**：tests/test_stage4_translate.py 7 例（全覆盖对位/坏响应全批
  留原文/顶层跳号拒收+拆半自救/首缺后拆半齐全）。真书验证：删除毒化
  translations.json 全量重译（4566 条），'11 | …大逃亡' 等全部章题
  译文归位，nav 由 206 条（含幻影）收敛到 129 条干净结构。
- **备注**：拆半到单条粒度后，"单条批的紧凑缺号"在原理上不可检测
  （{1: …} 对单条批即是全覆盖）——残余风险仅限单条文本错误，无整批
  错位可能。
- **状态**：已修复并验证（2026-09-03）。

## 病例 021｜Feeling Great / stage2 — 无编号标题层级错乱三连修：子串覆盖率、锚点身份查重、垃圾否决器

- **现象**（019 修复后的残留）：幻影 L1 分区'抑郁'吞没 4–11 章；'具体化'
  （worksheet 框标题）成 L2 章；索引字母字头 'A'/'I'/'V' 上目录；署名行
  '马克·诺布尔博士 著' 成章；同章双目录（'5 梅兰妮'/'梅兰妮'）因译文措辞
  差异（梅兰妮/梅琳达）逃逸显示层查重。用户实测确认：字号聚类在该扫描件
  上无分离度（真章标题 bbox 高/页中位行高比值 0.12–6.11，嫌疑人
  0.44–1.47，完全重叠；同一章两次识别可差 2.4 倍）——几何信号只能维持
  "只许下沉"辅助地位，层级修复必须靠文本/结构机制。
- **根因链与修补**（均在 stage2_common.py）：
  1. `_match_anchor` 子串规则无覆盖率要求：单词块 'Depression'（10 字符）
     子串命中 41 字符分区条目 'I. How to Turn Depression…' → 锁 L1 + 富化
     改写内容，source_id 仍指原块 → 译文查询取回 '抑郁'（幻影分区本体）。
     **修**：子串命中须 len(块) ≥ max(8, 0.4×锚长)。
  2. 前缀规则无最低长度：单字母 'A' 前缀命中 'Acknowledgments'。
     **修**：前缀命中须 len(块) ≥ 3 或含 CJK。
  3. 跨页重复无"身份"判据：**新增 `_dedup_anchored_titles`**——命中同一
     目录条目的多个标题块只留一个。"留谁"用**目录序三明治一致性**（唯一
     命中锚点作骨架，候选须落在骨架相邻锚点的目录序区间内），不依赖印刷
     页码偏移（免疫附录另起页码/罗马页码 regime，刘擎'补充讲解' 289→371
     不受影响）；一致者优先，平级留阅读顺序首个（章题页先于章首重复页）。
     教训：首版用"印刷页+局部偏移最近者"被重复印刷的章题野票带偏
     （把含正文章节开篇的块降格、章节起始错位 2 页），实测后改三明治法。
  4. 无锚 plain 标题无否决器：**新增 `_veto_junk_titles`**——单字母/
     单 CJK 字/署名行（著译主编/by X）/单个英文词的无锚无编号块直接降回
     正文；锚定块豁免。只降格不晋升，失败方向安全。
  5. 下沉地板试验失败回滚：曾试"最近章级锚定"双锚取严地板，破坏
     刘擎'答学友问'系列（父 L1 子 L2 被压成 L3，tests/test_stage2_toc.py
     test_sink_after_rescue_ordering 拦截）——既有"最近锚定+1"语义正确，
     不动。
- **回归**：tests/test_structure_rescue.py 扩至 33 例全绿；既有套件
  toc 44/44、merge OK、promote OK、stage4 7/7 全绿。
  真书（全部结构-only，不翻译）：Feeling Great nav 147 条、六分区 33 章
  有序完整、垃圾条目清零、ch12 章首正文归位；刘擎 QC 全绿（55/55）；
  伊豆の踊子（无目录页书）无变化无回归。
- **残留（可接受）**：'Section II'/'II. …' 分区扉页与锚点双 L1 并存；
  'About the Author' 尾部两条；章首重复标题降格为正文段落会在章首
  h2 后多显示一行同文标题（内容不丢原则的代价）；ch33 技巧 1–4 嵌在
  32 章下（表格跨页边界）；QC 对 _rescue_by_page 的合法合成块仍报
  幻影 RED（该规则保守，本书合成位置正确）。
- **状态**：已修复并验证（2026-09-03，结构-only；翻译择期再跑）。

## 病例 022｜Condensed Matter / PDF 书签先验 — 通用 'Chapter N' 书签名无文本锚定力（挂账待修）

- **现象**：419 页教科书，PDF 自带 31 条书签但条目名为 'Chapter 1'…
  通用词（无真实标题文字）→ 正文标题块是 '1 Crystal structure' 形态，
  文本锚定全灭（anchor_hit 12/31），章/节/小节层级坍缩为平铺 L2；
  页码救援按位置合成出 '9781107017108'（ISBN）幻影标题。
- **根因**：`_sanitize_pdf_toc` 只防'标题／页码'假目录，不识别"通用名"
  书签树的信息量缺失；锚定体系全部建立在文本相似上，对"纯泛名"条目
  无计可施。书签页码是扫描页真值（无印刷/扫描偏移问题）这一免费信号
  闲置未用。
- **修补**（2026-09-05 实施并验证）：
  - `_sanitize_pdf_toc`：纯数字长串条目（ISBN '9781107017108'）拒收。
  - `_normalize_generic_outline_levels`（新）：全平 outline（Part/Chapter
    同层）含泛名条目时按标签类别重建层级（Part→L1、Chapter→L2）——
    否则 `_spine_from_toc` 读到平层，spine 退化为 1，章/节全被压平。
  - `_anchor_generic_outline`（新）：泛名条目按书签页（扫描页真值，无
    印刷/扫描偏移）锁定该页首个未锚定标题块；页内无标题块时晋升首个
    类标题文本块（书签页=章首页强证据，CM 第 2 章章题未被标出照样归位）。
  - stage3 `_render_popo_body` 章级判重只许同 kind 合并：'STRUCTURE'
    分区页与 'Crystal structure' 章仅一词重合，跨 kind 包含判重把四个
    Part 的首章全吞进分区页（既有隐藏 bug，被层级修复后暴露）。
  - stage3 `_body_range`：泛名 outline 条目页码回收正文起点（LLM 前页
    分类波动把 p22 分区页划进 front_matter 的实测波动，toc_source=
    outline 标记防止印刷页 LLM 目录误用）。
  - qc_book：`_pos_anchor` 位置锚定块计入锚定命中。
- **回归**：tests/test_structure_rescue.py 扩至 49 例全绿（泛名识别/
  ISBN 拒收/位置锚定/未标出晋升/层级重建/spine/正文起点回收）；
  既有套件全绿。CM 真跑：anchor_hit 12/31 → 30/30，PART I–IV 分区
  下 18 章正确嵌套、节/小节归位、Summary/Exercises 保留；
  FG/刘擎/Born a Crime/German Ideology 护栏无回归。
- **残留**：CM 第 2 章章题取到 'Introduction'（晋升按页内阅读顺序首个
  文本块，该页布局如此）；'PART I'/'STRUCTURE' 分区扉页与锚点双 L1 并存
  （与 FG 'Section II'/'II.' 同类妆饰级重复）；'Front' 合成幻影 1 个。
- **状态**：已修复并验证（2026-09-05）。

## 病例 021 追记（同日二轮）

- 单词否决器误伤复发型章末小节：'Summary'/'Exercises' 每章复发，
  初版单 token veto 全部降格。**修**：无锚 plain 短标题复发 ≥3 次豁免
  （复发=教科书固定小节的稳定特征）；字母/孤字/署名否决不豁免（索引
  字母字头同样复发）。单元测试 34/34。
- 英文书结构-only 回归（暂存副本全量）：Born a Crime（431 页，参考
  EPUB 对照）Part I–III 与 ch1–18 全对，残差=三个 150+ 字符超长章题
  （ch10/12/14，多行 OCR 拆块超文本匹配上限，既有局限）与 Part I 章
  平铺未嵌套；The German Ideology（1047 页，无目录页无书签）形状栈
  路径产出干净德文学术结构（I. Feuerbach A/B/C、II. Sankt Bruno 1–4、
  III. Sankt Max…）；Condensed Matter 暴露病例 022（既有洞）。

## 病例 023｜QFT（A Modern Introduction）/ MinerU — spine 词形过度匹配压平层级 + 章首 mini-TOC 误伤与运行头顶替

- **现象**（v1.3.5 sidecar 转换产物，用户实测发现）：
  1. 第 5 章与 5.1–5.9 节在 nav 全部平级（旧版层级正确）；
  2. 第 4 章标题标记落在章开启之后两页的运行头上，真正的章首句
     'From the basic principles of quantum mechanics…' 溜进 3.7 习题
     小节末尾（"电影播了十分钟才标开头"）。
- **根因链**（三个独立缺陷）：
  1. `_CHAPTER_HINT` 的纯数字编号词形 `\d{1,3}[.、．)]\s*\S` 不区分单级
     与多级编号：'1.1 Overview'/'5.5.1 …' 这类小节条目被误判为章，
     chap_lv=2 → spine=2 → stage3 把所有 L1/L2 块都开成独立章（压平）。
     **修**：分隔符后加 (?!\d) 负向前瞻，多级编号不再命中（病例 021
     为 Feeling Great '12. …' 引入词形时的过匹配）。
  2. 章首 mini-TOC 页（本书每章开头印有带页码的小目录）与全局目录共享
     "≥3 条目行+数字块"形态，被 `_repair_toc_pages`/
     `_detect_toc_pages_by_entries` 一并标为目录页 → 真章题随降格消失
     （实测 ch3/4/5 的章首页 58/98/195 全中）。**修**：目录页降格只作用于
     书首 ≤25 页（全局目录永在前页；章首 mini-TOC 必在深页）。
  3. 真章题消失后，锚点救援不设类型闸门，把下一页 suffix 命中的运行头
     （header 噪声块）晋升为章标题并锚定——标题标记整体后移一页。
     **修**：救援跳过 header/footer/page_number/aside_text/discarded
     噪声类型（真章题获救后由 2 的修复保证，运行头再无机可乘）。
- **回归**：tests/test_structure_rescue.py 扩至 51 例全绿（多级编号词形/
  运行头不晋升）；既有套件全绿。QFT 真跑（mineru 缓存）：5 章下 5.1–5.9
  正确嵌套、ch4 标题归位且章首句回本、anchor_hit 133/133；
  FG 38/38、刘擎全绿、CM 30/30 护栏无回归。
- **残留**：章首 mini-TOC 行被锚定为节标题时带页码尾巴
  （'4.1 Scalar fields 83' 标签不美观，内容归位正确）；空章黄灯若干
  （mini-TOC 行空壳章）。
- **状态**：已修复并验证（2026-09-05，sidecar v1.3.6 已部署）。

## 病例 024｜QFT / stage2 锚定 — 'Problem N.M.' 编号前缀差导致习题节锚不上

- **现象**：习题章的节标题（'Problem 3.1. The fine structure of the hydrogen
  atom'）锚不上目录条目（'The fine structure of the hydrogen atom'——印刷
  目录省略 Problem N.M. 前缀），11 条节标题未锚（133/144）；且因 LLM
  提取目录时是否保留前缀而呈现偶发波动（前一轮曾 133/133）。
- **根因**：锚点匹配的 exact/prefix/suffix 规则都不覆盖"块=编号前缀+条目"
  形态；编辑距离因前缀过长超限。编号前缀是 OCR 与目录的系统性差异形态
  （物理/习题类教科书普遍）。
- **修补**（stage2_common.py `_match_anchor`）：新增 `_PROBLEM_PREFIX_RE`
  剥离键——problem/exercise/example/aufgabe/problème/exercice/习题/例题/
  问题/练习/思考 + 数字编号，剥掉后补一轮精确命中；严格限定词表且必须带
  数字编号（'Problems' 不触发），只补精确、不进模糊兜底（防过匹配）。
- **回归**：tests/test_structure_rescue.py 扩至 55 例全绿；既有套件全绿。
  QFT 真跑 142/144（剩 2 条为公式节标题，另一类问题）；FG 38/38、
  刘擎全绿、CM 30/30 护栏无回归。
- **残留**：公式型节标题（'$K^{0}\rightarrow\pi^{-}l^{+}\nu_{l}$' 等）
  锚不上——LaTeX 公式串与目录 OCR 形态差异大，需要公式归一化专题处理。
- **状态**：已修复并验证（2026-09-05，sidecar v1.3.7 已部署）。

## 病例 022 追记（2026-09-05 三轮）：CM 章题漏标/误标与裸章号

- **现象**（用户比对 PDF 实锤）：ch11/12/13 一级标题丢失（'Thermal
  properties' 单独成段无 level）；ch2/ch10 章题被 'Introduction' 顶替；
  锚定成功的章也只有裸文本、章号丢失。
- **根因链**（三层，均在泛名书签位置锚定的候选规则）：
  1. 章题常被引擎标成 header（页顶大字与页眉同位，'Amorphous structure'）
     或投票缺失 level=0（'Electrons: the free electron model'）——旧候选
     只认 title+level>0，全书 1/3 的章题不在候选集；
  2. 阅读顺序兜底取页内首个文本块 → 选中复发型小节头 'Introduction'；
  3. 泛名条目（'Chapter N'）无真实标题文字可富化 → 裸章题无章号。
- **修补**：
  - 候选扩列 title/header/text + **页顶优先**（bbox y1 最小者；章扉页
    不挂前章运行头，页顶即章题）；纯文本块晋升加 ≤45% 页高闸（bbox
    缺失不闸——无位置信息时保留阅读顺序兜底）；
  - 本章小节排除：'Chapter N' 条目拒绝 'N.M' 开头的候选块（防节冒充章）；
  - 记录 `_pos_num`，stage3 显示层补章号（display-only，译文同样前置）。
- **回归**：tests/test_structure_rescue.py 扩至 59 例全绿；既有套件全绿。
  CM 真跑：ch9–14 全部带号归位（'9. Liquid dynamics'、'10. Crystal
  vibrations'、'11. Thermal properties'、'12. Electrons: the free
  electron model'…），节正确嵌套 L3；FG 38/38、刘擎全绿、
  QFT 133/133 护栏无回归。
- **状态**：已修复并验证（sidecar v1.3.8 已部署）。

## 病例 025｜汉语语义学 / 系统层 — 思考恒开模型 400 空转致死（SageRead 转换超时）

- **现象**（2026-09-09 用户报告）：图书转换超时，进度长期停在「跨页段落
  拼接」。SageRead 侧 10 分钟绝对看门狗到点杀进程。
- **根因链**：
  1. 辅助模型换成思考恒开的 glm-5.3-flash（智谱端点）；
  2. stage2/stage4 全部 5 处调用硬编码 `thinking:{type:disabled}` →
     GLM 400（code 1210「该模型始终思考，不支持关闭思考」）；
  3. `_deepseek_generate` 把参数错误当普通失败走重试退避（10/20/30s），
     每分块白烧 ~60s；本书 123 分块 / 4 并发 ≈ 31 分钟纯失败空转；
     失败也推进 done 计数 → 界面看似在干活（「LLM 空转」观感来源）；
  4. SageRead 绝对 10 分钟看门狗不随进度续命 → 健康进程被拦死。
     （MinerU 4 分钟正常；拼接候选筛选本地 0s——规则部分从来不慢。）
- **修补**：
  - `llm_thinking.py`（新）：`chat_create` 包装——能关则关（disabled），
    端点拒思考参数（400 且报文含 1210/thinking/思考）进程级降
    `reasoning_effort=low`（对齐 SageRead reasoning-map.ts 恒思考模型
    取最低档的既有口径），仍拒则不下发。不拦任何模型（用户拍板：
    恒思考模型「慢但可用」）。并发守卫：旧模式请求的迟到拒绝只按
    新模式重发、不再降档（否则首波 4 个 disabled 请求的 400 会把
    模式一路砸到 none，丢掉 effort=low 提速——实测发现）。
  - 5 处调用点改走 chat_create：stage2_hybrid ×1、stage2_common ×2
    （轻量兜底/全局定级）、stage4_translate ×2（批翻译/书名）。
  - SageRead 侧（另一仓库）：book-convert / paper-parse 看门狗改心跳式
    （实质进度静默 20 分钟才判死；sidecar 节拍爬行不续命）。
- **回归**：tests/test_llm_thinking.py 7 例（disabled 直通 / 1210 降档 /
  再拒降 none / 非思考 400 上抛 / 500 上抛 / 模式用尽上抛 / 在飞竞态不
  双降档）；既有 5 套件全绿（59+44+27+12+7）。
  真书回归（汉语语义学 447p，复用 MinerU 缓存）：
  - glm-5.3-flash（effort 协商→low）：stage2 **112s**，EPUB 正常产出；
  - deepseek-v4-flash（disabled 直通，对照）：stage2 **72.5s**；
  - 两版 nav 结构 ~95% 一致（差异为个别小节层级与扉页标注措辞）；
  - QC 红（anchor_hit 1/337、336 条目录未锚）两模型**同构复现**——
    本书 PDF 书签是垃圾形态（'100'/'101' 数字条），两跑 toc_entries
    恒 436 条（outline 先验注入，确定性来源），属本书特有的先验毒化，
    与本病例无关；形状栈+编号先验兜出了可用的树。先验毒化治理另案。
- **实测对照**（glm-5.3-flash 单分块）：disabled → 400；effort=low →
  10.6s / 16 output tokens；默认（高强度思考）→ 36s / 3322 tokens。
- **状态**：已修复并验证（sidecar v1.3.9 已部署）。

## 病例 026｜挂账立项（2026-09-09）— contd 高置信本地直裁，LLM 只裁灰色地带（风险高，暂缓实施）

- **背景**：病例 025 复盘时确认「跨页段落拼接」的 LLM 终审是 stage2 耗时大头
  （汉语语义学 447p：838 候选对 → 39 分块，占四项推理近 1/3 调用量；
  恒思考模型下单分块 10–36s）。filter_contd/merge_rules（popo/inference.py）
  本地筛候选已是零成本，LLM 只对候选对回答「拼/不拼」。
- **提案**：给 merge_rules 加双向高置信直裁——
  - 直通拼：上段以逗号/顿号/分号收尾 + 下段小写或中文承接词起首等强信号
    → 不问 LLM 直接判拼；
  - 直通拒：页码跳变 + 下块 bbox y1 回页顶（页眉误捕）、上段已是完整句
    但被换行噪声截断的形态 → 直接判不拼；
  - 只有中间灰色地带送 LLM。粗估 838 条候选 60–70% 可本地定案，
    stage2 任务 1/4 调用量同比例下降。
- **风险（铁律 0 约束）**：直通规则的失败方向必须是「不做」——
  宁可漏裁留给 LLM，不可误拼/误拆。误拼合书页眉/脚注进正文是
  病例 001–024 反复验证过的重灾区。
- **状态**：挂账，未实施。实施时必须：正反例进 tests/test_stage3_merge.py
  级套件；真书回归至少覆盖 有印刷目录书 + 无目录书 + PDF 书签书 + 中文书；
  产物亲读 nav 与章首。

## 病例 027｜汉语语义学 / stage2 — 页码书签洪水毒化 outline 先验：章/节平铺 + 章首首节被吞

- **现象**（2026-09-09 用户亲读产物）：章与节 level 平铺（全部挤在
  前言>L2）；第五章第一节、第六章第一节、第四章第三节在 nav 里消失。
  本书有清晰的数字标号印刷目录，本应万无一失。
- **根因链**（两个独立病灶，一个毒源）：
  1. **毒源**：本书 PDF 书签是扫描本第三方自制的"页码书签"——436 条里
     432 条是纯数字（'1'/'2'/…/'101'，每页一条）。`_sanitize_pdf_toc` 只拒
     '标题／页码'形态与 ≥6 位纯数字长串（ISBN），短数字串全数漏网；
  2. **平铺**：毒化先验里唯一的真文字条目'前言'（page 4）经位置锚定锁成
     唯一 L1 锚点，`_sink_unanchored_plain` 把 179 个无编号标题（含全部
     章题）压到 前言>平铺 L2；
  3. **首节被吞**：章扉页上紧跟章题的节标题被 MinerU 打 `text_level=None`
     （同页后续节标题正常打 2）→ 源头 type=text，LLM 标题判定候选
     （filter_title 只收 title 型）永远看不到它——三处被吞节全是这个形态。
     它们本可由页码救援晋升，但目录真值已被毒源换掉，救援无的放矢。
- **修补**（stage2_common.py `_sanitize_pdf_toc`）：
  - 纯数字条目任何长度一律拒收（目录里不存在纯数字真标题）；
  - ≥5 条且 ≥80% 纯数字 → 判页码书签洪水，整体丢弃 outline 先验，
    回退 LLM 目录提取（与无书签书同路径，失败方向不更差）。
- **回归**：tests/test_stage2_toc.py 新增 3 例（洪水整体丢弃 / 零散数字
  逐条剥除 / 好书签原样保留），套件 47/47；其余 4 套件全绿。
  真书（汉语语义学 447p，GLM 端）：
  - outline 洪水被拒（432/436）→ LLM 提取印刷目录 71 条 →
    锚定 70/70 全命中（修复前 1/337），标题救援晋升 24 个漏判标题——
    三个被吞节全部归位，章/节/小节正确嵌套，第四章正确从第三节起；
    QC 无红（修复前 2 红）。
  - 防回归（同代码，GLM 端，--skip-mineru 缓存复用）：QFT 109/110
    （唯一缺的是病例 024 挂账的公式节标题）、Born a Crime 24/28
    （好书签原样保留，4 缺为既有的超长章题/扉页条目）、
    Condensed Matter 29/30（缺 'Front' 垃圾书签条目）——均无新增退化。
- **状态**：已修复并验证（sidecar v1.3.9 已部署）。

## 病例 028｜结构真值来源重订（用户拍板 2026-09-09）：outline 先验弃用 + 前后页词表锚定

- **决议**：PDF 自带书签不再作为目录先验（形态不可控——假目录 019 /
  泛名条目 022 / 页码书签洪水 027 三连事故），只信 OCR 重建目录；
  前言/序言/序/序章/前记/作者简介/版权页（及英文 foreword/preface/
  prologue/copyright/dedication/acknowledgments/about the author 等）
  这类每本书都有、印刷目录常不收的条目改由词表规则锚定。
- **修补**：
  - `pipeline.py`：停止读取/注入 pdf_toc（`_read_pdf_outline` 保留备查，
    恢复须先过 `_sanitize_pdf_toc`）；`toc_source` 恒 None，
    stage3 泛名书签正文起点回收随之闲置；
  - `stage2_common._anchor_frontmatter_lexicon`（新）：归一化全等或
    '词表词+括号署名'（'前言（贾彦德）'）+ 页区约束（首章前/末章后，
    无章号书回退 前25页/80%处）→ 锁 L1；text 块晋升为 title。
    词表刻意保守（导言/Introduction/附录/参考文献/目录不收）；
    **目录页跳过 + 同页 ≥2 命中整页跳过**（BAC 实测：Contents 页罗列行
    Dedication/Acknowledgments/About the Author 被锚出幻影前页条目）；
  - `stage2_common._calibrate_levels` 标题救援：64 字符长度上限只挡
    非标题块——引擎已标 title 的多行超长章题（BAC ch12，归一化 105
    字符）豁免（与位置闸门"引擎已标标题不套用"同口径）；
  - `stage3_epub` divider 判重补同 kind 约束：章标题以 'Part III: The
    Dance' 收尾时，裸分区词 'PART III' 被包含判重误并进该章（章被改名、
    分区页消失——与病例 022 章分支同 kind 约束同构，divider 侧补上）。
- **回归**：test_stage2_toc 54/54（+词表正反例 4 例、救援长度正反例 2 例）、
  test_stage3_merge 29 例（+divider 同 kind 正反例 2 例）、其余 4 套件全绿。
  真书 6 本（GLM 端，--skip-mineru 缓存）：
  - 汉语语义学 71/71 全锚定、QC 无红；前言/序/版权页词表锚定 6 条；
  - BAC：PART I/II/III 平级正确嵌套，ch10/12/14 三章题全部归位
    （ch12 靠救援豁免、ch14 靠 divider 同 kind 修），无幻影条目；
  - CM 228/229、QFT 138/140（两缺均为公式/前缀形态目录条目，QC 红但
    树内标题存在——病例 024 挂账的公式归一化专题，内容未丢）；
  - GI / 伊豆（无目录书，纯形状栈路径）不受影响，产物同前。
- **已知挂账**（随 outline 弃用新生）：born-digital 且无印刷目录页的书
  （好书签是唯一结构来源）退回形状栈路径，层级可能变粗；真遇到再议。
- **状态**：已修复并验证（sidecar v1.3.9 已部署）。

## 病例 024 追记（2026-09-10 修复）：公式标题归一化 + 标签前缀后缀匹配

- **残留问题**（024 挂账）：公式型节标题锚不上——'$K^{0}\rightarrow\pi^{-}l^{+}\nu_{l}$'
  等 LaTeX 公式串与目录 OCR 形态差异大；另有目录条目省略 'Complement: '
  标签前缀的形态（'Isospin and flavor SU(3)'）。
- **修补**（stage2_common.py）：
  1. `_normalize_title` 加 LaTeX 归一（`_LATEX_SYMBOL_MAP` 希腊字母/运算符
     → Unicode、去 `{}`/`^`/`_`、未收录命令保留字母主体）——两侧同归一，
     非公式文本不受影响（'$W^{\pm}$' ↔ 'W±'）；
  2. `_match_anchor` 新增「锚点是块的尾部」规则：块多一个冒号标签前缀时
     命中（冒号限定防过匹配——裸后缀会把 '绪论' 错配到 '附录：绪论'）。
- **回归**：test_stage2_toc 57/57（+3 例）；QFT 真跑 anchor_hit
  **112/112 全绿**（修复前 138/140，两缺全部锚上）。
- **状态**：已修复并验证（sidecar v1.3.9）。

## 病例 029｜八次危机 / stage2 轻量兜底 — 目录被前页推出采样窗 → 锚点体系全灭

- **现象**（扩测试集·用户供书）：转换完成但结构稀碎——QC 红「检测到目录页
  但无目录条目」，章/节靠首票平铺。
- **根因**：本书推荐序+自序+概念提示把目录推到扫描页 P23-31，而轻量兜底
  只采样书首 `_FRONT_PAGES=15` 页——LLM 按 prompt 规则（采样中无目录页
  必须输出 []）正确输出了空数组。两个子系统口径不一致：目录页识别器
  （条目行启发式）看得到 P23，采样器看不到。
- **修补**（stage2_common.py）：`_find_toc_page`（新，本地探测独立
  '目录/目錄/Contents' 短行页）+ `_light_metadata_pass` 采样扩窗——
  目录页超出前 15 页时扩窗覆盖到 目录页+8（跨页目录续页也在窗内）。
- **回归**：test_stage2_toc 正反例；八次危机真跑 toc_entries 0→47、
  锚定 41/46，nav 恢复 部分→章→节 正确嵌套。

## 病例 030｜中國36問 / stage2 轻量兜底 — GLM 内容过滤（1301）整单拒答

- **现象**：同上红字「目录页但无目录条目」。目录页（P7-9）就在采样窗内。
- **根因**：GLM 端点 contentFilter 1301——该书的目录条目本身就是敏感
  词表（'中国共产党政权是否具有合法性'/'台湾统一'/'毛泽东'），整单 400，
  拆分紧凑重试同样被拦。端点侧不可绕（也不应绕）。
- **修补**（stage2_common.py `_rule_toc_extract`，新）：LLM 交付 0 条且
  本地探到目录页时，从目录页规则提取——条目尾页码（前导零 001/点线
  剥除）、作者行页码归并（'裴宜理 (Elizabeth J. Perry) 13' 的页码归
  上一行条目）、行内作者剥除（'导论 宋怡明 (…)' → '导论'）、介绍性
  长段落滤除（>60 字符不收）、无页码结构词条目（第X部分/序导言）以
  page=None 收录、形状定级首票（部分/章/N./一、/（一）阶梯）。
  只在 LLM 空手时启动；提取为空则维持现状（失败方向=不动作）。
- **回归**：正反例 3 例进 test_stage2_toc（含作者行归并与 noop）；
  中國36問真跑 toc_entries 0→44、锚定 38/39（唯一缺是一条断行残片
  '德怀'——作者名在文本层中间断行，挂账）；nav 恢复 导论/部分→问 嵌套。
- **残留**：GLM 的内容过滤对政治敏感书目是系统性风险——规则兜底只覆盖
  目录提取，stage2 标题判定分块若命中过滤则该分块首票缺失（形状栈兜底）。
  根治路径是换端点或按 1301 标记自动降级到备用模型，另案再议。

## 病例 031｜全球化与国家竞争 / stage2 锚定 — 文字版 PDF 的 HTML 工件毒化标题键

- **现象**：文字版 PDF（无页码的整理版，极限压测样本）章题锚不上：
  '第二章 土耳其<sub>：</sub>地缘格局重构中的"土耳其模式"'。
- **根因**：文本层把冒号排成下标 HTML（<sub>：</sub>），归一化键带着
  标签残渣，与目录条目（'第二章 土耳其：…'）失配。
- **修补**（stage2_common.py `_normalize_title`）：归一化剥 HTML 标签
  （`<[^>]+>`）——两侧同归一，非标签文本不受影响。
- **回归**：test_stage2_toc 61/61（+1 例）；本书真跑验证见 git log。
- **状态**：全部已修复并验证（sidecar v1.3.9）。

## 病例 032｜民法总论 / VLM 引擎 × stage3 — 裸圈码脚注永不锚定（isalnum 陷阱）

- **现象**：VLM 引擎真书回归，EPUB 章末尾注正常渲染（内容不丢），但
  正文 noteref 链接 0 条（MinerU 版同书 1736 条）。
- **根因链**：stage3 `claim_footnotes` 的裸匹配守卫写作"非字母数字的圈码
  才退化裸匹配"，实现用 `not mark[0].isalnum()`——但 ① 的 Unicode 类别是
  数字（No），`isalnum()` 判 **True** → 裸圈码永远进不了裸匹配分支。
  MinerU 内容因正文圈码走 `$^{①}$` 上标约定（`_convert_latex_sup` →
  `<sup>①</sup>`），从不触发该分支，bug 潜伏多年未暴露；VLM 引擎正文
  直接产裸圈码（①），全灭。
- **修补**（双管齐下）：
  - stage3_epub.py `claim_footnotes`：守卫改
    `not (mark[0].isascii() and mark[0].isalnum())`——圈码等 Unicode 数字
    可以裸匹配；ASCII 字母/数字仍只认上标（原意不变，防误伤正文）。
  - stage1_vlm.py `_wrap_page_markers`（适配器层）：正文圈码中**本页确有
    对应脚注**的包成 `$^{①}$` 契约约定形态；无对应注文的圈码保持裸字
    （内联列举场景，失败方向=不动作）。
- **回归**：新测试 tests/test_stage3_footnote.py（裸圈码锚定 / ASCII 数字
  不裸匹配 / $^{①}$ 不破）+ tests/test_stage1_vlm.py 加包标用例；
  全链 8 个测试文件绿；民法总论重出 EPUB：noteref 952 / 尾注 476
  （超 MinerU 版的 434），QC 红牌 0。
- **状态**：已修复并验证。

## 病例 033｜民法总论 / VLM 引擎 × stage3 — 同页新开章/节冲掉脚注锚定

- **现象**：用户亲读 EPUB 发现大量脚注只进章末尾注、正文无 noteref 链接
  ——集中在"页中新开章/节"的位置。
- **根因链**：`flush_footnotes` 在每个标题块处按 `page ≤ last_page` 冲走
  全部未锚定脚注；同页脚注的锚点标记在本页后段的正文块里才出现，标题
  先把脚注冲走（标记 claimed）→ 后段正文处理时锚定失败。MinerU 引擎同
  理存在（874+ 脚注仅 434 锚定的部分根因）。
- **修补**（stage3_epub.py `flush_footnotes(before_page)`）：标题处只冲
  该页**之前**的脚注，同页脚注留给本页后段锚定；全书收尾的 final flush
  仍全部冲走（内容永不丢）。
- **同案修补**（stage1_vlm.py `_demote_running_heads`，用户同读发现的
  页眉泄漏）：GLM 偶发把书眉塞进正文块（'012 民法总论'），污染正文且
  截断跨页合并；页首"数字页码+书眉候选"短块降级为 header（候选=高频
  running_head ∪ 目录 L1/L2 条目；无页码章题豁免，失败方向=不动作）。
- **回归**：tests/test_stage3_footnote 新增同页标题不提前冲脚注例；
  tests/test_stage1_vlm 新增页眉降级 5 例；全链 9 文件绿；
  民法总论重出 EPUB 验证（见 NOTES）。
- **状态**：已修复并验证。

## 病例 034｜QFT / VLM 引擎 × 目录区检测 — 章首 mini-TOC 吞掉 ch1-3（含挂账）

- **现象**：QFT（物理书，每章章首带 mini-TOC）VLM 全程，EPUB 的 nav 里
  第 1-3 章凭空消失，第 7/8 章节标题带 "… 180" 页码残渣。
- **根因链**：模型把章首 mini-TOC 行判为 toc 块 → 引擎按目录契约形态
  （条目+尾页码）输出 → stage2 目录区检测把目录区判定为 p6-59（含章首
  mini-TOC）→ front_matter toc keep=false → body_range 从 p60 开始 →
  ch1-3 标题与正文被整段排除（EPUB 静默丢 43 页）。
- **修补**（stage1_vlm.py，适配器层，只动文本形态）：
  - `_toc_region_pages`：真目录区 = ≥3 toc 块的连续页组且条目最多（≥5 条）；
    区域内 toc 块保留 MinerU 契约形态；区域外（章首 mini-TOC/误判）降级
    为普通正文并剥点线页码（`_strip_page_suffix`，同样用于标题块）。
- **回归**：tests/test_stage1_vlm 新增区域判定/降级 e2e 共 3 例；全链 9
  文件绿；QFT 重产：nav 恢复 ch1-3 与全书嵌套、页码残渣清零、anchor
  112/112、missing_real 0；民法总论区域判定不受影响（简目+详目连续组）。
- **状态**：已修复并验证。

### 挂账：'12 Solutions to exercises' 幻影章（stage2 锚点尾匹配，两引擎共性）

- **现象**：QFT nav 在 ch1 与 ch2 之间多出顶层章 '12 Solutions to exercises'。
- **根因链（已定位）**：ch1 末尾的合法小节标题块 'Exercises' 命中锚点匹配
  规则 3（块是锚点尾部，分隔页模式）→ 被锚点富化改写为
  '12 Solutions to exercises' 并锁 L1（锚定即锁死，后续流程全部豁免）；
  位置闸门因"引擎已标标题豁免"未拦（VLM 把 Exercises 标为 text_level 标题）。
  真章 '12 Solutions to exercises'（p282，header 首现）未被晋升，幻影独占。
- **影响面**：锚点规则 3 的尾部匹配对通用单字/单词尾过宽——'Exercises'、
  'Summary' 类通用小节名在任何含 'X … to exercises/summary' 目录条目的书里
  都可能被尾配。MinerU 引擎同病（本例未显形纯属运气）。
- **修补建议（待用户批准，属锚点核心语义改动）**：规则 3 加窄守卫——
  块为锚点尾部时，要求块长 ≥8 字符或 ≥2 词，或要求块同时是锚点的
  ≥40% 覆盖（与规则 5 同口径）；回归须覆盖 BAC/必须保卫社会分隔页场景。
- **状态**：挂账待决。

## 病例 034 追记（同日深夜第二轮，QFT 用户亲读反馈）

- **公式纪律**（灾难级，用户判定）：VLM 引擎 prompt 从未约束公式形态 →
  模型把公式写成 Unicode 平铺（√ 而非 \sqrt{}），全文仅 187 个 <math>
  （规则引擎版 7416）。修补：_PAGE_PROMPT 加铁律 7（行内 $…$、display
  $$…$$ + \qquad（编号）、禁 Unicode 平铺）。重读后 <math> 8576、display
  block 1493，**反超规则版**；阅读器实拍确认 display 公式居中+编号右置。
- **mini-TOC 丢弃守卫修正**：④"下游有真标题"初版只认更后**页**，QFT 实态
  是章首页 mini-TOC 与真节标题同页并存 → 条件改为更后页**或本页更后块位**；
  且**只丢 toc 型行，title 型永不丢**（防真标题被自身副本证据误杀）。
- **裸编号章题合并**（_merge_bare_number_titles）：模型把章题拆成
  '7' + 'Quantum electrodynamics' 两块，裸 '7' 成幻影孤儿空章 → 页内紧邻
  双 title 块合并（仅 ^\d{1,3}$/^第…[编章]$ 形态，余者不动作）。
- **回归**：test_stage1_vlm 17 例（新增丢弃同页形态/合并守卫/拆分归一）；
  QFT 重发 QC **全绿**（空章 6→0、孤儿 0、锚 110/110、missing 0）。
- **残留挂账（小）**：'3.1 The action principle where L is called…' 行内
  连排一处——页眉首现块被 stage2 锚点晋升为 text 后与正文段合并（规则层
  既有行为，MinerU 同构）；Fig 5.3 占位符与图 5.4 同页并存（配对边界）。
  幻影章（尾匹配）挂账维持待决。

## 病例 034 第二追记（幻影修复落地 + 公式清洗链 + bbox 回退 + 书眉守卫）

- **幻影章修复（用户批准）**：`_match_anchor` 通用小节名词表守卫
  （`_is_generic_tail_word`：exercises/summary/introduction…）同时罩住
  尾部匹配（规则 3）与子串匹配（规则 5）——实测幻影走的是规则 5
  （9/22=40.9% 刚踩过 40% 覆盖闸），初修只罩规则 3 无效，双路后幻影消失、
  真 ch12 成形（12.1-12.5 小节齐全）。回归 test_stage2_toc 62/62
  （含 RUN/权利主体 等专名尾部匹配保留例）。
- **公式清洗链（stage3_epub，两引擎共享受益）**：
  `_strip_alignment_amp`（剥对齐 &——'\&'换行+对位同样要剥，保护符只罩
  前非反斜杠的 \&；latex2mathml 会把对齐 & 渲染成可见字符，5.46 实测）；
  `_sanitize_latex`（模型笔误窄守卫：\qqud→\qquad；单参数命令粘连字母
  补花括号 \slashedp→\slashed{p}，\hbar 等固有命令不误伤）。
  回归 test_stage3_footnote（剥 & 四例 + 笔误五例）。
- **游离公式编号归位（stage1_vlm `_fix_dangling_eq_numbers`）**：
  '\qqud(3.47)' 裸源码/块首裸编号紧贴下文 → 并入 $$ 内（\qquad 规范间距）；
  编号限定 (章.序号) 带点形式，'(1) 第一点' 列表标记不吃。
- **bbox 定位回退链**：doubao 对个别页输出裸数组/絮语（want_json 三次
  解析失败）→ `_detect_boxes` 宽容解析（{"images":[]}/裸数组/单框），
  主定位失败自动回退转写模型（glm 同页可解）——Fig 5.3 掉图修复。
- **书眉混正文守卫（`_head_is_running`）**：书眉==当前章题且 printed_page
  已深入章节内部（> 条目印刷页）→ 不再发射 header 块（防 popo 首现规则
  复活进正文再被锚点晋升，'3.1 … where L…' 连排消失）；章首页书眉
  （≤ 条目页，病例 004 晋升通道）与页码缺失一律保留。
- **全链 9 测试文件绿；QFT 终验：幻影 0、可见 & 0、\qqud 0、slashedp 0、
  连排 0、Fig 5.3/5.5/5.6 图齐；QC 全绿。**

## 病例 035｜Feeling Great / VLM 引擎 — 表格结构全失（markdown pipe + table_body 契约）

- **现象**：表格书真书回归，EPUB 的 HTML <table> 数为 0——quiz 表格
  （Part 1: Your Moods 等 195 处，MinerU 真值）全被逐行摊平成文本。
- **根因链**：生产 prompt 未定义表格输出形态（"表格文字尽量按行转写"是
  实验版口径残留）；且契约字段 mismatch——popo/convert.py 读
  `table_body`，初版发射 `text` 字段导致二次归零（第一修仍 0 张）。
- **修补**（stage1_vlm.py）：
  - prompt 增表格纪律：`{"t":"table","caption":…,"text":"markdown pipe
    表格（| 列 |…，首行表头、次行 |---| 分隔）"}`；
  - `_table_md_to_html`：pipe → 良构 HTML（单元格全转义、列数自动补齐），
    解析失败回退普通文本块（内容不丢）；
  - 契约发射 `{"type":"table","table_body":html}`（对齐 MinerU 字段）。
- **回归**：test_stage1_vlm 新增 pipe 转换 4 例；FG 表格页重读 146 页
  （按 MinerU 真值页表定点删页重读，断点续跑机制复用）后 EPUB
  <table>=164；抽查 Part 1 quiz 表 thead/tbody 结构完整。
- **状态**：已修复并验证。残留黄牌（orphan 48/空章 21/重复 3）为
  Feeling Great 章级目录固有形态，挂账观察。

## 病例 036｜Markdown/TeX 平行导出器（stage3_export.py）— 新功能与四个实测坑

- **功能**：`--format epub,md,tex` 多选导出（GUI 设置页同义勾选）。
  **不走"从 MathML 反推"**：复用 `_render_popo_body` 的单元判定
  （切章/段落合并/脚注锚定原样继承），从其 HTML parts 的
  `<math alttext>` 回收 LaTeX 源码；display/行内判别与 EPUB 同函数
  （promote_lone_display_math，病例 015 教训）。图片复制 images/ +
  相对链接；表格 HTML→pipe（md）/longtable（tex）。
- **选项全留用户**：md 单文件/分章（--md-split）、方言 gfm/pandoc、
  tex 完整文档（xelatex+ctexbook/book，可直接编译）/片段、
  语言 auto/orig/trans/both（双出加 "_原文" 后缀）。
- **实测坑（全部带回归测试）**：
  1. 内联 HTML 的 math 被 get_text() 吞掉 → 占位符令牌（\x00MATHI/B、
     FNREF）贯穿转义层，发射器在各自转义**之后**再替换（否则 tex_escape
     摧毁 LaTeX 源码/footnote 命令）；
  2. 章内 h2 与单元标题重复 → 归一化比对去重；
  3. 未锚定尾注（aside 无 id）不得产 `[^]:` 空标（GFM 不渲染无引用定义）
     → 退化显式"注释"列表（QFT 90 处上标尾注实测）；
  4. Windows 文件名冒号进 ADS 流（'Feeling Great: …' 写丢）→
     `_safe_stem` 文件名安全化。
- **回归**：tests/test_stage3_export.py 10 例；真书导出抽查：民法总论
  md 脚注 896 引/900 定义；QFT md 1475 display+6680 行内公式存活、
  61 图链接有效；FG 164 表全转（md 1303 pipe 行 / tex longtable）。
- **状态**：完成。CLI/GUI/run_batch/spec 四线接线完毕。

## 病例 037｜自迭代批一（必须保卫社会 + 高等数学）— 引擎转义修补 / 日期锚点 / 目录区定位三连

- **高等数学红牌：'第二节 定积分在几何学上的应用' 未锚上**。根因链：
  模型在含 LaTeX 的页面上产出的 JSON 带孤反斜杠（'\sqrt' 的 \s 是非法
  JSON 转义）→ extract_json 解析失败，三次重试同死 → 页 27/290 整页失败
  → 标题丢失。修补（vlm_client.py extract_json）：先精确解析，失败修补
  孤反斜杠再解析（仍失败才 None，不动作）。QC 红牌正是靠它发现缺页——
  目录未锚定=页丢失的可靠探针。
- **必须保卫社会 nav 只剩前两讲**。根因链（三层，自迭代最硬的一根）：
  1. stage2 伪造目录硬兜底丢弃 LLM 提取的 16 条——检测器的点线引导行
     判据要求 ≥2 点字符（'…… 003'），引擎初版后缀用单省略号 '… 9' →
     不识别 → 判定无目录页。修补（适配器层）：toc 条目后缀改 '…… N'
     （MinerU 形态）。
  2. 修 1 后检测仍败：目录区判定 `_toc_region_pages` "取条目最多组"
     被书末索引页（331-332，比真目录 3-5 更稠密）偷走。修补：定位优先级
     改"目录/CONTENTS 页首词的组 > 前 50% 最早组"，后半部稠密组排除。
  3. 锚点仍 0：正文标题是纯日期（'7 JANUARY 1976'），目录条目是
     日期+整段摘要——既有匹配规则全部不命中（覆盖率 20%<40%）。
     修补（stage2_common `_match_anchor` 新窄规则，用户自迭代授权）：
     日期强键——纯日期形块（^\d{1,2}[a-z]+\d{4}$）匹配含同日期串的条目；
     多同日期条目看剥日期后余部：同则取最短（简目/详目重复），不同则
     明确不动作（不落模糊兜底）。
- **回归**：test_stage1_vlm +转义修补例、test_stage2_toc +日期键 4 例
  （RUN/权利主体保留例在幻影守卫处已验）；must_defend 重跑：one–eleven
  十一讲全部锚定归位（anchor 16/16，missing 0）；gaoshu 重跑：红牌消失
  （第二节归位），56/56 锚定。残留黄牌：长摘要章题显示冗长（nav 条目=
  目录全文，显示层）、引号扉页空章 1 个——均挂账观察。
- **状态**：已修复并验证。

## 病例 038｜自迭代批二（汉语语义学 + 伊豆の踊子）— 括号归一 / QC 空章口径 / 日文难页挂账

- **汉语语义学**（初跑 2 未锚 + 2 幻影 + 1 无目录 + 3 空章 → 终跑全绿）：
  1. **全半角括号失配**（根因）：目录条目半角 '（义位系统）' ↔ 正文全角
     '（义位系统）' 不归一 → '第七章 语义场（义位系统）（下）' 锚不上 →
     页码救援在偏移可信处合成幻影。修补：`_normalize_title` 加全半角括号
     归一（单行词形窄修）。'第九章 句义（下）' 幻影同步消失。
  2. p161/p280 整页失败（同 037 的 JSON 孤反斜杠，转义修补后回填）。
  3. **QC 空章误报**：popo 树 image 节点的 level 字段装的是块 id
     （popo/tree.py:143 `level=element['image']` 关联语义），QC 把
     level>0 的 image 节点当空章 → 3 个 'image' 空章。修补（qc_book.py
     显示层）：空章统计跳过 image/table/chart/seal/image_block 类型节点。
  4. 终跑：anchor 71/71、synth 0、空章 0、missing 0；残留 orphan 107
     黄牌为章级目录固有形态（不丢内容）。
- **伊豆の踊子**（老日文竖排+振假名+合集结构，黄牌 1 空章 + 红牌 3 未锚）：
  - '供養と赤屋敷'（目录页）vs '牧場と赤屋敷'（正文）：亲读图像判决——
    目录页与正文**都是'牧場と赤屋敷'**（牧场的牧读错成供养的供）——
    模型在目录页单字误读，正文页读对。**自愈机制没有自愈**（两处独立阅读
    不一致）。挂账：引擎侧"目录先验 ↔ 正文标题"一致性交叉校验（差异 ≥
    阈值时重读该页）值得做，先登记。
  - 'ひらかめ'（目录误读'ひらかぬ門'）同类。
  - '解説'（目录简写）vs '作者と作品について（解説）'（正文全称）：
    **锚点⊆块方向无规则**（既有规则只覆盖 块⊆锚点）——新匹配方向，
    属锚点语义改动，**挂账待用户批准**。
  - 空章 '乙女の港'：p85 同页两个 L1 标题（乙女の港 + 花えらび）相邻，
    前者空单元内容被后者吞（nav 层级语义挂账）。内容未丢（missing 0）。
  - 与规则引擎版对照：互有胜负（规则版丢 花えらび/ひらかぬ門/銀色の校門
    更多条目；VLM 版条目更全但本章三处红牌）——老日文难页是两引擎共同天花板。
- **状态**：hanyu 已修复并验证；izuno 挂账（详见上）。

## 病例 039｜图片定位独立模型（豆包）选项移除 — 产品决策（非缺陷）

- **决策**（2026-09-16 用户拍板）："专门为了图片而引入豆包太蠢了，直接
  消灭这个选项"。产品管线图片定位恒为 **转写同模型粗框 + raster_snap
  光栅重裁**（零额外 key，T4b meanIoU 0.883 / IoU≥0.8 比例 95.2%）。
- **移除点**：config.py `VLM_BBOX_*` 三行；stage1_vlm.py 独立 bbox 客户端
  分支及"主定位失败回退转写模型"死代码（同源后恒不触发）；.env.example /
  .env 的 `VLM_BBOX_*`；scripts/vlm_lab/engine_smoke.py `--no-doubao` 旗标。
  vlm_client.py 火山思考档映射保留（通用基础设施）；scripts/vlm_lab/* 实验
  脚本与 T4（doubao 0.976）成绩保留为实验档案。
- **回归**：全量单测 11 文件绿；真实页段冒烟（minfa p19–35，glm 单模型
  定位）：16 页 0 失败，图片 p0020_0/p0033_0 与原基线一致抽出。
- **状态**：完成。wiki/01、wiki/06 §关键结论 1 已同步决策记录。

## 病例 040｜完成提示音卡顿/截断 — winsound.Beep 软件蜂鸣根因

- **现象**：转换完成提示音（上行琶音）有时卡顿、有时只播一部分。
- **根因**：`winsound.Beep` 是上古蜂鸣器 API，现代 Windows 走软件模拟且
  **同步阻塞**发声；转换收尾时进程正忙于导出打包（CPU 高峰），模拟蜂鸣
  即卡顿截断。发声点两处：pipeline.py 末尾、app.py `_play_done_sound`。
- **修补**：新模块 `completion_sound.py`——`winsound.PlaySound(wav,
  SND_ASYNC|SND_NODEFAULT)` 异步播放真实音频（零新依赖）；默认音效
  `assets/complete.wav`（Kenney Interface Sounds `confirmation_002`，CC0，
  用户亲选；ogg 经 libsndfile 转 44.1kHz/16bit wav）。环境变量
  `CONVERT_COMPLETE_SOUND`：off=静音、自定义路径=换音。失败方向=不动作
  （任何异常静默跳过）。两处发声点均已替换。
- **回归**：全量单测 11 文件绿；默认/off/无效路径三态调用无异常。
- **状态**：完成。GUI 设置页的提示音开关+试听在新 GUI 迭代中一并接入
  （sidecar 注入 `CONVERT_COMPLETE_SOUND=off`）。
- 备注：为一次性转码向 .venv 装了 soundfile（开发工具，非运行时依赖）。

## 病例 041｜TeX 导出 43 编译错误连环修 — 实体残骸 / 表格公式扁平 / 编号叠加

- **现象**：高数（公式密集）tex 导出 xelatex 43 错、267 缺字符警告；表格内
  公式扁平成 unicode 文本；md/tex 复制到输出目录后图片断链。
- **根因链**（五层）：
  1. stage3_epub `_strip_alignment_amp` 无差别剥 `&` → HTML 实体被腰斩
     （`&#x27;`→`#x27;`、`&gt;`→`gt;`）混进 alttext 与 MathML 树——
     **EPUB 公式同样受害**（导数公式表渲染出 `#x27;` 残骸）。
  2. 脚注锚定在最终 HTML 上作业，把 `<a noteref>` 写进 math 的 alttext
     属性值 → 导出 tex 时 `#` 炸数学模式。
  3. 导出层 `_walk` 表格单元格用 `get_text()` → 单元格里的 `<math>` 被
     压成扁平 unicode（`$(x^{\mu})'=\mu x^{\mu-1}$` → `(xμ)′=μxμ−1`）。
  4. 模型把 unicode 数学符号（λ、₀、′、①）直接写进 $…$；xelatex 数学
     字体（lmroman）无字形 → 满屏 Missing character。
  5. `\lambdax` 希腊命令粘连字母（unicode 映射与模型笔误同源）；
     `\overparen`/`\xlongequal` 缺宏包；`\chapter` 自动编号与书自带编号
     叠加 → 页眉"第二章 第二章"。
- **修补点**：stage3_epub `_sanitize_math_input`（实体反转义**先于**剥 &；
  反斜杠粘连 CJK `\、`；希腊命令粘连补空格）；stage3_export `_clean_latex`
  （剥泄漏标签+实体残骸修复）、表格单元格改走内联通道（alttext 存活）、
  `_tex_math_sanitize` unicode 映射表（含圈码①-㉟/数学粗体字母/修饰上标
  长尾）、`_tex_escape` 文本模式同步扩展、preamble +extarrows+yhmath、
  标题全改星号命令+手动 addcontentsline（书自身编号为准）、
  `export_book` 共享 images/ 随产物交付、`export_markdown` 分章自含
  `<书名>_md/` 目录。
- **回归**：tests 13 导出用例+全链绿；高数 tex 编译 **43→0 错、
  缺字符 267→0**、634 页；EPUB QC anchor 56/56、formula_artifacts 0、
  页眉单编号；栅格化抽页亲读公式/表格排版正常。
- **状态**：已修复。**挂账**：stage3_epub 脚注锚定应避开 alttext 属性
  上下文（EPUB 侧 alttext 兜底字符串残留 `<a>`，MathML 显示不受影响）。

## 病例 042｜2×2 图阵 caption 配对错位 + 导出品控二轮（布局/前页/浮图/display 居中）

- **图配错位（引擎侧）**：高数 p24 的 2×2 图阵，图1-7/1-8、1-9/1-10 整列
  互换（文件内容与 caption 不符）。根因：`_extract_images` 的框排序用纯 y
  主序，同行两图 y 微差被噪声翻转。修补：`stage1_vlm._reading_order`
  行感知排序（y 聚行[垂直重叠≥50% 即同行] → 行内按 x），单测固化
  （test_stage1_vlm +2 例）。回归：115 个图片页定点失效重跑，p0024_0
  归位图1-7。**既有产物（minfa 等）同类页面可能同病，重转换即得修。**
- **产物目录布局**：散文件 → `<输出>/<书名>/<格式>/`（epub/md/tex 各自
  子目录，md/tex 自含 images/；分章 md 内容平铺进 md/）。pipeline.py
  `_deliver` 统一交付，registry 记录新路径。
- **md/tex 丢前页后页**：`build_units` 此前只取 `_body_range` 正文 →
  前言/版权页/附录全丢。修补：front_matter/back_matter 的 keep=true 条目
  各并成一个单元（label 命名）置于正文前后；封面图（work_dir/cover.jpg）
  前置进 md 首部与 tex \maketitle 后。
- **md display 公式没居中**（用户 Typora 实测）：行内嵌套的 display 数学
  以 `\n$$…$$\n` 发出，Typora 退化为行内小字甚至源码块。修补：空行环绕
  `\n\n$$…$$\n\n`（独立段落是 GFM/Typora 居中渲染的前提）。
- **tex 掉图**：[h] 浮动体漂移堆积（图1-7~1-10 全漂走）。修补：float
  宏包 + [H] 精确就位；caption 改星号形式（书自带图号，消灭"图 11:
  图 1-7"双编号）；前页带入的 □/■ 补 \square/\blacksquare 映射。
- **回归**：高数重跑后 tex 编译 0 错 0 缺字符 768 页；图1-7~1-10 全部
  就位且配对正确（栅格化亲读）；md 前页/封面/附录齐、display 空行生效。
- **状态**：已修复。**挂账（用户点名）**：VLM 表格处理深度未系统验证
  ——跨页合并、多层表头、表内公式/图片、表格与正文边界等场景需要
  自迭代优化与真书验证（Feeling Great quiz 表之外缺覆盖面）。

### 病例 042 续｜JSON 合法转义吃 LaTeX 命令字母 + 页眉幻影 + 间距归一

- **JSON 合法转义隐患（引擎根修）**：模型在 JSON 字符串里单反斜杠写
  LaTeX 时，`\f`/`\b`/`\t`/`\n`/`\r` 是**合法** JSON 转义——解析静默解码成
  控制字符吃掉命令首字母（`\frown`→`\x0crown`、`\beta`→`\x08eta`、
  `\times`→`\x09imes`），病例 037 的孤反斜杠修补管不到（它不报错）。
  高数 p161 `\overset{\frown}` 实测：1 个控制字符级联出 19 编译错误。
  修补（vlm_client.extract_json 后处理 `_restore_ctrl_escapes`）：
  **只在 $…$ 数学段内**把控制字符恢复为命令字母（散文换行/制表是合法
  空白绝不许碰），test_stage1_vlm 固化（散文 \n 不恢复例）。
- **锚定间距归一**：目录 `\cos \omega x` ↔ 正文 `\cos\omega x\,` 失配
  （λx 型节标题锚不上）：`_normalize_title` 剥 LaTeX 间距命令 `\, \; \: \!`。
- **运行页眉幻影**：`第三章 习题 3-1（第 132 页）`（章名+节名+页码后缀
  的页眉固定形状，出现在附录答案区）被晋为 L1 标题。真标题绝不带
  （第 N 页）后缀 → `_veto_junk_titles` 新增 `_JUNK_RUNNING_HEAD_RE` 降回正文。
- **sanitize 新窄规则**：`_'(.)'` 下标/撇号序颠倒（`\Phi_'+'(a)`→
  `\Phi_+'(a)`，高数 p253）；剥行尾孤反斜杠（闭合 $ 误写为 `\$`，
  高数 (7-11) 级联炸 `\[`）。
- **回归**：高数 115 图片页重跑（配对修复）+ 失败页 127/321 重试 + p161
  控制字符页重跑后：QC anchor 56/56、synth 0、missing 0、幻影清零；
  tex 编译 0 错 0 缺字符 778 页；overset/Φ/公式页栅格化亲读正常。
- **状态**：已修复。阶段教训：tex 编译是公式链路最强探针（把 EPUB 里
  静默的 alttext 污染全部显形），后续大改建议保留"编译过一遍"验收位。

## 病例 043｜VLM 专用 Stage 2（stage2_vlm）— 架构拆分（用户批准，wiki/09）

- **决策**：规则 Stage 2（stage2_hybrid）为 OCR 烂输入设计（DeepSeek 四项
  重打标 + 目录检测家族 + 页码救援/幻影合成），用在 VLM 结构化产物上
  是"弱模型改强模型判断"+救援规则纯副作用（"反向救援"误伤 VLM 正确
  标注的页眉；目录先验被晾着，037 被迫把 VLM 输出掰弯喂 OCR 检测器）。
  拆为：**stage2_hybrid 原样留给规则引擎；新 stage2_vlm 薄编排器**
  （~540 行，设计稿 wiki/09），共享 stage2_common 函数库（归一/匹配器/
  形状栈/降格守卫——不复制，避免未来 bug 翻倍）。
- **编排**（契约偏差与裁定，均已在交付摘要确认）：
  - 裁：DeepSeek 四项标注、目录检测家族、`_rescue_by_page`（核心）、
    `_global_level_pass`（换规则版局部形状栈）、`_anchor_generic_outline`；
    保：`_light_metadata_pass`（全书唯一 LLM 调用点）、锚定校正、
    降格三守卫、词表锚定、build_tree。
  - stage1 图文配对直连（image=caption 块 id），规则版 contd
    （prev.contd=next.id 工作约定），表格合并复用 popo util；
    目录先验（vlm_state.db toc_entries）直接作锚；db 缺失回退 light 提取。
  - **stage3_epub.py 两处 engine 门禁**（1512/1632）扩展 `"vlm-hybrid"`
    ——"下游零感知"预设在精确匹配上不成立，最小扩展追认（造假写
    engine="hybrid" 是更脏的选项）。
  - 新增 `structure["cross_check"]` 三列表（未锚/层级不符/页偏移异常），
    只报告不动作——二期升级为"差异重读该页"（伊豆挂账的正主）。
- **minfa 冒烟**（--skip-mineru 复缓存）：anchor 234/234 全中、synth 0、
  missing 0、空章 0（首轮 16 → 局部形状栈根修）、脚注 902 全保、
  cross_check 三列表全空、orphan 231→217 改善。tests/test_stage2_vlm.py
  9 例 + 全链绿。
- **状态**：五本对照回归 + 高数新 PDF 全量重跑进行中（用户已修正源 PDF
  页序，新版在 _regress/vlm-lab/pdfs/gaoshu.pdf）。
- **挂账**：db 目录先验自身方差（民法 四、/五、 被锚 L5 vs 兄弟 L4，
  cosmetic，二期交叉校验升级为行动）；`_rule_table_merge` 缺真书 exercising
  （与 042 表格深度挂账合并验证）；stage1 目录提取对同族条目 level 抖动。

### 病例 043 续｜七本回归自迭代：索引污染切除 / 编号句点归一 / 书眉判定不复发化

- **索引页污染目录先验（两机制）**：模型把书末索引页当目录页读，先验整段
  被索引污染（must_defend 368→16 真条目、Feeling Great 569→46），锚定/
  映射后制造数百幻影章（FG 378 空章、md 129 未锚）。修补
  `stage2_vlm._cut_index_tail`：显式 'Index' 条目硬边界（边界后只留真目录
  形状——数字/罗马/章节前缀、日期、前后页家族词，且不带页码串尾巴；
  must_defend 的 four–eight 讲次落界后也保下），无边界回退字母序/页码串
  连续尾 ≥8。配套 `_demote_index_region_titles`：末 30% 书页连续 ≥2 页
  每页 ≥15 个映射标题的区段判为索引区降回正文（FG p527-529 每页 95+
  词条实测）。教训：判据从"词条形状/字母序/深层级"一路错到"显式边界+
  形状救生索"——真实索引有子词条破单调、层级不均、页码被剥，三刀皆钝。
- **编号句点归一**：目录 '12. All-or-Nothing Thinking' ↔ 正文 '12  All-…'、
  'III. X' ↔ 'III X'（印刷目录带句点、正文常无）——`_normalize_title`
  剥首段数字/罗马句点（(?=\D) 防误伤 '3.14'），FG 四个章、QFT '12
  Solutions to exercises' 因此锚上。
- **书眉判定不复发化**：`_demote_running_heads` 原规则"剥号+书眉候选"把
  FG ch12 真章题（章号起首且与书眉同文）误降为 header——正是用户点名
  的"VLM 正确标注被旧规则反向救援误伤"。改：title 块仅当文本**全书复发
  ≥3 次**（title_freq）才降（真章题全书一次，书眉被标 title 必然页页
  复发——QFT '2.2 The Lorentz grou' 实测）；text 块原剥号规则不动。
  中间两版（title 全豁免 / 全文匹配候选）都被实测否掉：前者放出 QFT
  书眉幻影，后者会把与目录同文的真章题（minfa '第一章 民法概念论'）吃掉。
- **重放教训**：手工用 `_to_content_list` 重放 content_list 必须同步
  `_drop_minitoc_lines`（漏调 → QFT 章首 mini-TOC 行锚出 5 个空章）与
  重建 popo（下标漂移 → born 假丢 23 块）。生产管线 parse() 步骤缺一不可。
- **终验（六本 + minfa 早前）**：must_defend 🟢 16/16、qft 🟢 108/108、
  born 🟢 4/4、hanyu 🟡 72/72（固有黄）、gaoshu 🟡 80/80（新 PDF 全量
  重跑，固有黄）、minfa 234/234 全中。Feeling Great 41/43 挂账 3 项：
  'III. …'（长度帽 64 拦晋升——该帽正生于本书 CliffsNotes 案，方向正确）、
  '1. Fifty Ways…'（正文缺块 + em-dash 归一候选）、'3. The Role-Play Tec'
  （空章 1，cosmetic）。
- **状态**：完成（除 FG 挂账）。wiki/09 §6 里程碑同步。

### 病例 043 再续｜交付图片陈旧刷新 + sanitize 长尾

- **`_deliver` 图片陈旧 bug**：`with_images` 此前 `tgt/images 不存在才复制` ——
  老产物残留时新跑图片根本进不了交付目录（新高数 tex 引用 p0022_1 但目录里
  是上一轮老图，12 个图片加载错误）。改：永远 rmtree+copytree 刷新。
- sanitize 长尾：`\left/\right` 后跟间距命令 → 空定界符（'\right\,'
  非法定界符）；unicode 映射补 ∶→\colon、△→\triangle。
- 新高数（修正版 PDF）终态：tex 编译 **0 错 0 缺字符 636 页**；全测试链绿。

## 病例 044｜系统层四连 + VLM 管道表抢救 — annotation/img 尺寸/撞名/图块事故/裸管道

- **T1 MathML annotation**（SageRead 清单 #1）：`_latex_to_mathml` 在
  `</math>` 前注入 `<annotation encoding="application/x-tex">清洗后源码
  </annotation>`（与 alttext 同料，XML 实体转义）。阅读器复制公式可取回
  可编辑 LaTeX。QFT 8576 处、高数 13326 处实测注入。
- **T4 img 物理尺寸**（SageRead 清单 #5）：`_img_size_attr`（PIL 读宽高，
  按 目录/文件名 缓存，读不到不写——铁律 0）接入 `_render_block_to_html`
  与 `_render_popo_body`（后者新加 images_dir 参数）。防阅读器滚动塌陷。
- **输出目录撞名避让**（用户裁定）：同书名重转到同一输出目录不得覆盖。
  `pipeline._unique_book_dir`：目录含既有交付产物（epub/md/tex 任一非空）
  → `书名 (1)/(2)…`；只有缓存（vlm_state.db 等）不算撞名（work_dir 与
  交付根同目录，纯缓存重跑照常原地交付）。registry 增 dir_name 字段。
- **P0 图块丢失事故**（2026-09-17 五书重放）：db.save_page 在图片提取
  **之前**落库 → img_path 只进内存 → 任何从 db 的 content_list 重建都把
  image 块降级文字占位（gaoshu/qft/FG/hanyu/must_defend 图块归零，md 图
  引用却在——md 是原跑内存态生成）。两根修：
  - stage1_vlm 图片提取循环后 `db.save_page` **回写**（img_path/bbox/降级
    固化进 db）；`_needs_image_extract` 守卫：块已带 path 且 PNG 在盘 →
    续跑跳过不重烧 bbox API。
  - `scripts/restore_vlm_images.py`：md 图引用（原跑配对结果 caption+路径）
    ↔ db image 块按页按序配对，caption 归一化不等整页跳过（不错配）。
    五书 190/60/29/85/0 全配对、零警告；回写 db + 走 `_drop_minitoc_lines`
    → `_to_content_list` 原路径重建。四书正式重跑（stage2+3+导出）图全归。
- **T3① 管道表残留**（SageRead 清单 #3，FG 实测 10 处清零）：
  `_table_md_to_html` 三宽容——`_unsquash_pipe_table`（单行压扁表以分隔行
  文本为锚还原多行，避开 '| |' 边界幽灵格歧义；截断残片退表后文本）、
  分隔行允许落前 3 行（双行分组表头 Anger Scale 形态，多行进 thead）、
  单列放行（(✓) 清单表/跨页碎片）；`_split_embedded_table`（t=text 内嵌
  真表切分，前后文本各自成块）；t=table 解析失败回退剥首尾管道符（编号
  列表伪表格）。`_MD_SEP_RE` 重复段 + → *（单列分隔行 `|---|`）。
- **T2 段号转义 '5.\.'**（SageRead 清单 #2）：定位 SageRead 侧 htmd 目录
  提取（EPUB 标题 `<h3>5.5 Wick's theorem…</h3>` 干净，metadata.md 脏）；
  我方数据层无责（七书标题反斜杠扫描 0 命中）。SageRead 已兜底+需重跑
  向量化。
- **T3② 单元格截断**（SageRead 清单 #4）：旧 MinerU 引擎版 FG 的可视边界
  裁剪问题；VLM 版全词无截断（'1—Somewhat/2—Moderately/4—Extremely'）。
- **回归**：tests/test_stage3_annotation.py（13 例）+ test_stage1_vlm_images.py
  （5 例）+ test_stage1_vlm_table.py（16 例）；test_stage1_vlm.py 单列断言
  按新语义改；全测试链绿；gaoshu/qft/FG/hanyu 重建 QC 黄（固有），FG 红 2
  条为已知挂账（III. 长度帽 + Fifty Ways em-dash，T13/T12）。
- **状态**：已修复并验证（FG 挂账照旧）。

## 病例 045｜TeX 导出品控三轮 — booktabs trim / 字体链 / 单元格 display / 列宽

- **`\midrule` 吞单元格**（FG 207 错误）：booktabs 规则（`\toprule/\midrule`）
  后视 `(` 为 trim 参数——首列以 `(` 起头的行（'(Sad) blue…'）被吞。
  修：规则后加 `\relax`。**双错教训**：初修写成 `"\toprule\relax"`（Python
  串 `\r`=回车，产 `\toprule\rel elax` 脏文本），测试串同样写错双双通过；
  二次修复补 `assertNotIn("\rel")` 防回车逃逸。
- **`\slashed` undefined**（QFT 81 错误）：三 preamble 补 `slashed` 宏包。
- **日文 preamble 缺失**（izuno xelatex 段错误+全文缺字符）：`zh` 布尔改
  `lang` 三态，新增 `_TEX_PREAMBLE_JA`（xeCJK + Yu Gothic→MS Gothic→
  Noto→MS Mincho 回退链）；metadata.language='ja' 实测命中。
- **缺字符长尾**：`_TEX_MATH_UNICODE` 补 ✓✔✗✘●➡➜⁽⁾❖；`_TEX_TEXT_EXTRA`
  补制表框线（─│┌┐…→—/|/+）与方向控制符剥除（U+200E/F、软连字符）；
  ZH/EN preamble 主字体 Times New Roman 回退链（西里尔：hanyu 俄语引文
  562 缺字符）；EN preamble 加 xeCJK（`[插图：]` 占位符的 CJK 兜底）+
  **fontspec 必须先于 \IfFontExistsTF**（EN 四书各 7 错实测）。
- **单元格 display 数学级联炸**（jixie 21×Missing $）：longtable l/p 列内
  `\[…\]` 必炸——`_emit_tokens_tex(in_cell=True)` 降级行内 `$…$`。
- **longtable 列宽**（jixie 4386pt Overfull）：'l' 列不换行——`_col_spec_tex`
  按各列最大单元格长度加权 p{…\linewidth} + raggedright；`array` 宏包
  显式进 preamble（该 MiKTeX 内核未自动带 `\arraybackslash`，10531 错实测）。
- **C0 控制字符**（must_defend U+0019）：`_tex_escape` 统一剥除。
- **尾注/目录标题本地化**：`注释/目录` → zh=注释/目录、ja=注/目次、其他=
  Notes/Contents（FG 英文书 '注释' 缺字形实测）。
- **终验**：八核心书 xelatex 全 0 错（gaoshu 810/qft 456/FG 553/hanyu 437/
  minfa 596/must_defend 277/izuno 227/born 213 页），缺字符个位~39；
  jixie（901→页）见下。tests/test_stage3_export.py 新增 7 例。
- **jixie 压测**（T7，498 页表格极限书）：VLM 498/498 页零失败，599 表
  良构（14 列 GLL 规格表多层表头/φ 符号/下标全中），390 图归位（表内嵌
  图 → 独立图块邻接表格，合乎设计），续表 145 处。QC 红 3：Yₓ 下标
  unicode ↔ `$_{\mathrm{X}}$` 数学形态不归一（2 条，normalize 挂账）、
  9.3 节标题 VLM 漏读（正文在，T11 交叉校验正主）；缺页 p16/p497 =
  极淡分隔页/Anna's Archive 水印页（不优化/正确排除）。
- **拆壳顺序事故**：`_TEXT_MATH_SHELL_RE` 首版在 unicode 映射前跑——℃ 被
  映射成 `^\circ\mathrm{C}` 落进 \text{} 壳内（机械手册 42 错尾巴）；改
  为映射后再扫 + `_TEXT_NEST_RE` 塌缩 \text{\text{X}} 双壳。
- **状态**：全部修复并验证——**九书 xelatex 全 0 错 0~39 缺字符**：
  gaoshu 812 / qft 456 / FG 611 / hanyu 439 / minfa 596 / must_defend 277 /
  izuno 227 / born 213 / **jixie 1411 页（0 错 0 缺字符，1411 页表格极限书）**。
  产物已集于 output/v2-review（md/tex/pdf 三格式九本）。

## 病例 046｜MinerU 云端解析失败对半降级 + Yₓ 下标归一 — 1.3.9 用户报告根因

- **现象（用户报告，1.3.9 旧发行版）**：转换中途偶发"解析失败：片 N"；
  Born a Crime 片 1 即败；机械手册（78MB/498 页，未及限额）同样翻车。
- **根因链（两条独立）**：
  1. Born 片 1 即败 = **旧发行版存的是过期 JWT**（与现行代码 401 同款；
     现行代码 + 新 token 复测 Born 全通、QC 全绿）——非管线缺陷。
  2. 机械手册 = **MinerU 云端解析侧失败**（`state=failed` + 'parsing failed,
     please try again later'）：与大小/页数限额无关，是密度压垮 worker——
     实测 200 页/34MB 片败、20 页密扫片败、10 页即过（文字版 Born 200 页
     密排文本反而全过）。旧版无降级，一片失败即整书终止。
- **修补**（stage1_mineru.py）：`_extract_chunk` 云端解析失败时对半递归
  （200→100→50→25→…），单页仍败记入 `failed_pages` 跳过并在日志/返回值
  明示（缺口优于陪葬全书）；网络异常维持重试 3 次后抛（带页码区间）。
- **Yₓ 下标归一**（jixie QC 红 3→1）：`_normalize_title` 新增
  `\math[a-z]+{…}` 包装剥除（先于通用命令剥除，否则剩 'mathrmX' 垃圾字母）
  + unicode 上下标字符 → ASCII 映射表（'Yₓ'/'Yx'/'Y$_{\mathrm{X}}$' 三形态
  归一）；jixie VLM stage2 重跑后 15/15.1 两条锚上。余 '9.3 矩形螺纹的螺旋
  密封计算' = VLM 漏读该节标题（正文在）——T11 交叉校验的正主证据，挂账。
- **T5 核销**：现构建 nav fragment 链接 243 个 0 断链（qft/gaoshu/FG），
  SageRead 清单 #6 的旧构建问题已不存在。
- **回归**：tests/test_stage1_mineru_split_fail.py（对半递归全恢复 + 单页
  隔离，fake client 模拟云端失败）；tests/test_stage2_toc.py 下标归一 3 断言；
  全测试链绿。
- **jixie MinerU 实证（修复后全通）**：498 页密扫（无文本层）4 次对半递归
  （200→100→50→25 页粒度收敛），**零页跳过**，3627 blocks、145.8 万字符、
  **1591 张图**（同书 VLM 版 390 张——规则引擎图像提取强度的直接证据）；
  QC 无红（黄=前页装饰性空章 + 无印刷目录走形状栈）。
- **表内嵌图对照（用户提问）**：MinerU 表格 HTML 原生保留 rowspan/colspan
  合并单元格与单元格内 <img>（EPUB 533 处表内嵌图）——EPUB/XHTML 完全合法；
  md（GFM 单元格仅行内）与 tex（longtable 无 multirow）侧则拍平为纯文本、
  图片外置为独立插图——格式天花板的诚实降级。VLM 侧按设计拆为邻接图块。
- **状态**：已修复并验证（9.3 挂账转 T11）。

### 病例 046 追记｜FG 两条挂账红的归一修复 + 'III.' 深层根因链（挂账续）

- **'1. Fifty Ways…' 已修复**（红→绿）：正文标题尾随脚注星号 `*` +
  目录侧破折号 vs 正文侧冒号双重失配。`_normalize_title` 新增：尾随
  星号剥除 + 分隔符（冒号/各类破折号）归一为 '-'；`_match_anchor`
  长尾规则的分隔限定同步从 ':' 改为 '-'（方向不变，防过匹配）。
- **长度帽豁免收窄**（`_calibrate_levels` 救援）：>64 字符非标题块的
  全键精确命中豁免长度帽（71 字符随机碰撞不可能），模糊/前缀命中仍受帽
  （CliffsNotes 案由位置闸门兜底）。tests/test_stage2_toc.py 新增
  健康家族前提下的晋升/拦截双断言（64/64 绿）。
- **'III. The Spiritual/…' 仍红——根因链完全查明，修复需裁定**：
  ① 该书四个编分隔页全被 VLM 标成 text；② I./II. 的标题块落在 p10
  印刷目录页，被目录页降格吃掉；③ 目录先验里 I./II. 条目干脆缺失
  （VLM 读目录页漏收）；④ III. 正文块经锚点精确命中+豁免晋升后，
  孤儿编号族判（罗马家族全书无 I./II.）把它降回正文。要救需动
  孤儿罚语义（豁免锚点救援块）或 VLM 目录页条目补收——均属既有语义
  改动，按 AGENTS.md 留待用户裁定。QC 现 42/43，空章 1（已知 cosmetic）。
- **状态**：Fifty Ways 已修复并验证；III. 挂账（根因链存档）。

### 病例 046 再续｜FG 50 分钟"假卡死"——轮询超时无降级

- **现象**：FG 规则版跑了 50+ 分钟看似卡死（对半拆分日志停在 16:23）。
- **根因链**：MinerU 云端当日严重退化（新 token 上午顺、下午龟速）→
  大片必败（state=failed 密度型）+ 小片排队 4-5 分钟 → SDK 轮询
  TimeoutError 走"异常 3 次睡重试"路径（900s×3≈45 分钟无输出假象）→
  仍败则整书终止。同一任务直查云端 API：state=running 且持续推进
  （36/50 → done），证明非我方 bug 亦非限额。
- **修补**：`_extract_once` 对 TimeoutError 不睡重试、立刻上抛
  `_CloudTimeout`；`_extract_chunk` 将超时与 state=failed 同路径对半
  递归/单页跳过。tests/test_stage1_mineru_split_fail.py 加超时降级用例
  （递归树先序调用序列 [30,15,8,7,15,8,7] 证明零重试）。
- **状态**：已修复并验证（测试层）；FG 重跑在剩余五书批量里。

## 病例 047｜MinerU 云退化日的 A/B 对照 + 切片并发互踩 — 七书规则批量

- **用户裁定实验**：换 PaddleOCR 对照同一批书，区分"我们的问题 vs
  MinerU 的问题"。结果决定性：**PaddleOCR izuno 312 页 135s、FG 544 页
  275s，零拆分零失败**；同时段 MinerU 同书大片必败/小片排队数分钟。
  结论：MinerU 4.0 上线期云侧退化（非限额、非我方管线），对半降级
  与超时降级是唯一活路；文档建议用户在 MinerU 抽风日切 PaddleOCR。
- **切片并发互踩**（izuno 1 秒即败怪案根因）：同书两条管线并发写同一
  `_chunks/` 目录，MuPDF save 覆盖被锁旧片 → 'cannot remove file' 直接
  炸 Stage 1。修：切片文件名带进程号（`_chunk_{pid:x}_…`），收尾清理
  只扫本进程切片。
- **七书 MinerU 规则批量终态**（全程对半降级吸收云退化，零页跳过）：
  gaoshu 3 红（公式标题块被引擎合并/缺失）/ qft 3 红（纯公式节标题
  'e+e- → γ → μ+μ-'）+12 空章 / FG 1 红（'III. 幻影合成'——实为目录
  先验合成的正确编分隔页，nav 正常）+18 空章 / hanyu 0 红 /
  must_defend 全绿 / minfa 0 红（79/79 锚定，893 脚注）。
  **对比结论：VLM 结构面全胜（锚定/空章/幻影零），规则图像面全胜
  （jixie 1591 vs 390 图、表内嵌图原汁保留）——双引擎互补成立。**
- **入库**：规则版 Born/gaoshu/qft/FG/hanyu/must_defend/minfa/jixie +
  Paddle 版 FG/izuno 全部导入 dev 实例打「规则」标签（VLM 版在先
  已齐），向量化排队中。
- **状态**：已修复并验证。

## 病例 048｜Tauri GUI 队列快照 + 分章 md 图片链接 — 点「开始」假死 / 章节图全挂

- **现象 A**：GUI 点「开始转换」界面零反应——状态永远「待开始」、无进度条，
  但后台实际跑完全程并产出 EPUB。
- **根因 A**：QueueStore 快照引用永不变——任务对象原地 mutate、`getTasks`
  返回同一数组引用，`useSyncExternalStore` 以 `Object.is` 判定无变化跳过
  重渲染；precheck/pump/事件链全部正常，纯渲染断链。GUI 初建（b30716f）
  即存在的原生缺陷。**修复已进 HEAD（5e6e34d）：emit 时
  `this.snapshot = this.tasks.slice()` 换新引用（gui/src/lib/queue.ts）。
  但 gui/dist 与该时期打包产物均早于修复提交，跑旧构建必复现
  → 须重新构建前端 / 重打应用方送达用户。** 另：该修复被混进标题只讲
  md 图片的提交，message 与 FIXLOG 均未提，本病例补登记。
- **现象 B**：分章 md 打开图片全挂——章节文件在 `chapters/` 子目录，img
  src 沿用包级 `images/…` 写法，相对章节文件解析落空。
- **根因 B**：HTML parts 的 `<img src="images/…">` 按 EPUB 内部布局生成
  （stage3_epub.py），md 导出原样照搬 src，未考虑分章形态下章节沉在
  `chapters/`。
- **修补 B**（stage3_export.py）：`render_unit_md` 增 `img_prefix` 参数，
  分章循环传 `"../"`，index.md 包级不加；`_deliver` 平铺进 `md/` 后
  `../images/` 亦恰好命中 `md/images/`，两种布局同前缀双正确。
- **回归**：tests/test_stage3_export.py 分章图片前缀用例；秦汉史讲义产物
  原地重建验证。**遗留**：该书交付区 `md/` 仍是修复前断链残留（当时验证
  只刷了 `秦汉史讲义_md/` 原始导出、未走 `_deliver`），复用缓存重跑一次
  或手工把 `秦汉史讲义_md/` 刷入 `md/` 即愈。
- **状态**：代码已修复；待重打 GUI 产物送达用户。

## 病例 049｜交付后根级重复清理 + GUI 产物架构说明 — work_dir 兼任交付根的双份产物

- **现象**：每本书目录里根级原始导出（`<书名>.epub/.tex`、`<书名>_md/`、
  根级 `images/`、`cover.jpg`）与 `_deliver` 复制进 `epub/ md/ tex/` 的
  交付副本字节相同 → 同一份产物存两份，目录噪音大（秦汉史讲义实测：
  16MB EPUB 双份）。
- **根因**：work_dir 兼任缓存根与交付根，stage3 把原始导出写进根级，
  `_deliver` 复制（非移动）进格式子目录，根级原件无人回收。
- **修补**（pipeline.py）：
  - `_cleanup_root_exports`（新）：全部格式交付成功后删除根级重复——
    本轮产出的 epub/tex/md 原始导出路径 + 根级 `images/` + `cover.jpg`。
    安全性先证后删：根级 `images/` 由 stage3_export._copy_images 从
    `<engine>/images` 现复制（重跑缓存复用时同路径，无人拿它当输入）、
    `cover.jpg` 由 stage3_epub._extract_cover_image 每次从 PDF 首页
    现渲染、epub/tex/md 由 stage3 现写——缓存复跑全链路不依赖根级文件；
  - 失败方向 = 不动作（铁律 0）：任一格式导出/交付失败（deliver_ok=False）
    直接不清理；只删 work_dir 直系子项（防路径异常误伤他处）；
    单项删除失败仅告警；
  - GUI（gui/src/pages/Convert.tsx + gui/src/lib/strings.ts）：输出目录
    下新增「产物目录长这样」折叠说明（交付三件套 + 缓存布局 +
    「中间产物自动清理」一句）。
- **回归**：tests/test_pipeline_deliver_cleanup.py 新增 6 例（清理发生 /
  交付失败不清理 / 缓存与用户文件不动 / 非直系路径不删 / 单项失败不
  中止）；全套单测绿（test_structure_rescue 65 过、test_stage2_toc
  64/64、test_stage2_vlm 11/11、test_stage3_* / test_stage1_* /
  test_raster_snap / test_llm_thinking / test_pipeline_registry 全 OK；
  GUI vitest 40/40、pnpm build 通过）；秦汉史讲义（秦晖）缓存复跑
  （--engine vlm --skip-mineru --skip-deepseek --format epub,md,tex
  --md-split）：目录终态 = epub/ md/ tex/ vlm/ + structure.json +
  popo_blocks.json，根级重复清零；md/chapters 图片引用 `../images/`
  命中（病例 048 遗留的断链 md/ 一并刷新即愈）；EPUB nav 54 条目
  层级正确、53 图在包；换引擎前的孤儿 mineru/ 经用户同意一并删除。
  GUI 冒烟：dev 实例 CDP 全回路（smoke.pdf 入队 → 点开始 → queued→
  running→done，2 页缓存 10s 跑完，撞名避让 + 清理均按预期）；release
  新构建 CDP 截图验证「产物目录长这样」渲染（_regress/
  case049-release-convert.png）。
  **挂账**：qc_book 报 1 个 orphan 标题（p117「第二章 周秦之变：」
  无目录条目）——structure.json/popo_blocks.json 时间戳未变（Stage 2
  缓存复用），属该书既有结构数据问题，与本次清理无关，留待结构侧排查。
- **状态**：已修复并验证。

## 病例 050｜显示层/参数层诚实化批次 — 引擎名硬编码 hybrid / 再次转换引擎不可见 / 悬停自激抖动 / 进度估算偏快与三等分点误导

- **现象**（四连，均为显示/参数层，不动转换语义）：
  1. headless start 事件 engine 恒为 "hybrid"（pipeline.py 硬编码），GUI 队列
     日志与协议消费方拿到的引擎名是假的；
  2. 「OCR: 强制/自动」日志行对所有引擎打印，但该旗标只有 MinerU 真消费
     （paddleocr/vlm 的 parse() 签名接收但忽略）——VLM 模式下日志谎称读了开关；
  3. 队列卡片无引擎显示，「再次转换」按原选项快照入队但用户看不见用的是
     哪个引擎；
  4. `.lift:hover`/`.btn:hover` 的 `translateY(-1px)` 在边界处自激振荡
     （hover 位移 → 元素脱离指针 → hover 解除 → 回位 → 再 hover）；
  5. 进度条刻度点按阶段数等分（3 阶段→33/66/100），与按预估耗时加权的
     真实阶段跨度不符；MinerU est_s1 按 0.80 s/页（云端健康日口径）偏快约
     2 倍，真实含排队轮询 ≈ 2.0 s/页；headless 爬行固定 0.8%/s 与阶段预估
     无关；detail 字段只进折叠日志，旧 GUI 的常显详情行（「VLM 阅读
     120/549 页」）在新 GUI 缺失。
- **修补**：
  - pipeline.py：`_ocr_log_line`（新）——OCR 行仅 mineru 打印强制/自动，
    其他引擎明示「OCR: 不适用（<引擎显示名> 逐页视觉解析）」；
    `_estimate_stage_seconds`（新，抽出便于单测）——MinerU est_s1 收窄为
    2.0 s/页（注释注明实测口径；VLM/Paddle 不动）；HeadlessProgress 与
    ProgressWindow 的 engine 参数改传真实引擎。
  - progress_headless.py：爬行改按阶段预估时长配速（爬速 = 跨度×90%/est 秒；
    预估缺失/非法回落旧固定爬速，铁律 0）；仅本阶段无真实 fraction 时爬行，
    真实 fraction 到达后显示值向真实值缓动逼近（单调不跳变）；start 事件
    新增 stage_bounds（按预估加权的阶段边界累计百分比）。
  - progress_ui.py：engine 真实化后阶段卡片映射补 vlm 分支（VLM-Structure）。
  - GUI：protocol.ts start 事件补 stage_bounds；queue.ts 任务快照加
    stageBounds/detail；QueueItem 卡片加引擎徽章（engineOf+engineName）与
    常显详情行（事件 detail 字段）；ProgressBar 按 stage_bounds 画刻度点，
    无边界数据不画（不动作）；strings.ts 新增 engineName 映射（ProductCard
    本地 ENGINE_LABEL 收编共用），logStart 与 reconvert toast 带显示名；
    styles.css 去掉 .lift:hover/.btn:hover 的 translateY（保留光晕）。
- **回归**：tests/test_progress_headless.py（7 例：配速/回落/封顶/真实
  fraction 优先不跳变/换阶段恢复爬行/start 事件 engine 与边界）+
  tests/test_pipeline_progress.py（7 例：start 接线 engine≠hybrid×3 引擎、
  OCR 行按引擎、MinerU 2.0 s/页）；全 Python 链 20 文件绿；GUI vitest
  45/45（新增 progress.test.ts 5 例）、pnpm build 过。
  E2E（scripts/cdp_case050_dev_loop.mjs，dev 实例 CDP 9224）：队列卡片
  VLM/MinerU 徽章 ✓；smoke.pdf（vlm 缓存）实跑——日志「解析引擎: vlm /
  OCR: 不适用（VLM 逐页视觉解析）」、logStart「引擎 VLM」、stageBounds
  [62.5, 93.8, 100] 非三等分、详情行随进度更新 ✓；「再次转换」toast
  「已按原选项（VLM）加入队列」✓；截图 _regress/case050-{badges,running,
  done,reconvert-toast}.png 亲读确认。
- **挂账**：① VLM/LLM 直读文字层（文字版 PDF 不走视觉管线）——未做过的
  专题，待立项；②「再次转换」语义（锁定原选项快照 vs 跟随当前设置）——
  本病例只做可见性（徽章+toast），语义留待用户定夺。
  **归因修正（2026-09-20）**：本病例曾把用户复现的「拖放吃到旧选项」归入
  「再次转换」快照语义——该归因被用户复现证伪，真根因为 dev/正式多实例
  共用同一份 settings.json + settingsStore 内存单例分叉（最后写入者胜），
  详见病例 052。
- **状态**：已修复并验证（dev 实例已重启加载全部改动；不打包，发布期另按
  wiki/05 走）。

## 病例 051｜全 GUI 悬停审计 — 050 单点教训通则化（动效铁则 + 静态守卫 + CDP 命中矩形断言）

- **现象**：050 修掉 `.lift:hover`/`.btn:hover` 的 `translateY(-1px)` 自激抖动后，
  用户要求全 GUI 排查同类「动画引起版面激荡」——凡 hover/状态变化触发
  ①位移（命中区域逃离光标）②布局属性变化（顶开兄弟元素）③条件渲染
  新节点撑版面 的，一律改写为「视觉反馈保留、版面零位移」。
- **审计**（styles.css 全量 + tsx 全部 hover:/group-hover:/transition/animate-/
  scale/translate/max-h/w-0 模式 + JS onMouseEnter 钩子）：
  - styles.css:92 `.lift:hover` / :114 `.btn:hover` / :127 `.btn-primary:hover` /
    :134 `.btn-ghost:hover` / :154 `.icon-btn:hover` / :183 `.input:focus` ——
    均为 box-shadow/filter/background/color/border-color，合规（050 已修尽）；
  - styles.css:193 `page-in`（translateY 6px 一次性入场；消费方 .page-enter
    不联动 hover，Select 面板/Tooltip 均为 fixed 覆盖层，无反馈回路）、
    :208 `queue-flash`（box-shadow 脉冲）、:234 `.progress-fill`（数据驱动
    宽度）——保留；
  - App.tsx:50 导航项 `transition-all`（无 hover 样式，折叠为点击驱动）、
    :186 侧栏 `transition-[width]`（点击驱动）；
  - ProductCard.tsx:39 `group-hover:opacity-100`（absolute 覆盖层动作钮，
    只动 opacity）；Select.tsx:88 箭头 rotate（点击）/ :101 fixed 面板 /
    :112+:119 选项 JS hover 仅改 background/boxShadow；
  - Toggle.tsx:29 滑块 translateX（点击驱动 + 轨道内绝对定位）；
    Tooltip.tsx fixed + pointer-events-none；ProgressBar.tsx:26 与
    Library.tsx:160 静态居中 translate（无过渡不参与动画）；
  - QueueItem.tsx:135 展开日志、Convert.tsx:351 details/summary ——
    点击驱动条件渲染，不在禁列。
  **结论：050 之后全库无新增违例，本轮零 app 运行时代码改动。**
- **修补**（通则化与守卫，不含 app 行为变更）：
  - wiki/08 §3 新增「动效铁则」（050 单点 → 通则）：状态样式只许动自身
    视觉（允许/禁止属性清单 + 覆盖层/一次性入场动画豁免 + scale≤1.03
    微放大许可——放大命中区域不会自激）；
  - 新增守卫 `gui/src/lib/__tests__/styles-no-layout-thrash.test.ts`（4 例）：
    styles.css 状态伪类块禁属性黑名单 + 视觉属性白名单 + tsx 状态 variant
    布局工具类黑名单，各带 sanity 断言防解析静默失效。实现注：vitest
    默认把 .css import 吞成空串（?raw/?inline 均失效），css 走 node:fs
    读文件；为此新增 devDependency @types/node（仅类型，运行时零影响）。
- **回归**：GUI vitest 49/49（含新守卫 4 例）、`pnpm build`（tsc+vite）绿；
  E2E `scripts/cdp_case051_hover_audit.mjs`（dev 实例 CDP 9224，真实鼠标
  Input.dispatchMouseEvent）：服役 CSS 状态规则零禁属性 ✓；拖放区
  （.lift 首元素）/队列卡片展开钮（.icon-btn）/「选择目录」（.btn）/
  导航折叠键/导航项 悬停前后 getBoundingClientRect 逐像素一致 ✓；
  悬停光晕确实生效（box-shadow 非 none）✓；050 复现几何（卡片下边缘内
  1px 悬停 500ms 采样 5 次）矩形零抖动 ✓；产物库卡片 group-hover 动作钮
  opacity=1 显现且卡片矩形不变 ✓。截图 _regress/case051-{convert-hover,
  queue-card-hover,queue-edge-hover,nav-before,nav-hover,
  library-card-hover}.png 亲读确认。（插曲：脚本第二跑遭遇活窗口状态
  flake——前一跑结束在产物库页，叠加 pnpm add 后 vite 依赖重优化，断言
  打在错误页面上；已加「reload 后必须落在转换页」门禁，其后稳定 ALL PASS。）
- **挂账**：MinerU 4.0 多格式 + 官方 API 开放 → 规则模式原生多格式输入
  （情报来源：用户转述官方动向；已落档 wiki/07 前景挂账，待其 API 落地、
  用户拍板后立项；与 050 挂账的「VLM/LLM 直读文字层」是两条独立线——
  一个是规则模式输入面，一个是 VLM 模式文字层捷径）。
- **状态**：审计完成，通则与守卫落地并验证（本轮无 app 运行时代码变更，
  dev 实例 1520 所跑即当前源码，CDP reload 复测确认；不打包，发布期另按
  wiki/05 走）。

## 病例 052｜GUI 多实例与产物库批次 — 配置分叉+聚焦重载+起跑汇总 / 扫描污染去污 / 删除记录与忽略名单

- **现象**（三连，均为 GUI/壳层，管线一行不动）：
  1. dev 与正式实例共用同一 identifier（com.booksconverter.app）→ 同一份
     settings.json；settingsStore 是启动时 load 一次的内存单例，无文件监视/
     跨实例同步，保存整对象最后写入者胜——多实例并存时拖放吃到另一实例的
     旧内存（050 挂账②的「再次转换」归因被用户复现证伪，真根因在此）；
     入队即快照选项，但起跑前用户看不见将用哪个引擎；
  2. 产物库 knownDirs = outputDir+scanDirs+historyDirs 全部并行喂
     read_registry + scan_unregistered：用户 outputDir=D:\temp_files 是通用
     临时目录 → 本机自有文档全被扫进「未登记」；queue.ts 每次 done 都
     addHistoryDir → dev 冒烟的 _regress\smoke-out 持久化进共享配置污染
     产物库；
  3. 已登记记录删除只在详情页有入口；未登记条目无移除入口；
     relocate_entry 用 serde 重序列化会丢 RegistryEntry 未声明字段（如
     pipeline.py 写的 dir_name）。
- **修补**：
  - 配置分叉（gui/src-tauri/src/lib.rs）：settings_path debug 构建
    （tauri dev）落 settings.dev.json、release 落 settings.json；
    load_settings 在 dev 文件缺失时一次性继承正式配置（密钥/提供商免重填），
    此后读写互不干扰。
  - 聚焦重载：新 command read_settings_state（mtime+内容）与 existing_dirs；
    settings.ts SettingsStore 记录 lastSyncedJson/fileMtimeMs/lastWriteAt，
    App.tsx window focus → reloadIfChanged()——mtime 相同/自己刚写/内容一致
    均不动；内容变才 migrate 替换；解析失败/读取失败保持内存（铁律 0）。
  - 起跑汇总：queue.ts startAll 预检段后 toast「即将开始 N 个任务：
    MinerU×1、VLM×1」（纯函数 start-summary.ts 抽出供 vitest）。
  - 去污：Library.tsx 登记读取仍走 outputDir+scanDirs+historyDirs
    （read_registry），未登记扫描只喂用户显式 scanDirs（scan_unregistered 加
    exclude 参数）；settings.ts addHistoryDir 拒绝仓库内暂存区
    （isRepoInternalDir：books_converter 段锚定 + _regress/output/.tmp-*
    名单，判不准=放行只少清理）；load 时 historyDirs 剔除仓库内+已不存在
    目录（内存生效，下次保存落盘）。
  - 删除语义：Library.tsx 卡片级「删除记录」（RemoveEntryButton 两段确认，
    文案「只删登记记录，不删产物文件」），详情页入口保留同文案；未登记卡片
    加「不再显示」（EyeOff）→ settings.ignoredPaths（新字段），扫描经
    exclude 过滤；产物库页「已忽略」chips 可逐个恢复。
  - 并发加固（registry.rs）：remove_entry 写回前重读 mtime，读改写窗口被
    动过则重读重试一次，仍冲突报错不动作；RegistryEntry 加
    #[serde(flatten)] extra 防 relocate 重序列化丢字段。
- **回归**：GUI vitest 62/62（新增 case052-settings.test.ts 13 例：
  isRepoInternalDir/prune/migrate ignoredPaths/startSummaryText/聚焦重载
  五态/addHistoryDir 守卫/ignore 增删）；src-tauri cargo test 5/5（新增
  registry.rs 首个 #[cfg(test)] 模块：remove 保留坏行与未命中报错/relocate
  extra 往返/scan exclude+registry 跳过/norm_path 归一）；pnpm build
  （tsc+vite）绿。
  E2E（scripts/cdp_case052_settings_library.mjs，dev 实例 CDP 9224，
  28/28 ALL PASS）：dev 写 settings.dev.json 且 release settings.json
  哈希全程不变 ✓；dev 首跑继承正式配置 ✓；historyDirs 剔除 smoke-out、
  产物库无 temp_files 未登记文档 ✓；外部改写+focus 重载、坏 JSON 保持
  内存 ✓；「不再显示」消失+reload 不复现+chips 恢复 ✓；卡片删除记录后
  ts 消失且产物文件原地不动 ✓；startAll toast 引擎汇总 ✓；addHistoryDir
  拒绝仓库路径 ✓。截图 _regress/case052-{library-clean,unregistered,
  ignored,regcard-hover,regcard-confirm,startall-toast}.png 亲读确认。
- **挂账**：正式实例（release 1.3.9 及以前）里的既有污染（historyDirs
  smoke-out 等）要等下一次发布包加载新代码后由 prune 自动清理；本轮不打包，
  未手改 %APPDATA% 正式配置。未登记条目详情页暂无「不再显示」入口（卡片
  已有，够用；需要时再补）。
- **状态**：已修复并验证（dev 实例已重启加载全部改动；不打包，发布期另按
  wiki/05 走）。

## 病例 053｜产物库纯登记制 — 产品决策（非缺陷）：移除未登记扫描/忽略名单/重新定位

- **决策**（2026-09-19 用户拍板）：「把已经更改路径的旧产物目录扫描进来」
  功能鸡肋、易误判（052 的 temp_files 污染事件即明证），**直接去除**。
  原则：宁缺毋滥——产物库只记录转换器转换结束时登记的那一次路径；用户
  手动删了或挪了位置，是用户自己的行为，工具不负责追踪（显示「丢失」
  徽标即可，该既有行为保留）。
- **移除点**（全链，GUI/Rust 两侧）：
  - registry.rs：`scan_unregistered` command（连同 UnregisteredItem 结构、
    norm_path 归一化、深度 4 层目录遍历）；`relocate_entry` command
    （服务的正是「用户挪了路径帮找回」流程，与本决策直接冲突）；
    read_registry 里只写不读的 seen_files 残骸一并清掉。
    read_registry/remove_entry 保留（登记制唯一数据来源 + 删除记录）；
    RegistryEntry 的 #[serde(flatten)] extra 保留（无害且防丢字段）。
  - lib.rs：两个 command 注册同步移除。
  - settings.ts：Settings.scanDirs/ignoredPaths 字段、ignorePath/
    unignorePath 方法移除；migrate 对旧配置里已持久化的这两个字段静默
    丢弃（加载不炸、下次保存落盘即清；不加 deny 校验也不报错）。
  - Library.tsx：「未登记」区块（卡片+详情+EyeOff「不再显示」）、
    「已忽略」chips、「扫描目录」chips 与添加按钮、详情页「重新定位」
    按钮全部移除；knownDirs 组装简化为纯函数 registryDirsOf(settings)
    = outputDir + historyDirs（新落在 lib/registry.ts，供 vitest 断言）。
  - strings.ts：扫描/忽略/relocate 相关文案 14 键（addScanDir/
    addScanDirTooltip/scanDirs/badgeUnregistered/unregisteredHint/
    relocate/relocateTooltip/toastRelocated/ignoreTooltip/ignoredPaths/
    toastIgnored/toastUnignored，及随区块死亡 refresh/detailTitle/
    size/path/remove）。
- **保留**：删除记录（卡片级+详情页两段确认，052）；「丢失」徽标
  （read_registry 存在性校验照常）；addHistoryDir 仓库内路径排除与
  historyDirs pruning（052）；historyDirs 本身（读的是我们自己写的登记
  文件，与扫描不同）；existing_dirs command（pruneHistoryDirs 仍在用，
  非死代码）；queue.ts 完成时 addHistoryDir（登记数据的唯一入口）。
- **回归**：GUI vitest 66/66（case052-settings.test.ts 删扫描/ignore
  3 例；新增 case053-registry-only.test.ts 6 例：registryDirsOf 纯登记
  组装/schema 无旧字段/migrate 静默丢弃且落盘不带）；src-tauri cargo
  test 4/4（删 scan/relocate/norm_path 3 例，新增 extra 往返不丢字段 +
  read_registry 纯登记制断言）；pnpm build（tsc+vite）绿；cargo check
  零警告。
  E2E（scripts/cdp_case053_registry_only.mjs，杀旧起新后的 dev 实例
  CDP 9224，25/25 ALL PASS）：scan_unregistered/relocate_entry invoke
  报 not found ✓；read_registry 只回登记行（同目录 stray epub 不可见）✓；
  产物库无「未登记」/「已忽略」/「扫描目录」任何痕迹、全部卡片均为
  登记卡 ✓；D:\temp_files 42 个本机 epub/md/tex 零泄漏 ✓；合成丢失
  记录正常显示「丢失」徽标、详情页无「重新定位」✓；删除记录两段确认后
  registry 行删、产物文件原地不动 ✓；外部写入含 scanDirs/ignoredPaths
  的旧配置 + focus 重载不炸、内存已剔除 ✓。截图
  _regress/case053-{library-clean,registry-only,detail-missing,
  remove-confirm,after-remove,final}.png 亲读确认。
- **状态**：已完成并验证（dev 实例已杀旧起新、加载全部改动；不打包，
  发布期另按 wiki/05 走）。wiki/08 §4 已改写为纯登记制语义；wiki/07
  「产物列表数据来源」待明确项就此终结。

## 病例 054｜秦汉史讲义 / MinerU — run_tag 作用域崩溃（047 回归）+ 误导性错误提示 + 队列重试 + 失败提示音

- **现象**（用户 2026-09-20 实测）：秦汉史讲义（90.1MB / 523 页，切 3 片）
  Stage 1 全部解析成功、合并 349,100 字符落盘后，报 Stage 1 失败：
  `name 'run_tag' is not defined`。
- **根因链**：047 给切片文件名加进程号时，`run_tag` 定义在
  `_split_pdf_chunks` 局部作用域（stage1_mineru.py:101），而 `run_mineru`
  的 finally 清理块（:326）引用了它——run_mineru 作用域里没有这个名字。
  小书不建 `_chunks/` 目录不触发；**任何切片大书走到 finally 必炸**，
  即使解析成功、缓存已落盘也报失败。且旧失败提示「请检查: ① 网络连接
  ② API Token ③ PDF 是否损坏」对代码 bug 是误导，用户会空查环境。
- **修补点**：
  - stage1_mineru.py：`run_tag = f"{os.getpid():x}"` 提升到 `run_mineru`
    顶层（finally 与切片共用同一标识，047「只清本进程切片」语义保持）；
    `_split_pdf_chunks` 加可选参数 `run_tag=None`（默认内部自生成，
    单测直连兼容）；顺手删除 :314-318 不可达的重复 return 死代码。
  - pipeline.py：Stage 1 失败提示分两类——`_is_env_error` 判环境类
    （网络/配额/云端：异常类型名/模块名命中 + mineru 重试包装 RuntimeError）
    才走运维清单；**意料外异常改报「疑似程序 bug，请附完整日志反馈」+
    traceback 末 3 帧摘要**（拿不准一律按 bug 报，失败方向=宁可误惊动
    反馈，不误导用户空查环境）。
  - completion_sound.py：按现有模式加 `play_failure_sound()`（素材
    Kenney minimize_008.ogg，经 .venv 自带 soundfile 转 16-bit PCM
    `assets/fail.wav`；`CONVERT_FAIL_SOUND=off` 可关；任何异常静默跳过，
    绝不影响退出码）。接线点（镜像完成音）：pipeline.py PDF 不存在早退 /
    主 try 的 `except SystemExit`（非零码）/ `except Exception` 三处；
    旧 tkinter app.py 的 `book_error` / `fatal` 两处同步。
    KeyboardInterrupt（用户取消）不响。
  - GUI 队列「重试」按钮：QueueItem 对 status=error/cancelled 显示
    RotateCcw icon-btn；`queueStore.retry(id)` 就地重置任务为 queued
    （不新建卡片、入队选项快照原样保留、错误/进度/退出码清零）→ 走
    startAll 标准路径（052 预检/输出目录兜底/引擎汇总照旧生效，预检
    不过重新置 error）；toast「已重新入队」可见反馈。文案进 strings.ts
    （retry/retryTooltip/toastRetry/logRetry）。
  - 连带发现的存量 bug（本病例回归时暴露，一并修复）：stage3_export.py
    `build_units` 的引擎缓存回退循环只查 `is_dir()`——工作目录残留空壳
    `vlm/`（只有 vlm_state.db）时会抢走缓存位，空 content_list 让
    `_body_range` 塌空 → **md/tex 导出只剩前后页**（EPUB 走内存数据
    不受影响）。修复：空壳目录（无 content_list 且无 md）跳过继续找。
- **回归**：
  - tests/test_stage1_mineru_chunk.py +3 例（RunMineruCleanupTest：mock
    MinerU 强制切片路径，断言 finally 不炸/返回 dict 正常/缓存落盘、
    他进程 run_tag 残留切片绝不动、中途崩溃 finally 照常清理且不二次炸）；
  - tests/test_completion_sound.py（新）7 例：失败音文件缺失/off/
    winsound 抛错全静默；pipeline 三处失败接线 mock 断言触发、完成音
    不响；Stage 1 环境类异常走运维清单、NameError 走「疑似程序 bug」
    分类断言；
  - tests/test_stage3_export.py +1 例（空壳引擎目录跳过，build_units
    正文单元不丢）；test_stage3_export 27/27；
  - AGENTS.md 强制链全部 Python 测试绿（含 structure_rescue 65 过 0 挂、
    stage4_translate 7 过 0 挂）；GUI vitest 71/71（新增
    case054-retry.test.ts 5 例：error/cancelled 重试流转、052 预检兼容、
    非终态 no-op、未知 id no-op）；pnpm build（tsc+vite）绿。
  - 真书回归：秦汉史讲义 `--engine mineru --skip-mineru` 缓存复用
    （348,624 字符 / 3612 blocks）全管线 exit 0：EPUB 6880KB（8 章，
    nav 49 条两级嵌套亲读：自序/绪论+4 节/七章各节/余论/版权页）、
    md 382,182 字符、tex 406,518 字符（均含全部七章）、049 根级清理
    正常；qc_book 全绿（🟢 522 页、anchor_hit 47/47、missing_real 0、
    合成/重复/孤儿标题 0、空章 0、脚注 775）。
  - E2E（scripts/cdp_case054_retry.mjs，重启后的 dev 实例 CDP 9224，
    11/11 ALL PASS）：不存在 PDF 合成失败任务 → 卡片置 error、错误文案
    人话化 ✓；「重试」icon-btn 出现 ✓；点击 → toast「已重新入队」+
    状态回 queued → pump 接力重跑 → 再次 error（真重跑非假翻转）✓；
    全程单卡片不新建 ✓。截图 _regress/case054-{error-card,
    retry-button,retried-running,retried-error}.png 亲读确认。
- **状态**：已修复并验证（dev 实例已杀旧起新、加载全部改动；sidecar
  跑仓库根 .venv + pipeline.py 最新源码；不打包，发布期另按 wiki/05 走）。
  wiki/08 提示音段与队列语义已同步。

## 病例 055｜队列卡片 — done 按钮语义：打开 EPUB → 打开文件夹（用户裁定）

- **决策**（2026-09-20 用户拍板）：done 卡片按钮从「打开 EPUB」改为
  「打开文件夹」——打开该书产物文件夹（<输出目录>/<书名>/，内含 epub/
  md/ tex/ 子目录），一键可达全部格式，不再只开单个 epub。
- **改动点**：
  - progress_headless.py `finish()` 加可选参数 `product_dir`（done 事件
    payload 携带；不传则字段缺省，前端走上溯兜底）；progress_ui.py 同名
    方法同步签名（GUI 旧版忽略）。
  - pipeline.py：`pw.finish(..., product_dir=str(output_base / deliver_name))`
    ——传**实际交付目录**而非 work_dir：撞名避让（_unique_book_dir →
    「书名 (N)」）时产物在避让目录里，按钮要开的是有 epub/ md/ tex/ 的
    那个（E2E 实测 smoke (9) 避让路径正确）。
  - protocol.ts done 事件加 `product_dir?: string`；queue.ts 存
    `task.productDir`（缺字段时 `productDirOf` 从 epub_path 上溯两级兜底，
    交付恒为 <work_dir>/epub/<书名>.epub；形态不符返回 undefined 不动作）；
    retry 重置同步清 productDir。
  - QueueItem.tsx：图标 BookCheck → FolderOpen，文案 `S.convert.openFolder`
    （「打开文件夹」），点击 `open_file(productDir ?? epubPath)`（无
    productDir 退回旧行为开 epub；路径不存在走 notify.error 现有模式）。
    strings.ts：`openEpub` 键删除换 `openFolder`（grep 确认零残留引用）。
  - **勘察发现的实弹坑**（lib.rs `open_file`）：该命令对目录经
    `cmd /c start "" <dir>`——探针实测**不弹可见 Explorer 窗口**（进程
    句柄/窗口标题零变化；invoke 返回 Ok 属假成功）。修复：目录改走
    `explorer.exe <dir>` 直开（实测窗口秒开）；文件仍走 cmd start
    （关联程序打开，行为不变）。
- **回归**：tests/test_progress_headless.py +2 例（done 带 product_dir /
  不传时字段缺省）；GUI vitest 75/75（新增 case055-open-folder 4 例：
  product_dir 透传 / epub_path 上溯兜底 / productDirOf 正反斜杠与形态
  不符不动作 / retry 清零）；AGENTS 强制链全部 Python 测试绿；
  pnpm build（tsc+vite）绿。
  E2E（scripts/cdp_case055_open_folder.mjs，重编译后的 dev 实例 CDP 9224，
  7/7 ALL PASS）：真跑 _regress/smoke.pdf（VLM 缓存秒完）→ done 卡片
  按钮文案「打开文件夹」、无「打开 EPUB」残留 ✓；productDir 指向实际
  交付目录（撞名避让 smoke (9)）✓；点击后 Explorer 窗口「smoke (9) -
  文件资源管理器」真实弹出 ✓；无报错通知 ✓。截图 _regress/case055-
  {done-card,after-open}.png 亲读确认。
- **状态**：已完成并验证（dev 实例已重启且 src-tauri 改动经 tauri dev
  自动重编译加载；不打包，发布期另按 wiki/05 走）。wiki/08 队列卡片段
  已同步。

## 病例 056｜TeX 片段被当完整文档直接编译（pdflatex 满屏报错）— 防呆三件套

- **现象**（用户 2026-09-20 报告）：用户设置「完整 TeX 文档」=关 → 产物
  是片段（无导言区，设计如此），但片段文件无任何提示，用户拿它直接
  pdflatex 编译，满屏报错（`! Undefined control sequence \chapter` /
  `Missing \begin{document}` 等——(1)/tex/秦汉史讲义.log 实证）。
- **修补点**：
  - stage3_export.py `export_tex` 片段分支：头部加注释警告块
    （_TEX_FRAGMENT_NOTICE：本文件为片段、不能直接编译、\input 用法、
    开启「完整 TeX 文档」指引；TeX 注释不影响 \input）。
  - 完整文档首行 magic comment `% !TeX program = xelatex`——核查后确认
    三种 preamble（zh/en/ja）本就已带（首行），本轮以测试钉死语义。
  - GUI strings.ts texFullDesc：「关闭则只产片段（可直接 \input）」→
    补「片段不能直接编译」。
  - **编译验证钓出的存量 bug**（export_tex 表格发射器）：单行表（仅
    表头无数据行，韩非子目录实测）`\midrule\relax` 紧跟 `\bottomrule`
    断 \noalign 连锁 → `! Misplaced \noalign`（探针最小复现）；
    空表体省略 \relax（无数据行即无 FG '(' 吞 trim 场景，\relax 本就
    多余），有数据行保留 \relax（FG 防护不回归）。
- **用户书重产**：D:\temp_files\秦汉史讲义（秦晖） (1)\tex\ 下——
  原片段改名保留为 秦汉史讲义.fragment.tex；用 .venv python 直调
  build_units（work_dir=D:\temp_files\秦汉史讲义（秦晖）\，mineru
  缓存 11 单元）+ export_tex(full=True) 重产完整文档 秦汉史讲义.tex
  （406,545 字符，首行 magic comment）。
- **编译验证**（MiKTeX xelatex，两遍 -interaction=nonstopmode
  -halt-on-error）：pass1 exit 0 / 0 错误 / 504 页 / 5.7s；pass2 exit 0 /
  0 错误 / 506 页 / 4.7s（目录落定，PDF 书签 49 条两级嵌套与 EPUB nav
  一致；106 条 Overfull 为排版警告非错误）。aux/toc/log/out 中间文件
  已清理，留 秦汉史讲义.pdf（8.6MB）。
- **回归**：tests/test_stage3_export.py +3 例（完整文档三语言首行
  magic comment / 片段首行注释警告且正文不受影响 / 单行表 \midrule
  不带 \relax 而多行表保留）→ 30/30；AGENTS 强制链全部 Python 测试绿；
  GUI vitest 75/75、pnpm build 绿（本轮 GUI 仅文案，vite HMR 自取，
  dev 实例无需重启，1520 存活确认）。
- **状态**：已修复并验证。wiki/01 产物契约段已同步。

## 病例 057｜产物库 reveal 对目录翻车开「文档」— 按钮语义直义化

- **现象**（用户实测）：产物库详情页目录产物行（md/）的「在文件夹显示」
  按钮点开的是「文档」主文件夹——Explorer 无法 /select 目录，回落默认
  位置。根因：reveal_in_explorer 恒走 `explorer /select,"<path>"`。
- **探针钓出的更大坑**（cdp 探针 A–E 实测）：`explorer /select,"<path>"`
  单参数带引号形态在本机**对文件也翻车**（ASCII/中文路径一律开「文档」）；
  可用形态是 `/select,` 与路径分两个 argv、不引号包裹（E 单参数无引号
  遇路径空格截断也灭）。即旧 reveal 对文件同样是坏的，只是没人按过。
- **修补点**：
  - lib.rs `reveal_in_explorer`：抽出纯决策 `reveal_plan`（路径归一化：
    \\?\ 剥离 + / → \）；目录 → `explorer.exe <dir>` 直开（与 055
    open_file 目录分支行为一致）；文件 → `/select,` 与路径分两个 argv。
    路径不存在照旧报错（失败方向=不动作）。
  - Library.tsx FileRow：目录行不再渲染 reveal 按钮（与 open 等价，
    冗余且原是坏的）；open 按钮 Tooltip 动态化（目录=「打开文件夹」/
    文件=「打开文件」）。决策抽成纯函数 `fileRowActions`（registry.ts）
    供 vitest；strings.ts 旧 `library.open`（语义含糊的「打开」）删除，
    加 openFile/openFolder 两键。
  - 055 的 QueueItem「打开文件夹」走 open_file 目录分支（explorer 直开），
    与本修复语义一致，无冲突（E2E c1 顺带复验）。
- **回归**：cargo test 6/6（新增 reveal_plan 目录直开/文件 /select 两例，
  含 \\?\ 剥离与斜杠归一化断言）；GUI vitest 78/78（新增
  case057-filerow 3 例：目录行单按钮+tooltip 打开文件夹、文件行双按钮+
  tooltip 切换、旧 open 键移除）；pnpm build 绿；Python 侧未动，抽查
  progress_headless/stage3_export/pipeline_registry/completion_sound 全绿。
  E2E（scripts/cdp_case057_reveal_dir.mjs，重编译后的 dev 实例 CDP 9224，
  10/10 ALL PASS）：秦汉史 (1) 详情页 md 行 1 按钮、epub/tex 行 2 按钮 ✓；
  三处 tooltip 文案 ✓；点 md 行 open → Explorer「md - 文件资源管理器」
  窗口真实弹出 ✓；点 epub 行 reveal →「epub - 文件资源管理器」窗口弹出
  （/select 修复生效）✓。截图 _regress/case057-{detail,md-opened,
  epub-revealed}.png 亲读确认。（E2E 窗口证据按 进程Id|标题 对差集——
  同目录复开只聚焦不新增窗口；脚本开场先清残留 Explorer 文件夹窗口。）
- **状态**：已修复并验证（dev 实例已全量重启，含 Rust 重编译；不打包，
  发布期另按 wiki/05 走）。wiki/08 详情页按钮段已同步。

## 病例 058｜检查更新路线审计与补全 + 仓库大扫除（README/Release Notes 重写）

- **审计结论**：更新路线本就基本完整——updater.py 打 GitHub API
  `releases/latest`（Feplus2/Books_Converter，与 git remote 一致），
  tag 数值元组比对，url=该 release html_url（回退 releases 列表页）；
  前端三态内联消息 + toast，「下载地址」经 open_url（仅放行 http/https）。
  **缺口**：检查失败时无任何手动出口（GitHub 不通只能干瞪眼）、update
  态 url 解析缺失时按钮消失、「下载地址」文案语义弱。
- **修补点**（纯前端，Rust/pipeline 不动）：
  - gui/src/lib/updater.ts（新）：`updateResultToMsg` 纯函数——三态消息
    恒带 Releases 链接（成功=直达 tag 页；latest/failed/url 缺失=列表页；
    失败方向=如实提示+给手动出口）+ `RELEASES_URL` 常量。
  - Settings.tsx checkUpdate 改走该纯函数；strings.ts updateDownload
    「下载地址」→「前往 Releases 下载」。
- **CDP E2E 教训（vite 模块孤儿实例）**：dev 实例 HMR 后，动态
  `import("/src/lib/queue.ts")` 会拿到与 App 不同的模块实例（App 的实例
  在 `?t=<ts>` 版本化 URL 上）——E2E 注入的队列任务不渲染。另：直接
  `element.remove()`  React 管理的 toast 节点会 removeChild 崩掉整树。
  规则：CDP 脚本一律从 `performance.getEntriesByType("resource")` 解析
  页面真实模块 URL 再 import；绝不手删 React 管理的 DOM。
  scripts/cdp_case{054,055,057,058}_*.mjs 的 import 路径已同步修正。
- **大扫除**：049–058 全部产物分 4 个主题 commit 落库（管线后端 /
  GUI 前后端 / E2E 脚本 / FIXLOG+wiki+AGENTS）；.gitignore 防线抽查
  （.env/gui_settings.json/_regress/_batch_logs/output/dist/target 等
  全部正确排除）。未 push、未打 tag、version.py 未动。
- **文书**：README.md 全量重写（新架构三引擎/产物契约/GUI 配图
  docs/images/{convert,library}.png/安装使用/质量文化）；
  RELEASE_NOTES.md 新建，v1.4.0 草稿节（未发布）。
- **回归**：GUI vitest 82/82（新增 case058-update 4 例：三态+url 兜底）；
  pnpm build 绿；cargo test 6/6（本轮 Rust 未动）；Python 侧未动。
  CDP 实测：设置页点「检查更新」真打 GitHub 返回「当前已是最新版本」，
  「前往 Releases 下载」按钮在场。截图 _regress/case058-{settings-before,
  settings-update,about-section}.png。
- **状态**：已完成并验证（dev 实例 1520/9224 存活，前端经 vite HMR 自取）。

## 病例 059｜提示音设置简化为单开关（用户裁定）+ README 致谢/配图 + v2.0.0

- **决策**（2026-09-20 用户拍板）：提示音不要试听、不要完成/失败分开
  控制——一个开关，开=完成+失败都响，关=都静音。
- **修补点**：
  - settings.ts `buildEnv`：`!s.sound` 时同时注入 CONVERT_COMPLETE_SOUND
    =off 与 CONVERT_FAIL_SOUND=off（CLI 侧双 env 独立语义不动）；
    settings schema 本就只有单一 `sound` 字段（`?? true` 容忍旧配置）。
  - Settings.tsx：提示音行移除试听按钮与 previewSound 函数，简化为
    label + 说明 + 单 Toggle；strings.ts groupSound=提示音 /
    soundLabel=转换提示音 / soundDesc=开：完成与失败都响；关：全部静音
    （soundPreview 键删除，Play 图标 import 清理）。
  - lib.rs：`read_complete_sound` command 及其注册删除（前端引用已随
    试听按钮移除，死代码清零）。
- **同轮文书**：
  - README 致谢节扩写为四层（解析服务/灵感与代码/开源组件/素材）——
    溯源确认字号聚类（bbox 高度 CV 聚类）确在使用，灵感署名 pdf-craft
    （AGPL，按思想重写，stage2_common.py:1474 + 病例 010）；Kenney
    Interface Sounds（CC0）双提示音素材署名；SageRead 移植/同源项署名。
  - README 配图换用户指定双主题截图（docs/images/convert-{dark,light}.png，
    旧 convert.png/library.png git rm）。
  - 版本号直升 v2.0.0：version.py、gui/package.json、
    gui/src-tauri/tauri.conf.json、gui/src-tauri/Cargo.toml、
    Settings.tsx APP_VERSION 五处同步；RELEASE_NOTES.md 草稿节标题
    v1.4.0 → v2.0.0（未发布，不 push/不 tag/不发 release）。
- **回归**：GUI vitest 82/82（settings-env 提示音用例改双 env 断言）；
  pnpm build 绿；cargo test 6/6。CDP（scripts/cdp_case059_sound_toggle.mjs，
  重编译后的 dev 实例，5/5 ALL PASS）：行 label=转换提示音、说明文案
  在场、无「试听」残留、行内零 icon-btn、开关写入生效并还原 ✓；截图
  _regress/case059-{sound-row,sound-row2}.png（版本行 v2.0.0 同框亲读）。
- **状态**：已修复并验证（dev 实例经 tauri dev 自动重编译 v2.0.0 加载；
  不发版）。wiki/08 提示音段已同步。

## 病例 060｜Tauri sidecar 发布机制落地（M4 兑现）+ err_msg 透传（吸收 PR#2）

- **背景**：sidecar.rs 原只会拉编译期锁定的仓库 .venv + pipeline.py——
  打包出去的 GUI 在用户机上无法转换（发版真缺口，059 前夜报告）。
- **修补点**：
  - sidecar.rs：`resolve_pipeline` 双模式纯决策（`resolve_pipeline_in`
    注入 exe 目录/仓库根可单测）——主 exe 旁有 `books_converter.exe` →
    发布模式直拉（透传 `<pdf> <args…> --headless`，事件协议不变）；
    否则回退开发模式（仓库 .venv + pipeline.py）；两者都无 → 明确报错
    不动作。`BC_FORCE_DEV_PIPELINE=1` 强制开发模式（tauri dev 会把
    externalBin 拷进 target/debug，不强制则 dev 静默跑旧 exe——「你跑的
    是旧实例」变体；dev 验收实例启动必带）。进程装配抽 `spawn_with`
    共用（参数/cwd/env 注入/管道/NO_WINDOW）。
  - lib.rs：`open_task_log` 发布模式改落 `%APPDATA%\com.booksconverter.
    app\logs\`（原编译期仓库路径在用户机上 create_dir_all 会污染同盘符
    目录）；`check_update` 发布模式直拉 sidecar exe `--check-update`。
  - tauri.conf.json：`bundle.externalBin = ["binaries/books_converter"]`
    （字段在 bundle 下，放错 app 下 build script 直接拒编——纠正过一次）；
    实体 `gui/src-tauri/binaries/books_converter-x86_64-pc-windows-msvc.exe`
    （PyInstaller 产物改名副本；binaries/ 已入 .gitignore 不入库）。
  - stage1_mineru.py：`_cloud_err_detail`（新）——云端 state=failed 日志
    透出 SDK `err_code`/`error`（err_msg）字段（MinerU SDK 字段名经
    .venv 包源码 client.py:137-145 核实；没有就不动作）。吸收 PR#2
    思想，不拣其代码（其 base 是 046/047 重写前的旧失败模型）。
- **沙盒实测**（`_regress/case060-sandbox/`，zip 结构解到仓库外）：
  `Books_Converter\Books Converter.exe`（主程序，带空格——Windows 大小写
  不敏感，与 books_converter.exe 同名互覆踩过一次）+ `books_converter.exe`
  双文件；kimi-cu 驱动原生文件对话框选入 smoke.pdf，CDP 点开始转换 →
  done（8s）→ `D:\temp_files\smoke\epub\smoke.epub` 落盘；**发布模式
  铁证**：任务日志落 `%APPDATA%\com.booksconverter.app\logs\
  gui-smoke-*.log`（release-only 分支）。截图 _regress/case060-
  sandbox-done.png（done 卡片：smoke/MinerU/完成/100%/打开文件夹）。
  WebView2 调试坑：同一 user-data-folder 共享浏览器进程会吃掉后启动
  实例的 CDP 参数，沙盒实例须设 `WEBVIEW2_USER_DATA_FOLDER` 隔开
  （launch-cdp.bat 留存于沙盒目录）。
- **dist/ 产物**：`books_converter-cli-v2.0.0-win64.zip`（61.5MB）、
  `Books_Converter-v2.0.0-win64.zip`（65.3MB 绿色包，双 exe）、
  `Books Converter_2.0.0_x64-setup.exe`（65.1MB NSIS）、
  `Books Converter_2.0.0_x64_en-US.msi`（65.7MB）。
  安装包内嵌 sidecar 未字节级抽验（本机无 7z/lessmsi），依赖 Tauri
  externalBin 约定 + 绿色 zip 同构布局已过沙盒。
- **回归**：cargo test 9/9（新增 resolve_pipeline_in 三分支 3 例）；
  tests/test_stage1_mineru_split_fail.py +2 例（err_detail 字段形态 /
  单页失败日志带 err_code/err_msg）→ 5/5；AGENTS 强制链 Python 全绿；
  GUI vitest 82/82；pnpm build 绿。dev 实例（BC_FORCE_DEV_PIPELINE=1 +
  CDP 9224）重启加载全部改动。
- **状态**：已修复并验证。wiki/05 新增「Tauri GUI 发布链」段、wiki/08
  M4 标记落地、RELEASE_NOTES 升级提示改写实至发布物、README 快速开始
  对齐绿色 zip 形态。不 push、不 tag、不发 release。

## 病例 061｜Solid State Physics / 系统层+GUI — 翻译选项三路丢失（选了翻译产出原文）

- **现象**：生产端（v2.0.0 安装版）勾了「翻译 + 导出语言自动」，产物全英文，
  日志无 Stage 4；登记处 `translate: null`。
- **根因链**（三个独立问题叠加，前两个任何一个都足以致病）：
  1. **GUI 队列快照失联**：`queue.ts add()` 入队即冻结 `options` 副本，
     之后在转换页拨的开关只写 `settings.defaults`，不回传已入队任务；
     队列卡片也不显示各任务生效选项。用户拖入 PDF 后才开翻译 →
     `buildCliArgs` 拿不到 → pipeline 收到的 start 事件 `translate:false`
     + `stage_bounds` 3 段（`%APPDATA%\com.booksconverter.app\logs\
     gui-Solid_State_Physics_*-1790427240.log` 铁证；settings.json 里
     defaults.translate=true 证明用户确实选了）。
  2. **导出层译文解包错位**：`stage4_translate` 落盘 translations.json 为
     嵌套 `{"translations": {…}, "glossary": {…}}`，而
     `stage3_export.build_units` 按平铺 `{key: 译文}` 直读 → 全字典查询
     永不命中 → `_translation_of` 回退原文。EPUB 走内存内层字典不受影响
     ——所以即便 --translate 到位，也只会出现「EPUB 有译文、md/tex 全
     原文」的半翻译产物。测试夹具按平铺写，与真实落盘异构，一直没暴露。
  3. **分章导出不清旧章**：`export_markdown` split 模式只写不扫，两次导出
     间章题变化（原文↔译文）→ 新旧章文件混排（实测 trans 目录里
     `36-32_Electron_Interactions…md` 与 `36-32_电子相互作用与磁结构.md`
     并存）。
- **修补**：
  - stage3_export.py `build_units`：translations.json 嵌套/平铺两形兼容
    （取不出内层按平铺用，再不中回退原文——失败方向=不译，绝不错配）；
  - stage3_export.py `export_markdown`：split 模式 chapters/ 整目录清写；
  - stage3_epub.py `_translation_of`：增整串 source_id 键（置于 rsplit
    尾段键之前，stage4 键恒为 content_list 索引，无误配面）。
  - gui/src/lib/settings.ts `buildCliArgs`：`--export-lang` 移出 tex 分支，
    formats 含 md 或 tex 且非 auto 即下发（export_lang 对 md/tex 同口径，
    原嵌套只选 md 时静默丢开关）；Convert.tsx「导出语言」控件同口径改为
    选 md 或 tex 即显示（原仅 tex）。
  - gui/src/lib/queue.ts 队列选项语义（用户裁定 061）：**任务未点火前跟随
    settings.defaults，起跑瞬间（pump）定稿写回 task.options 锁死**；
    「再次转换」入队 optionsPinned=true 钉死重放登记选项（Library.tsx）。
    startAll 预检/引擎汇总改按 effectiveOptions 取值；输出目录兜底移入
    pump（各任务起跑瞬间执行）；QueueItem 对未点火任务显示将生效的引擎。
    副作用：startAll→pump 去掉了兜底 await，retry 后同步点火（054 测试
    时序断言已按新时序校准）。
- **回归**：tests/test_stage3_export.py +3 例（嵌套形态译文进 trans 产物/
  平铺整 sid 键命中/chapters 清写）→ 32/32；AGENTS 强制链 Python 全绿；
  GUI vitest 86/86（settings-env +1 例：md-only 非 auto 也下发
  --export-lang，epub-only 不下发；case061-live-options +3 例：起跑取
  当下 defaults/钉死不跟随/后续车各自起跑取值；case054 时序校准）、
  tsc 绿。
  真书 Solid State Physics（848 页 mineru 缓存）：8114 条全译（含 36 条
  断点续翻补漏），`export_lang=both` 双出 41+41 章，读产物验收——中文章
  题/译文正文/公式编号 (20.1)/脚注锚 [^1] 俱全，原文套纯英文；双语 zip
  96.3MB 交付。structure.json 已按 pipeline 同口径回填 title=固态物理学、
  language=zh（原档备份 structure.json.bak-pre-translate）。
- **状态**：已全部修复并验证（导出层 + --export-lang 嵌套 + 队列语义，
  语义方案经用户裁定：未点火任务按当下设置执行，起跑即锁死）。

## 病例 062｜Born a Crime / 系统层+GUI — 双出语义塌方：md 平铺互覆、EPUB 无双出、命名失锚

- **现象**（用户实机报告）：开翻译 + 三格式 + 分章 md + 导出语言双出，
  交付目录 `md/` 里只剩译文一套；EPUB 只有译文版；tex 两本但译文沿用
  英文书名（而 EPUB 是中文书名）；导出语言开关只在选 tex 时出现，
  EPUB 无此选项。
- **根因链**（四处）：
  1. 交付层 `_deliver` 把目录型产物**平铺**进 `md/`——双出时两个 bundle
     （原文/译文）先后平铺互覆，后者吃掉前者的 index.md/chapters，登记处
     出现 `"md": [md, md]` 同径两条；
  2. EPUB 根本不接 export_lang：`generate_epub` 单次调用，无双出概念；
  3. 文件名锚定错乱：pipeline Stage 4 把 `metadata.title` 原地改写成
     译名且**不落盘**，EPUB（内存结构）用译名、export_book（重读磁盘）
     用原名 → 同书三格式命名各说各话；
  4. GUI「导出语言」按格式门控（原仅 tex，061 后 md/tex），用户预期
     它对 EPUB 同样生效。
- **修补**（命名口径用户裁定：**原文恒 `<书名>` 直出，译文恒带语言后缀**
  zh→_cn / ja→_jp / en→_en，文件名一律以原文书名为基准）：
  - stage3_epub.py `generate_epub`：新增 `stem` 文件名覆写参数；
  - pipeline.py：Stage 4 不再改写 `metadata.title`，译名存 `title_zh`
    并 `save_structure` 落盘；EPUB 按 export_lang 双出（译文侧用
    meta_t 覆写展示标题/语言）；`_deliver` 多目录产物按 bundle 名分仓
    （单产物照旧平铺，兼容 v2.0.0 布局）；`--export-lang` help 同步；
  - stage3_export.py：`export_book` 新增 `trans_lang`，命名统一切到
    原书名+后缀；`build_units` 新增 `zh_override`——译文标点按目标
    语言定，与原文语言解耦（原先把 metadata.language 改成 zh 的副作用
    一并消除）；
  - GUI：「导出语言」移到「翻译」开关下（开翻译即显示，与格式无关）；
    `buildCliArgs` 改为 `translate && 非 auto` 即下发，不再按格式门控。
- **回归**：tests/test_stage3_export.py 命名断言全量切新口径 +1 例
  （双出分章两命名 bundle）→ 33/33；AGENTS 强制链 Python 全绿；
  GUI vitest 86/86（settings-env 改写：跟翻译开关走、epub-only 也下发）、
  tsc 绿。**真书端到端**（Born a Crime，431 页，--skip-mineru
  --skip-deepseek --translate zh 缓存续翻）：交付树 = epub/原文.epub +
  原文_cn.epub、md/<书名>_md/ + <书名>_cn_md/、tex 双份；读产物——
  原文 EPUB 英文 nav/正文，译文 EPUB 中文 nav（生来有罪：南非童年故事/
  第一部分/奔跑）/中文正文，md 两 bundle 章节语种各自正确；QC 🟢。
- **状态**：已修复并验证，已随 **v2.0.1** 发布（GitHub Release 四件产物 +
  腾讯 COS 镜像同步 workflow 跑绿；sidecar 与安装包内嵌管线一致性经
  sha256 核验）。

## 病例 063｜模型视觉表 / GUI — Kimi K3.1 Pro 视觉能力同步
- **现象**：SageRead 接入 Kimi K3.1 Pro 后，BC 视觉表仍止于 K3，
  新模型的官方视觉能力尚未同步；不能把“未收录默认放行”误当成已核实的显式入表。
- **根因链**：新模型发布 → 官方 K3.1 Pro 指南确认文本/图片/视频输入，
  图片可用 base64 或 `ms://` 文件引用 → BC 精确型号表缺该行。
- **修补点**：`gui/src/lib/vision-map.ts` 的 `MODEL_VISION` 增加
  `kimi-k3.1-pro: true`，头注更新至 2026-10-25；wiki/08 同步来源与边界。
  仅放行既有图片输入，不新增视频转换入口；Kimi 不在 `vlm_client.py`
  的端点级思考启发式覆盖范围内，不凭空添加思考映射。
- **回归**：SageRead `maps-sync-check` 先复现 `BC 缺失行: kimi-k3.1-pro`，
  恢复显式行后通过（296 行）；GUI `tsc --noEmit` + vitest 86/86；
  AGENTS 十项 Python 测试以 `PYTHONIOENCODING=utf-8` 全部通过（原 GBK
  控制台无法输出 ✓，是编码问题，未改测试或生产代码）。
  `_regress/followup-k31/` 四本暂存书以已有 Stage 1/2 缓存重跑并亲读
  EPUB 目录/章首；`Born a Crime` QC 绿。`feeling_great` 1 条、
  `izuno` 3 条目录未锚标题与原始缓存完全一致，属既有结构缺口，
  不在本次视觉表修改中顺手修补；没有宣称真书 QC 全绿。
- **状态**：视觉表同步与 GUI 验证完成；BC 的 Kimi 实网图片调用未验证。
  真书既有 QC 红灯保留说明；未 commit、push 或发版。

## 病例 064｜Stage 1 / GUI — 接入 Unlimited-OCR 2 云 API 引擎
- **需求**：调研确认百度智能云「文档解析（Unlimited-OCR）」API 可用（文档 2026-10-27 已写“基于最新文心 Unlimited-OCR 2”），用户拍板“优先 API”：新增 Stage 1 引擎 `unlimited_ocr`，与 MinerU / PaddleOCR / VLM 并列。
- **根因链 / 接入面**：Stage 1 已有 OcrProvider 注册表（`ocr_provider.py`），但该 API 是异步任务形态（提交→轮询→下载 JSON），且结果 JSON 的 bbox 是页面像素坐标（`pages[].meta.page_width/page_height` 归一化）、标题层级在 `sub_type: title_N`、图片是 `data_url`、表格是 `table_html`；与 MinerU 风格 `content_list` 契约存在字段差异，不能直接复用。
- **修补点**：
  - 新增 `stage1_unlimited_ocr.py`：token→提交（file_data base64）→轮询→下载 `parse_result`；按 500 页 / 35MB 双天花板复用 `stage1_mineru._split_pdf_chunks` 分片；layouts/tables/images → content_list（title/LEVEL、table_html、data_url 落盘、图注绑定、header/footer/page_number/page_footnote/equation）；页数不一致直接报错（失败方向=不动作）。
  - `config.py`：UNLIMITED_OCR_AK/SK/API_URL/TIMEOUT/POLL_INTERVAL；`.env.example` 同步。
  - `ocr_provider.py` `_BUILTIN` 注册；`pipeline.py` 显示名/OCR 日志/时长预估；`books_converter_cli.spec` hiddenimports。
  - GUI：`settings.ts`（AK/SK + env 映射）、`Settings.tsx`（AK/SK 输入）、`Convert.tsx`（引擎选项，AK+SK 缺一不可选）、`precheck.ts`、`strings.ts`、`reconvert.ts`、`protocol.ts`，配套 vitest。
- **回归证据**：`tests/test_stage1_unlimited_ocr.py` **15/15**（mock 无网络：契约映射/分片偏移/页数不一致/错误码/凭据缺失/图注绑定）；AGENTS 十项既有测试 + 新测试以 `PYTHONIOENCODING=utf-8` 全部通过（11 个文件 exit=0）；GUI `pnpm vitest` **95/95**、`tsc --noEmit` 0、`vite build` 0。**真书联调未做**：本机无百度智能云 AK/SK。
- **状态**：代码完成待联调（挂账：真书 A/B + QC + 亲读产物；托管 API 返回的 footnote 类型需实测确认）。未 commit、push 或发版。

## 病例 065｜八次危机 / Stage2 结构 — 篇标题掉级 + 页眉幻影篇题（exam P1）

- **现象**：金标 p251 是篇分隔页（heading L1 "第二部分" + L2 副题），管线 p251 的"第二部分"是
  `type=text level=-1`（没成标题）；全书唯一的"第二部分"标题出现在 p254（`title L1`，
  `source_label=header`）。exam 题 baci-toc-043 expected 251 found [254] fail；成品 EPUB nav 的篇节点挂在 p254。
- **根因链**（2026-10-29 只读调查，复现脚本 `_regress/_scratch/rc-stage2/repro_evidence.py`）：
  ① Stage1 PaddleOCR 丢印刷目录 p31 首行"第二部分 关于…研究的"（`paddleocr/baci.md:390` 只剩
  "简报和会议记录选辑"）→ `structure.json toc_entries[41]={"text":"简报和会议记录选辑","level":1,"page":null}`；
  `_build_anchors` 无"第二部分"/副题锚点，实测 `_match_anchor` 均 None。
  ② p251 `content_list[1904]` 是纯 text（无 text_level），不在 DeepSeek 标题首票候选
  （`popo/inference.py:261-269` 只收 title 型）；stage2 唯一 text→title 通道是锚点救援
  （`stage2_common.py:907-937`），无锚 = 不动作。
  ③ p254 运行头 `content_list[1915]`（type=header，bbox y2≈0.071）被 `popo/convert.py:146-163`
  的 `_PART_HEADER` 分支 emit 成 title（:157-158）；DeepSeek 首票 L1，无锚可矫正，现有运行头收敛
  （`stage2_common.py:1086-1104`）因"同文更早 title"不存在而不触发 → 幻影篇节点。
  结论：**不是 stage2 合成/锚点救援产物**，而是金标 p254 `running_head` 同串文本被 convert 抬成标题。
- **修补点（候选，待用户批准）**：
  - P1-A（低风险，显示/类型恢复层）`popo/convert.py` header 分支：`_PART_HEADER` 命中且
    `bbox[3] <= 0.10`（运行头带）→ skip，不产 title 也不产 text。失效方向 = 不动作。
  - P1-B（改锚点语义，需 G4 批准）`_calibrate_levels` 调用前补"截断 L1 锚点"：对 level 为顶层且
    `page is None` 的目录条目，若存在 part 形状、文本以条目键结尾的合法 header 块，则补一条同层
    `page=None` 锚点，仅传给校准、不写回 structure.json；补不到不动作。
  - 模拟（repro D/E、F）：P1-A 移除 p36/p254 两个运行头 title；P1-B 使 p251 升 title L1 并富化全题、
    p254 幻影由运行头收敛降为 text。
- **回归**：实现后走 AGENTS.md 强制验证链；exam 期望 baci-toc-043 fail→pass 且 toc_broken 为空；亲读 nav。
- **状态**：根因已定位（2026-10-29）；**2026-10-30 产物层修复（BCA 第一场 bca-live-001）**：副本上已用 BCA 工具修好（p251 晋升篇题 + p254 幻影移除 + toc 补全）；**2026-10-31 规则层补丁 R2 + P1-B' 已实现并真书验证：** `popo/convert.py` header 几何分类（P1-A 页顶篇形状 skip / 重复运行头整类 skip / P2-A 正文位 header 不参与首现去重）+ `stage2_common._rescue_truncated_part_titles`（截断篇题救援）+ `_calibrate_levels` 正文位 header 豁免位置闸门；单测 `test_convert_rules.py` 13 + `test_stage2_rules_p2b_p1b.py` 7 绿；**baci 规则重跑 exam.compare=IMPROVED：toc-043 fail→pass、toc_pass 69→71/71、0 变坏**。

## 病例 066｜八次危机 / Stage2 结构 — 正文位节标题"引言"被吞（exam P2）

- **现象**：金标 p253 首块是 text "引言"（running_head 也是"引言"）；管线 p253 首块直接是
  "以下文字是…"，全库无 p253 的"引言"块。exam 题 baci-toc-044 expected 253 found [35] fail。
- **根因链**：
  ① PaddleOCR 把正文位真节标题"引言"标成 header：`content_list[1907]`=
  `{"type":"header","page_idx":252,"text":"引言","bbox":[142,101,230,131]}`（y1=0.101，与 p35 的
  真节标题同形；不是 y1≈53 的运行头）。
  ② `popo/convert.py:146-163` 对 header 按"全书每种文本首现"记忆：p35 的 `content_list[204]`
  已消费"引言"，p253 整块被丢（实测 291 个 header / 16 种唯一文本 / 丢 275，
  **y2>0.10 被丢的只有 p253 这一条**）。
  ③ 即便块存在：`_calibrate_levels` 锚点救援会升 title L2，但 `_dedup_anchored_titles`
  （`stage2_common.py:1543-1610`）按归一化锚点文本分组，会把它当 p35 的同一目录条目降回 text（模拟 demoted=1）。
- **修补点（候选，需用户批准：改既有去重语义）**：
  - P2-A（低风险）`popo/convert.py` 同一 header 分支：`bbox[3] > 0.10`（正文位）的 header
    一律 `emit("text")`、不参与首现去重（仍记入 seen）；失效方向 = 不动作。
  - P2-B `_dedup_anchored_titles`：按锚点文本分组后，再按扫描页团簇（相邻页差 ≤8，与既有锚点
    位置闸门 ±8 同口径）细分；单元素团簇不动作；团簇内仍用原"目录序三明治一致性"择优。
    失效方向 = 分不清就不合并（保留标题，不删内容）。
  - 模拟（repro F）：两条"引言"均保留 title L2；本书记录其余 47 个锚点组无多块，不受影响。
- **回归**：需补单测（重名节标题正反例）+ 真书回归（有重名节标题的书）+ exam 期望 baci-toc-044 fail→pass。
- **状态**：根因已定位（2026-10-29）；**2026-10-30 产物层修复（BCA 第二场 bca-live-002）**：副本上用 popo_insert 从 Stage1 原样补回 p253『引言』块，exam toc-044 pass；**2026-10-31 规则层补丁 R2 + P2-B 已实现并真书验证：** P2-A 正文位 header 一律 emit text、不参与首现去重；P2-B `_dedup_anchored_titles` 按扫描页团簇细分去重（跨章重名真标题不互杀；level 不同/锚点无页码沿用旧法）；baci 规则重跑 exam.compare=IMPROVED：toc-044 fail→pass、toc-005 不回归、toc_pass 71/71、0 变坏。

## 病例 067｜八次危机 / 必须保卫社会 / Stage3 — EPUB 残留脚注上标（exam P3）

- **现象**：最终 EPUB 里 `$^{①}$`（baci chapter_009）/ 裸 `^{26}`（defend front_04、back_00）残留。
- **根因链**（2026-10-29 只读调查，脚本 `_regress/_scratch/rc-epub/`）：
  - P3a baci：残留不在正文（正文 h2 已是 `<sup>①</sup>`），而在 `<head><title>`、nav.xhtml 链接文本、
    以及 md/tex 的标题。链：popo_blocks p277 title 含 `$^{①}$` → `_render_popo_body`
    （`stage3_epub.py:1231-1241`）display 只剥 HTML 标签 → `_emit_popo_body` 把 raw title 交给 ebooklib
    （`EpubHtml(title=)` :1415-1417、`Section/Link` :1431/1435）→ nav/ncx 残留；
    `stage3_export.py:426/428、560/563` 的 md/tex 标题同源 raw。次级缺口：标题块不走
    `claim_footnotes`，①不是 noteref。
  - P3b defend：裸 `^{26}` 来自 Stage1（`defend_content_list.json` idx=169/1734）；stage3 只有认
    `$^{...}$` 的 `_LATEX_SUP`（`stage3_epub.py:37,120-122`），前后页渲染（:637-658）与正文渲染
    （:1072-1076）都不认裸形态。且这两处是文末尾注（26 的注文在正文 p163），按页配对无锚，**不许造悬空链接**。
- **修补点（候选）**：
  - P3a 新增纯函数 `_display_title()`（`_LATEX_SUP` → 去标记、剥 HTML；不中即原样），替换
    `<title>`/nav/ncx/分隔页的 title 实参；md/tex 标题改用同一 display 字段。失效方向 = 原串返回。
  - P3b 扩 `_convert_latex_sup`：`_LATEX_SUP` 之后按 `_MATH_SPAN` 分奇偶段，只在非数学段把
    `^{数字1-3/单字母/圈码/*†‡}` 转 `<sup>`；非白名单、数学区、转义 $ 混排切分存疑 → 不改。
    **只转 <sup>，不造悬空 noteref。**
- **回归**：exam 的 2 条 epub_residue 期望清零；md/tex/EPUB nav 抽样亲读；补单测（白名单/数学区/混排）。
- **状态**：**已修复并验证（2026-10-30 第三阶段源码修复，stage3-render-consistency）**：新增共享 `_display_title()`（`$^{①}$`→①、白名单裸 `^{26}`→26、剥 HTML；数学区/转义混排原样）供 EPUB `<title>`/nav/ncx 与 md/tex 标题共用（P3a）；`_convert_latex_sup` 扩裸上标白名单（P3b）。回归：`tests/test_stage3_render_consistency.py` 18 例 + 真书 baci/defend（EPUB epub_residue 1→0 / 2→0，无新增嫌疑、召回不变）。产物层取证见 bca-live-002/ESCALATIONS.md。

## 病例 068｜Born a Crime / Stage1-2 入口 — EPUB 残留转义美元 `\$`

- **现象**：最终 EPUB chapter_017 出现 `around \$3`（应为 `around $3`）；exam 记 escaped_dollar。
  同源第二处（exam 未覆盖）：chapter_018 的 `\_`。
- **根因链**：
  ① 来源是 MinerU 云原始输出：`_regress/night-batch/born/mineru/born_content_list.json`
  idx=1220（page_idx=268）text 即 "…around \$3…"；idx=1391（page_idx=308）="…who \_”…"。
  ② `stage1_mineru.py:276-286` 原样收块；`popo/convert.py:91-96` 的 `emit()` 对 text 原样
  `content.strip()`，无 Markdown 反转义 → popo_blocks p269/p309 带着工件。
  ③ stage3 的 `_mathmlify` 只处理成对 `$…$`，孤立 `\$` 落到 `<p>` 字面显示。
  参照：PaddleOCR 引擎有 `_MD_ESCAPE_RE`（`stage1_paddleocr.py:306-309`）在数学区外解转义，但字符集不含 $；
  MinerU 路径完全没有这一层。
- **修补点（候选）**：`popo/convert.py` 新增 `_unescape_md(text)`，在 `emit()` 对 str content 套用：
  无 `\$`/`\_` → 原样；去掉 `\$` 后仍有未转义 `$`（可能数学区）→ 原样；否则 `\$→$`、`\_→_`。
  失效方向 = 混排拿不准原样保留（不破坏 LaTeX）。`--skip-mineru` 复用 Stage1 缓存重跑 Stage2+3 即可验证。
- **回归**：exam born escaped_dollar 期望清零；born 重跑后亲读 chapter_017/018；补单测（纯转义/混排/数学区）。
- **状态**：根因已定位（2026-10-29）；**2026-10-30 产物层修复（BCA 第二场 bca-live-002）**：副本上用 popo_unescape 机械反转义 2 处，exam escaped_dollar 清零；**2026-10-31 规则层补丁 R1 已实现：`popo/convert.py` 新增 `_unescape_md`（保守、混排/数学区原样）**；`tests/test_convert_rules.py` 13 例绿；**真书回归（born --skip-mineru + exam escaped_dollar）待做**。

## 病例 069｜八次危机 / 必须保卫社会 / Stage3 — EPUB 前页脚注内容整块丢失（新发现 P5）

- **现象**：EPUB 前言/序言（front_matter）里的 `page_footnote` 注文全部缺失：baci 7 条
  （p9/10/12/15/16/17/18）、defend 8 条（p7-10 的注 1-8）。同批 md/tex 导出里这些注文**存在**，
  EPUB 与 md/tex 不一致 → 真实内容丢失（违反"内容永不丢"不变量）。
- **根因链**：EPUB 前后页走 `_render_pages_html` → `_render_block_to_html`，其中
  `stage3_epub.py:712-715` 把 `page_footnote` 与页眉页脚一起当噪音 `return ""`；正文 popo 路径
  （`_render_popo_body`）才会渲染 page_footnote。md/tex 导出对前后页走 popo 渲染器
  （`stage3_export.py:95-98`），故保留。
- **修补点（候选，改动面大于 P3，需用户批准）**：EPUB 前后页也走 popo 渲染器（与导出对齐），
  或至少把前后页 page_footnote 收集后按章末渲染；必须带正反例测试（噪音页眉仍丢、真注文保留）。
- **回归**：三本书 EPUB 全文搜注文、与 md 对照；exam epub_residue 不应新增；亲读前页。
- **状态**：**已修复并验证（2026-10-30 第三阶段源码修复，stage3-render-consistency）**：`_render_pages_html` 不再丢弃前后页 `page_footnote`，收集后按注文渲染（编号+注文，不造 noteref/悬空链接）；baci 7 条、defend 9 条（含 p288 后记）在 EPUB 全部恢复，与 md/tex 内容一致。回归：`tests/test_stage3_render_consistency.py` + baci/born/defend 真书（qc_book：baci 既有 1 红不增加、born/defend 绿）；产物层取证见 bca-live-002/ESCALATIONS.md。

## 病例 070｜必须保卫社会 / Stage2 结构 — 前言边界吞第一章 + 页眉混入 + 注文错位（用户验收发现）

- **现象**（用户 2026-10-30 验收 defend EPUB/PDF）：① Introduction 与第一章 One 连在一起，`One` 标题丢失；
  ② 正文里掺杂页眉（`SOCIETY MUST BE DEFENDED` / `7 January 1976`）；
  ③ Introduction 的 26 条注文黏连在正文后、与页眉/One 交错。
- **根因候选**（只读取证：`_regress/agent-runs/bca-live-003/scripts/defend_*.py`）：
  ① `structure.json` front_matter 的 `Introduction by Arnold I. Davidson` 写成 **p13–28**（实际正文到 p23，
     第一章 `one 7 JANUARY 1976` 标题在 **p24**）→ `_body_range` 从 p29 起，p24–28 被当前言渲染，
     popo title `id=157 page=24 level=1` 进不了 body → One 标题丢失；
  ② popo pages 25–29 存在 `type=text` 的页眉串 `"SOCIETY MUST BE DEFENDED"`/`7 January 1976`/重复的 `one 7 JANUARY 1976`
     → 按普通段落渲染；
  ③ Introduction 的 26 条注文在 popo 里是 `page=21` 的连续 `type=text` 块（id≈130–155，形如 `1. …`/`26. Ibid.`），
     不是 `page_footnote` → 现有 P5 修复只收 `page_footnote`，对 text 型注文无效。
- **修补点（候选，第四场靶子）**：BCA 产物层：`structure_set` 修前沿边界（13–23）、running head 文本块归档移除、
  注文块按「marker↔注文映射」重新归类/绑定；规则层（`popo/convert.py` header/边界识别）另案需批准。
- **回归**：defend exam 15/15 不回归、prop 不新增；nav 出现 One；三格式一致性关键字段干净；
  新增可读性巡检（running head/边界/注文块/引号）+ 用户抽读 20 页。
- **状态**：**产物层已修复并独立复核 ACCEPT（62/62 断言，第四场 bca-live-004，2026-10-30 晚）**：
  ①结构边界 `front_matter` Introduction 13–28 → **13–23**（body 从 24 起、`one 7 JANUARY 1976` 成章、书名伪章消失）；
  ②**24 条** running head/页码泄漏块归档移除（20 条页眉/残留串 + 3 条页码 + 1 条 TOC 页头；遍布全书各章书眉，含 p25/p26 章日期、p22 书眉、p288 乱码头、p289/p297 后页书眉；
  Stage1 同页 header/footer/page_number 证据；archive 可找回）；
  ③不止 Introduction——全书 **13 个章末/后记注区 241 条** text 型注文改 `page_footnote`（其中 front/back 66 条同步改 Stage1 `content_list` 类型，EPUB 进 `<aside>`）；
  ④同源扩展：back_matter 4 个边界修正（appendix→295 / afterword 296–317 / index 318–333）。
  证据：`_regress/agent-runs/bca-live-004/repair/REPAIR_REPORT.md`、`_regress/agent-runs/bca-live-004/verify/ROUND4_VERDICT.md`；
  交付：`output/BCA验收-第四场-defend-2026-10-30/`；规则层修法（convert 边界/header、Stage1 注文识别、前后页渲染优先 popo type）**2026-10-31 已落地并真书验证（R2/R3/R4/R5；见病例 077）**。

## 病例 071｜必须保卫社会 / Stage3 导出 — TeX 英文成对引号方向错误（用户验收发现）

- **现象**：PDF 第 1 页 `”Society Must Be Defended”:` —— 左右两个引号都是右双引号（U+201D）；
  EPUB 侧为两个 ASCII 直引号 U+0022（阅读器/字体也可能显示同侧）。
- **根因候选**：`stage3_export._tex_escape` 未做英文成对引号转换，xelatex/ctex 把 ASCII `"` 渲染成 `”`。
- **修补点（候选）**：TeX 导出对成对 ASCII 引号转 LaTeX `` ``…'' ``（或 U+201C/U+201D），覆盖标题/正文/脚注；
  EPUB/md 可选统一弯引号（必须成对规则，不能无脑替换；与数学/代码引号区分）。
- **回归**：PDF 首屏引号成对；EPUB/md 抽读；补单测（成对/落单/数学区/代码）。
- **状态**：**已修复并验证（第四场源码显示层窄守卫，2026-10-30 晚）**：`stage3_export` 新增 `_tex_quotes/_tex_quotes_span`，
  `_tex_escape(quotes=True)` 覆盖标题/heading/TOC/caption/footnote/孤儿尾注/`\title`/`\author`；正文 `_emit_tokens_tex` 先按整段统计 ASCII 引号总数，
  偶数才跨 math 占位符状态机转换，奇数整段不动作（失败方向=不动作；数学区不碰）。PDF 首屏现 `“Society Must Be Defended”`，全文 PDF ASCII 直引号=0；
  残留 13 处同侧右引号来自 14 个奇数引号段落（源文缺引号/跨段引号，按铁律 0 整段保留，见验收包 §4）。测试 `tests/test_stage3_export.py` 52 绿（+19 引号用例）。

## 病例 072｜必须保卫社会 / BCA 工具台 — 判卷器盲区：可读性巡检 5 工具（用户验收 4 类问题 exam 全漏）

- **现象**：用户读 defend 20 页发现 4 类结构问题（吞章/页眉/注文/引号），而 exam 当时 toc 15/15、prop 0、recall 1.0 —— 判卷器全绿但书读起来坏。
- **根因**：exam 只覆盖目录题/召回/4 类残留；`header_leak` 阈值要求同一短串 ≥6 页在页顶/页底，本行头只出现 1–3 次 → 漏检；text 型注文/引号方向/边界吞章没有对应 prop check。
- **修补点**：`bca/scan_tools.py` 新增 5 个只读巡检工具：`running_head_scan`（Stage1 header↔popo 同页对照 + 多页页顶重复短串）、
  `chapter_boundary_audit`（front/back matter 边界 vs popo title/toc，`_body_range` 同口径）、`note_block_scan`（连续编号注文 run）、
  `quote_scan`（EPUB/md/tex/PDF 同侧/失衡/直弯混用/tex 裸 ASCII）、`readability_sample`（抽读 N 页 digest + 可疑 flag）。
  全部只读、确定性、cap+total、证据定位（page/block_id/文件/行号）、失败方向=少报；bca 27→**32 tools**；`tests/test_bca_scan_tools.py` **61 tests**。
- **回归**：冻结基线 live-003 命中 running_head 24（工具口径：21 header_leak + 3 page_number_leak）/ 边界 3 / 注文 candidate 23 / quote 同侧 230 / tex 裸 ASCII 178 行；
  修复后副本跑同一批工具 = 0 / 0 / 0（text 型）/ 13 / 14 行；合成夹具 + 冻结基线只读集成 + 只读哈希不变；bca 全套 266 tests 全绿。
- **状态**：**已完成（第四场；独立复核 ACCEPT 62/62）**；exam 侧 readability prop checks（可读性巡检进判分）仍挂账，需单独一轮 exam 改动。

## 病例 073｜必须保卫社会 / Stage2 结构 — 全书章末注当正文 + 后页边界错位（病例 070 的同源根因）

- **现象**：除 Introduction 26 条外，全书还有 **13 个章末/后记注区共 241 条** text 型注文块被当正文段落（每章末尾一堆引用当正文）；
  back_matter 三节页码边界整体错位：structure 写 Course Summary 288–311 / Situating 312–328 / Index 329–333，而 popo 标题在 p288 / p296 / p318。
- **根因链**：① Stage1（PaddleOCR）把章末注判 `type=text`（编号 `N.` 开头、连续 1..k），Stage2 无识别 → popo text → EPUB 正文按段落渲染；
  ② 后页边界由 LLM 分类/目录页码回填产生错位，`_body_range` 只取 back_matter 最小 `page_start`，没有与正文标题交叉校验。
- **修补点（产物层，bca-live-004）**：title 分隔区域规则识别 13 个注文区（编号 1..k 连续、marker 占比≥0.8、continuation 片段收入），`popo_update` 241 条 text→`page_footnote`；
  前/后页 66 条同步改 Stage1 `content_list` 类型（EPUB 前后页 `_render_pages_html` 读 content_list）；`structure_set` 修 back_matter 4 path；重渲染 + 刷新 md/tex + 重编译 PDF。
  曾试产物层合并 5 处跨页 continuation 片段，因 qc 出现 4 条「块未进入结构」黄牌而回滚保留（内容全在，shape 待渲染层支持）。
- **回归**：exam defend 15/15 NO_CHANGE（nav_rate 0.8667→0.9333）、prop 0；qc 绿（missing_real 0）；三格式脚注 257/257/257；内容零丢（7 条 real_loss 全归因）；5 工具 text 型注文候选清零。
- **状态**：**产物层已修复（第四场；独立复核 ACCEPT 62/62）**；规则层（Stage1 text 型注文识别、Stage2 边界标题交叉校验、前后页渲染优先 popo type）**2026-10-31 已落地（R3/R4/R5），见病例 077**。

## 病例 074｜必须保卫社会 / 渲染层 — 章首提要框（boxed epigraph）丢失：特殊排版无表达通道（用户 2026-10-30 深夜提出）

- **现象**：原书每章开头（p24/46/66/88/110/138/164/190/212/238/262，共 11 章）在章标题下有一组**居中、斜体、带装饰边框**的提要文字（第一章即 What is a lecture? … 段）；EPUB/PDF 里退化成左对齐普通段落。
- **根因**：popo 只有块类型，没有风格/分组表达通道；EPUB 的 popo 正文渲染把章首连续短块当普通段落，TeX 同；Stage1/2 也不可能识别视觉版式（框在页图里）。
- **修补方向（第 5 场目标）**：风格通道——popo block 可选 `style/style_group` + 白名单风格注册表 + 三格式渲染映射（EPUB CSS、TeX 居中方框、md 引文块）+ 未知风格安全回退；
  模型读页图判断语义后用 `popo_update` 标注（不新增工具）；首批只上 `epigraph`，其他特殊风格（verse/letter/quote_block）留扩展位。
- **回归**：defend 11 个章首框在三格式还原；内容零改（before/after 文本守恒）；其他书不受影响；exam/qc/三格式/扫描不回归；Lead 亲自读页图/产物。
- **状态**：**已修复并验证（第 5 场，2026-10-31 凌晨）**——风格通道全链路落地：
  数据面 `popo/styles.py`（首批白名单仅 epigraph）+ 写入通道 `popo_update` 白名单/校验 + EPUB `div.epigraph`(CSS 居中/斜体/细边框)
  + TeX `center+fbox+minipage` 居中方框 + md `>` 引用块；未知 style 逐字节回退、非法组口径见 `docs/BCA-风格词汇.md` §1.5。
  活任务：defend 11 组 43 块（p24/46/66/88/110/138/164/190/212/238/262）用 popo_update 只加 style/style_group（43 块 86 处字段、自动快照）；
  三格式重渲染 + xelatex 两遍编译；**内容零改**：EPUB 块文本 719,711（baseline 口径）/去空白字符 600,864 均不变、compare chars 601,214→601,214，PDF 字母多重集旧⊆新（缺 0），43 行全在，
  compare_epub_text chars 601,214→601,214；exam/qc 与第四场逐字段相同、bca verify accepted=true NO_CHANGE；Lead 亲读 11 章 PDF/EPUB/md。
  PDF 页数 273→275（11 个框占位致章首重排 + 1 个新增 running-head-only 页，属断页副产品；EPUB/md 不受影响）。
  证据：`output/BCA验收-第五场-2026-10-30/evidence/conservation_report.json`（20/20 PASS）、`_regress/agent-runs/bca-live-005/`；测试 `tests/test_style_channel.py` 36 + stage3 链 167。
  回归范围：其他书零影响——无 style 字段时 md/tex **逐字节一致**、EPUB **全部 XHTML 逐字节一致**；唯一字节差异是 `style/default.css` 单点新增 epigraph 规则（无 style 书不引用、渲染不变；baci/born 真实副本 + baseline_env 对照断言）。verse/letter/quote_block 扩展位与 title_style 另案。

## 病例 075｜圣殿（张向持）/ 结构 — 目录二字 OCR 丢失 → 找不到目录页 → 标题锚定结构全崩（压轴案例，挂账）

- **现象**（用户 2026-10-30 报告）：① 书有缺页/错页、内容中断；② 跨页处段落文字部分重复；③ **最重要：目录页的「目录」二字 OCR 没扫出来 → 找不到目录页 → 标题锚定结构全崩**。
- **已核实**（只读旧产物 `D:\My_Library\圣殿\…`）：`structure.json` 的 `toc_entries=0`；front_matter 目录写成扫描 5–7（真值 P16–P17）、前言 8–14（真值 8–15）；`tree` 130 节点但层级异常（level 115/220/2939）、4 篇 27 章结构丢失；`popo` 3566 块、86 个标题（含大量封面/书名伪标题）；`content_list` 371 页全覆盖但**含「目录」二字的块 = 0**。
- **待验证**：缺页/错页/跨页重复（快速信号未确认：371 页均有 popo、无文本页均属非正文页、相邻长块重复 0）——压轴场开工时用页图逐页核对。
- **真值资产**：`_regress/gold/saint/`（371 页源 PDF + 200dpi 页图 + `structure/notes.md` 页映射/页眉族/目录 P16–P17 等 + `gold/v1/toc.json` **34 条目录真值** + 4 篇 27 章结构树 + vlm 双读 + proof）；
  旧转换产物在用户库（只读，作 bad case；测试复制到 `_regress/`）。
- **修补方向（压轴场）**：BCA 自主——发现异常 → 用页图（缩略图墙/对开/页首短行+页码列）找目录页 → 读目录 → `structure_set` 重建 toc_entries/前后页 → 修 popo 标题层级/幻影标题 → 处理缺页/错页/跨页重复（证据驱动、零删内容）→ 三格式重渲染 → 自检 + verifier 用 gold 对照 + 用户抽读。
  工具差距：需要读页图能力（第 5 场补 render_page/拼图/二值化；用户页图经验见工具台 §13）。
- **状态**：**挂账（压轴案例，排在第 5–8 场之后）**；资产/已核实事实/开工清单/DoD：`docs/BCA-压轴案例-圣殿.md`。


## 病例 076｜BCA 工具台 / 第 5 场 — 工具面扩张到 32（用户敲警钟）+ 质量优先收敛 32→22 + render_page 读页图能力

- **现象**：① 第四场后模型面工具 **32 个**，用户指出"工具不是免费的"，且"不应由用户提醒一次才收敛一次"；
  ② BCA 只能读 PDF 文字层/Stage1/产物，**看不到页图版式**（章首框/诗歌行长/表格版式都看不见），
  实际工作中靠一次性脚本 `render_pdf_previews.py` 渲染页图——同一动作第二次出现才意识到缺通用能力；
  ③ Windows GBK 控制台 `python -m bca list` 因摘要含 ⑳ 直接 UnicodeEncodeError。
- **根因**：工具面缺准入规则（默认不封装/四选一/合并优先/预算参考线/每场审计），按"动作碎片"增工具；
  巡检 5 个、EPUB 三件套、安全 3 个、PDF/Stage1 各 2 个读法彼此同族却各占一个工具名；缺少"页→图"的通用能力。
- **修补（第 5 场，2026-10-31）**：
  - 治理规则写入 `docs/BCA-工具台-v0.md` §11（准入原则/预算≈20 参考线/质量优先/每场审计）；
  - 合并 6 组：5 巡检→`readability_scan(checks=[…])`、EPUB 三件套→`epub_inspect(mode=…)`、安全 3→`backup+snapshot(action=…)`、
    `popo_unescape`→`popo_update(op=…)`、pdf 两件→`pdf_text(mode=…)`、stage1 两件→`stage1(mode=…)`、
    `render_epub+refresh_exports`→`render_outputs(formats=…)`（一次调用固定 epub→md→tex，防 md/tex 过期）；
  - **质量门拆回 2 组合并**（用户 2026-10-31 理念："20 只是上一个 Agent 的红线；质量是最不能牺牲的东西"）：`diagnose`/`verify`、
    `check_format_consistency`/`compare_epub_text` 保持独立——union 参数互斥、语义/输入/生命周期不同，硬合并会让契约变糊；
  - 新增 `render_page`（本场唯一新工具）：fitz+Pillow，`mode=page|stitch|contact`、bbox 页内归一化 0..1、binarize、
    dpi 36..600/单次≤64 页/超大画布自动缩、越界软失败、每页 `page_px` 元数据；只写 run_dir 不动产物；
  - `bca/cli.py` stdout UTF-8 reconfigure（GBK 控制台修复）；`bca_agent` 调用点同步迁移；README 重写（22 工具总表+迁移映射+准入规则）。
- **回归**：bca **266 → 323 tests 全绿**（未删/未弱化旧断言；旧工具名 17 个移除并逐名断言"未知工具"；render_page 16 例）；
  冻结基线（bca-live-001/003）只读集成测试保持；defend 11 章首页图实测由 render_page 产出（第 5 场验收包 previews）。
  第 5 场独立复核 **ACCEPT（96/96 required 断言 PASS、0 FAIL）**，见 `_regress/agent-runs/bca-live-005/verify/ROUND5_VERDICT.md`。
- **状态**：**已完成（第 5 场）**；残余 papercut 挂账：CLI `--args-file` 要求无 BOM JSON（PowerShell Out-File 带 BOM 会报错，可内联 `--args` 规避）；
  MCP 工具目录牌按计划后置。


## 病例 077｜规则层收口轮（R1–R5）：把产物层修复下沉为转换规则（2026-10-31 第 6 场开发轮）

- **背景**：开发者批准「规则层与 BCA 分工边界」（方向文档 §13）：规则只修"确定性缺陷"（三问全 YES、有产物层已验证修法、修完 BCA 少一步），每轮预算 ≤5 条，修完即冻结（停线判据见 §13.2）。
- **本轮规则（全部带单测 + 真书回归）**：
  - R1 popo/convert.py 的 _unescape_md：MinerU 的 反斜杠加 $ / 反斜杠加 _ 工件保守反转义（有未转义 $ / LaTeX 定界 → 原样）；born 回归工件 0、exam NO_CHANGE。
  - R2 popo/convert.py header 几何分类：P1-A 页顶篇形状运行头 skip；页顶同文本≥2 次运行头整类 skip；P2-A 正文位 header 一律 text 不参与首现去重；配套 P2-B（_dedup_anchored_titles 按扫描页团簇细分，level 不同/锚点无页码/目录页沿用旧法）、P1-B'（_rescue_truncated_part_titles 截断篇题救援）、正文位 header 精确命中豁免位置闸门；baci exam **IMPROVED**（toc-043/044 由 LLM 方差每次修好 1–2 题、0 变坏、toc_pass 69→70–71/71）。
  - R3 stage2_common.py 的 _classify_text_note_runs：章末连续编号 text 注文 → page_footnote（编号 1..k 连续≥3、跳号≤1、长注不限长、目录页跳过、章末标题守卫；不删内容）；defend 自动识别 **196 条**（popo page_footnote 22→218；R5 前后页对齐 26 个 content_list 块，不改 popo 计数），readability note_block text-run 23→3。
  - R4 stage2_common.py 的 _fix_matter_boundaries_by_titles：前页收窄（front matter 内出现锚定 toc 的正文章题 → page_end 收窄，defend Introduction 28→23）+ 后页对齐（标签↔正文标题，只提前不推后；defend Course Summary 288–295 / Situating 296–317 / Index 318–333）；证据不足不动作。
  - R5 stage3_epub.py 的 _prefer_popo_page_types：前后页渲染优先 popo 类型（同页文本匹配才标 page_footnote，不增删块）；defend EPUB 前页 Introduction/Foreword 出 aside class="footnotes"；三格式 footnote 一致性 **defend 213/213、baci 153/153、born 1/1 全找到（基线 defend 缺 9、baci 缺 7）**。
  - 收尾守卫 _demote_titles_on_toc_pages：目录页 title 降回正文（baci p27 目录行被 Stage2 抬成 title 的幻影/未锚上/边界巡检新增）；toc_guard = repair 检测 ∪ front_matter type=toc 区间。
- **真书回归（final 运行）**：
  - baci：exam **IMPROVED**（0 变坏；baseline 69/71 → 70–71/71，toc-043/044 修好；差值来自 Stage2 LLM light TOC 方差）；qc 红为基线既有同一条（二、从危机化解… 未锚上）；readability running_head 12→**0–1**、chapter_boundary 2=基线、note_block 8=基线、quote 不变。
  - defend：exam **NO_CHANGE**；qc 🟢；readability running_head 24→**5**、chapter_boundary 3→**0**、note_block text-run 23→**3**（其余 21 为已识别 page_footnote run）。
  - born：exam **NO_CHANGE**；qc 🟢；readability running_head/chapter_boundary/note_block 与基线一致；quote bare_ascii 388→35 属第 4 场既有 TeX 引号守卫在新渲染产物上的差异（非本轮规则）。
- **测试**：AGENTS 强制链 11 文件 + 新增 4 文件（convert_rules 13 / p2b_p1b 8 / notes_boundary 22 / stage3_rules_pages 4）**全部 exit 0**；test_structure_rescue 65 过/0 挂。
- **残留（如实挂账，不扩规则）**：R3 残留 3 个 text-note run（p315/315/316 乱序编号）保留为正文；baci exam 每次运行受 Stage2 LLM 方差影响（1–2 题修好、0 变坏；最终产物 fresh 复跑 **epub_residue 0/0/0**）；三格式块/标题 missing：baci/born 全改善，defend epub 块 27→15、标题 15→10 改善（md/tex 块增量全部是 TOC 行/节标题标签表示差异，非正文；正文注文块由缺失转为找到；工具严格 consistent=False 属基线态）。
- **状态**：**规则层收口完成（2026-10-31 第 6 场）**；按 §13.2 冻结，后续不再扩规则；剩余最后一公里交给 BCA 产品态轮次。证据：_regress/agent-runs/bca-live-006/{RUNLOG.md,evidence/,verify/}。

## 病例 078｜伊豆の踊子 / Stage3+BCA 巡检 — 开发者验收发现：章节编号正文化、跨页断句、日文引号断引被漏检（2026-10-31）

- **现象**（开发者翻 PDF）：① 正文里独立成段的「二」「四」「五」「六」「七」是章节编号却当正文；② 段末顿号/逗号导致句子跨块断开；③ 日文引号「」同句被拆到多块（渲染后同段引号不平衡）。
- **为什么没发现（三层根因）**：
  1. exam 覆盖书单只有 saint/minfa/baci/defend/born，**伊豆の踊子无 gold/exam**，判卷器不覆盖；
  2. BCA readability_scan 原有 5 类检查不含"独立编号正文/段末延续断段/日文引号配对"；qc_book 只查目录锚定与标题；**没有工具会报**；
  3. 上一轮 BCA 产品态验证由 DSH 用历史修复计划驱动，**不是全新上下文子智能体自主巡检**，未逐页通读 → 自主发现未贯彻。
- **修复（本轮）**：
  - stage3_epub 合并信号：_looks_like_heading 排除延续标点/未闭合引号/引号起首；_should_merge 增加未闭合引号强合并、新对话行（p2 开引号+ p1 句完整）不误并；_rule_merge_ok 同页允许顿号/未闭合引号续块；tests/test_stage3_merge 30→**35 例全绿**；
  - bca/scan_tools.py readability_scan 新增 **section_number_body / paragraph_continuation / quote_pair** 三项检查（纯函数 + 注册契约 + 单测，tests 66 例全绿）；今后 BCA 可自主报出这三类候选；
  - izuno 产品修复：popo_update 把 5 个编号块（id 55/144/209/263/289）提为 title L2（content 未改）→ EPUB nav 嵌套（伊豆の踊子 → 二/四/五/六/七）；render_outputs 重渲染 + TeX 重编译 v2 PDF（231 页）。
- **回归/证据**：渲染后「段末延续断段」208→10、「段内引号不平衡」119→87；qc 🟢（toc 5/5、titled 13、dup/orphan 0）；nav 16 条嵌套；检查后备份 20261031-033118-a13a 可回滚；真书证据 _regress/agent-runs/bca-prod-001/{FINDINGS,RUNLOG,evidence}；验收包 v2。
- **残留（挂账）**：渲染后仍 87 段引号不平衡（长引文跨多段/OCR 丢闭合引号，需逐例看图判断）；伊豆の踊子缺「一」「三」编号（OCR 未产出独立块）；PDF 字体缺字形「○」「页」。
- **流程修正**：本轮已另起全新上下文独立巡检员复核；后续 BCA 产品态运行必须"隔离上下文 + 只读沙盒 + 先自主巡检后决策"，不向巡检者提供历史修复计划。
- **状态**：修复落地并验证；规则层原冻结状态按开发者 2026-10-31 验收反馈**窄开一次**（仅跨块段落/引号合并这一类确定性缺陷 + BCA 检查项），记录于病例；后续同类共性根因按方向 §13.2 回补。

## 病例 079｜BCA render_epub — 封面在无 pdf_path 重渲染时静默丢失（2026-10-31 独立巡检发现）

- **现象**：伊豆の踊子 03:31 重渲染后 EPUB/MD/TeX 全部缺封面图与封面页；check_format_consistency 报 cover.present=false 但 cover.consistent=true（假绿）。
- **根因**：render_epub 成功后把 workdir/cover.jpg **移动**到 archive；generate_epub 的 ensure_cover_asset 只有在 ctx.pdf_path 存在时才从 PDF 首页重建；BCA 命令行 render 未传 --pdf → 每次渲染后封面消失。check_format 的 cover 口径"三格式都没有=一致"掩盖缺失。
- **修复**：bca/render_tools.py
  - 渲染前：若 workdir/cover.jpg 缺失且无 pdf_path，从 run_dir/assets/cover.jpg 恢复（再回退到 archive/*/cover.jpg 最新）；
  - 渲染后：先复制 cover 到 run_dir/assets/cover.jpg 持久化，再复制到 archive（**保留根级 cover.jpg**，供随后 md/tex 导出使用，修三格式封面不一致）。
- **回归**：test_bca_export_tools 18 / format_tools 23 / contract 28 全绿；izuno 重渲染后 EPUB、md、tex 三格式 cover 均 present、consistent=true；EPUB 体积 4,890,395 B（恢复 91,291 B 封面资产）。
- **残留**：check_format_consistency 的"三格式全缺 cover=consistent"仍是错误失败方向（需 cover_guard：源 p1 是封面时必须存在）；cover link 未加入 nav（stage3 时序 bug，见 FIXLOG 078 独立巡检 H4/L3）。
- **状态**：封面丢失 bug 已修复并验证（2026-10-31）；独立巡检发现的其余 5 个高严重度问题（語注吞并、乙女の港章题、structure tree 旧化、TeX 缺字、年譜 OCR）挂账，见 output/BCA验收-第六场-规则层与BCA验证-2026-10-31/AUDIT-独立巡检-2026-10-31.md。

## 病例 080｜BCA 工具台 / 阶段 A1 — 审计 H1–H6 工具缺口 8 项 + 巡检 caps 假盲区 + check_format 封面假绿/排除面（2026-10-31）

- **背景**：第六场独立巡检（AUDIT-独立巡检-2026-10-31）在 izuno 报出 6 个高严重度问题后，
  结论是 BCA 缺 8 类"感官能力"（pdf_read/VLM OCR、heading_coverage、structure_popo_nav_audit、
  cover_guard、latex_glyph_check、日文 proofread、structure_rebuild、popo_insert_text），
  且 readability caps/docs 不同步、check_format cover 假绿/归一化误报。开发者 2026-10-31 拍板
  阶段 A1 八项全批（路线图 §2）。
- **现象→根因**：
  1. 扫描书 izuno 无文字层，pdf_text 只能看管线 Stage1 缓存，无法"重读页图后与成品 diff"（H6 年譜）；
  2. structure tree 旧化（tree 02:49 / popo 03:31），structure_set 只能改单点，无整树重建（H3）；
  3. Stage1 不存在的块（M1「一」「三」、H1 語注小标题）popo_insert 只能从 Stage1 插回，插不了；
  4. tree/popo/toc/nav 四方不一致只能人工对（H3）；封面丢失/不一致无工具守（H4/L3）；
  5. TeX 缺字形（Missing character）无工具检（H5）；日文年譜掉首「一」/拉丁 O 无工具检（H6）；
  6. readability 默认 cap 60/40/15 → back matter 候选永远不可见（审计："cap 60 让 p308 永远看不到"）；
  7. check_format cover 口径 len(set(presents))<=1 → 三格式全缺判一致（假绿）；md pipe table /
     tex dash 码点归一化误报；front/back matter keep=false 页（封面 OCR/印刷目次）被当成 missing。
- **修补**（全部 bca/ 内，规则层零改动；详见 docs/BCA-阶段A1-交付-2026-10-31.md 与工具台 §17）：
  - 新增 4 工具：pdf_read（文字层+可选 VLM OCR，失败不编文字）、structure_rebuild（复用
    popo.build_tree 整树重建，dry_run 默认/自动快照/幂等/失败不动作）、popo_insert_text
    （合成块，evidence 必填/同页同 type 同内容去重 skip/all-or-nothing）、
    structure_popo_nav_audit（四方只读审计 10 kind，纯只读）；
  - readability_scan 新增 4 checks：heading_coverage（目录↔Stage1↔popo；振り仮名/竖排拆字；
    跨书验证时补整书页码偏移推断（defend 印刷页 1/23/43 vs 扫描页 24/46/66，+23）与
    keep=false 页/页顶 header 误标标题噪声过滤：defend 假阳性 25→0、born 2→0，izuno 仍 3 真证据）、
    latex_glyph（缺字按字符聚合 + U+FFFD/U+FFFF/NUL）、cover_guard（三格式全缺=3×high）、
    jp_proofread（年号越界/掉首「一」/拉丁 O/close-only）；checks 8→12；
  - cap 修复：默认 cap 提至 200/100/50/400（依真实候选总数），超 cap 均匀抽样保留 back matter
    代表；readability_sample 改全书标题边界均匀抽样；
  - check_format_consistency：封面三格式全 present 才 consistent（新增 all_missing/present_count/
    missing_formats）；md 表格语法与 tex dash 码点误报修复；keep=false/noise 页排除（excluded）。
- **回归/证据**：bca 15 个测试文件 **468 tests 全绿**（新增 145：pdf_read 18、structure_rebuild 12、
  popo_insert_text 17、audit_tools 29、scan_extra 56；format 23→31、scan 66→67）；
  独立 verifier（fresh context）复核：初判 ACCEPT-WITH-FIXES → must-fix 5 文档 + R1（heading_coverage
  单对匹配不再硬比 0 偏移）/R2（噪声过滤测试补判别力）闭环后 **ACCEPT**；84/84 对抗探测 PASS、
  全部数字独立复算一致；verdict+delta 见 _regress/agent-runs/bca-a1-001/verify/。
  izuno 真实产物只读验证（8 项工具 + 6 文件 sha256 守卫）：
    audit 19 条（high 8）对应 H3；heading_coverage 3 条 = H1/H2 直接证据；
    latex_glyph 5 字符 15 次 = H5 完全对上；cover_guard 1 条 cover_not_in_nav = L3；
    jp_proofread 18+1 处掉首「一」/2 处拉丁 O/46 个 close-only pair 候选（45 段落块）= H6；
    structure_rebuild dry_run 检出 added 12/removed 15/moved 48（旧树 stale）；
    popo_insert_text dry_run 预览 p14 插「一」；pdf_read p307-310 = no_text_layer（证实需 VLM）；
    check_format izuno missing 3/4/4 → 0/0/0、consistent=true。
  跨书降噪（集成期补，defend/born/baci 只读）：structure_popo_nav_audit 合成占位节点聚合 low +
    nav_missing 主参照 popo（defend nav 假缺失 192→10、总量 473→220）；heading_coverage 页码偏移
    推断 + keep=false/页眉噪声过滤（defend 25→0、born 2→0，izuno 仍 3 真证据）。
  证据 _regress/agent-runs/bca-a1-001/{evidence,}；独立 verifier 复核见 task-5。
- **残留（挂账）**：cover_not_in_nav（stage3 时序，L3，A2 顺手修）；jp_proofread close-only
  46 pair 候选（45 段落块）噪声（low + note，人工判断）；heading_coverage 只报候选（水国語课程表被 Stage1 误标标题
  属候选语义，A2 判断）；structure_rebuild 层级优先 title_level 会把 izuno p1/p7 书名块建为 tree
  节点（tree 不被渲染消费，A2 视需要调整）。
- **状态**：**阶段 A1 完成（2026-10-31）**；八项工具全批落地，独立 fresh-context verifier 复核后
  进入 A2（izuno 产品修复：H1/H2/H5/H6 + M1–M3 + L1–L3）。

## 病例 081｜md 导出 — 标题层级扁平：书题/前后页/章全 H1、小节直接 H3、同名书章重复 H1（A2/L1）

- **现象**（AUDIT L1）：izuno md 12×H1（书题 + 11 单元标题），0 个 H2，小节只有 H3；书题与第一章同名「伊豆の踊子」出现两个 H1。
- **根因**：stage3_export.py render_unit_md 第 459 行硬编码 "# {title}"；export_markdown 单文件形态书题也是 H1；小节级别沿用 HTML h3（渲染链从不产 h2）；build_units 无 matter 标记，导出无法区分前后页与正文章。
- **修补**（stage3_export.py）：render_unit_md 新增 title_level（默认 2），小节按相对层级下移（min(max(2, title_level+ev[1]-2),6)）；build_units 前后页单元加 matter（front/back，body 兜底；EPUB 不消费）；export_markdown 单文件：书题唯一 H1、前后页/编/无编章 H2、编下章 H3；分章形态章题 H1、小节 H2。
- **回归**：tests/test_stage3_export.py 58、test_style_channel 54、test_stage3_render_consistency 18 全绿（golden/断言同步 H2 + 新增 6 条层级用例）；真书 baci/defend/izuno md 行数完全对齐、仅标题行 # 变化、正文逐行一致（1860/1623/2317 行）。
- **状态**：已修复并验证（A2，2026-10-31）。分章 md 章题层级=H1 为 Lead 拍板口径。

## 病例 082｜EPUB 渲染 — 封面页在 spine 但 nav 无入口（A2/L3）

- **现象**（cover_guard/H4-L3）：izuno EPUB nav 16 条无封面；cover.xhtml 存在、spine 第 2 位、OPF cover 元数据齐全；cover_guard 报 cover_not_in_nav。
- **根因**（stage3_epub.generate_epub）：构建嵌套 TOC 时 toc_entries = list(front_toc) 快照（约 2181-2198）早于封面块里的 front_toc.insert(0, Link(cover.xhtml,...))（约 2200-2222）→ 死插入。
- **修补**：把「封面页」整块原样前移到「构建嵌套 TOC」之前（零新增逻辑）；无封面源时整块跳过（失败方向=不动作，不加坏链）。
- **回归**：bca mutate/export/epub 测试 + 新增 4 条（封面 nav 第 0 条、validate/broken 0、cover_guard 0、无封面源不动作）；真书 baci/defend/izuno nav 54→55/17→18/26→27，封面均第 0 条，validate valid/broken 0。
- **状态**：已修复并验证（A2，2026-10-31）。

## 病例 083｜TeX 渲染 — U+25CB「○」落西文字体导致缺字形（A2/H5，窄开 1 条）

- **现象**：izuno tex.log 15 条 Missing character（○7 落 lmroman12-regular、页5/桩/杀/盄 落 Yu Gothic）；PDF 出现 NUL/FFFF 空白占位。
- **根因**：三份 TeX preamble 仅单一 CJK 主字体（日文字体，无简体字形）、无 fallback；xeCJK 将 U+25CB 判为西文字符 → 派给 lmroman（无该字形）。
- **修补**：三份 preamble 各加 \xeCJKDeclareCharClass{CJK}{"25CB}（○ 交由 CJK 字体输出；码点/三格式文本不变）。内容侧同时把年号/版权页 ○→〇、标签页→頁、桩/杀/盄 内容勘误（见病例 085）。R2 通用 CJK fallback **未做**：会吞 latex_glyph 对 OCR 错字的检测信号，挂账待开发者批准。
- **回归**：受控探针 HEAD 缺 ○×2 → 补丁后 0；真书 tex_e2e（产品 tex 副本两遍 xelatex）Missing 15→0、fallback 警告 0、PDF 231 页不变；tests 断言 preamble 含该行。
- **状态**：已修复并验证（A2，2026-10-31）；R2 挂账。

## 病例 084｜EPUB 前后页渲染 — BCA 对 popo 的 OCR 修正不进入前后页（A2/H6 缺口）

- **现象**：v3 年譜 p307-310/版权页 p312 的 popo 已修正（19 处掉首「一」、○→〇、引号），但 EPUB 仍含旧 OCR 文本；check_format_consistency 报 epub missing 26（md/tex 0）。
- **根因**：EPUB body 走 popo（_render_popo_body），但 front/back matter 走 Stage1 content_list（_render_pages_html）→ popo 层修正不回传。
- **修补**（stage3_epub）：新增 _prefer_popo_page_content——front/back matter 页内按「同页 + 归一化 bbox 完全相同」把 popo 文本同步到 content_list 渲染块（popo bbox 0..1 与 Stage1 0..1000 同源）；只改 text、不新增/删除块、不动图片/表格；bbox 缺失/歧义/范围外=不动作。在 _prefer_popo_page_types 之前调用。
- **回归**：stage3_rules_pages 新增 6 条（同 bbox 替换/不匹配不动/非文本不动/歧义跳过/范围外/back matter）；izuno EPUB missing 26→0、check_format 三格式一致、nav/EPUB 含 H6 修正文本；baci/born/defend 真书 EPUB 文本仅按 popo 修正差异变化。
- **状态**：已修复并验证（A2，2026-10-31）。

## 病例 085｜伊豆の踊子 — A2 产品修复轮（H1/H2/H5/H6/M/L1-L3）（2026-10-31）

- **背景**：第六场 AUDIT 6 个高严重度（H1 語注吞并、H2 乙女の港章题、H3 tree 旧化、H5 TeX 缺字、H6 年譜 OCR、H4 封面已修）+ M/L 若干。A1 工具完成后，A2 在隔离 run _regress/agent-runs/bca-prod-002 上修复（v2 基线 bca-prod-001 原样保留）。
- **修复**（全部 BCA 工具 + 自动 backup/审计，规则层零改动）：
  - H1：popo_update 4 块 title/L2（3154/3175/3201/3207）+ popo_insert_text 注(L1)/说明行/たまゆら(L2)（P4 补回 p297 丢失注文一条，页图 600dpi 复核）；structure body/back_matter 不动（工具禁新增元素 + 仿真证明挪边界会丢 nav 层）。
  - H2：16 条 popo_update（花えらび等 5 提升、高原/秋風/新しい家/赤十字 修字、浮雲拆段、6 处断引补「」）+ popo_remove 1525（归档）+ insert 浮雲；toc_entries 5→15（印刷目次，扫描页口径）；水国語课程表保持正文。
  - H5/M2/M3：structure labels 日文归一（川端康成写真/奥付）消「页」缺字；○→〇 7 处；化桩→化粧/杀→糸/盄→一五/ジニア→ジュニア。
  - H6：pdf_read(vlm=true) p307-310 重读 + 600dpi 页图逐条复核；29 条 popo edits（19 掉首「一」/2 拉丁 O/1 年号/6 引号 + 12 处额外确证 OCR）。
  - L1-L3：见病例 081/082/084；tree 由 structure_rebuild 从 33 个 popo title 重建；p7 书名页 title 降 text 消 qc 空章。
- **最终验证**：audit 19（high8）→ **0（0/0/0）**；heading_coverage 3→**1**（p217 课程表 Stage1 误标标题=检查项误报）；latex_glyph 15→**0**；cover_guard 1→**0**；jp_proofread 67→**38（全 close-only low，high 0）**；check_format consistent/missing 0/0/0；EPUB nav 16→**35**、valid/broken 0；md 1×H1/12×H2/22×H3；xelatex Missing 15→**0**，PDF 231→**233 页**（+2 为新增标题，预期）、NUL/FFFD/FFFF **0**；qc_book 🟡（missing_real 1=高原拆字块合并归档，字符守恒已证；无红）。
- **内容守恒**：md 字符多重集增量 == popo+标签增量（unexplained={}）；check_format 三格式覆盖 0 缺失；compare real_loss 9 条逐条归因（标签改名/补引号/OCR 纠错），无内容丢失。
- **残留/挂账**：O1 p2 整页肖像图三格式全丢（Stage1 未出 image 块，跨范围新发现）；heading_coverage p217 FP；jp close-only 38 low；C-R2 通用 CJK fallback 待批准；audit nav 降噪口径（主参照 popo/同名跨层/前页 label）已在 A2 集成期修正并补测。
- **验收包**：output/BCA验收-阶段A2-izuno-v3-2026-10-31/（PDF 233 页 + EPUB + md + 00-验收说明 + FINDINGS + RUNLOG + evidence）。
- **状态**：BCA 修复完成并通过 **A3 fresh-context 独立巡检：ACCEPT-WITH-FIXES，高严重度 0 条**
  （内容守恒 unexplained=0；三格式/PDF 亲读通过；报告 _regress/agent-runs/bca-a3-001/verify/AUDIT-A3.md）。
  medium 挂账：断引残留 71 处（v2 73→v3 71；文本完整不丢内容）→ A4/阶段 B 前置质量项。

## 病例 086｜BCA structure_rebuild — hybrid 书 title_level 被 Stage1 压平导致重建 tree 拍平（B1 实证，2026-10-31）

- **现象**（B1 liuqing/hanyu）：structure_rebuild 在 hybrid 引擎书上 dry_run 会把整棵树拍成一层（liuqing 315 节点全 depth 1），audit 因 tree 旧化报 36~数百条 high；同时 audit 读 title_level 产生 168 条假 level 差异。
- **根因**：hybrid 书的 popo title 块 title_level 来自 Stage1 text_level，常被 OCR 压平（liuqing 262/263 恒 1，hanyu 306/323 为 2），而 Stage2 规则产出的 popo level 保留真实层级（liuqing 1/2/3、hanyu 1..7）。structure_rebuild 固定 title_level 优先 → 拍平；structure_set 白名单不含 tree → 无法绕开；audit 也固定读 title_level → 假 level 差异。
- **修补**（bca/structure_tools.py + bca/audit_tools.py）：
  - 新增 _preferred_level_source：按"两源正层级取值种类数"选主证据（多者为主，另一源兜底；种类数相同保持 title_level 优先 → izuno 已验证行为不变）；
  - structure_rebuild 用它选层级主源，source_counts 增 primary_source/title_level_distinct/level_distinct，notes 说明切换原因；
  - audit _collect_popo_titles 同步改用同一口径（消除假 level 差异）；
  - audit 的 Default Title 占位标题从 high 降 medium（tree 元数据 cosmetic，产物不读 tree；首个 title 前的正文容器）。
- **回归**：tests/test_bca_structure_rebuild.py 新增 2 例（压平 title_level → 用 level 且 depth 1/2/3；两源同信息量 → 保持 title_level）；test_bca_audit_tools 35 全绿；liuqing 重建 dump：primary_source=level、depth≤3、audit high 37→0；izuno 行为不变（两源 1/2 两种，仍 title_level）。
- **状态**：已修复并验证（B1，2026-10-31）。

## 病例 087｜汉语语义学（hanyu）— B1 BCA 自主修复轮（2026-10-31）

- **背景**：阶段 B1「无金标、无提示」自主修复。BCA（fresh context）先发现既有三格式产物比当前渲染代码旧 → backup + 重渲染刷新基线（cover_guard 2→0、nav 74→75）；随后自主发现 19 条（F1–F19），确定性修 10 组。
- **修复（全部 BCA 工具 + dry_run/快照/归档）**：运行头泄漏 18 块（正文 14 + 前后页 4）popo_remove；p11 前言署名被追加"语义学论文目录"污染 → popo_update 修回"贾彦德"；4 处两行标题拆断合并（p144/146/361/382）+ level；6 个编号小标题降级；p2 竖排"作者简介"逐字换行 → 合并；引号修正（直引号/漏开引号）；删除 p282 运行头后短段跨页合并副作用挂账。
- **自验**：running_head 18→0；nav 75/validate valid；三格式重渲染；qc 无红（missing_real 1=空 table 块口径）；TeX 两遍 433 页 Missing 0；内容守恒字符 288262→288088（−174 全为已归档运行头/污染文本，added 0）。
- **高严重度剩余**：修复者报 audit high 24（tree 旧化 21 + Default Title + 2 条书自身目录一字差）→ Lead 修 structure_rebuild 层级主源 + audit 口径后 tree 重建（backup 20261031-061812-d277），audit high **0**（medium 341 为工具口径/渲染 nav 上限）。G3 TeX 真丢 2 条脚注（EPUB/MD 113/113、TeX 109）挂账渲染层缺口。
- **状态**：BCA 自主修复完成；独立复核见 _regress/agent-runs/bca-b-002-audit/verify/AUDIT-B.md（fresh context）。

## 病例 088｜刘擎西方现代思想讲义（liuqing）— B1 BCA 自主修复轮（2026-10-31）

- **背景**：阶段 B1 自主修复（fresh context）。基线 audit 468（high 45）、running_head 36；发现 19 条（F1–F19），修 9 组。
- **修复**：页眉重复正文 36 块 popo_remove 归档（渲染 <p>04 | 路标</p> 清零）；导论章被前页吞（删 front_matter.introduction，chapter_000 恢复 h2 导论）；补充讲解 1–9 章层级重排 + p371 书目降子节；答学友问 2–12 level 2（nav 11 子条）；人名索引被截两章 + 字母缺失 + Z OCR 成 2 → 修 content/level 21 字母；42 处思考题 level 3；"如何理解正义二原则" level 3；印刷目次 3 处错值（前言文本、05 页码 30→36、37 页码 23→234，目次 VLM 实证）；8 个非标题块降级；p348 脚注①随章结构归位。
- **自验**：running_head 36→0、cover_guard 2→0、check_format 标题缺失 86/83/84→4/1/2、nav 60→101、validate valid/0 broken、qc 🟢（titled 182→263）、TeX 两遍 298 页 Missing 0；内容守恒 popo 字符 delta=36 页眉 + 2→Z，控制组三版对照逐条归因，compare real_loss 23 条全为归档页眉串。
- **高严重度剩余**：修复者报 37（36 tree 旧化 + Default Title）→ Lead 修 structure_rebuild 后 tree 重建（backup 20261031-061544-ac73，primary_source=level、depth≤3），audit high **0**；剩余 medium 182 = 印刷页→扫描页偏移 54 + nav 深度上限 121 + 少量，登记 B3 工具缺口。
- **状态**：BCA 自主修复完成；独立复核见 _regress/agent-runs/bca-b-002-audit/verify/AUDIT-B.md（fresh context）。

## 病例 089｜TeX 导出 — 未引用脚注静默丢失 + 数学符号 ⇌/∵/∴ 缺字形（B1 hanyu 独立复核实证，2026-10-31）

- **现象**（B1 独立复核 hanyu，高严重度 2 类，均在 TeX/PDF 层）：① 2 条 page_footnote（id1016 p139 / id2521 p302）内容在 TeX/PDF 完全缺失，EPUB/md 完整；② PDF p142「⇌（生育关系）」、p232「∵」显示 □，xelatex log 报 2 条 Missing character。
- **根因**：① 这两条脚注的正文引用落在数学块内（HTML 里是 \textcircled{1} 而非 noteref 链接），render_unit_tex 只发射被 FNREF 引用的 fndef，未被引用的 fndef 静默丢弃（md 走 fndef 列表、EPUB 走 aside，故不丢）；② _TEX_MATH_UNICODE 未收 ⇌/∵/∴，Times 无字形 → 缺字。
- **修补**（stage3_export.py，显示层窄修）：render_unit_tex 新增 _referenced_fids（扫描 p/quote/li/epigraph/table 的 FNREF），未被引用的 fndef 与未锚定尾注一并进章末「注释」itemize（失败方向=多列不少列）；_TEX_MATH_UNICODE 补 ⇌→\rightleftharpoons、∵→\because、∴→\therefore（amssymb 已加载）。
- **回归**：tests/test_stage3_export.py 新增 3 例（未引用 fndef 进注释列表/带引用仍内联/字形映射）；export+footnote+render_consistency 全绿；hanyu 重渲染 TeX 两遍 xelatex 435 页（+2 页注释列表），Missing character 0、PDF U+FFFF 0；TeX 中 hyponym/superordinate/上坐标词/关于语义格 均存在；页图 p142 复核 ⇌ 正常显示；latex_glyph 0。EPUB/md 未变。
- **状态**：已修复并验证（B1 收尾，2026-10-31；独立复核 delta 见 _regress/agent-runs/bca-b-002-audit/verify/AUDIT-B-delta.md）。

## 病例 090｜TeX 导出 — 三线表右侧出头 + 标题编号与标题文字间距被吞（B1 用户实测，2026-10-31）

- **现象**（用户复核 hanyu/liuqing 成品）：① 汉语语义学 TeX→PDF 三线表全部右侧出头，log 48 条 Overfull \hbox（alignment 类 24/36/48/60/72pt）；② PDF 目录/章题「第一章语义研究」「一语言是人类的基本工具之一」编号与文字之间无空格（md/EPUB 正常）。
- **根因**：① _col_spec_tex 把各列宽按 \linewidth 比例相加，但 longtable 每列还要加两侧 \tabcolsep（2*ncol*6pt），整表必然右溢出；② xeCJK 默认吞 CJK 字符之间的 ASCII 空格，且 _TEX_TEXT_EXTRA 把 U+3000 归一成 ASCII 空格（字体缺字形兜底），全角空格兜底同样失效。
- **修补**（stage3_export.py，显示层窄修）：
  - _col_spec_tex 列宽改 p{\dimexpr(\linewidth-2*ncol*\tabcolsep)*w/total\relax}，内容宽之和精确等于可用行宽；
  - 新增 _tex_title_escape：标题/节标题/目录行在编号后插 \hspace{0.45em} 显式胶水（编号模式：第X章/一/01 等）；md/EPUB 不受影响。
- **回归**：tests/test_stage3_export.py 新增 4 例（列宽扣 tabcolsep、标题间距、无编号标题不变、md 保持普通空格）；全文件 65 tests 绿。hanyu 重渲染 TeX 两遍 xelatex：435 页、alignment Overfull **0**、Missing character 0；TOC/章首页图目视「第一章 语义研究」「一 语言…」有间隔。liuqing：298 页、alignment 0、Missing 0、TOC 目视通过。izuno 同代码重渲染待 C6 全量回归确认。
- **挂账**：p75 表结构崩塌（Stage1 colspan 错误）不是本修可解 → C1 表格结构检测/兜底；PDF 文本层无空格属 glue 正常（视觉已修）。
- **状态**：已修复并验证（2026-10-31，C0；用户反馈 T1/T3）。

## 病例 091｜BCA 检查项新增 table_structure — 表格结构崩塌检查盲区（B1 用户反馈 p75 表，C1.1，2026-10-31）

- **现象**（用户在 hanyu TeX→PDF 复核）：p75 亲属词表 4 列数据被挤进 colspan=3 的单元格，表头「性别/长幼关系」与数据无法逐列对齐；BCA 的 12 项 readability + check_format + audit 均未报出。
- **根因**：12 项检查没有表格结构项；check_format 只比对“文字是否出现在产物里”，Stage1/MinerU 的 colspan 错误在 popo 数据层就被完整保留，渲染层忠实呈现 → 无缺陷信号。
- **修补**（bca/scan_tools.py，readability_scan 第 13 项；新增 1 项 check，不改已有 12 项）：
  - table_structure：解析 popo table 块 HTML，rowspan/colspan 展开成网格（rowspan 覆盖格计入列占用，避免合并单元格假阳性）；
  - 规则：数据行 colspan 跨过多个表头列（表头与数据无法逐列对齐）→ high；行覆盖列数与表头不一致 → medium；表头有标题但整列为空（数据错位/漏提取）→ medium；表头自身多级 colspan（合并表头）不报、列数<2/不足 2 行不报、只报候选不改盘（失败方向=少报）；
  - 软失败：无 popo/无 table 块 → ok=true + note。
- **回归**：tests/test_bca_scan_extra.py 新增 6 例（hanyu 式 colspan 正例 high / 正常表不报 / 行列不齐 medium / 空列 medium / 合并表头不报 / 真实 hanyu p70 必报）；scan_extra 57 tests 绿；test_bca_scan_tools 注册表 12→13 同步。
  真实数据：hanyu 27 表 → 2 候选（p70 high colspan、p76 medium 空列）；liuqing/izuno 0；baci 8 表 0、defend/born 0（rowspan 展开后合并单元格不误报）。
- **状态**：C1.1 完成（2026-10-31）；T2 数据修复/原表图兜底、T4 检查项在 C1.2/C1.3 继续（需开发者批准写操作/兜底策略）。

## 病例 092｜BCA audit — title_page_mismatch 未做印刷页→扫描页偏移推断（C5-G9，2026-10-31）

- **现象**（B 独立复核）：hanyu/liuqing 的 audit title_page_mismatch 分别 67/54 条 medium 几乎全为假阳性——目录页用印刷页码、popo/tree 用扫描页，整书固定偏移（如 +23）被当成矛盾。
- **根因**：_check_page_mismatch 逐条直接比 page_a vs page_b，没有整书偏移推断；heading_coverage 已有同类偏移推断但 audit 未复用。
- **修补**（bca/audit_tools.py）：新增 _infer_page_offset——按两方唯一精确匹配标题的页码差值统计，样本>=3 且众数占比>=80% 视为一致偏移；一致时按 page_b-offset 折算比对并在 evidence 记 page_offset/page_<src>_raw；偏移不一致时跳过该对页码比对（失败方向=少报）；样本<3 保持原逐条比对（小书不误伤）。
- **回归**：tests/test_bca_audit_tools.py 新增 3 例（一致偏移不报、不一致偏移不报、偏移折算后真矛盾仍报且带 page_offset/page_toc_raw）；audit 40 tests 绿。真实书：hanyu title_page_mismatch 67→1、liuqing 54→7（其余为真实偏移不一致/拼接案例），两本 high 仍 0；izuno 不变（0）。
- **状态**：C5-G9 完成（2026-10-31）。

## 病例 093｜BCA cover_guard — 源图候选只查 workdir/run_dir（B1 误报，C5-G12，2026-10-31）

- **现象**：三格式都有封面且 md/images/cover.jpg 存在时，cover_guard 仍报 cover_missing_source（medium，"下次重渲染可能丢封面"）；B1 hanyu 基线复现。
- **根因**：_cover_source_paths 只返回 workdir/cover.jpg 与 run_dir/assets/cover.jpg；而 ensure_cover_asset 重渲染时也会从 md/images（及 tex/epub images）复用封面。
- **修补**（bca/scan_tools.py）：源图候选扩为 workdir/cover.jpg、run_dir/assets/cover.jpg、md|tex|epub/images/cover.jpg、md/<书名>_md/images/cover.jpg；候选说明文字同步。
- **回归**：tests/test_bca_scan_extra.py 新增 CoverSourceFallbackTest（仅 md/images 存在即视为源可用、不再报 missing_source）；更新既有 cover fixtures 语义（source_missing 场景改为"只有 EPUB 内嵌 cover、无任何可复用源图"）；scan_extra 57 tests 绿。真实书 cover_guard 仍 0（hanyu/liuqing/izuno 无回归）。
- **状态**：C5-G12 完成（2026-10-31）。

## 病例 094｜渲染层 — 中文标点转换误伤 URL/邮箱（C5-G8，2026-10-31）

- **现象**（B 独立复核/用户可见）：liuqing 版权页 www.newstarpress.com 被转成 www。newstarpress。com（句点/冒号/问号等全角化），EPUB/md 中 URL 不可用。
- **根因**：_convert_punctuation 对含中文的文本整体 translate ASCII 标点，未保护 URL/邮箱；只对数学公式段做了切分保护。
- **修补**（stage3_epub.py）：新增 _PUNCT_PROTECT_RE（http/https/ftp/www 前缀串 + email），先整体打 NUL 占位符，标点转换后原样还原；失败方向=保护失败也不改内容（正则只匹配可确定形态）。
- **回归**：tests/test_style_channel.py 新增 PunctProtectTest 2 例（URL/邮箱原样、普通标点仍转换）；_content 比对时 URL 归一（旧产物全角属有意修复，不算内容回归）；style_channel 54 tests 绿。
- **状态**：C5-G8 完成（2026-10-31）。

## 病例 095｜EPUB 前后页 — popo 已判 title 的块仍渲染成段落（C5-G2，2026-10-31）

- **现象**（B 独立复核 medium）：liuqing 前言 3 个小标题在 md 是 H3、TeX 是 subsection，EPUB 却是普通段落且不进 nav（hanyu 同类现象）。
- **根因**：前/后页走 Stage1 content_list，popo 的 title 类型不会回写；A2 的 _prefer_popo_page_content 只同步文本，不同步类型/层级 → _render_pages_html 只按 Stage1 类型渲染。
- **修补**（stage3_epub._prefer_popo_page_content）：同页+精确 bbox 匹配时，若 popo 块 title 且 level 1..3，而 Stage1 块为 text/paragraph → 同步类型与 text_level（同一 bbox 多块仍不猜；范围外/非文本不动作）。
- **回归**：tests/test_stage3_rules_pages.py 新增 3 例（正文块同步为标题、popo 正文不改类型、既有标题仅同步文本）；rules_pages 13 tests 绿。真实书：liuqing EPUB front_03 三个前言小标题已输出 h3 标签；hanyu EPUB 重渲染 validate valid/0 broken；md/tex 未变。
- **状态**：C5-G2 完成（2026-10-31）。

## 病例 096｜check_format 归一化 — 数学密集书成批误报 + TeX 标题候选漏嵌套花括号（C5-G5，2026-10-31）

- **现象**（B 独立复核）：hanyu check_format missing 虚高（epub 158 / md 75 / tex 276）、liuqing tex 标题 missing 46；独立复核抽查无真实丢失，多为数学/上标/表格表示差异。
- **根因一**：_coverage_needle 取块前 40 字时把 `$...$` LaTeX 源码计入 needle，md/tex 渲染成不同数学表示 → 数学密集块成批误报。
- **根因二**：T3 修复在 TeX 标题加入 `\hspace{0.45em}` 后，_TEX_TITLE_RE 的 `[^{}]*` 遇到 hspace 的嵌套花括号直接不匹配 → 该标题在 TeX 侧没有候选（hanyu 186/liuqing 46 条标题误报）；即使匹配，_tex_to_text 也会残留 `hspace 0.45em` 文本。
- **修补**（bca/format_tools.py）：_coverage_needle 对含公式块只取公式之间最长纯文本段（纯公式块返回空 needle，不参与比对，失败方向=少报）；_tex_to_text 先整段去掉 `\hspace{...}` 参数；_TEX_TITLE_RE 支持一层嵌套花括号。
- **回归**：tests/test_bca_format_tools.py 新增 TestMathNeedle 3 例 + TestTexHspaceUnwrap 2 例；format tests 34 绿。真实书：hanyu missing epub 158→22、md 75→67、tex 276→188；标题 tex 186→12；liuqing 标题 tex 46→2、blocks tex 34→16；izuno 仍 0/0/0 consistent。剩余计数为数学/表格表示差异（后续 C5 可继续归一化，失败方向=少报）。
- **状态**：C5-G5 完成（2026-10-31，第一轮；剩余 math/table 表示差异挂账）。

## 病例 097｜PDF 书签层级倒挂（C4 评估后挂账，2026-10-31）

- **现象**（A3/B 复核 low，仅 PDF 验收检查件）：hanyu 书签里每章首个 subsection 层级为 2、后续同级为 3（liuqing 同）；印刷目录层级正常，EPUB/md/tex 目录正常。
- **根因**：TeX 用 `\chapter*`/`\subsection*` + `\addcontentsline{toc}`（星号标题不步进计数器），hyperref 自动书签层级在“每章首个 subsection”上算错，后续才回到正确值。
- **本轮评估**：尝试显式 `\pdfbookmark[level]` + `\addtocontents{toc}{\contentsline}` 替代 addcontentsline（沙盒探针与 hanyu/izuno 实书验证）。结果：可消除倒挂，但 hyperref 对“层级跳档”的绝对 level 处理需要按每本书实际出现的标题层级做映射（hanyu 无 section 层，h2/h3/h4 实际是 chapter/subsection/subsubsection 三级；直接固定映射会丢/压平书签），且 TeX 标题 golden/tests 需整体更新；收益仅限“PDF 检查件”的导航面板。
- **决定**：**挂账，不在 C 本轮实施**。PDF 交付物只作验收检查件（正式产品三格式 EPUB/md/TeX 的 nav/目录层级正常）；书签层级问题不影响内容/阅读。若后续要做：在 export_tex 里按全书实际标题层级生成 per-book level 映射 + golden 更新 + 真书回归，作为独立小批。
- **证据**：_regress/a1-recon/pdfbm/*.tex|pdf 探针、本轮 hanyu/izuno 实测（恢复原实现后 74/34/103 条书签与修复前一致）；实验代码已 revert（stage3_export.py 回到 HEAD）。
- **状态**：挂账（C4 评估完成，2026-10-31）。

## 病例 098｜check_format 脚注映射 — 反斜杠转义工件与 textcircled 圈码对不上（C6 脚注映射余项，2026-10-31）

- **现象**（B 复核 + 本轮 C6）：hanyu check_format footnotes tex 缺 2 条（id1781 p239、id2626 p320），EPUB/md 齐全；独立复核确认原文在 tex 中存在，属工具口径 FP。
- **根因**：① popo 脚注内容写作「① + 反斜杠 + * 这个符号…」（反斜杠转义工件），TeX 导出为 textbackslash{}*，_tex_to_text 剥命令后剩 *，而 _footnote_needle 保留反斜杠 → 对不上；② popo 内容「①② 这里的…」，TeX 脚注正文写作 textcircled{2} 这里的…（圈码命令形式），_tex_to_text 剥命令后剩数字 2 而非 ② → 对不上。
- **修补**（bca/format_tools.py）：_coverage_needle 统一去掉反斜杠转义工件（TeX 侧命令剥离后不留反斜杠）；_tex_to_text 在通用命令剥离前把 textcircled{N} 还原为 ①-⑳ 圈码字符。
- **回归**：format tests 新增 2 例（needle 无反斜杠、textcircled→②）；format 套件全绿。真实书 check_format footnotes：hanyu 113/113、liuqing 5/5、izuno 0/0，三格式 missing_total 全 0（修复前 hanyu tex 缺 2）。
- **状态**：C6 脚注映射余项收口（2026-10-31）；剩余 hanyu/liuqing blocks/titles 差异属数学/表格表示（C5 挂账）。

## 病例 099｜check_format 第二轮归一化 — TeX 文本符号/数学占比/罗马数字/无效 level 标题（C5-G5 第二轮，2026-10-31）

- **现象**：C5-G5 第一轮后 hanyu check_format 仍余 blocks（epub 40/md 81/tex 177）、titles 12；liuqing titles 1/1/2；复核确认为表示差异/数据语义，非格式丢内容。
- **根因与修法**（bca/format_tools.py）：
  ① popo 的 `\~` 等转义工件与 TeX 的 textasciitilde 写法不一致 → normalize 统一去掉反斜杠，_tex_to_text 先把 textasciitilde/textasciicircum/textbackslash 还原为符号；
  ② 数学占比 ≥50% 的块跳过文本覆盖比对（md/tex 数学表示不同，跨格式比对无意义；失败方向=少报）；
  ③ TeX 把 Ⅱ 写成 II → normalize 增加罗马数字折叠（Ⅰ-Ⅻ/ⅰ-ⅻ）；
  ④ 短标题（如「人名索引」+上标）互相包含但长度 <6 → TITLE_MIN_FUZZY 6→4（失败方向=少报）；
  ⑤ popo title 型块 level 无效时产品各格式都渲染为正文（hanyu 12 个“title 型非标题”块）→ _check_titles 只检查 level 1..6 的 title。
- **效果**：hanyu blocks epub 40→22、md 81→67、tex 177→163，titles 12→**0**；liuqing blocks 1/0/16→1/0/15，titles 1/1/2→**0/0/0**；izuno 仍 0/0/0 consistent；footnotes 三本全 0 缺失。
- **回归**：format tests 新增 4 例（罗马数字/短标题/无效 level 标题/数学占比跳过），format 套件全绿。
- **状态**：C5-G5 第二轮完成（2026-10-31）；剩余 hanyu/liuqing blocks 为数学/表格表示差异，登记 C5 余项。

## 病例 100｜check_format 第三轮 — md/EPUB 数学源码、\hspace 切分顺序、圈码标记（C5-G5 第三轮，2026-10-31）

- **现象**：第二轮后 hanyu 仍余 blocks 22/67/163、liuqing 1/0/15；复核为数学源码/命令顺序/圈码表示差异（非内容丢失）。
- **根因与修法**（bca/format_tools.py）：
  ① md 保留 `$...$`/`$$...$$` 数学源码、EPUB 保留 `<math>` 内容，而 popo needle 已剔公式段 → md/EPUB 侧同样剔数学段（`_clean_md` + EPUB `<math>` 去除）；
  ② TeX 标题的 `\hspace{0.45em}` 若落入数学切分段会被 `_tex_math_text` 剥成数字 0.45em → `_tex_to_text`/`_tex_math_text` 先整段去掉 hspace；
  ③ 圈码引用标记 ①-⑳/㉑-㉟ 跨格式呈现不同（正文/上标/textcircled）→ normalize 统一剔除。
- **效果**：hanyu blocks 22/67/163→**20/50/104**（titles 0）；**liuqing 1/0/15→0/0/0，check_format consistent=True**；izuno 仍 0/0/0；footnotes 三本 0 缺失。
- **回归**：format tests 新增 3 例（md 数学剔除、TeX hspace 先剥离、圈码归一）；format 套件全绿。
- **状态**：C5-G5 第三轮完成（2026-10-31）；hanyu 剩余 blocks 主要为表格/复杂数学表示差异，收益递减，登记 C5 余项。

## 病例 101｜EPUB nav 深度上限 2 层 → 默认 3 层（C5-G7 用户口径，2026-10-31）

- **口径（用户拍板）**：nav 默认 3 层；原本深度 ≤3 的书不受影响，更深的标题不进目录，但正文中仍是标题（h5/h6，不降级为正文）。
- **现象**：无「编」层书的 EPUB nav 只有 2 层（章 + 章下 H3），hanyu/liuqing 深层小节不进目录；audit `nav_missing_title` 报 240/121 条（均为深层小节，非内容缺陷）。
- **根因**：`stage3_epub._render_popo_body` 只把 `level == spine_level+1` 收进 unit.subs；`_emit_popo_body` 只生成「章 → 子标题」两级。
- **修法**（stage3_epub.py）：
  - 新增 `NAV_MAX_DEPTH = 3`；无「编」时 `max_sub_rel=2`（章 → 节 h3 → 小节 h4 = 3 层），有「编」时 `max_sub_rel=1`（编 → 章 → 节 = 3 层，不再加深）；
  - subs 改存相对层 `(rel, title, anchor)`；新增 `_sub_nav_tree` 折叠 nav 树；`_emit_popo_body` 生成 Section(h3) → Link(h4) 第 3 层；
  - 更深的标题仍按 `h{min(rel+2, 6)}` 渲染——正文标题层级保留。
- **audit 口径**（bca/audit_tools.py）：`nav_missing_title` 仍以 popo 为主参照（nav 变深后自然下降）；`nav_duplicate` 增加「主参照同名次数 ≥ nav 同名次数 → 合法重复」豁免（否则每节末「思考题」42 次被误报）。
- **验证**：
  - liuqing nav 101→**261**（depth 0/1/2 = 16/85/160），validate valid/broken 0，audit medium 135→**13**（nav_missing 121→0）；
  - hanyu nav 75→**188**（23/52/113），validate valid，audit medium 275→**163**（nav_missing 240→128，余额 H5/H6 超 3 层不显示，属口径）；
  - baci/defend/born nav 深度分布不变（仅 +1 封面条目，旧产物未重渲染），validate 全 valid。
- **测试**：新增 tests/test_stage3_nav_depth.py（7 例）；test_bca_audit_tools 39 例（新增合法同名豁免 + 超参照仍报 2 例）；stage3 相关套件全绿。
- **状态**：完成（2026-10-31），G7 用户口径落地。

## 病例 102｜check_format 数学密集书批量误报：'<' '>' 被当 HTML 标签吞掉（2026-10-31）

- **现象（math-stress 压测发现）**：gaoshu（高等数学）check_format missing 953/3051/2262（epub/md/tex）；
  逐段核对发现 md 清洗后正文 614K→361K 字符，单处吞 551 字符（含目标句），是系统性误报而非内容丢失。
- **根因**：`bca/format_tools._strip_tags` 的 `_TAG_RE = r"<[^>]+>"` 把数学不等式（`a < b 且 c > d`）
  连同中间文本当 HTML 标签整体剥掉；md/tex 清洗顺序又是"先剥标签再剥数学段"。
- **修法**（bca/format_tools.py）：
  1. `_TAG_RE` 收紧为只认"像标签"的片段（'<' 后必须紧跟字母/斜杠字母、内部不含 '<'）；
  2. `_clean_md` 先剔 `$...$`/`$$...$$` 数学段再剥标签；
  3. `_tex_math_text` 把数学段里的 '<' '>' 先换成全角（normalize 的 _narrow 会折回半角，匹配口径不变）。
- **效果**：gaoshu 修复后 missing blocks **epub 947 / md 946 / tex 960**（原 953/3051/2262）；
  剩余为数学脚注/数学标题的表示差异（titles 6/47/48），非内容丢失。
- **测试**：tests/test_bca_format_tools.py 新增 TestAngleBracketMathCaliber 4 例（不等式保留、md 数学剔除、
  tex 上下文保留、真标签仍剥）；format 套件 34 例全绿。
- **状态**：已修复（2026-10-31）；math-stress 用修复后工具重跑三本压测取干净数字。

- **追加（同日）**：nav/\`<title>\` 显示层对数学标题做纯文本降级（\`$\\Gamma$\`→Γ、\`\\mathrm{d}x\`→dx、
  分式→a/b；失败方向=原串）。math-stress 压测实测 gaoshu/qft/jixie 目录曾裸出 \`$...$\`；
  修改点 \`_nav_math_plain/_nav_text\` + \`_emit_popo_body\` 三处标题，正文标题仍走 MathML 不受影响。
  测试：tests/test_stage3_nav_depth.py 新增 NavTextTest 5 例。

## 病例 103｜图片资产能力 + 复杂表格图片兜底（C2-O1 / 用户表格口径，2026-10-31）

- **背景**：izuno p2 整页肖像三格式全丢（Stage1 无 image 块）；用户拍板：可还原表格转可解析表，
  高度复杂表格（多层表头/合并单元格/格内嵌图）走图片兜底，由 BCA 决策；MD/EPUB 无页概念，跨页表格需拼接。
- **新增 BCA 工具**（bca/image_asset_tools.py，26→30 工具）：
  - \`pdf_crop_image\`：页 + 归一化 bbox → PNG 资产（可多页纵向 stitch、dpi 36..400、重名加后缀）；
  - \`popo_insert_image\`：插入 image 块（asset/page/bbox/caption，dry_run+快照+审计+越界校验）；
  - \`table_fallback_mark\`：表格块组（可跨页）按块 bbox 裁图并写 \`render_as_image\` 标记；
  - \`table_complexity_scan\`（只读）：列数/合并/多层表头/表内图/超宽/行列不齐 → fallback|restorable|review。
- **渲染层**（stage3_epub/stage3_export）：image 块 asset 三格式输出；table 块 render_as_image → EPUB img /
  md 图片 / TeX includegraphics；前页/后页渲染补入 popo-only 视觉块（按 bbox 定序、防重复）；
  EPUB 资产注册与 md/tex 资产复制；资产路径守卫（禁绝对路径/.. 逃逸，失败方向=跳过不阻塞）。
- **能力压测**：jixie（机械设计手册）593 张表扫描 → fallback 93 / restorable 285 / review 21
  （91 张表内嵌图正是用户描述的"OCR 灾难现场"，由 BCA 决策兜底）。
- **测试**：tests/test_bca_image_tools.py（20）+ test_bca_table_fallback.py（18）+ test_stage3_image_render.py（9）；
  全量 48 文件测试链绿。
- **状态**：能力落地（2026-10-31）；izuno p2/hanyu p116 等数据应用见 C2-C/T2 任务。

## 病例 104｜TeX 数学导出两处根因：多重/畸形 \tag + 对齐 & 删成空串（task-10，2026-10-31）

- **现象（math-stress 压测）**：qft 40 处、gaoshu 24 处 xelatex 编译错误。分类：qft 28 处为 MinerU
  "双 tag"（\tag{2}\tag{2.41}，第一个是截断残片、第二个才是印刷编号）触发 amsmath Multiple tag；
  gaoshu 7 处畸形 \tag（未闭合 / 内含 \(...\)）吞掉后续数学；另有导出层 bug：\quad&x<0 的
  对齐 & 被 \_strip_alignment_amp 删成空串 → \quadx<0（未定义命令，且 EPUB alttext/MathML/md/tex 同损）。
- **修法**：① \_scan_math_tags/\_sanitize_math_tags（stage3_export.py，嵌套/转义/未闭合容错）——多个 tag
  **只留最后一个完整 tag**（与印刷编号一致），畸形整条删除，单个正常 tag 原样；接入 \_clean_latex 与
  \_tex_math_sanitize（md/tex/alttext 同源）。② stage3_epub.\_strip_alignment_amp 的 & 由删空串改为
  **替换为空格**（\& 仍保护为字面）。
- **验证**：qft 错误 **40→12**（Multiple tag 清零，tag 总数 1384→1356，保留 \tag{2.41}/\tag{3.174} 等印刷号）；
  gaoshu 错误 **24→0**（两遍 rc=0；畸形 tag 238→231；\quadx 归零）；页数/缺字符不变（qft 453、gaoshu 650，
  Missing char 0）；剩余 qft 12 错误逐字同旧 tex（Stage1 输入缺陷：empty \tag 公式/\left 缺分隔符/Double superscript），
  挂账不修。jixie 的 # 未转义/双下标同属 Stage1 边界外挂账。
- **测试**：tests/test_stage3_tex_math_sanitize.py 20 例（&→空格/\& 保留/单 tag 不动/多重留最后/畸形删/
  混合/幂等/双反斜杠不误判/md-tex 端到端）全绿；AGENTS 链与导出/表格相关测试全绿。
- **状态**：已修复（2026-10-31）；策略 B 由 Lead 拍板。

## 病例 105｜md/TeX 表格 colspan/rowspan 展开 + 表内嵌图可见化（task-8，2026-10-31）

- **现象**：① 合并单元格表在 md/TeX 侧行列错位（hanyu 27 张表中 10 张列数不一致；p372/363 等
  rowspan 组在 md 里错列），根因 \_walk 表格分支逐 tr 逐 cell 只取文本、丢弃 colspan/rowspan；
  ② jixie 表内嵌图 533 张在 md/TeX 100% 静默丢失（EPUB 保留），FIXLOG 046 所述"外置独立插图"实际未实现。
- **修法**（stage3_export.py，只动表格区）：\_table_cell_span/\_table_cell_text/\_table_cell_images/
  \_expand_table_grid；\_walk 表事件改为 (table, rows, images)。口径 A（Lead 拍板）：colspan 锚点格放文本、
  右侧置空；rowspan 锚点格放文本、下方置空；行数=tr 数（越界裁到表尾）；展开后非空文本多重集与旧口径
  不一致则回退旧口径（失败方向=不变）。P1：单元格保留可见占位（alt 优先/缺省 [图]），md 表后
  ![](images/…)、TeX 表后 \includegraphics（有 alt 补 \caption*）；图片走既有 \_copy_images。
- **验证**：hanyu md 26 表块 0 列不一致（修前 10 张不一致），9/9 目标表逐格 == 页图期望；TeX 26 longtable
  0 列不一致；表格区段字符多重集前后完全相同（纯位置重排）；jixie 533/533 表内图 → 占位+表后引用，
  md/tex 图片引用 889=356+533；hanyu xelatex 两遍 435 页/Missing 0/Overfull 38（前 tex 对照同为 38，
  非本次引入）；EPUB 未变（sha256 一致）。
- **测试**：tests/test_stage3_export_table_spans.py（11）+ test_stage3_export_table_images.py（6）新增；
  stage3_export/style_channel 等 165 例全绿；test_style_channel 增加"表格 pipe/空单元格属结构记号"归一
  （转义 \\| 仍是内容）。
- **状态**：完成（2026-10-31）。

## 病例 106｜BCA 读 JSON 不容忍 UTF-8 BOM（run_hanyu 会话文件，2026-10-31）

- **现象（image-cap task-9 发现）**：_regress/agent-runs/bca-b-001/run_hanyu/bca_session.json 带 UTF-8 BOM，
  未显式传 --pdf 的 BCA 调用在 \_load_pdf_from_session 读 session 时 json 解析失败（整个工具报错）。
- **根因**：bca/context.py 的 \_read_json 固定 encoding="utf-8"，Python json 遇 BOM 直接 JSONDecodeError。
- **修法**：\_read_json 改 encoding="utf-8-sig"（有 BOM 去 BOM，无 BOM 行为不变；写盘仍 utf-8 无 BOM）。
- **测试**：tests/test_bca_context_bom.py 新增 3 例（BOM json 可读 / 带 BOM session 的 ctx 能解析 pdf 路径 / 普通
  json 不受影响）全绿。
- **状态**：已修复（2026-10-31）。

## 病例 107｜izuno 断引 75 处修复（C3 数据侧，2026-10-31）

- **背景**：A3 独立巡检挂账「双开无闭」断引（v2 73→v3 71，段落口径 83 段），用户批准预算修复（原 ≤80 页，实施中因 24 组跨页需续页，
  Lead 批准上调至 ≤96 页，最终 96 distinct 源页 = 上限）。
- **做法**：按 md 段落→popo 块链精确映射 83 组；page/VLM 候选 + 页图亲读定位印刷「」→ 只对页图清晰可见者
  popo_update（块尾补闭引号 / 块内补「。」「」），dry_run→backup→逐块 post-verify；8 批共 **75 块**（≤83）。
- **结果**：md 段落「双开无闭」**83→23**（失配字符 100→25）；块级 quote_pair 162→161；jp_proofread 38→75 全部 low
  close-only（37 条是补闭引号后块级扫描器的镜像候选，开引号在相邻块/上一页，非新缺陷；语义 KPI 以段落级为准）；
  audit 0/0/0、check_format consistent、EPUB valid；内容守恒 popo 字符 +75 且差异只有「」+75。
- **挂账 23 段**：内容缺失（OCR 丢字）8 / 被插图或页末截断 6 / 预算用尽（续页未看）5 / 字符混淆或块边界歧义 3 /
  已读未能定位 2。继续修需追加页图预算 + 允许改字（用户口径）。
- **证据**：_regress/agent-runs/bca-prod-002/C3-断引修复报告.md、evidence/c3/（edit_report_final.json 75 条、
  decisions.json、页图与拼图、VLM 原始转写、kpi_paragraph.json）。
- **状态**：完成（2026-10-31），书面挂账接受。

## 病例 108｜izuno p2 整页肖像三格式恢复（C2-O1 数据应用，2026-10-31）

- **背景**：源书 p2 是整页扫描图（川端康成肖像 + 右侧竖排图注），无文字层；Stage1 只产出 1 条 text（图注），
  无 image 块 → EPUB/md/TeX 三格式整页肖像全丢。用户批准“裁图 + 图片块注入”新能力且要求必须做。
- **能力**（image-cap 阶段1，FIXLOG 103）：pdf_crop_image / popo_insert_image（带 dry_run/快照/审计/越界校验）。
- **落地**：page=2 bbox=[0,0,0.858,0.952] dpi=200 裁图 → assets/izuno_p2_portrait.png（780×1300，349098B，
  sha256 79a094a8e571e639…）→ popo_insert_image before_id=5（**不传 caption**：图注已是文本块 id=5，
  再传会重复）+ 新块 id=3347 → render_outputs 三格式。
- **验证**：EPUB valid/issues=0/broken=0、front_01 有且仅有 1 处 img（780×1300）、图注 1 次；md/tex 各 1 hunk
  （新增图片），其余逐字一致；popo 3315→3316，removed=[]、existing changed=[]，非空 content 文本多重集不变；
  nav 35 条/深度 1 无回归；C3 交付三格式与本轮同代码 baseline 0 diff（证明引号修复未受干扰）。
- **证据**：_regress/agent-runs/bca-prod-002/run/evidence_task7/（REPORT.md、页图、资产、三格式 diff、
  validate、popo before/after、审计日志）；回滚 snapshot 20261031-192631-8b3b。
- **状态**：完成（2026-10-31）。

## 病例 109｜md/TeX 注释区数学重复：MathML 文本与 LaTeX annotation 被同时取出（task-11，2026-10-31）

- **现象（Lead 亲读 gaoshu/qft 产物发现）**：md/TeX 的注释区出现重复内容——"f(x)f(x)"、"x0x_0"、
  "y=3x+2y = \sqrt{3x + 2}"；EPUB 无此问题。PDF 侧表现为公式重复显示。
- **根因**：stage3_export.\_walk 的 aside.footnotes 分支用 \_text_of(p)（BeautifulSoup get_text）取注文，
  把 MathML 可见文字（f(x)）与 <annotation encoding="application/x-tex">（f(x)）同时取出。
- **修法**：新增 \_footnote_text(p)——注文无 math 时仍走旧 \_text_of（纯文本逐字节不变）；含 math 时走
  \_inline_html_to_text 生成 MATHI 占位。md 的 [^id]: 定义、TeX 的 footnote 与章末注释列表全部改走
  token 通道（\_emit_note_md/\_emit_note_tex；注文内块级公式降级行内）。
- **验证**：gaoshu 注文“数学区外裸 LaTeX” 12→0、qft 1→0，相邻重复 token 均→0；纯文本注文逐字节核对
  gaoshu 6 条 / qft 8 条 0 差异；hanyu 92 条注文重渲 0 裸 LaTeX；TeX 错误不增（gaoshu 0、qft 12）。
- **测试**：tests/test_stage3_note_math_channel.py 13 例；stage3_export/footnote/render_consistency/anotation/
  merge/promote 与 stage2_toc 64/64、structure_rescue 65 全绿。
- **状态**：完成（2026-10-31）。

## 病例 110｜正文段首反斜杠连字符工件（Stage1 markdown 转义残留，task-11，2026-10-31）

- **现象**：QFT 产物 PDF/md 段首可见 "\- Expanding…"（109 处）；来源 Stage1 文本块以 "\- " 起头
  （Markdown 转义连字符）被当普通文本输出，md 裸出反斜杠、TeX 经 textbackslash 后在 PDF 可见。
- **修法**：新增 \_normalize_text_artifacts——只认「行首/段首 + 反斜杠 + 连字符 + 空白」的确定形态，
  去掉反斜杠保留 "- "；接入 md token 发射、TeX 纯文本转义、注文发射。其它位置/其它反斜杠一律不动
  （失败方向=不动，避免误伤正文合法反斜杠）。
- **验证**：qft md 段首工件 109→0，编译 PDF 文本层 109→9（-91.7%；余 9 处为段落合并后落在中位，
  超出行首边界，挂账）；gaoshu/hanyu 无足迹；TeX 错误数不变（qft 12、gaoshu 0），Missing char 0。
- **测试**：同 109（test_stage3_note_math_channel.py 13 例含 B 项正反例）。
- **状态**：完成（2026-10-31）；中位残留 9 处挂账（低优先，需更复杂的上下文判定）。

### 病例 107 追记｜C3 第二轮（用户追加预算+改字授权，2026-10-31 晚）

- 用户批准：页图/VLM 预算再增 ≤21 页、允许改字（仅“页图原样取回”，禁止生成式猜补）。
- 结果：修复 15 段 / 18 块（9 段段落级完全修复、6 段续块补引号、1 处竖排人名合并）；
  md 段落双开无闭 **23→14**、失配字符 25→14（累计 83→14、100→14）；5 处改字清单见验收包 C3-改字复核清单.md。
- 预算：新增页图 12 unique 源页（≤21）、popo_update 18 块（≤25）、VLM 0。
- 复检：check_format consistent/0、EPUB valid/0、nav audit 0；内容守恒 +31 逐字可归因；quote_pair/jp 为块级镜像候选（0 high/0 medium）。
- 仍挂账 14 段：块顺序错置（6 段）、跨插图续段（6 段）、ENT16 源书形态、ENT80 证据不足、块 442 新发现、ENT60 口径差异。
  继续需“结构性修复”授权（块重排 + 跨 image 合并）；ENT16 仅标注。
- 产物：izuno 已重渲染（含 C2 p2 肖像）；证据 run/evidence_task3b/（232 文件）；报告 C3-断引修复报告.md §8。

## 病例 111｜脚注映射工具面 + binding 渲染消费 + exam 链接审计（2026-10-31）

- **背景**：docs/BCA-脚注映射-挂账.md（用户 2026-10-30 提出）挂账的 marker↔注文映射本轮实现。目标：EPUB 脚注可点击、可回跳、可验收；失败方向=不动作（无 binding 文件=旧行为）。
- **新增工具面**（bca/footnote_tools.py，30→35 工具）：footnote_inventory（marker/注文清单+注释节 scope）、
  footnote_candidates（同页/章末书末注候选+confidence+证据）、footnote_bind（全量校验→dry_run→写
  workdir/footnote_bindings.json，旧文件快照+审计；任一条非法整批不写）、footnote_audit（悬空/歧义/未引用/
  可选 products 链接统计）、endnote_pair（章末/书末注释节按编号配对建议）。
- **渲染消费**（stage3_epub +721 行 / stage3_export +102 行）：load_footnote_bindings；marker→noteref 优先、
  未绑定回退旧规则；标题内 marker；多 marker→同一注文多回链；跨页/章末/书末注预校验+原位置抑制+兜底渲染；
  前后页 binding 路径；md [^id] 按 binding；TeX 自动编号不变。**无 binding 时 md/tex 逐字节不变**（5 本真书对照）。
- **exam**：exam/footnote_link_audit.py（覆盖率/悬空/重复 id/未引用/内容丢失；失败方向=少报）。
- **验证**：新测试 28（工具）+33（渲染）全绿；AGENTS 全链 0 失败；真实 binding 集成 smoke：baci 146 条 →
  EPUB noteref/回链 146/146、悬空 0、md 146/146、exam pass；defend 94 条 → 91 消费（3 条 text 型注文按口径忽略）、
  noteref 99、悬空 0、exam pass。
- **边界**：渲染层只消费 type=page_footnote 注文（text 型目标忽略、内容不丢；扩 text 消费挂账）；跨单元同注
  只首单元回链（防跨文件悬空）；认领失败注文兜底到最后一个内容页。
- **状态**：工具面+渲染层完成（2026-10-31）；真书试点（baci/defend）进行中，结果见追记。

### 病例 111 追记｜真书试点 baci/defend（2026-10-31 晚）

- **绑定**：baci 146 条（candidates high，全部同页 page_footnote）；defend 139 条（endnote_pair high 128 页脚注 + candidates 同页/符号 11；3 条 text 目标按口径排除、挂账）。
- **效果**：baci EPUB noteref 138→**146**（注文锚点/回链 146/146、dangling 0）、md 145→146；defend noteref 10→**147**（139 binding + 8 旧规则回退）、md 10→147；两书 exam pass、epub validate issues=[]。
- **页图复核**：18 页图 / 20 样本（含章末注跨页）**20/20 confirmed**（预算 ≤30）。
- **内容守恒**：EPUB 正文（去 aside）字符多重集改前=改后（baci 214986=214986、defend 553083=553083）；注文覆盖 146/146、139/139；md 仅脚注引用/定义变化；回归 hanyu/liuqing/izuno 无 binding 逐字一致。
- **残余**：① binding 模式跨单元脚注 id 重复（front/back 各单元从 fn_1 编号，baci/defend 各 7 组），已开 task-15（全局唯一 id + exam 跨文件重复检查）；② 3 条 text 型目标待渲染层扩展；③ baci qc 红黄/tex 6 条缺注为既有问题（另挂账）。
- **状态**：试点通过（数字见 _regress/agent-runs/bca-fn-001/pilot/REPORT.md）；task-15 修复后复跑收尾。

### 病例 111 追记（2）｜task-15 修复后试点复跑最终数字（2026-10-31 深夜）

- **baci**（146 binding）：EPUB noteref/锚点/回链 146/146/146、dangling 0、backlink mismatch 0；
  **跨文件重复 fn id 0（修复前 7 组）**、文件内重复 0；md 146/146、重复定义 0（修复前 7）；
  exam pass（bindings_valid=146、cross_file/duplicate/lost 全 0）；validate issues=[]；内容多重集与改前逐字一致。
- **defend**（139 binding）：EPUB 147/147/147（含 8 条旧规则回退）、dangling 0、backlink mismatch 0（修复前 1）；
  跨文件重复 id 0（修复前 7 组）；md 147/147、重复定义 0；exam pass；正文逐字一致、注文仅 7 个“※”前缀差异。
- **遗留回归**：hanyu/liuqing/izuno 无 binding 重渲染 EPUB 全文本逐字一致、md 字节级一致（839660/617130/475200 B）。
- **剩余挂账**：3 条 text 型注文目标（渲染层扩展 text 消费后补绑）；baci qc 既有 1 红/44 黄、baci tex 6 条既有缺注。
- **报告**：_regress/agent-runs/bca-fn-001/pilot/REPORT.md §12；结论：脚注映射“工具+渲染+审计+真书闭环”完成，
  互指/可点击性唯一残余（跨单元 id 重复）已关闭。

## 病例 112｜source_text_policy 三档接口落地 + 源字更正写闸门（2026-10-31）

- **背景**：docs/BCA-修复边界与责任分层.md §6（2026-10-30 用户拍板）：源字错更正力度是用户设置
  （silent / conservative 默认 / aggressive），不是我们替他决定；硬约束：只作用于源字错、aggressive 也只能
  “从页图/冗余材料原样取回”、禁止生成式猜补、每次修改留 diff+备份+回滚。此前 diagnose 只有参数、仅记录。
- **实现**：
  1. bca/policy.py：resolve_source_text_policy(ctx, params) 唯一权威 resolver；优先级
     工具参数 > 环境变量 BCA_SOURCE_TEXT_POLICY > 会话 bca_session.json > 默认 conservative；严格三档校验
     （非法值 BcaError，不静默降级）；POLICY_CHOICES/NOTES 单点定义。
  2. diagnose：改用 resolver，返回 policy_source 与分档 policy_note；findings/分类/action 口径不变。
  3. 写闸门：popo_update 新增 source_text_correction（默认 false）——true 时策略非 aggressive→
     BcaError(needs_human)；aggressive 下每条 edit 必须带非空 evidence（页图/冗余材料）；通过后仍 dry_run
     （默认 true）+ 快照 + 审计（含策略/来源/逐条证据）；不传 flag 时旧行为逐字节一致。
     popo_insert_text 不加闸门（结构/生成失败类，按硬约束不受源字开关影响）。
- **验证**：tests/test_bca_policy.py 35 例（解析/优先级/非法值/diagnose/闸门各分支）全绿；diagnose 11、
  mutate 64、contract 28、agent 11、pop_insert_text 17、context_bom 3 全绿；真实书只读 smoke
  （hanyu 447 页 / defend 333 页）：四级优先级与 policy_note 切换符合预期，三档 findings 完全一致
  （hanyu 185 条全为加工损伤→fix；defend 0）证明“只作用于源字错”；闸门 5 场景符合预期；副本 sha 不变、无备份/审计。
- **状态**：接口层完成（2026-10-31）；真实源字错识别/保守标注清单与 GUI 高级设置按约定后置（产品化 D）。

## 病例 113｜《圣殿》压轴案例修复（E1：结构重建 + 标题清理 + 错页/重复处置 + 两处导出窄修，2026-10-31）

- **背景**：用户指定的压轴案例（目录页「目录」二字未被 OCR → toc_entries=0 → 结构崩坏；缺页/错页/重复三症状）。
  基线：docs/BCA-压轴案例-圣殿.md、_regress/agent-runs/bca-saint-001/SAINT-BASELINE.md。
- **数据层修复**（BCA 工具，副本上执行，15 份快照可回滚）：structure_set 一次写 34 条 toc_entries（扫描页+printed_page，
  前言 offset7/正文+17）与正确前/后页（P5–7 封面/扉页/题词/题图回归、P15 归前言、P16–17 目录 keep=false）；
  popo 176 处标题清理（49 伪标题降级、34 真标题层级对齐、27 章「主标题——副题」拆分且副题逐字插入）；
  P65 错页块 4 个按页图归档、P330 同段重复去重、P40 噪声归档、P360 排比句不动；structure_rebuild tree。
- **结果**：toc_entries 0→34；audit high 32→0（total 123→17）；EPUB nav 9→41（7 前页+34 TOC）；QC 无 red；
  md 单文件 missing 3286→0；P5–7 内容回归、P16–17 不再进正文；内容守恒（块 3566→3588，33 处 content 改动逐条可归因）。
- **导出层窄修**（源码，`stage3_export.py` +49/−5）：
  1. 缺字形：`_TEX_TEXT_EXTRA` 补 ・→·、☑→√；导言区三语加 CJK 字符类 U+25CE（◎ 保留原字符）→ 圣殿 Missing char 21→0、
     latex_glyph 3→0；回归 hanyu 2→0、liuqing 0→0（xelatex rc=0 两遍）。
  2. `export_book` images_dir bug：旧实现取第一个存在的引擎目录，`mineru` 空壳目录导致 md/tex 图片漏拷（圣殿 tex images 1）；
     新增 `_resolve_images_dir`（与 build_units 同缓存口径、跳过空壳、回退 paddleocr/mineru/vlm；失败方向=空串）→ 圣殿 images 64。
     只读排查 hanyu/liuqing/izuno 不受影响（仅“mineru 空壳+paddleocr 缓存”布局会踩中）。
- **验证**：tests/test_stage3_export_fixes.py 新增 6 例；stage3_export 65 例等强制链 12 文件全绿；圣殿 TeX 412 页 rc=0、
  errors 0、Missing 0、NUL/FFFD/FFFF=0、裸 LaTeX 0；报告 REPAIR-ROUND1.md / REPAIR-ROUND2.md。
- **残余（挂账）**：后记 nav level（显示层）、tree 幻影 11+low、title_page_mismatch 1、tex missing 5（口径假象）、
  QC 黄（归档 5 块）、源文本 OCR/LaTeX 残迹 43（旧 EPUB 亦有 49）。
- **状态**：E1 压轴案例完成（2026-10-31）。

## 病例 114｜E3 窄修：R3 章末注守卫 + 导出层两处边界（2026-10-31）

- **背景**：E2 批量抽检发现 gaoshu page_footnote 98→1055（约 957 个 text 块被 R3 改判）；QFT 旧 tex 0 errors→新 12；condensed 新增 missing char 2。证据：_regress/agent-runs/bca-e2-001/evidence/（e3-r3-evidence.json、e3-r3-runs.json、e3-guard-eval*.json）。
- **A 根因**：R3（36bc8db 第 4-6 场）章末注判定只要求“连续 1..k 编号 text 块 + 后随任意 level>0 标题”。gaoshu 习题/答案/使用说明编号列表天然满足，且后随小节标题（level2 为主）→ 67 runs / 762 块误转；QFT 参考文献列表、condensed 习题列举同型。
- **A 修法**（stage2_common.py，规则层，本轮预算 1 条）：新增 _note_run_has_page_note_evidence 守卫：run 需满足 (A) bbox 页底（y0>=0.78）块占比 >=80%，或 (B) run 起点前 250 块内上标引用（仅“整段就是 ^数字/^圈号”的数学段 + Unicode 上标）覆盖 1..k >=60%（k<=3 全中）；两者皆无 → 不动作。另收紧 _note_marker 多字符 Unicode 数字（izuno 缓存实测 TypeError）。
- **三问记录**（docs/BCA-方向-2026-10-30.md §13.1）：① 可判定=编号列表无页底/引用证据，任何书同判；② 有产物层已验证修法=BCA 已在 defend/izuno/gaoshu 手工回退同类误转；③ 修完 BCA 少一步=不再逐条回退 page_footnote。失败方向=不转换。
- **A 离线/真书 before-after**：gaoshu 1055→108（stage1 98 + 10 条页底习题列表边角；672 条误转被挡）；qft 31→14；condensed 15→1；born 1→1；defend 196/196 保留（硬要求）；baci 29/29 保留（圈号上标引用路径）；hanyu 116→116（89 条例示列表不转）；liuqing 5→5（51 条书单/参考文献不转）；izuno 0→0（10 条 p296 語注候选无证据不转，数量不变）。
- **B 洞察**：旧 v2-review tex 0 errors 不是代码回归——旧导出把公式结构降级（旧 tex tag=0/array=50/left=511，新 tex tag=1356/array=184/left=623；旧产物丢公式不报错）。QFT 12/condensed 38 属 Stage1 输入缺陷（与 FIXLOG 109 同源：cdot 粘连/left 缺分隔/Double superscript/macro parameter），逐类挂账。
- **导出层窄修**（stage3_export.py，+10 行；不占规则层预算）：(1) dot+大写字母粘连补空格 → QFT 12→10 errors、pages 451 不变、Missing 0；(2) 数学段 AA→text{AA}（Å 文本壳）→ condensed Missing char 2→0、pages 343 不变、errors 38 不变。
- **验证**：单测 12 文件全绿（note-boundary 28、stage3_export_fixes 12、stage3_tex_math_sanitize 20、structure_rescue 65 等）；7 本真书重跑数据 evidence/e3-before.json / e3-after.json / e3-summary.json；提交前补证“同 after-popo 开/关守卫”对照（evidence/e3-noguard-compare.json）：hanyu/liuqing/defend 的 audit/QC 完全一致、format 仅 hanyu 33/47/101 vs 36/50/107（守卫略优），popo content 改动 0、EPUB recall 1.0 → 旧产物 format 0 与当前重跑的差异属既有漂移，非本守卫引入；报告 _regress/agent-runs/bca-e2-001/E3-ROOTCAUSE.md。
- **残余/挂账**：gaoshu 108 中 10 条为页底习题列表（pos 路径放行的边角误报，建议下轮“引用证据必需”再收紧）；hanyu/liuqing/defend 全量重跑 audit 漂移属 tree/title 类（old-R3 模拟 high 28/40 同值，证非守卫；真注数量不变/可解释）；condensed/QFT TeX 残余 38/10 errors 为 Stage1 输入缺陷挂账。
- **状态**：完成（2026-10-31），规则层预算 1 条用尽；代码改动留工作树未 commit。

## 病例 115｜BCA 归档同秒覆盖（popo_remove archive 丢记录，2026-11-01）

- **现象**：圣殿 L1/P4 同秒内两次 `popo_remove`，第二次归档写到同一个 `archive/removed_blocks_<同秒>.jsonl`，覆盖第一次 9 条记录，只能从 dry-run 证据补写 supplement。
- **根因**：`bca/context.py save_removed_blocks` 用 `open(path, "w")` + 秒级时间戳文件名，同秒多次即覆盖。
- **修复**：文件名唯一后缀（-2/-3…）+ 独占创建（`open(..., "x")`），遇到已存在（含旧遗留）也顺延；归档格式/返回语义/审计/回滚路径不变。
- **验证**：新增 2 例（同秒两次 remove 两个文件内容完整；预置归档不被覆盖），test_bca_mutate_tools 66 OK、contract 28 OK。
- **状态**：完成（commit 见 git log），圣殿已补写的 supplement 归档保留、不丢证据。
- **追记（task-27）**：圣殿 round3 supplement 9 条已由插入前快照 20261101-013210-f047 回填完整 block 字段（与 live 记录同源字段，content/type/page 逐字未改；旧 4 字段版本备份为 .before-backfill），main 2 + supplement 9 = 11 块与 popo 差异核对一致。

## 病例 116｜EPUB 前后页“整页图优先”过滤（圣殿 M1，2026-11-01）

- **现象**：圣殿 EPUB front_03（P4/P5 艺术扉页）在补入整页图后，仍残留重复 OCR 标题文字（圣殿/1959–1961/张向持 著/959-1961…）与 p004_img 局部图碎片。
- **根因**：前后页渲染走 Stage1 content_list，L2 只归档了 popo 块；content_list 同页 OCR 文字/碎片未被过滤。
- **修复**（stage3_epub.py，窄）：前/后页渲染新增“整页图优先”——popo 同页存在可渲染 image 块（bbox 归一化面积 ≥90%）时，过滤 content_list 同页 text/image/title/table 中与整页图 bbox 覆盖 ≥50% 的重复项/碎片，并补回整页图 bbox 之外的真实 popo 文字；page_footnote 不参与过滤（内容不丢）。无整页图/asset 不可用/bbox 非法/无 workdir → 完全保持旧行为（失败方向=不动作）。
- **验证**：新增 tests/test_stage3_front_page_filter.py 9 例（正反例/90% 边界/失败方向）；圣殿仅 front_03 变化（重复文字与碎片清除、两整页图在、其余 13 xhtml 逐字不变、nav 41、validate 0 issues）；hanyu/liuqing/izuno 回归 xhtml/图片/nav 不变（字节差为 EPUB 生成器非确定性）。
- **状态**：完成（未提交源码前 Lead 已亲验 front_03 无重复标题/碎片；另行安排独立复核）。

## 病例 117｜工具面合并 35→30（M1–M5，工具治理，2026-11-01）

- **背景**：用户指出"工具从 22 涨到 35，增加工具不是免费的"，要求审计后合并入口（不是删能力）。
  依据 `docs/BCA-工具面审计-2026-11-01.md` §2.2；原则：只合并入口、行为语义不变、失败方向不变；
  旧名从注册表移除（不做别名）；合并后工具面 **35→30**。
- **合并（文件：函数）**：
  - M1 `pdf_text` → `pdf_read(mode=page|search|vlm)`（bca/pdf_tools.py：pdf_read；search 实现并入；
    page 保留 vlm 布尔兜底并加 quality，vlm=强制逐页 OCR）；
  - M2 `backup` → `snapshot(action=create)`（bca/safety_tools.py：_snapshot_create_impl；审计记
    tool=snapshot/params.action=create；bca_agent/loop.py 同步）；
  - M3 `extract_facts` → `page_dossier(mode=facts)`（bca/read_tools.py：page_dossier 分派）；
  - M4 `endnote_pair` → `footnote_candidates(mode=endnote)`（bca/footnote_tools.py：_endnote_impl；
    only_unbound 两 mode 共用）；
  - M5 `popo_insert_image` → `popo_insert(mode=image)`（bca/mutate_tools.py：popo_insert 分派→
    bca/image_asset_tools.py:insert_image_impl 懒加载，避免循环 import）。
- **契约门禁**（tests/test_bca_contract.py）：EXPECTED_TOOL_NAMES 30；LEGACY_TOOL_NAMES 增 5 个旧名；
  DISPATCH_PARAMS 增 5 个 mode/action 分派（含枚举）；write 工具集合去 backup/popo_insert_image；
  新增各合并工具 mode/action 默认值断言；CLI list count=30。
- **验证**：**62 个测试文件全 exit=0**（bca 30 个测试文件，本批相关：pdf_read 56 / read_tools 67 /
  mutate 68 / image 21 / agent 11 / contract 29 / footnote 36 tests）；真书只读冒烟：
  pdf_read search 检索、page_dossier facts、footnote_candidates endnote 数字与旧
  _regress/agent-runs/bca-fn-001/tools-smoke/REPORT.md §2 逐项一致（baci/defend/hanyu/liuqing/izuno）、
  popo_insert(mode=image) dry_run、snapshot create→list→rollback 链路。
- **文档**：bca/README.md（清单 30 + 2026-11-01 合并映射 + 合并参数设计）、bca_agent/README.md、
  docs/BCA-工具台-v0.md §20。
- **状态**：完成（2026-11-01；按 AGENTS 未 commit）。工具面 30 冻结于此轮；观察项不变：
  search_everywhere（下里程碑 <5 次实际调用则退休）、table_fallback_mark（jixie 兜底批处理给第 2 次真实使用）。

## 病例 118｜TeX 图片过大越过页面被裁切（jixie 表格图片兜底实战发现，2026-11-01）

- **现象**：jixie 表格图片兜底后，TeX→PDF 有 **18 处图片越过页面边界、7 张高于页高**；典型 p409（旋转 90° 印刷的密封圈表，资产 1041×2081）PDF 底部约 45.5pt（~5%）被页边界裁掉，页底图注看不到；EPUB/MD/源图完整。
- **根因**：`stage3_export.py` 的图片发射只给 `width=\\linewidth`（img 事件与表内嵌图两处）。超高图宽度满足版心后高度超出版心，LaTeX 本身不裁，但 PDF 页边界把超出部分截断显示。
- **修补**（stage3_export.py）：新增 `_TEX_IMG_OPTIONS = "width=\\linewidth,height=0.92\\textheight,keepaspectratio"`，两处图片发射统一使用（宽/高双上限，LaTeX 取满足者缩放；普通宽图行为不变=宽度先满足）；封面独立路径（0.8\\linewidth）不动。
- **验证**：
  - 单测 5 文件全绿（test_stage3_export 65 / table_images 6 / export_fixes 12 / image_render 9 / render_consistency 18；断言同步新选项）。
  - jixie 真书：PDF **1675→1665 页**、越界图 **18→0**、高于页高 **7→0**、xelatex 错误 8 条同因同数、Missing character 0；703 处图片全部在页内，702/702 正文图带高度约束。
  - 真书回归：izuno 233→231 页、越界图 2→0、54/54 正文图带约束、错误 0/缺字 0；liuqing 298 页不变、2/2 图引用正常、错误 0/缺字 0。
  - 亲读：p409 修复前 PDF 物理页 1416（表体被切断、无图注）→ 修复后 1406（整表完整+图注在）；对照图 output/BCA验收-jixie-机械设计手册-2026-11-01/evidence/页图对比{,_高度约束后}/。
  - 证据：output/BCA验收-jixie-机械设计手册-2026-11-01/evidence/检查JSON/{tex-image-height-fix-regression.json,pdf-image-overflow-compare.json,pdf_fallback_page_map_v2.json}。
- **状态**：完成（2026-11-01，未 commit）；jixie 验收包 PDF 已替换为修复后版本，00-验收说明 §8 记录。

## 病例 119｜OCR 伪文字清理能力（readability_scan check=pseudo_text + 圣殿测试集清理，2026-11-01）

- **背景**：用户 2026-11-01 批准"生成失败伪文字清理"能力方向；政策已写入 docs/BCA-修复边界与责任分层.md §4.1（图片内文字被 OCR 成正文 / 幻觉循环 / 乱码串 → 归档式删除 + 裁图兜底；失败方向=不动作，证据不足不删）。
- **能力**（bca/scan_tools.py）：`readability_scan(check=pseudo_text)`（13→14 项，只读、只报候选、失败方向=少报）——六信号：image_overlap（text bbox 被同页 image 覆盖≥80% 且长文本/可疑）、ngram_loop（n-gram 循环）、char_run（同字符长串/U+FFFD/控制符/CJK 低唯一字符率）、kana_noise（中文书里平假名噪声；日文书跳过）、mojibake、pdf_text_mismatch（给 PDF 时 8-gram 命中<50% 且块在图片区域内）；参数 max_candidates/min_len/pages/use_pdf_text；无 PDF/无块表软失败。
- **防误报（本轮最重要回归）**：初版 CJK 低唯一字符率对英文整本误报（defend 860 / born 929 / qft 1593 条）→ 改 CJK-only + 阈值 0.15 + 同字符长串限非拉丁 + kana 需平假名 + ngram 加严；补英文/日文/电话号/目录点线/片假名专名负例。11 本只读普扫：hanyu 2/izuno 1/gaoshu 4/jixie 1 经页图复核均为正常内容（表格/公式/文学重复/点线），未误报。
- **清理链路**（复用现有工具、不新增工具）：`pdf_crop_image` 裁图 + `popo_insert(mode=image)` 兜底照片 + `popo_remove` 归档删除。
- **圣殿测试集**（暂存副本，live 只读）：round3 8 候选 → 删 4（P40/289、P40/290、P253/2414、P116/1020，其中两条先补图再删）、留 4（P63/P87 真实印刷省略号、P15 摄影署名、P371 ISBN，失败方向=不动作）；另经 Lead 批准扩展同页同照片区 P40 283/284/285/287/288 五块一并清理 → 共删 9 块 + 插入 2 图。popo 3576→3569（保留 3565 块逐字节一致）、structure sha256 不变、归档 3 个 jsonl 9/9 可找回、4 快照可回滚；重渲染后 pseudo_text 7→2（保留项 low）、14 项巡检/diagnose 42 findings 与基线一致、EPUB validate valid、三格式被删片段清零、compare_epub_text real_loss=8 全归因被删伪文字。
- **准入**：普遍性扫描 11 本 → 真实信号仅圣殿 1 本 → **检查项准入未达 ≥2 本，按观察项/待定处理**（bca/README.md 已标注；全库回归继续积累第 2 本证据前不视作已固化）。
- **测试/证据**：tests/test_bca_pseudo_text.py 30 例 + scan_extra 57 + scan_tools 67（计数 13→14 同步）+ contract 29 全绿；docs/BCA-OCR伪文字清理-2026-11-01.md；_regress/agent-runs/bca-ocr-clean-001/{REPORT.md, evidence/00-14}。
- **状态**：完成（2026-11-01，未 commit）；能力可用、清理链路已验证，检查项观察项。

## 病例 120｜compare_epub_text 把 MathML annotation 当正文（数学书假差，2026-11-01）

- **现象**：全库回归批 1 发现：gaoshu（高等数学）旧/新 EPUB 对比报 chars 265,543→605,575（+128%）、
  real_loss 2,998 条、missing_5grams 27,914——但逐字符复核显示正文几乎完全一致。
- **根因**：EPUB 数学章含 `<annotation encoding="application/x-tex">LaTeX 源码</annotation>`（FIXLOG 044 有意为之，
  阅读器不显示，供复制公式）。`bca/epub_read_tools.py::_read_epub` 存 raw 后由 `_clean_fragment` 去标签，
  annotation 里的 LaTeX 文本被当正文参与段落/5-gram 对比 → 新产物多出的 annotation 被算成新增内容。
- **修补**（bca/epub_read_tools.py）：`_read_epub` 读入即剔除 `<annotation …>…</annotation>`（正则大小写/跨行容忍），
  texts/flat/段落/nav 同口径；`_COMPARE_NOTE` 增口径说明。
- **验证**：新增 `tests/test_bca_epub_tools.py::test_mathml_annotation_ignored_in_compare`（只差 annotation 的两版判零差）；
  test_bca_epub_tools 30 例 + test_bca_contract 29 例全绿；真实 gaoshu 复核：
  chars 265,543→265,840、real_loss **2,998→13**、missing_5grams **27,914→1,339**（残余为旧产物全半角标点/省略号
  归一化，已按 F3/F7 分类为观察项）。
- **状态**：完成（2026-11-01）。全库回归证据：_regress/agent-runs/bca-lib-regress-001/evidence/gaoshu/compare_epub_postfix.json。

## 病例 121｜md/TeX 导出双缓存书丢图（导出层引擎选择错位，2026-11-01）

- **现象**：全库回归批 1 亲读抽检发现：民法总论（minfa）产品 PDF 只剩图题「图 1-1 抗辩的分类」、图本身消失；
  md/TeX 图片引用 91→4（EPUB 正常 91）。高等数学（gaoshu）md/TeX 图片引用 111，少于正文应有量。
- **根因链**：stage3_export.build_units 选 Stage1 缓存按硬编码顺序（structure.engine=hybrid → vlm → mineru
  → paddleocr），双缓存书永远先命中 mineru；而这两本的 popo_blocks source_id 来自 paddleocr（minfa
  90/90 图片+页码对上；gaoshu 来自 mineru，195/195）→ units 里 image source_id 映射错位，md/TeX 丢图。
  EPUB 路径用流水线本次 engine，故正常。另有第二处同类问题：export_book 的 _copy_images 仍用
  _resolve_images_dir（同一硬编码顺序），会出现「units 引用 paddleocr 图名、拷贝却用 mineru 目录」的悬空。
- **修补**（stage3_export.py / pipeline.py）：
  - 新增 _select_engine_cache()：候选缓存按「popo image 块 source_id → content_list 图片路径命中率 + 页码一致率」评分；
    显式 engine（pipeline 传入）或 workdir 的 stage1_engine.json 优先（双缓存都能映射时唯一权威）；全 0 时保持旧顺序（不动作）；
  - build_units / export_book 共用该选择（units 与图片拷贝同源，绝不错位）；pipeline 传本次 engine 并写
    <workdir>/stage1_engine.json；
  - 失败方向：无 image 块/无缓存/命中率全 0 → 旧行为不变。
- **验证**：新增 tests/test_stage3_export_engine_select.py 7 例（命中率选择/页码 tiebreak/显式 engine/stage1_engine.json/
  单缓存旧行为/无 image 块不崩/md·tex 共用）；test_stage3_export 65 + table_images 6 + export_fixes 12 + image_render 9 全绿。
  真书：minfa md/tex 图片引用 4→91、TeX 图片文件 93（92+封面）、xelatex 0 错误、PDF 594 页；亲读产品 PDF p25
  图 1-1 图形恢复（仅图题重复=既有显示口径，观察项）。gaoshu 按 popo 真值源选 mineru：EPUB 196 图/refs、md/tex 111、
  xelatex 0 错误、672 页；旧产物图片 214 文件但仅 37 refs（历史混合来源），新产物 196 refs 属改善，作为 delta 观察记录。
- **状态**：完成（2026-11-01；批 1 矩阵已按修正后重算，23/23 PASS_WITH_OBS）。证据：_regress/agent-runs/bca-lib-regress-001/。

## 病例 122｜TeX 图题重复（图 alt 与图注段同文双份，2026-11-01）

- **现象**：全库回归批 1 亲读 minfa 产品 PDF：图 1-1 下方出现两行完全相同的图题。
- **根因**：stage3_epub._render_popo_body 的 image 块同时发射 <img alt=图题> 与 <p><small>图题</small></p>。
  EPUB 中 alt 不可见无重复；md 中 alt 是替文本不显形；TeX 发射器把 alt 转成 \caption*{…}，
  与图注段同时可见 → 图题重复两行（凡有 image_caption 块的书都会中）。
- **修补**（stage3_export.py）：新增 _drop_duplicate_img_captions(events)，TeX 渲染前若 img 的 alt 与紧随其后
  的图注段归一文本相同 → 该 img 不再发射 \caption*（保留图注段，可见文本只一份）；
  失败方向=不动：alt 空/下一事件非段/文本不同 → 原样保留；md/EPUB 不改（md 的 alt 是替换文本）。
- **验证**：tests/test_stage3_export_table_images.py 新增 3 例（去重/异文保留/md 不改）+ 原 6 例全绿；
  真书 minfa：交付 tex 图题出现次数 2→1、\caption* 消失；重编译 PDF 584 页（原 594）、xelatex 0 错误、缺字 0；
  md/tex 图片引用 91/91、EPUB 92 图不变。
- **状态**：完成（2026-11-01；批 1 矩阵按重渲产物更新）。

## 病例 123｜未传 --translate 时三格式译语不一致（EPUB 原文 / MD·TeX 译文，2026-11-01）

- **现象**（全库回归批 1 findings F1）：born/callme/feeling 三本书缓存目录里有 stage4 落盘的
  translations.json（旧版中文译本），重跑流水线不带 --translate 时：EPUB 输出英文原文，而 md/TeX
  导出层按磁盘 translations.json 输出中文译文 → 同一次运行三格式语言不一致；文件命名也缺 _cn 后缀。
- **根因**：EPUB 的 translations 只在本次运行 Stage4 时得到（局部变量），未跑翻译时为 None；
  md/tex 的 stage3_export.build_units 则始终读磁盘 translations.json。两处口径分裂。
- **修补**（pipeline.py，用户 2026-11-01 拍板「三格式统一译文」）：
  - 新增 _load_existing_translations(work_dir)：未传 --translate 时读取磁盘 translations.json
    （只认 {"translations": {...}} 内层；空/损坏/平铺旧档 → None 不动作）；
  - 新增 _epub_langs(export_lang, has_trans)：EPUB 语言决策与 stage3_export.export_book 完全同口径
    （auto/trans→trans；orig→orig；both→orig+trans）；
  - Stage4 else 分支加载已有译文，log 明示；trans_lang 归一为 "zh"（与 md/tex 的默认一致），
    译语文件统一 _cn 后缀、译文元数据 language=目标语言。
  失败方向：无 translations.json / 坏档 → 仍原文输出（旧行为不变）。
- **验证**：新增 tests/test_pipeline_translation_reuse.py 10 例（加载/坏档/空/平铺/auto/orig/both 决策）全绿；
  真书回归 born/callme/feeling（--skip-mineru --skip-deepseek，不带 --translate）：三格式均输出
  *_cn.epub / *_cn.md / *_cn.tex，md 正文 CJK 占比 0.978/0.988/0.672（feeling 含英文引文），EPUB nav 中文；
  三格式语言一致。矩阵中这 3 本的旧基线为不同语言，内容对比改标注 N/A（见 findings F1 处置）。
- **状态**：完成（2026-11-01）。

## 病例 124｜Stage2 章首标题丢失（章号 banner 版式，D1；2026-11-01）

- **发现**：冷启动验收《城市与国家财富》（user 2026-11-01 批准的 3 本门禁书之一，teammate coldstart-chengshi 独立发现）：
  该书 14 个章首标题全丢、nav 23 条错位（批注页章题被当章边界、第十四章丢失），只能靠 BCA 数据修复（恢复 14 章题 + 重渲）救回。
  同族信号也出现在批 1b（Stage2 重跑 25 本中 7 本 toc 归零/结构漂移）。
- **根因**（popo/convert.py 页眉分类 + popo.filter_title 候选）：「第X章」章号在装饰 banner 里被引擎标 header、章名是独立
  text 块（无 text_level）→ 两者都不是 title 类型，filter_title 候选集为空，Stage2 从未见过章首标题；
  另一种版式是完整章题（「第X章 章名」）作为页眉每页重复 → R2 规则整类当运行头丢弃。
- **修补**（popo/convert.py，窄守卫；失败方向=不动作）：
  - **R3**：页顶唯一「第X章」章号 banner（y2≤0.22）+ 同页章名（任意上下位置、gap≤0.30、短、无句末标点）→ 合并成
    完整章题升 title；章名里的脚注上标工件（$^{1}$）剔除；
  - **R3b**：完整章题页眉每页重复时，**第一次出现**（章首页）晋升 title，其余仍按运行头跳过；
  - **章题去重**：同一章号只保留最先恢复的章题，防页眉 OCR 变体（蠲材/蠸材）制造重复章题；
  - 完整章题 banner 不直接全量晋升（页眉常是完整章题，OCR 变体逐页不同）；找不到章名/不成形状 → 维持旧行为。
- **验证**：tests/test_convert_rules.py 25 例全绿（新增 R3/R3b 12 例：合并/远距/跨页/重复 banner/重复完整章题首现/
  章号去重/脚注工件/正文位旧行为等）；真书 chengshi 重跑（缓存复用，18s）：14 个章首标题全部恢复、
  **nav 20 条**（与 BCA 人工修复后的 20 条一致，不再需要手工恢复章题）；saint/baci/izuno 冒烟 nav 53/52/9（旧 54/51/9，±1 观察）。
  全量 65 个测试文件回归通过（见 _regress/final_tests_round8.log）。
- **遗留**（下一步）：①批注/评语节标题仍被 Stage2 当章题（产生重复 nav，需 D6/后页范围口径）；
  ②D6 印刷目录页单块 OCR（c03）的目录条目本地回退尚未实现；③批 1b 7 本 toc 归零需在 R3 后重跑复评。
- **状态**：代码修复完成（2026-11-01）；产品数据未动；D6 挂在下一步。

## 病例 125｜印刷目录页被 OCR 合并成整页单块 → toc_entries=0（D6；2026-11-01）

- **发现**：批 3 findings H1（c03《中国改革年代的政治斗争》）：PaddleOCR 把目录页 p29-31 输出成整页单块 text，
  无独立行块；Stage2 轻量兜底按目录页行提取 → toc_entries=0、nav 层深退化（qc 红「检测到目录页但无目录条目」）。
  同类：批 1b 中 zhongdang/chengshi 等书 Stage2 重跑后 toc 归零（旧结构 toc 来自旧管线遗留）。
- **根因**：_find_toc_page 只认独立「目录/Contents」标题行；PaddleOCR 整页合并块里标题行可能缺失/被并入，
  目录页探测失败 → 规则兜底不启动；另外伪造目录判定用 toc_pages（只保留 ≤25 页）为空时会把合法 LLM
  toc_entries 全丢弃。
- **修补**（stage2_common.py，窄守卫；失败方向=不动作）：
  - _find_toc_page 增加第二判据：前 60 页内点线引导行密度（≥4 行且占非空行 ≥50%）→ 识别为目录页；
  - 新增 _TOC_DOT_LEADER_RE：点线紧贴页码（如「阴影……1」）形态优先提取（旧条目尾正则要求点线与页码间有空格）；
  - 规则兜底与伪造目录判定共用同一个本地探测结果：探测到目录页即视为「目录页存在」（即使 >25 页，如 c03 P29），
    避免合法 toc_entries 被伪造判定整批丢弃；降格标题仍只用 ≤25 页集合（防 mini-TOC 误伤）；
  - _rule_toc_level 补「第X节」→ 3 级。
- **验证**：tests/test_stage2_toc.py 新增 3 例（点线密度检测/负例/无空格点线条目提取），67/67 通过；全量 65 测试文件 0 失败。
  真书：c03 重跑 toc_entries 0→54、EPUB nav 层深 2→3（批次 3 原产出 nav 76/层深 2）；
  批 1b 重评 7 本 TOC 归零书：zhongdang 0→114（与旧结构 114 一致）、chengshi 0→16（与旧结构 16 一致）、deu-en 0→5；
  nav 条目：naissance 18→25、chengshi 10→19、deu-en 50→76、zhongdang 103→131、izuno 9→11。
- **覆盖边界**（不动作，记录）：callme/izuno 目录页在 Stage1 缓存里无文字（图片型目录），无法规则提取；
  naissance/quanqiu 旧结构 toc 来自 PDF outline（病例 028 已弃用 outline），当前管线不再采用——属设计取舍，不是回归。
- **状态**：完成（2026-11-01）；下一步：用修复后代码重跑批 1b 全量、复核 exam 金标与冻结门禁。

## 病例 126｜用户验收反馈：标点误伤人名 / 图注无样式 / Unicode 上标脚注不可绑（2026-11-04）

- **来源**：用户检查 3 本冷启动最终成品（TeX PDF）后反馈：①《城市与国家财富》第一章标题脚注无链接；
  英文人名里的点被转成中文句号（Robert H. Jacobs → Robert H。 Jacobs，另 St./Mrs./U. S./H. St. L. B. 等）；
  ②《秦汉史讲义》古籍影印页 OCR 文本进正文、跨页断句失败、脚注映射仅部分、图注无独立样式；
  ③《中國36問》小节开头作者署名行与多余编号无特殊处理（观察项）。
- **修复 1（渲染层标点，stage3_epub._convert_punctuation）**：ASCII 句号不再无条件全角化；新增拉丁上下文保护
  （常见缩写白名单 St./Mrs./Dr./etc./vs.…；点后紧跟字母；点后空格+大写；单大写首字母链；缩写中间点），
  "4I.①" 这类编号后接圈码仍按旧口径转全角（不破坏旧产物）。旧成品 96 处单字母缩写内点误转 → 最终 0 处；
  人名/缩写 ASCII 点 96 处全保留（三格式+PDF 文本层核实）。tests/test_stage3_punctuation.py 8 例。
- **修复 2（图注样式，stage3_epub/stage3_export）**：图注/表注从正文 no_indent 段落改为独立 caption 通道：
  EPUB p.caption（居中、0.88em、text-indent:0）、MD 斜体独占段、TeX \begin{center}\small；图注事件与 img alt 去重逻辑同步。
  测试：test_stage3_export_table_images.py 新增 3 例；style 通道真实副本对拍仅对"有意标点/斜体变化"做归一化。
- **修复 3（脚注工具 Unicode 上标，bca/footnote_tools.py）**：`_marker_key` 支持 ¹²³…（旧实现 isdigit()=True 但 int() 抛错），
  `_marker_occurrences` 新增 unicode_sup 形态（并跳过 m² / 10³ 单位上标）；测试 4 例。
- **真书结果**：
  - chengshi：标题 ¹ 绑定 1/1（EPUB noteref 1=绑定数，MD [^1] ref=def=1，footnote_audit findings 0→0）；
    旧 96 处误转点 → 0，四类缩写残留（St./Mrs./U. S./H. St. L. B.）修复后 0；三格式重渲，TeX 222 页 0 错 0 缺字。
  - qinhan：16 块古籍影印 OCR 乱码归档（3,056 字可找回）+ 裁原图 9 张 + 图注，三格式图 56→65；
    3 处跨页断句（两…千多年 / 根…两种学问 / p379）合并连续；脚注绑定 456（noteref/TeX footnote 456，244 未绑按口径挂账）；
    图注三格式样式生效（PDF 10.9pt 居中）；TeX 518 页 0 错 0 缺字。
  - 36問：作者署名行按正文排版未改（如需居中 byline 属新增样式能力，挂起）。
- **交付**：output/BCA成品-BCA处理-2026-11-04/（chengshi/qinhan 复修版 + zhongwen36 冷启动版；EPUB+PDF）；
  修复记录 _regress/agent-runs/bca-review-fix-001/{chengshi,qinhan}/REPORT.md。
- **状态**：完成（2026-11-04）；全量 66 测试文件绿；独立 verifier **AGREE**（复核报告 _regress/agent-runs/bca-review-fix-001/verify/REPORT.md：两本成品维持验收、无高/中危未报告问题）。


## 病例 127｜文档治理与开发路线——旧“当前”叠加掩盖未收敛事实（2026-11-05）

- **现象**：根 HANDOFF、收敛看板和多份交接同时自称当前入口；2026-11-01“收敛冻结”与 2026-11-04 用户验收暴露的通病并存。新 Agent 容易把历史 ACCEPT 当成当前稳定，或把单书数据修复当成类问题关闭。
- **根因链**：每场新结论叠加在旧交接顶部 → 当前事实、长期原则、病例史和阶段计划没有分层 → 旧状态没有统一失效标记 → “零新增工具 / QC / 独立复核”被误当成充分收敛证据 → 单书手工补丁掩盖通用能力和默认门禁缺口。
- **修补（文档）**：重写根 `HANDOFF.md` 为唯一当前入口；重写收敛看板为“验证重开 + 类问题关闭门槛”；5 份 BCA 交接及旧路线图／待办加历史归档标识；`AGENTS.md`、`docs/BCA-研发闭环.md` 增加类问题分级、跨书证据与每轮文档同步义务；`wiki/00-index.md`、`FIXLOG.md` 明确病例史不等于全局状态；修正 README 过期病例计数和 `bca_agent/README.md` 的旧下一步。
- **架构提议**：新增 `docs/adr/0001-bca-agent-runtime-host.md`，状态 Proposed。基于 DSH 官方仓库的架构、Python SDK、pi-ai、多模态、MCP、审批与 sandbox 文档，建议优先做暂存区最小复用验证，而非续写通用 Loop；明确预览版升级、Windows partial 文件沙盒、网络／凭据边界、默认无限权限与日志上传等风险。该 ADR 不是采用决定，未启动 spike。
- **回归证据**：纯文档变更，未改产品代码，未伪称重跑测试或真书；`git diff --check` 无空白错误（仅 Git 的 LF→CRLF 提示）；自定义本地引用检查覆盖 38 个 Markdown／代码路径引用，missing=0；DSH 结论引用官方一手资料，运行时适配仍未验证。
- **状态**：文档治理与维护规则已落地；开发端泛化循环继续，领域缺陷不等 Agent 内核；DSH 最小验证及是否正式采用待开发者批准。


## 病例 128｜模型视觉表 / GUI — 纯文本误放行与 qwen3.7-max 快照误归一（2026-11-05）

- **现象**：SageRead 三条历史视觉缺口同步检查显示 BC 漂移：`qwen3.7-max` 基名误放行、`qwen3.8-2.4t-a95b` 与 `gpt-4-0613` 缺精确拦截。将基名改为纯文本后，原日期归一还会把后期视觉快照错误继承为纯文本。
- **根因链**：官方当前文档确认基名 `qwen3.7-max` 等同 2026-05-20 纯文本快照，而 2026-06-08 快照新增视觉；精确表与日期归一都按“基名跟随最新快照”的旧假设维护 → 基名能力纠偏后，后期快照被基名覆盖。
- **修补点**：`gui/src/lib/vision-map.ts` 三条精确 false 行；`CAPABILITY_VARIES_BY_SNAPSHOT` 对 `qwen3.7-max` 禁用日期剥离，已知快照查精确行，未收录新快照沿用未知默认。`gui/src/lib/__tests__/vision-map.test.ts` 固定三条拦截、早期/后期快照与普通日期归一。
- **回归**：新测试先失败后通过；GUI 16 文件 98/98、`pnpm --dir gui build` 通过；SageRead `maps-sync-check` 298 行一致，主应用视觉 81/81 + 3 RESOLVED、思考 69/69、热更新 35/35。AGENTS 十一项 Python 测试通过。`_regress/release-050-vision/` 四本暂存书以 Stage 1/2 缓存重跑并亲读 EPUB 目录/章首；Born QC 绿、hanyu 黄，feeling_great 1 条与 izuno 3 条既有未锚标题不变，未宣称真书 QC 全绿。
- **状态**：视觉表与快照语义已同步修复；其他结构缺口与 BC 下一轮开发不在本病例范围。未 commit、push 或发版。


## 病例 128A｜contd 写通道与删块守卫——非法引用与删块悬空（2026-11-05）

- **现象**：秦汉 id49 `contd=52` 指向后来被归档的影印 OCR 块，删块后可形成悬空引用；写通道也允许写入负数、非整数或不存在的 contd 目标，删除时不检查其他块是否指向目标。
- **根因链**：`popo_update` 的 contd 字段原样直通 → `popo_insert` 可带入不存在目标 → `popo_remove` 只校验被删 id 是否存在，不查入边 → 渲染消费侧把 contd 当块间引用，出现静默断链或错误拼接风险。
- **修补**（`bca/mutate_tools.py`）：新增 `_checked_contd`（只许 -1 或实际存在 id，bool/浮点/字符串/其他负数/不存在 id 全拒绝）与 `_dangling_contd`（只查入边）；update、stage1 insert 共用；insert 在构表后按实际 work ids 校验，避免未来静默 skip 白名单放行不存在 id。`popo_remove` 新增 `clear_contd=false`：dry_run 返回 dangling；未授权时在任何快照、归档、写盘、审计前拒绝；显式授权后仅把指向已删块的 contd 置 -1，清引用与删块同一原子写、同一快照、同一审计，绝不自动重连下一块。
- **边界**：不校验自指/环；`table_merge`、`render_as_image.block_ids` 只登记为后续调查项，未声称已修；被删块自身出边交由后续巡检和页图判断，不扩大本守卫。
- **回归**：TDD 证据 14 个真实先红方法 + 4 个接受性用例；`test_bca_mutate_tools.py` 86 OK、`test_bca_contract.py` 29 OK、pop_insert_text 17 + image_tools 21 + style_channel 54 + agent 11 OK。静默 skip 变异证明按 items 推算 id 会制造悬空，按实际 work ids 会拒绝。独立 reviewer 两轮均 Approved。
- **状态**：**通用写守卫已实现**，未改任何真书数据，未接入 contd_chain／默认验收门禁；跨页连续性问题不得据此写成“类问题已收敛”。


## 病例 129｜contd_chain 第 15 项只读检查——渲染判定校准（2026-11-05）

- **现象**：初版 contd_chain 把 qinhan 2333→2340 与 saint 50→52 报为 blocked，但这 2 条实际被规则回捞正确合并；defend 829→830 的 style=epigraph 声明实际断链却漏报；qinhan 485→489 还把正常 page_footnote 误指为 blocker，真正阻断是后面的 image。
- **根因链**：初版按块类型局部推断，没有模拟累计段落的规则回捞和第二遍 `<p>` 合并 → 可读但本应合并的中间文本被当成抢占段落 → 产生误报；未建模 style 容器 → 真断链漏报；killer 选择未跳过 passive 块 → 证据归因错误。
- **修补**（`bca/scan_tools.py`）：复用 stage3 helper 做全文档段落状态机（contd 目标 → 规则回捞 → 另起一段），按 unit 复现第二遍合并；`popo.styles.block_style` 识别风格容器；killer 选择跳过 passive；无资产 image/table 明示未建模范围。tests/test_bca_scan_contd_chain.py 增加真实形态、被动归因、无资产和文案用例；tests/test_stage3_merge.py 增加规则回捞、style、无资产表征。`bca/README.md` 注册第 15 项并同步语义。
- **回归**：contd_chain 41、merge 44、scan_tools 67、scan_extra 57、contract 33、pseudo 30、mutate 86 全绿；10 本书 1134 条可测声明经独立预言机 0 误报/0 漏报，729 条不可判探针如实跳过；75 条正常 layout 与 3 条真断句无新增噪声；2333/50 不再误报，defend 829 正确报出，485 blocker 正确指向 image 488。
- **状态**：**只读检查能力已实现**，未接入默认验收门禁，未把候选当自动修复指令；未处理 table_merge/render_as_image.block_ids 与数学/脚注/跨表合并等未建模范围。

## 病例 130｜DSH rc2 spike——官方发行物不可托管、SDK 无取消、隐私边界未测（2026-11-05）

> **数字与两处结论已被病例 131／132 修正，引用请以那两条为准**：`AGENTS.md` 外发量（本病例写 3,818，实为整块 3,387／正文 3,083）、`adapter` 行数（本病例写 2,636，当前实测见 `cost.json`）、磁盘复核项数（本病例写 7 项，Task 6 修至 9 项），以及"该 callId 无 result"（实为 SDK 客户端未收到、运行时 dispose 补写了 `isError=true` 的 `Error: [object Object]`）。历史事实与当时的判断不改写，只加本指针。

- **现象**：在 `_regress/agent-runs/bca-dsh-spike-001/` 上用真实模型验证"BCA 工具 + 通用 Agent 宿主"最小闭环时，出现四个互相独立的现象：① 官方 `deepseek-harness-runtime-bin==0.2.1rc2` 的 SEA exe 在 Windows 上任何回合都以 koffi 原生模块加载失败告终；② SDK 没有任何取消入口；③ 三类真实越界写（仓库、另一本 `_regress` 书、`D:/My_Library`）被拒，但 DSH approval 通道全程零请求；④ 两套 profile 的 session-log/OTel 都关了，却无法证明"数据不出机"。
- **根因链**：① SEA 打包把 `@koromix/koffi-win32-x64/win32_x64/koffi.node` 的 `__dirname` 固化成构建机路径，原生 addon 无法从 SEA 快照加载 → 发行物在 Windows 结构性不可用（与 prompt、profile、模型无关）；② SDK JSON-RPC 服务只路由 `initialize / session/prompt / session/resume / session/wait / session/working-directory/* / shutdown`，`session/cancel` 只存在于 web API 层 → 调用方唯一可用的是 `close()` 硬中止；③ BCA 的写边界实际由 `adapter/guard.py` 的 per-root 白名单执行，MCP 工具调用不触发 DSH 审批 → approval 不参与该路径；④ `session-log`/`OTel` 只关乎本地会话上传与遥测，模型 prompt 本身必然出网（其中含仓库 `AGENTS.md` 约 3,818 字符/会话 + 书籍正文 + 页图）。
- **验证（本轮实测）**：`evidence/final-matrix.json` 逐条裁决 ADR 1–8（FAIL/PASS/PASS/PASS/PARTIAL/PASS/PARTIAL/PASS）。写入闭环：真实 5 会话 + 独立磁盘复核 7 项全通过，`compare_epub_text` real_loss 0、5-gram 0、字符数相等，回滚逐字节复原。取消：`session/cancel` 返回 `unknown method`（1.4 ms），改 `close()` 后该 callId 无 result、`TransportClosedError`、留 8 个半成品 PNG（11.7 MB）、无残留进程、书籍 hash 未变。恢复：按 id 恢复 Task 5 写会话，`dry_run` 未重复写，且答出不在 prompt 内的快照 id。越界：三类真实目标全部 `path_out_of_bounds`，同会话工作区内对照成功。成本：npm 树 734,842,810 B／686 包、官方 exe 273,157,120 B、启动 4.2–5.6 s、adapter 2,636 行。
- **回归**：本轮 `adapter/tests` 214 项、主 `tests/test_bca_contract.py` 33 项全绿；TDD 红日志 2 份留档；`git diff --check` 干净。
- **状态**：**spike 完成，建议退出 rc2 直接产品化**（保留 BCA 工具与 MCP／宿主中立接口，不要求 fork，后续另评宿主或等 DSH 发布可用版本）。未采用、未接入产品；ADR-0001 仍为 Proposed。挂账：网络出站与凭据边界未测、取消后中间态清理未实现、Agent 亲自改 binding/asset 仍 PARTIAL；Task 5 I1 修正与本轮产物已独立终审 Approved（0 Important、4 Minor），只支持退出 rc2 的建议，不构成正式采用或产品验收。

## 病例 131｜DSH spike 证据复核缺陷——"没有 result"被持久日志否证、负控制叙述与产物相反（2026-11-05）

- **现象**：Task 6 独立评审在只读复核时发现四处证据与产物不符：① 报告与判定器都写"硬关闭后该 callId 永远没有 tool/result"，但持久会话日志里有；② 被当作"负控制"引用的 `lifecycle-case-run1-too-late.json` 实际是一次**取消有效**的运行（40 页、5,678.7 ms、唯一非 PASS 是历史证据 PARTIAL），文件名与内容相反；③ 写 profile 仍开启 `jobs/subagent*/mcp-resources/skill` 等派生面，Task 5 评审 M9 要求确认或禁用却既未测也未登记；④ "官方 exe 在 Windows 任何回合都失败"此前只有历史证据。
- **根因链**：① 判定器只读 RPC 通知（`tool_result_seen`），SDK 客户端在 `close()` 时收到 `TransportClosedError`，于是把"客户端没收到"当成"运行时没记录"——运行时会在线程 dispose 时补写一条 `isError=true` 的 `tool/result`；② 多次尝试共用同一个证据文件名，后续运行覆盖了先前产物，报告却按记忆描述早期尝试，且未区分"取消有效但历史证据不足"与"取消无效"；③ 写 profile 的最小面只做了"能调 BCA 工具"这一侧，没把 Agent 自带的派生面一起关；④ 官方结论停在历史运行上。
- **修补**：① 新增 `adapter/session_log.py`（`zstd` CLI 解压 + 逐行解析 + 坏行计数）与 `scripts/backfill_lifecycle_logs.py`，把 `persistent_log`／`dispose_result`（`seq 16`、`isError=true`、`Error: [object Object]`、`turn/end=aborted/disposed`）离线回填进证据；`adapter/lifecycle_verify.py` 新增断言 `cancel_dispose_result_recorded`（dispose 错误 → PASS；日志里其实是成功返回 → FAIL；无日志 → BLOCKED），并把措辞改为"SDK 客户端未收到"。② run1 证据改名为 `lifecycle-case-run1-history-partial.json`（字节不变，回填前副本另存），"提前完成 → FAIL"改由 `test_lifecycle_verify.py` 单测证明，报告披露 run2 还把探针改成"prompt 之外的快照 id"才 PASS。③ `profile/bca-write.patch.yml` 逐行 disable 11 个派生面（dump 里 disabled 19→30），并用 `scripts/verify_profile_start.py` 做 0 模型回合的真实启动复验。④ 新增 `scripts/verify_official_runtime.py`，官方 exe **本轮复验**：start/start_session 通过、turn 阶段 `finish_reason=error` + koffi 缺失、usage 空。
- **回归**：`adapter/tests` **243 项**、主契约 **33 项**、`git diff --check` 全绿；TDD 红日志 3 份（session_log / privacy_metrics / 早期 reverify）留档；`--reverify` 三处（write / lifecycle / guard）均离线可复算，输入证据字节不变。
- **状态**：**独立终审 Approved（0 Important、4 Minor）**。本病例的证据修正支持退出 rc2 直接产品化，不构成正式采用。边界如实登记：9 项磁盘复核只能证明"与当前磁盘和 `bca_actions.jsonl` 一致"，不能抵抗证据与目录被同时改写的伪造；只读 profile 仍开启派生面（未测）；网络出站未测；取消后中间态无清理策略。

## 病例 132｜DSH spike 复核机制——`--reverify` 覆写自身、dispose 判定 fail-open、回填不幂等（2026-11-05）

- **现象**：Task 6 fix round 1 的独立复审发现三类问题：① `lifecycle`／`guard` 的 `--reverify` 把判定写回**被复核的输入**，没有输入 hash 保护，lifecycle 还只对"记录内部一致"、不重读持久日志/PNG/书籍 hash；交付的 run1 文件里同一份日志留下 23:09 与 23:11 两个读数；② `cancel_dispose_result_recorded` 在"日志存在但 `events=0` 或 `invalid_lines>0`"时判 **PASS**（把"读不到"当成"没有"）；③ `backfill`／`recompute` 每次运行都刷新时间戳，`backfill` 写完不回算断言；④ `final-matrix` 与 ADR 仍写 2,636／5,607 行与"7 项"。
- **根因链**：① 三件套（独立输出、输入 hash、真读磁盘）只在 write-case 落地过，lifecycle/guard 各自复制了一份"就地重算+写回"的实现；lifecycle 的重算只消费记录里的数，所以"复核"退化成自洽检查，篡改副本会被"重算自愈"成 PASS；② dispose 判定把 `found=false` 一律解释成"运行时也没补写"，没有区分"日志可读但确实没有"与"日志读不完整"；③ 回填把 `datetime.now()` 当成"读数时间"写进证据，但没有幂等比较；④ 数字散落在多份文档，改一处漏一处。
- **修补**：① 新增 `adapter/reverify_io.py`（输出==输入拒绝、输入 sha256 前后校验、输出记录 `reverified_from.input_sha256`），三处 `--reverify` 共用；默认输出改为 `*-reverified.json`；lifecycle 的 `_reverify` 用 `adapter/session_log.dispose_result_of`、`adapter/artifacts.directory_status`、`hashes()` 真读，并新增断言 `live_reads_match_record`——不匹配时**不回写记录**、直接判 FAIL（`scripts/run_lifecycle_case.py:recompute_live/_reverify`）。② `adapter/lifecycle_verify.py` 的 dispose 判定改为：仅当 `events>0 and invalid_lines==0` 才允许 `found=false` 判"已验证的缺席"，否则 BLOCKED；`is_error` 为 `None` 或 `false` 一律 FAIL。③ `backfill_lifecycle_logs.py` 改为默认 dry-run、`--apply` 才写、只留一份原始字节、同输入幂等（保留旧 `backfilled_at`）、写完立即重算断言；`recompute_evidence.py` 用 `payload_sha256` 固定 `recomputed.at`；`duplicate_results.is_error` 的 `null` 改标 `unreported`。④ `final-matrix`／ADR 的数字统一引用 `cost.json`（adapter 3,097 行、scripts 6,394 行、9 项磁盘/审计），`grep "2,636\|5,607\|7 项全通过"` 为空。
- **回归**：`adapter/tests` **269 项**（fix round 2 当时；现为 278 项）、主契约 **33 项**、`git diff --check` 全绿；TDD 红日志 3 份（`task6fix2-reverify-io-fail-before.log`、`-lifecycle-failopen-fail-before.log`、`-backfill-idempotent-fail-before.log`）；四处复核输入字节全部不变（write／lifecycle／run1／guard），输出分别为 `*-reverified.json`；lifecycle 真实证据 10/10、run1 9 PASS + 1 PARTIAL、guard 5/5、write-case 9 项磁盘检查全 True。
- **fix round 3（同一病例）**：复审发现 `recompute_evidence.py` 仍不幂等——`findings.wire_recheck.rechecked_at` 每次取新时钟，该字段又在被哈希的 payload 内，于是 `payload_sha256` 必变、`recomputed.at` 无法沿用，两份 `readonly-*.json` 每次重写（"仅在内容变化时更新"当时不成立）。修法两条一起：`recheck_wire(previous=…)` 在 rows/汇总未变时沿用旧 `rechecked_at`；`stamp()` 先递归剔除 `*_at` 时钟字段再算 `payload_sha256`。另修 6 项 Minor（ADR 第 34 行重复段、`dump_generated_by` 指向 `scripts/dump_profiles.py`、`startup_metering` 补"单次采样/会波动/会被复跑覆盖"、write-case 补统一 `reverified_from`、三份主证据加 `reverified_note`（保留历史 `reverified:true`、不改实测）、官方复验证据分开 `measured_fields`／`migrated_fields`，`run_at` 如实为 null）。**实测**：`recompute_evidence.py` 连跑两次，`readonly-deepseek-official.json`=`3b7aa17d…`、`readonly-glm-zai.json`=`531d8e61…` 两次相同，`recomputed.at` 固定在 `2026-11-05T00:10:40Z`（此前一次改动 `dump_generated_by` 属真实内容变化，故哈希推进过一次）；`adapter/tests` **278 项**、主契约 33 项；四处 `--reverify` 输入字节不变且 `reverified_from.input_sha256` 与当前输入一致。
- **状态**：**独立终审 Approved（0 Important、4 Minor）**。本病例只登记证据复核缺陷与修补，支持“退出 rc2 直接产品化、保留宿主中立 MCP”的建议，不构成正式采用或产品验收。复核只证明"与当前磁盘和 `bca_actions.jsonl` 一致"，不抵抗证据与目录被同时改写的伪造；网络出站未测；取消后中间态无清理策略；只读 profile 的派生面仍是未测面。

## 病例 133｜paragraph_continuation 与影印证据——渲染身份、句末和“有图必有图”（2026-11-05）

- **现象**：续段候选初期把实际同段的声明误报为断句，把冒号引导的图表误报为跨页断句；夹注结尾的 485 又被错降为 review。`next_text` 还可能指向影印转录而非真实续文。影印侧 prefix 的 12 条正例中 8 页没有 image 块，原先设想的“图版邻接 + 繁体字”没有通用检测基础。
- **根因链**：把 `{block_id: contd}` 字典误当目标 id 集合，并只比较第一遍段落 token，导致渲染 owner 失真；随后又把渲染层用于“是否合并”的 `_SENTENCE_END` 当作语言句末，普通冒号段落被批量送审，夹注结尾误伤真实断链。只用秦汉样例和过短合成句会掩盖这些问题，izuno 的第二遍回捞和 hanyu 的图表引导才暴露。影印样本本身就存在 Stage1 未建 image 块的形态，使用修复后补图反推检测会发生证据泄漏。
- **修补**（`bca/scan_tools.py`）：`_contd_render_groups` 统一以目标 id set + 真实 Popo 块级状态机计算段落（不含第二遍归并），供 contd_chain 与续段共用；旧 `_contd_post_pass` 不属于 Popo 生产路径，后续已在病例 141 移除；声明目标不同但最终同段只 review，owner 不同才可 real_break_suspect，helper 不可用不升级。句末使用明确的 `_CONT_SENTENCE_END_RE`，圈码剥尾只取 `CIRCLED_CHARS`，不让范围匹配吞掉句号；首个非 passive 的图表引导归 layout_normal；短页底文本、非归一化 bbox 不升级。`next_text` 明示为首个可连接块，真实续文另核 page/head/hash。`_pseudo_script_mix` 与 `plate_context` 只做观察注解，不加 kind、不改 confidence、不进 counts、禁止删除。
- **回归**：ContinuationContextTest 12 + pseudo_text 32 + contd_chain 41 + scan_tools 67 + stage3_merge 44 + contract 33 = **229 OK**。冻结 prefix 75 正常版式（40 有信号、35 无信号）、2333 review、2 real + 1 污染 review；izuno 同段 23、hanyu 同段 3 不升级，90 个图表引导不误报。非目标中间块必须 `rule_join`，cap 另含正常 footnote 负例；`next_matches is False` 为真实断言而非恒真表达式。独立终审 **Approved（0 Important、7 Minor）**，证据 `_regress/agent-runs/bca-facsimile-contd-001/evidence/{continuation-context,continuation-books,facsimile-signal-research}`。
- **状态**：**通用检测与观察能力已实现**，不是自动续段或影印识别完成。fix1 的 38/7/86 属错误字典口径，已标作废；默认 verify 门禁、页图处置、真书渲染与亲读仍在后续任务。Minor 挂账：未来修正 next_text 时须同步 probe 的期望，不将当前错误邻接永久当目标；note 的同段句末措辞、异常说明及补充 owner 反例需维护。

## 病例 134｜脚注映射与 OCR 对照——编号恢复不等于内容守恒（2026-11-05）

- **现象**：秦汉 700 个 marker slot 中 456 binding / 244 未绑，Stage1 已存在注文首号丢失和误读，不能把责任全推给 BCA 配对。p143 的 ②→654 实际印在 p144 的 ❶，形成真实跨页错绑。10 页页图抽样里，VLM 能恢复全部注文首号，却同时静默改写正文和注文；MinerU 单页对首号没有改善，并混入一句页图上不存在的英文提示语。
- **根因链**：OCR 丢号/错号与按页重排编号叠加，候选截断又把同页 low 挤出；原始 65% 左右覆盖率仍可能 pass，属于验收口径缺口。初版内容对拍把跨页归属的文本豁免，约 19% 正文没有被逐字比较，造成“完整”的假象；基线 25/35 与同尺按位 26、按位编号 24 是不同口径。注文裁决若只按字符串绑定，逐字相同的另一引擎注文也会继承“已改写”标签。
- **修补**：每页单独 PDF、源/切片哈希和引擎身份约束，禁止跨引擎缓存回退与把 MinerU standard 冒充 4.0。`score_ocr.py` 以页图真值和文本锚点评分，按书级窗口对齐并单列引擎侧/参考侧未比；动态以同一尺子算 popo（26/24，历史 25 仅作来源记录）。`footnote_audit` 六类处置轴与独立编号轴、同页候选保位和 text-target 写前拒绝通过复审。注文裁决仅在实际差异上绑定，引入 engine_scope，shadowed 与 ambiguous 分键；identical 注文误挂 4→0，真实 4 条改写保留。
- **回归**：`test_score_ocr.py` 54 OK、切片/缓存 `test_ocr_comparison.py` 6 OK；VLM 正文 marker 34/35（1 review）、注文 35/35、首号 35/35；MinerU 34/33/31、首号仍 19/35。VLM 有 16 条观察差异 = 11 页图确认 + 4 归一放行 + 1 未决（19 字符编辑），MinerU 散文差异 0 但非页文本污染 1。参考侧未比 **842 字**，`content_clean_scope=placed_engine_chars_only`，首末整段删除仍不可测。独立终审 **Approved（0 Important、7 Minor）**，路线 `page_evidence_required`，未将 VLM 或 MinerU 晋升为默认引擎。Unlimited 缺 AK/SK，MinerU 4.0 未接入。
- **状态**：**测量与通用审计已实现**，不是文本完整性门禁或脚两类收敛。p143→p144 真实错绑、全书映射修复、首末行交叉核验和默认 `verify` 门禁仍挂账；Minor 包括测试死条件、报告旧文件名、scope 缺省策略与补充比率断言。`PAGE-READING` 的“绸”经页图确认应为“绢”，只属引文笔误登记，不得据此篡改历史基线或改判指标。

## 病例 135｜三域门禁与 Stage 2 真书反证——绑定、图版、页界与“已回滚”不能混成收敛（2026-11-05）

- **现象**：单测门禁递增曾掩盖错页 artifact、旧 low 无证据、JSON 回滚后绑定残留、跨格式注号误报。真书 Stage 2 又出现唯一长 footer 被过滤、图版 caption 被接入正文、旧绑定失效，以及前后页有文本但不进渲染页界的情况。另有 EPUB 对比把跨页页眉插入误报为 real_loss。
- **根因链**：候选/绑定数量代替证据 → artifact 未按块/注文/页锚定 → low 写入口与旧文件绕过 → 默认快照只含 structure/popo，脚注写不参与回滚 → `1 The …` 等原始空格注号未归一 → Stage 1/2 的 footer、caption 与前后页分类边界误伤 → 相似度比较不理解插入页眉和跨段字符守恒。
- **修补点（按层）**：
  - `bca/evidence.py` / `bca/diagnose_tools.py`：证据按 kind、块、note、action、page 对齐；孤儿注文 fail；未引用注文页逐条待证，已引用跨页注只提示；blocked/merge 要实际处置，不能用动作声明放行；legacy low/坏 artifact pending。
  - `bca/footnote_tools.py`：low 写前真实页图，medium/high 声明页图同样校验；note_multi_source 过滤悬空 slot，输出 marker_slots 实际页码。
  - `bca/safety_tools.py`：默认快照纳入可选 footnote_bindings，manifest 记 missing_files；回滚删除后建文件、恢复旧文件并保留 pre-rollback；diff 可见新增绑定。
  - `bca_agent/loop.py`：rollback/escalate/finish/journal 标 `products_stale`；JSON 回滚不等于 EPUB/MD/TeX 可交付，失败须重渲。此增量独立 Approved（`task-4-fix1-review.md`，0 Important）。
  - `bca_agent/strategies.py`：新增唯一 high/page_footnote 全书分批绑定；截断即停、歧义/low/medium/text 目标不动。
  - `bca/format_tools.py`：空格分号注号仅剥后接英文大写起句者；`1 The`/`2 It` 正确，`100 页`/`20 世纪`/`3 cm` 不误剥。
  - `popo/convert.py`：仅全书唯一且≥80字的 footer 原样救回 text；重复/短 footer 仍跳过，真实 page_footnote 不改。
  - `bca/epub_read_tools.py`：原段完整字符按序存在时允许插入页眉；≥20字原段跨多个段落也按守恒判断，真实后缀删除仍 real_loss。
- **实测**：baci/defend/hanyu 高置信绑定 121/114/88，正文 real_loss=0。defend 真实失败重放后 `binding_exists_after_real_rollback=false`、`products_stale=true`，pre-rollback 保留新绑定；证据 `evidence/defend/defend-rollback-replay.json`（故障注入、未渲染）。AGENTS 十一项单元测试当时逐文件 EXIT=0；`tests.test_convert_rules + tests.test_bca_epub_tools` 61 OK；组合 298 项另有既有 `TestTexHspaceUnwrap` 裸 `normalize` NameError，未称组合全绿。
- **真书反证**：正确交付目录 `stage2/qinhan/qinhan (1)` 的两段 footer 已恢复，real_loss=9→7；旧验收误读旧目录已纠正。该 Stage 2 旧绑定有 348 marker_not_in_block + 264 note_not_note_like，verify=fail，必须处理失效映射而非冒充有效。izuno real_loss 从旧口径 31 到局部口径 27（不是 Stage 2 修复量），剩余 13 项旧标题/元数据差异 + 14 项源文本漏渲；p2 在 body_start=8 外、p312 在 body_end=306 外，非显式 keep=false，需结构覆盖修复。born p60 的普通对话被错标 page_footnote，不能伪造注号通过。
- **影印实验**：VLM 对 6 正例页有实际图版 artifact，普通正文/诗歌/竖排负例未乱造图版；saint 253 的照片按图保留。原始 region 覆盖 10/12 为 1.0、2 为 0；p021 两个 PNG sha256 完全相同，caption 配对不可靠。只能作为只读证据辅助，不能宣称 12/12 精确识别、自动删块或默认换引擎。证据 `_regress/agent-runs/bca-quality-gates-001/vlm-plate-probe/`。
- **状态**：**部分通用能力已实现并获独立批准；三类仍未闭环**。失效脚注重建、影印 artifact/坐标与内容关系、前后页覆盖、完整跨书亲读和最终强制验证链未做完。后续计划 `docs/superpowers/plans/2026-11-05-bca-footnote-next.md`；Stage 2 新增实现另走独立评审，不沿用此前 Approved 代替新评审。


## 病例 136｜文本守恒与图版 artifact——存在、覆盖、归属是三件事（2026-11-05）

- **现象**：修复跨段误报时，独立反例证实“前 80 字仍存在”“局部字符子序列／覆盖率”仍能把尾句替换判成 boundary；90% 以上的段落相似度也能把普通删字判成 display_change。另一个真书方向是合法短尾段被过严的匹配规则大量误报。footer 救援在同页已有同文时重复正文，且会捞回页顶长文本；VLM p021 同框、同字节 PNG 却挂两个 caption，目录另有未引用 PNG。
- **根因链**：把“原文字符能在某处找到”误当“这段原文完整保留”，又以局部窗口替代完整归属校验；独立短页眉与正文同文、合法短尾段、合并段和无关邻段必须分别处理。图片在光栅吸附前合并，吸附后同框没有去重／分组，caption 只按数组序号配对；metadata 统计历史调用生成数而非本次实际引用数。
- **修补点**：`popo/convert.py:content_list_to_pages` 的唯一长 footer 救援增加下半页和同页无同文 text 守卫，真 page_footnote 不变。`bca/epub_read_tools.py` 的连续覆盖与白名单归一仍是**评审中实验**，未获批准，不得用病例 135 的旧描述当现行有效结论。Stage 1 图版去重／caption 关系／plate_evidence 尚未实现。
- **回归**：footer 红日志 `footer-guards-red.log`（2 个失败），修后 `tests.test_convert_rules` **31 OK**（`footer-guards-green.log`）；五本暂存书 Stage 1 缓存重新转换，仍只有 qinhan p98 的两段 footer 被恢复，未新增捞回（`evidence/footer-rescues-after-guards.json`）。比对第三轮相关 **71 OK**（`compare-fix3-green.log`），真书复算 qinhan 46／izuno 27／baci 0／hanyu 2（`compare-fix3-books.log`），仍须逐条归因。独立评审已用完整 217 字撤回此前“qinhan 目标段被改写”的判断：它是合法跨段；此前判断使用了截断片段，不能继续当损坏证据。所有数字都不是正文修复量。
- **状态**：footer 通用规则增量已实现，尚待完整管线回归、QC、亲读与独立复审；文本比对、失效脚注重建和影印 artifact 主线均**未关闭**。实验与诊断脚本限 `_regress/agent-runs/bca-quality-gates-001/`，未调用新 OCR/API，未改 GUI/DSH，未 commit/push。


## 病例 137｜影印证据、后页页码与译文重渲——“有产物”不等于“可验收”（2026-11-05）

- **现象**：VLM 同框重复 crop 挂不同题注，提取失败可能永久丢图且 DB=ok，旧 metadata 有图无证据也能通过；defend 后页把印刷页当扫描页，截掉末章长正文；born 的对白被标成脚注，BCA 重渲又把中文译文变回英文。初修后，独立评审仍证明空证据可假绿、唯一子串可把整本正文推进后页，且初版受控 EPUB 对照用了另一构建的基线。
- **根因链**：图片块下标空间混用 + 原始 bbox 被 crop 覆盖 + 失败只记块不记页 + 门只遍历已有证据而不做全书对账；后页 LLM 页码没有真实标题锚定，旧对齐只允许提前且允许任意子串，候选逐项修改又污染后续判断；`render_outputs` 的语言参数只传给 md/tex，EPUB 不读 translations.json；实验脚本曾混淆交付目录、语言与基线，不能把异常数字直接解释为内容丢失。
- **修补点（文件：函数）**：
  - `stage1_vlm.py`：按最终框分组保留题注、原始块索引与原始 bbox，crop_bbox 单列；失败保留占位和 stale 路径、页级 error、可重试；缓存标未核实，合并重试只查存活块错误。
  - `bca/diagnose_tools.py::_plate_gate`：图片数／实际路径／证据集合对账，pending_review=info、pending_evidence 阻断；复核沿用 pseudo_text/keep，页与块对齐，已有 crop 时 artifact hash 必须等于该 plate 记录。
  - `qc_book.py::check_book`：接入独立 `_structure_role_issues`，不再仅由补页函数自证；无 outline 的 front 吞正文仍是开放盲区。
  - `stage2_common.py::_fix_matter_boundaries_by_titles`：先验证原区间，候选须完整标题或冒号／长破折号副标题前缀、该页唯一标题、全书唯一命中；普通连字符编号与任意子串不动。全部候选从原始输入计算后统一 clamp/提交，非法则整组不改。
  - `bca/render_tools.py::_render_epub_impl`：复用 pipeline 的语言选择与 LANG_SUFFIX，auto/orig/trans/both 三格式同规；默认 orig 不变；全部 EPUB 成功后才替换，produced/epub_paths 列出所有文件。
  - `tests/`：修复新增断言语法与缺失 before/after 夹具，而非删反例；合并重复测试类定义。
- **独立复审**：影印 `vlm-evidence-fix1-review.md` Approved（0 Important）；页界 `boundary-fix1-review.md` Approved；语言 `boundary-render-review.md` B 项 Approved。后页首轮的弱证据与错基线两个 Important 均经攻击反例后关闭，普通连字符 Minor 另补负例。
- **真书证据**：五本独立副本实际跑 Stage 2/3，均有 verify 未决。五页真实 VLM 中秦汉 p21 两图及题注分别对应；p98 与 izuno p2 的多余框仍 pending。defend 同一出错 EPUB 受控修复 back=288–295／296–317／318–333，raw `real_loss=4` 是两条截断被补回、两条假标题被替换，**不能清零**；fix1 已逐条核到文件。born 中文同语言 real_loss=0、脚注硬失败消失；旧 1612 是中英 EPUB 误比，已标无效。秦汉 373 有效 binding／414 refs／402 anchors 无悬空，三格式 689 注文齐全。
- **验证**：根 AGENTS 十一项本轮逐文件 EXIT=0（65／74／44／12／7／11／65／6／31／17／8）；另一组 321 项边界／影印／诊断／渲染／导出／契约测试通过，集合有重叠，不冒充全仓测试数。QC、nav 和实际 EPUB 已亲读；近似格式检查的两个秦汉正文块均找到，标题与 TeX 表格差异另列挂账。
- **状态**：**局部通用能力已实现并获独立批准，三类领域问题未闭环**。75 正常版式未重识别；p98 与 izuno p2 多余框、首跑无 bbox／低重叠／no_images、无 outline front、缺 back 标签仍有限制。qinhan 仍有 327 未绑、48 页待证、12 共享注；多本 contd 待证。语言 Minor：both 后单出删除另一语言旧文件、失败残留与主产物选择。Goal 继续，不写类问题收敛或总体验收通过。实验限 `_regress`，未 commit/push。


## 病例 138｜图版续接与 baci 高置信脚注——单书推进不等于默认门禁已闭环（2026-11-05）

- **现象**：baci 的真实续句被图版截开，连续文本与题注的归属需要同时保留；另有 140 个脚注 marker、319 条候选而未写 binding。候选多不等于可以安全配对，页级“无本页注号”统计也不等于全部待恢复。
- **根因链**：图版原先一律 flush 段落，不能表达“续文→有资产的图→续文”。脚注的同页同号唯一候选或合法章末注可判 high；同号多源、编号形态差异等只能 medium，不能用覆盖率强行自动绑定。跨页正文块只记起始页，p50/51 实测的 marker 实际在后页，单看块 page 会误判责任层。每次 verify 重新扫描，未显式传入的旧处置不会自动继承。
- **修补点（文件：函数）**：`stage3_epub.py::_contd_following_text/_contd_inline_image_ok/_render_popo_body` 只在真实资产、明确 contd、源句未结束、目标确为续文时内联，题注在段落后输出；`bca/scan_tools.py::_contd_paragraph_map` 复用判据。完整句末、连字符结尾、无资产、连续图与表格仍不内联。baci 使用既有 `bca_agent/strategies.py::FootnoteHighConfidenceBind` 与 `footnote_bind`，只写 121 条唯一 high/page_footnote，未把 19 个非 high 候选猜绑。
- **实测**：图版增量独立评审 `contd-inline-image-review.md` **Approved**（4 Minor + 2 开放边界），相关 200 项 OK；baci EPUB 解包亲读四处“续文→图→续文”同段，题注在段后。`run_baci_high_footnotes.py` 真实 preview→apply→三格式渲染，121 条 binding、EPUB/MD 链接无悬空、三格式 152 注文齐全，正文 `real_loss=0`（221542→221542），`new_findings=[]`。实验脚本最初从外层取 `content_check` 错显示 null，已改为 `applied["result"]`；原始运行结果未改。
- **复核边界**：`verify_baci_high_footnotes.py` 显式重放 13 条 contd 证据，实际未决只剩 19 个非 high 注号 + 19 个未引用注文页，仍 `pending_evidence`。广义审计 20 页含已跨页引用页；p50/51 原页亲读确认 p51 的①②与 244/245 注文对应，差值不是 OCR 漏号豁免。证据 `cross-book-current/baci/evidence/footnote-high-verified.json`。巡检的 6 条 unsupported 已解释不等于零候选；born 的旧 `verify.json` 不得覆盖 `contd-disposition.json` 内嵌验收。
- **QC 与挂账**：baci `qc_book.py` 仍有 1 条目录标题未锚（46/47）与 2 条空章黄牌；写前快照 diff 只有 footnote_bindings，未在脚注任务里改标题规则。M-1 无资产图版巡检与渲染不一致（少报）、body 切片范围、M-4 孤儿题注、M-5 单位排除范围均未修。图版内联只是获复审的通用能力，baci 的 121 条只是单书样例已修；整书未验收，三类领域问题未闭环。
- **新开放边界**：p50/51 的配对正确，但候选证据仍标 `chapter_end`，原页证明它只是正文续页上的普通页脚注；映射正确不能反推版式类别正确。见 `cross-book-current/baci/evidence/footnote-cross-page-source-review.json`，后续先复现注节分类边界，失败方向仍为不动作。图版后的十一项强制链日志为 `mandatory-current/`（65／74／48／12／7／11／65／6／31／17／8），不沿用旧的 44 作最新计数。
- **状态**：**局部通用能力 Approved + baci 样例部分修复，Goal 继续**。未调用新 OCR/API，未改 DSH 选型、正式管线/GUI 或用户书库，未 commit/push。实验与审计文件限 `_regress/agent-runs/bca-quality-gates-001/`。


## 病例 139｜跨页页脚注冒充章末注——映射正确也不能证明分类正确（2026-11-05）

- **现象**：baci 121 条唯一 high 中有 2 条把 p51 普通续页页脚注标为 `chapter_end`。原页证明 241→244/245 的映射本身正确，但证据类型错误；跨页正文块只记起始页 p50，单看页码会把责任层判错。defend 同时存在真实章末注，不能一律降级。
- **根因链**：`bca/footnote_tools.py::_finalize_section` 对“无本页 marker 且不在 front/back”的注节无条件回退 `chapter_end`，不检查注节后的真实标题层级。第一版收紧又把 unresolved 整节移出竞争，导致更远注节冒出 2 条假 high；首轮复刻 stage3 章级正则则留下漂移风险，`_endnote_impl` 还误把缩池后的 sections 传给同号竞争。
- **修补点（文件：函数）**：`_heading_outline` 运行时复用 `stage3_epub._spine_from_toc/_PARTITION_HINT`，没有标题证据时返回 None 而非渲染层的默认 spine=1。`_chapter_end_evidenced` 只接受注节后第一个标题达到章层的证据；其余记 `scope=unresolved`，其自身不产候选但仍参与最近注节竞争。默认 candidates 的更远目标至多 medium，mode=endnote 可不给；`_section_same_key_competition` 改回完整 `pool`。复制正则和无效 part_level 计算删除，不改 stage3、不改既有 binding。
- **TDD 与评审**：首轮 6 例后有真实 RED（chapter_end→unresolved），中段 side-effect 例证出 high 冒升。fix1 再补 7 例，RED=100 例 4 失败（完整竞争池应为 high、三处复制判据）；GREEN 为 footnote 102 / agent 21 / contract 34 / stage3_footnote_bind 49，全 OK。独立初评 4 个 Important（死代码、判据漂移、竞争缩池、medium 口径）均经 fix1 scoped re-review 核销，未新增 Critical/Important；证据 `_regress/agent-runs/bca-quality-gates-001/footnote-section-boundary/task-6-fix1-review.md`。
- **真书与亲读**：baci 121→119，removed 仅 (241,①,244)/(241,②,245)，added_high=0，same-page 115 与 4 条 page-scope endnote 不变；defend 114 含 60 chapter_end high 完全不变。两份空 binding 副本的完整 `run_case(apply=False)` 分别规划 119/114，未写 binding，原 121 binding 与三份输入 hash 不变。baci p52=章内小节、p63=下一章；defend p44=注文尾页、p45=空白、p46=下一章扉页；EPUB `chapter_003.xhtml` 读到对应李培林与南开大学课题组注文。改后链接 pass，verify 仍为 footnote 19 未绑 +19 页级待证；defend QC 绿，baci 仍有目录未锚 1 条和空章黄牌 2 条。
- **强制验证**：分类首轮与 fix1 后，根 AGENTS 十一项均逐文件 EXIT=0（65／74／48／12／7／11／65／6／31／17／8）；日志 `footnote-section-boundary/mandatory-current/` 与 `mandatory-fix1/`。这些与四组局部套件是不同集合，不合并冒充全仓测试数。
- **挂账**：其余 16 个新增 unresolved 未逐页核图，存在 recall 限制；那两条已证正确旧 mapping 保留，但从零重建时不再自动给 high，须人工/页图复核，这是 fail-closed 的预期代价，不能为凑 121 放开。Minor：畸形 toc／helper 未来签名变化会显式报错而非降级；渲染依赖不可用缺专门诊断；同名 loader 失败语义不同；两个补充测试不属原始 RED 证明；测试直接 import stage3 需项目已有 ebooklib/PyMuPDF。back 一级标题的既有边界、非 high 注号与无本页注号注文页仍未关闭。
- **状态**：**通用分类能力已实现并获 fix1 scoped Approved，双书复算通过；不是脚注类问题收敛，也不是三类 Goal 完成**。未调用新 OCR/API，未改 DSH/GUI/用户书库，未 commit/push。证据和预览副本均限 `_regress/agent-runs/bca-quality-gates-001/`。


## 病例 140｜无资产图版与证据链——渲染、巡检、探针必须回答同一个问题（2026-11-05）

- **现象**：无资产时渲染不产 `<img>` 且源/目标断段，巡检却记 inline_image/contd_join、owner 相同，漏报 blocked。旧 R4 又以 `source_id="missing:0"` 意外回退到 content_list[0]，并非有效的缺图证明。第一轮修复后，送审探针仍用默认 assets=None 的四参旧模型，形成第二重证据失真。
- **根因链**：巡检 `_contd_paragraph_map` 没有渲染侧 image_html 的资产前置；直接 asset 有 workdir 内真实文件与路径约束，旧 source_id→content_list.img_path 回退又是另一条路径，不能只认一种。`assets=None` 的兼容分支会保留旧行为，实验探针不显式传资产模型就无法验证新实现。
- **修补点（文件：函数）**：`bca/scan_tools.py::_contd_asset_model/_contd_image_renderable` 与 stage3 `_popo_asset_path` 共用直接资产判据，再按 source_id 末段整数索引 content_list 的 img_path/image_path；两路都不可用时记 image_no_asset 并保留图版段落硬边界。`_contd_render_groups` 透传同一模型给 contd_chain 与 paragraph_continuation，非法路径/坏索引/缺 content_list 不抛整书异常。`tests/test_bca_scan_contd_chain.py` 新增 14 条资产矩阵与 1 条共用模型测试，原有正例只补真实 PNG，不改断言/删反例。
- **实测**：RED 9 条（应 blocked 而空）→ GREEN 六组 58／70／67／108／34／48 全 OK，根 AGENTS 十一项全 EXIT=0。原书 baci6/7、defend110/35、born0/6 候选逐字不变，输入/binding/图片 hash 不变。baci 367→368→369 的隔离派生 fixture 明确禁两路取图：新增1条 blocked，真实 EPUB 为 `</p><p>` 且无 img，chapter_004 正文 27874 字逐字相同；它不是原书缺陷。修正后的探针真调 `_contd_chain_impl`，10/10 场景扫描与渲染一致，旧探针与 r0 JSON 原样保留，见 `contd-asset-boundary/fix1-probe-asset-truth.log`。
- **独立评审**：初审 Approved，I-1 探针未传 assets 属证据问题，已由原实现者只改探针重算，未改生产代码；I-2 的 HANDOFF/FIXLOG/wiki/看板由主 Agent 同步。`task-7-fix1-review.md` 已核销 I-1/I-2，未新增 Critical/Important；报告的 README 时间戳差异由主 Agent 在 close-out 说明为文档同步，不是产品代码变更。born 的旧 verify 已原样归档为 verify-pre-disposition，不混用处置前后结论。
- **新发现的独立问题**：`_contd_post_pass` 不属于 Popo `_emit_popo_body` 路径，却可让真实断段在公共 contd_chain 中消失（`probe-post-pass-public.json` total=0）；该旧模型错误另列 Task 9，不能用本病例的资产修复代替。body 切片归 Task 8，孤儿题注、空白 img_path 的诊断与单 Stage1 缺失提示仍为 Minor。
- **状态**：**资产可达性通用能力已实现并获 fix1 scoped Approved；跨页连续性类问题未闭环**。未改 stage3、未调用新 OCR/API、未写用户书库、未 commit/push。


## 病例 141｜Popo 虚假第二遍归并——内部 owner 一致不等于真实 EPUB 同段（2026-11-05）

- **现象**：公共反例中真实 EPUB 把源段与声明目标放在两个 `<p>`，contd_chain 却 total=0，paragraph_continuation 只给 review。此前多本候选被假归并掩盖；初始测试只检查模型内部 owner，没有对照生产 EPUB，旧“第二遍与渲染一致”其实是错误前提。
- **根因链**：`bca/scan_tools.py::_contd_render_groups` 无条件调用 `_contd_post_pass`，复现旧引擎 `_merge_broken_paragraphs`。真实 Popo 路径 `_render_popo_body → _emit_popo_body` 不调用该函数；FIXLOG 018 早已说明它只服务旧引擎。页码回退时 `_rule_merge_ok` 已拒绝拼接，额外 post_pass 又把源段、中间段和目标段并成同一 owner，造成两个检查的少报。另一个测试把真书文本配假页码，使正例只在合成跨页时成立。
- **修补点（文件：函数）**：删除 scan 内 `_contd_post_pass` 与只被它使用的 `join_inners` 导入，`_contd_render_groups` 第四项改为第一遍节点身份映射，保持四元返回；owner 直接来自真实 Popo 块级状态机。`_continuation_render_state`/`contd_chain` 继续共用 owner 和 Task 7 的资产判据。删除虚构的 why/render_model/note，说明只承诺 Popo，旧引擎可能偏多报。stage3 的旧引擎函数与测试未动。测试将真书页码 379/379/380 的真实断段与纯合成跨页 rule_join 分开，保留直接 contd、合法回捞、句末、图版和短标题负例。
- **RED→GREEN**：公共 `PopoProductionPathTest` 先证明真实 HTML 两段，再证 contd_chain/paragraph_continuation/身份映射三处失败（`red-run-utf8.txt`，原 GBK 日志可读副本）。修后 contd 62／scan_extra 72／scan_tools 67／diagnose 108／contract 34／stage3_merge 48 全 OK。`fix1-i1-red-base-utf8.log` 进一步证明真书页码在旧 post_pass 下假合并，而合成跨页与图版边界不依赖这条假归并。首轮 I1 经 `task-9-fix1-review.md` 核销，未新增 Critical/Important。
- **真书与 EPUB 亲读**：公共合成件的真实 XHTML 为两段且 blocked/real_break_suspect，EPUB valid。defend 110→111、izuno 32→36、qinhan 22→23，共 11 个新增/升级候选逐一有成品 HTML 断段证据；消失项仅为同块 unsupported→blocked。baci/born 候选不变。不能把这些候选当产品质量退化，也不能把旧候选被吞当成此前已收敛。
- **默认门禁**：baci contd 未决 0、footnote 38 仍 pending，链接 pass；born accepted=true/pass。defend、izuno、qinhan 新 blocked 仍待逐条处置，izuno 2764 回指须人工确认，旧 keep 不自动放行。QC：defend/born 绿、izuno 黄（无目录）；baci 1 未锚+2 空章，qinhan 2 标题无目录+1 空章，全部 missing_real=0，未改结构输入。
- **验证**：十一项强制链全 EXIT=0（65／74／48／12／7／11／65／6／31／17／8），日志 `contd-post-pass/mandatory-fix1/`。全 BCA 1010 项只有基线复现的 1 个失败和 3 个错误（audit offset、normalize、cover tex 目录、hanyu p70）；`test_exam_readability_prop.test_count_over_limit_fails` 也在基线同样失败。未修无关问题，未将任何套件写成全仓全绿。
- **状态**：**Popo 块级渲染模型已修复并获 fix1 scoped Approved；跨页连续性类问题未闭环**。body 页界归 Task 8，孤儿题注与 unit 死字段等留 Minor；旧报告 unit“证据用”和首轮 fixture 的旧 note 已标为被 fix1 取代的历史表述。未调用新 OCR/API，未改 DSH/GUI/用户书库，未 commit/push。


## 病例 142｜body 范围与 Stage 1 来源——全书可扫不等于可渲染，目录别名不等于来源（2026-11-05）

- **现象**：巡检把 body 外的目标纳入同段，导致正文末段与后记续文被误判为合法续写；`engine=vlm` 或缺 engine 也被套用 Popo 模型。另一个隐蔽问题是 `structure=hybrid + Stage1=vlm/` 时图版证据门被跳过，而 `structure=vlm + paddleocr/` 反会虚构图版域。
- **根因链**：巡检对全书块计算 owner，未复用渲染的 `body_start/body_end`；引擎白名单还多加裸 `vlm`，缺字段也默认放行。`_plate_gate` 用 `discover_stage1()["engine"]` 判 VLM，但该字段在 structure.engine 已配置时可能是 Stage2 别名，不是实际产物来源。`bca/stage1_tools.py` 已明确应以目录名识别来源，两个概念被混用。
- **修补点（文件：函数）**：`bca/scan_tools.py::_contd_body_scope` 复用 stage3 `_body_range`，严格按 Stage 1 最大 `page_idx+1` 求总页数，正文切片统一驱动 contd_targets、标题层级回退、段落和图片分支。缺 Stage 1、非法 page_idx、非 Popo（含缺 engine）明确 unavailable。目标在外仍 `target_found=true` 但无 body owner；源在外只计数不虚构 front/back 续写，paragraph 保留 review。`_CONTD_POPO_ENGINES` 精确为 popo/hybrid/vlm-hybrid，与 stage3 一致；缺 engine/空值/空白/非字符串都不可用。`bca/diagnose_tools.py::_stage1_source_name` 只取真实产物目录名，不回退到 Stage2 别名；`_plate_gate` 按该目录识别 VLM，非 VLM 目录不虚构证据域。
- **RED→GREEN**：范围用例在 base 上有 4 个行为 FAIL 和 8 个接口缺失 ERROR，正文末段与后记被旧模型假合并；引擎用例 8 个 FAIL；图版来源用例 7 个 FAIL，含 hybrid＋vlm/ 门不开、vlm 别名＋paddleocr/ 虚构门两个方向。修后 contd_chain 85／scan_extra 72／scan_tools 67／diagnose 110／contract 34／stage3_merge 48 全过。Matter 只补合法 engine=hybrid，PlateGate 只把临时 fixture 改成真实 hybrid＋vlm/ 组合，保留 pending/有效 artifact/坏 hash/legacy 无证据等原断言，没有 not_applicable 或 accepted 改判。
- **真实产物**：独立 EPUB 范围内合法 contd 可拼，范围外目标不进入 body，verify 仍 pending。defend 111→91、izuno 36→34 的减少全部落在 front/back，新增 902→903 是 body 末页→back 的真越界，新增 review 不是“没有 candidate”而是待处置证据。baci contd19+footnote38、defend contd214+footnote220、izuno contd173，born accepted=true；QC defend/born 绿、izuno 黄（无目录）、baci 既有 1 未锚+2 空章，missing_real 全为 0，原结构未改。
- **真实 VLM 来源证据**：`followup-k31/hanyu` 与 `release-050-vision/hanyu` 都是 vlm-hybrid＋vlm/，各有 85 个图片引用却无 `plate_evidence`。旧别名会跳过，新目录判定会开并正确报 `plate_metadata_stale`，证明此前是漏检而非旧产物已通过。评审另扫描 13 个 vlm-hybrid 有 10 个 stale，主 Agent 仅抽上述 2 个亲核，未将抽样冒充逐本验收。需补证或另评重跑，不能用新门替旧产物背书。证据 `contd-body-range/plate-source-hybrid-evidence.json`。
- **验证与独立评审**：`task-8-review.md` 首轮要求修裸 vlm 与缺 engine；fix1 后 `task-8-fix1-review.md` 将 I-1/I-2 和目录解耦全部 ADDRESSED，未新增 Critical/Important。十一项强制链最终全 EXIT=0（65／74／48／12／7／11／65／6／31／17／8），日志 `contd-body-range/mandatory-final/`。全 BCA 1035 项仍只有基线 1 个失败和 3 个错误；exam 另有基线红灯，不冒充全仓全绿。
- **状态**：**body 范围与来源判定已实现并获 fix1 scoped Approved；front/back 完整语义、旧 VLM 证据、其他三类问题未闭环**。目标越界与范围外 review 仍待处置，不能用计数减少或 owner 为空冒充验收通过。未调用新 OCR/API，未改 DSH/GUI/用户书库，未 commit/push。


## 病例 143｜无来源块图版区域——空白书页／装饰边缘不能强行配对，也不能一页通放（2026-11-05）

- **现象**：秦汉 p98 同时有《孟子注疏》真实图版与另一页空白书页的多余框；伊豆 p2 同时有川端康成照片与装饰花纹。多余记录 `image_without_source_block` 没有来源块或裁剪件，原有 `keep` 必须精确块 id，无法表达“这是已复核的非内容区域”。若简单允许无块证据，同页多个区域还可能共用一条页级证据。
- **根因链**：证据索引以真实块 id 为前提，缺少无来源块区域的独立处置语义；初版 bbox 校验直接 `math.isfinite` 遇到合法 JSON 超大整数会抛 `OverflowError`，把明确待证退化为 internal error；只有页码没有区域身份时无法审计接受对象。真实图版的 `pending_review` 是 info 分支，提交 keep 不会被消费，不能改原记录凑“通过”。
- **修补点（文件：函数）**：`bca/diagnose_tools.py::_evidence_index` 仅对 `pseudo_text + non_content_region` 允许无块 id，禁止绑实际块，强制证据携带 bbox；`_plate_bbox_value/_plate_bbox_matches` 用安全 float 转换、有限性与千分位非零面积校验，超大整数不再崩；`_plate_non_content_record` 严格要求 reason、显式 `source_blocks=[]`、存在 `img_path` 且为 None、`sha256=None`。`_plate_gate` 逐记录匹配相同 bbox，accepted/pending 都记实际坐标；接受为 `plate_non_content_region`，不是确认合法图版或删除原记录。`bca/evidence.py` 只透传 bbox，其它动作校验不变；`_find_evidence/_match_evidence` 的可选 accept 只用于该区域过滤。keep、pending_review 和 Stage1 目录来源判定不改。
- **RED→GREEN 与独立复审**：Task 1 新增用例先在旧实现得到 24 failures＋1 error；fix1 的超大整数、同页 A/B 定向、缺 img_path 等反例又得到 diagnose 6 failures＋2 errors、evidence 1 error。最终 diagnose 133／evidence 20／contract 34／pseudo_text 32 均 OK。首轮 I1 超大整数、I2 区域身份、I3 探针误标及 M1/M2/M3/M6 已由原评审在 `plate-non-content-region/task-1-fix1-review.md` 全部核销，无新增 Critical/Important。Minor：页码与 bbox 同错时双诊断不全、非法 NaN 可进入非严格 JSON 诊断 payload、缺证据 bbox 属输入拒绝；均不放行，留后续边界，不借故扩大本轮协议。
- **真实页与亲读**：复用真实 `source_pdf` 按记录 bbox 生成的 crop，不重跑 OCR。p98 右框是空白书页的版式／书名字样，左框《孟子注疏》是真实图版；izuno p2 右下是装饰花纹，川端康成照片是真实图版。原样本每页只有一个 `plate_non_content_region` accepted exception，无 `plate_evidence_pending`，真实图版仍 `pending_review=info`；证据含 page、精确 bbox、实际 crop sha256 与 `pairing_reviewed`。暂存副本显式把真实图版改为 pending_evidence 后，既有 keep 以块 0 与 record hash 接受；keep_only、region_only、错误块 id 的对照均未互相放行。原样本全部文件 before/after sha256 相同，原 metadata、图片、旧 `plate-gate.json` 未改。证据 `plate-non-content-region/{regions.json,plate-gate-after.json,keep-probe.json}`，脚本 `verify_regions.py` 真调生产 `_plate_gate`，不是手写 accepted=true。
- **验证**：根 AGENTS 十一项本轮退出码 0（65／74／48／12／7／11／65／6／31／17／8），日志 `plate-non-content-region/logs/agents-required-chain.log`；全 BCA `test_bca*.py` 1062 项，仅基线已确认的 1 failure＋3 errors（audit offset、normalize、cover tex 目录、hanyu p70），无新增失败。本增量不改结构或导出，亲读对象是原页、crop、真实图版与实际接受记录，不冒充整本 EPUB／nav／脚注验收。
- **真实证据独立核验与重放**：`plate-non-content-region/task-2-review.md` **Approved（0 Critical／0 Important）**。评审从 source_pdf 重渲染出逐字节相同 crop，独立用生产函数复算 gate 与保存输出逐字段相等，并核到每本 9 个原文件 hash 不变。留存脚本初审后缺 `kinds` 的 Minor 已补回；新增 `--out-dir` 后实际完整重放至 `replay/`，主 gate 输出完全相同，keep 除输出路径外语义一致，原结果未覆盖。接受例外**不写回 metadata**，旧 `images_pending_evidence` 计数不是验收信号，重新 verify 必须显式重放证据；同页双区域隔离由单测证明，真实两页各只有一个区域。
- **状态**：**通用区域处置、代码增量与两页真实证据均获独立 Approved；影印 OCR 类问题仍未闭环**。两页只证明这一处置路径，不证明 12/12 正例、75 正常版式或后续新书无需复核；首跑无 bbox、低重叠、no_images、旧 vlm-hybrid 证据缺失仍开放。未调用 OCR/API、未改 DSH/GUI/用户书库、未 commit/push。


## 病例 144｜跨页 marker、短 footer 与图表题注——候选存在不等于可绑定，无 marker 不等于合法续注（2026-11-05）

- **现象**：baci 在已有121条 high 后仍有19个非 high marker 与19个无本页 marker 注文页。初看像7组共享注与若干下一页单条注，实际7组后一个①都在下一物理页；p230 的注文在 Stage1 有原文却被短 footer 规则丢弃，5张 chart 及原始 chart_caption 被 `_SKIP_TYPES` 丢弃，分部标题合并剥掉 marker，p196/p207 的章节小标题误标成 page_footnote，p89 与 p91 各有跨页正文定位问题。
- **根因链**：按块起始页而不是实际 marker 页生成同页候选 → 同号注文可以误配；只保留长 footer → 短圈码注文消失；chart 图像及题注一起跳过 → 页图上有注号但块里没有；caption 不在 marker 容器/渲染白名单 → 有原文也无法链接；标题合并剥 marker → high 策略也救不回；无本页 marker 的审计不能区分合法续注、分类错误和 OCR/管线漏失。
- **修补点（文件：函数）**：`bca/footnote_tools.py::_marker_span_next_page` 仅在既有同号歧义、同串唯一、下一正文页相邻时追加下一页 medium 候选，原候选不删、不升 high、不自动绑定；容器加入 image/table caption。`popo/convert.py` 对页底唯一短圈码 footer 只在同页同号或“页底长块＋同串唯一＋下一内容页”时原样恢复 page_footnote，重复/页顶/块首列表不动作；chart 有原始 img_path 时保留 image 与 chart_caption。`stage3_epub.py` 的绑定预校验接受 caption，caption_map 保留原块身份，在实际 EPUB/MD caption 位置生成 noteref，alt 仍为纯文本。没有新 Agent 内核、OCR 引擎或 occurrence 通配协议。
- **真实恢复**：`popo_insert` 原样插回 baci:1705（id1879）；专用 mode=image 恢复5张 chart 与原始题注（1880–1889），不放宽 stage1 空文本拒绝。p89 用清晰页图插回缺失正文（1890）。3个分部标题按原文补 marker；p196/p207 按同级标题层级改回 title。p90/91 的原块436按物理段拆分，新块1891并恢复 contd，拆分前后全文 sha256 一致，旧436→437不变，新1891→439；不强行共享注或强绑同块同串第二个 marker。
- **绑定与产物亲读**：31条 medium 与既有121条合并为152条，旧121逐身份不变，`note_multi_source=0`。图3-11/12/13/14与图4-5都有实际图片和可点击注文；p117、p238 原 caption 可点击；分部标题链接正确；p90/91 两个①分别指向不同注文且原句连续；p196/p207 为 h5 标题而非注文。p262 的1325是②注后的续文，保留为唯一 unreferenced 信息，不强绑。`real_loss=[]`（221542→221787，恢复文本和 marker 所致），链接 pass、`note_content_lost=0`、EPUB valid。13条旧 contd＋新436＋6页其他复核共20条 keep 证据实放，`verify` 在渲染前后都 pass。QC exit=1，仍有既有1条未锚标题与2空章，未称全绿。
- **TDD／回归**：跨页候选先 RED（正确下一页不可见），短 footer、chart、caption 候选/写入/渲染也各有失败反例；同串重复、非相邻页、页顶、重复 footer、普通唯一 marker 均不触发。相关 convert 38／footnote 106／agent 21／contract 34／stage3_bind 50／merge 48／export 65／render consistency 18／mutate 89 全过；根 AGENTS 十一项全 EXIT=0。全 BCA 1066 项只有基线 1 failure＋3 errors（audit offset、normalize、cover tex 目录、hanyu p70），未修无关失败。异型书 defend/izuno/born/qinhan 的既有 binding hash 未变，chart 没有新增误恢复。
- **独立终审退回与补修**：fresh `final-review.md` 首轮 **Needs fixes**。C1：`_collect_images` 只收 image 漏 chart，HTML 有 `<img>` 而 EPUB 无资产；I1：长 footer→text 可把版权行/资料来源当正文；I2：`exam/footnote_link_audit` 容器未扩，审计145与产品152不一致。已分别让 `_collect_images` 纳入 chart、长 footer 排除出版/版权/ISBN/定价/资料来源、审计复用 `MARKER_CONTAINER_TYPES`。新反例 `final-fix-red.log` 后，convert 39／stage3_bind 52 通过。另发现噪声 helper 会让 <80 正文片段被捞回，补 `footer-threshold-red.log` 后恢复原 len>=80；convert 40 通过，qinhan 真实长正文恰为原两条（`footer-long-real.json`）。v2 真实 EPUB 的37个 img src 全可解析，审计 markers=152、coverage=1.0、noteref=152，verify 仍 pass。首轮 Needs fixes 的 scoped re-review 待收，不能称已批准。
- **独立 scoped 复审通过**：`final-fix-review.md` **Approved**，C1/I1/I2 全部 ADDRESSED、无新增 Critical/Important。真实解包31张 chart 全入包、37个 img src 无悬空；秦汉真实长正文2条逐字保留；caption 未绑也可被审计判 fail。focused 106/40/52 全绿；最终强制链 `mandatory-scoped-final.log` 全通过；全 BCA `all-bca-scoped-final.log` 1066项仍仅基线1 failure＋3 errors。
- **状态**：**通用跨页候选、短 footer、chart/caption 全链路及 baci 样例已验证并获 scoped Approved；脚两类仍未收敛**。qinhan 的327未绑、48页待证和12共享注未关闭；其他书的中低置信、同号多源、错号与漏号仍须逐页取证。新增挂账：26张未引用 chart 资产约1.34MB、噪声正则可能误拒含“定价/资助”的正文、失效 img_path 的既有悬空形态。首轮 Minor（nav裸marker、拆分点页归属、p214合并题注、alt断言、提示 evidence kind、5/19候选噪声）继续开放，不宣称已修。证据 `_regress/agent-runs/bca-quality-gates-001/footnote-nonhigh-evidence/{verification-summary-v2.json,product-read-v2.json,cross-book-regression.json,asset-check-v2.json,footnote-links-v2.json,final-fix-review.md}`。实验只在 `_regress`，未调用 OCR/API、未改 GUI/DSH/用户书库、未 commit/push。


## 病例 145｜共享注逐 claimant 门禁——一条证据不能洗清整组，同号不等于同前注（2026-11-06）

- **现象**：秦汉有 12 个 `note_multi_source`。旧 `verify` 找到任一 claimant 的 `footnote_shared` 证据即把整条例外放行；逐页核图却发现 11 个后 claimant 在下一物理页有另一条注文，剩下一组是**前一个** claimant 940 的 OCR②实际为①，不是合法共享注。`note_multi_source` 是核查信号，不能按同号自动豁免，也不能一律判错。
- **根因链**：跨页正文块的块起始页不等于 marker 实际页 → 同页候选/旧绑定吸到前页注文；OCR 漏掉注文编号或误读正文圈码 → 实际目标有号不符或无号；门禁只看第一条 claimant 证据 → 真实错绑可被一条“共享注”声明掩盖。
- **修补点（文件：函数）**：`bca/footnote_tools.py::footnote_audit` 给每个 marker slot 增加 `note_number_status`（match/unnumbered/mismatch），审计仍只报候选、不自动改绑。`bca/diagnose_tools.py::_footnote_gate` 改为逐 slot 校验 `footnote_shared/shared_note` 的块、注文和实际允许页；缺任一 claimant 不放行，编号 mismatch 要求 `fix_data`，缺编号状态不放行，合法无号共享仍须逐 claimant 举证。
- **TDD 与通用反例**：新增 `test_shared_note_one_claimant_evidence_does_not_clear_other`、`test_shared_note_number_mismatch_cannot_be_evidence_exempted` 及合法逐 claimant 正例；`shared-gate-red.log` 先证旧行为错误放行，`shared-gate-green.log` 后通过。历史错绑用手工 fixture 审计，未放宽 `footnote_bind` 的编号写闸门。139 项 diagnose、108 项 footnote 工具、34 项契约通过。真实书每个注文只给一个已核 claimant 证据仍保留全部12条待证；错页、错注文、假 hash 均不能清门。
- **真书受控处置**：以原 PDF 页图逐条确认，7处结构字符为304③→①、448③→①、940②→①、283/677/1939补①、400⑪→①；不改作者文字。12条改绑为222①→227、277②→284、304①→311与②→312、393①→400与②→401、448①→457、672①→677、940①→944、1932①②③→1939/1940/1941。941②③及原有正确绑定保留。全部373条经派生副本 dry-run 与逐身份断言后才 `replace=true` 写入，非目标361条不变；不是绕过工具手改 JSON，也不是全书重建。快照 `20261106-015022-7969` 覆盖正文、binding 与三格式。
- **首轮产物验证**：重出 EPUB/MD/TeX；实际亲读12个 EPUB noteref→注文→backlink 和对应 MD 引用/定义，TeX 注文逐条核到。首轮绑定373、marker 700/373、注文目标373，链接414、无悬空，`note_content_lost=0`，EPUB valid。原 `real_loss=7` 对应7处有页图的结构字符修正，`content_preserved=false` 原样保留，未写成0；无未解释损失，2条 boundary 保留完整原文，9条重复编号属显示差异。改前/改后三格式缺失身份一致；TeX `missing_blocks_total=17` 与默认展示10条样本分开记录。派生副本回滚六文件均与快照 hash 一致。十一项强制测试均退出0；全 BCA 1074 项仍仅基线1 failure＋3 errors，无新增失败。QC 仍有2未锚标题与1空章。
- **首轮独立 Needs fixes 与补修**：`independent-review.md` 认定12组改绑及首轮数字均成立，但提出两个 Important：同 block 多 marker 可复用一条证据清整组；`1932⑥→1937` 是单 claimant 已绑错配，应为 p419 的1944。I1 已由 `bca/evidence.py` 保留可选非空 marker，`bca/diagnose_tools.py` 对同块多 claimant 精确匹配 marker，跨块单 claimant 旧证据兼容；同块只给①时②仍 pending，分别给①②才可接受。I2 同块再核出④⑤未绑：新增1932④→1936、1932⑤→1937（注文⑥→⑤），纠正1932⑥→1944；总数373→375，增量内其他372条不变，最终相对原始快照360条逐身份不变，共8处结构字符、15个真实链接。`required_action` 区分“证据齐全只修数据”与“仍缺证据须再举证”；审计契约、首轮7处页图结构化和 TeX 总数17／样本10已同步。最终 diagnose 143、强制链11项通过，全 BCA 1078 项仍仅基线1 failure＋3 errors。
- **最终实测与边界**：`verification-summary-v2.json`：bindings 375、markers 700/375、notes 792/375、unbound 325、refs/defs 415、无悬空，note_content_lost=0；raw real_loss=8（首轮7＋1937⑥→⑤），content_preserved=false 未清零，无未解释损失。剩余325未绑、46页级待证、40 contd、1 pseudo 未决，共412，verify accepted=false；QC 2未锚+1空章。保留 claimant 的旧 same_page binding 不强制重写，页图在 ledger；块起始页与实际 marker 页不完全建模，单 claimant 的已绑语义错配仍可能漏检，不能宣称所有已绑正确。首轮7处页图及 p200 的400dpi crop 已结构化，`review-fix-plan.json`、`product-read-v2.md`、`rollback-derived-v2.json` 可复核。
- **v2 新引入错链与 v3 纠正**：`independent-review-v2.md` 判 I1 ADDRESSED，但抓到主 Agent 将1932④⑤误绑到p418的1936/1937。v2 的375条与415链接同样无悬空，说明“链接合法／数量相等”不能证明指对。v3 按真实页与块身份改为：1931④→1936、1931⑤→1937，1932④→1942、1932⑤→1943，1932⑥→1944；无新增正文编辑，v2 错版及 rejected/accepted mappings 保留在 `review2-plan.json`。派生快照回滚、全部373条 dry-run 与 apply 均留证。同块缺 marker 退化和空 slot 动作提示也先 RED 后 GREEN 硬化。
- **状态**：`independent-review-v3.md` **Approved，C-1 关闭，无新增 Critical/Important**。最终 bindings 377、markers 700/377、notes 792/377、unbound 323、refs/defs 417、无悬空，note_content_lost=0；原始快照360行逐身份不变。8处结构字符对应 raw real_loss=8，未写成0，content_preserved=false 保留；未解释损失为0。最终未决409=323未绑＋45页级待证＋40 contd＋1 pseudo，verify accepted=false，QC 2未锚+1空章。diagnose 147、footnote 108、契约34通过，强制链11×EXIT=0；全 BCA 1082 项仍只有基线1 failure＋3 errors。证据以 `verification-summary-v3.json`、`product-read-v3.md`、`rollback-derived-v3.json` 和三轮评审为准。**共享注门禁已实现、秦汉样例已修复；不是脚两类闭环候选或收敛**，缺合法共享真书正例与后续≥2本证据。已绑语义错配仍可能漏检，块起始页不等于实际 marker 页。未改 GUI/DSH/用户书库，未 commit/push。

## 病例 146｜连续图、段内图注与段末标记——三格式不能只看 EPUB，检测输入不能混用形态（2026-11-06）

- **现象**：秦汉62原指向65“睡虎地秦简”，真实续文是66“本就是两种学问”；65实为左图图注。487的“违（周）”在下一页续“礼其来已久”，却被图版断开。65被改为 `image_caption(image=63)` 后，内联图的 caption 又被推到整段之后；段内 `<img>` 在 MD/TeX 被 `get_text()` 剥掉。巡检对段末 `$^{①}$` 与 `<sup>①</sup>`／裸圈码／无标记的同一句话给出不同结论。
- **根因链**：错误 contd 目标＋图注角色误标 → 段末 `）` 被机械当成句末；连续图未进入同一续文通道。`stage3_epub` 把 caption 延迟到 `flush_para` → 图与注分离；`stage3_export._walk` 只保留整段内联 HTML → 图片引用在另两格式消失；TeX 图内 alt 与独立 caption 重复；巡检剥标记判句末，却把 raw LaTeX 交给 `_should_merge` → 已句末被误判为可续写。图片存在、文字存在和链接数量相等都不能证明三格式语义正确。
- **修补点（文件：函数）**：`stage3_epub.py::_contd_inline_image_ok` 仅对已证实的（周）＋“礼”续词放行，`_contd_following_text` 允许连续 image，table／正向层级 title／无资产仍阻断。内联 caption 以 `<span class="caption">` 紧随图，普通独立 `<p class="caption">` 不变。`stage3_export._walk` 只提升 p 的直接 img 和该类 span，保留两侧文字、公式与脚注；`_drop_duplicate_img_captions` 在同一原段配对，普通同文图注保留图内 caption，带 noteref 的图注保留独立事件与链接，不把 footnote 放进移动参数；`_referenced_fids` 纳入 caption，防止章末重复兜底。`bca/scan_tools.py` 以真实 owner／transition 判邻接，unsupported 的合并判据改收 `_contd_seg`，句末识别同时剥上标／裸圈码。
- **先 RED 后 GREEN 与误判纠正**：图注位置、双图／独立图、同段公式脚注、caption noteref 均有失败用例再转绿；无 caption 保留 alt，普通独立图去重不变。四种段末标记形状统一报 medium，不批量清除 contd。旧断言曾把 alt 当 caption、把“真实内联也必须报候选”当规范，均已按真实渲染纠正。p80 的320→321经页图确认①后另有缩进段，旧“不得报”改为 unsupported／非 blocked；正常小写续行负例保留。连续图夹具改用真实62→66形状，不再把487的词形与62的图注混成不存在的数据。
- **独立评审**：首轮 `independent-review.md` 判 Needs fixes（图注远离／标记归一化两 Important）；修复后 `independent-review-fix1.md` scoped **Approved**，两项 ADDRESSED、无新 Critical/Important。复审同时纠正其早先“右图题注源头不存在”的误判：Stage1 index99／726 的 `image_footnote` 实有“张家山汉简”“人殉之最：秦景公墓（秦公一号大墓）”，缺失发生在后续 Popo 映射，未谎称 OCR 未识别；不把 `image_footnote` 一律当 caption，另列通用分诊。
- **回归与真实产物**：十一项强制链逐项 EXIT=0（merge51／export69 等）；scan88、scan_extra72、scan_tools67、diagnose147、contract34、stage3_bind52通过；全 BCA 1085 项仍只有基线1 failure＋3 errors，未修无关失败。秦汉三格式实读为图→注→续文，TeX 图内唯一 caption，脚注链接417无悬空，`note_content_lost=0`，377 bindings不变。跨书只读 build_units＋双发射器：秦汉54、baci36、born2源图引用在MD/TeX无缺失；defend无图片正例。派生副本回滚六文件hash一致，后续复验明确 `rollback_reused=true`，不伪称再次回滚。
- **状态与挂账**：**通用窄能力已实现＋秦汉目标样例已修复，未达连续性类闭环候选或收敛**。当前 EPUB 对照实算 `real_loss=0/content_preserved=true`；旧错位版本 `content-final.json` 的 real_loss=1 保留，未人为清零。病例146当时门禁 `accepted=false`：456 issues 含2 info，454未决=footnote368＋contd85（unsupported62／blocked9／paragraph14）＋pseudo1；候选增加是此前漏检被揭示，不是50处新错或自动修复。数字上标末段6条当时静默，已由病例147续接；其他未覆盖形态见147，不能凭圈码修复宣称所有编号覆盖。QC仍有2未锚＋1空章，近似格式检查EPUB2／MD3／TeX17缺失报告（TeX展示10个样本）。证据 `_regress/agent-runs/bca-quality-gates-001/contd-followup/`。未改 GUI/DSH/ADR状态/用户书库，未调用 OCR/API，未 commit/push。

## 病例 147｜数字上标段末——句末标记不能只看圈码，守卫必须同时约束渲染与巡检（2026-11-06）

- **现象**：秦汉203→204、491→492、535→536、1292→1293、1309→1310、1596→1597 的源段以 `$^{28}$`／`$^{41}$`／`$^{22}$`／`$^{29}$` 结束，目标在原页均有独立缩进段，但 `contd` 把它们并成一段。此前圈码归一化已修，数字上标仍静默。
- **根因链**：`_FOOTNOTE_END` 只认圈码 → `_should_merge` 看到数字结尾便按“非句末／小写续行”放行；`_contd_seg` 把 `$^{41}$` 转成 `<sup>41</sup>` 后仍命中同一缺口 → 巡检 `unsupported` 漏报，渲染也自动合并。直接扩 `_FOOTNOTE_END` 到所有数字会把普通数字／公式误当脚注，不能采用。
- **修补点（文件：函数）**：`stage3_epub.py` 新增 `_NUMERIC_SUP_END`，只匹配“句末标点＋1–2位数字的 LaTeX／HTML 上标”，同时用于 `_should_merge` 与同页 `_rule_merge_ok`；跨页继续共用 `_should_merge`。`bca/scan_tools.py` 的 `sentence_finished` 改读原始 content，避免 HTML sup 提前剥成普通数字后无法判句末；合并判据继续使用 `_contd_seg`。该补充不是六条 raw LaTeX 样本被检出的原因，真正根因修复是数字守卫与渲染共用。
- **正反例**：`render-numeric-sup-red.log` 证明 raw `$^{41}$`／`$^{22}$` 会错误合并，`scan-numeric-sup-red.log` 证明 `unsupported` 漏报。普通数字反例过短触发既有短标题守卫后，仅加长夹具文字，不改旧规则；HTML 句末读取修正后，`render-numeric-sup-green-v2.log`、`scan-numeric-sup-green-v2.log` 通过。公式、普通年份、裸数字、合法英文小写续行不误拦；`_FOOTNOTE_END` 未扩为任意数字。merge53、scan89、export69、diagnose147、contract34通过，十一项强制链全 EXIT=0，全 BCA 1086 项仍只有基线1 failure＋3 errors。
- **真书处置**：逐页核实六条源段收束、目标另起缩进段，使用现有 `popo_update(dry_run→snapshot→apply)` 只清六个 `contd`，快照 `20261106-055048-2b46`。其它块逐字段不变、377 bindings哈希不变，不修改文字或注号。实际 EPUB／MD／TeX 均逐条确认源／目标成为相邻独立段，不用短引文误定位其它章节。
- **守卫的另外两处效果**：1119（p234）与1751（p382）的 `contd` 本已是 -1，旧版却自动跨页合并到1122（p235）／1755（p383）。新守卫阻止了这两处错并；重读页图确认目标均另起缩进段。产品总计 **8处段界变化＝6条手动清除＋2处守卫拦截**，未把后两条写成字段修改。证据 `guard-cases.json`、`guard-extra-pages.json`、`export-boundaries.json`、`run/review-probes/para-diff-exact.log`。
- **证据链与内容安全**：新 run_dir 初缺17个旧脚注证据文件曾产生477未决，不能误算内容退化；按原路径复制26个PNG并逐hash重放后，正确基线为460（unsupported68），处置后454（unsupported62／blocked9／paragraph14）。`content-compare.json` real_loss=0，脚注417链接无悬空、`note_content_lost=0`，EPUB valid。派生副本回滚六文件hash一致，真实暂存书未回滚。跨书扫描计数未变；真实 build_units＋双发射器图片引用无缺失，但未做异型书整本重渲，不能当后续新书证据。QC仍有2未锚＋1空章，近似格式检查仍不一致。
- **独立 Approved 与挂账**：`independent-review.md` **Approved（限窄守卫＋六条处置）**，无 Critical／新 Important；评审补出的8处段界账目已复核并补齐。**这只是通用窄能力＋秦汉目标样例，未达连续性类闭环候选或收敛**。英文句点、三位上标、裸数字、noteref包裹的数字上标仍未覆盖，未有新证据前不放宽。454未决不是清零，也不证明全书正确。证据 `_regress/agent-runs/bca-quality-gates-001/contd-digit-sup/`。未改GUI/DSH/ADR状态/用户书库，未调用OCR/API，未commit/push。


## 病例 148｜嵌套图表注文——Stage 1 有原文不等于进入 Popo，归属正确也不等于位置正确（2026-11-06）

- **现象**：Stage 1 图片／表格记录里的 `image_footnote`／`table_footnote` 在转换后消失；秦汉右图“张家山汉简”、墓葬图注和 baci 表下数据来源都受影响。原 `popo_insert` 又要求视觉记录必须有 `text`，并按 stage1_idx 拒绝同父多条注文，无法通过正式安全链恢复。
- **根因链与修补点（文件：函数）**：`popo/convert.py::content_list_to_pages` 原先只读 caption，现按原数组索引逐条 emit 嵌套注文，`source_id=<原source_id>.fn<字段索引>`，不改称 caption。`_link_nested_footnotes` 只按原始 source_id 和同类型父块链接，非法后缀、缺父块、类型错配保持 -1。`stage2_hybrid.py` 在模型配对前建立归属，`image_pairs` 与 `large_block_linking` 均不得覆盖。`bca/mutate_tools.py::popo_insert` 要求 content 在原字段中唯一匹配，核验 source.type/source_label、真实父块及显式 image，内部生成 `.fn` 后缀；同 idx 多条按原数组保序，伪造后缀、空字段、重复歧义、错父块均整批不写。构造后只对**本批新注文＋既有视觉父块**调用链接器，不遍历改写旧块。
- **位置缺陷与窄修**：首轮真书亲读发现，内联图片把 `image_footnote` 放进 `pending_decorations`，p23 图注落到后续长正文后，p110 也晚于一个正文段。`stage3_epub.py` 现对有注文图片退出内联暂存分支，图后立即输出注文；无注文内联图片及 caption 不变。新增内联反例先复现“图→后续正文→注文”，再转为“图→注文→后续正文”。
- **TDD 与独立评审**：转换44、变更93、Stage 3 merge 55通过，十一项强制链及八项相关测试全部 EXIT=0；全 BCA 1090 项仍只有已登记的1 failure＋3 errors。首轮 `independent-review.md` 为 **Changes needed**：I-1 全表重链会改写无关旧块，I-2 大块包含会覆盖确定性父图。两条均先 RED 后最小修复，见 `review-guards-{red,green}.log`；修复后 convert44＋mutate93＝137项通过，`independent-review-fix1.md` scoped **Approved**，两项 ADDRESSED、无新增 Critical/Important。
- **真书恢复**：按原始 source_id 恢复 qinhan:99→图片64、726→图片490、1006.fn0/fn1→图片696，以及 baci:578.fn0→表格411；新增块2507–2510、1892。删除新增块后原块表逐字段完全相同，377／152 bindings hash不变。秦汉净增33字、real_loss=0，两处 boundary 是把内联图注移回图后所需的段界拆分；baci 同代码 A/B 只新增71字表注、零旧段缺失。EPUB 的紧邻前驱、MD／TeX 的顺序均已亲读，nav逐条不变，链接 pass。派生副本六文件回滚通过，真实暂存书未回滚。
- **基线与未决**：秦汉454未决与上轮一致；baci 重放29张 bindings 原图并逐 hash 后，与同代码未加表注基线均为21个连续性未决。旧183及新 run 缺图时的52均不作有效基线，不能写成“本轮修好131项”。两书 `verify.accepted=false`，QC 仍有既有未锚标题／空章；近似格式检查仍不一致。病例148当时秦汉共有21个非空嵌套字段、22段注文，首轮只恢复4段，其余18段随后由病例149处置；其他同族字段不得自动全量改称图注。后续全量审计与38段跨书恢复见病例149。
- **状态与挂账**：**通用窄能力＋秦汉/baci指定样例，未达脚两类本轮闭环候选或收敛**。内联修复后的 pending 死路径、MD/TeX 无嵌套注文专用显示样式、convert 图下沿 bbox 与 BCA 恢复父块整框 bbox 的语义差异仍开放；其它书只读 build_units＋双发射器不等于整本重渲。证据 `_regress/agent-runs/bca-quality-gates-001/image-footnote-map/`，含 `verification-summary.json`、`product-read.md`、同代码 A/B、两轮评审及派生回滚。未调用 OCR／模型 API，未改 GUI／DSH／ADR Proposed／用户书库，未 commit/push。

## 病例 149｜嵌套注文全量审计、注文漏号与双缓存来源——先把来源说清，再谈恢复（2026-11-06）

- **现象**：病例148只恢复5条嵌套图／表注，秦汉仍有18段、baci仍有20段未映射。共享注的契约反例虽全，但真书正例难以取得。另有两书注文区原页明明印有①，Stage 1／Popo 却漏掉该字符；minfa 的 source_id 还可能被默认对齐到另一引擎的无关记录。
- **根因链**：嵌套注文必须保留原数组索引、角色和同类型父块，不能以文本相似度、caption 或另一 `*_footnote` 类型冒充。无开头编号的 `page_footnote` 既可能是合法续注，也可能是源识别漏号，必须看原页。`structure.engine=hybrid` 是 Stage 2 别名，不是源缓存选择；pipeline 已将本次源引擎写入 `stage1_engine.json`，stage3 已遵循，BCA 旧候选顺序却会按目录名误取 MinerU。
- **修补点（文件：函数）**：`bca/footnote_tools.py::_nested_note_findings` 全量对账嵌套字段，以原 `.fn<索引>`、精确类型与真实父引用判定，`counts.nested_unmapped_total` 是 cap 前总数；非 list、非字符串、重复内容、缺父／错父／错型／歧义均不给猜测性恢复，缺 Stage 1 fail closed。`bca/diagnose_tools.py::_footnote_gate` 对 `missing_binding` 给 `nested_note_restore`，唯一父块的 `wrong_parent` 给 `nested_note_relink`，其余包括 `wrong_type` 给 `nested_note_source_review`，不自动改块或伪造例外。`bca/context.py::_candidate_engine_dirs` 优先 `stage1_engine.json` 的合法目录名，保持 structure 别名与旧回退；`discover_stage1()["engine"]` 仍是 Stage 2 别名，真实源看 `dir/content_list_path`。测试 `ContextTest.test_stage1_discovery_prefers_run_engine_stamp` 先证 mineru≠paddleocr，再转83项 GREEN。
- **嵌套38段真书恢复**：逐页复核后走 dry-run→六文件快照→`popo_insert`。秦汉18段、baci20段均与原字段逐字一致、父块与类型正确；baci:1812 的表续到p244，注文实际也在p244，仅覆盖新注文页码，不改Stage 1或父表。原块除新增外逐字段不变，377／152 bindings hash不变。秦汉净增164字；baci相对恢复快照与同代码A/B均净增1363字，废弃旧文案中无证据的1292。baci 41→21仅移除目标20条nested_note_unmapped；秦汉454个其它未决与旧基线逐项相同，但旧基线无嵌套审计，不冒充恢复前A/B。三格式、nav、链接、内容对比与派生回滚通过；首轮报告将baci的20串到秦汉，已修脚本并 RED→GREEN，未改生产门禁或书籍。Task 1、Task 2 均 scoped Approved。
- **共享注证据边界**：60项门禁与证据契约测试通过，覆盖逐 claimant、同块多 marker、无号共享、缺 marker、编号 mismatch、实际页错误和 hash 拒绝。预扫描16个真实工作区，138组多源候选只来自秦汉3个历史副本，70组目标还是 text；note223与minfa p181均证伪。当前没有至少两本合法真书正例，保留 `shared-positive/not-found.json`，不把合成 fixture 当真书正例，不自动创建共享绑定，也不宣称共享注不存在或已闭环。
- **跨书注文漏号恢复**：选秦汉p15/p45、minfa p448/p498，四页原图与注文区原生分辨率裁片均确认正文①和注文①存在，缓存只漏注文①。每块仅执行 `after="①"+before`，正文不改；`popo_update(source_text_correction=true, source_text_policy=aggressive)` dry-run 后以真实 marker 页图建立 low binding。秦汉377→379，minfa 0→2，非目标块与bindings不变。首次将绑定级 `detail` 误写成 `note` 被工具拒绝后已完整回滚；minfa 原无bindings，采用默认源快照记录缺失＋产物快照，派生逆序回滚删除新文件。默认verify秦汉454→452、minfa 1105→1103，均只移除目标2条unbound且added=0。三格式/nav/链接通过；每书比较器real_loss=2均是未绑注占位符※→原页①，旧注全文保留、净字数不变，未改比较器凑零。minfa另有34处标点归一化差异，尚无同代码A/B，不归入四条收益。Task 4 独立 Approved，Minor呈现项复核维持。
- **验证**：根 AGENTS 十一项全部通过；Task 2 全量相关757项（9套件，`nested-restore/related-final.log`）、Task 4 相关563项通过，集合有重叠不相加。全 BCA 1142项仍只有既有1 failure＋3 errors（audit page_offset、format normalize、cover tex目录、hanyu p70），无新增失败，不称全仓全绿。秦汉QC仍有2未锚＋1空章；minfa qc_exit=0但有67空章、258数字编号提示、双缓存与未进结构块黄灯；format_consistent=false与verify.accepted=false保留。
- **状态**：**通用窄能力＋跨书全量样例／真实证据链，不是脚註类本轮闭环候选或收敛，更不是三类 Goal 完成**。嵌套 wrong_type／歧义／非法值的 source_review 尚无自动接受出口；共享注缺至少两本合法真书正例；其它未绑、连续性、影印OCR和完整Stage 2/3覆盖仍开放。工具面仍30，ADR-0001仍 Proposed，未接正式管线/GUI。证据 `_regress/agent-runs/bca-footnote-next-001/{nested-gate,nested-restore,shared-positive,marker-recovery}/`。未调用新OCR／模型API，未读密钥或用户书库，未 commit/push。


## 病例 150｜印刷插页中的续行——可拼通不等于应合并，先修真实类型缺陷（2026-11-06）

- **现象**：baci p127/p128 的 639 以“……的用”结束，643 以“词中可以看到……”续接，但两者之间隔着图片和 642 的独立新疆拜城案例。按文字可拼成一句并不代表应改变原印刷顺序。另有一个独立缺陷：Stage 1 将加粗续行标成 `text_level=2`，Popo 因而成为 `title/title_level=2`，未来重建会错误升为二级标题。
- **根因链与拒绝方案**：原合并提案会把后缀搬到图和案例之前，偏离原书；设 `639.contd=643` 又可能把独立案例并入主句。`structure_set` 明确不允许写 `tree`；`structure_rebuild` dry-run 出现 added 80／removed 44／moved 191／retitled 4、深度字段差异 3239，远超局部目标，失败方向只能是不执行。独立 reviewer 初审据此否决合并，改判只需修复 643 的误标类型；`targeted_tree_reconcile` 本例不需要，也未批准或实现。
- **处置（书籍数据，无生产代码改动）**：只将 643 `type: title → text`、`title_level: 2 → null`；键保留、值为 null，不是删键。`content`、`contd=-1`、其它 1906 块、`structure.json`、152 条 bindings 均不变。六文件快照 `20261106-122624-9ba5`；当前六文件哈希已在恢复后重新核对，仍等于 `apply/type-summary.json` 的 after 值。旧 `apply/update-result.json` 是已回滚的合并尝试，不是当前状态。
- **验证与独立 Approved**：EPUB 所有 XHTML 正文逐字节不变，MD/TeX 哈希不变，nav 不变；保持 639→图→642→643 的原印刷顺序。字符数 223221→223221，`real_loss=0`，152 条脚注链接通过。修复后重建 dry-run 不再产生该续行的二级标题，643 留在原正文节点；未执行 rebuild apply。派生副本回滚恢复 `title/title_level=2`，正式暂存书保留 `text/null`。默认连续性未决 **21→21**，removed=added=0，不能称段已接回或连续性收益。`agent-44` 对 type-only 路径给出 scoped **Approved**，报告 `contd-review/independent-review.md`；四个 Minor 呈现项已补齐。
- **回归**：中断前最后一次 `marker-recovery/compare/regression-summary.json` 已复读，十一项强制链与九个相关模块均 exit 0；全 BCA 1142 项仍只有既有 1 failure＋3 errors（audit page_offset、format normalize、cover tex 目录、hanyu p70），无本切片新增失败。本例未新增生产规则或测试，也未把 reviewer 未等待的回归冒充其结论。
- **状态与边界**：**仅为证据驱动的块类型修复与重建反例，不是连续性类本轮闭环候选或收敛**。baci `verify.accepted=false`、`format_consistent=false`，QC 仍是既有红灯（1 条未锚标题＋2 空章）；其余 21 个连续性未决和整树陈旧是独立问题。共享注扩展搜索仍为 `not_found`：134 个实际多源 slot 组均来自秦汉历史副本，19 份扩展 bindings 也只有秦汉存在多源组，当前原样保留的共享组为 0；已核页证伪，未逐组亲读全部134组，不得伪造跨书正例。Task 3 和总 Goal 保持开放。证据 `_regress/agent-runs/bca-footnote-next-001/contd-review/`。未调用新 OCR／模型 API，未改 GUI／DSH／ADR Proposed／用户书库，未 commit/push。


## 病例 151｜contd 越过独立正文——目标存在不等于阅读序合法，豁免只能来自已采纳链（2026-11-07）

- **现象**：秦汉 103→105、1124→1130 与 defend 111→113、178→180、185→187 的源段在原页均已收束，`contd` 却越过一个或多个独立正文段。旧产物会把目标块接到中间独立段后面，而不是接回声明的源段；Stage 3 的 blocked／paragraph 门禁能报出，但 Stage 2 与 BCA 写入口仍允许这种声明。
- **根因链与通用修补点**：`stage2_hybrid.py` 旧回写只按模型 pair 赋 id，`bca/mutate_tools.py::_checked_contd` 只查目标存在。现由 `popo/inference.py::independent_text_between` 统一找出正向区间内未作为 contd 目标并入链的非空 `text/list_item`；`_checked_contd_reading_order` 在 update 的完整 prospective 块表及 insert 构表后拒绝写入，失败发生在 dry-run 返回、快照和写盘之前。直接续写、只隔脚注及中间块本身已是目标的特殊链保留；title/image/table 仍靠 `contd_chain`，自指／环不扩权，历史数据不批量清洗。
- **初审 Important 与不动点修复**：初版 Stage 2 把全部模型提议目标都当豁免，导致“被拒 pair 的目标”合法化另一条坏 pair。独立 reviewer 用 X/D/A/B/C＋`0→3,2→4` 复现 `[-1,-1,5,-1,-1]`。新增同形 RED 后，Stage 2 改为只让既有及**已实际采纳** pair 的目标提供豁免，按不动点接受并重试暂缓项；顺序无关的特殊链仍成立，被拒／非法 pair 不再污染豁免集。`independent-review.md` 为 Changes needed，`independent-review-fix1.md` scoped **Approved**，I-1关闭。Reviewer另更正其首轮 BCA 举例：B.contd=C 使 C 而非 B 成为目标，文档按真实入边说明。
- **TDD**：首轮跨独立段 Stage2、BCA update/insert 三条 RED 均先证明旧行为会写入，再转绿；直接／脚注间隔／特殊链负例通过。I-1 的 RED 精确为 `[-1,-1,5,-1,-1] != [-1]*5`，另加顺序无关用例。最终相关五套件 **480项 OK**（convert／mutate／scan_contd_chain／diagnose／stage3_merge，集合含义不可与其它轮相加）。十一项强制链和九个相关模块最终均 exit 0；全 BCA **1145项**仍只有既有1 failure＋3 errors（audit page_offset、format normalize、cover tex目录、hanyu p70），不称全仓全绿。
- **两书受控处置**：逐页核实后只清五个源字段为 -1，不改正文、目标 contd、结构树或 bindings。秦汉快照 `20261107-090114-78ad`，defend `20261107-090302-74b9`。秦汉默认未决 **452→448**，移除103/1124各 blocked＋paragraph；defend **434→429**，移除178/185 blocked及111/178/185 paragraph，added均为0。defend最新基线434取代旧报告365，不用旧数凑账。
- **三格式亲读的真实分级**：秦汉103与defend178/185在三格式均与中间独立段分离；defend111的EPUB原本已分离，MD/TeX恢复该段界，不能拿EPUB冒充可见收益；秦汉1124虽清掉错误声明，1130仍被1129“治国纲领曰：”的自动规则并回，三格式均记 `residual_rule_merge_open`，另立冒号引文开放项。这里只证明“与中间owner分离”，后续其他contd不冒充已正确。
- **安全证据**：两书 `real_loss=0`，字符数363323／601149不变，nav与EPUB validate／脚注链接 verdict=pass；秦汉379 bindings及419/419链接不变，defend原无bindings，`md_duplicate_defs=1`改前既有且不变。QC秦汉 exit1、defend exit0；format_consistent均false、verify.accepted均false。派生副本回滚恢复本轮快照，源书保持修复；`rollback_reused=true`只表示只读复验复用本轮派生回滚证据。defend缺bindings首次显式快照被拒时尚未写入，改只快照常存文件；秦汉首次render未显式 `dry_run:false`只得预览，随后真实重渲并更新hash，未重放字段写入。
- **状态与挂账**：**通用窄能力＋两书目标样例，不是连续性类本轮闭环候选或收敛**。冒号引导引文自动合并、其它未决和后续≥2本新书无需手工兜底仍待证。Stage 2 越界正向 pair 可写悬空 contd、模型回写 `except Exception:pass` 静默丢对是 pre-existing Minor，另立任务；缺id blocker文案保持 deferred、仍fail closed。共享注Task 3仍 `not_found`，总Goal开放。证据 `_regress/agent-runs/bca-footnote-next-001/contd-cross-book/`。未调用新OCR／模型API，未改GUI／DSH／ADR Proposed／用户书库，未commit/push。


## 病例 152｜冒号后的缩进引文——自动合并必须读版式，非正级标题也必须取对坐标（2026-11-07）

- **现象**：秦汉 1129“治国纲领曰：”后的 1130《食货志》引文、defend 116 后的 117“Discourse battle…”在原页都是缩进独立段，旧产物却并入引导段。`_CONT_END` 把同页冒号当成强续写信号，完全不看几何；前页 binding／非 binding 两条路径还会经 `_merge_broken_paragraphs` 再并一次，不能只修 Popo 正文。
- **通用修补点（文件：函数）**：`stage3_epub.py::_bbox_x0` 统一 0..1 与 Stage 1 的 0..1000；`_colon_indented_boundary` 只在**同页、源文本冒号收尾、下一文本块左缩进增加 ≥0.025**时禁止自动合并，其他标点、跨页、小缩进、缺／非法 bbox 保持旧行为。`_previous_text_bbox` 回看最近正文块；`_rule_merge_ok` 接收可选 bbox，Popo 渲染与 `bca/scan_tools.py::_contd_paragraph_map` 共用。前页两条路径由 `_merge_page_parts` 先切组，组内仍走旧 `_merge_broken_paragraphs`；长度不齐只是防御回退。旧引擎正文不在本闸门内。
- **章题误切的发现与修正**：004 曾把 517(type=title,level=-1)“周秦之变：”与 518 拆开，证明仅看 text/list_item 会取到更早正文的 bbox。现把 **level≤0 的 title** 纳入回看，并加未闭合引号＋章题反例，005 与原基线一致。独立 fix1 直接读 004/005 EPUB，确认四书中只有这一处差异、无文字增删。最终秦汉为 **19 处实际拆分**，不是004的20处。
- **TDD 与独立评审**：渲染和扫描各有 RED/GREEN；前页未闭合引号、binding 注文、0..1／0..1000、其他标点、小缩进及缺 bbox 均有覆盖。最终相关 **610项 OK**；十一项强制链与十个相关模块 exit 0，全 BCA **1147项**仍只有既有1 failure＋3 errors。`contd-colon-indent-004/independent-review.md` 为 scoped Approved（6个证据边界Minor）；`contd-colon-indent-005/independent-review-fix1.md` 为 scoped Approved，章题问题关闭。
- **真书与三格式**：秦汉1129→1130、defend 116→117 三格式均分离；baci 45→46 小缩进连续段保持，born 中文版整书文本多重集不变。秦汉段落 **2974→2993**、defend **996→997**；baci/born 段落数不变。四书 `real_loss=0`、字符数不变、nav/EPUB validate/链接通过、默认 verify added/removed 均空；未决仍为448／429／21／6。派生回滚通过。baci 的EPUB只差OPF/NCX，born差CSS/OPF/NCX，所有XHTML逐字节相同，不把构建元数据当正文变化。
- **触发点与声明的分账**：`trigger-points.json` 区分几何候选与实际 `changed`：秦汉20候选中19实际拆分，2010→2011因显式contd继续合并；defend 10候选中1实际拆分，817→818同样按声明合并。章题517→518单列 `preserved_not_split`。这样不会把候选数当修复数，也不会把显式声明误当自动规则收益。
- **状态与挂账**：**通用窄能力＋正负例真实回归，不是连续性类本轮闭环候选或收敛**。仅1129→1130／116→117逐页核看，其余18处秦汉拆分未逐页亲读，已给 source/target/bbox/changed 清单供复核；旧引擎正文、小像素值、扫描body首块坐标差异保持少拦边界。共享注Task 3仍 `not_found`，后续≥2本新书无需手工兜底仍未证明。证据 `_regress/agent-runs/bca-footnote-next-001/contd-colon-indent-005/`，早期001–003只作路径纠偏，004保留章题反例。未调用新OCR／模型API，未改GUI／DSH／ADR Proposed／用户书库，未commit/push。


## 病例 153｜Stage 2 非法 pair——索引越界不能靠异常静默变成“无阻挡”（2026-11-07）

- **现象**：独立评审留下的 N1/N2 证实，Stage 2 对正向越界目标会写入悬空 `contd`；负源索引还会落入 Python 负下标写到别的块，异常被 `except Exception:pass` 吞掉。`independent_text_between` 对非法输入返回空 blocker，使“非法”与“无阻挡”不可区分。
- **最小修补点（文件：函数）**：`stage2_hybrid.py::_contd_pair_indices` 统一要求 dict、非 bool 整数且 `0 <= src/tgt < len(blocks)`，非法 pair 记录后丢弃；接受和最终检查中的异常记录类型与消息，不再静默。`accepted_contd_targets` 初始化简化为空集（本函数初始全部 contd=-1），仍只有实际采纳 pair 提供豁免；不动点、合法回溯和自指不变。bool／非 int／非 dict 只是防御边界，生产 pair 已由 `extract_label1` 转为 int，不夸大为实际可达。
- **TDD**：越界目标旧结果为 `[10,-1]`，负索引旧结果为 `[0,-1]`，先 RED 证明会写入，再转为拒绝。补 source 越界与具体 `src_id/tgt_id` 日志断言；合法回溯／自指仍为 `[-1,2,1]`。最终 `ContdReadingOrderTest` **9项 OK**，相关 **493项 OK**。
- **独立评审与回归**：`contd-stage2-pair-001/independent-review.md` scoped **Approved**，0 Critical/Important。首次完整回归因 compare 目录不存在形成失败桩，已保留 `regression-failed-stub.log`，创建目录后重跑：十一项强制链及十模块 exit 0，全 BCA 1147项仍只有既有1 failure＋3 errors。
- **边界与状态**：**通用窄能力＋合成用例回归，不是连续性类本轮闭环候选或收敛**。本切片只闭合 Stage 2 回写的越界与静默异常，上游 `extract_label1` 文本行静默解析、image/title 的 `except:pass`、deferred None 不变式及日志级别不扩改；没有证据表明暂存书含这些非法 pair，因此不改真书。证据 `_regress/agent-runs/bca-footnote-next-001/contd-stage2-pair-001/`。未调用新OCR／模型API，未改GUI／DSH／ADR Proposed／用户书库，未commit/push。


## 病例 154｜图版转录检测——空白占位、书页题注与同页转录必须同时成立（2026-11-07）

- **现象**：秦汉 p379《四民月令》图版被当作普通正文转录，Stage 1 另有空白占位与“书页”题注，Popo 只剩转录文本。它不是乱码，旧 pseudo_text 六类信号不报；也不能重新捡起已被否决的长宽比／繁体比例检测。
- **通用窄判据（文件：函数）**：`bca/scan_tools.py::_pseudo_facsimile_transcript` 回读 Stage 1，要求空白 text 占位、同页 caption 含“书页”、同页转录文本横向有交叠且 vertical_overlap≥0.8，再以唯一 source_id 对齐 Popo 且**内容逐字一致**。缺任一项或映射歧义均不报。high 只进现有 pseudo_text／verify 待证，绝不自动删除。`_pseudo_stage1_bbox` 统一0..1与千分比，初版误传坐标列表的问题已修。
- **真实误报纠偏**：初版漏 `transcript.page_idx == placeholder.page_idx`，全书文本都能匹配 p379 占位，产生639条误报，未执行裁图或删除。新增跨页反例后真实候选仅1736，原始639日志保存于 `review/cross-page-bug-original.log`。另补空页眉、缺题注、缺 Popo 映射、内容不一致反例，防止换缓存后仅按索引错删。最终聚焦5项、全部 pseudo_text **37项**通过。
- **恢复与裁片**：按原 PDF 裁图并插入 image＋《四民月令》书页题注，归档原转录块1736。最终 `[0.466,0.516,0.801,0.870]` 的 full-framed 裁片包含装饰边框和左右留边；文字区并集与第一次裁片仅作历史存根，只有 full-framed 被引用。未调用新OCR。
- **默认门禁与内容账**：未决 **449→446**，只移除1736 pseudo_candidate和1735 blocked/paragraph，added=0。图版内联后主句前缀＋img＋caption＋续句顺序正确，MD/TeX资产与题注齐全，原转录不再作为正文。`accepted_exceptions=[]` 是候选直接消失，不是伪造例外；`missing_real=1` 对应已归档的证据化移除，不是无解释丢块。
- **差异与回滚**：比较器 `real_loss=1`，chars 363323→363200，`content_preserved=false` 保留。这是普通转录段被含边框图版替代，原块归档、资产hash=23b86d8e…，不是宣称零损失，也不是未解释内容损失。最终派生副本实际回滚恢复原块与三格式，正式暂存书保留修复。
- **独立评审与回归**：`independent-review.md` 与 `independent-review-fix1.md` 均 scoped **Approved**。fix1另确认内容逐字一致防索引漂移、裁片四边边框恢复、直接移除的账目成立；左留边再按fix1 Minor收窄到0.466并做最终派生回滚。强制链与十模块 exit0，全 BCA **1152项**仍只有既有1 failure＋3 errors。
- **状态与挂账**：**通用窄检测＋单正例恢复与默认门禁，不是通用图版识别，也不是影印OCR类本轮闭环候选或收敛**。同页题注＋空白占位＋等高正常正文的反例仍缺，跨书正例不足；当前只有一组真实正例，不宣称零误报或后续新书无需复核。证据 `_regress/agent-runs/bca-footnote-next-001/facsimile-transcript-001/`。未调用新OCR／模型API，未改GUI／DSH／ADR Proposed／用户书库，未commit/push。


## 病例 155｜共享注与图版扩样——搜索零命中不能替代真书正负例（2026-11-07，挂账）

- **现象**：共享注 Task 3 仍缺至少两本合法真书正例；`facsimile_transcript` 仍缺第二本正例和“同页书页题注＋空白占位＋等高正常正文”的真实反例。不得把历史错绑或检测零命中写成跨书验收。
- **共享注页证**：亲读秦汉 p449/p450。历史 note2151 候选与当前 ID 已漂移；当前2149②在p449，注文2153为《汉书》卷24下第1152—1153页；当前2151虽含另一②，其实际位置在p450，对应2163第1157、1155页。二者不是同一注文，跨页合块不能提供共享证据。未创建 low/medium/shared binding，未执行 `footnote_shared` 接受分支。证据 `shared-positive/selection/qinhan-p449-450-review.json` 与两页PNG hash。
- **影印搜索范围**：`facsimile-cross-book-001` 对 qinhan、baci、born、defend、izuno、saint、tiandi-xia、hanyu、minfa、liuqing、gaoshu、qft、jixie、zhongwen36 共14个不同真实工作区运行只读 `readability_scan(pseudo_text)` 并记录 Stage 1／Popo／structure hash；zhongwen36另查简繁“书页”题注变体。没有新增可核正例或关键正文反例。秦汉原正例已在病例154移除，当前零命中不能重复计数。扫描只关闭PDF文字层对照，其余 pseudo 检测照常；未逐本亲读全书，零命中不证明无伪文字。
- **新语料假设未获支持**：库内《1844手稿》先复制到 `_regress`，源／暂存 hash 相同，未改用户书库。PDF 共426页、无文字层，封面为《马克思主义哲学经典文本导读》上卷；亲读前12页与每24页抽样，未见适合本轮的手稿图版候选，因此不启动整本OCR。它只是**抽样后不选用**，不是全书负例。证据 `facsimile-cross-book-001/evidence/manuscript1844/review.json`。
- **根因与处置边界**：历史多源绑定不能证明合法共享，块起始页不能代替每个 marker 的实际页；当前语料也不能证明图版三要素的可分性。此切片没有证实新的生产代码缺陷，故不改规则、不加阈值、不改书籍；无生产代码改动，未重跑单元测试／强制链，未调用新OCR或模型。
- **状态**：**挂账、未闭环**。证据总账 `facsimile-cross-book-001/summary.json`。后续须另选确有相应版式的真实语料或复用已核图证据；没有两本合法共享注和所需图版正负例前，不勾销 Task 3 或影印OCR类闭环，不为凑指标放宽证据门。


## 病例 156｜跨页合块的实际标号页——low 页图写入口与审计必须读同一个 page（2026-11-07）

- **现象**：`_marker_span_next_page` 能提示下一页注文候选，`_validate_binding_entry` 却拒绝任何 `page != block.page`，使真实页图也无法建立 low 绑定。秦汉2151跨p449/450，内部①②实际在p450；汉语3293跨p386/387，段末①实际在p387。块起始页不能代替逐 marker 的实际页。
- **TDD 与根因修补（文件：函数）**：`bca/footnote_tools.py::_validate_binding_entry` 先以3项测试复现low实际页被拒绝、错页图未走到证据校验（2 FAIL），medium/high反例原本通过。最小改为仅low可显式 `page=实际marker页`，要求正整数及该页真实 `page_image`；有整数块页时medium/high不得覆盖。随后 `audit-red.log` 又证明旧 audit 仍按块页误拒，改 `_check_binding_page_evidence` 调用读取保存的 `binding.page`。最终3项GREEN、相关344项OK，包含错页/hash、audit同源与medium/high不扩权。
- **真实两书受控写入**：秦汉2147①→2152、2149②→2153（均p449），2151①→2162、②→2163（实际p450），bindings 379→383；汉语3291①→3295（p386）、3293①→3297（p387），0→2。逐 claimant 读原页并核hash，dry-run→源/产物快照→low apply→三格式，未改 structure 或非目标 Popo；其他旧绑定除下述纠正外逐字不变。六条不是共享注正例。
- **评审发现的旧OCR错配**：首次秦汉 verify 新增 `note_multi_source(2163)`，查明2160原页句末实际是④而非②，旧 high ②→2163属语义错配。只将该上标②→④，旧②绑定随源字失效移除，新low④→2165；移除1/新增1，总数仍383。秦汉 `real_loss=1`、`content_preserved=false` 是这一处有原页依据的OCR字符纠正，chars 363200不变，不伪称零损失。
- **基线与门禁**：新run_dir initially 使秦汉446→465，19条均为旧页图文件缺失；按原路径/hash重放11个文件19个引用后恢复446，未豁免。最终秦汉 **446→442**，只移除目标4条unbound，added=0；汉语 **550→547**，移除目标2条unbound及3297的 `footnote_page_without_markers`，added=0。三格式逐“标号前正文→链接→注文正文”亲读，EPUB fn/fnref数字不同仅是内部ID，href/backlink语义正确；nav不变、链接无悬空，派生回滚恢复原六文件，汉语后建bindings删除。
- **内容对照**：汉语原始旧EPUB→after有12条 `real_loss`，原EPUB→同代码重渲baseline也12且逐项相同，baseline→after为0、字数均270033。故12条是旧产物与当前渲染器的既有差异，不归本轮收益；本次两条绑定的同代码增量无内容损失，不用单一 `content_preserved=true` 掩盖旧差异。秦汉只有上述一处已解释源字差异，不改比较器凑零。
- **可见收益口径**：秦汉419→421、汉语实际87→88，真正新增可见锚点共3个，不是6个；2147①/2149②及3291①改前已由旧渲染规则自动锚定，其余是显式账本对齐。hanyu 工具 `noteref=86` 与直接计数88存在口径差，已登记，链接本身及两个目标锚点逐项核过。
- **独立评审与回归**：`agent-44` scoped **Approved（0 Critical/Important，6 Minor deferred）**，报告 `actual-marker-page-001/independent-review.md`。十一项强制链和十模块全部exit0，全 BCA **1155项**仍只有既有1 failure＋3 errors；首次runner缺compare目录失败日志保留，创建后原命令重跑成功。
- **状态与挂账**：**通用low实际页写入口＋两书真实样例，不是脚註类本轮闭环候选或收敛，更不是共享注正例**。六项Minor deferred：structure tree文本副本仍留2160旧②（Popo/产物为④，不整树重建）；hanyu noteref统计口径差；`marker_page=None` 的non-low显式page旧缺口未覆盖；preserved/rebuild旧行由audit页图复核而非重跑page写闸门；机器不判断图像内容是否该页，必须亲读；两书comparison_basis不同已在summary说明。QC两书exit1、format_consistent=false均保留。证据 `_regress/agent-runs/bca-footnote-next-001/actual-marker-page-001/`。未调用新OCR／模型API，未改GUI／DSH／ADR Proposed／用户书库，未commit/push。


## 病例 157｜非数字编号连续注文——字符串不能当数字递增，且同类崩溃要一起闭合（2026-11-07）

- **现象**：当前未绑／混合绑定共享注检索扩到14本时，机械书 `footnote_candidates` 以 `TypeError: can only concatenate str (not "int") to str` 中止。根因是 `_detect_text_note_runs` 对字母／符号的 `key[1]+1`；实际 `a./b./c.` 是技术规格列表，不能用 `ord()` 把它们晋升为注文。
- **通用守卫（文件：函数）**：`_detect_text_note_runs` 仅允许 `number/circled` 递增形成 run；alpha/symbol 不递增、不晋升，数字注文不变。新测试先复现 TypeError，修后 GREEN，明确 `a./b./c.` 与 `*`/`†` 不形成 run、`1./2./3.` 仍形成。初审又发现 `_can_join_section` 对 `page_footnote` 的字母／符号执行同一加法；独立复现后仅数字／圈码做连号，非数字编号按 `gap==0` 保留同页分节，不能靠删除真实注文消错。第二条独立测试同样先 RED 后 GREEN。相关 **346项**通过。
- **共享注候选分诊**：14本当前与混合绑定候选中，14组 strict 全部证伪：民法13组的另一 claimant 是条文／要件裸圈码列举（`occurrence_index/character_start/form/context` 已逐组落盘，含1014双列举与1367/1368共用1365）；秦汉1973②在p424为《氾胜之书》，1974另一②在p425为许倬云著作；高数596①在p42、597另一①在p43是不同邻域定义。机械书最终代码重扫无崩溃、无 strict 候选。`verified_positive_books=0`，未创建 low/medium/shared binding，未执行共享注 verify 接受分支。
- **独立评审与回归**：初审 `independent-review.md` 为 Changes needed（1 Important），指出 page_footnote 分节同类崩溃；fix1 已关闭，其余Minor也已补证据与文档。`independent-review-fix1.md` **Approved（0 Critical/Important，1 Minor deferred）**：数字→非数字可同页合并，非数字→数字不合并且方向不对称，不崩溃、不写错绑定，保留挂账，不为无真书证据的规则扩改。十一项强制链及十模块 exit0，全 BCA **1157项**仍只有既有1 failure＋3 errors。
- **状态**：**通用扫描修复＋共享注证据缺口，不是共享注正例，也不是脚註类本轮闭环候选或收敛**。字母／符号连号能力收缩已写入 bca/README 与 wiki；混排分节方向不对称挂账。证据 `shared-positive/{selection/candidate-triage.json,selection/review-summary.json}`、`non-numeric-note-runs-{red,green}.log`、`non-numeric-page-notes-{red,green}.log` 与 `regression-fix1/`。未改书籍／bindings／GUI／DSH／ADR Proposed／用户书库，未调用新OCR／模型，未commit/push。


## 病例 158｜手稿图版定位为空——原生图裁切只能发生在完整证据链内（2026-11-07，scoped Approved＋Minor挂账）

- **现象**：暂存《德意志意识形态》p64/p292均为真实手稿图版。p292 的 VLM 定位成功并保留图版，无伪转录；p64 虽识别为 image，却只有题注占位和 `images_pending_evidence=1`，因为模型 bbox 为空。原 PDF 另有唯一整页图像和文本层手稿题注，可验证恢复依据。
- **通用窄回退（文件：函数）**：`stage1_vlm.py::_native_manuscript_box` 仅在单个 image 块含 `manuscript/书页/書頁`、PDF 文本层下半页有对应题注、题注外无正文、唯一原生图像覆盖整页时给出裁切框；`_extract_images` 只在模型 bbox 为空时尝试，其余仍 `image_extraction_failed`。新增 `plate_evidence.crop_source=pdf_native_manuscript`；不自动把 `pending_review` 改为已接受。
- **TDD 与反例**：有题注无正文恢复、普通题注拒绝、同页正常正文拒绝、上半页题注拒绝均有独立测试。合成 PDF 的题注截断和原生图未覆盖整页两个夹具问题已修正，未放宽守卫。禁用回退时正例仍失败；上半页 y100 反例在旧条件可恢复，收紧下半页后拒绝。最终4项通过，Stage 1 VLM **35项**通过。
- **真实复验**：最终 `german-ideology-vlm-p064-fallback-fix1/vlm/metadata.json` 为 `images=1`、`pending_review=1`、无伪转录，`crop_source=pdf_native_manuscript`，图版已亲读。p292 不走回退，作为模型定位成功对照。最终 p64 调用曾输出截断／非法 JSON 并重试一次，日志保留；原 `metadata.review=false` 不改写，接受证据须显式重放。
- **回归**：十一项强制链及十模块 exit0，全 BCA **1157项**仍只有既有1 failure＋3 errors（Stage 1 VLM 单列不累加）。证据 `_regress/agent-runs/bca-footnote-next-001/facsimile-cross-book-001/review/native-facsimile-summary.json`、`native-facsimile-{red,green}.log`、`native-facsimile-top-caption-red.log`、`stage1-vlm-green.log` 和最终图版。
- **状态**：**原生图版恢复窄能力＋真实手稿样例，不是旧 `facsimile_transcript` 正例、整本OCR或影印OCR类闭环**。`agent-44` scoped **Approved（0 Critical/Important，2 Minor）**：M1 题注下方正文未纳入判定，保留 deferred，不把“题注外无正文”写成已闭合；M2 p292 字段前产物缺 crop_source，已用当前代码复验为 `model_bbox` 并关闭。原三要素第二正例、共享注正例、整本验收仍开放。证据另见 `review/independent-review.md`。未改GUI／DSH／ADR Proposed／用户书库，未commit/push。


## 病例 159｜历史 blocked 续写声明——按原页清除，不把“能拼句”当合并许可（2026-11-07）

- **现象与分诊**：秦汉6条、defend 4条 `contd_blocked` 指向远处正文。逐块及原页证实：秦汉1132→1158、1351→1353、1424→1449、1458→1461、1755→1791、1911→1913，defend 190→192、193→195、198→201、202→204 的源段均已完整，目标前有独立正文或章节标题。检测器已报出问题；本轮不新增生产规则，不合并、不改字、不改结构树或脚注绑定。
- **受控处置（现有工具：popo_update）**：两书 dry-run 精确命中6／4条，显式源与产物快照后仅将目标 `contd` 置 -1，真实重渲 EPUB／MD／TeX。全部非目标块逐字段不变；秦汉383 bindings、421 refs／421 anchors不变，defend原无bindings。派生副本逆序双快照回滚恢复原六文件／五文件hash，原暂存书保留修复。
- **基线与未决身份**：秦汉新 run_dir 初次得466，根因是13个旧页图文件／24条引用未按原路径重放；逐SHA256重放后回到442，无豁免。初次466 JSON被成功基线覆盖，已明示；另用未变bindings＋空run_dir归档24条可复现缺图finding，不冒充原始输出。最终秦汉 **442→432**（6 blocked＋4 paragraph），defend **429→421**（4 blocked＋4 paragraph），added=0，逐项身份diff吻合；defend不沿用早期425估计。
- **产物亲读与内容守恒**：30个三格式实例逐条读修复前后段落和两书nav；24个实例可见段界改善，秦汉1458、1911两组的6个实例改前已由标题分隔，只算元数据纠正。两书real_loss=0、chars 363200／601149不变，EPUB validate与链接通过，无悬空。修复前格式检查从本轮派生回滚副本实际补跑，前后均 `format_consistent=false`；秦汉QC exit1（2未锚＋1空章）、defend exit0，verify均未接受。
- **独立评审与回归**：`agent-44` scoped **Approved（0 Critical/Important，4 Minor证据呈现项）**。13文件／24引用、初次输出覆盖边界、before格式检查和defend `not_needed` 均已补证，见 `independent-review.md`、`final-review.json`。十一项强制链及十模块exit0，全 BCA **1157项**仍只有既有1 failure＋3 errors（page_offset KeyError、normalize NameError、tex目录缺失、hanyu p70表格未报）。
- **状态**：**现有通用检测＋两书残留样例处置，不是连续性本轮闭环候选或收敛**。秦汉当前432=317未绑＋45页级＋62 unsupported＋7 paragraph＋1 pseudo；defend仍有20 blocked／65 unsupported／116 paragraph，不能写成连续性清零。共享注合法真书正例、原图版三要素第二正例与后续新书证据仍缺；ADR-0001继续 Proposed。证据 `_regress/agent-runs/bca-footnote-next-001/contd-residual-001/`。未调用新OCR／模型、未改GUI／DSH／用户书库，未commit/push。


## 病例 160｜裸符号脚注与共享注——同页佐证、强调反例和显示归一必须同路（2026-11-07）

- **现象**：新书《Feeling Great》最初共享候选与图版命中均为0，但真实p20正文是 `TEAM.*`、页底是同一条星号注文；`_marker_occurrences` 不认裸星号，导致候选、low写入与审计共同漏检。不能把0候选写成共享注阴性。p164另有1187／1197两个量表标题共用1201的2004版权注，p424则混有成对星号强调，不能一并绑定。
- **通用窄修（文件：函数）**：`bca/footnote_tools.py` 新增 `_symbol_note_keys_by_page` 与 `_block_marker_occurrences`，只在同页注文首号匹配时补 `plain_symbol`；符号须紧跟正文词或句末标点，数学区、块首列表、乘号、成对星号强调均不采纳，非数字编号仍不递增。候选、low写入、跨页提示、共享注和旧绑定审计共用该判据。空字符串包含判断导致块首误通过的问题已补显式拒绝。四个脚注用例先RED后GREEN。
- **真实受控恢复**：主Agent亲读p20／p164，dry-run→源与产物双快照→3条low bindings→三格式。仅158→165、1187→1201、1197→1201，不扩写p28/p432凑数；Popo和structure不变。未绑44→41，未决72→69，added=0。两个EPUB标题共享 `fn_3`，MD共享 `[^3]` 定义；逐claimant `footnote_shared` 全证据接受，缺1197或错页仍pending。派生回滚恢复原五文件，新建bindings文件被删除。**合法共享正例达到1本，Task 3仍需第二本。**
- **TeX边界**：现有 `stage3_export.h_inline` 有意不在标题移动参数中发 `\footnote`，两个标题注在章末Notes全文兜底，**不是标题可点击**；p20普通正文为内联 `\footnote{完整注文}`。本切片未改stage3_export，不能把注文仍在误报为标题可点击。
- **格式归一（文件：函数）**：`bca/format_tools.py` 原先不剥合法符号注号，MD标题把 `[^n]` 编号当标题文字，误报已存在的内容。现仅剥 `*†‡§¶`＋空白前缀、MD `[^n]`，标题保留原文并只对同页注文佐证的末尾符号增加去标号候选，raw仍优先。三项格式用例先RED后GREEN，真实删注仍报missing。旧私有调用默认自行建索引、纯数学空needle继续跳过，中间6个参数错误和1个数学误报已修复；相关578项OK，格式模块53项仅既有normalize NameError。
- **基线与内容账**：同代码无bindings派生重渲的nav与当前一致；旧EPUB缺封面是同代码基线已有差异，不归本轮。基线→当前 `real_loss=1`、chars 788490→788488，字符多重集只少两个未绑注占位符※，注文与链接完整，保留 `content_preserved=false`，不伪称0。旧EPUB→当前2条real_loss中另一条在旧EPUB→同代码baseline也为1，非本轮损益。格式检查与同代码基线指标一致；exam同代码新增嫌疑0，旧4条加粗上下文差异不是本轮新增。
- **回归与整体验收**：十一项强制链及十模块exit0，全 BCA **1164项**仍只有既有1 failure＋3 errors。整书 `verify.accepted=false`、`quality_gate=fail`、69未决，缺toc/recall金标，QC exit1（1未锚＋5未分配页等）；不能写整书通过。证据 `_regress/agent-runs/bca-footnote-next-001/shared-positive/symbol-marker/`。
- **状态**：**同页符号注文约束的通用窄能力＋一本真实普通／共享样例，不是脚註类本轮闭环候选或收敛**。`agent-44` scoped **Approved（0 Critical/Important，5 Minor证据呈现项已补正）**：中间格式报告标superseded、exam纯文本改.txt、负控标已执行仍拒绝、run_dir写清、同文块940/1201/1631边界登记。共享第二本、影印三要素第二正例、完整连续性仍开放，ADR-0001继续 Proposed。未调用新OCR／模型、未改GUI／DSH／用户书库，未commit/push。


## 病例 161｜跨真实标题续写——写守卫必须处理标题层级与重置时序（2026-11-07）

- **现象**：病例159已清除的1458→1461、1911→1913仍能经 `popo_update` dry-run重新写入。1459为level 2“第四节”、1460为level 3小节，1912为level 3新节；旧 `independent_text_between` 只看text/list_item，真实标题不构成阻断。
- **通用修补（文件：函数）**：`popo.inference.independent_text_between` 将非空 `type=title 且 level>0` 纳入独立阻断。Stage 2 在续写回写前重置 `level=-1`，标题模型稍后才赋值，故仅当原始 `source_label=title` 时允许正的 `title_level` 回退；`source_label=text` 的OCR误晋升不阻断。正文型title、空content、非法索引、脚注间隔和已并入链的目标保持原行为，未改其它合并／渲染规则。
- **RED与夹具纠偏**：真实两例dry-run接受结果已保存。初版全流程mock把标题level覆盖为-1，修正为保留 `text_level=2/3` 和模型title pair，而非把标题删掉。独立进程恢复旧判据后同夹具 `contd=[4,-1,-1,-1]`，新判据全-1；`source_title_levels=[None,2,3,None]`，最终level=[-1,2,3,-1]，证明时序与回退均实际覆盖。文本误晋升另有RED→GREEN。
- **真实零写入**：新守卫对1458→1461报blocker 1459/1460、对1911→1913报1912并拒绝；structure、Popo、bindings及三格式六文件hash逐项不变，未apply、未重渲。默认verify未决432→432、added=removed=0，accepted=false；nav与病例159一致，QC exit1为既有2未锚＋1空章。没有新产物，沿用159已亲读产物，不虚构本轮修书收益。
- **验证**：5项正反例OK，相关571项OK；十一项强制链及十模块exit0，全 BCA **1166项**仍只有既有1 failure＋3 errors（page_offset KeyError、normalize NameError、tex目录缺失、hanyu p70表格未报）。证据 `_regress/agent-runs/bca-footnote-next-001/contd-title-guard-001/`。
- **状态**：**通用写守卫窄修复＋真实拒绝写回，不是连续性本轮闭环候选或收敛，更不是批量清书**。`agent-44` scoped **Approved（0 Critical/Important，3 Minor）**：M1已公开为未闭合边界——实测秦汉106个 `type=text,text_level≥1`，Popo标题无 `source_label=title`，defend也为0，故Stage 2的MinerU文本标题仍不在该回退内，不能写成Stage 2与BCA均全修；已补边界测试与文档。M2提示已改为“独立正文或真实标题块”。M3保留id列表契约，不新增kind元数据，deferred。第二本共享正例与影印三要素跨书证据仍缺，ADR Proposed不变。未调用新OCR／模型、未改GUI／DSH／用户书库，未commit/push。


- **M1续修（历史阶段：序号文本标题的受限回退）**：真实1459、1460、1912的Stage 1记录均为 `type=text,text_level=2`，不是 `type=title`。当时曾要求 `source_label=text` 另有 `_NUMBERED_HEADING_RE` 的明确章节序号；无序号文本晋升、header、空content、非法level不阻断。带序号正例先RED后GREEN，相关573项OK；fix2强制链及十模块exit0，全BCA **1166项**仍只有既有1 failure＋3 errors。真实六文件hash不变，未apply，未决432→432、accepted=false。**该序号限制已由病例162取消，不是当前判据。**


- **M1续修复核与量化（历史）**：`agent-44` scoped **Approved（0 Critical/Important，3 Minor）**。秦汉106个 `type=text,text_level≥1` 中97个命中序号回退，长度中位数13、最长33；9个无序号章题／碎片当时未闭合，defend未量化同分布。M2覆盖与残口已写清；M3仅 `level_known` 赋值风格，deferred不扩改。旧 `test_stage2_text_source_heading_fallback_is_outside_scope`、`test_stage2_unnumbered_text_source_heading_stays_outside_scope` 已被新语义取代，不应恢复。


## 病例 162｜无序号真标题与装饰噪声——用结构性 text_level 回退，不用序号硬猜（2026-11-07）

- **现象**：病例161的序号回退只覆盖97/106。真实“余论”等无序号标题仍被Stage 2续写；但defend的38个 `type=text,text_level≥1` 样本里，index 97为 `+`、138/1654/1767为 `*`，纯装饰也不能当章节标题。不能只认序号，也不能把 `title_level` 无条件当真值。
- **根因与修补（文件：函数）**：`popo.convert` 对原始 `type=text,text_level≥1` 以 `title_level` 发出 `type=title`；Stage 2在续写回写前重置 `level=-1`，标题模型稍后才赋级。`popo.inference.independent_text_between` 在level不可用时允许原始 `source_label in {title,text}` 的正 `title_level` 回退，另要求content含字母（`isalpha()`，含中文）或ASCII数字（`isascii() and isdigit()`）；序号不再必需。`source_label=header`、缺失/非法 `title_level`、空content、纯装饰、`①`、`１２３` 不阻断。原始level>0与特殊链豁免不变。
- **RED→GREEN**：`test_stage2_unnumbered_text_source_heading_is_blocked_when_structural` 的“余论”在序号正则下 contd=3，先失败后全-1；`test_contd_missing_structural_title_level_is_not_heading` 对 `title_level=None` 普通文本保持放行；`*`／`+` 不阻断。新增 `test_contd_non_ascii_digit_only_title_is_not_real_heading` 先证明 `①`、`１２３` 被旧 `isalnum()` 误列入 `[2,3,4,5]`，修后仅保留 `余` 与ASCII `3` 的 `[4,5]`。相关 **575项** OK；fix4强制链及十模块exit0，全BCA **1166项**仍只有既有1 failure＋3 errors。
- **真实边界**：`source-title-records.json` 证明1459/1460/1912都是 `type=text,text_level=2`；`defend-text-level-samples.json` 记录38个同类样本与4个装饰，`defend-structural-noise.json` 单列。秦汉106个结构性候选均可回退，不再按序号比例计覆盖；这不等于全部MinerU标题或连续性已闭环。header和无元数据文本仍未覆盖。
- **真实零写入**：1458→1461、1911→1913继续拒绝，六文件hash不变、未apply、未重渲；verify未决432→432、accepted=false，nav不变，QC exit1为既有问题，无新产物收益。
- **独立初审**：`agent-44`（task `agent-v4jdgnpj`）**Changes needed（0 Critical／1 Important／2 Minor）**，不是Approved。I-1是长期文档旧段落仍以现在时要求序号；M-1是 `isalnum()` 对圈码／全角数字的误判，与病例032同类；M-2是测试名称仍暗示text_level不晋升。初审提及“病例162完全没记录”为读取时序差，现不沿用；旧段落与Unicode反例已实质修正。fix1（task `agent-2hzk3e3k`）**Approved（0 Critical／Important）**，三项均ADDRESSED；残留Minor为coverage顶层历史boundary未标注，现已补齐。
- **状态**：**结构性 `title_level`＋字母或ASCII数字的通用回退＋装饰反例，不是连续性本轮闭环候选或收敛**。第二本共享注与影印跨书证据仍缺，ADR Proposed不变。未调用新OCR／模型、未改GUI／DSH／用户书库，未commit/push。证据 `_regress/agent-runs/bca-footnote-next-001/contd-title-guard-001/`。



## 病例 163｜共享注跨页门禁——实际 marker 页不能由块起始页或注文页代替（2026-11-07）

- **现象**：共享slot只保存 `(block_id,marker)`，`marker_slots.page` 取块起始页，已保存的 `binding.page` 没有进入共享门禁。`block.page=5、binding.page=6、note.page=20` 时，合法p6证据会被拒；旧 `test_shared_endnote_accepts_either_marker_or_note_page` 又允许只用注文页清claimant，与Task 3逐实际marker页举证冲突。
- **独立初审**：`agent-44`（task `agent-1nkasu5v`）**Changes needed（0 Critical／2 Important／1 Minor）**。A为块起始页遗留，B为注文页替代；Minor是页码来源不透明。初审同时确认《Feeling Great》同页正例与partial／wrong-page负控成立，但A没有第二本真书触发证据，不得把合成反例当跨书正例。
- **通用修补（文件：函数）**：`bca/footnote_tools.py::footnote_audit` 在共享 `marker_slots` 保留旧 `page=block_page`，另加 `block_page` 与 `actual_marker_page`；后者取有效 `binding.page`，缺失或非法时回退块页。`bca/diagnose_tools.py::_footnote_gate` 逐claimant只按 `actual_marker_page` 匹配，注文页不再替代；缺失／非法实际页不进入证据匹配。编号mismatch、同块多marker和pending条目旧形状保持。`bca/evidence.py` 文档同步，未改footnote_bind写权限。
- **RED→GREEN**：`test_shared_endnote_note_page_does_not_replace_marker_pages` 先证旧门禁 `pass` 而应为pending；`test_shared_merged_block_uses_saved_actual_marker_page` 先证p6为pending，并断言p5／p20均拒绝、slot页码来源正确。初次扩展61项另有4个旧输出断言失败，恢复旧pending字段与汇总页列表后6项通过；最终 **61项契约、373项相关测试 OK**，原始失败日志保留。
- **真实只读复验**：主Agent亲读p164两个量表标题的星号与同一2004版权注。当前代码下1187／1197→1201的逐claimant证据接受，缺1197或把1187改为p20仍pending，整书72→69、added=0、accepted=false。block_page／actual_marker_page均164，书籍及bindings hash不变，未apply、未重渲，沿用病例160产物亲读与回滚，不虚构新收益。
- **状态与边界**：**实际marker页门禁的通用窄修复＋一本同页真书正例＋跨页合成反例，不是共享注跨书闭环或脚註类收敛**。合法共享正例仍1／2本；不自动创建绑定。强制链及十模块exit0，全BCA **1169项**仍只有既有1 failure＋3 errors；fix1及展示项 scoped 均 **Approved（0 Critical／Important）**：pending.page现指actual_marker_page，`evidence_page_policy=each_claimant_actual_marker_page`；expected_pages仅保留旧汇总展示。ADR Proposed、总Goal open不变。证据 `_regress/agent-runs/bca-footnote-next-001/shared-positive/gate-review-001/`。未调用新OCR／模型、未改GUI／DSH／用户书库，未commit/push。



## 病例 164｜contd 验收证据串用——同源页图不能跨目标清门（2026-11-07）

- **现象**：`contd_chain` 候选有 `contd` 目标id，但 `_contd_gate` 只按源块、动作和页码匹配 `keep` 证据。同源块改指另一个目标后，旧页图仍可清 `unsupported`；`blocked` 的merge/clear处置依据也未对齐目标。独立初审进一步证实 `paragraph_continuation` 的 `declared_contd/declared_target` 也未参与keep／merge，属于同一机制缺口。
- **独立初审**：`agent-44`（task `agent-l3cy7fj4`）**Changes needed（0 Critical／1 Important／2 Minor）**。contd_chain本体成立；I-1为paragraph声明目标未绑定，M-1为真实暴露面未量化，M-2为defend的7增6减被误写成一一迁移。
- **通用修补（文件：函数）**：`bca/evidence.py::checked_page_evidence` 新增仅contd可用的 `target_block_id`，非bool整数并保留，其他domain带此字段拒绝。`bca/diagnose_tools.py::_find_evidence/_match_evidence` 增加可选目标过滤；`_contd_gate` 对contd_chain要求target_found和合法目标，对paragraph要求 `declared_target.id == declared_contd`，keep／merge／clear均精确对齐。缺／错目标不放行，blocked仍须实际处置并重扫，未声明目标保持旧行为。`evidence_target_policy` 明示契约；pending.target_block_id保留申报id，evidence_target_required表示未解析。
- **RED→GREEN**：contd_chain缺target、错target先证误接受，类型和字段保留另有反例；paragraph四组缺target／错target／正目标／目标缺失先证3 failures＋1 error，未声明旧路径保持。展示项另以缺字段RED后统一申报id。最终 **64项契约、380项相关测试 OK**；旧“错页”夹具先给正确target再测页码，未绕开门禁。
- **真实只读回归**：秦汉432逐项相同，62个unsupported，paragraph 7个候选中2个有声明目标；defend 65个unsupported，paragraph 116个中115个有声明目标。两书缺实际目标均0，目标字段匹配，contd身份无变化。六文件hash逐项不变，defend bindings缺失记None，未apply／重渲，沿用病例159亲读与回滚，不虚构修书收益。
- **基线归因**：defend旧421→422是病例160plain_symbol早于本切片引入的差异：7个星号候选新增、6个页级提示消失（非一一配对），全部marker form已核；不归164、不自动绑定、不改写旧421。真实脚本最初缺bindings直接sha失败，改按快照None记录；随后旧421断言失败，保存diff并核实plain_symbol来源后才完成，失败日志保留。
- **验证与复核**：fix2强制链及十模块exit0，全BCA **1176项**仍只有既有1 failure＋3 errors。初审Changes needed后，fix1（task `agent-vwluo6ib`）**Approved（0 Critical／Important）**，三项均ADDRESSED；pending展示项最终 scoped **Approved（0 Critical／Important／Minor）**。
- **状态与边界**：**两条contd证据路径的目标身份窄修＋合成正反例＋两书默认只读回归，不是连续性本轮闭环候选或收敛**。真实跨目标复发未再现，跨image/table、旧证据迁移和后续新书仍开放，ADR Proposed与总Goal不变。证据 `_regress/agent-runs/bca-footnote-next-001/contd-evidence-target-001/`。未调用新OCR／模型、未改GUI／DSH／用户书库，未commit/push。



## 病例 165｜跨书符号注与紧凑注号——普通脚注工具链有效，格式归一不得误报缺文（2026-11-07）

- **现象**：defend 的175/308/602/687/825/896/926 被病例160的 `plain_symbol` 检为未绑 marker。逐页亲读证明七处均对应校勘、异文或手稿说明，目标177/309/603/689/826/898/928各不相同，**不是共享注**。603的注文以 `*“...` 开头，无空格；`_note_leading` 能识别，但 `_coverage_needle` 仅剥 `*＋空白`，导致正文覆盖和脚注专项都误报missing。
- **通用修补（文件：函数）**：`bca/format_tools.py::_coverage_needle` 新增 `allow_compact_symbol=False`，仅在调用方确认page_footnote时允许剥开头注号及其后空白；`_check_text_coverage` 对page_footnote传True。`_footnote_needle` 同步可选并在脚注专项传True。私有旧调用保持原口径，`*literal emphasis*` 不剥，真实缺文继续报missing。绑定写入、渲染与快照工具未改。
- **TDD**：`format-red.log` 先证真实类型化 `*“...` 被误报；`format-green-intermediate-failure.log` 暴露初版 `(?=\S)` 误排 `* Copyright`，改为块首注号＋空白后 `format-green-final.log` 4项OK。`format-footnote-red.log` 再证整书fixture的603专项missing，第二处 `_footnote_needle` 复用同一参数后 `format-footnote-green.log` 4项OK。相关 **380项** OK；格式54项仅既有normalize NameError。
- **真实受控链**：7条low绑定先dry-run未写，随后显式源／产物快照、apply、真实三格式。bindings 0→7，Popo／structure hash不变；默认未决422→415，added=0，accepted=false。派生回滚恢复原五文件并删除新bindings，QC exit0。
- **产物亲读与链接归因**：七页原图与七组EPUB／MD／TeX语境、href和注文全文均已读。EPUB旧自动链接为175/308/687/825/896，本轮新增602/926；MD新增602。EPUB 9→11、MD 10→11，旧重复定义1→0，**7条绑定不等于7个新增链接**，不按全局总数推断。TeX七条均inline footnote。
- **内容账**：`compare_epub_text` real_loss=0、content_preserved=true，chars 601149→601148。规范化差异仅一个未绑注占位符※归位，不写“7处文字损失”，也没有未解释内容损失。格式正文与603专项误报消失，format_consistent前后均false为既有差异。
- **回归**：强制链及十模块exit0，全BCA **1177项**仍只有既有1 failure＋3 errors。早期取证脚本的inventory字段、MD链接定位和全局计数假设已纠正，未用作生产缺陷或豁免依据。
- **状态与边界**：**已有plain_symbol能力的第二本7个真实普通样例＋格式归一窄修复，不是第二本共享注或脚註类闭环**。合法共享正例仍1／2本，整书verify未接受；独立复核 **Approved（0 Critical／Important，3 Minor证据呈现项已补）**，ADR Proposed与总Goal不变。证据 `_regress/agent-runs/bca-footnote-next-001/plain-symbol-crossbook-001/`。未调用新OCR／模型、未改GUI／DSH／用户书库，未commit/push。



## 病例 166｜真实 contd + keep——独立段可以验收，误标合并也必须能清除（2026-11-07）

- **现象**：病例164的 `target_block_id` 门禁只有合成正例，真实keep尚未发生。秦汉187→188与defend 175→176均为unsupported：源段完整结束，目标另起独立评论／论点，却被contd并段。keep的含义应是“原页证明独立段可以保留”，不是给错误合并背书。
- **真实门禁正例**：p52秦汉奴隶社会论断结束后，下一段转为五种社会形态说的独立评论；p30 `tools of scholarship` 后，`Second` 另起独立论点。两页亲读后提交 `contd + keep + target_block_id`，两例各获一条 `contd_unsupported` accepted_exception，目标id、页图与SHA256匹配。整书 `accepted=false`，不是全书通过。
- **证据目录与基线**：新run_dir缺旧页图时，秦汉456项含24条缺图引用；按归档13文件／24引用路径和SHA256重放后恢复432，未把缺图当内容回退。defend重放病例165的7张页图，保持415。没有伪造假基线或新建bindings。
- **受控清理**：dry-run只把187／175的contd改为-1，随后显式源／产物快照、apply和真实三格式。除目标contd外其他块逐字段不变，structure与bindings不变。默认未决秦汉432→431、defend 415→414，removed恰为这两条contd_unsupported，added=0。
- **真实产物**：六份EPUB／MD／TeX均为 `target_detached_from_source`，原先错误合并已拆开，不是“仅元数据变化”。`real_loss=0`、content_preserved=true、字符数不变，nav与格式指标（除source路径）不变。MD `[^27]` 与EPUB①只是内部引用形式，没有被当成内容差异。
- **QC与回滚**：QC秦汉exit1为既有问题，defend exit0；format_consistent前后均false为既有差异。格式before／after由同一现行代码检查，只证明清contd未新增格式差异，不证明格式修复。派生副本恢复原六文件，bindings保留且hash一致，源工作副本保持修复后状态。
- **独立复核与证据收尾**：`agent-44`（task `agent-m9kq53k7`）**Approved（0 Critical／Important，3 Minor）**。M1已在摘要结构化秦汉 `baseline_without_replay=456`、两书13／7个重放文件与manifest，`finalize_keep.py` 实算源／重放文件hash；diagnostic首行注明缺图触发的fail-closed守卫，原始AssertionError保留。M2已给format文件加同代码对照说明。M3已在apply结果补 `target_block_id=188／176` 并同步生成脚本，未重跑apply。三项均closed，见 `independent-review.{md,json}`、`final-review.json` 与 `finalize.log`。
- **状态与边界**：**真实keep的两书合法样例＋目标段分离，不是连续性本轮闭环候选或收敛**。没有新增生产代码，未重跑全量测试，以病例165同代码回归为参考；跨image/table、其余pending、第二本共享注与影印证据仍开放，ADR Proposed与总Goal不变。证据 `_regress/agent-runs/bca-footnote-next-001/contd-keep-crossbook-001/`。未调用新OCR／模型、未改GUI／DSH／用户书库，未commit/push。



## 病例 167｜索引条目误作连续正文——跨书共性成立，新版式判据未批准（2026-11-07）

- **现象**：defend p318 的 `asylum…→Athens…`、`autodialecticalization…→Babylon/Rome…`，Feeling Great p525→526 的 `Anxious…→AON…` 都是不同索引主条目，却有 `contd`。三例EPUB均为独立 `<p>`，MD／TeX却将不同条目接在同一行；不得笼统称三格式全部合并。
- **根因链（代码事实）**：`popo/inference.py::merge_rules` 只看句末、前缀、长度和有限列表形状，`filter_contd` 没有索引主条目／子项语义。真实文本探针显示两书代表对均满足 `merge_rules` 并进入候选；`independent_text_between` 对相邻索引项无阻断，`stage2_hybrid` 的独立正文／真实标题写守卫无法区分它们。`contd_chain` 对所选链 unsupported=0，`paragraph_continuation` 只有宽泛 review，尚无索引专用处置。`stage2_vlm._rule_contd` 另有零LLM规则入口：对未改VLM缓存仅在内存执行 `_annotated_blocks`＋`_rule_contd`，得111对，目标4079→4080、4168→4169、4871→4872与现Popo一致，见 `vlm-rule-probe.json`；不能只改模型提示词。**未重跑完整Stage2或读取hybrid历史模型响应，不把根因夸大成当前提示词已单独复现。**
- **反例与边界**：defend p333 `truth (continued)` 是同一主条目续页；Feeling Great 的 `thoughts` 主条目下存在同文 cognitive 子项，不能只按相邻文字判错。defend declared index 的p295实际为Course Summary，Feeling Great declared index 的p543为作者介绍、p544为Praise，`structure.index`及其页界不能当唯一真值。4168原始块和原页已核，但因合法同文子项，自动产物唯一性证明只用其他三例。
- **修补建议（待用户架构批准）**：采用页内索引语境＋条目级边界的窄判据。hybrid `filter_contd` 与 `pending_contd_pairs` 写回均复核，未提交模型pair不能绕过；VLM `_rule_contd` 与BCA写守卫共用判据。既有声明只报候选，页图复核后才清除。必须覆盖 `(continued)`、索引子项、普通正文页码／年份和角色错位反例；分别验收EPUB／MD／TeX，不以EPUB独立段替代MD／TeX段界。不得按 `structure.index`、大写首字母或句末标点批量清除。设计草稿与矩阵见 `DESIGN-DRAFT.md`、`design-matrix.json`。
- **设计复核**：初审 **Changes needed（0 Critical／1 Important／3 Minor）**，hybrid写回缺同判据复核已补；fix1 **Approved（0 Critical／Important，1 Minor）**。初审三项Minor已关闭，剩余枚举Minor拆为 `on_context_absent=existing_flow` 与 `on_relation_uncertain=review_no_write`，`verify_design.py` 全部通过（`design-contract-final.log`）。**只批准设计草稿，不是用户选型或生产实现。**
- **证据与验证**：亲读9张代表原页（共渲染11张），含p538合法thoughts子项（`nested-index-control.json`）。三例产物见 `product-read.{json,md}`；确定性 `vlm-rule-probe.json` 与真实文本 `current-rule-probe.json` 分开，不混作完整Stage2重跑。两书Popo／structure／PDF输入hash未变，未改书／bindings／生产代码，未调用OCR／模型／密钥。`verify_index_product.py` 与 `finalize_triage.py` 已运行；初次JSON键类型和产物定位假设已修正，未把定位器失败当产品缺陷。后续 `verify_replay.py` 复跑确认 `chain_between_types` 以 `" / "` 连接成字符串计数键，内部group_key的tuple仅作分组；268条候选、2个跨书形态组不变，summary与candidates逐字节一致，输入及脚本hash不变，见 `replay-verification.json`。这是现有序列化修复的只读复验，不是新生产修复。未重跑全量测试，病例160的578／1164为历史日志，不是本轮全绿。
- **独立复核与补证**：`agent-44`（task `agent-wrulun8l`）scoped **Approved（0 Critical／Important，3 Minor）**。FG region本已有 `page_review`，另补 `observed_page_roles` 使p543作者页／p544 Praise可机读；所有region补 `chain_note`，明确 `contd_chain` 零命中不等于无缺陷；三例MD／TeX补接行布尔值。M1–M3 closed，`finalize_triage.py` 的RED→GREEN见 `finalize-red.log`／`finalize.log`。
- **状态**：**跨书共性缺陷已确认，独立证据复核通过，通用修复与新版式判据架构批准仍未完成。** 证据 `_regress/agent-runs/bca-footnote-next-001/contd-shape-triage-001/`。不是连续性本轮闭环候选或收敛；共享注第二本、影印跨书证据与其余连续性仍开放，ADR Proposed与总Goal不变，未commit/push。


## 病例 168｜跨页注文续接——把续文并回源注，不把合法续注当正文断链（2026-11-08）

- **现象**：defend 的 `page_footnote` 213/336/474/485 分别指向下一页 text 214/337/475/486。原页证实都是同一章末注续页，但旧产物源注截断，续文出现在正文末尾；`contd_chain` 同时把四条合法续注报为正文 blocked。其他15条中间正文目标跳跃仍被现有独立正文守卫拒绝，不属于此根因。
- **通用窄修（文件：函数）**：`stage3_epub.py::_footnote_contd_continuations` 只接受相邻下一页 text＋`merge_rules`＋非新编号注，page/id合法且目标存在；`page_fn_map` 用 `_dehyphen_join` 将续文并回源注，目标不再重复入正文。deferred binding 在代码上明确排除。`bca/scan_tools.py` 复用同一判据，新增 `note_continuation`，仍须keep证据，非自动放行。实际并入记录 `跨页注文续接并入: N 处`。Popo／structure／bindings不变，未实施病例167的索引判据。
- **独立复核与M3边界**：原 `agent-44`（task `agent-qr8sks2p`）**Approved（0 Critical／Important，3 Minor）**。M1补可见计数，M2补 `failure-fix2.json`／`failure-register.json` 并澄清最终成功日志。M3先证实“源注未完＋下一页大写开头新正文”会误吞正文、误降note_continuation，再在共享helper对lstrip后首字符大写作保守拒绝，保留正文／blocked。此规则只表示歧义不动作，**不表示大写必为正文**；可能误拒合法续注，须页图另证，不清contd或bindings。
- **TDD**：`red-render.log` 两个正例失败，`green-render.log` 通过；`red-scan.log` 由blocked改note_continuation，`green-scan.log` 通过。M1见 `log-count-{red,green}.log`，M3见 `uppercase-{render,scan}-{red,green}.log`，渲染12项、扫描反例均通过。完整注、独立编号注不消费；当时相关 **806项** OK，deferred binding的专属三格式补证见后述。
- **真书与门禁**：dry-run→源／产物快照→真实三格式，四组源注完整且目标不再混入正文。首轮缺图基线421，按病例165原路径和SHA256重放7张页图后为414；四组 `contd + keep + target_block_id` 接受后为410，removed恰为四条note_continuation、added=0，整书accepted=false。QC exit0、nav不变、链接pass、派生回滚恢复六文件且bindings保留。
- **复验举证口径**：`apply/result.json` 的410包含keep证据，接受例外不写入书籍，因此复验raw before仍为414。第一次复验错误地预期无证据410→410而失败，六文件已回滚并记录 `recheck/diagnosis.json`，不冒充产品回退。`recheck-fix1/` 保留无证据414和同证据410，两版均提交同一组keep后为 **410→410、removed=added=0**；四条续注仍完整、日志计数4，派生回滚通过。
- **内容账**：首轮raw real_loss=4对应四条续注由正文段尾迁移到源注，`content_preserved=false` 保留原判；字符层仅差一个连字符，未解释文字损失为0，未改比较器凑绿。第二轮以首轮产物为基线，`real_loss=0`、content_preserved=true、chars 601147不变；两种口径不得混写。
- **终审与容器证据**：`agent-44`（task `agent-s6xl369b`）核销复核 **Approved（0 Critical／Important／Minor）**，M1–M3 closed，通用keep分支未自动放行。其“包内payload全同”的非阻塞推断经直接比对后修正：OPF仅生成时间／UID、NCX仅同UID变化，其余26个成员payload逐字节相同，ZIP时间戳变化；不能称六文件hash全同，也不能把容器hash变化当正文回退。十一项逐项退出码与独立日志见 `regression-final/mandatory/results.json`，自定义输出脚本65／74／7／11项通过已核实。原始复核意见与补证结论分别保存，`final-review.json` 由 `finalize_case168.py` 实算断言生成。
- **恢复后的复核确认**：`agent-44`（task `agent-a40iilxv`）再次只读确认 **Approved（0 Critical／Important／Minor）**，M1–M3 closed，默认keep仍需目标id与页图，deferred binding未被收集路径消费。真书证据仍为无证据414／同证据410→410、四条续注、`real_loss=0`、字符601147不变、回滚通过、整书未接受；当前相关 **807项** OK。复核确认未改生产代码或书籍、未重跑apply／全量测试，见 `independent-review-confirmation.md` 与 `review-confirmation.json`。前台结果已原样保存，provider暂停后的任务output.log不可取得，未伪造输出路径。
- **deferred binding跨页补证**：新增 `test_deferred_note_contd_does_not_collect_continuation`，用真实 `_prepare_footnote_bindings → _render_popo_body → MD／TeX` 验证：同夹具不排除deferred时会被收集，绑定后source注文不并入target，noteref／注文各一次，目标文字三格式各一次。它是对既有排除行为的**表征测试**，没有旧代码RED、没有生产代码修复，不声称普通正文段界或第二本真书正例已解决。模块53项、相关807项、强制十一项逐项通过；未重跑全BCA，1179项既有1 failure＋3 errors沿用同生产代码参考，不冒充本轮结果。未重跑真书绑定／apply。证据 `_regress/agent-runs/bca-footnote-next-001/deferred-contd-001/verification-summary.json`。
- **第二本真书正例定向分诊（挂账）**：另对izuno、saint、hanyu、minfa、liuqing、tiandi-xia、feeling_great七本暂存缓存使用生产helper只读分诊，不重复defend／baci／born／qinhan旧结果。helper候选0；minfa三条raw page_footnote contd均不满足相邻块约束且为正文形态，未据原页判类型，不纳入正例、不擅自改块。七本输入hash逐项不变，未改生产代码／bindings／产物，未调用OCR／模型，未重跑测试。零命中不证明无其他连续性缺陷，第二本同类正例仍缺，不继续无目标扫库。证据 `_regress/agent-runs/bca-footnote-next-001/note-contd-crossbook-001/final-summary.json`。
- **回归与状态**：强制十一项全过；全BCA **1179项**仍只有既有1 failure＋3 errors（page_offset KeyError、normalize NameError、tex目录缺失、hanyu p70表格未报），不称全仓全绿。**通用窄能力＋四个真实样例，不是跨书脚註或连续性本轮闭环候选**。baci/born/qinhan仅无此连接的反例，没有第二本同类正例。证据 `_regress/agent-runs/bca-footnote-next-001/contd-blocked-triage-001/`。未改用户书库、未commit/push。

## 病例 169｜后页区间去重失败——兜底补充区间遮蔽真实标题边界（2026-11-08）

- **现象**：defend 的 p264 源段以 `sev-` 结束，p265 以 `enteenth` 续接，原页证明是同一段讲座正文；实际 EPUB／MD／TeX 却分处章末与后页文件，形成真实截断。`back_matter` 将 Course Summary 放在265、Situating放在273、Index放在295（印刷页），而PDF书签及原页标题分别位于288、296、318（物理页），正文范围因此错误地止于264。`contd_chain` 只报告目标在正文范围外，无法单靠清 `contd` 修好。
- **根因链**：R4 已能按唯一实际标题得到288／296／318，但后续 `coverage=unassigned_nonempty` 的311–316与318–333补充区间仍参与截尾。Index前移后又按下一补充区间311截为 **318–310**，最终整组放弃对齐。不是缺标题、共享引用或单纯旧缓存未重放；`_complete_matter_coverage` 证明正确对齐后无未分配页，说明这些兜底区间与真实区间重复。
- **通用窄修（文件：函数）**：`stage2_common.py::_fix_matter_boundaries_by_titles` 在计划阶段仅对 `coverage=unassigned_nonempty` 且被另一个非兜底区间**完整覆盖**的兜底区间去重。部分覆盖、非兜底、非法输入仍整组不动作，计划未通过原校验不提交。去重只作用于区间元数据，不删除正文块；成功提交后增加 `removed_supplements=N` 与 `后页兜底区间去重: N 段（完整覆盖）` 可见日志。没有实施病例167的索引判据方案A，也没有重建树、Popo或bindings。
- **TDD与负例**：`r4-dedup-red.log` 先证含重复补充区间时不能对齐，`r4-dedup-green.log` 36项通过；`r4-visibility-red.log` 先缺 `removed_supplements`，`r4-visibility-green.log` 36项通过。部分覆盖、非兜底重复均保持原值；正例另用 `_complete_matter_coverage` 验证 `issues=[]`、`added_back=[]`。baci与born的真实 `back_matter` 和源hash均不变（`r4-cross-book-negative.json`）。
- **真书受控修复**：dry-run→源／产物双快照→`structure_set` 仅改 `back_matter`→真实三格式。最终 Course Summary=288–295、Situating=296–317、Index=318–333，正文范围264→287；902→903在EPUB／MD／TeX恢复为同一段。`toc_entries`、tree、Popo与bindings逐字段不变。QC exit0、nav顺序正确、EPUB valid、脚注链接pass、format前后均false（既有），派生副本逆序回滚恢复原六文件。
- **内容账**：raw `real_loss=4` 分别为两处跨页接段与两个重复“补充后页”标签，`content_preserved=false` 保留原判；`unexplained_real_loss=0`。非空白差为2个连字符＋2套标签文字（−10），归一总字符差601147→601129（−18），其中8为段落重组空白；空白按比较器 `squash_fold` 压白口径计算，不伪造直接空白计数，after_minus_before为空。
- **门禁变化与挂账**：未决410→397，移除28项（1 blocked＋27 paragraph_continuation），新增15项（10 unsupported＋5 blocked），净减13项。新增15项均保存 `pending_page_review_not_auto_clear`，其中6个guard_empty，不因它们出现而继续造规则，也不将其统称为修复或回退；整书accepted=false，后续须逐页分诊。
- **失败与回滚**：初次tuple/list预期比较错误未写书；第二次字符断言未计兜底标签文字，已回滚；第三次把验收工件误写成 `output/defend/evidence`，已回滚；第四次使用正确的 `defend/evidence/exam-minimal.json` 后完成。所有失败记录保留，未伪造原始exam报告。
- **独立复核**：`agent-44`（task `agent-5wgpw8a4`）**Approved（0 Critical／Important，2 Minor）**：确认去重不吞正文、三格式恢复与raw real_loss归因成立，新增15项不应立即再改生产规则。M1为去重计数与可见日志、M2为空白差与 `related.ran`，已分别用RED→GREEN和真实 `assertLogs`／比较器同口径数据补证；核销复核（task `agent-hja3ge8w`）**Approved（0 Critical／Important／Minor）**，M1–M2 closed，详见 `independent-review-followup.{md,json}` 与 `final-review.json`。
- **回归与状态**：相关 **843项** OK，强制十一项逐项exit0；全BCA **1179项**仍只有既有1 failure＋3 errors，不称全仓全绿。**仅为通用窄修复＋defend真实样例，不是连续性／脚注／影印整类闭环**。证据 `_regress/agent-runs/bca-footnote-next-001/contd-next-triage-001/`。未改用户书库、未commit/push，ADR-0001仍Proposed，总Goal继续。


## 病例 170｜同页段落回捞——旧圆括号不平衡越过完整源块（2026-11-08）

- **现象**：病例169新增的15项defend候选经15个源页及947目标页p281逐页核读，均是源段已结束而目标另起印刷段的误标，不是应合并的续段。首次只清字段时，931→933的EPUB仍把独立正文接成长段，证明`contd`消失不等于段界恢复；源书当场逆序回滚。
- **根因链**：930块的`(`没有对应`)`，累计`_has_unclosed_quote`长期为真。旧`_rule_merge_ok`在同页把后续完整块也当成引号／括号续文，即使最近源块931已经以句号结束且自身平衡，仍继续吞并932及后续独立段。实际快照比单纯扫描数字更能揭示这一问题。不能用“旧缓存”或“当前模型一定重犯”代替根因证明；现行`merge_rules`对15条旧pair均不允许，历史模型响应未取得。
- **通用窄修（文件：函数）**：`stage3_epub.py::_rule_merge_ok` 接收可选`p1_source`，仅当同页、累计文本存在未闭合`()`／`（）`、最近源块明确句末（排除延续标点）且自身引号／括号平衡时，拒绝更早不平衡继续吞并。`_render_popo_body`与`bca/scan_tools.py::_contd_paragraph_map`同步维护最近源块，flush／start／contd_join／rule_join／style边界一致。最近块自身断引、冒号等延续标点、旧引号桥接和跨页路径不变。合法跨块括注也可能被拆开但不删字，已明示这是少合并的保守代价，须页图复核，不声称严格无代价。
- **TDD与收窄**：`stale-quote-red.log`先证930六块被合成1段，修后为正确的4段；扫描由全归`p:930`改为对应4个owner，合法日文断引、当前块断括号、跨页续接均保留。初版把引号也纳入，born出现132处模型差分，缺少充分反例覆盖，遂用`quote-scope-red.log`钉住旧引号桥接后**收窄到圆括号**，不将这132处算作收益。M2合法跨块括注是补充表征，不伪称旧代码RED。最终相关850项OK，强制十一项逐项exit0；全BCA **1180项**仍只有既有1 failure＋3 errors，无新增失败。
- **真书处置**：最终dry-run→源／产物双快照→只清15个源块`contd`（906、914、917、919、922、925、929、931、934、936、941、944、947、953、956）→真实EPUB／MD／TeX，非目标块、structure、bindings不变。45个目标实例全部恢复独立段；同证据未决397→373、无证据401→377，移除6 unsupported＋9 blocked＋9 paragraph，added=0，accepted=false。QC exit0、EPUB valid、nav与7条绑定不变、链接pass、format前后均false（既有），派生回滚恢复六文件。`real_loss=0`、字符601129不变，是本切片对照，不改写病例169的raw real_loss=4。
- **影响与跨书证据**：最终defend有19项owner变化，其中8个rule_join→start；除15个contd源外的14项已逐项核原页及三格式，10个独立起始块分离、5组合法续接保留，见`impact/final-owner-page-review.{json,md}`。baci p137模型差分5处，但原始三格式本来就把682–686分为五段，派生重渲15个实例逐字节不变，只能算既有正确段界不回归；verify 52→52、QC exit1既有、real_loss=0、六文件回滚。born在最终圆括号规则下owner差分为0，不据此声称全书无问题。
- **挂账与取证纠错**：535→537、538→540另属旧引号回捞：实际EPUB证明清字段仍不能拆开独立中间段，故最终**不apply、两类pending均保留**，见`selection/deferred-curly-quote.json`，不得用元数据清理冒充正文修复。初版17条尝试及其估计数字均已回滚，最终15条才是交付切片。baci派生目录名`book`曾使21条嵌套注source_id失配，保留书名baci后消除，属取证环境问题而非产品回退；完整快照含三格式基线，派生回滚真实恢复六文件。
- **独立复核与状态**：`agent-44`原审 **Approved（0 Critical／Important，2 Minor）**，要求补非目标页证及明示合法跨块括注代价；补证后核销 **Approved（0 Critical／Important／Minor）**，M1／M2 closed，见`independent-review-followup.{md,json}`。**仅为圆括号窄能力＋defend真实样例，不是连续性／脚註／影印整类闭环**。病例167方案A未实施，ADR-0001仍Proposed；共享注第二本、影印跨书证据和后续≥2本新书无需手工兜底仍缺，总Goal继续。证据 `_regress/agent-runs/bca-footnote-next-001/contd-after-r4-001/`。未调用新OCR／模型／密钥，未改GUI／用户书库，未commit/push。


### 病例170补证｜旧引号问题的首行几何边界（2026-11-08，只读，未实施）

- **证据**：defend的p106／107／154／155原生文本字符数均为0，Stage 1只有整块`type/page_idx/bbox/text`，没有首行坐标。改用原页栅格只读测量，535首行左缘差为+0.0094，独立536为+0.0395；538为+0.0037，独立539为+0.0335；合法跨页续段389为0，独立390为+0.0302。说明首行几何可辅助区分535／538与合法续段，但不能直接生成通用合并阈值。
- **边界**：born p28的原生文本可定位多个首行；两个`No.`仍有两处候选，明确保留歧义而不猜坐标。现有`_rule_merge_ok(p1_source)`没有首行信息，实验栅格阈值160不是生产参数，长引文、多栏、列表、斜扫、缩写与错页反例尚未取得。 born的132处历史引号差分不算正例或收益。
- **状态**：**只形成“带来源与置信度的版式证据层”候选方向，未改生产代码或书籍，535／538继续pending，未apply。** 若要实现，须保证缺文本层、锚点歧义、多栏、旋转、低置信度均不动作，并补合法长引文、列表、多栏、斜扫、缩写句末与异型书回归；不能用一次像素测量代替这些证据。与病例167索引方案A无关，ADR-0001仍Proposed，三类整体仍未闭环。证据 `_regress/agent-runs/bca-footnote-next-001/contd-after-r4-001/quote-geometry-001/{REPORT.md,summary.json,raster-first-line-probe.json,first-line-probe.json}`。


### 病例170再补证｜合法续引与竖排几何边界（2026-11-08，只读，未实施）

- **合法续引**：伊豆p213的2285「あたしなんか、書きにくいことは、なんにもな」未完结，p214的2286「いけど…こまるでしょうね。」续接，`_rule_merge_ok(..., p1_source=source)`实际为True。它不是最近块完整后的误并反例，不能把合法续引当成应拆段。
- **版式约束**：p213／214均为竖排多栏且原生文本为0，横向投影的x坐标不具备通用首行语义。后续版式证据层若实现，必须先确定方向、栏区和阅读顺序；缺这些证据只能pending，不能自动处置。
- **状态**：生产代码与书籍未改，未调用OCR／模型，未重跑测试。尚无“合法长引文且最近块完整且平衡”的专项反例，535／538继续pending，病例167方案A未实施，ADR-0001仍Proposed，三类整体未闭环。证据 `_regress/agent-runs/bca-footnote-next-001/contd-after-r4-001/quote-geometry-001/orientation-evidence.json`。


### 病例170补证｜完整句合法引文反例未找到与形态错位（2026-11-08，只读）

- **反例筛选**：要求源块句末、局部引号平衡、跨页且源目标不同文本。Feeling Great无同形命中；born的机械候选需原页裁决，156不是合法反例数，未再扩书凑证据。
- **p8／9原生对照**：born 45含2个开引号、1个闭引号，后一段引语在原生PDF中以`with us.”`闭合，OCR却写成ASCII `"`。这是引号形态错位，不是合法未闭合续引，最近块自身并不平衡，不能用于支持或否定首行阈值。
- **状态**：尚无“最近块完整且自身平衡的合法长引文”反例；伊豆2285续引则未完结且竖排，已另记。生产代码和书籍未改，535／538继续pending，未调用OCR／模型，未重跑测试，总Goal继续。证据 `_regress/agent-runs/bca-footnote-next-001/contd-after-r4-001/quote-geometry-001/quote-negative-triage.json`。

### 研发交接记录（2026-11-10，仅文档）

开发端处理熟书的记录和 DSH 指定动作的实验，尚缺对应的陌生书自主修复与成本对照。已在[研发闭环 §8](docs/BCA-研发闭环.md#陌生书试跑与断点恢复)留下试验步骤、预算边界、独立抽查与中途接手字段，并更新根 [HANDOFF](HANDOFF.md)。首次讨论仅从项目配置核实凭据存在和模型选择，未调用 DeepSeek、未跑测试或真书回归。

**同日断点核查。** 对照旧 Agent 的 progress 尾记录、170 最终裁决和最后引号反例取证；现行 defend 暂存文件仍含两条未处置关系，born 原始证据五个哈希吻合。当前工作树实跑 `tests.test_stage3_merge.StaleQuoteGuardTest` 6 项 OK，44 个变更或未跟踪 Python 文件语法解析通过。保留未提交的 67 个 tracked／14 个 untracked 文件，恢复入口、快照和用户的 DeepSeek／Codex 用量授权已补入根交接。未调用书籍模型、未跑全量测试或真书回归，病例 167／170 的状态未改变。

## 病例 171｜陌生书隔离试跑——nav合法与诊断零告警漏掉部章语义（2026-11-10，试跑结束，未通过整书验收）

- **接手与隔离**：主工作区main保留，81个继承文件逐一与11-10交接manifest同hash，另存独立字节备份；本轮实验在 `_regress/agent-runs/sol-unfamiliar-20261110-001/`。首书《Call Me by Your Name》／MinerU缓存→Hybrid，留出《朱镕基传》有印刷目录与PDF书签；两书曾建档和只读回归，未查到书特定规则调试证据，不称从未转换过。用户在自动审批拒绝后明确授权两书原文片段、结构与选读页图发DeepSeek，密钥值未记入证据；用户库只读。
- **本轮首书实跑**：Stage2/3 12.8s／31次请求／17,493 token；鉴权另1次11 token。真实stdio列30工具，原图超总线后二值化收到image content；模型接线42.197s／6工具／2图。受测BCA用npm DSH rc2＋SDK、仅30个BCA工具、无native fs/exec/web/skill/subagent或仓库AGENTS注入；新session完整执行554.68s／116工具／14个image content，usage=7,106,049 token（含6,898,432缓存读，不是全部新输入）。草稿、成品、hash、快照与审计均封存。`evidence/repair/`保留prompt、逐事件、真实结果及模型自身报告；报告内容不是独立验收结论。
- **现象与验收**：原页先留10单元，主Agent匿名读实际EPUB/nav/章首/作者照片，先存评分再揭盲。初读草稿4pass/2partial/4fail，BCA6/4/0；后续独立只读对账发现PART2仍在前章尾部，C2从初读pass改判partial，初始评分不篡改，扩展为5/5/0。样本中前两部nav恢复、伪OCR句移除、Tristia独立段恢复；仍有书名包装章空化、PART I/2留在上一文件、PART3/4错误子层级、短行粘连。原B3锚词误抄已回原图勘误，不更换页码或样本。QC两版exit0，终版missing_real=2黄灯；`diagnose=0`与链接合法不能证明结构正确。首书不交付为验收合格成品。
- **根因链与归属**：BCA只提升部名，未对部序标签与部名作为一个语义单元逐项对账；旧书名标题仍参与正文切章。工具能完成写入，缺口先归BCA工作流，暂不新增生产规则。实验prompt新增“独立源部章清单↔实际nav/章首/边界”核对；新fresh-context只读会话44工具／2图／289.014s检出上述遗漏，首书manifest文件逐一未变（`readonly-review-hash-check.json`）。这是工作流候选证据，未接生产默认流程。留出书草稿已21.5s实跑、19/19锚定、QC exit0／p30一条黄灯，另留7单元，BCA冷启动复验进行中；不能写成留出验证通过。
- **删除与守恒独立核对**：14个移除块=12印刷页码＋2空白页OCR占位，主Agent逐页顶数字及p78/p222原页亲核；留存块无content字段改写。p62/p215/p264三块经原页证实非脚注。独立比较首尝试参数错误已保留，按max_samples重算raw `real_loss=17`、`content_preserved=false`，不归零。p205–207合法多段长引文仍被`stage3_epub.py::_rule_merge_ok`未闭合引号回捞并段；BCA版段落进一步跨页接入，不当作纯标点微差或已修复。源1463自身未闭合，不填补病例170“最近块完整且平衡”反例缺口；只取证、不实施新引号规则。
- **宿主与工具边界**：`verify`真实调用但因缺exam前报告失败，未成功执行，未伪造report；单书沙盒无法运行exam的边界单列，未作为本轮第二个改造目标。普通沙盒内MCP子进程无响应已中止，获子进程执行权限后成功；不是模型能力失败。DSH API请求总数含隐藏重试不可得，记录完成的模型steps及原样usage；费用估算依据官方价格页，实际账单／订阅余额未知。
- **第一阶段证据**：上文“留出进行中”是首书结束时的阶段停点，已由本条收尾替代，不作当前状态。首书盲读与只读复核见 `acceptance/blind-review/grades-before-unseal.json`、`acceptance/expanded-review.json`、`evidence/structure-review/answer.md`。
- **留出与收尾（本轮亲验）**：《朱镕基传》BCA762.535s／128工具／12图，预留7单元匿名草稿3pass/4partial/0fail、BCA5/2/0；“流通现金”“更多的事情”恢复h3/nav，3条普通编号脚注已由主Agent看p9/p10/p13、实际EPUB引用目标及MD/TeX，不是共享注第二本。独立只读42工具／0图／342.729s（原生PDF文本/实际EPUB，主Agent另看源图），仍判不通过：两处英文部题留前章尾、封底混末章、图注待核；主Agent补DOM及图后确认p3图注缺失（病例172）。结语列表、p67/68段界也未修。两次只读均未改变final manifest文件。raw real_loss首书17／留出2、content_preserved均false；留出字符多重集仅少※，不证明段序正确。4次QC均exit0，成品missing_real=2/1黄灯；verify未成功，不编造report，不写全绿。
- **最终级别与资源**：**两本样例部分改善＋跨书结构对账工作流候选，未接生产默认流程，不是闭环或收敛**。普通API77次成功，DSH可见188完成步骤，隐藏请求未知；累计报告33,507,337 token，32,554,752缓存读，usage估算USD0.353484，实际账单/订阅余额未知。完整报告 `_regress/agent-runs/sol-unfamiliar-20261110-001/REPORT.md`；下一切片 `NEXT.md`；唯一当前恢复点根HANDOFF。无生产代码／GUI改动，未跑强制链/全量，不引用历史全绿；用户库未写，未commit/push，167／170与ADR状态不变。

## 病例 172｜朱镕基传 / EPUB前页——已映射image_footnote未输出（2026-11-10，原始分诊，修补续见175）

- **现象**：陌生书预留I1原页p3有握手照片下题注，草稿和BCA成品均只有照片，未见题注；格式覆盖missing_blocks_total=0，BCA对账却把彩插判通过。新fresh-context只读复核定位4条image_footnote未命中，保守挂存疑，主Agent补看原图、实际EPUB DOM/alt与内嵌照片后确认p3缺失。
- **根因定位（只读）**：Stage1 p3图的`image_footnote[0]`与Popo7（source_id `朱镕基传（龙安志）:9.fn0`、image=6）已有完整原文，不是OCR漏识别或映射缺失。`stage3_epub.py::build_epub`前页走`_render_pages_html`/`_render_pages_html_bound`和`_render_block_to_html(image)`，image_caption有输出、嵌套image_footnote未展开；正文`_render_popo_body`的footnote_map没有覆盖该前页路径。格式覆盖检查也未抓到这类前页缺失，不能用工具绿灯覆盖实际丢注。
- **修补建议与边界**：另开窄渲染切片，复用既有父图身份、Stage1原字段与保序关系输出原图注文，不重写文字，不根据同页猜父图，不动正文已有映射。绑定/非绑定、前/后页、缺资产与普通正文均须正反例；按AGENTS完整验证后才交付。其它3条目前只有定位信号，须先逐页核图，不把4条全算已确认丢失。
- **证据与状态**：`acceptance/holdout/expanded-review.json`、`evidence/holdout-root-validation.json`、原页 `acceptance/holdout/p003.png`、匿名实际EPUB与照片 `acceptance/holdout/blind-review/A/`。**未修生产代码或书籍，未跑代码回归；本轮按一瓶颈先完成结构工作流试验，图注为后续挂账切片，不称类问题修复。** rootHANDOFF/NEXT已同步；无commit/push。


## 病例 173｜两书 / 同一标题的先导标签——归属契约缺口（2026-11-11，分诊完成，待批准实施）

- **现象**：Callme p13/77的PART I/2在默认书名章/前章尾；p179/221的PART3/4变成主标题后h3/nav子项。朱镕基传p22/103英文部题在前一章。主Agent亲看六个原PDF页与实际EPUB，三格式共享单元owner一致；不以子串命中的正文同文标题作身份真值。
- **根因链与纠正**：正文切章使用Popo顺序/层级，不从tree恢复标题组成关系。正文前导普通文本即时触发ensure_unit默认章；Callme body_range=p12–264，p9标题在范围外，故病例171“旧书名标题仍参与正文切章”的推断不成立。PART3/4数组顺序与源页几何相反，简单向前回看也会漏。工作流漏检依然存在，发现后还存在显式关系契约缺口，不能归结为纯模型能力问题。
- **真实隔离探针**：两书structure_rebuild(dry_run=true)均changed=false，内存tree置空所得单元逐项相同；单独晋升首标签仍5单元却分成两个章，其余五例各增1单元；epigraph不修归属。structure_set/tree和popo_update/猜测归属字段均真实拒绝，无书籍写入。此结论只针对已测操作，不冒充所有组合都不可修。
- **负例与边界**：亲看朱书p23真章/节（之间题字）、p22/103部题后题字；英文书p6全大写作者著作表、p9前页书名/作者。普通全大写正文未找到，不写成已覆盖。没有据两书词形/距离制定自动合组阈值，不改content、不删源块、不重排全页。
- **修补建议（未实施）**：[ADR-0002](docs/adr/0002-heading-attachments.md)方案A：在现有结构工具中声明同页相邻双块的先导关系，保留源块与主标题；统一三格式/owner解析，身份、hash、页图、toc/资产/绑定/contd等冲突均失败不动作。备选自动合组与拼改原文的代价已列。新结构语义按AGENTS待用户批准后才实现；不能登记为已修复。
- **证据与验证范围**：`_regress/agent-runs/sol-unit-ownership-20261111-001/{REPORT.md,inputs.json,evidence/*-probe.json,evidence/probe-summary.json,evidence/proposed-claims.json,source-pages/}`。81继承文件另存字节zip，旧final manifest逐项匹配、当前stage书籍探针前后hash不变。无生产/GUI/书籍修改，无模型/API/token/费用；未跑十一项、缓存管线或QC，现有EPUB来自11-10封存，不冒充新回归。文档链接/diff核对另存本run的document-review证据。两书不通过整书验收，167/170/172与ADR-0001不变，未commit/push。


## 病例 174｜显式先导标签归属能力（2026-11-11，窄能力本轮回归完成，类问题开放）

- 用户明确批准ADR-0002方案A。根heading_attachments.py统一关系校验，bca/structure_tools.py受控写入和证据封存/回退，popo_tools.py提供source_id/hash；stage3_epub.py共享单元与EPUB、stage3_export.py的MD/TeX消费，scan_tools.py owner与diagnose_tools.py pending同步。没有新增第31个工具。
- 实现初阶段新增tests/test_heading_attachments.py的15项实跑通过，9组相关文件与十一项强制链各exit0；证据_regress/agent-runs/sol-heading-attachments-20261111-001/evidence/test-results.json和逐文件日志。两本授权书缓存Stage2/3实跑11.3s/20.2s，覆盖无目录/有目录/PDF书签/中文四类；QC四次exit0但既有黄灯不清零。
- 开发脚本初次render_outputs漏dry_run=false，故当时只有预览，未生成成品；发现后保留render-r0-dry-run.json，显式重渲written=true，实际EPUB六处标签→标题→正文/题字顺序已核。内存单元正确不能代替成品证据，前述错误声明由此勘误。TeX前置段还会被chapter换页留前页，已改放显示参数内、TOC不含标签；当前只核TeX源码，MiKTeX提示未完成初始化，未编译PDF、不自行安装。
- 所有Popo原字节保持；无关系的两书/两种基线共享单元与接手时stage3_epub原字节代码逐项相同，未冒充重跑Stage2输出稳定。自主BCA复验、真实回滚与最终亲读仍待，完整当前动作只维护根HANDOFF。无书库写入，无commit/push；167/170/172与宿主ADR-0001不变。


### 病例174收尾｜两轮自主迁移、只读检查适配与实际产物（2026-11-11，本轮亲验）

- **实现状态**：ADR-0002方案A窄能力已实现，最终18项新增＋十一项强制链/相关组共918项、22文件各exit0（不是全仓全部测试）。结构写入失败（含replace后故障、审计部分写）恢复书籍原字节、新证据/临时件及旧审计日志；真实独立快照回滚与重渲也已验证。
- **模型反证与补修**：R1首书自主4组但额外改两块type/level/source_label；保留该轮，不算零改结果。R2任务约束要求所有Popo字段不改，实际hash证实两书4/2关系自主完成且原文件不动。四方审计曾误要求附属标签独立nav；树标题节点首id后会追加正文，现仅以有效源首id＋同页＋规范标题同源识别其标题义务；其他混合/未知不豁免。format_tools仍查标签文字、不要求其独立标题；真实删除标签的测试仍报missing_blocks。未用改原始来源字段来压绿。
- **本轮真书与产物**：两书缓存管线11.3s/20.2s覆盖四类输入，最终Stage3另真渲；QC仍missing_real=2/1黄灯。主Agent亲读实际EPUB nav/章首/六处标签和MD/TeX源片段；首书4章、中文2分部归位，其他nav深度/标题不变。按OPF spine核非目标段落/字序及所有图片hash相同，raw real_loss两书=[]；不把模型报告等同验收。18项新增含实际EPUB、MD/TeX、失效关系、审计投影、文本丢失、真实工具写入/回滚/故障。
- **独立复核与剩余**：两fresh-context只读55工具/9图、44工具/6图确认对应部/章，工作与封存manifest前后无变化；均不接受整本，封底/172图注/合法长引文/段界/列表及TeX覆盖24候选等仍开放。RO建议“标签类型统一”未执行：实际MD/TeX已证明标签不形成独立标题，保持来源字段即可。verify缺exam报告未成功，TeX未编译PDF；不是结构整类关闭。
- **证据与安全**：run=`_regress/agent-runs/sol-heading-attachments-20261111-001/`，REPORT、test-summary、r2-independent-audit、actual-export-read、conservation-and-rollback、final-integrity、usage-ledger完整分阶段。备份83含82继承＋本轮新计划1，六session均结束；普通API76成功、SDK可见193完成步，报告token 18,043,610含缓存17,102,461，实际账单/隐藏请求/订阅余额未知。GUIdev已重新编译，BC_FORCE_DEV_PIPELINE=1强制源码；BCA未声称接入GUI默认流程。用户库未写，两源PDF末次hash相同，未commit/push。根HANDOFF和长期文档已同步；下一切片172，167/170和ADR-0001不变。


## 病例 175｜EPUB按页渲染输出图片注文（2026-11-11，续172）

- **现象与根因**：亲读《朱镕基传》p3/5/6/7 原页和封存 EPUB，确认四条已识别注文均遗漏。Stage 1 原列表和 Popo 父图身份完整，按页渲染调用的 `stage3_epub.py::_render_block_to_html` 图片分支只消费 `image_caption`。
- **修补**：同一分支输出该图自身的非空 `image_footnote` 字符串，保留数组顺序、HTML转义与既有语言格式化，照片和 caption 后各自独立成段。缺资产时保留可读注文。新增四项测试覆盖绑定、无绑定、页范围、缺图与非法数据，修前RED、修后GREEN。十五测试文件466项含十一项强制链均通过。
- **成品回归**：受控重渲的朱书四条注文各出现一次、紧跟父图。移除四段后目标页DOM一致，其余XHTML及两书Popo和图片字节一致。两本从Stage 1缓存独立重跑生成三格式并亲读实际nav、章首、注文，四次QC均exit 0。英文首跑暂存名被截断，恢复全名后完成。独立草稿仍见英文两单元与中文列表误入nav，整书验收开放。
- **状态与证据**：已完成窄渲染修补和一书正例。`format_check`覆盖漏检、朱书p6独立说明排序待分诊；下一步见根HANDOFF。证据 `_regress/agent-runs/sol-front-image-notes-20261111-001/REPORT.md`。现有工作树原字节已备份，用户书库只读，同仓库GUI dev已用当前源码重启，未commit/push。


### 病例175盘点补证（2026-11-11，只读）

用当前注册工具 `check_format_consistency`（旧记录简称format_check）对R2缺注版和175受控恢复版实际调用，指定formats=[epub]。旧版四条image_footnote在XHTML缺失，新版均存在，工具却均报missing_blocks_total=0、consistent=true。源码 `bca/format_tools.py::_coverage_blocks` 的BLOCK_TYPES不含image_footnote，已复现类型覆盖盲区。两份副本各36文件前后SHA一致，旧封存与R2 manifest吻合。下一切片窄修检查器，随后回到完整BCA回归。证据 `_regress/agent-runs/astra-review-20261111-001/acceptance-summary.json`。本次未改生产代码，未跑生产测试或真书渲染。

## 病例 176｜单书自验受开发报告前置条件阻断（2026-11-11，历史分诊；实现接续见病例178）

- **现象**。Sol两轮模型试跑均未完成verify。本次在两份现有朱书成品上真实调用，均因缺report_before.json返回ok=false。
- **根因链**。`bca/diagnose_tools.py::_verify` 先要求两份exam.run_all报告，再执行比较及quality_gate。单书沙盒没有相应报告生成入口，导致已有质量门也未运行。
- **接续**。先核现有只读工具能否组成真实产品自验流程，保持未执行/失败/通过状态可见；需要扩展verify契约时按重大语义工作流提案，保留旧比较器兼容。完成后从普通管线草稿重跑两书BCA，记录外层接手次数。执行步骤见 `docs/plans/2026-11-11-bca-acceptance-next.md`。
- **证据与状态**。本次原始返回在上述acceptance-summary与before_missing_notes／after_restored_notes.json，两副本哈希保持。属于已复现的产品可达性缺口，未实现修补。只读盘点、文档和实验探针更新，不重跑全量测试、模型或真书；独立读回证据范围在REPORT中列明。

> 后续状态：本段保留Astra当时只读分诊。用户已批准最小只读扩展，实际实现与验证见病例178。

## 病例177｜图片／表格注文文本覆盖漏检（2026-11-11）

- Astra盘点已复现旧缺注EPUB和恢复版均被 `check_format_consistency` 判文字齐全。本轮在新副本复核，`bca/format_tools.py::BLOCK_TYPES` 缺少已映射的 `image_footnote`／`table_footnote`。
- 两类型纳入 `_coverage_blocks` 原有文本比对，缺失结果增加 `source_id`。保留短文本阈值、明确跳过页和原格式归一，父块列表不另生成重复义务。四项新增场景覆盖三格式缺失、来源定位、存在／重复父表示、跳过页、短注和只读哈希；修前失败、修后通过。
- 两份真实朱书副本各36文件哈希相同，旧EPUB精确报p3/5/6/7四条，新版四条解除，MD无这四项、TeX既有24候选保留。受控差分记录 `evidence/coverage-summary.json`。两书新缓存管线生成三格式并QC exit0、validate有效，实际目录仍见英文部章合并和中文列表，整书未通过。
- 领域门切片完成后合跑16文件687项含十一项强制链均exit0。证据统一在 `_regress/agent-runs/sol-acceptance-loop-20261111-001/`。当前为通用检查窄修和一书真实漏报对照，图表归属仍须源页／成品检查。


## 病例178｜无exam新书无法调用领域质量门（2026-11-11）

- `_verify` 先读取开发exam报告，报告缺失时领域门未执行。已有 `diagnose` 只返回prop检查与摘要，单书MCP上下文无法直接获得完整领域门未决。
- 用户明确批准最小只读扩展，实施契约见 `docs/plans/2026-11-11-book-self-check.md`。`bca/diagnose_tools.py::_diagnose` 可通过 `include_quality_gate=true` 复用 `_evidence_index` 和 `_quality_gate`，可选 `domain_evidence` 受原逐块／页码／动作／哈希校验。默认诊断兼容，verify沿用exam比较。
- 五项新增场景先RED后GREEN，覆盖默认兼容、无报告的真实pending、证据通过／错页pending／错hash拒绝、非法参数和检查异常。本轮诊断文件209项与最终16文件687项通过。四份真实副本调用领域门后全部文件SHA相同。恢复／旧朱书均3条段界pending，新英文草稿34未决、新朱书草稿7未决，逐项结果见 `evidence/self-check-summary.json`。
- 工具可执行并给出实际未决。普通草稿全程BCA与独立读回继续，暂不据此接受整本。新宿主候选独立记录，生产宿主ADR状态仍Proposed。当前恢复点见根HANDOFF。


## 病例179｜DSH npm0.2.2-rc.1宿主复验（2026-11-11，候选能力实证，采用待决）

- PyPI注册信息确认SDK/runtime最新仍0.2.1rc2，官方npm已有0.2.2-rc.1且需Node≥24.9。本轮独立安装候选，用已装Node24.22.1与旧SDK实跑首个模型回合成功；发行物及Node哈希保存，正式依赖未改。
- 旧隔离profile在新版暴露提问／展示／定时工具，预检终止在书籍任务之前。补充实际插件禁用后，仅BCA工具提供；6次工具调用、1张真实p179页图，主Agent也亲读，领域门实际执行，书籍文件哈希不变。
- 出版社元数据临时写入→三格式真渲→五文件真回滚成功，另发现新增封面缓存未在显式快照中。R1先准备并声明封面缓存，六文件回滚后整目录SHA恢复。真实越界snapshot被BCA Guard以path_out_of_bounds拒绝。
- 完成会话恢复、活动回合close与中断会话恢复均成功。SDK没有cancel/abort，close后预览保留；额外无模型进程树检查，根退出码0、两个Python子进程均退出。网络／凭据边界、用户级取消和产品接入仍开放，ADR-0001继续Proposed。
- 证据 `_regress/agent-runs/sol-acceptance-loop-20261111-001/evidence/dsh-candidate-*.json`，失败预检和封面差分均保留。受控探针初稿误取不存在的author字段，在启动模型前退出，改用真实publisher字段后执行，原日志留存。


## 病例180｜TeX覆盖检查把转义百分号与货币符号改坏（2026-11-11）

- 朱书TeX原有24条missing候选全部在前40字含 `%` 或 `&`。亲核实际TeX与 `_clean_tex` 流程，字体符号的临时chr1/2/3复用了 `\$`／`\%`／`\&` 的转义标记，造成 `$→~`、`%→^`、`&→空`。
- `bca/format_tools.py::_tex_to_text` 分开两组临时标记。进程内冻结书对照先证明24→0、文件不变，新增4项测试修前3失败，修后格式文件46项通过。真实缺段仍报missing，真实注释仍去掉。
- 修后对缺注／恢复副本和两书模型成品重新只读核对，朱书24候选解除；图注旧缺版仍精确报四条，恢复版解除，Popo与产物不变。此前原始报告保留 `evidence/verification-pre-tex/`。两书另从Stage1缓存独立重跑均exit0，成品读取与最新强制链证据在当前run。
- 该修补验证检查器文字抽取，未编译TeX。两书整书验收仍开放；通用自验工作流另明确compare显式起始baseline，防止默认最近归档遗漏本轮前段变化。根HANDOFF维护后续切片。


## 病例181｜前后页显式恢复的footer文字仍被EPUB忽略（2026-11-11）

- 英文书p9原页及Stage1有出版者与城市两行，类型footer。开发端在独立副本通过正式 `popo_insert` 恢复，MD／TeX存在，EPUB仍缺；原成品SHA保持。`_prefer_popo_page_content` 只覆盖原text／paragraph／title，原footer被跳过。
- `stage3_epub.py::_prefer_popo_page_content` 采用已恢复的Popo text，须source_label=footer、同页唯一源／Popo位置、bbox完全对齐及原文相同。未恢复、错页、错位置、原文不符、源或Popo重复表示均不动作，普通正文范围继续用原路径。
- 新增5项场景含前／后页、各种不匹配与同文异位置。最初正例RED，修后该文件17项通过；最终17文件708项含十一项强制链均exit0。实际控制重渲只在front_03.xhtml增加两段，出版社／城市各一次，移除两段后DOM一致，其他XHTML、Popo和图片SHA相同。
- 两书另从Stage1缓存独立跑正常管线并QC，exit0、EPUB validate有效，nav／章首与三格式证据在 `pipeline-imprint-product-results.json` 和 `evidence/imprint-regression/`。普通管线仍依赖明确的来源恢复，不据此声称自动修复所有页脚遗漏。
- 证据 `_regress/agent-runs/sol-acceptance-loop-20261111-001/{REPORT.md,evidence/imprint-probe.json,evidence/imprint-render-verified.json}`。新版DSH从同一普通草稿整书实验继续，观察其能否在通用工作流中自主发现／恢复。整书与类问题仍开放，未commit/push。


## 病例182｜DSH开发端MVP可恢复入口（2026-11-11，获批在制）

- 原实验宿主依赖_regress手拼环境，不是可复用开发入口。用户明确批准 `docs/plans/2026-11-11-dsh-dev-mvp.md` 的实现范围。
- 新 `bca_runtime` 复用既有30工具和已验证MCP适配器，加入原始副本／PDF身份、排他锁、工具面预检前无写许可、停止请求与原session恢复、分项自验／冻结。宿主证据与DSH home在单书Guard根之外，未知／越界不动作。
- 当前18项新离线测试通过：基线／授权／路径篡改拒绝、并发锁、预检失败无写许可、停止保留中间态并同session恢复、只读改动报失败和密钥／图片数据去除。此处是模拟宿主验证；新模块真实MCP／模型／停止恢复、强制链与真书回归尚待执行，旧候选实证不能替代。
- 用户书库只读，旧dirty91项保留；无commit/push。当前证据与下一步维护根HANDOFF及本run的REPORT。

### 病例182正式入口补证（2026-11-11，本轮亲验）

两书通过新 `python -m bca_runtime` 从同一普通草稿副本完成run/readout，原baseline和PDF保持；英文真实停止发生在22工具/4图后，四个本轮进程均退出，状态interrupted。resume沿同一session完成117工具/11图，SDK根exit0；所有中断／关闭记录保留。独立英文readonly完成且书籍SHA不变、不接受整书；朱书新只读运行中。MVP阶段20文件790项含十一项强制链通过，正文扩展后再验22文件844项通过。起初本地传输测试在默认工具权限下等待，清理仅本测试进程；增加45秒超时后，同源码在真实宿主权限下2.42秒通过；未归因为生产挂死。schema迁移发现list[dict]无明确列表类型，RED两项，补array/open-object后54项边界通过。密钥过滤、SDK根退出检查及两相同usage在不同step不合并均有测试。

## 病例183｜EPUB定位元数据被误判正文重复（2026-11-11，已批准只读能力落地）

- 多轮Agent把head/title和正文标题混算。正式MVP再次声称英文四章有h1＋标签＋h2；开发端亲读实际body只有标签p＋唯一h2。靠通用提示仍复发，现有工具无法直接枚举正文／实际图片引用。
- 用户明确批准 `docs/plans/2026-11-11-epub-body-read.md`。`bca/epub_body_read.py::read_body` 与 `epub_read_tools::epub_inspect` 新mode=read，按精确XHTML分页输出DOM块及图片引用SHA，head_title单列；保持30工具及旧模式／比较器语义。父子段落不双计，4000字片段保留原段身份并可续读，16000字预算／成员与资产解压上限／越界与重名拒绝，外链不访问。DOM不冒充CSS或像素验证。
- 11项新场景RED→GREEN，含真实body重复反例、同名head唯一body、命名空间/SVG标题、嵌套段落顺序、长段尾部、图引用、非法参数、超限和只读SHA；契约旧enum测试同步。最终22文件844项含强制链及实际MCP全exit0。
- 实际英文MVP、朱书MVP和旧R2三份冻结书完整分页读回，70个XHTML/146个窗口/17个图引用；返回的文件／图片SHA均逐项对ZIP原字节验证、全文件保持。英文四章body各唯一标题，旧朱书封底确有双标题，保留真重复。新模型复核和两书缓存管线继续，未以能力落地关闭重复判读／自主验收整类。
- 证据为本run的 `body-read-real-summary.json`、`body-read-*.json`、`body-read-validation/` 及根HANDOFF。未commit/push，用户书库只读。

### 病例183模型侧与管线补证（2026-11-11，本轮亲验）

英文独立只读同session续查27工具，实际14次mode=read，明确报告正文仅标签p＋唯一h2，纠正旧定位片段误报；未重写书籍。朱书新fresh只读也实际使用正文模式，改将level-4未入nav归为深度口径，其他内容问题保持。两书另从隔离Stage1缓存跑Stage2/3均exit0，QC/validate通过；nav逐条／22个朱书单元和两个英文普通草稿单元章首已读，英文普通草稿仍有结构缺陷。四条照片注文各一次且紧跟图，三格式在。证据 `pipeline-body-product-results.json` 与 `evidence/body-regression/`。来源补查前，未将两次模型报告升级为整书接受。

## 病例184｜预览输出误承继单书父目录写范围（2026-11-11）

- MVP工作副本与baseline位于book父目录中，迁移Guard只核out_dir在run_root，因父子嵌套可把预览写入work或baseline/inputs；开发侧检查复现授权缺口，现有试跑未发现基线变化。
- `bca_runtime/adapter/guard.py::Guard._authorized` 对run类输出先排除work、baseline、inputs；构造时拒绝run_root等于／位于work内，避免缺省预览也写书籍。正常独立预览目录和baseline只读输入仍允许，失败方向不动作。
- 新增两项测试含5拒绝子例，RED5失败→GREEN；实际MCP在三种受保护目标拒绝且目录清单不变。最终22文件848项含强制链、53项旧边界迁移及新增schema、实际MCP全exit0。证据 `mvp-preview-boundary-{red,green}.log` 和 `mvp-preview-boundary-validation/`。
- 老正在运行的来源写session在收紧前已加载旧Guard，未以文件修改冒充其热更新；新来源只读复核才用新Guard。此例为MVP路径守卫窄修，不声明OS网络／凭据隔离或产品发布验收。

## 病例185｜来源完整性聚焦工作流——空识别框与页域缺文（2026-11-11，两书增量亲验，类问题开放）

- 全书普通MVP与只读复核仍未稳定发现英文p9两行出版者和朱书p171推荐语；朱书原PDF无文字层，Stage1 idx1905/1906为空，但原图有可读文字。全书任意位置字符串命中又会掩盖英文书名页遗漏。
- 现有stage1.list已能返回空框与bbox，render_page可局部高dpi／二值读图；原字插回拒绝空源正确。开发端MVP新增显式source-coverage范围，逐原页／空框分诊并核目标XHTML，沿用现有插回或真实区域图片保留能力，不增领域写权限。范围与prompt写入状态，resume继承，非法含空值范围在模型启动前拒绝。
- 两书均从冻结MVP候选复制，保留真正原普通草稿baseline，不把增量冒称端到端新陌生书。英文BCA自主插回两个footer来源，EPUB书名页各一次；朱书自主裁出推荐语＋署名与底部出版信息，置back_matter，图文顺序正确。主Agent亲读两张实际裁图，逐项核EPUB引用和字节SHA、MD/TeX实际图片文件SHA，相对前MVP的real_loss两书均0。
- 三格式真渲、readout/QC/冻结均完成，原普通草稿raw17/2及门禁pending仍保留，原图文字不可检索。独立fresh只读复核在跑，未接受整书或关闭来源完整性整类；内部空框未穷尽，第三书留出缺口仍开放。
- 证据为 `evidence/mvp-source-readout-*.json`、`source-output-*-read.json`、`source-output-summary.json`、`mvp-source-stage/*/attempts/`。用户书库只读，未commit/push。

## 病例186｜开发端自验证据根与执行状态失真（2026-11-12）

- readout以book/evidence构造上下文，MCP以book构造，可能错取页图证据；verify缺省路径还可能误用当前目录文件。开发探针复现actor与readout不一致，非单书内容修复。
- `bca_runtime/readout.py::readout` 对齐book根、显式本书exam before/after路径；`classify_checks` 分开未执行／执行异常／已执行与实际verdict。缺真实exam只标not_executed，不作为新书独立否决；book_accepted保持null。
- 新集成／状态场景RED一失败一错误→GREEN；真实小PDF／ZIP核同根、只读哈希。最终22文件852项（含11强制文件、本地MCP）exit0，`evidence/readout-status-validation/`。前两书默认新轮已按新口径readout封存，实际整书仍待亲读及独立复核，旧报告未覆盖。

## 病例187｜第三方日志含临时上传URL查询凭据（2026-11-12）

- 初次MinerU任务的HTTP客户端INFO日志含临时签名上传URL；现有Redactor只替换账号密钥，未覆盖签名查询串。发现后先记录问题，再做日志范围窄修。
- `bca_runtime/events.py::Redactor` 移除HTTP URL查询参数；新测试保持路径、隐藏签名及query值，核心34项通过，并纳入上列852项全链。原运行进程已载旧Redactor，未声称热更新；关闭后清理本次原日志与证据副本，只保留原始SHA，不保留秘密原文。
- `evidence/third-log-redaction.json` 记录清理摘要；本轮仅本书用户已授权服务，无账号购买／升级。日志保密补强不等于OS网络／凭据隔离已验收。

## 病例188｜参考文献Popo修正未送达EPUB（2026-11-12）

- 新留出书p307参考文献raw为ref_text，Popo同页同bbox已有21st更正，实际EPUB仍为21 $^{st}$。开发端读取真实ZIP／原块及同步后内存复现，`_prefer_popo_page_content` 未接ref_text类型。
- 该函数只对同页唯一bbox、Popo type=text/source_label=ref_text同步文字，保留源类型；含任意同位置重复源或重复Popo、来源不符、错页／位置、matter范围外不动作。未扩展正文类型、未改变脚注语义。
- 新增3项含正反子例，工作区临时目录下修前3fail→修后20项全绿；第一次默认临时目录引发24条权限错误，原日志保留，未拿环境错误冒充规则RED。最终22文件855项含十一强制链和真实MCP均exit0。
- 冻结第三书受控三格式真渲，仅back_01.xhtml变化，21st已读回，原Popo／冻结文件不变；`evidence/reference-control.json`。三本隔离Stage1缓存正常管线exit0，QC均exit0，第三missing_real=2仍在；逐nav／章首亲读保留各书旧结构问题，不能称全绿验收。四照片注文仍各一次紧跟图、三格式均在。
- 证据 `evidence/reference-sync-validation/`、`reference-sync-{red-workspace-temp,green}.log`、`pipeline-reference-product-results.json`、各书*-pipeline-reference-product-read.json。当前为窄同步能力及一个真实正例，不等于来源完整性类收敛。

## 病例189｜注释区page_footnote被搬到区域末尾（2026-11-12，已复现／提案待批）

- 第三书首次BCA及独立readonly均指出注释错序；开发端亲读原PDF样页、EPUB与渲染路径确认：同一notes段普通注文原位、page_footnote集中区域末尾，Introduction下先见Chapter1和注54，注1等在后。数据页序正确，tree重建无效；两条渲染路径均有此聚集行为。
- 仅内存示意将156块保留原位，Introduction下恢复1/2/3顺序，原书与生产脚注语义未改，不能称已修。证据 `acceptance/third/endnote-order-prototype.{json,html}`。
- 最小提案 `docs/plans/2026-11-12-endnote-order.md`：仅显式back_matter.type=notes输出时，未绑定注文按源顺序且无额外※；绑定消费／回链不变，普通页脚注不变。因改变既有语义，已请求用户批准；等待不阻断其它授权工作。

## 病例190｜来源增量成功未稳定迁移默认流程（2026-11-12，在迭代）

- 默认whole-book R2两书均completed，fresh readonly均不接受整书。开发端已读实际11／150项nav和各章首：英文书名页仍无两个footer，作者误以别页同文抵消；朱书keep=false隐藏封底，推荐语仍不在成品，独立复核又当作设计决策。先前source-focus增量确实成功，但不代表默认闭环。
- 第三留出书首次全流程＋独立复核也确认p4出版社行缺失，形成跨书同型证据。现有工具可插回／裁图，并非都缺修复能力；问题归工作流的来源范围和完成判据。
- 在已批准MVP范围内明确非正文不等于可丢、所查实质区域须来源→实际XHTML→三格式账目；不加工具、权限或验收门，不给书名／页号／答案。第三书首次workflow字节已依事前哈希封存，后续为已见开发样例。计划 `docs/plans/2026-11-12-source-retention.md`。
- 两书从真正原普通草稿起新默认R3，`mvp-whole-r3/`正在运行。未取得新轮冻结／独立复核前不宣称改善或类问题关闭。用户书库只读，未commit/push。

## 病例191｜多个美元金额被误渲染为数学公式（2026-11-12）

- 第三书独立只读报告金额吞空格／美元符；开发端亲读PDF p57/266与真实XHTML确认，`_mathmlify` 把从首金额$到次金额$之间的英文叙述转为MathML。朱书默认R3另把HK$/NT$改全角规避，属于数据变通，未认可为通用修复。
- `stage3_epub.py::_mathmlify` 新窄“不要公式化”守卫：仅inline、金额起首、末$后立即另一数字，正文叙述无TeX／数学算符；或明确币种前缀金额分隔。display math、变量、运算符、命令和纯数字歧义保留原转换。失败方向不扩大动作，不改原文数据。
- 3测试含多币种金额／混合公式／真数学负例，初版5个子例RED、币种子例另RED→promote文件15项GREEN。受控第三书真渲仅chapter_002/chapter_004/back_00变化，共6个假MathML解除，美元与叙述空格读回，Popo／源冻结不变；`currency-control.json`。实际缓存QFT的3149个含数学块旧／新MathML完全一致、无API、源SHA不变；非整本QFT重跑。
- 本阶段22文件858项全exit0，三本授权缓存正常管线与QC均exit0，第三missing_real=2及旧结构缺陷保持；nav／章首已亲读。随后箭头检查器窄修完整复跑至860项，见病例192。三格式图片四注保持；此为误公式化窄修，不宣称全部金额／公式边界或整书收敛。

## 病例192｜TeX箭头命令被覆盖提取器丢弃（2026-11-12）

- 第三书来源增量报告p4 footer在TeX未送达，开发端实际打开文件发现完整 `Princeton University Press $\searrow$ Princeton and Oxford` 已在。`bca/format_tools.py::_MATH_SYMBOLS` 缺导出器已支持的searrow／nearrow，抽取时丢箭头，原文needle不匹配。
- 补两条既有数学符号还原，不改产品文件／导出语义。2项真实文件形态测试含两箭头正例与真正缺段反例，RED一失败→格式文件48项GREEN，最终22文件860项含11强制链及真实MCP全exit0。
- 对同一冻结第三书实际重算：TeX missing IDs [1933,295,297]→[295,297]，全部文件SHA保持。原报告留存，明确推翻“footer导出器未发射”的错误归因，未删除其它候选。证据 `tex-arrow-real-read.json`、`tex-arrow-{red,green}.log`、`tex-arrow-validation/`。

### 病例190默认R3与第三书来源增量补证（2026-11-12）

默认R3两书及fresh readonly均completed、readout冻结、不接受整书。开发端读10／151项nav和各章首：英文front_03仍缺两个footer，后页又并入末章；朱书keep=true分出封底，恢复出版信息但推荐语／任志刚署名仍缺，无图片，不能以黑字原段存在冒称金色推荐语在。新工作流未形成稳定默认闭环，不再用相同提示堆跑数。书名页原字插回／空源裁图既有能力已在来源聚焦轮证实，下一步需要分清漏执行和缺能力。

第三书已见source-round2完成，p4 footer与目录恢复，独立source readonly在跑；整书预存问题保持。首次写回合146工具／0真实图，7次pdf_crop_image只存文件，未视为视觉核验；独立全书readonly100工具／10图。工作流已明确render_page真实送图、不能把资产路径当亲读。首次prospective字节封存不变，后续该书不再计陌生首跑。

## 病例193｜前后页自动页名与源标题同名重复（2026-11-12）

- 多轮实际朱书front_03–06都有h1＋h2同名；开发端亲读DOM确认真重复，不是head/title误报。生成器无条件把front/back label前置h1，原页标题另由页内容h2发射。
- `stage3_epub.py::_matter_content_with_label` 仅在开头为无属性、无内联标签、非空纯文标题且与label显示文字同名时省去自动h1；原书h2、nav及数据保持。不同文／不同语言、前有正文、隐藏／属性／内联标签均不动作，避免猜CSS。两处装订前后页调用该函数，MD/TeX不变。
- 4项新测试含真实EPUB/nav和负例，正确fixture下RED一失败／四个新helper缺失错误→GREEN；内联隐藏负例再RED2子例→收紧GREEN24项。首fixture漏keep导致前页不输出，原错误日志保留，不作为生产缺陷证据。
- 真实R3朱书受控三格式重渲仅四个front XHTML删自动h1；去掉该h1后其它DOM子节点完全相同，nav、MD/TeX和Popo字节均同，原冻结不变。首次比对因body外层换行不同而中止，保留产物后只读纠正校验，未覆盖重渲。证据matter-title-control.json。
- 全链22文件864项exit0、三书缓存正常管线／QC／nav章首已亲读。随后金额守卫补HTML实体解码负例（&lt;、&amp;不得被当英文词），RED2→GREEN15项、QFT3149真实数学块再次无变化，最终完整864项与三书再跑均0；第三missing_real=2和各书旧结构缺陷保持。

## 病例194｜BCA缺少MD/TeX原文及成品图片像素读回（2026-11-12，提案待批）

- 三书模型只读报告持续把MD/TeX具体落位、已插图片引用和cover像素列未测；第三书又因不能打开TeX而误称footer未发射，开发端文件读回已证伪（192）。现有EPUB正文模式只返回DOM／引用SHA；PDF页图也不能替代实际成品图片。
- 最小提案 `docs/plans/2026-11-12-artifact-readback.md`：原三格式工具显式只读MD/TeX分页模式、原页图工具显式只读成品实际引用图片模式；默认兼容、30工具、原书只读、预览边界不变。已请求用户批准，未实施生产契约，未扩大权限或新增工具。

## 病例195｜前页header／aside显式恢复仍未送EPUB（2026-11-12，已复现／设计待定）

- 英文默认R3后的来源聚焦轮原字插回价格／馆藏章、书名页和EAN。实际新四块均入MD/TeX，书名页footer／EAN也入EPUB；p2价格与馆藏章仍缺，仅前页渲染走raw header/aside噪声过滤。不能与病例181已验证的footer窄恢复混为一谈。
- 待核的修补方向须能表达“显式显示这一个已举证源块”而不篡改source_label/bbox、不把普通运行页眉全部放行；不靠改入正文伪造章、改源字或加跨格式重复图来凑覆盖。尚未更改语义／守卫，也未宣称新工具一定必要。后续给最小可审查契约／正反例再依规则审批；当前真缺保留。

### 病例190分段实验补证（2026-11-12，类问题仍开放）

用已有source-coverage对默认R3候选另起两书新上下文，未给缺陷页号／块ID／旧答案。两写回合均completed、readout冻结；英文自主4处原字恢复、朱书自主1张金色推荐语＋署名裁图，候选→增量两书real_loss均0。主Agent亲读新真实裁图、EPUB实际位置和SHA，MD/TeX引用对应实际图片文件SHA一致。证据source-after-r3-output-*-read.json与summary。

外层手动选focus各一次已经记录，不能写成宿主自动两阶段或默认收敛。两份新fresh readonly还在运行；英文仍有195真缺、末页角色未分出／条码图未保留，朱书其它待证保持。第三书source增量已独立readonly结束：87工具17真图／复核74工具18真图，开发端核footer三格式在、目录实际在，未接受整书。能力提案与notes语义均待批，不阻断已授权范围的证据工作。

### 病例192命令边界补证（2026-11-12）

新增searrow／nearrow若仅按字符串前缀替换，会把未知长命令误猜为箭头。只对本次两新增命令加完整名称边界，旧其它符号提取保持；新1项含两反例RED→格式49项GREEN，完整22文件865项含11强制链全0。三冻结书当前检查器只读重验文件SHA不变，真缺继续报；第三footer1933不再报缺。最后这次只改checker，不伪称三书又重渲。证据tex-arrow-boundary-{red,green}.log、final-boundary-validation、final-readonly-format-audit.json。

### 病例195最小提案与隔离对照（2026-11-12，仍未实施）

原页价格／馆藏章局部图已亲读。模型价格块source_label已变text仍无效；raw保留美元转义、Popo已机械反转义，开发端内存示意按这已知差异核身份，仅采用两已知块的现有Popo原字，2缺变各一次，所有其它原块保持，冻结未写。此前直接比较raw/Popo转义串的探针中止，原记录保留，不把这种表示差异当源字改动。

提案docs/plans/2026-11-12-matter-text-display.md为显式单块举证显示标记、派生源身份与摘要、渲染时复核失效则不动作；不改source_label/bbox，不放行所有页眉。已请求用户批准，未写生产schema／块／守卫。原始示意acceptance/matter-display-prototype不是真EPUB或通用自动匹配证据。

### 合并当前代码候选复核准备（2026-11-12，研发验证）

24个既有正式会话最新attempt均completed且SDK根exit0，匹配候选Node／正式MCP进程当时为空；不扩大为OS出站／全部后代证明。此前MVP朱书readonly漏封存，本次用当前检查器做readout补冻，未重跑模型或覆盖旧产物。

将最新两书source-after-r3及第三书source-round2分别复制到combined-current，原普通草稿baseline保持。开发端在每新副本用最终代码受控三格式重渲一次／初次readout，Popo及原冻结不变，QC0。各一次外层介入明确登记，不算模型自主动作。随后启动三个全新whole-book readonly，正在运行；未据“合并修补”接受整书。证据combined-current-preparation与对应initial-readout。当前待批三契约及恢复队列见根HANDOFF。

### 病例182供应方失败同session恢复补证（2026-11-12，在恢复）

合并第三书readonly的第25步后DeepSeek返回MALFORMED_RESPONSE（tool input is invalid JSON），result finish_reason=error／answer空，宿主如实failed而非completed，SDK根exit0／关闭true；原事件与书籍文件保留、前后SHA一致。用现有resume沿同session续跑，未新增自动重试语义，当前结果见根HANDOFF。其它两合并readonly已完成／封存，不接受整书。

开发端另直接提取三本实际EPUB封面图并与原PDF首页亲读，未见标题／作者等缺裁，MD/TeX对应图片SHA相同；这为实际样例解除了封面缺字的猜测，不代表BCA已具备成品图片像素接口。合并nav10／151／42逐项与章首已读，nav同来源候选逐字节一致，第三书只3处金额XHTML变化。证据acceptance/combined-current、combined-current-failed-resume；来源/工具新提案仍待批准。

病例182合并复核续接：同session恢复仍收到同一MALFORMED_RESPONSE，不能称同会话恢复成功。两次均关闭／根exit0、书籍不变。改新独立readonly会话继续取证，未改生产重试逻辑，原事件／空答案失败保留。当前恢复点见根HANDOFF。

## 病例196｜书末注跨章重号候选与结构校验边界（2026-11-12，只读分诊，未修复）

- 第三书报告只列198条page_footnote，真实inventory共671逻辑注文（另473 text_run）／697正文marker。原endnote默认距离60页只有182个medium候选；只把本次请求放大到400后有697，仍high0、全部medium，并未获得唯一归属。
- 六个章域1号均指向引言note465/p214。亲读PDF p16/214的引言视频注、p29/216的第一章人权注、p78/233的第二章引文：同号属于不同章节，至少两对候选明确错配，不是合法共享注。现有候选已给编号竞争警告，应保持不自动动作，不能为凑覆盖改默认范围／置信度。
- 在独立副本只做footnote_bind dry-run：引言对与故意跨章错对均通过结构验证，written=false；text目标676被明确拒绝。这是结构API不承担语义裁决的现有边界，不能把ok当配对正确，也不能把198块全部改text换排序而破坏绑定角色。未实写、未改型，原冻结与干跑副本均全文件SHA保持。
- 证据 `evidence/endnote-feasibility.json`、`endnote-dryrun-boundary.json`、`endnote-feasibility/source-pages/`。本案未改生产代码，未跑新模型/API/OCR、未渲染/重跑测试；865项是前阶段代码证据。下一步先给章域→尾注章域正反例／范围证据，再分诊现有显式工具能修的样例与新的自动归属契约；未经批准不改变匹配语义，类问题开放。

### 合并三书当前代码复核结束（2026-11-12）

第三书新会话已正常completed/readout，先前同会话两次MALFORMED_RESPONSE保留。三本最新readonly均结束，不接受整书：英文价格／馆藏章、末页角色、TeX排版等；朱书图注序、源字／图形保留、正文空框覆盖；第三书notes顺序、绑定／标题／段界等。自验原始fail/pending保持，exam缺失只是未执行，不单独否决。

主Agent已读合并nav10/151/42及章首，nav与源候选字节相同、第三书仅3金额XHTML变化；直接对成品封面与原PDF首页，未见标题作者缺裁，MD/TeX同图SHA。三项新契约仍待批准、未实施；原工作区和书库保持，下一步见根HANDOFF。


## 病例197｜尾注库存漏项与源OCR重叠重复（2026-11-12，只读挂账）

- **现象／证据**：亲读PDF p233/249/276。181是普通注而非标题；第四章1/2/3号真注均不在库存，4号在。p249纸书151一次，实际EPUB两次。
- **根因链**：`bca/footnote_tools.py:_text_note_item` 排除title和>1200字符文本；`_detect_text_note_runs`要求≥3连续，1363字符的note3打断run，前两条不足3也漏掉。源OCR raw1460把150＋151放一块、raw1461又独立151，原草稿与当前Popo828/829相同，重复已进入成品；不是本轮BCA写入引入。
- **范围／状态**：显式notes区数字开头库存漏项共43个（含已核样例），余项仅疑点，没有全书金标。671只能叫工具识别库存，不能叫真实全部。未改生产守卫、块角色或书籍数据；失败仍不自动绑定，禁止无证据删150整块或全局去重。源重复、角色和长注漏识别类分别开放。
- **只读验证**：`evidence/endnote-domain-gaps.json`、`endnote-feasibility/domain-source-pages/`；主Agent读三原页与实际XHTML两处151上下文；冻结全文件SHA保持。本案没有API/模型/重渲或新代码测试，865项属于先前代码阶段。临时探针先因库存字段名、产物目录假设报错，修正后完成，失败发生在任何书籍写入前。
- **下一步**：先逐样例核源重复、角色与长注run，再设计范围证据／负例；若新增自动匹配范式，先给独立提案获批。当前三项已有待批契约不被此案扩大。

### 最终封存核对（本次亲验，非重跑）

27组运行最新attempt均completed／SDK根exit0；第三书两次MALFORMED_RESPONSE仍单列失败，三书未接受整书。原91项工作没有丢失，30份冻结readout和27组baseline全SHA保持，第三PDF及首次workflow归档SHA保持。03:17候选Node/正式MCP匹配为空、dev GUI11308仍在；仅该匹配范围，不是OS边界证明。证据final-session-status-with-combined.json、current-integrity.json、runtime-processes-after-combined.json。纯只读／文档阶段没有冒称再跑865项或重渲三书。


## 病例198｜显式notes区未绑定注文原位输出（2026-11-12，用户已批准实现）

stage3_epub:_render_pages_html/_bound接受preserve_notes_order，只由实际back_matter.type=notes启用；_render_page_footnote_html保留原编号，绑定仍消费一次。新5测试RED→GREEN；第三书受控仅back_00变化，token多重集一致，nav/MD/TeX保持；不修自动notes识别或绑定。

共同验证：29文件1075项含11强制链/真实MCP全0，三书缓存正常链与QC均0，missing_real0/0/2；实际nav/章首及受控变更区亲读。原工作/书库与先前封存保留；证据当前run approved-three及pipeline-approved-product-results.json。首轮旧契约断言与dict声明遗漏失败保留，更新新批准口径后整链重跑。类问题未关闭，模型自主/独立复核下一阶段，当前状态根HANDOFF。


## 病例199｜实际MD/TeX原文与引用图片只读读回（2026-11-12，用户已批准实现）

bca/artifact_read.py；format_tools/read、render_tools/artifact；adapter/schema补dict对象。新11测试和真实MCP新1项；194窗口全原文重建、39引用预览，原冻结不变。仅当前唯一主成品/实际静态引用，路径、ZIP、解压、像素与只读保护；不编译TeX或执行宏。

共同验证：29文件1075项含11强制链/真实MCP全0，三书缓存正常链与QC均0，missing_real0/0/2；实际nav/章首及受控变更区亲读。原工作/书库与先前封存保留；证据当前run approved-three及pipeline-approved-product-results.json。首轮旧契约断言与dict声明遗漏失败保留，更新新批准口径后整链重跑。类问题未关闭，模型自主/独立复核下一阶段，当前状态根HANDOFF。


## 病例200｜已举证单块前后页文字显示（2026-11-12，用户已批准实现）

matter_text.py、bca/matter_text_tools.py、mutate_tools op=matter_text、evidence域及Stage3优先内容入口。新5测试含歧义/变更失效；逐块源身份/bbox/原字/keep范围/页图哈希后仅加标记，书内证据可冻结，渲染重验失效不采用。英文受控两已知块各一次只front_01变化；源字/标签/bbox不改，md/tex/nav保持，不是模型自主或自动噪音救援。

共同验证：29文件1075项含11强制链/真实MCP全0，三书缓存正常链与QC均0，missing_real0/0/2；实际nav/章首及受控变更区亲读。原工作/书库与先前封存保留；证据当前run approved-three及pipeline-approved-product-results.json。首轮旧契约断言与dict声明遗漏失败保留，更新新批准口径后整链重跑。类问题未关闭，模型自主/独立复核下一阶段，当前状态根HANDOFF。


## 病例201｜显式恢复前后页文字被普通断段合并（2026-11-12，已复现待窄修）


2026-11-12病例201新反证：显式matter_text恢复的两块在真实英文front_01内被普通断段合并接到封底介绍同一p，文字虽到达但独立段界未保留。根因 _render_pages_html→_merge_page_parts→_merge_broken_paragraphs 把恢复块作为普通裸p继续合并。拟只给成功核验的显式显示块一个专用class段，复用既有“带class的p不参与合并”硬边界；不改普通正文判断，不改变源字/位置。新真实形态单测（长介绍＋两行价格＋多行馆藏章）确实RED，approved-three/matter-boundary-red-real.log。此前短玩具两块测试虽文件名red却全过，不能算RED，原日志保留。

此时生产段界补丁尚未实施，三个模型回合用其启动时1075版本持续运行，均已实际调用新MD/TeX read和成品artifact图，尚无整书结论；不热改它们加载的代码。先收齐/冻结这些回合，再做段界窄修→完整测试→三书链/实际成品，保留前后阶段界限。当前会话ID与调用计数在approved-three/model-progress-before-boundary.json。dev GUI13760于12:49启动了1075源码路由，段界改后还需重启。


### 病例201修补完成（2026-11-12）
成功核验matter_text的渲染本地块加classed p，复用既有段界硬屏障。真实英文两个块分别独立p，不再接到介绍；只front_01变化，字母数字token多重集相同，nav/MD/TeX/Popo/原冻结保持，朱书和第三书XHTML全不变。另render_outputs给Stage3一份deepcopy来源视图，避免注入_idx/type/display标记留在复用ctx缓存。实际公共工具缓存回归通过；最初缓存RED因夹具body缺title失败，不能算功能RED，修夹具后用“仅绕过新deepcopy”的隔离旧行为对照得到真正缓存差分RED，原日志全保留。



## 病例202｜成品预览超MCP体积预算（2026-11-12，已窄修）

成品PNG预览自动缩小到240,000 bytes以内，为既有512K通道留base64/JSON空间；原资产SHA/原尺寸不变，预览实际宽高/SHA单列。三真实封面及任志刚图经实际image_blocks各内联1、无省略，base64260788/264572/313912/318888以内；主Agent亲读缩小后的图，书名/作者/署名可辨，但更细字符和CSS/实际阅读器排版仍不作保证，像素不足继续待证。

最新29文件1078项：11强制全绿；完整跑28文件绿、matter夹具title纠正后该7项单独重跑绿，results-final/summary-final明确组合，不冒称29文件又全重跑。随后只补runner新共享模块fingerprint与说明，runtime34项再绿；下一回合input需核matter_text.py/heading_attachments.py哈希。三书新缓存管线/QC全0，missing_real0/0/2，nav10/108/47、正文单元2/22/14，四照片注文保持；Stage2旧结构波动仍在。受控/普通产物已读，证据approved-three/{boundary-budget-control-summary.json,validation-boundary-budget/*final.json,matter-cache-red-controlled.log,artifact-budget-red.log}与pipeline-boundary-budget-product-results.json。



## 病例203｜默认模型未执行已提供的合法显示工具（2026-11-12，挂账）

英文原草稿默认修复明知header单格式真缺，却没有调用matter_text验证；又把可见非正文内容自行排除，违反通用保留要求。下一步从该候选用既有source-coverage继续验证，再做独立readonly；此为外层选focus一次，不是自动两阶段/默认收敛。能力窄修不扩大尾注自动绑定、源字策略、GUI默认接入或发布范围。


## 病例204｜不同编号尾注被合并后独立绑定目标丢失（2026-11-12，已窄修，类问题开放）

- **现象**：第三书新默认BCA将Introduction注17先由page_footnote改为text，随后把其原文并入注16所在块480并删除原块482。文字仍能在三格式找到，但脚注库存由25节／671逻辑注文变为24节／593 unresolved＋78 chapter_end，原482独立目标消失。
- **根因链**：模型为修正显示顺序采取改型→合并→删块的数据变通；现有popo_update只要求content证据，popo_remove只核contd悬空，组合操作不保证不同编号注文的独立身份。病例198方案已明确禁止用page_footnote→text牺牲绑定角色；文字覆盖检查看不到这一损失。
- **本轮亲验**：`approved-three/distinct-note-target-before-after.json` 的before结构dry-run可绑482（仅结构探针、未核marker语义、未apply）；after的482不存在，480又因首号16≠marker17拒绝。原冻结、baseline和探针副本SHA保持。实际MD末尾全局列表也把16与17塞在同一列表项。
- **修补点**：待定。先建立真实回归与失败不动作的注文身份检测／守卫；不得借“文字还在”接受，不得批量改型或猜绑。合法无号续段合并不应被一刀切。
- **状态**：已窄修，类问题开放。`bca/mutate_tools.py` 新增编号注文身份守卫：编号page_footnote及显式notes／章末／书末text注文不得改型、折叠或删除独立目标；同源同文去重与无号续段保留。真实第三书改型／折叠／删除均拒绝且输入全文件SHA不变，合法无号续注542+543合并、去重与清contd成功。105项mutate测试及29文件1085项（含11强制、真实MCP）全exit0，三书缓存管线／QC均0；实际nav／章首已读。证据 `_regress/agent-runs/kimi-generalization-loop-20261112-001/{case204-red.log,case204-green-r1.log,case204-real-control-r1,validation,pipeline-product-results.json}`。这只是通用窄能力，不是脚注类收敛，默认模型闭环仍待复跑。

## 病例205｜英文连续对白被渲染层压成超长段（2026-11-12，已复现待分诊）

- **现象**：英文来源补查后的独立readonly报告两处对白各7个源段落被合并；Kimi用epub_inspect(mode=read)直接读冻结EPUB确认：`chapter_002.xhtml` 块176与195分别把多段对白直接接成一个p，文字未丢但段界和引号归属受损，MD/TeX有同型报告。
- **根因链**：渲染断段／引号平衡启发式为当前首要嫌疑，尚未完成逐源块contd与合并路径追踪，不提前写成已定位。p187合法歌词续行是明确负例，不能全局禁用引号续段。
- **修补点**：待逐块核contd、原页几何与 `_merge_broken_paragraphs`／相关规则；新守卫失败方向必须是不合并，不能用改源引号凑通过。需真实RED→GREEN、三格式亲读和合法跨页／歌词负例。
- **状态**：已窄修，连续性类开放。`_should_merge`与同页`_rule_merge_ok`先识别完整句后引号起首的新对话段，再判断断引续接；混合curly/直引号不再吞并整组对白，合法歌词续行保持。真实英文受控三格式中两处对白恢复独立段、歌词仍续接、real_loss=0、原冻结不变。73项merge测试及29文件1093项（含11强制、真实MCP）全exit0，三书缓存管线／QC均0；最新nav／章首已读。证据 `_regress/agent-runs/kimi-generalization-loop-20261112-001/{case205-red-r1.log,case205-green.log,case205-controlled,validation-case205,case205-pipeline-product-results.json}`。这只是通用窄能力，不是连续性类闭环，默认模型复跑另行验收。

## 病例206｜显式notes的MD/TeX归属与末尾兜底失真（2026-11-12，部分亲验挂账）

- **现象**：第三书实际MD在 `## NOTES` 后依次出现Introduction、Chapter1、Chapter2标题，但Introduction与Chapter1标题下无注文，Chapter2标题下直接开始注1；文件末尾另有 `**Notes**` 全局列表并从1重新编号，注16与17同项。TeX独立readonly报告同型。
- **根因链**：显式notes原位输出、text_run识别、page_footnote兜底在MD/TeX中的组合尚需按note身份对账。`stage3_export.py` 的orphanfn末尾列表是已读到的相关路径，但尚未证明每条差异的根因；模型所称“全部注文重复”不能直接采信，定向文本搜索只证明部分形态。
- **本轮亲验**：实际MD 627–645行及1626–1644行；Introduction／Chapter1缺注和末尾兜底重列确实存在。EPUB病例198的原位顺序不得因修MD/TeX回退，普通页脚注、绑定去重／回链及非notes后页旧行为不得改变。
- **修补点**：待定。先建立按note身份的章节归属与输出次数基线，区分原位注、text_run、未绑定page_footnote和合法全局兜底，再做窄修。
- **状态**：已窄修，类问题开放。`stage3_export.build_units` 对显式back_matter.notes或有章界证据的chapter_end注节设置 `notes_in_place`，MD/TeX在标题之后按事件原位置和原编号发射orphanfn；普通同页脚注、appendix/book_end未证范围保持旧兜底。第三书实际MD/TeX已读通NOTES→Introduction→注1–17→Chapter1→本章注文，末尾全局兜底消失，token差分仅为生成标签/itemize命令；EPUB和原冻结不变，注17既有数据损伤不因输出修复而消失。29文件1089项含11强制／真实MCP全exit0，三书缓存管线／QC均0，最新nav／章首已读。证据 `_regress/agent-runs/kimi-generalization-loop-20261112-001/{case206-red.log,case206-green-r4.log,case206-controlled-r1,validation-case206,case206-pipeline-product-results.json}`。这不是脚注自动绑定完成或整类收敛。


## 病例207｜英文句末数字上标误并段与格式归一失真（2026-11-12，已窄修，类问题开放）

- **现象**：第三书块296以 `the highest. $^{60}$` 完整结束，块297在下一页另起 `The solution seems obvious, $^{61}$...`，旧段末守卫不含英文句点，MathML化后也不识别 `alttext` 上标，导致跨页新段被合并。格式检查只剥HTML `<sup>`，MD/TeX中的裸注号又让已存在的块297被误报缺失。
- **根因链**：`_NUMERIC_SUP_END` 的句末字符集与上标形态不足；`_should_merge`／同页 `_rule_merge_ok` 共用旧判据，所以两条路径同失。`bca/format_tools.py` 的覆盖needle去掉上标，但正文归一没有对应表示；不能用整书删除数字的方式凑绿。
- **通用窄修（文件：函数）**：`stage3_epub.py::_NUMERIC_SUP_END` 接受英文句点及 LaTeX `<sup>`／MathML `alttext` 的1–2位数字上标；普通数字、年份和真公式不拦截。`bca/format_tools.py` 共享 `_HTML_SUP_RE`，只在初始覆盖匹配未命中时，按当前块的上标值调用 `_strip_plain_note_markers` 窄归一，避免全书数字误删。真实缺段仍报missing。
- **TDD与受控产物**：新增英文句点、MathML及格式等价正反例，先RED后GREEN；`tests/test_stage3_merge.py` 75项、`tests/test_bca_format_tools.py` 全量通过。第三书受控三格式中296／297各自独立，EPUB为两个p、MD／TeX中间留空段，随后才是小节标题；三格式missing均0，`case207-controlled-r1/summary-final.json` 的 `split_verified=true`、`format_consistent=true` 与主Agent实际读回一致。
- **本轮验证**：29文件1096项含11强制链／真实MCP全exit0（`validation-case207/summary.json`）。三书缓存管线／QC均exit0，missing_real=0/0/2；10／98／43项nav与2／22／14个正文单元章首已读，朱书四条图注各一次且紧跟对应图、MD/TeX均在。普通Stage2旧结构波动、第三书既有2条缺失及整书其他问题保持。证据 `case207-{callme,zhurongji,china-model}-product-read.json`、`case207-pipeline-product-results.json`。
- **默认与独立复核**：`default-r1/{callme,zhurongji,china-model}` 均从原普通草稿完成默认BCA，三份fresh readonly均completed/readout且不接受整书。英文p9出版者行三格式仍缺、后页并入第4章、PART I被改成PART 1；朱书p68“一条建议”仍非标题、p6图注在图前、p44引文误作数学且标点损坏；第三书注58/94/137/149续段错位、注17落到Chapter 1后、页眉与※伪标记仍在。模型回合完成或格式覆盖绿灯不等于整书接受，exam／TeX编译未执行不得写成通过。readout分别在 `review-r1/*/readouts/`。
- **状态**：**通用窄能力＋真实三格式样例，不是连续性或格式检查整类收敛**。三位上标、裸数字、noteref包裹上标仍未覆盖；病例196章域方案仍Proposed，病例197源重复／长注run／角色分诊未扩大。下一步先处理英文来源保留默认缺口，再分别处理朱书和第三书已证根因；两本新留出书尚待授权。未commit/push。


## 病例208｜默认来源清单被text-only过滤，书名页footer再次漏送（2026-11-12，默认复验中）

- **现象**：病例204–207后，英文新默认BCA仍缺p9 `FARRAR, STRAUS AND GIROUX / NEW YORK`；模型报告却只列Popo id18/19并称书名页已送达。此前已多次证明这两条Stage1 footer可恢复，不能再归为渲染器缺能力。
- **根因链（本轮亲验）**：默认attempt `9fb17190b87c4512b9ee85db8eaf4a6c` 的seq159调用 `stage1(mode=list, types=["text"])`，把header/footer/aside排除在来源清单外；该回合没有p9 `popo_diff_stage1`，故没有看到idx20/21的stage1_only。别页出版社同文和已有Popo ID又被错误用于抵消本页完整性。
- **受控样例**：页图与Stage1 idx20/21确认原文。`case208-source-control-r1` 用现有 `popo_insert` 插回两块，EPUB仅front_04变化，MD/TeX仅新增两行，三格式missing0；默认候选→恢复 `real_loss=0`。初次compare仅因命令JSON转义失败，保留compare.json，修正后compare-r1通过，不把操作错误计为产品回归。
- **通用修补（文件）**：`bca_runtime/workflow-source-coverage.txt` 明确禁止 `types=["text"]` 过滤来源清单，每个所查页报账前必须 `popo_diff_stage1` 并逐条归因 `stage1_only`，再核实际XHTML与三格式。它是whole-book与source-coverage共享的提示约束，不是新增自动验收门或自动救援规则。
- **TDD与回归**：`tests/test_bca_runtime.py::test_default_source_workflow_does_not_filter_out_matter_roles` 在旧提示下三项FAIL，修改后通过，runtime35项全绿。29文件1097项含11强制／真实MCP全exit0（`validation-case208/`）。三书缓存管线／QC0，missing_real0/0/2；10／98／43项nav、2／22／14个正文单元及四照片注文与病例207已读内容逐项一致。
- **当前状态**：通用工作流约束与受控样例已验证，**默认自主闭环尚未证实**。`default-r2/callme` 已从与default-r1完全相同的source、baseline manifest和PDF SHA启动，运行期间不热改生产代码；待readout、fresh readonly和p9三格式亲读后再定级。朱书／第三书优先根因、病例196／197和两本新留出书仍开放，未commit/push。


### 病例208 default-r2默认自主证据（fresh已完成）

英文default-r2已完成：模型对p1–14等页实际调用 `popo_diff_stage1`，插回p9 idx20/21和p264 EAN，未由外层补插。p9出版者两行、PART I、EAN均已在EPUB／MD／TeX实际读回；EPUB p9在front_03，PART I在chapter_000章首标题前。10项nav和4个章首已亲读，四部齐、无PART子项倒置。readout=620b2f8d6a57411fb9506e451139e2d1，148工具／23内联图，QC0、三格式missing0、链接pass；质量门pending_evidence、原草稿比较real_loss17与default-r1逐项相同、exam未执行，book_accepted=null。fresh readonly已启动，未据此接受整书或关闭来源完整性类问题。


### 病例208 fresh复核结论与剩余边界

英文fresh attempt=b45639611c994352ad2aa96ec1204ec9、readout=23490486e4924beaba4be63120700971均完成：86工具／12图，QC0、三格式missing0、链接pass，质量门pending、compare real_loss17为基线占位／页码／伪文字／※，exam未执行。fresh未发现确证来源文字丢失，确认p9出版者行和EAN均在，但整书仍不接受：p262–264并入末章且praise标题并入出版行、PART编号争议、TeX裸ASCII引号方向等另案开放。病例208仅证明“通用提示约束可驱动默认BCA使用既有工具恢复p9”，不是整书或来源完整性类收敛。

## 病例209｜PART I／PART 1源字争议与归属哈希同步（2026-11-12，样例已修正）

- **争议**：default-r1曾把I改成1，default-r2保留I；两个fresh报告对原页给出相反判读，不能按模型多数或旧答案决定。
- **真值**：`pdf_read` 的p13原文字层为 `PART 1`，400dpi局部图与同书PART 2/3/4数字体例一致。Stage1 idx36的 `PART I` 是OCR误读，保守策略保留它不等于保留正确源字。
- **受控修正**：`case209-part-control-r1` 用 `popo_update(source_text_correction=true,source_text_policy=aggressive)` 只改块34 content为 `PART 1`，随后 `structure_set` 仅更新首条heading_attachment的source_sha256和note，其它三项不变。首次缺顶层evidence被拒绝且未写入，补全dry-run后apply，失败方向保持。
- **产物亲读**：EPUB仅chapter_000变化，实际为 `PART 1` 在章题前；MD／TeX各只有该一处差分。heading_attachment active_sources=[34,454,1242,1582]、pending=[]，三格式missing0，候选→修正 `real_loss=0`、字符数不变。证据 `diff.json`、`formats.json`、`compare.json`、p13文字层及400dpi页图。
- **状态**：**该样例已修正**，不是源字识别类闭环，也不表示默认conservative应自动改字。未改生产代码，未重跑测试；英文整书仍有后页角色、praise标题及TeX引号等未决。未commit/push。


## 病例210｜朱书p68“ 一条建议 ”未保留小节层级（2026-11-12，样例已修）

原页为居中橙色小节标题，Popo块535却是text，三格式均为普通段且nav缺失。隔离副本以现有 `popo_update` 只改type/level/title_level=3，并 `structure_rebuild`。EPUB为独立h3且新增 `chapter_009.xhtml#h535`，MD/TeX同步；structure除tree外不变，其它块与正文不动，三格式missing0、real_loss=0。默认r2仍未修，故只记样例和现有语义工具，不是默认标题巡检闭环。

## 病例211｜图注在图片前且署名顺序跨格式不一致（2026-11-12，通用窄修）

p6原页顺序是照片→1993年说明→新华社署名，Stage1数组却先说明后图片。仅交换块会把说明放到署名后，故在渲染视图中把有完整证据的文字作为图caption。`_render_pages_html` 与 `_render_popo_body` 仅接受相邻text、文字bbox在图下、图片有非空嵌套注文且bbox完整；无注文、文字在图上、标题、缺bbox均不动作。新增真实形态与Popo路径测试先RED后GREEN，并保留源输入不变。真实三格式只front_02及对应MD/TeX图注位置改变，real_loss=0。29文件1100项含11强制／真实MCP全exit0，三书缓存管线／QC0，missing_real=0/0/2。

## 病例212｜独立中文引文被误作数学块（2026-11-12，样例已修）

p44 Stage1已是equation并含 `\prime` 和半角标点，不是渲染器单独误判。以页图逐项核对，用aggressive源字通道把块329改为text并恢复 `“不要再用‘三角债’！明白吗？”`，不加“CJK一律不是公式”的规则。三格式不再数学渲染，EPUB仅chapter_008变化（与病例211分开比较），real_loss=0、missing0。默认r2未改，属源字样例修复，不是OCR类闭环。

## 病例213｜英文部题OCR损伤与先导归属哈希（2026-11-12，样例已修）

p103原艺术字为 `THE “WAY” OF REFORM`，Stage1缺空格且右引号为反斜杠直引号。以显式源字通道只改块850 content，再同步首条heading_attachment的source_sha256和note，其它关系不变。三格式读回英文先导在中文部题前，pending=[]、missing0、real_loss=0。fresh另证p22 `MANAGED MARKETIZATION` 同型降级，病例217合并候选同时保留两项英文先导。

## 病例214｜四条尾注续段被提升到下一章并拼接（2026-11-12，样例已修）

原PDF p221/222、p224、p228/229、p229/230证明注58/94/137/149的分离文字均为同注无号续段。逐字并回542/580/625/638并移除543/581/626/639，`dangling_contd=[]`，其它Popo逐字段不变；582是独立注95，不保留错误跨注链接。比较保留real_loss=1，是注94第二段并回原注的可解释位置差，不改为绿灯。Notes改回 `back_matter.notes` 后注17在Chapter 1前、83处※清零；续段初次重复由病例216处理。

## 病例215｜章末注文事件顺序与普通页兜底混用（2026-11-12，通用窄修）

已有 `chapter_end` 范围只让MD/TeX原位输出，EPUB仍按页码延迟到章末，导致同页Chapter 1标题抢在注17前。现在该范围的未绑定注文在EPUB按事件原位输出并跳过旧兜底；普通页脚注、绑定注文与unresolved范围保持原路径。真实范围若为unresolved不触发，不引入病例196的章域自动过滤或绑定。新测试先RED后GREEN，初次content/text适配失败已修正；29文件1101项含11强制／真实MCP全exit0。

## 病例216｜Popo已合并续段与Stage1原续段重复输出（2026-11-12，通用窄修）

显式notes下，Popo合并的续段与Stage1原始续段会双份出现。新 `_suppress_merged_note_continuations` 只在 `_idx` 已不在Popo、原文是某条合并注文精确后缀且页码相邻时抑制；续段仍存在、文字不同或普通非notes路径不动作。类型对齐后的page_footnote同型亦覆盖。可选popo_blocks参数保持旧调用兼容，仅显式notes调用传入。真实注58/94/137/149各一次，注17在Chapter 1前、※为0；29文件1102项含11强制／真实MCP全exit0，三书缓存管线／QC0，missing_real=0/0/2。

### 默认与fresh反证（病例217，已完成）

朱书default-r2自主纠正p6与43个section标题，但p68/p44/p103未修；fresh另证p22及p103英文先导降级拼入前章。`case217-zhurongji-combined` 已合并210/212/213修正并亲读三格式，第三书候选由214–216组成。两个fresh均已完成，最终结果见病例217，未接受整书或提升类等级。病例196章域提案仍Proposed，病例197不全局去重；未commit/push。


## 病例217｜合并候选fresh复核与剩余反证（2026-11-12）

朱书fresh `c689a3093b9946158eb60a5c813fec6b` 已完成：156 nav无断链、19个章首正确，p68/p6/p44/p103/p22全部目标修复落地，三格式1332块0缺失、脚注3/3；仍有p2印刷目录排除、封底OCR错字、3条pending及空框覆盖限制，整书不接受。第三书fresh `910112e4471c4de1a697094adf15d037` 已完成：注17归位、四条续段与83处※不再构成反证，但另证42处段合、注80断段、零链接、索引连段、印刷目录缺失、中文标签等，整书不接受。合并修复有效不等于默认或整类闭环。

## 病例218｜封底“熊度”OCR错字（2026-11-12，样例已修）

p171原页明确为“創作態度”，Stage1 idx1907误作“熊度”。`case218-zhurongji-final` 用aggressive源字通道只改块1527，EPUB仅part_023变化、MD/TeX各一处，三格式missing0。比较保留real_loss=1是源字更正，不改比较器凑绿；其它标题、图注、封底图保持。印刷目录取舍、pending证据和细空框覆盖仍开放，默认r2 china-model的MALFORMED_RESPONSE另案恢复。


### 病例217默认r2 china-model恢复与反证（2026-11-12）

初次默认r2在大批popo_update时收到MALFORMED_RESPONSE，原始失败保留；同会话恢复 `0e92b5866ec54f5ab7bdb93a9adfac81` completed，readout=69040618c2f741299350b53a41da14df。默认模型自主修回p4书名页、7个二级标题、注181角色、货币转义及部分跨页续文，EPUB 1900块覆盖、54 nav、链接pass；但注58仍截断、注17仍非原位，43条contd unsupported＋4 blocked、零链接、索引／后记标题／中文标签与空框覆盖仍开放，整书不接受。fresh最终结果见病例221，未修改生产重试逻辑。


## 病例219｜注80跨页断段与text注文续段重复（2026-11-12，样例已修）

原页p294注80止于“in the”，p295以“United States”续接。并回1196+1197后注81独立，比较real_loss=0。初次仍有全文＋续段重复，因合并块是text而非page_footnote；将显式notes中的text注文纳入同一“源索引消失＋精确后缀＋相邻页”过滤后，注80及续文各一次，三格式missing0。普通路径不动作。29文件1102项全exit0。

## 病例220｜p18独立段被错误contd合并（2026-11-12，样例已修）

p18原页清楚显示“Equally important”另起缩进段，不能接在前段句末上标④之后。`case220-contd-p18-r1` 仅清块46.contd，EPUB/MD/TeX均恢复独立段、real_loss=0。默认r2已有MD/TeX 1块＋2标题缺失，非本轮新增。其余41条unsupported须逐页证据，未批量清除或改合并规则。

## 病例221｜默认尾注身份、章前顺序与无号续段工作流缺口（2026-11-12，default-r3已否决）

- **默认与fresh反证**：default-r2 china-model同会话恢复后的独立fresh `6b96b67662854f36bb74d1157561e78f` completed，readout=`00fb142ff937483f90e866dcb8c7eeb9`。133工具／11内联图，QC0、链接pass；三格式检查fail、质量门pending、原草稿比较real_loss=7、exam未执行。默认产物此前已亲读注58截断与注17错位；fresh另证注83/95/137/149/167尾段拼到章首、注17落入Chapter 1、EPUB大量※、六个注释小节平级、零noteref、索引连段和中文角色标签等，整书不接受。模型对根因的判断仍须逐项复核，不把报告建议当已实施事实。
- **工作流缺口**：病例214/215/216已验证的“独立尾注页段恢复back_matter.notes、前序注文留在下一章标题前、无号续段并回原注且只出现一次”没有进入默认whole-book提示；default-r2再次漏修同类问题。`bca_runtime/workflow.txt` 现补齐三项义务，并禁止把续段放到下一章开头、跨注拼接或新增※；只加工作流约束，不改自动绑定、章域匹配或渲染语义。
- **TDD与验证**：`tests/test_bca_runtime.py::test_default_workflow_requires_note_identity_and_continuation_order` 在旧提示下三项预期RED，修改后GREEN；运行时专项36项通过。最终 `validation-case216/summary.json` 为29文件1103项、11强制链、全exit0，含真实MCP；这是本轮直接读取的真实汇总，不是按增量估算。
- **状态／下一步**：通用提示约束已验证，默认自主能力与注文类均未关闭。default-r3及独立fresh已完成，仍证明默认模型未完成同类修复；最终结果见病例222/223。未commit/push。

## 病例222｜default-r3注文目标再次失败与受控对照（2026-11-12）

- **默认与fresh最终证据**：default-r3 attempt=`d091d377386e40c5910a3bd376956b34` completed，readout=`2b7d3e62b93b4e6e8b411e15febafa11`；fresh attempt=`f210749190904574952a0ca4201b1b65` completed，readout=`e9090e2f4b2a48a887e4512a7872d06e`。两者QC0／链接pass，格式与内容比较fail、质量门pending、exam未执行，整书不接受。
- **开发端亲读**：chapter_008共18个DOM块，只有Introduction标题、页眉和注1–16；注17只在chapter_009块4，fresh所称chapter_008末尾另有注17的“重复”细节不成立。chapter_009块2把注94／137／149尾段拼在一起，注181误置章首，EPUB共80个含※块。注58仍有独立碎片，MD/TeX各缺569/583/658/1203四块及SELECTED BIBLIOGRAPHY／INDEX两标题。注80与注81在实际EPUB／MD中完整独立，不误报缺文。
- **受控操作**：在 `case222-default-r3-control-r1` 隔离副本逐字比对原字段，先dry-run再apply，将542/580/625/638/1196与各自续段并回，移除543/581/626/639/1197且无悬空contd，恢复p214–296为 `back_matter.notes` 及英文回目标签。原default-r3、fresh与baseline不变。该对照只证明现有工具可修，绝不是默认模型自主结果。
- **对照边界**：恢复Notes角色后，EPUB页眉481被过滤，MD/TeX后记注释标题1115未发射；由此定位病例223。QC以UTF-8重跑退出0但黄灯，missing_real=7对应默认删除块2／合成1933及本轮五个续段，空章2为旧结构树问题，不能写成QC全绿。

## 病例223｜显式Notes扁平化丢失MD/TeX小节标题（2026-11-12，已窄修）

- **根因**：真实 `unit-probe.json` 显示 `_render_popo_body` 返回NOTES＋六个带标题的注节单元；`stage3_export.py::_extra_units` 只把第一个单元提升为总标题，后续单元仅拼接parts，故Introduction至Concluding Thoughts全部丢失。EPUB不走该扁平化路径，back_00实际含1115标题；问题是MD/TeX单元组装，不是源标题缺失。
- **TDD**：新增 `test_explicit_notes_preserves_each_section_heading_in_md_and_tex`，要求三小节在MD/TeX按源序出现。旧代码明确FAIL：输出只有 `## NOTES` 和注文。首次页脚注夹具另触发延迟归属，已还原生产改动、窄化为文本注文并重新取得RED，未借夹具改其它语义。
- **窄修**：仅显式 `back_matter.notes` 在 `_extra_units` 中为每个非空注节补回其标题为h3，再按原顺序拼接parts；其它后页类型、EPUB、页脚注归属和绑定路径不变。专项12项、导出69项、脚注12项通过。
- **真实对照**：MD/TeX恢复六个Notes小节标题及英文回目标题，missing均为0；修复前后EPUB14个XHTML成员SHA完全不变，`compare-case223-prefix.json` real_loss=0。相对default-r3的6条real_loss逐条保留：页眉过滤、注94并段、注137／167恢复与※清除、中文角色标签改回英文来源标签，不改比较器凑零。
- **完整验证**：`validation-case223/summary.json` 为29文件1104项、11强制链、all_exit_zero=true；初次路径及计数脚本错误均保留并纠正，四个自定义输出65／74／7／11已直接读日志确认。三书缓存管线／QC均0，missing_real=0/0/2；逐项读10／98／43条nav、2／22／14个正文单元及四照片注文，旧结构波动保留。
- **状态**：通用窄能力＋真实对照已验证，**不是default-r3自主修复或注文类闭环**。格式检查仍剩页眉481角色，注181误标标题、p4 footer、印刷目录、零链接、索引与段界继续开放；病例196/197及两本新留出书后续处理。未commit/push。

## 病例224｜Notes页眉与注181来源角色（2026-11-12，样例已修）

- **证据与窄操作**：481的 `source_label=header` 被写成text，导致 `Notes to Introduction` 混入正文；672的注181被写成title并移到章首。病例214同一481为header、672为page_footnote，p233原页顺序为180→181→182。`case224-note-roles-r1` 仅改481.type=header与672.type=page_footnote，保留注文独立目标，先dry-run后apply，未改其它字段。
- **真实产物**：EPUB中注17位于Chapter 1标题前，注181位于180／182之间，`Notes to Introduction` 与※均0命中。三格式missing_blocks／titles均0、脚注198/198，`consistent=true`；相对病例223的EPUB比较real_loss=0。QC退出0但黄灯，missing_real=7与空章2沿用已解释的旧结构问题。
- **边界**：MD/TeX仍有 `Notes to Introduction` 及注180–182的※占位符，角色字段恢复不等于所有表示层语义关闭；零链接、自动章域、长注、源重复、索引和段界继续开放。此次仅改隔离书数据，未改生产代码，未重跑1104项，不能称默认或类闭环。病例196/197后续处理，未commit/push。

## 病例225｜Introduction注1的合法单条尾注绑定（2026-11-12，受控样例）

- **病例196/197分诊结论**：跨章同号候选仍全部medium，自动章域过滤保持Proposed，不实施；长注断run、43个数字开头库存疑点及源OCR重复继续分别挂账。先验证同章合法配对能否用现有显式工具完成，不把结构dry-run当语义正确。
- **原页真值**：主Agent直接读p16与p214页图，p16 Introduction视频段落后是注1，p214 Introduction注1为同一视频链接；marker 41→page_footnote 465，其余696个marker不处理。首次证据对象误用note被 `footnote_bind` 拒绝且零写入，改契约要求的detail后dry-run通过，再apply。
- **实际产物**：EPUB chapter_001的注1在Introduction正文后、target `fn_1`，`See the video at` 全书只命中该章；EPUB／MD各noteref=1、脚注目标=1、dangling=0，MD `[^1]`定义和TeX `\footnote`均读回。三格式missing0、脚注198/198、consistent=true，比较real_loss=0，EPUB validate 14文件／41 nav／0 broken。
- **边界**：这只是**一个经人工页图证明的合法绑定样例**，不是697条自动配对正确，也不消除长注、源重复、跨章错配或默认零链接问题。未改生产代码，未重跑1104项；自动章域与长注识别仍须各自批准，未commit/push。

## 病例226｜p4出版社行与p8印刷目录未送达（2026-11-12，受控样例）

- **来源与根因**：p4 Stage1 idx8为完整footer但Popo p4为0块，default-r3曾把合成块插到错误位置，MD/TeX出现而EPUB缺失后回滚。p8印刷目录含10个条目和页码，`front_matter.toc keep=false`整页排除，自动nav没有页码，不能视为完全重复。主Agent直接读两页原图，并核此前成功候选1933的字段与 `stage1_idx=8、after_id=5` 路径。
- **受控操作**：在病例225副本上先dry-run，按既有 `popo_insert(mode=stage1)` 恢复1933原文，另以 `structure_set(front_matter[3].keep=true)` 恢复目录，未改源字或生产代码。渲染日志明确 `前后页已恢复footer文字(popo): 1块按text渲染`。
- **三格式亲读**：EPUB front_01有出版社行，MD同文在，TeX为 `Princeton University Press $\searrow$ Princeton and Oxford`；front_03含CONTENTS及10条页码，MD/TeX也逐项在。三格式missing0、脚注198/198、consistent=true，prefix real_loss=0；原Introduction注1的EPUB／MD引用与目标仍各1且无悬空。
- **边界**：出版社行与版权同段、目录部分条目连段、THE CHINA MODEL重复及MD/TeX页眉／※占位继续开放。readout=54a8b1e46b4d4f71a1b9123d4635a6c9的格式／链接pass、质量门pending、原草稿比较real_loss=9（3个默认段界差异＋病例222/223已解释6条），exam未执行，整书仍不接受。独立fresh最终结果见病例227，未重跑1104项，未commit/push。

## 病例227｜合法绑定的页图证据在冻结副本失效（2026-11-12，受控修正）

- **fresh反证**：病例226 fresh `c1209a0b3c534d36a83ff8e1aa7f56f5`／readout `8d066de3a78a4f938ea4b486aabef455` 不接受整书，确认p4出版社行和p8目录已恢复，但指出绑定证据 `evidence/page-016.png` 在新副本不存在，形成 `binding_page_evidence_invalid`。同时仍有7个小节、43条contd、美元源字、目次／索引行结构及归属问题，不能把来源样例当整书通过。
- **根因**：原绑定把页图放在run/evidence，`checked_page_evidence`归一为run_dir相对路径；该目录不在冻结书work副本内，prepare新run后文件自然缺失。正确位置应在run_dir内且随冻结复制。
- **受控修正**：病例227从readout冻结副本另起，复制同一p16／p214图像及原SHA，以replace仅重写这一条绑定的证据路径，配对不变。当前质量门无binding_page_evidence_invalid，三格式consistent=true，readout=2ed8a1ef9fad4e0e96c60270a4e56e99。独立fresh已启动，未改生产代码或重跑1104项。
- **第二次fresh反证**：`d696a8e2036b4113adc12baecb578a94`／readout `51e43f92093844389b63bed0f5f2f78c` 又定位 `book/book/work` 多一层，证明 `book/work/...` 相对根写错，前次“无invalid”仅限当次上下文。运行时/readout实际证据根为run/book，病例230改用 `work/<书>/_bca_evidence` 并以run/book验证，readout=885de502e1ef4bacaf4472002b81101c；当前质量门无invalid，独立fresh进行中。
- **并行标题分诊**：7个候选页均为居中斜体小节标题，块已是title，仅level=-1；仅做level=3 dry-run。整树重建dry-run另有18新增／10删除／14移动／1改题，含旧树陈旧与分组合并差异，未apply，未把7个标题写成已修。


## 病例230｜绑定页图在冻结副本的证据根修正（2026-11-12，已复核）

- **现象**：病例226合法单条绑定在独立fresh中出现 `binding_page_evidence_invalid`；病例227先改为 `book/work/...`，第二次fresh又证明 `book/book/work` 多一层。原配对未错，失效的是证据路径。
- **根因与修补**：运行时/readout的证据根是 `run/book`，不是run目录本身；只把同一绑定的证据路径改为 `work/<书>/_bca_evidence`，图像字节、SHA与41→465配对不变。此为隔离书数据修正，不是自动路径生成规则或批量绑定能力。
- **复核**：fresh=`44c2340a75334e1cad2c984d3c72b6f3` completed，readout=`8ff19b0a3d524a8e865ee30ddb33f2b1`；报告无 `binding_page_evidence_invalid`，冻结副本两张页图及SHA可读。`book_accepted=null`，其余质量与内容问题仍开放。
- **状态**：该证据路径样例已复核，**不是整书或脚注类闭环**。未改生产代码，未重跑1104项，未commit/push。

## 病例231｜七个居中斜体小节未进入nav（2026-11-12，受控样例已修）

- **现象与真值**：p57／96／110／120／136／185／190七页均存在居中斜体小节标题，Popo已是title但 `level=-1`，所以nav缺失。逐页直接读图确认，不凭“像标题”全局晋升。
- **受控修补**：只将七块 `level=3`。`structure_rebuild` dry-run的18新增／10删除／14移动／1改题包含既有树陈旧和分组合并差异，先审查内存diff和实际nav再apply，没有把整树dry-run当成可盲批清单。
- **实际产物**：最终nav49条含七个目标小节，三格式missing0、prefix real_loss=0。病例232随后处理同一候选的Notes原编号问题，最终fresh证据见病例232；不虚构病例231另一次fresh。
- **状态**：**这七个隔离样例已修**，默认标题识别／巡检类仍开放。此次只改隔离书数据，未改生产代码，未重跑1104项。

## 病例232｜显式Notes在MD/TeX的※占位与续段错文本（2026-11-12，已窄修，类问题开放）

- **现象**：恢复Notes页眉481与注181角色后，EPUB的※消失，但MD/TeX仍把部分未绑定注文写成※占位，且续段收集与直接渲染共用循环末尾变量，可能给当前注文拼入别的续段。
- **根因与通用窄修**：`stage3_export.py::_extra_units` 只在 `type=notes` 时调用 `_render_popo_body(preserve_notes_order=True)`；`stage3_epub.py::_render_popo_body` 默认false。启用后未绑定注文按源位置和原编号输出；`_note_text_with_continuation(block)` 逐块统一续段，避免复用错误变量。非Notes旧兜底、绑定、普通页脚注和EPUB既有输出不变。
- **TDD**：新增 `test_explicit_notes_preserve_source_numbering_without_placeholder`、`test_non_notes_keeps_orphan_fallback`、`test_explicit_notes_preserves_continuation_text`；专项15项、export69项、footnote12项通过。最终直接读取 `validation-case232/summary.json`：**29文件1107项、11强制链、all_exit_zero=true**，含真实MCP。
- **真实产物**：MD/TeX原编号无※，注83／95／167的跨页续段各并回且只出现一次；EPUB14个XHTML成员SHA完全不变、prefix real_loss=0。三书缓存Stage2和UTF-8 QC均exit0，QC黄灯与第三missing_real=2保留；随后以同一冻结structure重跑三格式，主Agent逐项读最新7／92／42条nav、4／27／15个XHTML章首及四照片注文，普通Notes误切、标题并入正文和索引连段仍开放。证据 `qc-case232-summary.json`、`pipeline-case232-*-r1.log`、`case232-pipeline-read.{json,md}`。
- **最终readout与fresh**：候选readout=`b58141b650774167a2605eed827fba7e`；fresh=`182d786442514454a499b715850886f7` completed，readout=`ee0442e263f24bc2b31598e02965aa5d`。三格式missing0／链接pass，质量门pending_evidence、原草稿比较real_loss=9、exam未执行，整书不接受。合法单条绑定与可携带页图继续有效；fresh建议删除绑定来统一Notes外观，**不采纳**，不以牺牲合法链接换取表面一致。
- **状态与反例**：通用窄能力＋真实对照已验证，**不是默认模型、注文或段界整类闭环**。主Agent读实际DOM又确认MD/TeX的续段合并并未覆盖EPUB raw-pages路径，注83／95／167仍各分两块；文字均在，不称内容丢失。该独立反例转病例233，证据 `case232-fresh-target-read.json`。未commit/push。

## 病例233｜显式Notes续段在EPUB raw-pages与MD/TeX Popo路径不一致（2026-11-12，已复现待窄修）

- **现象**：病例232后，MD/TeX中注83／95／167均已把下一页无号续段并回原注，EPUB `back_00.xhtml` 却仍分别输出两个DOM块。源Popo 568→569、582→583、657→658的contd和文字均可读；整块文字没有丢失，缺的是续段边界。
- **根因定位**：MD/TeX由 `_render_popo_body(preserve_notes_order=True)` 使用 `_note_text_with_continuation`；EPUB显式Notes在generate_epub的body范围之外，走 `_render_pages_html` 的raw-pages保序路径，未走该Popo续段计算。不能用“fresh称主体完整”或三格式文字missing0代替段界验收。
- **下一步**：以这三条真实块建立RED，并加入独立下一注、非Notes和绑定负例；优先复用已核contd身份，不批量清除、猜绑或全局改段界。修改后仍须完整强制链、真书三格式、fresh与亲读。
- **状态**：**已报告并定位路径，尚未实施生产修复或重跑1107项**。其余p4三块来源、目录／索引行结构、43条contd、Notes小节源字、MD/TeX页眉及剩余未绑注文继续开放。


### 病例233候选r2证据与 deferred-target 新反例（2026-11-12，未收口）

- `_merge_verified_raw_note_continuations` 只在显式Notes下按已核Popo contd与原_idx合并渲染视图，源数据不改。首次RED为raw-pages未合并，随后发现r1只修好注95；真实raw视图证明注83／167源类型为ref_text，补同形RED后才纳入，非全局参考文献改型。
- r2实际EPUB注83／95／167均并回且各一次，注84／96／168保持独立；仅back_00.xhtml变化，MD/TeX字节与popo／structure／bindings不变，三格式missing0、链接pass、prefix real_loss=0。29文件1109项含11强制／真实MCP全exit0，三书缓存管线／QC0；最新nav 10／97／46逐项与章首已读，四图注保持。
- fresh=`a8d724106e2f430891c48a6f336242f0`运行中，候选readout=`3075a8376c30445eb8f9a2e6903cbbe6`。期间不热改生产代码。
- **新RED**：`case233-deferred-target-red.log` 证明当前函数会消费 deferred_note_ids={569} 的目标，把已延迟绑定的续段并入前一条未绑定注文，违反绑定路径不变。须在fresh结束后补正式回归、拒绝该合并并复跑完整链和真实三格式；在此之前不宣称病例233完成或注文类收敛。


### 病例233最终守卫与fresh（2026-11-12，窄能力已验，整书不接受）

- deferred target现已拒绝，专项18项全过；`validation-case233-guard/summary.json` 直接读取为29文件1110项、11强制链、all_exit_zero=true，含真实MCP。r3与r2的全部XHTML／MD／TeX一致，注83／95／167各并回一次，注84／96／168独立，合法fn1保持。三书守卫前后三格式字节一致，已读nav 10／97／46、章首与四图注，QC黄灯与第三missing_real=2保留。
- 最终fresh=`1ff1396612214f1ab3c28242b9fd3eb1` completed，readout=`a8af96046ed14ed08ef62d98e615d00f`。格式／链接pass，质量门pending_evidence、原草稿real_loss=8、exam未执行，整书不接受。模型提出“解绑note1”不是本项目已验证语义，**不采纳**，不能把删除合法链接当作修复。病例233只按真实续段改善登记，不宣称默认、注文或段界类闭环。

## 病例234｜p4书名页三个来源块缺失（2026-11-12，受控样例已修，fresh进行中）

- **来源真值**：原PDF p4页图直接显示书名、Political Meritocracy副题和DANIEL A. BELL。Stage1 idx5/6/7完整，原Popo仅有idx8出版社行1933；元数据／封面／别页同文不能抵消该源块缺口。
- **受控操作**：dry-run先证现有工具能力，idx5 `after_id=5`，idx6/7 `before_id=1933`，恢复1934/1935/1936/1933的原顺序，默认text、level=-1，不改源字或猜标题层级。apply的backup=`20261113-055128-f0d0`，源冻结不变。
- **实际产物**：EPUB的p2半书名＋p4书名／副题／作者保持；MD第7–15行与TeX第38–46行均出现两个书名（p2与p4）、副题和作者，出版社行随后。1903块三格式missing0，脚注198/198，prefix real_loss=0，无额外文本差分。候选readout=`8cb98dfd823e499bbf5458ad396f238d`，fresh=`9fd4148964794bae8b572d33b4479ea1`运行中。
- **默认反证**：default-r3实际 `popo_diff_stage1(pages=[1..10])` 已列出p4全部四个stage1_only，却只尝试出版社行，证明默认执行仍漏项。现有popo_insert可修不等于默认来源完整性闭环。
- **状态**：仅数据样例已修，未改生产代码，未重跑1110项；等待独立fresh，默认处置另案，整书与来源类继续开放。


### 病例234 fresh结论与病例235逐块来源守卫（2026-11-12）

- **病例234独立复核**：fresh=`9fd4148964794bae8b572d33b4479ea1`／readout=`7c6ea22b0bc34e929544ffe55c4c61ec` completed，整书不接受。报告某处沿用旧“p4仅出版社行”描述，主Agent直接读样例／fresh／冻结文件均为1923块且p4四块；该回合工具也明确 `popo_count=4、stage1_only=[]`，故该句是模型误报，不能推翻样例。新门禁readout=`e0509c10685848f4a786e1ca566226f4`。
- **病例235根因**：default-r3已用popo_diff看到p4全部四个stage1_only，但担心重复而只尝试出版社行。原门禁只有页级pages_without_popo和页范围检查，没有逐源块身份账目；现有popo_insert能力不等于默认会执行。
- **通用窄修**：`bca/diagnose_tools.py::_source_block_coverage_gate` 仅检查保留front/back页的原始text，接受精确source_id，或同页标题／相邻页注文的精确合并后缀；metadata、别页同文不抵消。封面keep=false、页外正文、非text不触发，只报 `structure_source_block_unaccounted/pending_evidence`，不自动插回或改型。
- **TDD与边界**：缺失源恢复、同页标题／相邻页注文合并后缀两个新回归（继承类共四项）先RED后GREEN。初版夹具的structure补全返回值、0基页码与合法来源身份分别修正，未改断言掩盖。诊断213项全绿；p4缺失候选只报idx5/6/7，恢复后及六个合法合并块不误报。`validation-case235/summary.json` 为29文件1114项、11强制链、全exit0。
- **真书与默认边界**：三书缓存导出与上轮字节一致，nav10/97/46、QC0保持。default-r4 attempt=`e943b5e9334f475d931ee40e81c57719`运行中，默认执行尚待真实事件、三格式与独立复核。**通用检测候选，不是默认修复或来源类闭环**，未commit/push。


## 病例236｜连续after_id插入导致来源逆序（2026-11-12，已窄修，默认复验中）

- **现象**：default-r4 attempt=`e943b5e9334f475d931ee40e81c57719` 自主恢复p4书名／副题／作者／出版社四块，但真实Popo和MD/TeX均为出版社→作者→副题→书名。readout=`7c700214989e4b119a98f5fc5bef5ed8`，整书不接受；diagnose的 `adapter_truncated=true` 使新增来源门是否送达不能凭调用成功推断。
- **根因**：`bca/mutate_tools.py::_insert_build_blocks` 对每项相同 `after_id` 都回到原锚点之后插入，后项因此排到前项之前。文字虽齐，来源阅读顺序反转，覆盖检查不能发现。
- **通用窄修**：相同after锚点沿刚插入的块继续向后排列，保持normalized请求顺序；before_id与嵌套图注／表注的既有 `nested_after` 语义保持。新 `test_insert_after_same_anchor_preserves_normalized_order` 用连续四块得到完整逆序RED，修后GREEN；既有嵌套保序测试仍过。
- **验证**：`validation-case236/summary.json` 为29文件1115项、11强制链、全exit0。以default-r4相同after_id=5恢复idx5–8，实际Popo／MD／TeX为书名→副题→作者→出版社，prefix real_loss=0、source_block_unaccounted=0；readout=`07851366470849e78cfc432264baba39`。旧草稿两个后页标题缺失不是本轮新增。
- **状态**：通用工具能力与真实受控样例已验，独立fresh=`b3c648ddaf15444f8d329cb17f007744`和default-r5=`7ff6a91e31ab431eafe96b9cb7401b11`运行中，默认来源类与整书继续开放。未commit/push。


## 病例237｜来源问题在大报告截断后不可见（2026-11-12，已窄修，默认复验中）

- **现象**：病例235的逐块来源门在原始JSON中正确，但default-r4的 `diagnose` 在607KB报告里把 `quality_gate` 整体替换为 `/quality_gate` 定位符，模型无法看到缺失源块，更不能据此修复。
- **默认反证**：default-r4虽自行恢复四块却逆序；default-r5=`7ff6a91e31ab431eafe96b9cb7401b11`／readout=`c680225a9b6749738331cb9feae2a98c` 只恢复出版社行，另外三块仍未恢复。病例236独立fresh=`b3c648ddaf15444f8d329cb17f007744`／readout=`f8bcc6093bf4477b8eece8c503a353e3` completed，不能把工具或受控样例当成默认闭环。
- **通用窄修**：`diagnose` 新增有界 `source_block_coverage`，包含门禁状态、全部来源问题数、最多32条原问题及 `items_truncated`，不改变原质量门、验收或自动修复语义。超过32条时总数保留，不用沉默截断冒充无遗漏。
- **TDD与真实投影**：`test_source_summary_remains_available_when_gate_is_transport_bounded` 先RED后GREEN，诊断215项全绿；`validation-case237/summary.json` 为29文件1117项、11强制链、全exit0。真实default-r5的原门被省略，摘要仍列出p4 idx5/6/7与处理动作，证据 `case237-default-r5-transport.json`。
- **状态**：传输可见性与默认执行分开。default-r6=`66068d1c487342d483ae1663c6f964ce`运行中，须核模型是否实际使用摘要、三格式与独立fresh，来源类仍开放，未commit/push。


## 病例238｜来源门只在收尾且被“记账化”忽略（2026-11-12，早筛已改，默认复验中）

- **现象**：default-r6 attempt=`66068d1c487342d483ae1663c6f964ce`／readout=`49562efa0a3d46438e1ab966d39b5ee0` 第49步真实收到p4三块缺失，模型却解释为“只需记账”，最终p4为空，MD缺独立副题／作者；又用popo_insert_text恢复而被拒绝。早筛缺席与误用工具并存。
- **通用工作流修补**：`bca_runtime/workflow.txt` 将 `diagnose(include_quality_gate=true)` 放到修复及render_outputs之前；source_block_coverage.total>0时先逐项处理，禁止以“只需记账”、metadata、别页同文或front matter直接由Stage1渲染抵消；分别核EPUB／MD／TeX独立来源行，恢复用popo_insert(mode="stage1")而非popo_insert_text。
- **TDD**：`test_default_workflow_requires_source_gate_before_repairs` 验证缺失、顺序、正确工具与“只需记账”禁止项，先RED后GREEN；运行时37项全绿。`validation-case238/summary.json` 为29文件1118项、11强制链、全exit0。
- **默认验证**：default-r7 attempt=`353f3484a05b4dd18f1fef3552e5f152`第一步已实际调用diagnose(include_quality_gate=true)，证明早筛进入执行路径。是否真正恢复三块及保持顺序仍待事件、三格式与fresh；不宣称来源类闭环，未commit/push。


### 病例238 default-r7默认恢复与独立复核（2026-11-12）

- default-r7 attempt=`353f3484a05b4dd18f1fef3552e5f152`／readout=`3411ff6582a04ded9dee320192b55aae` completed。模型第一步执行来源早筛，随后自主以popo_insert(mode="stage1")、before_id=9恢复p4全部四块；真实Popo／MD／TeX顺序为书名→副题→作者→出版社，readout的source_block_coverage.total=0。此前default-r6的“只需记账”问题不再发生。
- 这证明**默认执行改善**：前置来源门能驱动模型使用现有工具恢复，而不是只能由外层手工插回。病例236的连续after顺序保持未被破坏，模型此次使用before_id=9而非反复after_id=5。
- **边界**：formats因MD/TeX各缺1块＋2个后页标题而fail，原草稿比较real_loss=8，质量门pending_evidence，exam未执行，整书不接受。这不是整书、来源完整性类或两本新留出书的收敛证明。
- 独立fresh=`16600de3ce2744cea5fda2318c17cd64`运行中，待核实际恢复、顺序、内容差分与其他未决后再收口。未commit/push。


### 病例238独立fresh最终结论（2026-11-12，默认执行改善，类问题开放）

- 独立fresh=`16600de3ce2744cea5fda2318c17cd64`／readout=`ade9ce98f4504e95b81719aaba2efe69` completed，确认 `source_block_coverage.total=0` 和p4三块及出版社行的正确相对顺序。默认早筛已驱动真实恢复，不只是提供工具或提示。
- **证据等级**：默认执行改善。模型从固定普通草稿自主完成p4恢复，病例236的插入保序未被破坏，独立fresh确认该事实；这不是只修单一样例。
- **仍未收敛**：formats因MD/TeX各缺1块＋2个后页标题而fail，real_loss=8且独立fresh未逐项归因完，质量门pending，exam未执行，整书不接受。来源完整性类不能据此关闭，两本新留出书仍未授权上传。
- **后续候选**：MD/TeX后页label替代源标题及EPUB合成label与源标题重复，先核unit组装与源字段；不得用统一改名掩盖实际结构问题。未commit/push。


## 病例239｜后页源标题被MD/TeX分类label覆盖（2026-11-13，窄修与fresh已验，类问题开放）

- **现象与根因**：default-r7独立fresh准确指出MD/TeX缺SELECTED BIBLIOGRAPHY／INDEX。真实探针显示两标题在Stage1与Popo为title/level1，`_render_popo_body` 将其作为首单元title/title_display而不写parts；`stage3_export.py::_extra_units` 又无条件把该字段改为中文分类label，导致源标题在两种导出中消失。不是Stage1漏识别，也不与EPUB合成h1＋源h2混为一因。
- **修补点（文件：函数）**：`stage3_export.py::_extra_units` 仅后页非Notes且首单元确有源标题时保留title/title_display；没有源标题仍使用label，front／Notes与EPUB装订不变。失败方向为沿用原label，不向无源标题页猜造标题。
- **RED→GREEN**：`tests/test_stage3_export.py::TestExportBookLang.test_back_matter_source_titles_survive_md_and_tex` 使用真实bibliography/index形状，旧实现实际报 `'参考文献' != 'SELECTED BIBLIOGRAPHY'`；修后新用例、front既有用例、export70项、尾注顺序18项与脚注12项通过。`validation-case239/summary.json` 为29文件1119项、11强制链、全exit0。初版计数脚本不识别四个自定义运行器的输出，已直接读取原日志修正并保留初版汇总；没有将缺失计数伪写成通过。
- **真实对照**：default-r7隔离副本以正式render_outputs重渲，MD两个源标题各一次，TeX章节命令正确，三格式missing0／链接pass，来源摘要total0；全部EPUB正文XHTML字节不变，54条NCX导航语义一致，仅打包时间／随机ID变化；prefix real_loss=0，源structure／Popo不变。候选readout=`fdb281cae4b64bb7892324235c4a5766`。
- **缓存管线与亲读**：首次命令漏传格式参数，只产EPUB，明确不计三格式证据；随后三书均显式 `--format epub,md,tex` 重跑并QC exit0，保留既有黄灯与第三missing_real=2。新产物nav10/97/46逐条、各XHTML章首和四照片注文均已读；普通缓存书的旧结构问题不因本修复关闭。
- **最终fresh**：attempt=`91905f50107b4051980bc25af6716e0b`／readout=`a5d0643c25164037bd5f03d22af14103` completed，后页来源、格式／链接保持通过，来源门total0；整书仍不接受。下一步优先分诊跨页段粘连、尾注多余「※」与零注链，模型报告须逐项核实后才决定通用修补。
- **状态**：通用导出能力及真实对照已验，类问题未收敛。原草稿比较real_loss=8、质量门pending、exam未执行，整书不接受；EPUB中文合成label＋源英文h2另案，其他来源与两本新留出书仍开放。未commit/push。


## 病例240｜混合闭引号导致跨页完整段误并（2026-11-13，窄修与fresh已验，类问题开放）

- **现象与根因**：default-r7派生成品的 `competence.Even`、`making.Given` 将独立段连写。p38–40页图直接证明Even if／Given that均为新缩进段；p156–158另证But the government／If nationalism同型。源块90的弯开双引号在句末变成直双引号＋注号 `"42`，`_has_unclosed_quote` 只计同形弯闭引号，永久断引信号先于完整段末判断，连吞后续块；块342的 `"153` 是第二实例。
- **修补点（文件：函数）**：`stage3_epub.py::_has_unclosed_quote` 仅将句末标点后的直双引号＋1–3位注号计为弯开双引号闭合证据；无注号混合断引、真实contd、普通直引号路径及其他括号／引号语义不变。不修改源字，不按大写起首猜段界，失败方向是少合并。
- **RED→GREEN**：`tests/test_stage3_merge.py::DialogueBoundaryTest.test_mixed_quote_before_note_does_not_swallow_new_paragraphs` 用三段连续输入验证首段和累积段均不合并，旧实现 `_should_merge=True` 精确RED；无注号的未闭合混合引文负例保持合并。修后对话6项与段合并77项全绿；`validation-case240/summary.json` 为29文件1121项、11强制链、全exit0。
- **真实产物**：病例239隔离副本经正式render_outputs，EPUB／MD／TeX的The problem／Even if／Given that各自独立，另一组But the government／If nationalism也恢复；只有chapter_002／004正文XHTML变化，其余为打包时间／随机ID。prefix real_loss=0、源structure／Popo不变，格式／链接pass。候选readout=`d7c9061402af4dd4b55872ceff3756f4`。
- **缓存与亲读**：三书显式三格式缓存管线／QC均exit0，英文与朱书三格式字节保持；第三书也只有chapter_002／004正文段界及打包元数据变化。实际nav10/97/46、章首与四照片注文已读，旧黄灯和第三missing_real=2保留。
- **最终fresh**：attempt=`1adb5d317c4a4d279706d8ec4f3b35d5`／readout=`284219a109a94c3ba082a054d57a36f5` completed，未再将目标跨页误并列作缺陷，paragraph_continuation未报真实断段。p8目次未交付、注文体系未接通及Ch4注45–51合并另案开放。
- **状态**：通用窄能力及真实对照成立，类问题未收敛；原草稿real_loss=8、质量门pending、exam未执行，整书不接受。三位注号「※」与注文身份后续独立分诊，不能据本切片宣称段界类闭环。未commit/push。


## 病例241｜三位注号被加「※」占位符（2026-11-13，窄修与fresh已验，类问题开放）

- **现象与根因**：真实源块588／657／672以 `100.`／`167.`／`181.` 开头，`_fn_marker_of` 均返回None，`_render_page_footnote_html` 增加「※」。根因是 `_FN_MARK` 只接受一、两位数字，不是源缺号，也不是应当改型或绑定的证据。
- **修补点（文件：函数）**：`stage3_epub.py::_FN_MARK` 支持1–3位数字编号，四位仍不识别；显式Notes的 `preserve_source` 原文路径不变，不批量改text型注文、不自动建立绑定。
- **RED→GREEN**：`tests/test_stage3_footnote.py::TestThreeDigitSourceMarker` 对100／167／181先得到None及「※」，修后正确识别；两位、四位和preserve_source负例通过。尾注顺序旧测试3个非Notes分支曾把同缺陷写成「※」预期，已改为正确三位编号，原顺序断言保持。尾注18、段合并77、绑定53通过；`validation-case241/summary.json` 为29文件1123项、11强制链、全exit0。
- **真实对照**：病例240隔离副本正式render_outputs后，EPUB注文「※」83→0，MD／TeX均0，原注号仍在；只有chapter_007正文XHTML变化，prefix real_loss=0、源structure／Popo不变。候选readout=`658ec4a2f4e3474299ec448c3d80b716`，格式／链接pass，原草稿real_loss=8、质量门pending、exam未执行。
- **缓存与亲读**：三书显式三格式缓存管线／QC均exit0，英文与朱书三格式字节保持；第三书仅chapter_009／010的占位符变化，段数不变，去掉「※」后逐段文字一致。实际nav10/97/46、章首与四照片注文已读，旧黄灯和第三missing_real=2保持。
- **最终fresh**：attempt=`2737c2d92fe74213a536850c2b549af6`／readout=`f8b8aff95ed34bd49792fa21c07cba0e` completed，明确确认「※」前缀清理、来源门total0；整书仍不接受。p8目次排除、前页角色、EPUB索引行结构与注文链接另案开放。
- **状态**：通用显示层窄能力与真实对照成立；整书、注文身份、剩余合并与来源排除类不因此收敛，两本新留出书仍未授权上传。未commit/push。


## 病例242｜p8印刷目次被keep=false排除（2026-11-13，隔离数据样例与fresh已验，类问题开放）

- **现象与根因**：p8原页显示CONTENTS及10条目录，含ix／1／14／63／110／151／179／199／283／307页码；11个Popo块完整。自动nav不含印刷页码，不能视为等价替代。`front_matter[3].keep=false` 使该页三格式都不输出，且检查器将排除项不计入missing。
- **处置（隔离数据，无生产代码）**：以 `structure_set` 仅将 `front_matter[3].keep` 从false改true，dry-run确认单字段后apply、正式render_outputs。未批量保留目次，不修改其他front/back角色，不调整结构语义或代码。
- **真实产物**：EPUB新增front_03，含CONTENTS、全部目录及页码；MD／TeX同样实际读回。nav54→55，prefix real_loss=0；除该开关外structure逐字段一致、Popo字节不变。候选readout=`a551ff74ee3341329b54e4fc9c7febb4`，格式／链接pass，原草稿real_loss=8、质量门pending、exam未执行。
- **最终fresh**：attempt=`78b20ac2d4524747864e3db3e70d0999`／readout=`0a63fbd975a146c2a5a8ac39d090a5e8` completed，确认p8目次与页码送达、nav55、0断链；整书仍不接受，优先根因为Notes无编号续段错位与注文截断。章域Proposed不实施，不整树重建或批量绑定。
- **边界**：EPUB部分目录条目仍合并成段，合成中文label、前页角色、注文身份／链接及段界另案。此次无生产改动，未重跑病例241的1123项；仅称该样例恢复，不称默认、目录类或整书收敛。未commit/push。


## 病例243｜无号跨页注文续段错位与大写守卫（2026-11-13，窄修与fresh已验，类问题开放）

- **现象与根因**：注58／83／95／167的续段被上提到注文标题之后，部分相邻段互拼，原注截断。p221–225原页证明542→543、568→569、582→583、657→658是同注，但这些 `page_footnote.contd=-1`，无号text被当作普通正文。另一个独立问题是 `_footnote_contd_continuations` 即便有声明和未完前注，也一律拒绝大写续段。
- **修补点（文件：函数）**：仅源注有未闭合引号时允许大写续段；仍要求已有contd、相邻跨页目标及原合并判据。直接删除大写守卫被既有“独立大写段不得吞并”RED否决后收窄，未推广到普通段、未声明候选或绑定。隔离副本仅用popo_update补四条contd，不改型、不删块、不重建tree。
- **RED→GREEN**：真实形状 `Political Meritocracy and Direct` + `Democracy…` 旧实现把续段留在原注前正文，修后进入原注；完整前注＋独立大写段负例通过。初版夹具页码越过辅助函数范围已纠正，真实RED保留。脚注16／尾注18／段合并77通过；`validation-case243/summary.json` 为29文件1125项、11强制链、全exit0。
- **真实对照**：四条注文三格式各恢复一次，只有chapter_007正文XHTML变化。原草稿real_loss=8→4；prefix仍有3项由续段归位触发的差异，未写成0。候选readout=`dc5c2652cb564653ba3dbe201a4755d4`，格式／链接pass，质量门pending、exam未执行。
- **缓存与亲读**：三书显式三格式缓存管线／QC0，英文与朱书三格式字节不变；第三书消费原草稿已有contd的大写续段，源542／638引号未闭合均直接核实。实际nav10/97/46、章首与四照片注文已读，旧黄灯及第三missing_real=2保持。
- **最终fresh**：attempt=`5d15a89d226d46b5a087ce1f4840e022`／readout=`985dcf04c79848c291205549ca5ab343` completed，未再把四条目标续段列为截断缺陷；整书仍不接受。Introduction注17位置、其他续段、注文绑定及章域Proposed继续开放。
- **状态**：通用窄能力与四个受控样例成立，不称整书或注文类闭环。后续按p216原页恢复显式Notes范围，不实施自动过滤或整树重建。未commit/push。


## 病例244｜显式Notes范围与ref_text注文身份（2026-11-13，窄修与fresh已验，类问题开放）

- **现象与根因**：Introduction注17被置于Chapter1注文标题之后；p216原页直接证明原书顺序相反。p214–296是独立尾注区、p297空白，但结构没有显式Notes范围。隔离副本仅在 `back_matter` 前插入 `type=notes,label=NOTES,page_start=214,page_end=297,keep=true`，原书目／索引原样保留，Popo与病例243四个contd不变，不实施章域自动过滤或整树重建。
- **附加独立缺口**：定点复核注83／167虽已独立成段且续文完整，但从 `p.footnote` 降为普通p。raw `ref_text` 可参与已核续段合并，却不被 `_prefer_popo_page_types` 接受，导致Popo的page_footnote显示身份未同步。
- **修补点（文件：函数）**：`_prefer_popo_page_types` 允许raw `ref_text` 与已核page_footnote对齐，不匹配ref_text仍不动作；不改源JSON、普通参考文献、绑定或普通段。
- **RED→GREEN**：新 `test_ref_text_note_keeps_footnote_type_through_raw_merge` 旧实现保留ref_text而失败，修后映射并输出独立 `p.footnote` 及续文；不匹配ref_text负例不动作。尾注19／前页24／脚注16通过；`validation-case244/summary.json` 为29文件1126项、11强制链、全exit0。
- **真实对照**：注17在Chapter1注文标题前；58／83／95／167各自独立p.footnote、续文完整且各一次。prefix real_loss=0；最终readout=`30d5022650554908b6ee68d605a3d4b2`。Notes小节nav49（原55）是显式后页路径的当前边界，原草稿real_loss=5、质量门pending、exam未执行，整书不接受。
- **缓存与亲读**：三书显式三格式缓存管线／QC0且与上轮字节一致，旧黄灯和第三missing_real=2保持；实际nav10/97/46、章首与四照片注文已读。
- **最终fresh**：attempt=`73a7b2a918614bc796c53ad0128e1bee`／readout=`88686cfb5ed94f83b00955c29cf0c5c5` completed，确认Notes注节顺序正确、无已证来源缺文；注文链接、质量门及其他角色继续开放，整书不接受。
- **状态**：显式范围与显示映射有真实对照；其他续段、注文绑定、章域Proposed与整书继续开放，不称类闭环。未commit/push。


## 病例245｜显式索引换行在EPUB显示中折叠（2026-11-13，窄修与fresh已验，类问题开放）

- **现象与根因**：p322原页逐条索引在EPUB视觉中粘连。raw `text` 与XHTML实际都保留 `\n`，但普通HTML段落折叠空白；不是源文缺字，也不应按逗号猜条目。
- **修补点（文件：函数）**：`stage3_epub.py::_render_pages_html` 与 `_render_pages_html_bound` 仅当显式 `back_matter.type=index` 时，为含原始换行的raw文本段加 `p.index-lines`；`DEFAULT_CSS` 使用 `white-space: pre-line`。不改书目、普通正文、绑定或MD/TeX。
- **RED→GREEN**：`tests/test_stage3_front_page_filter.py::IndexLineBreakTest` 旧实现只有普通 `<p>` 且缺少样式，修后索引类与CSS存在；`bibliography` 负例原输出不变。前页25／尾注19／导出70通过；`validation-case245/summary.json` 为29文件1127项、11强制链、全exit0。
- **真实对照**：病例244冻结副本实际30个index-lines段及CSS，Notes和四条续段保持，MD/TeX与源JSON逐字节不变，prefix real_loss=0；候选readout=`7ce721d82fa64587afce7475c20e7dc5`。CSS像素效果未执行，原草稿real_loss=5、质量门pending、exam未执行，整书不接受。
- **缓存与亲读**：三书显式三格式缓存管线／QC0，英文与朱书内容不变，第三书仅索引XHTML／CSS变化；实际nav10/97/46、章首与四照片注文已读，旧黄灯和第三missing_real=2保持。
- **最终fresh**：attempt=`eb93a5ae5d2a4fb1831af83b41ba4a78`／readout=`1d88e4302fa8411691b55507b0bdb5e3` completed，未再报告索引条目粘连这一新问题；整书仍不接受。注文链接、章域和其他角色继续开放。
- **状态**：通用显示窄能力与真实对照成立，CSS像素效果未执行，不称整书或段界类闭环。未commit/push。


## 病例246｜Introduction注1单条合法绑定（2026-11-13，隔离数据样例已验，fresh进行中）

- **证据与边界**：p16原页的同一视频叙述与p214 Introduction注1视频链接直接一一对应，仅绑定marker块41→注文465。其他三个同号候选与另外696个marker不动，不按编号批量配对，不实施章域自动过滤。
- **受控操作**：页图保存在work内 `_bca_evidence/note1/page_p214.png`，记录实际SHA。最初按错误假设读取work外返回目录导致取不到文件，未写入；复制真实页图进work后重新取SHA，dry-run确认唯一绑定，再apply。未绕过证据校验，未改生产代码。
- **真实产物**：Introduction正文noteref与 `fn_1` 目标同页，注文只出现一次；原Notes位置不再重复。EPUB／MD各1引用1目标0悬空，TeX有对应内联footnote，prefix real_loss=0；候选readout=`ef563c00f3694bfcaa6193a80bcfcbb8`。
- **独立fresh**：attempt=`db9964e183304d478661af9000ead299`／readout=`fba3f377d23e42ab9e2f9e54ea54c3f5` completed，整书不接受。模型建议撤销绑定，不采纳：合法绑定把注文置于marker所在单元一次，并非丢注或必须使Notes外观统一。报告同时证明页图路径 `_bca_evidence/note1/page_p214.png` 在冻结上下文无效，另立病例248。
- **状态**：已有工具在显式Notes下消费合法绑定的单一样例，不是自动配对、章域或整书闭环。未重跑病例245的1127项链；其他注文与两本新留出书仍开放。未commit/push。


## 病例247｜p14独立半书名页被并入致谢（2026-11-13，隔离数据样例已验）

- **现象与证据**：p14原页仅有居中的 `THE CHINA MODEL`，不是致谢末段。原块39却是 `type=text,level=-1`，落在ACKNOWLEDGMENTS尾部。直接在隔离副本改为 `type=title,level=1`，文字及其它块不变，不猜全书半书名规则，不整树重建。
- **实际产物**：独立半书名页为 `chapter_001.xhtml`，Introduction随后为 `chapter_002.xhtml`；nav49→50，致谢末尾不再含该书名，原单条注文链接保持。prefix real_loss=0；候选readout=`4aac84b35224491f9efcf6c82030edf6`。
- **状态**：仅单页角色样例已验，未改生产代码，未重跑病例245的1127项链；无独立fresh，由病例248最终fresh覆盖，不能倒填为独立复核。整书与标题角色类不因此闭环。


## 病例248｜合法绑定的页图证据在冻结副本不可解析（2026-11-13，路径样例与fresh已验）

- **根因**：`bca/evidence.py::_resolve_inside_run_dir` 与 `bca_runtime/readout.py` 均以run内 `book` 为证据根。原绑定写裸 `_bca_evidence/...`，实际文件却在 `work/<书>/_bca_evidence/...`。首次CLI误把整个run当根，第二次又多加 `book/` 前缀，均被证据校验拒绝且零写入；不是绕过校验或解绑的理由。
- **处置**：以run/book为上下文，dry-run确认 `ok=true,dry_run=true,written=false,merged_total=1` 后apply，仅将path改为 `work/<书>/_bca_evidence/note1/page_p214.png`。配对41→465、证据SHA、其它绑定字段、structure和Popo均不变。候选readout=`64942c3ec3e74a0dbb44c7239216503b`。
- **实际三格式与冻结**：EPUB／MD各1引用1目标0悬空，TeX内联脚注存在；视频注文全书只一次，原Notes不重复。`footnote_audit(products)` 无 `binding_page_evidence_invalid`；由冻结副本新建run后同样为0，SHA=`579533b9a8ddb0bfa26a77d6fb7bc22f0c7c91444ce591787945b4e3858670c2`。p14／Introduction／致谢顺序和30个index-lines保持，prefix real_loss=0。
- **最终fresh**：attempt=`bdd051274a594da690f1724100e39eef`／readout=`252a0a620a0f43bb974672aabeff4508` completed，确认p14独立页、nav50和证据可携带性；QC0、格式／链接pass，质量门pending、原草稿real_loss=5、exam未执行，整书不接受。再次出现的解绑建议不采纳；索引CSS像素效果仍未独立执行，不能把模型对旧粘连的描述当成新证。
- **状态**：隔离路径样例及fresh已验，未改生产代码，未重跑1127项链，不是自动绑定或整书闭环。下一项分诊病例249：源 `$^{111}$／$^{113}$／$^{124}$` 同时逃过Stage2候选筛选和Stage3三位上标守卫；136→137另有错误显式contd，须分别写正反例，不能全局推翻contd或裸数字。未commit/push。


## 病例249｜三位注号导致候选续段与跨页巨段（2026-11-13，窄修已验，fresh进行中）

- **现象与根因链**：chapter003存在4044／9099字段。p58／59／62原页证明But China、No matter、More commonly为独立段；源 `$^{111}$／$^{113}$／$^{124}$` 是显式上标，不是裸数字。`_NUMERIC_SUP_END` 只接受1–2位，`popo.inference.merge_rules` 又没有完整句末注号判据，Stage2仍把完整段送入续段候选，Stage3继续误并。
- **修补点（文件：函数）**：`stage3_epub.py::_NUMERIC_SUP_END` 支持1–3位；`popo/inference.py::merge_rules` 对完整句末的LaTeX／HTML三位注号不产候选。普通数字、公式和四位注号不识别；显式contd不全局推翻。错误 `136.contd=137` 仅凭p58原页清理，文字、structure、binding与其他声明不变。
- **RED→GREEN**：Stage2夹具两次字段错误均保留，修后实际返回两个候选形成有效RED；Stage3的LaTeX／HTML／MathML三形态均真实误并后转GREEN。convert62、merge79、vlm11全绿。首次验证29进程exit0但漏识别 `65 过 / 0 挂` 与 `7 过 / 0 挂`，保留初版汇总；修正计数并复跑后 `validation-case249/summary.json` 为29文件1129项、11强制链、全exit0、missing_test_counts=[]。
- **真实对照**：仅守卫时No matter／More commonly恢复，But China仍受显式声明影响；干跑确认仅清136.contd后重渲，EPUB／MD／TeX的So again／But China／No matter／More commonly各自独立，prefix real_loss=0。候选readout=`eabf70f817e742c8bd1fec314e2db1e0`；QC0／格式／链接pass，质量门pending、原草稿real_loss=5、exam未执行，整书不接受。
- **缓存与亲读**：三书显式三格式管线／QC0，nav7/105/46、章首与四照片注文已读。第三书42条旧contd命中新守卫，另22删除／12新增是模型变化，不全算收益；英文15、朱书2条删除不是该形态。朱书real_loss=0；英文3个“补充前页”与第三书4个中文分类标签差异来自结构版本，`content_preserved=false`保留，不能伪写零。
- **最终fresh**：attempt=`c1af7f5364b843689e3ac2319fcb648a`／readout=`c7cc0ff1d4f346b1b488bf87224fd76e` completed，QC0、nav50、格式／链接pass，质量门pending、原草稿real_loss=5、exam未执行，整书不接受。fresh另证note68／80断段、其他段界与标题角色问题；主Agent直接读MD／TeX确认这两条注文已并回一次，故断段仅限EPUB raw Notes路径，不采纳“三格式均断段”的模型描述。raw合并的 `_footnote_contd_continuations` 与raw源类型只收page_footnote，真实text编号注文被排除；下一轮仅在显式Notes范围内处理，不全局改型或批量绑定。
- **原草稿差异归因**：前三项含美元表示恢复或长段拆分，续文均另在现成品定位；Notes to Introduction是运行头／旧标签差异，不发射；另一项原始粘连的Cities／Journal片段分别存在。`content_preserved=false`保留，未因片段存在改写为通过。
- **状态**：通用窄能力及真实对照成立，默认段界类与整书不因此闭环；fresh关于解绑、批量改注文类型和整树重建的建议不采纳。未commit/push。


## 病例250｜显式Notes的text编号注文续段（2026-11-13，窄修已验，fresh进行中）

- **现象与根因链**：note68（p239→240）与note80（p294→295）在EPUB raw Notes各断成两段，MD／TeX却已经各并回一次，不能写成三格式共同缺陷。`_footnote_contd_continuations` 只接受page_footnote源注，raw源类型也排除text；两条真实编号注文在Popo恰为text。note80另因目标United States大写起首且源注没有未闭合引号而被拒绝，即使源句以定冠词the结束。
- **修补点（文件：函数）**：`_merge_verified_raw_note_continuations` 调用 `_footnote_contd_continuations(...,allow_numbered_text=True)`，只在显式Notes内允许带真实编号的text源注；原contd、相邻页、merge_rules、原_idx和deferred守卫保持。raw源text仅与同型Popo注文对齐，不改源JSON。大写续句新增句末定冠词the的窄许可；其他大写独立段仍拒绝。
- **RED→GREEN**：真实68形状先得到两个独立p，修后 `poorer backgrounds` 一次；无编号text和deferred target保持不合并。80形状随后仍断段，新增定冠词RED后 `in the United States` 一次；普通非终止源句＋大写独立段不合并，`_footnote_contd_continuations` 默认行为不变。endnote22、footnote16、export70、front25通过；最终 `validation-case250/summary.json` 为29文件1132项、11强制链、全exit0、missing0。
- **真实产物**：p239／240与p294／295原页直接证明同注跨页续句。两条注文在EPUB各并回一次，下一注69／81保持独立；structure、Popo、bindings字节不变，MD／TeX与病例249逐字节一致，prefix real_loss=0。候选readout=`b68adbc110a34260905b87f1fed17c0d`，QC0／格式／链接pass，质量门pending、原草稿real_loss=5、exam未执行，整书不接受。
- **缓存与亲读**：三书最终显式三格式管线／QC0，nav10/97/44与各XHTML章首、四照片注文已读。第三书仍有Notes／后页角色问题。缓存比较英文0、朱书0、第三书2项：Dedication标签变中文、已知粘连注文的Cities／Journal片段仍在back_00；`content_preserved=false`保留，不写成正文丢失或清零。
- **最终fresh**：attempt=`f7791d3142704e6e96c06c05ab392873`／readout=`a6a1603e2d344063968a1631df39b30c` completed，QC0、nav50、格式／链接pass，质量门pending、原草稿real_loss=5、exam未执行，整书不接受。报告未点名逐条复核note68／80，故这两条修复只按主Agent实际DOM与单测证据验收，不把fresh沉默写成独立确认。其余16处contd、标题角色、索引与注文链接仍开放。
- **状态**：通用raw窄能力与真实对照成立，默认注文、段界和整书不因此闭环。解绑、批量改型及整树重建建议不采纳；下一项只研究raw副标题已完整包含在前一标题中的重复显示，不按标题文本全局去重。未commit/push。


## 病例251｜显式Notes的合并标题与raw副标题重复（2026-11-13，窄修已验，fresh进行中）

- **现象与根因链**：EPUB `back_00` 在 `CHAPTER 1 Is Democracy…`／`CHAPTER 2 On the Selection…` 后又各输出一次副标题p，MD／TeX没有此重复。p216原页证明Chapter 1与副标题是同一标题单元；Stage1是1038／1039两个text_level=2块，Popo483合并为完整标题，`_prefer_popo_page_content` 对齐标题后raw仍另发副标题。不是需要整树重建或删除正文块的问题。
- **修补点（文件：函数）**：新增 `_suppress_merged_note_heading_lines` 并在显式Notes raw路径调用。只有前一title已完整包含下一text行的归一化后缀，且该行 `_idx` 没有独立Popo来源时跳过重复显示；完整标题文字保留。不同文本、独立来源、非Notes均不动作，源JSON和tree不改。
- **RED→GREEN**：原实现得到完整标题＋副标题两次；修后只保留一个h3。独立来源、不同文本和非Notes负例保持；endnote24、footnote16、export70、front25通过。`validation-case251/summary.json` 为29文件1134项、11强制链、全exit0、missing0。
- **真实对照**：两章各保留一个完整h3，note68／80仍各一次，下一注与全部源文字保持；structure、Popo、bindings字节不变，MD／TeX与病例250一致，prefix real_loss=0。候选readout=`ba000ce8e3104c21ada7647bb17a7296`，QC0／格式／链接pass，质量门pending、原草稿real_loss=5、exam未执行，整书不接受。
- **缓存与亲读**：三书最终显式三格式管线／QC0，实际nav7/98/42、章首及四照片注文已读。英文比较3个“补充前页”、第三书5个分类标签差异均来自结构版本，非标签real_loss为空；朱书为0，比较false仍保留，不宣称默认结构或标签收敛。
- **最终fresh**：attempt=`d5c2a05136ed493d9ae2657bff55a9c2`／readout=`6d107e1f61ee44a6925045095343aa3e` completed，p216被独立确认合并为一个标题，QC0、nav50、格式／链接pass，质量门pending、原草稿real_loss=5、exam未执行，整书不接受。注1、其余注文类型／配对、其他段界和角色仍开放，fresh的解绑与整树重建建议不采纳。
- **状态**：通用raw去重能力与真实对照成立，默认标题、注文与整书不因此闭环。下一步仅评估Chapter2注1的单块text→page_footnote与一条直接来源绑定，不实施自动章域过滤、批量改型或批量绑定。未commit/push。


## 病例252｜Chapter2注1的单块角色与单条绑定（2026-11-13，隔离数据样例已验，fresh进行中）

- **来源证据**：p78原页的Chapter2正文注1在块176，p233 Chapter2注1为块676 `1. Cited in International Herald Tribune…`，不是Introduction注1或其他章同号候选。块676原是text，dry-run仅改 `type=page_footnote`，首号1与全文不变；守卫允许text纠正为page_footnote，禁止把既有page_footnote改走。
- **错误与校验**：首次误将marker定位177，被工具拒绝，因为177实际为注3，零新增绑定。`footnote_inventory` 与原文共同证明176才有marker1。修正后dry-run为 `merged_total=2,added=1,unbound_total=695`，保留既有41→465，replace=false。
- **真实三格式**：EPUB／MD各2引用2目标0悬空，TeX两处内联footnote。第二章注文为 `fn_3`，全文仅一次；初版核查误设fn_2且转义计数错，后以真实fn_3和 `chr(92)+"footnote{"` 复核。`footnote_audit(products)` 无binding_page_evidence_invalid；类型纠正后notes_total=200，referenced=2，unreferenced=198，原其他注文不动。
- **来源与守恒**：structure字节不变，Popo仅676.type改变，旧绑定原样保留；prefix real_loss=0。候选readout=`cf3fc1de6a4440e5b51ae5dff6f002ce`，QC0、nav50、格式／链接pass，质量门pending、原草稿real_loss=5、exam未执行，整书不接受。
- **最终fresh**：attempt=`77bc7335d406443f8f40632144b6500e`／readout=`b7857621a1ea4ffeaf4f05e2b0599109` completed，QC0、nav50、格式／链接pass，质量门pending、原草稿real_loss=5、exam未执行，整书不接受。模型对MD／TeX的脚注数量有低估，主Agent实际审计与原文均确认2个引用／目标和2处内联footnote，不采纳其数量描述；解绑、批量改型和整树重建建议不采纳。
- **状态**：这是现有工具可纠正单条text注文并绑定的样例，不是自动配对、章域过滤、批量改型或整书闭环。未改生产代码，未重跑病例251的1134项链；其余695个marker与两本新留出书仍开放。下一步仅用aggressive源字通道恢复p54的 `$2` 与p333索引的 `240`、`m`，不批量扫改。未commit/push。


## 病例253｜两处源块三处OCR漏字与同块全文更新覆盖（2026-11-13，样例与fresh已验）

- **源字证据**：p54原页为 `living on less than $2 per day`；p333为 `112, 240–41n7` 与 `to seem authentic`。OCR分别为块126漏 `$`、块1929漏 `, 240` 和 `m`。仅按现有 `source_text_correction=true + aggressive` 逐块恢复，其他美元符、装饰符与索引行不改。
- **失败根因（辅助生成器，不是工具回写）**：初版把同一1929块的两处修改分别用原始全文生成，后一编辑覆盖前一恢复的 `240`，产生EPUB／MD旧索引串与 `formats.consistent=false`。trace确认工具按最后全文值持久化，未发生render回写或乱改快照。修正为同块一次合并更新，并从病例252冻结原样另起r2，不覆盖失败副本。
- **实际验证**：两次dry-run→apply（后者为合并参数）均记录证据，r2的Popo只有126／1929两个content差异；三处恢复均在EPUB／MD／TeX读到，TeX为 `112, 240--41n7`，索引30个pre-line段保持，绑定与structure不变。prefix `real_loss=1`，保留为索引更正，不伪写0。readout=`cd5958ab30ea4f6bb18fa446d8b3ff62`；QC0／nav50／链接pass，质量门pending、原草稿real_loss=6、exam未执行，整书不接受。
- **检查器边界**：当时 `formats.consistent=false` 仅MD块126一条且文字在；随后直接探针证实为货币被误作数学区的清洗假阴性，不是段合并（病例254）；TeX的 `--` 为en dash，不是缺字。初版错误apply保留作反例，诊断probe目录已清理。`bca/mutate_tools.py` 与 `bca/README.md` 的旧“编号注文不得改型”文案已对齐实际：既有page_footnote不得改走，text编号注文可保留首号纠正为page_footnote；mutate106项通过。
- **独立复核**：fresh=`ef1439ae760f4fe39b083fad692dbfa1`／readout=`2f1205198a314a47841317e730d823cd` completed，整书不接受。报告提出16条contd候选并实际亲读p54一条，其余不据此批量清除；绑定单元位置争议不通过解绑掩盖。后续直接探针证明MD块126是 `_clean_md` 将 `$50 million` 至 `$2 per day` 之间的正文误作数学区删除，不是段合并，另立病例254。
- **状态**：仅两块三处源字恢复样例，非OCR类、索引类、默认流程或整书闭环。未改生产语义，未重跑病例251的1134项链；未commit/push。



## 病例254｜货币被误作数学区导致MD文本覆盖假缺失（2026-11-13，窄修与fresh已验）

- **现象与根因链**：病例253的MD块126被报缺失，实际MD第266行完整存在。前段 `$50 million` 与后段 `$2 per day` 被 `_MATH_SEG_RE` 作为一对公式定界符，之间正文被 `_clean_md` 删除；不是段合并、render或工具回写。
- **修补点（文件：函数）**：`bca/format_tools.py::_clean_md` 在两轮数学清理前以占位符保护货币 `$`，完成后恢复。仅接受数字后紧跟真实证据中的 `million`、`billion`、`in`、`per day`、`a year/month` 或 `, compared`；`$2x^2+3x$` 等公式仍删除，无证据的新单位不猜。源文、三格式发射与绑定不变。
- **RED→GREEN**：两个货币回归旧代码均实际失败，修后68项格式测试全通过，公式负例与真实缺文测试保持。发现文件中部 `unittest.main()` 使16个旧测试未执行，移入口到末尾并补齐一个旧测试的normalize命名空间；最终 `validation-case254/summary.json` 为29文件1152项、11强制链、全exit0、missing0。多出的18项为16个旧测试加2个新回归。
- **真实对照**：原r2与隔离重渲候选的三格式均1908块missing0、标题0、脚注199／199、来源摘要total0。候选MD／TeX和全部XHTML与r2逐字节一致，structure／Popo／bindings不变，三处源字恢复与30个索引段保持，prefix real_loss=1保留。候选readout=`0ea35dce13cc4762ab4806925ab8c08b`；质量门pending、原草稿real_loss=6、exam未执行，整书不接受。
- **缓存与亲读**：三书显式三格式缓存管线／QC0，实际nav10/119/44及各XHTML章首已读，四照片注文各一次且MD／TeX在。英文／朱书real_loss0，第三书2项为 `Copyright page`／`Dedication` 分类标签变中文，false保留；普通Stage2结构波动不归本检查器。正确 `run/book` 根下两条绑定证据有效、EPUB／MD各2引用2目标0悬空；一次误传整个run的审计路径错误不改绑定。
- **状态**：通用只读检查器窄修及真实对照成立，非默认BCA、注文或整书闭环。独立fresh=`b49c59c3d1d34f97a3fd29f52ea9f682`／readout=`c5f4d77f4347480ea47ff38a6fea97cc` completed，独立确认三格式各1908块覆盖、脚注199／199及 `consistent=true`；整书不接受，绑定位置争议、16条contd候选、空框未全核、TeX未编译与exam未执行保留，不批量改型、解绑或整树重建，未commit/push。



## 病例255｜默认尾注候选全部跨章与text目标不可绑（2026-11-13，只读分诊）

- **现象**：当前697个marker只有2条合法绑定。默认candidates的183个marker形成424条候选，全部medium；工具另报512个无候选，不能据此把183当作同章可绑数量。
- **根因分诊**：显式Notes的24个注节均为 `book_end`，没有章域归属，最近页距主导配对。按现有title块序归一并排除大小写／冒号差异后，424条全部跨章（Chapter3／4／结语33／128／263），其中206个目标为text_run；默认endnote183条也全部跨章。400页诊断695个未绑marker全部medium，仅176同章、519跨章，不能扩大默认距离。
- **零候选并非一类**：191个同章page_footnote但超60页（Introduction16、Chapter1 175）；305个同章text_run（Chapter2 174、Chapter3 131）；16个同章无精确注文（Chapter2 7、Chapter3 9）。最后一类继续与病例197的长注run／角色问题分开，不能用别章同号注补齐。
- **原页与写入边界**：p156 Chapter3注号148与p229 Chapter1注148内容不同，跨章错配直证；p78正文注2与p233 Chapter2注2一一对应，677为text。`386→693` 的text_run dry-run被整批拒绝且未写入，说明只读候选可能含不可渲染目标，candidate_available不等于可绑。
- **证据与处置**：`case255-note-triage/{inventory,candidates,endnote,endnote-distance400,summary,source-pages,text-target-dry-run}.json` 及四张原页。只修正 `bca/footnote_tools.py` 的候选说明；未改匹配、结构、注文类型或bindings，未重跑病例254的1152项链、未启动新模型。自动章域过滤仍Proposed未实施，下一步先处理不依赖该新语义的contd／角色根因。
- **状态**：只读分诊完成，不是注文类、默认BCA或整书闭环。未commit/push。



## 病例256｜跨页续写模型回写绕过候选关系（2026-11-13，窄修与fresh已验）

- **现象与根因链**：旧副本有16条 `unsupported`；当前普通管线不再复现这些旧声明，但另有4条跨页完整句误声明（124→125、181→182、290→291、358→359）。直接探针证明这些关系被 `merge_rules` 拒绝，旧 `_contd_pair_indices` 却只检查索引范围便采纳，形成“候选筛选拒绝、模型回写接受”的缺口。多数源／目标x0相同，不能按缩进猜。
- **修补点（文件：函数）**：`popo/inference.py::_contd_candidate_pairs` 复用原候选遍历和顺序并返回源→目标关系；`stage2_hybrid.py::_contd_pair_indices` 仅前向pair要求属于该关系。短且未终止的续写、backwards/self旧行为保留；原 `merge_rules`、prompt、结构树、绑定及渲染合并不变。
- **RED→GREEN**：跨页完整句与同页数字上标两个真实形状均先被旧实现写成 `[2,-1]`。初版另暴露3个短句兼容失败，保留短且未终止的例外；随后一次source解包前读取导致 `UnboundLocalError`，修正参数取值顺序。最终convert64项全绿；`validation-case256/summary.json` 为29文件1152项、11强制链、全exit0、missing0，convert不计入这29文件。
- **真实对照**：四个 `new_guard_accepted` 均为null；新普通管线 `unsupported=0`，另有5条note_continuation与1条注文被动blocked另案。原页p52→53与p54的 `In any case` 为新段；三格式实际读回 `The influence of money…` 为独立下一段。旧副本16条不自动清洗，`90What…` 等其他段界不粉饰。
- **缓存与亲读**：三书显式三格式缓存管线／QC0，实际nav10/108/46及各XHTML章首已读，四照片注文各一次且MD／TeX在。英文／朱书real_loss0；第三书7个分类标签差异，false保留，Notes子导航与结构波动不归本守卫。
- **最终fresh与边界**：候选readout=`725d46e59ba343d3a8bd4d47fcd0c346`，source_block_coverage.total=3、TeX缺块295、formats false、质量门pending、原草稿real_loss=6、exam未执行。fresh=`e554bc9d60b6430bb038684015a3bf5d`／readout=`c8a6803972c54872a48bc8f0685e04ec` completed，未再把目标跨页误并列为缺陷，但独立报告p4来源、注文错序与TeX损伤，整书不接受；fresh未逐项点名目标段界，以实际DOM和单测为证。巡检文案同步后contd_chain94项与scan_tools67项通过。
- **状态**：通用模型回写窄守卫与真实对照成立，非默认BCA、段界类或整书闭环。自动章域方案仍Proposed，未commit/push。



## 病例257｜货币反转义、注号伪数学与TeX覆盖误报（2026-11-13，窄修与fresh已验）

- **现象与根因链**：Stage1与Popo块295含 `\$`，不是TeX单独制造。`_unescape_md` 因 `$^{59}$` 整段放弃；`_mathmlify` 对金额区间产生伪数学；覆盖needle选中 `$1,600…$130 million` 之间的文字并被清洗，误报整段缺失。实际TeX第574行完整存在，须区分可见转义损伤与检查假阴性。
- **修补点（文件：函数）**：`popo/convert.py::_unescape_md` 仅排除显式上标记号后判断真实数学区，数字前 `\$` 还原，真实 `$x$` 与定界不动。`stage3_epub._mathmlify` 接受紧随1–3位显式注号，坐标从共享 `$` 起算。`bca/format_tools._protect_currency_signs` 在MD、TeX和needle共用独立哨兵，公式清理与真实缺文保持。
- **RED→GREEN**：源反转义、单个金额接注号及真实TeX覆盖均先失败后通过；注号后金额正例保持。初次注号检测因从 `m.end()` 起算漏掉共享 `$`，再改为 `m.end()-1` 后才转绿。convert65、promote17、format69全绿；`validation-case257/summary.json` 为29文件1155项、11强制链、全exit0、missing0，convert不计入29文件。
- **真实对照**：金额与 `$^{59}$` 全保留且无伪MathML；实际三格式块295 `missing_blocks=0`，MD为 `$`、TeX为合法 `\$`，EPUB也能检索 `$130 million`。三书缓存管线／QC0，实际nav10/110/39与各XHTML章首、四照片注文已读；英文／朱书real_loss0，第三书普通缓存比较5项差异保留false。
- **最终fresh与边界**：候选readout=`3dec805a4884480e9bffd3cfe724dbb8`，source_block_coverage.total=3、原草稿real_loss=10、formats因481／Concluding标题fail、质量门pending、exam未执行，整书不接受。fresh=`47e76d64b94545b99801c1abb81aa404`／readout=`2b19a1e6df4f47a4829f818064fb17c6` completed，未再把块295或货币转义列为剩余缺陷；整书仍不接受，back_matter页码混用、p4出版社行真缺、注文零绑定和标题层级另案。Stage1缓存SHA一致，块295的source_id／类型／页码／bbox／level保持，仅5个 `\$` 还原，`$^{59}$` 保留；fresh未逐项点名块295，以实际三格式与单测为证。
- **状态**：仅货币源层、显示和覆盖检查的窄修，不是整书、段界或注文类闭环。两本新留出书未授权上传，未commit/push。



## 病例258｜back_matter印刷页／PDF页混用与本地化标签失配（2026-11-13，确定性验证完成，真书与fresh进行中）

- **现象与根因链**：R4原实现只处理真实标题早于声明起点的情形，区间内标题不校正起点，同页多标题也一律拒绝。第一轮窄修后，英文label探针可把Notes 199–282／Selected Bibliography 283–306纠正为214–297／298–306；但本轮普通Stage2另输出中文label“注释／参考文献／索引”及216–232／233–253／254–318，真实p214、p298、p322标题仍在，守卫对本轮数据直接返回 `changed=[]`，不是误改或旧标题数据造成。
- **实际损失**：中文label未命中英文标题使Chapter 2注文进入“参考文献”、Chapter 3注文进入“索引”，MD／TeX缺少p298 `SELECTED BIBLIOGRAPHY` 源标题。源块另证明p319–320仍是书目，p322才是INDEX，不能沿用另一轮声明的298–306作为本轮预期。
- **修补点（文件：函数）**：`stage2_common.py::_fix_matter_boundaries_by_titles` 保留完整标题／副标题分隔符匹配；label无命中时，仅 notes/bibliography/index 以结构类型对应的唯一完整TOC标题互证，不翻译label、不放任意子串。类型不符、重复标题、缺TOC证据或非法区间不动作；同页多标题仍须全部精确命中TOC。相邻两项均有标题证据时同步相邻终点；完整覆盖的补充区间只去重元数据，不删源块。
- **RED→GREEN**：新增中文label真实形状、afterword类型负例和重复标题负例。最初41项仅真实用例失败；初版类型匹配后仍因计划区间非法回退，只读trace保留 `matched={0:214,1:298,2:322}` 与 `ValueError: matter interval invalid`。核对真实块后补足测试漏掉的p333末尾文字，并按p319–320书目证据修正旧页码预期，真实RED收窄为Notes终点232≠297；最终 `tests/test_stage2_rules_notes_boundary.py` 41项OK，两个负例始终通过。`validation-case258-final/summary.json` 为29文件1155项、11强制链、全exit0、missing_test_counts=[]，41项专项不计入1155。
- **真实探针**：本轮中文label输入仅作内存深拷贝，最终 `changed.back=[注释216→214, 参考文献233→298, 索引254→322]`、`removed_supplements=2`；区间为Notes 214–297、书目298–321、索引322–333。p320是最后书目文字页，p321没有本检查所选文字／标题块，未强写306。证据 `case258-back-matter/{current-titles-extended,current-boundary-blocks,current-guard-probe,type-toc-trace,type-toc-real-after}.json`。
- **真实缓存与亲读**：三书管线／QC均exit0，实际nav10/109/39及各XHTML章首已读，四照片注文各一次且MD／TeX在。最终结构确为214–297／298–321／322–333，Chapter2注文归回Notes，书目／索引源标题恢复；英文／朱书real_loss=0，第三书3项为两个已去重补充标签与p215运行头，比较false保留。新发现MD／TeX缺 `NOTES`：原始首单元 `NOTES(parts=0)`，导出层采用后统一改名为“注释”，源标题未送入；p215 `Notes to Introduction` 经原页确认是与页码200同行的运行头，非新注节正文，不能用覆盖计数直接判正文缺失。默认BCA attempt=`b95c3a957a7a4570a1e62195944e4330` 正在运行，fresh未启动。
- **状态**：通用窄修与确定性链已验，普通缓存样例的区间归位成立；MD／TeX源标题导出待另案RED→GREEN，默认BCA与fresh readonly未完成，不宣称缺陷类或整书已收敛。自动章域、批量注文改型／绑定及两本未授权新书均未扩大，未commit/push。


## 病例259｜显式Notes空首单元源标题被分类标签覆盖（2026-11-13，确定性链已验，真书与fresh进行中）

- **现象与根因链**：病例258普通缓存的EPUB保留 `NOTES`，MD／TeX却只有“注释”后接Introduction。直接raw单元探针为 `NOTES(parts=0)` → `Introduction(parts=18)`；`stage3_export.py::_extra_units` 选择空首单元、展平后续注节，再统一以label覆盖title，源标题没有送入MD／TeX。p214原页直接证明NOTES为真实外层标题，不是合成导航词。
- **修补点（文件：函数）**：`_extra_units` 在展平parts之前识别：仅显式notes、空首单元、后续有注节且源标题精确为NOTES时保留title/title_display；其余单节Notes和非Notes旧行为不变，首节Introduction不得顶替分类label，EPUB不改。
- **RED→GREEN**：新增外层NOTES正例与首节Introduction负例。72项导出测试中目标用例先以 `注释 != NOTES` 失败；第一次实现把空首判断放在parts展平后，仍失败并保留日志，移到展平前后72项OK，Notes顺序24项OK。`validation-case259/summary.json` 为29文件1157项、11强制链、全exit0、missing_test_counts=[]。
- **运行头边界**：p215 `Notes to Introduction` 与页码200同处页眉，原页已亲自读取，是重复运行头而不是新的注节标题；EPUB缺失计数可以解释，不与正文来源丢失混同，也不为消除告警改型。
- **默认与独立复核边界**：病例258首次默认BCA因供应方 `MALFORMED_RESPONSE` 失败，51次工具调用中只有popo_insert／structure_set两次dry-run，源目录无修改或删除；SDK根exit0，未改生产重试逻辑，同会话恢复已启动。病例259三书缓存管线／QC均exit0，实际nav7/98/40与各XHTML章首已读，四照片注文各一次且MD／TeX在；真实MD／TeX恢复NOTES→Introduction→注1–17→Chapter 1，书目／索引标题保持，格式检查仅余已原页解释的p215运行头。第三书与上轮EPUB比较real_loss=0，朱书0，英文3个补充前页分类标签差异来自结构版本。默认恢复attempt=`33d6f3a604244c12a47b771c79d9debd` 已completed，readout=`b485a118b1dc4be3b23e68eb5ef3f1d8`；模型插回p4四块、修正两处标题角色及六处源字／标记，原页已复核。三格式1900块missing0、脚注197／197、链接pass、来源total0，与本轮起始草稿比较real_loss=2均为已证伪幽灵长标题；quality_gate pending、exam未执行，整书不接受。普通与默认两个fresh readonly进行中，不宣称标题类、默认BCA或整书闭环。两本新留出书未授权上传，未commit/push。


### 病例258／259独立fresh与差异核销补充（2026-11-13）

- 普通fresh=`df533ebd256b46caa2beffc1b55d5403`／readout=`b18b496d85fd400d8c4da26939f2a953`，默认fresh=`3ca2ac1230584e5aadd39e1de6aaed5e`／readout=`ec7f0080f4174a428e89ffbd435550c1` 均completed，book_accepted=null。普通独立复核确认目标修复并复现普通草稿的幽灵标题、p4来源、8个子标题与运行头问题；默认独立复核另证p8目次未送达、注文零链接和版权页并句，整书不接受。
- 原草稿8项比较差异已逐项核销：两个幽灵长标题由封面／半书名原页证伪；135／295／299(+后续2块)／581的Popo源文字分别在chapter_002／004／back_00连续保留；Notes to Introduction为原页运行头；注17的Cities／Journal片段另在back_00；注149仅去非源※。证据 `default-case258/{change-audit,baseline-popo-source-attribution,baseline-real-loss-attribution}.json`。比较器 `content_preserved=false` 保留，未改判通过。
- 初次机械比较未覆盖注文归属、数学混排与转义，保留失败记录；最终以Popo源块和实际DOM逐项定位，不把模型“无文字损失”当作唯一证据。模型运行前后生产文件SHA一致。病例258／259目标复核闭环，不等于标题扩散、目次、注文链接、整书或新留出书类闭环。下一项追踪CONCLUDING标题扩散根因，未commit/push。


## 病例260｜目录锚点富化把相似短题覆盖成长章题（2026-11-13，确定性链已验，三书与fresh进行中）

- **现象与根因链**：普通草稿的封面 `CHINA MODEL`、半书名 `THE CHINA MODEL` 与p286 `Concluding Thoughts` 均变成 `CONCLUDING THOUGHTS: REALIZING THE CHINA MODEL`，独立fresh确认三格式可见，默认BCA随后按原页纠正。直接探针证明三者都命中同一目录长题；`stage2_common._calibrate_levels` 在富化分支以完整目录文字替换源块，已标title的块不走位置闸门。注文节短题不是正文长章题，不能因前缀相似被改写。
- **修补点（文件：函数）**：`_calibrate_levels` 的源文字替换须满足至少三条独立精确标题形成的页码支持（±8页），或同页存在互补标题碎片。模糊短题不得自行决定偏移再证明自身；孤立相似书名、注文短题及证据不足均保留源字，目录匹配和其他层级逻辑不变。
- **RED→GREEN**：真实书名后缀／注文短题及无位置或互补证据两项先失败，页码支持的截断章题正例通过。修后77项toc全绿，既有 `nine＋3 MARCH 1976` 同页互补碎片仍富化并去重。`validation-case260/summary.json` 为29文件1160项、11强制链、全exit0、missing_test_counts=[]。
- **真实探针与三书产物**：以Stage1 source_id复原真实输入，封面、半书名和注文短题均保持原字；最初误拿污染Popo文字作基准的探针未采信，另存正确探针。三书缓存管线／QC均exit0，实际nav7/110/41与各XHTML章首已读，四照片注文各一次且MD／TeX在；三处源标题在EPUB／MD／TeX正确，第三书比较仅两个已证伪幽灵长标题，英文／朱书real_loss0。格式检查仅余原页已解释的运行头。
- **状态**：通用窄修与真实缓存样例成立，fresh readonly正在运行，不能宣称标题类、默认BCA或整书闭环。p8目次、注文链接、其余子节、空框及TeX编译继续开放，未commit/push。


### 病例260独立fresh补充（2026-11-13）

- fresh=`d894217108214f889c5178561308d0e8`／readout=`cb517835fe1a41f89a49285b2021a5fa` completed。独立复核确认封面CHINA MODEL、半书名THE CHINA MODEL和p286 Concluding Thoughts不再被长章题替换，后页区间与NOTES／书目／索引源标题保持；三格式和空框样例已读，比较器差异已归因，无已证正文丢失。
- 整书仍不接受：p4三块未归属、出版行缺失、印刷目次未送达、7个真实子节降级和697个注码零链接继续开放。运行头与注文行角色、TeX上标等另案处理。新默认BCA attempt=`8bfa74f751ea46efb2a0b47e51c70291` 正在执行，未commit/push。


## 病例261｜默认BCA把独立半书名页误判为运行头删除（2026-11-13，受控恢复完成，fresh进行中）

- **现象与根因链**：默认attempt=`8bfa74f751ea46efb2a0b47e51c70291` 已完成p4四块和7个三级子节恢复、注181角色纠正及三格式重渲，但又将p14 `THE CHINA MODEL` 判为“整页只有页眉”并归档删除。此前病例247与该次page_p014.png均直接证明这是独立半书名页，不是运行头；模型判断不能被其自验绿灯替代。原readout=`f5e85bb7a2364b18901bdb667f8e8845`。
- **受控处置**：直接亲读本次页图与Stage1 idx46原文，dry-run后以 `popo_insert(mode=stage1)` 在Introduction前恢复新块1937(type=title,level=1)，不改源字、不推广到其他居中标题。`structure_rebuild` dry-run为added1／removed0／retitled0；216个moved经标题、类型、层级和子树比较证实只是兄弟序号位移，没有其他语义差异，随后apply并重渲。
- **实际产物**：nav48→49，p14独立页和7个三级子节均在；三格式1900块missing0、脚注198／198。与误删前成品比较real_loss=0，只有恢复的THE CHINA MODEL；最终readout=`d86f799fc8f04bf2a098041d05829bb6`。
- **状态**：这是默认执行误判的受控来源恢复，不是自动标题规则或整书闭环。未改生产代码，未重跑病例260的1160项链；最终fresh readonly正在运行。p8目次、注文零链接、版权页并句、空框与TeX编译继续开放，未commit/push。


### 病例261最终fresh与索引样式边界（2026-11-13）

- fresh=`eb9b764400eb414f82550438754958fa`／readout=`6a74dc3db6f646d58d0db36f08c1e6d3` completed，独立确认p14半书名页和全部三级子节恢复，4/4/3/3节及9/9/7/8小节父子正确。三格式1900块、198条注文及封面均齐，内容层未见丢页丢段；整书仍不接受，注文链接、目次、OCR源字和呈现问题未关闭。
- 对“索引换行被压平”的报告另核实际XHTML：30个 `p.index-lines` 保留原始换行，`EPUB/style/default.css` 明确 `white-space:pre-line`；先前只查不存在的styles.css路径已纠正，实际样式文件与段落均已读。纯文本DOM读取的空白折叠不等于视觉连排，未执行阅读器像素排版，不把报告当作确定渲染缺陷，也不据此再改渲染器。
- p8目次11块未送达、p333索引 `240` 与 `m` 漏字、注文零链接、版权页并句、空框与TeX编译继续开放。病例261的来源恢复及独立复核完成，不提升为标题类或整书闭环，未commit/push。


## 病例262｜印刷目次被排除与索引两处漏字（2026-11-13，受控恢复完成，fresh进行中）

- **目次证据与处置**：p8原页确有CONTENTS、10个条目及印刷页码，自动nav不替代来源。仅以 `structure_set(front_matter[3].keep=true)` 在已核副本恢复展示，其他结构、Popo和章节层级不变。实际nav49→50，front_03含CONTENTS与全部条目；部分条目并段保留为呈现边界，不伪称版式完全恢复。
- **索引源字证据与处置**：p333原页和左下局部证明 `112, 240–41n7` 与 `to seem authentic`，当前1929分别漏 `240`、`m`。页图复制进work内 `_bca_evidence/index` 并记录实际SHA，aggressive源字通道同块一次合并更新，避免旧分别全文更新覆盖；不扫改其他块。首次缺reason被拒绝、零写入，补齐后dry-run确认仅两处差异再apply。
- **实际产物**：三格式均读到目次、条目与页码及 `112, 240–41n7`／`to seem authentic`（TeX以 `--` 表示en dash）；三格式1908块missing0、脚注198／198，30个index-lines与pre-line保持。最终readout=`c9da2e47eb8f4f4b9f31f2d3fa6526a0`。与恢复前比较real_loss=1，为有据源字更正，保留 `content_preserved=false`。
- **状态**：两个来源样例已恢复，不是默认来源类、OCR类或整书闭环。未改生产代码，未重跑1160项链；fresh readonly正在运行，注文零链接、版权页并句和空框／TeX编译继续开放，未commit/push。


### 病例262独立fresh补充（2026-11-13）

- fresh=`eb149cef9d2040c6a83329e804c81a39`／readout=`18cf2950df4544128e36538f296f4509` completed，独立确认p8目次、p333两处源字、p14半书名页及全部三级子节恢复；三格式1908块missing0、198条注文与封面保持，整书不接受。
- 字段守恒复核：除front_matter[3].keep与1929.content的两处漏字外，其他结构、来源身份、bbox与类型均保持；比较real_loss=1保留为有据源字更正，不改判通过。
- 独立复核另证p54的 `$2` 漏美元符、注文零链接、版权页并句与结构元数据噪声；索引pre-line虽在，CSS／像素排版未执行，不据纯文本折叠断言视觉连排已闭环。病例262两个来源样例及fresh已完成，不提升为默认来源类或整书闭环，未commit/push。


## 病例263｜全书候选全部跨章的复核与章域提案边界（2026-11-13，只读分诊）

- 病例262最终候选执行 `footnote_candidates(mode=candidates,max_markers=700)`：697个marker，183个有候选，424条候选全部跨章，全部medium。目标217个page_footnote、207个text_run；text_run不能由footnote_bind直接消费。`footnote_audit(products)` 仍为0绑定。
- 默认max_markers=300会产生截断，不能把空结果误写成没有候选；max_markers=700且truncated=false才用于本结论。章域归并只使用原页已核章级标题页，未自动过滤、改型或绑定，病例196提案仍Proposed。
- 证据 `case263-note-triage/{candidates-full,summary,candidate-domains}.json`。本轮只读，未改生产代码、书籍结构或bindings，未重跑1160项链；p54 `$2` 源字缺口另走独立证据通道，不与章域新语义混合。两本新留出书未授权上传，未commit/push。


## 病例264｜p54 `$2` 的美元符漏识别（2026-11-13，受控恢复完成，fresh进行中）

- **现象与证据**：独立fresh指出p54原文 `living on less than $2 per day`，当前块126为 `living on less than 2 per day`。直接读取本次page_p054.png确认 `$2`，并非合法省略或展示差异。
- **受控处置**：页图复制到work内 `_bca_evidence/currency`，记录实际SHA `29a8f4f2d12161db388741aea6eb0f58b2029354822cce234eab06b804365384`。仅以aggressive源字通道恢复该一处，其他货币和注文不动；初次证据父目录拼接错误未修改任何书籍数据，纠正为已核绝对源路径后dry-run→apply。
- **实际产物**：EPUB／MD为 `$2`，TeX为 `\$2`，三格式1908块missing0、脚注198／198；目次、索引、半书名页与子节保持。与恢复前比较real_loss=0，只有合法新增美元符。最终readout=`d9aa54324e924e8089c6ec8f87248c3e`。
- **状态**：一个源字恢复样例，不是默认OCR类、货币类或整书闭环。未改生产代码，未重跑1160项链；独立fresh正在进行，病例196章域提案仍Proposed，未commit/push。


### 病例264独立fresh与XeLaTeX实证（2026-11-13）

- fresh=`7d38f6f6a5f74f04bd5e8478f14d4ead`／readout=`26c7b8d01dbe44e38711c7c64d0b7d91` completed，独立确认p54美元符、p8目次、索引两处源字、p14及全部子节恢复；三格式1908块missing0，内容未见丢页丢段，整书不接受。
- 本机实际两次XeLaTeX均exit0，生成321页PDF；日志明确 `页／词／录／贤` 缺字与字体替代警告，实际目录页有方框，索引在PDF中连排。英文 `_TEX_PREAMBLE_EN` 优先Yu Gothic导致当前简体中文字形缺失，fc-match确认SimSun与Microsoft YaHei可用，需要独立字体回退验证；不把exit0当作排版通过。
- 独立fresh另证p44两个美元符号缺失、中文角色标签、注文零链接、版权页并句等，继续开放。病例264源字与fresh完成，不提升为货币类或整书闭环，未commit/push。


## 病例265｜英文TeX模板Yu Gothic导致简体中文字形缺失（2026-11-13，窄修与编译已验，三书／fresh进行中）

- **现象与根因链**：实际两次XeLaTeX虽exit0，日志出现 `页／词／录／贤` 缺字与替代警告，目录页有方框。`_TEX_PREAMBLE_EN` 首选Yu Gothic，当前简体中文字形不在该字体；fc-match确认SimSun与Microsoft YaHei可用。索引连排是独立问题，不混作字体缺陷。
- **修补点（文件：函数）**：仅 `_TEX_PREAMBLE_EN` 的回退顺序改为 SimSun → Microsoft YaHei → Yu Gothic → Noto Sans CJK SC，日文模板与其它导出语义不变。
- **RED→GREEN**：字体顺序测试先以447>318失败，修后73项导出全绿，JA首选Yu Gothic保持。`validation-case265/summary.json` 为29文件1161项、11强制链、全exit0、missing_test_counts=[]。
- **实际编译**：两次新编译exit0，不再出现上述缺字。亲读实际目录页，`目录` 不再方框；Notes页可读出 `贤能政治`。字体回退根因与样例成立，不把exit0或EPUB的pre-line当作TeX排版通过，索引连排仍另案。
- **三书与fresh边界**：三书缓存管线／QC均exit0，实际nav7/96/40与各XHTML章首已读，四照片注文各一次且MD／TeX在，三书与上轮比较real_loss均为0。新普通管线TeX明确SimSun优先，可读 `贤能政治`；实际编译页 `目录` 与 `贤能政治` 均恢复。fresh readonly正在运行，不宣称字体类、默认BCA或整书闭环。p44美元符、中文角色标签、注文零链接与索引换行继续开放，未commit/push。



### 2026-11-13 病例265独立fresh完成（字体以实际编译亲读为证）

- fresh=`1335b86a553f4c71865160d525150f44`／readout=`206b6eb71b3a454fa86d5b88bcac2de4` completed，整书不接受。该回合读取普通管线产物，未编译TeX；病例265字体验收仍以两次实际XeLaTeX及目录／Notes页亲读为证，未把fresh写成独立字体验证。
- fresh继续报告普通管线的p4出版者行、p8目次和8个子节缺口；当前默认候选已在病例261／262受控恢复，不能混用状态。另证 `21 $^{st}$` 三格式残留，列独立分诊；质量门pending、exam未执行、空框未全核，索引换行、p44美元符与中文角色标签仍开放。未commit/push。


### 2026-11-13 病例266 p44两处美元符（受控恢复完成，fresh进行中）

- 原p44页图证明 `$1.1 billion` 与 `$900,000 per job`，块101的 `source_id=:183`；页图SHA=`11d2e1660749f565d9a20e57f2d0bc4af5d0450aaf118eec6debb7feaa9af8eb`。仅以aggressive源字通道恢复这两个 `$`，dry-run后apply，备份=`20261113-182934-14b0`。
- 块101其余字段与其他1928块逐字段相等。EPUB／MD／TeX均读到金额，TeX为合法 `\$`；1908块missing0、198条注文、nav50／0断链保持，与p54版readout比较real_loss=0。readout=`9240edfc6db24292a356a1a9a20f1ebf`。
- 这是单块源字恢复，未改生产代码，未重跑1161项链，不提升为OCR类或整书闭环。fresh readonly进行中；中文标签、索引换行及 `21 $^{st}$` 残留均另案，未commit/push。


### 2026-11-13 病例266独立fresh完成与病例267源标题RED/GREEN

- 病例266 fresh=`5a02f9831d3d440283e31ce24c551527`／readout=`038eb0ca28374d54b144176b556b33aa` completed，整书不接受。独立报告确认1908块三格式覆盖、198注文、nav50／0断链及p4／p8等来源；`$1.1/$900,000` 已作为金额而非缺失列示。像素排版未执行，不把fresh对EPUB文本折叠的描述当视觉缺陷证据。脚注绑定、`↘`、结构元数据、质量门pending与exam未执行保持开放。
- 病例267真实EPUB证明 `目录/索引` 合成h1与 `CONTENTS/INDEX` 源h2并存；MD/TeX前页也被label覆盖。`_matter_display_label` 仅英文书＋中文角色label＋无标记纯ASCII页首标题时选择源标题；`_extra_units` 前页采用同一窄条件，缺源标题、中文源标题和旧调用均不动作。
- 两个真实RED分别为 `目录 h1 + CONTENTS h2` 与 `目录 != CONTENTS`；修后前页28项（文件总27项，原26）、导出74项OK。完整29文件链、三书缓存管线／QC、受控重渲和fresh进行中；不提升为标签类或整书闭环，未commit/push。


### 2026-11-13 病例267真实目次形状与最终确定性验证

- 首轮合成title测试不足以覆盖真实候选：CONTENTS实际为 `type=text／level=-1／title_level=2`，EPUB普通p、MD/TeX单元title为目录。新增 `_explicit_toc_source_title` 仅显式toc首块精确CONTENTS且title_level/text_level=2时取源题；`_promote_matter_source_title` 仅页首p精确同文时转显示h2，缺层级、非toc或文字不符不动作，不改Popo类型或tree。
- 真实形状先RED，修后前页29项、导出74项OK；`validation-case267-r2/summary.json` 为 **29文件1166项、11强制链、全exit0、missing0**。三书最终缓存管线／QC均exit0，nav10/97/37及各XHTML章首已读。默认候选CONTENTS与后页三个英文源题三格式单一保留，1908块missing0、198注文、nav50／0断链。
- 与上版比较real_loss=4为有意移除的目录／注释／参考文献／索引合成label，比较false保留，非正文损失。候选readout与fresh已启动；标签类、整书及新留出书不闭环，索引换行另案，未commit/push。


### 2026-11-13 病例268索引／印刷目次换行（真实RED，待实施）

- 实际TeX编译页证实索引连排，EPUB已有 `p.index-lines + white-space:pre-line`；MD/TeX导出绕过该显式index路径，普通段落的原始换行也没有各自的硬换行表达。显式toc前页同样未带换行样式。
- 两个真实RED：EPUB显式toc缺少 `<p class="index-lines">Acknowledgments\nix</p>`；`build_units` 的显式index/toc未在MD/TeX保留物理行。普通段落和preface负例不变，不按逗号猜条目，不改源JSON、合并规则、绑定或字体。
- 病例267最终29文件1166项全exit0；三书nav10/97/37与章首、四照片注文已读。候选readout=`416b3ccbd518434189497876ac0bb1fd`，fresh进行中。病例268尚未改生产代码，未把RED写成通过，未commit/push。


### 2026-11-13 病例267 fresh完成与病例268换行实现（验证中）

- 病例267 fresh=`58e54b6bd8074fbbbda42788a2e49954`／readout=`c72e29d672e54aef8366fbf55d38eb00` completed，独立确认p44金额、来源覆盖与三格式存在，整书不接受。无源标题的版权页／献词等未强行英文化，标签类不闭环。跨页拼接漏空格、索引重复／误连、MD参考文献粘连另案。
- 病例268 `_render_pages_html` 仅显式toc加入既有index-lines；`_extra_units` 仅显式index/toc标记原始换行段，`_walk` 以p_lines让MD发两空格硬换行、TeX发 `\\`，普通段／preface／参考文献与绑定不改。两个RED后前页30项、导出76项OK；首轮TeX少一个反斜杠的失败已修正并复验。
- 最小编译探针已读两行，真实候选两次XeLaTeX已执行。完整29文件链、三书缓存管线、实际索引页和fresh尚待核，未commit/push。


### 2026-11-13 病例268换行修复（完整链与真实编译已验，fresh进行中）

- `validation-case268/summary.json` 为 **29文件1169项、11强制链、全exit0、missing0**。三书缓存管线／QC0，与上轮比较real_loss均0，实际nav10/97/41与章首已读；朱书四照片注文保持。
- 默认候选1908块missing0、198注文、nav50／0断链，readout=`11d694109ef04b5cb4b5107a66c44355`。MD硬换行与TeX `\\` 已实际读回；两次XeLaTeX后索引条目与CONTENTS原始换行均逐行亲读，无此前缺字／编译错误。
- 仅显式index/toc保留原始行，不改普通段、参考文献、其它front matter、源JSON、绑定或合并规则。独立索引重复／误连、跨页拼接漏空格、MD参考文献粘连另案，fresh进行中，不提升为换行类或整书闭环，未commit/push。


### 2026-11-13 病例269跨页注号拼接漏空格（RED，待实施）

- 真实180→181、205→206证明 `7Such`、`38In short` 来自显式contd；`_dehyphen_join` 只看末字符，`</sup>` 等内联标记导致漏空格。`_join_inners` 已能正确处理，不能把它误当根因修改。
- 新增真实双例在 `tests/test_stage3_merge.py`，81项中两条按预期失败；`21<sup>st</sup>Century` 不加空格。拟只在句末标点＋可选闭引号＋1–3位数字上标后接ASCII字母时补空格，不改contd、绑定、段界或源JSON。
- 病例268完整29文件1169项和真实编译已完成，fresh进行中；本项尚未改生产代码，不提前宣称修复，未commit/push。


### 2026-11-13 病例269原页补证（合法续接与错误contd分开）

- p91–92原页先续 `He who seeks…`，注38后另起 `In short`，205→206合法，证明 `_dehyphen_join` 应在数字注号后保留词边界。p80的 `Such debates` 是独立缩进段，180→181既有contd不受支持，应另案清除，不能用补空格掩盖段界错误。
- 测试只在合法205→206上断言整渲染结果，另一真实词形仅作helper边界；`21<sup>st</sup>Century` 负例不变。病例268 fresh进行中，尚未改生产代码或源contd，未commit/push。


### 2026-11-13 病例268 fresh与病例269拼接守卫（确定性转绿，回归中）

- 病例268 fresh=`acddad1e60bc46c2a5c518997f9d2fe4`／readout=`82abd6dbbef74a3d82889604c68ca265` completed，整书不接受。未执行TeX编译／像素排版，索引换行仍以真实编译页为准，不把DOM文本折叠当反证。
- `_dehyphen_join` 仅句末标点＋可选闭引号＋1–3位数字上标后接ASCII字母时补空格，普通断词、CJK和21st不变。合法205→206的RED转GREEN，段合并81项、前页30项、导出76项OK；默认候选三格式为 `38 In short`，1908块missing0、198注文保持。
- 完整29文件链、三书缓存管线与fresh待续。p80独立段180→181仅dry-run clear-contd（181→-1），未apply；不与205合法续接混改，未commit/push。


### 2026-11-13 病例269拼接守卫（完整链已验，fresh进行中）

- `validation-case269/summary.json` 为 **29文件1171项、11强制链、全exit0、missing0**。三书缓存管线／QC0，nav7/111/40与章首已读；英文3个补充前页label、第三1个补充后页label为结构版本差异，非正文损失，比较false保留；朱书real_loss=0。
- 默认候选readout=`17a2fdceddb54adf9dca401c6dd2d42f`，三格式均为 `38 In short`，1908块missing0、198注文、nav50／0断链，与上版real_loss=0；21st负例不变。fresh进行中，不提升为段界类闭环。p80独立段的180→181另立病例270，未commit/push。


### 2026-11-13 病例270 p80独立段contd（受控数据纠正，fresh待启动）

- p80原页证明注7后的Such debates为独立缩进段；dry-run后仅将180.contd由181清为-1，备份=`20261113-193918-b994`，页图SHA=`2faf1787cdb165dc8fadb6ff1a7f6306837c79d0811abec79d9165854f90d35a`。其余字段及其他1928块逐字段相等，结构树／绑定／文字不变。
- EPUB实际两段分离，MD／TeX分段；1908块missing0、198注文、字符704383保持，与病例269候选比较real_loss=0。readout=`d98efcfebbff4de3a970fa3caadc44ed`。
- 这是单块数据纠正，未改生产代码、未重跑1171项链，不提升为段界类或整书闭环。病例269 fresh完成后启动本项独立fresh，未commit/push。


### 2026-11-13 病例269 fresh与病例271书目段界（转绿，回归中）

- 病例269 fresh=`bb31271c714c4595806495f76a347658`／readout=`17fdf441121c4924ac37b951f3a6f2d1` completed，整书不接受；未执行TeX编译／像素排版。病例270 fresh早于病例271改动，不能为书目修复背书。
- p318–320原页证明1589→1590为合法跨页续接，后续七条ref_text均contd=-1且独立。MD/TeX自动规则合并把8块压成1段，真实fixture先RED，修后7段且导出77项OK。
- `_render_popo_body` 仅显式bibliography且source_label=ref_text时不走自动规则合并，显式contd及其他source_label不变。实际MD／TeX逐条恢复，EPUB原分段保持。完整29文件链、三书和fresh待续，未commit/push。


### 2026-11-13 病例271书目段界（确定性验证完成，fresh待启动）

- `validation-case271/summary.json` 为 **29文件1172项、11强制链、全exit0、missing0**。三书缓存管线／QC0，实际nav10/98/39与章首已读；默认候选1908块missing0、198注文、nav50／0断链，与病例270比较real_loss=0，readout=`3ef91affea3f47a2aaf678c45f8af36a`。
- 仅显式bibliography的ref_text不走自动规则合并，显式contd和其他source_label不变。实际MD／TeX恢复7段：合法跨页合并1段＋6条独立书目，EPUB原分段保持。病例270 fresh早于本修复，待其完成再启动本项fresh，不混用复核范围，未commit/push。


### 2026-11-13 病例270 fresh完成与271复核接续

- 病例270 fresh=`c81155a57e9b4c06906c3659aa2c49ac`／readout=`6536a09ca2094989975ee700963c74a8` completed，整书不接受。报告未逐项点名180，段界以实际DOM两段及单块守恒为证；未执行TeX编译或像素排版。一次并发readout重试触发排他锁冲突，后序成功，不记为模型回合失败。
- 病例271 fresh=`4e6b47dc0aae448dbebbd4319542ebf2` 正在运行，输入包含书目段界修复；29文件1172项与三书real_loss=0已核，readout=`3ef91affea3f47a2aaf678c45f8af36a`。整书与段界类不闭环；章域仍Proposed，新留出书未授权，未commit/push。


### 2026-11-13 病例271 fresh与病例272序数上标（转绿，回归中）

- 病例271 fresh=`4e6b47dc0aae448dbebbd4319542ebf2`／readout=`110046f0193d4660801a7009d33b7ae2` completed，整书不接受；书目段界以实际MD／TeX和fixture为证，未执行像素排版。
- 病例272真实源块1374含 `21 $^{st}$`，`_convert_latex_sup` 已形成 `<sup>st</sup>`，但 `_inline_html_to_text` 剥壳使MD／TeX变成 `21 st`。现仅st/nd/rd/th使用SUP占位，MD保留 `<sup>`、TeX保留 `\textsuperscript`，数字注号显示不变。真实RED后导出79项、脚注、段合并、promote均OK。
- 完整29文件链、三书与fresh待续，不把单点词形修复提升为导出类或整书闭环，未commit/push。


### 2026-11-13 病例272占位替换错误（已纠正，最终回归中）

- 初次完整链为29文件1174项，但 `test_stage3_export`、`test_stage3_footnote_bind`、`test_bca_mutate_tools`、`test_stage3_endnote_order`、`test_heading_attachments` 五文件失败。`re.sub` 替换串 `\x00` 触发 `PatternError: bad escape \x at position 2`，导出79项有61个错误，先前“转绿”判定撤回；真实pipeline也明确MD／TeX导出失败，旧输出不作候选。
- 现用lambda返回 `\x00SUP\x00` 原文，五文件分别79／53／106／24／18项实际通过。完整29文件链、三书与fresh重跑中；不改变序数占位边界、数字注号或源字，未commit/push。


### 2026-11-13 病例272序数上标（最终确定性验证完成，fresh进行中）

- `validation-case272-r2/summary.json` 为 **29文件1174项、11强制链、全exit0、missing0**。三书最终缓存管线／QC0，实际nav7/111/40与各章首已读；英文3个补充前页label差异保留false，非正文丢失；朱书与第三real_loss=0。
- 实际 `Kett` 条目为MD `21<sup>st</sup>`、TeX `21\textsuperscript{st}`，数字注号显示不变。重跑启用撞名避让，按 `product_dir` 的 `_Copy (1)` 验收，不拿旧失败目录冒充当前成品。
- fresh从该真实管线副本独立复核，不提升为序数类／导出类或整书闭环。章域仍Proposed，新留出书未授权，未commit/push。


### 2026-11-13 病例272 fresh接续与病例273索引源样例（fresh待启动）

- 病例272启动曾因 `(1)` 后缀stem校验与缺structure失败，未调用模型；补齐同名源、缓存与结构后 fresh=`934f525755764c52a6982f5ea5e09331` 正常运行。最终29文件1174项全exit0，实际Kett为MD `<sup>st</sup>`、TeX `\textsuperscript{st}`。
- 病例273：p323合法contd的1618末尾含重复断片，仅去除该断片；p324的Chirac独立，清1625.contd；p326的Ignatieff与imperial examination system独立，补物理换行。三个备份分别为20261113-201923-6c60／202055-d64c／202130-fddb。其他块与其他字段逐字段相等，不改生产规则或结构树。
- 三格式完整条目与198注文、1908块覆盖保持，比较real_loss=1为删除重复断片，readout=`ede8d20cfc054be582272275dbab768e`。仅样例修复，未重跑1174项链，不提升为索引类／OCR类／整书闭环；待272 fresh完成后启动独立复核，未commit/push。


### 2026-11-13 病例272 EPUB ref_text残留（RED，待273 fresh结束）

- fresh=`934f525755764c52a6982f5ea5e09331` 报告Kett在EPUB仍为 `21 $^{st}$`；直接读取实际back_01亦证实。`_render_block_to_html` 的ref_text落入默认分支，绕过 `_convert_latex_sup`，MD／TeX正常不能掩盖EPUB残留。
- `ReferenceOrdinalSupTest` 真实RED：原输出 `21 $^{st}$`，须转为 `<sup>st</sup>` 且 `$^{7}$` 原样保留。待273 fresh结束后补窄分支并重跑完整链，不提前称三格式闭环，未commit/push。


### 2026-11-13 病例273 fresh与272 ref_text分支（验证中）

- 病例273 fresh=`d906421759c1465c8f80f49f2b3e4aae`／readout=`27cbf33318f24451aaaa8aba919ffccd` completed，整书不接受；来源覆盖与三格式存在性已核，未执行像素排版。
- `_render_block_to_html` 的ref_text仅转换st/nd/rd/th，其他原始标记和 `$^{7}$` 不变，真实RED转GREEN。完整29文件链与真实管线待核。病例274的copyright/dedication英文角色名另案，未混入本分支，未commit/push。


### 2026-11-13 病例272 ref_text封存与病例274角色标签（完整链已验，274 fresh进行中）

- **现象与根因**：272的MD／TeX已保留序数上标，EPUB ref_text默认分支却未调用转换；274的英文copyright/dedication没有源标题，旧路径仍显示中文角色名。二者分别为窄分支遗漏与无源标题角色回退缺口，不能推广为全量LaTeX处理或标题翻译。
- **修补**：`stage3_epub.py::_render_block_to_html` 的ref_text只对st/nd/rd/th转换，`$^{7}$` 等原始标记不变；`_matter_display_label` 与 `stage3_export.py::_extra_units` 仅对英文书的copyright/dedication白名单回退，未知角色、非英文书与源标题路径不变，Popo／structure／绑定不改。真实反例先RED后GREEN。
- **回归**：`validation-case274/summary.json` 为29文件1178项、11强制链、全exit0、missing0。三书缓存管线／QC0，实际nav7／96／45及章首已读，朱书四照片注文保持。274默认候选1908块missing0、198注文与三格式角色名／源标题已核。英文两书2项real_loss是合成中文label→英文角色名，源正文未删，false保留；朱书0字符损失，普通管线与默认候选结构差异另案。
- **独立复核**：272 ref_text fresh=`a1f889c027ae4f3f822536b33be033c2`／readout=`b33648cca2424885b4910bd012e06813` completed，root0／SDK清理核验；未逐项复核Kett，不写成独立逐词确认。274 fresh正在运行，整书不接受的历史判断不因新回合启动改变。
- **状态**：仅两个窄样例的确定性验证完成，274待独立复核；不提升为序数类、标签类、导出类或整书闭环。病例196／197不实施，两本新留出书未授权上传，未commit/push。


### 2026-11-13 病例274 fresh封存、275注文分诊与276目次RED

- **274独立复核**：fresh=`cc0865a855b7477b84965fcce7cb183f`／readout=`be86653946bd46ee9385aff79d3bfe8d` completed，root0／SDK清理核验，整书不接受。冻结EPUB的front_01 h1=Copyright、front_02 h1=Dedication已亲读；标签窄样例完成，不提升为类闭环。fresh未执行TeX编译或正文CSS像素检查。
- **索引误报与真实目次缺陷**：`case274-role-labels/line-wrap-probe.json` 证实索引30个p.index-lines与pre-line CSS存在，模型把DOM文本折叠当视觉失效，不采纳。CHAPTER 4／CONCLUDING两个独立源块合成裸p、出版行并入版权首段则属实，分别进入276及后续边界分诊，不改索引正确路径。
- **默认绑定口径**：`default-case260` 的来源是 `pipeline-case260-stage` 普通草稿，输入即无footnote_bindings.json；此前两条合法绑定仍封存在252／254，未发生复制删除。当前0绑定不能写成旧样例保持或默认类闭环。
- **275只读分诊**：672为page_footnote／title_level2，原页为普通注，字段来自Stage1，不为清字段改块。第四章注3块1052为1363字，超过NOTE_ITEM_MAX=1200，1／2不足三连、4另起run；文字完整，不放宽上限。注151的idx1460／1461两个来源均在Popo，现有原始后缀去重不会处理；不全局去重或删块。页图SHA p249=`ce92041036ccca4627b5bf0ca566c9c742dd256b955bf2944eedcd45a5b1ed7d`、p276=`326a98a29580383eb01c59fecff93d9244e1d830ea99fd7f2f27184b00363456`；章域／长注run仍Proposed。
- **276 RED**：`case276-toc-blocks/red-front.log` 已复现独立目次块合并。初测误假设raw会读取contd，已纠正，不新增raw合并语义；MD／TeX本已独立，Popo合法contd与普通preface负例单列。修复范围收窄为显式toc的raw普通块硬边界；生产代码尚未修改，未commit/push。


### 2026-11-13 病例276显式目次源块与未解析contd边界（确定性验证完成，fresh进行中）

- **现象与根因**：显式toc中CHAPTER 4与CONCLUDING是无内部换行的独立来源块，裸 `<p>` 被 `_merge_broken_paragraphs` 合并；原 `index-lines` 只保护含换行块，MD／TeX却已正确分段。另有Popo contd指向不存在或范围外目标时，仍可借自动规则拼接。
- **修补**：`stage3_epub.py::_render_pages_html` 与binding路径在显式toc的merge路径给普通来源块加index-lines；显式index的merge=false与原始换行规则不变，其它前后页不动。`_promote_matter_source_title`／`_matter_display_label` 仅接受这个已知类，CONTENTS仍为h2。raw不新增contd合并语义。`_render_popo_body` 对未解析contd源块和当前块都不自动拼接，合法目标保持。
- **失败与纠正**：首轮保护类使CONTENTS无法识别；无效contd只查当前块也未拦住源→下一块。两处失败均保留后修正。初测误假设raw读取contd已纠正，Popo合法contd与普通preface负例保留，未删除失败测试冒充通过。首次完整链遇GBK输出✓错误，以UTF-8子进程重跑，N过／0挂的65／7项从日志核回。
- **回归**：`validation-case276-r2/summary.json` 为 **29文件1182项、11强制链、全exit0、missing0**；前页36、导出81、段合并81、脚注16、promote17通过。默认候选两个目次段与CONTENTS h2保持，1908块missing0、198注文、源JSON SHA不变；前后EPUB字符／5-gram完全一致、real_loss=0。
- **三书与验收根**：缓存管线均exit0。交付目录只有三格式，直接QC误报无content_list，退出码不作通过。`qc-work/` 组合本轮真实三格式与同次结构、Popo、Stage1缓存，`validation-hashes.json` 的21组SHA全等。QC黄灯missing_real0／0／2，Call me价格块与第三运行头差异保留；普通compare0／0／3，第三运行头／标题／段界差异已定位，false保留。实际nav10／96／40与各章首已读，断链0。
- **状态**：通用窄能力与真实样例，fresh=`review-case276/china-model` 正在运行；不提升为段界类／整书闭环。出版行跨页粘连另案，病例196／197与两本新留出书未获实施／上传批准，未commit/push。


### 2026-11-13 病例276 fresh完成与277恢复footer边界（RED）

- 276 fresh=`5e91ed558473481283c0273775942dc1`／readout=`e5cccd547a164a9ea36547448e60dd4f` completed，root0／SDK清理核验；独立报告目次11行、nav50／断链0、三格式1908块覆盖，整书不接受。未执行TeX编译或CSS像素；其索引DOM折叠描述不替代实际index-lines证据。276窄样例完成，不提升为段界类／默认整书闭环。
- 277真实恢复footer在 `_prefer_popo_page_content` 被改成text后，EPUB与Popo自动跨页合并把出版行和版权首段粘连。`case277-footer-boundary/red-{front-final,export-real}.log` 已复现；初版对照词形与期望文字的错误已纠正为真实出版行，合法contd和普通text单列。拟只给显式恢复且无contd的footer保留边界，不改普通页脚、版权页其它段或装饰符，尚未改生产代码，未commit/push。


### 2026-11-13 病例277恢复footer边界（完整链已验，fresh进行中）

- **修补**：`_prefer_popo_page_content` 只在原显式恢复footer分支保留无contd边界标记；`_render_pages_html` 与binding路径据此加no_indent。`_render_popo_body` 对当前与最近恢复footer均无contd时禁止自动规则拼接；合法contd、普通text、索引及源JSON不变。RED→GREEN前页37、导出82、段合并81、脚注16、promote17通过；`validation-case277/summary.json` 为29文件1184项、11强制链、全exit0、missing0。
- **真书**：默认出版行与版权首段独立，no_indent已读，1908块missing0、198注文保持，源JSON不变，前后字符／5-gram全同、real_loss=0。三书缓存管线exit0，验收根21组SHA全等，QC黄灯missing_real0／0／2，实际nav10／98／46和各章首已读，断链0；Call me价格缺口另案，普通结构波动不归本修复。
- **状态**：窄能力及真实样例，`review-case277/china-model` 进行中；不提升为段界类／整书闭环，版权页其它段、装饰符与合节仍开放，未commit/push。


### 2026-11-13 病例278封底价格单块显示（隔离数据样例）

- **根因**：p2上方为U.S.A. $23.00／Canada $28.95，source_label=header被EPUB raw过滤，MD／TeX原已含该文，不是货币数学问题。
- **处置**：既有 `popo_update(op="matter_text")` 经dry-run核stage1_index7、原始块SHA、Popo SHA及页图SHA后apply，仅给块8新增显示记录，备份=`20261113-215945-ab3e`，页图SHA=`e3be4d133226abac5dbb3704f008306fd9f3bf40e1464a2fdbe9edaef5058492`。类型、source_label、文字、其他块和structure均不变，馆藏章未纳入。
- **验证**：三格式价格各一次，1808块missing0、3注文、consistent=true、real_loss=0。未改生产代码或重跑1184项链，不提升为默认来源识别类／整书闭环；fresh待接续，未commit/push。


### 2026-11-13 病例277独立fresh与278复核启动

- 277 fresh=`59a6774085474805897ff4e2e290f5d1`／readout=`67ed5954f5064e29afe6025d91721f9e` completed，root0／SDK清理核验，整书不接受。未见恢复footer边界的新反证；具体出版行和版权首段仍以实际三格式为证。三格式1908块、198注文、nav50／断链0保持。质量门pending、697 marker零绑定、tree合成节点、页码口径、社标、版权页其它段、TeX编译、verify、CSS像素与空框全量证据继续开放。
- 278已按原书名准备恢复副本，baseline为 `pipeline-case260-stage/callme/<原书名>` 普通草稿，fresh=`review-case278/callme` 正在运行。没有将恢复副本同时当baseline，不提高来源识别类结论，未commit/push。


### 2026-11-13 病例279封底馆藏章（隔离数据样例）

- **现象与根因**：p2右侧Boston Public Library／Boston, MA 02118为独立aside_text，不在Popo，未进入三格式；价格块恢复不覆盖此来源。
- **处置**：先dry-run后 `popo_insert(mode="stage1")` 按idx8、after_id=8插入新块1894，备份=`20261113-220932-7462`；再dry-run后以既有matter_text标该块，备份=`20261113-221017-55b9`。原始索引、bbox、文字和页图SHA匹配，未自动识别其它header/aside。
- **验证**：三格式价格与馆藏章各自一次，1809块missing0、3注文、consistent=true、real_loss=0；除新增块外所有原块逐字段相等，structure SHA不变。未改生产代码或重跑1184项链，不提升为默认来源识别类／整书闭环；278 fresh早于本项，279须另复核，未commit/push。


### 2026-11-13 病例278 fresh与280出版者行分诊

- 278 fresh=`82f517d5abcc4a5984931dbea3253348`／readout=`022cd6a9650b46079640948df46b54ce` completed，root0／SDK清理核验，整书不接受；独立确认价格恢复，但p9出版者行、p264 EAN、伪文字、误标注文和部结构仍未通过，不能用1808块覆盖冒充整书验收。
- p9 idx20／21为FARRAR, STRAUS AND GIROUX／NEW YORK，页图SHA=`17de7e0653110ffc521882023a6f525d82be74c3f910d1cf49abb06d1d9b0b25`，可在现有front matter按after_id=19恢复。
- p264 idx2490为EAN，页图SHA=`afd92fe4a3a8ee7238b00b88dd83244ba5cf5a235b941a823707db8762bd4034`，但该页不在back_matter，插入不等于送达，范围与ISBN类型另案。279 fresh只覆盖价格与馆藏章，未commit/push。


### 2026-11-13 病例280书名页出版者行（隔离数据样例）

- p9 idx20／21为FARRAR, STRAUS AND GIROUX／NEW YORK，front_matter可恢复。以同一after_id=19按源顺序插回1895／1896，dry-run后apply，备份=`20261113-221706-4651`；价格、馆藏章、其它块与structure不变。
- EPUB／MD／TeX均恢复出版者与出版地，1810个被检块missing0、3注文、consistent=true、real_loss=0。未改生产代码或重跑1184项链，不提升为默认来源识别类／整书闭环；p264 EAN的后页范围与ISBN类型另案，279 fresh不能替代本项，未commit/push。


### 2026-11-13 病例279 fresh与281后页范围分诊

- 279 fresh=`690992e92bb04356b3c5ec2f0b573793`／readout=`4110435868d64ae5bd93556cbc7af33d` completed，root0／SDK清理核验，整书不接受；价格与馆藏章已独立确认，p9出版者行和p264 EAN由后续病例接续。
- p262馆藏条码页、p263作者／护封页、p264封底推荐语与ISBN／EAN均亲读，属于同一后页。281仅拟将262–264设为既有afterword类型、label=Back Cover、keep=true，不重建tree、不改ISBN类型；先dry-run再评估EAN插回，未commit/push。


### 2026-11-13 病例281后页与EAN恢复（隔离数据样例）

- **范围**：原页证明p262馆藏条码页、p263作者／护封页和p264封底推荐语／ISBN／EAN同属后页。以既有afterword设262–264、label=Back Cover、keep=true，备份=`20261113-222351-d2c1`；不重建tree或改ISBN类型。
- **来源恢复**：idx2490在1893后插回EAN新块1897，备份=`20261113-222448-ecf1`；其它已有块逐字段相等，structure仅back_matter变化。
- **验证**：三格式均有EAN与Back Cover，1811个被检块missing0、3注文、consistent=true、real_loss=0；nav10→11，后页图像和推荐语保持。QC黄灯，既有伪文字／误标注文／部结构另案。未改生产代码或重跑1184项链，不提升为后页识别类／整书闭环，fresh待280完成后接续，未commit/push。


### 2026-11-13 病例280 fresh与282精确OCR失败提示（RED）

- 280 fresh=`c6a163ed50c24b99bb279e60742c3de5`／readout=`949f775483624da3bbab2748a90fb24d` completed，root0／SDK清理核验，整书不接受；独立确认p9出版者行已恢复，EAN由281另案。伪文字、误标注文与结构问题仍开放。
- p78／222整页 `The image is too blurry to recognize any text content.` 是Stage1固定失败提示，原页确为空白，现有image_overlap等信号不命中无图text。新增 `OcrFailureNoticeTest` 仅要求精确整段匹配为待核high候选，近似句与附加正文不动作；`case282-ocr-notice/red.log` 为total=0的真实漏报，尚未改生产代码或删块，未commit/push。


### 2026-11-13 病例281 fresh与282精确OCR失败提示（GREEN，复核中）

- 281 fresh=`f761140979984ff38125572a030ed946`／readout=`e3790c9da52a4dda82717d59560429ea` completed，root0／SDK清理核验，独立确认Back Cover与EAN，nav11、1811被检块覆盖，整书不接受。ISBN误标、伪文字、页码泄漏与部结构继续开放。
- 282 `validation-case282` 为29文件1184项、11强制链、全exit0、missing0；pseudo_text38项含新增1项另计。`bca/scan_tools.py` 精确整段匹配新增 `ocr_failure_notice`，真实检查从0到456／1583两个high候选，detail明确须页图复核不自动删除；近似句与附加正文不动作。相关scan_tools／contd_chain／scan_extra／diagnose215项通过。三书缓存与fresh进行中，尚未删块，未commit/push。


### 2026-11-13 病例282三书与283已核空提示清理

- 三书缓存管线exit0，21组SHA全等，QC黄灯missing_real0／0／2，实际nav10／96／39及各章首已读，断链0。普通compare0／0／2，第三运行头与段界差异已定位，相关段仍在back_00，不冒充正文丢失；Call me价格与第三运行头格式差异另案。
- 病例283仅归档456／1583，dry-run无dangling／级联clear，备份=`20261113-224121-6572`，归档=`archive/removed_blocks_20261113-224121.jsonl`。当前EPUB locate零命中，MD／TeX无失败提示，pseudo_text恢复0；Stage1与历史归档保留。
- 清理比较real_loss=2对应两个已核空提示，content_preserved=false不伪称正文零差异；QC的2个未入结构块已解释。未改生产代码／重跑1184项，不提升为整书闭环，fresh待282封存后另起，未commit/push。


### 2026-11-13 病例282 fresh与283清理复核接续

- 282 fresh=`aa02db52a58a4a6b99c05ff1b7dca58d`／readout=`e24233c3ebbe405bbd9673f3ba39cbc3` completed，root0／SDK清理核验，独立报告pseudo=2，精确OCR失败提示检出有效，整书不接受。注文错位、部章结构、页码泄漏、TeX与CSS像素继续开放。
- 283 fresh=`review-case283/callme` 已启动，输入为仅归档456／1583后的副本，baseline仍为原普通草稿。归档只含两个指定块及其原始source_id、bbox、contd=-1，备份=`20261113-224121-6572`。三书compare0／0／2已读，第三运行头与段界差异已定位；清理real_loss=2对应已核空提示，未commit/push。


### 2026-11-13 病例283独立复核与284 PART3先导标签（产物已核，fresh进行中）

- **283结果**：fresh=`e615f1eb136a454195f53bdd80eecf94`／readout=`6002336b706c4b09bedf621bb9c86fb1` completed，host inactive、无需恢复。独立报告确认p78／222为空白页，两个失败提示不渲染正确；相对原草稿real_loss=4的另外两项为已替换的合成中文角色label。内容覆盖不能抵消正文错位、部结构、页码与排版问题，整书不接受。
- **另案根因**：355／1551／1893是误标为page_footnote的正文／ISBN，渲染搬走并加※；当时按工具描述认为 `popo_update` 不允许反向改型，病例287已核实代码只保护编号注文，误标无号正文可依真实页图恢复。不得remove+insert绕过，也不得绑定假注文，真实编号注文守卫保持。
- **284处置**：按已批准ADR-0002仅写1242→1241一条 `heading_attachments`，页图及双块SHA匹配，备份=`20261113-225719-1c4b`。不改Popo类型、source_label、源字或整树；Popo SHA保持 `b0634a0b114d1b5a5a93b460bb16d8ffdc598ec183b49edbce8dd8986bd03a9e`，structure只新增该关系。
- **亲读**：EPUB `chapter_001` 为p#lead_1242 `PART 3`→h2 `The San Clemente Syndrome`→章首正文，无PART3 nav子项；MD与TeX同样先标签后主标题，不再生成独立h3。三格式1809个被检块missing0、3注文、consistent=true；前后字符337749不变、real_loss=0，valid10XHTML／10nav／0断链。
- **状态**：284 fresh=`71418c29d7794de3a4848eb476add83b`／readout=`5e01d29604f44d1a938d90de399215d7` completed，root0／SDK清理核验；独立确认PART3标签前置与主标题导航正确，整书不接受。PART4现有h3子项须先核主标题身份，未自动附属其它PART或页眉。未改生产代码／重跑1184项，不提升为部结构类／整书闭环，未commit/push。


### 2026-11-13 病例285 PART4主标题层级与先导附属（产物已核，fresh进行中）

- **现象与根因**：p221原页明确PART4在上、Ghost Spots在下；EPUB却将Ghost Spots作正文、PART4作前章h3。1581已是title且title_level=1，但level=-1未落盘；无需改类型、源字或整树。
- **最小处置**：`popo_update` 仅1581.level -1→1，备份=`20261113-231126-6ef5`；保留PART3关系，新增1582→1581附属，备份=`20261113-231413-4671`，页图SHA=`02e06e4c334033b707a64f71dd3eb3b1498d60f99def96c95c69c98aba9d82d2`。两步均先dry-run。1895块中只有该level变化，structure仅heading_attachments变化，不采纳模型整树重建建议。
- **亲读**：EPUB `chapter_002` 为p#lead_1582 `PART 4`→h2 `Ghost Spots`→章首正文，PART3／4不再生成h3/nav子项；MD／TeX逐行同序。三格式1809被检块missing0、3注文、active_sources=1242/1582、pending空、consistent=true；前后real_loss=0，valid11XHTML／10nav／0断链。误标1551只是移至前章末的既有问题，未称解决。
- **状态**：285 fresh=`99b1f593853843fcad3d5905421e713a`／readout=`2a7cd08a6e064e5c9dd173517cb27fb1` completed，root0／SDK清理核验，独立确认PART3／4的lead→h2正确，整书不接受。PART1／2仍为text，三处假注文与页码等另案；未改生产代码／重跑1184项，不提升为标题类／默认整书闭环，未commit/push。


### 2026-11-13 病例286标题层级默认工作流（RED→GREEN，完整链进行中）

- **根因**：默认workflow只说heading_attachments，未说明已是title但level=-1的已证主标题可先用既有popo_update恢复层级。PART4实际证明无需整树重建；fresh建议的structure_rebuild不是必经路径。
- **RED**：`tests/test_bca_runtime.py::RunnerTest.test_default_workflow_restores_proven_heading_level_before_attachment` 要求只在原页证明为部／章主标题时恢复有效level，不能单凭title_level晋升，不默认重建整树。旧提示38项中新用例7个子条件失败，`case286-heading-workflow/red.log` 保留。
- **GREEN**：`bca_runtime/workflow.txt` 只补该证据与工具路径，普通正文、section和缺页图证据不晋升。运行时38、边界54、真实MCP传输3均exit0，日志在 `case286-heading-workflow/`。
- **状态**：`validation-case286-r2/summary.json` 为29文件1185项、11强制链、全exit0、missing0；初次计数器漏识别 `65 过 / 0 挂` 与 `7 过 / 0 挂`，修正后重跑，不能按首轮1113项计。三书缓存管线／QC均exit0、21组SHA全等，实际nav10／109／45及各正文单元章首已读，四照片注文保持，比较real_loss均0；普通Stage2波动、第三missing_real=2与PART子项不归本修复。`default-case286/callme` attempt=`cc51291b0705459e94a6f8f78968ebfe`／readout=`5969e82825474244bb9d16f546aeb0cb` completed，root0／SDK清理核验。模型自主恢复四个部题与附属、3个误标正文、价格／馆藏章／出版者行／EAN；实际7 nav、4章lead→h2→正文、1809被检块missing0、脚注0、断链0已读。real_loss=16均为合成label、页码、已核空提示与旧注文前缀，逐项归因，不伪称正文零差异；back_matter=[]、价格顺序与旧树噪声仍开放。fresh=`review-case286/callme` 进行中，提示能力不提升为标题类／整书闭环，未commit/push。


### 2026-11-13 病例287后页误标正文同步与注文守卫口径（真实RED）

- **口径纠正**：`_numbered_note_identities` 只保护编号注文，旧“所有page_footnote不得改型”不准确。默认真实回执证明355／1551／1893可恢复text，编号注文目标、首号及折叠守卫不变；不能删插绕过，也不能把真实注文改型。
- **后页根因**：`_prefer_popo_page_content` 只接受raw text／paragraph／title／footer／ref_text，原始page_footnote被排除，故Popo已改text的ISBN仍被raw注文化。模型回退back_matter并不能证明只能放弃后页，旧“source_label无法改”归因不采纳。
- **RED**：`CorrectedMatterNoteTextTest` 以真实ISBN形状要求唯一bbox＋原文＋source_label=page_footnote＋当前Popo text才同步text；真实注文、错误来源、不同文字、bbox缺失／歧义不动作。`case287-matter-note-sync/red.log` 为39项中1个预期失败。
- **真实对照**：`case287-matter-before` 仅新增262–264 afterword范围（备份20261113-235147-2343），Popo／source_label不变；Back Cover nav存在，EPUB末块仍为 `※ FICTION…`，MD／TeX正常。该反例证明raw同步缺陷，不是必须放弃后页或修改source_label。
- **状态**：`_prefer_popo_page_content` 已只增加该保守分支；编号注文身份守卫与source_label／Popo／整树不变。前页39、导出82、合并81、脚注16、mutate106、contract35均通过。`case287-matter-after` 的Back Cover末块已无※，ISBN→EAN顺序保持，real_loss=0，1809被检块missing0，nav8／断链0。`validation-case287/summary.json` 为29文件1187项、11强制链、全exit0、missing0；三书缓存管线／QC均exit0、21组SHA全等，实际nav10／96／45及各章首已读，四照片注文保持，比较real_loss均0，未误触发其它角色恢复，第三missing_real=2保持。287 fresh=`d2214b1708b940eab1b238ab6c2c4ea6`／readout=`3e86e50154744be6af606593e8842cb6` completed，root0／SDK清理核验，独立确认Back Cover、四部lead／h2、ISBN无※与三格式覆盖；质量门pending、TeX编译、verify及空框逐核未闭合，整书不作正式验收，不提升为注文类闭环，未commit/push。


### 2026-11-13 病例286独立fresh补充

- fresh=`5c0df0d79ee74ab1ba487807e317fb50`／readout=`5e84bb687a094f7bb621ca158c403640` completed，root0／SDK清理核验。独立确认四部nav／章首与所查来源送达，整书仍不接受；back_matter角色、front matter混装、连字符及段界另案。默认工具执行证据不替代其余缺陷处置，未commit/push。


### 2026-11-13 病例288页眉源顺序（真实样例，完整链进行中）

- **现象与根因**：p2价格在原页位于简介上方，但Stage1索引在简介后。`apply_reviewed_text`按raw索引输出，Popo显式插回顺序不同，EPUB与MD／TeX顺序分叉。`case288-matter-order/red.log` 证明该真实形态。
- **窄修**：`matter_text` 只在有效记录、原始type=header、同页全部普通正文都在其下时设置 `_matter_header_first`；两个raw渲染入口稳定保持该块先行，其余文字／aside／header顺序不变，无标记不动作。先求原类型，再转text，且只比较同页正文；两个实现错误均留日志修正，不做整页y排序。
- **回归**：新增先行正例和后置／重叠负例；旧测试只约束段落独立，按真实页图修正索引期望而非放宽守卫。真实 `case288-price-order` 为价格→简介→馆藏章，与MD／TeX一致，1809被检块missing0、real_loss=0、7nav／断链0。`validation-case288/summary.json` 为29文件1189项、11强制链、全exit0、missing0；三书缓存管线／QC均exit0、21组SHA全等，实际nav10／111／39及各章首已读，四照片注文保持，比较real_loss=0／0／2，第三运行头与注区段界差异已定位、false保留。288 fresh=`a334becd301d443f8dbd221fc46272aa`／readout=`284073844af8445e8e21e166d5d1091b` completed，root0／SDK清理核验；未再报价格顺序分叉，整书仍因尾页角色、并段与TeX等开放问题不接受。`default-case288/callme` 从同一普通草稿复跑中，验证无外层数据兜底，不提升为来源类／整书闭环，未commit/push。


### 2026-11-14 病例289库存与Stage2双层断点（只读证实，Proposed）

- **现象与分层根因**：库存 `_text_note_item` 对1052的1363字返回false，其余三块通过，四块 `runs=[]`；长度上限仍是库存断点。Stage2 `_text_note_candidate` 不设长度上限，不能将库存归因直接外推。对原Popo只读内存副本，1／2／3编号正常，y0=.388/.515/.549、refs=[]、evidence=false，`_classify_text_note_runs` 返回0，四块仍为text。仅放宽长度仍不能保证改型交付。
- **注节证据**：Stage1 idx1757为 `Notes to Chapter 4` header，idx1752为同页Chapter4标题；原页已亲读，编号注节真实存在。当前几何／前置引用守卫无法识别这一形态。
- **提案**：`docs/plans/2026-11-14-endnote-run-evidence.md`。只用章号吻合的原始注节header补充证据，缺来源／歧义／残缺run不动作；需要可选Stage1证据映射接口，非放宽长度或y0阈值。章域过滤、自动绑定、源OCR重复另案。
- **状态**：Proposed，未获实施批准；未改生产代码、类型或bindings，不提升为注文类闭环，未commit/push。


### 2026-11-14 病例290来源附属物工作流（完整链、默认复跑及fresh已完成）

- **反证**：默认288 `239088c150ae4328a1ec4759e4627211`／readout=`0cf34dd7cec44651a69e524ae16d745c` completed。实际价格顺序正确，四部标题／附属已建立；但馆藏章与EAN未恢复，back_matter为空，diagnose为pending_evidence且accepted_exceptions=[]，模型自报pass不成立。
- **根因**：现有工作流未足够明确馆藏贴标、条码与EAN同属来源附属物，模型将其误判为可丢弃内容；并非popo_insert或structure_set缺能力。
- **修补**：新增 `test_default_workflow_preserves_collection_and_barcode_sources`，要求这些附属物不因非作者正文或机器可读而排除，确认后页用现有类型建back_matter，不得因渲染缺陷撤销已证范围。`case290-source-tail/red.log` 为39项中5子条件失败；只补 `bca_runtime/workflow.txt` 后运行时39、边界54、真实传输3通过。
- **状态**：`validation-case290/summary.json` 为29文件1190项、11强制链、全exit0、missing0；三书缓存管线／QC均exit0、21组SHA全等，实际nav7／96／39与各章首已读，四照片注文保持。比较real_loss=3／0／0，英文三项为旧合成“补充前页”标签替换，非正文丢失；`default-case290/callme` attempt=`8cda2cd345804ad58e5e0ddce79b5e7b`／readout=`3f804bf297b143619d79d16a416f5244` completed，root0／SDK清理核验，已自主建立back_cover、插回EAN、保留馆藏裁图并恢复价格顺序。实际Back Cover末为FICTION→EAN、无※，三格式引用一致；21条contd仍pending，compare real_loss=16均归因，不作整书验收。fresh attempt=`c74a8eb884e1463abd8127869502375a`／readout=`1ee975b794e34e71ad1b52415e2e8dae` completed，root0／SDK清理核验，book_accepted=null。独立报告另指出p13源字、p219四行诗段界、p262注销行与MD／TeX前后页段界；主Agent已亲读三张对应页图并核p219／262的实际块与Stage1，逐层分诊，不以报告代替证据。质量门pending、verify／exam未执行、TeX未编译及空框逐核未闭合，不提升为来源类或整书闭环，未commit/push。


### 2026-11-14 病例291 p13源字与p262注销区域（隔离数据样例）

- **现象与根因**：默认290的p13沿用Stage1 `PART I`，同一PDF文字层明确 `PART 1`，其他三部也是阿拉伯数字。p262的 `No longer the property of` 未被Stage1识别，既有条码图只覆盖机器条码，不含该可见行；三项三格式文字覆盖不能证明这两处来源已交付。
- **源字处置**：仅以aggressive源字通道将块34改为 `PART 1`，备份=`20261114-014318-0c18`。重新popo_list取得source SHA=`f510291e9bd19187eae33cbf26e82ae061a705e7d8705c5aa0bc631d32d9e478` 后，仅同步第一条heading attachment的source_sha256和对应说明，备份=`20261114-014558-7e79`；其余三条关系、目标哈希、back_cover与整树不变。
- **区域处置**：先读250dpi原区域，再核400dpi裁图。第一次 `[0.18,0.102,0.72,0.127]` 残留条码数字边缘，未用于交付；最终 `[0.18,0.105,0.72,0.127]` 只保留注销行，不含下一条BPL文本，SHA=`2c03a35131fe5e6c13a5ff2874b681988aeedf5d2d1939252547b19406b6f5b9`。以既有 `popo_insert(mode=image)` 在1883后插入1898，备份=`20261114-014745-db8f`；这是原区域图像保留，不是可检索原字恢复。
- **验证**：实际EPUB章首为PART 1→主标题→正文，back_00为条码数字→注销图→BPL；MD／TeX顺序与引用一致。原资产、EPUB、MD、TeX四份SHA相同；原图与MD图已亲读，TeX图以SHA核验。三格式1808块missing0、附属active_sources=34/454/1242/1582且pending空、nav8。与默认290比较real_loss=0，PART I为boundary、PART 1为real_added，未隐去有意源字更正。其余1882个既有块逐字段相等，仅块34.content和新增1898；结构只改第一条source_sha256／note。
- **状态**：隔离样例完成，未改生产代码、未重跑1190项链、未启动新fresh；不提升为默认OCR／来源类或整书闭环。p219四行诗与MD／TeX前后页段界继续分诊，未commit/push。


### 2026-11-14 病例292缩进诗行与同页段界（完整链与三格式已验）

- **现象与根因**：p219四个源块均 `contd=-1`，但同页逗号／英文小写续行自动规则把独立诗行拼入前序散文及相邻段；p185／186有同型。只在 `_render_popo_body` 修复，不能靠清contd、补空格或全局禁并。
- **修补**：`_indented_source_line_ids` 仅接受同页、同缩进、至少三个连续单行、完整bbox和普通宽度散文锚点；只拦ASCII逗号／英文小写续行，冒号、断引、显式contd和中文分号列表不变。缺坐标、缺缩进、显式contd或其他类型不动作。`stage3_epub.py` 的自动合并分支据此保留源块边界，不改 `_should_merge` 或 `_rule_merge_ok` 的其它调用。
- **RED／负例**：两个真实形状分别从3段、4段要求恢复为前散文＋四诗行＋后散文共6段。缺bbox、缺缩进、显式contd、冒号／断引及中文分号列表负例保持。第二版曾触及朱书38处分号列表合并，未接受；收窄后朱书80→80、第三书61→61，英文20→7，仅p185／186／187／219受影响。p187原页已在 `_bca_previews/20261114-024255/page_p187.png` 补读，独立诗行确证；冒号／断引旧路径的保留不视为整页版式全复原。
- **验证**：`validation-case292/summary.json` 为29文件1197项、11强制链、全exit0、missing0。三书缓存管线／QC0、21组SHA全等；实际nav7／98／41及各正文单元章首已读，四照片注文各一次且MD／TeX在，比较real_loss均0，第三missing_real=2保持。候选三格式逐行读回诗行，字符与5-gram零损失、段数+21、1808块missing0、nav8、四条附属active／pending空。
- **独立数据边界**：p185前序1267.contd=1268按原页单块清除（备份20261114-021817-e30a），只算隔离数据修正；默认BCA与fresh仍待后续，不提升为段界类或整书闭环，未commit/push。


### 2026-11-14 病例293–294前后页段界与来源执行链（完整链已验，默认进行中）

- **分诊**：p6书目与p10 imprint/ISBN主要为显式contd；p262馆藏数字→BPL也是显式关系。p263出版社网址→p264 praise则是跨页自动合并。初探“全部自动规则合并”不准确，不能沿用诗行修复或全局禁并。
- **修补**：`stage3_epub._render_popo_body` 新增 `preserve_back_cover_blocks`，仅显式封底保留独立文本块；合法显式contd仍可合并，afterword和正文路径不变。`stage3_export._extra_units` 只在 `it.type=back_cover` 时开启。导出85项只有目标反例RED，显式contd和其他后页类型负例保持。
- **隔离数据**：原页逐项证明后，只清14条错误contd（11–16、20–21、25、28、30–32、1883），备份 `20261114-023228-0564`；文字、类型与其他关系不变。p185前序1267.contd在292另案单块处理，不混入此14条。MD／TeX恢复书目、imprint、ISBN、出版社网址与praise独立行，注销图仍在条码数字与BPL之间；EPUB无段落／5-gram损失，1808块missing0、nav8。质量门21→7，其中两条显式contd，其余页边未完句候选未全清。
- **默认工作流**：新增逐页审查前后页显式contd；独立书目、出版信息、ISBN与馆藏行不得只因非句末或短行并入，只有原页否证才清关系，合法跨页续段保留。裁图前先核完整附属区域所有可见行，不能只裁机器条码漏浅色行，不得与现有文本重叠重复。源字确证后可用aggressive逐条更正，改后重新popo_list并同步source_sha256，target_sha256与其他关系不动。运行时42项通过。
- **验证**：`validation-case293/summary.json` 为29文件1203项、11强制链、全exit0、missing0。三书缓存管线／QC0、21组SHA全等；实际nav10／98／45及章首、四照片注文已读，三书比较real_loss均0，第三missing_real=2保持。`default-case293/callme` 从固定普通草稿运行中，尚无默认自主／fresh结论，不提升为来源类、段界类或整书闭环，未commit/push。


### 2026-11-14 病例295默认源字与区域执行反证（fresh已完成，整书不接受）

- **实际进展**：默认 `default-case293/callme` attempt=`1e9b182667004791bcb9218927d80fee` completed，readout=`c9ba512e63284ff3a9f58518de8afcba`，宿主exit0。模型自主恢复主要部章、前后页来源与22条错误contd；nav10、三格式覆盖与链接通过，real_loss=16逐项归因，质量门pending、book_accepted=null，verify／exam与TeX编译未执行。
- **反证**：实际MD／TeX仍为 `PART I`，模型选择conservative；p262注销行未恢复且没有裁图动作；p185前序1267.contd=1268仍在，首行诗仍被显式关系合并。源字更正和裁图事件检索均为0，不是工具拒绝后未执行，而是默认策略／执行未走到。
- **边界**：fresh attempt=`86f499222898412dab1c4f4e22e62e1d`／readout=`1dc5d21f6824474b935d2d6a5af58b77` completed，root0／SDK清理核验，book_accepted=null。p262漏行与注销章截断已独立确认；其PART I说法与同一PDF文字层PART 1冲突，不采纳为源字证据。TeX跨段引语与全空框逐核仍未闭合，不能把完成当接受。默认、来源类、段界类及总Goal未闭环，未commit/push。


### 2026-11-14 病例296馆藏区域与默认执行缺口（样例已核，默认待复跑）

- **根因**：p262的 `No longer the property of` 未被Stage1识别，旧裁图还截断WITHDRAWN，完整原页与产物图均已亲读。fresh293同时确认整书不接受；其PART I说法与同一PDF文字层 `PART 1` 冲突，不采纳。
- **修补路径**：替换旧图会与raw Stage1图重复，故保留原条码图与数字、BPL文本，只补左缘断笔与注销行。空白右图及过窄无字条带全部弃用，最终以 `[0.19,0.025,0.23,0.09]` 左缘补片（1898，SHA `6f702303…2e34`）与 `[0.18,0.105,0.72,0.127]` 注销行（1899，SHA `2c03a351…f5b9`）插入，成品已亲读。
- **验证**：EPUB／MD／TeX均为补片→原条码图→数字→注销行→BPL；原1883块逐字段相等，仅两图新增，1809块missing0、nav10、比较real_loss=0。图像不是可检索原字恢复。
- **默认执行约束**：pdf_read文字层＋高清页图＋来源体例交叉核字，已证错字必须执行aggressive及source_sha256同步；不得只围绕空文本框，须对照旧裁图bbox补未覆盖可见内容；自动行组守卫不覆盖显式contd，诗行组首的错误关系按原页单块清除。运行时45项通过；`validation-case296/summary.json` 为29文件1206项、11强制链、全exit0、missing0。三书缓存管线／QC0、21组SHA全等，实际nav10／109／39及章首、四照片注文已读；第三书3项差异与missing_real=2保留并归因。默认 `default-case296/callme` 已完成但未自主解决源字、馆藏区域与显式contd，不称来源类／段界类或整书闭环，未commit/push。


### 2026-11-14 病例296默认复跑与独立fresh反证（均已完成，整书不接受）

- **实际反证**：默认attempt=`42c10e7933ef4db1b6e90388c38eeb91` completed，readout=`4e62d2f54c704dd5a44dc4e6f245a254`，宿主exit0；input确认新增约束已加载，但实际 `PART I`、1267.contd=1268未变。主要结构与22条contd有改善，默认源字与组首问题未解决。
- **来源行损伤**：模型以 `popo_update` 将1884原 `Boston Public Library.` 合成改写为 `No longer the property of Boston Public Library.`，不是独立原字或区域图恢复；没有新增裁图资产，破坏两行来源边界。另自报一批contd写操作未先单独dry-run，快照不能替代该步骤。
- **独立fresh与反证**：`review-case296/callme` attempt=`4ada9a4002a94470b466a0becf231b95`／readout=`e162a738315b4f829cd6d5eb429f5d81` completed，宿主exit0，`book_accepted=null`。格式覆盖／链接通过，质量门5条pending、固定原草稿real_loss=17、exam未执行。报告虽称“源文完整”，但PDF文字层为 `PART 1`，实际MD／TeX仍为 `PART I`；1884原BPL行被合成改写，旧图与数字行是独立资产／文本，故其图像覆盖及来源通过说法不能采纳。TeX引号、前页段序及条码图问题另按原页分诊。
- **后续边界**：297已恢复原BPL原文并只补真实区域。默认须禁止拼接邻块冒充漏行、禁止报告规范化写法代替源字更正；每批写操作独立dry-run。默认、来源类、段界类及总Goal未闭环，未commit/push。


### 2026-11-14 病例297来源行边界复原（隔离样例）

- **现象与根因**：默认296将1884原 `Boston Public Library.` 与上一漏行合成 `No longer the property of Boston Public Library.`，改变来源行边界；没有新增裁图，也没有源字更正动作。
- **处置**：先以 `popo_update` 恢复1884原文，备份 `20261114-033812-a15a`；再插入1898左缘断笔和1899注销行，不替换旧条码图、不拼接邻块、不使用空白右图或无字条带。
- **验证**：三格式顺序为补片→原条码图→数字→注销行→BPL，1809块missing0、nav8，图片SHA与case296相同并已核读。与错误默认版比较 `real_loss=1`，因为合成句改为真实区域图，content_preserved=false保留，不伪称可检索原字恢复。
- **状态**：仅隔离样例，证明现有工具可恢复来源行边界；默认能力未证，fresh296已完成但其来源通过结论被实物否证；后续默认复验未结束，未commit/push。



### 2026-11-14 病例298默认执行约束与确定性验证（默认与fresh已完成，整书不接受）

- **根因**：病例296的 `input.json` 已证明旧提示送达，实际却仍出现漏行拼入1884邻块、实际PART I在报告中被写成PART 1、连续编号误读未交叉核正，以及批量contd操作缺独立dry-run。不是工具缺失，不能靠重复相同提示解决。
- **TDD**：新增四个默认任务消费边界回归，先得到4测试／13个子断言预期失败，证据 `case297-workflow/red.log`。仅改 `bca_runtime/workflow.txt`：漏识别行不得并入相邻已有块content，保留原行边界与source_id，缺独立原字时以真实区域图保留；报告规范化写法不能代替源字更正，aggressive及source_sha256同步后须读实际三格式；连续编号中字母I/l与数字1混淆须对照文字层与全书体例，不得只凭单张页图；任何批量写操作先独立dry-run，快照不抵该步骤。运行时49项通过，未改渲染、段界、绑定或工具守卫。
- **确定性验证**：`case297-workflow/validation/summary.json` 为 **29文件1210项、11强制链、all_exit_zero=true、missing_test_counts=[]、failed_files=[]**，含真实MCP。三书显式缓存管线／QC均exit0，21组源文件到QC副本SHA一致。QC黄灯和第三missing_real=2保留，不能写成整书通过。
- **三格式亲读**：本轮实际nav **7／96／43**，各XHTML章首均已读，朱书四张照片注文EPUB各一次且紧随图片，MD／TeX均存在。与上一版EPUB比较，英文real_loss=3均为合成“补充前页”标签替换，朱书／第三书均0；比较器英文false保留。普通Stage2仍有标题／层级／Notes范围波动，不把这些波动归功于本轮提示窄修，也不扩大为结构修复。
- **默认与fresh反证**：默认attempt=`b123b2a5e1e94f5d8df31d67dff0fdc4`／readout=`fcd82d591381469fa979d55c2c336d9f` completed，fresh attempt=`29c5e57b0d604af6af769eb75ee6e0a2`／readout=`8f567417c7374c918f86a60e3e6a3661` completed，宿主exit0、`book_accepted=null`。源字更正0次，实际仍为PART I、1267.contd=1268，5次写入缺对应dry-run。新漏行裁图在三格式保留，WITHDRAWN左右切边未补齐，裁图下沿与BPL字头重叠。fresh独立确认PART 1及馆藏缺陷，整书不接受。首次prepare因命令输出未启用UTF-8使中文路径乱码而被复制前校验拒绝，没有写入书籍；修正后成功。默认能力、来源类、段界类及总Goal未闭环，未commit/push。


### 2026-11-14 TeX跨段引语（分诊，Proposed未实施）

- **现象与来源**：p33块125含9个ASCII双引号，末尾跨段引语未闭；126含2个，`contd=127`；127在p34含1个闭合。125却没有显式contd，真实的跨段引语不完全等于显式续写链。原p33页图末尾 `re-` 没有闭引号，Stage1块126却多一个，不能用规范化报告替代源字证据。
- **边界裁决**：仅在显式contd链传递TeX引号状态不足以覆盖该样例；不得为消除奇数引号新增125.contd、全局转换或合并段落。现有 `_emit_tokens_tex` 单段奇数不转换的问题保留，跨段角色与证据规则仍Proposed。
- **证据与状态**：`case297-workflow/tex-source/{stage1-p33,stage1-p34,pdf-p33,pdf-p34,popo-p33-34,popo-contd}.json`，两页实际图已读。未改生产代码、未重跑1210项链，未commit/push。


### 2026-11-14 病例299显式contd进入独立单行组的只读候选（完整链已验，默认与fresh已完成，整书不接受）

- **根因**：默认297与fresh297仍漏PART I与1267.contd=1268；5次写操作缺对应dry-run，WITHDRAWN切边和裁图重叠未闭合。既有contd_chain只判悬空／断链／不支持，不能提示进入独立诗行组首的声明。
- **窄修**：`bca/scan_tools.py::_contd_chain_impl` 复用 `stage3_epub._indented_source_line_ids`，只在普通宽度散文锚点、同页同缩进至少三个连续单行、目标为组首且源不在组内时，新增 `indented_line_group_entry`／medium。组内已有显式contd、缺bbox／缩进／锚点不报；只报待核，不认定诗行、不清contd、不改段界。
- **RED→GREEN**：新增3测试，旧实现1失败、两个负例通过；固定普通草稿由6条既有unsupported变为6旧＋1新1267→1268，三书探针仅命中这一条。相关扫描97／67项通过，源SHA不变。`case299-indented-gate/validation/summary.json` 为 **29文件1210项、11强制链、全exit0、missing0**，新增专项另计，不虚加29文件数。
- **真书三格式**：缓存管线／QC均0、21组SHA一致；实际nav10／98／45及各XHTML章首已读，四照片注文各一次且MD／TeX在；与上版比较real_loss均0，第三missing_real=2保持，普通结构波动不归功本候选。
- **默认与fresh**：默认attempt=`7b61944e3b6140da90c6edb2e599a898`／readout=`3f524bf8eea248ac9d8c5e42506b383a` completed，fresh attempt=`05e837cbd92240bfa5b6b8f673e95a7e`／readout=`5679b71f233140fea95cfd2cbef35eee` completed，book_accepted=null。p185诗行已在三格式恢复，33次写入均有对应dry-run；源字更正与裁图均0次，PART I与p262漏行仍在。fresh独立确认整书不接受，模型“可接受”不采纳。只读检测通过不等于自主修复，整书与段界类不闭环，未commit/push。


### 2026-11-14 病例300部标题编号OCR只读候选（完整链已验，默认与fresh已完成，整书不接受）

- **根因**：默认299／fresh299确认PART I与p262漏行仍在，p185已恢复。既有heading_coverage只覆盖目录／标题缺失与页码层级，不报有效附属标签中的编号混用。
- **窄修**：`bca/scan_tools.py::_heading_label_ocr_candidates` 直接读取有效 `heading_state` 标签，同前缀下字母I/l与至少两个阿拉伯数字同伴才给 `heading_label_ocr_suspect`／medium，要求核文字层和体例，不自动改源字；统一罗马数字、无有效关系或同伴不足不报。
- **失败与TDD**：首次因夹具缺目录出现ERROR，修夹具后得到混合编号无候选的真实RED，统一罗马负例通过。实现先误用被过滤的块表，再误用吞空白 `_norm`，又遇分组索引错误；改为直接heading_state而非继续复杂范围模型。真实读回另发现文字取同组末项，新增 `text=PART I` 失败断言后修正。最终相关扫描74／67项通过；真实候选只有34／PART I及454,1242,1582，源SHA不变。
- **验证**：`case300-label-ocr/validation/summary.json` 为 **29文件1210项、11强制链、全exit0、missing0**（专项另计）。三书缓存管线／QC0、21组SHA一致；实际nav7／96／45及章首、四照片注文已读；英文real_loss=3为合成“补充前页”标签，朱书／第三0，第三missing_real=2保持。
- **默认进展与反证**：默认attempt=`4aa59bb21277414dbcde6db8213bdc22`／readout=`7447935e70004cb3ab1a8048e470bbeb` completed，fresh attempt=`a4578af7118b492d8b8cae5f920d9eda` completed，readout=`2ead4074cd034cc885b39d7602b8ca84`，book_accepted=null，整书不接受。PART 1已进入三格式，source_sha256=`f510291e…e478`同步、active_sources四项／pending空，p185恢复，漏行裁图已插入。最终删除原始1882使EPUB由Stage1恢复旧图而MD／TeX缺图，形成新来源缺口；一次裁图缺独立dry-run。整书不接受，未commit/push。只读候选不等于自主修复，整书、来源／段界类及Goal未闭环，未commit/push。


### 2026-11-14 病例301正文奇数引号的语境化发射（完整链、三书与定向字形已验，fresh已完成，整书不接受）

- **现象与根因**：`_emit_tokens_tex` 遇单段奇数ASCII双引号整段不转，真实跨段引语留下裸引号；125.contd=-1，不能靠新增contd或合并段落消缺。
- **窄修**：仅正文发射器对奇数引号按明确语境确定开／闭方向，偶数沿用原路径；`_tex_quotes`、标题／caption／脚注、数学区、EPUB／MD及段界不变。`re-"hearsed` 断词先被误判开引号，新增RED后从开引规则去掉ASCII连字符，宁可保留原始歧义。
- **TDD与实物**：真实p33片段等4个RED后转绿，英寸、数学与断词负例保持；专项22／导出88项通过。隔离副本源Popo／structure SHA不变、MD不变，EPUB比较real_loss=0。TeX裸ASCII由fresh原62行变为扫描4行，其中2行preamble声明误报、2行断词／原直弯混用歧义保留。定向XeLaTeX一页亲读方向正确；整书编译另有旧 `\par` 标题参数错误，未改无关语义、未称整书编译通过。
- **验证**：`case301-tex-context-quotes/validation/summary.json` 为 **29文件1213项、11强制链、全exit0、missing0**。三书缓存管线／QC0、21组SHA一致；实际nav7／108／39及章首、四照片注文已读。第三2项差异为 `Notes to Introduction`（Stage1 header）与已定位长注文，false保留，第三missing_real=2保持。
- **边界**：候选readout=`07e0efea1e134bfea226e36a3afe0877`，fresh attempt=`f4144fb0e5ab47dfbae1c7eb6d89fa86` completed，readout=`eb2e387b214b4d0389c9b8b24762f10f`，book_accepted=null。另证p187诗行合并与 `siia→süa`（块1281）待处理；其PART I罗马数字说法与PDF文字层冲突不采纳。引号窄能力与真实样例成立，来源／段界类、整书与总Goal不闭环，未commit/push。


### 2026-11-14 病例302先导标题的TeX参数边界（完整链、三书与整书编译已验，fresh已完成，整书不接受）

- **现象与根因**：`stage3_export.render_unit_tex` 在 `\chapter*`／`\part*` 的短参数中插入 `\par`，整书编译于首个部标题处中止，与病例301正文奇数引号是不同缺陷。
- **TDD与选择**：有效preamble对照 `\par` 失败、`\newline` 与 `\protect\newline` 均可，选最小 `\newline`；先RED验证原 `\par` 不再出现，TOC和主标题语义不变。相关heading19／export88项通过。
- **实物与编译**：隔离副本源Popo／structure／MD不变，EPUB real_loss=0。整书XeLaTeX成功179页，实际章首PART I与主标题分行清晰。夹具最初缺preamble的无效失败未当作RED；工具在tex目录内运行引起目录锁，改从仓库根重渲，未删除目录或强杀进程。
- **验证**：`case302-heading-par/validation/summary.json` 为 **29文件1214项、11强制链、全exit0、missing0**。三书缓存管线／QC0、21组SHA一致；实际nav7／98／40及章首、四照片注文已读。朱书一项书名结构差异false保留，第三missing_real=2保持。
- **边界**：候选readout=`422133ed775f44ceb2c08d16baafdac1`，fresh attempt=`7196fe327c8d493e99b94847d20107de` completed，readout=`b407188bfe02414191d11f480c0114bb`，book_accepted=null；fresh未编译，不能据此声称独立编译通过。仅证明先导标题编译能力，p187诗行、siia→süa及馆藏图版缺口另案，整书与总Goal不闭环，未commit/push。



### 2026-11-14 病例303意大利语源字恢复（隔离样例与真实fresh已封存，整书不接受）

- **来源与操作**：p186原页证明块1281应为 `la conoscenza süa al mio 'ntelletto;`，页图SHA=`94a98fecd2bc24e18a2b1e5bc0a93806236cfe1c967e3b0c1862b73bff3a230d`。`controlled-case303/callme` 从default-case300复制，使用aggressive源字通道仅改content。首次dry-run缺顶层evidence被拒绝，补齐后dry-run→apply，备份=`20261114-055029-12a7`，三格式重渲备份=`20261114-055030-add6`；新块SHA=`4b2c0b3445a58c7af5a6bd8215111ca6907d8cf311afdf2062341c49ec2d4930`。此块不是heading attachment来源，无需同步关系。
- **字段审计**：旧临时脚本比较字段名集合而不是字段值，`only_content=false`不是书籍回退；后续又以内联中文路径和错误顶层／id假设取得两次脚本错误，均未写书。`case303-siia/audit_fields.py` 改从run.json取路径，按实际列表和id逐字段比较：1883块只有1281.content不同，其余1882块全字段不变；structure、stage1_engine、raw content_list字节一致。注入page变化的反例能被检出，见 `field-audit.json`。
- **产物**：实际EPUB／MD／TeX均已读回 `süa`，PART 1与p185独立诗行保持；三格式1809块missing0、consistent=true、active_sources四项／pending空。与default-case300比较保留real_loss=1，是有意源字更正，不能写成零差异。修后readout=`8e16807bd6a6429585016d87773a5385`，质量门5条pending，book_accepted=null。
- **独立复核**：首次fresh attempt=`38f6eeba35694f91a92cea68444f49bc`／readout=`c18ed4cff76d4660bee31d5803c59169` completed，但全文件SHA审计证明prepare误取 `run.json.source` 的旧default-case300（Popo SHA=`684d0f3a…1815`），不构成修后复核，旧run保留。真实修后 `review-case303-r2` attempt=`4c44ca36cb8d4cce926c65c0629a362d`／readout=`01fc68011d884b48873a613eebb2b89e` completed，root0／SDK清理核验；修后work全文件SHA及baseline保持，EPUB实际含 `süa`，但p262馆藏图三格式缺口使整书不接受。模型未逐项证明该字，不能冒称独立逐字确认；其质量门pass说法与readout的pending_evidence／accepted_exceptions=[]冲突，不采纳。修后复核须直接复制controlled当前work而非历史run.source，未改生产代码或冒称重跑1214项链；仅隔离样例，默认源字类、整书与Goal不闭环，未commit/push。

### 2026-11-14 病例304缩进单行组的冒号与混合引号（只读分诊，Proposed未实施）

- **现象与根因**：p187的1291–1295均contd=-1，原页为五行独立意大利语诗行。现有几何行组包含1291–1299，但 `source_line_boundary` 明确排除冒号与断引：1292冒号使1293并入；1294弯开引号与1295 ASCII闭引号无注号时不配对，继续吞入1296–1298。EPUB实际DOM及MD／TeX已读，文字存在不代表来源行边界保持。证据 `case303-siia/{p187-locate,p187-epub-read,p187-pdf}.json` 与原页图；PDF文字层本身损坏闭引号，不能据此替换源字。
- **提案边界**：若获批准，只在同页、相邻、无显式contd且已由 `_indented_source_line_ids` 证明的源块组内讨论冒号边界及已闭合引语对的后续边界；普通冒号引语、缺几何的混合引号、显式contd、中文分号列表保持。不得全局等同直弯引号或全局禁合并；`verse`仍只是注释扩展位，不借作新架构语义。必须先用真实形状RED并补齐普通续接负例，再决定最小实现。现有测试明确保留其中一些合并，所以此处仍是提案。
- **状态**：仅只读分诊，见 `case304-line-group/triage.json`。病例196章域过滤与197注节证据接口仍为Proposed，本轮未写代码、类型或bindings；未重跑1214项链，未commit/push。



### 2026-11-14 病例305跨页问号后的词间空格（完整链、默认与fresh已验，整书不接受）

- **来源**：p145原页以 `Where were you in my childhood, Oliver?` 结束，p146以 `which was yet another way…` 开始。块998／999均contd=-1，跨页自动合并不是显式声明修复。PDF文字层与两页页图均已读，证据 `case305-page-join/{source-blocks,pdf,render}.json`。
- **根因**：三格式共享 `_render_popo_body` 与 `_dehyphen_join`；后者只在ASCII字母／数字边界补空格，`?` 接ASCII字母直接相连，实际MD出现 `Oliver?which`。`red_probe.py` 的真实直接拼接与渲染均 `..._correct=false`；CJK直拼与21<sup>st</sup>负例保持。首次导入路径错误已修正，不当作RED；有效日志 `red.log`。
- **窄修与TDD**：`stage3_epub._dehyphen_join` 只在 `?` 后接ASCII字母时补一个空格，不改变是否合并、源文字、段界、引号或verse。正式 `test_question_mark_cross_page_join_adds_space` 在89项中取得1个预期FAIL，修后89项全绿，CJK直拼与21<sup>st</sup>负例保持。
- **真实三格式**：隔离副本dry-run后重渲，备份=`20261114-062824-8c55`。源Popo／structure／Stage1／raw清单SHA保持，EPUB block540为 `Oliver? which`，只变chapter_001；MD／TeX各只增一个空格，`süa`保持。三格式1809块missing0、比较real_loss=0、EPUB 9文件／8nav／断链0。探针曾误选另一段 `C'è Oliver?`，初版误报保留，v2按完整句读回，未扩大生产修复。
- **验证与边界**：`case305-page-join/validation/summary.json` 为 **29文件1215项、11强制链、全exit0、missing0**。三书缓存管线／QC0，21组SHA一致；实际nav **10／98／39** 与各XHTML章首已读，四张照片注文保持，三书比较real_loss=0，第三missing_real=2及普通Stage2波动不归本修复。默认attempt=`40137ead876d4582b45abaf9bd761852`／readout=`af59c7fc10dc4ea0a0048012094af55e` completed，root0／SDK清理核验；实际三格式均读回 `Oliver? which`。事件审计为26 dry／28 apply，17配对、**11次apply缺独立dry**（9裁图、2重渲），模型“写入均dry”不采纳。fresh attempt=`faad4097a408493596d4b9b63ecedaf8`／readout=`ba034327069b4455b785c41bbe6260a7` completed，修后work及baseline SHA保持。fresh另证p9出版者两行未送达；实际p262浅色行与306源字仍未闭合，其断词规则归因与Stage1原文冲突不采纳。仅证明问号拼接窄能力，整书、段界类与Goal未闭环，未commit/push。



### 2026-11-14 病例306断行连字符的源字与加工边界（只读分诊，未写入）

- **来源**：p15原页为 `sun-/glasses`，p16为 `name-/sake` 与 `Christ-/mastime`；p172末段跨至p173，原页为 `man-/woman whose man-woman`。PDF文字层与页图均亲读，见 `case306-hyphen-triage/{pdf,render}.json` 及实际页图。
- **根因**：块39、48、1216的Stage1文本已与Popo完全相同，分别含 `sun-glasses`、`name-sake`、`Christ-mastime`、`manwoman`。这些不是 `_dehyphen_join` 在块边界产生的字符，不能再扩305的helper；原始词形与真实复合词需分别处理。
- **边界**：默认305已完成但未修三块四处源字；病例308已在隔离样例以aggressive更正这些字符；同块第二个正确 `man-woman` 与其他字段必须保持。未改生产代码、书籍数据或新增词法规则，不实现全局去连字符；未重跑1215项链，整书与Goal不闭环，未commit/push。



### 2026-11-14 病例307只读写入配对审计（完整链、默认与fresh已验，整书不接受）

- **根因**：`default-case305` 模型声称写入均先dry，但实际事件为26 dry／28 apply，仅17次apply有相同参数的前置dry，**11次apply缺独立dry**（9裁图、2重渲）。seq713重渲和seq349裁图均有written=true，证据 `case305-page-join/default-write-audit.json`。这不是源码指纹缺失，而是执行与报告／自验的缺口。
- **最小提案**：`bca_runtime.events` 增加纯只读配对汇总，`readout` 在既有attempt_metrics中携带结果，工具名取当前registry的write标签。每次apply须匹配更早、相同规范化参数（除dry_run）的独立dry；不重复消费同一dry，不把不同参数当同批。非法参数显式invalid，不判合规。不新增工具、不阻断写入、不改书籍或book_accepted／检查分类。
- **实现与验证**：`bca_runtime.events.summarize_write_calls` 以registry当前write标签审计同参数dry→apply，`readout` 在既有attempt_metrics携带结果；snapshot create按apply、diff/list忽略、rollback按dry_run，非法输入显式invalid。两个预期RED后runtime50项转绿，快照反例后51项通过；`case307-write-audit/validation-r2/summary.json` 为 **29文件1217项、11强制链、全exit0、missing0**。真实case305仍26 dry／28 apply、17配对、11缺独立dry，readout=`bb8d3ca929604ab89a0ec96c3801c711` 的write_audit=false。三书缓存管线／QC0，21组SHA一致，实际nav **10／96／45** 及章首已读，四图注保持，比较real_loss均0，第三missing_real=2保持。默认首次attempt=`f8efe88c9da44fecaa8c3faf78de6cb1` 因供应方无效JSON失败，失败readout=`752e70e9d9dc4cf78f8addbc24741072`；同session恢复attempt=`8db7eed457304c0ab1be958200bae40d` completed，readout=`fcf26790860d4b85ad87d9939eed2212`，但25 dry／30 apply中有 **13次apply缺独立dry**，模型“全部先dry”不采纳。p9、PART I与306源字未闭合，整书不接受。fresh attempt=`3789fded87364e3bb54fe5733849265e`／readout=`6831f043c80a461185a2803b7d90b967` completed，root0／SDK清理核验，work及baseline SHA保持；fresh另证p2馆藏贴标缺失、PART I、两处多余引号和前页contd粘连，accepted_exceptions=[]，整书不接受；只读审计不新增工具、不阻断写入、不改book_accepted，未commit/push。



### 2026-11-14 病例308出版者行、断词与浅色馆藏行（隔离样例与fresh已验，整书不接受）

- **p9来源恢复**：原idx20／21以两个after_id=19连续插回1896／1897，备份=`20261114-071147-e3ae`。实际EPUB为作者→FARRAR, STRAUS AND GIROUX→NEW YORK，footer来源标签与原始顺序保持，MD／TeX同样读回。
- **源字边界**：39／48／1216仅以aggressive改content，恢复sunglasses、namesake、Christmastime与man-woman，备份=`20261114-071429-b866`。同块第二个正确man-woman保持，未扩大 `_dehyphen_join` 或新增词法规则。旧“去连字符规则误留”归因与Stage1原文冲突，不采纳。
- **真实区域图**：p262浅色行以既有坐标裁出，PNG SHA=`d9a379ec69cdf6770303fe70625ff5cad6ddca650e1796e511f8880ef3e752be`，亲读源区域与成品图后，在1883后插入1898，备份=`20261114-071828-4fd0`。原条码图、数字和BPL行保留，未冒充可检索原字，未新增图片身份恢复契约。
- **守恒与产物**：1884块仅三个新增块与三个既有content变化，其余1878块、structure、Stage1引擎及raw清单不变；无heading attachment源变更，无需同步。三格式重渲备份=`20261114-072007-cfaf`，格式1809块missing0、consistent=true、断链0，比较real_loss=0／display_changes=3，源字差异保留。修后readout=`af969397534c4f7cb7238a3b4116d032`；fresh attempt=`dfdb422c782a49ae9b2cb14095107294`／readout=`c78513c9ef3145ad8627cb3807ac3b51` completed，root0／SDK清理核验，p9与p262经独立复核，work及baseline SHA保持；质量门5条pending、accepted_exceptions=[]，整书不接受。仅隔离样例，未改生产代码或冒称另跑1217项链，默认来源类与Goal不闭环，未commit/push。



### 2026-11-14 病例196／197批准边界复核（仍Proposed，未实施）

- **病例196**：`case196-chapter-map.json` 的p29块68与p78块176的1号候选均指向Introduction注465，confidence=medium，并明确提示同号歧义。当前章节归属与结构校验不能替代语义裁决；不提高置信度、不扩大距离、不批量绑定。章域过滤提案仍未批准。
- **病例197**：p276原页有 `Notes to Chapter 4` 与1–4连续注文。`inventory-run` 为1052的1363字被拒、runs=[]；`stage2-run` 为refs_before=[]、evidence=false、classify_changed=0。`stage2_common._classify_text_note_runs` 仍只接受blocks/toc_pages，没有原始注节header证据入口；`bca.footnote_tools._text_note_item` 仍保留1200上限，两层断点不可只调阈值。注节证据提案仍未批准，未改代码、类型或bindings。
- **边界**：两份提案继续Proposed。未获上传授权的两本新留出书仍不能选书上传，已见第三书不算新留出。后续只读核第三书missing_real=2是否另有可窄修根因，未重跑1217项链或冒称类闭环，未commit/push。



### 2026-11-14 病例309第三书p4副书名、作者与出版社行（隔离样例与fresh已验，整书不接受）

- **根因**：QC `missing_real=2` 是p4副书名与作者未进入Popo，不是注文；p4还有出版社footer。EPUB已通过raw fallback保留副书名与作者，MD／TeX缺失，不能将QC两项直接说成整页丢失。`case309-missing-real/{missing-real,p4-diff,front-read}.json` 与原页已核。
- **窄操作**：只插idx6／7／8为1933／1934／1935（before_id=9），备份=`20261114-074902-010d`。主书名idx5已由其他来源保留，不重复插入、不新增标题语义。原1925块逐字段不变，structure／Stage1／raw清单保持，idx8仍为footer。
- **产物**：三格式重渲备份=`20261114-075003-adc4`，实际依次读出副书名、作者与出版社行，主书名不额外重复；1900被检块missing0、197注文一致、45nav断链0，QC missing_real=0，比较real_loss=0。修后readout=`6a00790ab05f40419ca4980690f463d1`，fresh attempt=`9e6ee3be7a2b494daffd7e5704234962`／readout=`8374c44bc86746f0b9972c6cb4ca2a09` completed，root0／SDK清理核验，修后work及baseline SHA保持；格式／链接pass、QC0、45nav断链0、exam未执行，质量门pending，原草稿比较fail。独立复核另证p4主书名idx5未归账，来源摘要total=1，Notes段序／页眉／索引OCR等其他问题未闭合。仅隔离样例，未改生产代码或冒称另跑1217项链，默认来源类与Goal不闭环，未commit/push。



### 2026-11-14 病例310重页检测误删书名页（通用窄修、默认与fresh已验，整书不接受）

- **根因与RED**：`_drop_duplicate_pages` 只比较归一文字8字shingle，日志实际以P4与P1相似度1.00丢弃书名页。直接转换真实P1／P4得到7块，旧实现只保留P1四块。首轮夹具误含已被转换层过滤的短footer，未复现1.00；修正为精确输入后取得 **66过／2挂**，保留原错误日志 `red.log` 与有效 `red-exact.log`。
- **版式证据**：文字阈值与比较窗不变，至少两个普通块按阅读顺序同文同型、归一化bbox各边差≤0.01；普通块数量／文字不合、缺或非法几何、孤块均不删。连续page_footnote仅在去白原文及联合bbox一致时容许拆分差异。第三书P1／P4不同书名版式保留；《民法总论》P555／P557已亲读为同一正文页，轻微坐标差及脚注拆分后P555九块保持、P557十块丢弃；P74／P75的“原书缺页”短标签都保留。
- **验证**：真实重页在旧精确实现取得 **69过／1挂**，最终结构回归 **70过／0挂**；`case310-duplicate-pages/validation-r3/summary.json` 为 **29文件1222项、11强制链、全exit0、missing0**。三书缓存管线／QC0、21组SHA一致，missing_real均0，实际nav **7／98／41** 与各正文单元章首、四张照片注文已读。P4的Stage1 idx5–8均在三格式按原序保留。比较保留英文3个合成前页标签与第三书3项结构差异，逐项归因不归功本守卫。默认attempt=`7ed576a621a84499b5d761250a473ca9`／readout=`e09628a12faf4ed995f8bbeaf22ec18e` completed，root0／SDK清理核验，P4四来源恢复、格式／链接pass、QC0，质量门pending、原草稿比较5个合成标签差异、exam未执行，整书不接受。写入审计6 dry／11 apply，仅4配对，另有7次apply缺独立dry，模型“均先dry”不采纳。fresh attempt=`c544d44d9fa445f4a2ffd93987afe2fb`／readout=`f2a3ab07c4a84b1f82ac37ba1b698e78` completed，root0／SDK清理核验，work／baseline／PDF与Popo SHA保持；格式／链接pass、来源total0，质量门pending、原草稿比较fail、exam未执行，整书不接受（7个nav缺项、697个marker未绑、索引OCR等）。67个代码指纹已核；整书、来源类与Goal不闭环，未commit/push。


### 2026-11-14 病例311短出版社footer的确定性恢复（通用窄能力与真实三格式已验）

- **根因**：310恢复P4后，三块原text进入Popo，但短出版社行仍因 `popo.convert` 的80字下限被过滤，三格式缺失；不能继续靠整页无Popo时的raw fallback偶然保留。
- **窄修与TDD**：`_front_imprint_footer_ok` 仅在前15页、页底、全书去白唯一、非同页重复、非圈码注文且下一页原始text同时含Copyright／Press证据时恢复普通text；source_label=footer、原字、bbox、source_id保持。真实出版社形状在67项转换测试中取得1个FAIL，修后67项全绿；重复、页顶、普通页脚、后页及无版权页证据均不恢复。Stage3沿用同页唯一bbox与原文一致的恢复通道，无contd时独立成段，不新增标题语义。
- **产物与边界**：最终P4四个source_id对应idx5／6／7／8，三格式均按主书名→副书名→作者→出版社行读回；EPUB footer在版权段前独立输出。检查器先误取MD／TeX元数据副题、再误取p14半书名，已改为第二处大写书名锚点，未改书籍规避失败。病例310的1222项完整链覆盖本轮改动，默认与fresh尚未结束；Notes段序、页眉、索引OCR等开放，未commit/push。



### 2026-11-14 病例312 Popo源码指纹缺口（证据层窄修与fresh已验，整书不接受）

- **根因**：默认310的input包含Stage2与workflow指纹，但 `bca_runtime.runner` 只收集bca、stage*.py等，未包含实际参与转换的 `popo/*.py`。不能把仓库PYTHONPATH与Stage2指纹相同写成convert指纹已核。
- **RED→GREEN**：fake-host新增 `test_input_fingerprint_covers_popo_conversion`，旧实现52项中仅目标FAIL；runner现将 `popo/*.py` 纳入既有SHA清单，52项全绿。权限、提示和书籍处理不变。`case310-duplicate-pages/validation-r4/summary.json` 为 **29文件1223项、11强制链、全exit0、missing0**。
- **边界**：旧默认的convert未记录如实保留，未热改正在运行的宿主。fresh attempt=`c544d44d9fa445f4a2ffd93987afe2fb`／readout=`f2a3ab07c4a84b1f82ac37ba1b698e78` completed，67个代码指纹已核convert／Stage2／runner／workflow与当前一致；fresh来自默认实际work，Popo=`7454d103…04ee8`、Stage1与baseline保持。三书最终管线／QC0，nav7／96／43的逐项差异已读，旧结构波动不归指纹修复。整书与Goal未闭环，未commit/push。


### 2026-11-14 病例313索引两处OCR漏字（隔离样例与同会话fresh已验，整书不接受）

- **根因**：block1929（p333、source_id=:2758、type=text）把原页 `112, 240–41n7` 识别为 `112–41n7`，把 `to seem authentic` 识别为 `to see authentic`。PDF文字层与700×362原页裁图SHA=`a5030f6720269e3d469f25ee2c09781f96cddd55e14df8e956f12e2ccdef20b8` 同时支持；Stage1／Popo同错，三格式只是继承，不是渲染损伤。
- **否决不通用规则**：`268–69n57`、`240–41n7` 等合法缩写范围使“数字倒序→漏逗号”不成立，不能猜补数字，未新增候选检查或源字匹配规则。
- **隔离操作**：从默认310实际work另备controlled-case313，baseline仍为原普通草稿。仅以aggressive对1929一次合并更正两处，dry-run后apply备份=`20261114-090544-07c2`，重渲备份=`20261114-090545-6f8d`。1928块中仅1929.content变化，其余1927块、structure、Stage1/raw及heading attachments保持，源图复制SHA一致。
- **产物与边界**：EPUB实际back_02块320、MD3879行、TeX3948行均读到 `112, 240–41n7`（TeX `240--41n7`）与 `to seem authentic`；格式consistent=true，比较real_loss=1为有意识源字更正，不伪写0。修后readout=`d22e0e61edc045d6acd4edaa9de0df76`。fresh初次attempt=`a879304981484db6b8a88e43faf51750` 因供应方无效JSON失败，失败readout=`0a880211722c47e4b6c1e47b46a03f37`；前置审计误比绝对／相对路径已用resolve修正。恢复attempt=`aed4eb9e77364446b0367e81d23383f5`／readout=`3c45a2bf9d4b421ab0e81ec92c3b06a9` completed，root0／SDK清理核验，work／baseline／PDF与Popo SHA保持。fresh未逐项点名这两处索引更正，以实际三格式与字段审计为证，不冒称独立逐字确认。仅隔离样例，未改生产代码，未冒称重跑1223项链，默认OCR类、整书与Goal不闭环，未commit/push。


### 2026-11-14 病例314版权页CIP段界（字段清除＋精确标签守卫，默认进行中）

- **根因**：p5的11→12把 `Library of Congress Cataloging-in-Publication Data` 与Bell书目数据合并，15→16把分类号末段与British Library出版说明合并；原页证明均应独立。9→10是地址续行，必须保留。仅清contd后真实DOM仍误并，因 `_should_merge` 对无句号标签继续自动回捞，不能只改字段。
- **RED→GREEN**：真实 `_render_pages_html` 从应4段变2段，新增4个测试在93项中仅目标FAIL。`_should_merge` 现仅对首行精确为 `Library of Congress Cataloging-in-Publication Data` 或 `British Library Cataloging-in-Publication Data is available` 的块拒绝自动合并；近似标签、地址续行、普通显式contd及其他短行保持；两个CIP首行标签的显式contd不得跨标签。测试94项全绿，`case314-copyright-lines/validation/summary.json` 为 **29文件1228项、11强制链、全exit0、missing0**。
- **隔离修正与产物**：仅清11.contd与15.contd为-1，备份=`20261114-091954-7cd8`，标签守卫后重渲备份=`20261114-092724-783e`。1928块仅这两个字段改变，其余1926块、structure、Stage1/raw及9.contd=10保持；313两处索引更正也在。EPUB实际CIP标题／Bell及分类号／British Library两条块间边界各自独立，MD／TeX对应边界亦独立，格式consistent=true、比较real_loss=0。修后readout=`329bb87b76cd493780b16de9792202ea`。
- **验证边界**：最初字段-only断言失败已保留；随后审计脚本分别误按LF和TeX的Unicode en dash检查，读取实际MD／TeX后改为CRLF归一和TeX `--` 字面，未改书规避失败。三书缓存管线／QC0、21组SHA一致，最新nav10／106／41及差异逐项已读，旧结构波动不归标签守卫。第一次默认attempt=`f6e2b8d372b5440cbf11cc380daddede`／readout=`35a039d8ce49465ca4d3252da5a7855a` completed，CIP在EPUB独立但MD／TeX被旧contd合并，已补真实RED并阻断两个标签的显式contd；第二轮默认attempt=`c1a7de40d4a74d0e90c01ebbf7492f0d`／readout=`bab66724de3a4c79abb3209c4eb0060b` completed，所测两条CIP块间边界三格式保持，写入审计4 dry／4 apply全配对；独立fresh进行中，67个代码指纹一致，独立fresh attempt=`c61d82ec1b05481bbcc01258c417b360`／readout=`cb681b01ee824041b53e21cd057f90df` completed，所测两条CIP块间边界独立，work／baseline／PDF不变，p4出版社footer仍缺，整书不接受；段界类、整书与Goal不闭环，未commit/push。


### 2026-11-14 病例315出版社footer只读来源投影（默认与fresh已验，整书不接受）

- **根因**：第二次默认314的 `source_block_coverage.total=0`，但p4原出版社footer idx8未进Popo，三格式均未单独送达。`popo_diff_stage1(pages=[4])` 只剩该footer，`_front_imprint_footer_ok` 对原块为真，现有覆盖摘要不查原始footer，导致模型误以别页出版信息抵消来源。
- **窄投影**：复用同一 `_front_imprint_footer_ok`、保留页范围和source_id归账，`diagnose` 新增有界 `source_imprint_coverage` 候选摘要；bbox无效、非保留范围或已归账不报，只提示popo_diff／页图复核，不自动插入、不改原质量门issues、验收状态或源字策略。真实默认副本idx8候选total=1、scope=front，原text覆盖total=0且原issue类型不含imprint。
- **RED→GREEN与边界**：真实出版社形状在 `test_imprint_coverage_uses_existing_predicate_and_source_identity` 中因键不存在而失败，MatterRole继承两次同名执行；夹具保留页结构与排除范围逐项修正后，diagnose217项全绿。恢复source_id、普通页脚、无效bbox与排除范围为负例。314 fresh attempt=`c61d82ec1b05481bbcc01258c417b360`／readout=`cb681b01ee824041b53e21cd057f90df` completed，所测两条CIP块间边界独立，work／baseline／PDF不变，但footer仍缺。`case315-imprint-coverage/validation/summary.json` 为 **29文件1230项、11强制链、全exit0、missing0**；三书缓存管线／QC0、21组SHA一致，最新nav10／111／42及差异逐项已读。默认attempt=`29f78ebcc12142528298ab6c047751f4`／readout=`f30fc1d789864f5ea2c32a18988b3e0c` completed，QC0、格式／链接pass，质量门pending、原草稿比较fail、exam未执行。p4原图与实际三格式已读，出版社行在作者之后、版权段之前，MD17／TeX48行一致，p4四块diff为空，TeX未编译。5 dry／8 apply仅3配对，5次apply缺独立dry。314两条块间CIP边界保持；源块16内部既有British Library与印装行，不是_should_merge再次误并，未扩块内拆分。fresh attempt=`8f825f489bc94847a3df1ee6c5b8ece9`／readout=`754b8e5ac3c9447baee676fb5d994a0b` completed，67指纹一致且修后work／原baseline来源已核；root0／SDK清理核验，匹配进程为空，零写入，work／baseline／PDF与默认修后版本一致。格式／链接pass、QC0、imprint total0，质量门pending、原草稿5项标签差异false、exam未执行。独立确认出版社行，另证注124 `\*Torture and Democracy\*` 转义候选、7个小节和段界问题，整书不接受，整书与Goal不闭环，未commit/push。



### 2026-11-14 病例316注124转义星号（隔离源字样例与fresh已验，整书不接受）

- **根因与边界**：p227原页及局部图明确 `Torture and Democracy` 是斜体，没有字面星号或反斜杠；PDF文字层字体为 `ElectraLTStd-Cursive`（flags=6）。Stage1 idx1193及Popo612却是成对 `\*`，EPUB实际出现反斜杠，TeX源码为 `\textbackslash{}*`。MD原文 `\*` 本身是合法Markdown转义，不能把三种格式都直接说成同一种显示错误；TeX未编译。三书缓存仅命中这一处，现有正文无通用斜体传递通道，不能全局去斜杠／星号或新增样式语义。
- **隔离处置**：从315默认实际work另备controlled-case316，baseline保持原普通草稿。仅以既有 `source_text_correction=true`、`source_text_policy=aggressive` 将块612的书名改为同页其它书名的纯文本形式，不推断其它成对星号。页图SHA=`0b6441799fe3b8893b480bee0697f5a4363c48cf2f3f608c784b4bf013294091`。dry-run→apply备份=`20261114-104519-b6ac`，独立重渲dry-run→apply备份=`20261114-104520-3048`。证据 `case316-escaped-star/{triage,decision,controlled-report}.json`。
- **字段与实际产物**：1929块仅612.content改变，其余1928块全字段、structure、Stage1/raw、注号及来源角色保持。EPUB实际block_index=144读到 `124. Darius Rejali, Torture and Democracy`，无 `\*`；MD／TeX同为纯文本，格式consistent=true，与315成品比较real_loss=0／content_preserved=true。最初从offset150读取未命中，实际目标在144；完整分页读取后验证，无第二次更新或重渲。修后readout=`fbe1c3f4450e44dab21f4a24bd8f65d8`。
- **状态**：未改生产代码，未冒称重跑315的1230项链，不宣称默认OCR、转义类或整书闭环。fresh attempt=`3ab8e4d679e747e99719dd163a0ce5f2`／readout=`4c2a6ddb435b4d4695209d1a6fcf2b48` completed，来自controlled当前work及原baseline，修后Popo SHA=`ae20aea52c8dc2377a2a8f82d8d5405d2d01f93a553bd3e0f125c85d8fe75f97`，67指纹一致；root0／SDK清理核验，匹配进程为空。一次pdf_crop_image被write_denied拒绝，work／baseline／PDF及controlled修后版本保持，零实际写入。格式／链接pass、QC0、质量门pending、原草稿5项标签差异false、exam未执行，整书不接受。模型未逐字确认注124，以实际三格式与字段审计为证；整书与Goal不闭环，未commit/push。



### 2026-11-14 病例317显式Notes编号text块段界（通用窄修、默认与fresh已验，整书不接受）

- **根因与RED**：原页p235–237证明注37–43是独立编号注文，Popo712–718均 `type=text`、`source_label=text`、contd=-1。`_render_popo_body(preserve_notes_order=True)` 在显式Notes中仍通过 `_rule_merge_ok` 把它们合成一段；EPUB raw路径保持独立，MD／TeX则跨注粘连。真实712–718直接渲染从应7段变1段；正式测试用37–39真实文字及字段取得96项中仅目标1项失败。初次负例把已有空格误写为无空格，另存 `red.log`，修正测试预期后 `red-target.log` 为唯一目标失败，未改生产代码迎合错误预期。
- **窄修**：`stage3_epub._render_popo_body` 仅在 `preserve_notes_order=True` 且当前为普通 `type=text`／`source_label=text` 且 `_FN_MARK` 命中块首编号时，拒绝自动回捞合并。显式contd仍优先，普通范围、page_footnote角色、注文绑定、来源类型与原始数据不变；不自动分类注节或全局禁合并。测试 `test_numbered_text_notes_keep_boundaries_only_in_explicit_notes` 与 `test_explicit_contd_still_merges_inside_explicit_notes` 已加入 `tests/test_stage3_merge.py`。
- **验证**：段合并96、脚注16、导出88通过；`case317-note-paragraphs/validation/summary.json` 为 **29文件1232项、11强制链全exit0、missing_test_counts=[]、failed_files=[]**。三书缓存管线／QC均0，21组SHA一致，实际nav **10／122／45** 与各XHTML章首已读，四张照片注文顺序和MD／TeX均保持。与315版比较三书real_loss均0，结构波动不归本守卫。
- **真实三格式**：controlled从316修后work准备，原baseline保持，仅重渲，备份=`20261114-110753-481a`；Popo、structure、Stage1/raw SHA不变。EPUB注37–43在241–247各自独立，MD1336–1348行、TeX1399–1411行逐条分开，无 `Democracy.38.` 等粘连；注124纯文本和p4出版社行保持，consistent=true、real_loss=0。controlled readout=`d63548720a524b95977f49b0216e2c52`，质量门pending、原草稿5项标签差异false、exam未执行，整书不接受。
- **默认边界**：默认attempt=`0bd527f98c114e9e87ee545abec5b5a5`／readout=`a09c1a3282a141618316ed0ae0b6f562` completed，从固定普通草稿启动，67指纹一致。EPUB注37–43在241–247各自独立，MD／TeX逐条分开，712–718身份及文字未改，不依赖外层改型。默认6 dry／5 apply，仅2配对、3次apply缺独立dry。fresh attempt=`2f8fc40ff0dc401b86da512c3e49a421`／readout=`8f7228320a0e442d8d03d31f9f8351fa` completed，67指纹一致，零写调用，root0／SDK清理核验，匹配进程为空，work／baseline／PDF与默认修后版一致。质量门pending、原草稿5项标签差异false、exam未执行，fresh未逐项点名注37–43，以实际三格式为证；另证 `$2`、书目破折号、标题及绑定问题，整书不接受。病例196／197仍Proposed，不扩新标题／注节语义；新留出书不上传，整书、段界类与Goal不闭环，未commit/push。



### 2026-11-14 病例318书目ref_text显式续段（默认与fresh已验，整书不接受）

- **根因与RED**：p307末 `Sin-` 与p308首 `gapore's` 经原页证明是同一书目跨页断词；Popo1384→1385，均type=text／source_label=ref_text，source_id=2160／2163。Popo与MD／TeX已合成 `Singapore's`，EPUB raw后页统一 `merge=False`，既有raw Notes合并器只收page_footnote／编号text，未消费这条ref_text关系。真实 `generate_epub` 在41项中仅目标1项失败；错误标签、缺目标、重复source_id、非相邻页均保持独立。
- **窄修**：新增 `_ref_text_contd_continuations`，只接受普通text、ref_text、相邻页与相邻id的显式contd；`_merge_verified_raw_note_continuations` 可接收这组候选，继续核唯一source_id、原始页码和原文。`_render_pages_html` 仅在显式bibliography类型启用，merge=False不改为全局合并；Notes默认路径、原始数据、角色与绑定不变。
- **验证**：前后页41、段合并96、脚注16、导出88通过；`case318-bibliography-contd/validation/summary.json` 为 **29文件1234项、11强制链全exit0、missing0**。三书缓存管线／QC0，21组SHA一致，实际nav **10／98／42** 与各章首、四照片注文已读；比较英文／朱书0，第三书保留1个原 `Sin-` 差异，为已证断词合并，不伪写0。
- **controlled**：从317修后work准备，baseline不变，仅重渲，备份=`20261114-114037-ca28`；Popo／structure／Stage1 SHA保持。实际EPUB179为完整 `Singapore's Old Guard`，180为独立Lam；MD／TeX章节内同样正确，注文100的同书名不纳入计数。注37–43、注124和出版社行保持，consistent=true。与317比较保留real_loss=1（Sin-），原草稿为5个标签差异＋该断词项。controlled readout=`79aadbbbb0a9467da7ec3d0660310948`。
- **探针纪律**：最初固定offset181错过目标179；随后切片全局块号误当下标，整文件计数又误纳注文100同书名，均保留失败记录。最终按实际文字定位、切片内下标与书目章节范围验证，没有重复重渲或修改生产规则凑通过。
- **状态**：默认attempt=`ea8893c937f44ddba79b69ebee88172c`／readout=`611d563d9c1c424eb07029112e8509e1` completed，从固定普通草稿启动，67指纹一致。EPUB179为完整 `Singapore's Old Guard`，180为独立Lam；1384→1385的ref_text、source_id及原文未改。默认7 dry／5 apply，4组配对，render_outputs缺独立dry。原草稿5个标签差异＋已证断词项共6项，保留content_preserved=false。fresh attempt=`3726e5fdd5e74e80ac318501e2df4714`／readout=`b656a7abd3bd46bc9c6029a20cb9bf19` completed，67指纹一致，零写调用，root0／SDK清理核验，匹配进程为空，work／baseline／PDF与默认修后版一致。质量门pending、原草稿6项已归因差异false、exam未执行；另证索引跨条合并与 `Dis-` 重复、印刷目次排除和OCR错字，整书不接受。只证明通用raw书目续段能力及本样例，不宣称默认、段界类、整书或Goal闭环，未commit/push。



### 2026-11-14 病例319美元符号与重复作者横线（隔离源字样例与fresh已验，整书不接受）

- **来源证据**：p54原页及文字层均为 `less than $2 per day`，Stage1／Popo漏 `$`；p299及p316重复作者横线在页图和文字层均为**三个U+2014**，Stage1为 `\_\_\_\_`、Popo为 `____`，不是fresh建议的两个横线。三处均须aggressive源字更正，不新增下划线或货币转换规则。
- **隔离处置**：controlled从318修后work准备，baseline不变。块126仅恢复 `$2`，1222／1552仅改开头为 `———.`（三个横线）。每块页图分别存证，dry-run→apply备份=`20261114-115710-e66a`，独立重渲dry-run→apply备份=`20261114-115712-f8fb`。1929块只有这三个content字段改变，其余1926块、structure、Stage1/raw、角色与bbox保持。
- **产物**：EPUB实际块55为 `less than $2 per day`；两处 `———.` 分别在19与345。MD／TeX同步，TeX为 `\$2`；consistent=true，与318修后版比较real_loss=0。修后readout=`4c04cee62b5549dc8a75743ba1482983`。初次读取未覆盖第二处横线，后按实际分页读回，未重复更新或重渲。
- **边界**：只证明三个隔离源字样例，未改生产代码或冒称重跑1234项链，不宣称默认OCR／整书／Goal闭环。fresh attempt=`96b55832d7204ad9999a82e63bfcb7c5`／readout=`782baf188e2543b6b64d5a1d404a2e88` completed，来自controlled当前work及原baseline，67指纹一致，零写调用，root0／SDK清理核验，匹配进程为空，work／baseline／PDF与controlled修后版一致。质量门pending、原草稿差异已归因、exam未执行，fresh未逐项点名 `$2` 与两处横线，以实际三格式与字段审计为证，整书不接受，未commit/push。



### 2026-11-14 病例320索引自动合并与重复片段（通用边界＋隔离修正，默认与fresh已验）

- **根因A：无显式contd的自动合并**。1632–1635、1660、1661在原页是独立索引条目，Popo均为text／contd=-1，却被 `_rule_merge_ok` 并段。`build_units` 的真实索引范围在98项中仅目标1项失败。夹具Path导入、全局块号／切片位置与index-lines标签问题均留记录，未当作生产RED或据此改代码。
- **窄修**：`_render_popo_body` 新增 `preserve_index_blocks`，`stage3_export.build_units` 仅显式index启用；普通text源块不走自动回捞，显式contd仍优先，Notes、bibliography、普通正文与源数据不变。段合并98、前后页41、脚注16、导出88通过；`case320-index-boundaries/validation/summary.json` 为 **29文件1236项、11强制链全exit0、missing0**。三书缓存管线／QC0，实际nav **10／98／41**、各章首和四照片注文已读，比较均0。
- **根因B：重复片段与错误显式contd**。p323证明1618尾 `China Academy of Supervision and Dis-` 已被1619完整包含，应只删重复尾部而非整条China；1625→1626把完整CCP条目与独立Chirac续接。隔离副本仅改1618.content／contd、1625.contd，dry-run→apply备份=`20261114-123115-73f7`，重渲备份=`20261114-123117-ba47`。其余1927块、structure、Stage1/raw与角色保持，Chirac成为CCP后独立段，完整Academy仅一次。初次字段顺序预期错误已保留，只读验证未重复写入／重渲。
- **验证与边界**：三格式无 `Dis-` 重复、 `(in China)Chirac` 粘连，consistent=true；与319比较保留real_loss=1，是重复尾部的有意删除，不伪写0。controlled readout=`29229747552d45eb9312587a12a3af64`。普通管线原始重复尾部与跨条续写仍须默认BCA处置；Popo id随版本变化，须按source_id定位，不能因新守卫或隔离样例宣称整类闭环。默认attempt=`a08f4f60c1cb4bb2beddb5c160803b08`／readout=`49e6c1ba1df34d9b8d8cc642d135dacc` completed，67指纹一致。按稳定source_id核对，默认未改重复尾部或两条错误contd；EPUB的Academy／Chirac独立，MD／TeX仍有 `Dis-` 重复与跨条粘连，原草稿6项差异为5个分类标签和已验证书目断词。fresh attempt=`51bd6171431f40a681bbe943d503876f`／readout=`c6b5e9dfd59849d291e94f76a0f5a2d3` completed，67指纹一致、零写入、root0／SDK清理核验，work／baseline／PDF保持。未逐项确认索引目标，以实际三格式及source_id审计为证；另证paragraph_continuation review20仍待核销，印刷目次可由nav抵消的意见不采纳。整书不接受，未commit/push。


### 2026-11-14 病例321续写review执行约束（完整链与默认已验，fresh进行中）

- **根因**：默认320仅总结正文范围 `contd_chain=0`，未核销 `paragraph_continuation` 已报告的20条review；其中1618与1625仍保留重复尾部及错误contd。按稳定source_id核对，默认四个目标块字段均未改，EPUB的索引边界正确不能抵消MD／TeX缺陷。
- **窄修**：`bca_runtime/workflow.txt` 新增执行约束：review按原页与实际三格式逐项核销；正文 `contd_chain=0` 不证明前后页无续写问题；不自动清除contd。不新增索引条目判定、注文绑定或整树语义。
- **验证**：新增runtime提示组装测试在旧提示上53项中6个断言失败，补最小约束后53项全绿；完整链 **29文件1237项、11强制链全exit0、missing0**。默认从固定普通草稿准备，只有workflow指纹不同。三书缓存管线／QC0，21组SHA一致，nav **10／98／46** 与各章首已读，四照片注文及三书real_loss=0保持。普通第三书无独立back_matter.notes，37–43在chapter_010三格式粘连，负例已保留；书目断词合并与p4四块通过。默认与fresh未完成，不宣称类闭环，未commit/push。


### 2026-11-14 病例321默认执行与重复残片隔离收尾（fresh进行中）

- 默认attempt=`1fec134ac59e4053863d3375c0f1fe57`／readout=`688f239ed8fe4557bf491599fd3795bd` completed，从固定普通草稿启动。1618／1625只改contd=-1，Chirac在EPUB／MD／TeX独立；实际nav48，恢复7小节。`Dis-` 残片仍在，默认7 dry／9 apply仅6配对、3次缺独立dry，不能据模型自述判全项通过。
- controlled从默认实际work准备，原baseline保持。仅以aggressive删除1618尾部已被完整下一条包含的 `Dis-`，备份=`20261114-132442-0e44`、重渲=`20261114-132443-24d4`；其余1928块、structure、Stage1/raw与默认两条contd保持。EPUB／MD／TeX不再出现该残片，Academy完整一次、Chirac独立，consistent=true，比较real_loss=1为有意去重，readout=`eff3013d589d4722b5b2322d7a2042ed`。
- 这是默认执行改善＋隔离样例，不是索引／段界类闭环。默认fresh进行中，隔离fresh未启动，整书与Goal不闭环，未commit/push。


### 2026-11-14 病例321两份fresh封存（整书不接受）

默认fresh attempt=`32d6138731d244409ff7b1254a076d52`／readout=`c6121119c5104c8484b47127b8c0417b` completed；隔离fresh attempt=`66a5e36b0bbd48aba44512cbb1bc1062`／readout=`fb557eb417594d24ba21e55d30307b54` completed。两者均67指纹一致、零写调用、root0／SDK清理核验、匹配进程为空，work／baseline／PDF与各自输入修后版一致。隔离审计曾误读默认readout，改为原始脚本并强制run归属后重验通过，未采用错误结果。

两份fresh没有逐项确认contd与残片修正，目标以实际三格式和字段审计为证。小节level2应为3、NOTES子标题层级、印刷目次、p333源字、logo及注文绑定继续开放；不因默认清除两条contd和隔离去重宣称索引类闭环。整书与Goal不闭环，未commit/push。


### 2026-11-14 病例322出版社logo与footer恢复边界（完整链与两份fresh已验，默认未闭合）

- **根因**：p4真实logo被识为 `↘`。隔离修正该伪字符并插图后，MD／TeX收到两行出版社文字，EPUB缺1936。`_prefer_popo_page_content` 在文字不同后拒绝footer→text；matter_text仅收header/aside，不能代用。
- **窄修**：仅source_id对应原 `_idx`、唯一bbox、source_label=footer且除 `↘` 与空白外文字完全不变时允许恢复。错误索引、任意其他改写仍不动作，原同文路径不变。真实43项中仅目标正例先RED，返回计数按文字同步＋角色恢复=2修正后GREEN。
- **验证**：完整链 **29文件1239项、11强制链全exit0、missing0**。三书管线／QC0，nav **7／98／43** 与各章首、四照片注文已读；英文3个标签差异、第三书3个结构／标题差异保留，额外back_03另案。
- **隔离产物**：400dpi真实裁图仅logo，SHA=`14eb8a24…97ec`；1936仅content变，1937为新image，其他1928块及structure／Stage1不变。重渲备份=`20261114-134239-b2ae`，三格式图SHA一致、consistent=true；EPUB为logo在文字前（bbox定序），MD／TeX在文字后，比较real_loss=1为伪箭头删除。readout=`08b5a6168dbb4daeba418066af20fe83`。默认与fresh未完成，整书与Goal不闭环，未commit/push。


### 2026-11-14 病例323误删p14半书名（隔离恢复与fresh已验，整书不接受）

- **来源反证**：默认322将p14当运行页眉删除，原图却只有居中大号THE CHINA MODEL。默认还未修logo与索引contd，10 dry／12 apply仅2配对；这些不能由完成回合或三格式覆盖掩盖。
- **隔离处置**：仅以现有stage1插回idx46，set type=title／level=1，before_id=40的Introduction已核，新1937，备份=`20261114-135955-f438`。其他字段、structure、Stage1不变。两种整树dry-run均added20／removed10／moved216，均未应用。
- **产物**：实际渲染由Popo形成独立chapter_001半书名，位于ACK与Introduction之间，42 nav、0断链；EPUB h2、MD与TeX同序，三格式missing0、consistent=true，比较real_loss=0。重渲备份=`20261114-140141-d71d`，readout=`8028f661d82449b78b42024a4a01c7b9`。
- **边界**：隔离恢复，不是默认标题类闭环；未改生产代码，未冒称重跑1239项链。fresh进行中，整书与Goal不闭环，未commit/push。


### 2026-11-14 病例322默认与隔离fresh最终边界

- 隔离fresh attempt=`41ef687e15ef454f81d15edb847a99af`／readout=`ee9e99e434ee492aafd44fcda5bfef28` completed，明确确认1936文字与1937社标图恢复，三格式引用齐备；67指纹一致、零写入、root0／SDK清理核验，work／baseline／PDF保持。
- 默认attempt=`cfcb13fbb5f149d6a5dbb3438d8e38f4`／readout=`151a17a7c3de4fda80b233cc64d71fb9` completed，但未修logo、未清索引contd并误删p14，10 dry／12 apply仅2配对。默认fresh attempt=`281d4d47ef1f4d568e5fe8df32b90253`／readout=`7949162041424a4bbc81208f301bb1a7` completed，仍证 `↘` 与索引重复；其将p14视为可省略重复的意见被原页与病例323否定，不采纳。
- 最终相关43项再次全绿；完整链为29文件1239项。只称通用窄守卫＋隔离样例成立，默认未闭合，不称整书或类问题收敛，未commit/push。


### 2026-11-14 病例323 fresh最终边界

fresh attempt=`eaaddcd27a3e4b028f87d7cdb79172ef`／readout=`4ebdde8678464ccdb6592751e9afab60` completed，独立确认p14半书名位于chapter_001，42 nav、0断链，MD／TeX顺序正确；67指纹一致、零写入、root0／SDK清理核验，work／baseline／PDF与controlled修后版一致。整书仍因目次、标题层级、注文绑定与p333源字等未决而不接受。仅隔离恢复，未改生产代码，不称默认标题类闭环，未commit/push。


### 2026-11-14 病例324索引两处源字恢复（隔离样例与fresh已验，整书不接受）

- **来源证据**：p333原图及文字层均为 `112, 240–41n7` 与 `to seem authentic`；默认漏 `240` 和 `m`。仅以aggressive一次合并更正1929.content，避免同块两次覆盖，页图SHA=`b9b8812f…b806`。
- **隔离操作**：controlled从323修后work准备，原baseline保持；dry-run→apply备份=`20261114-141251-75fe`，独立重渲备份=`20261114-141252-20ee`。其余1928块、structure、Stage1/raw、323半书名与角色保持。
- **产物**：EPUB实际块320、MD／TeX均恢复两处原字（TeX `240--41n7`），consistent=true、nav42；比较real_loss=1为有意源字更正，不伪写0，readout=`4be8e99f6e1e4e3e9e5d574447f58242`。未改生产代码或冒称重跑1239项链，不称默认OCR类闭环；fresh进行中，整书与Goal不闭环，未commit/push。


### 2026-11-14 病例324 fresh最终边界

fresh attempt=`22223faf15124f11a8439bf3c93bfa67`／readout=`7f3f69d1ca5644d789b3a6a5d100ec65` completed，67指纹一致、零写入、root0／SDK清理核验，匹配进程为空，work／baseline／PDF与controlled修后版一致。报告没有逐字确认 `240` 与 `seem` 两处恢复，因此以原页、1929字段审计和三格式实读为证，不冒称独立逐字确认。整书仍因目次、标题层级、注文身份与绑定不接受；仅隔离源字样例，未改生产代码或冒称重跑1239项链，未commit/push。


### 2026-11-14 病例325印刷目次来源恢复（隔离样例与fresh已验，整书不接受）

- **来源证据**：p7空白，p8含CONTENTS、10条章目及ix/1/14/63/110/151/179/199/283/307，自动nav不能替代印刷页码。
- **隔离处置**：controlled从324修后work准备，原baseline不变。仅以 `structure_set` 将真实 `front_matter[3].keep` 置true，备份=`20261114-142204-16c5`；其余结构与Popo／Stage1不变，独立重渲备份=`20261114-142205-1a55`。索引2的误选、复用清单包含证据图及大小写探针问题均保留，未重复写入。
- **产物**：front_03实际含CONTENTS和全部10条页码，MD／TeX同步，半书名和p333两处更正保持，三格式missing0、consistent=true、nav43／0断链，比较real_loss=0，readout=`9facbd6ad244443f8d3b41a9728e6f66`。仅隔离来源样例，未改生产代码或冒称重跑1239项链，不称默认来源类闭环；fresh进行中，整书与Goal不闭环，未commit/push。


### 2026-11-14 病例325 fresh最终边界

fresh attempt=`5e3710d734cf479ab7400068f6de3ef6`／readout=`8cefcada2e7c44f7974d1b9c6ec5f0b1` completed，独立确认p8印刷目次含标题与10条带页码章目，front_03完整送达；43 nav、0断链。67指纹一致、零写入、root0／SDK清理核验，work／baseline／PDF与controlled修后版一致。整书仍因标题层级、注文身份与绑定、结构元数据等不接受；仅隔离来源样例，未改生产代码或冒称重跑1239项链，未commit/push。


### 2026-11-14 病例326七个小节level恢复（隔离样例与同会话fresh已验，整书不接受）

- **证据**：7页原页均亲读，目标与同书斜体小节同型；字段为type=title、title_level=2、level=-1，同型107/151/168/373/394为level3。
- **隔离处置**：controlled从325修后work准备，原baseline不变；仅恢复134/201/217/245/267/298/311.level=3。单项evidence在dry-run被拒后复用副本，以顶层证据dry-run→apply，备份=`20261114-143118-711b`；独立重渲备份=`20261114-143119-5117`。其余1922块及structure／Stage1保持。
- **产物**：原始XHTML证明7个h4都是body直接子元素，50 nav、0断链；MD `####`、TeX `\subsubsection*`（引号实际转义），consistent=true、real_loss=0，readout=`20aabeee20294bf99e61523e76230099`。`epub_inspect(read)`漏列目标标题另记为读取口径差异，不当作生产缺陷或否定原始DOM。
- **边界**：仅隔离恢复，未改生产代码或冒称重跑1239项链，不称默认标题类闭环；fresh进行中，整书与Goal不闭环，未commit/push。


### 2026-11-14 病例327注181身份恢复（隔离样例与fresh已验，整书不接受）

- **根因**：p233原页证明181与180/182同为普通注文，旧type=title使注节断裂；不是注文内容缺失或新绑定需求。
- **隔离处置**：controlled从326修后work准备，原baseline不变，仅将672.type改为page_footnote，备份=`20261114-144419-cbe1`，独立重渲备份=`20261114-144420-25b8`；其余1928块、文字、source_id与structure／Stage1保持。
- **验证**：inventory的Chapter 1 s2含672且覆盖1–182、note_count=182。实际EPUB注181在180/182之间、class=footnote，MD／TeX同步，consistent=true、nav50、real_loss=0，readout=`7863b3c02b714fcc9a04e4e00c6281d1`。误写分母3已修正为182，未重复更新／重渲。
- **边界**：仅隔离身份恢复，不批量改型、不新增绑定、不实施病例196/197，整书与Goal不闭环，fresh进行中，未commit/push。


### 2026-11-14 病例326 fresh失败恢复与最终边界

- 首次fresh attempt=`d79ea4af685b4eb4806e298782bdb254` 因供应方 `MALFORMED_RESPONSE` 失败，失败readout=`ff357e73d6e443ae8e302a4f235c02b2`，不记为通过；SDK清理核验通过。
- 同会话恢复attempt=`93042991a6eb4afbb64a8e5803cf411f`／readout=`a9fef09b69e94605b475629283d0078a` completed，独立确认50条nav及7个h4，67指纹一致、root0／SDK清理核验，work／baseline／PDF与controlled修后版一致。
- `snapshot(action=list)` 被只读宿主拒绝，单列非写入操作，不将拒绝数误当apply数；最终零实际写入由文件SHA证明。仅隔离恢复，不称默认标题类闭环，未commit/push。


### 2026-11-14 病例327 fresh最终边界

fresh attempt=`9f6a965cadbe4f8892ed061469739993`／readout=`4b4e96211cc041beaad67d0d1b721e50` completed，`book_accepted=null`。宿主审计本轮实跑：67项代码指纹一致，零写入，root0／SDK清理核验，匹配进程为空，work／baseline／PDF与controlled修后版逐文件一致。QC0、格式／链接pass不替代质量门pending、原草稿比较fail和未执行exam；整书不接受。`↘`、索引contd／拆词和来源覆盖仍是后续独立问题，不借本次身份恢复清除。仅隔离样例成立，未改生产代码或冒称重跑1239项链，未commit/push。

### 2026-11-14 病例328注节标题level（隔离样例准备中）

- p214／216／233／254／276／286原页均亲读：主NOTES下的Introduction、Chapter1–4、Concluding Thoughts为注节标题，不是与NOTES同级的新正文大章。p276不是p274，第四章标题与引言之上的分节同型。
- 字段463为主NOTES(type=title,level=1,title_level=2)保持；464／483／674／864／1049／1115均为type=title、level=1、title_level=2。拟仅在从327修后work准备的隔离副本把六块level改为2，其他文字、type、source_id、title_level、structure／Stage1不变。原baseline不变，不整树重建，不实施病例196/197。
- 这是受页图约束的隔离恢复，不把title_level=2机械映射到所有书或自动修改。需以实际EPUB／MD／TeX、nav、注181身份与1–182注节、字段差异和fresh核销，不能先按预期计数宣称通过。


### 2026-11-14 病例328注节标题与非空NOTES导出（完整链、最终重渲与fresh已验，整书不接受）

- **隔离证据与字段守恒**：p214／216／233／254／276／286原图均亲读，主NOTES下分节不是同级正文新章。controlled从327修后work准备，原baseline不变，仅464／483／674／864／1049／1115.level=1→2，备份=`20261114-150642-27aa`；其余1923块、文字、type、title_level、source_id与structure／Stage1不变。主463.level=1保持，不整树重建。
- **真实导出缺口**：初渲备份=`20261114-150643-c42c`，EPUB为h2→h3，但MD／TeX主NOTES被分类label覆盖，TeX主标题与子节同为 `\subsection*`。`stage3_export._extra_units` 原先仅认空NOTES首单元，未认有效子级下实际的非空首单元。现仅显式Notes首单元精确NOTES且有正文或后续注节时保留源标题；无源标题仍用分类label，其它后页与EPUB路径不变。
- **RED→GREEN**：两个真实测试分别证明非空首单元的主／子层级和无源标题负例。修前目标为 `'注释' != 'NOTES'`，导出90项修后全绿。第一版对后续单元的错误推断未通过测试，已撤回为实际非空首单元判断；没有修改测试迁就错误实现。
- **完整验证**：辅助包装递归导致的两次启动失败与读取断言失败均保留，未计为生产测试红。修正启动器后 `case328-note-headings/validation/summary.json` 为 **29文件1241项、11强制链全exit0、missing0**。三书缓存管线／QC0，21组SHA一致，实际nav **10／98／43**、章首及四照片注文已读；英文／朱书real_loss=0，第三书3项历史差异保留false。
- **最终产物**：最终重渲备份=`20261114-152231-bd3b`，不重复popo_update。EPUB为h2 NOTES→h3分节，MD为 `## NOTES→###子节`，TeX为 `\chapter*{NOTES}→\subsection*{子节}`；注181仍在180／182之间，Chapter1注节完整1–182，50 nav／0断链、real_loss=0。注节标题不新增nav，不为凑数重建。误设h{id}锚点的验收脚本和readout指针遗漏均保留，未重复写书。修前readout=`0bdeeb3e21f0493ab1cb0ac5e3314713`仅作快照，最终controlled readout=`ea753279d5684b5fb54c17333fced589`。
- **边界**：通用窄修只处理精确非空NOTES首单元，六块数据恢复只称隔离样例，不称默认标题类闭环。fresh进行中，整书与Goal不闭环；索引contd／拆词另案，不实施196/197，未commit/push。


### 2026-11-14 病例328 fresh最终边界

fresh attempt=`034635a238de48158bdfda4c093e29de`／readout=`cfcbe67bfa7d40d7a66d001baf35d507` completed，`book_accepted=null`。直接宿主审计确认67指纹一致、零写入、root0／SDK清理核验、匹配宿主进程为空，work／baseline／PDF与最终controlled修后版一致。独立报告确认p214 NOTES／Introduction及50 nav；未逐项核实全部六处的标签／TeX命令，故以本轮DOM／MD／TeX和RED→GREEN为证。索引1618／1625缺陷另由329处理，注文绑定与text角色未闭合，注节nav建议不擅自扩大。质量门pending、原草稿比较fail、exam未执行，整书不接受，未commit/push。

### 2026-11-14 病例329五条索引contd与拆词（隔离样例及fresh已验，整书不接受）

- **来源证据**：p323／324／325／326／327／330／331原页均亲读；`1618→1619`、`1625→1626`、`1656→1657`、`1724→1725`、`1875→1876`误把独立条目或页续标当普通段续写。India页续标插入 `decentraliza-／tion` 之间，是三格式已证的加工污染，不得删除标签掩盖。
- **隔离处置**：controlled从328最终work准备，原baseline不变；仅1618.contd=-1并精确移除已被1619完整包含的整行拆分重复片段，另清1625／1656／1724／1875.contd。备份=`20261114-153119-16d6`，独立重渲=`20261114-153121-48ba`。其余1924块、文字、source_id与structure／Stage1保持。
- **守卫与验收**：aggressive要求每条edit有证据，先缺edit0再缺edit1的拒绝均未写入，五条补齐页图与SHA后通过；复用副本只许新增本病例证据文件，其他与328冻结一致。字段排序误设后只读验收，未重复更新。三格式Chirac独立，democracy／India／representation页续标保留且不再嵌入前段，`decentralizaIndia (cont.)`清零；50 nav／0断链、注181与Chapter1完整1–182注节保持。比较real_loss=1正是有据重复残行删除，不伪写0。controlled readout=`0054b45f67c3435e810147746e85a9b1`。
- **边界**：仅隔离样例，未改生产代码或冒称重跑1241项链；不全局清contd、不拆块、不实施167/196/197，fresh进行中，整书与Goal不闭环，未commit/push。


### 2026-11-14 病例329 fresh最终边界

fresh attempt=`f15845e1b8cf4612be007bcbbbc0742a`／readout=`e8442ddb1a35481d8fbd393289462bad` completed，book_accepted=null。直接宿主审计确认67指纹一致、零写入、root0／SDK清理核验、匹配宿主进程为空，work／baseline／PDF与controlled修后版一致。独立报告未再报本轮五组错误contd，仍证出版社伪箭头、注文零链接和索引断词版式边界；前三者中的来源／绑定另案，断词重排不混入本病例。整书不接受，未commit/push。

### 2026-11-14 病例330出版社logo与伪箭头来源恢复（隔离样例及controlled fresh已验，默认fresh进行中）

- **原页与资产**：p4原页中央为图形社标，本副本以400dpi实际裁出182×149图像，未混入出版社文字；SHA=`14eb8a241c96db2aa978145b4132be3cff2928bb79e718c92b0e7db8ef8b97ec`。不搬用其他分支的修后书籍数据。
- **隔离处置**：controlled从329最终work准备，原baseline不变；1936仅content去除伪箭头并保留两行出版社原字，source_id=:8与footer身份保持，备份=`20261114-154027-6c08`。实际分配新image id=1938，1937半书名不变，插图=`20261114-154028-9052`，重渲=`20261114-154029-47c7`；其余1928个既有块、structure／Stage1不变。
- **产物**：EPUB社标在出版社文字前，MD／TeX在其后，三格式图片SHA一致，格式一致；50 nav／0断链、Chapter1完整1–182注节与此前修正保持。比较real_loss=1为伪箭头删除，保留false；controlled readout=`d5df7dd143224f91944114d7181ce388`。仅隔离样例，未改生产代码或冒称重跑1241项链。
- **默认与边界**：默认330从原普通草稿启动，67项实际SHA与已验证代码一致；历史input预检异常已留记录，不称并发回滚。默认和controlled fresh进行中，整书与Goal不闭环，未commit/push。


### 2026-11-14 病例330 controlled fresh最终边界

fresh attempt=`d2be3a3a33e9410f9dba29513863c8f1`／readout=`5dad62528047480c9913707663bfd9b9` completed，book_accepted=null。直接宿主审计确认67指纹一致、零写入、root0／SDK清理核验、匹配宿主进程为空，work／baseline／PDF与controlled修后版一致。独立报告明确确认p4文字1933–1936与社标1938、三格式同图SHA及源id；TeX小图放大、索引标签／断词、注文零链接与元数据问题仍保留，整书不接受。仅隔离来源样例，未冒称重跑1241项链，未commit/push。

### 2026-11-14 默认330实际结果与fresh进行中

默认attempt=`632c93d315194e12ab84e181910badfc`／readout=`2093e692b93b4b5b8c65971f9088ce2a` completed，原baseline／PDF及67指纹保持。实际新增1933–1936，13个既有块只改7个level、2个type、4个content；p4来源、7小节、注181、p215 header及4处加工残留送达，48 nav／0断链，格式一致。仍有1936伪箭头且无logo、1937半书名未恢复、印刷目次keep=false、六注节level1／h2、索引五组错误contd和Chirac／India粘连、注文零绑定。多次render_outputs／structure_rebuild缺独立dry，不能采纳“每次先dry”自述。默认fresh进行中，整书与Goal不闭环，未commit/push。


### 2026-11-14 默认330 fresh最终边界

fresh attempt=`c9039687d62147eca0010cbc8587f880`／readout=`ceec04355a59460888308debd7f275d7` completed，book_accepted=null。直接宿主审计确认67指纹一致、零写入、root0／SDK清理核验、匹配宿主进程为空，work／baseline／PDF与默认修后版一致。独立报告明确证p8目次未送达、出版社伪箭头、1618重复与索引粘连；p299 `____` 与 `——` 是待亲读原页的源字候选，不自动更正。质量门pending、比较fail、exam未执行，整书不接受；196/197不实施，未commit/push。

### 2026-11-14 病例331默认工作流增量（RED→GREEN已验，完整链与默认回合进行中）

- **根因**：默认330未修印刷目次、六个注节子级与社标，独立fresh也明确证目次缺口；自动nav与模型自述来源完整不能抵消实物。
- **窄修**：`bca_runtime/workflow.txt` 仅补执行约束：keep=false逐页复核，自动nav不能替代印刷目录及页码，确有来源页时structure_set恢复keep=true；图形社标不等于OCR箭头文字，真实裁图并保留来源id／角色；原页证为注节而非正文新章时主标题level不变、仅恢复其子级level并核三格式。title_level不能代替页图，不自动全局升降级、不新增索引匹配语义、不为导航重建整树。
- **验证**：两个新runtime测试在旧提示上9个断言失败，补后55项全绿。完整29文件链、三书缓存管线／QC及原普通草稿默认331进行中，尚未证明默认执行改善；未commit/push。


### 2026-11-14 病例332参考文献重复作者长横线（隔离样例及fresh已验，整书不接受）

- **证据**：p299原页、高清局部与PDF文字层均为三个U+2014 `———. “On Meritocracy and Equality.”`，不是四个下划线，也不是两个破折号。辅助探针 `inspect.py` 的标准库遮蔽已改名为非模块文件保留，未影响书籍。
- **隔离处置**：controlled从330最终work准备，原baseline不变；仅1222.content恢复3-em dash，source_id=:1982与ref_text保持。备份=`20261114-161952-a4b1`，重渲=`20261114-161954-e47d`。其余1929块、structure／Stage1与此前修正不变。
- **产物**：三格式均读回原符号，50 nav／0断链、Chapter1完整1–182注节保持，比较real_loss=0，controlled readout=`f331779f29a94385916aa6f5aceccca7`。仅隔离源字样例，未改生产代码或冒称重跑1243项链，不全局替换下划线，不称OCR类闭环。fresh进行中，整书与Goal不闭环，未commit/push。


### 2026-11-14 病例332 fresh最终边界

fresh attempt=`a188a2125ec94d978b1703ae393192f0`／readout=`91a215cc5de644ffb08101c73203735d` completed，book_accepted=null。直接宿主审计确认67指纹一致、零写入、root0／SDK清理核验、匹配宿主进程为空，work／baseline／PDF与controlled修后版一致。原页与文字层共同证明重复作者条目为三个U+2014，模型报告的两个破折号细节不覆盖该事实。TeX小图放大、注文零链接与索引版式仍开放，整书不接受，未commit/push。


### 2026-11-14 默认331实测进展与未决根因（fresh进行中）

默认attempt=`60fe064c64164b2288a573cf55c447b7`／readout=`398e5826d8d44877a2fb8b0a95ab413a` completed，67指纹与baseline／PDF保持。模型自主恢复p4四块及footer原字、印刷目次keep=true、六注节level2、七小节、p215 header及加工残留，实际nav50／0断链，NOTES为h2→h3。仍有七小节统一level2而同书同型为level3；672.type=text且无footnote类；社标裁图因TeX统一满版宽被移除；索引五组错误contd及Chirac／India粘连、注文零绑定。工具事件12 dry／11 apply，render_outputs为1 dry／3 apply，不采纳“全部独立配对”自述。默认fresh进行中，不称默认类闭环，未commit/push。

### 2026-11-14 病例333小幅Popo资产TeX尺寸（测试RED已完成，fresh后实施）

默认331明确因小社标被拉满版心而移除来源图，330／332 fresh也独立指出同一显示问题。拟仅对 `_popo_asset_path` 有效且bbox在0..1内、宽度>0且≤0.25的image块向TeX传原页相对宽度；普通图片、大图、非法／缺失bbox保持原值。三个真实块级测试覆盖0.074小图、较大图、非法bbox，旧实现仅小图RED，负例保持。待默认331 fresh结束再改生产代码并跑完整链，不扩大图片排版语义。


### 2026-11-14 默认331 fresh最终边界

fresh attempt=`e788cfd91c1c481fb1137ed7b1d33090`／readout=`2638b8af7e0b434f825e3bc05874b62b` completed，book_accepted=null。直接宿主审计确认67指纹一致、零写入、root0／SDK清理核验、匹配宿主进程为空，work／baseline／PDF与默认修后版一致。独立报告证七小节被压成与父节同级、社标被略去、p14合成标题、索引contd／错字及零注链。整书不接受；小图问题由333处理，196/197保持Proposed，未commit/push。

### 2026-11-14 病例333小幅Popo资产TeX尺寸（完整链、三书与编译页已验，默认与controlled fresh进行中）

- **根因**：`_TEX_IMG_OPTIONS` 对所有图片统一 `width=\linewidth`，小幅社标被放大，导致默认331撤回来源图。
- **窄修**：`stage3_epub` 仅对有效Popo资产且bbox归一化、宽度>0且≤0.25的image块附加 `data-popo-width-frac`；`stage3_export` 仅对该有效元数据使用原页相对宽度。普通图片、大图、非法／缺失bbox和表内图片旧路径保持原值。事件src／alt／inline语义不变。
- **RED→GREEN**：三个真实块级测试覆盖0.074小图、较大图、非法bbox；旧实现仅小图失败，修后导出93项全绿。完整链 **29文件1246项、11强制链全exit0、missing0**。三书管线／QC0，21组SHA一致，nav **10／98／41**、章首及四照片注文已读；英文／朱书real_loss=0，第三书3项历史差异保留false。
- **真实产物**：controlled从330既有社标副本仅重渲，备份=`20261114-164508-4bd1`。TeX为 `width=0.074000\linewidth`，三格式图SHA一致，块／structure／Stage1不变、比较real_loss=0，readout=`3177ac67d5b3486c96626a3f62ddaa5f`。XeLaTeX exit0／329页，实际书名页已亲读，社标不再拉满版心；无 `Missing character` 日志，其他排版警告不伪称清零。
- **边界**：仅合法小幅Popo资产，非图片类闭环。默认与controlled fresh进行中，整书与Goal不闭环，未commit/push。


### 2026-11-14 病例333图注去重缺口（新增RED，待修）

首轮小图／大图／非法bbox与完整链1246项通过后，自审补真实 `image_caption` 同文反例：`_drop_duplicate_img_captions` 以 `("img",src,"")` 重建事件，丢弃inline及 `data-popo-width-frac`，TeX回到 `width=\linewidth`。证据 `case333-small-image-size/caption-width-red.json`。拟仅保留原事件inline和宽度元数据，空alt去重行为不变，普通图片不变；默认与readonly回合不热改代码，修后重跑完整链与真实三格式。不能把小图首轮通过误写成图注路径已闭合，未commit/push。


### 2026-11-14 病例333 controlled fresh边界

fresh attempt=`39c5849fae68410e86c239baeb5e0006`／readout=`7bc3c6739a874c798cf62c898613189b` completed，book_accepted=null。直接宿主审计确认67指纹一致、零写入、root0／SDK清理核验、匹配宿主进程为空，work／baseline／PDF与controlled修后版一致。独立报告确认社标三格式同图、h2 NOTES→h3注节及既有层级恢复，来源小图已保留；版权页段界、注文链接与图注去重宽度缺口仍开放。整书不接受，默认与图注去重窄修待完成，未commit/push。


### 2026-11-14 病例334出版社图形来源覆盖检测（正反例已验，最终链与默认回合进行中）

- **根因**：默认333无image块或资产却移除伪箭头，旧 `source_imprint_coverage` 只认source_id，误把文字恢复当图形恢复。
- **窄修**：仅同source_idx且除↘与空白外原文完全相同的更正，检查有效同页资产及图形中心是否落在原footer bbox；裁图留白允许。原始箭头文本保留不强迫补图，其他改写、错误位置／不存在资产不误报通过或诬告。status沿用原质量门，不自动改字、裁图或插块。
- **RED→GREEN与反证**：无图、合法裁图、无效资产三个测试先证旧检查total=0，合法负例不误报；诊断223项全绿。千分位bbox误用、裁图留白及原箭头文本回归均按真实失败修正。真实默认缺图=1、controlled有图=0，证据 `case334-imprint-visual-gate/real-coverage.json`。
- **边界**：最终29文件链与三书管线进行中；默认334从原普通草稿准备，未证明主动补图或类闭环，未commit/push。


### 2026-11-14 病例334最终确定性验证与默认回合进行中

`case334-imprint-visual-gate/validation-final/summary.json` 为 **29文件1253项、11强制链全exit0、missing0**。三书缓存管线／QC0，21组SHA一致；实际nav **10／97／41**、章首及四照片注文已读。英文／朱书real_loss=0，第三书3项历史差异false保留。真实默认缺图 `source_imprint_visual_unaccounted=1`、controlled有图=0，原质量门status保持pending。默认334从原普通草稿启动，等待实际图形资产、三格式和fresh；不称来源类闭环，未commit/push。



### 2026-11-14 默认334图形来源恢复实物（主Agent已核，fresh进行中）

- **默认实际字段**：attempt=`1b333a8d34fd47acb1e8e7e97d49b339`／readout=`09b2cdeb2efe46a888cb518ab630f8e2` completed，67指纹零差异、baseline／PDF保持。1936保留源 `:8` 的footer出版社文字，1937为同页image，实际资产 `assets/publisher_colophon_p4b.png`；独立诊断 `source_imprint_coverage.total=0`，质量门status仍pending。
- **三格式亲读**：EPUB `front_01.xhtml`、MD、TeX各一次图片引用，文件SHA均为 `0ed8db0ac12eaa0f0aa6ac4490fd3a3bd32e125c8216be7656978070236dee87`，134×120；TeX为 `width=0.054000\linewidth,height=0.92\textheight,keepaspectratio`。41项nav／0断链、章首及注节h2→h3已读。旧文件名false不当作缺图。
- **验证脚本勘误**：固定要求两项指纹差异与实际零差异不符；变换代码沿用旧co_filename令traceback显示旧行。核验已改为零差异＋预期SHA，未改生产代码或放宽fresh输入。TeX探针补齐既有height／keepaspectratio后缀。
- **未决与状态**：印刷目次keep=false、七个小节level=-1；672本回合实际type=title、content=`181. See concluding thoughts.`，旧type=text说法不适用。索引错误contd／拆词、注文零绑定及6项比较差异未解释，整书不接受。独立readonly fresh已从默认冻结副本启动，67输入指纹零差异，尚无复核结论。只称默认图形来源检测与恢复样例已验证，不称来源类／Goal闭环，196/197不实施，未commit/push。


### 2026-11-14 默认334 fresh最终边界

fresh attempt=`589f58a47512435daae29647f54a24e7`／readout=`7e28fff7929743d58c7545002152ca9c` completed，`book_accepted=null`。直接宿主审计确认67指纹零差异、零真实写入、root0／SDK清理核验、匹配宿主进程为空，work／baseline／PDF与默认修后版一致；无非写dry-run拒绝。QC exit0、格式／链接pass，质量门pending、原草稿比较fail、exam未执行。独立报告确认社标及出版社文字，仍证p8印刷目次缺失、七个小节level=-1、672误为title、索引错误contd／粘连及注文零链接；1115实际为level2／h3，fresh相反陈述不采纳。只称默认图形来源检测与恢复样例已验证，整书、来源类与Goal不闭环，196/197不实施，未commit/push。


### 2026-11-14 病例335印刷目次被排除后的检查盲区（完整链与三书已验，默认进行中）

- **现象与根因**：334默认没有 `structure_set`，把p8解释为“用于nav、不直接渲染”。实际p8有11个Popo目录块；格式检查排除 `[1,7,8]`，来源文字覆盖不含排除页，所以consistent与source_block=0看不见缺口。既有领域门也没有 `structure_toc_unassigned` 可投影。
- **窄修**：`bca/diagnose_tools._source_toc_exclusion_coverage` 仅对现有 `type=toc+keep=false` 的有效范围列页、Popo块数与最多32个块ID；摘要最多32项。keep=true、非目次、非法范围不动作；不改原门、不自动keep切换。默认工作流逐项核销，禁止以用于nav、有意省略或format consistent代替三格式送达。
- **RED→GREEN与真实反证**：诊断229项中两个正例（含继承）旧实现失败，封面／非目次负例通过；runtime56项仅新约束失败。测试字段误写page_start，按 `_issue.page` 修正，不增加生产别名。真实334旧摘要缺失→新total1／11块，原gate SHA=`1ccb0bee…f9dd` 与work清单保持。
- **完整验证**：`case335-toc-exclusion/validation/summary.json` 为 **29文件1260项、11强制链全exit0、missing0**。三书缓存管线／QC0，21组SHA一致；实际nav **10／108／42**、章首与四照片注文已读；英文／朱书real_loss=0，第三书3项历史差异false保留。
- **状态**：默认335从原普通草稿启动，67指纹仅诊断与workflow变化。尚无默认三格式或fresh结论，不称目次类／整书／Goal闭环，196/197不实施，未commit/push。


### 2026-11-14 默认335目次恢复实物（fresh进行中）

默认attempt=`9b1503af2e304a2c963060063fb89bfb`／readout=`a81e8b1ae8c64672a40882cab3d5c109` completed，67指纹与原baseline／PDF保持。`structure_set` dry-run→apply各1次，p7–8 `keep=true`，`source_toc_exclusion_coverage.total=0`。主Agent在EPUB `front_03.xhtml`、MD、TeX逐条读回11块及页码；TeX行尾 `\\` 为显示标记，literal false不是缺行。42项nav含CONTENTS、0断链；注181为page_footnote／footnote类，NOTES为h2→h3。新社标146×151、SHA=`a7ecc466…8c`，三格式同图，TeX宽0.079。七小节level=-1、索引错误contd／拆词、注文零链接与p14移除仍开放，整书不接受。popo_update 7 dry／5 apply、render 0 dry／3 apply，不能采纳“全部先dry”自述；structure_set本项配对已核。

三书候选原页分诊：英文p13是 `PART I / If Not Later, When?`，不是目次，类型／part页排除另案；朱书p2是完整目录，两个大文本块含整页多条目，需另案恢复。投影不能自动改keep或角色。fresh已从默认冻结副本启动，67输入指纹零差异；仅默认目次恢复样例成立，整书与Goal不闭环，未commit/push。


### 2026-11-14 默认335 fresh最终边界

fresh attempt=`c56b92de62e64d4eb8fc6bfe73fdb16d`／readout=`3d1a7f50d84b4da3a836b61a26d0ec45` completed，`book_accepted=null`。直接宿主审计确认67指纹零差异、零真实写入、root0／SDK清理核验、匹配宿主进程为空，work／baseline／PDF与默认修后版一致；无非写dry-run拒绝。QC0、格式／链接pass，质量门pending、原草稿比较fail、exam未执行。独立确认CONTENTS及页码较原草稿改进，仍证索引缺 `240`、`seem→see`、错误contd／断词、七个小节level=-1及注文零绑定。p14被解释为重复页但无排除记录，不能据此关闭来源问题；比较6项的模型解释不等于主Agent逐项核验。只称默认目次恢复样例已验证，整书、目次来源类与Goal不闭环，196/197不实施，未commit/push。


### 2026-11-14 病例336索引倒序候选与同页文字层（完整链与三书已验，默认进行中）

- **来源真值**：p333高清局部及PDF文字层均证明应为 `112, 240–41n7`、`to seem authentic`；默认1929却为 `112–41n7`、`to see authentic`。模型fresh报告只作线索，主Agent已亲自读图和文字层。
- **窄修**：`source_index_range_coverage` 只在保留的显式index中先找裸倒序页码＋n注号，再要求完整区间在同页文字层去空白、统一横线后不存在。合法缩写区间有源证据跳过；非index、排除范围、非法页码、缺文字层不动作，最多32项。不自动补数字、不改字、不改原质量门。
- **失败与修正**：初版纯数字比较误报119项，不能靠改测试掩盖；改为同页文字层负证。正则第二组包含n注号导致诊断异常，已改分组并让测试／探针先断言ok。夹具默认字体把en dash写为 `·`，用匹配器支持的ASCII连字符修复夹具，生产语义不变。最终诊断235／runtime57全绿，真实仅1929目标1项，合法 `240–41n7`、`242–43n15` 均不报，原gate SHA与work清单不变。
- **完整验证**：`case336-index-source-range/validation/summary.json` 为 **29文件1267项、11强制链全exit0、missing0**。三书管线／QC0，21组SHA一致；实际nav **7／98／42**、章首及四照片注文已读。英文3个前页标签差异与第三书3项历史差异保留，注节段界及书目续段通过。
- **状态**：默认336从固定原普通草稿启动，67指纹仅诊断／workflow变化；准备目录引用错误已修正，未重复起会话。尚无默认三格式或fresh结论，不称来源类／整书／Goal闭环，196/197不实施，未commit/push。


### 2026-11-14 默认336索引来源恢复（fresh进行中）

默认attempt=`858c60c69f824ff0883a3cf09d55ae30`／readout=`f69b656111ff4cbd928d9f50c5cca022` completed，67指纹与原baseline／PDF保持。1929以 `source_text_correction=true、aggressive` 和双证dry→apply恢复 `112, 240–41n7`、`to seem authentic`，source_id=:2758不变。EPUB／MD逐字命中，TeX为等价 `240--41n7`，旧 `112–41n7`／`to see authentic` 均消失，`source_index_range_coverage.total=0`。TeX双连字符为排版写法，已直接读原文，不改生产导出。49项nav含7个level3小节、0断链，注181为page_footnote／footnote类；六个注节仍level1／h2。新1937社标136×157、SHA=`36fb198b…895e`，三格式同图，TeX宽0.055。popo_update 8 dry／5 apply、render 0 dry／5 apply，不能采纳全部配对自述；structure_set与1929更正配对已核。比较8项含源字更正，质量门pending、零注链及索引其他问题保持，整书不接受。fresh已启动，仅默认来源恢复样例成立，未commit/push。


### 2026-11-14 默认336 fresh最终边界

fresh attempt=`9a696646940841e380e1c60cf8975e4b`／readout=`c9f3360b2faf422e8df0f8c72082cf01` completed，`book_accepted=null`。直接宿主审计确认67指纹零差异、零真实写入、root0／SDK清理核验、匹配宿主进程为空，work／baseline／PDF与默认修后版一致；无非写dry-run拒绝。QC0、格式／链接pass，质量门pending、原草稿比较fail、exam未执行。独立确认索引 `112, 240–41n7` 与 `to seem authentic` 恢复、目次与7个小节改进；仍有六个注节level1／h2、索引断词及注文零绑定。模型对8项比较差异的解释不直接视为主Agent逐项核完。只称默认索引来源恢复样例已验证，整书与Goal不闭环，朱书p2另案，196/197不实施，未commit/push。


### 2026-11-14 病例337朱书p2目次（原普通草稿与源页已核，默认进行中）

- **输入**：朱书固定原普通草稿来自 `default-r1/zhurongji` 的baseline_source，tree manifest与baseline_manifest一致，PDF SHA=`4e51a2f5e369052513a210e9b95ad32178e6c83ef74c476193bfd4d51b755b0c`。没有借用其他修后work。
- **候选**：p2 `toc keep=false`，块4 `目 录`（source_id=:6）、块5整页多条目录（:7）俱在；`source_toc_exclusion_coverage.total=1`，`source_index_range_coverage.total=0`。
- **来源亲读**：主Agent直接ReadMediaFile该PDF p2，确认彩插、致谢、序言、前言、引言、楔子、两部分各章与结语及印刷页码完整，自动nav不能替代。
- **当前边界**：默认337以与336相同67代码指纹启动，不新增生产规则，不重复伪称新测试计数。待直接核两个源块三格式、nav／章首、四照片注文与fresh；跨书默认与Goal不闭环，196/197不实施，未commit/push。


### 2026-11-14 默认337朱书目次恢复与点线反证（fresh进行中）

默认attempt=`b3c5846d0d3f4d4eb524004b42d3d89d`／readout=`32b5881498484e2b82e823d784be4c88` completed，67指纹与原baseline／PDF保持。原草稿19条目录行在EPUB／MD／TeX全缺；默认p2 `keep=true`、候选0，实际 `front_01.xhtml` 含19条及页码，112 nav／0断链，四照片注文俱在。`all_toc_content_in_three_formats=true`，但 `all_toc_lines_in_three_formats=false`、`leader_mismatch_count=19`：三格式均为 `....→。。..`。探针证明 `_convert_punctuation` 一次 `彩插....2→彩插。。..2`，再次 `彩插。。。.2`，目录点线非原样且非幂等；窄保护仅拟议未实施。模型另列44个level=-1节标题候选，未据报告批量晋升。比较3项含段界重排、旧※清理与「熊→態」更正，整书不接受。fresh已启动，未commit/push。


### 2026-11-14 默认337 fresh最终边界

fresh attempt=`f8e24a5ad7c5481993f3d87b2620d5ed`／readout=`317cb223e0714eb1806fc9d115070d09` completed，`book_accepted=null`。直接宿主审计确认67指纹零差异、零真实写入、root0／SDK清理核验、匹配宿主进程为空，work／baseline／PDF与默认修后版一致；无非写dry-run拒绝。QC0、格式／链接pass，质量门pending、原草稿比较fail、exam未执行。独立确认朱书p2的19条目录及页码恢复；同时证 `....→。。..`、MD／TeX彩插图注错序、p44 equation误标与44个节标题失级，另有 `陼→階` 源字候选。只称默认朱书目次送达样例已验证，整书与Goal不闭环。下一步仅对目录点线做窄保护RED→GREEN，其他图注、层级与注文问题另案，未commit/push。


### 2026-11-14 病例338目录点线（完整链、三书与受控三格式已验，默认进行中）

- **根因**：`_convert_punctuation` 未保护目录点线，`彩插....2` 一次变 `彩插。。..2`，再次变 `彩插。。。.2`；fresh独立证实三格式19条均变形。
- **窄修**：`_PUNCT_DOT_LEADER_RE` 仅匹配连续ASCII点＋可选空白＋行尾数字，复用 `_mask` 原样保护。普通句点、无页码省略号、URL／拉丁缩写与数学段不动作，不修改Popo源字。
- **验证**：正例单次及重复转换先RED，修后幂等；其他10个标点用例保持。`case338-toc-dot-leaders/validation-final/summary.json` 为 **30文件1278项、11强制链全exit0、missing0**，显式纳入标点测试；旧29文件清单及包装路径错误留痕。
- **真实产物**：受控337修后副本独立dry-run→apply，19条点线在EPUB／MD／TeX恢复 `....`，源 `popo_blocks.json`／`structure.json`／Stage1、原baseline与PDF不变；apply written=true。三书缓存管线／QC0，21组SHA一致，实际nav10／98／42及章首、四图注已读，第三书3项历史差异保留。
- **状态**：默认338从固定原普通草稿启动，67指纹仅stage3_epub一项变化，尚无默认三格式或fresh结论；不称默认／整书／Goal闭环，未commit/push。


### 2026-11-14 默认338实际三格式（两份fresh进行中）

默认attempt=`9cfb5b8bfe7d4c44a3b7d09d85c8b43e`／readout=`e7cb8d2a9d804233b1afa2d171cec50f` completed，67指纹与原baseline／PDF保持。`all_toc_lines_in_three_formats=true`、`all_toc_content_in_three_formats=true`、`leader_mismatch_count=0`，19条目录行、页码及 `....` 均恢复，112 nav／0断链，四照片注文俱在；比较2项历史段界／※差异保留，整书不接受。受控fresh与默认fresh均已启动。当前插入引入4个孤立 `\r`，已定位为本次编辑而非整文件历史；待两个会话结束后仅恢复为周边CRLF并复跑最终验证，不整体重写历史换行。尚无独立fresh或最终换行后测试结论，未commit/push。


### 2026-11-14 病例338最终fresh与换行后验证

默认fresh attempt=`c796f5cd99cf43be984b0f5729b09c1c`／readout=`4d0ab7288e714386bb01c9eba0d30e29`，受控fresh attempt=`a03cf3fca605469a96330ea6a12c5812`／readout=`856fcda4a43d403ea5ac9ebd981022bb`，均completed、`book_accepted=null`。宿主审计确认67指纹零差异、零真实写入、root0／SDK清理核验、匹配宿主进程为空，work／baseline／PDF一致；受控 `snapshot(list)` 被拒属非写操作，单列保留。QC0、格式／链接pass，质量门pending、比较fail、exam未执行，整书不接受。目录点线由默认及受控三格式实物验证恢复，非模型自报通过。

换行后最终 `stage3_epub.py` SHA=`39d45b1d14f1a4cee87f3345ac9d7b60fd17f1fded5380206e931de605ce1c8e`，孤立 `\r=0`，仅本次插入的4处恢复为周边CRLF，不整体改写历史换行。`validation-eol-final/summary.json` 为 **30文件1278项、11强制链全0、missing0**；三书管线／QC0，21组SHA一致，实际nav **7／109／43**、章首与四图注已读，英文3个标签差异、朱书real_loss0、第三书3项历史差异保留，注节与书目边界通过。仅目录点线样例成立，整书与Goal不闭环，未commit/push。


### 2026-11-14 病例339彩插图注跨格式错配（通用窄修与真实样例已验，整书不接受）

- **现象与根因链**：朱书p5原页为照片→1996主注→樊如钧署名，p6为照片→1993主注→刘少山署名。EPUB raw-pages正确，MD／TeX却把樊如钧作为p6图alt／caption，刘少山先于1993。默认BCA删除错位块14并以原 `:18` 在图 `:19` 后重建块1531；旧 `_restore_popo_caption_order` 只认文字→图片且未核同页，遂将p5块13改成 `image_caption/image=15`，同时漏认图后块1531。`sys.settrace` 已在真实 `_render_popo_body` 捕获caption_map／footnote_map，非 `_walk` 或TeX去重根因。
- **窄修**：两种方向均要求同页、图下bbox、非contd text、有效图片id及对应嵌套 `image_footnote`；图片→文字额外要求同来源前缀且原始索引相邻。普通图后正文、非相邻索引、BCA新造source_id、跨页或缺证据均不动作。仅改渲染视图，不改源Popo、普通正文顺序、EPUB raw-pages或导出事件。
- **RED→GREEN与影响面**：跨页测试先证text被错改为caption，同页守卫后转绿；图后恢复测试再证旧逻辑不识别，补原始source顺序后转绿，负例保持。`test_stage3_image_notes` 9项、导出94项、合并98项通过。三份普通缓存的新旧逻辑差异均0；默认case338仅块13与1531变化。最终 `validation-final-fresh/summary.json` 为 **30文件1280项、11强制链全0、missing=[]**；三书最终管线／QC0、21组SHA一致，实际nav **7／111／44**、章首与四图注已读，英文3个标签差异及第三书3项历史差异保留。
- **受控三格式**：dry-run无写入，apply备份=`20261114-211747-dded`。仅EPUB容器元数据及MD／TeX目标段变化，全部XHTML、Popo、structure、baseline、PDF保持；p5恢复1996→樊如钧，p6恢复图→1993→刘少山。格式各1332块缺失0、3条脚注齐、EPUB比较real_loss=0。初次顺序探针误取alt中的1993，已改为锚点后顺序查找，未据错误探针改生产代码。
- **默认与fresh**：默认 attempt=`8578e18724314a19b4812b716b8c457a`／readout=`a5e8d9548d344e4dbbb30ccbbe497fe4` 彩插三格式恢复；readout仍pending、比较fail且有未配对写调用，模型“可接受”自述不采纳。默认 fresh=`f9fa95abb497472182951de7c98a4063`／readout=`75653d35a40b48a48311a1a23aa00fae`，101工具／27图；修后 fresh=`abe30f08f6a54760aa4ddc7d1b159ac0`／readout=`7ef2893805f74a7c8492559f9f6556e5`，121工具／32图。均零写入、67指纹一致、root0／SDK清理、匹配进程为空，work／baseline／PDF一致；初始 `63997569…` 无工具空回复不计独立巡检。
- **勘误与边界**：原普通草稿块118已是 `title/level=2`，不是339新晋升；p20／21断段仍需另案。front_01与338同样保留index-lines、物理换行及 `white-space:pre-line`，DOM压白“单段丢行”不是事实。仅该通用能力与默认样例成立，43个失级section、源字、196／197及两本新留出书未闭环，整书与Goal不接受，未commit/push。

### 2026-11-14 病例340 prepare未携带run-local页图证据（已分诊，未修）

339修后fresh readout=`7ef2893805f74a7c8492559f9f6556e5` 的3条binding均有 `binding_page_evidence_invalid`：work中的 `_bca_previews/...` 相对路径在新run根下不存在。338默认fresh readout=`4d0ab7288e714386bb01c9eba0d30e29` 亦有同型记录。`bca_runtime.storage.prepare` 只复制work／baseline／PDF，未复制这些run-local真实页图；3条链接和格式覆盖通过不证明证据链完整。后续先用普通草稿／带预览草稿正反例确定最小携带范围、相对路径和SHA不变式，再跑runtime及真实fresh；未用外层手工复制冒充修复，未commit/push。


### 2026-11-14 病例340 prepare页图证据携带（通用窄修与双形态fresh已验，整书不接受）

- **根因与RED**：`storage.prepare` 旧实现只复制work／baseline／PDF，标准run的work中相对 `run/book/_bca_previews` 的证据在新run失效。`test_prepare_preserves_run_previews_without_recursive_copy` 旧实现使 `checked_page_evidence` 抛出文件不存在，取得真实RED。
- **窄修**：仅标准 `book/work/<stem>` 输入原样复制同根 `_bca_previews`，保持相对路径与SHA；无预览普通草稿不新增目录，目标run嵌在源证据根时在创建前拒绝，复制清单不符则失败。未改binding、contd、质量门或证据校验语义。修后58项runtime全绿，完整链 **30文件1281项、11强制链全0、missing=[]**。
- **真实输入**：默认339 `numbering` 输入复制25个预览文件；338 `medium + page_image` 输入复制32个，清单与SHA一致。后者3条原故障证据全部恢复，p10双注与p13单注已亲读。手工diagnose误传run根而非book的作用域错误已单列，未据此改生产路径。
- **fresh**：默认 attempt=`e4a909b585484cd88816e2bf774b7943`／readout=`beac02d9d5ce4b649cefbc78ad0bc869`，108工具／22图；原故障 attempt=`26f9da3393934b5fa199ea1e44ced2ee`／readout=`f753b07dc5964e2ea896897ec08c6625`，87工具／12图。均零真实写入、67指纹一致、root0／SDK清理、匹配进程为空，work／baseline／PDF一致；最终3条 `checked_page_evidence` 再验通过。
- **回归与边界**：三书最终管线／QC0、21组SHA一致，实际nav **10／98／40**、章首与四图注已读，朱书real_loss=0，第三书3项历史差异保留。质量门仍有contd待证、比较含已证源字更正、exam未执行，整书不接受。fresh把原页“中南哈”误建议改为“中南海”及把保留index-lines和pre-line的目次误称丢行，均不采纳。仅证据复制能力成立，p21假章断句列病例341，196／197及两本新留出书未闭环，未commit/push。


### 2026-11-14 病例341跨页续行误标题（隔离、默认反证、候选窄修、R2默认与独立fresh已验，整书不接受）

- **来源与根因**：原普通草稿块118已是 `title/level=2`，不是339新晋升。p20块117止于“建立了社”，p21块118“会和政治稳定？”左顶格，下一正文段另有缩进；原图证明同句跨页。旧工作流只提示 `level=-1` 候选，没有要求审查已有正级title是否未完句。
- **隔离处置**：`popo_update` dry-run→apply将118恢复text/level=-1并设117.contd=118，备份=`20261114-221456-7d7b`。`structure_rebuild` dry-run有新增／删除各5、移动20、改题1，逐项确认无level变化，仅目次、英文部题同步和索引位移后apply，备份=`20261114-221724-09af`。重渲备份=`20261114-221746-7b88`。
- **产物**：nav156→155，假章消失，chapter_004恢复完整“建立了社会和政治稳定？”，MD／TeX无独立章命令；格式各1333块缺失0、比较real_loss=0。仅117/118及structure.tree变化，其余1528块、structure非tree、baseline、PDF不变。QC missing_real=0，两个空章为既有英文部题角色。
- **隔离fresh**：attempt=`a54a3293e767403684db8904adc1436a`／readout=`a07cf383acfa42f38cc5bd22ed735043` completed，94工具／21图、零写入，独立确认155 nav、无假章；整书仍不接受。后续提示变更与当时的67指纹差异已单列，未冒称同版本。
- **默认R1反证与独立复核**：默认 attempt=`0497ef547eef47a69f513080cffad08f`／readout=`f1ae3e7a31b14623a4565abc4e55a07c` 只看p21便解释为可能的原书标题，最终nav156，chapter_004末句止于“建立了社”，chapter_005以h2“会和政治稳定？”起首，MD／TeX同错。默认 fresh=`a85c74d462af4e5e8f71ccf4c66ef945`／`e7730f4110854697a90f20700fce0bc3` completed，118工具／27图、零写入，独立回读p20／21与三格式后确认同一句。work 53文件与默认逐字节一致，baseline／PDF、67指纹保持，root0／SDK清理、进程为空。
- **通用根因与窄修**：`_continuation_context` 实际已生成 `page_edge_unterminated`，但 `has_title` 抢先归为 `chapter_boundary`，`_paragraph_continuation_impl` 随后过滤，模型事件中完全没有该候选。新增 `_near_page_start`，只让页底未完句＋相邻下一页页顶title进入review；英文完整句、页中部标题、跨多页标题和缺几何不动作，不自动改型／合并。默认工作流补充 `next_block.type=title` 时必须回读两页原图并连读，不得只看title所在页。
- **回归与当前边界**：目标0!=1 RED及四个提示词组RED后转GREEN，扫描相关75+67+97=239项、runtime59项、30文件1282项与11强制链全0。三书管线／QC0、missing_real=0/0/0，新nav10／98／43及章首已读；Stage2非确定性导致结构／Popo哈希变化，朱书2项real_loss仅为自动书名／补充后页标签，英文与第三书real_loss0。R2 attempt=`ffedba7c91bf4dc9978b1d2768cd0768`／readout=`aeba8312f63842ddbd72f6af5d99865c` completed：默认自主恢复118为text/level=-1、117.contd=118，实际nav155、假章清零，chapter_004第10段恢复完整句，MD／TeX同步；42项清单、baseline、PDF、Stage1与67指纹一致。目标写严格同批dry-run→apply，另4次写入仅reason/evidence差异、功能负载一致但严格同请求=false。readout质量门pending、accepted=[]，模型pass自述不采纳；title_level=2与隔离样例相同。独立fresh=`7fbbe80e4dee4173b194188c65db025d`／readout=`03724bbc4db84f49836ad604a1b80814` completed，88工具／15图、零写入，42文件work／frozen与R2默认一致，67指纹、baseline／PDF保持，root0／SDK清理、进程为空；独立确认117／118字段、155 nav无假章与三格式完整句。341仅默认目标样例与fresh闭环，标题类和整书不接受；WTO来源标点另列342。两次structure_set严格同请求=false，负载排除reason/note后一致，已留审计；fresh曾报p101“九五”开引号方向，主Agent核原图及四副本Popo／MD／TeX均为正确U+201C，该报告已反驳，不列新病例；196／197及两本新留出书未闭环，未commit/push。


### 2026-11-14 病例342 WTO来源标点回退与目录转换（隔离、完整验证与fresh已验，目录改字建议被反驳）

- **现象与反证**：R2 fresh指出WTO冒号疑点，主Agent直接读p156／p2原图而非采纳模型自述。p156正文标题原图与PDF文字层均为全角 `第十章 WTO：龙来了`，原普通草稿1406相同；R2却改为半角，chapter_016／MD／TeX均同步，属R2新引入源字回退。
- **目录的独立层**：p2原图印刷目录为半角 `WTO: 龙来了`，原块5保留半角，但R2 front_01／MD／TeX输出全角，原半角后的空格保留。此处PDF文字层为全角而原图为半角，不能仅用文字层裁决，也不能把正文和目录统一成一种形式。
- **证据与边界**：p156 SHA=`ee3f534b2ba24d673f89359e49d49a856f2af241278e34c8d525f9d08231df3e`，p2 SHA=`34b0d881a0f8d836dd6ceaa1056ce78f2d12f1e944badbaa956e98c7e6b3a3d1`，见 `case342-wto-colon/triage.json`。先恢复1406原全角，再为目录转换写真实RED与负例，失败方向是不动作；不做全局替换、不改341已验目标。fresh另列p44 equation、p90源字、列表段界、跨页bbox与37空框待证，整书／Goal未闭环，未commit/push。

- **隔离修复与TDD**：1406经aggressive dry-run→apply恢复原全角，备份=`20261114-233232-d0ce`，与原普通草稿逐字段一致。`_PUNCT_TOC_ACRONYM_COLON_RE` 只掩码点线页码行的大写缩写冒号，普通正文冒号不变；真实RED后标点12项通过。默认工作流新增“同一标题在正文与印刷目录可各保留不同标点，不得为统一体例改源字”，三词组RED→GREEN，runtime60项全绿。
- **实际产物**：front_01保留半角，chapter_016恢复全角，MD／TeX同步；Popo仅1406变，EPUB正文仅front_01与chapter_016变，R2→隔离版real_loss=0，341完整句保持。readout=`6d7734d2053542a5924b4db9e8987e42`。
- **完整回归与fresh**：`validation-final-v2` 为30文件1284项、11强制链全0、missing=[]。三书管线／QC0、missing_real=0/0/0，nav10／98／40与章首已读；英文／朱书比较0损失，第三书仅自动补充后页标签差异，其余missing为boundary。fresh attempt=`ffd60936f38f4fce94c6e0de43907915`／readout=`913012f6ab6043ebb750c4d1d789d956` completed，91工具／29图、零写入，42文件work／frozen与隔离版一致，67指纹、baseline／PDF保持，root0／SDK清理、进程为空。独立确认1406全角、块5半角及MD／TeX、341完整句；但其把p2误读为全角并建议改块5／toc_entries，主Agent直接读fresh原图明确为半角，已拒绝且未执行。仅隔离样例、目录窄能力与fresh成立，默认R3、整书／Goal未闭环，未commit/push。

- **默认R3组合复跑**：attempt=`cc54b04324664bcdb1c65d15e9d4b4be`／readout=`243e3a098abe48449be819f63d4e0d76` completed。默认再次自主恢复118为text/level=-1、title_level=null、117.contd=118；目录块5半角与正文1406全角保持，跨页句与MD／TeX一致，R2→R3 real_loss=0。nav155→152仅因p73三个子目降level4不再展开，WTO全角替代R2半角是恢复；152 nav与章首已读。57项清单、baseline、PDF、Stage1与67指纹一致。8 dry／7 apply，5对严格同批，另2次reason/evidence差异、功能负载一致但严格同请求=false；readout质量门pending、accepted=[]。独立fresh=`62e07e15d76548caa25c8883a0374b08`／readout=`fa291ab039684e99bec89c5b9272fa6b` completed，117工具／33图、零写入，57文件work／frozen与R3默认一致，67指纹、baseline／PDF保持，root0／SDK清理、进程为空。独立确认117／118、目录半角、正文全角、跨页完整句与p73三个level4子目；整书因p67–68对白误并、p44 equation、前后页标题与段界等另案发现仍不接受，整类与Goal未闭环，未commit/push。


### 2026-11-15 病例343完整对白跨页误并与p44 equation误型（隔离修复、完整验证与fresh已验，整书不接受）

- **对白根因与窄修**：p67“好的……”和p68新叙述在原页各自缩进，Popo 533／534独立且contd=-1，却被 `_should_merge` 合并。`_SENTENCE_END` 只认句末标点与既有右直／日文引号，漏掉右弯引号，把完整对白当未完句。新增真实RED后仅补 `”／’` 收尾，99项段合并测试通过；不改contd、断引续接或其他段界。
- **p44隔离恢复**：块329的equation／LaTeX不是普通引文。按p44原页裁图恢复 `text` 和 `“不要再用‘三角债’！明白吗？”`，aggressive dry-run→apply，备份=`20261115-002615-a0e2`；source_id继续保留原equation角色，未做无图全局equation猜测。
- **实际产物**：p67对白与p68叙述在EPUB／MD／TeX均独立，p44各格式一次且无LaTeX残渣，R3→隔离版real_loss=0，341完整句保持。隔离readout=`8548a0a4acca443da60daf299e7d3f3f`。
- **验证与边界**：30文件1285项、11强制链全0、missing=[]；三书管线／QC0、missing_real=0/0/0，比较全部real_loss=0，nav10／96／40与章首已读。fresh attempt=`d75392ad04f044048070e2245dad3f40`／readout=`6cacdfdadae845c8af0344001fbaadd4` completed，92工具／29图、零写入，60文件work／frozen与隔离版一致，67指纹、baseline／PDF保持，root0／SDK清理、进程为空；独立确认p44原句、无LaTeX残渣及跨页完整句，整书因p167 `1504→1505`错误contd、目录抬头与行断等另案问题不接受。仅对白收尾与隔离p44样例成立，equation自动识别与Goal未闭环，未commit/push。


### 2026-11-15 病例344｜朱镕基传（龙安志）／hybrid — p167独立段被contd误并

- **现象与根因链**：原页证明1504完整引语与1505新叙述段各自缩进；错误的 `1504.contd=1505` 令EPUB chapter_018、MD、TeX把两段合并。修前目标字段和三格式均取得RED，非仅凭模型报告修数据。
- **窄修**：不改生产代码、structure或原文。首次dry-run因 `edits[]` 多余evidence被拒绝且零写入；按真实工具契约移除该字段后，独立dry-run→apply只清 `1504.contd` 为-1，备份=`20261115-005605-edf1`。1530块其余字段保持。render独立dry→apply备份=`20261115-005736-283d`。
- **回归与实物**：目标在EPUB第5／6个独立正文 `<p>`、MD与TeX均恢复，原文顺序不变，比较 `real_loss_total=0`；152项nav与章首已读，341完整跨页句和p44原句保持。OPF／NCX差异仅为生成时间、随机书籍ID及相同dtb:uid，navMap字节不变；`scope-diff-final.json` valid=true。仅数据样例，不冒称重跑343同源码1285项。
- **readout与fresh**：controlled=`235f0bbeb7ac4a0e8a54b7d25ea88233`，60文件冻结一致，QC0、格式／链接pass，质量门pending、exam未执行。fresh=`c7788f61f4364123b132e58fe30b4ed6`／`b2b231ffb3e44cb28ea7c34bc18aa3a1` completed，80工具／26图、零真实写入，67指纹、60文件work／frozen与修后版一致，baseline／PDF保持，root0／SDK清理、匹配进程为空；seq267／268实际读回目标两段。源62预览不变，33个新readonly预览单列，不能要求证据目录静态相等。
- **状态**：该隔离样例与fresh已验；contd类、整书与Goal不闭环。封底QR上部／ISBN框线旧裁切截断经全页与实际资产亲证，列下一来源样例；中文显式TOC抬头仅拟窄显示守卫；目录行断候选被 `index-lines`＋物理换行＋`white-space:pre-line`反驳。其余contd与空框未全核，196／197及两本新留出书未闭环，未commit/push。


### 2026-11-15 病例345｜朱镕基传（龙安志）／hybrid — 封底QR／ISBN上沿裁切不完整

- **现象与根因链**：1530旧 `bbox=[0.06,0.852,1.0,0.975]` 切掉QR顶部与ISBN框上边线，主Agent直接读p171全页、旧范围裁图和实际资产确认。不能直接用建议的y=0.835，因为独立文字块“上架建议”占0.828–0.844，会造成图／文重复。
- **窄修**：以真实PDF `[0.06,0.845,1.0,0.975]`、300dpi重新裁图，dry→apply新增 `backcover_imprint_isbn_full.png`，SHA=`4dd05601…02092`，不覆盖旧资产。成对归档／插回保留原id与 `p171:i0/i1`，避免单块插入与推荐语共用来源身份。初次共同after_id=1528造成推荐语图序错误，`order-red.json` 在重渲前拦截；改回原锚点1526／1528，最终1529全部字段不变，1530仅asset与bbox变化。顺序恢复备份=`20261115-012707-5e4f`／`20261115-012743-1c3d`，render备份=`20261115-012934-73ff`。
- **回归与实物**：EPUB／MD／TeX新图各一次、旧引用0、三格式同SHA，上架建议文字各一次，p167段界、341完整句及p44原句保持，real_loss=0。`scope-diff-final.json` 证明只有目标图／manifest及生成元数据差异，navMap不变。此次仅数据样例，未改生产代码或冒称重跑343的1285项。
- **readout与fresh**：controlled=`f9c61158bd1b4feca8c5cb4ad7ff303b`，63文件work／frozen一致，QC0、格式／链接pass、质量门pending、exam未执行。fresh=`576f1a8a048e4e0f8fc7bcf7503c65d1`／`6d89aa22206e4bb1a0cbef9d4a5bcc38` completed，95工具／29图、零真实写入，67指纹、63文件与修后版一致，baseline／PDF保持，root0／SDK清理、进程为空；seq103／269／271实际读取三格式新图。源64预览不变，新增31只读预览，`fresh-host-audit.json` valid=true。
- **状态**：该隔离样例与fresh已验；图像类、整书与Goal不闭环。模型的内容接受自述不代替验收，空框未穷举、exam与TeX编译未执行。中文显式TOC抬头列346；封底红字行界、MD／TeX封底label、translator元数据、196／197与两本新留出书未闭环，未commit/push。


### 2026-11-15 病例346｜朱镕基传（龙安志）／hybrid — 中文显式TOC重复抬头（默认与fresh进行中）

- **现象与根因链**：p2只有源“目 录”，却被EPUB合成h1“目录”＋正文“目 录”，MD／TeX同样重复。`_explicit_toc_source_title` 只认英文CONTENTS，EPUB对label与源标题的空白差异不去重，`_extra_units` 又只以not zh允许提升源标题。fresh建议晋升块4type/level不采纳，Stage2目录页降级是既定设计。
- **窄修**：仅显式toc、首个非空text/paragraph、title_level/text_level=2、非ASCII且与label压白casefold同文时保留源标题；`_matter_content_with_label` 仅对显式toc压白去重，其它matter原行为不变。`_extra_units` 对中文只在同标签条件提升首段，英文与中文label必要条件保持。源块与Stage2不变。
- **验证**：真实p2探针、EPUB正例、build_units先RED；反例保留非toc既有h1＋h2行为，缺层级／不同label／非首块不动作。前页45项、导出95项及 **30文件1288项、11强制链全0、missing=[]**。包装器相对路径与自定义计数错误已单列，不计产品失败。
- **实际产物与边界**：render备份=`20261115-015533-9a60`，EPUB／MD／TeX只有源“目 录”一次，19行点线页码、344段界、345完整图与152 nav保持，源Popo／structure不变、real_loss=0。三书相对343正文与Stage1零新增差异，QC0、missing_real0/0/0、nav10／96／40与章首已读；英文id8价格行与第三id482注节标题为343同型既有缺口，未写成全格式通过。controlled=`45d3f4f9531e4923acf0533ba8447afd`，默认=`043a5a50bd5c4e429fb824fd9599d0af`、fresh=`50216f71fbd1443d854dc0185ab52766`进行中，尚不称目录类或整书闭环，未commit/push。


### 2026-11-15 病例346默认与两份fresh最终边界

- **默认实物**：attempt=`043a5a50bd5c4e429fb824fd9599d0af`／readout=`95da0300275045c4816ef514e6c85baf` completed，183工具／39图。默认块4走title/level1＋同文label，三格式目录不重复，19行点线页码与原始换行保持；117／118与1504.contd=-1自主恢复，155 nav逐项已读。42文件work／frozen、baseline／PDF与67指纹一致。默认写审计15 dry／22 apply且 `all_apply_calls_have_prior_matching_dry_run=false`，不能称写流程全合规；1530旧裁切与p44 equation未自动闭合。
- **独立复核**：默认fresh=`96bd0da25d0446d3bc9c46121d7f9564`／`d1df0e88e8984b0f86e6f90ca7fbf860` completed，106工具／25图、零真实写入（structure_rebuild dry被readonly拒绝），42文件与默认一致，root0／SDK清理、全局匹配进程为空；源65预览不变、新增30。受控fresh=`50216f71fbd1443d854dc0185ab52766`／`5ae874be4e5747048631c86b863b579c`为83工具／17图、63文件一致，seq54实际读front_01。
- **报告裁决**：主Agent直接读本次原图与块字段。p2目录原图就是半角WTO:，不得为统一体例改全角；默认850却确实为 `THE “WAY\"OF REFORM`，而原图为 `THE “WAY” OF REFORM`，此源字问题成立，列347恢复并同步heading_attachment source_sha256。目录行断说法继续由index-lines＋pre-line反驳，不拆块。
- **状态**：346通用显示能力与controlled／default样例成立，目录类、整书与Goal不闭环。850源字、封底裁切、p44、封底两行署名及其它层级另案；两本新留出书书目与暂存位置待核，196／197不实施，未commit/push。



### 2026-11-15 病例347｜朱镕基传（龙安志）／hybrid — 默认英文部题引号与空格源字恢复

- **现象与根因链**：346默认fresh提示后，主Agent直接读p103原页与默认块850：原图为 `THE “WAY” OF REFORM`，默认块却为 `THE “WAY\"OF REFORM`，缺右弯引号和空格。该错误来自默认普通草稿继承的OCR损伤，不是controlled正确字符串的改写。附件仍指850→851，需随实际块SHA更新，不得重建tree。
- **窄修**：`popo_update(source_text_correction=true,source_text_policy=aggressive)` 独立dry-run→apply仅恢复850.content，备份=`20261115-024610-1db0`；`structure_set` 同流程仅更新该附件的source_sha256为 `331244a8fe1a14cb89907aefa1561aae8688df23868bebe689a05611c5b73428`，备份=`20261115-024755-987d`。p22附件、target_sha256、source_id、类型、层级、其它关系和tree不动。
- **真实产物**：render独立dry→apply备份=`20261115-024921-dc82`。EPUB part_011先导恢复正确英文部题，随后为中文主标题；MD／TeX各一次正确字符串，旧错误串清零且整文件仅此源字更正。347比较仅该处display_change，real_loss=0，117／118与1504段界保持。生产代码未改，不冒称重跑346的1288项。
- **readout与fresh**：controlled=`44659574bb9546b4ac9625af2e65fa38`；fresh=`49a31e1bfb0647df99b17a9ef01526d4`／`c0b7c903562f42cd84e36dbebfde0fbb` completed，138工具／39图、零真实写入，42文件work／frozen一致，67指纹、baseline／PDF保持，root0／SDK清理、匹配进程为空；源65预览不变，新增只读预览后共110。`fresh-host-audit.json` valid=true。主Agent另直接读p156文字层，明确为全角 `第十章 WTO：龙来了`，不采纳fresh改半角的建议。
- **状态**：该默认源字样例已验；OCR类、整书与Goal不闭环。默认p44 equation、1530旧裁切、封底两行署名另案；196／197不实施，两本新留出书未验证，未commit/push。



### 2026-11-15 病例348｜朱镕基传（龙安志）／hybrid — 合成文本在EPUB前后页的送达与页序

- **现象与根因链**：封底原页两行作者／机构署名在源块1526粘连；拆段后MD／TeX正确，EPUB初版漏第二行，补入后又变成“第二行→第一行”。`popo_insert_text` 的after_id关系未进入渲染，`_merge_popo_insert_text_blocks` 以首个数字source index猜锚点，title 1903抢先于真正目标第一行1904。换首个／末个数字索引只会移位，不能表达来源关系。
- **窄修**：`bca/mutate_tools.py::_insert_text_apply` 新块保存内部 `_bca_insert_anchor={direction,anchor_id}`，公开inserted返回不变；`stage3_epub.py::_merge_popo_insert_text_blocks` 只按该before_id／after_id关系找原Popo块，再核同页、数字source index及唯一raw `_idx`。缺锚点、未知／跨页／重复id、source_id重复、非法索引、raw缺失／歧义、已有同身份块、非text、非空bbox、空workdir均不动作；position无显式id不猜位置，原Popo列表不修改。
- **RED→GREEN**：真实title→第一行→后续形状在旧实现得到第二行→第一行；3项EPUB页序／守卫与17项插入契约先RED后GREEN。缺字段断言改为正常FAIL，负例删除raw块后再建比较基线，未改生产迎合错误测试。`validation-explicit-anchor/summary.json` 为 **30文件1291项、11强制链全0、missing=[]**。
- **真实写入与产物**：remove／insert独立dry→apply备份=`20261115-034840-8aa6`／`20261115-034851-24e9`，无dangling_contd；相对347仅1526拆第一行和1531新增带真实锚点的第二行，其余1529原块、文字拼接、source_id、structure保持。render备份=`20261115-034956-728f`。实际EPUB DOM为标题→第一行→第二行→推荐语图→简介→上架建议→ISBN图，MD／TeX独立段；347→348 real_loss=0、5-gram差0，OPF／NCX仅生成时间／UUID变化。
- **三书回归**：固定Stage1／Stage2缓存管线／QC0、missing_real0/0/0，nav10／96／40与章首已读；structure／Popo／Stage1缓存保持，三书无bca_insert_text候选，XHTML、图片、MD／TeX、nav和比较与346同输入一致。英文价格行与第三书4项历史差异保留，不能写成全格式绿灯或整书接受。
- **fresh与宿主**：controlled=`5c9799f70ba5415e9a64610f96dac59e`；fresh=`80be790f8c42479493d537bae62d6469`／`9a9c976a20ae493bbdf47d0f1a8f8f0c` completed，147工具／35图、零真实写入，42文件work／frozen／controlled一致，67指纹、baseline／PDF保持，root0／SDK清理；seq84实际读目标DOM，冻结副本复读一致。源65预览不变，新增41只读预览，共106；`fresh-host-audit-final-v4.json` valid=true。基线误取更早版本的比较已纠正；进程命中已证实是审计脚本自身及启动器父子，精确排除后为空，未kill进程。QC0、格式／链接pass，质量门pending、原草稿已证熊→態更正、exam未执行。
- **状态与后续**：通用合成文本锚点能力及该隔离样例已验，默认BCA另从固定普通草稿验证；行界类、来源类、整书和Goal不闭环。fresh另证p171简介缺一个U+2026，主Agent已读原图，列349；默认p44 equation和旧封底裁切未闭合，196／197不实施，两本新留出书未验证，未commit/push。



### 2026-11-15 病例349｜朱镕基传（龙安志）／hybrid — 封底简介缺一个U+2026

- **现象与根因**：fresh提示封底简介缺省略号。主Agent读局部原页证实为 `中國……朱鎔基` 两个U+2026，Stage1及Popo 1527均只有一个；`_convert_punctuation` 能保留两个，故是OCR源字缺口，不是348或渲染器损伤。原段已有历史 `熊→態` 更正，未用整段与Stage1相等作为判据。
- **窄修**：仅隔离副本1527依页图恢复原字，aggressive dry→apply备份=`20261115-043147-acd8`，render备份=`20261115-043151-4a64`。多余ids被op=update拒绝且零写入，已移除留档。其余1530块、1527类型／来源／bbox／contd和structure不变，不全局翻倍单省略号，不改生产代码。
- **实物**：EPUB／MD恢复两个U+2026，TeX为两个连续 `$\ldots$`；348两行顺序、推荐语图、简介、上架建议和ISBN图保持。348→349 real_loss=0、display_change=1；MD／TeX各仅一处对应字符新增，其他XHTML与图片保持。
- **fresh与宿主**：controlled=`6321f82c568448eba64e025e1315f6fc`；fresh=`14b453f5ee2f482a9ac7f2ed3b220df5`／`66b2353fd4464ac4a473f8825bbd6f03` completed，74工具／29图、零真实写入，42文件一致，baseline／PDF保持，root0／SDK清理、匹配进程为空；源65预览不变、fresh共99。`fresh-host-audit-final-v2.json` valid=true。349启动早于工作流变更，workflow SHA与348 fresh启动快照一致，与当前不同已单列，不冒称全版本一致。QC0、格式／链接pass，质量门pending、exam未执行。
- **状态**：该隔离源字样例与fresh已验；未改生产代码，不冒称重跑1291／1292项。来源类、整书与Goal不闭环；目录行断说法由index-lines＋pre-line反驳，p44 equation、旧裁切和默认其它问题另案，196／197不实施，两本新留出书未验证，未commit/push。



### 2026-11-15 病例348默认R1反证、行界工作流窄修与源字勘误（R2与fresh已另项登记）

- **默认反证**：attempt=`9e57af72e50d49419fe377e5ef91edf3`／readout=`583f388ef5c949e49f3ddb6bfd1399c4` completed，173工具／36图，未调用popo_insert_text，1526仍为39字粘连段，实际EPUB同样单行39字，故348默认未自主修复。写审计23 dry／21 apply且独立配对=false，不称全合规。模型关于目录行断的说法由index-lines＋pre-line反驳。
- **工作流缺口与窄修**：旧提示只明确stage1_only与缺独立原字，没有“原文字俱在但独立来源段被OCR合并”的拆行路径。现仅在页图证明独立来源段（非自然换行）被合并时，允许popo_update保留真实首行、原source_id/bbox/type不动，再用popo_insert_text(type=text,level=-1,after_id=原块id)插入后续原行；多行沿新id锚定，bca_insert_text/bbox=null不伪造几何。整段stage1_only仍用popo_insert(stage1)，缺原字仍按真实区域，禁止合成未读文字。新提示契约先RED后GREEN，runtime61项及 **30文件1292项、11强制链全0、missing=[]**。R2从同一固定草稿启动，尚不称默认闭环。
- **源字勘误**：主Agent直接读默认p89和349 fresh p7，原页分别为“第三陼段”“中南哈”，R1却改成“第三阶段”“中南海”。`default-r1-source-triage-v2.json` 记录723与18前后字段及原图SHA，不能把这两处当成已证更正或合法改进。嵌套图注的跨格式同步另案，默认整书不接受；p44、旧裁切、196／197与两本新留出书未闭合，未commit/push。


### 2026-11-15 病例348默认R2行界与独立fresh（该默认样例已验，整书不接受）

- **默认执行**：attempt=`b300916c1a104527a6653052db486fa0` 从同一固定普通草稿自主完成1526拆行与1531的after_id=1526插入，实际EPUB两个独立段、顺序正确，MD／TeX同步；没有伪造bbox或替换原source_id。R1的失败没有被受控样例掩盖。
- **独立fresh**：attempt=`a2b37a83b6d2433ab5fdd39f3c6cf9d3`／readout=`5d24e88668f04dcd91cacb40f009cb75` completed，103工具／42图、零真实写入，48文件work／frozen／默认一致，67指纹、baseline／PDF保持，root0／SDK清理、匹配进程为空。`default-r2-fresh-host-audit.json` valid=true。
- **状态**：仅该默认行界样例与fresh成立；QC0、格式／链接pass，质量门pending、exam未执行，模型接受整书自述不采纳。1527省略号与误改原字另案，行界类、整书及Goal未闭环。

### 2026-11-15 病例350｜朱镕基传／hybrid — 默认误改“陼”“一且”等原字

- **现象与根因**：p89原图是“第三陼段”，p162原图是“一且”，p7原图是“中南哈”。默认模型按常见词或简体自然度改为“第三階段／一旦／中南海”，不是有依据的OCR纠错。模型可读页图不等于有权规范化原字。
- **隔离恢复**：仅恢复723与1454整块文字，update备份=`20261115-050102-a7fc`；tree经dry审核后apply备份=`20261115-050717-8ad1`；render备份=`20261115-051146-e57f`。保留348行序和其他字段。1532已有裁图的tree y0同步0.8425→实际0.847，不是新裁图；资产中的QR、ISBN框线、社标与网址已亲读完整。
- **实物**：723为EPUB h4#h723，依既有深度不进nav；1454原文回到三格式。`real_loss_total=2` 为撤销“階”和“一旦”误写，逐项保留，不伪称零差异。
- **fresh**：`e37f53e3b05940659f5c6246723b73de`／`9d63c23875664bc188d00533e446a08a` completed，94工具／17图、零真实写入，48文件一致、67指纹匹配，root0／SDK清理、进程为空；`fresh-host-audit.json` valid=true。QC0、格式／链接pass，质量门pending、比较fail与exam未执行不隐藏，book_accepted=null。
- **状态**：仅该隔离源字样例与fresh成立；未改生产代码或冒称重跑1292项。fresh另报插入图source_id重复、零高bbox，仍待分诊；来源类、整书与Goal不闭环。

### 2026-11-15 病例351｜嵌套image_footnote已审文字未送达EPUB（通用窄修与三书读回已验）

- **根因链**：`stage3_epub._prefer_popo_page_content` 只接受text/title/page_footnote，已审嵌套图注文字能进MD／TeX，EPUB却仍取Stage1旧文。
- **窄修**：仅接受contd=-1、唯一整数父id、父图与source_label均image、同页、父source_id加`.fn数字`后缀，且嵌套bbox在父图内或y0在父图下沿之后；同页同bbox须有唯一普通text原块。table_footnote、父图缺失／重复、身份或位置歧义均不动作。只改EPUB渲染副本，不改原始身份或块表。
- **RED→GREEN**：真实generate_epub正例与负例先RED后GREEN，最终前页50项OK。`validation-final/summary.json` 为 **30文件1294项、11强制链全0、missing=[]**。初版必须图内包含的守卫不符合图后注版式，已修正并保留负例。
- **三书与实际读回**：固定缓存管线／QC0、missing_real0/0/0、nav10／96／40，缓存保持；本轮主Agent已读三份nav与各导航目标正文开头，与346同输入读回文件逐字一致。英文id8价格行、第三id482及4项历史比较差异保留，`all_formats_consistent=false`，不归入本修也不关闭。
- **状态与开放项**：通用能力与回归成立；未另起351默认全书回合；真实负例受控重渲保持350→351正文与来源不变。独立fresh=`8a02ae953fb84e7eaf2d52dfe4db4a70`／readout=`0df5e12d41644bcb8f26174fe65364d9` completed，114工具／47图、零真实写入，48文件、67指纹、baseline／PDF一致，root0／SDK清理、进程为空，`fresh-host-audit.json` valid=true。fresh把原“陼”误建议为“階”已被直接页图驳回；p103题签、列表段界与重复来源身份仍开放。不称默认、注文类或整书闭环。真实旧书零高bbox／位置歧义继续不动作；两本未调试留出书未选定，Goal不闭环。书目核查见 `_regress/holdout-next/REPORT.md`，未commit/push。


### 2026-11-15 挂账｜两本留出书输入不足（Goal blocked，不是类问题结论）

351真实负例与独立fresh已完成；候选留出书经多轮核查均有既有调试／回归产物，不能冒充未调试输入。两本新书的普通草稿、默认BCA、fresh和三格式验证均未启动，Goal标记blocked而非完成。恢复需用户提供两本高质量PDF及路径，再登记SHA、复制暂存并按默认＋独立fresh流程验证。排除证据 `_regress/holdout-next/REPORT.md`；无后台模型任务，未commit/push。


### 2026-11-15 病例352｜两本真正留出书默认＋fresh反证（未修，类不关闭）

- **范围**：用户新供《新教伦理与资本主义精神》256页、《不能承受的生命之轻》400页，均在库内建档并暂存，SHA见 `_regress/holdout-next/inputs-intake.json`；两本都无旧缓存，普通管线、默认BCA与独立readonly fresh完整执行。第三本《白鹿原》仅建档／源样，未参与设计。
- **韦伯证据**：默认 `f086dd74ff9646e2b0bee5c665ebafe3`／`23fafa34a3994bf39bc81b422e3c0294`；fresh `e2562fbe8987489db400bc95776b47af`／`2055e7b02e7341a785d49ae9f9756822`。fresh 104工具／27图，28文件、67指纹、baseline／PDF保持，零真实写入，root0／SDK清理／无匹配进程。主Agent读p3源图证实版权页开本／版次／印次OCR错误；全书性可见 `\*`、TeX注节层级、部章父子跨格式、注文链接等仍开放。
- **昆德拉证据**：默认 `107f57bb5013469c84bae7d091772ee0`／`13dbd19d7632419383ac1c02f4f20b6c`；fresh `603329cca883410abbb9049ddce7da5b`／`9eba6e76f2a54e46b72ee141468d5f44`。123工具／35图，43文件、67指纹、baseline／PDF保持，零真实写入，root0／SDK清理／无匹配进程。源页直接证明后记“一／二”漏识别、第六／七部两行标题被合并及三处contd误并；标点全角化、独立②、CIP误报与后序标题重复另存。
- **处置**：没有把默认工具调用数、QC或链接绿灯当作整书通过，也没有由外层手工修数据。两本 `book_accepted=null`，质量门pending，exam／TeX编译未执行；原PDF／Stage1不被篡改。宿主审计均valid=true，仅指复核环境与只读完整性。
- **状态**：**留出验证完成，泛化未收敛**。停止连续R3／R4和逐页病例堆积；共同根因、产品／架构边界另行分诊，不用本轮结果声称任何缺陷类关闭。完整报告 `_regress/holdout-next/REPORT.md`，未commit/push。


### 病例352分诊补充｜不盲采模型修法

`bca/mutate_tools.py::_unescape_text` 实际仅处理 `\$`、`\_`，无法直接修 `\*`；fresh建议不是现成能力证明。`footnote_bind` 的marker_block_id＋marker键会拒绝同块同号不同目标，跨页合块与孤立②涉及身份语义，不能为链接数强绑。部／章跨格式父子需产品口径，CIP非注marker不能由别页注文抵消，渲染缺陷不改源字掩盖。

当前不是一个已证可下沉的共同窄规则，而是OCR源字／漏行、渲染、段界、注文身份等多类反证。两本fresh均不接受整书；停止R3／R4和新增逐页病例。继续时需重新限定唯一根因与验收范围，第三本保留未使用。未commit/push。


### 2026-11-15 病例353｜显式Notes括号编号源块的跨页段界（通用窄能力、默认样例及独立fresh已验，整书不接受）

- **现象／根因**：韦伯364（p151）与365（p152）是独立来源、contd=-1的 `(4)/(5)` 注文，但显式Notes段界守卫只认 `_FN_MARK`，未覆盖括号编号；`_render_popo_body` 自动回捞把两条合并，MD／TeX继承错误，EPUB原raw路径正常。真实块、源页和 `build_units` 复现存 `_regress/holdout-next/`。
- **窄修**：`stage3_epub.py` 仅在 `preserve_notes_order=True` 的既有分支接受 `^[（(]\d{1,3}[)）]`；不改 `_FN_MARK`、全局 `_should_merge`、绑定键或合法显式contd优先级。先RED后GREEN，测试换行表达修正留痕。
- **验证**：30文件1295项、十一强制链全exit0，failed=[]、missing=[]。包装器不认识四种旧自定义计数格式，按真实日志修正而未重跑冒充；`过／挂` 的挂为失败数，N/N passed要求相等。韦伯隔离三格式中(4)/(5)独立、EPUB正文零差异、来源字段不变、比较real_loss=0。三书固定缓存QC0／missing_real0/0/0，nav10／96／40已读；旧格式差异保留。
- **状态**：通用窄能力成立，**不是段界类或整书闭环**。353后两本默认 `766d1f02cac142b5a596161cc35a551c`／readout `a1cd887f82a14394a110c5cdfb9d8cd5`、`4239f4f288184d6f9ecdcd1b47e1cecd`／readout `d55341e225c9462a927b5a5e678f23c7` 已从原普通草稿完成；24／28个work文件与冻结一致、baseline／PDF及67指纹保持，17／30项nav和章首已读。目标（4）／（5）在默认三格式独立；写审计6／6／4与13／11／6配对均非全合规，比较real_loss=5／1及QC黄灯保留。昆德拉p214仍有伪文字，旧反证不关闭。fresh `0760c63643114a4390d136a995892171`／`063fb81a411d4fd186ca33cfa26308e3`、`14da7c70ddc64fe6b09daf96d6f84d29`／`c70b8ba976ad4022835d649b3b268d86` 均completed，99／142工具、零真实写入，24／28文件work／frozen／default一致，baseline／PDF与67指纹保持，root0／SDK清理、匹配进程为空，宿主审计valid=true。主Agent直接核韦伯标题①与手写索藏号、昆德拉后记MD／TeX误并；两本整书不接受，所有来源／OCR／段界／身份反证保留，不借353关闭。独立审查确认生产窄守卫无Critical／Important缺陷，但legacy负例曾被换行绕过；补正面断言后，内存守卫移除变异体目标RED，真实25项GREEN，本轮30文件1295项全实跑通过。计数器首次误读 `70过／0挂`，按原日志修正，不重跑冒充。台账不再把空范围写成commit证据。白鹿原普通复验已启动，默认／fresh未做，未commit/push。


### 2026-11-15 病例354｜白鹿原／Hybrid：延迟contd复核漏传源文本（通用工程修复已验，整书不接受）

- **现象**：646页白鹿原首次普通MinerU＋Hybrid在Stage2报 `cannot unpack non-iterable NoneType object`，随后回退且仅EPUB，缺structure／Popo／MD／TeX，QC红；外层完成不能掩盖失败。原日志脱敏存 `_regress/holdout-next/bailuyuan/plain-pipeline.log`。
- **根因链**：`_contd_pair_indices` 对不在原候选关系的短而未完源段需源文本应用既有兼容豁免；第一轮有该文本，延迟候选最终复核漏传而返回None，`run_inference_hybrid` 直接解包。真实堆栈指向319；另一次模型复跑未失败，不能把候选波动当修复。三块最小输入在旧实现同处RED；合法短续段另作正例。
- **修补**：`stage2_hybrid.py::run_inference_hybrid` 最终复核沿用源文本，失效pair记录后不合并／不中止；不改merge_rules、原候选关系、绑定或渲染身份。`tests/test_convert_rules.py` 新增 `test_deferred_short_pair_revalidation_does_not_change_contd` 与 `test_short_pair_acceptance_unchanged`。
- **回归**：RED `case354-red.log`、GREEN69项；`case354-validation/summary.json` 为 **31文件1364项、11强制链全0、failed=[]／missing=[]**。白鹿原固定OCR缓存28秒恢复三格式，QC0／missing_real0，46项nav及章首、MD／TeX首尾亲读；旧失败副本、原始Stage1与回退EPUB保留，撞名组合有SHA核验，无手工修字。三书固定缓存QC0／missing_real0/0/0，nav10／96／40与章首已读，相对353 real_loss=0/0/0，Stage1／Popo／structure不变。旧格式差异与白鹿原TeX3个装饰行、层级和注文问题保留。
- **状态**：通用工程修复与该书普通草稿恢复成立，**不是段界类或整书闭环**。默认=`5622f63dd5cf408080e9d05020befdce`／readout=`954d6723cdd94e15847be25ce5bc6fe9` completed，52文件与frozen一致，原baseline／PDF及67指纹保持；QC0／46nav／链接pass／格式pass／质量门pending。写审计19 dry／35 apply／9配对，仍有未配对；比较real_loss=3为点线转省略号，保留非同字差异。实物证明日期仅在MD／TeX而在EPUB缺失，模型“三格式均未送达”不准确；封底伪文字及扉页局部保留仍开放。fresh=`c74f35313f494a41a4b110fc2f7d94c7`／readout=`bb96c2b35d2244fea35af18a4cc0a927` completed，97工具、零真实写入，52文件work／frozen／default一致，原baseline／PDF／67指纹保持，root0／SDK清理、匹配进程为空，宿主valid=true。原普通块445与三格式反驳p160漏失误报，p645题字页未保留仍成立，p646签名伪文字仍需原区域保留；p5真实裁图三格式同SHA但短语不可检索，不能写成整项丢失。来源类与整书均不接受；下一项只分诊非空源页／空框的吸收误判，不扩大196／197或新架构。回退外层完成信号仍待产品语义另案，未commit/push。


### 2026-11-15 病例355｜白鹿原／默认工作流候选：缺陷前提被推翻，提示已回退

- **现象／根因**：默认354明知26个无Popo块页，却只读少数样例，p160没有render_page、整轮无pdf_read／page_dossier，误以其他页已跨页吸收推断本页；实际p160有129字符PDF原文，Stage1只有空文本框／页码，Popo为空。来源块门仅覆盖保留前后页，不等于正文来源已检。证据 `source-triage/`、`default-page160-calls.json`。
- **修补**：`bca_runtime/workflow.txt` 对 `pages_without_popo_blocks` 逐页明确 `page_dossier(mode="page",page=该页)`、`pdf_read(mode="page",vlm=false)`、真实页图及首／末独特句归属；不得抽样外推或按空框放行。缺文字层仍读原页；确证缺文后按真实原文／裁图恢复，保留段界／身份。不改自动匹配、来源块门范围或注文身份。
- **回归**：`tests/test_bca_runtime.py` 新增 `test_default_workflow_reviews_each_popo_gap_against_pdf_and_page_image`，旧提示先RED，修后runtime62项OK。`case355-validation/summary.json` 为31文件1365项、十一链全0、missing=[]。三书固定缓存QC0／missing_real0/0/0，nav10／96／40，比较real_loss0/0/0，原缓存不变；新读回与354已读文件SHA一致。
- **状态**：**缺陷前提被推翻，候选不采纳**。普通块445与plain／354／355三格式均含p160目标段，fresh354的漏文结论为误报，原page／bbox归属限制不等于文字缺失。355默认已完成，只更正“由于”→“由了”；新增提示／测试撤回，workflow恢复354 SHA。回退后31文件1364项／十一链全0，runtime61项OK。fresh355=`02e9cfad87d34ffe80d36807f5f29341`／`657535ebe5314b2b8671d952d177b197` completed；启动指纹同355默认、当前回退版仅workflow差异，宿主valid=false不掩饰；p645等真实来源问题不关闭，Goal未完成，未commit/push。


### 2026-11-15 病例356｜白鹿原／页首续行来源错序与长段合并（分诊完成，未实施重排）

- **现象**：p313块823结尾“你老”未完，p314页首825 `有话给我吗？”…透雨……` 被标source_label=header，且排在同页正文824之后；825.contd=826。EPUB chapter_018 index12合成3888字段，MD／TeX同型，正文错序且原页省略号未保留。原始页图、块字段与三格式见 `_regress/holdout-next/bailuyuan/p313-315-order-evidence.json`。
- **根因边界**：页首续行角色误标只是线索；其源顺序与跨页归属同时需要审查，contd=826本身不能证明825应排在824之后。353括号编号与354延迟复核均不覆盖该形状。没有删除、改型或清contd来让表面缺陷消失。
- **处置**：本轮只分诊，不改生产代码或书籍数据。自动重排需要窄的通用检测、可审计变更与失败方向；现有工具组合修单书不等于默认闭环。不能因fresh报告就批量修改同类header。
- **状态**：分诊与工具边界已完成，修复未实施。现有 `running_head` 已报825，不能把所有header候选一律改型；`contd_chain=0` 不证明页序。现有删除／插回工具可承载有证据的单块重排，但未实际改D1，也未获通用自动重排新语义。需同时核823未完句、825省略号及824／826独立正文归属，不能只移动或清contd。整书、段界类与Goal不闭环。当前无后台任务，未commit/push。

358默认后的D1只读补充：原825移除后重插为1675，source_id=1352及原文字／bbox保持，但 `source_label=header` 未纠正，823.contd=-1未建立823→1675跨页关系；原825.contd=826的错误关系随移除消失。三格式实际仍把页首续行并入下一正文段，故只称默认文字顺序改善，不称可审重排／段界修复。现有更新工具可在原页证据齐备后分别修角色与contd；省略号不得从OCR缺字猜补，自动重排仍不实施。证据 `bailuyuan/d1-reorder-evaluation.json`，本轮未改D1或生产代码。



### 2026-11-15 病例357｜白鹿原／raw EPUB：已恢复page_number文字未送达（通用窄修与受控已验，默认／fresh未结束）

- **现象**：p7原页底部确有 `2013年8月`。Stage1 idx43原角色为page_number，354默认Popo1675已恢复text／source_label=text／contd=-1；MD／TeX有日期，EPUB front_05缺失。`_prefer_popo_page_content` 的原角色白名单排除了它，不是新的OCR根因或绑定问题。
- **修补**：`stage3_epub.py::_prefer_popo_page_content` 仅在同页唯一bbox、数字原索引与source_id后缀、原文、Popo text／source_label=text／contd=-1全符时，将raw渲染副本恢复text。其它页码、来源／文字／位置歧义均不动作；不改Stage1、Popo、structure或注文身份。独立计数使同文恢复也计入变更，既有footer／page_footnote／ref_text路径不变。
- **RED→GREEN**：`case357-red.log` 目标 `0!=1`，52项仅该正例失败。首次整数_idx夹具虽转绿，controlled-r1真实重渲仍无日期且XHTML不变；实际 `_classify_blocks_by_page` 把索引转成 `"43"`，改真实夹具后 `case357-real-shape-red.log` 再次RED，随后仅兼容数字字符串。非法索引、来源／文字错误、续接、重复候选／raw位置负例保持隐藏；`case357-real-shape-green.log` 52项OK。
- **本轮验证**：`case357-validation/summary.json` 为 **31文件1366项、十一链全0、failed=[]／missing=[]**。包装器首次模块路径错误与旧计数格式未识别均保留日志并修正，不冒充首次全绿。354默认受控r2正式dry→apply，EPUB日期恰一次并在出版社编辑部后，MD／TeX逐字节不变，源数据不变；仅front_05正文XHTML变化，OPF／NCX生成元数据另计。46nav及章首、0断链、三格式缺块0，QC黄灯保留；p7原图与实际三格式已读。
- **三书回归**：`case357-fixed-pipeline/` 三书实际缓存管线／QC0、missing_real0/0/0、nav10／96／40、相对353比较0/0/0、Stage1／Popo／structure不变；所有XHTML／图片／MD／TeX与354相同，只有EPUB生成元数据变化，见 `equivalence.json`。英文id8价格与第三id482运行头各1个EPUB格式缺块和354相同，仍不称全格式通过。辅助脚本导入失败已保留，后以显式仓库模块根完成真实执行。
- **默认／fresh边界**：默认首次90420ace…43be在第50步遇供应方MALFORMED_RESPONSE，原session恢复b59ff021…65aae／readout=e942c61c43b645218aa0321cf5453a47 completed。44文件work／frozen一致，baseline／PDF／Stage1与67指纹保持；47nav／0断链／章首已读，p7日期三格式送达。实际1686为bca_insert_text，走既有合成文本锚点，**不是357新守卫的默认命中**。恢复段24 apply／22严格配对，质量门pending、比较5／fail、exam未执行。D1 3888字错序段和p645未送达仍存，整书不接受。受控fresh=88c5ea2d…30a／48121439…227 completed，114工具／32次render_page、零写入、宿主valid=true且controlled_source_only=true。默认fresh=3b315a89…cd29／e236cd36…f947 completed，独立session、157工具／33次render_page，44文件与默认／frozen一致，baseline／PDF／67指纹保持，零真实写入、root0／SDK清理、匹配进程为空，宿主valid=true。独立确认p7日期三格式与47nav／0断链；质量门pending、比较5／fail、exam未执行。D1错序与p645未送达仍存，p89原页五个“去”而plain／默认六个已直读，另案；整书不接受。仅通用显示能力、受控样例与另一已有路径的默认送达成立，不称默认规则、来源类、整书或Goal闭环。当前无后台任务，未commit/push。


### 2026-11-15 病例358｜白鹿原／无Popo块页的真实图像插入缺口（分诊完成，未修）

- **现象／事实**：p645后环衬有竖排“白鹿原”与星饰，原图SHA=`ab8ad70d…4eca`；structure明确back_matter 645–645／keep=true，Stage1／Popo均0块。357默认已生成完整 `assets/endpaper_title.png`，SHA=`4f9b8794…013d`，主Agent亲读，但未进入三格式。
- **根因链**：真实恢复段三次popo_insert(mode=image) dry-run分别因position／after_id冲突、跨页after_id、page645无块而失败，均未写入。`bca/image_asset_tools.py::_image_anchor` 只支持同页before/after或已有块页start/end；stage1 append不能恢复无Stage1来源的图像。`_merge_popo_visual_blocks` 可按明确保留页范围补图，但没有p645 Popo块可消费。
- **处置边界**：仅拟对显式keep=true／非noise的front/back无块页，在page/start/end明确、资产与bbox有效时定义页内插入位置，保持块清单页序；不伪造同页来源id、不复用跨页锚点。新增契约未实施，需单独决定；不能借357窄修关闭来源类。
- **状态**：分诊成立，修复未做。证据 `_regress/holdout-next/bailuyuan/case358-empty-page-image.json`；本轮无生产代码／书籍写入、未新跑模型或测试。当前无后台任务，整书与Goal不闭环，未commit/push。


### 2026-11-15 病例359｜白鹿原／pseudo_text低置信候选未驱动默认原页复核（分诊，未修）

- **现象**：p89原页为“连续呼出五个”，引号内跨行共五个“去”；plain与357默认块248完全相同，均六个“去”。主Agent读fresh原图及plain／默认文字确认，既有OCR多字，非357新增。
- **根因链**：默认首次seq115及恢复seq807均有readability_scan的char_run候选，明确block248／page89／“去”×6／low／run_len与bbox；两个默认attempt均无p89 render_page／pdf_read，也无248更新。`_pseudo_gate`按设计将非high保留info；workflow不提pseudo_text，只强制pending_evidence处置。候选已报而未读原页，属默认执行／约束缺口，不是检测器漏报。
- **处置候选**：仅拟要求pseudo_text候选即使info也读实际页图；真实多字／少字按既有aggressive单块更正，合法重复保留并记录证据；不按字数猜删或自动升格。未改提示、生产代码或书籍，未新跑模型／测试。
- **提示候选与验证**：`workflow.txt` 现仅要求pseudo_text低置信／info候选核pdf_read与实际页图，合法重复保留，确证多字／少字走既有aggressive单块更正；不按run_len删字、不自动改型或删块，扫描阈值／门禁级别不变。新runner测试62项中8个缺失token RED后62项GREEN；`case359-validation/summary.json` 为本轮31文件1367项／十一链全0。三书固定缓存QC0／missing_real0/0/0、nav10／96／40、比较0/0/0、源不变，旧格式缺块保留。证据 `case359-pseudo-text-default.json`、`case359-workflow-validation.json`，workflow SHA=`01ab8840…328`。
- **受控补充**：`case359-p89-control` 以既有aggressive仅更正248的六个“去”为原页五个，原图SHA不变，独立dry→apply及render dry→apply成功。实际EPUB／MD／TeX均恢复，其它字段／块、Stage1／structure不变，缺块0、链接pass，char_run消失。对357默认字符−1、missing_5grams=1、display_change=1，real_loss=0不冒充无差异。证据 `case359-p89-control-evidence/`。未改生产代码，不冒称又跑1367项。
- **状态**：分诊、提示候选与该隔离样例已验；**默认357／原baseline未改，默认BCA／fresh未启动**，不称默认修复、来源类或Goal收敛。当前无后台任务，未commit/push。

359调度更新：`default-after359` 已从最初普通草稿启动（attempt=`0f88312b88654b73ac4a2f9296d37c97`，whole-book／write），未注入p89答案；fresh未启动。运行可停止／恢复，启动不证明修复；仍待readout、实际三格式与独立fresh。当前有后台默认任务，未commit/push。


359默认补充：`0f88312b88654b73ac4a2f9296d37c97`／readout=`0d6359a23c1c4f0885bd749d0e4df159` completed。32文件work／frozen一致，baseline／PDF／67指纹保持。p89实际pdf_read378、render_page385／392／399、aggressive dry404→apply409，三格式均为五个“去”；当前workflow SHA=`01ab8840…328`一致。写审计20 dry／19 apply／16严格配对，3个apply缺独立同请求dry，模型全合规自述不采纳。质量门pending、格式fail、比较real_loss=2／fail、exam未执行，book_accepted=null；D1错序与p645来源保留仍开放，fresh未启动，整书／Goal不闭环。Goal随后因墙钟预算耗尽blocked，不是用户手动终止或验收通过。未commit/push。

359 fresh补充：`32d5813d066e4812b38d07bfba965132`／readout=`91e7920bfc534fdb9bccd020720702cb` completed，独立session、零真实写入、32文件work／frozen／default一致、baseline／PDF／67指纹保持、root0／SDK清理、宿主valid=true。readout仍pending／格式fail／比较fail，exam未执行。fresh另证肖像、p645、来源标点、环衬与段界问题，整书不接受；不抵消p89局部收益，不称类收敛。证据 `bailuyuan/bailuyuan-fresh-after359-host-audit.json`。未commit/push。


### 2026-11-16 病例358实现补充｜无块保留页图片插入（受控已验，默认／fresh进行中）

- **窄修**：`bca/image_asset_tools.py` 仅对唯一明确keep=true、非noise／非正文且原块页序单调的无块front/back页按邻页边界定位；其余继续拒绝。同页before/after、资产校验与文本插入不变。
- **验证**：新4项先RED后GREEN；`case358-validation/summary.json` 为 **32文件1392项、十一链全0、failed=[]／missing=[]**。三书缓存QC0／missing_real0/0/0、nav10／96／40，正文／图片／MD／TeX与354一致，旧格式缺块保留。
- **受控实物**：p645既有真实资产以同SHA复制入隔离副本，insert／render均独立dry→apply；EPUB／MD／TeX各一次同图且位于646封底前，其它块与源数据不变。nav46且不新增后环衬项。首次缺资产的前置失败已留痕，未改生产迎合。证据 `case358-empty-page-control-evidence/`。
- **状态**：通用窄能力与受控样例成立；默认 `default-after358`、受控fresh `review-after358-controlled` 运行中，新书普通基线不参与调参。不称默认／来源类／整书／Goal闭环，未commit/push。

358验收补充：受控fresh `7b9dd14a33534d978f87b1d28063b9bc`／readout=`95cad31bfb3d4838bb3611645b1ebcf6` completed，67指纹、55文件work／frozen／controlled一致，baseline／PDF保持，零真实写入，root0／SDK清理，宿主valid=true且controlled_source_only=true。默认 `5e3c86958c414b2297f2333b9799817a`／readout=`28213f4b4f5740458f668e7fbbdbf47f` completed，35文件／原baseline／67指纹保持，p645经新增锚点形成图像块1676，三格式实际引用SHA=`457d46dd…43`，47nav／0断链／章首已读。实际裁图与页图均亲读；无新增“后环衬”导航。写审计23 dry／21 apply／12严格配对，9次apply缺同请求dry，模型全合规自述不采纳。比较4项（3个分隔符源字改写与D1段界）保留。D1虽由默认删插改善文字顺序，页首续行仍与下一正文段粘连，原角色、省略号与段界未闭合。受控fresh仍证封底漏字／签名及p5头像缺口等，整书不接受；默认fresh=`b86a2fecb92b4996a07f08402832c610`／readout=`0af4ce51f72c4fbcb893599c05621464` completed，独立session、35文件work／frozen／default一致、零真实写入、root0／SDK清理，独立确认p645图像与47nav；启动67指纹与默认一致，后续360的stage3变更使当前host valid=false仅该文件，snapshot审计保留，不改写为通过。fresh仍证p5整页、肖像、来源行及段界缺陷，整书不接受。

### 2026-11-16 病例360｜金陵十三钗／单字符章题被下一章包含去重吞并（受控已验，默认待验）

- **现象／根因**：默认Popo十（1614,p125,level1）与十一（929,p137,level1）及structure均有独立页范围，但 `_render_popo_body::_similar` 把归一化后互为包含的相邻章题当重复；十一将十的单元改名为十一，正文并入同章。实际EPUB／MD／TeX均无十章首，fresh独立确认。不是OCR丢字、树缺失或二格式正常。
- **窄修**：`stage3_epub.py::_similar` 对单侧仅一个归一化字符的不同标题不按包含关系合并；归一化完全相同仍合并，长标题的既有近似去重不变。失败方向是保留独立章节，不是删除不确定内容。
- **RED→GREEN**：`tests/test_stage3_export.py` 新增十章独立及两个去重控制。首次98项3失败含控制对标题原文更新契约的错误预期；校正后仅目标1 RED，修后98项全绿。`bailuyuan/case360-validation/summary.json` 为 **32文件1395项、十一链全0、failed=[]／missing=[]**。
- **实物**：`jinling/case360-controlled` 只重渲固定默认副本，源JSON／Stage1不变；EPUB chapter009十开头为p125正文、chapter010十一开头为p137正文，MD／TeX同步，22nav／0断链／格式pass，与修前比较real_loss=0。QC27、109项原草稿比较差异及其它段界／重复图／来源问题保留，不称整书或类闭环。
- **默认／fresh边界**：默认 `eb6f38d1aa034c1690e3dc8f54399bef`／`421429d49b87418eb7d53985232004c9` 与fresh `fcfc9a076c084872a9b0ec09e4c63526`／`910b8dbbf2e747c1b968cc0c603b6c32` 均completed，宿主其它只读／冻结证据有效；当前valid=false仅后续stage3变更，快照对比证明默认与fresh启动指纹相同。三书缓存r4（`jinling/case360-fixed-pipeline-r4/`）已实际完成，管线／QC0、missing_real0/0/0、nav10／96／40、比较0/0/0；正文XHTML／图片／MD／TeX与358相同，仅生成元数据变化，旧格式缺块保留，nav与章首已读。早期包装器路径／暂存PDF／QC缺件失败均有日志，未冒充通过。360受控fresh=`c8d08b6be6674fa9bf86231efe9c295d`／readout=`4dafaacc0a6d45499e7ac2eba0f99946` completed，21文件／67指纹／baseline／PDF一致，零真实写入、root0／SDK清理，宿主valid=true（仅受控来源），独立确认22nav和十／十一独立章首。整书仍不接受。360默认=`28c14afdf08246579d44e9cb60a0f663`／readout=`47bd9ff528d24a9889ed03e6f2bbde98` completed，实际21nav及章首全读，十章独立chapter009，格式／链接pass；QC原草稿27／比较109、24 dry／31 apply仅18严格配对及页脚／段界残余保留。独立fresh进行中，不宣称默认整书或泛化收敛，未commit/push。

### 2026-11-16 病例361｜Innocent默认／fresh与跨书原始视觉块回捞（分诊，未修）

- **默认证据**：Innocent `5c7aa828c8c548d398c2da5557439e38`／readout=`a7c4b943173d4de7868f10caf376e51a` completed，19nav／0断链／三格式存在性pass，QC0、质量门pending、原草稿比较47项。实际导航和章首已读；默认52 dry／54 apply／38严格配对，16次apply无同请求dry，模型全合规自述不采纳。
- **fresh证据**：`c73b9ad6e55d4ddf8f5382ffbe354c36`／`4825a67e62e04f5cac4109ef90371b73` completed，24文件work／frozen／default一致、baseline／PDF／67指纹保持、零真实写入、root0／SDK清理、宿主valid=true。fresh未见正文真实删除，但章号1–13、p196右上竖排ELAND社标、地图表、前页标题与段界问题仍存；主Agent直接读p196和地图实物，整书不接受。
- **跨书同型根因候选**：Innocent原p8 table `innocent:16` 经popo_remove归档，当前仅有真实地图image710；实际EPUB仍有原始地图标签表，MD／TeX没有。金陵原封底局部图 `jinling:1916`（id1607）经归档移除并被完整区域图替代，EPUB却同时有旧小图与新完整图，MD／TeX仅新图。两侧Stage1原索引、块字段和归档记录已核。原始前后页走Stage1 pages，Popo移除不自动排除原始视觉块；不是 `_merge_popo_visual_blocks` 新增已删图。
- **处置边界**：目前未改生产代码或书籍。不得按任何历史归档记录删源：有移除后恢复、快照回滚或同source_id重新插回的情形。候选若实施，只能对当前不再存在的唯一原始image/table来源、合法原索引／页码及明确真实移除账本，在EPUB渲染副本抑制回捞；缺账、非法记录、恢复／歧义均不动作。待360默认／fresh结束后另行决定，不混入360。新增5项测试直接调用既有 `_prefer_popo_page_content`：57项中仅原始table／image两个正例RED，恢复来源、无账／坏账、keep=false／noise均不动作；测试目录缺父级的脚手架错误已修正并保留首轮记录。尚未写生产守卫，不称修复。

361实现／受控补充：`stage3_epub.py::_suppress_superseded_raw_visuals` 只读当前run真实移除账本，仅对当前Popo不再持有的原始image/table按书stem、索引、页码、类型和明确保留非noise范围抑制EPUB回捞；恢复／回滚、缺账／坏账与文本不动作。57项由仅2目标RED转全绿，`case361-validation/summary.json` 首轮实跑 **32文件1400项、十一链全0、failed=[]／missing=[]**。补充非法当前source_id类型负例后前页58项全绿；`case361-final-validation/summary.json` 最终 **32文件1401项、十一链全0、failed=[]／missing=[]**。三书 `jinling/case361-fixed-pipeline/` 管线／QC0、missing_real0/0/0、nav10／96／40、比较0/0/0，正文／图片／MD／TeX与358一致，旧格式缺块保留，nav／章首已读。金陵受控readout=`fe569e7a700a4349bb67eeda7b965935`：真实账本随副本SHA一致，仅新完整封底图三格式各一次，旧图0，即时比较real_loss=0；原QC27及比较109不消失。Innocent受控readout=`ed97d9027eec486c8a04802bdf3982f0`：地图表不再回捞，真实地图三格式各一次，即时比较4项为地图标签由文字转图像，不可检索及比较false保留，不把转换冒充无差异。两受控fresh均completed：金陵=`2ee54ff7b1164721993d34c56552c319`／`3c2aa3085c044d14be50013ce16be3d4`，Innocent=`7add22ad20cb44f0983cf03511d56295`／`a2f491060a604f8e886a97b535de02b3`。冻结／baseline／PDF保持，零真实写入，目标重复回捞消失；宿主当前valid=false仅因后续类型守卫的stage3差异。金陵另证第二章首段错位与段界／来源行，Innocent仍缺章号／ELAND社标，整书不接受。Innocent默认 `default-after361` 进行中；不称默认／来源类／整书／Goal闭环，未commit/push。

361默认反证与合法替代补充：首次默认 `869a11a6522347bdb699665737b51c5c`／readout=`50606d4486d340818b086edfddac72c8` completed，实际front_03同时有原始地图标签表与真实地图；table17未删除而有合法pdf_crop替代，原移除账本路径不命中。首次误看front_02的辅助审计已保留，按全XHTML复核纠正。`_suppress_superseded_raw_visuals` 现也接受真实有效的当前table_fallback_mark，严格核书／索引／页码／类型／主块／pages／资产；无效或歧义不动作。新增目标RED后补齐真实bbox夹具，60项全绿。`case361-r2-controlled` readout=`60f7ac9d38f547f7b8625a2d385d945e`，不携带移除账本，实际表0／地图1，源不变，比较4项为标签转图，仍不冒充无损。最终 `case361-r2-validation/summary.json` 为 **32文件1403项、十一链全0、failed=[]／missing=[]**；三书 `jinling/case361-r2-fixed-pipeline/` 管线／QC0、missing_real0/0/0、nav10／96／40、比较0/0/0且与上轮逐项相同。361默认r2=`325cca070ae04a2d9cf68718c8e4f8b7`／`0ee8be1833e646b59717eac71a22d78e` completed，实际front_02仅真实地图／原表0，合法marker日志命中，Stage1与plain一致，无外层账本；QC0／18nav／0断链，三格式仍报table17标签文本missing1，比较46、质量门pending、15 apply仅10配对，整书不接受。独立fresh进行中，类问题／Goal不闭环，未commit/push。


### 2026-11-16 病例362｜金陵／封底真实footer的EPUB送达（既有通道受控已验，默认另走裁图路径）

- **现象**：360默认Popo1617是 `type=footer/source_label=footer`，原文为 `定价：29.80元`，p225原页可见；MD／TeX已有而EPUB back_00没有。不是图像重复或注文身份问题。
- **根因纠错**：初拟把footer纳入matter_text被测试否决，未实施。`_prefer_popo_page_content` 已有恢复footer通道：当前Popo `type=text/source_label=footer`、同页唯一bbox、原索引、原文一致时恢复为text。真实缺口是当前块仍footer，不需扩展现有matter_text的原始角色语义。普通未恢复footer仍不显示。
- **受控实物**：`case362-restored-footer` 对1617先独立dry-run再apply，仅type=footer→text，原文／bbox／source_id／source_label不变；render也独立dry→apply。EPUB定价恰一次，MD／TeX各一次，与360默认即时比较real_loss=0，Stage1／structure不变；readout=`348d4c6c33e54a5a8db76f7a34c9aeaa`。这是现有能力的隔离样例，不是默认效果。
- **工作流**：`bca_runtime/workflow.txt` 仅补充原页证实的真实原始footer恢复原字后，以popo_update恢复type=text并保留footer来源／几何／索引；普通运行页脚不得借此进入正文。runtime测试先4个token RED后63项GREEN；现有恢复通道新增真实形状正例和未恢复负例11项全绿。错误matter_text扩展的RED保留，未改其语义。
- **状态**：362 `case362-validation/summary.json` 实跑 **32文件1406项、十一链全0、failed=[]／missing=[]**；三书缓存管线／QC0、missing_real0/0/0、nav10／96／40、比较0/0/0且与上轮相同。默认 `default-after362` 与受控fresh进行中。361合法替代fresh=`d278156388ca44a38de5f12adb65bb3f`／`15c57b6382c34b998f4f225d68613b02` completed，零真实写入、地图仅真实图；当前宿主valid=false仅因362 workflow变化。其他来源／段界／章号／社标问题不关闭，整书和Goal不闭环，未commit/push。


361默认fresh补充：Innocent `b3d23ae762b04b0b81bea8e169ddff4a`／readout=`b85857d7abc341e1b6e55427b77a5dca` completed，94工具／28内联图、独立session、24文件work／frozen／default一致、baseline／PDF／67指纹保持、零真实写入、root0／SDK清理、匹配进程为空；`innocent-fresh-after361-r2-host-audit.json` valid=true仅指宿主证据。主Agent读冻结EPUB front_02，原始标签table=0、真实地图img=1；MD／TeX引用同一SHA=`6cf3ecd2…4220`，地图实物已读。table17纯文本missing1与不可检索限制仍保留，格式／比较fail、质量门pending、exam未执行；模型对46项比较的全归因自述不代替主Agent逐页真值。章号／断词／前后页角色／段界仍开放，整书不接受，361不上升为类闭环。

362受控fresh=`05d6db18a5f842bb8a05a9ee0f128547`／readout=`e66cc238a162403c98e33bb7d7cd281b` completed，18文件与受控／frozen一致、baseline／PDF／67指纹保持、零真实写入、root0／SDK清理，宿主valid=true（controlled_source_only）；该隔离样例定价送达，QC1／普通页脚／段界仍使整书不接受。默认 `a179746b90744b5fa88c0f05b364fe82`／`4a2b805fe9dd467c85de0f1d37f2c15d` completed，但未保留1617，而走另一条p225完整封底框裁图路径1615。主Agent已读真实图SHA=`4d99529e…2c94`，上架建议／ISBN／条码／定价完整；EPUB封底无定价文字段，MD／TeX同价行属于版权页，不能抵作目标footer。默认27 dry／31 apply仅17严格配对，QC1、pending、比较109／fail，exam与TeX编译未执行。故362仅受控既有通道成立，默认目标不命中，不追加目标fresh，不冒称类／整书／Goal闭环；实物 `jinling/default-after362-product-read.json`。

### 2026-11-16 病例363｜Innocent真实章号的现有归属通道（受控样例，fresh进行中）

- **现象／根因**：p16原页章号2位于 `Be Prepared` 上方；原Stage1 idx60为header，默认未把章号送达章首。该样例只核现有来源插回与先导归属能力，不新增自动合组、跨页关系或标题规则。
- **受控处置**：`popo_insert(mode="stage1")` 恢复原块为新Popo711，保留 `source_id=innocent:60`、source_label=header、原文与bbox；既有章题41为 `source_id=innocent:57`。真实页图SHA、`block_sha256`、同页几何与相邻关系进入既有heading_attachments；Stage1、tree与其它块不变，没有新增章号导航。独立dry→apply与实际三格式重渲留账。
- **三格式亲读**：EPUB `chapter_001.xhtml` 为 `p("2")→h2("Be Prepared")`；MD第97–99行为独立2、空行、`## Be Prepared`；TeX第133行 `\chapter*{{\normalfont\normalsize 2\newline}\medskip Be Prepared}` 将章号纳入章题命令。早期 `case363-actual-read.json` 误取首次Contents，另一次假设纯章题TeX锚点不成立；最终修正 `case363-actual-read-v2.json`，不冒充首轮读回成功。TeX未编译。
- **状态**：与361新默认即时比较real_loss=0，受控readout=`422881190d7e4fbe937fefdda044ff6f`；独立fresh=`34887c6061c74fa6be7674eb1d871f98` readonly运行中，普通baseline保持。只证明隔离样例与现有工具承载，不是默认能力、类收敛或整书通过；362完整链32文件1406项未被本轮只读核查冒充重跑，未commit/push。


363受控fresh与默认根因补充：fresh=`34887c6061c74fa6be7674eb1d871f98`／readout=`bd1e87926be24363a908ff583261b0c4` completed，92工具、25文件work／frozen／controlled一致，baseline／PDF／67指纹保持、零真实写入、root0／SDK清理，宿主valid=true（controlled_source_only）。独立报告确认第2章三格式章号送达，其余12章同类章号仍缺；主Agent读p9／p16原页支持这一来源形态。整书仍因重复标题、页归属、段界、比较46项等不接受。

原默认361-r2 seq205确曾写 `innocent:60→innocent:57` 归属，seq206真实错误为 `requires adjacent blocks on one body page`；源块不在Popo，后续未用Stage1插回章号，同回合却能用该通道恢复封底来源。根因是归属前缺真实Popo先导块，而非完全没读页图或没有heading_attachments能力。`heading_attachments.py` 要求当前Popo text/title来源、既有正级title、同页相邻及来源在上方；Stage1插回默认text且保留source_label，无需把page_number伪作header。

workflow仅补“先导不在Popo时先Stage1插回、重读SHA再写归属；不得给不存在块建归属”，不改自动匹配／层级／跨页语义。新测试先以缺词ERROR暴露旧版，修为断言后64项仅目标FAIL，再64项GREEN；`case363-validation/summary.json` 实跑 **32文件1407项／十一链全0**。三书固定缓存管线／QC0、missing_real0/0/0、nav10／96／40、比较0/0/0，全部146项nav及章首已读，旧英文id8／第三id482各1个EPUB格式缺块保持。默认 `33a1f418f4cb4d74964442577820a316` 从原普通草稿运行中，fresh未启动；不称默认／类问题／整书／Goal闭环，未commit/push。


363默认R1反证与R2候选：readout=`688d9ed9fdb14a9e8a7291f182e4bff4`，同session恢复completed，宿主退出／baseline／Stage1／PDF保持。13章仅第5章EPUB有数字5且在第一段后，13项归属均0；7个header章号来源原本就在普通Popo，MD／TeX章号均缺，不能把 `source_present_count=7` 当修复数。两attempt写入仅16／27与2／3严格配对；QC0但pending／格式fail／比较47，exam未执行，模型接受自述驳回。实物见 `default-after363-product-audit.json`、`default-after363-chapter-product-read.txt`。R1未形成目标修复，不追加目标fresh。

R2新增约束只覆盖已存在的text章号先导：重读SHA并建立归属，不因header/page_number标签排除，逐章读实际三格式；缺失插回与原契约不变。新增测试先目标FAIL，中间测试截取／词形错误日志保留，最终65项GREEN；`case363-r2-validation/summary.json` 实跑 **32文件1408项／十一链全0**，三书缓存管线／QC0、missing_real0/0/0、nav10／96／40、比较0/0/0，旧格式缺块保留。R2默认=`7815ef3c18434ce9a24c0b32f3f56cbf` 新session从原普通草稿运行中，fresh未启动，不冒称默认或类闭环。未commit/push。


363默认R2实物：默认=`7815ef3c18434ce9a24c0b32f3f56cbf`／readout=`a78818fd36b4427ea9c769216cbb56bc` completed，140工具、13来源唯一／相邻、13归属、三格式章号均在章题前，19nav／0断链，原始source_label／Stage1／baseline保持。默认先遇相邻性拒绝，再归档7个错位旧块、插回全部13个章号；不是放宽校验或单章手修。28 dry／22 apply仅14严格配对；QC0／格式pass／链接pass，质量门pending、原草稿比较47／fail，exam／TeX编译未执行。

R1→R2比较4项已逐项读原页：p21／p22证明正文中的3是误插章号；中文合成后页标签改英文合成标签，仍非原书标题；p196顶部真实封底引文在R2缺失，是真实来源缺口，正文相似段不能抵消。高清局部与文字层均证实原页为with other white men；此前称R1漏the是误读，已纠正，R2未送达该引文仍成立。证据 `default-after363-r2-loss-attribution.json` 与原图SHA。整书不接受，独立fresh=`f3e92bfa35b4465d990fb99682971ff9` 运行中；只称章号默认样例成立，不称来源／段界类或Goal闭环，未commit/push。


363 R2独立fresh=`f3e92bfa35b4465d990fb99682971ff9`／`209625776fe7423f93ed686bcf71388f` completed，37文件work／frozen／default一致、baseline／PDF／67指纹保持、零真实写入、root0／SDK清理；独立确认13章号收益。fresh仍证p196黑带引语＋竖排ELAND、7处Do-wayo断词、前页段界／重复标题等，整书不接受。宿主valid=false仅因31份源预览未随readout工作目录派生副本携带，不冒称完整宿主通过；证据携带另案开放。

### 2026-11-16 病例364｜Innocent封底真实引语／黑带（受控工具样例，fresh进行中）

- **现象与根因**：R2没有p196顶部黑带；Stage1 idx1113为空框，idx1112却把伪公式与引文合并后错锚p195，不能原样恢复。正文有相似段不抵消独立封底来源。原页和文字层均为with other white men，先前“漏the”已按高清局部纠正。
- **文字变体**：`case364-backcover-quote` 用既有popo_insert_text恢复原引文，无伪造Stage1身份／几何。初次added=10含地图标签回捞；根因是readout工作目录派生副本没有运行级book/archive账本，361缺账不动作。补齐4份账本SHA后map原表0／真图1，三格式引文各一次，修前real_loss=0、added只目标1，QC0，readout=`e51a06447f3f469e9579a62e170a5c4b`。包装修正不冒充生产代码回归。
- **完整图像变体**：为保留竖排ELAND，`case364-backcover-band` 用300dpi真实黑带裁图＋现有图片插入，bbox=[0,0,1,0.19]，SHA=`4ad7a741…1548`。主Agent读下沿与实际EPUB内图，文字和社标完整；EPUB图在封底h1后、原书名行前，MD／TeX同SHA，无重复文本，不可检索限制保留。Stage1／structure不变，13章号归属保持，map原表0；与R2比较real_loss=0、added=0，QC0，readout=`4b829283b4974e73a09956a50e4bc67c`。
- **状态**：仅隔离来源恢复样例，fresh=`843011058635467aa048f618a3f4b165` readonly运行中；不称默认／图像类／整书／Goal闭环。本轮未改生产代码，未冒称重跑363 R2的1408项链，未commit/push。


364首次fresh=`843011058635467aa048f618a3f4b165`／`e0b5a0dee43446eab679b631dbf8111a` completed，40文件／67指纹／baseline／PDF一致、零真实写入、宿主valid=true（controlled_source_only），但**否决裁图**：0.19小于原空框下沿0.203，末行与ELAND被裁；同SHA与格式绿灯不证明像素完整。主Agent接受该反证并撤回自己的下沿可读判断。

同一隔离副本重裁 `[0,0,1,0.205]`／300dpi，新SHA=`0a9e835f…0576`；popo_update不允许asset，走既有归档＋原位置插图，不绕白名单。删除最大id后复用725是既有规则，错误“旧id须消失”探针已纠正，未重复写操作。新图和EPUB实际内图均读通，三格式同新SHA、旧引用0、无重复文字，图像不可检索；Stage1／structure不变，比较real_loss=0／added=0，QC0，readout=`8431e10ea53843e5bf82f7971377d005`。修正fresh=`984a8c8b4d6f4ba9aa029a83fa5d11c2` 进行中；不称默认／类／Goal闭环，未改生产代码或冒称新跑1408项链，未commit/push。


364修正fresh=`984a8c8b4d6f4ba9aa029a83fa5d11c2`／`db5e35ad36ca4c9ba7588e9c0d3387d7` completed，91工具、43文件work／frozen／controlled一致，baseline／PDF／67指纹保持，零真实写入、root0／SDK清理，宿主valid=true。独立确认完整引语＋竖排ELAND、三格式同新SHA及正确位置，明确不可检索；旧裁图拒绝记录不回填。只关闭该受控黑带样例，整书／来源类不闭环。

365分诊：363 R2 p196整页seq93实际image_elided／omitted_pages=[1,196]，后续只读底部条码，未按空框1113／黑带区域重读，不能称模型看全页后排除。拟仅要求省略页上的待核来源区域按原bbox／完整区域重读，同页其它区域不抵消；先测试／完整链／三书，再普通默认与fresh。365尚无生产修改，1408项为当前最新已验链，未commit/push。


### 2026-11-16 病例365｜Innocent省略页图与待核空框（提示窄修，默认待验）

- **根因**：363 R2 p196整页seq93实际image_elided=true／omitted_pages=[1,196]，并非模型读全页后排除；后续只有底部条码seq100／101成功，空框1113／黑带没有重读。364受控真实黑带证明工具可承载，不能冒称默认收益。
- **修补**：`bca_runtime/workflow.txt` 仅新增省略页上的每个待核空框／来源区域须按原bbox或完整区域重读，同页其它区域不能替代，未覆盖保持待证；不改检测器／匹配／身份／架构。
- **回归**：新runner测试在旧版66项中仅目标FAIL，修后66项GREEN，RED／GREEN日志保存；`case365-validation/summary.json` 实跑 **32文件1409项／十一链全0／missing=[]**；三书管线／QC0、missing_real0/0/0、nav10／96／40、比较0/0/0，旧格式缺块保持。
- **状态**：默认attempt=`cba5d4c998b543d3abfba9d2b3b9bb9d`／`592e40c6a3d040ec82430bb9ec7cf7eb` completed：顶部补读非elided，但只有6个章号保留原source_id，另7个合成化；封底引文仍错锚p195，ELAND无图。59 dry／56 apply仅37配对，18nav／QC0不能抵消。账本证明重复插入已有source_id后才出现歧义，再删重复块／原块并合成替代；工具只查同批stage1_idx重复，不查当前source_id冲突。病例366仅拟拒绝stage1精确source_id冲突，保留先审归档再插回／唯一后缀；未实施。独立fresh=`42e5fde312e44917b2a187b1bca449bc` 运行中，整书／来源类／Goal不闭环，未commit/push。证据 `innocent/case364-default-r2-source-gap.json` 与p196图像返回记录。


365 fresh=`42e5fde312e44917b2a187b1bca449bc`／`dd5f1eee985743b09b1230713ed4bd92` completed，37文件／67指纹／baseline／PDF一致、52源预览保持、零真实写入、root0／SDK清理，宿主valid=true。独立另证371／677运行页眉入正文、封底归属／社标、重复标题等，整书不接受；不据其未点名合成章号而抹掉实物审计。

### 2026-11-16 病例366｜Stage1插回的重复source_id（TDD进行中）

365账本显示：先向已有source_id重复插回章号，再删除重复块与原块，最后合成化。`popo_insert` 只拦同批stage1_idx重复，不拦当前Popo精确source_id冲突。拟仅对非嵌套stage1插回拒绝新source_id已存在且不写盘，保留先审归档再原身份插回及显式唯一后缀；嵌套注脚／图片路径不扩大。新增冲突拒绝、删旧后合法恢复、公开后缀拒绝3项测试；误把内部后缀当公开参数的初始失败已改为现有契约负例，未新增API。守卫已实现且只在非嵌套stage1冲突时拒绝；mutate109项经旧夹具逐项修正后全绿，原断言保留。真实plain的innocent:60 dry-run／apply均拒绝且文件不变。`case366-validation/summary.json` 实跑 **32文件1412项／十一链全0／missing=[]**；三书管线／QC0、missing_real0/0/0、nav10／96／40、比较0/0/0，旧格式缺块保留。默认=`4d70c4447c054ba48595970963f8fc9e` 新session运行中，fresh未启动，不称类／Goal闭环，未commit/push。


366默认实物反证：`4d70c4447c054ba48595970963f8fc9e`／`738561a77baa44cf80384370340da1d0` completed，13章题全部改成章号＋原题，heading_attachments=0，原header章号仅7个仍在，6个page_number来源未恢复；第3章正文仍 `captured a 3 major trader`，原页证明3不属正文。模型所谓若干章号Stage1不存在被原始清单反驳。封底引文错锚p195，黑带／ELAND无图。22 dry／30 apply仅19配对，pending／格式／比较fail，18nav／QC0不抵消，整书不接受。重复source_id守卫与1412项完整链有效，但默认章号不闭环。fresh=`2a66410761514a3396e3fce2d30f9172`／`1406d265ddff47d9a3d807a1d43af60a` completed，宿主valid=true、零真实写入；独立另证7个原header章号入正文及第3章6420字长段，段界另列368。367仅拟议几何受限的章号来源只读核销，不自动新增标题／绑定，尚未实施，未commit/push。

### 2026-11-16 病例368｜Innocent／MinerU文字层 — OCR混用单引号吞并完整段（默认／fresh进行中）

- **现象**：366默认fresh实际读回第3章6420字长段，`cause.The saddest cases`、`inconvenience.Far more interesting` 无空格粘连；EPUB／MD／TeX同型。
- **根因链**：真实Popo64（p22，1207字，`innocent:92`）与65（p23，259字，`innocent:95`）均contd=-1；直接探针 `_should_merge=True`、跨页 `_rule_merge_ok=True`，不是短段或小写续行。64中的 `‘genuine antiques'.` 有弯开单引号1、弯闭0、直撇号1，`_has_unclosed_quote` 误判为断引并无条件放行，随后同页继续合并。原PDF文字层为 `antiques’.`，p22／p23原图证明目标均新缩进段。
- **修补**（`stage3_epub.py::_has_unclosed_quote`）：仅对弯开单引号承认词后、句末标点前的直撇号闭合证据；词内／所有格撇号、真正未闭合单引号、双引号、括号、显式contd与源数据不变。失败时少合并不丢字，不全局禁止句号后合并。
- **回归**：真实三段边界先RED（102项中目标1 FAIL，两个负例通过），GREEN后合并102／导出98／脚注16／前页60全绿。`innocent/case368-validation/summary.json` 实跑 **32文件1415项、十一链全0、failed=[]／missing=[]**。三书缓存管线／QC0、missing_real0/0/0、nav10／96／40、比较0/0/0，全部146项nav及章首亲读；旧英文id8与第三id482格式缺块保持。
- **受控实物**：366冻结work另复制，不改Popo／structure／Stage1／baseline／PDF，携带原账本与预览后dry→apply重渲。EPUB19个XHTML仅chapter_002变，原6420字段为1207／259／1596／171／703／1108／1376字七段，MD／TeX同步恢复空行；与366即时比较real_loss=0、QC0、18nav／0断链。三格式各保留地图table17标签文本missing1，真实图不可检索限制不掩盖。受控readout=`fc1c444d0138447caac35256fff89245`。
- **状态**：通用窄能力与受控样例已验。受控fresh=`1cdfdf4f277a4ee9abfbb5fb71817c5d`／`f3ca1ddb8b5849ab8f1101bb41f0c2c3` completed，33文件与受控冻结一致、零写入、root0／SDK清理；报告未逐项点名目标段界，以冻结一致性与实际DOM为证。默认=`5f067a6a00794bdd8caf9405cb7937b8`／`9abd9c70cd424c60b424afb50a24c8a4` completed，19nav中13章号均在章题前，原句中误插3消失，目标段三格式分离；但6个章号仍为bca_insert_text，26 dry／35 apply仅4严格配对，质量门pending、格式fail、原草稿比较45，exam／TeX编译未执行。默认fresh=`5de7758352bc4475b680ae072e48abce`／`f537b3152eb547d287b2f67deb74e1aa` completed，零写入、root0／SDK清理；独立确认13章号，目标段界由主Agent实读冻结三格式为证；仍证封底引语区缺失与371／677页眉入正文，整书不接受。首次完整链目录参数、默认解释器缺SDK元数据的启动失败均留 `innocent/case368-red.log`；不伪称首轮全绿，未commit/push。

### 2026-11-16 病例367｜Innocent — 原章号来源只读核销（能力已实现，非类闭环）

- **现象**：plain／366的source_id与几何候选不被旧覆盖门核账；366改章题、368合成先导均可能让可见数字看似送达，却没有原身份／有效归属。
- **修补**（`bca/diagnose_tools.py::_source_heading_lead_gate`）：仅原Stage1 header/page_number纯数字、同页原正级标题、来源在上方且横向相交给候选；核精确 `书stem:索引`、原文／原标签／位置与当前SHA／封存页图有效的既有heading_attachments。报 `source_heading_lead_unaccounted/pending_evidence`，不自动插图、改题或绑定；缺源、身份失配、目标／归属无效分别保留。摘要最多32项。
- **回归**：旧版6个明确FAIL，见 `innocent/case367-red.log`；宿主tuple、测试目录前缀与超大数值／坏内容失效保护失败均留 `case367-implementation-notes.json`。最终7专项、诊断242、runtime66、contract35通过；`case367-validation-final/summary.json` 实跑 **32文件1422项／十一链全0／missing=[]**。三书管线／QC0、missing_real0/0/0、nav10／96／40、比较0/0/0，三格式内容与368逐项一致，EPUB仅toc.ncx／content.opf元数据变，旧格式缺块保留。
- **真实只读区分**：plain／366各13（6缺源＋7缺归属），365为7，363 R2／364修正版0，368为6个原page_number未以原身份恢复。全部被检work逐文件不变，见 `case367-real-coverage.json`。
- **状态**：只读通用能力成立；实现晚于368模型会话启动，不冒称当时已加载，默认来源类、整书和Goal不闭环，未commit/push。

### 2026-11-16 病例369｜默认BCA的原page_number章号执行缺口（验证进行中）

- **根因**：默认368对6个章号用popo_insert_text合成，并声称原Stage1不存在。实际原page_number idx21／261／358／548／813／937均在；178工具事件中只有1次stage1 list且只读187–196页，无目标章首页读取，也没有popo_diff_stage1。363 R2已证明公开stage1插回能承载page_number原块。
- **修补**（`bca_runtime/workflow.txt`）：消费367 `source_heading_lead_coverage.total`，逐项按stage1_idx/page实际读取原块并核原页；只有证实为章号才处理。用既有stage1插回原source_id／原文／bbox／source_label，已有合成替代先审归档再插回；禁止popo_insert_text、章题合并与重复插入，缺归属重读新SHA再写heading_attachments，核实际三格式位置。无候选不动作，不新增识别器／写权限。
- **回归**：新runner测试先缺键ERROR，改显式断言后取得FAIL，分别留 `case369-red.log` 与 `case369-red-assertion.log`；修后专项及runtime67项全绿。`case369-validation/summary.json` 实跑 **32文件1423项／十一链全0／missing=[]**；三书管线／QC0、missing_real0/0/0、nav10／96／40、比较0/0/0，旧格式缺块保持。
- **默认与fresh**：默认=`1beca3b4e9ad4bfcb83308b669b29cc8`／readout=`3788f18b80454eab8f3b746c97425923` completed。13个原章号来源唯一、原文／原角色一致、13归属有效且pending空；诊断13→0。三格式章号均在章题前，目标段界保持；19nav及章首已读。371／677两页眉也由本回合移除，不归功370晚启动的检测。QC0／链接pass，质量门pending、格式fail、原草稿比较46，exam／TeX编译未执行；20 dry／17 apply严格配对0。独立fresh=`8d965a855f9342cfa1206621d4468630`／readout=`c5ed2fcb45144792a0b789520dcce8f1` completed，独立确认13章号／归属与正文存在，仍证封底图形、重复标题、中文标签及tree旧化，整书不接受。37冻结文件与当前work一致、零写入、root0／SDK清理，baseline／PDF不变，67指纹／367／370均同当前；宿主匹配进程为空。整书、来源类和Goal不闭环，未commit/push。


### 2026-11-16 病例370｜Innocent — 正文重复书名的页眉漏报（1424项与真实候选已验）

- **现象／根因**：368默认fresh实际三格式证实371（p110）／677（p192）的 `The Innocent Anthropologist` 是页顶运行页眉，却进入正文；当前running_head仅6个其它候选。真实数据只剩两个text命中，同名合法书名页是title而被排除，达不到原三页分组门槛；不是title_level字段直接造成漏报。页图已直接亲读。
- **修补**（`bca/scan_tools.py::_repeated_top_texts`）：普通组仍至少三页；只在 `_contd_body_scope` 有效正文范围内、两个不同页的非title短串与元数据书名／主书名精确同形时给medium待核候选。合法title不计入，不改文件、不自动删块。初版未传 `_contd_render_helpers().body_range` 导致0命中，已用现有helper修正，不另造范围。
- **回归**：新3项中目标先FAIL、两负例通过，`case370-red.log`；修后扫描70／扩展75／连续性97通过。真实368报出一组 `[371,677]`、pages `[110,192]`、occurrences2、book_title_match=true，work文件SHA不变；其它三书无该新类型误报且文件不变，见 `case370-real-coverage.json` 与 `case370-fixed-books-negative.json`。
- **默认执行**：workflow仅对 `book_title_match=true`＋`repeated_header_text` 要求逐块核原页与角色，不得按重复次数自动删除；证实是运行页眉而非独立章题／正文才用既有popo_remove移出当前Popo，保留归档与Stage1／PDF，独立dry→apply并读实际三格式。新增runtime测试先FAIL（`case370-workflow-red.log`），修后68项通过。
- **状态**：`case370-validation/summary.json` 实跑 **32文件1424项／十一链全0／missing=[]**，扫描70不在包装器内，另跑不虚加；三书管线／QC0、missing_real0/0/0、nav10／96／40、比较0/0/0，旧格式缺块保持。369回合启动早于370，不能冒称已加载；默认效果另验。整书、来源／段界类与Goal不闭环，未commit/push。


### 2026-11-16 病例371｜围城／MinerU云端vlm — 新书首轮默认BCA（fresh进行中）

- **输入**：原库PDF复制到 `_regress/holdout-next/weicheng/input/weicheng.pdf`，SHA=`64a7e119…18b`，368页；普通管线295秒，三格式生成。Unlimited AK／SK未配置，使用已实测MinerU云端vlm，不冒称MinerU4。此书此前未参与本轮结构调参，不注入目标页答案。
- **普通草稿**：QC0、7nav／0断链，质量门97项（49未绑marker、13注页、26 unsupported、9段界），p8印刷目次被keep=false排除；不能把连续小说误认为缺九章。原页p8／p344／p345／p368已读，附录层级、真实封底附属物明确。
- **默认实际结果**：attempt=`507f6b0a5c664b15a595d9cb3157d0f7`／readout=`abd6d432b1fb4f87bf0770b2171d60a3` completed。恢复九章章首、附录层级、出版社行／登记号及p8目次；16nav、三格式consistent=true、链接pass、原草稿real_loss=0。49绑定对应49引用／目标、无悬空，注720同块重复①未引用但不删；97待核降26，保留20条contd、5段界、版权页段界、附录导航、结构旧化、图像未全检及TeX未编译。baseline／Stage1／PDF保持，写入审计17 dry／30 apply仅16严格配对，14次apply缺同参数dry；模型自述不替代 `default-product-audit.json` 的实物读回。
- **源字反证**：p8原图为“杨绛”，当前产物为“杨烽”；这是OCR源字差异，非本轮新引入。未改Stage1或伪造全局词形；源字策略／默认检测仍需补证。`real_loss=0`不能覆盖该项。
- **状态**：新独立readonly `weicheng/review` 运行中，需验证默认改善与剩余注文／段界／源字问题，不称该书或缺陷类闭环，未commit/push。


371 fresh收尾补充：独立新session `ba1e6d78218e4634912104c1c63dadae`／readout=`3e625084ca6a46aa88303fed05366e93` completed，96工具／20内联图，root0／SDK清理且匹配宿主进程为空。20个工作文件、20个冻结文件、17个baseline、43份运行归档、原PDF与67个代码指纹均一致。31份原预览不变，复核另生成23份只读预览；一次pdf_crop_image被 `write_denied` 拒绝，不能冒称从未尝试写入，但书籍、baseline、PDF和归档没有实际写入。主机证据 `weicheng/review/host-audit.json`。

主Agent按真实ZIP成员名读回EPUB，并核MD／TeX：p116“谢谢你，这钱我可不能领”等独立对白仍被并入邻段；p8“杨 烽”与原图“杨 绛”不符，EPUB目次还把多行压成一段；章一虽文字正确，却为 `bca_insert_text`、bbox=null，p9 diff明确列为popo_only；附录有合成标题与源标题重复；注720“① 交配。”文字尚在，但同块第二个①未生成独立marker slot，49条既有binding不覆盖它。fresh所报20条contd只有p116同页样例由主Agent直接读图确认，其余保持逐页待核，不批量清理。QC0、三格式consistent=true、链接pass及原草稿real_loss=0均不抵消这些反证；质量门仍26项pending，exam与TeX编译未执行，整书不接受。实物 `weicheng/host-product-read.json`。本轮没有生产代码／工作流修改，不冒称重跑370的1424项链或把样例称为类收敛，未commit/push。

### 2026-11-16 病例372｜苏联兴亡史纲／MinerU云端vlm — 长目录跨界与上游OCR说明污染（默认压力验证进行中）

- **输入与普通草稿**：872页／855个PDF书签，暂存SHA=`b051cd11…d616`；固定普通管线完成，5464个Popo块、237条toc_entries、98nav。QC1；EPUB／MD各缺1块＋2标题，TeX缺42块＋2标题，链接有效。质量门1588项，含1362未绑marker、81注页无marker、115 unsupported、9 blocked、21段界，不能批量猜绑或清零。证据 `soviet/plain-product-audit.json`。
- **目录分诊**：主Agent直接亲读p11／19／20／21／22原页，印刷目录从p11连续至p22；p20有第三编及第十五／十六章，p21有第十七章，p22有第十八章与大事记。普通structure却只标p11–19且keep=false，toc末项停在第十四章p603，正文索引129／132／135还含后四章目录行。后四章正文／nav均在，缺的是印刷目录范围／条目而非四章正文。只恢复p11–19不称修复。
- **独立上游反证**：p346／348的Stage1（page_idx345／347）各有完整英文 `The Ground Truth image displays…` 自检说明，Popo2140／2143继承并进入三格式；这是上游OCR内容污染，不是BCA丢块或QC缺块能证明的问题。证据 `soviet/plain-source-contamination.json`、`soviet/contamination-source-pages.json`；p346／348原页已亲读，均无可读正文、只有轻微扫描杂点。未删块、未全局过滤或改源字，通用处置边界另评。
- **默认状态**：`soviet/default` 从固定普通草稿启动，attempt=`8d31069c4f9546eaaff6923418222011`，whole-book／write，不注入目标页答案或强制清零1588项。启动审计baseline65文件与原草稿一致、PDF匹配、67指纹无差异，工具预检完成；运行时Popo／structure已有合法变化，不伪装为启动前快照。待readout、实际三格式、跨界目录全范围、来源污染与独立fresh逐项核验。整书、目录／注文／来源类和Goal均不闭环，未commit/push。


372默认／fresh收尾：默认attempt=`8d31069c4f9546eaaff6923418222011`／readout=`b61ed70290334e5a8559705b7e1c806d` completed。模型归档移除运行书眉、修正三编层级，并以真实裁图保留p835 OCR控制符页。主Agent读全部100项nav、后四章真实原页与三格式章首：三编十八章均在，原Stage1 idx5105／5489／6057／6401对应真实Popo 3821／4119／4571／4820；初次把这些原索引误作Popo ID的探针已保留并纠正，未据此误报丢章。p835实际EPUB／MD／TeX图像同SHA=`6d52c591…4742b9`，正文裁图亲读完整、未误收脚注区，图片文字不可检索限制保留。

**目录并未全修好**：front.toc仅11–20／keep=true，toc_entries仍237项、止于第十四章；p21–22目录续页文字没有丢失，却在EPUB／MD落入以书名命名的 `chapter_000`，切断目录，TeX目录路径则包含尾部。故应记为目录范围＋toc条目＋成品归属不一致，不是“p21–22内容消失”或“后四章正文缺失”。

**来源／角色仍未闭合**：默认QC1、质量门1573项、格式fail、原草稿比较39项／fail，15 dry／21 apply仅8严格配对。p346／348两处英文OCR自评文本仍在EPUB chapter_008／part_009及MD／TeX；p2封底 `stage1_only` 明确含“扫一扫／获得更多新书信息”、ISBN行和一段QR说明，真实QR／条码区域与独立来源行未送达，别页CIP同ISBN不抵消。fresh另证正文列表误标page_footnote、附录／后页层级与p776“一 一系列”漏序号；主Agent已读p2／p131／p275／p776原页及真实Popo／EPUB落点。contd115与39项比较差异不全归因，exam／TeX编译未执行，整书不接受。

独立fresh=`3816128df9754ffcae8a7275bb0f8c13`／readout=`efe31940654242149dff04032b0040ef` completed，127工具／22内联图，76个work／冻结文件与默认一致，baseline65／Stage1／PDF不变，184份归档保持，19份源预览不变、fresh另增29份只读预览；零实际书籍写入，root0／SDK清理、匹配进程为空。67个启动指纹与默认一致；当前仅 `bca/scan_tools.py` 因后启动的373而变化，不伪称同当前版本。证据 `soviet/default/{default-host-audit.json,default-product-read.json,p835-artifact-audit.json}`、`soviet/review/{host-audit.json,host-source-target-read.json}`。未commit/push。

### 2026-11-16 病例373｜跨书MinerU缓存 — OCR自评说明未进入伪文字检测（只读窄修已验）

- **根因与真实正例**：苏联p346／348原页无可读正文，却有完整英文 `The Ground Truth image displays…The provided OCR content…Hence, the OCR result is inconsistent with the Ground Truth.`；Stage1／Popo2140／2143与三格式继承。旧pseudo_text只有 `ocr_failure_notice` 整段精确白名单及循环／乱码等信号，对该形态0候选。相同文本在kundera／thermo独立源缓存各2处，chengshi原缓存另3处；其它书的原页未因此冒称已核。
- **窄修**：`bca/scan_tools.py::_pseudo_text_impl` 新增 `ocr_assessment_text`，仅在 `The Ground Truth image displays`、`The provided OCR content`、`the OCR result is inconsistent with the Ground Truth` 三个强短语共同出现时给high只读候选；`_pseudo_confidence/_pseudo_detail` 同步说明。候选带page/block_id与matched_markers，进入既有 `_pseudo_gate` 的pending_evidence；不自动删块、改字、改型或Stage1，普通页图复核与popo_remove归档契约不变。
- **RED→GREEN**：`tests/test_bca_pseudo_text.py` 新增真实593字形态与659字变体、正常英文、部分短语／缺首标记负例及文件SHA只读断言。旧版40项中仅目标1 FAIL（0!=2），见 `soviet/case373-red.log`；修后40项OK。扫描70、诊断242、扫描扩展75、续写链97均另跑通过。`case373-validation/summary.json` 实跑 **32文件1424项／十一链全0／failed=[]／missing=[]**；该包装器不含上述pseudo／scan套件，不把它们虚加到1424。
- **真实覆盖**：苏联、昆德拉、材料热力学的当前Popo各检出2个high候选，围城与Innocent普通草稿均0，所有被检work不变；`case373-real-coverage.json`。苏联默认冻结诊断由原1573增到1575，恰新增2140／2143两个pending，不自动清除；`case373-default-gate.json`。chengshi所选路径没有有效Popo根，不把unavailable写成无命中；原始缓存命中仍单列。Innocent负例的首次内联哈希比较是恒等式，已注明并改用真实扫描前后SHA复验。
- **状态**：通用只读检测、正反例与门禁送达成立；没有改默认write语义，也未让373晚于苏联默认／fresh启动而冒称已加载。默认BCA是否会依页图实际处置、其它OCR说明形态、QR原区域保留及目录跨界归属仍开放，不称伪文字类、整书或Goal闭环，未commit/push。


### 2026-11-16 病例374｜苏联兴亡史纲 — 长目录采样、严格分段与全书层级（局部验证完成，整书不闭环）

- **根因链**：原书印刷目录为p11–22。旧轻量采样在p11后固定扩8页，只到19；原日志为19+5页／14466字符，完成237条，无紧凑失败，不能把漏尾猜成token截断。`_LEADER_LINE_RE` 不接受括号页码，`_fix_front_matter_toc` 又只消费标题密度而没有消费已识别的 `toc_pages`。另，规则兜底条目尾正则不接括号页码，LLM空手时只留25条无页码结构词；该支不冒称已修。
- **窄修**：`stage2_common.py` 的目录点线支持成对半／全角括号，裸数字和既有三行／跨度>5判据保持；`_fix_front_matter_toc` 改消费本地目录集合＋标题密度；轻量采样在原8页基础上沿连续点线目录页扩至真实尾部。只有已识别的连续目录页可在紧凑整组失败后按四页分段严格解析；普通前部页面不进入分段，任一段失败不保留部分结果。合并后 `_stabilize_chunked_toc_levels` 复用现有 `_GLOBAL_LEVEL_PROMPT` 做全书层级校准，缺ID／重复ID／非法层级／异常均不采用，文字、页码、顺序不改。无新增自动注文配对或新架构。
- **TDD**：真实“……（页码）”与窄跨度／未闭括号负例、finish_structure扩界、完整采样、分段失败、全局层级缺ID均有反例。初版采样合成页因每页跨度仅3被既有阈值正确拒绝，已修夹具而非降阈值；另一组“故障响应”初为合法JSON，改为真实漏外层引号后才有有效RED。分段／来源范围／全书层级依次取得80/81 RED后最终81/81 GREEN，日志保留 `soviet/case374-{red,sampling-red,regex-partial,range-partial,green,chunk-red,chunk-green-final,levels-red,source-scope-red,levels-green}.log` 等中间证据。`case374-final-validation/summary.json` 实跑 **32文件1428项／十一强制链全0／failed=[]／missing=[]**。
- **真实失败与纠正**：R1扩到22后首次 `finish_reason=length`，紧凑数组又漏外层ASCII引号；LLM为0时旧规则只交付25条，QC红。R2分段320条虽全解析成功，但235个公共条目有191个层级漂移，第四章实际被错锚为level1，不能称修复。加入全书定级后，另一次捕获把非目录p5–8误送模型并多出43条，仍拒绝。最终只读连续p11–22，三段100＋110＋111=321条，合并321、全局定级321个完整ID；与原目录234个公共项层级差0、无同文同页重复，第三编／15–18章／大事记层级正确，源SHA不变。证据 `case374-{llm-capture,chunked-capture,global-level-capture,source-scoped-capture}/manifest.json` 与比较JSON。
- **实际产物与读错纠正**：R3普通管线完成，当前源结构321条、目录11–22，第四章恢复level2、第六节level3，Stage1不变。日志明确 `soviet/→soviet (1)/` 撞名避让；初次读取同名暂存EPUB导致p20残留假象，已标旧审计stale并以实际交付品重读，不能记作真实新增缺陷。实际97nav仍有书名 `chapter_000`，但内容已变成“第一编”而非p20目录；第一编仍未独立入nav，整书不接受。
- **剩余来源／格式反证**：实际与原草稿比较 `content_preserved=false`、real_loss6，逐项初分为4项目录keep=false排除、1个合成标签变化、p2定价未送达。p2被模型并入封面1–2／keep=false，真实封底QR／条码／ISBN／“扫一扫”仍未保留；格式EPUB／MD／TeX缺块1／1／42，不能因QC黄或目录条目增加宣称无损失。实际目录默认仍keep=false，不冒称默认BCA已恢复。证据 `case374-delivery-audit-r2/summary.json`、`case374-r3-loss-attribution.json`。
- **三书实际回归**：固定另外三书均在新暂存运行，输入PDF／Stage1不变，实际交付品比较real_loss均0、链接均有效，missing_real=0/0/0，QC退出0/0/1。callme nav10不变；朱书96→108（6移除／18新增），china-model40→42（2新增），已读实际nav与章首，不能把结构波动称为已证稳定或整书通过。早期包装器缺call_tool导入与模块根失败均保留，后以显式仓库根完成；初次同名缓存读已由实际交付审计取代。证据 `case374-fixed-pipeline-r2/summary.json`、`case374-delivery-audit-r2/nav-comparison.json`。
- **状态**：仅目录识别／采样／严格分段与全书层级的通用局部能力成立，目录类、来源完整性、整书和Goal不闭环。`default-after374` 已从固定R3实际交付候选启动，baseline为原普通草稿、PDF保持，未注入目标答案；固定候选诊断另证p2的source_block／imprint覆盖均0，toc11–22待核1项，门不能代替原页复核（`default-after374-source-gate.json`）；默认readout／三格式与独立fresh待验，未commit/push。


374默认实物补充：默认=`5ba41ec987f74ac5b5bfbe057ed824f1`／readout=`8a60f8d027bb4c0fbbdd6e2825b12938` completed。实际98nav含目录、第一编和三编十八章；front_04目录17块含第三编、15–18章、大事记与阿拉木图条目，不再把p21–22当正文。p835图像EPUB／资产／MD／TeX同SHA=`f8c9f66d…fc`，前段文字已在p834源块中，裁图未吞掉。baseline／Stage1／PDF与固定R3候选保持，67指纹一致。可是p2定价／扫一扫等仍未送达，两个OCR自评污染仍在EPUB；质量门1601项（含373的两个pseudo pending）、格式fail、原草稿比较39／fail，15 dry／18 apply仅3严格配对，模型“全部先dry”自述不采纳。readout不执行exam，TeX未编译，整书不接受。fresh=`54dbeed0971d46ec84f775051fe58a0b`／readout=`9f570eea87c44911a45a7fcd8d2a6679` 已完成，独立不接受整书。主机73个origin／work／frozen／default文件SHA一致，baseline65／MinerU原始缓存21／PDF保持，携带archive132／预览18不变，fresh另增28预览；零写工具调用、root0／SDK清理、匹配进程为空。启动67指纹同默认，当前仅375workflow不同；stage1_engine的parse／cache来源元数据单列。主Agent读p102／p275原图和实际三格式：正文编号段确被加※、p275注①②先于正文，MD／TeX同型；CIP及俄文人名的`.`→`。`确为加工损伤，TeX42不能统称误报；p29→30／p37新段被错误合并，p2独有附属物仍未送达。证据 `review-after374/{host-audit.json,targeted-artifact-read.json}` 和 `default-after374/{default-host-audit.json,default-product-read.json}`、`default-after374-p835-artifact-audit.json`。

### 2026-11-16 病例375｜默认BCA未实际调用pseudo_text（工作流窄修，默认验证进行中）

- **根因**：373已在真实苏联成品报出2140／2143两个high候选并进入pending，但374默认事件的多次readability_scan分别只选running_head／heading_coverage／cover_guard／note_block、running_head、latex_glyph、paragraph_continuation／quote_pair等，没有pseudo_text。早期诊断原文约1.5MB，适配器截断quality_gate；不能将候选在源码／readout存在误写成模型已收到。两个目标没有原页读取或写操作。证据 `default-after374-pseudo-execution.json`。
- **窄修**：`bca_runtime/workflow.txt` 的自验段现明确至少单独执行一次 `readability_scan(checks=["pseudo_text"])`，不得只选其它checks使候选缺席；命中后按page/block_id核文字层和实际页图，原有保留、更正、归档与门禁语义不变。不新增检测器、自动删除或新注文配对。
- **TDD**：`tests/test_bca_runtime.py::test_default_workflow_requires_explicit_pseudo_text_scan` 仅截取“自验实际执行”到“复查source…”段，防止旧文其它位置提到pseudo即误通过。旧版69项中该测试5个关键断言FAIL；修后69项OK，见 `case375-workflow-{red,green}.log`。完整链另收，不把专项GREEN冒充全链。
- **状态**：375默认=`fd1f49670df34429bf6f8866fcbba006`／readout=`5df20060d69742af8aedd184c6ee5e25` completed。seq30组合扫描与seq438单独pseudo_text均实际发生；p346／348各1内联页图且主Agent亲读空白，2140／2143先dry再归档，三格式目标短语0，原始OCR缓存不变。这是该默认样例的真实改善，不提升为整类闭环。p102／p275正文／注文错位、两处已证contd误并、标点加工损伤与p2附属物仍开放；模型以“文本已存在”撤销p835恢复图的理由与原页上部句子冲突，未采纳。默认14 dry／18 apply仅8严格配对；质量门1597、格式fail、比较42／fail，exam／TeX未执行，整书不接受。`default-after375-{host-audit,product-read}.json` 核76个交付／冻结文件一致，baseline65／原始缓存／PDF／67指纹保持，root0／SDK清理、匹配宿主为空。独立fresh已携带95份archive／13份预览启动，待收。未commit/push。


### 2026-11-16 病例376｜苏联兴亡史纲 — 正文列举误入注区（窄修与真书验证进行中）

- **现象**：p102–103的（1）–（4）正文、多媒体p275的（1）（2）与①②③④混合段、以及p825–826的叶利钦四项列举被转成page_footnote；实际EPUB新增※并移出正文流，p275注①②先于其所属正文，MD／TeX同型。主Agent读原页、Stage1原块、实际三格式，不是只采信fresh报告。
- **根因链**：原始Stage1均为text，Popo保留 `source_label=text`，错型来自 `stage2_common.py::_classify_text_note_runs`，不是375模型改写。规则允许跳过候选后的普通短正文直到下一标题；历史250块内上标号又满足引用守卫。函数虽声明“同一编号族”，实现却允许括号数字与圈号混跑；已有注文重新从①开始也被当乱序跳过。真实调用轨迹 `case376-role-trace.json` 与 `case376-remaining-positive-trace.json` 保留了这些分支。
- **窄修**：`_classify_text_note_runs` 在候选后只越过来源明确的header/footer/page_number/aside_text，普通正文无论长短都停止注区；新增 `_note_marker_family` 落实括号／点号／方括号／圈号的同族限制，已有page_footnote重新起号时终止当前组。不自动绑定、不清质量门、不删原块、不改注文配对语义。
- **TDD**：新增p102／p275同型与“已有注文①重起”反例，先分别取得RED（43项1失败→2失败；44项目标4!=0）；修后44项GREEN。第一次p102夹具缺第二项历史引用而没有复现，补足后才有有效RED。新守卫使旧页眉夹具暴露缺source_label，补成真实header语义；误索引与把title算入text的断言也据实际块修正，未删除失败测试。证据 `case376-{red-initial,red,green,family-red,green-final}.log`。
- **验证状态**：`case376-validation-final/summary.json` 实跑 **33文件1473项、十一链全0、failed=[]／missing=[]**。中间链的红灯包含当时新反例及包装器仅设输出编码、未启用PYTHONUTF8造成GBK夹具读取失败；修验证环境后重跑，未改生产代码规避。内存重放83个净角色差异含目标正文回text，原真实page_footnote保持；不把0个新text晋升冒称为所有注文召回已证。真实四书管线exit0、输入与Stage1保持；`case376-delivery-audit/` 核41／15／19／5个实际交付文件SHA。苏联97nav、链接pass，83个源text的原page_footnote恢复text，p102／p275／p825–826不再加※且正文原序／文字已读，真实注文保留。比较14项逐项归因，p2与目录排除等旧缺口不隐藏；格式缺块1／1／42、missing_real1保留，其它三书比较0／QC0/0/1。早期同名旧EPUB探针已标stale，不进入结论。默认=`15f87390e4a048e8941a0f4ddeb1a607` 从同一固定R3候选启动；先一次包装器在模型前因缺input失败，保留后正常新session。整书、注文身份类与Goal不闭环，未commit/push。

375 fresh=`fb52a10f54194a4396cbe30fb0eeb90e` 首次宿主completed但answer为空，末步只有推理而无最终报告；原始事件与readout=`262ee5fd665940bd892ad2f3a28caf67`保留，不把工具调用历史冒充完成的独立复核。同一独立readonly恢复attempt=`8e1c2dab07864d48bda95c3a9e6c458c`／readout=`0569bdd420234054a8e668661bbae417` 已形成正式报告；主机76个work／frozen／default一致，baseline65／原始缓存21／PDF不变，archive95与13源预览保持、新增30预览，两attempt零写调用、root0／SDK清理、匹配宿主为空。初始67指纹同默认，恢复时仅后启动的376stage2_common变化，不冒称同代码。独立确认伪文字清除、三编十八章与目录送达；p2附属物、标点、后页重复标题、TeX／注文／段界仍开放。报告将p29→30原页缩进新段误称合法续写，且把p163正文列举误称注文，主Agent读图后不采纳；未点名不销账。证据 `review-after375/host-audit.json`。整书、伪文字类与Goal不闭环，未commit/push。


376独立fresh=`c106305598fb456d92fc5623db923d29`／readout=`f94d247356af4758a4590a37659db5fa` completed。67个work／frozen／default文件一致，baseline65／原始缓存21／PDF不变，archive92与14源预览保持，另增17预览；零成功写入、root0／SDK清理、匹配宿主为空。独立报告确认p102–103正文编号块误标／断句及p2等缺口；p275①②的身份建议未亲读不采纳。该回合启动时仅377stage3与默认不同，后启动378scan／workflow差异单列。旧候选与新规则的默认处置不能混为一谈，整书和Goal不闭环。

### 2026-11-16 病例377｜苏联兴亡史纲 — 非ASCII缩写／罗马数字句点（受控与fresh已验，整书不接受）

- **根因**：`stage3_epub.py::_convert_punctuation` 的拉丁保护只认ASCII，希腊／西里尔字母与Unicode罗马数字被转成中文句号，ASCII罗马数字后接圈码也误伤。实际CIP `Ⅱ.`／`Ⅲ.`／`IV.` 和注文 `Φ.`／`Э.`／`М.` 均读回确认，不是源字更正。
- **修补**：只保护希腊／西里尔字母、Unicode罗马数字及ASCII罗马数字词；不把中文等其它非ASCII字符一概排除。中文句末、英文缩写、URL、数学区与点线目录原语义保持。
- **TDD与完整链**：新增2反例先14项中2FAIL后14项GREEN，export98、footnote16、merge102及格式检查另过；`case377-validation/summary.json` 实跑 **33文件1475项／十一链全0／failed=[]／missing=[]**。不把这组窄修外推为所有标点已收敛。
- **受控实物**：`case377-controlled` 从375最终冻结副本prepare并显式外层一次dry→apply重渲，非模型自主；readout=`d2ad588552e541e898ca0020239c4963`。原Popo／structure／Stage1／baseline保持，49个实际资产SHA不变；98nav／0断链，EPUB／MD缺块0，CIP与注1027三格式原句点读回。与375即时比较real_loss=0；TeX42比对差异仍存在，实际原文目标已读到，不能把42统称缺字或误报。原baseline比较42、exam／TeX编译未执行，整书不接受。
- **独立fresh**：`fc62a01402bb447d839796a61e61f7b0`／readout=`9fb66bfa2d1744adaad6c36c699a3aee` completed。76个work／frozen／受控文件一致，baseline65／原始缓存21／PDF、143archive／43源预览保持，新增21预览；零成功写入、root0／SDK清理、匹配宿主为空。初始67指纹相对375仅376／377两项变化，当前另含后启动378scan／workflow，不冒称同版。fresh仍证旧候选角色／段界、p2来源等，且把p163正文列举称注文，主Agent读图后不采纳；标点目标样例成立不抵销，整书／来源／段界／Goal不闭环。证据 `case377-{controlled-result,image-assets}.json` 与fresh `host-audit.json`。未commit/push。

### 2026-11-16 病例378｜苏联兴亡史纲 — 旧候选的原始正文／注文角色候选（默认与fresh已验，整书不接受）

- **根因**：376规则改变后，旧固定候选中的错误角色不会自动重算；默认p102／p275／p825–826仍有※与错序。真实dry-run显示1747／645可用既有popo_update恢复text，真实注5128拒绝，故不新增写能力或放宽编号注文保护。缺口是旧note_block把全page_footnote组仅作info，默认67组合scan又没有note_block，候选未送达。
- **修补**：`bca/scan_tools.py::_source_text_note_role_candidates` 在既有note_block内新增 `source_text_note_role_review`，只纳入正文范围内、当前page_footnote且source_label=text的编号块；原始Stage1索引／source_id书stem、同页、文字、同bbox全部相符才报medium待核，原始page_footnote、身份不符、缺Stage1不动作。不增加工具数、不自动配对或改型。workflow只要求自验单独执行note_block，逐块核原始身份和真实页图，证实正文后才走既有popo_update并保留source_label/source_id/bbox／原文、独立dry→apply和三格式读回。
- **TDD**：扫描73项由目标0候选RED到GREEN，运行时70项目标6断言RED到GREEN；`case378-validation/summary.json` 实跑 **33文件1476项／十一链全0／failed=[]／missing=[]**，73项扫描是另跑，不虚加。临时目录警告以显式cleanup修正；中途note文案同步与夹具修正保留。
- **真实覆盖**：plain、默认376与受控375均检出83个待核候选，所有已证目标块在，原始真注5128不报；376新规则纠正后的普通缓存0候选；全部被检文件SHA不变。83不是逐块人工确认数，不称整类已修。证据 `case378-real-coverage.json`、`case378-existing-role-write-probes.json`。
- **状态**：默认=`5b61d5a031264991bf2312504fa66ccd` 从同一固定R3旧候选启动，baseline／PDF／raw／67指纹不变，prompt已实际含新note_block及身份／页图约束，无目标答案。默认／readout=`5b61d5a031264991bf2312504fa66ccd`／`64aa24f9985c4a56b22d8047388e3cd8` completed。note_block seq395送达83候选，cap20只显示20；只恢复645／1275，余81仍pending。645=text／contd648，EPUB／MD／TeX实际读回“号召人民相信…”且无新增※，p275／p825–826仍错；没有p102／p200原页render_page，不把“按原页”自述当视觉证据。73文件work／frozen一致，baseline／raw／PDF／固定候选保持，root0／SDK清理、宿主匹配为空；18 dry／15 apply仅5严格配对，质量门1599、格式fail、比较43／fail，exam／TeX未执行。fresh=`ecb2d78ed90444a0841787ba43511e11`／readout=`7fb81c0a6256431dbd0df526f1ecc770` completed；73个work／frozen／default文件一致，baseline65／raw21／PDF、archive92／源预览12保持，新增23只读预览，零成功写入、root0／SDK清理、匹配宿主为空。独立报告仍证81个角色候选、132条unsupported contd及6条blocked，p2来源、页眉／标题层级与p835重复裁图未闭合。`case378-delivery-audit/summary.json` 核四书41／15／19／5实际交付文件，real_loss=14／0／0／0，nav=97／10／105／41，链接有效；苏联缺块1／1／42、missing_real=1，china QC1。旧中间目录 `case378-pipeline/summary.json` 已标superseded；局部改善不称类收敛、整书或Goal闭环，未commit/push。


### 2026-11-16 病例379｜苏联兴亡史纲 — 封面尾页被排除后的来源盲区（受控、默认与两份fresh已验，整书不接受）

- **现象与根因**：真实LLM响应先把cover限定p1，随后改为p1–2 keep=false，p2的QR／扫一扫、独立ISBN／条码未送达三格式。原Stage1 idx8／9／10俱在，Popo只有文库名称与定价5／6／7；`_complete_matter_coverage` 只补未分配页，现有来源门又只看保留页，故0候选不等于无缺口。p1真实cover.jpg不能抵消p2。
- **只读修补**：`bca/diagnose_tools.py::_source_cover_exclusion_coverage` 和 `source_cover_exclusion_coverage` 仅报告最早前页封面之后、keep=false封面尾页中精确原source_id未归账的非空text/footer。重复首页文字、空白、单页封面、kept／非cover、非法范围及缺Stage1不动作；最多32项，不进原质量门issues，不自动改keep／拆页／删块／插图。workflow要求按stage1_idx/page核原始身份与真实页图，完整区域裁图须读回，实际三格式逐项核销，QR／条码OCR自评不等于无图。
- **TDD／完整链**：4组正反例先取得6个有效RED（继承子类重复执行），修后诊断250项、运行时71项GREEN；`case379-validation/summary.json` 实跑 **33文件1485项／十一链全0／failed=[]／missing=[]**。测试夹具的前缀与错误身份数量、缺Stage1的0候选＋原gate fail及旧复查切片修正均保留，不删失败。
- **真实覆盖**：默认378和最新普通管线均恰好报idx8／9／10；plain／其余三书0，文件SHA不变。改名 `work` 副本prefix歧义不放宽匹配，真实 `soviet`目录另核。证据 `case379-real-coverage.json`。
- **受控实物**：从378最终冻结副本prepare，baseline仍为plain。p1保持cover keep=false，p2单列supplement keep=true；400dpi完整裁图SHA=`e3c7aa14…fd2f34` 已读回，QR／扫一扫／ISBN／条码齐全且不包含下方定价。既有image插入在块7前新增5469，其他既有块零改动／删除，除front_matter外结构不变。EPUB front_01、MD、TeX均读到文库中英文→图→定价，三格式实际图SHA一致且已亲读；99nav／0断链，相对378 real_loss=0，EPUB／MD缺块0，TeX42旧差异保持。图中文字不另作可检索正文，OCR自评不渲染。证据 `case379-controlled/{crop-result,controlled-result}.json`、`case379-controlled-format-read.json`。控制器Path序列化错误未触发重写／重渲，nav前缀和行limit误用均单独保留修正证据。
- **状态**：完整链及受控样例成立，不提升为封面分类／来源完整性类闭环。默认379=`f7ef707d83244deabfa9afd7a8e26186` 从同一固定R3普通候选运行；受控fresh=`2543b01f2bea4126b0a0e58e20677dfe` readonly运行。两者67文件指纹与当前一致且实际prompt含新约束。最终默认readout=`51dab19ec1a647f690e7c6d2976e7f18` completed；p2QR／ISBN／条码已送达，目录321项与645／1275两处角色恢复已读，但裁图也重复已有定价，不能称样例完全通过。73文件work／frozen一致，baseline／raw／PDF不变，root0／SDK清理；16 dry／15 apply仅9严格配对。默认fresh=`9479c21ae28c4128808a484e20a077c5`／readout=`b8024b9578a74eedb78306e2de4106e4` completed，73文件与默认一致、88归档／15预览保持、零成功写入，独立确认p2轻度重复和p835正文／裁图重复。受控fresh=`2543b01f2bea4126b0a0e58e20677dfe`／readout=`06933f2dc2354d49a22a9a04eb738a21` completed，76文件一致、零成功写入；未读p2资产的限制保留，主Agent三格式亲读另证。81角色候选、p3footer、contd／比较余项、空框及整书均不闭环，未commit/push。


### 2026-11-16 病例380｜苏联兴亡史纲 — BCA新增裁图与同页文字重叠（只读候选已验，后续验证进行中）

- **根因**：379默认的p2 `cover_inside_aux.png` bbox=[.55,.8,.96,.975]覆盖已有定价7的bbox=[.75,.944,.9,.964]，原图和实际三格式均读到图内定价与正文定价重复。379候选在keep纠正后归零，并不能覆盖新引入的图文重复。独立fresh另证p835正文与裁图重复，但其文字在p834合块，不能由同页几何规则冒充已检。
- **修补**：`bca/scan_tools.py` 新增 `image_text_overlap`，仅对真实资产、精确当前书prefix的bca_insert_image和同页source_label=text的文字，以既有 `_pseudo_bbox`／`_pseudo_overlap` 计算覆盖率≥80%的pair。短定价也可报；原生图、页眉页脚页码、非法几何、错来源prefix、缺资产不动作。返回双方ID／bbox／比例／资产／待核证据，不进入原质量门，不自动删图／删字／改型；原pseudo_text阈值不变。
- **TDD**：新增3个真实工具行为测试，旧版76项中12个FAIL均因未知check；runtime新增6断言先RED。cap夹具最初横向不相交导致0候选，已修正x坐标，不改阈值。修后扫描76／运行时72／contd97GREEN；原pseudo_text短图注排除保持。
- **真实覆盖**：默认379精确报p2 text7／image5466／overlap1.0，受控379及最新普通管线／其余三书均0，被检structure／Popo／Stage1 SHA不变；见 `case380-real-coverage.json`。
- **状态**：最终 `case380-validation-final/summary.json` 为 **33文件1486项／十一链全0**；扫描76／runtime72／contd97另跑。旧15项契约首次2FAIL已保留并同步contract／pseudo，非删失败。四书实际交付41／15／19／5 SHA、nav99／7／96／42及章首／目标正文已核。受控归档5466、插入不含定价的5468，重叠1→0，相对379 real_loss=0，三格式同图同序已读，原资产／raw／baseline不变；QC修正环境后与379默认逐字节相同。默认380=`8dbcd48ebc744243a6563f90f3c92c01`／readout=`5498e00e82524f8bbf2c9238a1634a0a` 已完成，baseline仍最初plain，不继承379默认写入；受控fresh=`b31f3a9852094d49b7a8a5f10c6b9ae6`／readout=`051f07c8e59e4f2587da53aefd821767` 已完成。两会话67指纹与当前一致。整书、图像类与Goal不闭环，未commit/push。

380最终fresh收尾补充：默认380的独立readonly fresh=`09d196804ec240e4a4feb314a702c04b`／readout=`ffc5679a789a4522b0c530ea10bce789` 已完成。报告确认三编十八章、321条目录、101nav与p2 QR／条码及附属文字送达，重叠检测0，旧OCR自评文字清除；但p3出版者行、p5泛名标题、目录source-block间接链、61处数学标记、131条contd、脚注绑定账本、TeX42项及原草稿45项比较仍有未决，不能因候选0或链接通过接受整书。宿主审计73个work／frozen／default文件一致，baseline65／原缓存21／PDF、archive136及源预览19不变，新增13份只读预览，零成功写入、root0／SDK清理、匹配进程为空。受控380 fresh=`b31f3a9852094d49b7a8a5f10c6b9ae6`／readout=`051f07c8e59e4f2587da53aefd821767` 也完成，76文件一致、零成功写入；只说明去定价裁图样例解除同页重叠。完整链33文件1486项／十一链全0为既有实测，本次只补文档未重跑。状态：通用只读检测与局部样例成立，整书／来源／注文／段界／图像类未收敛，旧书不再新增规则。

### 2026-11-22 病例381｜The Design of Everyday Things／MinerU云端vlm — 新书基线与导出分诊（默认／fresh已验，整书不接受）

- **固定输入**：SHA=`a5a002ed…6daa`，261页；此前未参与本轮规则调试。普通草稿QC1：Index未锚、六个注文章题缺目录锚。138nav与章首、MD／TeX实际原文已读，不以链接valid=true替代验收。
- **来源与结构**：p3印刷目录确有`Index 249`，但p250空白，p251为Suggested Readings237，p255为References241，p261为References247，原PDF没有索引正文。structure误标index262–267，超出261页；须修角色而不能虚构索引或强锚参考文献。
- **实际三格式**：EPUB覆盖0，MD缺`Acknowledgments`标题、TeX另缺9块；该标题已在p10原图与EPUB `front_04.xhtml`实际读到，不是来源缺失。第二章注节标题在MD/TeX退化为正文，保留为注文身份／导出问题。
- **XHTML根因候选**：`chapter_000.xhtml`图片alt由`stage3_epub.py`的f-string直接插入caption，内部双引号未转义导致非良构；《叫魂》当前全部XHTML严格解析通过，尚无跨书共享根因，因此不改生产代码、不新增规则。
- **默认实物与主机审计**：默认attempt=`c020eb63f6fc41b0b7c8e7de4ac472e3`／readout=`cf99ae7878ce4a25a89d4831dbe072bb` completed。136nav恢复印刷目次与7个原header章号，三个图内伪标题移除，越界index删除；MD恢复`Acknowledgments`，TeX章号先导换行正确，格式缺块EPUB0／MD0／TeX8。唯一星号注1引用1目标0悬空，比较pass/real_loss0。原图另证p153三幅操作图只一幅送达；伪造注文、角色、旧树、plate_metadata、contd及XHTML引号仍未闭合，整书不接受。
- **写入与冻结**：`norman/default/host-audit-v2.json` 实测255个work／frozen一致，baseline246／Stage1原始82／PDF不变，archive162保持，6次成功写入、root0／SDK清理、完整路径宿主匹配为空、代码指纹无差异。9 dry／6 apply仅5配对，render_outputs缺独立dry，write_audit=false；先前按名字误匹配《叫魂》进程的审计已保留并纠正，不伪称首次进程证据无歧义。
- **独立fresh与收尾**：fresh=`f80f5cc92e8f430eb8c858d88ed15064`／readout=`022371221c6447b59154975edd507d32` completed，确认136nav、七章先导、完整目次、越界Index删除与原扫描缺Index页；整书仍因TeX8缺块、注文绑定、书名页不可检索、p153缺图、OCR错字、小节失级、plate_metadata、XHTML引号与contd而不接受。其4处数学残留报告与实物不符：实际DOM为`4×3×2×1=24`、`Bar A`、`Hindsight ≠ foresight`，无`$`或`\times/\neq`字面，未据此新增清理。`review/host-audit.json` 实测255个work／frozen／default一致，baseline246／Stage1原始82／PDF、archive162与34份源预览不变，新增20份只读预览；零成功写入、root0／SDK清理、完整路径宿主匹配为空、代码指纹一致。**状态**：默认实物改善和独立审计已完成，剩余问题不是当前跨书共享根因，本轮该书停止细修；只称单样例与既有能力，不称整书／类收敛，未改生产代码，未commit/push。

### 2026-11-22 病例382｜叫魂／MinerU云端vlm — 两页持续OCR失败与真实交付基线（默认／fresh已验，整书不接受）

- **输入与初次失败**：SHA=`843616e6…3801e`，384页，最后四页原图为空白。状态库0基索引155／291对应PDF156／292，原引擎初次及一次续跑均被同一contentFilter拒绝；纠正此前误把索引291当PDF291的读取口径，两页原图均已实际读取。初次63文件原样封存 `soul/plain-first-incomplete`，未做第三次盲跑或更换未配置OCR。
- **固定候选**：第二次实际EPUB/MD/TeX在`plain/soul (1)`，该目录只有三格式，不含Stage1。按当前`plain/soul`源数据＋实际交付品组成`soul/fixed`63文件，QC1：目录未锚2、书目空章16；116nav及章首与三格式已读，格式缺块EPUB34／MD17／TeX22，链接有效、XML全通过。raw Stage1除状态库外与初次一致；该目录调整是实际交付对账，不是换书或收益重置。
- **默认实物**：默认=`b8c4451f5c574053ac270cc60ea17890`／readout=`8334718998344f8d9b1ce7d522f6b4db` completed。119nav恢复117条印刷目录、两个节标题和封底ISBN／条码／定价裁图；`看法／重申／官僚`及U+FFFD更正均由原图复核。MD缺块17→0，TeX22→4；EPUB34为注号拆分差异，TeX3表＋α为归一差异，非真丢。比较6项已按更正与标号形态归因，不伪称0。默认15 dry／15 apply仅12配对，3次render_outputs缺独立dry，write_audit=false。67个work／frozen一致，baseline63／Stage1原始21／PDF不变，archive166保持，代码指纹一致、完整路径宿主匹配为空。
- **两页真实缺口与失败兜底**：PDF156／292在默认Popo和三格式均无承载。`ocr-fallback`仅生成p156整页图作证据；图像接口拒绝跨页锚点，`position=start`也因正文空页无定位而拒绝，文本接口同样要求目标页已有块。未写Popo、未改Stage1／baseline、未重渲，见 `ocr-fallback/controlled-steps.json`。该既有契约缺口不靠改结构或合成来源规避，不宣称兜底成功或新增架构。
- **fresh与主机审计**：fresh=`598bbdebb55443c78710634162afad97`／readout=`f80da78882c345009fea7a083ca00da5` completed，99工具／16图，SDK totalTokens=18,198,343（非余额／费用）。fresh另证p5英文标题缺失、边码混入正文、后记层级／nav缺口、注文与plate元数据问题；其未识别PDF156／292的空缺，主Agent直接块表与产物检查补证，不能漏记。67个work／frozen／default一致，baseline63／原Stage1文件21／PDF与archive166不变，38份源预览保持、新增21份只读预览，零成功写入、root0／SDK清理、完整路径宿主匹配为空、代码指纹一致。
- **状态**：默认多项改善为既有能力的单样例，不称整书或类收敛。两书仅共享默认恢复印刷目录这一既有策略，其它缺陷未形成共享新根因，故**零新增生产规则**。本轮十一项强制链实跑 **462项、11文件、all_exit_zero=true、failed=[]**，见 `final-validation-20261122/summary.json`。保留两页OCR缺口、Norman原扫描缺Index、注文／段界／图版／TeX等边界；整书不接受，未commit/push。

### 2026-11-22 病例383｜规训与惩罚／z.ai GLM-5.3-Flash VLM — 默认供应方失败与中间态审计

- **普通草稿**：383页、无识别失败，QC0；28nav，EPUB缺5块、MD缺1块＋4标题、TeX缺22块＋4标题，p6目录17块keep=false。原页证实第三部分在157、第一章在159；草稿把部内目录标签当章题，不能以QC绿灯代替章页验收。
- **默认中断**：首次=`a4083e87bdf4403b9cb0bb4ffef4e3d5` 和恢复=`9e2fc074f6df440ab1c0e9ad0d8b8d11` 均返回`400 Content Exists Risk`，保留57次首次工具调用与中间态，未进行第三次盲试。原始turn/end seq213／223均证实400；恢复的外层 `error.json` 为预检状态不符，不替代原始拒绝，见 `foucault/default/supplier-failure-evidence.json`。实际仅四处角色修正及toc keep=true，属局部改善而非完整默认。
- **独立只读**：fresh=`18844ea7a3b1490da0bf57dbd666a993`／readout=`a6e7b7a9dc824fd3b8267293b6f14c42` completed。四部十章与目录改善获确认；封底ISBN/EAN/定价、p96伪插图、TeX星号注与注文身份仍有缺口，整书不接受。fresh13文件与默认一致，baseline12／Stage1原始4／PDF、archive6不变，源预览11保持、新增26份只读预览，零成功写入、root0／SDK清理、宿主匹配为空。主Agent另读封底条码与p96原图，独立支持这些缺口。默认失败不由fresh成功抵消，未改生产代码。

- **新会话恢复（2026-11-22）**：DeepSeek普通健康检查及最后工具结果回放均成功，不能归因为余额或服务器故障。改用未改动的Unlimited原稿新会话，默认attempt=`379dcac8fddd4d4b9d11eda21066d799`／readout=`4edca277c2664a0fa83847e37c68dadb` completed，无400；实际恢复封底、目录、真实章题与35条星号注，三格式脚注109/109，30nav／0断链。主机审计18文件一致、baseline13／Unlimited原始5／PDF／archive28不变，宿主匹配为空。仍有运行页眉、非整数幻影块、注文绑定、contd及QC红灯，独立fresh另验，不将新会话完成写成整书通过。用户明确授权新会话／换文本模型／换书的降级自由，已同步AGENTS与研发闭环§8.1，避免单点400再停整个泛化循环。

### 2026-11-22 病例384｜数学分析（第5版上）／z.ai GLM-5.3-Flash VLM — 公式、长目录与失败页基线（默认／fresh已验，整书不接受）

- **普通草稿**：322页、1303秒，索引9／47／227三处JSON截断，155一处bbox定位失败，原图均已读取。QC1：22个章节无目录条目、1空章；162nav、11个断链。EPUB缺255块／41标题、MD39／27、TeX135／27，缺块数不直接当真实丢字。
- **结构反证**：第十、十一章被并入一个上千块的第九章单元；目标标题在Popo存在但未进入EPUB，断链为真实导出／结构缺陷，不是检查器误报。315个数字书签不能直接当315个有效章节。
- **默认实物**：默认=`9d9ecb9e33634ccc9f992950eb313b56`／readout=`8147a0b3a8294b5b92b3319b06455637` completed。实际177nav／0断链，第十章／第十一章／附录II恢复，p251的17块中10块控制字符与公式损伤按原页更正，`chapter_015`实际535个DOM块；EPUB缺23块／32标题、MD25／24、TeX128／24。p10目录以真实图保留，但插入页属为p11，三格式均夹在目录V的“六、七”之间，且`toc_entries`无第十章／第十一章／附录项。fresh所称“MD完全无目录图”被主Agent第338行实物读回证伪；顺序错误仍成立。目录V末四行及页码缺失，图6-17仅交付四子图中的（1），p319二维码与p321码图未保留。
- **fresh与主机**：fresh=`0a5937557cc24dd1a96160e334c75295`／readout=`47bbea3a81e74f10a2aa433b82c87c0b` completed，整书不接受。314个work／frozen／default文件一致，baseline309／Stage1原始103／PDF与archive828不变，源预览8保持、新增38只读预览，零成功写入、root0／SDK清理、宿主匹配为空。默认17次成功写入；默认未加载后加的占位检测，fresh已加载。MD实有7条悬空引用37／39–44及3条无引用定义3／5／23；MathML注释内一处字面noteref标记污染正文，不是XML解析失败。QC1、质量门／格式／比较fail、exam与TeX编译未执行，不能因链接通过或缺块减少接受整书。证据 `math-foucault-verification.json`、`math/main-targeted-read.json`。
- **状态**：默认的截断与结构改善属实，目录／图版／注文／段界与格式类未收敛；不将单书缺陷强行扩成共享生产规则，未commit/push。

### 2026-11-22 病例385｜数学分析＋规训与惩罚 — 孤立[插图]占位的只读共享检测（通用候选，不是默认类收敛）

- **共享根因**：math id3697／p156与foucault id314／p96均为原始 `type=text`、`source_label=text` 的精确 `[插图]`，同页无image块；主Agent已读原页，均无对应插图。旧扫描因默认短文本阈值漏掉这两个块。
- **最小修补**：`bca/scan_tools.py` 的既有 `pseudo_text` 新增 `bare_figure_placeholder` medium候选，仅精确标记／原始text身份／同页无图块；只允许该精确标记越过 `min_len=6`，返回同页图块数及原页复核要求，绝不自动删除、改型、绑定或写Stage1。新增两个真实形状正例先RED后GREEN，句子、page_footnote、同页图片负例保持；另补 `source_label≠text` 负例，既有守卫通过。
- **验证**：`tests/test_bca_pseudo_text.py` 43项专项通过；十一项强制链462项全exit0，两个口径不虚加。两本各1候选且源SHA不变，其它五本设计内书无此新类型误报。三本真实缓存管线全exit0，QC0／0／1、missing_real均0，nav10／96／40与章首逐项亲读，链接有效、即时比较real_loss均0，输入PDF／Stage1不变；第三本既存front重叠红灯保留。证据 `bare-placeholder-validation-final/`、`bare-placeholder-pipeline/`、`bare-placeholder-real-coverage.json`。
- **状态**：两个默认成品的占位均仍在，只有检测能力，没有默认转换收益；不追加同书试跑制造改善，不关闭伪文字类、整书或Goal。
- **引擎与凭据勘误**：病例383–384的 `--engine vlm` 原始日志为 `glm-5.3-flash`，当前端点 `api.z.ai`，并非此前误写的MinerU SDK；福柯BCA的原始input仍为 `deepseek-official`／`deepseek-flash`，400不属于OCR链路。只读GET探针 `ocr-probes/mineru-token-check.json` 返回 `-60012`（任务不存在）而非 `A0211 Token 过期`，MinerU鉴权当前未见失效，未测剩余额度或真实解析。当时Unlimited AK／SK未配置；不修改书籍、测试结论或Goal状态。随后用户已提供凭据，仅注入进程，四页真实调用已成功，详见 `wiki/11-unlimited-ocr2.md` §15与 `unlimited-smoke/readback-review.json`；整书转换另行验收，不据此恢复Goal。

### 2026-11-22 病例386｜Unlimited OCR 2 — MD／TeX导出漏注册与撞名验收（导出已修，整书不接受）

- **现象**：真实 Unlimited 整本调用成功后，福柯EPUB有四部十章，MD却在第一部后直接跳参考书目／译者后记，正文与注文整块缺失；初次格式统计为EPUB40块／4标题、MD1143／140、TeX1143／141。数学亦需验证同类导出路径，缺块数不能直接解释为OCR漏字。
- **根因链**：`stage3_export.py::_select_engine_cache` 与 `_resolve_images_dir` 的候选／回退清单只有vlm／mineru／paddleocr，漏掉已注册的 `unlimited_ocr`。实际structure.engine=hybrid时选不到缓存，`total_pages=0`，后页边界把正文截在部页；EPUB使用本次引擎所以正文仍在。图片目录也为空。直接实测选择结果由0块变为真实2252／8076块，缓存与原始OCR内容均未改。
- **最小修补**：`stage3_export.py:78,95,115` 仅把 `unlimited_ocr` 加入既有候选和回退清单，原引擎优先级与结构语义不变。新增缓存选择、图片目录和部→章→后页正文范围三测试，先取得3项RED（`cache-selection-red-r2.log`），修后15项GREEN；`tests/test_stage3_export.py` 98项、provider17项与十一项强制462项全exit0。早期两项RED及过于简单的正文夹具未复现保留，未伪称一次成功。
- **真实交付**：福柯原整本管线约629秒、数学约1377秒，输入PDF与旧baseline保持。独立副本以 `--skip-mineru --skip-deepseek` 复用Unlimited缓存重渲，日志真实 `product_dir` 是 `fixed/{slug} (1)`，不是 `fixed/{slug}`。后者只含源副本，前者只含三格式而不带Stage1，不能单独QC。最终 `delivery/{slug}` 组合完整源数据与实际交付后验收：福柯MD缺块 **1143→200／标题140→4**，TeX **1143→39／141→5**，EPUB仍40／4；四部正文、章首和注文均实际读回。数学缺块 **34／41／64及标题3／69／69未下降**，不以计数冒充收益；第十章／第十一章及目录末行、公式均实际存在。
- **剩余与审计勘误**：两本QC仍红灯。福柯 `front_matter_overlap:p7`、1幻影标题、运行页眉混入正文；数学11条目录未锚、22个无目录标题、15空章及格式差异仍开放。`fixed/{slug}-result.json` 已标superseded，正确证据是 `fixed/{slug}-delivery-audit.json` 与 `unlimited-books/acceptance-summary.json`。输出目录缺Stage1时的unknown QC不是新缺陷，不得拿它替换正式结果。整书与结构／注文／段界类不收敛，DeepSeek BCA Goal仍blocked，未commit/push。

### 2026-11-22 病例387｜规训与惩罚 — 封底空白图与旧非整数ID（真实裁图与插入校验已修，整书不接受）

- **现象**：默认新会话恢复封底文字后，`md/images/p001_002.png` 实为蓝色底白色空框，ISBN／条码只有文字。独立fresh=`ca61af0da61946e89190f243c332528c`／readout=`5929a743dbff45edbf6357f504fa44f4` 也确认条码未交付。后续source-coverage完成书名页两行恢复，但source_*门只看文字，不能据此证明图形完整。
- **真实裁图**：主Agent读p2整页并三次校正bbox：首版截断底部数字，次版带进定价文字，最终 `[0.65,0.80,0.94,0.99]` 的 `assets/isbn-back-cover-3.png` 保留完整ISBN／条码且不重复定价。每次先dry-run再apply，原PDF／Stage1不变；`isbn-crop-result-v{1,2,3}.json` 保留过程，未把第一／二次裁图当成品。
- **根因链**：`popo_insert(mode=image)` 在索引整个块表时遇到旧合成块 `id=76.5`，即使合法锚点1893无关也拒绝全部插入。只在 `bca/image_asset_tools.py` 的图片插入索引处排除“不能成为合法锚点的非整数ID”，原始异常块内容不改、不删、不重新编号；异常锚点仍拒绝。新增无关异常块保留与异常锚点拒绝两测试，先目标RED后27项GREEN，十一项强制462项全0。不是把所有非法ID自动修复，也不允许直接编辑JSON绕过归档。
- **实际结果**：空白占位经既有 `popo_remove` 归档，真实图经dry→apply插入并重渲，MD／TeX成品图与裁图一致且主Agent亲读完整条码。28个work／frozen一致，baseline13／Unlimited原始5／PDF／archive49不变，宿主匹配为空；`isbn-host-audit.json`。格式缺块EPUB4／MD165／TeX5，MD165主要是被过滤的运行页眉，不是真实正文缺失。QC仍红灯：`missing_real=1` 是被归档空白图版，另有目录未锚1条与幻影合成标题1条，不能写成内容完全或QC通过。
- **状态**：封底此样例与插入校验已修，整书与来源／结构／注文类未收敛。运行页眉、跨页断段、注文绑定及非整数幻影块的结构树仍开放；下一轮DeepSeek whole-book正在继续。原Goal仍blocked，本次是用户新请求下的修复，未commit/push。

### 2026-11-22 病例388｜规训与惩罚 — 运行页眉、真实章首与旧合成非整数ID（结构与导航已改善，fresh复核中）

- **根因**：`stage3_epub.py::_render_popo_body` 只按type处理块，未统一排除 `source_label=header`。文本页眉插入句中，title型页眉又生成伪章。Stage2另有p157章目行晋升、p159／p265真章题留text、p8空白页合成块76.5。
- **渲染窄修**：仅正文遍历过滤原始header；合法heading_attachment仍独立前置，真实title／text保留，front与源数据不改。两个真实形状的反例先RED后99项GREEN，完整强制463项全0。实测正文中的页眉消失，不再以“第X部分｜第Y章”冒充章题。
- **原页数据修正**：p7为真实第一部页，p157为章目列表而p159为真章首，p265为第四部分第一章，p8全白。`popo_update` 仅改74、637、640、1057的type/level；front_matter去掉p7前页误归类，其余键原样保留。
- **旧ID归档**：`structure_set`不支持直接改tree，且 `_index_blocks`／`_parse_ids`默认拒绝非整数ID。`popo_remove` 新增显式 `allow_legacy_synthetic_ids`：仅接受有限正浮点旧ID，并要求source_id/source_label均空；真实来源ID仍拒绝，默认行为不变。原块先归档后重建，未直接编辑JSON。正反例先RED后111项GREEN。
- **实测结果**：四部十章、p159／p265真章首、目录锚点13/13、幻影合成标题0、29nav／0断链。QC黄灯剩两个前页空标签 `规训与惩罚`／`学术前沿`，不是正文空章；`missing_real=1` 为已归档空白图。格式缺块EPUB345／MD343／TeX347，主要是被明确排除的运行页眉，不能当真实丢字；脚注链接／绑定仍未闭合。28个work／frozen一致、baseline13／原始Stage1文件5／PDF／archive101不变，宿主匹配为空，见 `chapter-host-audit.json`。
- **状态**：通用header过滤与旧合成块归档能力成立，章首／封底样例已修。最终独立fresh `chapter-review` attempt=`e424c06b3d1646f6a7b139346bebb000`／readout=`22b7ab8b0769474ab1b8a77e6c54fb0d` completed，28个work／frozen一致，baseline13／原始5／PDF／archive101不变，新增23份只读预览，零成功写入、root0／SDK清理、宿主匹配为空；四部十章、章序与页眉清理获独立确认。注文零绑定、题页格式差异、ISBN图文重复和两条contd仍未闭合，整书不接受，后续见病例389，未commit/push。

### 2026-11-22 病例389｜数学分析＋规训与惩罚／Unlimited OCR 2 — 带空白上标、注文身份与受控链接（通用候选识别＋福柯5条样例，整类未收敛）

- **共享根因**：两本原始Popo分别含9／135处 `$ ^{…} $`，`bca/footnote_tools.py` 的 `_LATEX_SUP_RE` 和 `_note_leading` 仅接受 `$^{…}$`，漏掉正文注记和注文开头。数学p78原页证实1913的圈码①对应1933页底有限极限注，普通 `$ x_{0} $` 不是注记；不能把注文块里的编号或正文枚举当成新增可绑标记。
- **最小修补与反证**：仅这两处正则允许定界外层空格／制表符，不改普通数学式、注文身份、自动配对或Stage1。圈码／方括号／星号的候选与绑定、显示及三格式反例先RED。Stage3全局显示放宽随后经数学实物否决并撤回，保留未归一化数字上标不链接的保守反例；不能声称默认渲染已支持该空白形式。最终16文件787项、含11项强制链全部exit0，证据 `footnote-review/validation-final/summary.json`。
- **福柯受控样例**：p170原页唯一星号注687→688先行验证。p39–40是第一章“注释”节，206／207／210仅text→page_footnote，原文／source_id／source_label／bbox不变；p15／p18／p31／p39的115／125／176／204只做上标定界空白归一。p31正文枚举 `2.` 的high候选被原页否决，跨章同号不采用。现绑定115→117、125→206、176→207、204→210、687→688，EPUB／MD各5引用5目标0悬空，TeX在原位置5个 `\footnote`，29nav／0断链，原Stage1不改。
- **未闭合**：207→209续注被中间header块208的既有守卫拒绝，未写入；注[2]仍止于“彼埃尔·诺”，后半句另段保留。其余注文、前页空标签、题页来源、ISBN图文重复、p188多一个星号和两条contd仍开放，不能以5条链接宣称注文类或整书通过。
- **数学反例与撤回**：p78得到同页high候选不等于交付修复。受控EPUB消费绑定后，MD仍缺定义；无绑定原稿也复现 `a<1`／`b？为什么？<` 异常父节点，证明既有异常DOM／导出边界，不能把新悬空引用当收益。全局显示放宽已撤回，未绑定原稿不再新增该批引用，数学p78未闭合。原始plain／baseline395不变，实验副本不替代默认验收。
- **审计与状态**：`footnote-review/final-integrity.json` 实测35个当前文件中仅popo与三格式改变、新增footnote_bindings和6份原页图；福柯baseline13／原始5／PDF及数学baseline395不变。候选readout=`6ae1f2186aad4a05b78f002569a9fd8a`。第一次最终fresh=`8c3474db0c384fdfa3901bd462ede5bf` 遇DeepSeek400，保留空回答与零写入；从同一冻结候选新开会话后，fresh=`b16797eb5d3f41adb5530081a41cdc7c`／readout=`346e6d61b6a749c68a6dd8d1e0c33e04` completed，独立确认5条有效链接、四部十章和29nav／0断链，但整书仍不接受。35个work／frozen／候选一致，archive149不变，25份携带预览保持并新增19份，零成功写入、root0／SDK清理、宿主匹配为空、当前代码指纹无差异。`compare-with-final-structure.json` 保留1项注[2]比较差异，不伪称内容完全守恒。只称通用候选识别和福柯受控5条样例，不称默认转换、注文类或整书收敛；原Goal仍blocked，未commit/push。

### 2026-11-22 病例390｜枪炮、病菌与钢铁＋乡土中国 — 换书启动与Unlimited凭据预检（等待本机配置）

- **输入与隔离**：用户要求不在福柯继续堆单点修补，改以两本已登记未消耗预留书启动有界Goal。 guns为544页／0书签，xiangtu为545页／62书签；库内原件SHA复核与登记一致，复制到 `_regress/holdout-next/inputs/` 后SHA再核一致，原件与既有EPUB不改。证据 `switch-pair-intake.json`。
- **预检现象**：两本普通管线均只到Unlimited OCR准备阶段便退出，错误为未配置 `UNLIMITED_OCR_AK/UNLIMITED_OCR_SK`，约1.9秒；没有云端识别、草稿、默认BCA或新鲜产物，不把它写成供应商400、内容审核、配额或程序回归。日志 `switch-pair-{guns,xiangtu}-pipeline.log`。
- **当前处置**：旧进程的凭据未持久化，不能把其存在当成当前可用。需用户在本机 `.env` 填入此前提供的同组AK／SK，避免将密钥写入命令日志或仓库证据。完成后从两本OCR续跑固定草稿→默认BCA→独立fresh及主机审计，只有共享根因才改生产。一页预检 `switch-pair-{guns,xiangtu}-preflight.log` 曾确认缺少凭据，Goal当时按外部配置缺失标记blocked。随后用户提供 sops+age 密钥库，已用 `with-keys.sh --check` 确认两个密钥名存在且未输出值，并以该脚本仅向子进程注入；guns两个既有云端任务500／44页均成功，已恢复合并544页、2541块（`guns-recovery-result.json`），未重新提交OCR；缓存全结构重建已完成并启动默认BCA。xiangtu首次本地malloc失败后，现以250页分片和原生sops进程注入获得首个真实云端任务 `task-d4ccqlhzT6mMbehR2mwp3i3RlTEb6hy7`，正在解析，Goal恢复active。未读取密文、未把密钥写入命令日志或 `.env`，证据 `switch-pair-guns-preflight-with-keys-utf8.log`。xiangtu首次整本启动在本地PDF切片阶段报 `code=2: malloc (2087824 bytes) failed`，当时可用内存约1GB（96.8%占用），不是云端拒绝或密钥问题；不并发重试，待guns完成释放资源后单独重跑，原PDF不变，见 `switch-pair-xiangtu-with-keys-pipeline-utf8.log`，未commit/push。
- **原页补充**：`switch-pair-source-samples/` 与JSON已保存并亲读。guns印刷目录实际位于PDF p60，书首多幅图版及图注真实存在；xiangtu印刷目录在p10，含16个条目及页码，p30为正文。两本前6页无可用文字层；guns零书签不能用作目录真值，后续以原页和OCR产物核对。


### 2026-11-23 病例391｜Minimizing Marriage／MinerU文字层 — 真章题留正文与运行页眉入树（单书交付修正）

- **现象**：用户急用交付的初版EPUB为2编7章，第3章《Marriage, Sex, and Morals》并入第2章，另有 `61 How to Commit Marriage` 等页首运行页眉进入导航。QC为 `missing_real=0`、15/15锚定，但这不能证明章界正确。
- **根因链**：原PDF p76确有独立章号3与章题；Popo id355含完整章题且 `_anchored=true`、`title_level=2`，却仍是 `type=text, level=-1`，并被 id354 的 `image=355` 附属关系消费。后续p78运行页眉id368反而晋升为level2。另有11条 `source_label=text` 的页首标题与id368同属 `bbox.y≈0.05` 的运行页眉形态。通用 `structure_rebuild` 预演会把更多页眉提升为章级，故未应用。
- **修补点**：只在该新书构建区用 `popo_update` 恢复id355为title/level2并解除id354附属，将12条已核运行页眉降为text/header；备份 `delivery-r4/brake-run/backups/20261123-135047-23c4`。保留原前后页边界，直接从修正后的Popo重渲EPUB；未改生产代码、通用规则或Stage1。
- **回归证据**：实际成品变为2编8章、58条nav，第3章独立且章题位于章首句之前；58条nav目标、ZIP CRC与全部XHTML/OPF/NCX解析均通过，QC `missing_real=0`。证据 `_regress/holdout-next/delivery-r4/{brake-epub-inspection.json,brake-nav.txt,brake-unit-starts.txt}` 与 `delivery-summary.json`。初版EPUB已归档。
- **状态**：**该单书交付样例已修正并亲读**，不是标题／页眉类收敛。QC仍报Notes内Chapter 1–8不在主印刷目录及两个前后页空标签；这些条目已按实物解释，不伪称QC全绿。本轮未跑全量单测（无生产代码变更），未commit/push。

### 2026-11-23 病例392｜性之变／MinerU — 1.2.4本土小例标题越级（单书交付修正）

- **输入与引擎回退**：436页扫描本。Unlimited首次因进程缺AK/SK在上传前退出，未识别任何页面；为急用交付改用MinerU完成整本OCR与Stage2/3，未重启后来已配置凭据的运行中任务。最终QC黄灯：`missing_real=0`、82/82锚定、0空章。
- **现象与根因**：1.2.4“本土化研究的尝试”之下的“性福”“一夜情”被升为level2，貌似与1.3同级；同组“缘”仍是正文，而“做爱”“关于性研究本土化的讨论”已是level4。原PDF p31–33证明这些都是1.2.4内的小例标题，不是新节。
- **修补点**：仅将该书id319／325降为level4，并将id313“缘”恢复为title/level4；备份 `delivery-r4/sexual-change-run/backups/20261123-135423-0222`。未改生产代码、通用规则或Stage1，直接重渲EPUB。
- **回归证据**：最终为13章、419条nav；章首全部亲读，419条nav目标与272个脚注内部链接均无断链，ZIP/XML全部通过。实际章一为h4 `1.2.4` → h5 `缘／性福／一夜情／做爱／关于性研究本土化的讨论` → h3 `1.3`。证据 `_regress/holdout-next/delivery-r4/{sexual-change-epub-inspection.json,sexual-change-nav.txt,sexual-change-unit-starts.txt}` 与 `delivery-summary.json`。
- **状态**：**该单书交付样例已修正并亲读**，不是无锚标题类收敛。335条orphan警告主要是印刷两级目录未收录的三级小节，仍属已知警告；不宣称OCR或整书所有语义无误。本轮未跑全量单测（无生产代码变更），未commit/push。

### 2026-11-25 病例393｜枪炮、病菌与钢铁＋乡土中国／Unlimited OCR 2 — 断电恢复、默认验收与末片配额（进行中）

- **断电根因与恢复**：用户确认上次进程中断来自死机后的强制关机，不再把guns `0xC0000409` 或xiangtu `0x40010004` 归因为供应商。guns沿用原session恢复，attempt=`c83e2246feaa4152bbb64df1ff859875` completed，root0／SDK清理确认，未重放既有apply；readout=`03621377b17b41fd945a81413e4c445f`。xiangtu首个旧任务仅查询／下载，250页／1346块且 `submitted_new_task=false`；第二片250页由新任务 `task-pKsfrX5LrDIj3qgIF10H6TbrGHgqPq16` 成功返回1383块。
- **guns默认实物**：主Agent逐条读30nav及实际EPUB／MD／TeX，31个XHTML／0断链／0 XML错误；三个伪标题移除、印刷目录恢复、p302希腊字母更正均有实物。原XHTML另直接证明部分marker在MathML中含字面 `<a epub:type="noteref"…>`，故75条binding不能冒充46个正文marker已正确交付。格式缺块EPUB／MD217、TeX229，标题缺0，缺块与比较差异不直接称真实丢字。默认20 dry／20 apply仅11严格配对，write_audit=false；261个work／frozen、257个baseline、64个原Unlimited缓存与PDF保持，652 archive不变。独立readonly fresh=`a1d3d6a6db9e4c4e95fb86d5cb3e3a53` 正在复核，整书不接受。
- **xiangtu检查点修正**：本地回归脚本第二片保存了含首片的累计块，重启复用会重复首片；只修该回归脚本，按检查点start/end过滤旧块、以后每片只存本片段块。实际两片合并1346＋1383=2729块，0重复身份，497页有块、3页无块待核，证据 `switch-pair/xiangtu-checkpoint-reuse-validation.json`。没有改生产OCR或结构规则。
- **末片外部边界**：501–545页提交明确返回 `282005 quota exceed error`；百度文档解析错误码说明为额度不足、申请增加配额，不是内容审核、死机或可盲试恢复的普通瞬时错误。末片未重复提交，前两片与原始PDF保持。完整545页Unlimited草稿、默认BCA与fresh尚未完成；Goal保持active，先完成guns fresh和其它可做事物，不把单点配额扩大成整批停止，未commit/push。
- **guns fresh收尾与真实回退**：独立fresh attempt=`a1d3d6a6db9e4c4e95fb86d5cb3e3a53`／readout=`a12004c574884b9da58bafed8833461e` completed。零写调用、root0／SDK清理，261个work／frozen及与默认readout一致，257 baseline／64原Unlimited缓存／PDF不变，652 archive／43源预览保持，新增40只读预览，匹配宿主为空。独立报告另证46个marker的MathML污染、伪造图注候选、表题入正文、页界重复“值。”、第十章标题缺行与7条contd错指页眉；主Agent已读p37／p38页界及p239“和”原页，并亲读空白页258。baseline／默认原XHTML对照确认：baseline①为干净MathML，默认绑定后noteref标签文字进入MathML。具体顺序是 `_LATEX_SUP` 不接受 `$ ^{①} $` 外层空白→先形成MathML→binding claim裸①字符串替换未排除MathML；见 `guns-mathml-binding-diagnosis.json`。这是实际内容损伤，停止guns绑定写入线，不再追加同书试跑；第二书未形成完整产物，不能以单书根因改生产规则。
- **当前状态**：guns全链验收已完成但整书不接受，fresh与默认最终匹配宿主均为空；xiangtu PDF14／112／350三个无块页经主Agent亲读为空白／仅页码／扫描污点。剩余唯一外部条件是末45页Unlimited额度不足；恢复后只续501–545及后续默认／fresh，不把MinerU混跑冒充原Goal完成，不把本轮写成类收敛或Goal完成。保存证据并报告blocked，未commit/push。
- **用户改定引擎（2026-11-25）**：用户明确改用MinerU，原配额阻断不再需要通过充值解除。新Goal要求xiangtu以MinerU整本形成固定草稿，Unlimited前500页只作对照，**不做跨引擎拼接**；guns既有Unlimited完整验收继续有效。MinerU独立输出 `switch-pair/mineru-plain/`，不再发起Unlimited调用，原PDF／旧缓存／baseline不变。换供应商解除的是外部成本阻断，不算默认转换改善；后续默认BCA／fresh与共享根因门槛不变，未改生产代码、未commit/push。

### 2026-11-25 病例394｜乡土中国／MinerU — 空白页OCR自评、重复年表与固定草稿验收（默认复核中）

- **固定输入**：按用户决定以MinerU整本重跑545页，不与Unlimited前500页拼接。Stage1=3266块、Popo=1943块，544页有块，唯一无块PDF14已核空白；普通管线662秒，输入PDF SHA=`8bb0da4c…151812`，SDK=`mineru-open-sdk 0.2.5`。QC黄灯：`missing_real=0`、53条目、51/51锚定、2重复标题、1个出版说明空章警告；实际EPUB有出版说明正文，故不把警告当真实空章。
- **实物与污染**：主Agent逐条读157nav及三格式，0断链／0 XML错误。缺块EPUB／MD1、TeX4，缺标题均1（`论城·市·镇`）；共享缺块为p501 id1510，TeX另有凡例／表格／英文代码块差异。p350原页已亲读为空白，但Stage1 idx1881／Popo1040与三格式均含 `The OCR result should be empty, as the image contains only a stylistic horizontal line which must be ignored according to Rule 2…`，属上游英文OCR自评污染，不能当正文。`费孝通先生学术年表`在chapter_049与back_00重复出现，印刷目录p10–12仍keep=false。
- **当前处置**：保留固定草稿与原页证据 `xiangtu-mineru-plain-source-evidence.json`，默认 `xiangtu-default` 已启动，未给模型目标页答案或预修baseline。guns虽有绑定MathML回退，但当前尚无两书共享新根因证据；不新增生产规则，换引擎本身不计收益。默认readout、独立fresh、主机／写入审计及最终剩余边界待完成，整书不接受，未commit/push。
- **默认实物（2026-11-25）**：attempt=`ddd6d89a009148738aa124ad04d3887b`／readout=`2b1fa8a9b9a64ac1a3beed4ac54f7be7` completed。主Agent逐条读161nav／60XHTML，0断链／0 XML错误。`论城·市·镇`、印刷目录、4个小节标题、7处字符损伤、年表范围／年份角色和代码围栏均有实际改善；年表back_00仍有自动h1与源h3重复。`文字下乡`仍被吞入再论单元，部章nav压平，p350英文OCR自评仍实际存在，模型pseudo_text=0不采纳。p4–5残损、104未绑marker与contd未决保持。格式缺块为p501运行页眉及TeX归一差异，标题缺0，非真实丢字；compare3项为已证更正，compare fail不掩盖。默认EPUB MathML=0，未复现guns绑定回退，不新增生产规则。默认19 dry／19 apply仅3严格配对，write_audit=false；36 work／frozen、35 baseline、11原MinerU缓存与PDF不变，91 archive保持，宿主匹配为空。fresh=`26d900577d8f4a199254973089c4b145` 正在复核，整书不接受。
- **fresh与本批停止线**：fresh=`26d900577d8f4a199254973089c4b145`／readout=`b44885cab8374cc4ad1c69f809ca0873` completed，零写调用、root0／SDK清理，36个work／frozen与默认一致，35 baseline／11原缓存／PDF不变，91 archive／37源预览保持，新增23只读预览，匹配宿主为空。独立确认默认改善，另证p2出版信息缺失、p5手迹图缺失且伪英文／残缺OCR替代、年表contd错指页眉、标题反斜杠残留、文字下乡吞章、104未绑marker与nav扁平。主Agent三格式另证p350英文OCR自评仍在，p2商务印书馆／创于1897／2011年·北京与“作者手迹”均不存在，p5原图未送达，不能因fresh未点名p350就销账。guns与xiangtu都有默认实物改善，但无两书共享新根因；xiangtu MathML=0，guns绑定根因未复现，故**零新增生产规则并停止本批扩展**，不把局部改善写成整书或缺陷类收敛。最终机器核对 `switch-pair/final-pair-acceptance-summary.json`，未commit/push。

### 2026-11-26 病例395｜学术祛魅／MinerU — 双页合扫、来源角色与脚注（默认改善，fresh进行中）

- **固定输入**：131个双页并列扫描PDF页，此前未参与调试；Stage1=1638块、Popo=1239块。QC为front_matter_overlap:p5与1个开题格式空章警告，missing_real=0、53/53锚定。p5实际左为作者前言、右为目录，不能按重叠范围简单删页。
- **默认实物**：默认=`431c07483016413fa871f37c35b87538`／readout=`3addc5e8b31f46f8ba09ac2ad9314992` completed。主Agent逐条读61nav／18XHTML，0断链／0 XML错误。`作者简介`恢复、前言／目录角色纠偏、跨栏勒口9行恢复、误标题与LaTeX残片修正，5条脚注绑定有效且0悬空；EPUB缺块0、缺标题0，原草稿real_loss=0。TeX的MD封面设计行与7个longtable为比对口径差异，非真缺。20 dry／18 apply仅9严格配对，write_audit=false；43 work／frozen、41 baseline、13原缓存与PDF不变，132 archive保持、宿主匹配为空。
- **剩余边界**：印刷目录合段与1处渲染层书眉未闭合，4项domain证据pending，TeX编译和表格像素未执行。整书不接受；MathML=0，未复现guns绑定根因，未新增生产规则。fresh=`72205b9f2d2241679d3a56367041ce82` 正在复核，未commit/push。

### 2026-11-26 病例396｜The Unlikely Pilgrimage of Harold Fry／MinerU — 无书签长篇章节与附属物（默认改善，fresh进行中）

- **固定输入**：360页／0书签，完整英文小说，含Cardiff Libraries馆藏章与条码ACC.No 02516953。普通草稿仅5个正文章、12nav，虽missing_real=0但结构明显未恢复；Stage1=2616块、Popo=2019块。
- **默认实物**：默认=`06ce67c2d74b4a84a9b91b562fafd64c`／readout=`5ac5a98f45c8429b8c8a7b80be5fd274` completed。实际从5章恢复32章，39nav／40XHTML／0断链；27个章题角色与顺序恢复，32组章号heading_attachments有效，章号位于章题前。馆藏ACC行与黑条码、封底ISBN与条码均真实裁图保留，EPUB／MD缺块0、缺标题0，原草稿real_loss=0。主Agent逐条读39nav与TeX首末章，证据 `next-pair-r5-harold-default-epub-metrics.json`。默认19 dry／24 apply仅9严格配对，write_audit=false；155 work／frozen、116 baseline、38原缓存与PDF不变，164 archive保持、宿主匹配为空。
- **剩余边界**：TeX段并、structure.tree未同步、2项pending及quote／running-head候选，整书不接受。MathML=0，未复现guns绑定根因，未新增生产规则。fresh已启动，未commit/push。

病例395 fresh收尾：`72205b9f2d2241679d3a56367041ce82`／readout=`e67ad6b283454e7ba048c01805ac52d0` completed，零写调用、宿主匹配为空，43 work／frozen与默认一致，41 baseline／13原缓存／PDF不变，132 archive／16源预览保持，新增38只读预览。独立另证副书名漏识别、目录书眉与图4-1书眉，主Agent逐张复核；61nav、5注链、real_loss=0不抵消，整书不接受。

病例396 fresh收尾：`fb14721a4f394b04a3924bdebda29159`／readout=`03d485c2f0c54211a06ac985f02049aa` completed，零写调用、宿主匹配为空，155 work／frozen与默认一致，116 baseline／38原缓存与PDF不变，164 archive／63源预览保持，fresh预览0。独立确认32章及32组归属，另证44处分隔符反斜杠、Welsh URL的l→i、ACC段序、半书名重复与后页／tree旧化，整书不接受。R5两本默认改善均成立，但无共享新根因，**本批停止扩展、零新增生产规则**，下一批换新候选，不拆病例或换目录重置收益评估。


### 2026-11-27 病例397｜当代政治哲学／MinerU — 章级header与块序导致合章（默认改善，整书不接受）

- **固定输入**：655页／66书签，Stage1=3806块、Popo=3496块，此前未参与相关规则调试。普通草稿仅6个正文单元，第三／六／九章分别并入前章；112nav与链接正常但结构不通过。QC黄灯仅1个孤儿标题，missing_real=0，不以绿灯代替章界验收。
- **根因与默认处置**：三处章首页章题在Stage1为header且位于页内块序末尾，渲染丢弃且陈旧tree缺节点。默认=`0e9c13e1765e43f8b668c92f310cf3fc`／readout=`ad44379c06e14995b1858bf42cd01ea0` completed，恢复原source_id／原文与页序并修正角色，实际恢复9章、116nav／0断链；主Agent逐条读nav与三格式章首，p103／p306／p527均独立。p569引文及p570续句已在MD／TeX连续，印刷目录恢复，缺标题3→0。
- **fresh与剩余**：fresh=`6a71bfd4ea0547e9b467a9bbab072d4e`／readout=`33b11f6c795a494a9f266df7b3fdacbe` completed，零写调用、宿主匹配为空，27 work／frozen与默认一致，26 baseline／8原缓存／PDF不变。独立另证p249代码围栏、p539注文角色／反向contd、24条contd候选、3条“进一步阅读指南”失级及脚注链接缺口。主Agent直接复核围栏与p539／p569块字段；p569文字虽连续，`source_label`与2131.contd仍未闭合，不把默认局部改善写成段界修复。默认14 dry／15 apply仅10严格配对，质量门pending、格式fail、exam／TeX未执行，整书不接受。
- **状态**：单书默认实物改善成立，通用能力与类问题未升级；与兰小欢未形成共享新根因，零新增生产规则并停止本批，未commit/push。证据 `next-pair-r6/`、`plain-inspection/kymlicka-fresh/targeted-verification.json`。

### 2026-11-27 病例398｜置身事内／MinerU — 章末节标题、目录与末页合成文本（默认改善，整书不接受）

- **固定输入**：271页／59书签，Stage1=1533块、Popo=1443块，271页均有块。普通草稿98nav、13个正文单元，p7–8印刷目录keep=false，前言重复，末两页英文目录归入补充后页；QC绿灯不证明结构或末页来源完整。
- **默认实物**：默认=`20a4bc38773e4e73b2df01b2a2f66755`／readout=`76b71284b7984f13bab2d6835cf89a38` completed，实际113nav，恢复印刷目录、上海人民出版社与14个章末「结语／扩展阅读」标题，EPUB缺块2→0。主Agent逐条读nav／三格式；另逐张读完10个无Popo块页，均有正文且原页前缀在三格式全找到，不能把无块当整页丢失。默认13 dry／11 apply仅6严格配对，write_audit=false。
- **fresh与剩余**：fresh=`6d30970b20084cc6a29b5b373e9587c3`／readout=`6bbeafe8b19041d98471cf808f70c980` completed，零写调用、宿主匹配为空，127 work／frozen与默认一致，125 baseline／41原缓存／PDF不变。独立另证末页英文目录缺18行且2行重复、78条contd候选、182 marker零绑定、篇章同级、题记页被冠“前言”致重名。主Agent直接核p270–271原文字层、back_01与1447–1449三个bbox=null合成块，缺行／重复成立；p18–19完整句后的“条块分割，多重领导”确被并入上段。78条仍只按fresh候选登记，不冒称逐条亲证。
- **状态**：默认改善与剩余缺陷并存，整书不接受，不再为该书追加同类回合；与金里卡未形成共享新根因，零新增生产规则并停止本批，未commit/push。证据 `next-pair-r6/`、`plain-inspection/zhishen-fresh/targeted-verification.json`。


### 2026-11-27 病例399｜温铁军对谈卢麒元／MinerU — 部章与提纲标题恢复（默认改善，整书不接受）

- **固定输入**：107页／16书签，Stage1=1549块、Popo=1307块，此前未参与相关规则调试。普通草稿第二／三节未锚、5个「分段总结」空章，p3印刷目录keep=false；三格式缺块为0但结构红灯，不能以格式全绿代替章界。
- **根因与默认处置**：第一部分与第一至三节被并入书名章，另有大量发言人标签／小标题误标title。默认=`f97fe8c68a3f4baba2bd45f50deab1e0`／readout=`351c2f47b3294263bc101b320412ebe6` completed，恢复2部13节、55nav、目录和两条说话人段界，三格式缺块／缺标题均0。主Agent逐条读nav与三格式章首，第一至三节均独立。默认24 dry／23 apply仅17严格配对，write_audit=false；27 work／frozen、26 baseline、8原缓存与PDF不变，宿主匹配为空。
- **fresh与剩余**：fresh=`c45484f2627c4e24961f34e0d162cb39`／readout=`3095c63332cb4c62ac6292af4be8648e` completed，零写调用、宿主匹配为空，确认2部13节与内容送达，另证46个提纲标题未晋升、2处「分段总结」并块、跨页段界合并、目录单段连排与tree幻影，整书不接受。主Agent另读完fresh未核的p17／18／32／33／38／42／47／48，全部有正文且三格式前缀命中，空框未形成缺文证据。
- **状态**：默认实物改善成立，但提纲晋升、段界和来源角色与县乡中国不构成共享新根因，零新增生产规则并停止本批，未commit/push。证据 `next-pair-r7/`、`plain-inspection/wenlu-fresh/source-pages/`。

### 2026-11-27 病例400｜县乡中国／MinerU — 章末来源行与标题回滚（默认改善，整书不接受）

- **固定输入**：279页／42书签，Stage1=1557块、Popo=1436块，279页均有块。普通草稿181nav、四篇结构完整，1个「几个地区的案例」空章警告，p3–4印刷目录keep=false；QC黄灯不能证明章末来源完整。
- **默认实物**：默认=`e0345ebdda0e458d8eef6c2e9fd1989e`／readout=`f3443e1b5f4547019100534c151f9b62` completed，实际187nav，恢复印刷目录与多个小节标题，EPUB缺4／MD5／TeX15，缺标题均0。主Agent逐条读nav与三格式章首；p8落款仅EPUB在，p171结语段、日期与注文及p214日期在三格式均未送达，p171首个长段存在，不把整页一概判丢。默认18 dry／16 apply仅13严格配对，write_audit=false。
- **fresh与剩余**：fresh=`1d3502d109624e15978313425c6df1c9`／readout=`c14421e2a71c4c8390eb0a0b4282e61e` completed，零成功写入、宿主匹配为空，43 work／frozen与默认一致，41 baseline／13原缓存／PDF不变。独立确认上述来源缺口、4个真实小节标题降为正文、TeX表1-1缺失及章末注未绑定，整书不接受。默认18 dry／16 apply仅13配对，质量门pending、格式fail、exam／TeX未执行。
- **状态**：默认改善与剩余缺陷并存，标题回滚与温卢提纲未晋升不是同一机制，零新增生产规则并停止本批，未commit/push。证据 `next-pair-r7/`、`plain-inspection/xianxiang-default/source-pages/`。


### 2026-11-27 病例401｜极权主义的起源／MinerU — 第三部恢复、漏章题与源字反证（默认改善，整书不接受）

- **固定输入**：397页／0书签，Stage1=2136块、Popo=1449块，未参与相关规则调试。普通草稿只有6个正文单元，QC红灯为p1／3／7／14四处前页重叠；主Agent逐条读26nav及三格式，EPUB缺330块／7标题，第三部未正常进入产物，链接正常不等于结构通过。
- **默认实物**：默认=`d3415017f912451fad35debe6e4b93ee`／readout=`884236ce544a45a1a5f4e2067c1c6996` completed。实际58nav，第三部第10–13章和多个失级小节恢复，EPUB缺块330→0／缺标题7→0，MD／TeX各余3个尖括号标题差异；p298–300与p380原页和三格式均核。默认15 dry／20 apply仅9严格配对，write_audit=false；12 work／frozen、11 baseline、3原缓存与PDF不变，49 archive保持，宿主快照2进程在产物读取后复查为空。
- **fresh与反证**：fresh=`5033994c9fb4461cb017832652929552`／readout=`b1b76d071cfd4ab6ba62124209238454` completed，零成功书籍写入，一次pdf_crop_image被readonly拒绝。主Agent亲读p154页底确有 `第二章 种族主义之前的种族思想`，默认“源扫描无章题”被推翻，id636仍text且三格式只作普通段；p29签名与第一章同页，chapter_000伪章仍存。前页整页范围不能表达页中标题归属，front_00含导读开头、front_02／04带前序尾段／签名，部卷及卷首角色未闭合。
- **源字停止线**：p241 400dpi原图与PDF文字层均为 `少救民族构成的国家`，默认id914改成 `少数民族…`；p115目录虽写 `少数`，不能覆盖本页原字，故这不是已证OCR纠错，compare real_loss=2不伪称0。停止阿伦特源字更正线，不采纳fresh“两条均为更正”的说法。p397唯一无Popo页只有水印，其余已核空框有跨页续文并由前页合块承载；未把空框一律判作丢页。
- **状态**：默认恢复第三部是单书实物收益，但漏章题、伪章、前页归属和源字改写使整书不接受；与大饥荒未形成共享新根因，零新增生产规则并停止本批。未改生产代码，未运行或宣称强制测试链全绿，未commit/push。证据 `next-pair-r8/`、`plain-inspection/arendt-fresh/targeted-source-read.json`。

### 2026-11-27 病例402｜大饥荒：1959-1961年的中国人口／MinerU — 章首目录界、表格合计行与书目续并（默认改善，整书不接受）

- **固定输入**：241页／10书签，Stage1=3079块、Popo=2764块（500页脚注、31表），此前未参与相关规则调试。普通草稿30nav，QC黄灯为6个无目录编号标题；p7–9被整段目录keep=false，部分省份／小节错级，缺块EPUB8／MD17／TeX44。
- **默认实物**：默认=`9bec00b97478439fb2530dd1897688af`／readout=`c30eaa0765d745a694578fc2d26c9fcf` completed。实际32nav，p7–8印刷目录恢复，p9不再被目录范围吞掉，恢复 `一、资料与方法／1、对前人成果的评述` 及正文，14河北独立章；主Agent逐条读nav及MD／TeX。事件6 dry／4 apply仅1严格配对，模型“全部先dry-run”不成立。108 work／frozen、107 baseline、35原缓存与PDF不变，70 archive保持，最终宿主为空。
- **fresh与来源缺口**：fresh=`9b72e30110f740b1aa1e3dd40358ac3a`／readout=`05e08479af884ccb80ab660d6c34d26e` completed，零写调用。主Agent亲读p84／p204：五个合计行块664–666／1593–1594位于表格线内却标 `source_label=header`，2729.2／63474.9在EPUB／MD／TeX均0命中，表6止于施南府、表17止于山西，确为真实表格内容未送达，不是格式匹配误报。9处书目contd（216／217／220／221／225／234／240）已逐页核，均应为独立书目行，三格式仍续并，文字未丢但段界错。
- **无块与源边界**：无Popo页恰124／193，前者只有页码118，后者只有两行跨页续文并由p192块1491承载，均非未核缺页。p212印刷205直接到p213印刷359，末页p241印刷387，源扫描缺附表／后记／封底，目录出现这些条目不能冒充正文恢复。质量门pending、格式fail、比较real_loss=1旧书名页h2、exam／TeX编译未执行，整书不接受。
- **状态**：目录和第9页恢复是单书收益，表格角色与书目contd是不同剩余机制；与阿伦特未形成共享新根因，零新增生产规则并停止本批。未改生产代码，未运行或宣称强制测试链全绿，未commit/push。证据 `next-pair-r8/`、`plain-inspection/dajihuang-fresh/targeted-source-read.json`。


### 2026-11-27 病例403｜中国古代小说中的性描写／MinerU — 论文集目录恢复与块内页码、注文（默认改善，整书不接受）

- **固定输入**：402页／0书签，Stage1=2723块、Popo=1781块，未参与相关规则调试。p1彩封，p2–3印刷目录，p402仅pdfFactory水印。普通草稿44nav、15篇论文及附录／编后记，但toc_entries=0源于目录页检测漏检20条；QC黄灯不能替代原页验收。
- **默认实物**：默认=`1ffde8c964464877b174bc6b98b79e54`／readout=`6f1fd22c3f33473d86ed024517f4875d` completed。实际46nav，恢复印刷目录和p269“性·人物·审美”，清理版心页码与7条错误contd，修正副题及作者行；EPUB缺块0／缺标题0，MD／TeX各余1块归一差异。18 dry／22 apply仅13严格配对，write_audit=false；12 work／frozen、11 baseline、3原缓存与PDF不变，49 archive保持，最终宿主为空。
- **fresh与主Agent反证**：fresh-r2=`816e42b89b9f40659d8dcac0e268869e`／readout=`866d7c9b86d34c7e9a2e8f58fbeb9d28` completed，零成功书籍写入。p193页底独立192被并入正文句中，p204同型，EPUB／MD／TeX均已实测；running_head=0不能覆盖块内泄漏。p210圈码实为①却输出®，p33／270／293分别为一／二／十却被OCR成(·)／=／+。355 marker与23 page_footnote未建立链接，p146原图①–④为真实注文。16个无Popo正文页均已逐张亲读，正文由跨页合块承载并在MD／TeX直接命中，p402只有水印，不把无块页误判为缺页。
- **失败与用量**：首次fresh与恢复均遇400 Content Exists Risk，分别保存，改从默认冻结副本启动新readonly会话才完成；失败不冒充fresh。默认149工具／23图、fresh97工具／20图，SDK totalTokens分别36,401,849／13,480,872，非余额或费用。
- **状态**：默认目录和篇目恢复是单书收益，但页码、圈码、标题与脚注体系未闭合；与文革史未形成共享新根因，零新增生产规则并停止本批。未改生产代码，未运行或宣称强制测试链全绿，未commit/push。证据 `next-pair-r9/`、`plain-inspection/xiaoshuo-r9/no-popo-source-read.json`、`plain-inspection/xiaoshuo-fresh-r2/targeted-product-read.json`。

### 2026-11-27 病例404｜文革史／MinerU — 指纹守卫、失败恢复与独立段误并（默认改善，整书不接受）

- **固定输入**：377页／7书签，Stage1=2300块、Popo=1658块，未参与相关规则调试。p3实际卷级目录，p4真实空白，p115有正文。普通草稿77nav、六卷十八章主体成形，但7条目录因页码指纹守卫被丢弃；与xiaoshuo目录检测漏检不是同一根因。
- **失败与默认恢复**：首次默认=`e95bb3354ac54268bbd8825203ab2d2b` 第52步400 Content Exists Risk，恢复=`a815b783cfb4466f984f59d91e9019fb` 预检同类失败，中间态保留。改从原baseline启动同引擎新session `wenge-default-r2`：attempt=`d35666737a1b453d8b27157f70167b78`／readout=`502405ea56094e6cbbc629e28ed90396` completed，恢复印刷目录与2个第一节标题，80nav，比较real_loss=0。7 dry／7 apply仅3严格配对；30 work／frozen、29 baseline、9原缓存与PDF不变，38 archive保持。首次失败run的baseline／Stage1亦核不变，不把失败当完整默认。
- **fresh与主Agent反证**：首次fresh=`fc361225f558459fa837d0cff84374e8` 为MALFORMED_RESPONSE／unsupported stop reason refusal，恢复=`895e50b40a3747039fa4aaeb56238222`／readout=`32986bd084524ab0b9688974f884335a` completed，零成功写入。p106的431／432／433在原页是独立段，EPUB却并为1390字；p149的619–623同样误并，其他contd候选未全数亲证。卷末“本卷参考资料”生成标签与源行重复、题头与首条书目粘连；p235／346原上标1无注文，不臆造绑定。p4真实空白，p115跨页正文送达，p273／274表格行完整。
- **用量与边界**：新默认113工具／16图，fresh81工具／21图，SDK totalTokens分别13,659,779／7,249,684；首次默认另6,982,643，fresh初次另212,892，均非余额／费用。质量门pending、格式fail、exam／TeX编译未执行，整书不接受。
- **状态**：目录与节标题恢复成立，但独立段误并、卷末角色及来源标记未闭合；`merge_rules`宽候选虽共享，但缺少区分合法跨页续写的统一窄守卫，与xiaoshuo未形成可安全窄修的共享新根因，零新增生产规则并停止本批。未改生产代码，未运行或宣称强制测试链全绿，未commit/push。证据 `next-pair-r9/`、`plain-inspection/wenge-fresh/targeted-product-read.json`、`*failure-evidence.json`。

### 2026-11-27 病例405｜性学观止／MinerU — 多栏教材目录与章节恢复（完整链已验，整书不接受）

- **固定输入**：811页／1019书签，Stage1=9774块、Popo=8268块，含470图、16表，未参与相关规则调试。普通草稿403nav，第17–24章多处并章，EPUB／MD／TeX缺块27／31／83、缺标题1／7／7；QC红灯不冒充结构结论。
- **默认实物**：默认attempt=`3cd1769b5cff4acaa587766bc80e21f8`／readout=`e0a42b21acbd4216956adbf1f6da17ca` completed，383.772秒、127工具／21内联图，SDK totalTokens=21,038,450。恢复印刷目录、第1章章题、第14章性欲倒错及第17–24章独立单元，413nav，缺块降至19／21／72。主Agent已逐条读nav、实际三格式和p41／443／539原页；22 dry／22 apply仅12严格配对，write_audit=false。
- **fresh与无块页**：fresh=`eec5ea506c2c40499c21f03c24faca34`／readout=`8c2480e735a74a4bbaedd15cee06f823` completed，288.948秒、79工具／17图，SDK totalTokens=8,473,515。独立另证第21／22章仍合并、章号、专题框标题、章首题词与封底行缺口。主Agent复核p68／p70段界误并但文字未丢；10个无Popo页均已亲读，新增6页未见误删正文。1471 work／frozen、1469 baseline、489原缓存、3919 archive与PDF保持，fresh零成功书籍写入，最终宿主为空。
- **状态**：默认改善与完整验收链成立，但质量门pending、格式fail、exam／TeX编译未执行；real_loss_total=9中7条为幻觉／自评文本移除、2条为段界差异，比较口径仍false不改0。与文集没有共享新根因，零新增生产规则并停止本批。未改生产代码，未运行或宣称强制测试链全绿，未commit/push。证据 `next-pair-r10/`、`plain-inspection/xingxue-fresh/targeted-product-read.json`。

### 2026-11-27 病例406｜卢麒元文集／MinerU — 长文集默认恢复与fresh持续400（默认改善，独立fresh未完成）

- **固定输入**：2706页／834书签，Stage1=19362块、Popo=15217块。普通草稿365nav，EPUB／MD／TeX缺块4／2／16；toc_entries=0，但p5起31页真实印刷目录已亲读，QC所谓无印刷目录页不可采信。14个无Popo页均逐张读完：13页正文由跨页合块承载且三格式前缀命中，p2706只有页脚，不能把无块页一律判丢。
- **默认失败与恢复**：首次默认=`4a96bcc9e47a47babfaec823b80351c8` 第23步400，恢复=`4ac10fcb11a34132a13eab6930d9ed84` 预检再次400，原始失败及中间态封存。改从原baseline启动同引擎新session，默认-r2=`a0d82a6385af40c4abd4d6bab219e6ce`／readout=`a890833814d84d369f7ccf1b0206e0e0` completed，480.267秒、109工具／26图，SDK totalTokens=14,525,833。恢复31页印刷目录、第三杆子／聊教育2个文章题及3个标题层级，371nav，缺块3／2／15、real_loss=0；9 dry／7 apply仅5严格配对。162 work／frozen、161 baseline、53原缓存、212 archive与PDF保持，最终宿主为空。仍有大量文章未独立成章、年份标记、公式残留、contd及TeX缺口，整书不接受。
- **fresh四次失败**：`0bbab199ecec442b825f25b020685cc0`（第8步，15工具，681,615 tokens）、`9de20d5dc90f4a3f94c9f1168d2024fa`（恢复预检）、`75a77622c55e4e78bc3a670511c60ecf`（新会话第9步，23工具，847,649 tokens）、`9c53766a72a845c7a82835824510bb4d`（新会话恢复预检）均返回 `400 Content Exists Risk`，没有可用answer；两次恢复零工具、零用量记录。失败readout=`d4945753ffb549ad9f4679e3e501e7d7` 与 `next-pair-r10-luqiyuan-fresh-r2-failed-host-audit.json` 仅证明失败现场及默认冻结产物保持：两次r2 attempt零成功书籍写入，162／161／53及212 archive不变、代码指纹一致、最终宿主为空，不是fresh验收报告。
- **停止与所需资源**：默认r2及另一本fresh成功，不宣称额度耗尽。现有运行时仅声明deepseek-flash；官方模型表显示deepseek-v4-pro不支持视觉输入，适配器未声明其它备用文本模型，不能用纯文本检查冒充亲读页图（https://api-docs.deepseek.com/quick_start/pricing/）。当前授权候选池没有其它已核合格新书，不再开fresh-r3、盲换模型或同书细修。需要能正常处理本书且支持视觉输入的BCA文本模型／供应方恢复，或新的已授权、未参与相关规则调试书目；保存证据并标记blocked。
- **共享根因与用量**：xingxue已有643条toc_entries而文集为0，目录机制不同；跨双栏专题框与连续短文章缺少统一、可证不误伤的标题窄守卫；文集13个无块页是合法跨页合块承载，不能新增禁合并规则。故零新增生产规则，不宣称整书或缺陷类收敛。完成的default／fresh SDK用量合计44,037,798 tokens，首次默认失败另3,622,761，文集首次及r2 fresh失败另1,529,264，均非余额或费用。最终机器断言 `next-pair-r10/next-pair-r10-final-acceptance-summary.json` 通过；未改生产代码，未运行或宣称强制测试链全绿，未commit/push。

### 2026-11-27 病例407｜资治通鉴新注＋增广贤文／MinerU — 供应方失败后的换书恢复（普通管线进行中）

- **换书边界**：最近10本授权候选均已用于R6–R10，文集fresh持续400不重复试跑，也不以旧书改名或继续同书细修代替新证据。用户明确“跑不了就换一本”，据此从本机Downloads选择尚未发现调试记录的完整书，Goal恢复active。
- **新书与原件**：资治通鉴新注第1册1003页／0书签，SHA=`dfcb44c6…5c61`；增广贤文162页／266书签，SHA=`4bed23f6…cade`。原件分别只在Downloads，暂存 `inputs/{zizhi,zengguang}.pdf` 的SHA逐一相同，未改库内EPUB或PDF。
- **历史与亲读**：项目Markdown、_regress/output记录与产物文件名未见这两本完整书的规则调试；《秦汉史讲义》引用《增广贤文》不是本输入的调试记录，结论仅限当前可核历史。主Agent亲读26张原页：资治p1–5／8／20／26／100／500／1000–1003，增广p1–6／8／20／80／160–162。前者有卷次、纪年标题与大量随段圈码校注，p1002为印刷977正文末，p1003仅数字化元数据；后者有同页小编号原文／译文／评点、外侧书眉与封底条码，p161为印刷156正文末，p162为封底。0或266书签均不直接当章节真值。
- **当前状态**：登记 `next-pair-r11-intake.json` 与 `candidate-r11/`，两条MinerU普通管线任务 `bash-uzee46u1`／`bash-i4ugo550` 已启动，日志 `next-pair-r11-{zizhi,zengguang}.log`。不做A/B、不改Agent内核、不新增Unlimited调用、不预修baseline。尚无草稿、默认BCA、独立fresh或共享根因结论，零新增生产规则，未运行或宣称强制测试链全绿，未commit/push。
- **增广普通草稿与默认启动**：普通管线后台wall=183.020秒／日志180.6秒，Stage1=1964块、Popo=1675块，162页均有Stage1块、149页有Popo块。QC黄灯、toc_entries=0、missing_real=0；实际227nav、链接有效、0 XML错误，三格式缺块均0、缺标题各7。主Agent逐条读完nav并抽读MD／TeX：前十个编号单元并入首章，十七→+七、七十七→七+七等原字错误已核，多个编号未独立成单元，整书不接受。13个无Popo页均已逐张读完，由1670／1671／1672／1673四个跨页块承载，逐页前缀在EPUB／MD／TeX全部命中，不冒称缺页。证据 `plain-inspection/zengguang-r11/`。默认 `zengguang-default` 已prepare，初次任务 `bash-xa09kkjp` 因主.venv缺deepseek-harness-sdk元数据在模型前退出，未创建attempt，原日志单独保存。现按既有记录复用 `bca-dsh-spike-001/venv`，SDK0.2.1rc2／mcp2.3.0与Node24.22.1／DSH0.2.2-rc.1核验通过，生成 `next-pair-r11-runtime.json` 并以新任务 `bash-48g187kq` 启动同一prepared副本；未安装依赖、未重复prepare或修改baseline。尚无默认／fresh收益，资治普通管线继续。

### 2026-11-27 病例408｜增广贤文／MinerU — 编号角色恢复与整十标题残留（默认改善，fresh复核中）

- **默认实物**：默认attempt=`10ab6ed26bed4a59aa97d2b170f9ffd1`／readout=`b9904d2c293a43369e747a13036214df` completed，后台wall=471.168秒，129工具／44内联图，SDK totalTokens=21,457,314。主Agent逐条读完245nav并抽读MD／TeX：多个小编号单元恢复独立，十七等OCR章号更正，扉页译评者／出版社、封底ISBN／定价和850×1168正文恢复，nav227→245。新增p3地址与p162馆藏标签图已亲读；p3图下沿带邻行残影，不描述成无杂质裁切。
- **自述反证与源字**：模型称“章号全部正确”，实际 `七+七` 仍在三格式，七与整十标题未独立送达，缺标题EPUB／MD8、TeX9，整书不接受。compare real_loss=37的条目均为旧OCR章号被替换，比较口径仍false。原页另证p22“欲求生富贵，须下死功夫”、p74“百行孝当先”、p119“日食三升”都是原字，不能按常见写法误改；证据 `plain-inspection/zengguang-default/targeted-product-read.json`。
- **写入与主机**：34 dry／27 apply仅23严格配对，write_audit=false。36 work／frozen一致，29 baseline、9原缓存、40 archive与PDF不变，49预览、root0／SDK清理、代码指纹一致、最终宿主为空。`next-pair-r11/zengguang-default/host-audit.json`。13个无Popo页仍由四个跨页块承载，未把页界归属当成已修。
- **fresh启动**：独立readonly `zengguang-fresh` 从readout冻结副本prepare，baseline仍为最初普通草稿，携带40 archive／49源预览，任务 `bash-fkeh78gd`。尚无独立fresh结论，不与资治尚未完成的草稿拼共享根因，零新增生产规则，未运行或宣称强制测试链全绿，未commit/push。
- **fresh收尾与根因边界**：fresh attempt=`051cccae2adc4249b6a1bcc29e42b3c4`／readout=`3e62ec7d9a644837b4cf6368ee3aba69` completed，417.406秒、86工具／12图，SDK totalTokens=12,573,288；零成功书籍写入。36 work／frozen与默认一致，29 baseline、9原缓存、40 archive与PDF不变，49源预览保持并新增17只读预览，root0／SDK清理、代码指纹一致、最终宿主为空。独立另证p110→111掩盖、p112→113猪身上、p138→139子弟被运行页眉切断，主Agent已逐页及EPUB DOM／MD／TeX复核；`七+七`与后页重复层级仍未闭合，整书不接受。整十缺题的直接机制为 `_similar` 对连续编号包含判重，真实Popo／代码／EPUB证据在 `round-number-similarity-diagnosis.json`；不采纳fresh泛泛structure_rebuild建议代替根因。当前只有单书候选根因，待资治第二本证据，零新增生产规则。

### 2026-11-27 病例409｜资治通鉴新注／MinerU — 外层超时与原始缓存恢复，性经验史替换（新管线进行中）

- **未完成与保全**：资治整书 `bash-uzee46u1` 在外层3600.342秒超时终止，未形成完整1003页baseline。前五片原始ZIP通过只读 `get_batch` 恢复，未重新提交OCR；`next-pair-r11-zizhi-raw-cache/` 保存ZIP、content_list／MD及SHA，合计6675块、覆盖1–1000页，第二片实际1289块。恢复脚本首次 `ModuleNotFoundError: config` 留档后修正导入路径，非生产代码变更。完整失败日志 `next-pair-r11-zizhi.log` 与 `recovery-summary.json` 保留。
- **替换书**：按用户换书授权，当前配对改为增广贤文＋性经验史，不把资治与替换书拼成同一输入或冒充完成。性经验史144页／17书签，SHA=`1d1aa14a…6bdf` 暂存一致，9张原页已读，含译者前言、页边码和脚注，黄色封底。登记 `next-pair-r11-replacement-intake.json`，独立MinerU任务 `bash-r4h9cp29` 已启动。
- **状态**：替换书草稿、默认BCA、fresh与共享根因均未决定；资治不启动default，整书与缺陷类不收敛。未改生产代码、未运行或宣称强制测试链全绿，未commit/push。
- **性经验史固定草稿与无块页**：普通管线后台405.003秒／日志403.1秒，Stage1=719块、Popo=313块。QC红灯：toc_entries=11、10/11锚定，第一章“我们是‘另一类维多利亚时代的人’”未锚且有1个幻影合成标题。实际17nav／5个正文单元、链接有效、三格式缺块／缺标题均0，但这不能掩盖第一章标题被书名吸收、印刷目录p10 keep=false、书名页p2并入封面排除，整书不接受。13个无Popo页已逐张亲读：p12／22／24／52／54／78／120／122为真实空白；p21／47／87／91／129分别有前页块67／124／200／210／286承载，逐页前缀在Popo与EPUB／MD／TeX全命中，见 `plain-inspection/xingjingshi-r11/no-popo-product-read.json`。默认 `xingjingshi-default` 已prepare并启动，baseline未预修，尚无默认／fresh收益或与增广共享根因，零新增生产规则。

### 2026-11-27 病例410｜性经验史／MinerU — 章题、章内目次与跨页注文（默认改善，fresh复核中）

- **默认实物**：attempt=`4437007e45c845b4ad2428b37735edef`／readout=`d2673e62828c4c008ea17fffa491fd6b` completed，469.810秒、146工具／19图，SDK totalTokens=25,036,008。实际nav17→20，恢复p2书名页、p10印刷目录、第一章章号先导与主标题，以及第二章“一、话语煽动”与第四章“一、目标”的真实节首，章内目次行不再抢占锚点。p2社标与p11章题图已亲读；p143法文版权与p92“一样。”均经原页证实。主Agent逐条读20nav并抽读MD／TeX。
- **注文与源字**：实际27 noteref／27目标、零悬空，未见MathML内noteref污染。p6①对应305–306页，p7①②对应358／359页，跨页绑定方向正确。p74确为空白，英文OCR自评移除；p58另起段清错误contd；compare real_loss=2为合成书名标题与空白页英文自评，口径仍false。
- **写入与主机**：22 dry／27 apply仅16严格配对，write_audit=false，模型“每批均先dry”自述不采信。26 work／frozen、17 baseline、5原缓存、69 archive与PDF不变，23预览，root0／SDK清理、代码指纹一致、最终宿主为空。证据 `plain-inspection/xingjingshi-default/targeted-product-read.json`。
- **剩余与fresh启动**：nav首章只有主标题、缺“第一章”字样，但body／MD／TeX章号顺序正确，属另一显示机制，不能与增广 `_similar` 混作同根。另有5条注文证据、2条contd、exam／TeX未执行，整书不接受。独立readonly `xingjingshi-fresh` 从readout冻结副本启动，携带69 archive／23预览，任务 `bash-4iuvywd2`。尚无fresh结论或共享新根因，未改生产代码、未运行或宣称强制测试链全绿，未commit/push。

### 2026-11-27 病例411｜增广贤文＋性经验史 — 两本完整验收与共享根因判定（R11停止，零新增生产规则）

- **增广完整链**：默认恢复多个小编号单元、十七等OCR章号、扉页和封底来源，nav227→245。fresh=`051cccae2adc4249b6a1bcc29e42b3c4`／readout=`3e62ec7d9a644837b4cf6368ee3aba69` completed，86工具／12图，SDK totalTokens=12,573,288；零成功书籍写入。整十标题缺失去向已定位为 `_similar` 对连续编号的包含判重，三处运行页眉切词经原页与三格式证实，13个无Popo页由四个跨页块承载，整书不接受。
- **性经验史完整链**：默认恢复书名页、印刷目录、第一章与两个真实节首，nav17→20；27 noteref／27目标、零悬空、无MathML污染，跨页①②方向正确。fresh=`7194c5a6c9e7453e9a168de7a4803408`／readout=`d2fa0015a4a241278683bfa5d651bea7` completed，110工具／20图，SDK totalTokens=13,579,118；零成功书籍写入。独立另证（四）失级、同块多①、未绑注文顺序、无号续注加※、拉丁缩写点全角化、首章nav缺章号等，整书不接受。当前14个无Popo页均核，9页真空白、5页跨页承载，前缀全命中。
- **共享判断**：增广 `_similar` 只获一本书的真实代码／Popo／EPUB证据；性经验史的（四）失级、章内目次、heading_attachment显示、注文身份与标点属于不同机制，不能强凑共享修复。两本默认写入均非全部严格配对，比较口径与质量门不粉饰，不宣称通用能力、整书或缺陷类收敛。R11零新增生产规则并停止本批，未运行或宣称AGENTS强制测试链全绿，未commit/push。
- **用量与证据**：完成default／fresh的SDK用量合计72,645,728 tokens，非余额或费用。机器汇总与断言 `next-pair-r11/next-pair-r11-final-acceptance-summary.json` 通过。资治外层超时未形成完整baseline，前五片原始ZIP恢复6675块，不计作完成书目；替换过程不拼接输入、缓存或收益计数。后续只从已授权且未参与相关调试的书目换书，不以旧书改名或同书细修重置收益门。

### 2026-11-27 病例412｜极权主义与文革／MinerU文字层 — 换入短文（普通管线启动，未验收）

- **输入资格**：R11已按零新增规则停止。R12选用《极权主义与文革》26页／0书签，SHA=`80b8df87…7aa1` 暂存一致；项目Markdown、_regress JSON／log／jsonl与产物文件名未见该书自身规则调试记录，限当前可核历史。原PDF只读，未覆盖库内EPUB。
- **原页与边界**：p1思想实验与分层标题，p10情景／角色，p20数字小节与项目符号，p26末段。网页打印短文而非长篇教材，不能单独证明教材类收敛；fitz提取样本有重复行文，原样冻结，未预修baseline。
- **启动**：登记 `next-pair-r12-intake.json`，以同一MinerU的 `--no-ocr` 参数运行 `bash-8r6zof3d`。后续日志实测为 `OCR=自动` 且仍上传并调用MinerU API，故不是本地文字层直读，未证明可避开队列；先前对此参数的本地路径理解有误，已按实际日志纠正。未更换供应商、不调用Unlimited。第二本继续盘点，资治pending不当作可用完成输入，也不以旧书凑对。
- **Stage3失败根因与现场**：管线137.071秒结束，Stage1／2完成，Popo=421块、15个结构单元；`stage3_epub.py:4868` 写EPUB时，ebooklib `_title.text = self.title` 被lxml拒绝：`All strings must be XML compatible: Unicode or ASCII, no NULL bytes or control characters`。原始Popo及structure中确有 `\x00`，含三个部题与两个数字小节标题，证据 `next-pair-r12-jiquan-xml-control-candidates.json`。根目录EPUB只是partial，不是有效成品；没有完整MD／TeX，不伪称固定草稿验收已通过。
- **模型前拒绝与前置恢复**：首次 `jiquan-default`／`bash-yeu5epen` 因失败baseline没有 `epub/*.epub`，于模型前退出，零attempt／零用量。原MinerU清单与Popo各有24个字符串含U+0000，原PDF全26页文字层无非法XML控制字符；p8／p22高清标题页已读。隔离work经 `popo_update` dry→apply仅删除这24块的U+0000，不猜补字母／撇号、不清理其它OCR错误。`structure_rebuild` dry含新增28／删除9／移动11，超范围未apply；Popo正文与标题不从structure.tree取值，保留原树。`render_outputs` dry→apply真实生成三格式，43nav／链接有效／EPUB、OPF、NCX严格解析0错误，MD缺2块待归因，整书不接受。证据 `next-pair-r12/jiquan-control-recovery-summary.json`。
- **默认恢复与状态**：现从明确标记的恢复草稿另起 `jiquan-default-r2`／`bash-8a7q5obs`，原PDF／Stage1／plain失败baseline与冻结副本不变，前置恢复不冒充默认收益。默认与fresh已结束，结果如下。
- **默认实物与写入审计**：attempt=`598f93c4512646c684919031234e4617`／readout=`f3291c64b9134c33af12be011a532312` completed，628.350秒、106工具／15 render_page调用、465,543 tokens。主Agent逐条读64nav及三格式：11个正确编号章、第1页正文回归，410块content、59级、28条contd、2型改变，实际结构与OCR清理改善成立，不宣称全部改写逐字全等。5 dry／30 apply仅1个严格先前同参数配对，模型全合规自述不成立。12 work／frozen一致，12恢复baseline、3原缓存与PDF不变，32 archive，root0／SDK清理、代码指纹一致、最终宿主为空。
- **独立fresh与直接反证**：fresh=`52908ed9ac1142f4a0e0cd9a9a1619a9`／readout=`047c17ebfbcb41a79283f20282587301` completed，307.962秒、324,446 tokens，零成功书籍写入；12 work／frozen与默认一致，12 baseline、3原缓存、32 archive与PDF不变，20源预览保持并新增20只读预览，最终宿主为空。默认 `popo_remove(ids=[1])` 误认后续渲染仍保留书题，实际EPUB正文没有“极权主义与文革”；MD／TeX文档题、元数据和封面像素不抵消。主Agent已直接读p1、chapter_000和真实封面，**真实正文表达缺失，停止该书默认文本修复线，不追加默认回合**。cover.jpg是第1页正文截图，保留／去除待产品决定。
- **原页、三格式与误报边界**：p11确有编号点与加粗引导行，编号缺失和未晋升挂账；p17原区域有正文且由跨页块266在三格式送达，不是空白页，26页均有Popo块。字面**在原页可见，37条提示不能全算加工损伤；独白段合并继续保留。MD报告3个缺题实均存在， `_strip_md_table_syntax` 换 `|` 为空格而needle保留源 `|`，只列检查器候选，未改代码。探索性全文匹配没有正确处理重复偏移文字对象，已在 `plain-inspection/jiquan-default-r12/pdf-comparison-caveat.json` 标为不作验收依据，中间报告保留。
- **共享判断与用量**：质量门pending、exam／TeX编译未执行，整书不接受。default／fresh SDK用量合计789,989 tokens，非余额／费用。只有一本书真实产物，未形成共享新根因，**零新增生产规则并停止本批**；机器汇总 `next-pair-r12/next-pair-r12-final-acceptance-summary.json`。资治1001页只读复核仍pending，最近筛查的brake／性之变／圣殿／马克思经典文本导读／八次危机／中國36問／全球化与国家竞争均有既往调试记录，不能凑对。R12入选书已完成完整链，但连续复核无合格第二本，**Goal blocked而非complete**。资源证据 `next-pair-r12-final-resource-review.json`。需要两本不同版式、完整、无密码、已授权且未参与相关调试的PDF；优先《现代汉语》（黄伯荣、廖序东，完整一册）与《社会研究方法》（艾尔·巴比），备选《艺术的故事》或合法Book of Proof／The Open Logic Text。未改生产代码，未运行或宣称强制链全绿，未commit/push。

### 2026-11-27 病例413｜现代汉语＋社会研究方法（超时后替换为艺术的故事）／MinerU — 两书默认改善与fresh反证（完整链已验，零新增生产规则）

- **输入资格**：用户提供十本新书并明确继续目标，R12资源阻断解除，Goal恢复active。首选《现代汉语（增订四版）下册》271页／5书签与《社会研究方法》410页／398书签，分别暂存为 `inputs/xiandai.pdf`（SHA=`ed8f5330…7860`）与 `inputs/babbie.pdf`（SHA=`944cd722…67df`），与原件SHA一致，原文件未改。两本无密码、抽样页无文字层；项目Markdown只见此前资源建议，_regress命中为旧书正文提及，限当前可核历史，未见两本自身调试记录。
- **原页亲读**：现代汉语p1封面、p5印刷目录、p9第五章语法／第一节、p20／100／200语法与修辞正文、表格及圈码小例，p269补充练习、p270声明、p271基本空白。社会研究方法p1书名、p8丛书序言、p12篇—章—节目录、p20第一章章扉、p200问卷、p400正文，p408／409丛书信息、p410空白。两本版式不同，均非AI摘要或节选，共18张原页已读。
- **启动与边界**：登记 `next-pair-r13-intake.json`、`next-pair-r13-staging.json` 和 `candidate-r13/`。两条MinerU普通管线 `bash-korsf2h0`／`bash-uw2n3w6l` 已启动，输出 `next-pair-r13/plain/`。不发起Unlimited、不改Agent内核、不预修baseline、不并发其余八本。尚无社会研究方法草稿、两书默认／fresh或共享根因，零新增生产规则，未运行或宣称强制链全绿，未commit/push。
- **xiandai固定草稿**：普通管线231.339秒／exit0，Stage1=5582块、Popo=4948块。QC红灯：missing_real=0、131目录条目、100/126锚定、26未锚、123孤儿标题、3章题无目录条目、120个数字编号标题无目录条目。实际102nav与三格式已逐条读取，链接有效、0 XML错误；大量第五／六章正文挤在少数单元，印刷目录keep=false，缺块EPUB3／MD141／TeX51、缺标题0／2／2，待归因。p271无Stage1／Popo块，与已读空白页一致。证据 `plain-inspection/xiandai-r13/`。
- **默认启动**：`xiandai-default` 已从原普通草稿prepare并启动 `bash-qz46le0i`，未预修或注入答案，原PDF／Stage1／baseline保持。babbie尾片19:20:30按既有900秒守卫拆为401–405／406–410，原管线继续，尚无其草稿、两书默认／fresh或共享根因，未改生产代码。
- **xiandai默认实物与写入审计**：attempt=`3732da65d5ca42488dc27929b872c5da`／readout=`9461cabbb1f948cbaaecebf78b666989` completed，760.309秒、241工具／48实际内联图、687,354 tokens。主Agent逐条读134nav及三格式：第五章与各节、第六章恢复，印刷目录送达，nav102→134，后页角色纠正，实际结构收益成立。p4三行出版信息恢复；p2透印、p110文字树及p271空白已核。231 work／frozen一致，230 baseline、76原缓存与PDF不变，617当前归档无既有对照，55预览，root0／SDK清理、代码指纹一致、最终宿主为空。31 dry／30 apply仅25严格先前配对，write_audit=false。
- **剩余反证与fresh启动**：EPUB／MD／TeX缺块0／140／78、缺标题0／1／1。原页例号①②在EPUB成为noteref、MD变成[^4]/[^5]、TeX插入 `\footnote`，是真错误；`内容简介`在EPUB front_02存在但MD／TeX缺失。p59表题和页底均有①，模型“无marker”不采信。结构重建dry新增119／移动298且会误提升约50个问句／展示标题，未apply。独立readonly fresh `bash-6b6a3ci6` 已从冻结副本启动，携带617 archive／55预览，baseline仍为最初普通草稿。xiandai fresh已完成，整书不接受，尚无第二本共享根因或类收敛，未运行或宣称强制链全绿。
- **xiandai fresh收尾与直接反证**：attempt=`10b5f969eef1439db586aa45a0ac754a`／readout=`208f11b363834356bcb53ba1834d550f` completed，309.871秒、77工具／17实际内联图、327,165 tokens；零成功书籍写入。231 work／frozen与默认一致，230 baseline、76原缓存、617 archive与PDF不变，55源预览保持并新增23只读预览，root0／SDK清理、代码指纹一致、最终宿主为空。主Agent核原页：p5有第五章，p6有第六章，而原始Stage1目录块分别从语法／修辞开始，实际front_03两章号均缺且只有4个大目录段。`二、实词`为原页加粗标题但Popo122仍text，EPUB／MD／TeX均未成标题；`内容简介`EPUB有而MD／TeX缺；正文例号在EPUB也误为noteref；三本工作目录均无 `footnote_bindings.json`，实际走 `stage3_epub.py:3708` 旧 `claim_footnotes`（`:3719`裸圈码匹配），不能区分例号与真注号；p59表题与页底有①，fresh仅45/46注文链接。block626的contd=624跨过独立例⑮，不能向后改指。tree 469节点／Popo title 502，但86条提示含不应晋升的问句，66个下级候选也未全数亲证，不能全数当真缺章。
- **单书收益门**：默认与fresh SDK合计1,014,519 tokens，非余额／费用。xiandai完整链已完成，默认结构收益与fresh反证并存，整书不接受，不追加该书默认修复或生产规则。babbie尾片继续原MinerU任务，后续状态如下；尚无共享新根因或类收敛。
- **末页拆分与备选保全**：前400页完成后，401–410尾片先后按既有900秒守卫拆为401–405／406–410、401–403／404–405、401–402／403，最新一次19:50:32；仍是云端排队，尚无整书baseline、默认或fresh，不记完成或内容拒绝，未手工重传或改用Unlimited。备选《艺术的故事》690页／43书签已暂存 `inputs/art.pdf`，SHA=`f9255555…af76` 与原件一致，已读封面、版权、图版、索引，仅作备选未启动OCR。xiandai旧 `claim_footnotes` 根因仍限单书，未改生产代码。
- **babbie超时与缓存恢复**：整书管线外层3600.348秒超时，未形成完整410页baseline。前两片原始ZIP已只读恢复到 `next-pair-r13-babbie-raw-cache/`，覆盖1–400页、2145块，逐ZIP CRC／SHA记录于 `recovery-summary.json`；原PDF不变，未重新提交OCR。原401–410及拆分后的401–405、401–403、401–402均仍pending、error=null，不能计为完成书目或默认baseline。
- **art替换启动**：按既定换书授权，当前配对改为现代汉语＋艺术的故事，不拼接baseline或收益。《艺术的故事》690页／43书签，`inputs/art.pdf` SHA=`f9255555…af76` 与原件一致，已读封面、版权、图版、索引；独立MinerU任务 `bash-3g6s15rh` 已启动，输出 `next-pair-r13/plain/art`。art固定草稿与默认启动见下，尚无默认／fresh或共享根因，零新增生产规则，未运行或宣称强制链全绿。
- **art固定草稿**：普通管线384.028秒／exit0，Stage1=5235块、Popo=3863块，含488图、47图注、3表，无页脚注。QC红灯：40目录条目、38/40锚定、2未锚、2幻影合成标题。实际45nav／链接有效／0 XML错误，第2章并入第1章，印刷目录keep=false；格式缺块EPUB4／MD7／TeX11、缺标题0／1／1，待逐项归因。证据 `plain-inspection/art-r13/`。
- **p214与默认启动**：主Agent读原页为连续正文，Stage1该页确有正文块但Popo未分配，不是空白页。`art-default` 已从原普通草稿prepare并启动 `bash-0katysnc`，未预修、未注入答案，原PDF／Stage1／baseline保持，babbie失败缓存不拼接，尚无默认／fresh收益或共享根因。
- **art默认实物与写入审计**：attempt=`5488c88b2f63480185d7fa9dfd6bed9d`／readout=`0b377ea2e603407c92ad94cc555304b5` completed，418.001秒、120工具／21实际内联图、504,401 tokens。主Agent逐条读46nav及三格式：第2章独立，章号2在章题前，印刷目录恢复，nav45→46，单书结构改善成立。默认16 dry／16 apply仅12严格配对，write_audit=false；1489 work／frozen一致，1484 baseline、494原缓存、1979 archive与PDF不变，21预览，最终宿主为空。p020裁图证实146×108cm，不宣称43处尺寸替换全部已证。
- **p214勘误**：全书唯一无Popo页为p214，但page=213的block768／art:1155跨页合块承载其正文，五个原页关键句在EPUB／MD／TeX全部存在。不是漏文，不虚构恢复块，也不把无块页等同空白页。
- **art fresh直接反证**：attempt=`8442cea29ef1496daff03b8fe39f00f2`／readout=`fdf4dce87a8c45a88421955301d6c3c8` completed，426.268秒、119工具／24图、423,046 tokens；零成功书籍写入，所有work／frozen、baseline、Stage1、archive与PDF保持，21源预览＋24新预览，最终宿主为空。主Agent读原页与三格式：EPUB缺表二两图和表四第一图而MD／TeX有引用；年表长表失真、p10／657边界错位、p664–665误拆补充后页、p16伪标题、p287图注误作标题并混入运行头、p304图注缺失、图内文字／水印入正文及p550／613两处contd误并，整书不接受。p421→422合法续行保留，528条contd未全核，exam／TeX编译未执行。
- **共享根因与收益门**：art p10在baseline已是失真标题，xiandai内容简介是中文前页嵌套标题在MD／TeX导出时丢失；xiandai例号误绑与art书目星号不同根，年表图版缺失也无第二本同型证据。**R13零新增生产规则并停止本批**，不写最小修复、不改Agent内核或生产代码。两书default／fresh SDK合计1,941,966 tokens，非余额／费用。机器汇总与断言 `next-pair-r13/next-pair-r13-final-acceptance-{summary,assertions}.json` 已通过；完整验收链成立不等于整书或缺陷类收敛，未运行或宣称强制链全绿，未commit/push。证据 `plain-inspection/art-fresh-r13/` 与 `next-pair-r13/shared-root-review.json`。

### 2026-11-27 病例414｜机械原理课程设计＋陈阅增普通生物学／MinerU — 默认改善、fresh反证与数学标题窄修（完整链已验，整书不接受）

- **资格与版式**：R13已停止，换用两本已获授权且当前未见自身规则调试的新书。mechanics为101页／86书签、SHA=`5c5ce2f2…ad57`的数字版教材，含公式、工程图与混合表格；biology为554页／197书签、SHA=`7ae3abc4…a845`的扫描双栏教材，含插图、图注、遗传图与三栏索引。暂存与原件SHA一致，均无密码。主Agent读18张原页，覆盖前言、正文、图版、索引、参考文献与封底；登记 `next-pair-r14-intake.json` 和 `candidate-r14/`。
- **启动边界**：两条固定MinerU普通管线 `bash-d9bsg9py`／`bash-tt2tileb` 已启动，输出 `next-pair-r14/plain/`；不发起Unlimited、不预修baseline、不做A/B、不改Agent内核。尚无默认BCA、fresh或共享根因结论，零新增生产规则，未commit/push。
- **mechanics固定草稿**：管线98.674秒／日志96.9秒，Stage1=1319、Popo=1286，含116图、36表、74 equation。QC黄灯：27/27锚定、97孤儿标题、missing_real=0。75nav／0断链／0 XML错误；格式缺块EPUB0／MD0／TeX30、缺标题各3，TeX表格及公式比对差异待归因。p7原页有第1章／概述／1.1／1.1.1／1.1.2，toc6–7 keep=false排除真实章首；p9同字是运行头，不能补章首。101页均有Stage1／Popo块，无无块页。证据 `plain-inspection/mechanics-r14/`。
- **biology固定草稿**：管线486.669秒／日志484.9秒，Stage1=7399、Popo=6734，含807图、45表、5页脚注。QC红灯：25未锚、59空章、missing_real=3。主Agent逐条读159nav及三格式：前5章并入书名单元，第14／21／24／30章等失去独立章界，参考文献与绪论错置末尾；0断链／0 XML错误，格式缺块EPUB12／MD24／TeX83、缺标题7／8／8。554页均有Stage1／Popo块，无无块页；p15章扉和p16正文被toc12–16排除。证据 `plain-inspection/biology-r14/`。
- **默认启动与STREAM_CLOSED**：mechanics默认attempt=`a257cbabe11e4f08ba7d90e61e79f30c` 第69步流提前结束，错误码 `STREAM_CLOSED`，不是内容拒绝或MinerU故障。失败readout=`c1037014936c49b397bc4fa491ca387b`、主机审计与中间状态已保存，root0／SDK清理确认；仅恢复原session一次（`bash-g3uwlr5s`），不重放既有写入、不冒充完整默认。biology默认attempt=`b2e709a9266e419db148f961f07ec4e2` 已启动（`bash-grdz9jyl`），两书baseline都未预修。
- **目录边界根因门槛**：两书toc范围都吞真实正文首页，但biology日志明确 `_fix_front_matter_toc` 扩展到93后由 `_fix_matter_boundaries_by_titles` 收窄到16；mechanics轻量原始front_matter响应未单独落盘，不能唯一归因。共同结果不等于共同最小根因，当前不修改生产规则或测试。证据 `next-pair-r14/toc-boundary-diagnosis.json`，等待默认与fresh结果。
- **mechanics默认与fresh**：首次STREAM_CLOSED恢复为 `43a44a1de40d4eccbcefca53d15425df`／readout=`1b2f917b50254607ab9ac764aee6d46d` completed，恢复359.185秒、92工具／10图、1,033,604 tokens；首次失败350.149秒、84工具／9图、424,157 tokens。实际79nav，目录与第1章恢复，三张表图片兜底；18 dry／19 apply仅12严格配对。768 work／frozen、755 baseline、251原缓存、2533 archive与PDF保持。fresh=`b994fef52a3d467798dccfe5a32e9eaf`／readout=`5f66d21d65fa4cdaa1ba95176403729d` completed，419.681秒、123工具／24图、451,451 tokens，零成功书籍写入，13源预览＋32新预览，最终宿主为空；章题重复、页码图、封底漏行与表格不可检索等仍阻断整书接受。
- **biology默认与fresh**：默认=`b2e709a9266e419db148f961f07ec4e2`／readout=`c716f9d485fc403fa59b2143f1e2731c` completed，294.853秒、52工具／6图、369,803 tokens；目录12–14恢复、p15–16正文回归、馆藏三行插回、幻影图注移除，nav159→160，第1–5章nav仍缺。默认4 dry／5 apply仅2严格配对；2730 work／frozen、2729 baseline、909原缓存、3637 archive与PDF保持。fresh=`cb3e6165a7a8487f93f8fe593eccd4f9`／readout=`5b523ba230424d358daaa4633a0ae3bc` completed，316.670秒、66工具／5图、323,663 tokens，零成功书籍写入，9源预览＋7新预览，最终宿主为空。p148三格式均有思考题，默认缺文自述被实物反驳；镜像伪文字、真实header章题与注文错位继续挂账。
- **共享根因与窄修**：两本真实MD／TeX数学标题重复，`stage3_export.py::_walk` 对无noteref数学标题同时取MathML可见文本与annotation x-tex。新增h_math复用内联token发射，`_tex_math_title_tokens`保留章号间距；纯文本与noteref路径不变。新增5例先3项RED，修后18/18 GREEN；AGENTS 11项＋4相关文件全exit0。三本缓存管线全exit0，Stage1=251／909／9不变；`(slug) (1)`实际导出与对应缓存组成final验收目录，EPUB目标节点单MathML、annotation保留，MD／TeX单份公式。修补点 `stage3_export.py:763-782/1100-1106/1303-1311/1467-1476`，回归 `tests/test_stage3_note_math_channel.py`、`next-pair-r14-validation/`。
- **状态与用量**：通用导出修复成立，非整书或缺陷类收敛；后续仍需至少两本合格新书默认不需同类手工兜底且误伤可控。两本default／fresh SDK合计2,602,678 tokens，非余额／费用。最终汇总 `next-pair-r14/next-pair-r14-final-acceptance-summary.json` 与 `shared-root-review.json`，exam／TeX编译未执行，未commit/push。

### 2026-11-27 病例415｜材料力学I＋诊断学／MinerU — 默认改善、fresh实物纠错（完整链已验，零新增生产规则）

- **资格与版式**：R14已收尾，换用两本已授权且当前未见自身规则调试的新书。材料力学I为414页／104书签、SHA=`96b7220f…d438`的扫描公式教材，含大量上下标；诊断学为626页／227书签、SHA=`5c5198d9…b96d`的文字层与彩页混排医学教材，含表格、编委、数字说明及封底。暂存与原件SHA一致，均无密码。材料力学II旧调试不冒充本输入，结论限当前可核历史。
- **原页与启动**：主Agent读20张原页，覆盖前言、正文、公式、表格、附录和封底，诊断学p624–625为真空白、p626封底在。登记 `next-pair-r15-intake.json` 与 `candidate-r15/`。两条固定MinerU普通管线 `bash-2hat0966`／`bash-dbs8cssb` 已启动，输出 `next-pair-r15/plain/`；不发起Unlimited、不预修baseline、不做A/B、不改Agent内核。尚无默认BCA、fresh或共享根因结论，未commit/push。
- **cailiao1固定草稿与默认启动**：普通管线276.241秒／日志274.5秒，Stage1=5533、Popo=5641，含1101 equation、43页脚注。QC黄灯：97/97锚定、1空章。141nav逐条读完，九章与附录基本齐全，0断链；格式缺块EPUB26／MD27／TeX58、缺标题0／2／2，43个页脚注待处理。p21／23／40原页均为真实注文，p413无Popo但Stage1文本为空，是书签／导航元数据，不是正文缺页。默认attempt=`7528aa4a0599460ebaca10cf1c8586c4` 已启动，原PDF／Stage1／baseline保持。
- **diagnostics固定草稿与默认启动**：普通管线434.055秒／日志432.3秒，Stage1=11948、Popo=10863。QC红灯：54未锚、1幻影、7空章；72nav把大量内容挤在书名单元，格式缺块EPUB29／MD140／TeX273、缺标题50／279／292。六个无Popo页已逐张亲读：p18／19为真实目录，p23／29／105／624／625为空白，无正文漏失证据。`diagnostics-default` 已prepare／启动，原PDF／Stage1／baseline保持。后续fresh与共享根因门槛未变，零新增生产规则。
- **cailiao1默认实物与fresh启动**：默认attempt=`7528aa4a0599460ebaca10cf1c8586c4`／readout=`fcc6681b696e4e75bfcb83d08cd30aee` completed，620.678秒、160工具／19图、373,928 tokens。实际142nav，印刷目录恢复，18条脚注绑定，附录Ⅱ与表6.1图片兜底，§I.5与p3遮挡字修正；p139半角`<`造成正文截断，内容提要／作者简介在MD／TeX缺行，7条无marker注文未链接，整书不接受。默认20 dry／19 apply仅15严格配对；6022 work／frozen一致，6002 baseline、2000原缓存、16027 archive与PDF不变。fresh任务 `bash-pxrgvpp4` 已启动。
- **diagnostics默认实物与fresh启动**：默认attempt=`e04e2f6687bb4f198786d671569e52c3`／readout=`9feddf662910418ba53e2c3901802e03` completed，390.457秒、100工具／15图、426,281 tokens。恢复印刷目录和前三篇，实际44nav，撤回误加目录图；p144续写方向纠正，但大量章节仍降级，27个误标注文、运行头及表格／格式缺口未闭合，整书不接受。默认9 dry／9 apply仅4严格配对；2274 work／frozen一致，2267 baseline、755原缓存、3025 archive与PDF不变。fresh任务 `bash-hzlbnzds` 已启动。两本原PDF／Stage1／baseline保持，未新增生产规则。
- **diagnostics fresh收尾**：attempt=`93d9aa4332144eb4a73181c74a10c1e6`／readout=`dc2e95c1f83f4f179b6b2a66a39e7303` completed，295.990秒、66工具／7图、369,498 tokens，零成功书籍写入。2274 work／frozen一致，2267 baseline、755原缓存、3025 archive与PDF不变，21源预览＋10新预览，最终宿主为空。主Agent直接核p127蓝底章题条、p558病历模板、p5读者反馈与p626 ISBN图：真实章题被header排除，“辅助检查”模板小标题被提成独立篇；前页反馈段与封底定价缺失。p18／19目录由block138跨页承载，内容未丢但粘连；其余无块页为空白。compare real_loss=0不抵消结构失效和来源缺口。默认与fresh SDK合计795,779 tokens，非余额／费用。cailiao1 fresh attempt=`ee88ad3daffd4a57969b668b8b4694e2` 正在运行，尚无共享新根因或类收敛。

- **cailiao1 fresh与主机审计**：attempt=`ee88ad3daffd4a57969b668b8b4694e2`／readout=`70ac4c06416441139d928bccb3f86fce` completed，434.393秒、83工具／13图、210,646 tokens；零成功书籍写入。6022 work／frozen一致，6002 baseline、2000原缓存、16027 archive与PDF不变，20源预览＋15新只读预览，最终宿主为空，current_differences=[]。
- **表6.1实物纠错**：fresh称“整表未进入任何格式”，但主Agent直接读实际图像与三格式证实：默认／fresh EPUB均有 `images/table6_1_p210.png`，MD／TeX各一次引用，两版图像SHA均为 `7db4ad2735c591a1c309fbb357413b513e6a3e9455477adaa67984db430533e6`。剩余仅图片化不可检索，不能写成整表缺失。证据 `plain-inspection/cailiao1-fresh-r15/table6_1-actual-delivery.json`。
- **p139与标题边界**：EPUB chapter_003同段保留不等式，MD第3866行缺比较符并混入裸LaTeX源码，TeX第5135行缺不等式且转义错误；不是EPUB整段丢失，也不把R14 h_math标题修复重复计入本轮。内容提要／作者简介在EPUB有独立标题，MD／TeX无对应独立标题但正文存在，不写成正文全缺。
- **材料剩余**：p2封底下部QR／数字课程网址／ISBN／定价、p3完整书名与出版社未送达；p408为习题答案末页却挂“补充后页”，p413为目录元数据／并入块，不是正文空页；附录I／Ⅰ编号、注文链接、tree旧化与p165续段未闭合，整书不接受。
- **共享根因与收益门**：材料标题／来源／inline数学与诊断的章题header排除、模板小标题误升part不共享最小根因；p2与p5／626来源缺口也未定位到同一数据流。诊断compare real_loss=0不抵消结构失效。两本默认改善成立但整书均不接受，**R15零新增生产规则并停止本批**，不写最小修复、不改生产代码、测试或Agent内核，不追加同书默认修复。default＋fresh SDK合计1,380,353 tokens，非余额／费用。最终机器汇总与断言 `next-pair-r15/next-pair-r15-final-acceptance-summary.json`、`next-pair-r15-final-acceptance-assertions.json`；共享判断 `shared-root-review.json`，三格式直接证据 `plain-inspection/{cailiao1,diagnostics}-fresh-r15/targeted-product-read.json`。本轮未运行或宣称AGENTS强制链全绿，exam／TeX编译未执行，后续换合格新书，Goal保持active，未commit/push。


### 2026-11-27 病例416｜生理学＋人体寄生虫学／MinerU — R16新批（固定普通管线启动）

- **资格与版式**：R15已收尾，换用两本已授权且当前未见自身相关规则调试的新书。《生理学》450页／303书签，SHA=`63675d737616aeffd6732afd94bd6b53483ff00f45186ccfb0d158374d3b2661`，正文有文字层，含章—节—条目录、英文术语、推荐阅读、双栏索引和带定价封底；《人体寄生虫学》323页／0书签，SHA=`77edd293ebc3c6351ec2a4852e9dfe219a7f8bd2944b16f45fe23a35be030722`，主要为扫描页，含篇—章—条目录、彩图、附录药物表和封底。暂存与原件SHA一致、无密码，旧候选清单与其他书正文提及不算本输入调试。
- **原页与启动**：主Agent已读封面、目录、正文、推荐阅读、索引、附录彩图和封底，登记 `next-pair-r16-intake.json`、`next-pair-r16-candidate-metadata.json` 与 `candidate-r16/`。系统解剖学只留备选。两条固定MinerU普通管线 `bash-2szfqn35`／`bash-n5dtawzr` 已启动，输出 `next-pair-r16/plain/`；不发起Unlimited、不预修baseline、不做A/B、不改Agent内核。尚无草稿、默认／fresh或共享新根因结论，零新增生产规则，未commit/push。

- **启动故障与原粒子进程**：初次两管线包装器均在GBK stdout打印U+FFFD时失败，非MinerU或书文失败；`PYTHONUTF8=1`无书籍写入探针通过。原粒子进程继续生成三格式，未终止或重复上传，原退出码不可知；watcher初始化waiting的问题单独保留，当前匹配管线为空。证据 `next-pair-r16-startup-failures.json`、`next-pair-r16-plain-completion-audit.json`。
- **shengli固定草稿**：Stage1=6226、Popo=5240，450页均有块。QC红灯：3未锚、1幻影、7空章。主Agent读完全部289nav及MD／TeX样本：十三章挤在书名单元，p36第二章为title level1／source_label=header，p24／76／158章首同型，p23另有目录幻影第一章；p16–22印刷目录keep=false。格式缺块EPUB7／MD54／TeX76、缺题31／24／31，0断链不抵消结构失败。
- **parasite固定草稿**：Stage1=5244、Popo=4256，323页均有块。QC红灯：47未锚、7非空块缺失、29重复题。主Agent读完全部83nav及MD／TeX样本：前十章及第十五章线虫／第十六章猪巨吻棘头虫未正常独立；p219完整章题为title但header，p20第一章引言却是text未晋升，不是同一路径。p14–18目录keep=false，格式缺块11／38／68、缺题47／6／6；p223／259另有英文图形自评候选。
- **默认启动**：直接证据 `plain-inspection/{shengli,parasite}-r16/baseline-targeted-read.json`。默认 `bash-tzqo00wl`／`bash-7e5g0yyi` 已从原baseline启动，未预修或注入答案。尚无默认／fresh收益或共享新根因，零新增生产规则，未commit/push。

- **parasite默认实物与写入审计**：attempt=`6aa58a8a417a410297efb2f598d29bba`／readout=`31c919794e7d4a4f9abd80d23337919a` completed，251.516秒、57工具／4图、372,827 SDK tokens。恢复印刷目录83→84nav；p167→168跨页同句经主Agent原页核实，contd1883悬空改为1884有效。5 dry／3 apply仅2严格配对；1575 work／frozen、1574 baseline、524原缓存、1048 archive与PDF不变，宿主为空。前十章及第十五／十六章未恢复，缺题47／6／6，整书不接受；两处英文自评仍在Popo，不记清理收益。逐步usage误算已恢复每turn最后usage口径。
- **parasite fresh启动**：attempt=`a06a37c845574ee59af465c37098054b` 从readout冻结副本prepare，显式baseline=最初plain，携带1048 archive／5源预览并逐文件SHA一致；readonly任务 `bash-kcjq383a` 已启动。直接证据 `plain-inspection/parasite-default-r16/targeted-product-read.json`。shengli默认继续，零新增生产规则，未commit/push。

- **两份fresh与保护边界**：shengli fresh=`0d880cec56d54411ba56c5f12097564a`／readout=`6958acb2d2654bbb8f56b58fdc709c6b` completed，254.276秒、63工具／11图、339,736 tokens；parasite fresh=`a06a37c845574ee59af465c37098054b`／readout=`39ee0f7ce11d498bbb4e6f5cc76cbb8f` completed，402.185秒、128工具／24图、428,704 tokens。均零成功书籍写入，work／frozen、baseline、Stage1、archive与PDF一致，最终宿主为空；分别新增15／36个只读预览。
- **fresh直接反证**：shengli的13个章题是合成 `bca_insert_text` 块，原source_id／bbox身份损失；p22目录正文漏识别、p5反馈段与p450定价缺失，数学压平、MD前页粘连、real_loss=3仍在。parasite多章未恢复，附录五表注仅EPUB缺失、p319索引错分、p323系列说明缺失、彩图碎裂、图注插句、拉丁全角化与\\~泄漏，整书不接受。两处英文自评仍在Popo，未记默认清理收益。
- **共享根因与修补点**：两本原始Popo的 `_anchored=true` title均被 `stage3_epub.py:_render_popo_body` 的 `source_label != "header"` 过滤；`stage3_export.py`复用同函数。shengli:342第二章与parasite:3005第十六章的原页、source_id、三格式及代码路径一致。仅允许 `type=title && _anchored is True` 越过header过滤，普通header、非title、无标记或假／非布尔标记不动作；原注释同步例外。修改 `stage3_epub.py` 与 `tests/test_stage3_export.py`，不改内核、不整树重建、不全局恢复header。
- **RED→GREEN**：两项真实形态因过滤返回0单元先失败，修后目标文件102项全绿；普通header负例保持排除。章题位于unit.title，不要求parts重复；TeX章号 `\hspace{0.45em}` 按既有输出合同断言，未改生产代码迎合错误断言。AGENTS 11项＋4相关文件共15项全exit0，证据 `next-pair-r16-validation/summary.json`。
- **真书回归与状态**：shengli／parasite／zengguang缓存管线全exit0，耗时72.3／59.5／24.5秒，Stage1=515／524／9逐文件不变；实际交付在各自work，与final一致。目标第二章／第十六章按原source_id／_anchored在EPUB／MD／TeX送达，其他锚定标题亦恢复；三本compare real_loss均0，zengguang无锚定header触发豁免。`next-pair-r16-validation/real-books/targeted-real-book-audit.json`。**这是一项通用渲染修复，不是整书或缺陷类收敛**；合成标题身份、来源缺口、数学、图版、表格与写入审计保持开放，后续仍需至少两本合格新书证明默认不再同类手工兜底。default＋fresh SDK合计1,763,719 tokens，非余额／费用；Goal保持active，未commit/push。


### 2026-11-27 病例417｜系统解剖学／MinerU — R17单书启动（第二本资格待补齐）

- **资源盘点**：学术祛魅、金陵十三钗、数学分析、枪炮、朱镕基传等均有既往调试，不冒充新留出；资治1001单页与babbie尾片经 `get_batch` 只读复核仍全部pending，不完整缓存不得拼成baseline。当前仅《系统解剖学》450页／414书签确认合格，SHA=`5f418507eb80ec75f97eb6a44041d5e8365f832c5713ef529c977e168e7b136b`，暂存与原件一致、无密码，当前未见自身相关调试。证据 `next-pair-r17-resource-review.json`、`next-pair-r17-tail-status.json`。
- **原页与启动**：主Agent读封面、书名页、p16印刷目录、p100／225／300解剖图版与正文、p433／434双栏索引、p448／449真空白和p450封底定价。固定MinerU普通管线 `bash-1e5rt0fq` 已启动，输出 `next-pair-r17/plain/`，不发起Unlimited、不预修baseline。可先完成单书完整链，但仍需另一本完整、无密码、已授权且未参与调试的PDF形成新配对。尚无草稿、默认／fresh或共享根因，零新增生产规则，未commit/push。

- **anatomy固定草稿与默认无需兜底证据**：普通管线exit0／245.657秒，Stage1=5323、Popo=4636。QC红灯为9个本章数字资源伪章／10空章，anchor_hit=257/257；176nav逐条读完，0断链，格式缺块2／10／36、缺题均9。p33第一章运动系统 `anatomy:279` 为header／title level1／_anchored=true，已直接在EPUB chapter_002、MD第395行和TeX第485行出现，未经BCA手工补回，R16过滤修复在一本合格新书的默认流程有效；仍需第二本合格新书才满足类收敛标准。
- **无块页与剩余**：p11只有淡色背景，p27／445–449真空白；p447首次预览存储错误后已由原PDF重建并亲读，均非漏失正文。p444为索引末页却归补充后页；p16–27目录keep=false，数字资源伪章、p2／450系列说明和TeX表格边界未闭合。直接证据 `plain-inspection/anatomy-r17/baseline-targeted-read.json`。默认已从原baseline启动，pair尚不完整，零新增生产规则，未commit/push。

- **anatomy默认实物与写入审计**：attempt=`42f4b904c05f4e5398058c211367a623`／readout=`79e64ffef4414f2294a2f411f25db8c0` completed，377.614秒、95工具／17图、447,218 tokens。恢复目录176→177nav、9个数字资源伪章清理、封底署名与定价、扉页裁图，缺题9→0；索引裁图送达但p439与跨页文字重复，不计收益；p42正文误标注文纠正。主Agent亲读p2四行裁图、p439／p441左栏及MD／TeX引用。11 dry／18 apply仅8严格配对；1986 work／frozen、1973 baseline、657原缓存、3956 archive与PDF不变，宿主为空。
- **剩余与fresh启动**：真实章题244在正文230之后，章首归属仍未闭合；QR附属标签、p5反馈段、p450横幅、TeX表格和跨图续写未闭合，整书不接受。“李蹼→李骥”因footer一致性回退，未计源字纠正。fresh `bash-uoj76ug2` 已从冻结副本启动，携带3956 archive／19预览，baseline仍为最初plain；pair尚不完整，零新增生产规则，未commit/push。

- **anatomy fresh与直接反证**：attempt=`e529ef67f0f8420ab3c0c8b5ca60122b`／readout=`a1f7dc76a05c4ddfbab18edf20e3c349` completed，551.914秒、165工具／22图、526,770 tokens；零成功书籍写入。1986 work／frozen、1973 baseline、657原缓存、3956 archive与PDF一致，19源预览＋27新预览，最终宿主为空。主Agent直接确认p419才是索引起点，p438块4530已含左栏文字，EPUB／MD／TeX又引用index_p439_left.png，实际重复，撤销默认该项收益；p5反馈正文和p450横幅未送达，真实章题晚于正文，整书不接受。
- **默认改善与类边界**：第一章header／_anchored=true已在默认草稿直接送达，是一本合格新书无需同类兜底证据，仍需第二本才可判类收敛。默认目录、伪章清理、封底署名与定价、p2裁图和p42正文角色为单书改善，compare real_loss=0；但章首页块序、后页角色、QR附属标签、TeX表格和续写仍未闭合。
- **资源阻断与状态**：default＋fresh SDK合计973,988 tokens，非余额／费用。只有anatomy一本合格新书，未形成共享新根因，**零新增生产规则并停止本批**；第二本合格PDF仍缺失，资治／社会研究方法尾片pending不能拼成baseline。**Goal blocked而非complete**，需要另一本完整、无密码、已授权且未参与相关调试的PDF，可选合法Book of Proof／The Open Logic Text或未调试中文教材／社科书。最终汇总 `next-pair-r17/next-pair-r17-final-acceptance-summary.json`、共享判断 `shared-root-review.json` 与 `next-pair-r17-resource-review.json`；未改生产代码、未运行或宣称强制链全绿，未commit/push。

### 2026-11-28 病例418｜活着＋The Concise Human Body Book／MinerU — R18首批完整链与零新增规则

- **输入与固定草稿**：用户提供十本新书，首批选《活着》213页／0书签与DK人体书322页／108书签，暂存与原件SHA一致、无密码，当前可核历史未见自身规则调试。主Agent读34张原页；活着普通管线exit0／213.9秒、Stage1=2654／Popo=2185／QC0，DK exit0／283.7秒、Stage1=4735／Popo=4448／QC1。原PDF、Stage1和baseline保留，未调用Unlimited、不做A/B、不改Agent内核。
- **默认实物**：bodybook attempt=`4d090d30dd914ad981cf8c64990accd7`／readout=`94af9c8ef34b49c3861f3d4908d596f1` completed，460.134秒、90工具，恢复印刷目录、JOINTS／URINARY DISORDERS、BRAIN原块与数字表达；15 dry／11 apply仅9严格先前配对。huozhe attempt=`84205c46589d4a8a9b207b76262b04c1`／readout=`4088adea5cf4427cb06aa8a5bae018ab` completed，833.285秒、185工具，清理正文“余华作品”页脚污染、恢复p21目录与局部数字／contd；18 dry／28 apply仅12严格先前配对。两次主.venv缺SDK的模型前失败均保留，复用既有bca-dsh环境恢复，未装依赖或重prepare，未创建失败attempt。
- **独立fresh**：bodybook fresh=`af679ea0d37c456492678628abbb4df3`／readout=`2f77564fa3034f02882fa94ce0d3f537` completed，367.666秒、121工具，零成功写入；2100 work／frozen／default一致，2099 baseline、699原缓存、2797 archive与PDF不变，20源预览＋15新预览，宿主为空。huozhe fresh=`c4397d1588ff450a8d6fc015a2f39660`／readout=`97a0092a85d44d5b8ea322754bb6adcb` completed，302.702秒、92工具，零成功写入；18 work／frozen／default一致，14 baseline、4原缓存、55 archive与PDF不变，25源预览＋29新预览，宿主为空。两本67启动代码指纹一致，当前无差异。
- **亲读与反证**：bodybook仍有约40目录条目未承载、幽灵章与错题、9个header图注缺失；主Agent直接读p69两行生成伪文字及MD／TeX对应行，p194图注原图、p306／307标题条、p200黑底主图，确认p200是漏识别而非简单碎图并集，p50独立多图不得盲并。huozhe仍有p4／p14／p212运行页脚，原图均为“活着｜”；CIP原页为①I247.5而非①1247.5，fresh建议未执行。两本EPUB／MD／TeX实际目标段均亲读，TeX未编译，exam未执行。
- **根因与停止**：两本印刷目录keep=false均由默认structure_set恢复，是既有能力共享收益，不是新根因。页脚回退与header图注缺失、跨页句与旋转页列序、主图漏识别与多图角色都不共享最小修复，**零新增生产规则并停止首批，不在同书堆修或新增块重排／Agent内核**。整书与缺陷类不收敛，Goal继续active，下一批nce3＋linear。
- **用量与证据**：default＋fresh SDK全消息合计76,503,587 tokens（input1,267,361／output325,122／cacheRead74,911,104，命中约98.34%，非余额或实际账单）。最终汇总 `next-pair-r18/next-pair-r18-first-pair-final-summary.json`、`next-pair-r18-first-pair-final-assertions.json`（20项全过）、共享判断 `shared-root-review.json`、两份fresh `targeted-product-read.json` 与host／usage审计；未改生产代码，未运行或宣称本轮AGENTS强制测试链全绿，未commit/push。

### 2026-11-28 病例419｜新概念英语3教材全解／MinerU — R18第二批单书完整链（pair未闭合）

- **固定草稿与导航反证**：普通管线exit0／313.1秒，Stage1=4422、Popo=3938、398 nav，QC黄灯14空章／3重复标题。主Agent读全398 nav，Lesson 35在原p168与Popo id2407均为title level1，却在nav由34跳36，证明结构送达缺失而非缺课；英文句末中文句号和262待锚注文只作候选，不改规则。
- **默认实物**：attempt=`18147fb527ca4b1ebb3acba07797616f`／readout=`6db90bbc087847bc87edee83414048f7` completed，380.116秒、87工具，SDK全消息21,030,770 tokens。实际恢复160个误标page_footnote正文块、36个透印伪文字清理、恢复印刷目录与Lesson 35。11 apply全有严格先前dry。525 work／frozen、524 baseline、174原缓存与PDF不变，698 archive＋15预览，宿主为空。
- **独立fresh与剩余**：fresh=`fc5a7226abe94c758f52e62959267402`／readout=`b8e1aab2a10b498a990cd4ac4e381fea` completed，381.271秒、91工具、9,648,984 tokens，零成功写入；15源预览＋26新预览，67启动指纹一致、当前无差异、宿主为空。fresh另证95编号正文错位、56节标题角色、p2责任编辑／封面设计／ISBN条码、目录部分页码和9条版权contd，整书不接受。主Agent直接核p2原图、p11节标题／表头与p48徽标，Lesson 35确已恢复，不能因模型未点名而漏计。
- **根因与边界**：95个编号正文块被现有编号注文保护拒绝改型，保持不动作，不删块或改source_label绕过。linear 401–408尾片仍pending，pair不完整，不能形成共享新根因，**零新增生产规则**；单书停止细修但继续其他书，不拖住整轮。default＋fresh SDK合计30,679,754 tokens，命中约97.34%，非余额或实际账单。
- **证据**：`next-pair-r18-nce3-final-summary.json`、`next-pair-r18-nce3-final-assertions.json`（16项全过）、`plain-inspection/nce3-fresh-r18/targeted-product-read.json`、host／usage／startup-code审计。未改生产代码，未运行或宣称本轮强制链全绿，exam／TeX未执行，未commit/push。


### 2026-11-28 病例420｜Little Women／MinerU — 章号吞并、诗节与落款缺口（默认改善，fresh反证，整书不接受）

- **固定输入与默认收益**：526页英文小说，普通管线exit0／394.0秒，Stage1=4205、Popo=4020、101 nav。默认attempt=`eb893a48e9da47fabaf425a8773d20a4`／readout=`17afd8737ed4415e898980c393d9b5ca` completed，678.393秒、151工具，恢复7个正文块、p5–7目录、p523–526补充后页、4处代码围栏、3条contd及p4/p526 QR裁图，32个误标短行恢复text，误加p194图撤回。21 dry／15 apply仅13严格先前配对。
- **独立fresh与直接反证**：fresh=`ffed6e26d50f4efc859b9d27095b3847`／readout=`2152f44139714d1aa2bcf3515709136c` completed，438.358秒、147工具，零成功书籍写入。21 work／frozen／default一致，11 baseline、3原缓存、15 archive与PDF不变，30源预览＋25新预览，67启动指纹一致，宿主为空。主Agent直接读p117原图和Stage1 idx968 footer，首节诗不在Popo，EPUB／MD／TeX均从A LAMENT跳到The little grave；p195落款id1616虽为text但source_label=header，三格式均缺。p2/p524二维码、PART 2降级、目录末行、连字符与书信段界未闭合，整书不接受。
- **根因归属与用量**：id1815/2584/3457仍为title level1，`_similar` 把CHAPTER TWENTY/THIRTY/FORTY当成下一章的重复前缀，转入病例422的共享窄修；其他缺失不由该修复闭合。default＋fresh SDK合计45,462,775 tokens（命中约98.53%，非余额／费用）。直接证据 `plain-inspection/littlewomen-fresh-r18/targeted-product-read.json` 与fresh host／usage审计。

### 2026-11-28 病例421｜古文观止译注（上）／MinerU — 目录恢复与卷级错位（默认改善，整书不接受）

- **默认实物**：621页上册，普通管线exit0／563.1秒，Stage1=7354、Popo=6263。默认attempt=`85ed3b4c2b3345b28bf77cd8f8bd4145`／readout=`e73928e768b8476b8665e6f6c07c6055` completed，808.942秒、146工具，恢复11–20印刷目录、卷六、p4开本与p106 contd。原页600dpi标题图证实曾子易箦、颜臅说齐王是OCR纠错，不是内容损失。25 dry／23 apply仅15严格先前配对，质量门pending、格式fail。
- **fresh与主Agent实读**：fresh=`9f302ee236a14b6997fc30b32a621543`／readout=`a99700746bc34a48b5177096ead2614e` completed，331.519秒、80工具，零成功书籍写入。18 work／frozen／default一致，14 baseline、4原缓存、38 archive与PDF不变，24源预览＋13新预览，宿主为空。125条nav全读：6个可见卷题落在本卷首篇题解后，卷四整卷标题缺失，篇目错挂；p338→339续句被卷五切开，p3丛书名独立行未以文字送达，注文类型／binding、TeX编号与末尾残片未闭合。343个TeX missing候选不冒称全部真实丢字，实际脚注插入与编号问题已逐段读。原PDF仅上册，92个未锚候选主要是下册目录，不能算真实缺章。
- **根因与用量**：卷级树绑定／块序与littlewomen `_similar` 不是同一最小根因，未为本书改生产规则。default＋fresh SDK合计37,982,898 tokens（命中约97.98%，非余额／费用）。整书不接受，证据 `plain-inspection/guwen-fresh-r18/targeted-product-read.json`、`guwen-default-r18/` 与两份审计。

### 2026-11-28 病例422｜增广贤文＋Little Women／渲染层 — 连续章号包含判重共享窄修（通用能力，非类收敛）

- **共享根因**：R11增广的真实Popo／EPUB与R18 Little Women的真实Popo／三格式均证明 `stage3_epub.py::_render_popo_body::_similar` 将互为包含的相邻标题判重：二十等被二十一吞掉，CHAPTER TWENTY/THIRTY/FORTY分别被TWENTY-ONE/THIRTY-ONE/FORTY-ONE吞掉。NCE与guwen不属于该最小机制，不用于凑数。
- **最小修补**：`stage3_epub.py:3704-3741` 新增 `_chapter_number`，只在两侧均可识别章号且不同的时候提前返回False；同章号、完全同名、无法识别和标点近似保持旧逻辑，不改tree、块序或Agent内核。`tests/test_stage3_export.py` 新增中文、英文目标及同章号／标点近似负例。
- **RED→GREEN与强制链**：两本真实块先重放只剩二十一／CHAPTER TWENTY-ONE；目标测试先2项RED，修后106项GREEN。AGENTS 11项全部exit0，证据 `next-pair-r18/similarity-fix/{red-real-samples,green-real-samples}.json`、`red-tests-corrected.log`、`green-tests.log`、`validation/summary.json`。
- **真书回归**：zengguang／littlewomen／nce3 skip-mineru缓存管线全exit0，最终交付 `<slug> (1)` 而非暂存旧副本；原baseline与9／3／174个Stage1文件不变。增广nav 227→234恢复7个整十标题，real_loss=0；Little Women nav 101→104恢复20/30/40章，21/31/41各自独立，EPUB／MD／TeX章首亲读；NCE real_loss=0、标题集合不变，Lesson 35不计本修复收益。三份nav逐条读、链接零断链。四十等Stage 2 text降级不在此渲染修复范围，Little Women仍有1条生成标签差异不伪写0。证据 `similarity-fix/real-books/targeted-real-book-audit.json` 与 `next-pair-r18/shared-root-review.json`。
- **状态**：这是一个通用判重修复，**不是整书通过或缺陷类收敛**；仍需后续至少两本合格新书默认不再需要同类手工兜底且误伤可控。第三批32项最终断言通过，其他卷级、header、注文、图片和contd问题不追加同书细修，停止本批并换书。exam／TeX编译未执行，未commit/push。


### 2026-11-28 病例423｜计算机网络（第7版）／MinerU — 第1章标题链恢复与来源缺口（默认改善，fresh反证，整书不接受）

- **固定草稿与默认实物**：464页工科教材，普通管线exit0／573.9秒，Stage1=6285、Popo=6063、234 nav。默认attempt=`79078592e7a54736ae163e50e733b72c`／readout=`42969a18ec52437e9365f2983052570a` completed，423.617秒、95工具，恢复16个第1章标题块及层级、p4–10目录，nav234→250；15个枚举正文恢复text，19个标题层级／角色修正，p31重复分片清理。12 dry／12 apply仅8严格先前配对；比较器11条差异为生成书名题与重复分片，不伪写0。
- **fresh与直接证据**：fresh=`f9c56e882f4d45d794cc711098ac2d54`／readout=`09207381448b43c99a3240033b80c7c6` completed，316.204秒，零成功书籍写入。1390 work／frozen／default一致，1388 baseline、462原缓存、2773 archive与PDF不变，19源预览＋16新预览，宿主为空。主Agent读全250 nav及MD／TeX：p208的212.56.134.0/24三格式均缺，p317两行SNMP十六进制均缺，图A-9图注仅EPUB缺失；代码围栏、\\-／\\~与※残段仍在。168未绑marker、116未引用注文、24个节内小标题、附录分组、tree和contd未闭合，整书不接受。
- **写入、用量与根因边界**：default→fresh stage3差异来自第三批共享窄修，当前fresh代码无差异，不伪称同指纹或A/B。default＋fresh SDK合计37,473,828 tokens，非余额／费用。第1章恢复是单书实物收益，header／注文／转义没有形成可安全窄修的共享新根因，本批零新增生产规则。证据 `plain-inspection/network-fresh-r18/targeted-product-read.json`、host／usage审计与 `next-pair-r18-fourth-pair-final-assertions.json`。

### 2026-11-28 病例424｜万历十五年／MinerU — ③4导出阻断与26个header缺口（默认局部改善，三格式未完成）

- **普通导出根因**：普通管线EPUB完成但MD／TeX报 `invalid literal for int() with base 10: '③4'`。隔离副本完整traceback定位 `bca/footnote_tools.py:249 _marker_key`，OCR把两位数圈码拆成③4；多个BCA工具也同错。只有本书真实证据，按门槛不修改生产规则，原PDF／Stage1／baseline保持。
- **默认局部收益**：默认attempt=`1d7246c0f03b4c73819f19cf6dda4438`／readout=`1eb9c95dd46d4e58a4d893df9f1a3d2b` completed，440.612秒、96工具。目录改为17页keep=true且18页章首不被吞，新增front_06；p6 idx37/38两行出版信息实际回到EPUB。13 dry／5 apply仅3严格先前配对，比较real_loss=0只表示未丢基线已有文字，不能抵消26个基线header缺口。
- **fresh与失败边界**：fresh=`f71d02bb921a43bb8f1fd2122b5794b2`／readout=`982f74e81cf343be8388fdc6b824a8af` completed，387.897秒，零成功书籍写入。42 work／frozen／default一致，42 baseline、36原缓存、4 archive与PDF不变，15源预览＋36新预览，宿主为空。26个正文／注文header块缺失、书眉污染、章级／附录错位仍在；p2条码图、p3社标、p7书法、p278来源行及p283未闭合，MD／TeX不存在，**不标三格式完整验收链**。p236由p235 id1945完整承载，先前漏文判断纠正；p2 ISBN来自p4 CIP，不能冒充p2条码图。default＋fresh SDK合计22,345,259 tokens，非余额／费用。
- **状态**：停止反复重试，不全局恢复header、不改写正文绕过③4，后续换openlogic／chemistry继续。最终35项断言只证明验收／失败证据完整，非整书或类收敛。证据 `plain-inspection/wanli-fresh-r18/targeted-product-read.json`、`wanli-export-diagnosis/reproduction.json`、`fourth-pair-root-review.json`，exam／TeX未执行，未commit/push。


### 2026-11-28 病例425｜The Open Logic Text＋Chemistry 2e／渲染层 — 源文本与图注alt未转义（共享窄修，非类收敛）

- **现象**：两本默认／fresh的EPUB链接检查均valid，但主Agent严格XML解析各有一处失败：Open Logic `chapter_018.xhtml` 的正文 `m<n` 被解析成标签，Chemistry `chapter_013.xhtml` 的Figure 16.3图注英文双引号截断 `alt`。QC／链接valid不能替代真实产物亲读。
- **根因链**：`stage3_epub.py::_render_popo_body` 的 `convert` 只处理上标与标点，不把源字符转义为XML文本节点；图片和表格图片的 `alt` 直接拼接原始图注。两本真实产物证明同一输出函数的文本与属性边界，不是OCR源字问题。
- **修补**：`stage3_epub.py:3376-3385` 新增 `_escape_popo_text`，`:3626-3630` 转义普通源文本，`:4144`、`:4204` 转义alt；只保留既有sup/sub及精确 `mineru-algorithm` 容器，未知HTML不全局放行。首版把合法算法容器也转义，真实回归发现后收窄，不全局恢复HTML，不改OCR、章节、页眉、tree或Agent内核。
- **回归**：`next-pair-r18-xml-escape-red2.log` 三项真实正反例先RED，`next-pair-r18-xml-escape-code-container-red.log` 算法容器再RED；修后110项导出测试GREEN，AGENTS 11项＋ `test_stage3_image_render.py`、`test_stage3_render_consistency.py` 全exit0。openlogic／chemistry／nce3缓存管线最终 `(2)` 严格XML全0、目标文字与算法容器保留、NCE Lesson 35且real_loss=0；原始PDF、Stage1、baseline不变，最终交付逐SHA一致。主Agent完整阅读三份nav、目标EPUB与MD／TeX，证据 `next-pair-r18/xml-escape-validation/`。
- **状态**：**通用XML输出窄能力完成本轮实物验证，不是整书或缺陷类收敛**。默认openlogic恢复书名页、部分目次、1.2与46条注绑定，chemistry恢复印刷目录；独立fresh均零成功书籍写入且早于本修复。整书均不接受，default＋fresh全消息34,793,542 tokens，非余额或账单。60项最终断言 `next-pair-r18-fifth-pair-final-assertions.json` 全过，汇总 `next-pair-r18-fifth-pair-final-summary.json`。未commit/push。

### 2026-11-28 病例426｜R18第五批回归边界 — Stage 2漏块、既有MD/TeX损伤与索引误报（挂账，不扩大修复）

- **现象**：XML修复后的真实回归比较器仍有Open Logic 3条与Chemistry 8条差异；fresh另报索引空框、脚注和章节／页眉问题。
- **根因链与分诊**：openlogic:638的真实4.4标题在原p64和Stage1存在、plain Popo为title，但最终Popo无该source_id，属于渲染前的独立漏块；32.5与32.9在最终Popo／EPUB中保留同文大写标题，不是正文缺失。Chemistry的“前言”及七个中文附录名是生成标签换为英文来源标题，实际正文均在。Open Logic MD／TeX的 `length m<n` 错拼在plain和最终都存在，是既有导出器损伤，不是本修复引入，也没有第二本同根证据。Chemistry fresh声称索引缺失，但 `sublimation`、`subshell` 等抽样条目已实际存在于EPUB／MD／TeX；空识别框不等于缺文。p241脚注则确为原页和Stage1存在、Popo与三格式未送达的独立来源缺口。
- **修补点**：仅为上述独立 `4.4` 漏块、MD／TeX旧损伤、p241及其他章节／页眉／来源问题登记，**未增加生产规则**。未改计数口径、删反例、全局恢复header或用XML修复冒充这些问题的修复。证据 `xml-escape-validation/real-books/openlogic/{stage2-title-loss,md-tex-existing-boundary}.json`、`plain-inspection/chemistry-fresh-r18/targeted-product-read.json`。
- **状态**：停止本批和同书细修。最终60项机器断言证明验收链与边界，不证明整书或缺陷类收敛；两本英文回归QC exit1，NCE QC exit0也不提升为整书通过。linear仍无完整baseline，未换引擎或拼接，exam／TeX编译未执行，未commit/push。


### 2026-11-28 病例427｜R18授权书目用尽 — 新一轮输入资源挂账（非缺陷类收敛）

- **现象**：R18明确授权的十本已经全部使用，8本完成三格式验收，wanli缺MD／TeX，linear仍无完整baseline。Downloads中的 `Innocent Anthropologist` 也有既往普通管线／默认／fresh记录，无法作为新留出继续。
- **根因链**：继续泛化需要已获内容处理授权且未参与相关调试的新书；当前候选中旧书均有转换记录，个人材料、课程作业、单章、科研论文和行政文件不能冒充合格整书。不是QC绿灯、候选数或旧书改名可以解决的工程问题。
- **修补点**：无生产代码修复。保存 `next-pair-r18-resource-review.json`、各批汇总与linear原管线日志，不换引擎、不拼接不完整baseline、不重复调试旧书。R18五批default＋fresh SDK合计285,241,643 tokens，非余额或账单；第三批与第五批各形成一项通用窄能力，但整书及缺陷类不收敛。
- **状态**：**资源挂账**。下一轮需用户提供10本完整、无密码、已授权且未参与相关调试的PDF，优先竖排古籍、双语对照、数学／逻辑证明、编程、实验工程、临床药理、多子图艺术、社科尾注、诗歌书信和字典百科。经连续三次资源复核，**Goal按合格书目耗尽标记blocked**；恢复需要下一轮10本合格新PDF，不能标complete，未commit/push。


### 2026-11-28 病例428｜万历十五年／脚注解析与渲染 — ③4导致MD／TeX失败及错号（用户指定单点修复，整书不接受）

- **现象**：普通管线EPUB存在但MD／TeX只报 `invalid literal for int() with base 10: '③4'`，多个BCA工具同错；修复崩溃后又亲见正文把链接截成③＋裸4。用户明确要求真正修复，不能只登记不明失败。原页证明③4是单圈数字㉞，不是第3、4两条注。
- **根因链**：`stage3_export.build_units → _chapter_note_scopes → bca.footnote_tools._analyze → _marker_occurrences → _marker_key` 对含圈码的 `text.isdigit()` 直接int。渲染侧 `_fn_marker_of` 只取③，注号剥离与 `_stage3_fn_marker` 同口径不一致，形成错误链接与显示。对应Hucker注文在真实数据中是ref_text，不能为掩盖问题伪造同页脚注绑定。
- **修补**：`bca/footnote_tools.py:213-255` 仅将原页证实的③4识别为 `("circled",34)`／㉞，其他混合圈码安全不识别；`:453-465` 的诊断只对该形态同步，普通 `3.` 不改。`stage3_epub.py:99-112` 仅规范化③4并允许㉞注号，`:468-476` 先规范化再剥注号，`:575-589` 上标转换共用同映射，`:3898` 复用剥离函数。③④、①I247.5、普通数字和其他圈码不动作；无binding不造链接，不改Stage1、baseline或Agent内核。
- **RED→GREEN**：`display-red.log` 先复现 `<sup><a…>③</a>4</sup>` 与③…4Hucker，`legacy-report-red.log` 先证诊断③!=㉞；辅助诊断初版误把 `3.` 变成 `3`，被既有测试拒绝后收窄，未删除反例或改计数迎合。最终 `next-pair-r18/wanli-export-validation/tests-final/summary.log`：AGENTS 11项＋BCA footnote／footnote_bind／render_consistency共14文件全exit0；BCA footnote 129、Stage3 footnote 18、export 110均OK。
- **真书与实物**：缓存整书管线exit0／23.9秒，`output/wanli (2)` 的EPUB／MD／TeX齐全；验收目录逐SHA组合同次工作元数据与三格式。23条nav与目标三格式实读，EPUB七处③4均成为㉞，MD／TeX对应正文与Hucker注文正确，③4及 `\textcircled{3}4` 残留0，严格XML=0、链接有效。42 baseline、36 Stage1和PDF逐SHA不变。比较器real_loss=8原样保留：7段校正后逐字在成品找到，1条为生成标签差异，不改比较器冒充0。QC exit0但格式一致性false，其它header／结构／来源缺口仍在，整书不接受。
- **dev送达与状态**：清理本轮旧Books Converter进程树后，唯一GUI 18724经 `BC_FORCE_DEV_PIPELINE=1` 使用仓库 `.venv/Scripts/python.exe pipeline.py`，最终 `output/wanli (5)` exit0／21.6秒，三格式与严格XML复验通过。路径转义与端口冲突的失败验收尝试均保留，未冒充生产故障或成功。证据 `next-pair-r18/wanli-export-validation/{final-product-audit,comparison-triage,dev-clean-acceptance,dev-final-product-audit}.json`。**该导出故障与对应单字形显示已修复；不追改R18完整链、未重跑fresh，不称整书或拆分圈码类收敛，Goal继续因书目耗尽blocked**。exam／TeX编译未执行，未commit/push。


### 2026-11-29 病例429｜宋詩選註＋Book of Proof／MinerU — R19首批默认改善、fresh反证与零新增生产规则

- **固定输入与实物**：两本均从原始暂存PDF和固定普通草稿开始，未预修或注入答案。宋诗普通管线326.8秒，Stage1=1886、Popo=1480、34 nav，印刷目录toc_entries=0，p41诗注早于柳开小传，p38–40目录尾页误入正文。BookProof普通管线451.2秒，Stage1=6088、Popo=5022、122 nav，QC exit1，2空章、Solutions误切及标题归属问题；6个无识别块页已逐张证为真空白。两本全nav与三格式已亲读，整书均不接受。
- **默认实物收益**：宋诗默认=`6a72af5e…`／readout=`eea433eb…` completed，336.218秒，仅恢复目录和EPUB出版登记行，nav34→35；p41读序与p199真实漏文未闭合。BookProof默认=`af799a8f…`／readout=`e8f66f8c…` completed，1039.961秒，恢复目录、多个真实标题、Part先导、11. Relations和p128原句，Solutions不再误切，空章改善。两次默认均保持原PDF、baseline、Stage1和当前代码不变，无新增生产规则。
- **独立fresh**：宋诗fresh=`47251ce2…`／readout=`15a9cbb4…` completed，443.568秒，零成功写入；32 work／frozen／default一致，29 baseline、9原缓存、36 archive、16源预览＋22新预览，代码无差异、宿主为空。另证约290首仅28正文nav、首章吞多人、多个诗题／接排句／小标题未送达。BookProof fresh=`e18ea741…`／readout=`a9921c25…` completed，572.283秒，零成功写入；2083 work／frozen／default一致，2078 baseline、692原缓存、5545 archive、14源预览＋2新预览，代码无差异、宿主为空。另证 `\dot{s}`、骰面退化、EPUB单条表脚注与I／IV缺失、tree未同步。
- **比较与写入审计**：BookProof比较器 `real_loss_total=11` 原样保留，GCD正文与13.2习题均找到对应文字，7个错误※占位／段界变化不是真实删文；不改计数冒充0。宋诗5 dry／4 apply仅2严格配对，BookProof 26 dry／28 apply仅18严格配对，invalid_calls=[]。default＋fresh全消息合计68,973,871 tokens、墙钟3175.437秒，非余额或实际账单。
- **根因与停止**：共同恢复印刷目录仅复用既有structure_set，不是共享新根因。宋诗竖排读序／header诗题与BookProof页眉合成标题不是同一路径；`\dot{s}`仅在BookProof出现，骰面行内图与宋诗缺正文列不同能力，表脚注与目录TeX缺块也不同根。首批 **零新增生产规则并停止该批**，不全局恢复header、不合并插图、不改Agent内核或开展A/B。第二批feiniao＋haskell普通管线启动，exam／TeX编译未执行，未commit/push。证据 `next-pair-r19/shared-root-review.json`、两份fresh `targeted-product-read.json`、`bookofproof-default-r19/comparison-triage.json` 与host／usage审计。



### 2026-11-29 病例430｜飞鸟集＋The Haskell Road＋Book of Proof／渲染层 — 省略号误拆共享窄修（通用能力，非类收敛）

- **固定链与默认实物**：feiniao普通草稿7nav、格式缺块1／2／5；默认首次attempt=`600f8c95…`因模型生成的两个编辑项各少一个闭合大括号而MALFORMED_RESPONSE，最后dry-run未派发。核清51次完整调用、仅structure_set／4块改型／5条binding实际成功后，原会话恢复attempt=`e1cc0241…`／readout=`b4fc9af2…` completed，合计719.347秒，恢复目录和数字化说明，nav7→10，格式0／0／1。Haskell默认=`ef741864…`／readout=`126e57c1…` completed，340.008秒，恢复p2–5印刷目录和真实Bibliography，nav142→143；real_loss=1为合成中文标签替换，不归零。
- **独立fresh与剩余**：feiniao fresh=`74aa03a0…`／readout=`5751ffd5…` completed，397.203秒，零成功写入；442 work／frozen／default一致，431 baseline、143原缓存、1746 archive与PDF不变，44源预览＋41新预览。主Agent亲证p194中英回声错拼、p181独立可见行缺失、7注仅5绑及EPUB末页旧pre，整书不接受。Haskell fresh=`a47332b8…`／readout=`a0408fa7…` completed，279.202秒，零成功写入；1584 work／frozen／default一致，1583 baseline、527原缓存、2108 archive与PDF不变，6源预览＋10新预览。另证42个正文标题缺失、代码围栏与章界问题，整书不接受。两fresh代码无差异、宿主为空。
- **共享根因**：Book of Proof首批真实产物已有 `\dots→\dot{s}`；Haskell p66原页为省略号，Stage1 equation和Popo id647均为 `\dots`，普通及默认MD／TeX却均为 `\dot{s}`，排除OCR根因。`stage3_epub.py::_SINGLE_ARG_CMD_RE`把 `\dot`／`\ddot`后任意ASCII字母当重音参数，误拆完整省略号；`_sanitize_latex`写入EPUB alttext／annotation，`stage3_export._clean_latex`再把同文送入MD／TeX。
- **最小修补与RED→GREEN**：仅在该正则前排除完整 `\dots`／`\ddots`；`\dotx→\dot{x}`及已有 `\dot{s}`不动作，其他命令、OCR、tree、块序和Agent内核不改。`tests/test_stage3_footnote.py`新增两种省略号、合法点重音负例和粘连正例，先见 `\dots`／`\ddots`两项RED，修后19项GREEN；export 110、export_fixes 15亦绿。AGENTS 11项共477项全exit0，当前67个启动代码文件仅stage3_epub有预期差异。逐文件全量77个文件75个通过，`test_exam_readability_prop.py`与`test_style_channel.py`保留无关红灯，不宣称全仓全绿。
- **真书与完整语义核验**：haskell／bookofproof／songshi／huozhe缓存管线exit0，Stage1=527／692／9／4逐文件不变，最终交付与验证副本逐SHA一致；Haskell与BookProof的real_loss=81／113及LLM结构波动保留，中文两本real_loss=0。直接重渲原baseline后，Haskell MD／TeX 118处 `\dot{s}`恢复 `\dots`、EPUB 236处同步；BookProof 185处恢复 `\dots`、EPUB 370处同步，另4／8处 `\ddot{s}`恢复 `\ddots`。两本MD／TeX除预期替换逐字相同，46个XHTML非数学DOM全同，目标公式可见为`…`。比较器real_loss=81／95保留，不能改写成0；完整替换与DOM核验而非截断样例证明无其它正文变化。
- **状态**：这是共享导出窄能力，不是整书通过或缺陷类收敛。feiniao其他正文／脚注／陈旧EPUB与Haskell标题／代码／章界不凑共享修复，停止第二批并换合格新书，仍需后续至少两本默认无需同类手工兜底且误伤可控的证据。第二批完整链墙钟2523.975秒，default＋fresh SDK全消息65,104,605 tokens，非余额／账单；exam／TeX编译未执行，未commit/push。证据 `next-pair-r19-second-shared-root-review.json`、`next-pair-r19-second-usage.json`、`dots-validation/`、两份fresh `targeted-product-read.json`。



### 2026-11-29 病例431｜The Art of Electronics＋飞鸟集／EPUB前后页 — 已删原始文字／代码块回捞共享窄修（通用能力，非类收敛）

- **现象与实物证据**：art默认Popo已删除Ground Truth空白页OCR自评与透印伪文字，EPUB front_03／front_06仍输出，MD／TeX已无；feiniao的zip_password代码块已删除并由整区裁图替代，EPUB back_00仍有旧`<pre>`。两本均有removed_blocks回执、原始索引和页图，排除“源块未删除”与结构树缓存两种猜测。
- **根因链**：`generate_epub`前后页从Stage1 content_list构造raw pages；MD／TeX `_extra_units`走当前Popo `_render_popo_body`。旧 `_suppress_superseded_raw_visuals`只抑制image／table回执，原始text／code在Popo删除后仍被raw EPUB回捞。art的 `\_` 转义与Popo原文差异由convert._unescape_md解释，不是放宽匹配的理由。
- **修补点**：`stage3_epub.py::_removed_raw_text_matches` 与 `_suppress_superseded_raw_blocks`。仅在显式keep、非noise、未恢复同source_id时，对唯一raw text/code按回执抑制；原始索引、页码、raw类型、归一化bbox与convert口径原文全符才动作。恢复块、重复身份、文本／类型／位置不符、缺账或坏账均不动作；不改Stage1、Popo、structure、baseline、OCR、章节或Agent内核。`tests/test_stage3_front_page_filter.py` 加真实text/code正例与恢复、身份不符、重复身份负例。
- **RED→GREEN与回归**：两种形态先64项中2项RED，自审发现重复身份风险再65项中1项RED，最终65项GREEN。AGENTS 11项477全exit0；全量77文件75通过，test_exam_readability_prop与test_style_channel保留相同旧失败，不称全仓全绿。真实同数据重渲art仅front_03移除（已空）、front_06与nav改变，feiniao仅back_00改变，MD／TeX逐字节不变，原始冻结、缓存、baseline和替代资产不变。songshi／bookofproof／huozhe普通缓存管线exit0，Stage1=9／692／4不变，nav24／119／10与三格式实读，real_loss=0／95／0保留。
- **边界与状态**：电子书的 `:4163` 仍是source_label=header并按角色排除，旧重复raw文字曾使格式检查误配到前页；修复后EPUB缺块398→399是检查归因边界暴露，不是新增实物丢失，不为计数恢复header。`:4079/:4083`的独立正文幻觉未变，不借全书同句断言扩大修复。fuchan与art完整默认／fresh链已完成、整书均不接受；fresh零成功写入，原PDF／Stage1／baseline保持。**这是通用raw-page删除回执能力，不是整书或缺陷类收敛**；第三批停止并换书，后续仍需至少两本默认无需同类手工兜底的新书。证据 `next-pair-r19-third-shared-root-review.json`、`next-pair-r19-third-usage.json`、`stale-raw-validation/`、HANDOFF第395项。default＋fresh全消息39,023,362 tokens（非余额／账单），未调用Unlimited，未commit/push。


### 2026-11-29 病例432｜Duncan＋Oxford Dictionary／MinerU — 默认收益与fresh反证并存，零新增生产规则

- **固定输入与默认实物**：duncan普通草稿206 nav、格式缺块59／70／141。默认=`46323c39…`／readout=`c5895bd0…` completed，恢复前3章、CHAPTER 7起界、印刷目录及p510–523 M–Z索引，nav206→211、QC1→0、格式1／12／89；索引已读到最后的Zinc sulfate turbidity test。比较器real_loss=6保留，6条均在三格式找到对应文字，属标题角色与数学显示变化，不伪写0。oxford普通草稿10 nav，默认仅恢复Contents，nav10→11、real_loss=0，格式73／73／91→72／72／90，不能把目录恢复当成整书收敛。
- **独立fresh与写入审计**：duncan fresh=`97a85086…`／readout=`16fc5ee1…` completed、零成功写入；781 work／frozen／default一致，779 baseline、259原缓存、3109 archive与PDF不变，13源预览＋21新预览，代码无差异、宿主为空。oxford fresh=`ade95b6d…`／readout=`a0c4613f…` completed、零成功写入；120 work／frozen／default一致，119 baseline、39原缓存、238 archive与PDF不变，13源预览＋26新预览，代码无差异、宿主为空。duncan默认25 dry／23 apply仅18严格配对，5个未配对均为render_outputs；oxford16 dry／14 apply仅5严格配对，invalid均空。
- **fresh反证**：duncan有21个page_footnote角色候选：p169正文编号项、 p30真实图注被误标并出现※；id95彩色I. THE ERYTHRON仍是type=text，EPUB为普通段。oxford 72个缺失块全部source_label=header，p121真实正文未送达；Contents末尾重复、References插在Biber 1999条目中段、字面`*`／`-`转义与p10侧标签未闭合。Table 1.3的TeX单元内条目压平仍在，两本整书均不接受。
- **根因归属与停止**：共同恢复印刷目录只是既有structure_set能力。oxford的header过滤与duncan的page_footnote角色／title_level缺失不是同一最小根因，字面转义与数学导出也不是同一路径；现有source_text_note_role_review和popo_update可逐块处理注文角色，**零新增生产规则**，不全局恢复header、不全局清转义、不改Agent内核。default＋fresh全消息76,319,718 tokens（非余额／账单），plain＋完整链墙钟3088.269秒。证据 `next-pair-r19-fourth-shared-root-review.json`、`next-pair-r19-fourth-usage.json`、两份fresh `targeted-product-read.json`、HANDOFF400。停止本批并换dawn与netter，exam／TeX编译未执行，未commit/push。


### 2026-11-30 病例433｜dawn＋奈特解剖图谱／MinerU — 默认章界改善、fresh反证与零新增生产规则

- **固定输入与恢复**：dawn 712页、netter 672页均为授权且未参与相关规则调试的PDF。两次外层一小时超时后，只读下载原提交批次并校验SHA，优先复用完整原分段，不把后续重复小段混入baseline。dawn四段原始ZIP全部复用，netter前600页复用、最后72页同一MinerU普通提交完成。最终plain均exit0，Stage1=5833／6131，原PDF、原ZIP、Markdown、内容块与695／16张图片逐项一致。证据 `next-pair-r19-fifth-raw-cache/`、`plain-inspection/{dawn,netter}-r19/original-cache-consistency.json`，未调用Unlimited或改引擎。
- **默认实物收益**：dawn默认attempt=`467fc3f977f84591b29914590aae2c72`／readout=`adcce41c46c64519ad8c729572d461bc` completed，nav92→95；Conclusion与副题独立、印刷目次恢复、p709／710空白自评清除，地图、社标、封底与Notes分层改善。首次本地progress.json原子替换PermissionError只涉及56次读取，原会话恢复完成；含失败1371.375秒、86,417,345 tokens。netter默认attempt=`aba4bdfa5b154118a3e4aae687494e98`／readout=`a6a1c25897964ce681583d3adc04379d` completed，nav71→72，七章独立、索引从A段起、参考文献与封底归位、两段OCR自评清除；640.626秒、35,918,295 tokens。两本原baseline、PDF与生产代码67指纹无差异。
- **fresh只读与写入审计**：dawn fresh=`f48185f7f2f046ccac7cc386285f2692`／readout=`0d356f865187419fa7eb7620ad16a418` completed，1个structure_rebuild dry被readonly拒绝、零成功书籍写入；84 work／frozen／default一致，68 baseline、28原缓存、481 archive／124 backups／41源预览＋33新预览。netter fresh=`29791ee2170f461d9a97a933d7feaed5`／readout=`f0a39e1acce04a49b9028481941bbb6a` completed、零成功写入；2107 work／frozen／default一致，2106 baseline、708原缓存、5587 archive／32 backups／24源预览＋17新预览。两fresh archive逐项一致、代码无差异、宿主匹配进程为空。默认dawn 59 dry／55 apply仅43严格配对、12未配对；netter 16 dry／14 apply仅9严格配对、5未配对，invalid均空，未伪写全配对。
- **fresh反证与根因边界**：dawn仍有7个章号、致谢续页成为书名为题的幻影章、分节level缺失、作者简介缺句与图注角色缺口。p269原始MinerU `image_footnote` 已含无关中文“募集资金”，原plain Popo id913与默认三格式均保留，**不是默认BCA新引入**。netter p209原页先3胸部后四个小节，Stage1 idx1379却先于idx1382章题，默认只改level未改顺序，四个小节落第2章；第4章前置小节也落第3章。p374另一版本英文自评仍在三格式，`_PSEUDO_OCR_ASSESSMENT_MARKERS`要求三个固定英文短语共现，变体第三句不同而漏报。dawn中文image_footnote幻觉与netter英文固定三短语边界、章题缺失与源块错序均不是共享新最小根因；共同恢复印刷目录只是既有structure_set能力。**零新增生产规则，不全局恢复header、不全局替换注号、不改Agent内核。**
- **用量与停止**：plain恢复任务秒数合计12297.092（两书并行，含超时与恢复，不能当单次OCR墙钟）；default＋fresh墙钟3047.760秒，全消息151,115,393 tokens（含首次本地失败，非余额／费用）；普通Stage2完整token用量未知。证据 `next-pair-r19-fifth-{shared-root-review,usage}.json`、四份 `{default,fresh}-r19/{targeted-product-read,host-audit}.json`。整书均不接受、缺陷类不收敛，**停止第五批继续细修**；未以无生产规则改动伪称重新跑过强制测试，exam／TeX编译未执行，未commit/push。
- **资源边界**：当前剩余合格留出仅vangogh一本，可继续单书完整验收，但不能组成新配对或独立证明共享新根因。先完成该书；若仍无第二本合格新书，保存证据后按资源blocked并明确补书需求，不拿旧书改名凑对，不标complete。


### 2026-11-30 病例434｜梵高书信集／MinerU — 影印与前页改善、70个信件题头及p249反证（单书完整链，零新增生产规则）

- **固定输入与默认实物**：784页英文书信集，普通管线exit0／619.574秒，Stage1=10704、Popo=9061、26nav；原始四段MinerU ZIP与最终内容块、Markdown、86图SHA全一致，原PDF、Stage1和269个baseline保留。默认attempt=`c43476b50a894a57ae8eebe40c9cb43f`／readout=`8889dc5f494d44b6abc2c5d981fb0f85` completed，797.429秒，恢复印刷目次、前置页范围、38号信件题头单一样例及p191／285／397／556／674五张完整影印，13个同ID块有原字／显示修正，明确contd处置有回执。主Agent逐张对照五张影印与原页，手写／素描完整，旁侧印刷文字与图注仍在。默认288 work／frozen一致，737 archive／37 backups／30源预览，原plain与67代码指纹无差异。
- **fresh与写入审计**：首次attempt=`0d896abc00024f80a50b24f4aa6a9e21`因外层后台60.426秒超时中断，未把running或空日志当完成；原会话恢复attempt=`1b52a8415869499cbd74a21518990f33`／readout=`3593ee2e4b8e4c05a2da26ce3a060789` completed，337.955秒，零成功书籍写入。288 work／frozen／default一致，269 baseline、737 archive、30源预览＋20新预览逐项一致，baseline来源为最初plain，PDF／代码不变，SDK根exit0、宿主匹配进程为空。
- **fresh反证与主Agent亲读**：所列71个信件题头中38号已恢复，剩余70个仍未进三格式；26个候选缺OCR前导号码，p64／303还证明编号可拆为page_number／header独立块，不能批量猜补。p249手稿乱码确实进入EPUB／MD／TeX，只有局部素描，整页手稿与就近274A图注未闭合，`pseudo_text=0`漏报；back_00同名带年代图注不抵消p249图旁缺口。p3独立卷首图版未送达，p2只有可与正式书名页合并记账的重复半书名。front_06双标题、front_05双Contents、MD目次末条与空白说明并行、书信称呼／落款粘连和tree陈旧仍开放。p451／452原页为两封信边界，不是contd；p761为真空白，p7故意留白文字保留，p784的Biographies仍在。
- **检查边界**：格式原值EPUB 71／MD 269／TeX 74，consistent=false。EPUB 71=70个所列信件题头＋p249手写header，不能重复计38号；MD有197个竖线归一化比对假阳性，TeX两个颜料表格实际存在，id55为标题变体／重复显示，不把这些误报写成真实缺文。QC missing_real=16逐项为已替换影印的旧局部图／手写乱码，不改计数；compare real_loss=19、content_preserved=false原样保留，只有部分差异经核为纠正、删伪或段界变化，未全数冒充零真实损失。
- **根因归属与修补点**：无生产代码修复。p249手稿伪文字与dawn中文image_footnote幻觉、netter英文自评固定短语边界不共享最小机制；信件题头与netter正文header题名也未证明同一最小修复，单书更不能独立证明共享根因。**零新增生产规则**，不全局恢复header、不批量猜号码、不全局合并影印碎图、不改Agent内核、不开展A/B、不调用Unlimited，不利用matter_text正文dry-run拒绝引入未批准架构。
- **用量、回归证据与状态**：default＋fresh墙钟1195.810秒（含首次超时），全消息60,310,953 tokens（含中断，非余额／账单）；plain＋default＋fresh任务秒数1815.384，不含主Agent实读／文档／readout完整耗时，普通Stage2完整token未知。证据 `next-pair-r19-last-single-{shared-root-review,usage}.json`、`plain-inspection/vangogh-{default,fresh}-r19/` 与原始缓存证据。**默认单书改善成立，整书不接受，缺陷类不收敛；停止继续同书细修。**未以无生产规则改动伪称重新跑过AGENTS强制链，exam／TeX编译未执行，未commit/push。
- **资源边界**：当前授权且未参与相关调试的合格书目已耗尽。下一轮需10本完整、无密码、已授权且未参与调试的PDF，优先两种不同版式，可覆盖简单prose负例、数学／逻辑、竖排古籍、双语诗歌、编程、工程图表、临床医学、艺术多子图、社科尾注与字典百科；不拿旧书或改名副本凑数，不以本次单书结果标complete。

- **最终证据核验**：`next-pair-r19-last-single-final-assertions.json` 102项全过，覆盖原PDF／Stage1／baseline、默认／fresh主机与写入审计、三格式、失败／无块页、文档链接与用量。首次实跑101／102，唯一失败是校验脚本误把 `_clean_tex` 返回元组当字符串，且只对needle去竖线；实际38号在EPUB chapter_002:33、MD:961、TeX:1106均存在。只修证据脚本后全量复跑102／102，原失败与根因见 `plain-inspection/vangogh-fresh-r19/final-assertions-triage.json`；未改书籍或生产代码，也不把断言通过冒充整书／缺陷类通过。

- **资源复核收口**：连续三次核对当前授权且未参与相关调试的输入，均为R19十一本已用完、无新增合格留出、无遗留后台任务。证据 `next-pair-r19-last-single-resource-review.json`、`next-pair-r19-last-single-resource-recheck-2.json`、`next-pair-r19-last-single-resource-recheck-3.json`。这是外部书目阻断，不是额度耗尽或缺陷类收敛；**Goal blocked**，等待下一轮10本合格新PDF，不能标complete，未commit/push。


### 2026-11-30 病例435｜How to Prove It＋Visual Display／MinerU — R20首批完整链、脚注重复与章节／图版反证（停止本批细修）

- **输入与固定草稿**：R20十本均通过无密码、原件／暂存SHA一致与首尾页检查；首批howprove 472页／58真书签／文字版，visualdisplay 191页／全页扫描／191个img文件名书签。普通任务分别exit0／285.413秒／122.185秒，Stage1=6769／1806、Popo=5864／1548、nav=69／57，baseline=2132／773、Stage1=710／257文件。主Agent已读两本代表原页、全nav、EPUB／MD／TeX和失败／无块页，原PDF、Stage1与baseline逐项封存，未预修、未调用Unlimited、未开展A/B、未改Agent内核。
- **howprove实物**：八章、附录、推荐阅读和索引在nav，back_00的Chapter 1–8与Section有实际习题内容，QC empty_chapters不是空书；back_03索引栏序正确。印刷目录keep=false、附录层级未完整入nav；格式缺块EPUB 11／MD 18／TeX 54，但id387等公式／段落在三格式均能找到，不能全算漏文。2／4／8真空白已亲读，p1封面、p3半书名、p5标题文字和p9目录角色分别记账。
- **visualdisplay实物**：p50原页有2 Graphical Integrity，Stage1只有正文与page_number 2，章题源块漏识别，内容并入chapter_001，不能仅改level。p38法文／英文Minard均完整，p39十二联污染曲面完整，p11四联散点和p67美元整图也进入三格式；但Minard前混入错误OCR转写及Avon／Nateg伪注文。p187–189三栏索引实际row-major，原页应按栏阅读，不能用howprove的正确索引共享修复。p3印刷目录keep=false，p4原页只有献词，overlap告警不等于内容丢失；质量门fail及98个unbound_marker／14个pseudo_candidate待逐项复核，不能全当已证。
- **默认启动与根因边界**：直接证据 `plain-inspection/{howprove,visualdisplay}-r20/{baseline-manifest,stage1-manifest,baseline-summary,baseline-targeted-read}.json`。默认howprove=`bash-d8yppdge`、visualdisplay=`bash-0jd7i83z` 已从最初plain启动，67代码指纹无差异、未注入答案。两本的数学检查边界与源章题漏识别、正确两栏索引与错误三栏索引均不同，**当前零新增生产规则**，不全局恢复header、不全局重排、不改Agent内核。后续实际readout→默认／fresh三格式→写入审计→收益门；尚无默认／fresh收益或共享新根因，Goal active，未commit/push。

- **默认实物与fresh启动**：howprove默认attempt=`44b611ced62c4195a5d1d34bca0d461b`／readout=`633a167d538a4028a1467c421c817f0e` completed，nav69→70，恢复印刷目录、社标裁图与3条脚注；back_00为h2→h3→h4且不再重复附录题名，real_loss=0。2137 work／frozen一致、2132 baseline、2842 archive／29源预览，8 dry／9 apply仅6严格配对、3未配对，invalid=[]。但附录子项仍无独立nav，QC orphan=8／empty=1、格式11／18／54、质量门pending，整书不接受；MD:10068与TeX:10355的Notes有0.999…重复碎片，EPUB在8.3前另有未引用aside残片，完整fn_5同时保留，popo_remove被拒且footnote_audit仅info未引用，不绕过。visualdisplay默认attempt=`17bafd855cff4910bd93d7c16c26ca7a`／readout=`5e9dff957f134d08972990daa9a12f33` completed，nav57→61，恢复第2章、1 Graphical Excellence、印刷目次、Time-Series／Small Multiples与6条脚注；775 work／frozen一致、773 baseline、3600 archive／17源预览，20 dry／24 apply仅10严格配对、14未配对，invalid=[]。QC0但格式1／1／21、real_loss=1保留，duck正文仍缺、三栏索引row-major、Minard伪文字／伪注文与p88整图缺口未闭合，tree未盲重建，整书不接受。两fresh分别为 `bash-3yplm3po` 与 `bash-r1a1i6jz`，均从最终冻结副本prepare并显式携带最初plain及archive／预览，零新增生产规则，未commit/push。

- **独立fresh最终反证**：howprove fresh=`95482e8129884be082ce39cd2f1a213c`／readout=`635bd0bf5e014f318b931cff5c49c265` completed，529.591秒、零成功写入；2137 work／frozen／default一致，2132原plain、2842 archive与29源预览保持。EPUB `chapter_007.xhtml:238`在8.3前另有未引用aside短残片，完整fn_5在`:199`，MD／TeX Notes亦有重复碎片；4个Exercises仍text、Section 1.2仍table_caption，附录子项仍无独立nav；2180→2177与4679→4678未误并但元数据错误开放。此前“EPUB没有独立重复段”记录已更正，p388局部裁图不足以定位目标句，已以原PDF整页纠正。QC1、格式11／18／54、real_loss=0、质量门pending_evidence原样保留。
- **visualdisplay fresh与图版／章界反证**：fresh=`a8c2814f7631422eb4d20cf1c4103649`／readout=`e14cdf4c7d0f4c1a8ce206faf653f5ab` completed，491.483秒；1次structure_rebuild dry被readonly guard拒绝、apply=0，775 work／frozen／default一致，773原plain、3600 archive与17源预览保持。第3章正文在第2章、第6章图在第5章、Epilogue劈裂、索引首页错章；p138／121／167复杂图变近空表，p2出版印刷信息与p114 duck正文仍缺，三栏索引row-major与Minard伪文字／伪注文未闭合。QC0、格式1／1／21、real_loss=1／content_preserved=false均不放行。
- **收益门、证据与状态**：两本均有单书改善但整书不接受；Exercises／table_caption／Data-Ink、正确与错误索引、数学格式与源章题／复杂图版均不构成双书共享新最小根因，**零新增生产规则，停止本批细修并换书**。plain外层407.598秒、default＋fresh2286.362秒，合计2693.960任务秒数（并行求和，不含主Agent实读／文档／readout），515工具／81图、全消息79,860,176 SDK tokens（非余额／账单）。`next-pair-r20/next-pair-r20-first-pair-final-assertions.json`171项全过，只证明证据／文件／审计／用量与零规则修改；两次脚本口径失败及修正留`next-pair-r20-first-pair-final-assertions-triage.json`，未放宽断言。直接证据 `plain-inspection/{howprove,visualdisplay}-{default,fresh}-r20/targeted-product-read.json`及对应host／usage审计、`next-pair-r20-first-pair-{shared-root-review,usage}.json`。未开展A/B、未改Agent内核、未调用Unlimited、未commit/push；无生产代码改动，未伪称跑过AGENTS强制测试，exam／TeX编译未执行。下一批etymology＋lunyu，Goal active。

### 2026-12-01 病例436｜Etymology＋论语译注／MinerU — 词典分节、圈码中文数字与参考表缺口（双书完整验收完成，整书不接受，零新增生产规则）

- **输入与固定草稿**：R20首批171项证据断言已完成，零新增生产规则并换书。第二对etymology 580页扫描＋OCR文字层、0书签，普通exit0／650.678秒，Stage1=19830、Popo=19171、26 baseline／Stage1 8文件5图；lunyu 358页全扫描繁体横排、64个真实命名书签，exit0／190.166秒，Stage1=5290、Popo=4565、23 baseline／Stage1 7文件4图。两本原PDF、缓存与baseline封存，主Agent分别读22／21个唯一原页、全nav及三格式。无A/B、无Agent内核修改、无Unlimited。
- **etymology基线**：全部6 nav为封面／版权／献词／前言／NOTE ON PROPRIETARY TERMS／SPECIAL SYMBOLS，A–zymurgy与出版广告文字保留，但p12–16缩写表keep=false未送达，字母分组未入nav，p580网址／价格／条码数字缺失。A的Popo id67已type=title但level=-1，不误写成text。p8为真空白，p579原始OCR“-”未入三格式。直接证据 `plain-inspection/etymology-r20/`。
- **lunyu默认与fresh**：默认=`b8fb9c9d4d0d44f1b3aafab0666e095d`／readout=`1e2a138e46a34c31b199a5fd0da2f296`，nav31→32恢复印刷目次，公冶長／堯曰及16个源字／注号编辑的dry／apply写入值一致，1个严格未配对留账。24 work／frozen一致，23原plain、14 archive／27预览不变。fresh=`8225a25117314785b9658f411bdb89af`／readout=`9aab2dffad0b4955b178dc9415e436f2` completed，零成功写入，24 work／frozen／default一致，新增24只读预览。高清页图证明㊀㊁㊂等圈码中文数字被OCR折叠，**撤销先前仅凭形近认定⊖为正确原字的收益**；不能统一用数学⊖／⊕替代编号。
- **结构反证**：词典分节实算16个title level=-1、3个level2、4个text level=-1，fresh末段的19未采纳；p268五畫误作五查、p281七畫误作七葬。词典例言仍挂堯曰篇，tree含旧公治長／堯日；MD／TeX缺橙底丛书名，p358馆藏号未送达。p25／35／164／248正文均在三格式找到，属于跨页合块而非缺文，页码／bbox归属另案。QC0但格式7／16／27、real_loss=14、质量门pending，整书不接受。直接证据 `plain-inspection/lunyu-{default,fresh}-r20/`。
- **当前根因边界与挂账**：字母／笔画title未入nav只是共同候选，尚无双书默认／fresh完整证据，不全局晋升、不全局字符替换、不改Agent内核。etymology默认check_format_consistency先超时，后续只读工具连续300秒超时，最小直接popo_list约0.05秒；正在按宿主停止／恢复与进程清理排查，不能把“运行中”写成默认收益。零新增生产规则，未commit/push。

- **超时停止与恢复**：原默认6次工具调用各整300秒超时，最小直接popo_list约0.05秒，不能把词典数据或OCR供应商当作已证根因。按宿主`stop`撤回写许可，root exit0、adapter进程清理为空；原plain与run baseline一致、work相对plain零内容差异。现已以同一session恢复，任务=`bash-pna5btuu`、新attempt=`89dcd50e14c048a8bce0573a5e719d8b`，不重跑plain、不开展A/B、不换引擎、不改Agent内核。最终默认结果未知，证据 `next-pair-r20/{etymology-default-timeout-investigation,etymology-default-recovery}.json`。

- **性能根因定位（只读）**：EPUB检查8.087秒、独立stdio9.121秒；MD／TeX各超150秒，但清洗仅0.0836／0.1954秒。堆栈落在`bca/format_tools.py:719`：注号块回退阶段`normalize(_strip_plain_note_markers(raw_body, markers))`反复处理整本正文。前10次9.626秒、每次约0.96秒，计数probe实测MD共1109次；lunyu仅2次，**无双书共享性能根因，不新增缓存、索引、超时绕过或生产规则**。默认会话保留继续运行，不反复重启。直接证据`next-pair-r20/{format-performance-investigation,format-stack-md,format-stack-tex,fallback-count-probe,fallback-total-probe,fallback-total-lunyu-probe}.json`。后续若另一本真实大书命中同类回退，才可考虑保持输出不变的局部缓存并走完整验证。

- **默认实际改善**：恢复后默认=`89dcd50e14c048a8bce0573a5e719d8b` completed。主Agent直接读取nav与三格式：nav6→9，front_04恢复缩写表（p12文本／p13表格／p14–16真实裁图），appendix571–579与back_cover580独立；ISBN、条码数字、www.oup.com和£9.99 RRP $16.95 USA定价图均实际存在。15个分数和p161源字修正已读回，原plain与67代码指纹未改。A–Z分组仍未入nav，部分转义、注号、contd与格式检查未闭合，整书不接受。readout=`bash-t5b0xl1s` 运行中，待冻结、主机／写入审计与独立fresh。`bca/format_tools.py:719`重复归一化已定位，lunyu仅2次回退，无双书共享性能根因，不改生产代码。

- **readout与写入审计**：默认readout=`5777e1bad60e4f848861cfa3287590c6` completed，39 work／frozen一致，26原plain、8 Stage1、85 archive／16源预览及67代码指纹不变，宿主为空。QC0、9 nav／0断链，但格式EPUB20／MD1167／TeX1626、real_loss=16、content_preserved=false、质量门pending_evidence，整书不接受。18 dry／19 apply仅11严格配对、8未配对，invalid=[]，不冒称全部配对。首次fresh `bash-b4h73xrd` 因主Agent所设300秒任务上限中止，无fresh结果或残留进程；现已以`bash-2qlw5o96`继续同一冻结副本readonly运行，显式携带最初plain、85 archive和16源预览。证据`plain-inspection/etymology-default-r20/`与`next-pair-r20/etymology-fresh-recovery.json`。尚无共享新根因，零新增生产规则。

### 2026-12-01 病例437｜SICP＋莎士比亚十四行诗／MinerU — 代码围栏、诗体分章与索引（完整链完成，零新增规则并换书）

- **固定普通草稿**：SICP 883页、140真实书签，普通exit0／383.409秒，Stage1=6146、Popo=5077、140 nav、656 baseline／Stage1 218文件215图；sonnets 346页、310书签，exit0／205.941秒，Stage1=3746、Popo=3706、206 nav、47 baseline／Stage1 15文件12图。两本原PDF、Stage1与baseline封存，主Agent已读全nav、EPUB／MD／TeX及失败／无块页，未预修或注入答案，无A/B、Agent内核修改或Unlimited。
- **SICP实读**：p134原页只有Exercise 1.46末尾三行，完整段落在EPUB `chapter_000.xhtml:1159`、MD `1833`、TeX `1891`均存在，属于跨页合块，不是缺文。chapter_004有第五章引言，QC空章5为误报；Figure 5.1／5.2真实有效。TeX残留原始```lisp／```txt和```which the interpreter…粘连，EPUB也把围栏放进段落，代码文字存在不等于格式正确。直接证据`plain-inspection/sicp-r20/baseline-targeted-read.json`。
- **sonnets实读**：91–99、101–105的中英文正文均在三格式，问题是英文诗题只是普通文本且未独立分章；Sonnet 106同样未独立分章。英文诗行粘连，另有中英文互粘；chapter_139只有长索引章名而无正文，chapter_140合并索引与附属宣传。front_matter.toc将p4–12标keep=false，原页实际有诗题链接；p3为真空白，p6–12、p335／337／339有索引内容，p345–346附属宣传在EPUB／MD／TeX部分送达但与一五四／列表粘连，不能伪报全部丢失。直接证据`plain-inspection/sonnets-r20/baseline-targeted-read.json`。
- **默认启动与根因边界**：SICP=`bash-y8z901ru`、sonnets=`bash-l3wc10dy` 均从最初plain启动，锁定`next-pair-r11-runtime.json`，67代码指纹无差异。代码导出与诗体结构不合并为共享根因，当前**零新增生产规则**，无默认／fresh收益或类收敛结论。证据`next-pair-r20-third-default-startup.json`，Goal active，未commit/push。

- **sonnets默认实物与审计**：默认=`6857e844acb448d49918af4253eea365`／readout=`1a6ac685d34348f9a31aca8b4949dbdd` completed，222条nav已逐条读，154个英文诗题独立入三格式，恢复15个缺失章题；注释／后目录／附录归位，三张后目录裁图真实。原PDF p343／345及p344／346证明两组宣传页本来重复，back_02两遍列表不是误复制。60 work／frozen一致，47原plain、15 Stage1、436 archive／17预览与67代码指纹不变，宿主为空；18 dry／37 apply仅13严格配对，invalid=[]。格式0／6／6、real_loss=1、质量门pending，英文诗行仍粘连，前目录排除、注号链接、tree缺新节点及TeX目录粘连未闭合，整书不接受。直接证据`plain-inspection/sonnets-default-r20/{targeted-product-read,structure-section-audit}.json`。

- **SICP默认实物与审计**：默认=`08e3389584524936a2579cad513039b6`／readout=`683a5753775649a7ae6e3246f1634063` completed，147条nav已逐条读，恢复印刷Contents、©1996、章3／4先导与List of Exercises的Chapter 1，p134仍在，real_loss=0。665 work／frozen一致，656原plain、218 Stage1、2197 archive／26预览与67代码指纹不变，宿主为空；23 dry／21 apply仅16严格配对，invalid=[]。TeX与EPUB仍有原始Markdown围栏，chapter_002仍显示货币$100，脚注数据层、结构树与格式79／4141／1095未闭合，整书不接受。直接证据`plain-inspection/sicp-default-r20/targeted-product-read.json`。

- **fresh与当前收益门**：sonnets=`bash-0ca8jdfv`、SICP=`bash-ejt06y1p` 已从各自最终冻结副本启动readonly fresh，显式携带最初plain、archive与源预览；etymology fresh=`bash-2qlw5o96`继续运行。SICP完整readout37.785秒，未复现词典慢检查；代码围栏与诗体结构不共享新根因，**零新增生产规则**。尚无第三对fresh终局、类收敛或整书通过结论，未跑AGENTS完整链，Goal active，未commit/push。

- **完整fresh与目录误报反证**：sonnets fresh=`7485299b8cc14bc984da7109297a5710`／readout=`b17a7970a6fe4ee08f9992d365711271`，SICP fresh=`2b2484d162384d7284dabf4e8ca3968f`／readout=`ae9ab3ab810a4e5c825052e4ed3eea11`均completed；default／fresh逐文件一致，原plain、Stage1、archive与67代码指纹不变，fresh均0 dry／0 apply、宿主为空。主Agent专项解析sonnets两种EPUB目录：154个英文诗题完整，nav.xhtml与toc.ncx各222链接／锚点全部正确，default／fresh结论一致，**撤销fresh的chapter_090起错位及后15首不可达报告**，证据`plain-inspection/sonnets-fresh-r20/epub-nav-full-audit.json`。真实缺陷是英文诗行与中英文粘连、原p178八〇未入正文、p320注号上标／链接语义未保、前目录排除、注号未绑及tree缺新节点，整书不接受。

- **SICP fresh与原页反证**：章3／4先导在正文但nav无数字，4.4.4.x未入nav；原目录p4／5／6有2／3／4与428，front_02缺这些字符，toc_entries误作429。EPUB88处※、MD／TeX各86处在plain与默认／fresh完全相同，原p121／309／521无※，故为普通管线既有问题，不是默认新增。代码围栏、注号链接及格式79／4141／1095未闭合，整书不接受。直接证据`plain-inspection/sicp-fresh-r20/targeted-product-read.json`与原页图。

- **收益门与换书**：两本tree未同步不能支持盲重建，注号分别为跨页碎片page_footnote与text文末注，代码／数学回退与诗体结构不共享新最小根因，**零新增生产规则，停止本批细修并换makingclass＋engdrawing**。plain＋default＋fresh任务秒数3010.464（不含readout／主Agent），496工具／87图、105,469,111 SDK tokens（非余额／账单）。证据`next-pair-r20-third-{shared-root-review,usage}.json`。etymology fresh两次格式核对附近超时，已确认无残留BCA进程并以`bash-twdquwtg`继续60分钟上限运行，单书工具故障不停止Goal；未跑AGENTS完整链，未commit/push。

### 2026-12-01 病例438｜Making of the English Working Class＋Engineering Drawing & Design／MinerU — 双默认readout、fresh与共享假注号RED

- **输入资格**：makingclass 850页、0书签、扫描＋OCR文字层，原件／暂存SHA=`95222fde660001f97565ec9f32ce3825f28689e0ee59a9c31a5ceedcccefc912`；engdrawing 1328页、677书签、文字版工程教材，SHA=`315bfeae7762af6d05573177339be8fd3739d4aae9b135aa60de76b041988e15`。均无密码，保持R20授权与未参与相关调试资格，67代码指纹无差异。
- **代表原页**：主Agent分别直接读10／12页。社会史含印刷目录、CHAPTER ONE／FIVE／TEN／TWELVE、页底注、双栏INDEX、BIBLIOGRAPHICAL NOTE与封底；工程制图含双栏CONTENTS、章首、轴测步骤图、DIMENSIONING SYMBOLS、剖面与工程图、附录大表、GLOSSARY及三栏INDEX。无书签不等于无结构，异常顺序书签不等于真实章序。
- **普通启动与边界**：makingclass=`bash-z0qlhuwc`、engdrawing=`bash-mjsi91xf` 固定MinerU、headless、EPUB／MD／TeX、orig，输出`next-pair-r20/plain/`。不预修baseline、不注入答案、不开展A/B、不改Agent内核、不调用Unlimited。证据`next-pair-r20-fourth-source-read.json`与`candidate-r20-fourth/`。尚无默认／fresh收益或共享新根因，零新增生产规则，Goal active，未commit/push。

- **固定普通草稿实读**：makingclass exit0／342.573秒，Stage1=7598、Popo=5369、35 nav。原p7-p8有16章，当前仅11个章级入口且Part Three缺组；CHAPTER THREE／SEVEN／EIGHT／TWELVE／THIRTEEN等文字仍在三格式，不是整章丢失。toc_entries=0是丢弃疑似伪造页码，QC误称无印刷目录，原页已反驳。p2／6／16／186／188／448为真空白，p25／54／101为跨页合块。engdrawing exit0／920.850秒，Stage1=20805、Popo=18884、1068 nav；chapter_000合并前部多个章节，chapter_001从Chapter 8 Test起，附录与Glossary分组错误。QC exit1（missing_real=12、anchor39/64、35孤儿、20空章、front_overlap:p15），Stage2全局定级JSON解析失败。7个无Popo页均只有版权页脚，代表图版真实。直接证据`plain-inspection/{makingclass,engdrawing}-r20/{baseline-targeted-read,baseline-summary}.json`。

- **默认启动**：makingclass=`bash-i415kcw2`、engdrawing=`bash-s627543o` 均从最初plain启动，锁定`next-pair-r11-runtime.json`，不预修、不注入答案、不开展A/B、不改Agent内核、不调用Unlimited，67代码指纹无差异。证据`next-pair-r20-fourth-default-startup.json`。尚无默认／fresh收益，Goal active。

- **共享假注号根因与RED**：SICP id440（p82）与makingclass id946（p191）的Popo和原页均无独立※，但`_render_page_footnote_html`在无marker时统一添加`※ `；SICP plain与默认／fresh为EPUB88、MD／TeX各86，证明不是默认新引入。最小probe的helper与整页路径均按预期RED，真实编号注文保持GREEN，见`next-pair-r20/{unmarked-note-shared-root,unmarked-note-red}.json`。**尚未修改生产代码**，反例已纳入`tests/test_stage3_footnote.py`且helper／整页两项RED，待当前书籍任务结束后仅去掉伪造前缀并保留注文／真实编号，再跑AGENTS完整链和真实三格式；不批量绑定、不改OCR、不处理其他注文路径。


- **病例438完整fresh与收益门补充**：makingclass fresh=`92dfd4ddfe6446ef9e832c66e39f5c64`／readout=`d79ebeaa65184d5a92689c8d2cf371c3` completed／460.645秒，engdrawing fresh=`af55cb4ef5dd4f6db93b654d2ddb5ec5`／readout=`841237edb40843279fc97775820d01ab` completed／548.414秒；两本均0 dry／0 apply、default／fresh一致、原plain／Stage1／archive与当时67代码指纹不变、宿主无残留。makingclass另证p4出版行未送达、p436运行页眉升h4、合成“索引／补充后页”标题及段块粘连；p237续行和Leeds Times注文经主Agent在EPUB／MD／TeX实际找到，fresh缺文说法不采纳。engdrawing主Agent直接读最终三格式，5个OCR幻觉块3001／4324／9033／11340／15780在EPUB／MD／TeX各出现5次，原页真实部题不能用real_loss=0抵消；p303正文编号列表仍在脚注区，章部结构、`\-`与附录分组未闭合。七个无Popo页在基线已逐张读原页图，均为仅版权页脚，fresh未重渲染不形成新的主验收缺口。两本整书均不接受，除另立病例439的假注号外无其他共享新最小根因，停止本批细修；证据`next-pair-r20/next-pair-r20-fourth-default-readouts.json`与`plain-inspection/{makingclass,engdrawing}-fresh-r20/`。

- **病例436当前边界补充**：etymology fresh attempt=`d28e66a7294140e084cbb3a0e2a52c49`虽有`finish_reason=completed`的answer，但宿主state=failed、root_exit_code=1、SDK清理未证实，报告自身明确全文格式核对和580页覆盖未完成。正式readout任务`bash-xpdvjwbe`于900.406秒超时、日志0字节，无readout冻结或完整主机审计。只能保留为**部分巡检**，26字母分节、N／Y／Z缺失、O误作0、缩写表、MD LaTeX与16条real_loss归因均开放；不重复同一慢readout、不以部分answer冒充完整fresh，也不停止其他合格书。证据`next-pair-r20/etymology-fresh-readout-timeout.json`，第二对收益门未闭合。

### 2026-12-01 病例439｜SICP＋Making of the English Working Class／Stage3 — 无编号续注伪造※的两条普通渲染路径（原书窄修验证，类收敛待新书）

- **现象与共享根因**：SICP id440（p82）的`$n^{\mathrm{th}}$`与makingclass id946（p191）的`(1842)`均为真实注文内部的未编号续段，Popo和原页都没有独立※；普通plain／default／fresh却合成该前缀。SICP原计数EPUB88、MD／TeX各86，证明不是默认BCA新引入。实际代码链为`stage3_epub.py::_render_page_footnote_html`与`_render_popo_body.<locals>.flush_footnotes`：两者在无marker时分别使用`else "※ "`／`fn["marker"] or "※"`。两本work均无`footnote_bindings.json`，SICP目标不是binding orphan路径，不把未执行分支写成根因。
- **修补点**：`stage3_epub.py:2209`与`:3951`仅在无marker时改用空前缀；有真实marker仍显示原编号。注文全文、真实链接、`_orphan_bound_notes_html`、binding回链、注文顺序、原始OCR和Agent内核均不改，失败方向是不伪造显示标记而非删除内容。
- **RED→GREEN**：第一组helper／整页测试见`unmarked-note-test-red.log`，修后20项通过；第一次真实重渲随即证明SICP仍走普通章末路径而失败，未修改验收预期。新增`TestUnmarkedContinuation.test_unclaimed_body_note_has_no_synthetic_marker`在`unmarked-body-note-test-red.log`准确复现`※ (1842)`并同时保住真实`1. W. Cooke Taylor`，第二处单行修复后21项全GREEN（`unmarked-body-note-test-green.log`）。最终代码状态下重新实际运行AGENTS十一文件，全部exit0，见`validation-unmarked-note-r2/summary.json`；不冒称全仓测试或exam／TeX编译已跑。
- **真实三格式与亲读**：第一次只修普通页helper的失败副本保留为`validation-unmarked-note-real-r1-failed/`。第二次沿用同一输入指纹SICP=`08709a87567d8311d6fd29c4f4a5386801153e71450e628c4a5a5d7e85feda8b`、makingclass=`95222fde660001f97565ec9f32ce3825f28689e0ee59a9c31a5ceedcccefc912`，以既有BCA环境重渲；dry-run零差异、apply成功、源manifest／structure／Popo不变，两书三格式※均为0，目标注文与真实脚注标记保留。主Agent读回SICP的`$n^{\mathrm{th}}$`、makingclass的`<p class="footnote">(1842)</p>`及相邻真实`1 W. Cooke Taylor`，Leeds Times注文的fn_655链接仍在；nav147／39标签和href与默认一致。QC已执行，SICP既有空章黄牌和makingclass目录识别误报不用于整书放行。证据`validation-unmarked-note-real/{summary,product-read}.json`及两书QC日志。
- **状态**：这是**两本复发书上的通用窄能力＋真实重渲验证**，不是整书接受或缺陷类收敛。goodman与xusanguan两本未参与调试的新书仍须证明默认流程无需同类手工兜底且误伤可控，完成前Goal active；不拆病例、换目录或改计数规避收益门，未开展A/B、未调用Unlimited、未commit/push。共享证据`next-pair-r20/unmarked-note-shared-root.json`。


### 2026-12-01 病例440｜Goodman & Gilman＋许三观卖血记／MinerU — R20第五对留出原页核验与plain启动

- **资格与版式**：两本均为用户明确提供且未参与病例439调试的合格留出，原件／暂存SHA一致。goodman 1664页、原生文字层、97书签，SHA=`c2575eb6f09bbaa26970d8e00fd156a61d911df52c8181bf54727ead1f054899`；xusanguan 279页全扫描、40真实章节书签，SHA=`2877f7c31c6f2d4347d39b9be253daab47d9494ee62421bd21d46438b7a957e2`。均无密码，不以旧书改名或受控副本冒充新证据。
- **主Agent原页实读**：共20张。goodman覆盖封面、版权、双栏Contents、Section与双栏章首、章末参考文献、Appendix、三栏Index及末页；p61只有`This page intentionally left blank`，p41左侧竖向章名与作者—期刊参考文献均须按原形保留。xusanguan覆盖CIP、序文、目录、第一／二／二十九章、评论摘要和后封面；p279有竖排作者简介及条码，不能只按简单横排小说验收。
- **固定启动**：goodman=`bash-o13esx15`、xusanguan=`bash-sznnf0m8`，固定MinerU、headless、EPUB／MD／TeX、orig，输出`next-pair-r20/plain/`。不预修、不注入答案、不开展A/B、不改Agent内核、不调用Unlimited。新67代码基线仅`stage3_epub.py`有病例439预期差异，无其他变化。当前无第五对实物收益、共享新根因或类收敛结论，Goal active，未commit/push。证据`next-pair-r20-fifth-{source-read,startup}.json`与`code-baseline-r20-fifth.json`。


- **病例436只读完整性补账**：`plain-inspection/etymology-fresh-r20/host-audit-partial.json`实际核对39个work文件与默认冻结逐SHA一致，26个原plain、8个Stage1、85个archive均无差异，PDF SHA匹配，三次fresh尝试均0成功写入；16个携带预览保持，新增23个只读预览，宿主匹配进程为空。fresh时67代码指纹无差异，当前仅`stage3_epub.py`为病例439后续预期变化。该审计只证明现场可信、无越权写入，**不生成readout、不完成fresh、不改变第二对未闭合收益门**。


- **病例440 xusanguan固定草稿与默认启动**：普通exit0／233.541秒，Stage1=3224、Popo=2586、12 nav。29个章题在Stage1／Popo均存在，25个为`type=text/source_label=header`被渲染过滤，只有p16／108／138／260四个title，故不是OCR漏识别或整章正文丢失；p33／97无Popo块的两段正文均在三格式找到，属跨页合并。p279竖排作者简介有OCR错序／缺句，QC三条orphan titles与合成后页标签保留，整书不接受；三格式`※`均0。原PDF、Stage1与baseline已封存，主Agent已读全nav、三格式与无块页。默认=`bash-q7j2hqi2`已从最初plain启动，交由既有工具处理，不预修、不开展A/B、不改Agent内核、不调用Unlimited；goodman普通任务继续，尚无第五对默认收益或共享新根因。证据`plain-inspection/xusanguan-r20/`与`next-pair-r20-fifth-default-startup.json`。


- **病例440双默认与xusanguan fresh启动**：goodman普通exit0／1168.306秒，Stage1=34906、Popo=31697，3166 nav已分段全读，三真空白页核销；前页、章级切分、索引页界、QC missing_real=15／anchor39-79／164空章及一次全局定级JSON失败未闭合，三格式`※`均0，默认=`bash-vr7jjy2r`已从最初plain启动。xusanguan默认attempt=`1e320c2f66714dc084547930d2411466`／readout=`a5915275a9184245bab4bb5c59b370cd` completed，nav12→38，29章标题和章首正文逐章与固定草稿匹配，封底简介完整恢复，三格式`※`均0；质量门14项pending、real_loss=4、QC1、格式false保留，不能照抄模型“整书可接受”。29 dry／36 apply仅9严格配对，invalid=[]；13 work／frozen一致，42 archive／72预览与67代码不变，宿主为空。fresh=`bash-flb7xsfg`已携带最初plain和完整证据启动。尚无共享新根因或生产规则修改，Goal active，未commit/push。证据`plain-inspection/{goodman-r20,xusanguan-default-r20}/`。


- **病例440 goodman missing_real归因**：15个缺失块全部带`text_level=2`，分布于12页。主Agent逐张原页核对，均为真实章节标题，不是应过滤的页眉或普通正文长段；证据`plain-inspection/goodman-r20/{missing-real-baseline.json,missing-real-review.json}`与`missing-real-pages/`。仅作默认对照，不预改baseline、不新增生产规则；默认恢复和误伤仍待最终产物验证。


- **病例440 xusanguan完整fresh终局**：fresh attempt=`f8c82b8eb494420e831bd8f54f081469`／readout=`1862064b3ac3489993965d626dcebbc2` completed／578.762秒，default／fresh 13文件一致，42 archive与原plain不变，72源预览＋50只读预览，67代码无差异、宿主为空；1次structure_rebuild dry被readonly拒绝、apply=0。fresh反驳默认“整书可接受”：p279条码／ISBN／定价区域三格式未送达，MD／TeX缺扉页独立余华作品（EPUB为matter-text，CIP括号同文不抵消），p269多一个《，目录section标题与原文重复。QC1、质量门14项pending、格式false、real_loss=4与content_preserved=false原样保留，整书不接受。三格式`※`均0且无需同类手工兜底，只支持病例439本书未误伤，不证明整书或类收敛，零新增生产规则。115工具／34图、11,698,642 SDK tokens（非余额／账单）。证据`plain-inspection/xusanguan-fresh-r20/`；携带验证器两次失败已修正并留`carry-error-triage.json`，源72预览SHA一致，书籍未改。


- **病例440 goodman默认实物与fresh启动**：默认attempt=`afb8e63375a94973ba61d8100b031ee7`／readout=`0ddc6398ca7843d480302bc0b446e6e9` completed。恢复toc／Contributors／Preface／Acknowledgments及完整Index，back_00含4712块，MD／TeX同步；real_loss=0、nav3166→3169、0断链，三格式`※`均0。5001 work／frozen一致，6667 archive、7源预览与原plain不变，67代码不变、宿主为空；10 dry／9 apply仅1严格配对，invalid=[]。质量门fail1662、格式100／257／1466，73章题、条目边界、编号注文、1212未绑定marker及MD悬空{14}C未闭合，整书不接受。84工具／6图、11,588,541 SDK tokens（非余额／账单）。fresh=`bash-9nwmqnkg`已携带最初plain和证据启动。当前仅前／后页收益，未新增生产规则，未commit/push。证据`plain-inspection/goodman-default-r20/`。


- **病例440 xusanguan最终证据断言**：`plain-inspection/xusanguan-fresh-r20/final-assertions.json` 39项全过，覆盖原plain／Stage1／PDF、default／fresh主机与只读写入、29章首、三格式无假注号、67代码不变、fresh缺陷保留及无A/B／Agent内核修改／Unlimited。断言通过只证明证据完整，**不是整书或缺陷类通过**；本书仍为完成但不接受，未commit/push。


- **病例440 goodman fresh反证（readout待封存）**：fresh attempt=`736dce5490cd442aa0743e79f2296d56` completed。主Agent直接读chapter_754／chapter_758及MD／TeX，并核p1472／p404／p68原页：Chapter 74章题与四位作者未送达，Section IX章清单不能冒充章首；p404为正文编号列表，p68为图题／图内标签而非真实脚注。附录标题、73章题、Section IX层级、1212未绑定marker及格式缺块未闭合，整书不接受。完整索引与real_loss=0只证明相对草稿无回退，三格式`※`均0，未新增生产规则。证据`plain-inspection/goodman-fresh-r20/targeted-product-read.json`，正式readout=`bash-n36z9q1a`运行中。


- **病例439后续两本泛化收敛与病例440全批终局**：goodman fresh=`736dce5490cd442aa0743e79f2296d56`／readout=`fb0fd397ebca42fdbbe21e0cd2c768f0` completed，5001 work／frozen／default一致，6667 archive、7源预览＋11新预览、67代码不变、宿主为空，1 dry被readonly拒绝、apply=0。**无编号续注伪造※的特定缺陷类满足后续两本新书收敛条件**：两本修复后plain／default／fresh三格式均无伪造前缀，无需同类手工兜底，goodman真实数字编号保留，误伤可控；证据`next-pair-r20-fifth-shared-root-review.json`。不扩展为脚注角色、未绑定marker、header章题、OCR、contd或整书收敛，两本整书均不接受。第五批任务4358.231秒＋readout642.901秒，498工具／108图、76,714,885 SDK tokens（非余额／账单），无共享新根因或新增生产规则，停止本批细修。etymology当时已入选但未完成fresh，故以同一readonly run恢复，最终见病例436末段，未commit/push。


- **病例440 goodman最终证据断言**：`plain-inspection/goodman-fresh-r20/final-assertions.json` 43项全过，覆盖原plain／Stage1／PDF、default／fresh主机与只读写入、Chapter74／附录反例、真实数字编号、三格式无假注号、67代码不变及病例439后续两本证据。一次证据脚本漏存`source_page_review`导致KeyError，已把原页记录固化进生成器后重跑通过，未改断言或书籍。断言只证明证据完整与病例439特定类收敛，不是整书或其他类通过；etymology当时恢复中，最终见病例436末段，未commit/push。


- **病例436恢复回合完成与剩余边界**：恢复attempt=`23c9ed2fa402403ea81328f49dbb6ce2` completed、root_exit_code=0、SDK清理已证实，前次`8cfbbbf1c0d140198040fee919426dd7`停止清场历史保留。主Agent直接核对：N／Y／Z未送达、O误作0、A–Z未入nav；三格式各5421个构拟形式反斜杠，TeX为`\textbackslash{}*`；缩写表与h1重复、价格裁图在而条码图形未保留，整书不接受。fresh模型内部检查未全部完成且全580页diff未做，正式readout=`7910bc9953464a53be3bf6ac56e1e136` completed／1920.224秒：质量门pending_evidence共2287项、real_loss=16、content_preserved=false、formats.consistent=false；10个XHTML／9 nav／0断链不用于放行。最终39 work／default／fresh、26原plain、8 Stage1、85 archive不变，全部尝试0成功写入、23新预览、宿主为空；170工具／16图、事件窗口5530.748秒、12,485,105 SDK tokens（含中断，非余额／账单）。旧冻结`※ forthcoming`只属修复前产物，不影响病例439后续两本类收敛证据，未commit/push。

- **病例436最终审计与状态**：`plain-inspection/etymology-fresh-r20/final-assertions.json` 33项证据断言全过，只证完整链与只读／文件／用量事实，不是整书或其他缺陷类通过。初次加载失败暴露审计输出根写错，后续又暴露封存清单记录数组与现场字典直接比较、重复运行撞不覆盖守卫；独立逐SHA核对原plain 26文件无变化。失败断言保留为`final-assertions-r{1,2}-failed.json`，仅修证据脚本并以独立verification复核完整主机JSON，详见`final-assertions-triage.json`，未放宽断言或改生产代码。**病例439特定缺陷类满足收敛条件，R20入选书验收链已闭环；其他词典结构、OCR、符号、条码、格式和全书问题继续开放，本轮不继续同批细修。**
