# bca/ — BCA 工具台 v0.5（2026-11-01 工具合并 35→30 后）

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
   自然、安全护栏、可测试、可发现）优先于数字。当前 **30 个**（2026-11-01 工具合并 35→30：
   `backup` / `pdf_text` / `extract_facts` / `endnote_pair` / `popo_insert_image` 五个入口分别并入
   `snapshot(action=create)` / `pdf_read(mode=…)` / `page_dossier(mode=facts)` /
   `footnote_candidates(mode=endnote)` / `popo_insert(mode=image)`，行为语义不变、能力零丢失；
   依据 `docs/BCA-工具面审计-2026-11-01.md` §2.2）——其中 `diagnose`/`verify`、
   `check_format_consistency`/`compare_epub_text` 因语义/输入/返回不同而**保持独立**：
   硬塞 union 参数只会让契约变糊（详见 `_regress/agent-runs/bca-live-005/toolsmith/REPORT.md`）；
6. **每场收尾审计**：`python -m bca list` 一遍，新增/合并/降级/删除都登记；工具目录牌
   （MCP catalog）暂不做，等核心面稳定后只做增量暴露。

## 目录结构

| 文件 | 作用 |
|---|---|
| `context.py` | BcaContext：workdir / run_dir / 真值 PDF / Stage1 缓存定位、原子读写、审计日志 |
| `policy.py` | source_text_policy 三档解析（param > env > session > 默认 conservative）+ 三档说明；diagnose / popo_update 共用 |
| `registry.py` | @tool 注册器 + JSON 契约 + 参数校验（必填/未知参数）+ 统一错误包装 |
| `cli.py` / `__main__.py` | `python -m bca list|describe|call`（stdout 统一 UTF-8） |
| `pdf_tools.py` | 真值层：`pdf_read(mode=page|search|vlm)`（文字层页读 + VLM OCR 兜底 + 全文搜索）+ 跨模块共享的压白/折叠/校验助手 |
| `stage1_tools.py` | Stage1 原始 OCR 层：`stage1(mode=list|search)` |
| `popo_tools.py` | Stage2 块层：`popo_list` / `popo_diff_stage1` |
| `read_tools.py` | 跨层检索 `search_everywhere`、一页多源取证 `page_dossier(mode=page|facts)`（facts 吸收旧 extract_facts） |
| `structure_tools.py` | `structure_get` / `structure_set`（结构树/目录/前后页）/ `structure_rebuild`（整树确定性重建） |
| `safety_tools.py` | `snapshot(action=create|diff|rollback|list)`（create 吸收旧 backup：写前快照、可回滚、可审计） |
| `mutate_tools.py` | `popo_update(op=update|unescape)`（含 style 白名单）/ `popo_remove` / `popo_insert(mode=stage1|image)` / `popo_insert_text`（合成块） |
| `render_tools.py` | `render_outputs(formats=[epub|md|tex])`、`render_page`（页图）；nav/validate 实现 |
| `image_asset_tools.py` | `pdf_crop_image`（页+bbox → assets/*.png，可多页 stitch）/ `insert_image_impl`（popo_insert(mode=image) 的实现）/ `table_fallback_mark`（表格图片兜底标记）/ `table_complexity_scan`（只读复杂度评估） |
| `export_tools.py` | md/tex 导出内部实现（由 `render_outputs` 调用） |
| `epub_read_tools.py` | `epub_inspect(mode=nav|validate|locate)`、`compare_epub_text`（两版正文对比） |
| `format_tools.py` | `check_format_consistency`（EPUB/md/tex 三格式一致性体检；封面全缺=不一致；keep=false 页不参与比对） |
| `diagnose_tools.py` | `diagnose`（判卷器体检）/ `verify`（改前改后验收） |
| `scan_tools.py` | `readability_scan(checks=[...])`（14 项巡检：运行头/边界/注文/独立编号/延续断段/引号配对/引号方向/抽读/标题覆盖/TeX 缺字/封面守卫/日文校对/表格结构/伪文字清理） |
| `audit_tools.py` | `structure_popo_nav_audit`（tree↔popo↔toc↔nav 四方一致性只读审计） |
| `footnote_tools.py` | 脚注映射数据层：`footnote_inventory` / `footnote_candidates(mode=candidates|endnote)` / `footnote_bind` / `footnote_audit`（marker↔注文 binding，写 `footnote_bindings.json`） |

## 统一契约

```python
@tool(
    name="pdf_read",
    summary="读真值 PDF：mode=page 页级文字 / search 全文搜索 / vlm 强制 OCR",
    params={"mode": {"type": "str", "required": False, "default": "page",
                     "enum": ["page", "search", "vlm"]},
            "pages": {"type": "list[int]", "required": False, "desc": "..."}},
    returns={"mode": "str", "pages": "list[...]"},
    tags=("pdf", "read"),
)
def pdf_read(ctx, params):
    ...
    return {"pages": [...]}
```

- 成功：`{"ok": true, "tool": ..., ...payload}`；失败：`{"ok": false, "error": "...", "needs_human": bool}`。
- 可预期失败抛 `BcaError(...)`；registry 统一包住，绝不把异常抛给 Agent。
- **未知参数一律拒绝**（registry 校验 + 合并工具内部跨 mode/action 参数校验），不静默忽略。
- 所有输出必须 JSON-able、小、带证据定位（page / block_id / file / snippet）。
- **失败方向 = 不动作**：拿不准就 ok=false / needs_human=true，绝不乱写、绝不丢内容。

## 工具清单（30 个；预算 ≈20 参考线，质量优先）

> 2026-11-01 工具合并（35→30）后清单；旧名与新入口的对应见下一节迁移映射。

| # | 工具 | 作用 | 关键参数 → 返回 |
|---|---|---|---|
| 1 | `snapshot` | 快照四用：create 拍快照（原 backup）/ diff 对比 / rollback 恢复 / list 列出 | action=create·diff·rollback·list、snapshot、dry_run、label、files → snapshot/dir/files/changes/restored/snapshots |
| 2 | `popo_list` | 列 Stage2 块（至少给一个过滤条件） | pages/ids/query/types → blocks |
| 3 | `popo_diff_stage1` | 同页对照 Stage1 vs Stage2 | pages、include_level → pages[stage1_only/popo_only/type_changes/level_changes] |
| 4 | `popo_update` | 受控改块 or 机械反转义 or 源字更正（闸门） | op=update(edits)/unescape(ids/fields)、reason、evidence、dry_run；源字更正另需 source_text_correction=true、source_text_policy、edits 逐条 evidence → changes/skipped/policy_source |
| 5 | `popo_insert` | 插入 popo 块：stage1 从 Stage1 原样插回（原 popo_insert）/ image 插入 image 块（原 popo_insert_image） | mode=stage1·image、items、reason（stage1 必填）、evidence、dry_run → inserted/skipped/backup/mode |
| 6 | `popo_remove` | 归档后移除幻影块 | ids、reason、evidence → removed/archive_path |
| 7 | `structure_get` | 读 structure.json | keys/toc_range → 结构键 |
| 8 | `structure_set` | 受控改 structure.json | updates[{path,value}]、reason、dry_run → changes |
| 9 | `pdf_read` | 读 PDF：page 页级文字层（可选 VLM 兜底）/ search 全文搜索（原 pdf_text）/ vlm 强制 VLM OCR | mode=page·search·vlm、pages、query、vlm、dpi、max_chars_per_page、min_text_chars、limit、context_chars → pages/hits/notes/mode |
| 10 | `stage1` | 列 Stage1 原始块 / 搜索 | mode=list(pages,types,limit,max_chars)/search(query,…) → blocks / hits |
| 11 | `page_dossier` | 一页多源取证：page 一页全景 / facts 书内事实候选（原 extract_facts） | mode=page·facts、page、max_chars、pages → pdf/stage1_blocks/popo_blocks/toc_entries 或 pages/note |
| 12 | `search_everywhere` | 四层跨层检索 | query、layers、limit → hits[{layer,ref}] |
| 13 | `diagnose` | 判卷器体检（产物 findings+全局摘要） | source_text_policy、include_global → findings/counts/global/source_text_policy/policy_source/policy_note |
| 14 | `verify` | 改前/改后两份 exam 报告验收 | before/after/require_fixed → accepted/verdict/*_fixed |
| 15 | `render_outputs` | 一次产出交付格式（先 EPUB 后 md/tex） | formats=[epub|md|tex]、dry_run、stem/md_*/tex_*/export_lang → epub/exports/produced |
| 16 | `epub_inspect` | 只读检查/定位 EPUB | mode=nav(pages 无)/validate/locate(pages,block_ids,query,max_hits) → nav/valid+issues/blocks+summary |
| 17 | `check_format_consistency` | 三格式一致性体检（封面必须三格式全 present；keep=false/noise 页不参与比对） | formats/include_titles/include_footnotes/include_cover/min_block_chars/max_samples → formats/cover/footnotes/excluded/consistent |
| 18 | `compare_epub_text` | 两版 EPUB 正文对比 | before/after/max_samples → real_loss/boundary/display_changes/content_preserved |
| 19 | `readability_scan` | 可读性巡检（14 项 checks，单 check 平铺/多 check 分组） | checks=[running_head·chapter_boundary·note_block·section_number_body·paragraph_continuation·quote_pair·quote·readability_sample·heading_coverage·latex_glyph·cover_guard·jp_proofread·table_structure·pseudo_text]、各 check 参数 → candidates/counts/results |
| 20 | `render_page` | 真值 PDF 页 → PNG（多模态读版式） | pages、dpi、bbox、mode=page·stitch·contact、cols、binarize、out_dir → images[{path,width,height,page_px}] |
| 21 | `structure_rebuild` | 从 popo title + toc 确定性重建 structure.tree（层级主源按信息量选 title_level/level；只改 tree；失败方向=不动作） | dry_run、use_toc → dry_run/written/changes/preview/source_counts{primary_source,…}/backup/notes |
| 22 | `popo_insert_text` | 插入 Stage1 不存在的合成块（如「一」「三」区切标题） | items[{page,content,type,level,before_id/after_id/position}]、evidence、reason、dry_run → inserted/skipped/backup |
| 23 | `structure_popo_nav_audit` | 四方一致性只读审计（tree↔popo↔toc↔nav） | sources、epub_path、max_findings → sources/findings/counts/truncated/note |
| 24 | `pdf_crop_image` | 真值 PDF 页+页内归一化 bbox → `assets/*.png` 资产（可多页纵向 stitch） | page 或 pages、bbox、dpi、out_name、gap、dry_run → asset/asset_path/width/height/page_px |
| 25 | `table_fallback_mark` | table 块裁图 + 写 render_as_image 标记（可跨页 stitch） | ids、evidence、reason、out_name、dpi、gap、padding、dry_run → asset/render_as_image/marked/backup |
| 26 | `table_complexity_scan` | 只读表格复杂度评估（兜底候选） | ids、max_candidates → fallback_candidates/counts/verdict_counts/scope/note |
| 27 | `footnote_inventory` | 只读清点全书 marker（形态/块/页/上下文）与 page_footnote/注释节，报告旧规则同页链接估算 | max_markers、max_notes、max_sections、include_text_notes → markers/notes/note_sections/counts/bindings_file |
| 28 | `footnote_candidates` | 只读：candidates（默认）为 marker 生成候选注文 / endnote 章末·书末注节与 marker 按编号配对（原 endnote_pair） | mode=candidates·endnote、marker_block_ids、max_candidates、max_markers、only_unbound、max_section_distance / max_sections、max_pairs、max_distance、include_text_notes、include_page_sections → markers 或 sections/candidates |
| 29 | `footnote_bind` | 全量校验后写 `workdir/footnote_bindings.json`（dry_run 默认 true、旧文件快照、审计；失败整批不写） | bindings[{marker_block_id,marker,note_block_id,confidence?,evidence?,page?}]、dry_run、replace、reason、evidence → dry_run/written/bindings/unbound/notes_unreferenced/backup |
| 30 | `footnote_audit` | 只读脚注链接图审计：悬空 marker/注文、一 marker 多目标、未绑定 marker、未引用注文；可选出产物统计 | report_unbound、report_notes_unreferenced、mode=data·products、epub_path、md_path、max_findings → findings/counts/products |

## 旧工具 → 新工具迁移映射（第 5 场 32→22）

> 阶段 A1（2026-10-31）22→26：新增 `pdf_read` / `structure_rebuild` / `popo_insert_text` /
> `structure_popo_nav_audit` 四个**新能力**（不是旧工具合并/改名），准入依据见
> `docs/BCA-研发闭环.md` 与 `docs/BCA-工具台-v0.md` §17；各自去重说明见下文「阶段 A1 新增工具」。
> （历史映射表里的 `pdf_text` 已于 2026-11-01 再并入 `pdf_read`，最终入口见「工具合并 2026-11-01」节。）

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
| `running_head_scan(max_candidates)` | `readability_scan(checks=["running_head"], max_candidates)` | 单 check 平铺旧契约；A1 起缺省默认 200（原 60） |
| `chapter_boundary_audit(max_candidates)` | `readability_scan(checks=["chapter_boundary"], …)` | 缺省默认 200（原 40） |
| `note_block_scan(max_candidates)` | `readability_scan(checks=["note_block"], …)` | 缺省默认 100（原 15） |
| `quote_scan(formats,pdf_path,max_items)` | `readability_scan(checks=["quote"], …)` | 全保留 |
| `readability_sample(pages,page_start,page_end,count)` | `readability_scan(checks=["readability_sample"], …)` | 全保留 |
| `popo_unescape(ids,fields,reason,evidence,dry_run)` | `popo_update(op="unescape", …)` | 反转义规则/skipped 摘要/快照/审计全保留（text_tools.py 并入 mutate_tools.py） |

## 工具合并 2026-11-01（35→30，用户指定；只合并入口）

> 依据 `docs/BCA-工具面审计-2026-11-01.md` §2.2；**行为语义不变、能力零丢失**；旧名一律从
> 注册表移除（不做别名，调用返回"未知工具"）；工具面门禁见 `tests/test_bca_contract.py`。

| 旧工具 | 新入口 | 能力保留说明 |
|---|---|---|
| `backup(label,files)` | `snapshot(action="create", label, files)` | 快照/manifest/审计/rollback 全保留；审计记 tool=snapshot、params.action=create |
| `pdf_text(mode=page|search)` | `pdf_read(mode="page"|"search"|"vlm", …)` | page 返回加 quality；search 全行为原样；新增 vlm=强制 OCR（mode=page 的 vlm 布尔兜底保留） |
| `extract_facts(pages)` | `page_dossier(mode="facts", pages)` | 输出契约原样 + mode 回显；mode=page 行为不变 |
| `endnote_pair(…)` | `footnote_candidates(mode="endnote", …)` | 参数/返回原样 + mode 回显；默认 mode=candidates 行为不变 |
| `popo_insert_image(items,evidence,reason,dry_run)` | `popo_insert(mode="image", …)` | 图片插入校验/去重/快照/审计全保留；默认 mode=stage1 行为不变（实现懒加载 `image_asset_tools.insert_image_impl`） |

## 合并工具的参数设计（一个工具做一件事的不同侧面）

- `snapshot(action=create|diff|rollback|list)`：都围绕"快照"这一对象；create 写快照，
  diff/list 只读、rollback 写。`dry_run` 只属于 rollback；create 不接受 snapshot/dry_run，
  diff/list 不接受 label/files（不静默忽略）。
- `pdf_read(mode=page|search|vlm)`：同一真值层（PDF）的三种读法；page=页级读文字层（+可选
  VLM 兜底）、search=文字层检索、vlm=强制 OCR。page 拒收 query/limit/context_chars，
  search 拒收 max_chars_per_page/vlm/dpi/min_text_chars，vlm 拒收 query/limit/context_chars/vlm/min_text_chars。
- `stage1(mode=list|search)`：同一 Stage1 原始层的两种读法；list 是读取、search 是检索，
  共享层定位与匹配口径；`mode=list` 拒收 query，`mode=search` 拒收 types 等跨 mode 参数。
- `page_dossier(mode=page|facts)`：同一页的多源取证；page=一页全景、facts=书内事实候选。
  page 必填 page、拒收 pages；facts 必填 pages、拒收 page/max_chars。
- `footnote_candidates(mode=candidates|endnote)`：同一份"marker↔注文候选"数据；candidates=逐 marker
  多候选、endnote=章末/书末注节配对。endnote 专有 max_sections/max_pairs/max_distance/
  include_text_notes/include_page_sections 在 candidates 下拒绝，candidates 专有
  marker_block_ids/max_candidates/max_markers/max_section_distance 在 endnote 下拒绝；only_unbound 共用。
- `popo_insert(mode=stage1|image)`：同一个 popo_blocks 写通道（dry_run 默认 true + 真写前快照 +
  审计 + all-or-nothing）；stage1 从 Stage1 原样插回（reason 必填），image 插图片块（asset+bbox，
  可选 caption）。
- `epub_inspect(mode=nav|validate|locate)`：都只读一个 EPUB（解析 nav / 校验合法性 / 定位块与词）；
  nav/validate 拒收 locate 的过滤参数。
- `render_outputs(formats=[epub|md|tex])`：同一批交付格式、同一份 structure/popo 输入；
  顺序固定"先 EPUB 后 md/tex"，一次调用让三格式同口径（防 md/tex 过期）。旧产物归档、可回滚。
- `readability_scan(checks=[...])`：十四项只读巡检共用"产物 + 证据定位 + 少报"口径；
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

## 阶段 A1 新增工具（2026-10-31，审计 H1–H6 工具缺口）

> 准入：docs/BCA-研发闭环.md（重复动作 ≥2 次 + 现有工具覆盖不了 + 契约稳定 + 沙盒内可执行 + 测试）；
> 逐项准入证据与真实数据验证见 docs/BCA-工具台-v0.md §17 与 _regress/agent-runs/bca-a1-001/。

- **pdf_read**：扫描书（izuno 全书无文字层）需要"页级重读后与成品 diff"，stage1 只读管线缓存；
  页级读取 + 可选 VLM OCR 兜底。VLM 未配置/失败 → 该页 error + note，不编文字。
  （2026-11-01 工具合并：原 pdf_text 的文字层 page/search 读取已并入本工具 mode=page|search；
  mode=vlm = 强制逐页 OCR。）
- **structure_rebuild**：tree 旧化（审计 H3）需要"从 popo title + toc 整树重建"；与
  structure_set 分工：structure_set=受控改单点（path 白名单），本工具=确定性整树重建
  （无 path、不接受人工节点），契约不同保持独立。
- **popo_insert_text**：Stage1 不存在的块（M1「一」「三」区切标题、审计 H1 語注小标题）
  无法用 popo_insert（它只从 Stage1 原样插回）；本工具插合成块，evidence 必填、
  同页同 type 同内容去重 skip、失败方向=不动作。
- **structure_popo_nav_audit**：H3 四方不一致（tree/popo/toc/nav）需要一次性只读体检；
  10 个 finding kind（幻影节点/标题缺失/页码层级矛盾/nav 重复与倒序等），纯只读不写审计。
- **check_format_consistency 修复**：① 封面"三格式全缺=一致"假绿 → 必须三格式全 present
  才 consistent，新增 all_missing/present_count/missing_formats；② 归一化误报（md pipe
  table / tex dash 码点）；③ 排除面：front/back matter keep=false 与 noise_ranges 页
  （封面 OCR/印刷目次等结构层明确不渲染内容）不参与文本/标题/脚注比对，见
  `excluded`——izuno 修复后 missing 3/4/4 → 0/0/0、consistent=true（真实缺失为 0）。

## 风格通道（popo block `style` / `style_group`，第 5 场）

- 数据面：popo block 可选 `style`（语义风格名）+ `style_group`（分组）；缺省=普通渲染，旧产物零影响；
- 写入通道：`popo_update` 的字段白名单新增 `style`/`style_group`：
  - `style` 必须过 `popo.styles.is_allowed_style`（当前白名单：`epigraph` / `code_block`）；未知非空值 → `BcaError`，**不写盘**；
  - `style`/`style_group` 传 `null` 或空串 = **清除字段**；`style_group` 去空白后 ≤64 字，超长拒绝；
  - 只加风格注解（不改 content）**不需要 evidence**；改 content 仍必须 evidence；
  - 仍走 `dry_run`（默认 true）→ 真写前自动快照 → 审计日志，与其它写工具一致；
- 模型侧判断依据/词汇表见 `docs/BCA-风格词汇.md`；拿不准不要标（失败方向=不动作）。

## 源字错更正力度（source_text_policy，2026-10-31 接口落地）

用户 2026-10-30 拍板：源字错的更正力度是**用户设置**，不是 BCA 替他决定
（背景与责任矩阵见 `docs/BCA-修复边界与责任分层.md` §6）。本轮只落**工具接口**，
GUI「高级设置 → 文字更正力度」后置到产品化。

| 档位 | 行为 |
|---|---|
| `silent`（静默） | 源字错不标注、不修改，当没这回事 |
| `conservative`（**默认**） | 不改；只在明显可疑处（人名/数字/标题/页眉、或与页面图像明显不符）标注 |
| `aggressive`（积极纠正） | 仅对影响大且能由页面图像确证的源字错做**原样恢复**；逐条留证据与 diff |

**硬约束（任何档位不变）**：① 只作用于源字错（笔误/OCR 偶发错字），加工损伤/结构错误/
生成失败**照修、不受开关影响**；② aggressive 也禁止生成式猜补，只能从页面图像/冗余材料
原样取回，证据不清降回保守；③ 禁止删减；每次修改留 diff + 备份 + 回滚。

实现（唯一权威在 `bca/policy.py`）：

- `resolve_source_text_policy(ctx, params) -> (policy, source)`：严格校验三档；
  优先级 工具参数 > 环境变量 `BCA_SOURCE_TEXT_POLICY` > 会话文件
  `<run_dir>/bca_session.json` 的 `source_text_policy` > 默认 `conservative`；
  `source ∈ {param, env, session, default}`；非法值 `BcaError`；
- `diagnose`：返回生效档位 `source_text_policy` + 来源 `policy_source` + 对应档位
  说明 `policy_note`；findings 的分类/动作口径不变（本轮 findings 仍只含加工损伤/结构类，
  源字错识别留待后续场次）；
- `popo_update` 源字更正**硬闸门**（关键防乱动作）：
  - 传 `source_text_correction=true` 才表示"本次改的是源字错"；闸门先解析策略，
    不是 `aggressive` 直接 `BcaError(needs_human=True)`（silent/conservative 只标注/保留，不改字）；
  - `aggressive` 下 `edits` **每条**必须带非空 `evidence`（说明从页面图像/冗余材料哪一处
    原样取回），缺证据拒绝；通过后仍走 dry_run（默认 true）+ 快照 + 审计
    （审计含策略/来源/逐条证据；返回 changes 每条带 evidence）；
  - `source_text_policy` 只与 `source_text_correction=true` 同用；不传该参数时
    旧行为**完全不变**（edits 仍只允许 id/set，加工损伤/结构修复照旧）；
  - `popo_insert_text`（插 Stage1 缺失的合成块）属结构/生成失败类，**不受此开关影响**；
- 测试：`tests/test_bca_policy.py`（35 例：三档解析/优先级/非法值/diagnose 回显/
  非源字错 findings 不变/写闸门各分支）；真实书只读 smoke 见
  `_regress/agent-runs/bca-fn-001/source-policy-smoke/REPORT.md`。

## 可读性巡检（readability_scan，14 项 check）

判卷器（exam）覆盖"目录题/召回/残留"，但覆盖不了"读起来是否像一本正常的书"。
`readability_scan(checks=[...])` 十四项只读巡检，全部确定性、小输出（列表 cap + 总数），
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
| `readability_sample` | readability_sample | 按全书标题边界均匀抽读 ≤20 页（含 back matter）：title/首末正文段/flags → 可疑页清单 |
| `heading_coverage` | 新增（阶段 A1） | 三方覆盖：印刷目录(structure.toc_entries) ↔ Stage1 text_level 标题 ↔ popo title；kinds=toc_entry_without_heading / stage1_heading_lost / title_page_mismatch / level_mismatch；保守归一（振り仮名括注/装饰符）+ 竖排拆字同页拼接；page_tolerance 可调；整书页码偏移推断（印刷页 vs 扫描页，如 defend +23）+ keep=false/页眉误标标题噪声过滤 |
| `latex_glyph` | 新增（阶段 A1） | TeX 缺字形（tex/*.log `Missing character` 按字符聚合）+ tex/md/epub 文本 U+FFFD/U+FFFF/NUL → high；无产物软失败 |
| `cover_guard` | 新增（阶段 A1） | 封面三格式 + 源图守卫：cover_missing_epub/md/tex（全缺=3×high，对应 check_format 旧假绿）、cover_inconsistent、cover_missing_source、cover_not_in_nav（L3 时序 bug 信号） |
| `jp_proofread` | 新增（阶段 A1） | 日文 OCR 校对：年号年份越界 / 3 位漢数字年掉首「一」/ 拉丁 O 代替〇 / 汉字年里的阿拉伯 0 / close-only 引号（low）；只报候选，高严重度优先 |
| `pseudo_text` | 新增（2026-11-01，用户批准能力；**观察项/准入待定**：真实信号目前仅圣殿 1 本，第 2 本真书出现前不视作已固化） | 生成失败伪文字候选（修复边界 §4.1）：image_overlap（text bbox 被同页 image 覆盖 ≥80% 且长文本/文字可疑）/ ngram_loop（n-gram 循环，给单元·次数·覆盖率）/ char_run（同字符长串 / U+FFFD·控制符 / 低唯一字符率）/ kana_noise（中文书里的假名噪声；日文书不误伤）/ mojibake / pdf_text_mismatch（给真值 PDF 时文字层找不到 + 位于图片区域内，high）；只读、只报候选、失败方向=少报，删除须页图复核后走 popo_remove 归档 |

**cap 口径（阶段 A1 修复）**：默认 cap 提到"常见书全书不截断"水平——running_head /
chapter_boundary / section_number_body / quote_pair / heading_coverage / latex_glyph /
jp_proofread / pseudo_text 200、note_block 100、cover_guard 50、
paragraph_continuation 400、quote max_items 100；候选超 cap 时按全量顺序均匀抽样（首尾/back matter 有代表），`total`
与 `counts` 仍是全量语义。修复前 cap 60 曾让 p308 年譜永远看不到（审计病例）。

设计纪律（docs/BCA-工具台-v0.md §9.2）：只读、只报候选、失败方向=少报；
修复仍由 dry_run 写工具完成（structure_set / popo_remove / popo_update / structure_rebuild / popo_insert_text 等）。

## 阶段1 新增工具（2026-10-31，图片资产 + 表格图片兜底）

> 背景：Stage1 会丢整页图/插图（izuno p2 川端康成肖像），复杂表格在 EPUB/md/TeX 三格式里
> 无法可靠还原。新口径：可还原的复杂表格 → 重排为可解析 HTML（数据侧修）；高度复杂、OCR 已
> 灾难的表格 → 从原 PDF 裁图做图片资产，三格式都显示该图。阶段1 只提供能力与标记，渲染层
> （stage3_epub/stage3_export）在阶段2 接入。

- **pdf_crop_image**：`page` 或 `pages`（1-based，最多 32 页）+ `bbox`（页内归一化
  `[x0,y0,x1,y1]`，越界 clamp 到 0..1）+ `dpi`（36..400，默认 200）→ PNG 存
  `<workdir>/assets/`（自动建目录）。多页按给定顺序**纵向 stitch**（`gap` 页间白缝 0..64px）；
  只允许同宽拼接（宽不同 -> BcaError 不动作，符合"失败方向=不动作"）。重名自动加 `-2/-3`
  后缀，**绝不覆盖**既有资产；新增资产无需 backup，但逐条写审计。`dry_run` 默认 true。
- **popo_insert(mode="image")**（原 popo_insert_image，2026-11-01 并入 popo_insert）：插入
  `type=image` 块：`asset`（workdir 内相对 posix 路径，禁绝对路径/禁 `..` 逃逸，必须存在且可解码）
  + `page`（1..全书页范围）+ `bbox`（归一化，0..1）；
  可选 `caption` 会紧跟插入一个 `type=image_caption` 块（`image=新图片块 id`，与 Stage1 转换口径
  一致）；`before_id/after_id`（必须同页）或 `position=start|end` 定位。新块 id = 现有最大 id+1、
  `source_label=bca_insert_image`；同页同 asset 同 bbox 去重 skip；全量校验 all-or-nothing；
  dry_run 默认 true、真写前快照、逐条审计。
- **table_fallback_mark**：对 1..20 个 table 块（按阅读顺序，页码不递减；可跨页续表）用**块
  bbox**（可 `padding` 外扩 0..0.1、clamp 0..1）裁图；多块跨页/同页纵向 stitch 成一张资产
  （同宽校验，宽不同 -> 不动作），写块字段
  `render_as_image={asset,pages,source:"pdf_crop",block_ids,primary_block_id,dpi,bboxes,width,height,created,reason,evidence}`。
  渲染层按 `primary_block_id` 只渲染一次资产，同组其余块跳过。dry_run 默认 true、真写前快照、
  审计含 evidence/reason；写 popo 失败会回收本轮新生成资产。
- **table_complexity_scan**（只读）：解析 table HTML，统计列数/行数/最大 colspan/rowspan/
  表头行数/多层表头/表内 `<img>`/框线字符/单元格文字长度/行列不齐/空列/跨页续表，输出
  `fallback_candidates`，`verdict=fallback|restorable|review`：
  强信号（格内嵌图、复杂框线、多层表头且行列错乱、大量合并且行列错乱）才建议 `fallback`；
  colspan 跨表头/行列不齐/空列/数据行合并 -> `restorable`（先尝试重排 HTML/重载数据）；
  超宽（≥12 列）/超长（≥30 行）/单元格文字粘连/多层表头/跨页 -> `review`。
  **失败方向=少报**：没有信号的干净表不报；只读不写盘。

## 脚注映射工具面（footnote_tools，第 6 场）

把「正文 marker（`$^{①}$` / `<sup>①</sup>` / 裸上标 `^{26}` / 方括号 `[1]` / 裸圈码 ①）↔ 注文
（page_footnote 块 / 章末·书末注释节）」的绑定做成**可验收的数据层**，供渲染层（stage3_epub /
stage3_export）消费。失败方向 = 不动作：无 binding 文件 = 旧行为；证据不足不绑定；写操作
dry_run + 旧文件快照 + 审计，任一条非法整批不写。

- 数据契约（可选，`workdir/footnote_bindings.json`，不存在=旧行为）：

  ```json
  {"version": 1, "book": "baci", "bindings": [
     {"marker_block_id": 63, "page": 9, "marker": "①", "note_block_id": 65,
      "confidence": "high",
      "evidence": {"kind": "same_page", "detail": "同页 p9 注文块 65 开头编号 ①"}}],
   "unbound": [{"marker_block_id": 21, "page": 4, "marker": "①", "reason": "…"}],
   "notes_unreferenced": [65]}
  ```

  `kind ∈ same_page|numbering|endnote|page_image`；一个 marker（同块同 marker 串）只能一个目标，
  多 marker 可指向同一注文；未引用注文保留、不删不隐藏。
- 使用顺序：`footnote_inventory`（清点）→ `footnote_candidates`（默认 mode=candidates 生成
  候选；章末/书末注节配对用 mode=endnote，原 endnote_pair）→
  人工/页图复核 → `footnote_bind`（dry_run 预览）→ 真写 → `footnote_audit`（链接图验收，可
  `mode="products"` 统计 EPUB/md 的 noteref/脚注锚点覆盖率）。
- 口径/限制：marker 形态识别是"清单级"的（inventory 会列出裸圈码/方括号等弱形态；candidates
  靠同页编号/注节编号给置信度）；CIP/版权编目串块整块跳过（少报）；数学区内的 `^{...}`/`[n]`
  不算 marker；text 型注释节候选被 bind 接受，但当前渲染层只消费 `type=page_footnote` 目标
  （bind 会在 warnings 里提示）。
- 验收：`tests/test_bca_footnote_tools.py`（26 例）+ 真实书只读 smoke
  （`_regress/agent-runs/bca-fn-001/tools-smoke/REPORT.md`：baci/defend/hanyu/liuqing/izuno/born）。

## 安全纪律

1. 写工具一律支持 `dry_run`（默认 true），返回 diff；`render_outputs`/`render_page` 同样安全默认；
2. 真写前自动 `snapshot(action="create")` 快照（原 backup），`snapshot(action="rollback")` 可恢复；
3. 移除块必须先归档（`archive/removed_blocks_*.jsonl`），并写 reason + evidence；
4. 只读工具不改盘；写工具只碰 `structure.json` / `popo_blocks.json` / `epub/` / `md/` / `tex/` /
   `footnote_bindings.json`（`render_page` 只写预览图；`pdf_crop_image`/`table_fallback_mark` 只写
   `<workdir>/assets/`，重名自动加后缀不覆盖）；
5. 失败方向 = 不动作。

## 会话配置

`<run_dir>/bca_session.json` 示例：

```json
{"book": "baci", "pdf": "_regress/gold/baci/source.pdf", "source_text_policy": "conservative"}
```

相对路径按 run_dir 解析；也可用 `--pdf` 或环境变量 `BCA_PDF` 覆盖
（BOM 容忍，见 FIXLOG/image-cap 病例）。

`source_text_policy` 是可选字段（缺省 `conservative`），解析优先级：
**工具参数 > 环境变量 `BCA_SOURCE_TEXT_POLICY` > 会话文件该字段 > 默认 `conservative`**；
非法值报 `BcaError`（不静默降级）。详见下节「源字错更正力度」。

## CLI 示例

```bash
.venv/Scripts/python.exe -m bca list                 # 30 个工具（count=30）
.venv/Scripts/python.exe -m bca describe popo_update
.venv/Scripts/python.exe -m bca call pdf_read \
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
