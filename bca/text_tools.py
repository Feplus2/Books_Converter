r"""text_tools.py — 文本加工损伤修复：popo_unescape（保守机械反转义）。

纪律：
- 只做白名单机械替换：'\$' -> '$'、'\_' -> '_'，绝不生成式改写、绝不改别的字符；
- 失败方向 = 不动作：逐字段判断，文本里同时存在"未转义 $"（可能是行内数学）
  就跳过该字段（reason='ambiguous_math'）；没有转义工件就跳过（'no_escape'）；
- dry_run 默认 true；真写前自动快照 popo_blocks.json，可 rollback。
"""

from __future__ import annotations

import copy

from .context import BcaError, write_json_atomic
from .registry import tool
from .safety_tools import create_snapshot

_POPO_NAME = "popo_blocks.json"

# 白名单：只反转这两种 MinerU 转义工件
_ESCAPE_DOLLAR = "\\$"
_ESCAPE_UNDERSCORE = "\\_"

# skipped 明细上限（no_escape 通常成百上千，只留计数 + 少量明细，防输出爆炸）
_MAX_SKIPPED_DETAIL = 300


# ── 参数小工具 ──────────────────────────────────────────────────

def _require_str(params, key, default=None):
    value = params.get(key, default)
    if value is None:
        raise BcaError("缺少必填参数: {}".format(key))
    if not isinstance(value, str):
        raise BcaError("{} 必须是字符串".format(key))
    value = value.strip()
    if not value:
        raise BcaError("{} 不能为空".format(key))
    return value


def _get_bool(params, key, default):
    value = params.get(key, default)
    if not isinstance(value, bool):
        raise BcaError("{} 必须是 bool（true/false）".format(key))
    return value


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _index_blocks(blocks):
    by_id = {}
    duplicates = []
    for block in blocks:
        if not isinstance(block, dict) or not _is_int(block.get("id")):
            continue
        block_id = block["id"]
        if block_id in by_id:
            duplicates.append(block_id)
            continue
        by_id[block_id] = block
    if duplicates:
        raise BcaError("popo_blocks.json 存在重复 id {}，拒绝改动（数据异常）".format(
            sorted(set(duplicates))))
    return by_id


def _parse_ids(raw):
    if not isinstance(raw, list) or not raw:
        raise BcaError("ids 必须是非空整数数组（不传则扫描全部块）")
    ids = []
    seen = set()
    for item in raw:
        if not _is_int(item):
            raise BcaError("ids 必须是整数数组")
        if item in seen:
            raise BcaError("ids 有重复 id: {}".format(item))
        seen.add(item)
        ids.append(item)
    return ids


# ── 反转义规则 ─────────────────────────────────────────────────

def _unescape_text(text):
    """返回 (new_text, skip_reason)；skip_reason 非 None 表示不动作。"""
    has_dollar = _ESCAPE_DOLLAR in text
    has_underscore = _ESCAPE_UNDERSCORE in text
    if not has_dollar and not has_underscore:
        return None, "no_escape"
    if has_dollar:
        # 去掉 '\$' 工件后仍有裸 '$' -> 可能是行内数学混排，机械替换不安全
        if "$" in text.replace(_ESCAPE_DOLLAR, ""):
            return None, "ambiguous_math"
    new_text = text.replace(_ESCAPE_DOLLAR, "$").replace(_ESCAPE_UNDERSCORE, "_")
    if new_text == text:
        return None, "no_escape"
    return new_text, None


def _summarize_skipped(skipped):
    """skipped 摘要：非 no_escape 优先保留明细，no_escape 只留计数+少量样本。"""
    counts = {}
    for item in skipped:
        counts[item["reason"]] = counts.get(item["reason"], 0) + 1
    detailed = [item for item in skipped if item["reason"] != "no_escape"]
    routine = [item for item in skipped if item["reason"] == "no_escape"]
    room = max(_MAX_SKIPPED_DETAIL - len(detailed), 0)
    kept = detailed + routine[:room]
    return kept, counts, len(kept) < len(skipped)


# ── popo_unescape ──────────────────────────────────────────────

@tool(
    name="popo_unescape",
    summary="保守机械反转义 MinerU 工件（'\\$' -> '$'、'\\_' -> '_'），逐字段判断、模糊则跳过",
    params={
        "ids": {"type": "list[int]", "required": False,
                "desc": "只处理这些块 id（可选，缺省扫描全部块）"},
        "fields": {"type": "list[str]", "required": False,
                   "desc": "要处理的文本字段，默认 ['content']"},
        "reason": {"type": "str", "required": True, "desc": "为什么改（写审计日志）"},
        "evidence": {"type": "str", "required": True,
                     "desc": "证据定位（工件来自 MinerU 转义、原文在哪可核对）"},
        "dry_run": {"type": "bool", "required": False,
                    "desc": "true 只预览 diff 不写盘（默认 true）"},
    },
    returns={
        "dry_run": "bool",
        "changes": "list[{id, field, before, after}]",
        "skipped": "list[{id, field, reason}]（no_escape/ambiguous_math/field_missing，"
                   "非 no_escape 优先保留、上限 300）",
        "skipped_counts": "dict reason -> count",
        "skipped_total": "int 跳过字段总数",
        "skipped_truncated": "bool skipped 明细是否被截断",
        "backup": "str|null 快照名",
        "written": "bool",
    },
    tags=("text", "write"),
)
def popo_unescape(ctx, params):
    ids = params.get("ids")
    requested_ids = _parse_ids(ids) if ids is not None else None
    fields = params.get("fields", ["content"])
    if not isinstance(fields, list) or not fields:
        raise BcaError("fields 必须是非空字符串数组")
    clean_fields = []
    for field in fields:
        if not isinstance(field, str) or not field.strip():
            raise BcaError("fields 必须是非空字符串数组")
        field = field.strip()
        if field not in clean_fields:
            clean_fields.append(field)
    reason = _require_str(params, "reason")
    evidence = _require_str(params, "evidence")
    dry_run = _get_bool(params, "dry_run", True)

    blocks = ctx.popo_blocks
    by_id = _index_blocks(blocks)
    if requested_ids is not None:
        missing = sorted(block_id for block_id in requested_ids
                         if block_id not in by_id)
        if missing:
            raise BcaError("块不存在: {}（未做任何改动）".format(
                ", ".join(str(i) for i in missing)))
        targets = [by_id[block_id] for block_id in requested_ids]
    else:
        targets = list(blocks)

    changes = []
    skipped = []
    for block in targets:
        block_id = block.get("id")
        for field in clean_fields:
            value = block.get(field)
            if not isinstance(value, str):
                skipped.append({"id": block_id, "field": field,
                                "reason": "field_missing"})
                continue
            new_value, skip_reason = _unescape_text(value)
            if skip_reason is not None:
                skipped.append({"id": block_id, "field": field,
                                "reason": skip_reason})
                continue
            changes.append({"id": block_id, "field": field,
                            "before": value, "after": new_value})

    skipped_detail, skipped_counts, skipped_truncated = _summarize_skipped(skipped)
    skip_meta = {"skipped": skipped_detail,
                 "skipped_counts": skipped_counts,
                 "skipped_total": len(skipped),
                 "skipped_truncated": skipped_truncated}

    if dry_run:
        return {"dry_run": True, "changes": changes, **skip_meta,
                "backup": None, "written": False}

    if not changes:
        return {"dry_run": False, "changes": [], **skip_meta,
                "backup": None, "written": False,
                "note": "没有可安全反转义的字段，未写盘"}

    work = copy.deepcopy(blocks)
    work_by_id = _index_blocks(work)
    for change in changes:
        work_by_id[change["id"]][change["field"]] = change["after"]

    snapshot = create_snapshot(ctx, label="popo_unescape", files=[_POPO_NAME])
    write_json_atomic(ctx.popo_blocks_path, work)
    ctx.invalidate()
    ctx.record_action(
        "popo_unescape",
        {"reason": reason, "evidence": evidence,
         "ids": sorted({change["id"] for change in changes})},
        "反转义 popo 字段 {} 处（{}）".format(len(changes), reason),
        extra={"snapshot": snapshot["snapshot"], "snapshot_dir": snapshot["dir"]})
    return {"dry_run": False, "changes": changes, **skip_meta,
            "backup": snapshot["snapshot"], "written": True,
            "backup_dir": snapshot["dir"]}
