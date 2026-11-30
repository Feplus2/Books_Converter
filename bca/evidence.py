# -*- coding: utf-8 -*-
"""bca/evidence.py — 页图证据契约（质量门 Task 1）。

为什么单独一个模块：脚注/续写/伪文字三个域的质量门都要「一张页图 + 哈希 + 页码」
才能放行，校验口径只能有一份；它不是工具（工具面仍 30），只给 verify / bind 共用。

契约（失败方向 = 不动作）：
- 证据必须是 dict；`kind` 为 `page_image`（binding 级证据形态）或本域的观测类别
  （footnote / footnote_shared / not_a_marker / continuation / contd / pseudo_text）；
- `path` 非空字符串，绝对路径或相对 `<run_dir>` 的路径，解析后必须仍在 `run_dir` 内
  （越界一律拒绝，绝不读用户书库）；
- `sha256` 必须是 64 位小写 hex，且与文件实际哈希一致；
- `page` 必须是正整数（bool 拒绝）；本模块校验类型，调用方必须把 page 与 finding
  的实际页锚定。`footnote_bind` 限 marker 页（low）或 marker/注文页（medium）；
  verify 的同页 finding 限本页、共享注逐 claimant 限实际 marker 页（binding.page，
  缺失回退块页；注文页不能替代）、contd 限相邻页；
  页级续注用 kind=footnote + action=continuation，限注文页/前一页并逐注文对齐；
  action=no_marker_in_source 限注文页，且必须附非空 note 说明页图确实无 marker；
  OCR 漏号不得用这两种观测类别冒充已恢复；
  blocked/待合并 contd 必须实际处置后重扫，动作声明不能替代结果；
- 其余 `block_id` / `note_block_id` / `action` / `note` 只做类型校验并原样返回。
  `target_block_id` 仅用于 contd 域，须为非 bool 整数；contd_chain 须与该候选的 contd
  完全一致，paragraph_continuation 有 declared_contd 时须与 declared_target.id 一致，
  未声明目标时不强加。缺目标或错目标不得用同源旧证据清门；pending.target_block_id
  保留申报id，evidence_target_required表示未解析到实际目标。
  可选 `marker` 必须是非空字符串；同一块有多个共享注 claimant 时，`footnote_shared`
  必须逐 slot 带对应 marker，不能用一条块级证据清掉整组。跨块单 claimant 的旧证据
  不要求补 marker。共享注的 pending.page 指实际 marker 页；expected_pages 仅汇总
  marker/注文位置，evidence_page_policy=each_claimant_actual_marker_page 才是放行口径。
  `continuation` 仅属于脚注域，不能冒充 contd 证据；影印 artifact 的复核沿用
  `pseudo_text + keep`，由 plate 门核对记录中的裁剪件哈希，不新增工具或证据域。
  页码是人工/工具提交的 artifact 关联，哈希只证明文件未被替换，不证明图像内容
  已由模型或人工核看；不能拿“文件存在”冒称内容已经复核。
- `bbox` 只对本模块透传、不做二次判定：`action=non_content_region`（图版门的
  「无来源块区域」处置）必须自带 `bbox`，由 `_plate_gate` 用同一个窄校验要求它与
  待审记录的 bbox 数值完全相等，同页多区域不得共用一条页级证据；缺该字段由调用方
  拒绝，其它动作携带 `bbox` 不改变本模块的校验口径。区域证据仍是一张真实页图 +
  哈希 + 页码，bbox 只标明处置对象，不证明图像内容已核看。
任何不满足都抛 `BcaError(needs_human=True)`（由 registry 包成 ok=false）。
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

from .context import BcaError

#: 页图 artifact 的本体形态
PAGE_IMAGE = "page_image"

#: 域 → 该域允许的观测类别（page_image 对任何域都允许）
DOMAIN_KINDS = {
    "matter_text": (),
    "heading": (),
    "footnote": ("footnote", "footnote_shared", "not_a_marker", "continuation"),
    "contd": ("contd",),
    "pseudo_text": ("pseudo_text",),
}
EXPECTED_KINDS = tuple(DOMAIN_KINDS)

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def _reject(message):
    raise BcaError(message, needs_human=True)


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _resolve_inside_run_dir(ctx, raw_path):
    candidate = Path(raw_path)
    if not candidate.is_absolute():
        candidate = ctx.run_dir / candidate
    base = ctx.run_dir.resolve()
    try:
        resolved = candidate.resolve()
    except OSError as exc:  # 路径本身非法（长度/权限）也算拒绝
        _reject("证据路径无法解析: {}（{}）".format(raw_path, exc))
    try:
        resolved.relative_to(base)
    except ValueError:
        _reject("证据路径越界：{} 不在本任务 run_dir {} 内".format(
            resolved, base))
    return resolved, base


def checked_page_evidence(ctx, raw, expected_kind):
    """校验一条页图证据，返回规范化字段（供 verify / bind 统一使用）。"""
    if expected_kind not in DOMAIN_KINDS:
        _reject("expected_kind 只允许 {}，收到 {!r}".format(
            "/".join(EXPECTED_KINDS), expected_kind))
    if not isinstance(raw, dict):
        _reject("页图证据必须是对象（dict），收到 {!r}".format(type(raw).__name__))

    kind = raw.get("kind")
    if not isinstance(kind, str) or not kind.strip():
        _reject("页图证据缺少 kind（非空字符串）")
    kind = kind.strip()
    allowed = (PAGE_IMAGE,) + DOMAIN_KINDS[expected_kind]
    if kind not in allowed:
        _reject("kind={!r} 与预期类别 {} 不匹配（允许 {}）".format(
            kind, expected_kind, "/".join(allowed)))

    path = raw.get("path")
    if not isinstance(path, str) or not path.strip():
        _reject("页图证据的 path 必须是非空字符串")
    path = path.strip()

    sha256 = raw.get("sha256")
    if not isinstance(sha256, str) or not _SHA256_RE.match(sha256.strip()):
        _reject("页图证据的 sha256 必须是 64 位小写 hex 字符串")
    sha256 = sha256.strip()

    page = raw.get("page")
    if not _is_int(page) or page <= 0:
        _reject("页图证据的 page 必须是正整数（收到 {!r}）".format(page))

    block_id = raw.get("block_id")
    if block_id is not None and not _is_int(block_id):
        _reject("block_id 必须是整数（收到 {!r}）".format(block_id))
    note_block_id = raw.get("note_block_id")
    if note_block_id is not None and not _is_int(note_block_id):
        _reject("note_block_id 必须是整数（收到 {!r}）".format(note_block_id))
    target_block_id = raw.get("target_block_id")
    if target_block_id is not None and (expected_kind != "contd" or not _is_int(target_block_id)):
        _reject("target_block_id 仅用于 contd 且必须是整数（收到 {!r}）".format(
            target_block_id))
    action = raw.get("action")
    if action is not None and (not isinstance(action, str) or not action.strip()):
        _reject("action 必须是非空字符串（收到 {!r}）".format(action))
    note = raw.get("note")
    if note is not None and not isinstance(note, str):
        _reject("note 必须是字符串（收到 {!r}）".format(note))
    marker = raw.get("marker")
    if marker is not None and (not isinstance(marker, str) or not marker.strip()):
        _reject("marker 必须是非空字符串（收到 {!r}）".format(marker))

    resolved, base = _resolve_inside_run_dir(ctx, path)
    if not resolved.is_file():
        _reject("页图证据文件不存在: {}".format(resolved))
    try:
        digest = hashlib.sha256(resolved.read_bytes()).hexdigest()
    except OSError as exc:
        _reject("页图证据读取失败 {}: {}".format(resolved, exc))
    if digest != sha256:
        _reject("页图证据哈希不符: {} 实际 {}，声明 {}".format(
            resolved.name, digest, sha256))

    try:
        relative = str(resolved.relative_to(base)).replace("\\", "/")
    except ValueError:  # 理论上不可达（上面已校验），保守回退绝对路径
        relative = str(resolved)
    normalized = {
        "kind": kind,
        "artifact": PAGE_IMAGE,
        "domain": expected_kind,
        "path": relative,
        "resolved_path": str(resolved),
        "sha256": digest,
        "page": page,
    }
    if block_id is not None:
        normalized["block_id"] = block_id
    if note_block_id is not None:
        normalized["note_block_id"] = note_block_id
    if target_block_id is not None:
        normalized["target_block_id"] = target_block_id
    if action is not None:
        normalized["action"] = action.strip()
    if note is not None:
        normalized["note"] = note
    if marker is not None:
        normalized["marker"] = marker
    # 只透传不判定：区域处置的 bbox 由 _plate_gate 按记录定向校验（见契约）。
    bbox = raw.get("bbox")
    if bbox is not None:
        normalized["bbox"] = bbox
    return normalized


def evidence_domain(kind):
    """观测类别 → 所属域；未知返回 None（调用方决定拒绝）。"""
    for domain, kinds in DOMAIN_KINDS.items():
        if kind in kinds:
            return domain
    return None
