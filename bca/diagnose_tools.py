"""BCA 诊断/验收层：diagnose（判卷器体检）与 verify（改前/改后验收）两个独立工具。

为什么保持两个工具（第 5 场工具治理审计结论）：两者输入与生命周期不同——
- diagnose 扫当前 workdir 产物出 findings，可显式调用已有领域质量门；
- verify 对比两份已存在的 exam.run_all 报告（before/after 文件，改完才跑）。
领域门共用 domain_evidence，exam 比较仍由 verify 负责；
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

import math
import re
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
    include_quality_gate = params.get("include_quality_gate", False)
    if not isinstance(include_quality_gate, bool):
        raise BcaError("include_quality_gate 必须是 bool（true/false）")
    if "domain_evidence" in params and not include_quality_gate:
        raise BcaError("domain_evidence 需要 include_quality_gate=true")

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

    from .heading_attachments import heading_state
    for pending in heading_state(ctx)["pending"]:
        findings.append({"check": "heading_attachment_invalid", "category": "结构",
                         "severity": "high", "action": "flag", "status": "pending_evidence",
                         "reason": pending["reason"], "evidence_source": "显式标题归属契约"})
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
    if include_quality_gate:
        payload["quality_gate"] = _quality_gate(
            ctx, _evidence_index(ctx, params.get("domain_evidence")))
        source_issues = [issue for issue in payload["quality_gate"]["issues"]
                         if issue.get("kind") == "structure_source_block_unaccounted"]
        imprint_issues = _source_imprint_coverage(ctx)
        payload["source_imprint_coverage"] = {
            "status": payload["quality_gate"]["status"],
            "total": len(imprint_issues),
            "items": imprint_issues[:32],
            "items_truncated": len(imprint_issues) > 32,
        }
        payload["source_block_coverage"] = {
            "status": payload["quality_gate"]["status"],
            "total": len(source_issues),
            "items": source_issues[:32],
            "items_truncated": len(source_issues) > 32,
        }
        heading_leads = [issue for issue in payload["quality_gate"]["issues"]
                         if issue.get("kind") == "source_heading_lead_unaccounted"]
        payload["source_heading_lead_coverage"] = {
            "status": payload["quality_gate"]["status"],
            "total": len(heading_leads),
            "items": heading_leads[:32],
            "items_truncated": len(heading_leads) > 32,
        }
        cover_exclusions = _source_cover_exclusion_coverage(ctx)
        payload["source_cover_exclusion_coverage"] = {
            "status": payload["quality_gate"]["status"],
            "total": len(cover_exclusions),
            "items": cover_exclusions[:32],
            "items_truncated": len(cover_exclusions) > 32,
        }
        toc_exclusions = _source_toc_exclusion_coverage(ctx)
        payload["source_toc_exclusion_coverage"] = {
            "status": payload["quality_gate"]["status"],
            "total": len(toc_exclusions),
            "items": toc_exclusions[:32],
            "items_truncated": len(toc_exclusions) > 32,
        }
        index_ranges = _source_index_range_coverage(ctx)
        payload["source_index_range_coverage"] = {
            "status": payload["quality_gate"]["status"],
            "total": len(index_ranges),
            "items": index_ranges[:32],
            "items_truncated": len(index_ranges) > 32,
        }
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


# ---------------------------------------------------------------------------
# 三域质量门（Task 2）：footnote / contd / pseudo_text
# ---------------------------------------------------------------------------
#: 硬失败：binding 结构性错误，页图证据不能豁免（必须实际修数据）。
#: kind 来源与 footnote_tools._binding_structure_issues 共用一套判据。
_FOOTNOTE_HARD_FAIL_KINDS = (
    "binding_marker_block_missing",
    "binding_marker_container_invalid",
    "binding_note_block_missing",
    "binding_marker_not_in_block",
    "binding_note_not_note_like",
    "binding_note_not_renderable",
    "binding_note_number_mismatch",
    "marker_multi_target",
)


def _load_footnote_audit():
    try:
        from .footnote_tools import footnote_audit
    except Exception:  # noqa: BLE001 —— 依赖不可用 → 门禁 fail closed
        return None
    return footnote_audit


def _load_readability_scan():
    try:
        from .scan_tools import readability_scan
    except Exception:  # noqa: BLE001
        return None
    return readability_scan


#: 「无来源块区域」证据动作：处置图版记录里多出来的区域（空白书页/装饰边缘）。
#: 接受的是处置，不是把区域确认成合法图版。
NON_CONTENT_REGION = "non_content_region"

#: 千分位归一化页内 bbox 的上界（与 render_page / plate 记录同一口径）
PLATE_BBOX_LIMIT = 1000.0


def _evidence_kind_domain():
    from .evidence import DOMAIN_KINDS
    mapping = {}
    for domain, kinds in DOMAIN_KINDS.items():
        for kind in kinds:
            mapping.setdefault(kind, domain)
    return mapping


def _evidence_index(ctx, raw):
    """domain_evidence 归一：按 (kind, block_id) 建索引；非法条目直接拒绝。

    唯一允许不带块 id 的是 `action=non_content_region`（`block_id=None` 落键）：
    它只处置图版记录里没有来源块的多余区域，其他动作仍须精确块 id。
    """
    from .evidence import checked_page_evidence

    if raw is None:
        return {}
    if not isinstance(raw, list):
        raise BcaError("domain_evidence 必须是对象数组（收到 {!r}）".format(
            type(raw).__name__))
    kind_domain = _evidence_kind_domain()
    index = {}
    for position, item in enumerate(raw):
        if not isinstance(item, dict):
            raise BcaError("domain_evidence[{}] 必须是对象".format(position))
        kind = item.get("kind")
        kind = kind.strip() if isinstance(kind, str) else kind
        domain = kind_domain.get(kind)
        if domain is None:
            raise BcaError(
                "domain_evidence[{}].kind 非法: {!r}（可选 {}）".format(
                    position, item.get("kind"),
                    "/".join(sorted(kind_domain))))
        try:
            normalized = checked_page_evidence(ctx, dict(item, kind=kind), domain)
        except BcaError as exc:
            raise BcaError("domain_evidence[{}]: {}".format(position, exc),
                           needs_human=True)
        if not normalized.get("action"):
            raise BcaError(
                "domain_evidence[{}] 缺少 action（门禁按 action 判断处置）".format(
                    position))
        if kind == "continuation" and normalized["action"] != "continuation":
            raise BcaError(
                "domain_evidence[{}] 的 continuation 仅用于脚注未绑处置；"
                "续段 keep/merge/clear 必须使用 kind=contd".format(position))
        # 只有「无来源块区域」这一个动作本身不带块：它处置的是图版记录里没有
        # source_blocks 的多余区域，绑任何实际块 id 就是给正文块开豁免。
        # 其余动作仍按 (kind, block_id) 精确匹配，None 不是通配符。
        if normalized["action"] == NON_CONTENT_REGION:
            if kind != "pseudo_text":
                raise BcaError(
                    "domain_evidence[{}] 的 action={} 只用于 kind=pseudo_text 的"
                    "图版区域处置（收到 kind={!r}）".format(
                        position, NON_CONTENT_REGION, kind))
            if "block_id" in normalized:
                raise BcaError(
                    "domain_evidence[{}] 的 action={} 表示无来源块区域，"
                    "不得绑定实际 block_id（收到 {!r}）".format(
                        position, NON_CONTENT_REGION, normalized["block_id"]))
            if "bbox" not in normalized:
                raise BcaError(
                    "domain_evidence[{}] 的 action={} 必须携带与被处置记录相同的 "
                    "bbox（同页多区域只能逐条定向处置，页级证据不放行）".format(
                        position, NON_CONTENT_REGION))
        elif "block_id" not in normalized:
            raise BcaError(
                "domain_evidence[{}] 缺少 block_id（精确匹配需要）".format(position))
        index.setdefault((kind, normalized.get("block_id")), []).append(normalized)
    return index


def _issue(domain, kind, status, **fields):
    issue = {"domain": domain, "kind": kind, "status": status}
    for key, value in fields.items():
        if value is not None:
            issue[key] = value
    return issue


def _find_evidence(index, kind, block_id, *, note_block_id=None, actions=None,
                   expected_pages=None, accept=None, marker=None, target_block_id=None):
    """证据必须对齐块、动作、注文（若有）及明确页码；错页不得静默放行。

    `accept` 是可选附加过滤（目前只有区域处置用它按 bbox 定向到具体记录）：
    返回 False 的候选直接跳过，默认 None 时行为与原来完全一致。
    `marker` 仅在调用方要求同块多 marker 精确对齐时传入；缺省保持旧行为。
    `target_block_id` 由 contd_chain 调用方传入，防止同源证据串用别的续写目标。
    """
    expected = frozenset(expected_pages or ())
    mismatches = []
    for evidence in index.get((kind, block_id), ()):
        if note_block_id is not None \
                and evidence.get("note_block_id") != note_block_id:
            continue
        if target_block_id is not None \
                and evidence.get("target_block_id") != target_block_id:
            continue
        if actions is not None and evidence.get("action") not in actions:
            continue
        if accept is not None and not accept(evidence):
            continue
        if marker is not None and evidence.get("marker") != marker:
            continue
        if not expected or evidence.get("page") not in expected:
            mismatches.append({"block_id": block_id,
                               "declared_page": evidence.get("page")})
            continue
        return evidence, mismatches
    return None, mismatches


def _match_evidence(index, kind, block_id, fields, *, expected_pages,
                    note_block_id=None, actions=None, accept=None, marker=None,
                    target_block_id=None):
    evidence, mismatches = _find_evidence(
        index, kind, block_id, note_block_id=note_block_id,
        actions=actions, expected_pages=expected_pages, accept=accept, marker=marker,
        target_block_id=target_block_id)
    fields["expected_pages"] = sorted(expected_pages)
    if mismatches:
        fields.setdefault("evidence_page_mismatch", []).extend(mismatches)
    return evidence


def _contd_pages(page):
    if not isinstance(page, int) or isinstance(page, bool) or page <= 0:
        return set()
    return {candidate for candidate in (page - 1, page, page + 1)
            if candidate > 0}


def _footnote_page_gate(audit, index):
    """有注文无 marker 的页：已引用跨页注只提示；未引用注文逐条取证。"""
    details = audit.get("note_pages_without_markers")
    if details is None:
        return [_issue("footnote", "footnote_page_audit_unavailable", "fail",
                       detail="缺少逐注文页级审计（含空清单），不能按空域放行")], []
    if not isinstance(details, list):
        return [_issue("footnote", "footnote_page_audit_unavailable", "fail",
                       detail="逐注文页级审计格式非法")], []
    issues, exceptions = [], []
    cross_page_info = []
    for entry in details:
        if not isinstance(entry, dict):
            issues.append(_issue("footnote", "footnote_page_audit_unavailable", "fail",
                                 detail="页级注文记录不是对象"))
            continue
        page = entry.get("page")
        notes = entry.get("notes")
        if not isinstance(page, int) or isinstance(page, bool) or page <= 0 \
                or not isinstance(notes, list):
            issues.append(_issue("footnote", "footnote_page_audit_unavailable", "fail",
                                 detail="页级注文记录缺合法 page/notes"))
            continue
        unbound = [note.get("note_block_id") for note in notes
                   if note.get("referenced") is not True]
        if not unbound:
            cross_page_info.append(page)
            continue
        if any(not isinstance(note_id, int) or isinstance(note_id, bool)
               for note_id in unbound):
            issues.append(_issue("footnote", "footnote_page_audit_unavailable", "fail",
                                 page=page, detail="未引用注文块 id 非法"))
            continue
        fields = {
            "block_id": unbound[0], "note_block_ids": unbound, "page": page,
            "expected_pages_by_action": {
                "continuation": sorted({page - 1, page} - {0}),
                "no_marker_in_source": [page],
            },
        }
        accepted = {}
        mismatches = []
        for note_id in unbound:
            candidate_fields = {}
            evidence = None
            for action in ("continuation", "no_marker_in_source"):
                pages = {page} if action == "no_marker_in_source" else {page - 1, page}
                pages.discard(0)
                evidence = _match_evidence(
                    index, "footnote", note_id, candidate_fields,
                    expected_pages=pages, note_block_id=note_id, actions={action})
                if action == "no_marker_in_source" and evidence is not None \
                        and not (isinstance(evidence.get("note"), str)
                                 and evidence["note"].strip()):
                    evidence = None
                    candidate_fields["evidence_note_required"] = True
                if evidence:
                    break
            if evidence:
                accepted[note_id] = evidence
            if candidate_fields.get("evidence_note_required"):
                fields["evidence_note_required"] = True
            mismatches.extend(candidate_fields.get("evidence_page_mismatch") or [])
        if mismatches:
            fields["evidence_page_mismatch"] = mismatches
        fields["expected_pages"] = sorted({page - 1, page} - {0})
        if len(accepted) == len(unbound):
            exceptions.append(_issue(
                "footnote", "footnote_page_without_markers", "accepted_exception",
                note_evidence=accepted, **fields))
        else:
            missing = [note_id for note_id in unbound if note_id not in accepted]
            issues.append(_issue(
                "footnote", "footnote_page_without_markers", "pending_evidence",
                required_action=["continuation", "no_marker_in_source", "marker_recovery"],
                note_evidence=accepted, notes_pending_evidence=missing,
                detail=("未引用注文所在页没有 marker。可能是合法续注，也可能是 OCR 漏号；"
                        "页图有 marker 时必须恢复，不能宣称续注或无 marker 放行"
                        + ("；no_marker_in_source 必须附非空 note 说明实际页图依据"
                           if fields.get("evidence_note_required") else "")),
                **fields))
    if cross_page_info:
        issues.append(_issue(
            "footnote", "footnote_cross_page_notes", "info", pages=cross_page_info,
            detail="这些无本页 marker 的注文已被其他页 marker 引用；"
                   "保留为跨页/章末注提示，不要求同页再造 marker"))
    return issues, exceptions


def _footnote_gate(ctx, index):
    audit_fn = _load_footnote_audit()
    if audit_fn is None:
        return [_issue("footnote", "footnote_audit_unavailable", "fail",
                       detail="footnote_tools 不可用，脚注域 fail closed")], []
    try:
        audit = audit_fn(ctx, {"report_unbound": "all",
                               "report_notes_unreferenced": False,
                               "max_findings": 100000})
    except BcaError as exc:
        return [_issue("footnote", "footnote_audit_unavailable", "fail",
                       detail=str(exc))], []

    issues, exceptions = [], []
    counts = audit.get("counts") or {}
    if counts.get("notes_total", 0) > 0 and counts.get("markers_total") == 0:
        issues.append(_issue(
            "footnote", "footnote_markers_missing", "fail",
            notes_total=counts["notes_total"], markers_total=0,
            required_action=["page_evidence", "structure_fix"],
            detail="存在注文但正文没有任何 marker；不能把缺少 marker 当作空域通过"))
    page_issues, page_exceptions = _footnote_page_gate(audit, index)
    issues.extend(page_issues)
    exceptions.extend(page_exceptions)
    bindings_error = (audit.get("bindings_file") or {}).get("error")
    if bindings_error:
        issues.append(_issue(
            "footnote", "footnote_bindings_unavailable", "fail",
            detail="footnote_bindings.json 不可用（{}）：绑定信息缺失，脚注域 fail closed"
                   .format(bindings_error)))
    for finding in audit.get("findings") or []:
        kind = finding.get("kind")
        if kind in _FOOTNOTE_HARD_FAIL_KINDS:
            issues.append(_issue(
                "footnote", kind, "fail",
                block_id=finding.get("marker_block_id"),
                note_block_id=finding.get("note_block_id"),
                marker=finding.get("marker"), page=finding.get("page"),
                detail=finding.get("detail"),
                required_action=["fix_data"]))
        elif kind == "binding_page_evidence_invalid":
            issues.append(_issue(
                "footnote", kind, "pending_evidence",
                block_id=finding.get("marker_block_id"),
                note_block_id=finding.get("note_block_id"),
                marker=finding.get("marker"), page=finding.get("page"),
                confidence=finding.get("confidence"),
                binding_index=finding.get("binding_index"),
                detail=finding.get("detail"),
                required_action=["binding_page_evidence"]))
        elif kind == "nested_note_unmapped":
            reason = finding.get("reason")
            action = ("nested_note_restore" if reason == "missing_binding"
                      else "nested_note_relink" if reason == "wrong_parent"
                      else "nested_note_source_review")
            issues.append(_issue(
                "footnote", kind, "pending_evidence",
                block_id=finding.get("parent_block_id"),
                source_id=finding.get("source_id"),
                parent_source_id=finding.get("parent_source_id"),
                note_type=finding.get("note_type"),
                page=finding.get("page"), content=finding.get("content"),
                reason=reason, detail=finding.get("detail"),
                required_action=[action]))
        elif kind == "note_multi_source":
            note_id = finding.get("note_block_id")
            note_page = finding.get("page")
            marker_blocks = finding.get("marker_block_ids") or []
            marker_slots = finding.get("marker_slots")
            if not isinstance(marker_slots, list):
                marker_slots = [{"block_id": block_id} for block_id in marker_blocks]
            fields = dict(block_id=marker_blocks[0] if marker_blocks else None,
                          note_block_id=note_id,
                          marker_block_ids=marker_blocks,
                          marker_slots=marker_slots,
                          markers=finding.get("markers"), page=note_page,
                          note_page=note_page, detail=finding.get("detail"))
            all_pages = {slot.get("actual_marker_page", slot.get("page"))
                         for slot in marker_slots if isinstance(slot, dict)}
            all_pages.discard(None)
            if note_page is not None:
                all_pages.add(note_page)
            fields["expected_pages"] = sorted(all_pages)
            fields["evidence_page_policy"] = "each_claimant_actual_marker_page"
            accepted = {}
            supplied = set()
            pending = []
            number_mismatches = []
            page_mismatches = []
            for slot in marker_slots:
                if not isinstance(slot, dict) or not isinstance(slot.get("block_id"), int):
                    pending.append({"marker_slot_invalid": True})
                    continue
                block_id = slot["block_id"]
                actual_page = slot.get("actual_marker_page", slot.get("page"))
                brief = {"block_id": block_id, "marker": slot.get("marker"),
                         "page": actual_page}
                slot_key = "{}:{}".format(block_id, slot.get("marker"))
                number_status = slot.get("note_number_status")
                if not isinstance(actual_page, int) or isinstance(actual_page, bool) \
                        or actual_page <= 0:
                    pending.append(dict(brief, actual_marker_page_missing=True))
                    continue
                expected = {actual_page}
                candidate_fields = dict(fields)
                same_block_claimants = sum(
                    other.get("block_id") == block_id
                    for other in marker_slots if isinstance(other, dict))
                if same_block_claimants > 1 and (
                        not isinstance(slot.get("marker"), str)
                        or not slot["marker"].strip()):
                    pending.append(dict(brief, marker_slot_invalid=True))
                    continue
                candidate = _match_evidence(
                    index, "footnote_shared", block_id, candidate_fields,
                    expected_pages=expected, note_block_id=note_id,
                    actions={"shared_note"},
                    marker=slot.get("marker") if same_block_claimants > 1 else None)
                page_mismatches.extend(candidate_fields.get("evidence_page_mismatch") or [])
                if candidate:
                    supplied.add(slot_key)
                if number_status == "mismatch":
                    number_mismatches.append(brief)
                    continue
                if number_status not in ("match", "unnumbered"):
                    pending.append(brief)
                    continue
                if candidate:
                    accepted[slot_key] = candidate
                else:
                    pending.append(brief)
            if page_mismatches:
                fields["evidence_page_mismatch"] = page_mismatches
            if accepted:
                fields["claimant_evidence"] = accepted
            if pending:
                fields["claimants_pending_evidence"] = pending
            if number_mismatches:
                fields["claimant_number_mismatches"] = number_mismatches
            if accepted and not pending and not number_mismatches \
                    and len(accepted) == len(marker_slots):
                exceptions.append(_issue("footnote", kind, "accepted_exception", **fields))
            else:
                actions = (["fix_data"] if number_mismatches else []) + \
                          (["shared_note"] if pending or len(supplied) < len(marker_slots)
                           or not marker_slots else [])
                issues.append(_issue("footnote", kind, "pending_evidence",
                                     required_action=actions, **fields))
        elif kind == "binding_note_unnumbered":
            # 无号目标属待证：可被合法续注或"页图确实无号"的观测证据处置，
            # 两者都不成立就保持 pending（不 fail、也不无证据 pass）。
            note_id = finding.get("note_block_id")
            note_page = finding.get("note_page")
            if not isinstance(note_page, int):
                note_page = finding.get("page")
            fields = dict(block_id=note_id, note_block_id=note_id,
                          marker_block_id=finding.get("marker_block_id"),
                          marker=finding.get("marker"), page=note_page,
                          note_page=note_page, detail=finding.get("detail"))
            evidence = None
            mismatch_fields = {}
            for action in ("no_marker_in_source", "continuation"):
                pages = ({note_page} if action == "no_marker_in_source"
                         else {note_page, note_page - 1})
                pages = {page for page in pages
                         if isinstance(page, int) and page > 0}
                evidence = _match_evidence(
                    index, "footnote", note_id, mismatch_fields,
                    expected_pages=pages, note_block_id=note_id,
                    actions={action})
                if action == "no_marker_in_source" and evidence is not None \
                        and not (isinstance(evidence.get("note"), str)
                                 and evidence["note"].strip()):
                    evidence = None
                    mismatch_fields["evidence_note_required"] = True
                if evidence:
                    break
            fields.update(mismatch_fields)
            if evidence:
                exceptions.append(_issue("footnote", kind, "accepted_exception",
                                         evidence=evidence, **fields))
            else:
                issues.append(_issue(
                    "footnote", kind, "pending_evidence",
                    required_action=["no_marker_in_source", "continuation"],
                    **fields))
        elif kind == "unbound_marker":
            block_id = finding.get("marker_block_id")
            evidence = None
            fields = dict(block_id=block_id, marker=finding.get("marker"),
                          page=finding.get("page"), cause=finding.get("cause"),
                          detail=finding.get("detail"))
            for evidence_kind in ("not_a_marker", "continuation"):
                evidence = _match_evidence(
                    index, evidence_kind, block_id, fields,
                    expected_pages={finding.get("page")} - {None},
                    actions={evidence_kind})
                if evidence:
                    break
            if evidence:
                exceptions.append(_issue("footnote", kind,
                                         "accepted_exception",
                                         evidence=evidence, **fields))
            else:
                issues.append(_issue(
                    "footnote", kind, "pending_evidence",
                    required_action=["binding", "not_a_marker", "continuation"],
                    **fields))
    return issues, exceptions


def _contd_gate(ctx, index):
    scan_fn = _load_readability_scan()
    if scan_fn is None:
        return [_issue("contd", "contd_scan_unavailable", "fail",
                       detail="scan_tools 不可用，续写域 fail closed")], []
    try:
        payload = scan_fn(ctx, {"checks": ["contd_chain",
                                           "paragraph_continuation"]})
    except BcaError as exc:
        return [_issue("contd", "contd_scan_unavailable", "fail",
                       detail=str(exc))], []
    results = (payload or {}).get("results") if isinstance(payload, dict) else None
    if not isinstance(results, dict) or payload.get("error"):
        return [_issue("contd", "contd_scan_unavailable", "fail",
                       detail="续写巡检不可用（{}），fail closed".format(
                           payload.get("error") if isinstance(payload, dict)
                           else "未返回分组结果"))], []

    issues, exceptions = [], []
    for candidate in (results.get("contd_chain") or {}).get("candidates") or []:
        kind = candidate.get("kind")
        block_id = candidate.get("block_id")
        target_id = candidate.get("contd")
        target_valid = isinstance(target_id, int) and not isinstance(target_id, bool) \
            and target_id >= 0 and candidate.get("target_found") is True
        fields = dict(block_id=block_id, page=candidate.get("page"),
                      detail=candidate.get("why"),
                      target_found=candidate.get("target_found"),
                      target_block_id=target_id,
                      evidence_target_policy="contd_target_block_id")
        if kind == "dangling":
            issues.append(_issue("contd", "contd_dangling", "fail", **fields))
            continue
        if kind == "blocked":
            planned = None
            if target_valid:
                planned = _match_evidence(
                    index, "contd", block_id, fields,
                    expected_pages=_contd_pages(candidate.get("page")),
                    actions={"merge", "clear"}, target_block_id=target_id)
            else:
                fields["evidence_target_required"] = True
            if planned:
                fields["evidence_not_applied"] = planned
            fields["detail"] = (fields.get("detail") or "") + \
                "；当前渲染仍 blocked，merge/clear 页图只是处置依据，" \
                "必须实际处置并重新扫描，不能直接验收"
            issues.append(_issue("contd", "contd_blocked", "pending_evidence",
                                 required_action=["clear", "merge"], **fields))
            continue
        evidence = None
        if target_valid:
            evidence = _match_evidence(index, "contd", block_id, fields,
                                       expected_pages=_contd_pages(candidate.get("page")),
                                       actions={"keep"}, target_block_id=target_id)
        else:
            fields["evidence_target_required"] = True
        issue_kind = "contd_{}".format(kind)
        if evidence:
            exceptions.append(_issue("contd", issue_kind, "accepted_exception",
                                     evidence=evidence, **fields))
        else:
            issues.append(_issue("contd", issue_kind, "pending_evidence",
                                 required_action=["keep"], **fields))

    paragraph = results.get("paragraph_continuation") or {}
    render_model = (paragraph.get("scope") or {}).get("render_model")
    if not isinstance(render_model, str) or not render_model \
            or render_model.startswith("unavailable") \
            or render_model == "helpers_unavailable":
        issues.append(_issue(
            "contd", "contd_render_unavailable", "fail",
            detail="渲染模型不可用（render_model={!r}）：续写段落归属不可信，"
                   "续写域 fail closed".format(render_model)))

    for candidate in paragraph.get(
            "candidates") or []:
        classification = candidate.get("classification")
        if classification in ("layout_normal", "chapter_boundary"):
            continue
        block_id = candidate.get("block_id")
        declared_id = candidate.get("declared_contd")
        declared_target = candidate.get("declared_target")
        target_id = declared_target.get("id") if isinstance(declared_target, dict) else None
        target_required = isinstance(declared_id, int) and not isinstance(declared_id, bool) \
            and declared_id >= 0
        target_valid = target_required and isinstance(target_id, int) \
            and not isinstance(target_id, bool) and target_id == declared_id
        fields = dict(block_id=block_id, page=candidate.get("page"),
                      classification=classification,
                      detail=candidate.get("marker"), declared_contd=declared_id,
                      target_block_id=declared_id if target_required else target_id)
        if target_required:
            fields["evidence_target_policy"] = "contd_target_block_id"
            if not target_valid:
                fields["evidence_target_required"] = True
        evidence = None
        if not target_required or target_valid:
            evidence = _match_evidence(index, "contd", block_id, fields,
                                       expected_pages=_contd_pages(candidate.get("page")),
                                       actions={"keep"}, target_block_id=target_id)
        if evidence:
            exceptions.append(_issue("contd", "paragraph_continuation",
                                     "accepted_exception",
                                     evidence=evidence, **fields))
            continue
        merge = None
        if not target_required or target_valid:
            merge = _match_evidence(index, "contd", block_id, fields,
                                    expected_pages=_contd_pages(candidate.get("page")),
                                    actions={"merge"}, target_block_id=target_id)
        if merge:
            fields["evidence_not_applied"] = merge
            fields["detail"] = (fields.get("detail") or "") + \
                "；merge 证据不能替代实际合并；keep 只在页图确认应保留分段时放行"
        issues.append(_issue("contd", "paragraph_continuation",
                             "pending_evidence", required_action=["keep", "merge"],
                             **fields))
    return issues, exceptions


def _pseudo_gate(ctx, index):
    scan_fn = _load_readability_scan()
    if scan_fn is None:
        return [_issue("pseudo_text", "pseudo_scan_unavailable", "fail",
                       detail="scan_tools 不可用，伪文字域 fail closed")], []
    try:
        payload = scan_fn(ctx, {"checks": ["pseudo_text"]})
    except BcaError as exc:
        return [_issue("pseudo_text", "pseudo_scan_unavailable", "fail",
                       detail=str(exc))], []
    if not isinstance(payload, dict) or "candidates" not in payload \
            or payload.get("error"):
        return [_issue("pseudo_text", "pseudo_scan_unavailable", "fail",
                       detail="伪文字巡检不可用（{}），fail closed".format(
                           payload.get("error") if isinstance(payload, dict)
                           else "未返回候选列表"))], []

    try:
        current_ids = {block.get("id") for block in ctx.popo_blocks
                       if isinstance(block, dict)}
    except BcaError as exc:
        return [_issue("pseudo_text", "pseudo_scan_unavailable", "fail",
                       detail="当前块表不可读：{}".format(exc))], []

    issues, exceptions = [], []
    for candidate in payload.get("candidates") or []:
        block_id = candidate.get("block_id")
        confidence = candidate.get("confidence")
        fields = dict(block_id=block_id, page=candidate.get("page"),
                      confidence=confidence, kinds=candidate.get("kinds"),
                      detail=candidate.get("detail"))
        if confidence != "high":
            # 观察注解/低中置信候选不阻塞（plate_context/script_mix 只作页图复核提示）
            issues.append(_issue("pseudo_text", "pseudo_candidate", "info",
                                 **fields))
            continue
        expected = {candidate.get("page")} - {None}
        keep = _match_evidence(index, "pseudo_text", block_id, fields,
                               expected_pages=expected, actions={"keep"})
        if keep:
            exceptions.append(_issue("pseudo_text", "pseudo_candidate",
                                     "accepted_exception",
                                     evidence=keep, **fields))
            continue
        delete = _match_evidence(index, "pseudo_text", block_id, fields,
                                 expected_pages=expected, actions={"delete_candidate"})
        if delete and block_id not in current_ids:
            exceptions.append(_issue("pseudo_text", "pseudo_candidate",
                                     "accepted_exception",
                                     evidence=delete, **fields))
            continue
        if delete and block_id in current_ids:
            fields["detail"] = "候选块仍在当前 popo_blocks 中：delete_candidate 未生效"
        issues.append(_issue("pseudo_text", "pseudo_candidate",
                             "pending_evidence",
                             required_action=["keep", "delete_candidate"],
                             **fields))
    return issues, exceptions


def _structure_role_issues(structure, content_list):
    from stage2_common import _first_tree_body_page, _matter_source_pages
    from stage3_epub import _body_range
    front = structure.get("front_matter") or []
    back = structure.get("back_matter") or []
    total_pages = max(_matter_source_pages(content_list), default=0)
    body_start, body_end = _body_range(structure, total_pages)
    first_body = _first_tree_body_page(
        structure,
        {page for item in front if isinstance(item, dict)
         for page in range(item.get("page_start", 0), item.get("page_end", 0) + 1)},
        {page for item in back if isinstance(item, dict)
         for page in range(item.get("page_start", 0), item.get("page_end", 0) + 1)},
        min_page=body_start,
    )
    if first_body is None:
        first_body = _first_tree_body_page(structure, set(), set(), include_front_units=True)
    if first_body is not None:
        body_start = min(body_start, first_body)
    issues = []
    if first_body is None and any(
            isinstance(item, dict) and item.get("type") == "supplement"
            for item in front + back):
        issues.append(_issue(
            "structure", "structure_body_start_unproven", "fail",
            detail="结构树没有可确认的正文起点，不能自动补前/后页"))
    for scope, entries in (("front", front), ("back", back)):
        for item in entries:
            if not isinstance(item, dict):
                continue
            start, end = item.get("page_start"), item.get("page_end")
            if not isinstance(start, int) or not isinstance(end, int) or end < start:
                continue
            if item.get("type") == "supplement" and start <= body_end and end >= body_start:
                issues.append(_issue(
                    "structure", "structure_supplement_in_body", "fail",
                    page=start, page_end=end, scope=scope,
                    detail="supplement 与正文页范围 {}-{} 重叠".format(body_start, body_end),
                    required_action=["repair_page_assignment"]))
            elif scope == "front" and item.get("keep") is True \
                    and start <= body_end and end >= body_start:
                issues.append(_issue(
                    "structure", "structure_front_body_overlap", "fail",
                    page=start, page_end=end, scope=scope,
                    detail="前页与正文页范围 {}-{} 重叠".format(body_start, body_end),
                    required_action=["repair_page_assignment"]))
    return issues


def _structure_coverage_gate(ctx, index):
    """未分配非噪声页必须实际处置；预演只在副本进行，不改当前结构。"""
    from copy import deepcopy
    try:
        structure = ctx.structure
        content_list = ctx.discover_stage1()["content_list"]
    except BcaError as exc:
        return [_issue("structure", "structure_source_unavailable", "fail",
                       detail="无法核对 Stage 1 来源页：{}".format(exc))], []
    role_issues = _structure_role_issues(structure, content_list)
    if role_issues:
        return role_issues, []
    from stage2_common import _complete_matter_coverage
    toc_pages = set()
    for item in structure.get("front_matter") or []:
        if isinstance(item, dict) and item.get("type") == "toc":
            start, end = item.get("page_start"), item.get("page_end")
            if isinstance(start, int) and isinstance(end, int) and end >= start:
                toc_pages.update(range(start, end + 1))
    result = _complete_matter_coverage(
        deepcopy(structure), content_list, toc_pages=toc_pages)
    if result["issues"]:
        return [_issue("structure", "structure_range_invalid", "fail",
                       detail="；".join(result["issues"][:20]))], []
    issues = []
    for scope, key in (("front", "added_front"), ("back", "added_back")):
        for item in result[key]:
            keep = item.get("keep") is not False
            issues.append(_issue(
                "structure",
                "structure_page_unassigned" if keep else "structure_toc_unassigned",
                "fail", page=item.get("page_start"), page_end=item.get("page_end"),
                scope=scope, detail="未分配的非噪声页（{}-{}）".format(
                    item.get("page_start"), item.get("page_end")),
                required_action=["preserve_page"] if keep else ["classify_exclusion"]))
    return issues, []


def _source_kept_pages(structure):
    kept_pages = {}
    for scope, entries in (("front", structure.get("front_matter") or []),
                           ("back", structure.get("back_matter") or [])):
        for item in entries:
            if not isinstance(item, dict):
                continue
            keep = item.get("keep") is True if scope == "front" else item.get("keep") is not False
            if not keep:
                continue
            start, end = item.get("page_start"), item.get("page_end")
            if not isinstance(start, int) or not isinstance(end, int) or end < start:
                continue
            for page in range(start, end + 1):
                kept_pages[page] = scope
    return kept_pages


def _source_cover_exclusion_coverage(ctx):
    """只读报告封面尾页被排除且未归账的原始文字／图形线索。"""
    try:
        structure = ctx.structure
        content_list = ctx.discover_stage1()["content_list"]
        popo_blocks = ctx.popo_blocks
    except BcaError:
        return []
    excluded_pages = {}
    cover_starts = []
    for item in structure.get("front_matter") or []:
        if not isinstance(item, dict) or item.get("type") != "cover":
            continue
        start, end = item.get("page_start"), item.get("page_end")
        if (not isinstance(start, int) or isinstance(start, bool) or start < 1
                or not isinstance(end, int) or isinstance(end, bool) or end < start):
            continue
        cover_starts.append(start)
        if item.get("keep") is False:
            for page in range(start, end + 1):
                excluded_pages[page] = (start, end)
    if not cover_starts:
        return []
    first_cover_page = min(cover_starts)
    first_page_texts = {
        "".join(block["text"].split()).casefold()
        for block in content_list
        if isinstance(block, dict) and block.get("type") in ("text", "footer")
        and block.get("page_idx") == first_cover_page - 1
        and isinstance(block.get("text"), str) and block["text"].strip()
    }
    represented = {
        block.get("source_id") for block in popo_blocks
        if isinstance(block, dict) and isinstance(block.get("source_id"), str)
    }
    issues = []
    for stage1_idx, block in enumerate(content_list):
        if not isinstance(block, dict) or block.get("type") not in ("text", "footer"):
            continue
        text = block.get("text")
        page_idx = block.get("page_idx")
        if (not isinstance(text, str) or not text.strip()
                or not isinstance(page_idx, int) or isinstance(page_idx, bool)):
            continue
        page = page_idx + 1
        page_range = excluded_pages.get(page)
        source_id = f"{ctx.book}:{stage1_idx}"
        if (page <= first_cover_page or page_range is None
                or source_id in represented
                or "".join(text.split()).casefold() in first_page_texts):
            continue
        issues.append(_issue(
            "structure", "source_cover_tail_unaccounted", "pending_evidence",
            stage1_idx=stage1_idx, source_id=source_id, page=page, scope="front",
            page_start=page_range[0], page_end=page_range[1],
            source_label=block["type"], bbox=block.get("bbox"), snippet=text[:160],
            confidence="medium",
            detail="被keep=false排除的封面尾页有未归账原始text/footer；须按原始块核真实页图与三格式，再决定恢复文字或实际区域裁图。QR／条码的OCR自评不等于无图；不得自动改keep、删块或插回",
            required_action=["review_cover_exclusion", "preserve_source_block"]))
    return issues


def _source_toc_exclusion_coverage(ctx):
    """只读列出被排除的印刷目次及现有块线索，不改原质量门或keep。"""
    try:
        structure = ctx.structure
        popo_blocks = ctx.popo_blocks
    except BcaError:
        return []
    issues = []
    for scope, key in (("front", "front_matter"), ("back", "back_matter")):
        for item in structure.get(key) or []:
            if not isinstance(item, dict) or item.get("type") != "toc" or item.get("keep") is not False:
                continue
            start, end = item.get("page_start"), item.get("page_end")
            if (not isinstance(start, int) or isinstance(start, bool)
                    or not isinstance(end, int) or isinstance(end, bool) or end < start):
                continue
            candidates = [block for block in popo_blocks
                          if isinstance(block, dict) and isinstance(block.get("page"), int)
                          and not isinstance(block.get("page"), bool)
                          and start <= block["page"] <= end]
            block_ids = sorted(block["id"] for block in candidates
                               if isinstance(block.get("id"), int) and not isinstance(block["id"], bool))
            issues.append(_issue(
                "structure", "source_toc_excluded", "pending_evidence",
                page=start, page_end=end, scope=scope, label=item.get("label"),
                popo_pages=sorted({block["page"] for block in candidates}),
                popo_count=len(candidates), block_ids=block_ids[:32],
                block_ids_truncated=len(block_ids) > 32,
                detail="现有印刷目次被keep=false排除；须逐页核原图、Popo块与三格式，恢复或给出具体排除依据，自动nav不抵消",
                required_action=["review_toc_exclusion"]))
    return issues


_INDEX_RANGE_RE = re.compile(r"(?<!\d)((\d+)\s*[–—-]\s*(\d+)\s*n\d+\b)")


def _source_index_range_coverage(ctx):
    """只读列出未获同页文字层支持的倒序索引候选，不猜改来源文字。"""
    try:
        structure = ctx.structure
        popo_blocks = ctx.popo_blocks
    except BcaError:
        return []
    candidates = []
    for scope, key in (("front", "front_matter"), ("back", "back_matter")):
        for item in structure.get(key) or []:
            if not isinstance(item, dict) or item.get("type") != "index":
                continue
            keep = item.get("keep") is True if scope == "front" else item.get("keep") is not False
            if not keep:
                continue
            start, end = item.get("page_start"), item.get("page_end")
            if (not isinstance(start, int) or isinstance(start, bool)
                    or not isinstance(end, int) or isinstance(end, bool) or end < start):
                continue
            for block in popo_blocks:
                if not isinstance(block, dict) or not isinstance(block.get("content"), str):
                    continue
                page = block.get("page")
                if not isinstance(page, int) or isinstance(page, bool) or not start <= page <= end:
                    continue
                for match in _INDEX_RANGE_RE.finditer(block["content"]):
                    if int(match.group(2)) > int(match.group(3)):
                        candidates.append((scope, block, match.group(0)))
    if not candidates:
        return []

    def normalized(text):
        return re.sub(r"\s+", "", text).replace("—", "–").replace("-", "–")

    try:
        import fitz
        doc = fitz.open(str(ctx.ensure_pdf()))
    except (BcaError, ImportError, OSError, RuntimeError, ValueError):
        return []
    issues = []
    texts = {}
    try:
        for scope, block, raw_match in candidates:
            page = block["page"]
            if page > doc.page_count:
                continue
            if page not in texts:
                try:
                    texts[page] = doc.load_page(page - 1).get_text()
                except (OSError, RuntimeError, ValueError):
                    texts[page] = None
            source_text = texts[page]
            if not source_text or normalized(raw_match) in normalized(source_text):
                continue
            issues.append(_issue(
                "structure", "source_index_reverse_page_range", "pending_evidence",
                page=page, scope=scope, block_id=block.get("id"),
                source_id=block.get("source_id"), match=raw_match,
                snippet=block["content"][:160],
                detail="倒序索引候选未在同页文字层找到，须以PDF文字层与原页复核整个源块；合法缩写区间不动，不自动补数字或改字",
                required_action=["review_source_text", "classify_exclusion"]))
    finally:
        doc.close()
    return issues


def _source_imprint_coverage(ctx):
    """只读列出现有出版社前置footer的未归账候选，不改原质量门。

    仅移除伪箭头后检查真实同页资产，图形中心须落在原footer bbox；允许裁图含留白。
    原样保留箭头文本时不强迫补图，任意改写其余文字不纳入该窄例外。
    """
    try:
        content_list = ctx.discover_stage1()["content_list"]
        popo_blocks = ctx.popo_blocks
        kept_pages = _source_kept_pages(ctx.structure)
    except BcaError:
        return []
    from popo.convert import _front_imprint_footer_ok, _norm_bbox
    from stage3_epub import _popo_asset_path

    def visual_present(page, bbox):
        for image in popo_blocks:
            if not isinstance(image, dict) or image.get("type") != "image":
                continue
            if image.get("page") != page:
                continue
            image_bbox = _norm_bbox(image.get("bbox"))
            if (isinstance(image.get("bbox"), (list, tuple))
                    and all(isinstance(value, (int, float)) and not isinstance(value, bool)
                            and 0 <= value <= 1 for value in image["bbox"])):
                image_bbox = [float(value) for value in image["bbox"]]
            if image_bbox is None or not all(math.isfinite(value) for value in image_bbox):
                continue
            if not (bbox[0] <= (image_bbox[0] + image_bbox[2]) / 2 <= bbox[2]
                    and bbox[1] <= (image_bbox[1] + image_bbox[3]) / 2 <= bbox[3]):
                continue
            if _popo_asset_path(image, str(ctx.workdir)):
                return True
        return False

    def arrow_removed(stage1_idx, original_text):
        for candidate in popo_blocks:
            if not isinstance(candidate, dict) or candidate.get("type") not in ("text", "paragraph"):
                continue
            match = re.search(r":(\d+)(?:\.\w+)?$", str(candidate.get("source_id", "")))
            if not match or int(match.group(1)) != stage1_idx:
                continue
            content = (candidate.get("content") or "").strip()
            if "↘" not in content and "".join(original_text.replace("↘", "").split()) == "".join(content.split()):
                return True
        return False

    represented = set()
    for block in popo_blocks:
        if not isinstance(block, dict):
            continue
        match = re.search(r":(\d+)(?:\.\w+)?$", str(block.get("source_id", "")))
        if match:
            represented.add(int(match.group(1)))
    issues = []
    for stage1_idx, block in enumerate(content_list):
        if not isinstance(block, dict) or block.get("type") != "footer":
            continue
        if not _front_imprint_footer_ok(content_list, stage1_idx):
            continue
        bbox = _norm_bbox(block.get("bbox"))
        if bbox is None or not all(math.isfinite(value) for value in bbox):
            continue
        page_idx = block.get("page_idx")
        if not isinstance(page_idx, int) or isinstance(page_idx, bool):
            continue
        page = page_idx + 1
        scope = kept_pages.get(page)
        if scope is None:
            continue
        text = (block.get("text") or "").strip()
        if stage1_idx not in represented:
            issues.append(_issue(
                "structure", "source_imprint_unaccounted", "pending_evidence",
                stage1_idx=stage1_idx, page=page, scope=scope,
                source_label="footer", snippet=text[:160],
                detail="前置出版社 footer 尚无对应 source_id；需用 popo_diff_stage1 与页图逐项复核，别页出版信息不抵消，不自动插回",
                required_action=["preserve_source_block", "classify_exclusion"]))
        if "↘" in text and arrow_removed(stage1_idx, text) and not visual_present(page, bbox):
            issues.append(_issue(
                "structure", "source_imprint_visual_unaccounted", "pending_evidence",
                stage1_idx=stage1_idx, page=page, scope=scope,
                source_label="footer", snippet=text[:160],
                detail="前置出版社行含伪箭头候选，未见有效同页图形资产；source_id或文字更正不等于图形已送达，需原页、真实裁图与bbox逐项复核",
                required_action=["preserve_visual_region", "classify_exclusion"]))
    return issues


def _source_heading_geometry(block):
    box = block.get("bbox")
    if not isinstance(box, (list, tuple)) or len(box) != 4:
        return None
    values = []
    for value in box:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None
        try:
            value = float(value)
        except (OverflowError, ValueError):
            return None
        if not math.isfinite(value):
            return None
        values.append(value)
    if any(abs(value) > 1.5 for value in values):
        values = [value / 1000 for value in values]
    if any(not 0 <= value <= 1 for value in values):
        return None
    if values[0] >= values[2] or values[1] >= values[3]:
        return None
    return tuple(values)


def _source_heading_lead_gate(ctx, index):
    """只读核销Stage1数字先导；无真实几何／身份／有效归属时不动作。"""
    from .heading_attachments import heading_inputs, heading_state
    from heading_attachments import heading_unit_levels
    try:
        blocks, start, end, toc, _workdir, _bindings = heading_inputs(ctx)
        content_list = ctx.discover_stage1().get("content_list")
    except (BcaError, ValueError, TypeError, OSError):
        return [], []
    if not isinstance(content_list, list):
        return [], []
    raw_targets = {}
    for raw_index, block in enumerate(content_list):
        if not isinstance(block, dict) or block.get("type") not in ("text", "title"):
            continue
        level = block.get("text_level")
        if not isinstance(level, int) or isinstance(level, bool) or level <= 0:
            continue
        text = block.get("text")
        page_idx = block.get("page_idx")
        if (not isinstance(text, str) or not text.strip()
                or not isinstance(page_idx, int) or isinstance(page_idx, bool)):
            continue
        box = _source_heading_geometry(block)
        if box is not None:
            raw_targets.setdefault(page_idx + 1, []).append((raw_index, block, box))
    by_source = {}
    for block in blocks:
        if isinstance(block, dict) and isinstance(block.get("source_id"), str):
            by_source.setdefault(block["source_id"], []).append(block)
    _partition, spine = heading_unit_levels(blocks, toc)
    attached = heading_state(ctx)["by_target"]
    issues = []
    for raw_index, source in enumerate(content_list):
        if not isinstance(source, dict) or source.get("type") not in ("header", "page_number"):
            continue
        text = source.get("text")
        page_idx = source.get("page_idx")
        if (not isinstance(text, str) or not re.fullmatch(r"[0-9]{1,3}", text.strip())
                or not isinstance(page_idx, int) or isinstance(page_idx, bool)):
            continue
        page = page_idx + 1
        box = _source_heading_geometry(source)
        if box is None or not start <= page <= end:
            continue
        candidates = []
        for raw_index_target, target, target_box in raw_targets.get(page, []):
            if (box[3] <= target_box[1]
                    and min(box[2], target_box[2]) > max(box[0], target_box[0])):
                candidates.append((target_box[1] - box[3], raw_index_target, target, target_box))
        if not candidates:
            continue
        candidates.sort(key=lambda item: item[0])
        if len(candidates) > 1 and candidates[0][0] == candidates[1][0]:
            continue
        _distance, target_index, raw_target, target_box = candidates[0]
        target_source_id = f"{ctx.book}:{target_index}"
        titled = [block for block in by_source.get(target_source_id, [])
                  if block.get("type") == "title"
                  and isinstance(block.get("level"), int) and not isinstance(block.get("level"), bool)
                  and block.get("level") > 0]
        if not titled or any(block["level"] != spine for block in titled):
            continue
        matching_targets = [block for block in titled if block.get("page") == page
                            and _source_heading_geometry(block) == target_box]
        target = matching_targets[0] if len(matching_targets) == 1 else None
        source_id = f"{ctx.book}:{raw_index}"
        sources = by_source.get(source_id, [])
        current = sources[0] if len(sources) == 1 else None
        source_ok = bool(current is not None and current.get("type") in ("text", "title")
                         and current.get("source_label") == source["type"]
                         and isinstance(current.get("content"), str)
                         and current["content"].strip() == text.strip()
                         and current.get("page") == page
                         and _source_heading_geometry(current) == box)
        if target is None:
            reason = "missing_valid_target"
        elif not sources:
            reason = "missing_source"
        elif not source_ok:
            reason = "source_identity_mismatch" if current is not None else "ambiguous_source"
        elif not (isinstance(attached.get(target.get("id")), dict)
                  and attached[target["id"]].get("source_id") == source_id):
            reason = "missing_valid_attachment"
        else:
            continue
        issues.append(_issue(
            "structure", "source_heading_lead_unaccounted", "pending_evidence",
            stage1_idx=raw_index, source_id=source_id, target_source_id=target_source_id,
            target_block_id=target.get("id") if target is not None else None,
            page=page, snippet=text.strip(), source_present=bool(sources), reason=reason,
            required_action=["review_heading_lead"],
            detail="原Stage1数字位于既有章题上方且横向相交；须核原页、精确来源身份与有效heading_attachments，章题合并或合成替代不抵消来源归属"))
    return issues, []


def _source_block_coverage_gate(ctx, index):
    try:
        structure = ctx.structure
        content_list = ctx.discover_stage1()["content_list"]
        popo_blocks = ctx.popo_blocks
    except BcaError:
        return [], []
    kept_pages = _source_kept_pages(structure)
    represented = set()
    merged_candidates = []
    for block in popo_blocks:
        if not isinstance(block, dict):
            continue
        match = re.search(r":(\d+)(?:\.fn\d+)?$", str(block.get("source_id", "")))
        if match:
            represented.add(int(match.group(1)))
        if block.get("type") not in ("title", "text", "page_footnote"):
            continue
        content = block.get("content")
        page = block.get("page")
        if (isinstance(content, str) and content.strip()
                and isinstance(page, int) and not isinstance(page, bool)):
            merged_candidates.append((page, block["type"],
                                      "".join(content.split()).casefold()))
    issues = []
    for stage1_idx, block in enumerate(content_list):
        if not isinstance(block, dict) or block.get("type") != "text":
            continue
        text = (block.get("text") or "").strip()
        page_idx = block.get("page_idx")
        if not isinstance(page_idx, int) or isinstance(page_idx, bool):
            continue
        page = page_idx + 1
        scope = kept_pages.get(page)
        if not text or scope is None or stage1_idx in represented:
            continue
        normalized = "".join(text.split()).casefold()
        if any((kind != "title" or candidate_page == page)
               and abs(candidate_page - page) <= 1
               and candidate_text != normalized and candidate_text.endswith(normalized)
               for candidate_page, kind, candidate_text in merged_candidates):
            continue
        issues.append(_issue(
            "structure", "structure_source_block_unaccounted", "pending_evidence",
            stage1_idx=stage1_idx, page=page, scope=scope,
            snippet=text[:160],
            detail="保留页中的原始 text 块没有对应的 Popo source_id；metadata、别页同文或产物近似命中不能抵消来源账目",
            required_action=["preserve_source_block", "classify_exclusion"]))
    return issues, []


def _stage1_source_name(stage1):
    """只取 Stage 1 产物目录名，不回退到 `discover_stage1()["engine"]`。

    该别名在 structure.engine 已配置时可能是 Stage2 名（如 "hybrid"），不能代表
    Stage1 来源。目录名为空时返回空串，不虚构图版证据域。
    """
    return Path((stage1 or {}).get("dir") or "").name


def _plate_bbox_value(value):
    """把 bbox 规范化成 4 个有限 float；任何不合规形态返回 None。

    这是全门唯一的 bbox 合法化口径。失败方向 = 不动作：长度不对、非数值、bool、
    NaN/Inf、反向或零面积框、超出千分位范围，以及合法 JSON 的超大整数
    （`float(10**400)` 抛 OverflowError）一律 None，调用方保持 pending，
    绝不猜一个坐标出来，也不让校验本身变成内部错误。
    """
    if not isinstance(value, (list, tuple)) or len(value) != 4:
        return None
    numbers = []
    for item in value:
        if isinstance(item, bool) or not isinstance(item, (int, float)):
            return None
        try:
            number = float(item)
        except (OverflowError, ValueError):
            return None
        if not math.isfinite(number):
            return None
        numbers.append(number)
    x0, y0, x1, y1 = numbers
    if not 0.0 <= x0 < x1 <= PLATE_BBOX_LIMIT:
        return None
    if not 0.0 <= y0 < y1 <= PLATE_BBOX_LIMIT:
        return None
    return tuple(numbers)


def _plate_bbox_ok(value):
    """记录 bbox 是否能作几何证据（唯一口径见 `_plate_bbox_value`）。"""
    return _plate_bbox_value(value) is not None


def _plate_bbox_matches(declared, record_bbox):
    """证据 bbox 必须与记录 bbox 规范化后数值完全相等。

    缺字段、非法值、与同页另一区域相符但与本记录不符，都不得放行本记录；
    两侧都走同一个窄校验，不另造宽松等价规则。
    """
    declared_value = _plate_bbox_value(declared)
    record_value = _plate_bbox_value(record_bbox)
    return declared_value is not None and declared_value == record_value


def _plate_region_filter(record_bbox):
    """同页多区域时，只认 bbox 与当前记录完全相等的那条证据。"""
    def accept(evidence):
        return _plate_bbox_matches(evidence.get("bbox"), record_bbox)
    return accept


def _plate_region_bbox_mismatches(index, page, record_bbox):
    """同页同动作但 bbox 与本记录不等的证据：只作诊断，绝不用于放行。"""
    mismatches = []
    for evidence in index.get(("pseudo_text", None), ()):
        if evidence.get("action") != NON_CONTENT_REGION \
                or evidence.get("page") != page:
            continue
        if _plate_bbox_matches(evidence.get("bbox"), record_bbox):
            continue
        mismatches.append({"declared_page": evidence.get("page"),
                           "evidence_bbox": evidence.get("bbox"),
                           "record_bbox": record_bbox,
                           "evidence_sha256": evidence.get("sha256")})
    return mismatches


def _plate_non_content_record(record):
    """只有「无来源块、无裁剪件」的 image_without_source_block 记录可走区域处置。

    四个条件都按字面值严格判定：`source_blocks` 必须显式是空数组（缺字段不算），
    `img_path` 必须**有该键**且为 None（缺键/空串都不算），`sha256` 必须为 None
    （声明了哈希就说明有裁剪件，自相矛盾）。带来源块或已裁剪的记录仍走真实图版
    keep 口径。
    """
    return (record.get("reason") == "image_without_source_block"
            and record.get("source_blocks") == []
            and "img_path" in record and record["img_path"] is None
            and record.get("sha256") is None)


def _plate_gate(ctx, index):
    """VLM 图像证据分级；未核实的配对不假装已经通过人工／模型确认。"""
    try:
        stage1 = ctx.discover_stage1()
    except BcaError:
        return [], []
    # 只认 Stage1 产物目录名：structure.engine 是 Stage2 名，拿它当别名会在
    # 非 VLM 来源的产物上虚构图版证据域，也会漏掉 engine=hybrid + vlm/ 的合法组合。
    if _stage1_source_name(stage1) != "vlm":
        return [], []
    path = Path(stage1["dir"]) / "metadata.json"
    if not path.is_file():
        return [_issue("plate", "plate_metadata_unavailable", "fail",
                       detail="VLM metadata 不存在，无法核对图片证据")], []
    try:
        metadata = read_json(path)
    except BcaError as exc:
        return [_issue("plate", "plate_metadata_unavailable", "fail",
                       detail="VLM metadata 不可读：{}".format(exc))], []
    records = metadata.get("plate_evidence")
    declared = metadata.get("images", 0)
    image_paths = {str(block["img_path"])
                   for block in stage1.get("content_list") or []
                   if isinstance(block, dict) and block.get("type") == "image"
                   and block.get("img_path")}
    if records is None and (declared or image_paths):
        return [_issue("plate", "plate_metadata_stale", "fail",
                       detail="有图片引用但没有 plate_evidence；不得按空域放行")], []
    if not isinstance(declared, int) or isinstance(declared, bool) or declared < 0 \
            or not isinstance(records if records is not None else [], list):
        return [_issue("plate", "plate_metadata_invalid", "fail",
                       detail="images 必须是非负整数，plate_evidence 必须是数组")], []
    records = records or []
    if declared != len(image_paths):
        return [_issue("plate", "plate_image_count_mismatch", "fail",
                       detail="metadata.images={}，content_list 实际引用 {} 张图".format(
                           declared, len(image_paths)))], []
    if len(records) < declared or image_paths - {
            record.get("img_path") for record in records if isinstance(record, dict)}:
        return [_issue("plate", "plate_evidence_incomplete", "fail",
                       detail="{} 张图只有 {} 条证据，或存在未覆盖的图片引用".format(
                           declared, len(records)))], []
    issues, exceptions = [], []
    for record in records:
        if not isinstance(record, dict):
            return [_issue("plate", "plate_metadata_invalid", "fail",
                           detail="plate_evidence 含有非对象记录")], []
        page = record.get("page")
        source_blocks = record.get("source_blocks") or []
        block_id = source_blocks[0].get("block_index") if source_blocks else None
        fields = dict(block_id=block_id, page=page,
                      reason=record.get("reason"),
                      required_action=["pairing_reviewed"])
        if record.get("status") == "pending_review":
            issues.append(_issue("plate", "plate_pending_review", "info", **fields))
            continue
        if _plate_non_content_record(record):
            # 无来源块区域：证据只证明「这一块不是内容图版」。接受记
            # plate_non_content_region 例外，不删记录、不改 metadata、也不算
            # 该区域成了合法 plate；缺 bbox 或证据不足一律留在 pending。
            # 证据必须带与本记录数值相等的 bbox：同页多区域只能逐条定向处置。
            record_bbox = record.get("bbox")
            expected_pages = {page}
            fields["bbox"] = record_bbox
            fields["required_action"] = [NON_CONTENT_REGION, "pairing_reviewed"]
            if _plate_bbox_ok(record_bbox):
                evidence = _match_evidence(
                    index, "pseudo_text", None, fields,
                    expected_pages=expected_pages,
                    actions={NON_CONTENT_REGION},
                    accept=_plate_region_filter(record_bbox))
                if evidence is None:
                    mismatch = _plate_region_bbox_mismatches(
                        index, page, record_bbox)
                    if mismatch:
                        fields["evidence_bbox_mismatch"] = mismatch
            else:
                # 非法 bbox 只能靠修记录处置：不拿证据豁免，但页码与实际 bbox 照记。
                fields["bbox_invalid"] = True
                fields["expected_pages"] = sorted(expected_pages)
                evidence = None
            if evidence and "pairing_reviewed" in (evidence.get("note") or ""):
                exceptions.append(_issue("plate", "plate_non_content_region",
                                         "accepted_exception", evidence=evidence,
                                         **fields))
            else:
                issues.append(_issue("plate", "plate_evidence_pending",
                                     "pending_evidence", **fields))
            continue
        evidence = _match_evidence(index, "pseudo_text", block_id, fields,
                                   expected_pages={page}, actions={"keep"})
        if evidence and record.get("sha256") \
                and evidence["sha256"] != record["sha256"]:
            fields["evidence_artifact_mismatch"] = {
                "expected_sha256": record["sha256"],
                "evidence_sha256": evidence["sha256"],
            }
            evidence = None
        if evidence and "pairing_reviewed" in (evidence.get("note") or ""):
            exceptions.append(_issue("plate", "plate_evidence_pending",
                                     "accepted_exception", evidence=evidence, **fields))
        else:
            issues.append(_issue("plate", "plate_evidence_pending",
                                 "pending_evidence", **fields))
    return issues, exceptions


def _heading_attachment_gate(ctx, index):
    from .heading_attachments import heading_state
    return ([_issue("structure", "heading_attachment_invalid", "pending_evidence",
                    reason=pending["reason"]) for pending in heading_state(ctx)["pending"]], [])


def _quality_gate(ctx, index):
    """三域与结构覆盖质量门：pass | fail | pending_evidence（缺信息 fail closed）。"""
    issues, exceptions = [], []
    for gate in (_footnote_gate, _contd_gate, _pseudo_gate,
                 _structure_coverage_gate, _source_block_coverage_gate,
                 _source_heading_lead_gate, _plate_gate, _heading_attachment_gate):
        found, accepted = gate(ctx, index)
        issues.extend(found)
        exceptions.extend(accepted)
    if any(issue["status"] == "fail" for issue in issues):
        status = "fail"
    elif any(issue["status"] == "pending_evidence" for issue in issues):
        status = "pending_evidence"
    else:
        status = "pass"
    unresolved = [issue for issue in issues
                  if issue["status"] in ("fail", "pending_evidence")]
    return {
        "status": status,
        "issues": issues,
        "unresolved": unresolved,
        "accepted_exceptions": exceptions,
    }


def _verify(ctx, params):
    compare_fn = _load_compare()
    if compare_fn is None:
        raise BcaError("exam.compare 不可用（需要在仓库根目录运行），无法验收")
    evidence_index = _evidence_index(ctx, params.get("domain_evidence"))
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
    gate = _quality_gate(ctx, evidence_index)
    if gate["status"] != "pass":
        accepted = False
        reasons.append("quality_gate={}（{} 个未决）".format(
            gate["status"], len(gate["unresolved"])))
    payload = {
        "accepted": accepted,
        "before": str(before_path),
        "after": str(after_path),
        "acceptance_reasons": reasons,
        "quality_gate": gate,
    }
    payload.update(result)
    return payload

# ---------------------------------------------------------------------------
# 工具：diagnose（判卷器体检）
# ---------------------------------------------------------------------------

@tool(
    name="diagnose",
    summary="判卷器体检：扫当前产物输出 findings + 全局健康摘要；"
            "可独立运行领域质量门（无需 exam 报告，缺证据保留 pending）",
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
        "include_quality_gate": {
            "type": "bool", "default": False,
            "desc": "是否运行与 verify 相同的领域质量门，无需 exam 报告；"
                    "返回真实 pass/fail/pending_evidence，整书验收另核实际产物",
        },
        "domain_evidence": {
            "type": "list[dict]", "required": False,
            "desc": "仅在 include_quality_gate=true 时使用；复用 verify 的逐块、动作、"
                    "页码、path、sha256 页图证据契约，路径须在当前 run_dir 内",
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
        "quality_gate": "可选 {status: pass|fail|pending_evidence, issues:list, "
                        "unresolved:list, accepted_exceptions:list}；"
                        "include_quality_gate=true 时运行，与 verify 共用门禁及证据校验",
        "source_heading_lead_coverage": "可选 {status,total,items,items_truncated}："
                        "原Stage1数字章号几何候选的来源身份与有效归属核销；只读待核，不自动修复",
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
    summary="验收器：对比改前/改后两份 exam 报告，给 ACCEPT/REJECT（不许变坏/新增嫌疑/召回退步）；"
            "另跑 footnote/contd/pseudo_text 三域质量门（缺页图证据一律 pending，不静默 pass）",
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
        "domain_evidence": {
            "type": "list[dict]",
            "required": False,
            "desc": "可选：三域质量门的页图证据 [{kind, block_id, note_block_id?, action,"
                    " page, path, sha256, note?, marker?}]。kind=footnote（页级续注/本来无号）/"
                    "footnote_shared/not_a_marker/continuation/contd/pseudo_text；"
                    "path 必须在 <run_dir> 内且 sha256 一致。page 必须与 finding 对齐："
                    "未绑/pseudo 限本页；共享注逐 claimant 取证，同块多 marker 的证据"
                    "必须另带对应 marker；编号 mismatch 不得豁免，"
                    "页图限对应 marker/注文页；页级续注限注文页/"
                    "前一页；contd 限相邻页。页级 footnote 逐注文取证，不接受一图清整页。"
                    "blocked/merge 必须实际处置后重扫，动作声明只会记为未应用证据。"
                    "continuation 只用于脚注未绑，contd 的 keep/merge/clear 必须用 "
                    "kind=contd。错页在 issues 中显式列出且不放行；缺省不传 = 不豁免。"
                    "no_marker_in_source 必须有非空 note 说明依据，且页图确实无 marker；"
                    "有 marker 必须实际恢复，不得以续注/无号豁免。页级审计元数据缺失 fail closed。"
                    "图版门：plate_evidence 记录满足 reason=image_without_source_block、"
                    "显式 source_blocks=[]、存在 img_path 且为 null、sha256=null、bbox 为 4 个"
                    "有限数值且 0<=x0<x1<=1000、0<=y0<y1<=1000 时，可用 kind=pseudo_text + "
                    "action=non_content_region 处置「这不是内容图版」（空白书页/装饰边缘）；"
                    "该动作不带 block_id（给了实际块 id 直接拒绝），且必须携带与被处置记录"
                    "数值完全相等的 bbox（同页多区域只能逐条定向，页级证据不放行）；"
                    "page 必须等于记录页、页图 path+sha256 照常校验、note 必须含 "
                    "pairing_reviewed；接受记 plate_non_content_region 例外（带实际 bbox），"
                    "不把区域算成合法 plate、不改 metadata；非法 bbox 保持 pending 并带 "
                    "bbox_invalid/expected_pages，超界整数不得变成内部错误。"
                    "其他动作仍须精确 block_id，None 不是通配符。"
                    "artifact 哈希不代替人工/模型核看内容",
        },
    },
    returns={
        "accepted": "bool（原 exam 比较结果 && quality_gate.status == pass）",
        "before": "str：改前报告路径",
        "after": "str：改后报告路径",
        "verdict": "IMPROVED | NO_CHANGE | REGRESSION",
        "toc_fixed/toc_broken/toc_still_fail/toc_missing": "list[str]",
        "prop_new/prop_resolved": "list[dict]",
        "recall_delta": "dict | null",
        "acceptance_reasons": "list[str]",
        "quality_gate": "{status: pass|fail|pending_evidence, issues: list, "
                        "unresolved: list, accepted_exceptions: list}"
                        "（issues 含不阻塞的 info；unresolved 仅 fail/pending_evidence，"
                        "勿用 len(issues) 当未决数。带 domain/kind/status/block_id/marker/"
                        "note_block_id/required_action/detail；expected_pages 是允许的页码并集，"
                        "页级处置以 expected_pages_by_action 的各动作页码为准；"
                        "evidence_page_mismatch 是错页图（若有）。accepted_exceptions 是"
                        "按块、动作及页码对齐的合法 artifact 所放行的项；"
                        "plate_non_content_region 是「该区域不是内容图版」的处置例外"
                        "（不带 block_id），不是合法 plate 的确认；不证明图像已核看）",
    },
    tags=("verify", "read"),
)
def verify(ctx, params):
    return _verify(ctx, params)

