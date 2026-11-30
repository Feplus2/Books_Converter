# BCA 工具台 v0（坐在 BCA 椅子上，列我真正想伸手就有的东西）

> 2026-10-30 用户提出的开发方法：**不先从外部设计 BCA 架构，而是 Lead 亲自坐到 BCA 的位置上，
> 手搓一批自己想用、用着顺手的工具，边用边写工作流；站起来时 BCA 就成了。**
> "就像家的装修不是设计师设计出来的，而是屋主生活出来的。"
> 本页是第一次"坐进去"的产物：工具清单 + 设计原则 + 修复 playbook + 推进方式。
> 状态：**历史设计草案（2026-10-30）**，记录工具从真实修书需求中沉淀的方法，不是现行接口。
> 当前 30 个工具的准确名称、参数与返回以 `bca/README.md` 和 `python -m bca describe <tool>` 为准；
> 本文旧工具名与“下一批”想法不得直接当已实现能力或新任务执行。方向文档见 `docs/BCA-方向-2026-10-30.md`。

## 0. 方法（怎么"住"出来）

> **用户 2026-10-30 的原话（这是整套工具台的指导思想）：**
> "当你遇到想伸手拿工具却发现手边没有工具的时候，这个工具就是缺口。"
> "不要试图从外部教会一个 Agent 如何使用这套工具，应该让 Agent 自己去探索应该拥有什么工具，
> 因为使用这套工具的，是 Agent 本人。"
> "就像家的装修不是设计师设计出来的，而是屋主【生活】出来的。"

1. **拿一本真书、一个真失败，从头修到尾**（不是设计文档推演）。
2. 修的过程中**每想伸手要什么，就记一条"工具愿望"**；够用一次的先用临时脚本（ad-hoc），
   **同一动作用到第二次，就把它固化成工具**（带测试）。
3. 工具定稿标准：**BCA 不需要再写 Python**，调用即用；输入输出稳定 JSON；只干一件事；可组合。
4. 修完把"我这次怎么修的"写成 **playbook（工作流）**，交给 skills。
5. 反复几轮 → 工具台与工作流自然收敛，BCA 的架构就是这些工具 + 工作流的并集。

## 1. 工具设计原则

- **便宜路径优先**：能查 PDF 文字层/Stage1 原始 OCR，就绝不调 VLM 重读页面。
- **一个工具只做一件事**，名字是动词，参数显式，输出结构化；**工具总数控制在 ~30 以内**（LLM 记得住）。
- **每个工具都返回证据定位**：page / block_id / 文件 / snippet，方便 BCA 追。
- **输出对 LLM 友好**：小、分页、摘要优先；绝不让它一次吐 50 万 token（现有 popo_blocks.json 就是反面教材）。
- **改之前先预演**：所有 mutation 工具支持 `dry_run=true` 返回 diff；真改自动备份、可回滚。
- **只读工具不改盘**；写工具一律经过"白名单 + 备份 + 审计日志"。
- **失败方向 = 不动作**：拿不准就返回 `ok=false, needs_human=true`，不猜。

## 2. 工具清单 v0（按"我能伸手够到的层"分组）

### A. 真值层：读 PDF（唯一真值来源）

| 工具 | 一句话 | 输入 | 输出 | 成本 |
|---|---|---|---|---|
| `pdf_text_page` | 取 PDF 某页**文字层**（有则免费真值） | page 列表 | 文本+是否有文字层 | 极低 |
| `pdf_text_search` | 在 PDF 文字层里全文搜索 | query | 命中页+上下文 | 极低 |
| `render_page` | 把某页渲染成图（可指定 dpi/缩放） | page, dpi | 图片路径/尺寸 | 低 |
| `crop_region` | 裁剪页内区域并放大（看表格/页眉/小字） | page, bbox, zoom | 图片路径 | 低 |
| `stitch_pages` | **多页拼成一张图**（2×1 / 2×2 / 4×1 / 自定义行列，带页码标签与边距） | pages, layout, width | 图片路径 | 低 |
| `contact_sheet` | **缩略图墙**：N 页一张图，用来一眼扫"哪页碎了/空白/旋转/重复" | page range, cols | 图片路径 | 低 |
| `page_info` | 页尺寸/是否扫描件/是否有文字层/双栏风险 | page | JSON | 极低 |

> 用户点名的"多页拼图"就是 `stitch_pages`：读目录页一次拼 2–4 页、读章首页一次拼 4 页，
> VLM 调用次数直接降一个量级；`contact_sheet` 则是"扫一眼 50 页找异常"的廉价侦察兵。

### B. Stage1 原始产物层（引擎的原始 OCR，没被规则动过）

| 工具 | 一句话 |
|---|---|
| `stage1_list` | 列某页/某范围的原始块（type、bbox、text、来源引擎） |
| `stage1_get` | 按 block id 取原始块全文 |
| `stage1_search` | 在 Stage1 全文（content_list + md）里搜索（"目录页在不在""这句话在哪页"） |
| `stage1_md` | 取 Stage1 的 markdown 原文（按页/按行范围） |
| `stage1_sources` | 列出该书有哪些 Stage1 源（paddleocr / mineru / vlm / unlimited_ocr）及页数覆盖 |

> 用户的关键洞察：**Stage1 是"没被规则弄坏"的原始层**。某页碎了/重复了，先来这里找原句；
> 目录丢了，先 `stage1_search` 找目录页，找到就不用重读 PDF。

### C. Stage2 结构层（规则管线的块表/结构）

| 工具 | 一句话 |
|---|---|
| `popo_list` | 列某页/范围的块（type/level/page/content 截断） |
| `popo_get` | 取块全文（含来源 id 便于回溯 Stage1） |
| `popo_search` | 在块表全文搜索 |
| `popo_diff_stage1` | **同页对照**：Stage1 原始块 vs Stage2 块，指出"哪一步动了它/弄丢了" |
| `popo_rebuild` | 受控改块：合并/拆分/改类型/改层级/移页/删（带 dry-run + 备份；删除永远不许删内容，只能合并/移动） |
| `reassemble_paragraphs` | 给一组 Stage1 原始块 → **语义重拼**成正确段落（比如某页被拆碎/重复） |
| `structure_get` / `structure_set` | 读/改结构树（front/back matter、章树、toc_entries） |
| `page_offset_calc` | 用页脚印刷页码/书眉算出"印刷页 → 扫描页"偏移，并给一致性报告 |
| `rerun_stage` | 复用 Stage1 缓存，**按页范围**重跑 Stage2/Stage3 的指定子步骤（见下） |

> "同一个 stage 里继续打碎"：Stage2 可拆成 `title_first_vote` / `anchor_build` / `level_calibrate` /
> `dedup` / `paragraph_merge` 等小工具，每个都先给 dry-run 的"改动预览"，BCA 看懂了再真改。

### D. Stage3 渲染层（结构 → 成品）

| 工具 | 一句话 |
|---|---|
| `units_list` | 列出章节单元（标题/页范围/锚点） |
| `render_epub` | 用当前结构/块表重新渲染 EPUB（可只渲染改动过的章节） |
| `patch_xhtml` | 直接在成品 XHTML 上做受控替换（删残留标记、修错字），带 diff |
| `validate_epub` | 结构合法性（nav/链接/zip/悬空锚点） |
| `nav_dump` | 把 nav 树 dump 成缩进文本（人/LLM 都能读） |
| `footnote_pairs` | 检查脚注 marker ↔ 注文配对、悬空链接 |
| `residue_scan` | 扫残留标记（$^{}$、LaTeX、HTML、转义 $） |

### E. 诊断/验收层（判卷器就是这里的工具）

| 工具 | 一句话 |
|---|---|
| `diagnose` | **判卷器**：毫秒级输出 findings（分类/位置/证据/建议动作；带 `source_text_policy` 参数，默认 `conservative`） |
| `diagnose_global` | 全局健康摘要：页覆盖、目录条目数 vs 章数、页码单调、降级标志、低密度页 → "草稿可不可修" |
| `verify` | 改前/改后验收：问题减少、无新增、内容不丢 → ACCEPT/REJECT + 原因 |
| `invariants` | 硬不变量检查（内容覆盖不降/不悬空/不碰库内文件） |

### F. 会话/安全层

| 工具 | 一句话 |
|---|---|
| `backup` / `rollback` / `diff_report` | 每次改动前自动快照；可回滚；给人看的 diff |
| `budget` | 记录本次已花 API 调用/时间，超预算提醒 BCA 收手 |
| `report_to_user` | 生成"改了什么 / 剩余风险 / 置信度"的一页人话报告 |

## 3. 修复 playbook（工具怎么串起来）

**Playbook A：某页碎了/重复了**（用户举的例子）
`popo_diff_stage1(page)` → 若 Stage1 完好：`stage1_list(page)` + `reassemble_paragraphs` →
`popo_rebuild(dry_run)` → 真改 → `render_epub` → `verify`。
若 Stage1 本身也碎了：`render_page`/`stitch_pages` + 多模态重读 → `popo_rebuild`。

**Playbook B：目录丢了 / 结构崩了**
`diagnose` → `stage1_search(目录关键词)`；找到 → `extract_facts` + `structure_set` →
`render_epub`；没找到 → `stitch_pages(目录页)` 多模态读 → `extract_facts` → 重建结构 → 验收。

**Playbook C：疑似丢内容/漏页**
`diagnose_global`（页覆盖/密度）→ `pdf_text_page` vs `search_epub` 对照定位 →
回 Playbook A 或 `rerun_stage`。

**Playbook D：成品残留标记/脚注悬空**
`residue_scan` + `footnote_pairs` → `patch_xhtml` 或重跑 Stage3 → `validate_epub`。

**Playbook E：整本书结构性崩坏**
`diagnose_global` 判 C → 只重读骨架（目录页 + 每章首尾页 + 页眉）→ 重建 → 渲染 → 验收。

## 4. 推进方式（下一轮就按这个干）

1. 选一个**真实失败案例**（建议 baci P1：目录页扫漏导致篇标题错位 + 幻影篇题；现成、有已知答案）。
2. Lead 亲自"坐进 BCA 椅子"修这本题：只用工具/临时脚本，不手改数据；**边修边记工具愿望**。
3. 修完产出：①本次用到的工具清单（哪些要固化）②playbook 草稿 ③工具的接口草图 + 测试。
4. 第二轮换一个不同类型的失败（如丢内容/脚注），再收敛工具台。
5. 工具台稳定后，再谈 Agent 框架（内置 BCA）与 skills 定稿。

## 5. 已存在、可包装的代码资产（不用重写）

- `pipeline.py`（各阶段入口/缓存）、`stage1_*`（原始 OCR 产物）、`stage2_common.py`（结构规则，可拆子步骤）、
  `stage3_epub.py` / `stage3_export.py`（渲染）、`qc_book.py`（体检）、`vlm_client.py`（多模态）、
  `raster_snap.py`（页图渲染）、`exam/`（判卷器 v0）。
- 现状缺口（也正是本工具台要补的）：没有稳定 job/工具接口、诊断不落盘、没有受控修改入口、
  没有"像人一样翻页看"的批量读图工具。这三件补上，BCA 才有手。

---

## 6. 实测记录：第一场 bca-live-001（baci P1，2026-10-30 凌晨）

> 本节是「住进去再装修」的第一份实测账单：工具台第一次真刀真枪修完一本书的最后一公里。
> 结论先行：**纯产物修复路径成立（不改规则源码）**；21 个工具、120 个测试；完整修复记录见
> `_regress/agent-runs/bca-live-001/FIXRECORD.md`，证据与逐步 JSON 在同目录。

### 6.1 现状：21 个工具 / 120 个测试全绿

| 层 | 工具 | 数量 |
|---|---|---|
| 真值层 PDF | pdf_text_page、pdf_text_search | 2 |
| Stage1 原始层 | stage1_list、stage1_search | 2 |
| Stage2 块层 | popo_list、popo_diff_stage1、popo_update、popo_remove | 4 |
| 结构层 | structure_get、structure_set | 2 |
| 跨层阅读 | search_everywhere、page_dossier、extract_facts | 3 |
| 安全层 | backup、rollback、diff_report | 3 |
| 渲染/EPUB | render_epub、nav_dump、validate_epub | 3 |
| 诊断/验收 | diagnose、verify | 2 |

- 契约：`bca/README.md`；注册器：`bca/registry.py`；CLI：`python -m bca list|describe|call`
  （输出单 JSON，结构化失败 ok=false 但不崩）；会话目录里的 `bca_session.json` 指定真值 PDF。
- 测试：`tests/test_bca_contract.py` 15 + `tests/test_bca_read_tools.py` 56 +
  `tests/test_bca_mutate_tools.py` 42 + `tests/test_bca_diagnose.py` 7 = **120 tests 全绿**；
  另有真实 baci 只读集成用例（改前证据指向冻结副本，改后只断言「不回退」）。
- 工具目录快照：`_regress/agent-runs/bca-live-001/evidence/tool_catalog.md`。

### 6.2 修复 playbook B 的实测流程（22 步，总耗时 3.01s，零 API）

实际走的链路（与 v0 §3 Playbook B 的偏差见下）：

1. `diagnose`（改前体检 + 全局摘要）→ 确认只有 P3a 残留，无其他红牌；
2. `pdf_text_search('第二部分')` → p251/p252/p254 命中，看清 p251 是标题页、p252/254 是页眉；
3. `page_dossier(251)` / `page_dossier(254)` → 一页全景：PDF/Stage1/Stage2/toc_entries 对齐（**本次最高频工具**）；
4. `extract_facts([251,252,254])` → 罗列书内事实候选；
5. `popo_diff_stage1([251,254])` → 直接指出 p254 `header→title`（幻影篇题来源）、p251 副题 `text→title`；
6. `popo_list(ids=[1490,1491,1499])` + `structure_get(['toc_entries'])` → 锁定要动的块与截断条目；
7. `backup(label='before-p1-fix')` → 快照；
8. `popo_update` dry_run → apply（p251 id=1490：type=title, level=1, title_level=1）；
9. `popo_remove` dry_run → apply（p254 id=1499：归档后移除）；
10. `structure_set` dry_run → apply（toc_entries[41] 补全全题 + page=251，文本原样取自 PDF）；
11. `diff_report` → 6 条可读变更；
12. `render_epub` dry_run → apply（1.92s，旧 EPUB/封面归档，新 EPUB 4066757B）；
13. `nav_dump` + `validate_epub` → nav 54 节点、第二部分 → part_007、0 broken；
14. `diagnose`（改后）+ `backup(label='after-p1-fix')`；
15. 外部：exam.run_all + exam.compare + `verify` 工具 → IMPROVED / accepted=true。

**与 v0 Playbook B 的偏差**：v0 假设先 `stage1_search` 找目录页再 `extract_facts`；
实际本靶子的关键证据在 PDF 文字层（p251 标题页）与块层类型对照，`stage1_search` 不是必需。
下次遇到「目录页被扫漏」应先 `search_everywhere` 三源交叉，而不是死按 v0 顺序。

### 6.3 设计纪律的实测验证

- **dry_run → apply 分离**：每个写工具都先预演 diff 再真写，本次 22 步里 6 次预演；
- **写前自动快照**：`before-p1-fix` 快照含两文件 sha256；改后可 `rollback` 精确恢复
  （已在临时拷贝演练，两文件 sha256 恢复原值，见 `evidence/rollback_demo.json`）；
- **移除必须归档**：p254 幻影块完整记录在 `archive/removed_blocks_*.jsonl`（含 reason/evidence），不删内容；
- **diff 按 id 对齐**：真实规模 2141 块下，修复 diff 从「300 条下标位移噪声」变成 **6 条可读变更**；
- **失败方向 = 不动作**：validate_epub 遇坏 zip 返回 valid=false 不抛异常；rollback 遇坏快照拒绝动作；
- **审计**：所有写工具写 `bca_actions.jsonl`；本次 22 步另有 `bca_run/calls.jsonl`。
- **验收口径教训（独立复核发现）**：改后 h1 文本可能与被移除的幻影串逐字相同，**不能只看文本 diff**，
  必须看块层 id/type、title 页分布、nav 页面归属三路交叉；独立验收结论 ACCEPT（20/20 断言，0 回归）。

### 6.4 新出现的「工具愿望」（按本场实际伸手次数排序，下一批优先）

1. **`epub_locate(page|block_id)`**：给 popo 块/扫描页 → 找出它落在哪个 EPUB xhtml、哪个锚点、nav 哪个节点。
   本场为了证明「nav 目标 = p251」手工解包 + 反查，出现 2 次（验收 + 独立复核）。
2. **`compare_epub_text(before, after)`**：全书纯文本 5-gram 对照，回答「修完有没有丢内容」。
   本场用临时脚本 `evidence_epub.py` 写了两次（ad-hoc 与正式），应固化成诊断/验收工具。
3. **`popo_diff_stage1(include_level=true)`**：p251 id=1490 是「同类型 text，但 level=-1 掉级」，
   现有 type_changes 抓不到，只能靠 `page_dossier` 手工看 level。
4. **`render_epub` 配套刷新 md/tex**：本场只重渲染 EPUB，md/tex 仍是改前版本；产品交付必须三格式一致。
5. **`page_offset_calc` / `render_page` / `stitch_pages`**：本靶子用文字层即可确证，未用到；复杂案例需要。
6. **`source_text_policy` 真正生效**：✅ 2026-10-31 接口层已落地——`bca/policy.py` resolver（参数 > env BCA_SOURCE_TEXT_POLICY > 会话 > 默认 conservative）+ `diagnose` 返回 policy_source/policy_note + `popo_update(source_text_correction=true)` 写闸门（非 aggressive 拒绝；aggressive 需逐条页图/冗余材料 evidence）。真实源字错识别与保守标注清单、GUI 高级设置按约定后置。

### 6.5 对 v0 工具清单的修正记录

- 落地 21 个（比 v0 设想的 10–14 多）：多出来的主要是安全/验收底座（backup/rollback/diff_report/diagnose/verify）
  和渲染校验（nav_dump/validate_epub）——实测证明这些是「敢动手」的前提，不是可选项。
- 合并：`popo_get/popo_search` → `popo_list` 的过滤参数；`stage1_get/md/sources` → `stage1_list/stage1_search`
  的返回字段；`contact_sheet/crop_region/page_info/budget/report_to_user/invariants/rerun_stage/`
  `patch_xhtml/footnote_pairs/residue_scan` 暂未做（backlog，等第二次伸手）。
- 教训：**BCA 最常用的不是「万能工具」，而是「一页全景」和「跨层搜索」**；先把这两个做顺，效率最高。

### 6.6 第二场建议

1. 用同一套工具修 P2（baci「引言」被吞）或 P4（born 转义美元）——它们分别落在块层和 Stage1→Stage2 入口，
   可以检验工具台对不同失败形态的泛化；
2. 补 6.4 的 1/2/3/4 号工具（都是本场伸手两次以上的）；
3. 工具台稳了再谈 Agent 框架/循环、GUI 接入、MCP 封装（按方向文档 §6 优先级）。

---

## 7. 实测记录：第二场 bca-live-002（多失败形态 + 工具台 v0.2 + 循环原型）

> 第二场把第一场的「一次性修复」升级成「可重复的循环」：baci P2 + born P4 两本真实书、
> 两种不同失败形态，全部由 `bca_agent` 半自动循环执行（preview→apply）。
> 完整记录：`_regress/agent-runs/bca-live-002/{FIXRECORD_round2.md,ESCALATIONS.md}`。

### 7.1 工具台 v0.2：26 个工具 / 181 个测试

新增 5 个工具 + 1 个参数：

| 工具 | 层 | 用途 |
|---|---|---|
| `epub_locate` | 只读 | 块/页/关键词 → EPUB 文件与 nav 定位；**缺失块检测**（P5/P3a 取证） |
| `compare_epub_text` | 只读 | 改前/改后 EPUB 文本对照（段落多重集 + 5-gram + boundary 归因；内容不丢） |
| `popo_insert` | 写 | 从 Stage1 **原样插回**被规则丢掉的块（P2 的关键工具） |
| `popo_unescape` | 写 | MinerU markdown 转义工件的保守机械反转义（P4） |
| `refresh_exports` | 写 | 结构/块表改动后重导出 md/tex（旧目录归档，可回滚） |
| `popo_diff_stage1(include_level)` | 只读参数 | 同页对照增加层级变化（P1 掉级可见） |

测试：contract 15 / diagnose 7 / read 60 / epub 26 / mutate 48 / export 17 / agent 8 = **181 全绿**。

### 7.2 半自动 BCA 循环原型（`bca_agent/`）

- **定位**：规则策略库 + 执行器，不是自主 Agent；但把「诊断→取证→预演→备份→修→渲染→刷新→
  内容不丢→改后体检→验收」整条闭环和预算/停止/升级/回滚/审计做成了真实可跑的骨架。
- 策略库：`text_title_promote`（P1）、`insert_missing_stage1_title`（P2）、`md_unescape`（P4）、
  `missing_in_epub`（P5，只升级）。
- 真实表现：P2/P4 均 preview→apply 跑通；P5 case 返回 escalate 无修改；重复执行返回 no_op（幂等）。
- **自动回滚真的会触发**：P2 第一次 apply 时，改后体检出现「新增嫌疑」（实为判卷器 file 假阳性），
  循环自动 rollback 到写前快照——证明不变量不是摆设。
- 边界：规则覆盖四种形态；没有自然语言理解/自主规划；下一场才考虑接模型循环或 GUI 固定入口。

### 7.3 第二场修复结果（两本真实书）

| 书 | 失败形态 | 修复 | 验收 |
|---|---|---|---|
| baci | P2：p253『引言』header 被 convert 首现去重吞掉 | `popo_insert` 从 Stage1 idx=1907 原样插回（title L2）+ 重渲染 + 刷新 md/tex | toc 70/1 → **71/71**；043 保持 pass；内容不丢 |
| born | P4：MinerU 转义 `\$`/`\_` 工件 | `popo_unescape` 2 处机械反转义 + 重渲染 + 刷新 md/tex | toc 24/24；escaped_dollar 清零；EPUB/md 无工件 |

### 7.4 教训：判卷器也会误报（第二例）

- `exam.compare` 的嫌疑身份含 `file`；P2 插入章级标题导致 EPUB 章节文件重编号
  （chapter_009→chapter_010），同一处 P3a 残留被误判成「新增 1 + 消除 1」→ REGRESSION；
- 用 `semantic_compare.py`（身份=check/kind/snippet40，file 不参与）复算 → 无真实新增，IMPROVED；
- 这再次印证方向文档：**判卷器是工具不是真理**；BCA 必须能解释/覆盖判卷器误报，且 exam 修改要单独一轮。
- 独立验收结论：**ACCEPT**（15/15 required 断言 PASS；baci 71/71、born 24/24；判卷器 file 假阳性按“raw 假阳性 + 语义无新增”记录；
  封面 bug 由独立验收抓出并修复复验）。报告：`_regress/agent-runs/bca-live-002/verify/ROUND2_VERDICT.md`。
- 建议（下一轮 exam 小改）：compare 增加 `ignore_file` 或内容身份 + 「分章重编号不产生假新增」回归用例。

### 7.5 第二场暴露的新工具愿望（backlog）

1. `patch_epub_display`（显示层受控修补）：P3a 类 `<title>`/nav 残留如果想在产物层修，需要一个
   “只改显示层、不动正文/锚点”的工具（但要先界定允许范围，否则容易变成生成式改写）；
2. `epub_locate` 增强：匹配前归一化脚注上标标记（`$^{①}$`/`<sup>`/noteref），减少 P5 类误报；
3. `renumber_epub` / 章节文件编号稳定化：避免「内容没变、文件名变」导致下游/判卷器误判；
4. `inspect_footnotes`：脚注 marker ↔ 注文 ↔ EPUB 渲染三处配对核查（P5 的常规化检测）；
5. `refresh_exports` 之后做一次「EPUB vs md/tex 内容一致性」自动对比（本场靠人读 + 独立复核）。

### 7.6 第三场建议

1. **先拍板升级项**：P5/P3a 源码补丁、exam compare 小改（都需要用户批准）；
2. 若继续产品线：接通用 Agent 循环（模型读 tool 目录 + journal + 状态自己规划），
   或先做 GUI「AI 检修」固定策略入口 + 打包；
3. 再选第三本书（defend/saint/minfa）验证跨书泛化，但不建议在本轮同时铺开。

---

## 8. 第三场实测：stage3 渲染层收拢（2026-10-30，分支 stage3-render-consistency）

> 用户批准「收拢渲染层」+ 允许本地 commit（不 push）。本场把「三种格式说法不一」的根修掉，
> 并把三格式一致性变成 BCA 循环的不变量。

### 8.1 修了什么（源码）

| 问题 | 修复 | 验证 |
|---|---|---|
| P3a：EPUB `<title>`/nav/ncx 残留 `$^{①}$` | 新增共享 `_display_title()`：`$^{①}$`→①、白名单裸 `^{26}`→26、剥 HTML；EPUB 标题与 md/tex 标题共用 | baci EPUB residue 1→0；md/tex 标题清零 |
| P3b：defend 正文裸 `^{26}` 残留 | `_convert_latex_sup` 扩展：数学区外按白名单转 `<sup>`（数学区/非白名单/转义混排不动） | defend residue 2→0 |
| P5：EPUB 前后页 page_footnote 整块丢失 | `_render_pages_html` 收集并渲染页脚注（编号+注文；**不造 noteref/悬空链接**） | baci 7 条、defend 9 条（含 p288）恢复，与 md/tex 一致 |
| md/tex 丢封面行 | 新增 `ensure_cover_asset()`：已有根封面→旧 md/tex images→PDF 首页提取；EPUB/导出共用 | 三格式封面一致 |

另修判卷器假阳性（单独提交）：`exam.compare` 对「同一嫌疑因分章重编号换文件」做 moved 容错（`prop_moved`），
bca-live-002 的 baci P2 从 raw REGRESSION 变为 IMPROVED。

### 8.2 新增工具与不变量

- `check_format_consistency`（bca/format_tools.py，只读）：EPUB/md/tex 三格式对照
  （popo 块文本覆盖、标题、脚注、封面），27 个工具之一；20 个测试。
- `compare_epub_text` 增加 `display_change` 归因：`^{26}`→`<sup>26</sup>` 这类只改显示形态的缺段
  用 difflib≥0.90 配对，不再误报 real_loss（defend 实测）。
- `bca_agent` 循环在 render+refresh 后新增「三格式关键不变量」：**脚注缺失/封面不一致/格式读失败**才回滚；
  全量文本/标题覆盖率因各格式固有表示差异，只记 detail 供 BCA 判断（判卷器同构的失败方向）。

### 8.3 真实书回归（bca-live-003）

| 书 | 改前 | 改后（新渲染层重渲染） |
|---|---|---|
| baci（P1+P2 修复态） | 71/71，residue 1（P3a） | 71/71，residue **0**，compare IMPROVED，前页 7 条注文恢复 |
| born（P4 修复态） | 24/24，residue 0 | 24/24，residue 0，NO_CHANGE |
| defend（基线） | 15/15，residue 2（P3b） | 15/15，residue **0**，compare IMPROVED，前后页 9 条注文恢复 |

三本均：内容不丢（EPUB 增加=补回注文；md/tex 差异仅为显示形态替换）、封面三格式一致、
nav/validate 合法、qc_book 不新增红牌（baci 既有 1 红保持、born/defend 绿）。

### 8.4 教训（写给下一场）

- **判卷器也是工具**：moved 容错这次修在 exam，说明「判卷器自身也要被验收」；
- **格式一致性不是 BCA 的事，是渲染层的事**：BCA 只修块表/结构，不应逐格式打补丁；
- **失败方向=不动作**在渲染层同样适用：标题清洗/裸上标只对白名单动作，拿不准原样保留；
- 三格式一致性工具的全量 `consistent` 含固有表示差异，关键不变量要另行校准（脚注/封面/读失败）。

### 8.5 下一场建议

1. 规则层修复（P1/P2/P4 的 convert/stage2 根因）是否开（需用户批准语义改动）；
2. 产品化：GUI「AI 检修」入口 / Agent 循环接模型 / 打包；
3. 第三本书之后继续扩书验证（saint/minfa）与三格式抽检。


### 8.6 独立复核结论（verifier，对 HEAD 61f0abf）

- **ACCEPT**：23/23 required 断言 PASS、0 条真实回归、无正文内容丢失；529 tests 全绿；
- 封面三格式图 **sha256 完全相同**；P5 注文 baci 7/7、defend 9/9（含 p288）且无重复/悬空链接；
- 内容级 5-gram 删除 0/0；baci/defend 新增文本 100% 归因注文（571/571、1205/1205）；
- 校准审查：全量 `consistent=false` 为前置页/TOC/表格的固有表示差异（关键字段全清，脚注 0/0/0、封面一致、无 error）；
  建议下一版给工具补显式 `critical_consistent` 字段 + 格式级覆盖率阈值门禁；
- 剩余风险：P5 注文无 noteref（严格 sup↔注文编号映射未逐条验证）、护栏快照未覆盖 wiki/FIXLOG（最后提交已用 git show 单独证明）。

### 8.7 挂账：脚注/尾注 marker ↔ 注文映射（用户 2026-10-30 提出）

「过去靠纯规则基本不可能，现在有 BCA 完全可能」——设计草案、工具愿望、判卷器扩展与验收样例见
[`docs/BCA-脚注映射-挂账.md`](BCA-脚注映射-挂账.md)。核心：BCA 先清点全书 marker 与注文，
按上下文/页图提出带证据的绑定计划（拿不准不绑），判卷器新增链接图/覆盖率不变量，
把 EPUB 脚注从「有内容无链接/偶发错配」变成「可点击、可验收」。

---

## 9. 可读性巡检（BCA 的「像人一样读 20 页」能力）——2026-10-30 第四场已落地

> 来源：2026-10-30 用户验收 defend 时，人工读 20 页就发现 4 类明显问题（章节吞并/页眉混入/注文黏连/引号方向），
> 而判卷器全部漏检。用户明确：**这些明显问题应该在 BCA 范畴内，Agent 循环要能检出并修复。**

### 9.1 工具清单（2026-10-30 已实现：bca/scan_tools.py，5 个只读工具 + 61 tests）

| 工具 | 作用 | 证据形态 |
|---|---|---|
| `running_head_scan` | Stage1 header/footer/page_number 与 popo 同页对照 + 多页页顶重复短串 → running head/页码泄漏候选 | 页/block_id/Stage1 类型/重复证据 |
| `chapter_boundary_audit` | structure front/back matter 边界 vs 正文标题/目录页码 → 可疑边界 | 边界页/被吞标题/目录依据 |
| `note_block_scan` | 连续 `N.`/`①`/`[1]` 短块（尤其页底/章末）→ 注文候选 | 页/块 id/形状 |
| `quote_scan` | 成对引号方向/直弯混用/同侧引号（EPUB/md/tex 三格式） | 文件/行/原文 |
| `readability_sample` | 抽读 N 页：标题连续性/段落断裂/页眉混入/注文位置 → 可疑清单 | 页/现象/证据 |
| `footnote_*` | 见 `docs/BCA-脚注映射-挂账.md`（inventory/candidates/bind/audit） | 见该文档 |

### 9.2 设计纪律（与既有原则一致）

- 巡检工具**只读、只报候选**，失败方向=少报（拿不准不报）；
- 修复仍由 dry_run 写工具完成（structure_set / popo_update / popo_remove / binding），带备份/回滚；
- BCA 循环在「渲染后」同时看：exam、三格式一致性、可读性巡检；**新增可读性 findings 不得回滚**（只报告），
  由 BCA 决定是否进入修复策略；
- 判卷器扩展（readability prop checks）需单独一轮 exam 改动。

### 9.3 第四场实测（defend，2026-10-30 晚）

5 工具全部落地并对同一本书做「改前/改后」双向验证（证据：`_regress/agent-runs/bca-live-004/scans/`）：

| 工具 | 改前（冻结基线 live-003） | 改后（live-004 修复态） |
|---|---|---|
| running_head_scan | 24（21 页眉 + 3 页码；含 p25/165、p26/168） | **0** |
| chapter_boundary_audit | 3（front 吞章 1 + back 边界 2；body_start=29） | **0**（body_start=24） |
| note_block_scan | 15 candidate + 1 info（23 段 text 型注文 run） | **0 candidate + 24 info**（全 page_footnote） |
| quote_scan | 同侧 230 / tex 裸 ASCII 178 行 | 同侧 **13** / tex 裸 ASCII **14 行**（奇数引号段落残留） |
| readability_sample | p24 boundary+dup_title、p25/26 running_head_like | p24–26 flags **[]**；全量可疑页 13→11（余为固有 dup_title/short_fragment） |

**口径教训**：header_leak 类问题只靠「同一串 ≥6 页重复」会漏（每章页眉只 1–3 次），必须补「Stage1 类型 ↔ popo 同页对照」信号；
注文识别靠「标题分隔 + 编号 1..k 连续 + marker 占比 + continuation 片段」区域规则，纯 regex 单块判定会碎；
quote_scan 是**显示层近似巡检**（EPUB 直/弯混用按 DoD 只记 info；同侧/失衡/裸 ASCII 才 candidate），tex 裸 ASCII 与 PDF 同侧需分开计数。

---

## 10. 第四场实测记录：defend 结构修复（2026-10-30 晚）

> 用户验收第三场 defend 产物时读 20 页发现 4 类结构问题（判卷器 exam 全绿却一个没检出）。
> 本场按「住进去再装修」：先修（产物层），把过程中反复伸手的动作固化成 5 个只读巡检工具，再用同一批工具做改前/改后验收。
> 完整修复记录：`_regress/agent-runs/bca-live-004/repair/REPAIR_REPORT.md`；独立复核：`_regress/agent-runs/bca-live-004/verify/ROUND4_VERDICT.md`。

### 10.1 修复链路（22+ 步，零 API）

1. 基线冻结 + 改前证据：副本 bca-live-004、exam 改前报告、diagnose/nav/validate/format 快照、sha256 manifest；
2. 可读性巡检（5 工具）出「可疑清单」：24 running head、3 边界、23 段注文 run、230 同侧引号；
3. 产物层修：`structure_set`（front_matter 13–23 + back_matter 4 path）→ `popo_remove`（24 条页眉/页码，归档）→
   `popo_update`（241 条 text→page_footnote；66 条 Stage1 content_list 同步）→ `render_epub` → `refresh_exports` → xelatex 编译 PDF；
4. 改后齐检：exam compare（NO_CHANGE）、qc 绿、三格式关键字段（脚注 257/257/257、封面一致）、内容不丢归因、5 工具复跑、EPUB/PDF 亲读。

### 10.2 结果
- nav：第一章 `one 7 JANUARY 1976`；front_04 Introduction 不再含 One 正文、末尾 26 条注文 aside；各章末注 263 条全部进 aside；
- PDF 273 页：首屏 `“Society Must Be Defended”` 成对；全文无 ASCII 直引号；
- exam：15/15、prop 0、recall 不变、nav_rate 0.8667→0.9333；qc 绿；内容 strict preserved=True；
- 工具台：27→32 tools；bca 266 tests 全绿；新增 `format_tools` 的 TeX 引号 ligature 归一（三格式比对口径，避免引号显示层改动误报缺失）；
- 独立复核：fresh verifier **ACCEPT（62/62 required 断言、0 FAIL）**，报告 `_regress/agent-runs/bca-live-004/verify/ROUND4_VERDICT.md`。

### 10.3 教训与下一场
- **判卷器盲区要专门补工具**：可读性巡检与 exam 是互补（exam 管机械不变量，巡检管「像不像书」）；下一轮可把其中高置信 check 沉淀成 exam prop（单独一轮 exam 改动）。
- **产物层修复必须能回滚/可审计**：本轮 289 条结构 diff、24 条归档、66 条 Stage1 类型改动全部有 archive/backup；曾试的注文片段合并因 qc 黄牌回滚——教训：qc 口径也是产品契约。
- **同源根因要追到底**：用户报 Introduction 26 条注文，实际全书 241 条 + 后页边界错位；BCA 的价值是顺手把同根因的清干净，而不是只修被点名的那一处。
- 规则层（Stage1 注文识别、convert 边界/header、前后页渲染优先 popo type）仍需批准后单独一轮，否则下本书复现（FIXLOG 073）。

---

## 11. 工具治理（2026-10-30 深夜用户指示后新增，长期规则）

> 背景：第四场结束时模型面工具已 **32 个**，用户明确敲警钟——工具不是免费的，加工具要审慎；不应由用户提醒一次才收敛一次，要沉淀为规则。
> 完整任务书/审计表：`docs/BCA-第5场-工具治理与风格通道.md` §3。

### 11.1 准入原则

1. **默认不封装**：通用能力（读写文件/运行命令/读页图/网络）+ 文档处理依赖（PyMuPDF、ebooklib、lxml、BeautifulSoup、MiKTeX 等）能稳定做到的，不新增领域工具；
2. **四选一才升级为工具**：① 实际使用 ≥2 次；② 需要安全护栏（写/备份/回滚/审计）；③ 需要稳定 JSON 契约供模型判断/组合；④ 通用方式做不稳；
3. **合并优先于新增**：同一件事的不同侧面做一个工具的模式/参数，而不是多个工具；
4. **每个工具必须有**：一句话语义、参数/返回契约、失败方向、测试、文档条目；
5. **模型面工具预算 ≈20 是参考线，不是硬指标**（2026-10-31 用户拍板：“20 个工具只是上一个 Agent 画的红线而已…质量是最不能牺牲的东西”）。
   预算的作用是防无限扩张；**质量（语义清晰/契约自然/安全护栏/可测试/可发现）优先于数字**。合并必须让工具更好用，
   不许为凑数字硬塞 union 参数/混合语义——那种情况宁可拆回独立工具（第 5 场就拆回了 2 组）。
6. **每场收尾审计**：list 一遍，新增/合并/降级/删除都登记（含收益/代价/能力映射）；工具目录牌（MCP catalog）暂不做，等核心稳定后只做增量暴露。

### 11.2 第 5 场执行结果（32 → 22，质量优先）

**最终模型面 22 个**（`python -m bca list` → count=22；Windows GBK 控制台不再 UnicodeEncodeError）：

| 组 | 工具 | 说明 |
|---|---|---|
| 安全 | backup / snapshot(action=diff\|rollback\|list) | 3→2；rollback/diff 同属快照管理，新增 list |
| 读真值 | pdf_text(mode=page\|search) / stage1(mode=list\|search) / search_everywhere / page_dossier / extract_facts / render_page | 前两组各 2→1（同一数据层两种读法）；**render_page 新增** |
| 块/结构写 | popo_list / popo_diff_stage1 / popo_update(op=update\|unescape；style/style_group) / popo_insert / popo_remove / structure_get / structure_set | unescape 降级为 op；风格写入扩白名单；读写分离保留 |
| 渲染/产物 | render_outputs(formats=epub/md/tex) / epub_inspect(mode=nav\|validate\|locate) | 合并两对，且 render_outputs 一次调用固定 epub→md→tex（防 md/tex 过期） |
| 巡检/判卷 | readability_scan(checks=[running_head/chapter_boundary/note_block/quote/readability_sample]) / diagnose / verify / check_format_consistency / compare_epub_text | 5 巡检→1；**diagnose/verify、check_format_consistency/compare_epub_text 质量门拆回独立**（语义/输入/生命周期不同，硬合并会让契约变糊） |

- **2026-11-05 contd 写守卫补充**：`popo_update` / stage1 `popo_insert` 只接受 `contd=-1` 或实际存在块 id；`popo_remove` 新增 `clear_contd`（默认 false）与 `dangling_contd` 预览。未授权时在快照/归档/写盘/审计前拒绝；显式授权后仅清入边且清引用与删块同一原子写、同一快照、同一审计，绝不自动重连。自指/环不校验；`table_merge`、`render_as_image.block_ids` 尚未处理，详见 FIXLOG 128。

- **2026-11-05 contd_chain 第 15 项只读检查**：`readability_scan(checks=["contd_chain"])` 报 `dangling(high)` / `blocked(high)` / `unsupported(medium)`，不改盘。判据复用 stage3 helper 做全文档段落状态机 + 按 unit 第二遍合并；规则回捞的中间文本不误报、style 容器会报、passive 块不作 killer 归因，无资产 image/table 边界明示。41 个 contd_chain 用例及独立预言机验证通过；候选仍需页图判断，不能直接当自动修复指令。

- **质量门自审结论**：保留 6 组合并（snapshot / pdf_text / stage1 / epub_inspect / render_outputs / readability_scan / popo_update op）：语义自然、参数共享、旧契约平铺保留；拆回 2 组（diagnose/verify、check_format_consistency/compare_epub_text）：union 参数互斥、语义混杂。
- **能力不丢**：17 个旧工具名移除并逐名断言“未知工具”；每条旧能力都有迁移测试（映射矩阵见 `bca/README.md`、`_regress/agent-runs/bca-live-005/toolsmith/REPORT.md` §3）；测试 266 → **323 全绿**（未删/未弱化旧断言）。
- **render_page 规格**：fitz+Pillow；`mode=page|stitch|contact`；`bbox` 页内归一化 0..1（与 popo bbox 同口径，磅值明确拒绝）；`binarize`；dpi 36..600、单次≤64 页、单页>20MP 自动降 dpi、画布>40MP 按比例缩；越界页软失败；返回每页 `page_px` 有效像素元数据；只写 `<run_dir>/_bca_previews/`。
  实测：defend 11 个章首页一次渲染（dpi130，1105×1430/页）+ 4×3 缩略图墙；第 5 场验收包 previews 即其产物。
- **CLI 修复**：`python -m bca list` 在 Windows GBK 控制台因摘要含 ⑳ 抛 UnicodeEncodeError → `bca/cli.py` 入口 stdout reconfigure UTF-8 + 兜底，附回归测试。
- 残余 papercut（挂账）：`--args-file` 目前要求无 BOM JSON（PowerShell `Out-File` 默认带 BOM 会报 “Unexpected UTF-8 BOM”）；可用 `--args` 内联或 write 工具落文件。

### 11.3 经验流程（沉淀）

ad-hoc 脚本 →（第二次实际使用）→ Python 函数/内部 API →（满足四条件）→ 模型面工具（契约+测试+README）→ 每场审计。
反例（第四场教训）：区域判定/批量改型写成 repair/ 一次性脚本；正确做法「判断靠读、脚本只做机械执行」。

### 11.4 自主发现与修复循环（2026-10-31 用户校准，长期规则）

> **角色区分（2026-10-31 开发者纠正）**：本节的“无报告环”只适用于 **BCA 产品形态对最终非技术用户**；
> 开发阶段 DSH/开发 Lead 与开发者之间**必须汇报**（发现/方案/风险）。不得把产品态自主环套到开发协作上。
> 第 6 场本轮误用已纠正，见 `docs/BCA-交接-2026-10-30.md` §12.3。

- **BCA 主循环**：巡检 → 发现（现象+证据+置信度）→ 决策（修/不修/如何修）→ 动手（dry_run+备份）→ 自验（守恒/不回归/亲读）→ 固化（FIXLOG/playbook/工具或风格扩展）；**环内没有"向用户报告/请示"**；用户只在任务入口与交付验收出现（方向文档 §12）。
- **风格通道是常规能力**（与结构修复同级）：巡检时模型主动发现疑似特殊版式、自行决定标注/修复；拿不准不标（失败方向=不动作）。
- **"偏好"要固化**：什么值得修/修到什么程度/什么宁可不动，写进 FIXLOG 判例与 playbook；每场收尾审计时把新经验写回文档。
- 新工具/新风格仍按 §11.1 准入与"第二次出现才固化"；不做半成品。

## 12. 风格通道（style channel）——已落地（第 5 场）

> 用户原话：「style 字段是很有意思的方向，而且**不只是框**——还有其他没想到的特殊风格；希望**模型能传达、渲染器能支持**」。
> 数据契约：`popo/styles.py`；词汇表：`docs/BCA-风格词汇.md`；设计/取证：`docs/BCA-第5场-工具治理与风格通道.md` §2/§5；首个落地样例：defend 章首提要框（FIXLOG 074）。

- **数据面**：popo block 可选字段 `style`（语义风格名，白名单仅 `epigraph`）+ `style_group`（分组；缺省=单块自成一组；≤64 字）；缺省/未知 = 普通渲染（旧产物**文本/渲染零变化**：md/tex 逐字节一致；EPUB 全部 XHTML 逐字节一致，仅 `style/default.css` 新增未引用的 epigraph 规则——无 style 书不引用即无渲染影响）。
- **写入通道**：`popo_update`（`_ALLOWED_FIELDS` 扩 style/style_group；未知 style 非空 **BcaError 拒绝写盘**；空串/null=清除；只加风格不需 content evidence；dry_run+快照+审计不变）。
- **模型侧**：词汇表是文档不是工具；模型读页图/产物判断语义后标注，拿不准不标（失败方向=不动作）。
- **渲染侧（三格式，共用 popo/styles.py 判定）**：
  - EPUB：`<div class="epigraph" data-style-group="…">` + 逐行 `<p class="epigraph-line">`；CSS 居中/斜体/1px 细边框/无首行缩进；组内读序同页且 bbox 有效时按 y0 升序（p212 实测 OCR 块序与垂直序相反）。
  - TeX：`center + fbox + minipage{0.85\linewidth} + centering + itshape`，行间 `\\`；模板零新宏包；xelatex 两遍真实编译通过。
  - md：`> ` 引用块逐行 + 行末两空格硬换行。
  - 未知 style → 逐字节回退普通段落；非法/缺组 → 单块成组（内容不丢），口径写入 `docs/BCA-风格词汇.md` §1.5。
- **首批只上 epigraph**；verse/letter/quote_block 留注册表扩展位（不做半成品）；标题特殊显示（title_style）另案。
- **实测（第 5 场活任务）**：defend 11 组 43 块标注 → 三格式还原；内容守恒 20/20 PASS（EPUB 字符多重集不变 / PDF 字母多重集旧⊆新 / 43 行全在）；exam/qc 与第 4 场逐字段相同；Lead 亲读 11 章 PDF 页 + EPUB XHTML + md 引用块。证据：`output/BCA验收-第五场-2026-10-30/evidence/`、`_regress/agent-runs/bca-live-005/`。

---

## 13. 页图阅读经验（用户 2026-10-30 补充，工具设计参数）

> 用户原话：「多页拼成一页看会效率更高（但是要谨防字太小看不见，因此页数或许可以是变量）；还有二值化，让字变明显的操作。
> 这些，只是经验而已，你需要的话可以考虑记下来。」——已记，供 `render_page / stitch_pages / contact_sheet` 设计使用。

### 13.1 多页拼图（stitch）

- **用途**：目录页对开、章首、页眉条带、可疑页对比——一次看多页，VLM 调用次数降一个量级；
- **参数**：页数/行列是**变量**（2×1 / 2×2 / 4×1 / 4×4 / 8×1…），按任务选：目录页 2–4 页、页眉条带 8–14 页、缩略图墙 20–64 页；
- **谨防字太小**：拼图后单页有效像素要够（目录小字/脚注尤其），宁可少拼几页 + 提高 dpi；参数上要能同时控制「页数」和「每页 dpi/缩放」；
- 建议给每次拼图输出「每页有效宽度/高度」元数据，模型可判断是否看不清。

### 13.2 缩略图墙（contact sheet）

- 用途：371 页这种规模，先 20–64 页/张扫一遍找异常页（空白/旋转/重复/错页/图版），再对候选页放大；
- 给每格标页码，模型能指认「第几张、第几格」。

### 13.3 二值化（binarize）

- 用途：扫描件发灰/透背/对比度低时，二值化后字更明显（找目录页、核对小字、认章节名）；
- 参数：阈值/自适应要可调；先灰度→Otsu/自适应阈值→放大；保留原图与二值图两份，失败方向=原图回退；
- 注意：二值化可能吃掉细笔画/装饰边框（比如章首框），核对版式时看原图、认字时看二值图。

### 13.4 成本纪律

- 先文字层/巡检工具定位，再对候选页读图（不要一上来全书读图）；页图调用计入预算，拿不准时优先拼图/缩略图。

## 14. 规则层与 BCA 分工 / 第 6 场收口（2026-10-31）

- **边界定则**：规则层只修"确定性缺陷"（可判定 + 有产物层已验证修法 + 修完 BCA 少一步），每轮预算 ≤5 条、修完即冻结；判断性最后一公里交给 BCA 产品态。详见 docs/BCA-方向-2026-10-30.md §13。
- **第 6 场收口**：R1 born 转义 / R2 convert header 几何 + P2-B/P1-B' + 正文位 header 豁免 / R3 章末注识别 / R4 前后页边界 / R5 前后页优先 popo 类型；FIXLOG 病例 077；规则层已冻结。
- **决定不做**（本轮验证后回滚/不扩）：后页按标题自动拆分（light 元数据页码 regime 方差下过触发，失败方向不安全）；为单本书特调规则；覆盖性启发式（TOC 表格化/特殊版式/字体装饰等 → BCA 产品态）。
- **对 BCA 的输入**：规则层每清一类机械缺陷，BCA 的巡检/修复就少一类重复劳工；后续产品态轮次见 docs/BCA-第6场-规则层修复.md §2 验证协议与交接 §12.4。

## 15. 交付约定与看图约定（2026-10-31 开发者反馈）

### 15.1 验收交付：优先直接给 PDF

- 以后让开发者验收产物，交付包内**必须包含由 TeX 渲染的 PDF**（xelatex 两遍；可附带 EPUB/md 对照），不要只给 EPUB/路径。
  - 注意：这是 **DSH→开发者验收** 的约定；**产品交付给用户的格式仍是 EPUB/MD/TeX 可选，不强制 PDF**。
- 交付包命名：output/BCA验收-<场次>-<主题>-<日期>/；内含 00-验收说明.md 指向"先看哪个、看点是什么"。
- PDF 字体告警（如个别「○」「页」缺字形）如实写进验收说明；不因告警隐藏产物。

### 15.2 看不清的图：用 render_page 局部放大，不新增工具

- 现有 render_page 已覆盖：mode=page|stitch|contact、bbox（页内归一化 0..1）、dpi 36..600、binarize。
- 局部放大配方：render_page(mode="page", pages=[N], bbox=[x0,y0,x1,y1], dpi=300~600, binarize=true) → 输出在 run_dir，直接 read_image 看。
- 判断：**不新增放大工具**（工具预算与质量优先；bbox+dpi 已足够），把配方写进 playbook 即可；图仍不清时优先 binarize 与多 dpi 对比，不反复重渲染。

## 16. readability_scan 新增正文结构检查（2026-10-31 开发者验收反馈）

> 背景：伊豆の踊子验收发现「独立编号章节头/段末延续断段/日文引号断引」三类问题此前无工具能报（见 FIXLOG 078）。

- 新增 checks（只读、只报候选、失败方向=不动作）：
  - **section_number_body**：正文中独立成段的章节编号（【四】/（二）/一/１２ 等），应为标题却被当正文；
  - **paragraph_continuation**：段末延续标记（顿号/逗号/开引号等）却断开成段——跨页/跨块断句候选；
  - **quote_pair**：段内日文/中文引号配对不平衡（「」『』“”‘’）——断引候选。
- 用法：readability_scan(checks=["section_number_body","paragraph_continuation","quote_pair"])；返回 candidates/counts/total，候选带 page/block_id/snippet/confidence。
- 口径提醒：paragraph_continuation/quote_pair 扫的是 **popo 原始块**（渲染层规则合并前）；判断实际成品问题要对照 EPUB/PDF 渲染结果；长引文跨段属合法排版，需看上下文再动手。
- 巡检是"发现"，修复仍由 BCA 决策（提升/合并/重 OCR/标图），不自动动作。
- 成本：先 pdf_text/巡检定位，再对候选页读图；单页图调用计入预算。

## 19. 阶段 B（2026-10-31）：BCA 自主权验证（2 本新书 + izuno 复跑）

> 目的：无金标、无用户提示的新书上验证 BCA「自主发现→判断→修复→自验」。工作区 _regress/agent-runs/bca-b-001；
> 独立复核冻结副本 _regress/agent-runs/bca-b-002-audit；验收包 output/BCA验收-阶段B-自主权验证-2026-10-31/。

### 19.1 两本新书（fresh-context BCA 自主修复）
- hanyu（汉语语义学，447 页）：发现 19 条/修 10 组（运行头 18 块、p11 署名污染、4 处两行标题、6 小标题、
  竖排作者简介、引号）；running_head 18→0、nav 74→75、TeX 435 页 0 缺字、qc 无红。独立复核发现 2 类
  TeX/PDF 高项（未引用脚注丢失、⇌/∵ 缺字形）→ 本轮渲染层窄修（FIXLOG 089）后 delta 复核消除、无回归。
- liuqing（刘擎，382 页）：发现 19 条/修 9 组（36 页眉、导论边界、补充讲解/答学友问/索引层级、目次 3 处错值、
  42 思考题、8 块降级、脚注归位）；running_head 36→0、format 标题缺失 86/83/84→4/1/2、nav 60→101、qc 🟢、
  TeX 298 页 0 缺字；独立复核 **ACCEPT 高 0**。
- 高严重度：修复者报 audit high 24/37 均为 tree 元数据/工具口径 → structure_rebuild 层级主源修复（FIXLOG 086）
  + tree 重建后 audit high **0/0**。
- izuno v3 复跑：与 A3 逐文件 sha256 一致、工具复跑一致 → 无回归。

### 19.2 工具修复（B1 实证，2 本复现）
- structure_rebuild 层级主源按信息量选 title_level/level（hybrid 书 Stage1 压平）；audit 同步口径、
  Default Title 占位 high→medium、目次↔标题一字差不再 high（FIXLOG 086）。
- TeX 未引用脚注兜底 + ⇌/∵/∴ 字形映射（FIXLOG 089，hanyu 独立复核 H1/H2）。

### 19.3 独立复核结论
- liuqing **ACCEPT（高 0）**；hanyu **ACCEPT（delta 后，高 0）**；izuno **ACCEPT（无回归）**。
- 内容守恒 vs baseline 两本均无未解释丢失；三格式+PDF 亲读通过。
- 残余（medium/low，登记 C/工具缺口）：EPUB 前后页标题渲染（G2）、TeX 脚注/字形余项（G3）、format needle（G5）、
  nav 深度上限（G7）、URL/邮箱标点（G8）、audit 页码偏移（G9）、izuno 断引 71 挂账。

### 19.4 B 判定
- DoD 达成（liuqing 无提示完整自主修复通过 fresh 审计）；自主度报告 B3 见验收包。
- 阶段 C 启动：izuno readability prop + 全量真书回归 + 脚注映射；G9/G5/G12 等工具候选按复现次数进 C。

## 18. 阶段 A2（2026-10-31）：伊豆の踊子产品修复 + 渲染层窄修

> 依据：AUDIT 六高严重度（H1-H6）+ M/L；隔离 run _regress/agent-runs/bca-prod-002（v2 基线保留）。
> 交付报告：docs/BCA-阶段A2-交付-2026-10-31.md；验收包：output/BCA验收-阶段A2-izuno-v3-2026-10-31/。

### 17.5 阶段 C1 增量（2026-10-31）
- readability_scan 12→13 checks：新增 table_structure（表格结构体检：colspan 跨表头列 high / 行列数不齐 medium / 整列空 medium；失败方向=少报，只报候选）。
  依据：B1 用户反馈 hanyu p75 表结构崩塌（Stage1 colspan 错误）而 12 项检查均未发现。

### 18.1 数据侧（BCA 工具，自动 backup/审计）
- H5/H6/M2/M3：popo_update 29 edits（年譜 19 掉首「一」/2 拉丁 O/1 年号/6 引号 + 12 处额外 OCR；
  ○→〇、化粧/糸/一五/ジュニア）；jp_proofread 67→38（high 0）。
- H2：popo_update 16 edits + remove 1525（归档）+ insert 浮雲；toc_entries 5→15（印刷目次扫描页口径）；
  quote_pair 176→162；nav 下 10 内部章。
- H1/M1：popo_update 4 提升 + popo_insert_text 6 块（注/说明行/たまゆら/サナトリウム/一/三）；nav 注章+5 子条。
- structure：labels 写真/奥付（并消「页」缺字）+ structure_rebuild；p7 书名页 title 降 text（消 qc 空章）。

### 18.2 渲染层窄修（FIXLOG 081-084，带测试+真书回归）
1. md 标题层级映射（书题唯一 H1、单元 H2、小节相对下移；分章章题 H1）。
2. 封面页块前移使封面进 EPUB nav 第 0 条（无封面源=不动作）。
3. TeX \xeCJKDeclareCharClass{CJK}{"25CB}（○ 归 CJK；R2 通用 fallback 未做，挂账待批准）。
4. 前后页渲染文本与 popo 同步（同页+归一化 bbox 精确匹配才覆盖；使 H6/H5 的 popo 修正进入 EPUB）。

### 18.3 验收结果（v3 vs v2）
audit 19（high 8）→ **0**；latex_glyph 15→**0**；cover_guard 1→**0**；jp_proofread 67→**38**（high 0）；
heading_coverage 3→**1**（p217 课程表检查项误报）；check_format 0/0/0 consistent；EPUB nav 16→**35**
valid/broken 0；md 1×H1/12×H2/22×H3；TeX Missing 15→**0**；PDF 231→**233 页**（+2 新增标题预期），
NUL/FFFD 0；qc 🟡（missing_real 1=高原拆字块合并归档，字符守恒已证；无红）。内容守恒：md 多重集
增量==popo+标签增量（unexplained={}）；compare real_loss 9 条逐条归因，无丢失。

### 18.4 挂账
O1 p2 整页肖像图三格式全丢（Stage1 未出 image 块，跨范围新发现）；heading_coverage p217 FP；
jp close-only 38 low；C-R2 通用 CJK fallback 待开发者批准；audit nav 降噪口径修正已随 A2 提交。


## 17. 阶段 A1（2026-10-31）：补感官工具 8 项 + 巡检/格式口径修复

> 依据：docs/BCA-路线图-2026-10-31.md §2 阶段 A1（开发者 2026-10-31 拍板：8 项全批）、
> docs/BCA-研发闭环.md（工具/检查项准入）、独立巡检 AUDIT-独立巡检-2026-10-31.md（H1–H6）。
> 工具面 22→26；readability_scan 8→12 checks；bca 测试 323→468（新增 145）；
> 独立 verifier **ACCEPT**（初判 ACCEPT-WITH-FIXES → must-fix 文档+R1/R2 闭环后升级；84/84 探测 PASS，
> verdict + delta 见 _regress/agent-runs/bca-a1-001/verify/）。
> 证据：_regress/agent-runs/bca-a1-001/（realdata_summary.json + 各工具真实数据 JSON）；
> 交付报告：docs/BCA-阶段A1-交付-2026-10-31.md。

### 17.1 新增 4 工具（每个都有契约测试 + 正反例 + 失败方向）

| 工具 | 准入依据（≥2 次/覆盖不了） | 契约要点 | 真实数据验证（izuno 只读） |
|---|---|---|---|
| pdf_read | 扫描书无文字层：巡检 H6 p307-310 年譜需"页级重读后 diff"；pdf_text 只读文字层、stage1 是管线缓存 | pages/vlm/dpi/max_chars_per_page/min_text_chars → 页级 source=text_layer/vlm/none；VLM 失败只标 error 不编文字 | p307-310 四页均 no_text_layer（证实必须 VLM 重读）；测试 18 例；VLM 用 monkeypatch 替身，不真调网络 |
| structure_rebuild | H3 tree 旧化（tree 02:49 vs popo 03:31）；structure_set 只能改单点 | dry_run/use_toc → changes/preview/source_counts/backup；复用管线 popo.build_tree 逐键同 schema；只替换 tree；幂等；无 title/无层级/数据异常 → BcaError 不动作；B1 修：层级主源按信息量选 title_level/level（hybrid 书 title_level 常被 Stage1 压平，固定优先会拍平 tree） | dry_run：izuno changes added 12/removed 15/moved 48；source_counts titles 15/valid 15/matched 6；liuqing B1：primary_source=level（title_level 262/263 恒 1，level 1/2/3），tree 重建 high 37→0 |
| popo_insert_text | M1「一」「三」缺失、H1 語注五个作品注文标题（Stage1 无块，popo_insert 插不了） | items(1..50)/evidence 必填/dry_run → inserted/skipped/backup；id=max+1 不复用、bbox=null、source_label 可追溯；同页同 type 同内容 skip；all-or-nothing | dry_run：p14「二」(id55) 前插「一」(title L2) 预览 new_id=3340；未写盘 |
| structure_popo_nav_audit | H3 四方不一致（tree/popo/toc/nav）无工具可检 | sources/epub_path/max_findings → findings 10 kind（幻影节点/标题缺失/页码层级矛盾/nav 重复倒序）+ counts/truncated；纯只读不写审计；集成期降噪：合成占位节点（Page N - 块类型）聚合一条 low、nav_missing 以 popo 为主参照（不并集） | 19 条（high 8/medium 11）：油+二~七+扉页长标题未回写 tree、Default Title + 7 个页眉幻影节点、水国語成章、伊豆 tree p294 vs toc p8、nav 倒序 3 处；跨书：defend 473→220（tree 旧化仍如实报，nav 假缺失 192→10）、born 35→33 |

### 17.2 新增 4 检查项（readability_scan，只报候选不改盘）

| check | 检出（izuno 实测） | 说明 |
|---|---|---|
| heading_coverage | 3 条 stage1_heading_lost：p294「伊豆の踊子」/p296「乙女の港」/p217「水国語図画体操」 | 印刷目录 ↔ Stage1 text_level ↔ popo title 三方覆盖；处理振り仮名括注/竖排拆字同页拼接；page_tolerance 默认 2；整书页码偏移推断（印刷页 vs 扫描页；defend +23 实证，14/14 对一致）+ 噪声过滤（keep=false 页、页顶同文 header 误标标题）；数据缺失软失败。跨书反例：defend 25→0、born 2→0（修前 14 假页码 + 11 印刷目次页假丢标题） |
| latex_glyph | 5 字符 / 15 次缺字：○×7、页×5、桩/杀/盄×1（与 H5 完全对上） | tex/*.log Missing character 按字符聚合 + tex/md/epub U+FFFD/U+FFFF/NUL；无产物软失败 |
| cover_guard | 1 条 cover_not_in_nav（L3 时序 bug 仍在，三格式封面本身已在） | 三格式+源图封面守卫；三格式全缺 = 3×high（对应 check_format 旧假绿）；cover_missing_source 防重渲染丢源图 |
| jp_proofread | 18 处 3 位漢数字年掉首「一」+ 1 处年号越界 + 2 处拉丁 O + 46 个 close-only 引号 pair 候选（45 个段落块，low） | 年号年份校验/掉首「一」/拉丁 O 代〇/泛化 OCR 混字；close-only 属候选（跨段对话合法），高严重度优先 |

### 17.3 巡检 cap / 抽样修复（审计工具缺口"cap 让 p308 永远看不到"）

- 旧默认 cap 60/40/15 会让 back matter 候选永远不可见（病例：年譜 p308）。
- 新默认：running_head/chapter_boundary/section_number_body/quote_pair/heading_coverage/
  latex_glyph/jp_proofread=200，note_block=100，cover_guard=50，paragraph_continuation=400，
  quote max_items=100；超 cap 时按全量顺序均匀抽样（首尾/back matter 有代表），
  total/counts/truncated 保持全量语义。
- readability_sample 默认抽样从"只抽前 20 页"改为"全书标题边界 ±1 页均匀抽 20 页"，
  izuno 实测抽样页含 back matter（[..., 273, 275, 298, 306, 308]，verifier 独立复算）。
- 依据真实候选总数：izuno paragraph_continuation 364、quote_pair 176；defend max 24。

### 17.4 check_format_consistency 口径修复（H4/审计工具缺口）

1. 封面假绿：旧 len(set(presents))<=1 → 三格式全缺判"一致"。现 include_cover=true 时
   必须三格式全 present 才 consistent；新增 cover.present_count / all_missing /
   missing_formats / detail。
2. 归一化误报：md pipe table 语法（|---| 分隔行/行内 |）与 tex dash 码点变体
   （U+2500 ─ vs U+2014 —）导致 izuno id 3327/2505 误报 → 已修，无新增 missing。
3. 排除面（Lead 集成补）：structure.front_matter/back_matter 中 keep=false 与
   noise_ranges 页是"结构层明确不渲染"（封面 OCR/印刷目次由 nav 承载）→ 不参与文本/
   标题/脚注比对，返回 excluded{pages,blocks,reason}。izuno missing 3/4/4 → 0/0/0、
   consistent=true（真实缺失为 0）；保留页缺失仍照报（有反例测试）。

### 17.5 已拍板的契约偏离/口径（Lead 2026-10-31，A1 范围内接受）

- structure_rebuild 排序用 (page, 块表顺序) 而非任务书原写 (page, id)：popo_insert_text
  新块 id=max+1 可插页首，按 id 排会与块表/渲染读序不一致；未改块表时两者等价。
- structure_rebuild 层级优先 title_level（再 level，再同文 toc）：izuno 会把 p1/p7 两个
  title_level=1 但 popo level=-1 的书名块重建为 tree 节点（tree 只影响 qc/审计，不被
  EPUB 渲染消费）；A2 若需尊重 popo level，改 fallback 顺序即可。
- "绝大多数 title 无有效层级"阈值=有效层级 ≤1/3 拒绝（失败方向=不动作，常量可调）。
- popo_insert_text 页范围=块表最大页（无块页无法定位 → 拒绝，无例外口子）。
- 残余（挂账）：cover_not_in_nav（stage3 时序，L3）；jp_proofread close-only 噪声（low，
  note 提示人工判断）；heading_coverage 只报候选（水国語课程表被 Stage1 误标标题属候选语义）。

### 17.6 验证

- 单测：tests/test_bca_*.py 15 文件 468 tests 全绿（新增 test_bca_pdf_read 18 /
  test_bca_structure_rebuild 12 / test_bca_pop_insert_text 17 / test_bca_audit_tools 29 /
  test_bca_scan_extra 56；format_tools 23→31、scan_tools 66→67）。
- 真实数据：izuno 只读跑 8 项 + 只读哈希守卫（6 个产物文件 sha256 调用前后不变），
  结果见 _regress/agent-runs/bca-a1-001/evidence/realdata_summary.json。
- 发现并修复既有陈旧测试：test_render_epub_end_to_end 断言"根级不留 cover.jpg"与
  FIXLOG 079 有意保留行为矛盾（HEAD 888f419 复现），已按 FIXLOG 079 更新断言。



## 20. 工具合并 35→30（2026-11-01，用户指定：M1–M5）

> 触发：用户指出"工具从 22 涨到 35，增加工具不是免费的"，要求按准入审计合并入口。
> 依据 `docs/BCA-工具面审计-2026-11-01.md` §2.2（5 组可合并 → 30；观察 `search_everywhere`、
> 条件保留 `table_fallback_mark`）。原则：**只合并入口**，行为语义不变、能力零丢失；
> 旧名一律从注册表移除（不做别名，调用返回"未知工具"）；每批带契约测试 + 真书只读冒烟。

| 批 | 旧工具 | 新入口 | 分派/参数 | 行为保留与验证 |
|---|---|---|---|---|
| M1 | `pdf_text` | `pdf_read(mode=page·search·vlm)` | mode 默认 page；page=文字层页读（原 pdf_read，vlm 布尔兜底保留）；search=原 pdf_text(mode=search)（压白/ASCII 折叠/limit/context）；vlm=强制逐页 OCR | page 输出加 quality、search 输出加 pdf/page_count/mode；跨 mode 参数拒绝；`tests/test_bca_pdf_read.py` 迁移 pdf_text 用例（56 tests） |
| M2 | `backup` | `snapshot(action=create)` | action 默认 diff 不变；create 收 label/files | 快照/manifest/审计/rollback 全保留；`bca_agent/loop.py` 写前快照同步；审计记 tool=snapshot、params.action=create |
| M3 | `extract_facts` | `page_dossier(mode=page·facts)` | mode 默认 page；facts=原 extract_facts(pages) | 输出原样 + mode 回显；跨 mode 参数拒绝（`tests/test_bca_read_tools.py`） |
| M4 | `endnote_pair` | `footnote_candidates(mode=candidates·endnote)` | mode 默认 candidates；endnote=原 endnote_pair 全参数 | endnote 输出原样 + mode 回显；only_unbound 共用；真实书只读 smoke 与旧报告逐项一致（baci/defend/hanyu/liuqing/izuno，`_regress/agent-runs/bca-fn-001/tools-smoke/REPORT.md` §2） |
| M5 | `popo_insert_image` | `popo_insert(mode=stage1·image)` | mode 默认 stage1；image=原 popo_insert_image items | 图片插入校验/去重/快照/审计全保留；实现懒加载 `image_asset_tools.insert_image_impl`（无循环 import） |

- 调用方/文档同步：`bca_agent/loop.py`、`bca/README.md`（清单 30 + 迁移映射 + 合并参数设计）、
  `bca_agent/README.md`；`tests/test_bca_contract.py` 工具面门禁（EXPECTED 30、LEGACY 增 5 个旧名、
  DISPATCH_PARAMS 增 mode、write 集合去 backup/popo_insert_image、新增 mode 默认值断言）。
- 验证：**62 个测试文件全 exit=0**（含 bca 30 个测试文件；本批新增用例：pdf_read 56、
  read_tools 67、mutate 68、image 21、agent 11、contract 29、footnote 36）+ 真书只读冒烟
  （pdf_read search 检索、page_dossier facts、footnote_candidates endnote 数字与旧报告一致、
  popo_insert image dry_run、snapshot create→list→rollback 链路）。
- 状态：完成（2026-11-01；按 AGENTS 未 commit，待用户指令）。
- 下一阶段（按用户 2026-11-01 顺序）：机械设计手册实战 ∥ OCR 伪文字清理能力 → 全库历史回归 →
  3 本全新书"零新增能力"冷启动验收（产品化门禁）→ 冻结 → 产品化讨论。
