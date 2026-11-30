# ADR-0001：BCA Agent 运行时宿主——优先验证复用 DSH，而非续写通用 Loop

## Status

**开发端MVP已批准（2026-11-11）；GUI／发布采用仍Proposed。历史rc2未直接采用。**

用户明确批准[开发端MVP具体范围](../plans/2026-11-11-dsh-dev-mvp.md)。实现进入 `bca_runtime/`，锁定已验证组合，保留30工具和现有管线，统一副本、运行／进度、停止／恢复、封存自验。下文旧“未获正式接入批准”均为当时历史结论；本轮不包括GUI默认BCA、发布打包或OS网络／凭据隔离，也不等于整书／类问题验收。当前实现与验证见根HANDOFF。

2026-11-11盘点补充（当时的历史阶段）。npm rc2实验路径已支持两书自主修复及后续标签迁移，官方Windows发行物的旧失败结论仍限于当时版本。当时核实官方发布v0.2.2-rc.1，尚未下载实测。后续结果如下，采用状态待正式决策。接续依据见[执行指引](../plans/2026-11-11-bca-acceptance-next.md)。[官方发布](https://github.com/deepseek-ai/deepseek-harness/releases/tag/dsh-v0.2.2-rc.1)

2026-11-11后续实测先取得以下证据；此时采用状态曾为Proposed，后续开发端MVP批准见本文顶部。运行目录为 `_regress/agent-runs/sol-acceptance-loop-20261111-001/`。

- 官方npm 0.2.2-rc.1安装于独立暂存目录，要求Node≥24.9，使用本机现有Node24.22.1。PyPI注册表实查SDK/runtime最新均0.2.1rc2；旧SDK配新npm运行时的真实首回合成功，启动10.103秒、回答“收到”、关闭成功。二进制与lock哈希可追溯，证据 `dsh-candidate-{sdk,runtime,npm,install,first-turn}.json`。Python配套SEA仍为旧版，此结果限npm路径。
- 原隔离profile在新版还暴露提问／展示／定时工具，预检拒绝进入书籍任务；按实际插件名补禁用后，仅有BCA工具被提供。只读接线完成6次调用、1张真实页图及独立领域门，主Agent也亲读了p179页图，书籍文件全SHA保持。证据 `dsh-candidate-wire-r0.json` 与 `dsh-candidate-wire.json`。
- 临时修改出版社、三格式真实重渲、快照真实回滚与 `snapshot` 越界拒绝已实跑。首轮快照的5文件均恢复，另新增派生 `cover.jpg`，全目录哈希因此不同。R1在快照前准备并声明封面缓存，6文件快照回滚后整目录哈希一致。越界拒绝来自BCA Guard的 `path_out_of_bounds`。证据 `dsh-candidate-operations.json` 和 `dsh-candidate-operations-r1.json`。
- 两轮都完成已结束会话的恢复、活动回合关闭和中断会话恢复，恢复后正确读回同一会话内的原出版社。R1活动关闭0.17秒、工作线程结束、书籍SHA一致。SDK仍无cancel/abort方法，实测使用close；R1保留1张预览图。网络／凭据隔离、用户级取消语义、产品部署与GUI接入继续开放。
- 额外无模型回合的进程树探针记录根进程及两个Python子进程，关闭后根退出码0、三个进程均不存在。证据 `dsh-candidate-cleanup.json`。

历史Spike阶段仅批准 `_regress` 最小验证，当时未批准正式采用。现在开发端MVP范围已另获批准并完成实跑，GUI／发布和重写不在本轮授权范围。

原始Spike请求（历史，后续开发端批准见顶部）：

1. 在 `_regress` 暂存副本上做一次有退出条件的 DSH 最小验证；
2. 验证期间不继续把 `bca_agent` v0 扩张成通用 Agent 内核；
3. 领域缺陷类修复照常推进，不被底座选型阻塞。

**原始Spike授权不等于产品采用。现已批准开发端MVP；重写现有管线、替换GUI或发布接入仍未获本轮授权。**验证通过后，是否正式采用仍需把本 ADR 改为 Accepted；失败则记录证据并选择其他路径。

### 验证里程碑（2026-11-05）

- **Task 1 环境与启动已通过独立复审**：DSH rc2 在 Windows/Python 3.13 两次真实启动、退出码 0、无残留进程；主环境未改，39 个共有包与生产现场版本一致，19 个反假绿测试通过。
- **Task 2 MCP 契约与 Guard 已通过独立复审**：MCPServer 2.x、30 工具完整 schema、真实 stdio initialize/tools/list/tools/call、写操作与逐参数目录边界均验证；76 项适配测试、33 项启动闸门测试、29 项原契约测试通过。相对路径越界和 `out_dir` 权限放宽均在真实模型调用前关闭。
- **Task 3 页图传输已通过独立评审**：真实 MCP 图像块、cap 与定位、93 项适配测试和 17 项自检通过。Task 4 必须先完成单通道预算、非连续省略和 server 接线，才能接真实模型；不得把协议层图像往返当成模型已经理解页图。
- **Task 4 两种模型路由已获真实多模态证据**：DeepSeek 与 GLM 都完成页图判读，109 项适配测试通过；大图超限时均按预置分支裁页眉。独立评审确认“代码路径可用”，但仅覆盖小规模、脚本化只读任务，不证明开放书籍任务中的自主性。
- **官方 wheel 的发行物可托管性不成立（2026-11-05 fix round 1 本轮复验）**：官方 exe 能 construct / start / start_session，但**第一个模型回合**以 `finish_reason=error` 结束，错误是 koffi 原生模块缺失，usage 为空（`evidence/official-runtime-reverify.json`）。当前真实能力证据仍来自同版本 npm 运行时；npm + 依赖树（700.8 MiB 表观 / 818.8 MiB 分配空间 / 686 包）不是交付路径。
- 证据：`_regress/agent-runs/bca-dsh-spike-001/evidence/`；实现与复审 ledger：`.superpowers/sdd/2026-11-05-bca-dsh-spike/progress.md`。
- 这些里程碑证明“可安装、可启动、环境可复现、MCP 契约与 Guard 可用、小规模多模态代码路径可运行”，不证明官方发行物可直接托管，也不证明开放书籍任务、完整沙盒或产品交付可用。
- **Task 5 写入／内容守恒／回滚：真实证据已取得，最终独立复审已覆盖**。真实模型 5 个会话在暂存副本完成写权限拒绝、越界拒绝、dry-run 不落盘、显式 5 文件快照、单块 style 写入、diff、重渲染、`compare_epub_text`（real_loss 0、5-gram 0、字符数相等）、回滚与 fresh-session 重复；独立磁盘/审计复核（`adapter/disk_verify.py`）**9 项**全通过（含 pre-rollback 5 文件与 `bca_actions.jsonl` 审计链）。`--reverify` 修正后只读输入、输出独立证据文件。**仍未关闭**：Agent 亲自改 footnote binding／asset 无合法无害工具（PARTIAL），回滚范围＝快照清单 5 文件。
- **Task 6 安全／生命周期／成本／隐私（2026-11-05，实测）+ fix round 1（同日，离线改准证据）**：
  - 越界写：真实模型对仓库文件、另一本 `_regress` 书、`D:/My_Library` 的 `snapshot` 写入全部被 `adapter/guard.py` 以 `path_out_of_bounds` 拒绝，同会话工作区内对照成功，零副作用；approval 通道零请求——**写入门的执行者是 BCA Guard，不是 DSH approval**。
  - 取消：SDK JSON-RPC 只路由 `initialize / session/prompt / session/resume / session/wait / session/working-directory / shutdown`，`session/cancel` 返回 `unknown method`；只能 `close()` 硬中止。**公开 SDK 无取消通道。** 硬关闭时 SDK 客户端收不到 result，但运行时的持久会话日志会在 dispose 时补写一条同 callId 的 `tool/result`（`isError=true`、`Error: [object Object]`、`turn/end=aborted/disposed`）——即"客户端未收到"不等于"没有记录"，且错误序列化不可读。中间态留下 8 个 PNG（11.7 MB，其中 1 个截断），无残留进程，书籍 hash 未变。
  - 恢复：按 id 恢复 Task 5 写会话成功，`popo_update(dry_run=true)` 未产生重复语义写入；历史恢复的证据是模型答出不在 prompt 内的 Task 5 快照 id（且未调用 snapshot 工具）。
  - 成本（实测）：npm 运行时树 734,842,810 B／62,523 文件／686 包；官方 `runtime-bin` exe 273,157,120 B 且 Windows 不可用；启动 4.1–5.6 s（单次采样、会波动，来源逐项见 `cost.json.startup_metering`）；`adapter/*.py` 3,097 行 / `scripts/*.py` 6,394 行（以 `cost.json` 动态统计为准）。
  - 隐私：两套 profile 组合树 dump 显示**上传 contributor 关闭**（`session-log-deepseek.enabled=false`）、OTel DISABLED、沙盒 `read-only`/`workspace-write`、只出现 key 名；证据密钥扫描 0 命中。写 profile 在 fix round 1 追加关闭 `jobs/tool-jobs/subagent*/tool-subagent*/mcp-resources/skill`（共 30 条 disabled）并通过真实启动复验（0 模型回合）；只读 profile 仍开启这些面，登记为未测面。**本地 session 持久化仍开启**（`home/sessions/**` 含书内文字，页图以 attachments 对象留存），它正是复核取消/恢复证据的来源。`AGENTS.md` 注入量按解码文本计：**整块 3,387 字符**，其中仓库 `AGENTS.md` 正文 **3,083 字符**（与文件长度相同；旧写的 3,818 是 JSON 转义长度，3,102 是"正文 + 闭合包装"。两处都已改）。**未做网络抓包**，不能据此声称数据不出机。
  - 裁决索引：`_regress/agent-runs/bca-dsh-spike-001/evidence/final-matrix.json`；总结：`_regress/agent-runs/bca-dsh-spike-001/REPORT.md`。
- **Task 6 fix round 2（2026-11-05，离线）**：`--reverify` 的输入/输出分离与输入 hash 保护补齐到 lifecycle／guard（默认输出 `lifecycle-case-reverified.json`／`guard-bounds-reverified.json`，输出==输入直接拒绝）；lifecycle 的复核改为**真读**持久会话日志、PNG 完整/截断与书籍 hash（新增断言 `live_reads_match_record`，不匹配时不回写并判 FAIL）；`cancel_dispose_result_recorded` 在"日志空/半行"时改判 BLOCKED（原为 fail-open PASS）；backfill 改为 `--apply` 显式写入、同输入幂等、写完即重算断言；`recomputed.at` 仅在内容变化时更新；官方复验证据字段改为 `stages_reached`／`blocking_stage`／`usable`。`adapter/tests` 269 项（fix round 3 后为 278 项）、主契约 33 项全绿。**仍未关闭**：网络出站未测、取消后中间态无清理、声明式 PARTIAL、只读 profile 派生面未测。
- **Task 6 fix round 3（2026-11-05，离线）**：`recompute_evidence.py` 的幂等问题修好——`recheck_wire` 在测量行未变时沿用旧 `rechecked_at`，`stamp()` 先剔除 `*_at` 时钟字段再算 `payload_sha256`，因此**连续两次运行产出字节相同的 `readonly-*.json`**，`recomputed.at` 不再每次前进（本轮实测两次 sha 一致）。同时：三处 `--reverify` 输出统一 `reverified_from`（含 write-case）、主证据的 legacy `reverified: true` 补 `reverified_note` 指向独立复核输出、`provenance.dump_generated_by` 改为 `scripts/dump_profiles.py`、官方复验证据分开列 `measured_fields`／`migrated_fields`（`run_at` 如实为 null：该次运行没有留下可引用的绝对时间）。**仍未关闭**：网络出站未测、取消后中间态无清理、声明式 PARTIAL、只读 profile 派生面未测。
- **独立终审（2026-11-05）**：Task 6 fix round 3 获 **Approved（0 Important、4 Minor）**。证据链可用于支撑退出当前 rc2 直接产品化的建议，不代表正式采用或产品验收通过；`rechecked_at`/`recomputed.at` 现在表示测量行／payload 最后变化时间，不是“上次复核时间”。
- **Spike 结论（建议，非采用决定）**：当前 rc2 **不作为产品 Agent 宿主直接接入**——官方发行物在 Windows 上无法完成回合（本轮复验），SDK 无取消且 dispose 错误不可读，网络与凭据边界不可测。建议退出 rc2 直接产品化，保留 BCA 工具与 MCP／宿主中立接口，后续另评宿主或等 DSH 发布可用版本；不要求 fork。是否正式采用／退出由开发者阅读实测后决定，本 ADR 状态不变。

## Context

### 当前基础

- Books Converter 已有成熟转换管线和 30 个 BCA 领域工具，工具具备结构化 JSON、dry-run、证据、审计、快照和回滚等能力。
- `bca_agent` v0 是 5 类固定策略的半自动执行器，不是自主 Agent。新增 high 脚注绑定仍是确定性规则，近期真书修复由开发端 coding Agent 直接调用工具完成。
- 当前真正未完成的是自主巡检／决策／验收的产品闭环，以及配套的权限、进度、取消、模型接入、GUI 和打包。
- 开发端泛化循环仍然必要：真实书持续暴露影印页、跨页连续性、脚注等领域问题，这些问题与 Agent 内核选型无关。

### 需要避免的浪费

如果自行扩张 v0，需要重复建设：模型协议与厂商目录、流式工具调用、会话与压缩、重试、权限与审批、事件通知、插件生命周期、外部工具协议、UI 集成和跨平台运行时。这些大多不是 Books Converter 的领域壁垒。

### 功能需求

- 在单书工作区内，让多模态 Agent 调用现有 BCA 工具，完成“巡检 → 取证 → 决策 → 修复 → 自验 → 交付／升级”。
- 支持页图输入、结构化工具调用、长任务会话、事件进度、取消／恢复、人工审批和审计。
- 保留现有 Python 管线、BCA 工具及 Tauri GUI，不重写成另一种语言的一套产品。
- 用户可配置自己的模型端点和密钥；至少覆盖 DeepSeek 与一个 OpenAI 兼容多模态端点，再按实际用户需要扩展。

### 非功能需求

- **质量与内容安全**：内容守恒、证据修复、失败不动作、可回滚是产品硬约束，不依赖提示词或宿主自觉。
- **权限与隐私**：单书最小写权限；仓库、书库、gold 和其他书只读；凭据不进入日志；模型上传行为必须显式审查。
- **可维护性**：优先复用通用运行时；自研代码集中在书籍领域、验收和宿主集成。
- **可逆性**：先适配器和小验证，不一次性绑定；宿主可替换，BCA 工具契约不被宿主劫持。
- **Windows／桌面可交付**：与当前 Windows x64、Python 3.10+、Tauri 形态兼容，记录运行时体积与打包成本。
- **成本**：避免“调研所有厂商”的无边界工作；复用目录，按真实支持矩阵做兼容性测试。

## Decision（提议）

采用“**DSH 作为候选通用 Agent 宿主，BCA 作为独立领域能力层**”的验证路线：

```text
Tauri GUI / Python 应用编排
        │
        ├── 现有转换管线（不变）
        │
        └── DSH Python SDK（候选，进程外 JSON-RPC）
                │
                ├── DSH 通用能力：Loop / Session / Compaction / Retry
                ├── 模型适配：DeepSeek / pi-ai 目录 / 自定义 OpenAI 兼容路由
                ├── 权限、审批、事件与通知（按 BCA 策略组合）
                │
                └── BCA 领域层（我们拥有）
                      ├── MCP / 薄适配器 → 现有 bca.registry 与 30 工具
                      ├── skills / playbooks / 类问题策略
                      ├── 硬性写入守卫、内容守恒、快照、审计、回滚
                      └── 默认验收门禁与交付报告
```

### 边界

- **优先复用**：Agent Loop、会话日志、上下文压缩、模型协议／目录、工具注册、MCP、审批、事件和 SDK 生命周期。
- **继续自研**：书籍真值层级、检查项、修复策略、内容守恒、跨格式一致性、FIXLOG／回归、默认质量门、用户交付语义。
- **硬性不变量留在 BCA 工具和产品层**。DSH 的审批或 Loop hook 可作第二道门，不能取代 `popo_*`、渲染和验收工具自身的安全约束。
- `bca_agent` v0 暂留作已有测试与策略参考，不删除、不继续堆通用基础设施。
- 通过 MCP／薄适配器暴露现有 Python 工具，避免把 30 个工具逐个重写成 TypeScript；是否采用原生 DSH 插件，由验证结果决定。

## Alternatives Considered

### A. 继续自研 `bca_agent` 通用 Loop

**优点**：完全控制，无外部预览版依赖，现有 v0 护栏可保留。

**代价**：大量时间消耗在协议、会话、权限、事件、打包等通用设施；厂商差异和运行时维护长期由本项目承担；当前团队更希望把精力用于书籍质量。

**结论**：不推荐作为默认路线。若 DSH 验证失败，可退回到“只实现 BCA 必需最小集”的窄方案，而不是预先造完整框架。

### B. 嵌入 DSH，通过 Python SDK + MCP／插件复用（本提议）

**优点**：与当前 Python／Windows 形态兼容；通用运行时和模型生态可复用；BCA 工具保持独立；可用 profile／patch 组合能力，避免 fork。

**代价**：引入新的进程外运行时与升级约束；DSH 仍是开发者预览；安全与隐私不能照搬默认配置。

**结论**：优先做最小真实任务验证，不预先承诺正式采用。

### C. 只提供 MCP + skills，让用户自己的通用 Agent 修书

**优点**：产品集成最少，工具可直接复用，适合高级用户和开发期。

**代价**：普通用户仍需安装、配置并理解外部 Agent；进度、权限、验收、回滚和 GUI 体验不受我们控制，不满足“Books Converter 开箱即用”的目标。

**结论**：可作为以后可选部署形态和当前开发方式，不作为唯一产品形态。

### D. 采用另一家托管 Agent SDK／框架后自行补齐其余产品层

**优点**：某些 SDK 的模型调用或工作流抽象可能更简单。

**代价**：仍需解决本地工具、长任务、权限、桌面打包和多模型兼容；可能引入新的厂商锁定。当前没有证据表明其综合成本低于 DSH。

**结论**：暂不展开平行大调研；若 DSH spike 暴露硬性不适配，再以同一验收清单比较候选，避免无休止选型。

## Evidence from official DSH sources

以下来自 2026-11-05 对官方仓库文档的只读调研，不是本项目的运行验证：

- DSH 采用 Cordis 插件组合，Loop、工具注册、会话、模型适配均可替换；提供 `web`、`headless`、`sdk`、`sdk-minimal`、`acp` 等 profile。
- Python SDK 通过进程外 JSON-RPC 启动随 wheel 提供的 `dsh` 运行时；Windows x64 受支持，正常 SDK 运行不要求用户另装 Node.js。
- `llm-pi-ai` 可从目录提供端点、协议和模型默认值，也支持手工声明 OpenAI 兼容网关；因此“逐个调研所有国内外厂商”不应成为 BCA 的自研前置任务。
- MCP 可将外部服务器工具暴露为原生工具；事件、审批、用户问题和权限 preset 有现成扩展面。
- 官方明确标注 **Developer Preview**，未来会有破坏性变更；复用不等于无升级成本。
- 官方 sandbox 文档明确：其策略词汇只覆盖文件效果，不覆盖网络、进程、syscall、设备或凭据限制；Windows ACL 后端的 enforcement 为 **partial**。因此 DSH 不能直接证明 BCA 产品沙盒合格。
- `sdk-minimal` 默认 `danger-full-access`，不能直接作为 BCA 产品权限方案。
- 官方 Python SDK 文档还说明，最小 profile 的 DeepSeek session-log contributor 默认上传未接受的日志事件，且可配置关闭。BCA 必须把数据上传、遥测和日志保留列入显式配置与测试，不能把“本地运行时”误当成“数据不出机”。

## Consequences

### Positive

- 通用基础设施由成熟项目持续维护，本项目把研发集中在书籍结构、质量和验收。
- 不需要先编写一套厂商协议／端点数据库；只维护实际支持矩阵和契约测试。
- BCA 工具与宿主解耦，可同时服务产品内 Agent、开发端 coding Agent 和将来的外部 MCP 用户。
- 小验证失败只损失适配器和测试成本，不损害现有管线与工具资产。

### Negative

- DSH 预览版的 API、profile、插件和行为可能变化，需要锁版本、契约测试和受控升级，不能盲目跟随 latest。
- 新增运行时会影响安装包体积、启动时间、故障诊断和安全审计，需要实测。
- DSH 通用权限不等于 BCA 的威胁模型；Windows partial enforcement、网络／凭据边界和第三方插件可信度仍是我们的责任。
- 多模态工具结果、不同厂商的工具调用／推理回放、长书上下文和取消语义仍需真实验证，不能从“支持”推导“适合本书”。

### Neutral

- `bca_agent` v0 不再承担“未来唯一内核”的预期，但其固定策略、测试和护栏仍可复用。
- 开发端泛化循环与产品运行时成为两条明确轨道：前者持续提高领域能力，后者验证如何把这些能力安全交给最终用户。

## Proposed spike and acceptance criteria

在 `_regress` 新建一次性验证区，不改产品管线、不接入正式 GUI、不覆盖任何现有产物。

1. 用官方 Python SDK 启动完整 `sdk` 或自定义 BCA profile，确认 Windows 启动、关闭和事件流；不使用默认 `sdk-minimal` 的无限权限作为产品方案。
2. 通过薄 MCP 适配器调用现有 BCA 工具目录，验证 schema、错误返回、大结果限制和审计。
3. 在一个暂存书副本上完成：结构读取 → 页图读取 → 脚注／伪文字只读检查 → 形成修复计划；模型必须实际收到并利用页图，而非只读路径文本。
4. 验证 dry-run 不落盘、写前快照、一次可解释的小修改、重渲染、内容比对和回滚；全部发生在暂存副本。
5. 验证进度通知、长任务取消、会话恢复、重复运行不重复修改，以及失败时升级而不是乱动作。
6. 至少跑通 DeepSeek 官方路由与一个 OpenAI 兼容多模态路由；记录端点／模型能力差异，不追求穷尽所有厂商。
7. 做越界测试：写仓库／其他书／用户库必须失败；检查网络、环境变量、日志和 session-log contributor 配置，明确哪些防护由 DSH 提供、哪些仍需容器或其他机制。
8. 记录启动耗时、运行时体积、模型调用次数、Token、人工介入和故障清单。

### 通过条件

- 上述真实任务闭环可运行，页图与工具调用不是降级模拟；
- 无未授权写入、无内容丢失、修改可回滚、事件可观察；
- 权限与隐私缺口有明确可实施的补齐方案；
- 适配代码和运维成本明显低于自研同等通用能力。

### 退出条件

- 需要 fork DSH 或重写大量内部 Loop 才能满足基本任务；
- Windows 或多模态工具链无法形成可靠闭环；
- 权限／隐私无法满足底线，或补齐成本抵消复用价值；
- 升级与打包成本明显高于收益。

退出时保留 BCA 工具和 MCP 适配资产，把失败证据写回本 ADR，再决定窄自研或其他宿主。

## Maintenance policy if accepted later

- 锁定 DSH 与插件的精确版本，维护一份 BCA profile 和运行时契约测试；升级是显式任务，不自动跟随 latest。
- 每次升级先跑适配器、模型路由、图像、权限、回滚和一本书的真实回归，再替换交付运行时。
- 第三方插件默认不信任，逐个审查来源、权限、构建脚本和数据流；不因为“插件生态丰富”降低准入标准。
- BCA 的质量门禁、文档与 FIXLOG 不因宿主更换而省略。

## References

- [DSH 官方仓库与开发者预览声明](https://github.com/deepseek-ai/deepseek-harness)
- [DSH 架构：插件、profile、Loop、扩展点与桌面形态](https://github.com/deepseek-ai/deepseek-harness/blob/master/docs/architecture.md)
- [DSH Python SDK](https://github.com/deepseek-ai/deepseek-harness/blob/master/python/sdk/README.md)
- [DSH Python SDK 指南：Windows、最小 profile 与权限注意](https://github.com/deepseek-ai/deepseek-harness/blob/master/docs/user/guide/python-sdk.md)
- [DSH pi-ai 多提供方适配器](https://github.com/deepseek-ai/deepseek-harness/blob/master/packages/llm/llm-pi-ai/README.zh.md)
- [DSH MCP 能力](https://github.com/deepseek-ai/deepseek-harness/blob/master/packages/mcp/README.md)
- [DSH sandbox 契约与已知限制](https://github.com/deepseek-ai/deepseek-harness/blob/master/packages/sandbox/sandbox/README.md)
- [DSH 人机协作、审批与权限 preset](https://github.com/deepseek-ai/deepseek-harness/blob/master/packages/interaction/README.md)
