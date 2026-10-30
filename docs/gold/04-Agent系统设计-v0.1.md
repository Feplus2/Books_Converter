# Agent 系统设计 v0.1（2026-10-18）

> 📌 **【2026-10-30 兼容性说明】** 本文的"内置 Agent 自迭代 + 多角色 + 人只审短清单"与 BCA 方向一致，
> 作为历史设计参考保留。**但金标依赖已降级**：5 本金标只用于校准判卷器自身，不是产品依赖。
> 方向以 `docs/BCA-方向-2026-10-30.md` 为准。

## 1. 目标

一个能**自迭代完善文稿**的 Agent 系统：输入 PDF，输出接近 gold 的 EPUB/MD/TeX；自己发现、分类、修复问题；只有真正不可判的才找用户。

不是“再写更多规则”，而是：
- 用 gold 当判卷答案；
- 用 case 库表达“错在哪、怎么判、怎么修”；
- 用判卷器/诊断工具驱动迭代；
- 规则收缩为不变量，具体修复由 Agent 按 case 决策。

## 2. 总体架构

    [PDF/页图]
        │
        ├─ Reader Agent A/B（独立 VLM 转写）
        ├─ Structurer Agent（TOC/页型/篇章树）
        └─ MinerU（第三源）
        │
    [Merge/Judge]
        ├─ 三源对齐 + confidence（high/medium/low）
        ├─ low 页进审计队列（页图 + 三源 + evidence）
        └─ 输出 gold 候选 / 问题清单
        │
    [Builder] → EPUB/MD/TeX/PDF（保留低置信标记）
        │
    [Diagnostician] ← gold 判卷
        ├─ 文本/结构/产出指标
        ├─ false green / false red
        ├─ 归类到 case（Cxx）
        └─ 提出规则/补丁/Agent 策略
        │
    [Agent 自迭代] → 在 gold + 回归集上验证 → 用户只审短清单/最终抽检

## 3. Agent 角色

1. Reader：页图→page JSON。必须两路独立；拒答记录；crop 放大。
2. Structurer：目录页/章首页/页眉；输出 pages.jsonl/toc/structure/headers。
3. Judge：合并 + low 裁决。必须能读页图；保留 low；写 arbitration。
4. Builder：TeX/EPUB；低置信可见；不美化掉问题。
5. Diagnostician：拿 gold 判 pipeline，产 case + 指标 + 最小复现。
6. Lead：任务拆分、质量门、gold 冻结、用户接口。

## 4. 自迭代闭环

1. 选定一本书 + gold。
2. 用当前 pipeline/Agent 产出候选。
3. 判卷器对齐 gold，输出差异：文本/结构/脚注/接缝/标题/图表。
4. 按 case 库归类；无对应 case 则新建。
5. 判断是“规则缺失/规则太宽/Reader 能力/结构先验/合并策略”哪类。
6. 做最小修复（规则/提示/后处理/Agent 策略），跑单测 + gold 回归。
7. 读产物（不是只看指标），确认没有 false green。
8. 更新 case 库/验收标准；重复。

## 5. 判卷器设计（先做最小版）

输入：gold/v1 与候选目录（pages/structure/epub/md/tex）。
输出：
- 页级：gold page ↔ candidate page 对齐；缺失/多页/文本相似度。
- 段级：漏段/重复段/跨页接缝/标题层级。
- 结构：TOC 条目命中、章首归属、页眉泄漏、nav 层级。
- 产出：EPUB nav/章节数、MD 标题、TeX 可编译。
- 报告：按 case 分类 + 证据页 + 建议；不自动改。

最小检查器（按 case 驱动）：
- C01 标记泄漏：正则扫 $...$、^{}、\cmd。
- C02 跨行丢字/脚注重复：句末标点 + footnote 去重。
- C03 跨页重复：last/first ≥N 字重叠；人工确认。
- C04 标题掉级：篇/章名在正文且无 heading。
- C05 low 清除：审计 low→medium 是否有 evidence。
- C07 脚注 “?”；C09 拒答缺口。

## 6. 指标

- 文本：CER/漏段率/重复段率/跨页接缝错误率。
- 结构：TOC 命中率/章首归属正确率/页眉泄漏数/空章数。
- 产出：EPUB nav 正确率、TeX 编译率、图表/脚注保留率。
- 过程：low 页裁决率、未决数、false green 率、人工分钟/本。
- 不以“low=0”或“章节数”当唯一指标。

## 7. 护栏

- gold 真值独立；pipeline/QC 只当被测对象。
- low 不可被任务激励清零；必须保留可见标记。
- 规则失效方向 = 不动作；不删内容/不乱并。
- 任何规则改动必须：case + 单测 + gold 回归 + 读产物 + FIXLOG。
- 用户只审：真正不可判项 + 最终抽检；不替 Agent 找排版错。

## 8. 路线图

Phase 0（现在）：5 本 gold + case 库 + 最小判卷器。
Phase 1：用 gold 测现有 pipeline，统计 false green/漏报；把高频 case 变成检查器。
Phase 2：MCP 工具层（读页图/裁剪/三源/判卷/TeX），Agent 可调用。
Phase 3：内置 Agent 自迭代（Reader/Structurer/Judge/Builder 编排 + 记忆/case 库）。
Phase 4：规模化：gold 只做 3–5 本校准；新书由 Agent 跑，人只审短清单。

## 9. 当前不做

- 不改主 pipeline 语义规则（等 gold/case 稳定）。
- 不把 5 本 gold 当“产品流水线”，它们是测试答案。
- 不 push、不外传。
