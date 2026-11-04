# FIXLOG — 兜底策略病例登记

每本"翻车"书一条病例，格式固定：

> **书目 / 引擎** | 现象 → 根因链 → 修补点（文件：函数）→ 回归测试 → 状态

阅读指南：结构判断的修补只落在三层——
**适配器层**（stage1_*：把引擎脾气翻译成契约，只动文本形态）、
**契约信任层**（stage2_common：凡 LLM 输出皆首票，真值来自几何与投票）、
**系统层**（路径/打包/分片，与内容无关）。
每条守卫的失败方向必须是"不动作"，不是"乱动作"。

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
