# 03 验证：测试、回归、QC、亲读

> 规则原文见根目录 `AGENTS.md` 强制验证链。本页是怎么做。

## 单元测试（tests/，裸 python 可跑）

| 文件 | 覆盖 |
|---|---|
| `test_structure_rescue.py` | 结构语义回归主套件：截断/退化锚/模糊匹配正反例/level=0/救援位置闸门/锚点查重三明治/垃圾否决器/泛名书签位置锚定与层级重建/正文起点回收/Problem 前缀剥离/spine 词形 |
| `test_stage2_toc.py` | 目录页码重配、页码救援放弃条件、运行头收敛等（病例 001/003 系） |
| `test_stage3_merge.py` | 段落合并信号制（病例 018） |
| `test_stage3_promote.py` | 孤公式显示升级 |
| `test_stage3_export.py` | md/tex 导出：单元/公式/命名/双出/封面（病例 061/062） |
| `test_stage3_footnote.py` | 脚注锚定/悬空链接防护 |
| `test_stage3_endnote_order.py` | 显式 notes／章末注节的 MD/TeX 原位输出、各注节标题保留与顺序、普通 orphan 兜底与绑定去重 |
| `test_stage3_annotation.py` | 渲染标注（图注/表注/页脚注归属） |
| `test_stage3_render_consistency.py` | 渲染层一致性：`_display_title`(P3a)、裸上标白名单(P3b)、前后页 page_footnote(P5)、封面就位 |
| `test_style_channel.py` | 风格通道（第 5 场）：epigraph 三格式（EPUB 容器/CSS、TeX fbox 真实 xelatex 编译、md 引用块）、组内 bbox y 排序(p212)、未知 style 逐字节回退、非法组口径、无 style 真实副本零变化 |
| `test_stage4_translate.py` | 翻译批响应全覆盖校验（病例 020） |

跑法：`.venv/Scripts/python.exe tests/<文件>`（或 `pytest tests/`）。
**新增守卫必须带正反例用例。**

## 真书回归（暂存副本）

- `_regress/`（已 gitignore）放常驻暂存副本：PDF + `<书名>/`（引擎缓存
  工作目录）。重跑：`pipeline.py <暂存PDF> --engine <原引擎> --headless
  --skip-mineru`（stage2+stage3 一两分钟）。
- 书目按改动面选：Feeling Great（印刷目录+worksheet 噪声）、
  刘擎西方现代思想讲义（多 regime 页码、附录系列）、伊豆の踊子（无目录页
  纯形状栈）、Born a Crime（具名书签+超长章题）、Condensed Matter（泛名
  书签）、QFT（多级编号+章首 mini-TOC+公式）、German Ideology（千页无
  目录德文）。
- **绝对禁止**在 `D:\My_Library` 既有书籍目录里就地重跑（会覆盖用户的
  EPUB）。新书建档目录除外（该书自己的构建区）。
- 批量串行+体检汇总：`run_batch.py --engine paddleocr <pdfs...>`。

## QC 体检（qc_book.py）

```bash
.venv/Scripts/python.exe qc_book.py <work_dir> [...]
```

红：内容丢失（content_list 非噪声块未进 popo blocks）/ 目录条目未锚上
正文标题（含 `_pos_anchor` 位置锚定命中）/ 幻影合成标题（保守，合法合成
也会报，读位置自行判断）/ 章节标题无目录条目（反向校验，病例 019 的
"锚定全绿但成品缺章"盲区）。
黄：数字编号标题无目录条目（小节编号常见，看量）、重复标题、空章、
降级 metadata、无目录条目。

## exam 小题（额外一把尺子）

`exam/` 是 2026-10-29 新加的评测层：从书自带的印刷目录、页码、章标题位置出独立小题，
自动判分；Agent 改动前后各考一次，用 `compare` 看"原来答错的题现在答对了"（以及反向）。
使用说明见 `wiki/12-exam.md`。

- **额外，不替代**：AGENTS.md 强制验证链照旧全跑（单测链、真书回归、QC 见上文各节）。
- **QC 绿、exam 绿都不等于成品好**：仍须按下面的"产物亲读清单"亲自读 nav 与章首
  （病例 019：QC 25/25 全绿时成品照样稀碎）。exam 的嫌疑清单也只是线索，每条回原文读。
- exam 只读 `_regress/` 下的金标与管线产物，不写输入数据；基线报告
  `_regress/exam_baseline_*.json` 与 `exam/**` 是 Agent 迭代循环的禁区（交接书第 7.4 节），
  不得为了让分数好看而改判卷规则。
- 四种判定 `pass / fail / unknown / error`；`unknown` 绝不算 pass，不为数字好看放宽口径。
- 当前基线见 `wiki/12-exam.md` 第 9 节（**NOT GOLD**，2026-10-18 管线产物）。

## BCA 工具测试（`bca/**`）

```bash
.venv/Scripts/python.exe -m unittest discover -s tests -p "test_bca_*.py"
```

- 当前正式工具面 **30 个**（`python -m bca list`）；契约门禁在 `tests/test_bca_contract.py`
  （工具名集合/旧名清零/参数分派/未知参数拒绝/CLI UTF-8）。旧“22 个／323 tests”是历史口径，
  本轮新增能力不得靠改名冒充工具减少，也不得用局部套件数冒充全量测试通过。
- 工具面预算 **≈20 是参考线不是硬指标**（用户 2026-10-31：“质量是最不能牺牲的东西”）；准入规则见
  `docs/BCA-工具台-v0.md` §11。
- 巡检类只读工具合并为 `readability_scan(checks=[running_head/chapter_boundary/note_block/quote/readability_sample])`；
  页图读取 `render_page`（page/stitch/contact + bbox 归一化 + binarize）。

### 三域与结构覆盖质量门及页图证据（2026-11-05）

- `verify` 除 exam.compare 外执行 footnote/contd/pseudo_text 三域质量门：`pass`、
  `fail`（确定的数据/依赖错误）、`pending_evidence`（尚不能证明合法或已修）。
  `accepted` 仍须同时满足原 exam 裁决与 `quality_gate.status=pass`；`issues` 里的 info
  不是未决，统计只看 `unresolved`。门禁不是“候选清零”，未知形态必须明确待证。
- `domain_evidence` 是 `bca/evidence.py` 的共享契约（不是新工具）：只收 run_dir 内真实文件、
  小写 sha256、合法页码，以及块/注文/动作对齐。未绑与 pseudo 限本页；共享注须逐 claimant 举证，编号 mismatch 不得豁免，缺失编号状态不放行；其页图限对应
  marker/注文页；contd 限相邻页。页号是提交方对 artifact 的关联声明，哈希不证明内容已核看。
- low 新绑定必须有 marker 页 page_image；medium/high 的确定性编号/章末注可不用 artifact，
  一旦声明 page_image 就必须同法校验。既有 low 或损坏 artifact 在审计中 pending，
  不自动解绑，也不因旧文件绕过写入口而假绿。
- `contd blocked` 或待合并 paragraph 必须实际修复后重扫；merge/clear 只能作为处置依据，
  不能把未发生的动作写成 accepted exception。页图确认保留合法分段可用 keep。
- 页级“有注文、无本页 marker”按引用关系分流：已引用跨页/章末注仅 info；未引用注文
  逐条要求 continuation（注文页/前一页）或 no_marker_in_source（注文页），否则实际恢复
  marker 后重扫。不能用全局覆盖率、单张图或“可能是续注”清掉整页所有未引用注文。
- 默认快照包含可选 `footnote_bindings.json`。`missing_files` 记录拍摄时不存在的文件，
  回滚删除后建文件；已有文件恢复并保留 pre-rollback。旧快照无该字段不推断文件不存在。
- 证据与实测进度见 `_regress/agent-runs/bca-quality-gates-001/`。三域闭环仍未完成；
  本轮测试与真书数字不能替代后续 Stage 2 回归、全文亲读及两本后续新书的收敛证据。

## 产物亲读清单（QC 绿之后必做）

1. 解包 EPUB 读 `EPUB/nav.xhtml`：层级嵌套是否与书的目录一致；垃圾条目
   （填空行/表格单元/幻觉词/索引字母/fnref_*）清零。
2. 抽查章首：章标题是否在章首句**之前**（"电影开场十分钟才标开头"即
   病例 023 的运行头顶替）；章首段落是否完整进章。
3. 抽查双目录：同章是否出现编号版+无编号版两条。
4. 抽查分区：Part/Chapter 嵌套是否符合书的真实结构。
5. 翻译书另查：章题译文是否与内容对位（译文错位病例 020）。
6. 特殊排版（第 5 场起）：章首提要框等 `style` 标注是否三格式一致还原——EPUB 解包看
   `div.epigraph`（居中/斜体/边框 CSS）、PDF 看章首居中方框、md 看 `>` 引用块；并确认文字逐字未改。

## 规则层轮测试（第 6 场，2026-10-31）

新增/相关测试（AGENTS 强制链之外）：

- tests/test_convert_rules.py（13）：_unescape_md 正反例 + header 几何分类（运行头/正文位/首现去重/篇形状）。
- tests/test_stage2_rules_p2b_p1b.py（8）：P2-B 页簇去重（跨章重名/同簇重复/目录页/无页码锚点）、P1-B' 篇题救援、正文位 header 闸门豁免。
- tests/test_stage2_rules_notes_boundary.py（22）：R3 章末注识别（数值/①/全角括号/跳号/乱序/长注/目录页/尾部守卫）、R4 前后页边界（收窄/对齐/证据不足）、目录页 title 降格。
- tests/test_stage3_rules_pages.py（4）：R5 前后页 popo 类型对齐（同页匹配/范围外/无 popo/后页）。

实跑：AGENTS 链 11 文件 + 上述 4 文件全部 exit 0；test_structure_rescue 65 过/0 挂。
真书：baci IMPROVED（0 变坏）、born/defend NO_CHANGE；三格式 footnote：defend 213/213、baci 153/153、born 1/1 全找到。


## 当前增量验证口径（2026-11-05 晚）

- `qc_book` 与 verify 的 `_structure_role_issues` 共用独立页界角色检查，新增
  `matter_role_issues`。合法前页不误报；正文起点不明、范围非法／重叠及可证明的
  前页越界 fail closed。**无 outline 书的 front 吞正文判据仍有盲区**，不是全量结构
  语义证明。`tests/test_stage2_toc.py` 当前 74 例，新增 QC 正反例。
- 后页标签须匹配完整标题或冒号／长破折号副标题前缀，且该页只有一个标题、
  全书命中唯一、原始区间合法；普通连字符编号后缀与任意子串不得移动页界。
  全部候选先由原输入计算，再统一校验提交，不能因逐项处理顺序造成区间交叉。
  `tests/test_stage2_rules_notes_boundary.py` 当前 33 例；defend 受控证据在
  `_regress/agent-runs/bca-quality-gates-001/defend-boundary-controlled-v3/`。
  同一出错 EPUB 的 `real_loss=4` 是两条截断被补回、两条假标题被替换，不能清零；
  fix1 已 Approved，但其它书的 guard 快照不等于每本重新渲染验收。
- VLM 图片证据包括原块索引／原始 bbox／crop bbox／模型／文件 hash。`pending_review`
  是未核实提示（info），不是人工确认；`pending_evidence` 阻断。metadata 图片数、
  content_list 图片路径与证据集合必须对账；有图无证据、证据不全、错图复核都拒绝。
  `pending_review` 全部通过也只表示没有已知错配，不表示逐图看过。首跑无 bbox
  不做几何裁决，`--no-images` 的未尝试提取不在该门的覆盖范围。
- `render_outputs` 的 `export_lang` 三格式共用，默认 `orig` 不变；需要沿用管线
  译文交付时显式传 `auto`。`both` 的全部 EPUB 生成成功后才替换旧产物，
  `produced.epub` 与 `epub_paths` 列出全部文件。中译 EPUB 与英文 EPUB 不得直接
  做内容守恒对照；born 旧的 1612 差异即这种无效对照，不是正文修复量。
- body 范围与来源解耦后的根 AGENTS 十一项实际重跑均 EXIT=0（65／74／48／12／7／11／65／6／31／17／8），
  日志 `_regress/agent-runs/bca-quality-gates-001/contd-body-range/mandatory-final/`。
  另跑 321 项边界／影印／诊断／渲染／导出／契约测试；这些集合有重叠，不能相加
  冒充全仓测试数。五本独立副本实际 Stage 2/3 的 verify 仍有待证，不能写全绿。
- 秦汉本次 373 binding／414 refs／402 anchors 无悬空，三格式 689 注文齐全；
  仍有 327 未绑、48 页待证与 12 共享注。近似三格式检查标出的两个正文块已逐处
  亲读确认实际存在；标题和 TeX 表格差异另列开放项，不把局部亲读写成全格式一致。
- 图版续接不是一律断段：只有真实资产、明确 contd、源句未结束且目标确为续文才可内联，
  题注在段后输出。核心增量经 `contd-inline-image-review.md` 独立 Approved，相关 200 项通过；
  该报告的 R4 因 source_id 回退污染已勘误，不能当无资产证据。body 切片、孤儿题注和
  单位边界仍开放，不等于连续性类问题收敛。
- 无资产巡检已补齐直接 asset 与 `source_id→content_list` 回退，缺图不再冒充 inline_image。
  六组相关测试 58／70／67／108／34／48 全过，十一项强制链 EXIT=0；baci/defend/born 原候选
  不变。派生 baci 367→368→369 显式禁两路取图后，scan 新增 blocked、真实 EPUB 断段、
  chapter_004 正文 27874 字逐字相同。旧探针四参 fail-open 已修成真实工具调用，10/10 场景
  通过（`contd-asset-boundary/fix1-probe-asset-truth.log`）。
- Popo 的虚假 `_contd_post_pass` 已移除并经 fix1 scoped Approved，第四项改为第一遍
  节点身份，不再虚构二次归并；stage3 旧引擎函数保留。公共反例与真实 EPUB 均恢复
  blocked/real_break_suspect，defend/izuno/qinhan 的 11 个变化有成品 HTML 证据，baci/born
  不变。真书页码断段与合成跨页 rule_join 已拆开，旧模型在真实页码下假合并有独立 RED。
  相关六组 62／72／67／108／34／48 全过，十一项强制链 EXIT=0；全 BCA 1010 项只有基线
  已确认的 1 个失败和 3 个错误。证据 `contd-post-pass/task-9-fix1-review.md`。
  新暴露的 blocked 仍需逐条处置，body 页界与旧引擎覆盖另列 Task 8，不能写成类问题收敛。
- body 范围对齐经 fix1 scoped Approved：`_contd_body_scope` 共享 `_body_range`，Stage 1 最大
  `page_idx+1` 决定总页数；缺 Stage 1、非法 page_idx、非 Popo 引擎（含缺 engine）不猜范围。
  目标在外仍可识别但无 body owner；源在外不虚构 contd 语义，paragraph 的范围外 review 仍需处置。
  真实 EPUB 已对照范围内合法拼接与范围外不进入正文。引擎只含 popo/hybrid/vlm-hybrid，
  不擅自加入裸 `vlm`。证据 `contd-body-range/task-8-fix1-review.md`，相关 85／72／67／110／34／48
  全过；全 BCA 1035 项仍只有基线 1 个失败和 3 个错误。
- `_plate_gate` 现按真实 Stage 1 目录名识别 VLM，不再用 `discover_stage1()["engine"]` 这一
  可能是 Stage2 别名的字段。hybrid＋`vlm/` 被漏检的路径已修复，其他目录不虚构证据域。
  评审扫描 13 个 vlm-hybrid 产物有 10 个 plate_metadata_stale；主 Agent 抽核 followup-k31 与
  release-050-vision 两本，各有 85 个图片引用而无 plate_evidence。旧别名会跳过，新目录会触发，
  证据 `contd-body-range/plate-source-hybrid-evidence.json`。这是此前漏检，不是旧产物通过；
  需要补证或另评重跑，不能把新门当作背书。
- 验收证据必须随本次 `verify(domain_evidence=...)` 显式提供；不能靠同目录旧报告自动继承。
  baci 现存 13 项 contd 候选有 keep 证据，但巡检仍有 6 条 unsupported；“门未决 0”不等于
  “巡检零候选”。born 的 `contd-disposition.json` 内嵌验收与处置前旧报告冲突；旧报告已
  原样改名 `verify-pre-disposition.json`，只是历史记录，不得混用（见同名 renamed 清单）。
- baci 本轮用现有 `footnote_high_confidence_bind` 实际写入 121 条唯一 high，正文比对
  `real_loss=0`（221542→221542），三格式 152 条注文齐全、EPUB/MD 链接无悬空。
  带上述 contd 证据复验后仍剩 19 个非 high 注号和 19 个未引用注文页，总门 pending。
  审计的 20 个无本页 marker 注文页含跨页已引用注文，不能当 20 个待证；p50/51 已亲读，
  正文块 241 起始页为 50，实际注号及 244/245 注文在 51。
  证据 `evidence/footnote-high-verified.json` 与 `evidence/footnote-cross-page-source-review.json`。
- 章末分类现已收紧：`_finalize_section` 只在注节后的第一个真实标题达到渲染层章级时标
  `chapter_end`；目录词形与编词形直接复用 stage3 helper，不比较印刷页与物理页。无证据、
  只到小节或依赖不可用时记 `scope=unresolved`，其自身不产候选，但仍参与最近注节竞争。
  默认 candidates 的更远目标至多 medium，mode=endnote 可不给；竞争使用完整 pool。
  首轮 4 个 Important 修复后经 `footnote-section-boundary/task-6-fix1-review.md` 全部核销，
  脚注 102／agent 21／contract 34／stage3_bind 49 通过，十一项强制链复跑 EXIT=0。
  baci 空 binding 副本预演 119、defend 114，原 121 binding 与产物不变；那两条已证正确映射
  未来从零重建时仍需人工复核，属于 fail-closed 的预期代价。其余 16 个新增 unresolved
  未逐页核图；畸形 toc、渲染依赖不可用的诊断与 back 标题边界仍是 Minor，不称类问题收敛。
- 上述 baci 的 QC 仍报一条目录标题未锚与两条空章黄牌；本轮快照只改 binding，不把它写成
  绑定引入，也不忽略或顺手修改标题规则。单书 high 样例已修不是整书验收或脚注类问题收敛。


## VLM 无来源块区域的验证（2026-11-05）

- 对 `image_without_source_block + source_blocks=[] + img_path=None + sha256=None` 的窄记录，不能强行绑正文块，也不能把一页所有区域用同一条证据放行。`non_content_region` 证据须为 `kind=pseudo_text`、不带块 id、含对应 page 和与记录数值相同的合法千分位 bbox、run_dir 内真实 crop 及 sha256、`note` 含 `pairing_reviewed`。
- 接受结果是 `plate_non_content_region` 的 accepted exception，代表多余区域已处置，不代表它是合法图版，不改 metadata 或待审记录。同页不同 bbox 需要各自证据；超大整数、NaN/Inf、反向／零面积／越界框保持 pending，不能抛内部异常或拿证据豁免。`pending_review` 的真实图版仍只发 info，不能改原状态证明 keep 被消费。
- 真实探针见 `_regress/agent-runs/bca-quality-gates-001/plate-non-content-region/`。秦汉 p98 的右侧空白书页与伊豆 p2 的装饰花纹各有独立接受例外，左侧《孟子注疏》和川端康成照片仍是真实图版。`keep-probe.json` 只用明确标注的暂存副本进入 keep 分支，并保留 keep_only、region_only、错误块 id 的对照；原样本全部文件 before/after hash 相同。
- Task 1 fix1 scoped Approved；Task 2 真实证据已独立 Approved（`plate-non-content-region/task-2-review.md`）。接受例外不写回 metadata，旧计数器不是验收信号，重新 verify 须显式重放证据。真实两页各只有一个区域，同页双区域隔离由单测覆盖。
- 重放命令：`.venv/Scripts/python.exe _regress/agent-runs/bca-quality-gates-001/plate-non-content-region/verify_regions.py --out-dir _regress/agent-runs/bca-quality-gates-001/plate-non-content-region/replay`（已有输出拒绝覆盖，重换一个新任务内目录即可）。本轮已完整重放，主 gate 与原结果完全相同，keep 除路径外语义一致。
- 根强制链十一项退出码 0（65／74／48／12／7／11／65／6／31／17／8）；全 BCA 1062 项只有基线 1 failure＋3 errors，未新增失败，不称全仓全绿。本增量不改结构或导出，不把它写成整本 EPUB／contd／脚注验收或 OCR 类闭环。


## 跨页 marker 与图表脚注的验证（2026-11-05）

- 不能只按块起始页判定 marker 与注文同页。跨页块中的实际位置必须由页图确认；候选补充仅是 medium，不能由 Loop 自动改绑。`image_caption`/`table_caption` 的 binding 必须同时通过候选、写入口和 EPUB/MD 渲染检查，不能只看 source 中有文字。
- `chart` 恢复要同时核对真实 img_path、原始 chart_caption 与 caption→image 关系。短圈码 footer 只在同页同号或限定的页底长块跨度下恢复为 page_footnote；其它 footer 不动，不能用短文本猜成注文。
- baci 实测：保留既有121条并新增31条 medium，合计152；`note_multi_source=0`、链接 pass、note_content_lost=0、`real_loss=[]`、渲染前后 verify 均 pass。13条旧 contd＋新拆分块＋6个其他页复核共20条 keep 证据实放。p90/91 按原物理段拆分且 contd 保留，两个①分别指向不同注文；p262 的唯一 unreferenced 为②注后的续文，不强绑。
- 强制链十一项均退出码0；全 BCA 1066 项只有基线1 failure＋3 errors。相关 convert 38／footnote 106／agent 21／contract 34／stage3_bind 50／merge 48／export 65／render consistency 18／mutate 89 全过。异型书只读复算不改既有 binding。
- 证据目录 `_regress/agent-runs/bca-quality-gates-001/footnote-nonhigh-evidence/`。实际 EPUB 的图题、分部标题、小标题和跨页段均已亲读；QC 仍有既有1条未锚标题与2空章，不能写全绿。当前为局部通用能力与样例验证，已获 scoped **Approved**（`final-fix-review.md`），不是脚两类收敛。


## 终审退回后的三项补验（2026-11-05）

- `chart` 不只看 HTML：真实 `generate_epub` 的 zip 必须含引用资产。`_collect_images` 已纳入 chart；baci v2 的37个 `<img src>` 均有包内文件、missing=0，加载62份源图片（加载数不等于去重后的引用数）。
- 长 footer 不再只凭长度晋升正文：出版/版权/ISBN/定价/资料来源等排除；完整句及跨页逗号、冒号结尾的片段可保留。真实 qinhan 两条长正文仍通过；无法判定时保持跳过。
- `exam/footnote_link_audit` 与产品共用 `MARKER_CONTAINER_TYPES`，caption 未绑不能被“0 marker”掩盖。v2 产品与审计均为152/152、覆盖率1.0，noteref=152，无悬空，注文丢失0。
- 新反例先失败再修复：`final-fix-red.log`；通过：`final-fix-green.log`（convert 39、stage3_bind 52）。另补不足80字反例 `footer-threshold-red.log`，恢复原阈值后 convert 40 通过；秦汉真实长正文仍恰为原两条（`footer-long-real.json`）。
- 真实 v2 证据 `asset-check-v2.json`、`footnote-links-v2.json`、`verify-final-v2.json`。最终强制链 `mandatory-scoped-final.log` 全通过；全 BCA `all-bca-scoped-final.log` 为1066项，只有基线1 failure＋3 errors。新增打包与审计用例已确认由发现器加载。首轮终审 Needs fixes 的三项问题已修复并经 scoped **Approved**（`final-fix-review.md`）；无新增 Critical/Important，新增 Minor 挂账见该报告。

## 共享注逐 claimant 门禁与秦汉错绑（2026-11-06）

- `note_multi_source` 只表示同一注文有多个 claimant，不自动等于合法共享或确定错误。审计的 `marker_slots[].note_number_status` 标出 match／unnumbered／mismatch；`verify` 必须逐 slot 收到 `footnote_shared/shared_note` 的真实页图证据，缺一个 claimant 即保持 pending。编号 mismatch 要求修数据，缺失编号状态不得放行；同块多 marker 的证据必须另带对应 `marker`，跨块单 claimant 的旧证据兼容。合法无号共享仍须逐 claimant 页图，不能复用一条注文级例外。
- 秦汉原12组均不能按同前注豁免：11组后一个 claimant 在下一物理页对应另一条注文；另一组是940②在原图为①，应改到944，941②③不动。首轮更正7处结构字符、12条改绑，总数373与361条非目标身份不变。首轮评审 **Needs fixes** 后补同块 marker 精确匹配，并处理1932⑥错绑。v2 又误将1932④⑤绑到p418，评审 C-1 退回；v3 已改为1931④⑤→1936/1937、1932④⑤→1942/1943、1932⑥→1944，获 **Approved**。v2 错误记录保留，不当作最终产物。
- 最终总377：首轮12条改绑之外，1931④⑤新绑、1932④⑤改绑，相对原始快照360条逐身份不变，共8处结构字符、17个真实 EPUB/MD 链接及紧邻 marker 短语境。`note_multi_source=0` 来自实际更正，不是共享注豁免。diagnose 147、footnote 工具108、契约34通过，十一项强制链逐项 EXIT=0，全 BCA 1082 项仍只有基线1 failure＋3 errors。
- 最终链接417无悬空，377个注文目标；raw `real_loss=8` 对应8处结构字符修正，未写成0，`content_preserved=false` 保留，无未解释损失。TeX `missing_blocks_total=17` 与默认样本10条分开记录，前后总数与样本身份一致。派生副本回滚六文件与评审前快照 hash 一致。
- 共享注切片仅为**通用门禁已实现＋秦汉样例修正**：当时秦汉有323未绑、45页级待证、40 contd、1 pseudo 未决，共409，QC 2未锚+1空章。块起始页不等于实际 marker 页；单 claimant 的已绑语义错配仍可能逃过门禁，本轮个案不证明全部已绑正确。缺合法共享真书正例及后续≥2本无需手工兜底证据，不称脚两类闭环候选或收敛。证据 `_regress/agent-runs/bca-quality-gates-001/qinhan-footnote-followup/`；终审 `independent-review-v3.md` Approved，C-1 关闭，无新 Critical/Important。最新门禁计数见下节。

## 连续图、段内图注与段末标记归一化（2026-11-06，病例146）

- 秦汉62已按页图改指66，65已改为左图 `image_caption(image=63)`；487的“违（周）＋礼其来已久”是已证实的窄续词，不推广为任意括号。连续 image 可以续接，table／正向层级 title／无资产不内联；`contd_chain` 与 `paragraph_continuation` 都以真实 owner 和 transition 判定，源→目标确有 inline 时不重复报 unsupported。
- 内联 caption 必须是图后的 `<span class="caption">`，不能 pending 到整段之后；非内联 `<p class="caption">` 不变。`_walk` 只提升 p 的直接 img／该 span，MD 保留斜体图注，TeX 普通同文图注保留图内 `\caption*`；带 noteref 的 caption 保留独立事件和链接，`\footnote` 不进移动参数，`_referenced_fids` 也扫描 caption，避免章末重复。无 caption 保留 alt，普通独立图旧去重不变。
- `unsupported` 先剥上标／裸圈码判句末，再把 `_contd_seg` 的渲染同形文本交给 `_should_merge`；raw `$^{①}$`、`<sup>①</sup>`、裸①、无标记的同一句不能得出相反结论。p80 320→321按页图报 medium／非 blocked，不能自动清除。新增候选是检测修复揭示的待分诊项，不等于已修内容，也不等于误报清零。
- 首轮独立评审两个 Important 均经 RED→GREEN 和 `independent-review-fix1.md` scoped **Approved** 关闭，无新 Critical/Important。实测三格式图→注→续文，连续两图完整，TeX 无重复图题，caption noteref 不丢。旧 `content-final.json` 的 real_loss=1 保留；当前 `content-continuity-final.json` 实算 real_loss=0/content_preserved=true，未人为清零。
- 十一项强制链全部 EXIT=0（65／74／51／12／7／11／69／6／31／17／8）；scan88／scan_extra72／scan_tools67／diagnose147／contract34／stage3_bind52通过；全 BCA 1085 项只有既有1 failure＋3 errors（audit offset／normalize／cover tex目录／hanyu p70），不是全绿。跨书只读真实 build_units＋双发射器：秦汉54、baci36、born2源图引用在MD/TeX无缺失，defend没有图片正例。派生回滚六文件hash一致，后续复用记录明确 `rollback_reused=true`。
- 病例146当时454未决=footnote368＋contd85（unsupported62／blocked9／paragraph14）＋pseudo1；`issues=456` 含2 info，不能用总issues当未决。EPUB valid、417脚注链接、377 bindings、`note_content_lost=0` 不等于整书语义正确；QC仍有2未锚+1空章，近似格式检查EPUB2／MD3／TeX17缺失报告（TeX样本10条）。状态仅是**通用窄能力已实现＋秦汉目标样例已修复**，未达连续性类本轮闭环候选或收敛。
- **接续挂账**：数字上标末段203/491/535/1292/1309/1596当时漏报，已由病例147续接处理，最新状态见下节；不得把圈码修复当所有编号覆盖。另两条“张家山汉简”“人殉之最”在 Stage1 `image_footnote` 中存在而 Popo 映射缺失，不是源头 OCR 未识别；已由病例148完成通用映射、受控恢复与跨书样例验证，详见下节，其余嵌套注文仍不得自动改称 caption。证据 `_regress/agent-runs/bca-quality-gates-001/contd-followup/`，含 `verification-summary.json`、`product-read.md`、`caption-source-gap.json`、RED/GREEN 与两轮评审。

## 数字上标段末与真实段界（2026-11-06，病例147）

- `_NUMERIC_SUP_END` 仅匹配“句末标点＋1–2位数字的 LaTeX／HTML 上标”，与 `_should_merge`／`_rule_merge_ok` 共用，不把 `_FOOTNOTE_END` 扩为任意数字。普通年份、裸数字、公式与合法英文小写续行不命中；`_should_merge` 的输入继续是 `_contd_seg`，巡检和实际渲染不会各自一套。
- `sentence_finished` 改读原始 content 是为了 HTML sup 句末形态一致，不是六条 raw LaTeX 样本被检出的原因；不能把这句文档写成数字守卫无关紧要。`unsupported` 仍是 medium 候选，必须看页图，不是自动删除 contd 的许可证。
- 六条错误声明 `203→204`、`491→492`、`535→536`、`1292→1293`、`1309→1310`、`1596→1597` 经六张原页确认目标另起缩进段，已由 `popo_update` 只清 `contd`，其它字段、文字和377 bindings不变。真实 EPUB／MD／TeX 中六对源／目标均已分离；内容比较 real_loss=0，417链接无悬空，note_content_lost=0。
- 另外1119→1122（p234→235）、1751→1755（p382→383）是 `_NUMERIC_SUP_END` 拦住的自动跨页合并，source的 `contd` 本已是 -1；两处目标也均另起缩进段，没有修改字段。总计 **8处段界变化＝6条字段清除＋2处守卫拦截**，见 `guard-cases.json`、`export-boundaries.json` 和 `para-diff-exact.log`，不能只写六处。
- 默认门禁的正确基线为460（unsupported68）：新 run_dir 初缺17个旧证据文件时的477含路径问题，不能当内容回退；26个PNG已按原路径重放并逐hash。六条经原页处置后454（unsupported62／blocked9／paragraph14）。`independent-review.md` **Approved（限窄守卫＋六条处置）**，无 Critical／新 Important。
- 强制链十一项全 EXIT=0（merge53／scan89／export69等），全 BCA 1086 项仍只有基线1 failure＋3 errors。跨书扫描计数未变，真实 build_units＋双发射器图片引用无缺失；未做异型书整本重渲，不能当后续新书收敛证据。派生副本回滚六文件hash一致，真实暂存书未回滚。
- **后续进展与仍开放**：病例207已用第三书真实块296/297补上英文句点与 MathML `alttext` 上标，实际EPUB／MD／TeX均分离，格式检查对 `<sup>` 与渲染后的裸注号采用按当前块、未命中才归一的窄口径；29文件1096项及三书缓存链已复验。三位上标、裸数字、noteref包裹的数字上标仍未覆盖，未有新证据前不放宽。QC仍有2未锚＋1空章，近似格式检查仍不一致，454未决不称清零。病例147仅为**通用窄能力＋秦汉目标样例**，未达连续性类本轮闭环候选或收敛；病例207同样不关闭整类。历史证据 `_regress/agent-runs/bca-quality-gates-001/contd-digit-sup/`，本轮证据 `_regress/agent-runs/kimi-generalization-loop-20261112-001/{case207-controlled-r1,validation-case207,case207-pipeline-product-results.json}`。


## 嵌套图表注文的映射、恢复与渲染（2026-11-06，病例148）

- Stage 1 的 `image_footnote`／`table_footnote` 按原数组索引映射为 `<原source_id>.fn<索引>`，保留原角色，不能一律改称 caption。父块只由原始 source_id＋同类型（image→image、table→table）确定；非法后缀、缺父块、错类型不链接。模型普通配对与 `large_block_linking` 都不能覆盖已知归属。
- `popo_insert` 的嵌套恢复必须满足：content 在原字段中逐字唯一匹配，source.type/source_label 保留父类型，原始父块唯一存在，显式 image 等于该父块；内部生成 `.fn`，同父多条按输入数组保序。伪后缀、空字段、歧义、错父块均整批零写入。链接只遍历本批新注文，插入无关文本也不得重绑旧注文。
- 有嵌套注文的图片不能再把注文 pending 到内联段落结束；产物应为图→注文→后续正文，caption／无注文内联图保持旧行为。EPUB 验收要检查注文的**紧邻前驱**，不能只检查同一章前面存在同一张图。
- 真书恢复秦汉4段（99、726、1006.fn0/fn1）与 baci 1段表注（578.fn0），原块除新增外逐字段不变，377／152 bindings不变。秦汉净增33字、real_loss=0，两处boundary为纠正内联图注位置所需；baci 同代码A/B只新增71字、零旧段缺失。三格式与nav已亲读，链接pass，派生六文件回滚通过。
- 首轮独立评审两处 Important（全表重链、large_block覆盖）已补 RED→GREEN，复审 scoped Approved。转换44、变更93、merge55通过，十一项强制链及八项相关测试全0；全 BCA 1090 项仍只有既有1 failure＋3 errors。
- 秦汉454未决不变；baci 重放29张bindings原图后与同代码未加表注基线均为21个连续性未决，旧183和缺图52不作有效基线。QC两书仍有既有红灯，`verify.accepted=false`、近似格式不一致。秦汉21个非空字段／22段注文中首轮只恢复4段，其余18段已由病例149完成全量复核与恢复；pending死路径、MD/TeX专用样式、bbox语义差异及其它书整本重渲仍挂账。本增量仅为**通用窄能力＋跨书目标样例**，不是脚两类闭环候选或收敛。
- 证据 `_regress/agent-runs/bca-quality-gates-001/image-footnote-map/`：`verification-summary.json`、`product-read.md`、`independent-review.md`、`independent-review-fix1.md`、`review-guards-{red,green}.log`。

## 嵌套注文、共享注证据与注文漏号（2026-11-06，病例149）

- **嵌套审计不是数量配对**：`footnote_audit` 以 Stage 1 原数组索引、精确 `image_footnote/table_footnote` 类型、真实同类型父块与 `image` 引用对账。`nested_unmapped_total` 是 cap 前全量；空项不压缩索引，非 list／非字符串给 `invalid_value`，缺 Stage 1 不得假报零漏映射。`missing_binding` 在唯一父块时可走 `nested_note_restore`，`wrong_parent` 可 `nested_note_relink`；`wrong_type`、歧义、缺父与非法值均 `nested_note_source_review`，不自动重定型或接受例外。
- **38段恢复**：秦汉18、baci20经逐页复核后复用 `popo_insert`，没有旁路改JSON。原块与非目标bindings不变，三格式与nav亲读、链接、内容对比、派生回滚通过。baci:1812 的表注实际在p244，仅新注文页码覆盖。秦汉净增164字；baci两个有效内容基线均净增1363字。baci 41→21只移除目标20条nested_note_unmapped；秦汉454个其它未决身份相同，旧基线无嵌套审计，不能冒充恢复前A/B。首轮报告跨书串号已修复并保留 RED/GREEN；Task 1/2 scoped Approved。证据 `_regress/agent-runs/bca-footnote-next-001/nested-restore/`。
- **共享注仍为证据不足**：60项门禁／契约测试通过，但合成fixture不等于真书正例。16个真实工作区中的138组多源候选只落在秦汉3个历史副本，70组目标为text；qinhan note223和minfa p181已证伪。`shared-positive/not-found.json` 保留受检范围、反例和“未找到至少两本合法样例”的边界；不得为了凑跨书指标降低逐 claimant 门禁。
- **双缓存的来源必须一致**：`stage1_engine.json` 是 pipeline 记录的本次源引擎，BCA 现在优先该合法目录，再回退 structure.engine 和旧目录。返回 `engine` 仍是 Stage 2 别名，不能据它猜 `source_id` 属于哪套缓存，真实源以 `dir/content_list_path` 为准。minfa 旧实现会错取 MinerU，正确源是 PaddleOCR；新增契约先RED后83项GREEN，相关生产与真书由 Task 4 独立 Approved。改 run_dir 时旧 bindings 的页图也必须按原路径＋hash重放，否则新增的是证据路径错误，不是内容退化。
- **注文块首漏号不是合法无号**：秦汉p15/p45、minfa p448/p498 的原页都有注文①，Stage 1／Popo却缺失。四个块各只补一个①，正文不改，再建 low binding；不得升级为high/medium、绑text、伪造共享注或续注豁免。默认verify秦汉454→452、minfa 1105→1103，只移除目标2条unbound且added=0。三格式实际阅读：EPUB恢复原①及链接；MD/TeX按既有 `[^id]`／`\footnote{}` 自动编号，不重复显示源①，全文和链接有效。
- **内容差异须解释**：每书比较器 real_loss=2 是未绑注占位符※→真实①，旧注全文保留、正文字符数不变；不把它写成比较器零损失。minfa 34处标点归一化尚无同代码A/B，不归入四条收益。两书非目标块和bindings不变，派生回滚成立；minfa原无bindings时回滚删除新文件。`qc_exit=0`仍可有黄灯，秦汉QC红灯、两书format既有差异和verify.accepted=false均保留。
- **验证与分级**：十一项强制链全部通过，相关563项通过；全 BCA 1142项仍只有既有1 failure＋3 errors。证据 `_regress/agent-runs/bca-footnote-next-001/marker-recovery/`。这些是通用窄能力和真实跨书样例，不是脚註类本轮闭环候选或收敛；共享注、source_review出口、其它未绑、影印OCR和完整连续性仍开放。


## 印刷顺序、误标续行与重建探针（2026-11-06，病例150）

- **可拼通不等于应合并。** baci 639 与 643 在语言上可接成一句，但 p127/p128 在两者之间排有图片和 642 的独立案例；原 EPUB 的 `639→图→642→643` 与印刷顺序一致。设 `639.contd=643` 会把案例卷入主句，把后缀搬到案例前又会改变原书顺序，两者都不能作为“连续性修复”。
- **只修已证明的类型缺陷。** 643 的 Stage 1 `text_level=2` 导致 Popo `title/title_level=2`，重建 dry-run 会错误提升为二级标题；现仅改为 `type=text`、`title_level=null`。`title_level` 键保留且值为 null，不是字段删除。content、contd、其它块、tree 和152条 bindings 均不变；本例不需要也未实现 `targeted_tree_reconcile`。
- **整树重建不是局部修复工具。** `structure_set` 不允许写 `tree`；`structure_rebuild` 的整树差异远超目标，只保留 dry-run 反例，未 apply。修复后窄探针只证明该句不再升格，不证明整树已安全或陈旧差异已解决。
- **验证口径**：EPUB XHTML、MD/TeX 可见内容及 nav 未变，字符数 223221→223221，real_loss=0，链接通过；派生副本回滚恢复原类型，正式暂存书保留修复。默认连续性未决 **21→21**，removed=added=0，不得写成连续性收益。baci QC 是既有红灯，`verify.accepted=false`、`format_consistent=false`。
- 独立 reviewer `agent-44` 对 type-only 修复给出 scoped Approved，非阻塞呈现项已补齐；证据 `_regress/agent-runs/bca-footnote-next-001/contd-review/`。恢复后复读回归：十一项强制链和九个相关模块 exit 0，全 BCA 1142 项仍只有既有1 failure＋3 errors。共享注 Task 3 仍 `not_found`：134个实际多源slot组均来自秦汉历史副本，19份扩展bindings也只有秦汉存在多源组，当前原样保留共享组为0；只核过登记的证伪页，未逐组亲读134组。本例不是连续性类本轮闭环候选或收敛。


## contd 越过独立正文的写守卫与跨书验证（2026-11-07，病例151）

- **判据**：`popo.inference.independent_text_between` 只检查正向区间的非空 `text/list_item`；中间块若已是 contd 目标则视为链成员，不算独立阻断。直接续写、只隔脚注及特殊链有负例；title/image/table 与自指／环不在本切片扩权，仍靠 `contd_chain` 和页图。
- **写前失败**：BCA update 在全部 edits 后的 prospective 块表、insert 在构表后按 new_id 校验，均在 dry-run 返回、快照与写盘之前失败。Stage 2 只让既有及**已实际采纳** pair 的目标提供豁免，按不动点接受并重试暂缓项；被拒或非法 pair 不得合法化其他声明。独立初审 I-1 以 X/D/A/B/C 复现后修复，fix1 scoped Approved。
- **真书只清五个源 contd**：秦汉103/1124、defend 111/178/185。默认门禁秦汉452→448、defend434→429，removed逐项、added=0；不改文字、目标contd、结构树或bindings。基线必须用当轮 `selection/verify-*.json`，不能沿用旧365／454报告。
- **三格式状态不可混写**：秦汉103与defend178/185均与中间独立段分离；defend111的EPUB改前已分离，MD/TeX才改善；秦汉1124只清声明，1130仍被1129冒号自动合并，记 `residual_rule_merge_open`。证据只声称“与中间owner分离”，后续其他contd不归本切片。
- **安全证据**：real_loss=0、字符数不变、nav/EPUB validate/链接pass、派生回滚通过。秦汉379 bindings与419链接不变；defend原无bindings，md_duplicate_defs=1改前既有且不变。QC秦汉exit1、defend exit0；format_consistent=false、verify.accepted=false。`rollback_reused=true`仅指只读复验复用本轮派生回滚证据。
- **测试**：初审及I-1均保留RED/GREEN；相关五套件480项OK，十一项强制链与九模块 exit0，全 BCA 1145项仍只有既有1 failure＋3 errors。证据 `_regress/agent-runs/bca-footnote-next-001/contd-cross-book/`。当前为通用窄能力＋跨书样例，不是连续性类本轮闭环候选或收敛；冒号引文、Stage2越界pair／静默丢对及后续新书验证开放。


## 冒号缩进引文与章题坐标验证（2026-11-07，病例152）

- **正反例**：秦汉1129→1130、defend 116→117必须在EPUB/MD/TeX分离；baci 45→46小缩进仍同段，born中文版段落数与文本多重集不变。前页未闭合引号与binding脚注路径分别测试，0..1／0..1000、缺bbox、其他标点均覆盖。
- **非正级标题反例**：`title(level≤0)` 按正文渲染时必须取自己的bbox。004误切517→518，005恢复原段；独立fix1直接比较004/005 EPUB，确认四书仅该处差异，无文字增删。最终秦汉19处实际拆分，不沿用004的20处。
- **触发点账目**：`trigger-points.json` 记录候选、before_joined、after_separate与changed；秦汉20候选中19实际拆分，defend 10候选中1实际拆分。2010→2011、817→818是显式contd，继续合并，不算自动规则收益。`title_517_518=preserved_not_split` 单列。
- **安全结果**：四书real_loss=0、verify未决与added/removed不变、nav/链接通过、派生回滚成立。baci只差OPF/NCX，born差CSS/OPF/NCX，XHTML逐字节相同。QC与format既有状态不被掩盖。
- **验证与边界**：相关610项OK，十一项强制链及十模块 exit0，全 BCA 1147项仍只有既有1 failure＋3 errors。独立初审 Approved＋fix1 Approved。证据 `_regress/agent-runs/bca-footnote-next-001/contd-colon-indent-005/`。旧引擎正文、其余18处页核及后续新书仍开放；当前只是通用窄能力＋正负例，不是连续性类本轮闭环候选或收敛。


## Stage 2 非法 pair 的验证（2026-11-07，病例153）

- 越界目标旧结果 `[10,-1]`、负索引旧结果 `[0,-1]` 先证明会写入，修复后均拒绝且日志含具体 `src_id/tgt_id`。source 越界另有覆盖；合法回溯／自指仍为 `[-1,2,1]`。
- `ContdReadingOrderTest` 9项OK，相关493项OK；独立 scoped Approved。首次完整回归因 compare 目录不存在留下 `regression-failed-stub.log`，创建目录后重跑，强制链及十模块 exit0，全 BCA 1147项仍只有既有1 failure＋3 errors。
- 本切片不改真书，因为没有证据表明暂存书包含非法 pair；只闭合 Stage 2 回写，不覆盖上游 `extract_label1` 文本行解析、image/title 的 `except:pass` 或 deferred None 不变式。证据 `_regress/agent-runs/bca-footnote-next-001/contd-stage2-pair-001/`。不是连续性类闭环候选或收敛。


## 图版转录检测与恢复验证（2026-11-07，病例154）

- **正反例**：三要素正例、跨页污染、空页眉、缺题注、缺Popo映射、Popo与Stage 1内容不一致均有测试；聚焦5项，全部pseudo 37项OK。初版639误报原文在 `review/cross-page-bug-original.log`，修复后真实候选仅1736，不把最终1条说成天然零误报。
- **裁片与产物**：最终full-framed `[0.466,0.516,0.801,0.870]` 含装饰边框和左右留边；只有该文件被引用，文字区裁片与历史存根不重复计数。EPUB为主句前缀＋img＋caption＋续句，MD/TeX资产与题注齐全，原转录不再作正文。
- **门禁与内容账**：默认未决449→446，added=0；accepted_exceptions为空表示直接消失，不是豁免。missing_real=1对应证据化归档。real_loss=1、chars 363323→363200、content_preserved=false保留为转录换图版的解释性差异，最终派生回滚恢复原块与三格式。
- **评审与回归**：两轮独立 Approved；fix1还确认内容一致、边框恢复与直接移除账目。强制链与十模块 exit0，全 BCA 1152项仍只有既有1 failure＋3 errors。证据 `_regress/agent-runs/bca-footnote-next-001/facsimile-transcript-001/`。等高正常正文反例和跨书正例仍缺，不是影印OCR类闭环候选或收敛。


## 共享注与图版扩样的证据边界（2026-11-07，病例155挂账）

- 秦汉 p449/p450 共享注候选已证伪：当前2149②对应p449注文2153（《汉书》卷24下第1152—1153页）；当前2151的另一②实际在p450，对应2163（第1157、1155页）。历史ID、同号和跨页合块均不能代替逐 claimant 的实际页与注文归属。未创建绑定或共享豁免，证据 `shared-positive/selection/qinhan-p449-450-review.json`。
- 影印检测已对14个不同真实工作区做只读扫描并记录输入hash，未得到第二本 `facsimile_transcript` 正例，也未得到“同页书页题注＋空白占位＋等高正常正文”真书反例。扫描范围与每本来源见 `facsimile-cross-book-001/{scan.json,scan-additional.json,scan-zhongwen36.json}`。秦汉已移除的旧正例不能再计入当前命中；零命中不等于无伪文字或零误报。
- 《1844手稿》仅在 `_regress` 暂存副本上检查，426页无文字层；已读前12页与每24页抽样后不选用，不启动整本OCR，不当作全书负例。证据 `facsimile-cross-book-001/evidence/manuscript1844/review.json`。
- 本切片没有新生产规则或书籍修改，未重跑测试；必须保留证据缺口。共享注 Task 3、影印OCR类及总 Goal 均未闭合，后续不能用fixture、历史错绑或抽样零命中替代跨书真书验收。


## 跨页合块实际标号页的 low 写入口（2026-11-07，病例156）

- **实现与反例**：`_validate_binding_entry` 仅允许 low 以显式 `page=实际 marker 页`＋同页真实页图覆盖块起始页；有整数块页时 medium/high 不得覆盖，错页/hash 整批拒绝。写入后 audit 用保存的 `binding.page`，不再按块起始页误拒。3项RED→GREEN、相关344项OK；RED同时证明旧写入口拒绝和旧audit误拒，不是事后补绿。
- **真实样例**：秦汉2147①→2152、2149②→2153（p449）、2151①②→2162/2163（p450）；汉语3291①→3295（p386）、3293①→3297（p387）。秦汉2160原页④误作②，单字符恢复并改绑2165，移除/新增各1，总bindings仍383。所有目标逐页亲读，非目标块和旧bindings不变；不是共享注正例。
- **门禁与产物**：秦汉446→442，只减目标4条unbound；汉语550→547，减2条unbound与3297的page_without_markers，added=0。三格式按“标号前正文→引用→注文正文”亲读，链接/nav/派生回滚通过。旧run_dir缺图曾造成19条额外汇入，按原路径/hash重放11文件后回446，不能豁免。
- **内容账**：秦汉real_loss=1是2160②→④的已解释OCR更正，content_preserved=false不写成0。汉语旧EPUB对after及同代码baseline均有相同12条real_loss，baseline对after为0；同代码增量无损失，旧差异不归收益。可见新锚点共3个，不是6个。
- **验证与挂账**：`agent-44` scoped Approved，0 Critical/Important、6 Minor deferred；完整强制链及十模块exit0，全BCA 1155项仍只有既有1 failure＋3 errors。structure tree文本副本仍留旧②（Popo/产物为④），不整树重建；marker_page=None旧缺口、preserved/rebuild分工、hanyu noteref统计口径差及机器不识图义均登记。QC两书exit1、format_consistent=false。证据 `_regress/agent-runs/bca-footnote-next-001/actual-marker-page-001/`。**不是脚註类本轮闭环候选或收敛。**


## 非数字编号与共享候选分诊（2026-11-07，病例157）

- `_detect_text_note_runs` 仅数字／圈码递增形成注文run，alpha/symbol不晋升；`_can_join_section` 同样仅数字／圈码做连号，非数字page_footnote按 `gap==0` 保留同页分节。两条路径各有独立RED→GREEN，相关346项OK；机械书最终代码重扫不再 `TypeError`。非数字连号能力收缩与混排分节方向不对称均写入边界。
- 当前未绑＋混合绑定检索14本，14组 strict 全证伪：民法13组为列举标号（occurrence级证据），秦汉p424/425、高数p42/43为不同注文。没有合法共享注正例，未创建共享绑定或执行verify接受分支；这不能证明共享注不存在。
- 初审Changes needed指出 `_can_join_section` 同类崩溃，fix1关闭并获 **Approved（0 Critical/Important，1 Minor deferred）**；强制链及十模块exit0，全BCA **1157项**仍只有既有1 failure＋3 errors。证据 `shared-positive/{independent-review.md,independent-review-fix1.md,selection/review-summary.json}`。**只是通用扫描修复＋共享注证据缺口，不是脚註类闭环。**


## 原生手稿图版回退（2026-11-07，病例158，scoped Approved＋Minor挂账）

- `stage1_vlm._native_manuscript_box` 仅在单image块含 `manuscript/书页/書頁`、PDF文本层下半页有对应题注、题注上方无正文、唯一原生图覆盖整页时生效，且仅模型bbox为空才尝试。其他条件保持 `image_extraction_failed`；成功回退记录 `crop_source=pdf_native_manuscript`，不自动接受。
- 真实《德意志意识形态》p64从占位恢复为手稿图版，p292模型定位成功不走fallback，均无伪转录。最终p64 metadata `images=1/pending_review=1`，已亲读crop；p292已复验 `crop_source=model_bbox` 并关闭M2。原 `review=false` 不改写，输出截断重试日志保留。
- 四个新用例覆盖成功、无题注、正常正文、上半页题注拒绝，Stage 1 VLM **35项**通过；强制链及十模块exit0，全BCA **1157项**仍只有既有1 failure＋3 errors。`agent-44` scoped **Approved（0 Critical/Important，2 Minor）**：M1题注下方正文未覆盖 deferred，M2已关闭。证据 `_regress/agent-runs/bca-footnote-next-001/facsimile-cross-book-001/review/{native-facsimile-summary.json,independent-review.md}`。**不是旧 `facsimile_transcript` 正例或影印OCR类闭环**；原三要素第二正例、共享注正例和后续整本验收仍开放。


## 历史 blocked 声明的两书清理（2026-11-07，病例159）

- **只清已证伪声明**：秦汉6条、defend4条经逐块和原页证明源段完整，目标前有独立正文或标题。dry-run→显式源／产物快照→`contd:-1`→真实三格式；非目标块、结构树、bindings不变，派生副本逆序回滚hash一致。本轮无生产代码或新规则。
- **基线可复现**：秦汉新run_dir最初466，是13个旧页图文件／24条引用未重放；按路径和SHA256补齐后442。初次466 JSON已被成功基线覆盖，文档明示；`selection/baseline-evidence-replay.json`另以未变bindings＋空run_dir保存24条缺图finding，不冒充原始输出。defend无页图需重放，标记not_needed。
- **身份与产物**：秦汉442→432（6 blocked＋4 paragraph），defend429→421（4 blocked＋4 paragraph），added=0；秦汉383 bindings／421 refs／421 anchors不变。亲读30个三格式目标段和两书nav，24个实例改善段界，秦汉两个标题案例的6个实例只清元数据。real_loss=0、chars不变、链接和EPUB validate通过。
- **复核与回归**：`agent-44` scoped **Approved（0 Critical/Important，4 Minor证据呈现项）**，4项均已补证。before格式检查从派生回滚副本实际运行，前后均false；秦汉QC exit1，defend exit0；verify未接受。强制链及十模块exit0，全BCA 1157项仍只有既有1 failure＋3 errors。
- **边界**：秦汉432=317未绑＋45页级＋62 unsupported＋7 paragraph＋1 pseudo；defend仍有20 blocked／65 unsupported／116 paragraph。证据 `_regress/agent-runs/bca-footnote-next-001/contd-residual-001/`。**这是现有检测＋两书残留处置，不是连续性本轮闭环候选或收敛。**


## 裸符号脚注、共享正例与格式归一（2026-11-07，病例160）

- **正反例**：真实p20正文 `TEAM.*` 对应165星号注；p164 1187／1197共用1201版权注；p424成对强调不采纳。候选／low写入／审计三条独立RED→GREEN，格式归一另三项RED→GREEN；真实删注仍报missing，纯数学空needle与旧私有调用保持兼容。相关578项OK。
- **受控写入**：3条low bindings均附真实页图与hash，dry-run→源／产物快照→apply→三格式。未绑44→41、未决72→69，added=0；Popo与structure不变。EPUB共享 `fn_3`，MD共享 `[^3]`，TeX两个标题注在Notes全文兜底（不可点击），p20内联脚注完整。派生回滚恢复原五文件并删除新bindings。
- **门禁**：p164逐claimant `footnote_shared` 证据接受，缺1197证据或错页仍pending。合法共享正例为 **1本**，Task 3仍需第二本，不得把该正例写成跨书闭环。整书verify仍 `accepted=false`、`quality_gate=fail`、69未决且缺toc/recall金标。
- **对照**：同代码无bindings nav与当前一致；旧EPUB封面差不是本轮收益。同代码 `real_loss=1`、chars −2仅两个未绑注占位符※，保留 `content_preserved=false`，目标注文与链接完整。旧EPUB另一条real_loss在旧EPUB→baseline同样存在，不归本轮。格式指标与同代码基线一致，exam新增嫌疑0。
- **回归**：十一项强制链及十模块exit0，全BCA 1164项仍只有既有1 failure＋3 errors。证据 `_regress/agent-runs/bca-footnote-next-001/shared-positive/symbol-marker/`。**通用窄能力＋一本真实样例，不是脚註类本轮闭环候选或收敛。** 独立复核结论见该目录 `independent-review.md`。


病例160独立结论：`agent-44` scoped **Approved（0 Critical/Important，5 Minor证据呈现项已补正）**。中间格式报告已标 superseded；exam 纯文本改为 `.txt`；负控标为 `rejected_still_pending` 并链接实际报告；`evidence_run_dir=shared-positive/run/feeling_great` 与报告目录分列；同文块940/1201/1631已登记，但只绑1187/1197→1201，不主张全书唯一版权注。详见 `shared-positive/symbol-marker/{independent-review.md,final-review.json}`。


## 真实标题写守卫的回归（2026-11-07，病例161；历史阶段）

- **真实RED与零写入**：1458→1461与1911→1913在原 `popo_update` dry-run中可重新写入。加入真实标题阻断后分别报1459/1460与1912，六文件hash逐项不变、未apply。默认verify未决432→432，accepted=false；nav不变，QC exit1为既有问题。没有新产物，沿用病例159亲读。
- **时序与历史回归**：Stage 2在回写前重置level=-1。初始仅回退原始 `source_label=title` 的正 `title_level`，相关572项OK、fix1回归；M1曾扩展到有序号的 `source_label=text`，相关573项OK、fix2回归。两轮 `agent-44` scoped 均 Approved，但这是当时的有限能力，不是当前仍要求序号。
- **历史边界**：秦汉106个 `type=text,text_level≥1` 中97个命中序号正则，9个未覆盖；defend未按序号量化。旧 `source-label-boundary` 与旧边界测试均属序号阶段，已被病例162取代。M2提示改为“独立正文或真实标题块”；M3不改id列表契约，deferred。证据 `_regress/agent-runs/bca-footnote-next-001/contd-title-guard-001/`。


## 结构性 text_level 回退与装饰反例（2026-11-07，病例162）

- **RED→GREEN**：无序号 `type=text,text_level=2` 的“余论”在旧序号正则下 contd=3，现全-1；`title_level=None` 普通文本仍放行；`*`、`+` 不阻断。新增Unicode反例先证明 `①`、`１２３` 被 `isalnum()` 误阻断，修后仅 `余` 与ASCII `3` 构成阻断。相关 **575项** OK；fix4强制链及十模块exit0，全BCA 1166项仍只有既有1 failure＋3 errors。
- **真实语料**：1459/1460/1912在Stage 1都是 `type=text,text_level=2`，不是原始title。defend38个同类样本中4个为纯装饰，单列 `compare/defend-structural-noise.json`，不能被回退当标题。
- **最终判据**：`source_label in {title,text}` 且 `title_level>0` 且含字母或ASCII数字（`isalpha()` 或 `isascii() and isdigit()`）；header、无元数据文本、纯装饰、圈码与全角数字不阻断，序号不再必需，特殊链豁免不变。真实两例继续拒绝，六文件hash不变、未apply；verify未决432→432、accepted=false，无新产物。
- **复核与边界**：初审 **Changes needed（0 Critical／1 Important／2 Minor）**，I-1为旧文档仍描述序号必需，M-1为Unicode数字，M-2为测试旧名；fix1 scoped **Approved（0 Critical／Important，1 Minor证据字段已补）**，三项均ADDRESSED。结构性候选回退不是全部MinerU标题或连续性闭环。证据 `contd-title-guard-001/structural-fallback-001/`、`independent-review.md` 与 `independent-review-fix1.md`。



## 共享注逐实际 marker 页门禁（2026-11-07，病例163）

- **初审**：`agent-44` scoped **Changes needed（0 Critical／2 Important／1 Minor）**。共享slot只取块起始页，binding.page未参与；注文页还能替代marker页，与Task 3冲突。Feeling Great只覆盖同页正例，跨页缺口没有第二本真书证据。
- **RED与最小修补**：注文页误放行、跨页合块p6误拒分别先失败。`footnote_audit` 的slot新增 `block_page`／`actual_marker_page`，后者取有效binding.page、块页兜底，旧 `page=block_page` 保留；`verify` 只按actual_marker_page逐claimant匹配，注文页不替代。旧pending结构恢复后，61项契约与373项相关测试OK。
- **真书复验与边界**：p164两个量表标题星号及同一2004版权注已亲读；1187／1197→1201接受，缺claimant或错页pending，72→69、added=0、accepted=false，hash不变、未apply。只声明通用窄修复＋一本同页正例＋跨页合成反例，合法共享正例仍1／2本，不是跨书闭环。强制链及十模块exit0，全BCA 1169项仍只有既有1 failure＋3 errors；fix1及展示项 scoped 均 **Approved（0 Critical／Important）**，pending.page=actual_marker_page，evidence_page_policy明确执行口径，expected_pages仅保留旧汇总展示。证据 `_regress/agent-runs/bca-footnote-next-001/shared-positive/gate-review-001/`。



## contd 目标块证据门禁（2026-11-07，病例164）

- **缺陷与修补**：旧contd证据只匹配源块、动作和页码，同源改目标仍可复用旧keep证据。新增 `target_block_id`（仅contd、非bool整数），contd_chain要求target_found与合法目标，paragraph要求 `declared_target.id == declared_contd`；keep／merge／clear均对齐，缺／错目标不放行，未声明目标保持。pending保留申报id，evidence_target_required表示未解析。
- **测试与复核**：chain和paragraph分别RED→GREEN，类型、字段保留及pending申报id均有反例。最终64项契约、380项相关测试OK；fix2强制链及十模块exit0，全BCA **1176项**仍只有既有1 failure＋3 errors。初审 **Changes needed（0 Critical／1 Important／2 Minor）**，fix1与展示项均 **Approved（0 Critical／Important）**。
- **真书基线**：秦汉432逐项相同，62个unsupported，paragraph 7／声明2；defend 65个unsupported，paragraph 116／声明115，缺目标0。defend 421→422全为病例160 `plain_symbol` 的历史差异：7个新增候选、6个页级提示消失（非一一配对），contd身份不变，不归功164、不自动绑定。六文件hash不变，defend bindings缺失记None，未apply／重渲。
- **边界**：两条证据路径的目标身份窄修＋合成正反例＋两书默认只读回归，不是连续性本轮闭环候选或收敛。真实跨目标复发未再现，跨image/table、旧证据迁移和后续新书继续开放。证据 `_regress/agent-runs/bca-footnote-next-001/contd-evidence-target-001/`。



## 跨书普通符号注与紧凑注号（2026-11-07，病例165）

- **正反例**：defend七页均为真实普通星号注，目标互不相同；603 `*“...` 无空格，旧归一误报missing。类型化 `_coverage_needle` 与 `_footnote_needle` 现剥块首注号及空白，私有默认与 `*literal emphasis*` 保留，真实缺文仍报missing。
- **TDD与回归**：类型化反例先RED，初版空格兼容回归后修正；整书603专项再次RED→GREEN。4项符号测试、380项相关测试OK；格式54项仅既有normalize NameError。强制链及十模块exit0，全BCA **1177项**仍只有既有1 failure＋3 errors。
- **真实验收**：dry-run→源／产物快照→7条low绑定→三格式。未决422→415，added=0，accepted=false，Popo／structure不变，QC exit0；派生回滚恢复原五文件并删除新bindings。real_loss=0，chars −1仅一个※占位符归位。
- **链接与边界**：旧EPUB自动链接175/308/687/825/896，本轮新增602/926，MD新增602；旧重复定义不归新增。七组三格式语境、href、注文均已亲读。**第二本普通样例，不是第二本共享注或脚註类闭环**；独立复核 **Approved（0 Critical／Important，3 Minor证据呈现项已补）**，证据 `_regress/agent-runs/bca-footnote-next-001/plain-symbol-crossbook-001/`。



## 真实 contd + keep 与目标段分离（2026-11-07，病例166）

- **正例与门禁**：秦汉187→188（p52）、defend 175→176（p30）均由原页证明源段完整、目标独立。`contd + keep + target_block_id` 各获一条contd_unsupported accepted_exception，补上了病例164只有合成正例的缺口；整书仍未accepted。
- **基线**：秦汉旧13文件／24引用按路径和SHA256重放，缺图456恢复432；defend重放病例165的7张页图，保持415。不得把换run_dir的缺图虚增当真实回退。
- **受控清理与产物**：dry-run→源／产物快照→只清两处contd→真实三格式。未决432→431、415→414，added=0；structure／bindings不变。六份产物均为target_detached_from_source，原先错误合并已拆开，不是仅元数据变化。real_loss=0、字符不变、nav／格式指标不变。
- **边界与回滚**：QC秦汉exit1、defend exit0，format_consistent前后均false为既有差异。format文件已注明：同一现行代码的contd处置前后对照只证明未新增格式差异，不证明格式修复。派生回滚恢复原六文件，bindings保留。无生产代码变化，未重跑全量测试，以病例165同代码回归为参考。
- **复核与证据索引**：`agent-44`（task `agent-m9kq53k7`）scoped **Approved（0 Critical／Important，3 Minor证据呈现项已补）**。摘要记录秦汉456→432、两书13／7个重放文件及路径／SHA256校验；diagnostic原断言完整保留并注明fail-closed性质。apply结果补目标188／176，未重新apply。`finalize_keep.py` 的RED→GREEN见 `finalize-red.log`／`finalize.log`，M1–M3均closed。**真实keep两例，不是连续性本轮闭环候选或收敛，总Goal未完成。** 证据 `_regress/agent-runs/bca-footnote-next-001/contd-keep-crossbook-001/`。


## 索引续写的跨书证据与格式差异（2026-11-07，病例167分诊）

- **正例**：defend 1105→1106／1106→1107（p318）、Feeling Great 4079→4080（p525→526）经原页证明为不同索引主条目。三例EPUB独立 `<p>`，MD／TeX错误接行；`product-read.{json,md}` 保存逐格式原文。
- **反例**：defend p333 `truth (continued)` 是同一主条目续页；p538块4859的 `thoughts` 父条目下有缩进 cognitive 子项（`nested-index-control.json`），与4168→4169同文，因此4168只保留原始块／原页证据，不用于自动产物唯一性证明。普通正文、年份和页码也必须纳入后续负例。
- **代码探针**：真实文本在两书中均 `merge_rules=true`、`filter_contd` 候选包含两块，`independent_text_between=[]`。VLM缓存上仅执行 `_annotated_blocks`＋`_rule_contd` 得111对，目标三对与现Popo一致（`vlm-rule-probe.json`）。这些函数级探针证明候选／写守卫缺少索引语义，未重跑完整Stage2或hybrid历史模型响应。
- **验证边界**：9张原页亲读（共渲染11张）、输入hash不变、三例产物亲读，未改生产代码／书／bindings，未调用OCR／模型，未重跑全量测试。`agent-44` 独立证据复核 **Approved（0 Critical／Important，3 Minor呈现项已补）**：角色页机读映射、零命中解释、MD／TeX布尔值已补齐，M1–M3 closed；设计初审的hybrid写回缺口已关闭，fix1 Approved，剩余不确定状态枚举Minor已补；用户架构批准与通用实现仍未完成，不是本轮闭环候选或收敛。证据 `_regress/agent-runs/bca-footnote-next-001/contd-shape-triage-001/`。后续 `verify_replay.py` 复跑确认 `chain_between_types` 的计数键为 `" / "` 连接字符串，内部tuple不直接作JSON对象键；268条候选与2个跨书形态组不变，summary／candidates逐字节一致，输入与脚本hash不变。这是现有修复的只读复验，未改生产代码或书籍，见 `replay-verification.json`。


## 跨页注文续接的真书验收（2026-11-08，病例168）

- **RED→GREEN**：`tests/test_stage3_footnote.py::TestFootnoteContd` 先证目标续文误入正文且注文不完整，修后源注完整、目标不重复入正文，连字符正确归并；完整注文和下一个独立编号注不合并。`tests/test_bca_scan_contd_chain.py::BlockedTest::test_cross_page_note_continuation_is_not_body_break` 由 `blocked` 改为 `note_continuation`。
- **复核Minor补证**：M1实际并入时记录 `跨页注文续接并入: N 处`，`log-count-{red,green}.log` 完成失败到通过；M2补齐 `failure-fix2.json` 与 `failure-register.json`，最终成功日志不再冒充失败。M3新增“源注未完＋下一页大写开头新正文”的渲染／扫描反例，旧代码分别误吞正文、误标note_continuation；现保留正文和blocked。大写只表示歧义，可能误拒合法续注，须页图复核，不自动清contd。当前相关 **806项** OK。
- **真实处置**：dry-run→显式源／产物快照→真实EPUB／MD／TeX，Popo／structure／bindings hash不变。213→214（p43→44）、336→337（p86→87）、474→475（p135→136）、485→486（p136→137）均源注完整且目标不重复入正文；四组 `contd + keep + target_block_id`＋对应页图均 accepted_exception。
- **证据重放与门禁**：首轮缺图基线421，按病例165原路径和SHA256重放7张页图后恢复414，keep后410，removed恰为四条 `contd_note_continuation`，added=0；整书accepted=false。不得以换run_dir缺图虚增当真实回退。复核后以首轮产物为基线，保留无证据414／同证据410两份报告，同证据前后为410→410、removed=added=0；接受例外不持久化，仍需每次举证。
- **内容与回滚**：首轮raw real_loss=4、`content_preserved=false` 保留为四条位置迁移，字符差仅一个连字符，未解释文字损失为0；第二轮同代码复验 `real_loss=0`、content_preserved=true、chars 601147不变，不能倒改首轮原判。QC exit0、nav不变、链接pass、format同代码指标未新增差异，派生副本逆序回滚恢复原六文件并保留bindings。第一次复验的基线错误已回滚并单列 `recheck/diagnosis.json`，不冒充产品回退。
- **回归与复核边界**：强制十一项全过，逐项命令、退出码和独立日志见 `regression-final/mandatory/results.json`；全BCA **1179项**仍只有既有1 failure＋3 errors，不是全仓全绿。原独立复核 **Approved（0 Critical／Important，3 Minor）**；`agent-44` 核销复核 **Approved（0 Critical／Important／Minor）**，M1–M3 closed。deferred binding由代码明确排除，后续已补合成跨页三格式表征测试；这不是第二本真书正例，整类仍未闭环。这是通用窄能力＋真实样例，不是跨书脚註或连续性本轮闭环候选。
- **容器证据**：复验EPUB容器hash与首轮不同，不能写“六文件逐字节相同”。`inspect_container.py` 直接比对证实OPF只变生成时间／UID、NCX只变同UID，其余26个包内成员payload逐字节相同，ZIP时间戳变化；Reviewer原先“payload全同”的推断已据此纠正。证据 `recheck-fix1/compare/epub-container.json`、`independent-review.{md,json}`、`independent-review-followup.md` 与 `final-review.json`，均位于 `_regress/agent-runs/bca-footnote-next-001/contd-blocked-triage-001/`。
- **复核确认**：恢复后 `agent-44`（task `agent-a40iilxv`）再次只读确认 **Approved（0 Critical／Important／Minor）**，M1–M3 closed。当前代码、四要素keep门禁、deferred排除与真书证据一致：同证据410→410、四条续注、real_loss=0、字符601147不变、回滚成立；相关 **807项** OK，整书accepted=false。未改生产代码或书籍、未重跑apply／全量测试，证据 `independent-review-confirmation.md` 与 `review-confirmation.json`，范围仍不是跨书闭环。
- **deferred binding跨页补证**：`test_deferred_note_contd_does_not_collect_continuation` 以真实binding准备、Popo渲染及MD／TeX导出验证：同夹具不排除deferred时可被续注收集，绑定后source注文不含target续文，noteref／注文各一次，target文字在三格式各一次。模块 **53项**、相关 **807项**、强制十一项逐项通过。这是既有行为的表征测试，没有生产代码变化或旧代码RED；不重跑全BCA／真书apply，原1179项参考不冒充本轮新跑。合成夹具不增加第二本真书正例，普通正文接段语义不在本测试范围。证据 `_regress/agent-runs/bca-footnote-next-001/deferred-contd-001/verification-summary.json`。
- **跨页续注跨书分诊（挂账）**：对七本既有暂存缓存（izuno、saint、hanyu、minfa、liuqing、tiandi-xia、feeling_great）按生产helper定向只读筛选，未重复旧三本阴性。helper候选为0；minfa三条raw page_footnote contd均不满足相邻块约束且为正文形态，未读原页判类型，不冒充续注正例。输入hash逐项不变，无生产代码／bindings／产物修改、无OCR／模型调用、无测试重跑。零命中不证明无其他连续性缺陷，第二本真实同类正例仍未取得。证据 `_regress/agent-runs/bca-footnote-next-001/note-contd-crossbook-001/final-summary.json`。


## 后页区间去重与真实边界复验（2026-11-08，病例169）

- **根因与RED**：真实页图与PDF书签确认Course Summary=288、Situating=296、Index=318，而旧back_matter使用265／273／295印刷页码。R4得到真实标题后，兜底补充区间仍导致Index倒置为318–310并整组回退。`r4-dedup-red.log` 先复现，修后36项OK；`r4-visibility-red.log` 再证缺去重计数，修后36项OK。部分覆盖与非兜底重复均拒绝，非法输入不动作。
- **真实受控链**：dry-run→双快照→`structure_set` 仅改back_matter→真实三格式。最终288–295／296–317／318–333，body_end 264→287，902→903恢复同一段；Popo／tree／toc_entries／bindings不变。QC exit0、nav顺序正确、EPUB valid、链接pass、format前后均false，派生回滚恢复原六文件。baci与born的R4复算不变。
- **内容账**：raw real_loss=4，前两项是跨页接段，后两项是重复兜底标签，原content_preserved=false保留；unexplained_real_loss=0。非空白−10、空白−8，合计601147→601129，after_minus_before为空。空白按比较器 `squash_fold` 压白口径分离，不能把归一总字符差当正文删除量。
- **门禁**：未决410→397，移除28项、增加15项，净减13项。新增10 unsupported＋5 blocked均 `pending_page_review_not_auto_clear`，含6个guard_empty，整书accepted=false，不能将净减数或旧候选消失当全类收敛。
- **验证**：相关 **843项** OK，强制十一项逐项exit0；全BCA **1179项**仍只有既有1 failure＋3 errors，不是全仓全绿。`agent-44` 原审 **Approved（0 Critical／Important，2 Minor）**，M1去重日志与M2空白／ran证据已补，核销状态以 `final-review.json` 为准。证据 `_regress/agent-runs/bca-footnote-next-001/contd-next-triage-001/`。


## 同页旧圆括号回捞与15条clear（2026-11-08，病例170）

- **先读产物再定根因**：病例169新增15项经逐页证明均为独立印刷段。首轮只清字段时931→933仍误并，完整回滚后查明930的旧`(`使累计引号／括号不平衡长期为真，完整931也被吞并。`stale-quote-red.log`先证应为4段而合成1段，扫描同步RED；最近源块规则加入渲染与巡检，修后4段及owner一致。
- **边界与负例**：只处理`()`／`（）`旧不平衡；最近块自身断引、日文断引、冒号延续标点、旧引号桥接及跨页续接不变。born的132处引号模型差分被排除出本轮，最终owner差分为0。合法跨块括注可能少合并且不删字，已以表征和docstring明示代价，不宣称严格正确。
- **真实链**：dry-run→源／产物双快照→15个contd字段→真实三格式→QC、nav、EPUB valid、链接、格式、verify与派生回滚。同证据397→373、无证据401→377，移除6 unsupported＋9 blocked＋9 paragraph，added=0，accepted=false。45个目标实例独立，real_loss=0、字符601129不变，QC exit0、format既有false，六文件可回滚。
- **非目标与跨书**：defend 19项owner变化中，除15个源以外的14项均有页图和三格式；10个独立起始块分离，5组合法续接保留。baci的682–686在旧产物本已分别独立，派生重渲15实例不变，verify 52→52、QC exit1既有，不能称新增修复。born最终owner差分为0。各页图和源文件hash均验证。
- **未决与失败记录**：535／538清字段不能解决旧引号误并，最终未apply且unsupported＋paragraph均pending；初版17条及估算已回滚，不能写成371或其它未验证目标。早期派生目录名`book`导致21个嵌套注source_id失配，保留baci原名后恢复一致，不冒充产品缺陷。回滚用包含原三格式基线的完整快照，不伪造缺失文件删除能力。
- **回归与独立复核**：相关 **850项** OK，强制十一项逐项exit0；全BCA **1180项**仍只有既有1 failure＋3 errors。`agent-44`原审 **Approved（0 Critical／Important，2 Minor）**，补非目标页证和括注代价后核销 **Approved（0 Critical／Important／Minor）**。证据 `_regress/agent-runs/bca-footnote-next-001/contd-after-r4-001/`。**仅为通用窄能力＋defend真实样例，不是连续性本轮闭环候选或收敛；病例167方案A仍待用户选型，总Goal继续。**


### 引号首行几何只读取证（2026-11-08，病例170补证）

- defend的p106／107／154／155原生文本均为0，现有Stage 1记录没有首行坐标。`raster-first-line-probe.json`用原页栅格测量得到535／538首行差约+0.009／+0.004，独立536／539约+0.039／+0.034；389合法续段为0，390独立段约+0.030。已读p154、p107与born p28页图，源文件未改。
- born的原生文本可读，但两个`No.`存在两处候选，输出`ambiguous_prefix_match`而不是猜坐标。`stage1-metadata.json`明确当前只有整块`type/page_idx/bbox/text`；栅格阈值160及差值0.025都只是实验观测，不是生产规则。
- **未改生产代码或书籍，未调用OCR／模型，未重跑测试，535／538仍pending。** 继续设计前需合法长引文、列表、多栏、斜扫、缩写句末、缺坐标及异型书反例；不能把版式探针直接写成自动处置，也不把born的132处历史差分当收益。证据 `_regress/agent-runs/bca-footnote-next-001/contd-after-r4-001/quote-geometry-001/{REPORT.md,summary.json}`。


### 合法续引与竖排反例（2026-11-08，病例170再补证）

- 伊豆2285在p213未完结，2286在p214续接，`_rule_merge_ok(..., p1_source=source)`为True，最近块未完整时保持合并正确。不能把它误记为latest-complete反例。
- 两页均竖排多栏、原生文本为0，横向投影不具备首行语义；必须先确定方向、栏区与阅读顺序。合法长引文且最近块完整平衡的专项反例仍未取得。
- 未改生产代码或书籍，未调用OCR／模型，未重跑测试；535／538继续pending，三类整体未闭环。证据 `_regress/agent-runs/bca-footnote-next-001/contd-after-r4-001/quote-geometry-001/orientation-evidence.json`。


### 合法完整句引文反例未找到（2026-11-08，病例170补证）

- 精确筛选要求源块句末、局部引号平衡、跨页且文本不同。Feeling Great无命中；机械候选156仅用于分诊，不是合法反例数。
- born 45含2开1闭引号，原生PDF为`with us.”`，OCR为`with us."`，属形态错位而非合法未闭合续引。当前仍无latest-complete合法反例，不能把该样例当作几何阈值的证明或反证。
- 未改生产代码或书籍，未调用OCR／模型，未重跑测试；535／538继续pending，总Goal继续。证据 `_regress/agent-runs/bca-footnote-next-001/contd-after-r4-001/quote-geometry-001/quote-negative-triage.json`。

### 前页图片注文（2026-11-11，病例175续172）

- 在受控重渲中逐条用原页、Stage 1 的 `.fn0` 来源和实际 XHTML 核对父图。朱书 p3/5/6/7 的四条注文各紧跟父图、各出现一次，英文书无此字段。去掉朱书的四个新增段落后，目标 XHTML 的 DOM 一致，其余 XHTML、两书图片资产和 Popo 字节一致。
- 同时从 Stage 1 缓存独立重跑两书并检查实际 EPUB、MD、TeX。两书 `qc_book.py` 均 exit 0；实际 nav 仍有英文部章合并和中文列表误入目录。受控重渲用于隔离 Stage 3 差分，独立运行用于验证正常入口。当时 `check_format_consistency`（旧记录简称format_check）漏检 `image_footnote`；2026-11-11后续已纳入图片／表格注文文本覆盖，缺注版四条报出、恢复版四条解除，原阈值和跳过页适用。各阶段证据见根 HANDOFF。

单书无 exam 报告时可用 `diagnose(include_quality_gate=true)` 运行原领域门，返回实际 `pass/fail/pending_evidence`。格式覆盖、内容比对、链接、源单元和成品亲读仍分别执行。真实副本的调用状态与文件哈希记录在当前run的 `evidence/self-check-summary.json`，兼容方案见 [最小契约](../docs/plans/2026-11-11-book-self-check.md)。

同轮后续已修 TeX 检查器的转义临时标记冲突，朱书冻结成品中24条 `%`／`&` 相关误报解除，文件哈希不变。对应四项测试包含真实缺段及真实注释行反例，详见病例180。多次重渲的完整验收须给 `compare_epub_text` 显式起始草稿路径；默认最近归档可能漏掉本轮此前的变化，已在两书复核中实证并勘误。

11-11盘点以现行工具对朱书缺注/恢复版实际重验，EPUB missing_blocks_total均为0、consistent均true，前者确缺四条注文。verify均因缺exam before报告退出，尚未进入质量门。两副本各36文件前后哈希相同。本次只读工具调用及ZIP内容核对，未重跑生产测试或真书渲染。[原始返回](../_regress/agent-runs/astra-review-20261111-001/acceptance-summary.json)


### EPUB正文读回（2026-11-11，病例183）

用户已批准 `epub_inspect(mode=read,file=ZIP内精确XHTML,offset=0,limit=50)`。head_title元数据与body_blocks分开，父／子段落不双计；长段分片有block_index/text_offset，按next_offset继续，不能把truncated当缺失。图片返回真实引用成员和SHA，外部URL不访问、过大或歧义资产显式报告。DOM读取不执行CSS或像素排版。原locate与compare口径保持，不把历史real_loss或定位命中偷偷改为新口径。测试包括正文真重复、head同名但正文唯一、嵌套块、超长段可读全、实际图像身份、非法成员／超限和全文件SHA只读。真实多书结果与当前验证范围见根HANDOFF。


2026-11-12早期阶段记录（已归档，当前见根HANDOFF）：开发端readout须使用与MCP相同的book证据根，exam路径明确限定本书；结果分为not_executed、execution_error、completed及独立verdict，缺exam不单独拒绝新书。当时22文件852项含11项强制链已亲跑通过，第三本首次试跑尚在进行；后续已完成独立复核，尚无整书／类问题收敛结论；当前队列与证据见根HANDOFF。


参考文献同步阶段：22文件855项含11强制文件已亲跑exit0；三本授权隔离缓存书Stage2/3均exit0，QC均exit0，但第三书missing_real=2保持，不伪称全部内容通过。已亲读7／107／47项nav与2／18／14个正文单元章首，英文普通草稿仍仅两章、朱书有书名伪章及列表入nav、第三书notes又落正文，均列未通过。四条照片注文保持各一次且紧跟图，MD/TeX在。证据见当前run的pipeline-reference-product-results.json和对应*-product-read.json；受控修正只改变第三书back_01.xhtml，Popo和原冻结副本不变。


金额与TeX箭头阶段22文件860项含11强制文件exit0。三本缓存Stage2/3和QC均exit0，missing_real为0/0/2；已逐项读7／110／43条nav和2／22／7个正文单元章首，原有结构问题保持。第三书受控三格式渲染在chapter_002、chapter_004、back_00共解除6处假MathML；原Popo和源冻结不变。另对真实缓存QFT的3149个含数学块比较旧／新MathML输出全部相同、无API、源字节不变；这是本地公式发射反例，不冒称该书整本回归。第三书出版社行TeX原文实际存在，旧检查器漏还原searrow误报，修后1933解除、295/297保留。


标题显示及金额HTML实体负例阶段：22文件864项含11强制链／实际MCP全exit0，见evidence/entity-guard-validation；标题阶段matter-title-validation同为864项并保留。三本隔离缓存正常管线及QC均0，missing_real仍0/0/2。逐项读最新10／104／42条nav和2／13／9个正文单元章首，英文两章、朱书伪章／列表、第三书Notes落正文等旧结构波动仍在，不称整书通过。四照片注文各一次紧跟图片，MD/TeX均在。金额判据先解码HTML实体再排除数学符号，&lt;/&amp;不误作英文叙述；真书QFT3149数学块再次比较无变化。


最后箭头命令边界：仅新增的searrow／nearrow按完整命令名还原，不把未知长命令猜作箭头；1项新反例RED→GREEN，最终22文件865项含11强制链全exit0。三份冻结候选用当前检查器只读重验，文件全保持、真正缺失仍报；最近Stage3三书正常缓存链见entity-regression，最后这次只改检查器不重渲原封存。24个既有正式会话均completed／SDK根exit0，曾漏封存的MVP朱书只读产物已用当前自验补封存（无模型重跑）。全部源基线／旧冻结保持，最新队列仍仅根HANDOFF。


合并复核阶段有真实供应方MALFORMED_RESPONSE（工具参数不是有效JSON）：宿主failed、SDK根0、书籍全文件保持，失败事件保留；通过原resume同session续跑，未加自动重试规则。当前恢复结果见根HANDOFF，不能将失败回合计为通过。


2026-11-12只读尾注分诊（病例196，非修复）：第三书697正文marker，库存671逻辑注文=198 page_footnote＋473 text_run，不能把198说成全书注文总数。endnote默认60页范围得182候选，改本次请求400得697，均medium／high=0。六个章域的1号都指向引言note465/p214；开发端亲读p16/29/78/214/216/233，第一／二章应分别对p216和p233的本章1号，而非引言视频注，已得跨章错配反例，不是合法共享注第二本。

仅在隔离副本dry-run：引言正确同号与故意跨章错对均通过结构校验（written=false），text目标676被明确拒绝。结构干跑不是语义验收，不能丢掉竞争警告或把medium批量套到所有章节。未bind、未改型、未改变默认60、全文件SHA保持、无新增API/OCR／模型／渲染或代码测试；代码链仍引用此前865项，不冒充本案重跑。证据当前run的endnote-feasibility.json、endnote-dryrun-boundary.json与endnote-feasibility/source-pages。

下一步先给正文章域→尾注章域的可复核范围证据及同号跨章负例，再决定策略提示／现有显式绑定／新归属契约，不能先提高置信度或把全部page_footnote改text。通用自动归属若改变匹配语义仍需提案批准；单样例合法绑定也不等于类关闭。


### 2026-11-12 尾注识别库存与源OCR重复（病例197，只读）

病例196的671是当前工具识别出的逻辑注文数，不是原书全部真实注文金标。开发端亲读PDF p233/249/276：181号注是普通注文，却保留title；第四章1/2/3号都是真注，第三条1363字符超过 `_text_note_item` 的1200上限，打断 `_detect_text_note_runs`，使前两条不足3连也不进入库存，4号恢复被识别。显式notes区按数字开头扫描共43个未进入库存的疑点（含已核样例），只有上述选定样例核原页，不能把43全部判真或自动改型。现有守卫漏识别时不自动绑定，失败方向保持不动作；未放宽上限/连数或匹配规则。

p249纸书151号只一条，Stage1 raw index1460已把150和151合进同框，index1461又独立151；普通草稿与当前Popo828/829均原样继承，实际EPUB两次“151. See Chan”。这是源OCR重叠重复存续，不是本轮BCA新造，不能无原页证据删整块150或全局去重。证据 `evidence/endnote-domain-gaps.json`、`endnote-feasibility/domain-source-pages/`。原冻结全SHA保持；没有改数据/生产代码、API/模型/重渲/新测试。下一步按源重复、块角色、长度断run、章域归属分别举证；新自动识别语义先提案，当时三方案待批；后续批准与实现见病例198–200，自动绑定范围不扩大。


### 2026-11-12 三项已批准增量（病例198–200）

用户明确回复“批准，可以行动”，范围为三份2026-11-12方案，已实现：

- **notes顺序（198）**：只对实际输出的back_matter.type严格为notes，未绑定page_footnote保持原页原块位置和原编号，不添加※；绑定消费/去重/回链与普通前后页默认保持。不是自动notes分类或脚注配对。真实第三书受控仅back_00.xhtml变化，字母数字token多重集相同，Introduction下恢复1/2/3；MD/TeX和nav字节不变。
- **产物读回（199）**：check_format_consistency(mode=read,read_format=md|tex,offset=字符位置,limit<=200)读取唯一主成品实际UTF-8原文，单次16K原文字符，可续长行；file/SHA与静态图片引用单列，unsupported不当不存在，不执行TeX。render_page(mode=artifact,artifact_format=epub|md|tex,src=实际原引用,file=EPUB精确XHTML)读实际引用的栅格图片，无需PDF；原资产SHA/尺寸与缩放PNG预览分开报告，沿用MCP图像预算/elided。不支持任意路径、外链、歧义主文件/ZIP成员、symlink/junction、越界、超限解压/像素。原PDF模式仍要求pages；参数schema不再全局必填pages，artifact不接PDF参数。
- **matter_text（200）**：popo_update(op=matter_text,ids=[单块],page_evidence={kind:page_image,path,sha256,page,note},reason,enabled=true,dry_run=true)。只允许当前text与真实header/aside唯一source_id索引、同页精确bbox、来源原文或保守反转义一致、明确keep且非noise/实际正文。工具派生身份/摘要、验证已有页图并复制书内_bca_evidence/matter_text；不改source_label/bbox/源字。渲染重核身份、范围与资产哈希，失效不采用；enabled=false撤销。身份/页图哈希不是图像语义真值，BCA必须亲读。真实英文两块仅新增标记，受控只front_01.xhtml变化，两条各一次，其它XHTML、nav、MD/TeX不变；朱书XHTML全不变。此为开发者已知样例受控，不算模型自主。

29文件1075项含11强制与真实MCP图像通道全0；前一轮旧契约断言/新dict schema遗漏失败保留，修正后整链重跑，未删测试。三书正常缓存管线exit0／QC0；missing_real=0/0/2，nav10/97/42、正文单元2/22/9，四照片注文各一次紧邻照片且MD/TeX在。普通Stage2仍有旧结构波动，QC不能代替验收。

六份MD/TeX实际原文共194窗口全部重建字节相同；三格式实际引用共39次栅格预览，冻结SHA保持。主Agent读受控nav10/151/42、章首及变更区；另亲读新工具输出的三封面、任志刚推荐语/署名图，和两张原PDF局部。金额/馆藏OCR原字仅显示，未声明纠错或视觉布局完美。证据在当前run approved-three/{validation-final,controlled-summary.json,artifact-read-summary.json,artifact-read-*.json,preview-selection.json}，正常链pipeline-approved-product-results.json。首次产品阅读探针因GBK打印中止，UTF-8修后完成，书籍未写；历史日志保留。

模型自主试跑与新上下文复核是下一阶段，未据这些确定性证据接受整书；尾注跨章归属/漏识别/源重复（196/197）、索引段界、来源完整性等类继续开放。工具总数30、GUI自主BCA默认接入/发布未扩大。当前运行与后继只看根HANDOFF。


2026-11-12病例201新反证：显式matter_text恢复的两块在真实英文front_01内被普通断段合并接到封底介绍同一p，文字虽到达但独立段界未保留。根因 _render_pages_html→_merge_page_parts→_merge_broken_paragraphs 把恢复块作为普通裸p继续合并。拟只给成功核验的显式显示块一个专用class段，复用既有“带class的p不参与合并”硬边界；不改普通正文判断，不改变源字/位置。新真实形态单测（长介绍＋两行价格＋多行馆藏章）确实RED，approved-three/matter-boundary-red-real.log。此前短玩具两块测试虽文件名red却全过，不能算RED，原日志保留。

此时生产段界补丁尚未实施，三个模型回合用其启动时1075版本持续运行，均已实际调用新MD/TeX read和成品artifact图，尚无整书结论；不热改它们加载的代码。先收齐/冻结这些回合，再做段界窄修→完整测试→三书链/实际成品，保留前后阶段界限。当前会话ID与调用计数在approved-three/model-progress-before-boundary.json。dev GUI13760于12:49启动了1075源码路由，段界改后还需重启。


### 2026-11-12 后继窄修／模型反证（病例201–203）

三项最初1075版的三个模型回合全部completed／SDK根0且readout，原事件/报告保留。三者实际用了MD/TeX read、artifact模式；成品封面/推荐语PNG均曾被max_base64省略，不能把成功产出文件当收到图像。英文默认whole从同一原普通草稿自主修回四部/归属并分后页，但未用matter_text，仍漏价格/馆藏章等；模型称有条件接受不被开发端采纳，host book_accepted仍null，默认闭环不收敛。不得把已提供能力未执行报告成工具缺失；通用说明已补“先核模式并实际dry-run留拒绝证据”，ids描述也明确matter_text允许单块。不给已知页/ID答案。

**201已窄修**：成功核验matter_text的渲染本地块加classed p，复用既有段界硬屏障。真实英文两个块分别独立p，不再接到介绍；只front_01变化，字母数字token多重集相同，nav/MD/TeX/Popo/原冻结保持，朱书和第三书XHTML全不变。另render_outputs给Stage3一份deepcopy来源视图，避免注入_idx/type/display标记留在复用ctx缓存。实际公共工具缓存回归通过；最初缓存RED因夹具body缺title失败，不能算功能RED，修夹具后用“仅绕过新deepcopy”的隔离旧行为对照得到真正缓存差分RED，原日志全保留。

**202已窄修**：成品PNG预览自动缩小到240,000 bytes以内，为既有512K通道留base64/JSON空间；原资产SHA/原尺寸不变，预览实际宽高/SHA单列。三真实封面及任志刚图经实际image_blocks各内联1、无省略，base64260788/264572/313912/318888以内；主Agent亲读缩小后的图，书名/作者/署名可辨，但更细字符和CSS/实际阅读器排版仍不作保证，像素不足继续待证。

最新29文件1078项：11强制全绿；完整跑28文件绿、matter夹具title纠正后该7项单独重跑绿，results-final/summary-final明确组合，不冒称29文件又全重跑。随后只补runner新共享模块fingerprint与说明，runtime34项再绿；下一回合input需核matter_text.py/heading_attachments.py哈希。三书新缓存管线/QC全0，missing_real0/0/2，nav10/108/47、正文单元2/22/14，四照片注文保持；Stage2旧结构波动仍在。受控/普通产物已读，证据approved-three/{boundary-budget-control-summary.json,validation-boundary-budget/*final.json,matter-cache-red-controlled.log,artifact-budget-red.log}与pipeline-boundary-budget-product-results.json。

**203执行缺口仍开放**：英文原草稿默认修复明知header单格式真缺，却没有调用matter_text验证；又把可见非正文内容自行排除，违反通用保留要求。下一步从该候选用既有source-coverage继续验证，再做独立readonly；此为外层选focus一次，不是自动两阶段/默认收敛。能力窄修不扩大尾注自动绑定、源字策略、GUI默认接入或发布范围。

## 显式Notes的默认反证与标题守恒（2026-11-12，病例221–223）

- default-r3 `d091d377386e40c5910a3bd376956b34`／readout `2b7d3e62b93b4e6e8b411e15febafa11` 与fresh `f210749190904574952a0ca4201b1b65`／readout `e9090e2f4b2a48a887e4512a7872d06e` 均completed且整书不接受。直接DOM阅读证实chapter_008只有注1–16，注17只在chapter_009；fresh关于chapter_008末尾重复注17的说法已证伪。注94／137／149尾段跨注拼接，EPUB有80个※块，MD/TeX各缺4块＋2标题。
- 病例222在隔离副本并回五条续段、归档移除分离块、恢复 `back_matter.notes` 与英文回目标签，只证明现有工具可修，不能归功默认模型。病例223的真实unit probe进一步定位：`stage3_export.py::_extra_units` 只保留首个单元标题，后续Notes单元只拼parts，导致MD/TeX丢失六个注节标题；EPUB实际含1115，不走该路径。
- 新测试 `test_explicit_notes_preserves_each_section_heading_in_md_and_tex` 在旧代码FAIL后，仅显式Notes为非空注节恢复h3标题，其它后页类型、页脚注归属、绑定与EPUB路径不变。首次夹具混入页脚注延迟语义，已还原生产改动并窄化重新RED，原始日志保留。专项12、导出69、脚注12项通过。
- 真实对照MD/TeX六标题恢复、missing0；EPUB14个XHTML成员SHA完全不变，prefix real_loss=0。相对default-r3的6条差异分别对应页眉过滤、注94并段、137／167恢复与※清除、中文角色标签改回英文来源标签，不改比较器凑零。
- `validation-case223/summary.json` 为29文件1104项、11强制链、全exit0；四个自定义输出65／74／7／11直接读日志确认。三书缓存管线／QC均0，missing_real=0/0/2；主Agent逐项读10／98／43条nav、2／22／14个正文单元及四照片注文，旧结构波动保留。证据 `case222-default-r3-control-r1/`、`case223-notes-headings-{red-isolated,green-isolated}.log`、`case223-pipeline-product-results.json`。
- 本切片只称**通用窄能力＋真实对照**，不是default-r3自主修复、整书接受或注文类闭环。页眉481、注181误标标题、p4 footer、印刷目录、零链接、索引与段界继续开放；病例196/197及两本新留出书后续处理，未commit/push。

### Notes角色样例（2026-11-12，病例224）

在另一隔离副本仅恢复481=header与672=page_footnote，依据Stage1、p233原页及病例214同块角色，dry-run后apply。实际EPUB注17在Chapter 1前、注181位于180／182之间，页眉与※均0命中；三格式missing0、脚注198/198、consistent=true，prefix real_loss=0。MD/TeX仍有页眉及注180–182的※占位符，角色字段与表示层不能混作全修。此次未改生产代码，未重跑1104项，只记隔离样例；默认与注文类仍不收敛。

### 单条合法尾注绑定（2026-11-12，病例225）

病例196/197保持分诊：自动章域方案仍Proposed，长注断run、43个库存疑点与源OCR重复不批量处理。p16与p214原页直接证明Introduction注1同一视频来源，隔离副本仅绑41→465，其余696个marker不动。首次note字段误用被拒绝且零写入，改detail后dry-run→apply→三格式完成。EPUB／MD各noteref=1与目标=1、dangling=0，TeX inline footnote在；三格式missing0、consistent=true，prefix real_loss=0。此为**一个合法受控样例**，不是697条自动配对或脚注类闭环；未改生产代码，未重跑1104项。

### 前页来源恢复（2026-11-12，病例226）

p4原页与p8原页直接证明出版社行及含页码的印刷目录均需保留。复用已验证的stage1_idx8／after_id5原字插入与front_matter[3].keep=true，dry-run后apply。EPUB front_01有出版社行，TeX为 `$\searrow$`；front_03含CONTENTS及页码，MD/TeX也齐。三格式missing0、consistent=true，原合法单条链接保持，prefix real_loss=0。readout=54a8b1e46b4d4f71a1b9123d4635a6c9的格式／链接pass、质量门pending、原草稿比较real_loss=9逐项解释，整书不接受。出版社行与版权同段、目录连段、书名重复及MD/TeX页眉／※占位另案开放；独立fresh最终结果见病例227，未改生产代码或重跑1104项。

### 页图证据可携带性（2026-11-12，病例227）

病例226 fresh `c1209a0b3c534d36a83ff8e1aa7f56f5`／readout `8d066de3a78a4f938ea4b486aabef455` 不接受整书，并证明run/evidence在冻结副本失效。正确证据位置须同时在run_dir内和work副本内，且须按运行时实际根解析。病例227先修路径，第二次fresh `d696a8e2036b4113adc12baecb578a94`／readout `51e43f92093844389b63bed0f5f2f78c` 又证 `book/book/work` 多一层。病例230改用 `work/<书>/_bca_evidence` 并以run/book为根，当前质量门无invalid，readout=885de502e1ef4bacaf4472002b81101c；独立fresh进行中。7个标题仍只完成level=3与整树dry-run，未apply。


### 2026-11-12 病例230–232：证据可携带性、注节标题与原编号

- 病例230的独立fresh为 `44c2340a75334e1cad2c984d3c72b6f3`，readout=`8ff19b0a3d524a8e865ee30ddb33f2b1`。合法绑定的页图相对路径以 `run/book` 为根，使用 `work/<书>/_bca_evidence`；冻结副本中的两张页图和SHA均可读，报告没有 `binding_page_evidence_invalid`。此结论不替代整书验收。
- 病例231只对七个已经逐页确认的居中斜体小节改 `level=3`，审查整树dry-run的18新增／10删除／14移动／1改题后才apply。最终nav49条包含七个目标小节；这是隔离书数据样例，不是默认标题巡检闭环，未为本数据改动重跑生产测试。
- 病例232在 `stage3_export.py::_extra_units` 仅对显式Notes启用 `_render_popo_body(preserve_notes_order=True)`；默认false，普通非Notes兜底、绑定与普通页脚注路径不变。未绑定注文按原位置、原编号输出；`_note_text_with_continuation` 统一收集与直接渲染的续段文本。真实MD/TeX原编号无※，注83／95／167的跨页续段已并回且只出现一次；修复前后EPUB14个XHTML成员SHA不变、prefix real_loss=0。
- 新增 `test_explicit_notes_preserve_source_numbering_without_placeholder`、`test_non_notes_keeps_orphan_fallback`、`test_explicit_notes_preserves_continuation_text`。最终 `validation-case232/summary.json` 直接读取为 **29文件1107项、11强制链、all_exit_zero=true**，含真实MCP。三书缓存Stage2和UTF-8 QC均exit0，`qc-case232-summary.json` 保留黄灯、英文无印刷目录、朱书小节无目录锚点及第三missing_real=2／空章等事实。Stage3在相同冻结structure上重跑三格式，日志为 `pipeline-case232-*-r1.log`。
- 主Agent实际读取最新普通管线的7／92／42项nav和4／27／15个非封面XHTML章首；第三书仍有Notes误切、标题并入正文和索引连段。朱书四条图注EPUB各一次、紧随相应图片，MD/TeX均存在。详见 `case232-pipeline-read.{json,md}`，不得以QC0写成结构全绿。
- 病例232 fresh=`182d786442514454a499b715850886f7` completed，readout=`ee0442e263f24bc2b31598e02965aa5d`。三格式missing0／链接pass，质量门pending_evidence、原草稿比较real_loss=9、exam未执行，book_accepted=null。原合法单条绑定与证据继续有效，不采纳fresh建议删除绑定来统一外观的方案。
- **反例继续开放**：MD/TeX走Popo续段路径，EPUB显式Notes走raw-pages保序路径；后一路径的注83／95／167仍是注文与续段两个DOM块，文字没有丢失但段界未恢复。fresh称“主体完整”不能消除这一差异。证据 `case232-fresh-target-read.json`；病例233只处理这条已复现路径差异，未获证据不得批量改绑或全局合并。


### 2026-11-12 病例233最终复核与病例234来源样例

- 病例233的raw-pages合并只在显式Notes下复用已核Popo contd和原_idx；raw `ref_text` 也只在同一证据成立时接受，deferred目标不消费。正式专项18项。最终 `validation-case233-guard/summary.json` 为 **29文件1110项、11强制链、全exit0**，含真实MCP。r3与r2的全部XHTML／MD／TeX一致；注83／95／167各并回一次，注84／96／168独立，合法fn1保持。守卫前后三书三格式字节一致，已读nav 10／97／46、章首和四图注，QC黄灯与missing_real=0/0/2保留。
- 最终fresh=`1ff1396612214f1ab3c28242b9fd3eb1` completed，readout=`a8af96046ed14ed08ef62d98e615d00f`；格式／链接pass，质量门pending、原草稿real_loss=8、exam未执行，book_accepted=null。fresh的“解绑note1”建议不采纳，不能牺牲合法链接统一Notes外观。普通Notes误切、索引行结构、43条contd、Notes组标题、前页角色等仍开放。
- 病例234是**隔离数据样例，不是默认能力**：p4 Stage1 idx5/6/7的书名、副题、作者按原顺序恢复，出版社行保持其后；三格式实际读回，1903块missing0，prefix real_loss=0。候选readout=`8cb98dfd823e499bbf5458ad396f238d`，fresh=`9fd4148964794bae8b572d33b4479ea1`运行中。未改生产代码，未重跑1110项。
- default-r3的实际 `popo_diff_stage1(pages=[1..10])` 已显示p4全部四个stage1_only，模型却只尝试出版社行。故p4还需默认执行验收，不能用受控样例或已有提示文本证明来源完整性类收敛。


### 2026-11-12 病例234 fresh与病例235逐块来源守卫

- 病例234 fresh=`9fd4148964794bae8b572d33b4479ea1`／readout=`7c6ea22b0bc34e929544ffe55c4c61ec` completed。其报告一处仍沿用旧“p4仅出版社行”的说法，主Agent直接核对样例、fresh工作副本与冻结副本均为1923块、p4四块，且该回合 `popo_diff_stage1` 返回 `popo_count=4、stage1_only=[]`，故该文字是模型误报，不是样例失效。整书仍不接受。
- 病例235新增 `_source_block_coverage_gate`：仅检查保留front/back页的原始 `text`，要求精确 `source_id`，或同页标题／相邻页注文的精确合并后缀；metadata、别页同文不抵消。封面keep=false、页外正文和非text不触发。只报 `structure_source_block_unaccounted/pending_evidence`，不自动插回或改型。
- 两个新回归包含缺失源恢复、同页标题／相邻页注文合并后缀和排除负例；继承类共四项。修正测试自身的0基页码与补全structure用法后，诊断213项全绿。真实p4缺失候选只报idx5/6/7，恢复候选及六个合法合并块均不误报。完整 `validation-case235/summary.json` 为 **29文件1114项、11强制链、全exit0**。
- 三书缓存导出与上轮逐字节一致，nav10/97/46与QC0保持。新门禁readout=`e0509c10685848f4a786e1ca566226f4`，p4三块无未决；default-r4 attempt=`e943b5e9334f475d931ee40e81c57719`运行中，默认来源类尚不能关闭。


### 2026-11-12 病例236连续after锚点顺序

- default-r4 attempt=`e943b5e9334f475d931ee40e81c57719`／readout=`7c700214989e4b119a98f5fc5bef5ed8` 证明默认模型能自主插回p4四块，但相同 `after_id=5` 使实际Popo与MD/TeX变成出版社→作者→副题→书名。大报告 `adapter_truncated=true`，不能把新来源守卫当成已送达或已驱动修复。
- `bca/mutate_tools.py::_insert_build_blocks` 现将同一after锚点的后续插入沿已插入块继续向后排列；before_id及嵌套图注／表注保序不变。新 `test_insert_after_same_anchor_preserves_normalized_order` 在旧实现上得到完整逆序RED，修改后GREEN；全套mutate测试通过，嵌套顺序反例保持。
- `validation-case236/summary.json` 为 **29文件1115项、11强制链、全exit0**。以default-r4相同锚点恢复p4 idx5–8，实际Popo／MD／TeX均为书名→副题→作者→出版社，prefix real_loss=0，source_block_unaccounted=0；readout=`07851366470849e78cfc432264baba39`。旧草稿两个后页标题缺失不是本轮新增，整书仍未接受。
- 独立fresh attempt=`b3c648ddaf15444f8d329cb17f007744`、default-r5 attempt=`7ff6a91e31ab431eafe96b9cb7401b11`运行中；在独立复核与默认三格式返回前，只称通用工具能力，不称默认来源类闭环。


### 2026-11-12 病例237来源摘要的传输可见性

- 病例236的独立样例fresh=`b3c648ddaf15444f8d329cb17f007744`／readout=`f8bcc6093bf4477b8eece8c503a353e3` completed。default-r5=`7ff6a91e31ab431eafe96b9cb7401b11`／readout=`c680225a9b6749738331cb9feae2a98c` completed，仍只恢复出版社行，另外三块未恢复，来源类不能关闭。
- default-r4的实际 `quality_gate` 在传输时被整体替换为 `/quality_gate` 定位符，来源块明细不可见。`diagnose` 新增有界 `source_block_coverage`：门禁状态、全部来源问题数、最多32条原问题及 `items_truncated`，不改原质量门、验收或修复语义。
- 新 `test_source_summary_remains_available_when_gate_is_transport_bounded` 先RED后GREEN；诊断215项全绿，`validation-case237/summary.json` 为 **29文件1117项、11强制链、全exit0**。
- 真实default-r5投影中，原质量门被省略，摘要仍列出p4 idx5/6/7及处理动作，证据 `case237-default-r5-transport.json`。default-r6 attempt=`66068d1c487342d483ae1663c6f964ce`运行中，只有模型实际使用摘要并恢复、三格式及独立fresh通过，才可称默认执行改善。


### 2026-11-12 病例238修复前来源早筛

- default-r6 attempt=`66068d1c487342d483ae1663c6f964ce`／readout=`49562efa0a3d46438e1ab966d39b5ee0` 的第49步确实送达p4三块缺失，模型却解释为“只需记账”，最终p4为空、MD没有独立副题／作者，并误用popo_insert_text被拒绝。摘要有用不等于会被正确使用。
- `bca_runtime/workflow.txt` 现将来源早筛放到修复及render_outputs之前：若source_block_coverage.total>0，先按stage1_only和真实页图逐项处理，禁止以“只需记账”、metadata、别页同文或front matter直接由Stage1渲染抵消；必须分别核EPUB／MD／TeX独立来源行，恢复用popo_insert(mode="stage1")而非popo_insert_text。
- `test_default_workflow_requires_source_gate_before_repairs` 在旧提示下失败后通过，运行时37项全绿；`validation-case238/summary.json` 为 **29文件1118项、11强制链、全exit0**。
- default-r7 attempt=`353f3484a05b4dd18f1fef3552e5f152`第一步已实际调用diagnose(include_quality_gate=true)，早筛进入执行路径。恢复结果仍须真实事件、源顺序、三格式与独立fresh验收，不能提前关闭来源类。


### 2026-11-12 病例238 default-r7默认恢复证据与fresh

- default-r7 attempt=`353f3484a05b4dd18f1fef3552e5f152`／readout=`3411ff6582a04ded9dee320192b55aae` completed。模型第一步即执行早筛，随后自主以 `popo_insert(mode="stage1")`、`before_id=9` 恢复p4全部四块；实际Popo／MD／TeX为书名→副题→作者→出版社，readout的 `source_block_coverage.total=0`。这是默认执行改善的直接证据。
- 这不是整书或来源完整性类闭环：formats因MD/TeX各缺1块＋2个后页标题而fail，原草稿比较real_loss=8，质量门pending_evidence，exam未执行。此前的1118项验证仅覆盖早筛提示与工具链，不能替代真实模型结果。
- 独立fresh attempt=`16600de3ce2744cea5fda2318c17cd64`运行中，须确认恢复实际存在、顺序正确且无新增内容损失，再决定本项证据等级。


### 2026-11-12 病例238独立fresh最终边界

- 独立fresh=`16600de3ce2744cea5fda2318c17cd64`／readout=`ade9ce98f4504e95b81719aaba2efe69` completed，确认 `source_block_coverage.total=0`，p4的书名／副题／作者与出版社行按正确相对顺序存在。默认早筛确实驱动恢复，而不是仅提供工具或提示。
- 这是**默认执行改善**，不是整书或来源类闭环：formats因MD/TeX各缺1块＋2个后页标题而fail，比较real_loss=8且独立fresh未逐项归因完，质量门pending，exam未执行，整书不接受。
- 下一项候选根因为MD/TeX后页label替代源标题及EPUB合成label与源标题重复；须先核实际unit组装和源字段，不能用改名掩盖结构问题。其他注文、段界、目录与来源缺口仍按原优先级开放。

### 2026-11-13 病例239后页源标题导出

- 真实边界探针证明：`SELECTED BIBLIOGRAPHY`／`INDEX` 在Stage1／Popo及 `_render_popo_body` 首单元title内，不在parts；`stage3_export.py::_extra_units` 无条件覆盖为分类label才是MD/TeX缺源字的根因，不是Stage1漏识别。
- 仅后页非Notes且存在首单元源标题时保留title/title_display，无源标题继续label兜底；front、Notes及EPUB `_matter_content_with_label` 均不变。新bibliography/index真实形状回归先RED后GREEN，front和Notes旧回归保持。
- `validation-case239/summary.json` 为 **29文件1119项、11强制链、全exit0**。default-r7隔离副本的MD两标题各一次、TeX章节标题正确，三格式missing0／链接pass，来源门total0；EPUB全部正文XHTML字节不变、54条NCX导航语义一致，打包时间／随机ID另列，prefix real_loss=0。
- 三书以显式 `--format epub,md,tex` 跑缓存管线／QC均exit0（首次默认只产EPUB的检查不计三格式证据），保留黄灯和第三missing_real=2。实际nav10/97/46、各XHTML章首及四照片注文已读。原草稿real_loss=8、质量门pending、exam未执行，整书不接受。
- 独立fresh=`91905f50107b4051980bc25af6716e0b`／readout=`a5d0643c25164037bd5f03d22af14103` completed，确认后页来源与格式／链接检查；跨页段粘连、尾注多余「※」与零注链是后续优先根因，须逐项核源与真实产物，不能把模型建议当通用规则。

### 2026-11-13 病例240混合闭引号与跨页段界

- 原页证实p39 Even if／p40 Given that以及p157 But the government／p158 If nationalism均为新缩进段。旧 `_has_unclosed_quote` 把弯开引号后句末直引号＋注号当作永久未闭合，连吞后续完整段；直接函数探针和三段RED均复现。
- 仅句末标点后的直双引号＋1–3位注号计为弯开双引号闭合证据；无注号的混合断引、真实contd及其他引号路径不变。新RED转GREEN，段合并77项通过；`validation-case240/summary.json` 为 **29文件1121项、11强制链、全exit0**。
- 真实三格式目标段恢复，只有chapter_002／004正文XHTML变化，prefix real_loss=0、源structure／Popo不变。三书显式三格式缓存管线／QC均exit0，英文与朱书三格式字节保持；实际nav10/97/46、章首与四照片注文已读。
- 原草稿real_loss=8、质量门pending、exam未执行，整书不接受。独立fresh=`1adb5d317c4a4d279706d8ec4f3b35d5`／readout=`284219a109a94c3ba082a054d57a36f5` completed，未再将目标跨页误并列作缺陷，paragraph_continuation未报真实断段；p8目次未交付、注文体系未接通及Ch4注45–51合并另案开放。
- 另一直接实证：`_fn_marker_of` 对100／167／181均返回None，`_render_page_footnote_html` 因 `_FN_MARK` 仅收一、两位数字而加「※」。下一切片只核三位注号及既有两位／普通数字边界，不批量改text型注文或硬绑。

### 2026-11-13 病例241三位注号占位符

- `_FN_MARK` 现支持1–3位数字注号，四位仍不识别；显式Notes的 `preserve_source` 原文路径与绑定规则不变。三个真实注号先RED后GREEN，两位、四位与原文负例通过。旧尾注测试的3个「※」预期实为同一缺陷，已改为正确编号，原顺序断言保持。
- `validation-case241/summary.json` 为 **29文件1123项、11强制链、全exit0**。病例240隔离副本三格式「※」均0，只有chapter_007正文XHTML变化，prefix real_loss=0、源JSON不变；readout=`658ec4a2f4e3474299ec448c3d80b716`。
- 三书显式三格式缓存管线／QC均exit0，英文与朱书字节不变；第三书两个注文章节去除占位符后逐段文字相同，段数与身份不变。实际nav10/97/46、章首与四图注已读，旧黄灯和第三missing_real=2保持。
- 原草稿real_loss=8、质量门pending、exam未执行，整书不接受。独立fresh=`2737c2d92fe74213a536850c2b549af6`／readout=`f8b8aff95ed34bd49792fa21c07cba0e` completed，明确确认「※」前缀清理、来源门total0；注文身份、剩余合并、来源排除与新留出书继续开放。

### 2026-11-13 病例242印刷目次来源恢复（隔离数据样例）

- 直接读p8确认CONTENTS、10条目录及印刷页码，11个Popo块齐全；自动nav没有这些印刷页码。`front_matter[3].keep=false` 是实际排除点。隔离副本只把该开关置true，不改生产规则，不推广到其他目次页。
- 三格式实际含全部目录与页码，nav54→55，prefix real_loss=0；除开关外structure完全一致，Popo不变。readout=`a551ff74ee3341329b54e4fc9c7febb4`，格式／链接pass，质量门pending、原草稿real_loss=8、exam未执行。
- 部分目录条目在EPUB仍合并成段，合成label、前页角色、注文身份／链接与段界另案。此次无生产代码改动，未重跑病例241的1123项；不称默认或目录类闭环。
- 独立fresh=`78b20ac2d4524747864e3db3e70d0999`／readout=`0a63fbd975a146c2a5a8ac39d090a5e8` completed，确认p8目次与页码送达、nav55、0断链；整书仍不接受，下一步优先核Notes无编号续段错位与注文截断。
- 注文零候选分诊：实际有24个注节，前20个为unresolved，后4个chapter_end与marker范围不匹配；工具按既有保守边界不产候选，不实施Proposed章域或批量绑定。索引源块的换行已在XHTML，显示折叠是另一独立问题，源p322已亲读，尚未修改。


### 2026-11-13 病例243跨页注文续段

- p221–225原页证明542→543、568→569、582→583、657→658同注；原 `contd=-1` 致无号text进入普通正文。隔离副本仅补四个声明，不改型、不删块或重建tree。
- `_footnote_contd_continuations` 的大写续段额外拒绝也有独立缺陷：直接删除被既有独立段RED否决后，收窄为源注有未闭合引号才允许。新增真实形状RED与完整前注负例通过，脚注16／尾注18／段合并77通过；`validation-case243/summary.json` 为 **29文件1125项、11强制链、全exit0**。
- 四条注文在三格式各一次，只有chapter_007正文XHTML变化；原草稿real_loss=8→4，prefix保留3项归位差异，不伪称0；readout=`dc5c2652cb564653ba3dbe201a4755d4`。
- 三书显式三格式缓存管线／QC0，英文与朱书字节不变；第三书消费的是原草稿已有声明。实际nav10/97/46、章首与四图注已读，旧黄灯和第三missing_real=2保持。Introduction注17位置、其他续段、绑定及章域继续开放。
- 独立fresh=`5d15a89d226d46b5a087ce1f4840e022`／readout=`985dcf04c79848c291205549ca5ab343` completed，未再把四条目标续段列为截断缺陷；整书仍不接受。p216原页明确Introduction注17在Chapter1注文标题之前，后续只恢复显式Notes范围，不实施章域自动过滤或整树重建。


### 2026-11-13 病例244显式Notes与ref_text身份

- p216原页明确Introduction注17在Chapter1注文标题之前，隔离副本仅恢复p214–297为显式 `back_matter.notes`，原书目／索引保持，Popo与病例243四个contd不变；不实施章域自动过滤或整树重建。
- 定点复核发现raw `ref_text` 未参与 `_prefer_popo_page_types`，导致注83／167降为普通p。现允许已核ref_text对齐page_footnote，不匹配ref_text不动作，不改源JSON、普通参考文献或绑定。新RED→GREEN后，独立p.footnote与完整续文均保留。
- 注17位置正确，四条续段各一次，prefix real_loss=0；候选readout=`30d5022650554908b6ee68d605a3d4b2`。`validation-case244/summary.json` 为 **29文件1126项、11强制链、全exit0**。
- 三书显式三格式缓存管线／QC0且与上轮字节一致，nav10/97/46、章首与四图注已读。Notes小节nav49（原55）、原草稿real_loss=5、质量门pending、exam未执行，整书不接受。
- 独立fresh=`73a7b2a918614bc796c53ad0128e1bee`／readout=`88686cfb5ed94f83b00955c29cf0c5c5` completed，确认Notes注节顺序正确、无已证来源缺文；注文链接、质量门和其他角色继续开放。索引换行另立RED：显式index需要保留源换行，bibliography不变，生产实现待下一轮。


### 2026-11-13 病例245显式索引换行

- 原p322与raw text证明索引行已在源块内，普通HTML段落折叠空白导致EPUB显示粘连。现仅 `back_matter.type=index` 为含原始换行的段落加 `p.index-lines` 和 `white-space: pre-line`，不按逗号猜条目，不改书目、普通正文、绑定或MD/TeX。
- 新测试先RED后GREEN，bibliography负例不变；`validation-case245/summary.json` 为 **29文件1127项、11强制链、全exit0**。
- 病例244冻结副本实际30个index-lines段及CSS，Notes和四条续段保持，MD/TeX与源JSON不变，prefix real_loss=0；候选readout=`7ce721d82fa64587afce7475c20e7dc5`。
- 三书显式三格式缓存管线／QC0，英文与朱书内容不变，第三书仅索引XHTML／CSS变化；实际nav10/97/46、章首与四图注已读。CSS像素效果未执行，整书不接受。独立fresh=`eb93a5ae5d2a4fb1831af83b41ba4a78`／readout=`1d88e4302fa8411691b55507b0bdb5e3` completed，未再报告索引条目粘连这一新问题；其他角色与注文链接继续开放。


### 2026-11-13 病例246单条合法注文绑定

- p16与p214原页直接证明Introduction注1为同一视频来源。仅绑定41→465，其他三个同号候选和另外696个marker不动。页图存work内 `_bca_evidence/note1/page_p214.png`，记录真实SHA，先dry-run再apply。
- 正式重渲后，Introduction正文noteref与 `fn_1` 目标同页，注文一次；原Notes位置不重复。EPUB／MD各1引用1目标0悬空，TeX内联footnote存在，prefix real_loss=0；候选readout=`ef563c00f3694bfcaa6193a80bcfcbb8`。
- 这是显式Notes下合法绑定的单一样例，不是自动配对、章域或整书闭环。未改生产代码，未重跑病例245的1127项链。独立fresh=`db9964e183304d478661af9000ead299`／readout=`fba3f377d23e42ab9e2f9e54ea54c3f5` completed，整书不接受；其解绑建议与既有合法绑定语义冲突，不采纳，页图路径失效另立病例248。


### 2026-11-13 病例247–248半书名角色与冻结证据复核

- p14原页证明独立半书名，隔离副本仅将块39由text/level-1改为title/level1，文字不变。实际nav49→50，半书名chapter001、Introduction chapter002，致谢末尾不再误挂书名，prefix real_loss=0；候选readout=`4aac84b35224491f9efcf6c82030edf6`。无独立fresh，由病例248覆盖，不冒充标题角色类闭环。
- 病例248仅把注1页图path改为相对run/book的 `work/<书>/_bca_evidence/note1/page_p214.png`。两次错误CLI根／前缀均被拒绝且零写入；正确dry-run→apply后，配对、SHA和其它字段保持。候选readout=`64942c3ec3e74a0dbb44c7239216503b`；新run冻结副本复核无 `binding_page_evidence_invalid`，三格式链接与视频单次输出保持，prefix real_loss=0。
- 最终fresh=`bdd051274a594da690f1724100e39eef`／readout=`252a0a620a0f43bb974672aabeff4508` completed，确认半书名页和证据可携带性；QC0、格式／链接pass，质量门pending、原草稿real_loss=5、exam未执行，整书不接受。未改生产代码，未重跑1127项链；解绑建议不采纳，CSS像素效果未独立执行。

### 2026-11-13 病例249三位上标段界（窄修已验，fresh进行中）

- p58／59／62原页证明But China、No matter、More commonly是独立段，源 `$^{111}$／$^{113}$／$^{124}$` 是显式上标，不是裸数字。`_NUMERIC_SUP_END` 与 `popo.inference.merge_rules` 均漏判，实际chapter003存在4044字段与9099字段。现仅完整句末1–3位显式注号不再误并，普通数字、四位注号及既有显式contd不放宽。
- Stage2夹具字段错误修正后得到真实候选RED；Stage3的LaTeX／HTML／MathML三形态RED转GREEN。convert62／merge79／vlm11通过；初版验证所有进程exit0但漏计两个自定义运行器，修正复跑后 `validation-case249/summary.json` 为29文件1129项、11强制链、全exit0、missing0。
- 仅守卫对照readout=`9d088a2b1fb341dbbdd57232617e0d15`，No matter／More commonly独立而136→137仍合并。凭p58原页仅清136.contd，文字、structure与binding不变，最终三格式四段独立，prefix real_loss=0。候选readout=`eabf70f817e742c8bd1fec314e2db1e0`；QC0／格式／链接pass，质量门pending、原草稿real_loss=5、exam未执行，整书不接受。
- 三书显式三格式缓存管线／QC0，nav7/105/46及章首、四图注已读。第三书42条旧contd命中新守卫，其他22删除／12新增为模型变化，英文15、朱书2条删除非该形态，不全算收益。朱书real_loss=0；英文3个补充前页与第三书4个分类标签来自结构版本，比较false保留。
- 最终fresh=`c1af7f5364b843689e3ac2319fcb648a`／readout=`c7cc0ff1d4f346b1b488bf87224fd76e` completed，QC0、nav50、格式／链接pass，质量门pending、原草稿real_loss=5、exam未执行，整书不接受。目标段界改善成立，默认段界类不因此闭环。
- fresh另证note68／80断段；主Agent直接读MD／TeX确认两条注文已并回一次，只有EPUB raw Notes断段。raw续注识别与源类型仅接受page_footnote，真实text编号注文未覆盖；后续仅在显式Notes内处理，不全局改型或批量绑定。解绑与整树重建建议不采纳，未commit/push。
- 原草稿5项差异逐项读回原段及现成品：美元表示恢复、长段拆分后的续文、Notes运行头／旧标签、分离的Cities／Journal片段均可定位；`content_preserved=false`仍保留，不把片段存在等同于工具通过。


### 2026-11-13 病例250显式Notes的text编号续段（窄修已验，fresh进行中）

- note68／80只在EPUB raw Notes断段，MD／TeX已各并回一次；原页证实p239→240与p294→295为同注续句。raw `_footnote_contd_continuations` 和源类型只接受page_footnote，text编号注文未进入合并。note80另被大写守卫拒绝，尽管源句以定冠词the截断。
- 仅显式Notes内允许带真实编号的text源注，原contd、相邻页、merge_rules、原_idx与deferred守卫保持；raw text只与同型Popo注文对齐，源JSON不改型。大写续句仅在未闭合引号或句末the时允许，其他独立大写段不合并。
- 68／80分别真实RED→GREEN，无编号、deferred与普通大写段负例保持。endnote22／footnote16／export70／front25通过；最终 `validation-case250/summary.json` 为29文件1132项、11强制链、全exit0、missing0。
- 两条注文在EPUB各并回一次，69／81独立；structure、Popo、bindings字节不变，MD／TeX与病例249一致，prefix real_loss=0。候选readout=`b68adbc110a34260905b87f1fed17c0d`，QC0／格式／链接pass，质量门pending、原草稿real_loss=5、exam未执行，整书不接受。
- 三书最终显式三格式缓存管线／QC0，实际nav10/97/44、章首与四照片注文已读。缓存比较英文0、朱书0、第三书2项：Dedication标签变中文、已知粘连注文片段仍在back_00，比较false保留，不宣称默认后页结构闭环。
- 最终fresh=`f7791d3142704e6e96c06c05ab392873`／readout=`a6a1603e2d344063968a1631df39b30c` completed，QC0、nav50、格式／链接pass，质量门pending、原草稿real_loss=5、exam未执行，整书不接受。报告未点名note68／80，故这两条只按实际DOM与单测验收，不称已被独立逐项确认。其余contd、角色、索引与链接开放，不宣称注文、段界或整书闭环，未commit/push。
- 后续仅核raw副标题已完整包含在前一标题中的重复显示；不同文本、独立来源及非Notes不动作，不按标题文本全局去重或重建tree。


### 2026-11-13 病例251显式Notes合并标题去重（窄修已验，fresh进行中）

- p216原页证明Chapter 1与副标题是同一标题单元；Stage1 1038／1039为text_level2块，Popo483合并完整标题，raw仍另发副标题。EPUB两章标题重复，MD／TeX没有重复，不是整树问题。
- `_suppress_merged_note_heading_lines` 仅在显式Notes中，当前一title完整包含下一text行后缀且该行 `_idx` 没有独立Popo来源时抑制重复显示。完整标题保留，不同文本、独立来源、非Notes不动作，源JSON与tree不改。
- 真实RED从2次标题变1次，独立来源／不同文本／非Notes负例通过。endnote24／footnote16／export70／front25通过；`validation-case251/summary.json` 为29文件1134项、11强制链、全exit0、missing0。
- 两章各保留一个完整h3，note68／80仍各一次；source JSON字节不变，MD／TeX与病例250一致，prefix real_loss=0。候选readout=`ba000ce8e3104c21ada7647bb17a7296`，QC0／格式／链接pass，质量门pending、原草稿real_loss=5、exam未执行，整书不接受。
- 三书最终显式三格式缓存管线／QC0，实际nav7/98/42、章首与四照片注文已读。缓存比较英文3个补充前页、第三书5个分类标签，均来自结构版本；朱书为0，非标签real_loss为空，比较false保留。
- 最终fresh=`d5c2a05136ed493d9ae2657bff55a9c2`／readout=`6d107e1f61ee44a6925045095343aa3e` completed，p216被独立确认合并为一个标题；QC0、nav50、格式／链接pass，质量门pending、原草稿real_loss=5、exam未执行，整书不接受。注1、其余注文类型／配对、段界和角色仍开放，解绑与整树重建建议不采纳，不宣称标题、注文或整书闭环，未commit/push。
- 后续只评估Chapter2注1的单块角色与直接来源绑定，不实施自动章域过滤或批量改型。原p78与p233已亲读，块676的text→page_footnote dry-run及apply均已通过且只改类型；绑定dry-run待核后正式重渲。


### 2026-11-13 病例252 Chapter2注1角色与单条绑定（隔离数据样例，fresh进行中）

- p78／p233原页证明Chapter2注1为176→676，其他章同号候选不采用。块676仅text→page_footnote，首号1与全文不变；误选177被工具拒绝（实际注3），inventory确认176后replace=false，保留41→465。
- dry-run `merged_total=2,added=1,unbound_total=695` 后正式apply与三格式重渲成功。EPUB／MD各2引用2目标0悬空，TeX两处内联footnote；第二章目标fn_3，注文全文一次。审计无 `binding_page_evidence_invalid`；notes_total=200，referenced=2，unreferenced=198。
- structure不变，Popo仅676.type改变，prefix real_loss=0。候选readout=`cf3fc1de6a4440e5b51ae5dff6f002ce`，QC0／nav50／格式／链接pass，质量门pending、原草稿real_loss=5、exam未执行，整书不接受。
- 最终fresh=`77bc7335d406443f8f40632144b6500e`／readout=`b7857621a1ea4ffeaf4f05e2b0599109` completed，QC0、nav50、格式／链接pass，质量门pending、原草稿real_loss=5、exam未执行，整书不接受。模型对MD／TeX的脚注数量低估，实际审计与原文均确认2个引用／目标及2处内联footnote，不采纳其数量描述或解绑、整树重建建议。
- 这是现有工具的单条角色与绑定样例，不是自动配对、章域过滤或整书闭环。未改生产代码，未重跑病例251的1134项链；其余695个marker与两本新留出书仍开放。下一步仅用aggressive源字通道恢复p54的 `$2` 与p333索引的 `240`、`m`，不批量扫改，未commit/push。


### 2026-11-13 病例253源字恢复与同块覆盖反例（r2样例与fresh已验）

- p54为 `living on less than $2 per day`；p333为 `112, 240–41n7` 与 `to seem authentic`。仅使用现有aggressive源字通道修改块126／1929的这三处，其他美元符、装饰符与索引行不改。
- 初版辅助生成器对1929分别使用原始全文，后一编辑覆盖前一恢复的 `240`，并非工具回写。改为同块一次合并更新，从病例252冻结原样另起r2，失败副本保留。
- r2的Popo只有126／1929两个content差异；三处均在三格式实际读到，TeX为 `112, 240--41n7`，索引30个pre-line段与structure／绑定保持。prefix `real_loss=1` 是索引更正，不伪写0。readout=`cd5958ab30ea4f6bb18fa446d8b3ff62`，QC0／nav50／链接pass，质量门pending、原草稿real_loss=6、exam未执行，整书不接受。
- 当时 `formats.consistent=false` 仅MD块126，正文在；随后直接探针证明 `_clean_md` 从 `$50 million` 到 `$2 per day` 删除正文，不是段合并。TeX的 `--` 为en dash。mutate106项通过，`bca/mutate_tools.py` 与 `bca/README.md` 的旧守卫文案已对齐实际，未改生产语义，未重跑1134项链。
- 独立fresh=`ef1439ae760f4fe39b083fad692dbfa1`／readout=`2f1205198a314a47841317e730d823cd` completed，整书不接受。报告另证16条contd候选并亲读p54一条，其余须逐页核；合法绑定的单元位置争议不通过解绑掩盖。货币误报另立病例254。
- **状态**：两块三处源字恢复样例，非OCR、索引、默认流程或整书闭环；未commit/push。



### 2026-11-13 病例254货币误作数学导致MD覆盖误报（窄修与fresh已验）

- `_clean_md` 的 `_MATH_SEG_RE` 把前段 `$50 million` 到后段 `$2 per day` 之间的真实正文删除，导致块126假缺失。现只保护数字后紧跟已核 `million/billion/in/per day/a year/a month` 或 `, compared` 的货币 `$`，两轮清理后恢复；`$2x^2+3x$` 仍删除，新单位没有证据不扩充。
- 两个货币RED均实际失败后转GREEN，公式负例保持。文件中部旧 `unittest.main()` 曾遮蔽16个旧测试；移动入口并补旧测试normalize命名空间后，格式68项全绿。最终 `validation-case254/summary.json` 为29文件1152项、11强制链、全exit0、missing0，较上轮多18项是16个旧测试加2个新回归。
- 原r2与正式重渲候选均三格式1908块missing0、标题0、脚注199／199，来源摘要total0。候选MD／TeX及全部XHTML与r2一致，source JSON、两条绑定、三处源字恢复及30个索引段不变，prefix real_loss=1保留。候选readout=`0ea35dce13cc4762ab4806925ab8c08b`，质量门pending、原草稿real_loss=6、exam未执行，整书不接受。
- 三书显式三格式缓存管线／QC0，实际nav10/119/44及各XHTML章首已读，四照片注文各一次且MD／TeX在。英文／朱书real_loss0，第三书2项为 `Copyright page`／`Dedication` 分类标签变中文，false保留；其它结构波动不归本检查器。
- 正确 `run/book` 根下两条绑定证据有效，EPUB／MD各2引用2目标0悬空。误传整个run导致的2条路径无效为调用错误，不改绑定。独立fresh=`b49c59c3d1d34f97a3fd29f52ea9f682`／readout=`c5f4d77f4347480ea47ff38a6fea97cc` completed，独立确认三格式各1908块覆盖、脚注199／199及 `consistent=true`；整书不接受，绑定位置争议、16条contd候选、空框未全核、TeX未编译与exam未执行保留，不批量改型、解绑或整树重建，未commit/push。



### 2026-11-13 病例255注文身份、章域与零候选（只读分诊，未实施自动过滤）

- 当前697个marker仅2条合法绑定。默认candidates的424条候选全部跨章（Chapter3／4／结语33／128／263），其中206个目标为text_run；默认endnote183条也全部跨章，全部medium。400页只作诊断：695个未绑marker全部medium，176同章、519跨章，不能扩距离或据此批量绑定。
- 512个零默认候选拆为191个同章page_footnote但超60页（Introduction16、Chapter1 175）、305个同章text_run（Chapter2 174、Chapter3 131）、16个同章无精确注文（Chapter2 7、Chapter3 9）。长注断run、角色与来源缺失不由候选过滤解决。
- p156 Chapter3注号148与p229 Chapter1注148内容不同，原页直接证明跨章错配；p78正文注2与p233 Chapter2注2一一对应，677为text。386→693的text_run dry-run整批拒绝且未写入，候选存在不等于可绑。
- 证据 `case255-note-triage/{inventory,candidates,endnote,endnote-distance400,summary,source-pages,text-target-dry-run}.json` 与四张原页。只修正候选说明中的目标身份边界；未改生产匹配、书籍结构、注文类型或bindings，未重跑病例254的1152项链、未启动新模型。自动章域过滤仍Proposed，未实施；后续先处理不依赖该新语义的contd／角色根因，未commit/push。



### 2026-11-13 病例256跨页续写模型回写候选校验（窄修与fresh已验）

- 当前普通管线不再复现旧16条，但有4条跨页完整句误声明。直接探针证明这些源→目标关系被 `merge_rules` 拒绝，旧 `_contd_pair_indices` 却只查数组范围便采纳，形成“筛选拒绝、回写接受”的缺口。多数源/目标x0相同，不能按缩进猜段界。
- `_contd_candidate_pairs` 复用原候选遍历和顺序；前向模型pair必须属于原候选关系。短且未终止的续写及backwards/self保持旧行为。两个真实形状RED均先得到 `[2,-1]`；初版另暴露3个短句兼容失败和一次source解包前读取错误，均保留记录后修正，最终convert64项全绿。`validation-case256/summary.json` 为29文件1152项、11强制链、全exit0、missing0；convert不在29文件内，不加成1154。
- 四个真实 `new_guard_accepted` 均为null；新普通管线 `unsupported=0`，另有5条note_continuation与1条注文被动blocked另案。原页p52→53及p54的 `In any case` 均为新段；三格式实际读回 `The influence of money…` 为独立下一段。旧副本16条不自动清洗，`90What…` 等其他段界仍开放。
- 三书显式三格式缓存管线／QC0，实际nav10/108/46与各XHTML章首已读，四照片注文各一次且MD／TeX在。英文／朱书real_loss0；第三书7个分类标签差异，false保留，Notes子导航与结构波动不归本守卫。
- 候选readout=`725d46e59ba343d3a8bd4d47fcd0c346`，source_block_coverage.total=3、TeX缺块295、formats false、质量门pending、原草稿real_loss=6、exam未执行。最终fresh=`e554bc9d60b6430bb038684015a3bf5d`／readout=`c8a6803972c54872a48bc8f0685e04ec` completed，未再把目标跨页误并列为缺陷，但独立报告p4来源、注文错序与TeX损伤，整书不接受；fresh未逐项点名目标段界，以实际DOM和单测为证。巡检文案同步后contd_chain94项与scan_tools67项通过；自动章域方案仍Proposed，默认BCA与段界类不因此闭环，未commit/push。



### 2026-11-13 病例257货币反转义、注号与TeX覆盖（窄修与fresh已验）

- 源Stage1与Popo的块295含 `\$`，不是TeX单独造成。`_unescape_md` 因 `$^{59}$` 整段不动作；`_mathmlify` 对金额区间产生伪数学；覆盖needle又选中 `$1,600…$130 million` 之间的文本，清洗后误报缺失。实际TeX第574行完整存在，不能把fresh旧报告当真实整段丢失。
- `_unescape_md` 现排除显式上标记号后识别真实数学区，只还原数字前 `\$`；真实 `$x$` 与定界保持。`_mathmlify` 接受紧随1–3位显式注号，从共享定界符 `m.end()-1` 起算。`_protect_currency_signs` 在MD、TeX与needle共用独立哨兵，真实公式与缺文负例保持。
- convert65、format69与promote17均真实RED→GREEN。`validation-case257/summary.json` 为29文件1155项、11强制链、全exit0、missing0，convert另65项不计入29文件。初次注号坐标修正未过测试，改从共享 `$` 起算后才转绿，失败记录保留。
- 真实探针金额与 `$^{59}$` 全保留，无伪MathML，块295覆盖误报解除。实际EPUB／MD／TeX的块295 `missing_blocks=0`；MD为 `$`，TeX为合法 `\$`。三书缓存管线／QC0，实际nav10/110/39及各XHTML章首、四照片注文已读；英文／朱书real_loss0，第三书普通缓存比较5项差异保留false。
- 候选readout=`3dec805a4884480e9bffd3cfe724dbb8`，source_block_coverage.total=3、原草稿real_loss=10、formats因前页481与Concluding标题fail、质量门pending、exam未执行，整书不接受。最终fresh=`47e76d64b94545b99801c1abb81aa404`／readout=`2b19a1e6df4f47a4829f818064fb17c6` completed，未再把块295或货币转义列为剩余缺陷；整书仍不接受，back_matter页码混用、p4出版社行真缺、注文零绑定和标题层级另案。
- Stage1缓存SHA=`5468334ef53ae2b5b72fa181539db9e92658d335e2da2e52a90b8ee625637ed9` 前后一致；块295的source_id／类型／页码／bbox／level保持，仅5个 `\$` 还原，`$^{59}$` 保留，证据 `case257-tex-currency/source-conservation.json`。fresh未逐项点名块295，以实际三格式与单测为证；两本新留出书未授权上传，未commit/push。


### 2026-11-13 病例265英文TeX字体与编译验证

- `_TEX_PREAMBLE_EN` 旧顺序优先Yu Gothic，实测出现 `页／词／录／贤` 缺字和目录方框。现仅EN模板按 SimSun → Microsoft YaHei → Yu Gothic → Noto Sans CJK SC 回退，JA不变；fc-match确认SimSun／Microsoft YaHei可用。
- 顺序测试先RED后73项OK；`validation-case265/summary.json` 为 **29文件1161项、11强制链、全exit0、missing_test_counts=[]**。
- 新编译不再出现上述缺字，实际目录页可读 `目录`，Notes页可读 `贤能政治`。编译exit0不等于排版通过；索引连排、p44美元符、中文角色标签与注文链接继续开放，三书与fresh的最终证据以根HANDOFF为准。

- 独立fresh=`1335b86a553f4c71865160d525150f44`／readout=`206b6eb71b3a454fa86d5b88bcac2de4` completed，整书不接受且未编译TeX；上述字体结论仍以实际编译页为准。fresh另证 `21 $^{st}$` 三格式残留待独立分诊，不能与本字体修复混写。索引换行、p44美元符、中文角色标签与注文链接继续开放。


### 2026-11-13 病例266 fresh与病例267源标题显示

- 病例266 fresh=`5a02f9831d3d440283e31ce24c551527`／readout=`038eb0ca28374d54b144176b556b33aa` completed，整书不接受；三格式1908块、198注文与nav50／0断链保持，独立fresh未执行像素排版，不能把文本折叠当视觉连排证据。
- 病例267真实RED为 `目录 h1 + CONTENTS h2` 与 `目录 != CONTENTS`；仅在英文书＋中文角色label＋无标记纯ASCII页首源标题时优先源标题，负例不动作。修后前页27项、导出74项OK；完整29文件链、三书缓存管线与fresh的最终证据待补，不称类闭环。

- 病例267真实 `CONTENTS` 为 `type=text／level=-1／title_level=2`，真实形状RED后前页29项、导出74项OK；`validation-case267-r2/summary.json` 为 **29文件1166项、11强制链、全exit0、missing0**。三书最终nav10/97/37及各章首已读，四照片注文EPUB各一次且MD／TeX均在。默认候选readout=`416b3ccbd518434189497876ac0bb1fd`，三格式四个英文源题保持，1908块missing0、198注文、nav50／0断链；比较real_loss=4均为有意移除的合成中文label，false保留。
- 病例268独立RED：显式toc的 `Acknowledgments\nix` 尚无 `index-lines`，MD/TeX的index/toc原始换行未保留；普通段落负例不变。此问题不复用病例267标签结论，也不按逗号猜条目。


### 2026-11-13 病例267 fresh与病例268换行验证

- 病例267 fresh=`58e54b6bd8074fbbbda42788a2e49954`／readout=`c72e29d672e54aef8366fbf55d38eb00` completed，独立确认p44金额与来源覆盖，整书不接受；无源标题角色不强行英文化。跨页拼接漏空格、索引重复／误连和MD参考文献粘连分别另案。
- 病例268 `validation-case268/summary.json` 为 **29文件1169项、11强制链、全exit0、missing0**。三书与上轮比较real_loss均0，nav10/97/41及各章首已读。默认候选readout=`11d694109ef04b5cb4b5107a66c44355`，1908块missing0、198注文、nav50／0断链。
- 两次真实XeLaTeX后，索引条目与CONTENTS原始换行均逐行亲读；MD行末两空格、TeX `\\` 已读回。普通段／preface／参考文献不变，未把独立索引源重复或拼接问题当成已修，fresh进行中。


### 2026-11-13 病例268 fresh与病例269拼接守卫

- 病例268 fresh=`acddad1e60bc46c2a5c518997f9d2fe4`／readout=`82abd6dbbef74a3d82889604c68ca265` completed，整书不接受；未执行TeX编译或像素排版，索引换行仍以本轮真实编译页为证。
- 病例269真实205→206的RED转GREEN，段合并81项、前页30项、导出76项OK；`21<sup>st</sup>Century` 负例不变。默认候选三格式均为 `38 In short`，1908块missing0、198注文保持。完整链、三书和fresh待补。p80独立段的180→181只dry-run清除contd，未apply，不与合法续接混写。

- 病例269 `validation-case269/summary.json` 为 **29文件1171项、11强制链、全exit0、missing0**。三书nav7/111/40及章首已读；英文3个补充前页label、第三1个补充后页label属结构版本差异，非正文损失，false保留。默认候选readout=`17a2fdceddb54adf9dca401c6dd2d42f`，三格式为 `38 In short`，1908块missing0、198注文、nav50／0断链，与上版real_loss=0。fresh进行中，不提升为段界类闭环。


### 2026-11-13 病例269 fresh与病例271书目段界

- 病例269 fresh=`bb31271c714c4595806495f76a347658`／readout=`17fdf441121c4924ac37b951f3a6f2d1` completed，整书不接受；未执行TeX编译或像素排版，拼接空格以真实三格式为证。病例270 fresh早于病例271改动，不复用为书目修复复核。
- 病例271真实8块先RED为1段，修后为合法跨页合并1段＋6条独立段，共7段，导出77项OK。仅显式bibliography的ref_text禁用自动规则合并，显式contd不变。实际MD／TeX逐条已读，完整链、三书与fresh待补，未commit/push。

- 病例271 `validation-case271/summary.json` 为 **29文件1172项、11强制链、全exit0、missing0**。三书与上轮比较real_loss均0，实际nav10/98/39与各章首已读。默认候选readout=`3ef91affea3f47a2aaf678c45f8af36a`，1908块missing0、198注文、nav50／0断链，与病例270比较real_loss=0；MD／TeX书目已恢复合法续接一段＋6条独立段。病例270 fresh早于本修复，本项fresh另起，不混用范围。

- 病例270 fresh=`c81155a57e9b4c06906c3659aa2c49ac`／readout=`6536a09ca2094989975ee700963c74a8` completed，整书不接受；未逐项点名180，以实际DOM两段与字段守恒为证，未执行TeX编译或像素排版。并发readout重试曾触发排他锁冲突，后序成功，不记作模型失败。
- 病例271 fresh=`4e6b47dc0aae448dbebbd4319542ebf2` 正常运行，包含书目段界修复；完整链29文件1172项、三书real_loss=0已核，候选readout=`3ef91affea3f47a2aaf678c45f8af36a`。章域仍Proposed，新留出书未授权，未commit/push。


### 2026-11-13 病例272序数上标最终验证

- 初次完整链五文件失败及先前“转绿”已撤回；lambda替换后五文件通过。最终 `validation-case272-r2/summary.json` 为 **29文件1174项、11强制链、全exit0、missing0**。
- 三书最终nav7/111/40及各章首已读；英文3个补充前页label差异非正文损失，false保留；朱书与第三real_loss=0。真实 `Kett` 为MD `21<sup>st</sup>`、TeX `21\textsuperscript{st}`，数字注号不变。重跑按日志 `product_dir` 的 `_Copy (1)` 验收，fresh进行中，不提升为类闭环。

- 病例272初次stem校验与缺structure启动失败，未调用模型；补齐后 fresh=`934f525755764c52a6982f5ea5e09331` 正常运行，完整29文件1174项与Kett实际产物已核。
- 病例273三处源样例分别去1618末尾重复断片、清1625.contd、补1722换行，均有原页、逐块dry-run与备份。其他块与字段逐字段相等，合法1618→1619保持；1908块missing0、198注文，比较real_loss=1为删除重复断片，readout=`ede8d20cfc054be582272275dbab768e`。未改生产代码或重跑1174项链，不提升为索引类／OCR类／整书闭环，fresh待启动。


### 2026-11-13 病例272 ref_text与274角色标签（完整链已验，274 fresh进行中）

- 病例273 fresh=`d906421759c1465c8f80f49f2b3e4aae`／readout=`27cbf33318f24451aaaa8aba919ffccd` completed，整书不接受，未执行像素排版。272补EPUB ref_text序数白名单后，`validation-case274/summary.json` 为 **29文件1178项、11强制链、全exit0、missing0**，含274的copyright/dedication角色标签正反例。真实Kett EPUB为 `21 <sup>st</sup>`，MD／TeX原上标保持，`$^{7}$` 等其他原始标记不变。
- 病例272 ref_text fresh=`a1f889c027ae4f3f822536b33be033c2`／readout=`b33648cca2424885b4910bd012e06813` completed，SDK根exit0且清理核验。报告未逐项点名Kett，不称独立确认该词形；其旧候选缺口不能混为当前候选回归。序数与导出类、整书仍不闭环。
- 274默认候选1908块missing0、198注文，三格式Copyright／Dedication／CONTENTS及后页英文源标题已读。三书缓存管线／QC0，最终nav7／96／45及各XHTML章首已读，四照片注文保持。英文两书的2项real_loss均为合成中文角色label→英文角色名，源正文不变，content_preserved=false保留；朱书real_loss=0，另有全文保留的段界移动。
- 已读 `case274-role-labels/final-pipeline-read.md` 全部45条第三书nav：既有子节、CONCLUDING显示与NOTES导航问题继续单列，不用来源覆盖检查掩盖。274独立fresh正在运行，不提升为标签类／整书闭环；章域与长注run仍Proposed，新留出书未获上传授权，未commit/push。


### 2026-11-13 病例274 fresh、275注文分诊与276目次RED

- 274 fresh=`cc0865a855b7477b84965fcce7cb183f`／readout=`be86653946bd46ee9385aff79d3bfe8d` completed，root0／SDK清理核验，整书不接受。冻结EPUB的front_01 h1=Copyright、front_02 h1=Dedication已亲读；无标签反证，但其余缺陷另案。模型未执行TeX编译／正文CSS像素，不据其报告宣称排版验收。
- `case274-role-labels/line-wrap-probe.json` 直接证明索引30个p.index-lines与pre-line CSS存在，模型将DOM文本折叠误作索引换行失效，不采纳。CHAPTER 4／CONCLUDING两个独立目次源块确实合成裸p，出版行也确实并入版权首段，分别作为276及后续边界问题，不改索引正确路径。
- 当前默认候选来自 `pipeline-case260-stage` 的普通草稿，输入即无footnote_bindings.json；此前41→465与176→676两条绑定仍封存在病例252／254，未发生复制删除。当前0绑定须如实记录，不能用旧受控样例冒充默认闭环。
- 275只读分诊：注672的type=page_footnote且title_level=2来自Stage1，原页为普通注，不为清字段改块；第四章注3块1052为1363字，超过NOTE_ITEM_MAX=1200，导致1／2不足三连、4另起run，文字未截断；p249的idx1460与1461均进入Popo，注151两处显示，现有“已合并原始后缀”过滤不会处理这种双来源重叠。p249 SHA=`ce92041036ccca4627b5bf0ca566c9c742dd256b955bf2944eedcd45a5b1ed7d`，p276 SHA=`326a98a29580383eb01c59fecff93d9244e1d830ea99fd7f2f27184b00363456`。不改型、去重、绑定或放宽1200，章域／长注run仍Proposed。
- 276 `case276-toc-blocks/red-front.log` 已有真实CHAPTER 4／CONCLUDING合并反例。初次raw-contd测试误假设raw会合并，已纠正为保留原独立段；Popo合法contd有单独对照，不新增raw合并语义。普通preface负例改为经 `_rule_merge_ok` 实测的合法长句续接。尚未改生产代码，未commit/push。


### 2026-11-13 病例276目次源块边界（确定性验证完成，fresh进行中）

- 初版保护类遮住CONTENTS识别，且无效contd只查当前块、未查最近源块，两个失败均保留并修正。最终前页36项、导出81项、段合并81项、脚注16项、promote17项通过。`validation-case276-r2/summary.json` 为 **29文件1182项、11强制链、全exit0、missing0**；首次GBK输出失败与计数器不识别的N／N passed已留档，以UTF-8子进程重跑，N过／0挂的65／7项亦从日志核回。
- 默认候选实际目次CHAPTER 4与CONCLUDING各成一段，CONTENTS仍为h2，1908块missing0、198注文保持；源JSON SHA不变，前后EPUB字符／5-gram完全一致、real_loss=0。MD／TeX原分段保持，普通preface和合法contd对照通过。
- 三书缓存管线均exit0，实际撞名交付目录无缓存，不能直接给qc_book当workdir。`case276-toc-blocks/qc-work/` 仅组合本轮交付三格式与同次运行结构、Popo、Stage1缓存，`validation-hashes.json` 的21组SHA全等后才验收。实际QC黄灯，missing_real=0／0／2，格式检查Call me价格块与第三书Notes to Introduction差异保留。三书real_loss=0／0／3，第三书运行头、标题及段界差异已定位，content_preserved=false不伪装清零。
- 实际nav10／96／40及各正文单元章首已读，断链均0，普通结构波动不归本修复收益。fresh从含显式toc的默认候选启动，正在运行；出版行跨页粘连、注文身份与两本新留出书授权仍开放，不提升为段界类／整书闭环，未commit/push。


### 2026-11-13 病例276 fresh完成与277恢复footer边界RED

- 276 fresh=`5e91ed558473481283c0273775942dc1`／readout=`e5cccd547a164a9ea36547448e60dd4f` completed，root0／SDK清理核验；独立报告目次11行、nav50／断链0、三格式1908块覆盖，整书不接受。TeX编译与CSS像素未执行；其索引DOM折叠表述不覆盖本轮实际index-lines证据。标签、注文链接、质量门与版面问题继续开放。
- 277真实p4恢复footer与p5版权首段在EPUB／Popo均自动拼接，来源label在footer→text后未继续提供边界。`case277-footer-boundary/red-{front-final,export-real}.log` 已复现；仅拟给显式恢复且无contd的footer保留边界，普通text与合法contd对照不变。版权页其它段粘连、装饰符及前页合节另案，尚未改生产代码，未commit/push。


### 2026-11-13 病例277恢复footer边界（确定性验证完成，fresh进行中）

- `_prefer_popo_page_content` 只在原有显式恢复footer分支保留无contd边界标记，EPUB加no_indent，Popo同时拒绝当前／最近恢复footer的无contd自动续接；普通text、合法contd和索引不变。前页37、导出82、段合并81、脚注16、promote17通过；`validation-case277/summary.json` 为 **29文件1184项、11强制链、全exit0、missing0**。
- 默认候选出版行与版权首段实际分开，no_indent属性已读，1908块missing0、198注文保持，源JSON SHA不变，前后EPUB字符／5-gram完全一致、real_loss=0。MD／TeX对应两行独立，版权页其它段粘连与装饰符未修。
- 三书缓存管线exit0，`qc-work/` 21组SHA全等；QC黄灯missing_real0／0／2，Call me价格块仍只在EPUB缺失，第三普通compare real_loss=0但运行头／Notes结构差异另案。实际nav10／98／46与各章首已读，断链0，普通结构波动不归本修复收益。
- `review-case277/china-model` 已启动fresh。Call me价格问题另立278只读分诊，不将本样例提升为段界类／整书闭环，病例196／197与新留出书不擅自扩大，未commit/push。


### 2026-11-13 病例278封底价格的单块来源显示（隔离数据样例）

- 原页p2上方为U.S.A. $23.00／Canada $28.95；Popo块8的source_label=header导致EPUB raw过滤，MD／TeX已有该文，非货币数学误伤。使用既有 `popo_update(op="matter_text")`，不改类型、source_label或文字，不自动识别header。
- dry-run核对stage1_index7、raw_sha256、Popo SHA及页图SHA `e3be4d133226abac5dbb3704f008306fd9f3bf40e1464a2fdbe9edaef5058492` 后apply，备份=`20261113-215945-ab3e`。除块8新增matter_text外所有块字段逐字段不变，structure SHA不变；Boston Public Library馆藏章未纳入本样例。
- 三格式实际价格各一次，1808块missing0、3注文保持、consistent=true，比较real_loss=0。仅现有来源绑定能力的真实样例，未改生产代码或重跑1184项链，不提升为默认来源识别类／整书闭环；独立fresh待接续，未commit/push。


### 2026-11-13 病例277独立fresh结果

- fresh=`59a6774085474805897ff4e2e290f5d1`／readout=`67ed5954f5064e29afe6025d91721f9e` completed，root0／SDK清理核验。整书不接受；三格式1908块、198注文、nav50／断链0保持。独立回合未给出恢复footer边界的新反证，具体段界仍以本轮实际DOM／MD／TeX为证。
- 质量门pending、697 marker零绑定、tree合成节点、页码口径、社标和版权页其它段继续开放。TeX编译、verify、CSS像素和其余空框逐页核图未执行，不以回合完成或来源覆盖作为整书接受。278 fresh已启动，运行目录与收据独立，未commit/push。


### 2026-11-13 病例279封底馆藏章的独立来源恢复（隔离数据样例）

- 第2页右侧Boston Public Library／Boston, MA 02118为独立aside_text，先前不在Popo，价格样例未覆盖它。先以 `popo_insert(mode="stage1")` 按idx8、after_id=8插回新块1894，备份=`20261113-220932-7462`；再用matter_text单独标记该块，备份=`20261113-221017-55b9`。两步均先dry-run，原始索引、bbox、文字与SHA匹配，未改其它来源或价格块。
- 三格式价格与馆藏章各自一次，1809块missing0、3注文、consistent=true，比较real_loss=0；除新增块外所有原块逐字段不变，structure SHA保持。未改生产代码或重跑1184项链，不提升为默认header/aside识别类／整书闭环；278 fresh早于本项，不能替代本项独立复核，未commit/push。


### 2026-11-13 病例278 fresh与病例280来源缺口分诊

- 278 fresh=`82f517d5abcc4a5984931dbea3253348`／readout=`022cd6a9650b46079640948df46b54ce` completed，root0／SDK清理核验，整书不接受。价格恢复已被独立确认；p9出版者行、p264 EAN、伪文字、误标注文及部结构仍有反证，不能用1808块覆盖或比较零真实正文损失代替验收。
- 已亲读p9：FARRAR, STRAUS AND GIROUX／NEW YORK为idx20／21 footer，front_matter可恢复，页图SHA=`17de7e0653110ffc521882023a6f525d82be74c3f910d1cf49abb06d1d9b0b25`。先另起隔离副本按after_id=19插回，不改其它来源。
- p264 EAN为idx2490 footer，页图SHA=`afd92fe4a3a8ee7238b00b88dd83244ba5cf5a235b941a823707db8762bd4034`，但该页不在back_matter。插入不等于交付，暂不实施，须与ISBN的page_footnote身份及后页范围分开处理。279 fresh只覆盖价格／馆藏章，未覆盖这些新缺口，未commit/push。


### 2026-11-13 病例280书名页出版者行恢复（隔离数据样例）

- p9的idx20／21为FARRAR, STRAUS AND GIROUX／NEW YORK，原页及Stage1索引均明确，front_matter可直接恢复。`popo_insert(mode="stage1")` 以同一after_id=19按源顺序插入1895／1896，dry-run后apply，备份=`20261113-221706-4651`；既有价格、馆藏章、其它块及structure不变。
- 实际EPUB front_03为书名→作者→出版者→出版地，MD／TeX对应独立行，1810个被检块missing0、3注文、consistent=true、real_loss=0。未改生产代码或重跑1184项链，不提升为默认来源识别类／整书闭环。p264 EAN仍需另核后页范围与ISBN类型，279 fresh不能替代本项，未commit/push。


### 2026-11-13 病例279 fresh与281后页范围分诊

- 279 fresh=`690992e92bb04356b3c5ec2f0b573793`／readout=`4110435868d64ae5bd93556cbc7af33d` completed，root0／SDK清理核验，整书不接受。价格与馆藏章的实际恢复被独立确认；p9出版者行和p264 EAN在该回合启动时仍未恢复，由病例280／281接续，不混用输入。
- 已亲读p262馆藏条码页、p263作者／护封页和p264封底推荐语与ISBN／EAN，三者同属后页。`structure_set` 可在既有根键back_matter写入现有afterword类型，拟仅设置262–264 keep=true、label=Back Cover，不重建tree、不改ISBN类型。先dry-run验证范围，再决定idx2490插回，未commit/push。


### 2026-11-13 病例281后页与EAN恢复（隔离数据样例）

- p262馆藏条码页、p263作者／护封页和p264推荐语／ISBN／EAN均亲读，确属同一后页。仅以既有afterword类型设262–264 keep=true、label=Back Cover，备份=`20261113-222351-d2c1`，未重建tree或改ISBN类型。
- idx2490按after_id=1893插回EAN新块1897，备份=`20261113-222448-ecf1`；其它已有块逐字段不变，结构仅back_matter变化。实际EPUB back_00、MD、TeX均有EAN，后页图像与推荐语保持；nav由10→11，Back Cover独立。
- 三格式1811个被检块missing0、3注文、consistent=true、real_loss=0；QC黄灯，缺失0但既有伪文字／误标注文／部结构问题另案。未改生产代码或重跑1184项链，不提升为后页识别类／整书闭环；独立fresh待280完成后接续，未commit/push。


### 2026-11-13 病例280 fresh与282精确OCR失败提示（RED）

- 280 fresh=`c6a163ed50c24b99bb279e60742c3de5`／readout=`949f775483624da3bbab2748a90fb24d` completed，root0／SDK清理核验，整书不接受；独立确认p9出版者行已恢复，EAN由281另案。伪文字、误标注文、部结构与后页角色仍不可凭覆盖计数接受。
- p78／222的整页 `The image is too blurry to recognize any text content.` 是Stage1固定失败提示，原页确为空白，现有image_overlap等信号不会命中无图text。新增 `OcrFailureNoticeTest` 仅要求精确整段匹配为待核high候选，近似句与附加正文不动作。`case282-ocr-notice/red.log` 已取得total=0的漏报证据，尚未改生产代码或删块，未commit/push。


### 2026-11-13 病例281 fresh与282精确OCR失败提示（GREEN，复核中）

- 281 fresh=`f761140979984ff38125572a030ed946`／readout=`e3790c9da52a4dda82717d59560429ea` completed，root0／SDK清理核验，独立确认Back Cover与EAN，nav11、1811被检块覆盖，整书不接受。ISBN误标、伪文字、页码泄漏与部结构继续开放。
- 282精确整段匹配新增 `ocr_failure_notice`，真实候选从0变为456／1583两条high，detail明确须页图复核且不自动删除；近似句／附加正文不动作。p78 SHA=`0a53ea1a9373fc7dd9237bc557ab5c2929aa52776363f6d2c4cbb2d5d3a563e3`、p222 SHA=`75cfe6d4bff6fa9ca002226dcec530044d35b7f58e8a35b31205be3b0b28f31e`，原页确为空白。
- `validation-case282/summary.json` 为 **29文件1184项、11强制链、全exit0、missing0**；pseudo_text38项含新增1项另计，不把1184写成1185。相关scan_tools／contd_chain／scan_extra／diagnose215项亦通过。三书缓存与fresh正在运行，尚未删块，未commit/push。


### 2026-11-13 病例282三书与283已核空提示清理

- 三书缓存管线exit0，验收21组SHA全等；QC黄灯missing_real0／0／2，格式差异Call me价格与第三运行头另案。实际nav10／96／39与各正文单元章首已读，断链0。普通compare0／0／2，第三运行头与段界差异已定位，`Another important cause…` 仍在back_00，不冒充正文丢失。
- 病例283仅归档456／1583，dry-run无dangling或级联clear，备份=`20261113-224121-6572`，归档=`archive/removed_blocks_20261113-224121.jsonl`。当前EPUB locate零命中，MD／TeX均无失败提示，pseudo_text候选恢复0；Stage1原件与历史归档保留可追溯。
- 清理比较 `real_loss=2` 正是两个已核空OCR失败提示，content_preserved=false不伪称正文零差异；QC的2个未入结构块也按这两项解释。价格、馆藏章、EAN、ISBN身份与部结构另案，fresh待282回合封存后另起，未commit/push。


### 2026-11-13 病例282独立fresh与283清理复核接续

- 282 fresh=`aa02db52a58a4a6b99c05ff1b7dca58d`／readout=`e24233c3ebbe405bbd9673f3ba39cbc3` completed，root0／SDK清理核验，独立报告 `pseudo=2`，与精确OCR失败提示检出一致，整书不接受。注文错位、部章结构、页码泄漏、TeX与CSS像素仍未通过。
- 283的fresh已另起 `review-case283/callme`，输入为仅归档456／1583后的副本，baseline仍是原普通草稿，不与282的检测输入混用。归档只含两个指定块及其原始source_id、bbox、contd=-1，备份=`20261113-224121-6572`。
- 三书缓存比较0／0／2已读，第三运行头与段界差异已定位；当前候选三格式不再含失败提示，QC的2个未入结构块已解释，不提升为整书闭环，未commit/push。


### 2026-11-13 病例283 fresh与284先导标签实际产物核验

- 283 fresh=`e615f1eb136a454195f53bdd80eecf94`／readout=`6002336b706c4b09bedf621bb9c86fb1` completed，host inactive、无需恢复。独立确认p78／222空白页对应提示不渲染；相对原草稿real_loss=4，另两项为合成角色label更正，整书仍不接受。355／1551／1893为假page_footnote；当时按描述认为禁止反向改型，病例287已由代码核实为仅保护编号注文，误标无号正文可恢复，删插或绑定绕过仍不允许。
- 284只新增1242→1241的 `heading_attachments`，备份=`20261113-225719-1c4b`；Popo字节与所有源字段不变，structure仅变该键。EPUB实际为PART3独立p→主标题h2→正文首句，nav不再含PART3子项；MD／TeX均先标签后主标题。三格式1809个被检块missing0、3注文、consistent=true，前后EPUB字符337749不变、real_loss=0，10XHTML／10nav／0断链。
- 284 fresh=`71418c29d7794de3a4848eb476add83b`／readout=`5e01d29604f44d1a938d90de399215d7` completed，root0／SDK清理核验；独立确认PART3前置标签与主标题导航正确，整书不接受。PART4先核主标题身份，不把所有PART标签或页眉自动附属，未改生产代码／重跑1184项。


### 2026-11-13 病例285 PART4层级与先导附属

- p221证明PART4／Ghost Spots的上下关系；1581已有title身份及title_level=1，仅level=-1未落盘。只更新level=1（备份20261113-231126-6ef5）便形成正确部章，无需整树重建；再保留PART3并新增1582→1581关系（备份20261113-231413-4671）。1895块只有该level变化，structure只变heading_attachments。
- 实际EPUB／MD／TeX均为PART4独立标签→Ghost Spots主标题→正文，不再产生PART4 h3/nav；PART3关系保持。1809被检块missing0、3注文、active_sources=1242/1582、pending空，比较real_loss=0，valid11XHTML／10nav／0断链。
- 285 fresh=`99b1f593853843fcad3d5905421e713a`／readout=`2a7cd08a6e064e5c9dd173517cb27fb1` completed，root0／SDK清理核验；独立确认PART3／4的lead→h2顺序，整书不接受。PART1／2的text身份、假注文1551错位及其他结构缺陷另案，未改生产代码／重跑1184项，未commit/push。


### 2026-11-13 病例286标题层级工作流（RED→GREEN，完整链进行中）

- 默认工作流原缺“已是title但level=-1”的已证主标题恢复路径。新测试要求页图证明为部／章主标题才用popo_update恢复有效level，title_level不能单独作为晋升依据，structure_rebuild不是必经步骤，不默认重建整树。
- `case286-heading-workflow/red.log` 真实失败为38项中新用例7个子条件未满足；只改 `bca_runtime/workflow.txt` 后运行时38、边界54、真实MCP传输3均通过。`validation-case286-r2/summary.json` 为29文件1185项、11强制链、全exit0、missing0；首轮计数漏识别两种 `N 过 / 0 挂`，已修正复验。三书缓存管线／QC均exit0、21组SHA全等，实际nav10／109／45及各正文单元章首已读，四照片注文保持，EPUB前后real_loss均0；普通Stage2波动、第三missing_real=2与PART子项不归本修复。`default-case286/callme` attempt=`cc51291b0705459e94a6f8f78968ebfe`／readout=`5969e82825474244bb9d16f546aeb0cb` completed，root0／SDK清理核验；实际7 nav、4章lead→h2、1809被检块missing0、脚注0、断链0已读。real_loss=16均逐项归因，back_matter=[]及价格顺序等开放，fresh=`review-case286/callme` 进行中，不把提示文本或缓存结果当默认执行证据，未commit/push。


### 2026-11-13 病例287后页误标正文同步（真实RED）

- 真实 `_numbered_note_identities` 只保护编号注文，旧“所有page_footnote不得改型”不准确；误标无号正文可依真实页图恢复，编号注文身份守卫不变。
- `_prefer_popo_page_content` 排除raw page_footnote，Popo已核改text的ISBN仍被raw注文化。新反例只在唯一bbox＋原文＋source_label=page_footnote＋当前type=text时要求恢复text；真实注文及来源／位置／文字不符不动作。
- `case287-matter-note-sync/red.log` 为39项中1个预期失败。`case287-matter-before` 仅新增后页范围（备份20261113-235147-2343），Back Cover nav存在，实际EPUB末块仍为 `※ FICTION…`，MD／TeX正常，Popo／source_label保持。
- 窄修已GREEN：只增加同页唯一bbox＋原始索引＋原文＋当前text／原page_footnote标签的反向同步，真实注文与歧义不动作。前页39、导出82、合并81、脚注16、mutate106、contract35均通过。`case287-matter-after` 的Back Cover末块已无※，ISBN→EAN顺序保持，real_loss=0，1809被检块missing0，nav8／断链0。`validation-case287/summary.json` 为29文件1187项、11强制链、全exit0、missing0；三书缓存管线／QC均exit0、21组SHA全等，实际nav10／96／45及各章首已读，四照片注文保持，比较real_loss均0，未误触发其它角色恢复，第三missing_real=2保持。287 fresh=`d2214b1708b940eab1b238ab6c2c4ea6`／readout=`3e86e50154744be6af606593e8842cb6` completed，root0／SDK清理核验，独立确认Back Cover、四部lead／h2、ISBN无※与三格式覆盖；质量门pending、TeX编译、verify及空框逐核未闭合，整书不作正式验收，不提升为注文类闭环，未commit/push。
- 286 fresh=`5c0df0d79ee74ab1ba487807e317fb50`／readout=`5e84bb687a094f7bb621ca158c403640` completed，root0／SDK清理核验，独立确认四部nav／章首与所查来源送达，整书不接受；其余角色／连字符／段界另案。
- 288真实样例：`case288-matter-order/red.log` 取得顺序反例。现仅有效 `matter_text` 且原始header在同页全部普通正文上方时标记 `_matter_header_first`，两个raw入口保持该块先行；其它块与无标记输入不动作，不做整页y排序。先取原类型、仅同页比较的两个实现错误已留日志修正。旧测试按真实页图修正顺序期望，段落独立负例仍通过。`case288-price-order` 的EPUB为价格→简介→馆藏章，与MD／TeX一致，1809被检块missing0、real_loss=0、7nav／断链0。`validation-case288/summary.json` 为29文件1189项、11强制链、全exit0、missing0；三书缓存管线／QC均exit0、21组SHA全等，实际nav10／111／39及各章首已读，四照片注文保持，比较real_loss=0／0／2，第三运行头与注区段界差异已定位、false保留。288 fresh=`a334becd301d443f8dbd221fc46272aa`／readout=`284073844af8445e8e21e166d5d1091b` completed，root0／SDK清理核验；未再报价格顺序分叉，整书仍因尾页角色、并段与TeX等开放问题不接受。`default-case288/callme` 从同一普通草稿复跑中，验证无外层数据兜底，不提升为来源类／整书闭环，未commit/push。


### 2026-11-14 病例289库存与Stage2双层断点（Proposed）

- 库存1052的1363字确实被 `_text_note_item` 拒绝，原长度归因仅适用于库存。Stage2 `_text_note_candidate` 不设长度上限；原Popo只读副本的编号1／2／3正常，但y0=.388/.515/.549、refs=[]、evidence=false，`_classify_text_note_runs` 返回0，四块仍为text。两层都有断点，不能只放宽长度完成交付。
- Stage1 idx1757为 `Notes to Chapter 4` header，idx1752为同页Chapter4标题，原页已亲读。`docs/plans/2026-11-14-endnote-run-evidence.md` 提议只以章号一致的原始注节header补证据，缺来源不动作，需要可选接口与正反例，未获批准前不改生产代码、类型或bindings。病例196与源OCR重复不混改。


### 2026-11-14 病例290来源附属物工作流（完整链、默认复跑及fresh已完成）

- 默认288实际价格顺序正确、四部结构已建立，但馆藏章与EAN未恢复、back_matter为空，diagnose仍pending_evidence且accepted_exceptions=[]，不能把模型自报pass当验收。
- `test_default_workflow_preserves_collection_and_barcode_sources` 要求馆藏贴标、条码、EAN不得因非作者正文或机器可读而排除，确认后页用现有类型建back_matter，不得因渲染缺陷撤销已证范围。`case290-source-tail/red.log` 为39项中5子条件失败；仅补workflow后运行时39、边界54、真实传输3通过。
- `validation-case290/summary.json` 为29文件1190项、11强制链、全exit0、missing0；三书缓存管线／QC均exit0、21组SHA全等，实际nav7／96／39与各章首已读，四照片注文保持。比较real_loss=3／0／0，英文三项为旧合成“补充前页”标签替换，非正文丢失；`default-case290/callme` attempt=`8cda2cd345804ad58e5e0ddce79b5e7b`／readout=`3f804bf297b143619d79d16a416f5244` completed，root0／SDK清理核验，已自主建立back_cover、插回EAN、保留馆藏裁图并恢复价格顺序。实际Back Cover末为FICTION→EAN、无※，三格式引用一致；21条contd仍pending，compare real_loss=16均归因，不作整书验收。fresh attempt=`c74a8eb884e1463abd8127869502375a`／readout=`1ee975b794e34e71ad1b52415e2e8dae` completed，root0／SDK清理核验，book_accepted=null。独立报告另指出p13源字、p219四行诗段界、p262注销行与MD／TeX前后页段界；主Agent已亲读三张对应页图并核实际块与Stage1，后续逐层验证。质量门pending、verify／exam未执行、TeX未编译及空框逐核未闭合，不提升为来源类或整书闭环，未commit/push。


### 2026-11-14 病例291源字与注销区域的隔离数据样例

- p13同一PDF文字层为 `PART 1`，不是字体猜测。仅更正块34内容并重新读取完整块SHA，再同步原第一条heading attachment的source_sha256和说明；其余三条、目标哈希、back_cover与整树不变。备份为 `20261114-014318-0c18` 与 `20261114-014558-7e79`。
- p262的 `No longer the property of` 未进入Stage1，既有条码图也未覆盖。最终裁图 `[0.18,0.105,0.72,0.127]` 已亲读，不含下一条BPL文本，SHA=`2c03a35131fe5e6c13a5ff2874b681988aeedf5d2d1939252547b19406b6f5b9`。仅以既有image插入通道在1883后插入1898，备份=`20261114-014745-db8f`；保留真实区域，不冒充可检索文字。
- 三格式实际章首为PART 1→If Not Later, When?→正文；back_00为条码数字→注销图→BPL。MD／TeX也有同序图片引用，原资产／EPUB／MD／TeX四份SHA一致；原图与MD图已亲读，TeX图以相同SHA核验。1808块三格式missing0、四条附属active且pending空、nav8；相对默认290仅PART I的boundary与PART 1的real_added，real_loss=0。源数据差分只有块34.content和新增1898，结构仅第一条source_sha256和note。
- 这是隔离样例，未改生产代码或重跑1190项链，尚无新fresh；不提升为OCR／来源完整性类或整书闭环。p219独立诗行、MD／TeX前后页段界与默认工作流继续开放，未commit/push。


### 2026-11-14 病例292缩进单行组的段界守恒

- p219的1574–1577均 `contd=-1`，同页逗号／小写续行自动规则把四行诗并入前序散文和相邻段；p185／186提供同型正例。新增 `_indented_source_line_ids` 要求同页、同缩进、至少三个连续单行、完整bbox和普通宽度散文锚点，缺任一证据不动作。只拦ASCII逗号／英文小写续行；冒号、断引、显式contd及中文分号列表保持原路径。
- 两个真实RED分别为3段／4段而非6段；无坐标、无缩进、显式contd、冒号／断引和中文分号列表负例均保留。第二版曾影响朱书38处分号列表合并，未接受，收窄后朱书80→80、第三书61→61，英文20→7；真实影响只在p185／186／187／219。
- `validation-case292/summary.json` 为 **29文件1197项、11强制链、全exit0、missing0**。三书缓存管线／QC0，21组SHA全等；实际nav7／98／41及各正文单元章首、四照片注文均已读，三书比较real_loss=0，第三missing_real=2保持。
- 候选三格式逐行读回诗行，EPUB段数增加21，字符与5-gram零损失，1808块missing0、nav8、四条附属active／pending空。p185的前序1267.contd=1268另按原页单块清除，备份20261114-021817-e30a，这是隔离数据处置，不能算作自动contd纠偏。p187原页已在 `_bca_previews/20261114-024255/page_p187.png` 补读，独立诗行确证；冒号／断引旧路径的保留不视为整页版式全复原。默认BCA与fresh仍待完成，段界类和整书不闭环，未commit/push。


### 2026-11-14 病例293–294前后页段界与来源执行链（确定性验证完成，默认进行中）

- 前后页粘连分两类：p6／p10／p262主要为显式contd，p263出版社网址→p264 praise为跨页自动合并。`_render_popo_body` 新增 `preserve_back_cover_blocks`，仅显式封底保留独立文本块，合法显式contd仍可合并，afterword和正文路径不变。导出RED为85项中1个目标失败，其他后页与contd负例通过。
- 原页证明后，隔离副本只清除14条错误显式contd（11–16、20–21、25、28、30–32、1883），备份 `20261114-023228-0564`，文字、类型和其他关系不变。实际MD／TeX恢复书目、imprint、ISBN、出版社网址与praise的独立行，注销图仍在条码数字与BPL之间；EPUB无段落／5-gram损失，1808块missing0、nav8。质量门从21条降为7条，其中两条显式contd，其余为页边未完句候选，未全清。
- 默认workflow补充逐页审查前后页显式contd、完整附属区域所有可见行与OCR源字更正后的SHA同步；不得只裁机器条码漏浅色行，源字更正后重新popo_list并同步source_sha256，target_sha256和其他关系不动。运行时42项通过。
- `validation-case293/summary.json` 为 **29文件1203项、11强制链、全exit0、missing0**。三书缓存管线／QC0、21组SHA全等，实际nav10／98／45及章首、四照片注文已读，三书比较real_loss=0，第三missing_real=2保持。默认 `default-case293/callme` 从固定普通草稿运行中，尚无默认自主／fresh结论，不能提升为来源类、段界类或整书闭环，未commit/push。


### 2026-11-14 病例295默认源字与区域执行反证（fresh已完成，整书不接受）

- 默认 `default-case293/callme` attempt=`1e9b182667004791bcb9218927d80fee` completed，readout=`c9ba512e63284ff3a9f58518de8afcba`，宿主exit0。模型自主恢复主要部章与前后页来源、清22条错误contd，nav10、三格式覆盖及链接通过，比较real_loss=16按合成label、页码、OCR空提示和旧注文前缀归因；verify／exam与TeX编译未执行，book_accepted=null。
- **不能据此关闭默认**：实际MD／TeX仍为 `PART I`，模型按conservative保留；p262注销行未裁图恢复，事件中没有源字更正或裁图动作；p185前序1267.contd=1268仍在，首行诗仍被显式关系合并。默认后页分为colophon／author_bio／back_cover三区间，当前其它来源和段界改善不抵消这些缺口。
- fresh attempt=`86f499222898412dab1c4f4e22e62e1d`／readout=`1dc5d21f6824474b935d2d6a5af58b77` completed，root0／SDK清理核验，book_accepted=null。p262漏行与注销章截断已独立确认；其PART I说法与同一PDF文字层PART 1冲突，不采纳为源字证据。TeX跨段引语与全空框逐核仍未闭合，不能把完成当接受。默认、来源类、段界类及总Goal未闭环，未commit/push。


### 2026-11-14 病例296馆藏区域与默认执行缺口（样例已核，默认待复跑）

- fresh293确认p262 `No longer the property of` 未送达且WITHDRAWN截断，实际产物图与完整原页均已亲读。替换旧图会与raw Stage1图片重复，因此不删旧块；右侧裁图与过窄无字条带均弃用，最终仅采用含断笔的左缘补片 `[0.19,0.025,0.23,0.09]` 与注销行 `[0.18,0.105,0.72,0.127]`。原条码图、数字和BPL文字保留，不冒充可检索原字恢复。
- `popo_insert(mode=image)` 新增1898左缘补片、1899注销行，实际EPUB／MD／TeX均为左缘补片→原条码图→条码数字→注销行→BPL；两张成品图已亲读，SHA分别为 `6f702303…2e34`、`2c03a351…f5b9`。原1883块逐字段不变，仅这两块新增；三格式1809块missing0、nav10、比较real_loss=0。备份与原始资产均保留。
- 默认workflow新增：pdf_read文字层＋高清页图＋来源体例交叉核字，已证错字必须执行aggressive及source_sha256同步；不得只围绕空文本框，须对照旧裁图bbox补未覆盖可见内容；自动行组守卫不覆盖显式contd，进入诗行组首的错误关系须按原页单独清除。运行时45项通过；`validation-case296/summary.json` 为29文件1206项、11强制链、全exit0、missing0。三书缓存管线／QC0、21组SHA全等，实际nav10／109／39及章首、四照片注文已读；第三书3项比较差异与missing_real=2保留并归因，不写成全部零差异。默认 `default-case296/callme` 已完成但未自主解决源字、馆藏区域与显式contd，尚不能提升为默认来源类或整书闭环。


### 2026-11-14 病例296默认复跑与独立fresh反证（均已完成）

- `default-case296/callme` attempt=`42c10e7933ef4db1b6e90388c38eeb91` completed，readout=`4e62d2f54c704dd5a44dc4e6f245a254`，宿主exit0；`input.json` 证实本轮新增约束均已加载。模型完成主要结构和22条contd处置，但实际MD／TeX仍为 `PART I`，1267.contd=1268仍在，默认源字和组首问题未解决。
- p262由 `popo_update` 将原1884.content从 `Boston Public Library.` 合成改写为 `No longer the property of Boston Public Library.`，没有走独立原字或区域图路径，破坏来源行边界；没有新增裁图资产。模型另自报一批contd写操作未先单独dry-run，不能仅因有快照就忽略流程偏差。
- `review-case296/callme` fresh attempt=`4ada9a4002a94470b466a0becf231b95`／readout=`e162a738315b4f829cd6d5eb429f5d81` completed，宿主exit0，`book_accepted=null`。格式覆盖与链接通过，质量门5条pending、固定原草稿比较real_loss=17、exam未执行。其“源文完整”说法与PDF文字层 `PART 1`／实际 `PART I`、1884合成改写及独立条码数字文本冲突，不能采纳。297已恢复原BPL原文并只补真实区域；默认须禁止邻块拼接漏行，实际执行源字更正及每批独立dry-run。TeX引号、前页段序与条码图另按原页分诊，默认、来源类和整书不闭环，未commit/push。


### 2026-11-14 病例297来源行边界复原（隔离样例）

- 默认296将1884原 `Boston Public Library.` 合成改写为 `No longer the property of Boston Public Library.`，不属于合法原字或区域恢复。隔离副本先以 `popo_update` 恢复1884原文，备份 `20261114-033812-a15a`，再插入1898左缘断笔和1899注销行；没有删除旧条码图或拼接邻块。
- 三格式实际顺序为补片→原条码图→条码数字→注销行→BPL，1809块missing0、nav8，成品图SHA与case296一致且已核读。与错误默认版比较 `real_loss=1`：移除合成句并改为真实区域图，content_preserved=false保留，不能伪称零差异或可检索原字恢复。
- 此样例只证明现有工具能修复来源行边界，不是默认能力。后续默认必须禁止用相邻块的content拼接漏行，必须恢复原行身份并保留真实区域；fresh296已完成但其来源通过结论被实物否证；后续默认复验未结束，未commit/push。


### 2026-11-14 病例298默认执行约束与确定性验证（默认与fresh已完成，整书不接受）

- 病例296证明提示送达不等于执行：漏行拼入邻块、报告规范化错字、连续编号误读和批量写入缺独立dry-run仍发生。新增四个消费边界测试，旧任务实际4测试／13个子断言失败；仅补 `bca_runtime/workflow.txt`，不改其它生产语义。现要求来源行边界与source_id保留，缺独立原字用真实区域图，禁止合成文本／邻块拼接；已证错字须实际aggressive、同步source_sha256并读实际三格式；连续编号的字母I/l与数字1混淆须按文字层和全书体例核正，不得只凭单张页图；任何批量写操作独立dry-run，快照不替代。运行时49项转绿。
- `case297-workflow/validation/summary.json` 为 **29文件1210项、11强制链、全exit0、missing0**，含真实MCP。三书缓存管线／QC均exit0、21组SHA一致；第三missing_real=2与QC黄灯保持。已读实际nav **7／96／43** 及全部XHTML章首，四张照片注文EPUB各一次且紧随图片，MD／TeX均在。
- 与上一版比较：英文real_loss=3，仅为合成“补充前页”标签替换；朱书和第三书均0。普通Stage2仍有标题／层级／Notes范围波动，不归功于提示窄修，也不把比较器或QC绿灯当整书验收。`default-case297/callme` attempt=`b123b2a5e1e94f5d8df31d67dff0fdc4`／readout=`fcd82d591381469fa979d55c2c336d9f` completed，fresh attempt=`29c5e57b0d604af6af769eb75ee6e0a2`／readout=`8f567417c7374c918f86a60e3e6a3661` completed，book_accepted=null。实际PART I、1267.contd=1268仍在，源字更正0次、5次写入缺对应dry-run；WITHDRAWN左右切边与裁图下沿重叠亦被fresh独立确认，整书不接受，未commit/push。


### 2026-11-14 TeX跨段引语（分诊，未实施）

- p33–34页图／文字层／Stage1／Popo均亲读：125引号计数9、126计数2且contd=127、127计数1；125.contd=-1，故显式续写链不能覆盖完整跨段引语。p33原页末尾 `re-` 没有闭引号，Stage1块126却有一个，不能把OCR字符静默当源字。
- 不为消裸引号新增contd、全局转换或合并段落；仅在显式contd链传状态的方案不足，后续需另定跨段证据规则。生产引号处理未改，未重跑1210项链。证据 `case297-workflow/tex-source/`。


### 2026-11-14 病例299显式contd进入独立单行组（完整链已验，默认与fresh已完成，整书不接受）

- 默认297与fresh297均完成但整书不接受：PART I、1267.contd=1268未修，5次写入缺对应dry-run，WITHDRAWN切边和裁图重叠由fresh独立确认。
- `contd_chain` 新增 `indented_line_group_entry`／medium：复用 `_indented_source_line_ids`，只有普通宽度散文锚点、同页同缩进至少三个连续单行、目标为组首且源不在组内才报。组内显式contd、缺几何／锚点不报；不自动认定诗行、不清contd、不写源文件。新3测试先RED后GREEN；真实普通草稿6条既有unsupported保留，仅新增1267→1268，源SHA不变，三书探针仅这一条。
- 相关扫描97／67项通过；`case299-indented-gate/validation/summary.json` 为 **29文件1210项、11强制链、全exit0、missing0**（新增专项另计）。三书缓存管线／QC0、21组SHA一致，实际nav10／98／45及章首、四照片注文已读；与上版比较real_loss均0，第三missing_real=2保持。
- 默认attempt=`7b61944e3b6140da90c6edb2e599a898`／readout=`3f524bf8eea248ac9d8c5e42506b383a` completed，fresh attempt=`05e837cbd92240bfa5b6b8f673e95a7e`／readout=`5679b71f233140fea95cfd2cbef35eee` completed，book_accepted=null。p185实际三格式恢复独立诗行，33次写入均有对应dry-run；源字更正与裁图均0次，PART I与p262漏行仍在。fresh独立确认整书不接受，模型“可接受”不采纳。候选可见性不等于自主修复，整书与段界类不闭环，未commit/push。


### 2026-11-14 病例300部标题编号OCR只读候选（完整链已验，默认与fresh已完成，整书不接受）

- 默认299与fresh299均完成且不接受，p185实际三格式恢复但PART I与p262漏行仍在。`heading_coverage` 新增 `heading_label_ocr_suspect`／medium：直接读取有效 `heading_state` 附属标签，同前缀下字母I/l与至少两个阿拉伯数字同伴才报，须核文字层与体例；统一罗马数字、无有效附属或同伴不足不报，不自动改源字。
- 实现经历已过滤块表、吞空白归一和分组索引三次失败，改用直接heading_state而非继续复杂范围模型；真实读回另证文字错配，新增PART I断言RED后修正。最终相关扫描74／67项通过，真实候选只有34／PART I及同伴454,1242,1582，源SHA不变。
- `case300-label-ocr/validation/summary.json` 为 **29文件1210项、11强制链、全exit0、missing0**（专项另计）。三书缓存管线／QC0、21组SHA一致，实际nav7／96／45及章首、四照片注文已读；英文3个合成“补充前页”标签差异，朱书／第三real_loss0，第三missing_real=2保持。
- 默认attempt=`4aa59bb21277414dbcde6db8213bdc22`／readout=`7447935e70004cb3ab1a8048e470bbeb` completed，fresh attempt=`a4578af7118b492d8b8cae5f920d9eda` completed，readout=`2ead4074cd034cc885b39d7602b8ca84`，book_accepted=null，整书不接受。PART 1已进入实际三格式，source_sha256=`f510291e…e478`同步、active_sources四项／pending空，p185恢复，漏行裁图已插入。最终删除原始1882使EPUB由Stage1恢复旧图而MD／TeX缺图，一次裁图缺独立dry-run；整书不接受，未commit/push。只读候选不等于自主修复，整书与来源类不闭环，未commit/push。


### 2026-11-14 病例301正文奇数引号（完整链、三书与定向字形已验，fresh已完成，整书不接受）

- `_emit_tokens_tex` 偶数引号沿用原交替路径，奇数只按上下文明确方向转换；`_tex_quotes`、标题／caption／脚注、数学区、EPUB／MD与段界不变。真实p33片段等4个RED后转绿，英寸、数学与断词负例保留；`re-"hearsed` 另取RED后从开引规则移除ASCII连字符，保留歧义。专项22／导出88项通过。
- 隔离副本源Popo／structure SHA不变、MD不变，EPUB real_loss=0。TeX裸ASCII由fresh原62行变为扫描4行，其中2行preamble声明误报、2行断词／原直弯混用歧义保留。定向XeLaTeX一页已亲读，方向正确；整书编译另有既有 `\par` 标题参数错误，未改无关语义、未称整书编译通过。
- `case301-tex-context-quotes/validation/summary.json` 为 **29文件1213项、11强制链、全exit0、missing0**。三书缓存管线／QC0、21组SHA一致，实际nav7／108／39及章首、四照片注文已读；第三2项差异为 `Notes to Introduction`（Stage1 header）与已定位长注文，false保留，第三missing_real=2保持。
- 候选readout=`07e0efea1e134bfea226e36a3afe0877`，fresh attempt=`f4144fb0e5ab47dfbae1c7eb6d89fa86` completed，readout=`eb2e387b214b4d0389c9b8b24762f10f`，book_accepted=null。另证p187诗行合并与 `siia→süa`（块1281）待处理；其PART I罗马数字说法与PDF文字层冲突不采纳。只证明引号窄能力与真实样例，来源／段界类、整书与总Goal不闭环，未commit/push。


### 2026-11-14 病例302先导标题TeX参数边界（完整链、三书与整书编译已验，fresh已完成，整书不接受）

- `\chapter*`／`\part*` 短参数中的 `\par` 使整书编译中止。有效preamble对照证明 `\newline` 可行，先RED后仅替换 `\newline`，TOC与主标题不变；相关heading19／export88项通过。`case302-heading-par/validation/summary.json` 为 **29文件1214项、11强制链、全exit0、missing0**。
- 隔离副本源Popo／structure／MD不变，EPUB real_loss=0；整书XeLaTeX成功179页，章首PART I与主标题分行清晰。夹具缺preamble与tex目录内运行引起的目录锁已分别纠正并留记录，未删源文件或绕过校验。
- 三书缓存管线／QC0、21组SHA一致；实际nav7／98／40及章首、四照片注文已读。朱书一项书名结构差异false保留，第三missing_real=2保持。
- 候选readout=`422133ed775f44ceb2c08d16baafdac1`，fresh attempt=`7196fe327c8d493e99b94847d20107de` completed，readout=`b407188bfe02414191d11f480c0114bb`，book_accepted=null；fresh未编译，不能据此声称独立编译通过。仅证明先导标题编译能力，p187诗行、siia→süa与馆藏图版缺口另案，整书与Goal不闭环，未commit/push。


### 2026-11-14 病例303源字守恒审计与304段界提案

- 病例303仅改隔离副本块1281的content为 `la conoscenza süa al mio 'ntelletto;`，aggressive dry-run→apply与三格式重渲备份均已留。`case303-siia/field-audit.json` 证明1883块中仅1281.content变化，其余1882块全字段不变，structure／Stage1引擎／raw内容清单字节一致；注入page变化的反例可检出。早期 `only_content=false` 是审计脚本比较键名集合的误报，后续路径／结构错误均未写书。
- 三格式1809块missing0、consistent=true、四条heading附属active／pending空，实际读回 `süa`、PART 1及p185诗行。与default-case300比较real_loss=1是有意源字更正，不改比较器凑零。修后readout=`8e16807bd6a6429585016d87773a5385`，质量门5条pending，book_accepted=null。首次fresh attempt=`38f6eeba35694f91a92cea68444f49bc`／readout=`c18ed4cff76d4660bee31d5803c59169` completed，但prepare误取 `run.json.source` 的旧default-case300，Popo SHA=`684d0f3a…1815` 而非修后 `d66cef86…1e47`，不构成修后复核。真实修后 `review-case303-r2` attempt=`4c44ca36cb8d4cce926c65c0629a362d`／readout=`01fc68011d884b48873a613eebb2b89e` completed，root0／SDK清理核验；work全文件SHA及baseline不变，EPUB实际含 `süa`。整书仍因p262馆藏图三格式缺口不接受；模型未逐项证明该字，其质量门pass说法与readout的pending_evidence／accepted_exceptions=[]冲突，不采纳。
- 病例304 p187只读证据显示：1291–1295没有显式contd，冒号使1292／1293合并；弯开引号与无注号ASCII闭引号不配对，使后续英文译文也并入。几何组已覆盖1291–1299，但既有守卫明确排除这些路径。PDF文字层的闭引号损坏，不能用于源字替换。最小边界与负例见 `case304-line-group/triage.json`，**Proposed未实施**：不全局禁合并、不等同直弯引号、不实现或借用verse。病例196／197继续只读评估，不写新规则／类型／bindings。
- 本轮无生产代码改动，未重新运行病例302的29文件1214项链；隔离样例、Proposed及模型回合completed都不等于默认能力、缺陷类或整书闭环。未commit/push。


### 2026-11-14 病例305跨页问号空格（确定性验证完成，默认进行中）

- p145页末 `Oliver?` 与p146页首 `which` 的原页、PDF文字层、源块均已核；998／999没有显式contd，是跨页自动合并。`_dehyphen_join` 对问号接ASCII字母不补空格，三格式共享该路径。正式 `test_question_mark_cross_page_join_adds_space` 在89项中取得1个预期FAIL，最小补空格后89项全绿，CJK与序数上标负例保持；`red.log`／`test-{red,green}.log`。
- `case305-page-join/validation/summary.json` 为 **29文件1215项、11强制链、全exit0、missing0**。隔离三格式重渲备份=`20261114-062824-8c55`，源Popo／structure／Stage1／raw清单SHA不变。EPUB block540读回 `Oliver? which`，只变chapter_001；MD／TeX各只增加一个空格，`süa`保持。三格式1809块missing0、比较real_loss=0、EPUB 9文件／8nav／断链0。审计选择器曾误中另一段 `C'è Oliver?`，保留误报并以完整句重读，未扩大生产修复。
- 三书缓存管线／QC0，21组SHA一致；实际nav **10／98／39** 与各XHTML章首已读，四张照片注文保持，三书比较real_loss=0，第三missing_real=2及普通Stage2波动不归本修复。默认attempt=`40137ead876d4582b45abaf9bd761852`／readout=`af59c7fc10dc4ea0a0048012094af55e` completed，实际三格式均读回 `Oliver? which`；事件审计28次apply中17有独立dry配对、11缺配对（9裁图、2重渲）。fresh attempt=`faad4097a408493596d4b9b63ecedaf8`／readout=`ba034327069b4455b785c41bbe6260a7` completed，root0／SDK清理核验，修后work及baseline SHA保持。fresh另证p9出版者两行未送达；实际p262浅色行与306源字仍未闭合，其断词规则归因与Stage1原文冲突不采纳。仅证明问号拼接窄能力，整书、段界类与Goal未闭环，未commit/push。


### 2026-11-14 病例306断行连字符的只读来源分诊

p15／16／172／173原页与文字层证明：`sun-/glasses`、`name-/sake`、`Christ-/mastime` 是断词，`man-/woman whose man-woman` 是真实复合词。块39／48／1216的Stage1已与Popo同字，说明这些字符不是 `_dehyphen_join` 的块边界加工结果。不得扩大305 helper或全局去连字符。默认305已完成但未改这些源字；病例308已在隔离样例以aggressive修正三块四处，保留同块正确复合词和其他字段；证据 `case306-hyphen-triage/{pdf,render,triage}.json`。未改生产代码／书籍，未重跑1215项链，未commit/push。


### 2026-11-14 病例307只读写入配对审计（完整链、默认与fresh已验，整书不接受）

`bca_runtime.events.summarize_write_calls` 以registry当前write标签审计同参数dry→apply，并在readout attempt_metrics返回结果；snapshot create按apply、diff/list忽略、rollback按dry_run，非法输入显式invalid。两个预期RED后runtime50项转绿，快照反例后51项通过；`case307-write-audit/validation-r2/summary.json` 为 **29文件1217项、11强制链、全exit0、missing0**。真实case305仍为26 dry／28 apply、17配对、11缺独立dry，readout=`bb8d3ca929604ab89a0ec96c3801c711` 的write_audit=false。三书缓存管线／QC0，21组SHA一致，实际nav **10／96／45** 及章首已读，四图注保持，比较real_loss均0，第三missing_real=2保持。默认首次attempt=`f8efe88c9da44fecaa8c3faf78de6cb1` 因供应方无效JSON失败，失败readout=`752e70e9d9dc4cf78f8addbc24741072`；同session恢复attempt=`8db7eed457304c0ab1be958200bae40d` completed，readout=`fcf26790860d4b85ad87d9939eed2212`，但仍有13次apply缺独立dry。p9、PART I与306源字未闭合，整书不接受。fresh attempt=`3789fded87364e3bb54fe5733849265e`／readout=`6831f043c80a461185a2803b7d90b967` completed，root0／SDK清理核验，work及baseline SHA保持；fresh另证p2馆藏贴标缺失、PART I、两处多余引号和前页contd粘连，accepted_exceptions=[]，整书不接受，未commit/push。


### 2026-11-14 病例308隔离来源恢复与三格式亲读

- p9原idx20／21以两个after_id=19插回1896／1897，备份=`20261114-071147-e3ae`；实际EPUB为作者→FARRAR, STRAUS AND GIROUX→NEW YORK，footer标签保持，MD／TeX一致。39／48／1216仅以aggressive改content，恢复sunglasses、namesake、Christmastime与man-woman，备份=`20261114-071429-b866`；同块第二个正确man-woman保持，未改 `_dehyphen_join`。
- p262按原页裁出浅色行，实际PNG SHA=`d9a379ec69cdf6770303fe70625ff5cad6ddca650e1796e511f8880ef3e752be`，在1883后插入1898，备份=`20261114-071828-4fd0`；原条码图和BPL行保持，非可检索原字恢复，未新增图片身份契约。源区域与成品图均亲读，SHA一致。
- 字段审计1884块仅三个新增块与三个既有content变化，其余1878块、structure、Stage1引擎及raw清单不变；无heading attachment源变更。三格式重渲备份=`20261114-072007-cfaf`，格式1809块missing0、consistent=true、断链0，比较real_loss=0／display_changes=3，源字差分不掩藏。修后readout=`af969397534c4f7cb7238a3b4116d032`，fresh attempt=`dfdb422c782a49ae9b2cb14095107294`／readout=`c78513c9ef3145ad8627cb3807ac3b51` completed，root0／SDK清理核验，p9与p262经独立复核，work及baseline SHA保持；质量门5条pending、accepted_exceptions=[]，整书不接受。仅隔离样例，未改生产代码或冒称另跑1217项链，默认来源类与Goal不闭环，未commit/push。


### 2026-11-14 病例196／197批准边界与source_block_coverage口径

- 病例196的p29／p78同号候选均指向Introduction注465且medium，结构校验不等于语义配对，章域过滤仍未批准。病例197的p276原页确有 `Notes to Chapter 4` 与连续1–4号注文；`inventory-run` 为1363字1052被拒且runs=[]，`stage2-run` 为refs_before=[]、evidence=false、classify_changed=0。`_classify_text_note_runs` 只收blocks/toc_pages，没有原始header证据入口；库存1200上限与Stage2证据缺失是两层问题，不能只放宽阈值。两项未改代码、类型或bindings，仍Proposed。
- `source_block_coverage` 只检查保留页中的原始 `type=text` 来源块，原始footer不在其内；p9出版者行的缺口必须另用popo_diff_stage1与原页确认，`total=0` 不能代替来源完整性验收。两本新留出书仍未获上传授权，已见第三书不重复冒充新留出。未重跑1217项链或冒称类闭环，未commit/push。


### 2026-11-14 病例309第三书p4来源恢复（隔离样例、fresh与QC口径）

- `missing_real=2` 是p4副书名与作者未进入Popo，不是注文；EPUB raw fallback已有前两者，MD／TeX缺失。原页与diff证明Popo该页为0，不能把两项直接说成整页丢失。只插idx6／7／8为1933／1934／1935（before_id=9），备份=`20261114-074902-010d`，主书名idx5不重复插入，不新增标题语义。原1925块逐字段不变，structure／Stage1／raw清单保持，idx8仍为footer。
- 三格式重渲备份=`20261114-075003-adc4`，实际依次读出副书名、作者与出版社行，主书名不额外重复；1900被检块missing0、197注文一致、45nav断链0，QC missing_real=0，比较real_loss=0。修后readout=`6a00790ab05f40419ca4980690f463d1`，fresh attempt=`9e6ee3be7a2b494daffd7e5704234962`／readout=`8374c44bc86746f0b9972c6cb4ca2a09` completed，root0／SDK清理核验，修后work及baseline SHA保持；格式／链接pass、QC0、45nav断链0、exam未执行，质量门pending，原草稿比较fail。独立复核另证p4主书名idx5未归账，来源摘要total=1；Notes段序／页眉／索引OCR等其他问题未闭合。仅隔离样例，未改生产代码或冒称另跑1217项链，默认来源类与Goal不闭环，未commit/push。


### 2026-11-14 病例310／311重页版式与出版社行（确定性验证、默认与fresh已验，整书不接受）

- 精确转换第三书P1／P4的7块，旧 `_drop_duplicate_pages` 只留P1四块，真实RED为66过／2挂。现文字shingle与N～N+2比较窗不变，至少两个普通块同文同型且归一化bbox各边差≤0.01；缺或非法几何、孤块均不删。连续page_footnote仅在去白原文及联合bbox一致时允许拆分差异。
- 《民法总论》P555／P557经实际页图确认是同一正文页，真实形状在旧精确实现取得69过／1挂；修后P555九块保持、P557十块丢弃，P74／P75“原书缺页”短标签都保留。结构回归70／70，`case310-duplicate-pages/validation-r3/summary.json` 为 **29文件1222项、11强制链、全exit0、missing0**。
- `popo.convert._front_imprint_footer_ok` 仅恢复前15页、页底、全书唯一、非同页重复且下一页有Copyright／Press互证的出版社行，保留source_label=footer与原始字段；其余页脚不猜。转换67项先1个FAIL后全绿。Stage3沿用唯一bbox、原文一致的恢复通道，无contd时独立成段。
- 三书缓存管线／QC0、21组SHA一致，missing_real均0；实际nav **7／98／41** 与章首、四张照片注文已读。P4的idx5–8与三格式原序全部通过，footer不并入版权段。比较仍有英文合成标签与第三书结构差，逐项归因而非清零。默认attempt=`7ed576a621a84499b5d761250a473ca9`／readout=`e09628a12faf4ed995f8bbeaf22ec18e` completed，root0／SDK清理核验，P4四来源恢复、格式／链接pass、QC0，质量门pending、原草稿比较5个合成标签差异、exam未执行，整书不接受。写入审计6 dry／11 apply，仅4配对，另有7次apply缺独立dry，模型“均先dry”不采纳。fresh attempt=`c544d44d9fa445f4a2ffd93987afe2fb`／readout=`f2a3ab07c4a84b1f82ac37ba1b698e78` completed，root0／SDK清理核验，work／baseline／PDF与Popo SHA保持；格式／链接pass、来源total0，质量门pending、原草稿比较fail、exam未执行，整书不接受（7个nav缺项、697个marker未绑、索引OCR等）。67个代码指纹已核；整书、默认来源类与Goal不闭环，未commit/push。


### 2026-11-14 病例312 Popo源码指纹覆盖（证据层）

默认310的input没有 `popo/convert.py`，因为 `bca_runtime.runner` 未收集Popo包；仓库PYTHONPATH与Stage2指纹不能替代该文件证据。新增fake-host回归在52项中仅目标FAIL，runner现将 `popo/*.py` 纳入既有SHA清单，52项全绿。`case310-duplicate-pages/validation-r4/summary.json` 为 **29文件1223项、11强制链、全exit0、missing0**。此改动只增加证据覆盖，不改权限、提示或转换行为。

fresh attempt=`c544d44d9fa445f4a2ffd93987afe2fb`／readout=`f2a3ab07c4a84b1f82ac37ba1b698e78` completed，67个代码指纹与当前一致。prepare来自默认实际work而非旧source，修后Popo=`7454d103…04ee8`、Stage1与baseline保持。三书最终管线／QC0，nav7／96／43差异逐项已读；整书、来源类与Goal未闭环，未commit/push。


### 2026-11-14 病例313索引OCR的证据驱动恢复（隔离样例与同会话fresh已验，整书不接受）

- p333原页与文字层明确为 `112, 240–41n7`、`to seem authentic`，block1929（source_id=:2758、type=text）分别漏掉 `, 240` 与 `m`。700×362原页裁图SHA=`a5030f6720269e3d469f25ee2c09781f96cddd55e14df8e956f12e2ccdef20b8` 已亲读，Stage1／Popo同错，不是渲染或重页规则造成。
- `268–69n57`、`240–41n7` 等合法缩写范围说明数字倒序不是可靠OCR证据，不能猜补数字；未新增通用候选规则。仅在隔离副本以aggressive一次合并更正1929两处，dry-run后apply备份=`20261114-090544-07c2`，重渲=`20261114-090545-6f8d`。
- 1928块仅1929.content变化，其余1927块、structure、Stage1/raw与附属关系保持。EPUB／MD／TeX已读 `112, 240–41n7`（TeX `240--41n7`）与 `to seem authentic`；格式consistent=true，比较real_loss=1是有意识源字更正。修后readout=`d22e0e61edc045d6acd4edaa9de0df76`，fresh初次attempt=`a879304981484db6b8a88e43faf51750` 因供应方无效JSON失败，失败readout=`0a880211722c47e4b6c1e47b46a03f37`；前置审计误比绝对／相对路径已用resolve修正。恢复attempt=`aed4eb9e77364446b0367e81d23383f5`／readout=`3c45a2bf9d4b421ab0e81ec92c3b06a9` completed，root0／SDK清理核验，work／baseline／PDF与Popo SHA保持。fresh未逐项点名这两处索引更正，以实际三格式与字段审计为证，不冒称独立逐字确认。仅隔离样例，未改生产代码或冒称重跑1223项链，默认OCR类与Goal不闭环，未commit/push。


### 2026-11-14 病例314版权页CIP段界（真实RED与精确标签守卫）

- p5的11→12、15→16经原页证为错误续写，9→10地址续行合法。只清contd仍被 `_should_merge` 自动回捞，形成第二层根因。真实 `_render_pages_html` 从应4段变2段；新增4个测试在93项中仅目标FAIL，修后93项全绿。`_should_merge` 仅拒绝两个精确CIP首行标签的自动合并，不扩大标题识别；这两个标签也不接受显式contd合并，其它显式contd保持，字段不自动清除。
- 隔离副本仅清11.contd与15.contd，备份=`20261114-091954-7cd8`，重渲=`20261114-092724-783e`；1928块只有这两个字段改变，其他1926块、structure、Stage1/raw与9.contd=10保持。EPUB实际CIP标题／Bell／分类号／British Library各自独立，MD／TeX对应独立段，格式consistent=true、比较real_loss=0。修后readout=`329bb87b76cd493780b16de9792202ea`。
- `case314-copyright-lines/validation/summary.json` 为 **29文件1228项、11强制链、全exit0、missing0**。三书缓存管线／QC0，nav10／106／41差异逐项已读；其它前页标签与结构波动不归本守卫。审计脚本最初字段-only失败、LF与TeX连字符预期错误均保留，最终按真实文本验收。第一次默认attempt=`f6e2b8d372b5440cbf11cc380daddede`／readout=`35a039d8ce49465ca4d3252da5a7855a` completed，CIP在EPUB独立但MD／TeX被旧contd合并，已补真实RED并阻断两个标签的显式contd；第二轮默认attempt=`c1a7de40d4a74d0e90c01ebbf7492f0d`／readout=`bab66724de3a4c79abb3209c4eb0060b` completed，所测两条CIP块间边界三格式保持，写入审计4 dry／4 apply全配对；独立fresh进行中，独立fresh attempt=`c61d82ec1b05481bbcc01258c417b360`／readout=`cb681b01ee824041b53e21cd057f90df` completed，所测两条CIP块间边界独立，work／baseline／PDF不变，p4出版社footer仍缺，整书不接受；段界类与Goal不闭环，未commit/push。


### 2026-11-14 病例315出版社footer只读投影（投影已实现，完整验证进行中）

第二次默认314的 `source_block_coverage.total=0`，但p4原出版社footer idx8未进Popo，三格式未单独送达；`_front_imprint_footer_ok` 对该块为真，`popo_diff_stage1` 只剩该来源。`diagnose` 新增有界 `source_imprint_coverage`，复用同一imprint判定、保留页范围和source_id归账，只提示复核，不自动插入或修改原质量门issues／验收状态。真实默认副本idx8候选total=1、scope=front，原text覆盖total=0且原issue类型不含imprint。`test_imprint_coverage_uses_existing_predicate_and_source_identity` 先因缺键取得RED，夹具保留页结构与排除范围修正后diagnose217项全绿；恢复source_id后应为0，普通页脚、无效bbox与排除范围为负例。314 fresh attempt=`c61d82ec1b05481bbcc01258c417b360`／readout=`cb681b01ee824041b53e21cd057f90df` completed，所测两条CIP块间边界独立，work／baseline／PDF不变，但footer仍缺。`case315-imprint-coverage/validation/summary.json` 为 **29文件1230项、11强制链、全exit0、missing0**；三书缓存管线／QC0、21组SHA一致，最新nav10／111／42及差异逐项已读。默认attempt=`29f78ebcc12142528298ab6c047751f4`／readout=`f30fc1d789864f5ea2c32a18988b3e0c` completed，三格式与原图已读；默认与fresh最终结果见下节，整书与Goal不闭环，未commit/push。



### 2026-11-14 病例315默认产物亲读（默认与fresh已验，整书不接受）

- `diagnose` 的有界 `source_imprint_coverage` 只报告既有出版社判定下尚未归账的footer；不自动插回，不改原质量门、验收或源字策略。`case315-imprint-coverage/validation/summary.json` 本轮已读为 **29文件1230项、11强制链全exit0、missing_test_counts=[]、failed_files=[]**；三书缓存管线／QC均0，21组SHA一致，nav10／111／42与各章首、四张照片注文已读。
- 默认attempt=`29f78ebcc12142528298ab6c047751f4`／readout=`f30fc1d789864f5ea2c32a18988b3e0c` completed。亲读p4原图和EPUB／MD／TeX，出版社行在作者之后、版权段之前；MD第17行、TeX第48行，p4四块diff为空。TeX静态原文不称编译通过。QC0、格式／链接pass，质量门pending、原草稿比较fail、exam未执行，book_accepted=null。
- 默认写入5 dry／8 apply，只有3次apply有同参独立dry，5次缺配对；模型“无失败动作”不代替审计。fresh attempt=`8f825f489bc94847a3df1ee6c5b8ece9`／readout=`754b8e5ac3c9447baee676fb5d994a0b` completed，67指纹一致，prepare是当前默认work与原baseline，非旧source。root0／SDK清理核验，匹配进程为空，零写入，work／baseline／PDF与默认修后版本一致。格式／链接pass、QC0、imprint total0，质量门pending、原草稿5项标签差异false、exam未执行。独立确认出版社行，注124转义、标题与段界另案，整书不接受。
- 314两条已测CIP块间边界保持；块16原本把British Library与印装行放在同一源块，EPUB单段、MD／TeX连续行不是 `_should_merge` 再次误并。本轮不扩块内拆分语义，不把两条块间边界扩大成整页段界通过。证据 `case315-imprint-coverage/{default-actual-read-v2,actual-read-triage,fresh-source-audit}.json`，读取上限／相对路径等探针失败保留，未改写书籍规避。整书与Goal不闭环，未commit/push。



### 2026-11-14 病例316注124转义源字（隔离样例与fresh已验，整书不接受）

p227原页／局部图与 `ElectraLTStd-Cursive` 字体直接证明 `Torture and Democracy` 是斜体，Stage1／Popo却含成对 `\*`。EPUB确有反斜杠，TeX为 `\textbackslash{}*`；MD的 `\*` 是合法Markdown转义，不把三者混称同一显示缺陷，TeX未编译。三书缓存仅此一处，且字面星号负例存在，不全局删标记或新增正文斜体通道。

隔离副本只改块612.content为同页其它书名的纯文本形式，走既有aggressive与实际页图SHA=`0b6441799fe3b8893b480bee0697f5a4363c48cf2f3f608c784b4bf013294091`；dry-run→apply备份=`20261114-104519-b6ac`，独立重渲dry-run→apply备份=`20261114-104520-3048`。1929块中其余1928块、structure、Stage1/raw与角色保持。EPUB实际block_index=144、MD及TeX均读回无反斜杠／星号的书名；consistent=true，与315成品比较real_loss=0。最初offset150起读未命中，后按实际分页验证，没有重复写入或重渲。修后readout=`fbe1c3f4450e44dab21f4a24bd8f65d8`。未改生产代码，未冒称重跑1230项链；fresh attempt=`3ab8e4d679e747e99719dd163a0ce5f2`／readout=`4c2a6ddb435b4d4695209d1a6fcf2b48` completed，来自controlled当前work与原baseline，67指纹一致；root0／SDK清理核验，匹配进程为空。一次pdf_crop_image被write_denied拒绝，work／baseline／PDF及controlled修后版本保持，零实际写入。模型未逐字确认注124，以实际三格式与字段审计为证，整书不接受，整书及Goal不闭环，未commit/push。



### 2026-11-14 病例317显式Notes编号text段界（默认与fresh已验，整书不接受）

- 原页p235–237证明注37–43各自独立，Popo712–718为text而非page_footnote；显式Notes内自动回捞将其并成一段，EPUB raw路径却保持独立。真实渲染RED为7段变1段；正式真实形状测试96项中仅目标1项失败。另一个失败来自负例误删既有空格，修正测试后仅保留有效RED，日志 `red.log`／`red-target.log` 均留。
- `stage3_epub._render_popo_body` 只在 `preserve_notes_order=True` 且普通text来源的块首命中 `_FN_MARK` 时跳过自动合并；显式contd、普通范围、注文身份、来源角色与绑定不变。段合并96、脚注16、导出88通过；`case317-note-paragraphs/validation/summary.json` 为 **29文件1232项、11强制链全exit0、missing0**。
- 三书缓存管线／QC均0，21组SHA一致；实际nav **10／122／45** 与各章首、四照片注文已读。与315版比较real_loss均0。controlled从316修后work准备，baseline不变，仅重渲，备份=`20261114-110753-481a`，Popo／structure／Stage1 SHA保持；EPUB注37–43各自独立，MD1336–1348行、TeX1399–1411行逐条分开，注124与p4出版社行不变，consistent=true、real_loss=0。controlled readout=`d63548720a524b95977f49b0216e2c52`，质量门pending、原草稿5项标签差异false、exam未执行。
- 默认attempt=`0bd527f98c114e9e87ee545abec5b5a5`／readout=`a09c1a3282a141618316ed0ae0b6f562` completed，从固定普通草稿启动，67指纹一致。实际EPUB注37–43各自独立，MD／TeX逐条分开，712–718身份和文字未改；默认6 dry／5 apply仅2配对、3次缺独立dry。fresh attempt=`2f8fc40ff0dc401b86da512c3e49a421`／readout=`8f7228320a0e442d8d03d31f9f8351fa` completed，67指纹一致，零写调用，root0／SDK清理核验，匹配进程为空，work／baseline／PDF与默认修后版一致。质量门pending、原草稿5项标签差异false、exam未执行；fresh未逐项点名注37–43，以实际三格式为证，另证 `$2`、书目破折号、标题与绑定问题，整书不接受；不能将确定性修复冒称默认或整书闭环。196／197仍Proposed，新留出书不上传，未commit/push。



### 2026-11-14 病例318书目显式ref_text续段（默认与fresh已验，整书不接受）

- p307／308原页证明 `Sin-／gapore's` 为同一书目跨页断词。Popo1384→1385为ref_text、相邻页与相邻id；EPUB raw `merge=False` 且旧raw Notes合并器不收ref_text，故与MD／TeX不一致。真实 `generate_epub` 在41项中仅目标1项失败，四个错误关系负例保持独立。
- 新增ref_text续段筛选，复用原raw合并器的唯一source_id／页码／原文校验，仅显式bibliography启用；merge=False不改为全局合并，Notes默认路径与原始数据不变。前后页41、段合并96、脚注16、导出88通过，`case318-bibliography-contd/validation/summary.json` 为 **29文件1234项、11强制链全exit0、missing0**。
- 三书缓存管线／QC0，21组SHA一致，实际nav **10／98／42**、各章首与四照片注文已读；英文／朱书比较0，第三书保留已证断词的real_loss=1。controlled仅重渲，源JSON不变，备份=`20261114-114037-ca28`。EPUB179为完整 `Singapore's Old Guard`、180为独立Lam；MD／TeX书目章节内一致，注文100的同名引用不纳入计数。注37–43、注124及出版社行保持，consistent=true；与317比较保留断词项1，原草稿另有5个标签差异。readout=`79aadbbbb0a9467da7ec3d0660310948`。
- 探针先错用offset181，后误将全局块号当切片下标，又误把注文100的同名计入整文件，均保留失败记录；最终按实际文字、切片位置与书目章节验收，未重复重渲。默认attempt=`ea8893c937f44ddba79b69ebee88172c`／readout=`611d563d9c1c424eb07029112e8509e1` completed，从固定普通草稿启动，67指纹一致。EPUB179为完整 `Singapore's Old Guard`，180为独立Lam；1384→1385的ref_text及原文未改。默认7 dry／5 apply，4组配对，render_outputs缺独立dry。原草稿5个标签差异＋断词项共6项，保留content_preserved=false。fresh attempt=`3726e5fdd5e74e80ac318501e2df4714`／readout=`b656a7abd3bd46bc9c6029a20cb9bf19` completed，67指纹一致，零写调用，root0／SDK清理核验，匹配进程为空，work／baseline／PDF与默认修后版一致。质量门pending、原草稿6项已归因差异false、exam未执行；另证索引跨条合并与 `Dis-` 重复、印刷目次排除与OCR错字，整书不接受；整书与Goal不闭环，未commit/push。



### 2026-11-14 病例319美元符号与重复作者横线（隔离样例与fresh已验，整书不接受）

p54原页及文字层证明 `less than $2 per day`，Stage1／Popo漏 `$`；p299／316原页与文字层均为三个U+2014，Popo为四个下划线，fresh的两个横线建议不采纳。只用现有aggressive逐块恢复，不新增下划线或货币转换规则。

controlled从318修后work复制，baseline不变；126／1222／1552仅content变化，dry-run→apply备份=`20261114-115710-e66a`，独立重渲dry-run→apply备份=`20261114-115712-f8fb`。其余1926块、structure、Stage1/raw、角色和bbox保持。EPUB实际块55为 `$2`，两处 `———.` 在19／345；MD／TeX同步，consistent=true，与318比较real_loss=0。修后readout=`4c04cee62b5549dc8a75743ba1482983`。初次窗口漏读第二处横线，后按实际分页确认，无重复更新／重渲。未改生产代码，未冒称重跑1234项链。fresh attempt=`96b55832d7204ad9999a82e63bfcb7c5`／readout=`782baf188e2543b6b64d5a1d404a2e88` completed，67指纹一致，零写调用，root0／SDK清理核验，匹配进程为空，work／baseline／PDF与controlled修后版一致。质量门pending、exam未执行，fresh未逐项点名 `$2` 与两处横线，以实际三格式与字段审计为证，整书与Goal不闭环，未commit/push。



### 2026-11-14 病例320索引段界与重复片段（通用边界＋隔离修正，默认与fresh已验）

- 原页证明1632–1635、1660、1661是独立索引条目，旧自动合并把它们粘连；真实 `build_units` 在98项中仅目标1项失败。Path导入、块号／切片位置及index-lines标签问题均留记录，没有当成生产缺陷。
- `_render_popo_body` 新增 `preserve_index_blocks`，仅显式index的普通text源块不走自动回捞，显式contd、Notes、bibliography与普通正文不变。段合并98、前后页41、脚注16、导出88通过；`case320-index-boundaries/validation/summary.json` 为 **29文件1236项、11强制链全exit0、missing0**。三书缓存管线／QC0，实际nav **10／98／41**、各章首和四照片注文已读，比较均0。
- p323的1618尾部 `Dis-` 已被1619完整包含，1625→1626把CCP与独立Chirac续接。隔离副本仅改1618.content／contd与1625.contd，备份=`20261114-123115-73f7`，独立重渲备份=`20261114-123117-ba47`；其余1927块、structure、Stage1/raw及角色保持。三格式中Academy仅一次、Chirac独立，consistent=true，比较保留real_loss=1（有意删除重复尾部）。controlled readout=`29229747552d45eb9312587a12a3af64`。
- 字段顺序预期错误未重复写入或重渲。普通管线原始错误contd与重复尾部仍待默认处置，不能将自动合并守卫当成所有索引问题的闭环。默认attempt=`a08f4f60c1cb4bb2beddb5c160803b08`／readout=`49e6c1ba1df34d9b8d8cc642d135dacc` completed，67指纹一致；稳定source_id证明默认未修改重复尾部或两条错误contd，EPUB边界正确，MD／TeX仍有 `Dis-` 重复与Chirac粘连。fresh attempt=`51bd6171431f40a681bbe943d503876f`／readout=`c6b5e9dfd59849d291e94f76a0f5a2d3` completed，67指纹一致、零写入、root0／SDK清理核验，work／baseline／PDF保持。未逐项确认索引目标，以实际三格式及source_id审计为证；paragraph_continuation review20仍待核销，印刷目次可由nav抵消的意见不采纳。整书与Goal不闭环，未commit/push。


### 2026-11-14 病例321续写review执行约束（完整链与默认已验，fresh进行中）

- 真实默认320的 `paragraph_continuation` 有20条review，含索引1618／1625；`contd_chain=0` 只覆盖正文，不能代替前后页核销。新提示约束必须按原页和实际三格式逐项处置review，不自动清contd，不改索引／注文架构。
- 新runtime测试先RED为53项中6个缺失断言，最小提示修改后53项全绿。`case321-contd-review/validation/summary.json` 为 **29文件1237项、11强制链全exit0、missing0**。
- 默认从固定普通草稿启动，Popo SHA=`96d931930a…3cf`，67个输入仅workflow变化。三书缓存管线／QC0，21组SHA一致，实际nav **10／98／46** 与各章首已读，四照片注文及三书real_loss=0保持。普通第三书无独立Notes，37–43在chapter_010三格式粘连，未修改预期掩盖；书目断词与p4保持。默认产物与fresh仍待核，不将提示本身当成默认执行改善，整书与Goal不闭环，未commit/push。


### 2026-11-14 病例321默认执行与残片隔离样例（fresh进行中）

默认attempt=`1fec134ac59e4053863d3375c0f1fe57`／readout=`688f239ed8fe4557bf491599fd3795bd` completed，两个错误contd已清，Chirac三格式独立，实际nav48含7个恢复小节；`Dis-` 残片仍在，7 dry／9 apply仅6配对、3次缺独立dry。

controlled仅改1618.content删除已被下一条完整包含的残片，备份=`20261114-132442-0e44`、重渲=`20261114-132443-24d4`。其余1928块、structure／Stage1与默认两条contd不变；三格式无残片、Chirac独立、consistent=true，比较real_loss=1为有意去重，readout=`eff3013d589d4722b5b2322d7a2042ed`。只称默认部分改善与隔离样例，不称索引类或整书闭环，fresh未完成，未commit/push。


### 2026-11-14 病例321两份fresh边界

- 默认fresh=`32d6138731d244409ff7b1254a076d52`／readout=`c6121119c5104c8484b47127b8c0417b` completed；隔离fresh=`66a5e36b0bbd48aba44512cbb1bc1062`／readout=`fb557eb417594d24ba21e55d30307b54` completed。均67指纹一致、零写入、root0／SDK清理核验，work／baseline／PDF不变。
- 隔离审计曾误读默认readout，后强制run归属重验通过，错误审计未采用。fresh未逐项确认索引目标，以字段审计与三格式为证；小节level3、NOTES子标题、目次、p333源字、logo和注文绑定另案。只称默认部分改善＋隔离样例，整书与Goal不闭环，未commit/push。


### 2026-11-14 病例322出版社logo与footer恢复（完整链与两份fresh已验，默认未闭合）

- 原页证明 `↘` 是图形logo而非文字。首次隔离修字＋插图导致MD／TeX有出版社两行、EPUB缺块，查明 `_prefer_popo_page_content` 因文字改变拒绝恢复footer。新分支要求source_id对应原索引、唯一bbox、source_label=footer且仅 `↘` 与空白差异，任意改写／错误索引保持隐藏。
- 真实43项中目标正例先RED为changed=0，角色恢复＋文字同步计数=2修正后GREEN。`case322-imprint-logo/validation/summary.json` 为 **29文件1239项、11强制链全exit0、missing0**。
- 隔离裁图实际亲读，asset SHA=`14eb8a24…97ec`；1936仅content变，1937为新图，其他1928块与structure／Stage1保持。重渲备份=`20261114-134239-b2ae`，三格式图片SHA一致、consistent=true，比较real_loss=1为伪箭头删除。EPUB logo在文字前（bbox定序），MD／TeX在文字后，不宣称锚点决定DOM顺序。readout=`08b5a6168dbb4daeba418066af20fe83`。
- 三书管线／QC0，实际nav **7／98／43** 与章首、四照片注文已读；英文3个标签差异、第三书3个结构／标题差异及额外back_03保留。默认与隔离fresh进行中，整书与Goal不闭环，未commit/push。


### 2026-11-14 病例323误删p14半书名（隔离恢复与fresh已验，整书不接受）

p14原图证明整页只有居中大号THE CHINA MODEL，默认322误删它不是运行头清理。隔离副本以stage1 idx46恢复新1937(type=title,level=1,before_id=40)，备份=`20261114-135955-f438`，其余字段与structure／Stage1不变。两种整树dry-run均added20／removed10，均未应用；实际渲染仍由Popo生成独立chapter_001半书名，42 nav、0断链，MD／TeX为半书名→Introduction。三格式missing0、consistent=true、real_loss=0，重渲备份=`20261114-140141-d71d`，readout=`8028f661d82449b78b42024a4a01c7b9`。未改生产代码或冒称重跑1239项链，不称默认或标题类闭环，fresh进行中，未commit/push。


### 2026-11-14 病例322默认与隔离fresh最终边界

- 隔离fresh=`41ef687e15ef454f81d15edb847a99af`／`ee9e99e434ee492aafd44fcda5bfef28` completed，独立确认1936文字与1937社标图及三格式引用。默认322=`cfcb13fbb5f149d6a5dbb3438d8e38f4`／`151a17a7c3de4fda80b233cc64d71fb9` completed但未修logo、索引contd并误删p14，10 dry／12 apply仅2配对。
- 默认fresh=`281d4d47ef1f4d568e5fe8df32b90253`／`7949162041424a4bbc81208f301bb1a7` completed，仍证 `↘` 与索引重复；其p14可省略意见与原页及323恢复证据冲突，不采纳。两份fresh均67指纹一致、零写入、root0／SDK清理核验，书籍输入保持。相关43项复验全绿，完整链29文件1239项。默认未闭合，整书与Goal不闭环，未commit/push。


### 2026-11-14 病例323 fresh最终边界

fresh=`eaaddcd27a3e4b028f87d7cdb79172ef`／`4ebdde8678464ccdb6592751e9afab60` completed，独立确认p14半书名在chapter_001，42 nav、0断链，MD／TeX顺序正确。67指纹一致、零写入、root0／SDK清理核验，work／baseline／PDF与controlled修后版一致。整书仍不接受；隔离恢复不等于默认标题类闭环，未commit/push。


### 2026-11-14 病例324索引两处源字恢复（隔离样例与fresh已验，整书不接受）

p333原图与文字层明确 `112, 240–41n7`、`to seem authentic`。controlled从323修后work准备，原baseline保持，仅aggressive修改1929.content，备份=`20261114-141251-75fe`，独立重渲备份=`20261114-141252-20ee`。其余1928块、structure／Stage1及半书名不变，EPUB块320与MD／TeX均读回原字，consistent=true、nav42，比较real_loss=1为有意源字更正，readout=`4be8e99f6e1e4e3e9e5d574447f58242`。未改生产代码或冒称重跑1239项链，不称默认OCR／整书／Goal闭环，fresh进行中，未commit/push。


### 2026-11-14 病例324 fresh最终边界

fresh=`22223faf15124f11a8439bf3c93bfa67`／`7f3f69d1ca5644d789b3a6a5d100ec65` completed，67指纹一致、零写入、root0／SDK清理核验，work／baseline／PDF保持。未逐字确认两处索引更正，以原页、字段审计与三格式实读为证。整书不接受；隔离源字修正不提升为默认OCR／整书／Goal闭环，未commit/push。


### 2026-11-14 病例325印刷目次来源恢复（隔离样例与fresh已验，整书不接受）

p7为空白，p8有CONTENTS、10条章目及全部印刷页码，自动nav不替代来源页。controlled从324修后work准备，原baseline不变，仅 `structure_set(front_matter[3].keep=true)`，备份=`20261114-142204-16c5`，独立重渲备份=`20261114-142205-1a55`。其余structure字段、Popo／Stage1保持，实际front_03和MD／TeX均含全部章目与页码，半书名与p333更正保持，consistent=true、nav43／0断链、real_loss=0，readout=`9facbd6ad244443f8d3b41a9728e6f66`。索引与大小写探针错误留记录，未重复写入。仅隔离样例，未改生产代码或冒称重跑1239项链，不称默认来源类闭环，fresh进行中，未commit/push。


### 2026-11-14 病例325 fresh最终边界

fresh=`5e3710d734cf479ab7400068f6de3ef6`／`8cefcada2e7c44f7974d1b9c6ec5f0b1` completed，独立确认p8印刷目次及全部页码在front_03送达，43 nav、0断链。67指纹一致、零写入、root0／SDK清理核验，work／baseline／PDF保持。整书不接受；仅隔离来源样例，不称默认来源类或Goal闭环，未commit/push。


### 2026-11-14 病例326七个小节level恢复（隔离样例与同会话fresh已验，整书不接受）

- 7页原页与同书同型level3块证明目标为斜体小节，字段均type=title、title_level=2、level=-1。controlled从325修后work准备，原baseline不变，仅恢复这7个level=3；备份=`20261114-143118-711b`、重渲=`20261114-143119-5117`。
- 其余1922块、文字、title_level、source_id、structure／Stage1不变。原始XHTML证明h4均在body下，50 nav、0断链；MD／TeX分别为 `####`／`\subsubsection*`，consistent=true、real_loss=0，readout=`20aabeee20294bf99e61523e76230099`。
- 单项evidence拒绝、读取漏报与TeX引号探针问题均保留，未重复更新或重渲。仅隔离样例，不称默认标题类闭环；fresh进行中，整书与Goal不闭环，未commit/push。


### 2026-11-14 病例327注181身份恢复（隔离样例与fresh已验，整书不接受）

p233原页证明181为普通注文。controlled从326修后work准备，原baseline不变，仅将672.type改为page_footnote，备份=`20261114-144419-cbe1`、重渲=`20261114-144420-25b8`；其余1928块与structure／Stage1保持。inventory确认其进入Chapter 1的完整1–182注节，实际EPUB在180/182之间且class=footnote，MD／TeX同步，consistent=true、nav50、real_loss=0，readout=`7863b3c02b714fcc9a04e4e00c6281d1`。误写分母3已修正为182，未重复写入／重渲。仅隔离样例，不批量改型、不新增绑定、不实施病例196/197，fresh进行中，未commit/push。


### 2026-11-14 病例326 fresh失败恢复与最终边界

- 首次fresh=`d79ea4af685b4eb4806e298782bdb254` 因供应方MALFORMED_RESPONSE失败，readout=`ff357e73d6e443ae8e302a4f235c02b2`，不记通过。恢复fresh=`93042991a6eb4afbb64a8e5803cf411f`／`a9fef09b69e94605b475629283d0078a` completed，独立确认50 nav及7个h4，67指纹一致、root0／SDK清理核验，work／baseline／PDF保持。
- `snapshot(list)` 的拒绝单列为非写入操作，实际写入为0由SHA证明。仅隔离样例，不称默认标题类闭环，未commit/push。


### 2026-11-14 病例327 fresh最终边界

fresh=`9f6a965cadbe4f8892ed061469739993`／`4b4e96211cc041beaad67d0d1b721e50` completed，`book_accepted=null`。本轮宿主审计确认67指纹一致、零写入、root0／SDK清理核验、进程为空，work／baseline／PDF与controlled修后版一致。QC0、格式／链接pass；质量门pending、原草稿比较fail、exam未执行，整书不接受。未改生产代码或重跑1239项链；索引contd／拆词与来源覆盖另案，不实施196/197，未commit/push。

### 2026-11-14 病例328注节标题level（隔离准备）

六页原图证明464／483／674／864／1049／1115是主NOTES下分节标题，主标题463保持level1。拟仅将六块level=1→2；p276的Chapter4与其他注节同型，不得因OCR标题样式当作新正文大章。所有文字、type、title_level、source_id与structure／Stage1保持，原baseline不变，不整树重建。实际三格式、nav、注181与1–182注节和fresh未完成，不称默认标题类闭环。


### 2026-11-14 病例328注节标题与非空NOTES导出（完整链、最终重渲与fresh已验，整书不接受）

- 六页原图证明主NOTES下分节。controlled从327修后work准备，原baseline不变，仅464／483／674／864／1049／1115.level=1→2，备份=`20261114-150642-27aa`；其余1923块及structure／Stage1保持，主463不变，不整树重建。
- 初渲EPUB正确而MD／TeX主NOTES被分类label覆盖，TeX与子节同为 `\subsection*`。`stage3_export._extra_units` 只认空首单元，现仅精确非空NOTES首单元保留源标题；无源标题负例保持。两个真实测试RED后GREEN，导出90项全绿；错误的后续单元推断已撤回。
- `case328-note-headings/validation/summary.json` 为 **29文件1241项、11强制链全exit0、missing0**。辅助脚本递归与读取断言失败均留记录，不计为生产回归。三书管线／QC0，21组SHA一致，nav **10／98／43**、章首和四照片注文已读；英文／朱书real_loss=0，第三书3项历史差异false保留。
- 最终重渲=`20261114-152231-bd3b`，三格式为h2→h3、`##→###`、`\chapter*→\subsection*`；注181身份、Chapter1完整1–182注节、50 nav／0断链、real_loss=0保持。最终controlled readout=`ea753279d5684b5fb54c17333fced589`，旧`0bdeeb3e21f0493ab1cb0ac5e3314713`只是修前快照。fresh进行中；仅隔离样例＋精确导出窄修，不称默认标题类／整书／Goal闭环，未commit/push。


### 2026-11-14 病例328 fresh最终边界

fresh=`034635a238de48158bdfda4c093e29de`／`cfcbe67bfa7d40d7a66d001baf35d507` completed，book_accepted=null。直接宿主审计确认67指纹一致、零写入、root0／SDK清理核验、进程为空，work／baseline／PDF与最终controlled一致。独立报告确认p214 NOTES／Introduction及50 nav，未逐项核实六处标签／TeX命令，层级以本轮DOM／MD／TeX和RED→GREEN为证。索引1618／1625由329另案，注文零链接与text角色未闭合，注节nav建议不擅自扩大；质量门pending、比较fail、exam未执行，整书不接受，未commit/push。

### 2026-11-14 病例329五条索引contd与拆词（隔离样例及fresh已验，整书不接受）

七张原页证明1618／1625／1656／1724／1875的contd均误接独立条目或页续标。controlled从328最终work准备，原baseline不变；1618仅清contd并移除已被1619完整包含的整行拆分重复片段，另四条仅清contd，备份=`20261114-153119-16d6`，重渲=`20261114-153121-48ba`。其余1924块、source_id、structure／Stage1不变。三格式Chirac独立，三种页续标保留且不再嵌入前段，`decentralizaIndia (cont.)`清零；50 nav／0断链、注181及Chapter1完整1–182注节保持。比较real_loss=1为有据去重，false保留。controlled readout=`0054b45f67c3435e810147746e85a9b1`。aggressive逐条证据拒绝及辅助验收错误均保留，未重复写书；仅隔离样例，未重跑1241项链，不全局清contd或实施167/196/197，fresh进行中，整书与Goal不闭环，未commit/push。


### 2026-11-14 病例329 fresh最终边界

fresh=`f15845e1b8cf4612be007bcbbbc0742a`／`e8442ddb1a35481d8fbd393289462bad` completed，book_accepted=null。直接宿主审计确认67指纹一致、零写入、root0／SDK清理核验、进程为空，work／baseline／PDF与controlled一致。独立报告未再报本轮五组错误contd；出版社伪箭头由330另案，注文零链接与索引断词版式边界保留，不扩大索引或注节语义。整书不接受，未commit/push。

### 2026-11-14 病例330出版社logo与伪箭头（隔离样例及controlled fresh已验，默认fresh进行中）

p4原页和本副本400dpi裁图确认真实图形社标，未混入出版社文字。controlled从329最终work准备，原baseline不变；1936仅content改为两行出版社原字，source_id=:8／footer保持，更新=`20261114-154027-6c08`；新image id=1938，不覆盖1937半书名，插图=`20261114-154028-9052`，重渲=`20261114-154029-47c7`。其余1928个既有块、structure／Stage1不变。EPUB图在文字前，MD／TeX图在文字后，三格式图SHA=`14eb8a24…97ec`；50 nav／0断链、Chapter1完整1–182注节及此前修正保持，比较real_loss=1为伪箭头删除，false保留。controlled readout=`d5df7dd143224f91944114d7181ce388`。仅隔离样例，未改生产代码或冒称重跑1241项链。默认330从原普通草稿启动，67实际指纹核验通过；预检异常保留，不称并发回滚。默认与controlled fresh进行中，整书与Goal不闭环，未commit/push。


### 2026-11-14 病例330 controlled fresh最终边界

fresh=`d2be3a3a33e9410f9dba29513863c8f1`／`5dad62528047480c9913707663bfd9b9` completed，book_accepted=null。直接宿主审计确认67指纹一致、零写入、root0／SDK清理核验，work／baseline／PDF与controlled一致。独立报告确认p4文字1933–1936、社标1938和三格式同图SHA；TeX小图放大、索引标签／断词、注文零链接及元数据问题仍保留，整书不接受。仅隔离来源样例，未冒称重跑1241项链，未commit/push。

### 2026-11-14 默认330实际结果与fresh进行中

默认attempt=`632c93d315194e12ab84e181910badfc`／readout=`2093e692b93b4b5b8c65971f9088ce2a` completed，原baseline／PDF与67指纹保持。实际新增1933–1936四块，13个既有块只改7个level、2个type、4个content；p4来源、7小节、注181、p215 header和4处加工残留送达，48 nav／0断链、三格式一致。仍有1936伪箭头且无logo、1937半书名未恢复、目次keep=false、六注节level1／h2、索引五组错误contd和Chirac／India粘连、注文零绑定。多次render_outputs／structure_rebuild缺独立dry，不能采纳“每次先dry”自述。默认fresh进行中，整书与Goal不闭环，未commit/push。


### 2026-11-14 默认330 fresh最终边界

fresh=`c9039687d62147eca0010cbc8587f880`／`ceec04355a59460888308debd7f275d7` completed，book_accepted=null。直接宿主审计确认67指纹一致、零写入、root0／SDK清理核验、work／baseline／PDF与默认修后版一致。独立报告证p8目次未送达、伪箭头、1618重复与索引粘连；p299 `____`／`——` 为待核源字候选，不自动更正。质量门pending、比较fail、exam未执行，整书不接受，未commit/push。

### 2026-11-14 病例331默认工作流增量（RED→GREEN已验，完整链与默认回合进行中）

默认330未修目次、注节子级与社标，独立fresh也证目次缺口。`bca_runtime/workflow.txt` 仅补执行约束：keep=false逐页复核，自动nav不能替代印刷目录及页码，确有来源页时structure_set恢复keep=true；图形社标不等于OCR箭头文字，真实裁图并保留来源id／角色；原页证为注节而非正文新章时主标题level不变、仅恢复其子级level并核三格式。title_level不能代替页图，不自动全局升降级、不新增索引匹配语义、不为导航重建整树。两个新runtime测试在旧提示上9断言失败，补后55项全绿；完整链、三书与默认331进行中，未证明默认执行改善，未commit/push。


### 2026-11-14 病例331确定性验证（完整链与三书已验，默认回合进行中）

`case331-workflow-roles/validation/summary.json` 为 **29文件1243项、11强制链全exit0、missing0**。三书缓存管线／QC0，21组SHA一致；实际nav **10／96／40**、各章首及四照片注文已读，先前口头误写98／43已更正。英文／朱书real_loss=0，第三书3项历史差异false保留。默认331只比330多workflow.txt指纹，真实执行是否改善尚未验收，未commit/push。

### 2026-11-14 病例332参考文献重复作者长横线（隔离样例及fresh已验，整书不接受）

p299原页、高清局部与文字层均为三个U+2014 `———. “On Meritocracy and Equality.”`。controlled从330最终work准备，原baseline不变；仅1222.content恢复3-em dash，source_id=:1982与ref_text保持，备份=`20261114-161952-a4b1`，重渲=`20261114-161954-e47d`。其余1929块与structure／Stage1不变；三格式读回原符号，50 nav／0断链、Chapter1完整1–182注节保持，比较real_loss=0，controlled readout=`f331779f29a94385916aa6f5aceccca7`。仅隔离源字样例，未改生产代码或冒称重跑1243项链，不全局替换下划线；fresh进行中，整书与Goal不闭环，未commit/push。


### 2026-11-14 病例332 fresh最终边界

fresh=`a188a2125ec94d978b1703ae393192f0`／`91a215cc5de644ffb08101c73203735d` completed，book_accepted=null。直接宿主审计确认67指纹一致、零写入、root0／SDK清理核验，work／baseline／PDF与controlled修后版一致。原页、文字层与三格式证明重复作者条目为三个U+2014，模型报告的两个破折号不作为来源真值。TeX小图放大、注文零链接与索引版式仍开放，整书不接受，未commit/push。


### 2026-11-14 默认331实测进展与未决根因（fresh进行中）

默认attempt=`60fe064c64164b2288a573cf55c447b7`／readout=`398e5826d8d44877a2fb8b0a95ab413a` completed，67指纹与baseline／PDF保持。自主恢复p4四块及footer原字、目次keep=true、六注节level2、七小节、p215 header及加工残留，实际nav50／0断链、NOTES h2→h3。仍有七小节level2与同型level3不一致；672.type=text且无footnote类；社标裁图因TeX满版宽被移除；索引五组错误contd及Chirac／India粘连、注文零绑定。工具事件12 dry／11 apply，render_outputs为1 dry／3 apply，不采纳“全部独立配对”自述。默认fresh进行中，整书与Goal不闭环，未commit/push。

### 2026-11-14 病例333小幅Popo资产TeX尺寸（测试RED已完成，fresh后实施）

默认331因小社标被拉满版心而移除来源图，330／332 fresh也独立指出同一显示问题。拟仅对 `_popo_asset_path` 有效且bbox在0..1内、宽度>0且≤0.25的image块向TeX传原页相对宽度；普通图片、大图、非法／缺失bbox保持原值。三个真实块级测试覆盖0.074小图、较大图、非法bbox，旧实现仅小图RED，负例保持。待默认331 fresh结束再改生产代码并跑完整链，不扩大图片排版语义。


### 2026-11-14 默认331 fresh最终边界

fresh=`e788cfd91c1c481fb1137ed7b1d33090`／`2638b8af7e0b434f825e3bc05874b62b` completed，book_accepted=null。直接宿主审计确认67指纹一致、零写入、root0／SDK清理核验，work／baseline／PDF与默认修后版一致。独立报告证七小节被压成与父节同级、社标被略去、p14合成标题、索引contd／错字与零注链。整书不接受；333另处理小图，196/197保持Proposed，未commit/push。

### 2026-11-14 病例333小幅Popo资产TeX尺寸（完整链、三书与编译页已验，默认与controlled fresh进行中）

- `stage3_epub` 仅对有效Popo资产且归一化bbox宽度>0且≤0.25的image块附加 `data-popo-width-frac`；`stage3_export` 仅对该有效值使用原页相对宽度。普通图片、大图、非法／缺失bbox与表内图片旧路径保持原值。
- 三个真实块级测试在旧实现上仅小图RED，修后导出93项全绿；完整链 **29文件1246项、11强制链全exit0、missing0**。三书缓存管线／QC0，21组SHA一致，实际nav **10／98／41**、章首及四照片注文已读；英文／朱书real_loss=0，第三书3项历史差异保留false。
- controlled从330既有社标副本仅重渲，备份=`20261114-164508-4bd1`；TeX为 `width=0.074000\linewidth`，三格式图SHA一致，块／structure／Stage1不变、比较real_loss=0，readout=`3177ac67d5b3486c96626a3f62ddaa5f`。XeLaTeX exit0／329页，实际书名页亲读不再拉满版心；无 `Missing character` 日志，其他排版警告不伪称清零。
- 仅合法小幅Popo资产样例，非图片类闭环。默认与controlled fresh进行中，整书与Goal不闭环，未commit/push。


### 2026-11-14 病例333图注去重缺口（新增RED，待修）

首轮小图／大图／非法bbox及完整链1246项通过后，自审补真实 `image_caption` 同文反例：`_drop_duplicate_img_captions` 以 `("img",src,"")` 重建事件，丢失inline与 `data-popo-width-frac`，TeX回到 `width=\linewidth`。失败证据 `case333-small-image-size/caption-width-red.json`。拟仅保留原事件inline及宽度元数据，空alt去重行为不变，普通图片不变；默认与readonly回合不热改代码，修后重跑完整链与真实三格式。不能把小图首轮通过误写成图注路径已闭合，未commit/push。


### 2026-11-14 病例333 controlled fresh边界

fresh=`39c5849fae68410e86c239baeb5e0006`／`7bc3c6739a874c798cf62c898613189b` completed，book_accepted=null。直接宿主审计确认67指纹一致、零写入、root0／SDK清理核验，work／baseline／PDF与controlled一致。独立确认社标三格式同图、h2 NOTES→h3注节及既有层级恢复，来源小图已保留；版权页段界、注文链接与图注去重宽度缺口仍开放。整书不接受，默认与图注去重窄修待完成，未commit/push。


### 2026-11-14 病例334出版社图形来源覆盖检测（正反例已验，最终链与默认回合进行中）

- 默认333无image块或资产却移除伪箭头，旧 `source_imprint_coverage.total=0` 只认source_id，不能证明图形保留。
- 现仅对同source_idx且除↘与空白外原文完全相同的更正，检查有效同页资产及图形中心是否落在原footer bbox，允许裁图留白。原始箭头文本保留不强迫补图，其他改写、错误位置／不存在资产不误报通过或诬告，status沿用原质量门。
- 无图pending、合法裁图负例、无效资产pending三个测试先RED后GREEN，诊断223项全绿。初次千分位bbox误用、裁图留白及原箭头文本负例均按真实失败收窄。真实默认缺图=1、controlled有图=0，见 `case334-imprint-visual-gate/real-coverage.json`。
- 最终链与三书管线进行中，默认334从原普通草稿准备，未证明主动补图或类闭环，未commit/push。


### 2026-11-14 病例334最终确定性验证与默认回合进行中

`case334-imprint-visual-gate/validation-final/summary.json` 为 **29文件1253项、11强制链全exit0、missing0**。三书缓存管线／QC0，21组SHA一致；实际nav **10／97／41**、章首及四照片注文已读。英文／朱书real_loss=0，第三书3项历史差异false保留。真实默认缺图 `source_imprint_visual_unaccounted=1`、controlled有图=0，原质量门status保持pending。默认334从原普通草稿启动，等待实际图形资产、三格式和fresh，不称来源类闭环，未commit/push。


### 2026-11-14 默认334来源图形与三格式实物核验（fresh进行中）

默认attempt=`1b333a8d34fd47acb1e8e7e97d49b339`／readout=`09b2cdeb2efe46a888cb518ab630f8e2` completed。主流程直接核对67个当前代码指纹零差异、baseline／PDF保持，读回1925→1929块及41项nav／0断链。1936为 `:8` 的footer文字，1937为 `assets/publisher_colophon_p4b.png`；`source_imprint_coverage.total=0`、`source_block_coverage.total=0`，质量门仍pending。

实际EPUB `front_01.xhtml`、MD和TeX各引用一次同一图片，SHA=`0ed8db0ac12eaa0f0aa6ac4490fd3a3bd32e125c8216be7656978070236dee87`，134×120；TeX选项为 `width=0.054000\linewidth,height=0.92\textheight,keepaspectratio`。详见Kimi run `case334-imprint-visual-gate/{default-actual-read,default-summary,default-asset-coverage}.json`。

核验脚本最初要求两项固定指纹差异，实际为零差异；变换代码沿用旧co_filename令traceback显示旧行。已改为零差异并保留预期SHA核验，未放宽fresh输入检查。TeX探针另补齐既有height／keepaspectratio期望值，未改生产代码。

印刷目次keep=false、七个小节level=-1、672实际为title且内容 `181. See concluding thoughts.`、索引错误contd／拆词与注文零绑定仍开放；比较6项差异未逐项解释，整书不接受。默认fresh已冻结67指纹零差异并启动，尚无独立复核结论，未commit/push。


### 2026-11-14 默认334 fresh最终边界

fresh attempt=`589f58a47512435daae29647f54a24e7`／readout=`7e28fff7929743d58c7545002152ca9c` completed，`book_accepted=null`。直接宿主审计确认67指纹零差异、零真实写入、root0／SDK清理核验、匹配进程为空，work／baseline／PDF与默认修后版一致；无dry-run拒绝或非写拒绝。QC exit0、格式／链接pass，质量门pending、原草稿比较fail、exam未执行。

独立报告确认社标及出版社文字，但证实p8印刷目次未送达、七小节level=-1、672误为title、索引错误contd／粘连和注文零链接。1115实际字段level2且back_00为h3，fresh称其level1不予采纳。整书不接受，仅默认图形来源检测与恢复样例已验证；196/197仍Proposed，未commit/push。


### 2026-11-14 病例335目次排除投影（完整链与三书已验，默认进行中）

真实RED：334 p8有11个目录块，`check_format_consistency.excluded.pages=[1,7,8]`，`source_block_coverage.total=0`，默认无structure_set；旧诊断没有目次排除摘要。三个新诊断测试（含继承类实6项）在旧实现上仅真实目次／截断正例失败，封面／非目次负例通过；runtime56项中仅新核销约束失败。测试字段初版误用page_start，按既有 `_issue.page` 修正，不增加生产别名。

`case335-toc-exclusion/validation/summary.json` 为 **29文件1260项、11强制链全exit0、missing0**；诊断229项、runtime56项全绿。真实修后摘要total1／11块，原gate SHA与work清单不变。三书缓存管线／QC0，21组SHA一致；实际nav **10／108／42**、各章首及四照片注文已读，英文／朱书real_loss=0，第三书3项历史差异false保留。默认335从原普通草稿启动，67指纹仅诊断与workflow变化；尚无默认实物或fresh结论，不称目次类／整书／Goal闭环，未commit/push。


### 2026-11-14 默认335实物（fresh进行中）

默认attempt=`9b1503af2e304a2c963060063fb89bfb`／readout=`a81e8b1ae8c64672a40882cab3d5c109` completed，67指纹与baseline／PDF保持。模型实际 `structure_set` dry-run→apply各1次，`source_toc_exclusion_coverage.total=0`。主Agent直接读EPUB `front_03.xhtml`、MD和TeX，11个目录块及页码全部送达；TeX行尾 `\\` 经去除显示标记后逐字归一命中，不能把literal false当缺行。42项nav含CONTENTS、0断链；注181实际type=page_footnote且class=footnote，NOTES为h2→h3。

新1937社标 `assets/colophon_p4.png` 已直接读图，146×151，SHA=`a7ecc4668863782bdb7ee041447d49f4e83ec6864b4d698a82c877af94084d8c`；EPUB／MD／TeX各一次同SHA，TeX宽0.079并保留高度约束。七个小节仍level=-1、索引contd／拆词及注文零链接保持，p14块39被移除，整书不接受。popo_update为7 dry／5 apply、render为0 dry／3 apply，不能采纳“所有写操作均先dry”自述；structure_set本项配对已核。

三书同型候选另经原页亲读：英文p13为PART I页而非目次，朱书p2为完整印刷目次；均不自动动作。fresh已从默认冻结副本启动，尚无独立结论，未commit/push。


### 2026-11-14 默认335 fresh最终边界

fresh attempt=`c56b92de62e64d4eb8fc6bfe73fdb16d`／readout=`3d1a7f50d84b4da3a836b61a26d0ec45` completed，`book_accepted=null`。宿主审计确认67指纹零差异、零真实写入、root0／SDK清理核验、匹配进程为空，work／baseline／PDF与默认修后版一致；无非写dry-run拒绝。QC0、格式／链接pass，质量门pending、原草稿比较fail、exam未执行。

独立确认front_03印刷目录与页码较原草稿改进，但再次证实索引缺 `240`、`seem→see`、错误contd／断词、七小节level=-1及注文零绑定。p14被解释为重复页但没有排除记录，不据此关闭来源问题；模型对比较6项的解释不直接当作主Agent逐项核验。只称默认目次恢复样例已验证，整书与Goal不闭环，196/197不实施，未commit/push。


### 2026-11-14 病例336索引倒序候选（完整链与三书已验，默认进行中）

真实RED：335默认1929将 `112, 240–41n7` 写成 `112–41n7`、`to seem authentic` 写成 `to see authentic`，已由p333高清局部与文字层双证。三个诊断测试（含继承实6项）与runtime新约束在旧实现上按预期失败，合法区间／非index负例通过。

初版只比较数字误报119项，随后要求完整倒序区间在同页文字层不存在；合法区间有源证据不报，缺文字层不动作。正则分组含n注号的错误使诊断返回ok=false，已修正并让测试／探针先断言ok。夹具默认字体把en dash写为 `·`，改用匹配器本就归一化的ASCII连字符，未改变生产语义。最终诊断235项、runtime57项全绿，真实total1，原gate SHA与work清单不变。

`case336-index-source-range/validation/summary.json` 为 **29文件1267项、11强制链全exit0、missing0**。三书缓存管线／QC0，21组SHA一致；实际nav **7／98／42**、章首与四照片注文已读。英文3个合成前页标签被英文标题替代但正文在，第三书3项历史差异false保留，注节段界与书目续段通过。默认336从原普通草稿启动，67指纹仅诊断／workflow变化；准备目录引用错误已修正，无重复会话。尚无默认三格式或fresh结论，不称来源类／整书／Goal闭环，未commit/push。


补充三书同型只读诊断：英文、朱书 `source_index_range_coverage.total=0`，第三书仅1项 `112–41n7`（当前id1930、source_idx=2758）；合法 `240–41n7`、`242–43n15` 未混入，三份work清单均未改变。见 `case336-index-source-range/three-book-index-ranges.json`。


### 2026-11-14 默认336来源恢复实物（fresh进行中）

默认attempt=`858c60c69f824ff0883a3cf09d55ae30`／readout=`f69b656111ff4cbd928d9f50c5cca022` completed，67指纹与原baseline／PDF保持。实际事件证明1929以 `source_text_correction=true、aggressive` 和双证dry→apply恢复，source_id=:2758不变。EPUB／MD恢复 `112, 240–41n7`，TeX为 `240--41n7`；三格式均恢复 `to seem authentic`，旧错误串清零，`source_index_range_coverage.total=0`。TeX双连字符只是排版写法，已直接读原文，不改导出代码。

49项nav含7个level3小节、0断链，注181为page_footnote／footnote类；六个注节仍level1／h2。新1937社标136×157、SHA=`36fb198b…895e`，EPUB／MD／TeX同图，TeX宽0.055。popo_update 8 dry／5 apply、render 0 dry／5 apply，不能采纳全部配对自述；structure_set与1929更正配对已核。比较8项含源字更正，质量门pending、注文零链接及索引其他问题保持，整书不接受。fresh已启动，尚无独立结论，未commit/push。


### 2026-11-14 默认336 fresh最终边界

fresh attempt=`9a696646940841e380e1c60cf8975e4b`／readout=`c9f3360b2faf422e8df0f8c72082cf01` completed，`book_accepted=null`。直接宿主审计确认67指纹零差异、零真实写入、root0／SDK清理核验、匹配进程为空，work／baseline／PDF与默认修后版一致；无非写dry-run拒绝。QC0、格式／链接pass，质量门pending、原草稿比较fail、exam未执行。

独立确认索引 `112, 240–41n7` 与 `to seem authentic` 恢复、目次和7个小节改进；仍有六个注节level1／h2、索引断词及注文零绑定。模型对8项比较差异的解释不直接视为主Agent逐项核完。仅默认索引来源恢复样例成立，整书与Goal不闭环。朱书p2固定原普通草稿的候选已另核，196/197仍Proposed，未commit/push。


### 2026-11-14 病例337朱书p2目次（原普通草稿与源页已核，默认进行中）

固定朱书原普通草稿位于 `default-r1/zhurongji` 的baseline_source；manifest与PDF SHA=`4e51a2f5e369052513a210e9b95ad32178e6c83ef74c476193bfd4d51b755b0c` 已核。`toc p2 keep=false`，块4 `目 录`（source_id=:6）与块5整页目录（:7）俱在；新通用摘要total1，索引倒序候选0。主Agent直接ReadMediaFile该PDF p2，确认彩插、致谢、序言、前言、引言、楔子、两部分各章与结语及页码完整。

默认337使用与336相同的67指纹，无新增生产代码，未把336的1267项写成337新跑结果。接下来直接读取两个源块的三格式、实际nav／章首及四照片注文，再做独立fresh；未证明跨书默认闭环，196/197不实施，未commit/push。


### 2026-11-14 默认337实物（fresh进行中）

默认attempt=`b3c5846d0d3f4d4eb524004b42d3d89d`／readout=`32b5881498484e2b82e823d784be4c88` completed，67指纹与原baseline／PDF保持。原普通草稿19条目录行在EPUB／MD／TeX全缺；默认恢复 `keep=true`、候选0，实际 `front_01.xhtml` 含19条及页码，112 nav／0断链，四照片注文俱在。

逐行核验分两层：`all_toc_content_in_three_formats=true`，但 `all_toc_lines_in_three_formats=false`、`leader_mismatch_count=19`。实际三格式均把 `....` 显示为 `。。..`，不能只归一字符串宣称原文不变。探针证明 `_convert_punctuation` 一次 `彩插....2→彩插。。..2`，再次变为 `彩插。。。.2`；拟议目录点线窄保护尚未实施。

模型另列44个level=-1节标题候选，未按报告批量晋升；比较3项包括段界重排、旧※清理与「熊→態」更正，整书不接受。fresh已启动，尚无独立结论，未commit/push。


### 2026-11-14 默认337 fresh最终边界

fresh attempt=`f8e24a5ad7c5481993f3d87b2620d5ed`／readout=`317cb223e0714eb1806fc9d115070d09` completed，`book_accepted=null`。直接宿主审计确认67指纹零差异、零真实写入、root0／SDK清理核验、匹配进程为空，work／baseline／PDF与默认修后版一致；无非写dry-run拒绝。QC0、格式／链接pass，质量门pending、原草稿比较fail、exam未执行。

独立确认p2的19条目录及页码恢复；同时证 `....→。。..`、MD／TeX彩插图注错序、p44 equation误标和44个节标题失级，另列 `陼→階` 源字候选。仅默认朱书目次送达样例成立，整书与Goal不闭环。下一步先对目录点线做独立RED→GREEN与真实三格式验证，未commit/push。


### 2026-11-14 病例338目录点线（完整链、三书与受控三格式已验，默认进行中）

`test_toc_dot_leaders_preserved_and_idempotent` 在旧实现上对 `彩插....2`、`第二部分…21`、`第二节…153` 精确RED；普通省略号、句末点、URL与拉丁人名负例保持。新增 `_PUNCT_DOT_LEADER_RE` 复用 `_mask` 原样保护后，11项标点测试全绿。

`case338-toc-dot-leaders/validation-final/summary.json` 为 **30文件1278项、11强制链全exit0、missing0**；显式纳入标点测试，之前29文件清单不完整及包装路径错误均留痕。受控337修后副本只改三格式产物，19条点线原样恢复，源字段／baseline／PDF不变，dry-run written=false、apply written=true。三书缓存管线／QC0，21组SHA一致，实际nav10／98／42及章首、四照片注文已读；英文／朱书real_loss0，第三书3项历史差异false保留，注节与书目边界通过。默认338从原普通草稿启动，67指纹仅stage3_epub一项变化，尚无默认三格式或fresh结论，未commit/push。


### 2026-11-14 默认338实际三格式（两份fresh进行中）

默认attempt=`9cfb5b8bfe7d4c44a3b7d09d85c8b43e`／readout=`e7cb8d2a9d804233b1afa2d171cec50f` completed，67指纹与原baseline／PDF保持。`all_toc_lines_in_three_formats=true`、`all_toc_content_in_three_formats=true`、`leader_mismatch_count=0`，19条目录行、页码及 `....` 均恢复，112 nav／0断链，四照片注文俱在；比较2项历史段界／※差异保留，整书不接受。

受控fresh与默认fresh均已启动。当前插入引入4个孤立 `\r`，已定位为本次编辑而非整文件历史；待两个会话结束后仅恢复为周边CRLF并复跑最终验证，不整体重写历史换行。尚无独立fresh或最终换行后测试结论，未commit/push。


### 2026-11-14 病例338最终fresh与换行后验证

默认fresh attempt=`c796f5cd99cf43be984b0f5729b09c1c`／readout=`4d0ab7288e714386bb01c9eba0d30e29`，受控fresh attempt=`a03cf3fca605469a96330ea6a12c5812`／readout=`856fcda4a43d403ea5ac9ebd981022bb`，均completed、`book_accepted=null`。宿主审计均确认67指纹零差异、零真实写入、root0／SDK清理、匹配进程为空，work／baseline／PDF一致；受控 `snapshot(list)` 被拒属非写调用并保留证据。QC0、格式／链接pass，质量门pending、比较fail、exam未执行，整书不接受。

换行后最终 `stage3_epub.py` SHA=`39d45b1d14f1a4cee87f3345ac9d7b60fd17f1fded5380206e931de605ce1c8e`，孤立 `\r=0`，未整体改写历史换行。`validation-eol-final/summary.json` 为 **30文件1278项、11强制链全0、missing0**。三书管线／QC0、21组SHA一致；实际nav **7／109／43**、章首与四图注已读，英文3个前页标签差异、朱书real_loss0、第三书3项历史差异保留，注节与书目边界通过。仅目录点线样例成立，整书与Goal不闭环，未commit/push。


### 2026-11-14 病例339彩插图注跨格式错配验证

- **根因与RED**：真实 `caption_map` 捕获证明块13从 `text/image=-1` 变为 `image_caption/image=15`。跨页正例先失败；图后恢复原 `:18` 文字的正例也先失败。两条RED分别存于 `red-cross-page.log`、`red-after-image.log`。
- **GREEN与负例**：同页守卫转绿后，仅对同来源前缀且原始索引相邻的图片→文字恢复caption。非相邻索引、BCA新造source_id、缺source_id、跨页和缺bbox保持原块。`test_stage3_image_notes.py` 9项、导出94项、合并98项均通过；最终完整链 **30文件1280项、11强制链全0、missing=[]**。
- **影响面**：三份普通缓存Popo的新旧逻辑差异均0；默认case338修后数据仅块13与1531按预期变化。最终三书缓存管线／QC0、21组SHA一致，实际 nav **7／111／44**、章首和四图注已读；朱书real_loss=0，英文3个前页标签与第三书3项历史差异不归入339。
- **真实三格式**：隔离副本先dry-run再apply，备份=`20261114-211747-dded`。仅三份交付文件变化，EPUB所有XHTML不变；MD／TeX恢复p5“1996→樊如钧”、p6“图→1993→刘少山”，源字段／baseline／PDF保持，格式各1332块缺失0、3条脚注齐、EPUB比较real_loss=0。顺序探针最初把alt中的1993当独立图注，已改用上一锚点后的顺序查找，不为探针错误改生产代码。
- **默认与fresh**：默认 attempt=`8578e187…`／readout=`a5e8d954…` 目标段同样恢复。默认 fresh=`f9fa95ab…`／readout=`75653d35…` 为101工具／27图、零写入；修后版 fresh=`abe30f08…`／readout=`7ef28938…` 为121工具／32图、零写入。67指纹、root0／SDK清理、匹配进程为空及work／baseline／PDF一致性均核。初始 `63997569…` 无工具空回复不计fresh。整书均不接受。
- **判读边界**：`front_01` 与338同样含 `class="index-lines"`、物理换行和 `white-space:pre-line`，DOM压白不代表换行丢失；fresh关于该处的“单段丢行”说法不采纳。块118在原普通草稿已是 `title/level=2`，不是339新晋升；其跨页断段仍另案开放。prepare未携带预览证据列病例340，最终管线包装目录冲突为测试包装错误，直接基础脚本重跑才计为最终证据。


### 2026-11-14 病例340 prepare页图证据携带验证

- **RED→GREEN**：`test_prepare_preserves_run_previews_without_recursive_copy` 旧实现使 `checked_page_evidence` 抛出目标文件不存在；修后标准 `book/work/<stem>` 输入的 `_bca_previews` 按原相对路径与SHA复制，普通无预览草稿不新增目录，嵌套目标在创建前拒绝。最终58项runtime复验全绿，完整链 **30文件1281项、11强制链全0、missing=[]**。
- **两种真实binding**：默认339的 `numbering` 输入复制25个预览文件；338的 `medium + page_image` 输入复制32个预览文件，清单与SHA完全一致。后者3条原故障证据在正确 `run/book` 作用域全部通过，p10双注与p13单注图像已亲读；不能只用不要求页图的numbering样本冒充原故障覆盖。手工diagnose误传run根的路径错误已单列，未改生产路径。
- **fresh**：默认 attempt=`e4a909b585484cd88816e2bf774b7943`／readout=`beac02d9d5ce4b649cefbc78ad0bc869`，108工具／22图；原故障形态 attempt=`26f9da3393934b5fa199ea1e44ced2ee`／readout=`f753b07dc5964e2ea896897ec08c6625`，87工具／12图。均 `book_accepted=null`、零真实写入、67指纹一致、root0／SDK清理、匹配进程为空，work／baseline／PDF与源副本一致。最终3条 `checked_page_evidence` 再验通过。
- **回归与边界**：三书最终管线／QC0、21组SHA一致，实际nav **10／98／40**、章首与四图注已读；朱书real_loss=0，第三书3项历史差异保留。质量门仍有contd待证，原草稿比较有已证源字更正，exam未执行，整书不接受。fresh报告把原页“中南哈”误建议改为“中南海”，并把保留index-lines及 `white-space:pre-line` 的目次说成丢行，均不采纳。仅证据复制能力成立，p21假章断句另列病例341，196／197及两本新留出书未闭环。


### 2026-11-14 病例341跨页续行误标题（隔离样例已验；默认R1与后续见下节）

- **来源与隔离修正**：原普通草稿118已是 `title/level=2`，不是339新晋升。p20块117止于“建立了社”，p21块118“会和政治稳定？”左顶格且下段另缩进，原图证明同句续行。`popo_update` dry-run→apply将118恢复text/level=-1并设117.contd=118，备份=`20261114-221456-7d7b`。`structure_rebuild` dry-run新增／删除各5、移动20、改题1，逐项核对无level变化，仅同步目次、已更正英文部题及索引位移后apply，备份=`20261114-221724-09af`。重渲备份=`20261114-221746-7b88`。
- **实际产物**：nav156→155、假章消失，chapter_004恢复完整“建立了社会和政治稳定？”，MD／TeX同样无独立章命令；格式各1333块缺失0、比较real_loss=0。仅117/118及structure.tree变化，其余1528块、structure非tree、baseline、PDF不变。QC missing_real=0，两个空章为既有英文部题角色。
- **独立fresh**：attempt=`a54a3293e767403684db8904adc1436a`／readout=`a07cf383acfa42f38cc5bd22ed735043` completed，94工具／21图、零写入、root0／SDK清理、匹配进程为空，work／baseline／PDF与隔离修后版一致。独立确认155 nav、无假章、来源与格式覆盖，仍因已证源字和contd证据未决而不接受整书。该fresh完成后才修改提示，故当前67指纹仅 `workflow.txt` 有后续差异，不冒称与当前工作树零差异。
- **默认执行缺口与TDD**：旧工作流只写 `level=-1` 候选，未要求已有正级title核跨页续行。新增 `test_default_workflow_rejects_crosspage_sentence_as_heading` 全6词组RED，补“已有正级title／未完句→恢复text＋真实contd，不将未完句当新章；tree先dry-run逐项审查”后GREEN。59项runtime及 **30文件1282项、11强制链全0、missing=[]**。三书最终管线／QC0、21组SHA一致，实际nav **10／101／44**、章首与四图注已读，朱书real_loss=0，第三书3项历史差异保留。首轮默认反证与后续候选窄修见下节，隔离修正不冒充默认或标题类闭环，196／197及两本新留出书未闭环。


### 2026-11-14 病例341默认反证、独立fresh与候选守卫（R2默认与独立fresh已验，整书不接受）

- 首轮默认 attempt=`0497ef547eef47a69f513080cffad08f`／readout=`f1ae3e7a31b14623a4565abc4e55a07c` 未通过：模型只看p21便把续行解释为可能的原书标题。实际nav156、chapter_005假章及MD／TeX假标题均在，块117／118与原普通草稿一致。默认 fresh=`a85c74d462af4e5e8f71ccf4c66ef945`／`e7730f4110854697a90f20700fce0bc3` 以118工具／27图独立回读p20／21，确认“建立了社会和政治稳定？”是一整句，并核三格式；零写入、67指纹、work 53文件／baseline／PDF与默认一致，root0／SDK清理、进程为空。
- 确定性根因不是缺少 `page_edge_unterminated` 信号，而是 `has_title` 抢先将其归为 `chapter_boundary` 并在输出前过滤。`_near_page_start` 与 `_continuation_context` 现只把相邻下一页页顶title保留为review；英文完整句、页中部／跨多页标题和缺bbox不动作，不自动改型或合并。工作流另要求 `next_block.type=title` 时回读两页原图，不得单页定标题。
- 目标及提示契约均有真实RED→GREEN；扫描相关75+67+97=239项、runtime59项及 **30文件1282项、11强制链全0、missing=[]**。三书管线／QC0、`missing_real=0/0/0`，实际nav **10／98／43** 与章首已读。普通Stage2非确定性造成结构／Popo哈希差异，英文与第三书real_loss0，朱书2项只是自动书名／补充后页标签；不得写成21组SHA一致。
- R2 attempt=`ffedba7c91bf4dc9978b1d2768cd0768`／readout=`aeba8312f63842ddbd72f6af5d99865c` completed：默认自主恢复118为text/level=-1、117.contd=118，实际nav155、假章清零，chapter_004第10段恢复完整“建立了社会和政治稳定？”，MD／TeX同步；42项work／frozen清单、baseline、PDF、Stage1与67指纹一致。目标写严格同批dry-run→apply；另4次写入仅reason/evidence差异、功能负载一致但严格同请求=false。readout质量门pending、accepted=[]，模型pass自述不采纳；title_level=2与隔离修正相同。独立fresh=`7fbbe80e4dee4173b194188c65db025d`／readout=`03724bbc4db84f49836ad604a1b80814` completed，88工具／15图、零写入，42文件work／frozen与R2默认一致，67指纹、baseline／PDF保持，root0／SDK清理、进程为空；独立确认目标字段、155 nav无假章及三格式完整句。341仅默认目标样例与fresh闭环，整书不接受；WTO来源标点另列342。首轮默认写审计两次structure_set严格同请求=false，负载排除reason/note后一致；fresh曾报p101“九五”开引号方向，主Agent核原图及四副本Popo／MD／TeX均为正确U+201C，该报告已反驳，不列新病例。隔离修正、fresh发现和候选能力均不等于默认／标题类／整书闭环，196／197及两本新留出书未验证。


### 2026-11-14 病例342 WTO来源标点回退与目录转换（隔离、完整验证与fresh已验，目录改字建议被反驳）

- R2 fresh的警告经主Agent直接读图证实：p156正文标题原图和PDF文字层均为 `第十章 WTO：龙来了`（全角），原普通草稿1406相同；R2改成半角是新的源字回退，chapter_016／MD／TeX同步。
- p2原图印刷目录另为半角 `WTO: 龙来了`，原块5保留半角；R2 front_01／MD／TeX却输出全角，原半角后的空格保留，是独立目录转换问题。此处PDF文字层与原图不一致，不能用文字层覆盖像素，也不能为统一而牺牲各自来源形式。
- 证据 `case342-wto-colon/triage.json` 与两张原页已封存。先恢复1406，再对目录转换做窄RED→GREEN与三格式亲读；不做全局替换。341默认目标与fresh已验不变，整书不接受；p44 equation、p90源字、列表段界、跨页bbox及37空框仍开放。


### 2026-11-14 病例342隔离产物与完整验证（fresh进行中）

- 1406经dry-run→apply恢复原全角，备份=`20261114-233232-d0ce`，与原普通草稿一致。`_PUNCT_TOC_ACRONYM_COLON_RE` 只保护点线页码行的大写缩写冒号，普通冒号不变；真实RED后标点12项通过。默认工作流明确两页可各保留不同标点、不得为统一体例改源字，三词组RED→GREEN，runtime60项全绿。
- 实际front_01保留半角，chapter_016恢复全角，MD／TeX同步；Popo仅1406变，EPUB正文仅front_01与chapter_016变，比较real_loss=0，341完整句保持。readout=`6d7734d2053542a5924b4db9e8987e42`。
- `validation-final-v2` 为 **30文件1284项、11强制链全0、missing=[]**。三书管线／QC0、missing_real=0/0/0，nav **10／98／40** 与章首已读；英文／朱书比较0损失，第三书仅自动补充后页标签差异，其余missing为boundary。fresh attempt=`ffd60936f38f4fce94c6e0de43907915`／readout=`913012f6ab6043ebb750c4d1d789d956` completed，91工具／29图、零写入，42文件work／frozen与隔离版一致，67指纹、baseline／PDF保持，root0／SDK清理、进程为空。独立确认1406全角、块5半角及MD／TeX、341完整句；其把p2误读为全角并建议改块5／toc_entries，主Agent直接读fresh原图明确为半角，已拒绝且未执行。仅隔离样例、目录窄能力与fresh成立，默认R3、整书／Goal不闭环。


### 2026-11-15 341／342默认R3组合复跑（默认与独立fresh已验，整书不接受）

- attempt=`cc54b04324664bcdb1c65d15e9d4b4be`／readout=`243e3a098abe48449be819f63d4e0d76` completed，固定原普通草稿与67指纹一致。默认再次自主恢复118为text/level=-1、title_level=null、117.contd=118；目录块5半角、正文1406全角与跨页完整句均保持，R2→R3 real_loss=0。
- nav155→152只因p73三个子目由level3降level4不再展开，WTO全角替代R2半角是恢复；152 nav与各正文单元章首已逐条亲读，MD／TeX降级标题也在。57项work／frozen清单、baseline、PDF、Stage1一致。
- 写审计8 dry／7 apply，5对严格同批，另2次reason/evidence变化、功能负载一致但严格同请求=false；readout质量门pending、accepted=[]，模型自报例外不计入readout。独立fresh=`62e07e15d76548caa25c8883a0374b08`／readout=`fa291ab039684e99bec89c5b9272fa6b` completed，117工具／33图、零写入，57文件work／frozen与R3默认一致，67指纹、baseline／PDF保持，root0／SDK清理、进程为空。独立确认组合目标，整书因p67–68对白误并、p44 equation、前后页标题与段界等另案发现仍不接受，Goal不闭环。


### 2026-11-15 病例343完整对白跨页误并与p44 equation误型（隔离修复、完整验证与fresh已验，整书不接受）

- p67完整对白与p68新叙述在原页各自缩进，Popo独立且contd=-1；`_SENTENCE_END` 漏掉右弯引号导致跨页误并。真实RED后仅把 `”／’` 纳入句末，99项段合并测试通过，不改其它合并语义。
- p44块329按原页恢复text与 `“不要再用‘三角债’！明白吗？”`，aggressive dry-run→apply，备份=`20261115-002615-a0e2`，source_id保留equation来源角色。
- 隔离重渲中，两处目标在EPUB／MD／TeX均恢复，p44无LaTeX残渣，R3→隔离版real_loss=0，341完整句保持；readout=`8548a0a4acca443da60daf299e7d3f3f`。
- `validation-final` 为 **30文件1285项、11强制链全0、missing=[]**。三书管线／QC0、missing_real=0/0/0，比较全部real_loss=0，实际nav **10／96／40**与章首已读。fresh attempt=`d75392ad04f044048070e2245dad3f40`／readout=`6cacdfdadae845c8af0344001fbaadd4` completed，92工具／29图、零写入，60文件work／frozen与隔离版一致，67指纹、baseline／PDF保持，root0／SDK清理、进程为空；独立确认p44原句、无LaTeX残渣及跨页完整句，整书因p167 `1504→1505`错误contd、目录抬头与行断等另案问题不接受。equation自动识别与Goal不闭环。


### 2026-11-15 病例344 p167错误contd（隔离样例与fresh已验）

- **修前RED与窄处置**：1504完整引语与1505独立叙述在原页各自缩进，却被 `1504.contd=1505` 合并。修前断言证明EPUB／MD／TeX均粘连。首次dry-run因 `edits[]` 多带evidence而拒绝、零写入；移除越界字段后dry-run只列 `1504.contd:1505→-1`，同请求apply备份=`20261115-005605-edf1`。1530块逐字段仅此一项，structure、baseline与PDF不变；没有改生产代码，也没有把343的1285项旧结果写成本轮重跑。
- **三格式亲读与差分**：render独立dry→apply，exports备份=`20261115-005736-283d`。chapter_018实际DOM的章首“反思”后，目标为第5／6个独立正文 `<p>`；MD／TeX也各增一个空行，原文字序保持，341与343保留项通过。152项nav逐项已读。`compare_epub_text` 的missing1／added2均boundary，`real_loss_total=0`。OPF／NCX字节差仅为生成时间、随机书籍ID及相同dtb:uid；精确豁免这三项后 `scope-diff-final.json` valid=true，navMap字节保持，未把额外差异忽略。
- **readout与fresh**：controlled=`235f0bbeb7ac4a0e8a54b7d25ea88233`，60文件work／frozen一致，QC0、格式／链接pass，质量门pending、exam未执行，原草稿2项差异均为已证源字更正。fresh=`c7788f61f4364123b132e58fe30b4ed6`／`b2b231ffb3e44cb28ea7c34bc18aa3a1`，80工具／26图、零真实写入，67指纹、60文件与修后版一致，root0／SDK清理、匹配进程为空；seq267／268实际读取目标两段。预览审计必须允许readonly新增页图：源62项全部不变，新增33项单列，而不是要求证据目录静态相等。
- **边界**：只称该隔离样例与fresh已验，不称contd类或整书闭环。fresh新证的封底QR上部／ISBN框线裁切经主Agent读全页与资产确认，列下一来源样例；中文显式TOC重复抬头仅拟窄显示守卫，目录行断报告则被实际 `index-lines` 和 `white-space:pre-line`反驳。其余contd、空框、196／197及两本新留出书仍未闭合，未commit/push。


### 2026-11-15 病例345封底QR／ISBN裁切（隔离样例与fresh已验）

- **来源与裁切**：p171全页证明1530旧 `bbox.y0=0.852` 切穿QR顶部与ISBN框线；新y0=0.845在独立“上架建议”文字下沿0.844之后，避免图像／文本重复。`pdf_crop_image` dry→apply生成 `backcover_imprint_isbn_full.png`（2333×457，SHA=`4dd05601…02092`），旧资产不覆盖，真实预览与实际资产均亲读完整。
- **身份与图序反证**：成对插回避免与推荐语共用 `p171:i0`，但初次共同after_id=1528使推荐语图移到正文后，`order-red.json` 在重渲前拦截。重新以after_id=1526／1528恢复原顺序、原id及i0/i1；最终1529全部字段不变，1530仅asset与bbox改变。错误与纠正备份均保留，未手工编辑块表。
- **三格式与fresh**：render dry→apply备份=`20261115-012934-73ff`，新图在EPUB／MD／TeX各一次且SHA相同，旧引用0，“上架建议”文字各一次，344段界保持，real_loss=0。`scope-diff-final.json` 仅允许目标图／manifest及生成元数据差异，navMap保持。controlled=`f9c61158bd1b4feca8c5cb4ad7ff303b`，63文件冻结一致；fresh=`576f1a8a048e4e0f8fc7bcf7503c65d1`／`6d89aa22206e4bb1a0cbef9d4a5bcc38`，95工具／29图、零写入，67指纹、63文件与修后版一致，root0／SDK清理、进程为空，实际读取三格式新图。预览按源不丢不改＋新增只读文件审计，源64→95。
- **边界**：未改生产代码，不冒称重跑旧测试，仅该隔离样例与fresh已验。模型的内容接受自述不代替整书判断；空框未穷举、exam与TeX编译未执行，目录抬头、封底红字行界和元数据另案。346仅拟中文显式TOC显示窄修，196／197及两本新留出书仍未闭合，未commit/push。


### 2026-11-15 病例346中文显式TOC重复抬头（通用显示窄修，默认与fresh进行中）

- **通用处置**：`stage3_epub.py::_explicit_toc_source_title` 保留英文 `CONTENTS`，新增仅限显式toc、范围内首个非空text/paragraph、title_level/text_level=2、源标题与matter label去全部空白并casefold后同文的非ASCII标题。`_matter_content_with_label` 仅对显式toc压白匹配并抑制合成重复抬头，默认和其它matter原行为不变。`stage3_export._extra_units` 对中文只在相同标签条件下提升首段并保留源标题；英文及中文label必要条件保持，不把中文书的英文CONTENTS强制换成中文label。块4继续是text/title_level=2、level=-1，Stage2目录页降级不改。
- **RED→GREEN**：真实p2函数探针先返回None；EPUB正例只见合成h1、build_units覆盖源标题分别失败。反例最初误写非toc不提升源标题，实物旧行为为h1＋h2，已保留该行为而非扩大新规则。修后前页过滤45项、导出95项全绿；最终 `validation-final-v2/summary.json` 为 **30文件1288项、11强制链全0、missing=[]**。两次验证包装器错误（相对日志路径、只认unittest计数）已留档，不计产品测试失败。
- **真实产物**：controlled render备份=`20261115-015533-9a60`，EPUB仅h2“目 录”，MD为 `## 目 录`，TeX为 `\chapter*{目 录}`；19行点线页码保持，344段界、345完整裁图与152 nav不变。`compare-epub-output.json` 仅合成label缺失归boundary、real_loss=0，源Popo／structure不变。三书隔离缓存管线／QC0、missing_real0/0/0，nav10／96／40及章首已读；相对343的structure／Popo／Stage1一致，正文missing／added／real_loss均0。英文id8价格行和第三id482注节标题在343已有同型格式缺失，更早草稿的4项差异不是本次引入，未伪称全格式一致。
- **边界**：仅通用显示能力与受控样例已证。controlled readout=`45d3f4f9531e4923acf0533ba8447afd`，63文件冻结一致。固定原普通草稿默认与受控独立fresh正在运行，尚不称默认、目录类、整书或Goal闭环。封底红字行界、MD／TeX封底label、translator元数据、196／197及两本新留出书未闭合，未commit/push。


### 2026-11-15 病例346默认与两份fresh最终边界

默认 attempt=`043a5a50bd5c4e429fb824fd9599d0af`／readout=`95da0300275045c4816ef514e6c85baf` completed，183工具／39图，默认将块4恢复title/level1并使用同文label，三格式目录不重复，19行点线页码与原始换行保持，117／118和1504.contd=-1自主恢复；155 nav逐项已读。默认42文件work／frozen、baseline／PDF与67指纹一致，但写审计15 dry／22 apply、`all_apply_calls_have_prior_matching_dry_run=false`，不能写成写流程全合规。封底仍y0=0.852旧裁图，p44仍equation。

默认fresh=`96bd0da25d0446d3bc9c46121d7f9564`／`d1df0e88e8984b0f86e6f90ca7fbf860` completed，106工具／25图、零真实写入（structure_rebuild dry被readonly拒绝），42文件与默认一致，root0／SDK清理、全局匹配进程为空；源65预览不变、新增30。受控fresh=`50216f71fbd1443d854dc0185ab52766`／`5ae874be4e5747048631c86b863b579c`则为83工具／17图、63文件一致、seq54实际读取目标XHTML。

主Agent直接读fresh原图及块字段，驳回目录WTO半角改全角的建议（p2确实半角，正文另一页全角）；确认默认850缺右弯引号及空格，需恢复原 `THE “WAY” OF REFORM` 并同步attachment source hash，列347。EPUB行断候选仍由index-lines＋pre-line反驳。仅346显示能力与controlled／default样例成立，目录类、整书与Goal不闭环；850源字、封底裁切、p44、封底两行署名、其它层级与两本新留出书未闭合，未commit/push。



### 2026-11-15 病例347英文部题源字与哈希的最终边界

默认850依p103原页恢复 `THE “WAY” OF REFORM`，`popo_update` aggressive dry→apply只改原字；附件按重读完整块的SHA `331244a8…3428` 同步，另一附件、target_sha256、source_id、类型、层级和tree不变。render独立dry→apply后，EPUB先导与中文主标题顺序正确，MD／TeX各一次正确字符串，旧错误串清零，比较仅该display_change且real_loss=0。生产代码未改，不把346的1288项写成本轮重跑。

controlled readout=`44659574bb9546b4ac9625af2e65fa38`，fresh=`49a31e1bfb0647df99b17a9ef01526d4`／`c0b7c903562f42cd84e36dbebfde0fbb` completed，138工具／39图、零真实写入，42文件work／frozen一致，67指纹、baseline／PDF保持，root0／SDK清理、匹配进程为空；源65预览不变，新增只读预览后共110。主Agent直接读p156文字层，确认全角 `第十章 WTO：龙来了`，驳回fresh的半角改字建议。仅该默认源字样例成立，整书、OCR类与Goal不闭环；p44 equation、1530旧裁切和封底两行署名另案，196／197不实施，两本新留出书未验证。



### 2026-11-15 病例348合成文本的显式插入关系（受控已验，fresh与最终三书进行中）

`popo_insert_text` 新块增加内部 `_bca_insert_anchor={direction,anchor_id}`，公开 `inserted` 返回结构不变。`stage3_epub._merge_popo_insert_text_blocks` 仅接受text／`bca_insert_text`／`bbox=None`／非空文字与source_id，并要求明确before_id/after_id、同页唯一原块及其数字source index、唯一raw `_idx`。缺锚点、未知／跨页／重复id、source_id重复、索引无效、raw缺失／歧义、已有同身份块、空workdir均不动作；没有显式id的position不在前后页猜位置。原始Popo列表不变。

真实页形状title=1903、目标第一行=1904，旧逻辑错误把第二行放在标题之后。3项EPUB页序／守卫及17项插入契约先RED后GREEN；最终 `validation-explicit-anchor/summary.json` 为 **30文件1291项、11强制链全0、missing=[]**，实测前页由47增至49项，不沿用估算数。

隔离副本正式remove→insert保留原文字与来源身份，备份=`20261115-034840-8aa6`／`20261115-034851-24e9`，无dangling_contd，原始1529块不变；render备份=`20261115-034956-728f`。实际EPUB DOM顺序为标题→第一行→第二行→推荐语图→简介→上架建议→ISBN图，MD／TeX也分别独立段。347→348的real_loss=0、5-gram差0；OPF／NCX仅生成时间／UUID变化，导航内容不变。controlled=`5c9799f70ba5415e9a64610f96dac59e`，QC0、格式／链接pass，质量门pending、exam未执行，原草稿已证熊→態更正单列。fresh=`80be790f8c42479493d537bae62d6469`运行中，固定两级缓存三书重跑待核；首次包装漏参和错误解释器的记录保留，未冒充最终回归。仅能力及该隔离样例成立，默认、行界类、整书与Goal不闭环，196／197不实施，两本新留出书未验证。



### 2026-11-15 病例348 fresh、三书与宿主最终边界

三书固定两级缓存管线／QC均0、missing_real0/0/0，nav10／96／40与各导航目标章首已读。输入structure／Popo／Stage1缓存保持；三书无bca_insert_text候选，XHTML、图片、MD／TeX、nav及比较与346同输入一致。英文id8价格行与第三id482注节标题为既有格式缺口，第三4项比较差异逐项相同，不归入348也不关闭。首次包装漏参数、helper导入与父目录错误保留，未计作产品失败。

fresh=`80be790f8c42479493d537bae62d6469`／`9a9c976a20ae493bbdf47d0f1a8f8f0c` completed，147工具／35图、零真实写入，42文件work／frozen／controlled一致，67指纹、固定baseline／PDF保持，root0／SDK清理；seq84实际读取封底正确DOM，主Agent从冻结副本读回完全一致。源65预览不变，新增41只读预览，共106；`fresh-host-audit-final-v4.json` valid=true。QC0、格式／链接pass，质量门pending、原草稿已证熊→態更正、exam未执行。

基线比较误取更早approved-three已纠正为prepare实际固定的default-r1 work，42文件与prepare清单全等。进程命中经完整命令行证明为审计脚本自身及启动器父子，最终按精确脚本路径排除后为空，未kill任何进程，初次失败与修正证据均保留。fresh另证原页两个U+2026而三格式一个，主Agent已亲读局部图，列349；p44 equation和旧封底裁切仍开放。仅通用锚点能力与受控样例成立，默认另跑，行界类、整书与Goal不闭环。



### 2026-11-15 病例349单个省略号源字恢复（隔离样例与fresh已验）

主Agent亲读p171局部原页，确认 `中國……朱鎔基` 两个U+2026；Stage1／Popo 1527均只有一个，且 `_convert_punctuation` 保留两个，故不是348渲染缺口。隔离副本仅对1527执行aggressive单块更正，备份=`20261115-043147-acd8`；render备份=`20261115-043151-4a64`，其余1530块及来源字段、structure、348行序不变。

EPUB／MD两个U+2026，TeX两个连续 `$\ldots$`，均只有目标一处新增；real_loss=0、display_change=1。controlled=`6321f82c568448eba64e025e1315f6fc`；fresh=`14b453f5ee2f482a9ac7f2ed3b220df5`／`66b2353fd4464ac4a473f8825bbd6f03` completed，74工具／29图、零真实写入，42文件一致，root0／SDK清理、匹配进程为空，源65预览不变、fresh共99。`fresh-host-audit-final-v2.json` valid=true。workflow与当前版本差异单列，启动快照与348 fresh一致，不冒称全版本匹配。未改生产代码或冒称重跑1291／1292项，仅该隔离源字样例成立；来源类、整书和Goal不闭环。



### 2026-11-15 病例348默认R1反证与受限行界工作流（R2与fresh已另项登记）

默认R1 attempt=`9e57af72e50d49419fe377e5ef91edf3`／readout=`583f388ef5c949e49f3ddb6bfd1399c4` completed，173工具／36图，未调用popo_insert_text，1526与实际EPUB仍是39字粘连段；写审计23 dry／21 apply、独立配对=false。受控348成功不能代替默认路径。

`workflow.txt` 现仅在页图证明独立来源段（非自然换行）被OCR合并时，先保留真实首行及原source_id/bbox/type，再 `popo_insert_text(type=text,level=-1,after_id=原块id)` 插入后续原行；多行沿新id锚定，bca_insert_text/bbox=null不伪造几何，stage1_only与缺原字仍走原路径，不合成未读文字。提示契约先RED后GREEN，runtime61项及 **30文件1292项、11强制链全0、missing=[]**，R2从同一固定草稿验证中。

主Agent另读p89／p7原图，确认R1把原有“陼”“哈”误改成“阶”“海”，不是已证更正。`default-r1-source-triage-v2.json` 保存前后字段和图证，嵌套图注跨格式同步另案；目录行断仍由index-lines＋pre-line反驳。整书、来源类和Goal不闭环，196／197不实施，两本新留出书未验证。


### 2026-11-15 病例348默认R2、350源字恢复与351跨格式同步

348默认R2 `b300916c1a104527a6653052db486fa0` 已自主拆开封底署名两行并以真实after_id定位，EPUB／MD／TeX读回正确。fresh=`a2b37a83b6d2433ab5fdd39f3c6cf9d3`／`5d24e88668f04dcd91cacb40f009cb75` completed，103工具／42图、零真实写入，48文件、67指纹、baseline／PDF与默认一致，root0／SDK清理、进程为空；`default-r2-fresh-host-audit.json` valid=true。只称该默认行界样例成立，整书不接受。

350直接读原图证实“第三陼段”“一且”“中南哈”，不能按常用词或简体自然度改原字。隔离副本只恢复723／1454原文；update=`20261115-050102-a7fc`，structure_rebuild=`20261115-050717-8ad1`，render=`20261115-051146-e57f`。723为h4而非nav缺项；`real_loss_total=2` 为撤销误写，已解释。1532仅同步已有裁图元数据，不是新裁切。fresh=`e37f53e3b05940659f5c6246723b73de`／`9d63c23875664bc188d00533e446a08a` completed，94工具／17图、零真实写入，48文件与67指纹一致，root0／SDK清理、进程为空；`fresh-host-audit.json` valid=true。插入图source_id重复和零高bbox开放，来源类不闭环。

351的根因为 `_prefer_popo_page_content` 排除嵌套image_footnote。现仅对contd=-1、唯一父图、image身份与同页来源关系、`.fn数字`后缀、图内或图后几何及唯一同位置text原块同步EPUB渲染副本；table_footnote与歧义不动作，不改原块身份。真实generate_epub正反例先RED后GREEN；前页50项OK，完整链 **30文件1294项、11强制链全0、missing=[]**。

三书固定缓存管线／QC0、missing_real0/0/0、nav10／96／40。本轮已逐条读三份nav与各导航目标正文开头，与346同输入三份读回文件逐字一致。英文id8价格行、第三id482与4项历史比较差异保持，`all_formats_consistent=false`；不能写成三书全格式通过。351未另做默认全书回合；真实负例受控重渲已核350→351正文与来源不变。独立fresh=`8a02ae953fb84e7eaf2d52dfe4db4a70`／readout=`0df5e12d41644bcb8f26174fe65364d9` completed，114工具／47图、零真实写入，48文件、67指纹、baseline／PDF一致，root0／SDK清理、进程为空，`fresh-host-audit.json` valid=true。fresh误建议把原“陼”改“階”已被同会话页图驳回；p103题签、列表段界与重复来源身份仍开放。仅称通用窄能力、真实负例与宿主复核，不称注文类或Goal闭环。

### 2026-11-15 留出书筛选的证据门槛

《中国国家治理的制度逻辑》《墓碑》《天地翻覆（上）》《1844手稿》《Integral Calculus Made Easy》《Born a Crime》《Feeling Great》《材料热力学II》《Condensed Matter and Crystalline Physics》与MIT另一文件《Thermodynamics of Materials I》均查到旧调试／回归产物，不算未调试留出书。排除路径与后续合同见 [留出书筛选报告](../_regress/holdout-next/REPORT.md)。目前没有复制输入、普通草稿、默认BCA或新书上传；需要用户补充两本高质量PDF，不能用旧书新副本凑数。351 fresh及两本新书默认／fresh均仍开放，未commit/push。


### 当前阻断：两本留出书输入不足

351独立fresh与宿主审计已完成；两本真正未调试的新书仍未找到，候选均有历史产物。Goal标记blocked，不宣称完成。恢复需用户提供两本高质量PDF路径，再登记SHA、暂存并跑普通草稿→默认BCA→独立fresh。排除证据见 [留出书筛选报告](../_regress/holdout-next/REPORT.md)；当前无后台模型任务。


### 2026-11-15 两本新留出书的当前验证阶段

用户提供《新教伦理与资本主义精神》《不能承受的生命之轻》《白鹿原》，先在 `D:/My_Library` 分书建档，再复制 `_regress/holdout-next/inputs/`；三书库内与暂存SHA一致。前两本扫描版作留出书，第三本无书签／有文字层保留复验。现有MinerU云端vlm小样覆盖封面、目录、正文、注文并实际读回；Unlimited OCR2缺本机AK／SK，未真实联调，未冒称MinerU4。

韦伯256页普通草稿203秒、昆德拉400页普通草稿389秒完成，均QC黄灯／missing_real0，EPUB nav17／22、零断链；实际章首及MD／TeX尾部已读。源页样本在告警前固定，见 `holdout-next/source-samples/samples.json`。两本默认 `f086dd74ff9646e2b0bee5c665ebafe3`、`107f57bb5013469c84bae7d091772ee0` 正在运行；prepare的源文件、baseline、清单与PDF均一致，67源码指纹匹配。当前只验到普通草稿与运行输入，未产生默认／fresh整书结论，Goal未完成。


### 2026-11-15 两本新留出书fresh反证（验证完成，泛化未收敛）

韦伯 fresh=`e2562fbe8987489db400bc95776b47af`／`2055e7b02e7341a785d49ae9f9756822`，104工具／27图；昆德拉 fresh=`603329cca883410abbb9049ddce7da5b`／`9eba6e76f2a54e46b72ee141468d5f44`，123工具／35图。均零真实写入，work／frozen／default一致，原普通baseline、PDF、既有预览及67指纹保持，root0／SDK清理／匹配进程为空，宿主审计valid=true。valid只证明复核完整性，不代表书被接受。

韦伯源页p3证实版权页OCR事实错误，另有可见 `\*`、TeX注节层级及部章跨格式问题。昆德拉源页p383／385证实“一／二”漏行，p293／343证实第六／七部部号＋部名两行，p276／393／394→395证实contd误并；标点、独立②、CIP非注marker和后序重复标题另存。两本均质量门pending、book_accepted=null，exam／TeX编译未执行。完整证据见 [留出书报告](../_regress/holdout-next/REPORT.md)；不宣称同类问题无需手工兜底，第三本白鹿原全量复验尚未启动。


### 当前阻断：新书反证后的范围决策

两本新书的默认／fresh／宿主审计均完成，但整书不接受，泛化未完成。后续注文身份、部／章层级与OCR漏行需重新限定专项或批准产品语义；不再追加无边界修补。第三本白鹿原保持未调试。Goal blocked，非完成；详见 [留出书报告](../_regress/holdout-next/REPORT.md) 与根HANDOFF 230–232。


### 当前恢复与下一轮验收口径

用户批准继续，Goal恢复active。本轮盘点不宣称类收敛：旧三书逐点修收益降低，但新书仍证漏行、源字错误和段界误并，不能把剩余问题写为少量可接受。下一轮优先一个有跨书证据的段界根因，先RED→GREEN、强制链、真书三格式、默认＋fresh；漏字／漏行仍按来源证据分诊，不猜补。白鹿原保持未调试，待方案稳定后复验。详见根HANDOFF 233。


### 2026-11-15 病例353：显式Notes括号编号跨页段界

真实韦伯364／365为独立来源、contd=-1的 `(4)/(5)` 注文，显式Notes段界守卫未覆盖括号编号，被 `_render_popo_body` 自动回捞合并，MD／TeX继承；EPUB raw路径正常。现仅在该分支增加括号编号匹配，不改 `_FN_MARK`、注文身份、普通正文或显式contd。

真实RED→GREEN后，30文件 **1295项**、十一强制链全exit0；旧自定义计数按真实日志修正，不重跑冒充。韦伯隔离重渲MD／TeX目标分段恢复，EPUB正文与图片不变、real_loss=0、原始字段不变。三书固定缓存QC0／missing_real0/0/0，nav10／96／40及章首已读，历史格式差异保留。

353后默认 `766d1f02cac142b5a596161cc35a551c`／readout `a1cd887f82a14394a110c5cdfb9d8cd5`、`4239f4f288184d6f9ecdcd1b47e1cecd`／readout `d55341e225c9462a927b5a5e678f23c7` 已completed。24／28文件work／frozen一致，baseline／PDF与67指纹不变；17／30项nav及目标章首直接读回，目标注（4）／（5）在EPUB／MD／TeX各自独立。QC0／链接pass不等于整书通过：默认写审计分别有未配对项，real_loss=5／1、格式fail／质量门pending保留，昆德拉TeX目录表实际存在而近似检查误报，p214仍有伪文字。新session readonly fresh=`0760c63643114a4390d136a995892171`／readout `063fb81a411d4fd186ca33cfa26308e3`、`14da7c70ddc64fe6b09daf96d6f84d29`／readout `c70b8ba976ad4022835d649b3b268d86` 均completed。99／142工具、零真实写入，24／28文件work／frozen／default一致，baseline／PDF与67指纹保持；root0／SDK清理、匹配进程为空，宿主审计valid=true。fresh不接受整书：主Agent直接读韦伯p27／p2确认标题①与手写附属物缺口；昆德拉fresh再证伪文字、来源行及段界问题，主Agent读MD／TeX确认后记1961→1962、1969→1972误并。353目标以外反证不关闭，不称段界类或Goal闭环。独立代码审查发现legacy负例换行盲区，已改正面断言；内存移除 `preserve_notes_order` 后目标RED，真实25项GREEN，最新 `validation-review-fix/summary.json` 为本轮30文件1295项／十一链全0。初次中文计数误读已按原日志修正，未重跑冒充；生产守卫本身无Critical／Important发现。白鹿原已启动全新普通草稿，尚无默认／fresh。证据 `_regress/holdout-next/case353-explicit-notes-boundary/`。


### 2026-11-15 病例354：延迟contd复核必须保留源文本

白鹿原普通管线暴露 `stage2_hybrid.py:319` 将None解包并回退，实际缺structure／Popo／MD／TeX，不能拿外层完成信号冒充成功。根因是短而未完候选的第一轮兼容校验有源文本，最终复核漏传导致None。三块最小回归在旧实现同处RED；修复后复核携带源文本，失效候选不合并／不中止，合法短续段保持。convert69项、**31文件1364项、十一强制链全0**。

白鹿原复用固定OCR缓存后完成三格式，QC0／missing_real0，实际46项nav与章首已读；TeX仍有3条装饰行告警，其他来源／层级／注文问题不关闭。三书固定缓存QC0、missing_real0/0/0、nav10／96／40，相对353 real_loss=0/0/0，Stage1／Popo／structure不变。本轮默认从固定普通草稿运行，fresh未做；这不是段界类或整书闭环。证据 `_regress/holdout-next/bailuyuan/REPORT.md`。


354默认=`5622f63dd5cf408080e9d05020befdce`／readout=`954d6723cdd94e15847be25ce5bc6fe9` completed，52文件与frozen一致，67指纹／baseline／PDF保持；46项nav及章首直接读回。格式覆盖pass但质量门pending，写审计19 dry／35 apply／9配对，比较real_loss=3为点线→省略号，非逐字同形。默认报告的日期缺失实际仅EPUB，MD／TeX有原文；封底伪文字与扉页局部来源仍开放。fresh=`c74f35313f494a41a4b110fc2f7d94c7` readonly运行中，整书／Goal不接受。


354白鹿原fresh=`c74f35313f494a41a4b110fc2f7d94c7`／readout=`bb96c2b35d2244fea35af18a4cc0a927` completed。97工具、零真实写入，52文件work／frozen／default一致，baseline／PDF与67指纹保持，root0／SDK清理、匹配进程为空，宿主valid=true。原普通块445及三格式复核推翻p160漏失误报，p645竖排题字未保留仍成立，p646签名不应以 `第播` 代替。p5真实裁图在三格式同SHA但原短语不可检索，图像来源与文字检索分开记录。QC0／nav46／链接pass／格式pass不抵消这些来源反证，整书不接受。下一步分诊非空源页／空框误作跨页吸收的检测与默认执行；段界类、来源类和Goal不闭环。


### 2026-11-15 病例355：无Popo块页的默认来源取证

默认354只读少数无Popo页便外推其余吸收；p160未读图且全轮未用pdf_read／page_dossier。实际该页PDF文字层129字符，Stage1为空框、Popo为空。候选workflow曾要求 `pages_without_popo_blocks` 每页做page_dossier＋pdf_read＋真实页图，以首／末独特句核Popo／三格式，禁止抽样外推，缺文字层仍读像素。只改默认取证约束，不改来源块门范围或自动匹配。

新提示测试RED→62项GREEN；`case355-validation/summary.json` 为31文件1365项、十一链全0、missing=[]。三书固定缓存QC0、nav10／96／40、比较real_loss0/0/0、缓存不变；读回与354同SHA。默认 `default-after355` 与fresh须实际证明工具执行和缺口处置，不能称来源类收敛。


### 病例355纠错与回退

普通块445原本就包含p160目标段，plain／354默认／355默认三格式均有，fresh354漏文结论不成立。355实际只更正“由于”→“由了”，没有插入新段。新增逐页提示及测试已撤回，workflow与354启动SHA相同；回退后31文件1364项／十一链全0，runtime61项OK。fresh355使用候选启动快照，当前回退版另列，不混写。真实p645、签名、EPUB段界和其他来源问题保持开放，见 `_regress/holdout-next/bailuyuan/REPORT.md` 最新纠错段。


### 病例355 fresh、版本边界与D1错序

fresh=`02e9cfad87d34ffe80d36807f5f29341`／readout=`657535ebe5314b2b8671d952d177b197` completed，174工具、零真实写入、32文件与默认／frozen一致，原baseline／PDF不变。启动67指纹与355默认相同；当前workflow已回退354，故valid=false差异单列，不抹掉其余宿主证据。

26页中p160由445承接，漏文误报排除。主Agent直接核p313／314、Popo823–826和三格式：p314页首825误标header并排在824后，contd=826，实际EPUB形成3888字错序长段，MD／TeX同型且缺省略号。需另案定义可审重排与段界语义，未自动清contd／删块。p6底行、p7日期、p645题字、OCR与作者简介段界仍开放。整书与Goal不闭环，未commit/push。


### 病例356处置边界

`running_head` 已把825列为high候选，现有检测不缺失，不新增重复检查。`contd_chain=0` 不证明来源页序正确。popo_remove／popo_insert可按before_id／set承载真实来源块，但未实际改D1；重排须同时核823未完句、825省略号及824／826正文归属与contd，不能只移动／清关系。自动重排的新语义需另行批准，本轮不新增生产代码。当前以354已验证workflow为准，整书／Goal不闭环。

358默认D1只读更新：1675保留source_id1352与原文字／bbox，却仍 `source_label=header`，823未指向1675；原825.contd=826随移除消失，三格式仍把页首续行并入下一段。仅移动不是可审修复；省略号不从OCR缺字猜补。角色、续接与独立段界须分别用原页证据处理，自动重排不实施。证据 `bailuyuan/d1-reorder-evaluation.json`，未改D1。


### 病例357：已恢复page_number来源文字的raw EPUB送达

白鹿原p7原页底部 `2013年8月` 在Stage1原块43为page_number，Popo1675已恢复text。354默认的MD／TeX含日期，EPUB `front_05.xhtml`却缺失；`_prefer_popo_page_content` 的原块类型白名单是直接缺口。

现只有同页唯一bbox、数字原索引与Popo `source_id` 后缀、原文一致，且Popo为text／`source_label=text`／contd=-1时，才把raw渲染副本恢复为text。其它页码、来源／文字／位置歧义不动作；不改Stage1、Popo、structure或注文身份。

- **TDD与真实形状**：新增正例首次 `changed=0!=1` RED；首次整数_idx夹具虽单测转绿，真实重渲仍缺日期。实际 `_classify_blocks_by_page` 会把索引写为数字字符串，修正为真实 `"43"` 后再次取得RED，再仅接受数字字符串。非法索引、原文不同、来源不符、contd、重复候选和重复raw位置负例保持隐藏。两项新增测试所在专项52项OK；`case357-validation/summary.json` 为本轮实跑 **31文件1366项、11强制链全0、failed=[]／missing=[]**。包装器导入及自定义计数失败均有独立日志，未冒充初始通过。
- **受控实物**：`case357-controlled-r2-evidence/` 保存正式render dry／apply。354默认固定副本日期在EPUB恰好一次，位于出版社编辑部之后；MD／TeX SHA不变，Stage1／Popo／structure不变。XHTML仅front_05变化，OPF／NCX生成元数据另列；46项nav及章首、0断链、各格式缺块0，QC黄灯保留。主Agent已读p7原图与三格式；第一次真实重渲无日期／无XHTML变化保留作反证，不以早期夹具GREEN代替实际验收。
- **回归与边界**：`case357-fixed-pipeline/` 三书本轮实际跑 `--skip-mineru --skip-deepseek`，QC0／missing_real0/0/0、nav10／96／40、相对353比较0/0/0、源数据不变；nav与章首已读。英文id8价格、第三id482注节运行头的各1个EPUB格式缺块与354相同，总格式门仍false，不写成新增或关闭。默认 `default-after357` 首次90420ace…43be在第50步遇供应方MALFORMED_RESPONSE；原session恢复b59ff021…65aae／readout=e942c61c…3a47 completed，不改重试逻辑。44文件work／frozen一致，baseline／PDF／Stage1与67指纹保持。47nav／0断链／章首已读，p7日期EPUB恰一次、MD／TeX同步；实际恢复为1686 `bca_insert_text`，不是本守卫的默认命中证据。恢复段24 apply／22严格配对，质量门pending、比较5／fail与exam未执行不隐藏。D1错序3888字段、p645装饰页未送达仍在，整书不接受。受控fresh=88c5ea2d…30a／48121439…227 completed，114工具／32次render_page、零写入、宿主valid=true且controlled_source_only=true。默认fresh=3b315a89…cd29／e236cd36…f947 completed，独立session、157工具／33次render_page、44文件与默认／frozen一致，baseline／PDF／67指纹保持，零真实写入、root0／SDK清理、进程为空，宿主valid=true。独立确认p7日期三格式与47nav／0断链；质量门pending、比较5／fail、exam未执行。D1、p645未送达仍否决整书；p89原页五个“去”而plain／默认六个已直读，另案。通用显示能力、受控样例和默认另一路径送达不代表默认新规则、来源类、整书或Goal闭环；当前无后台任务。


### 病例358：无Popo块页的真实图像插入缺口（仅分诊，未修）

白鹿原p645有竖排“白鹿原”与星饰，structure已明确back_matter 645–645／keep=true，但Stage1与Popo均0块。357默认已产出完整 `assets/endpaper_title.png`，主Agent亲读；该资产未进入三格式。

真实恢复段三次 `popo_insert(mode=image)` dry-run分别因position／after_id混用、跨页after_id、无块页position=end被拒，均零写入。`_image_anchor` 只允许同页before/after或已有块页的start/end；Stage1 append不能恢复没有Stage1来源的图片。`_merge_popo_visual_blocks` 能按明确保留页范围补视觉块，但没有p645 Popo块可供消费。

因此不能把问题写成“已有能力漏调用”。拟议窄契约是仅对显式keep=true／非noise的front/back无块页，在page与start/end明确、资产／bbox有效时定义页内插入位置并保持块清单页序；不伪造同页来源id、不复用跨页锚点。**尚未实施，需单独决定。** 证据 `_regress/holdout-next/bailuyuan/case358-empty-page-image.json`。本轮无生产代码／书籍改动、未新跑模型或测试，整书／来源类／Goal不闭环。


### 病例359：pseudo_text低置信候选的默认原页复核缺口（分诊，未修）

白鹿原p89原页明确写“连续呼出五个”，引号内跨行共五个“去”；plain块248与357默认块248文字完全相同，均实际写成六个“去”。主Agent已读fresh真实页图及原／成品文字，不是单凭模型报告。

默认首次seq115与恢复seq807的readability_scan均报告该块 `char_run`／`同字符 '去' ×6`／confidence=low，含page、bbox和run_len；但两个默认attempt都没有p89的render_page／pdf_read，也没有对248的popo_update。`_pseudo_gate` 按设计将非high保留为info，不自动判错；当前workflow不提pseudo_text，只强制pending_evidence逐项处置。因此这是**已有候选未驱动原页复核**的默认执行／约束缺口，不是需要新增某个字数的专用识别器。

`workflow.txt` 现仅新增：pseudo_text即使confidence=low／info也不当作已证无误，按page/block_id核pdf_read文字层与实际页图；合法重复保留，真实多字／少字按既有aggressive单块更正；不按run_len自动删字、不自动改型或删块。扫描阈值、门禁级别和注文身份不变。新runner测试62项中8个缺失token RED后62项GREEN；`case359-validation/summary.json` 为本轮 **31文件1367项、十一链全0、failed=[]／missing=[]**。三书缓存QC0／missing_real0/0/0、nav10／96／40、比较0/0/0、源不变，旧格式缺块保留。证据 `case359-pseudo-text-default.json`、`case359-workflow-validation.json`，workflow SHA=`01ab8840…328`。**默认BCA与fresh未启动，p89未改；提示候选不等于默认执行、来源类或Goal收敛。** 当前无后台任务。


359补充受控样例：`case359-p89-control` 仅以既有aggressive通道把248的六个“去”恢复为原页五个，原图SHA保持，独立dry→apply与三格式正式重渲完成。EPUB／MD／TeX实际均五个，其它字段／块、Stage1、structure不变，缺块0、链接pass、248的char_run消失。对照357默认字符−1、missing_5grams=1、display_change=1；real_loss=0不写成无差异。证据 `bailuyuan/case359-p89-control-evidence/`。**仅隔离样例已修；默认357与原baseline未改，默认／fresh未启动，来源类与Goal不闭环。** 此次未改生产代码，不冒称重跑1367项。


359当前调度更新：`default-after359` 已从最初普通草稿启动，attempt=`0f88312b88654b73ac4a2f9296d37c97`，whole-book／write，未注入p89答案；fresh未启动。该回合支持停止／恢复，启动或部分写入都不证明提示生效，须待readout、实际三格式与独立fresh。当前有后台默认任务，未commit/push。


### 359默认回合与本轮复盘边界

359默认 `0f88312b88654b73ac4a2f9296d37c97`／readout=`0d6359a23c1c4f0885bd749d0e4df159` completed，32文件work／frozen／readout一致，baseline／PDF与67指纹保持。p89实际pdf_read seq378、render_page seq385／392／399，aggressive dry404→apply409；EPUB／MD／TeX均五个“去”，六连为0。workflow SHA与当前 `01ab8840…328`相同。写入审计20 dry／19 apply／16严格配对，3次apply缺独立同请求dry，模型“全部一一对应”自述不采纳。readout质量门pending、格式fail、比较real_loss=2／fail、exam未执行，book_accepted=null。D1 3888字段仍错序，p645未单列保留，358／D1不借359关闭。证据 `bailuyuan/default-after359-{target-audit,d1,write-audit}.json`。fresh未启动。

本轮Goal因58h18墙钟预算耗尽由宿主blocked，非用户手动取消，也不是完成。方向仍是来源保留／窄修／三格式读回／独立fresh，但局部收益不等于整书泛化；下一轮优先新书小批量验证与共享根因，不继续逐页堆病例。

四本新书已在 `D:/My_Library` 分书保留原名PDF，SHA一致，无库内EPUB覆盖：金陵225页／4书签、Innocent196页／无书签且有文字层、苏联兴亡872页／855书签、围城368页／10书签。样页均已亲读，可辨读；未跑OCR／BCA。元数据与样页见 `_regress/holdout-next/library-intake-r2.json`、`intake-r2/previews/`；当前仅建档候选，不是留出验证通过。


359 fresh=`32d5813d066e4812b38d07bfba965132`／readout=`91e7920bfc534fdb9bccd020720702cb` completed。独立session、132工具／56次render_page，32文件work／frozen／default一致，baseline／PDF与67指纹保持；源37预览不变、fresh97，零真实写入、root0／SDK清理、匹配进程为空，宿主valid=true。readout仍质量门pending、格式fail、比较real_loss=2／fail，exam未执行，book_accepted=null。fresh另证扉页／封底肖像、p645、来源标点与段界／版式问题，不抵消p89已修事实，也不接受整书。证据 `bailuyuan/bailuyuan-fresh-after359-host-audit.json`；当前无模型后台任务。


### 病例358实现与受控实物（默认／fresh进行中）

`bca/image_asset_tools.py` 现在仅对唯一明确keep=true、非noise／非正文且原块页序单调的无块front/back页，按邻页边界插入有效图片。其它无块页、歧义范围、非单调页序继续原拒绝；同页before/after、资产与文本插入路径不变。

新4项工具测试先RED后GREEN，覆盖有／无前块页序与keep=false、noise、未明确范围、非单调页序。`case358-validation/summary.json` 为本轮 **32文件1392项、十一链全0、failed=[]／missing=[]**。三书固定缓存QC0／missing_real0/0/0、nav10／96／40，XHTML／图片／MD／TeX与354一致，旧格式缺块保留。

受控p645使用357默认已核真实资产，同SHA复制入隔离副本；insert与render均独立dry→apply。EPUB back_00、MD、TeX各一次同图，页645在646封底之前；其它块、Stage1／structure不变，缺块0、链接pass。nav仍46，无新增“后环衬”项，不能把图像送达写成新导航。证据 `bailuyuan/case358-empty-page-control-evidence/`。

358验收更新：受控fresh `7b9dd14a33534d978f87b1d28063b9bc`／readout=`95cad31bfb3d4838bb3611645b1ebcf6` completed，55文件／67指纹一致、零真实写入、宿主valid=true（controlled_source_only）。默认 `5e3c86958c414b2297f2333b9799817a`／readout=`28213f4b4f5740458f668e7fbbdbf47f` completed，新增锚点实际形成p645图像块1676，三格式同SHA=`457d46dd…43`，47nav／0断链及章首已读。23 dry／21 apply仅12配对，模型全合规自述不采纳；比较4项保留，整书不接受。D1删插后顺序改善但续行仍并入下一正文段，角色／省略号／段界另案。默认fresh=`b86a2fecb92b4996a07f08402832c610`／readout=`0af4ce51f72c4fbcb893599c05621464` completed，独立session、35文件work／frozen／default一致、零真实写入、root0／SDK清理，独立确认p645图像与47nav。启动67指纹与默认相同；后续360修改stage3，故当前host valid=false仅该文件，snapshot审计保留，不能写成同版本通过。fresh仍证扉页、肖像、来源行与段界缺陷，整书不接受。

### 病例360：单字符章题与下一章包含去重（受控已验，默认待验）

金陵默认／fresh证实十（p125）与十一（p137）在Popo和structure中有独立章界，却被 `_render_popo_body::_similar` 的互为包含判重吞为一章并改名十一；不是OCR或整树丢字。现仅单侧一个归一化字符且文字不同不吞章，归一化相同与长近似标题去重不变。

真实目标RED先因两个控制误设标题保留首项而伴生2失败，按既有“更新为较长原始标题”契约校正控制后仅目标1 RED；修后导出98项全绿。`bailuyuan/case360-validation/summary.json` 为本轮 **32文件1395项、十一链全0、failed=[]／missing=[]**。

受控 `jinling/case360-controlled` 正式render dry→apply，仅改产物，Popo／structure／Stage1不变。EPUB十／十一各自chapter009／010及正确章首，MD／TeX同步，22nav／0断链／格式pass；与修前默认比较real_loss=0。QC27、原草稿比较109及fresh报告的contd误并、未闭引号合并和封底双图不借本修关闭。三书缓存最终有效 `jinling/case360-fixed-pipeline-r4/` 管线／QC0、missing_real0/0/0、nav10／96／40、比较0/0/0，正文XHTML／图片／MD／TeX与358一致，旧格式缺块保留；nav全量与章首已读。早期辅助启动失败保留日志。360受控fresh=`c8d08b6be6674fa9bf86231efe9c295d`／readout=`4dafaacc0a6d45499e7ac2eba0f99946` completed，宿主valid=true（controlled_source_only）、零写入，独立确认22nav和十／十一独立章首；其它来源／段界／双图反证保持。360默认=`28c14afdf08246579d44e9cb60a0f663`／readout=`47bd9ff528d24a9889ed03e6f2bbde98` completed，实际21nav及章首全读，十章独立chapter009；24 dry／31 apply仅18配对，QC原草稿27、比较109、页脚／段界残余保留，整书不接受。独立fresh进行中，不称类问题或Goal收敛。361现有 `_prefer_popo_page_content` 对真实归档图／表的57项测试中仅2个目标RED，恢复／缺账／坏账／排除范围负例保持；生产守卫尚未实施。

### Innocent默认／fresh与361原始视觉回捞分诊

Innocent默认 `5c7aa828c8c548d398c2da5557439e38`／readout=`a7c4b943173d4de7868f10caf376e51a` completed，19nav／0断链／格式pass、QC0，比较47项保留，写入52 dry／54 apply仅38严格配对。fresh=`c73b9ad6e55d4ddf8f5382ffbe354c36`／readout=`4825a67e62e04f5cac4109ef90371b73` completed，24文件work／frozen／default一致、67指纹／baseline／PDF保持、零写入、root0／SDK清理，宿主valid=true。原页直接确认p196竖排ELAND缺口，章号／目录行／标题重复等保留，整书不接受。

原始视觉回捞有跨书证据：Innocent p8 table `innocent:16` 移除后实际EPUB仍输出地图标签表；金陵 `jinling:1916` 旧封底局部图移除后仍与新完整图并存。MD／TeX均无同样回捞，当前Popo只有替代视觉块。归档存在移除后恢复史，不能按归档一律删原始来源；需当前状态、唯一原始索引／页码与真实账本同时成立才可评估EPUB渲染副本抑制，缺证不动作。361仅分诊，未改代码／书籍，待360运行结束另行决定。

361实现与双书受控更新：`_suppress_superseded_raw_visuals` 仅对真实移除账本中当前未恢复的原始image/table，按书stem、索引、页码、类型及明确保留非noise范围抑制EPUB渲染副本回捞；缺账／坏账／恢复来源及文本不动作，源文件不改。57项测试由仅2目标RED转GREEN，`bailuyuan/case361-validation/summary.json` 首轮为 **32文件1400项、十一链全0、failed=[]／missing=[]**；非法source_id类型负例加入后前页58项全绿，`bailuyuan/case361-final-validation/summary.json` 最终 **32文件1401项、十一链全0、failed=[]／missing=[]**。`jinling/case361-fixed-pipeline/` 三书管线／QC0、missing_real0/0/0、nav10／96／40、比较0/0/0，正文／图片／MD／TeX与358一致，旧格式缺块及nav／章首读回保留。

金陵受控readout=`fe569e7a700a4349bb67eeda7b965935`，EPUB只剩完整封底图，MD／TeX同图一次，旧图0，即时比较real_loss=0；QC27及原草稿109不关闭。Innocent受控readout=`ed97d9027eec486c8a04802bdf3982f0`，原始地图表0且三格式真实地图各一次；即时比较4项为文字标签转真实地图，实际图已读，不可检索及比较false保留。两受控fresh已完成：金陵=`2ee54ff7b1164721993d34c56552c319`／`3c2aa3085c044d14be50013ce16be3d4`，Innocent=`7add22ad20cb44f0983cf03511d56295`／`a2f491060a604f8e886a97b535de02b3`；零真实写入，冻结／baseline／PDF保持，目标回捞消失。当前宿主valid=false均仅因后续361类型修正的stage3差异，非零版本差异不冒称。章首错位／段界／章号／社标等其它问题保留，整书不接受。Innocent默认进行中，携带真实账本不等于默认自动闭环。

361合法替代补充：首次Innocent默认 `869a11a6522347bdb699665737b51c5c`／`50606d4486d340818b086edfddac72c8` completed，实际front_03同时有原始标签表与地图图，table17是合法render_as_image而非已删除，原账本守卫不命中。新增 `_suppress_superseded_raw_visuals` 接受真实有效表格转图，核书stem、source索引、同页table、主块／block_ids／pages和实际资产，无账但合法替代也可抑制；无效／普通表不动作。60项测试GREEN；受控 `case361-r2-controlled` readout=`60f7ac9d38f547f7b8625a2d385d945e`，未带移除账本，实际表0／地图1，源不变，4项标签转图差异与不可检索保留。最终 `case361-r2-validation/summary.json` 为 **32文件1403项、十一链全0、failed=[]／missing=[]**；`jinling/case361-r2-fixed-pipeline/` 管线／QC0、missing_real0/0/0、nav10／96／40、比较0/0/0且与上轮相同。361默认r2=`325cca070ae04a2d9cf68718c8e4f8b7`／`0ee8be1833e646b59717eac71a22d78e` completed，实际front_02仅真实图、原表0，合法marker日志命中，Stage1与plain一致；QC0／18nav／0断链，格式仍报table17标签文本missing1，比较46／pending，15 apply仅10配对。独立fresh进行中，不称类／整书／Goal闭环。360默认fresh=`16708e9b832b4fb2a458fae137175705`／`5cac7a1108f04d87b73fee628faa2d18` completed，确认21nav及十章，封底定价／页脚缺陷仍存；宿主原valid=true，361后当前重算false仅stage3变化，启动快照与默认相同，均如实保留。


### 病例362：真实footer恢复后的EPUB送达（既有通道，受控已验）

360默认金陵封底定价块1617为 `type=footer/source_label=footer`，原页与原文明确，MD／TeX有而EPUB无。根因不是需新增matter_text角色，而是现有恢复footer路径要求Popo为text；真实footer原索引、唯一bbox和原文不变时允许恢复text，未恢复普通footer保持隐藏。初拟扩matter_text已被测试否决，未实施。

受控 `case362-restored-footer` 仅将1617 type=footer→text，source_id／source_label／原文／bbox不变；独立dry→apply及render dry→apply后，EPUB定价恰一次，MD／TeX各一次，与360默认即时比较real_loss=0，Stage1／structure不变，readout=`348d4c6c33e54a5a8db76f7a34c9aeaa`。工作流仅新增原页证实的真实原始footer恢复type=text的指引，runtime63项RED→GREEN，真实通道11项正反例通过。362 `case362-validation/summary.json` 实跑 **32文件1406项、十一链全0、failed=[]／missing=[]**；三书缓存管线／QC0、missing_real0/0/0、nav10／96／40、比较0/0/0且与上轮相同。默认与受控fresh进行中。361合法替代fresh=`d278156388ca44a38de5f12adb65bb3f`／`15c57b6382c34b998f4f225d68613b02` completed，零写入、地图仅真实图，当前宿主false仅362 workflow版本差异；其余来源／段界开放，整书／Goal不闭环。


### 2026-11-16 病例361–363：来源图像、恢复footer与章号读回边界

361最终有效链仍为 `bailuyuan/case362-validation/summary.json` 的 **32文件1406项、十一链全0、failed=[]／missing=[]**；本轮没有新生产修改，不冒称又跑完整链。Innocent新默认fresh=`b3d23ae762b04b0b81bea8e169ddff4a`／readout=`b85857d7abc341e1b6e55427b77a5dca` completed；独立session、94工具、24文件work／frozen／default一致、原普通baseline／PDF／67指纹保持、零真实写入、root0／SDK清理、匹配进程为空，`innocent-fresh-after361-r2-host-audit.json` valid=true仅指宿主边界。主Agent读冻结EPUB front_02：原始地图标签table为0、真实地图img为1；MD／TeX同图SHA=`6cf3ecd2…4220`，实际地图已读。table17的纯文本missing1仍保留：图片存在不等于文字可检索，也不代表整书接受。

362受控的原始footer恢复文本路径有效，但默认 `a179746b90744b5fa88c0f05b364fe82`／readout=`4a2b805fe9dd467c85de0f1d37f2c15d` 没有保留目标1617，而是另插p225完整条码／定价区域图1615；该图SHA=`4d99529e…2c94`，EPUB／MD／TeX同图，主Agent亲读上架建议、ISBN、条码和定价均完整。EPUB封底没有定价文字段，MD／TeX所读定价是版权页另一来源行，不能抵作p225原footer恢复。默认27 dry／31 apply仅17严格配对，QC1、质量门pending、比较109／fail、exam与TeX编译未执行。此次不为不存在的默认footer目标启动fresh，不称362默认命中或整书闭环；证据 `jinling/default-after362-product-read.json`。

363仅用现有 `popo_insert(mode="stage1")`＋`heading_attachments` 隔离恢复Innocent p16章号2，source_id=`innocent:60`、原header标签／文字／bbox保持，目标章题source_id=`innocent:57`，不新增章号导航或重建tree。EPUB为 `p("2")→h2("Be Prepared")`；MD第97–99行是独立2、空行、`## Be Prepared`；TeX第133行实际为 `\chapter*{{\normalfont\normalsize 2\newline}\medskip Be Prepared}`。早期 `case363-actual-read.json` 误取目录首次命中，修正实物见 `case363-actual-read-v2.json`；TeX只核源文本，未编译。受控fresh=`34887c6061c74fa6be7674eb1d871f98` 已启动readonly；这不是默认能力、类收敛或整书通过。

363后续：受控fresh=`34887c6061c74fa6be7674eb1d871f98`／readout=`bd1e87926be24363a908ff583261b0c4` completed，25文件与受控／frozen一致、67指纹／baseline／PDF保持，零真实写入、root0／SDK清理，宿主valid=true。第2章章号三格式送达，但其余12章仍缺；主Agent另读p9／p16原页，不能以受控样例关闭类问题。

原默认真实拒绝是源块不在Popo导致的同页相邻校验失败，不是完全未读页图。workflow现仅要求先导不在Popo时先按Stage1原字／bbox／source_label插回，重读SHA再写heading_attachments，不给不存在块建归属。新runner回归经显式目标FAIL后64项GREEN；`case363-validation/summary.json` 为本轮 **32文件1407项／十一链全0／missing=[]**。三书固定缓存管线／QC0、missing_real0/0/0、nav10／96／40、比较0/0/0，146项nav及章首已读，旧英文id8／第三id482格式缺块保留。默认 `33a1f418f4cb4d74964442577820a316` 从普通草稿运行中；默认行为与fresh仍待验，不称整书或Goal闭环。

363默认R1 `688d9ed9fdb14a9e8a7291f182e4bff4` 未闭合：13章只有第5章EPUB数字5且错在第一段后，合法归属0；7个章号在原Popo本就为text/header，不是已修数量，MD／TeX均缺。两attempt严格配对不全，质量门pending／格式fail／比较47，模型接受自述不采纳。R1不启动目标fresh。R2仅补已存在text先导也须读SHA并建立归属、不按header/page_number排除，缺块仍先Stage1插回。新测试经目标FAIL与探针修正后65项GREEN；`case363-r2-validation/summary.json` 实跑 **32文件1408项／十一链全0**，三书管线／QC0、missing_real0/0/0、nav10／96／40、比较0/0/0，旧格式缺块保留。R2默认=`7815ef3c18434ce9a24c0b32f3f56cbf` 新session运行中，fresh未做，尚不称默认或类闭环。

363默认R2 `7815ef3c18434ce9a24c0b32f3f56cbf`／`a78818fd36b4427ea9c769216cbb56bc` 已完成：13个章号来源唯一／相邻、13归属、三格式均在章题前，19nav／0断链，Stage1／baseline保持。原默认相邻拒绝后使用现有归档＋插回，不放宽归属契约。完整链为 **32文件1408项／十一链全0**，三书缓存比较0/0/0。R2仍有未配对写入、质量门pending和原草稿比较47；R1→R2四项差异已读原页，句中误插数字3的去除有依据，合成标签变化另记，p196真实封底引文缺失仍否决整书。fresh=`f3e92bfa35b4465d990fb99682971ff9` 运行中；只证明默认章号样例，不称类／Goal闭环。

363 R2 fresh=`f3e92bfa35b4465d990fb99682971ff9`／`209625776fe7423f93ed686bcf71388f` completed，37文件与默认／冻结一致、67指纹／baseline／PDF保持、零真实写入，独立确认13章号。但p196黑带、断词、前页段界等仍否决整书；宿主valid=false仅因31份源预览未随冻结工作目录派生副本携带，证据携带不能冒称已闭合。

病例364文字变体补齐运行级移除账本后只新增目标引文，map原表不再回捞；完整黑带图像变体另保留竖排ELAND，三格式同SHA=`4ad7a741…1548`，实际EPUB内图已读，无重复文字，图像不可检索。Stage1／structure不变，与R2比较real_loss=0／added=0、QC0，readout=`4b829283b4974e73a09956a50e4bc67c`。fresh=`843011058635467aa048f618a3f4b165` 进行中。未改生产语义，不冒称重跑1408项链，不称默认或整书闭环。

364首次fresh宿主valid=true但内容否决：0.19裁切低于原空框下沿0.203，末行／ELAND被裁。这是“同SHA／三格式引用／链接通过不等于像素完整”的固定反例。重裁0.205后新SHA=`0a9e835f…0576`，实际EPUB内图与下沿已读；经既有归档＋插图替换，不原地绕asset白名单。725复用为删除最大id后的既有规则，错误探针已纠正。三格式同新图、旧引用0、Stage1／structure不变、比较0／added0、QC0，readout=`8431e10ea53843e5bf82f7971377d005`。修正fresh=`984a8c8b4d6f4ba9aa029a83fa5d11c2` 进行中；不称类／整书／Goal闭环。

364修正fresh=`984a8c8b4d6f4ba9aa029a83fa5d11c2`／`db5e35ad36ca4c9ba7588e9c0d3387d7` 宿主valid=true、43文件冻结一致、零真实写入；独立确认完整黑带引语／ELAND、三格式同图及位置，图像不可检索。仅该受控样例闭合，整书仍有段界／断词／重复标题与TeX未编译等限制。365拟只核省略页图上的待核空框须按原bbox／完整区域重读，同页其它区域不抵消；尚无生产改动或新测试声称，当前已验完整链仍1408项，未commit/push。

### 病例365：省略页图上的来源区域重读

363 R2 p196整页 `image_elided=true／omitted_pages=[1,196]`，随后仅底部条码区域非elided，空框／黑带未按原区域重读。workflow现仅要求省略页上的待核空框／来源区域按原bbox或完整区域重读，同页其它区域不抵消，未覆盖保持待证；不新增检测器。新增runner测试目标FAIL后66项GREEN；`case365-validation/summary.json` 实跑 **32文件1409项／十一链全0**，三书管线／QC0、missing_real0/0/0、nav10／96／40、比较0/0/0，旧格式缺块保持。默认=`cba5d4c998b543d3abfba9d2b3b9bb9d`／`592e40c6a3d040ec82430bb9ec7cf7eb` completed：顶部补读非elided，但仅6章号保留原身份、7个合成化，封底引文错锚p195且ELAND无图，整书不接受。账本证明重复source_id插入先于归属歧义，病例366拟评估精确冲突拒绝，未实施。fresh=`42e5fde312e44917b2a187b1bca449bc` 运行中，不称类问题或Goal闭环。

365 fresh=`42e5fde312e44917b2a187b1bca449bc`／`dd5f1eee985743b09b1230713ed4bd92` 宿主valid=true、37文件／67指纹／52源预览保持、零真实写入；仍证运行页眉与封底归属等缺陷，整书不接受。病例366进入TDD：非嵌套Stage1插回若新source_id已在当前Popo，须拒绝且不写盘；先审归档后原身份插回及显式唯一后缀不封死。真实365账本证明重复插入先于归属歧义；新增3项先RED；公开后缀不支持改为负例，未新增API。守卫已实施，mutate109项经夹具修正后全绿，真实plain的innocent:60 dry-run／apply均拒绝且文件不变。`case366-validation/summary.json` 实跑 **32文件1412项／十一链全0／missing=[]**，三书管线／QC0、missing_real0/0/0、nav10／96／40、比较0/0/0，旧格式缺块保留。默认=`4d70c4447c054ba48595970963f8fc9e` 运行中，fresh未启动，不称类／Goal闭环，未commit/push。

366默认 `4d70c4447c054ba48595970963f8fc9e`／`738561a77baa44cf80384370340da1d0` 用章题合并绕过归属：13章题全改、attachment0、原章号仅7个仍在，第3章正文仍夹带3；封底引文错锚p195且无黑带图。22 dry／30 apply仅19配对，整书不接受。工具守卫与1412项完整链是独立收益，不能冒称默认章号收益。fresh=`2a66410761514a3396e3fce2d30f9172`／`1406d265ddff47d9a3d807a1d43af60a` completed，宿主valid=true、零真实写入，另证7个原header章号入正文和第3章6420字长段。367只读、几何受限的章号来源核销仅拟议，不自动新增标题或绑定，尚未实施，未commit/push。

### 2026-11-16 病例368：OCR混用单引号导致的跨页与同页连续误并（确定性验证与受控实物已验，默认／fresh进行中）

366 fresh的第3章 `chapter_002.xhtml` 含6420字长段，原文多个完整独立段无空格粘连。真实Popo64（p22，1207字）／65（p23，259字）均contd=-1，`_should_merge=True`与跨页 `_rule_merge_ok=True` 的精确分支是 `_has_unclosed_quote`；不是短段、句末或小写续行规则。唯一未配对开符号是 `‘genuine antiques'.` 的弯开单引号，OCR把闭引号写成直撇号。原PDF文字层是 `antiques’.`；p22／p23原页已直接读，证明跨页接 `antiques'.` 后完成64段，随后The saddest cases／Far more interesting均是新缩进段。同型扫描仅这一个完整句末误并边界；其它三份固定书的当前样本未见同形。

`_has_unclosed_quote` 现在只对 `‘…’` 增加一个窄闭合形态：词后直撇号紧邻句末标点，例如 `‘genuine antiques'.`。词内／所有格撇号、未闭合单引号、双引号、括号、显式contd、源JSON与合法续接不改；失效代价是少合并而不丢字。三个新增测试覆盖真实跨页→同页三段边界、完整句后仍开的单引号续接与所有格负例。实际RED是102项中仅目标FAIL，其余两个负例通过；修后合并102／导出98／脚注16／前页60全绿。`case368-validation/summary.json` 实跑 **32文件1415项／十一链全0／failed=[]／missing=[]**。

受控副本从366默认冻结work准备，只重渲不改源数据；两份运行级移除账本和预览均按SHA携带。实际EPUB 19个XHTML仅chapter_002变化：原6420字段恢复为1207／259／1596／171／703／1108／1376字七段；MD／TeX同一区域恢复空行段界。源JSON／Stage1／baseline／PDF不变，与修前EPUB比较real_loss=0；18nav／各章首／QC0／链接pass已读。三格式仍各有table17地图标签文本missing1，真实地图不可检索限制不因段界修复消失，不称全格式通过。三书固定缓存管线／QC0、missing_real0/0/0、nav10／96／40、比较0/0/0，全部146项nav及章首已读；英文id8与第三id482旧EPUB格式缺块保留。受控readout=`fc1c444d0138447caac35256fff89245`，独立fresh=`review-case368`与默认 `default-after368` 使用既有bca-dsh-spike环境运行中。首次完整链输出相对路径错误及默认缺SDK元数据均未进入相应执行，已纠正并留 `case368-red.log`。整书、段界类和Goal不闭环，未commit/push。

### 2026-11-16 病例367：章号来源只读核销与369默认执行链

`diagnose` 新增有界 `source_heading_lead_coverage`，仅对原Stage1 header/page_number纯数字与同页正级标题的真实上下／横向相交几何，核精确来源身份、原文／原标签／位置和有效heading_attachments。只报pending，不自动插回、改题或归属；章题合并／合成替代不能抵消原身份。7项覆盖合法SHA＋封存页图核销、缺源、缺归属、过期SHA、普通页码／小节、超大数值／坏内容负例。旧版6项FAIL与宿主tuple／夹具／失效保护修正均留痕。最终 `case367-validation-final/summary.json` 为 **32文件1422项／十一链全0／missing=[]**。

真实plain／366各13（6缺源＋7缺归属），365为7，363 R2／364修正版为0，368只报6个原page_number来源未以原身份恢复；所有work逐文件不变。`case367-fixed-pipeline-final/` 管线／QC0、missing_real0/0/0、nav10／96／40、比较0/0/0；三格式与368逐项同字节，EPUB仅toc.ncx／content.opf生成元数据不同，旧格式缺块保留。

368默认=`5f067a6a00794bdd8caf9405cb7937b8`／`9abd9c70cd424c60b424afb50a24c8a4`、默认fresh=`5de7758352bc4475b680ae072e48abce`／`f537b3152eb547d287b2f67deb74e1aa`、受控fresh=`1cdfdf4f277a4ee9abfbb5fb71817c5d`／`f3ca1ddb8b5849ab8f1101bb41f0c2c3` 均completed。13章号均在章题前，段界目标分离；7个原header、6个bca_insert_text来源不可混称全部原身份。默认fresh独立确认13章号位置，目标段界由主Agent实读冻结三格式为证；另证封底引语区缺失和371／677运行页眉入正文；受控fresh未逐项点名段界，以33文件冻结同字节及实物为证。默认写入26 dry／35 apply仅4严格配对，模型全配对及所谓 `life insurance.Travelling` 粘连均被实际审计反驳。质量门pending、格式fail、原草稿比较45、exam／TeX编译未执行，整书不接受。

369根因：默认368仅1次stage1 list且只读187–196页，没有目标章首页原始读取，也没有popo_diff_stage1，便误称6个来源“OCR漏识别”。363 R2证明原page_number插回能力存在。现workflow仅消费367的stage1_idx/page候选，先读原块并核原页，原块存在就用原身份stage1插回，合成替代须先审归档；不重复插入、不popo_insert_text替代、不合并章题，缺归属重读新SHA再写heading_attachments。新runner测试先明确FAIL（ `case369-red-assertion.log`；先前缺键ERROR另留），修后67项全绿。最终完整链与默认／fresh另验，不称来源类或整书闭环。


### 2026-11-16 病例370：精确书名重复的运行页眉候选

368默认fresh证实371（p110）／677（p192）为页顶书名运行头并入正文，原running_head未报。真实分组只剩这两个text；同名合法书名页title被排除，达不到三页门槛。`_repeated_top_texts` 普通组门槛不变，只在有效正文范围内、两个不同页的非title短串与元数据书名／主书名精确同形时给medium复核候选，合法title不计入，不自动删块。初次漏传body_range helper的0命中已修正为既有 `_contd_render_helpers()`，不新造范围。

新3项取得目标RED后转GREEN；扫描70／扩展75／连续性97通过。真实368仅报 `[371,677]`／pages `[110,192]`／occurrences2，work逐文件不变；另外三书无此新类型误报且不变。workflow仅对该标记候选逐页核原图与角色，确证为运行页眉后才有既有popo_remove的dry→apply，保留Stage1／PDF／归档并读三格式，不按重复次数自动删除。runtime新测试先FAIL后68项通过。`case370-validation/summary.json` 实跑 **32文件1424项／十一链全0／missing=[]**，扫描70项不在包装器内，另跑不虚加；三书管线／QC0、missing_real0/0/0、nav10／96／40、比较0/0/0，旧格式缺块保持。默认效果另验；369早于370，不冒称当时已加载；整书和Goal不闭环。


369默认与fresh收尾：默认=`1beca3b4e9ad4bfcb83308b669b29cc8`／readout=`3788f18b80454eab8f3b746c97425923`，fresh=`8d965a855f9342cfa1206621d4468630`／readout=`c5ed2fcb45144792a0b789520dcce8f1` completed。13个原章号（7 header＋6 page_number）原文／标签唯一且13归属有效，诊断13→0，三格式均在章题前；目标段界保持。fresh独立确认这些来源改善，但封底图形、重复标题、中文标签、tree旧化和质量门pending／格式／比较fail不关闭，整书不接受。默认20 dry／17 apply严格配对0，fresh37文件与work一致、零真实写入、root0／SDK清理、匹配进程为空。此样例不提升为来源类／段界类闭环。新书《围城》已从当前固定普通草稿启动默认BCA，《苏联兴亡史纲》872页／855书签进入独立压力管线；两书均需实际三格式和fresh，不预称留出通过。


### 2026-11-16 病例371／372：新书fresh与长书压力验证边界

《围城》默认与独立fresh均完成。fresh=`ba1e6d78218e4634912104c1c63dadae`／readout=`3e625084ca6a46aa88303fed05366e93`；20个工作／冻结文件、17个baseline、43份归档、原PDF与67个代码指纹一致，31份源预览保持，23份新预览属于只读证据。一次裁图写入被write_denied拒绝，审计须区分尝试、成功写入和允许的预览输出。主机证据 `_regress/holdout-next/weicheng/review/host-audit.json`。

主Agent直接读真实EPUB／MD／TeX和p116／p8／p344原页，确认对白误并、OCR“杨 烽”、章一合成来源、附录重复标题及注720未引用；49条既有binding／49目标／0断链和原草稿real_loss=0不抵消这些问题。fresh所列其余19条contd、未逐框来源和TeX像素排版继续待证，不批量清理或接受整书。实际产物读回 `_regress/holdout-next/weicheng/host-product-read.json`。

《苏联兴亡史纲》872页／855书签的普通草稿为98nav、QC1、链接有效，但格式与1588项质量门不通过。主Agent读p11／19／20／21／22，印刷目录连续到p22而非structure所写p19；后四章正文／nav存在，不能误报正文丢失。Stage1另有p346／348两处英文OCR自检说明污染正文，Popo2140／2143及三格式继承；原页已亲读，均无可读正文、只有轻微扫描杂点，须与缺块、绑定分别处理。默认attempt=`8d31069c4f9546eaaff6923418222011` 已从固定普通草稿启动，baseline65文件／PDF／67指纹已核一致，完整结果与独立fresh另验。本轮只读审计和文档同步未重跑370的1424项链，不冒称整书、类问题或Goal收敛。


### 2026-11-16 病例372／373：苏联默认fresh、目录归属与OCR自评候选

苏联默认=`8d31069c4f9546eaaff6923418222011`／readout=`b61ed70290334e5a8559705b7e1c806d`，fresh=`3816128df9754ffcae8a7275bb0f8c13`／`efe31940654242149dff04032b0040ef` 均completed。默认100nav含三编十八章，主Agent读全部nav及后四章原页／三格式章首，正文标题没有丢失。初次把原Stage1索引当Popo ID的探针已纠正为3821／4119／4571／4820，不冒称缺章。p835三格式实际引用图同SHA=`6d52c591…4742b9`，正文裁图已亲读，不可检索限制保留。

目录实际为p11–22；默认只把范围改到20、toc_entries仍止于第十四章，p21–22文字落入EPUB／MD的 `chapter_000` 伪章而非丢失，TeX目录完整，属于范围／条目／归属不同步。默认QC1、pending1573、格式fail、比较39／fail，21 apply仅8严格配对。fresh另证p2封底QR／条码／独立ISBN与“扫一扫”缺口、正文列表误标脚注、附录层级与p776漏序号；主Agent已读对应原页与实际工具返回，不接受整书。fresh 76文件与默认冻结一致，baseline65／Stage1／PDF／归档184不变，零实际书籍写入；19源预览保持、另增29只读预览，root0／SDK清理。当前仅scan_tools因后启动的373而不同，fresh启动指纹与默认一致。证据 `soviet/default/default-host-audit.json`、`default-product-read.json`、`soviet/review/host-audit.json`、`host-source-target-read.json`。

373仅扩既有 `pseudo_text`：三个明确OCR自评短语共现才给 `ocr_assessment_text` high候选，仍须页图、绝不自动删除。真实593字／659字变体与正常英文／部分短语负例先取得40项中仅目标1 RED，随后40项GREEN；扫描70、诊断242、扩展75、续写链97另跑通过。完整链 `case373-validation/summary.json` 为32文件1424项／十一链全0／failed=[]／missing=[]，不虚构包装器未纳入的计数。苏联／昆德拉／材料热力学各2个真实候选，围城／Innocent为0，work均不变；苏联门禁新增两个pending（1573→1575）。chengshi仅原缓存命中，不把无有效Popo根当无命中。373晚于苏联默认／fresh，不能冒称默认处置或类闭环；目录归属、封底来源覆盖、其它OCR说明形态继续开放，未commit/push。


### 2026-11-16 病例374：目录长尾、真实解析失败与实际交付审计

374真实链路留下完整反证：首次对象 `finish_reason=length`；紧凑数组存在漏外层引号；旧规则兜底25条；未校准分段曾使第四章错锚L1；非目录p5–8曾产生43条伪目录。最终只对连续p11–22分段，100＋110＋111=321条，321个全局层级ID完整，公共234项层级差0，关键条目正确。目录目标套件81/81，完整链 `case374-final-validation/summary.json` 为 **32文件1428项／十一链全0／failed=[]／missing=[]**。

R3真实普通管线的 `soviet/→soviet (1)/` 撞名避让说明：不得把同名缓存目录里的旧EPUB当新交付品。早期p20残留读法已标stale，实际交付由 `case374-delivery-audit-r2/` 将当前源数据与实际EPUB／MD／TeX组合核验，41个交付文件SHA一致。实际97nav仍含书名chapter_000，但其内容为第一编而非旧p20目录；第一编未独立入nav。比较real_loss6已逐项初分，4项为目录keep=false排除、1项为合成标签、1项为p2定价来源未送达；QC0不抵消p2封底与格式缺块，整书不接受。

另外三书在实际交付目录重读后，管线全0、QC0/0/1、missing_real=0/0/0、比较real_loss=0/0/0、链接均有效；nav为10／108／42，callme无差异，朱书6移除／18新增，china-model新增2个既有小节。已读实际nav与章首，不把波动或旧格式缺块冒称稳定／全格式通过。包装器早期缺导入／模块根失败均留痕，未计为通过。固定候选还证实p2的source_block／imprint覆盖均为0，只有toc11–22待核1项；检测边界见 `default-after374-source-gate.json`，不把0候选当无缺口。默认after374已启动，须另收readout、三格式与fresh，Goal不闭环。未commit/push。


### 2026-11-16 病例374默认与375工作流执行边界

374默认=`5ba41ec987f74ac5b5bfbe057ed824f1`／readout=`8a60f8d027bb4c0fbbdd6e2825b12938` completed。实际98nav、完整目录front_04、第一编和三编层级、扉页来源行及p835三格式同SHA=`f8c9f66d…fc`已亲读；p835前段文字保留在p834源块。p2封底来源、两个OCR自评文本、27条段界与TeX未证仍开放；质量门1601、格式fail、比较39／fail，18 apply仅3严格配对，整书不接受。baseline／Stage1原始缓存／PDF／67指纹保持，parse→cache来源元数据单列。fresh=`54dbeed0971d46ec84f775051fe58a0b`／readout=`9f570eea87c44911a45a7fcd8d2a6679` 已完成；73个origin／work／frozen／default文件SHA一致，baseline65／原始缓存21／PDF不变，携带archive132与18预览保持，新增28只读预览，零写调用、root0／SDK清理、匹配宿主为空。主Agent亲读p102／p275原图与EPUB：编号正文被加※，p275注①②先于正文；MD／TeX同型，CIP及俄文人名`.`→`。`也非误报。详见 `review-after374/{host-audit.json,targeted-artifact-read.json}`，整书不接受。

事件审计 `default-after374-pseudo-execution.json` 证明默认所有readability_scan均未选pseudo_text，且大诊断适配器截断quality_gate；373候选存在不等于模型收到或处置。375仅要求自验至少单独执行一次 `readability_scan(checks=["pseudo_text"])`，命中仍核真实页图，不自动删除。新runner测试截取自验段，旧版5个断言RED，修后69项GREEN；完整32文件1429项、十一链全0。375默认=`fd1f49670df34429bf6f8866fcbba006`／readout=`5df20060d69742af8aedd184c6ee5e25` 从同一固定R3普通候选启动，不从374修复结果续跑，不注入答案。seq30组合扫描与seq438单项复扫均实际发生；2140／2143依空白页图归档，主Agent核三格式目标短语0。14 dry／18 apply仅8严格配对，质量门1597／pending、格式fail、比较42／fail；p102／p275角色错位、错误contd、标点损伤及p2附属物仍开放，p835图像撤销理由与原页冲突。76文件work／frozen一致，baseline／原始缓存／PDF／67指纹保持，root0／SDK清理；fresh=`fb52a10f54194a4396cbe30fb0eeb90e` 正在独立复核，已携带95archive／13预览。伪文字类、整书与Goal不闭环，未commit/push。


### 2026-11-16 病例376正文／注文尾界与375空回答边界

苏联p102／p275／p825–826的原始Stage1均为text，Popo错标来自 `stage2_common.py::_classify_text_note_runs`，不是默认模型后改。真实调用轨迹证明普通正文尾界被跳过、不同编号族混跑、已有注文重新起号未终止当前组。新守卫仅允许明确来源的header/footer/page_number/aside_text越过注区尾部，普通正文停止；编号候选须同族，已有注文重起停止当前组。没有自动绑定、删块或清零质量门。

`tests/test_stage2_rules_notes_boundary.py` 三个真实同型反例分别取得RED，修后44项GREEN；旧页眉夹具补真实source_label，索引／标题断言修正有原日志。`case376-validation-final/summary.json` 实跑 **33文件1473项、十一链全0、failed=[]／missing=[]**，其中含该边界文件；不把前一轮包装器UTF-8错误或中途RED写成通过。四本缓存真书管线均exit0、输入／Stage1不变；`case376-delivery-audit/` 已核41／15／19／5个实际交付文件SHA并纠正同名旧EPUB探针。苏联97nav／链接pass，83个源text原page_footnote回text，p102／p275／p825–826三格式原序／文字已读，真实注文保留；14项比较已归因于 `case376-loss-attribution.json`，p2／目录／页眉段界旧缺口不掩盖。其它三书real_loss0／QC0/0/1，朱书格式true，china-model QC1保留。默认=`15f87390e4a048e8941a0f4ddeb1a607` 正在同固定R3候选运行，67指纹／baseline／PDF／raw缓存均保持；此前prepare后过早读input的StopIteration未启动模型，已保留。不能以这些证据完成注文类或Goal闭环。

375 fresh首次attempt=`fb52a10f54194a4396cbe30fb0eeb90e` 虽completed／root0，但answer为空且末步无最终报告；readout=`262ee5fd665940bd892ad2f3a28caf67` 只保留这部分真实工具与成品证据。恢复attempt=`8e1c2dab07864d48bda95c3a9e6c458c` 沿用同一独立readonly session，已形成正式报告，最终readout=`0569bdd420234054a8e668661bbae417`。主机审计覆盖两个attempt：76个work／frozen／default一致，baseline／原始缓存／PDF／携带证据保持，零写调用、root0／SDK清理、匹配宿主为空。恢复时仅后启动376stage2_common与默认不同。fresh仍有p2来源、标点与后页标题缺陷；其中p29→30“合法续写”和p163“注文”说法被原页反驳，不采纳。整书与Goal不闭环。


### 2026-11-16 病例377／378实际交付与角色候选

377标点窄修先由2个真实反例取得RED，再14项GREEN；`case377-validation/summary.json` 实跑33文件1475项／十一链全0。受控从375最终冻结副本进行一次外层dry→apply重渲，readout=`d2ad588552e541e898ca0020239c4963`；原Popo／structure／Stage1／baseline不变，49个实际资产SHA一致，98nav／0断链，EPUB／MD缺块0。实际三格式读到CIP罗马数字与俄文／希腊姓名缩写原句点，与375即时比较real_loss=0；TeX42比对差异仍保留，exam／TeX编译未执行。fresh=`fc62a01402bb447d839796a61e61f7b0`／`9fb66bfa2d1744adaad6c36c699a3aee` completed；76文件work／frozen／受控一致，baseline／raw／PDF与143archive／43预览不变，新增21预览，零成功写入、root0／SDK清理、匹配宿主为空。后续378scan／workflow不同不冒称同版；p2、段界与旧角色缺口仍使整书不接受。

376默认旧候选反证的fresh=`c106305598fb456d92fc5623db923d29`／`f94d247356af4758a4590a37659db5fa` completed，67文件work／frozen／default一致、零成功写入，原baseline／raw／PDF／archive92／源预览14保持。报告直接证实p102–103正文误标与断句，旧角色不会因新规则自动重算。

378在既有 `note_block` 增加 `source_text_note_role_review`：须当前page_footnote／source_label=text且原始索引、页码、文字、bbox全符，候选仍须真实页图；真注文、身份不符和缺Stage1不动作。73项扫描及70运行时均先RED后GREEN；`case378-validation/summary.json` 33文件1476项／十一链全0，扫描另跑不虚加。真实plain／默认376／受控375各83待核，真注5128不报，376新规则纠正后0，被检work逐文件不变。`case378-existing-role-write-probes.json` 证明1747／645既有dry-run可回text、真注5128拒绝，没有新增写能力。默认=`5b61d5a031264991bf2312504fa66ccd`／readout=`64aa24f9985c4a56b22d8047388e3cd8` completed；note_block seq395送达83候选，cap20显示20；仅645／1275恢复，余81待核。645=text／contd648在EPUB／MD／TeX读回完整正文且无新增※，其它目标误标仍存。73文件work／frozen一致，baseline65／raw21／PDF／固定候选保持，root0／SDK清理、匹配宿主为空；18 dry／15 apply仅5严格配对，质量门1599、格式fail／TeX42、原草稿比较43／fail。未见p102／p200原页render_page，模型原页自述不算视觉证据。fresh=`ecb2d78ed90444a0841787ba43511e11`／readout=`7fb81c0a6256431dbd0df526f1ecc770` completed；73文件work／frozen／default一致，baseline65／raw21／PDF不变，archive92／源预览12保持，新增23只读预览，零成功写入、root0／SDK清理。独立仍证81个角色候选、132条unsupported contd／6条blocked及p2来源等缺口。四书实际交付 `case378-delivery-audit/summary.json` 核41／15／19／5文件SHA，real_loss=14／0／0／0，nav97／10／105／41，链接有效；苏联缺块1／1／42，china QC1。旧中间目录summary已标superseded；局部改善不等于修复、整类闭环或整书通过。


### 2026-11-16 病例379封面尾页排除的验证边界

`_source_cover_exclusion_coverage` 只读报告前页封面尾页的未归账原始text/footer，精确身份为 `书stem:stage1_idx`；最早封面页、重复首页文字、空白、单页／保留封面、非cover、非法范围与缺Stage1均不动作。新摘要最多32项，不进原质量门issues，不自动改keep或插回。诊断250项、运行时71项通过；`case379-validation/summary.json` 实跑33文件1485项、十一链全0、failed=[]／missing=[]。真实默认378和最新普通管线精确报p2的8／9／10，其余三本0；身份别名不用于核销，见 `case379-real-coverage.json`。

受控379从378最终冻结副本准备，保留p1封面排除，p2单列supplement keep=true；原图与400dpi裁图均实际读到QR／扫一扫／ISBN／条码且不含下方定价。新图5469位于原定价7之前，其余既有块不改不删，除front_matter外结构不变。EPUB `front_01.xhtml` 实际依序读文库中英文、图、定价；MD与TeX的实际行片段同序，三格式图像SHA=`e3c7aa14…fd2f34` 且主Agent已逐张亲读。99nav／0断链，与378即时比较real_loss=0，EPUB／MD缺块0，TeX42旧差异保留。图内文字不作为额外可检索正文；候选0不是整书通过。控制器序列化与读取参数错误均保留，未重复写入或重渲；正确读回见 `case379-controlled-format-read.json`。

四书实际交付审计 `case379-delivery-audit/` 核41／15／19／5文件SHA，nav=99／7／97／42、链接有效，QC=0／0／0／1；相对原草稿比较14／3／0／0，英文3项已定位为自动补充前页标签而非正文恢复。`case379-vs378-delivery.json` 核本轮与上轮实际EPUB，real_loss=0／3／0／0；苏联最新普通草稿toc11–22仍keep=false，不隐藏结构波动。默认379=`f7ef707d83244deabfa9afd7a8e26186` 与受控fresh=`2543b01f2bea4126b0a0e58e20677dfe` 运行中；两会话67文件与当前源码一致，实际prompt含新约束。最终默认379 readout=`51dab19ec1a647f690e7c6d2976e7f18` completed；p2QR／ISBN／条码、目录及两处角色恢复有实物证据，但裁图包含已有定价，三格式还出现图／定价顺序差异。73文件work／frozen一致，baseline／raw／PDF不变，16 dry／15 apply仅9严格配对。默认fresh=`9479c21ae28c4128808a484e20a077c5`／`b8024b9578a74eedb78306e2de4106e4` completed，73文件一致、88归档／15预览保持、新增22预览、零成功写入；独立确认p2定价重复及p835正文／裁图重复。受控fresh=`2543b01f2bea4126b0a0e58e20677dfe`／`06933f2dc2354d49a22a9a04eb738a21` completed，76文件一致、零成功写入，但未读p2资产，不冒称独立像素确认。81角色候选、p3footer、138条contd、42项比较余项与整书不闭环；后续380仅处理同页重叠，跨页重复另案。


### 2026-11-16 病例380图像／文字重叠验证

`readability_scan(checks=["image_text_overlap"])` 是第16个只读检查，不增加工具数。只对真实资产、精确当前书prefix的BCA插入图与同页原始text计算既有bbox覆盖率；≥80%即报pending，保留双方id／bbox／资产。普通原生图、页眉页脚页码、错身份、缺资产与非法几何不报；原pseudo_text规则与原质量门不变，跨页合块另案。

3项真实工具正反例和runtime约束均先RED；cap夹具横向不相交已修正，不改阈值。扫描76／runtime72／contd97GREEN。真实默认379命中p2定价7／图5466、overlap1.0；受控379与当前普通管线／其余三书0，全部源SHA不变。最终完整链 `case380-validation-final/summary.json` 为33文件1486项／十一链全0；扫描76／runtime72／contd97另跑。四书实际交付41／15／19／5文件SHA与nav／章首已读，旧中间summary已标superseded。受控将5466归档、插入不含定价的5468，重叠1→0，相对379 real_loss=0，实际三格式图与文字均亲读，raw／baseline／structure不变；QC修正环境后与379默认相同。默认380=`8dbcd48ebc744243a6563f90f3c92c01`／readout=`5498e00e82524f8bbf2c9238a1634a0a` 与受控fresh=`b31f3a9852094d49b7a8a5f10c6b9ae6`／readout=`051f07c8e59e4f2587da53aefd821767` 均已完成，67指纹一致且实际prompt含新check；默认380的独立fresh尚未启动。《围城》／Innocent新摘要均0，不冒充新留出。整书与Goal不闭环。

### 2026-11-22 病例380最终fresh：验收证据与停止线

独立readonly fresh=`09d196804ec240e4a4feb314a702c04b`／readout=`ffc5679a789a4522b0c530ea10bce789` 已完成并保留不接受整书的结论。三编十八章、完整印刷目录、p2 QR／条码已实际送达，`image_text_overlap=0`；但p3 footer、p5泛名、目录源块链、数学标记、131条contd、注文绑定数据、TeX归一差异与45项比较未全部归因。宿主73个work／frozen／default文件一致，baseline65、原缓存21、PDF和archive136不变，零成功写入，root0／SDK清理、匹配宿主进程为空；受控fresh的76文件也一致。上述实际证据与既有33文件1486项／十一链全0分开记录，本轮仅补文档，不伪称又跑完整链。检测与局部修复不构成类收敛，苏联旧书停止新增规则，转向《叫魂》和《The Design of Everyday Things》两本未调试留出。

### 2026-11-22 新书普通基线的验收口径

Norman固定普通草稿已逐项读取138nav与三格式：原PDF没有目录所列Index正文，却有越界index262–267结构范围；`Acknowledgments`在EPUB存在而MD/TeX缺失，图片alt引号导致一处XHTML非良构。`plain-inspection/norman/product-read.md`保存实际章首；p250、p251、p255、p261原页已读。Soul初次与续跑均有PDF156／292被同一contentFilter拒绝，raw Stage1只有状态库改变；实际三格式在`plain/soul (1)`，与当前源数据组成`soul/fixed`后才有QC1、116nav及格式缺块EPUB34／MD17／TeX22。`plain/soul (1)`本身缺缓存，其退出0不能算QC通过。两书均从固定副本启动默认BCA，baseline与Stage1冻结；尚无独立fresh或整书接受。Soul全部XHTML通过，故Norman的图片属性转义暂不构成跨书修复依据；本轮未新增生产规则。

Norman默认=`c020eb63f6fc41b0b7c8e7de4ac472e3`／readout=`cf99ae7878ce4a25a89d4831dbe072bb` 已完成默认实物与主机审计：136nav含印刷目次与7个原header章号，3个图内伪标题移除，越界Index范围删除；MD恢复`Acknowledgments`，EPUB／MD缺块0、TeX缺8块，XHTML引号错误仍在。`default/host-audit-v2.json` 核255个work／frozen、246个baseline、82个原Stage1文件不变，默认6次成功写入、代码指纹一致、完整路径宿主匹配为空；9 dry／6 apply仅5配对，render_outputs缺独立dry，write_audit=false。p153图版缺图、伪造注文、正文列表角色与旧树等仍使整书不接受，未用比较pass或删除编号注文掩盖。独立fresh已携带archive162／预览34启动，最终结论另收；不将本样例提升为类收敛。

Norman fresh=`f80f5cc92e8f430eb8c858d88ed15064`／readout=`022371221c6447b59154975edd507d32` 已完成，确认默认目次、先导、越界范围和标题改善，整书仍不接受。`review/host-audit.json` 实测255个work／frozen／default一致，baseline246／原Stage1文件82／PDF与archive162不变，34份源预览保持、新增20份只读预览，零成功写入、root0／SDK清理、宿主匹配为空。fresh关于数学字面残留的4项报告由实际DOM证伪：`4×3×2×1=24`、`Bar A`、`Hindsight ≠ foresight`均正确，不以此新增规则。原扫描缺Index正文、TeX8缺块、图版、注文角色、XHTML引号和OCR错字等边界保留；本轮该书停止细修，当前零新增生产规则。

### 2026-11-22 两本留出书最终验收与零新增规则

《叫魂》默认=`b8c4451f5c574053ac270cc60ea17890`／readout=`8334718998344f8d9b1ce7d522f6b4db`，fresh=`598bbdebb55443c78710634162afad97`／readout=`f80da78882c345009fea7a083ca00da5` 均completed。默认恢复117条目录、两个节标题和封底ISBN区域，MD缺块17→0，TeX22→4；fresh另证英文标题缺失、边码混入、后记层级与注文／plate问题。默认与fresh67文件一致，baseline63／Stage1原始21／PDF与archive166不变，源预览38保持、新增21份只读预览，零成功写入、root0／SDK清理、宿主匹配为空。默认15 dry／15 apply仅12配对，3次渲染缺独立dry，write_audit=false。

**不可漏记的边界**：PDF156／292因同一contentFilter两次识别失败，在默认Popo与三格式均无承载；fresh没有独立发现这两页，主Agent直接块表和产物检查补证。图像插入拒绝跨页锚点，也拒绝无块的正文页`position=start`；文本接口同样拒绝无块页。受控尝试未改Popo／Stage1／baseline、未重渲，证据 `soul/ocr-fallback/controlled-steps.json`，不得宣称恢复成功。Norman原PDF缺Index正文，亦不能当转换丢页。

两本仅以既有默认策略恢复印刷目录，未证明其它共享新根因，故**零新增生产代码／规则**。最终十一项强制链本轮实跑：70／81／102／17／7／11／98／16／35／17／8，共 **462项，11文件全exit0、failed=[]**；结果 `_regress/holdout-next/final-validation-20261122/summary.json`，其中293个标准unittest计数＋169个自定义日志计数。测试不替代整书判断：两本均不接受，来源、注文、段界、图版和TeX类均未收敛，四本预留书未提前消耗，未commit/push。

### 2026-11-22 数学分析／规训与惩罚：新一轮输入边界

《数学分析》普通管线1303秒完成，QC1、162nav与11断链，EPUB缺255块／41标题、MD39／27、TeX135／27；索引9／47／227为JSON截断、155为bbox定位失败，均有原图，不能把缺块数直接当丢字。第十、十一章并入同一第九章大单元，目标标题在Popo存在但未进EPUB，断链是真实缺陷。默认=`9d9ecb9e33634ccc9f992950eb313b56` 当时已启动；最终默认／fresh结果见下节。

《规训与惩罚》默认与恢复均因`400 Content Exists Risk`失败，保留局部角色与目录改善但无完整默认。fresh=`18844ea7a3b1490da0bf57dbd666a993`／readout=`a6e7b7a9dc824fd3b8267293b6f14c42` 已完成，四部十章获确认，封底条码区缺失、p96伪插图、TeX星号注缺失及注文未绑定仍使整书不接受。默认13文件与fresh一致，baseline12／Stage1原始4／PDF与archive6保持，零成功写入、宿主匹配为空。fresh不能替代默认完成，当前没有共享新根因或生产规则修改。

### 2026-11-22 数学默认／fresh与跨书占位检测的实物边界

引擎勘误：本批两本 `--engine vlm` 的原始日志为 `glm-5.3-flash`，当前端点 `api.z.ai`，不是MinerU SDK；福柯默认400属于 `deepseek-official` 文本BCA，不属于OCR。`ocr-probes/mineru-token-check.json` 的不创建任务GET返回 `-60012` 而非 `A0211 Token 过期`，仅说明MinerU鉴权当前未见失效，不证明剩余额度或整书解析质量。当时Unlimited AK／SK未配置；随后用户已提供凭据并仅注入进程，四页真实调用已成功，整书转换另行验收，见 `wiki/11-unlimited-ocr2.md` §15；Goal仍blocked。

### 2026-11-22 Unlimited整本与导出缓存修复验收

福柯Unlimited整本MD／TeX正文缺失的根因是导出缓存清单漏掉新引擎，而不是OCR缺文：`stage3_export.py` 已将 `unlimited_ocr` 加入 `_select_engine_cache` 与 `_resolve_images_dir` 的候选／回退清单。真实结构三测试覆盖缓存选择、图片目录、总页数与正文范围，先3项RED后15项GREEN；导出98项、provider17项与十一项强制462项全exit0。福柯独立副本缓存重渲后，MD缺块1143→200／标题140→4，TeX1143→39／141→5；正文与注文实际读回，EPUB仍40／4。数学缺块34／41／64及标题3／69／69未下降，不记作该指标改善，但目标章节、目录末行和公式已读回。

两本原PDF、baseline与Unlimited原始缓存均不变，QC红灯保留：福柯 `front_matter_overlap:p7`、幻影标题及运行页眉污染；数学11条目录未锚、22个无目录标题、15空章和格式差异。`fixed/{slug} (1)` 才是重渲 `product_dir`，不带Stage1，不能直接QC；`delivery/{slug}` 是源＋实际交付的独立验收组合，不是重新OCR。`fixed/{slug}-result.json` 已标superseded，正式结果 `fixed/{slug}-delivery-audit.json` 与 `unlimited-books/acceptance-summary.json`。整书与类不收敛，DeepSeek BCA Goal仍blocked，未commit/push。

### 2026-11-22 DeepSeek新会话恢复与独立fresh

普通健康检查和最后 `footnote_candidates` 结果单独回放均成功，不能用余额或服务器崩溃解释400。使用未改动Unlimited原稿的新DeepSeek默认attempt=`379dcac8fddd4d4b9d11eda21066d799`／readout=`4edca277c2664a0fa83847e37c68dadb` completed，无400，实际恢复封底文字、目录、章题与35条星号注，三格式脚注文本109/109。fresh=`ca61af0da61946e89190f243c332528c`／readout=`5929a743dbff45edbf6357f504fa44f4` completed，18个work／frozen／default一致，baseline13／Unlimited原始5／PDF不变，携带archive28／预览14保持，新增18只读预览，零成功写入、root0／SDK清理、宿主匹配为空、代码指纹一致。主Agent另读实际 `p001_002.png` 为空白图，条码并未真正交付，不能仅信模型自述。

fresh另证运行页眉193处、跨页拆段118处、注文零绑定、两处章首错位和空白页合成块，整书不接受。已用同一会话追加 `source-coverage` attempt=`0250775b4ee947e29c17fed5778ac031` 补真实来源图；fresh封存后新增归档不与携带的28份混算。原始审计目录口径已补 `unlimited_ocr/`，不把0文件当验证。单点供应商失败不得停全局，降级顺序已写入AGENTS与 `docs/BCA-研发闭环.md` §8.1；本次恢复不冒充原Goal完成。

### 2026-11-22 封底条码与非整数ID的实物验证

主Agent实际读取空白占位图并复核fresh，证明“封底文字恢复”不等于“条码图形恢复”。p2真实ISBN／条码经三次裁切校正后完整保留，且不带入旁边的定价文字；过程文件 `isbn-crop-result-v{1,2,3}.json` 保留，未将截断版本当成品。`bca/image_asset_tools.py` 的图片插入索引现在仅为整数ID建立合法锚点，无关异常块原样保留，异常锚点仍拒绝。两个测试先RED后27项GREEN，十一项强制462项全exit0。空白占位已归档，真实图已插入并重渲三格式且主Agent亲读完整条码。`isbn-host-audit.json` 实测28个work／frozen一致，baseline13／Unlimited原始5／PDF／archive49不变，宿主匹配为空；当前仅该工具文件与默认启动指纹不同，裁图与窄修为受控处置。QC `missing_real=1` 为归档空白图，目录未锚1条与幻影标题1条保留。运行页眉、跨页断段、注文绑定与结构树继续处理，整书及缺陷类不宣称收敛。

### 2026-11-22 页眉过滤、章首与旧合成ID验证

`stage3_epub.py::_render_popo_body` 仅正文遍历排除 `source_label=header`，合法heading_attachment仍独立前置，真实title／text与front_matter不变。两个反例先RED后99项GREEN，完整强制463项全0。真实部章证据来自p7／p157／p159／p265和空白p8：仅改四个块的type/level，front_matter去掉p7误归类，原始OCR不变。

`popo_remove` 的 `allow_legacy_synthetic_ids` 默认false，只有显式开启且source_id／source_label均空时，才归档有限正浮点旧合成ID；真实来源ID仍拒绝，原块不直接编辑。正反例先RED后111项GREEN。空白p8合成块已归档并重建，当前四部十章、13/13目录锚点、幻影合成标题0、29nav／0断链。`chapter-host-audit.json` 实测28个work／frozen一致、baseline13／原始Stage1文件5／PDF／archive101不变，宿主匹配为空。QC黄灯为两个前页空标签，`missing_real=1` 为归档空白图；格式缺块EPUB345／MD343／TeX347主要是被排除的运行页眉，注文绑定／段界仍未闭合。独立fresh `chapter-review` 已完成，整书与原Goal不宣称完成，未commit/push。

数学默认=`9d9ecb9e33634ccc9f992950eb313b56`／readout=`8147a0b3a8294b5b92b3319b06455637` completed，177nav／0断链。主Agent直接读p251原图与块数据：17块中的10块控制字符／公式损伤已更正，`chapter_015`实际535个DOM块，第十／十一章与附录II恢复。格式缺块EPUB23／32标题、MD25／24、TeX128／24，不能将缺块数全当丢字，也不能把减少当整书通过。p10图确实在三格式引用，fresh“MD完全无图”是误报；三格式均把图夹在目录V的“六、七”之间，图page=11，`toc_entries`缺第十章／第十一章／附录项。目录V末行、图6-17三个子图、p319二维码与p321码图仍未交付。MD7条悬空引用37／39–44、3条无引用定义3／5／23及MathML注释的一处字面noteref均有实物证据。

数学fresh=`0a5937557cc24dd1a96160e334c75295`／readout=`47bbea3a81e74f10a2aa433b82c87c0b` completed，整书不接受。314个work／frozen／default一致，baseline309／Stage1原始103／PDF与828份归档保持；8份源预览不变、新增38份只读预览，零成功写入、root0／SDK清理、宿主匹配为空。默认未加载后加检测，fresh已加载，不能倒填默认能力。福柯原始事件seq213／223均为供应商400 `Content Exists Risk`，第二次恢复的外层“预检状态不符”不替代原始错误；证据 `foucault/default/supplier-failure-evidence.json`。没有第三次盲试或提示规避，默认未完成不能由fresh代替。

病例385只在既有 `pseudo_text` 增加精确 `[插图]` 的medium只读候选：原始type／source_label均须text、同页无图块，唯一短标记可越过min_len6；句子、注文、页眉角色、同页图片不动作，须原页复核而非自动删除。真实math3697与foucault314各命中1项，五本设计内负例无新类型误报，源SHA不变。新增正例先RED后GREEN；43项专项与十一项强制462项均通过，不混加。三本真实缓存管线全exit0，QC0／0／1、missing_real均0、nav10／96／40与章首逐项已读、即时比较real_loss均0，输入与Stage1保持，第三本既存红灯不抹掉。证据 `bare-placeholder-validation-final/`、`bare-placeholder-pipeline/`、`math-foucault-verification.json`。两个默认占位仍在，只记检测能力，不记默认收益或类收敛；另两本预留书未消耗。

### 2026-11-22 带空白上标的候选识别与受控注文验收

病例388最终独立fresh `chapter-review` attempt=`e424c06b3d1646f6a7b139346bebb000`／readout=`22b7ab8b0769474ab1b8a77e6c54fb0d` completed，确认四部十章与页眉清理；28个work／frozen一致，baseline13／原始5／PDF／archive101不变，新增23份只读预览，零成功写入、root0／SDK清理、宿主匹配为空。注文零绑定、题页差异、ISBN图文重复与两条contd仍使整书不接受。

病例389共享根因仅限于 `bca/footnote_tools.py` 的 `_LATEX_SUP_RE` 和 `_note_leading` 只认紧凑 `$^{…}$`，漏掉Unlimited的 `$ ^{…} $`；两本原稿分别有9／135处，数学p78原页证明1913→1933。现仅这两处允许定界外层空白，普通数学式不动作，候选／绑定真实形状先RED。Stage3全局显示放宽经实物反证后撤回，未归一化数字上标不链接的反例保留；最终16文件787项含11强制链全0。候选改善不等于默认三格式已支持该形态。

福柯逐页直证后仅写5条绑定：115→117、125→206、176→207、204→210、687→688。206／207／210按p39–40章末注释节恢复page_footnote，115／125／176／204仅做定界空白归一；p31正文枚举 `2.` 的high候选未采用。EPUB／MD各5引用5目标0悬空，TeX在原位置有5个 `\footnote`，29nav／0断链。`207.contd=209` 被中间header块208拒绝，注[2]后半句仍未并入，其他注文、题页来源、ISBN重复、p188多一星与contd保留。

数学p78未闭合：受控EPUB可消费绑定，MD仍缺定义；无绑定原稿也复现 `a<1`／`b？为什么？<` 异常父节点，证明既有DOM／导出边界，不能把实验中的悬空引用当收益。全局显示放宽已撤回，原始plain与baseline395不变。`footnote-review/final-integrity.json` 核福柯35个当前文件只改popo／三格式并新增绑定／6份原页图，baseline13／原始5／PDF不变。候选readout=`6ae1f2186aad4a05b78f002569a9fd8a`。第一次最终fresh=`8c3474db0c384fdfa3901bd462ede5bf` 遇DeepSeek400且零写入；新会话fresh=`b16797eb5d3f41adb5530081a41cdc7c`／readout=`346e6d61b6a749c68a6dd8d1e0c33e04` completed，独立确认5条有效链接、四部十章与29nav／0断链，整书仍不接受。35个work／frozen／候选一致，archive149不变，新增19份只读预览，零成功写入、root0／SDK清理、宿主匹配为空、当前代码指纹无差异。`compare-with-final-structure.json` 保留1项注[2]比较差异，不伪称内容完全守恒。仅称候选识别和受控5条样例，整书、默认流程与注文类不闭环，原Goal仍blocked，未commit/push。

### 2026-11-22 换书启动与Unlimited凭据预检边界

病例390：已按用户要求停止福柯同书细修，启用《枪炮、病菌与钢铁》544页／0书签与《乡土中国》545页／62书签的有界Goal。库内原件SHA一致，已隔离复制到 `inputs/{guns,xiangtu}.pdf`，证据 `switch-pair-intake.json`，没有这两本的旧structure调试记录。两本Unlimited管线都在OCR前预检因当前进程缺少 `UNLIMITED_OCR_AK/UNLIMITED_OCR_SK` 退出，未调用云端、未生成草稿，不记为供应商失败或转换回归。需用户在本机 `.env` 配置此前同组凭据，不将密钥写入命令日志；随后续跑固定草稿、默认BCA与独立fresh。等待本机配置时已保存并亲读 `switch-pair-source-samples/`：guns印刷目录在PDF p60，书首多幅图版及图注真实存在；xiangtu印刷目录在p10，含16个条目及页码，p30为正文。两本前6页无可用文字层，guns零书签不能替代原页目录证据。一页预检 `switch-pair-{guns,xiangtu}-preflight.log` 曾确认缺少凭据，Goal当时按外部配置缺失标记blocked。随后用户提供 sops+age 密钥库，已用 `with-keys.sh --check` 确认两个密钥名存在且未输出值，并以该脚本仅向子进程注入；guns两个既有云端任务500／44页均成功，已恢复合并544页、2541块（`guns-recovery-result.json`），未重新提交OCR；缓存全结构重建已完成并启动默认BCA。xiangtu首次本地malloc失败后，现以250页分片和原生sops进程注入获得首个真实云端任务 `task-d4ccqlhzT6mMbehR2mwp3i3RlTEb6hy7`，正在解析，Goal恢复active。未读取密文、未把密钥写入命令日志或 `.env`，证据 `switch-pair-guns-preflight-with-keys-utf8.log`。xiangtu首次整本启动在本地PDF切片阶段报 `code=2: malloc (2087824 bytes) failed`，当时可用内存约1GB（96.8%占用），不是云端拒绝或密钥问题；不并发重试，待guns完成释放资源后单独重跑，原PDF不变，见 `switch-pair-xiangtu-with-keys-pipeline-utf8.log`，未commit/push。


### 2026-11-23 用户交付与新增回归输入：Minimizing Marriage／性之变

两本由用户提供、要求优先交付的PDF已建档并纳入回归输入：`brake.pdf` 251页／有文字层／SHA=`1dfade17…28c9`，`sexual-change.pdf` 436页／扫描／SHA=`b4ac3e81…8d7e`。库内、下载原件与 `_regress/holdout-next/inputs/` 暂存SHA一致，登记见 `../_regress/holdout-next/library-intake-r4.json`；本次使用即视为已见测试书，不再冒充未来未调试留出。

英文以MinerU `--no-ocr` 完成，中文Unlimited在上传前缺AK/SK后改用MinerU完成。初版实物阅读发现英文第3章真章题留正文、12条运行页眉入树，以及中文1.2.4下两个小例标题越级和“缘”漏标；均只修单书Popo并保留备份，无生产代码／规则变化。英文通用structure_rebuild预演会提升更多页眉，明确未应用。最终英文为2编8章、58nav，中文13章、419nav；两本均重开ZIP并解析全部XML，nav无断链，中文272个脚注内部链接无断链。全部nav与正文单元章首已读，证据 `../_regress/holdout-next/delivery-r4/delivery-summary.json` 及两书 `*-epub-inspection.json`、`*-nav.txt`、`*-unit-starts.txt`。

QC边界不抹除：英文 `missing_real=0`、15/15锚定，但Notes内Chapter 1–8不在主印刷目录的红灯及2个前后页空标签保留；中文黄灯、`missing_real=0`、82/82锚定，335条orphan主要是印刷目录未收录的三级小节。仅称本次单书EPUB交付与亲读完成，不称泛化或缺陷类收敛。未请求MD／TeX，未跑全量单测（无生产代码变更），未commit/push。

### 2026-11-25 两书断电恢复与当前验收边界

guns默认同会话恢复attempt=`c83e2246feaa4152bbb64df1ff859875` completed，readout=`03621377b17b41fd945a81413e4c445f`，SDK根0且清理确认。主Agent实际读30nav、31个XHTML章首和MD／TeX，0断链／0 XML错误；伪章清理与p302更正已送达。部分正文marker原始XHTML中确为含noteref标签文字的MathML，75条binding不等于46个正文marker正确显示；格式缺块EPUB／MD217、TeX229，标题缺0，继续按来源角色与真实内容归因。两attempt合计20 dry／20 apply仅11严格配对，write_audit=false。261个work／frozen、257个baseline、64个Unlimited原始缓存文件一致，PDF匹配、652 archive保持。独立readonly fresh=`a1d3d6a6db9e4c4e95fb86d5cb3e3a53` 从该冻结副本运行，baseline仍为原普通草稿，携带652 archive／43预览；最终fresh与清洁进程审计待收，不称整书通过。

xiangtu旧云端任务首片250页直接恢复、未重新提交；第二片250页成功。本地回归脚本的累计检查点重复风险已只在该脚本修复：两片按页过滤后2729块、0重复身份、497个有块页，3个无块页须原页核查。末片501–545页提交返回 `282005 quota exceed error`，官方错误码为额度不足、需增加配额；未盲试或换目录重置证据。完整545页Unlimited草稿及后续默认／fresh未完成，Goal仍active；当前零新增生产规则，未commit/push。

guns独立fresh attempt=`a1d3d6a6db9e4c4e95fb86d5cb3e3a53`／readout=`a12004c574884b9da58bafed8833461e` 已完成：零写调用、root0／SDK清理，261个work／frozen与默认readout一致，257 baseline／64原Unlimited缓存／PDF不变，652 archive与43源预览保持，新增40只读预览，匹配宿主为空。fresh另证46个marker的MathML污染、表题错位、页界重复、第十章标题缺行和contd错指；主Agent已复核p37／p38页界、p239“和”及空白页258。baseline与默认XHTML对照确证绑定回退：`$ ^{①} $` 未先归一，MathML生成后claim裸①替换把noteref标签塞入数学节点。根因见 `guns-mathml-binding-diagnosis.json`；按内容损伤停止guns绑定线，第二书证据未齐，不改生产渲染规则。

xiangtu三个无块页PDF14／112／350已逐张亲读为空白／仅页码／扫描污点，证据 `xiangtu-empty-pages.json`。guns全链验收完成但不接受；本批剩余唯一外部条件是末45页Unlimited配额，保存证据并报告blocked。恢复后只续501–545页与默认／fresh，不以MinerU混跑冒充原Unlimited完成判据，未commit/push。

**2026-11-25用户改定MinerU**：不再通过充值解除Unlimited配额阻断。xiangtu改为MinerU整本固定草稿，Unlimited前500页仅留作对照，不跨引擎拼接；guns已完成Unlimited全链证据保持。新输出为 `switch-pair/mineru-plain/`，不再发起Unlimited调用。后续普通草稿QC／三格式、默认BCA与独立fresh仍按原门槛验收；引擎更换本身不计转换收益，未改生产代码。

### 2026-11-25 乡土中国MinerU固定草稿实读

整本MinerU管线662秒完成，Stage1=3266块、Popo=1943块；544／545页有块，唯一无块PDF14已核空白。QC黄灯：missing_real=0、53目录条目、51/51锚定、2重复标题、1个出版说明空章警告；实际EPUB有出版说明正文，故QC警告不直接当真空章。主Agent逐条读157nav与三格式章首，0断链／0 XML错误；缺块EPUB／MD各1、TeX4，缺标题均1（`论城·市·镇`），p501 id1510为共享缺块，TeX另有凡例／表格／英文代码块差异。

p350原页亲读为空白，但Stage1 idx1881／Popo1040与三格式均混入 `The OCR result should be empty…Rule 2…`，属上游OCR自评污染；`费孝通先生学术年表`在chapter_049与back_00重复，印刷目录p10–12仍keep=false。固定证据 `xiangtu-mineru-plain-source-evidence.json`，输入与代码指纹 `xiangtu-mineru-run-intake.json`。默认 `xiangtu-default` 已从该固定草稿启动，未注入目标页答案；换引擎本身不算收益，当前零新增生产规则，整书与Goal不闭环。

### 2026-11-25 乡土中国默认实物与独立复核边界

默认attempt=`ddd6d89a009148738aa124ad04d3887b`／readout=`2b1fa8a9b9a64ac1a3beed4ac54f7be7` completed。主Agent逐条读161nav／60XHTML，0断链／0 XML错误。`论城·市·镇`、目录、4个小节标题、7处字符损伤、年表范围／年份角色和代码围栏均有实际改善；年表自动h1与源h3仍重复。`文字下乡`仍被吞，部章nav压平；p350英文OCR自评仍在chapter_034，模型pseudo_text=0不采纳。p4–5残损、104未绑marker与12条contd未决保持。格式缺块为p501运行页眉和TeX归一差异，标题缺0，非真实丢字；compare3项为已证更正，compare仍fail。默认EPUB MathML=0，未复现guns绑定根因，零新增生产规则。19 dry／19 apply仅3严格配对，write_audit=false；36 work／frozen、35 baseline、11原MinerU缓存与PDF不变，91 archive保持、宿主匹配为空。fresh=`26d900577d8f4a199254973089c4b145` 正在运行，携带91 archive／37预览；整书不接受。

### 2026-11-25 两书有界验收停止线

xiangtu fresh=`26d900577d8f4a199254973089c4b145`／readout=`b44885cab8374cc4ad1c69f809ca0873` completed，零写调用、root0／SDK清理，36个work／frozen与默认readout一致，35 baseline／11原MinerU缓存／PDF不变，91 archive与37源预览保持，新增23只读预览，匹配宿主为空。独立确认默认改善，另证p2出版信息缺失、p5手迹图缺失且伪英文／残缺OCR替代、年表contd错指页眉、标题反斜杠、文字下乡吞章、104未绑marker与nav扁平。主Agent三格式另证p350英文OCR自评仍在，p2商务印书馆／创于1897／2011年·北京与“作者手迹”均不存在，p5原图未送达；fresh未点名p350不等于清除。

guns与xiangtu均有默认实物改善，但无两书共享新根因；xiangtu默认MathML=0，guns绑定根因未复现，故**零新增生产规则并停止本批扩展**。输入、默认／fresh事件、三格式、原页、写入与主机审计均封存，整书与来源／标题／注文／段界／图像类不收敛。最终核对 `switch-pair/final-pair-acceptance-summary.json`，未commit/push。

### 2026-11-26 新书R5输入与初筛

新一批继续使用既定开发端泛化循环：Harold Fry 360页／0书签与《学术祛魅：实证研究十讲》131个双页并列扫描PDF页／4书签。原页已亲读，前者为完整英文小说并含馆藏章／条码，后者为双页并列中文社科扫描书。两本已复制到 `inputs/{harold,xsgm}.pdf`，库内文件未改；D:/My_Library目录、output、docs、FIXLOG及当前_holdout-next文档未见同名调试记录，_regress文件名检索无已知产物。登记 `next-pair-r5-intake.json`。两条MinerU普通管线已启动，不再新增Unlimited调用；尚无草稿、默认BCA或fresh结论，换引擎本身不计收益。

### 2026-11-26 学术祛魅固定草稿实读

xsgm普通管线148秒完成，Stage1=1638块、Popo=1239块，131个双页并列PDF页均有块。QC红灯为front_matter_overlap:p5与`一、选题背景及研究目的与意义`空章警告，但missing_real=0、53目录条目、53/53锚定、0重复标题。p5实际左为作者前言、右为目录，类型范围重叠但内容区域不重复，不能简单删页；空章须核开题报告格式页。主Agent已读61nav与三格式章首，0断链／0 XML错误；缺块EPUB0／MD1／TeX7，缺标题各1，十章与导言、后页均实际存在。默认 `xsgm-default` 已启动，baseline未预修、未注入答案；Harold普通管线仍在运行，未改生产规则。

### 2026-11-26 Harold Fry固定草稿实读

Harold普通管线300秒完成，Stage1=2616块、Popo=2019块，353／360页有块。QC黄灯missing_real=0、无印刷目录条目，但实际只有5个正文章、12nav，长篇结构明显未恢复。主Agent已读12nav与三格式，0断链／0 XML错误；缺块EPUB／MD5、TeX9，缺标题0。p13为第一章 `HAROLD AND THE LETTER`，p20含英文对话和三星场景分隔，p3有馆藏章和条码ACC.No 02516953。p2／p4／p12视觉空白，p6淡印和p359淡色矩形须高清复核，不能凭缩略图全判空白。默认 `harold-default` 已启动，baseline未预修、未注入答案；xsgm默认也在运行，未改生产规则。

### 2026-11-26 R5两本默认实物与fresh边界

xsgm默认=`431c07483016413fa871f37c35b87538`／readout=`3addc5e8b31f46f8ba09ac2ad9314992` completed：61nav／0断链，EPUB缺块0、缺标题0，5条注链有效且0悬空；作者简介、合页角色与勒口9行恢复，原草稿real_loss=0。剩余目录合段与渲染层书眉、4项pending、TeX未编译，整书不接受。默认20 dry／18 apply仅9配对，write_audit=false；43 work／frozen、41 baseline、13原缓存与PDF不变，132 archive保持、宿主匹配为空。

Harold默认=`06ce67c2d74b4a84a9b91b562fafd64c`／readout=`5ac5a98f45c8429b8c8a7b80be5fd274` completed：从5章恢复32章，39nav／40XHTML／0断链，32组章号归属有效，馆藏ACC与黑条码、封底ISBN／条码真实保留；EPUB／MD缺块0、缺标题0，比较real_loss=0。主Agent逐条读39nav及TeX首末章，章号确在章题前。剩余TeX段并、tree未同步、2项pending与quote／running-head候选，整书不接受。默认19 dry／24 apply仅9配对，write_audit=false；155 work／frozen、116 baseline、38原缓存与PDF不变，164 archive保持、宿主匹配为空。两本MathML=0，未复现guns绑定根因，零新增生产规则；两份fresh正在运行。

### 2026-11-26 R5 fresh与本批停止线

xsgm fresh=`72205b9f2d2241679d3a56367041ce82`／readout=`e67ad6b283454e7ba048c01805ac52d0` completed，零写调用、宿主匹配为空，43 work／frozen与默认一致，41 baseline／13原缓存／PDF不变，132 archive／16源预览保持，新增38只读预览。独立另证副书名漏识别、目录书眉与图4-1书眉，主Agent逐张复核；61nav与5注链不抵消，整书不接受。

Harold fresh=`fb14721a4f394b04a3924bdebda29159`／readout=`03d485c2f0c54211a06ac985f02049aa` completed，零写调用、宿主匹配为空，155 work／frozen与默认一致，116 baseline／38原缓存／PDF不变，164 archive／63源预览保持，fresh预览0。独立确认32章与32组归属，另证44处分隔符反斜杠、Welsh URL的l→i、ACC段序、半书名重复与后页／tree旧化，整书不接受。两本默认改善均成立，但无共享新根因，本批停止扩展、零新增生产规则，下一批换新候选。


### 2026-11-27 R6两本默认／fresh完整验收与停止线

R6沿用既定开发端泛化循环，不开展A/B、不改Agent内核、不新增Unlimited OCR。《当代政治哲学》655页／66书签与《置身事内》271页／59书签均先核历史未调试证据、原页与SHA，再复制到 `inputs/{kymlicka,zhishen}.pdf`。两条MinerU普通管线分别562.3秒与202.2秒完成，原PDF、Stage1原始缓存和baseline均保留。登记 `../_regress/holdout-next/next-pair-r6-intake.json`。

金里卡普通草稿仅6个正文单元，默认=`0e9c13e1765e43f8b668c92f310cf3fc`／readout=`ad44379c06e14995b1858bf42cd01ea0`恢复9章与印刷目录，p569引文跨页连续；fresh=`6a71bfd4ea0547e9b467a9bbab072d4e`／readout=`33b11f6c795a494a9f266df7b3fdacbe`另证代码围栏、注文角色与contd等未闭合项。兰小欢默认=`20a4bc38773e4e73b2df01b2a2f66755`／readout=`76b71284b7984f13bab2d6835cf89a38`恢复目录、出版社及14个章末节标题；fresh=`6d30970b20084cc6a29b5b373e9587c3`／readout=`6bbeafe8b19041d98471cf808f70c980`另证末页英文目录缺行／重复、contd误并、注文与层级问题。两本默认改善均经主Agent实际三格式与原页复核，fresh均零成功写入且baseline／Stage1／PDF保持，整书均不接受。兰小欢10个无Popo块页已逐张读完，全部有正文且三格式均送达，不把无块页当缺页。

**收益决定**：两本共享的只是既有BCA恢复目录、标题角色和机械清理能力；章级header／块序、节标题降级、代码围栏、末页合成文本、contd与注文问题均未证明共享新根因，guns绑定MathML根因亦未复现。故R6 **零新增生产规则并停止本批**，不因QC／链接、候选数或受控单点提高等级。最终机器核对 `../_regress/holdout-next/next-pair-r6/next-pair-r6-final-acceptance-summary.json`；单书证据见病例397–398及两本 `plain-inspection/*-fresh/targeted-verification.json`。后续换用合格新书，不拆病例、换目录或改计数规避收益门。


### 2026-11-27 R7换书完整验收与停止线

R7换用《温铁军对谈卢麒元：全球化危机与中国改革之路》107页／16书签和《县乡中国》279页／42书签，继续MinerU，不做A/B、不改Agent内核、不新增Unlimited OCR。两本均核历史未调试证据、原页与SHA后复制到 `inputs/{wenlu,xianxiang}.pdf`，原文件未改。普通管线分别166.4秒与321.6秒完成，登记 `../_regress/holdout-next/next-pair-r7-intake.json`。

温卢普通草稿第二／三节未锚且有5个空章，默认=`f97fe8c68a3f4baba2bd45f50deab1e0`／readout=`351c2f47b3294263bc101b320412ebe6`恢复2部13节与目录，三格式全过；fresh=`c45484f2627c4e24961f34e0d162cb39`／readout=`3095c63332cb4c62ac6292af4be8648e`另证46个提纲标题未晋升、段界合并和目录单段连排。县乡中国默认=`e0345ebdda0e458d8eef6c2e9fd1989e`／readout=`f3443e1b5f4547019100534c151f9b62`恢复目录与多个小节标题；fresh=`1d3502d109624e15978313425c6df1c9`／readout=`c14421e2a71c4c8390eb0a0b4282e61e`另证p171／p214来源缺口、4个真实小节标题回滚、TeX表1-1缺失。两本整书均不接受，fresh均零成功写入，baseline／Stage1／PDF保持，默认写入均非全部严格配对。

**收益决定**：共享项仍是既有目录恢复、标题角色与机械清理；提纲未晋升与渲染误判回滚不是同一机制，说话人段界与header来源行也不能拼成新规则，故R7 **零新增生产规则并停止本批**。温卢fresh未核的8个空框页已由主Agent逐张读完并核三格式前缀，无额外缺页证据。最终机器核对 `../_regress/holdout-next/next-pair-r7/next-pair-r7-final-acceptance-summary.json`；病例399–400与收敛看板同步，后续换用合格新书，不拆病例、换目录或改计数规避收益门。


### 2026-11-27 R8换书完整验收与停止线

R8选用《极权主义的起源》397页／0书签和《大饥荒：1959-1961年的中国人口》241页／10书签，继续MinerU，不做A/B、不改Agent内核、不新增Unlimited OCR。原PDF、Stage1原始缓存和baseline均保留，输入及历史未调试证据见 `../_regress/holdout-next/next-pair-r8-intake.json`。两本普通管线、默认BCA、独立readonly fresh、主机／写入审计、EPUB／MD／TeX实读均完成，最终汇总为 `../_regress/holdout-next/next-pair-r8/next-pair-r8-final-acceptance-summary.json`。

阿伦特默认=`d3415017f912451fad35debe6e4b93ee`／readout=`884236ce544a45a1a5f4e2067c1c6996`恢复第三部330个缺块与多个标题，fresh=`5033994c9fb4461cb017832652929552`／readout=`b1b76d071cfd4ab6ba62124209238454`另证p154章题仍为普通段、chapter_000伪章和前页归属问题。主Agent直接读p154、p29及p241：默认“源缺第二章题”被原图推翻；p241原图／文字层均为“少救”，改“少数”不能算OCR纠错，目录异文不覆盖本页原字，停止源字更正线。大饥荒默认=`9bec00b97478439fb2530dd1897688af`／readout=`c30eaa0765d745a694578fc2d26c9fcf`恢复目录、p9正文和河北层级，fresh=`9b72e30110f740b1aa1e3dd40358ac3a`／readout=`05e08479af884ccb80ab660d6c34d26e`另证表6／17合计行误header与9处书目续并。主Agent已读所有相关原页及三格式；无Popo页124／193分别为真实空白／跨页续文承载，p212→213与末页证实源扫描缺附录／后记，不能伪造恢复。

两本默认写入均非全部严格dry→apply配对，fresh均零成功书籍写入；baseline／Stage1／PDF／归档保持，最终匹配宿主为空。质量门pending、格式fail、exam／TeX未执行，整书均不接受。**收益决定**：共同改善是既有目录与标题恢复能力；阿伦特前页范围／标题角色／源字改写与大饥荒表格角色／书目contd不构成共享新根因，故R8零新增生产规则并停止本批。单书收益、fresh反证与源不完整边界分别见病例401–402及两本 `plain-inspection/*-fresh/targeted-source-read.json`。本轮没有生产代码改动，未运行或宣称强制测试链全绿；后续换合格新书，不拆病例或改计数规避收益门。


### 2026-11-27 R9换书完整验收与停止线

R9选用《中国古代小说中的性描写》402页／0书签和《文革史》377页／7书签，继续MinerU，不做A/B、不改Agent内核、不新增Unlimited OCR。两本均核SHA与未发现同名调试记录，原PDF、Stage1、baseline保留，登记 `../_regress/holdout-next/next-pair-r9-intake.json`。普通草稿、默认BCA、独立readonly fresh、主机／写入审计、EPUB／MD／TeX实读及失败恢复证据均完成，最终汇总 `../_regress/holdout-next/next-pair-r9/next-pair-r9-final-acceptance-summary.json`。

xiaoshuo默认=`1ffde8c964464877b174bc6b98b79e54`／readout=`6f1fd22c3f33473d86ed024517f4875d`恢复印刷目录与“性·人物·审美”，fresh-r2=`816e42b89b9f40659d8dcac0e268869e`／readout=`866d7c9b86d34c7e9a2e8f58fbeb9d28`另证块内页码192／204、圈码®与标题OCR，355 marker未建立链接。主Agent已读p146真实注文及全部16个无Popo正文页，确认跨页合块承载，p402只有软件水印。wenge首次默认与恢复均400，改从原baseline启动同引擎新session，默认-r2=`d35666737a1b453d8b27157f70167b78`／readout=`502405ea56094e6cbbc629e28ed90396`恢复目录和两个第一节标题；fresh首次为MALFORMED_RESPONSE，恢复=`895e50b40a3747039fa4aaeb56238222`／readout=`32986bd084524ab0b9688974f884335a`另证p106／p149独立段误并、卷末标签粘连及无注文上标。主Agent已直接读这些原页和三格式，未把模型候选数全当作已核事实。

两本默认写入均非全部严格dry→apply配对，fresh均零成功书籍写入；baseline／Stage1／PDF／归档与代码指纹一致，最终匹配宿主为空。质量门pending、格式fail、exam／TeX未执行，整书均不接受。**收益决定**：目录指纹守卫丢弃与目录检测漏检不是同根；`popo/inference.py:merge_rules`虽为两书共享的既有宽候选，但误并缺少区分合法续写的统一窄守卫，不能新增省略号禁合并规则。故R9零新增生产规则并停止本批，未运行或宣称强制测试链全绿。病例403–404及两本 `plain-inspection/*-fresh*/targeted-product-read.json` 保存单书与fresh证据，后续换合格新书，不拆病例或改计数规避收益门。

### 2026-11-27 R10默认实物、独立fresh阻断与停止线

R10选用《性学观止》811页／1019书签和《卢麒元文集2001~2022》2706页／834书签，均核历史未调试证据、SHA与原页，继续MinerU，不做A/B、不改Agent内核、不新增Unlimited OCR。原PDF、Stage1原始缓存和baseline保留，登记 `../_regress/holdout-next/next-pair-r10-intake.json`。最终机器汇总与断言为 `../_regress/holdout-next/next-pair-r10/next-pair-r10-final-acceptance-summary.json`。

**xingxue完整验收链已完成，整书不接受。** 默认attempt=`3cd1769b5cff4acaa587766bc80e21f8`／readout=`e0a42b21acbd4216956adbf1f6da17ca`恢复印刷目录、第1章章题、第14章及第17–24章独立单元，403→413nav，EPUB／MD／TeX缺块27／31／83→19／21／72。fresh=`eec5ea506c2c40499c21f03c24faca34`／readout=`8c2480e735a74a4bbaedd15cee06f823` completed，另证第21／22章合并、章号、专题框标题、题词与封底缺口。主Agent已读关键原页、nav及三格式；10个无Popo页均核，新增6页未见误删正文。1471 work／frozen、1469 baseline、489原缓存、3919 archive与PDF保持，fresh零成功书籍写入，最终宿主为空。real_loss_total=9中7条为幻觉／自评文本移除、2条为段界差异，比较口径仍false；质量门pending、格式fail、exam／TeX编译未执行。

**luqiyuan默认改善成立，但独立fresh未完成。** 首次默认及恢复均400后，从原baseline另起同引擎新session，默认-r2=`a0d82a6385af40c4abd4d6bab219e6ce`／readout=`a890833814d84d369f7ccf1b0206e0e0` completed，恢复31页印刷目录、2个缺失文章题及3个标题层级，365→371nav，缺块4／2／16→3／2／15，real_loss=0。普通草稿toc_entries=0不等于没有印刷目录；14个无Popo页已逐张读完，13页正文由跨页合块承载且三格式前缀命中，p2706只有页脚。162 work／frozen、161 baseline、53原缓存、212 archive与PDF保持，最终宿主为空。仍有大量文章未独立成章、年份标记、公式残留、contd及TeX缺口，整书不接受。

文集fresh首次 `0bbab199ecec442b825f25b020685cc0`、恢复 `9de20d5dc90f4a3f94c9f1168d2024fa`、新会话 `75a77622c55e4e78bc3a670511c60ecf` 及其恢复 `9c53766a72a845c7a82835824510bb4d` 均返回 `400 Content Exists Risk`，没有可用answer；两次恢复预检零工具、零用量。失败readout=`d4945753ffb549ad9f4679e3e501e7d7` 与 `../_regress/holdout-next/next-pair-r10-luqiyuan-fresh-r2-failed-host-audit.json` 只证明零成功书籍写入、原输入／默认冻结产物／归档保持及宿主为空，**不是fresh验收报告**。默认r2与另一本fresh成功，故不把400解释为额度耗尽。现有运行时仅声明deepseek-flash；官方模型表显示deepseek-v4-pro不支持视觉输入，适配器未声明其它备用文本模型，不能用纯文本检查冒充页图亲读（https://api-docs.deepseek.com/quick_start/pricing/）。当前授权候选池没有其它已核合格新书；不再开fresh-r3或盲换模型。需要支持视觉且能正常处理本书的BCA文本模型／供应方恢复，或新增已授权、未参与相关规则调试书目，保存证据并标记blocked。

**收益决定**：两本默认均有实物改善，但xingxue已有643条toc_entries而文集为0，目录机制不同；跨双栏专题框与连续短文章的标题漏识别缺少统一、可证不误伤的窄守卫；文集合法跨页合块不能反推新增禁合并规则。因此R10零新增生产规则并停止本批，不追加同书修复回合，不宣称整批完整验收或缺陷类收敛。完成default／fresh的SDK用量合计44,037,798 tokens，首次默认失败另3,622,761，文集首次及r2 fresh失败另1,529,264，均非余额或费用。病例405–406同步；本轮没有生产代码改动，未运行或宣称AGENTS强制测试链全绿，未commit/push。

### 2026-11-27 R11换书资源恢复与固定草稿启动

R10文集fresh持续400后，用户明确“跑不了就换一本”，不停掉整个泛化循环。最近10本候选均已用于R6–R10，不复制旧书或改名重跑。现从本机Downloads选择《资治通鉴新注》第1册1003页／0书签和《增广贤文》162页／266书签，继续MinerU，不做A/B、不改Agent内核、不新增Unlimited OCR。

两本在项目Markdown、_regress/output记录和产物文件名中均未见该书自身的调试记录；《秦汉史讲义》正文引用《增广贤文》不算本输入参与调试。此结论限于当前可核历史，不冒充绝对未使用证明。原PDF与暂存SHA逐项一致，登记 `../_regress/holdout-next/next-pair-r11-intake.json`。

主Agent已亲读26张原页。资治有卷次、纪年标题、随段圈码校注与总目，p26卷第一／周纪一，p1002印刷页977正文结束，p1003仅数字化元数据。增广有同页小编号原文／译文／评点、外侧书眉及封底条码，p161印刷页156正文结束，p162封底。两本首页至末页形态不同，零或266书签不直接当章节真值，原页证据在 `../_regress/holdout-next/candidate-r11/`。

两条固定普通管线任务 `bash-uzee46u1`／`bash-i4ugo550` 已启动，输出 `../_regress/holdout-next/next-pair-r11/plain/`，baseline不预修。后续仍须实际读草稿nav与三格式、逐页核无Popo页，再完成默认BCA、独立readonly fresh、主机／写入审计及共享根因门槛。当前只有换书与输入资格成立，尚无默认收益或类收敛，零新增生产规则，未commit/push。

**增广普通草稿实读与默认启动**：普通管线后台wall=183.020秒／日志180.6秒，Stage1=1964块、Popo=1675块。QC黄灯、toc_entries=0、missing_real=0；实际227nav、链接有效、0 XML错误，三格式缺块均0、缺标题各7。主Agent逐条读nav及MD／TeX样本，前十个小编号单元并入首章，原页p12十七被输出为+七、p42七十七被输出为七+七，多个编号单元未独立入nav，整书不接受。13个无Popo页均逐张读完，由四个跨页文本块承载，逐页前缀在EPUB／MD／TeX全部命中，证据 `../_regress/holdout-next/plain-inspection/zengguang-r11/no-popo-product-read.json`，不能把无块直接当缺页。默认prepare后，初次 `bash-xa09kkjp` 因主.venv缺SDK元数据在模型前退出，未创建attempt；改用既有 `bca-dsh-spike-001/venv` 并核SDK／mcp／Node／DSH版本，生成 `next-pair-r11-runtime.json`，以 `bash-48g187kq` 启动同一prepared baseline，未安装依赖或重复prepare。尚无默认／fresh收益；资治普通管线继续。

**增广默认实物与独立fresh启动**：默认attempt=`10ab6ed26bed4a59aa97d2b170f9ffd1`／readout=`b9904d2c293a43369e747a13036214df` completed，后台471.168秒，129工具／44内联图，SDK totalTokens=21,457,314。主Agent逐条读245nav与实际MD／TeX：多个小编号单元恢复，十七等OCR章号更正，扉页与封底来源及850×1168正文恢复，nav227→245，新增p3地址与p162馆藏标签图已亲读。模型“章号全部正确”被实际 `七+七` 反驳，七与整十标题仍未独立送达；缺标题8／8／9，整书不接受。compare real_loss=37均为旧OCR章号替换，比较口径仍false。p22死功夫、p74百行孝当先、p119日食三升均经原页证实，未按常见写法误改。34 dry／27 apply仅23严格配对；36 work／frozen、29 baseline、9原缓存、40 archive与PDF保持，最终宿主为空。独立readonly `zengguang-fresh` 已从冻结副本启动，携带40 archive／49预览，任务 `bash-fkeh78gd`，尚无fresh结论或共享新根因，零新增生产规则。

**增广fresh收尾与单书候选根因**：fresh attempt=`051cccae2adc4249b6a1bcc29e42b3c4`／readout=`3e62ec7d9a644837b4cf6368ee3aba69` completed，417.406秒、86工具／12图，SDK totalTokens=12,573,288；零成功书籍写入，36 work／frozen与默认一致，29 baseline、9原缓存、40 archive与PDF保持，49源预览保持并新增17只读预览，最终宿主为空。主Agent逐页及三格式核实三处切词：p110→111掩盖另一种倾向、p112→113猪身上、p138→139子弟，EPUB实际块把增广贤文插在词中。`七+七`与后页标题重复仍未闭合，整书不接受。整十标题为有效level2，却被 `_similar` 对二十／二十一等连续编号的包含判重吞并；真实字段、代码语义和章首错位一致，见 `../_regress/holdout-next/plain-inspection/zengguang-default/round-number-similarity-diagnosis.json`。这只是单书候选根因，不直接采纳structure_rebuild或批量清理建议，待第二本真实产物决定零新增规则或最小修复。

**资治外层超时、缓存恢复与替换书**：资治整书管线 `bash-uzee46u1` 在外层3600.342秒超时，未形成完整1003页baseline，不计作完成书目。已通过只读 `get_batch` 保存前五片原始ZIP与content_list／MD到 `../_regress/holdout-next/next-pair-r11-zizhi-raw-cache/`，合计6675块、覆盖1–1000页，第二片1289块；未重新提交OCR，原PDF保持。恢复脚本的本地导入错误单独留档，非生产代码修改。

按用户换书指令，当前配对改为 **增广贤文＋性经验史**，不拼接baseline。替换书144页／17书签，SHA=`1d1aa14a…6bdf` 暂存一致，9张原页已读，含译者前言、页边码和脚注；`next-pair-r11-replacement-intake.json` 已登记。独立MinerU任务 `bash-r4h9cp29` 已启动，尚无其草稿、默认、fresh或共享根因结论。整十标题的 `_similar` 候选仍只属增广单书证据，零新增生产规则，未commit/push。

**性经验史固定草稿与默认启动**：普通管线后台405.003秒／日志403.1秒，Stage1=719块、Popo=313块。QC红灯为第一章未锚及1个幻影合成标题；实际17nav／5个正文单元，链接有效，三格式缺块／缺标题均0，但第一章被书名吸收、印刷目录与书名页排除仍需默认复核，整书不接受。13个无Popo页全部逐张亲读：8页真空白；p21／47／87／91／129分别由前页块67／124／200／210／286承载，逐页前缀在Popo及EPUB／MD／TeX全命中，证据 `../_regress/holdout-next/plain-inspection/xingjingshi-r11/no-popo-product-read.json`。默认 `xingjingshi-default` 已从原baseline启动，尚无默认／fresh收益或与增广共享新根因，零新增生产规则。

**性经验史默认实物与fresh启动**：attempt=`4437007e45c845b4ad2428b37735edef`／readout=`d2673e62828c4c008ea17fffa491fd6b` completed，469.810秒、146工具／19图，SDK totalTokens=25,036,008。主Agent逐条读20nav与实际MD／TeX：p2书名页、p10印刷目录、第一章章号先导与主标题、两个真实节首恢复，nav17→20；p2社标与p11章题图已亲读，p143版权与p92“一样。”来自原页。实际27 noteref／27目标、零悬空、无MathML内noteref污染，p6→p7跨页①②绑定方向正确。22 dry／27 apply仅16严格配对；26 work／frozen、17 baseline、5原缓存、69 archive与PDF保持，最终宿主为空。compare real_loss=2为合成书名与空白页英文自评，比较口径仍false。nav首章缺“第一章”字样是另一显示机制，不能与增广 `_similar` 混作同根；另有5条注文证据、2条contd，整书不接受。独立readonly `xingjingshi-fresh` 已启动，携带69 archive／23预览，任务 `bash-4iuvywd2`，尚无fresh结论或共享新根因。

### 2026-11-27 R11两本完整验收与停止线

R11当前配对为《增广贤文》与《性经验史》，资治外层超时后按用户换书指令替换，未拼接输入或baseline。两本均完成原PDF→固定普通草稿→默认BCA→独立readonly fresh→主机／写入审计→EPUB／MD／TeX实读与无块页核销；原PDF、Stage1原始缓存和baseline保持。最终机器汇总与断言 `../_regress/holdout-next/next-pair-r11/next-pair-r11-final-acceptance-summary.json` 通过。

增广默认恢复多个小编号单元与来源，nav227→245；fresh独立确认整十标题缺失和三处切词，`_similar` 对连续编号包含判重为单书候选根因。性经验史默认恢复书名页、目录、第一章与两个真实节首，nav17→20，27 noteref／27目标、零悬空；fresh另证（四）失级、同块多①、无号续注加※、标点全角化及首章缺章号等。两本整书均不接受，默认写入均非全部严格配对，质量门pending、格式与比较门按各自实物记录，exam／TeX编译未执行。

**收益决定**：性经验史没有复现增广 `_similar` 的根因；其heading_attachment显示、（四）失级、注文身份和标点与近似标题吞并不是同一机制，故R11零新增生产规则并停止本批，不追加同书细修、不宣称通用能力或类收敛。完成default／fresh的SDK用量合计72,645,728 tokens，非余额／费用。资治超时未形成完整baseline，恢复前五片6675块原始ZIP，只作未完成输入保全，不冒充新书或收益。病例411与看板同步，后续换书另核授权与历史，不拆病例、换目录或改计数规避收益门。

### 2026-11-27 R12文字层短文输入与启动

R11已停止，不把整十标题的单书候选根因强行共享。R12选用《极权主义与文革》26页／0书签，SHA=`80b8df87…7aa1` 暂存一致；项目Markdown与_regress记录未见该书自身调试，限当前可核历史。主Agent已读p1／10／20／26：思想实验、情景角色、数字小节和项目符号，属网页打印短文而非长篇教材；fitz提取样本有重复行文，baseline不预修。登记 `../_regress/holdout-next/next-pair-r12-intake.json`。

现以同一MinerU的 `--no-ocr` 参数运行 `bash-8r6zof3d`。后续日志实测为 `OCR=自动` 且仍上传并调用MinerU API，故不是本地文字层直读，未证明可避开队列；先前对此参数的本地路径理解有误，已按日志纠正。未更换OCR供应商、不发起Unlimited。资治原单页仍为pending，恢复缓存只保全，不冒充第二本完成输入；另一本继续盘点，不以旧书或不合格副本凑对。

普通管线137.071秒结束，Stage1／2完成并保存Popo=421块、15个结构单元，但Stage3在 `stage3_epub.py:4868` 写EPUB时失败：ebooklib将标题赋给 `_title.text`，lxml拒绝NUL／控制字符。原始Popo及structure中确有 `\x00`，包括三个部题及两个数字小节标题，扫描证据为 `../_regress/holdout-next/next-pair-r12-jiquan-xml-control-candidates.json`。失败时根目录EPUB只是partial，不是有效成品，也无完整MD／TeX；不能称固定草稿验收已通过。原PDF、Stage1、Popo与失败baseline均不预修，不顺手清理重复字或标点。默认 `jiquan-default` 首次 `bash-yeu5epen` 在模型前被运行器拒绝： `baseline/epub/` 没有唯一有效EPUB，零attempt／零模型用量。

**前置数据恢复而非默认收益**：原MinerU清单与Popo各有24个字符串含U+0000，原PDF全26页文字层无非法XML控制字符；p8／p22高清标题页已读。隔离work经 `popo_update` dry→apply仅删除这24块的U+0000，不猜补字母／撇号、不清理其它OCR错误。`structure_rebuild` dry会新增28／删除9／移动11个节点，超出本恢复范围，未apply；代码确认Popo正文和标题不从structure.tree取值，保留原树。`render_outputs` dry→apply真实生成三格式，43nav／链接有效／EPUB、OPF、NCX严格解析0错误，MD尚缺2块待归因，整书不接受。证据 `../_regress/holdout-next/next-pair-r12/jiquan-control-recovery-summary.json` 与 `plain-inspection/jiquan-recovered-r12/`。现从明确标记的恢复草稿启动 `jiquan-default-r2`／`bash-8a7q5obs`，原失败快照、Stage1、baseline及恢复审计均保持。

**默认与独立fresh完整链、真实反证和停止线**：默认attempt=`598f93c4512646c684919031234e4617`／readout=`f3291c64b9134c33af12be011a532312` completed，628.350秒、106工具／15 render_page调用，SDK totalTokens=465,543。主Agent逐条读64nav及三格式：11个正确编号章、第1页正文回归、410块content与59级／28条contd／2型改变，实际结构和OCR清理改善成立，但不宣称全部改写已逐字全等。默认5 dry／30 apply仅1严格配对；12 work／frozen一致，12恢复baseline、3原缓存与PDF不变，32 archive，最终宿主为空。fresh=`52908ed9ac1142f4a0e0cd9a9a1619a9`／readout=`047c17ebfbcb41a79283f20282587301` completed，307.962秒、324,446 tokens，零成功书籍写入；12 work／frozen与默认一致，12 baseline、3原缓存、32 archive与PDF保持，20源预览＋20新只读预览，最终宿主为空。

主Agent直接核原页与成品：默认 `popo_remove(ids=[1])` 后EPUB正文没有“极权主义与文革”书题，MD／TeX文档题、元数据和封面像素不抵消，**停止默认文本修复线，整书不接受**。无独立封面，cover.jpg是第1页正文截图；p11确有编号点和加粗引导行，编号缺失与未晋升挂账；p17空文本框有正文且由跨页块266在三格式送达。字面**有原页证据，不能将37条检查提示全算损伤。MD三处“缺题”均为 `_strip_md_table_syntax` 与源needle的 `|` 口径差异造成的误报，未改检查器。26页均有Popo块；探索性PDF全文匹配不可靠，已在 `plain-inspection/jiquan-default-r12/pdf-comparison-caveat.json` 标为不用于验收。质量门pending、exam／TeX编译未执行。两回合SDK合计789,989 tokens，非余额／费用。只有一本书真实产物，没有共享新根因，**零新增生产规则并停止本批**。最终机器汇总 `../_regress/holdout-next/next-pair-r12/next-pair-r12-final-acceptance-summary.json`，主Agent定向证据 `plain-inspection/jiquan-fresh-r12/targeted-product-read.json`。资治1001页仍pending，当前其它已核候选均有旧调试记录。**最终资源复核仍无合格第二本，Goal标记blocked而非complete**；R12入选书完整链已完成，但pair不完整、无共享新根因、缺陷类不收敛。证据 `../_regress/holdout-next/next-pair-r12-final-resource-review.json`。恢复需要两本不同版式、完整、无密码、已授权且未参与相关调试的PDF，优先《现代汉语》（黄伯荣、廖序东，完整一册）与《社会研究方法》（艾尔·巴比），备选《艺术的故事》或合法Book of Proof／The Open Logic Text。本轮未改生产代码，未运行或宣称强制链全绿，未commit/push。

### 2026-11-27 R13新授权书目与固定管线启动

用户提供十本候选并明确继续目标，R12资源阻断解除，Goal恢复active。首选《现代汉语（增订四版）下册》271页／5书签与《社会研究方法》410页／398书签，暂存 `inputs/{xiandai,babbie}.pdf` 与原件SHA逐项一致，原文件未改；两本无密码、无可用文字层，当前可核历史下未见自身规则调试，旧书正文提及不算本输入调试。

主Agent已读18张原页。现代汉语有封面、印刷目录、第五章语法、修辞正文、表格、圈码小例及补充练习，p270声明、p271基本空白；社会研究方法有丛书序言、篇—章—节目录、第一章章扉、问卷与正文，p408／409丛书信息、p410空白。两本均非AI摘要或节选，版式不同。登记 `../_regress/holdout-next/next-pair-r13-intake.json` 与 `candidate-r13/`。

两条固定MinerU普通管线 `bash-korsf2h0`／`bash-uw2n3w6l` 已启动，输出 `next-pair-r13/plain/`，不发起Unlimited、不改Agent内核、不预修baseline。后续仍须普通草稿QC与三格式、默认BCA、独立readonly fresh、主机／写入审计及共享根因门槛；其余八本留待后续，未并发十本。当前只有输入资格与暂存完成，尚无转换收益或类收敛，零新增生产规则，未运行或宣称强制链全绿，未commit/push。

**xiandai固定草稿与默认启动**：普通管线231.339秒／exit0，Stage1=5582、Popo=4948；QC红灯，131目录条目、100/126锚定、26未锚、123孤儿标题、3章题无目录条目。主Agent逐条读102nav及MD／TeX：链接有效、0 XML错误，但大量第五／六章正文挤在少数单元，p5–8印刷目录keep=false；格式缺块EPUB3／MD141／TeX51、缺标题0／2／2，待逐项归因。p271无Stage1／Popo块，与原空白页一致。证据 `plain-inspection/xiandai-r13/`。默认 `xiandai-default` 已从原普通草稿prepare并启动 `bash-qz46le0i`，未预修、未注入答案；原PDF／Stage1／baseline保持，babbie尾片19:20:30按既有900秒守卫拆为401–405／406–410，原管线继续，尚无其草稿或共享根因，零新增生产规则。

**xiandai默认实物与fresh启动**：默认attempt=`3732da65d5ca42488dc27929b872c5da`／readout=`9461cabbb1f948cbaaecebf78b666989` completed，760.309秒、241工具／48实际内联图、687,354 tokens。主Agent逐条读134nav及三格式：第五章与各节、第六章、印刷目录与后页边界恢复，nav102→134，实际结构改善成立；p4出版三行恢复，p2透印、p110文字树与p271空白均核。EPUB／MD／TeX缺块0／140／78、缺标题0／1／1；例号①②在EPUB成为noteref、MD变成[^4]/[^5]、TeX插入 `\footnote`，是真错误。`内容简介`在EPUB front_02存在但MD／TeX缺失，p59表题与页底均有①，模型“无marker”不采信。31 dry／30 apply仅25严格先前配对；231 work／frozen一致，230 baseline、76原缓存与PDF不变，617当前归档无既有对照，55预览，最终宿主为空。独立readonly fresh `bash-6b6a3ci6` 已从冻结副本启动，携带617 archive／55预览，baseline仍为最初普通草稿；结构重建dry新增119／移动298且会误提升约50个问句／展示标题，未apply。xiandai fresh已完成，整书不接受，尚无第二本共享根因或类收敛，未运行或宣称强制链全绿。

**xiandai fresh收尾与直接反证**：attempt=`10b5f969eef1439db586aa45a0ac754a`／readout=`208f11b363834356bcb53ba1834d550f` completed，309.871秒、77工具／17实际内联图、327,165 tokens；零成功书籍写入。231 work／frozen与默认一致，230 baseline、76原缓存、617 archive与PDF不变，55源预览＋23新只读预览，最终宿主为空。主Agent核原页：p5有第五章、p6有第六章，而原始Stage1目录块分别从语法／修辞开始，front_03两章号均缺且只有4个大目录段。`二、实词`为原页加粗标题但Popo122仍text，三格式均未成标题；`内容简介`EPUB有而MD／TeX缺；正文例号在EPUB也误为noteref；三本工作目录均无 `footnote_bindings.json`，实际走 `stage3_epub.py:3708` 旧 `claim_footnotes`（`:3719`裸圈码匹配），不能区分例号与真注号；p59表题与页底有①，fresh仅45/46注文链接。block626的contd=624跨过独立例⑮，不能向后改指。tree 469节点／Popo title 502，但86条提示含不应晋升的问句，66个下级候选也未全数亲证。两回合SDK合计1,014,519 tokens，非余额／费用。xiandai完整验收链已完成，默认改善与fresh反证并存，整书不接受，不追加该书默认修复或生产规则；babbie尾片继续原MinerU任务，尚无共享根因。

**末页等待与备选边界**：401–410尾片先后按既有900秒守卫拆为401–405／406–410、401–403／404–405、401–402／403，最新一次19:50:32；仍是云端排队，尚无整书baseline、默认或fresh，不记完成或内容拒绝，未手工重传或改用Unlimited。备选《艺术的故事》690页／43书签已暂存 `inputs/art.pdf`，SHA与原件一致，已读封面、版权、图版、索引，仅作备选未启动OCR。xiandai旧 `claim_footnotes` 根因仍限单书，未改生产代码。

**babbie超时与art替换**：babbie整书管线在外层3600.348秒超时，未形成完整410页baseline。前两片原始ZIP及content_list／MD已只读恢复到 `../_regress/holdout-next/next-pair-r13-babbie-raw-cache/`，覆盖1–400页、2145块，逐ZIP CRC／SHA记录，原PDF不变，未重新提交OCR。原401–410及拆分后的401–405、401–403、401–402均仍pending，不能计为完成输入。按既定换书授权，当前配对改为现代汉语＋艺术的故事，不拼接baseline或收益。《艺术的故事》690页／43书签，暂存SHA一致，已读封面、版权、图版、索引；独立MinerU任务 `bash-3g6s15rh` 已启动，输出 `next-pair-r13/plain/art`。art固定草稿与默认启动见下，尚无默认／fresh或共享根因，零新增生产规则。

**art固定草稿与p214**：普通管线384.028秒／exit0，Stage1=5235、Popo=3863，含488图、47图注、3表，无页脚注。QC红灯：40目录条目、38/40锚定、2未锚、2幻影合成标题。实际45nav／链接有效／0 XML错误，第2章并入第1章，印刷目录keep=false；格式缺块EPUB4／MD7／TeX11、缺标题0／1／1，待归因。p214原页有连续正文，Stage1确有正文块但Popo未分配，不是空白页；默认应按原块恢复。证据 `plain-inspection/art-r13/` 与 `source-p214.json`。`art-default` 已从原普通草稿prepare并启动 `bash-0katysnc`，未预修或注入答案，原PDF／Stage1／baseline保持，babbie失败缓存不拼接，尚无默认／fresh收益或共享根因。

**art默认实物、主机审计与fresh启动**：默认attempt=`5488c88b2f63480185d7fa9dfd6bed9d`／readout=`0b377ea2e603407c92ad94cc555304b5` completed，后台wall=418.001秒、120工具／21实际内联图，SDK totalTokens=504,401。主Agent逐条读46nav及三格式：第2章独立为chapter_003，章号2位于章题前，印刷目录恢复到front_02，nav45→46，单书结构改善成立；nav标题不自带数字2属现有attachment显示边界。默认16 dry／16 apply仅12严格配对；1489 work／frozen一致，1484 baseline、494原缓存、1979 archive与PDF不变，21预览，最终宿主为空。主Agent另核p020裁图为146×108cm，不宣称43处尺寸替换全部已证。p214无Popo块但由block768跨页承载，五个原页关键句三格式均在，不是漏文。

**art fresh与R13停止线**：fresh attempt=`8442cea29ef1496daff03b8fe39f00f2`／readout=`fdf4dce87a8c45a88421955301d6c3c8` completed，后台wall=426.268秒、119工具／24实际内联图，SDK totalTokens=423,046；零成功书籍写入。1489 work／frozen与默认一致，1484 baseline、494原缓存、1979 archive与PDF不变，21源预览＋24新只读预览，最终宿主为空。主Agent直接核p10／16／151／171／268／287／304／512／550／613／657／660／661／664／666及三格式：EPUB缺表二两图和表四第一图而MD／TeX有引用；年表长表失真、p10／657边界错位、图注丢失／污染、水印与图内文字入正文、两处contd误并，整书不接受。p421→422为合法续行保留，528条contd未全核。全书唯一无Popo页为p214，已核销。定向证据 `plain-inspection/art-fresh-r13/{targeted-product-read,image-and-empty-page-audit}.json`。

**共享根因裁决**：现代汉语的例号误绑与艺术的书目星号非同型注文冲突；art p10标题在baseline已是失真文本，xiandai内容简介则是中文前页嵌套标题在MD／TeX导出时丢失，不能因“都有缺题”强行同根。R13零新增生产规则并停止本批，不追加同书默认修复，不运行或宣称强制链全绿。两书default／fresh SDK合计1,941,966 tokens，非余额／费用。机器汇总及断言 `next-pair-r13/next-pair-r13-final-acceptance-{summary,assertions}.json` 已通过；exam／TeX编译未执行，Goal保持active。

### 2026-11-27 R14机械原理课程设计＋陈阅增普通生物学

R13停止后换用两本已授权、当前未见自身调试记录的新书。《机械原理课程设计》101页／86书签，SHA=`5c5ce2f2…ad57`，数字版正文含公式、工程图与混合表格；《陈阅增普通生物学》554页／197书签，SHA=`7ae3abc4…a845`，扫描双栏教材含插图、图注、遗传图与三栏索引。暂存 `inputs/{mechanics,biology}.pdf` 与原件SHA一致，均无密码。主Agent已读18张原页，覆盖前言、正文、图版、索引、参考文献及封底。登记 `next-pair-r14-intake.json` 与 `candidate-r14/`。两条固定MinerU普通管线 `bash-d9bsg9py`／`bash-tt2tileb` 已启动，输出 `next-pair-r14/plain/`；不发起Unlimited、不预修baseline，尚无草稿、默认／fresh或共享根因结论。

**mechanics固定草稿与默认恢复**：普通管线98.674秒／日志96.9秒，Stage1=1319、Popo=1286；QC黄灯，27/27锚定、97孤儿标题。75nav／0断链，格式缺块EPUB0／MD0／TeX30、缺标题各3。p7原页有第1章／概述／1.1／1.1.1／1.1.2，toc6–7 keep=false吞章首，p9同字只是运行头；101页均有Stage1／Popo块。默认attempt=`a257cbabe11e4f08ba7d90e61e79f30c` 第69步遇 `STREAM_CLOSED`，失败readout=`c1037014936c49b397bc4fa491ca387b` 与失败主机审计已保存，root0／SDK清理确认；仅同session恢复一次 `bash-g3uwlr5s`，不重放写入、不冒充完成。

**biology固定草稿与默认启动**：普通管线486.669秒／日志484.9秒，Stage1=7399、Popo=6734；QC红灯：25未锚、59空章、missing_real=3。159nav已逐条读，前5章并入书名单元，第14／21／24／30章等章界和参考文献归属错误，0断链；格式缺块EPUB12／MD24／TeX83、缺标题7／8／8。554页均有Stage1／Popo块，p15章扉与p16正文被toc12–16排除。默认attempt=`b2e709a9266e419db148f961f07ec4e2`／任务 `bash-grdz9jyl` 已启动，baseline未预修。

**目录边界不能强行同根**：biology日志明确目录检测扩展到93页，再由标题交叉校验收窄到16页；mechanics的轻量原始front_matter响应未单独落盘，不能唯一归因于LLM或密度检测。两书同有toc吞正文的结果，但尚无共同最小修复点。`next-pair-r14/toc-boundary-diagnosis.json` 保存原页、Stage1、日志和代码路径，未改生产规则，等待默认与fresh。

**mechanics默认恢复与fresh**：首次默认 `a257cbabe11e4f08ba7d90e61e79f30c` 的STREAM_CLOSED恢复为 `43a44a1de40d4eccbcefca53d15425df`／readout=`1b2f917b50254607ab9ac764aee6d46d` completed。恢复359.185秒、92工具／10图、1,033,604 tokens；首次失败350.149秒、84工具／9图、424,157 tokens，原失败readout保留。实际79nav，目录、第1章概述与1.1系列恢复，75→79；三张表转图保留，文字不可检索。默认与恢复合计18 dry／19 apply仅12严格配对；768 work／frozen一致，755 baseline、251原缓存、2533 archive与PDF不变。fresh=`b994fef52a3d467798dccfe5a32e9eaf`／readout=`5f66d21d65fa4cdaa1ba95176403729d` completed，419.681秒、123工具／24图、451,451 tokens，零成功书籍写入；保护边界不变，13源预览＋32新只读预览，最终宿主为空。fresh另证章题重复、附录页码图、封底漏行、占位角色、标点与TeX引号问题，整书不接受。

**biology默认与fresh**：默认attempt=`b2e709a9266e419db148f961f07ec4e2`／readout=`c716f9d485fc403fa59b2143f1e2731c` completed，294.853秒、52工具／6图、369,803 tokens。目录12–14恢复，p15–16正文回归，馆藏三行插回，幻影图注移除，nav159→160；第1–5章nav仍缺。默认4 dry／5 apply仅2严格配对；2730 work／frozen一致，2729 baseline、909原缓存、3637 archive与PDF不变。fresh=`cb3e6165a7a8487f93f8fe593eccd4f9`／readout=`5b523ba230424d358daaa4633a0ae3bc` completed，316.670秒、66工具／5图、323,663 tokens，零成功书籍写入；保护边界不变，9源预览＋7新预览，最终宿主为空。主Agent直接反驳默认“p148三格式缺思考题”：EPUB locate、MD、TeX均有，误型保留但不缺内容；p538镜像伪文字、p287真实星号注文未绑定／错位、篇章与真实header章题仍挂账。

**数学标题共享根因窄修（RED→GREEN与完整验证）**：两本真实MD／TeX都重复输出数学标题。`stage3_export.py::_walk` 对无noteref数学标题 `get_text`，同时取MathML可见文本与annotation x-tex。新增 `h_math` 复用内联token通道，`_tex_math_title_tokens`保留章号间距；纯文本h与noteref h_inline不变。`tests/test_stage3_note_math_channel.py` 新增5例，3项先RED、两个负例通过，修后18/18 GREEN；`next-pair-r14-validation/summary.json` 的AGENTS 11项＋4相关文件共15项全exit0。三本缓存管线全exit0，Stage1=251／909／9不变；实际导出在 `(slug) (1)`，与对应缓存组成final验收目录后QC与实读，未拿旧目录冒充。`real-books/math-heading-epub-read.json`确认目标h节点单MathML、annotation保留；MD／TeX均单份公式。通用导出修复成立，但整书与缺陷类未收敛，Goal继续active。两本default／fresh SDK合计2,602,678 tokens，非余额／费用；机器汇总 `next-pair-r14/next-pair-r14-final-acceptance-summary.json`，exam／TeX编译未执行，未commit/push。

### 2026-11-27 R15材料力学I＋诊断学

R14已收尾，换用两本已授权且当前未见自身调试记录的新书。《材料力学I》414页／104书签，SHA=`96b7220f…d438`，为扫描公式教材；《诊断学》626页／227书签，SHA=`5c5198d9…b96d`，为文字层与彩页混排医学教材，含表格、编委、数字说明与封底。暂存 `inputs/{cailiao1,diagnostics}.pdf` 与原件SHA一致，均无密码；材料力学II旧调试不冒充本输入。主Agent读20张原页，诊断学p624–625为真空白、p626封底在。登记 `next-pair-r15-intake.json` 与 `candidate-r15/`。两条固定MinerU普通管线 `bash-2hat0966`／`bash-dbs8cssb` 已启动，输出 `next-pair-r15/plain/`；不发起Unlimited、不预修baseline，尚无草稿、默认／fresh或共享根因结论。

**cailiao1固定草稿与默认启动**：普通管线276.241秒／日志274.5秒，Stage1=5533、Popo=5641，含1101 equation、43页脚注；QC黄灯，97/97锚定、1个习题答案空章。主Agent逐条读141nav与三格式：九章和附录基本齐全、0断链，格式缺块EPUB26／MD27／TeX58、缺标题0／2／2，43个页脚注待处理。p21／23／40原页均为真实注文，p413无Popo但Stage1文本为空，是书签／导航元数据而非正文缺页。默认attempt=`7528aa4a0599460ebaca10cf1c8586c4` 已启动，baseline未预修。

**diagnostics固定草稿与默认启动**：普通管线434.055秒／日志432.3秒，Stage1=11948、Popo=10863；QC红灯：54未锚、1幻影、7空章，72nav把大量内容挤在书名单元，格式缺块EPUB29／MD140／TeX273、缺标题50／279／292。六个无Popo页已逐张读完：p18／19为真实目录，p23／29／105／624／625为空白，无正文漏失证据。`diagnostics-default` 已prepare／启动，原PDF／Stage1／baseline保持。两本后续fresh与共享根因门槛未变，零新增生产规则。

**cailiao1默认实物与fresh启动**：默认attempt=`7528aa4a0599460ebaca10cf1c8586c4`／readout=`fcc6681b696e4e75bfcb83d08cd30aee` completed，620.678秒、160工具／19图、373,928 tokens。实际142nav，印刷目录恢复，18条脚注绑定，附录Ⅱ与表6.1图片兜底，§I.5与p3遮挡字修正；p139半角`<`造成正文截断，内容提要／作者简介在MD／TeX缺行，7条无marker注文未链接，整书不接受。默认20 dry／19 apply仅15严格配对；6022 work／frozen一致，6002 baseline、2000原缓存、16027 archive与PDF不变。fresh任务 `bash-pxrgvpp4` 已启动。

**diagnostics默认实物与fresh启动**：默认attempt=`e04e2f6687bb4f198786d671569e52c3`／readout=`9feddf662910418ba53e2c3901802e03` completed，390.457秒、100工具／15图、426,281 tokens。恢复印刷目录和前三篇，实际44nav，撤回误加目录图；p144续写方向纠正，但大量章节仍降级，27个误标注文、运行头及表格／格式缺口未闭合，整书不接受。默认9 dry／9 apply仅4严格配对；2274 work／frozen一致，2267 baseline、755原缓存、3025 archive与PDF不变。fresh任务 `bash-hzlbnzds` 已启动。两本原PDF／Stage1／baseline保持，未新增生产规则。

**diagnostics fresh收尾**：attempt=`93d9aa4332144eb4a73181c74a10c1e6`／readout=`dc2e95c1f83f4f179b6b2a66a39e7303` completed，295.990秒、66工具／7实际内联图、369,498 tokens，零成功书籍写入。2274 work／frozen与默认一致，2267 baseline、755原缓存、3025 archive与PDF不变，21源预览＋10新只读预览，最终宿主为空，current_differences=[]。主Agent直接核p127蓝底章题条、p558病历模板、p5读者反馈和p626 ISBN图：真实章题被header排除，“辅助检查”模板小标题被提成独立篇；前页反馈段与封底定价缺失。p18／19目录由block138跨页承载，内容未丢但粘连；其余无块页为空白。compare real_loss=0不抵消结构失效和来源缺口。默认与fresh SDK合计795,779 tokens，非余额／费用。cailiao1 fresh attempt=`ee88ad3daffd4a57969b668b8b4694e2` 正在运行，尚无共享新根因或类收敛，未commit/push。


2026-11-27 **R15两本完整链停止线：默认单书改善、fresh实物纠错，零新增生产规则**：《材料力学I》与《诊断学》均完成原PDF→固定普通草稿→默认BCA→独立readonly fresh→主机／写入审计→EPUB／MD／TeX定向实读与无块页核销。材料恢复印刷目录、18条注文绑定及附录Ⅱ／表6.1图，诊断恢复目录和前三篇、纠正p144续写方向，均属单书实物改善；两本整书均不接受，原PDF、Stage1、baseline、archive保持，fresh零成功书籍写入，最终宿主为空。

材料 fresh=`ee88ad3daffd4a57969b668b8b4694e2`／readout=`70ac4c06416441139d928bccb3f86fce` completed，6022 work／frozen、6002 baseline、2000原缓存、16027 archive一致，20源预览＋15新预览。主Agent直接核表6.1：默认与fresh三格式均已引用同一图像，fresh整表未送达说法被实物否定，只余图片化不可检索。p139 EPUB保留不等式，MD／TeX缺比较符且有裸源码／错误转义；内容提要／作者简介缺独立标题但正文存在。p2封底下部、p3书名／出版社、p408归属、附录编号、注文链接及tree旧化仍未闭合。

诊断 fresh=`93d9aa4332144eb4a73181c74a10c1e6`／readout=`dc2e95c1f83f4f179b6b2a66a39e7303` completed，2274 work／frozen、2267 baseline、755原缓存、3025 archive一致，21源预览＋10新预览。主Agent核实p127章题被header排除、p558模板小标题误升part、p5反馈段和p626定价缺失；p18／19由block138跨页承载，p23／29／105／624／625真空白。compare real_loss=0不抵消结构与来源缺口。

**收益决定**：两书标题／来源／数学／表格症状没有证明共享的新最小根因；诊断真章题排除与模板误升篇方向相反，不能全局恢复header或晋升。R15零新增生产规则并停止本批，不改生产代码、测试或Agent内核，不追加同书默认修复。default＋fresh SDK合计1,380,353 tokens，非余额／费用；机器汇总 `../_regress/holdout-next/next-pair-r15/next-pair-r15-final-acceptance-summary.json`，共享判断 `shared-root-review.json`，直接证据 `../_regress/holdout-next/plain-inspection/{cailiao1,diagnostics}-fresh-r15/targeted-product-read.json`。本轮未运行或宣称AGENTS强制链全绿，exam／TeX编译未执行，Goal保持active，后续换合格新书。


2026-11-27 **R16新授权新书资格与固定管线启动**：R15完整链和23项机器断言已通过，零新增生产规则。R16选《生理学》450页／303书签（SHA=`63675d73…b2661`）与《人体寄生虫学》323页／0书签（SHA=`77edd293…030722`），暂存与原件一致、无密码，当前未见自身相关规则调试。主Agent已读印刷目录、正文、推荐阅读、双栏索引、彩图、附录药物表与封底；前者正文有文字层，后者主要扫描，输入形态不同。登记 `../_regress/holdout-next/next-pair-r16-intake.json` 和 `candidate-r16/`。两条固定MinerU普通管线 `bash-2szfqn35`／`bash-n5dtawzr` 已启动，不发起Unlimited、不预修baseline、不改Agent内核。尚无草稿、默认／fresh收益或共享根因，零新增生产规则，Goal保持active。


2026-11-27 **R16固定草稿实读与默认启动**：原两次启动包装器因GBK打印U+FFFD退出，但原粒子进程继续产出三格式；未重复上传，原退出码不可知。生理学Stage1=6226／Popo=5240，289nav挤在书名单元，QC红灯为3未锚／1幻影／7空章，格式缺块7／54／76；p36第二章为title level1／header，p23另有目录幻影。寄生虫Stage1=5244／Popo=4256，83nav缺前十章及第十五／十六章，QC红灯为47未锚／7非空块缺失，格式缺块11／38／68；p219章题header，p20第一章却是text未晋升。两本所有页均有Popo、0断链，但目录keep=false、格式缺题仍在，整书均不接受。主Agent已逐条读nav、关键原页与MD／TeX，证据 `../_regress/holdout-next/plain-inspection/{shengli,parasite}-r16/baseline-targeted-read.json`。默认 `bash-tzqo00wl`／`bash-7e5g0yyi` 已从原baseline启动，尚无共享新根因，零新增生产规则。


2026-11-27 **parasite默认收益与fresh启动**：默认attempt=`6aa58a8a417a410297efb2f598d29bba`／readout=`31c919794e7d4a4f9abd80d23337919a` completed，251.516秒、57工具／4图、372,827 tokens。恢复目录83→84nav；p167→168原页证明同句跨页，contd1883悬空改1884有效。前十章及第十五／十六章未恢复，缺题47／6／6，整书不接受；2528仍为header锚定标题，两处英文自评仍在Popo，未记清理收益。5 dry／3 apply仅2严格配对；1575 work／frozen、1574 baseline、524原缓存、1048 archive与PDF不变，宿主为空。fresh `bash-kcjq383a` 已从冻结副本启动，携带1048 archive／5预览，baseline仍为最初plain。证据 `../_regress/holdout-next/plain-inspection/parasite-default-r16/targeted-product-read.json`，尚无共享根因或类收敛。


2026-11-27 **R16两份fresh与锚定header章题共享窄修（通用能力，非类收敛）**：shengli fresh=`0d880cec56d54411ba56c5f12097564a`／readout=`6958acb2d2654bbb8f56b58fdc709c6b`，parasite fresh=`a06a37c845574ee59af465c37098054b`／readout=`39ee0f7ce11d498bbb4e6f5cc76cbb8f`，均completed、零成功书籍写入；默认冻结副本、baseline、Stage1、archive与PDF一致，最终宿主为空。主Agent直接核实：shengli默认十三章恢复伴随合成标题身份损失，p22目录正文、p5反馈段、p450定价、数学压平与前页粘连未闭合；parasite多章缺失、附录五表注仅EPUB缺失、p319错分、p323系列说明缺口、彩图碎裂、图注插句与拉丁全角化仍在，整书均不接受。

两本原始 `_anchored=true` title都被 `stage3_epub.py:_render_popo_body` 的header过滤，`stage3_export.py`复用同函数。仅该布尔锚定且type=title豁免，其他header、非title及无有效标记保持不动作。两项真实形态先RED，修后102项通过；AGENTS 11项＋4相关测试文件共15项全exit0，见 `../_regress/holdout-next/next-pair-r16-validation/summary.json`。

shengli／parasite／zengguang缓存管线全exit0，Stage1=515／524／9不变，实际交付work与final一致；第二章、第十六章按原source_id／_anchored在EPUB／MD／TeX送达，其他锚定标题亦恢复，三本compare real_loss均0，负例无锚定header。证据 `../_regress/holdout-next/next-pair-r16-validation/real-books/targeted-real-book-audit.json`、`../_regress/holdout-next/next-pair-r16/shared-root-review.json`。**仅通用渲染修复成立**；后续需至少两本合格新书默认不再同类手工兜底且误伤可控，Goal保持active。default＋fresh SDK合计1,763,719 tokens，非余额／费用；exam／TeX编译未执行，未commit/push。


2026-11-27 **R17单书资格成立与第二本资源缺口**：当前仅《系统解剖学》450页／414书签确认合格，SHA=`5f418507…b136b`，暂存与原件一致、无密码，当前未见自身相关规则调试。学术祛魅、金陵十三钗、枪炮、朱镕基传等均有既往调试；资治／社会研究方法尾页仍pending，不能拼接不完整baseline。主Agent已读封面、p16印刷目录、正文、图版、双栏索引、p448／449真空白及p450封底定价。固定MinerU普通管线 `bash-1e5rt0fq` 已启动，输出 `../_regress/holdout-next/next-pair-r17/plain/`，不发起Unlimited、不预修baseline。可先完成单书完整链，但pair不完整，仍需另一本完整、无密码、已授权且未参与调试的PDF。证据 `../_regress/holdout-next/next-pair-r17-resource-review.json`，尚无转换收益或共享根因，Goal保持active。


2026-11-27 **anatomy固定草稿与header默认无需兜底证据**：普通管线exit0／245.657秒，Stage1=5323、Popo=4636、176nav，QC红灯为9个数字资源伪章／10空章，格式缺块2／10／36。p33第一章运动系统 `anatomy:279` 为header／title level1／_anchored=true，已在默认EPUB chapter_002、MD与TeX直接出现，未经BCA手工补回，证明R16修复在一本合格新书默认流程有效；仍需另一本合格新书才可称类收敛。六个无Popo页已逐张核销：p11淡色背景，p27／445–449真空白；p444为索引末页却归补充后页。目录keep=false、数字资源伪章和来源缺口保持。直接证据 `../_regress/holdout-next/plain-inspection/anatomy-r17/baseline-targeted-read.json`。默认已从原baseline启动，pair不完整，零新增生产规则。


2026-11-27 **anatomy默认收益与独立fresh启动**：默认attempt=`42f4b904c05f4e5398058c211367a623`／readout=`79e64ffef4414f2294a2f411f25db8c0` completed，377.614秒、95工具／17图、447,218 tokens。实际恢复目录、封底署名与109元定价、扉页裁图，9个数字资源伪章清理；索引裁图送达但p439与跨页文字重复，不计收益，缺题9→0，p42误标注文恢复正文。主Agent已亲读完整扉页和两个索引左栏及MD／TeX引用。第一章 `anatomy:279`／_anchored=true保持。11 dry／18 apply仅8严格配对；1986 work／frozen、1973 baseline、657原缓存、3956 archive与PDF不变，宿主为空。仍有真实章题晚于正文、QR附属标签、p5反馈段、p450横幅与TeX／contd问题，整书不接受。fresh `bash-uoj76ug2` 已从冻结副本启动，携带3956 archive／19预览，pair不完整，零新增生产规则。


2026-11-28 **R17单书完整链停止线：header一本证据与第二本资源阻断**：anatomy完成原PDF→固定普通草稿→默认BCA→独立readonly fresh→主机／写入审计→EPUB／MD／TeX实读及无块页核销。默认目录、9个数字资源伪章、封底署名与109元定价、p2裁图与p42正文角色改善，compare real_loss=0；但真实章题晚于正文、p419索引起界错分、p5反馈正文与p450横幅缺失，整书不接受。fresh `e529ef67f0f8420ab3c0c8b5ca60122b`／readout=`a1f7dc76a05c4ddfbab18edf20e3c349` completed，551.914秒、165工具／22图、526,770 tokens，零成功书籍写入；1986 work／frozen、1973 baseline、657原缓存、3956 archive与PDF不变，19源预览＋27新预览，最终宿主为空。

主Agent直接证实p438块4530已含左栏文字，默认index_p439_left.png在EPUB／MD／TeX均重复，撤销该项收益。p419原页有索引横幅与QR，p444仍为索引末页；后页角色未闭合。第一章 `anatomy:279` header／_anchored=true在默认草稿直接送达，只算第一本合格新书默认无需兜底证据，不能称类收敛。default＋fresh SDK合计973,988 tokens，非余额／费用。只有一本合格新书，**零新增生产规则并停止本批；Goal按第二本资格缺失blocked**。恢复需要另一本完整、无密码、已授权且未参与相关调试的PDF，不能拿旧书改名、不同引擎拼接或不完整缓存替代。证据 `../_regress/holdout-next/next-pair-r17/next-pair-r17-final-acceptance-summary.json`、`shared-root-review.json`、`next-pair-r17-resource-review.json`；未运行或宣称本轮强制链全绿，未commit/push。

2026-11-28 **R18首批完整链：既有目录恢复共享，非新根因，停止换书**：《活着》与DK《The Concise Human Body Book》均完成原PDF→固定普通草稿→默认BCA→独立readonly fresh→主机／写入审计→EPUB／MD／TeX实读、失败页与无块页核销。bodybook普通管线exit0／283.7秒，Stage1=4735、Popo=4448、QC1；huozhe exit0／213.9秒，Stage1=2654、Popo=2185、QC0。两本原PDF、Stage1与baseline保留，未调用Unlimited、不做A/B或Agent内核修改。

bodybook默认attempt=`4d090d30dd914ad981cf8c64990accd7`／readout=`94af9c8ef34b49c3861f3d4908d596f1` completed，460.134秒，恢复印刷目录、3个章题与数字表达；15 dry／11 apply仅9严格先前配对。fresh=`af679ea0d37c456492678628abbb4df3`／readout=`2f77564fa3034f02882fa94ce0d3f537` completed，367.666秒、121工具，零成功写入；2100 work／frozen、2099 baseline、699原缓存、2797 archive与PDF不变，20源预览＋15新预览，宿主为空。主Agent实际读nav396与三格式，另证约40目录条目未承载、9个header图注缺失、p69生成伪文字及p200主图漏识别；p2真空白，p50多图不得盲并，整书不接受。

huozhe默认attempt=`84205c46589d4a8a9b207b76262b04c1`／readout=`4088adea5cf4427cb06aa8a5bae018ab` completed，833.285秒，清理正文页脚污染、恢复p21目录；18 dry／28 apply仅12严格先前配对。fresh=`c4397d1588ff450a8d6fc015a2f39660`／readout=`97a0092a85d44d5b8ea322754bb6adcb` completed，302.702秒、92工具，零成功写入；18 work／frozen、14 baseline、4原缓存、55 archive与PDF不变，25源预览＋29新预览，宿主为空。主Agent直接核p4／p14／p212原图均为“活着｜”，CIP原页为①I247.5，当前三格式仍有这些缺陷，整书不接受。

两本印刷目录恢复只证明既有structure_set能力，**没有共享新根因，零新增生产规则并停止首批**；页脚回退／header缺失、跨页句／旋转页列序、主图漏识别／多图角色不得硬凑最小修复，不新增块重排或Agent内核。default＋fresh SDK全消息合计76,503,587 tokens（input1,267,361／output325,122／cacheRead74,911,104，命中约98.34%，非余额或实际账单）。证据 `../_regress/holdout-next/next-pair-r18/next-pair-r18-first-pair-final-summary.json`、`next-pair-r18-first-pair-final-assertions.json`（20项全过）、`shared-root-review.json`、`plain-inspection/{bodybook,huozhe}-fresh-r18/targeted-product-read.json`。未改生产代码，未运行或宣称本轮AGENTS强制链全绿，exam／TeX编译未执行，未commit/push。Goal继续active，下一批nce3＋linear。

2026-11-28 **R18第二批nce3单书完整链，linear尾片使pair未闭合**：nce3完成固定普通草稿→默认BCA→独立readonly fresh→主机／写入审计→EPUB／MD／TeX实读与失败页核销，16项最终断言全过。普通管线exit0／313.1秒，Stage1=4422、Popo=3938、398 nav，QC黄灯；全nav实读发现Lesson 35在原p168和Popo均为title level1却漏入口。

默认attempt=`18147fb527ca4b1ebb3acba07797616f`／readout=`6db90bbc087847bc87edee83414048f7` completed，380.116秒、87工具，恢复160个误标正文块、36个透印伪文字、目录与Lesson 35，11 apply全严格配对。fresh=`fc5a7226abe94c758f52e62959267402`／readout=`b8e1aab2a10b498a990cd4ac4e381fea` completed，381.271秒、91工具，零成功写入；525 work／frozen、524 baseline、174原缓存、698 archive与PDF不变，15源预览＋26新预览，67指纹一致、宿主为空。

fresh另证95编号正文错位、56节标题角色、p2责任编辑／封面设计／ISBN条码、目录部分页码和9条版权contd，整书不接受。主Agent直接核p2原图、p11节标题／表头、p48徽标与Lesson 35成品，默认收益与剩余边界均保留。linear 401–408尾片pending，pair不完整，**无共享新根因，零新增生产规则**，不拼缓存、不换引擎、不在nce3继续堆修。default＋fresh SDK合计30,679,754 tokens，命中约97.34%，非余额或实际账单。证据 `../_regress/holdout-next/next-pair-r18-nce3-final-summary.json`、`next-pair-r18-nce3-final-assertions.json`、`plain-inspection/nce3-fresh-r18/targeted-product-read.json`；未改生产代码，未运行或宣称本轮AGENTS强制链全绿，exam／TeX未执行，未commit/push。Goal继续active，第三批双默认与后续书目继续。


2026-11-28 **R18第三批完整验收与连续章号共享窄修（通用能力，非类收敛）**：littlewomen与guwen均完成固定普通草稿→默认BCA→独立readonly fresh→主机／写入审计→EPUB／MD／TeX实读、失败页与无块页核销，32项最终机器断言通过。两次fresh均零成功书籍写入，work／frozen／default一致，baseline／Stage1／archive／PDF不变，源预览保持，67启动代码指纹一致，最终宿主为空；两本均无无Popo页。直接证据 `../_regress/holdout-next/plain-inspection/{littlewomen,guwen}-fresh-r18/targeted-product-read.json`。

littlewomen默认恢复目录、补充后页、正文块与QR，fresh另证p117首节诗与p195落款缺失、20/30/40章被吞、PART 2降级和p2/p524二维码未送达，整书不接受。guwen默认恢复11–20目录、卷六与原页支持的OCR纠错，fresh另证6个可见卷题错位、卷四缺失、续句切断及p3丛书名未以文字送达；92个未锚候选主要来自本PDF不包含的下册，不能当真实缺章，整书不接受。两本default＋fresh SDK合计83,445,673 tokens，非余额／费用。

跨批真实证据把R11增广与R18 littlewomen定位到同一 `stage3_epub.py::_similar` 包含判重：二十／三十等和CHAPTER TWENTY/THIRTY/FORTY被下一章吞掉。`stage3_epub.py:3704-3741` 仅在两侧章号可识别且不同的时候禁止包含判重；同名、同章号、无法识别及既有标点近似去重保持。`tests/test_stage3_export.py` 新增两组真实形态和两组负例，先2项RED后106项GREEN；真实块也从只剩二十一到恢复二十与二十一。

AGENTS 11项强制链全exit0，证据 `../_regress/holdout-next/next-pair-r18/similarity-fix/validation/summary.json`。zengguang／littlewomen／nce3以skip-mineru缓存管线回归，原PDF、baseline和9／3／174个Stage1文件不变。最终交付目录为各自 `(1)`；已纠正最初误读暂存旧副本，以下只采用日志 `done.product_dir`。zengguang nav 227→234恢复7个整十标题，real_loss=0；littlewomen nav 101→104恢复20/30/40章，21/31/41也独立，比较器仍保留1条“补充前页→Copyright”生成标签差异，原书文字未丢；nce3 real_loss=0、标题集合不变，Lesson 35不计为本修复收益。三份nav已逐条读，目标EPUB章首、MD和TeX均实读，nav链接无断链。证据 `../_regress/holdout-next/next-pair-r18/similarity-fix/real-books/targeted-real-book-audit.json`。

四十等Stage 2已降成text的形式没有标题可供该渲染规则恢复，七+七和后续畸形编号不自动推广；guwen卷级树／块序、littlewomen诗节／落款／二维码及其他header、注文、contd缺陷不由该修复闭合。**只证明一个通用判重修复，不能据此宣称整书或缺陷类收敛**；仍需后续至少两本合格新书默认不再需要同类手工兜底。exam／TeX编译未执行，未commit/push。第四批network与wanli默认／fresh已结束，审计继续。


2026-11-28 **R18第四批验收与失败链（35项断言通过，非整书通过）**：network完成固定普通草稿→默认BCA→独立readonly fresh→主机／写入审计→EPUB／MD／TeX实读；wanli完成默认与fresh，但MD／TeX未产出，**不标三格式完整验收链**。两fresh均零成功书籍写入，work／frozen／default一致，baseline／Stage1／archive／PDF保持，宿主为空。当前fresh代码无差异；default→fresh stage3差异来自第三批共享窄修，不伪称同指纹或A/B。

network默认恢复第1章标题链与p4–10目录，nav 234→250，15个枚举正文回位，p31重复分片清理。主Agent读全250 nav和三格式，fresh另证p208 212.56.134.0/24与p317两行SNMP十六进制三格式均缺、EPUB图A-9图注缺失（MD／TeX有）、\\-／\\~／代码围栏／※残段；168未绑marker与116未引用注文仍未闭合，整书不接受。证据 `../_regress/holdout-next/plain-inspection/network-fresh-r18/targeted-product-read.json`。

wanli默认恢复17页目录与p6两行，比较器real_loss=0仅表示未丢基线已有文字。fresh另证26个header正文／注文块、书眉污染、章级／附录错位、p2条码图、p3社标、p7书法、p278来源行及p283缺口，③4使多个工具和MD／TeX导出失败，整书不接受。p236由p235 id1945完整承载，先前漏文判断已纠正；p2 ISBN在EPUB中来自p4 CIP，不能冒充p2条码图恢复。证据 `../_regress/holdout-next/plain-inspection/wanli-fresh-r18/targeted-product-read.json`。

③4仅在wanli一本真实产物证明 `_marker_key` int异常，按门槛不修改生产代码；header缺陷族虽跨书成立，广泛自动豁免会误伤真实页眉，本批零新增生产规则。default＋fresh SDK合计59,819,087 tokens，非余额／费用。最终汇总 `../_regress/holdout-next/next-pair-r18-fourth-pair-final-{summary,assertions}.json` 与 `fourth-pair-root-review.json`，35项断言通过只证明证据链与边界。exam／TeX编译未执行。第五批openlogic／chemistry普通管线已启动，linear仍未形成完整baseline，未commit/push。


2026-11-28 **R18第五批：两本真实XML失败驱动的窄修与三格式回归**

- **真实根因与门槛**：openlogic的 `chapter_018.xhtml` 普通文本 `m<n` 被当成标签导致严格XML失败，Chemistry的 `chapter_013.xhtml` 图注英文双引号截断 `alt`。两本真实产物共同指向 `stage3_epub.py::_render_popo_body`，不是仅凭症状改规则。`compare_epub_text`／链接valid不代替严格XML或主Agent实读。
- **最小修复**：`stage3_epub.py:3376-3385` 新增 `_escape_popo_text`，仅保留既有sup/sub与精确 `mineru-algorithm` 容器；`:3626-3630` 普通源文本转义，`:4144`、`:4204` 图注alt属性转义。未知HTML仍转义，不改OCR、目录、页眉、tree、脚注或Agent内核。首版误伤算法容器已用真实回归反证并收窄，未计为额外收益。
- **RED→GREEN**：`next-pair-r18-xml-escape-red2.log` 的3项源文本／图注与合法标记反例先失败，`next-pair-r18-xml-escape-code-container-red.log` 的算法容器再失败；修后 `next-pair-r18-xml-escape-code-container-green.log` 为110项OK。`next-pair-r18/xml-escape-validation/tests-final/summary.log` 的AGENTS 11项及 `test_stage3_image_render.py`、`test_stage3_render_consistency.py` 全exit0。
- **真书与实物**：openlogic、chemistry、nce3均复用原Stage1缓存跑最终普通管线，最终产物在各自 `(2)`，验收目录组合同一次运行的工作元数据与最终三格式并逐SHA核验，不拼接不同引擎。三本严格XML错误全0；openlogic的m/n与j/k<n文本、算法容器和HYP保留，Chemistry图注引号正确，NCE Lesson 35仍在且real_loss=0。三份完整nav-compact及目标EPUB／MD／TeX均由主Agent阅读，QC exit依次1／1／0，不能写成整书通过。原始plain 6194／12182／524、Stage1 2064／4060／174、最终交付4127／8119／347文件逐项一致。
- **独立边界**：openlogic:638的4.4标题在原p64与Stage1存在、plain Popo为title，但最终Popo缺失，是独立的渲染前漏块；32.5／32.9实际存在。Chemistry的8条只是来源标签差异。Open Logic的MD／TeX `length m<n` 错拼在plain与最终都存在，属于既有导出器边界，不是本修复引入或第二本同根证据。`xml-escape-validation/real-books/{targeted-real-book-audit,openlogic/stage2-title-loss,openlogic/md-tex-existing-boundary}.json` 保存证据。
- **验收与用量**：两本plain→默认BCA→独立readonly fresh→主机／写入审计→三格式实读已完成，fresh均零成功书籍写入且早于本修复。openlogic默认恢复书名页、部分目次、1.2及46条注绑定，chemistry恢复印刷目录；整书均不接受。default＋fresh全消息34,793,542 tokens（非余额或账单），任务耗时合计3314.315秒。最终60项断言 `next-pair-r18-fifth-pair-final-assertions.json` 全过，汇总 `next-pair-r18-fifth-pair-final-summary.json`，根因 `xml-escape-validation/shared-root-review.json`。仅通用XML输出能力完成本轮实物验证，不是整书或缺陷类收敛；linear仍无完整baseline，exam／TeX编译未执行，未commit/push。


### 2026-11-28 万历③4导出异常与显示／诊断同源窄修（病例428）

- **独立用户请求，不重开泛化目标**：用户要求修复MD／TeX不明失败。原页证明③4是㉞；`bca/footnote_tools.py::_marker_key` 对混合圈码直接int，阻断 `stage3_export.build_units` 及多个脚注工具。旧渲染另把链接截成③＋裸4。此次仅处理有原页证据的③4，不推广为任意“圈码＋数字”规则，不改Stage1、baseline或Agent内核。
- **最小实现**：`_marker_key`／`_display_marker`仅将③4识别为 `("circled",34)`／㉞，其他混合圈码安全返回None；`stage3_epub.py::_normalize_split_circled_markers` 在上标转换、注号提取及注号剥离前仅替换该形态，`_FN_MARK`只增加㉞。`_stage3_fn_marker`与渲染同步，但普通 `3.` 等不做额外规范化；③④、①I247.5及其他数字保持原语义。真实ref_text无binding时不新造链接。
- **RED→GREEN与全链**：先保存 `display-red.log` 的错误③链接和 `legacy-report-red.log` 的③!=㉞；辅助诊断初版误改 `3.` 为 `3` 被旧测试挡住后收窄，失败证据保留。最终 `../_regress/holdout-next/next-pair-r18/wanli-export-validation/tests-final/summary.log`：AGENTS 11项＋BCA footnote／footnote_bind／render_consistency共14文件全exit0；BCA footnote 129、Stage3 footnote 18、export 110均OK。
- **真实三格式与比较边界**：缓存管线exit0／23.9秒，产物 `wanli-export-validation/output/wanli (2)`，验收目录逐SHA组合同次工作元数据与三格式。23条nav及目标EPUB／MD／TeX亲读，③4残留0、㉞及Hucker注文正确，严格XML=0、链接有效；42 baseline、36 Stage1和PDF逐SHA保持。比较器 `real_loss_total=8` 原样保留：7段仅③4→㉞且校正后逐字找到，1条生成标签差异；不改比较器或声称real_loss=0。证据 `wanli-export-validation/{final-product-audit,comparison-triage}.json`。
- **实际dev实例与剩余**：清理本轮旧进程树后，唯一GUI 18724使用仓库 `.venv/Scripts/python.exe pipeline.py`，强制开发模式，最终 `wanli (5)` exit0／21.6秒，三格式与XML复验通过，见 `dev-clean-acceptance.json`、`dev-final-product-audit.json`。QC exit0但三格式一致性仍false，26个header缺口、书眉污染、章级／附录错位及其他来源问题仍在，整书不接受。fresh未重跑，R18完整链计数不追改，整书／缺陷类不收敛，Goal仍因合格书目耗尽blocked；exam／TeX编译未执行，未commit/push。


### 2026-11-29 R19首批：宋诗＋Book of Proof 完整验收（零新增生产规则）

- **真实输入与默认改善**：两本均从原始暂存PDF、固定普通草稿开始，未预修或注入旧答案。宋诗默认恢复印刷目录和EPUB出版登记行，nav 34→35；BookProof恢复印刷目录、真实标题、Part先导、11. Relations及p128原句，Solutions误切、空章与Part先导改善。两本三格式、全nav、失败页和原图均已实读，原PDF／baseline／Stage1不变。
- **独立fresh与写入审计**：宋诗fresh `47251ce2…`／readout `15a9cbb4…` completed、零成功写入；32 work／frozen／default一致，29 baseline、9原缓存、36 archive、16源预览＋22新预览，代码无差异、宿主为空。BookProof fresh `e18ea741…`／readout `a9921c25…` completed、零成功写入；2083 work／frozen／default一致，2078 baseline、692原缓存、5545 archive、14源预览＋2新预览，代码无差异、宿主为空。两本代码与原始输入均未改变，无新增生产规则。
- **比较与实物边界**：BookProof比较器 `real_loss_total=11` 原样保留，GCD正文和13.2习题均找到对应文字，错误※占位／段界变化不能冒充真实丢文。宋诗仍有p41读序和p199真实漏文、首章吞并和大量诗题未送达；BookProof有 `\dot{s}`、骰面退化、EPUB单条表脚注和I／IV缺失、tree未同步，整书均不接受。`\dot{s}`只在BookProof命中，骰面行内图与宋诗缺正文列不是同一根因，不能写共享窄修。
- **结论与用量**：共同恢复印刷目录只是既有structure_set能力，首批没有共享新最小根因，明确零新增生产规则并换书。plain墙钟783.407秒，default＋fresh墙钟2392.03秒，合计3175.437秒；全消息68,973,871 tokens（非余额或账单）。证据 `../_regress/holdout-next/next-pair-r19/shared-root-review.json`、两份fresh `targeted-product-read.json`、`bookofproof-default-r19/comparison-triage.json` 与host／usage审计。第二批feiniao＋haskell已启动，exam／TeX编译未执行，未commit/push。



### 2026-11-29 R19第二批：飞鸟集＋Haskell完整链与省略号共享窄修（非类收敛）

- **默认与fresh实读**：feiniao默认首次因工具参数缺两个闭合大括号失败，审计后原会话恢复，nav7→10、格式缺块1／2／5→0／0／1；fresh零成功写入，另证p194错拼、p181漏行、两条表格脚注未绑及EPUB旧pre。Haskell默认恢复印刷目录与真实Bibliography，nav142→143；fresh零成功写入，另证42个正文标题缺失、运行页眉替代、代码围栏及章界问题。两本baseline／Stage1／PDF／代码指纹和宿主均核验，整书均不接受。
- **共享根因与最小修补**：Book of Proof与Haskell真实产物共同证明 `stage3_epub.py::_SINGLE_ARG_CMD_RE`把完整 `\dots`／`\ddots`误当成 `\dot`／`\ddot`加字母s。Haskell p66原页、Stage1及Popo均为 `\dots`，不是OCR错误。只排除这两条完整命令，正常 `\dotx→\dot{x}`和已有 `\dot{s}`不动作，不改Agent内核或结构树。
- **RED→GREEN与测试边界**：新增正反例先见两项RED，修后footnote 19、export 110、export_fixes 15全绿；AGENTS 11项共477项全exit0。逐文件全量77个文件75个通过，`test_exam_readability_prop.py`和`test_style_channel.py`的无关失败保留，不能称全仓全绿。当前67个启动代码文件仅stage3_epub有预期差异。
- **真书与完整对比**：四本缓存管线exit0，Stage1逐文件不变，最终交付与验证副本逐SHA一致；英文数学书的real_loss和结构波动保留，中文两本real_loss=0。直接重渲原baseline后，Haskell 118处 `\dot{s}`恢复 `\dots`，BookProof 185处恢复 `\dots`且4处 `\ddot{s}`恢复 `\ddots`，EPUB同步。两本MD／TeX除预期替换逐字相同，46个XHTML非数学DOM全同，目标公式可见`…`。real_loss=81／95保留，完整替换与DOM核验代替不可靠的截断样例过滤。
- **结论与用量**：只完成共享导出窄能力，不宣称整书或缺陷类收敛；其他正文、脚注、来源与结构问题不凑根因，停止本批并换书。第二批完整链墙钟2523.975秒，default＋fresh SDK全消息65,104,605 tokens（非余额／账单）。证据 `../_regress/holdout-next/next-pair-r19-second-shared-root-review.json`、`next-pair-r19-second-usage.json`、`dots-validation/`、两份fresh `targeted-product-read.json`；exam／TeX编译未执行，未commit/push。


### 2026-11-29 R19第三批：完整验收与EPUB陈旧原始块共享窄修（非类收敛）

- **默认与fresh实读**：fuchan默认仅恢复印刷目录，nav369→370；fresh零成功写入，前六章、误标操作步骤、数学压平与来源缺口未闭合。art初始默认空回复不记收益，恢复默认归档19个伪文字块并恢复目次／title角色，实际337 nav；最终fresh=`244d3a9f…`／readout=`33b66b64…` completed、89工具、零成功写入，337 nav及目标三格式已读，ONE／TWO部题、正文幻觉、标题层级和脚注仍未闭合。两本原PDF／Stage1／baseline／archive保持，宿主为空，整书均不接受。
- **共享根因与最小修补**：art与feiniao的当前Popo／MD／TeX已删，EPUB raw前后页却回捞旧text／code。`stage3_epub.py::_suppress_superseded_raw_blocks`仅对唯一、同身份、同位置、convert口径原文一致的raw text/code消费删除回执；恢复、重复、缺账或歧义不动作。详见wiki/01病例431节。
- **RED→GREEN与测试边界**：真实text/code正例先2项RED，重复身份再1项RED，修后65项GREEN；AGENTS 11项477全exit0。全仓逐文件75／77，只有test_exam_readability_prop 1项与test_style_channel 2个旧副本失败，与上批相同，不称全仓全绿。67启动代码文件仅stage3_epub有预期差异。
- **真书与完整对比**：同数据重渲art只移除front_03（已空）、改变front_06与nav，feiniao仅back_00改变；两本MD／TeX逐字节不变，替代裁图与相邻原文保留。songshi／bookofproof／huozhe普通缓存管线全exit0，Stage1=9／692／4不变，实际新交付与final逐SHA一致；24／119／10 nav及目标三格式已读，链接有效、严格XML=0，real_loss=0／95／0保留。缺块398→399来自 `:4163` header角色与旧同文误配，不是新增实物丢失，不为了计数恢复header；`:4079/:4083`独立正文幻觉不归入本修。
- **结论与用量**：只完成共享raw-page删除回执能力，不宣称整书或类收敛；停止第三批并换书。plain墙钟1396.380秒，default＋fresh2714.006秒，合计4110.386秒；SDK全消息39,023,362 tokens（非余额／账单）。证据 `../_regress/holdout-next/next-pair-r19/next-pair-r19-third-shared-root-review.json`、`next-pair-r19-third-usage.json`、`stale-raw-validation/`、两份fresh `targeted-product-read.json`；exam／TeX编译未执行，未调用Unlimited，未commit/push。


### 2026-11-29 R19第四批启动：兽医检验＋牛津语法词典

第三批57项最终证据断言全过后换书，不继续同批细修。第四批duncan（523页／20书签）与oxfordgrammar（465页／37书签）均为用户授权、完整无密码且暂存SHA与原件一致的PDF；当前可核历史未见自身转换或相关规则调试。主Agent各读20个唯一原页＋4个高清正文页：前者为多级编号、病例数据表、双栏索引与空白前页，后者为连续词条、斜体示例、交叉引用与双栏References。资格与证据见 `../_regress/holdout-next/next-pair-r19/next-pair-r19-fourth-intake.json`、`candidate-r19-fourth/`。修后67代码指纹见 `next-pair-r19-fourth-startup.json`。两条固定MinerU普通管线已启动，输出 `next-pair-r19/plain/`；不预修baseline、不注入答案、不调用Unlimited。尚无本批收益或共享新根因，Goal继续active，未commit/push。


### 2026-11-29 R19第四批固定草稿与双默认启动

duncan普通管线exit0／614.9秒，Stage1=9124、Popo=8197、206 nav，QC exit1，格式缺块59／70／141。前3章未正常进入章级nav，印刷目录keep=false，CHAPTER 7起界有误；原索引至p523，back_matter却止于p509，实际产物缺M–Z索引。Table 1.3与CASE 2数值保留，但TeX单元内条目压平。11个无识别块页均已原图核销为真空白。oxfordgrammar普通管线exit0／504.2秒，Stage1=8876、Popo=8232、10 nav，QC exit0但格式缺块73／73／91；Contents keep=false，p5原图空白，不能按QC绿灯接受。两本原PDF、Stage1与baseline均已封存，全部nav与目标三格式已读。默认BCA均从最初plain启动，不预修、不注入答案、不调用Unlimited；尚无默认收益或共享新根因，未commit/push。


### 2026-11-29 R19第四批oxford默认与fresh启动

oxfordgrammar默认attempt=`4770062d…`／readout=`082469eb…` completed，492.843秒、100工具。实际恢复Contents进三格式，nav10→11，比较real_loss=0；格式缺块73／73／91仅降至72／72／90，整书不接受。120 work／frozen、119 baseline、39原缓存、238 archive与PDF不变，13预览，代码无差异、宿主为空。16 dry／14 apply仅5严格先前同参数配对，invalid=[]。独立readonly fresh已从冻结副本启动，baseline仍为最初plain；duncan默认继续运行，尚无本批共享新根因，未commit/push。


### 2026-11-29 R19第四批oxford完整链与duncan默认收益

oxfordgrammar fresh=`ade95b6d…`／readout=`a0c4613f…` completed、83工具、零成功写入。120 work／frozen、119 baseline、39原缓存、238 archive与PDF不变，13源预览＋26新预览，代码无差异、宿主为空。72个缺失块全部source_label=header，p121真实正文未送达；Contents重复、References插入Biber条目、字面转义和p10侧标签未闭合。Contents恢复保留，整书不接受；default＋fresh全消息26,500,961 tokens（非余额／账单）。duncan默认恢复前3章、CHAPTER 7起界、目录及M–Z索引，nav206→211、QC1→0、格式59／70／141→1／12／89。6条比较差异均找到对应文字，保留比较器计数；TeX表格压平未闭合，整书不接受。两本共同恢复目录只是既有能力，**本批零新增生产规则，不全局恢复header或清除转义**；duncan fresh已启动，未commit/push。


### 2026-11-29 R19第四批完整链：默认单书改善、fresh反证、零新增生产规则

duncan默认恢复前3章、CHAPTER 7起界、目录与M–Z索引，nav206→211、QC1→0、格式59／70／141→1／12／89；fresh零成功写入，另证21个page_footnote角色候选、标题角色丢失与TeX压平。781 work／frozen、779 baseline、259原缓存、3109 archive与PDF不变，13源预览＋21新预览，代码无差异、宿主为空。6条比较差异均找到对应文字，content_preserved=false保留。oxford默认仅恢复Contents，nav10→11、real_loss=0；fresh零成功写入，72个缺失块全部header且p121正文缺失，另有Contents重复、References错位、转义及侧标签。120 work／frozen、119 baseline、39原缓存、238 archive与PDF不变，13源预览＋26新预览，代码无差异、宿主为空。两本整书均不接受。

共同恢复目录只是既有structure_set能力；header过滤、注文角色、标题级别和转义不构成共享新最小根因，**本批零新增生产规则**，不全局恢复header或清除转义。plain墙钟1122.534秒，default＋fresh1965.735秒，合计3088.269秒；全消息76,319,718 tokens（非余额／账单）。证据 `../_regress/holdout-next/next-pair-r19/next-pair-r19-fourth-shared-root-review.json`、`next-pair-r19-fourth-usage.json`、两份fresh `targeted-product-read.json`、HANDOFF400与FIXLOG432。停止本批并换dawn与netter，exam／TeX编译未执行，未commit/push。


### 2026-11-29 R19第五批启动：社科长文＋中文解剖图谱

第四批29项最终证据断言全过后换书。第五批dawn（712页／0书签）与netter（672页／89书签）均为用户授权、完整无密码且暂存SHA与原件一致的PDF；当前可核历史未见自身转换或相关规则调试。主Agent各读20个唯一原页＋4个高清页：前者为连续叙述、居中章题、尾注与参考文献，后者为双语出版信息、整页彩图、中英文图内标签和双栏索引。资格与证据见 `../_regress/holdout-next/next-pair-r19/next-pair-r19-fifth-intake.json`、`candidate-r19-fifth/`。修后67代码指纹见 `next-pair-r19-fifth-startup.json`。两条固定MinerU普通管线已启动，输出 `next-pair-r19/plain/`；不预修baseline、不注入答案、不调用Unlimited。尚无本批收益或共享新根因，Goal继续active，未commit/push。


### 2026-11-30 R19第五批完整链：默认改善、fresh反证与零新增生产规则

- **恢复与固定草稿**：dawn与netter的外层一小时超时后，只读恢复原提交MinerU批次，优先复用完整原分段而非重复小段。两本plain均exit0；最终Stage1内容块、Markdown与逐图SHA同封存ZIP完全一致，原PDF／baseline未变。原始缓存恢复脚本仅在 `_regress/`，没有生产规则修改或Unlimited调用。
- **默认实物**：dawn默认=`467fc3f977f84591b29914590aae2c72`／readout=`adcce41c46c64519ad8c729572d461bc` completed，nav92→95，Conclusion独立、目录恢复、空白自评清除；首次progress权限失败只有56次读取，原会话恢复。netter默认=`aba4bdfa5b154118a3e4aae687494e98`／readout=`a6a1c25897964ce681583d3adc04379d` completed，nav71→72，七章独立、索引从A段起、封底归位，两段伪文字清除。两本均已直接读nav、EPUB／MD／TeX、失败页与无块页，QC绿或导航改善不等于整书接受。
- **独立fresh与主机审计**：dawn fresh=`f48185f7f2f046ccac7cc386285f2692`／readout=`0d356f865187419fa7eb7620ad16a418` completed，1个dry被readonly拒绝、零成功写入，84 work／frozen／default一致、68 baseline、481 archive、41源预览＋33新预览。netter fresh=`29791ee2170f461d9a97a933d7feaed5`／readout=`f0a39e1acce04a49b9028481941bbb6a` completed、零成功写入，2107 work／frozen／default一致、2106 baseline、5587 archive、24源预览＋17新预览。两本原PDF、Stage1、archive、生产代码指纹不变，宿主匹配进程为空；未严格配对写入调用保留，未伪写全配对。
- **直接反证**：dawn的p269原始MinerU `image_footnote` 已是无关中文“募集资金”，plain和默认均保留，不能错怪默认新增；仍有7个章号、致谢幻影章、分节level、作者简介缺句与图注角色问题。netter的p209源块先把四个小节放在章题前，默认只改level未改顺序，前置小节错章；p374另一版本英文自评仍在，固定三短语检测未覆盖该变体。dawn中文伪注文与netter英文检测边界、章题缺失与源块错序都不是共享新最小根因；共同恢复目录只属既有structure_set能力，**零新增生产规则**。
- **用量与边界**：plain恢复任务秒数12297.092（并行且含等待），default＋fresh墙钟3047.760秒，全消息151,115,393 tokens（含失败，非余额／账单）；普通Stage2完整token未知。证据 `../_regress/holdout-next/next-pair-r19/next-pair-r19-fifth-{shared-root-review,usage}.json` 与四份default／fresh `targeted-product-read.json`、`host-audit.json`。无生产规则改动，未以文档变更伪称重跑强制测试；exam／TeX编译未执行。整书和缺陷类不收敛，停止本批细修，仅剩vangogh作单书验收；不能独立凑对或证明共享根因，未commit/push；对应FIXLOG病例433。`../_regress/holdout-next/next-pair-r19/next-pair-r19-fifth-final-assertions.json` 的89项最终证据断言全过，仅证明验收链与边界，不证明整书或类收敛。


### 2026-11-30 R19最后余书vangogh：完整链、直接反证与零新增生产规则

- **固定输入与默认实物**：vangogh普通管线exit0／619.574秒，Stage1=10704、Popo=9061、26nav；原四段MinerU ZIP与最终内容块／Markdown／86图SHA完全一致，原PDF、Stage1和269个baseline保留。默认attempt=`c43476b50a894a57ae8eebe40c9cb43f`／readout=`8889dc5f494d44b6abc2c5d981fb0f85` completed，恢复印刷目次、前置页范围、38号信件题头单一样例及五张完整影印，13个同ID块有原字／显示修正，明确contd处置留回执。288 work／frozen一致，737 archive／37 backups／30源预览，整书不接受。
- **独立fresh与中断恢复**：首次attempt=`0d896abc00024f80a50b24f4aa6a9e21`因外层后台60.426秒超时中断，只有部分事件，未冒充完成。原会话恢复attempt=`1b52a8415869499cbd74a21518990f33`／readout=`3593ee2e4b8e4c05a2da26ce3a060789` completed，337.955秒、零成功写入。288 work／frozen／default一致，269 baseline、737 archive、30源预览＋20新预览逐项核验；原PDF、67代码指纹无差异，宿主匹配进程为空。baseline确为最初plain而非默认变更前副本。
- **主Agent实读与反证**：所列71个信件题头中38号已恢复，仍缺70个；26个候选缺OCR前导号码，p64／303还证明编号可拆为page_number／header独立块，不能全局恢复header或批量猜补。p249手稿乱码进入三格式、局部素描保留但整页手稿和就近274A图注未闭合；`pseudo_text=0`是漏报。p3独立卷首图版未送达；p2仅重复半书名，可与正式书名页合并记账。front_06双标题、front_05双Contents、MD目次末条与空白说明并行、书信称呼／落款粘连及tree陈旧仍开放。p451／452已原图证为两封信边界，不是contd。p761无块页为真空白，p7故意留白文字保留。
- **检查口径与QC**：格式原值EPUB 71／MD 269／TeX 74、consistent=false。EPUB 71准确为70个所列信件题头＋p249手写header，不把38号恢复样例重复算缺；MD有197个竖线比对假阳性，TeX两个颜料表格实际完整输出。QC missing_real=16已逐项核为五张替换影印的旧局部图／手写乱码，不改计数；compare real_loss=19、content_preserved=false保留，未全数核销为真实零损失。主Agent直接读26nav、EPUB／MD／TeX及五张影印与原页，未用绿灯代替实读。
- **根因、用量与资源边界**：p249与dawn中文伪注文、netter英文自评检测边界不共享最小机制；信件题头与netter正文header题名也未证明同一最小修复，**零新增生产规则**，不全局恢复header、不改Agent内核、不开展A/B、不调用Unlimited。default＋fresh墙钟1195.810秒（含首次中断），全消息60,310,953 tokens（非余额／账单）；plain＋default＋fresh任务秒数1815.384，不含主Agent实读／文档／readout完整耗时。证据 `../_regress/holdout-next/next-pair-r19/next-pair-r19-last-single-{shared-root-review,usage}.json`、`plain-inspection/vangogh-{default,fresh}-r19/`、FIXLOG病例434。未以无生产规则改动伪称重跑强制测试；exam／TeX编译未执行。当前合格书目耗尽，下一轮需要10本完整、无密码、已授权且未参与调试的PDF，优先两种不同版式；不拿旧书改名凑对、不标complete，未commit/push。

- **最终机器断言**：`../_regress/holdout-next/next-pair-r19/next-pair-r19-last-single-final-assertions.json` 102项全过，仅证明上述验收链与边界，不是整书或缺陷类通过。首次实跑101／102，直接原文证明38号在EPUB／MD／TeX均存在，失败来自证据脚本的TeX元组处理与单边竖线剥离；修正该脚本后复跑102／102，原失败、启动错误和根因保存在 `plain-inspection/vangogh-fresh-r19/final-assertions-triage.json`，未删反例或改生产代码。


**资源收口**：连续三次书目复核均确认R19十一本已使用、没有新增合格留出、没有遗留后台任务。最后单书102项证据断言全过，但这不证明类收敛。证据 `../_regress/holdout-next/next-pair-r19/next-pair-r19-last-single-resource-review.json`、`next-pair-r19-last-single-resource-recheck-2.json`、`next-pair-r19-last-single-resource-recheck-3.json`。**Goal blocked：等待下一轮10本完整、无密码、已授权且未参与调试的PDF**，不以旧书改名、不完整缓存、单书改善或检查器数字冒充新证据，不标complete，未commit/push。


### 2026-11-30 R20十本新留出与首批普通管线启动

用户提供十本完整PDF并明确恢复既定泛化Goal。十本均无密码、暂存与原件SHA一致、首尾页可渲染，文字版PDF不强制原扫描件；论语按真实繁体横排版验收。当前可核项目历史未见本输入自身转换或相关规则调试，书名在其他书参考文献／推荐语中出现不算本输入调试。67代码指纹与R19末一致，证据 `../_regress/holdout-next/next-pair-r20/{intake-files,code-baseline}.json`。

首批为howprove（472页／58真书签／文字版数学证明）与visualdisplay（191页／扫描图表书）。主Agent分别读24／28个唯一原页＋各4高清页：前者覆盖印刷目录、章节、公式、证明、习题解答与索引；后者覆盖四联散点、两张Minard图、十二联污染曲面、地图组、连续重绘柱图与数据表。`img001.jpg`等191个书签不是191章，不把子图全局合并或拆散。直接证据 `next-pair-r20/first-pair-source-read.json` 与 `candidate-r20/`。

普通任务howprove=`bash-r0s3olp0`、visualdisplay=`bash-ka48zoi7` 已启动，固定MinerU、headless、EPUB／MD／TeX、orig，输出 `next-pair-r20/plain/`，日志 `next-pair-r20-{howprove,visualdisplay}.log`。未预修baseline、未注入答案、未开展A/B、未改Agent内核、未调用Unlimited；尚无默认／fresh收益或共享新根因，Goal active，未commit/push。


### 2026-11-30 R20首批固定草稿实读与默认启动

howprove普通管线exit0／285.413秒，Stage1=6769、Popo=5864、69 nav；visualdisplay exit0／122.185秒，Stage1=1806、Popo=1548、57 nav。原PDF、Stage1、baseline均已封存，主Agent已读原页、全部nav、EPUB／MD／TeX及失败／无块页。howprove的2／4／8为真空白，附录实际非空且索引栏序正确；visualdisplay无Stage1空块页，p1为封面，p4只有献词，overlap告警不等于缺文。

howprove有印刷目录keep=false、附录层级未完整入nav和格式11／18／54缺块，但id387等候选在三格式实际存在，不能全当漏文。visualdisplay的p50章题在原页清晰可见，Stage1只有正文与page_number 2，属于源标题漏识别；p38两张Minard与p39十二联图完整，却有错误OCR转写／伪注文；p187–189三栏索引row-major错序。两本正确与错误索引不得共用修复，也不把数学检查边界与源章题漏识别混为同一根因，**零新增生产规则**。

默认任务howprove=`bash-d8yppdge`、visualdisplay=`bash-0jd7i83z` 已从最初plain启动，锁定 `next-pair-r11-runtime.json`，不预修或注入答案、不开展A/B、不改Agent内核、不调用Unlimited，67代码指纹无差异。直接证据 `plain-inspection/{howprove,visualdisplay}-r20/` 与 `next-pair-r20/first-pair-default-startup.json`。后续readout→三格式→最终冻结副本的readonly fresh与写入审计，尚无默认／fresh收益或共享新根因，Goal active，未commit/push。


### 2026-11-30 R20首批默认实物与独立fresh启动

howprove默认=`44b611ced62c4195a5d1d34bca0d461b`／readout=`633a167d538a4028a1467c421c817f0e` completed，nav69→70，恢复印刷目录、社标与3条脚注，附录标题层级改善，real_loss=0；2137 work／frozen一致，2132 baseline、2842 archive／29预览，8 dry／9 apply仅6严格配对。附录子项仍无独立nav，QC orphan=8／empty=1、格式11／18／54、质量门pending，整书不接受；EPUB在8.3前另有未引用aside残片，完整fn_5同时保留，MD／TeX Notes也有重复碎片，删除被守卫拒绝，未绕过。

visualdisplay默认=`17bafd855cff4910bd93d7c16c26ca7a`／readout=`5e9dff957f134d08972990daa9a12f33` completed，nav57→61，恢复第2章、印刷目录、Time-Series／Small Multiples与6条脚注；775 work／frozen一致，773 baseline、3600 archive／17预览，20 dry／24 apply仅10严格配对。QC0但格式1／1／21、real_loss=1保留，duck正文仍缺、三栏索引错序、Minard伪文字与p88整图缺口未闭合，tree未盲重建，整书不接受。

两fresh `bash-3yplm3po`、`bash-r1a1i6jz` 均从各自最终冻结副本启动，显式携带最初plain与archive／预览。howprove索引正确与visualdisplay三栏错序不构成共享修复，数学格式边界与源章题漏识别也不共用根因，**零新增生产规则**，不全局恢复header、不全局重排、不改Agent内核、不开展A/B、不调用Unlimited，未commit/push。


### 2026-11-30 R20首批完整验收、fresh反证与换书

两本均完成原PDF→固定普通草稿→默认BCA→独立readonly fresh→主机／写入审计→EPUB／MD／TeX实读，失败页与无块页按原页核销。默认与fresh的最终冻结副本逐文件一致；原PDF、最初plain、Stage1与archive保留，67个生产代码指纹不变，宿主匹配进程为空。`next-pair-r20/next-pair-r20-first-pair-final-assertions.json` **171项证据断言全过**，仅证明上述事实与零新增规则，不是整书或缺陷类通过。

howprove默认=`44b611ced62c4195a5d1d34bca0d461b`／readout=`633a167d538a4028a1467c421c817f0e`，fresh=`95482e8129884be082ce39cd2f1a213c`／readout=`635bd0bf5e014f318b931cff5c49c265` completed。默认恢复印刷目录、剑桥盾徽和3条脚注，nav69→70；fresh零成功写入，但EPUB `chapter_007.xhtml:238`在8.3前另有未引用aside短残片，完整`fn_5`仍在`:199`，MD `10068`与TeX `10355`的Notes也有重复碎片。`footnote_bindings.json`实际绑定4849→4859，4858只属未引用信息，删除仍被守卫拒绝。四个Exercises原页粗体居中但Popo仍text，p411的Section 1.2仍为table_caption，附录子项未独立入nav；2180→2177与4679→4678当前未误并，原PDF整页证明不可按声明续接。fresh的p388预览只含局部，后续以原PDF整页纠正取证，未伪称PDF页码错位。QC1、格式11／18／54、质量门pending_evidence，整书不接受。

visualdisplay默认=`17bafd855cff4910bd93d7c16c26ca7a`／readout=`5e9dff957f134d08972990daa9a12f33`，fresh=`a8c2814f7631422eb4d20cf1c4103649`／readout=`e14cdf4c7d0f4c1a8ce206faf653f5ab` completed。默认恢复第2章、印刷目录、Time-Series／Small Multiples与6条脚注，nav57→61。fresh有1次structure_rebuild dry被readonly guard拒绝、apply=0，不是成功写入或零dry请求。实际fresh EPUB解包证明第3章正文在第2章，第6章图在第5章，Epilogue劈裂，索引首页错章；p138／121／167复杂图变近空表，p2出版印刷信息与p114 duck正文仍缺，三栏索引row-major、伪文字与p88图版缺口未闭合。QC0、格式1／1／21、real_loss=1均不用于放行。

本批plain外层407.598秒，default＋fresh2286.362秒，任务秒数合计2693.960（并行求和，不含主Agent实读／文档／readout）；515次工具、81张内联图、全消息79,860,176 SDK tokens，不是余额或账单。直接证据 `../_regress/holdout-next/plain-inspection/{howprove,visualdisplay}-{default,fresh}-r20/`、`next-pair-r20-first-pair-{shared-root-review,usage}.json`。Exercises文本角色、table_caption与Data-Ink不共享最小修复；正确索引与错误三栏索引不共享修复；数学格式与源章题／复杂图版也不共享根因。**零新增生产规则，停止本批细修并换etymology＋lunyu。** 未开展A/B、未改Agent内核、未调用Unlimited；无生产代码改动，未伪称跑过AGENTS完整强制链，exam／TeX编译未执行，Goal保持active。


### 2026-11-30 R20第二对原页与固定普通草稿启动

首批171项证据断言已完成，整书仍不接受、零新增生产规则。第二对换为etymology（580页扫描＋OCR文字层，0书签）与lunyu（358页全扫描繁体横排，64个真实命名书签），主Agent分别直接读22／21个唯一原页。词典覆盖双栏连续词条、交叉引用、缩写表、特殊符号、p570正文结尾与后页广告；p8／579为真空白。论语覆盖試論孔子、導言、例言、目次、二十篇的原文／譯文／注釋和p254起按笔画排列的词典，书签为真实篇名而非图片文件名，不冒充竖排。

普通任务etymology=`bash-lntvtq0n`、lunyu=`bash-duz2f3vk` 均从暂存原PDF启动，固定MinerU、headless、EPUB／MD／TeX、orig，输出`next-pair-r20/plain/`。证据`next-pair-r20/{next-pair-r20-second-source-read,next-pair-r20-second-startup}.json`与`candidate-r20-second/`。不预修baseline、不注入答案、不开展A/B、不改Agent内核、不调用Unlimited，67代码指纹无差异。尚无第二对草稿收益或共享根因，Goal active。


### 2026-11-30 R20第二对固定草稿实读与双默认启动

etymology普通管线exit0／650.678秒，Stage1=19830、Popo=19171、6 nav；原PDF、8个Stage1文件与26个baseline文件已封存。p8为真空白，p579原始OCR“-”未入三格式。词条A–zymurgy及后页广告保留，但p12–16缩写表keep=false且未送达，字母分组未入nav，p580网址／价格／条码数字缺失。A的Popo id67已type=title但level=-1，未承载到nav，不误记为text。

lunyu普通管线exit0／190.166秒，Stage1=5290、Popo=4565、31 nav，23个baseline与7个Stage1文件已封存。二十篇、原文／譯文／注釋及后附词典尾部均保留，QC0但词典例言挂第二十篇，笔画nav只有六藍／八費／九盏，TeX小圈码设整行宽。p25／35／164／248无Popo块但对应正文均在三格式找到，属于跨页合并，不能伪报缺文。

两本默认任务etymology=`bash-tp8krwh6`、lunyu=`bash-gmhlu5ed` 均从最初plain启动，锁定`next-pair-r11-runtime.json`，不预修或注入答案、不开展A/B、不改Agent内核、不调用Unlimited，67代码指纹无差异。字母／笔画已有title却未入nav是否共享根因，须等真实默认与fresh证据，当前零新增生产规则。直接证据`plain-inspection/{etymology,lunyu}-r20/`与`next-pair-r20-second-default-startup.json`。Goal active。


### 2026-11-30 R20第二对lunyu默认实物与fresh启动

lunyu默认attempt=`b8fb9c9d4d0d44f1b3aafab0666e095d`／readout=`1e2a138e46a34c31b199a5fd0da2f296` completed，541.286秒、88工具／23图、6,062,174 SDK tokens（非余额／账单）。nav31→32恢复印刷目次，公冶長／堯曰及16个源字／注号编辑的dry／apply写入值一致，仅部分证据文字缩短；p68曾按形近作⊖，fresh高清反证㊀㊁㊂序列，撤销该项正确恢复判断。24 work／frozen一致，23原plain、7 Stage1、14 archive／27预览与67代码指纹不变，宿主为空；6 dry／3 apply仅2严格配对，1未配对已留账，invalid=[]。

QC0但格式7／16／27、real_loss=14／content_preserved=false、质量门pending_evidence，词典例言仍挂第二十篇，笔画nav未补齐，TeX小图放大与p358馆藏附属标记未闭合，整书不接受。独立readonly fresh `bash-chvqz9s1` 已从最终冻结副本prepare，显式携带最初plain、14 archive与27源预览，证据`plain-inspection/lunyu-default-r20/`与`next-pair-r20-second-fresh-startup.json`。etymology默认=`4dcd1cca20ca44ce8aa690916e8662a0` 仍运行，尚无共享新根因或生产规则修改。


### 2026-12-01 R20第二对lunyu fresh最终反证

fresh=`8225a25117314785b9658f411bdb89af`／readout=`9aab2dffad0b4955b178dc9415e436f2` completed，406.254秒、83工具／18图、8,282,685 SDK tokens（非余额／账单），零成功写入。24 work／frozen／default一致，23原plain、7 Stage1、14 archive与27源预览不变，24新预览，67代码指纹无差异、宿主为空。

高清原页证实圈码中文数字㊀㊁㊂等被OCR折叠，不能把形近符号直接当数学⊖；撤销先前对该项正确恢复的判断。词典分节实算为16个title level=-1、3个title level2、4个text level=-1，fresh文本的19未采纳。词典例言仍挂第二十篇，tree旧章名未同步，MD／TeX缺橙底丛书名，p358馆藏号未回捞；跨页正文保留但bbox归属开放。QC0、32 nav／0断链与real_loss=14的归因均不用于放行，格式7／16／27、质量门pending_evidence保留，整书不接受。

直接证据`plain-inspection/lunyu-fresh-r20/{targeted-product-read,structure-section-audit}.json`及host／usage审计。无生产规则修改，未开展A/B、未改Agent内核、未调用Unlimited。etymology默认工具超时另案排查，不以此冒充共享根因或停止整项目标。


### 2026-12-01 R20第二对etymology超时停止与恢复

原默认=`4dcd1cca20ca44ce8aa690916e8662a0` 的check_format_consistency及后续popo_list／epub_inspect／structure_get共6次均整300秒超时。直接BcaContext.popo_list读取id67约0.0528645秒，不能归因于词典数据不可读或OCR供应商故障；大队列全文搜索与宿主通道仍需区分，未据此改代码。

按既有`bca_runtime stop`保留中间态并撤回写许可，root exit0、adapter进程清理为空，原plain与run baseline一致、work相对plain零内容差异，无重复apply风险。随后以同一session恢复，任务=`bash-pna5btuu`、新attempt=`89dcd50e14c048a8bce0573a5e719d8b`，不重跑plain、不开展A/B、不换引擎、不改Agent内核。证据`next-pair-r20/{etymology-default-timeout-investigation,etymology-default-recovery}.json`。最终默认结果仍未知，未伪称完成或新增生产规则。


### 2026-12-01 R20第二对格式归一化性能诊断（只读）

etymology恢复后的MD／TeX检查超时不再只按通道故障理解。实测：EPUB完整格式检查8.087秒；同一Guard／BcaAdapter调用8.088秒、序列化0.00025秒；独立stdio含启动9.121秒。MD／TeX完整检查各自超过150秒，但清洗仅0.0836／0.1954秒，不能归因于文件读取。

堆栈明确落在`bca/format_tools.py:719`：注号块常规needle未命中后，`normalize(_strip_plain_note_markers(raw_body, markers))`按块重新处理整本正文。前10次回退耗时9.626秒，每次约0.96秒、正文约310万字符；计数专用probe（置空回退文本，缺块结果不作验收）实测MD共1109次，标记数1／2／3分别906／187／16。lunyu同路径仅2次回退，**无双书共享性能根因，不新增缓存、索引、超时绕过或生产规则**。后续若另一本真实大书命中同类回退，才可考虑保持输出不变的局部缓存并走完整RED→GREEN及AGENTS链。证据`next-pair-r20/{format-performance-investigation,format-stack-md,format-stack-tex,fallback-count-probe,fallback-total-probe,fallback-total-lunyu-probe}.json`。默认会话保留继续运行，不反复重启。


### 2026-12-01 R20第二对etymology默认实物与readout

恢复后默认attempt=`89dcd50e14c048a8bce0573a5e719d8b` completed。主Agent已直接读取nav、EPUB／MD／TeX及真实资产：nav6→9，front_04恢复缩写表，包含p12原文、p13表格和p14–16真实裁图；appendix571–579与back_cover580独立，封底ISBN、9 780192 830982、www.oup.com和£9.99 RRP $16.95 USA定价图均实际存在。15个分数和p161源字修正已读回，原plain与67代码指纹未改。

A–Z分组仍未入nav，部分转义、注号、contd与格式检查未闭合，不能称整书通过。readout=`bash-t5b0xl1s` 正在直接计算完整检查，待冻结、主机／写入审计及独立readonly fresh。性能诊断`bca/format_tools.py:719`的重复归一化已保留，lunyu仅2次回退，无双书共享性能根因，未改生产代码。下一对SICP／sonnets只完成原页输入核验，未启动转换。


### 2026-12-01 R20第三对原页核验与plain启动

SICP与sonnets原PDF、SHA、真实书签和代表原页已核。SICP为非官方Texinfo版，含Scheme代码、数学式、跨页脚注及深层书签；sonnets为中英分页十四行诗，含独立插图、索引及宣传附属页，不能按重复标题／内容去重。p340索引实际只列到123，但PDF书签确有154首，不能混淆索引范围与正文范围。证据`next-pair-r20-third-source-read.json`与`candidate-r20-third/`。

普通任务SICP=`bash-uvpw4pej`、sonnets=`bash-5zvt21e6` 已启动，固定MinerU、headless、EPUB／MD／TeX、orig，输出`next-pair-r20/plain/`。不预修baseline、不注入答案、不开展A/B、不改Agent内核、不调用Unlimited，67代码指纹无差异。当前etymology默认readout仍在运行，fresh未启动；第三对plain独立，不能把并行启动当成新一轮泛化证据。

### 2026-12-01 R20第二对readout／审计与第三对基线、默认启动

etymology默认readout=`5777e1bad60e4f848861cfa3287590c6` completed。39 work／frozen一致，26原plain、8 Stage1、85 archive／16源预览及67代码指纹不变，宿主为空。QC0与9 nav／0断链不放行：格式EPUB20／MD1167／TeX1626、real_loss=16、content_preserved=false、质量门pending_evidence，整书不接受。18 dry／19 apply仅11严格配对、8未配对，invalid=[]，写入账原样保留。首次fresh `bash-b4h73xrd` 因主Agent所设300秒任务上限中止，未产生fresh结果或残留进程；不是书籍失败或类根因。现以`bash-2qlw5o96`继续同一最终冻结副本的readonly运行，携带最初plain、85 archive与16源预览，证据`next-pair-r20/etymology-fresh-recovery.json`。

SICP固定plain为883页、140 nav、Stage1=6146／Popo=5077；p134原页三行已并入Exercise 1.46，EPUB／MD／TeX均实际存在，不按无块伪报缺文。QC空章5亦为误报，chapter_004有第五章引言。真实缺陷是TeX残留```lisp／```txt及```which粘连，EPUB也把围栏放进段落。sonnets固定plain为346页、206 nav、Stage1=3746／Popo=3706；91–99、101–105的中英文正文均在三格式，问题是英文诗题未独立分章、诗行粘连、索引错分章，chapter_139只有长标题而无正文。p3真空白，p6–12、p335／337／339有索引／链接内容，p345–346附属宣传部分送达但粘连，不能伪报全部丢失。

第三对默认任务SICP=`bash-y8z901ru`、sonnets=`bash-l3wc10dy` 已从最初plain启动，运行时锁定`next-pair-r11-runtime.json`，不预修或注入答案、不开展A/B、不改Agent内核、不调用Unlimited，67代码指纹无差异。直接证据`plain-inspection/{sicp,sonnets}-r20/baseline-targeted-read.json`与`next-pair-r20-third-default-startup.json`。代码导出与诗体结构不合并为共享根因，**零新增生产规则，尚无第三对默认／fresh收益，Goal active，未commit/push。**

### 2026-12-01 R20第三对双默认实物、审计与fresh启动

sonnets默认=`6857e844acb448d49918af4253eea365`／readout=`1a6ac685d34348f9a31aca8b4949dbdd` completed。222条nav已逐条读，154个英文诗题独立进入EPUB／MD／TeX，恢复此前15个缺失章题；注释／后目录／附录归位，三张后目录裁图真实有效。原PDF p343／345及p344／346证明两组宣传页本来重复，back_02两遍列表不是误复制。60 work／frozen一致，47原plain、15 Stage1、436 archive／17预览与67代码指纹不变，宿主为空；18 dry／37 apply仅13严格配对，invalid=[]。格式0／6／6、real_loss=1、质量门pending；英文诗行仍粘连，前目录仍排除，注号未链接，tree按222个title节点实算缺Sonnet 91／106，TeX目录仍粘连，整书不接受。

SICP默认=`08e3389584524936a2579cad513039b6`／readout=`683a5753775649a7ae6e3246f1634063` completed。147条nav已逐条读，恢复印刷Contents、©1996、章3／4先导和List of Exercises的Chapter 1，p134三格式仍保留，real_loss=0。665 work／frozen一致，656原plain、218 Stage1、2197 archive／26预览与67代码指纹不变，宿主为空；23 dry／21 apply仅16严格配对，invalid=[]。TeX与EPUB仍有原始Markdown围栏，chapter_002仍显示货币$100，脚注数据层与格式79／4141／1095未闭合，整书不接受。

两份fresh sonnets=`bash-0ca8jdfv`、SICP=`bash-ejt06y1p` 均已从最终冻结副本prepare并显式携带最初plain、archive与源预览；etymology fresh=`bash-2qlw5o96`继续运行。SICP完整readout37.785秒，未复现etymology的慢检查；代码围栏与诗体结构也不共享最小修复。**零新增生产规则，未开展A/B、未改Agent内核、未调用Unlimited，Goal active，未commit/push。** 直接证据`plain-inspection/{sicp,sonnets}-default-r20/`与`next-pair-r20-third-default-readouts.json`。

### 2026-12-01 R20第三对完整验收、fresh反证与换书

SICP与sonnets均完成完整验收链，default／fresh逐文件一致，原PDF、plain、Stage1、archive及67代码指纹不变；fresh均0 dry／0 apply、宿主为空，整书均不接受。sonnets fresh=`7485299b8cc14bc984da7109297a5710`／readout=`b17a7970a6fe4ee08f9992d365711271`。主Agent另写只读专项解析，逐项验证default与fresh的nav.xhtml／toc.ncx：两种目录均有154个英文诗题，无缺号、重号、错目标或坏锚点，各222链接全部实际解析，**fresh关于chapter_090起错位及后15首不可达的A1报告被完整反驳，不列缺陷**。原PDF另证p178八〇未入正文、p320的Sonnet 149上标／链接语义未保，英文诗行与中英文粘连、前目录排除、注号未绑及tree缺新节点仍开放。

SICP fresh=`2b2484d162384d7284dabf4e8ca3968f`／readout=`ae9ab3ab810a4e5c825052e4ed3eea11`。章3／4先导在正文但nav无数字，4.4.4.1–4.4.4.8未入nav；原目录p4／5／6有2／3／4及428，front_02缺这些字符且toc_entries把3.5写成429。EPUB88处※、MD／TeX各86处，plain与默认／fresh计数完全一致；原p121／309／521无该符号，故为普通管线既有渲染／脚注回退缺陷，不是默认新增。代码围栏、注号链接和格式79／4141／1095未闭合。

两本tree未同步是候选，但sonnets实际nav／NCX全量正确，不能据此盲重建；两本注号分别是跨页碎片page_footnote与text文末注，不共享最小修复；SICP的※／围栏与sonnets诗行／页题也不同根。**零新增生产规则，停止本批细修并换makingclass＋engdrawing。** 任务秒数3010.464（不含readout／主Agent），496工具／87图、105,469,111 SDK tokens（非余额／账单）。证据`next-pair-r20-third-{shared-root-review,usage}.json`及`plain-inspection/{sicp,sonnets}-{default,fresh}-r20/`。etymology fresh已保留两次超时事件、确认无残留进程并以`bash-twdquwtg`继续，不以单书工具故障停止Goal，未commit/push。

### 2026-12-01 R20第四对原页资格核验与plain启动

makingclass为850页扫描＋OCR文字层、0书签，原件／暂存SHA=`95222fde…c912`；engdrawing为1328页文字版、677书签，SHA=`315bfeae…8e15`。主Agent分别直接读10／12个代表原页：前者含印刷目录、章号／章题、正文脚注、双栏索引、书目说明与封底；后者含双栏目录、章首、步骤图、尺寸符号、剖面与轴测图、附录大表、双栏Glossary及三栏Index。两本版式不同且均保持R20资格，不能用engdrawing首两条Ch 15书签冒充正常顺序，也不能因makingclass无PDF书签省略结构。

普通任务makingclass=`bash-z0qlhuwc`、engdrawing=`bash-mjsi91xf` 已启动，固定MinerU、headless、EPUB／MD／TeX、orig，输出`next-pair-r20/plain/`，日志`next-pair-r20-{makingclass,engdrawing}.log`。不预修baseline、不注入答案、不开展A/B、不改Agent内核、不调用Unlimited，67代码指纹无差异。证据`next-pair-r20-fourth-source-read.json`与`candidate-r20-fourth/`。etymology fresh=`bash-twdquwtg`继续运行；第四对尚无默认／fresh收益或共享新根因，Goal active，未commit/push。

### 2026-12-01 R20第四对固定草稿实读、默认启动与共享假注号RED

makingclass普通exit0／342.573秒，Stage1=7598、Popo=5369、35 nav。原p7-p8证明有16章，当前只有11个章级入口，Part Three未独立归组；但多个缺失章题仍在三格式，不能伪报整章丢失。QC0却误称“本书无印刷目录页”，实际toc_entries=0来自丢弃疑似伪造页码。p2／6／16／186／188／448为真空白，p25／54／101为跨页合块。

engdrawing普通exit0／920.850秒，Stage1=20805、Popo=18884、1068 nav。chapter_000合并前部多个章节，chapter_001从Chapter 8 Test起；第1／2章等文字仍在三格式，附录与Glossary分组错误。QC exit1：missing_real=12、anchor39/64、35孤儿、20空章、front_overlap:p15，Stage2有全局定级JSON解析失败。7个无Popo页均只有版权页脚，代表工程图版已直接读取。两本原PDF、Stage1与baseline封存，全部nav／三格式／无块页已读。

默认任务makingclass=`bash-i415kcw2`、engdrawing=`bash-s627543o` 已从最初plain启动，锁定`next-pair-r11-runtime.json`，不预修、不开展A/B、不改Agent内核、不调用Unlimited，67代码指纹无差异。证据`plain-inspection/{makingclass,engdrawing}-r20/`与`next-pair-r20-fourth-default-startup.json`。

SICP与makingclass的真实产物另证明同一根因：两本Popo均不含※，原页续注也没有独立※，但`_render_page_footnote_html`在无marker时统一添加`※ `。SICP id440（p82）与makingclass id946（p191）均有原页反证。最小probe的未编号helper与整页路径均按预期RED，真实编号保持GREEN；证据`next-pair-r20/{unmarked-note-shared-root,unmarked-note-red}.json`。**尚未修改生产代码**，反例已纳入`tests/test_stage3_footnote.py`且helper／整页两项RED，待当前书籍任务结束后仅去掉伪造前缀、保留注文与真实编号，再跑AGENTS完整链和真实三格式；不批量绑定、不改原始OCR、不处理其他注文路径。etymology fresh=`bash-twdquwtg`继续，Goal active，未commit/push。

### 2026-12-01 R20第四对双默认实物、审计与fresh启动

makingclass默认=`142c0d505a4c4422b5a385b6d757fb9e`／readout=`b484e939b7094a4389981f9e77cef4ac` completed。39条nav已逐条读，恢复16个正文章及Part Three、CONTENTS、BIBLIOGRAPHICAL NOTE与ACKNOWLEDGEMENTS；章3／7／8／12／13均有正确章号先导，封底社标、ISBN、£20.00及条码裁图在三格式存在。61 work／frozen一致，53原plain、17 Stage1、107 archive／43预览与67代码指纹不变，宿主为空；19 dry／17 apply仅12严格配对，invalid=[]。8条real_loss的目标段均在实际产物找到，属于修正／段界移动，content_preserved=false保留，不伪报物理删失。格式5／9／57、质量门pending、脚注binding与TeX未核销项未闭合，整书不接受。

engdrawing默认=`5dfe37dee3c4420a92e9a04b75fbcb14`／readout=`6262b27c345e436f938386712d051563` completed。恢复目录p6–14、前言p15–27与致谢p28–31，p17前言续行已入EPUB；real_loss=0。10555 work／frozen一致，10553原plain、3517 Stage1、21102 archive／8预览与67代码指纹不变，宿主为空；6 dry／6 apply仅1严格配对，invalid=[]。原p346证明CHAPTER 10横幅真实存在但未恢复，EPUB／MD／TeX均可见`\-`，p303五项正文仍放footnotes aside，附录与Glossary分组未修。格式477／434／804、质量门fail，整书不接受。

两份fresh makingclass=`bash-3x86el5v`、engdrawing=`bash-kwvseili` 已从最终冻结副本启动，显式携带最初plain、archive与源预览；etymology fresh=`bash-twdquwtg`继续。直接证据`plain-inspection/{makingclass,engdrawing}-default-r20/`与`next-pair-r20-fourth-default-readouts.json`。假注号反例已纳入`tests/test_stage3_footnote.py`并两项RED，**生产代码仍未修改**，待所有当前任务结束后再窄修，未commit/push。


### 2026-12-01 R20第四对完整fresh、实际三格式与收益门

makingclass fresh=`92dfd4ddfe6446ef9e832c66e39f5c64`／readout=`d79ebeaa65184d5a92689c8d2cf371c3` completed，460.645秒；engdrawing fresh=`af55cb4ef5dd4f6db93b654d2ddb5ec5`／readout=`841237edb40843279fc97775820d01ab` completed，548.414秒。两本均0 dry／0 apply、default／fresh逐文件一致，原plain、Stage1、archive与当时67代码指纹不变，宿主匹配进程为空。最终状态见 `../_regress/holdout-next/next-pair-r20/next-pair-r20-fourth-default-readouts.json`，旧“fresh运行中”记录不再作为当前状态。

makingclass默认恢复16章、Part Three、CONTENTS、书目说明、致谢和封底裁图，nav35→39；fresh另证p4 `PRINTED IN GREAT BRITAIN`未送达、p436运行页眉升为h4、合成“索引／补充后页”标题及段块粘连。fresh所称p237续行与Leeds Times注文缺失已由实际三格式反驳，不列缺文。格式5／9／57、质量门pending，整书不接受。

engdrawing默认恢复目录、前言、致谢，nav1068→1070，real_loss=0；主Agent在fresh最终EPUB／MD／TeX中各读到5处OCR幻觉块（3001／4324／9033／11340／15780），并复读p303正文列表仍位于EPUB脚注区、MD／TeX对应Notes列表。章首横幅、`\-`、附录分组与格式477／434／804、质量门fail均未闭合，整书不接受。七个无Popo页已在基线由原页图逐张核销为仅版权页脚，fresh未重渲染这些页不形成新的主验收缺口。证据 `../_regress/holdout-next/plain-inspection/{makingclass,engdrawing}-fresh-r20/`。

除已单独举证的假注号显示根因外，本批其他缺陷不共享可安全窄修的新根因；不全局恢复header、不批量删除幻觉候选、不盲重建tree、不改Agent内核。两本完整链均有默认局部收益但整书不接受，停止继续同批细修并换书，不能把real_loss=0、链接有效或候选数当类收敛。

### 2026-12-01 无编号续注伪造※的窄修与真实三格式验证

SICP id440（p82）与makingclass id946（p191）的Popo及原页都没有独立`※`，普通plain／default／fresh却在未编号续注前出现该符号。实际代码链有两条：`stage3_epub.py::_render_page_footnote_html`与`_render_popo_body.<locals>.flush_footnotes`均在无marker时合成`※ `。两本work均无`footnote_bindings.json`，SICP目标不是binding orphan路径；不得把未执行的binding分支写成根因。

修补仅限这两个普通显示分支：无marker时空前缀，有真实marker时仍显示原编号。不改`_orphan_bound_notes_html`、binding回链、注文顺序、原始OCR或Agent内核。`tests/test_stage3_footnote.py::TestUnmarkedContinuation`先覆盖helper／整页两条路径，再补普通章末真实执行路径；第二次新增测试先见`※ (1842)`的RED，真实`1. W. Cooke Taylor`对照保持，修后21项脚注测试GREEN。RED／GREEN分别见 `../_regress/holdout-next/next-pair-r20/unmarked-body-note-test-{red,green}.log`。

全部代码变化后重新实际运行AGENTS十一文件，全部exit 0，汇总 `../_regress/holdout-next/next-pair-r20/validation-unmarked-note-r2/summary.json`。首次真实重渲因只改第一条路径而未通过，失败副本保留为 `validation-unmarked-note-real-r1-failed/`；第二次使用同一冻结输入和既有BCA Python环境重渲，dry-run无文件差异、apply成功、源冻结副本manifest不变，SICP与makingclass三格式`※`均为0，目标文字与真实脚注标记保留，见 `validation-unmarked-note-real/summary.json`。

主Agent实际读回EPUB／MD／TeX：SICP的`$n^{\mathrm{th}}$`不再带※，makingclass为`<p class="footnote">(1842)</p>`且相邻真实`1 W. Cooke Taylor`注文保留，Leeds Times注文的`fn_655`链接仍在。SICP 147条、makingclass 39条nav标签／href与源默认完全一致，structure／Popo SHA不变；QC已运行但SICP既有空章黄牌、makingclass目录识别误报等仍不用于整书放行。直接证据 `validation-unmarked-note-real/product-read.json`与两书QC日志。

这是**两本复发书上的通用窄能力＋真实重渲验证**，不是整书接受或类收敛。后续仍须在goodman与xusanguan两本未参与该规则调试的新书默认流程中证明不再需同类手工兜底且误伤可控；完成前不标complete。未开展A/B、未调用Unlimited、未commit/push。


### 2026-12-01 R20第二对etymology fresh的当前边界

当前attempt=`d28e66a7294140e084cbb3a0e2a52c49`的`result.json finish_reason=completed`只表示模型生成了部分巡检回答；宿主`state.json=failed`，`closed.json root_exit_code=1`、`sdk_process_cleanup_verified=false`，不能据此写成完整fresh。报告自身明确全文格式核对多次超时、未覆盖全部580页，26个字母分节未入nav、N／Y／Z字母头缺失、O写成0、缩写表重复、MD残留LaTeX及16条real_loss未逐条归因均继续开放。

正式readout任务`bash-xpdvjwbe`于900.406秒超时，日志0字节，未生成readout冻结；随后补做只读完整性审计，证明39 work／default、26原plain、8 Stage1、85 archive无差异，三次尝试均0成功写入、23新预览、宿主无残留，见`../_regress/holdout-next/plain-inspection/etymology-fresh-r20/host-audit-partial.json`。该审计只证明现场未变，不得拿部分answer或文件未变冒充readout／完整fresh完成。保留原默认readout=`5777e1bad60e4f848861cfa3287590c6`、当前attempt与`etymology-fresh-readout-timeout.json`，后续可在合法同session恢复或轻型替代检查路径中继续，但不反复重启同一慢检查，也不因此停止其他合格新书的泛化验证。当前第二对fresh／收益门仍未闭合，Goal active。


### 2026-12-01 R20第五对原页资格核验与plain启动

goodman（1664页、原生文字层、97书签）与xusanguan（279页全扫描、40真实章节书签）均保持用户授权且未参与病例439规则调试；原件与暂存SHA分别为`c2575eb6…4899`、`2877f7c3…57e2`，逐本一致。主Agent直接读20张代表原页：前者覆盖双栏Contents／章首、章末参考文献、故意留白说明、Appendix与三栏Index；后者覆盖CIP、序文、目录、三章章首、评论摘要及带竖排作者简介／条码的后封面。证据 `../_regress/holdout-next/next-pair-r20/next-pair-r20-fifth-source-read.json`与`candidate-r20-fifth/`。

普通任务goodman=`bash-o13esx15`、xusanguan=`bash-sznnf0m8` 已启动，固定MinerU、headless、EPUB／MD／TeX、orig，输出`next-pair-r20/plain/`。不预修baseline、不注入答案、不开展A/B、不改Agent内核、不调用Unlimited。新67文件基线仅`stage3_epub.py`相对旧基线有病例439预期差异，无其他变化，见`code-baseline-r20-fifth.json`与`next-pair-r20-fifth-startup.json`。尚无第五对实物收益或类收敛结论，Goal active。


### 2026-12-01 R20第五对xusanguan固定草稿实读与默认启动

xusanguan普通exit0／外层233.541秒，Stage1=3224、Popo=2586、12 nav，原PDF、Stage1与baseline已封存。29个章题在Stage1与Popo均存在：只有p16／108／138／260四个为title，其余25个为`type=text, source_label=header`并在渲染时过滤，不是OCR漏识别；第二章开头正文仍在三格式，不能把章题缺失写成整章丢失。p1封面由cover.jpg保留；p33／97虽无Popo块，两段原页正文均在EPUB／MD／TeX找到，属跨页合并。p279竖排作者简介有实际OCR错序／缺句，后页合成标签与QC三条orphan titles保留，整书不接受。三格式`※`均0，无假注号误伤。证据 `../_regress/holdout-next/plain-inspection/xusanguan-r20/`。

默认任务`bash-q7j2hqi2`已从最初plain启动，锁定`next-pair-r11-runtime.json`与第五对67代码基线，不预修、不注入答案、不开展A/B、不改Agent内核、不调用Unlimited。goodman普通任务`bash-o13esx15`继续运行，两书不混用进度或收益。证据 `../_regress/holdout-next/next-pair-r20/next-pair-r20-fifth-default-startup.json`。


### 2026-12-01 R20第五对双默认与xusanguan fresh启动

goodman普通exit0／1168.306秒，Stage1=34906、Popo=31697、3166 nav已分段全读，三张无块页均为真空白。QC missing_real=15、anchor39/79、164空章、前页keep=false／Preface重叠、章级切分和索引页界错位及一次全局定级JSON失败未闭合；三格式`※`均0。默认`bash-vr7jjy2r`已从最初plain启动，证据 `../_regress/holdout-next/plain-inspection/goodman-r20/`。

xusanguan默认attempt=`1e320c2f66714dc084547930d2411466`／readout=`a5915275a9184245bab4bb5c59b370cd` completed，696.278秒。nav12→38，29个章题全部恢复，主Agent逐章验证标题与章首正文和固定草稿一致，印刷目录与完整封底简介均实际读回，三格式`※`均0。质量门14项pending、QC1、格式false、real_loss=4与content_preserved=false原样保留：两条为重分段、一条为封底标签、一条为封底OCR更正，不把归因写成改计数。29 dry／36 apply仅9严格配对，27未配对、20 dry未使用，invalid=[]；13 work／frozen一致，42 archive／72预览及67代码指纹不变，宿主为空。整书不接受，证据 `../_regress/holdout-next/plain-inspection/xusanguan-default-r20/`。

独立readonly fresh `bash-flb7xsfg` 已从默认readout冻结副本启动，显式携带最初plain、42 archive与72源预览，SHA一致。goodman与xusanguan不混用收益，尚无共享新根因或生产规则修改，Goal active。


### 2026-12-01 goodman missing_real基线归因补充

QC的15个`missing_real`全部带`text_level=2`，分布于12页。主Agent逐张读取原页，确认From Medicinal Plants to Computer-Aided Drug Design、Half-Life、Pharmacodynamic Concepts、Prevention of Poisoning、Anandamide等均为真实章节标题，不是运行页眉或应丢弃文字。证据 `../_regress/holdout-next/plain-inspection/goodman-r20/{missing-real-baseline.json,missing-real-review.json}`及`missing-real-pages/`。只证明这些源标题应保留，未预改baseline；默认是否恢复、是否引入新错位仍待最终产物和fresh验证。


### 2026-12-01 R20第五对xusanguan完整fresh与整书不接受

fresh attempt=`f8c82b8eb494420e831bd8f54f081469`／readout=`1862064b3ac3489993965d626dcebbc2` completed／578.762秒。default／fresh 13文件一致，原plain与42 archive不变，72源预览逐项一致并新增50只读预览，67代码指纹不变，宿主为空；1次structure_rebuild dry被readonly拒绝、apply=0，不是零dry请求。用量115工具／34图、11,698,642 SDK tokens（非余额／账单）。

fresh反驳默认“整书可接受”：p279条码／ISBN／定价区域在三格式均未送达，p3同名字段不能抵消独立区域；MD／TeX缺扉页独立“余华作品”，EPUB以matter-text保留但CIP括号同文不抵消；p269三格式均多一个`《`，目录section标题与原文重复。QC1、质量门14项pending、格式false、real_loss=4与content_preserved=false原样保留；两条重分段及封底标签／OCR更正已逐条归因，但未改比较器。整书不接受，证据 `../_regress/holdout-next/plain-inspection/xusanguan-fresh-r20/`。

三格式`※`均0且无需同类手工兜底，这只支持病例439在本书未误伤，不能抵消其他缺陷或宣称类收敛。`final-assertions.json`的39项证据断言全过，仅证明文件、审计、只读与缺陷记录完整，不是整书或类通过。未新增生产规则、未开展A/B、未改Agent内核、未调用Unlimited、未commit/push。证据携带脚本两次失败（清单覆盖、未允许新增只读预览）已修正并留`carry-error-triage.json`，源72预览SHA一致，书籍内容未改。


### 2026-12-01 R20第五对goodman默认readout与fresh启动

goodman默认attempt=`afb8e63375a94973ba61d8100b031ee7`／readout=`0ddc6398ca7843d480302bc0b446e6e9` completed。前页范围纠正为toc 8–9、Contributors 10–15、Preface 16、Acknowledgments 18–19，索引1660–1664纠正为1614–1664；主Agent在EPUB实际读回Edward Acosta、Melinda Avelar和完整Index首页（4712块），MD／TeX同样存在。real_loss=0、nav3166→3169、768 XHTML／0断链，三格式`※`均0。

5001 work／frozen一致，6667 archive、7源预览与原plain不变，67代码指纹不变，宿主为空；10 dry／9 apply仅1严格配对、8未配对、9 dry未使用，invalid=[]。质量门fail共1662项（footnote1217、contd439、pseudo5、structure1），格式100／257／1466，QC1。73个章题仍被header过滤，目次／索引条目边界、编号page_footnote误标、1212个未绑定marker与MD悬空{14}C未闭合，整书不接受。84工具／6图、11,588,541 SDK tokens（非余额／账单）。证据 `../_regress/holdout-next/plain-inspection/goodman-default-r20/`。

独立readonly fresh `bash-9nwmqnkg` 已从默认readout冻结副本启动，显式携带最初plain、6667 archive与7源预览，SHA一致。当前只有前／后页实物收益，不能冒充章题类或整书收敛。


### 2026-12-01 R20第五对goodman fresh反证（readout封存中）

fresh attempt=`736dce5490cd442aa0743e79f2296d56` completed。主Agent直接读取chapter_754／chapter_758及实际MD／TeX（模型对MD／TeX的大小限制不作为主Agent不读理由），并亲读p1472／p404／p68原页：Chapter 74的Ocular Pharmacology与四位作者未形成实际章题，作者未送达；Section IX章清单文字仍在，不能冒充章首标题。p404为正文编号机制列表，p68为Figure 3–4图题／图内标签，均被误标page_footnote。附录缺Design and Optimization of Dosage Regimens标题，chapter_000仍把Section I清单与多章混装。

fresh另证73个章题／Section IX层级、1212个未绑定marker、页码并题、编号注文及格式缺块未闭合，整书不接受。完整索引（A–Z及末条）和real_loss=0只证明相对原草稿无前／后页回退，不抵消上述问题。三格式`※`均0，未新增生产规则。正式readout=`bash-n36z9q1a`仍在运行，主机／写入审计与最终结论待返回。证据 `../_regress/holdout-next/plain-inspection/goodman-fresh-r20/targeted-product-read.json`。


### 2026-12-01 R20第五对完整链与病例439特定缺陷类收敛

goodman fresh attempt=`736dce5490cd442aa0743e79f2296d56`／readout=`fb0fd397ebca42fdbbe21e0cd2c768f0` completed／668.365秒。5001 work／frozen／default一致，6667 archive与原plain不变，7源预览＋11新预览，67代码指纹不变，宿主为空；1次structure_rebuild dry被readonly拒绝、apply=0。83工具／9图、6,100,889 SDK tokens（非余额／账单）。质量门fail1662、格式100／257／1466，整书不接受。

**病例439“无编号续注伪造※”满足本缺陷类的后续收敛条件**：goodman与xusanguan均为未参与该规则调试的合格新书，修复后plain、默认BCA与独立fresh的EPUB／MD／TeX均无伪造`※`，无需同类手工兜底。goodman p404真实数字编号正文仍保留，未把删除编号或正文当作修复；xusanguan无真实脚注且正文未误伤。原复发书的真实编号和链接仍由前序受控验证保留。证据 `../_regress/holdout-next/next-pair-r20/next-pair-r20-fifth-shared-root-review.json`。

此结论**只覆盖无marker时伪造前缀**，不覆盖page_footnote角色污染、1212个未绑定marker、header章题、OCR附属区域、contd、格式或整书质量。两本整书均不接受。第五批plain＋default＋fresh任务秒数4358.231（并行求和、不含readout／主Agent），readout642.901秒，498工具／108图、76,714,885 SDK tokens（非余额／账单）。无共享新根因或新增生产规则，停止本批继续细修。etymology当时已入选但fresh未完整，不能以类收敛替代该链，故以同一readonly run恢复；最终验收见下节。


### 2026-12-01 R20第二对etymology最终readout、主机审计与收益门

恢复attempt=`23c9ed2fa402403ea81328f49dbb6ce2` completed，root_exit_code=0、SDK清理已证实；前次`8cfbbbf1c0d140198040fee919426dd7`因工具超时按宿主停止，失败历史保留。主Agent直接读取恢复后的EPUB／MD／TeX：N／Y／Z未送达、O被写成0、A–Z未入nav；构拟形式反斜杠在三格式各5421处，TeX以`\textbackslash{}*`呈现；`MORE OXFORD PAPERBACKS`为h1＋p重复，封底价格裁图、ISBN与EAN数字在但条码图形未保留。fresh模型内部全文格式检查未全部完成且全580页diff未做；正式readout已返回格式不一致与质量门pending_evidence，整书不接受。

正式readout=`7910bc9953464a53be3bf6ac56e1e136` completed／1920.224秒，质量门pending_evidence共2287项、real_loss=16、content_preserved=false、formats.consistent=false；10个XHTML／9 nav／0断链不用于整书放行。最终39 work／default／fresh、26原plain、8 Stage1、85 archive不变，全部尝试0成功写入、23新预览、宿主为空；170工具／16图、事件窗口5530.748秒、12,485,105 SDK tokens（含中断，非余额／账单）。`final-assertions.json` 33项证据断言全过，仅证验收链完整；两次失败断言和初发路径错误已保留，路径、清单格式和不覆盖复核仅修证据脚本，见`final-assertions-triage.json`，未改书籍或生产规则。旧冻结中的`※ forthcoming`属于病例439修复前产物，只证明当时缺陷，不冒充修复后默认收益，也不推翻后续两本新书的类收敛。证据 `../_regress/holdout-next/plain-inspection/etymology-fresh-r20/`。

**收益门结论**：R20入选书均完成完整验收链，病例439特定缺陷类满足后续两本新书默认无手工兜底且误伤可控，可按该小类收口；其他缺陷类与整书均未收敛，不继续同批细修，未commit/push。
