# 第四场入口：defend 用户验收暴露的问题（2026-10-30 晚）

> 用户验收 `output/BCA验收-2026-10-30/03-defend-必须保卫社会.epub/.pdf` 时实测发现的问题。
> 本文只做**取证 + 根因候选 + 修复计划**，未修改任何产物；第四场（新对话）以此为目标。

## 0. 一句话

defend 的 EPUB/PDF 暴露了 **4 类结构性缺陷**（不是排版微瑕）：
① 前言边界错（Introduction 吞掉了第一章 One）；② 页眉被当正文/标题混入；
③ 26 条 Introduction 注文被当成普通正文行、黏连且混着页眉；④ TeX 英文引号方向错误（两边都是右引号）。
这些**判卷器（exam）全都没检出**——这是本轮最关键的教训：exam 目前只覆盖目录题/召回/几类残留，
不覆盖「读起来是否像一本正常的书」。BCA 必须补「可读性巡检 + 结构修复」能力。

## 1. 证据（可复现）

取证脚本：`_regress/agent-runs/bca-live-003/scripts/defend_acceptance_issues.py`、
`defend_issue_detail.py`、`defend_structure_evidence.py`（只读）。

### 1.1 front_matter 边界错 → Introduction 吞掉 One、One 标题丢失
- `structure.json`：`front_matter` 最后一项 `Introduction by Arnold I. Davidson` = **p13–28**；
- 权威事实（content_list/popo）：Introduction 正文到 **p23** 结束；`one 7 JANUARY 1976` 标题在 **p24**；
- 结果：`_body_range` 正文从 **p29** 开始 → p24–28（One 开头）被当作前言渲染进 `front_04.xhtml`；
  popo 的 title 块 `id=157 page=24 level=1 content='one 7 JANUARY 1976'` 因此进不了 body → **章标题 One 丢失**；
- EPUB nav 证据：`chapter_000` 的标题成了书名（默认 title），`One` 无节点；front_04 尾部可见
  `... 26. Ibid., p. 120. "Society Must Be Defended" 7 JANUARY 1976 What is a lecture? ...`（Introduction 与 One 黏在一起）。

### 1.2 页眉被当正文/标题混入
- popo_blocks pages 25–29 有 `type=text` 的页眉串：`"SOCIETY MUST BE DEFENDED"`、`7 January 1976`、
  以及 p26 重复的 `one 7 JANUARY 1976`（见取证脚本输出）；
- 这些页眉会作为普通段落渲染进正文（用户看到「中间掺杂页眉」）；
- 根因候选：`popo/convert.py` header 分支（首现记忆/`_PART_HEADER` 等）没有把「页顶运行头」统一丢弃；
  或 Stage1 把 running head 标成 text/header 后进入 popo。**BCA 产物层可先做**：检测「同一短串在多页页顶/页底重复」
  → 标记为 running head 并从正文移除（归档，不删内容）。

### 1.3 26 条 Introduction 注文被当正文行（不是 page_footnote）
- popo_blocks `page=21` 连续 26 个 `type=text` 块：`1. Claude Lévi-Strauss, Paroles données...` … `26. Ibid., p. 120.`
  （id≈130–155）；**它们不是 page_footnote**，所以渲染器按普通段落输出；
- 结果：26 条注文黏连在 Introduction 正文后、与 One 开头/页眉交错（用户看到的现象）；
- 根因候选：Stage1（PaddleOCR）把页脚注标成 text，Stage2 没有识别；现有 P5 修复只处理 `type=page_footnote`，
  对「text 型注文」无能为力；
- 这正好落在**脚注 marker↔注文映射**（`docs/BCA-脚注映射-挂账.md`）的范畴：BCA 需要先识别「这是注文」，
  再决定原位注文/章末注/书末注的呈现。

### 1.4 TeX 引号方向错误（PDF 首屏可见）
- PDF 第 1 页文本：`”Society Must Be Defended”:`（两个引号都是 **U+201D 右双引号**）；
- EPUB front_01 文本：`"Society Must Be Defended"`（两个都是 **U+0022 直引号**，阅读器/字体可能也显示为同侧）；
- 根因：`stage3_export._tex_escape` 未做英文成对引号转换，xelatex/ctex 把 ASCII `"` 渲染成 `”`；
- 修复方向：TeX 导出把成对 ASCII 引号转 `` ``…'' ``（或 U+201C/U+201D），并覆盖标题/正文/脚注；
  EPUB/md 可选统一为弯引号（需用成对规则，不能无脑替换）。

## 2. 为什么判卷器没检出来（核心教训）

- exam 的 71/24/15 题只覆盖**目录题 + 召回 + 4 类残留**；它不读「书读起来是否通顺」；
- 召回率对「注文变成正文」不敏感（文字都在，只是位置/类型错）；
- 「标题丢失/章节合并/页眉混入/引号方向」都没有对应 prop check；
- 用户「简单读 20 页就能发现」——这正是 BCA 应该具备的能力：**可读性巡检（readability scan）**。

## 3. 第四场建议（顺序）

1. **BCA 可读性巡检工具**（新增，只读）：
   - `running_head_scan`：多页页顶/页底重复短串 → 页眉候选（含 y 坐标证据）；
   - `chapter_boundary_audit`：structure front/back matter 边界 vs 正文标题/目录页码 → 可疑边界（如 p13–28 吞 p24 标题）；
   - `note_block_scan`：形如 `N.`/`①`/`[1]` 的连续短块（尤其集中在页底/章末）→ 注文候选（配合脚注映射）；
   - `quote_scan`：成对引号方向/直弯混用/同侧引号检测（EPUB/md/tex 三格式）；
   - `readability_sample`：像人一样抽读 N 页（标题连续性/段落断裂/页眉混入/注文位置），输出「可疑清单」；
2. **结构修复**（产物层，可回滚）：
   - `structure_set` 修 front_matter introduction 的 `page_end=23`（先 dry-run）；
   - `popo_update/popo_remove` 把 running head 文本块归档并移除；
   - 用脚注映射工具把 26 条 text 型注文重新归类/绑定（先做 inventory/候选，不硬改）；
3. **重渲染 + 验收**：exam（应不回归）+ 三格式一致性 + 新增可读性巡检 + 用户抽读；
4. **规则层候选**（另案，需批准）：`popo/convert.py` header 处理、front/back matter 边界、引号转换。

## 4. 第四场 DoD（建议）

- [ ] defend EPUB：One 章标题出现且与前页断开（nav 有 One、正文 p24 起）；
- [ ] Introduction 不再吞 One；26 条注文以「注文」形态呈现（不黏连正文、不被当正文段落），
      页面/章末位置合理（具体形态由脚注映射设计定）；
- [ ] 正文无页眉串混入（running head 全部归档/不渲染）；
- [ ] PDF：标题页引号方向正确（“…” 成对）；EPUB 文本引号可接受（直/弯统一）；
- [ ] exam 不回归（defend 15/15、prop 不新增）；三格式一致性关键字段干净；
- [ ] 独立验收（新 verifier）+ 用户抽读 20 页确认「像一本正常的书」。

## 5. 备注

- 本文件是**第四场目标**，当前未修；第三场（渲染层收拢）本身已独立 ACCEPT（23/23），
  但这些验收问题说明「渲染层正确 ≠ 书读起来正常」——草稿结构问题需要 BCA 继续修；
- 相关挂账：`docs/BCA-脚注映射-挂账.md`（26 条 text 型注文正是该设计的真实用例）。
