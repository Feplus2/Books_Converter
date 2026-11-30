"""safety_tools.py — 变更安全层：snapshot（create/diff/rollback/list）+ 快照助手。

工具面（2026-11-01 工具合并 35→30：backup 并入 snapshot(action="create")，只剩 1 个）：
- snapshot：快照的四个动作，一个工具按 action 分派——
  action=create 给当前产物拍快照（原 backup；可用 rollback 恢复）；
  action=diff（默认）对比快照与当前产物的 JSON 结构化 diff；
  action=rollback 校验快照完整性后恢复（真撤回滚前自动再拍 pre-rollback 快照）；
  action=list 列出可用快照（名字/时间/标签/文件），不用再靠报错猜有哪些快照。

纪律：
- 快照存 <run_dir>/backups/<YYYYmmdd-HHMMSS-随机4位>/，内含 manifest.json
  （schema 版本、created、label、每个文件的 name/bytes/sha256）与文件副本；
- rollback 先校验 manifest 与快照文件 hash 一致（不完整/被改 -> BcaError，不动作），
  失败方向 = 不动作。
- create 只接受相对 workdir 的路径，禁止逃逸出 workdir。

create_snapshot(ctx, label=None, files=None, allow_missing=False) 是模块级助手，
structure/mutate/render 等写工具复用它做写前快照。
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import time
from pathlib import Path

from .context import BcaError, read_json, write_json_atomic
from .registry import tool

SNAPSHOT_SCHEMA = 1
MANIFEST_NAME = "manifest.json"
DEFAULT_BACKUP_FILES = ("structure.json", "popo_blocks.json")
OPTIONAL_BACKUP_FILES = ("footnote_bindings.json",)

_MAX_DIFF_CHANGES = 300
_MAX_DIFF_VALUE_CHARS = 200


# ── 基础助手 ────────────────────────────────────────────────────

def _sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _now_iso():
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def _norm_rel_name(name):
    """校验备份文件名：必须相对 workdir、不得含 ..。返回 posix 风格相对路径。"""
    if not isinstance(name, str) or not name.strip():
        raise BcaError("files 里的每一项必须是非空字符串路径")
    raw = name.strip()
    if os.path.isabs(raw) or Path(raw).is_absolute():
        raise BcaError("files 必须是相对 workdir 的路径，不能是绝对路径: {!r}".format(raw))
    parts = Path(raw).parts
    if any(part == ".." for part in parts):
        raise BcaError("files 不允许包含 '..'（禁止逃逸出 workdir）: {!r}".format(raw))
    rel = Path(raw).as_posix()
    rel = os.path.normpath(rel).replace(os.sep, "/")
    if rel in (".", "") or rel.startswith("../"):
        raise BcaError("files 路径非法: {!r}".format(raw))
    return rel


def _workdir_target(ctx, name):
    """相对 workdir 的路径 -> 绝对路径（校验不逃逸；不要求文件存在）。"""
    rel = _norm_rel_name(name)
    target = (ctx.workdir / rel).resolve()
    try:
        target.relative_to(ctx.workdir.resolve())
    except ValueError:
        raise BcaError("路径逃逸出 workdir，拒绝操作: {!r}".format(name))
    return target


def _snapshot_tag():
    return "{}-{}".format(time.strftime("%Y%m%d-%H%M%S"), os.urandom(2).hex())


def _unique_snapshot_dir(ctx):
    root = ctx.backup_root
    tag = _snapshot_tag()
    candidate = root / tag
    n = 0
    while candidate.exists():
        n += 1
        tag = "{}-{}".format(_snapshot_tag(), n)
        candidate = root / tag
    return tag, candidate


# ── 快照助手（供写工具复用） ────────────────────────────────────

def create_snapshot(ctx, label=None, files=None, allow_missing=False):
    """给 workdir 下的文件拍快照，并记录当时不存在的可选文件。

    默认包含 structure/popo；footnote_bindings 存在时一并保存，不存在时写入
    missing_files，供回滚删除快照后新建的绑定。显式 files/allow_missing 的语义不变。
    """
    names = (list(files) if files else
             list(DEFAULT_BACKUP_FILES) + list(OPTIONAL_BACKUP_FILES))
    if not isinstance(names, list) or not names:
        raise BcaError("files 必须是非空数组")

    resolved = []
    seen = set()
    for name in names:
        target = _workdir_target(ctx, name)
        key = str(target)
        if key in seen:
            continue
        seen.add(key)
        resolved.append((_norm_rel_name(name), target))

    missing_names = [name for name, target in resolved if not target.is_file()]
    required_missing = [name for name in missing_names
                        if files is not None or name not in OPTIONAL_BACKUP_FILES]
    if required_missing and not allow_missing:
        raise BcaError("备份文件不存在: {}".format(", ".join(required_missing)))
    existing = [(name, target) for name, target in resolved if target.is_file()]
    if not existing:
        raise BcaError("没有可备份的文件: {}".format(", ".join(names)))

    tag, snap_dir = _unique_snapshot_dir(ctx)
    try:
        snap_dir.mkdir(parents=True, exist_ok=False)
    except OSError as exc:
        raise BcaError("创建快照目录失败 {}: {}".format(snap_dir, exc))

    entries = []
    copied = {}
    for name, target in existing:
        base = Path(name).name
        if base in copied:
            raise BcaError(
                "快照文件名冲突: {!r} 与 {!r} 同 basename".format(copied[base], name))
        copied[base] = name
        dest = snap_dir / base
        try:
            shutil.copy2(str(target), str(dest))
        except OSError as exc:
            raise BcaError("写快照文件失败 {}: {}".format(dest, exc))
        size = dest.stat().st_size
        entries.append({"name": name, "bytes": size, "sha256": _sha256_file(dest)})

    created = _now_iso()
    manifest = {
        "schema": SNAPSHOT_SCHEMA,
        "created": created,
        "created_ns": time.time_ns(),
        "label": label or "",
        "book": ctx.book,
        "files": entries,
        "missing_files": missing_names,
    }
    write_json_atomic(snap_dir / MANIFEST_NAME, manifest)
    return {"snapshot": tag, "dir": str(snap_dir), "files": entries,
            "missing_files": missing_names, "created": created, "label": label or ""}


# 兼容下划线调用习惯（契约里提到的模块内 helper）
_create_snapshot = create_snapshot


def _list_snapshot_dirs(ctx):
    root = ctx.backup_root
    if not root.is_dir():
        return []
    dirs = [d for d in root.iterdir()
            if d.is_dir() and (d / MANIFEST_NAME).is_file()]
    dirs.sort(key=_snapshot_sort_key)
    return dirs


def _snapshot_sort_key(snap_dir):
    try:
        manifest = read_json(snap_dir / MANIFEST_NAME)
        created_ns = int(manifest.get("created_ns") or 0)
    except (BcaError, TypeError, ValueError):
        created_ns = 0
    return (created_ns, snap_dir.name)


def _resolve_snapshot_dir(ctx, snapshot):
    if not isinstance(snapshot, str) or not snapshot.strip():
        raise BcaError("snapshot 必须是非空字符串（快照目录名）")
    raw = snapshot.strip()
    path = Path(raw)
    root = ctx.backup_root.resolve()
    if path.is_absolute():
        snap_dir = path.resolve()
    else:
        if "/" in raw or "\\" in raw:
            raise BcaError("snapshot 只接受快照目录名（不接受路径）: {!r}".format(raw))
        snap_dir = (root / raw).resolve()
    try:
        snap_dir.relative_to(root)
    except ValueError:
        raise BcaError("snapshot 必须位于 {} 下: {!r}".format(root, raw))
    if not snap_dir.is_dir():
        raise BcaError("快照不存在: {}（可用: {}）".format(
            raw, ", ".join(d.name for d in _list_snapshot_dirs(ctx)) or "无"))
    if not (snap_dir / MANIFEST_NAME).is_file():
        raise BcaError("快照缺少 manifest.json，拒绝操作: {}".format(snap_dir))
    return snap_dir


def _load_manifest(snap_dir):
    path = snap_dir / MANIFEST_NAME
    data = read_json(path)
    if not isinstance(data, dict) or not isinstance(data.get("files"), list):
        raise BcaError("快照 manifest 格式非法: {}".format(path))
    entries = []
    for entry in data["files"]:
        if (not isinstance(entry, dict) or not isinstance(entry.get("name"), str)
                or not isinstance(entry.get("sha256"), str)):
            raise BcaError("快照 manifest 文件条目非法: {}".format(path))
        entries.append(entry)
    missing_files = data.get("missing_files", [])
    if not isinstance(missing_files, list) \
            or any(not isinstance(name, str) for name in missing_files):
        raise BcaError("快照 manifest.missing_files 格式非法: {}".format(path))
    return data, entries


def _verify_snapshot(snap_dir):
    """校验快照完整性（manifest 文件存在且 hash/大小一致）；坏快照 -> BcaError。"""
    manifest, entries = _load_manifest(snap_dir)
    if not entries:
        raise BcaError("快照没有任何文件，拒绝回滚: {}".format(snap_dir))
    for entry in entries:
        snap_file = snap_dir / Path(entry["name"]).name
        if not snap_file.is_file():
            raise BcaError(
                "快照不完整（缺文件 {}），拒绝动作: {}".format(entry["name"], snap_dir))
        expected_bytes = entry.get("bytes")
        actual_bytes = snap_file.stat().st_size
        if expected_bytes is not None and expected_bytes != actual_bytes:
            raise BcaError(
                "快照文件大小不符（{}: {} != {}），拒绝动作: {}".format(
                    entry["name"], actual_bytes, expected_bytes, snap_dir))
        if _sha256_file(snap_file) != entry["sha256"]:
            raise BcaError(
                "快照文件 hash 不符（{}），快照被改动/损坏，拒绝动作: {}".format(
                    entry["name"], snap_dir))
    return manifest, entries


# ── create（snapshot(action="create") 的实现，原 backup）──────────

def _snapshot_create_impl(ctx, params):
    """给当前产物拍快照（原 backup 工具；审计日志记在 tool=snapshot、action=create）。"""
    label = params.get("label")
    if label is not None and not isinstance(label, str):
        raise BcaError("label 必须是字符串")
    files = params.get("files")
    if files is not None:
        if not isinstance(files, list) or not files:
            raise BcaError("files 必须是非空字符串数组")
        for name in files:
            if not isinstance(name, str):
                raise BcaError("files 必须是字符串数组")
    snapshot = create_snapshot(ctx, label=label, files=files)
    ctx.record_action(
        "snapshot",
        {"action": "create", "label": label,
         "files": files or list(DEFAULT_BACKUP_FILES) + list(OPTIONAL_BACKUP_FILES)},
        "快照 {}（{} 个文件）".format(snapshot["snapshot"], len(snapshot["files"])),
        extra={"snapshot": snapshot["snapshot"], "snapshot_dir": snapshot["dir"]})
    return {"snapshot": snapshot["snapshot"], "dir": snapshot["dir"],
            "files": snapshot["files"], "missing_files": snapshot["missing_files"],
            "created": snapshot["created"], "label": snapshot["label"]}


# ── rollback（snapshot(action="rollback") 的实现）──────────────

def _rollback_impl(ctx, params):
    snapshot_name = params.get("snapshot")
    dry_run = params.get("dry_run", True)
    if not isinstance(dry_run, bool):
        raise BcaError("dry_run 必须是 bool（true/false）")
    snap_dir = _resolve_snapshot_dir(ctx, snapshot_name)
    manifest, entries = _verify_snapshot(snap_dir)
    missing_names = manifest.get("missing_files") or []
    backed_names = {entry["name"] for entry in entries}
    if backed_names.intersection(missing_names):
        raise BcaError("快照 missing_files 与 files 重叠，拒绝回滚: {}".format(snap_dir))

    changes = []
    targets = []
    for entry in entries:
        target = _workdir_target(ctx, entry["name"])
        targets.append((entry, target))
        before = _sha256_file(target) if target.is_file() else None
        changes.append({
            "file": entry["name"], "op": "restore",
            "before_sha256": before, "after_sha256": entry["sha256"],
        })
    missing_targets = []
    for name in missing_names:
        target = _workdir_target(ctx, name)
        missing_targets.append((name, target))
        if target.is_file():
            changes.append({
                "file": name, "op": "remove_if_created",
                "before_sha256": _sha256_file(target), "after_sha256": None,
            })
    restored = [entry["name"] for entry in entries]
    removed = [name for name, target in missing_targets if target.is_file()]

    if dry_run:
        return {"dry_run": True, "snapshot": snap_dir.name,
                "restored": restored, "removed": removed,
                "pre_rollback_snapshot": None, "changes": changes}

    existing_names = [entry["name"] for entry, target in targets if target.is_file()]
    existing_names.extend(removed)
    pre_snapshot = None
    if existing_names:
        pre_snapshot = create_snapshot(
            ctx, label="pre-rollback", files=existing_names, allow_missing=True)
        pre_name = pre_snapshot["snapshot"]
    else:
        pre_name = None

    for entry, target in targets:
        src = snap_dir / Path(entry["name"]).name
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(str(src), str(target))
        except OSError as exc:
            raise BcaError(
                "回滚写回失败 {}: {}（已拍 pre-rollback 快照: {}）".format(
                    target, exc, pre_name))
    for name, target in missing_targets:
        try:
            if target.is_file():
                target.unlink()
        except OSError as exc:
            raise BcaError(
                "回滚删除快照后新建文件失败 {}: {}（已拍 pre-rollback 快照: {}）".format(
                    target, exc, pre_name))
    ctx.invalidate()
    ctx.record_action(
        "rollback", {"snapshot": snap_dir.name},
        "回滚到快照 {}（恢复 {} 个文件，删除后建 {} 个文件）".format(
            snap_dir.name, len(entries), len(removed)),
        extra={"pre_rollback_snapshot": pre_name, "restored": restored,
               "removed": removed})
    return {"dry_run": False, "snapshot": snap_dir.name,
            "restored": restored, "removed": removed,
            "pre_rollback_snapshot": pre_name, "changes": changes}


# ── diff_report（snapshot(action="diff") 的实现）─────────────

def _truncate_value(value):
    if value is None:
        return None  # 保持 JSON null（added/removed 的另一侧就是 null）
    if isinstance(value, str):
        text = value
    else:
        try:
            text = json.dumps(value, ensure_ascii=False)
        except (TypeError, ValueError):
            text = repr(value)
    if len(text) > _MAX_DIFF_VALUE_CHARS:
        return text[:_MAX_DIFF_VALUE_CHARS] + "…"
    return text


_SUMMARY_CONTENT_CHARS = 120


def _truncate_text(text, limit):
    text = str(text).strip().replace("\n", " ")
    if len(text) > limit:
        return text[:limit] + "…"
    return text


def _summarize_element(value):
    """整元素 added/removed 的给人读摘要（块表按 id 对齐时用）。"""
    if isinstance(value, dict):
        pieces = []
        content = value.get("content")
        if isinstance(content, str) and content.strip():
            pieces.append(_truncate_text(content, _SUMMARY_CONTENT_CHARS))
        else:
            for key in ("text", "title", "label", "name"):
                alternative = value.get(key)
                if isinstance(alternative, str) and alternative.strip():
                    pieces.append(_truncate_text(alternative, _SUMMARY_CONTENT_CHARS))
                    break
        meta = []
        for key in ("type", "page", "level", "title_level", "id"):
            if key in value:
                meta.append("{}={}".format(key, _truncate_value(value[key])))
        if meta:
            pieces.append("({})".format(", ".join(meta)))
        if pieces:
            return " ".join(pieces)
    return _truncate_value(value)


def _keyed_map(value):
    """list 且每项都是带唯一 id 的 dict -> {id: item}；否则 None（回退按下标）。

    空 list 视为空 id 表：删空/从空新增仍按 id 对齐，不退化成下标 diff。
    """
    if not isinstance(value, list):
        return None
    if not value:
        return {}
    mapping = {}
    for item in value:
        if not isinstance(item, dict) or "id" not in item:
            return None
        key = item["id"]
        if isinstance(key, bool) or not isinstance(key, (int, str)):
            return None
        if key in mapping:
            return None  # id 不唯一 -> 按下标回退
        mapping[key] = item
    return mapping


class _DiffCollector:
    """JSON 结构化递归 diff（dotted/indexed path，值截断，最多 limit 条）。

    对"元素是带唯一 id 的 dict"的 list（典型 popo_blocks.json）按 id 对齐：
    - 删除块 -> 一条 {path: 'popo_blocks[id=1499]', op: 'removed', before: 摘要}；
    - 字段改动 -> {path: 'popo_blocks[id=1490].type', op: 'changed', before, after}；
    - 新增块 -> op 'added'。
    无 id / id 不唯一 / 非 dict 元素的 list 回退到按下标 diff。
    """

    def __init__(self, limit=_MAX_DIFF_CHANGES, root_name=""):
        self.limit = limit
        self.root_name = root_name
        self.changes = []
        self.truncated = False

    def _add(self, path, op, before, after):
        if len(self.changes) >= self.limit:
            self.truncated = True
            return
        self.changes.append({
            "path": path,
            "op": op,
            "before": _truncate_value(before),
            "after": _truncate_value(after),
        })

    def _child_path(self, path, key):
        return "{}.{}".format(path, key) if path else str(key)

    def _element_path(self, path, segment):
        if path:
            return "{}{}".format(path, segment)
        # 根级 list：path 以文件名 stem 起头（如 popo_blocks[id=1499]）
        return "{}{}".format(self.root_name, segment)

    def walk(self, before, after, path=""):
        if len(self.changes) >= self.limit:
            self.truncated = True
            return
        if type(before) is not type(after):
            self._add(path, "changed", before, after)
            return
        if isinstance(before, dict):
            for key in before:
                child = self._child_path(path, key)
                if key not in after:
                    self._add(child, "removed", before[key], None)
                else:
                    self.walk(before[key], after[key], child)
                if self.truncated:
                    return
            for key in after:
                if key not in before:
                    child = self._child_path(path, key)
                    self._add(child, "added", None, after[key])
                    if self.truncated:
                        return
            return
        if isinstance(before, list):
            before_map = _keyed_map(before)
            after_map = _keyed_map(after)
            if before_map is not None and after_map is not None:
                self.walk_keyed(before_map, after_map, path)
                return
            common = min(len(before), len(after))
            for i in range(common):
                self.walk(before[i], after[i], "{}[{}]".format(path, i))
                if self.truncated:
                    return
            for i in range(common, len(before)):
                self._add("{}[{}]".format(path, i), "removed", before[i], None)
                if self.truncated:
                    return
            for i in range(common, len(after)):
                self._add("{}[{}]".format(path, i), "added", None, after[i])
                if self.truncated:
                    return
            return
        if before != after:
            self._add(path, "changed", before, after)

    def walk_keyed(self, before_map, after_map, path=""):
        """带唯一 id 的 list：按 id 对齐（下标位移不影响 diff 语义）。"""
        for key in before_map:
            child = self._element_path(path, "[id={}]".format(key))
            if key not in after_map:
                self._add(child, "removed", _summarize_element(before_map[key]), None)
            else:
                self.walk(before_map[key], after_map[key], child)
            if self.truncated:
                return
        for key in after_map:
            if key in before_map:
                continue
            child = self._element_path(path, "[id={}]".format(key))
            self._add(child, "added", None, _summarize_element(after_map[key]))
            if self.truncated:
                return


def _load_json_file(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f), True
    except (OSError, ValueError):
        return None, False


def _sha_or_none(path):
    return _sha256_file(path) if path.is_file() else None


def _diff_report_impl(ctx, params):
    snapshot_name = params.get("snapshot")
    if snapshot_name is not None:
        snap_dir = _resolve_snapshot_dir(ctx, snapshot_name)
    else:
        snapshots = _list_snapshot_dirs(ctx)
        if not snapshots:
            raise BcaError(
                "没有任何快照可用（先调用 snapshot(action=\"create\")）；"
                "备份根: {}".format(ctx.backup_root))
        snap_dir = snapshots[-1]
    _manifest, entries = _load_manifest(snap_dir)

    changes = []
    truncated = False
    for name in _manifest.get("missing_files") or []:
        target = _workdir_target(ctx, name)
        if target.is_file():
            changes.append({"file": name, "path": "", "op": "added",
                            "before": None, "after": None})
    for entry in entries:
        name = entry["name"]
        snap_file = snap_dir / Path(name).name
        if not snap_file.is_file():
            raise BcaError("快照不完整（缺文件 {}），拒绝生成 diff: {}".format(
                name, snap_dir))
        target = _workdir_target(ctx, name)
        snap_sha = _sha256_file(snap_file)
        if not target.is_file():
            changes.append({"file": name, "path": "", "op": "removed",
                            "before": None, "after": None})
            continue
        if _sha_or_none(target) == snap_sha:
            continue
        before_data, before_ok = _load_json_file(snap_file)
        after_data, after_ok = _load_json_file(target)
        if not (before_ok and after_ok):
            changes.append({"file": name, "path": "", "op": "changed",
                            "before": None, "after": None,
                            "note": "binary/non-json"})
            continue
        collector = _DiffCollector(root_name=Path(name).stem)
        collector.walk(before_data, after_data)
        for item in collector.changes:
            entry_change = {"file": name}
            entry_change.update(item)
            changes.append(entry_change)
        if collector.truncated:
            truncated = True

    return {"snapshot": snap_dir.name, "count": len(changes),
            "changes": changes, "truncated": truncated}


# ── snapshot：diff / rollback / list 一个工具 ───────────────────

_SNAPSHOT_ACTIONS = ("create", "diff", "rollback", "list")


def _snapshot_list_impl(ctx):
    """列出可用快照（按 created 升序，最新在最后）。坏 manifest 记 error 不崩。"""
    snapshots = []
    for snap_dir in _list_snapshot_dirs(ctx):
        entry = {"snapshot": snap_dir.name, "dir": str(snap_dir)}
        try:
            manifest, entries = _load_manifest(snap_dir)
        except BcaError as exc:
            entry["error"] = str(exc)
            snapshots.append(entry)
            continue
        entry.update({
            "created": manifest.get("created"),
            "created_ns": manifest.get("created_ns"),
            "label": manifest.get("label") or "",
            "files": [{"name": item["name"], "bytes": item.get("bytes")}
                      for item in entries],
        })
        snapshots.append(entry)
    latest = snapshots[-1]["snapshot"] if snapshots else None
    return {
        "snapshots": snapshots,
        "count": len(snapshots),
        "latest": latest,
        "root": str(ctx.backup_root),
    }


def _action_of(params):
    action = params.get("action", "diff")
    if not isinstance(action, str):
        raise BcaError("action 必须是字符串（create/diff/rollback/list），收到 {}".format(
            type(action).__name__))
    action = action.strip()
    if action not in _SNAPSHOT_ACTIONS:
        raise BcaError("action 只允许 {}，收到 {!r}".format(
            "/".join(_SNAPSHOT_ACTIONS), action))
    return action


@tool(
    name="snapshot",
    summary="快照管理：action=create 拍快照（原 backup）/ diff 对比快照与当前产物 / "
            "rollback 恢复 / list 列出可用快照（默认 diff；create 写盘、rollback 默认 dry_run=true）",
    params={
        "action": {"type": "str", "required": False, "default": "diff",
                   "enum": ["create", "diff", "rollback", "list"],
                   "desc": "要做的快照操作：create 拍快照、diff 对比、rollback 恢复、"
                           "list 列出（默认 diff）"},
        "snapshot": {"type": "str", "required": False,
                     "desc": "快照目录名；diff 缺省最新快照，rollback 必填；"
                             "create/list 不接受"},
        "dry_run": {"type": "bool", "required": False,
                    "desc": "仅 rollback：true 只预览恢复计划不写盘（默认 true）"},
        "label": {"type": "str", "required": False,
                  "desc": "仅 create：快照标签（写 manifest，便于 diff/审计辨识）"},
        "files": {"type": "list[str]", "required": False,
                  "desc": "仅 create：相对 workdir 的文件列表，默认 structure.json + "
                          "popo_blocks.json + 可选 footnote_bindings.json；"
                          "不存在时记 manifest.missing_files，回滚删除后建文件。"
                          "显式 files 时只处理指定文件；旧快照没有 missing_files 时"
                          "不推断原文件不存在"},
    },
    returns={
        "action": "str：create|diff|rollback|list（本次执行的动作）",
        "snapshot": "str|null：create/diff/rollback 的快照名（list 时为 null）",
        "dir": "str|null：快照绝对路径（create）",
        "files": "list[{name, bytes, sha256}]|null（create，存在的文件）",
        "missing_files": "list[str]|null：拍摄时不存在、回滚需删除后建副本的文件",
        "created": "str|null：ISO 时间（create）",
        "label": "str|null：快照标签（create）",
        "count": "int|null：diff 的改动条数 / list 的快照个数",
        "changes": "list[{file, path, op, before, after}]（diff）或 "
                   "list[{file, op, before_sha256, after_sha256}]（rollback）",
        "truncated": "bool|null：diff 超过 300 条被截断",
        "dry_run": "bool|null：rollback 默认 true=只预览不写盘；显式 false 才实际恢复",
        "restored": "list[str]|null：rollback 将恢复/已恢复的文件（相对 workdir）",
        "removed": "list[str]|null：rollback 将删除/已删除的快照后新建文件",
        "pre_rollback_snapshot": "str|null：rollback 真写前的 pre-rollback 快照名",
        "snapshots": "list[{snapshot, dir, created, created_ns, label, files}]（list）",
        "latest": "str|null：最新快照名（list）",
        "root": "str：备份根目录（list）",
        "note": "str|null：口径说明（diff/list）",
    },
    tags=("safety", "write"),
)
def snapshot(ctx, params):
    action = _action_of(params)
    snapshot_name = params.get("snapshot")
    if action == "create":
        if snapshot_name is not None:
            raise BcaError("action=create 不接受参数 snapshot（create 只拍新快照）")
        if "dry_run" in params:
            raise BcaError("action=create 不接受参数 dry_run（create 本身就写快照）")
        payload = _snapshot_create_impl(ctx, params)
        payload["action"] = action
        return payload
    if action == "list":
        if snapshot_name is not None:
            raise BcaError("action=list 不接受参数 snapshot")
        if "dry_run" in params:
            raise BcaError("action=list 不接受参数 dry_run（list 只读）")
        if "label" in params or "files" in params:
            raise BcaError("action=list 不接受参数 label/files（属于 action=create）")
        payload = _snapshot_list_impl(ctx)
        payload["note"] = "按 created 升序列出 <run_dir>/backups/ 下 manifest 完整的快照；latest 为最新一个"
        payload["snapshot"] = None
        payload["action"] = action
        return payload
    if action == "diff":
        if "dry_run" in params:
            raise BcaError("action=diff 不接受参数 dry_run（diff 只读）")
        if "label" in params or "files" in params:
            raise BcaError("action=diff 不接受参数 label/files（属于 action=create）")
        payload = _diff_report_impl(ctx, {"snapshot": snapshot_name})
        payload["action"] = action
        payload["note"] = ("对比快照与当前产物；带唯一 id 的块表（popo_blocks）按 id 对齐，"
                           "最多返回 300 条改动（truncated=true 表示截断）")
        return payload
    # rollback
    if "label" in params or "files" in params:
        raise BcaError("action=rollback 不接受参数 label/files（属于 action=create）")
    payload = _rollback_impl(ctx, {
        "snapshot": snapshot_name,
        "dry_run": params.get("dry_run", True),
    })
    payload["action"] = action
    return payload
