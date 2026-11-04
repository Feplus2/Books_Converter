"""footnote_tools.py — 脚注/尾注 marker ↔ 注文绑定数据层（第 6 场，2026-10-31）。

背景与口径见 docs/BCA-脚注映射-挂账.md §0–§8。目标：把"正文 marker（圈码上标 /
sup / 裸上标 / 方括号编号…）↔ 注文（page_footnote 块 / 章末书末注释节）"的绑定
做成可验收的数据层，渲染层只消费 binding、不猜。

4 个工具：

- footnote_inventory  只读：清点全书 marker 与注文（块 id/页/形态/上下文/旧规则是否已链），
                      以及章末/书末注释节（连续编号注文块）；
- footnote_candidates 只读，两个 mode（都不写盘，落盘用 footnote_bind）：
                      mode=candidates（默认）=为每个 marker 生成候选注文（同页优先 /
                      编号连续 / 注节编号匹配 / 近邻注节），给 high|medium|low + 证据；
                      mode=endnote=只看章末/书末注释节（连续注文块 + 编号）与正文 marker
                      按编号配对，输出候选 binding（原 endnote_pair，M4 合并入口，行为不变）；
- footnote_bind       写：全量校验一批 binding → dry_run（默认 true）→ 真写
                      workdir/footnote_bindings.json（旧文件快照 + 审计日志）；任一条
                      非法则整批不写；
- footnote_audit      只读：读 popo + footnote_bindings.json 查链接图（marker/注文
                      存在性、一 marker 多目标冲突、未绑定 marker、未引用注文），
                      可选 mode=products 统计 EPUB/md 产物的 noteref/脚注锚点。

工具面合并（2026-11-01 M4）：原 endnote_pair 并入 footnote_candidates(mode=endnote)，
旧工具名已从注册表移除（调用 = 未知工具）；两个 mode 的专有参数做跨参数拒绝。

数据契约（§8.1，workdir/footnote_bindings.json，可选；无文件 = 旧行为）：

    {
      "version": 1,
      "book": "baci",
      "updated": "2026-10-31T22:00:00+08:00",
      "bindings": [
        {"marker_block_id": 63, "page": 9, "marker": "①",
         "note_block_id": 65, "confidence": "high",
         "evidence": {"kind": "same_page", "detail": "同页 p9 注文块…"}}
      ],
      "unbound": [{"marker_block_id": 21, "page": 4, "marker": "①",
                   "reason": "未绑定（无候选/置信不足/待人工）"}],
      "notes_unreferenced": [65]
    }

约定：
- 多 marker 可指向同一注文（同前注）；一个 marker（同一块内同一 marker 串）只能有一个目标；
- 未引用注文保留、不删不隐藏；拿不准 → 不绑定（不造悬空链接）；
- 失败方向 = 不动作：参数/数据异常一律 BcaError（registry 包成 ok=false），
  写工具全量校验后才写、写前自动快照、写后记审计；只读工具不写任何文件。
"""

from __future__ import annotations

import re
import time
import zipfile
from pathlib import Path

from .context import BcaError, read_json, write_json_atomic
from .pdf_tools import optional_bool, optional_int, optional_str
from .registry import tool
from .safety_tools import create_snapshot

# ── 常量 ────────────────────────────────────────────────────────

BINDINGS_NAME = "footnote_bindings.json"
BINDINGS_VERSION = 1

#: 输出列表默认上限（counts 仍是全量；超出列表截断、truncated=true）
MAX_MARKERS_DEFAULT = 300
MAX_NOTES_DEFAULT = 300
MAX_SECTIONS_DEFAULT = 100
MAX_FINDINGS_DEFAULT = 200
MAX_PAIRS_DEFAULT = 200
#: 每个 marker 最多候选数 / 总候选上限
CANDIDATE_MAX_DEFAULT = 5
CANDIDATE_MAX_CAP = 20
#: 候选中文本注节（章末/书末注）的最大跨页距离
ENDNOTE_DISTANCE_DEFAULT = 60

SNIPPET_CHARS = 140
NOTE_SNIPPET_CHARS = 160
#: 注文块单条字符上限（与 scan_tools.NOTE_ITEM_MAX 同口径）
NOTE_ITEM_MAX = 1200
#: 章末/书末注连续块最少连数、相邻页差上限
NOTE_RUN_MIN = 3
#: mode=endnote 认作"注释节"的最少注文块数（单条 page_footnote 更像是丢了 marker 的页脚注）
ENDNOTE_SECTION_MIN_NOTES = 2
NOTE_RUN_PAGE_GAP = 1
#: 注释节内相邻注文允许的页差
SECTION_PAGE_GAP = 2
#: 单块最多扫描字符数（防异常超长块拖慢；正常正文块远小于此值）
BLOCK_SCAN_MAX = 20000

#: marker 可出现的块类型（正文/标题/段落；注文块不做 marker 容器）
MARKER_CONTAINER_TYPES = ("text", "title", "paragraph")
#: 可作 binding 目标的注文块类型（text/paragraph 需开头编号与 marker 对应）
NOTE_TYPES = ("page_footnote", "text", "paragraph", "footnote")
CONFIDENCES = ("high", "medium", "low")
CONFIDENCE_RANK = {"high": 0, "medium": 1, "low": 2}
EVIDENCE_KINDS = ("same_page", "numbering", "endnote", "page_image")

CIRCLED_CHARS = "①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳㉑㉒㉓㉔㉕㉖㉗㉘㉙㉚㉛㉜㉝㉞㉟"
CIRCLED_INDEX = {ch: index + 1 for index, ch in enumerate(CIRCLED_CHARS)}
_SYMBOL_CHARS = "*†‡§¶"

# ── marker 正则 ─────────────────────────────────────────────────

#: LaTeX 上标（MinerU 主形态）：$^{①}$ / $^{26}$ / $^{*}$
_LATEX_SUP_RE = re.compile(r"\$\^\{([^{}]{1,8})\}\$")
#: HTML 上标：<sup>①</sup>（渲染产物/手写）
_HTML_SUP_RE = re.compile(r"<sup>([^<]{1,12})</sup>", re.I)
#: 裸上标：^{26} / ^{①}（是否在数学区外另判）
_BARE_SUP_RE = re.compile(r"\^\{([^{}]{1,8})\}")

#: Unicode 上标数字（¹²³…；用户验收 2026-11-04：chengshi 标题用 ¹ 做脚注 marker，
#: 旧工具只认 LaTeX/<sup>/裸 ^{..}/方括号/圈码 → 识别不到，绑定不上）
_UNICODE_SUP_TRANS = str.maketrans({
    "¹": "1", "²": "2", "³": "3",
    "⁰": "0", "⁴": "4", "⁵": "5", "⁶": "6",
    "⁷": "7", "⁸": "8", "⁹": "9",
})
_UNICODE_SUP_RE = re.compile(r"(?<![A-Za-z0-9])(["
                              "¹²³⁰⁴⁵⁶"
                              "⁷⁸⁹]{1,3})(?![A-Za-z])")
#: 数学区（用于裸上标/方括号判定：数学区内的 ^ 与 [ 不算 marker）
_MATH_SPAN_RE = re.compile(r"\$[^$]{1,400}\$")
#: 方括号编号：[1] / [26]
_BRACKET_RE = re.compile(r"\[(\d{1,3})\]")
#: 裸圈码：①-⑳ 等（是否 marker 由候选证据判定；inventory 只做清单）
_CIRCLED_RE = re.compile("[" + CIRCLED_CHARS + "]")

#: CIP/版权页编目串（baci p4 "I. ①八… II. ①温…"、liuqing p3 "Ⅰ．①刘…"）
#: 这些块里的圈码是分类号/作者，不是脚注 marker → 少报（不扫）。
_CIP_LIKE_RE = re.compile(
    r"(图书在版编目|CIP\s*数据|ISBN|Ⅰ．|Ⅳ．|(?<![A-Za-z])I{1,3}V?\.\s*①)",
    re.I,
)

#: 旧规则（stage3_epub._fn_marker_of）口径复制：仅用于报告"当前规则是否已链"。
_STAGE3_FN_MARK_RE = re.compile(r"^\s*([①②③④⑤⑥⑦⑧⑨⑩]|\d{1,2}[.、]|\[\d{1,2}\])")

#: 章末注列表里"看起来是目录行"的块（末尾 / 页码 或 …… 页码）：text 型注文 run 排除
_TOC_LIKE_RE = re.compile(r"(?:[/／]\s*\d{1,4}|[.·…]{3,}\s*\d{1,4})\s*$")

_WS_RE = re.compile(r"[\s\u3000]+")


# ── 通用小工具 ──────────────────────────────────────────────────

def _now_iso():
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _clip(text, limit=SNIPPET_CHARS):
    if not isinstance(text, str):
        return ""
    flat = _WS_RE.sub(" ", text).strip()
    if len(flat) <= limit:
        return flat
    return flat[:limit] + "…"


def _snippet(content, start, marker_len, limit=SNIPPET_CHARS):
    """marker 前后上下文（压白、带省略号），用于人工核对。"""
    if not isinstance(content, str):
        return ""
    left = max(0, start - limit // 2)
    right = min(len(content), start + marker_len + limit // 2)
    snippet = _clip(content[left:right], limit)
    prefix = "…" if left > 0 else ""
    suffix = "…" if right < len(content) else ""
    return prefix + snippet + suffix


def _key_json(key):
    if key is None:
        return None
    return {"kind": key[0], "value": key[1]}


def _keys_equal(a, b):
    return a is not None and b is not None and a == b


def _keys_numeric_equiv(a, b):
    """圈码 ↔ 阿拉伯数字视为"数值等价、形态不同"（仅同页低/中置信证据用）。"""
    if a is None or b is None or a == b:
        return False
    if a[0] in ("number", "circled") and b[0] in ("number", "circled"):
        return a[1] == b[1]
    return False


def _display_marker(raw):
    if raw is None:
        return None
    key = _marker_key(raw)
    if key is None:
        return str(raw).strip() or None
    if key[0] == "number":
        return str(key[1])
    if key[0] == "alpha":
        return key[1]
    return str(raw).strip()


# ── marker 识别 ─────────────────────────────────────────────────

def _marker_key(raw):
    """marker 串 → (kind, value)；不可识别返回 None。

    kind ∈ number（1..999）/ circled（①..㉟）/ alpha（单字母）/ symbol（*†‡§¶）。
    容忍方括号/圆括号包裹与尾随点号（"1." / "[1]" / "①"）。
    """
    if not isinstance(raw, str):
        return None
    text = raw.strip()
    if not text:
        return None
    text = text.strip("()[]{}（）【】〔〕〈〉《》")
    text = text.rstrip(".、．)）:：;；")
    text = text.strip()
    if not text:
        return None
    # Unicode 上标数字 → ASCII（¹→1）；否则 text.isdigit() 为 True 时 int() 会炸。
    text = text.translate(_UNICODE_SUP_TRANS)
    if text in CIRCLED_INDEX:
        return ("circled", CIRCLED_INDEX[text])
    if text.isdigit():
        value = int(text)
        return ("number", value) if 0 < value <= 999 else None
    if len(text) == 1 and text.isascii() and text.isalpha():
        return ("alpha", text.lower())
    if text in _SYMBOL_CHARS:
        return ("symbol", text)
    return None


def _mask_spans(chars, start, end):
    for index in range(max(0, start), min(len(chars), end)):
        chars[index] = " "


def _marker_occurrences(content):
    """扫描一段文本里的所有 marker 出现处。

    返回 list[{marker, form, start, key}]；form ∈ latex_sup / html_sup /
    bare_sup / bracket / circled。只做"这看起来像 marker"的清单，不判定是否脚注。

    失败方向 = 少报：数学区内的 ^{...} / [n] 不算；CIP 编目串所在块由调用方整块跳过。
    """
    if not isinstance(content, str) or not content:
        return []
    text = content[:BLOCK_SCAN_MAX]
    occurrences = []
    chars = list(text)

    # 1) LaTeX 上标：优先且整段掩码，避免 ① 在 $^{①}$ 里被重复计为裸圈码。
    for match in _LATEX_SUP_RE.finditer(text):
        key = _marker_key(match.group(1))
        if key is not None:
            occurrences.append({
                "marker": match.group(1),
                "form": "latex_sup",
                "start": match.start(),
                "key": key,
            })
        _mask_spans(chars, match.start(), match.end())

    base = "".join(chars)
    # 2) HTML 上标
    for match in _HTML_SUP_RE.finditer(base):
        key = _marker_key(match.group(1))
        if key is not None:
            occurrences.append({
                "marker": match.group(1),
                "form": "html_sup",
                "start": match.start(),
                "key": key,
            })
        _mask_spans(chars, match.start(), match.end())

    base = "".join(chars)
    math_spans = [(m.start(), m.end()) for m in _MATH_SPAN_RE.finditer(base)]

    def _in_math(position):
        return any(start <= position < end for start, end in math_spans)

    # 3) 裸上标 ^{...}（数学区外；反斜杠转义跳过）
    for match in _BARE_SUP_RE.finditer(base):
        if _in_math(match.start()):
            continue
        if match.start() > 0 and base[match.start() - 1] == "\\":
            continue
        key = _marker_key(match.group(1))
        if key is not None:
            occurrences.append({
                "marker": match.group(1),
                "form": "bare_sup",
                "start": match.start(),
                "key": key,
            })
        _mask_spans(chars, match.start(), match.end())

    # 3b) 裸 Unicode 上标数字（¹²³…；数学区外；m² / 10³ 这类前后带字母数字的跳过）
    base = "".join(chars)
    for match in _UNICODE_SUP_RE.finditer(base):
        if _in_math(match.start()):
            continue
        key = _marker_key(match.group(1))
        if key is not None:
            occurrences.append({
                "marker": match.group(1),
                "form": "unicode_sup",
                "start": match.start(),
                "key": key,
            })
        _mask_spans(chars, match.start(), match.end())

    # 4) 方括号编号 [n]（数学区外）
    base = "".join(chars)
    for match in _BRACKET_RE.finditer(base):
        if _in_math(match.start()):
            continue
        key = _marker_key(match.group(1))
        if key is None:
            continue
        occurrences.append({
            "marker": match.group(0),
            "form": "bracket",
            "start": match.start(),
            "key": key,
        })
        _mask_spans(chars, match.start(), match.end())

    # 5) 裸圈码（数学区外；已被上面各形态掩码的不重复计）
    base = "".join(chars)
    for match in _CIRCLED_RE.finditer(base):
        if _in_math(match.start()):
            continue
        key = _marker_key(match.group(0))
        if key is None:
            continue
        occurrences.append({
            "marker": match.group(0),
            "form": "circled",
            "start": match.start(),
            "key": key,
        })

    occurrences.sort(key=lambda item: item["start"])
    return occurrences


# ── 注文开头编号识别 ────────────────────────────────────────────

def _note_leading(content, allow_space_number=True):
    """注文块开头编号：返回 {raw, marker, key} 或 None。

    allow_space_number=False 用于 text 型注文候选（严格 N. 形式，防目录行）。
    """
    if not isinstance(content, str):
        return None
    text = content.strip()
    if not text:
        return None

    match = re.match(r"^\$\^\{([^{}]{1,8})\}\$", text)
    if match:
        key = _marker_key(match.group(1))
        if key is not None:
            return {"raw": match.group(0), "marker": _display_marker(match.group(1)),
                    "key": key}
    match = re.match(r"^<sup>([^<]{1,12})</sup>", text, re.I)
    if match:
        key = _marker_key(match.group(1))
        if key is not None:
            return {"raw": match.group(0), "marker": _display_marker(match.group(1)),
                    "key": key}
    match = re.match(r"^\[(\d{1,3})\]", text)
    if match:
        key = _marker_key(match.group(1))
        if key is not None:
            return {"raw": match.group(0), "marker": str(key[1]), "key": key}
    match = re.match("^([" + CIRCLED_CHARS + "])", text)
    if match:
        key = _marker_key(match.group(1))
        if key is not None:
            return {"raw": match.group(0), "marker": match.group(1), "key": key}
    match = re.match(r"^(\d{1,3})[.、．)]", text)
    if match:
        key = ("number", int(match.group(1)))
        return {"raw": match.group(0), "marker": str(key[1]), "key": key}
    if allow_space_number:
        match = re.match(r"^(\d{1,3})\s+(?=\S)", text)
        if match:
            key = ("number", int(match.group(1)))
            return {"raw": match.group(0).strip(), "marker": str(key[1]), "key": key}
    match = re.match(r"^([A-Za-z])[.)]\s*", text)
    if match:
        key = ("alpha", match.group(1).lower())
        return {"raw": match.group(0), "marker": key[1], "key": key}
    match = re.match(r"^([*†‡§¶])\s*(?=\S)", text)
    if match:
        key = ("symbol", match.group(1))
        return {"raw": match.group(0), "marker": match.group(1), "key": key}
    return None


def _stage3_fn_marker(text):
    """复制 stage3_epub._fn_marker_of 的口径（仅报告"旧规则是否已链"用）。"""
    value = (text or "").strip()
    match = re.match(r"^\$\^\{(.+?)\}\$", value)
    if match:
        return match.group(1)
    match = _STAGE3_FN_MARK_RE.match(value)
    if match:
        return match.group(1)
    match = re.match(r"^([a-z])[.)]\s", value)
    if match:
        return match.group(1)
    return None


# ── 块表 / 结构小工具 ───────────────────────────────────────────

def _block_content(block):
    content = block.get("content")
    return content if isinstance(content, str) else ""


def _block_page(block):
    page = block.get("page")
    return page if _is_int(page) else None


def _block_type(block):
    block_type = block.get("type")
    return block_type if isinstance(block_type, str) else ""


def _index_blocks(blocks):
    """popo 块表 id 索引；重复/非整数 id 视为数据异常（BcaError，不猜）。"""
    by_id = {}
    duplicates = []
    for block in blocks:
        if not isinstance(block, dict) or not _is_int(block.get("id")):
            continue
        block_id = block["id"]
        if block_id in by_id:
            duplicates.append(block_id)
            continue
        by_id[block_id] = block
    if duplicates:
        raise BcaError("popo_blocks.json 存在重复 id {}，拒绝处理（数据异常）".format(
            sorted(set(duplicates))))
    return by_id


def _structure_or_none(ctx):
    try:
        return ctx.structure
    except BcaError:
        return None


def _matter_of_page(structure, page):
    """页所属 front/back matter：(scope, label)；body/未知返回 (None, None)。"""
    if not isinstance(structure, dict) or not _is_int(page):
        return None, None
    for key, scope in (("front_matter", "front_matter"),
                       ("back_matter", "back_matter")):
        for item in structure.get(key) or []:
            if not isinstance(item, dict):
                continue
            start = item.get("page_start")
            end = item.get("page_end")
            if not (_is_int(start) and _is_int(end)):
                continue
            if start <= page <= end:
                label = item.get("label")
                return scope, label if isinstance(label, str) else None
    return None, None


def _is_cip_like(content):
    return bool(_CIP_LIKE_RE.search(content or ""))


def _looks_like_toc_item(content):
    return bool(_TOC_LIKE_RE.search(content or ""))


# ── 注文候选 / 注释节 ───────────────────────────────────────────

def _text_note_item(block, block_index):
    """text/paragraph 型注文候选：严格编号开头 + 非目录行 + 非标题。"""
    if not isinstance(block, dict):
        return None
    block_type = _block_type(block)
    if block_type not in ("text", "paragraph", "footnote"):
        return None
    content = _block_content(block).strip()
    if not content or len(content) > NOTE_ITEM_MAX:
        return None
    if _looks_like_toc_item(content):
        return None
    leading = _note_leading(content, allow_space_number=False)
    if leading is None:
        return None
    return {
        "note_block_id": block.get("id"),
        "block_index": block_index,
        "page": _block_page(block),
        "block_type": block_type,
        "note_kind": "text_run",
        "marker": leading["marker"],
        "marker_raw": leading["raw"],
        "key": leading["key"],
        "content": content,
        "snippet": _clip(content, NOTE_SNIPPET_CHARS),
    }


def _detect_text_note_runs(blocks):
    """连续编号 text 型注文块 run（编号逐个 +1、页差 ≤1、≥3 连）。"""
    runs = []
    current = []
    for index, block in enumerate(blocks):
        item = _text_note_item(block, index)
        if item is None:
            if len(current) >= NOTE_RUN_MIN:
                runs.append(list(current))
            current = []
            continue
        if current:
            previous = current[-1]
            page_ok = (
                item["page"] is not None and previous["page"] is not None
                and 0 <= item["page"] - previous["page"] <= NOTE_RUN_PAGE_GAP
            )
            key_ok = (
                item["key"][0] == previous["key"][0]
                and item["key"][1] == previous["key"][1] + 1
            )
            if page_ok and key_ok:
                current.append(item)
                continue
            if len(current) >= NOTE_RUN_MIN:
                runs.append(list(current))
            current = [item]
            continue
        current = [item]
    if len(current) >= NOTE_RUN_MIN:
        runs.append(list(current))
    return runs


def _page_footnote_items(blocks):
    items = []
    for index, block in enumerate(blocks):
        if not isinstance(block, dict) or _block_type(block) != "page_footnote":
            continue
        content = _block_content(block).strip()
        if not content:
            continue
        leading = _note_leading(content, allow_space_number=True)
        items.append({
            "note_block_id": block.get("id"),
            "block_index": index,
            "page": _block_page(block),
            "block_type": "page_footnote",
            "note_kind": "page_footnote",
            "marker": leading["marker"] if leading else None,
            "marker_raw": leading["raw"] if leading else None,
            "key": leading["key"] if leading else None,
            "content": content,
            "snippet": _clip(content, NOTE_SNIPPET_CHARS),
        })
    return items


def _can_join_section(previous, item):
    previous_page = previous.get("page")
    page = item.get("page")
    if not (_is_int(previous_page) and _is_int(page)):
        return False
    gap = page - previous_page
    if gap < 0 or gap > SECTION_PAGE_GAP:
        return False
    previous_key = previous.get("key")
    key = item.get("key")
    if key is not None and previous_key is not None:
        return (
            key[0] == previous_key[0]
            and key[1] == previous_key[1] + 1
        )
    if key is None and previous_key is not None:
        # 无编号注文（续注/整段引文）允许并入当前注节
        return gap == 0
    if previous_key is None:
        return gap == 0
    return False


def _finalize_section(items, section_number, structure, markers_by_page):
    pages = []
    for item in items:
        page = item.get("page")
        if _is_int(page) and page not in pages:
            pages.append(page)
    source = "page_footnote"
    if all(item["note_kind"] == "text_run" for item in items):
        source = "text_run_section"
    elif any(item["note_kind"] == "text_run" for item in items):
        source = "mixed"
    first_page = pages[0] if pages else None
    last_page = pages[-1] if pages else None
    matter_scope, matter_label = _matter_of_page(structure, first_page)
    page_scope = bool(pages) and all(
        page in markers_by_page for page in pages
    )
    if page_scope:
        scope = "page"
    elif matter_scope == "back_matter":
        scope = "book_end"
    elif matter_scope == "front_matter":
        scope = "front_matter"
    else:
        scope = "chapter_end"
    keys = [item["key"] for item in items if item.get("key")]
    return {
        "section_id": "s{}".format(section_number),
        "source": source,
        "scope": scope,
        "matter_label": matter_label,
        "start_page": first_page,
        "end_page": last_page,
        "pages": pages,
        "block_ids": [item["note_block_id"] for item in items],
        "note_count": len(items),
        "markers": [item["marker"] for item in items],
        "marker_range": (
            [keys[0][1], keys[-1][1]] if keys else None
        ),
    }


def _build_note_sections(note_items, structure, markers_by_page):
    sections = []
    current = []
    for item in note_items:
        if not current:
            current = [item]
            continue
        if _can_join_section(current[-1], item):
            current.append(item)
            continue
        sections.append(_finalize_section(
            current, len(sections) + 1, structure, markers_by_page))
        current = [item]
    if current:
        sections.append(_finalize_section(
            current, len(sections) + 1, structure, markers_by_page))
    return sections


# ── 全书分析（inventory / candidates / audit 共用）──

def _analyze(ctx):
    """读 popo 块表并产出：markers / notes / note_sections / 索引。

    只读；数据异常（popo 非列表/id 重复）抛 BcaError，不猜。
    """
    blocks = ctx.popo_blocks
    by_id = _index_blocks(blocks)
    structure = _structure_or_none(ctx)

    markers = []
    markers_by_page = {}
    cip_like_blocks = 0
    for block in blocks:
        if not isinstance(block, dict):
            continue
        if _block_type(block) not in MARKER_CONTAINER_TYPES:
            continue
        content = _block_content(block)
        if not content:
            continue
        if _is_cip_like(content):
            cip_like_blocks += 1
            continue
        page = _block_page(block)
        seen_in_block = set()
        for occurrence in _marker_occurrences(content):
            dedupe_key = (block.get("id"), occurrence["marker"])
            if dedupe_key in seen_in_block:
                continue
            seen_in_block.add(dedupe_key)
            flags = []
            if not content[:occurrence["start"]].strip():
                flags.append("block_start")
            if occurrence["form"] == "circled":
                position = occurrence["start"]
                previous_char = content[position - 1] if position > 0 else ""
                next_char = (
                    content[position + 1] if position + 1 < len(content) else "")
                if previous_char in CIRCLED_INDEX or next_char in CIRCLED_INDEX:
                    flags.append("circled_adjacent")
            entry = {
                "marker_block_id": block.get("id"),
                "page": page,
                "block_type": _block_type(block),
                "marker": occurrence["marker"],
                "form": occurrence["form"],
                "start": occurrence["start"],
                "key": occurrence["key"],
                "snippet": _snippet(
                    content, occurrence["start"], len(occurrence["marker"])),
                "at_block_start": "block_start" in flags,
                "flags": flags,
            }
            markers.append(entry)
            if _is_int(page):
                markers_by_page.setdefault(page, []).append(entry)

    text_runs = _detect_text_note_runs(blocks)
    text_run_items = []
    for run in text_runs:
        text_run_items.extend(run)

    page_footnote_items = _page_footnote_items(blocks)

    all_items = sorted(
        page_footnote_items + text_run_items,
        key=lambda item: (
            item.get("block_index") if _is_int(item.get("block_index")) else 10 ** 9
        ),
    )
    sections = _build_note_sections(all_items, structure, markers_by_page)
    block_to_section = {}
    for section in sections:
        for block_id in section["block_ids"]:
            block_to_section[block_id] = section["section_id"]

    notes = page_footnote_items + text_run_items
    for note in notes:
        section_id = block_to_section.get(note["note_block_id"])
        note["section_id"] = section_id
    notes.sort(key=lambda item: (
        item.get("block_index") if _is_int(item.get("block_index")) else 10 ** 9
    ))

    notes_by_page = {}
    note_by_id = {}
    for note in notes:
        note_by_id[note["note_block_id"]] = note
        if _is_int(note["page"]):
            notes_by_page.setdefault(note["page"], []).append(note)

    for note in notes:
        note["marker_s3"] = (
            _stage3_fn_marker(note["content"])
            if note["note_kind"] == "page_footnote" else None
        )
        note["current_rule_linked"] = False

    # 旧规则已链判定（stage3 口径：同页第一条未 claimed 的同名 marker）
    marker_raw_by_page = {}
    for marker in markers:
        if _is_int(marker["page"]):
            marker_raw_by_page.setdefault(marker["page"], set()).add(marker["marker"])
    for note in notes:
        page = note["page"]
        if note["marker_s3"] and _is_int(page):
            note["current_rule_linked"] = (
                note["marker_s3"] in marker_raw_by_page.get(page, set())
            )

    result = {
        "blocks": blocks,
        "by_id": by_id,
        "structure": structure,
        "markers": markers,
        "markers_by_page": markers_by_page,
        "notes": notes,
        "notes_by_page": notes_by_page,
        "note_by_id": note_by_id,
        "page_footnote_notes": page_footnote_items,
        "text_run_notes": text_run_items,
        "sections": sections,
        "block_to_section": block_to_section,
        "cip_like_blocks_skipped": cip_like_blocks,
    }
    result["slots"] = _marker_slots(result)
    return result


def _marker_slots(analysis):
    """绑定粒度：同一块内同一 marker 串只保留第一次出现。"""
    slots = []
    seen = set()
    for marker in analysis["markers"]:
        key = (marker.get("marker_block_id"), marker.get("marker"))
        if key in seen:
            continue
        seen.add(key)
        slots.append(marker)
    return slots


def _read_bindings(ctx, strict=False):
    """读 workdir/footnote_bindings.json；不存在 = 旧行为（不报错）。

    strict=True（bind 用）：JSON/schema 非法抛 BcaError，绝不覆盖旧文件；
    strict=False（inventory/audit 用）：错误记在 error 字段，继续其他分析。
    """
    path = ctx.workdir / BINDINGS_NAME
    info = {
        "path": str(path),
        "exists": path.is_file(),
        "error": None,
        "version": None,
        "bindings": [],
        "unbound": [],
        "notes_unreferenced": [],
    }
    if not info["exists"]:
        return info
    try:
        data = read_json(path)
    except BcaError as exc:
        if strict:
            raise
        info["error"] = str(exc)
        return info
    if not isinstance(data, dict):
        message = "{} 顶层必须是 JSON 对象".format(BINDINGS_NAME)
        if strict:
            raise BcaError(message)
        info["error"] = message
        return info
    version = data.get("version", 1)
    if not _is_int(version) or version != BINDINGS_VERSION:
        message = "{} 的 version 不受支持: {!r}（只支持 {}）".format(
            BINDINGS_NAME, version, BINDINGS_VERSION)
        if strict:
            raise BcaError(message)
        info["error"] = message
        return info
    info["version"] = version
    raw_bindings = data.get("bindings")
    if not isinstance(raw_bindings, list):
        message = "{} 的 bindings 必须是数组".format(BINDINGS_NAME)
        if strict:
            raise BcaError(message)
        info["error"] = message
        return info
    bindings = []
    for index, item in enumerate(raw_bindings):
        if not isinstance(item, dict):
            message = "{} bindings[{}] 不是对象".format(BINDINGS_NAME, index)
            if strict:
                raise BcaError(message)
            info["error"] = message
            return info
        marker_block_id = item.get("marker_block_id")
        note_block_id = item.get("note_block_id")
        marker = item.get("marker")
        if not (_is_int(marker_block_id) and _is_int(note_block_id)
                and isinstance(marker, str) and marker.strip()):
            message = "{} bindings[{}] 缺 marker_block_id/marker/note_block_id".format(
                BINDINGS_NAME, index)
            if strict:
                raise BcaError(message)
            info["error"] = message
            return info
        confidence = item.get("confidence", "medium")
        if confidence not in CONFIDENCES:
            message = "{} bindings[{}].confidence 非法: {!r}".format(
                BINDINGS_NAME, index, confidence)
            if strict:
                raise BcaError(message)
            info["error"] = message
            return info
        evidence = item.get("evidence")
        if strict:
            evidence = _normalize_evidence(evidence, allow_none=True)
            if evidence is _INVALID:
                raise BcaError(
                    "{} bindings[{}].evidence 非法（须为 {{kind, detail}} 或该对象数组）"
                    .format(BINDINGS_NAME, index))
        bindings.append({
            "marker_block_id": marker_block_id,
            "page": item.get("page"),
            "marker": marker.strip(),
            "note_block_id": note_block_id,
            "confidence": confidence,
            "evidence": evidence,
        })
    info["bindings"] = bindings
    for key in ("unbound", "notes_unreferenced"):
        value = data.get(key)
        info[key] = value if isinstance(value, list) else []
    return info


def _bound_marker_map(bindings):
    """(marker_block_id, marker) -> note_block_id；重复冲突保留第一条并计数。"""
    bound = {}
    conflicts = []
    for binding in bindings:
        key = (binding.get("marker_block_id"), binding.get("marker"))
        note_id = binding.get("note_block_id")
        if key in bound and bound[key] != note_id:
            conflicts.append({"marker_block_id": key[0], "marker": key[1],
                              "note_block_ids": [bound[key], note_id]})
            continue
        bound[key] = note_id
    return bound, conflicts


def _notes_referenced(bindings):
    referenced = set()
    for binding in bindings:
        note_id = binding.get("note_block_id")
        if _is_int(note_id):
            referenced.add(note_id)
    return referenced


# ── 候选生成 ────────────────────────────────────────────────────

def _section_distance(section, page):
    """marker 页 → 注节距离：注节完全在 marker 之前返回 -1，跨页包含返回 0。"""
    if not _is_int(page):
        return None
    start = section.get("start_page")
    end = section.get("end_page")
    if not (_is_int(start) and _is_int(end)):
        return None
    if start <= page <= end:
        return 0
    if start > page:
        return start - page
    return -1


def _section_note_for_key(section, key, note_by_id):
    """注节内编号与 marker 精确对应的注文（取第一条）。"""
    if key is None:
        return None
    notes = []
    for block_id in section.get("block_ids") or []:
        note = note_by_id.get(block_id)
        if note is not None:
            notes.append(note)
    exact = [note for note in notes if note.get("key") == key]
    if not exact:
        return None
    return exact[0]


def _section_first_note_index(section, note_block_id, note_by_id):
    index = 0
    for block_id in section.get("block_ids") or []:
        note = note_by_id.get(block_id)
        if note is None:
            continue
        index += 1
        if block_id == note_block_id:
            return index
    return None


def _is_list_numbering_marker(marker):
    """裸圈码/方括号在块首或紧邻另一个圈码 → 更像列表编号而非脚注 marker（少报）。"""
    if not isinstance(marker, dict):
        return False
    if marker.get("form") not in ("bracket", "circled"):
        return False
    flags = marker.get("flags") or []
    return "block_start" in flags or "circled_adjacent" in flags


def _section_previous_end(analysis, section_id, sections=None):
    """给定注节序列里的上一节结束页（sections 可传过滤后的注节列表）。"""
    pool = sections if sections is not None else analysis["sections"]
    previous_end = 0
    for section in pool:
        if section.get("section_id") == section_id:
            return previous_end
        end = section.get("end_page")
        if _is_int(end):
            previous_end = end
    return previous_end


def _section_same_key_competition(analysis, section, key, sections=None):
    """注节前（上一注节之后）同编号 marker 出现次数：>1 说明该注文归属有歧义。"""
    if key is None or not isinstance(section, dict):
        return 0
    previous_end = _section_previous_end(
        analysis, section.get("section_id"), sections)
    start = section.get("start_page")
    if not _is_int(start):
        return 0
    count = 0
    for other in analysis.get("slots") or []:
        if other.get("key") != key:
            continue
        page = other.get("page")
        if not _is_int(page) or not (previous_end < page <= start):
            continue
        # 已被同页编号对应解决（footnote_candidates 管）的 marker 不参与章末注归属竞争
        if any(note.get("key") == key
               for note in analysis["notes_by_page"].get(page, [])):
            continue
        count += 1
    return count


def _candidates_for_slot(analysis, slot, max_candidates, max_distance):
    """给一个 marker slot 生成候选注文（按置信度/距离排序，按 note id 去重合并证据）。"""
    key = slot.get("key")
    page = slot.get("page")
    merged = {}

    def add(note, confidence, evidence, distance, section_id=None):
        note_id = note.get("note_block_id")
        if not _is_int(note_id):
            return
        current = merged.get(note_id)
        if current is None:
            merged[note_id] = {
                "note_block_id": note_id,
                "note_page": note.get("page"),
                "note_kind": note.get("note_kind"),
                "note_marker": note.get("marker"),
                "note_snippet": note.get("snippet"),
                "confidence": confidence,
                "evidence": list(evidence),
                "distance_pages": distance,
                "section_id": section_id,
            }
            return
        if CONFIDENCE_RANK[confidence] < CONFIDENCE_RANK[current["confidence"]]:
            current["confidence"] = confidence
        for item in evidence:
            if item not in current["evidence"]:
                current["evidence"].append(item)
        if distance is not None and (
            current["distance_pages"] is None or distance < current["distance_pages"]
        ):
            current["distance_pages"] = distance
        if current.get("section_id") is None:
            current["section_id"] = section_id

    if not _is_int(page):
        return []
    if _is_list_numbering_marker(slot):
        # 块首圈码/方括号或紧邻圈码：更像列表编号，宁可不给候选（失败方向=不动作）
        return []

    page_notes = analysis["notes_by_page"].get(page, [])
    page_markers = analysis["markers_by_page"].get(page, [])
    same_key = [
        note for note in page_notes
        if key is not None and note.get("key") == key
    ]
    fuzzy = [
        note for note in page_notes
        if key is not None and note.get("key") is not None
        and note.get("key") != key
        and _keys_numeric_equiv(note.get("key"), key)
    ]
    same_key_marker_count = sum(
        1 for marker in page_markers if marker.get("key") == key)

    for note in same_key:
        if len(same_key) == 1 and same_key_marker_count <= 1:
            confidence = "high"
        else:
            confidence = "medium"
        evidence = [{
            "kind": "same_page",
            "detail": "同页 p{} 注文块 id={} 开头编号 {} 与 marker {} 一致".format(
                page, note.get("note_block_id"), note.get("marker"),
                slot.get("marker")),
        }]
        if same_key_marker_count > 1:
            evidence.append({
                "kind": "numbering",
                "detail": "同页同编号 marker 出现 {} 次，需人工核对先后次序".format(
                    same_key_marker_count),
            })
        add(note, confidence, evidence, 0)

    for note in fuzzy:
        add(note, "medium", [{
            "kind": "same_page",
            "detail": "同页 p{} 注文块 id={} 编号 {} 与 marker {} 数值相同、形态不同"
                      "（圈码↔数字）".format(
                          page, note.get("note_block_id"), note.get("marker"),
                          slot.get("marker")),
        }, {
            "kind": "numbering",
            "detail": "编号数值等价但形态不一致，需人工确认不是误配",
        }], 0)

    no_key_notes = [note for note in page_notes if note.get("key") is None]
    if no_key_notes and not same_key and not fuzzy:
        total_page_markers = len(page_markers)
        if len(page_notes) == 1 and total_page_markers == 1:
            add(no_key_notes[0], "low", [{
                "kind": "same_page",
                "detail": "同页仅一条无编号注文块 id={}，且同页仅一个 marker，"
                          "形态证据不足（低置信，需人工/页图核对）".format(
                              no_key_notes[0].get("note_block_id")),
            }], 0)

    # 章末/书末注节：按最近注节 + 编号配对。
    # 同页已有编号精确对应（或数值等价）候选时，不再给跨页注节候选：
    # 同页才是脚注的确定性目标，跨页重复编号多是别的章的注节（少报）。
    if same_key or fuzzy:
        return _finalize_candidates(merged, max_candidates)

    section_candidates = []
    for section in analysis["sections"]:
        distance = _section_distance(section, page)
        if distance is None or distance < 0 or distance > max_distance:
            continue
        if key is None:
            continue
        note = _section_note_for_key(section, key, analysis["note_by_id"])
        if note is None:
            continue
        section_candidates.append((distance, section, note))

    if section_candidates:
        section_candidates.sort(key=lambda item: (
            item[0], item[1].get("start_page") or 10 ** 9))
        first_section = None
        for section in analysis["sections"]:
            distance = _section_distance(section, page)
            if distance is None or distance < 0 or distance > max_distance:
                continue
            if first_section is None or distance < first_section[0]:
                first_section = (distance, section)
        for distance, section, note in section_candidates:
            evidence = [{
                "kind": "endnote",
                "detail": "注节 {}（{}，p{}–p{}）注文块 id={} 开头编号 {} 与 marker {} "
                          "一致；marker 在 p{}，注节距 {} 页".format(
                              section.get("section_id"), section.get("scope"),
                              section.get("start_page"), section.get("end_page"),
                              note.get("note_block_id"), note.get("marker"),
                              slot.get("marker"), page, distance),
            }]
            note_index = _section_first_note_index(
                section, note.get("note_block_id"), analysis["note_by_id"])
            key_value = key[1] if key and key[0] in ("number", "circled") else None
            if key_value is not None and key_value >= 1 and section.get("marker_range"):
                start_value = section["marker_range"][0]
                if start_value == 1 and note_index == key_value:
                    evidence.append({
                        "kind": "numbering",
                        "detail": "注节内编号连续（第 {} 条=编号 {}），编号连续性核对通过"
                                  .format(note_index, key_value),
                    })
            if distance == 0:
                evidence.append({
                    "kind": "same_page",
                    "detail": "marker 与注节同页（p{}）".format(page),
                })
            confidence = "high"
            first_section_id = first_section[1].get("section_id") if first_section else None
            if first_section_id is not None and section.get("section_id") != first_section_id:
                confidence = "medium"
                evidence.append({
                    "kind": "endnote",
                    "detail": "该注节不是 marker 之后最近的注节，存在跨章误配风险，"
                              "需人工确认",
                })
            section_note_count = section.get("note_count") or 0
            if section_note_count < ENDNOTE_SECTION_MIN_NOTES and distance > 0:
                confidence = "medium"
                evidence.append({
                    "kind": "endnote",
                    "detail": "该注节只有 {} 条注文，不像完整的章末/书末注节"
                              "（单条更像是丢了 marker 的页脚注，需人工核对）".format(
                                  section_note_count),
                })
            competition = _section_same_key_competition(analysis, section, key)
            if competition > 1:
                confidence = "medium"
                evidence.append({
                    "kind": "numbering",
                    "detail": "注节前同编号 marker 出现 {} 次（按页/章重置的编号），"
                              "该注文归属存在歧义，需人工核对".format(competition),
                })
            add(note, confidence, evidence, distance, section.get("section_id"))

    return _finalize_candidates(merged, max_candidates)


def _finalize_candidates(merged, max_candidates):
    candidates = list(merged.values())
    candidates.sort(key=lambda item: (
        CONFIDENCE_RANK.get(item["confidence"], 9),
        item["distance_pages"] if item["distance_pages"] is not None else 10 ** 9,
        item["note_block_id"],
    ))
    if max_candidates is not None:
        candidates = candidates[:max_candidates]
    return candidates


# ── 工具 1：footnote_inventory ──────────────────────────────────

_INVENTORY_NOTE = (
    "只读清单：markers 按正文/标题块扫描（LaTeX 上标 $^{①}$、<sup>、数学区外裸上标 "
    "^{26}、方括号 [1]、裸圈码 ①；CIP/版权编目串块整块跳过=少报）；notes 含 "
    "type=page_footnote 与连续编号注释节里的 text 型注文候选；markers 的 flags="
    "block_start/circled_adjacent 表示更像列表编号（candidates 会跳过）。"
    "note_sections 是连续编号注节（章末/书末注）。current_rule_linked 是旧渲染规则（stage3 同页"
    "同名匹配）的估算，不是 binding 实际状态；binding 状态看 footnote_bindings.json"
    "（bindings_file 字段）。"
)

_INVENTORY_RETURNS = {
    "book": "str 书名（workdir 目录名）",
    "workdir": "str 产物目录",
    "markers": "list[{marker_block_id, page, block_type, marker, form, start, key:{kind,value},"
               " snippet, at_block_start, flags, has_page_footnote_on_page,"
               " current_rule_linked}]"
               "（按块序/字符位置；cap 见 max_markers，counts 仍是全量）",
    "notes": "list[{note_block_id, page, block_type, note_kind:page_footnote|text_run,"
             " marker, marker_raw, key, section_id, snippet, current_rule_linked}]"
             "（cap 见 max_notes）",
    "note_sections": "list[{section_id, source, scope, matter_label, start_page, end_page,"
                     " pages, block_ids, note_count, markers, marker_range}]"
                     "（scope=page|front_matter|chapter_end|book_end；cap 见 max_sections）",
    "counts": "dict 全量计数：markers_total/markers_by_form/markers_by_block_type/"
              "marker_pages/markers_current_rule_linked/markers_with_page_footnote_on_page/"
              "markers_flagged_list_numbering/"
              "notes_total/notes_by_kind/note_pages/page_footnote_*/text_run_note_total/"
              "note_sections_total/note_sections_by_scope/cip_like_blocks_skipped/"
              "bindings_file/bindings_total/...",
    "truncated": "bool 任一列表被 cap 截断",
    "bindings_file": "{path, exists, error, version, bindings_total}（无文件=旧行为）",
    "note": "str 口径说明",
}


@tool(
    name="footnote_inventory",
    summary="只读清点全书脚注 marker（形态/块/页/上下文）与注文块/注释节，"
            "并报告旧渲染规则的同页链接估算（不写盘）",
    params={
        "max_markers": {"type": "int", "required": False,
                        "default": MAX_MARKERS_DEFAULT,
                        "desc": "可选：markers 列表最多返回条数（默认 300；counts 仍是全量）"},
        "max_notes": {"type": "int", "required": False,
                      "default": MAX_NOTES_DEFAULT,
                      "desc": "可选：notes 列表最多返回条数（默认 300；counts 仍是全量）"},
        "max_sections": {"type": "int", "required": False,
                         "default": MAX_SECTIONS_DEFAULT,
                         "desc": "可选：note_sections 列表最多返回条数（默认 100）"},
        "include_text_notes": {"type": "bool", "required": False, "default": True,
                               "desc": "可选：是否把连续编号的 text 型注释节算作注文候选"
                                       "（默认 true；false=只看 type=page_footnote）"},
    },
    returns=_INVENTORY_RETURNS,
    tags=("footnote", "popo", "read"),
)
def footnote_inventory(ctx, params):
    max_markers = optional_int(params, "max_markers", MAX_MARKERS_DEFAULT, minimum=1)
    max_notes = optional_int(params, "max_notes", MAX_NOTES_DEFAULT, minimum=1)
    max_sections = optional_int(params, "max_sections", MAX_SECTIONS_DEFAULT, minimum=1)
    include_text_notes = optional_bool(params, "include_text_notes", True)

    analysis = _analyze(ctx)
    if not include_text_notes:
        keep_ids = {item["note_block_id"] for item in analysis["page_footnote_notes"]}
        analysis["notes"] = [
            note for note in analysis["notes"] if note["note_block_id"] in keep_ids
        ]
        analysis["text_run_notes"] = []
        sections = []
        for section in analysis["sections"]:
            if section["source"] == "text_run_section":
                continue
            filtered = dict(section)
            filtered["block_ids"] = [
                block_id for block_id in section["block_ids"] if block_id in keep_ids
            ]
            sections.append(filtered)
        analysis["sections"] = sections
        analysis["notes_by_page"] = {}
        for note in analysis["notes"]:
            if _is_int(note["page"]):
                analysis["notes_by_page"].setdefault(note["page"], []).append(note)

    bindings_info = _read_bindings(ctx)
    bindings_total = len(bindings_info["bindings"])
    notes_referenced = _notes_referenced(bindings_info["bindings"])

    page_footnote_pages = {
        note["page"] for note in analysis["page_footnote_notes"]
        if _is_int(note["page"])
    }
    notes_by_kind = {"page_footnote": 0, "text_run": 0}
    notes_by_scope = {}
    note_entries = []
    for note in analysis["notes"]:
        notes_by_kind[note["note_kind"]] = notes_by_kind.get(note["note_kind"], 0) + 1
        section = next(
            (item for item in analysis["sections"]
             if item["section_id"] == note.get("section_id")), None)
        scope = section.get("scope") if section else None
        notes_by_scope[scope] = notes_by_scope.get(scope, 0) + 1
        note_entries.append({
            "note_block_id": note["note_block_id"],
            "page": note["page"],
            "block_type": note["block_type"],
            "note_kind": note["note_kind"],
            "marker": note["marker"],
            "marker_raw": note["marker_raw"],
            "key": _key_json(note["key"]),
            "section_id": note.get("section_id"),
            "snippet": note["snippet"],
            "current_rule_linked": bool(note.get("current_rule_linked")),
        })

    marker_entries = []
    markers_by_form = {}
    markers_by_block_type = {}
    marker_pages = set()
    markers_current_rule_linked = 0
    markers_with_page_footnote = 0
    markers_flagged_list_numbering = 0
    for marker in analysis["markers"]:
        markers_by_form[marker["form"]] = markers_by_form.get(marker["form"], 0) + 1
        markers_by_block_type[marker["block_type"]] = (
            markers_by_block_type.get(marker["block_type"], 0) + 1)
        if _is_int(marker["page"]):
            marker_pages.add(marker["page"])
        has_page_footnote = _is_int(marker["page"]) and marker["page"] in page_footnote_pages
        if has_page_footnote:
            markers_with_page_footnote += 1
        current_rule_linked = False
        page = marker["page"]
        if _is_int(page):
            current_rule_linked = any(
                note.get("marker_s3") == marker["marker"]
                for note in analysis["notes_by_page"].get(page, [])
                if note["note_kind"] == "page_footnote"
            )
        if current_rule_linked:
            markers_current_rule_linked += 1
        flagged_list_numbering = _is_list_numbering_marker(marker)
        if flagged_list_numbering:
            markers_flagged_list_numbering += 1
        marker_entries.append({
            "marker_block_id": marker["marker_block_id"],
            "page": marker["page"],
            "block_type": marker["block_type"],
            "marker": marker["marker"],
            "form": marker["form"],
            "start": marker["start"],
            "key": _key_json(marker["key"]),
            "snippet": marker["snippet"],
            "at_block_start": bool(marker["at_block_start"]),
            "flags": list(marker.get("flags") or []),
            "has_page_footnote_on_page": bool(has_page_footnote),
            "current_rule_linked": bool(current_rule_linked),
        })

    section_entries = []
    for section in analysis["sections"]:
        section_entries.append({
            "section_id": section["section_id"],
            "source": section["source"],
            "scope": section["scope"],
            "matter_label": section["matter_label"],
            "start_page": section["start_page"],
            "end_page": section["end_page"],
            "pages": section["pages"],
            "block_ids": section["block_ids"],
            "note_count": section["note_count"],
            "markers": section["markers"],
            "marker_range": section["marker_range"],
        })

    page_footnote_notes = analysis["page_footnote_notes"]
    page_footnote_linked = sum(
        1 for note in page_footnote_notes if note.get("current_rule_linked"))
    page_footnote_unreferenced = sum(
        1 for note in page_footnote_notes
        if note["note_block_id"] not in notes_referenced)

    truncated = (
        len(marker_entries) > max_markers
        or len(note_entries) > max_notes
        or len(section_entries) > max_sections
    )
    counts = {
        "markers_total": len(marker_entries),
        "markers_by_form": markers_by_form,
        "markers_by_block_type": markers_by_block_type,
        "marker_pages": len(marker_pages),
        "markers_current_rule_linked": markers_current_rule_linked,
        "markers_with_page_footnote_on_page": markers_with_page_footnote,
        "markers_flagged_list_numbering": markers_flagged_list_numbering,
        "notes_total": len(note_entries),
        "notes_by_kind": notes_by_kind,
        "notes_by_scope": notes_by_scope,
        "note_pages": len({note["page"] for note in analysis["notes"]
                           if _is_int(note["page"])}),
        "page_footnote_total": len(page_footnote_notes),
        "page_footnote_current_rule_linked": page_footnote_linked,
        "page_footnote_current_rule_unlinked": (
            len(page_footnote_notes) - page_footnote_linked),
        "page_footnote_unreferenced_by_binding": page_footnote_unreferenced,
        "text_run_note_total": len(analysis["text_run_notes"]),
        "note_sections_total": len(analysis["sections"]),
        "note_sections_by_scope": {
            scope: sum(1 for section in analysis["sections"]
                       if section["scope"] == scope)
            for scope in sorted({section["scope"] for section in analysis["sections"]})
        },
        "cip_like_blocks_skipped": analysis["cip_like_blocks_skipped"],
        "bindings_total": bindings_total,
        "bound_markers": len(_bound_marker_map(bindings_info["bindings"])[0]),
        "notes_referenced_by_binding": len(notes_referenced),
    }
    return {
        "book": ctx.book,
        "workdir": str(ctx.workdir),
        "markers": marker_entries[:max_markers],
        "notes": note_entries[:max_notes],
        "note_sections": section_entries[:max_sections],
        "counts": counts,
        "truncated": truncated,
        "bindings_file": {
            "path": BINDINGS_NAME,
            "exists": bindings_info["exists"],
            "error": bindings_info["error"],
            "version": bindings_info["version"],
            "bindings_total": bindings_total,
        },
        "note": _INVENTORY_NOTE,
    }


# ── 工具 2：footnote_candidates（M4：原 endnote_pair 并入 mode=endnote）──

#: mode 分派：candidates=为 marker 生成候选注文；endnote=章末/书末注释节按编号配对
_CANDIDATES_MODES = ("candidates", "endnote")
#: mode=candidates 不接受（属于 mode=endnote）的参数
_CANDIDATES_ENDNOTE_ONLY = ("max_sections", "max_pairs", "max_distance",
                            "include_text_notes", "include_page_sections")
#: mode=endnote 不接受（属于 mode=candidates）的参数
_CANDIDATES_MODE_ONLY = ("marker_block_ids", "max_candidates",
                         "max_markers", "max_section_distance")


def _candidates_mode(params):
    """mode 缺省 = candidates（不传时行为与合并前完全一致）。"""
    mode = params.get("mode", "candidates")
    if mode not in _CANDIDATES_MODES:
        raise BcaError("mode 只允许 candidates/endnote，收到 {!r}".format(mode))
    return mode


def _reject_mode_params(params, names, mode):
    gave = [name for name in names if name in params]
    if gave:
        raise BcaError("mode={} 不接受参数 {}（属于另一种 mode；未知参数一律拒绝）".format(
            mode, ", ".join(gave)))


_CANDIDATES_NOTE = (
    "只读候选：对每个 marker slot（同一块内同一 marker 串只算一次）生成候选注文。"
    "证据种类：same_page（同页编号一致）、numbering（编号连续/形态差异/同页同号多次）、"
    "endnote（章末/书末注节编号配对）、page_image（本工具不产，留给页图核对环节）。"
    "high=同页唯一精确对应，或 marker 之后最近注节里编号精确对应（且该注节≥2 条、"
    "注节前同编号 marker 唯一）；medium=存在歧义/形态差异/非最近注节/单条注节/"
    "同编号重复；low=仅『同页唯一无编号注文』这类弱证据。"
    "同页已有编号对应时不再给跨页注节候选；块首圈码/方括号与紧邻圈码视为列表编号跳过。"
    "无候选返回空数组并说明；本工具不写盘，落盘用 footnote_bind。"
)

_CANDIDATES_RETURNS = {
    "mode": "str：candidates|endnote（回显本次 mode）",
    "markers": "mode=candidates：list[{marker_block_id, page, block_type, marker, form,"
               " key, snippet, bound, bound_note_block_id, candidates:[{note_block_id,"
               " note_page, note_kind, note_marker, note_snippet, confidence,"
               " evidence:[{kind, detail}], distance_pages, section_id}], note}]",
    "sections": "mode=endnote：list[{section_id, scope, matter_label, source,"
                " start_page, end_page, pages, block_ids, note_count, markers}]"
                "（cap 见 max_sections）",
    "candidates": "mode=endnote：list[{marker_block_id, page, marker, marker_key,"
                  " note_block_id, note_page, section_id, confidence, distance_pages,"
                  " evidence:[{kind, detail}]}]（cap 见 max_pairs；每 marker 最多一条建议）",
    "counts": "dict（两个 mode 都有，键随 mode 不同）：candidates=markers_total/"
              "markers_considered/markers_with_candidates/markers_without_candidates/"
              "skipped_bound/skipped_list_numbering/candidates_total/by_confidence/"
              "markers_truncated；endnote=sections_total/sections_returned/markers_total/"
              "markers_considered/markers_with_candidate/markers_without_candidate/"
              "skipped_bound/skipped_same_page/skipped_list_numbering/by_confidence/"
              "pairs_total/truncated",
    "truncated": "bool（两个 mode 都有）：candidates=markers 列表是否被 max_markers 截断；"
                 "endnote=candidates 列表是否被 max_pairs 截断",
    "note": "str 口径说明（随 mode 不同）",
}


@tool(
    name="footnote_candidates",
    summary="只读为正文 marker 生成候选注文（不写盘）：mode=candidates（默认）"
            "同页/编号连续/章末书末注节配对，给 high|medium|low 与证据；"
            "mode=endnote 只看章末/书末注释节与正文 marker 按编号配对，"
            "输出候选 binding 与证据（原 endnote_pair）",
    params={
        "mode": {"type": "str", "required": False, "default": "candidates",
                 "enum": ["candidates", "endnote"],
                 "desc": "candidates=为每个 marker 生成候选注文（默认）；"
                         "endnote=章末/书末注释节与正文 marker 按编号配对"
                         "（吸收原 endnote_pair）"},
        "marker_block_ids": {"type": "list[int]", "required": False,
                             "desc": "仅 mode=candidates：可选，只处理这些 marker 所在块 id"
                                     "（缺省=全书）"},
        "max_candidates": {"type": "int", "required": False,
                           "default": CANDIDATE_MAX_DEFAULT,
                           "desc": "仅 mode=candidates：可选，每个 marker 最多返回候选数"
                                   "（默认 5，上限 20）"},
        "max_markers": {"type": "int", "required": False,
                        "default": MAX_MARKERS_DEFAULT,
                        "desc": "仅 mode=candidates：可选，最多处理/返回多少个 marker slot"
                                "（默认 300；按块序）"},
        "max_section_distance": {"type": "int", "required": False,
                                 "default": ENDNOTE_DISTANCE_DEFAULT,
                                 "desc": "仅 mode=candidates：可选，章末/书末注节与 marker 的"
                                         "最大跨页距离（默认 60 页；超出不配对）"},
        "only_unbound": {"type": "bool", "required": False, "default": True,
                         "desc": "两个 mode 共用：可选，跳过 footnote_bindings.json 里已有"
                                 "目标的 marker（默认 true；false=全部生成）"},
        "max_sections": {"type": "int", "required": False,
                         "default": MAX_SECTIONS_DEFAULT,
                         "desc": "仅 mode=endnote：可选，sections 列表最多返回条数"
                                 "（默认 100；counts 全量）"},
        "max_pairs": {"type": "int", "required": False,
                      "default": MAX_PAIRS_DEFAULT,
                      "desc": "仅 mode=endnote：可选，candidates 最多返回条数"
                              "（默认 200；counts 全量）"},
        "max_distance": {"type": "int", "required": False,
                         "default": ENDNOTE_DISTANCE_DEFAULT,
                         "desc": "仅 mode=endnote：可选，marker 与注节的最大跨页距离"
                                 "（默认 60 页）"},
        "include_text_notes": {"type": "bool", "required": False, "default": True,
                               "desc": "仅 mode=endnote：可选，把连续编号的 text 型注释节"
                                       "也算作注节（默认 true）"},
        "include_page_sections": {"type": "bool", "required": False, "default": False,
                                  "desc": "仅 mode=endnote：可选，是否也处理同页页脚注节"
                                          "（scope=page；默认 false，交给 candidates 模式）"},
    },
    returns=_CANDIDATES_RETURNS,
    tags=("footnote", "popo", "read"),
)
def footnote_candidates(ctx, params):
    mode = _candidates_mode(params)
    if mode == "candidates":
        _reject_mode_params(params, _CANDIDATES_ENDNOTE_ONLY, mode)
        payload = _candidates_impl(ctx, params)
    else:
        _reject_mode_params(params, _CANDIDATES_MODE_ONLY, mode)
        payload = _endnote_impl(ctx, params)
    payload["mode"] = mode
    return payload


def _candidates_impl(ctx, params):
    requested = params.get("marker_block_ids")
    max_candidates = optional_int(
        params, "max_candidates", CANDIDATE_MAX_DEFAULT, minimum=1)
    if max_candidates > CANDIDATE_MAX_CAP:
        max_candidates = CANDIDATE_MAX_CAP
    max_markers = optional_int(params, "max_markers", MAX_MARKERS_DEFAULT, minimum=1)
    only_unbound = optional_bool(params, "only_unbound", True)
    max_distance = optional_int(
        params, "max_section_distance", ENDNOTE_DISTANCE_DEFAULT, minimum=1)
    if max_distance > 400:
        max_distance = 400

    analysis = _analyze(ctx)
    requested_ids = None
    if requested is not None:
        if not isinstance(requested, list) or not requested:
            raise BcaError("marker_block_ids 必须是非空整数数组")
        requested_ids = []
        for item in requested:
            if not _is_int(item):
                raise BcaError("marker_block_ids 必须是整数数组")
            if item not in analysis["by_id"]:
                raise BcaError("marker_block_ids 里有块不存在: {}".format(item))
            requested_ids.append(item)

    slots = _marker_slots(analysis)
    if requested_ids is not None:
        requested_set = set(requested_ids)
        slots = [slot for slot in slots if slot["marker_block_id"] in requested_set]

    bindings_info = _read_bindings(ctx)
    bound, _conflicts = _bound_marker_map(bindings_info["bindings"])

    eligible = sum(
        1 for slot in slots
        if not (only_unbound and
                (slot["marker_block_id"], slot["marker"]) in bound)
        and not _is_list_numbering_marker(slot))
    entries = []
    skipped_bound = 0
    skipped_list_numbering = 0
    considered = 0
    by_confidence = {"high": 0, "medium": 0, "low": 0}
    candidates_total = 0
    for slot in slots:
        if considered >= max_markers:
            break
        marker_key = (slot["marker_block_id"], slot["marker"])
        is_bound = marker_key in bound
        if only_unbound and is_bound:
            skipped_bound += 1
            continue
        if _is_list_numbering_marker(slot):
            skipped_list_numbering += 1
            continue
        considered += 1
        candidates = _candidates_for_slot(
            analysis, slot, max_candidates=max_candidates, max_distance=max_distance)
        candidates_total += len(candidates)
        for candidate in candidates:
            by_confidence[candidate["confidence"]] = (
                by_confidence.get(candidate["confidence"], 0) + 1)
        entry = {
            "marker_block_id": slot["marker_block_id"],
            "page": slot["page"],
            "block_type": slot["block_type"],
            "marker": slot["marker"],
            "form": slot["form"],
            "key": _key_json(slot["key"]),
            "snippet": slot["snippet"],
            "bound": is_bound,
            "bound_note_block_id": bound.get(marker_key),
            "candidates": candidates,
        }
        if not candidates:
            entry["note"] = (
                "无候选：同页没有编号对应的注文，{0} 页范围内也没有编号对应的"
                "章末/书末注节；按失败方向=不动作，不生成猜测性绑定。".format(
                    max_distance))
        entries.append(entry)

    with_candidates = sum(1 for entry in entries if entry["candidates"])
    return {
        "markers": entries,
        "counts": {
            "markers_total": len(slots),
            "markers_considered": considered,
            "markers_with_candidates": with_candidates,
            "markers_without_candidates": len(entries) - with_candidates,
            "skipped_bound": skipped_bound,
            "skipped_list_numbering": skipped_list_numbering,
            "candidates_total": candidates_total,
            "by_confidence": by_confidence,
            "markers_truncated": considered < eligible,
        },
        "truncated": considered < eligible,
        "note": _CANDIDATES_NOTE,
    }


# ── 工具 3：footnote_bind ──────────────────────────────────────

_EVIDENCE_KINDS = EVIDENCE_KINDS
_INVALID = object()


def _normalize_evidence(raw, allow_none=True):
    """evidence 归一：接受 {kind, detail} 或该对象数组 → 单个 {kind, detail}。"""
    if raw is None:
        return None if allow_none else _INVALID
    if isinstance(raw, dict):
        unknown = [key for key in raw if key not in ("kind", "detail")]
        if unknown:
            return _INVALID
        kind = raw.get("kind")
        detail = raw.get("detail")
        if kind not in _EVIDENCE_KINDS or not isinstance(detail, str):
            return _INVALID
        return {"kind": kind, "detail": detail}
    if isinstance(raw, list):
        if not raw:
            return None if allow_none else _INVALID
        normalized = []
        for item in raw:
            one = _normalize_evidence(item, allow_none=False)
            if one is _INVALID:
                return _INVALID
            normalized.append(one)
        kinds = []
        details = []
        for item in normalized:
            if item["kind"] not in kinds:
                kinds.append(item["kind"])
            details.append(item["detail"])
        return {"kind": kinds[0], "detail": "；".join(details)}
    return _INVALID


def _default_evidence(marker_page, note_page, kind_hint=None):
    if kind_hint in _EVIDENCE_KINDS:
        kind = kind_hint
    elif _is_int(marker_page) and _is_int(note_page) and marker_page == note_page:
        kind = "same_page"
    else:
        kind = "endnote"
    return {"kind": kind, "detail": "调用方指定（未附 evidence 字段）"}


def _validate_binding_entry(analysis, item, index):
    """校验单条 binding；返回 (normalized, error_message)。"""
    prefix = "bindings[{}]".format(index)
    if not isinstance(item, dict):
        return None, "{} 必须是对象".format(prefix)
    allowed = ("marker_block_id", "marker", "note_block_id", "confidence",
               "evidence", "page")
    unknown = [key for key in item if key not in allowed]
    if unknown:
        return None, "{} 含未知字段 {}；只允许 {}".format(
            prefix, ", ".join(unknown), "/".join(allowed))
    for required in ("marker_block_id", "marker", "note_block_id"):
        if required not in item:
            return None, "{} 缺少必填字段 {}".format(prefix, required)
    marker_block_id = item["marker_block_id"]
    note_block_id = item["note_block_id"]
    marker = item["marker"]
    if not _is_int(marker_block_id):
        return None, "{}.marker_block_id 必须是整数".format(prefix)
    if not _is_int(note_block_id):
        return None, "{}.note_block_id 必须是整数".format(prefix)
    if not isinstance(marker, str) or not marker.strip():
        return None, "{}.marker 必须是非空字符串".format(prefix)
    marker = marker.strip()
    marker_key = _marker_key(marker)
    if marker_key is None:
        return None, (
            "{}.marker {!r} 不是可识别的脚注编号形态（数字/圈码/字母/*†‡ 等）"
            .format(prefix, marker))
    if marker_block_id == note_block_id:
        return None, "{} 的 marker_block_id 与 note_block_id 相同".format(prefix)

    marker_block = analysis["by_id"].get(marker_block_id)
    if marker_block is None:
        return None, "{}.marker_block_id 指向的块不存在: {}".format(
            prefix, marker_block_id)
    if _block_type(marker_block) not in MARKER_CONTAINER_TYPES:
        return None, (
            "{}.marker_block_id={} 块类型 {!r} 不能承载正文 marker（只允许 {}）"
            .format(prefix, marker_block_id, _block_type(marker_block),
                    "/".join(MARKER_CONTAINER_TYPES)))
    content = _block_content(marker_block)
    occurrences = _marker_occurrences(content)
    if not any(occurrence["marker"] == marker for occurrence in occurrences):
        return None, (
            "{}.marker {!r} 不在块 id={} 的正文里（该块实际 marker: {}；"
            "请按 footnote_inventory/candidates 返回的 marker 原串传）"
            .format(prefix, marker, marker_block_id,
                    [occurrence["marker"] for occurrence in occurrences][:8] or "无"))

    note_block = analysis["by_id"].get(note_block_id)
    if note_block is None:
        return None, "{}.note_block_id 指向的块不存在: {}".format(
            prefix, note_block_id)
    note_type = _block_type(note_block)
    if note_type not in NOTE_TYPES:
        return None, (
            "{}.note_block_id={} 块类型 {!r} 不能作注文（只允许 {}）"
            .format(prefix, note_block_id, note_type, "/".join(NOTE_TYPES)))
    note_content = _block_content(note_block)
    leading = _note_leading(note_content, allow_space_number=True)
    if note_type == "page_footnote":
        if leading is not None and leading["key"] is not None \
                and not _keys_equal(leading["key"], marker_key) \
                and not _keys_numeric_equiv(leading["key"], marker_key):
            return None, (
                "{}.note_block_id={} 开头编号 {!r} 与 marker {!r} 不一致"
                "（拒绝错误配对）".format(
                    prefix, note_block_id, leading["marker"], marker))
    else:
        strict = _note_leading(note_content, allow_space_number=False)
        if strict is None:
            return None, (
                "{}.note_block_id={} 是 {} 型块，但开头没有可识别的注文编号，"
                "不能作注文目标（可考虑先把该块标成 page_footnote）".format(
                    prefix, note_block_id, note_type))
        if strict["key"] != marker_key:
            return None, (
                "{}.note_block_id={} 开头编号 {!r} 与 marker {!r} 不一致"
                "（text 型注文要求编号严格对应）".format(
                    prefix, note_block_id, strict["marker"], marker))

    confidence = item.get("confidence", "medium")
    if confidence not in CONFIDENCES:
        return None, "{}.confidence 只允许 high/medium/low，收到 {!r}".format(
            prefix, confidence)

    marker_page = _block_page(marker_block)
    if "page" in item:
        page = item["page"]
        if not _is_int(page):
            return None, "{}.page 必须是整数".format(prefix)
        if marker_page is not None and page != marker_page:
            return None, "{}.page={} 与 marker 块实际页码 {} 不一致".format(
                prefix, page, marker_page)

    evidence = _normalize_evidence(item.get("evidence"), allow_none=True)
    if evidence is _INVALID:
        return None, (
            "{}.evidence 非法（须为 {{kind: same_page|numbering|endnote|page_image,"
            " detail: str}} 或该对象数组）".format(prefix))
    if evidence is None:
        evidence = _default_evidence(marker_page, _block_page(note_block))

    return {
        "marker_block_id": marker_block_id,
        "page": marker_page,
        "marker": marker,
        "note_block_id": note_block_id,
        "confidence": confidence,
        "evidence": evidence,
    }, None


def _binding_sort_key(binding):
    page = binding.get("page")
    if not _is_int(page):
        page = 10 ** 9
    return (page, binding.get("marker_block_id") or 0, binding.get("marker") or "")


@tool(
    name="footnote_bind",
    summary="校验一批脚注 binding（marker 存在/注文存在/一 marker 一目标）后写 "
            "workdir/footnote_bindings.json；dry_run 默认 true、旧文件快照、审计日志，"
            "任一条非法则整批不写",
    params={
        "bindings": {"type": "list[{marker_block_id, marker, note_block_id,"
                     " confidence?, evidence?, page?}]",
                     "required": True,
                     "desc": "要写入的 binding 批次（非空）：marker_block_id=正文/标题块 id；"
                             "marker=该块里的 marker 原串（如 ① / 1 / [1]，见 inventory）；"
                             "note_block_id=注文块 id；confidence=high|medium|low（默认 "
                             "medium）；evidence=证据（同页/编号/注节，可给对象或数组）；"
                             "page 可选（必须与 marker 块实际页码一致）"},
        "dry_run": {"type": "bool", "required": False,
                    "desc": "可选：true 只预览不写盘（默认 true）"},
        "replace": {"type": "bool", "required": False,
                    "desc": "可选：true=覆盖旧文件里的 bindings（默认 false=与旧文件合并，"
                            "同一 marker 已有不同目标则拒绝）"},
        "reason": {"type": "str", "required": False,
                   "desc": "可选：为什么绑定（写审计日志；默认 footnote_bind）"},
        "evidence": {"type": "str", "required": False,
                     "desc": "可选：整批绑定的证据来源说明（写审计日志，例如页图核对依据）"},
    },
    returns={
        "dry_run": "bool",
        "written": "bool 是否真写盘",
        "file": "str footnote_bindings.json（相对 workdir）",
        "bindings": "list[归一后的本批 binding]",
        "merged_total": "int 写盘文件的 bindings 总数（合并旧文件后）",
        "added": "int 本批新增数",
        "already_bound": "int 本批与旧文件完全相同（跳过）数",
        "duplicates": "int 本批内部重复条目（跳过）数",
        "unbound": "list[{marker_block_id, page, marker, reason}]（前 50 条预览；"
                   "写盘文件里是全量）",
        "unbound_total": "int 未绑定 marker 数",
        "notes_unreferenced": "list[int]（前 50 条预览；写盘文件里是全量）",
        "notes_unreferenced_total": "int 未被引用注文块数",
        "backup": "str|null 旧 footnote_bindings.json 的快照名（首次写/无旧文件时 null）",
        "backup_dir": "str 快照目录（真写且旧文件存在时）",
        "warnings": "list[str] 非致命提示（如旧文件已有悬空条目）",
    },
    tags=("footnote", "write"),
)
def footnote_bind(ctx, params):
    raw_bindings = params.get("bindings")
    if not isinstance(raw_bindings, list) or not raw_bindings:
        raise BcaError("bindings 必须是非空数组")
    dry_run = optional_bool(params, "dry_run", True)
    replace = optional_bool(params, "replace", False)
    reason = optional_str(params, "reason") or "footnote_bind"
    evidence_text = optional_str(params, "evidence")

    analysis = _analyze(ctx)
    errors = []
    prepared = {}
    duplicates = 0
    normalized = []
    for index, item in enumerate(raw_bindings):
        binding, error = _validate_binding_entry(analysis, item, index)
        if error:
            errors.append(error)
            continue
        key = (binding["marker_block_id"], binding["marker"])
        if key in prepared:
            if prepared[key]["note_block_id"] == binding["note_block_id"]:
                duplicates += 1
                continue
            errors.append(
                "bindings[{}] 与前面的条目冲突：同一 marker（块 id={} / {!r}）"
                "只能有一个目标".format(index, key[0], key[1]))
            continue
        prepared[key] = binding
        normalized.append(binding)
    if errors:
        raise BcaError("footnote_bind 校验失败（未做任何改动）: " + "；".join(
            errors[:20]) + ("…（共 {} 条错误）".format(len(errors))
                            if len(errors) > 20 else ""))

    existing = _read_bindings(ctx, strict=True)
    base = []
    if not replace:
        for item in existing["bindings"]:
            base.append(dict(item))
    base_map = {}
    warnings = []
    for binding in base:
        base_map[(binding["marker_block_id"], binding["marker"])] = binding
    added = []
    already_bound = 0
    for binding in normalized:
        key = (binding["marker_block_id"], binding["marker"])
        if key in base_map:
            if base_map[key]["note_block_id"] == binding["note_block_id"]:
                already_bound += 1
                continue
            errors.append(
                "与旧 footnote_bindings.json 冲突：块 id={} 的 marker {!r} 已绑定到 "
                "注文块 id={}，本批要求改绑 id={}（如需改绑请先人工清理旧条目的该行，"
                "或 replace=true 全量覆盖）".format(
                    key[0], key[1], base_map[key]["note_block_id"],
                    binding["note_block_id"]))
            continue
        base_map[key] = binding
        added.append(binding)
    if errors:
        raise BcaError("footnote_bind 校验失败（未做任何改动）: " + "；".join(
            errors[:20]) + ("…（共 {} 条错误）".format(len(errors))
                            if len(errors) > 20 else ""))

    merged = sorted(base_map.values(), key=_binding_sort_key)

    # 旧文件已有条目若已悬空，只提示不阻断（audit 会报；避免历史快照/块 id 变化锁死写通道）
    for binding in merged:
        if binding["marker_block_id"] not in analysis["by_id"]:
            warnings.append("旧 binding 的 marker 块已不存在: id={}".format(
                binding["marker_block_id"]))
        elif binding["note_block_id"] not in analysis["by_id"]:
            warnings.append("旧 binding 的注文块已不存在: id={}".format(
                binding["note_block_id"]))
    for binding in added:
        note_block = analysis["by_id"].get(binding["note_block_id"])
        if note_block is not None and _block_type(note_block) != "page_footnote":
            warnings.append(
                "本批目标注文块 id={} 的 type={!r} 不是 page_footnote：当前渲染层"
                "只消费 page_footnote 目标（该 binding 会被忽略，注文内容不丢）；"
                "如需渲染 text 型注文请先与渲染层确认".format(
                    binding["note_block_id"], _block_type(note_block)))

    bound_keys = set((binding["marker_block_id"], binding["marker"])
                     for binding in merged)
    bound_note_ids = set(binding["note_block_id"] for binding in merged)
    unbound = []
    for slot in _marker_slots(analysis):
        key = (slot["marker_block_id"], slot["marker"])
        if key in bound_keys:
            continue
        unbound.append({
            "marker_block_id": slot["marker_block_id"],
            "page": slot["page"],
            "marker": slot["marker"],
            "reason": "未绑定（无候选/置信不足/待人工核对）",
        })
    notes_unreferenced = [
        note["note_block_id"] for note in analysis["page_footnote_notes"]
        if note["note_block_id"] not in bound_note_ids
    ]

    document = {
        "version": BINDINGS_VERSION,
        "book": ctx.book,
        "updated": _now_iso(),
        "generated_by": "footnote_bind",
        "bindings": merged,
        "unbound": unbound,
        "notes_unreferenced": notes_unreferenced,
    }

    payload = {
        "dry_run": dry_run,
        "written": False,
        "file": BINDINGS_NAME,
        "path": str(ctx.workdir / BINDINGS_NAME),
        "bindings": normalized,
        "merged_total": len(merged),
        "added": len(added),
        "already_bound": already_bound,
        "duplicates": duplicates,
        "unbound_total": len(unbound),
        "unbound": unbound[:50],
        "notes_unreferenced_total": len(notes_unreferenced),
        "notes_unreferenced": notes_unreferenced[:50],
        "backup": None,
        "backup_dir": None,
        "warnings": warnings,
        "replace": replace,
    }
    if dry_run:
        return payload

    backup = None
    backup_dir = None
    if existing["exists"]:
        snapshot = create_snapshot(
            ctx, label="footnote_bind", files=[BINDINGS_NAME])
        backup = snapshot["snapshot"]
        backup_dir = snapshot["dir"]
    write_json_atomic(ctx.workdir / BINDINGS_NAME, document)
    ctx.record_action(
        "footnote_bind",
        {"dataset": BINDINGS_NAME, "replace": replace, "reason": reason,
         "evidence": evidence_text, "added": len(added),
         "already_bound": already_bound, "duplicates": duplicates,
         "merged_total": len(merged)},
        "写脚注 binding {} 条（新增 {}，已有 {}，未绑定 marker {}）".format(
            len(merged), len(added), already_bound, len(unbound)),
        extra={"backup": backup, "file": BINDINGS_NAME,
               "notes_unreferenced": len(notes_unreferenced)})
    payload.update({
        "written": True,
        "backup": backup,
        "backup_dir": backup_dir,
    })
    return payload


# ── 工具 4：footnote_audit ─────────────────────────────────────

_AUDIT_NOTE = (
    "只读审计：binding 的 marker 块/注文块是否存在、marker 是否真在该块里、"
    "同一 marker 是否多目标、未绑定 marker（report_unbound=with_candidates 只报"
    "有候选者）、未引用注文（info）。mode=products 额外统计产物 EPUB 的 noteref/"
    "脚注锚点与 md 的 [^id] 引用/定义（产物缺失或解析失败→软失败，不改变数据层结论）。"
    "findings 只报证据，不写盘、不改 binding。"
)

_AUDIT_RETURNS = {
    "bindings_file": "{path, exists, error, version, bindings_total}",
    "findings": "list[{kind, severity, page?, marker_block_id?, marker?, note_block_id?,"
                " detail}]（cap 见 max_findings；counts 是全量）",
    "counts": "dict：bindings_total/findings_total/by_kind/by_severity/"
              "binding_marker_missing/binding_note_missing/marker_not_in_block/"
              "marker_multi_target/unbound_markers/notes_total/notes_referenced/"
              "notes_unreferenced",
    "products": "dict|null：mode=products 时的 EPUB/md 统计（失败为 {error}）",
    "truncated": "bool findings 是否被 max_findings 截断",
    "note": "str 口径说明",
}


def _resolve_input_path(ctx, raw):
    path = Path(raw)
    candidates = [path] if path.is_absolute() else [
        Path.cwd() / path, ctx.workdir / path, ctx.run_dir / path]
    for candidate in candidates:
        if candidate.is_file():
            return candidate.resolve()
    raise BcaError("文件不存在: {}（已试 {}）".format(
        raw, ", ".join(str(candidate) for candidate in candidates)))


def _latest_file(directory, suffix):
    if not directory.is_dir():
        return None
    files = [path for path in directory.glob("*" + suffix) if path.is_file()]
    if not files:
        return None
    return max(files, key=lambda path: (path.stat().st_mtime, path.name)).resolve()


def _locate_epub(ctx):
    directory = ctx.workdir / "epub"
    found = _latest_file(directory, ".epub")
    if found is None:
        raise BcaError("找不到 EPUB：{} 下没有 .epub".format(directory))
    return found


def _locate_md(ctx):
    directory = ctx.workdir / "md"
    found = _latest_file(directory, ".md")
    if found is not None:
        return found
    bundles = sorted(path for path in directory.iterdir()
                     if path.is_dir() and path.name.endswith("_md")
                     and (path / "index.md").is_file()) if directory.is_dir() else []
    if bundles:
        return (bundles[0] / "index.md").resolve()
    raise BcaError("找不到 md：{} 下没有 *.md 或 <stem>_md/index.md".format(directory))


def _scan_epub_products(path):
    """统计 EPUB noteref 链接 / 脚注锚点 / 悬空链接（approx，只读）。"""
    try:
        with zipfile.ZipFile(str(path)) as archive:
            names = [name for name in archive.namelist()
                     if name.lower().endswith((".xhtml", ".html", ".htm"))]
            if not names:
                raise BcaError("EPUB 里找不到 xhtml: {}".format(path))
            raws = {name: archive.read(name).decode("utf-8", errors="replace")
                    for name in names}
    except zipfile.BadZipFile as exc:
        raise BcaError("EPUB 解包失败 {}: {}".format(path, exc))
    except OSError as exc:
        raise BcaError("读取 EPUB 失败 {}: {}".format(path, exc))

    all_ids = set()
    for raw in raws.values():
        all_ids.update(re.findall(r'id="([^"]+)"', raw))
    noteref_hrefs = []
    footnote_anchor_ids = []
    for name, raw in raws.items():
        for tag in re.findall(r"<a\b[^>]*>", raw, re.I):
            if "noteref" not in tag.lower():
                continue
            href = re.search(r'href="#([^"]+)"', tag, re.I)
            if href:
                noteref_hrefs.append((name, href.group(1)))
        for tag in re.findall(r"<[a-z]+\b[^>]*>", raw, re.I):
            if "footnote" not in tag.lower():
                continue
            anchor = re.search(r'id="([^"]+)"', tag, re.I)
            if anchor:
                footnote_anchor_ids.append((name, anchor.group(1)))
    dangling = [
        {"file": name, "href": href} for name, href in noteref_hrefs
        if href not in all_ids
    ]
    unreferenced = [
        {"file": name, "id": anchor_id}
        for name, anchor_id in footnote_anchor_ids
        if anchor_id not in {href for _name, href in noteref_hrefs}
    ]
    return {
        "path": str(path),
        "xhtml_files": len(raws),
        "noteref_count": len(noteref_hrefs),
        "footnote_anchor_count": len(footnote_anchor_ids),
        "dangling_noterefs": dangling[:20],
        "dangling_noteref_count": len(dangling),
        "footnote_anchors_without_noteref": unreferenced[:20],
        "footnote_anchors_without_noteref_count": len(unreferenced),
    }


_MD_DEF_LINE_RE = re.compile(r"(?m)^\[\^([^\]\s]+)\]:[^\n]*(?:\n|$)")


def _scan_md_products(path):
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise BcaError("读取 md 失败 {}: {}".format(path, exc))
    definitions = _MD_DEF_LINE_RE.findall(text)
    # 引用 = 去掉脚注定义行后剩余的 [^id] 出现（定义行里的标记不算引用）
    body = _MD_DEF_LINE_RE.sub("", text)
    refs = re.findall(r"\[\^([^\]\s]+)\]", body)
    definition_set = set(definitions)
    dangling = sorted({ref for ref in refs if ref not in definition_set})
    unreferenced = sorted({ref for ref in definitions if ref not in set(refs)})
    return {
        "path": str(path),
        "noteref_count": len(refs),
        "footnote_definition_count": len(definitions),
        "dangling_refs": dangling[:20],
        "dangling_ref_count": len(dangling),
        "unreferenced_definitions": unreferenced[:20],
        "unreferenced_definition_count": len(unreferenced),
    }


def _collect_products_audit(ctx, params, findings):
    products = {"epub": None, "md": None}
    epub_raw = params.get("epub_path")
    md_raw = params.get("md_path")
    try:
        epub_path = _resolve_input_path(ctx, epub_raw) if epub_raw else _locate_epub(ctx)
        epub_stats = _scan_epub_products(epub_path)
        products["epub"] = epub_stats
        for item in epub_stats["dangling_noterefs"]:
            findings.append({
                "kind": "product_dangling_noteref",
                "severity": "medium",
                "detail": "EPUB {} 的 noteref href=#{} 没有对应锚点（悬空链接）".format(
                    item["file"], item["href"]),
            })
        if epub_stats["footnote_anchors_without_noteref_count"]:
            findings.append({
                "kind": "product_footnote_anchor_without_noteref",
                "severity": "info",
                "detail": "EPUB 有 {} 个脚注锚点没有 noteref 回链（保留注文，不判失败）"
                          .format(epub_stats["footnote_anchors_without_noteref_count"]),
            })
    except BcaError as exc:
        products["epub"] = {"error": str(exc)}
    try:
        md_path = _resolve_input_path(ctx, md_raw) if md_raw else _locate_md(ctx)
        md_stats = _scan_md_products(md_path)
        products["md"] = md_stats
        for ref in md_stats["dangling_refs"]:
            findings.append({
                "kind": "product_dangling_md_ref",
                "severity": "medium",
                "detail": "md 的 [^{}] 引用没有对应定义（悬空脚注引用）".format(ref),
            })
        if md_stats["unreferenced_definition_count"]:
            findings.append({
                "kind": "product_md_footnote_without_ref",
                "severity": "info",
                "detail": "md 有 {} 条 [^id] 脚注定义没有被引用（保留注文，不判失败）"
                          .format(md_stats["unreferenced_definition_count"]),
            })
    except BcaError as exc:
        products["md"] = {"error": str(exc)}
    return products


@tool(
    name="footnote_audit",
    summary="只读审计脚注链接图：marker/注文存在性、一 marker 多目标、未绑定 marker、"
            "未引用注文；可选 mode=products 统计 EPUB/md 产物 noteref 覆盖",
    params={
        "report_unbound": {"type": "str", "required": False,
                           "default": "with_candidates",
                           "enum": ["with_candidates", "all", "none"],
                           "desc": "可选：未绑定 marker 的报送口径——with_candidates="
                                   "只报有候选注文者（默认，降噪）；all=全部报；none=不报"},
        "report_notes_unreferenced": {"type": "bool", "required": False, "default": True,
                                      "desc": "可选：是否报未引用注文（info，默认 true）"},
        "mode": {"type": "str", "required": False, "default": "data",
                 "enum": ["data", "products"],
                 "desc": "可选：data=只审数据层（默认）；products=数据层+EPUB/md 产物"
                         "链接统计（产物缺失软失败）"},
        "epub_path": {"type": "str", "required": False,
                      "desc": "可选：显式 EPUB 路径（仅 mode=products；缺省取 workdir/epub/"
                              "最新 .epub）"},
        "md_path": {"type": "str", "required": False,
                    "desc": "可选：显式 md 路径（仅 mode=products；缺省取 workdir/md/）"},
        "max_findings": {"type": "int", "required": False,
                         "default": MAX_FINDINGS_DEFAULT,
                         "desc": "可选：findings 列表最多返回条数（默认 200；counts 全量）"},
    },
    returns=_AUDIT_RETURNS,
    tags=("footnote", "popo", "read"),
)
def footnote_audit(ctx, params):
    report_unbound = params.get("report_unbound", "with_candidates")
    if report_unbound not in ("with_candidates", "all", "none"):
        raise BcaError("report_unbound 只允许 with_candidates/all/none，收到 {!r}".format(
            report_unbound))
    report_unreferenced = optional_bool(params, "report_notes_unreferenced", True)
    mode = params.get("mode", "data")
    if mode not in ("data", "products"):
        raise BcaError("mode 只允许 data/products，收到 {!r}".format(mode))
    if mode == "data" and ("epub_path" in params or "md_path" in params):
        raise BcaError("mode=data 不接受 epub_path/md_path（属于 products 模式）")
    max_findings = optional_int(params, "max_findings", MAX_FINDINGS_DEFAULT, minimum=1)

    analysis = _analyze(ctx)
    bindings_info = _read_bindings(ctx)
    bindings = bindings_info["bindings"]
    bound_map, conflicts = _bound_marker_map(bindings)
    referenced_notes = _notes_referenced(bindings)

    findings = []

    for index, binding in enumerate(bindings):
        marker_block_id = binding["marker_block_id"]
        note_block_id = binding["note_block_id"]
        marker = binding["marker"]
        page = binding.get("page")
        marker_block = analysis["by_id"].get(marker_block_id)
        if marker_block is None:
            findings.append({
                "kind": "binding_marker_block_missing",
                "severity": "high",
                "page": page,
                "marker_block_id": marker_block_id,
                "marker": marker,
                "detail": "binding[{}] 的 marker 块不存在: id={}（悬空 binding）".format(
                    index, marker_block_id),
            })
        else:
            occurrences = _marker_occurrences(_block_content(marker_block))
            if not any(occurrence["marker"] == marker for occurrence in occurrences):
                findings.append({
                    "kind": "binding_marker_not_in_block",
                    "severity": "high",
                    "page": _block_page(marker_block),
                    "marker_block_id": marker_block_id,
                    "marker": marker,
                    "detail": "binding[{}] 的 marker {!r} 不在块 id={} 正文里（块内容已变？）"
                              .format(index, marker, marker_block_id),
                })
        note_block = analysis["by_id"].get(note_block_id)
        if note_block is None:
            findings.append({
                "kind": "binding_note_block_missing",
                "severity": "high",
                "page": page,
                "marker_block_id": marker_block_id,
                "note_block_id": note_block_id,
                "marker": marker,
                "detail": "binding[{}] 的注文块不存在: id={}（悬空 binding）".format(
                    index, note_block_id),
            })
        else:
            note_type = _block_type(note_block)
            valid = note_type in NOTE_TYPES
            if note_type != "page_footnote" and valid:
                strict = _note_leading(
                    _block_content(note_block), allow_space_number=False)
                marker_key = _marker_key(marker)
                valid = (
                    strict is not None and strict["key"] == marker_key
                )
            if not valid:
                findings.append({
                    "kind": "binding_note_not_note_like",
                    "severity": "medium",
                    "page": _block_page(note_block),
                    "marker_block_id": marker_block_id,
                    "note_block_id": note_block_id,
                    "marker": marker,
                    "detail": "binding[{}] 的目标块 id={}（type={}）不像该 marker 的注文"
                              "（text 型要求开头编号对应）".format(
                                  index, note_block_id, note_type),
                })

    for conflict in conflicts:
        findings.append({
            "kind": "marker_multi_target",
            "severity": "high",
            "marker_block_id": conflict["marker_block_id"],
            "marker": conflict["marker"],
            "detail": "同一 marker（块 id={} / {!r}）有多个目标: {}（一个 marker 只能一个"
                      "目标）".format(conflict["marker_block_id"], conflict["marker"],
                                     conflict["note_block_ids"]),
        })

    # 未绑定 marker
    unbound_total = 0
    unbound_reported = 0
    unbound_with_candidates = 0
    if report_unbound != "none":
        for slot in _marker_slots(analysis):
            key = (slot["marker_block_id"], slot["marker"])
            if key in bound_map:
                continue
            unbound_total += 1
            candidates = []
            if report_unbound == "with_candidates":
                candidates = _candidates_for_slot(
                    analysis, slot, max_candidates=1,
                    max_distance=ENDNOTE_DISTANCE_DEFAULT)
                if not candidates:
                    continue
                unbound_with_candidates += 1
            unbound_reported += 1
            finding = {
                "kind": "unbound_marker",
                "severity": "medium" if candidates else "info",
                "page": slot["page"],
                "marker_block_id": slot["marker_block_id"],
                "marker": slot["marker"],
                "detail": "marker 未绑定（候选注文块 id={}，置信度 {}；可用 "
                          "footnote_candidates 复核后 footnote_bind 落盘）".format(
                              candidates[0]["note_block_id"],
                              candidates[0]["confidence"])
                          if candidates else
                          "marker 未绑定（当前没有候选注文；按失败方向=不动作保留现状）",
            }
            findings.append(finding)

    # 未引用注文（info；page_footnote 是确定的注文块；text 型候选不算）
    notes_unreferenced = [
        note for note in analysis["page_footnote_notes"]
        if note["note_block_id"] not in referenced_notes
    ]
    if report_unreferenced:
        for note in notes_unreferenced:
            findings.append({
                "kind": "unreferenced_note",
                "severity": "info",
                "page": note["page"],
                "note_block_id": note["note_block_id"],
                "marker": note["marker"],
                "detail": "注文块 id={}（p{}，编号 {}）没有被任何 binding 引用；"
                          "保留注文、不删不隐藏（info，不判失败）".format(
                              note["note_block_id"], note["page"], note["marker"]),
            })

    products = None
    if mode == "products":
        products = _collect_products_audit(ctx, params, findings)

    by_kind = {}
    by_severity = {}
    for finding in findings:
        by_kind[finding["kind"]] = by_kind.get(finding["kind"], 0) + 1
        by_severity[finding["severity"]] = by_severity.get(finding["severity"], 0) + 1
    return {
        "bindings_file": {
            "path": BINDINGS_NAME,
            "exists": bindings_info["exists"],
            "error": bindings_info["error"],
            "version": bindings_info["version"],
            "bindings_total": len(bindings),
        },
        "findings": findings[:max_findings],
        "counts": {
            "bindings_total": len(bindings),
            "findings_total": len(findings),
            "by_kind": by_kind,
            "by_severity": by_severity,
            "binding_marker_missing": by_kind.get("binding_marker_block_missing", 0),
            "binding_note_missing": by_kind.get("binding_note_block_missing", 0),
            "marker_not_in_block": by_kind.get("binding_marker_not_in_block", 0),
            "marker_multi_target": by_kind.get("marker_multi_target", 0),
            "unbound_markers_total": sum(
                1 for slot in _marker_slots(analysis)
                if (slot["marker_block_id"], slot["marker"]) not in bound_map),
            "unbound_markers_reported": unbound_reported,
            "unbound_markers_with_candidates": unbound_with_candidates,
            "notes_total": len(analysis["page_footnote_notes"]),
            "notes_referenced": len(
                referenced_notes & {note["note_block_id"]
                                    for note in analysis["page_footnote_notes"]}),
            "notes_unreferenced": len(notes_unreferenced),
        },
        "products": products,
        "truncated": len(findings) > max_findings,
        "note": _AUDIT_NOTE,
    }


# ── 工具 2（mode=endnote）：原 endnote_pair 的实现，已并入 footnote_candidates ──

_ENDNOTE_NOTE = (
    "只读配对建议：把章末/书末注释节（连续注文块 + 编号，scope=chapter_end/"
    "front_matter/book_end）与正文 marker 按编号配对。每节取 marker 之后最近"
    "（或同页）的注文；编号精确对应为主证据，编号连续为副证据；同页注节默认"
    "不列（scope=page，归 footnote_candidates 管，include_page_sections=true 可放开）。"
    "输出只是建议，不写盘；确认后用 footnote_bind 落盘。"
)


def _section_sort_key(section):
    return (section.get("start_page") if _is_int(section.get("start_page")) else 10 ** 9,
            section.get("section_id") or "")


def _endnote_impl(ctx, params):
    # 由 footnote_candidates(mode=endnote) 分派调用；参数/返回与旧 endnote_pair 等价
    # （mode 回显由分派层统一补；跨 mode 参数由分派层拒绝）。
    max_sections = optional_int(params, "max_sections", MAX_SECTIONS_DEFAULT, minimum=1)
    max_pairs = optional_int(params, "max_pairs", MAX_PAIRS_DEFAULT, minimum=1)
    max_distance = optional_int(
        params, "max_distance", ENDNOTE_DISTANCE_DEFAULT, minimum=1)
    if max_distance > 400:
        max_distance = 400
    only_unbound = optional_bool(params, "only_unbound", True)
    include_text_notes = optional_bool(params, "include_text_notes", True)
    include_page_sections = optional_bool(params, "include_page_sections", False)

    analysis = _analyze(ctx)
    sections = []
    for section in analysis["sections"]:
        if not include_text_notes and section["source"] == "text_run_section":
            continue
        if not include_page_sections and section["scope"] == "page":
            continue
        # 单条 page_footnote 更像"丢了 marker 的页脚注"，不算注释节（少报）；
        # 连续块注节至少 2 条（text 型 run 本身已要求 ≥3 连）。
        if section["note_count"] < ENDNOTE_SECTION_MIN_NOTES:
            continue
        sections.append(section)
    sections.sort(key=_section_sort_key)

    bindings_info = _read_bindings(ctx)
    bound, _conflicts = _bound_marker_map(bindings_info["bindings"])

    slots = _marker_slots(analysis)
    by_confidence = {"high": 0, "medium": 0, "low": 0}
    candidates = []
    considered = 0
    skipped_bound = 0
    skipped_same_page = 0
    skipped_list_numbering = 0
    for slot in slots:
        key = (slot["marker_block_id"], slot["marker"])
        if only_unbound and key in bound:
            skipped_bound += 1
            continue
        marker_key = slot.get("key")
        page = slot.get("page")
        if marker_key is None or not _is_int(page):
            continue
        if _is_list_numbering_marker(slot):
            # 块首圈码/方括号/紧邻圈码：列表编号，不参与章末书末配对（少报）
            skipped_list_numbering += 1
            continue
        # 同页已有编号精确对应的 page_footnote → 归 candidates 模式管，
        # 不在章末/书末配对里重复建议（避免跨章误配）。
        if not include_page_sections and any(
                note.get("key") == marker_key
                and note.get("note_kind") == "page_footnote"
                for note in analysis["notes_by_page"].get(page, [])):
            skipped_same_page += 1
            continue
        considered += 1
        first_section = None
        matched = None
        for section in sections:
            distance = _section_distance(section, page)
            if distance is None or distance < 0 or distance > max_distance:
                continue
            if first_section is None or distance < first_section[0]:
                first_section = (distance, section)
            note = _section_note_for_key(section, marker_key, analysis["note_by_id"])
            if note is None:
                continue
            rank = (distance, section.get("start_page") or 10 ** 9)
            if matched is None or rank < matched[0]:
                matched = (rank, section, note, distance)
        if matched is None:
            continue
        _rank, section, note, distance = matched
        evidence = [{
            "kind": "endnote",
            "detail": "注节 {}（{}，p{}–p{}）注文块 id={} 开头编号 {} 与 marker {} 精确对应；"
                      "marker 在 p{}，注节距 {} 页".format(
                          section.get("section_id"), section.get("scope"),
                          section.get("start_page"), section.get("end_page"),
                          note.get("note_block_id"), note.get("marker"),
                          slot.get("marker"), page, distance),
        }]
        note_index = _section_first_note_index(
            section, note.get("note_block_id"), analysis["note_by_id"])
        key_value = marker_key[1] if marker_key[0] in ("number", "circled") else None
        if key_value is not None and key_value >= 1 and section.get("marker_range"):
            if section["marker_range"][0] == 1 and note_index == key_value:
                evidence.append({
                    "kind": "numbering",
                    "detail": "注节内编号连续（第 {} 条=编号 {}），编号连续性核对通过"
                              .format(note_index, key_value),
                })
        if distance == 0:
            evidence.append({
                "kind": "same_page",
                "detail": "marker 与注节同页（p{}）".format(page),
            })
        if first_section is not None and \
                section.get("section_id") != first_section[1].get("section_id"):
            confidence = "medium"
            evidence.append({
                "kind": "endnote",
                "detail": "该注节不是 marker 之后最近的注节，存在跨章误配风险，需人工确认",
            })
        else:
            confidence = "high"
        competition = _section_same_key_competition(
            analysis, section, marker_key, sections)
        if competition > 1:
            confidence = "medium"
            evidence.append({
                "kind": "numbering",
                "detail": "注节前同编号 marker 出现 {} 次（按页/章重置的编号），"
                          "该注文归属存在歧义，需人工核对".format(competition),
            })
        by_confidence[confidence] = by_confidence.get(confidence, 0) + 1
        candidate = {
            "marker_block_id": slot["marker_block_id"],
            "page": page,
            "marker": slot["marker"],
            "marker_key": _key_json(marker_key),
            "note_block_id": note.get("note_block_id"),
            "note_page": note.get("page"),
            "note_marker": note.get("marker"),
            "section_id": section.get("section_id"),
            "confidence": confidence,
            "distance_pages": distance,
            "evidence": evidence,
        }
        candidates.append(candidate)

    candidates.sort(key=lambda item: (
        CONFIDENCE_RANK.get(item["confidence"], 9),
        item["page"] if _is_int(item["page"]) else 10 ** 9,
        item["marker_block_id"] or 0,
    ))
    section_entries = []
    for section in sections[:max_sections]:
        section_entries.append({
            "section_id": section["section_id"],
            "scope": section["scope"],
            "matter_label": section["matter_label"],
            "source": section["source"],
            "start_page": section["start_page"],
            "end_page": section["end_page"],
            "pages": section["pages"],
            "block_ids": section["block_ids"][:20],
            "note_count": section["note_count"],
            "markers": section["markers"][:30],
        })
    return {
        "sections": section_entries,
        "candidates": candidates[:max_pairs],
        "counts": {
            "sections_total": len(sections),
            "sections_returned": len(section_entries),
            "markers_total": len(slots),
            "markers_considered": considered,
            "markers_with_candidate": len(candidates),
            "markers_without_candidate": max(considered - len(candidates), 0),
            "skipped_bound": skipped_bound,
            "skipped_same_page": skipped_same_page,
            "skipped_list_numbering": skipped_list_numbering,
            "by_confidence": by_confidence,
            "pairs_total": len(candidates),
            "truncated": len(candidates) > max_pairs,
        },
        "truncated": len(candidates) > max_pairs,
        "note": _ENDNOTE_NOTE,
    }
