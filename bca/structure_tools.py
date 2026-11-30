"""structure_tools.py — 结构树读写：structure_get / structure_set / structure_rebuild。

- structure_get：读 <workdir>/structure.json（不写盘，可按顶层键/toc 区间截取）；
- structure_set：受控改结构树。只允许根键 toc_entries / metadata / front_matter /
  back_matter / noise_ranges / heading_attachments；原路径必须已存在。
  heading_attachments仅整根替换（可首次创建/置空），严格校验身份、证据和冲突；
  证据封存书内hash资产，快照记录新增资产，事务异常回退；
  全量校验通过才一次性应用（all-or-nothing）；dry_run 默认 true，真写前自动快照。
- structure_rebuild：以当前 popo 块表为唯一输入，确定性重建 structure.json 的
  tree（解决审计 H3：BCA 改过块表后 tree 旧化）。只替换 tree 一个键，其它键原样
  保留；直接复用管线自己的 popo.build_tree（节点 schema 与 Stage2 产物完全一致）；
  层级证据主源按信息量选择（title_level 或 level，另一源兜底）→（use_toc 时）同文 toc
  条目；失败方向=不动作。

path 语法：点号 + 下标，例如 'toc_entries[41].text'、'metadata.title'。
"""

from __future__ import annotations

import copy
import re
from pathlib import Path

from heading_attachments import (validate_heading_attachments, checked_sealed_evidence,
                                 sealed_evidence_path, EVIDENCE_DIR)

from .context import BcaError, write_json_atomic
from .pdf_tools import squash_fold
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
    "heading_attachments",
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
    "heading_attachments",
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
        "heading_attachments": "list：显式先导标签关系，未建字段时默认空列表",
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
        elif key in ("front_matter", "back_matter", "noise_ranges", "heading_attachments"):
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
    summary="受控修改结构；heading_attachments可声明同页相邻先导标签属于既有部/章标题",
    params={
        "updates": {"type": "list[{path, value}]", "required": True,
                    "desc": "原路径须存在；heading_attachments仅整根列表替换(可首次创建/置空删除)。"
                            "每项{version:1,source_id,target_source_id,source_sha256,target_sha256,page,"
                            "layout:single_column_horizontal,note,evidence:{kind:page_image,path,sha256,page}}。"
                            "身份/hash从popo_list读取；先读源页。限同页相邻双块、标签在主标题上方，"
                            "正文部/章目标，禁止contd/绑定/样式/锚定冲突；保留原文字块，"
                            "可直接引用type=title的标签，无需先降级；不要改source_label/type/level来配合关系。"
                            "三格式将标签置于主标题前，不另建nav。页图路径限run_dir，真写封存书内证据。"},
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
        if parts[0] == "heading_attachments" and len(parts) != 1:
            raise BcaError("heading_attachments 只允许整根列表替换")
        if update["path"] in seen:
            raise BcaError("updates 中 path 重复: {!r}".format(update["path"]))
        seen.add(update["path"])
        parsed.append((update["path"], parts, update["value"]))
    _check_no_overlap([p[0] for p in parsed])

    ctx.invalidate()
    data = copy.deepcopy(ctx.structure)

    # 全量校验 + 生成 diff（在副本上；任何一条非法都不落盘、不写快照）
    changes = []
    for path, parts, value in parsed:
        before = (copy.deepcopy(data.get("heading_attachments", []))
                  if parts == ["heading_attachments"] else
                  copy.deepcopy(_get_leaf(data, parts, path)))
        _set_leaf(data, parts, copy.deepcopy(value))
        changes.append({"path": path, "before": before, "after": value})

    # Resolve all declarations before any snapshot or book file write, including
    # changes to body boundaries/toc in the same request.
    assets = {}
    if data.get("heading_attachments") or "heading_attachments" in seen:
        from .heading_attachments import heading_inputs
        from .evidence import checked_page_evidence
        def check_evidence(raw, page):
            if isinstance(raw, dict) and str(raw.get("path", "")).startswith(EVIDENCE_DIR + "/"):
                return checked_sealed_evidence(raw, page, str(ctx.workdir))
            checked = checked_page_evidence(ctx, raw, "heading")
            if checked["page"] != page:
                raise ValueError("heading evidence page mismatch")
            # Read and hash once more before sealing; a replaced artifact must
            # not turn a prior successful check into accepted wrong evidence.
            import hashlib
            payload = Path(checked["resolved_path"]).read_bytes()
            if hashlib.sha256(payload).hexdigest() != checked["sha256"]:
                raise ValueError("heading evidence changed while reading")
            dest = sealed_evidence_path(str(ctx.workdir), checked["sha256"])
            if dest.exists() and dest.read_bytes() != payload:
                raise ValueError("sealed heading evidence conflicts")
            assets[dest] = payload
            return {"kind": "page_image", "path": dest.relative_to(ctx.workdir).as_posix(),
                    "sha256": checked["sha256"], "page": page}
        try:
            records = data.get("heading_attachments", [])
            if records == []:
                data["heading_attachments"] = []
            else:
                bs, lo, hi, toc, wd, bindings = heading_inputs(ctx, data)
                _, data["heading_attachments"] = validate_heading_attachments(
                    bs, records, lo, hi, toc, wd, bindings, check_evidence)
            for item in changes:
                if item["path"] == "heading_attachments":
                    item["after"] = copy.deepcopy(data["heading_attachments"])
        except (ValueError, TypeError, KeyError, OSError) as exc:
            raise BcaError("heading_attachments: {}".format(exc), needs_human=True) from exc

    if dry_run:
        return {"dry_run": True, "changes": changes, "backup": None,
                "written": False}

    # 真写：快照 -> 原子写 -> 失效缓存 -> 审计
    new_assets = [path for path in assets if not path.exists()]
    snapshot = create_snapshot(
        ctx, label="structure_set", files=[_STRUCTURE_NAME] +
        [path.relative_to(ctx.workdir).as_posix() for path in new_assets], allow_missing=True)
    before_bytes = ctx.structure_path.read_bytes()
    tmp_path = ctx.structure_path.with_name(ctx.structure_path.name + ".tmp")
    tmp_existed = tmp_path.exists()
    audit_path = ctx.action_log_path
    audit_before = audit_path.read_bytes() if audit_path.exists() else None
    created_assets = []
    try:
        for path in new_assets:
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as stream:
                created_assets.append(path)
                stream.write(assets[path])
        write_json_atomic(ctx.structure_path, data)
        ctx.invalidate()
        ctx.record_action(
            "structure_set", {"reason": reason, "paths": [p[0] for p in parsed]},
            "改 structure.json: {} 处（{}）".format(len(changes), reason),
            extra={"snapshot": snapshot["snapshot"], "snapshot_dir": snapshot["dir"]})
    except OSError as exc:
        # The structure writer may fail after replace (fault injection). Restore
        # exactly the inherited bytes and only remove this transaction's assets.
        if ctx.structure_path.read_bytes() != before_bytes:
            ctx.structure_path.write_bytes(before_bytes)
        for path in created_assets:
            path.unlink(missing_ok=True)
        if not tmp_existed:
            tmp_path.unlink(missing_ok=True)
        if audit_before is None:
            audit_path.unlink(missing_ok=True)
        else:
            audit_path.write_bytes(audit_before)
        ctx.invalidate()
        raise BcaError("structure_set事务失败，已回退: {}".format(exc), needs_human=True) from exc
    ctx.invalidate()
    return {"dry_run": False, "changes": changes,
            "backup": snapshot["snapshot"], "written": True,
            "backup_dir": snapshot["dir"]}


# ── structure_rebuild ──────────────────────────────────────────
#
# 与 structure_set 的分工（去重说明）：
# - structure_set 是"受控改单点"：path 必须已存在、只允许白名单根键，适合 BCA
#   逐条改目录条目 / 前后页 / metadata；
# - structure_rebuild 是"整树确定性重建"：输入是当前 popo 块表，输出是新的 tree；
#   没有 path 概念、不接受人工指定节点。二者输入/返回契约不同，保持独立。
#
# 为什么直接调用管线自己的 popo.build_tree：structure.json 的 tree 本来就是我方
# Stage2 用 popo.build_tree(blocks) 生成的（stage2_common.finish_structure）。重建时
# 复用同一个构建器，节点 schema（type/title/metadata/content/level/location/
# block_ids/children）、跨页表格合并、图表挂载、页眉页脚挂载等行为与管线产物完全
# 一致，不另造一套。
#
# 排序口径：按 (page, 块表内原顺序) 升序。不用 (page, id) 排序：popo_insert /
# popo_insert_text 给新块的 id 是"现有最大 id+1"，但可插在任意位置（例如把 OCR
# 漏掉的「一」标题插在页首）；按 id 排序会把它排到页尾，tree 章序就与块表/渲染读序
# 不一致。页内保持块表顺序 = 保持 Stage2 的阅读顺序，也保证幂等（块表不变 →
# 重建出同一棵树）。
#
# 失败方向 = 不动作：无 title 块 / 绝大多数 title 缺有效层级 / 块表数据异常
# （重复 id、id/page 非整数、title 无内容）→ BcaError，不写盘、不拍快照。

#: tree 重建接受的标题层级范围（与管线 title_level/text_level 口径一致）
_LEVEL_MIN = 1
_LEVEL_MAX = 6
#: "绝大多数 title 缺有效层级"的失败阈值：有效层级 <= 1/3 即拒绝建树
_MIN_VALID_DENOMINATOR = 3
#: 预览（扁平 DFS）最多返回节点数 / 单条标题截断长度
_PREVIEW_LIMIT = 200
_PREVIEW_TITLE_CHARS = 80
#: notes 里最多列出多少个被降级的 title 块
_MAX_DEMOTED_NOTE = 10


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _level_or_none(value):
    """把层级值规整成 1..6 的整数；非整数/不在范围内 -> None（无效层级）。"""
    if not _is_int(value):
        return None
    if _LEVEL_MIN <= value <= _LEVEL_MAX:
        return value
    return None


def _norm_title(text):
    """标题/toc 条目归一文本（压白 + ASCII 折叠；只用于比较，不回写）。"""
    return squash_fold(text)


def _popo_api():
    """懒加载 popo 包（树构建唯一真源）；不可用返回 None -> 拒绝重建。"""
    try:
        import popo  # 仓库根包；BCA 从仓库根运行/测试时可用
    except Exception:  # noqa: BLE001 —— 依赖不可用是可控失败，不猜
        return None
    if not callable(getattr(popo, "build_tree", None)):
        return None
    return popo


def _validate_blocks_for_tree(blocks):
    """校验块表可用于确定性建树；数据异常 -> BcaError（失败方向=不动作）。"""
    if not isinstance(blocks, list):
        raise BcaError("popo_blocks.json 顶层不是数组，拒绝重建 tree（数据异常，未写盘）")
    seen = set()
    duplicates = []
    for index, block in enumerate(blocks):
        if not isinstance(block, dict):
            raise BcaError(
                "popo_blocks[{}] 不是对象，拒绝重建 tree（数据异常，未写盘）".format(index))
        block_id = block.get("id")
        if not _is_int(block_id):
            raise BcaError(
                "popo_blocks[{}].id 不是整数，拒绝重建 tree（数据异常，未写盘）".format(index))
        if block_id in seen:
            duplicates.append(block_id)
        seen.add(block_id)
        if not _is_int(block.get("page")):
            raise BcaError(
                "popo_blocks[id={}] 的 page 不是整数，拒绝重建 tree"
                "（数据异常，未写盘）".format(block_id))
        block_type = block.get("type")
        if not isinstance(block_type, str) or not block_type.strip():
            raise BcaError(
                "popo_blocks[id={}] 的 type 不是非空字符串，拒绝重建 tree"
                "（数据异常，未写盘）".format(block_id))
        if block_type == "title":
            content = block.get("content")
            if not isinstance(content, str) or not content.strip():
                raise BcaError(
                    "title 块 id={} 的 content 为空，拒绝重建 tree"
                    "（数据异常，未写盘）".format(block_id))
    if duplicates:
        raise BcaError(
            "popo_blocks.json 存在重复 id {}，拒绝重建 tree（数据异常，未写盘）".format(
                sorted(set(duplicates))))


def _toc_level_index(toc_entries):
    """toc_entries -> ({归一文本: level}, 非法条数)；只收 level 在 1..6 的条目。"""
    index = {}
    invalid = 0
    for entry in toc_entries:
        if not isinstance(entry, dict):
            invalid += 1
            continue
        text = _norm_title(entry.get("text"))
        level = _level_or_none(entry.get("level"))
        if not text or level is None:
            invalid += 1
            continue
        index.setdefault(text, level)
    return index, invalid


def _preferred_level_source(blocks):
    """选择主层级证据源：title_level 还是 level（按"信息量"而非固定顺序）。

    背景（B1 hyhbrid 书实证）：hybrid 引擎的 Stage1 text_level 常被压平成同一值
    （liuqing 262/263 title 的 title_level 恒为 1；hanyu 306/323 为 2），而 Stage2
    规则产出的 popo level 保留了真实层级（liuqing 1/2/3、hanyu 1..7）。若固定
    title_level 优先，structure_rebuild 会把整棵树拍成一层（失败方向=乱动作）。
    这里用"正层级取值种类数"衡量信息量：level 更丰富 → 以 level 为主证据；
    否则保持 title_level 优先（izuno 两源同为 1/2 两种 → 维持 A1 已验证行为）。
    """
    tl_levels, lv_levels = [], []
    for block in blocks:
        if not isinstance(block, dict) or block.get("type") != "title":
            continue
        tl = _level_or_none(block.get("title_level"))
        lv = _level_or_none(block.get("level"))
        if tl is not None:
            tl_levels.append(tl)
        if lv is not None:
            lv_levels.append(lv)
    tl_distinct = len(set(tl_levels))
    lv_distinct = len(set(lv_levels))
    if lv_distinct > tl_distinct:
        return "level", {"title_level_distinct": tl_distinct,
                         "level_distinct": lv_distinct}
    return "title_level", {"title_level_distinct": tl_distinct,
                            "level_distinct": lv_distinct}


def _title_levels(blocks, toc_index, use_toc, notes):
    """给每个 title 块定有效层级：主证据源 -> 副证据源 ->（use_toc 时）同文 toc 层级。

    主证据源由 _preferred_level_source 依信息量选择（title_level 或 level）；
    另一源仅作兜底。失败方向=不动作：两源都无有效层级时降级/拒绝建树。

    Returns:
        (effective {id: level|None}, counts dict)
    """
    effective = {}
    counts = {
        "titles": 0,
        "valid_levels": 0,
        "from_title_level": 0,
        "from_level": 0,
        "from_toc": 0,
        "demoted": 0,
        "matched": 0,
    }
    primary, source_stats = _preferred_level_source(blocks)
    counts["primary_source"] = primary
    counts.update(source_stats)
    if primary == "level":
        notes.append(
            "层级主证据=popo level（其正层级种类 {} > title_level 种类 {}："
            "title_level 疑似 Stage1 压平，固定用它会拍平 tree）".format(
                source_stats["level_distinct"], source_stats["title_level_distinct"]))
    fallback = "title_level" if primary == "level" else "level"
    demoted = []
    for block in blocks:
        if block.get("type") != "title":
            continue
        counts["titles"] += 1
        block_id = block["id"]
        toc_level = None
        if use_toc:
            text = _norm_title(block.get("content"))
            toc_level = toc_index.get(text) if text else None
            if toc_level is not None:
                counts["matched"] += 1
        level = _level_or_none(block.get(primary))
        source = "from_" + primary
        if level is None:
            level = _level_or_none(block.get(fallback))
            source = "from_" + fallback
        if level is None and toc_level is not None:
            level = toc_level
            source = "from_toc"
            notes.append(
                "title 块 id={}（p{}）自身无有效层级（title_level/level 均无效），"
                "按归一文本完全一致的 toc 条目 level={} 兜底".format(
                    block_id, block.get("page"), toc_level))
        effective[block_id] = level
        if level is None:
            counts["demoted"] += 1
            demoted.append((block_id, block.get("page")))
        else:
            counts["valid_levels"] += 1
            counts[source] += 1
    if demoted:
        shown = "、".join("id={}(p{})".format(block_id, page)
                          for block_id, page in demoted[:_MAX_DEMOTED_NOTE])
        if len(demoted) > _MAX_DEMOTED_NOTE:
            shown += " 等 {} 个".format(len(demoted))
        notes.append(
            "{} 个 title 块无有效层级（title_level/level 均无效），按管线既有语义"
            "降级为正文、不猜层级：{}".format(len(demoted), shown))
    return effective, counts


def _blocks_for_tree(blocks, effective_levels):
    """深拷贝块表供 build_tree 使用：写入有效层级、按 (page, 块表顺序) 排序、补默认字段。

    title 块有效层级为 None 时写 level=-1 —— 由 build_tree 按管线既有语义把
    level<0 的 title 降级为正文（不猜层级、不丢内容）。
    """
    rows = []
    for index, block in enumerate(blocks):
        item = copy.deepcopy(block)
        item.setdefault("bbox", None)
        item.setdefault("contd", -1)
        item.setdefault("image", -1)
        if item.get("type") == "title":
            level = effective_levels.get(item.get("id"))
            item["level"] = level if level is not None else -1
        else:
            item.setdefault("level", -1)
        rows.append((item["page"], index, item))
    rows.sort(key=lambda row: (row[0], row[1]))
    return [item for _page, _order, item in rows]


def _tree_nodes(tree):
    """把 tree 压平成 {节点键: 结构信息}；节点键优先 block_ids，缺失时用父路径+序号。

    只用于"旧树 vs 新树"变化统计（added/removed/moved/retitled/unchanged），
    不参与 tree 内容本身。
    """
    nodes = {}

    def walk(node, parent_key, index, depth):
        block_ids = node.get("block_ids")
        if isinstance(block_ids, list) and block_ids:
            base_key = ("block_ids", tuple(block_ids))
        else:
            base_key = ("position", parent_key, index)
        key = base_key
        suffix = 0
        while key in nodes:  # 极端数据兜底：同键重复出现时加序号，保证统计确定
            suffix += 1
            key = (base_key, suffix)
        nodes[key] = {
            "type": node.get("type"),
            "title": node.get("title"),
            "level": node.get("level"),
            "parent": parent_key,
            "index": index,
            "depth": depth,
        }
        children = node.get("children")
        if not isinstance(children, list):
            return
        for child_index, child in enumerate(children):
            if isinstance(child, dict):
                walk(child, key, child_index, depth + 1)

    if isinstance(tree, dict):
        walk(tree, None, 0, 0)
    return nodes


def _diff_tree(old_tree, new_tree):
    """旧树 -> 新树的变化统计（每个共有节点只归入一个桶：改题 > 移动 > 不变）。"""
    old_nodes = _tree_nodes(old_tree)
    new_nodes = _tree_nodes(new_tree)
    old_keys = set(old_nodes)
    new_keys = set(new_nodes)
    added = len(new_keys - old_keys)
    removed = len(old_keys - new_keys)
    moved = retitled = unchanged = 0
    for key in old_keys & new_keys:
        before = old_nodes[key]
        after = new_nodes[key]
        if before["title"] != after["title"]:
            retitled += 1
        elif (before["level"] != after["level"]
              or before["parent"] != after["parent"]
              or before["index"] != after["index"]
              or before["depth"] != after["depth"]
              or before["type"] != after["type"]):
            moved += 1
        else:
            unchanged += 1
    return {
        "added": added,
        "removed": removed,
        "moved": moved,
        "retitled": retitled,
        "unchanged": unchanged,
        "total_nodes": len(new_nodes),
    }


def _preview_title(value):
    text = "" if value is None else str(value).replace("\n", " ")
    if len(text) > _PREVIEW_TITLE_CHARS:
        return text[:_PREVIEW_TITLE_CHARS] + "…"
    return text


def _tree_preview(tree):
    """扁平 DFS 预览（深度/类型/标题/层级/子节点数），最多 _PREVIEW_LIMIT 个节点。"""
    preview = []
    total = 0
    if not isinstance(tree, dict):
        return preview, total, False
    stack = [(tree, 0)]
    while stack:
        node, depth = stack.pop()
        total += 1
        if len(preview) < _PREVIEW_LIMIT:
            children = node.get("children")
            preview.append({
                "depth": depth,
                "type": node.get("type"),
                "title": _preview_title(node.get("title")),
                "level": node.get("level"),
                "children": len(children) if isinstance(children, list) else 0,
            })
        children = node.get("children")
        if isinstance(children, list):
            for child in reversed(children):
                if isinstance(child, dict):
                    stack.append((child, depth + 1))
    return preview, total, total > len(preview)


@tool(
    name="structure_rebuild",
    summary="从 popo 块表确定性重建 structure.json 的 tree（层级主源按信息量选 title_level/level，toc 兜底，"
            "复用管线 popo.build_tree；只替换 tree，其它键保留）",
    params={
        "dry_run": {"type": "bool", "required": False,
                    "desc": "true 只预览重建结果与变化统计，不写盘（默认 true）"},
        "use_toc": {"type": "bool", "required": False,
                    "desc": "true 时用 toc_entries 作层级兜底证据（仅当 title 块自身无有效"
                            "层级、且归一文本与 toc 条目完全一致；默认 true）"},
    },
    returns={
        "dry_run": "bool",
        "written": "bool 是否真写盘（tree 已一致时不写：幂等）",
        "changes": "dict{added, removed, moved, retitled, unchanged, total_nodes}："
                   "旧树→新树统计；共有节点只归一个桶（改题>移动>不变）",
        "changed": "bool 是否有任何 added/removed/moved/retitled（false=tree 已最新）",
        "preview": "list[{depth, type, title, level, children}]：重建后 tree 的扁平 DFS 预览"
                   "（最多 200 节点；完整树用 structure_get(keys=['tree']) 读）",
        "preview_truncated": "bool 预览是否被截断",
        "source_counts": "dict{titles, valid_levels, primary_source(title_level|level), "
                         "title_level_distinct, level_distinct, from_title_level, from_level, from_toc,"
                         " demoted, matched, toc_entries}：层级证据来源计数"
                         "（matched=标题归一文本与 toc 条目完全一致的数量，use_toc=false 时为 0）",
        "backup": "str|null 快照名（真写时）",
        "backup_dir": "str 快照目录（真写时）",
        "notes": "list[str] 说明（toc 兜底/降级/无需写盘等）",
    },
    tags=("structure", "write"),
)
def structure_rebuild(ctx, params):
    dry_run = _get_bool(params, "dry_run", True)
    use_toc = _get_bool(params, "use_toc", True)

    api = _popo_api()
    if api is None:
        raise BcaError("popo 包不可用（需在仓库根目录运行），拒绝重建 tree（未写盘）")

    blocks = ctx.popo_blocks
    _validate_blocks_for_tree(blocks)

    data = ctx.structure
    toc_entries = data.get("toc_entries")
    if not isinstance(toc_entries, list):
        toc_entries = []
    toc_index, invalid_toc = _toc_level_index(toc_entries)

    notes = []
    if invalid_toc:
        notes.append(
            "toc_entries 有 {} 条缺 text/level（或 level 不在 1..6），已忽略".format(
                invalid_toc))
    if not use_toc:
        notes.append("use_toc=false：不用 toc_entries 做层级兜底")
    elif not toc_index:
        notes.append("toc_entries 为空或不可用：只用 title 块自身层级")

    effective, source_counts = _title_levels(blocks, toc_index, use_toc, notes)
    source_counts["toc_entries"] = len(toc_entries)
    titles = source_counts["titles"]
    if titles == 0:
        raise BcaError(
            "popo_blocks 没有 type=title 的块，拒绝重建 tree"
            "（无可信标题层级；未写盘）")
    if source_counts["valid_levels"] == 0:
        raise BcaError(
            "所有 {} 个 title 块都缺有效层级（title_level/level 均不在 1..6），"
            "拒绝重建 tree（失败方向=不动作；未写盘）".format(titles))
    if source_counts["valid_levels"] * _MIN_VALID_DENOMINATOR <= titles:
        raise BcaError(
            "绝大多数 title 块缺有效层级（有效 {}/{}，<= 1/{}），拒绝重建 tree"
            "（失败方向=不动作；未写盘）".format(
                source_counts["valid_levels"], titles, _MIN_VALID_DENOMINATOR))

    ordered_blocks = _blocks_for_tree(blocks, effective)
    try:
        new_tree = api.build_tree(ordered_blocks)
    except Exception as exc:  # noqa: BLE001 —— 构建器异常不写盘，包成可读错误
        raise BcaError("popo.build_tree 建树失败（未写盘）: {}: {}".format(
            type(exc).__name__, exc))
    if not isinstance(new_tree, dict) or new_tree.get("type") != "root":
        raise BcaError("建树结果不是 root 树（未写盘），拒绝写 structure.json")

    old_tree = data.get("tree")
    changes = _diff_tree(old_tree, new_tree)
    changed = (changes["added"] + changes["removed"] + changes["moved"]
               + changes["retitled"])
    preview, preview_total, preview_truncated = _tree_preview(new_tree)

    payload = {
        "dry_run": dry_run,
        "written": False,
        "changes": changes,
        "changed": changed > 0,
        "preview": preview,
        "preview_truncated": preview_truncated,
        "source_counts": source_counts,
        "backup": None,
        "notes": notes,
    }
    if preview_truncated:
        notes.append("预览只含前 {} 个节点（重建后共 {} 个节点）".format(
            _PREVIEW_LIMIT, preview_total))

    if dry_run:
        return payload
    if changed == 0:
        notes.append("tree 与块表已一致（0 变化），未写盘、未拍快照")
        return payload

    snapshot = create_snapshot(
        ctx, label="structure_rebuild", files=[_STRUCTURE_NAME])
    updated = copy.deepcopy(data)
    updated["tree"] = new_tree
    write_json_atomic(ctx.structure_path, updated)
    ctx.invalidate()
    ctx.record_action(
        "structure_rebuild",
        {"use_toc": use_toc, "changes": changes,
         "source_counts": source_counts},
        "重建 structure tree：{} 个节点（新增 {} / 删除 {} / 移动 {} / 改题 {}）".format(
            changes["total_nodes"], changes["added"], changes["removed"],
            changes["moved"], changes["retitled"]),
        extra={"snapshot": snapshot["snapshot"], "snapshot_dir": snapshot["dir"]})
    payload.update({
        "written": True,
        "backup": snapshot["snapshot"],
        "backup_dir": snapshot["dir"],
    })
    return payload
