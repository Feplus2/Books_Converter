"""BCA 真值层工具：pdf_read（读真值 PDF 的文字层 / 文字层全文搜索 / VLM OCR）。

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
# 合并工具跨 mode 参数拒绝（pdf_read / page_dossier 共用）
# ---------------------------------------------------------------------------

def _reject_mode_params(params, names, mode):
    """合并工具内部跨 mode 校验：别的 mode 的参数一律拒绝，不静默忽略。"""
    given = [name for name in names if name in params]
    if given:
        raise BcaError("mode={} 不接受参数 {}（属于另一种 mode；未知参数一律拒绝）".format(
            mode, ", ".join(given)))


# ---------------------------------------------------------------------------
# 工具 1：pdf_read（mode=page|search|vlm；2026-11-01 合并旧 pdf_text）
#
# 三个 mode 都是"读真值 PDF 文本"，共用页定位 / 压白匹配口径：
# - page：页级读文字层；文字层不足 min_text_chars 时可选 VLM 重读该页
#   （审计 H6：p307-310 年譜需要看图重读后与成品 diff）；
# - search：文字层全文搜索（压白匹配 + ASCII 折叠），只用文字层、不调 VLM；
# - vlm：强制 VLM OCR 逐页重读（扫描书/无文字层的页级取证）。
# 只读：不写产物、不写审计；失败方向 = 不动作（VLM 未配置/失败 -> 该页 error，
# 不编造文字、不中断整次调用）。
# ---------------------------------------------------------------------------

_PDF_READ_MODES = ("page", "search", "vlm")
#: 各 mode 专属参数（交叉传入 -> BcaError，不静默忽略）
_PDF_READ_SEARCH_ONLY = ("query", "limit", "context_chars")
_PDF_READ_PAGE_ONLY = ("max_chars_per_page", "vlm", "dpi", "min_text_chars")
_PDF_READ_VLM_REJECT = _PDF_READ_SEARCH_ONLY + ("vlm", "min_text_chars")

_PDF_READ_MAX_PAGES = 64
_PDF_READ_DPI_MIN = 72
_PDF_READ_DPI_MAX = 400
#: 页级有效字符数低于该值 -> quality="suspect"（沿用旧 pdf_text(mode=page) 口径）
_PDF_READ_QUALITY_MIN_CHARS = 40

_PAGE_TEXT_PROMPT = """逐字转写这一页书的印刷文字，供文字比对使用。
要求：
1. 只输出页面上的文字，按阅读顺序、自然段之间空一行；不要解释、不要总结、不要 markdown 代码块；
2. 页眉、页脚、页码不要转写（除非整页只有页码）；
3. 无法辨认的单个字用 □ 占位，绝不猜写；
4. 竖排文字按竖排阅读顺序转写为横排文本。"""


def _pdf_read_mode(params):
    """解析 mode：缺省/None = page（旧 pdf_read 调用不传 mode 时行为完全不变）。"""
    mode = params.get("mode", "page")
    if mode is None:
        mode = "page"
    if not isinstance(mode, str) or not mode.strip():
        raise BcaError("mode 必须是字符串（page/search/vlm），收到 {!r}".format(mode))
    mode = mode.strip()
    if mode not in _PDF_READ_MODES:
        raise BcaError("mode 只允许 {}，收到 {!r}".format(
            "/".join(_PDF_READ_MODES), mode))
    return mode


def _page_quality(chars):
    """沿用旧 pdf_text(mode=page) 口径：有效字符数 < 40 -> suspect。"""
    return "suspect" if chars < _PDF_READ_QUALITY_MIN_CHARS else "ok"


def _pdf_read_pages(params):
    pages = required_int_list(params, "pages")
    if not pages:
        raise BcaError("pages 不能是空列表")
    if len(pages) > _PDF_READ_MAX_PAGES:
        raise BcaError("pages 单次最多 {} 页，收到 {} 页".format(
            _PDF_READ_MAX_PAGES, len(pages)))
    return pages


def _pdf_read_dpi(params):
    dpi = optional_int(params, "dpi", 200, minimum=_PDF_READ_DPI_MIN)
    if dpi > _PDF_READ_DPI_MAX:
        raise BcaError("参数 dpi 不能大于 {}，收到 {}".format(_PDF_READ_DPI_MAX, dpi))
    return dpi


def _render_page_png(doc, page_no, dpi):
    """把某页渲染成 PNG bytes（VLM OCR 输入）；失败抛异常由调用方软处理。"""
    page = doc[page_no - 1]
    pix = page.get_pixmap(dpi=dpi, alpha=False)
    return pix.tobytes("png")


def _vlm_ocr_png(png_bytes, dpi, page=None):
    """单页 VLM OCR。返回 {ok, text, error}；未配置/失败都走 ok=False，不抛异常。

    独立成模块级函数，测试可 monkeypatch（不真调网络）。
    """
    try:
        import config  # 延迟导入：不配置 VLM 时也不影响其它工具
        from vlm_client import VlmClient
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "text": "", "error": "VLM 依赖不可用: {}".format(exc)}
    api_key = getattr(config, "VLM_API_KEY", "") or ""
    if not api_key:
        return {"ok": False, "text": "",
                "error": "VLM_API_KEY 未配置（见 .env.example）"}
    try:
        client = VlmClient(
            base_url=getattr(config, "VLM_BASE_URL", ""),
            api_key=api_key,
            model=getattr(config, "VLM_MODEL", ""),
            reasoning=getattr(config, "VLM_REASONING", "low"),
        )
        result = client.chat(_PAGE_TEXT_PROMPT, images=[png_bytes], want_json=False)
    except Exception as exc:  # noqa: BLE001 —— 调用失败绝不编文字
        return {"ok": False, "text": "", "error": "{}: {}".format(
            type(exc).__name__, exc)}
    if not result.get("ok"):
        return {"ok": False, "text": "", "error": result.get("error") or "VLM 调用失败"}
    text = result.get("content") or ""
    return {"ok": True, "text": text, "error": ""}


def _pdf_read_page_impl(ctx, params):
    """mode=page：页级文字层读取 + 可选 VLM 兜底（旧 pdf_read 行为原样）。"""
    pages = _pdf_read_pages(params)
    use_vlm = optional_bool(params, "vlm", False)
    dpi = _pdf_read_dpi(params)
    max_chars = optional_int(params, "max_chars_per_page", 4000, minimum=1)
    min_text_chars = optional_int(params, "min_text_chars", 40, minimum=0)

    pdf_path = ctx.ensure_pdf()
    doc = open_pdf(pdf_path)
    notes = []
    out_pages = []
    try:
        page_count = doc.page_count
        for requested in pages:
            if requested < 1 or requested > page_count:
                out_pages.append({"page": requested,
                                  "error": "page_out_of_range"})
                continue
            layer_text = doc[requested - 1].get_text("text") or ""
            chars = len(layer_text.strip())
            item = {
                "page": requested,
                "has_text": chars > 0,
                "has_text_layer": chars > 0,
                "chars": chars,
                "text": layer_text[:max_chars],
                "truncated": len(layer_text) > max_chars,
                "source": "text_layer" if chars > 0 else "none",
            }
            if chars < min_text_chars and use_vlm:
                try:
                    png = _render_page_png(doc, requested, dpi)
                except Exception as exc:  # noqa: BLE001 —— 渲染失败=不动作
                    item["error"] = "render_failed: {}: {}".format(
                        type(exc).__name__, exc)
                    notes.append({"page": requested,
                                  "note": "render_failed_vlm_skipped"})
                else:
                    ocr = _vlm_ocr_png(png, dpi, requested)
                    if ocr.get("ok"):
                        text = ocr.get("text") or ""
                        item.update({
                            "has_text": bool(text.strip()),
                            "chars": len(text.strip()),
                            "text": text[:max_chars],
                            "truncated": len(text) > max_chars,
                            "source": "vlm",
                        })
                    else:
                        item["error"] = ocr.get("error") or "vlm_failed"
                        notes.append({"page": requested,
                                      "note": "vlm_unavailable_or_failed"})
            elif chars == 0:
                notes.append({"page": requested, "note": "no_text_layer"})
            item["quality"] = _page_quality(item["chars"])
            out_pages.append(item)
        return {
            "pdf": str(pdf_path),
            "page_count": page_count,
            "vlm": use_vlm,
            "dpi": dpi if use_vlm else None,
            "pages": out_pages,
            "notes": notes,
        }
    finally:
        doc.close()


def _pdf_read_search_impl(ctx, params):
    """mode=search：文字层全文搜索（旧 pdf_text(mode=search) 行为原样）。"""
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
        return {"pdf": str(pdf_path), "page_count": page_count, "query": query,
                "scanned_pages": len(scope), "hits": hits,
                "truncated": total > limit}
    finally:
        doc.close()


def _pdf_read_vlm_impl(ctx, params):
    """mode=vlm：强制 VLM OCR 逐页重读（不经文字层判定）。"""
    pages = _pdf_read_pages(params)
    dpi = _pdf_read_dpi(params)
    max_chars = optional_int(params, "max_chars_per_page", 4000, minimum=1)
    pdf_path = ctx.ensure_pdf()
    doc = open_pdf(pdf_path)
    notes = []
    out_pages = []
    try:
        page_count = doc.page_count
        for requested in pages:
            if requested < 1 or requested > page_count:
                out_pages.append({"page": requested,
                                  "error": "page_out_of_range"})
                continue
            item = {"page": requested, "has_text": False, "chars": 0,
                    "text": "", "truncated": False, "source": "none"}
            try:
                png = _render_page_png(doc, requested, dpi)
            except Exception as exc:  # noqa: BLE001 —— 渲染失败=不动作
                item["error"] = "render_failed: {}: {}".format(
                    type(exc).__name__, exc)
                notes.append({"page": requested,
                              "note": "render_failed_vlm_skipped"})
            else:
                ocr = _vlm_ocr_png(png, dpi, requested)
                if ocr.get("ok"):
                    text = ocr.get("text") or ""
                    item.update({
                        "has_text": bool(text.strip()),
                        "chars": len(text.strip()),
                        "text": text[:max_chars],
                        "truncated": len(text) > max_chars,
                        "source": "vlm",
                    })
                else:
                    item["error"] = ocr.get("error") or "vlm_failed"
                    notes.append({"page": requested,
                                  "note": "vlm_unavailable_or_failed"})
            item["quality"] = _page_quality(item["chars"])
            out_pages.append(item)
        return {
            "pdf": str(pdf_path),
            "page_count": page_count,
            "vlm": True,
            "dpi": dpi,
            "pages": out_pages,
            "notes": notes,
        }
    finally:
        doc.close()


@tool(
    name="pdf_read",
    summary="读真值 PDF：mode=page 页级读文字层（扫描页可选 VLM OCR 兜底）/ "
            "mode=search 文字层全文搜索（压白匹配、ASCII 大小写不敏感）/ "
            "mode=vlm 强制 VLM OCR 逐页重读"
            "（只读，失败方向=不动作：不可用/失败只标 error 不编文字）",
    params={
        "mode": {"type": "str", "required": False, "default": "page",
                 "enum": ["page", "search", "vlm"],
                 "desc": "page=页级读文字层（可选 VLM 兜底）；search=文字层全文搜索；"
                         "vlm=强制 VLM OCR 逐页重读"},
        "pages": {"type": "list[int]", "required": False,
                  "desc": "1-based 页码列表（单次最多 64 页）。page/vlm 必填；"
                          "search 可选（缺省搜全书，含越界页则整次拒绝）"},
        "vlm": {"type": "bool", "required": False, "default": False,
                "desc": "仅 page：文字层不足 min_text_chars 时是否用多模态 VLM 重读该页"},
        "dpi": {"type": "int", "required": False, "default": 200,
                "desc": "VLM 渲染 DPI（72..400）：page 仅 vlm=true 时生效；vlm 模式恒定生效"},
        "max_chars_per_page": {"type": "int", "required": False, "default": 4000,
                               "desc": "page/vlm：每页最多返回字符数，超出截断"},
        "min_text_chars": {"type": "int", "required": False, "default": 40,
                           "desc": "仅 page：文字层有效字符少于该值视为无文字层（可触发 VLM）"},
        "query": {"type": "str", "required": False,
                  "desc": "仅 search：搜索词；内部会压掉空白再匹配，ASCII 大小写不敏感"},
        "limit": {"type": "int", "required": False, "default": 20,
                  "desc": "仅 search：最多返回命中条数（truncated=true 表示还有更多命中）"},
        "context_chars": {"type": "int", "required": False, "default": 60,
                          "desc": "仅 search：snippet 在命中位置前后各取多少字（压白文本坐标）"},
    },
    returns={
        "mode": "str：page|search|vlm（回显本次模式）",
        "pdf": "str：真值 PDF 绝对路径（search 也回显）",
        "page_count": "int：PDF 总页数",
        "vlm": "bool：page 为本次是否允许 VLM OCR；vlm 恒 true；search 无此字段",
        "dpi": "int|null：page 为 VLM 渲染 DPI（vlm=false 时为 null）；vlm 为本次 DPI",
        "pages": "list[{page, has_text, chars, text, truncated, quality, ...}]："
                 "page 还有 has_text_layer 与 source=text_layer|vlm|none，"
                 "vlm 成功页 source='vlm' 且无 has_text_layer；失败页带 error；"
                 "越界页为 {page, error:'page_out_of_range'}；"
                 "quality = chars<40 -> 'suspect' 否则 'ok'",
        "notes": "list[{page, note}]：no_text_layer / vlm_unavailable_or_failed / "
                 "render_failed_vlm_skipped（page/vlm）",
        "query": "str：原样回显的搜索词（search）",
        "scanned_pages": "int：实际扫描页数（search）",
        "hits": "list[{page, snippet, offset}]；offset 是压白文本里的下标（search）",
        "truncated": "bool：命中数超过 limit（search）",
    },
    tags=("pdf", "read"),
)
def pdf_read(ctx, params):
    mode = _pdf_read_mode(params)
    if mode == "page":
        _reject_mode_params(params, _PDF_READ_SEARCH_ONLY, mode)
        if params.get("pages") is None:
            raise BcaError("缺少必填参数: pages（mode=page 需要 1-based 页码列表）")
        payload = _pdf_read_page_impl(ctx, params)
    elif mode == "search":
        _reject_mode_params(params, _PDF_READ_PAGE_ONLY, mode)
        if params.get("query") is None:
            raise BcaError("mode=search 必须给 query（搜索词）")
        payload = _pdf_read_search_impl(ctx, params)
    else:
        _reject_mode_params(params, _PDF_READ_VLM_REJECT, mode)
        if params.get("pages") is None:
            raise BcaError("缺少必填参数: pages（mode=vlm 需要 1-based 页码列表）")
        payload = _pdf_read_vlm_impl(ctx, params)
    payload["mode"] = mode
    return payload
