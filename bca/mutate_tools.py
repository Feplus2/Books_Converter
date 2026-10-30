"""mutate_tools.py — 受控改块：popo_update / popo_remove / popo_insert。

纪律：
- dry_run 默认 true，只返回将要发生的改动；
- 真写前自动快照 popo_blocks.json（可 rollback 恢复）；
- popo_update 改 content 必须给 evidence（说明从哪份材料原样取回）；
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
)

_CONTENT_EVIDENCE_MSG = "改 content 必须给 evidence：说明从哪份材料原样取回"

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


# ── popo_update ────────────────────────────────────────────────

@tool(
    name="popo_update",
    summary="受控修改 popo 块字段（type/level/content/bbox 等），带证据要求",
    params={
        "edits": {"type": "list[{id, set}]", "required": True,
                  "desc": "要改的块与字段，例：[{id: 123, set: {level: 2}}]"},
        "reason": {"type": "str", "required": True, "desc": "为什么改（写审计日志）"},
        "evidence": {"type": "str", "required": False,
                     "desc": "证据定位；改 content 时必填（从哪份材料原样取回）"},
        "dry_run": {"type": "bool", "required": False,
                    "desc": "true 只预览 diff 不写盘（默认 true）"},
    },
    returns={
        "dry_run": "bool",
        "changes": "list[{id, field, before, after}]",
        "backup": "str|null 快照名",
        "written": "bool",
    },
    tags=("popo", "write"),
)
def popo_update(ctx, params):
    edits = params.get("edits")
    if not isinstance(edits, list) or not edits:
        raise BcaError("edits 必须是非空数组")
    reason = _require_str(params, "reason")
    evidence = params.get("evidence")
    if evidence is not None and not isinstance(evidence, str):
        raise BcaError("evidence 必须是字符串")
    evidence = evidence.strip() if isinstance(evidence, str) else ""
    dry_run = _get_bool(params, "dry_run", True)

    # 全量校验（字段白名单/块存在性/证据），任何一条非法都不动作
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
        normalized.append((block_id, fields))

    by_id = _index_blocks(ctx.popo_blocks)
    missing = sorted({block_id for block_id, _fields in normalized
                      if block_id not in by_id})
    if missing:
        raise BcaError("块不存在: {}（未做任何改动）".format(
            ", ".join(str(i) for i in missing)))

    # 在副本上应用，生成 before/after diff
    work = copy.deepcopy(ctx.popo_blocks)
    work_by_id = _index_blocks(work)
    changes = []
    for block_id, fields in normalized:
        block = work_by_id[block_id]
        for field, value in fields.items():
            changes.append({"id": block_id, "field": field,
                            "before": copy.deepcopy(block.get(field)),
                            "after": value})
            block[field] = copy.deepcopy(value)

    if dry_run:
        return {"dry_run": True, "changes": changes, "backup": None,
                "written": False}

    snapshot = create_snapshot(ctx, label="popo_update", files=[_POPO_NAME])
    write_json_atomic(ctx.popo_blocks_path, work)
    ctx.invalidate()
    ctx.record_action(
        "popo_update",
        {"reason": reason, "evidence": evidence,
         "ids": sorted({block_id for block_id, _f in normalized})},
        "改 popo 块 {} 处（{}）".format(len(changes), reason),
        extra={"snapshot": snapshot["snapshot"], "snapshot_dir": snapshot["dir"]})
    return {"dry_run": False, "changes": changes,
            "backup": snapshot["snapshot"], "written": True,
            "backup_dir": snapshot["dir"]}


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
