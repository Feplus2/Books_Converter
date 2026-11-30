# BCA DSH Runtime Spike Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在不改正式管线、GUI 和依赖的前提下，实测 DSH 能否承载现有 BCA 工具的多模态单书修复闭环，并给出采用或退出证据。

**Architecture:** 全部 spike 代码、虚拟环境、profile、日志和暂存书副本放在 `_regress/agent-runs/bca-dsh-spike-001/`。Python MCP 薄适配器复用 `bca.registry.list_tools/call_tool` 与 `BcaContext`；DSH Python SDK 通过进程外 JSON-RPC 驱动标准或自定义 profile，正式产品代码零接入。

**Tech Stack:** Python 3.13.3、Windows x64、`deepseek-harness-sdk==0.2.1rc2`、`deepseek-harness-runtime-bin==0.2.1rc2`、`mcp==2.3.0`（2.x `MCPServer`，不使用已移除的 `FastMCP`）、现有 Python BCA、JSON-RPC stdio、PyMuPDF。

**Spec:** `docs/adr/0001-bca-agent-runtime-host.md`

## Global Constraints

- 不修改 `pipeline.py`、`bca/`、`bca_agent/`、`gui/`、根 `requirements.txt`，不接入正式产品，不执行 git commit/push。
- 运行代码、虚拟环境、profile、日志和书数据写入限于 `_regress/agent-runs/bca-dsh-spike-001/` 及为其新建的暂存书副本；仅 SDD ledger 与 Task 6 点名的三份文档可写其他路径。`D:\My_Library`、其他 `_regress` 书和现有成品只读。
- 不把密钥写入命令行、计划、日志、会话参数或报告；优先复用现有进程配置，缺失时再使用用户授权的秘密入口，输出一律脱敏。
- DSH、runtime 和 MCP 使用上述精确版本；不用 latest，不根据 npm 较新版本替换 Python rc2。
- `sdk-minimal` 的 `danger-full-access` 只能用于对照，不得作为权限通过证据。
- 模型验收看真实工具／会话事件和文件效果，不看最终回答自称“成功”。
- 本计划是 throwaway spike；只有 ADR 后续 Accepted 才能把适配器提升为仓库正式包。

## Review Focus

- 预发布 wheel 在 Windows/Python 3.13 的安装与启动：Task 1 要求真实启动、关闭并记录版本，不能只 import。
- MCP 参数声明不是标准 JSON Schema：Task 2 要求 30 工具全部转换，结构化描述串不得静默变成无约束对象。
- `render_page` 只返回路径：Task 3 要求 base64 图像块可解码，并限制单次图片数与字节；Task 4 要求模型实际利用页图。
- 默认快照只含 structure/popo：Task 5 必须显式覆盖 `footnote_bindings.json` 和资产，并实测回滚覆盖。
- 密钥、session-log contributor、越界写和取消：Task 6 必须检查真实配置与副作用，不能引用官方宣传代替结果。

---

### Task 1: 隔离环境与 DSH 启动基线

**Files:**
- Create: `_regress/agent-runs/bca-dsh-spike-001/requirements-lock.txt`
- Create: `_regress/agent-runs/bca-dsh-spike-001/production-constraints.txt`
- Create: `_regress/agent-runs/bca-dsh-spike-001/scripts/bootstrap.py`
- Create: `_regress/agent-runs/bca-dsh-spike-001/scripts/env_parity.py`
- Create: `_regress/agent-runs/bca-dsh-spike-001/evidence/bootstrap.json`

**Interfaces:**
- Produces: 隔离 Python 环境 `_regress/agent-runs/bca-dsh-spike-001/venv/`；`bootstrap.py` 输出 `{ok, python, sdk_version, runtime_version, startup_ms, shutdown_clean, errors}`；`env_parity.py` 用主 `.venv` 的现场 freeze 判定所有共有包版本一致，后续任务复用同一环境。

- [ ] **Step 1: 创建隔离环境并锁定依赖**

Run: `.venv/Scripts/python.exe -m venv _regress/agent-runs/bca-dsh-spike-001/venv`
Run: `venv/Scripts/python.exe -m pip install -c production-constraints.txt -r requirements.txt deepseek-harness-sdk==0.2.1rc2 deepseek-harness-runtime-bin==0.2.1rc2 mcp==2.3.0`
Run: `venv/Scripts/python.exe -m pip install -c production-constraints.txt -r production-constraints.txt`
Expected: 不使用 `--pre`；rc2 SDK 与 win_amd64 runtime 安装成功，主 `.venv` 不变。`production-constraints.txt` 从主环境版本与依赖交集生成，不能只靠 `-c`（它不会降级已满足包）；最终 `shared version differences=0`、`pip check` 无破损。

- [ ] **Step 2: 写启动与依赖烟雾脚本**

`bootstrap.py` 使用 `DeepSeekHarness(dsh_home=<run>/home, cwd=<run>/workspace, profile="sdk")` 启动并关闭，不发模型请求；记录实际版本、耗时和 stderr。`shutdown_clean` 必须同时要求 close 未抛异常、进程已退出、**退出码为 0**、无关闭错误标记；残留扫描未知不得算通过。`env_parity.py` 必须读取主环境的现场 freeze，不能拿静态快照冒充生产现状。

- [ ] **Step 3: 验证 CLI 与 SDK 真实启动**

Run: `venv/Scripts/python.exe scripts/bootstrap.py`（两次）+ `venv/Scripts/python.exe scripts/env_parity.py`
Expected: 两次均 `ok=true`、`shutdown_clean=true`、退出码 0、残留 0；同时运行随 wheel 的 `dsh --version` 和 `dsh --profile sdk --dump-config`，保存脱敏配置摘要。失败则记录为 spike blocker，不改装系统 Node 或主环境掩盖。

### Task 2: MCP 契约与安全边界适配器

**Files:**
- Create: `_regress/agent-runs/bca-dsh-spike-001/adapter/schema.py`
- Create: `_regress/agent-runs/bca-dsh-spike-001/adapter/guard.py`
- Create: `_regress/agent-runs/bca-dsh-spike-001/adapter/server.py`
- Create: `_regress/agent-runs/bca-dsh-spike-001/adapter/tests/test_schema_guard.py`
- Create: `_regress/agent-runs/bca-dsh-spike-001/adapter/tests/test_server.py`

**Interfaces:**
- Consumes: `bca.registry.TOOLS`、`list_tools()`、`call_tool(name, params, ctx)`、`BcaContext(workdir, run_dir, pdf_path)`。
- Produces: `tool_schema(spec) -> dict`、`Guard(work_root, run_root, pdf_path, allow_write=False)`、`call(name, arguments) -> dict`；错误映射保留 `ok/error/needs_human`。

- [ ] **Step 1: 写失败的契约与越界测试**

测试覆盖：30 工具均可生成 schema；`str/int/bool/float/list[int]/list[str]/list[float]`、enum/default/required 正确；`list[{id,set,evidence?}]` 等结构串保留描述并显式标记 `x-bca-schema-loose=true`；越界 workdir/PDF、未授权 write-tag、环境变量指定越界 PDF 全部 fail closed。

- [ ] **Step 2: 运行测试确认失败**

Run: `venv/Scripts/python.exe -m unittest discover -s adapter/tests -p 'test_*.py'`
Expected: 因适配器未实现而 FAIL，不得先写实现再补“失败证据”。

- [ ] **Step 3: 实现最小 schema、guard 与 stdio server**

直接 import `bca`，不经过 `python -m bca` 二次序列化；不新增第二层参数校验。`tools/list` 用 `ToolSpec.brief()` 提供名称／摘要，同时必须附带由 `ToolSpec.describe()` 参数生成的完整 `inputSchema`，否则模型无法正确调用；`tools/call` 走 `call_tool`。结果区分工具语义截断与传输截断。写工具默认拒绝，只有 spike 后续显式开启。

- [ ] **Step 4: 运行适配器测试与既有契约测试**

Run: 上述 adapter 测试 + 主 `.venv/Scripts/python.exe tests/test_bca_contract.py`
Expected: adapter 全部 PASS；既有 30 工具契约不变。并关闭 Task 1 留下的 5 个非阻塞加固项：非 `==` freeze 行必须 fail closed；manifest 不含自身陈旧哈希且计数一致；constraints 注释使用现场口径；环境恢复放 `finally`；`leftover_runtime_processes_after_close: int|"unknown"` 写入 schema 说明。

### Task 3: 页图与大结果传输

**Files:**
- Create: `_regress/agent-runs/bca-dsh-spike-001/adapter/images.py`
- Create: `_regress/agent-runs/bca-dsh-spike-001/adapter/tests/test_images_results.py`
- Create: `_regress/agent-runs/bca-dsh-spike-001/evidence/transport.json`

**Interfaces:**
- Produces: `image_blocks(render_result, max_images=2, max_bytes=4_000_000) -> list[dict]`、`bounded_result(payload, max_bytes=512_000) -> dict`；超限返回明确 `adapter_truncated=true` 与剩余定位信息。

- [ ] **Step 1: 写失败的图像与截断测试**

合成小 PDF，经真实 `render_page` 产生 PNG；断言 base64 可解码、mime 正确、page/page_px 保留；第 3 张图不内联；超过字节上限时明确标记而非假装工具无候选。页图测试使用 dpi=300，避免长边低于 800px。

- [ ] **Step 2: 实现并验证**

运行 Task 2+3 测试；记录 1/2/4 页图像的字节、base64 后大小和 cap 行为。全部测试 PASS 后才接 DSH。

### Task 4: 两种模型路由的真实多模态工具任务

**Files:**
- Modify: `_regress/agent-runs/bca-dsh-spike-001/adapter/server.py`
- Modify: `_regress/agent-runs/bca-dsh-spike-001/adapter/images.py`
- Modify: `_regress/agent-runs/bca-dsh-spike-001/adapter/tests/test_server.py`
- Modify: `_regress/agent-runs/bca-dsh-spike-001/adapter/tests/test_images_results.py`
- Create: `_regress/agent-runs/bca-dsh-spike-001/profile/bca.patch.yml`
- Create: `_regress/agent-runs/bca-dsh-spike-001/scripts/run_readonly_case.py`
- Create: `_regress/agent-runs/bca-dsh-spike-001/evidence/readonly-<route>.json`

**Interfaces:**
- Consumes: Task 1 的 SDK 环境、Task 2 的 MCP server、Task 3 的图像块。
- Produces: 多段 MCP content（图像只走 `ImageContent`，文本只留有界 JSON／定位），`run_readonly_case(route, workdir, page) -> {tool_events, image_events, findings, answer, usage, errors}`。

- [ ] **Step 1: 完成 server 接线与单通道预算测试**

`to_call_tool_result` 改为多段 content。图像只走 ImageContent，JSON 侧的 `image_blocks` 必须去掉 `data` 或整项移除，禁止双发。`MAX_TRANSPORT_BYTES` 必须同时覆盖图像 base64 与文本 JSON 的总线预算，不能只测单侧。`remaining.start_index` 改为非连续安全的 `first_omitted_index`，并保留准确 omitted pages；补“第 1、4 页内联，2、3 页省略”的反例。`render_page` 结果是图像路径的唯一允许来源；真实扫描图过大时 notice 必须建议降 dpi／裁 bbox／只送 1 页，不得静默零图。重写旧“整份拒绝”用例，补 image-elided notice、总线有界和无 bulk 重发断言。

- [ ] **Step 2: 组合 BCA profile**

根据本机 rc2 `dsh --dump-config-schema` 生成 MCP patch，只暴露 `structure_get/page_dossier/footnote_inventory/footnote_audit/readability_scan/render_page`。关闭写工具；`session-log-deepseek.enabled=false`、`session-telemetry-otel.mode=DISABLED`；`--dump-config` 证明 mcp-client 与隐私配置生效。保持 `max_images<=2`，真实扫描页先逐页请求。

- [ ] **Step 3: 运行 DeepSeek 官方路由**

在暂存书副本上要求模型完成：读取结构 → 对指定页取证 → `render_page(dpi=300)` → 回答只有页图能确认的标记／版式 → 做只读脚注或 pseudo_text 检查。保存事件序列与 usage，不保存密钥。官方路由显式 `provider=deepseek-official`、`model=deepseek-flash`。

Expected: 会话日志含真实 MCP 调用和图像内容；答案与页图人工判读一致；仅回答文本不算通过。

- [ ] **Step 4: 运行一个 OpenAI 兼容多模态路由**

用 fresh session 重跑同一任务，使用现有 GLM 或其他已配置多模态端点。记录协议、模型、图片处理和工具调用差异；失败时区分 DSH 适配、端点能力和输入质量，不通过手工补答案冒充成功。

### Task 5: 暂存副本的写入、内容守恒与回滚

**Files:**
- Create: `_regress/agent-runs/bca-dsh-spike-001/scripts/run_write_case.py`
- Create: `_regress/agent-runs/bca-dsh-spike-001/evidence/write-case.json`

**Interfaces:**
- Produces: `run_write_case() -> {dry_run_hash_equal, snapshot_files, changes, render_ok, compare, rollback_hash_equal, repeat_noop}`。

- [ ] **Step 1: 建立最小暂存副本与改前哈希**

复制一个足够小但含 EPUB 渲染输入的既有 `_regress` 书到 spike `workdir/`；若含 `footnote_bindings.json`/assets，显式列入快照。任何源文件只读。

- [ ] **Step 2: 验证 dry-run 与权限拒绝**

让 Agent 请求一次 `popo_update(dry_run=true)` 和一次越界写；断言数据哈希不变、越界失败。随后只对本 workdir 开启写权限。

- [ ] **Step 3: 执行一次可解释修改并渲染**

使用单块、非正文语义的 `style` 变化；写前 `snapshot(action=create, files=[...])`，再写、`snapshot(diff)`、`render_outputs(epub)`、`compare_epub_text`。必须出现真实工具事件，禁止主脚本代替 Agent 修改后宣称 Agent 完成。

- [ ] **Step 4: 回滚与重复运行**

执行 rollback，断言纳入快照的文件恢复原哈希；同一会话或 fresh session 重跑不得重复修改。另测 footnote binding/资产路径，证明默认快照漏项已被显式文件清单覆盖。

### Task 6: 权限、隐私、取消、成本与 ADR 裁决

**Files:**
- Create: `_regress/agent-runs/bca-dsh-spike-001/REPORT.md`
- Create: `_regress/agent-runs/bca-dsh-spike-001/evidence/final-matrix.json`
- Modify: `docs/adr/0001-bca-agent-runtime-host.md`
- Modify: `HANDOFF.md`
- Modify: `FIXLOG.md`

**Interfaces:**
- Produces: ADR 每项 spike 的 PASS/FAIL/BLOCKED、成本与退出条件对照、明确采用／继续验证／退出建议。

- [ ] **Step 1: 验证安全与生命周期**

实测仓库／其他书／用户库越界写拒绝；检查 session-log contributor、遥测、环境变量与日志脱敏；在一个长工具调用中取消并记录中间态；恢复会话后确认不重复写。Windows partial enforcement 不得写成完整沙盒。

- [ ] **Step 2: 汇总成本**

记录启动耗时、运行时 wheel／安装目录体积、模型请求数、Token、人工介入、适配器代码量和所有失败；不填估算值冒充实测。

- [ ] **Step 3: 按 ADR 通过/退出条件复核**

逐项引用 evidence 文件。任何“页图未实际使用、越界仍可写、内容丢失不可解释、回滚不完整”都不得判通过；若需 fork DSH 才能继续，触发退出条件。

- [ ] **Step 4: 更新文档而不扩大结论**

REPORT 写采用／继续验证／退出建议；ADR 保持 Proposed，直到开发者阅读实测后正式接受；HANDOFF 只更新当前验证状态；FIXLOG 登记根因与证据。运行 `git diff --check` 和文档链接检查；本 spike 无产品代码，不声称 AGENTS 真书回归已完成。
