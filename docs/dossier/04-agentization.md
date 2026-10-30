# 04 Agent 化架构：MCP + skill + 轻量自迭代框架

> ⚠️ **【2026-10-30 重新解读】** 本文的路线 A（MCP server + SKILL.md）**与 BCA 的部署形态兼容**——
> BCA 就是"`Agent 框架 + MCP 工具 + skills 工作流`"，用户自接 API。
> 本文结论里"C（包内通用自主 Agent）不推荐"否决的是**"让 LLM 自己规划、自己改代码/规则"**，
> 不是"用工具修书的特化 BCA"——后者正是项目主线。方向以 `docs/BCA-方向-2026-10-30.md` 为准。

> 调查员：agent（task-4）｜2026-10-17｜本轮不改任何代码，仅做设计。
> 标注约定：【事实】= 读代码/实跑验证；【推测】= 未验证判断。引用代码给 文件:行号/函数名，产物给路径。

## 0. 结论摘要

1. **现状不是"LLM 只会聊天"，而是 LLM 被切成 8 处孤立的一次性调用**：每处都是"输入片段→输出 JSON→解析→失败降级"，没有任何一处把上次结果当输入喂回、没有工具调用、没有自检循环【事实】。所以用户感受到的"没有自我迭代能力"是架构事实，不是模型能力问题。
2. **离 Agent 可调用最缺的不是模型，而是机器可读的"状态/诊断/受控动作"三件接口**：无 job id、无结构化诊断落盘、无单阶段修复入口、无 MCP、无错误码。产物契约（structure.json/popo_blocks.json/_registry.jsonl）已经相当好，是低成本补齐的基础。
3. **推荐路线 A 先行**：MCP server（壳）+ SKILL.md，2–3 周量级、零侵入；B（GUI 一键"AI 检修"固定循环）作为 A 的工具白名单预设，第二期；C（包内通用自主 Agent）不推荐。自迭代闭环按"LLM 提议、不变量否决、人批准语义变更"设计。

## 1. 现状盘点（先证据）

### 1.1 LLM 调用点与契约（8 处，7 类任务）

| # | 调用点 | 位置 | 输入 | 输出契约 | 失败处理 |
|---|---|---|---|---|---|
| 1 | 跨页段落拼接 | `stage2_hybrid.py:197-211` | 候选块 `<|id|><|page|><|box|><|content|>` | 每行 `<|src_id|>N<|tgt_id|>M`（_SYS_CONTD:65-73） | 单块失败记空、其余继续（_run_chunks:118-136）；全部分块失败抛 RuntimeError（134-136） |
| 2 | 标题层级首票 | `stage2_hybrid.py:213-243` | 候选标题块 | `<|id|>N<|level|>M`，-1=非标题（_SYS_TITLE:75-84） | 同上；最终层级由锚点+形状栈改写，LLM 只是首票（文件头 10-11） |
| 3 | 图文关联 | `stage2_hybrid.py:245-258` | 文本/图片/图注/脚注块 | `<|src_id|><|tgt_id|>`（_SYS_IMAGE:86-94） | 同上 |
| 4 | 跨页表格合并 | `stage2_hybrid.py:279-294` | 上下两半表格首末行 | Python 列表 [0,1,0]（_SYS_TABLE:96-101） | 单次异常仅告警，不动表格 |
| 5 | 轻量兜底（metadata+前后页+目录） | `stage2_common._light_metadata_pass:322-431` | 书首/书尾采样文本（目录页超窗自动扩窗 337-347） | JSON `{metadata,front_matter,back_matter,toc_entries}` | 失败→_fallback_metadata（312-319）；大目录超 token 拆两次紧凑调用（382-407）；仍失败降级 |
| 6 | 全局一致性定级 | `stage2_common._global_level_pass:2118-2165` | 全书标题表（id/页/形状/是否锚定/前 40 字） | `[[id,level],...]` | 异常→"保持现有层级"（2158-2160）；锚定块锁死（2100-2101） |
| 7 | 翻译 | `stage4_translate.py:98-156,159-265` | 每批约 6000 字符带 [N] 编号+上下文+译名表 | JSON `{translations:{"n":译文},terms:{}}` | 1..N 全覆盖校验（130-135）→重试→拆半→保留原文（145-156）；translations.json 断点续翻 |
| 8 | VLM 逐页直读 | `stage1_vlm.py:33-70` + `vlm_client.chat:116-167` | 页图（base64）+上页尾+目录先验 | 页 JSON：kind/printed_page/running_head/blocks/footnotes/has_image | chat() 永不抛，返回 `{"ok":false}`（vlm_client.py:9-10,166-167）；页失败留 error 状态，SQLite 断点重放（stage1_vlm.py:93-144） |

统一约束：所有文本 LLM 调用经 `llm_thinking.chat_create`（llm_thinking.py:47-80）协商思考参数，降级只认"思考参数被拒绝"这一种 400，其余上抛。

**关键事实**：四处结构 LLM 的输出都是"局部首票"，全局结构由 `finish_structure` 的确定性规则拼装（stage2_common.py:2266-2414）；`_global_level_pass` 是唯一"看全书"的 LLM 调用，但它只改无锚标题的 level，且被锚点锁死与下沉底线钳制。**没有任何调用把"诊断结果/失败原因"回喂给下一次 LLM**——这是"无自迭代"的代码级证据。

### 1.2 CLI 能力面

- **参数 16 个**（pipeline.py:129-220）：engine/format/md-split/md-dialect/tex-fragment/export-lang/max-pages/translate/headless 等；**阶段开关只有 `--skip-mineru`、`--skip-deepseek`**（160-168）——它们是"复用缓存"语义，不是"只重跑某阶段"的入口。
- **--headless 事件协议**（progress_headless.py:31-156）：stdout 逐行 JSON，事件 `start`（含 stage_bounds）、`progress`（stage/stage_name/detail/fraction/percent）、`stage_done`、`done`（含 `epub_path`、`product_dir`，140-149）、`error`（155-156）。GUI 侧有逐字契约 `gui/src/lib/protocol.ts:1-20`，队列层监听 `conversion::<task_id>` 事件（gui/src/lib/queue.ts:202-210）。【事实】这是现成的"事件流"，可直接复用于 MCP 异步任务。
- **退出码语义太弱**：Stage 2 失败自动降级为 MinerU 原始结构继续出书（pipeline.py:363-366），翻译失败输出原文（405-407），进程退出码 0=完成（含降级）。Agent 无法仅凭退出码判断质量——SKILL.md:51 自己也承认"退出码 0 即视为完成（含降级）"。
- **run_batch.py**：串行子进程、日志 `_batch_logs/<书名>.log`、逐本 qc_book 汇总（26-53,76-103），红牌才 exit 1；无并发、无断点、无 JSON 输出、无 job id。
- **产物登记**：每完成一本向 `<输出目录>/_registry.jsonl` 追加一行（pipeline.py:682-694，测试 tests/test_pipeline_registry.py:3,25）。**任务书写的 tests/_registry.jsonl 实际不存在**，需更正为输出目录根，字段见 `_regress/vlm-lab/out/_registry.jsonl` 首行（v/ts/title/source_pdf/work_dir/engine/products/elapsed_s/app_version）。
- **全仓无 MCP、无 HTTP server、无 job API**（grep 仅 PaddleOCR 远端 jobId，stage1_paddleocr.py:191）。【事实】

### 1.3 产物契约与"报告层"缺口

- `structure.json`：engine/metadata/front_matter/back_matter/tree/toc_entries/toc_source/popo_blocks_file（stage2_common.py:2402-2414）；VLM 路径额外 `cross_check`（stage2_vlm.py:650-661）。
- `cross_check` 已有三数组 `unanchored / level_mismatch / page_offset_anomaly`（stage2_vlm.py:484-563，注释"只报告不动作"）——**这是现成的诊断雏形**，但仅 VLM 路径产出，hybrid 路径没有。
- `qc_book.check_book` 返回 `{book,engine,verdict,red[],yellow[],stats{}}`（qc_book.py:322-324）。实跑 `qc_book.py _regress/vlm-lab/out/hanyu`【事实】：verdict=YELLOW，pages=447、cl_blocks=4303、missing_real=0、toc_entries=72、titled=277、anchor_hit=72/72、orphan_titles=110、dup_titles=1、footnotes=112；structure.cross_check 有 1 条 page_offset_anomaly（printed 1，expected scan 12，actual 16）。
- 缺"job/manifest 对象"：一次转换的结果散落在 registry 行、work_dir 文件、batch 日志三处，没有稳定 job_id 可供外部 Agent 引用。

### 1.4 现有 SKILL.md 评价

**优点**：frontmatter 触发描述清楚（SKILL.md:1-4）；产物表、前置条件、典型用法齐全；"先 --max-pages 切片"等经验已写入。
**缺点**（都指向可执行性）：无版本/健康自检；无失败诊断决策树；无强制验收步骤（qc_book+亲读 nav 是 AGENTS.md 铁律，skill 里没有）；"轮询日志"不可机器解析；无禁止事项（库内 EPUB 只读、不改源码）；命令硬编码 `F:/MyProjects/Books_Converter`（SKILL.md:14）。

### 1.5 「离 Agent 可调用」的确切差距（8 条）

1. 无 job 抽象：提交即前台进程，无 job_id / 状态查询 / 取消。
2. 无结构化诊断输出：QC 只打印文本，stats 不落盘，没有 JSON 报告文件。
3. 无单阶段修复入口：只能整条管线重跑，`--skip-*` 是缓存开关不是阶段选择器。
4. 无 MCP / 无工具 schema / 无 function calling。
5. 无并发与资源隔离：同一 work_dir 两个进程会互踩；内层并发写死 `_WORKERS=4`（stage2_hybrid.py:31、stage4_translate.py:27）。
6. 无鉴权/信任边界：调用方直接给本机任意路径即可读写。
7. 错误语义不可机读：异常文本+退出码，没有 `E_*` 错误码；降级=成功。
8. 无幂等/版本：重跑覆盖同目录，无产物 hash/批次号，`_registry.jsonl` 只追加难回滚。

## 2. MCP server 设计

### 2.1 定位与进程模型

**定位**：薄壳，不改管线。MCP server 把工具调用翻译成 `pipeline.py --headless` 子进程 + 解析 stdout JSON 行；job 记录落 `<输出目录>/_jobs/<job_id>.json`（或 SQLite）。【推测】这样 A 路线的工程量最小，且与 GUI 现有 sidecar 模式同构。

- **传输**：v1 用 **stdio**（桌面单用户，Tauri sidecar 同构，无网络面）；v2 可选 **Streamable HTTP**（局域网/多客户端），仅绑 `127.0.0.1`，Bearer token 从环境变量读。MCP 基础能力（JSON-RPC 2.0、tools/resources/prompts、进度通知、取消、结构化输出）各修订稳定；公开资料显示当前规范修订为 2026-07-28（官方 changelog：https://modelcontextprotocol.io/specification/2026-07-28/changelog ），本机沙箱无法抓取正文，故设计只依赖与版本无关的基础能力，**需 Lead 复核规范细节**。
- **并发**：按 work_dir 互斥锁；全局一个重任务+队列（Stage 1 云端配额/本机资源有限）。长任务一律"先返回 job_id"，MCP 调用短返回，避免超时。
- **鉴权**：stdio 继承用户权限；HTTP 必须 token + 回环地址 + 只允许写 work_dir，禁止写 `D:\My_Library` 内既有 EPUB（AGENTS.md 书库隔离）。
- **大文件路径传递**：只传本机路径字符串（pdf_path/output_dir），绝不 base64/内联内容；读内容走 resources 或 `books_read_artifact` 分片；`books_list_artifacts` 返回 path/size/sha256。
- **与现有 GUI 的关系**：GUI 的 Tauri sidecar 是一个私有 job 系统（`conversion::<task_id>` 事件），MCP server 是第二个入口。两者共享"pipeline 子进程 + JSON 行事件"内核即可，不必互改；【推测】远期可让 GUI 改为 MCP 客户端，但不在本期。**不加服务器就不改 GUI**，这是 A 路线零侵入的关键。
- **job 生命周期**：`queued → running → succeeded | degraded | failed | cancelled`；终态记录 `exit_code`、各阶段耗时、降级原因、产物清单。同一 work_dir 的终态 job 可被复用来做 `books_get_structure`，无需重跑。

### 2.2 工具清单（12 + 3 可选）

| 工具 | 入参（要点） | 返回（要点） | 失败语义 | 长任务 |
|---|---|---|---|---|
| `books_submit_conversion` | pdf_path, output_dir?, engine?, formats?, ocr?, translate?, max_pages?, skip_stage1?, skip_stage2? | `{job_id,work_dir,accepted_at}` | E_PDF_NOT_FOUND / E_OUTPUT_NOT_WRITABLE / E_BUSY | 异步 |
| `books_job_status` | job_id | `{status:queued|running|succeeded|degraded|failed,stage,percent,exit_code,degrade[],artifacts[]}` | E_JOB_NOT_FOUND | 同步 |
| `books_job_events` | job_id,cursor? | `{events[],next_cursor}`（映射 headless 协议） | 同上 | 同步 |
| `books_job_cancel` | job_id | `{cancelled:bool}` | E_JOB_TERMINAL | 同步 |
| `books_get_structure` | work_dir 或 job_id | structure 摘要+toc_entries+cross_check（大 tree 分页） | E_NO_STRUCTURE | 同步 |
| `books_get_qc` | work_dir 或 job_id | qc_book JSON + 扩展诊断字段 | E_NO_CONTENT_LIST | 同步 |
| `books_list_artifacts` | work_dir | `[{format,path,size,sha256}]` | E_NO_ARTIFACTS | 同步 |
| `books_rerun_stage` | work_dir, stage:1|2|3|4, params{} | `{job_id}` | E_STAGE_UNKNOWN / E_BUSY | 异步 |
| `books_extract_toc` | work_dir | `{toc_entries,toc_source,toc_pages,rule_fallbacks[]}` | E_NO_STAGE1 | 同步 |
| `books_audit_structure` | work_dir, scope:book|chapters|toc | 诊断报告（§4 schema），只读 | E_NO_STRUCTURE | 同步/异步 |
| `books_propose_fixes` | work_dir, diagnostic? | `[{fix_id,kind,target,before,after,confidence,requires_approval}]`，不写盘 | 无（空列表=无建议） | 同步 |
| `books_apply_fixes` | work_dir, fix_ids[], approval_token | `{applied,rejected,diff_path,backup_path}` | E_NOT_APPROVED / E_FIX_OUT_OF_WHITELIST | 同步 |
| 可选 `books_doctor` | engine? | 环境自检（token/模型/磁盘/版本/venv） | 逐项 ok:false | 同步 |
| 可选 `books_verify` | work_dir | 单测+真书回归+qc 汇总 | E_TEST_RED | 异步 |
| 可选 `books_read_artifact` | work_dir, rel_path, offset, limit | `{text,total_lines}` | E_PATH_OUTSIDE | 同步 |

**统一失败语义**：工具错误用 MCP `isError:true` + `{code,message,detail,hint}`；转换降级不算工具错误，但 job.status 必须是 `degraded` 并带 downgrade 原因（例如 Stage 2 回退 MinerU 原始结构）。**"成功"必须区分 succeeded 与 degraded**，否则 Agent 会把坏产物当成品。

### 2.3 resources / prompts

- resources：`book://{job_id}/structure`、`book://{job_id}/qc`、`book://{job_id}/nav.md`（nav 树人类可读）、`book://{job_id}/chapters/{n}`、`book://registry`、`book://logs/{job_id}`（尾部只读）。
- prompts：`convert-book`（标准整书转换）、`diagnose-toc-failure`（目录/锚点失败决策树）、`review-epub`（亲读验收清单）、`propose-structure-fix`（受控修复建议）。

### 2.4 诊断报告 schema 草案（`books.diagnostic/v1`）

```json
{
  "schema": "books.diagnostic/v1",
  "job_id": "j-20261017-0007", "work_dir": "D:/out/圣殿/圣殿",
  "engine": "mineru", "stage2_engine": "hybrid", "verdict": "YELLOW",
  "invariants": {"content_missing_real": 0, "page_coverage_gaps": [], "guard_violations": []},
  "structure": {"pages": 447, "toc_entries": 72, "titled": 277, "chapters": 8,
                "anchor_hit": 72, "anchor_total": 72, "anchor_rate": 1.0,
                "unanchored": [], "level_mismatch": [], "synthetic_titles": 0,
                "orphan_titles": 110, "dup_titles": 1, "empty_chapters": 0},
  "llm_vs_rule": {"llm_first_vote_overridden": 0, "global_level_changed": 0,
                  "fallback_used": false, "rule_toc_fallback": false,
                  "forged_toc_dropped": false, "cross_check": {"unanchored": [], "level_mismatch": [], "page_offset_anomaly": []}},
  "qc": {"red": [], "yellow": ["数字编号标题无目录条目 110 个"]},
  "evidence": {"structure_json": "...", "popo_blocks": "...", "qc_cmd": "..."},
  "next_actions": [{"action": "books_audit_structure", "risk": "low", "requires_approval": false}]
}
```

job status 返回示例：

```json
{"job_id":"j-20261017-0007","status":"degraded","stage":3,"percent":100.0,
 "exit_code":0,"degrade":[{"stage":2,"reason":"RuntimeError: 标题层级 全部分块失败"}],
 "artifacts":[{"format":"epub","path":".../epub/圣殿.epub","size":8123456}]}
```

## 3. skill 包设计

### 3.1 SKILL.md 七节结构

1. **何时触发/不触发**：扫描书 PDF→EPUB/MD/TeX、批量、结构返修；单页问答/纯 OCR 文本抽取不用。
2. **前置自检**：`books_doctor` + 版本（`pipeline.py --version`）+ 书库只读声明。
3. **标准工作流（9 步）**：切片验证（`--max-pages 40`）→ 提交全量 → 轮询 job → `books_get_qc` → `books_get_structure` → 亲读 nav（`book://.../nav.md`）→ 低风险修复 → 再验证 → 交付报告。
4. **失败诊断决策树**（症状→查询→低风险动作→升级点）：

| 症状 | 先查 | 允许自动做（失败方向=不动作） | 升级 |
|---|---|---|---|
| 转换失败/超时 | job_status.degrade、日志尾 | 重试同参数；切片缩小 | 人工 |
| 目录条未锚上 | audit.unanchored | 重跑 Stage 2 同引擎（幂等） | 换引擎需批准 |
| 标题数异常/层级断跳 | audit.structure | 只出修复提案 | 语义变更需人工 |
| QC 红牌（内容丢失） | invariants | 不动作，只报告 | 必须人工 |
| 页眉窜入正文 | audit（待新增字段） | 不动作 | 规则改动需人工 |
| 译文缺号/错位 | 翻译日志 | 重跑 Stage 4（断点续翻） | 不改译文内容 |

5. **人类升级点**：语义变更（层级定义、锚点优先级）、改源码/改规则、删内容、覆盖库内 EPUB、发布打包。
6. **禁止事项**：不改仓库源码/测试/配置；不在 `D:\My_Library` 原地跑或改既有 EPUB；不跳过 QC 与亲读；不把"退出码 0"当成功；不用 LLM 直接改结构。
7. **附录**：命令、产物路径、`_registry.jsonl` 字段、版本源 `version.py`。

### 3.2 现 SKILL.md 的改法（不重写，增量六条）

1. 顶部加"版本/自检"：先 `pipeline.py --version` + `books_doctor`，版本不符或环境缺失直接终止。
2. 把"选项表"换成"工具表"：外部 Agent 默认走 MCP 工具名，CLI 命令留作 debug。
3. 加"标准工作流 9 步"与"失败诊断决策树"两节（见 §3.1）。
4. 把"退出码 0 即完成（含降级）"改成"看 job.status.degraded + QC verdict，不只看退出码"。
5. 加"禁止事项"与"书库只读"声明，与 AGENTS.md 对齐。
6. 去掉硬编码绝对路径（SKILL.md:14），改为"仓库根由 MCP server 的启动参数/stub 提供"。

### 3.3 skill + MCP 组合的一次可靠整书转换（外部 Agent 视角）

用户在自己熟悉的 Agent 平台说"把这本书转成 EPUB 并检查目录" → Agent 加载 skill → `books_doctor` → `books_submit_conversion(max_pages=40)` 切片验证 → 全量提交 → `books_job_status` 轮询（structuredContent 取代读日志）→ `books_get_qc`/`books_audit_structure` → 若 unanchored>0：`books_rerun_stage(2)`（低风险）或 `books_propose_fixes`→人类确认→`books_apply_fixes` → 再 QC → 读 nav/章首 → 输出验收报告。**Agent 全程不需要 Python 知识，也不需要解析日志文本。**

## 4. 自迭代闭环设计（五环）

### 4.1 可观测：诊断报告要含哪些字段

| 字段 | 来源现状 | 结论 |
|---|---|---|
| 锚点覆盖率 anchor_hit | qc_book.py:194（如 72/72） | 已有，需进 JSON |
| 目录条目数/来源 | qc_book.py:143、structure.toc_source | 已有 |
| 标题数/章数/空章 | qc_book.py:162,276 | 已有 |
| QC 红黄牌 | qc_book.py:322-324 | 已有，需落盘 |
| 内容完整性（missing_real/覆盖空洞） | qc_book.py:128-131,299 | 已有，列为硬不变量 |
| LLM 与规则分歧点 | 仅 VLM 路径 cross_check（stage2_vlm.py:484-563） | **hybrid 缺失，需新增** |
| 首票被规则改写数 | _calibrate_levels 等只 logger.info | **需结构化计数** |
| 守卫触发数（dedup/veto/rescue/sink） | 只日志 | **需结构化** |
| 兜底路径旗标（伪造目录/规则目录/降级 metadata/Stage2 回退） | pipeline.py:363-366、stage2_common.py:2313-2358 | **需统一进报告** |

### 4.2 判定：谁有否决权

- **硬否决（机器自动）**：AGENTS.md 铁律 0 不变量（失败方向=不动作）+ 内容完整性（missing_real>0 / 无法解释的覆盖空洞）+ 单测不绿 + QC 红牌。
- **软否决（机器降级）**：QC 黄牌、anchor_rate<100%、cross_check 异常 → 只允许"改善方向"动作，且动作必须可回退。
- **建议权（LLM）**：critique/修复建议只能落成 fix 提案，不得直接写结构。
- **人类否决**：语义变更、改源码、删内容、发布。
- 一句话：**LLM 提议，不变量否决，人批准语义。**

### 4.3 行动：工具限制

- 允许自动：重跑 Stage 2 同引擎；重跑 Stage 4（断点续翻）；`books_extract_toc`；重试失败批次。这些动作失败方向=不动作、幂等、不动内容。
- 需人工批准：`books_apply_fixes` 的一切写入（先备份 structure.json.bak）；换引擎重解析（成本/质量权衡）；调整语义规则。
- **禁止**：MCP 工具写库内 EPUB；在失败路径上"猜着补内容"；把 LLM 输出直接当结构真值。

### 4.4 验证链（不可跳步）

单测（AGENTS.md 列 10 个强制测试）→ 真书回归（`run_batch.py`，覆盖有印刷目录/无目录/有书签/中文）→ `qc_book` 全绿 → **亲读产物**（nav 层级、章标题是否在章首句之前、垃圾条目清零——AGENTS.md 明确"QC 全绿不算数"）→ 通过才记录。可封装成 `books_verify`。

### 4.5 一次自迭代"算成功"的验收门槛

四道闸门全过才算成功：(1) 硬不变量不变差（missing_real=0、无新增覆盖空洞、守卫动作全部可解释）；(2) QC verdict 不变差（允许红→黄→绿的单向改善）；(3) 目标指标至少一项改善（如 anchor_rate 上升/unanchored 下降/orphan_titles 下降）；(4) 证据齐（命令、JSON 报告、产物 diff、亲读结论）。只满足 (3)(4) 不满足 (1)(2) → 回滚并记为失败案例。**没有"差不多变好"**：任何一项变差都视为失败，回到上一版产物（备份+diff 让回滚是默认能力）。

### 4.6 记录：自动 FIXLOG 草稿

诊断报告 + 守卫日志 → 草稿字段：现象（QC/诊断字段）→ 根因链（LLM 分歧点/守卫触发点）→ 修补建议（文件:函数）→ 回归证据（命令+JSON）→ 状态 `draft`。编号读 FIXLOG.md 最大号+1，**Agent 只提交草稿，人类确认后定稿**。这与我们"调查组：证据→dossier→Lead 汇总"的工作方式同构——MCP 把观测/复跑工具化，但"改源码/改规则"仍走 AGENTS.md 验证链+人类批准。

## 5. 三条路线对比与推荐

评分 1–5，5 最优。

| 维度 | A：MCP+skill（外部 Agent 驱动） | B：包内轻量固定循环 Agent（GUI 一键"AI 检修"） | C：包内通用自主 Agent |
|---|---|---|---|
| 工程量 | 4（小，增量） | 3（中，需新编排层） | 1（大） |
| 风险 | 5（低，不改管线） | 3（循环写盘需白名单） | 1（高，动作面开放） |
| 维护成本 | 5（薄壳） | 3（与工具集同步演进） | 1 |
| 用户体验 | 3（需外部 Agent 平台） | 5（GUI 一键，最贴近非程序员） | 4（强但不可控） |
| 可验证性 | 5（全链可回放） | 4（固定流程可测） | 1 |
| 合计 | **22** | 18 | 8 |

**A 之所以"低成本"的依据【事实】**：事件流（progress_headless.py）、产物契约（structure.json/popo_blocks.json）、QC 返回结构（qc_book.check_book 的 dict）、产物登记（_registry.jsonl）四块已经是机器可读的现成基础；MCP 壳只是把它们串成 job 状态机，再补一个诊断报告文件。真正的工程量在"诊断报告聚合 + 修复提案白名单 + 回归验证封装"，而不是协议本身。

**推荐分期**：先 A（2–3 周：MCP 壳 + job 记录 + 诊断报告落盘 + 重写 SKILL.md）；再 B（在 A 之上做 6 工具白名单的固定循环"诊断→提案→批准→验证"，本质是 A 的预置工作流，不是新框架）；C 暂不。反方观点【推测】：若用户只想要"一句话全自动"，C 体验最好；但开放动作面直接违反铁律 0，且 wiki/06:90-92 已判定线性可流水线不需要 LangGraph 类重框架——这条判断同样适用于 C。

## 6. 与 VLM+规则混合的关系

- **Whole-book LLM structure pass 的正确定位：审计器/建议器（只读），不是执行器。** 现状已有两个半成品：`_light_metadata_pass`（书首/书尾采样，产出目录候选）与 `_global_level_pass`（全书标题表定级，但被锚点锁死+下沉底线钳制，stage2_common.py:2124-2165）。真正缺的是"全书结构审计"这一步——把 LLM 从"局部首票"升级为"全局审计+受控修复提案"。
- **规则引擎仍是执行者**：锚点/形状栈/救援/否决是确定性真值（wiki/02），LLM 输出继续是首票（stage2_hybrid.py:10-11 原话）。
- **升级阶梯（escalation ladder）**：L0 规则自愈（现有守卫）→ L1 局部 LLM 首票（现有 hybrid 4 项）→ L2 全书 LLM 审计（新增，只出报告）→ L3 受控修复建议（fix 提案+不变量/人工批准）→ L4 人工介入/换引擎/改规则。
- **触发升级的条件**：anchor_rate<0.95、orphan_titles 突增、cross_check 异常、QC 红牌、章标题不在章首。**回退条件**：任何一级动作导致不变量变差 → 回退到上一级产物（备份+diff）。
- **回应"不想全靠规则"**：可行路径不是"用 LLM 替掉规则"，而是"规则保底 + LLM 做全局增量审计与修复提案"。规则给下限，LLM 提上限，二者冲突时按不变量裁决——这也正是用户抱怨的《圣殿》类问题最需要的：LLM 能说出"目录和正文对不上"，但改不改、改哪个，由规则不变量和人来定。

### 6.1 不该交给 LLM 的事（反向边界）

即使 Agent 化之后，以下动作也不应交给 LLM 自主执行：删标题/删内容（不可逆）、合并或拆分章节（语义变更）、判定页眉页脚"该不该归正文"并直接写入（页眉泄漏根因未明，先只读诊断）、改锚点匹配规则（改源码）、决定"这本书值不值得换引擎重跑"（成本决策）。这些只允许"提议 + 人批准"。

## 附录 A：证据索引

- LLM 调用点：stage2_hybrid.py:35-136,197-294；stage2_common.py:322-431,2118-2165；stage4_translate.py:98-156,159-265；stage1_vlm.py:33-70,93-144；vlm_client.py:116-167；llm_thinking.py:47-80。
- CLI/协议：pipeline.py:118-220,330-407,540-602,682-694；progress_headless.py:31-156；gui/src/lib/protocol.ts:1-20；gui/src/lib/queue.ts:202-210；run_batch.py:26-53,76-103。
- 产物/诊断：qc_book.py:74-324；structure.json 实样 `_regress/vlm-lab/out/hanyu/structure.json`（含 cross_check）；popo_blocks 实样同目录；registry 实样 `_regress/vlm-lab/out/_registry.jsonl`。
- 设计先例：wiki/01-architecture.md:63-70（LLM 调用约定）；wiki/06-vlm-pipeline.md:90-92（不需要 LangGraph 的判断）；wiki/02-structure-system.md（锚点语义）。
- 本文件未改任何源码，仅执行只读命令 `qc_book.py <work_dir>` 与 grep/read；未进入 `D:\My_Library`。

## 附录 B：复现命令

```bash
# 实跑 QC（只读，证据见 §1.3）
.venv/Scripts/python.exe qc_book.py _regress/vlm-lab/out/hanyu
# 查看 headless 事件（真实运行会产生写盘，勿在书库原地跑）
.venv/Scripts/python.exe pipeline.py book.pdf --headless --max-pages 20
```

## 附录 C：未解问题与置信度

- MCP 2026-07-28 修订的具体条款未能抓取正文（沙箱拒绝非公网解析），只能按基础能力设计；置信度中，需 Lead 复核。
- 每处 LLM 的 token/延迟/成本未实测，B 路线的收益量化缺数据；置信度低。
- 《圣殿》案例的具体 cross_check 数据属 task-2，本文件未引用；置信度高。
- GUI 从 sidecar 迁到 MCP 的工程量未评估（本次只读，未深入 gui/src-tauri）；置信度低。
