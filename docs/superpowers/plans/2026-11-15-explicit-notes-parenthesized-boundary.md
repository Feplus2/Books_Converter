# 显式Notes括号编号源块段界 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan inline. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 显式Notes中的独立括号编号text源块跨页时保持段界，MD／TeX不再继承错误合并，EPUB原路径不变。

**Architecture:** 仅在 `_render_popo_body` 已有的 `preserve_notes_order` 分支增加括号编号源块边界。不得扩展 `_FN_MARK` 或改变注文身份；合法显式contd仍在既有先行分支处理。普通正文和非Notes沿用原行为。

**Tech Stack:** Python、unittest、既有Stage3／BCA工具；不新增依赖。

**Spec:** `AGENTS.md`；`HANDOFF.md` 233；真实复现 `_regress/holdout-next/weber-note-boundary-repro.json`；原始块／源页见 `_regress/holdout-next/weber-note-boundary-{blocks,source}.json`。

## Global Constraints

- 失败方向是不动作；不得按语义猜补文字、改变source_id或篡改来源。
- 仅修显式Notes括号编号源块，不处理其他新书反证、GUI、发布或注文新语义。
- 先RED后GREEN；源码变化必须跑十一项强制链、相关测试、固定缓存真书、QC与实际产物亲读。
- 用户允许自主窄修与酌情commit；本计划不擅自把累积工作树拆分提交，亦不push。

## Review Focus

- 非Notes／preserve_notes_order=False：保持原合并行为，由新增测试的负例固定。
- 合法显式contd：仍先按关系合并，沿用 `test_explicit_notes_preserves_continuation_text` 等现有测试。
- 既有 `[N]`／`N.` 注文：原 `_FN_MARK` 与绑定身份不变，由现有注文、绑定及十一项链覆盖。
- 部／章层级、图像、来源错字及跨页伪文字：本窄修不宣称处理，留原报告挂账。
- 工作副本冻结与只读fresh：后续真实默认／fresh必须零外层手工修数据、零fresh真实写入。

---

### Task 1: 显式Notes括号编号段界

**Files:**
- Modify: `stage3_epub.py`（`_FN_MARK`附近的局部匹配常量与 `_render_popo_body` 的 `numbered_note_boundary`）
- Modify: `tests/test_stage3_endnote_order.py`

**Interfaces:**
- Consumes: 既有 `_render_popo_body(..., preserve_notes_order=...)`、`build_units`、`render_unit_md`、`render_unit_tex`。
- Produces: 不改变公开签名或返回类型；仅显式Notes括号编号text源块不进入自动回捞合并。

- [ ] **Step 1: 写真实形状RED测试**

在 `EndnoteOrderTest` 新增 `test_parenthesized_numbered_notes_keep_cross_page_boundary`。构造显式Notes两页、两个独立text源块，页151以 `(4)` 起、页152以 `(5)` 起，均 `contd=-1`，来源id不同；使用真实复现的文本形态。断言生成单元的两块仍为独立 `<p>`，MD／TeX均不含 `英译者注（5）`，两个编号及完整文字各保留一次。

同一测试保留 `preserve_notes_order=False` 的既有合并行为作为负例；不改变显式contd分支。预期旧实现合并括号编号块而失败。

- [ ] **Step 2: 运行RED**

Run: `PYTHONUTF8=1 PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe tests/test_stage3_endnote_order.py`
Expected: 新增测试FAIL，其他旧测试无因本测试失败而误报。

- [ ] **Step 3: 最小实现**

仅在显式Notes的 `numbered_note_boundary` 增加 `^[（(]\d{1,3}[)）]` 局部匹配，不修改 `_FN_MARK`、绑定键、全局 `_should_merge` 或显式contd优先级。

- [ ] **Step 4: GREEN与完整验证**

Run: 同上；随后 `tests/test_stage3_export.py`、`tests/test_stage3_footnote.py`、相关测试及仓库十一项强制链。
Expected: 新测试及旧测试均通过；记录真实文件数／测试数，不沿用旧数。

- [ ] **Step 5: 真书、默认／fresh与文档**

对韦伯固定默认修后副本做dry-run→apply真实三格式重渲，核注(4)/(5)、其他注文、nav及源字段不变；三书固定缓存管线／QC／实际读回。若验证明确且不改其他语义，再从原普通草稿验证默认路径，独立fresh只读复核，不修改fresh书籍。

更新根HANDOFF、FIXLOG、wiki及运行报告，区分样例、通用能力与类收敛；若无独立默认证据，不称新书泛化闭环。

- [ ] **Step 6: 最终核对**

检查文档diff与新增临时文件；仅保留必要证据，不删除用户输入、既有回归或他人改动。用户已授权酌情commit，但没有完成独立验证前不提交；不push。
