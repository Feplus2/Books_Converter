# 06 · VLM 直读目录页/前几页可行性实证（《圣殿》）

> 任务：task-6。作者：teammate vlm。日期：2026-10-17。
> 约束：本轮未改一行仓库源码/测试/配置，未做 git 操作，未写入 D:\My_Library（PDF 88.5MB 复制到 _regress/case-vlm/saint.pdf 后只在副本/渲染图上实验）。
> 证据目录：_regress/case-vlm/evidence/；脚本：_regress/case-vlm/scripts/。
> 标注约定：【事实】=代码行号/实跑输出/读图所见；【推测】=推断，未实证。

## 0. 结论摘要（先给答案）

用户假设半对：VLM 直读目录的"读"这一步确实明显强于现有 OCR 规则链，但"读全这本书的两页目录"被云模型的内容审核拦死了。

1. 【事实】真目录不是 5-7 页，是扫描第 16-17 页：P16 左上角印"目录"，双栏，17 条；P17 双栏，17 条（03 中篇 6 章 + 04 下篇 9 章 + 尾声 + 后记）。5-7 页分别是扉页/题记页（三组"一场生命灾难"排比+右侧旁注）/整页照片——不是目录。
2. 【事实】现有管线在本书上根本没拿到目录：D:\My_Library\圣殿\...\structure.json 里 toc_entries=0、toc_source=null；其 front_matter 把目录标成 page_start=5, page_end=7（错）。真正原因在 Stage1：PaddleOCR 的 _content_list.json 把 P16 左栏整栏读丢、把 P17 双栏文字交错合并成一个无结构 text 块、连"目录"标题都没了；P6 更进一步被标成 type=table 且 text 为空（内容丢失）。规则层拿不到目录条目不是"目录页判断规则错"，而是输入已经被 OCR 读坏。
3. 【事实】VLM 直读 P16：17/17 条全对（含页码 17/17、层级 17/17），10.56s、3098 in/550 out、约 0.0040 元；并且找回了 PaddleOCR 丢掉的左栏（c2 实验：左栏 6 条全对）。
4. 【事实】VLM 直读 P17：被内容审核拦截，0 输出。z.ai glm-5.3-flash 返回 400 code 1301 contentFilter（"potentially unsafe or sensitive content"），a_true_toc / a_p17_only / a_true_toc_v2 三次尝试、每次 3 重试（8/16/24s 退避）全部失败。P17 含"毛泽东勃然大怒""信阳事件定性'反革命复辟'"等标题，触发点在生成侧。→ 单靠 VLM，本书目录只能恢复一半（P16 的 17 条，缺 P17 的 17 条）。
5. 【事实】目录页定位本身可用但不稳：P1-P12 问"哪几页是目录"→ []（对）；P13-P20 窗口 → [16,17]（对）；P1-P18 窗口 → [17,18]（整体错 1 页）。定位器不能盲信，需要二次确认。
6. 【推测→建议】VLM 的正确位置是"目录页定位器 + 目录直读者 + 交叉校验"，而不是"整书结构交给 VLM 就没事了"。接入点现成（stage1_vlm 已有目录先验与落库、stage2_vlm 已有先验作锚+交叉校验），最小改动集中在：分栏 prompt/分栏重读 + 内容审核 fallback + 目录页定位器（供 OCR 引擎路线用）。

## 1. 人工真值（人眼读图，作为对照基准）

渲染图：evidence/toc-16-200.png、evidence/toc-17-200.png（200dpi，原图来自 _regress/case-vlm/saint.pdf）。真值 JSON：evidence/ground_truth_toc_p16_p17.json。

P16（目录第 1 页）【事实】，17 条：

| # | 条目 | 层级 | 印刷页码 |
|---|---|---|---|
| 1 | 前言 | L1 | 001 |
| 2 | 01 序篇 | L1 | —（篇页码范围 001-078） |
| 3 | 追逐梦想（篇名） | L1 | — |
| 4 | 敢教日月换新天——建设激情波涛汹涌 | L2 | 003 |
| 5 | 追星逐月舞云端——"大跃进"狂热逼退科学 | L2 | 022 |
| 6 | 天寒再遇西风冽——庐山会议"人祸"助天灾 | L2 | 044 |
| 7 | 坠地逝梦对愁眠——苦日子又回来了 | L2 | 066 |
| 8 | 02 上篇 | L1 | —（079-174） |
| 9 | 大难临头（篇名） | L1 | — |
| 10 | 大河有水小河干——许世友密送军粮救乡亲 | L2 | 081 |
| 11 | "命根"与"心泉"——"饿死不杀牛"震荡大别山 | L2 | 092 |
| 12 | "百里大堰"藏玄机——杨守绩巧立名目救饥民 | L2 | 103 |
| 13 | "劈山"之愿——灾区开展"三反"活动 | L2 | 116 |
| 14 | 宜将冰泪化春水——地委默许"粮种换人种" | L2 | 126 |
| 15 | 纤夫之责——国库"借粮"放粥 | L2 | 144 |
| 16 | 忠孝吟——行署专员为民丢官 | L2 | 155 |
| 17 | "涌泉"不薄滴水缘——粮站站长"盗粮"救官 | L2 | 165 |

P17（目录第 2 页）【事实】：03 中篇（175-230）地狱门前：177 阎罗殿前有勇者、188 生命尊严覆盖"贞节牌坊"、197 生死抉择一笑间、206 "园丁"与"花朵"、213 "百灵"放声向天歌、223 "大义"不孤独（6 章）；04 下篇（231-344）希望不灭：233 小卒过河不回头、248 不惧险阻"炮翻山"、262 诤言不抑是忠诚、275 毛泽东勃然大怒、283 昏黄油灯照幽夜、295 高墙围不住的声音、305 "一个不杀，大部不抓"、315 心有愧意不遮掩、328 "眼睛向下"心无憾（9 章）；338 尾声：心中的圣殿；347 后记：漫漫十年为"一谏"。
全书目录合计：4 篇 + 27 章 + 前言 + 尾声 + 后记 = 34 条（含 4 个篇头）。

印刷页 ↔ 扫描页两套 offset【事实】：前页 printed = PDF-7（P8→001，P13 页眉 006、P14 007）；正文 printed = PDF-17（P20 页眉 page_number 003 ↔ 目录"003 敢教日月换新天"）。目录页自身不印页码（VLM 返回 null 是对的），跨页映射必须按"正文 regime"算。

## 2. 现有 VLM 路线的目录能力（代码事实 + 行号）

Stage1 stage1_vlm.py —— 已经具备"整页图直读目录"的契约【事实】：
- _PAGE_PROMPT（33-70）：每页一整张 PNG 送模型（read_page 697-705：pix = doc[p].get_pixmap(dpi=dpi) 150dpi → text_client.chat(prompt, images=[img])，一页一图）。
- 目录页输出契约（49-50）：kind: "front | toc | body | blank"；目录页 blocks 逐条 {"t":"toc","text":"条目标题（剥掉页码与点线）","level":N,"page":印刷页码或null}。已覆盖：条目文本、层级、印刷页码三要素。
- 没有多栏处理：全文件 grep 栏|column|双栏|reading order 只在 33 行命中（prompt 开头），即 prompt/代码都未告诉模型"页面可能双栏、先左后右"，靠模型自己读。
- 目录条目落库 vlm_state.db/book_state.toc_entries（736-750），按 _norm_key 去重；_toc_scheme_hint（612-626）从已落库条目归纳"第X编=L1/第X章=L2"形状规则，注入后续页 prompt（701-704）。
- 目录区判定 _toc_region_pages（298-346）：页 JSON 里含 ≥3 个 toc 块的连续页组（gap≤1），有"目录/CONTENTS"页首词优先，后半部索引区排除，失败方向=宁缺毋滥。

Stage2 stage2_vlm.py —— 已经把目录先验当锚点表用【事实】：
- _read_vlm_prior（227-260）：只读（mode=ro）打开 vlm_state.db，取 toc_entries + 逐页 raw_json。
- _cut_index_tail（294-338）：切"书末索引被当目录"的污染（真实病例：must_defend 368 条先验里约 350 条是索引）。
- 主流程 585-604：prior 非空 → 直接 light["toc_entries"] = prior、toc_source="vlm"，跳过 OCR 时代的目录检测家族。
- 目录区页重算 619-628；_cross_check（484-563）做"目录先验 ↔ 正文标题"对照（未锚上/层级不一致/印刷页码偏移异常），只报告不动作；锚点/层级函数来自 stage2_common.py（_build_anchors:647、_calibrate_levels:844、_light_metadata_pass:322）。
- 关键：Stage2 的目录先验完全信任 stage1 落库内容，已有交叉校验但没有"补读目录页"的机制。

对本任务的判断【事实+推测】：接口层面"VLM 直读目录→作锚点"已经打通（这是 v2 设计的既有能力，wiki/06 §8 也把"目录页就地提取"列为卖点）；缺的是 ①双栏提示/分栏重读，②云模型内容审核失败的兜底，③给 OCR 引擎（paddleocr/mineru 路线）用的独立目录页定位器。本书从未跑过 VLM 引擎——工作区无 vlm/ 目录，只有 paddleocr content_list + mineru 分块 PDF。

## 3. 实验方法（可复现）

- 模型：glm-5.3-flash @ https://api.z.ai/api/paas/v4，temperature=0，reasoning=low（仓库 config.py:61-64 默认值；key 从 .env 读取，未打印）。
- 客户端：复用仓库 vlm_client.py 的 VlmClient.chat()（不另写请求逻辑；该客户端 want_json=True 时用 extract_json 抽最外层 {...}，所以 prompt 统一要求输出 JSON 对象而不是裸数组——这是对 Lead 原始 prompt 的唯一改动，属契约约束）。
- 渲染：_regress/case-vlm/scripts/render_probe.py（P1-12@150dpi + 拼图）、render_missing.py、render_toc.py（P15-18@200dpi）；缩略图 P1-20 宽 640 JPEG：make_thumbs.py。
- 执行：.venv/Scripts/python.exe _regress/case-vlm/scripts/run_experiments{,2,3}.py；结果原始 JSON：evidence/exp_results.json（含 prompt 全文、usage、raw content、error）；日志：evidence/exp_run*.log。
- 成本按 wiki/06-vlm-pipeline.md §4 官方价 0.8 / 2.8 元/M tok（GLM-5.3-Flash）估算。

## 4. 实验结果（全部实跑）

| # | 实验 | 输入 | 结果 | 耗时 | tokens(in/out) | 估算费用 |
|---|---|---|---|---|---|---|
| a | 真目录 P16+P17 直读（Lead 原方案） | 2 图@200dpi | 失败 400 contentFilter code 1301，3 重试全挂 | ~48s（退避） | 0/0 | 0（400 不计费） |
| a′ | 真目录 P16 单页直读 | 1 图@200dpi | 成功：17/17 条，页码 17/17，层级 17/17 | 10.56s | 3098/550 | 0.0040 元 |
| a″ | 真目录 P17 单页直读 | 1 图@200dpi | 失败（同 contentFilter） | ~48s | 0/0 | 0 |
| a‴ | P16+P17 改写 prompt 再试 | 2 图 | 失败（同） | ~48s | 0/0 | 0 |
| — | 原假设 5-7 页找目录（负对照） | 3 图@150dpi | 成功：{"toc_entries": []}（正确，5-7 无目录） | 6.30s | 5266/21 | 0.0043 元 |
| b1 | 定位：P1-P12 哪几页是目录 | 12 缩略图 | 成功：[]（正确） | 5.89s | 9599/121 | 0.0080 元 |
| b2 | 定位：P13-P20 | 8 缩略图 | 成功：[16,17]（正确） | 4.36s | 6431/66 | 0.0053 元 |
| b3 | 定位：P1-P18（Lead 指定窗口） | 18 缩略图 | 成功但页码整体错 1：[17,18] | 5.14s | 14223/60 | 0.0116 元 |
| c | P6 版式判断 | 1 图 | 成功："题记或格言页"（与人工一致；PaddleOCR 标 table 是误判，且 text 为空=内容丢失） | 6.01s | 1777/161 | 0.0019 元 |
| c2 | P16 版式 + 左栏条目 | 1 图@200dpi | 成功："双栏"，左栏 6 条全对（前言 001、01序篇 追逐梦想 001-078、003/022/044/066） | 3.32s | 3079/153 | 0.0029 元 |

总成本【事实】：本轮全部成功请求合计 0.038 元（失败 400 不计费）；单次调用延迟 3.3–10.6s（含 glm 恒开思考 low）。外推：目录定位（1-18 页一次）+ 两页直读 ≈ 0.016-0.03 元 / 15-25s；即使把前 30 页都扫一遍，也远低于整书 VLM（wiki/06 §8 实测 ~1.11 元/400 页）。

P16 对真值逐条比对【事实】（evidence/truth_compare.txt）：模型输出 17 条，与真值 17 条逐条文本全中（0 漏、0 多、0 幻觉）；页码 17/17 正确（含 001→1 的整数化、篇头 page=null）；层级 17/17 正确（章 L2、篇头 L1）。
P17【事实】：模型无输出，无法比对；内容审核错误原文：Error code: 400 - {'contentFilter': [{'level': 1, 'role': 'assistant'}], 'error': {'code': '1301', 'message': 'System detected potentially unsafe or sensitive content in input or generation.'}}。

## 5. 对 Lead 四问的直接回答

(1) 规则版失败的前提下，VLM 直读这 2 页是否明显更强？
分两半答【事实】：
- 读得出的页上，质变：P16 17/17 vs PaddleOCR 产出 toc_entries=0；且 VLM 单页能列全 PaddleOCR 整栏丢失的左栏（c2），P6 版式判断也纠正了 OCR 的 table 误判。层级/页码/文本三要素一次到位，不需要规则后处理——这一页上 VLM 明显更强。
- 但本书完整目录读不全：P17 被内容审核拦死（0 输出，且换 prompt 也无效），因此"VLM 直读《圣殿》目录"实际只恢复 17/34 条；没有兜底的情况下不能宣称解决了本书。这与"规则版全灭"相比是"半解"，不是"明显更强的完整解"。
- 位置定位：1-12 与 13-20 窗口都对，18 页窗口错 1 页 → 定位器有用但需复核。

(2) 成本与延迟：见上表。单页目录直读 ≈ 0.004 元 / 3-11s；18 页定位 ≈ 0.012 元 / 5s。两页成功直读理论 ≈ 0.008-0.01 元。相对整书 VLM（~1.1-3 元/本）可忽略，瓶颈不是钱而是内容审核与稳定性。

(3) 接入现有管线的最小改动形态（推荐，按侵入度排序）：
- A. 若走 VLM 引擎（零结构改动）：stage1_vlm 已在逐页读时顺带落 toc_entries 并注入层级提示。最小补丁三点：①_PAGE_PROMPT 目录分支加"页面可能分左右两栏，按先左栏后右栏顺序"；②kind=="toc" 或含 toc 块的页，失败/可疑时用 VlmClient 再分栏重读一次（现成 client，不新增依赖）；③vlm_client.chat 对 400/1301 contentFilter 加专门 fallback（换模型/provider → 仍失败则把该页标 error 留空，并在 metadata/QC 里显式报"目录页缺页"，而不是静默）。现有 _toc_region_pages（298-346）、stage2 _cross_check（484-563）可直接复用做兜底校验。
- B. 若走 OCR 引擎路线（本书现状：paddleocr content_list + 规则 Stage2）：新增一个独立前置脚本（不改 stage2 主流程）：i) 取前 N 页（建议 1-30）渲染 640px 缩略图，一次批量问"哪几页是目录页" → 候选；ii) 对候选页 200dpi 单页直读目录 JSON；iii) 写 work_dir/vlm/toc_probe.json（字段与 toc_entries 同构：text/level/page）；iv) 在 stage2 侧让 _read_vlm_prior 优先读该 sidecar（或把 entries 塞进 light["toc_entries"]，toc_source="vlm_probe"），其余锚定/校准/校验逻辑零改动。失败方向：定位失败/审核失败 → 空 → 不动作，回退现流程（符合铁律 0）。
- C. 不建议：让 VLM 整书替代 Stage2 规则。本书即便拿到完整目录，structure.json 还显示封面/书名被当成一级章、篇名"大难临头"被降到章下、碎片标题成节（tree 里 [激情是首不老歌] 之类），目录只是锚点表，不是结构本身。

(4) 失败模式与防范【事实+推测】：
- 内容审核（本次实测，最致命）：z.ai/GLM-5.3-Flash 生成侧过滤，P17 敏感标题触发 400 code 1301；VlmClient 重试 3 次后 ok=False，stage1_vlm 会把该页标 error 留空（安全，但目录缺半）。防范：企业/备案通道、换 provider/模型、按栏/按条目分段重试、OCR 兜底、人工补录；产品层必须对用户显式提示"该书目录页 N 页未能识别"。
- 定位抖动：18 图批量 off-by-one（答 17,18）。防范：定位后二次确认（单页问"这一页左上角是否印'目录'"），或让模型输出判据（如"左上角'目录'二字"）与页号一起返回；不要在 18 页以上一次性盲信。
- 多栏阅读顺序/页码映射：P16 prompt 未提示分栏时输出顺序仍恰好正确，但样本仅此一次；建议 prompt 明示分栏并输出 column 字段。本书有两套 offset（前页 -7 / 正文 -17），目录页本身无页码，不能拿目录页 printed_page 做扫描页定位，必须用正文页 page_number 建局部 offset（stage2 _cross_check 现有逻辑即如此）。
- 篇号+篇名重复：模型把"01 序篇"与"追逐梦想"各输出一条（真值同层），接入时要合并成一条锚点（现有 _dedup_anchored_titles/_norm_key 可处理），否则同一篇会造出两个锚。
- 幻觉：本次 P16 0 幻觉（prompt 的"不要编造+JSON schema"有效），但不能外推——接入后仍应以 _cross_check 的 unanchored 列表 + 人工读产物为准（AGENTS.md 铁律 3/QC 全绿不算数）。

## 6. 未解问题（如实标注未实证）

1. 内容审核能否绕过：未测其它 provider；z.ai 可用模型列表中无视觉备选（glm-4.5/4.6/4.7/5.x 均非已确认多模态，唯一确认多模态是 glm-5.3-flash）。P17 换不审模型/provider 后能否全对——未实证。
2. 本书整书 VLM 跑下来会因审核丢多少页——未跑整书（按任务约束只做 TOC 页探针）。
3. 18 页定位的 off-by-one 是否稳定复现——仅 1 次样本，未复现。
4. 分栏 prompt / 分栏裁切能否让 P17 通过审核——未测（P17 敏感文本在右栏，裁切不改变文本，预判无效，但未实证）。

## 7. 产物与命令清单

| 内容 | 路径 |
|---|---|
| PDF 副本（原库未动） | _regress/case-vlm/saint.pdf（88,565,049 B，371 页） |
| 渲染证据 | _regress/case-vlm/evidence/page-01..20.png、toc-16-200.png、toc-17-200.png、montage-*.jpg、thumb-*.jpg |
| 人工真值 | _regress/case-vlm/evidence/ground_truth_toc_p16_p17.json |
| 原始响应/用量 | _regress/case-vlm/evidence/exp_results.json（prompt 全文、usage、content、error） |
| 实验日志/对比 | _regress/case-vlm/evidence/exp_run*.log、truth_compare.txt、ocr_blocks_p5-7_p15-17.jsonl、prior_inspect.txt |
| 脚本 | _regress/case-vlm/scripts/{render_probe,render_missing,render_toc,make_thumbs,run_experiments,run_experiments2,run_experiments3,compare_truth,dump_ocr_blocks,inspect_prior3}.py |

复现命令（仓库根目录，PowerShell）：

    $env:PYTHONIOENCODING='utf-8'; .\.venv\Scripts\python.exe _regress\case-vlm\scripts\render_probe.py; .\.venv\Scripts\python.exe _regress\case-vlm\scripts\run_experiments.py

一句话给用户：让 VLM 专门去读目录页方向是对的（读一页就全对，还找回了 OCR 丢掉的半页），但《圣殿》这本书的目录第二页会被云模型的内容审核直接拒答——所以它不是"规则系统的替代品"，而是"规则系统缺目录时的补读器 + 校验器"，且必须配一条审核失败时的兜底路径。
