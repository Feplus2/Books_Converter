"""structure_tools.py — 结构树读写：structure_get / structure_set。

- structure_get：读 <workdir>/structure.json（不写盘，可按顶层键/toc 区间截取）；
- structure_set：受控改结构树。只允许根键 toc_entries / metadata / front_matter /
  back_matter / noise_ranges；path 必须已存在（禁止新增数组元素/未知字段）；
  全量校验通过才一次性应用（all-or-nothing）；dry_run 默认 true，真写前自动快照。

path 语法：点号 + 下标，例如 'toc_entries[41].text'、'metadata.title'。
"""

from __future__ import annotations

import copy
import re

from .context import BcaError, write_json_atomic
from .registry import tool
from .safety_tools import create_snapshot

_STRUCTURE_NAME = "structure.json"

# 只允许改这些根键（engine/tree 等结构真值不走本工具）
_ROOT_KEYS = (
    "toc_entries",
    "metadata",
    "front_matter",
    "back_matter",
    "noise_ranges",
)

# structure_get 默认返回的顶层键（缺失时给空值，方便 LLM 判断）
_GET_KEYS = (
    "engine",
    "popo_blocks_file",
    "metadata",
    "toc_entries",
    "front_matter",
    "back_matter",
    "noise_ranges",
)

_ROOT_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)")
_KEY_RE = re.compile(r"\.([A-Za-z_][A-Za-z0-9_]*)")
_INDEX_RE = re.compile(r"\[(\d+)\]")


# ── 参数小工具 ──────────────────────────────────────────────────

def _require_str(params, key, default=None, allow_empty=False):
    value = params.get(key, default)
    if value is None:
        raise BcaError("缺少必填参数: {}".format(key))
    if not isinstance(value, str):
        raise BcaError("{} 必须是字符串".format(key))
    value = value.strip()
    if not value and not allow_empty:
        raise BcaError("{} 不能为空".format(key))
    return value


def _get_bool(params, key, default):
    value = params.get(key, default)
    if not isinstance(value, bool):
        raise BcaError("{} 必须是 bool（true/false）".format(key))
    return value


# ── path 解析 / 求值 ────────────────────────────────────────────

def _parse_structure_path(path):
    """把 'toc_entries[41].text' 解析成 ['toc_entries', 41, 'text']。"""
    if not isinstance(path, str) or not path.strip():
        raise BcaError("updates[].path 必须是非空字符串（例：'toc_entries[41].text'）")
    text = path.strip()
    m = _ROOT_RE.match(text)
    if m is None:
        raise BcaError("非法 path {!r}：应以根键开头".format(path))
    root = m.group(1)
    if root not in _ROOT_KEYS:
        raise BcaError(
            "path 根键只允许 {}；收到 {!r}".format("/".join(_ROOT_KEYS), root))
    parts = [root]
    pos = m.end()
    while pos < len(text):
        ch = text[pos]
        if ch == ".":
            km = _KEY_RE.match(text, pos)
            if km is None:
                raise BcaError("非法 path {!r}：'.' 后应跟字段名".format(path))
            parts.append(km.group(1))
            pos = km.end()
        elif ch == "[":
            im = _INDEX_RE.match(text, pos)
            if im is None:
                raise BcaError(
                    "非法 path {!r}：下标只能是非负整数，形如 [0]".format(path))
            parts.append(int(im.group(1)))
            pos = im.end()
        else:
            raise BcaError(
                "非法 path {!r}：位置 {} 处出现意外字符 {!r}".format(path, pos, ch))
    return parts


def _child(node, part, path, depth):
    if isinstance(part, int):
        if not isinstance(node, list):
            raise BcaError("path {!r} 第 {} 段是下标，但父级不是数组".format(path, depth + 1))
        if part >= len(node):
            raise BcaError(
                "path {!r} 下标越界：{} >= {}（不允许新增数组元素）".format(
                    path, part, len(node)))
        return node[part]
    if not isinstance(node, dict):
        raise BcaError("path {!r} 第 {} 段是字段名，但父级不是对象".format(path, depth + 1))
    if part not in node:
        raise BcaError(
            "path {!r} 不存在：缺少字段 {!r}（不允许新增未知字段）".format(path, part))
    return node[part]


def _get_leaf(data, parts, path):
    node = data
    for i, part in enumerate(parts[:-1]):
        node = _child(node, part, path, i)
    return _child(node, parts[-1], path, len(parts) - 1)


def _set_leaf(data, parts, value):
    node = data
    for part in parts[:-1]:
        node = node[part]
    node[parts[-1]] = value


def _check_no_overlap(paths):
    """拒绝互相嵌套的 path（如同时改 metadata 与 metadata.title），语义不可预测。"""
    parts_list = [_parse_structure_path(p) for p in paths]
    for i, a in enumerate(parts_list):
        for j, b in enumerate(parts_list):
            if i == j:
                continue
            shorter, longer = (a, b) if len(a) <= len(b) else (b, a)
            if len(shorter) < len(longer) and longer[:len(shorter)] == shorter:
                raise BcaError(
                    "updates 中 path 互相嵌套，拒绝执行: {!r} 是 {!r} 的祖先".format(
                        paths[i], paths[j]))


# ── structure_get ──────────────────────────────────────────────

@tool(
    name="structure_get",
    summary="读 structure.json（结构树/目录/前后页），不写盘",
    params={
        "keys": {"type": "list[str]", "required": False,
                 "desc": "只返回这些顶层键（可选，不传返回全部默认键）"},
        "toc_range": {"type": "list[int]", "required": False,
                      "desc": "只截取 toc_entries 的 [start,end] 闭区间（0-based）"},
    },
    returns={
        "engine": "str",
        "popo_blocks_file": "str",
        "metadata": "dict",
        "toc_entries": "list[{text, level, page}]",
        "front_matter": "list[{type, label, page_start, page_end, keep}]",
        "back_matter": "list[{type, label, page_start, page_end}]",
        "noise_ranges": "list",
        "available_top_keys": "list[str]",
    },
    tags=("structure", "read"),
)
def structure_get(ctx, params):
    data = ctx.structure
    available = list(data.keys())

    keys = params.get("keys")
    if keys is not None:
        if not isinstance(keys, list) or not keys:
            raise BcaError("keys 必须是非空字符串数组")
        for key in keys:
            if not isinstance(key, str):
                raise BcaError("keys 必须是字符串数组")
        unknown = [k for k in keys if k not in data]
        if unknown:
            raise BcaError(
                "keys 含未知顶层键 {}；可用: {}".format(
                    ", ".join(unknown), ", ".join(available)))

    toc_range = params.get("toc_range")
    if toc_range is not None:
        if (not isinstance(toc_range, (list, tuple)) or len(toc_range) != 2
                or any(isinstance(x, bool) or not isinstance(x, int)
                       for x in toc_range)):
            raise BcaError("toc_range 必须是 [start, end] 两个整数（闭区间，0-based）")
        start, end = int(toc_range[0]), int(toc_range[1])
        if start < 0 or end < start:
            raise BcaError(
                "toc_range 非法：[{}, {}]（需 0 <= start <= end）".format(start, end))
        if keys is not None and "toc_entries" not in keys:
            raise BcaError("给了 toc_range 但 keys 未包含 toc_entries，无法截取")
    else:
        start = end = None

    selected = list(keys) if keys is not None else list(_GET_KEYS)
    payload = {}
    for key in selected:
        value = data.get(key)
        if key == "toc_entries":
            value = value if isinstance(value, list) else []
            if start is not None:
                value = value[start:end + 1]
        elif key in ("front_matter", "back_matter", "noise_ranges"):
            value = value if isinstance(value, list) else []
        elif key == "metadata":
            value = value if isinstance(value, dict) else {}
        elif key in ("engine", "popo_blocks_file"):
            value = value if isinstance(value, str) else ""
        payload[key] = value
    payload["available_top_keys"] = available
    return payload


# ── structure_set ──────────────────────────────────────────────

@tool(
    name="structure_set",
    summary="受控修改 structure.json（目录/前后页/metadata/noise_ranges）",
    params={
        "updates": {"type": "list[{path, value}]", "required": True,
                    "desc": "要改的路径与值，path 必须已存在，例：toc_entries[41].text"},
        "reason": {"type": "str", "required": True, "desc": "为什么改（写审计日志）"},
        "dry_run": {"type": "bool", "required": False,
                    "desc": "true 只预览 diff 不写盘（默认 true）"},
    },
    returns={
        "dry_run": "bool",
        "changes": "list[{path, before, after}]",
        "backup": "str|null 快照名",
        "written": "bool",
    },
    tags=("structure", "write"),
)
def structure_set(ctx, params):
    updates = params.get("updates")
    if not isinstance(updates, list) or not updates:
        raise BcaError("updates 必须是非空数组")
    reason = _require_str(params, "reason")
    dry_run = _get_bool(params, "dry_run", True)

    parsed = []
    seen = set()
    for i, update in enumerate(updates):
        if not isinstance(update, dict):
            raise BcaError("updates[{}] 必须是对象 {{path, value}}".format(i))
        unknown = [k for k in update if k not in ("path", "value")]
        if unknown:
            raise BcaError(
                "updates[{}] 含未知字段 {}；只允许 path/value".format(
                    i, ", ".join(unknown)))
        if "path" not in update or "value" not in update:
            raise BcaError("updates[{}] 必须同时有 path 和 value".format(i))
        parts = _parse_structure_path(update["path"])
        if update["path"] in seen:
            raise BcaError("updates 中 path 重复: {!r}".format(update["path"]))
        seen.add(update["path"])
        parsed.append((update["path"], parts, update["value"]))
    _check_no_overlap([p[0] for p in parsed])

    data = copy.deepcopy(ctx.structure)

    # 全量校验 + 生成 diff（在副本上；任何一条非法都不落盘、不写快照）
    changes = []
    for path, parts, value in parsed:
        before = copy.deepcopy(_get_leaf(data, parts, path))
        _set_leaf(data, parts, copy.deepcopy(value))
        changes.append({"path": path, "before": before, "after": value})

    if dry_run:
        return {"dry_run": True, "changes": changes, "backup": None,
                "written": False}

    # 真写：快照 -> 原子写 -> 失效缓存 -> 审计
    snapshot = create_snapshot(
        ctx, label="structure_set", files=[_STRUCTURE_NAME])
    write_json_atomic(ctx.structure_path, data)
    ctx.invalidate()
    ctx.record_action(
        "structure_set", {"reason": reason, "paths": [p[0] for p in parsed]},
        "改 structure.json: {} 处（{}）".format(len(changes), reason),
        extra={"snapshot": snapshot["snapshot"], "snapshot_dir": snapshot["dir"]})
    return {"dry_run": False, "changes": changes,
            "backup": snapshot["snapshot"], "written": True,
            "backup_dir": snapshot["dir"]}
