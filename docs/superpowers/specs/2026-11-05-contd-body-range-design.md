# Popo 巡检的 body 渲染范围对齐设计

日期：2026-11-05

## 目的与边界

让 `contd_chain` 与 `paragraph_continuation` 的段落归属只反映真实 Popo 渲染范围，避免 body 外的目标被误判为同段或 `layout_normal`。这是既定 Goal 中的窄守卫，不新增 Agent 内核、协议、工具数量或 front/back 新渲染语义。

保留已经批准的 Popo 单遍块级模型、直接 asset／`source_id` 回退和缺图 `image_no_asset`。不恢复 `_contd_post_pass`，不修改 stage3 的旧引擎函数，不把全书改成正文或虚构总页数。

## 当前事实

- `stage3_epub._render_popo_body` 先按 `body_start/body_end` 切片，再计算 contd 目标、标题层级和段落。
- 总页数来自 Stage 1 `content_list` 的最大 `page_idx + 1`；`_body_range(structure, total_pages)` 还处理 front/back 与泛名 outline。
- 巡检目前把全书块送入同一模型，可能在目标超出正文时仍给出同段结论。
- `contd_chain` 另需全书块表识别目标是否真实存在；不能把范围外目标误报成“目标不存在”。

## 方案比较

### 方案 A：复用 `_body_range`，只把正文切片送入渲染模型（选定）

由共享 helper 计算总页数和范围。正文切片统一用于 contd_targets、标题层级回退、段落回看和资产判断。全书块表仅用于识别目标、生成候选及解释正文外上下文。

优点：与生产路径同源，front/back/outline 不另造一套页码语义。代价：必须显式处理范围外 owner 与 Stage 1 缺失，不能继续把“全书都能扫”当“全书都能渲染”。

### 方案 B：在巡检中自行解析 front/back

看似少一个 helper 调用，但会复制 `_body_range` 的 outline 和边界规则，未来可能与生产漂移。排除。

### 方案 C：保留全书 owner，只对正文外候选加警告

改动较小，却仍允许错误的同段/`layout_normal` 影响默认门禁，不能解决根因。排除。

**决定：方案 A。** 这是在用户已授权的自主开发循环和自动权限模式下，对既定计划所作的工程定案，不冒充用户另行批准了新架构或 ADR。

## 行为契约

| 输入 | 预期行为 |
|---|---|
| 正文内 direct contd / 合法 rule_join | 保留真实块级拼接；四元返回与资产语义不变 |
| contd 目标在 body 外 | 不把目标当 dangling；不给 body 内 owner，不声称同段 |
| 源在 body 外或跨 front/body/back | 不纳入 body 段落拼接；保留可解释的候选/范围信息，不虚构 front/back contd 语义 |
| 无目录或目录无词形证据 | 标题层级回退只使用 body 切片，不用全书标题替代 |
| Stage 1 缺失、总页数不可得 | `render_model` 明确不可用；owner 为空，owner 派生的正常同段结论不得出现 |
| Stage 1 文件存在但为空清单 | 与缺失分开，按真实 `_body_range` 结果处理，不用 popo 最大页补齐 |
| 渲染 helper 不可用 | 延续既有的少报与 review，不伪造渲染身份 |
| 非 Popo 引擎 | 不套用 Popo 的 body 模型，明确边界，不扩展到旧引擎第二遍合并 |

`contd_chain` 在模型不可用时仍可报目标不存在等 `dangling`，但不得凭猜决定 `blocked/unsupported`。`paragraph_continuation` 的 owner 派生判定必须降级为 review；独立的文本/版式信号不能因此改写成自动合并。

范围、模型名称与降级说明应出现在结果中，便于解释“为什么扫得到却判不了”。默认 `verify` 不得因为范围外没有 owner 而自动验收；已有 keep 也不能越权覆盖新证据。

## 测试与验收

先写公共失败测试，再改实现：

- body 外目标、body 外源、front/body/back 跨界，且与真实 `_render_popo_body` 对照；
- 无目录标题层级回退、泛名 outline 的页界规则、front/back 边界；
- Stage 1 缺失、空清单、非法 `page_idx`、非 Popo 引擎；
- direct asset、旧 source_id 回退与无资产图版；
- 既有 direct contd、rule_join、句末、表格和短标题负例。

真书复算 baci/defend/born/izuno，记录原候选变化与正文外信号；默认 verify 不能自动清除新 blocked。运行相关测试、根 AGENTS 强制链、QC 和真实 EPUB 亲读，再做独立评审。实验及派生证据仅在 `_regress`，用户书库只读，不 commit/push。

## 不做

- 不通过放宽 `layout_normal`、删除候选或改写真实页码来保持旧计数。
- 不把 Stage 1 缺失当作可安全推断总页数的普通情况。
- 不新增 front/back contd 修复策略、旧引擎合并策略、OCR 引擎或 Agent 宿主。

实施细节沿用 `docs/superpowers/plans/2026-11-05-bca-facsimile-contd-evidence-guards.md` 的 Task 8；本文件是执行前的边界确认，不是类问题收敛声明。
