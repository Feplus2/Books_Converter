"""BCA 可读性巡检层（只读）：像人一样读产物，抓判卷器（exam）覆盖不到的问题。

第四场能力层交付；第 5 场工具治理后 5 个只读工具合并为 1 个
readability_scan(checks=[...])（单项底层实现函数保留，能力不丢）。
2026-10-31 阶段 A1（独立巡检工具缺口）新增 4 项，共 12 项 check；阶段 C1 新增 table_structure（共 13 项）；
2026-11-01 新增 pseudo_text（生成失败伪文字清理检测；共 14 项）；
2026-11-05 新增 contd_chain（续写链只读巡检；共 15 项）：

- running_head：双信号找运行头/页码泄漏——(a) Stage1 header/footer/page_number
  文本 ↔ 同页 Popo 非标题块近似匹配（high）；(b) 多页页顶重复短串（medium）；
- chapter_boundary：front/back matter 边界 ↔ Popo 标题 + toc_entries 比对，
  找"前言/后记页码范围吞掉章标题"与"目录章条目对应标题落在正文起点之前"矛盾；
- note_block：连续编号短块（N./[N]/①-⑳/a)）且编号 1..k 连续、≥3 连 →
  注文候选；已有 type=page_footnote 的连续块记 info（渲染层 P5 已管），text 型记
  candidate（defend p21 26 条注文正是这种）；原始Stage1 text误标page_footnote的编号块另给
  source_text_note_role_review，须索引／页码／文字／bbox相符，仍须实际页图处置；
- section_number_body：正文里独立成段的章节编号（【四】/（二）/一 …）→ 标题候选；
- paragraph_continuation：段末标记 / declared_contd / 页底未结束 + 阅读序邻接分层；
  相邻下一页页顶 title 的未完句保留 review，不被 chapter_boundary 吞掉；
  正常版式只进 counts，real_break_suspect/review 只报候选，需页图证据，不自动重连；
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
  n-gram 循环 / 乱码串 / OCR 自评说明）——image_overlap / ngram_loop / char_run / kana_noise /
  mojibake / pdf_text_mismatch，以及整段 ocr_failure_notice／三短语共现的 ocr_assessment_text；
  孤立[插图]为 bare_figure_placeholder（原始 text 且同页无图块，medium，须原页复核）；
  只报候选，删除须页图复核后走 popo_remove 归档。
- contd_chain（新，2026-11-05）：续写链（contd）只读巡检——dangling（目标块不存在，
  含非整数/非法负值）/ blocked（**渲染实测源块与目标块最终不在同一段**：源块走风格容器、
  中间隔 image/table/title、中间正文块另起一段（Popo 渲染不回捞）、源/目标非正文块、自指、
  目标在正文渲染范围外）/ unsupported（确实同段但源块已句末且 `_should_merge=False`）/
  indented_line_group_entry（从普通宽度散文锚点进入同页同缩进连续单行组首块，medium；
  仅提示可能有独立诗行或短行组，组内已有显式contd或缺几何证据不报，不自动清除续写）；
  图版内联与渲染同口径核资产可达性（direct asset 或 source_id 回退，无资产不记段内图）；
  判据复用渲染层 helper，在 `_contd_body_scope` 切出的正文切片（= `_render_popo_body` 第一刀）
  上走一遍段落状态机；只报候选，改 contd/删块仍由 BCA 看页图后走写工具。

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
from .footnote_tools import CIRCLED_CHARS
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
    "→ medium；正文两页且与元数据书名精确同形的非title组也仅给medium待核候选；已被 (a) 覆盖的块不再重复计入 (b)。候选只报可疑，不动任何文件。"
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
    "记 candidate（Stage1 把页脚注标成 text，Stage2 未识别）。"
    "source_text_note_role_review 另核原始Stage1 text的索引／页码／文字／bbox；"
    "候选须实际页图复核，原始真注文、身份不符或缺Stage1不能据此改型。只报候选，不改块。"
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

    普通组仍须至少三页。正文范围内只有两个非title块与元数据书名精确同形时，
    也给原页复核候选；合法title不计入，不自动删除。
    covered_ids：信号 (a) 已覆盖的块 id 集合；整组都被覆盖则不再重复报。
    """
    covered = set(covered_ids or ())
    metadata = ctx.structure.get("metadata")
    title = metadata.get("title") if isinstance(metadata, dict) else None
    title_cores = set()
    if isinstance(title, str):
        for text in [title] + [title.split(separator, 1)[0] for separator in (":", "：")]:
            core = _core(text)
            if len(core) >= 3:
                title_cores.add(core)
    body_scope = _contd_body_scope(ctx, _contd_render_helpers() or {})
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
        exact_book_title_pair = (
            len(pages) == 2 and group["core"] in title_cores
            and body_scope.get("available")
            and all(body_scope["body_start"] <= page <= body_scope["body_end"]
                    for page in pages))
        if len(pages) < REPEAT_MIN_PAGES and not exact_book_title_pair:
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
            "book_title_match": exact_book_title_pair,
            "reason": (("正文两个页面的页顶与元数据书名精确同形；须核原页" if exact_book_title_pair
                        else "同一短串在 {} 个不同页面的页顶重复出现（{}）").format(
                len(pages), "、".join("p{}".format(p) for p in pages[:10]))),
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

_NOTE_ROLE_PAREN_RE = re.compile(r"^\s*[（(]\s*\d{1,3}\s*[）)]")


def _source_text_note_role_candidates(ctx):
    try:
        raw_blocks = ctx.discover_stage1()["content_list"]
    except BcaError:
        return []
    pages = [b.get("page_idx") + 1 for b in raw_blocks
             if isinstance(b, dict) and isinstance(b.get("page_idx"), int)
             and not isinstance(b.get("page_idx"), bool)]
    body_start, body_end = _body_range(ctx.structure, max(pages, default=0))
    candidates = []
    for block in ctx.popo_blocks:
        if not isinstance(block, dict) or block.get("type") != "page_footnote":
            continue
        if block.get("source_label") != "text":
            continue
        page = _block_page(block)
        if page is None or isinstance(page, bool) or not body_start <= page <= body_end:
            continue
        content = block.get("content")
        if not isinstance(content, str) or not content.strip():
            continue
        shape = _note_marker(content, "page_footnote")
        if shape is None and not _NOTE_ROLE_PAREN_RE.match(_display(content)):
            continue
        source_id = block.get("source_id")
        if not isinstance(source_id, str):
            continue
        stem, separator, raw_index = source_id.rpartition(":")
        if not separator or stem != ctx.book or not raw_index.isdigit():
            continue
        index = int(raw_index)
        if index >= len(raw_blocks):
            continue
        source = raw_blocks[index]
        if not isinstance(source, dict) or source.get("type") != "text":
            continue
        if source.get("page_idx") != page - 1:
            continue
        if squash_fold(source.get("text") or "") != squash_fold(content):
            continue
        bbox = _pseudo_bbox(block)
        raw_bbox = source.get("bbox")
        if not isinstance(raw_bbox, (list, tuple)) or len(raw_bbox) != 4:
            continue
        try:
            raw_bbox = _pseudo_bbox({"bbox": [float(value) / 1000 for value in raw_bbox]})
        except (TypeError, ValueError):
            continue
        if bbox is None or raw_bbox is None or [round(v, 6) for v in bbox] != [round(v, 6) for v in raw_bbox]:
            continue
        candidates.append({
            "check": "source_text_note_role_review",
            "status": "pending_evidence",
            "page": page,
            "block_id": block.get("id"),
            "source_id": source_id,
            "source_label": "text",
            "stage1_index": index,
            "stage1_type": "text",
            "marker_form": shape[0] if shape else "paren",
            "bbox": bbox,
            "snippet": _clip(_display(content), 160),
            "confidence": "medium",
            "required_evidence": ["page_image", "source_identity"],
            "reason": "原始Stage1同页同文字同bbox为text，现误标为page_footnote候选；须读实际页图，原始真注文与身份不符不动作",
        })
    return candidates


def _note_block_impl(ctx, params):
    max_candidates = optional_int(params, "max_candidates", 100, minimum=1)
    structure = ctx.structure
    blocks = ctx.popo_blocks
    runs = _note_runs(blocks)
    candidates = _source_text_note_role_candidates(ctx)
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


_CONT_TEXT_BOUNDARY_RE = re.compile(
    r"^\s*(?:[（(]\d{1,3}[）)]|\d+(?:\.\d+)+[、.．]?\s*"
    r"(?![\s\S]*[%％倍亿元年月页条款项万亿])\S+)")
_CONT_SENTENCE_END_RE = re.compile(r"[。！？!?][」』”’）)\]]*$")
_CONT_DISPLAY_MARK_TAIL_RE = re.compile(
    r"(?:[" + re.escape(CIRCLED_CHARS) + r"*†‡§¶]|\s)+$")


def _near_page_end(block):
    bbox = block.get("bbox")
    if not isinstance(bbox, (list, tuple)) or len(bbox) != 4:
        return False
    if any(isinstance(value, bool) or not isinstance(value, (int, float))
           or value < 0 or value > 1.5 for value in bbox):
        return False
    return bbox[3] >= 0.75


def _near_page_start(block):
    bbox = block.get("bbox")
    if not isinstance(bbox, (list, tuple)) or len(bbox) != 4:
        return False
    if any(isinstance(value, bool) or not isinstance(value, (int, float))
           or value < 0 or value > 1.5 for value in bbox):
        return False
    return bbox[1] <= 0.2


def _continuation_render_state(blocks, ctx):
    """两个检查共用的渲染状态：正文范围 + body 切片上的段落归属。

    Task 8 起 owner 只来自 body 切片（`_contd_body_scope`）：范围不可确定时
    `available=False, owners={}`，model 说明原因（如
    `unavailable:stage1_missing`），绝不把"全书都能扫"当成"全书都能渲染"。
    `blocks` 是调用方已按阅读序排好的块表（缺省读 `ctx.popo_blocks`）。
    """
    helpers = _contd_render_helpers()
    if not helpers:
        return {"available": False, "owners": {}, "blocks": [],
                "body_ids": frozenset(), "body_start": None, "body_end": None,
                "total_pages": None, "model": "unavailable:helpers_unavailable",
                "notes": ["渲染模块（stage3_epub）不可用：owner 为空（少报，不猜）"]}
    scope = _contd_body_scope(ctx, helpers, blocks=blocks)
    body_ids = frozenset(
        block_id for block_id in (_int_or_none(block.get("id"))
                                  for block in scope["blocks"])
        if block_id is not None)
    state = {"available": False, "owners": {}, "blocks": scope["blocks"],
             "body_ids": body_ids, "body_start": scope["body_start"],
             "body_end": scope["body_end"], "total_pages": scope["total_pages"],
             "model": scope["model"], "notes": list(scope["notes"])}
    if not scope["available"]:
        return state
    try:
        levels = _contd_unit_levels(scope["blocks"], helpers, scope["toc_entries"])
        assets = _contd_asset_model(ctx)
        if assets is None:
            state["notes"].append(
                "资产来源不可用（无 workdir/content_list）：图版按可渲染处理（少报）")
        owner, _transitions, _nodes, node_groups = _contd_render_groups(
            scope["blocks"], helpers, levels, assets=assets)
        for source, target in scope.get("heading_sources", {}).items():
            owner[source] = "elem:{}".format(target)
            _transitions[source] = "heading_lead"
        # 第四项是节点身份映射（Popo 生产路径没有第二遍 `<p>` 合并）：owner 即渲染段落身份
        owners = {key: node_groups.get(token, token) for key, token in owner.items()}
        state.update({"available": True, "owners": owners,
                      "transitions": _transitions, "model": _CONTD_OWNER_MODEL})
        return state
    except Exception as exc:  # noqa: BLE001 —— 渲染模型不可用时宁可 review，不升级
        state.update({"available": False, "owners": {},
                      "model": "unavailable:{}".format(type(exc).__name__)})
        return state



def _continuation_context(blocks, index, render_state=None):
    source = blocks[index]
    next_block = _contd_block_ref(blocks[index + 1]) if index + 1 < len(blocks) else None
    between = []
    next_text = None
    blocked_by = None
    for block in blocks[index + 1:]:
        if _contd_joinable(block):
            next_text = _contd_block_ref(block)
            next_text.update(head=_contd_visible(block)[:80], level=block.get("level"))
            break
        between.append(block)
        if blocked_by is None and not _contd_passive(block):
            blocked_by = _contd_blocker_ref(block, "阅读序中的独立元素或版式阻断")
    page = _block_page(source)
    next_page = _block_page(next_text) if next_text else None
    page_gap = next_page - page if page is not None and next_page is not None else None
    text = _display(source.get("content")).strip()
    plain = _CONTD_MARK_TAIL_RE.sub("", text)
    plain = _CONT_DISPLAY_MARK_TAIL_RE.sub("", plain)
    sentence_end = bool(_CONT_SENTENCE_END_RE.search(plain))
    mark = _paragraph_continuation(text)
    if not mark and (_int_or_none(source.get("contd")) or -1) >= 0:
        mark = "declared_contd"
    if not mark and page_gap is not None and page_gap > 0 and _near_page_end(source) \
            and not sentence_end:
        mark = "page_edge_unterminated"
    first_non_passive = next((block for block in blocks[index + 1:]
                              if not _contd_passive(block)), None)
    has_title = any(block.get("type") == "title" or (_int_or_none(block.get("level")) or -1) > 0
                    for block in between)
    if next_text and (next_text["type"] == "title"
                      or (_int_or_none(next_text.get("level")) or -1) > 0):
        has_title = True
    next_is_text_boundary = bool(next_text and _CONT_TEXT_BOUNDARY_RE.match(next_text["head"]))
    passive_gap = bool(between) and all(_contd_passive(block) for block in between)
    declared_id = _int_or_none(source.get("contd"))
    declared_target = next((block for block in blocks[index + 1:]
                            if block.get("id") == declared_id), None) if declared_id is not None else None
    declared_mismatch = bool(declared_id is not None and declared_id >= 0 and next_text
                             and declared_id != next_text["id"])
    owners = (render_state or {}).get("owners") or {}
    body_ids = (render_state or {}).get("body_ids")
    body_known = (bool((render_state or {}).get("available"))
                  and isinstance(body_ids, (set, frozenset, list, tuple)))
    declared_known = declared_id is not None and declared_id >= 0
    source_owner = owners.get(source.get("id"))
    target_owner = owners.get(declared_id)
    source_in_body = (source.get("id") in body_ids) if body_known else None
    target_in_body = ((declared_id in body_ids)
                      if body_known and declared_known else None)
    crosspage_title_review = bool(
        mark == "page_edge_unterminated" and first_non_passive
        and (first_non_passive.get("type") == "title"
             or (_int_or_none(first_non_passive.get("level")) or -1) > 0)
        and page is not None and _block_page(first_non_passive) == page + 1
        and _near_page_start(first_non_passive)
        and not re.search(r"[.][」』”’）)\]'\"]*$", plain))
    if crosspage_title_review:
        classification = "review"
    elif has_title:
        classification = "chapter_boundary"
    elif source_owner is not None and source_owner == target_owner and any(
            (render_state or {}).get("transitions", {}).get(
                _int_or_none(block.get("id"))) == "inline_image"
            for block in between):
        classification = "layout_normal"
    elif next_is_text_boundary:
        classification = "review"
    elif mark in (":", "：") and (first_non_passive or {}).get("type") in _CONTD_FLUSH_TYPES:
        classification = "layout_normal"
    elif sentence_end and declared_target is not None and not declared_mismatch \
            and source_owner is not None and source_owner == target_owner:
        classification = "layout_normal"
    elif sentence_end and not passive_gap:
        classification = "review"
    elif declared_mismatch:
        classification = ("real_break_suspect"
                          if not sentence_end and (render_state or {}).get("available") is True
                          and source_owner is not None and target_owner is not None
                          and source_owner != target_owner else "review")
    elif passive_gap and next_text:
        classification = "layout_normal"
    elif mark == "page_edge_unterminated" and len(text) <= 12:
        classification = "review"
    elif mark and page_gap is not None and page_gap > 0 \
            and any(block.get("type") in _CONTD_FLUSH_TYPES for block in between):
        classification = "real_break_suspect"
    elif between == [] and next_text:
        classification = "layout_normal"
    else:
        classification = "review"
    # `layout_normal`（"同一段/正常版式"）在**有 contd 声明**时必须有 body 渲染证据：
    # 模型不可用不得凭邻接关系判正常；源块或声明目标在 body 渲染范围外时 owner 为空，
    # 同样降级 review——绝不据此自动重连（Task 8）。无声明时的邻接/页脚注间隔是纯版式
    # 事实，不受此限。
    if classification == "layout_normal" and declared_known:
        if not body_known:
            classification = "review"
        elif source_in_body is False or target_in_body is False:
            classification = "review"
    return {
        "marker": mark,
        "next_block": next_block,
        "first_non_passive": _contd_block_ref(first_non_passive),
        "between": [_contd_block_ref(block) for block in between],
        "blocked_by": blocked_by,
        "page_gap": page_gap,
        "classification": classification,
        "next_text": next_text,
        "declared_contd": source.get("contd"),
        "declared_target": _contd_block_ref(declared_target),
        "declared_target_matches_next_text": bool(
            declared_id is not None and declared_id >= 0 and next_text
            and declared_id == next_text["id"]),
        "render_owner_source": source_owner,
        "render_owner_declared_target": target_owner,
        "render_model_available": bool((render_state or {}).get("available")),
        "render_source_in_body": source_in_body,
        "render_target_in_body": target_in_body,
    }


def _paragraph_continuation_impl(ctx, params):
    max_candidates = optional_int(params, "max_candidates", 400, minimum=1)
    blocks = [block for block in (ctx.popo_blocks or []) if isinstance(block, dict)]
    candidates = []
    counts = {
        "paragraph_continuation_signals_total": 0,
        "paragraph_continuation_real_break_suspect": 0,
        "paragraph_continuation_review": 0,
        "paragraph_continuation_layout_normal": 0,
        "paragraph_continuation_chapter_boundary": 0,
    }
    render_state = _continuation_render_state(blocks, ctx)
    for index, block in enumerate(blocks):
        if block.get("type") != "text" or block.get("level", -1) > 0:
            continue
        context = _continuation_context(blocks, index, render_state=render_state)
        mark = context.pop("marker")
        if not mark:
            continue
        counts["paragraph_continuation_signals_total"] += 1
        classification = context["classification"]
        key = "paragraph_continuation_" + classification
        counts[key] = counts.get(key, 0) + 1
        if classification in ("layout_normal", "chapter_boundary"):
            continue
        text = _display(block.get("content")).strip()
        candidates.append({
            "page": _block_page(block),
            "block_id": block.get("id"),
            "text": _clip(text, 80),
            "marker": mark,
            "confidence": "high" if mark in ("、", "，", ",", "unclosed_quote") else "medium",
            "check": "paragraph_continuation",
            **context,
        })
    counts["paragraph_continuation"] = len(candidates)
    return {
        "candidates": _cap_candidates(candidates, max_candidates),
        "counts": counts,
        "total": len(candidates),
        "truncated": len(candidates) > max_candidates,
        "scope": {"book": ctx.book, "workdir": str(ctx.workdir),
                  "render_model": render_state.get("model"),
                  "render_notes": render_state.get("notes") or [],
                  "render_body_start": render_state.get("body_start"),
                  "render_body_end": render_state.get("body_end"),
                  "blocks_in_body": len(render_state.get("blocks") or [])},
        "note": _PARAGRAPH_CONTINUATION_NOTE + (
            "；渲染模型不可用，声明目标不同的候选只 review"
            if not render_state.get("available") else ""),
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
_PARAGRAPH_CONTINUATION_NOTE = (
    "段末标记、已有 contd 声明、页底未结束（归一化 bbox 下沿≥75% 且无句末符）提供线索；"
    "附 next_block/between/blocked_by/page_gap/classification/next_text。仅隔 page_footnote/"
    "已绑图 caption、冒号引导的相邻图表=layout_normal；标题边界=chapter_boundary（只进 counts）；"
    "跨 image/table 的页间断句=real_break_suspect；但源与声明目标 owner 相同且链上确有"
    " inline_image 的真实连续图版续接=layout_normal；声明目标与下一正文块不同，还须渲染"
    "段落身份确实不同才可升级（同段/helper 不可用只 review）；已句末且最终不同段只 review；"
    "页底短文本只 review。"
    "段落身份只来自正文渲染范围（stage3_epub._body_range 切片 = `_render_popo_body` 第一刀）："
    "源块或声明目标在正文范围外时 owner 为空，`layout_normal`（同一段）没有渲染证据，"
    "一律降为 review；范围不可确定（缺 Stage 1 / 非 Popo 引擎 / 非法 page_idx）时"
    "model=unavailable:*，owner 派生结论全部只 review。"
    "声明目标在更后块但 owner 确实相同（含真实内联链）时，不另报声明目标与 next_text 不同；"
    "next_text 是首个可连接块，不是已确认续文；page_gap=next_text.page-source.page，"
    "next_block 是字面相邻块，blocked_by 只取首个可连接块之前的间隔。"
    "后两类只进候选、均需页图复核，绝不自动选目标或写 contd。")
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
    "（匹配标题页码差 > page_tolerance，medium）/ level_mismatch（层级不一致，medium）/"
    "heading_label_ocr_suspect（有效附属标签的同前缀序列中，字母I/l与至少两个阿拉伯数字"
    "同伴混用，medium；须核文字层与全书体例，不自动改源字；无有效附属关系或数字同伴不足不报）。"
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


def _heading_label_ocr_candidates(ctx):
    """仅对有效附属标签的同前缀编号混用生成只读候选，不推定正确写法。"""
    try:
        from .heading_attachments import heading_state
        attached = heading_state(ctx)
    except BcaError:
        return []
    groups = defaultdict(list)
    for block in attached["by_target"].values():
        text = block.get("content")
        if not isinstance(text, str):
            continue
        match = re.fullmatch(r"(?i)(part|chapter|section)\s+([il]|\d+)", text.strip())
        if match:
            groups[match.group(1).lower()].append((block, match))
    candidates = []
    for labels in groups.values():
        labels.sort(key=lambda item: (_block_page(item[0]) or 0, item[0].get("id")))
        for block, match in labels:
            if match.group(2).lower() not in ("i", "l"):
                continue
            peers = [(other, other_match) for other, other_match in labels
                     if other.get("id") != block.get("id") and other_match.group(2).isdigit()]
            if len(peers) < 2:
                continue
            candidates.append({
                "kind": "heading_label_ocr_suspect", "severity": "medium",
                "page": _block_page(block), "block_id": block.get("id"),
                "text": (block.get("content") or "").strip(),
                "evidence": {"peer_ids": [peer.get("id") for peer, _ in peers],
                             "peer_labels": [(peer.get("content") or "").strip() for peer, _ in peers],
                             "heading_relation": "validated_heading_attachment",
                             "prefix": match.group(1).lower()},
                "detail": "同前缀部标题序列中字母I/l与阿拉伯数字并存；"
                          "须核PDF文字层与全书体例，不自动更正源字",
            })
    return candidates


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
    candidates = _heading_label_ocr_candidates(ctx)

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
    "ocr_failure_notice（精确整段匹配已核 OCR 失败提示，high，须页图复核，不自动删除）/ "
    "ocr_assessment_text（OCR 自评／校验说明三短语共现，high，须页图复核，不自动删除）/ "
    "bare_figure_placeholder（精确孤立[插图]、原始 text 且同页无图块，medium，须原页复核，不自动删除）/ "
    "image_overlap（text 块 bbox 被同页 image 块覆盖 ≥80%，且文本 ≥60 字或已出现其它可疑信号；"
    "短图注/摄影署名/ISBN/表格单元等合法内容不报）/ ngram_loop（同一 n-gram 循环重复 ≥4 次且覆盖 "
    "≥60%，给重复单元/次数/覆盖率；纯符号/单字符循环不报）/ char_run（非拉丁同字符长串 / "
    "U+FFFD·控制符 / CJK 低唯一字符率）/ kana_noise（中文书里出现假名且含平假名；"
    "日文书与片假名专名不误伤）/ mojibake（经典乱码组合）/ "
    "pdf_text_mismatch（给了真值 PDF 且该页有文字层，但块文本在文字层找不到 + 块位于图片区域内 "
    "→ 强信号）/ facsimile_transcript（Stage 1 空白图版占位＋同页书页题注＋纵向重叠转录文本，"
    "且 source_id 唯一映射；high，须页图处置）。候选带 page/block_id/bbox/snippet/len/kinds/confidence/overlap/evidence；"
    "一个候选可命中多个 kind（counts 各项之和可能大于 total）。"
    "删除属写操作：必须由 BCA 用页图复核后走 popo_remove 归档（本 check 绝不改盘）。"
)

#: 已核 OCR 失败提示的整段文本；只报待核候选，绝不自动删除。
_PSEUDO_OCR_FAILURE_NOTICES = frozenset({
    "the image is too blurry to recognize any text content.",
})

_PSEUDO_OCR_ASSESSMENT_MARKERS = (
    "the ground truth image displays",
    "the provided ocr content",
    "the ocr result is inconsistent with the ground truth",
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
_TRAD_OBSERVE_CHARS = frozenset(
    "們這為時國學說對來後東見開實應當經現發會傳書點麼幾樣種讓還進過語讀記論"
    "錢農業產隊幹與於並從兩內寫華網電車馬鳥魚龍齊齒歲歷歸氣發變義樂無滅當黨"
    "動員會議題報導處內眾數創辦幹部錯誤鬥爭經濟關係歷史運動組織標準現象")


def _pseudo_script_mix(text, language):
    """只供页图复核的字形观察；不是影印/伪文字判据，不产生候选。"""
    if (language or "").strip().lower() in ("zh-hant", "zh-tw", "zh-hk", "ja", "jp", "jpn", "japanese"):
        return None
    chars = [char for char in text if char in _TRAD_OBSERVE_CHARS and char not in "史部象義"]
    return {
        "traditional_count": len(chars),
        "traditional_ratio": round(len(chars) / len(text), 4) if text else 0.0,
        "traditional_sample": sorted(set(chars)),
        "observational_only": True,
        "note": "仅作页图复核观察，不是伪文字判据；不得据此删除或提升置信度",
    }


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


def _pseudo_stage1_bbox(block):
    bbox = block.get("bbox") if isinstance(block, dict) else None
    if not isinstance(bbox, (list, tuple)) or len(bbox) != 4:
        return None
    try:
        scaled = [float(value) / 1000.0 if abs(float(value)) > 1.5 else float(value)
                  for value in bbox]
    except (TypeError, ValueError):
        return None
    return _pseudo_bbox({"bbox": scaled})


def _pseudo_vertical_overlap(first, second):
    width = min(first[2], second[2]) - max(first[0], second[0])
    height = min(first[3], second[3]) - max(first[1], second[1])
    if width <= 0 or height <= 0:
        return 0.0
    return height / min(first[3] - first[1], second[3] - second[1])


def _pseudo_facsimile_transcript(ctx):
    try:
        stage = ctx.discover_stage1()
    except BcaError:
        return {}
    records = stage.get("content_list") or []
    popo = ctx.popo_blocks
    mapped = {}
    caption_types = {"footer", "image_caption", "table_caption",
                     "image_footnote", "table_footnote"}
    for placeholder_index, placeholder in enumerate(records):
        if placeholder.get("type") != "text" or (placeholder.get("text") or "").strip():
            continue
        placeholder_bbox = _pseudo_stage1_bbox(placeholder)
        if placeholder_bbox is None:
            continue
        page = placeholder.get("page_idx")
        for caption_index, caption in enumerate(records):
            if caption.get("page_idx") != page or caption.get("type") not in caption_types:
                continue
            if "书页" not in (caption.get("text") or ""):
                continue
            for transcript_index, transcript in enumerate(records):
                if transcript_index == placeholder_index or transcript.get("type") != "text":
                    continue
                if transcript.get("page_idx") != page:
                    continue
                if not (transcript.get("text") or "").strip():
                    continue
                transcript_bbox = _pseudo_stage1_bbox(transcript)
                if transcript_bbox is None:
                    continue
                vertical_overlap = _pseudo_vertical_overlap(placeholder_bbox, transcript_bbox)
                if vertical_overlap < 0.8:
                    continue
                source_id = "{}:{}".format(ctx.book, transcript_index)
                matches = [block for block in popo if block.get("source_id") == source_id]
                if len(matches) != 1:
                    continue
                if matches[0].get("content") != transcript.get("text"):
                    continue
                mapped[matches[0]["id"]] = {
                    "placeholder_index": placeholder_index,
                    "caption_index": caption_index,
                    "transcript_index": transcript_index,
                    "vertical_overlap": round(vertical_overlap, 3),
                    "placeholder_bbox": placeholder_bbox,
                    "transcript_bbox": transcript_bbox,
                }
    return mapped


def _pseudo_confidence(kinds, info):
    """OCR 失败/自评与 pdf 强信号/强循环/假名占比高/长乱码串 → high；纯 overlap/乱码 → medium。"""
    if "ocr_assessment_text" in kinds:
        return "high"
    if "bare_figure_placeholder" in kinds:
        return "medium"
    if "ocr_failure_notice" in kinds:
        return "high"
    if "facsimile_transcript" in kinds:
        return "high"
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
    if "ocr_failure_notice" in kinds:
        parts.append("精确 OCR 失败提示（整段匹配，须页图复核，不自动删除）")
    if "ocr_assessment_text" in kinds:
        parts.append("OCR 自评／校验说明误作正文候选（三短语共现，须页图复核，不自动删除）")
    if "bare_figure_placeholder" in kinds:
        parts.append("孤立[插图]占位文字（同页无图块，须原页核实，不自动删除）")
    if "facsimile_transcript" in kinds:
        facsimile = info["facsimile_transcript"]
        parts.append("Stage 1 空白图版占位＋同页书页题注＋纵向重叠转录文本"
                     "（placeholder={}，caption={}，vertical_overlap={:.2f}）".format(
                         facsimile["placeholder_index"], facsimile["caption_index"],
                         facsimile["vertical_overlap"]))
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
    facsimile_by_id = _pseudo_facsimile_transcript(ctx)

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
            exact_notice = display.strip().casefold()
            bare_figure_placeholder = (exact_notice == "[插图]"
                                       and block.get("type") == "text"
                                       and block.get("source_label") == "text"
                                       and not image_by_page.get(page))
            if len(display) < min_len and not bare_figure_placeholder:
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
            if bare_figure_placeholder:
                kinds.append("bare_figure_placeholder")
                info["bare_figure_placeholder"] = {
                    "marker": exact_notice,
                    "same_page_image_blocks": len(image_by_page.get(page, ())),
                }
            if exact_notice in _PSEUDO_OCR_FAILURE_NOTICES:
                kinds.append("ocr_failure_notice")
                info["ocr_failure_notice"] = {"exact_notice": exact_notice}
            assessment_markers = [marker for marker in _PSEUDO_OCR_ASSESSMENT_MARKERS
                                  if marker in exact_notice]
            if len(assessment_markers) == len(_PSEUDO_OCR_ASSESSMENT_MARKERS):
                kinds.append("ocr_assessment_text")
                info["ocr_assessment_text"] = {"matched_markers": assessment_markers}
            facsimile = facsimile_by_id.get(block.get("id"))
            if facsimile:
                kinds.append("facsimile_transcript")
                info["facsimile_transcript"] = facsimile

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
                    "plate_context": {
                        "same_page_image_blocks": len(image_by_page.get(page, ())),
                        "image_overlap": round(overlap, 3),
                        "script_mix": _pseudo_script_mix(display, language),
                        "note": "仅注解既有候选；无图/邻图均不证明影印，需页图证据",
                    },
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


# ---- contd_chain -----------------------------------------------------------

_CONTD_CHAIN_NOTE = (
    "contd 续写链只读巡检（只报候选、绝不写盘；失败方向=少报）。kinds："
    "dangling（contd 指向不存在的块 / 非整数 / 非法负值——渲染层解不出目标，high）/ "
    "blocked（声明了续写，但**渲染实测源块与目标块最终不在同一段**：源块走风格容器、"
    "中间隔 image/table/title(level>0)、中间正文块另起一段（Popo 渲染不回捞）、"
    "源块/目标块本身不是可拼接的正文块、自指；high）/ "
    "unsupported（两块确实同段、源块已句末 且 stage3_epub._should_merge 判 False："
    "声明与文本证据不符，medium；源→目标链上确有 inline_image 的真实内联不重复报）。"
    "判句末先剥段末上标/圈码标记；判合并复用 `_contd_seg` 把 LaTeX 上标归一为渲染形状，"
    "indented_line_group_entry（contd 从普通宽度散文锚点进入同页、同缩进的至少三个"
    "连续单行块的首块，medium；可能是独立诗行或短行组，须核原页，不自动清除续写）。"
    "组内已有显式 contd、缺 bbox／缩进／普通宽度锚点时不报，不猜测行组角色。"
    "不让原始 `$^{①}$` 掩盖与 `<sup>①</sup>`／裸圈码相同的文本证据。"
    "数字上标另由 `_NUMERIC_SUP_END` 与渲染共用：只在句末标点紧邻1–3位数字的"
    " LaTeX／HTML上标时命中；裸数字、普通年份和公式不得因此当成脚注。"
    "句末识别读原始 content（保留上标标签），合并判定读 `_contd_seg`（渲染同形），"
    "不得把HTML上标提前剥成普通数字后宣称无法判句末。"
    "英文句点与1–3位上标已纳入既有守卫；普通裸数字和非法上标形态不放宽。"
    "图版不是一律阻断：渲染判据放行时，连续 image 可留在同一续写段；表格和正向层级"
    "标题仍是硬边界，无资产图版不内联。"
    "判据复用渲染层同一套 helper（`_rule_merge_ok`/`_should_merge`/`_dehyphen_join`/"
    "`_MERGE_CHAIN_MAX`/`popo.styles.block_style`）：全文档走一遍段落状态机（累计段落文本"
    "决定引号/句末/标题信号，切窗会误判）——因此**中间块"
    "被规则回捞的声明不会被误报**（qinhan 2333、saint 50 第一遍状态机同段）。"
    "只描述 Popo 生产路径 `_render_popo_body → _emit_popo_body`；旧引擎的"
    "`_merge_broken_paragraphs` 第二遍 `<p>` 合并不在此建模（该函数只服务旧引擎，"
    "本 check 不调用），因此走旧引擎渲染的 workdir 上结果可能偏多报。"
    "阅读序 = popo_blocks 列表顺序（渲染同序；未复算 merge_cross_page_tables）。"
    "中间只隔 page_footnote / 已绑图的 caption·footnote 属正常版式，不报。"
    "正文渲染范围（Task 8）：段落归属只算 `_render_popo_body` 实际渲染的块——总页数取"
    "Stage 1 content_list 最大 page_idx+1，范围复用 stage3_epub._body_range 的 "
    "front/back matter 口径。目标块真实存在但在正文范围外 → blocked 并写明实际范围"
    "（**不是** dangling）；源块在正文范围外 → 不判其渲染归属（只进 "
    "scope.declarations_outside_body，不虚构 front/back 续写语义）；范围不可确定"
    "（缺 Stage 1 / 非 Popo 引擎 / 非法 page_idx）→ 只报可确定的 dangling，"
    "blocked/unsupported 跳过。"
    "处置：blocked/unsupported 由 BCA 看页图判断是否改 contd（popo_update）或删块；"
    "table_merge / render_as_image 的悬空引用不在本 check 范围。"
    "图版资产可达性已建模（与 stage3_epub._render_popo_body 的 image_html 同口径）："
    "image 只有在渲染真能产出 `<img>` 时才算段内图——direct asset（workdir 内真实文件）"
    "或 source_id 末段整数索引 content_list 的 img_path/image_path 非空；两条都不成立时"
    "不记 inline_image，blocked 原因写“图版取不到资产”，但图版仍是 flush_para 出来的"
    "段落硬边界（渲染确实断段）。资产来源取不到（无 workdir/content_list）时按可渲染"
    "处理（少报，不新增误报）。"
    "未建模范围（不声称已覆盖）：渲染前的 merge_cross_page_tables（跨页表格合并会改块表）、"
    "`_mathmlify`/中文标点转换对文本的改写，以及 table 的 render_as_image 资产"
    "（无资产时渲染回退 HTML 表，本 check 仍按表格硬边界判）。"
)

#: 渲染层会 flush_para（收束段落）的块类型
_CONTD_FLUSH_TYPES = ("image", "table")

#: 已绑图时会随视觉块渲染、直接 continue（不参与段落流）的块类型
_CONTD_VISUAL_TYPES = ("image_caption", "table_caption",
                       "image_footnote", "table_footnote")

#: 段末上标脚注标记（$^{①}$ / <sup>①</sup>）——判"已句末"前先剥掉
_CONTD_MARK_TAIL_RE = re.compile(
    r"(?:\$[\^_]\{[^{}]*\}\$|<su[pb]>.*?</su[pb]>|\s)+$", re.S)

#: Popo 渲染路径的引擎名——**必须与 stage3_epub 的渲染闸门逐字一致**
#: （`generate_epub` 里两处 `structure.get("engine") in (...)`）。判断用成员式
#: `structure.get("engine") in _CONTD_POPO_ENGINES`：缺字段/空串/非字符串一律不命中，
#: 与 stage3 的行为相同（那些书走旧引擎，`_render_popo_body` 不参与渲染）。
#: 注意别把 Stage 1 的引擎名（产物目录名，如 "vlm"）当成渲染证据；stage2_vlm 写出的
#: structure 取值是 "vlm-hybrid"。`tests/test_bca_scan_contd_chain.py::
#: test_engine_list_matches_stage3_gate_exactly` 直接比对 stage3 源码，防止漂移。
_CONTD_POPO_ENGINES = ("popo", "hybrid", "vlm-hybrid")

#: 正文范围 + body 切片的模型名（进巡检 scope，便于解释"扫得到却判不了"）
_CONTD_BODY_MODEL = "contd_body_scope_v1"

#: body 切片上的段落归属模型名（Task 8 起 v2：owner 只来自正文范围）
_CONTD_OWNER_MODEL = "contd_paragraph_map_v2"


def _contd_render_helpers():
    """渲染层的段落状态判定函数（懒加载；取不到 → 整项少报，不猜）。

    只借用 stage3_epub 的同一套 helper（不另立一套合并规则），风格通道借
    popo.styles.block_style；`body_range` 直接取 stage3_epub._body_range，正文范围
    与生产渲染同源（不在巡检里另解析页码）。返回 dict；任一关键件缺失就返回 None。
    """
    try:
        from stage3_epub import (_MERGE_CHAIN_MAX, _SENTENCE_END, _body_range,
                                 _contd_following_text, _contd_inline_image_ok,
                                 _convert_latex_sup, _dehyphen_join,
                                 _footnote_contd_continuations, _indented_source_line_ids,
                                 _popo_asset_path, _previous_text_bbox, _rule_merge_ok, _should_merge,
                                 _spine_from_toc)
    except Exception:  # noqa: BLE001 —— 渲染模块不可用：少报，不猜
        return None
    try:
        from popo.styles import block_style
    except Exception:  # noqa: BLE001 —— 风格通道不可用：按普通段落（宁可少报）
        block_style = None
    return {
        "should_merge": _should_merge,
        "sentence_end": _SENTENCE_END,
        "rule_merge_ok": _rule_merge_ok,
        "previous_text_bbox": _previous_text_bbox,
        "dehyphen_join": _dehyphen_join,
        "convert_latex_sup": _convert_latex_sup,
        "contd_following_text": _contd_following_text,
        "indented_source_line_ids": _indented_source_line_ids,
        "footnote_contd_continuations": _footnote_contd_continuations,
        "contd_inline_image_ok": _contd_inline_image_ok,
        "popo_asset_path": _popo_asset_path,
        "merge_chain_max": _MERGE_CHAIN_MAX,
        "spine_from_toc": _spine_from_toc,
        "body_range": _body_range,
        "block_style": block_style,
    }


def _contd_stage1_total_pages(ctx):
    """总页数 = Stage 1 `content_list` 的最大 `page_idx+1`（stage3 generate_epub 口径）。

    返回 (total_pages, note, reason)：
      - Stage 1 缺失/不可读 → (None, 说明, "stage1_missing")：不推断总页数，也不许
        拿 popo 最大页或 `len(content_list)` 顶上；
      - 文件在但清单为空 → (0, 说明, None)：空清单不是缺失，总页数按渲染层的
        `default=0` 取，正文范围仍交给 `_body_range` 决定；
      - 有非法 `page_idx`（bool/负数/非整数）→ (None, 说明, "stage1_invalid_pages")：
        生产口径算不出总页数，不猜。
    """
    try:
        stage1 = ctx.discover_stage1()
    except AttributeError:  # 非真实产物上下文（无 Stage1 接口）
        return (None, "ctx 无 Stage 1 接口：总页数不可确定（不推断全书）",
                "stage1_missing")
    except BcaError as exc:
        return (None, "Stage 1 缺失/不可读：总页数不可确定（{}）".format(
            _clip(str(exc), 120)), "stage1_missing")
    except Exception as exc:  # noqa: BLE001 —— 读取异常同样不可确定
        return (None, "Stage 1 读取异常（{}）：总页数不可确定".format(
            type(exc).__name__), "stage1_missing")
    content_list = stage1.get("content_list") if isinstance(stage1, dict) else None
    if not isinstance(content_list, list):
        return None, "Stage 1 content_list 不是数组：总页数不可确定", "stage1_missing"
    if not content_list:
        return (0, "Stage 1 content_list 为空：总页数按 0（渲染层 default=0），"
                   "正文范围交由 _body_range 决定", None)
    pages = []
    for item in content_list:
        index = item.get("page_idx", 0) if isinstance(item, dict) else None
        if isinstance(index, bool) or not isinstance(index, int) or index < 0:
            return (None, "Stage 1 content_list 有非法 page_idx（{!r}）："
                          "生产口径算不出总页数".format(index),
                    "stage1_invalid_pages")
        pages.append(index + 1)
    return max(pages), "", None


def _contd_body_scope(ctx, helpers, blocks=None):
    """正文渲染范围 + body 切片（与 `_render_popo_body` 的第一刀同口径）。

    `_render_popo_body` 先按 `body_start <= page <= body_end` 切片，再算
    contd_targets、标题层级回退与 img_lookup；巡检的段落归属只吃同一份切片。
    总页数与范围一律复用生产口径（Stage 1 最大 `page_idx+1` +
    `stage3_epub._body_range`），不自行解析页码、不保留全书 owner。

    返回 `{available, blocks, toc_entries, body_start, body_end, total_pages,
    model, notes}`。`blocks` 只含正文页范围内的块，contd_targets、标题层级回退、
    段落回看与资产判断都读它。范围不可确定时 `available=False, blocks=[],
    model="unavailable:<原因>"`——绝不退化成"全书都是正文"。段落 owner 不在本返回值里：
    它由 `_continuation_render_state` 在 `available=True` 时用 `blocks` 跑出来，
    `available=False` 时固定为 `{}`（没有范围就没有 owner）。

    `blocks` 可显式传入（调用方已排好阅读序的块表）；默认读 `ctx.popo_blocks`。
    """
    notes = []
    try:
        structure = ctx.structure
    except AttributeError:
        structure = {}
    except BcaError as exc:
        structure = {}
        notes.append("structure 不可读（{}）：章层级按正文标题推断".format(
            _clip(str(exc), 120)))
    if not isinstance(structure, dict):
        structure = {}
    toc_entries = structure.get("toc_entries") or []
    if not isinstance(toc_entries, list):
        notes.append("structure.toc_entries 不是数组：标题层级按正文标题推断")
        toc_entries = []

    scope = {"available": False, "blocks": [], "toc_entries": toc_entries,
             "body_start": None, "body_end": None, "total_pages": None,
             "model": "unavailable:body_scope", "notes": notes}

    engine = structure.get("engine")
    if engine not in _CONTD_POPO_ENGINES:
        scope["model"] = "unavailable:engine_not_popo"
        notes.append("引擎 {!r} 不在 Popo 渲染闸门内（{}）：stage3 不走 `_render_popo_body`，"
                     "不套用 Popo body 模型".format(
                         engine, "/".join(_CONTD_POPO_ENGINES)))
        return scope

    total_pages, note, reason = _contd_stage1_total_pages(ctx)
    if note:
        notes.append(note)
    if reason is not None:
        scope["model"] = "unavailable:{}".format(reason)
        return scope
    scope["total_pages"] = total_pages

    body_range = (helpers or {}).get("body_range")
    if body_range is None:
        scope["model"] = "unavailable:body_range"
        notes.append("渲染层 _body_range 不可用：正文范围不可确定")
        return scope
    try:
        body_start, body_end = body_range(structure, total_pages)
        body_start, body_end = int(body_start), int(body_end)
    except Exception as exc:  # noqa: BLE001 —— 算不出范围就不给 owner
        scope["model"] = "unavailable:body_range"
        notes.append("_body_range 计算失败（{}）：正文范围不可确定".format(
            type(exc).__name__))
        return scope

    if blocks is None:
        try:
            blocks = ctx.popo_blocks
        except BcaError as exc:
            scope["model"] = "unavailable:popo_blocks"
            notes.append("popo_blocks 不可读（{}）".format(_clip(str(exc), 120)))
            return scope
    ordered = [block for block in (blocks or []) if isinstance(block, dict)]
    inside = []
    for block in ordered:
        page = _block_page(block)
        if page is not None and body_start <= page <= body_end:
            inside.append(block)
    if structure.get("heading_attachments"):
        from .heading_attachments import heading_state
        attached = heading_state(ctx)
        for pending in attached["pending"]:
            notes.append("heading_attachment pending: " + pending["reason"])
        if attached["source_ids"]:
            inside = [b for b in inside if b.get("id") not in attached["source_ids"]]
            scope["heading_sources"] = {lead["id"]: target for target, lead
                                        in attached["by_target"].items()}
    scope.update({"available": True, "blocks": inside, "body_start": body_start,
                  "body_end": body_end, "model": _CONTD_BODY_MODEL})
    return scope


def _contd_asset_model(ctx):
    """渲染层 image 分支的资产来源：`{"workdir", "content_list"}`。

    与 `stage3_epub._render_popo_body` 同源——direct asset 相对 `workdir`（渲染传的
    是书的输出目录），旧回退索引 `source_id` 末段整数到 `content_list`。任一侧取不到
    就只建模另一侧；两侧都取不到返回 None（调用方按旧口径处理，失败方向=不动作）。
    只读：`discover_stage1` 有 ctx 级缓存，不写盘、不抛整书异常。
    """
    if ctx is None:
        return None
    try:
        workdir = str(ctx.workdir or "")
    except Exception:  # noqa: BLE001 —— workdir 取不到：只建模回退
        workdir = ""
    content_list = None
    try:
        stage1 = ctx.discover_stage1()
    except Exception:  # noqa: BLE001 —— 无 Stage1 产物：只建模 direct asset
        stage1 = None
    if isinstance(stage1, dict):
        content_list = stage1.get("content_list")
        if not isinstance(content_list, list):
            content_list = None
    if not workdir and content_list is None:
        return None
    return {"workdir": workdir, "content_list": content_list}


def _contd_image_renderable(block, helpers, assets):
    """这块 image 在渲染层会不会产出 `<img>`（= `image_html` 非空）。

    口径同 `stage3_epub._render_popo_body` 的图片分支：先 direct asset（
    `_popo_asset_path` 只认 workdir 内真实文件），失败再按旧回退取
    `content_list[idx]["img_path"] or ["image_path"]` 的文件名（只要求非空，不要求
    文件在盘上）。两条都不成立 → 渲染 `flush_para` 后不产出元素。

    `assets` 为 None（资产来源取不到）→ 按可渲染处理：保持旧结论、只可能少报。
    """
    if assets is None:
        return True
    asset_resolver = (helpers or {}).get("popo_asset_path")
    if asset_resolver is not None:
        try:
            if asset_resolver(block, assets.get("workdir") or ""):
                return True
        except Exception:  # noqa: BLE001 —— 资产解析异常：按不可达（不猜有图）
            pass
    content_list = assets.get("content_list")
    if not isinstance(content_list, list):
        return False
    try:
        index = int(str(block.get("source_id", "")).rsplit(":", 1)[1])
        source = content_list[index]
        img_path = source.get("img_path", "") or source.get("image_path", "")
        if not isinstance(img_path, str) or not img_path.strip():
            return False
        return bool(Path(img_path).name)
    except (ValueError, IndexError, TypeError, KeyError, AttributeError):
        return False


def _contd_unit_levels(ordered, helpers, toc_entries):
    """章/编层级（与 `_render_popo_body` 切 unit 的同一口径）。

    口径同 `_render_popo_body`：先用目录条目形状（`_spine_from_toc`），无目录信息时
    回退到正文顶层标题的最小 level。返回 (partition_level, spine_level)。
    自 Task 9 删除第二遍 `<p>` 合并后，这个层级与 `nodes["unit"]` 已**没有任何判定或
    输出消费者**，只为历史调用形状保留（含 `_contd_render_groups` 的第三个参数）；
    不要据此声称巡检用了单元证据，是否删除留待后续。
    """
    partition_level, spine_level = helpers["spine_from_toc"](toc_entries or [])
    if spine_level is not None:
        return partition_level, spine_level
    title_levels = sorted({
        block.get("level") for block in ordered
        if block.get("type") == "title"
        and _int_or_none(block.get("level")) is not None
        and block.get("level") > 0
    })
    return partition_level, (title_levels[0] if title_levels else 1)


def _contd_visible(block):
    return _display(block.get("content"))


def _contd_image_bound(block):
    target = block.get("image", -1)
    return _int_or_none(target) is not None and target >= 0


def _contd_styled(block, helpers):
    """渲染层的风格通道判定：这块会进风格容器（不参与段落拼接）。

    口径同 `stage3_epub._render_popo_body.style_key_of`：只有文本类块、正文非空、
    且 `style` 是白名单风格时才算（`style_is_grouped` 只影响分组，不影响"是否成风格块"）。
    """
    if not helpers or helpers.get("block_style") is None:
        return False
    block_type = block.get("type", "text")
    if block_type not in ("", "text", "paragraph"):
        return False
    if not (block.get("content") or "").strip():
        return False
    return helpers["block_style"](block) is not None


def _contd_passive(block):
    """渲染层遇到它既不 flush 段落、也不成为 open_para（版式间隙块）。"""
    block_type = block.get("type", "text")
    if block_type in _CONTD_FLUSH_TYPES:
        return False
    if block_type == "title" and (_int_or_none(block.get("level")) or -1) > 0:
        return False
    if block_type == "page_footnote":
        return True
    if block_type in _CONTD_VISUAL_TYPES and _contd_image_bound(block):
        return True
    return not _contd_visible(block)


def _contd_joinable(block):
    """该块会走渲染层"文本/公式"分支并成为段落——才可能被 contd 拼上。"""
    block_type = block.get("type", "text")
    if block_type in _CONTD_FLUSH_TYPES or block_type == "page_footnote":
        return False
    if block_type in _CONTD_VISUAL_TYPES and _contd_image_bound(block):
        return False
    if block_type == "title" and (_int_or_none(block.get("level")) or -1) > 0:
        return False
    return bool(_contd_visible(block))


def _contd_seg(block, helpers):
    """块内容 → 渲染层段落文本（只做 LaTeX 上标转换，与 `_render_popo_body.convert`
    的标记层一致；标点转换 / `_mathmlify` 未模拟，见 note 的未建模范围）。"""
    content = block.get("content") or ""
    try:
        return helpers["convert_latex_sup"](content)
    except Exception:  # noqa: BLE001 —— 转换失败按原文（保守，不新增判断）
        return content


def _contd_blocker_ref(block, why):
    """blocker 证据（id/type/page + 可解释原因）。"""
    return {
        "id": block.get("id"),
        "type": block.get("type"),
        "page": _block_page(block),
        "why": why,
    }


def _contd_block_ref(block):
    """evidence 里的块摘要（渲染层证据对齐用）。"""
    if not isinstance(block, dict):
        return None
    return {
        "id": block.get("id"),
        "page": _block_page(block),
        "type": block.get("type"),
        "level": block.get("level"),
        "text_chars": len(_contd_visible(block)),
        "tail": _contd_visible(block)[-40:],
    }


def _contd_paragraph_map(ordered, contd_targets, helpers, unit_levels, assets=None):
    """全文档走一遍渲染层的段落状态机，返回"块 → 段落节点"映射。

    与 `_render_popo_body` 的循环同序同规则（`contd` 目标 → `_rule_merge_ok` 回捞 →
    另起一段），风格通道同 `style_key_of`。只记段落归属，不产 HTML。必须是**全文档**
    一遍：`_rule_merge_ok`/`_should_merge` 看的是累计段落文本（未闭合引号、段末标点、
    标题形态都取决于前面的块），从声明处切窗会得出与渲染相反的结论（defend 549 实测）。

    `assets` 为渲染层资产来源（`_contd_asset_model`）：image 只有在渲染真能产出
    `<img>` 时才允许 `inline_image`，否则按 `flush_para` 的硬边界处理。

    返回 (owner, transitions, nodes)：
    - owner: 块 id → 节点 token（"p:<段落起始块 id>" / "elem:<块 id>" / "style:<块 id>"）
    - transitions: 块 id → 该块走了哪条分支（start/contd_join/rule_join/inline_image/
      element/image_no_asset/style/passive）
    - nodes: token → {"kind": "p"|"element"|"style", "start": 起始块 id, "text": 段落文本,
      "unit": 编/章单元序号}——unit 仅为历史调用形状保留，无判定/输出消费者
      （不参与归并，也不出现在候选里）
    """
    partition_level, spine_level = unit_levels
    owner = {}
    transitions = {}
    nodes = {}
    open_text = None
    open_token = None
    open_page = 0
    open_source = None
    chain = 0
    unit = 0
    for index, block in enumerate(ordered):
        block_id = block.get("id")
        key = _int_or_none(block_id)
        block_type = block.get("type", "text")
        level = _int_or_none(block.get("level")) or -1
        if (block_type == "title" and level > 0
                and (level <= spine_level
                     or (partition_level is not None and level <= partition_level))):
            unit += 1
        if _contd_styled(block, helpers):
            open_text, open_token, chain = None, None, 0
            open_source = None
            token = "style:{}".format(block_id)
            nodes.setdefault(token, {"kind": "style", "start": block_id,
                                     "text": "", "unit": unit})
            owner[key] = token
            transitions[key] = "style"
            continue
        if block_type == "image":
            renderable = _contd_image_renderable(block, helpers, assets)
        else:
            renderable = True
        if block_type == "image" and open_text is not None and renderable:
            next_text = helpers["contd_following_text"](ordered, index, contd_targets)
            if helpers["contd_inline_image_ok"](open_text, next_text):
                owner[key] = open_token
                transitions[key] = "inline_image"
                continue
        if block_type in _CONTD_FLUSH_TYPES or (block_type == "title" and level > 0):
            open_text, open_token, chain = None, None, 0
            open_source = None
            token = "elem:{}".format(block_id)
            nodes.setdefault(token, {"kind": "element", "start": block_id,
                                     "text": "", "unit": unit})
            owner[key] = token
            # 无资产图版不产出 `<img>`，但 `flush_para` 已把源段收束——段落边界仍
            # 真实存在，只把"因为取不到资产"记进 transition（见 _contd_kill_why）
            transitions[key] = "element" if renderable else "image_no_asset"
            continue
        if _contd_passive(block):
            transitions[key] = "passive"
            continue
        seg = _contd_seg(block, helpers)
        page = block.get("page", 0)
        if key is not None and key in contd_targets and open_text is not None:
            open_text = helpers["dehyphen_join"](open_text, seg)
            open_page = page
            owner[key] = open_token
            transitions[key] = "contd_join"
            nodes[open_token]["text"] = open_text
            open_source = seg
            continue
        if (open_text is not None and chain < helpers["merge_chain_max"]
                and helpers["rule_merge_ok"](
                    open_text, seg, page, open_page,
                    helpers["previous_text_bbox"](ordered, index), block.get("bbox"),
                    open_source)):
            open_text = helpers["dehyphen_join"](open_text, seg)
            open_page = page
            chain += 1
            owner[key] = open_token
            transitions[key] = "rule_join"
            nodes[open_token]["text"] = open_text
            open_source = seg
            continue
        token = "p:{}".format(block_id)
        nodes.setdefault(token, {"kind": "p", "start": block_id, "text": seg,
                                 "unit": unit})
        open_text, open_token, open_page, chain = seg, token, page, 0
        open_source = seg
        owner[key] = token
        transitions[key] = "start"
    return owner, transitions, nodes


def _contd_render_groups(ordered, helpers, unit_levels, assets=None):
    """块 id → 渲染段落：目标 id 集合 + **一遍**段落状态机的同一口径。

    第四项 `groups` 是节点身份映射（`token → token`）：Popo 生产路径
    `_render_popo_body → _emit_popo_body` 没有第二遍 `<p>` 合并
    （`_merge_broken_paragraphs` 只挂旧引擎），所以这里不做任何 token 归并——
    保留四元返回只为兼容既有调用形状，读到的是第一遍的段落身份。

    `assets`（`_contd_asset_model` 的返回值）透传给 `_contd_paragraph_map`：图版
    资产可达性是这一个模型的一部分，`contd_chain` 与 `paragraph_continuation` 都读它。
    """
    contd_targets = {
        block.get("contd") for block in ordered
        if _int_or_none(block.get("contd")) is not None and block.get("contd") >= 0
    }
    owner, transitions, nodes = _contd_paragraph_map(
        ordered, contd_targets, helpers, unit_levels, assets=assets)
    groups = {token: token for token in nodes}
    return owner, transitions, nodes, groups


def _contd_page_label(block):
    """块页码的可读标签（"第 N 页" / "页码未知"）——给范围外证据用。"""
    page = _block_page(block)
    return "第 {} 页".format(page) if page is not None else "页码未知"


def _contd_kill_why(block, transition):
    """断链块的可解释原因（按它在渲染层走的分支；前缀"源块/中间块/目标块："由调用方加）。"""
    block_type = block.get("type", "text")
    if transition == "style":
        return "走风格容器（style={}）：渲染只把行放进容器，contd 的段落拼接不执行".format(
            block.get("style"))
    if transition == "image_no_asset":
        return ("图版取不到资产（workdir 内没有该 asset，source_id 也解不出 content_list 的 "
                "img_path/image_path）：渲染不产出 `<img>`，flush_para 收束源段落")
    if transition == "element":
        return "{} → flush_para 收束源段落".format(block_type or "element")
    if transition == "passive":
        return "在渲染层被跳过（页脚注/已绑图说明/无正文），不参与段落流"
    return "正文块另起一段（`_rule_merge_ok` 不回捞）：目标块会接到它后面"


def _contd_chain_impl(ctx, params):
    max_candidates = optional_int(params, "max_candidates", 200, minimum=1)
    try:
        blocks = ctx.popo_blocks
    except BcaError as exc:  # 块表缺失 → 软失败（只读巡检不猜）
        return {
            "candidates": [], "counts": {}, "total": 0, "truncated": False,
            "scope": {"book": ctx.book, "workdir": str(ctx.workdir),
                      "blocks_scanned": 0, "declarations": 0, "pages": 0,
                      "sentence_end_gate": False,
                      "max_candidates": max_candidates},
            "note": _CONTD_CHAIN_NOTE + "本轮说明：popo_blocks 不可读（{}）：跳过（软失败）".format(
                _clip(str(exc), 120)),
        }

    notes = []
    ordered = [block for block in (blocks or []) if isinstance(block, dict)]
    by_id = {}
    index_of = {}
    for position, block in enumerate(ordered):
        block_id = block.get("id")
        if _int_or_none(block_id) is None:
            continue
        by_id.setdefault(block_id, block)
        index_of.setdefault(block_id, position)
    helpers = _contd_render_helpers()
    if helpers is None:
        notes.append("渲染模块（stage3_epub）不可用：只报 dangling，"
                     "blocked/unsupported 跳过（少报，不猜）")
        scope = {"available": False, "blocks": [], "toc_entries": [],
                 "body_start": None, "body_end": None, "total_pages": None,
                 "model": "unavailable:helpers_unavailable", "notes": []}
    else:
        scope = _contd_body_scope(ctx, helpers, blocks=ordered)
        notes.extend(scope["notes"])
    body_ids = set()
    for body_block in scope["blocks"]:
        body_id = _int_or_none(body_block.get("id"))
        if body_id is not None:
            body_ids.add(body_id)
    owner, transitions, nodes = ({}, {}, {})
    node_groups = {}
    if helpers is not None and scope["available"]:
        unit_levels = _contd_unit_levels(scope["blocks"], helpers,
                                         scope["toc_entries"])
        assets = _contd_asset_model(ctx)
        if assets is None:
            notes.append("资产来源不可用（无 workdir/content_list）：图版按可渲染处理"
                         "（少报，不新增误报）")
        owner, transitions, nodes, node_groups = _contd_render_groups(
            scope["blocks"], helpers, unit_levels, assets=assets)
        for source, target in scope.get("heading_sources", {}).items():
            owner[source] = "elem:{}".format(target)
            transitions[source] = "heading_lead"
    if helpers is not None and not scope["available"]:
        notes.append("正文渲染范围不可确定（render_model={}）：只报 dangling，"
                     "blocked/unsupported 跳过（少报，不猜）".format(scope["model"]))

    def sentence_finished(text):
        """源块是否已句末（先剥段末上标脚注标记，再判句末标点）。"""
        if helpers is None:
            return False
        core = _CONTD_MARK_TAIL_RE.sub("", text or "").strip()
        core = _CONT_DISPLAY_MARK_TAIL_RE.sub("", core).strip()
        return bool(core) and bool(helpers["sentence_end"].search(core))

    note_continuations = (helpers["footnote_contd_continuations"](scope["blocks"])
                          if helpers is not None else {})
    line_group_ids = helpers["indented_source_line_ids"](ordered) if helpers is not None else set()
    candidates = []
    declarations = 0
    outside_body = 0
    pages_seen = set()
    for position, block in enumerate(ordered):
        raw = block.get("contd", -1)
        value = _int_or_none(raw)
        # contd 缺省/-1 = 无续写（不报）；其它一律是"声明了一个续写"
        if value is not None and value == -1:
            continue
        if value is not None and value < -1:
            problem = "contd={} 是非法负值（无续写应为 -1）".format(value)
        elif value is None:
            problem = "contd={!r} 不是整数块 id".format(raw)
        else:
            problem = None
        declarations += 1
        page = _block_page(block)
        if page is not None:
            pages_seen.add(page)
        source_text = _contd_visible(block)
        base = {
            "page": page,
            "block_id": block.get("id"),
            "type": block.get("type"),
            "contd": raw,
            "target_found": False,
            "next_page": None,
            "between_types": [],
            "tail": source_text[-40:],
            "next_head": "",
        }
        if problem is not None:
            candidates.append(dict(base, **{
                "kind": "dangling",
                "confidence": "high",
                "why": "{}：渲染层解不出目标块，续写声明不会生效（悬空续写引用）".format(
                    problem),
                "evidence": {"source": _contd_block_ref(block), "target": None,
                             "blockers": [], "should_merge": None,
                             "source_sentence_end": False},
            }))
            continue

        target = by_id.get(value)
        target_index = index_of.get(value)
        if target is None:
            candidates.append(dict(base, **{
                "kind": "dangling",
                "confidence": "high",
                "why": "contd 指向不存在的块 id {}：渲染层解不出目标块，"
                       "续写声明不会生效（悬空续写引用）".format(value),
                "evidence": {"source": _contd_block_ref(block), "target": None,
                             "blockers": [], "should_merge": None,
                             "source_sentence_end": False},
            }))
            continue

        base["target_found"] = True
        base["next_page"] = _block_page(target)
        base["next_head"] = _contd_visible(target)[:40]
        between = ordered[position + 1:target_index] if target_index > position else []
        base["between_types"] = [
            item.get("type") for item in between if isinstance(item, dict)]

        if target_index == position:
            candidates.append(dict(base, **{
                "kind": "blocked",
                "confidence": "high",
                "why": "contd 指向自身（块 id {}）：渲染层只有一个块，没有可拼接的续文，"
                       "自指声明不会被执行".format(value),
                "evidence": {"source": _contd_block_ref(block),
                             "target": _contd_block_ref(target), "blockers": [],
                             "should_merge": None, "source_sentence_end": False},
            }))
            continue
        if helpers is None:
            continue  # 渲染层判定不可用：不猜（少报），只保留 dangling
        if not scope["available"]:
            continue  # 正文渲染范围不可确定：不猜 blocked/unsupported

        # 正文渲染范围（`_render_popo_body` 的第一刀）：body 外的块不参与段落拼接。
        # 源块在范围外 → body 渲染不含它，不虚构 front/back 的续写语义（不报）；
        # 目标在范围外 → 目标真实存在，只是 body 不渲染，报 blocked 并说明实际范围
        # （不能当成 dangling）。
        source_in_body = _int_or_none(block.get("id")) in body_ids
        if not source_in_body:
            outside_body += 1
            continue
        if value not in body_ids:
            page_label = _contd_page_label(target)
            if _block_page(target) is None:
                where = "不在正文切片内（页码未知）"
            else:
                where = "在正文渲染范围（第 {}–{} 页）外".format(
                    scope["body_start"], scope["body_end"])
            why = ("contd 目标块 {}（{}）{}：body 渲染不含该块，续写声明在正文内"
                   "不会生效（目标真实存在，只是正文不渲染）"
                   .format(value, page_label, where))
            candidates.append(dict(base, **{
                "kind": "blocked",
                "confidence": "high",
                "why": why,
                "evidence": {"source": _contd_block_ref(block),
                             "target": _contd_block_ref(target), "blockers": [],
                             "should_merge": None, "source_sentence_end": False},
                "body_scope": {"source_in_body": True, "target_in_body": False,
                               "body_start": scope["body_start"],
                               "body_end": scope["body_end"],
                               "render_model": scope["model"]},
            }))
            continue

        if block.get("id") in note_continuations:
            candidates.append(dict(base, **{
                "kind": "note_continuation",
                "confidence": "medium",
                "why": "page_footnote 跨页续注：contd 与未完结源注一致，"
                       "渲染器将相邻续文并回源注，不是正文断段",
                "evidence": {"source": _contd_block_ref(block),
                             "target": _contd_block_ref(target), "blockers": [],
                             "should_merge": None,
                             "source_sentence_end": sentence_finished(block.get("content"))},
            }))
            continue

        if (target_index == position + 1 and value in line_group_ids
                and _int_or_none(block.get("id")) not in line_group_ids):
            candidates.append(dict(base, **{
                "kind": "indented_line_group_entry",
                "confidence": "medium",
                "why": "contd 从普通宽度散文锚点进入同页、同缩进的连续单行组首块："
                       "独立诗行或短行组可能被拼入前段；须看原页复核，不自动清除续写",
                "evidence": {"source": _contd_block_ref(block),
                             "target": _contd_block_ref(target), "blockers": [],
                             "should_merge": None,
                             "source_sentence_end": sentence_finished(block.get("content")),
                             "geometry_guard": "same_page_indented_single_line_group"},
            }))
            continue

        # 渲染层段落归属（第一遍状态机；Popo 生产路径没有第二遍 `<p>` 合并）
        token_source = owner.get(_int_or_none(block.get("id")))
        token_target = owner.get(value)

        def group_of(token):
            if token is None or nodes.get(token, {}).get("kind") != "p":
                return None
            return node_groups.get(token, token)

        joined = (group_of(token_source) is not None
                  and group_of(token_source) == group_of(token_target))
        if nodes.get(token_source, {}).get("kind") != "p":
            killer_index = position              # 源块自己就不是段落
        else:
            killer_index = target_index
            for offset in range(position + 1, target_index + 1):
                candidate_id = _int_or_none(ordered[offset].get("id"))
                if transitions.get(candidate_id) == "passive":
                    # 正常版式间隙块（页脚注 / 已绑图 caption·footnote / 空正文）
                    # 不背锅：它们不改变段落状态，真 blocker 是后面真正断链的块
                    # （qinhan 485→489：脚注 486 正常，image 487 才是 blocker）。
                    continue
                if (group_of(owner.get(candidate_id))
                        != group_of(token_source)):
                    killer_index = offset
                    break
        killer = ordered[killer_index]
        transition = transitions.get(_int_or_none(killer.get("id")), "start")
        if not joined:
            why = _contd_kill_why(killer, transition)
            if killer_index == position:
                why = "源块：" + why
            elif killer_index == target_index:
                why = "目标块：" + why
            else:
                why = "中间块：" + why
            if target_index < position:
                why = ("contd 指向阅读序上游的块 id {}（渲染不会回头拼接），且两块不在同一段："
                       .format(value)) + why
            blockers = [_contd_blocker_ref(killer, why)]
            candidates.append(dict(base, **{
                "kind": "blocked",
                "confidence": "high",
                "why": why + "（contd 声明不会被按声明执行）",
                "evidence": {"source": _contd_block_ref(block),
                             "target": _contd_block_ref(target),
                             "blockers": blockers, "should_merge": None,
                             "source_sentence_end": False},
            }))
            continue

        finished = sentence_finished(block.get("content"))
        merge_ok = None
        if finished:
            merge_ok = bool(helpers["should_merge"](_contd_seg(block, helpers),
                                                   target.get("content") or ""))
        inline_in_chain = joined and any(
            transitions.get(_int_or_none(ordered[offset].get("id"))) == "inline_image"
            for offset in range(position + 1, target_index + 1))
        if merge_ok is False and not inline_in_chain:
            candidates.append(dict(base, **{
                "kind": "unsupported",
                "confidence": "medium",
                "why": "源块已句末且 _should_merge=False：续写声明与文本证据不符"
                       "（需看页图判断是句中断行还是误标 contd）",
                "evidence": {"source": _contd_block_ref(block),
                             "target": _contd_block_ref(target),
                             "blockers": [], "should_merge": False,
                             "source_sentence_end": True},
            }))

    if not declarations:
        notes.append("没有 contd 声明（全部块 contd=-1/缺字段）")
    if scope["available"] and outside_body:
        notes.append("有 {} 条 contd 声明的源块在正文渲染范围（第 {}–{} 页）外："
                     "body 渲染不含源块，不判其渲染归属（不虚构 front/back 续写语义）"
                     .format(outside_body, scope["body_start"], scope["body_end"]))
    counts = {}
    for candidate in candidates:
        counts[candidate["kind"]] = counts.get(candidate["kind"], 0) + 1
    candidates.sort(key=lambda item: (
        item["page"] if isinstance(item["page"], int) else 0,
        item["block_id"] if isinstance(item["block_id"], int) else -1,
    ))
    note = _CONTD_CHAIN_NOTE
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
            "blocks_scanned": len(ordered),
            "blocks_in_body": len(scope["blocks"]),
            "declarations": declarations,
            "declarations_outside_body": outside_body,
            "pages": len(pages_seen),
            "sentence_end_gate": helpers is not None,
            "render_model": scope["model"],
            "body_start": scope["body_start"],
            "body_end": scope["body_end"],
            "max_candidates": max_candidates,
        },
        "note": note,
    }


def _image_text_overlap_impl(ctx, params):
    """只读报告BCA新增裁图对同页原有文字的几何覆盖，不推定删除方向。"""
    max_candidates = optional_int(params, "max_candidates", 100, minimum=1)
    try:
        blocks = ctx.popo_blocks
    except BcaError as exc:
        return {
            "candidates": [], "counts": {}, "total": 0, "truncated": False,
            "scope": {"book": ctx.book, "workdir": str(ctx.workdir),
                      "blocks_scanned": 0, "valid_synthetic_images": 0,
                      "max_candidates": max_candidates},
            "note": "popo_blocks不可读（{}），未扫描；不能把0候选当通过".format(
                _clip(str(exc), 120)),
        }
    from stage3_epub import _popo_asset_path

    images = []
    for block in blocks:
        if not isinstance(block, dict) or block.get("type") != "image" \
                or block.get("source_label") != "bca_insert_image":
            continue
        page = _block_page(block)
        bbox = _pseudo_bbox(block)
        image_id = block.get("id")
        source_id = block.get("source_id")
        if (page is None or bbox is None
                or not isinstance(image_id, int) or isinstance(image_id, bool)
                or not isinstance(source_id, str)
                or not source_id.startswith(f"{ctx.book}:bca_insert_image:")):
            continue
        if not _popo_asset_path(block, str(ctx.workdir)):
            continue
        images.append((page, bbox, image_id, source_id, block))

    candidates = []
    text_blocks_scanned = 0
    for block in blocks:
        if not isinstance(block, dict) or block.get("type") not in (
                "text", "title", "page_footnote") \
                or block.get("source_label") != "text":
            continue
        content = block.get("content")
        page = _block_page(block)
        bbox = _pseudo_bbox(block)
        block_id = block.get("id")
        if (not isinstance(content, str) or not content.strip() or page is None
                or bbox is None or not isinstance(block_id, int)
                or isinstance(block_id, bool)):
            continue
        text_blocks_scanned += 1
        for image_page, image_bbox, image_id, source_id, image in images:
            if image_page != page:
                continue
            ratio = _pseudo_overlap(bbox, image_bbox)
            if ratio < _PSEUDO_IMAGE_OVERLAP_MIN:
                continue
            candidates.append({
                "kind": "synthetic_image_text_overlap",
                "status": "pending_evidence",
                "confidence": "medium",
                "page": page,
                "block_id": block_id,
                "image_id": image_id,
                "source_id": block.get("source_id"),
                "image_source_id": source_id,
                "asset": image.get("asset"),
                "bbox": bbox,
                "image_bbox": image_bbox,
                "overlap": round(ratio, 3),
                "snippet": _clip(content.strip(), 160),
                "required_evidence": ["source_page", "actual_crop", "three_formats"],
                "required_action": ["review_image_text_overlap"],
                "detail": "BCA新增裁图覆盖同页既有文字；须核原页、实际裁图与三格式，可能图文重复，不自动删图、删字或改块",
            })
    candidates.sort(key=lambda item: (item["page"], item["image_id"], item["block_id"]))
    return {
        "candidates": _cap_candidates(candidates, max_candidates),
        "counts": {"synthetic_image_text_overlap": len(candidates)} if candidates else {},
        "total": len(candidates),
        "truncated": len(candidates) > max_candidates,
        "scope": {
            "book": ctx.book, "workdir": str(ctx.workdir),
            "blocks_scanned": len(blocks), "text_blocks_scanned": text_blocks_scanned,
            "valid_synthetic_images": len(images), "max_candidates": max_candidates,
        },
        "note": "只读核BCA新增裁图与同页原始text的重叠对（≥80%），要求真实资产与精确图像来源；普通原生图片、header/footer/page_number、非法几何及无效资产不动作。候选须核原页／裁图／三格式，不自动删图或删字；0候选不等于整书通过。跨页合块造成的重复不靠同页几何关闭。",
    }


#: 规范 check 名与执行顺序（16 项；单 check 平铺旧契约，多 check 返回 results 分组）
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
    "image_text_overlap",
    "contd_chain",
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
    "image_text_overlap": ("max_candidates",),
    "contd_chain": ("max_candidates",),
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
    "image_text_overlap": _image_text_overlap_impl,
    "contd_chain": _contd_chain_impl,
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
    summary="可读性巡检（只读、只报候选，失败方向=少报）：checks=[...] 一次跑 1~16 项——"
            "running_head 运行头/页码泄漏 / chapter_boundary 章节边界吞章 / "
            "note_block 连续注文块＋原始text误标page_footnote待核候选 / "
            "section_number_body 独立编号正文段 / paragraph_continuation 段末延续断段 / "
            "quote_pair 日文引号配对 / quote 引号方向 / "
            "readability_sample 抽读 N 页 digest / heading_coverage 目录↔Stage1↔标题三方覆盖 / "
            "latex_glyph TeX 缺字形与损坏字符 / cover_guard 封面三格式+源图守卫 / "
            "jp_proofread 日文 OCR 校对（年号/拉丁 O/close-only 引号）/ table_structure 表格结构（colspan/列数/空列）/ "
            "pseudo_text 生成失败伪文字候选（图片内文字/幻觉循环/乱码串）/ "
            "image_text_overlap BCA新增裁图覆盖同页既有文字（只读，不自动删图或删字）/ "
            "contd_chain 续写链（悬空/渲染断链/文本证据不符，只报不写）；"
            "单 check 返回平铺旧契约，多 check 返回 results 分组",
    params={
        "checks": {"type": "list[str]", "required": True,
                   "desc": "要跑的巡检项（可多选，共 16 项）：running_head / chapter_boundary / "
                           "note_block / section_number_body / paragraph_continuation / "
                           "quote_pair / quote / readability_sample / heading_coverage / "
                           "latex_glyph / cover_guard / jp_proofread / table_structure / "
                           "pseudo_text / image_text_overlap / contd_chain"},
        "max_candidates": {"type": "int", "required": False,
                           "desc": "候选列表最多返回条数（各 check 缺省：running_head 200 / "
                                   "chapter_boundary 200 / note_block 100 / section_number_body 200 / "
                                   "paragraph_continuation 400 / quote_pair 200 / heading_coverage 200 / "
                                   "latex_glyph 200 / cover_guard 50 / jp_proofread 200 / table_structure 100 / "
                                   "pseudo_text 200 / image_text_overlap 100 / contd_chain 200）；cap 只影响返回条数，"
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
                          "overlap/evidence{signals}；contd_chain 候选带 kind(confidence)/"
                          "block_id/contd/next_page/target_found/between_types/tail/next_head/why/"
                          "evidence{source/target/blockers/should_merge}）",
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

