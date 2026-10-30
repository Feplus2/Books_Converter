# exam 规格（v0）—— 给实现者的硬约束

> 📌 **【2026-10-30 定位说明】** 本规格描述的是**判卷器工具**本身；自 2026-10-30 起它的第一服务对象是
> **产品内特化 Agent（BCA）的运行时诊断/验收**（BCA 可自行决定用不用它），开发端比分数只用于校准工具。
> 金标（`_regress/gold`）只用于校准判卷器自身。方向以 `docs/BCA-方向-2026-10-30.md` 为准。

## 0. 目的（一句话）
给"书籍转换管线 / 将来的 Agent"出很多独立小题并自动判分。不是整本书的完美金标。
Agent 改动前后各考一次，看"哪些题从错变对、哪些原本对的题变错"。

## 1. 铁律（违反即返工）
1. **失效方向 = 不动作**：任何拿不准的情况，判定为 `unknown`，**绝不**判 `pass`。
   宁可少出题、少判分，不可错判。
2. **只读**：所有模块只读 `_regress/` 下的数据，**绝不写入 `_regress/`**，
   绝不修改仓库里除 `exam/`、`tests/test_exam_*.py` 以外的任何文件。
3. **金标与被测分离**：金标 = `_regress/gold/<book>/gold/v1/`（toc.json、pages/pNNN.json）。
   被测 = 管线输出目录（含 `popo_blocks.json`、`structure.json`、`epub/*.epub`）。
   出题只能读金标；判分才读被测。**出题代码不得读取任何管线输出。**
4. 所有文件读写显式 `encoding="utf-8"`；JSON 输出 `ensure_ascii=False`。
5. 只用 Python 标准库（`json re zipfile unicodedata collections argparse pathlib difflib`），
   不得引入第三方依赖。
6. 命令行入口用 `argparse`，`--out` 缺省时打印到 stdout；退出码恒为 0（判分结果看报告，不看退出码），
   参数错误才非 0。
7. 解释型代码注释用中文。不要加多余的抽象层、不要写 README。

## 2. 公共约定
- `exam/common.py` 已存在（只读，不要改）：`load_json load_jsonl norm summarize PASS FAIL UNKNOWN ERROR GOLD_ROOT BOOKS`。
  `norm(s)` = NFKC + 小写 + 只留字母数字汉字。所有标题/文本比对一律先过 `norm`。
- 书键：`saint minfa baci defend born`。
- 页码一律指"扫描页"（1 起），与金标 `pNNN.json` 文件名、管线 `popo_blocks.json` 的 `page` 字段**同一口径**
  （已实测：baci 金标目录 73 条中 67 条与管线标题块页码完全一致）。
- 判定四值：`pass / fail / unknown / error`。每道题输出一个 dict，必含 `id book kind verdict`，
  失败/未知必含 `reason`（一句中文）与 `evidence`（dict，带页码等定位信息）。

## 3. 数据格式（已实测，照此写，别猜）
### 金标目录 `gold/v1/toc.json`
`{"entries": [ {...}, ... ], ...}`。条目字段**因书而异**：
- baci：`text, heading_text, level, printed_page, scan_page, kind("front"|...)`；scan_page 可为空。
- defend / born：`text, level, printed_page, scan_page`。
- saint：`text, level, printed_page`（**无 scan_page**），顶层有 `printed_page_offset_body`。
- minfa：`text, level, printed_page`（**无 scan_page**；printed_page 可为 null），顶层有 `body_page_offset`。
- 条目标题文本取 `heading_text`（若有且非空）否则 `text`。
### 金标页 `gold/v1/pages/pNNN.json`
`{"scan_page":int, "printed_page":str|null, "page_type":str, "blocks":[{type,text,level?,id,confidence?,...}], "refused":bool, "confidence":"high|medium|low", ...}`
块 type：`heading text footnote image table caption page_number header footer toc_entry blank`。
### 管线 `popo_blocks.json`
一个 list，每项：`{type, content, page, id, level, bbox(字符串 "[x1,y1,x2,y2]" 0-1 小数), source_label, ...}`。
type 取值：`text title page_footnote image image_caption table table_caption`（以及可能的 header/footer/page_number）。
`page` 为扫描页（1 起）。**注意：content 可能含 `<|txt_split|>` 之类内部分隔符，比对前先剔除。**
### 管线 EPUB
`epub/*.epub` 是 zip；导航文件为 `nav.xhtml`（EPUB3，`<nav epub:type="toc">` 内的 `<a>` 文本）；
没有就退回 `toc.ncx` 的 `<navLabel><text>`。

## 4. 本地运行（Windows，bash）
```
.venv/Scripts/python.exe -I -m exam.xxx ...    # -I 隔离模式需在仓库根执行，且包能被找到；若 -I 找不到包，改用不带 -I 并设 PYTHONPATH=.
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe tests/test_exam_xxx.py
```
测试文件风格：照抄 `tests/test_stage3_footnote.py`（标准库 `unittest`，头部 `sys.path.insert(0, 仓库根)`，
末尾 `if __name__ == "__main__": unittest.main()`），**不要用 pytest**。测试必须用内存里手造的小数据，不依赖 `_regress/` 是否存在；
另可加一个"若 `_regress/gold/baci` 存在则做冒烟"的可选测试，不存在时跳过而不是失败。

## 5. 样例数据位置（调试用，只读）
- 金标：`_regress/gold/{saint,minfa,baci,defend,born}/gold/v1/`
- 被测样本（管线输出，**NOT GOLD**）：`_regress/night-batch/{baci,born,defend}/`

## 6. v0.2 变更记录（2026-10-29，以此为准；上文与此冲突处以本节为准）
- 测试用 `unittest`，不用 pytest（第 4 节已改）。
- 管线 `popo_blocks.json` 的 `bbox` 实测是 **JSON 列表** `[x1,y1,x2,y2]`（0~1 小数），不是字符串；`prop_checks` 两种都接受。
- **目录小题出题规则已重写**：目录条目只提供 `hint_page`，题目文字与页码以金标正文页上的标题为准，
  佐证不到就不出题；搜索窗口 hint、+1、+2；候选含 heading 块、前 3 个合格短 text 块及相邻拼接。
  新 `derived_by` 取值：`gold_page_corroborated / gold_page_nearby / gold_page_search`。旧取值作废。详见 `docs/exam/HANDOFF-DeepSeek.md` 第 4.3 节。
- `common.py` 新增 `label_strip / is_bare_label / title_match / similar`；`build_questions` 与 `toc_exam` 共用 `title_match`。
- `prop_checks` 新增第 4 项 `epub_residue`；`marker_leak` 抹掉脚注上标后再查；`cross_page_dup` 对拉丁字母为主的重叠要求 ≥60。
- `run_all` / `compare` 已加入；`compare` 的 verdict 规则见交接书第 4.5 节。
- **待办（尚未实现）**：报告 `exam_version` 与 `INCOMPARABLE`；`EXAM_REGRESS_ROOT` 环境变量；`flaky` 题单列。见交接书 Round 2 / Round 4。
## 7. v0.3 变更记录（2026-10-29，Round 1 误报加固）

- `text_recall`：管线窗口纳入 `table` 块，且块文本先剥 HTML 标签再比（表格 HTML 的
  标签字母会打断 n-gram）。修复 baci p72 的误报：金标把表格内容存成 text 块、管线存成
  table 块，旧版把"表格内容还在"误判成丢内容（召回 0.733 → 0.983）。
- `text_recall`：新增 `MIN_GOLD_GRAMS_FOR_EXTRA = 100`。金标页 5-gram 数低于它时，
  即使多余率 > 0.35 也不判 fail，改判 `unknown`（理由写进 reason）。失败方向 = 不判 fail。
  依据：born p376 金标只标了 3 行对白（33 个 5-gram），而该书 PDF 文本层证明该页有 12 行，
  管线是对的 —— 分不清"管线多出"与"金标漏读"时不许冤枉管线。
- `prop_checks.check_cross_page_dup`：重叠段数字占比 ≥ 0.15 时不报（索引页/数字表的同一行
  会合法跨页重复；defend p326→327 的数字占比 0.77）。失败方向 = 少报。
- 三本 dev 书基线已用新尺子重跑（`_regress/exam_baseline_*.json`）：
  baci 召回 fail 0（原 1）、born 多余 fail 0（原 1，p376 转 unknown）、defend 跨页重复 0（原 1）；
  目录题结果不变（baci 69/2、born 24/0、defend 15/0）。
- 仍未实现（Round 2）：`exam_version` + `INCOMPARABLE`、`EXAM_REGRESS_ROOT` 环境变量、`flaky` 单列。


## 8. v0.4 变更记录（2026-10-30，BCA 第三阶段：嫌疑迁移容错）

- `compare` 新增 **moved 容错**：嫌疑的内容身份 = `(check, kind, page, block_id, snippet 前 40 字)`，
  `file` 不参与配对；若某条嫌疑只是 **file 变了**（典型：重渲染后章节文件重编号
  `chapter_009→chapter_010`），记入 `prop_moved`，**不计新增、不计消除、不触发 REGRESSION**，
  也不单独算 IMPROVED。原始严格 diff 仍保留在 `prop_new` / `prop_resolved`。
- 真实案例：bca-live-002 的 baci P2 修复（插入一个章级标题）导致同一处 P3a 残留换文件，
  旧版 `compare` 判 REGRESSION（假阳性）；新版判 **IMPROVED**（`toc_fixed=[baci-toc-044]`，`prop_moved=1`）。
- 测试：`tests/test_exam_run.py` 新增 4 例（file 换名→moved；moved+toc修复→IMPROVED；
  内容相同但 after 多一份→仍算新增；多条 moved）。exam 四套测试全绿。

