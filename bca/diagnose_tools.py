"""BCA 诊断/验收层：diagnose（判卷器体检）与 verify（改前/改后验收）两个独立工具。

为什么保持两个工具（第 5 场工具治理审计结论）：两者输入与生命周期不同——
- diagnose 扫当前 workdir 产物出 findings（无输入文件，可随时跑）；
- verify 对比两份已存在的 exam.run_all 报告（before/after 文件，改完才跑）。
参数零重叠、返回契约完全不同，合成 action 分派只是硬塞 union 参数、让契约变糊；
质量优先，故不合并（详见 bca/README.md「工具治理」与第 5 场 REPORT）。

diagnose：复用 exam.prop_checks 的"无金标体检"（标记泄漏/跨页重复/页眉泄漏/EPUB 残留），
并补一份全局健康摘要（页覆盖、块型分布、低文本页、目录条目数、PDF 页数），帮 BCA 判断
"草稿可不可修"。source_text_policy 由 bca/policy.py 统一解析（工具参数 > 环境变量
BCA_SOURCE_TEXT_POLICY > 会话文件 <run_dir>/bca_session.json > 默认 conservative），
返回 policy/policy_source/policy_note；本轮 findings 仍只含加工损伤/结构类，源字错识别
留待后续场次（写闸门见 mutate_tools.popo_update 的 source_text_correction）。

verify：复用 exam.compare 的严格裁决（不许变坏/不许新增嫌疑/召回不许退），
把"改前 vs 改后"两份 exam 报告变成 ACCEPT/REJECT。

失败方向 = 不动作：判卷器不可用、报告缺失时返回 ok=false / needs_human，不假装通过。
"""

from __future__ import annotations

from pathlib import Path

from .context import BcaError, read_json
from .policy import POLICY_CHOICES, POLICY_NOTES, resolve_source_text_policy
from .registry import tool

_CATEGORY_BY_CHECK = {
    "marker_leak": "加工损伤",
    "cross_page_dup": "加工损伤",
    "header_leak": "结构",
    "epub_residue": "加工损伤",
}
_ACTION_BY_CHECK = {
    "marker_leak": "fix",
    "cross_page_dup": "fix",
    "header_leak": "fix",
    "epub_residue": "fix",
}
_SEVERITY_BY_CHECK = {
    "marker_leak": "medium",
    "cross_page_dup": "medium",
    "header_leak": "medium",
    "epub_residue": "medium",
}


def _load_prop_checks():
    try:
        from exam.prop_checks import run_checks
    except Exception:  # noqa: BLE001 —— 判卷器不可用是可预期状态
        return None
    return run_checks


def _load_compare():
    try:
        from exam.compare import compare
    except Exception:  # noqa: BLE001
        return None
    return compare


def _pdf_page_count(ctx):
    """PDF 页数（拿不到返回 None，不阻塞体检）。"""
    try:
        import fitz
    except Exception:  # noqa: BLE001
        return None
    try:
        with fitz.open(str(ctx.ensure_pdf())) as doc:
            return doc.page_count
    except Exception:  # noqa: BLE001
        return None


def _block_page(block):
    page = block.get("page")
    if isinstance(page, bool) or not isinstance(page, int):
        return None
    return page


def _global_summary(ctx, blocks, structure):
    """全局健康摘要：草稿可不可信，BCA 靠它做修 vs 重建决策。"""
    pages = [p for p in (_block_page(b) for b in blocks if isinstance(b, dict)) if p]
    type_counts = {}
    for b in blocks:
        if not isinstance(b, dict):
            continue
        key = b.get("type") or "?"
        type_counts[key] = type_counts.get(key, 0) + 1

    page_chars = {}
    for b in blocks:
        if not isinstance(b, dict):
            continue
        page = _block_page(b)
        if page is None:
            continue
        text = b.get("content")
        if isinstance(text, str):
            page_chars[page] = page_chars.get(page, 0) + len(text)

    low_text_pages = sorted(p for p, n in page_chars.items() if n < 20)[:20]

    content_list_blocks = None
    content_list_pages = None
    pages_without_popo = []
    try:
        stage1 = ctx.discover_stage1()
        items = stage1.get("content_list") or []
        content_list_blocks = len(items)
        s1_pages = set()
        for item in items:
            idx = item.get("page_idx")
            if isinstance(idx, int) and not isinstance(idx, bool) and idx >= 0:
                s1_pages.add(idx + 1)
        content_list_pages = len(s1_pages)
        pages_without_popo = sorted(s1_pages - set(pages))[:30]
    except BcaError:
        pass

    toc = structure.get("toc_entries") or []
    titles = [
        b for b in blocks
        if isinstance(b, dict) and b.get("type") == "title"
        and isinstance(b.get("level"), int) and b.get("level") > 0
    ]
    null_pages = sum(
        1 for e in toc
        if isinstance(e, dict) and e.get("page") is None
    )
    return {
        "engine": structure.get("engine"),
        "pdf_pages": _pdf_page_count(ctx),
        "content_list_blocks": content_list_blocks,
        "content_list_pages": content_list_pages,
        "popo_blocks": len(blocks),
        "popo_pages": len(set(pages)),
        "pages_without_popo_blocks": pages_without_popo,
        "block_type_counts": type_counts,
        "title_blocks_with_level": len(titles),
        "toc_entries": len(toc),
        "toc_entries_page_null": null_pages,
        "low_text_pages": low_text_pages,
        "note": "page coverage / low_text 为线索，不是裁决；需结合页面图像复核",
    }


def _diagnose(ctx, params):
    # 三档解析统一走 bca/policy.py（非法值 BcaError；不静默降级）
    policy, policy_source = resolve_source_text_policy(ctx, params)
    include_global = params.get("include_global", True)
    if not isinstance(include_global, bool):
        raise BcaError("include_global 必须是 bool（true/false），收到 {!r}".format(
            include_global))

    blocks = ctx.popo_blocks
    structure = ctx.structure
    findings = []
    warning = None
    run_checks = _load_prop_checks()
    if run_checks is None:
        warning = "exam.prop_checks 不可用（需要在仓库根目录运行），只返回全局摘要"
    else:
        report = run_checks(str(ctx.workdir))
        if isinstance(report, dict) and report.get("error"):
            warning = "判卷器体检出错：{}".format(report["error"])
        else:
            for raw in (report or {}).get("findings") or []:
                if not isinstance(raw, dict):
                    continue
                item = dict(raw)
                check = item.get("check")
                item["category"] = _CATEGORY_BY_CHECK.get(check, "未知")
                item["severity"] = _SEVERITY_BY_CHECK.get(check, "low")
                item["action"] = _ACTION_BY_CHECK.get(check, "flag")
                item["evidence_source"] = "产物（popo_blocks/epub）"
                findings.append(item)

    counts = {}
    for finding in findings:
        key = finding.get("check") or "?"
        counts[key] = counts.get(key, 0) + 1

    payload = {
        "source_text_policy": policy,
        "policy_source": policy_source,
        "policy_note": POLICY_NOTES[policy],
        "counts": counts,
        "total": len(findings),
        "findings": findings,
        "warning": warning,
    }
    if include_global:
        payload["global"] = _global_summary(ctx, blocks, structure)
    return payload


def _resolve_report_path(ctx, raw, default_name):
    if not raw:
        return ctx.run_dir / default_name
    path = Path(raw)
    if path.is_absolute():
        return path
    candidate = ctx.run_dir / path
    if candidate.is_file():
        return candidate
    return Path.cwd() / path


def _verify(ctx, params):
    compare_fn = _load_compare()
    if compare_fn is None:
        raise BcaError("exam.compare 不可用（需要在仓库根目录运行），无法验收")
    before_path = _resolve_report_path(ctx, params.get("before"), "report_before.json")
    after_path = _resolve_report_path(ctx, params.get("after"), "report_after.json")
    for label, path in (("before", before_path), ("after", after_path)):
        if not path.is_file():
            raise BcaError("{} 报告不存在：{}（先跑 exam.run_all）".format(label, path))
    before = read_json(before_path)
    after = read_json(after_path)
    if not isinstance(before, dict) or not isinstance(after, dict):
        raise BcaError("exam 报告顶层必须是 JSON 对象")

    result = compare_fn(before, after)
    accepted = (
        result.get("verdict") in ("IMPROVED", "NO_CHANGE")
        and not result.get("toc_broken")
        and not result.get("prop_new")
        and not result.get("recall_pages_regressed")
    )
    reasons = list(result.get("reasons") or [])
    if accepted and params.get("require_fixed", True):
        if not (result.get("toc_fixed") or result.get("prop_resolved")):
            accepted = False
            reasons.append("no fixed item and no resolved finding (NO_CHANGE is not acceptance)")
    payload = {
        "accepted": accepted,
        "before": str(before_path),
        "after": str(after_path),
        "acceptance_reasons": reasons,
    }
    payload.update(result)
    return payload

# ---------------------------------------------------------------------------
# 工具：diagnose（判卷器体检）
# ---------------------------------------------------------------------------

@tool(
    name="diagnose",
    summary="判卷器体检：扫当前产物输出结构化 findings（带分类/建议动作）+ 全局健康摘要",
    params={
        "source_text_policy": {
            "type": "str",
            "default": "conservative",
            "enum": list(POLICY_CHOICES),
            "desc": "源字错更正力度（silent/conservative/aggressive）；优先级 参数 > "
                    "环境变量 BCA_SOURCE_TEXT_POLICY > 会话 bca_session.json > 默认 "
                    "conservative；非法值拒绝（GUI 开关后置）",
        },
        "include_global": {
            "type": "bool",
            "default": True,
            "desc": "是否返回全局健康摘要（页覆盖/块型/低文本页/目录条目）",
        },
    },
    returns={
        "source_text_policy": "str：本次生效档位（silent/conservative/aggressive）",
        "policy_source": "str：档位来源 param/env/session/default",
        "policy_note": "str：该档位的行为口径说明（三档各一条）",
        "findings": "list[{check, category, severity, action, page, block_id, snippet, reason}]",
        "counts": "dict[check -> int]",
        "total": "int：findings 总数",
        "global": "dict | null（include_global=true 时）",
        "warning": "str | null（判卷器不可用/出错时）",
    },
    tags=("diagnose", "read"),
)
def diagnose(ctx, params):
    return _diagnose(ctx, params)


# ---------------------------------------------------------------------------
# 工具：verify（改前/改后验收）
# ---------------------------------------------------------------------------

@tool(
    name="verify",
    summary="验收器：对比改前/改后两份 exam 报告，给 ACCEPT/REJECT（不许变坏/新增嫌疑/召回退步）",
    params={
        "before": {
            "type": "str",
            "desc": "改前 exam.run_all 报告路径；缺省 <run_dir>/report_before.json",
        },
        "after": {
            "type": "str",
            "desc": "改后 exam.run_all 报告路径；缺省 <run_dir>/report_after.json",
        },
        "require_fixed": {
            "type": "bool",
            "default": True,
            "desc": "是否要求至少修好一题/消除一条嫌疑（NO_CHANGE 不算通过）",
        },
    },
    returns={
        "accepted": "bool",
        "before": "str：改前报告路径",
        "after": "str：改后报告路径",
        "verdict": "IMPROVED | NO_CHANGE | REGRESSION",
        "toc_fixed/toc_broken/toc_still_fail/toc_missing": "list[str]",
        "prop_new/prop_resolved": "list[dict]",
        "recall_delta": "dict | null",
        "acceptance_reasons": "list[str]",
    },
    tags=("verify", "read"),
)
def verify(ctx, params):
    return _verify(ctx, params)

