# 交接书：评测小题 + Agent 自迭代项目（历史文档，已被 2026-10-30 方向取代）

> ⚠️ **【已被取代】本文件描述的是"开发端改规则"的路线，不是项目主线。**
> 主线是**产品内置特化 Agent（BCA）**：Agent 框架 + 工具（MCP）+ 工作流（skills），用户自接 API，
> 逐本修"最后一公里"；判卷器只是 BCA 桌面上权重很高、但**可选**的一个工具。
> **唯一有效的方向与架构文档：`docs/BCA-方向-2026-10-30.md`。**
> 本文件仅作历史与工具参考。下面每一节前都加了【已改判】标注，逐条说明：作废 / 降级 / 仍有效。
> 判卷器的命令、判定口径、误报守卫等**工具层内容仍然有效**，可直接复用。

> 写于 2026-10-29，作者：上一任 Lead（Claude Sonnet 5）。
> 读者：接手的模型（比我便宜、可能不看图）和用户本人（非程序员）。
> 读法：第 0 节 30 秒版必读；第 1 节（怎么跟用户合作）、第 7 节（Agent 循环协议）、
> 第 10 节（自检清单）是**行为约束**，逐条照做；其余是事实与安排。
> 本文里每条"事实"都标了来源：【我验证过】= 我亲自跑过/读过；【subagent 报告】= 别人说的我没复核；
> 【推测】= 判断。第 12 节专门列出我**没验证**的东西，别把它们当事实。

---

## 0. 30 秒版

> ⚠️ **【已改判】本节把两件事混成了一个词"Agent"：①产品内特化 Agent（BCA，逐本修书）——这是主线；
> ②开发端改规则的 Agent——不是主线。** "Agent 改动前后各考一次"降级为**判卷器工具的校准/自测方式**，
> 不是产品主循环。BCA 是"Agent 框架 + MCP 工具 + skills 工作流"，用户自接 API。

1. 项目：`Books_Converter`，把扫描书 PDF 转成 EPUB 的 Windows 桌面工具。仓库根 `F:\MyProjects\Books_Converter`。
2. 目标：做一个能**自己迭代改进转换质量**的 Agent，并用**定量成绩**证明它真的越改越好。
3. 路线（2026-10-29 用户拍板改道）：**放弃**"人工做整本书的完美金标"（个人开发者做不动）。
   改成：用书本身自带的答案（印刷目录、页码、章标题位置）出**很多独立小题**，自动判分。
   Agent 改动前后各考一次，看"哪些题从错变对、有没有原来对的题变错"。
4. 已完成：`exam/` 判卷器 v0（5 个检查模块 + 一键运行 + 改前改后对比），158 项测试全绿，
   并在三本书（baci / born / defend）上跑出了**基线成绩单**（第 3 节）。
5. 还没做：判卷器加固（第 6 节 Round 2）、第一次 Agent 闭环试验（Round 6）。**不要跳步。**
6. 铁律（违反任何一条就停下来问用户）：
   - 不 `git commit` / `git push`，除非用户**明确**要求。
   - `D:\My_Library` 里的书只读，永不覆盖、永不在里面跑管线。
   - 判卷器、金标、基线报告，Agent 循环**不得修改**（第 7.4 节）。
   - 拿不准一律判 `unknown`，**绝不**判 pass（项目铁律 0：失败方向 = 不动作）。
   - 不为了让数字好看而放宽判卷规则。
7. 你只有两个汇报对象：用户（非程序员，要大白话）和未来的你自己（要证据）。

---

## 1. 你是谁、用户是谁、怎么合作

### 1.1 用户
- 仓库所有者，**不是程序员出身**。懂产品、懂书、懂他想要什么，不懂也不想懂实现细节。
- 2026-10-29 他明确说：以前自己在旁边刨根问底追问实现，**对执行是负面的**。
  所以：**把自由度交给 Lead**，你只在最顶层（方法论/取舍）跟他商量，**用他听得懂的话**。
- 他认为 Claude 太贵，改用 DeepSeek Harness。他说 **MinerU / VLM 的 API 费用跟 Claude 比"连零头都不到"**，
  所以**需要跑管线、需要调 VLM 去核对时，不要因为省钱而犹豫**，但仍要告诉他你打算花在哪。
- 他的 subagent 已配置为 `deepseek-flash`（便宜快，质量略弱）。**Lead 做规划/裁决/验收，实现尽量委派。**

### 1.2 汇报语言规则（对用户）
- 用大白话。**术语必须当场用一句话解释**，或者换成类比。别说"fail-to-pass"，说"原来答错的题现在答对了"。
- 先说结论，再说证据，再说需要他拍板的事。每次最多让他拍 1–3 件事。
- 给选项时：**先给你的推荐**，再给主要代价。别列 5 个等价选项让他挑。
- 不要因为他是外行就隐瞒不确定性：不确定就直说"这点我没验证"。
- 汇报模板见第 15 节。

### 1.3 项目的硬规则来源
- `AGENTS.md`（仓库根）：**强制验证链、书库隔离、收尾义务、不擅自 commit**。优先级高于你的任何判断。
- `wiki/00-index.md` + `FIXLOG.md` 头部：动手前读。结构重建语义复杂，别凭感觉改 `stage2_*`。
- 本项目的 `exam/` 是**新增的一层**，**不替代** AGENTS.md 的验证链，只是额外多一把尺子。
  AGENTS.md 里"亲自读产物"这一条依然有效——QC 绿、exam 绿都不等于成品好（病例 019）。

---

## 2. 为什么是现在这条路（决策史，防止你重新发明旧坑）

### 2.1 旧计划（已放弃）
`金标（完美答案）→ 测试集 → 引入 Agent → 用测评标准测 Agent`。
卡死在第一步：用户用 DeepSeek 耗了很久，**一本书的金标都没做出来**——这是在试图自建数据集，个人开发者做不动。
仓库里已有的 5 本"半成品金标"（`_regress/gold/{saint,minfa,baci,defend,born}`）：
两路 VLM 读者 + 云 MinerU 三源合并，约 46–127 页/本标 `low`（低置信），**没有逐页裁决完**。
**处理方式：冻结，当作"半成品参考"，不再追求清零。** 旧规矩依旧有效：`low` 是客观标记，不是 KPI，禁止清零过关（病例 C05）。

### 2.2 业界有没有现成标准（我查过，结论：没有）
- 没有任何公开基准覆盖"整本书结构重建"（目录 → 章首归属 → 脚注 → 跨页合并）全链。【subagent 报告 + 我抽查了 2 个】
- 最接近：ICDAR Book Structure Extraction（2009–2013，约 1000 本书，目录 + 章节到页）——年代老，不测脚注/跨页。【subagent 报告，未复核】
- OmniDocBench（最新 v1.7，2026-04-30，Apache-2.0 代码，数据"仅研究用途"）：单页级，标注页眉页脚/页码/脚注，**不测目录与层级、不测整书**。【我验证过】
- READoc：论文/GitHub 文档转 Markdown，**不含扫描书**。subagent 报告说"3576 文档/27 语言"，官网我核到的是"2233 文档"，**两者矛盾，别引用 subagent 的数字**。【我验证过官网】
- 其余（olmOCR-Bench、MPDocBench、MarathonDocBench、HRDoc、DocHieNet 等）：只能借方法，不能直接用。【subagent 报告】
- **可借鉴的方法论**：SWE-bench 式 fail-to-pass / pass-to-pass（"改完后，原来错的变对、原来对的不许变错"）；
  olmOCR 的"可验证的二值单测"；LLM 当裁判有位置/长度偏置，**不能单独当指标**。

### 2.3 新路线的核心想法（务必理解，否则你会改坏它）

> ⚠️ **【已改判】"用途是对比，不是打分"仍成立，但对比对象改为**同一本书改前 vs 改后**（给 BCA 做验收），
> 不是"开发端改规则前后三本书的分数"。判卷器第一服务对象是 BCA 运行时诊断/验收；
> 金标（gold）只用于**校准判卷器自身**（证明它不误报），不作为产品依赖。
- **题 = 书自带的、可独立判对错的小事实**。例如"印刷目录说《第四章》在扫描页 185，管线输出里这个标题是不是在 185 页？"
- 不需要整本书的完美答案，只要每道题自己能判。成绩 = 一串小题的通过率 + 一堆"不该出现"的嫌疑清单 + 防删内容的召回尺。
- **用途是对比，不是打分**：改前一份报告，改后一份报告，`compare` 给出
  `IMPROVED / NO_CHANGE / REGRESSION`。绝对分数意义有限，**变化**才有意义。
- **判卷器本身会错**（第 11 节有三次实例）。所以判卷器自己也要被测（Round 2 的"负向对照"）。

### 2.4 关于 worktree（git 的独立副本）

> ⚠️ **【已改判】** worktree + "Agent 在 worktree 里改转换代码"是**开发端辅助流程，不是主线**。
> BCA 修的是**单本书的转换产物**（structure/块表/XHTML 等），在用户的工作目录里；
> 靠备份 + diff + 回滚 + 硬不变量兜底，**不改仓库源码**。
- 用户问"要不要新开 worktree"。我的回答：**现在不用**；**Agent 开始改转换代码做实验时才需要**。
- 原因：worktree 只含**已提交**的内容。目前 `exam/` 和一大堆其他改动都**未提交**，且 `_regress/` 被 gitignore，
  副本里没有书和金标。所以开 worktree 之前要先过两关（见第 6 节 Round 5 / 第 13 节 G1）：
  ① 用户批准提交 `exam/`；② 让 `exam` 能通过环境变量找到主目录的 `_regress/`（现在路径写死在仓库根下）。

---

## 3. 现状快照（2026-10-29）

### 3.1 仓库状态
- 分支 `main`，最近提交 `f6b7fc5`（2026-09-28，v2.0.1）。**之后的所有工作都未提交。**
- 未提交的已有改动（**不是我做的，别动**）：百度 Unlimited-OCR 2 云引擎（`stage1_unlimited_ocr.py`、
  `tests/test_stage1_unlimited_ocr.py`、`wiki/11-unlimited-ocr2.md`、`config.py`/`pipeline.py`/GUI 若干文件、FIXLOG 064 等）。
  状态：单测 15/15 + GUI 测试通过，**真书联调未做（缺 AK/SK）**。
- 本轮新增（未提交）：`exam/`（8 个 py 文件 + SPEC.md）、`tests/test_exam_{toc,prop,recall,run}.py`、本文档、记忆文件。
- 可能还有 `docs/gold/`、`docs/dossier/`、`HANDOFF.md`（旧）等未跟踪文件，都是前几轮的产物。

### 3.2 `exam/` 文件清单
| 文件 | 作用 |
|---|---|
| `exam/SPEC.md` | 实现规格与铁律（给 subagent 的硬约束）。末尾有 v0.2 变更记录。 |
| `exam/common.py` | 公共工具：`norm`（NFKC+小写+只留字母数字汉字）、`title_match`、`label_strip`、`similar`、判定常量、`GOLD_ROOT`。 |
| `exam/build_questions.py` | **出题**：金标目录 + 金标正文页 → 目录小题（JSONL）。 |
| `exam/toc_exam.py` | **判分**：目录小题 vs 管线 `popo_blocks.json`（附带算 EPUB 导航命中 `in_nav`）。 |
| `exam/prop_checks.py` | **无金标嫌疑清单**：标记泄漏 / 跨页重复 / 页眉页脚泄漏 / **最终 EPUB 残留**。 |
| `exam/text_recall.py` | **防删内容尺**：金标高置信页的文字召回率与多余率。 |
| `exam/run_all.py` | 一键跑上面全部，出合并报告 JSON（含 `headline`）。 |
| `exam/compare.py` | 对比两份报告 → `IMPROVED / NO_CHANGE / REGRESSION` + 原因。 |

### 3.3 基线成绩单（管线输出 = `_regress/night-batch/{baci,born,defend}`，2026-10-18 生成，**NOT GOLD**）
报告文件：`_regress/exam_baseline_{baci,born,defend}.json`。以下数字我**亲自核过**（baci 的题目逐条核过）。

| 书 | 目录题 对/错 | 嫌疑 | 召回中位/p10 | 召回<0.8 的页 | 多余>0.35 的页 |
|---|---|---|---|---|---|
| baci 八次危机 | 69 / 2 | EPUB 残留 1 | 1.0 / 0.992 | 1（p72，召回 0.73） | 0 |
| born | 24 / 0 | EPUB 残留 1 | 1.0 / 1.0 | 0 | 1（p376，多余 0.83） |
| defend | 15 / 0 | 跨页重复 1 + EPUB 残留 2 | 1.0 / 0.995 | 0 | 0 |

出题数（baci 我核过；其余【subagent 报告】）：saint 34 条目→8 题，minfa 260→236，baci 73→71，defend 16→15，born 28→24。
被跳过的条目 = 金标正文页无法佐证，**既不算对也不算错**（这是有意的：宁可少出题，不冤枉管线）。

### 3.4 已确认的真问题（判卷器揪出来的，我对照管线输出核过；**根因未查，未修**）

> 📌 **【2026-10-29 深夜补】根因已查清（都有复现脚本），登记 FIXLOG 065–069；仍未修（待定）。
> 这些案例现在是判卷器的校准样本、"BCA 该修什么"的样本。**
| # | 书/位置 | 现象 | 同类病例 |
|---|---|---|---|
| P1 | baci p251 | "第二部分"被管线当成**普通正文块**（type=text, level=-1），没成标题；紧跟的篇名块是 title | 篇标题掉级（判例库 C04） |
| P2 | baci p253 | 目录里的"引言"，管线 p253 **整个没有**这个标题（第一个块直接是"以下文字是…"）。注意金标页把它标成 text 不是 heading，所以这是"标题被吞"，不是"掉级" | 新类型 |
| P3 | baci chapter_009 / defend front_04、back_00 | 最终 EPUB 正文里残留 `$^{①}$` / `^{26}`（脚注上标没转成脚注链接） | 标记泄漏（C01 的变体） |
| P4 | born chapter_017 | 最终 EPUB 里出现 `\$3`（转义的美元符） | 标记泄漏变体 |

### 3.5 待复核的嫌疑（**我没看**，第 6 节 Round 1 负责）

> 📌 **【已复核】三条全部是判卷器误报，已按"宁可漏报"加窄守卫 + 测试 + 重跑基线（`exam/SPEC.md` v0.3）。**
- defend p327：跨页重复嫌疑。片段像**索引页**（人名+页码串）——很可能是判卷器误报。
- born p376：多余率 0.83，subagent 说"管线重复对白"，**我没核**。
- baci p72：召回 0.73，subagent 说"表格被管线归为 table 所以没进比较窗口，非口径 bug"，**我没核**。

---

## 4. 仪器说明书（exam 怎么用、各判定什么意思）

> ✅ **【仍有效】** 本节的命令、判定口径、出题规则、误报守卫全部有效——在 BCA 时代，这套工具就是
> BCA 桌面上的"诊断器/验收器"。唯一变化是**服务对象**：从"开发端比分数"改为"BCA 的运行时诊断与验收"。

### 4.1 运行（**在仓库根执行**；Windows + Git Bash）
```bash
# 一键体检一本书（--book 是金标书键，--run 是管线输出目录）
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -m exam.run_all --book baci --run _regress/night-batch/baci --out /tmp/after.json
# 改前改后对比（两份 run_all 报告）
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -m exam.compare --before _regress/exam_baseline_baci.json --after /tmp/after.json
# 只出题 / 只判分 / 只体检（调试用）
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -m exam.build_questions --book baci --out /tmp/q.jsonl
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -m exam.toc_exam --questions /tmp/q.jsonl --run _regress/night-batch/baci
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -m exam.prop_checks --run _regress/night-batch/baci
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -m exam.text_recall --book baci --run _regress/night-batch/baci
# 测试（unittest，不用 pytest）
for t in toc prop run recall; do PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe tests/test_exam_$t.py; done
```
**不要加 `python -I`**：`-I` 会无视 `PYTHONIOENCODING`，中文输出变乱码（我踩过，第 11 节）。

### 4.2 四种判定
`pass / fail / unknown / error`。`unknown` = 判卷器没把握（缺信息、题有歧义）；`error` = 产物读不出来。
**`unknown` 和 `error` 绝不能被算成 pass**，也不该被当成"没事"忽略——`compare` 里 pass→unknown 算"变坏"。

### 4.3 目录小题怎么出（最容易被改坏的部分，读懂再动）
1. 目录条目（`gold/v1/toc.json`）**只负责指路**（给出 `hint_page`），**不决定题目文字和页码**。
2. 到金标正文页（`gold/v1/pages/pNNN.json`）去找"佐证"：候选 = 该页的 heading 块 + 前 3 个"合格的短 text 块"
   （排除 page_number/header/footer/toc_entry/blank/footnote/caption/image/table）+ 相邻两个候选的拼接。
   `page_type=="toc"` 或 `refused` 的页不产生候选。
3. 搜索窗口：`hint_page`、`+1`、`+2`（只往后）。因为有的书章号单独一页、标题在下一页（born p191/p192）。
4. 佐证成立 = `title_match(目录文字, 候选)` 或 `similar >= 0.85 且两者 norm 后长度都 >= 6`。
5. **题目文字取金标正文页上的用词**（不是目录用词）；佐证不到 → **不出题**，计入 `skipped_uncorroborated`。
6. 题号按目录条目顺序号生成（`<book>-toc-NNN`），跳过的号不重排——改前改后同一条目的题号稳定。

`title_match` 四条规则（`exam/common.py`）：① norm 相等；② 去掉"第X章/Chapter N/Part N"标签后剩余部分相等且长度≥3；
③ 较短者≥4 字且是较长者的子串且占比≥0.7；④ 一方是纯标签（"第四章"），另一方以它开头。
**已知宽松点**（测试里有明确断言）："Chapter 7: Fufi" 与 "Chapter 8: Fufi" 会判为匹配，靠"同一页出题"兜底。
**不做重音折叠**：`François` 与 `Francois` 不匹配（有意；要做就整个 `norm` 一起改并重跑全部基线，别只改一处）。

### 4.4 判分的严格口径
- 标题必须出现在**金标页码**上，**差 1 页也算 fail**，不容差。
- 管线侧"标题块"= `type=="title"`；找不到才退而接受 `type=="text"` 且 `level` 在 1~6。`level=-1` 的 text 不算标题（这正是 P1 能被抓出来的原因）。
- 比对前先把 `<|txt_split|>` 换成空格（管线内部分隔符）。

### 4.5 `compare` 的裁决规则（失败方向 = 不放行）
`REGRESSION` 只要满足任一：有题 pass→(fail/error/unknown)；出现新嫌疑；召回中位数降超 0.02；
有页召回降超 0.05；任一份报告缺关键部分。否则有题 fail→pass 或嫌疑消除 → `IMPROVED`；否则 `NO_CHANGE`。
`toc_missing`（改前有题、改后没了）**不算 fixed 也不算 broken**，单独列出——说明出题规则变了，报告不可比（见 Round 2 的 `INCOMPARABLE`）。

### 4.6 嫌疑清单（`prop_checks`）每项的意思与已调教的误报守卫
| 检查 | 查什么 | 已加的"宁可漏报"守卫 |
|---|---|---|
| `marker_leak` | 正文/标题/脚注块里的 `$..$`、`^{}`、`\circ` 等、`<br>`、`**粗体**` | `$` 总数为奇数不报（货币）；**脚注上标 `$^{①}$` / `^{26}` 整体抹掉再查**（中间稿的约定，不是泄漏）；table/image 块不查 |
| `cross_page_dup` | 上页最后一个 text 块与下页第一个 text 块的最长公共子串 ≥20 字 | 自然续写（重叠贴着上页末尾和下页开头）不报；**拉丁字母为主的重叠要 ≥60**（英文去空格后常见短语太容易撞） |
| `header_leak` | 同一短文本在 ≥6 个不同页的页顶/页底反复出现（数字抹掉后聚合） | bbox 坏掉的块跳过；边缘占比 <80% 不报 |
| `epub_residue` | **最终 EPUB** 里还残留的脚注上标 / 行内数学 / `\$` / LaTeX / Markdown 粗体 | 跳过 nav.xhtml；每类每文件最多 5 条；奇数 `$` 不报 |
**嫌疑 ≠ 对错裁决**。它们是给人/Agent 复核的线索，每条都要回原文读。

---

## 5. 待办总账（按优先级；从这里取活）

> ⚠️ **【已降级】** 本表按旧路线排。其中"判卷器加固/报告版本号/环境变量/误报守卫"**仍然有用**
> （BCA 的工具必须可靠）；"噪声底""期末考防过拟合""工作流 worktree"属于开发端循环，**降级为历史参考**。
> 新待办见 `docs/BCA-方向-2026-10-30.md`。

| 优先级 | 事项 | 所属 Round |
|---|---|---|
| P0 | 复核 3 个未看的嫌疑（第 3.5 节），误报则加守卫+测试，真问题则进 P 列表 | 1 |
| P0 | 把 P1–P4 向用户报告（大白话），获准后追根因并修，登记 FIXLOG 065+ | 1 |
| P0 | `exam` 报告加 `exam_version`，`compare` 版本不同时返回 `INCOMPARABLE` | 2 |
| P0 | 判卷器的"负向/正向对照"自测（第 6 节 Round 2） | 2 |
| P0 | 噪声底测量：同一缓存重跑 3 次，找出"会抖"的题 | 4 |
| P1 | `GOLD_ROOT` 支持环境变量 `EXAM_REGRESS_ROOT`（worktree 前置条件） | 2 |
| P1 | saint 只出 8 题：利用金标 `printed_page_offset_body` 推 hint_page | 2 |
| P1 | 新题型：金标页眉泄漏、EPUB 章首顺序、nav 层级、脚注数量、跨页合并 | 3 / 7 |
| P1 | saint / minfa 产出管线输出（留作"期末考"，Agent 不可见逐题结果） | 4 |
| P2 | defend "Foreword: 作者名" 因目录文字带作者名佐证不上而被跳过（可接受，可不修） | — |
| P2 | `wiki/12-exam.md` + `wiki/00-index.md` 加一行；`wiki/03-verification.md` 加 exam 一节 | 1 |
| 挂账 | 百度 Unlimited-OCR 真书联调（要用户的 AK/SK）；MiniCPM-OCR 评估（第 13 节 G6） | 后 |

---

## 6. 路线图与安排表

> ⚠️ **【整体降级为历史参考】** 本路线图是"开发端改规则"的排期，不是 BCA 主线。
> - Round 1（本轮回执见第 17 节）：已完成，事实仍有效；
> - Round 2（判卷器加固）：**仍要做**——判卷器是 BCA 的工具，工具必须可靠；
> - Round 3–4（新题型/噪声底）：题型与检查仍可复用，但"期末考防过拟合"属开发端循环，降级；
> - Round 5–7（worktree 改规则、第一次 Agent 闭环、产品化）：**不是主线**。新的路线（BCA 定义 → 工具层 → 工作流 → 第一本真书闭环）见 BCA 方向文档。

> 没有死线。每一轮有**退出条件**；没满足，不进下一轮。每轮结束写一段 5 行内的"进展摘要"给用户。
> 工作量用"半天/一天"粗估（以你的速度为准）。

### Round 1 — 收尾与上报（约半天；不写新功能）
**目标**：把本轮留下的疑点和已确认问题钉死，向用户汇报一次。
1. 开工自检（第 10.1 节）。
2. 复核第 3.5 节三个嫌疑：
   - 取法：用 Python 读 `_regress/night-batch/<book>/popo_blocks.json`（**别用 Read 整读，它约 54 万 token**），
     打印目标页±1 的块；再读对应金标页 `_regress/gold/<book>/gold/v1/pages/pNNN.json`。
   - **你如果看不了图**：不要猜。把页号整理成"待用户/VLM 判读短清单"（见第 12.3 节），别硬下结论。
   - 判定为**误报** → 在 `exam/prop_checks.py` 或 `text_recall.py` 加窄守卫（失败方向=少报）+ 测试 + 重跑三本基线。
     例：defend p327 是索引页，可加"重叠段数字占比≥15% 不报"，**但必须带正反例测试**。
   - 判定为**真问题** → 加入 3.4 的 P 列表。
3. 向用户用大白话报告 P1–P4（模板：第 15 节）。**这是 AGENTS.md 的规定：自检发现问题先报告，不要闷头改。**
4. 用户同意后，对每个 P 追**根因**（读 `stage2_common.py` / `stage3_epub.py` 相关函数，找守卫链），
   小修走 AGENTS.md 强制验证链；大改要先问用户。每个 P 登记一条 FIXLOG（编号从 **065** 起，现状 064 为 Unlimited-OCR）。
   FIXLOG 格式：现象 → 根因链 → 修补点（文件：函数）→ 回归证据 → 状态；没修的也要登记为"挂账"。
5. 写 `wiki/12-exam.md`（本文第 4 节的精简版 + 指向本文）；`wiki/00-index.md` 表格加一行；`wiki/03-verification.md` 加"exam 小题"一节。
6. 更新记忆文件（第 10.3 节）。
**退出条件**：三嫌疑各有结论；P1–P4 已报告并有处置计划；wiki 已更新；四个 exam 测试仍全绿。

### Round 2 — 加固判卷器（约一天）
**为什么必须先做**：判卷器本身已经错过一次（第一版 5 题错 3 题是题错）。拿一把没被检验过的尺子去评 Agent，Agent 会学会钻尺子的空子。
1. **负向对照自测** `tests/test_exam_selfcheck.py`：从 baci 的 `popo_blocks.json` 读入内存，造"故意弄坏"的版本写到 `tempfile` 目录，
   断言判卷器**必须**抓到：
   - 删掉 10 个 title 块 → `toc_exam` 多 ≥10 个 fail；
   - 所有块 `page` 加 1 → 目录题大面积 fail；
   - 把某页最后一个 text 块复制到下一页开头 → `cross_page_dup` 新增；
   - 往某 text 块插入 `$x^{2}$` → `marker_leak` 新增；
   - 删掉某页 50% 的 text 块 → 该页召回 <0.8；
   - 某页塞 40% 无关文本 → 该页多余率 >0.35。
   **绝不写入 `_regress/night-batch`**，只写临时目录。
2. **正向对照**：把 p251 的"第二部分"text 块改成 `type=title`（内存里改），断言 `toc_fixed` 含 `baci-toc-043`，`compare` 给 `IMPROVED`。
   这证明"修好了真问题，尺子能看见"。
3. **报告版本号**：`run_all` 在报告里写 `exam_version` = `exam/*.py` 源码拼接的 sha256 前 12 位 + 题集 sha256 前 12 位。
   `compare` 发现两份报告 `exam_version` 不同 → 直接返回 `verdict: "INCOMPARABLE"`，`reasons` 写"判卷器已变化，需重跑基线"，**不给 IMPROVED/REGRESSION**。
   然后**重跑三本基线**覆盖 `_regress/exam_baseline_*.json`。
4. **环境变量**：`common.GOLD_ROOT = Path(os.environ.get("EXAM_REGRESS_ROOT", REPO_ROOT/"_regress"))/"gold"`；加测试（临时目录 + 设环境变量）。
5. saint 出题率：`gold/v1/toc.json` 顶层有 `printed_page_offset_body`；用它把 `printed_page` 换算成 `hint_page`，仍必须过正文页佐证。加测试；重算 saint 出题数。
6. 更新 `exam/SPEC.md` 末尾变更记录。
**退出条件**：自测测试全绿；`compare` 的 `INCOMPARABLE` 可用；基线已重跑；`exam_version` 出现在三份报告里。

### Round 3 — 新题型 A（约一天）：两类最便宜、最有价值的
每个新模块都遵守 `SPEC.md` 的铁律（只读、只用标准库、拿不准判 unknown、带测试），**上线前必须在三本真书上跑一遍并人工读前 10 条结果**（第 9.3 节）。
- **A1 金标页眉泄漏**：金标页有 `running_head` / `header` 块（真值）。题 = "这页的书眉文字不应出现在管线正文块里"。
  比现有 `header_leak` 的"频次启发式"精确得多。输入金标页 + 管线块；判定：书眉 norm 文本（≥4 字）出现在同页 `text` 块内容里 → fail；**位于页顶页底的 `header` 型块不算**。
- **A2 EPUB 章首顺序**：解包 EPUB，对每个章节 xhtml，第一个 `<h1~h6>` 必须出现在第一个 `<p>` 之前（病例 023 "运行头顶替章标题"的守卫）。
  fail 条件保守：只有当章节文件里**存在**标题元素且它**排在首段之后**才 fail；没有标题元素 → `unknown`（可能是前言页）。
**退出条件**：两模块 + 测试 + 并入 `run_all` 的 headline；基线重跑；`exam_version` 变更后三份基线已更新。

### Round 4 — 噪声底 + 期末考素材（约一天；需要用户一个决定 G2）
1. **先重建"零号基线"**：现在的 `night-batch` 输出生成于 2026-10-18，**当时的代码 ≠ 今天的工作树**。
   必须用**今天的代码**把 baci/born/defend 各重跑一遍（复制到 `_regress/agent-runs/iter-000/`，见第 7.3 节），
   以它为"零号基线"。否则 Agent 的改动和代码漂移混在一起，分不清。
2. **噪声底测量**：同一份 Stage 1 缓存，重跑 Stage 2+3 **三次**（Stage 2 有 LLM，可能不确定）。
   统计每道题三次的结果；**三次结果不一致的题标为 `flaky`**。`compare` 增加：`flaky` 题的变化**单列**，不计入 `toc_fixed/toc_broken`，
   也不触发 REGRESSION（但要在摘要里写出来）。
3. **期末考素材**：对 saint、minfa 各跑一次管线（输入 `_regress/gold/<book>/source.pdf`，输出到 `_regress/exam-runs/<book>/`）。
   引擎选哪个 → 问用户（G2）。**费用不用顾虑，但要先告诉用户你要跑什么、预计多久**。
4. 期末考规则：saint/minfa 的**逐题结果 Agent 不得查看**，只准看汇总数字（见第 8 节）。

**退出条件**：零号基线 + 噪声底报告出炉；期末考输出就位；`compare` 支持 flaky。

### Round 5 — Agent 循环的前置设施（约一天；需要用户 G1）
1. **G1**：请用户批准 `git commit`（只提交 `exam/`、`tests/test_exam_*.py`、`docs/exam/`、wiki 新页；**不含**他原有的 Unlimited-OCR 等改动；若分不开就先问）。
   **没批准就不能进 worktree，也不能提交。**
2. 写 `exam/guard.py`：给定 worktree 路径，检查 `git diff --name-only <基线提交>` 是否触碰**禁区**（第 7.4 节）。命中 → 退出码非 0 并列出文件。加测试。
3. 写 `exam/loop_check.py`：一键执行一次迭代的"验收"——跑单测链 → 跑 `run_all`（三本 dev 书）→ `compare` → 汇总成一页中文摘要 + 通过/不通过。
   这样 Agent 不需要自己拼命令（弱模型自己拼命令容易漏步骤）。
4. 实地验证"管线复跑的目录布局"（第 12.2 节标为**未验证**）：在 `_regress/agent-runs/iter-000/baci/` 上试跑，
   把真实可用的命令写进 `wiki/12-exam.md`。
5. 建 worktree：`git worktree add ../Books_Converter-agentlab -b agent-lab/iter-001`（在 `main` 的新提交上）。
**退出条件**：`guard.py`、`loop_check.py` 有测试且可用；一条经过验证的"复跑命令"已写入 wiki；worktree 就位。

### Round 6 — 第一次 Agent 闭环试验（约一天，**用户全程在场**）

> ❌ **【已作废为"主线试验"】**"第一次 Agent 闭环"不应是开发端 Agent 改规则，而应是 **BCA 修一本真书**。
> P1 可作为判卷器的校准案例保留。
- **只打一个靶子：P1（baci p251"第二部分"被当正文）。** 它是真问题、范围窄、有现成的正向对照。
- 严格按第 7 节协议走一遍，**每一步都留记录**，最后给用户看"这一轮到底发生了什么"。
- **成功定义**（四条全满足才算）：① `compare` = `IMPROVED` 且 `toc_fixed` 含 `baci-toc-043`；② `toc_broken` 为空且 `prop_new` 为空；
  ③ 召回不退；④ AGENTS.md 强制验证链全绿 + 亲读了 nav 并写了读后结论。
- **失败也是有价值的结果**：记录"Agent 卡在哪一步"，那才是后面要改的东西。

### Round 7 及以后（按用户意愿）

> ⚠️ **【部分方向正确，需澄清】**"MCP+skill"正是 BCA 的交付形态（工具=MCP，工作流=skills）——这点对；
> 但被产品化的是 **BCA 的修书循环**，不是开发端刷分循环。
> "不做通用自主 Agent"要澄清：否决的是**自主改代码/改规则**；**用工具修书的特化 BCA 就是目标**。
- 逐个靶子推进（P2、P3、P4…），每轮一个；每 3 轮做一次期末考（第 8 节）。
- 新题型 B：nav 层级一致性、脚注数量/锚定、跨页段落合并（设计难度高，先写设计稿给用户看）。
- MiniCPM-OCR 与 MinerU 同批题对比（G6）。
- 把"循环"产品化（MCP/skill/GUI 的"AI 检修"按钮）——参考 `docs/dossier/04-agentization.md`，那里的结论是：
  先做 MCP+skill（外部 Agent 驱动），再做 GUI 固定流程，**不做通用自主 Agent**。这一步要等循环证明有效后再谈。

---

## 7. Agent 自迭代协议 Loop v0（Round 6 起使用）

> ⚠️ **【已改判为开发端辅助流程】** 本节 protocol 是"人写任务书 → Agent 在 worktree 改规则"，
> **不是 BCA 架构**。可迁移的只有纪律：失败方向=不动作、禁区检查、回归即止损、人审产物。
> BCA 的角色/工具/工作流见 `docs/BCA-方向-2026-10-30.md`。

### 7.1 角色
- **Lead（你）**：选靶子、写任务书、审结果、对用户负责。**不亲手大段写实现。**
- **Implementer（deepseek-flash subagent）**：在 worktree 里按任务书改代码。
- **Verifier**：`exam/loop_check.py` + AGENTS.md 单测链。**Implementer 不得自己宣布"通过"。**
- **用户**：只在 G 门（第 13 节）拍板，以及最后一步"是否合入"。

### 7.2 一次迭代的 12 步（缺一步就不算一次完整迭代）
1. **选靶**：读最新 dev 报告，挑**一类**失败（不是一道题）。写下：靶子 id、现象、涉及书页。
2. **写任务书**（模板第 9.1 节）：限定可改文件范围、写死验收命令、写死禁区。
3. **根因调查**（Implementer）：读管线产物与 `stage2_*` 相关函数，输出"现象 → 根因链"，**附证据（文件:行号、产物片段）**。
   根因不明确不许进下一步；连续 2 次没查出根因 → 升级给 Lead。
4. **提案**：最小补丁，一句话描述；必须说明**失效时会怎样**（铁律 0：只能是"不动作"）。
5. **Lead 审提案**：不合格（会乱动作 / 范围过大 / 改了既有语义）→ 打回；涉及"改变既有语义/新匹配范式" → 上报用户批准（AGENTS.md 规定）。
6. **实现**（Implementer，仅在 worktree 内）；新规则必须带新测试（正例 + 反例）。
7. **禁区检查**：`python -m exam.guard <worktree>`，非 0 即作废。
8. **单测链**：AGENTS.md 列的全部测试 + 4 个 exam 测试，**必须全绿**。
9. **复跑**：把 `iter-000` 的缓存复制为 `iter-NNN`，用 `--skip-mineru`（复用 Stage 1）重跑 Stage 2+3，三本 dev 书各一次。
10. **判卷**：`loop_check` → `compare(零号基线, 本轮)`。**只接受 `IMPROVED`**；`NO_CHANGE` = 没效果；`REGRESSION`/`INCOMPARABLE` = 作废。
    `flaky` 题的变化单列，不计功。
11. **亲读**（AGENTS.md 规定）：解包 EPUB，读改动涉及章节的 nav 层级和章首；把"改前/改后 nav 的差异"贴进记录并写 3 句读后结论。**QC/exam 全绿不算数。**
12. **登记与上报**：写 FIXLOG 草稿；用大白话给用户一页摘要；**等用户说"合入"**才合；**合入前不 commit。**

### 7.3 目录与命名
- 迭代工作区：`_regress/agent-runs/iter-NNN/<book>/`（被 gitignore；每次迭代一份拷贝，**绝不在 `night-batch` 里就地重跑**，会覆盖基线）。
- 迭代日志：`_regress/agent-runs/log.jsonl`，每次迭代追加一行：
  `{iter, ts, target, files_changed, tests_ok, compare_verdict, toc_fixed, toc_broken, prop_new, flaky_changes, recall_delta, human_read_done, outcome}`。
- 零号基线：`_regress/agent-runs/iter-000/`（Round 4 建）。

### 7.4 禁区（Agent 循环**不得**修改；`guard.py` 强制检查）
- `exam/**`、`tests/test_exam_*.py`
- `_regress/gold/**`、`docs/gold/**`、`_regress/exam_baseline_*.json`、`_regress/agent-runs/iter-000/**`
- `AGENTS.md`、`FIXLOG.md` 里已有条目（只能在末尾追加新条目）、`version.py`、`gui/**`
- 任何"降低阈值 / 跳过测试 / 删除题目 / 改 `norm`/`title_match`"的改动。
> 如果你（Lead）确实认为判卷器有 bug 需要改——**那是另一件事**：单独开一轮（像 Round 2），改完重跑所有基线并更新 `exam_version`，**不得在 Agent 迭代中顺手改**。

### 7.5 预算与刹车
- 同一靶子最多尝试 **3 次**，仍无 `IMPROVED` → 停，写"失败复盘"，交 Lead 决定放弃/换思路/问用户。
- 每次会话最多完成 **2 次**完整迭代，别连续打，留时间人读。
- 任意一次 `REGRESSION` → 立即停止该靶子并回滚（丢弃 worktree 的改动），先分析再动。
- 发现自己想"微调阈值让它过" → 这是作弊信号，停，回读第 8 节。

---

## 8. 防作弊（Goodhart）清单——Agent 一旦有了分数就会想办法刷分

> ⚠️ **【主体已改判】** 本清单防的是"开发端 Agent 刷分数"。BCA 时代要防的是
> **"BCA 删内容/造假修复/绕过硬不变量/把坏产物说成好的"**。
> 其中"内容召回防删""亲读产物""书名页码特判打回"仍然适用，改为约束 BCA 的**产物修改**。

| 作弊手法 | 本项目的防线 |
|---|---|
| 删内容让"多余"和"嫌疑"变少 | `text_recall` 召回率；`compare` 召回中位数降 >0.02 或任一页降 >0.05 → REGRESSION |
| 把可疑块一律标成 title 让目录题通过 | 看 `prop_new`、`toc_broken`；**亲读 nav**（垃圾条目清零是 AGENTS.md 的验收项）；A2 章首顺序 |
| 对着 dev 三本书写特判（如 `if "八次危机" in title`） | 代码评审：任何包含书名/页码常量的补丁**一律打回**；**期末考**（saint/minfa 汇总分）|
| 改判卷规则/题库/阈值 | 禁区 + `guard.py` + `exam_version`（改了就 `INCOMPARABLE`） |
| 只修会抖的题（`flaky`） | `flaky` 单列不计功 |
| 把失败变成 `unknown` | `compare` 把 pass→unknown 算 broken；`unknown` 总数上升要在摘要里写 |
| 只看 dev 变好，忽略泛化 | 每 3 次迭代跑一次期末考；**dev 变好而期末考变差 = 过拟合信号，立即停** |

**期末考纪律**：saint/minfa 的报告 JSON 里逐题结果**不得被 Agent 打开**。`loop_check.py` 对它们只打印汇总（pass 数/fail 数/嫌疑总数/召回中位数），**不打印题目**。
（同一文件系统里无法技术性隔绝，这是**流程约束**；违反了就在日志里如实写"期末考已污染"，该书从此降级为 dev。）

---

## 9. 委派与验收手册（怎么用便宜的 subagent 而不被坑）

### 9.1 任务书模板（照抄，填空）
```
你是实现工程师。先完整阅读 <SPEC/本文件路径>（硬约束，违反即返工），再阅读 <相关现有文件，注明只读/可改>。
【背景】<2~4 句：为什么要改。附一个真实失败样例的位置，如"baci p251"。>
【改动范围】只允许修改：<文件列表>。不得修改：<禁区>。
【要求】<逐条、可验证。数字写死（阈值/长度/条数）。每条规则写"失效时怎样"。>
【测试】<至少覆盖哪些正例/反例/边界；用手造数据，不依赖 _regress>
【自检并汇报】运行 <逐条完整命令>；汇报（≤N 字）：<要的数字>；如与预期不符，如实写，不要为凑数改规则。**列出你偏离任务书的地方。**
不要 git commit。
```
要点：**写死数字、写死命令、写死禁区、要求报告偏离**。弱模型最常见的问题是"悄悄改变要求"。

### 9.2 验收 subagent 的交付（每次都做，别信汇报）
1. `git status --short`：只应新增/修改任务书允许的文件。出现别的 → 追问并回滚（用 Read 看内容后再决定，**别直接 `git checkout`**，先 `git status` 确认没有用户的未提交工作被波及）。
2. **自己重跑**全部相关测试，别抄汇报里的"N 项通过"。
3. **读代码**：至少读核心函数，对照任务书逐条核对（本次发现过：subagent 把"前 3 个块"改成"前 3 个合格短 text 块"——合理，但是偏离）。
4. **在真实数据上跑，读真实输出**（第 9.3 节）。单测全绿 ≠ 在真书上没问题。
5. 数字交叉验证：用另一条独立路径算一遍（如自己写 10 行 Python 数数）。

### 9.3 新检查上线的"读样本"规程（本次最重要的经验）
- 对**每本**可用的真书输出跑；
- 先看**总数**是否离谱（本次：英文书 81 条跨页重复、两本书各 130+ 条标记泄漏——一看就不对）；
- 再把 findings **按类别分组**，每组至少读 5 条原文，判断"真问题 / 误报"，写下误报的共同特征；
- 误报共同特征 → 加**窄守卫**（失败方向=少报）+ 测试 → 重跑 → 再读。
- 一个检查在真书上"零发现"也要怀疑：用负向对照（Round 2）证明它**能**抓到东西。

### 9.4 当 subagent 连续 2 次做不对
别再重复发同样的提示词。你自己读它的产物，找出**它误解了哪一句**，改写那一句（给反例）再发；仍不行就自己动手做这一小块。

---

## 10. 自检清单

### 10.1 每次开工（逐条做完再动手）
- [ ] 读本文件第 0、3、13 节；读 `AGENTS.md`；读 `FIXLOG.md` 头部 30 行。
- [ ] `git status --short` 看有没有**别人/用户新动的文件**（不是你的就别碰）。
- [ ] 跑 4 个 exam 测试 + `tests/test_structure_rescue.py`，确认起点是绿的。红的先查，别叠加改动。
- [ ] 确认你正在处理哪个 Round / 哪个靶子；不在路线图上的活**先问用户**。
- [ ] 若要跑管线：确认 `.env` 存在（**不要打印其内容**，里面是密钥），确认输出目录在 `_regress/` 下，**不在 `D:\My_Library`**。

### 10.2 交付给用户之前（逐条打勾）
- [ ] 所有相关测试**我自己重跑过**且全绿。
- [ ] 改动只在允许的文件里（`git status` 核过）。
- [ ] 新规则带正例+反例测试。
- [ ] 在真书上跑过并**读了样本**（不是只看统计）。
- [ ] 若改了判卷器：基线已重跑、`exam_version` 已更新、`compare` 不会拿新旧报告混着比。
- [ ] 若改了管线：AGENTS.md 强制验证链全跑；**亲读 EPUB nav 与章首**。
- [ ] FIXLOG 已登记（含挂账项）；语义变化已同步 `wiki/`。
- [ ] 如果交付物要让用户在 GUI 里验收：用户实际运行的 dev 实例已重启并加载最新源码（AGENTS.md 规定）；本项目的 exam 不涉及 GUI，所以通常不适用。
- [ ] 汇报里**没有**我没验证过的东西被写成事实。
- [ ] 没有 commit / push。

### 10.3 收工
- [ ] 更新记忆文件：目录 `C:\Users\20995\.claude\projects\F--MyProjects-Books-Converter\memory\`（若换了 harness，记忆路径以新 harness 为准；
      内容要点：用户协作偏好、当前 Round、已做/未做、G 门状态）。
- [ ] 在 `_regress/agent-runs/log.jsonl`（若已启用）追加记录。
- [ ] 给用户的摘要 ≤ 10 行，包含：做了什么、结果、下一步、需要他拍板的事。

---

## 11. 本次踩过的坑（别再踩）

1. **spec 里写错事实会被 subagent 忠实执行**。我一度写成"测试风格用 pytest"，实际仓库用 `unittest`——派活前核对过，才没出错。
   → 任务书里凡涉及仓库现状的陈述，派之前先 grep/读文件确认。
2. **单测全绿，真书上却满屏误报**。第一版 `prop_checks` 在 3 本书上报 130 / 142 / 81 条，绝大多数是误报（脚注上标是中间稿约定；英文去空格后 20 字太容易撞）。
   只有真的读了样本才发现。→ 第 9.3 节。
3. **判卷器自己也错**。第一版目录题在 baci 上 5 题判错，我对照页图后发现 **3 题是题错**：
   ① 金标目录把"1988"误转写成"1989"（页图为证：baci p138）；
   ② 金标目录的页码指向"只印章号的页"（born p191 整页只有大号"10"，章名在 p192）；
   ③ 目录文字与正文标题措辞/前缀不同（"Chapter 7: Fufi" vs 正文 "FUFI"）。
   → 因此有了第 4.3 节"目录只指路、以正文页为准"的出题规则。
4. **`python -I` 吞掉 `PYTHONIOENCODING`**：中文变乱码，差点把乱码当成数据问题。→ 不要用 `-I` 打印中文。
5. **别 `Read` 大 JSON**：`popo_blocks.json` 约 54 万 token。用 Python 脚本取需要的片段。
6. **subagent 汇报里的外部事实会不准**：READoc 数字与官网矛盾（第 2.2 节）。外部事实凭来源 URL 抽查，不要直接转述。
7. **subagent 会偷偷改要求**（"前 3 个块"→"前 3 个合格短 text 块"）。→ 任务书里要求"列出偏离"，并且自己读代码。
8. **把 low 清零当验收**是上一阶段的大错（判例库 C05）。同理：**把 `unknown` 清零、把 fail 清零 都不是目标**，目标是"每个结果有证据、有账"。
9. 路径与大小写：Windows 下 Git Bash 用正斜杠；`/tmp/` 是 Git Bash 的临时目录，Python 里写它没问题，但别把需要长期保留的文件放那里。

---

## 12. 我没验证的东西（诚实清单——别当事实用）

### 12.1 外部信息
- **MiniCPM-OCR**（面壁智能）：我核对了 GitHub README 与 Ollama 库页：1.3B 参数、Apache-2.0、Ollama 有 `openbmb/minicpm-ocr1.0`（q4_k_m ≈1.4GB，256K 上下文）【我验证过】。
  下列来自 subagent，**我没核实**：发布日期（2026-10-27/28）、基于 MiniCPM-V 4.6、**"模型本身不输出 bbox，bbox 来自配套 SDK 的 PP-DocLayoutV3 版面检测"**、OmniDocBench v1.6 = 96.51、纯 CPU 速度、Windows 上 llama.cpp 是否可用。
  README 原文也没写模型是否自带 bbox。官方分数全是**自称**，发布仅 1–2 天，无独立实测，无整本书测试。
- OmniDocBench 的"最新版本 v1.7 / 2026-04-30"来自 GitHub 页面抓取【我验证过】；"1651 页"可能已过时（页面自己说后来加过页）。
- 百度 Unlimited-OCR 2：全部见 `wiki/11-unlimited-ocr2.md`（前任调研）；**真书联调未做**。

### 12.2 本仓库内
- **管线复跑的目录布局**【已验证一部分】：`night-batch/<name>/<引擎>/` 下确有 Stage 1 缓存
  （`<name>_content_list.json`、`<name>.md`、`images/`、`metadata.json`），三本都在；引擎 = baci `paddleocr`、defend `paddleocr`、born `mineru`（看的是子目录名）。
  日志 `_regress/night-batch/*.log` 是 **UTF-16 编码**的 PowerShell 重定向输出（直接 `cat` 是乱码；读它要用 `encoding="utf-16"`），
  开头能看到调用形式是 `.venv\Scripts\python.exe pipeline.py '_regress\night-batch\...'`，并带有 PowerShell 把 stderr 包成错误记录的样子——**不代表运行失败**，但我没读完整日志，别当结论。
  **没验证的**：把整个 `night-batch/<name>/` 复制到 `iter-NNN/` 后，用 `pipeline.py <pdf> -o <iter 目录> --skip-mineru --engine <引擎>` 能否**不重新调用云端**就重跑 Stage 2+3；
  是否需要旁边放同名 PDF（`_src/<name>.pdf` 存在）；输出目录里 `<name>/` 子目录层级。**必须在 Round 5 第 4 步实地验证**再写进 wiki。
- 引擎与基线的关系：baci/defend 的基线来自 PaddleOCR、born 来自 MinerU。Agent 迭代时**必须沿用同一引擎的缓存**，否则分数变化可能只是换了引擎。
- `saint`、`minfa` **没有**管线输出，所以它们目前只能出题、不能判分。
- baci p72 召回 0.73 的原因、born p376 的多余、defend p327 是否索引页——都是推断（第 3.5 节）。
- 出题数里 saint/minfa/defend/born 是 subagent 报告，我只核了 baci。
- 判卷器在"一份**真改进**"上从未被考过（目前没有任何真补丁）——Round 2 的正向对照是用**内存里伪造的修复**，不等于真实修复。

### 12.3 如果你看不了图
本次诊断里最关键的几步靠的是**看页图**（`_regress/gold/<book>/pages/pNNN.png`，200dpi）。如果你的 harness 模型没有视觉：
- **不要靠猜**。把待判读项整理成短清单（书 / 扫描页 / 想确认什么 / 两种可能），交给用户（他能看图），或
- 用仓库里已有的 VLM 客户端（`vlm_client.py`，`chat()` 永不抛异常，失败返回 `{"ok":false}`；`stage1_vlm.py` 有调用例子）写一个"裁剪页图 + 问一个封闭问题"的小脚本，让视觉模型回答，
  **答案当作线索而不是真值**，并告诉用户你这样做了。

---

## 13. 需要用户拍板的事（G 门）

> ⚠️ **【已改判】** 本表按旧路线；G0（修 P1–P4）、G1（commit）、G2（期末考引擎）等不再按原样执行。
> 新方向下的待拍板事项见 `docs/BCA-方向-2026-10-30.md`。

> 凡是"不可逆 / 花他的钱 / 改变目标定义 / 动他已有工作"的，都在这里。其余你自己定，别问。

| 门 | 什么时候问 | 怎么问（推荐在前） | 我的建议 |
|---|---|---|---|
| **G0** | Round 1：报告 P1–P4 | "判卷器发现 4 个真问题，要不要我追根因并修？" | 同意，逐个修 |
| **G1** | Round 5 前：提交代码 | "我想把新写的评测工具提交成一个 commit，你的其他未提交改动不动，可以吗？" | 同意；否则无法建独立副本 |
| **G2** | Round 4：期末考引擎 | "圣殿和民法总论要用哪个识别引擎跑一遍？默认用你日常用的那个" | 用 GUI 默认引擎，保持与日常一致 |
| **G3** | 每次迭代最后：是否合入 | 一页大白话摘要 + "要合入吗" | 看亲读结论 |
| **G4** | 要改既有语义/新匹配范式时 | AGENTS.md 规定必须批准 | — |
| **G5** | 要改判卷器定义（什么算"对"） | 讲清影响：所有基线要重跑 | 慎重，尽量少改 |
| **G6** | 评估 MiniCPM-OCR / Unlimited-OCR | MiniCPM 需要在用户电脑装 Ollama + 下 1.4GB 模型；Unlimited-OCR 需要他的 AK/SK | 等判卷器 Round 2–3 完成后再提 |
| **G7** | 任何 commit / push | AGENTS.md：未获明确要求不做 | 默认不做 |

---

## 14. 速查：路径与命令

### 路径
| 东西 | 路径 |
|---|---|
| 5 本半成品金标 | `_regress/gold/{saint,minfa,baci,defend,born}/gold/v1/{toc.json,structure.json,pages/pNNN.json}` |
| 金标页图（200dpi） | `_regress/gold/<book>/pages/pNNN.png` |
| 金标原 PDF（暂存副本） | `_regress/gold/<book>/source.pdf` |
| 管线输出样本（**NOT GOLD**） | `_regress/night-batch/{baci,born,defend}/`（含 `popo_blocks.json`、`structure.json`、`epub/*.epub`） |
| 基线报告 | `_regress/exam_baseline_{baci,born,defend}.json`（**Agent 循环不得改**） |
| 旧金标项目文档 | `docs/gold/`（目标/判例库 C01–C10/验收标准/Agent 设计 v0.1）、根目录 `HANDOFF.md`（旧交接，仍有效） |
| Agent 化调研 | `docs/dossier/04-agentization.md`（MCP+skill 路线，结论：先 A 后 B，不做 C） |
| Unlimited-OCR 调研 | `wiki/11-unlimited-ocr2.md` |
| 管线语义 | `wiki/02-structure-system.md`、`wiki/03-verification.md` |

### 管线（来自 `pipeline.py` 参数，**复跑布局见 12.2 未验证**）
```bash
.venv/Scripts/python.exe pipeline.py <pdf> --engine <mineru|paddleocr|vlm|unlimited_ocr> -o <输出目录> --headless
.venv/Scripts/python.exe pipeline.py <pdf> --engine <同上> -o <输出目录> --headless --skip-mineru   # 复用 Stage 1 缓存，只重跑 Stage 2+3
.venv/Scripts/python.exe qc_book.py <work_dir>      # 老体检表；红牌=exit 1
```
密钥在仓库根 `.env`（已 gitignore，**不要打印、不要提交**）。

### AGENTS.md 强制单测链（改管线时必跑）
`tests/test_structure_rescue.py`、`test_stage2_toc.py`、`test_stage3_merge.py`、`test_stage3_promote.py`、`test_stage4_translate.py`、
`test_stage2_vlm.py`、`test_stage3_export.py`、`test_stage3_footnote.py`、`test_stage1_vlm.py`、`test_stage1_unlimited_ocr.py`、`test_raster_snap.py`。
外加本项目 `tests/test_exam_{toc,prop,recall,run}.py`。

---

## 15. 汇报模板（给用户，大白话）

```
【结论】一句话：这一轮做成了什么 / 卡在哪。
【你需要知道的】2~3 条，每条 ≤2 句。用类比，不用术语；术语要用就当场解释。
【我没把握的】明说哪些没验证。
【需要你拍板】最多 3 件。每件：推荐做法 + 主要代价。（对应第 13 节的 G 门编号）
【下一步】我默认接着做什么；你不回就这么走。
```
反面例子：把 `compare` 的 JSON 贴给他看；说"fail-to-pass"；列 5 个等价方案让他挑；
把"检查没报错"说成"没问题"。

---

## 16. 一句话收尾
**尺子先于 Agent。** 先证明尺子能抓到坏东西、不冤枉好东西（Round 2–3），再让 Agent 去用尺子。
每一步都留证据，每个结果都读原文；拿不准就说拿不准。

---

## 17. Round 1 执行回执（2026-10-29 深夜，DeepSeek Harness 接手）

> 📌 **【背景说明】** 本节是在**旧框架**下完成的。其中"三嫌疑是判卷器误报并已修""P1–P5 根因"
> 等**事实**仍有效（已作为判卷器校准案例）；但"接着修 P1 → 继续开发端自迭代"不再代表项目主线。

> 本节是执行记录，接在上一任 Lead 的交接书之后；下面的事都当轮亲自复核过，证据路径可复跑。

- 开工自检：4 个 exam 测试 + `tests/test_structure_rescue.py` 全绿（59/37/43/19 + 65）；`git status` 与交接书第 3.1 节一致。
- 第 3.5 节三条嫌疑复核完毕，**全部为判卷器误报**，已按 Round 1 要求加窄守卫 + 测试 + 重跑三本基线（详见 `exam/SPEC.md` v0.3）：
  - baci p72：金标把表格内容存 text 块、管线存 table 块；旧 `text_recall` 不收 table 块、也没剥 HTML 标签
    → 召回 0.733 假 fail。修后召回 0.983，三本书只有这 1 页变化。
  - born p376：多余 0.83 是**金标页漏读**。该书 `source.pdf` 有文本层，PDF p376 有 12 行对白，金标只标了 3 行，
    管线输出与 PDF 一致。修：金标页 5-gram 数 < 100 时多余率不判 fail → unknown（失败方向 = 不判 fail）。
  - defend p327：索引页同一行（"absolute, 120-22, …"）在 p326/p327 合法重复，重叠段数字占比 0.77。
    修：重叠段数字占比 ≥ 15% 不报。
  - 三本基线已重跑覆盖 `_regress/exam_baseline_*.json`（baci 召回 fail 0、born 多余 fail 0、defend 跨页重复 0）。
- P1–P4 根因已定位（只读调查，未改源码），登记 FIXLOG 065–068（挂账，待用户批准后修）：
  - P1（baci p251）= ①PaddleOCR 丢印刷目录 p31 首行 → toc 条目截断、无锚；②"第二部分"是纯 text，
    不在标题首票候选、也无锚点救援通道；③p254 运行头被 `popo/convert.py` 的 `_PART_HEADER` 规则捞成
    title（幻影篇题）——**p254 标题不是 stage2 合成/救援产物**。
  - P2（baci p253"引言"）= PaddleOCR 把正文位真节标题标成 header（y1=101）+ convert 全书首现去重吞块
    （291 header 只留 16，正文位被丢仅此 1 条）+ `_dedup_anchored_titles` 按锚点文本合并会再降格。
  - P3（EPUB 残留上标）= baci 在 `<title>`/nav/导出标题路径（正文 h2 已是 `<sup>①</sup>`）；
    defend 是裸 `^{26}`，不在 `$…$` 形态内，且属文末尾注、同页无注可锚（不许造悬空链接）。
  - P4（born `\$`）= MinerU 云原始输出工件（content_list idx=1220；另有 `\_` 于 idx=1391/chapter_018），
    stage1/convert/popo 原样传递，stage3 不处理孤立 `\$`。
  - **新发现 P5**：EPUB 前后页渲染把 `page_footnote` 当噪音丢弃（`stage3_epub.py:712-715`），baci 7 条、
    defend 8 条前言注文在 EPUB 全丢，而 md/tex 保留 → 真实内容丢失（FIXLOG 069）。
- 证据：`_regress/_scratch/rc-stage2/{FINDINGS.md,repro_evidence.py}`、
  `_regress/_scratch/rc-epub/{report.md,*.py}`（只读脚本；Lead 已亲自复跑 `repro_evidence.py`、核过代码行与 EPUB/PDF）。
- 文档：`wiki/12-exam.md`（新建）、`wiki/00-index.md`（加索引行）、`wiki/03-verification.md`（加一节）。
- 未 commit/push。下一步等用户 G0/G4：是否修 P1–P4（推荐先按 Round 6 只打 P1）、P5 是否一并排期。

