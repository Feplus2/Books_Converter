"""BCA 真值层工具：读真值 PDF 的文字层 + 文字层全文搜索。

只读模块：不写盘、不写审计日志。失败方向 = 不动作：
- 参数非法 / PDF 打不开等可预期失败 -> BcaError（registry 统一包成 ok=false）；
- 页码越界 -> 单页软失败 {page, error: "page_out_of_range"}，不抛异常。

四个只读模块共用的"压白匹配 / ASCII 折叠 / 参数校验 / snippet"小工具集中
放在本模块（包内不另建 util 文件），stage1_tools / popo_tools / read_tools
从这里 import，保证各层匹配口径完全一致。
"""

from __future__ import annotations

import re

import fitz

from .context import BcaError
from .registry import tool

_WS_RE = re.compile(r"\s+")


# ---------------------------------------------------------------------------
# 共享小工具（跨模块 import）
# ---------------------------------------------------------------------------

def squash_text(text):
    """压掉全部空白（空格/换行/制表）；非字符串按空串处理。"""
    if not isinstance(text, str):
        return ""
    return _WS_RE.sub("", text)


def fold_ascii(text):
    """只把 ASCII 大写字母折成小写，其它字符原样；长度 1:1 不变。"""
    out = []
    for ch in text:
        if "A" <= ch <= "Z":
            out.append(chr(ord(ch) + 32))
        else:
            out.append(ch)
    return "".join(out)


def squash_fold(text):
    """统一匹配口径：压白 + ASCII 大小写折叠。"""
    return fold_ascii(squash_text(text))


def needle_of(query):
    """把 query 压成匹配 needle；压完为空则抛 BcaError（空搜索词无意义）。"""
    if not isinstance(query, str):
        raise BcaError("query 必须是字符串，收到 {}".format(type(query).__name__))
    needle = squash_fold(query)
    if not needle:
        raise BcaError("query 压掉空白后为空，无法搜索")
    return needle


def find_offsets(haystack_folded, needle_folded):
    """返回 needle 在已折叠文本里的全部非重叠下标（下标基于压白文本）。"""
    offsets = []
    if not needle_folded:
        return offsets
    start = 0
    while True:
        pos = haystack_folded.find(needle_folded, start)
        if pos < 0:
            return offsets
        offsets.append(pos)
        start = pos + len(needle_folded)


def snippet_at(flat_text, offset, needle_len, context_chars=60,
               max_snippet_chars=None):
    """取命中位置前后 context_chars 的压白片段，可再截到 max_snippet_chars。"""
    start = max(0, offset - context_chars)
    end = min(len(flat_text), offset + needle_len + context_chars)
    snippet = flat_text[start:end]
    if max_snippet_chars is not None and len(snippet) > max_snippet_chars:
        snippet = snippet[:max_snippet_chars]
    return snippet


def open_pdf(path):
    """打开 PDF；失败抛 BcaError（不把 fitz 异常抛给 Agent）。"""
    try:
        return fitz.open(str(path))
    except Exception as exc:  # noqa: BLE001 —— fitz 异常类型不稳定，统一包住
        raise BcaError("打开 PDF 失败 {}: {}".format(path, exc))


# ---------------------------------------------------------------------------
# 参数校验（registry 只查必填/未知；类型与取值在此兜住）
# ---------------------------------------------------------------------------

def _type_name(value):
    return type(value).__name__


def _ensure_int(value, key):
    if isinstance(value, bool) or not isinstance(value, int):
        raise BcaError("参数 {} 必须是整数，收到 {}".format(key, _type_name(value)))
    return value


def _check_min(value, key, minimum):
    if minimum is not None and value < minimum:
        raise BcaError("参数 {} 不能小于 {}，收到 {}".format(key, minimum, value))
    return value


def required_int(params, key, minimum=None):
    if key not in params or params[key] is None:
        raise BcaError("缺少必填参数: {}".format(key))
    return _check_min(_ensure_int(params[key], key), key, minimum)


def optional_int(params, key, default, minimum=None):
    value = params.get(key, default)
    if value is None:
        value = default
    return _check_min(_ensure_int(value, key), key, minimum)


def required_str(params, key):
    if key not in params or params[key] is None:
        raise BcaError("缺少必填参数: {}".format(key))
    value = params[key]
    if not isinstance(value, str):
        raise BcaError("参数 {} 必须是字符串，收到 {}".format(key, _type_name(value)))
    if not value.strip():
        raise BcaError("参数 {} 不能是空字符串".format(key))
    return value


def optional_str(params, key):
    if key not in params or params[key] is None:
        return None
    value = params[key]
    if not isinstance(value, str):
        raise BcaError("参数 {} 必须是字符串，收到 {}".format(key, _type_name(value)))
    if not value.strip():
        raise BcaError("参数 {} 不能是空字符串".format(key))
    return value


def optional_int_list(params, key):
    if key not in params or params[key] is None:
        return None
    value = params[key]
    if not isinstance(value, list):
        raise BcaError("参数 {} 必须是整数列表，收到 {}".format(key, _type_name(value)))
    return [_ensure_int(item, key + " 的元素") for item in value]


def required_int_list(params, key):
    value = optional_int_list(params, key)
    if value is None:
        raise BcaError("缺少必填参数: {}".format(key))
    return value


def optional_str_list(params, key):
    if key not in params or params[key] is None:
        return None
    value = params[key]
    if not isinstance(value, list):
        raise BcaError("参数 {} 必须是字符串列表，收到 {}".format(key, _type_name(value)))
    out = []
    for item in value:
        if not isinstance(item, str):
            raise BcaError("参数 {} 的元素必须是字符串，收到 {}".format(
                key, _type_name(item)))
        if not item.strip():
            raise BcaError("参数 {} 的元素不能是空字符串".format(key))
        out.append(item)
    return out


def optional_bool(params, key, default):
    if key not in params or params[key] is None:
        return default
    value = params[key]
    if not isinstance(value, bool):
        raise BcaError("参数 {} 必须是布尔值 true/false，收到 {}".format(
            key, _type_name(value)))
    return value


# ---------------------------------------------------------------------------
# 工具 1：pdf_text（mode=page|search；合并旧 pdf_text_page + pdf_text_search）
# ---------------------------------------------------------------------------

_PDF_TEXT_MODES = ("page", "search")
_PDF_TEXT_PAGE_ONLY = ("max_chars_per_page",)
_PDF_TEXT_SEARCH_ONLY = ("query", "limit", "context_chars")


def _pdf_text_mode(params):
    mode = params.get("mode")
    if not isinstance(mode, str) or not mode.strip():
        raise BcaError("mode 必须是字符串（page/search），收到 {!r}".format(mode))
    mode = mode.strip()
    if mode not in _PDF_TEXT_MODES:
        raise BcaError("mode 只允许 {}，收到 {!r}".format("/".join(_PDF_TEXT_MODES), mode))
    return mode


def _reject_mode_params(params, names, mode):
    given = [name for name in names if name in params]
    if given:
        raise BcaError("mode={} 不接受参数 {}（属于另一种 mode；未知参数一律拒绝）".format(
            mode, ", ".join(given)))


def _pdf_text_page(ctx, params):
    pages = required_int_list(params, "pages")
    max_chars = optional_int(params, "max_chars_per_page", 4000, minimum=1)
    pdf_path = ctx.ensure_pdf()
    doc = open_pdf(pdf_path)
    try:
        page_count = doc.page_count
        out_pages = []
        for requested in pages:
            if requested < 1 or requested > page_count:
                out_pages.append({"page": requested, "error": "page_out_of_range"})
                continue
            text = doc[requested - 1].get_text("text") or ""
            chars = len(text)
            out_pages.append({
                "page": requested,
                "has_text": bool(text.strip()),
                "chars": chars,
                "text": text[:max_chars],
                "truncated": chars > max_chars,
                "quality": "suspect" if chars < 40 else "ok",
            })
        return {"pdf": str(pdf_path), "page_count": page_count, "pages": out_pages}
    finally:
        doc.close()


def _pdf_text_search(ctx, params):
    query = required_str(params, "query")
    needle = needle_of(query)
    pages = optional_int_list(params, "pages")
    limit = optional_int(params, "limit", 20, minimum=1)
    context_chars = optional_int(params, "context_chars", 60, minimum=0)
    pdf_path = ctx.ensure_pdf()
    doc = open_pdf(pdf_path)
    try:
        page_count = doc.page_count
        if pages is None:
            scope = list(range(1, page_count + 1))
        else:
            bad = [p for p in pages if p < 1 or p > page_count]
            if bad:
                raise BcaError("pages 含越界页 {}（PDF 共 {} 页）".format(bad, page_count))
            scope = []
            for p in pages:
                if p not in scope:
                    scope.append(p)
        hits = []
        total = 0
        for page_no in scope:
            flat = squash_text(doc[page_no - 1].get_text("text") or "")
            folded = fold_ascii(flat)
            for offset in find_offsets(folded, needle):
                total += 1
                if len(hits) < limit:
                    hits.append({
                        "page": page_no,
                        "snippet": snippet_at(flat, offset, len(needle), context_chars),
                        "offset": offset,
                    })
        return {"query": query, "scanned_pages": len(scope),
                "hits": hits, "truncated": total > limit}
    finally:
        doc.close()


@tool(
    name="pdf_text",
    summary="读真值 PDF 文字层：mode=page 读指定页（越界页软失败、标注可疑度）/"
            "mode=search 全文搜索（压白匹配、ASCII 大小写不敏感，返回命中页+上下文）",
    params={
        "mode": {"type": "str", "required": True, "enum": ["page", "search"],
                 "desc": "page=读指定页文字层；search=在文字层里全文搜索"},
        "pages": {"type": "list[int]", "required": False,
                  "desc": "page：必填，1-based 页码列表（如 [251, 254]）；"
                          "search：可选，只在指定 1-based 页码里搜（缺省搜全书）"},
        "max_chars_per_page": {"type": "int", "required": False, "default": 4000,
                               "desc": "仅 page：每页最多返回字符数，超出截断"
                                       "（截断只影响返回文本，quality 按全页字符数判定）"},
        "query": {"type": "str", "required": False,
                  "desc": "仅 search：搜索词；内部会压掉空白再匹配，兼容 PDF 文字层空格/换行错乱"},
        "limit": {"type": "int", "required": False, "default": 20,
                  "desc": "仅 search：最多返回命中条数（truncated=true 表示还有更多命中）"},
        "context_chars": {"type": "int", "required": False, "default": 60,
                          "desc": "仅 search：snippet 在命中位置前后各取多少字（压白文本坐标）"},
    },
    returns={
        "mode": "str：page|search（回显本次模式）",
        "pdf": "str：真值 PDF 绝对路径（page）",
        "page_count": "int：PDF 总页数（page）",
        "pages": "list[{page, has_text, chars, text, truncated, quality}]；越界页为 "
                 "{page, error:'page_out_of_range'}；quality = chars<40 -> 'suspect' 否则 'ok'（page）",
        "query": "str：原样回显的搜索词（search）",
        "scanned_pages": "int：实际扫描页数（search）",
        "hits": "list[{page, snippet, offset}]；offset 是压白文本里的下标（search）",
        "truncated": "bool：命中数超过 limit（search）",
    },
    tags=("pdf", "read"),
)
def pdf_text(ctx, params):
    mode = _pdf_text_mode(params)
    if mode == "page":
        _reject_mode_params(params, _PDF_TEXT_SEARCH_ONLY, mode)
        if "pages" not in params or params.get("pages") is None:
            raise BcaError("mode=page 必须给 pages（1-based 页码列表）")
        payload = _pdf_text_page(ctx, params)
    else:
        _reject_mode_params(params, _PDF_TEXT_PAGE_ONLY, mode)
        if "query" not in params or params.get("query") is None:
            raise BcaError("mode=search 必须给 query（搜索词）")
        payload = _pdf_text_search(ctx, params)
    payload["mode"] = mode
    return payload
