"""BCA 跨层只读工具：跨层检索 / 一页多源取证（全景 + 书内事实候选）。

两个工具都是 BCA 核对一页/找证据时最常伸的手：
- search_everywhere：一次在 pdf / stage1 / popo / structure 四层里找同一句话；
- page_dossier(mode=page)：一页全景（PDF 文字层 + Stage1 块 + Stage2 块 + 目录条目）；
  page_dossier(mode=facts)：把印刷目录页/篇首页上的书内事实（标题形状候选/孤立页码）
  原样罗列，只罗列不做判断，供 BCA 自己核对。

只读：不写盘、不写审计日志；失败方向 = 不动作。
"""

from __future__ import annotations

import re

from .context import BcaError
from .pdf_tools import (
    _reject_mode_params,
    find_offsets,
    fold_ascii,
    needle_of,
    open_pdf,
    optional_int,
    optional_str_list,
    required_int,
    required_int_list,
    required_str,
    snippet_at,
    squash_text,
)
from .registry import tool

_LAYER_ORDER = ("pdf", "stage1", "popo", "structure")

#: 跨层检索 snippet 上限（契约：snippet ≤ 120 字）
_MAX_SNIPPET = 120
#: 跨层检索 snippet 每侧上下文
_SNIPPET_CONTEXT = 40


def _clip(text, max_chars):
    """超长截断并用 '…' 标记（让 Agent 一眼看出被截过）。"""
    if not isinstance(text, str):
        return ""
    if len(text) <= max_chars:
        return text
    return text[:max_chars] + "…"


def _page_of_idx(item):
    page_idx = item.get("page_idx")
    if isinstance(page_idx, bool) or not isinstance(page_idx, int):
        return None
    return page_idx + 1


def _hit(layer, page, snippet, ref):
    return {"layer": layer, "page": page, "snippet": snippet, "ref": ref}


# ---------------------------------------------------------------------------
# 工具 7：search_everywhere
# ---------------------------------------------------------------------------

def _requested_layers(params):
    raw = optional_str_list(params, "layers")
    if raw is None:
        return list(_LAYER_ORDER)
    if not raw:
        raise BcaError("layers 不能是空列表；可选层: {}".format("/".join(_LAYER_ORDER)))
    layers = []
    for name in raw:
        if name not in _LAYER_ORDER:
            raise BcaError("layers 含未知层 {}；可选层: {}".format(
                name, "/".join(_LAYER_ORDER)))
        if name not in layers:
            layers.append(name)
    return layers


def _search_pdf_layer(ctx, needle, limit):
    pdf_path = ctx.ensure_pdf()
    doc = open_pdf(pdf_path)
    hits = []
    total = 0
    try:
        for page_no in range(1, doc.page_count + 1):
            flat = squash_text(doc[page_no - 1].get_text("text") or "")
            folded = fold_ascii(flat)
            for offset in find_offsets(folded, needle):
                total += 1
                if len(hits) < limit:
                    hits.append(_hit(
                        "pdf", page_no,
                        snippet_at(flat, offset, len(needle),
                                   _SNIPPET_CONTEXT, _MAX_SNIPPET),
                        "pdf:p{}".format(page_no)))
    finally:
        doc.close()
    return hits, total


def _search_stage1_layer(ctx, needle, limit):
    info = ctx.discover_stage1()
    hits = []
    total = 0
    for idx, item in enumerate(info.get("content_list") or []):
        if not isinstance(item, dict):
            continue
        text = item.get("text") if isinstance(item.get("text"), str) else ""
        flat = squash_text(text)
        for offset in find_offsets(fold_ascii(flat), needle):
            total += 1
            if len(hits) < limit:
                hits.append(_hit(
                    "stage1", _page_of_idx(item),
                    snippet_at(flat, offset, len(needle),
                               _SNIPPET_CONTEXT, _MAX_SNIPPET),
                    "stage1:idx{}".format(idx)))
    return hits, total


def _search_popo_layer(ctx, needle, limit):
    hits = []
    total = 0
    for block in ctx.popo_blocks:
        if not isinstance(block, dict):
            continue
        content = block.get("content")
        if not isinstance(content, str):
            continue
        flat = squash_text(content)
        for offset in find_offsets(fold_ascii(flat), needle):
            total += 1
            if len(hits) < limit:
                hits.append(_hit(
                    "popo", block.get("page"),
                    snippet_at(flat, offset, len(needle),
                               _SNIPPET_CONTEXT, _MAX_SNIPPET),
                    "popo:id{}".format(block.get("id"))))
    return hits, total


def _search_structure_layer(ctx, needle, limit):
    entries = ctx.structure.get("toc_entries")
    if not isinstance(entries, list):
        entries = []
    hits = []
    total = 0
    for index, entry in enumerate(entries):
        if not isinstance(entry, dict):
            continue
        text = entry.get("text")
        if not isinstance(text, str):
            continue
        flat = squash_text(text)
        for offset in find_offsets(fold_ascii(flat), needle):
            total += 1
            if len(hits) < limit:
                page = entry.get("page")
                if isinstance(page, bool) or not isinstance(page, int):
                    page = None
                hits.append(_hit(
                    "structure", page,
                    snippet_at(flat, offset, len(needle),
                               _SNIPPET_CONTEXT, _MAX_SNIPPET),
                    "structure:toc_entries[{}]".format(index)))
    return hits, total


_LAYER_SEARCHERS = {
    "pdf": _search_pdf_layer,
    "stage1": _search_stage1_layer,
    "popo": _search_popo_layer,
    "structure": _search_structure_layer,
}


@tool(
    name="search_everywhere",
    summary="跨层检索：一次在 pdf / stage1 / popo / structure 四层找同一句话，返回带 ref 的命中",
    params={
        "query": {"type": "str", "required": True,
                  "desc": "搜索词；压白后匹配，ASCII 大小写不敏感"},
        "layers": {"type": "list[str]", "required": False,
                   "desc": "可选层列表，取值 pdf/stage1/popo/structure；缺省四层全搜"},
        "limit": {"type": "int", "required": False, "default": 15,
                  "desc": "每一层最多返回命中条数（truncated=true 表示还有更多）"},
    },
    returns={
        "query": "str：原样回显的搜索词",
        "hits": "list[{layer, page, snippet, ref}]；ref 形如 pdf:p251 / stage1:idx1904 / popo:id1490 / structure:toc_entries[41]，snippet ≤120 字",
        "counts": "dict{layer: int}：该层命中总数（截断前）",
        "truncated": "bool：任一层命中数超过 limit",
    },
    tags=("read",),
)
def search_everywhere(ctx, params):
    query = required_str(params, "query")
    needle = needle_of(query)
    limit = optional_int(params, "limit", 15, minimum=1)
    layers = _requested_layers(params)
    hits = []
    counts = {}
    for layer in layers:
        layer_hits, total = _LAYER_SEARCHERS[layer](ctx, needle, limit)
        counts[layer] = total
        hits.extend(layer_hits)
    return {
        "query": query,
        "hits": hits,
        "counts": counts,
        "truncated": any(total > limit for total in counts.values()),
    }


# ---------------------------------------------------------------------------
# 工具 8：page_dossier（mode=page|facts；2026-11-01 合并旧 extract_facts）
#
# 两个 mode 都是"一页多源取证"，共用页定位与只读口径：
# - page：一页全景（PDF 文字层 + Stage1 块 + Stage2 块 + 目录条目）；
# - facts：指定页的"书内事实"候选（PDF 行/Stage1 文本、篇/章/节标题形状候选、
#   篇标题形状、孤立页码），只罗列不改判。
# ---------------------------------------------------------------------------

_PAGE_DOSSIER_MODES = ("page", "facts")
#: 各 mode 专属参数（交叉传入 -> BcaError，不静默忽略）
_PAGE_DOSSIER_FACTS_ONLY = ("pages",)
_PAGE_DOSSIER_PAGE_ONLY = ("page", "max_chars")


def _page_dossier_mode(params):
    """解析 mode：缺省/None = page（旧 page_dossier 调用不传 mode 时行为完全不变）。"""
    mode = params.get("mode", "page")
    if mode is None:
        mode = "page"
    if not isinstance(mode, str) or not mode.strip():
        raise BcaError("mode 必须是字符串（page/facts），收到 {!r}".format(mode))
    mode = mode.strip()
    if mode not in _PAGE_DOSSIER_MODES:
        raise BcaError("mode 只允许 {}，收到 {!r}".format(
            "/".join(_PAGE_DOSSIER_MODES), mode))
    return mode


def _page_dossier_page(ctx, params):
    page = required_int(params, "page")
    max_chars = optional_int(params, "max_chars", 300, minimum=1)
    pdf_path = ctx.ensure_pdf()
    doc = open_pdf(pdf_path)
    try:
        page_count = doc.page_count
        if page < 1 or page > page_count:
            pdf_info = {"has_text": False, "chars": 0, "text": "",
                        "error": "page_out_of_range"}
        else:
            text = doc[page - 1].get_text("text") or ""
            chars = len(text)
            pdf_info = {
                "has_text": bool(text.strip()),
                "chars": chars,
                "text": _clip(text, max_chars),
                "truncated": chars > max_chars,
            }
    finally:
        doc.close()

    info = ctx.discover_stage1()
    stage1_blocks = []
    for idx, item in enumerate(info.get("content_list") or []):
        if not isinstance(item, dict):
            continue
        page_idx = item.get("page_idx")
        if isinstance(page_idx, bool) or not isinstance(page_idx, int):
            continue
        if page_idx + 1 != page:
            continue
        text = item.get("text") if isinstance(item.get("text"), str) else ""
        stage1_blocks.append({
            "idx": idx,
            "type": item.get("type") if isinstance(item.get("type"), str) else "",
            "text": _clip(text, max_chars),
        })

    popo_blocks = []
    for block in ctx.popo_blocks:
        if not isinstance(block, dict) or block.get("page") != page:
            continue
        content = block.get("content")
        popo_blocks.append({
            "id": block.get("id"),
            "type": block.get("type"),
            "level": block.get("level"),
            "title_level": block.get("title_level"),
            "source_label": block.get("source_label"),
            "content": _clip(content, max_chars),
        })

    toc_entries = []
    entries = ctx.structure.get("toc_entries")
    if isinstance(entries, list):
        for index, entry in enumerate(entries):
            if not isinstance(entry, dict) or entry.get("page") != page:
                continue
            toc_entries.append({
                "index": index,
                "text": _clip(entry.get("text"), max_chars),
                "level": entry.get("level"),
                "page": entry.get("page"),
            })

    return {
        "page": page,
        "pdf": pdf_info,
        "stage1_blocks": stage1_blocks,
        "popo_blocks": popo_blocks,
        "toc_entries": toc_entries,
    }


# ---------------------------------------------------------------------------
# page_dossier(mode=facts)：书内事实候选（旧 extract_facts 实现原样保留）
# ---------------------------------------------------------------------------

#: 篇/章/节标题形状候选（只罗列，命中即算候选，不做判断）
_HEADING_RES = (
    re.compile(r"^第[一二三四五六七八九十百千零〇两0-9]{1,4}[编部篇章]"),
    re.compile(r"^第[0-9]{1,4}[章节条]"),
    re.compile(r"^[IVXLC]{1,6}(?:[\s.、]|$)"),
    re.compile(r"^[一二三四五六七八九十]{1,3}[、．.]"),
    re.compile(r"^(?:Chapter|CHAPTER)\s+[0-9IVXLC]+"),
)
#: 篇标题形状（从候选中再筛"第…部分/篇/编"）
_PART_RE = re.compile(r"^第.+(?:部分|篇|编)")
#: 孤立页码形状（阿拉伯数字或罗马数字）
_NUMBER_RE = re.compile(r"^(?:[0-9]{1,4}|[IVXLC]{1,6})$")

_EXTRACT_NOTE = (
    "只罗列不改判：candidate_headings 用篇/章/节标题形状的正则从 PDF 行与 Stage1 块文本里"
    "筛候选（source=pdf 时 line 是 pdf_lines 的 1-based 行号；source=stage1 时 line 是 "
    "content_list 下标，可配合 stage1(mode=list) 取全文）；part_titles 是候选里匹配「第…部分/篇/编」"
    "的文本；printed_page_numbers 是行内孤立的阿拉伯/罗马数字行，只是候选线索，"
    "不是页码真值——页码仍需人工/多模态核对。"
)


def _looks_like_heading(text):
    stripped = text.strip()
    if not stripped:
        return False
    for candidate in (stripped, squash_text(stripped)):
        for regex in _HEADING_RES:
            if regex.match(candidate):
                return True
    return False


def _looks_like_part_title(text):
    stripped = text.strip()
    if not stripped:
        return False
    return bool(_PART_RE.match(stripped) or _PART_RE.match(squash_text(stripped)))


def _isolated_page_number(line):
    token = line.strip()
    if not token:
        return None
    token = token.strip("·•-—–_").strip()
    if token and _NUMBER_RE.match(token):
        return token
    return None


def _page_dossier_facts(ctx, params):
    pages = required_int_list(params, "pages")
    info = ctx.discover_stage1()
    content_list = info.get("content_list") or []
    pdf_path = ctx.ensure_pdf()
    doc = open_pdf(pdf_path)
    page_results = []
    try:
        page_count = doc.page_count
        for page in pages:
            if page < 1 or page > page_count:
                page_results.append({
                    "page": page,
                    "pdf_lines": [],
                    "stage1_texts": [],
                    "candidate_headings": [],
                    "part_titles": [],
                    "printed_page_numbers": [],
                    "error": "page_out_of_range",
                })
                continue
            text = doc[page - 1].get_text("text") or ""
            pdf_lines = [line.strip() for line in text.splitlines() if line.strip()]

            stage1_texts = []
            candidates = []
            for idx, item in enumerate(content_list):
                if not isinstance(item, dict):
                    continue
                page_idx = item.get("page_idx")
                if isinstance(page_idx, bool) or not isinstance(page_idx, int):
                    continue
                if page_idx + 1 != page:
                    continue
                block_text = item.get("text") if isinstance(item.get("text"), str) else ""
                stage1_texts.append({
                    "idx": idx,
                    "type": item.get("type") if isinstance(item.get("type"), str) else "",
                    "text": block_text,
                })
                for line in block_text.splitlines():
                    line = line.strip()
                    if line and _looks_like_heading(line):
                        candidates.append(
                            {"text": line, "source": "stage1", "line": idx})
            for line_no, line in enumerate(pdf_lines, start=1):
                if _looks_like_heading(line):
                    candidates.append(
                        {"text": line, "source": "pdf", "line": line_no})

            part_titles = []
            for candidate in candidates:
                title = candidate["text"]
                if _looks_like_part_title(title) and title not in part_titles:
                    part_titles.append(title)
            printed_page_numbers = []
            for line in pdf_lines:
                number = _isolated_page_number(line)
                if number is not None and number not in printed_page_numbers:
                    printed_page_numbers.append(number)

            page_results.append({
                "page": page,
                "pdf_lines": pdf_lines,
                "stage1_texts": stage1_texts,
                "candidate_headings": candidates,
                "part_titles": part_titles,
                "printed_page_numbers": printed_page_numbers,
            })
    finally:
        doc.close()
    return {"pages": page_results, "note": _EXTRACT_NOTE}


@tool(
    name="page_dossier",
    summary="一页多源取证：mode=page 一页全景（PDF 文字层 + Stage1 原始块 + Stage2 块 + "
            "指向该页的目录条目）/ mode=facts 指定页的'书内事实'候选"
            "（PDF 行/Stage1 文本、篇/章/节标题形状候选、孤立页码；只罗列不判断）",
    params={
        "mode": {"type": "str", "required": False, "default": "page",
                 "enum": ["page", "facts"],
                 "desc": "page=一页全景；facts=书内事实候选（只罗列不判断）"},
        "page": {"type": "int", "required": False,
                 "desc": "仅 page：必填，1-based 页码"},
        "max_chars": {"type": "int", "required": False, "default": 300,
                      "desc": "仅 page：各文本字段最多返回字符数，超出以 '…' 标记截断"},
        "pages": {"type": "list[int]", "required": False,
                  "desc": "仅 facts：必填，1-based 页码列表，例如印刷目录页或篇首页 [251, 254]"},
    },
    returns={
        "mode": "str：page|facts（回显本次模式）",
        "page": "int：页码（page）",
        "pdf": "{has_text, chars, text, truncated}；越界页为 {has_text, chars, text, error:'page_out_of_range'}（page）",
        "stage1_blocks": "list[{idx, type, text}]（该页 Stage1 原始块）（page）",
        "popo_blocks": "list[{id, type, level, title_level, source_label, content}]（该页 Stage2 块）（page）",
        "toc_entries": "list[{index, text, level, page}]（structure.toc_entries 里 page 等于该页的条目）（page）",
        "pages": "list[{page, pdf_lines, stage1_texts, candidate_headings, part_titles, "
                 "printed_page_numbers}]；candidate_headings=[{text, source, line}]（facts）",
        "note": "str：候选口径说明（只罗列，孤立数字不等于页码真值）（facts）",
    },
    tags=("read",),
)
def page_dossier(ctx, params):
    mode = _page_dossier_mode(params)
    if mode == "page":
        _reject_mode_params(params, _PAGE_DOSSIER_FACTS_ONLY, mode)
        if params.get("page") is None:
            raise BcaError("缺少必填参数: page（mode=page 需要 1-based 页码）")
        payload = _page_dossier_page(ctx, params)
    else:
        _reject_mode_params(params, _PAGE_DOSSIER_PAGE_ONLY, mode)
        if params.get("pages") is None:
            raise BcaError("缺少必填参数: pages（mode=facts 需要 1-based 页码列表）")
        payload = _page_dossier_facts(ctx, params)
    payload["mode"] = mode
    return payload
