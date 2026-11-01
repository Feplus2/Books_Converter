# 挂账：脚注/尾注 marker ↔ 注文映射（BCA 高价值场景）

> 2026-10-30 用户提出：**「sup↔注文编号映射，过去靠纯规则基本不可能，现在有 BCA 完全可能实现。」**
> 本文件把想法固化为设计草案 + 工具愿望 + 验收口径，供后续排期（当前挂账，不阻塞现有轮次）。

## 0. 为什么纯规则几乎不可能

1. **标记形态多**：`$^{①}$`、裸 `^{26}`、`<sup>`、`[1]`、`1.`、`*`、`†`、`a)`、`(注)`……引擎/书籍/语言各不相同；
2. **编号 regime 多**：按页重置、按章重置、全书连续、罗马数字/圈码/字母混用；同一本书不同章还可能混用；
3. **同名/重号**：不同页都有 `①`；同页多个标记；正文里数字/上标还可能不是脚注（年份、公式、序数）；
4. **注文位置多**：页脚注（page_footnote）、章末注、书末注（如 defend 的 26 在正文 p163 的「注释」节）、
   图注/表注、前言/后记注（前后页渲染路径与正文不同）；
5. **损坏/缺失**：OCR 把标记认丢/认错、注文块被 convert 丢掉、marker 在标题里（P3a 次级缺口，未转 noteref）、
   翻译后标点/编号变化；
6. **规则只能做「同页+同形状+同顺序」的贪心配对**（现有 `claim_footnotes` 即此），拿不准时只能不动作——
   这正是「失败方向=不动作」下的能力天花板。

## 1. 为什么 BCA 可以做

- BCA 手上已有：页图（真值）、Stage1 原始块、popo 块表、EPUB/md/tex 产物、exam/verify、diff/rollback；
- 可以「像人一样」：先清点所有 marker 和所有注文，再按上下文/页图/编号连续性**提出候选配对并给证据**，
  拿不准的标 `needs_human`，而不是硬配；
- 判卷器可扩展出机械不变量（链接图/覆盖率/悬空/重复），让 BCA 的映射**可验收**；
- 最差情况也只是「不链接但保留注文」（内容不丢），不会比现在更差。

## 2. 任务定义（建议）

给定一本书的 popo_blocks（或重建后的块表），产出 binding 计划：

```
marker 出现处（text/title block id, 页, 字符位置）
  → 目标注文（page_footnote/note block id, 页/章末/书末）
  + confidence（high/medium/low）
  + evidence（同页/编号连续/注文开头编号/页图核对/周围文本）
```

约束：
- 一对一或**多对一**（同一注文可被多个 marker 引用，如「同前注」）；
- 未引用注文**保留**（不删、不隐藏，渲染为无回链注释）；
- 拿不准 → 不绑定（保留现状），不造悬空链接；
- 任何删减禁止（铁律 0）。

## 3. 建议工具（下一批 backlog）

| 工具 | 作用 |
|---|---|
| `footnote_inventory` | 清点全书 marker（含形态/位置/是否已链接）与注文块（页/章/书末），输出结构化清单 |
| `footnote_candidates` | 为每个 marker 生成候选注文（同页/同章/文末 + 编号/形状证据），给 confidence |
| `footnote_bind` | dry-run 显示 binding 计划与风险；真写只改「渲染映射/链接数据」，不动正文内容；带备份/回滚 |
| `footnote_audit` | 链接图检查：每个 marker 是否有目标、目标是否存在、是否重复、是否有未引用注文、内容是否丢 |
| `endnote_pair`（2026-11-01 并入 `footnote_candidates(mode=endnote)`） | 书末注专用（defend 的 26 类）：按编号+注释节文本配对，跨页允许 |
| `page_image_check` | 拿不准时裁页图给 VLM 核对 marker/编号（成本可控，只对低置信项） |

## 4. 实现形态建议（不破坏现有管线）

- **不改 artifacts 语义就不改**：优先在渲染前传入 `binding_map`（工具参数），无 map 时退回现有规则（失败方向=不动作）；
- 若必须落盘：popo 文本块加 `note_markers:[{marker, target_id}]`、注文块加 `note_id`，读取端做向后兼容（缺字段=旧行为）；
- 渲染层：正文/标题/前后页统一用 binding 生成 noteref/backlink；**标题脚注**（P3a 次级缺口）顺带补齐；
- BCA loop：新增 strategy `footnote_bind`（detect=inventory 有漏配/低置信；plan=bind dry-run→apply→render→audit），
  失败/低置信 → escalate（给用户清单：哪页哪个 marker 拿不准）。

## 5. 判卷器扩展（需单独一轮 exam 改动）

新增 prop check `footnote_link_audit`：
- marker 无链接（可能漏配）→ finding；
- 链接目标不存在/重复目标 → finding（悬空/错配）；
- 注文块未被任何 marker 引用 → info（不判失败，保留）；
- 内容丢失（注文文本不在产物）→ 失败。
失败方向=少报：拿不准 marker 是否真脚注时不报。

## 6. 验收样例（真实书）

- baci：前页 7 条注文（本轮 P5 已补内容、无 noteref）→ 补成可点击链接；标题 ①（P3a 次级缺口）；
- defend：前后页 9 条 + 书末注 26（front_04/back_00 的裸 `^{26}` 本轮已转 sup，但未链到注文）；
- born：单条注释，简单正例；
- 翻译书：编号/标点变化后仍能配对。

## 7. 状态与优先级

- **挂账**（用户 2026-10-30 明确「值得探讨，值得挂账」）；
- **2026-10-30 第四场进展**：defend 全书 13 个章末/后记注区 241 条 text 型注文已改 `page_footnote` 并以 EPUB aside / md·tex 章末 Notes 呈现（内容全在、无 noteref、无悬空链接）；
  `marker ↔ 注文编号绑定 + 可点击链接`仍挂账（本轮只解决「注文形态」，未做映射）。
- 依赖：先完成规则层修复（B）或产品化决策；若做，建议单独一轮（涉及渲染契约/链接，改动面中等）；
- 预期收益：**EPUB 脚注从「有内容无链接/偶发错配」变成「可点击、可验收」**，是 BCA 展示「读得懂书」的高价值场景。

## 8. 本轮实施口径（2026-10-31 晚，用户批准启动专项）

> 目标：把“marker ↔ 注文绑定”做成可验收的数据层能力；先工具 + 渲染 + 审计，再挑真书试点。
> 失败方向：无 binding 文件 = 旧行为；证据不足不绑定；任何写操作 dry_run + 备份 + 回滚。

### 8.1 新 artifact：footnote_bindings.json（workdir 根目录，可选）

JSON 结构（version/bindings/unbound/notes_unreferenced）：

- bindings[]: marker_block_id, page, marker, note_block_id, confidence(high|medium|low), evidence{kind: same_page|numbering|endnote|page_image, detail}
- unbound[]: marker_block_id, page, marker, reason
- notes_unreferenced[]: note block ids

- 不修改 popo 正文内容；只新增“链接映射”数据。无文件 = 走现有规则（同页贪心配对）。
- 多 marker 可指向同一注文（同前注）；一个 marker 只能有一个目标。
- 渲染层只消费 binding，不猜。

### 8.2 工具面（bca/footnote_tools.py，只读优先）

| 工具 | 说明 |
|---|---|
| footnote_inventory | 清点 marker（块 id/页/形态/上下文/当前规则是否已链）与注文（页脚注/章末/书末；块 id/页/编号）；返回结构化清单 |
| footnote_candidates | 为 marker 生成候选注文：同页 + 编号连续 + 注文开头编号 + 上下文/页图证据；给 confidence；只读 |
| footnote_bind | 校验 binding 批次（marker 存在、注文存在、id 合法、无重复/冲突）→ dry_run 展示 → 真写 footnote_bindings.json（备份旧文件 + 审计） |
| footnote_audit | 检查链接图：marker 无目标 / 目标不存在 / 重复绑定冲突 / 未引用注文 / 渲染产物链接覆盖（可选） |
| footnote_candidates(mode=endnote) | 章末/书末注专用：按编号 + 注释节文本配对，跨页允许（原 endnote_pair，2026-11-01 工具合并） |

### 8.3 渲染层

- stage3_epub：generate_epub 读取 workdir/footnote_bindings.json（不存在则 None → 旧行为）；_render_popo_body 用 binding 生成 noteref/回链（含标题内 marker，补 P3a 次级缺口）。
- stage3_export：md 的 [^id] 引用与定义按 binding；TeX 保持 footnote 自动编号，章末/书末注用列表，不造跨页链接。
- exam：可选 footnote_link_audit prop（覆盖率/悬空/重复/未引用；失败方向=少报）；本轮优先数据层 audit。

### 8.4 验收样例（试点书）

- defend：章末/书末注 26 条 + 前后页 9 条（注文已是 page_footnote，仍未链接）。
- baci：前页 7 条注文 + 标题内 ①（P3a）。
- born：单条注释（简单正例）。
- 回归：hanyu/liuqing/izuno 无 binding 文件时输出逐字节不变（或仅既有规则等价）。
