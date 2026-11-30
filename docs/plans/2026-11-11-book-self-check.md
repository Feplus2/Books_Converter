# 单书只读自验入口提议

状态为 Accepted，2026-11-11。用户在本聊天明确批准“批准该只读扩展，继续实施”。来自 Astra 实施指引第2项的核查。当前事实与运行位置由根 [HANDOFF](../../HANDOFF.md) 维护。

`verify` 在 `_verify` 中先读取两份 `exam.run_all` 报告，再执行 `_quality_gate`。两本试跑书没有开发金标，也没有这两份报告，因此当前 MCP 调用无法到达领域质量门。实际失败已由盘点探针保存。本轮只读源码核查确认同一路径。

建议给现有 `diagnose` 添加两个可选参数。`include_quality_gate` 默认为 false，显式设为 true 时复用 `_evidence_index` 与 `_quality_gate`。`domain_evidence` 复用 `verify` 的同一页图证据契约，只允许在请求领域门时传入。返回增加 `quality_gate`，包含已有的 status、issues、unresolved、accepted_exceptions。取证规则、文件隔离和只读性沿用当前实现。

这使 BCA 能从一个新书上下文中读取真实领域未决，并通过已有工具按原页处理。诊断结果保留 `pass`、`fail`、`pending_evidence` 的区别。全书判断仍须同时读取格式覆盖、实际 EPUB nav/章首、内容守恒以及普通正文抽查。`verify` 的 exam 比较入口和返回值继续按原契约运行。

只增加 MCP 可调用的质量门入口能直接复用当前工具、页图与审计。增加第31个工具会重复只读诊断能力。另在 `verify` 新增无 exam 模式则须定义新的 accepted 含义和兼容语义，实施范围更大。此提议选择第一种做法。

验证包含默认诊断行为的兼容、显式领域门成功执行、缺证据保持 pending、错页／错哈希拒绝、非法参数、检查异常的明确失败，以及书籍文件前后哈希相同。在旧缺注、恢复版和两本普通草稿上真实调用，另将格式覆盖结果与领域门分项读回。所有产品代码变化走仓库强制链与真书回归。

批准后实施改动预计限于 `bca/diagnose_tools.py`、对应测试和长期工具文档。通用单书工作流可先由隔离实验 prompt 执行，得到两书证据后再决定默认产品编排。
