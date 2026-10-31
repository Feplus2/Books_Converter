# 12 exam 小题评测（额外一把尺子）

> 📌 **【2026-10-30 定位更新】** 本页描述的工具在 BCA 时代仍然有效：它就是 BCA 桌面上的
> **诊断器（`diagnose`）+ 验收器（`verify`）**——BCA 可自行决定用不用它。原先"开发端改规则前后比分数"
> 的用法降级为**工具自校准**（用 5 本金标证明它不误报）。BCA 方向见 `docs/BCA-方向-2026-10-30.md`。

> 面向维护者：`exam/` 是什么、怎么跑、结果怎么读。设计背景与仪器说明书见
> `docs/exam/HANDOFF-DeepSeek.md` 第 4 节；实现硬约束见 `exam/SPEC.md`。
> 本页是精简使用说明，不替代交接书。

## 1. 目的与边界

- **尺子先于 Agent**：`exam/` 从书本身自带的答案（印刷目录、页码、章标题位置）出很多
  独立小题，自动判分；Agent 改动前后各考一次，看"哪些题从错变对、哪些原来对的题变错"。
- **不是整本书的完美金标**：不做人工逐页裁决的整书答案。旧金标
  （`_regress/gold/{saint,minfa,baci,defend,born}`）是半成品参考，冻结不动。
- **只用于对比，不用于打分**：绝对分数意义有限，`compare` 给出的
  `IMPROVED / NO_CHANGE / REGRESSION` 才有意义。
- **不替代** `AGENTS.md` 的强制验证链：exam 只是额外一层尺子；QC 绿、exam 绿都不等于
  成品好，仍要按 `wiki/03-verification.md` 的"产物亲读清单"亲自读 nav 与章首（病例 019）。
- exam 模块只读 `_regress/` 下的输入数据，不修改金标与管线产物；出题只读金标，
  判分才读管线输出（金标与被测分离）。

## 2. 模块与流程

| 模块 | 作用 |
|---|---|
| `exam/build_questions.py` | 出题：金标目录 + 金标正文页 → 目录小题（JSONL） |
| `exam/toc_exam.py` | 判分：目录小题 vs 管线 `popo_blocks.json`（附带算 EPUB 导航命中 `in_nav`） |
| `exam/prop_checks.py` | 无金标嫌疑清单：标记泄漏 / 跨页重复 / 页眉泄漏 / 最终 EPUB 残留 |
| `exam/text_recall.py` | 防删内容的召回尺：金标高置信页的文字召回率与多余率（表格块剥 HTML 标签后计入） |
| `exam/run_all.py` | 一键跑上面全部，出合并报告 JSON（含 `headline` 一页纸摘要） |
| `exam/compare.py` | 对比两份 `run_all` 报告 → 裁决 + 原因 |

`run_all` 的 `headline` 字段（`exam/run_all.py` 的 `_build_headline`）：
`toc_pass / toc_fail / toc_unknown / toc_error / toc_pass_rate / nav_rate /
prop_counts / recall_median / recall_p10 / pages_recall_lt_0.8 / pages_extra_gt_0.35`。
某个部分出错时对应键为 `null`，不会拿"空卷"当 0 分。

## 3. 运行（在仓库根；Windows + Git Bash）

```bash
# 一键体检一本书（--book 是金标书键，--run 是管线输出目录）
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -m exam.run_all --book baci --run _regress/night-batch/baci --out /tmp/after.json
# 改前改后对比（两份 run_all 报告）
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -m exam.compare --before _regress/exam_baseline_baci.json --after /tmp/after.json
# 只出题 / 只判分 / 只体检 / 只算召回（调试用）
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -m exam.build_questions --book baci --out /tmp/q.jsonl
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -m exam.toc_exam --questions /tmp/q.jsonl --run _regress/night-batch/baci
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -m exam.prop_checks --run _regress/night-batch/baci
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -m exam.text_recall --book baci --run _regress/night-batch/baci
# exam 自身测试（unittest，不用 pytest）
for t in toc prop run recall; do PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe tests/test_exam_$t.py; done
```

- `--book` 取金标书键：`saint minfa baci defend born`；`--run` 是管线输出目录
  （含 `popo_blocks.json`，可选 `epub/*.epub`）。
- **不要加 `python -I`**：`-I` 会无视 `PYTHONIOENCODING`，中文输出变乱码（交接书第 11 节踩过）。
- 基线报告 `_regress/exam_baseline_{baci,born,defend}.json` 属禁区，不要就地覆盖；
  新报告用 `--out` 写到 `/tmp/` 或 `_regress/agent-runs/` 下的迭代目录。

## 4. 四种判定：pass / fail / unknown / error

| 判定 | 含义 |
|---|---|
| `pass` | 目录题的标题出现在金标页码上（或召回页在阈值内） |
| `fail` | 明确判错：标题不在金标页 / 召回低于 0.80 / 多余率高于 0.35 等 |
| `unknown` | 判卷器没把握（缺信息、题有歧义）；**绝不当 pass** |
| `error` | 产物读不出来（如缺 `popo_blocks.json`） |

**`unknown ≠ pass`**，`error` 同理；也不该被当成"没事"忽略。`compare` 里
pass→(fail/error/unknown) 都算"变坏"。

一种专门的 unknown：金标页本身文本太少（5-gram 数 < 100）却"多余率高"时，
分不清是管线重复/幻觉还是金标漏读了半页 → 判 `unknown`，不判 fail（born p376）。

## 5. 出题规则摘要（最容易被改坏，读懂再动）

1. **目录只指路**：金标目录 `gold/v1/toc.json` 只提供 `hint_page`，不决定题目的文字和页码。
2. **以金标正文页佐证**：到 `gold/v1/pages/pNNN.json` 找候选 = 该页 `heading` 块 +
   前 3 个"合格的短 text 块"（排除 page_number/header/footer/toc_entry/blank/footnote/caption/image/table，
   norm 后不超过 40 字）+ 相邻两个候选的拼接；`page_type=="toc"` 或 `refused` 的页不产生候选。
3. **搜索窗口**：`hint_page`、`+1`、`+2`，只往后（有的书章号单独一页、标题在下一页，如 born p191/p192）。
4. **佐证成立** = `title_match(目录文字, 候选)`，或 `similar >= 0.85` 且两者 norm 后长度都 >= 6。
5. **题目文字取金标正文页上的用词**（不是目录用词）；佐证不到 → **不出题**（计入
   `skipped_uncorroborated`）。宁可少出题，不冤枉管线。
6. 题号按目录条目顺序号生成（`<book>-toc-NNN`），跳过的号不重排——改前改后同一目录条目的题号稳定。
7. 已知宽松点（测试里有明确断言）：`title_match` 会把 "Chapter 7: Fufi" 与 "Chapter 8: Fufi"
   判为匹配，靠"同一页出题"兜底；**不做重音折叠**（`François` 与 `Francois` 不匹配）。
   改 `norm`/`title_match` 会让全部基线不可比，要改就整轮改并重跑全部基线，别只改一处。

## 6. 判分口径（严格）

- 标题必须出现在**金标页码**上，**差 1 页也算 fail**，不容差。
- 管线侧"标题块"= `type=="title"`；找不到才退而接受 `type=="text"` 且 `level` 在 1~6。
  `level=-1` 的 text 不算标题（baci p251"第二部分"就是这样被抓出来的）。
- 比对前先把管线 content 里的 `<|txt_split|>` 换成空格（管线内部分隔符）。
- 目录判分只读 `popo_blocks.json`；EPUB 导航只算附加字段 `in_nav`（汇总为 `nav_rate`），**不影响判定**。
- 召回 < 0.80 → fail；多余率 > 0.35 → fail；但金标页 5-gram 数 < 100 时多余率不判 fail（见第 4 节）。
- `pass_rate = pass / (pass + fail)`；`unknown/error` 不进分母，也绝不算 pass。
- 判分结果看报告，不看退出码：正常跑完退出码为 0，只有参数错误才非 0。

## 7. `compare` 的裁决规则（失败方向 = 不放行）

- **REGRESSION**（满足任一）：有题 pass→(fail/error/unknown)；出现新嫌疑；召回中位数下降超过 0.02；
  任一页召回下降超过 0.05；任一份报告缺关键部分。
- **IMPROVED**：没有 REGRESSION，且有题 fail→pass 或嫌疑消除。
- **NO_CHANGE**：其余。
- `toc_missing`（改前有题、改后没了）单列，不算 fixed 也不算 broken：说明出题规则变了、两份报告不可比。
- 注意：`exam_version` 与 `INCOMPARABLE` **尚未实现**（交接书 Round 2 待办）。当前只能靠纪律
  保证"用同一版判卷器出的报告做对比"。

## 8. 嫌疑清单（`prop_checks`）每项的意思与"宁可漏报"守卫

| 检查 | 查什么 | 已加的"宁可漏报"守卫 |
|---|---|---|
| `marker_leak` | 正文/标题/脚注块里的 `$..$`、`^{}`、`\circ` 等、`<br>`、`**粗体**` | `$` 总数为奇数不报（货币）；**脚注上标 `$^{①}$` / `^{26}` 整体抹掉再查**（中间稿约定，不是泄漏）；table/image 块不查 |
| `cross_page_dup` | 上页最后一个 text 块与下页第一个 text 块的最长公共子串 >= 20 字 | 自然续写（重叠贴着上页末尾和下页开头）不报；**拉丁字母为主的重叠要 >= 60**（英文去空格后常见短语太容易撞）；**重叠段数字占比 >= 15% 不报**（索引页/数字表的同一行会合法跨页重复，defend p326→327） |
| `header_leak` | 同一短文本在 >= 6 个不同页的页顶/页底反复出现（数字抹掉后聚合） | bbox 坏掉的块跳过；边缘占比 < 80% 不报 |
| `epub_residue` | **最终 EPUB** 里还残留的脚注上标 / 行内数学 / `\$` / LaTeX / Markdown 粗体 | 跳过 nav.xhtml；每类每文件最多 5 条；奇数 `$` 不报 |

**嫌疑 ≠ 对错裁决**。它们是给人/Agent 复核的线索，每条都要回原文读。

## 9. 当前基线（NOT GOLD）

> 数字来自 `_regress/exam_baseline_{baci,born,defend}.json`（2026-10-29 用 v0.3 尺子重跑）；
> 管线输出是 `_regress/night-batch/{baci,born,defend}`，**2026-10-18 生成、NOT GOLD**。
> 目录题数转自交接书第 3.3 节（作者声明 baci 的题目逐条核过）。

| 书 | 目录题 对/错 | 嫌疑 | 召回中位 / p10 | 召回 < 0.8 的页 | 多余 > 0.35 的页 |
|---|---|---|---|---|---|
| baci 八次危机 | 69 / 2 | EPUB 残留 1 | 1.0 / 0.992 | 0 | 0 |
| born | 24 / 0 | EPUB 残留 1 | 1.0 / 1.0 | 0 | 0（p376 转 unknown，见第 4 节） |
| defend | 15 / 0 | EPUB 残留 2 | 1.0 / 0.995 | 0 | 0 |

> 2026-10-29 三条"待复核嫌疑"已复核：baci p72（表格块未进比较窗口）、born p376
> （金标只标了 3 行）都是**判卷器误报**，defend p327（索引页数字行）是**跨页重复误报**；
> 已按"宁可漏报"加窄守卫并重跑基线，见 `exam/SPEC.md` v0.3 变更记录。

- saint、minfa **没有管线输出**，目前只能出题、不能判分（交接书第 12.2 节）。
- baci 目录 73 条 → 出题 71 题（交接书 3.3，作者逐条核过）；佐证不到的条目跳过，既不算对也不算错。
- 基线里已确认 4 个真问题（P1–P4，交接书第 3.4 节），2026-10-29 正在追根因，**尚未修**；本页不重复列。
- 报告里的页号是"扫描页"（1 起），与金标 `pNNN.json`、管线 `popo_blocks.json` 的 `page` 同一口径。

## 10. 铁律与禁区

- **不替代 AGENTS.md 验证链**：改管线仍走单测链 + 真书回归 + QC + 亲读产物；exam 只是额外一把尺子。
- **不改判卷器当迭代手段**：`exam/**`、`tests/test_exam_*.py`、`_regress/gold/**`、
  `_regress/exam_baseline_*.json` 都是 Agent 循环禁区（交接书第 7.4 节）。判卷器确实有 bug →
  单独开一轮（如 Round 2），改完重跑所有基线，不在迭代里顺手改。
- **不放宽规则让数字好看**：拿不准判 `unknown`；`unknown` 清零、`fail` 清零都不是目标，
  目标是"每个结果有证据、有账"。
- **不写书特判**：补丁里出现书名/页码常量一律打回（交接书第 8 节的防作弊清单）。
- exam 只用 Python 标准库、显式 UTF-8、只读 `_regress/`（`exam/SPEC.md` 铁律）。

## 参考

参考：`docs/exam/HANDOFF-DeepSeek.md`（仪器说明书第 4 节；基线第 3.3 节；禁区第 7.4 节）。

另见：`exam/SPEC.md`（实现硬约束与 v0.2 变更记录）、`wiki/03-verification.md`（强制验证链与产物亲读清单）。

## 9. 可读性 prop（`exam.readability_prop`，2026-10-31 / C6）

> 定位：不是整书 gold，而是**一本书一份轻量“候选上限”**——把 BCA `readability_scan`
> 13 项的已核验候选冻结成 prop；管线输出再跑一遍，超出上限或出现 high 就 fail。
> 当前只有 `exam/props/izuno.json`（izuno v3 A3 验收时的候选上限，含已知误报 allowlist）。

用法：

```bash
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -m exam.readability_prop \
    --book izuno --run _regress/agent-runs/bca-b-001/izuno --out /tmp/prop.json
# 也可集成进 run_all：
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -m exam.run_all --book baci \
    --run <dir> --readability-prop exam/props/izuno.json --out /tmp/report.json
```

prop 文件结构（`exam/props/<book>.json`）：

```json
{
  "book": "izuno",
  "checks": {"running_head": {"max_total": 2}, ...},
  "forbidden_severities": ["high"],
  "allowed_high": [{"check": "heading_coverage", "kind": "stage1_heading_lost",
                     "page": 217, "reason": "A3 页图+VLM 证伪"}]
}
```

- `max_total`：该 check 候选总数上限；`null` = 只查 high，不判计数（quote/readability_sample）。
- `forbidden_severities`：出现该严重度候选即 fail；`allowed_high` 可按 check/kind/page
  显式放行已知误报（必须带 reason，审计可追溯）。
- 报告：`pass`、逐 check `{total,max_total}`、`findings`（count_regression / forbidden_severity /
  check_missing）、`allowed_high`。失败方向=不放行（候选变多即回归）。
- 测试：`tests/test_exam_readability_prop.py`（上限内 pass、超限 fail、high fail、allowlist、
  坏 prop、只读、真实 izuno prop pass）。