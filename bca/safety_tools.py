"""safety_tools.py — 变更安全层：backup / rollback / diff_report + 快照助手。

纪律：
- 快照存 <run_dir>/backups/<YYYYmmdd-HHMMSS-随机4位>/，内含 manifest.json
  （schema 版本、created、label、每个文件的 name/bytes/sha256）与文件副本；
- rollback 先校验 manifest 与快照文件 hash 一致（不完整/被改 -> BcaError，不动作），
  真撤回滚前自动给当前状态再拍一个 pre-rollback 快照；
- backup 只接受相对 workdir 的路径，禁止逃逸出 workdir；
- 失败方向 = 不动作。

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
    """给 workdir 下的文件拍快照。

    Args:
        label: 快照标签（写 manifest，便于 diff/审计辨识）。
        files: 相对 workdir 的文件名列表，默认 structure.json + popo_blocks.json。
        allow_missing: True 时跳过不存在的文件（回滚前的 pre-rollback 快照用）。

    Returns:
        {snapshot, dir, files:[{name, bytes, sha256}], created, label}
    """
    names = list(files) if files else list(DEFAULT_BACKUP_FILES)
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

    missing = [name for name, target in resolved if not target.is_file()]
    if missing and not allow_missing:
        raise BcaError("备份文件不存在: {}".format(", ".join(missing)))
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
    }
    write_json_atomic(snap_dir / MANIFEST_NAME, manifest)
    return {"snapshot": tag, "dir": str(snap_dir), "files": entries,
            "created": created, "label": label or ""}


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


# ── backup ─────────────────────────────────────────────────────

@tool(
    name="backup",
    summary="给当前产物拍快照（可 rollback 恢复），默认备份 structure/popo_blocks",
    params={
        "label": {"type": "str", "required": False, "desc": "快照标签（写 manifest）"},
        "files": {"type": "list[str]", "required": False,
                  "desc": "相对 workdir 的文件列表，默认 structure.json + popo_blocks.json"},
    },
    returns={
        "snapshot": "str 快照目录名",
        "dir": "str 快照绝对路径",
        "files": "list[{name, bytes, sha256}]",
        "created": "str ISO 时间",
    },
    tags=("safety", "write"),
)
def backup(ctx, params):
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
        "backup", {"label": label, "files": files or list(DEFAULT_BACKUP_FILES)},
        "快照 {}（{} 个文件）".format(snapshot["snapshot"], len(snapshot["files"])),
        extra={"snapshot": snapshot["snapshot"], "snapshot_dir": snapshot["dir"]})
    return {"snapshot": snapshot["snapshot"], "dir": snapshot["dir"],
            "files": snapshot["files"], "created": snapshot["created"],
            "label": snapshot["label"]}


# ── rollback ───────────────────────────────────────────────────

@tool(
    name="rollback",
    summary="把产物恢复到某个快照（先校验快照完整，真撤回滚前再拍 pre-rollback 快照）",
    params={
        "snapshot": {"type": "str", "required": True, "desc": "快照目录名"},
        "dry_run": {"type": "bool", "required": False,
                    "desc": "true 只预览恢复计划不写盘（默认 true）"},
    },
    returns={
        "dry_run": "bool",
        "snapshot": "str",
        "restored": "list[str]",
        "pre_rollback_snapshot": "str|null",
        "changes": "list[{file, op, before_sha256, after_sha256}]",
    },
    tags=("safety", "write"),
)
def rollback(ctx, params):
    snapshot_name = params.get("snapshot")
    dry_run = params.get("dry_run", True)
    if not isinstance(dry_run, bool):
        raise BcaError("dry_run 必须是 bool（true/false）")
    snap_dir = _resolve_snapshot_dir(ctx, snapshot_name)
    _manifest, entries = _verify_snapshot(snap_dir)

    changes = []
    targets = []
    for entry in entries:
        target = _workdir_target(ctx, entry["name"])
        targets.append((entry, target))
        before = _sha256_file(target) if target.is_file() else None
        changes.append({
            "file": entry["name"],
            "op": "restore",
            "before_sha256": before,
            "after_sha256": entry["sha256"],
        })
    restored = [entry["name"] for entry in entries]

    if dry_run:
        return {"dry_run": True, "snapshot": snap_dir.name,
                "restored": restored, "pre_rollback_snapshot": None,
                "changes": changes}

    # 真撤回滚前先给当前状态拍快照（存在的文件才进快照；全都不存在则不拍）
    existing_names = [entry["name"] for entry, target in targets if target.is_file()]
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
    ctx.invalidate()
    ctx.record_action(
        "rollback", {"snapshot": snap_dir.name},
        "回滚到快照 {}（{} 个文件）".format(snap_dir.name, len(entries)),
        extra={"pre_rollback_snapshot": pre_name, "restored": restored})
    return {"dry_run": False, "snapshot": snap_dir.name,
            "restored": restored, "pre_rollback_snapshot": pre_name,
            "changes": changes}


# ── diff_report ────────────────────────────────────────────────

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


@tool(
    name="diff_report",
    summary="对比快照与当前产物（JSON 结构化 diff，带唯一 id 的块表按 id 对齐；默认最新快照）",
    params={
        "snapshot": {"type": "str", "required": False,
                     "desc": "快照目录名，默认最新快照"},
    },
    returns={
        "snapshot": "str",
        "count": "int",
        "changes": "list[{file, path, op, before, after}]",
        "truncated": "bool 超过 300 条被截断",
    },
    tags=("safety", "read"),
)
def diff_report(ctx, params):
    snapshot_name = params.get("snapshot")
    if snapshot_name is not None:
        snap_dir = _resolve_snapshot_dir(ctx, snapshot_name)
    else:
        snapshots = _list_snapshot_dirs(ctx)
        if not snapshots:
            raise BcaError(
                "没有任何快照可用（先调用 backup）；备份根: {}".format(ctx.backup_root))
        snap_dir = snapshots[-1]
    _manifest, entries = _load_manifest(snap_dir)

    changes = []
    truncated = False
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
