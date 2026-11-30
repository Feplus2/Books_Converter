"""mutate_tools.py — 受控改块：popo_update（update/unescape 两用）/ popo_remove /
popo_insert / popo_insert_text。

纪律：
- dry_run 默认 true，只返回将要发生的改动；
- 真写前自动快照 popo_blocks.json（可 rollback 恢复）；
- popo_update：
  - op=update（默认）改块字段，字段白名单 _ALLOWED_FIELDS；改 content 必须给 evidence，
    只加风格注解（style/style_group）不需要 evidence；
  - 编号 page_footnote 不得改型；误标的无号正文可依真实页图恢复 text；显式 notes／章末／书末 text 注文可在首号不变时
    纠正为 page_footnote；独立目标不得折叠或删除；无号续段不受影响，同源同文的另一完整块保留时允许去重；
  - op=unescape 保守机械反转义 MinerU 工件（'\\$'→'$'、'\\_'→'_'），逐字段判断、
    模糊则跳过（吸收旧 popo_unescape 工具，能力不丢）；
  - style 写入前过 popo.styles 白名单（is_allowed_style）；未知 style 非空 -> BcaError
    不写盘；空串/null = 清除字段；style_group 走 normalize_style_group 且超 64 字拒绝；
  - 源字更正闸门（source_text_correction，默认 false）：传 true 才允许改"源字错"，
    先经 bca/policy.py 解析策略（参数 > 环境变量 BCA_SOURCE_TEXT_POLICY > 会话
    bca_session.json > 默认 conservative），不是 aggressive 即拒绝（needs_human）；
    aggressive 下 edits 每条必须带非空 evidence（从页面图像/冗余材料原样取回），
    缺证据拒绝；通过后仍走 dry_run/快照/审计。不传该参数 = 旧行为完全不变；
- contd 写通道（popo_update / popo_insert）：先由 _checked_contd 只接受
  -1（无续写）或**存在**的块 id；popo_insert 的合法目标集在**构表之后**从块表实际 id
  取（既有块 + 本批确实插入的新块），不由 items 条数推算；
  非整数（含 bool）/负数非 -1/不存在的 id 一律 BcaError、不写盘 —— 失败方向=
  不写，绝不制造悬空续写引用；
  - 构表后再由 _checked_contd_reading_order 拒绝正向越过未并入续写链的独立正文块；
    只隔脚注等非正文块或中间块本身也是 contd 目标时不拒绝；
  - **不**校验自指（contd=自身 id）与 A→B→A 环：这类语义问题无证据不猜，
    归只读巡检（Task 3 的 contd_chain）与页图复核；
- popo_remove 先归档被移除块（archive/removed_blocks_*.jsonl，内容可找回）
  再快照、再移除；所有 id 必须存在，全量校验后 all-or-nothing；
  - 删块前用 _dangling_contd 查"谁还指向被删块"：dry_run 直接返回 dangling_contd；
    apply 时若没显式传 clear_contd=true，在归档/快照/写盘**之前**报 BcaError
    （一条都不删、一份归档都不写、一个快照都不拍）；
  - 只有 clear_contd=true 才把指向被删块的 contd 置 -1，且与删块同一次原子写、
    同一快照、同一条审计记录（不存在"块已删、引用还在"的中间态）；
  - 绝不自动把 contd 改指向"下一块"：要不要重连下一块是 agent 依页面证据做的
    判断，不是工具的默认动作；
  - 守卫只覆盖 contd 一个字段：table_merge（跨页表格伙伴 id）、
    render_as_image.block_ids 等其它引用字段同样可能因删块而悬空，本任务**未处理**
    （列为 Task 3 调查项，不声称已修）；
- popo_insert(mode=stage1|image) 同一写通道两用：mode=stage1（默认）把 Stage1 里完好、
  被 Stage2 丢掉的块原样插回（content 只从 Stage1 取，set 可覆盖 type/level 等字段）；
  非嵌套插回的精确 source_id 已存在时拒绝且不写盘；需要移动先审旧块，不重复插回；
  嵌套 image_footnote/table_footnote 必须在原字段中唯一匹配并核验父块与角色，
  链接只作用于本批新建注文，不重写既有块；
  mode=image 插入 image 块（asset+bbox，可选 caption；实现懒加载 image_asset_tools 的
  insert_image_impl —— 2026-11-01 工具合并把旧 popo_insert_image 并入本工具）；
  全量校验后一次应用；
- popo_insert_text 插入 Stage1 里根本不存在的"合成块"（典型：页图上有、OCR
  丢掉的「一」「三」区切标题）；content 由 BCA 依页图证据给出，新块 id =
  现有最大 id+1、source_label=bca_insert_text；内部 _bca_insert_anchor 保存
  direction/anchor_id 供三格式保持插入关系；同页同 type 同内容走 skipped
  去重护栏；全量校验后一次应用；
- 失败方向 = 不动作。
"""

from __future__ import annotations

import copy
import math

from .context import BcaError, write_json_atomic
from .pdf_tools import squash_fold
from .policy import POLICY_CHOICES, resolve_source_text_policy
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

_UPDATE_OPS = ("update", "unescape", "matter_text")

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


def _index_blocks(blocks, allow_legacy_synthetic=False):
    by_id = {}
    duplicates = []
    for block in blocks:
        if not isinstance(block, dict):
            continue
        block_id = block.get("id")
        if not _is_int(block_id) and not (allow_legacy_synthetic
                                         and isinstance(block_id, float)
                                         and math.isfinite(block_id) and block_id > 0):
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


def _parse_ids(raw, key, allow_legacy_synthetic=False):
    if not isinstance(raw, list) or not raw:
        raise BcaError("{} 必须是非空整数数组".format(key))
    ids = []
    seen = set()
    for item in raw:
        if not _is_int(item) and not (allow_legacy_synthetic and isinstance(item, float)
                                     and math.isfinite(item) and item > 0):
            raise BcaError("{} 必须是整数数组".format(key))
        if item in seen:
            raise BcaError("{} 有重复 id: {}".format(key, item))
        seen.add(item)
        ids.append(item)
    return ids


# ── contd 写通道校验与删块守卫 ─────────────────────────────────

def _checked_contd(value, popo_ids):
    """校验 contd 写入值：-1（无续写）或**存在**的块 id；其余一律 BcaError。

    contd 语义 = "本块续写到哪一块"。指向不存在/已删的块会让渲染层静默断链
    （秦汉 id49→id52 那种），所以这里只放行 -1 和确实存在的 id；
    失败方向 = 不写盘：宁可不写，也不造悬空续写引用。
    """
    if not _is_int(value):
        raise BcaError(
            "contd 必须是整数块 id 或 -1（无续写），收到 {!r}（{}）".format(
                value, type(value).__name__))
    if value == -1:
        return value
    if value < 0:
        raise BcaError(
            "contd 只允许 -1（无续写）或存在的块 id，收到负数 {}".format(value))
    if value not in popo_ids:
        raise BcaError(
            "contd 指向的块不存在: {}（拒绝写入悬空续写引用；确要断开续写请写 -1）"
            .format(value))
    return value


def _checked_contd_reading_order(blocks, source_id, target_id):
    if target_id == -1:
        return
    positions = {
        block.get("id"): index for index, block in enumerate(blocks)
        if isinstance(block, dict) and _is_int(block.get("id"))
    }
    if source_id not in positions or target_id not in positions:
        return
    from popo.inference import independent_text_between
    blockers = independent_text_between(
        blocks, positions[source_id], positions[target_id])
    if blockers:
        raise BcaError(
            "contd 不允许越过独立正文或真实标题块 {}（{} → {}）；拒绝写入，不得重排正文"
            .format(blockers, source_id, target_id))


def _dangling_contd(blocks, removed_ids):
    """列出"指向即将被删块"的块（删完就会变悬空续写），供 dry_run 报与 apply 拦截。

    只收 contd 是整数且 ≥0 的入边：-1 是"无续写"，非整数是别的数据问题
    （归只读巡检管，写通道不猜）。自己也要被删的块不计（两条都删就不存在悬空）。
    """
    removed = set(removed_ids)
    dangling = []
    for block in blocks:
        if not isinstance(block, dict):
            continue
        if block.get("id") in removed:
            continue
        contd = block.get("contd", -1)
        if not _is_int(contd) or contd < 0 or contd not in removed:
            continue
        dangling.append({
            "id": block.get("id"),
            "page": block.get("page"),
            "contd": contd,
            "content": _truncate(block.get("content", "")),
        })
    return dangling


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


def _explicit_notes_page(structure, page):
    if not _is_int(page) or not isinstance(structure, dict):
        return False
    for item in structure.get("back_matter") or []:
        if not isinstance(item, dict) or item.get("type") != "notes":
            continue
        start, end = item.get("page_start"), item.get("page_end")
        if _is_int(start) and _is_int(end) and start <= page <= end:
            return True
    return False


def _numbered_note_identities(blocks, structure, section_scopes=None):
    from .footnote_tools import _note_leading

    scopes = section_scopes or {}
    identities = {}
    for block in blocks:
        if not isinstance(block, dict):
            continue
        block_type = block.get("type")
        block_id = block.get("id")
        if block_type not in ("page_footnote", "text", "paragraph", "footnote") or not _is_int(block_id):
            continue
        content = (block.get("content") or "").strip()
        leading = _note_leading(
            content, allow_space_number=(block_type == "page_footnote"))
        if not leading or leading["key"][0] not in ("number", "circled"):
            continue
        if (block_type != "page_footnote"
                and not _explicit_notes_page(structure, block.get("page"))
                and scopes.get(block_id) not in ("chapter_end", "book_end")):
            continue
        identities[block_id] = {
            "key": leading["key"], "content": content, "type": block_type,
            "source_id": block.get("source_id"),
        }
    return identities


def _note_section_scopes(ctx):
    from .footnote_tools import _analyze

    return {
        block_id: section.get("scope")
        for section in _analyze(ctx)["sections"]
        for block_id in section.get("block_ids") or []
    }


def _checked_numbered_note_update(before, after, edited_ids, structure, section_scopes=None):
    before_by_id = _index_blocks(before)
    after_by_id = _index_blocks(after)
    protected = _numbered_note_identities(before, structure, section_scopes)
    after_identities = _numbered_note_identities(after, structure, section_scopes)
    for block_id in edited_ids:
        note = protected.get(block_id)
        if note is None:
            continue
        target = after_by_id.get(block_id)
        if target is None:
            raise BcaError("编号注文不得删除独立目标（未做任何改动）")
        if note["type"] == "page_footnote" and target.get("type") != note["type"]:
            raise BcaError(
                "编号注文不得改型；会丢失独立绑定目标（未做任何改动）")
        after_note = after_identities.get(block_id)
        if after_note is None or after_note["key"] != note["key"]:
            raise BcaError("编号注文首号不得改变（未做任何改动）")
    for note_id, note in protected.items():
        for target_id in edited_ids:
            if target_id == note_id:
                continue
            target = after_by_id.get(target_id)
            if not isinstance(target, dict):
                continue
            content = target.get("content") or ""
            previous = (before_by_id.get(target_id) or {}).get("content") or ""
            if note["content"] and note["content"] in content and note["content"] not in previous:
                raise BcaError(
                    "编号注文不得并入其他块；须保留独立目标（未做任何改动）")


def _checked_numbered_note_removal(blocks, targets, structure, section_scopes=None):
    removed_ids = {block["id"] for block in targets}
    remaining = [block for block in blocks if block.get("id") not in removed_ids]
    protected = _numbered_note_identities(blocks, structure, section_scopes)
    remaining_identities = _numbered_note_identities(remaining, structure, section_scopes)
    for target in targets:
        note = protected.get(target["id"])
        if note is None:
            continue
        duplicate_remaining = any(
            other["source_id"] and other["source_id"] == note["source_id"]
            and other["content"] == note["content"] and other["type"] == note["type"]
            for other in remaining_identities.values())
        if not duplicate_remaining:
            raise BcaError(
                "编号注文不得删除独立目标；仅同源同文的另一完整块保留时才可去重")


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

    # 源字更正闸门：只有显式声明 + aggressive + 逐条证据才允许改源字错。
    # 不传该参数（默认 false）= 旧行为完全不变（加工损伤/结构修复照旧可写）。
    source_text_correction = _get_bool(
        params, "source_text_correction", False)
    policy = None
    policy_source = None
    if not source_text_correction and "source_text_policy" in params:
        raise BcaError(
            "source_text_policy 只与 source_text_correction=true 同用；"
            "普通改块不需要源字更正闸门（未做任何改动）")
    if source_text_correction:
        policy, policy_source = resolve_source_text_policy(ctx, params)
        if policy != "aggressive":
            raise BcaError(
                "源字更正需要 aggressive，当前 {}（来源 {}）：silent/conservative 档"
                "保留源字、不改字；确需更正请切换策略并逐条给页面图像/冗余材料证据"
                .format(policy, policy_source),
                needs_human=True)
    allowed_edit_keys = (
        ("id", "set", "evidence") if source_text_correction else ("id", "set"))

    # 全量校验（字段白名单/style 白名单/contd 目标存在性/块存在性/证据），
    # 任何一条非法都不动作
    by_id = _index_blocks(ctx.popo_blocks)
    normalized = []
    for i, edit in enumerate(edits):
        if not isinstance(edit, dict):
            raise BcaError("edits[{}] 必须是对象 {{id, set}}".format(i))
        unknown = [k for k in edit if k not in allowed_edit_keys]
        if unknown:
            raise BcaError(
                "edits[{}] 含未知字段 {}；只允许 {}".format(
                    i, ", ".join(unknown), "/".join(allowed_edit_keys)))
        if "id" not in edit or "set" not in edit:
            raise BcaError("edits[{}] 必须同时有 id 和 set".format(i))
        edit_evidence = ""
        if source_text_correction:
            raw_evidence = edit.get("evidence")
            if not isinstance(raw_evidence, str) or not raw_evidence.strip():
                raise BcaError(
                    "source_text_correction=true 时 edits[{}] 必须带非空 evidence："
                    "说明从页面图像/冗余材料哪一处原样取回（禁止生成式猜补）"
                    .format(i))
            edit_evidence = raw_evidence.strip()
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
            elif field == "contd":
                cleaned[field] = _checked_contd(raw_value, by_id)
            else:
                cleaned[field] = raw_value
        normalized.append((block_id, cleaned, edit_evidence))

    missing = sorted({entry[0] for entry in normalized
                      if entry[0] not in by_id})
    if missing:
        raise BcaError("块不存在: {}（未做任何改动）".format(
            ", ".join(str(i) for i in missing)))

    # 在副本上应用，生成 before/after diff（清除字段：after=null）
    work = copy.deepcopy(ctx.popo_blocks)
    work_by_id = _index_blocks(work)
    changes = []
    for block_id, fields, edit_evidence in normalized:
        block = work_by_id[block_id]
        for field, value in fields.items():
            if value is _CLEAR_FIELD:
                change = {"id": block_id, "field": field,
                          "before": copy.deepcopy(block.get(field)),
                          "after": None}
                block.pop(field, None)
            else:
                change = {"id": block_id, "field": field,
                          "before": copy.deepcopy(block.get(field)),
                          "after": copy.deepcopy(value)}
                block[field] = copy.deepcopy(value)
            if edit_evidence:
                change["evidence"] = edit_evidence
            changes.append(change)

    for block_id, fields, _edit_evidence in normalized:
        if "contd" in fields:
            _checked_contd_reading_order(work, block_id, fields["contd"])
    _checked_numbered_note_update(
        ctx.popo_blocks, work, {entry[0] for entry in normalized}, ctx.structure,
        _note_section_scopes(ctx))

    payload = {"dry_run": True, "changes": changes, "backup": None,
               "written": False}
    if source_text_correction:
        payload.update({"source_text_correction": True,
                        "source_text_policy": policy,
                        "policy_source": policy_source})
    if dry_run:
        return payload

    audit_params = {
        "op": "update", "reason": reason, "evidence": evidence,
        "ids": sorted({entry[0] for entry in normalized}),
    }
    if source_text_correction:
        audit_params.update({
            "source_text_correction": True,
            "source_text_policy": policy,
            "policy_source": policy_source,
            "item_evidence": [{"id": entry[0], "evidence": entry[2]}
                              for entry in normalized],
        })
    snapshot = create_snapshot(ctx, label="popo_update", files=[_POPO_NAME])
    write_json_atomic(ctx.popo_blocks_path, work)
    ctx.invalidate()
    summary = "改 popo 块 {} 处（{}）".format(len(changes), reason)
    if source_text_correction:
        summary += "［源字更正：{}/{}］".format(policy, policy_source)
    ctx.record_action(
        "popo_update", audit_params, summary,
        extra={"snapshot": snapshot["snapshot"], "snapshot_dir": snapshot["dir"]})
    payload.update({
        "dry_run": False, "changes": changes,
        "backup": snapshot["snapshot"], "written": True,
        "backup_dir": snapshot["dir"],
    })
    return payload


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

_POPO_UPDATE_ONLY_PARAMS = (
    "edits", "source_text_correction", "source_text_policy")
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
            "改 content 要 evidence，style 过白名单；改源字错需 source_text_correction=true + "
            "aggressive 策略 + 逐条证据；编号 page_footnote 不得改型；误标的无号正文可依真实页图恢复 text，独立目标不得折叠/删除）/ op=unescape 保守机械反转义 / "
            "op=matter_text 对已举证的单个前后页header/aside显式显示或撤销",
    params={
        "op": {"type": "str", "required": False, "default": "update",
               "enum": ["update", "unescape", "matter_text"],
               "desc": "update=改块字段；unescape=保守机械反转义；matter_text=ids只给一块，带page_evidence{kind:page_image,path,sha256,page,note}启用显示，enabled=false撤销"},
        "edits": {"type": "list[{id, set, evidence?}]", "required": False,
                  "desc": "仅 op=update：要改的块与字段，例：[{id: 123, set: {level: 2}}]；"
                          "style/style_group 传 null 或空串=清除字段；"
                          "source_text_correction=true 时每条必须带 evidence"},
        "ids": {"type": "list[int]", "required": False,
                "desc": "op=unescape只处理这些块（缺省全部）；op=matter_text必须显式给恰好一个块id"},
        "fields": {"type": "list[str]", "required": False, "default": ["content"],
                   "desc": "仅 op=unescape：要处理的文本字段（默认 ['content']）"},
        "reason": {"type": "str", "required": True, "desc": "为什么改（写审计日志）"},
        "evidence": {"type": "str", "required": False,
                     "desc": "证据定位；op=update 改 content 时必填，op=unescape 时必填"},
        "source_text_correction": {
            "type": "bool", "required": False,
            "desc": "仅 op=update：true=本次改的是**源字错**（笔误/OCR 偶发错字），"
                    "需策略为 aggressive 且 edits 每条带 evidence；默认 false=旧行为不变。"
                    "加工损伤/结构修复不要传（不受源字开关影响）"},
        "source_text_policy": {
            "type": "str", "required": False, "enum": list(POLICY_CHOICES),
            "desc": "仅与 source_text_correction=true 同用：本次源字更正的力度"
                    "（silent/conservative/aggressive；缺省按 环境变量>会话>默认 conservative）"},
        "dry_run": {"type": "bool", "required": False,
                    "desc": "true 只预览 diff 不写盘（默认 true）"},
        "enabled": {"type":"bool","required":False,"default":True,"desc":"仅matter_text：启用/撤销单块显示标记"},
        "page_evidence": {"type":"dict","required":False,"desc":"仅matter_text：已有page_image证据{path,sha256,page,note}，必须亲读且页码对应"},
    },
    returns={
        "op": "str：update|unescape|matter_text（回显本次操作）",
        "dry_run": "bool",
        "changes": "list[{id, field, before, after, evidence?}]；清除字段时 after=null；"
                   "source_text_correction=true 时每条带该 edit 的 evidence",
        "source_text_correction": "bool（仅传了该参数时回显 true）",
        "source_text_policy": "str（源字更正时回显生效档位）",
        "policy_source": "str：param/env/session/default（源字更正时回显）",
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
    if op == 'matter_text':
        if any(k in params for k in {'edits','fields','evidence','source_text_correction','source_text_policy'}):
            raise BcaError('matter_text不接受普通改块/反转义专用参数')
        from .matter_text_tools import update_matter_text
        return update_matter_text(ctx,params)
    if any(k in params for k in {'enabled','page_evidence'}):
        raise BcaError('enabled/page_evidence仅适用于op=matter_text')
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
    summary="归档后移除 popo 块（幻影页眉/重复块），内容可在 archive 找回；"
            "编号注文独立目标不可删（同源同文去重除外）；"
            "删块会造成 contd 悬空时必须显式 clear_contd=true（只置 -1，不自动重连）",
    params={
        "ids": {"type": "list[int]", "required": True, "desc": "要移除的块 id"},
        "allow_legacy_synthetic_ids": {"type": "bool", "required": False, "default": False,
                                        "desc": "true时仅允许归档移除source_id和source_label均为空的旧合成非整数ID；默认false保持拒绝"},
        "reason": {"type": "str", "required": True, "desc": "为什么移除（写归档+审计）"},
        "evidence": {"type": "str", "required": True,
                     "desc": "证据定位（为什么判定它是幻影/内容在哪可找回）"},
        "dry_run": {"type": "bool", "required": False,
                    "desc": "true 只预览不写盘（默认 true）"},
        "clear_contd": {"type": "bool", "required": False, "default": False,
                        "desc": "仅当有块 contd 指向被删块时需要：true=把那些 contd 置 -1"
                                "（与删块同一次原子写/同一快照/同一条审计）；"
                                "默认 false=直接拒绝，不自动重连下一块"},
    },
    returns={
        "dry_run": "bool",
        "removed": "list[{id, page, type, content}]",
        "dangling_contd": "list[{id, page, contd, content}]：contd 指向被删块的块"
                          "（删完就悬空），dry_run 用它判断要不要授权",
        "cleared_contd": "list[{id, field, before, after}]：本次实际置 -1 的 contd"
                         "（dry_run 恒为空；要预览看 dangling_contd）",
        "clear_contd": "bool（回显本次授权）",
        "archive_path": "str|null 归档 jsonl 路径",
        "backup": "str|null 快照名",
        "written": "bool",
    },
    tags=("popo", "write"),
)
def popo_remove(ctx, params):
    legacy_synthetic = _get_bool(params, "allow_legacy_synthetic_ids", False)
    ids = _parse_ids(params.get("ids"), "ids", allow_legacy_synthetic=legacy_synthetic)
    reason = _require_str(params, "reason")
    evidence = _require_str(params, "evidence")
    dry_run = _get_bool(params, "dry_run", True)
    clear_contd = _get_bool(params, "clear_contd", False)

    by_id = _index_blocks(ctx.popo_blocks, allow_legacy_synthetic=legacy_synthetic)
    missing = sorted(block_id for block_id in ids if block_id not in by_id)
    if missing:
        raise BcaError("块不存在: {}（未做任何改动，也未归档）".format(
            ", ".join(str(i) for i in missing)))

    targets = [by_id[block_id] for block_id in ids]
    for block in targets:
        if not _is_int(block["id"]) and (block.get("source_id") is not None
                                        or block.get("source_label") is not None):
            raise BcaError("旧合成非整数ID只允许source_id和source_label均为空；拒绝移除（未做任何改动）")
    _checked_numbered_note_removal(
        ctx.popo_blocks, targets, ctx.structure, _note_section_scopes(ctx))
    removed = [{"id": block["id"], "page": block.get("page"),
                "type": block.get("type", ""),
                "content": _truncate(block.get("content", ""))}
               for block in targets]
    removed_ids = {block["id"] for block in targets}
    dangling = _dangling_contd(ctx.popo_blocks, removed_ids)

    if dry_run:
        return {"dry_run": True, "removed": removed,
                "dangling_contd": dangling, "cleared_contd": [],
                "clear_contd": clear_contd,
                "archive_path": None, "backup": None, "written": False}

    # 悬空续写守卫：没显式授权就一条都不删（在归档/快照/写盘之前拒绝）
    if dangling and not clear_contd:
        raise BcaError(
            "移除后会有 {} 处 contd 指向被删块（悬空续写）：{}；"
            "确认要断开这些续写请显式传 clear_contd=true（只会把这些 contd 置 -1，"
            "不会自动改指向下一块）；未做任何改动，也未归档".format(
                len(dangling),
                "、".join("id={}->contd={}".format(item["id"], item["contd"])
                          for item in dangling)))

    # 先归档（内容可在 archive 找回），再快照，再移除；清引用与删块合成一次写。
    # 任何中间失败都不会留下"块已删、引用还在"的态：只有一次 write_json_atomic。
    archive_path = ctx.save_removed_blocks(targets, reason, evidence)
    snapshot = create_snapshot(ctx, label="popo_remove", files=[_POPO_NAME])
    cleared = []
    remaining = []
    for block in ctx.popo_blocks:
        if block.get("id") in removed_ids:
            continue
        contd = block.get("contd", -1)
        if clear_contd and _is_int(contd) and contd in removed_ids:
            cleared.append({"id": block["id"], "field": "contd",
                            "before": contd, "after": -1})
            block = dict(block, contd=-1)
        remaining.append(block)
    write_json_atomic(ctx.popo_blocks_path, remaining)
    ctx.invalidate()
    summary = "移除 popo 块 {} 个（{}）".format(len(targets), reason)
    if cleared:
        summary += "＋清除 {} 处指向被删块的 contd".format(len(cleared))
    ctx.record_action(
        "popo_remove",
        {"reason": reason, "evidence": evidence, "ids": ids,
         "clear_contd": clear_contd, "cleared_contd": cleared},
        summary,
        extra={"snapshot": snapshot["snapshot"], "snapshot_dir": snapshot["dir"],
               "archive_path": archive_path})
    return {"dry_run": False, "removed": removed, "archive_path": archive_path,
            "dangling_contd": dangling, "cleared_contd": cleared,
            "clear_contd": clear_contd,
            "backup": snapshot["snapshot"], "written": True,
            "backup_dir": snapshot["dir"], "reason": reason}


# ── popo_insert ────────────────────────────────────────────────

_INSERT_DEFAULT_BBOX = [0, 0, 1, 1]

# popo_insert 的 set 白名单：popo_update 允许字段 + page（新块可直接指定页码）
_INSERT_FIELDS = _ALLOWED_FIELDS + ("page",)
_NESTED_FOOTNOTE_PARENT = {"image_footnote": "image", "table_footnote": "table"}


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


#: popo_insert 的 mode：stage1=从 Stage1 原样插回（默认）；image=插入图片块
_INSERT_MODES = ("stage1", "image")


def _insert_mode(params):
    mode = params.get("mode", "stage1")
    if not isinstance(mode, str) or not mode.strip():
        raise BcaError("mode 必须是字符串（stage1/image），收到 {!r}".format(mode))
    mode = mode.strip()
    if mode not in _INSERT_MODES:
        raise BcaError("mode 只允许 {}，收到 {!r}".format(
            "/".join(_INSERT_MODES), mode))
    return mode


def _insert_build_blocks(blocks, normalized, book):
    """把 normalized 条目构造成新块表副本，返回 (work, inserted)。

    新块 id 严格按 normalized 顺序从 `max(已有 id)+1` 起分配 —— **与 items 条数
    无关**：将来若出现"通过校验却最终没插入"的路径，被跳过的条目根本不会出现在
    work 里，指向它的 contd 也就不会被当成合法目标。纯内存操作，不写盘。
    """
    blank_ids = [block["id"] for block in blocks
                 if isinstance(block, dict) and _is_int(block.get("id"))]
    next_id = (max(blank_ids) if blank_ids else 0) + 1
    work = copy.deepcopy(blocks)
    inserted = []
    created_blocks = []
    inserted_after = {}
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
        source_id = "{}:{}{}".format(
            book, stage1_idx, override.get("source_id_suffix", ""))
        bbox = copy.deepcopy(override.get("bbox",
                                          _normalize_stage1_bbox(source.get("bbox"))))
        new_block = {
            "type": block_type,
            "content": content,
            "bbox": bbox,
            "source_label": source_label,
            "source_id": source_id,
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
            anchor_id = position[key]
            target_id = anchor_id
            if key == "after_id":
                target_id = inserted_after.get(anchor_id, anchor_id)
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
            if key == "after_id":
                inserted_after[anchor_id] = next_id
        created_blocks.append(new_block)
        inserted.append({
            "new_id": next_id,
            "stage1_idx": stage1_idx,
            "page": page,
            "type": block_type,
            "level": level,
            "content": _truncate(content),
            "source_id": source_id,
        })
        next_id += 1
    from popo.convert import _link_nested_footnotes
    created_ids = {block["id"] for block in created_blocks}
    existing_visuals = [block for block in work
                        if block.get("id") not in created_ids
                        and block.get("type") in ("image", "table")]
    _link_nested_footnotes(created_blocks + existing_visuals)
    for new_block, result in zip(created_blocks, inserted):
        result["image"] = new_block.get("image", -1)
    return work, inserted


@tool(
    name="popo_insert",
    summary="插入 popo 块：mode=stage1 把 Stage1 里完好、被 Stage2 丢掉的块原样插回 / "
            "mode=image 插入 image 块（asset+bbox，可选 caption 生成 image_caption 块）；"
            "dry_run 默认 true、真写前快照、审计，全量校验 all-or-nothing，失败方向=不动作",
    params={
        "mode": {"type": "str", "required": False, "default": "stage1",
                 "enum": ["stage1", "image"],
                 "desc": "stage1=从 Stage1 原样插回（默认）；image=插入图片块"},
        "items": {"type": "list", "required": True,
                  "desc": "stage1：[{stage1_idx, position{before_id|after_id|append:true}, "
                          "set?}]；同一非嵌套source_id已存在时拒绝，需移动先审旧块；"
                          "image：[{page, asset, bbox, caption?, "
                          "before_id?/after_id?/position?}]（image 单次 1..20 条；无块页仅允许唯一明确保留、非noise／非正文且原块页序单调的front/back页）"},
        "reason": {"type": "str", "required": False,
                   "desc": "为什么插入（写审计日志）；stage1 必填，image 可选"},
        "evidence": {"type": "str", "required": True,
                     "desc": "证据定位（stage1：该块在 Stage1 的哪份材料、为什么判定被丢；"
                             "image：页图/PDF 哪一处证明该图应存在；写审计）"},
        "dry_run": {"type": "bool", "required": False,
                    "desc": "true 只预览不写盘（默认 true）"},
    },
    returns={
        "dry_run": "bool",
        "written": "bool",
        "inserted": "stage1：list[{new_id, stage1_idx, page, type, level, content, source_id, image}]；"
                    "image：list[{new_id, caption_id, page, asset, bbox, width, height, "
                    "anchor:{kind, anchor_id}}]",
        "skipped": "image：list[{item_index, page, asset, reason}]"
                   "（reason=duplicate_asset_on_page：同页同 asset 同 bbox 已存在）",
        "backup": "str|null 快照名（真写时）",
        "backup_dir": "str|null 快照目录（image 真写时）",
        "note": "str|null（image 全部被去重跳过时的说明）",
        "mode": "str：stage1|image（回显本次模式）",
    },
    tags=("popo", "image", "write"),
)
def popo_insert(ctx, params):
    mode = _insert_mode(params)
    if mode == "image":
        # 懒加载：image_asset_tools 在模块级 import 本模块的 _index_blocks，
        # 这里反向懒加载避免循环 import（调用时包已初始化完毕，安全）。
        from .image_asset_tools import insert_image_impl
        payload = insert_image_impl(ctx, params)
        payload["mode"] = mode
        return payload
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
    seen_nested = set()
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
        clean_set = dict(override)
        nested_type = override.get("type")
        if nested_type in _NESTED_FOOTNOTE_PARENT:
            parent_type = _NESTED_FOOTNOTE_PARENT[nested_type]
            if source.get("type") != parent_type:
                errors.append(
                    "items[{}] 的 source.type 必须是 {}，才能恢复 {}（idx {}）".format(
                        i, parent_type, nested_type, stage1_idx))
                continue
            if override.get("source_label", parent_type) != parent_type:
                errors.append(
                    "items[{}].set.source_label 必须保留父块类型 {}".format(
                        i, parent_type))
                continue
            content = override.get("content")
            if not isinstance(content, str) or not content.strip():
                errors.append("items[{}].set.content 必须是非空字符串".format(i))
                continue
            field = source.get(nested_type)
            values = field if isinstance(field, list) else []
            matches = [index for index, value in enumerate(values)
                       if isinstance(value, str) and value.strip() and value == content]
            if not matches:
                if any(isinstance(value, str) and value.strip() for value in values):
                    errors.append(
                        "items[{}].set.content 必须在原始 {} 中唯一匹配".format(
                            i, nested_type))
                else:
                    errors.append("items[{}] 的原始 {} 没有非空字段值".format(
                        i, nested_type))
                continue
            if len(matches) != 1:
                errors.append(
                    "items[{}].set.content 在原始 {} 中有歧义，拒绝猜测字段索引".format(
                        i, nested_type))
                continue
            field_index = matches[0]
            parent_source_id = "{}:{}".format(ctx.book, stage1_idx)
            parents = [block for block in by_id.values()
                       if block.get("source_id") == parent_source_id
                       and block.get("type") == parent_type]
            if not parents:
                errors.append(
                    "items[{}] 的原始父块不存在或类型不匹配: {}".format(
                        i, parent_source_id))
                continue
            if len(parents) != 1:
                errors.append("items[{}] 的原始父块不唯一: {}".format(
                    i, parent_source_id))
                continue
            parent_id = parents[0]["id"]
            explicit_parent = override.get("image", parent_id)
            if not _is_int(explicit_parent) or explicit_parent != parent_id:
                errors.append(
                    "items[{}].set.image 必须指向原始父块 id {}，收到 {!r}".format(
                        i, parent_id, override.get("image")))
                continue
            nested_key = (stage1_idx, field_index)
            if nested_key in seen_nested:
                errors.append("items[{}] 的原始嵌套字段重复: {}.fn{}".format(
                    i, stage1_idx, field_index))
                continue
            seen_nested.add(nested_key)
            clean_set.update(source_label=parent_type, image=parent_id,
                             source_id_suffix=".fn{}".format(field_index))
        else:
            text = source.get("text")
            if not isinstance(text, str) or not text.strip():
                errors.append("items[{}] 的 Stage1 块文本为空（idx {}），拒绝插回".format(
                    i, stage1_idx))
                continue
            if stage1_idx in seen_stage1:
                errors.append("items[{}].stage1_idx 重复: {}".format(i, stage1_idx))
                continue
            seen_stage1.add(stage1_idx)
            source_id = "{}:{}".format(ctx.book, stage1_idx)
            if any(isinstance(block, dict) and block.get("source_id") == source_id
                   for block in blocks):
                errors.append(
                    "items[{}] 的 source_id已存在: {}；先核既有块，需要移动时先审后归档，不重复插回".format(
                        i, source_id))
                continue
        normalized.append({
            "item_index": i,
            "stage1_idx": stage1_idx,
            "source": source,
            "position": position,
            "set": clean_set,
        })
    if errors:
        raise BcaError("popo_insert 校验失败（未做任何改动）: " + "；".join(errors))

    work, inserted = _insert_build_blocks(blocks, normalized, ctx.book)

    # contd 目标校验放在块表构造**之后**：合法目标集 = work 里真实存在的 id
    # （既有块 + 本批确实插入的新块）。不从 items 条数推算 id 空间 —— 将来若出现
    # "通过校验却最终没插入"的条目，它的 id 不在 work 里，指向它的 contd 就会被
    # 拒绝，不会写入永远不存在的引用。（_checked_contd 成功时原样返回，故 work
    # 里已是校验过的值。）
    work_ids = {block.get("id") for block in work
                if isinstance(block, dict) and _is_int(block.get("id"))}
    contd_errors = []
    for spec, inserted_item in zip(normalized, inserted):
        if "contd" not in spec["set"]:
            continue
        try:
            spec["set"]["contd"] = _checked_contd(
                spec["set"]["contd"], work_ids)
            _checked_contd_reading_order(
                work, inserted_item["new_id"], spec["set"]["contd"])
        except BcaError as exc:
            contd_errors.append(
                "items[{}].set.contd 非法: {}".format(spec["item_index"], exc))
    if contd_errors:
        raise BcaError("popo_insert 校验失败（未做任何改动）: "
                       + "；".join(contd_errors))

    if dry_run:
        return {"dry_run": True, "inserted": inserted, "backup": None,
                "written": False, "mode": "stage1"}

    snapshot = create_snapshot(ctx, label="popo_insert", files=[_POPO_NAME])
    write_json_atomic(ctx.popo_blocks_path, work)
    ctx.invalidate()
    ctx.record_action(
        "popo_insert",
        {"mode": "stage1", "reason": reason, "evidence": evidence,
         "stage1_idxs": [spec["stage1_idx"] for spec in normalized]},
        "插回 popo 块 {} 个（{}）".format(len(inserted), reason),
        extra={"snapshot": snapshot["snapshot"], "snapshot_dir": snapshot["dir"]})
    return {"dry_run": False, "inserted": inserted,
            "backup": snapshot["snapshot"], "written": True,
            "backup_dir": snapshot["dir"], "mode": "stage1"}


# ── popo_insert_text ──────────────────────────────────────────
#
# 与 popo_insert 的分工（去重说明）：
# - popo_insert 只把 Stage1 里"完好但被 Stage2 丢掉"的块原样插回（content 来自
#   Stage1，带 stage1_idx，可回查原始 OCR）；
# - popo_insert_text 插入的是 Stage1 里根本不存在的"合成块"（典型：页图上有、
#   OCR 丢掉的「一」「三」区切标题），content 由 BCA 依据页图/正文证据给出。
#   输入源与失败方向不同，保持独立，不合并。
#
# 失败方向 = 不动作：
# - 参数非法 / 页码越界或该页无块 / 锚点不存在或不同页 / 块表数据异常
#   -> BcaError，一条都不插（all-or-nothing）；
# - 同页已有同 type 且归一后同内容的块 -> 该条进 skipped（duplicate_on_page），
#   不报错也不重复插（去重护栏）；
# - dry_run 默认 true；真写前自动快照；写后 ctx.invalidate()。
#
# 不自动重渲染：EPUB/md/tex 是否刷新由调用方决定（render_outputs），本工具只改
# popo_blocks.json。

#: 单次最多插入条数（超过 -> BcaError，防一次误插过多）
_INSERT_TEXT_MAX_ITEMS = 50
#: 合成块 source_label：与 Stage1 原样插回（source_label 来自 Stage1）区分
_INSERT_TEXT_SOURCE_LABEL = "bca_insert_text"
#: 合成块 bbox：null = 没有页内几何证据。
# 渲染/巡检层对 bbox 非数组一律"保持块序、不判页顶"
# （stage3_epub._epigraph_ordered_lines、bca/scan_tools._bbox_y0 都有 isinstance 守卫），
# 所以 null 安全；不用 [0,0,1,1] 这类假几何骗过页顶判定。
_INSERT_TEXT_BBOX = None
_INSERT_TEXT_FIELDS = ("page", "content", "type", "level",
                       "before_id", "after_id", "position")
_INSERT_TEXT_TYPES = ("title", "text")
_INSERT_TEXT_POSITIONS = ("start", "end")


def _insert_text_index_blocks(blocks):
    """校验块表可用于插入：每块是对象、id 整数唯一、page 整数；返回 (by_id, max_page)。

    "全书页范围"口径 = popo 块表里出现过的最大页码（合成块必须落在有块可参照的页；
    没有块的页无法定位插入，也会被拒绝）。
    """
    by_id = _index_blocks(blocks)  # 重复 id / 非整数 id -> BcaError
    anomalous = []
    pages = []
    for index, block in enumerate(blocks):
        if not isinstance(block, dict) or not _is_int(block.get("id")):
            anomalous.append("blocks[{}] 缺整数 id".format(index))
            continue
        if not _is_int(block.get("page")):
            anomalous.append("blocks[id={}] 的 page 不是整数".format(block["id"]))
            continue
        pages.append(block["page"])
    if anomalous:
        raise BcaError("popo_blocks 数据异常，拒绝插入（未做任何改动）: "
                       + "；".join(anomalous))
    if not pages:
        raise BcaError("popo_blocks 为空，无法确定全书页范围（未做任何改动）")
    return by_id, max(pages)


def _insert_text_content_key(block_type, content):
    """去重口径：同 type + 归一（压白/ASCII 折叠）后同内容。"""
    return block_type, squash_fold(content)


def _insert_text_validate_items(blocks, by_id, max_page, items):
    """全量校验 items（all-or-nothing）；返回 (normalized, errors)。"""
    errors = []
    normalized = []
    id_to_index = {}
    page_indices = {}
    for index, block in enumerate(blocks):
        id_to_index[block["id"]] = index
        page_indices.setdefault(block["page"], []).append(index)

    for item_index, item in enumerate(items):
        prefix = "items[{}]".format(item_index)
        if not isinstance(item, dict):
            errors.append("{} 必须是对象".format(prefix))
            continue
        unknown = [key for key in item if key not in _INSERT_TEXT_FIELDS]
        if unknown:
            errors.append("{} 含未知字段 {}；只允许 {}".format(
                prefix, ", ".join(unknown), "/".join(_INSERT_TEXT_FIELDS)))
            continue
        page = item.get("page")
        if not _is_int(page):
            errors.append("{}.page 必须是整数".format(prefix))
            continue
        if page < 1 or page > max_page:
            errors.append("{}.page 超出全书页范围: {}（合法范围 1..{}）".format(
                prefix, page, max_page))
            continue
        content = item.get("content")
        if not isinstance(content, str) or not content.strip():
            errors.append("{}.content 必须是非空字符串".format(prefix))
            continue
        block_type = item.get("type", "title")
        if block_type not in _INSERT_TEXT_TYPES:
            errors.append("{}.type 只允许 title/text，收到 {!r}".format(
                prefix, block_type))
            continue
        if "level" in item:
            level = item["level"]
            if not _is_int(level):
                errors.append("{}.level 必须是整数".format(prefix))
                continue
            if block_type == "title" and not 1 <= level <= 6:
                errors.append("{}.level 对 title 必须在 1..6，收到 {}".format(
                    prefix, level))
                continue
            if block_type == "text" and level != -1:
                errors.append("{}.level 对 text 只能是 -1（正文块），收到 {}".format(
                    prefix, level))
                continue
        else:
            level = 1 if block_type == "title" else -1

        has_before = "before_id" in item
        has_after = "after_id" in item
        if has_before and has_after:
            errors.append("{} 同时给了 before_id 和 after_id，语义冲突".format(prefix))
            continue
        if (has_before or has_after) and "position" in item:
            errors.append("{} 给了 before_id/after_id 时不能再给 position".format(prefix))
            continue
        if has_before or has_after:
            key = "before_id" if has_before else "after_id"
            target_id = item[key]
            if not _is_int(target_id):
                errors.append("{}.{} 必须是整数块 id".format(prefix, key))
                continue
            if target_id not in by_id:
                errors.append("{}.{} 指向的块不存在: {}".format(prefix, key, target_id))
                continue
            target_page = by_id[target_id].get("page")
            if target_page != page:
                errors.append("{}.{} 的块在第 {} 页，与 item.page={} 不同页".format(
                    prefix, key, target_page, page))
                continue
            kind = key
            anchor = {"direction": "before" if has_before else "after",
                      "index": id_to_index[target_id], "kind": kind,
                      "anchor_id": target_id}
        else:
            position = item.get("position", "end")
            if position not in _INSERT_TEXT_POSITIONS:
                errors.append("{}.position 只允许 start/end，收到 {!r}".format(
                    prefix, position))
                continue
            indices = page_indices.get(page) or []
            if not indices:
                errors.append("{}.page={} 这一页没有任何块，无法按 position={} 定位插入"
                              .format(prefix, page, position))
                continue
            if position == "start":
                anchor = {"direction": "before", "index": indices[0],
                          "kind": "start", "anchor_id": None}
            else:
                anchor = {"direction": "after", "index": indices[-1],
                          "kind": "end", "anchor_id": None}
        normalized.append({
            "item_index": item_index,
            "page": page,
            "content": content,
            "type": block_type,
            "level": level,
            "anchor": anchor,
        })
    return normalized, errors


def _insert_text_skip_duplicates(blocks, normalized):
    """去重护栏：同页已有同 type 且归一后同内容的块 -> skipped（不报错、不重复插）。

    同一次 items 里重复的条目同样只保留第一条。
    """
    existing = set()
    for block in blocks:
        block_type = block.get("type")
        if block_type not in _INSERT_TEXT_TYPES or not _is_int(block.get("page")):
            continue
        existing.add((block["page"],
                      _insert_text_content_key(block_type, block.get("content"))))
    accepted = []
    skipped = []
    for spec in normalized:
        key = (spec["page"],
               _insert_text_content_key(spec["type"], spec["content"]))
        if key in existing:
            skipped.append({
                "item_index": spec["item_index"],
                "page": spec["page"],
                "type": spec["type"],
                "content": _truncate(spec["content"]),
                "reason": "duplicate_on_page",
            })
            continue
        existing.add(key)
        accepted.append(spec)
    return accepted, skipped


def _insert_text_apply(blocks, accepted, next_id, book):
    """把 accepted 插入块表副本；新块 id 从 next_id 起递增（绝不复用）。"""
    before_slots = {}
    after_slots = {}
    inserted = []
    for spec in accepted:
        anchor = spec["anchor"]
        new_block = {
            "type": spec["type"],
            "content": spec["content"],
            "bbox": _INSERT_TEXT_BBOX,
            "source_label": _INSERT_TEXT_SOURCE_LABEL,
            "source_id": "{}:{}:p{}:i{}".format(
                book, _INSERT_TEXT_SOURCE_LABEL, spec["page"], spec["item_index"]),
            "page": spec["page"],
            "id": next_id,
            "contd": -1,
            "level": spec["level"],
            "image": -1,
            "_bca_insert_anchor": {
                "direction": anchor["direction"],
                "anchor_id": anchor["anchor_id"],
            },
        }
        if spec["type"] == "title":
            new_block["title_level"] = spec["level"]
        slots = before_slots if anchor["direction"] == "before" else after_slots
        slots.setdefault(anchor["index"], []).append(new_block)
        inserted.append({
            "new_id": next_id,
            "page": spec["page"],
            "type": spec["type"],
            "level": spec["level"],
            "content": _truncate(spec["content"]),
            "anchor": {"kind": anchor["kind"], "anchor_id": anchor["anchor_id"]},
        })
        next_id += 1

    work = []
    for index, block in enumerate(blocks):
        work.extend(before_slots.get(index, ()))
        work.append(block)
        work.extend(after_slots.get(index, ()))
    return work, inserted


@tool(
    name="popo_insert_text",
    summary="插入 Stage1 里不存在的合成块（如 OCR 丢掉的「一」「三」区切标题），"
            "带同页去重护栏与锚点/页码校验（只改 popo_blocks；不自动重渲染，"
            "需调用方 render_outputs 刷新交付格式）",
    params={
        "items": {"type": "list[{page, content, type?, level?, before_id?, after_id?, position?}]",
                  "required": True,
                  "desc": "要插入的合成块（1..50 条）：page=1-based 页码（必填）；"
                          "content=块文本（必填非空）；type=title|text（默认 title）；"
                          "level=title 层级 1..6（默认 1；text 只能 -1）；"
                          "before_id/after_id=同页锚点块 id（二选一，与 position 互斥）；"
                          "position=start|end（默认 end；无锚点时按该页首/尾插入）"},
        "evidence": {"type": "str", "required": True,
                     "desc": "证据定位（页图/正文哪一处证明该块应存在，写审计）"},
        "reason": {"type": "str", "required": False, "desc": "为什么插入（写审计日志）"},
        "dry_run": {"type": "bool", "required": False,
                    "desc": "true 只预览不写盘（默认 true）"},
    },
    returns={
        "dry_run": "bool",
        "written": "bool 是否真写盘（全部被去重跳过时不写）",
        "inserted": "list[{new_id, page, type, level, content, anchor:{kind, anchor_id}}]",
        "skipped": "list[{item_index, page, type, content, reason}]"
                   "（reason=duplicate_on_page：同页同 type 归一后同内容，已存在）",
        "backup": "str|null 快照名（真写时）",
        "backup_dir": "str 快照目录（真写时）",
        "note": "str（全部被去重跳过时的说明）",
    },
    tags=("popo", "text", "write"),
)
def popo_insert_text(ctx, params):
    items = params.get("items")
    if not isinstance(items, list) or not items:
        raise BcaError("items 必须是非空数组")
    if len(items) > _INSERT_TEXT_MAX_ITEMS:
        raise BcaError(
            "items 单次最多 {} 条，收到 {} 条（拒绝执行，未做任何改动）".format(
                _INSERT_TEXT_MAX_ITEMS, len(items)))
    evidence = _require_str(params, "evidence")
    reason = params.get("reason")
    if reason is not None:
        if not isinstance(reason, str):
            raise BcaError("reason 必须是字符串")
        reason = reason.strip()
    dry_run = _get_bool(params, "dry_run", True)

    blocks = ctx.popo_blocks
    by_id, max_page = _insert_text_index_blocks(blocks)
    normalized, errors = _insert_text_validate_items(
        blocks, by_id, max_page, items)
    if errors:
        raise BcaError("popo_insert_text 校验失败（未做任何改动）: "
                       + "；".join(errors))

    accepted, skipped = _insert_text_skip_duplicates(blocks, normalized)
    existing_ids = [block["id"] for block in blocks]
    next_id = (max(existing_ids) if existing_ids else 0) + 1
    work, inserted = _insert_text_apply(blocks, accepted, next_id, ctx.book)

    payload = {
        "dry_run": dry_run,
        "written": False,
        "inserted": inserted,
        "skipped": skipped,
        "backup": None,
    }
    if dry_run:
        return payload
    if not inserted:
        payload["note"] = "全部条目都被去重护栏跳过（duplicate_on_page），未写盘、未拍快照"
        return payload

    snapshot = create_snapshot(
        ctx, label="popo_insert_text", files=[_POPO_NAME])
    write_json_atomic(ctx.popo_blocks_path, work)
    ctx.invalidate()
    ctx.record_action(
        "popo_insert_text",
        {"reason": reason, "evidence": evidence,
         "new_ids": [item["new_id"] for item in inserted],
         "skipped": skipped},
        "插入合成块 {} 个（{}）".format(
            len(inserted), reason or "未给 reason"),
        extra={"snapshot": snapshot["snapshot"], "snapshot_dir": snapshot["dir"]})
    payload.update({
        "written": True,
        "backup": snapshot["snapshot"],
        "backup_dir": snapshot["dir"],
    })
    return payload
