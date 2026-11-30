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
                      非法则整批不写；目标必须是 page_footnote（渲染层只消费它，
                      text 型目标在写入前整批拒绝，不写"成功但渲染忽略"的条目）；
                      rebuild_invalid=true（默认 false）额外处理「旧文件结构硬失效」：
                      只把已不可能渲染的旧行移出活动 bindings 并逐字归档到文件内
                      rebuild_log（原文含 evidence + 失效原因 + pending/superseded），
                      结构仍合法的中/高/低置信原样保留（evidence 原样保留，不折叠数组）；
                      硬失效判据与 footnote_audit 共用 `_binding_structure_issues`：
                      marker/注文块缺失、marker 容器非法或原串不在块、目标非
                      page_footnote、注文首号与 marker 不对应、同 marker 多目标；
                      无号续注/合法共享注（首号对得上至少一个 claimant）/legacy 缺页图
                      只标 preserved_soft + preserved_pending，不判失效。无旧文件/
                      无硬失效/本批无合法新增时整批拒绝、原文件字节不动、不拍快照；
                      永不按旧 id 猜目标；
- footnote_audit      只读：读 popo + footnote_bindings.json 查链接图（marker/注文
                      存在性、一 marker 多目标冲突、未绑定 marker、未引用注文），
                      未绑 marker 按证据归一个原因（counts.unbound_by_cause 五类互斥），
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
import sys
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
#: 注释节 scope：章界未证（不进 endnote 自动候选，不冒充章末）
UNRESOLVED_SCOPE = "unresolved"
#: 单块最多扫描字符数（防异常超长块拖慢；正常正文块远小于此值）
BLOCK_SCAN_MAX = 20000

#: marker 可出现的块类型（正文/标题/段落/图表题注；注文块不做容器）
MARKER_CONTAINER_TYPES = (
    "text", "title", "paragraph", "image_caption", "table_caption")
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
_LATEX_SUP_RE = re.compile(r"\$[ \t]*\^\{([^{}]{1,8})\}[ \t]*\$")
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
_STAGE3_FN_MARK_RE = re.compile(r"^\s*(③4|[①②③④⑤⑥⑦⑧⑨⑩]|\d{1,2}[.、]|\[\d{1,2}\])")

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
    if raw.strip() == "③4":
        return "㉞"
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
    仅原页证实的拆分圈码"③4"按"㉞"识别；其他混合形态不猜。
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
    if text == "③4":
        return ("circled", CIRCLED_INDEX["㉞"])
    if text in CIRCLED_INDEX:
        return ("circled", CIRCLED_INDEX[text])
    if text.isdigit() and not any(char in CIRCLED_INDEX for char in text):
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


def _occurrence_flags(content, occurrence):
    """一次 marker 出现的形态标记：block_start / circled_adjacent。

    块首圈码/方括号、或紧邻另一个圈码的圈码更像列表编号（`_is_list_numbering_marker`
    据此少报）。footnote_tools 与 exam.footnote_link_audit 共用这一份口径。
    """
    flags = []
    start = occurrence.get("start")
    if not isinstance(content, str) or not isinstance(start, int):
        return flags
    if not content[:start].strip():
        flags.append("block_start")
    if occurrence.get("form") == "circled":
        previous_char = content[start - 1] if start > 0 else ""
        next_char = content[start + 1] if start + 1 < len(content) else ""
        if previous_char in CIRCLED_INDEX or next_char in CIRCLED_INDEX:
            flags.append("circled_adjacent")
    return flags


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

    match = re.match(r"^\$[ \t]*\^\{([^{}]{1,8})\}[ \t]*\$", text)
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
        return _display_marker(match.group(1)) if match.group(1) == "③4" else match.group(1)
    match = _STAGE3_FN_MARK_RE.match(value)
    if match:
        return _display_marker(match.group(1)) if match.group(1) == "③4" else match.group(1)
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
    """连续数字／圈码 text 型注文块 run（编号逐个 +1、页差 ≤1、≥3 连）。"""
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
                and item["key"][0] in ("number", "circled")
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
        if key[0] in ("number", "circled"):
            return (
                key[0] == previous_key[0]
                and key[1] == previous_key[1] + 1
            )
        return gap == 0
    if key is None and previous_key is not None:
        # 无编号注文（续注/整段引文）允许并入当前注节
        return gap == 0
    if previous_key is None:
        return gap == 0
    return False


# ── 章界证据（复用渲染层的 spine 判据）──────────────────────────
# 章（spine）层直接取渲染层 stage3_epub 的 `_spine_from_toc`，顶层"编"识别用它的
# `_PARTITION_HINT`：判据只有一份，渲染层改判据时这里跟着变，不会静默分叉
# （分叉的表现是"标签悄悄变松 → 多给 high → 自动绑定"，不会报错）。
# 依赖方向：stage3_epub 不 import bca，`bca/export_tools.py::_load_stage3_epub`
# 已有同型懒加载先例；渲染层不可用（缺模块/缺依赖）时返回 None，调用方按
# "无结构证据"处理 —— 不猜、不动作。
def _load_stage3_epub():
    """懒加载渲染层模块；不可用返回 None（不抛，调用方降级）。"""
    try:
        import stage3_epub as module
        return module
    except ImportError:
        pass
    except Exception:  # noqa: BLE001
        return None
    root = str(Path(__file__).resolve().parents[1])
    if root not in sys.path:
        sys.path.insert(0, root)
    try:
        import stage3_epub as module
        return module
    except Exception:  # noqa: BLE001
        return None


def _render_layer_spine_rules():
    """渲染层的 (编词形正则, 目录→层级) 判据；取不到返回 None。"""
    module = _load_stage3_epub()
    partition_hint = getattr(module, "_PARTITION_HINT", None)
    spine_from_toc = getattr(module, "_spine_from_toc", None)
    if partition_hint is None or not callable(spine_from_toc):
        return None
    return {"partition_hint": partition_hint, "spine_from_toc": spine_from_toc}


def _spine_level_from_headings(headings, partition_hint):
    """无目录词形证据时按标题层级回退（渲染层 :2651-2665 同口径）。

    与渲染层的**有意分歧**：没有标题块时返回 None（渲染层默认 spine=1）——
    本判据判不出章层就落 unresolved，不猜。
    """
    levels = sorted({level for _index, level, _title in headings})
    if not levels:
        return None
    spine_level = levels[0]
    if len(levels) >= 2:
        top_titles = [title for _index, level, title in headings
                      if level == levels[0]]
        hinted = sum(1 for title in top_titles if partition_hint.match(title))
        if hinted >= max(1, len(top_titles) // 2):
            spine_level = levels[1]
    return spine_level


def _heading_outline(blocks, structure):
    """正文标题的块序 + 章（spine）层级：注节章界判据的唯一证据源。

    只认 type=title 且 level>0 的块（level=-1 是页眉页脚/图片标题等噪声）；
    spine 层优先取渲染层 `_spine_from_toc`（目录词形是绝对真值），无目录词形证据时
    回退标题层级。渲染层判据不可用 → spine_level=None（注节一律 unresolved）。
    """
    headings = []
    for index, block in enumerate(blocks):
        if not isinstance(block, dict) or _block_type(block) != "title":
            continue
        level = block.get("level")
        if _is_int(level) and level > 0:
            headings.append((index, level, _block_content(block).strip()))
    rules = _render_layer_spine_rules()
    spine_level = None
    if rules is not None:
        if isinstance(structure, dict):
            _partition_level, spine_level = rules["spine_from_toc"](
                structure.get("toc_entries"))
            if not _is_int(spine_level):
                spine_level = None
        if spine_level is None:
            spine_level = _spine_level_from_headings(
                headings, rules["partition_hint"])
    return {
        "spine_level": spine_level,
        "headings": [(index, level) for index, level, _title in headings],
    }


def _chapter_end_evidenced(outline, last_block_index):
    """注节之后的第一个标题是否落在章级（level ≤ spine 层）。

    True=章界已证；False=后续标题只到小节级（同一章内的节界）；
    None=没有结构证据（无标题块/无 spine 层/后面再没有标题）——不得当章末。
    """
    if not isinstance(outline, dict) or not _is_int(last_block_index):
        return None
    spine_level = outline.get("spine_level")
    if not _is_int(spine_level):
        return None
    for index, level in outline.get("headings") or []:
        if index <= last_block_index:
            continue
        return level <= spine_level
    return None


def _finalize_section(items, section_number, structure, markers_by_page, outline=None):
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
        # 章界必须有证据：注节之后第一个标题要落在章级（≤ spine 层）。
        # 只到小节级/判不出来 → unresolved（不进 endnote 自动候选，不猜章末）。
        indexes = [item.get("block_index") for item in items
                   if _is_int(item.get("block_index"))]
        evidenced = _chapter_end_evidenced(
            outline, max(indexes) if indexes else None)
        scope = "chapter_end" if evidenced else UNRESOLVED_SCOPE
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


def _build_note_sections(note_items, structure, markers_by_page, outline=None):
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
            current, len(sections) + 1, structure, markers_by_page, outline))
        current = [item]
    if current:
        sections.append(_finalize_section(
            current, len(sections) + 1, structure, markers_by_page, outline))
    return sections


def _symbol_note_keys_by_page(blocks):
    keys_by_page = {}
    for block in blocks:
        if not isinstance(block, dict) or _block_type(block) != "page_footnote":
            continue
        page = _block_page(block)
        leading = _note_leading(_block_content(block), allow_space_number=True)
        if _is_int(page) and leading and leading["key"][0] == "symbol":
            keys_by_page.setdefault(page, set()).add(leading["key"])
    return keys_by_page


def _block_marker_occurrences(analysis, block):
    """在原形态上补充有同页注文佐证的裸符号；无佐证时不扩识别。"""
    content = _block_content(block)
    occurrences = _marker_occurrences(content)
    symbol_keys = analysis.get("symbol_keys_by_page", {}).get(_block_page(block), set())
    if not content or not symbol_keys:
        return occurrences
    excluded_spans = [(match.start(), match.end()) for match in _MATH_SPAN_RE.finditer(content)]
    excluded_spans += [(match.start(), match.end())
                       for match in re.finditer(r"(?<!\w)\*[^*\n]+\*", content)]
    for match in re.finditer("[" + _SYMBOL_CHARS + "]", content):
        key = ("symbol", match.group(0))
        if key not in symbol_keys or any(start <= match.start() < end for start, end in excluded_spans):
            continue
        previous = content[match.start() - 1] if match.start() else ""
        following = content[match.end()] if match.end() < len(content) else ""
        if not previous or not (previous.isalpha() or previous in ".!?…。！？)]}》〉’”\"'"):
            continue
        if following and not (following.isspace() or following in ",.;:!?…，。；：！？"):
            continue
        occurrences.append({
            "marker": match.group(0), "form": "plain_symbol", "start": match.start(), "key": key,
        })
    occurrences.sort(key=lambda item: item["start"])
    return occurrences


# ── 全书分析（inventory / candidates / audit 共用）──

def _analyze(ctx):
    """读 popo 块表并产出：markers / notes / note_sections / 索引。

    只读；数据异常（popo 非列表/id 重复）抛 BcaError，不猜。
    """
    blocks = ctx.popo_blocks
    by_id = _index_blocks(blocks)
    structure = _structure_or_none(ctx)
    symbol_keys_by_page = _symbol_note_keys_by_page(blocks)
    symbol_analysis = {"symbol_keys_by_page": symbol_keys_by_page}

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
        for occurrence in _block_marker_occurrences(symbol_analysis, block):
            dedupe_key = (block.get("id"), occurrence["marker"])
            if dedupe_key in seen_in_block:
                continue
            seen_in_block.add(dedupe_key)
            flags = _occurrence_flags(content, occurrence)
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
    sections = _build_note_sections(
        all_items, structure, markers_by_page,
        _heading_outline(blocks, structure))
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
        "symbol_keys_by_page": symbol_keys_by_page,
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
        "rebuild_log": None,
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
            # 只校验、不改写：数组证据（same_page+numbering）必须原样保留，
            # 否则"留存行 evidence 不变"的承诺不成立（评审 m1）。
            checked = _normalize_evidence(evidence, allow_none=True)
            if checked is _INVALID:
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
    log = data.get("rebuild_log")
    issue = _check_rebuild_log(log, strict=strict)
    if issue is not None:
        if strict:
            raise BcaError(issue)
        info["error"] = issue
        return info
    info["rebuild_log"] = log
    return info


def _check_rebuild_log(log, strict=False):
    """rebuild_log 结构校验：顶层数组 + 每条 record 的 removed/binding 字段合法。

    未知扩展字段一律保留（历史证据不能因校验被丢）；返回错误信息或 None。
    """
    if log is None:
        return None
    if not isinstance(log, list):
        return "{} 的 rebuild_log 必须是数组（历史重建归档不可丢）".format(
            BINDINGS_NAME)
    if not strict:
        return None
    for position, record in enumerate(log):
        prefix = "{} rebuild_log[{}]".format(BINDINGS_NAME, position)
        if not isinstance(record, dict):
            return prefix + " 必须是对象"
        removed = record.get("removed")
        if not isinstance(removed, list):
            return prefix + ".removed 必须是数组（历史归档记录必须可追溯）"
        for offset, entry in enumerate(removed):
            where = "{}.removed[{}]".format(prefix, offset)
            if not isinstance(entry, dict):
                return where + " 必须是对象"
            binding = entry.get("binding")
            if not isinstance(binding, dict):
                return where + ".binding 必须是对象"
            marker_block_id = binding.get("marker_block_id")
            note_block_id = binding.get("note_block_id")
            marker = binding.get("marker")
            if not (_is_int(marker_block_id) and _is_int(note_block_id)
                    and isinstance(marker, str) and marker.strip()):
                return where + ".binding 缺 marker_block_id/note_block_id/marker"
            if not isinstance(entry.get("invalid_reason"), str) \
                    or not entry["invalid_reason"].strip():
                return where + ".invalid_reason 必须是非空字符串"
            if entry.get("status") not in ("pending", "superseded"):
                return where + ".status 只允许 pending/superseded"
            superseded_by = entry.get("superseded_by")
            if superseded_by is not None and not _is_int(superseded_by):
                return where + ".superseded_by 必须是整数或 null"
    return None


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


def _marker_span_next_page(analysis, slot):
    """可能跨页块中唯一 marker 的下一正文页提示，不是实际页证明。

    只在同一 marker 串唯一出现、下一正文块恰在下一页时给候选页。
    不假设 marker 必在块尾；其它情况一律 None，不移动绑定、不生成页图证据，
    也不提升置信度。
    """
    page = slot.get("page")
    block = analysis["by_id"].get(slot.get("marker_block_id"))
    if not _is_int(page) or block is None:
        return None
    content = _block_content(block)
    if not content or len(content) > BLOCK_SCAN_MAX:
        return None
    occurrences = [item for item in _block_marker_occurrences(analysis, block)
                   if item.get("marker") == slot.get("marker")]
    if len(occurrences) != 1:
        return None
    following = False
    for other in analysis["blocks"]:
        if other is block:
            following = True
            continue
        if not following or _block_type(other) not in MARKER_CONTAINER_TYPES:
            continue
        next_page = _block_page(other)
        return next_page if next_page == page + 1 else None
    return None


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

    if same_key and same_key_marker_count > 1:
        next_page = _marker_span_next_page(analysis, slot)
        if next_page is not None:
            for note in analysis["notes_by_page"].get(next_page, []):
                if key is None or note.get("key") != key:
                    continue
                add(note, "medium", [{
                    "kind": "same_page",
                    "detail": "块起始页 p{} 的跨页块内 marker 可能位于下一正文页 p{}；"
                              "按该页查到注文块 id={} 同号 {}，仅供页图核对，"
                              "不能据此自动改绑".format(
                                  page, next_page, note.get("note_block_id"),
                                  note.get("marker")),
                }], next_page - page)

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
    # unresolved 注节（章界未证）不进 endnote 自动候选：没有章界证据就不配对。
    endnote_sections = [section for section in analysis["sections"]
                        if section.get("scope") != UNRESOLVED_SCOPE]
    for section in endnote_sections:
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
        # "最近注节"竞争看全部注节（含 unresolved）：章界未证的注节虽然不产
        # 候选，但仍是更近的可能归属，不能让更远的注节因此升为 high。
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


def _candidate_sort_key(item):
    return (
        CONFIDENCE_RANK.get(item["confidence"], 9),
        item["distance_pages"] if item["distance_pages"] is not None else 10 ** 9,
        item["note_block_id"],
    )


def _finalize_candidates(merged, max_candidates):
    """排序后按 cap 截断；跨页候选不得把同页候选挤出 cap。

    排序（置信度 → 页距 → 注文块 id）与 high/medium/low 语义不变，只改截断：
    同页候选自带最强位置证据，被跨页 medium 挤掉后正确配对在候选层就不可见
    （p15：同页唯一 low 候选被 5 条跨页 medium 挤到第 6 位消失）。
    """
    candidates = list(merged.values())
    candidates.sort(key=_candidate_sort_key)
    if max_candidates is None or len(candidates) <= max_candidates:
        return candidates
    kept = candidates[:max_candidates]
    for replacement in candidates[max_candidates:]:
        if replacement["distance_pages"] != 0:
            continue
        # 只从第二位起让位：cap=1 时仍返回排序第一名（最强候选），
        # 不让同页 low 顶掉唯一的 medium/high 首候选。
        for index in range(len(kept) - 1, 0, -1):
            if kept[index]["distance_pages"] != 0:
                kept[index] = replacement
                break
        else:
            break
    kept.sort(key=_candidate_sort_key)
    return kept


# ── 工具 1：footnote_inventory ──────────────────────────────────

_INVENTORY_NOTE = (
    "只读清单：markers 按正文/标题块扫描（LaTeX 上标 $^{①}$、<sup>、数学区外裸上标 "
    "^{26}、方括号 [1]、裸圈码 ①；CIP/版权编目串块整块跳过=少报）；notes 含 "
    "type=page_footnote 与连续编号注释节里的 text 型注文候选；markers 的 flags="
    "block_start/circled_adjacent 表示更像列表编号（candidates 会跳过）。"
    "note_sections 是连续编号注节（章末/书末注）。scope=chapter_end 必须有章界证据"
    "（注节之后第一个标题落在章级 spine 层，spine 层运行时复用渲染层判据）；只到小节级或"
    "没有结构证据的记 unresolved，不算章末、自身不产候选（仍参与最近注节竞争）。"
    "current_rule_linked 是旧渲染规则（stage3 同页"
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
                     "（scope=page|front_matter|chapter_end|book_end|unresolved；"
                     "chapter_end 需章界证据——注节之后第一个标题落在 spine 层"
                     "（spine 层运行时复用渲染层判据）；只到小节级或判不出来=unresolved，"
                     "自身不产候选但仍参与最近注节竞争；cap 见 max_sections）",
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
    "同号重复且块内同串唯一、下一正文块在下一页时，可补一条下一页 medium 候选，"
    "只作页图复核提示，不是 marker 实际页证明，也不自动改绑。"
    "marker 容器含 text/title/paragraph/image_caption/table_caption；候选可含 text_run 供人工复核，"
    "footnote_bind 仍只接受 page_footnote，须先按原页确认注文身份再纠正类型，candidate_available 不等于可绑。"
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


def _check_binding_page_evidence(ctx, raw, confidence, index,
                                 marker_page, note_page):
    if raw is not None and not isinstance(raw, (dict, list)):
        return raw, None
    records = raw if isinstance(raw, list) else [raw]
    normalized = []
    has_page_image = False
    for item in records:
        if not isinstance(item, dict) or item.get("kind") != "page_image":
            normalized.append(item)
            continue
        has_page_image = True
        try:
            from .evidence import checked_page_evidence
            checked = checked_page_evidence(ctx, item, "footnote")
        except BcaError as exc:
            return raw, "bindings[{}] 的页图证据无效: {}".format(index, exc)
        expected = {marker_page} if confidence == "low" else {marker_page, note_page}
        expected.discard(None)
        if checked["page"] not in expected:
            allowed_note = ("low 仅允许 marker 页" if confidence == "low"
                            else "medium/high 允许 marker 页或注文页")
            return raw, (
                "bindings[{}] 页图 page={} 与 marker 页 {} / 注文页 {} 不对应"
                "（{}）".format(
                    index, checked["page"], marker_page, note_page, allowed_note))
        normalized.append({
            "kind": "page_image", "detail": item.get("detail"),
            "path": checked["path"], "sha256": checked["sha256"],
            "page": checked["page"],
        })
    if confidence == "low" and not has_page_image:
        return raw, (
            "bindings[{}].confidence=low 必须提供 kind=page_image 的真实页图 "
            "（run_dir 内 path + sha256 + marker 页 page）；不得以无证据配对"
            .format(index))
    if isinstance(raw, list):
        return normalized, None
    return (normalized[0] if normalized else raw), None


def _normalize_evidence(raw, allow_none=True):
    """归一说明性证据；数组含 page_image 时保留数组及其 artifact 字段。"""
    if raw is None:
        return None if allow_none else _INVALID
    if isinstance(raw, dict):
        unknown = [key for key in raw if key not in ("kind", "detail", "path", "sha256", "page")]
        if unknown:
            return _INVALID
        kind = raw.get("kind")
        detail = raw.get("detail")
        if kind not in _EVIDENCE_KINDS or not isinstance(detail, str):
            return _INVALID
        normalized = {"kind": kind, "detail": detail}
        for key in ("path", "sha256", "page"):
            if key in raw:
                normalized[key] = raw[key]
        return normalized
    if isinstance(raw, list):
        if not raw:
            return None if allow_none else _INVALID
        normalized = []
        for item in raw:
            one = _normalize_evidence(item, allow_none=False)
            if one is _INVALID:
                return _INVALID
            normalized.append(one)
        if any(item["kind"] == "page_image" for item in normalized):
            return normalized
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
    occurrences = _block_marker_occurrences(analysis, marker_block)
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
    if note_type != "page_footnote":
        # 渲染层只消费 page_footnote 目标；写进来会"写成功但渲染静默忽略"，
        # 故在写入前整批拒绝（消费层扩展前不放行，失败方向=不动作）
        return None, (
            "{}.note_block_id={} 的块类型是 {!r}，不是 page_footnote：渲染层只消费 "
            "page_footnote 目标，写进来会被静默忽略，故在写入前整批拒绝"
            "（如需绑 text 型注文请先确认渲染层支持，或先把该块标成 page_footnote）"
            .format(prefix, note_block_id, note_type))
    leading = _note_leading(_block_content(note_block), allow_space_number=True)
    if leading is not None and leading["key"] is not None \
            and not _keys_equal(leading["key"], marker_key) \
            and not _keys_numeric_equiv(leading["key"], marker_key):
        return None, (
            "{}.note_block_id={} 开头编号 {!r} 与 marker {!r} 不一致"
            "（拒绝错误配对）".format(
                prefix, note_block_id, leading["marker"], marker))

    confidence = item.get("confidence", "medium")
    if confidence not in CONFIDENCES:
        return None, "{}.confidence 只允许 high/medium/low，收到 {!r}".format(
            prefix, confidence)

    marker_page = _block_page(marker_block)
    binding_page = marker_page
    if "page" in item:
        page = item["page"]
        if not _is_int(page):
            return None, "{}.page 必须是整数".format(prefix)
        if marker_page is not None and page != marker_page:
            if confidence != "low":
                return None, (
                    "{}.page={} 与 marker 块实际页码 {} 不一致"
                    "（仅 low 可用对应实际页图覆盖）".format(
                        prefix, page, marker_page))
            if page < 1:
                return None, "{}.page 必须是正整数".format(prefix)
            binding_page = page

    evidence = _normalize_evidence(item.get("evidence"), allow_none=True)
    if evidence is _INVALID:
        return None, (
            "{}.evidence 非法（须为 {{kind: same_page|numbering|endnote|page_image,"
            " detail: str}} 或该对象数组）".format(prefix))
    if evidence is None:
        evidence = _default_evidence(binding_page, _block_page(note_block))

    return {
        "marker_block_id": marker_block_id,
        "page": binding_page,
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


# ── 结构判定（rebuild_invalid / footnote_audit 共用；Task B 2026-11-05）──────
#
# 单一判据来源：`_binding_structure_issues` 同时供 `footnote_audit`（逐条 finding）
# 与 `footnote_bind(rebuild_invalid)`（逐行原因）使用，避免两处口径漂移。
#
# 硬失效（当前真实块里该行已不可能渲染成正确链接）：
#   binding_marker_block_missing / binding_marker_container_invalid /
#   binding_marker_not_in_block / binding_note_block_missing /
#   binding_note_not_renderable / binding_note_number_mismatch / marker_multi_target
# 软异常（不触发 rebuild，只在 audit/rebuild 里标待证）：
#   binding_note_not_note_like（audit 旧口径「看起来不像注文」）、
#   binding_note_unnumbered（无开头编号 → continuation/page_image 待证）、
#   note_multi_source（合法共享注）、legacy 低置信缺页图。

#: 单行结构问题的完整 kind 词汇表（audit 与 rebuild 共用）
BINDING_ISSUE_KINDS = (
    "binding_marker_block_missing",
    "binding_marker_container_invalid",
    "binding_marker_not_in_block",
    "binding_note_block_missing",
    "binding_note_not_note_like",
    "binding_note_not_renderable",
    "binding_note_number_mismatch",
    "binding_note_unnumbered",
    "marker_multi_target",
)

#: 判 rebuild 硬失效的 kind（其余为待证，不进 removed）
REBUILD_INVALID_REASONS = (
    "binding_marker_block_missing",
    "binding_marker_container_invalid",
    "binding_marker_not_in_block",
    "binding_note_block_missing",
    "binding_note_not_renderable",
    "binding_note_number_mismatch",
    "marker_multi_target",
)

#: 每行只记一个 invalid_reason 时的优先级（同一行可同时有多个 issue）
BINDING_ISSUE_PRECEDENCE = (
    "marker_multi_target",
    "binding_marker_block_missing",
    "binding_note_block_missing",
    "binding_marker_container_invalid",
    "binding_marker_not_in_block",
    "binding_note_not_renderable",
    "binding_note_number_mismatch",
    "binding_note_not_note_like",
    "binding_note_unnumbered",
)

#: payload 里 rebuild.removed 的预览上限（文件内 rebuild_log 是全量）
REBUILD_PREVIEW_MAX = 50


def _has_page_image_evidence(evidence):
    if isinstance(evidence, dict):
        return evidence.get("kind") == "page_image"
    if isinstance(evidence, list):
        return any(isinstance(item, dict) and item.get("kind") == "page_image"
                   for item in evidence)
    return False


def _binding_structure_issues(analysis, binding, shared_notes=frozenset(),
                              multi_claim_notes=frozenset()):
    """单行结构问题全量清单：[{kind, detail}]；只看当前块，不猜内容。

    `footnote_audit` 逐条报、`rebuild_invalid` 取首个硬失效作原因——同一份判据。
    与 `_validate_binding_entry`（新写闸门）的关系：
    - marker 容器必须是 text/title/paragraph/image_caption/table_caption
      （page_footnote 等不算，原串在也不算）；
    - marker 原串必须在块里；
    - 目标必须是 page_footnote（渲染层只消费它）；
    - 目标若开头有编号，编号须与 marker 对应（`_keys_equal`/`_keys_numeric_equiv`，
      与写闸门同规则、不额外放宽）；无开头编号 → `binding_note_unnumbered`（待证）。
    `shared_notes`＝首号与至少一个结构合法 claimant 对应的多源注文（合法共享注，
    不再判首号不符）；`multi_claim_notes`＝所有多源注文（其无号问题已由
    note_multi_source 覆盖，不再重复报 unnumbered）。
    """
    issues = []
    marker_block_id = binding.get("marker_block_id")
    note_block_id = binding.get("note_block_id")
    marker = binding.get("marker")
    marker_block = analysis["by_id"].get(marker_block_id)
    if marker_block is None:
        issues.append({"kind": "binding_marker_block_missing",
                       "detail": "marker 块 id={} 在当前块表里不存在".format(
                           marker_block_id)})
    else:
        marker_type = _block_type(marker_block)
        occurrences = _block_marker_occurrences(analysis, marker_block)
        if marker_type not in MARKER_CONTAINER_TYPES:
            issues.append({
                "kind": "binding_marker_container_invalid",
                "detail": ("marker 块 id={} 的类型是 {!r}，不能承载正文 marker"
                           "（只允许 {}）".format(
                               marker_block_id, marker_type,
                               "/".join(MARKER_CONTAINER_TYPES)))})
        if not any(occurrence["marker"] == marker for occurrence in occurrences):
            issues.append({
                "kind": "binding_marker_not_in_block",
                "detail": ("marker {!r} 不在块 id={} 的当前正文里（块内容已漂移；"
                           "当前 marker: {}）".format(
                               marker, marker_block_id,
                               [occurrence["marker"]
                                for occurrence in occurrences][:8] or "无"))})
    note_block = analysis["by_id"].get(note_block_id)
    if note_block is None:
        issues.append({"kind": "binding_note_block_missing",
                       "detail": "注文块 id={} 在当前块表里不存在".format(
                           note_block_id)})
        return issues

    note_type = _block_type(note_block)
    marker_key = _marker_key(marker)
    # audit 旧口径（不得改动）：非 NOTE_TYPES，或非 page_footnote 且严格首号不对应
    note_like = note_type in NOTE_TYPES
    if note_type != "page_footnote" and note_like:
        strict = _note_leading(_block_content(note_block), allow_space_number=False)
        note_like = strict is not None and _keys_equal(strict["key"], marker_key)
    if not note_like:
        issues.append({
            "kind": "binding_note_not_note_like",
            "detail": ("目标块 id={}（type={}）不像该 marker 的注文"
                       "（text 型要求开头编号对应）".format(note_block_id, note_type))})
    if note_type != "page_footnote":
        issues.append({
            "kind": "binding_note_not_renderable",
            "detail": ("目标块 id={} 类型是 {!r}，不是渲染层会消费的 page_footnote"
                       .format(note_block_id, note_type))})
        return issues

    if note_block_id in shared_notes:
        return issues
    leading = _note_leading(_block_content(note_block), allow_space_number=True)
    if leading is None or leading["key"] is None:
        if note_block_id not in multi_claim_notes:
            issues.append({
                "kind": "binding_note_unnumbered",
                "detail": ("目标块 id={} 没有开头编号：可能是合法续注，也可能是正文被误标 "
                           "page_footnote；需页图/续注证据（不自动判失效）".format(
                               note_block_id))})
    elif not _keys_equal(leading["key"], marker_key) \
            and not _keys_numeric_equiv(leading["key"], marker_key):
        issues.append({
            "kind": "binding_note_number_mismatch",
            "detail": ("目标块 id={} 的开头编号 {!r} 与 marker {!r} 不对应"
                       "（数字/圈码数值等价除外）".format(
                           note_block_id, leading["marker"], marker))})
    return issues


def _binding_structure_problem(analysis, binding, shared_notes=frozenset()):
    """单行首个硬失效 (reason, detail)；无硬失效返回 None。"""
    issues = _binding_structure_issues(analysis, binding, shared_notes)
    for kind in BINDING_ISSUE_PRECEDENCE:
        if kind not in REBUILD_INVALID_REASONS:
            continue
        for issue in issues:
            if issue["kind"] == kind:
                return (issue["kind"], issue["detail"])
    return None


def _binding_claim_slot(analysis, binding):
    """旧行 → marker slot 形态（form/flags），供 `_is_list_numbering_marker` 判列表编号。"""
    block = analysis["by_id"].get(binding.get("marker_block_id"))
    if block is None or _block_type(block) not in MARKER_CONTAINER_TYPES:
        return None
    content = _block_content(block)
    for occurrence in _block_marker_occurrences(analysis, block):
        if occurrence["marker"] != binding.get("marker"):
            continue
        return {"form": occurrence["form"],
                "flags": _occurrence_flags(content, occurrence),
                "key": occurrence["key"],
                "page": _block_page(block)}
    return None


def _shared_note_claims(analysis, bindings):
    """统计共享注：claims（注文→claimant slot）、legit（首号对得上 claimant）、
    unverified（多个 claimant 但首号谁也对不上）。

    块首/紧邻圈码属列表编号，不能充当 claimant（与 candidate 层同一守卫）。
    """
    claims = {}
    for binding in bindings:
        slot = _binding_claim_slot(analysis, binding)
        if slot is None or _is_list_numbering_marker(slot):
            continue
        note_block = analysis["by_id"].get(binding.get("note_block_id"))
        if note_block is None or _block_type(note_block) != "page_footnote":
            continue
        key = (binding["marker_block_id"], binding["marker"])
        claims.setdefault(binding["note_block_id"], {})[key] = slot
    legit, unverified = set(), set()
    for note_id, claimants in claims.items():
        if len(claimants) < 2:
            continue
        leading = _note_leading(_block_content(analysis["by_id"][note_id]),
                                allow_space_number=True)
        leading_key = (leading or {}).get("key")
        matched = leading_key is not None and any(
            _keys_equal(leading_key, slot["key"])
            or _keys_numeric_equiv(leading_key, slot["key"])
            for slot in claimants.values())
        (legit if matched else unverified).add(note_id)
    return claims, legit, unverified


def _rebuild_invalid_plan(analysis, bindings):
    """把旧文件行分成『结构仍合法（原样保留）』与『结构硬失效（移出并归档）』。

    只读、确定性：同 marker 多目标整组判失效（不替人挑哪个目标对）；无号目标与合法
    共享注不判失效，但计入 preserved_soft / preserved_pending 让审阅者看见待证。
    """
    claims, legit_shared, unverified_shared = _shared_note_claims(analysis, bindings)
    multi_claim_notes = {note_id for note_id, claimants in claims.items()
                         if len(claimants) > 1}

    issues_by_index = {}
    for index, binding in enumerate(bindings):
        issues = _binding_structure_issues(
            analysis, binding, legit_shared, multi_claim_notes)
        if issues:
            issues_by_index[index] = issues

    by_key = {}
    for index, binding in enumerate(bindings):
        key = (binding["marker_block_id"], binding["marker"])
        by_key.setdefault(key, []).append(index)
    for key, indexes in by_key.items():
        note_ids = sorted({bindings[index]["note_block_id"] for index in indexes})
        if len(note_ids) < 2:
            continue
        detail = ("同一 marker（块 id={} / {!r}）有多个目标 {}：无法确定哪个正确，"
                  "整组保持 pending".format(key[0], key[1], note_ids))
        for index in indexes:
            issues_by_index.setdefault(index, []).append(
                {"kind": "marker_multi_target", "detail": detail})

    preserved = []
    preserved_by_confidence = dict.fromkeys(CONFIDENCES, 0)
    preserved_pending = []
    preserved_soft = dict.fromkeys(
        ("unnumbered_note", "legacy_low_without_page_image"), 0)
    preserved_rows_total = 0
    deduplicated_total = 0
    seen_keys = set()
    removed = []
    by_reason = dict.fromkeys(REBUILD_INVALID_REASONS, 0)
    issue_counts = dict.fromkeys(BINDING_ISSUE_KINDS, 0)
    for index, binding in enumerate(bindings):
        issues = issues_by_index.get(index) or []
        hard = [issue for issue in issues
                if issue["kind"] in REBUILD_INVALID_REASONS]
        for issue in hard:
            issue_counts[issue["kind"]] += 1
        if hard:
            reason, detail = next(
                (issue["kind"], issue["detail"]) for kind in BINDING_ISSUE_PRECEDENCE
                for issue in hard if issue["kind"] == kind)
            by_reason[reason] += 1
            removed.append({"binding": dict(binding), "invalid_reason": reason,
                            "invalid_detail": detail, "index": index,
                            "issue_kinds": sorted({issue["kind"]
                                                   for issue in hard})})
            continue
        preserved_rows_total += 1
        key = (binding["marker_block_id"], binding["marker"])
        if key in seen_keys:
            deduplicated_total += 1
            continue
        seen_keys.add(key)
        preserved.append(dict(binding))
        preserved_by_confidence[binding["confidence"]] += 1
        soft_reasons = [issue["kind"] for issue in issues]
        if binding["confidence"] == "low" \
                and not _has_page_image_evidence(binding.get("evidence")):
            soft_reasons.append("binding_legacy_low_without_page_image")
            preserved_soft["legacy_low_without_page_image"] += 1
        if "binding_note_unnumbered" in soft_reasons:
            preserved_soft["unnumbered_note"] += 1
        if soft_reasons:
            preserved_pending.append({
                "marker_block_id": binding["marker_block_id"],
                "page": binding.get("page"),
                "marker": binding["marker"],
                "note_block_id": binding["note_block_id"],
                "reason": soft_reasons[0],
                "reasons": sorted(set(soft_reasons)),
            })
    return {
        "preserved": preserved,
        "preserved_by_confidence": preserved_by_confidence,
        "preserved_rows_total": preserved_rows_total,
        "deduplicated_total": deduplicated_total,
        "preserved_soft": preserved_soft,
        "preserved_pending": preserved_pending,
        "removed": removed,
        "by_reason": dict((key, value) for key, value in by_reason.items() if value),
        "issue_counts": dict((key, value) for key, value in issue_counts.items()
                             if value),
        "invalid_total": len(removed),
        "shared_notes": len(legit_shared),
        "shared_note_unverified": len(unverified_shared),
        "shared_note_unverified_notes": sorted(unverified_shared),
    }


def _rebuild_entries(removed, added):
    """给归档行加 status：本批同 slot 重新绑定 = superseded，其余 pending（未修复）。"""
    added_by_key = {}
    for binding in added:
        added_by_key[(binding["marker_block_id"], binding["marker"])] = binding
    entries = []
    for item in removed:
        binding = item["binding"]
        key = (binding["marker_block_id"], binding["marker"])
        replacement = added_by_key.get(key)
        entries.append({
            "binding": binding,
            "invalid_reason": item["invalid_reason"],
            "invalid_detail": item["invalid_detail"],
            "status": "superseded" if replacement is not None else "pending",
            "superseded_by": (replacement["note_block_id"]
                              if replacement is not None else None),
        })
    return entries


def _rebuild_preview(entries, limit=REBUILD_PREVIEW_MAX):
    return [{
        "marker_block_id": entry["binding"]["marker_block_id"],
        "page": entry["binding"].get("page"),
        "marker": entry["binding"]["marker"],
        "note_block_id": entry["binding"]["note_block_id"],
        "confidence": entry["binding"]["confidence"],
        "invalid_reason": entry["invalid_reason"],
        "invalid_detail": entry["invalid_detail"],
        "status": entry["status"],
        "superseded_by": entry["superseded_by"],
    } for entry in entries[:limit]]


@tool(
    name="footnote_bind",
    summary="校验一批脚注 binding（marker 存在/注文存在/目标必须是 page_footnote/"
            "一 marker 一目标/low 必须有真实页图）后写 workdir/footnote_bindings.json；"
            "dry_run 默认 true、旧文件快照、审计日志，任一条非法则整批不写不拍快照",
    params={
        "bindings": {"type": "list[{marker_block_id, marker, note_block_id,"
                     " confidence?, evidence?, page?}]",
                     "required": True,
                     "desc": "要写入的 binding 批次（非空）：marker_block_id=正文/标题块 id；"
                             "marker=该块里的 marker 原串（如 ① / 1 / [1]，见 inventory）；"
                             "note_block_id=注文块 id（只接受 page_footnote；渲染层不消费 "
                             "text 型目标，写入前整批拒绝）；confidence=high|medium|low（默认 "
                             "medium）；evidence=证据（同页/编号/注节，可给对象或数组）。"
                             "low 必须含 kind=page_image 的 run_dir 内 path、sha256、"
                             "marker 页 page；medium 的确定性 numbering/endnote 仍可写，"
                             "但声明 page_image 时 page 必须属于 marker 页或注文页。"
                             "含 page_image 的数组保留各 artifact；任一错误整批拒绝；"
                             "page 可选：默认取 marker 块起始页；仅 low 可声明跨页合块中的"
                             "实际 marker 页，且必须附该实际页的真实页图；medium/high 仍须"
                             "与块起始页一致"},
        "dry_run": {"type": "bool", "required": False,
                    "desc": "可选：true 只预览不写盘（默认 true）"},
        "replace": {"type": "bool", "required": False,
                    "desc": "可选：true=覆盖旧文件里的 bindings（默认 false=与旧文件合并，"
                            "同一 marker 已有不同目标则拒绝）"},
        "rebuild_invalid": {"type": "bool", "required": False,
                            "desc": "可选：true=结构失效重建（默认 false）。只把当前真实块里"
                                    "已结构失效的旧行移出活动 bindings 并逐字归档到文件内 "
                                    "rebuild_log：marker 块/注文块缺失、marker 容器不能承载"
                                    "正文 marker（如 page_footnote）或原串不在块、目标不是"
                                    "可渲染 page_footnote 或开头编号与 marker 不对应、同 "
                                    "marker 多目标。结构仍合法的中/高/低置信原样保留"
                                    "（共享注、无号续注、legacy 缺页图证据不触发重建）。"
                                    "无旧文件/无硬失效/本批无合法新增时整批拒绝、原文件字节不动、"
                                    "不拍快照；与 replace 互斥"},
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
        "rebuild": "dict 结构失效重建视图：{requested, status(not_requested|would_rebuild|"
                   "rebuilt), invalid_total, by_reason(每行一个原因，合计=invalid_total), "
                   "issue_counts(每类 issue 计数，可重叠), preserved_total(去重后，与 "
                   "base_map 同口径), preserved_rows_total, deduplicated_total, "
                   "preserved_by_confidence, preserved_soft{unnumbered_note, "
                   "legacy_low_without_page_image}, preserved_pending[待证明细], "
                   "preserved_pending_total, shared_notes, shared_note_unverified, "
                   "shared_note_unverified_notes, removed_total, pending_total, "
                   "superseded_total, removed[预览], truncated}",
    },
    tags=("footnote", "write"),
)
def footnote_bind(ctx, params):
    raw_bindings = params.get("bindings")
    if not isinstance(raw_bindings, list) or not raw_bindings:
        raise BcaError("bindings 必须是非空数组")
    dry_run = optional_bool(params, "dry_run", True)
    replace = optional_bool(params, "replace", False)
    rebuild_invalid = optional_bool(params, "rebuild_invalid", False)
    if rebuild_invalid and replace:
        raise BcaError(
            "rebuild_invalid 与 replace 互斥：replace 是全量覆盖（会连合法行一起丢），"
            "rebuild_invalid 只移出结构失效行并归档；二选一")
    reason = optional_str(params, "reason") or "footnote_bind"
    evidence_text = optional_str(params, "evidence")

    analysis = _analyze(ctx)
    errors = []
    prepared = {}
    duplicates = 0
    normalized = []
    for index, item in enumerate(raw_bindings):
        binding, error = _validate_binding_entry(analysis, item, index)
        if not error:
            note_block = analysis["by_id"][binding["note_block_id"]]
            checked_evidence, error = _check_binding_page_evidence(
                ctx, item.get("evidence"), binding["confidence"], index,
                binding["page"], _block_page(note_block))
        if not error and checked_evidence is not None:
            binding["evidence"] = _normalize_evidence(checked_evidence, allow_none=True)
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
    rebuild_plan = _rebuild_invalid_plan(analysis, existing["bindings"])
    if rebuild_invalid:
        if not existing["exists"]:
            raise BcaError(
                "rebuild_invalid 要求已存在 {}：没有旧文件时无权重建"
                "（禁止无旧文件 rebuild），未做任何改动".format(BINDINGS_NAME))
        if not rebuild_plan["invalid_total"]:
            raise BcaError(
                "旧 {} 没有结构失效行（marker/注文块缺失、marker 容器非法或原串不在块、"
                "目标非 page_footnote 或开头编号不对应、同 marker 多目标均为 0）："
                "禁止无失效 rebuild；共享注（note_multi_source）、无号续注与 legacy "
                "缺页图证据属待证，不触发重建。未做任何改动".format(BINDINGS_NAME))
    base = []
    if not replace:
        rows = rebuild_plan["preserved"] if rebuild_invalid else existing["bindings"]
        for item in rows:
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
    if rebuild_invalid and not added:
        raise BcaError(
            "rebuild_invalid 只在『确有结构失效 + 本批有合法新增绑定』时写盘；"
            "本批没有新增（already_bound={}、duplicates={}），不因想消 pending 而"
            "移出旧行，未做任何改动".format(already_bound, duplicates))

    merged = sorted(base_map.values(), key=_binding_sort_key)

    # 旧文件已有条目若已悬空，只提示不阻断（audit 会报；避免历史快照/块 id 变化锁死写通道）
    for binding in merged:
        if binding["marker_block_id"] not in analysis["by_id"]:
            warnings.append("旧 binding 的 marker 块已不存在: id={}".format(
                binding["marker_block_id"]))
        elif binding["note_block_id"] not in analysis["by_id"]:
            warnings.append("旧 binding 的注文块已不存在: id={}".format(
                binding["note_block_id"]))
    bound_keys = set((binding["marker_block_id"], binding["marker"])
                     for binding in merged)
    bound_note_ids = set(binding["note_block_id"] for binding in merged)
    rebuild_entries = _rebuild_entries(rebuild_plan["removed"], added) \
        if rebuild_invalid else []
    pending_reason = {}
    for entry in rebuild_entries:
        if entry["status"] != "pending":
            continue
        key = (entry["binding"]["marker_block_id"], entry["binding"]["marker"])
        pending_reason[key] = entry["invalid_reason"]
    unbound = []
    for slot in _marker_slots(analysis):
        key = (slot["marker_block_id"], slot["marker"])
        if key in bound_keys:
            continue
        unbound.append({
            "marker_block_id": slot["marker_block_id"],
            "page": slot["page"],
            "marker": slot["marker"],
            "reason": ("未绑定（无候选/置信不足/待人工核对）" if key not in pending_reason
                       else "rebuild 后待重建：旧绑定结构失效（{}），需候选/页图复核"
                            .format(pending_reason[key])),
        })
    notes_unreferenced = [
        note["note_block_id"] for note in analysis["page_footnote_notes"]
        if note["note_block_id"] not in bound_note_ids
    ]

    rebuild_log = list(existing.get("rebuild_log") or [])
    record = None
    if rebuild_invalid:
        record = {
            "at": _now_iso(),
            "mode": "rebuild_invalid",
            "reason": reason,
            "tool_evidence": evidence_text,
            "preserved": {
                "total": len(rebuild_plan["preserved"]),
                "by_confidence": rebuild_plan["preserved_by_confidence"],
            },
            "removed": rebuild_entries,
            "pending_total": sum(1 for entry in rebuild_entries
                                 if entry["status"] == "pending"),
            "superseded_total": sum(1 for entry in rebuild_entries
                                    if entry["status"] == "superseded"),
        }
        rebuild_log.append(record)

    document = {
        "version": BINDINGS_VERSION,
        "book": ctx.book,
        "updated": _now_iso(),
        "generated_by": "footnote_bind",
        "bindings": merged,
        "unbound": unbound,
        "notes_unreferenced": notes_unreferenced,
    }
    if rebuild_log:
        document["rebuild_log"] = rebuild_log

    rebuild_payload = {
        "requested": rebuild_invalid,
        "status": ("would_rebuild" if dry_run else "rebuilt") if rebuild_invalid
                  else "not_requested",
        "invalid_total": rebuild_plan["invalid_total"],
        "by_reason": rebuild_plan["by_reason"],
        "issue_counts": rebuild_plan["issue_counts"],
        "preserved_total": len(rebuild_plan["preserved"]),
        "preserved_rows_total": rebuild_plan["preserved_rows_total"],
        "deduplicated_total": rebuild_plan["deduplicated_total"],
        "preserved_by_confidence": rebuild_plan["preserved_by_confidence"],
        "preserved_soft": rebuild_plan["preserved_soft"],
        "preserved_pending": rebuild_plan["preserved_pending"][:REBUILD_PREVIEW_MAX],
        "preserved_pending_total": len(rebuild_plan["preserved_pending"]),
        "shared_notes": rebuild_plan["shared_notes"],
        "shared_note_unverified": rebuild_plan["shared_note_unverified"],
        "shared_note_unverified_notes":
            rebuild_plan["shared_note_unverified_notes"][:REBUILD_PREVIEW_MAX],
        "removed_total": len(rebuild_entries),
        "pending_total": sum(1 for entry in rebuild_entries
                             if entry["status"] == "pending"),
        "superseded_total": sum(1 for entry in rebuild_entries
                                if entry["status"] == "superseded"),
        "removed": _rebuild_preview(rebuild_entries),
        "truncated": len(rebuild_entries) > REBUILD_PREVIEW_MAX,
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
        "rebuild": rebuild_payload,
    }
    if dry_run:
        return payload

    backup = None
    backup_dir = None
    if existing["exists"]:
        snapshot = create_snapshot(
            ctx, label=("footnote_bind_rebuild" if rebuild_invalid
                        else "footnote_bind"), files=[BINDINGS_NAME])
        backup = snapshot["snapshot"]
        backup_dir = snapshot["dir"]
    write_json_atomic(ctx.workdir / BINDINGS_NAME, document)
    summary = "写脚注 binding {} 条（新增 {}，已有 {}，未绑定 marker {}）".format(
        len(merged), len(added), already_bound, len(unbound))
    if rebuild_invalid:
        summary += "；结构失效重建：移出 {} 条（保留 {} 条，pending {}）".format(
            len(rebuild_entries), len(rebuild_plan["preserved"]),
            rebuild_payload["pending_total"])
    ctx.record_action(
        "footnote_bind",
        {"dataset": BINDINGS_NAME, "replace": replace, "reason": reason,
         "evidence": evidence_text, "added": len(added),
         "already_bound": already_bound, "duplicates": duplicates,
         "merged_total": len(merged), "rebuild_invalid": rebuild_invalid,
         "rebuild_removed": len(rebuild_entries),
         "rebuild_pending": rebuild_payload["pending_total"],
         "rebuild_preserved": len(rebuild_plan["preserved"])},
        summary,
        extra={"backup": backup, "file": BINDINGS_NAME,
               "notes_unreferenced": len(notes_unreferenced)})
    payload.update({
        "written": True,
        "backup": backup,
        "backup_dir": backup_dir,
    })
    return payload


# ── 工具 4：footnote_audit ─────────────────────────────────────

#: 未绑原因分类（互斥；一条 marker 恰落一类，见 counts.unbound_by_cause）
UNBOUND_CAUSES = ("low_conf", "candidate_available", "no_page_footnote",
                  "notes_unnumbered", "number_mismatch", "no_candidate")
#: 页级编号旁轴（与候选层无关，不参与六类分区；见 counts.unbound_page_numbering）
PAGE_NUMBERING_CAUSES = ("no_page_footnote", "notes_unnumbered",
                         "number_mismatch", "same_number_numbered")


def _page_numbering_cause(slot, page_notes):
    """同页编号证据旁轴：注文有没有号、与 marker 同不同形同号。

    - no_page_footnote：同页没有 page_footnote 注文块；
    - notes_unnumbered：同页注文全部无开头编号（整页丢号）；
    - number_mismatch：同页注文有号，但没有一条与 marker 同形同号；
    - same_number_numbered：同页有同形同号注文。
    这一轴与六类分区正交：有候选的 slot 在六类里是 candidate_available，
    但仍可能是 notes_unnumbered / number_mismatch（Task 1 baseline 的 16/73/155 用它对照）。
    """
    if not page_notes:
        return "no_page_footnote"
    keyed = [note for note in page_notes if note.get("key") is not None]
    if not keyed:
        return "notes_unnumbered"
    key = slot.get("key")
    if key is not None and any(note.get("key") == key for note in keyed):
        return "same_number_numbered"
    return "number_mismatch"


def _unbound_cause(slot, candidates, page_notes):
    """按现有证据给未绑 marker 归一个原因（不用文本猜测补配）。

    判定优先级（互斥）：low_conf > candidate_available > no_page_footnote >
    notes_unnumbered > number_mismatch > no_candidate。
    - low_conf：同页候选全为 low（如同页唯一无编号注文，证据不足）；
    - candidate_available：候选层已给出候选（同页或跨页，high/medium/low 不限），
      只是还没落 binding——这是处置提示，不是自动绑定/自动豁免；
    - no_page_footnote：没有候选，且同页没有 page_footnote 注文块（无可绑目标）；
    - notes_unnumbered：没有候选，且同页注文全部没有开头编号（整页丢号）；
    - number_mismatch：没有候选，且同页注文有编号但没有一条与 marker 同形同号
      （含仅数值等价、形态不同的圈码↔数字）；
    - no_candidate：没有候选，但同页确有同形同号注文（如块首圈码被判成列表编号
      而跳过）——候选层真的没给候选。
    """
    same_page = [item for item in candidates if item.get("distance_pages") == 0]
    if same_page and all(item["confidence"] == "low" for item in same_page):
        return "low_conf"
    if candidates:
        return "candidate_available"
    if not page_notes:
        return "no_page_footnote"
    keyed = [note for note in page_notes if note.get("key") is not None]
    if not keyed:
        return "notes_unnumbered"
    key = slot.get("key")
    if key is not None and any(note.get("key") == key for note in keyed):
        return "no_candidate"
    return "number_mismatch"


_AUDIT_NOTE = (
    "只读审计：binding 的 marker 块/注文块是否存在、marker 是否真在该块里、"
    "marker 容器类型能不能承载正文 marker（container_invalid）、marker 是否多目标、"
    "未绑定 marker（report_unbound=with_candidates 只报有候选者）、未引用注文（info）。"
    "结构判据与 footnote_bind(rebuild_invalid) 共用同一 helpers："
    "binding_marker_block_missing / binding_marker_container_invalid（如 marker 块已是 "
    "page_footnote）/ binding_marker_not_in_block / binding_note_block_missing / "
    "binding_note_not_note_like（旧口径「看起来不像注文」）/ binding_note_not_renderable"
    "（目标不是 page_footnote，渲染层不消费）/ binding_note_number_mismatch（目标开头"
    "编号与 marker 不对应）/ binding_note_unnumbered（目标无开头编号：可能是合法续注，"
    "也可能是正文被误标 page_footnote → 待证，不是已证）——后两类不会自动判失败，"
    "但必须在 verify 里给出页图/续注证据才能放行。"
    "未绑 marker 按现有证据归一个原因"
    "（counts.unbound_by_cause，六类互斥：low_conf/candidate_available/"
    "no_page_footnote/notes_unnumbered/number_mismatch/no_candidate）；"
    "原因只是证据，candidate_available 只表示「有候选待落 binding」，不是自动绑定、"
    "也不豁免任何未绑 marker。counts.unbound_page_numbering 是与六类正交的页级编号"
    "旁轴（同页注文有没有号/同不同号），不参与分区与处置判定；counts.markers_total/"
    "markers_bound/marker_coverage 是 marker 口径的覆盖率（分母来自 _marker_slots，"
    "不是 bindings 行数）。note_multi_source（medium）只报「同一注文被多个实际 marker "
    "slot 绑定」的候选：悬空 binding 不制造共享注候选；首号与至少一个结构合法"
    " claimant 对应时不按硬失效重建（块首列表编号不算 claimant），但不代表映射已证；"
    "verify 须逐 claimant 页图举证，编号 mismatch 不得豁免，同块多 marker 的证据"
    "还必须带对应 marker，不自动判错也不自动放行。"
    "pages_with_notes_without_markers 是有注文但无 marker 的页；"
    "note_pages_without_markers 进一步按注文是否已引用分流：合法跨页/章末注仅提示，"
    "未引用注文在 verify 中逐页待证，可能是续注，也可能是 OCR 漏号。"
    "mode=products 额外统计产物 EPUB 的 noteref/"
    "脚注锚点与 md 的 [^id] 引用/定义（产物缺失或解析失败→软失败，不改变数据层结论）。"
    "findings 只报证据，不写盘、不改 binding。"
)

_AUDIT_RETURNS = {
    "bindings_file": "{path, exists, error, version, bindings_total}",
    "findings": "list[{kind, severity, page?, marker_block_id?, marker?, note_block_id?,"
                " cause?, detail}]（cap 见 max_findings；counts 是全量；cause 只在"
                " unbound_marker 上出现；note_multi_source 另有 marker_slots=[{block_id,"
                " marker, page, note_number_status(match/unnumbered/mismatch)}]，供 verify"
                " 逐 claimant 对齐证据与 marker/注文页；同块多 marker 须另带 marker）；"
                "nested_note_unmapped 另含 note_type/source_id/parent_source_id/"
                "parent_block_id/content/reason（原始嵌套字段索引与父块证据）",
    "pages_with_notes_without_markers": "list[int]：有注文但无 marker 的页；"
                                       "合法续注与整页丢号均可能，需按引用关系分流",
    "note_pages_without_markers": "list[{page, notes:[{note_block_id, referenced}]}]："
                                  "未引用注文需页图证明 continuation/no_marker_in_source，"
                                  "或实际恢复 marker；已引用跨页注只提示",
    "counts": "dict：bindings_total/markers_total/markers_bound/marker_coverage"
              "（markers_bound 来自 _marker_slots ∩ bound_map，无 marker 时 coverage=None；"
              "不用 bindings 行数、也不用 exam 少报分母）/pages_with_notes_without_markers"
              "（上项页数）/findings_total/by_kind/by_severity/"
              "binding_marker_missing/binding_note_missing/marker_not_in_block/"
              "marker_container_invalid/note_not_note_like/note_not_renderable/"
              "note_number_mismatch/note_unnumbered/"
              "marker_multi_target/note_multi_source/nested_unmapped_total（cap前全量）/"
              "unbound_markers_total/"
              "unbound_markers_reported/"
              "unbound_markers_with_candidates/unbound_by_cause（六类互斥，和等于 "
              "unbound_markers_total）/unbound_page_numbering（页级编号旁轴："
              "no_page_footnote/notes_unnumbered/number_mismatch/same_number_numbered，"
              "与六类正交，用于对照 Task 1 baseline 的 16/73/155）/"
              "notes_total/notes_referenced/notes_unreferenced",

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


_NESTED_NOTE_PARENT = {"image_footnote": "image", "table_footnote": "table"}


def _nested_note_findings(ctx, blocks):
    """按原字段索引对账嵌套注文；无法确定映射或父块时只报候选，不猜。"""
    records = ctx.discover_stage1().get("content_list") or []
    parents_by_source = {}
    notes_by_source = {}
    for block in blocks:
        if not isinstance(block, dict):
            continue
        source_id = block.get("source_id")
        if not isinstance(source_id, str):
            continue
        if block.get("type") in ("image", "table"):
            parents_by_source.setdefault(source_id, []).append(block)
        if block.get("type") in _NESTED_NOTE_PARENT:
            notes_by_source.setdefault(source_id, []).append(block)

    findings = []
    for index, record in enumerate(records):
        if not isinstance(record, dict):
            continue
        page_idx = record.get("page_idx")
        page = page_idx + 1 if _is_int(page_idx) and page_idx >= 0 else None
        parent_source = "{}:{}".format(ctx.book, index)
        for note_type, parent_type in _NESTED_NOTE_PARENT.items():
            values = record.get(note_type)
            parents = [block for block in parents_by_source.get(parent_source, [])
                       if block.get("type") == parent_type]
            parent_id = parents[0]["id"] if len(parents) == 1 else None
            if not isinstance(values, list):
                if values is not None and (not isinstance(values, str) or values.strip()):
                    findings.append({
                        "kind": "nested_note_unmapped",
                        "severity": "medium",
                        "note_type": note_type,
                        "source_id": parent_source,
                        "parent_source_id": parent_source,
                        "parent_block_id": parent_id,
                        "page": page,
                        "content": values,
                        "reason": "invalid_value",
                        "detail": "嵌套字段 {} 不是数组（原因=invalid_value；"
                                  "无法确定原字段索引，不伪造.fn0）".format(parent_source),
                    })
                continue
            nonempty = [value for value in values
                        if isinstance(value, str) and value.strip()]
            duplicated = {value for value in nonempty if nonempty.count(value) > 1}
            for field_index, value in enumerate(values):
                if value is None or isinstance(value, str) and not value.strip():
                    continue
                source_id = "{}.fn{}".format(parent_source, field_index)
                candidates = notes_by_source.get(source_id, [])
                mapped = [block for block in candidates
                          if block.get("type") == note_type]
                reason = None
                if not isinstance(value, str):
                    reason = "invalid_value"
                elif record.get("type") != parent_type:
                    reason = "parent_type_mismatch"
                elif not parents:
                    reason = "missing_parent"
                elif len(parents) != 1 or len(mapped) > 1:
                    reason = "ambiguous_parent"
                elif not mapped:
                    if candidates:
                        reason = "wrong_type"
                    else:
                        reason = "ambiguous_content" if value in duplicated else "missing_binding"
                elif mapped[0].get("image", -1) != parent_id:
                    reason = "wrong_parent"
                if reason is None:
                    continue
                findings.append({
                    "kind": "nested_note_unmapped",
                    "severity": "medium",
                    "note_type": note_type,
                    "source_id": source_id,
                    "parent_source_id": parent_source,
                    "parent_block_id": parent_id,
                    "page": page,
                    "content": value,
                    "reason": reason,
                    "detail": "嵌套注文 {} 未正确映射（原因={}；父块 source_id={}；"
                              "原字段索引={}；不按文本相似度猜图）".format(
                                  source_id, reason, parent_source, field_index),
                })
    return findings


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

    nested_findings = _nested_note_findings(ctx, ctx.popo_blocks)
    findings = list(nested_findings)

    # 与 rebuild_invalid 共用一份判据（`_binding_structure_issues`）：容器/原串/目标类型/
    # 首号对应/无号都走同一函数，避免 audit 与重建口径漂移；软异常不 fail 但必须可见。
    _claims, legit_shared, _unverified = _shared_note_claims(analysis, bindings)
    multi_claim_notes = {note_id for note_id, claimants in _claims.items()
                         if len(claimants) > 1}
    for index, binding in enumerate(bindings):
        marker_block_id = binding["marker_block_id"]
        note_block_id = binding["note_block_id"]
        marker = binding["marker"]
        page = binding.get("page")
        marker_block = analysis["by_id"].get(marker_block_id)
        note_block = analysis["by_id"].get(note_block_id)
        for issue in _binding_structure_issues(
                analysis, binding, legit_shared, multi_claim_notes):
            kind = issue["kind"]
            if kind.startswith("binding_marker_"):
                page_value = (page if marker_block is None
                              else _block_page(marker_block))
            else:
                page_value = (page if note_block is None
                              else _block_page(note_block))
            entry = {
                "kind": kind,
                "severity": ("high" if kind in ("binding_marker_block_missing",
                                                "binding_marker_container_invalid",
                                                "binding_marker_not_in_block",
                                                "binding_note_block_missing")
                             else "medium"),
                "page": page_value,
                "marker_block_id": marker_block_id,
                "marker": marker,
                "detail": "binding[{}]：{}".format(index, issue["detail"]),
            }
            if kind in ("binding_note_block_missing", "binding_note_not_note_like",
                        "binding_note_not_renderable",
                        "binding_note_number_mismatch",
                        "binding_note_unnumbered"):
                entry["note_block_id"] = note_block_id
            if kind == "binding_note_unnumbered":
                entry["note_page"] = _block_page(note_block)
            findings.append(entry)
        if marker_block is None or note_block is None:
            continue
        if _block_type(marker_block) not in MARKER_CONTAINER_TYPES \
                or _block_type(note_block) != "page_footnote":
            continue
        occurrences = _block_marker_occurrences(analysis, marker_block)
        if not any(occurrence["marker"] == marker for occurrence in occurrences):
            continue
        _checked, evidence_error = _check_binding_page_evidence(
            ctx, binding.get("evidence"), binding["confidence"], index,
            binding.get("page", _block_page(marker_block)), _block_page(note_block))
        if evidence_error:
            findings.append({
                "kind": "binding_page_evidence_invalid",
                "severity": "medium",
                "page": _block_page(marker_block),
                "marker_block_id": marker_block_id,
                "note_block_id": note_block_id,
                "marker": marker,
                "confidence": binding["confidence"],
                "binding_index": index,
                "detail": "既有 binding 的页图证据需要补齐/修复：{}".format(
                    evidence_error),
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

    # 同一注文被多个实际存在的 marker slot 绑定：可能是合法共享注（同前注/合注），
    # 也可能是一对多错绑——只报候选（medium），不自动判错；悬空行只进硬失败。
    actual_slot_keys = {
        (slot["marker_block_id"], slot["marker"]) for slot in _marker_slots(analysis)
    }
    slots_by_note = {}
    for binding in bindings:
        note_id = binding.get("note_block_id")
        marker_block_id = binding.get("marker_block_id")
        marker = binding.get("marker")
        if note_id not in analysis["by_id"] \
                or (marker_block_id, marker) not in actual_slot_keys:
            continue
        slots_by_note.setdefault(note_id, {})[(marker_block_id, marker)] = binding.get("page")
    for note_id, slot_pages in slots_by_note.items():
        if len(slot_pages) < 2:
            continue
        slots = sorted(slot_pages, key=lambda pair: (pair[0], pair[1] or ""))
        note_block = analysis["by_id"][note_id]
        leading = _note_leading(_block_content(note_block), allow_space_number=True)
        leading_key = (leading or {}).get("key")
        marker_slots = []
        for block_id, marker in slots:
            marker_key = _marker_key(marker)
            if leading_key is None:
                number_status = "unnumbered"
            elif marker_key is None:
                number_status = "unrecognized"
            elif _keys_equal(leading_key, marker_key) \
                    or _keys_numeric_equiv(leading_key, marker_key):
                number_status = "match"
            else:
                number_status = "mismatch"
            block_page = _block_page(analysis["by_id"][block_id])
            saved_page = slot_pages[(block_id, marker)]
            actual_page = saved_page if _is_int(saved_page) and saved_page > 0 else block_page
            marker_slots.append({
                "block_id": block_id, "marker": marker,
                "page": block_page, "block_page": block_page,
                "actual_marker_page": actual_page,
                "note_number_status": number_status,
            })
        findings.append({
            "kind": "note_multi_source",
            "severity": "medium",
            "page": _block_page(note_block),
            "note_block_id": note_id,
            "marker_block_ids": sorted({slot[0] for slot in slots}),
            "marker_slots": marker_slots,
            "markers": [slot[1] for slot in slots],
            "detail": ("注文块 id={} 被 {} 个 marker slot 绑定（{}）；"
                       "合法共享注（同前注/合注）需页图核对，不自动判错；"
                       "门禁要求 kind=footnote_shared + action=shared_note 的页图证据"
                       .format(note_id, len(slots), "、".join(
                           "块 {}:{}".format(*slot) for slot in slots))),
        })

    # 未绑定 marker：先全量算候选与原因（counts 始终全量），再按报送口径出 findings
    page_footnotes = {}
    for note in analysis["page_footnote_notes"]:
        if _is_int(note.get("page")):
            page_footnotes.setdefault(note["page"], []).append(note)
    unbound_entries = []
    unbound_by_cause = dict.fromkeys(UNBOUND_CAUSES, 0)
    page_numbering = dict.fromkeys(PAGE_NUMBERING_CAUSES, 0)
    unbound_with_candidates = 0
    for slot in _marker_slots(analysis):
        key = (slot["marker_block_id"], slot["marker"])
        if key in bound_map:
            continue
        page_notes = page_footnotes.get(slot["page"], [])
        candidates = _candidates_for_slot(
            analysis, slot, max_candidates=CANDIDATE_MAX_DEFAULT,
            max_distance=ENDNOTE_DISTANCE_DEFAULT)
        if candidates:
            unbound_with_candidates += 1
        cause = _unbound_cause(slot, candidates, page_notes)
        unbound_by_cause[cause] += 1
        page_numbering[_page_numbering_cause(slot, page_notes)] += 1
        unbound_entries.append((slot, candidates, cause))

    unbound_reported = 0
    if report_unbound != "none":
        for slot, candidates, cause in unbound_entries:
            if report_unbound == "with_candidates" and not candidates:
                continue
            unbound_reported += 1
            if candidates:
                detail = ("marker 未绑定（原因={}；候选注文块 id={}，置信度 {}；可用 "
                          "footnote_candidates 复核后 footnote_bind 落盘）".format(
                              cause, candidates[0]["note_block_id"],
                              candidates[0]["confidence"]))
            else:
                detail = ("marker 未绑定（原因={}；当前没有候选注文；"
                          "按失败方向=不动作保留现状）".format(cause))
            findings.append({
                "kind": "unbound_marker",
                "severity": "medium" if candidates else "info",
                "cause": cause,
                "page": slot["page"],
                "marker_block_id": slot["marker_block_id"],
                "marker": slot["marker"],
                "detail": detail,
            })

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
    slots = _marker_slots(analysis)
    markers_total = len(slots)
    markers_bound = sum(
        1 for slot in slots
        if (slot["marker_block_id"], slot["marker"]) in bound_map)
    marker_coverage = (
        round(markers_bound / markers_total, 4) if markers_total else None)
    marker_pages = {slot["page"] for slot in slots}
    notes_only_pages = sorted(set(page_footnotes) - marker_pages)
    note_pages_without_markers = [{
        "page": page,
        "notes": [{"note_block_id": note["note_block_id"],
                   "referenced": note["note_block_id"] in referenced_notes}
                  for note in page_footnotes[page]],
    } for page in notes_only_pages]
    return {
        "bindings_file": {
            "path": BINDINGS_NAME,
            "exists": bindings_info["exists"],
            "error": bindings_info["error"],
            "version": bindings_info["version"],
            "bindings_total": len(bindings),
        },
        "findings": findings[:max_findings],
        "pages_with_notes_without_markers": notes_only_pages,
        "note_pages_without_markers": note_pages_without_markers,
        "counts": {
            "bindings_total": len(bindings),
            "markers_total": markers_total,
            "markers_bound": markers_bound,
            "marker_coverage": marker_coverage,
            "pages_with_notes_without_markers": len(notes_only_pages),
            "findings_total": len(findings),
            "by_kind": by_kind,
            "by_severity": by_severity,
            "binding_marker_missing": by_kind.get("binding_marker_block_missing", 0),
            "binding_note_missing": by_kind.get("binding_note_block_missing", 0),
            "marker_not_in_block": by_kind.get("binding_marker_not_in_block", 0),
            "marker_container_invalid": by_kind.get(
                "binding_marker_container_invalid", 0),
            "note_not_note_like": by_kind.get("binding_note_not_note_like", 0),
            "note_not_renderable": by_kind.get("binding_note_not_renderable", 0),
            "note_number_mismatch": by_kind.get("binding_note_number_mismatch", 0),
            "note_unnumbered": by_kind.get("binding_note_unnumbered", 0),
            "marker_multi_target": by_kind.get("marker_multi_target", 0),
            "note_multi_source": by_kind.get("note_multi_source", 0),
            "nested_unmapped_total": len(nested_findings),
            "unbound_markers_total": len(unbound_entries),
            "unbound_markers_reported": unbound_reported,
            "unbound_markers_with_candidates": unbound_with_candidates,
            "unbound_by_cause": dict(unbound_by_cause),
            "unbound_page_numbering": dict(page_numbering),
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
    "front_matter/book_end）与正文 marker 按编号配对。scope=unresolved 的注节"
    "（章界未证：注节之后只到小节级，或没有结构证据）**自身不产候选**，但仍参与"
    "「最近注节」竞争；最近的注节是 unresolved 时本 mode 不给候选（默认 candidates "
    "mode 可能把更远的注节列成 medium 供人工复核，不当 high）。每节取 marker 之后最近"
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
    # 旧口径的注节池（含 unresolved）：决定"最近注节"与归属竞争。
    pool = []
    for section in analysis["sections"]:
        if not include_text_notes and section["source"] == "text_run_section":
            continue
        if not include_page_sections and section["scope"] == "page":
            continue
        # 单条 page_footnote 更像"丢了 marker 的页脚注"，不算注释节（少报）；
        # 连续块注节至少 2 条（text 型 run 本身已要求 ≥3 连）。
        if section["note_count"] < ENDNOTE_SECTION_MIN_NOTES:
            continue
        pool.append(section)
    pool.sort(key=_section_sort_key)
    # 章界未证的注节不作为配对目标（失败方向=不动作：不标章末、不给候选）
    sections = [section for section in pool
                if section["scope"] != UNRESOLVED_SCOPE]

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
        for section in pool:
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
        if section["scope"] == UNRESOLVED_SCOPE:
            # 章界未证的最近注节：不产候选，也不让更远的注节顶上
            continue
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
            analysis, section, marker_key, pool)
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
