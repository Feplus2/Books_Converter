"""BCA 可读性巡检层（只读）：像人一样读产物，抓判卷器（exam）覆盖不到的问题。

第四场能力层交付；第 5 场工具治理后 5 个只读工具合并为 1 个
readability_scan(checks=[...])（单项底层实现函数保留，能力不丢）。
2026-10-31 阶段 A1（独立巡检工具缺口）新增 4 项，共 12 项 check；阶段 C1 新增 table_structure（共 13 项）；
2026-11-01 新增 pseudo_text（生成失败伪文字清理检测；共 14 项）：

- running_head：双信号找运行头/页码泄漏——(a) Stage1 header/footer/page_number
  文本 ↔ 同页 Popo 非标题块近似匹配（high）；(b) 多页页顶重复短串（medium）；
- chapter_boundary：front/back matter 边界 ↔ Popo 标题 + toc_entries 比对，
  找"前言/后记页码范围吞掉章标题"与"目录章条目对应标题落在正文起点之前"矛盾；
- note_block：连续编号短块（N./[N]/①-⑳/a)）且编号 1..k 连续、≥3 连 →
  注文候选；已有 type=page_footnote 的连续块记 info（渲染层 P5 已管），text 型记
  candidate（defend p21 26 条注文正是这种）；
- section_number_body：正文里独立成段的章节编号（【四】/（二）/一 …）→ 标题候选；
- paragraph_continuation：段末延续标记（顿号/逗号/开引号）却断段 → 跨块断句候选；
- quote_pair：段内日文/中文引号配对不平衡 → 跨页/跨块断引候选；
- quote：EPUB/md/tex（默认）+ 可选 PDF，检查同侧弯引号（两边都是 U+201D）、
  U+201C/U+201D 数量失衡、直/弯混用（EPUB 只报 info，按 DoD 可接受）、
  TeX 裸 ASCII 双引号（xelatex 会渲染成右引号）；
- readability_sample：按标题边界均匀抽读 ≤20 页（抽样跨全书，back matter 有代表），
  每页 title/首末正文段/flags digest + 可疑清单；
- heading_coverage（新）：印刷目次 toc_entries ↔ Stage1 text_level 标题 ↔ popo title
  三方覆盖比对（竖排/振り仮名/拆字分行），报目录有标题成品没有、Stage1 标题被降为
  正文、标题页码/层级漂移；
- latex_glyph（新）：TeX 缺字形（tex/*.log 的 Missing character，按字符聚合）与
  tex/md/epub 文本中的 U+FFFD/U+FFFF/NUL；
- cover_guard（新）：封面守卫——EPUB/MD/TeX 三格式 + 源图是否齐全、三格式是否
  一致、EPUB 封面 xhtml 是否进了 nav（check_format "全缺=一致" 假绿的检查项侧）；
- jp_proofread（新）：日文 OCR 校对——年号年份越界（掉首「一」）、汉字年份里的
  拉丁 O/0、段内 close-only 引号；只报候选，需人工判断；
- pseudo_text（新，2026-11-01）：生成失败伪文字候选（图片内文字被 OCR 成正文 / 幻觉
  n-gram 循环 / 乱码串）——image_overlap / ngram_loop / char_run / kana_noise /
  mojibake / pdf_text_mismatch 六信号组合；只报候选，删除须页图复核后走 popo_remove 归档。

纪律（docs/BCA-工具台-v0.md §9.2）：
- 只读、确定性、输出小（列表 cap + 总数），每条候选带 page/block_id/文件/行号/snippet；
- cap 覆盖全书（含 back matter）：默认 cap 按真实书候选总数定（见各 check 默认值），
  超出 cap 时按全量顺序均匀抽取（首尾都有代表），total/counts 仍是全量、截断看 truncated；
- 失败方向 = 少报：拿不准不报（近似阈值保守）；跨格式比对是近似匹配不做排版裁决；
- 新增 check 的数据缺失（无 toc/Stage1/tex log/产物/块表）→ ok=true + note 软失败，不猜；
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
    optional_bool,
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

# ---- 2026-10-31 阶段 A1 新增 check 的常量（失败方向一律=少报） ----
#: 标题归一后最小字数（Stage1 1 字标题歧义太大 → 少报；目录条目允许 1 字）
_HEADING_MIN_CHARS = 2
#: 标题正文最大字数（超过的多是 OCR 把整行正文标成了标题）
_HEADING_MAX_CHARS = 80
#: 标题不该以句末/句中标点结尾（Stage1 会把正文碎片标成 text_level）
_HEADING_END_CHARS = "。．.!?！？、，,；;：:"
#: Stage1 标题项位于页顶（归一化 y0 ≤ 该值）且同文在 header 类出现 → 视为页眉误标
_HEADING_TOP_MARGIN = 0.06
#: 标题两端装饰符（归一化时剥掉；括号不剥，避免吃掉"（解説）"这类副题）
_TITLE_DECOR = "\"'“”‘’・･-—–_/\\*※◆◇■□●○★☆〈〉《》【】〔〕「」『』"
#: 括注振り仮名：只剥"假名-only"括注（如 高原（たかはら））
_FURIGANA_PAREN_RE = re.compile(
    r"[（(][\u3041-\u3096\u30A1-\u30FA\u30FCーゝゞヽヾ]{1,20}[)）]")
#: 全假名串（行内振り仮名/拆字残片判定）
_KANA_ONLY_RE = re.compile(r"^[\u3041-\u3096\u30A1-\u30FA\u30FCーゝゞヽヾ]+$")
#: 拆字/竖排合并：单块字数上限 / 最多合并块数 / 合并总字数上限
_SPLIT_PART_MAX = 8
_SPLIT_PARTS_MAX = 5
_SPLIT_TOTAL_MAX = 30
#: TeX 日志缺字形行（xelatex）
_MISSING_CHAR_RE = re.compile(r"Missing character: There is no (.+?) in font")
_MISSING_FONT_RE = re.compile(r" in font (.+?)(?:/|$)")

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
        "candidates": _cap_candidates(candidates, max_candidates),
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


def _scan_quotes(ctx, fmt, path):
    """单格式引号巡检；返回 (candidates, infos, counts, files)（候选全量，cap 由调用方做）。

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
    max_candidates = optional_int(params, "max_candidates", 200, minimum=1)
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
        "candidates": _cap_candidates(candidates, max_candidates),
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
    max_candidates = optional_int(params, "max_candidates", 200, minimum=1)
    audit = _boundary_audit(ctx, max_candidates=max_candidates)
    payload = dict(audit)
    payload["truncated"] = audit["total"] > max_candidates
    payload["note"] = _BOUNDARY_NOTE
    return payload


# ---------------------------------------------------------------------------
# 工具 3：note_block_scan
# ---------------------------------------------------------------------------

def _note_block_impl(ctx, params):
    max_candidates = optional_int(params, "max_candidates", 100, minimum=1)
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
        "candidates": _cap_candidates(candidates, max_candidates),
        "infos": _cap_candidates(infos, max_candidates),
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
    max_items = optional_int(params, "max_items", 100, minimum=1)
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
            ctx, fmt, path)
        scanned[fmt] = {"path": _rel_path(ctx, path), "files": files}
        usable += 1
        # 全量收集后按"全书均匀抽取"落 cap：单一格式候选很多时 back matter 也有代表
        source_candidates.append(_cap_candidates(fmt_candidates, max_items))
        source_infos.append(_cap_candidates(fmt_infos, max_items))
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
        source_candidates.insert(
            0, _cap_candidates(pdf_candidates, max_items))  # 显式要的 PDF 证据优先展示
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
        # 默认：收集全书 level>0 标题边界 ±1 页，再均匀抽 target 页
        # （跨全书取样：back matter 的标题边界也有代表，不再永远只抽前 20 页）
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
                if candidate_page not in requested:
                    requested.append(candidate_page)
        requested.sort()
        source = "title_boundary"
        requested_count = len(requested)
        if requested:
            pages_final = _even_sample(requested, target)
        else:  # 没有标题块的极端情况：从头均匀抽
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
    max_candidates = optional_int(params, "max_candidates", 200, minimum=1)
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
        "candidates": _cap_candidates(candidates, max_candidates),
        "counts": counts,
        "total": len(candidates),
        "truncated": len(candidates) > max_candidates,
        "scope": {"book": ctx.book, "workdir": str(ctx.workdir)},
        "note": _SECTION_NUMBER_NOTE,
    }


def _paragraph_continuation_impl(ctx, params):
    max_candidates = optional_int(params, "max_candidates", 400, minimum=1)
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
        "candidates": _cap_candidates(candidates, max_candidates),
        "counts": counts,
        "total": len(candidates),
        "truncated": len(candidates) > max_candidates,
        "scope": {"book": ctx.book, "workdir": str(ctx.workdir)},
        "note": _PARAGRAPH_CONTINUATION_NOTE,
    }


def _quote_pair_impl(ctx, params):
    max_candidates = optional_int(params, "max_candidates", 200, minimum=1)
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
        "candidates": _cap_candidates(candidates, max_candidates),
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



# ---------------------------------------------------------------------------
# 2026-10-31 阶段 A1 新增 check（独立巡检工具缺口，SOP 检查项准入）：
#   heading_coverage / latex_glyph / cover_guard / jp_proofread
# 纪律同既有 check：只读、只报候选、失败方向=少报；
# 数据缺失（无 structure/toc/Stage1/tex log/产物/块表）→ ok=true + note 软失败。
# ---------------------------------------------------------------------------


def _cap_candidates(candidates, cap):
    """候选列表 cap：超出时按全量顺序均匀抽取（保持页序，back matter 也有代表）。

    total/counts/truncated 由调用方按全量语义给出（截断不外推）。
    """
    return _even_sample(candidates, cap)


def _rel_or_empty(ctx, path):
    """证据里的文件路径（相对 workdir；取不到就空串）。"""
    if path is None:
        return ""
    return _rel_path(ctx, path)


def _block_display(block):
    """popo 块的可读文本（去标签/实体/压白）；非块返回空串。"""
    if not isinstance(block, dict):
        return ""
    return _display(block.get("content"))


# ---- heading_coverage -----------------------------------------------------

_HEADING_COVERAGE_NOTE = (
    "三方覆盖比对：structure.toc_entries（只比有页码条目——无页码多为前言条目 → 少报）"
    "× Stage1 text_level>0 标题 × popo title。归一化保守：压白/ASCII 折叠、去'假名-only'"
    "括注振り仮名、去两端装饰符，不做新旧字体统一/语义模糊匹配；另支持竖排/拆字"
    "（同页相邻短块合并 ≤5 块、单块≤8 字）与行内振り仮名（长者=短者+全假名后缀）。"
    "kinds：toc_entry_without_heading（目录有标题、成品无，high）/ stage1_heading_lost"
    "（Stage1 标了标题、该页 popo 里只有正文块，high）/ title_page_mismatch"
    "（匹配标题页码差 > page_tolerance，medium）/ level_mismatch（层级不一致，medium）。"
    "页码比对支持整书固定偏移（印刷目录页码 vs 扫描页；如 defend +23），偏移不一致时"
    "跳过 title_page_mismatch（失败方向=不猜）。Stage1 标题侧过滤运行头（同文在 header 类"
    "出现）、structure 明确不渲染页（keep=false/noise）与 front/back matter 全部页。只报候选、绝不改盘；"
    "数据缺失 → ok=true + note 软失败。"
)


def _title_norm(text):
    """标题归一（保守）：压白+ASCII 折叠 → 去假名-only 括注（振り仮名）→ 去两端装饰 → 去空白。"""
    if not isinstance(text, str):
        return ""
    norm = _norm(text)
    norm = _FURIGANA_PAREN_RE.sub("", norm)
    norm = norm.strip(_TITLE_DECOR)
    return _WS_RE.sub("", norm)


def _kana_only(text):
    return bool(text) and bool(_KANA_ONLY_RE.match(text))


def _same_title(left, right):
    """标题等价（保守）：精确相等，或长者 = 短者 + 全假名后缀（行内振り仮名/拆字残片）。

    只放宽到"假名后缀"，不做编辑距离/模糊匹配；放宽方向的错配只会让检查少报。
    """
    if not left or not right:
        return False
    if left == right:
        return True
    shorter, longer = (left, right) if len(left) <= len(right) else (right, left)
    rest = longer[len(shorter):]
    return bool(rest) and longer.startswith(shorter) and _kana_only(rest)


def _title_groups(blocks):
    """popo 标题分组：{page -> [{page, norm, text, ids, level}]}，含相邻标题块合并（竖排/拆字）。"""
    by_page = defaultdict(list)
    for block in blocks or []:
        if not isinstance(block, dict) or block.get("type") != "title":
            continue
        page = _block_page(block)
        if page is None or not isinstance(block.get("content"), str):
            continue
        by_page[page].append(block)
    groups = []
    for page in sorted(by_page):
        page_blocks = by_page[page]
        seen_norms = set()

        def add(ids, text, level):
            norm = _title_norm(text)
            if not norm or norm in seen_norms:
                return
            seen_norms.add(norm)
            groups.append({
                "page": page,
                "norm": norm,
                "text": _clip(text, 120),
                "ids": ids,
                "level": level,
            })

        for block in page_blocks:  # 单块标题
            add([block.get("id")], _block_display(block),
                _int_or_none(block.get("level")))
        for start in range(len(page_blocks)):  # 竖排/拆字：相邻短块合并
            parts = []
            for end in range(start, min(start + _SPLIT_PARTS_MAX, len(page_blocks))):
                display = _block_display(page_blocks[end])
                if not display or len(display) > _SPLIT_PART_MAX:
                    break
                parts.append(display)
                if len(parts) < 2:
                    continue
                concat = "".join(parts)
                if len(concat) > _SPLIT_TOTAL_MAX:
                    break
                add([item.get("id") for item in page_blocks[start:end + 1]], concat,
                    _int_or_none(page_blocks[start].get("level")))
    return groups


def _scan_ignored_pages(structure):
    """structure 明确不渲染的页（front/back matter keep=false + noise_ranges）。

    用于 heading_coverage：印刷目次页（keep=false）上的 Stage1 text_level 条目是目录行，
    不是正文标题，不应报 stage1_heading_lost。失败方向=不动作：字段异常一律跳过。
    """
    pages = set()
    if not isinstance(structure, dict):
        return pages
    for key in ("front_matter", "back_matter"):
        entries = structure.get(key)
        if not isinstance(entries, list):
            continue
        for entry in entries:
            if not isinstance(entry, dict) or entry.get("keep") is not False:
                continue
            start = _int_or_none(entry.get("page_start"))
            end = _int_or_none(entry.get("page_end"))
            if start is None or end is None or start > end:
                continue
            pages.update(range(start, end + 1))
    noises = structure.get("noise_ranges")
    if isinstance(noises, list):
        for noise in noises:
            if not isinstance(noise, dict):
                continue
            start = _int_or_none(noise.get("page_start"))
            end = _int_or_none(noise.get("page_end"))
            if start is not None and end is not None and start <= end:
                pages.update(range(start, end + 1))
            raw_pages = noise.get("pages")
            if isinstance(raw_pages, list):
                pages.update(p for p in (_int_or_none(x) for x in raw_pages)
                             if p is not None)
    return pages


def _all_matter_pages(structure):
    """front/back matter 全部页（不论 keep）：这些页的 Stage1 标题不参与"标题丢失"。

    前后页在成品里由 structure label 承载（nav/章题），页内 Stage1 标题（书名页/
    年譜小标题等）不是结构章题；失败方向=少报，不误报 stage1_heading_lost。
    """
    pages = set()
    if not isinstance(structure, dict):
        return pages
    for key in ("front_matter", "back_matter"):
        entries = structure.get(key)
        if not isinstance(entries, list):
            continue
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            start = _int_or_none(entry.get("page_start"))
            end = _int_or_none(entry.get("page_end"))
            if start is None or end is None or start > end:
                continue
            pages.update(range(start, end + 1))
    return pages


def _stage1_top_y(item):
    """Stage1 块的页内归一化 y0（0..1）；取不到返回 None。"""
    bbox = item.get("bbox")
    if not isinstance(bbox, (list, tuple)) or len(bbox) != 4:
        return None
    try:
        y0 = float(bbox[1])
    except (TypeError, ValueError):
        return None
    return y0 / 1000.0 if y0 > 1.0 else y0


def _stage1_running_head_norms(content_list):
    """Stage1 里出现为 header/footer/page_number 的文本归一集合（识别被误标 title 的运行头）。

    defend 实证：索引页页眉 "Index" 在部分页被 OCR 标成 text_level=1；用同一文本在
    header 类里出现过这一事实过滤（失败方向=少报）。
    """
    norms = set()
    for item in content_list:
        if not isinstance(item, dict) or item.get("type") not in _HEADER_TYPES:
            continue
        raw = item.get("text")
        if not isinstance(raw, str):
            continue
        norm = _title_norm(_WS_RE.sub(" ", raw).strip())
        if len(norm) >= _HEADING_MIN_CHARS:
            norms.add(norm)
    return norms


def _stage1_heading_items(ctx, ignored_pages=None):
    """Stage1 text_level>0 的标题项（保守过滤）；Stage1 缺失返回 None（软失败）。

    过滤：header/footer/page_number 类型、image/table、结构层明确不渲染页
    （keep=false/noise）、以及同文在 header 类出现过（页眉被误标标题）。
    """
    try:
        stage1 = ctx.discover_stage1()
    except (BcaError, OSError):
        return None
    content_list = stage1.get("content_list") or []
    running_head_norms = _stage1_running_head_norms(content_list)
    items = []
    for index, item in enumerate(content_list):
        if not isinstance(item, dict):
            continue
        level = item.get("text_level")
        if isinstance(level, bool) or not isinstance(level, int) or level <= 0:
            continue
        if item.get("type") in _HEADER_TYPES or item.get("type") in ("image", "table"):
            continue
        page = _stage1_page(item)
        raw = item.get("text")
        if page is None or not isinstance(raw, str):
            continue
        if ignored_pages and page in ignored_pages:
            continue
        display = _WS_RE.sub(" ", raw).strip()
        norm = _title_norm(display)
        if len(norm) < _HEADING_MIN_CHARS or len(display) > _HEADING_MAX_CHARS:
            continue
        if display.endswith(tuple(_HEADING_END_CHARS)):
            continue
        if norm in running_head_norms:
            # 仅当该标题项本身位于页面顶部（页眉位）才过滤：正文中与页眉同文的
            # 真实标题（izuno p294 語注「伊豆の踊子」）必须保留为候选。
            top_y = _stage1_top_y(item)
            if top_y is not None and top_y <= _HEADING_TOP_MARGIN:
                continue
        items.append({
            "index": index,
            "page": page,
            "text": display,
            "norm": norm,
        })
    return items


def _page_text_windows(blocks):
    """同页非 image/table 块的 (合并文本, ids) 列表（含单块），用于拆字/竖排证据。"""
    values = []
    for block in blocks or []:
        if not isinstance(block, dict) or block.get("type") in ("image", "table"):
            continue
        display = _block_display(block)
        if display:
            values.append((block, display))
    windows = []
    for block, display in values:
        windows.append((display, [block.get("id")]))
    for start in range(len(values)):
        parts = []
        ids = []
        for end in range(start, min(start + _SPLIT_PARTS_MAX, len(values))):
            block, display = values[end]
            if len(display) > _SPLIT_PART_MAX:
                break
            parts.append(display)
            ids.append(block.get("id"))
            if len(parts) < 2:
                continue
            concat = "".join(parts)
            if len(concat) > _SPLIT_TOTAL_MAX:
                break
            windows.append((concat, list(ids)))
    return windows


def _heading_coverage_impl(ctx, params):
    max_candidates = optional_int(params, "max_candidates", 200, minimum=1)
    tolerance = optional_int(params, "page_tolerance", 2, minimum=0)
    notes = []
    structure = None
    try:
        structure = ctx.structure
    except BcaError as exc:
        notes.append("structure 不可读（{}）：跳过目录比对".format(_clip(str(exc), 120)))
    blocks = None
    try:
        blocks = ctx.popo_blocks
    except BcaError as exc:
        notes.append("popo_blocks 不可读（{}）：跳过标题比对".format(_clip(str(exc), 120)))
    if blocks is None:  # 没有块表 → 无法做任何覆盖比对（软失败）
        return {
            "candidates": [], "counts": {}, "total": 0, "truncated": False,
            "scope": {"toc_entries": 0, "toc_entries_with_page": 0,
                      "popo_titles": 0, "popo_title_groups": 0,
                      "stage1_headings": 0, "page_tolerance": tolerance,
                      "page_offset": 0, "page_offset_pairs": 0,
                      "page_offset_agreement": 0},
            "note": _HEADING_COVERAGE_NOTE + "本轮说明：" + "；".join(notes),
        }

    toc_entries = []
    if isinstance(structure, dict):
        raw_entries = structure.get("toc_entries")
        if isinstance(raw_entries, list):
            for index, entry in enumerate(raw_entries):
                if not isinstance(entry, dict):
                    continue
                text = entry.get("text")
                norm = _title_norm(text)
                if not norm:
                    continue
                toc_entries.append({
                    "index": index,
                    "text": _clip(text, 160),
                    "norm": norm,
                    "page": _int_or_none(entry.get("page")),
                    "level": _int_or_none(entry.get("level")),
                })
        else:
            notes.append("structure.toc_entries 缺失")
    if structure is not None and not toc_entries:
        notes.append("目录条目为空（只做 Stage1↔标题比对）")
    groups = _title_groups(blocks)
    popo_titles = sum(1 for block in blocks
                      if isinstance(block, dict) and block.get("type") == "title")
    ignored_pages = _scan_ignored_pages(structure) | _all_matter_pages(structure)
    headings = _stage1_heading_items(ctx, ignored_pages)
    if headings is None:
        notes.append("Stage1 缺失：跳过 stage1_heading_lost（只做目录↔标题比对）")
    blocks_by_page = _popo_by_page(blocks)
    candidates = []

    def _entry_candidate(kind, severity, text, page, evidence, detail):
        candidates.append({
            "kind": kind, "severity": severity, "page": page, "text": text,
            "evidence": evidence, "detail": detail,
        })

    # 1) 印刷目次 → popo 标题覆盖（两遍：先配对并推断页码基准偏移，再判页码矛盾）
    matched_entries = []
    for entry in toc_entries:
        matched = [group for group in groups
                   if _same_title(entry["norm"], group["norm"])]
        page = entry["page"]
        if not matched:
            if page is None:
                continue  # 无页码条目多为前言条目，失败方向=少报
            _entry_candidate(
                "toc_entry_without_heading", "high", entry["text"], page,
                {"toc_text": entry["text"], "toc_page": page,
                 "toc_level": entry["level"], "popo_ids": [], "popo_pages": [],
                 "stage1_idx": None},
                "印刷目次条目有页码，但 popo 里找不到对应标题块"
                "（含竖排/振り仮名/拆字合并比对）")
            continue
        if page is None:
            continue
        best = min(matched, key=lambda group: (abs(group["page"] - page), group["page"]))
        matched_entries.append((entry, matched, best))

    # 页码基准推断：印刷目录页码 vs popo 扫描页可能存在整本书固定偏移
    # （defend 实证：目录印 1/23/43…，popo 标题在扫描页 24/46/66…，偏移 +23）。
    # 失败方向=少报：偏移不一致/样本不足 → 跳过 title_page_mismatch，不猜。
    page_offset = 0
    offset_note = ""
    deltas = [best["page"] - entry["page"] for entry, _, best in matched_entries]
    offset_pairs = len(deltas)
    offset_agreement = 0
    if offset_pairs >= 2:
        freq = {}
        for delta in deltas:
            freq[delta] = freq.get(delta, 0) + 1
        best_delta, best_count = max(freq.items(),
                                     key=lambda item: (item[1], -abs(item[0])))
        if best_delta == 0:
            # 多数配对同页：按原页码直接比（0 偏移是默认口径，无需修正）
            page_offset = 0
            offset_agreement = best_count
        elif best_count >= max(3, (offset_pairs + 1) // 2):
            # 非零偏移必须有强多数证据才应用（防猜错方向造成假阳性）
            page_offset = best_delta
            offset_agreement = best_count
            offset_note = ("目录页码与 popo 标题页码存在整书固定偏移 {:+d}"
                           "（{}/{} 对一致），已按偏移比对".format(
                               page_offset, best_count, offset_pairs))
        else:
            page_offset = None
            offset_note = ("目录页码与 popo 标题页码偏移不一致（{}/{} 对）"
                           "→ 跳过 title_page_mismatch（失败方向=不猜）".format(
                               best_count, offset_pairs))
    elif offset_pairs:
        page_offset = None
        offset_note = ("仅 1 对目录↔标题匹配，无法推断整书页码偏移 → "
                       "跳过 title_page_mismatch（失败方向=不猜）")
    if offset_note:
        notes.append(offset_note)

    for entry, matched, best in matched_entries:
        page = entry["page"]
        if page_offset is None:
            continue  # 基准不可判定：少报
        adj_page = page + page_offset
        diff = abs(best["page"] - adj_page)
        if diff > tolerance:
            _entry_candidate(
                "title_page_mismatch", "medium", entry["text"], page,
                {"toc_text": entry["text"], "toc_page": page,
                 "toc_page_adj": adj_page,
                 "toc_level": entry["level"],
                 "popo_ids": [group["ids"] for group in matched][:5],
                 "popo_pages": [group["page"] for group in matched][:5],
                 "stage1_idx": None},
                "目录页码 p{}（按整书偏移 {} 折算 p{}）与最近标题块页码 p{} "
                "相差 {} 页（容差 {}）".format(
                    page, page_offset, adj_page, best["page"], diff, tolerance))
        best_level = best.get("level")
        if (entry["level"] is not None and entry["level"] > 0
                and best_level is not None and best_level > 0
                and entry["level"] != best_level and len(best["ids"]) == 1):
            _entry_candidate(
                "level_mismatch", "medium", entry["text"], page,
                {"toc_text": entry["text"], "toc_page": page,
                 "toc_level": entry["level"], "popo_ids": [best["ids"]],
                 "popo_pages": [best["page"]], "stage1_idx": None},
                "目录层级 level={} 与标题块 level={} 不一致".format(
                    entry["level"], best_level))

    # 2) Stage1 标题 → popo 标题覆盖（该页附近无标题、但同页有对应正文 → 被降为正文）
    for heading in headings or []:
        page = heading["page"]
        nearby = [group for group in groups
                  if abs(group["page"] - page) <= tolerance
                  and _same_title(heading["norm"], group["norm"])]
        if nearby:
            continue
        evidence = None
        for text, ids in _page_text_windows(blocks_by_page.get(page, [])):
            if _same_title(heading["norm"], _title_norm(text)):
                evidence = (text, ids)
                break
        if evidence is None:
            continue  # 同页没有对应文本：可能是运行头/OCR 噪声 → 少报
        _entry_candidate(
            "stage1_heading_lost", "high", heading["text"], page,
            {"stage1_idx": heading["index"], "stage1_page": page,
             "stage1_text": heading["text"], "popo_ids": evidence[1],
             "popo_text": _clip(evidence[0], 120), "toc_text": None},
            "Stage1 text_level>0 标题在该页 popo 里只有正文块（未成 title）")

    candidates.sort(key=lambda item: (item["page"] or 0, item["kind"], item["text"]))
    counts = {}
    for candidate in candidates:
        counts[candidate["kind"]] = counts.get(candidate["kind"], 0) + 1
    capped = _cap_candidates(candidates, max_candidates)
    note = _HEADING_COVERAGE_NOTE
    if notes:
        note = note + "本轮说明：" + "；".join(notes)
    return {
        "candidates": capped,
        "counts": counts,
        "total": len(candidates),
        "truncated": len(candidates) > max_candidates,
        "scope": {
            "toc_entries": len(toc_entries),
            "toc_entries_with_page": sum(
                1 for entry in toc_entries if entry["page"] is not None),
            "popo_titles": popo_titles,
            "popo_title_groups": len(groups),
            "stage1_headings": len(headings or []),
            "tolerance": tolerance,
            "page_offset": page_offset,
            "page_offset_pairs": offset_pairs,
            "page_offset_agreement": offset_agreement,
            "total_pages": _popo_page_bounds(blocks)[1],
        },
        "note": note,
    }


# ---- latex_glyph ----------------------------------------------------------

_LATEX_GLYPH_NOTE = (
    "TeX 缺字形与字符损坏体检：tex/*.log 里的 'Missing character: There is no X in font ...' "
    "按字符聚合计数（kind=missing_glyph，high）；tex/md/epub 文本里的 U+FFFD/U+FFFF/NUL "
    "按（字符×来源）报 kind=corrupt_char（high，带行号/snippet）。include_text_formats=false "
    "时只扫日志。无 tex/log 或产物缺失 → 空结果 + note 软失败；只读，不改任何产物。"
)


def _corrupt_char_runs(text):
    """返回 {label: (count, first_index)}：U+FFFD / U+FFFF / NUL 各自计数与首次位置。"""
    out = {}
    for marker, label in (("\ufffd", "U+FFFD"), ("\uffff", "U+FFFF"), ("\x00", "NUL")):
        count = text.count(marker)
        if count:
            out[label] = (count, text.find(marker))
    return out


def _line_of(text, index):
    if index is None or index < 0:
        return None
    return text.count("\n", 0, index) + 1


def _snippet_at(text, index, width=40):
    if index is None or index < 0:
        return ""
    start = max(0, index - width)
    end = min(len(text), index + width)
    return _clip(_WS_RE.sub(" ", text[start:end]), 160)


def _corrupt_candidates(fmt, label, text):
    """单文本来源的损坏字符候选（每字符一条，聚合 count）。"""
    out = []
    for label_char, (count, index) in _corrupt_char_runs(text).items():
        out.append({
            "kind": "corrupt_char", "severity": "high", "char": label_char,
            "count": count, "source": label, "line": _line_of(text, index),
            "snippet": _snippet_at(text, index),
            "detail": "{} 文本含损坏字符（{}）".format(fmt.upper(), label_char),
        })
    return out


def _latex_glyph_impl(ctx, params):
    max_candidates = optional_int(params, "max_candidates", 200, minimum=1)
    include_text = optional_bool(params, "include_text_formats", True)
    notes = []
    candidates = []
    tex_dir = ctx.workdir / "tex"
    log_paths = []
    if tex_dir.is_dir():
        log_paths = sorted(path for path in tex_dir.glob("*.log") if path.is_file())
    else:
        notes.append("无 tex 目录")
    missing = {}
    for log_path in log_paths:
        try:
            raw = log_path.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            notes.append("日志不可读 {}: {}".format(_rel_path(ctx, log_path), exc))
            continue
        for line_no, line in enumerate(raw.splitlines(), start=1):
            match = _MISSING_CHAR_RE.search(line)
            if not match:
                continue
            char = match.group(1).strip()
            if not char or len(char) > 4:
                continue
            item = missing.get(char)
            if item is None:
                font_match = _MISSING_FONT_RE.search(line)
                missing[char] = {
                    "kind": "missing_glyph", "severity": "high", "char": char,
                    "count": 1, "source": _rel_path(ctx, log_path),
                    "line": line_no, "snippet": _clip(line, 160),
                    "detail": "xelatex Missing character（字体缺字形）" + (
                        "；font=" + _clip(font_match.group(1), 60)
                        if font_match else ""),
                }
            else:
                item["count"] += 1
    if tex_dir.is_dir() and not log_paths:
        notes.append("tex 目录下无 *.log（未渲染）")
    for char in sorted(missing, key=lambda item: (-missing[item]["count"], item)):
        candidates.append(missing[char])
    missing_occurrences = sum(item["count"] for item in missing.values())

    text_targets = 0
    if include_text:
        targets = []
        tex_path = _locate_newest(tex_dir, ".tex") if tex_dir.is_dir() else None
        if tex_path is not None:
            targets.append(("tex", _rel_path(ctx, tex_path), tex_path))
        try:
            md_path = _locate_md(ctx)
        except BcaError:
            md_path = None
        if md_path is not None:
            targets.append(("md", _rel_path(ctx, md_path), md_path))
        try:
            epub_path = _locate_epub(ctx)
        except BcaError:
            epub_path = None
        if epub_path is not None:
            targets.append(("epub", _rel_path(ctx, epub_path), epub_path))
        for fmt, label, path in targets:
            try:
                if fmt == "epub":
                    with zipfile.ZipFile(str(path)) as archive:
                        for name in sorted(archive.namelist()):
                            if not name.lower().endswith(
                                    (".xhtml", ".html", ".htm", ".opf", ".ncx", ".css", ".txt", ".md")):
                                continue
                            text = archive.read(name).decode("utf-8", errors="replace")
                            text_targets += 1
                            candidates.extend(_corrupt_candidates(
                                "epub", "{}#{}".format(label, name), text))
                    continue
                if fmt == "md" and path.is_dir():
                    files = [path / "index.md"] + sorted(
                        item for item in path.rglob("*.md") if item != path / "index.md")
                    for item in files:
                        if not item.is_file():
                            continue
                        text = item.read_text(encoding="utf-8", errors="replace")
                        text_targets += 1
                        candidates.extend(_corrupt_candidates(
                            "md", _rel_path(ctx, item), text))
                    continue
                text = path.read_text(encoding="utf-8", errors="replace")
                text_targets += 1
                candidates.extend(_corrupt_candidates(fmt, label, text))
            except (OSError, UnicodeDecodeError, zipfile.BadZipFile) as exc:
                notes.append("读取失败 {}: {}".format(label, exc))
        if not targets:
            notes.append("无可扫描文本产物（tex/md/epub 均缺失）")

    counts = {}
    for candidate in candidates:
        counts[candidate["kind"]] = counts.get(candidate["kind"], 0) + 1
    capped = _cap_candidates(candidates, max_candidates)
    note = _LATEX_GLYPH_NOTE
    if notes:
        note = note + "本轮说明：" + "；".join(notes)
    return {
        "candidates": capped,
        "counts": {"missing_glyph": counts.get("missing_glyph", 0),
                   "corrupt_char": counts.get("corrupt_char", 0)},
        "total": len(candidates),
        "truncated": len(candidates) > max_candidates,
        "scope": {
            "tex_logs": [_rel_path(ctx, path) for path in log_paths],
            "include_text_formats": include_text,
            "text_targets": text_targets,
            "missing_glyph_occurrences": missing_occurrences,
        },
        "note": note,
    }


# ---- cover_guard ----------------------------------------------------------

_COVER_GUARD_NOTE = (
    "封面守卫（check_format '三格式全都没有=consistent' 假绿的检查项侧）：检查 "
    "EPUB（images/cover.jpg 条目 / content.opf cover-image 元数据 / 封面 xhtml）、"
    "MD（cover.jpg 引用 + images/cover.jpg 文件）、TeX（includegraphics cover.jpg + "
    "images/cover.jpg 文件）与源图（workdir/cover.jpg 或 run_dir/assets/cover.jpg）。"
    "kinds：cover_missing_<fmt>（该格式成品有引用/文件缺失，high）/ cover_inconsistent"
    "（三格式有的有封面有的没有，medium）/ cover_not_in_nav（封面 xhtml 存在但 nav 无入口，"
    "low）/ cover_missing_source（三格式有封面但源图不在，下次重渲染可能丢封面，medium）。"
    "无任何产物 → ok=true + note 软失败；只读。"
)


def _locate_soft(locator, ctx):
    try:
        return locator(ctx)
    except BcaError:
        return None


def _cover_source_paths(ctx):
    """封面源图候选（重渲染可从这些位置复用封面）。

    除 workdir/cover.jpg 与 run_dir/assets/cover.jpg 外，三格式产物目录里的
    images/cover.jpg 也是复用源（ensure_cover_asset 会从 md/images 取；B1 实测
    hanyu 的 cover_missing_source 是"只查 workdir/run_dir"造成的误报）。
    """
    candidates = [ctx.workdir / "cover.jpg",
                  Path(ctx.run_dir) / "assets" / "cover.jpg"]
    for sub in ("md", "tex", "epub"):
        candidates.append(ctx.workdir / sub / "images" / "cover.jpg")
    # 分章 md 包：md/<书名>_md/images/cover.jpg
    for bundle in sorted((ctx.workdir / "md").glob("*_md")):
        candidates.append(bundle / "images" / "cover.jpg")
    return candidates


def _md_cover_info(ctx, path):
    info = {"format": "md", "file": _rel_path(ctx, path), "reference": False,
            "image": False, "image_file": "", "line": None, "snippet": ""}
    if path.is_dir():
        label = _rel_path(ctx, path / "index.md")
        image = path / "images" / "cover.jpg"
        files = [path / "index.md"] + sorted(
            item for item in path.rglob("*.md") if item != path / "index.md")
    else:
        label = _rel_path(ctx, path)
        image = path.parent / "images" / "cover.jpg"
        files = [path]
    texts = []
    try:
        for item in files:
            if item.is_file():
                texts.append(item.read_text(encoding="utf-8", errors="replace"))
    except OSError as exc:
        info["error"] = "{}: {}".format(type(exc).__name__, exc)
        return info
    text = "\n".join(texts)
    for line_no, line in enumerate(text.splitlines(), start=1):
        if "cover.jpg" in line:
            info["reference"] = True
            info["line"] = line_no
            info["snippet"] = _clip(line, 160)
            break
    info["file"] = label
    info["image_file"] = _rel_or_empty(ctx, image)
    info["image"] = image.is_file()
    return info


def _tex_cover_info(ctx, path):
    info = {"format": "tex", "file": _rel_path(ctx, path), "reference": False,
            "image": False, "image_file": "", "line": None, "snippet": ""}
    try:
        raw = path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        info["error"] = "{}: {}".format(type(exc).__name__, exc)
        return info
    for line_no, line in enumerate(raw.splitlines(), start=1):
        if "includegraphics" in line and "cover.jpg" in line:
            info["reference"] = True
            info["line"] = line_no
            info["snippet"] = _clip(line, 160)
            break
    image = path.parent / "images" / "cover.jpg"
    info["image_file"] = _rel_or_empty(ctx, image)
    info["image"] = image.is_file()
    return info


def _epub_cover_info(ctx, path):
    info = {"format": "epub", "file": _rel_path(ctx, path), "reference": False,
            "image": False, "image_entry": "", "cover_xhtml": None,
            "nav_has_cover": None, "opf_meta": False, "line": None, "snippet": ""}
    try:
        with zipfile.ZipFile(str(path)) as archive:
            names = archive.namelist()
            image_entry = next(
                (name for name in names
                 if name.lower().endswith("images/cover.jpg")), None)
            opf_names = [name for name in names if name.lower().endswith(".opf")]
            opf_raw = (archive.read(opf_names[0]).decode("utf-8", errors="replace")
                       if opf_names else "")
            opf_meta = bool(re.search(
                r"cover-image|name\s*=\s*[\"']cover[\"']", opf_raw, re.I))
            xhtml = [name for name in names
                     if name.lower().endswith((".xhtml", ".html", ".htm"))]
            cover_xhtml = next(
                (name for name in xhtml if "cover" in name.lower()), None)
            nav_names = [name for name in xhtml if "nav" in name.lower()]
            nav_has_cover = None
            if nav_names:
                nav_raw = "\n".join(
                    archive.read(name).decode("utf-8", errors="replace")
                    for name in nav_names)
                nav_lower = nav_raw.lower()
                nav_has_cover = bool(
                    "cover.jpg" in nav_lower
                    or (cover_xhtml
                        and Path(cover_xhtml).name.lower() in nav_lower))
            info.update({
                "reference": bool(image_entry) or opf_meta or cover_xhtml is not None,
                "image": image_entry is not None,
                "image_entry": image_entry or "",
                "cover_xhtml": cover_xhtml,
                "nav_has_cover": nav_has_cover,
                "opf_meta": opf_meta,
            })
    except (zipfile.BadZipFile, OSError) as exc:
        info["error"] = "{}: {}".format(type(exc).__name__, exc)
    return info


def _cover_guard_impl(ctx, params):
    max_candidates = optional_int(params, "max_candidates", 50, minimum=1)
    notes = []
    locations = {}
    epub_path = _locate_soft(_locate_epub, ctx)
    md_path = _locate_soft(_locate_md, ctx)
    tex_path = _locate_soft(_locate_tex, ctx)
    if epub_path is not None:
        locations["epub"] = _epub_cover_info(ctx, epub_path)
    if md_path is not None:
        locations["md"] = _md_cover_info(ctx, md_path)
    if tex_path is not None:
        locations["tex"] = _tex_cover_info(ctx, tex_path)
    if not locations:
        return {
            "candidates": [], "counts": {}, "total": 0, "truncated": False,
            "scope": {"formats_present": [], "artifacts": {}, "source_image": []},
            "note": _COVER_GUARD_NOTE + "无 epub/md/tex 产物：跳过（软失败）",
        }
    candidates = []
    for fmt in ("epub", "md", "tex"):
        info = locations.get(fmt)
        if info is None:
            continue
        if info.get("error"):
            notes.append("{} 读取失败: {}".format(fmt, info["error"]))
            continue
        if not info["reference"]:
            candidates.append({
                "kind": "cover_missing_" + fmt, "severity": "high",
                "format": fmt, "page": None, "file": info["file"],
                "snippet": info.get("snippet") or "",
                "detail": "{} 成品里没有 cover.jpg 引用/元数据".format(fmt.upper()),
            })
        elif not info["image"]:
            candidates.append({
                "kind": "cover_missing_" + fmt, "severity": "high",
                "format": fmt, "page": None, "file": info["file"],
                "snippet": info.get("snippet") or "",
                "detail": "cover 引用/元数据存在，但 images/cover.jpg 文件缺失",
            })
    usable = [fmt for fmt in ("epub", "md", "tex")
              if fmt in locations and not locations[fmt].get("error")]
    patterns = {fmt: bool(locations[fmt]["reference"] and locations[fmt]["image"])
                for fmt in usable}
    if len(usable) >= 2 and len(set(patterns.values())) > 1:
        candidates.append({
            "kind": "cover_inconsistent", "severity": "medium",
            "format": "/".join(usable), "page": None, "file": "",
            "snippet": "",
            "detail": "三格式封面不一致：{}".format(
                "，".join("{}={}".format(fmt, "有" if patterns[fmt] else "无")
                          for fmt in usable)),
        })
    epub_info = locations.get("epub")
    if (epub_info is not None and not epub_info.get("error")
            and epub_info.get("cover_xhtml")
            and epub_info.get("nav_has_cover") is False):
        candidates.append({
            "kind": "cover_not_in_nav", "severity": "low",
            "format": "epub", "page": None, "file": epub_info["file"],
            "snippet": "",
            "detail": "封面 xhtml（{}）存在但 nav 里没有封面入口".format(
                epub_info["cover_xhtml"]),
        })
    source_paths = _cover_source_paths(ctx)
    source_present = any(path.is_file() for path in source_paths)
    if not source_present and any(patterns.values()):
        candidates.append({
            "kind": "cover_missing_source", "severity": "medium",
            "format": "", "page": None, "file": "", "snippet": "",
            "detail": "三格式有封面，但 workdir/run_dir/md|tex|epub images "
                      "的 cover.jpg 候选都不存在（下次重渲染可能丢封面）",
        })
    counts = {}
    for candidate in candidates:
        counts[candidate["kind"]] = counts.get(candidate["kind"], 0) + 1
    capped = _cap_candidates(candidates, max_candidates)
    note = _COVER_GUARD_NOTE
    if notes:
        note = note + "本轮说明：" + "；".join(notes)
    return {
        "candidates": capped,
        "counts": counts,
        "total": len(candidates),
        "truncated": len(candidates) > max_candidates,
        "scope": {
            "formats_present": usable,
            "artifacts": {
                fmt: {"file": locations[fmt]["file"],
                      "cover_reference": bool(locations[fmt]["reference"]),
                      "cover_image": bool(locations[fmt]["image"])}
                for fmt in usable
            },
            "source_image": [str(path) for path in source_paths if path.is_file()],
            "source_image_candidates": [str(path) for path in source_paths],
            "max_candidates": max_candidates,
        },
        "note": note,
    }


# ---- jp_proofread ---------------------------------------------------------

_JP_PROOFREAD_NOTE = (
    "日文 OCR 校对（只报候选，需人工判断）：①年号年份越界 = 明治/大正/昭和/平成/令和 + "
    "漢数字年份解析后 >64 或 =0（疑似掉首「一」，如 九〇一年）；②漢数字年份上下文里的"
    "拉丁 O/o（如 昭和O九年、一九六O）与混入的阿拉伯 0；③段内「」『』只有闭引号没有开引号"
    "（close-only，逐段候选，不是错误断言）。注：连续长引文/跨页引用/跨段对话的闭引号可能"
    "合法，需看上下文；常见异体字等无确定性依据的混淆不报（不堆噪声）。高严重度在前；只读。"
)

_JP_ERA_YEAR_MAX = 64  # 昭和 64 年是已知最长年号年数；超过多为 OCR 掉字
_JP_YEAR_CHARS = "〇零一二三四五六七八九元０-９0-9"
_JP_DIGITS = {
    "〇": 0, "零": 0, "一": 1, "二": 2, "三": 3, "四": 4, "五": 5,
    "六": 6, "七": 7, "八": 8, "九": 9, "元": 1,
    "０": 0, "１": 1, "２": 2, "３": 3, "４": 4, "５": 5,
    "６": 6, "７": 7, "８": 8, "９": 9,
    "0": 0, "1": 1, "2": 2, "3": 3, "4": 4, "5": 5,
    "6": 6, "7": 7, "8": 8, "9": 9,
}
_JP_ERA_RE = re.compile(
    r"(明治|大正|昭和|平成|令和)([" + _JP_YEAR_CHARS + r"Oo]{1,4})(?=年|[）)])")
_JP_WESTERN_RE = re.compile(
    r"([" + _JP_YEAR_CHARS + r"Oo]{3,4})[（(](明治|大正|昭和|平成|令和)")


def _jp_number(raw):
    """漢数字/全角/ASCII 数字串 → int；含非数字字符（O 等）返回 None。"""
    value = 0
    for char in raw:
        digit = _JP_DIGITS.get(char)
        if digit is None:
            return None
        value = value * 10 + digit
    return value


def _jp_year_findings(text):
    """返回年号/西历年候选 [(kind, severity, detail, extra)]（确定性模式，不猜）。"""
    out = []
    for match in _JP_ERA_RE.finditer(text):
        era, raw = match.group(1), match.group(2)
        if re.search(r"[Oo]", raw):
            out.append(("latin_o_in_year", "high",
                        "年号年份里出现拉丁 O/o（应为漢数字「〇」）：{}{}".format(era, raw),
                        {"era": era, "year_text": raw}))
            continue
        if re.search(r"[0０]", raw):
            out.append(("digit_in_kanji_year", "medium",
                        "年号年份里混入阿拉伯数字 0：{}{}".format(era, raw),
                        {"era": era, "year_text": raw}))
            continue
        value = _jp_number(raw)
        if value is None:
            continue
        if value == 0 or value > _JP_ERA_YEAR_MAX:
            out.append(("era_year_out_of_range", "high",
                        "年号年份越界：{}{} = {}（疑似 OCR 掉首「一」或数字拼错）".format(
                            era, raw, value),
                        {"era": era, "year_text": raw, "year": value}))
    for match in _JP_WESTERN_RE.finditer(text):
        raw, era = match.group(1), match.group(2)
        if re.search(r"[Oo]", raw):
            out.append(("latin_o_in_year", "high",
                        "西历漢数字年份里出现拉丁 O/o（应为「〇」）：{}（后面跟 {}）".format(
                            raw, era),
                        {"era": era, "year_text": raw}))
            continue
        if re.search(r"[0０]", raw):
            out.append(("digit_in_kanji_year", "medium",
                        "西历漢数字年份里混入阿拉伯数字 0：{}".format(raw),
                        {"era": era, "year_text": raw}))
            continue
        value = _jp_number(raw)
        if value is None:
            continue
        if len(raw) == 3:
            out.append(("western_year_out_of_range", "high",
                        "3 位漢数字年份 {} = {}（疑似掉首「一」/「二」，如 九〇一 应为 一九〇一）".format(
                            raw, value),
                        {"era": era, "year_text": raw, "year": value}))
        elif len(raw) == 4 and not (1800 <= value <= 2100):
            out.append(("western_year_out_of_range", "medium",
                        "4 位漢数字年份 {} = {} 超出常见年谱范围（1800-2100）".format(
                            raw, value),
                        {"era": era, "year_text": raw, "year": value}))
    return out


def _jp_quote_counts(text):
    return [{"pair": "「」", "open": "「", "close": "」"},
            {"pair": "『』", "open": "『", "close": "』"}]


def _jp_proofread_impl(ctx, params):
    max_candidates = optional_int(params, "max_candidates", 200, minimum=1)
    try:
        blocks = ctx.popo_blocks
    except BcaError as exc:
        return {
            "candidates": [], "counts": {}, "total": 0, "truncated": False,
            "scope": {"blocks_scanned": 0, "pages": 0,
                      "max_candidates": max_candidates},
            "note": _JP_PROOFREAD_NOTE + "popo_blocks 不可读（{}）：跳过（软失败）".format(
                _clip(str(exc), 120)),
        }
    notes = []
    candidates = []
    blocks_scanned = 0
    pages = set()
    for block in blocks or []:
        if not isinstance(block, dict):
            continue
        if block.get("type") not in ("text", "page_footnote"):
            continue
        content = block.get("content")
        if not isinstance(content, str) or not content.strip():
            continue
        blocks_scanned += 1
        page = _block_page(block)
        if page is not None:
            pages.add(page)
        text = _display(content)
        for kind, severity, detail, extra in _jp_year_findings(text):
            candidate = {
                "kind": kind, "severity": severity, "page": page,
                "block_id": block.get("id"), "snippet": _clip(text, 160),
                "detail": detail,
            }
            candidate.update(extra)
            candidates.append(candidate)
        for pair in _jp_quote_counts(text):
            open_count = text.count(pair["open"])
            close_count = text.count(pair["close"])
            if close_count > open_count:
                candidates.append({
                    "kind": "close_only_quote", "severity": "low", "page": page,
                    "block_id": block.get("id"), "snippet": _clip(text, 160),
                    "pair": pair["pair"],
                    "open_count": open_count,
                    "close_count": close_count,
                    "detail": "{} 只有闭引号 {} 个、开引号 {} 个"
                              "（可能跨段/跨页引用，需人工判断）".format(
                                  pair["pair"], close_count, open_count),
                })
    if blocks_scanned == 0:
        notes.append("没有可校对的 text 块")
    severity_rank = {"high": 0, "medium": 1, "low": 2}
    candidates.sort(key=lambda item: (
        severity_rank.get(item["severity"], 3),
        item["page"] or 0,
        item["block_id"] if isinstance(item["block_id"], int) else -1,
        item["kind"],
    ))
    counts = {}
    for candidate in candidates:
        counts[candidate["kind"]] = counts.get(candidate["kind"], 0) + 1
    capped = candidates[:max_candidates]  # 高严重度在前：截断也先保住年号类
    note = _JP_PROOFREAD_NOTE
    if notes:
        note = note + "本轮说明：" + "；".join(notes)
    return {
        "candidates": capped,
        "counts": counts,
        "total": len(candidates),
        "truncated": len(candidates) > max_candidates,
        "scope": {"blocks_scanned": blocks_scanned,
                  "pages": len(pages),
                  "max_candidates": max_candidates},
        "note": note,
    }


_TABLE_STRUCTURE_NOTE = (
    "表格结构体检（只读、只报候选、失败方向=少报）：解析 popo table 块的 HTML 表结构，"
    "kinds：table_colspan_over_header（数据行 colspan 跨过表头独立列，表头与数据无法对齐，high）/ "
    "table_row_column_mismatch（数据行有效列数与表头不一致，medium）/ "
    "table_empty_column（表头有标题但整列为空，数据可能错位/漏提取，medium）。"
    "只比结构不判语义；表头自身带 colspan 的合并表头（多级表头）不报；列数<2 或不足 2 行不报；"
    "只报候选、绝不改盘；表格修复/兜底（原表图或重排数据）属 C1 后续需开发者批准的写操作。"
)


def _table_structure_impl(ctx, params):
    max_candidates = optional_int(params, "max_candidates", 100, minimum=1)
    try:
        blocks = ctx.popo_blocks
    except BcaError as exc:
        return {
            "candidates": [], "counts": {}, "total": 0, "truncated": False,
            "scope": {"tables_scanned": 0, "pages": 0, "max_candidates": max_candidates},
            "note": _TABLE_STRUCTURE_NOTE + "popo_blocks 不可读（{}）：跳过（软失败）".format(
                _clip(str(exc), 120)),
        }
    from bs4 import BeautifulSoup
    candidates = []
    tables_scanned = 0
    pages = set()
    for block in blocks or []:
        if not isinstance(block, dict) or block.get("type") != "table":
            continue
        content = block.get("content")
        if not isinstance(content, str) or "<table" not in content.lower():
            continue
        tables_scanned += 1
        page = _block_page(block)
        if page is not None:
            pages.add(page)
        try:
            soup = BeautifulSoup(content, "html.parser")
        except Exception:  # noqa: BLE001 —— 解析失败按"少报"跳过
            continue
        raw_rows = []
        for tr in soup.find_all("tr"):
            cells = tr.find_all(["td", "th"], recursive=False)
            if not cells:
                cells = tr.find_all(["td", "th"])
            row = []
            for cell in cells:
                def _span(attr, default=1):
                    try:
                        value = int(cell.get(attr) or default)
                    except (TypeError, ValueError):
                        value = default
                    return max(1, min(value, 50))
                row.append({"colspan": _span("colspan"), "rowspan": _span("rowspan"),
                            "text": _display(cell.get_text(" ", strip=True)),
                            "start": None})
            raw_rows.append(row)
        if len(raw_rows) < 2:
            continue
        header = raw_rows[0]
        if sum(cell["colspan"] for cell in header) < 2:
            continue
        header_has_span = any(cell["colspan"] > 1 for cell in header)
        # rowspan/colspan 展开成网格：grid[r][c] = 文本（rowspan 覆盖格重复文本，
        # 只用于"该列是否有内容"的判断；不参与逐列语义对齐）。
        grid = []
        for ri, row in enumerate(raw_rows):
            while len(grid) <= ri:
                grid.append([])
            ci = 0
            for cell in row:
                while ci < len(grid[ri]) and grid[ri][ci] is not None:
                    ci += 1
                cell["start"] = ci
                for dr in range(cell["rowspan"]):
                    r = ri + dr
                    while len(grid) <= r:
                        grid.append([])
                    for dc in range(cell["colspan"]):
                        idx = ci + dc
                        while len(grid[r]) <= idx:
                            grid[r].append(None)
                        grid[r][idx] = cell["text"]
                ci += cell["colspan"]
        ncols = max((len(row) for row in grid), default=0)
        if ncols < 2:
            continue
        for row in grid:
            while len(row) < ncols:
                row.append(None)
        header_filled = sum(1 for cell in grid[0] if cell is not None)
        if header_filled < 2:
            continue
        row_filled = [sum(1 for cell in row if cell is not None) for row in grid]
        header_texts = [cell for cell in grid[0] if cell]
        if len(header_texts) < 2:
            continue
        data_rows = raw_rows[1:]
        data_colspans = [cell["colspan"] for row in data_rows for cell in row]
        extra = {
            "page": page,
            "block_id": block.get("id"),
            "header_cols": header_filled,
            "n_rows": len(raw_rows),
            "row_filled": row_filled[:12],
            "max_data_colspan": max(data_colspans) if data_colspans else 1,
            "header": header_texts[:8],
        }
        # 规则 1：数据行 colspan 跨过多个表头列（信息无法与表头逐列对齐）→ high。
        # 不能只看"有效列数"：colspan=3 会保持总列数与表头相同，但把三列语义挤进一格
        # （hanyu p70 实测）；用 colspan 覆盖的表头列中非空标题个数判定。
        span_over_labels = 0
        for row in data_rows:
            for cell in row:
                if cell["colspan"] >= 2 and isinstance(cell["start"], int):
                    labels = [t for t in grid[0][cell["start"]:cell["start"] + cell["colspan"]]
                              if t]
                    if len(labels) >= 2:
                        span_over_labels += 1
        merged_over_header = (not header_has_span and header_filled >= 3
                              and span_over_labels > 0)
        if merged_over_header:
            extra["span_over_labels"] = span_over_labels
            candidates.append({
                "kind": "table_colspan_over_header", "severity": "high",
                "block_id": block.get("id"), "page": page,
                "snippet": _clip(" / ".join(header_texts), 160),
                "detail": "数据行 colspan 跨过多个表头列（表头 {} 列，共 {} 处）："
                          "表头与数据无法逐列对齐".format(header_filled, span_over_labels),
                "evidence": extra,
            })
            continue  # 同一张表不重复报后续规则（失败方向=少报）
        # 规则 2：行覆盖列数与表头不一致（rowspan 已展开，避免合并单元格假阳性）→ medium
        mismatched = [count for count in row_filled[1:] if count != header_filled]
        if mismatched or any(len(row) > header_filled for row in grid[1:]):
            candidates.append({
                "kind": "table_row_column_mismatch", "severity": "medium",
                "block_id": block.get("id"), "page": page,
                "snippet": _clip(" / ".join(header_texts), 160),
                "detail": "表头 {} 列，数据行覆盖列数 {}".format(
                    header_filled, sorted(set(mismatched))[:6] or "超出表头"),
                "evidence": extra,
            })
            continue
        # 规则 3：表头非空但整列为空（数据错位/漏提取）→ medium
        empty_cols = [ci for ci in range(header_filled)
                      if grid[0][ci] and all(not grid[ri][ci] for ri in range(1, len(grid)))]
        if empty_cols:
            candidates.append({
                "kind": "table_empty_column", "severity": "medium",
                "block_id": block.get("id"), "page": page,
                "snippet": _clip(" / ".join(header_texts), 160),
                "detail": "表头有标题但整列为空（数据可能错位/漏提取）：列 {}".format(
                    [grid[0][ci] for ci in empty_cols][:6]),
                "evidence": extra,
            })
    severity_rank = {"high": 0, "medium": 1, "low": 2}
    candidates.sort(key=lambda item: (
        severity_rank.get(item["severity"], 3),
        item["page"] or 0,
        item["block_id"] if isinstance(item["block_id"], int) else -1,
        item["kind"],
    ))
    counts = {}
    for candidate in candidates:
        counts[candidate["kind"]] = counts.get(candidate["kind"], 0) + 1
    note = _TABLE_STRUCTURE_NOTE
    if tables_scanned == 0:
        note += "popo 块表里没有 table 块（或不可解析）：跳过（软失败）"
    return {
        "candidates": _cap_candidates(candidates, max_candidates),
        "counts": counts,
        "total": len(candidates),
        "truncated": len(candidates) > max_candidates,
        "scope": {"tables_scanned": tables_scanned, "pages": len(pages),
                  "max_candidates": max_candidates},
        "note": note,
    }


# ---------------------------------------------------------------------------
# 2026-11-01 生成失败伪文字清理能力（用户批准方向；政策见
# docs/BCA-修复边界与责任分层.md §4.1）：pseudo_text
#
# 只读检测"生成失败伪文字"候选（OCR 把图片内文字写成正文 / 幻觉循环 / 乱码串），
# 供 BCA 用页图复核后走 popo_remove 归档删除（图片缺失时先 pdf_crop_image +
# popo_insert(mode=image) 兜底原图）。本 check 只报候选、绝不写盘、失败方向=少报：
# - 短文本 / 正常图注 / 正常署名的 image_overlap 不报（长文本或文字已可疑才报）；
# - 正常日文书（structure.metadata.language=ja）不报假名信号；语言未知只报"几乎全假名"；
# - 无 PDF / 该页无文字层 / PDF 不可读 → pdf_text_mismatch 跳过（ok=true + note，不算失败）；
# - 证据不足（页图/PDF 读不到、阈值模糊）→ 不报，不猜。
# ---------------------------------------------------------------------------

_PSEUDO_TEXT_NOTE = (
    "生成失败伪文字候选（只读、只报候选、失败方向=少报）。kinds："
    "image_overlap（text 块 bbox 被同页 image 块覆盖 ≥80%，且文本 ≥60 字或已出现其它可疑信号；"
    "短图注/摄影署名/ISBN/表格单元等合法内容不报）/ ngram_loop（同一 n-gram 循环重复 ≥4 次且覆盖 "
    "≥60%，给重复单元/次数/覆盖率；纯符号/单字符循环不报）/ char_run（非拉丁同字符长串 / "
    "U+FFFD·控制符 / CJK 低唯一字符率）/ kana_noise（中文书里出现假名且含平假名；"
    "日文书与片假名专名不误伤）/ mojibake（经典乱码组合）/ "
    "pdf_text_mismatch（给了真值 PDF 且该页有文字层，但块文本在文字层找不到 + 块位于图片区域内 "
    "→ 强信号）。候选带 page/block_id/bbox/snippet/len/kinds/confidence/overlap/evidence；"
    "一个候选可命中多个 kind（counts 各项之和可能大于 total）。"
    "删除属写操作：必须由 BCA 用页图复核后走 popo_remove 归档（本 check 绝不改盘）。"
)

#: text bbox 被同页 image bbox 覆盖多少比例才算"位于图片区域内"（失败方向=少报）
_PSEUDO_IMAGE_OVERLAP_MIN = 0.80
#: 图片区域内多长的文本才单独构成可疑（短文本多是图注/署名/ISBN/表格单元 → 不报）
_PSEUDO_IMAGE_TEXT_LONG = 60
#: 同字符连续重复的最小长度（只对非拉丁字符生效：英文里 "Yeahhhhhh" 这类语气拖长是
#: 正常文字，不能当乱码串；CJK/假名/符号长串才是可疑信号）
_PSEUDO_CHAR_RUN_MIN = 6
#: 低唯一字符率：文本长度下限 / 唯一字符率上限 / CJK 占比下限
#: （拉丁字母只有 26 个，英文正文唯一字符率天然 ≤0.3——按字符集唯一率判会整本误报
#: defend/born/qft 实测；失败方向=少报，该信号只对 CJK 文本生效且阈值取很低的 0.15：
#: 正常中文段落唯一字符率常 0.25-0.45，密度高的目录/表格也不该报）
_PSEUDO_UNIQUE_MIN_LEN = 20
_PSEUDO_UNIQUE_RATIO_MAX = 0.15
_PSEUDO_UNIQUE_CJK_RATIO = 0.50
#: n-gram 循环：候选单元长度（字）/ 最少重复次数 / 重复覆盖比例
#: （加严到"单元 ≥6 字、≥4 次、覆盖 ≥60%"：4 字以内/3 次的重复在正常文字里太常见
#: ——电话号、目录点线、排比句、对话重复都会误报；纯符号单元与单字符循环不算）
_PSEUDO_NGRAM_SIZES = (6, 8, 10, 12)
_PSEUDO_NGRAM_MIN_COUNT = 4
_PSEUDO_NGRAM_MIN_COVERAGE = 0.60
#: 假名：中文书里 >=2 个假名且占比 >=5% 且**含平假名**才报（书目里的日文书名多为
#: 片假名专名，不算乱码；语言未知时只报"假名占比 >=50%"）
_PSEUDO_KANA_MIN_COUNT = 2
_PSEUDO_KANA_ZH_RATIO = 0.05
_PSEUDO_KANA_UNKNOWN_RATIO = 0.50
#: 平假名（判断"是不是日文书写"而非专名；kana_noise 需要平假名证据）
_HIRAGANA_RE = re.compile(r"[\u3041-\u3096\u309d\u309e]")
#: n-gram 循环单元必须含字母/数字/假名/汉字（纯符号单元=目录点线/下划线/省略号，不报）
_PSEUDO_LOOP_MEANINGFUL_RE = re.compile(
    r"[0-9a-zA-Z\u3041-\u30ff\u3400-\u4dbf\u4e00-\u9fff]")
#: 正常日文书写语言（这些语言的书不报假名信号，避免误伤）
_PSEUDO_JP_LANGS = ("ja", "jp", "jpn", "japanese")
#: mojibake：C1 控制符个数 / 已知乱码组合
_PSEUDO_MOJIBAKE_MIN = 2
_PSEUDO_MOJIBAKE_KNOWN = ("锟斤拷", "ï¿½", "\ufffd\ufffd", "Ã©", "Ã¨", "â€™", "â€œ")
#: PDF 文字层对照：页面文字层短于该长度 = 无文字层（跳过）；块文本 8-gram 命中覆盖 < 50% = 找不到
_PSEUDO_PDF_TEXT_MIN = 30
_PSEUDO_PDF_GRAM = 8
_PSEUDO_PDF_COVERAGE_MIN = 0.50

_PSEUDO_CONF_RANK = {"high": 0, "medium": 1, "low": 2}

#: 假名（平/片假名 + 长音 + 半角片假名）
_KANA_RE = re.compile(r"[\u3041-\u3096\u30a1-\u30fa\u30fc\u309d\u309e\u30fd\u30fe\uff66-\uff9d]")
#: CJK 汉字（低唯一字符率信号的前置条件，避免误伤拉丁字母文本）
_CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")
#: 替换符 / NUL / C0 控制符（正文里出现即损坏）
_CORRUPT_CHARS = ("\ufffd", "\uffff", "\x00")
_CONTROL_RE = re.compile(r"[\x01-\x08\x0b\x0c\x0e-\x1f\x7f]")
#: 经典 UTF-8↔Latin-1 mojibake 的 C1 控制符
_C1_RE = re.compile(r"[\u0080-\u009f]")
#: CJK/假名/ASCII 字母数字以外的字符（PDF 文字层对照用）
_PSEUDO_CORE_STRIP_RE = re.compile(
    r"[^0-9a-z\u3041-\u30ff\u3400-\u4dbf\u4e00-\u9fff]")


def _pseudo_bbox(block):
    """块归一化 bbox（0..1、左上原点）；非法/缺省返回 None（不判 overlap）。"""
    bbox = block.get("bbox") if isinstance(block, dict) else None
    if not isinstance(bbox, (list, tuple)) or len(bbox) != 4:
        return None
    try:
        coords = [float(value) for value in bbox]
    except (TypeError, ValueError):
        return None
    if not all(0.0 <= value <= 1.0 for value in coords):
        return None
    x0, y0, x1, y1 = coords
    if x1 <= x0 or y1 <= y0:
        return None
    return coords


def _pseudo_area(bbox):
    return (bbox[2] - bbox[0]) * (bbox[3] - bbox[1])


def _pseudo_overlap(text_bbox, image_bbox):
    """text bbox 被 image bbox 覆盖的比例（交集 / text 面积，0..1）。"""
    width = min(text_bbox[2], image_bbox[2]) - max(text_bbox[0], image_bbox[0])
    height = min(text_bbox[3], image_bbox[3]) - max(text_bbox[1], image_bbox[1])
    if width <= 0 or height <= 0:
        return 0.0
    return (width * height) / _pseudo_area(text_bbox)


def _pseudo_image_blocks(blocks):
    """{page -> [{id, bbox}]}：可参与 image_overlap 判定的 image 块。"""
    mapping = defaultdict(list)
    for block in blocks or []:
        if not isinstance(block, dict) or block.get("type") != "image":
            continue
        page = _block_page(block)
        bbox = _pseudo_bbox(block)
        if page is None or bbox is None:
            continue
        mapping[page].append({"id": block.get("id"), "bbox": bbox})
    return mapping


def _pseudo_char_run(text):
    """char_run 信号：同字符长串 / 损坏字符 / 低唯一字符率；无信号返回 None。"""
    compact = _WS_RE.sub("", text)
    if not compact:
        return None
    info = {}
    best_char, best_len, cur_char, cur_len = "", 0, "", 0
    for char in compact:
        if char == cur_char:
            cur_len += 1
        else:
            cur_char, cur_len = char, 1
        if cur_len > best_len:
            best_char, best_len = cur_char, cur_len
    # 同字符长串只对非拉丁字符生效（英文 "Yeahhhhhh" 这类语气拖长是正常文字）
    if best_len >= _PSEUDO_CHAR_RUN_MIN and ord(best_char) > 0x7F:
        info["run_char"] = best_char
        info["run_len"] = best_len
    corrupt = sum(compact.count(char) for char in _CORRUPT_CHARS)
    corrupt += len(_CONTROL_RE.findall(compact))
    if corrupt:
        info["corrupt_chars"] = corrupt
        info["corrupt_ratio"] = round(corrupt / len(compact), 3)
    # 低唯一字符率只对 CJK 文本生效（拉丁字母表太小，正常英文会全部误报）
    cjk_ratio = len(_CJK_RE.findall(compact)) / len(compact)
    if (len(compact) >= _PSEUDO_UNIQUE_MIN_LEN
            and cjk_ratio >= _PSEUDO_UNIQUE_CJK_RATIO):
        unique_ratio = len(set(compact)) / len(compact)
        if unique_ratio <= _PSEUDO_UNIQUE_RATIO_MAX:
            info["unique_ratio"] = round(unique_ratio, 3)
    return info or None


def _pseudo_ngram_loop(text):
    """ngram_loop 信号：同一 n-gram 重复 >=3 次且覆盖 >=40% 文本；返回单元/次数/覆盖率。"""
    compact = _WS_RE.sub("", text)
    if len(compact) < 12:
        return None
    best_key = None
    best_info = None
    for size in _PSEUDO_NGRAM_SIZES:
        counts = {}
        for start in range(len(compact) - size + 1):
            unit = compact[start:start + size]
            counts[unit] = counts.get(unit, 0) + 1
        for unit, count in counts.items():
            if count < _PSEUDO_NGRAM_MIN_COUNT:
                continue
            coverage = count * size / len(compact)
            if coverage < _PSEUDO_NGRAM_MIN_COVERAGE:
                continue
            if len(set(unit)) <= 1:
                continue  # 单字符循环（hhhhhh）不是 n-gram 信号，由 char_run 负责
            if not _PSEUDO_LOOP_MEANINGFUL_RE.search(unit):
                continue  # 纯符号单元（..... / ____ / ……）= 目录点线/下划线，不报
            key = (coverage, size, count)
            if best_key is None or key > best_key:
                best_key = key
                best_info = {"unit": unit, "count": count, "size": size,
                             "coverage": round(coverage, 3)}
    return best_info


def _pseudo_kana_noise(text, language):
    """kana_noise 信号：中文书里出现假名（正常日文书跳过；语言未知只报几乎全假名）。"""
    compact = _WS_RE.sub("", text)
    if not compact:
        return None
    kana_count = len(_KANA_RE.findall(compact))
    if not kana_count:
        return None
    hiragana_count = len(_HIRAGANA_RE.findall(compact))
    ratio = kana_count / len(compact)
    lang = (language or "").strip().lower()
    if lang in _PSEUDO_JP_LANGS:
        return None  # 正常日文书：不报（不误伤）
    if hiragana_count < _PSEUDO_KANA_MIN_COUNT:
        # 只有片假名专名（书目里的日文书名/品牌名）不算"日文乱码正文" → 少报
        return None
    if lang:
        if kana_count < _PSEUDO_KANA_MIN_COUNT or ratio < _PSEUDO_KANA_ZH_RATIO:
            return None
        return {"kana_count": kana_count, "hiragana_count": hiragana_count,
                "ratio": round(ratio, 3), "language": lang}
    if ratio < _PSEUDO_KANA_UNKNOWN_RATIO:
        return None
    return {"kana_count": kana_count, "hiragana_count": hiragana_count,
            "ratio": round(ratio, 3), "language": ""}


def _pseudo_mojibake(text):
    """mojibake 信号：C1 控制符或经典乱码组合；拿不准不报。"""
    compact = _WS_RE.sub("", text)
    if not compact:
        return None
    c1_count = len(_C1_RE.findall(compact))
    known = sum(compact.count(token) for token in _PSEUDO_MOJIBAKE_KNOWN)
    hits = c1_count + known
    if hits < _PSEUDO_MOJIBAKE_MIN:
        return None
    tiny = "锟斤拷" in compact or "ï¿½" in compact
    if not tiny and hits / len(compact) < 0.1:
        return None
    return {"mojibake_chars": hits, "ratio": round(hits / len(compact), 3)}


def _pseudo_pdf_page_text(doc, page):
    """读 PDF 某页文字层（压白折叠）；越界/读失败返回 None（无法判定，不猜）。"""
    if page < 1 or page > doc.page_count:
        return None
    try:
        return _norm(doc[page - 1].get_text("text") or "")
    except Exception:  # noqa: BLE001 —— 单页读失败按"无法判定"处理
        return None


def _pseudo_pdf_coverage(block_text, page_text):
    """块文本在页文字层里的 8-gram 命中覆盖率；无法判定（无文字层/文本太短）返回 None。"""
    if not page_text or len(page_text) < _PSEUDO_PDF_TEXT_MIN:
        return None
    core = _PSEUDO_CORE_STRIP_RE.sub("", _norm(block_text))
    if len(core) < _PSEUDO_PDF_GRAM * 2:
        return None
    grams = [core[start:start + _PSEUDO_PDF_GRAM]
             for start in range(0, len(core) - _PSEUDO_PDF_GRAM + 1, _PSEUDO_PDF_GRAM)]
    if not grams:
        return None
    hits = sum(1 for gram in grams if gram in page_text)
    return hits / len(grams)


def _pseudo_confidence(kinds, info):
    """候选置信度：pdf 强信号/强循环/假名占比高/长乱码串 → high；纯 overlap/乱码 → medium。"""
    if "pdf_text_mismatch" in kinds:
        return "high"
    kana = info.get("kana_noise") or {}
    if "kana_noise" in kinds:
        if kana.get("ratio", 0) >= 0.20 or kana.get("kana_count", 0) >= 3:
            return "high"
        return "medium"
    ngram = info.get("ngram_loop") or {}
    if ngram.get("coverage", 0) >= _PSEUDO_PDF_COVERAGE_MIN:
        return "high"
    char_run = info.get("char_run") or {}
    if (char_run.get("run_len") or 0) >= 10 or char_run.get("corrupt_chars") \
            or char_run.get("unique_ratio") is not None:
        return "high"
    if "image_overlap" in kinds or "mojibake" in kinds:
        return "medium"
    return "low"


def _pseudo_detail(kinds, info, overlap, image_ids):
    """候选证据的一句话摘要（人类读）。"""
    parts = []
    if "image_overlap" in kinds:
        parts.append("位于同页图片区域内（overlap={:.2f}，image_ids={}）".format(
            overlap, image_ids or "无"))
    if "ngram_loop" in kinds:
        loop = info["ngram_loop"]
        parts.append("n-gram 循环：单元 {!r} ×{}（覆盖 {:.0%}）".format(
            _clip(loop["unit"], 24), loop["count"], loop["coverage"]))
    if "char_run" in kinds:
        run = info["char_run"]
        bits = []
        if "run_len" in run:
            bits.append("同字符 {!r} ×{}".format(_clip(run["run_char"], 4), run["run_len"]))
        if "corrupt_chars" in run:
            bits.append("损坏字符 {} 个（{:.0%}）".format(
                run["corrupt_chars"], run.get("corrupt_ratio", 0)))
        if "unique_ratio" in run:
            bits.append("唯一字符率 {:.0%}".format(run["unique_ratio"]))
        parts.append("；".join(bits))
    if "kana_noise" in kinds:
        kana = info["kana_noise"]
        parts.append("假名噪声：{:.0%} 假名（{} 个，language={}）".format(
            kana["ratio"], kana["kana_count"], kana["language"] or "未知"))
    if "mojibake" in kinds:
        moji = info["mojibake"]
        parts.append("乱码字符 {} 个（{:.0%}）".format(
            moji["mojibake_chars"], moji["ratio"]))
    if "pdf_text_mismatch" in kinds:
        pdf = info["pdf_text_mismatch"]
        parts.append("PDF 文字层找不到该块文本（8-gram 命中 {:.0%}，页文字层 {} 字）".format(
            pdf["coverage"], pdf["page_text_chars"]))
    return "；".join(parts)


def _pseudo_text_impl(ctx, params):
    pages = optional_int_list(params, "pages")
    min_len = optional_int(params, "min_len", 6, minimum=1)
    max_candidates = optional_int(params, "max_candidates", 200, minimum=1)
    use_pdf_text = optional_bool(params, "use_pdf_text", True)

    try:
        blocks = ctx.popo_blocks
    except BcaError as exc:  # 块表缺失 → 软失败（只读巡检不猜）
        return {
            "candidates": [], "counts": {}, "total": 0, "truncated": False,
            "scope": {"book": ctx.book, "workdir": str(ctx.workdir),
                      "blocks_scanned": 0, "pages": 0, "image_blocks": 0,
                      "language": None, "pdf": None, "pdf_text_pages": 0,
                      "min_len": min_len, "max_candidates": max_candidates},
            "note": _PSEUDO_TEXT_NOTE + "本轮说明：popo_blocks 不可读（{}）：跳过（软失败）".format(
                _clip(str(exc), 120)),
        }

    notes = []
    language = ""
    try:
        structure = ctx.structure
    except BcaError as exc:
        structure = {}
        notes.append("structure 不可读（{}）：语言未知（假名信号按保守口径）".format(
            _clip(str(exc), 120)))
    metadata = structure.get("metadata") if isinstance(structure, dict) else None
    if isinstance(metadata, dict) and isinstance(metadata.get("language"), str):
        language = metadata["language"].strip().lower()

    page_filter = set(pages or ())
    image_by_page = _pseudo_image_blocks(blocks)
    image_count = sum(len(items) for items in image_by_page.values())

    pdf_path = ctx.pdf_path
    pdf_doc = None
    if use_pdf_text:
        if pdf_path is None:
            notes.append("未配置真值 PDF：跳过 pdf_text_mismatch（软失败，不算检测失败）")
        else:
            try:
                pdf_doc = open_pdf(pdf_path)
            except BcaError as exc:
                notes.append("真值 PDF 不可读（{}）：跳过 pdf_text_mismatch".format(
                    _clip(str(exc), 120)))
    pdf_text_cache = {}
    pdf_text_pages = 0
    blocks_scanned = 0
    pages_seen = set()
    candidates = []

    try:
        for block in blocks or []:
            if not isinstance(block, dict):
                continue
            if block.get("type") not in ("text", "page_footnote"):
                continue
            content = block.get("content")
            if not isinstance(content, str) or not content.strip():
                continue
            page = _block_page(block)
            if page is None:
                continue
            if page_filter and page not in page_filter:
                continue
            display = _display(content)
            if len(display) < min_len:
                continue
            blocks_scanned += 1
            pages_seen.add(page)

            kinds = []
            info = {}
            char_run = _pseudo_char_run(display)
            if char_run:
                kinds.append("char_run")
                info["char_run"] = char_run
            ngram_loop = _pseudo_ngram_loop(display)
            if ngram_loop:
                kinds.append("ngram_loop")
                info["ngram_loop"] = ngram_loop
            kana_noise = _pseudo_kana_noise(display, language)
            if kana_noise:
                kinds.append("kana_noise")
                info["kana_noise"] = kana_noise
            mojibake = _pseudo_mojibake(display)
            if mojibake:
                kinds.append("mojibake")
                info["mojibake"] = mojibake

            # image_overlap：只在"长文本或文字已可疑"时计入（短图注/署名/ISBN 不报）
            bbox = _pseudo_bbox(block)
            overlap = 0.0
            image_ids = []
            if bbox is not None:
                for image in image_by_page.get(page, ()):
                    ratio = _pseudo_overlap(bbox, image["bbox"])
                    if ratio > overlap:
                        overlap = ratio
                        image_ids = [image["id"]]
                    elif ratio == overlap and ratio > 0:
                        image_ids.append(image["id"])
                if overlap >= _PSEUDO_IMAGE_OVERLAP_MIN and (
                        len(display) >= _PSEUDO_IMAGE_TEXT_LONG or kinds):
                    kinds.insert(0, "image_overlap")
                    info["image_overlap"] = {
                        "ratio": round(overlap, 3),
                        "image_ids": [item for item in image_ids if item is not None],
                    }

            if not kinds:
                continue

            # pdf_text_mismatch：仅对"位于图片区域内"的候选做（文字层无该文本 = 强信号）
            if "image_overlap" in kinds and pdf_doc is not None:
                if page not in pdf_text_cache:
                    pdf_text_cache[page] = _pseudo_pdf_page_text(pdf_doc, page)
                page_text = pdf_text_cache[page]
                coverage = _pseudo_pdf_coverage(display, page_text)
                if coverage is not None:
                    info["pdf_text_mismatch"] = {
                        "page": page,
                        "coverage": round(coverage, 3),
                        "page_text_chars": len(page_text),
                    }
                    if coverage < _PSEUDO_PDF_COVERAGE_MIN:
                        kinds.append("pdf_text_mismatch")

            confidence = _pseudo_confidence(kinds, info)
            candidates.append({
                "page": page,
                "block_id": block.get("id"),
                "type": block.get("type"),
                "bbox": [round(value, 4) for value in bbox] if bbox else None,
                "snippet": _clip(display, 160),
                "len": len(display),
                "kinds": kinds,
                "confidence": confidence,
                "overlap": round(overlap, 3) if overlap else None,
                "image_ids": [item for item in image_ids if item is not None],
                "detail": _pseudo_detail(kinds, info, overlap, image_ids),
                "evidence": {
                    "page": page,
                    "block": {
                        "id": block.get("id"),
                        "type": block.get("type"),
                        "bbox": [round(value, 4) for value in bbox] if bbox else None,
                        "text_chars": len(display),
                    },
                    "signals": info,
                    "language": language or None,
                    "image_blocks_on_page": len(image_by_page.get(page, ())),
                },
            })
    finally:
        if pdf_doc is not None:
            pdf_doc.close()

    pdf_text_pages = sum(
        1 for text in pdf_text_cache.values()
        if text and len(text) >= _PSEUDO_PDF_TEXT_MIN)
    if blocks_scanned == 0:
        notes.append("没有可检测的 text 块（或 pages 过滤后为空）")
    counts = {}
    for candidate in candidates:
        for kind in candidate["kinds"]:
            counts[kind] = counts.get(kind, 0) + 1
    candidates.sort(key=lambda item: (
        _PSEUDO_CONF_RANK.get(item["confidence"], 3),
        item["page"] or 0,
        item["block_id"] if isinstance(item["block_id"], int) else -1,
    ))
    note = _PSEUDO_TEXT_NOTE
    if notes:
        note = note + "本轮说明：" + "；".join(notes)
    return {
        "candidates": _cap_candidates(candidates, max_candidates),
        "counts": counts,
        "total": len(candidates),
        "truncated": len(candidates) > max_candidates,
        "scope": {
            "book": ctx.book,
            "workdir": str(ctx.workdir),
            "blocks_scanned": blocks_scanned,
            "pages": len(pages_seen),
            "image_blocks": image_count,
            "language": language or None,
            "pdf": str(pdf_path) if pdf_path is not None else None,
            "pdf_text_pages": pdf_text_pages,
            "min_len": min_len,
            "max_candidates": max_candidates,
        },
        "note": note,
    }


#: 规范 check 名与执行顺序（14 项；单 check 平铺旧契约，多 check 返回 results 分组）
_READABILITY_CHECKS = (
    "running_head",
    "chapter_boundary",
    "note_block",
    "section_number_body",
    "paragraph_continuation",
    "quote_pair",
    "quote",
    "readability_sample",
    "heading_coverage",
    "latex_glyph",
    "cover_guard",
    "jp_proofread",
    "table_structure",
    "pseudo_text",
)

#: 每个 check 接受的参数（其余参数拒绝；max_candidates 是候选列表共享参数）
_CHECK_PARAMS = {
    "running_head": ("max_candidates",),
    "chapter_boundary": ("max_candidates",),
    "note_block": ("max_candidates",),
    "section_number_body": ("max_candidates",),
    "paragraph_continuation": ("max_candidates",),
    "quote_pair": ("max_candidates",),
    "quote": ("formats", "pdf_path", "max_items"),
    "readability_sample": ("pages", "page_start", "page_end", "count"),
    "heading_coverage": ("max_candidates", "page_tolerance"),
    "latex_glyph": ("max_candidates", "include_text_formats"),
    "cover_guard": ("max_candidates",),
    "jp_proofread": ("max_candidates",),
    "table_structure": ("max_candidates",),
    "pseudo_text": ("max_candidates", "min_len", "pages", "use_pdf_text"),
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
    "heading_coverage": _heading_coverage_impl,
    "latex_glyph": _latex_glyph_impl,
    "cover_guard": _cover_guard_impl,
    "jp_proofread": _jp_proofread_impl,
    "table_structure": _table_structure_impl,
    "pseudo_text": _pseudo_text_impl,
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
    summary="可读性巡检（只读、只报候选，失败方向=少报）：checks=[...] 一次跑 1~14 项——"
            "running_head 运行头/页码泄漏 / chapter_boundary 章节边界吞章 / "
            "note_block 连续注文块（N./[N]/①-⑳/a)）/ "
            "section_number_body 独立编号正文段 / paragraph_continuation 段末延续断段 / "
            "quote_pair 日文引号配对 / quote 引号方向 / "
            "readability_sample 抽读 N 页 digest / heading_coverage 目录↔Stage1↔标题三方覆盖 / "
            "latex_glyph TeX 缺字形与损坏字符 / cover_guard 封面三格式+源图守卫 / "
            "jp_proofread 日文 OCR 校对（年号/拉丁 O/close-only 引号）/ table_structure 表格结构（colspan/列数/空列）/ "
            "pseudo_text 生成失败伪文字候选（图片内文字/幻觉循环/乱码串）；"
            "单 check 返回平铺旧契约，多 check 返回 results 分组",
    params={
        "checks": {"type": "list[str]", "required": True,
                   "desc": "要跑的巡检项（可多选，共 14 项）：running_head / chapter_boundary / "
                           "note_block / section_number_body / paragraph_continuation / "
                           "quote_pair / quote / readability_sample / heading_coverage / "
                           "latex_glyph / cover_guard / jp_proofread / table_structure / "
                           "pseudo_text"},
        "max_candidates": {"type": "int", "required": False,
                           "desc": "候选列表最多返回条数（各 check 缺省：running_head 200 / "
                                   "chapter_boundary 200 / note_block 100 / section_number_body 200 / "
                                   "paragraph_continuation 400 / quote_pair 200 / heading_coverage 200 / "
                                   "latex_glyph 200 / cover_guard 50 / jp_proofread 200 / table_structure 100 / "
                                   "pseudo_text 200）；cap 只影响返回条数，"
                                   "total/counts 仍是全量（截断看 truncated；超出 cap 时按全量顺序均匀抽取，"
                                   "back matter 也有代表；jp_proofread 按高严重度在前截断）"},
        "page_tolerance": {"type": "int", "required": False, "default": 2,
                           "desc": "仅 heading_coverage：标题/目录页码允许的页差（默认 2；超过才报 page_mismatch）"},
        "include_text_formats": {"type": "bool", "required": False, "default": True,
                                 "desc": "仅 latex_glyph：是否同时扫 tex/md/epub 文本里的 U+FFFD/U+FFFF/NUL"
                                         "（默认 true；false 时只扫 tex/*.log 缺字形）"},
        "formats": {"type": "list[str]", "required": False,
                    "desc": "仅 quote：要巡检的格式列表，取值 epub/md/tex；缺省三种全查；"
                            "空列表仅在另给 pdf_path 时表示只扫 PDF"},
        "pdf_path": {"type": "str", "required": False,
                     "desc": "仅 quote：真值/成品 PDF 路径（给了才扫 PDF；相对路径按 cwd/workdir/run_dir 解析）"},
        "max_items": {"type": "int", "required": False, "default": 100,
                      "desc": "仅 quote：候选/信息列表最多返回条数（默认 100；跨来源轮转取样；"
                              "各检查总数见 counts）"},
        "pages": {"type": "list[int]", "required": False,
                  "desc": "仅 readability_sample / pseudo_text：1-based 页码列表"
                          "（readability_sample=显式抽读页；pseudo_text=只检测这些页）"},
        "page_start": {"type": "int", "required": False,
                       "desc": "仅 readability_sample：抽样页范围起点（与 pages 互斥）"},
        "page_end": {"type": "int", "required": False,
                     "desc": "仅 readability_sample：抽样页范围终点（与 pages 互斥）"},
        "count": {"type": "int", "required": False, "default": 20,
                  "desc": "仅 readability_sample：抽样页数上限（默认 20；显式 pages 时按给定页数）"},
        "min_len": {"type": "int", "required": False, "default": 6,
                    "desc": "仅 pseudo_text：参与检测的文本最短字数（默认 6；短于该长度的块跳过）"},
        "use_pdf_text": {"type": "bool", "required": False, "default": True,
                         "desc": "仅 pseudo_text：是否用真值 PDF 文字层做 pdf_text_mismatch 对照"
                                 "（无 PDF/无文字层时自动跳过，软失败不算检测失败）"},
    },
    returns={
        "checks": "list[str]：本次跑的 check（去重保序，回显）",
        # 单 check 平铺（向后兼容旧工具契约）
        "check": "str：仅单 check 时出现——该 check 的规范名",
        "candidates": "list[...]：候选（单 check 平铺；带 page/block_id/文件/snippet 证据）",
        "infos": "list[...]：只提示项（note_block/quote，单 check 平铺）",
        "counts": "dict[kind -> int]：各信号命中数（单 check 平铺，全量）",
        "total": "int：候选总数（单 check 平铺，cap 前全量）",
        "truncated": "bool：候选数超过 cap（单 check 平铺）",
        "scope": "dict：扫描范围/输入统计（单 check 平铺）",
        "note": "str：口径说明（单 check 平铺；多 check 时各 results 内自带 note）",
        "body_start/body_end/total_pages": "int（chapter_boundary 单 check 平铺）",
        "scanned": "dict（quote 单 check 平铺）",
        "sample/pages/summary": "（readability_sample 单 check 平铺；见旧契约）",
        "evidence/kinds": "（heading_coverage 候选带 evidence{toc_text/popo_ids/stage1_idx}；"
                          "latex_glyph/cover_guard/jp_proofread 候选带 kind/char 或 format/detail；"
                          "pseudo_text 候选带 page/block_id/bbox/snippet/len/kinds/confidence/"
                          "overlap/evidence{signals}）",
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

