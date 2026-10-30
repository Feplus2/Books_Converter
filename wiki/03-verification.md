# 03 验证：测试、回归、QC、亲读

> 规则原文见根目录 `AGENTS.md` 强制验证链。本页是怎么做。

## 单元测试（tests/，裸 python 可跑）

| 文件 | 覆盖 |
|---|---|
| `test_structure_rescue.py` | 结构语义回归主套件：截断/退化锚/模糊匹配正反例/level=0/救援位置闸门/锚点查重三明治/垃圾否决器/泛名书签位置锚定与层级重建/正文起点回收/Problem 前缀剥离/spine 词形 |
| `test_stage2_toc.py` | 目录页码重配、页码救援放弃条件、运行头收敛等（病例 001/003 系） |
| `test_stage3_merge.py` | 段落合并信号制（病例 018） |
| `test_stage3_promote.py` | 孤公式显示升级 |
| `test_stage3_export.py` | md/tex 导出：单元/公式/命名/双出/封面（病例 061/062） |
| `test_stage3_footnote.py` | 脚注锚定/悬空链接防护 |
| `test_stage3_annotation.py` | 渲染标注（图注/表注/页脚注归属） |
| `test_stage3_render_consistency.py` | 渲染层一致性：`_display_title`(P3a)、裸上标白名单(P3b)、前后页 page_footnote(P5)、封面就位 |
| `test_style_channel.py` | 风格通道（第 5 场）：epigraph 三格式（EPUB 容器/CSS、TeX fbox 真实 xelatex 编译、md 引用块）、组内 bbox y 排序(p212)、未知 style 逐字节回退、非法组口径、无 style 真实副本零变化 |
| `test_stage4_translate.py` | 翻译批响应全覆盖校验（病例 020） |

跑法：`.venv/Scripts/python.exe tests/<文件>`（或 `pytest tests/`）。
**新增守卫必须带正反例用例。**

## 真书回归（暂存副本）

- `_regress/`（已 gitignore）放常驻暂存副本：PDF + `<书名>/`（引擎缓存
  工作目录）。重跑：`pipeline.py <暂存PDF> --engine <原引擎> --headless
  --skip-mineru`（stage2+stage3 一两分钟）。
- 书目按改动面选：Feeling Great（印刷目录+worksheet 噪声）、
  刘擎西方现代思想讲义（多 regime 页码、附录系列）、伊豆の踊子（无目录页
  纯形状栈）、Born a Crime（具名书签+超长章题）、Condensed Matter（泛名
  书签）、QFT（多级编号+章首 mini-TOC+公式）、German Ideology（千页无
  目录德文）。
- **绝对禁止**在 `D:\My_Library` 既有书籍目录里就地重跑（会覆盖用户的
  EPUB）。新书建档目录除外（该书自己的构建区）。
- 批量串行+体检汇总：`run_batch.py --engine paddleocr <pdfs...>`。

## QC 体检（qc_book.py）

```bash
.venv/Scripts/python.exe qc_book.py <work_dir> [...]
```

红：内容丢失（content_list 非噪声块未进 popo blocks）/ 目录条目未锚上
正文标题（含 `_pos_anchor` 位置锚定命中）/ 幻影合成标题（保守，合法合成
也会报，读位置自行判断）/ 章节标题无目录条目（反向校验，病例 019 的
"锚定全绿但成品缺章"盲区）。
黄：数字编号标题无目录条目（小节编号常见，看量）、重复标题、空章、
降级 metadata、无目录条目。

## exam 小题（额外一把尺子）

`exam/` 是 2026-10-29 新加的评测层：从书自带的印刷目录、页码、章标题位置出独立小题，
自动判分；Agent 改动前后各考一次，用 `compare` 看"原来答错的题现在答对了"（以及反向）。
使用说明见 `wiki/12-exam.md`。

- **额外，不替代**：AGENTS.md 强制验证链照旧全跑（单测链、真书回归、QC 见上文各节）。
- **QC 绿、exam 绿都不等于成品好**：仍须按下面的"产物亲读清单"亲自读 nav 与章首
  （病例 019：QC 25/25 全绿时成品照样稀碎）。exam 的嫌疑清单也只是线索，每条回原文读。
- exam 只读 `_regress/` 下的金标与管线产物，不写输入数据；基线报告
  `_regress/exam_baseline_*.json` 与 `exam/**` 是 Agent 迭代循环的禁区（交接书第 7.4 节），
  不得为了让分数好看而改判卷规则。
- 四种判定 `pass / fail / unknown / error`；`unknown` 绝不算 pass，不为数字好看放宽口径。
- 当前基线见 `wiki/12-exam.md` 第 9 节（**NOT GOLD**，2026-10-18 管线产物）。

## BCA 工具测试（`bca/**`）

```bash
.venv/Scripts/python.exe -m unittest discover -s tests -p "test_bca_*.py"
```

- 第 5 场后模型面工具 **22 个**（`python -m bca list`）、**323 tests**；契约门禁在 `tests/test_bca_contract.py`
  （工具名集合/旧名清零/参数分派/未知参数拒绝/CLI UTF-8）。
- 工具面预算 **≈20 是参考线不是硬指标**（用户 2026-10-31：“质量是最不能牺牲的东西”）；准入规则见
  `docs/BCA-工具台-v0.md` §11。
- 巡检类只读工具合并为 `readability_scan(checks=[running_head/chapter_boundary/note_block/quote/readability_sample])`；
  页图读取 `render_page`（page/stitch/contact + bbox 归一化 + binarize）。

## 产物亲读清单（QC 绿之后必做）

1. 解包 EPUB 读 `EPUB/nav.xhtml`：层级嵌套是否与书的目录一致；垃圾条目
   （填空行/表格单元/幻觉词/索引字母/fnref_*）清零。
2. 抽查章首：章标题是否在章首句**之前**（"电影开场十分钟才标开头"即
   病例 023 的运行头顶替）；章首段落是否完整进章。
3. 抽查双目录：同章是否出现编号版+无编号版两条。
4. 抽查分区：Part/Chapter 嵌套是否符合书的真实结构。
5. 翻译书另查：章题译文是否与内容对位（译文错位病例 020）。
6. 特殊排版（第 5 场起）：章首提要框等 `style` 标注是否三格式一致还原——EPUB 解包看
   `div.epigraph`（居中/斜体/边框 CSS）、PDF 看章首居中方框、md 看 `>` 引用块；并确认文字逐字未改。

## 规则层轮测试（第 6 场，2026-10-31）

新增/相关测试（AGENTS 强制链之外）：

- tests/test_convert_rules.py（13）：_unescape_md 正反例 + header 几何分类（运行头/正文位/首现去重/篇形状）。
- tests/test_stage2_rules_p2b_p1b.py（8）：P2-B 页簇去重（跨章重名/同簇重复/目录页/无页码锚点）、P1-B' 篇题救援、正文位 header 闸门豁免。
- tests/test_stage2_rules_notes_boundary.py（22）：R3 章末注识别（数值/①/全角括号/跳号/乱序/长注/目录页/尾部守卫）、R4 前后页边界（收窄/对齐/证据不足）、目录页 title 降格。
- tests/test_stage3_rules_pages.py（4）：R5 前后页 popo 类型对齐（同页匹配/范围外/无 popo/后页）。

实跑：AGENTS 链 11 文件 + 上述 4 文件全部 exit 0；test_structure_rescue 65 过/0 挂。
真书：baci IMPROVED（0 变坏）、born/defend NO_CHANGE；三格式 footnote：defend 213/213、baci 153/153、born 1/1 全找到。
