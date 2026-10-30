# BCA 第 6 场（开发轮）：规则层修复 —— 把产物层已证实的问题沉淀为转换规则（2026-10-31）

> **开发者指示（2026-10-31）**：“先把正事搞定，规则层该改的改，我们现在在开发阶段！”
> 角色：**DSH（开发 coding Agent）→ 开发者汇报**；BCA 产品态自主环（无报告）不适用于本开发轮（见方向文档 §12.0）。
> 本文件是当前开发轮任务书；`docs/BCA-第6场-自主巡检.md` 是**产品形态目标，非本轮任务**。

## 0. 目标

把前几场**只在产物层修好、规则源码未改**的问题，沉淀为转换规则，使下一本书不再复现；每项带正反例测试与真书回归。

## 1. 工作项（优先级）

### R1 born P4：MinerU 转义工件 `\$` / `\_`（病例 068）
- `popo/convert.py` 新增 `_unescape_md(text)`，`emit()` 对 text content 套用；
- 规则：无 `\$`/`\_` → 原样；去掉 `\$` 后仍有未转义 `$`（疑似数学区）→ 原样；否则 `\$→$`、`\_→_`；混排拿不准原样保留（失败方向=不动作）。
- 回归：单测（纯转义/混排/数学区）；born `--skip-mineru` 重跑后 exam `escaped_dollar` 清零、EPUB 亲读 chapter_017/018 无工件。

### R2 convert header 分支几何改造（病例 065 P1-A / 066 P2-A）
- P1-A：`_PART_HEADER` 命中且 `bbox[3] <= 0.10`（页顶运行头带）→ skip（不产 title/text）。
- P2-A：正文位 header（`bbox[3] > 0.10`）→ emit `text`，不参与"全书首现去重"（仍记入 seen）。
- 回归：单测（运行头/正文位/首现去重正反例）；baci `--skip-mineru` 重跑：p254 幻影篇题消失、p253"引言"块恢复为 text；exam P1/P2 视后续 P1-B/P2-B 决定是否 fail→pass。

### R3 Stage1/2 text 型连续编号注文识别（病例 070/073 规则层）
- 在 Stage1→popo 转换或 Stage2 后处理识别：连续 ≥3 块、以 `N.`/`[N]`/`①` 开头且编号 1..k 连续、块短、成组位于章节尾/页底 → `type=page_footnote`；
- 守卫：编号必须 1..k 连续且 ≥3；命中不足不动作；不删内容、不改文本。
- 回归：defend（241 条章末注）与 izuno 注释区（同型）在规则重跑后自动成 page_footnote；exam/qc 不回归；单测正反例（正文编号列表不误伤）。

### R4 front/back matter 边界与 popo 标题交叉校验（病例 070/073）
- Stage2 后处理：若 front_matter/back_matter 页码范围内部出现 `level>0` 的 popo 标题且该标题匹配带页码的 toc 条目 → 收窄边界（如 Introduction 13–28 → 13–23）；
- 守卫：只在"边界内出现 body 标题 + toc 条目页码证据"时收缩；证据不足不动作；不移动内容、不删条目。
- 回归：defend 重跑后 front/back 边界自动正确（无需产物层修）；exam 15/15 不回归、nav_rate 维持；单测正反例。

### R5 前后页渲染优先 popo type（Stage3）
- `stage3_epub._render_pages_html`：前后页若存在 popo blocks（且引擎为 popo/hybrid），优先按 popo 渲染（这样 R3 的 page_footnote 在前后页也生效）；popo 缺失 → 回退 content_list（失败方向=旧行为）。
- 回归：三格式一致；baci/defend 前后页注文在 EPUB/md/tex 一致；其它书不回归。

### R6（视 R2 结果）baci P1-B 锚点救援 / P2-B 去重语义
- 若 R2 后 exam toc-043/044 仍未 pass：按 FIXLOG 065 P1-B / 066 P2-B 候选实现（改锚点/去重语义，需显式记录风险与失败方向）；否则不做。

## 2. 验证协议（每项）

1. 单测（正反例；tests/ 下对应文件）+ `python tests/test_structure_rescue.py` 等 AGENTS 链相关套件；
2. 真书回归：`_regress/agent-runs/bca-live-006/rules-regress/<book>` 副本上用 `pipeline.py --skip-mineru`（Stage2 可用 API；预算受控）重跑 baci/born/defend；defend 另可加 izuno；
3. exam：`python -m exam.run_all --book <book> --run <副本> --out ...`，与旧基线 compare（期望 043/044 fail→pass、无新增嫌疑、召回不退）；qc_book 绿/不新增红；
4. 亲读产物（nav/章首/注文/前页）；
5. 独立 verifier 复核（可选但建议，与产品轮相同纪律）。

## 3. 边界

- 可改：`popo/convert.py`、`stage2_common.py`（及必要的 stage1_*.py）、`stage3_epub.py`（R5）、`pipeline.py`（如需）、`tests/**`、docs/FIXLOG/wiki；
- 不改：`exam/**`（另轮）、用户书库、gold/night-batch（只读复制）、第 4/5 场已验收产物；不 commit；
- 语义改动逐条向开发者汇报（本文件 §1 已按开发者指示列出）；失败方向=不动作；预算受控（API 重跑按需、不反复重跑）。

## 4. DoD

- [x] R1/R2/R3/R4/R5 实现并单测全绿；R6 未做（P1-B'/P2-B 已以窄补丁落地；后退拆分经真书验证回滚，不扩规则）；
- [x] 真书回归：baci IMPROVED（0 变坏、toc-043/044 修好 1–2 题，LLM 方差）、born/defend NO_CHANGE、qc 不新增红（baci 红为基线既有）、召回不变；
- [x] 三格式与 EPUB 亲读通过：footnote 三格式 defend 213/213、baci 153/153、born 1/1；EPUB nav 亲读；
- [x] FIXLOG 065/066/068/070/073 规则层状态更新（病例 077 总账）；wiki/工具台同步；
- [x] 独立复核（verifier task-14）**ACCEPT 50/50 required PASS、0 FAIL**：verify/ROUND6_RULES_VERDICT.md；
- [x] 向开发者汇报发现/方案/证据（开发阶段必须汇报）。
