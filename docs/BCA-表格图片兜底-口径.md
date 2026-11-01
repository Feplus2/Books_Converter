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
- **TeX**：`\\includegraphics[width=\\linewidth,height=0.92\\textheight,keepaspectratio]{...}`
  （高度上限防旋转页/整页表被页边界裁切，jixie p409 实战；FIXLOG 118）；
  可解析表用 longtable 展开网格（不依赖 multirow 宏包，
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

## 5. 状态更新（2026-10-31 晚，实施后）

- 可解析表落点：hanyu 3 张已按页图重排（p70/p76/p442）；**md/TeX colspan/rowspan 展开已落地**
  （口径 A：锚点格有值、其余空；失败方向=展开异常自动回退旧口径）→ hanyu 27 张表 md/TeX 0 列错位；
  jixie 表内嵌图 533 张在 md/TeX 不再静默丢失（单元格占位 + 表后独立图片引用，md/tex 图片引用 889=356+533）。
- 图片兜底实装：hanyu p116 军衔括号树图（id=744）已用 table_fallback_mark 落地（三格式图片、validate 0 broken、
  文本多重集不变）；izuno p2 整页肖像（C2）按同能力实施中。
- 机判与人工结合：table_complexity_scan 在 jixie 593 张表给出 fallback 93 / restorable 285 / review 21，
  math-stress 人工亲读形成 evidence/table_fallback_candidates.json（fallback 10 等），作为后续批次输入；
  本轮不批量处理极端书（用户口径：可压测但不必过度优化）。
- 挂账：p314 id=2591 无框线语义栅格（待用户拍板）；p76 id=355 检查精度假阳性；jixie 93 张候选清单待后续批处理；
  表内嵌图 EPUB 仍格内 img、md/TeX 为占位+表后图（格式天花板，已可见不静默）。

## 6. jixie 实战批处理（2026-11-01，task-3，ACCEPT）

- 用当前代码端到端重跑 jixie（Stage2 Hybrid 真实 API 126 次 200、0 失败；Stage3 三格式 18.6s）后，
  对 **33 个书页**执行表格图片兜底：预算内 30 张复杂表（人工核过 10 张 + scan fallback/high 扩 20 张）
  + 3 张跨页续表补偿页（p23/p27/p138：MinerU 把本页表内容并进上一页 table 块，只兜上一页会丢本页内容）。
- 效果：EPUB 13.6→41.9MB / 33 图；MD 33 图引用；TeX 33 图引用；TeX→PDF 1947→**1665 页**（-14%）；
  内容守恒 ≈100% 可归因（表内文字被图替代 = 预期，正文/标题/脚注/封面无新增缺失）；
  EPUB validate valid、nav 55 不变；检查无新增红黄（既有项同因同数）。
- 实战发现：① TeX 图片只给 width 导致越页裁切（**已修 FIXLOG 118**：加 `height=0.92\textheight,keepaspectratio`，
  jixie 越界图 18→0）；② MinerU 跨页合并/空 table 占位页是数据层根因（建议全库回归时统一评估，不长期靠兜底补图）；
  ③ 旋转页（p24/p37/p409）兜底图保留原书方向（EPUB/MD 需旋转阅读）。
- 残余：未兜底 fallback 候选 **64 张**（预算外，清单见验收包 evidence/兜底批次/）；既有黄项（running_head 461、
  table_structure 45、无印刷目录页）不变。验收包：`output/BCA验收-jixie-机械设计手册-2026-11-01/`。
