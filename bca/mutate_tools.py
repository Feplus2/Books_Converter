"""mutate_tools.py — 受控改块：popo_update（update/unescape 两用）/ popo_remove / popo_insert。

纪律：
- dry_run 默认 true，只返回将要发生的改动；
- 真写前自动快照 popo_blocks.json（可 rollback 恢复）；
- popo_update：
  - op=update（默认）改块字段，字段白名单 _ALLOWED_FIELDS；改 content 必须给 evidence，
    只加风格注解（style/style_group）不需要 evidence；
  - op=unescape 保守机械反转义 MinerU 工件（'\\$'→'$'、'\\_'→'_'），逐字段判断、
    模糊则跳过（吸收旧 popo_unescape 工具，能力不丢）；
  - style 写入前过 popo.styles 白名单（is_allowed_style）；未知 style 非空 -> BcaError
    不写盘；空串/null = 清除字段；style_group 走 normalize_style_group 且超 64 字拒绝；
- popo_remove 先归档被移除块（archive/removed_blocks_*.jsonl，内容可找回）
  再快照、再移除；所有 id 必须存在，全量校验后 all-or-nothing；
- popo_insert 把 Stage1 里完好、被 Stage2 丢掉的块原样插回（content 只从
  Stage1 取，set 可覆盖 type/level 等字段）；全量校验后一次应用；
- 失败方向 = 不动作。
"""

from __future__ import annotations

import copy

from .context import BcaError, write_json_atomic
from .registry import tool
from .safety_tools import create_snapshot

_POPO_NAME = "popo_blocks.json"

# popo_update 允许修改的字段（白名单；其余字段拒绝，防止 Agent 乱改）
_ALLOWED_FIELDS = (
    "type",
    "level",
    "title_level",
    "source_label",
    "content",
    "bbox",
    "contd",
    "image",
    # 风格通道（第 5 场）：语义风格标注；写入前必须过 popo.styles 白名单
    "style",
    "style_group",
)

_UPDATE_OPS = ("update", "unescape")

_CONTENT_EVIDENCE_MSG = "改 content 必须给 evidence：说明从哪份材料原样取回"

#: style_group 上限（与 popo.styles.STYLE_GROUP_MAX_LEN 一致；超长拒绝写盘而不是静默丢弃）
_STYLE_GROUP_MAX_LEN = 64

#: 反转义白名单：只反转这两种 MinerU 转义工件
_ESCAPE_DOLLAR = "\\$"
_ESCAPE_UNDERSCORE = "\\_"
#: unescape 的 skipped 明细上限（no_escape 通常成百上千，只留计数+少量明细）
_MAX_SKIPPED_DETAIL = 300

_PREVIEW_CHARS = 200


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


def _truncate(text, limit=_PREVIEW_CHARS):
    text = "" if text is None else str(text)
    if len(text) > limit:
        return text[:limit] + "…"
    return text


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


def _parse_ids(raw, key):
    if not isinstance(raw, list) or not raw:
        raise BcaError("{} 必须是非空整数数组".format(key))
    ids = []
    seen = set()
    for item in raw:
        if not _is_int(item):
            raise BcaError("{} 必须是整数数组".format(key))
        if item in seen:
            raise BcaError("{} 有重复 id: {}".format(key, item))
        seen.add(item)
        ids.append(item)
    return ids


# ── 风格通道辅助（写侧校验；读侧判定在 popo/styles.py）───────

#: 清洗字段的哨兵：写入时把字段从块上移除（空串/null=清除）
_CLEAR_FIELD = object()


def _style_api():
    """懒加载 popo.styles（仓库根的 popo 包）；不可用时返回 None（style 写入被拒绝）。"""
    try:
        from popo import styles
    except Exception:  # noqa: BLE001 —— 依赖不可用是可控失败，不猜
        return None
    return styles


def _checked_style(value):
    """校验 style 写入值：None/空串 -> 清除；合法白名单 -> 规范名；其余 BcaError。"""
    if value is None:
        return _CLEAR_FIELD
    if not isinstance(value, str):
        raise BcaError(
            "style 必须是字符串或 null（null/空串=清除字段），收到 {}".format(
                type(value).__name__))
    text = value.strip()
    if not text:
        return _CLEAR_FIELD
    api = _style_api()
    if api is None:
        raise BcaError("popo.styles 不可用（需在仓库根目录运行），拒绝写入 style")
    if not api.is_allowed_style(text):
        allowed = ", ".join(sorted(api.ALLOWED_STYLES))
        raise BcaError(
            "未知 style {!r}，拒绝写盘；白名单: {}（空串/null=清除字段；"
            "拿不准不要标，宁可不标）".format(value, allowed))
    return api.normalize_style(text)


def _checked_style_group(value):
    """校验 style_group 写入值：None/空串 -> 清除；字符串去空白后 ≤64 字；其余 BcaError。"""
    if value is None:
        return _CLEAR_FIELD
    if not isinstance(value, str):
        raise BcaError(
            "style_group 必须是字符串或 null（null/空串=清除字段），收到 {}".format(
                type(value).__name__))
    text = value.strip()
    if not text:
        return _CLEAR_FIELD
    if len(text) > _STYLE_GROUP_MAX_LEN:
        raise BcaError("style_group 超过 {} 字符（收到 {} 字），拒绝写盘".format(
            _STYLE_GROUP_MAX_LEN, len(text)))
    api = _style_api()
    if api is None:
        raise BcaError("popo.styles 不可用（需在仓库根目录运行），拒绝写入 style_group")
    group = api.normalize_style_group(text)
    if group is None:
        raise BcaError("style_group 非法（规范化后为空/超长），拒绝写盘")
    return group


# ── popo_update：op=update ─────────────────────────────────────

def _popo_update(ctx, params):
    edits = params.get("edits")
    if not isinstance(edits, list) or not edits:
        raise BcaError("op=update 必须给非空 edits（要改的块与字段）")
    reason = _require_str(params, "reason")
    evidence = params.get("evidence")
    if evidence is not None and not isinstance(evidence, str):
        raise BcaError("evidence 必须是字符串")
    evidence = evidence.strip() if isinstance(evidence, str) else ""
    dry_run = _get_bool(params, "dry_run", True)

    # 全量校验（字段白名单/style 白名单/块存在性/证据），任何一条非法都不动作
    normalized = []
    for i, edit in enumerate(edits):
        if not isinstance(edit, dict):
            raise BcaError("edits[{}] 必须是对象 {{id, set}}".format(i))
        unknown = [k for k in edit if k not in ("id", "set")]
        if unknown:
            raise BcaError(
                "edits[{}] 含未知字段 {}；只允许 id/set".format(i, ", ".join(unknown)))
        if "id" not in edit or "set" not in edit:
            raise BcaError("edits[{}] 必须同时有 id 和 set".format(i))
        block_id = edit["id"]
        if not _is_int(block_id):
            raise BcaError("edits[{}].id 必须是整数".format(i))
        fields = edit["set"]
        if not isinstance(fields, dict) or not fields:
            raise BcaError("edits[{}].set 必须是非空对象".format(i))
        bad_fields = [k for k in fields if k not in _ALLOWED_FIELDS]
        if bad_fields:
            raise BcaError(
                "不允许修改字段 {}；允许: {}".format(
                    ", ".join(bad_fields), ", ".join(_ALLOWED_FIELDS)))
        if "content" in fields and not evidence:
            raise BcaError(_CONTENT_EVIDENCE_MSG)
        cleaned = {}
        for field, raw_value in fields.items():
            if field == "style":
                cleaned[field] = _checked_style(raw_value)
            elif field == "style_group":
                cleaned[field] = _checked_style_group(raw_value)
            else:
                cleaned[field] = raw_value
        normalized.append((block_id, cleaned))

    by_id = _index_blocks(ctx.popo_blocks)
    missing = sorted({block_id for block_id, _fields in normalized
                      if block_id not in by_id})
    if missing:
        raise BcaError("块不存在: {}（未做任何改动）".format(
            ", ".join(str(i) for i in missing)))

    # 在副本上应用，生成 before/after diff（清除字段：after=null）
    work = copy.deepcopy(ctx.popo_blocks)
    work_by_id = _index_blocks(work)
    changes = []
    for block_id, fields in normalized:
        block = work_by_id[block_id]
        for field, value in fields.items():
            if value is _CLEAR_FIELD:
                changes.append({"id": block_id, "field": field,
                                "before": copy.deepcopy(block.get(field)),
                                "after": None})
                block.pop(field, None)
            else:
                changes.append({"id": block_id, "field": field,
                                "before": copy.deepcopy(block.get(field)),
                                "after": copy.deepcopy(value)})
                block[field] = copy.deepcopy(value)

    if dry_run:
        return {"dry_run": True, "changes": changes, "backup": None,
                "written": False}

    snapshot = create_snapshot(ctx, label="popo_update", files=[_POPO_NAME])
    write_json_atomic(ctx.popo_blocks_path, work)
    ctx.invalidate()
    ctx.record_action(
        "popo_update",
        {"op": "update", "reason": reason, "evidence": evidence,
         "ids": sorted({block_id for block_id, _f in normalized})},
        "改 popo 块 {} 处（{}）".format(len(changes), reason),
        extra={"snapshot": snapshot["snapshot"], "snapshot_dir": snapshot["dir"]})
    return {"dry_run": False, "changes": changes,
            "backup": snapshot["snapshot"], "written": True,
            "backup_dir": snapshot["dir"]}


# ── popo_update：op=unescape（吸收旧 popo_unescape）───────────

def _unescape_text(text):
    """返回 (new_text, skip_reason)；skip_reason 非 None 表示不动作。"""
    has_dollar = _ESCAPE_DOLLAR in text
    has_underscore = _ESCAPE_UNDERSCORE in text
    if not has_dollar and not has_underscore:
        return None, "no_escape"
    if has_dollar:
        # 去掉 '\\$' 工件后仍有裸 '$' -> 可能是行内数学混排，机械替换不安全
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


def _popo_unescape(ctx, params):
    ids = params.get("ids")
    requested_ids = _parse_ids(ids, "ids") if ids is not None else None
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
        if not isinstance(block, dict):  # 数据异常块不动作
            skipped.append({"id": None, "field": None, "reason": "block_not_object"})
            continue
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

    snapshot = create_snapshot(ctx, label="popo_update:unescape",
                               files=[_POPO_NAME])
    write_json_atomic(ctx.popo_blocks_path, work)
    ctx.invalidate()
    ctx.record_action(
        "popo_update",
        {"op": "unescape", "reason": reason, "evidence": evidence,
         "ids": sorted({change["id"] for change in changes})},
        "反转义 popo 字段 {} 处（{}）".format(len(changes), reason),
        extra={"snapshot": snapshot["snapshot"], "snapshot_dir": snapshot["dir"]})
    return {"dry_run": False, "changes": changes, **skip_meta,
            "backup": snapshot["snapshot"], "written": True,
            "backup_dir": snapshot["dir"]}


# ── popo_update：一个工具两用（op=update|unescape）─────────────

_POPO_UPDATE_ONLY_PARAMS = ("edits",)
_POPO_UNESCAPE_ONLY_PARAMS = ("ids", "fields")


def _update_op(params):
    op = params.get("op", "update")
    if not isinstance(op, str):
        raise BcaError("op 必须是字符串（update/unescape），收到 {}".format(
            type(op).__name__))
    op = op.strip()
    if op not in _UPDATE_OPS:
        raise BcaError("op 只允许 {}，收到 {!r}".format("/".join(_UPDATE_OPS), op))
    return op


@tool(
    name="popo_update",
    summary="受控改 popo：op=update 改块字段（type/level/content/bbox/style/style_group 等，"
            "改 content 要 evidence，style 过白名单）/ op=unescape 保守机械反转义 MinerU 工件",
    params={
        "op": {"type": "str", "required": False, "default": "update",
               "enum": ["update", "unescape"],
               "desc": "update=改块字段（默认）；unescape=保守机械反转义（'\\$'→'$'、'\\_'→'_'）"},
        "edits": {"type": "list[{id, set}]", "required": False,
                  "desc": "仅 op=update：要改的块与字段，例：[{id: 123, set: {level: 2}}]；"
                          "style/style_group 传 null 或空串=清除字段"},
        "ids": {"type": "list[int]", "required": False,
                "desc": "仅 op=unescape：只处理这些块 id（缺省扫描全部块）"},
        "fields": {"type": "list[str]", "required": False, "default": ["content"],
                   "desc": "仅 op=unescape：要处理的文本字段（默认 ['content']）"},
        "reason": {"type": "str", "required": True, "desc": "为什么改（写审计日志）"},
        "evidence": {"type": "str", "required": False,
                     "desc": "证据定位；op=update 改 content 时必填，op=unescape 时必填"},
        "dry_run": {"type": "bool", "required": False,
                    "desc": "true 只预览 diff 不写盘（默认 true）"},
    },
    returns={
        "op": "str：update|unescape（回显本次操作）",
        "dry_run": "bool",
        "changes": "list[{id, field, before, after}]；清除字段时 after=null",
        "backup": "str|null 快照名",
        "written": "bool",
        "backup_dir": "str（真写时的快照目录）",
        "skipped": "list[{id, field, reason}]（unescape；no_escape/ambiguous_math/"
                   "field_missing，非 no_escape 优先保留、上限 300）",
        "skipped_counts": "dict reason -> count（unescape）",
        "skipped_total": "int 跳过字段总数（unescape）",
        "skipped_truncated": "bool skipped 明细是否被截断（unescape）",
        "note": "str（unescape 没有可安全反转义字段时的说明）",
    },
    tags=("popo", "text", "write"),
)
def popo_update(ctx, params):
    op = _update_op(params)
    if op == "update":
        given = [name for name in _POPO_UNESCAPE_ONLY_PARAMS if name in params]
        if given:
            raise BcaError("op=update 不接受参数 {}（属于 unescape；未知参数一律拒绝）".format(
                ", ".join(given)))
        payload = _popo_update(ctx, params)
    else:
        given = [name for name in _POPO_UPDATE_ONLY_PARAMS if name in params]
        if given:
            raise BcaError("op=unescape 不接受参数 {}（属于 update；未知参数一律拒绝）".format(
                ", ".join(given)))
        payload = _popo_unescape(ctx, params)
    payload["op"] = op
    return payload


# ── popo_remove ────────────────────────────────────────────────

@tool(
    name="popo_remove",
    summary="归档后移除 popo 块（幻影页眉/重复块），内容可在 archive 找回",
    params={
        "ids": {"type": "list[int]", "required": True, "desc": "要移除的块 id"},
        "reason": {"type": "str", "required": True, "desc": "为什么移除（写归档+审计）"},
        "evidence": {"type": "str", "required": True,
                     "desc": "证据定位（为什么判定它是幻影/内容在哪可找回）"},
        "dry_run": {"type": "bool", "required": False,
                    "desc": "true 只预览不写盘（默认 true）"},
    },
    returns={
        "dry_run": "bool",
        "removed": "list[{id, page, type, content}]",
        "archive_path": "str|null 归档 jsonl 路径",
        "backup": "str|null 快照名",
        "written": "bool",
    },
    tags=("popo", "write"),
)
def popo_remove(ctx, params):
    ids = _parse_ids(params.get("ids"), "ids")
    reason = _require_str(params, "reason")
    evidence = _require_str(params, "evidence")
    dry_run = _get_bool(params, "dry_run", True)

    by_id = _index_blocks(ctx.popo_blocks)
    missing = sorted(block_id for block_id in ids if block_id not in by_id)
    if missing:
        raise BcaError("块不存在: {}（未做任何改动，也未归档）".format(
            ", ".join(str(i) for i in missing)))

    targets = [by_id[block_id] for block_id in ids]
    removed = [{"id": block["id"], "page": block.get("page"),
                "type": block.get("type", ""),
                "content": _truncate(block.get("content", ""))}
               for block in targets]

    if dry_run:
        return {"dry_run": True, "removed": removed, "archive_path": None,
                "backup": None, "written": False}

    # 先归档（内容可在 archive 找回），再快照，再移除
    archive_path = ctx.save_removed_blocks(targets, reason, evidence)
    snapshot = create_snapshot(ctx, label="popo_remove", files=[_POPO_NAME])
    removed_ids = {block["id"] for block in targets}
    remaining = [block for block in ctx.popo_blocks
                 if block.get("id") not in removed_ids]
    write_json_atomic(ctx.popo_blocks_path, remaining)
    ctx.invalidate()
    ctx.record_action(
        "popo_remove",
        {"reason": reason, "evidence": evidence, "ids": ids},
        "移除 popo 块 {} 个（{}）".format(len(targets), reason),
        extra={"snapshot": snapshot["snapshot"], "snapshot_dir": snapshot["dir"],
               "archive_path": archive_path})
    return {"dry_run": False, "removed": removed, "archive_path": archive_path,
            "backup": snapshot["snapshot"], "written": True,
            "backup_dir": snapshot["dir"], "reason": reason}


# ── popo_insert ────────────────────────────────────────────────

_INSERT_DEFAULT_BBOX = [0, 0, 1, 1]

# popo_insert 的 set 白名单：popo_update 允许字段 + page（新块可直接指定页码）
_INSERT_FIELDS = _ALLOWED_FIELDS + ("page",)


def _normalize_stage1_bbox(raw_bbox):
    """Stage1 bbox -> popo 0-1 坐标（max>1 视为千分坐标除以 1000）。"""
    if not isinstance(raw_bbox, (list, tuple)) or len(raw_bbox) != 4:
        return list(_INSERT_DEFAULT_BBOX)
    try:
        coords = [float(value) for value in raw_bbox]
    except (TypeError, ValueError):
        return list(_INSERT_DEFAULT_BBOX)
    if max(coords) > 1:
        coords = [value / 1000.0 for value in coords]
    return coords


def _parse_insert_position(item_index, position, popo_ids):
    """position 三选一：{before_id} / {after_id} / {append:true}。"""
    if not isinstance(position, dict):
        return None, "items[{}].position 必须是对象".format(item_index)
    unknown = [k for k in position if k not in ("before_id", "after_id", "append")]
    if unknown:
        return None, "items[{}].position 含未知字段 {}；只允许 before_id/after_id/append".format(
            item_index, ", ".join(unknown))
    given = [k for k in ("before_id", "after_id", "append") if k in position]
    if len(given) != 1:
        return None, "items[{}].position 必须且只能给 before_id/after_id/append 之一".format(
            item_index)
    key = given[0]
    if key == "append":
        if position["append"] is not True:
            return None, "items[{}].position.append 必须为 true".format(item_index)
        return {"append": True}, None
    target_id = position[key]
    if not _is_int(target_id):
        return None, "items[{}].position.{} 必须是整数块 id".format(item_index, key)
    if target_id not in popo_ids:
        return None, "items[{}].position.{} 指向的块不存在: {}".format(
            item_index, key, target_id)
    return {key: target_id}, None


@tool(
    name="popo_insert",
    summary="把 Stage1 里完好、但被 Stage2 丢掉的块原样插回 popo_blocks（可定位插入）",
    params={
        "items": {"type": "list[{stage1_idx, position, set?}]", "required": True,
                  "desc": "要插回的 Stage1 块：stage1_idx 必填；position 三选一 "
                          "(before_id / after_id / append:true)；set 可选字段覆盖"},
        "reason": {"type": "str", "required": True, "desc": "为什么插回（写审计日志）"},
        "evidence": {"type": "str", "required": True,
                     "desc": "证据定位（该块在 Stage1 的哪份材料、为什么判定被丢）"},
        "dry_run": {"type": "bool", "required": False,
                    "desc": "true 只预览不写盘（默认 true）"},
    },
    returns={
        "dry_run": "bool",
        "inserted": "list[{new_id, stage1_idx, page, type, level, content}]",
        "backup": "str|null 快照名",
        "written": "bool",
    },
    tags=("popo", "write"),
)
def popo_insert(ctx, params):
    items = params.get("items")
    if not isinstance(items, list) or not items:
        raise BcaError("items 必须是非空数组")
    reason = _require_str(params, "reason")
    evidence = _require_str(params, "evidence")
    dry_run = _get_bool(params, "dry_run", True)

    stage1 = ctx.discover_stage1()
    stage1_blocks = stage1.get("content_list") or []
    blocks = ctx.popo_blocks
    by_id = _index_blocks(blocks)

    errors = []
    normalized = []
    seen_stage1 = set()
    for i, item in enumerate(items):
        if not isinstance(item, dict):
            errors.append("items[{}] 必须是对象".format(i))
            continue
        unknown = [k for k in item if k not in ("stage1_idx", "position", "set")]
        if unknown:
            errors.append("items[{}] 含未知字段 {}；只允许 stage1_idx/position/set".format(
                i, ", ".join(unknown)))
            continue
        if "stage1_idx" not in item or "position" not in item:
            errors.append("items[{}] 必须同时有 stage1_idx 和 position".format(i))
            continue
        stage1_idx = item["stage1_idx"]
        if not _is_int(stage1_idx):
            errors.append("items[{}].stage1_idx 必须是整数".format(i))
            continue
        if stage1_idx < 0 or stage1_idx >= len(stage1_blocks):
            errors.append(
                "items[{}].stage1_idx 越界: {}（Stage1 共 {} 块，合法范围 0..{}）".format(
                    i, stage1_idx, len(stage1_blocks), len(stage1_blocks) - 1))
            continue
        source = stage1_blocks[stage1_idx]
        if not isinstance(source, dict):
            errors.append("items[{}] 的 Stage1 块不是对象".format(i))
            continue
        text = source.get("text")
        if not isinstance(text, str) or not text.strip():
            errors.append("items[{}] 的 Stage1 块文本为空（idx {}），拒绝插回".format(
                i, stage1_idx))
            continue
        if stage1_idx in seen_stage1:
            errors.append("items[{}].stage1_idx 重复: {}".format(i, stage1_idx))
            continue
        seen_stage1.add(stage1_idx)
        position, position_error = _parse_insert_position(i, item["position"], by_id)
        if position_error:
            errors.append(position_error)
            continue
        override = item.get("set", {})
        if not isinstance(override, dict):
            errors.append("items[{}].set 必须是对象".format(i))
            continue
        bad_fields = [k for k in override if k not in _INSERT_FIELDS]
        if bad_fields:
            errors.append(
                "items[{}].set 不允许字段 {}；允许: {}".format(
                    i, ", ".join(bad_fields), ", ".join(_INSERT_FIELDS)))
            continue
        normalized.append({
            "item_index": i,
            "stage1_idx": stage1_idx,
            "source": source,
            "position": position,
            "set": override,
        })
    if errors:
        raise BcaError("popo_insert 校验失败（未做任何改动）: " + "；".join(errors))

    blank_ids = [b["id"] for b in blocks if _is_int(b.get("id"))]
    next_id = (max(blank_ids) if blank_ids else 0) + 1

    work = copy.deepcopy(blocks)
    inserted = []
    for spec in normalized:
        source = spec["source"]
        override = spec["set"]
        stage1_idx = spec["stage1_idx"]
        try:
            default_page = int(source.get("page_idx") or 0) + 1
        except (TypeError, ValueError):
            default_page = 1
        page = override.get("page", default_page)
        content = override.get("content", source.get("text"))
        block_type = override.get("type", "text")
        level = override.get("level", -1)
        title_level = override.get("title_level", None)
        source_label = override.get("source_label", source.get("type") or "text")
        bbox = copy.deepcopy(override.get("bbox",
                                          _normalize_stage1_bbox(source.get("bbox"))))
        new_block = {
            "type": block_type,
            "content": content,
            "bbox": bbox,
            "source_label": source_label,
            "source_id": "{}:{}".format(ctx.book, stage1_idx),
            "title_level": title_level,
            "page": page,
            "id": next_id,
            "contd": override.get("contd", -1),
            "level": level,
            "image": override.get("image", -1),
        }
        position = spec["position"]
        if "append" in position:
            work.append(new_block)
        else:
            key = "before_id" if "before_id" in position else "after_id"
            target_id = position[key]
            target_index = None
            for index, block in enumerate(work):
                if block.get("id") == target_id:
                    target_index = index
                    break
            if target_index is None:
                raise BcaError(
                    "内部错误：插入目标块消失 {}（未写盘）".format(target_id))
            offset = 0 if key == "before_id" else 1
            work.insert(target_index + offset, new_block)
        inserted.append({
            "new_id": next_id,
            "stage1_idx": stage1_idx,
            "page": page,
            "type": block_type,
            "level": level,
            "content": _truncate(content),
        })
        next_id += 1

    if dry_run:
        return {"dry_run": True, "inserted": inserted, "backup": None,
                "written": False}

    snapshot = create_snapshot(ctx, label="popo_insert", files=[_POPO_NAME])
    write_json_atomic(ctx.popo_blocks_path, work)
    ctx.invalidate()
    ctx.record_action(
        "popo_insert",
        {"reason": reason, "evidence": evidence,
         "stage1_idxs": [spec["stage1_idx"] for spec in normalized]},
        "插回 popo 块 {} 个（{}）".format(len(inserted), reason),
        extra={"snapshot": snapshot["snapshot"], "snapshot_dir": snapshot["dir"]})
    return {"dry_run": False, "inserted": inserted,
            "backup": snapshot["snapshot"], "written": True,
            "backup_dir": snapshot["dir"]}
