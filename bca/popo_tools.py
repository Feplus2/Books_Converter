"""BCA Stage2 块层工具：列块 / 同页对照 Stage1 原始块。

popo_blocks.json 是规则管线改过的块表（被检对象）；Stage1 是没被规则动过的
原始层。popo_diff_stage1 把两者按同页对照，指出"哪一块被改了类型/丢了/
凭空多出来"，是 P1（篇标题掉级 + 幻影篇题）取证的关键工具。

只读；输出小、带 id/idx 定位。
"""

from __future__ import annotations

from .context import BcaError
from .pdf_tools import (
    fold_ascii,
    needle_of,
    optional_bool,
    optional_int,
    optional_int_list,
    optional_str,
    optional_str_list,
    required_int_list,
    squash_fold,
    squash_text,
)
from .registry import tool
from heading_attachments import block_sha256

_DIFF_NOTE = (
    "匹配口径=子串近似，不是严格 diff：stage1 块文本压白（去掉全部空白）后取前 30 字"
    "（不足 30 字用整串）作为 needle，在该页每个 popo 块内容压白文本里做子串匹配，"
    "命中第一个即视为同一块。stage1_only=没有任何 popo 块命中的 stage1 块"
    "（页码/图片块常被 Stage2 正常丢弃，不代表丢失内容）；popo_only=没有被任何 stage1 块"
    "命中的 popo 块（可能是幻影块或合并产物）；type_changes=命中了但类型被改写"
    "（如 header→title 幻影篇题、text→title 晋升）。"
)


def _content_of(block):
    content = block.get("content")
    return content if isinstance(content, str) else ""


def _id_of(block):
    return block.get("id")


# ---------------------------------------------------------------------------
# 工具 5：popo_list
# ---------------------------------------------------------------------------

@tool(
    name="popo_list",
    summary="列 Stage2 块表 popo_blocks 的块（按页/id/类型/文本过滤；至少给一个过滤条件）",
    params={
        "pages": {"type": "list[int]", "required": False,
                  "desc": "可选：1-based 页码列表"},
        "ids": {"type": "list[int]", "required": False,
                "desc": "可选：块 id 列表（popo_blocks.json 的 id 字段）"},
        "query": {"type": "str", "required": False,
                  "desc": "可选：在块 content 里做压白子串搜索（ASCII 大小写不敏感）"},
        "types": {"type": "list[str]", "required": False,
                  "desc": "可选：块类型列表，例如 ['title', 'text', 'header']"},
        "limit": {"type": "int", "required": False, "default": 100,
                  "desc": "最多返回块数（truncated=true 表示还有更多）"},
        "max_chars": {"type": "int", "required": False, "default": 160,
                      "desc": "单块 content 最多返回字符数，超出截断"},
    },
    returns={
        "matched": "int：过滤后命中的块总数（截断前）",
        "blocks": "list[{id, page, type, level, title_level, source_label, source_id, bbox, "
                  "block_sha256, content, truncated}]；block_sha256是完整源块JSON哈希，"
                  "可用于heading_attachments，不受content截断影响",
        "truncated": "bool：matched 超过 limit",
    },
    tags=("popo", "read"),
)
def popo_list(ctx, params):
    pages = optional_int_list(params, "pages")
    ids = optional_int_list(params, "ids")
    query = optional_str(params, "query")
    types = optional_str_list(params, "types")
    limit = optional_int(params, "limit", 100, minimum=1)
    max_chars = optional_int(params, "max_chars", 160, minimum=1)

    if not pages and not ids and not types and query is None:
        raise BcaError(
            "popo_list 至少需要一个过滤条件：pages / ids / query / types"
            "（防止一次吐出整张块表）")
    needle = needle_of(query) if query is not None else None
    page_set = set(pages) if pages else None
    id_set = set(ids) if ids else None
    type_set = set(types) if types else None

    matched = []
    for block in ctx.popo_blocks:
        if not isinstance(block, dict):
            continue
        if page_set is not None and block.get("page") not in page_set:
            continue
        if id_set is not None and _id_of(block) not in id_set:
            continue
        block_type = block.get("type") if isinstance(block.get("type"), str) else ""
        if type_set is not None and block_type not in type_set:
            continue
        content = _content_of(block)
        if needle is not None and needle not in squash_fold(content):
            continue
        matched.append(block)

    total = len(matched)
    blocks = []
    for block in matched[:limit]:
        content = _content_of(block)
        blocks.append({
            "id": _id_of(block),
            "page": block.get("page"),
            "type": block.get("type"),
            "level": block.get("level"),
            "title_level": block.get("title_level"),
            "source_label": block.get("source_label"),
            "source_id": block.get("source_id"),
            "bbox": block.get("bbox"),
            "block_sha256": block_sha256(block),
            "content": content[:max_chars],
            "truncated": len(content) > max_chars,
        })
    return {"matched": total, "blocks": blocks, "truncated": total > limit}


# ---------------------------------------------------------------------------
# 工具 6：popo_diff_stage1
# ---------------------------------------------------------------------------

@tool(
    name="popo_diff_stage1",
    summary="同页对照 Stage1 原始块 vs Stage2 块表：找出仅 Stage1 有/仅 Stage2 有/类型被改写",
    params={
        "pages": {"type": "list[int]", "required": True,
                  "desc": "1-based 页码列表，例如 [251, 254]；逐页出一份对照"},
        "include_level": {"type": "bool", "required": False, "default": False,
                          "desc": "可选：true 时每页额外返回 level_changes（同类型但层级被改/掉级）；"
                                  "默认 false，旧返回完全不变"},
    },
    returns={
        "pages": "list[{page, stage1_count, popo_count, stage1_only, popo_only, type_changes}]；"
                 "stage1_only=[{idx,type,text}]，popo_only=[{id,type,level,content}]，"
                 "type_changes=[{text, stage1_type, popo_type, popo_id, level}]；"
                 "include_level=true 时每页另有 level_changes="
                 "[{text, popo_id, stage1_type, stage1_level, popo_level, popo_title_level}]",
        "note": "str：匹配口径说明（子串近似，不是严格 diff）",
    },
    tags=("popo", "stage1", "read"),
)
def popo_diff_stage1(ctx, params):
    pages = required_int_list(params, "pages")
    include_level = optional_bool(params, "include_level", False)
    info = ctx.discover_stage1()
    content_list = info.get("content_list") or []
    popo_blocks = ctx.popo_blocks

    page_results = []
    for page in pages:
        # Stage1 原始块：page_idx 是 0-based
        stage_blocks = []
        for idx, item in enumerate(content_list):
            if not isinstance(item, dict):
                continue
            page_idx = item.get("page_idx")
            if isinstance(page_idx, bool) or not isinstance(page_idx, int):
                continue
            if page_idx + 1 != page:
                continue
            stage_blocks.append((idx, item))
        # Stage2 块：page 是 1-based
        popo_page = []
        for pos, block in enumerate(popo_blocks):
            if isinstance(block, dict) and block.get("page") == page:
                popo_page.append((pos, block))

        matched_positions = set()
        stage1_only = []
        type_changes = []
        level_changes = []
        for idx, item in stage_blocks:
            text = item.get("text") if isinstance(item.get("text"), str) else ""
            block_type = item.get("type") if isinstance(item.get("type"), str) else ""
            needle = fold_ascii(squash_text(text))[:30]
            hit_pos = None
            hit_block = None
            if needle:
                for pos, block in popo_page:
                    if needle in fold_ascii(squash_text(_content_of(block))):
                        hit_pos, hit_block = pos, block
                        break
            if hit_block is None:
                stage1_only.append({"idx": idx, "type": block_type, "text": text})
                continue
            matched_positions.add(hit_pos)
            popo_type = (hit_block.get("type")
                         if isinstance(hit_block.get("type"), str) else "")
            if block_type != popo_type:
                type_changes.append({
                    "text": text,
                    "stage1_type": block_type,
                    "popo_type": popo_type,
                    "popo_id": _id_of(hit_block),
                    "level": hit_block.get("level"),
                })
            if include_level:
                stage1_level = item.get("text_level")
                if isinstance(stage1_level, bool) or not isinstance(stage1_level, int):
                    stage1_level = None
                popo_level = hit_block.get("level")
                popo_title_level = hit_block.get("title_level")
                # 类型没变但层级对不上；或 popo_level<0（Stage1 无 text_level 的
                # "掉级"只有这一条能看见，修复后层级补上就不再报）
                differs = (stage1_level is not None
                           and stage1_level != popo_level
                           and stage1_level != popo_title_level)
                dropped = (isinstance(popo_level, int)
                           and not isinstance(popo_level, bool)
                           and popo_level < 0)
                if differs or dropped:
                    level_changes.append({
                        "text": text,
                        "popo_id": _id_of(hit_block),
                        "stage1_type": block_type,
                        "stage1_level": stage1_level,
                        "popo_level": popo_level,
                        "popo_title_level": popo_title_level,
                    })

        popo_only = []
        for pos, block in popo_page:
            if pos in matched_positions:
                continue
            popo_only.append({
                "id": _id_of(block),
                "type": block.get("type"),
                "level": block.get("level"),
                "content": _content_of(block),
            })

        page_result = {
            "page": page,
            "stage1_count": len(stage_blocks),
            "popo_count": len(popo_page),
            "stage1_only": stage1_only,
            "popo_only": popo_only,
            "type_changes": type_changes,
        }
        if include_level:
            page_result["level_changes"] = level_changes
        page_results.append(page_result)
    note = _DIFF_NOTE
    if include_level:
        note += (" include_level=true 时每页另给 level_changes：命中对里 stage1 的 text_level "
                 "与 popo 的 level/title_level 都对不上、或 popo level<0（未定层级，"
                 "含 Stage1 无 text_level 的掉级形态）的块。")
    return {"pages": page_results, "note": note}
