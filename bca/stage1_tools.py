"""BCA Stage1 原始 OCR 层工具：列原始块 / 在原始块与 markdown 里搜索。

Stage1 = 引擎原始产物（未被 Stage2 规则改动），是"某页被规则弄坏"时
回溯证据的第一现场。只读；输出小、带 page/idx 定位。

engine 取 Stage1 产物目录名（如 paddleocr）。注意 BcaContext.discover_stage1()
在 structure.engine 已配置时返回的 "engine" 其实是 Stage2 引擎名（如 hybrid），
不能代表 Stage1 来源，故本模块用产物目录名。
"""

from __future__ import annotations

from pathlib import Path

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
# 工具 3：stage1_list
# ---------------------------------------------------------------------------

@tool(
    name="stage1_list",
    summary="列 Stage1 原始 OCR 块（按页/类型过滤；page 为 1-based，idx 为 content_list 下标）",
    params={
        "pages": {"type": "list[int]", "required": False,
                  "desc": "可选：1-based 页码列表，例如 [251, 254]；缺省不按页过滤"},
        "types": {"type": "list[str]", "required": False,
                  "desc": "可选：块类型列表，例如 ['title', 'header', 'text']"},
        "limit": {"type": "int", "required": False, "default": 200,
                  "desc": "最多返回块数（truncated=true 表示还有更多）"},
        "max_chars": {"type": "int", "required": False, "default": 200,
                      "desc": "单块 text 最多返回字符数，超出截断"},
    },
    returns={
        "engine": "str：Stage1 来源引擎（产物目录名）",
        "content_list_path": "str：content_list 文件路径",
        "total_matched": "int：过滤后命中的块总数（截断前）",
        "blocks": "list[{page, idx, type, text_level?, bbox, text, truncated}]",
        "truncated": "bool：total_matched 超过 limit",
    },
    tags=("stage1", "read"),
)
def stage1_list(ctx, params):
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


# ---------------------------------------------------------------------------
# 工具 4：stage1_search
# ---------------------------------------------------------------------------

@tool(
    name="stage1_search",
    summary="在 Stage1 原始块（content_list）与 markdown 里搜索（压白匹配，ASCII 大小写不敏感）",
    params={
        "query": {"type": "str", "required": True,
                  "desc": "搜索词；内部压掉空白后匹配"},
        "limit": {"type": "int", "required": False, "default": 20,
                  "desc": "每一类（content_list / markdown）最多返回命中条数"},
        "context_chars": {"type": "int", "required": False, "default": 60,
                          "desc": "snippet 在命中位置前后各取多少字"},
        "include_markdown": {"type": "bool", "required": False, "default": True,
                             "desc": "是否同时搜 Stage1 markdown（逐行，1-based 行号）"},
    },
    returns={
        "engine": "str：Stage1 来源引擎（产物目录名）",
        "content_list_path": "str：content_list 文件路径",
        "content_list_hits": "list[{page, idx, type, snippet}]",
        "markdown_hits": "list[{line, snippet}]；line 为 1-based 行号",
        "truncated": "bool：任一类的命中数超过 limit",
    },
    tags=("stage1", "read"),
)
def stage1_search(ctx, params):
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
