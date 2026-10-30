# bca/ — BCA 工具台 v0.2（第 5 场工具治理后）

把"修一本书最后一公里"的动作封装成稳定 JSON 工具。本包不绑定任何 Agent 框架：
内置 BCA 可直接调 Python 函数，外部 Agent 可经 CLI（将来 MCP）调用同一套工具。

## 工具治理（长期规则，2026-10-30 第 5 场沉淀）

1. **默认不封装**：通用能力（读写文件/运行命令/读页图/网络）+ 文档处理依赖
   （PyMuPDF、ebooklib、lxml、BeautifulSoup、MiKTeX 等）能稳定做到的，不新增领域工具；
2. **四选一才升级为工具**：① 实际使用 ≥2 次；② 需要安全护栏（写/备份/回滚/审计）；
   ③ 需要稳定 JSON 契约供模型判断/组合；④ 通用方式做不稳（易错、易误伤、不可审计）；
3. **合并优先于新增**：同一件事的不同侧面做成一个工具的 mode/参数，而不是多个工具；
4. **每个工具必须有**：一句话语义、参数/返回契约、失败方向（不动作）、dry_run/备份/
   审计（写工具）、测试、README 条目；
5. **模型面工具预算 ≈20 是参考线（防无限扩张），不是硬性 DoD**：质量（语义清晰、参数契约
   自然、安全护栏、可测试、可发现）优先于数字。当前 22 个——其中 `diagnose`/`verify`、
   `check_format_consistency`/`compare_epub_text` 因语义/输入/返回不同而**保持独立**：
   硬塞 union 参数只会让契约变糊（详见 `_regress/agent-runs/bca-live-005/toolsmith/REPORT.md`）；
6. **每场收尾审计**：`python -m bca list` 一遍，新增/合并/降级/删除都登记；工具目录牌
   （MCP catalog）暂不做，等核心面稳定后只做增量暴露。

## 目录结构

| 文件 | 作用 |
|---|---|
| `context.py` | BcaContext：workdir / run_dir / 真值 PDF / Stage1 缓存定位、原子读写、审计日志 |
| `registry.py` | @tool 注册器 + JSON 契约 + 参数校验（必填/未知参数）+ 统一错误包装 |
| `cli.py` / `__main__.py` | `python -m bca list|describe|call`（stdout 统一 UTF-8） |
| `pdf_tools.py` | 真值层：`pdf_text(mode=page|search)` + 跨模块共享的压白/折叠/校验助手 |
| `stage1_tools.py` | Stage1 原始 OCR 层：`stage1(mode=list|search)` |
| `popo_tools.py` | Stage2 块层：`popo_list` / `popo_diff_stage1` |
| `read_tools.py` | 跨层检索 `search_everywhere`、单页全景 `page_dossier`、书内事实 `extract_facts` |
| `structure_tools.py` | `structure_get` / `structure_set`（结构树/目录/前后页） |
| `safety_tools.py` | `backup` + `snapshot(action=diff|rollback|list)`（写前快照、可回滚、可审计） |
| `mutate_tools.py` | `popo_update(op=update|unescape)`（含 style 白名单）/ `popo_remove` / `popo_insert` |
| `render_tools.py` | `render_outputs(formats=[epub|md|tex])`、`render_page`（页图）；nav/validate 实现 |
| `export_tools.py` | md/tex 导出内部实现（由 `render_outputs` 调用） |
| `epub_read_tools.py` | `epub_inspect(mode=nav|validate|locate)`、`compare_epub_text`（两版正文对比） |
| `format_tools.py` | `check_format_consistency`（EPUB/md/tex 三格式一致性体检） |
| `diagnose_tools.py` | `diagnose`（判卷器体检）/ `verify`（改前改后验收） |
| `scan_tools.py` | `readability_scan(checks=[...])`（运行头/边界/注文/独立编号/延续断段/引号配对/引号方向/抽读 8 项巡检） |

## 统一契约

```python
@tool(
    name="pdf_text",
    summary="读真值 PDF 文字层：mode=page 读指定页 / mode=search 全文搜索",
    params={"mode": {"type": "str", "required": True, "enum": ["page", "search"]},
            "pages": {"type": "list[int]", "required": False, "desc": "..."}},
    returns={"mode": "str", "pages": "list[...]"},
    tags=("pdf", "read"),
)
def pdf_text(ctx, params):
    ...
    return {"pages": [...]}
```

- 成功：`{"ok": true, "tool": ..., ...payload}`；失败：`{"ok": false, "error": "...", "needs_human": bool}`。
- 可预期失败抛 `BcaError(...)`；registry 统一包住，绝不把异常抛给 Agent。
- **未知参数一律拒绝**（registry 校验 + 合并工具内部跨 mode/action 参数校验），不静默忽略。
- 所有输出必须 JSON-able、小、带证据定位（page / block_id / file / snippet）。
- **失败方向 = 不动作**：拿不准就 ok=false / needs_human=true，绝不乱写、绝不丢内容。

## 工具清单（22 个；预算 ≈20 参考线，质量优先）

| # | 工具 | 作用 | 关键参数 → 返回 |
|---|---|---|---|
| 1 | `backup` | 给当前产物拍快照 | label/files → snapshot/dir/files |
| 2 | `snapshot` | 快照三用：diff 对比 / rollback 恢复 / list 列出 | action=diff·rollback·list、snapshot、dry_run → changes/restored/snapshots |
| 3 | `popo_list` | 列 Stage2 块（至少给一个过滤条件） | pages/ids/query/types → blocks |
| 4 | `popo_diff_stage1` | 同页对照 Stage1 vs Stage2 | pages、include_level → pages[stage1_only/popo_only/type_changes/level_changes] |
| 5 | `popo_update` | 受控改块 or 机械反转义 | op=update(edits)/unescape(ids/fields)、reason、evidence、dry_run → changes/skipped |
| 6 | `popo_insert` | 从 Stage1 原样插回被丢块 | items[{stage1_idx,position,set}]、reason、evidence → inserted |
| 7 | `popo_remove` | 归档后移除幻影块 | ids、reason、evidence → removed/archive_path |
| 8 | `structure_get` | 读 structure.json | keys/toc_range → 结构键 |
| 9 | `structure_set` | 受控改 structure.json | updates[{path,value}]、reason、dry_run → changes |
| 10 | `pdf_text` | 读 PDF 文字层 / 全文搜索 | mode=page(pages)/search(query,limit,context_chars) → pages / hits |
| 11 | `stage1` | 列 Stage1 原始块 / 搜索 | mode=list(pages,types,limit,max_chars)/search(query,…) → blocks / hits |
| 12 | `page_dossier` | 一页全景（PDF+Stage1+Stage2+目录） | page → pdf/stage1_blocks/popo_blocks/toc_entries |
| 13 | `extract_facts` | 指定页的"书内事实"候选 | pages → pdf_lines/candidate_headings/part_titles/printed_page_numbers |
| 14 | `search_everywhere` | 四层跨层检索 | query、layers、limit → hits[{layer,ref}] |
| 15 | `diagnose` | 判卷器体检（产物 findings+全局摘要） | source_text_policy、include_global → findings/counts/global |
| 16 | `verify` | 改前/改后两份 exam 报告验收 | before/after/require_fixed → accepted/verdict/*_fixed |
| 17 | `render_outputs` | 一次产出交付格式（先 EPUB 后 md/tex） | formats=[epub|md|tex]、dry_run、stem/md_*/tex_*/export_lang → epub/exports/produced |
| 18 | `epub_inspect` | 只读检查/定位 EPUB | mode=nav(pages 无)/validate/locate(pages,block_ids,query,max_hits) → nav/valid+issues/blocks+summary |
| 19 | `check_format_consistency` | 三格式一致性体检 | formats/include_titles/include_footnotes/include_cover/min_block_chars/max_samples → formats/cover/footnotes/consistent |
| 20 | `compare_epub_text` | 两版 EPUB 正文对比 | before/after/max_samples → real_loss/boundary/display_changes/content_preserved |
| 21 | `readability_scan` | 可读性巡检（8 项 checks，单 check 平铺/多 check 分组） | checks=[running_head·chapter_boundary·note_block·section_number_body·paragraph_continuation·quote_pair·quote·readability_sample]、各 check 参数 → candidates/counts/results |
| 22 | `render_page` | 真值 PDF 页 → PNG（多模态读版式） | pages、dpi、bbox、mode=page·stitch·contact、cols、binarize、out_dir → images[{path,width,height,page_px}] |

## 旧工具 → 新工具迁移映射（第 5 场 32→22）

| 旧工具（第 4 场） | 新工具与参数 | 能力保留说明 |
|---|---|---|
| `rollback(snapshot,dry_run)` | `snapshot(action="rollback", snapshot, dry_run)` | 快照校验/pre-rollback 快照/审计全保留 |
| `diff_report(snapshot)` | `snapshot(action="diff", snapshot)` | 结构化 diff、按 id 对齐、300 条截断全保留；新增 action=list |
| `pdf_text_page(pages,max_chars_per_page)` | `pdf_text(mode="page", …)` | 返回契约不变（多一个 mode 回显） |
| `pdf_text_search(query,pages,limit,context_chars)` | `pdf_text(mode="search", …)` | 返回契约不变（多一个 mode 回显） |
| `stage1_list(...)` | `stage1(mode="list", …)` | limit 默认 200 保留（按 mode 决定默认值） |
| `stage1_search(...)` | `stage1(mode="search", …)` | limit 默认 20 保留 |
| `diagnose(...)` | `diagnose(...)`（保持独立） | 原样保留（审计结论：与 verify 语义不同，不合并） |
| `verify(...)` | `verify(...)`（保持独立） | 原样保留 |
| `render_epub(dry_run,stem)` | `render_outputs(formats=["epub"], stem, dry_run)` | 返回在 `epub` 子树；dry_run 默认改为 true（写工具统一安全默认） |
| `refresh_exports(...)` | `render_outputs(formats=["md","tex"], …)` | 返回在 `exports` 子树；一次调用同时刷新 md/tex 防过期 |
| `nav_dump(epub_path)` | `epub_inspect(mode="nav", epub_path)` | 返回契约不变（多 mode 回显） |
| `validate_epub(epub_path)` | `epub_inspect(mode="validate", epub_path)` | 返回契约不变 |
| `epub_locate(...)` | `epub_inspect(mode="locate", …)` | 返回契约不变 |
| `check_format_consistency(...)` | `check_format_consistency(...)`（保持独立） | 原样保留（审计结论：与 compare_epub_text 语义不同） |
| `compare_epub_text(...)` | `compare_epub_text(...)`（保持独立） | 原样保留 |
| `running_head_scan(max_candidates)` | `readability_scan(checks=["running_head"], max_candidates)` | 单 check 平铺旧契约；缺省默认 60 |
| `chapter_boundary_audit(max_candidates)` | `readability_scan(checks=["chapter_boundary"], …)` | 缺省默认 40 |
| `note_block_scan(max_candidates)` | `readability_scan(checks=["note_block"], …)` | 缺省默认 15 |
| `quote_scan(formats,pdf_path,max_items)` | `readability_scan(checks=["quote"], …)` | 全保留 |
| `readability_sample(pages,page_start,page_end,count)` | `readability_scan(checks=["readability_sample"], …)` | 全保留 |
| `popo_unescape(ids,fields,reason,evidence,dry_run)` | `popo_update(op="unescape", …)` | 反转义规则/skipped 摘要/快照/审计全保留（text_tools.py 并入 mutate_tools.py） |

## 合并工具的参数设计（一个工具做一件事的不同侧面）

- `snapshot(action=diff|rollback|list)`：都围绕"快照"这一对象；diff/list 只读、rollback 写。
  `dry_run` 只属于 rollback；diff/list 传 `dry_run` 会被拒绝（不静默忽略）。
- `pdf_text(mode=page|search)` / `stage1(mode=list|search)`：同一数据层（PDF 文字层 / Stage1
  原始层）的两种读法；page/list 是读取、search 是检索，共享层定位与匹配口径。
  `mode=page` 拒收 query/limit/context_chars；`mode=search` 拒收 max_chars_per_page（stage1 同理）。
- `epub_inspect(mode=nav|validate|locate)`：都只读一个 EPUB（解析 nav / 校验合法性 / 定位块与词）；
  nav/validate 拒收 locate 的过滤参数。
- `render_outputs(formats=[epub|md|tex])`：同一批交付格式、同一份 structure/popo 输入；
  顺序固定"先 EPUB 后 md/tex"，一次调用让三格式同口径（防 md/tex 过期）。旧产物归档、可回滚。
- `readability_scan(checks=[...])`：八项只读巡检共用"产物 + 证据定位 + 少报"口径；
  **单 check 返回平铺旧契约**（向后兼容），多 check 返回 `results` 按 check 分组。
- `popo_update(op=update|unescape)`：同一个写通道（popo_blocks.json + evidence + dry_run + 快照 + 审计）；
  op 决定字段改写 or 机械反转义。

## render_page（第 5 场唯一新增工具面）

真值 PDF 页 → PNG（PyMuPDF 渲染 + Pillow 后处理），给多模态模型看版式（页码/目录/章首框/页眉）。

| 参数 | 说明 |
|---|---|
| `pages` | 必填，1-based 页码列表；越界（含 <1）软失败：跳过并在 notes 记 `page_out_of_range`，不崩 |
| `dpi` | 36..600，默认 150；越大越清晰越占内存 |
| `bbox` | 可选 `[x0,y0,x1,y1]`，**页内归一化坐标 0..1（左上原点、y 向下，与 popo block bbox 同口径；不是磅值）** |
| `mode` | `page`（每页一张）/ `stitch`（多页平铺一张，目录对开/页眉条带）/ `contact`（缩略图墙，每格标页码） |
| `cols` | 仅 stitch/contact：列数（stitch 默认 2 / contact 默认 4，1..8） |
| `binarize` | true=灰度+Otsu 阈值二值化（扫描件发灰时字更明显；可能吃掉细笔画/装饰框，核对版式用 false） |
| `out_dir` | 输出目录；相对路径按 run_dir 解析；缺省 `<run_dir>/_bca_previews/<ts>/` |

返回：`{ok, pdf, page_count, mode, dpi, bbox, binarize, out_dir, images:[{mode, pages, path, width, height, cols?, page_px:[{page,width,height,dpi}]}], notes}`。

- **内存护栏**：单次最多 64 页；`dpi` 超 600 直接拒绝；mode=page 单页超 20MP 时自动降 dpi 并写 notes；
  stitch/contact 画布超 40MP 时按比例缩小每页（低于可读下限则报错请减少页数）；
- **谨防字太小**（工具台 §13 经验）：每页给 `page_px` 有效像素元数据；小字/脚注判读建议长边 ≥800px，
  不够就降低单图页数或提高 dpi；
- 只写 out_dir 预览图，不改任何产物（structure/popo/epub 均只读）。

## 风格通道（popo block `style` / `style_group`，第 5 场）

- 数据面：popo block 可选 `style`（语义风格名）+ `style_group`（分组）；缺省=普通渲染，旧产物零影响；
- 写入通道：`popo_update` 的字段白名单新增 `style`/`style_group`：
  - `style` 必须过 `popo.styles.is_allowed_style`（当前白名单：`epigraph` / `code_block`）；未知非空值 → `BcaError`，**不写盘**；
  - `style`/`style_group` 传 `null` 或空串 = **清除字段**；`style_group` 去空白后 ≤64 字，超长拒绝；
  - 只加风格注解（不改 content）**不需要 evidence**；改 content 仍必须 evidence；
  - 仍走 `dry_run`（默认 true）→ 真写前自动快照 → 审计日志，与其它写工具一致；
- 模型侧判断依据/词汇表见 `docs/BCA-风格词汇.md`；拿不准不要标（失败方向=不动作）。

## 可读性巡检（readability_scan，8 项 check）

判卷器（exam）覆盖"目录题/召回/残留"，但覆盖不了"读起来是否像一本正常的书"。
`readability_scan(checks=[...])` 八项只读巡检，全部确定性、小输出（列表 cap + 总数），
候选带 page / block_id / 文件 / 行号 / snippet 证据；**只报候选，绝不改盘**：

| check | 对应旧工具 | 作用 |
|---|---|---|
| `running_head` | running_head_scan | 运行头/页码泄漏：Stage1 header/footer/page_number ↔ 同页 popo 块近似匹配 + 多页页顶重复短串 |
| `chapter_boundary` | chapter_boundary_audit | front/back matter 页码边界 vs popo 标题/toc → 吞章、边界矛盾 |
| `note_block` | note_block_scan | 连续编号短块（N./[N]/①-⑳/a)）→ 注文候选；已有 page_footnote 的连续块记 info |
| `section_number_body` | 新增（FIXLOG 078） | 正文中独立成段的章节编号（【四】/（二）/一/１２）→ 应为标题的候选 |
| `paragraph_continuation` | 新增（FIXLOG 078） | 段末延续标记（顿号/逗号/开引号）却断开成段 → 跨页/跨块断句候选 |
| `quote_pair` | 新增（FIXLOG 078） | 段内日文/中文引号配对不平衡（「」『』“”‘’）→ 断引候选 |
| `quote` | quote_scan | EPUB/md/tex（+可选 PDF）同侧弯引号/弯引号失衡/直弯混用/TeX 裸 ASCII 双引号 |
| `readability_sample` | readability_sample | 按标题边界抽读 ≤20 页：title/首末正文段/flags → 可疑页清单 |

设计纪律（docs/BCA-工具台-v0.md §9.2）：只读、只报候选、失败方向=少报；
修复仍由 dry_run 写工具完成（structure_set / popo_remove / popo_update 等）。

## 安全纪律

1. 写工具一律支持 `dry_run`（默认 true），返回 diff；`render_outputs`/`render_page` 同样安全默认；
2. 真写前自动 `backup` 快照，`snapshot(action="rollback")` 可恢复；
3. 移除块必须先归档（`archive/removed_blocks_*.jsonl`），并写 reason + evidence；
4. 只读工具不改盘；写工具只碰 `structure.json` / `popo_blocks.json` / `epub/` / `md/` / `tex/`
   （`render_page` 只写预览图）；
5. 失败方向 = 不动作。

## 会话配置

`<run_dir>/bca_session.json` 示例：

```json
{"book": "baci", "pdf": "_regress/gold/baci/source.pdf"}
```

相对路径按 run_dir 解析；也可用 `--pdf` 或环境变量 `BCA_PDF` 覆盖。

## CLI 示例

```bash
.venv/Scripts/python.exe -m bca list                 # 22 个工具（count=22）
.venv/Scripts/python.exe -m bca describe popo_update
.venv/Scripts/python.exe -m bca call pdf_text \
    --workdir _regress/agent-runs/bca-live-001/baci \
    --args '{"mode": "page", "pages": [251, 254]}'
.venv/Scripts/python.exe -m bca call render_page \
    --workdir _regress/agent-runs/bca-live-001/baci \
    --pdf _regress/gold/baci/source.pdf \
    --args '{"pages": [24, 25], "mode": "contact", "dpi": 150}'
```

**编码**：Windows 默认 GBK 控制台下，工具摘要里的 ⑳ 等字符曾让 `python -m bca list`
抛 `UnicodeEncodeError`；`cli.main()` 入口现在统一把 stdout reconfigure 成 UTF-8，
并保留按 UTF-8 字节/JSON 转义兜底的路径（回归测试见 `tests/test_bca_contract.py`）。
