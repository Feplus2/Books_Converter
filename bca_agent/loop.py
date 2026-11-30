"""BCA Loop v0：规则策略执行器（半自动闭环）。

不是自主 Agent：策略来自 bca_agent/strategies.py 的规则库；执行器负责
诊断 -> 取证 -> dry_run 预演 -> 写前快照 -> 应用 -> 重渲染 -> 刷新导出
-> 内容不丢不变量 -> 改后体检 -> 验收，并带预算/停止/升级/回滚与审计。

人工在 preview 阶段确认后再 apply=True 执行。

用法：
    from bca.context import BcaContext
    from bca_agent import run_case
    ctx = BcaContext(workdir, run_dir=...)
    case = {"case_id": "baci-p2", "kind": "insert_missing_stage1_title",
            "params": {"stage1_idx": 1907, "before_id": 1493, "page": 253},
            "render": True, "refresh_exports": True}
    preview = run_case(ctx, case, apply=False)
    applied = run_case(ctx, case, apply=True)
"""

from __future__ import annotations

import json
import time
from collections import Counter

from bca.context import BcaError
from bca.registry import TOOLS, call_tool

from .journal import Journal
from .strategies import get_strategy

DEFAULT_BUDGET = {"max_tool_calls": 40, "max_seconds": 900.0, "max_api_calls": 0}


class BudgetExceeded(Exception):
    pass


class Budget:
    def __init__(self, max_tool_calls=40, max_seconds=900.0, max_api_calls=0):
        self.max_tool_calls = int(max_tool_calls)
        self.max_seconds = float(max_seconds)
        self.max_api_calls = int(max_api_calls)
        self.started = time.time()
        self.tool_calls = 0
        self.api_calls = 0

    def tick(self):
        self.tool_calls += 1
        if self.tool_calls > self.max_tool_calls:
            raise BudgetExceeded("工具调用超预算：> {}".format(self.max_tool_calls))
        elapsed = time.time() - self.started
        if elapsed > self.max_seconds:
            raise BudgetExceeded(
                "耗时超预算：{:.1f}s > {:.0f}s".format(elapsed, self.max_seconds))

    def snapshot(self):
        return {
            "tool_calls": self.tool_calls,
            "max_tool_calls": self.max_tool_calls,
            "elapsed_s": round(time.time() - self.started, 3),
            "max_seconds": self.max_seconds,
            "api_calls": self.api_calls,
        }


def _finding_key(finding):
    # 注意：ids/check/snippet 才是嫌疑身份；file 是渲染产物名，重渲染分章可能变，
    # 不能因为章节文件重编号就把同一处残留当成"新增嫌疑"（第二场 P2 实测教训）。
    return (
        finding.get("check"),
        finding.get("kind"),
        finding.get("page"),
        finding.get("block_id"),
        (finding.get("snippet") or "")[:40],
    )


def _new_findings(before, after):
    before = [f for f in (before.get("findings") or []) if isinstance(f, dict)]
    after = [f for f in (after.get("findings") or []) if isinstance(f, dict)]
    remaining = Counter(_finding_key(f) for f in before)
    new = []
    for finding in after:
        key = _finding_key(finding)
        if remaining.get(key, 0) > 0:
            remaining[key] -= 1
        else:
            new.append(finding)
    return new


def _is_write(tool):
    spec = TOOLS.get(tool)
    return bool(spec and "write" in spec.tags)


def _call(ctx, journal, budget, tool, params, note=""):
    budget.tick()
    result = call_tool(tool, params, ctx)
    journal.write("tool_call", tool=tool, params=params,
                  ok=bool(result.get("ok")), error=result.get("error"), note=note)
    return result


def _finish(journal, result):
    out = {
        "case_id": result.get("case_id"),
        "kind": result.get("kind"),
        "status": result.get("status"),
        "journal": str(journal.path),
        "result": result,
    }
    out["products_stale"] = bool(result.get("products_stale"))
    out_path = journal.dir / (str(result.get("case_id")) + ".result.json")
    try:
        out_path.write_text(
            json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except OSError:
        pass
    journal.write("case_end", status=result.get("status"),
                  products_stale=out["products_stale"])
    return out


def _escalate(ctx, journal, result, reason, **extra):
    if result.get("rollback") is not None:
        result["products_stale"] = True
        reason += "；产物可能过期，须重渲后才能打包/交付"
    result.update(status="escalate", needs_human=True, reason=reason)
    result.update(extra)
    journal.write("escalate", reason=reason,
                  products_stale=bool(result.get("products_stale")))
    return _finish(journal, result)


def _rollback(ctx, journal, budget, snapshot, reason):
    journal.write("products_stale", snapshot=snapshot, reason=reason,
                  note="JSON 源回滚不代替产物重渲；失败产物不得打包/交付")
    if not snapshot:
        journal.write("rollback_skipped", reason=reason)
        return {"ok": False, "error": "rollback_skipped", "products_stale": True}
    try:
        budget.tick()
        result = call_tool(
            "snapshot", {"action": "rollback", "snapshot": snapshot, "dry_run": False}, ctx)
        result["products_stale"] = True
        journal.write("rollback", snapshot=snapshot, reason=reason,
                      ok=bool(result.get("ok")), error=result.get("error"),
                      products_stale=True)
        return result
    except BudgetExceeded:
        journal.write("rollback_budget_exceeded", snapshot=snapshot, reason=reason,
                      products_stale=True)
        return {"ok": False, "error": "rollback_budget_exceeded",
                "products_stale": True}


def run_case(ctx, case, apply=False):
    """跑一个 BCA 循环 case（preview 或 apply）。返回 JSON-able dict。"""
    case_id = str(case.get("case_id") or case.get("kind") or "case")
    kind = case.get("kind")
    journal = Journal(ctx.run_dir, case_id)
    budget = Budget(**(case.get("budget") or {}))
    journal.write("case_start", case=case, apply=apply, workdir=str(ctx.workdir))
    result = {
        "case_id": case_id,
        "kind": kind,
        "status": "unknown",
        "apply": bool(apply),
        "mutations": [],
        "rollback": None,
    }

    try:
        strategy = get_strategy(kind)
        if strategy is None:
            return _escalate(ctx, journal, result,
                             "没有匹配的策略：{}".format(kind))
        result["strategy"] = {"kind": strategy.kind,
                              "description": strategy.description}

        pre = _call(ctx, journal, budget, "diagnose",
                    {"source_text_policy": case.get("source_text_policy",
                                                   "conservative")},
                    note="改前体检")
        if not pre.get("ok"):
            return _escalate(ctx, journal, result,
                             "改前体检失败：{}".format(pre.get("error")))
        result["pre_diagnose"] = {"counts": pre.get("counts"),
                                  "total": pre.get("total")}

        detection = strategy.detect(ctx, case, pre)
        journal.write("detect", result=detection)
        status = detection.get("status")
        if status == "escalate":
            extra = {k: v for k, v in detection.items()
                     if k not in ("status", "reason", "evidence")}
            return _escalate(ctx, journal, result,
                             detection.get("reason", "策略判定需要升级"),
                             detection=detection, **extra)
        if status == "noop":
            result.update(status="no_op", reason=detection.get("reason"))
            result["budget"] = budget.snapshot()
            return _finish(journal, result)
        if status != "ready":
            return _escalate(ctx, journal, result,
                             "策略 detect 返回未知状态：{}".format(status))

        plan = strategy.plan(ctx, case, detection)
        if not plan:
            return _escalate(ctx, journal, result, "策略没有规划出任何工具调用")
        result["plan"] = plan

        previews = []
        for item in plan:
            tool = item["tool"]
            if tool not in TOOLS:
                return _escalate(ctx, journal, result,
                                 "规划调用未注册工具：{}".format(tool))
            params = dict(item.get("params") or {})
            if _is_write(tool):
                params["dry_run"] = True
            preview = _call(ctx, journal, budget, tool, params, note="dry_run 预演")
            previews.append({"tool": tool, "params": params,
                             "ok": bool(preview.get("ok")),
                             "error": preview.get("error")})
            if not preview.get("ok"):
                return _escalate(
                    ctx, journal, result,
                    "预演失败：{}：{}".format(tool, preview.get("error")),
                    previews=previews)
        result["previews"] = previews

        if not apply:
            result.update(status="preview_ready", needs_human=False,
                          reason="预演通过；确认后以 apply=True 执行")
            result["budget"] = budget.snapshot()
            return _finish(journal, result)

        # 2026-11-01 工具合并（35→30）：backup 并入 snapshot(action="create")
        backup = _call(ctx, journal, budget, "snapshot",
                       {"action": "create",
                        "label": "agent-{}-before".format(case_id)},
                       note="BCA loop 写前快照")
        if not backup.get("ok"):
            return _escalate(ctx, journal, result,
                             "写前备份失败：{}".format(backup.get("error")))
        snapshot = backup.get("snapshot")
        result["backup"] = snapshot

        for item in plan:
            tool = item["tool"]
            params = dict(item.get("params") or {})
            if _is_write(tool):
                params["dry_run"] = False
            applied = _call(ctx, journal, budget, tool, params, note="apply")
            if not applied.get("ok"):
                rollback = _rollback(ctx, journal, budget, snapshot,
                                     "应用失败：{}".format(tool))
                result["rollback"] = rollback
                return _escalate(
                    ctx, journal, result,
                    "应用失败并已回滚：{}：{}".format(tool, applied.get("error")))
            result["mutations"].append({"tool": tool, "params": params, "ok": True})

        if snapshot:
            diff = _call(ctx, journal, budget, "snapshot",
                         {"action": "diff", "snapshot": snapshot},
                         note="改动 diff")
            if diff.get("ok"):
                result["diff"] = {"count": diff.get("count"),
                                  "truncated": diff.get("truncated"),
                                  "changes": diff.get("changes")}

        # 渲染 + 导出合并为一个工具 render_outputs（第 5 场工具治理）：
        # 一次调用固定「先 EPUB 后 md/tex」，顺手防 md/tex 过期。
        render_formats = []
        if case.get("render", True):
            render_formats.append("epub")
        if case.get("refresh_exports"):
            render_formats.extend(["md", "tex"])
        if render_formats and "render_outputs" in TOOLS:
            produced = _call(ctx, journal, budget, "render_outputs",
                             {"formats": render_formats, "dry_run": False},
                             note="重渲染/刷新 {}".format("/".join(render_formats)))
            if not produced.get("ok"):
                rollback = _rollback(ctx, journal, budget, snapshot,
                                     "render_outputs 失败")
                result["rollback"] = rollback
                return _escalate(
                    ctx, journal, result,
                    "重渲染/导出失败并已回滚：{}".format(produced.get("error")))
            epub_out = produced.get("epub") or {}
            result["render"] = {
                "formats": render_formats,
                "epub_path": epub_out.get("epub_path"),
                "bytes": epub_out.get("bytes"),
            }
            result["exports"] = produced.get("produced")

        if case.get("content_check", True) and "compare_epub_text" in TOOLS:
            compare = _call(ctx, journal, budget, "compare_epub_text",
                            {"max_samples": 10}, note="内容不丢不变量")
            if compare.get("ok"):
                result["content_check"] = {
                    "content_preserved": compare.get("content_preserved"),
                    "real_loss": compare.get("real_loss"),
                    "chars_before": compare.get("chars_before"),
                    "chars_after": compare.get("chars_after"),
                }
                if compare.get("content_preserved") is False:
                    rollback = _rollback(ctx, journal, budget, snapshot,
                                         "内容不丢不变量失败")
                    result["rollback"] = rollback
                    return _escalate(
                        ctx, journal, result,
                        "内容不丢不变量失败（检出真实丢失），已回滚",
                        content_check=result.get("content_check"))

        if case.get("format_check", True) and "check_format_consistency" in TOOLS:
            present = [fmt for fmt in ("epub", "md", "tex")
                       if (ctx.workdir / fmt).is_dir()]
            if len(present) >= 2:
                cross = _call(ctx, journal, budget, "check_format_consistency",
                              {"formats": present}, note="三格式一致性")
                if cross.get("ok"):
                    detail = {}
                    raw_formats = cross.get("formats") or {}
                    for fmt in present:
                        item = raw_formats.get(fmt) or {}
                        detail[fmt] = {
                            "error": item.get("error"),
                            "missing_blocks_total": item.get("missing_blocks_total"),
                            "missing_titles_total": item.get("missing_titles_total"),
                        }
                    # v0 口径：只把"关键不一致"当回滚条件——脚注缺失、封面不一致、
                    # 某格式读失败。文本/标题覆盖率受各格式固有表示差异影响
                    # （front matter 英文页、TOC 行、表格渲图等），记入 detail 供 BCA
                    # 判断，不自动回滚（与判卷器"失败方向=不误杀"同构）。
                    foot = cross.get("footnotes") or {}
                    fn_missing = {}
                    for fmt in present:
                        item = foot.get(fmt)
                        fn_missing[fmt] = (item or {}).get("missing_total") \
                            if isinstance(item, dict) else None
                    cover_ok = (cross.get("cover") or {}).get("consistent", True)
                    errors = {fmt: detail[fmt].get("error") for fmt in present}
                    critical_problems = []
                    if not cover_ok:
                        critical_problems.append("cover_inconsistent")
                    if any(v is not None and v != 0 for v in fn_missing.values()):
                        critical_problems.append("footnote_missing:" + repr(fn_missing))
                    if any(errors.values()):
                        critical_problems.append("format_error:" + repr(errors))
                    result["format_check"] = {
                        "consistent": cross.get("consistent"),
                        "critical_ok": not critical_problems,
                        "critical_problems": critical_problems,
                        "formats": present,
                        "footnotes": foot,
                        "cover": cross.get("cover"),
                        "detail": detail,
                    }
                    if critical_problems:
                        rollback = _rollback(ctx, journal, budget, snapshot,
                                             "三格式关键不一致")
                        result["rollback"] = rollback
                        return _escalate(ctx, journal, result,
                                         "三格式关键一致性不变量失败（脚注/封面/读失败），已回滚",
                                         format_check=result.get("format_check"))
                else:
                    journal.write("format_check_error",
                                  error=cross.get("error"))
            else:
                journal.write("format_check_skipped", formats=present)

        post = _call(ctx, journal, budget, "diagnose",
                     {"source_text_policy": case.get("source_text_policy",
                                                    "conservative")},
                     note="改后体检")
        if not post.get("ok"):
            rollback = _rollback(ctx, journal, budget, snapshot, "改后体检失败")
            result["rollback"] = rollback
            return _escalate(ctx, journal, result,
                             "改后体检失败并已回滚：{}".format(post.get("error")))
        new = _new_findings(pre, post)
        result["post_diagnose"] = {"counts": post.get("counts"),
                                   "total": post.get("total")}
        result["new_findings"] = new
        if new:
            rollback = _rollback(ctx, journal, budget, snapshot, "出现新增嫌疑")
            result["rollback"] = rollback
            return _escalate(ctx, journal, result,
                             "改后体检出现新增嫌疑，已回滚", new_findings=new)

        if case.get("verify"):
            verified = _call(ctx, journal, budget, "verify",
                             case["verify"] or {}, note="改前改后验收")
            result["verify"] = {
                "ok": verified.get("ok"),
                "accepted": verified.get("accepted"),
                "verdict": verified.get("verdict"),
                "reason": verified.get("error"),
            }
            if not verified.get("ok"):
                return _escalate(ctx, journal, result,
                                 "验收工具失败：{}".format(verified.get("error")))
            if verified.get("accepted") is not True:
                return _escalate(
                    ctx, journal, result,
                    "验收未通过：verdict={}".format(verified.get("verdict")),
                    verify=result.get("verify"))

        result.update(status="applied", needs_human=False)
        result["budget"] = budget.snapshot()
        journal.write("applied", mutations=result["mutations"])
        return _finish(journal, result)

    except BudgetExceeded as exc:
        return _escalate(ctx, journal, result, "预算耗尽：{}".format(exc),
                         budget=budget.snapshot())
    except BcaError as exc:
        return _escalate(ctx, journal, result,
                         "BCA 可预期失败：{}".format(exc),
                         needs_human=bool(getattr(exc, "needs_human", False)))
    except Exception as exc:  # noqa: BLE001
        journal.write("internal_error",
                      error="{}: {}".format(type(exc).__name__, exc))
        result.update(status="error",
                      error="{}: {}".format(type(exc).__name__, exc))
        return _finish(journal, result)
