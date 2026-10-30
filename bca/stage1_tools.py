"""BCA Stage1 原始 OCR 层工具：列原始块 / 在原始块与 markdown 里搜索。

Stage1 = 引擎原始产物（未被 Stage2 规则改动），是"某页被规则弄坏"时
回溯证据的第一现场。只读；输出小、带 page/idx 定位。

engine 取 Stage1 产物目录名（如 paddleocr）。注意 BcaContext.discover_stage1()
在 structure.engine 已配置时返回的 "engine" 其实是 Stage2 引擎名（如 hybrid），
不能代表 Stage1 来源，故本模块用产物目录名。
"""

from __future__ import annotations

from pathlib import Path

from .context import BcaError
from .pdf_tools import (
    find_offsets,
    fold_ascii,
    needle_of,
    optional_bool,
    optional_int,
    optional_int_list,
    optional_str_list,
    required_str,
    snippet_at,
    squash_text,
)
from .registry import tool


def _stage1_info(ctx):
    """取 Stage1 原始产物定位，并给出可读的来源引擎名（产物目录名）。"""
    info = ctx.discover_stage1()
    engine = Path(info.get("dir") or "").name or info.get("engine") or ""
    return info, engine


def _page_of(item):
    """content_list 的 page_idx 是 0-based；对外统一 1-based 页码。"""
    page_idx = item.get("page_idx")
    if isinstance(page_idx, bool) or not isinstance(page_idx, int):
        return None
    return page_idx + 1


def _text_of(item):
    text = item.get("text")
    return text if isinstance(text, str) else ""


# ---------------------------------------------------------------------------
# 工具 3：stage1（mode=list|search；合并旧 stage1_list + stage1_search）
# ---------------------------------------------------------------------------

def _stage1_list(ctx, params):
    pages = optional_int_list(params, "pages")
    types = optional_str_list(params, "types")
    limit = optional_int(params, "limit", 200, minimum=1)
    max_chars = optional_int(params, "max_chars", 200, minimum=1)
    info, engine = _stage1_info(ctx)
    page_set = set(pages) if pages else None
    type_set = set(types) if types else None

    matched = []
    for idx, item in enumerate(info.get("content_list") or []):
        if not isinstance(item, dict):
            continue
        page = _page_of(item)
        if page_set is not None and page not in page_set:
            continue
        block_type = item.get("type") if isinstance(item.get("type"), str) else ""
        if type_set is not None and block_type not in type_set:
            continue
        text = _text_of(item)
        matched.append({
            "page": page,
            "idx": idx,
            "type": block_type,
            "text_level": item.get("text_level"),
            "bbox": item.get("bbox"),
            "text": text,
        })

    total = len(matched)
    blocks = []
    for entry in matched[:limit]:
        text = entry["text"]
        block = {
            "page": entry["page"],
            "idx": entry["idx"],
            "type": entry["type"],
        }
        if entry["text_level"] is not None:
            block["text_level"] = entry["text_level"]
        block["bbox"] = entry["bbox"]
        block["text"] = text[:max_chars]
        block["truncated"] = len(text) > max_chars
        blocks.append(block)
    return {
        "engine": engine,
        "content_list_path": info.get("content_list_path") or "",
        "total_matched": total,
        "blocks": blocks,
        "truncated": total > limit,
    }


def _stage1_search(ctx, params):
    query = required_str(params, "query")
    needle = needle_of(query)
    limit = optional_int(params, "limit", 20, minimum=1)
    context_chars = optional_int(params, "context_chars", 60, minimum=0)
    include_markdown = optional_bool(params, "include_markdown", True)
    info, engine = _stage1_info(ctx)

    content_hits = []
    content_total = 0
    for idx, item in enumerate(info.get("content_list") or []):
        if not isinstance(item, dict):
            continue
        text = _text_of(item)
        flat = squash_text(text)
        folded = fold_ascii(flat)
        offsets = find_offsets(folded, needle)
        if not offsets:
            continue
        content_total += 1
        if len(content_hits) < limit:
            content_hits.append({
                "page": _page_of(item),
                "idx": idx,
                "type": item.get("type") if isinstance(item.get("type"), str) else "",
                "snippet": snippet_at(flat, offsets[0], len(needle), context_chars),
            })

    markdown_hits = []
    markdown_total = 0
    if include_markdown:
        markdown = info.get("markdown") or ""
        for line_no, line in enumerate(markdown.splitlines(), start=1):
            flat = squash_text(line)
            folded = fold_ascii(flat)
            offsets = find_offsets(folded, needle)
            if not offsets:
                continue
            markdown_total += 1
            if len(markdown_hits) < limit:
                markdown_hits.append({
                    "line": line_no,
                    "snippet": snippet_at(flat, offsets[0], len(needle), context_chars),
                })

    return {
        "engine": engine,
        "content_list_path": info.get("content_list_path") or "",
        "content_list_hits": content_hits,
        "markdown_hits": markdown_hits,
        "truncated": content_total > limit or markdown_total > limit,
    }

_STAGE1_MODES = ("list", "search")
_STAGE1_LIST_ONLY = ("pages", "types", "max_chars")
_STAGE1_SEARCH_ONLY = ("query", "context_chars", "include_markdown")


def _stage1_mode(params):
    mode = params.get("mode")
    if not isinstance(mode, str) or not mode.strip():
        raise BcaError("mode 必须是字符串（list/search），收到 {!r}".format(mode))
    mode = mode.strip()
    if mode not in _STAGE1_MODES:
        raise BcaError("mode 只允许 {}，收到 {!r}".format(
            "/".join(_STAGE1_MODES), mode))
    return mode


@tool(
    name="stage1",
    summary="读 Stage1 原始 OCR 层：mode=list 列原始块（按页/类型过滤）/ "
            "mode=search 在 content_list 与 markdown 里搜索（压白匹配，ASCII 大小写不敏感）",
    params={
        "mode": {"type": "str", "required": True, "enum": ["list", "search"],
                 "desc": "list=列原始块；search=在原始块/markdown 里搜索"},
        "pages": {"type": "list[int]", "required": False,
                  "desc": "仅 list：可选 1-based 页码列表（如 [251, 254]），缺省不按页过滤"},
        "types": {"type": "list[str]", "required": False,
                  "desc": "仅 list：可选块类型列表，例如 ['title', 'header', 'text']"},
        "limit": {"type": "int", "required": False,
                  "desc": "list：最多返回块数（默认 200）；search：每一类最多命中条数（默认 20）"},
        "max_chars": {"type": "int", "required": False, "default": 200,
                      "desc": "仅 list：单块 text 最多返回字符数，超出截断"},
        "query": {"type": "str", "required": False,
                  "desc": "仅 search：搜索词；内部压掉空白后匹配"},
        "context_chars": {"type": "int", "required": False, "default": 60,
                          "desc": "仅 search：snippet 在命中位置前后各取多少字"},
        "include_markdown": {"type": "bool", "required": False, "default": True,
                             "desc": "仅 search：是否同时搜 Stage1 markdown（逐行，1-based 行号）"},
    },
    returns={
        "mode": "str：list|search（回显本次模式）",
        "engine": "str：Stage1 来源引擎（产物目录名）",
        "content_list_path": "str：content_list 文件路径",
        "total_matched": "int：过滤后命中的块总数（截断前）（list）",
        "blocks": "list[{page, idx, type, text_level?, bbox, text, truncated}]（list）",
        "truncated": "bool：list 为 total_matched 超过 limit；search 为任一类的命中数超过 limit",
        "content_list_hits": "list[{page, idx, type, snippet}]（search）",
        "markdown_hits": "list[{line, snippet}]；line 为 1-based 行号（search）",
    },
    tags=("stage1", "read"),
)
def stage1(ctx, params):
    mode = _stage1_mode(params)
    if mode == "list":
        given = [name for name in _STAGE1_SEARCH_ONLY if name in params]
        if given:
            raise BcaError("mode=list 不接受参数 {}（属于 search；未知参数一律拒绝）".format(
                ", ".join(given)))
        payload = _stage1_list(ctx, params)
    else:
        given = [name for name in _STAGE1_LIST_ONLY if name in params]
        if given:
            raise BcaError("mode=search 不接受参数 {}（属于 list；未知参数一律拒绝）".format(
                ", ".join(given)))
        if "query" not in params or params.get("query") is None:
            raise BcaError("mode=search 必须给 query（搜索词）")
        payload = _stage1_search(ctx, params)
    payload["mode"] = mode
    return payload

