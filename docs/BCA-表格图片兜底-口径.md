# 表格策略与图片兜底口径（2026-10-31 用户拍板）

> 用户口径（2026-10-31 晚）：
> 1. **可还原的表格 → 转译成可解析的表格**（可搜索、三格式同构），这是首选；
> 2. **高度复杂的表格**（多层表头、合并单元格、格内嵌图+文字、复杂框线、OCR 已灾难）
>    → **图片兜底**：把原书版式裁成图片，三格式都显示该图；**由 BCA 检测/评估后自行决策**何时兜底；
> 3. PDF 跨页不是问题（只是 TeX→PDF 渲染层的事）；**MD/EPUB 没有「页」概念，跨页表格要拼接**；
> 4. 《机械设计手册》是极端压测案例，可测但不必为此过度优化。

## 1. 判定链（BCA 决策）

```
Stage1 出表 → popo table 块
   ↓
① table_complexity_scan（只读）→ verdict:
     restorable  可还原（列结构/合并可确定）→ 走②
     review      需人工/用户确认（语义栅格、无框线等）→ 挂账
     fallback    建议图片兜底（格内嵌图/重度合并/超宽/行列不可对齐）→ 走③
   ↓ 校验：必须看原书页图（render_page）确认印刷版式
② 数据/HTML 重排（popo_update，dry_run→backup→证据）
     + 渲染层 colspan/rowspan 展开（md/TeX 显式网格，与 EPUB 视觉对等）
③ table_fallback_mark（ids/bbox→裁图资产 assets/...，可跨页 stitch；
     写 render_as_image；dry_run→backup→审计）
   ↓
三格式重渲染（EPUB img / md 图片 / TeX includegraphics）+ validate + 内容守恒
```

失败方向（铁律 0）：**证据不足不动作**；只裁图不删文本、不改 structure；已有 HTML 表不丢内容。

## 2. 复杂度信号与优先级（table_complexity_scan）

| 信号 | 严重度 | 决策倾向 |
|---|---|---|
| table_cell_image（格内嵌图） | high | **fallback**（格内图+文字无法可靠还原为 HTML） |
| table_colspan_over_header（数据行 colspan 跨多个表头列） | medium | 先重排数据；重排不可确定 → fallback |
| table_heavy_merges / 行列表头多层 | medium | review → 页图确认 |
| table_over_wide（列数过多） | low | 先评估三格式溢出，必要时 fallback |
| table_merged_cells（一般合并） | low | restorable（HTML 保留合并，md/TeX 展开） |
| table_empty_column / table_long_rows | low | 多为检查精度/排版问题，不盲目动 |

## 3. 三格式表现约定

- **EPUB**：`<img src="images/<asset>"/>`，alt=表题（若有）；HTML 表保留 colspan/rowspan 原样。
- **MD**：图片引用 `![表题](images/xxx.png)`；可解析表用 **显式网格**——colspan 拆成多列（内容在首列，其余空），
  rowspan 拆成多行（内容在首行，其余行空），保证行/列数与 EPUB 视觉一致。
- **TeX**：`\\includegraphics[width=\\linewidth]{...}`；可解析表用 longtable 展开网格（不依赖 multirow 宏包，
  避免字体/宏包兼容风险；展开规则同 md）。
- **跨页表格**：可解析表靠 popo `table_merge` 合并；图片兜底用多页纵向 stitch（只允许同宽）。

## 4. 当前落地状态（2026-10-31）

- hanyu：3 张可还原表已修（p70 亲属词表 4 列、p76 比例表 4 列、p442 语言表 2 列）；
  10 张合并单元格表列渲染层 span 展开（task-8）；p116 军衔括号树图 → 图片兜底（task-9）；
  p314 id=2591 无框线语义栅格 → 待用户拍板。
- jixie（机械设计手册）能力压测：593 张表扫描 → fallback 93 / restorable 285 / review 21
  （其中 91 张表内嵌图 = 用户描述的“OCR 灾难现场”，正是图片兜底目标）。
- 新增 BCA 工具：`pdf_crop_image` / `popo_insert_image` / `table_fallback_mark` / `table_complexity_scan`
  （失败方向=不动作；资源写入 `<workdir>/assets/`）。
