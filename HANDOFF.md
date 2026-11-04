# HANDOFF 顶部（2026-11-04 用户验收反馈与类问题交接）

> **新对话请先读：[docs/BCA-交接-2026-11-04-类问题修复与下一步.md](docs/BCA-交接-2026-11-04-类问题修复与下一步.md)**：
> 用户定调「修一本书无意义、要修一类问题」；含类问题方案（影印页 OCR / 跨页断句 / 脚注专项）、LLM 评估议程、
> Agent-loop v0 现状与 v1 方向、交付政策、新对话分工顺序。
>
> 交付政策（已执行）：**只有 BCA 处理产物可交付**（output/BCA成品-BCA处理-2026-11-04/）；
> 原始管线直跑产物在 output/非BCA产物-管线直跑-2026-11-01/，**不是验收对象**。
>
> 当前状态：HEAD 2a0780c；66 个测试文件全绿；chengshi/qinhan 复修版 + zhongwen36 冷启动版已交付并独立复核 AGREE。
>
> 待办主线（新对话）：①脚注专项（基准集/工具增强/新 OCR 模型/页图求证/LLM 辅助候选）；②类问题修复 A（影印页 OCR）+ B（跨页断句）+
> 接入 BCA 验收门禁；③ LLM 去留评估 + Agent-loop v1 设计。**不要再以「修好某本书」作为交付结论。**

- **批 1b 已完成（2026-11-01 04:2x）**：25/25 重跑成功、TeX 全编译；发现结构漂移 F13（7 本 TOC 归零、
  defend -6%/condensed -5% 源回召下降）→ 不自动替换批 1 成品；矩阵/证据在 matrix_batch1b/，说明
  output/BCA验收-全库回归-2026-11-01/01-批1b-结果说明.md。材料热力学 z-lib vs MIT 差异已记录（F15）。
  批 3 由 batch3-ocr 执行中；冷启动 2 本（城市与国家财富/中國36問）已开跑、第 3 本排队。
- **批 3 完成（2026-11-01 04:22）**：9/9 本、4,636 页、Stage1 混合引擎；verdict 5 PASS_WITH_OBS + 4 REVIEW(qc_red)；
  token 约 182 万；矩阵/证据在 _regress/agent-runs/bca-regress-c-001/matrix/。硬问题均为新书无基线口径（qc 红/TeX 缺字等）。
- **冷启动 1 号书 ACCEPT（04:30）**：城市与国家财富，高 0/中 0/低 4 挂账；修复前高 2（章首标题全丢+空白页幻觉）+中 6 类，
  用现有 30 工具修复；新增工具=0/检查项=0/规则=0；独立 verifier 进行中。发现 **D1 高·系统性**：Stage2 标题晋升只认
  MinerU text_level（章号在装饰 banner 的扫描书会丢章首标题）→ 与批 1b TOC 归零/结构漂移同源，建议 F14 修 D1+D6。
- 冷启动 2/3 号书（中國36問/秦汉史讲义）仍在跑。
- **冷启动 3/3 ACCEPT（04:30 前）**：城市与国家财富（高2→0）、中國36問（高7类+中3类→0）、秦汉史讲义（高0中0）；
  全部只用现有 30 工具、零新增能力；独立 verifier（chengshi）进行中。系统缺陷 D1-D7 已登记。
- **F14/D1 修复进行中（第 6 轮）**：popo/convert.py 新增 R3 窄守卫（页顶唯一「第X章」章号 banner + 同页章名
  → 合并章题；失败方向=旧行为）；新增 9 例测试（tests/test_convert_rules.py 现 22 例全绿）；真书 chengshi 验证
  章首标题从 0→8/14 恢复（仍有 6 章未恢复 + 批注节重复标题=Stage2 旧问题）；全量测试与更多书回归进行中。
- **FIXLOG 124（D1 章首标题丢失）已修**：popo/convert.py R3/R3b 窄守卫 + 章号去重；25 例测试全绿；
  chengshi 真书重跑 nav 20（人工修复口径），圣殿/八次危机/伊豆冒烟 nav 53/52/9（旧 54/51/9，±1 观察）。
  冷启动 chengshi 独立 verifier = AGREE（补 6 条低危口径差异）。下一步 D6（印刷目录单块回退）→ 批 1b 重评。
- **FIXLOG 125（D6 目录提取）已完成**：点线目录页探测 + 无空格点线条目提取 + 伪造目录判定放行；
  c03 toc 0→54、nav 层深 2→3；批 1b 重评 zhongdang 0→114、chengshi 0→16、deu-en 0→5，nav 普遍改善；
  新增 3 例测试，全量 65 文件 0 失败。图片型目录/旧 outline 目录为设计边界（不恢复）。
  **下一步：exam 金标门禁（进行中）→ 全库矩阵重跑 → 冻结/产品化**。
- **exam 金标初步门禁（2026-11-01）**：born NO_CHANGE；baci/defend 目录题 3+1 修好、0 变坏、召回 0 下降，
  但"嫌疑项新增"来自重跑结构 vs 旧缓存结构差异（F13，非本轮代码），**暂不作为冻结依据**；
  正式门禁需在"同一结构基线 + BCA 修复后产物"上复跑（下一轮）。
## 2026-11-01 收敛冻结（第 9 轮）
- **四项计划全部完成 + 冻结验收包就绪**：output/BCA验收-收敛冻结-2026-11-01/00-冻结验收说明.md
  （①工具合并 30 工具/contract 29 绿；②jixie+OCR 能力完成；③全库回归矩阵 v2 + FIXLOG 120-125 系统修复；④冷启动 3/3 ACCEPT + verifier AGREE）。
- **冻结门禁**：全量测试 65/65（final_tests_freeze.log）；exam 金标 baci/defend/born **NO_CHANGE 3/3**
  （用当前代码对既有 BCA 修复产物重渲后 exam 复核）；冷启动零新增能力 3/3 PASS；全库 v2 25/25 pipeline 成功、EPUB valid 25/25、TeX 25 全编译。
- **观察项（不阻塞）**：qc 红 3 本（naissance 旧有；zhongdang/chengshi 各 1 条目录条目未锚，可由 BCA 修复恢复）；
  结构漂移 F13 仍在（Stage2 重跑结构不自动替换存量成品）；D2/D4/非中文书 TeX CJK 缺字等低危遗留。
- **下一步（产品化）**：Agent 架构/沙盒/协议/GUI 讨论（HANDOFF backlog），由开发者发起；本轮不启动。

## 2026-11-04 用户验收反馈复修
- 用户检查 3 本冷启动最终成品（TeX PDF）指出：chengshi 标题脚注无链接、英文人名点被转中文句号；qinhan 古籍 OCR 文本进正文、
  跨页断句失败、脚注映射仅部分、图注无样式；36問 署名行/编号属小格式项。
- 已修：FIXLOG 126（标点拉丁上下文保护 / 图注 caption 样式 / Unicode ¹ 脚注工具支持）；数据复修 chengshi（1/1 绑定）、
  qinhan（16 块古籍 OCR 归档+9 图+3 处断句+456 脚注绑定）；交付 output/BCA成品-BCA处理-2026-11-04/。
- 全量 66 测试文件绿；独立 verifier 复核中；代码待提交（HEAD cf1de23 + 本轮工作树）。

## 2026-11-01 收口决定（用户拍板）
- **Stage2 的 DeepSeek 保留**：无害、有用且便宜（用户 2026-11-01 决定；它只是 Stage2 语义判断候选，
  规则层仍收口；BCA 30 工具本身不调 LLM，存量修复可完全不碰）。
- 代码已获用户明确授权提交（本轮 commit，未 push）；成品交付目录：output/BCA成品-2026-11-01/
  （v2 全库 25 本 + 冷启动修复后 3 本 + 批 3 C 类 9 本，EPUB 与 TeX PDF 成对）。
- 日期更正：此前部分文档误写 2026-11-02，已统一改为 2026-11-01（同日凌晨）。

## 2026-11-01 用户批准与执行中（第 4 轮）

- **用户 2026-11-01/02 拍板**：①DeepSeek token 大胆用（额度充足，千万级 OK）；②批 1b 开跑；
  ③批 3 C 类 9 本 Stage1 按方案 A（混合引擎，免费页配额）开跑；④三格式统一译文（F1 已修 FIXLOG 123）；
  ⑤冷启动按建议（候选 A：城市与国家财富 / 中國36問 / 秦汉史讲义）；⑥材料热力学 I：MIT 版质量更好、
  z-lib 版更差，"正好压测"→ 两版都跑（MIT 版已暂存为 cailiao1-mit）。
- **执行中**：批 1b（25 本 Stage2 重跑，含 A2 德文版 + MIT 版）后台并行 2 组；批 3（C 类 9 本）
  由 teammate batch3-ocr 负责（_regress/agent-runs/bca-regress-c-001/）。
- FIXLOG 123（译语一致）已修 + 10 例测试 + 真书回归 born/callme/feeling；批 1 产品已在重跑前备份
  （_regress/agent-runs/bca-lib-regress-001/products_batch1/，25 本 495MB）。

# HANDOFF — 入口（更新于 2026-11-01 阶段 2 完成：jixie 实战 + OCR 伪文字清理；下一步：全库回归（需拍板 4 项）→ 3 本冷启动）

**新对话/接手请先读**：本页顶部 → docs/BCA-交接-2026-11-01-工具合并与下一阶段.md（§1/§2 已完成）
→ 全库回归计划 **`_regress/agent-runs/bca-lib-regress-001/REGRESSION-PLAN.md`（§9 待用户拍板 Q1/Q2/Q3/Q7）**。
历史页：docs/BCA-交接-2026-10-31-阶段C-实施.md（四项决策执行结果）。

- 2026-11-01 已完成 **工具合并 35→30**（M1–M5：pdf_text→pdf_read(mode=page|search|vlm)、
  backup→snapshot(action=create)、extract_facts→page_dossier(mode=facts)、
  endnote_pair→footnote_candidates(mode=endnote)、popo_insert_image→popo_insert(mode=image)）；
  旧名从注册表移除；FIXLOG 117、docs/BCA-工具台-v0.md §20、bca/README.md 同步。
- 2026-11-01 已完成 **阶段 2（用户指定并行两轨）**：
  - **jixie 机械设计手册实战 ACCEPT**：当前代码端到端重跑（Stage2 Hybrid 真实 DeepSeek 126 次 200、0 失败）+
    **33 个书页表格图片兜底**（30 张预算内复杂表 + 3 张跨页续表补偿），EPUB/MD/TeX 全含图、TeX→PDF **1665 页**；
    内容守恒 ≈100% 可归因（表内文字→图）、正文/标题/脚注/封面无新增缺失；残余 64 张 fallback 候选。
    验收包 `output/BCA验收-jixie-机械设计手册-2026-11-01/`（00-验收说明；§8 = Lead 修订）。
  - **OCR 伪文字清理能力**：readability_scan 新增只读 check **pseudo_text**（13→14 项，六信号，只报候选/少报）；
    圣殿测试集 9 块伪文字归档清理 + 2 张裁图兜底（popo 3576→3569、归档 9/9 可找回、重渲染 14 项巡检无新增）；
    **准入观察项**：真实信号仅圣殿 1 本（≥2 本才固化）。`docs/BCA-OCR伪文字清理-2026-11-01.md`；FIXLOG 119。
  - 实战发现并修复 **FIXLOG 118**：TeX 图片高度约束（jixie PDF 越界图 18→0、1675→1665 页；
    izuno 233→231 页/越界 2→0、liuqing 298 页不变；5 个导出测试文件全绿）。
- 2026-11-01 **全库回归前置盘点完成**（只读侦察）：35 个书籍单元 / 14,928 页 / A·B·C·D=22·0·11·2；
  23 本可零 API 重跑（批 1），9 本 4,636 页需 Stage1（免费配额内 ¥0，方案 A 墙钟约 2 天），2 本仅 EPUB。
  三件产出：_regress/agent-runs/bca-lib-regress-001/{INVENTORY.md, inventory.json, REGRESSION-PLAN.md}。
- 2026-11-01 深夜已执行 **全库回归 批 0（暂存准备）+ 批 1（零 API 重渲 + 统一检查链）**：
  23 本有缓存书 → 暂存副本（书库只读已核：15,233 文件/1.734GB 复制前后一致）；逐本重渲 EPUB/MD/TeX +
  epub_inspect(nav/validate) + readability_scan(14 项) + check_format + structure_popo_nav_audit + diagnose +
  compare 旧→新 + qc_book + xelatex 两遍。结果：**23/23 PASS_WITH_OBS，硬问题 0**；EPUB validate 全 valid、
  qc 0 红、pipeline 0 失败、TeX 23 本全编译；内容守恒（字符多重集 recall≥0.999；condensed/gaoshu 为数学
  渲染归一化、逐字符人工核过；callme 旧产物=中文译文→跨语言 N/A）。矩阵/证据：
  _regress/agent-runs/bca-lib-regress-001/matrix/{full.md,stats.json,findings.md,recall.json} +
  evidence/<slug>/；亲读抽样 evidence/spotread/{SPOTREAD.md}（baci/saint/gaoshu 通过）。
- 批 4（D 类 2 本仅 EPUB）已只读巡检：三十年河东（NCX nav 48）/牛津通识读本：福柯（NCX nav 14），
  zip/OPF/xhtml/images 完整，noneed 转 PDF 管线（记录为"不在本轮范围"）。
- 批 1b（24 本 Stage2 重跑）执行器已就绪：`run_one.py --all --stage2`（复用 Stage1、会调 DeepSeek 文本 API，
  未经 Q1 批准不执行）；批 3（C 类 Stage1）计划与预算见 REGRESSION-PLAN §6。
- 批 1 亲读抽检（产品 PDF）后追加修复：**FIXLOG 120** compare_epub_text 剔除 MathML annotation
  （gaoshu real_loss 2,998→13）；**FIXLOG 121** md/TeX 双缓存书丢图（minfa 91→4 修复为 91、图 1-1 图形恢复；
  gaoshu 按 popo 真值源选 mineru，EPUB 196/md·tex 111、xelatex 0 错误）；新增 tests/test_stage3_export_engine_select.py 7 例。
  批 1 矩阵已按修复后重算（23/23 PASS_WITH_OBS、硬问题 0）。
- 批 1 发现（详见 matrix/findings.md F1–F9）：F1 [系统性中] translations.json 存在但未传 --translate 时
  EPUB 原文/MD·TeX 译文不一致（born/callme/feeling）；F2 compare_epub_text 未剔除 MathML annotation；
  F6 重跑时 pipeline 输出目录避让 (1) 会造成"假回归"（已按清理旧产物重跑修正）；F8 双缓存书应按来源引擎
  （minfa/gaoshu 已改 paddleocr，图片引用恢复 91/91、37/37）。
- 2026-11-01 深夜（第 3 轮）追加：**FIXLOG 122**（TeX 图题重复 minfa 图示 2→1，真书复核 584 页 0 错误）；
  批 1 矩阵重算 23/23 PASS_WITH_OBS；**批 1b/批 3 执行清单已就绪**（NEXT-BATCHES-READY.md；A2 德文版已补齐暂存），
  3 本冷启动选书/预算前置已备（_regress/agent-runs/bca-coldstart-001/PREFLIGHT.md，候选 A/B 待确认）；
  64 个测试文件全绿。
- **下一步（需用户拍板，REGRESSION-PLAN §9）**：Q1 加做批 1b Stage2 重跑（24 本，推荐做）；Q2 材料热力学
  Vol1 只跑 z-lib 331p；Q3 C 类 Stage1 方案（建议方案 A：MinerU+Paddle 混合，2 天墙钟 ¥0）；Q7 产物落点
  （_regress 跑 + output 最终矩阵）。拍板后：批 0→1→1b→3→矩阵与分类修复 → 3 本冷启动（书目需确认）→ 冻结。
- 收敛看板：docs/BCA-收敛看板-2026-11-01.md；工具审计：docs/BCA-工具面审计-2026-11-01.md。
- 圣殿压轴：L1/L2/M1 已关闭（验收包 output/BCA验收-圣殿-压轴-2026-10-31/，AUDIT-SAINT）；
  残余：QC archive-aware 口径挂账、源文本残迹 43、后记 nav 层级等既有挂账不变。
- 阶段 C 历史状态（工具合并前）：四项决策执行并验收、三本成品重渲染 + TeX 编译通过；
  验收包 output/BCA验收-阶段C-2026-10-31/；残余 C3 23 段断引、jixie 兜底候选（待 jixie 实战验证）等。


**阶段 C 收口状态（2026-10-31）**：
- 已完成可收口：C0 T1/T3、C1.1 table_structure、C5 G2/G5(两轮)/G8/G9/G12、
  C6 exam 金标回归（三本 IMPROVED）、C6 readability prop + run_all 集成、C6 脚注映射、C 验收包。
- 提交：ae184f4 → 03a9fe9 → a97222b → fa064c6 → b21ca37 → f841a1f → 3c7c908 → ee24924 → 972c5a6（C 收口前）。
- 验收包：output/BCA验收-阶段C-2026-10-31/（成品 + C-FINDINGS + C-全量回归清单 + C-收口检查表 + evidence）。
- 最终：三本 audit high 0、validate 0 broken、footnotes 全 0 缺失；bca 484 tests + AGENTS 链 + exam 5 文件全绿。
- 待开发者决策：T2 p70 表格重排（A 就绪，建议选 A）、C2 O1 图片能力预算、C3 断引/竖排 VLM ≤80 页、C5-G7 nav 3 层。
- 挂账残余：C4 PDF 书签（FIXLOG 097）、C5 blocks 数学/表格表示差异、izuno 断引 71（A3）。


**阶段 C 进度（2026-10-31）**：
- 已完成并提交：C0 T1/T3（FIXLOG 090, ae184f4）、C1.1 table_structure（03a9fe9）、
  C5 G2/G5/G8/G9/G12（fa064c6/b21ca37/a97222b/f841a1f）、C6 exam 金标回归（三本 IMPROVED）、
  C6 readability prop + run_all 集成（3c7c908）、C6 脚注映射 FP 修复（f841a1f）。
- C4 PDF 书签层级：评估后挂账（FIXLOG 097，实验已 revert）。
- 验收包：**output/BCA验收-阶段C-2026-10-31/**（三本成品 EPUB/MD/TeX/PDF + C-FINDINGS + 全量回归清单 + evidence）。
- 待开发者拍板：T2 hanyu p70 表格重排（方案 A/B）、C2 O1 图片能力预算、C3 断引/竖排 VLM ≤80 页、C5-G7 nav 3 层。
- T2 沙盒预览：output/BCA-C-提案/T2-hanyu-p70-表格重排-预览/（方案 A 已就绪，等批准执行）。
# HANDOFF — 入口（更新于 2026-10-31 阶段 C 计划建立；B 见下）

**阶段 C 计划已建立**：`docs/BCA-阶段C-计划-2026-10-31.md`（用户反馈 T1-T4 + 挂账排期）。
- C0 用户反馈修复（本轮）：T1 TeX 三线表右侧出头、T3 PDF 标题编号间距（FIXLOG 090）；hanyu 435 页
  alignment Overfull 0、liuqing 298 页 alignment 0、TOC 目视通过；测试 + 真书待收尾提交。
- C1 表格结构能力（p75 表崩塌/時間割）、C2 图片版面（O1 p2 肖像/封底）、C3 断引 71/竖排人名、
  C4 PDF 书签层级、C5 工具缺口 G2/G5/G7/G8/G9/G12、C6 readability prop + 全量真书回归 + 脚注映射。
- 阶段 C 待开工（C0 收尾后从 C1/C6 起步）。

# HANDOFF — 入口（更新于 2026-10-31 阶段 B1 收口；A2/A3 见下）

**阶段 B1 已完成（2026-10-31，待独立复核 verdict）**：
- 两本无 gold、无提示新书由 fresh-context BCA 自主修复：hanyu（447 页，发现 19 条/修 10 组）、
  liuqing（382 页，发现 19 条/修 9 组）；izuno v3 复跑无回归。
- 关键结果：hanyu running_head 18→0、nav 75/validate valid、TeX 433 页 0 缺字、qc 无红（1 黄口径）；
  liuqing running_head 36→0、check_format 标题缺失 86/83/84→4/1/2、nav 60→101、qc 🟢、TeX 298 页 0 缺字。
- 高严重度：两本修复者报 audit high 24/37（均为 tree 元数据/工具口径）→ Lead 修 structure_rebuild 层级主源
  （FIXLOG 086）+ tree 重建（备份见 RUNLOG）后 **audit high 0/0**；medium 为工具口径/渲染 nav 上限，登记缺口。
- 工具缺口沉淀：G1 tree 层级主源（已修）；G2 前后页标题渲染、G3 TeX 丢 2 条脚注、G5 format needle、
  G7 nav 深度上限、G8 URL/邮箱标点、G9 audit 页码偏移等（B3 报告 §3）。
- 独立复核（完成）：liuqing **ACCEPT（高 0）**；hanyu 初判 ACCEPT-WITH-FIXES（TeX/PDF 2 类高项）→
  渲染层窄修（FIXLOG 089）后 delta 复核 H1/H2 消除、无回归 → **ACCEPT（高 0）**；izuno **ACCEPT（无回归）**。
  报告：_regress/agent-runs/bca-b-002-audit/verify/AUDIT-B.md + AUDIT-B-delta.md（含在验收包）。
- 验收包：output/BCA验收-阶段B-自主权验证-2026-10-31/（两本 PDF/EPUB/MD + FINDINGS/RUNLOG/B3/AUDIT-B）。
- 提交：阶段 A fdca30b；B1 工具修复 e38686f；B 收尾提交见 git log。
- **下一阶段 C**：izuno readability prop + 全量真书回归 + 脚注映射；工具候选 G9/G5/G12 等。

# HANDOFF — 入口（更新于 2026-10-31 阶段 A2 交付后；A1 见下）

**阶段 A2 已交付（2026-10-31，待 A3 fresh-context 独立巡检复验）**：
- 隔离 run `_regress/agent-runs/bca-prod-002`（v2 基线 bca-prod-001 原样保留）；4 个 fresh-context
  分析员只读取证 → BCA 工具写修复（全程 backup/dry_run/审计）。
- 修复：H1 注/語注五小标题、H2 乙女の港 10 内部章+断引、H5 缺字（页→頁/○→〇/OCR 勘误+U+25CB 字符类）、
  H6 年譜 p307-310 VLM+页图复核（19 掉首「一」等）、M1 一/三、M2/M3、L1 md 层级、L2 日文标签、L3 封面进 nav。
- 渲染层 4 处窄修（FIXLOG 081-084）：md 层级、封面 nav、○ 字符类、前后页文本与 popo 同步。
- 最终：audit **0**（v2 19/high8）；heading_coverage 1（p217 检查项 FP）；latex_glyph 0；cover_guard 0；
  jp_proofread 38（high 0）；check_format 0/0/0；EPUB nav 35 valid/broken 0；md 1×H1/12×H2/22×H3；
  TeX Missing 0；PDF 233 页无 NUL/FFFD；qc 🟡（missing_real 1 解释项）；内容守恒 md 精确对账通过。
- 验收包：**output/BCA验收-阶段A2-izuno-v3-2026-10-31/**（PDF 233 页 + EPUB + md + 00-验收说明 +
  A2-FINDINGS + RUNLOG + evidence）。交付报告：docs/BCA-阶段A2-交付-2026-10-31.md。
- **A3 已完成（2026-10-31）**：fresh-context 独立巡检 **ACCEPT-WITH-FIXES，高严重度 0 条**；内容守恒
  unexplained=0；三格式/PDF 亲读通过；报告 _regress/agent-runs/bca-a3-001/verify/AUDIT-A3.md（含在验收包）。
  medium 挂账：断引残留 71 处（v2 73→v3 71；文本完整不丢内容）→ 作为 A4/阶段 B 前置质量项书面挂账。
- **下一轮（阶段 B）**：2–3 本新书（无 gold、无用户提示）的 BCA 自主修复验证；B2 汉语语义学怪图/错字符
  专项（局部重 OCR/bbox 裁图/多模态读译）；B3 自主度统计与沉淀。
- 残余/挂账：O1 p2 整页肖像图三格式全丢（Stage1 版面检测范围，新发现）；heading_coverage p217 FP；
  jp close-only 38 low；C-R2 通用 CJK fallback 待开发者批准。
- 提交：阶段 A 收口 **fdca30b**（A1 工具 + A2/A3 修复/文档；工作树 clean；验收包/output 按 .gitignore 不入库）。

# HANDOFF — 入口（更新于 2026-10-31 第 6 场收尾；阶段 A1 交付后补充）

**阶段 A1 已交付（2026-10-31，待独立 verifier 复核后进入 A2）**：
- 开发者口径（2026-10-31）：A1 八项工具/检查项**全批**；izuno 验收标准=**高严重度清零**；
  readability prop 放阶段 C；**A 先工具后产品修复**；产品化整体后置。
- 交付：pdf_read（文字层+VLM OCR）/ structure_rebuild（整树重建）/ popo_insert_text（合成块如「一」「三」）/
  structure_popo_nav_audit（tree↔popo↔toc↔nav 四方只读审计）；readability_scan 新增
  heading_coverage / latex_glyph / cover_guard / jp_proofread，checks 8→12、工具面 22→26；
  另修 readability caps/抽样（back matter 不再被 cap 吞）与 check_format_consistency 封面假绿/
  归一化误报/keep=false 排除面（izuno missing 3/4/4→0/0/0）。
- 验证：bca 15 个测试文件 **468 tests 全绿**（基线 323）；独立 verifier **ACCEPT**
  （初判 ACCEPT-WITH-FIXES，must-fix 5 文档 + R1/R2 已闭环；84/84 探测 PASS、数字独立复算一致；
  verdict + delta 见 _regress/agent-runs/bca-a1-001/verify/{A1_VERDICT.md,A1_VERDICT_DELTA.md}）；
  izuno 真实产物只读跑 8 项 + 6 文件
  sha256 守卫，证据 `_regress/agent-runs/bca-a1-001/evidence/realdata_summary.json`。
- 交付报告：**docs/BCA-阶段A1-交付-2026-10-31.md**（逐项契约/测试/真实数据/集成决策/残余）；
  工具台 §17；FIXLOG 080。
- **下一轮（A2：izuno 产品修复）**：H1 語注边界/五小标题（popo_insert_text + structure_set/structure_rebuild）；
  H2 乙女の港章题提升与拆字/断引（popo_update + heading_coverage 定位）；H5 页→頁/○→〇/化粧/糸/五/
  字体 fallback（latex_glyph + popo_update）；H6 年譜 p307-310 看图/VLM 重读+年号校验（pdf_read +
  render_page + jp_proofread）；M1「一」「三」区切标题；M2/M3 OCR 错字；L1-L3 渲染层/标签/nav。
  标准=**高严重度清零**；完成后再做 A3 fresh-context 独立巡检 + v3 验收包（含 TeX→PDF）。
- 证据/run 目录：_regress/agent-runs/bca-a1-001/（evidence、verify 由独立 verifier 写）。
- 未 commit（AGENTS：未获明确要求不 commit）。

**第 6 场已收尾并 commit（主提交 `36bc8db`，工作树 clean；交接/交付文档随其后一小提交入库，见 git log -2）**：
（主提交 `36bc8db`，工作树 clean；交接/交付文档随其后一小提交入库，见 git log -2）**：
- 规则层 R1–R5 + P2-B/P1-B' 收口并**冻结**（方向 §13；FIXLOG 077）；verifier 独立复核 **ACCEPT 50/50 required PASS**（_regress/agent-runs/bca-live-006/verify/ROUND6_RULES_VERDICT.md）。
- **BCA 产品态验证（伊豆の踊子）执行完成，待开发者验收**：验收包 `output/BCA验收-第六场-规则层与BCA验证-2026-10-31/` —— **先看 PDF**：`伊豆の踊子-修复后.pdf`（TeX 两遍 xelatex，237 页）；EPUB/md 对照；`00-验收说明.md` + FINDINGS/RUNLOG + ROUND6 verdict。
- **新验收约定**：DSH→开发者验收包含 TeX→PDF（工具台 §15.1）；**产品交付给用户仍是 EPUB/MD/TeX 可选，不强制 PDF**；PDF 字体告警如实写说明（本轮「○」「页」缺字形，非内容丢失）。
- **看图放大**：用 render_page(bbox+dpi+binarize) 局部放大，**不新增工具**（工具台 §15.2）。
- **待办/backlog**：code_block 能力已实现、数据侧批量使用待开发者定；产品化（Agent 架构/沙盒/协议/GUI）**整体后置**——A/B/C 全部在 DSH 跑通后由开发者发起专门讨论再启动（方向 §14 只作记录，不执行）；下一轮候选：脚注映射 / exam 可读性 prop / 压轴《圣殿》沙盒。
- **下一轮入口（新对话先读这份）**：**docs/BCA-路线图-2026-10-31.md**（全景五阶段 + 待拍板项 + 第一件事）+ docs/BCA-研发闭环.md（SOP）+ docs/BCA-交接-2026-10-30.md §12.7–§12.9；证据 `_regress/agent-runs/bca-live-006/{verify,evidence}`、`_regress/agent-runs/bca-prod-001/{FINDINGS,RUNLOG,evidence}`、`output/BCA验收-第六场-规则层与BCA验证-2026-10-31/AUDIT-独立巡检-2026-10-31.md`。
- **2026-10-31 验收反馈修复轮（FIXLOG 078）**：伊豆の踊子正文三类结构问题（独立章节编号/跨页断句/日文断引）已修一半并新增 3 个 BCA 巡检项；v2 PDF（231 页）在验收包；残留 87 段引号不平衡、缺「一」「三」编号、字体缺字形；后续 BCA 产品态运行须隔离上下文+只读沙盒（交接 §12.7）。
- **研发闭环 SOP（2026-10-31 开发者批准）：`docs/BCA-研发闭环.md`** —— 规则/检查项/工具/BCA 四层分诊；规则预算 ≤5/轮；检查项与工具准入以「重复 ≥2 次」为门槛（工具最终看实际，不设数量目标）；发现者/修复者隔离契约；缺陷生命周期与验收门槛。

**基础状态（第 5 场）**：
- 第五场「工具治理 + 风格通道 + defend 章首提要框」已交付；**独立复核 ACCEPT（96/96 required 断言 PASS、0 FAIL）**，结论 `_regress/agent-runs/bca-live-005/verify/ROUND5_VERDICT.md`：
  **工具面 32→22（质量优先）**——合并 6 组同族工具、按质量门拆回 2 组语义混杂合并、新增 `render_page` 读页图；bca **323 tests 全绿**；
  **风格通道全链路**——popo `style/style_group` + 三格式 epigraph 渲染（EPUB div/CSS、TeX 居中方框、md 引用块）+ 未知风格逐字节回退；
  **defend 11 个章首提要框（43 块）**三格式还原、**内容零改**（EPUB 字符多重集/601,214 字符不变、PDF 字母多重集旧⊆新、43 行全在）、exam/qc 与第四场逐字段相同；
  交付包 `output/BCA验收-第五场-2026-10-30/`（EPUB + 275 页 PDF + md + previews + evidence + `00-验收说明.md`）；
- `main` = `ad13883`；**第四、五场改动均未 commit**（AGENTS：未获明确要求不 commit）；
- 用户理念（2026-10-31）：**质量是最不能牺牲的东西**；工具数字只是参考线（20 不是红线）、风格不只框（verse/letter/quote_block 留扩展位）。
- **第 6 场（开发轮，2026-10-31）= 规则层收口，已完成并冻结**（任务书 docs/BCA-第6场-规则层修复.md；分工边界方向文档 §13）：
  R1 born 转义工件、R2 convert header 几何 + P2-B 页簇去重 + P1-B' 截断篇题 + 正文位 header 闸门豁免、R3 text 型章末注识别（defend 196 条 text→page_footnote，popo 22→218）、R4 前后页边界交叉校验（defend Introduction 13–23、back 三段正确）、R5 前后页渲染优先 popo 类型（三格式 footnote：defend 213/213、baci 153/153、born 1/1 全找到）；
  真书 final：baci exam IMPROVED（0 变坏，toc-043/044 修好 1–2 题，LLM 方差）、defend/born NO_CHANGE；qc 与基线一致（baci 红为基线既有）；readability：defend running_head 24→5、chapter_boundary 3→0、note_block text-run 23→3，baci running_head 12→0–1；AGENTS 链 + 新增 4 测试文件全 exit 0。
  **独立复核 verifier ACCEPT（50/50 required PASS、0 FAIL）**：_regress/agent-runs/bca-live-006/verify/ROUND6_RULES_VERDICT.md；最终产物 fresh 复跑 exam prop 0/0/0、nav 与基线一致。
  **规则层按“度”冻结，不再扩规则**；残留（R3 3 个 text-note run 在 p315/315/316、baci LLM 方差、born quote 388→35 属第 4 场既有守卫）如实挂账。
- **下一轮（第 6 场 ⑦ / 产品态）**：转 **BCA 产品态能力验证**——izuno / 汉语语义学等真实书，BCA 自主“发现→判断→修→自验”；开发阶段 DSH 仍向开发者汇报、开发者验收（方向文档 §13.4）。

**新对话入口（第 6 场 ⑦ 产品态轮）：`docs/BCA-交接-2026-10-30.md` §12.4** + `_regress/agent-runs/bca-live-006/RUNLOG.md` + `docs/BCA-第6场-规则层修复.md` §2 验证协议 + `docs/BCA-方向-2026-10-30.md` §13

**第六场（规则层收口）结果与证据：FIXLOG 病例 077；交接 §12.4；`_regress/agent-runs/bca-live-006/RUNLOG.md`；独立复核 `_regress/agent-runs/bca-live-006/verify/ROUND6_RULES_VERDICT.md`（verifier 进行中）**

**第 6 场 ⑦ BCA 产品态验证（伊豆の踊子）：`_regress/agent-runs/bca-prod-001/{FINDINGS.md,RUNLOG.md}`；交接 §12.5；结论：qc 🟡→🟢、nav 13→11 条无重复、running_head 9→1（medium 假阳性不修）、目次由 nav 承载（compare real_loss 29 全为旧成品目次页行，非正文丢失）；待开发者验收。**

**第五场结果与 DoD 对账：`docs/BCA-交接-2026-10-30.md` §12；工具台实测：`docs/BCA-工具台-v0.md` §11/§12；风格词汇：`docs/BCA-风格词汇.md`**

**第五场验收包（用户抽读入口）：`output/BCA验收-第五场-2026-10-30/`**（defend EPUB + 275 页 PDF + md + `00-验收说明.md` + previews + evidence）

**第四场验收包：`output/BCA验收-第四场-defend-2026-10-30/`**（defend EPUB + 273 页 PDF + `00-验收说明.md` + evidence；独立复核 `_regress/agent-runs/bca-live-004/verify/ROUND4_VERDICT.md`）

**第三场验收包（用户已看）：`output/BCA验收-2026-10-30/`**（3 本 EPUB + 3 本 TeX 编译 PDF）

**脚注映射挂账（用户提出，BCA 高价值场景）：`docs/BCA-脚注映射-挂账.md`**

**压轴案例（最后打）：《圣殿》（张向持）**——目录二字 OCR 丢失导致找不到目录页、标题锚定结构全崩，另有缺页/错页/跨页重复；gold 真值与旧产物都在，见 `docs/BCA-压轴案例-圣殿.md`（第 5–8 场之后做）。

## 被否掉的说法（2026-10-30 用户纠正，逐条作废）

1. ❌ "项目目标是做一个能自己迭代改进转换质量的 Agent"——若理解为**开发端 Agent 改规则**，错。
   正确：产品内特化 Agent（BCA）逐本修"最后一公里"；规则不再追求覆盖一切。
2. ❌ "Agent 改动前后各考一次，看哪些题从错变对"是产品主循环——错。判卷器第一用途是
   **BCA 的运行时诊断/验收**；开发端比分数只用于校准工具。
3. ❌ "Agent 在 worktree 里按任务书改转换代码"是项目主线——错。那是开发端辅助流程；
   BCA 不改源码，只改**单本书的产物**（带备份/diff/回滚）。
4. ❌ "不做通用自主 Agent"——表述要澄清：否决的是**自主改代码/规则**；用工具修书的**特化 BCA**
   正是目标。
5. ❌ "完美规则可以靠迭代逼近"——错。用户明确：死的规则无法覆盖活的书，此路到头了。
6. ❌ 把 5 本金标当产品依赖——错。金标只用于校准判卷器自身（证明它不误报）。

**BCA 的完整定义、工具清单、工作流、部署形态：见 `docs/BCA-方向-2026-10-30.md`。**

---

下面是 2026-10-18 的旧交接（金标项目），其中"low 是客观标记，禁止清零"等规矩**仍然有效**。

---

# HANDOFF — 金标准 / Agent 项目（2026-10-18，旧）

接手前先读：

1. docs/gold/00-交接总览.md
2. docs/gold/01-目标与工作流.md
3. docs/gold/02-判例库-v0.1.md
4. docs/gold/03-验收标准-v0.1.md
5. docs/gold/04-Agent系统设计-v0.1.md

工作区：_regress/gold/<book>/（saint / minfa / baci / defend / born）
每本：source.pdf、pages/、readers/a|b、engines/mineru_cloud、structure/、gold/v1、proof/v1。

一条硬规矩：**low 是客观标记，不是 KPI；禁止清零来过关。** 任何 low 改动必须回页图/三源并写 arbitration。

目前状态：
- 5 本 gold 有校对 PDF；low 页仍多，未完成逐页裁决。
- 圣殿 P58/P82/P84/P86/P96、P322/P323 已修；民法 P66/P67 已修。
- 四本批量书的 low 已恢复标记，PDF 页首可见。
- _regress/night-batch/ 是 NOT GOLD，只是管线输出样本。

不要 push、不外传。
