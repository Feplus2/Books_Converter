"""BCA 可读性巡检层（只读）：像人一样读产物，抓判卷器（exam）覆盖不到的问题。

第四场能力层交付；第 5 场工具治理后 5 个只读工具合并为 1 个
readability_scan(checks=[...])（单项底层实现函数保留，能力不丢）：
defend 用户验收暴露的 4 类问题（前言边界吞章 / running head 混入 /
注文黏连 / 引号方向）都是"判卷器全绿但人读 20 页就能看出"的缺陷，本模块把这类
"读起来是否像一本正常的书"的巡检固化成 5 项 check：

- running_head_scan：双信号找运行头/页码泄漏——(a) Stage1 header/footer/page_number
  文本 ↔ 同页 Popo 非标题块近似匹配（high）；(b) 多页页顶重复短串（medium）；
- chapter_boundary_audit：front/back matter 边界 ↔ Popo 标题 + toc_entries 比对，
  找"前言/后记页码范围吞掉章标题"与"目录章条目对应标题落在正文起点之前"矛盾；
- note_block_scan：连续编号短块（N./[N]/①-⑳/a)）且编号 1..k 连续、≥3 连 →
  注文候选；已有 type=page_footnote 的连续块记 info（渲染层 P5 已管），text 型记
  candidate（defend p21 26 条注文正是这种）；
- quote_scan：EPUB/md/tex（默认）+ 可选 PDF，检查同侧弯引号（两边都是 U+201D）、
  U+201C/U+201D 数量失衡、直/弯混用（EPUB 只报 info，按 DoD 可接受）、
  TeX 裸 ASCII 双引号（xelatex 会渲染成右引号）；
- readability_sample：按标题边界抽读 ≤20 页，每页 title/首末正文段/flags digest +
  可疑清单。

纪律（docs/BCA-工具台-v0.md §9.2）：
- 只读、确定性、输出小（列表 cap + 总数），每条候选带 page/block_id/文件/行号/snippet；
- 失败方向 = 少报：拿不准不报（近似阈值保守）；跨格式比对是近似匹配不做排版裁决；
- 可预期失败抛 BcaError（registry 统一包成 ok=false），绝不猜。

口径对齐：
- 文本归一 = pdf_tools.squash_fold（压白 + ASCII 折叠），与既有 read/epub 工具一致；
- 正文范围 _body_range 与 stage3_epub._body_range 完全同口径（本地实现，只在
  toc_source=outline 时惰性 import stage2_common._GENERIC_OUTLINE_RE，避免把渲染层
  重量级依赖带进只读巡检）。
"""

from __future__ import annotations

import difflib
import html
import re
import zipfile
from collections import defaultdict
from pathlib import Path

from .context import BcaError
from .pdf_tools import (
    open_pdf,
    optional_int,
    optional_int_list,
    optional_str,
    optional_str_list,
    squash_fold,
)
from .registry import tool

# ---------------------------------------------------------------------------
# 常量（失败的容差都往"少报"方向调）
# ---------------------------------------------------------------------------

SNIPPET_CHARS = 120
MAX_LIST_DEFAULT = 40
MAX_SAMPLE_PAGES = 20
MAX_RANGE_PAGES = 60

#: stage1 里代表"页面装饰/运行头"的块类型
_HEADER_TYPES = ("header", "footer", "page_number")
#: popo 里不是正文/注文的块类型（不作为运行头泄漏目标）
_NON_LEAK_TARGETS = ("header", "footer", "page_number", "title", "image")
#: 近似匹配阈值：Stage1 运行头 vs 同页 popo 块（运行头句式模板相近，
#: 0.95 才报，避免 "RUNNING HEAD X" 误配 "RUNNING HEAD Y" 这类模板串）
HEADER_FUZZY_MIN = 0.95
#: 标题 vs 目录条目的模糊匹配阈值（章节标题常有冒号/副题差异）
FUZZY_MIN = 0.85
#: 页顶判定：popo bbox y0（归一化 0..1）
PAGE_TOP_Y = 0.2
#: 多页页顶重复短串：文本字数上限 / 最少页数
REPEAT_TEXT_MAX = 60
REPEAT_MIN_PAGES = 3
#: 注文连续块：最少连数 / 单条字符上限
NOTE_MIN_RUN = 3
NOTE_ITEM_MAX = 1200
#: 引号巡检：弯引号失衡的保守阈值（差值达到才报）
CURLY_IMBALANCE_MIN = 5
#: 正文标题匹配：归一后最少字数才做包含匹配
TITLE_MATCH_MIN = 4

_WS_RE = re.compile(r"\s+")
_TAG_RE = re.compile(r"<[^>]+>")
_SCRIPT_STYLE_RE = re.compile(r"<(script|style)\b[^>]*>.*?</\1\s*>", re.S | re.I)
_TEX_COMMENT_RE = re.compile(r"(?<!\\)%.*$")
_TEX_BARE_DQUOTE_RE = re.compile(r'(?<!\\)"')
#: 同侧弯引号：开引位置被 U+201D 占用，且闭合也是 U+201D
_SAME_SIDE_CURLY_RE = re.compile("\u201D[^\u201C\u201D]{1,120}\u201D")
_EPUB_BLOCK_RE = re.compile(
    r"<(p|h[1-6]|li|blockquote|td|th)\b[^>]*>(.*?)</\1\s*>", re.S | re.I)
_XHTML_SUFFIXES = (".xhtml", ".html", ".htm")

#: 注文编号形状（从块首提取编号）
_NOTE_PATTERNS = (
    ("bracket", re.compile(r"^\s*\[(\d{1,3})\]\s*")),
    ("number", re.compile(r"^\s*(\d{1,3})[.、．)]\s+")),
    ("circled", re.compile(r"^\s*([①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳])\s*")),
    ("alpha", re.compile(r"^\s*([a-z])[.)]\s+")),
)
#: page_footnote 块常见"编号+空格"写法（无点号，如 '1 The candidacy...'）
_FOOTNOTE_NUMBER_RE = re.compile(r"^\s*(\d{1,3})\s+\S")
_CIRCLED = "①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳"

_PAGE_NUMBER_RE = re.compile(r"^[0-9]{1,4}$")
_ROMAN_RE = re.compile(r"^[ivxlcdm]+$", re.I)

_MATCH_RANK = {"equal": 0, "edge": 1, "fuzzy": 2}

#: 标题文本匹配的分数（越大越好）
_TITLE_EXACT = 3
_TITLE_CONTAIN = 2
_TITLE_FUZZY = 1

_RUNNING_HEAD_NOTE = (
    "信号 (a)：Stage1 header/footer/page_number 文本与同页 popo 非标题块压白后"
    "相等/首尾包含（短边≥5 字）/difflib≥0.85（两边≥8 字）→ high；"
    "信号 (b)：≥3 个不同页面的页顶（bbox y0≤0.2）重复短串（≤60 字、非 title）"
    "→ medium；已被 (a) 覆盖的块不再重复计入 (b)。候选只报可疑，不动任何文件。"
)
_BOUNDARY_NOTE = (
    "body_start/body_end 与 stage3_epub._body_range 同口径（front_matter.page_end+1 ~ "
    "back_matter.page_start-1；toc_source=outline 时按泛名条目最小页码回收）。"
    "front/back matter keep 条目页码范围里出现 level>0 的 popo title 且归一匹配到"
    "带页码的 toc 章节条目（且不是该 matter 自己的标题）→ 吞章候选；"
    "另查 toc 章节条目有 page 但匹配 title 落在 body_start 之前 → 边界矛盾。"
)
_NOTE_NOTE = (
    "连续注文样块：块首编号形状 N. / [N] / ①-⑳ / a) 且编号逐个 +1、≥3 连；"
    "type=all(page_footnote) 的连续块记为 info（渲染层 P5 已处理），含 text 型块"
    "记 candidate（Stage1 把页脚注标成 text，Stage2 未识别）。只报候选，不改块。"
)
_QUOTE_NOTE = (
    "检查口径（近似的显示层巡检，只报高置信模式）：同侧弯引号 = 开引位置被 "
    "U+201D 占用且闭合也是 U+201D；弯引号失衡 = 文件中 U+201C/U+201D 数量差 ≥5；"
    "直/弯混用 = 同一文件同时出现 ASCII 双引号与弯引号（EPUB 只记 info，按 DoD "
    "可接受）；TeX 裸 ASCII 双引号 = 去注释后含未转义 ASCII \"（xelatex 渲染成 "
    "右引号），逐行给行号+snippet。列表均 cap，总数见 counts。"
)
_READABILITY_NOTE = (
    "抽读 digest：title 块、首/末正文段（截 160 字）、flags（"
    "running_head_like/note_marker/page_number_like/dup_title/short_fragment/"
    "boundary）+ 可疑页清单。flags 是线索不是裁决；失败方向=少报。"
)


# ---------------------------------------------------------------------------
# 通用小工具
# ---------------------------------------------------------------------------

def _clip(text, limit=SNIPPET_CHARS):
    if not isinstance(text, str):
        return ""
    text = _WS_RE.sub(" ", text).strip()
    if len(text) <= limit:
        return text
    return text[:limit] + "…"


def _norm(text):
    """统一匹配口径：压白 + ASCII 折叠（与 pdf_tools.squash_fold 一致）。"""
    return squash_fold(text)


def _core(text):
    """运行头分组键：归一后去掉首尾引号/括号/标点（跨页页眉常带引号变体）。"""
    return _norm(text).strip("\"'“”‘’()[]{}<>,.;:!?…、。，；：！？·-—–_/\\")


def _int_or_none(value):
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def _float_or_none(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _block_page(block):
    if not isinstance(block, dict):
        return None
    return _int_or_none(block.get("page"))


def _stage1_page(item):
    if not isinstance(item, dict):
        return None
    idx = item.get("page_idx")
    if isinstance(idx, bool) or not isinstance(idx, int) or idx < 0:
        return None
    return idx + 1


def _bbox_y0(block):
    """popo 块归一化 bbox 的上沿 y0；不是 0..1 归一坐标就返回 None（不判页顶）。"""
    bbox = block.get("bbox") if isinstance(block, dict) else None
    if not isinstance(bbox, (list, tuple)) or len(bbox) < 2:
        return None
    y0 = _float_or_none(bbox[1])
    if y0 is None or not (0.0 <= y0 <= 1.0):
        return None
    return y0


def _popo_by_page(blocks):
    mapping = defaultdict(list)
    for block in blocks:
        page = _block_page(block)
        if page is not None:
            mapping[page].append(block)
    return mapping


def _int_to_roman(number):
    values = (
        (1000, "m"), (900, "cm"), (500, "d"), (400, "cd"), (100, "c"),
        (90, "xc"), (50, "l"), (40, "xl"), (10, "x"), (9, "ix"), (5, "v"),
        (4, "iv"), (1, "i"),
    )
    out = []
    for value, symbol in values:
        while number >= value:
            out.append(symbol)
            number -= value
    return "".join(out)


_ROMAN_NUMERALS = frozenset(_int_to_roman(i) for i in range(1, 4000))


def _looks_page_number(text):
    """页码形状：1-4 位数字，或 1..3999 的规范罗马数字（小写）。"""
    token = (text or "").strip()
    if not token or len(token) > 8:
        return False
    token = token.strip("·•-—–_[]()（）").strip()
    if not token:
        return False
    if _PAGE_NUMBER_RE.match(token):
        return True
    roman = token.lower()
    return len(roman) <= 7 and bool(_ROMAN_RE.match(roman)) and roman in _ROMAN_NUMERALS


def _display(content):
    """去 HTML 标签/实体后的可读文本（保留单空格）。"""
    if not isinstance(content, str):
        return ""
    text = _SCRIPT_STYLE_RE.sub(" ", content)
    text = _TAG_RE.sub(" ", text)
    text = html.unescape(text)
    return _WS_RE.sub(" ", text).strip()


def _approx_match(needle, haystack):
    """运行头近似匹配：返回 'equal'/'edge'/'fuzzy'/None（失败方向=少报）。"""
    if not needle or not haystack:
        return None
    if needle == haystack:
        return "equal"
    short, long = (needle, haystack) if len(needle) <= len(haystack) else (haystack, needle)
    if len(short) >= 5 and (long.startswith(short) or long.endswith(short)):
        return "edge"
    if len(needle) >= 8 and len(haystack) >= 8:
        matcher = difflib.SequenceMatcher(None, needle, haystack)
        if (matcher.real_quick_ratio() >= HEADER_FUZZY_MIN
                and matcher.ratio() >= HEADER_FUZZY_MIN):
            return "fuzzy"
    return None


def _matter_entries(structure, key):
    """解析 front_matter/back_matter 条目（带页码范围的才收）。"""
    entries = structure.get(key) if isinstance(structure, dict) else None
    if not isinstance(entries, list):
        return []
    out = []
    for index, entry in enumerate(entries):
        if not isinstance(entry, dict):
            continue
        start = _int_or_none(entry.get("page_start"))
        end = _int_or_none(entry.get("page_end"))
        if start is None or end is None or start < 1 or end < start:
            continue
        label = entry.get("label")
        out.append({
            "index": index,
            "type": entry.get("type"),
            "label": label if isinstance(label, str) else "",
            "page_start": start,
            "page_end": end,
            "keep": entry.get("keep", True) is not False,
            "scope": key,
        })
    return out


def _matter_of_page(structure, page):
    for key in ("front_matter", "back_matter"):
        for item in _matter_entries(structure, key):
            if item["page_start"] <= page <= item["page_end"]:
                return item
    return None


def _toc_pages(structure):
    """目录页集合：front_matter 里 type=toc/contents（或 label 含 contents）的页范围。

    目录页上也会出现章节标题文本（目录条目），不能把"标题 vs 目录条目"算成标题重复。
    """
    pages = set()
    if not isinstance(structure, dict):
        return pages
    for entry in structure.get("front_matter") or []:
        if not isinstance(entry, dict):
            continue
        label = entry.get("label") if isinstance(entry.get("label"), str) else ""
        entry_type = entry.get("type") if isinstance(entry.get("type"), str) else ""
        if entry_type.lower() not in ("toc", "contents") and "contents" not in label.lower():
            continue
        start = _int_or_none(entry.get("page_start"))
        end = _int_or_none(entry.get("page_end"))
        if start is None or end is None:
            continue
        pages.update(range(start, end + 1))
    return pages


def _popo_page_bounds(blocks):
    pages = [p for p in (_block_page(block) for block in blocks) if p is not None]
    if not pages:
        return 0, 0
    return min(pages), max(pages)


def _total_pages(ctx):
    """总页数：优先真值 PDF 页数（配了才开），否则 popo 块最大页。"""
    max_page = _popo_page_bounds(ctx.popo_blocks)[1]
    pdf = ctx.pdf_path
    if pdf is not None and Path(pdf).is_file():
        try:
            doc = open_pdf(pdf)
            try:
                count = doc.page_count
            finally:
                doc.close()
            if count >= max_page:
                return count
        except BcaError:
            pass
    return max_page


def _body_range(structure, total_pages):
    """正文页码范围：front_matter 之后 ~ back_matter 之前。

    与 stage3_epub._body_range 完全同口径（含 toc_source=outline 时按泛名条目
    最小页码回收 body_start）；同步维护，tests 里有 parity 回归。
    """
    start = 1
    for fm in structure.get("front_matter") or []:
        if not isinstance(fm, dict):
            continue
        try:
            start = max(start, int(fm.get("page_end", 0)) + 1)
        except (TypeError, ValueError):
            pass
    if structure.get("toc_source") == "outline":
        try:
            from stage2_common import _GENERIC_OUTLINE_RE  # 与 stage3_epub 同源
        except Exception:  # noqa: BLE001 —— 拿不到就不做 outline 回收（不猜）
            _GENERIC_OUTLINE_RE = None
        if _GENERIC_OUTLINE_RE is not None:
            try:
                outline_pages = [
                    int(entry["page"]) for entry in structure.get("toc_entries", [])
                    if str(entry.get("page") or "").isdigit()
                    and _GENERIC_OUTLINE_RE.match((entry.get("text") or "").strip())
                ]
            except (TypeError, ValueError, KeyError):
                outline_pages = []
            if outline_pages:
                start = min(start, min(outline_pages))
    end = total_pages
    for bm in structure.get("back_matter") or []:
        if not isinstance(bm, dict):
            continue
        try:
            page_start = int(bm.get("page_start", 0))
        except (TypeError, ValueError):
            continue
        if page_start > 0:
            end = min(end, page_start - 1)
    return start, max(end, start)


# ---------------------------------------------------------------------------
# 运行头证据（running_head_scan 与 readability_sample 共用）
# ---------------------------------------------------------------------------

def _stage1_header_leaks(ctx):
    """信号 (a)：Stage1 运行头/页码文本 ↔ 同页 popo 非标题块近似匹配。

    返回 leaks 列表（按页码/块 id 稳定排序）。stage1 不存在时抛 BcaError。
    """
    stage1 = ctx.discover_stage1()
    content_list = stage1.get("content_list") or []
    popo_by_page = _popo_by_page(ctx.popo_blocks)
    leaks = []
    seen = set()
    for index, item in enumerate(content_list):
        if not isinstance(item, dict):
            continue
        stage1_type = item.get("type")
        if stage1_type not in _HEADER_TYPES:
            continue
        raw = item.get("text")
        page = _stage1_page(item)
        needle = _norm(raw)
        if page is None or len(needle) < 2:
            continue
        best = None
        for block in popo_by_page.get(page, ()):
            block_type = block.get("type")
            if block_type in _NON_LEAK_TARGETS:
                continue
            content = block.get("content")
            display = _display(content)
            haystack = _norm(display)
            how = _approx_match(needle, haystack)
            if not how:
                continue
            # 非相等匹配时只接受短块（长正文段落里的偶然包含不算运行头泄漏）
            if how != "equal" and len(display) > 120:
                continue
            if best is None or _MATCH_RANK[how] < _MATCH_RANK[best["how"]]:
                best = {
                    "stage1_index": index,
                    "stage1_type": stage1_type,
                    "stage1_text": _clip(raw, 120),
                    "block": block,
                    "display": display,
                    "how": how,
                }
        if best is None:
            continue
        block_id = best["block"].get("id")
        if block_id in seen:  # 同一块只报一次（多个 stage1 命中时取最强证据）
            continue
        seen.add(block_id)
        page_number_mode = (
            stage1_type == "page_number"
            or _looks_page_number(best["display"])
        )
        y0 = _bbox_y0(best["block"])
        leaks.append({
            "check": "page_number_leak" if page_number_mode else "header_leak",
            "page": page,
            "block_id": block_id,
            "type": best["block"].get("type"),
            "snippet": _clip(best["display"], 120),
            "confidence": "high",
            "stage1_type": stage1_type,
            "stage1_text": best["stage1_text"],
            "occurrences": 1,
            "bbox_y0": round(y0, 3) if y0 is not None else None,
            "reason": "Stage1 {} ↔ 同页 popo {} id={}（{}）：疑似运行头/页码泄漏".format(
                stage1_type, best["block"].get("type"), block_id, best["how"]),
        })
    leaks.sort(key=lambda item: (item["page"], -1 if item["block_id"] is None
                                 else item["block_id"]))
    return leaks


def _repeated_top_texts(ctx, covered_ids=None):
    """信号 (b)：多页页顶重复短串（≤60 字、非 title）→ medium 运行头候选。

    covered_ids：信号 (a) 已覆盖的块 id 集合；整组都被覆盖则不再重复报。
    """
    covered = set(covered_ids or ())
    groups = []  # [{"core": str, "blocks": [block, ...]}]
    for block in ctx.popo_blocks:
        if not isinstance(block, dict) or block.get("type") == "title":
            continue
        content = block.get("content")
        if not isinstance(content, str):
            continue
        display = _display(content)
        if not display or len(display) > REPEAT_TEXT_MAX:
            continue
        core = _core(display)
        if len(core) < 3:
            continue
        y0 = _bbox_y0(block)
        if y0 is None or y0 > PAGE_TOP_Y:  # 只认页顶短串（失败方向=少报）
            continue
        page = _block_page(block)
        if page is None:
            continue
        placed = None
        for group in groups:
            if _same_core(core, group["core"]):
                placed = group
                break
        if placed is None:
            groups.append({"core": core, "blocks": [block]})
        else:
            placed["blocks"].append(block)
    candidates = []
    for group in groups:
        blocks = group["blocks"]
        pages = []
        for block in blocks:
            page = _block_page(block)
            if page is not None and page not in pages:
                pages.append(page)
        if len(pages) < REPEAT_MIN_PAGES:
            continue
        candidate_ids = [block.get("id") for block in blocks]
        if all(block_id in covered for block_id in candidate_ids):
            continue  # 信号 (a) 已高置信覆盖，不在 (b) 重复报
        first = blocks[0]
        candidates.append({
            "check": "repeated_header_text",
            "page": _block_page(first),
            "block_id": first.get("id"),
            "type": first.get("type"),
            "snippet": _clip(_display(first.get("content")), 160),
            "confidence": "medium",
            "stage1_type": "",
            "stage1_text": "",
            "occurrences": len(blocks),
            "pages": pages[:10],
            "block_ids": candidate_ids[:20],
            "bbox_y0": round(_bbox_y0(first), 3) if _bbox_y0(first) is not None else None,
            "reason": "同一短串在 {} 个不同页面的页顶重复出现（{}）".format(
                len(pages), "、".join("p{}".format(p) for p in pages[:10])),
        })
    candidates.sort(key=lambda item: (item["page"] or 0, item.get("block_id") or 0))
    return candidates


def _same_core(left, right):
    if left == right:
        return True
    if len(left) < 6 or len(right) < 6:
        return False
    if abs(len(left) - len(right)) > max(2, len(left) // 5):
        return False
    matcher = difflib.SequenceMatcher(None, left, right)
    # 0.95：OCR 变体（SOC1ETY/SOCIETY）可并组，"HEAD X"/"HEAD Y" 这类模板串不并
    return (matcher.real_quick_ratio() >= 0.95 and matcher.ratio() >= 0.95)


# ---------------------------------------------------------------------------
# 边界审计证据（chapter_boundary_audit 与 readability_sample 共用）
# ---------------------------------------------------------------------------

def _title_match_score(title_norm, entry_norm):
    """标题 vs 目录条目归一文本的匹配分：精确 3 / 首尾包含 2 / 模糊 1。"""
    if not title_norm or not entry_norm:
        return 0
    if title_norm == entry_norm:
        return _TITLE_EXACT
    short, long = (
        (title_norm, entry_norm) if len(title_norm) <= len(entry_norm)
        else (entry_norm, title_norm)
    )
    if len(short) >= TITLE_MATCH_MIN and (long.startswith(short) or long.endswith(short)):
        return _TITLE_CONTAIN
    if len(title_norm) >= 6 and len(entry_norm) >= 6:
        matcher = difflib.SequenceMatcher(None, title_norm, entry_norm)
        if matcher.real_quick_ratio() >= FUZZY_MIN and matcher.ratio() >= FUZZY_MIN:
            return _TITLE_FUZZY
    return 0


def _match_toc_entry(title_text, toc_entries):
    """给标题文本找最匹配的 toc_entries 条目；返回 {index,text,page,level,score} 或 None。"""
    title_norm = _norm(title_text)
    if len(title_norm) < 3:
        return None
    best = None
    for index, entry in enumerate(toc_entries):
        if not isinstance(entry, dict):
            continue
        raw = entry.get("text")
        if not isinstance(raw, str):
            continue
        score = _title_match_score(title_norm, _norm(raw))
        if not score:
            continue
        if best is None or score > best["score"]:
            page = _int_or_none(entry.get("page"))
            level = _int_or_none(entry.get("level"))
            best = {
                "index": index,
                "text": _clip(raw, 160),
                "page": page,
                "level": level,
                "score": score,
            }
    if best is None:
        return None
    del best["score"]
    return best


def _same_label(title_text, label):
    """标题是否就是该 front/back matter 条目自己的标题（该场景不是吞章）。"""
    title_norm = _norm(title_text)
    label_norm = _norm(label)
    if not title_norm or not label_norm:
        return False
    if title_norm == label_norm:
        return True
    short, long = (
        (title_norm, label_norm) if len(title_norm) <= len(label_norm)
        else (label_norm, title_norm)
    )
    return len(short) >= 6 and short in long


def _boundary_audit(ctx, max_candidates=MAX_LIST_DEFAULT):
    """chapter_boundary_audit 的核心：返回 body 范围 + 吞章/边界矛盾候选。"""
    structure = ctx.structure
    blocks = ctx.popo_blocks
    total_pages = _total_pages(ctx)
    body_start, body_end = _body_range(structure, total_pages)
    toc_entries = structure.get("toc_entries")
    if not isinstance(toc_entries, list):
        toc_entries = []

    title_blocks = []
    for block in blocks:
        if not isinstance(block, dict) or block.get("type") != "title":
            continue
        level = _int_or_none(block.get("level"))
        page = _block_page(block)
        if level is None or level <= 0 or page is None:
            continue
        title_blocks.append(block)

    candidates = []
    seen_title_ids = set()
    # 1) front/back matter keep 条目页码范围里出现目录章节标题 → 吞章
    for key in ("front_matter", "back_matter"):
        check = "front_matter_swallow" if key == "front_matter" else "back_matter_swallow"
        for item in _matter_entries(structure, key):
            if not item["keep"]:
                continue
            for block in title_blocks:
                page = _block_page(block)
                if page < item["page_start"] or page > item["page_end"]:
                    continue
                title_text = block.get("content") if isinstance(
                    block.get("content"), str) else ""
                matched = _match_toc_entry(title_text, toc_entries)
                if matched is None or matched["page"] is None:
                    continue  # 目录条目无页码 = 前页条目，不是被吞的章
                if _same_label(title_text, item["label"]):
                    continue  # 该 matter 自己的标题，正常
                block_id = block.get("id")
                if check == "front_matter_swallow":
                    verdict = (
                        "该标题应属于正文（body_start={}），却落在前言页码范围里 → "
                        "疑似前言边界吞章".format(body_start)
                    )
                else:
                    verdict = (
                        "该标题属于更靠后的后记/索引（或正文），却被本后记页码范围覆盖 → "
                        "疑似后记边界错位".format()
                    )
                candidates.append({
                    "check": check,
                    "front_matter_index": item["index"] if key == "front_matter" else None,
                    "back_matter_index": item["index"] if key == "back_matter" else None,
                    "label": item["label"],
                    "page_start": item["page_start"],
                    "page_end": item["page_end"],
                    "title_page": page,
                    "title_block_id": block_id,
                    "title_text": _clip(title_text, 160),
                    "matched_toc": matched,
                    "evidence": (
                        "{}[{}] '{}'（keep）页码范围 p{}-p{} 内含 level>0 标题块 "
                        "id={}（p{}）；该标题匹配 toc_entries[{}] '{}'（page={}）；{}".format(
                            key, item["index"], item["label"], item["page_start"],
                            item["page_end"], block_id, page, matched["index"],
                            matched["text"], matched["page"], verdict)
                    ),
                })
                seen_title_ids.add(block_id)

    # 2) toc 章节条目有 page，但匹配的 title 落在 body_start 之前 → 边界矛盾
    for index, entry in enumerate(toc_entries):
        if not isinstance(entry, dict):
            continue
        toc_page = _int_or_none(entry.get("page"))
        if toc_page is None:
            continue
        level = _int_or_none(entry.get("level"))
        if level is not None and level <= 0:
            continue
        text = entry.get("text")
        if not isinstance(text, str):
            continue
        entry_norm = _norm(text)
        if len(entry_norm) < 3:
            continue
        best = None
        for block in title_blocks:
            page = _block_page(block)
            if page is None or page >= body_start:
                continue
            score = _title_match_score(_norm(block.get("content")), entry_norm)
            if not score:
                continue
            if best is None or score > best[0]:
                best = (score, block)
        if best is None:
            continue
        block = best[1]
        block_id = block.get("id")
        if block_id in seen_title_ids:
            continue  # 同一标题已在吞章候选里报过，不重复列
        page = _block_page(block)
        matter = _matter_of_page(structure, page)
        candidates.append({
            "check": "toc_title_before_body",
            "front_matter_index": matter["index"] if matter and matter["scope"] == "front_matter" else None,
            "back_matter_index": matter["index"] if matter and matter["scope"] == "back_matter" else None,
            "label": matter["label"] if matter else None,
            "page_start": matter["page_start"] if matter else None,
            "page_end": matter["page_end"] if matter else None,
            "title_page": page,
            "title_block_id": block_id,
            "title_text": _clip(block.get("content"), 160),
            "matched_toc": {
                "index": index,
                "text": _clip(text, 160),
                "page": toc_page,
                "level": level,
            },
            "evidence": (
                "toc_entries[{}] '{}' 有 page={}，但匹配的 level>0 标题块 id={}"
                " 落在 p{}（body_start={} 之前）→ 目录/边界矛盾".format(
                    index, _clip(text, 160), toc_page, block_id, page, body_start)
            ),
        })

    counts = {}
    for candidate in candidates:
        counts[candidate["check"]] = counts.get(candidate["check"], 0) + 1
    return {
        "body_start": body_start,
        "body_end": body_end,
        "total_pages": total_pages,
        "candidates": candidates[:max_candidates],
        "counts": counts,
        "total": len(candidates),
    }


# ---------------------------------------------------------------------------
# 注文编号形状（note_block_scan 与 readability_sample 共用）
# ---------------------------------------------------------------------------

def _note_marker(content, block_type):
    """块首注文编号：返回 (kind, key) 或 None；key 是可比较的整数。"""
    text = _display(content)
    if not text:
        return None
    for kind, pattern in _NOTE_PATTERNS:
        match = pattern.match(text)
        if not match:
            continue
        token = match.group(1)
        if kind == "number":
            return kind, int(token)
        if kind == "bracket":
            return kind, int(token)
        if kind == "alpha":
            return kind, ord(token)
        return kind, _CIRCLED.index(token) + 1
    if block_type == "page_footnote":
        match = _FOOTNOTE_NUMBER_RE.match(text)
        if match:
            return "number", int(match.group(1))
    return None


def _note_shape_of_block(block):
    if not isinstance(block, dict):
        return None
    content = block.get("content")
    if not isinstance(content, str):
        return None
    display = _display(content)
    if not display or len(display) > NOTE_ITEM_MAX:
        return None
    return _note_marker(content, block.get("type"))


def _note_runs(blocks):
    """扫连续编号注文样块，返回 runs（编号逐个 +1、≥NOTE_MIN_RUN 连）。"""
    runs = []
    current = []

    def flush():
        if len(current) >= NOTE_MIN_RUN:
            runs.append(list(current))
        current.clear()

    for block in blocks:
        if not isinstance(block, dict):
            flush()
            continue
        shape = _note_shape_of_block(block)
        if shape is None:
            flush()
            continue
        kind, key = shape
        page = _block_page(block)
        if current:
            prev_kind, prev_key = current[-1]["kind"], current[-1]["key"]
            prev_page = _block_page(current[-1]["block"])
            same_page_or_next = (
                page is not None and prev_page is not None
                and 0 <= page - prev_page <= 1
            )
            if kind == prev_kind and key == prev_key + 1 and same_page_or_next:
                current.append({"kind": kind, "key": key, "block": block})
                continue
            flush()
        current.append({"kind": kind, "key": key, "block": block})
    flush()
    return runs


# ---------------------------------------------------------------------------
# 引号巡检（quote_scan）
# ---------------------------------------------------------------------------

def _locate_newest(directory, suffix):
    files = [path for path in Path(directory).glob("*" + suffix) if path.is_file()]
    if not files:
        return None
    return max(files, key=lambda path: (path.stat().st_mtime, path.name)).resolve()


def _locate_epub(ctx):
    directory = ctx.workdir / "epub"
    if not directory.is_dir():
        raise BcaError("找不到 EPUB 目录: {}".format(directory))
    found = _locate_newest(directory, ".epub")
    if found is None:
        raise BcaError("EPUB 目录下没有 .epub: {}".format(directory))
    return found


def _locate_md(ctx):
    directory = ctx.workdir / "md"
    if not directory.is_dir():
        raise BcaError("找不到 md 目录: {}".format(directory))
    found = _locate_newest(directory, ".md")
    if found is not None:
        return found
    bundles = sorted(path for path in directory.iterdir()
                     if path.is_dir() and path.name.endswith("_md")
                     and (path / "index.md").is_file())
    if bundles:
        return (bundles[0] / "index.md").resolve()
    raise BcaError("md 目录下找不到 *.md 或 <stem>_md/index.md: {}".format(directory))


def _locate_tex(ctx):
    directory = ctx.workdir / "tex"
    if not directory.is_dir():
        raise BcaError("找不到 tex 目录: {}".format(directory))
    found = _locate_newest(directory, ".tex")
    if found is None:
        raise BcaError("tex 目录下没有 .tex: {}".format(directory))
    return found


def _resolve_input_path(ctx, raw):
    """解析显式文件路径：依次试 绝对/cwd/workdir/run_dir。"""
    path = Path(raw)
    candidates = [path] if path.is_absolute() else [
        Path.cwd() / path, ctx.workdir / path, ctx.run_dir / path]
    for candidate in candidates:
        if candidate.is_file():
            return candidate.resolve()
    raise BcaError("文件不存在: {}（已试 {}）".format(
        raw, ", ".join(str(candidate) for candidate in candidates)))


def _rel_path(ctx, name):
    """证据里的文件定位尽量用相对 workdir 的短路径（读起来小、可定位）。"""
    try:
        return str(Path(name).resolve().relative_to(ctx.workdir))
    except (ValueError, OSError):
        return str(name)


def _epub_segments(path):
    """读 EPUB 正文 xhtml，按块级标签切成 (file, line, text) 片段（nav 不参与引号巡检）。"""
    try:
        with zipfile.ZipFile(str(path)) as archive:
            names = [name for name in archive.namelist()
                     if name.lower().endswith(_XHTML_SUFFIXES)]
            if not names:
                raise BcaError("EPUB 里找不到 xhtml: {}".format(path))
            raws = {name: archive.read(name).decode("utf-8", errors="replace")
                    for name in names}
    except zipfile.BadZipFile as exc:
        raise BcaError("EPUB 解包失败 {}: {}".format(path, exc))
    except OSError as exc:
        raise BcaError("读取 EPUB 失败 {}: {}".format(path, exc))
    segments = []
    for name in sorted(raws):
        if "nav" in name.lower():
            continue
        raw = raws[name]
        for match in _EPUB_BLOCK_RE.finditer(raw):
            text = _display(match.group(2))
            if not text:
                continue
            line = raw.count("\n", 0, match.start()) + 1
            segments.append((name, line, text))
    return segments


def _md_segments(path):
    try:
        if path.is_dir():
            files = [path / "index.md"]
            files += [item for item in sorted(path.rglob("*.md"))
                      if item != path / "index.md" and item.is_file()]
            text = "\n".join(item.read_text(encoding="utf-8") for item in files
                             if item.is_file())
            file_label = str(path / "index.md")
        else:
            text = path.read_text(encoding="utf-8")
            file_label = str(path)
    except (OSError, UnicodeDecodeError) as exc:
        raise BcaError("读取 md 失败 {}: {}".format(path, exc))
    return [(file_label, index, line) for index, line in
            enumerate(text.splitlines(), start=1)]


def _tex_segments(path):
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise BcaError("读取 tex 失败 {}: {}".format(path, exc))
    segments = []
    for index, line in enumerate(text.splitlines(), start=1):
        segments.append((str(path), index, _TEX_COMMENT_RE.sub("", line)))
    return segments


def _pdf_segments(pdf_path):
    """读 PDF 文字层：返回 (segments, page_count)；segments=(file, page, line, text)。"""
    doc = open_pdf(pdf_path)
    segments = []
    try:
        page_count = doc.page_count
        for page_index in range(page_count):
            text = doc[page_index].get_text("text") or ""
            for line_index, line in enumerate(text.splitlines(), start=1):
                segments.append((str(pdf_path), page_index + 1, line_index, line))
    finally:
        doc.close()
    return segments, page_count


def _quote_counts(texts):
    ascii_quotes = open_curly = close_curly = 0
    for text in texts:
        ascii_quotes += text.count('"')
        open_curly += text.count("\u201C")
        close_curly += text.count("\u201D")
    return {
        "ascii_dquote": ascii_quotes,
        "u201c": open_curly,
        "u201d": close_curly,
    }


def _scan_quotes(ctx, fmt, path, max_items):
    """单格式引号巡检；返回 (candidates, infos, counts, files)。

    files = 参与巡检的文件数（EPUB 为正文 xhtml 数，md/tex 为 1）；
    文档级检查（弯引号失衡/直弯混用）对 md/tex 按单文件、对 EPUB 按整本统计
    （逐 xhtml 统计会把同一本书拆成 17 份噪声；EPUB 直弯混用按 DoD 只记 info）。
    """
    if fmt == "epub":
        raw_segments = _epub_segments(path)
        segments = [(name, line, None, text) for name, line, text in raw_segments]
        file_total = len({name for name, _line, _text in raw_segments})
    elif fmt == "md":
        raw_segments = _md_segments(path)
        segments = [(_rel_path(ctx, name), line, None, text)
                    for name, line, text in raw_segments]
        file_total = len({name for name, _line, _text in raw_segments})
    elif fmt == "tex":
        raw_segments = _tex_segments(path)
        segments = [(_rel_path(ctx, name), line, None, text)
                    for name, line, text in raw_segments]
        file_total = 1
    else:  # pragma: no cover —— 由调用方保证
        raise BcaError("未知格式: {}".format(fmt))

    candidates = []
    infos = []
    counts = {"same_side_quote": 0, "curly_imbalance": 0,
              "straight_curly_mixed": 0, "bare_ascii_dquote": 0}
    doc_counts = {"ascii_dquote": 0, "u201c": 0, "u201d": 0}

    for name, line, page, text in segments:
        for match in _SAME_SIDE_CURLY_RE.finditer(text):
            counts["same_side_quote"] += 1
            if len(candidates) < max_items:
                candidates.append({
                    "check": "same_side_quote",
                    "format": fmt,
                    "file": name,
                    "page": page,
                    "line": line,
                    "snippet": _clip(text[max(0, match.start() - 20):
                                           match.end() + 20], 160),
                    "confidence": "high",
                    "detail": "开引位置用了 U+201D（右双引号）",
                })
            break  # 同一行只报第一处，控制输出
        doc_counts["ascii_dquote"] += text.count('"')
        doc_counts["u201c"] += text.count("“")
        doc_counts["u201d"] += text.count("”")

    # TeX 裸 ASCII 双引号：逐行（行号+snippet）
    if fmt == "tex":
        for name, line, _page, text in segments:
            bare = _TEX_BARE_DQUOTE_RE.findall(text)
            if not bare:
                continue
            counts["bare_ascii_dquote"] += 1
            if len(candidates) < max_items:
                candidates.append({
                    "check": "bare_ascii_dquote",
                    "format": fmt,
                    "file": name,
                    "page": None,
                    "line": line,
                    "snippet": _clip(text, 120),
                    "confidence": "high",
                    "detail": "未转义 ASCII \" ×{}（xelatex 会渲染成右引号）".format(
                        len(bare)),
                })

    # 文档级：弯引号失衡 / 直弯混用
    total_curly = doc_counts["u201c"] + doc_counts["u201d"]
    doc_key = _rel_path(ctx, path)
    if total_curly and abs(doc_counts["u201c"] - doc_counts["u201d"]) >= CURLY_IMBALANCE_MIN:
        counts["curly_imbalance"] += 1
        candidates.append({
            "check": "curly_imbalance",
            "format": fmt,
            "file": doc_key,
            "page": None,
            "line": None,
            "snippet": "",
            "confidence": "medium",
            "detail": "U+201C={} / U+201D={}（差 {}）".format(
                doc_counts["u201c"], doc_counts["u201d"],
                abs(doc_counts["u201c"] - doc_counts["u201d"])),
        })
    if doc_counts["ascii_dquote"] and total_curly:
        counts["straight_curly_mixed"] += 1
        finding = {
            "check": "straight_curly_mixed",
            "format": fmt,
            "file": doc_key,
            "page": None,
            "line": None,
            "snippet": "",
            "confidence": "low" if fmt == "epub" else "medium",
            "detail": "ASCII \"={} / 弯引号={}（直弯混用{}）".format(
                doc_counts["ascii_dquote"], total_curly,
                "；EPUB 按 DoD 可接受，只记 info" if fmt == "epub" else ""),
        }
        if fmt == "epub":
            infos.append(finding)
        else:
            candidates.append(finding)

    return candidates, infos, counts, file_total


# ---------------------------------------------------------------------------
# 工具 1：running_head_scan
# ---------------------------------------------------------------------------

def _running_head_impl(ctx, params):
    max_candidates = optional_int(params, "max_candidates", 60, minimum=1)
    leaks = _stage1_header_leaks(ctx)
    repeated = _repeated_top_texts(
        ctx, covered_ids={leak["block_id"] for leak in leaks})
    candidates = leaks + repeated
    counts = {}
    for candidate in candidates:
        counts[candidate["check"]] = counts.get(candidate["check"], 0) + 1
    stage1 = ctx.discover_stage1()
    content_list = stage1.get("content_list") or []
    header_blocks = sum(
        1 for item in content_list
        if isinstance(item, dict) and item.get("type") in _HEADER_TYPES
    )
    return {
        "candidates": candidates[:max_candidates],
        "counts": counts,
        "total": len(candidates),
        "truncated": len(candidates) > max_candidates,
        "scope": {
            "book": ctx.book,
            "workdir": str(ctx.workdir),
            "stage1_content_list": stage1.get("content_list_path"),
            "popo_blocks": len(ctx.popo_blocks),
            "stage1_header_blocks": header_blocks,
        },
        "note": _RUNNING_HEAD_NOTE,
    }


# ---------------------------------------------------------------------------
# 工具 2：chapter_boundary_audit
# ---------------------------------------------------------------------------

def _chapter_boundary_impl(ctx, params):
    max_candidates = optional_int(params, "max_candidates", 40, minimum=1)
    audit = _boundary_audit(ctx, max_candidates=max_candidates)
    payload = dict(audit)
    payload["truncated"] = audit["total"] > max_candidates
    payload["note"] = _BOUNDARY_NOTE
    return payload


# ---------------------------------------------------------------------------
# 工具 3：note_block_scan
# ---------------------------------------------------------------------------

def _note_block_impl(ctx, params):
    max_candidates = optional_int(params, "max_candidates", 15, minimum=1)
    structure = ctx.structure
    blocks = ctx.popo_blocks
    runs = _note_runs(blocks)
    candidates = []
    infos = []
    for run in runs:
        run_blocks = [item["block"] for item in run]
        pages = []
        for block in run_blocks:
            page = _block_page(block)
            if page is not None and page not in pages:
                pages.append(page)
        types = [block.get("type") for block in run_blocks]
        all_footnote = all(block_type == "page_footnote" for block_type in types)
        unique_types = sorted({block_type for block_type in types
                               if isinstance(block_type, str)})
        first_page = pages[0] if pages else None
        matter = _matter_of_page(structure, first_page) if first_page else None
        entries = [{
            "page": first_page,
            "pages": pages[:10],
            "block_ids": [block.get("id") for block in run_blocks][:60],
            "ids_total": len(run_blocks),
            "marker_range": [run[0]["key"], run[-1]["key"]],
            "count": len(run_blocks),
            "type": unique_types[0] if len(unique_types) == 1 else "mixed",
            "scope": matter["scope"] if matter else "body",
            "matter_label": matter["label"] if matter else None,
            "is_front_matter": bool(matter and matter["scope"] == "front_matter"),
            "is_back_matter": bool(matter and matter["scope"] == "back_matter"),
            "confidence": "high" if run[0]["key"] == 1 else "medium",
            "snippets": [
                _clip(_display(run_blocks[0].get("content")), 80),
                _clip(_display(run_blocks[-1].get("content")), 80),
            ],
        }]
        if all_footnote:
            for entry in entries:
                entry["check"] = "page_footnote_run"
            infos.extend(entries)
        else:
            for entry in entries:
                entry["check"] = "note_block_run"
            candidates.extend(entries)
    all_entries = candidates + infos
    counts = {}
    for entry in all_entries:
        counts[entry["check"]] = counts.get(entry["check"], 0) + 1
    return {
        "candidates": candidates[:max_candidates],
        "infos": infos[:max_candidates],
        "counts": counts,
        "total": len(all_entries),
        "truncated": len(all_entries) > max_candidates,
        "scope": {
            "book": ctx.book,
            "workdir": str(ctx.workdir),
            "popo_blocks": len(blocks),
        },
        "note": _NOTE_NOTE,
    }


# ---------------------------------------------------------------------------
# 工具 4：quote_scan
# ---------------------------------------------------------------------------

def _quote_impl(ctx, params):
    formats = optional_str_list(params, "formats")
    if formats is None:
        formats = ["epub", "md", "tex"]
    valid = ("epub", "md", "tex")
    ordered = []
    for name in formats:
        if name not in valid:
            raise BcaError("formats 含未知格式 {}；可选: {}".format(
                name, "/".join(valid)))
        if name not in ordered:
            ordered.append(name)
    max_items = optional_int(params, "max_items", 20, minimum=1)
    pdf_raw = optional_str(params, "pdf_path")
    if not ordered and pdf_raw is None:
        raise BcaError(
            "formats 不能是空列表（除非另给 pdf_path 只扫 PDF）；可选: {}".format(
                "/".join(valid)))

    source_candidates = []
    source_infos = []
    counts = {}
    scanned = {}
    usable = 0
    locators = {"epub": _locate_epub, "md": _locate_md, "tex": _locate_tex}
    for fmt in ordered:
        try:
            path = locators[fmt](ctx)
        except BcaError as exc:
            scanned[fmt] = {"path": None, "error": str(exc)}
            continue
        fmt_candidates, fmt_infos, fmt_counts, files = _scan_quotes(
            ctx, fmt, path, max_items)
        scanned[fmt] = {"path": _rel_path(ctx, path), "files": files}
        usable += 1
        source_candidates.append(fmt_candidates)
        source_infos.append(fmt_infos)
        for check, number in fmt_counts.items():
            counts[check] = counts.get(check, 0) + number

    if pdf_raw is not None:
        pdf_path = _resolve_input_path(ctx, pdf_raw)
        pdf_segments, pdf_page_count = _pdf_segments(pdf_path)
        pdf_candidates = []
        pdf_counts = {"same_side_quote": 0, "curly_imbalance": 0,
                      "straight_curly_mixed": 0, "bare_ascii_dquote": 0}
        row = {"ascii_dquote": 0, "u201c": 0, "u201d": 0}
        pdf_label = _rel_path(ctx, pdf_path)
        for _name, page, line, text in pdf_segments:
            for match in _SAME_SIDE_CURLY_RE.finditer(text):
                pdf_counts["same_side_quote"] += 1
                if len(pdf_candidates) < max_items:
                    pdf_candidates.append({
                        "check": "same_side_quote",
                        "format": "pdf",
                        "file": pdf_label,
                        "page": page,
                        "line": line,
                        "snippet": _clip(text[max(0, match.start() - 20):
                                               match.end() + 20], 160),
                        "confidence": "high",
                        "detail": "开引位置用了 U+201D（右双引号）",
                    })
                break
            row["ascii_dquote"] += text.count('"')
            row["u201c"] += text.count("\u201C")
            row["u201d"] += text.count("\u201D")
        if abs(row["u201c"] - row["u201d"]) >= CURLY_IMBALANCE_MIN:
            pdf_counts["curly_imbalance"] += 1
            pdf_candidates.append({
                "check": "curly_imbalance",
                "format": "pdf",
                "file": pdf_label,
                "page": None,
                "line": None,
                "snippet": "",
                "confidence": "medium",
                "detail": "U+201C={} / U+201D={}（差 {}）".format(
                    row["u201c"], row["u201d"], abs(row["u201c"] - row["u201d"])),
            })
        scanned["pdf"] = {"path": pdf_label, "pages": pdf_page_count}
        usable += 1
        source_candidates.insert(0, pdf_candidates)  # 显式要的 PDF 证据优先展示
        for check, number in pdf_counts.items():
            counts[check] = counts.get(check, 0) + number

    if not usable:
        raise BcaError("没有可巡检的产物：{} 都不存在，且未传 pdf_path".format(
            "/".join(ordered)))
    candidates = _round_robin(source_candidates, max_items)
    infos = _round_robin(source_infos, max_items)
    total_found = sum(counts.values())
    return {
        "scanned": scanned,
        "candidates": candidates,
        "infos": infos,
        "counts": counts,
        "truncated": total_found > len(candidates) or sum(
            len(items) for items in source_infos) > len(infos),
        "note": _QUOTE_NOTE,
    }
# 工具 5：readability_sample
# ---------------------------------------------------------------------------

def _round_robin(lists, cap):
    """跨来源轮转取样：每个来源轮流取 1 条，保证每类证据都有代表（确定性）。"""
    out = []
    depth = max((len(items) for items in lists), default=0)
    for index in range(depth):
        for items in lists:
            if index >= len(items):
                continue
            out.append(items[index])
            if len(out) >= cap:
                return out
    return out


def _even_sample(items, count):
    """确定性地从序列里均匀抽 count 个（保持原序）；不足则全取。"""
    items = list(items)
    if len(items) <= count:
        return items
    if count <= 1:
        return [items[0]]
    step = (len(items) - 1) / float(count - 1)
    picked = []
    for index in range(count):
        position = int(round(index * step))
        if position >= len(items):
            position = len(items) - 1
        if not picked or picked[-1] != items[position]:
            picked.append(items[position])
    return picked


def _readability_pages(ctx, params):
    """返回 (pages, source, requested_count, skipped)。"""
    total_pages = _total_pages(ctx)
    max_page = total_pages if total_pages > 0 else 0
    pages = optional_int_list(params, "pages")
    page_start = optional_int(params, "page_start", 0, minimum=0)
    page_end = optional_int(params, "page_end", 0, minimum=0)
    count = optional_int(params, "count", MAX_SAMPLE_PAGES, minimum=1)
    if pages is not None and (page_start or page_end):
        raise BcaError("pages 与 page_start/page_end 不能同时给")
    if pages is not None and not pages:
        raise BcaError("pages 不能是空列表")
    if pages is not None:
        requested = []
        for page in pages:
            if page < 1:
                raise BcaError("pages 里的页码必须 ≥1，收到 {}".format(page))
            if page not in requested:
                requested.append(page)
        pages_final = [page for page in requested
                       if not max_page or page <= max_page]
        if not pages_final:
            raise BcaError("pages 全部越界：总页数 {}，收到 {}".format(
                max_page, requested))
        source = "explicit"
        requested_count = len(requested)
    elif page_start or page_end:
        start = page_start if page_start else 1
        end = page_end if page_end else max_page
        if max_page and start > max_page:
            raise BcaError("page_start 越界：总页数 {}，收到 {}".format(max_page, start))
        if end < start:
            raise BcaError("page_start 不能大于 page_end（{} > {}）".format(start, end))
        if max_page:
            end = min(end, max_page)
        requested = list(range(start, end + 1))
        pages_final = _even_sample(requested, min(count, MAX_RANGE_PAGES))
        source = "page_range"
        requested_count = len(requested)
    else:
        # 默认：按 level>0 标题边界 ±1 页取样（保持页序，取到 count 页为止）
        target = min(count, MAX_SAMPLE_PAGES)
        requested = []
        for block in ctx.popo_blocks:
            if not isinstance(block, dict) or block.get("type") != "title":
                continue
            level = _int_or_none(block.get("level"))
            page = _block_page(block)
            if level is None or level <= 0 or page is None:
                continue
            for candidate_page in (page - 1, page, page + 1):
                if candidate_page < 1:
                    continue
                if max_page and candidate_page > max_page:
                    continue
                if candidate_page in requested:
                    continue
                requested.append(candidate_page)
                if len(requested) >= target:
                    break
            if len(requested) >= target:
                break
        source = "title_boundary"
        pages_final = requested
        requested_count = len(requested)
        if not requested:  # 没有标题块的极端情况：从头均匀抽
            requested = list(range(1, (max_page or 1) + 1))
            pages_final = _even_sample(requested, target)
            requested_count = len(requested)
    skipped = [page for page in requested if max_page and page > max_page]
    return pages_final, source, requested_count, skipped, total_pages


def _readability_flags(blocks, leak_map, repeated_ids, note_ids,
                       page_number_ids, dup_title_ids, swallowed_title_ids):
    flags = []
    if any(block.get("id") in leak_map for block in blocks):
        flags.append("running_head_like")
    elif any(block.get("id") in repeated_ids for block in blocks):
        flags.append("running_head_like")
    if any(block.get("id") in note_ids for block in blocks):
        flags.append("note_marker")
    if any(block.get("id") in page_number_ids for block in blocks):
        flags.append("page_number_like")
    if any(block.get("id") in dup_title_ids for block in blocks):
        flags.append("dup_title")
    if any(block.get("id") in swallowed_title_ids for block in blocks):
        flags.append("boundary")
    for block in blocks:
        if block.get("type") != "text":
            continue
        display = _display(block.get("content"))
        if not display or len(display) > 40:
            continue
        if block.get("id") in note_ids or block.get("id") in page_number_ids:
            continue
        if block.get("id") in leak_map or block.get("id") in repeated_ids:
            continue
        if display[-1] in "。！？.!?…":
            continue
        flags.append("short_fragment")
        break
    return flags


def _readability_sample_impl(ctx, params):
    pages, source, requested_count, skipped, total_pages = _readability_pages(ctx, params)
    structure = ctx.structure
    blocks = ctx.popo_blocks
    blocks_by_page = _popo_by_page(blocks)

    leaks = _stage1_header_leaks(ctx) if _has_stage1(ctx) else []
    leak_map = {leak["block_id"]: leak for leak in leaks}
    repeated = _repeated_top_texts(
        ctx, covered_ids={leak["block_id"] for leak in leaks})
    repeated_ids = set()
    for candidate in repeated:
        repeated_ids.update(candidate.get("block_ids") or [])

    note_ids = set()
    for run in _note_runs(blocks):
        for item in run:
            block_id = item["block"].get("id")
            if block_id is not None:
                note_ids.add(block_id)
    page_number_ids = set()
    for block in blocks:
        if not isinstance(block, dict) or block.get("type") == "title":
            continue
        content = block.get("content")
        if isinstance(content, str) and _looks_page_number(_display(content)):
            page_number_ids.add(block.get("id"))

    title_pages = []
    for block in blocks:
        if not isinstance(block, dict) or block.get("type") != "title":
            continue
        level = _int_or_none(block.get("level"))
        if level is None or level <= 0:
            continue
        page = _block_page(block)
        if page is not None and page not in title_pages:
            title_pages.append(page)

    toc_pages = _toc_pages(structure)
    title_counts = defaultdict(int)
    for block in blocks:
        if not isinstance(block, dict):
            continue
        if _block_page(block) in toc_pages:
            continue  # 目录页上的同名条目不算"标题重复"
        content = block.get("content")
        if isinstance(content, str) and content.strip():
            title_counts[_norm(_display(content))] += 1
    dup_title_ids = set()
    for block in blocks:
        if not isinstance(block, dict) or block.get("type") != "title":
            continue
        level = _int_or_none(block.get("level"))
        if level is None or level <= 0:
            continue
        content = block.get("content")
        if isinstance(content, str) and title_counts.get(_norm(_display(content)), 0) > 1:
            dup_title_ids.add(block.get("id"))

    swallowed_ids = set()
    if structure:
        boundary_audit = _boundary_audit(ctx, max_candidates=10 ** 6)
        for candidate in boundary_audit["candidates"]:
            if candidate.get("check") in ("front_matter_swallow", "back_matter_swallow"):
                swallowed_ids.add(candidate["title_block_id"])

    page_digests = []
    suspicious = []
    flag_counts = {}
    for page in pages:
        page_blocks = blocks_by_page.get(page, [])
        titles = []
        for block in page_blocks:
            if block.get("type") != "title":
                continue
            titles.append({
                "block_id": block.get("id"),
                "text": _clip(_display(block.get("content")), 120),
                "level": block.get("level"),
            })
        body_texts = []
        for block in page_blocks:
            if block.get("type") != "text":
                continue
            block_id = block.get("id")
            if block_id in note_ids or block_id in page_number_ids:
                continue
            if block_id in leak_map or block_id in repeated_ids:
                continue
            display = _display(block.get("content"))
            if display:
                body_texts.append(display)
        first_body = _clip(body_texts[0], 160) if body_texts else ""
        last_body = _clip(body_texts[-1], 160) if body_texts else ""
        flags = _readability_flags(
            page_blocks, leak_map, repeated_ids, note_ids,
            page_number_ids, dup_title_ids, swallowed_ids)
        digest = {
            "page": page,
            "title_blocks": titles[:8],
            "first_body": first_body,
            "last_body": last_body,
            "block_count": len(page_blocks),
            "flags": flags,
        }
        page_digests.append(digest)
        if flags:
            suspicious.append({"page": page, "flags": flags})
            for flag in flags:
                flag_counts[flag] = flag_counts.get(flag, 0) + 1

    return {
        "sample": {
            "pages": pages,
            "count": len(pages),
            "requested_count": requested_count,
            "source": source,
            "skipped": skipped[:10],
        },
        "pages": page_digests,
        "summary": {
            "suspicious_pages": suspicious,
            "suspicious_total": len(suspicious),
            "flag_counts": flag_counts,
            "title_pages_total": len(title_pages),
            "total_pages": total_pages,
        },
        "note": _READABILITY_NOTE,
    }


def _has_stage1(ctx):
    """readability_sample 里 Stage1 可选：没有 Stage1 也不阻塞抽读。"""
    try:
        ctx.discover_stage1()
        return True
    except BcaError:
        return False

# ---------------------------------------------------------------------------
# 工具：readability_scan（checks=[...]；合并 5 个只读巡检工具）
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# 正文结构巡检（2026-10-31 开发者验收发现：独立编号章节头/跨块断句/断引）
# ---------------------------------------------------------------------------

#: 独立成段的章节编号（【四】/（二）/一/１２ 等）
_SECTION_NUM_BODY_RE = re.compile(
    r'^[\[【（(]?\s*[一二三四五六七八九十百千〇零0-9０-９]{1,3}\s*[\]】）)]?$')

#: 段末延续标记（句子没说完却又分段）
_CONT_END_CHARS = ("、", "，", ",", "：", ":", "；", ";", "「", "『",
                   "（", "(", "【", "[", "—", "–", "-")

#: 需要检查配对的引号/括号
_QUOTE_PAIRS_SCAN = (("「", "」"), ("『", "』"), ("“", "”"), ("‘", "’"))


def _standalone_section_number(text):
    """纯编号短文本（剥空白后整块只有一个编号）→ 返回 True。"""
    return bool(_SECTION_NUM_BODY_RE.match((text or "").strip()))


def _quote_imbalance(text):
    """返回 [(开, 闭, 开数, 闭数)]；全部平衡时返回 []。"""
    out = []
    for open_q, close_q in _QUOTE_PAIRS_SCAN:
        no, nc = (text or "").count(open_q), (text or "").count(close_q)
        if no != nc:
            out.append((open_q, close_q, no, nc))
    return out


def _paragraph_continuation(text):
    """段末是延续标记（顿号/逗号/开引号等）→ 返回命中的标记，否则 None。"""
    t = (text or "").rstrip()
    for mark in _CONT_END_CHARS:
        if t.endswith(mark):
            return mark
    if _quote_imbalance(t) and any(no > nc for _o, _c, no, nc in _quote_imbalance(t)):
        return "unclosed_quote"
    return None


def _section_number_body_impl(ctx, params):
    max_candidates = optional_int(params, "max_candidates", 40, minimum=1)
    candidates = []
    for block in ctx.popo_blocks or []:
        if block.get("type") != "text" or block.get("level", -1) > 0:
            continue
        text = _display(block.get("content")).strip()
        if _standalone_section_number(text):
            candidates.append({
                "page": _block_page(block),
                "block_id": block.get("id"),
                "text": text,
                "confidence": "high",
                "check": "section_number_body",
            })
    counts = {"section_number_body": len(candidates)}
    return {
        "candidates": candidates[:max_candidates],
        "counts": counts,
        "total": len(candidates),
        "truncated": len(candidates) > max_candidates,
        "scope": {"book": ctx.book, "workdir": str(ctx.workdir)},
        "note": _SECTION_NUMBER_NOTE,
    }


def _paragraph_continuation_impl(ctx, params):
    max_candidates = optional_int(params, "max_candidates", 60, minimum=1)
    candidates = []
    for block in ctx.popo_blocks or []:
        if block.get("type") != "text" or block.get("level", -1) > 0:
            continue
        text = _display(block.get("content")).strip()
        mark = _paragraph_continuation(text)
        if not mark:
            continue
        candidates.append({
            "page": _block_page(block),
            "block_id": block.get("id"),
            "text": _clip(text, 80),
            "marker": mark,
            "confidence": "high" if mark in ("、", "，", ",", "unclosed_quote") else "medium",
            "check": "paragraph_continuation",
        })
    counts = {"paragraph_continuation": len(candidates)}
    return {
        "candidates": candidates[:max_candidates],
        "counts": counts,
        "total": len(candidates),
        "truncated": len(candidates) > max_candidates,
        "scope": {"book": ctx.book, "workdir": str(ctx.workdir)},
        "note": _PARAGRAPH_CONTINUATION_NOTE,
    }


def _quote_pair_impl(ctx, params):
    max_candidates = optional_int(params, "max_candidates", 60, minimum=1)
    candidates = []
    for block in ctx.popo_blocks or []:
        if block.get("type") != "text" or block.get("level", -1) > 0:
            continue
        text = _display(block.get("content")).strip()
        imbalance = _quote_imbalance(text)
        if not imbalance:
            continue
        cand = {
            "page": _block_page(block),
            "block_id": block.get("id"),
            "text": _clip(text, 100),
            "imbalance": [
                {"open": o, "close": c, "open_count": no, "close_count": nc}
                for o, c, no, nc in imbalance
            ],
            "confidence": "high" if text.endswith(tuple(o for o, _c in _QUOTE_PAIRS_SCAN)) else "medium",
            "check": "quote_pair",
        }
        candidates.append(cand)
    counts = {"quote_pair": len(candidates)}
    return {
        "candidates": candidates[:max_candidates],
        "counts": counts,
        "total": len(candidates),
        "truncated": len(candidates) > max_candidates,
        "scope": {"book": ctx.book, "workdir": str(ctx.workdir)},
        "note": _QUOTE_PAIR_NOTE,
    }


_SECTION_NUMBER_NOTE = ("正文里独立成段的章节编号（【四】/（二）/一 …）：应为标题却被当正文。"
                        "失败方向=只报候选不动作；修复需 BCA 判断是否提为标题层级。")
_PARAGRAPH_CONTINUATION_NOTE = ("段末延续标记（顿号/逗号/开引号）却断开成段：疑似跨页/跨块断句。"
                                "渲染层已做规则合并，仍剩余者多为注文/特殊版式，需 BCA 判断。")
_QUOTE_PAIR_NOTE = ("段内日文/中文引号配对不平衡：开引号无闭（或多闭）→ 跨页/跨块断引候选。"
                    "失败方向=只报候选；连续长引文跨段属合法排版，需看上下文判断。")


#: 规范 check 名与执行顺序
_READABILITY_CHECKS = (
    "running_head",
    "chapter_boundary",
    "note_block",
    "section_number_body",
    "paragraph_continuation",
    "quote_pair",
    "quote",
    "readability_sample",
)

#: 每个 check 接受的参数（其余参数拒绝；max_candidates 是三个结构巡检共享参数）
_CHECK_PARAMS = {
    "running_head": ("max_candidates",),
    "chapter_boundary": ("max_candidates",),
    "note_block": ("max_candidates",),
    "section_number_body": ("max_candidates",),
    "paragraph_continuation": ("max_candidates",),
    "quote_pair": ("max_candidates",),
    "quote": ("formats", "pdf_path", "max_items"),
    "readability_sample": ("pages", "page_start", "page_end", "count"),
}

#: check -> 实现函数（单项返回旧工具的完整契约）
_CHECK_IMPLS = {
    "running_head": _running_head_impl,
    "chapter_boundary": _chapter_boundary_impl,
    "note_block": _note_block_impl,
    "section_number_body": _section_number_body_impl,
    "paragraph_continuation": _paragraph_continuation_impl,
    "quote_pair": _quote_pair_impl,
    "quote": _quote_impl,
    "readability_sample": _readability_sample_impl,
}


def _readability_checks(params):
    raw = params.get("checks")
    if not isinstance(raw, list) or not raw:
        raise BcaError("checks 必须是非空字符串数组，取值 {}（可多选）".format(
            "/".join(_READABILITY_CHECKS)))
    checks = []
    for item in raw:
        if not isinstance(item, str):
            raise BcaError("checks 的元素必须是字符串，收到 {!r}".format(item))
        name = item.strip()
        if name not in _READABILITY_CHECKS:
            raise BcaError("未知 check {!r}；可选: {}".format(
                item, "/".join(_READABILITY_CHECKS)))
        if name not in checks:
            checks.append(name)
    return checks


@tool(
    name="readability_scan",
    summary="可读性巡检（只读、只报候选，失败方向=少报）：checks=[...] 一次跑 1~5 项——"
            "running_head 运行头/页码泄漏 / chapter_boundary 章节边界吞章 / "
            "note_block 连续注文块（N./[N]/①-⑳/a)）/ "
            "section_number_body 独立编号正文段 / paragraph_continuation 段末延续断段 / "
            "quote_pair 日文引号配对 / quote 引号方向 / "
            "readability_sample 抽读 N 页 digest；"
            "单 check 返回平铺旧契约，多 check 返回 results 分组",
    params={
        "checks": {"type": "list[str]", "required": True,
                   "desc": "要跑的巡检项（可多选）：running_head / chapter_boundary / "
                           "note_block / section_number_body / paragraph_continuation / "
                           "quote_pair / quote / readability_sample"},
        "max_candidates": {"type": "int", "required": False,
                           "desc": "running_head/chapter_boundary/note_block：候选列表最多返回条数"
                                   "（缺省各用原默认：running_head 60 / chapter_boundary 40 / "
                                   "note_block 15；总数见各自 total）"},
        "formats": {"type": "list[str]", "required": False,
                    "desc": "仅 quote：要巡检的格式列表，取值 epub/md/tex；缺省三种全查；"
                            "空列表仅在另给 pdf_path 时表示只扫 PDF"},
        "pdf_path": {"type": "str", "required": False,
                     "desc": "仅 quote：真值/成品 PDF 路径（给了才扫 PDF；相对路径按 cwd/workdir/run_dir 解析）"},
        "max_items": {"type": "int", "required": False, "default": 20,
                      "desc": "仅 quote：候选/信息列表最多返回条数（跨来源轮转取样；各检查总数见 counts）"},
        "pages": {"type": "list[int]", "required": False,
                  "desc": "仅 readability_sample：1-based 页码列表（显式指定要抽读的页）"},
        "page_start": {"type": "int", "required": False,
                       "desc": "仅 readability_sample：抽样页范围起点（与 pages 互斥）"},
        "page_end": {"type": "int", "required": False,
                     "desc": "仅 readability_sample：抽样页范围终点（与 pages 互斥）"},
        "count": {"type": "int", "required": False, "default": 20,
                  "desc": "仅 readability_sample：抽样页数上限（默认 20；显式 pages 时按给定页数）"},
    },
    returns={
        "checks": "list[str]：本次跑的 check（去重保序，回显）",
        # 单 check 平铺（向后兼容旧工具契约）
        "check": "str：仅单 check 时出现——该 check 的规范名",
        "candidates": "list[...]：候选（running_head/chapter_boundary/note_block/quote，单 check 平铺）",
        "infos": "list[...]：只提示项（note_block/quote，单 check 平铺）",
        "counts": "dict[check -> int]：各信号命中总数（单 check 平铺）",
        "total": "int：候选总数（running_head/chapter_boundary/note_block，单 check 平铺）",
        "truncated": "bool（单 check 平铺）",
        "scope": "dict：扫描范围（单 check 平铺）",
        "note": "str：口径说明（单 check 平铺；多 check 时各 results 内自带 note）",
        "body_start/body_end/total_pages": "int（chapter_boundary 单 check 平铺）",
        "scanned": "dict（quote 单 check 平铺）",
        "sample/pages/summary": "（readability_sample 单 check 平铺；见旧契约）",
        # 多 check
        "results": "dict[check -> 该 check 的完整旧契约 payload]（多 check 时）",
    },
    tags=("scan", "read"),
)
def readability_scan(ctx, params):
    checks = _readability_checks(params)
    allowed = set()
    for check in checks:
        allowed.update(_CHECK_PARAMS[check])
    wrong = [name for name in params
             if name != "checks" and name not in allowed]
    if wrong:
        detail = "；".join(
            "{}: {}".format(check, ", ".join(_CHECK_PARAMS[check]))
            for check in checks)
        raise BcaError(
            "checks={} 不接受参数 {}（未知参数一律拒绝）；本次各 check 可用参数: {}".format(
                "/".join(checks), ", ".join(sorted(wrong)), detail))

    sub_params = {}
    for check in checks:
        sub = {}
        for name in _CHECK_PARAMS[check]:
            if name in params:
                sub[name] = params[name]
        sub_params[check] = sub

    results = {}
    for check in checks:
        results[check] = _CHECK_IMPLS[check](ctx, sub_params[check])

    if len(checks) == 1:
        check = checks[0]
        payload = dict(results[check])
        payload["checks"] = checks
        payload["check"] = check
        return payload
    return {"checks": checks, "results": results}

