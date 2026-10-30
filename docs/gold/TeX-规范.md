# Gold TeX 校对稿规范 v1.0

> 适用：GOLD-7（task-13）。交付物：`_regress/gold/saint/tools/gold_to_tex.py` + 本规范。
> 目标：从 gold JSON 生成**独立于被测管线**的 xelatex 校对稿，供用户直读校对与 Lead 仲裁。
> 日期：2026-10-18。版本：v1.0.0。协议依据：docs/gold/协议-v0.2.md §4、§5。

## 0. 独立性与干净房间声明

1. 生成器**只依赖 Python 标准库**（json / html.parser / subprocess 等），不 import 仓库
   `stage1_*` / `stage2_*` / `stage3_export` / `stage3_epub` / `qc_book` 任何模块
   （已用 import 检查与 grep 验证）。
2. 输入只读：生成器不修改任何 gold JSON、不写回标注目录；输出只落 `--out` 目录。
3. 排版决策不用被测系统的结构判断：标题层级、页序、TOC 全部来自 gold 标注数据；
   生成器只做"标注 → TeX"的确定性投影。
4. 本工具不读取 `D:\My_Library`、不读取 `docs/dossier/`、不读取 `readers/` 以外任何读者输出
   （--reader 仅用于明确指定单一读者目录做调试，正式稿只用仲裁后的 gold）。

## 1. 输入数据契约

### 1.1 目录布局

```
<gold_dir>/                    建议：_regress/gold/saint/gold/v1
├── pages/pNNN.json            必需：每页一个 JSON（page-schema-v1），文件名 p001.json …
├── toc.json                   可选：目录条目（前置 gold 目录 + 自检）
├── structure.json             可选：结构树（书名/作者 + 标题自检）
├── tables.jsonl               可选：仲裁后表格修正（按 scan_page 覆盖同页 table 块）
├── figures.jsonl              可选：仲裁后插图修正（按 scan_page 覆盖同页 image 块）
├── footnotes.jsonl            可选：仲裁后脚注修正（按 scan_page 覆盖同页 footnote 块）
└── provenance.json            可选：{model, model_version, dpi, prompt_version,
                                        annotator, date, cost, arbiter}
```

也接受 `pages.jsonl`（页面级一行一页）：若记录里含 `blocks` 则按页渲染；
只有页面字段没有 blocks 时，仍渲染页标记并在 disputes.md 报"正文缺失"（不静默当空白）。

`--reader <dir>` 仅在 gold 尚未组装、需要临时查看某一路读者产出时使用
（如 `--reader _regress/gold/saint/readers/vlm_a`）；**正式交付必须用仲裁后的 gold 目录**。

### 1.2 每页 JSON（必需字段见 docs/gold/page-schema-v1.md）

生成器实际消费的字段：

| 字段 | 用法 |
|---|---|
| scan_page | 页唯一键、页标记、覆盖缺口检查（缺页→disputes） |
| printed_page | 页标记"印刷页 M"；空→"—" |
| page_type | 页标记类型、空白页提示；未知值→disputes |
| running_head / footer | 页标记"书眉"、`[页脚]` 小字注 |
| columns | 仅做一致性提示（>2 记 disputes；渲染按标注者给定 block 顺序，不重排） |
| blocks[] | 按数组顺序渲染（阅读序由标注者保证） |
| refused / refusal_reason | 整页红框 + disputes |
| confidence | low/medium/high；low→disputes + 页级提醒 |
| notes | 进入 disputes（不混进正文） |

block 字段：`id/type/confidence/note` + 各类型专属字段（heading.level、
footnote.marker、image.bbox/caption、table.table_html/caption、caption.for_image/for_table、
toc_entry.level/printed_page）。类型别名容错：title→heading、figure→image、toc→toc_entry 等。

### 1.3 可选文件字段（容错读取）

- `toc.json`：`{"entries":[{text,level,printed_page,scan_page}]}`，也接受 list / groups 嵌套；
  用于生成前置"gold 校对目录"并做条目↔标题自检。
- `structure.json`：`{"metadata":{title,authors},"parts":[{text,level,scan_page,
  chapters:[{text,level,scan_page}]}]}`，也接受 chapters/sections 扁平或嵌套；用于书名/作者与
  结构↔标题自检。
- `tables.jsonl`：每行 `{scan_page, table_html, caption?, confidence?, notes?}`；
  同页存在记录时**整页 table 块被覆盖**（仲裁修正通道）。
- `figures.jsonl`：每行 `{scan_page, bbox?, caption?, image_file?, confidence?}`；
  可带 `image_file`（裁图路径，存在则 \includegraphics，否则占位框）。
- `footnotes.jsonl`：每行 `{scan_page, marker, text, confidence?}`。
- 覆盖是"权威替换"而非追加：被覆盖的旧块不再渲染，disputes.md 记 overlay-applied（信息性）。

### 1.4 数据冻结

生成器对输入是纯函数式读取；同一份 gold JSON + 同一版本生成器 → 字节级相同的 gold.tex
（唯一例外：TeΧ 文件里写入了生成时间与源路径，见 §2）。重新仲裁后重跑即可，无需手工改 TeX。

## 2. 输出契约

| 文件 | 内容 |
|---|---|
| `gold.tex` | 完整 xelatex 文档（UTF-8，首行即 \documentclass，可直接编译） |
| `disputes.md` | 争议/低置信/拒答/覆盖缺口索引；含逐项复核建议（供 Lead 仲裁，不参与编译） |
| `_tex_manifest.json` | 机器可读统计：页数/块数/字符数/拒答/低置信/目录匹配/结构匹配/表格图脚注数/issues by_kind/provenance |
| `gold.pdf` | 仅在 `--compile` 且本机有 xelatex 时产出 |
| `xelatex.log` | 编译日志（二进制原样写入，避免 Windows 编码污染） |

退出码：`0` 成功（含低置信/目录不匹配——它们是校对信息，不是生成失败）；
`1` 生成/编译失败；`2` 仅 `--strict` 且有硬失败项（缺页 / 拒答 / 表格降级）。

## 3. 版式规范

### 3.1 文档类与字体

- `\documentclass[UTF8,11pt,openany]{ctexbook}`，XeLaTeX 编译；纸张 185×260mm，
  左/右 22mm，上/下 24mm；行距 1.35；段首缩进 2em、段间距 0.35em。
- 字体：`--font auto`（默认）沿用 ctex 在 Windows 上的默认中文字体集（SimSun/SimHei）；
  `--font fandol` 显式使用 FandolSong/FandolHei/FandolFang；`--font "<字体名>"` 自定义。
  **本机 MiKTeX 24.1 未安装 Fandol**，故默认 auto；不得因缺字体而静默失败（编译报错即退出 1）。
- 页眉：左书名、右"金标准 TeX 校对稿"；页脚居中 PDF 页码（≠ 扫描页/印刷页）。
- 章级标题**不强制分页**：ctexbook 的 \part*/\chapter* 会强制新页，导致"扫描页标记"
  与所属正文被切到两页，破坏校对对照。校对稿一律连续排版、标题按字号分层（见 §3.3）。
  如确需一页一断，用 `--page-break`。

### 3.2 每页标记（强制，可见）

每页开头一行蓝底白字：

```
扫描页 18 | 印刷页 003 | 正文 | 书眉 第一编 测试
```

- 四字段：扫描页（scan_page）、印刷页（printed_page，空为 —）、page_type 中文标签、书眉
  （running_head，空为 —）。
- 页脚非空时下一行 `[页脚] …`；页内 header/footer/page_number 块渲染为
  `[页眉]/[页脚]/[页码]` 灰色小字，**不混入正文**。
- 空白页：标记 + `[空白页]（无内容）`；有 page_type 但无块：`[提示] 本页无正文块（可能是空白页/漏标）`。

### 3.3 标题层级

| level | TeX 呈现（连续排版） | 说明 |
|---|---|---|
| 1 | \LARGE 粗体 | 篇/部分 |
| 2 | \Large 粗体 | 章 |
| 3 | \large 粗体 | 节 |
| 4 | \normalsize 粗体 | 小节 |
| 5–7 | \normalsize 粗体 | 更深（字号不再递减，仅缩进/层级自检用） |

- level 非法/缺失 → 按 2（章）渲染，并记 disputes（bad-confidence/missing 不阻断）。
- 每个标题写 PDF 书签（\pdfbookmark，平铺——校对定位用，不做层级书签）。
- 标题文本原样（含编号与副题），不做自动编号（secnumdepth=-1）。

### 3.4 正文段落

- 一个 `text` block = 一个自然段；页内自动换行已由标注者在 JSON 中合并，生成器不再二次合并。
- 保留原书错字、异体字、全角标点；不繁简转换、不改写、不补字。
- `□` 占位符渲染为 TeX 空心方框（避免缺字形），原字符语义不变。

### 3.5 脚注

- 页内 `footnote` 块收集到该扫描页末尾，排在正文之后、以细线分隔；格式
  `\textsuperscript{marker} 注文`，**保留原书 marker（①、1、* 等）**，不做重编号。
- 低置信脚注：橙色 + 右侧"低置信"边注。
- 不跨页自动配对：配对真值在 footnotes.jsonl / gold 脚注维度中，校对稿只负责"页内可见"。

### 3.6 插图

- 默认占位框（尚未裁图）：`图 #索引（扫描页 N）` + `bbox [x1,y1,x2,y2]`；
  图注在图下（"图注：…"）。
- `figures.jsonl` 或 image block 提供 `image_file` 且文件存在时：\includegraphics
  （宽 0.62\linewidth、高 ≤7cm、保持纵横比；路径经 \detokenize 处理 Windows 反斜杠/下划线）。
- 只记录 bbox 与图注，不描述图像内容。同一图注若既有 image.caption 又有独立 caption 块，
  只渲染一次（按归一化文本去重）。

### 3.7 表格

- `table_html` → LaTeX tabular（只用标准库 html.parser）：
  - rowspan → \multirow，colspan → \multicolumn；列宽等分 0.90\linewidth；
  - 单元格文本原样、TeX 转义；表注渲染为"表：…"；
  - 最多 8 列；超过/解析失败/空表 → 降级为等宽文本 + disputes（table-degraded），不阻断全书。
- 表格块内已含 caption 时不再重复渲染独立 caption 块（按归一化文本去重）。

### 3.8 目录页

- 页内 `toc_entry` 块按标注顺序（先左栏后右栏）逐条渲染：按 level 缩进、
  `条目 …… 印刷页`；页码照原样（不重排、不推导）。整页标记仍显示扫描页/印刷页。
- 前置"目录（gold 校对稿）"表：条目 / 层级 / 印刷页 / 扫描页，来自 toc.json；
  `--no-front-toc` 可关闭（自检仍执行）。前置表与扫描目录页是**两个独立视图**，
  前者便于定位、后者是原书真值。

### 3.9 争议与低置信标记

- 块级 `confidence=low`：文字橙色（RGB 200,110,0）+ 页边"低置信"注。
- 页级 `confidence=low`：进 disputes；不影响正文颜色（避免整页误标）。
- 整页拒答（refused=true）：红字框"本页未转写（refused）"+ 原因 + 整页不渲染任何编造内容；
  同时进 disputes。
- 所有标记都只是**视觉提示**，不改变文本；最终裁决写入 disputes.md / gold 的 notes。

### 3.10 前置目录与书签

- 前置 gold 目录：目录条目来自 toc.json，便于用户先看整体结构再逐页校对。
- PDF 书签：每个 heading 一个平铺书签（gold-head-N），便于跳转。

### 3.11 特殊字符与缺字形

- 转义表：`\ { } $ & # ^ _ % ~` → TeX 安全形式；\ 占位符 → 空心框。
- 圈码（① 等 U+2460 区）用 \xeCJKDeclareCharClass 声明为 CJK 字符类，交给中文字体
  （实测不声明时落 Latin 字体报 "Missing character"）。
- 任何缺字形/编译错误不得静默：\--compile 返回非 0 即退出 1，日志保留供查。

## 4. 自检与 disputes.md

### 4.1 检查项（全部写入 disputes.md，不修改输入）

| kind | 触发 | 处理 |
|---|---|---|
| page-missing | 1..--total-pages 缺页 | 硬失败（--strict 退出 2）；交付前必须补 |
| refused | 页 refused=true | 硬失败（--strict）；换中性指令重试或人工转写 |
| low-confidence-page | 页 confidence=low | 需回看页图 |
| low-confidence-block | 块 confidence=low | 需回看放大图 |
| toc-unmatched | toc.json 条目在正文标题中找不到 | 回看目录页/标题 |
| structure-unmatched | structure.json 条目在正文标题中找不到 | 回看标题/层级 |
| structure-extra | 正文标题不在结构树（信息性） | 结构标注补录 |
| table-degraded | 表格转 LaTeX 失败/超列 | 放大整表人工核对 |
| unknown-block-type / unknown-page-type / bad-confidence | schema 外取值 | 修正标注 |
| page-field-missing | 九项页面字段缺失 | 非阻塞提示 |
| overlay-applied | 应用了 tables/figures/footnotes 覆盖 | 确认仲裁已定稿 |

### 4.2 disputes.md 结构

头部统计（页数/块数/字符数/拒答/低置信/目录与结构匹配/表图脚注/覆盖缺口）→ 使用说明 →
按 kind 分节的表格（扫描页 | 印刷页 | 类型 | 摘要 | notes | 建议）→ 输入文件清单。

### 4.3 争议处理流程

```
读 disputes.md → crop.py 按 bbox 300–400dpi 放大 → read_image 逐字核对
→ 修正 gold JSON（或 Lead 仲裁后写入 overlay JSONL）
→ 重跑 gold_to_tex.py → 复查 disputes.md 条目是否消失 → 用户直读 TeX/PDF
```

不得为了让 TeX 好看而改 gold；不得把 low-confidence 悄悄升级为 high。

## 5. CLI 与用法

```bash
# 正式校对稿（gold 就绪后；先不加 --compile 检查 disputes）
.venv/Scripts/python.exe _regress/gold/saint/tools/gold_to_tex.py \
  --src _regress/gold/saint/gold/v1 \
  --out _regress/gold/saint/proof \
  --total-pages 371 --compile --strict \
  --provenance "vlm_a+vlm_b+mineru arbitration; 200dpi; page-schema-v1; 2026-10-18"

# 调试：只渲染前 20 页、每页强制新页
.venv/Scripts/python.exe _regress/gold/saint/tools/gold_to_tex.py \
  --src _regress/gold/saint/gold/v1 --out /tmp/gold-preview \
  --total-pages 371 --max-pages 20 --page-break

# 读者产出临时预览（非正式）
.venv/Scripts/python.exe _regress/gold/saint/tools/gold_to_tex.py \
  --src _regress/gold/saint/readers/vlm_a --out /tmp/vlm_a_preview --total-pages 371
```

参数：--src/--reader/--out/--tex-name/--title/--author/--font/--provenance/
--total-pages/--page-break/--no-front-toc/--compile/--strict/--max-pages。

## 6. 编译依赖

- XeLaTeX（MiKTeX 24.1 实测可用）+ ctex + xeCJK + xcolor/graphicx/longtable/array/
  multirow/fancyhdr/hyperref（MiKTeX 默认包集即可）。
- 命令：`xelatex -interaction=nonstopmode -halt-on-error gold.tex` 跑两遍（书签/引用稳定）。
- 本机 MiKTeX 在 stderr 打印"unsupported version of Windows"，不影响产物；
  真正错误以退出码与日志为准。
- Fandol 字体未安装：默认 auto 用 Windows 字体；若交付环境需 Fandol，装好后 `--font fandol`。

## 7. 与协议 v0.2 的对应

| 协议 §4 要求 | 本规范实现 |
|---|---|
| 首行 TeX 编译指示（xelatex） | 首行 % !TeX program = xelatex 魔法注释 + ctexbook（编译命令见 §6） |
| 每页可见"扫描页 N / 印刷页 M" | §3.2 蓝色页标记（四字段） |
| 标题层级/段落/脚注/图/表按 gold 原样 | §3.3–3.8 |
| 争议/低置信明显标记 + disputes.md | §3.9、§4 |
| 编译出 PDF（有 xelatex 则交） | --compile；无则只交 .tex + §6 说明 |
| 不复用 stage3_export | 标准库独立实现（§0） |

## 8. 已知限制

1. 连续排版（不分页）是为对照扫描页；若用户要"影印式一页一对"，用 --page-break，
   但章/节标题会自然流动，无法完全对齐扫描页。
2. 插图默认占位框：gold 尚无裁图产物时这是预期行为；裁图完成后放 image_file 即内嵌。
3. 表格 HTML 仅支持常见 table/tr/td/th + rowspan/colspan；嵌套表、colgroup、样式复杂表会降级。
4. PDF 书签平铺，不重建篇/章层级书签（层级真值以 structure.json 为准）。
5. 输出含生成时间与源路径（provenance），同一 gold 重跑两次 TeX 文本不完全相同（仅此两处）。
6. 371 页规模的实际编译耗时未测（测试样例 4 页）；预计 < 1 分钟，若超时先查 --max-pages 定位。

## 9. 验证记录（v1.0.0）

- 语法：`py_compile` 通过；无仓库 stage 模块 import（标准库自检）。
- 合成 fixture（TEMP，5 页：封面/目录页/正文/空白/拒答，含表 rowspan+colspan、图 bbox、
  脚注、低置信块、tables.jsonl 覆盖、缺页）→ 生成 + 两遍 xelatex 编译通过，退出码 0；
  PDF 4 页，逐页渲染检查：页标记/标题层级/段落分块/表格/图占位/脚注/低置信橙色/拒答红框
  均正常，日志无 Missing character / 无 TeX 错误。
- 未在真实 gold 上运行（gold 数据尚未就绪）；待 Lead 提供 gold/v1 后按 §5 命令生成正式稿。
