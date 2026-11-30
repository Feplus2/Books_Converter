# bca_agent/ — BCA Loop v0（半自动修书循环原型）

> 定位：这是「BCA 的骨架第一次站起来」，但**不是自主 Agent**。
> 它是规则策略库 + 执行器：把第一场实测出来的修书套路，变成可预演、可回滚、有预算、有升级边界的闭环。

## 为什么先做这个，而不是先接 LLM Agent 框架

- 方向文档 §5.5：BCA 的默认策略是「修草稿」，工具是手，工作流是套路；套路必须先被人工/规则跑通，
  才值得交给模型去调度。
- 第一场证明了工具可用、验收可判；第二场把它固化成循环，才能回答：BCA 什么时候该修、什么时候该停、
  什么时候该升级给用户。

## 闭环（每个 case 一次）

```
diagnose(改前) → strategy.detect(取证) → dry_run 预演
   → snapshot(action=create, 写前快照) → apply(工具) → snapshot(action=diff)
   → render_outputs(formats=[epub] 或 [epub,md,tex]，一次调用防 md/tex 过期)
   → compare_epub_text(内容不丢不变量) → check_format_consistency(三格式一致)
   → verify(exam 改前/改后验收，可选) → ACCEPT / snapshot(action=rollback)+ESCALATE
```

> 第 5 场工具治理后工具面 32→22（预算 ≈20 是参考线，质量优先）：本闭环里被合并/降级的旧名是
> diff_report/render_epub/refresh_exports/rollback/popo_unescape，已迁移到
> snapshot(action=diff|rollback)、render_outputs(formats=[...])、popo_update(op="unescape")；
> diagnose/verify/compare_epub_text/check_format_consistency 语义不同，按质量优先保持独立。
>
> 2026-11-01 工具合并 35→30：本闭环的写前快照从旧 backup 工具改为 snapshot(action="create")，
> 其余不变。

预算/停止/升级规则（v0 硬编码，可配置）：
- `max_tool_calls`（默认 40）、`max_seconds`（默认 900）、`max_api_calls=0`（本场零 API）；
- 任一不变量失败（预演失败/渲染失败/内容丢失/新增嫌疑/验收不过）→ 自动 `snapshot(action="rollback")` 到写前快照 + `escalate`；结果与 journal 标 `products_stale=true`，EPUB/MD/TeX 可能仍是应用后渲染版本，必须重渲后才能打包/交付（回滚不是二进制产品快照，含未渲染即失败的场景）；`_rollback` 返回 dict（ok/error/products_stale），无快照或超预算也明确失败，不再返回 None；journal 另有独立 `products_stale` 事件；
- 策略 detect 拿不准（PDF 文字层对不上、目录里找不到层级、块不存在）→ 不动作，直接 escalate；
- 所有事件写 `<run_dir>/agent/<case_id>.jsonl`，结果写 `<case_id>.result.json`。

## 当前策略库（v0）

| kind | 形态 | 动作 | 真实验证 |
|---|---|---|---|
| `text_title_promote` | 标题块掉级成 text/level<0（P1 形态） | PDF 文字层确证 → popo_update 晋升 title | P1（baci p251） |
| `insert_missing_stage1_title` | Stage1 有、Stage2 丢的标题块（P2 形态） | 目录层级 + PDF 确证 → popo_insert 原样插回 | P2（baci p253 引言） |
| `md_unescape` | MinerU 转义工件（P4 形态） | popo_update(op="unescape") 保守机械反转义（混排数学跳过） | P4（born） |
| `missing_in_epub` | 产物层内容缺失（P5 形态） | 只取证，不修复 → escalate（需源码修复） | P5（baci 前页脚注） |
| `footnote_high_confidence_bind` | 全书有未绑注号，且存在唯一 high/page_footnote 候选 | 分批取全量候选，截断即停；一次原子绑定；low/medium、多个 high、text 目标不动；旧文件有结构硬失效时附带 `rebuild_invalid`（仅移出失效行并归档，合法行/共享注/无号续注保留并标待证，无新增则 escalate 不写） | 历史 baci 121 / defend 114 / hanyu 88；章末守卫后新副本 baci 119 / defend 114（2026-11-05） |

high 是候选模型的置信等级，不保证所有版式语义。baci p50/51 曾把普通跨页页脚注误标 `chapter_end`；现已有章界证据守卫并经 fix1 scoped Approved：只有注节后的真实标题达到渲染章层才标 chapter_end，否则记 unresolved、不自动绑定。渲染层判据直接复用；unresolved 自身不产候选但仍参与竞争，默认 candidates 的更远目标至多 medium，endnote 可不给。既有 121 条中那两条正确旧映射保留，但新副本不再自动给出这两条 high，重建时须人工复核；这不是放开守卫的理由。

## 用法

```bash
# 1) 预演（不写盘）
.venv/Scripts/python.exe -c "from bca.context import BcaContext; from bca_agent import run_case; ..."
# 2) 确认后 apply=True 执行
```

示例 case：

```json
{
  "case_id": "baci-p2",
  "kind": "insert_missing_stage1_title",
  "params": {"stage1_idx": 1907, "before_id": 1493, "page": 253},
  "render": true,
  "refresh_exports": true
}
```

## 与真正 BCA 的距离（当前边界，2026-11-05）

- v0 的 detect/plan 是规则代码，不是模型推理；覆盖的形态只有已实测的几种；
- 没有自然语言任务理解、没有自主决定“查多深/修几轮”。唯一 high 脚注策略已在三本隔离真书复用，其他缺陷仍须逐类验证，不能据此宣称 Loop 已泛化；
- 预算、停止、升级、回滚、审计这些护栏是真实的，但近期真书修复主要由外层 coding Agent 直接调用 `bca/` 工具完成，并非本 Loop 自主完成；
- 当前优先沉淀缺陷类所需的检查、工具和策略，同时评估复用成熟 Agent 运行时；**不再默认把 v0 扩张成一套自研通用 Agent 内核**；
- 当前状态与选型进度见根 `HANDOFF.md`，不要在本文继续叠加场次式“下一步”。
