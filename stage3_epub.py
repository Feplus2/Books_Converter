"""
Stage 3: EPUB 生成

核心设计：层级嵌套渲染，杜绝内容重复。

- 编（level 1）→ 分隔页（part divider）
- 章（level 2）→ 独立 EPUB 章节（spine item）
- 节/小节（level 3-5）→ 内嵌在章内的子标题

每页内容只渲染一次，子标题在 block 流中按位置插入。
MinerU 的 text_level 不可靠——所有标题由 DeepSeek 结构分析提供。
"""

import json
import html as _html
import logging
import math
import os
import re
import shutil
from pathlib import Path
from typing import Optional

from ebooklib import epub
import fitz  # PyMuPDF，用于渲染 PDF 首页作为封面
from PIL import Image

logger = logging.getLogger(__name__)

# ── 标点与正则常量 ──────────────────────────────────────────────

_SENTENCE_END = re.compile(r'[。！？…～;:：；.。」』”’）\)】""\'?!]\s*$')
# 脚注标记（①②③...）结尾 → 段落完整，不应合并
_FOOTNOTE_END = re.compile(r'[①②③④⑤⑥⑦⑧⑨⑩]\s*$')
# 句末标点 + 数字上标：只认明确的 LaTeX／HTML 上标，不拦普通数字或公式
_NUMERIC_SUP_END = re.compile(
    r'[。！？!?．.]\s*(?:<sup>\d{1,3}</sup>|\$\^\{\d{1,3}\}\$|<math\b[^>]*alttext="\$?\^\{\d{1,3}\}\$?"[^>]*>.*?</math>)\s*$')
_NUMERIC_SUP_JOIN_END = re.compile(
    r'[。！？!?．.][”’"\']?\s*(?:<sup>\d{1,3}</sup>|\$\^\{\d{1,3}\}\$|<math\b[^>]*alttext="\$?\^\{\d{1,3}\}\$?"[^>]*>.*?</math>)\s*$')
# 段落匹配：段内允许任意内联标记（math span/sup/em/a 等）。本管线 <p> 内
# 不嵌块级元素（必须保卫社会/高等数学产物 grep 实证，仅 1 处 img 例外），
# 非贪婪匹配到首个 </p> 即止。
_P_TAG = re.compile(r'<p(?:\s([^>]*))?>(.*?)</p>', re.DOTALL)
# MinerU LaTeX 风格上标：$^{①}$ $^{②}$ 等
_LATEX_SUP = re.compile(r'\$\^\{(.+?)\}\$')
# 脚注标记（①②③...）后紧跟编号列表项（1. 2. 等）→ 需要分段
_FOOTNOTE_LIST_SPLIT = re.compile(
    r'(<sup>[①②③④⑤⑥⑦⑧⑨⑩]</sup>)\s*(\d+\.)'
)
# 顶层标题是"编/篇/卷/部"类大分区的用词特征（中/英/德/法）
_PARTITION_HINT = re.compile(
    r'^(第\s*[一二三四五六七八九十百零〇0-9]+\s*[编篇卷部]'
    r'|part\b|volume\b|book\s+[ivx0-9]|teil\b|partie\b|tome\b'
    # 罗马数字/编号分区：'I. How to…'、'Section IV'（Feeling Great 病例：
    # 纯词形失配导致 spine 回退启发式 = 最小层级 1，垃圾 L1 全部升格为章）
    r'|section\s+[ivx0-9]+\b|[IVXLC]{1,5}[.、．)]\s*\S)',
    re.I,
)
# "章"级标题的用词特征（含英文纯数字编号 '12. …' 式目录条目；
# 分隔符后排除紧跟数字——'1.1'/'5.5.1' 是多级小节编号不是章，
# 病例 QFT：'1.1 Overview' 误判为章把 spine 拉到 2，5/5.1/5.2 全被压平）
_CHAPTER_HINT = re.compile(
    r'^(第\s*[一二三四五六七八九十百零〇0-9]+\s*章'
    r'|chapter\b|kapitel\b|chapitre\b'
    r'|\d{1,3}[.、．)](?!\d)\s*\S)',
    re.I,
)
# C5-G7（2026-10-31 用户口径）：EPUB nav 默认最多 3 层嵌套。
# 无「编」层：章 → 节(H3) → 小节(H4)；有「编」层：编 → 章 → 节（已是
# 3 层，不再向下加深）。更深的标题仍渲染为正文标题（h5/h6），只是不进 nav。
NAV_MAX_DEPTH = 3


def _spine_from_toc(toc_entries: list) -> tuple:
    """从目录条目的用词形状确定 (partition_level, spine_level)。

    目录条目层级是绝对真值（编=L1 章=L2 节=L3…），比按正文标题
    用词猜测稳健——正文切片里可能没有顶层标题（如只切了第一章）。
    无匹配时返回 (None, None)，调用方回退到启发式。
    """
    part_lv = chap_lv = None
    for e in toc_entries or []:
        text = (e.get("text") or "").strip()
        try:
            lv = int(e.get("level", 0))
        except (TypeError, ValueError):
            continue
        if lv <= 0:
            continue
        if _PARTITION_HINT.match(text):
            part_lv = lv if part_lv is None else min(part_lv, lv)
        elif _CHAPTER_HINT.match(text):
            chap_lv = lv if chap_lv is None else min(chap_lv, lv)
    if part_lv is not None and chap_lv is not None and part_lv >= chap_lv:
        part_lv = None  # 层级异常时宁可不分编
    return part_lv, chap_lv

# 页脚注编号（① ② … / 1. / [1] 等开头）
_FN_MARK = re.compile(r'^\s*([①②③④⑤⑥⑦⑧⑨⑩㉞]|\d{1,3}[.、]|\[\d{1,3}\])')
_PAREN_NOTE_MARK = re.compile(r'^[（(]\d{1,3}[)）]')


def _normalize_split_circled_markers(text: str) -> str:
    return text.replace("③4", "㉞")


def _fn_marker_of(text: str) -> str | None:
    """从脚注文本开头提取编号：$^{a}$（MinerU 上标）/ ① / 1. / [1] / a. / a)"""
    t = _normalize_split_circled_markers((text or "").strip())
    m = re.match(r"^\$\^\{(.+?)\}\$", t)
    if m:
        return m.group(1)
    m = _FN_MARK.match(t)
    if m:
        return m.group(1)
    m = re.match(r"^([a-z])[.)]\s", t)
    if m:
        return m.group(1)
    return None


# ── 脚注 binding（<workdir>/footnote_bindings.json，可选数据层） ──────
# 设计口径见 docs/BCA-脚注映射-挂账.md §8。硬约束：
#   - 旧行为不变：无文件/坏文件/坏条目 = 渲染层完全不动作（逐字节不变）；
#   - 渲染层只消费 binding，不猜；一个 marker 只能有一个目标，多 marker 可指
#     同一注文；拿不准的条目丢弃（失败方向=不动作）；
#   - 注文统一在「marker 所在单元」渲染一次（同文件内链接/回链恒成立），
#     原位置抑制；最终没有被任何 marker 认领的注文由恢复步骤兜底渲染，
#     内容绝不丢。
FOOTNOTE_BINDINGS_FILE = "footnote_bindings.json"

_BIND_TEXSUP_RE = re.compile(r"^\$?\^\{([^{}]+)\}\$?$")
_BIND_HTMLSUP_RE = re.compile(r"^<sup>(.*?)</sup>$", re.S)


def _is_int(value) -> bool:
    """真整数（排除 bool）。"""
    return isinstance(value, int) and not isinstance(value, bool)


def _binding_marker_core(marker) -> str:
    """binding marker 外壳归一：$^{①}$ / ^{①} / <sup>①</sup> → ①。"""
    core = (marker or "").strip()
    for _ in range(2):
        match = _BIND_TEXSUP_RE.match(core) or _BIND_HTMLSUP_RE.match(core)
        if not match:
            break
        core = match.group(1).strip()
    return core


def _binding_marker_patterns(marker) -> list:
    """marker → 在转义后 HTML 段里可定位的形式（按优先级）。

    上标形式 <sup>x</sup> 必试；非 ASCII 字母数字（圈码/括号/[1]/† 等）
    才退化裸匹配——ASCII 字母数字只认上标，防误伤正文（同现有规则口径）。
    """
    core = _binding_marker_core(marker)
    if not core:
        return []
    patterns = [f"<sup>{core}</sup>"]
    if not (core[0].isascii() and core[0].isalnum()):
        patterns.append(core)
    return patterns


def load_footnote_bindings(workdir) -> dict | None:
    """读取 <workdir>/footnote_bindings.json（§8.1 schema；可选 artifact）。

    容错口径（失败方向=旧行为）：无文件 → None；坏 JSON/坏结构 → None + warning。
    返回归一化 dict：
      {"version", "bindings": [...], "by_block": {marker_block_id: [binding]},
       "note_ids": [...], "unbound": [...], "notes_unreferenced": [...]}
    渲染层只消费这里；不修改 popo 正文。
    """
    if not workdir:
        return None
    path = Path(workdir) / FOOTNOTE_BINDINGS_FILE
    if not path.is_file():
        return None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        logger.warning(f"  脚注 binding 读取失败（忽略，走旧行为）: {exc}")
        return None
    if not isinstance(raw, dict) or not isinstance(raw.get("bindings"), list):
        logger.warning("  脚注 binding 结构非法（忽略，走旧行为）")
        return None
    grouped = {}
    for item in raw.get("bindings"):
        if not isinstance(item, dict):
            continue
        marker_block_id = item.get("marker_block_id")
        note_block_id = item.get("note_block_id")
        marker = item.get("marker")
        if not _is_int(marker_block_id) or not _is_int(note_block_id):
            continue
        if not isinstance(marker, str) or not marker.strip():
            continue
        core = _binding_marker_core(marker)
        if not core:
            continue
        page = item.get("page")
        grouped.setdefault((marker_block_id, core), []).append({
            "marker_block_id": marker_block_id,
            "page": page if _is_int(page) else None,
            "marker": marker.strip(),
            "marker_core": core,
            "note_block_id": note_block_id,
            "confidence": (item.get("confidence")
                           if isinstance(item.get("confidence"), str) else ""),
            "evidence": (item.get("evidence")
                         if isinstance(item.get("evidence"), dict) else {}),
        })
    bindings = []
    for (marker_block_id, core), items in grouped.items():
        targets = {item["note_block_id"] for item in items}
        if len(targets) > 1:
            # 同块同 marker 指向不同注文 = 歧义：整组不动作（不猜）
            logger.warning(
                f"  脚注 binding 歧义丢弃: block={marker_block_id} "
                f"marker={core!r} targets={sorted(targets)}")
            continue
        bindings.append(items[0])
    by_block = {}
    note_ids = []
    for binding in bindings:
        by_block.setdefault(binding["marker_block_id"], []).append(binding)
        if binding["note_block_id"] not in note_ids:
            note_ids.append(binding["note_block_id"])
    return {
        "version": raw.get("version"),
        "bindings": bindings,
        "by_block": by_block,
        "note_ids": note_ids,
        "unbound": (raw.get("unbound")
                    if isinstance(raw.get("unbound"), list) else []),
        "notes_unreferenced": (
            raw.get("notes_unreferenced")
            if isinstance(raw.get("notes_unreferenced"), list) else []),
        "path": str(path),
    }


def _bbox_norm_key(value):
    """bbox（0..1 或 0..1000）→ 归一化整数四元组键；非法返回 None。"""
    if not isinstance(value, (list, tuple)) or len(value) != 4:
        return None
    try:
        nums = [float(v) for v in value]
    except (TypeError, ValueError):
        return None
    scale = 1000.0 if all(abs(v) <= 1.001 for v in nums) else 1.0
    return tuple(round(v * scale) for v in nums)


def _footnote_render_ranges(structure: dict, body_range=None,
                            front_keep_only: bool = True,
                            back_keep_only: bool = False) -> list:
    """渲染层实际会输出的页范围（binding 预校验用）：前页/正文/后页。"""
    ranges = []
    for key, keep_only in (("front_matter", front_keep_only),
                           ("back_matter", back_keep_only)):
        for item in structure.get(key) or []:
            if not isinstance(item, dict):
                continue
            if item.get("keep") is False or (keep_only and not item.get("keep", False)):
                continue
            try:
                page_start = int(item.get("page_start"))
                page_end = int(item.get("page_end"))
            except (TypeError, ValueError):
                continue
            if page_end >= page_start:
                ranges.append((page_start, page_end))
    if body_range:
        try:
            body_start, body_end = int(body_range[0]), int(body_range[1])
        except (TypeError, ValueError, IndexError):
            body_start = body_end = None
        if body_start is not None and body_end >= body_start:
            ranges.append((body_start, body_end))
    return ranges


def _annotate_popo_ids(pages: dict, popo_blocks: list, structure: dict) -> int:
    """给前后页 content_list 渲染块标内存字段 _popo_id（binding 消费用）。

    匹配口径 = 同页 + 归一化 bbox 完全相同（与 _prefer_popo_page_content 同源），
    页脚注再用归一化文本唯一匹配兜底。只加字段、不改文本/类型/顺序；
    无 binding 时这些字段不会被消费（输出逐字节不变）。
    """
    ranges = _footnote_render_ranges(
        structure, None, front_keep_only=True, back_keep_only=False)
    if not ranges or not popo_blocks:
        return 0

    def _in_ranges(page) -> bool:
        return any(ps <= page <= pe for ps, pe in ranges)

    by_key = {}
    for block in popo_blocks:
        if not isinstance(block, dict):
            continue
        if block.get("type") not in ("text", "title", "page_footnote"):
            continue
        page, block_id = block.get("page"), block.get("id")
        if not _is_int(page) or not _is_int(block_id) or not _in_ranges(page):
            continue
        key = _bbox_norm_key(block.get("bbox"))
        if key is None:
            continue
        by_key.setdefault((page, key), []).append(block_id)

    annotated = 0
    for (page, key), block_ids in by_key.items():
        if len(set(block_ids)) != 1:
            continue   # 同位置多块：歧义不动作
        block_id = block_ids[0]
        for block in pages.get(page, []):
            if not isinstance(block, dict):
                continue
            if block.get("type") not in ("text", "paragraph", "title",
                                          "page_footnote"):
                continue
            if block.get("_popo_id") is not None:
                continue
            if _bbox_norm_key(block.get("bbox")) != key:
                continue
            block["_popo_id"] = block_id
            annotated += 1

    # 页脚注文本唯一匹配兜底（bbox 形态不一致时）
    note_by_page = {}
    for block in popo_blocks:
        if not isinstance(block, dict) or block.get("type") != "page_footnote":
            continue
        page, block_id = block.get("page"), block.get("id")
        if not _is_int(page) or not _is_int(block_id) or not _in_ranges(page):
            continue
        key = _normalize(block.get("content") or "")
        if key:
            note_by_page.setdefault((page, key), []).append(block_id)
    for (page, key), block_ids in note_by_page.items():
        if len(set(block_ids)) != 1:
            continue
        block_id = block_ids[0]
        for block in pages.get(page, []):
            if not isinstance(block, dict):
                continue
            if (block.get("type") != "page_footnote"
                    or block.get("_popo_id") is not None):
                continue
            if _normalize(block.get("text") or "") != key:
                continue
            block["_popo_id"] = block_id
            annotated += 1
    return annotated


def _prepare_footnote_bindings(bindings, popo_blocks, translations=None,
                               renderable_block_ids=None,
                               page_ranges=None) -> dict | None:
    """归一化 binding → 渲染状态（只保留可消费条目；全不可消费返回 None）。

    预校验（失败方向=不动作）：marker 块存在且可渲染、marker 能在原文/译文里
    定位、注文块存在且是 page_footnote、两边页码都在渲染范围内。任何一项不满足
    → 该条 binding 忽略（注文照旧在原位置渲染，不搬、不链接）。
    """
    if not bindings or not bindings.get("bindings"):
        return None
    popo_by_id = {}
    for block in popo_blocks or []:
        if not isinstance(block, dict):
            continue
        block_id = block.get("id")
        if _is_int(block_id) and block_id not in popo_by_id:
            popo_by_id[block_id] = block

    def _page_ok(page) -> bool:
        if page_ranges is None:
            return True
        return any(ps <= page <= pe for ps, pe in page_ranges)

    kept = []
    kept_by_block = {}
    notes = {}
    for binding in bindings["bindings"]:
        marker_block = popo_by_id.get(binding["marker_block_id"])
        if not isinstance(marker_block, dict):
            continue
        if marker_block.get("type") not in (
                "text", "paragraph", "title", "image_caption", "table_caption"):
            continue
        marker_page = marker_block.get("page")
        if not _is_int(marker_page) or not _page_ok(marker_page):
            continue
        if (renderable_block_ids is not None
                and binding["marker_block_id"] not in renderable_block_ids):
            continue
        raw_text = marker_block.get("content") or ""
        if not isinstance(raw_text, str) or not raw_text.strip():
            continue
        patterns = _binding_marker_patterns(binding["marker"])
        candidates = [_convert_latex_sup(raw_text)]
        translated = _translation_of(marker_block, translations)
        if isinstance(translated, str) and translated.strip():
            candidates.append(_convert_latex_sup(translated))
        if not any(pattern in text for text in candidates
                   for pattern in patterns):
            continue
        note_block = popo_by_id.get(binding["note_block_id"])
        if not isinstance(note_block, dict):
            continue
        if note_block.get("type") != "page_footnote":
            continue
        note_text = (note_block.get("content") or "").strip()
        if not isinstance(note_text, str) or not note_text:
            continue
        note_page = note_block.get("page")
        if not _is_int(note_page) or not _page_ok(note_page):
            continue
        note_trans = _translation_of(note_block, translations)
        notes[binding["note_block_id"]] = {
            "block": note_block,
            "page": note_page,
            "marker": _fn_marker_of(note_trans or note_text),
            "text": note_trans or note_text,
        }
        kept_by_block.setdefault(binding["marker_block_id"], []).append(binding)
        kept.append(binding)
    if not kept:
        return None
    return {
        "raw": bindings,
        "bindings": kept,
        "by_block": kept_by_block,
        "notes": notes,
        "deferred_note_ids": set(notes),
        "deferred_texts": {_normalize(note["text"])
                           for note in notes.values()
                           if _normalize(note["text"])},
        "pending": set(notes),
        "note_rec": {},
        "call_seq": 0,
        # binding 模式全局脚注序号：贯穿 front/body/back 的 _render_popo_body/
        # _render_pages_html 共享，保证 EPUB 跨文件 id 与 md [^id] 全局唯一。
        "id_seq": 0,
    }


def _bind_next_call(state) -> int:
    """一次渲染调用（一个 EPUB 文件 / 一个 md 单元组）序号。"""
    state["call_seq"] = int(state.get("call_seq", 0)) + 1
    return state["call_seq"]


def _next_fn_id(state) -> int:
    """binding 模式全局脚注 id 序号（贯穿 front/body/back 与 md 全部单元）。

    跨文件唯一的前提：同一产物只用一个 binding_state；legacy（无 binding）
    state 为 None，不经过这里（旧局部编号逐字节不变）。
    """
    state["id_seq"] = int(state.get("id_seq", 0)) + 1
    return state["id_seq"]


def _strip_note_marker_prefix(text: str, marker) -> str:
    """先规范化已证拆分注号，再剥注文自带编号，避免与回链编号重复。"""
    text = _normalize_split_circled_markers(text)
    if marker:
        for prefix in (f'$^{{{marker}}}$', marker):
            if text.startswith(prefix):
                return text[len(prefix):].lstrip(" .、．")
    return text


def _bound_note_item_html(fn: dict, convert) -> str:
    """binding 注文条目：id + 每个 marker 一条回链 + 注文正文（渲染一次）。"""
    text = _strip_note_marker_prefix(fn.get("text") or "", fn.get("marker"))
    back_items = []
    seen_labels = set()
    for ref_id, label in fn.get("backlinks") or []:
        label = label or "※"
        if label in seen_labels:
            back_items.append(
                f'<a href="#{_escape_attr(ref_id)}" class="backlink" '
                f'aria-label="返回引用位置{_escape_attr(label)}"></a>')
        else:
            back_items.append(
                f'<a href="#{_escape_attr(ref_id)}">{_escape_attr(label)}</a> ')
            seen_labels.add(label)
    back = "".join(back_items)
    return (f'<p class="footnote" id="fn_{fn["id"]}">{back}'
            f'{_mathmlify(convert(text))}</p>')


def _orphan_bound_notes_html(note_ids, notes: dict, convert) -> str:
    """未被 marker 认领的绑定注文兜底：无 id/无链接（内容不丢、不造悬空）。"""
    items = []
    for note_id in note_ids:
        note = notes.get(note_id)
        if not isinstance(note, dict):
            continue
        text = _strip_note_marker_prefix(note.get("text") or "",
                                         note.get("marker"))
        marker = note.get("marker")
        prefix = f'<sup>{_escape_attr(marker)}</sup> ' if marker else "※ "
        items.append(f'<p class="footnote">{prefix}'
                     f'{_mathmlify(convert(text))}</p>')
    if not items:
        return ""
    return '<aside class="footnotes"><hr/>' + "".join(items) + "</aside>"


def _append_binding_recovery_notes(spine: list, state: dict,
                                   chinese_punct: bool) -> int:
    """最终未被任何 marker 认领的绑定注文 → 兜底渲染到最后一个内容页。

    只在前/后/正文页全部渲染完后调用；无 pending 则零动作。没有 marker 可
    回链，故不写 id、不造链接（失败方向=不造悬空引用，内容绝不丢）。
    """
    pending = sorted(note_id for note_id in state.get("pending") or []
                     if _is_int(note_id))
    if not pending:
        return 0

    def convert(text: str) -> str:
        text = _convert_latex_sup(text)
        if chinese_punct:
            text = _convert_punctuation(text)
        return text

    aside = _orphan_bound_notes_html(pending, state.get("notes") or {},
                                     convert)
    if not aside:
        return 0
    for item in reversed(spine):
        content = getattr(item, "content", None)
        if content is None:
            continue
        item.content = content + "\n" + aside
        if "<math" in aside and "mathml" not in getattr(item, "properties", []):
            try:
                item.properties.append("mathml")
            except AttributeError:
                pass
        return len(pending)
    logger.warning(f"  脚注 binding: {len(pending)} 条注文无内容页可兜底")
    return 0


# 英文 → 中文标点映射（用于中文书籍）
_PUNCT_MAP = str.maketrans({
    ',': '，',
    ':': '：',
    ';': '；',
    '!': '！',
    '?': '？',
    '(': '（',
    ')': '）',
})


def _normalize(text: str) -> str:
    """去除所有空白字符，用于标题文本比对"""
    return re.sub(r'[\s\u3000]+', '', text).strip()


# 裸上标（MinerU 文本里的 ^{26}/^{①} 等，无 $ 定界）：白名单才转，宁可不转。
# 白名单：1-3 位数字、单字母、圈码（①-⑳/㉑-㉟）、*、†、‡（与 exam prop_checks 同口径）。
_BARE_SUP = re.compile(r"\^\{(\d{1,3}|[A-Za-z]|[①-⑳㉑-㉟*†‡])\}")


def _convert_latex_sup(text: str) -> str:
    """将 MinerU 的 LaTeX 上标转为 HTML <sup>。

    1) $^{①}$ 形式（_LATEX_SUP）：原逻辑不变；
    2) 裸 ^{26}/^{①}/^{a} 白名单形式：按 $…$ 数学区切分，仅在数学区外转换；
       数学区、非白名单（^{i\pi}/^{2n+1} 等）、转义 $ 与真 $ 混排切分存疑 → 原样保留。
    失败方向 = 不动作（不认的形式绝不改）。
    """
    text = _normalize_split_circled_markers(text)
    text = _LATEX_SUP.sub(r'<sup>\1</sup>', text)
    if "^" not in text:
        return text
    if "\\$" in text and text.replace("\\$", "").count("$") > 0:
        # 转义 $ 与真数学 $ 混排，切分不可靠 → 不做裸上标转换
        return text
    parts = _MATH_SPAN.split(text)
    for i in range(0, len(parts), 2):
        parts[i] = _BARE_SUP.sub(r'<sup>\1</sup>', parts[i])
    return "".join(parts)


def _display_title(title: str) -> str:
    """标题显示清洗（纯显示层；不改正文、不改锚点键）。

    $^{①}$ → ①；白名单裸 ^{26} → 26；剥 HTML 标签；其余原样。
    nav/<title>/ncx 与 md/tex 标题共用此函数，避免"正文已清洗、标题残留"。
    失败方向 = 原串返回。
    """
    if not isinstance(title, str):
        return title
    try:
        text = _LATEX_SUP.sub(r"\1", title)
        if "^" not in text:
            cleaned = text
        elif "\\$" in text and text.replace("\\$", "").count("$") > 0:
            cleaned = text
        else:
            parts = _MATH_SPAN.split(text)
            for i in range(0, len(parts), 2):
                parts[i] = _BARE_SUP.sub(r"\1", parts[i])
            cleaned = "".join(parts)
        cleaned = re.sub(r"<[^>]+>", "", cleaned).strip()
        return cleaned or title
    except Exception:
        return title


# nav/<title> 显示层数学清洗（C5-G7 后 H4 标题进 nav，math-stress 实测
# gaoshu/qft 目录里裸出 "三、 $\Gamma$ 函数"）。只做显示、不改正文/锚点键。
_NAV_TEX_GREEK = {
    "alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "epsilon": "ε",
    "zeta": "ζ", "eta": "η", "theta": "θ", "iota": "ι", "kappa": "κ",
    "lambda": "λ", "mu": "μ", "nu": "ν", "xi": "ξ", "pi": "π", "rho": "ρ",
    "sigma": "σ", "tau": "τ", "upsilon": "υ", "phi": "φ", "chi": "χ",
    "psi": "ψ", "omega": "ω", "Gamma": "Γ", "Delta": "Δ", "Theta": "Θ",
    "Lambda": "Λ", "Xi": "Ξ", "Pi": "Π", "Sigma": "Σ", "Upsilon": "Υ",
    "Phi": "Φ", "Psi": "Ψ", "Omega": "Ω",
}
_NAV_TEX_SYMBOL = {
    "times": "×", "cdot": "·", "pm": "±", "mp": "∓", "le": "≤", "leq": "≤",
    "ge": "≥", "geq": "≥", "ne": "≠", "neq": "≠", "approx": "≈",
    "equiv": "≡", "infty": "∞", "to": "→", "rightarrow": "→",
    "leftarrow": "←", "Rightarrow": "⇒", "in": "∈", "notin": "∉",
    "subset": "⊂", "cup": "∪", "cap": "∩", "sum": "Σ", "prod": "Π",
    "int": "∫", "partial": "∂", "nabla": "∇", "sqrt": "√", "angle": "∠",
    "circ": "°", "ldots": "…", "dots": "…", "cdots": "⋯", "propto": "∝",
    "perp": "⊥", "parallel": "∥", "hbar": "ħ", "ell": "ℓ",
}


def _nav_math_plain(inner: str) -> str:
    """数学片段（不含 $）→ 纯文本；只求目录可读，失败方向=原样返回。"""
    text = inner
    try:
        text = re.sub(
            r"\\(?:mathrm|mathbf|mathit|mathsf|mathtt|text|operatorname"
            r"|textbf|textit|mbox)\s*\{([^{}]*)\}",
            r"\1", text)
        text = re.sub(r"\\frac\s*\{([^{}]*)\}\s*\{([^{}]*)\}",
                      r"\1/\2", text)
        text = re.sub(r"\\sqrt\s*\{([^{}]*)\}", r"√\1", text)
        text = re.sub(
            r"\\(?:left|right|big|Big|bigg|Bigg|displaystyle|textstyle"
            r"|limits|nolimits)\b", "", text)
        text = re.sub(r"\\[,;:!]|\\quad\b|\\qquad\b", " ", text)
        text = re.sub(
            r"\\([A-Za-z]+)\b",
            lambda m: _NAV_TEX_GREEK.get(m.group(1))
            or _NAV_TEX_SYMBOL.get(m.group(1)) or m.group(1),
            text)
        text = re.sub(r"[\^_]\s*\{([^{}]*)\}", r"\1", text)
        text = re.sub(r"[\^_](\w)", r"\1", text)
        text = text.replace("{", "").replace("}", "")
        text = re.sub(r"\s+", " ", text).strip()
        return text
    except Exception:
        return inner


def _nav_text(title: str) -> str:
    """nav/<title> 显示用标题：剥 HTML 标签 + 数学段降级为纯文本。

    失败方向=原串（绝不因为清洗失败丢标题）。不含数学符号时行为与旧版一致
    （仅剥标签/去首尾空白）。
    """
    if not isinstance(title, str):
        return title
    text = re.sub(r"<[^>]+>", "", title)
    if "$" not in text and "\\" not in text:
        return text.strip() or title
    try:
        text = re.sub(
            r"\$\$(.+?)\$\$|\$([^$\n]+?)\$",
            lambda m: _nav_math_plain(m.group(1) or m.group(2)),
            text, flags=re.DOTALL)
        text = re.sub(r"\s+", " ", text).strip()
        return text or title.strip()
    except Exception:
        return text.strip() or title


def _split_after_footnote(text: str) -> str:
    """脚注标记（①②③）后紧跟编号列表项（如 '2.'）时，分段显示"""
    return _FOOTNOTE_LIST_SPLIT.sub(r'\1</p>\n<p>\2', text)


# 行内/行间公式（标点转换时保护，不把数学里的半角符号转成全角）
_MATH_SPAN = re.compile(r'(\$\$.*?\$\$|\$[^$\n]+\$)', re.DOTALL)
# 公式转换用完整匹配：group(1)=行间 $$..$$, group(2)=行内 $..$
_MATH_FULL = re.compile(r'\$\$(.+?)\$\$|\$([^$\n]+?)\$', re.DOTALL)


# C5-G8：URL/邮箱整体保护（中文标点转换会把 www.xxx.com 的点/括号/问号转全角，
# liuqing 版权页实测 www。newstarpress。com）。失败方向=保护失败也绝不改内容。
_PUNCT_PROTECT_RE = re.compile(
    r"(?:https?://|ftp://|www\.)[^\s，。；！？、（）()\[\]<>\x22']+"
    r"|[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


_PUNCT_DOT_LEADER_RE = re.compile(r"(?<![\d.])\.{2,}[ \t]*\d+[ \t]*$", re.MULTILINE)
_PUNCT_TOC_ACRONYM_COLON_RE = re.compile(
    r"(?<![A-Za-z0-9])[A-Z]{2,}:(?=[ \t]*[^\n]*\.{2,}[ \t]*\d+[ \t]*$)",
    re.MULTILINE)

def _convert_punctuation(text: str) -> str:
    """将英文标点转为中文标点（仅用于含中文的文本，公式段与 URL/邮箱跳过）

    公式段按 _MATH_SPAN 切分保护；URL/邮箱先整体打占位符（U<n>），
    转换后原样还原——否则网址里的 . : ? & 会被转成全角（liuqing 实测）。
    点线目录行中的大写缩写冒号也先打占位符，保留来源形式。
    """
    if not re.search(r'[\u4e00-\u9fff]', text):
        return text
    protected = []

    def _mask(match):
        protected.append(match.group(0))
        return "\x00U{}\x00".format(len(protected) - 1)

    text = _PUNCT_TOC_ACRONYM_COLON_RE.sub(_mask, text)
    text = _PUNCT_DOT_LEADER_RE.sub(_mask, text)
    text = _PUNCT_PROTECT_RE.sub(_mask, text)
    # 按公式段切分：偶数段为普通文本（做转换），奇数段为数学（原样保留）
    parts = _MATH_SPAN.split(text)
    _LATIN_NEIGHBOR = re.compile(r"[(),:;!?]|(?<!\d)\.(?!\d)")

    for _i in range(0, len(parts), 2):
        seg = parts[_i]

        def _repl(m, seg=seg):
            ch = m.group(0)
            left = seg[m.start() - 1] if m.start() > 0 else ""
            right = seg[m.end()] if m.end() < len(seg) else ""
            # 拉丁上下文保护（用户验收 F1）：英文人名/缩写里的点不能变中文句号，
            # 如 Robert H. Jacobs / U.S. / e.g.；数字小数点也已由正则排除。
            # 失败方向=不转换（保留 ASCII 标点，不制造内容损伤）。
            if ch != ".":
                # 非句号标点维持旧口径（全角化）；只有句号需要拉丁上下文保护
                return _PUNCT_MAP.get(ord(ch), ch)
            if ch == ".":
                prev = seg[m.start() - 2] if m.start() >= 2 else ""
                # 拉丁上下文保护（用户验收 2026-11-04）：
                # 1) 常见缩写白名单（St./Mrs./Dr./etc./vs.…）；
                # 2) 点后紧跟 ASCII 字母（U.S. / e.g. / H.Jacobs）；
                # 3) 点后空格 + 大写字母（H. St. / L. B. Moss / A. Smith）；
                # 4) 单个大写首字母后接空格/结尾且前面不是字母数字（U. S. 的第二个点）；
                # 5) 缩写中间的第二个点（e.g. 的第二个点）。
                # 希腊/西里尔字母及罗马数字后的缩写／分类号点也保留。
                _ABBREV = {"st", "mrs", "mr", "dr", "ms", "prof", "inc",
                           "ltd", "co", "corp", "etc", "vs", "cf", "no",
                           "pp", "vol", "ch", "fig", "ed", "eds", "jr",
                           "sr", "hon", "rev", "gen", "col", "lt", "sgt",
                           "capt", "dept", "univ", "assn"}
                if right and right.isascii() and right.isalpha():
                    return ch
                if prev == ".":
                    return ch
                if ("\u0370" <= left <= "\u03ff" or "\u1f00" <= left <= "\u1fff"
                        or "\u0400" <= left <= "\u052f" or "\u2160" <= left <= "\u2188"):
                    return ch
                if left and left.isascii() and left.isalpha():
                    k0 = m.start()
                    while k0 > 0 and seg[k0 - 1].isascii() and seg[k0 - 1].isalpha():
                        k0 -= 1
                    word = seg[k0:m.start()].lower()
                    if word in _ABBREV or re.fullmatch(r"[ivxlcdm]+", word, re.I):
                        return ch
                    k = m.end()
                    while k < len(seg) and seg[k] == " ":
                        k += 1
                    nxt = seg[k] if k < len(seg) else ""
                    if nxt and nxt.isascii() and nxt.isupper():
                        return ch
                    if (left.isupper() and len(word) == 1
                            and (m.end() == len(seg) or seg[m.end()] == " ")
                            and (k0 == 0 or not (seg[k0 - 1].isascii() and seg[k0 - 1].isalnum()))):
                        return ch
                return "。"
            return _PUNCT_MAP.get(ord(ch), ch)

        parts[_i] = _LATIN_NEIGHBOR.sub(_repl, seg)
    result = ''.join(parts)
    for index, piece in enumerate(protected):
        result = result.replace("\x00U{}\x00".format(index), piece)
    return result


def _escape_attr(s: str) -> str:
    return (s.replace("&", "&amp;").replace("<", "&lt;")
             .replace(">", "&gt;").replace('"', "&quot;"))


_IMG_SIZE_CACHE: dict = {}


def _img_size_attr(images_dir: str, img_name: str) -> str:
    """读图片物理像素尺寸，返回 ' width="W" height="H"'（读不到返空串）。

    阅读器按物理尺寸预排图片占位，缺了会滚动塌陷；失败方向 = 不写属性
    （铁律 0：宁可不做，也不错做）。按 目录/文件名 缓存，全书图只读一次。
    """
    if not images_dir or not img_name:
        return ""
    key = os.path.join(images_dir, img_name)
    if key not in _IMG_SIZE_CACHE:
        try:
            from PIL import Image
            with Image.open(key) as im:
                _IMG_SIZE_CACHE[key] = im.size
        except Exception:
            _IMG_SIZE_CACHE[key] = (0, 0)
    w, h = _IMG_SIZE_CACHE[key]
    return f' width="{w}" height="{h}"' if w and h else ""

# ── 阶段1 图片资产：popo 块 asset 解析与资产收集 ────────────────
#
# 背景（2026-10-31 阶段1）：Stage1 会丢整页图/插图（izuno p2 肖像），复杂表格
# 无法可靠还原时由 bca.table_fallback_mark 裁图兜底。两类资产都在 popo 块上：
# - image 块：block["asset"]（相对 workdir 的 posix 路径，如 assets/x.png）；
# - table 块：block["render_as_image"] = {asset, pages, block_ids,
#   primary_block_id, ...}（见 bca/image_asset_tools.py）。
# 渲染层做窄守卫：只认 workdir 内相对路径（禁绝对路径/.. 逃逸/非文件），
# 失败方向=不渲染该资产（绝不把任意文件塞进交付产物），不阻塞整书渲染。

def _is_int_value(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _popo_asset_path(ref, workdir: str) -> str:
    """popo 块/标记里的 asset -> workdir 内绝对路径；不可用返回空串。"""
    if not workdir or not isinstance(ref, dict):
        return ""
    asset = ref.get("asset")
    if not isinstance(asset, str) or not asset.strip():
        return ""
    raw = asset.strip().replace("\\", "/")
    if os.path.isabs(raw) or Path(raw).is_absolute():
        return ""
    if any(part == ".." for part in Path(raw).parts):
        return ""
    try:
        root = Path(workdir).resolve()
        path = (root / raw).resolve()
        path.relative_to(root)
    except (OSError, ValueError):
        return ""
    return str(path) if path.is_file() else ""


def _collect_popo_assets(popo_blocks: list, workdir: str) -> list:
    """收集 popo 块引用的图片资产 -> [(文件名, 绝对路径)]（去重保序）。

    覆盖 image 块的 asset + 表格兜底 render_as_image.asset。EPUB 渲染时与
    Stage1 的 images 一起注册进 book；md/tex 由 stage3_export._copy_images
    复制到产物 images/。失败方向=跳过（不阻塞渲染）。
    """
    seen = set()
    out = []
    for block in popo_blocks or []:
        if not isinstance(block, dict):
            continue
        refs = []
        if block.get("type") == "image":
            refs.append(block)
        mark = block.get("render_as_image")
        if isinstance(mark, dict):
            refs.append(mark)
        for ref in refs:
            path = _popo_asset_path(ref, workdir)
            if not path:
                continue
            name = Path(path).name
            if name in seen:
                continue
            seen.add(name)
            out.append((name, path))
    return out


def _visual_bbox_y(block):
    """块的 bbox y0 -> 0..1000 标尺（兼容 0..1 / 0..1000 两种来源）。"""
    if not isinstance(block, dict):
        return None
    bbox = block.get("bbox")
    if not isinstance(bbox, (list, tuple)) or len(bbox) != 4:
        return None
    try:
        nums = [float(value) for value in bbox]
    except (TypeError, ValueError):
        return None
    scale = 1000.0 if all(abs(value) <= 1.001 for value in nums) else 1.0
    return nums[1] * scale


def _insert_visual_block(pages: dict, page: int, new_block: dict) -> None:
    """把 popo-only 视觉块按 bbox y0 插进该页渲染序列。

    只插入、不重排既有块；同页已有同 _bca_visual 标记 -> 跳过（防重复调用
    重复插入）。bbox 缺失/非法 -> 追加到页末（不猜位置，失败方向=不动作）。
    """
    blocks = pages.setdefault(page, [])
    marker = new_block.get("_bca_visual")
    if marker and any(isinstance(block, dict)
                      and block.get("_bca_visual") == marker
                      for block in blocks):
        return
    new_y = _visual_bbox_y(new_block)
    if new_y is None:
        blocks.append(new_block)
        return
    for index, block in enumerate(blocks):
        y = _visual_bbox_y(block)
        if y is not None and y > new_y:
            blocks.insert(index, new_block)
            return
    blocks.append(new_block)


# C5-G7/task-26（M1 窄修）：前/后页"整页图"过滤阈值。
# 判定：popo 同页存在可渲染的 image 块（asset 可解析）且 bbox 归一化面积
# ≥ FULL_PAGE_IMAGE_COVER（覆盖页面 ≥90%）→ 该页优先 popo-only 内容，
# content_list 同页 text/image/title/table 项中与整页图 bbox 覆盖比例
# ≥ FULL_PAGE_ITEM_OVERLAP 的视为重复/碎片（如圣殿 P4/P5 OCR 标题、P5 局部图碎片）。
# 失败方向=不动作：无 asset/bbox 非法/覆盖不足 -> 该页完全保持旧行为。
_FULL_PAGE_IMAGE_COVER = 0.90
_FULL_PAGE_ITEM_OVERLAP = 0.5
_FULL_PAGE_FILTER_TYPES = ("text", "paragraph", "title", "image", "table")


def _norm_page_bbox(value):
    """bbox（0..1 或 0..1000 两种来源）-> 归一化 0..1 四元组；非法返回 None。"""
    if not isinstance(value, (list, tuple)) or len(value) != 4:
        return None
    try:
        nums = [float(v) for v in value]
    except (TypeError, ValueError):
        return None
    if not all(math.isfinite(v) for v in nums):
        return None
    # 0..1 输入 -> 已是归一化；0..1000 输入 -> 除以 1000
    scale = 1.0 if all(abs(v) <= 1.001 for v in nums) else 1000.0
    vals = [v / scale for v in nums]
    if vals[2] <= vals[0] or vals[3] <= vals[1]:
        return None
    return vals


def _bbox_covered_ratio(inner, outer):
    """inner bbox 被 outer bbox 覆盖的面积比例（0..1）。"""
    x0 = max(inner[0], outer[0])
    y0 = max(inner[1], outer[1])
    x1 = min(inner[2], outer[2])
    y1 = min(inner[3], outer[3])
    if x1 <= x0 or y1 <= y0:
        return 0.0
    inter = (x1 - x0) * (y1 - y0)
    area = (inner[2] - inner[0]) * (inner[3] - inner[1])
    return inter / area if area > 0 else 0.0


def _norm_bbox_key(value):
    """bbox -> 0..1000 整数四元组（同源 bbox 对齐用）；非法返回 None。"""
    bbox = _norm_page_bbox(value)
    if bbox is None:
        return None
    return tuple(int(round(v * 1000)) for v in bbox)


def _full_page_popo_image_bboxes(popo_blocks, ranges, workdir):
    """page -> [整页 image 块归一化 bbox]（仅 type=image 且 asset 可渲染的块）。

    整页判据：bbox 面积 ≥ _FULL_PAGE_IMAGE_COVER。失败方向=不动作：
    workdir 为空、asset 不可用、bbox 非法 -> 该块不计入（页面保持旧行为）。
    """
    if not workdir or not popo_blocks:
        return {}
    out = {}
    for block in popo_blocks:
        if not isinstance(block, dict) or block.get("type") != "image":
            continue
        page = block.get("page")
        if not _is_int_value(page):
            continue
        if not any(start <= page <= end for start, end in ranges):
            continue
        bbox = _norm_page_bbox(block.get("bbox"))
        if bbox is None:
            continue
        if (bbox[2] - bbox[0]) * (bbox[3] - bbox[1]) < _FULL_PAGE_IMAGE_COVER:
            continue
        if not _popo_asset_path(block, workdir):
            continue
        out.setdefault(page, []).append(bbox)
    return out


def _filter_full_page_content_list(pages, popo_blocks, ranges, workdir):
    """前/后页含整页 popo image 时，过滤 content_list 同页重复项。

    M1 修复（task-26）：前/后页 EPUB 渲染走 Stage1 content_list，而 popo 已注入
    整页 image 资产（如圣殿 P4/P5 艺术扉页）时，content_list 同页的 OCR 标题文字/
    局部图碎片会与整页图重复。这里对被整页图覆盖的 content_list text/image 项做
    过滤，并把 popo 同页、落在整页图 bbox 之外的真实 text/title 块补回（保持内容
    不丢）。失败方向=不动作：无整页图/asset 不可用/bbox 非法 -> 该页不变。

    Returns:
        (filtered_count, added_text_count)
    """
    full = _full_page_popo_image_bboxes(popo_blocks, ranges, workdir)
    if not full:
        return 0, 0

    filtered = 0
    added = 0
    for page, bboxes in full.items():
        items = pages.setdefault(page, [])
        kept = []
        for item in items:
            if not isinstance(item, dict):
                kept.append(item)
                continue
            if item.get("type") not in _FULL_PAGE_FILTER_TYPES:
                kept.append(item)      # 页脚注/页眉等不参与过滤（内容不丢）
                continue
            bbox = _norm_page_bbox(item.get("bbox"))
            if bbox is None:
                kept.append(item)      # bbox 不可判 -> 保持（失败方向=不动作）
                continue
            covered = max(_bbox_covered_ratio(bbox, fb) for fb in bboxes)
            if covered >= _FULL_PAGE_ITEM_OVERLAP:
                filtered += 1
                continue
            kept.append(item)
        pages[page] = kept
        existing_keys = {_norm_bbox_key(item.get("bbox"))
                         for item in kept if isinstance(item, dict)}
        # 补回 popo 同页、整页图 bbox 之外的真实文字（通常为空页/边角说明）
        for block in popo_blocks:
            if not isinstance(block, dict):
                continue
            if block.get("type") not in ("text", "title"):
                continue
            if block.get("page") != page:
                continue
            content = block.get("content")
            if not isinstance(content, str) or not content.strip():
                continue
            bbox = _norm_page_bbox(block.get("bbox"))
            if bbox is None:
                continue
            covered = max(_bbox_covered_ratio(bbox, fb) for fb in bboxes)
            if covered >= _FULL_PAGE_ITEM_OVERLAP:
                continue               # 图内文字：由整页图承载，不再重复
            key = _norm_bbox_key(block.get("bbox"))
            if key is not None and key in existing_keys:
                continue               # content_list 已有同 bbox 项（不重复）
            level = block.get("level")
            new_block = {
                "type": "title" if block.get("type") == "title" else "text",
                "text": content,
                "bbox": list(block.get("bbox")),
                "page_idx": page - 1,
                "_idx": "",
                "source_id": block.get("source_id", ""),
                "_popo_id": block.get("id"),
                "_bca_page_text": "popo:{}".format(block.get("id")),
            }
            if new_block["type"] == "title":
                new_block["text_level"] = level if _is_int_value(level) else 1
            _insert_visual_block(pages, page, new_block)
            if key is not None:
                existing_keys.add(key)
            added += 1
    return filtered, added


def _merge_popo_insert_text_blocks(pages, popo_blocks, ranges):
    """仅按 bca_insert_text 保存的 before_id/after_id 关系补入前后页。"""
    def _in_ranges(page):
        return any(start <= page <= end for start, end in ranges)

    blocks_by_id = {}
    for block in popo_blocks:
        if not isinstance(block, dict) or not _is_int_value(block.get("id")):
            continue
        source_id = block.get("source_id")
        if not isinstance(source_id, str):
            continue
        source_index = source_id.rsplit(":", 1)[-1]
        if not source_index.isdigit():
            continue
        blocks_by_id.setdefault(block["id"], []).append(
            (block.get("page"), source_index))

    candidates = {}
    for block in popo_blocks:
        if not isinstance(block, dict):
            continue
        if block.get("type") != "text" or block.get("source_label") != "bca_insert_text":
            continue
        if block.get("bbox") is not None:
            continue
        page = block.get("page")
        if not _is_int_value(page) or not _in_ranges(page):
            continue
        content = block.get("content")
        if not isinstance(content, str) or not content.strip():
            continue
        source_id = block.get("source_id")
        if not isinstance(source_id, str) or not source_id.strip():
            continue
        relation = block.get("_bca_insert_anchor")
        if not isinstance(relation, dict):
            continue
        direction = relation.get("direction")
        anchor_id = relation.get("anchor_id")
        if direction not in ("before", "after") or not _is_int_value(anchor_id):
            continue
        candidates.setdefault((page, source_id), []).append(
            (block, content, direction, anchor_id))

    added = 0
    for (page, source_id), items in candidates.items():
        if len(items) != 1:
            continue
        _, content, direction, anchor_id = items[0]
        anchors = blocks_by_id.get(anchor_id) or []
        if len(anchors) != 1 or anchors[0][0] != page:
            continue
        source_index = anchors[0][1]
        blocks = pages.get(page)
        if not isinstance(blocks, list):
            continue
        if any(isinstance(item, dict) and str(item.get("source_id") or "") == source_id
               for item in blocks):
            continue
        positions = [
            index for index, item in enumerate(blocks)
            if isinstance(item, dict) and str(item.get("_idx") or "") == source_index
        ]
        if len(positions) != 1:
            continue
        position = positions[0] + (direction == "after")
        blocks.insert(position, {
            "type": "text", "text": content, "bbox": None,
            "page_idx": page - 1, "_idx": source_id, "source_id": source_id,
        })
        added += 1
    return added


def _merge_popo_visual_blocks(pages, popo_blocks, ranges, workdir: str) -> int:
    """前页/后页渲染补入 popo-only 视觉块（image 块 / 表格图片兜底）。

    前/后页 EPUB 渲染走 Stage1 content_list（pages），而 BCA 阶段1 注入的
    image 块与表格兜底标记只存在于 popo_blocks（Stage1 里根本没有这些块）。
    这里按页范围把它们补进 pages 渲染序列：caption 一并带上，bbox 定序。
    失败方向=不动作：asset 不可用 / bbox 非法 / 页不在范围 -> 跳过该块。
    """
    if not workdir or not popo_blocks:
        return 0

    def _in_ranges(page):
        return any(start <= page <= end for start, end in ranges)

    captions = {}
    for block in popo_blocks:
        if not isinstance(block, dict):
            continue
        if block.get("type") not in ("image_caption", "table_caption"):
            continue
        target = block.get("image", -1)
        text = block.get("content")
        text = text.strip() if isinstance(text, str) else ""
        if not _is_int_value(target) or not text:
            continue
        captions.setdefault(target, []).append(text)

    added = 0
    for block in popo_blocks:
        if not isinstance(block, dict):
            continue
        btype = block.get("type")
        if btype not in ("image", "table"):
            continue
        page = block.get("page")
        if not _is_int_value(page) or not _in_ranges(page):
            continue
        bbox = block.get("bbox")
        if not isinstance(bbox, (list, tuple)) or len(bbox) != 4:
            continue
        block_id = block.get("id")
        if btype == "image":
            asset_path = _popo_asset_path(block, workdir)
            if not asset_path:
                continue
            new_block = {
                "type": "image",
                "asset": block.get("asset"),
                "bbox": list(bbox),
                "page_idx": page - 1,
                "_idx": "",
                "source_id": block.get("source_id", ""),
                "image_caption": list(captions.get(block_id, [])),
                "_bca_visual": "image:{}".format(block_id),
            }
        else:
            mark = block.get("render_as_image")
            if not isinstance(mark, dict) or mark.get("source") != "pdf_crop":
                continue
            if mark.get("primary_block_id") not in (None, block_id):
                continue
            if not _popo_asset_path(mark, workdir):
                continue
            new_block = {
                "type": "table",
                "render_as_image": mark,
                "bbox": list(bbox),
                "page_idx": page - 1,
                "_idx": "",
                "source_id": block.get("source_id", ""),
                "table_caption": list(captions.get(block_id, [])),
                "_bca_visual": "table:{}".format(block_id),
            }
        _insert_visual_block(pages, page, new_block)
        added += 1
    return added


_LATEX_TYPO_RE = re.compile(r"\\qqud\b")
_SINGLE_ARG_CMD_RE = re.compile(
    r"\\(?!(?:dot|ddot)s\b)"
    r"(slashed|bar|hat|tilde|vec|dot|ddot|breve|check|acute|grave)([a-zA-Z])")
_SUB_PRIME_SWAP_RE = re.compile(r"_'(.)'")
_TRAILING_LONE_BS_RE = re.compile(r"(?<!\\)\\$")
_LR_SPACING_RE = re.compile(r"\\(left|right)\\[,;: ]")


def _sanitize_latex(latex: str) -> str:
    """模型 LaTeX 常见笔误的窄守卫清洗（只修确定的形态，其余原样）：
    - \qqud → \qquad（编号间距命令笔误，QFT eq.3.47 实测裸源码泄漏）；
    - 单参数命令粘连字母补花括号：\slashedp → \slashed{p}（\hbar 等固有
      命令不受影响；\dots/\ddots 是完整省略号命令，不按 \dot/\ddot+s 误拆）；
    - 下标/撇号序颠倒：\Phi_'+'(a) → \Phi_+'(a)（教材 Φ'₊(a) 写法，
      高数 p253 实测）；
    - 剥行尾孤反斜杠（模型把闭合 $ 写成 \\$ 残留尾 \\，高数 (7-11)
      实测级联炸后续 \\[ \\]）；
    - \\left/\\right 后跟间距命令 → 空定界符 \\left./\\right.
      （'\\right\\,' 非法定界符，新高数实测）。"""
    latex = _LATEX_TYPO_RE.sub(r"\\qquad", latex)
    latex = _SINGLE_ARG_CMD_RE.sub(lambda m: f"\\{m.group(1)}{{{m.group(2)}}}", latex)
    latex = _SUB_PRIME_SWAP_RE.sub(r"_\1'", latex)
    latex = _LR_SPACING_RE.sub(r"\\\1.", latex)
    return _TRAILING_LONE_BS_RE.sub("", latex.rstrip())


def _strip_alignment_amp(latex: str) -> str:
    """剥除 LaTeX 对齐标记 &（aligned/eqnarray 的对位符），保留字面 \&。

    task-10（math-stress 压测，高数 popo id2521 p138 实证）：旧版把 & 直接替换成
    空串，'\quad&x<0' 会粘连成 '\quadx<0'（未定义命令，xelatex 报错且 EPUB
    alttext/MathML、md、tex 三格式同损）。改为替换为**空格**：既去掉对位符语义，
    又不制造命令粘连（失败方向：只多一个空格，不会吃字符）。
    '\\&'（换行+对位）的 & 仍保护为字面 \&，不参与替换。"""
    latex = re.sub(r"(?<!\\)\\&", "\x00AMP\x00", latex)
    latex = latex.replace("&", " ")
    return latex.replace("\x00AMP\x00", "\\&")


_CS_NONASCII_RE = re.compile(r"\\(?=[^\x00-\x7f])")
_GREEK_GLUE_RE = re.compile(
    r"\\(alpha|beta|gamma|delta|varepsilon|epsilon|zeta|eta|theta|vartheta|iota|"
    r"kappa|lambda|mu|nu|xi|pi|rho|varrho|sigma|varsigma|tau|upsilon|phi|varphi|"
    r"chi|psi|omega|Gamma|Delta|Theta|Lambda|Xi|Pi|Sigma|Upsilon|Phi|Psi|Omega)"
    r"(?=[a-zA-Z])")


def _sanitize_math_input(latex: str) -> str:
    """mathmlify 入料清洗：先反转义 HTML 实体（&#x27;→'、&gt;→>——上游 HTML
    传输的工件；必须在剥 & 之前做，否则实体残骸 #x27;/gt; 混进 alttext 与
    MathML——高数导数公式表实测），再剥反斜杠粘连 CJK 的笔误（\\、→、），
    以及希腊命令粘连字母补空格（\\lambdax→\\lambda x）。"""
    import html as _h
    latex = _h.unescape(latex)
    latex = _CS_NONASCII_RE.sub("", latex)
    return _GREEK_GLUE_RE.sub(r"\\\1 ", latex)


def _latex_to_mathml(latex: str, display: bool) -> str:
    """LaTeX → MathML（失败返回 None）。"""
    try:
        from latex2mathml.converter import convert as _l2m
        # 笔误清洗 + 对齐 & 剥除（病例 034 追记：QFT 亲读判定）→ 再转换
        latex = _strip_alignment_amp(_sanitize_latex(latex))
        mathml = _l2m(latex)
        # 注入源码备份（阅读器不支持 MathML 时的兜底文本）与显示模式。
        # 注意 latex2mathml 自带 display="inline"（标签尾部），必须替换值而
        # 不是另插一份——双 display 属性会在 ebooklib 序列化后胜出 inline，
        # promote 升格全被抵消（病例 016）。
        mode = "block" if display else "inline"
        if 'display="' in mathml:
            mathml = re.sub(r'display="[^"]*"', f'display="{mode}"', mathml, count=1)
        mathml = mathml.replace(
            "<math ",
            f'<math alttext="{_escape_attr(latex)}" ',
            1,
        )
        # 同步落 LaTeX 源码 annotation（EPUB3 MathML 标准语义节点）：阅读器
        # 复制公式时可取回可编辑源码，alttext 只是纯文本兜底属性。
        ann = latex.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        mathml = mathml.replace(
            "</math>",
            f'<annotation encoding="application/x-tex">{ann}</annotation></math>',
            1,
        )
        return mathml
    except Exception:
        return None


def _mathmlify(html_text: str) -> str:
    """把文本中的 $…$ / $$…$$ 公式替换为 MathML；失败的保留 LaTeX 源码。

    EPUB 3 官方数学方案（calibre/Apple Books/Thorium 支持）；
    alttext 带 LaTeX 源码兜底，latex2mathml 转不动的表达式退化为 <code>。
    """
    def repl(m):
        latex = (m.group(1) or m.group(2) or "").strip()
        display = m.group(1) is not None
        if not latex:
            return m.group(0)
        # Two currency amounts can look like one $...$ formula. Only keep the
        # literal when a leading amount has prose and the closing $ starts a
        # second amount or an explicit note marker; ambiguous numeric math stays.
        guard_text = _html.unescape(latex)
        currency_prose = (re.match(r"\d[\d,.]*\s", guard_text)
                          and re.search(r"\b[A-Za-z]{2,}\b", guard_text)
                          and not re.search(r"[\\{}_^=+*/<>&]", guard_text))
        currency_codes = (re.search(r"(?:HK|NT|US|CA|AU|NZ|SG)$", html_text[:m.start()])
                          and re.fullmatch(r"\d[\d,.]*\s*(?:[/,;]\s*)?(?:HK|NT|US|CA|AU|NZ|SG)", latex))
        following = html_text[m.end():]
        following_note = html_text[m.end() - 1:]
        if (not display and (currency_prose or currency_codes)
                and (re.match(r"\d", following)
                     or re.match(r"\$\^\{\d{1,3}\}\$", following_note))):
            return m.group(0)
        mathml = _latex_to_mathml(_sanitize_math_input(latex), display)
        if mathml is not None:
            return mathml
        return f'<code class="latex">{_escape_attr(latex)}</code>'

    return _MATH_FULL.sub(repl, html_text)


# 显示型公式被解析引擎以单 $ 定界输出的识别（升格为 block 的判定）：
# 整段唯一数学区 + LaTeX 含显示结构命令 + 前后仅标点/编号。
# 高等数学 2026-08 实测：840 处例题/推导公式因此被标 inline，贴左带
# 首行缩进、行内字号——用户观感即"公式不居中"。
_DISPLAY_CMD_RE = re.compile(r"\\(?:frac|dfrac|sum|int|iint|prod|lim|sqrt|left|right|begin|overline|underbrace|operatorname)")
# 编号字符集：标点 + 数字 + 圈号编号（①-⑳ ㈠-㈩）
_PUNCT_NUM_RE = re.compile(r"[，。、;；:：,.\s（）()\[\]0-9-①-⑳㈠-㈩]+")
_P_LONE_MATH_RE = re.compile(
    r'<p>(?P<pre>[^<$]{0,12})'
    r'(?P<math><math[^>]*display="inline"[^>]*>(?:(?!</p>).)*?</math>)'
    r'(?P<post>[^<]{0,12})</p>',
    re.S,
)
# pre 允许短叙述前缀（"解"/"证"/"双曲正弦"/"例1设"）：剥掉标点数字编号后
# 剩余 ≤4 字即视为"整段公式"——post 仍严格要求无叙述字，行文行内公式
# （"…公式 的函数/成立/满足"）一律被 post 挡住，不会误升。
_LONE_PRE_MAX_CHARS = 4


def promote_lone_display_math(html: str) -> str:
    """段落级后处理：独占段落的行内显示公式升格为 display="block"。

    只动"前后无实义文字"的整段公式（行内引用如 "$x$，即 …" 的段落不会命中：
    其 post 含叙述字词）。pre 允许 ≤4 字短叙述前缀（解/证/双曲正弦/例1设，
    病例 016：高数附录 74 处此类公式贴左）。幂等：display 已是 block 的不匹配。"""

    def repl(m: re.Match) -> str:
        pre, math_el, post = m.group("pre"), m.group("math"), m.group("post")
        alt = re.search(r'alttext="([^"]+)"', math_el)
        latex = alt.group(1) if alt else ""
        if not (_DISPLAY_CMD_RE.search(latex) and len(latex) > 25):
            return m.group(0)
        if len(_PUNCT_NUM_RE.sub("", pre)) > _LONE_PRE_MAX_CHARS:
            return m.group(0)
        if _PUNCT_NUM_RE.sub("", post):
            return m.group(0)
        promoted = math_el.replace('display="inline"', 'display="block"')
        return f"<p>{pre}{promoted}{post}</p>"

    return _P_LONE_MATH_RE.sub(repl, html)


# ── 段落合并（病例 018：信号制重写） ────────────────────────────
#
# 合并条件 = (p1 非句末标点收尾 OR p2 小写字母起首 OR p2 极短碎片)
#            AND NOT 公式例外（p1/p2 任一为零叙述字的孤公式段）
#            AND NOT 既有护栏（p1 脚注标记结尾 / p2 编号开头短段 / 疑似标题）
#            AND NOT 短段碎片闸（p1 <10 可见字且不以延续标点收尾）
# 拼接口径同 _dehyphen_join：英文断词去连字符、英-英补空格、中文直拼。

# 单段连续合并次数上限：诗歌/信件/目录等无标点短行排的防过度合并兜底
# （自然跨页断段链长 2-3，《必须保卫社会》实测 265 对几乎全为 2 段链）
_MERGE_CHAIN_MAX = 6
# p2 小写字母起首（允许前导开引号/开括号）——英文跨页续行强信号
_LOWER_START = re.compile(r'^[「"\'(\[“‘]*[a-z]')
# 短段允许的延续收尾标点（逗号/冒号/分号/破折/连字符）
_CONT_END = re.compile(r'[,，、:：;；—–-]$')
_TAG_STRIP = re.compile(r'<[^>]+>')


def _visible_text(inner: str) -> str:
    """段内 HTML → 可见文本（合并判定信号用，实体反转义、空白归一）"""
    import html as _h
    return re.sub(r'\s+', ' ', _h.unescape(_TAG_STRIP.sub('', inner))).strip()


def _is_lone_math_para(inner: str) -> bool:
    """孤公式段（display 公式块形态）：剥掉公式元素后只剩标点/数字/编号。

    合并点在 promote_lone_display_math 之前，lone 公式可能仍是
    display="inline"，故不认 display 属性、只认"无叙述字"形态
    （口径同 _P_LONE_MATH_RE 的 pre/post 检查，但零容忍叙述字）。
    公式形态全覆盖：MathML、mathmlify 失败退化的 <code class="latex">、
    以及尚未转换的 $$…$$ 裸 LaTeX（防御模拟/测试直喂原文的场景）。
    """
    if '<math' not in inner and '$$' not in inner and 'class="latex"' not in inner:
        return False
    nomath = re.sub(r'<math\b.*?</math>', '', inner, flags=re.DOTALL)
    nomath = re.sub(r'<code class="latex">.*?</code>', '', nomath, flags=re.DOTALL)
    nomath = re.sub(r'\$\$.*?\$\$', '', nomath, flags=re.DOTALL)
    return not _PUNCT_NUM_RE.sub('', _TAG_STRIP.sub('', nomath))


def _is_lower_continuation(t2: str) -> bool:
    """p2 是小写续行碎片：小写字母起首且不含连续大写（排除目录条目
    'one 7 JANUARY 1976' 这类小写起首的标题行）"""
    return bool(_LOWER_START.match(t2)) and not re.search(r'[A-Z]{2}', t2)


#: 成对引号/括号（用于判断段末引号是否未闭合——跨块/跨页断引）。
_QUOTE_PAIRS = (("「", "」"), ("『", "』"), ("“", "”"), ("‘", "’"),
                ("（", "）"), ("(", ")"), ("【", "】"))


def _has_unclosed_quote(text: str) -> bool:
    """段末是否存在未闭合的开引号/括号（下一页/下一块很可能是它的续文）。
    弯开双引号可由句末标点后的直引号＋注号闭合；弯开单引号仅把词后、
    句末标点前的直撇号视为闭合；其它无注号的混合引号不猜。"""
    for open_q, close_q in _QUOTE_PAIRS:
        close_count = text.count(close_q)
        if (open_q, close_q) == ("“", "”"):
            close_count += len(re.findall(r'(?<=[.!?])"(?=\d{1,3}(?:\s|$))', text))
        if (open_q, close_q) == ("‘", "’"):
            close_count += len(re.findall(r"(?<=\w)'(?=[.!?](?:\s|$))", text))
        if text.count(open_q) > close_count:
            return True
    return False


def _looks_like_heading(text: str) -> bool:
    """是否为疑似标题行（不应合并）。

    标题不会以延续标点（、，: 等）或未闭合引号收尾；排除这两类，
    否则日文竖排/跨页断段里的短续行会被误判成"标题"而拒绝合并
    （伊豆の踊子实测：段末顿号/开引号的短碎片被当标题，PDF 里句子断裂）。
    """
    t = text.strip()
    if len(t) > 25 or t.endswith("。"):
        return False
    if _CONT_END.search(t):
        return False
    if _has_unclosed_quote(t):
        return False
    # 引号/括号起首 = 对话/续行，不是标题（伊豆の踊子短对白被"标题护栏"卡住合并）
    if t.startswith(("「", "『", "“", "‘", "（", "(", "【")):
        return False
    return True


_BIBLIOGRAPHIC_LABELS = frozenset({
    "Library of Congress Cataloging-in-Publication Data",
    "British Library Cataloging-in-Publication Data is available",
})


def _is_bibliographic_label(text: str) -> bool:
    """仅接受原页已证的两个CIP首行标签，近似文本不套用。"""
    return text.lstrip().splitlines()[0].strip() in _BIBLIOGRAPHIC_LABELS


def _should_merge(p1: str, p2: str) -> bool:
    """相邻两段的合并判定；完整句后引号起首的新对话段先于断引续接。"""
    t1, t2 = _visible_text(p1), _visible_text(p2)
    if not t1 or not t2:
        return False
    if _is_bibliographic_label(p1) or _is_bibliographic_label(p2):
        return False
    # 护栏：p1 以脚注圈码或句末标点＋数字上标结尾 → 段落完整
    if _FOOTNOTE_END.search(t1) or _NUMERIC_SUP_END.search(p1):
        return False
    if re.match(r'^[「『“"‘（(【\[]', t2) and _SENTENCE_END.search(t1):
        return False
    # 引号未闭合：p1 有开引号无闭引号 → 下一块是同一句话的续文，必须拼回。
    # （伊豆の踊子实测：跨页/跨块断引 178 块；不能交给"疑似标题"护栏否掉）
    if _has_unclosed_quote(t1):
        return True
    # 护栏：p2 以编号开头（如 "2."、"一、"）且较短 → 可能是新条目
    if re.match(r'^\d+[\.\、]', t2) and len(t2) <= 30:
        return False
    # 护栏：p1 疑似标题
    if _looks_like_heading(t1):
        return False
    # 护栏：p2 疑似标题（短且无句末点）——小写续行碎片/句末延续标点除外
    if (_looks_like_heading(t2) and not _is_lower_continuation(t2)
            and not _CONT_END.search(t1)):
        return False
    # 公式例外：p2 是孤公式段 → p1 多为公式引导语/前置句，跨公式合并是错的
    if _is_lone_math_para(p2):
        return False
    # 对称护栏：p1 是孤公式段 → 不吞并后续行文（"其中 x 为…"类说明句，
    # 高等数学实测 637 处）
    if _is_lone_math_para(p1):
        return False
    # 短段碎片闸：p1 极短（<10 可见字）且既无句末点也无延续标点收尾 →
    # 多为标题/页码/图注碎片（"第一节 映射与函数"/"图1-23"/"xxiii" 实测命中）
    if (len(t1) < 10 and not _SENTENCE_END.search(t1)
            and not _CONT_END.search(t1)):
        return False
    # 信号：p1 非句末标点收尾（含无标点），或 p2 小写续行，或 p2 极短碎片
    return (not _SENTENCE_END.search(t1)
            or _is_lower_continuation(t2)
            or len(t2) <= 30)


def _join_inners(p1: str, p2: str) -> str:
    """段内 HTML 拼接：英文断词去连字符、英-英补空格、其余直拼。

    口径同 _dehyphen_join；连字符仅在裸文本末端时才剥除（末端是
    内联标签时保留连字符直拼，不冒险改标记）。"""
    t1, t2 = _visible_text(p1), _visible_text(p2)
    p1r, p2l = p1.rstrip(), p2.lstrip()
    if t1.endswith('-') and t2[:1].isascii() and t2[:1].isalpha():
        if p1r.endswith('-'):
            p1r = p1r[:-1]
        return p1r + p2l
    if (t1 and t1[-1].isascii() and t1[-1].isalnum()
            and t2[:1].isascii() and t2[:1].isalnum()):
        return p1r + ' ' + p2l
    return p1r + p2l


def _merge_broken_paragraphs(html: str) -> tuple:
    """合并因跨页扫描而异常断裂的段落，返回 (html, 合并处数)。

    扫描制：顺序遍历所有 <p>，相邻（间隔仅空白）且同为无 class 裸段
    （caption/footnote 等带 class 段是硬边界，不参与也不被跨过）时按
    _should_merge 信号判定，链长限 _MERGE_CHAIN_MAX。
    """
    out = []
    pos = 0
    acc = None        # 开放累积段的 inner HTML（None 表示无开放段）
    chain = 0
    n_merged = 0
    for m in _P_TAG.finditer(html):
        if acc is not None and html[pos:m.start()].strip():
            # 中间隔了别的元素（标题/图片/表格）→ 断链
            out.append(f"<p>{acc}</p>")
            acc = None
        if acc is None:
            out.append(html[pos:m.start()])
        pos = m.end()
        attrs = (m.group(1) or "").strip()
        inner = m.group(2)
        if (acc is not None and not attrs and chain < _MERGE_CHAIN_MAX
                and _should_merge(acc, inner)):
            acc = _join_inners(acc, inner)
            chain += 1
            n_merged += 1
            continue
        if acc is not None:
            out.append(f"<p>{acc}</p>")
            acc = None
        if attrs:
            # 带 class 段（no_indent/footnote 等）原样保留，不作累积头
            out.append(m.group(0))
        else:
            acc = inner
            chain = 0
    if acc is not None:
        out.append(f"<p>{acc}</p>")
    out.append(html[pos:])
    return "".join(out), n_merged


def _bbox_x0(bbox):
    """归一化页宽 x0；>1.5 按 Stage1 千分比，其他原样（小像素值不多拦）。"""
    if not isinstance(bbox, (list, tuple)) or len(bbox) != 4:
        return None
    value = bbox[0]
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return float(value) / 1000.0 if abs(value) > 1.5 else float(value)


def _colon_indented_boundary(text, p1_bbox, p2_bbox):
    if not re.search(r"[:：]$", text):
        return False
    x1, x2 = _bbox_x0(p1_bbox), _bbox_x0(p2_bbox)
    return x1 is not None and x2 is not None and x2 - x1 >= 0.025


def _previous_text_bbox(blocks, index):
    for block in reversed(blocks[:index]):
        block_type = block.get("type")
        if block_type not in ("text", "list_item") and not (
                block_type == "title" and (block.get("level") or -1) <= 0):
            continue
        if (block.get("content") or "").strip():
            return block.get("bbox")
    return None


def _rule_merge_ok(p1: str, p2: str, page: int, open_page: int,
                   p1_bbox=None, p2_bbox=None, p1_source=None) -> bool:
    """popo 块级规则回捞（contd 未标注时的兜底）：跨页用完整信号体系；
    同页仅小写续行强信号——同页相邻块多为有意分段（版权页/目录行实测），
    保守。可选 bbox 只拦同页冒号后的缩进引文，缺省保持旧行为。
    完整句后引号起首的新对话段先于断引续接。p1_source 是最近源块；它已句末（不含延续标点）且自身引号／括号平衡时，
    更早块的未闭合圆括号不能继续吞并当前块。最近块自身断引、延续标点、
    旧引号桥接及跨页续接不变。合法跨块括注也可能按此拆分（不删字），
    这是少合并的保守代价，须页图复核，不是无代价的严格改进。"""
    if page > open_page:
        return _should_merge(p1, p2)
    if page == open_page:
        t1, t2 = _visible_text(p1), _visible_text(p2)
        if not t1 or not t2:
            return False
        if (_FOOTNOTE_END.search(t1) or _NUMERIC_SUP_END.search(p1)
                or _is_lone_math_para(p1) or _is_lone_math_para(p2)):
            return False
        if _colon_indented_boundary(t1, p1_bbox, p2_bbox):
            return False
        if p1_source is not None and any(
                t1.count(left) > t1.count(right)
                for left, right in (("(", ")"), ("（", "）"))):
            latest = _visible_text(p1_source)
            if (_SENTENCE_END.search(latest) and not _CONT_END.search(latest)
                    and not _has_unclosed_quote(latest)):
                return False
        if re.match(r'^[「『“"‘（(【\[]', t2) and _SENTENCE_END.search(t1):
            return False
        # 同页强信号：引号未闭合 / 段末延续标点（、，: 等）→ OCR 把一句拆成多块
        if _has_unclosed_quote(t1):
            return True
        if _CONT_END.search(t1):
            return True
        return (len(t1) >= 10
                and not _SENTENCE_END.search(t1)
                and _is_lower_continuation(t2)
                and not _looks_like_heading(t1))
    return False


# ── CSS ─────────────────────────────────────────────────────────

DEFAULT_CSS = """
body {
    font-family: "Songti SC", "Noto Serif CJK SC", "STSong", serif;
    line-height: 1.8;
    margin: 2% 3%;
    color: #333;
}
h1 {
    text-align: center;
    font-size: 1.6em;
    margin: 2em 0 1em;
    font-weight: bold;
}
p.heading-lead {
    text-align: center;
    text-indent: 0;
    margin: 2em 0 0.4em;
    page-break-after: avoid;
}
p.heading-lead + h1.part-title, p.heading-lead + h2.chapter-title {
    margin-top: 0.4em;
}
h1.part-title {
    font-size: 2em;
    margin: 30% 0 1em;
}
h2 {
    text-align: center;
    font-size: 1.4em;
    margin: 1.5em 0 0.8em;
    font-weight: bold;
}
h3 {
    text-align: center;
    font-size: 1.2em;
    margin: 1.2em 0 0.6em;
    font-weight: bold;
}
h4 {
    text-align: left;
    font-size: 1.1em;
    margin: 1em 0 0.4em;
    font-weight: bold;
}
h5 {
    text-align: left;
    font-size: 1.0em;
    margin: 0.8em 0 0.3em;
    font-weight: bold;
}
p {
    text-indent: 2em;
    margin: 0.3em 0;
}
p.no_indent {
    text-indent: 0;
}
p.index-lines {
    white-space: pre-line;
    text-indent: 0;
}
/* 图注/表注样式：居中、小字号、与正文区分（用户验收 2026-11-04） */
p.caption, span.caption {
    text-indent: 0;
    text-align: center;
    font-size: 0.88em;
    color: #333;
    margin: 0.4em 1em 1.2em;
    line-height: 1.5;
}
span.caption {
    display: block;
}
p.caption strong, span.caption strong {
    font-weight: 600;
}
img {
    max-width: 100%;
    height: auto;
    display: block;
    margin: 1em auto;
}
table {
    border-collapse: collapse;
    width: fit-content;
    max-width: 100%;
    margin: 1em auto;
}
table td, table th {
    border: 1px solid #ccc;
    padding: 4px 8px;
}
blockquote {
    margin: 1em 2em;
    color: #555;
}
/* 风格通道（style channel）：epigraph 章首提要框（div.epigraph + 逐行 p） */
div.epigraph {
    text-align: center;
    font-style: italic;
    border: 1px solid #999;
    margin: 1.2em 1em;
    padding: 0.6em 0.8em;
}
p.epigraph-line {
    text-indent: 0;
    margin: 0.15em 0;
    text-align: center;
    font-style: italic;
}
/* 风格通道：code_block 行保留的代码/式子（单块 <pre>，不折行） */
pre.code-block {
    font-family: "Consolas", "Courier New", "Noto Sans Mono", monospace;
    font-size: 0.9em;
    line-height: 1.5;
    text-indent: 0;
    white-space: pre;
    overflow-x: auto;
    background: #f7f7f7;
    border: 1px solid #ddd;
    padding: 0.6em 0.8em;
    margin: 1em 0;
}
p.footnote {
    font-size: 0.85em;
    text-indent: 0;
    margin: 0.2em 0;
    color: #555;
}
aside.footnotes hr {
    width: 30%;
    margin: 1.5em 0 0.8em 0;
    border: none;
    border-top: 1px solid #ccc;
}
sup {
    font-size: 0.75em;
}
code.latex {
    font-family: "Cambria Math", "Palatino Linotype", serif;
    font-size: 0.95em;
    background: #f5f5f5;
    padding: 0 2px;
}
math {
    font-size: 1.05em;
}
math[display="block"] {
    /* 不要写 display: block——它会覆盖 UA 的 display: block math，
       破坏 MathML 自带的块级居中布局（病例 016 补记：EPUB 里实测居中、
       Chromium 阅读器里贴左，根因即此） */
    text-align: center;
    margin: 0.8em 0;
}
"""


# ── 内容分类 ────────────────────────────────────────────────────

def _classify_blocks_by_page(content_list: list) -> dict:
    """将 content_list 按页码分组（1-based 页码），保留原始索引供译文查找"""
    pages = {}
    for idx, block in enumerate(content_list):
        block["_idx"] = str(idx)
        page = block.get("page_idx", 0) + 1
        if page not in pages:
            pages[page] = []
        pages[page].append(block)
    return pages


def _translation_of(block: dict, translations: dict | None) -> str | None:
    """按 source_id 查译文（含 .capN 后缀回退到父块）"""
    if not translations:
        return None
    sid = str(block.get("source_id", ""))
    zh = translations.get(sid)
    key = sid.rsplit(":", 1)[-1]
    if zh is None:
        zh = translations.get(key)
    if zh is None and ("." in key):
        zh = translations.get(key.split(".")[0])
    if zh is None:
        zh = translations.get(block.get("_idx", ""))
    return zh


# ── Block → HTML 渲染 ──────────────────────────────────────────

def _render_block_to_html(block: dict, images_dir: str,
                          chinese_punct: bool = False,
                          translations: dict = None,
                          workdir: str = "") -> str:
    """将单个 content block 渲染为 HTML。

    核心原则：**永不丢弃内容**。所有 block 都有 HTML 输出。
    标题判断由 `complete_outline` 负责，此处只做忠实渲染。
    translations 提供时优先使用译文（仅文本类 block）。
    workdir：<workdir> 绝对路径；popo 阶段1 注入的 image 块（block.asset）与
    表格图片兜底（block.render_as_image）用它定位 workdir 内图片资产。
    """
    btype = block.get("type", "")
    text = block.get("text", "")

    if btype in ("text", "paragraph"):
        if not text.strip():
            return ""
        text = _translation_of(block, translations) or text
        text = _convert_latex_sup(text)
        if chinese_punct:
            text = _convert_punctuation(text)
        text = _mathmlify(text)
        text = _split_after_footnote(text)
        if block.get('_matter_text_display') is True:
            # A reviewed header/aside is an independent source block. Reuse the
            # established classed-paragraph barrier, never infer prose continuation.
            return f'<p class="matter-text">{text}</p>'
        return f"<p>{text}</p>"

    elif btype == "title":
        # 也渲染为 <p>，由 complete_outline 决定是否为标题
        if not text.strip():
            return ""
        text = _translation_of(block, translations) or text
        text = _convert_latex_sup(text)
        if chinese_punct:
            text = _convert_punctuation(text)
        text = _mathmlify(text)
        text = _split_after_footnote(text)
        return f"<p>{text}</p>"

    elif btype == "image":
        # 阶段1：popo 注入的 image 块优先用 block.asset（workdir 内相对路径）；
        # 旧路径仍走 Stage1 img_path（source_id -> content_list）。
        asset_path = _popo_asset_path(block, workdir)
        img_path = block.get("img_path", "") or block.get("image_path", "")
        caption = block.get("image_caption", "")
        if isinstance(caption, list):
            caption = " ".join(caption) if caption else ""
        img_name = (Path(asset_path).name if asset_path
                    else Path(img_path).name if img_path else "")
        size_dir = str(Path(asset_path).parent) if asset_path else images_dir
        html = ""
        if img_name:
            html = (f'<img src="images/{img_name}" alt="{caption}"'
                    f'{_img_size_attr(size_dir, img_name)}/>')
        if caption:
            if chinese_punct:
                caption = _convert_punctuation(caption)
            html += f'<p class="caption"><small>{_mathmlify(caption)}</small></p>'
        # Stage 1 stores these notes on their parent image. Keep each note as a
        # separate paragraph, even if the image has no usable path.
        notes = block.get("image_footnote")
        if isinstance(notes, list):
            for note in notes:
                if not isinstance(note, str) or not note.strip():
                    continue
                text = _convert_latex_sup(_escape_html_text(note.strip()))
                if chinese_punct:
                    text = _convert_punctuation(text)
                html += f'<p class="no_indent"><small>{_mathmlify(text)}</small></p>'
        return html

    elif btype == "table":
        caption = block.get("table_caption", "")
        if isinstance(caption, list):
            caption = " ".join(caption) if caption else ""
        # 阶段1：表格图片兜底 -> 整表输出为图片（含 caption）；资产不可用时
        # 回退到下面的 HTML 表渲染（失败方向=内容不丢）。
        mark = block.get("render_as_image")
        if isinstance(mark, dict) and mark.get("source") == "pdf_crop":
            asset_path = _popo_asset_path(mark, workdir)
            if asset_path:
                html = ""
                if caption:
                    if chinese_punct:
                        caption = _convert_punctuation(caption)
                    html += (f'<p class="caption"><strong>'
                             f'{_mathmlify(caption)}</strong></p>')
                img_name = Path(asset_path).name
                html += (f'<img src="images/{img_name}" alt="{caption}"'
                         f'{_img_size_attr(str(Path(asset_path).parent), img_name)}/>')
                return html
        body = block.get("table_body", "")
        html = ""
        if caption:
            if chinese_punct:
                caption = _convert_punctuation(caption)
            html += f'<p class="caption"><strong>{_mathmlify(caption)}</strong></p>'
        html += _mathmlify(body)
        return html

    elif btype == "list":
        items = block.get("list_items", [])
        if not items:
            return ""
        items_html = "\n".join(f"<li>{_mathmlify(item)}</li>" for item in items)
        return f"<ul>{items_html}</ul>"

    elif btype == "equation":
        latex = block.get("latex", "") or block.get("text", "")
        # 兼容 latex/text 字段形态：有 $…$ 定界走 MathML，纯 LaTeX 源码也尝试转换
        if "$" in latex:
            return f'<p class="no_indent">{_mathmlify(latex)}</p>'
        mathml = _latex_to_mathml(_sanitize_math_input(latex), True)
        if mathml is not None:
            return f'<p class="no_indent">{mathml}</p>'
        return f'<p class="no_indent"><code class="latex">{_escape_attr(latex)}</code></p>'

    elif btype == "code":
        code = block.get("code_body", "") or block.get("text", "")
        lang = block.get("code_language", "")
        lang_attr = f' class="language-{lang}"' if lang else ""
        return f"<pre><code{lang_attr}>{code}</code></pre>"

    elif btype == "ref_text":
        if not text.strip():
            return ""
        text = _translation_of(block, translations) or text
        text = re.sub(r"\$\^\{(st|nd|rd|th)\}\$", r"<sup>\1</sup>", text)
        if chinese_punct:
            text = _convert_punctuation(text)
        return f"<p>{text}</p>"

    elif btype in ("header", "footer", "page_number", "page_footnote",
                    "aside_text"):
        # 页眉页脚等噪音，跳过
        return ""

    elif btype == "chart":
        return ""

    else:
        if text.strip():
            if chinese_punct:
                text = _convert_punctuation(text)
            return f"<p>{text}</p>"
        return ""


def _sanitize_filename(name: str) -> str:
    """清理文件名中的非法字符"""
    return re.sub(r'[<>:"/\\|?*]', "_", name).strip()


# ── 章节渲染（核心：声明式渲染，不丢内容） ──────────────────────
    return 0


# ── 层级分组 ────────────────────────────────────────────────────

def _determine_spine_level(body_items: list) -> int:
    """确定 spine 层级：第二个最小 level（通常是"章"）。

    如果只有一种层级，就用那个层级。
    """
    levels = sorted(set(item.get("level", 1) for item in body_items))
    if len(levels) >= 2:
        return levels[1]
    return levels[0] if levels else 1


def _build_spine_groups(body_items: list, spine_level: int) -> list:
    """将 body 扁平列表分组为 spine 组。

    返回结构：
    [
        {
            "parent": {level 1 item} or None,
            "children": [
                {
                    "item": {spine-level item},
                    "sub_headings": [{level 3+ items}, ...]
                }, ...
            ]
        }, ...
    ]
    """
    all_levels = sorted(set(item.get("level", 1) for item in body_items))

    # 找到 spine_level 之上的父级层级（通常是编）
    parent_level = None
    for lv in reversed(all_levels):
        if lv < spine_level:
            parent_level = lv
            break

    groups = []
    current_child_entry = None

    for item in body_items:
        level = item.get("level", 1)

        if parent_level is not None and level == parent_level:
            # 新的父级（编）
            groups.append({"parent": item, "children": []})

        elif level == spine_level:
            # 新的 spine 项（章）
            current_child_entry = {"item": item, "sub_headings": []}
            if groups:
                groups[-1]["children"].append(current_child_entry)
            else:
                # 无父级
                groups.append({"parent": None, "children": [current_child_entry]})

        elif level > spine_level:
            # 子标题
            if current_child_entry:
                current_child_entry["sub_headings"].append(item)

    return groups


# ── 章节渲染（核心：声明式渲染，不丢内容） ──────────────────────

def _render_chapter_html(
    ch_item: dict,
    sub_headings: list,
    pages: dict,
    images_dir: str,
    noise_pages: set,
    chinese_punct: bool,
    complete_outline: list = None,
) -> str:
    """渲染一个章（spine item）的完整 HTML。

    核心原则：**永不丢弃内容**。
    - 以章标题开头（h2）
    - 逐页渲染 content blocks
    - 遇到匹配 `complete_outline` 中标题的 block → 渲染为 `<h{level}>`
    - 其他所有 block → 渲染为 `<p>` 或对应的 HTML
    - **绝不跳过任何 block**（除非是页眉页脚等噪音类型）
    """
    ch_level = ch_item.get("level", 2)
    ch_tag = f"h{min(ch_level, 2)}"
    ch_title_html = _mathmlify(_convert_latex_sup(ch_item["title"]))
    parts = [f'<{ch_tag} class="chapter-title">{ch_title_html}</{ch_tag}>']

    # 构建标题查找表（归一化文本 → 标题信息）
    heading_lookup = {}

    # 1. 从 sub_headings（来自 body 结构）添加
    for sub in sub_headings:
        key = _normalize(sub["title"])
        heading_lookup[key] = {"level": sub.get("level", 3), "title": sub["title"]}

    # 2. 从 complete_outline 添加（覆盖/补充）
    if complete_outline:
        for item in complete_outline:
            if item.get("status") == "heading" or "level" in item:
                text = item.get("text", "")
                if text:
                    key = _normalize(text)
                    # 只添加 page 在当前章范围内的
                    page = item.get("page", 0)
                    if ch_item["page_start"] <= page <= ch_item["page_end"]:
                        heading_lookup[key] = {"level": item["level"], "title": text}

    # 章标题本身也需要跳过（避免重复渲染）
    ch_title_normalized = _normalize(ch_item["title"])

    # 逐页渲染
    for page in range(ch_item["page_start"], ch_item["page_end"] + 1):
        if page in noise_pages:
            continue

        for block in pages.get(page, []):
            text = block.get("text", "").strip()
            btype = block.get("type", "")

            # 页眉页脚等噪音类型，跳过
            if btype in ("header", "footer", "page_number", "page_footnote", "aside_text"):
                continue

            # 检查是否匹配标题 → 渲染为 h-tag
            normalized = _normalize(text) if text else ""
            if normalized and normalized in heading_lookup:
                h_info = heading_lookup[normalized]
                # 与 popo 路径同规：章内标题按相对章深度偏移，基准对齐章标题
                # 实际标签（min(ch_level,2)，ch_level=1 时章为 h1）
                htag = f"h{min(min(ch_level, 2) + h_info['level'] - ch_level, 6)}"
                h_text = _convert_latex_sup(h_info['title'])
                parts.append(f"<{htag}>{h_text}</{htag}>")
                continue

            # 跳过章标题（避免重复）
            if normalized and normalized == ch_title_normalized:
                continue

            # 其他所有 block → 正常渲染（不丢内容）
            rendered = _render_block_to_html(block, images_dir, chinese_punct)
            if rendered:
                parts.append(rendered)

    result = "\n".join(parts)
    result, n_merged = _merge_broken_paragraphs(result)
    if n_merged:
        logger.info(f"  断段合并: {n_merged} 处")
    return result


def _render_page_footnote_html(block: dict, chinese_punct: bool = False,
                               translations: dict = None,
                               preserve_source: bool = False) -> str:
    """前后页 page_footnote 块 → 注文 HTML（内容不丢；不造悬空链接）。

    与正文页脚注同一显示口径（编号 + 注文、$^{①}$→<sup>①</sup>），区别只是
    前后页没有 noteref 锚链接——宁可无链接，不许造悬空链接（修复边界铁律）。
    """
    text = (block.get("text") or "").strip()
    if not text:
        return ""
    text = _translation_of(block, translations) or text
    if preserve_source:
        # Explicit notes matter: source numbering is content, not a new footnote label.
        converted = _convert_latex_sup(text)
        if chinese_punct:
            converted = _convert_punctuation(converted)
        return f'<p class="footnote">{_mathmlify(converted)}</p>'
    marker = _fn_marker_of(text)
    body = _strip_note_marker_prefix(text, marker) if marker else text
    converted = _convert_latex_sup(body)
    if chinese_punct:
        converted = _convert_punctuation(converted)
    prefix = f"<sup>{_escape_attr(marker)}</sup> " if marker else ""
    return f'<p class="footnote">{prefix}{_mathmlify(converted)}</p>'


def _prefer_popo_page_types(pages: dict, popo_blocks: list, structure: dict) -> int:
    """R5（病例 069/070）：前页/后页渲染优先采用 popo 的类型标注。

    content_list 是 Stage1 原始分型（章末注常被标成 text）；popo blocks 经过
    Stage2 规则（R3）后已把连续编号注文标成 page_footnote。前后页渲染仍走
    content_list，会导致这些注文在 EPUB/md/tex 里以正文段落出现、甚至被
    噪声规则丢弃。这里只做"类型对齐"：同一页、归一化文本相同（或长度>=12
    的前缀包含关系）的 content_list 块，若 popo 侧是 page_footnote，则同步
    标为 page_footnote；不新增/删除块、不改文本。失败方向=不动作。
    """
    ranges = []
    for key in ("front_matter", "back_matter"):
        for it in structure.get(key) or []:
            if not isinstance(it, dict):
                continue
            try:
                ps = int(it.get("page_start"))
                pe = int(it.get("page_end"))
            except (TypeError, ValueError):
                continue
            if pe >= ps:
                ranges.append((ps, pe))
    if not ranges or not popo_blocks:
        return 0

    def _in_ranges(pg: int) -> bool:
        return any(ps <= pg <= pe for ps, pe in ranges)

    fn_by_page: dict = {}
    for b in popo_blocks:
        if not isinstance(b, dict) or b.get("type") != "page_footnote":
            continue
        pg = b.get("page")
        if not isinstance(pg, int) or isinstance(pg, bool) or not _in_ranges(pg):
            continue
        txt = (b.get("content") or "").strip()
        if not txt:
            continue
        fn_by_page.setdefault(pg, []).append(_normalize(txt))
    if not fn_by_page:
        return 0

    n = 0
    for pg, keys in fn_by_page.items():
        for block in pages.get(pg, []):
            if not isinstance(block, dict):
                continue
            if block.get("type") not in ("text", "paragraph", "ref_text"):
                continue
            txt = (block.get("text") or "").strip()
            if not txt:
                continue
            nt = _normalize(txt)
            if any(
                nt == k
                or (len(nt) >= 12 and len(k) >= 12 and (nt in k or k in nt))
                for k in keys
            ):
                block["type"] = "page_footnote"
                n += 1
    if n:
        logger.info(f"  前后页类型对齐(popo): {n} 块标为 page_footnote")
    return n


def _removed_raw_text_matches(raw: dict, removed: dict) -> bool:
    source_label = removed.get("source_label")
    if (removed.get("type") not in ("text", "title")
            or source_label not in ("text", "code")
            or raw.get("type") != source_label):
        return False
    content = raw.get("code_body") if source_label == "code" else raw.get("text")
    removed_content = removed.get("content")
    if not isinstance(content, str) or not isinstance(removed_content, str):
        return False
    if removed["type"] == "text":
        from popo.convert import _unescape_md
        content = _unescape_md(content)
    raw_bbox = _norm_page_bbox(raw.get("bbox"))
    return (raw_bbox is not None
            and raw_bbox == _norm_page_bbox(removed.get("bbox"))
            and content.strip() == removed_content.strip())


def _suppress_superseded_raw_blocks(pages: dict, popo_blocks: list, structure: dict,
                                  workdir: str) -> int:
    """只抑制已明确移除且未恢复，或已有合法真实图替代的原始块回捞。"""
    if not workdir:
        return 0
    workdir = Path(workdir)
    archive = (workdir.parent.parent / "archive"
               if workdir.parent.name == "work" else None)
    if archive is not None and not archive.is_dir():
        archive = None
    allowed_pages = set()
    for section in ("front_matter", "back_matter"):
        for item in structure.get(section) or []:
            if not isinstance(item, dict) or item.get("keep") is not True:
                continue
            start, end = item.get("page_start"), item.get("page_end")
            if not _is_int_value(start) or not _is_int_value(end) or end < start:
                continue
            allowed_pages.update(range(start, end + 1))
    for item in structure.get("noise_ranges") or []:
        if isinstance(item, dict) and isinstance(item.get("pages"), list):
            allowed_pages.difference_update(item["pages"])
    if not allowed_pages:
        return 0
    current_sources = {block.get("source_id") for block in popo_blocks
                       if isinstance(block, dict) and isinstance(block.get("source_id"), str)
                       and block.get("source_id")}
    removed = []
    removed_receipts = {}
    seen = set()
    for block in popo_blocks:
        if not isinstance(block, dict) or block.get("type") != "table":
            continue
        page = block.get("page")
        source_id = block.get("source_id")
        mark = block.get("render_as_image")
        block_id = block.get("id")
        if (block.get("source_label") != "table" or not isinstance(source_id, str)
                or not _is_int_value(page) or page not in allowed_pages
                or not isinstance(mark, dict) or mark.get("source") != "pdf_crop"):
            continue
        book, separator, index = source_id.rpartition(":")
        if (not separator or book != workdir.name or not index.isdigit()
                or not _is_int_value(block_id) or mark.get("primary_block_id") != block_id
                or mark.get("block_ids") != [block_id] or mark.get("pages") != [page]
                or not _popo_asset_path(mark, workdir)):
            continue
        key = (page, "table", int(index))
        if key not in seen:
            seen.add(key)
            removed.append(key)
    archive_paths = sorted(archive.glob("removed_blocks_*.jsonl")) if archive is not None else []
    for path in archive_paths:
        try:
            records = [json.loads(line)
                       for line in path.read_text(encoding="utf-8").splitlines()
                       if line.strip()]
        except (OSError, ValueError):
            return 0
        for record in records:
            if not isinstance(record, dict) or not isinstance(record.get("block"), dict):
                return 0
            block = record["block"]
            block_type = block.get("type")
            source_id = block.get("source_id")
            page = block.get("page")
            source_label = block.get("source_label")
            textual = block_type in ("text", "title") and source_label in ("text", "code")
            visual = block_type in ("image", "table") and source_label == block_type
            if not (textual or visual):
                continue
            if not isinstance(source_id, str) or not _is_int_value(page) or page not in allowed_pages:
                continue
            book, separator, index = source_id.rpartition(":")
            if not separator or book != workdir.name or not index.isdigit():
                continue
            if any(current == source_id or current.startswith(source_id + ".")
                   for current in current_sources):
                continue
            key = (page, source_label, int(index))
            if key not in seen:
                seen.add(key)
                removed.append(key)
                removed_receipts[key] = block
    suppressed = 0
    for page, block_type, index in removed:
        if block_type in ("text", "code"):
            candidates = [
                raw for raw in pages.get(page) or []
                if (isinstance(raw, dict) and raw.get("_idx") == str(index)
                    and raw.get("type") == block_type
                    and _is_int_value(raw.get("page_idx"))
                    and raw["page_idx"] == page - 1)
            ]
            if (len(candidates) != 1
                    or not _removed_raw_text_matches(
                        candidates[0], removed_receipts[(page, block_type, index)])):
                continue
            pages[page] = [raw for raw in pages[page] if raw is not candidates[0]]
            suppressed += 1
            continue
        retained = []
        found = False
        for raw in pages.get(page) or []:
            matches = (isinstance(raw, dict) and raw.get("_idx") == str(index)
                       and raw.get("type") == block_type
                       and _is_int_value(raw.get("page_idx"))
                       and raw["page_idx"] == page - 1)
            if matches:
                if matches:
                    found = True
            else:
                retained.append(raw)
        if found:
            pages[page] = retained
            suppressed += 1
    return suppressed


def _prefer_popo_page_content(pages: dict, popo_blocks: list, structure: dict,
                               workdir: str = "") -> int:
    """前页/后页渲染文本优先采用 popo 已修正内容（A2/H6 缺口修复）。

    背景：前/后页渲染走 Stage1 content_list（原始 OCR），body 走 popo。BCA 在
    popo 层修复的 OCR 错字/缺字/页码（如年譜 p307-310 掉首「一」、版权页 ○→〇）
    因此不会进入 EPUB 前/后页。这里按"同页 + 归一化 bbox 完全相同"把 popo 文本
    同步到 content_list 渲染块上：popo bbox 与 Stage1 bbox 同源（0..1 vs 0..1000），
    精确匹配才动作。原footer仅在Popo已显式恢复为text、source_label仍为footer、
    同页唯一bbox、原文相同，或source_id对应原索引且仅去除↘伪字符时按text渲染；无contd的恢复footer保留段界，不猜普通页脚角色，失败方向=不动作。
    原ref_text仅接受同页唯一bbox、text且source_label=ref_text的Popo修正，
    保留参考文献类型；重复位置或来源不一致不动作。
    原page_footnote仅在同页唯一bbox、原始索引、原文均一致，且Popo为text、
    source_label仍为page_footnote时恢复text；真实注文、来源不明或歧义不动作。
    原page_number仅在相同证据、Popo的source_label=text且无续接声明时恢复text；
    未恢复的页码、不同文字、来源或位置歧义不动作。

    阶段1 扩展（workdir 非空时）：popo-only 视觉块（image 块 / 表格图片兜底
    render_as_image）Stage1 content_list 里没有，需补进 pages 才能在前/后页
    渲染（izuno p2 肖像在扉页区间即属此类）。新增视觉块之外，仅对当前运行
    明确移除且未恢复，或已有合法真实图替代的唯一原始图／表／文字在渲染副本抑制回捞；缺账或歧义不动作。

    只在 structure 的 front/back matter 页范围生效（body 已走 popo 路径）。

    M1（task-26）窄修：若前/后页 popo 存在可渲染的整页级 image 块（bbox 覆盖
    页面 ≥90%），该页优先 popo-only 内容——过滤 content_list 同页 text/image
    重复项与局部碎片，并补回整页图 bbox 之外的真实文字；无整页图时行为不变。
    嵌套 image_footnote 仅在父图id唯一、source_label均为image、source_id为父id＋数字fn后缀、
    contd=-1、嵌套bbox在父图内或位于父图下沿之后且同页同bbox只有一个普通text原块时同步已审文本；父图／身份／位置歧义不动作。
    bca_insert_text 的 text 合成块仅按 _bca_insert_anchor 保存的 before_id/after_id
    对原块的关系插入，source index 只用于找到原块对应的页内原始块；保留 source_id 与
    bbox=None。缺显式锚点、跨页、锚点歧义、原始索引缺失、身份重复或类型不符均不动作。
    """
    from matter_text import apply_reviewed_text
    reviewed_text = apply_reviewed_text(pages,popo_blocks,structure,workdir)
    ranges = []
    for key in ("front_matter", "back_matter"):
        for it in structure.get(key) or []:
            if not isinstance(it, dict):
                continue
            try:
                ps = int(it.get("page_start"))
                pe = int(it.get("page_end"))
            except (TypeError, ValueError):
                continue
            if pe >= ps:
                ranges.append((ps, pe))
    if not ranges or not popo_blocks:
        return 0

    def _in_ranges(pg: int) -> bool:
        return any(ps <= pg <= pe for ps, pe in ranges)

    suppressed_removed = _suppress_superseded_raw_blocks(
        pages, popo_blocks, structure, workdir)
    if suppressed_removed:
        logger.info("  原始块移除／替代后不回捞: %d 块", suppressed_removed)

    # M1：整页 popo image 页优先 popo-only 内容（先过滤 content_list 重复项，
    # 再补回整页图之外的 popo 真实文字；无整页图页完全不动）。
    filtered_page_items = 0
    added_page_text = 0
    if workdir:
        filtered_page_items, added_page_text = _filter_full_page_content_list(
            pages, popo_blocks, ranges, workdir)

    def _bbox_key(value):
        if not isinstance(value, (list, tuple)) or len(value) != 4:
            return None
        try:
            nums = [float(v) for v in value]
        except (TypeError, ValueError):
            return None
        scale = 1000.0 if all(abs(v) <= 1.001 for v in nums) else 1.0
        return tuple(round(v * scale) for v in nums)

    # 候选：同页 + 非空文本 + 有效 bbox；同 key 多个 popo 块视为有歧义（跳过）
    by_key: dict = {}
    for block in popo_blocks:
        if not isinstance(block, dict):
            continue
        if block.get("type") not in ("text", "title", "page_footnote", "image_footnote"):
            continue
        page = block.get("page")
        if not isinstance(page, int) or isinstance(page, bool) or not _in_ranges(page):
            continue
        content = block.get("content")
        if not isinstance(content, str) or not content.strip():
            continue
        key = _bbox_key(block.get("bbox"))
        if key is None:
            continue
        by_key.setdefault((page, key), []).append({
            "id": block.get("id"),
            "content": content.strip(),
            "type": block.get("type"),
            "level": block.get("level"),
            "source_label": block.get("source_label"),
            "source_id": block.get("source_id"),
            "contd": block.get("contd", -1),
            "image": block.get("image", -1),
        })

    def _valid_nested_image_footnote(item, page, key):
        if item["type"] != "image_footnote" or item["source_label"] != "image":
            return False
        if item["contd"] != -1 or not _is_int_value(item["image"]):
            return False
        parents = [block for block in popo_blocks
                   if isinstance(block, dict) and block.get("id") == item["image"]]
        if len(parents) != 1:
            return False
        parent = parents[0]
        if (parent.get("type") != "image" or parent.get("source_label") != "image"
                or parent.get("page") != page):
            return False
        parent_source = parent.get("source_id")
        source_id = item["source_id"]
        if not isinstance(parent_source, str) or not isinstance(source_id, str):
            return False
        if not re.fullmatch(re.escape(parent_source) + r"\.fn\d+", source_id):
            return False
        parent_bbox = _bbox_key(parent.get("bbox"))
        if parent_bbox is None:
            return False
        contained = (parent_bbox[0] <= key[0] and parent_bbox[1] <= key[1]
                     and parent_bbox[2] >= key[2] and parent_bbox[3] >= key[3])
        return contained or key[1] >= parent_bbox[3]

    changed = reviewed_text
    retyped = 0
    restored_footers = 0
    corrected_non_notes = 0
    restored_page_numbers = 0
    for (page, key), items in by_key.items():
        if len(items) != 1:
            continue  # 同 bbox 多块：不猜
        item = items[0]
        content = item["content"]
        same_location = [candidate for candidate in pages.get(page, [])
                         if isinstance(candidate, dict)
                         and _bbox_key(candidate.get("bbox")) == key]
        if any(candidate.get("type") == "ref_text" for candidate in same_location):
            if (len(same_location) != 1 or item["type"] != "text"
                    or item["source_label"] != "ref_text"):
                continue
        for block in pages.get(page, []):
            if not isinstance(block, dict):
                continue
            if item["type"] == "image_footnote":
                if (block.get("type") != "text" or len(same_location) != 1
                        or not _valid_nested_image_footnote(item, page, key)):
                    continue
                if (block.get("text") or "").strip() != content:
                    block["text"] = content
                    changed += 1
                continue
            if block.get("type") == "page_footnote":
                same_location = [candidate for candidate in pages.get(page, [])
                                 if isinstance(candidate, dict)
                                 and _bbox_key(candidate.get("bbox")) == key]
                source_index = str(block.get("_idx") or "").strip()
                if (item["type"] != "text" or item["source_label"] != "page_footnote"
                        or len(same_location) != 1
                        or (block.get("text") or "").strip() != content
                        or not source_index.isdigit()
                        or not str(item["source_id"] or "").endswith(":" + source_index)):
                    continue
                block["type"] = "text"
                corrected_non_notes += 1
                continue
            if block.get("type") == "page_number":
                source_index = str(block.get("_idx", "")).strip()
                if (item["type"] != "text" or item["source_label"] != "text"
                        or item["contd"] != -1 or len(same_location) != 1
                        or not source_index.isdigit()
                        or not str(item["source_id"] or "").endswith(":" + source_index)
                        or (block.get("text") or "").strip() != content):
                    continue
                block["type"] = "text"
                restored_page_numbers += 1
                continue
            if block.get("type") not in ("text", "paragraph", "title", "footer", "ref_text"):
                continue
            if _bbox_key(block.get("bbox")) != key:
                continue
            if block.get("type") == "footer":
                same_location = [candidate for candidate in pages.get(page, [])
                                 if isinstance(candidate, dict)
                                 and _bbox_key(candidate.get("bbox")) == key]
                original_text = (block.get("text") or "").strip()
                source_index = str(block.get("_idx") or "").strip()
                pseudo_arrow_corrected = (
                    source_index.isdigit()
                    and str(item["source_id"] or "").endswith(":" + source_index)
                    and "↘" in original_text
                    and "".join(original_text.replace("↘", "").split())
                    == "".join(content.split())
                )
                if (item["type"] != "text" or item["source_label"] != "footer"
                        or len(same_location) != 1
                        or (original_text != content and not pseudo_arrow_corrected)):
                    continue
                block["type"] = "text"
                block["_restored_footer_boundary"] = item["contd"] == -1
                restored_footers += 1
            if (block.get("text") or "").strip() != content:
                block["text"] = content
                changed += 1
            # C5-G2：popo 已标 title 而 Stage1 仍是正文块时同步类型/层级，
            # 让 _render_pages_html 输出 h 标签（md/tex 已按标题渲染，EPUB 曾为 <p>）。
            level = item.get("level")
            if (item.get("type") == "title"
                    and block.get("type") in ("text", "paragraph")
                    and isinstance(level, int) and not isinstance(level, bool)
                    and 1 <= level <= 3):
                block["type"] = "title"
                block["text_level"] = level
                retyped += 1
    added_visual = _merge_popo_visual_blocks(pages, popo_blocks, ranges, workdir)
    added_inserted_text = _merge_popo_insert_text_blocks(pages, popo_blocks, ranges)
    if added_inserted_text:
        logger.info(f"  前后页合成文本补入(popo_insert_text): {added_inserted_text} 块")
    if filtered_page_items:
        logger.info(f"  前后页整页图过滤(content_list): {filtered_page_items} 项"
                    f"（M1 重复标题/碎片；补回 popo 文字 {added_page_text} 块）")
    if changed:
        logger.info(f"  前后页文本同步(popo): {changed} 块采用已修正内容")
    if retyped:
        logger.info(f"  前后页标题对齐(popo): {retyped} 块按 title 渲染")
    if restored_footers:
        logger.info(f"  前后页已恢复footer文字(popo): {restored_footers} 块按 text 渲染")
    if corrected_non_notes:
        logger.info(f"  前后页已核正文角色恢复(popo): {corrected_non_notes} 块由page_footnote回到text")
    if restored_page_numbers:
        logger.info(f"  前后页已核page_number文字恢复(popo): {restored_page_numbers} 块按text渲染")
    if added_visual:
        logger.info(f"  前后页图片/表格兜底补入(popo): {added_visual} 块")
    return (changed + retyped + restored_footers + added_visual + added_inserted_text
            + filtered_page_items + added_page_text + corrected_non_notes + restored_page_numbers)


def _merge_page_parts(html_parts, part_blocks):
    """按冒号缩进边界切组，组内沿用旧合并；对齐失败才走保守回退。"""
    if len(html_parts) != len(part_blocks):
        return _merge_broken_paragraphs("\n".join(html_parts))
    merged = []
    group = []
    previous_text_block = None
    total = 0
    for html, block in zip(html_parts, part_blocks):
        if (group and previous_text_block is not None
                and block.get("type") in ("text", "list_item")):
            previous_text = (previous_text_block.get("text")
                             or previous_text_block.get("content") or "").strip()
            if _colon_indented_boundary(
                    previous_text, previous_text_block.get("bbox"), block.get("bbox")):
                text, count = _merge_broken_paragraphs("\n".join(group))
                if text:
                    merged.append(text)
                total += count
                group = []
        group.append(html)
        if (block.get("type") in ("text", "list_item")
                and (block.get("text") or block.get("content") or "").strip()):
            previous_text_block = block
        else:
            previous_text_block = None
    text, count = _merge_broken_paragraphs("\n".join(group))
    if text:
        merged.append(text)
    total += count
    return "\n".join(merged), total


def _restore_geometric_caption_order(pages):
    """Attach a below-image text block as its caption only with nested-note evidence."""
    ordered = dict(pages)
    for page, blocks in pages.items():
        for index in range(len(blocks) - 1):
            text_block, image_block = blocks[index], blocks[index + 1]
            if text_block.get("type") != "text" or image_block.get("type") != "image":
                continue
            if not (text_block.get("text") or "").strip():
                continue
            notes = image_block.get("image_footnote")
            if (not isinstance(notes, list)
                    or not any(isinstance(note, str) and note.strip() for note in notes)):
                continue
            text_bbox = _norm_page_bbox(text_block.get("bbox"))
            image_bbox = _norm_page_bbox(image_block.get("bbox"))
            if text_bbox is None or image_bbox is None or text_bbox[1] < image_bbox[3]:
                continue
            reordered = list(blocks)
            image_with_caption = dict(image_block)
            captions = image_with_caption.get("image_caption")
            captions = list(captions) if isinstance(captions, list) else []
            captions.append(text_block["text"])
            image_with_caption["image_caption"] = captions
            reordered[index] = image_with_caption
            del reordered[index + 1]
            ordered[page] = reordered
            break
    return ordered


def _restore_popo_caption_order(popo_blocks):
    """Use narrow same-page evidence; image-first views also need source order."""
    ordered = list(popo_blocks)
    seen_pages = set()

    def source_location(block):
        source_id = block.get("source_id")
        if not isinstance(source_id, str):
            return None
        prefix, separator, index = source_id.rpartition(":")
        if not separator or not prefix or not index.isdigit():
            return None
        return prefix, int(index)

    for index in range(len(ordered) - 1):
        text_block, image_block = ordered[index], ordered[index + 1]
        caption_position = index
        if text_block.get("type") == "image" and image_block.get("type") == "text":
            text_block, image_block = image_block, text_block
            caption_position = index + 1
            text_source = source_location(text_block)
            image_source = source_location(image_block)
            if (text_source is None or image_source is None
                    or text_source[0] != image_source[0]
                    or image_source[1] != text_source[1] + 1):
                continue
        page = image_block.get("page")
        if (page != text_block.get("page") or page in seen_pages
                or text_block.get("type") != "text" or image_block.get("type") != "image"):
            continue
        if not isinstance(text_block.get("content"), str) or not text_block["content"].strip():
            continue
        if text_block.get("contd", -1) >= 0 or not _is_int_value(image_block.get("id")):
            continue
        if not any(block.get("type") == "image_footnote" and block.get("image") == image_block["id"]
                   for block in ordered):
            continue
        text_bbox = _norm_page_bbox(text_block.get("bbox"))
        image_bbox = _norm_page_bbox(image_block.get("bbox"))
        if text_bbox is None or image_bbox is None or text_bbox[1] < image_bbox[3]:
            continue
        caption = dict(text_block)
        caption["type"] = "image_caption"
        caption["image"] = image_block["id"]
        ordered[caption_position] = caption
        seen_pages.add(page)
    return ordered


def _suppress_merged_note_heading_lines(pages, popo_blocks):
    """Keep a merged heading once when a raw text line is only its exact suffix."""
    source_indices = set()
    for block in popo_blocks:
        match = re.search(r":(\d+)(?:\.fn\d+)?$", str(block.get("source_id", "")))
        if match:
            source_indices.add(match.group(1))
    ordered = {}
    for page, blocks in pages.items():
        kept = []
        previous = None
        for block in blocks:
            text = (block.get("text") or "").strip()
            index = str(block.get("_idx", ""))
            if (previous is not None and previous.get("type") == "title"
                    and block.get("type") in ("text", "paragraph")
                    and text and index and index not in source_indices):
                heading = _normalize(previous.get("text") or "")
                suffix = _normalize(text)
                if heading != suffix and heading.endswith(suffix):
                    continue
            kept.append(block)
            if text:
                previous = block
        ordered[page] = kept
    return ordered


def _suppress_merged_note_continuations(pages, popo_blocks):
    """Suppress only an exact raw suffix already merged into a Popo endnote."""
    source_indices = set()
    note_texts = []
    for block in popo_blocks:
        match = re.search(r":(\d+)(?:\.fn\d+)?$", str(block.get("source_id", "")))
        if match:
            source_indices.add(match.group(1))
        if block.get("type") in ("page_footnote", "text") and isinstance(block.get("content"), str):
            note_texts.append((block.get("page"), block["content"].rstrip()))
    ordered = {}
    for page, blocks in pages.items():
        kept = []
        for block in blocks:
            index = str(block.get("_idx", ""))
            text = (block.get("text") or block.get("content") or "").strip()
            if (block.get("type") not in ("text", "ref_text", "page_footnote") or not index
                    or index in source_indices or not text):
                kept.append(block)
                continue
            merged = any(note_page <= page <= note_page + 1
                         and note_text != text and note_text.endswith(text)
                         for note_page, note_text in note_texts)
            if not merged:
                kept.append(block)
        ordered[page] = kept
    return ordered


def _ref_text_contd_continuations(blocks):
    by_id = {block.get("id"): block for block in blocks
             if _is_int(block.get("id"))}
    continuations = {}
    for source in blocks:
        if source.get("type") != "text" or source.get("source_label") != "ref_text":
            continue
        target_id = source.get("contd", -1)
        if not _is_int(target_id) or target_id < 0:
            continue
        target = by_id.get(target_id)
        if (target is None or target.get("type") != "text"
                or target.get("source_label") != "ref_text"):
            continue
        if not _is_int(source.get("page")) or not _is_int(target.get("page")):
            continue
        if target["page"] != source["page"] + 1 or target_id != source["id"] + 1:
            continue
        continuations[source["id"]] = target
    return continuations


def _merge_verified_raw_note_continuations(pages, popo_blocks, deferred_note_ids=None,
                                           continuations=None):
    if continuations is None:
        continuations = _footnote_contd_continuations(
            popo_blocks, deferred_note_ids, allow_numbered_text=True)
    if not continuations:
        return pages
    raw_by_index = {}
    for page, blocks in pages.items():
        for block in blocks:
            index = str(block.get("_idx", ""))
            if not index:
                continue
            raw_by_index[index] = None if index in raw_by_index else (page, block)
    merged = {}
    consumed = set()
    for source in popo_blocks:
        target = continuations.get(source.get("id"))
        if target is None or target.get("id") in (deferred_note_ids or set()):
            continue
        source_match = re.search(r":(\d+)(?:\.fn\d+)?$", str(source.get("source_id", "")))
        target_match = re.search(r":(\d+)(?:\.fn\d+)?$", str(target.get("source_id", "")))
        if not source_match or not target_match:
            continue
        source_index, target_index = source_match.group(1), target_match.group(1)
        source_raw = raw_by_index.get(source_index)
        target_raw = raw_by_index.get(target_index)
        if source_raw is None or target_raw is None:
            continue
        source_page, source_block = source_raw
        target_page, target_block = target_raw
        if (source_page != source.get("page") or target_page != target.get("page")
                or source_block.get("type") not in ("page_footnote", "ref_text", "text")
                or target_block.get("type") not in ("text", "ref_text", "page_footnote")):
            continue
        if source_block.get("type") == "text" and source.get("type") != "text":
            continue
        source_text = (source_block.get("text") or "").strip()
        target_text = (target_block.get("text") or "").strip()
        if (not source_text or not target_text
                or source_index in merged or source_index in consumed
                or target_index in merged or target_index in consumed):
            continue
        merged[source_index] = dict(source_block, text=_dehyphen_join(source_text, target_text))
        consumed.add(target_index)
    if not merged:
        return pages
    ordered = {}
    for page, blocks in pages.items():
        kept = []
        for block in blocks:
            index = str(block.get("_idx", ""))
            if index in consumed:
                continue
            kept.append(merged.get(index, block))
        ordered[page] = kept
    return ordered


def _matter_label_key(text: str) -> str:
    return "".join(_visible_text(str(text or "")).split()).casefold()


def _same_matter_label(first: str, second: str) -> bool:
    left, right = _matter_label_key(first), _matter_label_key(second)
    return bool(left) and left == right


def _explicit_toc_source_title(matter: dict, blocks: list) -> str | None:
    """显式toc取首个有层级源标题；非ASCII还须与角色label压白同文。"""
    if matter.get("type") != "toc":
        return None
    try:
        start, end = int(matter.get("page_start")), int(matter.get("page_end"))
    except (TypeError, ValueError):
        return None
    candidates = [b for b in blocks if isinstance(b, dict)
                  and start <= (b.get("page") if b.get("page") is not None
                                else b.get("page_idx", -1) + 1) <= end]
    for block in candidates:
        text = str(block.get("content") or block.get("text") or "").strip()
        if not text:
            continue
        level = block.get("title_level", block.get("text_level"))
        if block.get("type") not in ("text", "paragraph") or level != 2:
            return None
        if text == "CONTENTS" and text.isascii():
            return text
        if not text.isascii() and _same_matter_label(text, matter.get("label")):
            return text
        return None
    return None


def _promote_matter_source_title(body: str, source_title: str = None) -> str:
    if not source_title:
        return body
    first = re.match(r'(\s*)<p(?: class="index-lines")?>(.*?)</p>', body, re.S)
    if (first and not re.search(r"[<>]", first.group(2))
            and _visible_text(first.group(2)).strip() == source_title):
        return (body[:first.start()] + first.group(1)
                + f"<h2>{source_title}</h2>" + body[first.end():])
    return body


_MATTER_ROLE_LABELS_EN = {"copyright": "Copyright", "dedication": "Dedication"}


def _matter_display_label(label: str, body: str, language: str = None,
                          source_title: str = None, matter_type: str = None) -> str:
    """英文书的纯ASCII页首源标题优先于中文角色label；其它形状保持原label。"""
    if language != "en" or not re.search(r"[\u4e00-\u9fff]", str(label)):
        return label
    if source_title:
        first = re.match(r'\s*<(h[1-6]|p)(?: class="index-lines")?>(.*?)</\1>', body, re.S)
        if (first and not re.search(r"[<>]", first.group(2))
                and _visible_text(first.group(2)).strip() == source_title):
            return source_title
        return label
    first = re.match(r"\s*<h([1-6])>(.*?)</h\1>", body, re.S)
    if not first or re.search(r"[<>]", first.group(2)):
        return _MATTER_ROLE_LABELS_EN.get(matter_type, label)
    source_title = _visible_text(first.group(2)).strip()
    if source_title and source_title.isascii():
        return source_title
    return _MATTER_ROLE_LABELS_EN.get(matter_type, label)


def _matter_content_with_label(label: str, body: str,
                               source_title: str = None,
                               matter_type: str = None) -> str:
    body = _promote_matter_source_title(body, source_title)
    """Avoid a synthetic duplicate only for an exact, leading source heading.

    Keep source HTML and nav labels intact. Attributes, earlier content, or any
    mismatch retain the existing synthetic heading rather than guessing CSS.
    显式toc的源标题须有层级证据且与角色label压白同文；其它matter保持原匹配。
    """
    first = re.match(r"\s*<h([1-6])>(.*?)</h\1>", body, re.S)
    if first:
        first_text = _visible_text(first.group(2))
        label_text = _visible_text(str(label))
        same_label = first_text == label_text
        if matter_type == "toc" and source_title:
            same_label = same_label or (
                first_text == source_title
                and _same_matter_label(first_text, label_text))
        if (not re.search(r"[<>]", first.group(2) + str(label))
                and label_text and same_label):
            return body
    return f"<h1>{label}</h1>\n" + body


def _render_pages_html(
    page_start: int,
    page_end: int,
    pages: dict,
    images_dir: str,
    noise_pages: set,
    chinese_punct: bool = False,
    translations: dict = None,
    merge: bool = True,
    workdir: str = "",
    binding_state: dict = None,
    preserve_notes_order: bool = False,
    popo_blocks: list = None,
    preserve_index_lines: bool = False,
    preserve_bibliography_contd: bool = False,
) -> str:
    """渲染指定页码范围的纯内容（无标题覆写，用于前页/后页/分隔页）。

    workdir：<workdir> 绝对路径；用于渲染 popo 注入的 image 块/表格图片兜底
    资产（前/后页的 popo-only 视觉块由 _prefer_popo_page_content 补入 pages）。

    merge=False 用于后页（索引/习题答案/积分表等"无标点短行成排"体裁
    是规则合并的误并重灾区，《必须保卫社会》索引与高等数学答案区实测
    命中），前页/分隔页引言为前言散文，正常合并。

    binding_state：脚注 binding 渲染状态（可选）。None = 旧行为逐字节不变；
    非 None 时走 _render_pages_html_bound（binding 注文在 marker 处渲染一次）。
    preserve_index_lines：显式索引后页保留原始换行；显式印刷目次前页在merge路径
    按普通来源块设置合并硬边界，不按内容猜条目。
    preserve_bibliography_contd：仅书目按已声明的ref_text续段合并渲染视图，不启用普通自动合并。"""
    if preserve_bibliography_contd:
        pages = _merge_verified_raw_note_continuations(
            pages, popo_blocks or [],
            continuations=_ref_text_contd_continuations(popo_blocks or []))
    if preserve_notes_order:
        pages = _suppress_merged_note_heading_lines(pages, popo_blocks or [])
        pages = _suppress_merged_note_continuations(pages, popo_blocks or [])
        pages = _merge_verified_raw_note_continuations(
            pages, popo_blocks or [],
            binding_state["deferred_note_ids"] if binding_state else None)
    pages = _restore_geometric_caption_order(pages)
    if binding_state is not None:
        return _render_pages_html_bound(
            page_start, page_end, pages, images_dir, noise_pages,
            chinese_punct, translations, merge, workdir, binding_state,
            preserve_notes_order, preserve_index_lines)
    html_parts = []
    part_blocks = []
    footnote_parts = []
    for pn in range(page_start, page_end + 1):
        if pn in noise_pages:
            continue
        for block in sorted(pages.get(pn, []), key=lambda item: not item.get('_matter_header_first')):
            btype = block.get("type", "")
            # 前后页页脚注：以前被当噪音整块丢弃（FIXLOG 069 / P5）；
            # 现在收集起来在本页范围末尾按注文渲染（内容不丢、不造悬空链接）。
            if btype == "page_footnote":
                rendered_fn = _render_page_footnote_html(
                    block, chinese_punct, translations,
                    preserve_source=preserve_notes_order)
                if rendered_fn:
                    if preserve_notes_order:
                        html_parts.append(rendered_fn)
                        part_blocks.append(block)
                    else:
                        footnote_parts.append(rendered_fn)
                continue
            # 前页/后页中跳过 title 块（直接渲染为段落）
            if btype == "title":
                text = _translation_of(block, translations) or block.get("text", "")
                if text.strip():
                    level = block.get("text_level", 0) or 1
                    tag = f"h{min(level + 1, 4)}"
                    html_parts.append(f"<{tag}>{_convert_latex_sup(text)}</{tag}>")
                    part_blocks.append(block)
                continue
            rendered = _render_block_to_html(block, images_dir, chinese_punct,
                                             translations, workdir)
            if (preserve_index_lines and btype in ("text", "paragraph")
                    and (merge or "\n" in (block.get("text") or ""))
                    and rendered.startswith("<p>")):
                rendered = rendered.replace("<p>", '<p class="index-lines">', 1)
            if block.get("_restored_footer_boundary") and rendered.startswith("<p>"):
                rendered = rendered.replace("<p>", '<p class="no_indent">', 1)
            if rendered:
                html_parts.append(rendered)
                part_blocks.append(block)
    if not merge:
        result = "\n".join(html_parts)
    else:
        result, n_merged = _merge_page_parts(html_parts, part_blocks)
        if n_merged:
            logger.info(f"  断段合并(前后页): {n_merged} 处")
    if footnote_parts:
        result += ('\n<aside class="footnotes"><hr/>'
                   + "".join(footnote_parts) + "</aside>")
    return result


def _render_pages_html_bound(page_start: int, page_end: int, pages: dict,
                             images_dir: str, noise_pages: set,
                             chinese_punct: bool, translations: dict,
                             merge: bool, workdir: str,
                             state: dict,
                             preserve_notes_order: bool = False,
                             preserve_index_lines: bool = False) -> str:
    """_render_pages_html 的 binding 消费路径（前页/后页/分隔页）。

    与旧路径差别只在：marker 块按 binding 生成 noteref；绑定注文在 marker 所在
    文件渲染一次（id + 每个 marker 一条回链），原位置抑制；未绑定注文仍按旧口径
    渲染（内容不丢、不造悬空链接）。旧路径不受影响（逐字节不变）。
    """
    call_id = _bind_next_call(state)
    html_parts = []
    part_blocks = []
    plain_footnotes = []   # 未被 binding 消费的页脚注块（旧口径渲染）
    claimed_notes = []     # 本文件认领的绑定注文（按首次认领顺序）

    def convert(text: str) -> str:
        text = _convert_latex_sup(text)
        if chinese_punct:
            text = _convert_punctuation(text)
        return text

    def claim(fragment: str, block: dict) -> str:
        block_id = block.get("_popo_id")
        if not _is_int(block_id):
            return fragment
        for binding in state["by_block"].get(block_id, []):
            hit = None
            for pattern in _binding_marker_patterns(binding["marker"]):
                pos = fragment.find(pattern)
                if pos >= 0:
                    hit = (pos, pattern)
                    break
            if hit is None:
                continue
            note_id = binding["note_block_id"]
            record = state["note_rec"].get(note_id)
            if record is not None:
                if record.get("call_id") != call_id:
                    # 已在别的文件渲染过：不造跨文件悬空链接（失败方向=不动作）
                    state["pending"].discard(note_id)
                    continue
                fn = record["fn"]
            else:
                note = state["notes"].get(note_id)
                if not isinstance(note, dict):
                    continue
                fn = {
                    "marker": note.get("marker") or binding["marker_core"],
                    "text": note["text"], "id": _next_fn_id(state),
                    "backlinks": [], "claimed": True, "bound": note_id,
                }
                state["note_rec"][note_id] = {"fn": fn, "call_id": call_id}
                state["pending"].discard(note_id)
                claimed_notes.append(fn)
            ref_id = _next_fn_id(state)
            fn["backlinks"].append((f"fnref_{ref_id}", fn["marker"]))
            pos, pattern = hit
            link = (f'<a epub:type="noteref" id="fnref_{ref_id}" '
                    f'href="#fn_{fn["id"]}">{pattern}</a>')
            fragment = (fragment[:pos] + link
                        + fragment[pos + len(pattern):])
        return fragment

    for pn in range(page_start, page_end + 1):
        if pn in noise_pages:
            continue
        for block in sorted(pages.get(pn, []), key=lambda item: not item.get('_matter_header_first')):
            btype = block.get("type", "")
            if btype == "page_footnote":
                block_id = block.get("_popo_id")
                if (_is_int(block_id)
                        and block_id in state["deferred_note_ids"]):
                    continue        # 绑定注文：到 marker 所在单元渲染
                if (_normalize(block.get("text") or "")
                        in state["deferred_texts"]):
                    continue        # bbox 没对上但文本=绑定注文：抑制防重复
                if preserve_notes_order:
                    rendered_fn = _render_page_footnote_html(
                        block, chinese_punct, translations, preserve_source=True)
                    if rendered_fn:
                        html_parts.append(rendered_fn)
                        part_blocks.append(block)
                else:
                    plain_footnotes.append(block)
                continue
            if btype == "title":
                text = (_translation_of(block, translations)
                        or block.get("text", ""))
                if text.strip():
                    level = block.get("text_level", 0) or 1
                    tag = f"h{min(level + 1, 4)}"
                    rendered = claim(_convert_latex_sup(text), block)
                    html_parts.append(f"<{tag}>{rendered}</{tag}>")
                    part_blocks.append(block)
                continue
            rendered = _render_block_to_html(block, images_dir, chinese_punct,
                                             translations, workdir)
            if (preserve_index_lines and btype in ("text", "paragraph")
                    and (merge or "\n" in (block.get("text") or ""))
                    and rendered.startswith("<p>")):
                rendered = rendered.replace("<p>", '<p class="index-lines">', 1)
            if block.get("_restored_footer_boundary") and rendered.startswith("<p>"):
                rendered = rendered.replace("<p>", '<p class="no_indent">', 1)
            if rendered:
                html_parts.append(claim(rendered, block))
                part_blocks.append(block)

    if not merge:
        result = "\n".join(html_parts)
    else:
        result, n_merged = _merge_page_parts(html_parts, part_blocks)
        if n_merged:
            logger.info(f"  断段合并(前后页): {n_merged} 处")
    footnote_parts = []
    for block in plain_footnotes:
        rendered_fn = _render_page_footnote_html(block, chinese_punct,
                                                 translations)
        if rendered_fn:
            footnote_parts.append(rendered_fn)
    for fn in claimed_notes:
        footnote_parts.append(_bound_note_item_html(fn, convert))
    if footnote_parts:
        result += ('\n<aside class="footnotes"><hr/>'
                   + "".join(footnote_parts) + "</aside>")
    return result


# ── Popo 引擎渲染 ─────────────────────────────────────────────

def _body_range(structure: dict, total_pages: int) -> tuple:
    """正文页码范围：front_matter 之后 ~ back_matter 之前

    泛名 outline 条目（'Part I'/'Chapter 1'）的页码是确定性结构真值：
    LLM 前页分类波动把分区扉页误划入 front_matter 时（病例 022 二轮
    CM 实测 body_start 24 吞掉 p22 的 PART I 分区），按泛名条目的最小
    页码回收正文起点。"""
    start = 1
    for fm in structure.get("front_matter", []):
        try:
            start = max(start, int(fm.get("page_end", 0)) + 1)
        except (TypeError, ValueError):
            pass
    try:
        from stage2_common import _GENERIC_OUTLINE_RE
        outline_pages = [
            int(e["page"]) for e in structure.get("toc_entries", [])
            if structure.get("toc_source") == "outline"
            and _GENERIC_OUTLINE_RE.match((e.get("text") or "").strip())
            and str(e.get("page") or "").isdigit()
        ]
        if outline_pages:
            start = min(start, min(outline_pages))
    except Exception:
        pass
    end = total_pages
    for bm in structure.get("back_matter", []):
        try:
            ps = int(bm.get("page_start", 0))
        except (TypeError, ValueError):
            continue
        if ps > 0:
            end = min(end, ps - 1)
    return start, max(end, start)


def _footnote_contd_continuations(blocks, deferred_note_ids=None, allow_numbered_text=False):
    deferred = deferred_note_ids or set()
    by_id = {block.get("id"): block for block in blocks
             if _is_int(block.get("id"))}
    continuations = {}
    for source in blocks:
        if (source.get("type") != "page_footnote"
                and not (allow_numbered_text and source.get("type") == "text"
                         and _fn_marker_of(source.get("content")))) \
                or source.get("id") in deferred:
            continue
        target_id = source.get("contd", -1)
        if not _is_int(target_id) or target_id < 0:
            continue
        target = by_id.get(target_id)
        if target is None or target.get("type") != "text":
            continue
        if not _is_int(source.get("page")) or not _is_int(target.get("page")):
            continue
        if target["page"] != source["page"] + 1 or target_id != source["id"] + 1:
            continue
        from popo.inference import merge_rules
        if not merge_rules(source.get("content"), target.get("content")):
            continue
        target_text = (target.get("content") or "").lstrip()
        if (target_text[:1].isupper()
                and not (_has_unclosed_quote(source.get("content") or "")
                         or re.search(r"\bthe$", (source.get("content") or "").rstrip(), re.I))):
            continue
        if _fn_marker_of(target.get("content")):
            continue
        continuations[source["id"]] = target
    return continuations


def _contd_following_text(blocks, index, contd_targets):
    for block in blocks[index + 1:]:
        btype = block.get("type", "text")
        if btype in ("page_footnote", "image_caption", "table_caption",
                     "image_footnote", "table_footnote"):
            continue
        if btype == "table" or (btype == "title" and block.get("level", -1) > 0):
            return ""
        text = (block.get("content") or "").strip()
        if text:
            return text if block.get("id") in contd_targets else ""
    return ""


def _contd_inline_image_ok(open_para, target_text):
    if not open_para or not target_text:
        return False
    text = _visible_text(open_para).rstrip()
    following = _visible_text(target_text).lstrip()
    if not text or text.endswith("-"):
        return False
    abbreviated_word = (
        text.endswith(("（周）", "(周)"))
        and following.startswith("礼")
        and not _SENTENCE_END.search(re.sub(r"[（(]周[）)]$", "", text).rstrip())
    )
    if abbreviated_word:
        return True
    if _SENTENCE_END.search(text):
        return False
    return _should_merge(open_para, target_text)


def _dehyphen_join(left: str, right: str) -> str:
    """跨页段落拼接：处理英文断词连字符与词间空格"""
    if left.endswith("-") and right[:1].isascii() and right[:1].isalpha():
        return left[:-1] + right
    if left.endswith("?") and right[:1].isascii() and right[:1].isalpha():
        return left + " " + right
    if (_NUMERIC_SUP_JOIN_END.search(left)
            and _visible_text(right)[:1].isascii()
            and _visible_text(right)[:1].isalpha()):
        return left + " " + right.lstrip()
    if left and right:
        # 两边都是 ASCII 字母/数字 → 补空格；含 CJK → 直接连
        if (left[-1].isascii() and left[-1].isalnum()
                and right[0].isascii() and right[0].isalnum()):
            return left + " " + right
    return left + right


def _build_toc_lookup(toc_entries: list) -> dict:
    """目录条目 → 查找表：归一化文本 → 清理后的展示文本（去页码/点线）"""
    lookup = {}
    for e in toc_entries or []:
        raw = (e.get("text") or "").strip()
        if not raw:
            continue
        display = re.sub(r'[\s.…·_/／—–]+\d+\s*$', '', raw).strip()
        key = _normalize(display)
        if key and key not in lookup:
            lookup[key] = display
    return lookup


def _enrich_title(title: str, toc_lookup: dict) -> str:
    """裸标题（'第一章'）→ 目录完整标题（'第一章 蠢材的天堂'）。

    精确归一化匹配直接采用；否则取以裸标题为前缀的最长目录条目。
    无匹配则保留原标题。
    """
    key = _normalize(title)
    if not key or not toc_lookup:
        return title
    best = None
    for k, display in toc_lookup.items():
        if k == key:
            return display
        if k.startswith(key) and len(k) > len(key):
            if best is None or len(k) > len(best[0]):
                best = (k, display)
    return best[1] if best else title


# ── 风格通道（style channel）：语义风格的容器渲染 ──────────────
#
# popo block 的可选字段 style/style_group（契约见 popo/styles.py +
# docs/BCA-风格词汇.md）。本循环只认白名单风格；未知/无字段 = 普通段落
# （旧产物零变化）。已实现：
#   - epigraph（成组容器 div.epigraph + 逐行 p）；
#   - code_block（单块行保留 <pre class="code-block">，grouped=False）。
# 其余风格在注册表里留位置——白名单有、映射没有的风格回退普通段落，
# 失败方向 = 不动作（不套错样式、不丢内容）。

# 成组渲染的风格 → CSS class（容器 div，行 class = f"{cls}-line"）
_STYLE_CONTAINERS = {
    "epigraph": "epigraph",
}

# 单块渲染的风格（popo.styles.STYLES[*]["grouped"] is False）→ (标签, CSS class)
# 每个块独立成块，相邻块不合并（代码/式子行之间不能被并段）。
_SINGLE_BLOCK_STYLES = {
    "code_block": ("pre", "code-block"),
}


def _escape_html_text(s: str) -> str:
    """HTML 文本节点转义（& < >）——<pre> 内的代码/式子内容原样显示用。"""
    return (s.replace("&", "&amp;").replace("<", "&lt;")
             .replace(">", "&gt;"))


_POPO_INLINE_TAG_RE = re.compile(
    r'(<div class="mineru-algorithm" style="white-space: pre-wrap; font-family:monospace;">.*?</div>|</?(?:sup|sub)>)',
    re.S,
)


def _escape_popo_text(s: str) -> str:
    parts = _POPO_INLINE_TAG_RE.split(_html.unescape(s))
    return "".join(part if index % 2 else _escape_html_text(part)
                   for index, part in enumerate(parts))

# XML 属性值里非法的 C0 控制字符（写侧契约不校验 group 内容；坏字符
# 会毁掉整章 XHTML，失败方向=剥掉坏字符继续渲染，不丢行内容）
_CTRL_ATTR_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def _style_container_html(style: str, group, lines: list) -> str:
    """一组同 (style, group) 文本块 → 一个风格容器 HTML。

    lines: [(block, 段内 HTML)]，按渲染顺序在此函数内定序（epigraph 读序）。
    单块风格（code_block）→ 每行一块 <pre>（不合并）；未登记容器的合法
    风格 → 逐行普通 <p>（内容不丢、不套样式）。
    """
    single = _SINGLE_BLOCK_STYLES.get(style)
    if single is not None:
        tag, cls = single
        return "".join(f'<{tag} class="{cls}">{seg}</{tag}>' for _b, seg in lines)
    cls = _STYLE_CONTAINERS.get(style)
    if not cls:
        return "".join(f"<p>{seg}</p>" for _b, seg in lines)
    ordered = _epigraph_ordered_lines(lines) if style == "epigraph" else list(lines)
    attr = ""
    if group:
        safe_group = _CTRL_ATTR_RE.sub("", str(group))
        if safe_group:
            attr = f' data-style-group="{_escape_attr(safe_group)}"'
    inner = "".join(f'<p class="{cls}-line">{seg}</p>' for _b, seg in ordered)
    return f'<div class="{cls}"{attr}>{inner}</div>'


def _epigraph_ordered_lines(lines: list) -> list:
    """组内读序：全部块同页且 bbox 都是数值时按 bbox[1] (y0) 升序，否则保持块序。

    p212 实测：OCR 块序与垂直读序相反（742,743,744,745 实际垂直序
    742,743,745,744）。失败方向 = 保持块序（不满足前提绝不重排）。
    """
    if len(lines) < 2:
        return list(lines)
    if len({b.get("page") for b, _seg in lines}) != 1:
        return list(lines)
    ys = []
    for b, _seg in lines:
        bbox = b.get("bbox")
        if not isinstance(bbox, (list, tuple)) or len(bbox) < 2:
            return list(lines)
        y0 = bbox[1]
        if isinstance(y0, bool) or not isinstance(y0, (int, float)) \
                or not math.isfinite(y0):
            return list(lines)
        ys.append(y0)
    order = sorted(range(len(lines)), key=lambda i: (ys[i], i))
    return [lines[i] for i in order]


def _indented_source_line_ids(blocks):
    """返回有完整缩进单行组证据的块id；任一条件或显式contd缺失即不动作。"""
    def geometry(block):
        bbox = block.get("bbox")
        if not isinstance(bbox, (list, tuple)) or len(bbox) != 4:
            return None
        try:
            if any(isinstance(value, bool) for value in bbox):
                return None
            values = [float(value) for value in bbox]
        except (TypeError, ValueError):
            return None
        if not all(math.isfinite(value) for value in values):
            return None
        if any(abs(value) > 1.5 for value in values):
            values = [value / 1000 for value in values]
        if not all(0 <= value <= 1 for value in values):
            return None
        if values[0] > values[2] or values[1] > values[3]:
            return None
        return values

    def line_geometry(block):
        if (block.get("type") not in ("text", "paragraph")
                or block.get("level", -1) > 0
                or block.get("source_label", "text") not in ("text", "paragraph")
                or not (block.get("content") or "").strip()):
            return None
        bbox = geometry(block)
        if bbox is None or not 0.005 <= bbox[3] - bbox[1] <= 0.04:
            return None
        return bbox

    result = set()
    index = 0
    while index < len(blocks):
        bbox = line_geometry(blocks[index])
        if bbox is None:
            index += 1
            continue
        page = blocks[index].get("page")
        end = index + 1
        while end < len(blocks):
            other = line_geometry(blocks[end])
            previous = geometry(blocks[end - 1])
            if (other is None or blocks[end].get("page") != page
                    or abs(other[0] - bbox[0]) > 0.008
                    or not 0 <= other[1] - previous[3] <= 0.06):
                break
            end += 1
        run = blocks[index:end]
        if len(run) >= 3 and all(block.get("contd", -1) == -1 for block in run):
            boxes = [geometry(block) for block in run]
            x0 = min(box[0] for box in boxes)
            x1 = max(box[2] for box in boxes)
            ids = [block.get("id") for block in run]
            valid_ids = all(isinstance(block_id, int) and not isinstance(block_id, bool)
                            for block_id in ids)
            for neighbor in (blocks[index - 1] if index else None,
                             blocks[end] if end < len(blocks) else None):
                if (neighbor is None or neighbor.get("page") != page
                        or neighbor.get("type") not in ("text", "paragraph")):
                    continue
                anchor = geometry(neighbor)
                if (valid_ids and anchor is not None
                        and anchor[0] <= x0 - 0.02 and anchor[2] >= x1 + 0.03):
                    result.update(ids)
                    break
        index = end
    return result


def _render_popo_body(popo_blocks: list, content_list: list,
                      body_start: int, body_end: int,
                      chinese_punct: bool, default_title: str,
                      toc_entries: list = None,
                      translations: dict = None,
                      images_dir: str = "",
                      workdir: str = "",
                      binding_state: dict = None,
                      footnote_bindings: dict = None,
                      heading_attachments: list = None,
                      heading_diagnostics: list = None, note_section_scopes: dict = None,
                      preserve_notes_order: bool = False,
                      preserve_ref_text_blocks: bool = False,
                      preserve_back_cover_blocks: bool = False,
                      preserve_index_blocks: bool = False) -> list:
    """线性遍历 Popo 标注 blocks，按层级切成 编(divider)/章(chapter) 单元。

    返回 units 列表：
      {"kind": "divider"|"chapter", "title": str, "level": int,
       "parts": [html...], "subs": [(level, title, anchor)]}

    应用的 Popo 标注：
    - title + level → 编/章边界或章内子标题（h{level}，带锚点）
    - source_label=header 的原始页眉不进入正文渲染；已锚定的 title 例外；
      合法 heading_attachment 仍独立前置
    - contd → 跨页段落拼接（目标块并入上一段；两个精确CIP首行标签不跨此关系）
    - table_merge → 跨页表格已合并（merge_cross_page_tables）
    - image 关联 → caption/footnote 挂到所属图表下；小幅Popo资产保留合法bbox宽度供TeX
    - 阶段1：image 块 asset（workdir 内相对路径）→ images/<文件名>；
      table 块 render_as_image → 整表输出图片（primary_block_id 处只渲染一次，
      同组其余块跳过；caption/footnote 按 block_ids 收齐，不丢内容）
    - 脚注 binding（可选）：binding 中的 marker 优先转 noteref（含标题内
      marker）；注文在 marker 所在单元渲染一次。无 binding = 旧行为。

    binding_state：跨 front/body/back 渲染调用共享的状态（由
    _prepare_footnote_bindings 构建；含"已渲染注文"与恢复用的 pending）。
    footnote_bindings：单测便利入口——传归一化 binding 时本函数自建局部 state。
    note_section_scopes：build_units 提供的章末注节范围；命中单元的未绑定注文
    在 MD/TeX 原位发射，普通同页脚注仍按旧末尾兜底。
    preserve_notes_order：显式后页 Notes 的未绑定注文也按原位置与原编号发射；其中普通text来源的编号块不参与自动回捞合并，合法显式contd保持；
    绑定注文与普通同页脚注的既有路径不变。
    preserve_ref_text_blocks：显式bibliography中的ref_text不走自动规则合并；
    显式contd的合法跨页续接和其他source_label不变；无contd的恢复footer不自动续接。
    有完整同页缩进单行组证据时，不按ASCII逗号或英文小写续行自动合并；冒号、断引、显式contd及中文分号列表路径不变。
    preserve_back_cover_blocks：显式封底后页保留文本源块边界，合法显式contd仍可合并。
    preserve_index_blocks：显式索引的普通text源块不走自动回捞合并，合法显式contd保持。

    """
    popo_blocks = _restore_popo_caption_order(popo_blocks)
    from popo.table_merge_utils import merge_cross_page_tables
    from popo.styles import (block_style, block_style_group,
                             style_is_grouped)
    from heading_attachments import resolve_heading_attachments, heading_unit_levels

    attachment_state = resolve_heading_attachments(
        popo_blocks, heading_attachments, body_start, body_end, toc_entries, workdir,
        footnote_bindings or ({"bindings": binding_state["bindings"]} if binding_state else None))
    if heading_diagnostics is not None:
        heading_diagnostics.extend(attachment_state["pending"])
    for pending in attachment_state["pending"]:
        logger.warning("heading_attachment pending: %s", pending["reason"])
    heading_leads = attachment_state["by_target"]

    blocks = [b for b in popo_blocks
              if body_start <= b.get("page", 0) <= body_end
              and b.get("id") not in attachment_state["source_ids"]
              and (b.get("source_label") != "header"
                   or (b.get("type") == "title" and b.get("_anchored") is True))]
    blocks = merge_cross_page_tables(blocks)

    # 脚注 binding（可选）：只消费预校验通过的条目；无 binding 时全程不动作。
    if binding_state is None and footnote_bindings:
        binding_state = _prepare_footnote_bindings(
            footnote_bindings, popo_blocks, translations)
    bind_call_id = _bind_next_call(binding_state) if binding_state else 0

    # contd 目标集合：id 在其中的块是上一段的跨页延续；未解析关系不做自动拼接
    contd_block_ids = {b.get("id") for b in blocks}
    unresolved_contd_sources = {
        b.get("id") for b in blocks
        if b.get("contd", -1) >= 0 and b.get("contd") not in contd_block_ids}
    contd_targets = {b["contd"] for b in blocks if b.get("contd", -1) >= 0}

    # popo block id → MinerU 图片文件名（经 source_id 映射回 content_list）
    img_lookup = {}
    for b in blocks:
        if b.get("type") != "image":
            continue
        try:
            idx = int(str(b.get("source_id", "")).rsplit(":", 1)[1])
            src = content_list[idx]
            img_path = src.get("img_path", "") or src.get("image_path", "")
            if img_path:
                img_lookup[b["id"]] = Path(img_path).name
        except (ValueError, IndexError, TypeError):
            pass

    # caption/footnote 两阶段：先收集关联到视觉块的，孤儿按普通段落渲染
    caption_types = ("image_caption", "table_caption")
    footnote_types = ("image_footnote", "table_footnote")
    caption_map = {}
    footnote_map = {}
    for b in blocks:
        btype = b.get("type", "")
        text = (b.get("content") or "").strip()
        if not text:
            continue
        target = b.get("image", -1)
        text = _translation_of(b, translations) or text
        if btype in caption_types and target >= 0:
            caption_map.setdefault(target, []).append((b, text))
        elif btype in footnote_types and target >= 0:
            footnote_map.setdefault(target, []).append(text)

    def convert(text: str) -> str:
        text = _convert_latex_sup(_escape_popo_text(text))
        if chinese_punct:
            text = _convert_punctuation(text)
        return text

    def _note_text_with_continuation(block):
        text = (block.get("content") or "").strip()
        if not text:
            return ""
        continuation = footnote_continuations.get(block.get("id"))
        if continuation is None:
            return text
        continuation_text = _translation_of(continuation, translations) \
            or (continuation.get("content") or "").strip()
        return _dehyphen_join(text, continuation_text)

    # 页脚注收集：page → [{marker, text, claimed}]（type=page_footnote 的块）
    page_fn_map = {}
    footnote_continuations = _footnote_contd_continuations(
        blocks, binding_state["deferred_note_ids"] if binding_state else None)
    contd_target_ids = {target["id"] for target in footnote_continuations.values()}
    n_bound_deferred = 0
    for b in blocks:
        if b.get("type") != "page_footnote":
            continue
        if binding_state and b.get("id") in binding_state["deferred_note_ids"]:
            # binding 注文：到 marker 所在单元渲染一次（原位置抑制）
            n_bound_deferred += 1
            continue
        t = _note_text_with_continuation(b)
        if not t:
            continue
        if ((preserve_notes_order or (note_section_scopes or {}).get(b.get("id")) == "chapter_end")
                and not (binding_state and b.get("id") in binding_state["deferred_note_ids"])):
            continue
        page_fn_map.setdefault(b.get("page", 0), []).append({
            "marker": _fn_marker_of(t),
            "text": _translation_of(b, translations) or t,
            "claimed": False, "id": None, "backlink": None,
        })
    n_page_footnotes = sum(len(v) for v in page_fn_map.values())
    if footnote_continuations:
        logger.info("  跨页注文续接并入: %d 处", len(footnote_continuations))
    if n_page_footnotes:
        logger.info(f"  页脚注: {n_page_footnotes} 条待锚定")
    if n_bound_deferred:
        logger.info(f"  脚注 binding: {n_bound_deferred} 条注文延迟到 marker 处渲染")

    # 层级 → spine/partition：优先用目录条目的用词形状（绝对真值），
    # 无目录信息时回退到正文顶层标题的用词启发式。
    # 注意：Popo 的 level 只有相对意义，不能假设绝对层级。
    partition_level, spine_level = heading_unit_levels(blocks, toc_entries)
    logger.info(
        f"  Popo 层级: partition={partition_level}, spine={spine_level}"
    )

    # nav 深度上限（NAV_MAX_DEPTH=3）：章占 nav 第 1 层；无「编」时还可收
    # 两级子标题（节=h3、小节=h4），有「编」时编/章已占 2 层、只收 1 级。
    # 更深标题照常渲染 h5/h6（正文标题层级保留），只是不进 nav。
    max_sub_rel = NAV_MAX_DEPTH - 1 - (1 if partition_level is not None else 0)

    units = []
    cur = None
    open_para = None
    open_page = 0       # open_para 末段的页码（跨页/同页规则合并判定用）
    open_source = None  # 最近文本块，区分当前断引与更早块的未闭合引号／括号
    open_block_id = None  # 最近文本块id，未解析contd不得向后续自动拼接
    open_footer_boundary = False
    open_chain = 0      # open_para 的规则合并链长（contd 标注合并不计）
    rule_merged = [0]   # 规则回捞合并计数（日志用）
    source_line_ids = _indented_source_line_ids(blocks)
    toc_lookup = _build_toc_lookup(toc_entries)
    prev_unit_key = None  # 上一个编/章单元的归一化标题（查重）
    fn_counter = [0]      # 脚注序号（legacy 无 binding：沿用旧局部编号）
    last_page = 0         # 当前遍历到的页码（未锚定脚注的清扫水位）

    def _alloc_fn_id() -> int:
        """脚注 id 分配。binding 模式 = 共享全局序号（跨 front/body/back、
        跨 md 单元唯一）；legacy 模式 = 旧局部序号（输出逐字节不变）。"""
        if binding_state is not None:
            return _next_fn_id(binding_state)
        fn_counter[0] += 1
        return fn_counter[0]

    def _similar(a, b):
        """相邻单元标题判重：归一化相同，或双侧均多字符且互为包含
        （'4 Karen's Story' vs '4. Karen's Story' 仅标点之差——
        病例 Feeling Great 跨页近似重复双双进 nav）；单侧单字符不吞章。
        可识别且不同的章号不按包含判重，避免整十章被下一章吞并。"""
        def _chapter_number(text):
            s = (text or "").strip().casefold()
            match = re.match(r"^chapter\s*([a-z]+(?:-[a-z]+)?|\d+)\b", s)
            if match:
                token = match.group(1)
                if token.isdigit():
                    return int(token)
                values = {
                    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
                    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
                    "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14,
                    "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18,
                    "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40,
                    "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80,
                    "ninety": 90,
                }
                parts = token.split("-")
                if len(parts) == 1:
                    return values.get(token)
                if len(parts) == 2 and parts[0] in values and parts[1] in values:
                    return values[parts[0]] + values[parts[1]]
                return None
            match = re.match(r"^第?([零〇一二三四五六七八九十两]+)(?:章)?", s)
            if not match:
                return None
            token = match.group(1)
            digits = {"零": 0, "〇": 0, "一": 1, "二": 2, "两": 2, "三": 3,
                      "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
            if token in digits:
                return digits[token]
            if token.count("十") == 1:
                left, right = token.split("十")
                if (not left or left in digits) and (not right or right in digits):
                    return digits.get(left, 1) * 10 + digits.get(right, 0)
            return None
        a_number, b_number = _chapter_number(a), _chapter_number(b)
        if a_number is not None and b_number is not None and a_number != b_number:
            return False
        def _k(s):
            return re.sub(r"[^\w一-鿿]", "", s or "").casefold()
        a, b = _k(a), _k(b)
        if min(len(a), len(b)) == 1:
            return a == b
        return a and b and (a in b or b in a)

    def claim_footnotes(seg: str, page: int) -> str:
        """把 seg 中能锚定的脚注标记替换为 noteref 链接，脚注挂到当前单元"""
        for fn in page_fn_map.get(page, []):
            if fn["claimed"] or not fn["marker"]:
                continue
            mark = fn["marker"]
            # 上标形式 <sup>a</sup> 必试；圈码标记才退化裸匹配，ASCII 字母/数字
            # 标记只允许上标（防误伤正文）。注意必须用 isascii 限定：
            # ① 等圈码的 Unicode 类别是数字，isalnum() 判定为 True，
            # 若用裸 isalnum() 圈码永远进不了裸匹配分支（VLM 引擎病例）。
            patterns = [f"<sup>{mark}</sup>"]
            if mark and not (mark[0].isascii() and mark[0].isalnum()):
                patterns.append(mark)
            for pat in patterns:
                pos = seg.find(pat)
                # binding 已在该位置生成 noteref 时不得二次包裹（否则嵌套 <a>
                # 被解析器拆坏：空链接 + 丢失内层引用）。仅 binding 激活时守卫，
                # 旧路径逐字节不变。
                while pos >= 0 and binding_state:
                    prev_open = seg.rfind("<a ", 0, pos)
                    prev_close = seg.rfind("</a>", 0, pos)
                    if (prev_open > prev_close
                            and seg.find("</a>", pos) >= 0):
                        pos = seg.find(pat, pos + len(pat))
                        continue
                    break
                if pos < 0:
                    continue
                n = _alloc_fn_id()
                link = (f'<a epub:type="noteref" id="fnref_{n}" '
                        f'href="#fn_{n}">{pat}</a>')
                seg = seg[:pos] + link + seg[pos + len(pat):]
                fn["claimed"] = True
                fn["id"] = n
                fn["backlink"] = f"fnref_{n}"
                cur.setdefault("fn_list", []).append(fn)
                break
        return seg

    def claim_binding(seg: str, block: dict, unit: dict,
                      claimed_refs: list = None) -> str:
        """binding 优先：把该块绑定的 marker 换成 noteref（未绑定 marker 留给
        claim_footnotes 旧规则兜底）。注文在该 marker 所在单元渲染一次；
        多个 marker → 同一注文 = 同一目标 id + 多条回链。

        claimed_refs：可选输出 [(noteref_id, fn_id)]，供标题 marker 的 md
        引用（标题 HTML 不在单元 parts 里，md 需要单独补 [^id]）。

        block 已被 mark 过（同 note 已在别的单元/文件渲染）时不动作——绝不造
        跨文件悬空链接（失败方向=不动作）。
        """
        if not binding_state:
            return seg
        block_id = block.get("id")
        bindings = (binding_state["by_block"].get(block_id)
                    if _is_int(block_id) else None)
        if not bindings:
            return seg
        for binding in bindings:
            hit = None
            for pattern in _binding_marker_patterns(binding["marker"]):
                pos = seg.find(pattern)
                if pos >= 0:
                    hit = (pos, pattern)
                    break
            if hit is None:
                continue
            note_id = binding["note_block_id"]
            record = binding_state["note_rec"].get(note_id)
            if record is not None:
                if record.get("unit") is not unit:
                    # 同一注文已在别的单元/文件渲染：此处不再造第二条链接
                    continue
                fn = record["fn"]
            else:
                note = binding_state["notes"].get(note_id)
                if not isinstance(note, dict):
                    continue
                fn = {
                    "marker": (note.get("marker")
                               or binding.get("marker_core") or "※"),
                    "text": note["text"], "id": _alloc_fn_id(),
                    "backlinks": [], "claimed": True,
                    "bound": note_id,
                }
                binding_state["note_rec"][note_id] = {
                    "fn": fn, "unit": unit, "call_id": bind_call_id,
                }
                binding_state["pending"].discard(note_id)
                unit.setdefault("fn_list", []).append(fn)
            ref_id = _alloc_fn_id()
            fn["backlinks"].append((f"fnref_{ref_id}", fn["marker"]))
            pos, pattern = hit
            link = (f'<a epub:type="noteref" id="fnref_{ref_id}" '
                    f'href="#fn_{fn["id"]}">{pattern}</a>')
            seg = seg[:pos] + link + seg[pos + len(pattern):]
            if claimed_refs is not None:
                claimed_refs.append((f"fnref_{ref_id}", fn["id"]))
        return seg

    def _claim_title_binding(unit: dict, block: dict, display: str):
        """章/编标题：binding marker → 单元正文标题 noteref（nav/<title> 仍用
        title_display，不含链接）。只在确有 binding 命中时设置 title_html，
        无 binding 时单元结构与旧版完全一致（逐字节不变）。"""
        if not binding_state:
            return
        converted = _convert_latex_sup(display)
        refs = []
        claimed = claim_binding(converted, block, unit, claimed_refs=refs)
        if claimed != converted:
            unit["title_html"] = claimed
            if refs:
                # md 标题引用清单（标题 HTML 不在 unit["parts"]，md 需补 [^id]）
                unit["title_noteref_ids"] = [fn_id for _ref, fn_id in refs]

    def flush_footnotes(before_page: int | None = None):
        """单元收尾：渲染章末尾注（含未锚定的兜底，绝不丢内容）。
        before_page 只收尾该页**之前**的脚注——同页脚注的锚点可能在本页
        后段才处理（页中新开章/节时若提前冲走，锚定必失败，病例 033）；
        None=全书收尾，全部冲走。"""
        if cur is None:
            return
        limit = before_page if before_page is not None else 10**9
        # 未锚定的脚注：凡页码低于水位的，随本单元一并收尾
        for page in sorted(page_fn_map):
            if page >= limit:
                break
            for fn in page_fn_map[page]:
                if not fn["claimed"]:
                    fn["claimed"] = True
                    cur.setdefault("fn_list", []).append(fn)
        fns = cur.get("fn_list", [])
        if not fns:
            return
        items = []
        for fn in fns:
            fn_text = _strip_note_marker_prefix(fn["text"], fn.get("marker"))
            if fn.get("backlinks"):
                # binding 注文：每个 marker 一条回链（同一注文只渲染一次）
                back = "".join(
                    f'<a href="#{_escape_attr(ref_id)}">'
                    f'{_escape_attr(label or "※")}</a> '
                    for ref_id, label in fn["backlinks"])
                fid = f' id="fn_{fn["id"]}"'
            elif fn.get("id"):
                back = (f'<a href="#{fn["backlink"]}">{fn["marker"] or "※"}</a> ')
                fid = f' id="fn_{fn["id"]}"'
            else:
                back = f'{fn["marker"]} ' if fn["marker"] else ""
                fid = ""
            items.append(
                f'<p class="footnote"{fid}>{back}{_mathmlify(convert(fn_text))}</p>')
        cur["parts"].append(
            '<aside class="footnotes"><hr/>' + "".join(items) + "</aside>")
        cur["fn_list"] = []

    def flush_para():
        nonlocal open_para, open_page, open_source, open_chain, pending_decorations
        nonlocal open_block_id, open_footer_boundary
        if open_para and cur is not None:
            cur["parts"].append(f"<p>{open_para}</p>")
        if cur is not None and pending_decorations:
            cur["parts"].extend(pending_decorations)
            pending_decorations.clear()
        open_para = None
        open_page = 0
        open_source = None
        open_block_id = None
        open_footer_boundary = False
        open_chain = 0

    def ensure_unit():
        nonlocal cur
        if cur is None:
            cur = {"kind": "chapter", "title": default_title,
                   "title_display": _display_title(default_title),
                   "level": spine_level, "parts": [], "subs": [], "fn_list": []}
            units.append(cur)

    # 风格通道：连续同 (style, style_group) 的文本类块合成一个容器。
    # 只有白名单风格（popo.styles.normalize_style）才进组；未知/无字段 =
    # 普通段落（旧产物零变化）。
    styled = None  # None 或 {"key": (style, group), "lines": [(block, seg)]}

    def style_key_of(block, btype: str, text: str):
        """该块的有效风格分组键；非文本类/未知风格/空文本 → None（普通段落）。

        契约（popo/styles.py）：grouped=False 的风格（code_block）忽略
        style_group、单块自成一块；其余风格缺省/空/超长 style_group = 无组
        = **单块自成一组**，不与相邻同风格块合并。id 仅作单块键，保证相邻
        块不相等。
        """
        if btype not in ("", "text", "paragraph") or not text:
            return None
        style = block_style(block)
        if style is None:
            return None
        if not style_is_grouped(style):
            return (style, None, id(block))
        group = block_style_group(block)
        if group is None:
            return (style, None, id(block))
        return (style, group)

    def flush_style():
        """收束已收集的风格行。被 title/图片/表格/页脚注/unit 边界/异组
        打断时先调用：已收集内容以容器渲染，绝不丢行。"""
        nonlocal styled
        if styled is None:
            return
        style, group = styled["key"][0], styled["key"][1]
        if cur is not None:
            cur["parts"].append(
                _style_container_html(style, group, styled["lines"]))
        styled = None

    def render_style_text(b: dict, style: str) -> str:
        """风格行的文本转换路径。

        - 成组风格（epigraph）：与普通文本块完全一致（内容零改：译文/标点/
          上标/脚注锚定/mathml 同路径）；
        - 单块行保留风格（code_block）：内容原样、仅 HTML 转义—不翻译、不转
          标点、不做 mathml（代码/式子不能被改写），换行原样交给 <pre>。
        """
        if style in _SINGLE_BLOCK_STYLES:
            return _escape_html_text(b.get("content") or "")
        raw = _translation_of(b, translations) or (b.get("content") or "").strip()
        seg = convert(raw)
        seg = claim_binding(seg, b, cur)
        seg = claim_footnotes(seg, b.get("page", 0))
        return _mathmlify(seg)

    pending_decorations = []
    for block_index, b in enumerate(blocks):
        if b.get("id") in contd_target_ids:
            continue
        btype = b.get("type", "text")
        text = (b.get("content") or "").strip()
        level = b.get("level", -1)
        last_page = b.get("page", last_page)
        if (note_section_scopes or {}).get(b.get("id")) == "chapter_end":
            ensure_unit()
            cur["notes_in_place"] = True

        # ── 风格通道：连续同 (style, group) 文本块 → 一个容器 ──
        # 先按原逻辑收束 open_para；组被打断（不同键/标题/图片/表格/
        # 页脚注/unit 边界）时先收束已收集行再按原逻辑处理当前块。
        style_key = style_key_of(b, btype, text)
        if styled is not None and style_key != styled["key"]:
            flush_style()
        if style_key is not None:
            ensure_unit()
            flush_para()
            if styled is None:
                styled = {"key": style_key, "lines": []}
            styled["lines"].append((b, render_style_text(b, style_key[0])))
            continue

        # ── 标题 ──
        if btype == "title" and level > 0:
            flush_para()
            flush_footnotes(b.get("page", last_page))
            zh = _translation_of(b, translations)
            display = zh if zh else _enrich_title(text, toc_lookup)
            # 标题显示剥 HTML 标签（病例 031：文字版 PDF 文本层把冒号排成
            # <sub>：</sub> 混进标题——锚定键已剥标签能锚上，显示层同口径，
            # 否则目录/nav 里挂出 '&lt;sub&gt;' 残渣）
            display = re.sub(r"<[^>]+>", "", display)
            # 泛名书签位置锚定的裸章题补章号显示（'Thermal properties' →
            # '11. Thermal properties'；display-only，数字语言中立，
            # 译文同样前置）
            if b.get("_pos_num") and not display[:1].isdigit():
                display = f"{b['_pos_num']}. {display}"
            dkey = _normalize(display)
            if partition_level is not None and level <= partition_level:
                # 判重只许同 kind 合并（divider←divider）：章标题自身以
                # 'Part III: The Dance' 收尾时，裸分区词 'PART III' 会被包含
                # 判重误并进该章——章被改名、真分区页消失（BAC ch14 实测；
                # 与病例 022 的章分支同 kind 约束同构，此处补上 divider 侧）
                if cur is not None and cur["kind"] == "divider" \
                        and b.get("id") not in heading_leads \
                        and _similar(dkey, prev_unit_key):
                    # 相似分隔页（如 '权利变动' 与 '第四编'）→ 合并进当前单元
                    if len(dkey) > len(prev_unit_key) or _PARTITION_HINT.match(display):
                        cur["title"] = display
                        cur["title_display"] = _display_title(display)
                        prev_unit_key = _normalize(display)
                    continue
                cur = {"kind": "divider", "title": display,
                       "title_display": _display_title(display), "level": level,
                       "parts": [], "subs": [], "fn_list": []}
                units.append(cur)
                prev_unit_key = dkey
                _claim_title_binding(cur, b, display)
            elif level <= spine_level:
                # 判重只许同 kind 合并：'STRUCTURE' 分区页与 'Crystal structure'
                # 章仅一词重合，跨 kind 的包含判重会把分区首章吞进分区页
                # （病例 022，CM 四个 Part 的首章全被吞）
                if cur is not None and cur["kind"] == "chapter" \
                        and b.get("id") not in heading_leads \
                        and _similar(dkey, prev_unit_key):
                    # 重复/相似章标题（章题页重复、分隔页碎片）→ 不新开章
                    if len(dkey) > len(prev_unit_key) or _PARTITION_HINT.match(display):
                        cur["title"] = display
                        cur["title_display"] = _display_title(display)
                        prev_unit_key = _normalize(display)
                    continue
                cur = {"kind": "chapter", "title": display,
                       "title_display": _display_title(display), "level": level,
                       "parts": [], "subs": [], "fn_list": []}
                units.append(cur)
                prev_unit_key = dkey
                _claim_title_binding(cur, b, display)
            else:
                ensure_unit()
                anchor = f"h{b['id']}"
                # 章标题固定 h2（见 _emit_popo_body），章内标题按相对章的
                # 深度偏移：节=spine_level+1 → h3，小节 → h4，以此类推
                # （病例 016：旧版 level 直接映射，节与章撞在 h2，层级感丢失）
                htag = f"h{min(level - spine_level + 2, 6)}"
                # 标题内 marker：binding 优先转 noteref（P3a 次级缺口补齐）
                tseg = claim_binding(convert(display), b, cur)
                cur["parts"].append(f'<{htag} id="{anchor}">{_mathmlify(tseg)}</{htag}>')
                rel = level - spine_level
                if rel <= max_sub_rel:
                    # 跨页近似重复去重：同一相对层与上一子标题去标点包含即跳过
                    # （病例 Feeling Great 的 '4 Karen's Story'/'4. Karen's Story' 双目录）
                    if not cur["subs"] or not (
                            cur["subs"][-1][0] == rel
                            and _similar(_normalize(cur["subs"][-1][1]), dkey)):
                        cur["subs"].append((rel, display, anchor))
            if b.get("id") in heading_leads:
                lead = heading_leads[b["id"]]
                lead_text = _translation_of(lead, translations) or lead["content"]
                cur["heading_lead"] = {
                    "block_id": lead["id"], "source_id": lead["source_id"],
                    "target_block_id": b["id"], "text": lead_text,
                    "html": _mathmlify(convert(_escape_html_text(lead_text))),
                }
            continue

        # ── 页脚注：章末范围原位输出；其余收集待锚定，章末统一渲染 ──
        if btype == "page_footnote":
            if ((preserve_notes_order or (note_section_scopes or {}).get(b.get("id")) == "chapter_end")
                    and not (binding_state and b.get("id") in binding_state["deferred_note_ids"])):
                ensure_unit()
                flush_para()
                render_block = dict(b)
                render_block["text"] = _note_text_with_continuation(b)
                rendered_fn = _render_page_footnote_html(
                    render_block, chinese_punct, translations, preserve_source=True)
                if rendered_fn:
                    cur["parts"].append(rendered_fn)
            continue

        # ── 图表标题/脚注：已关联的跳过（随视觉块渲染），孤儿按段落渲染 ──
        if btype in caption_types + footnote_types:
            if b.get("image", -1) >= 0:
                continue
            if not text:
                continue
            # 落入普通段落流程

        # ── 图片 ──
        elif btype == "image":
            ensure_unit()
            # 阶段1：popo 注入的图片块优先用 asset（workdir 内相对路径）；
            # 旧路径仍用 source_id -> content_list 的 img_path。
            asset_path = _popo_asset_path(b, workdir)
            img_name = (Path(asset_path).name if asset_path
                        else img_lookup.get(b["id"], ""))
            size_dir = (str(Path(asset_path).parent) if asset_path
                        else images_dir)
            image_html = ""
            if img_name:
                caps = caption_map.get(b["id"], [])
                alt = caps[0][1] if caps else ""
                image_html += f'<img src="images/{img_name}" alt="{_escape_attr(_html.unescape(convert(alt)))}"'
                bbox = b.get("bbox")
                if (asset_path and isinstance(bbox, (list, tuple)) and len(bbox) == 4
                        and all(isinstance(value, (int, float)) and not isinstance(value, bool)
                                and 0 <= value <= 1 for value in bbox)):
                    width_fraction = bbox[2] - bbox[0]
                    if 0 < width_fraction <= 0.25:
                        image_html += f' data-popo-width-frac="{width_fraction:.6f}"'
                image_html += (
                               f'{_img_size_attr(size_dir, img_name)}/>')
            decoration = []
            inline_decoration = []
            footnote_decoration = []
            for caption_block, cap in caption_map.get(b["id"], []):
                caption_html = _mathmlify(claim_binding(convert(cap), caption_block, cur))
                inline_decoration.append(f'<span class="caption"><small>{caption_html}</small></span>')
                decoration.append(f'<p class="caption"><small>{caption_html}</small></p>')
            for fn in footnote_map.get(b["id"], []):
                footnote_html = f'<p class="no_indent"><small>{_mathmlify(convert(fn))}</small></p>'
                footnote_decoration.append(footnote_html)
                decoration.append(footnote_html)
            if image_html and not footnote_decoration and _contd_inline_image_ok(
                    open_para, _contd_following_text(blocks, block_index, contd_targets)):
                open_para += image_html + "".join(inline_decoration)
                pending_decorations.extend(footnote_decoration)
            else:
                flush_para()
                html = image_html + "".join(decoration)
                if html:
                    cur["parts"].append(html)
            continue

        # ── 表格（跨页合并后的 html / 阶段1 图片兜底） ──
        elif btype == "table":
            flush_para()
            ensure_unit()
            mark = b.get("render_as_image")
            if isinstance(mark, dict) and mark.get("source") == "pdf_crop":
                primary = mark.get("primary_block_id")
                if primary is not None and b.get("id") != primary:
                    # 同组跨页/多块只渲染一次（primary 处），其余块跳过
                    continue
                asset_path = _popo_asset_path(mark, workdir)
                if asset_path:
                    # 同组 caption/footnote 可能挂在任一 block_ids 上，全部收齐
                    target_ids = mark.get("block_ids") or [b.get("id")]
                    if not isinstance(target_ids, (list, tuple)):
                        target_ids = [b.get("id")]
                    html = ""
                    for target_id in target_ids:
                        for caption_block, cap in caption_map.get(target_id, []):
                            html += (f'<p class="caption"><strong>'
                                     f'{_mathmlify(claim_binding(convert(cap), caption_block, cur))}</strong></p>')
                    img_name = Path(asset_path).name
                    alt = ""
                    for target_id in target_ids:
                        caps = caption_map.get(target_id, [])
                        if caps:
                            alt = caps[0][1]
                            break
                    html += (f'<img src="images/{img_name}" alt="{_escape_attr(_html.unescape(convert(alt)))}"'
                             f'{_img_size_attr(str(Path(asset_path).parent), img_name)}/>')
                    for target_id in target_ids:
                        for fn in footnote_map.get(target_id, []):
                            html += (f'<p class="no_indent"><small>'
                                     f'{_mathmlify(convert(fn))}</small></p>')
                    if html.strip():
                        cur["parts"].append(html)
                    continue
                # 资产不可用 -> 回退 HTML 表（失败方向=内容不丢）
            html = ""
            for caption_block, cap in caption_map.get(b["id"], []):
                html += f'<p class="caption"><strong>{_mathmlify(claim_binding(convert(cap), caption_block, cur))}</strong></p>'
            # 表体 HTML 内的 $…$（MinerU 单元格公式）一并转 MathML
            html += _mathmlify(b.get("content", "") or "")
            for fn in footnote_map.get(b["id"], []):
                html += f'<p class="no_indent"><small>{_mathmlify(convert(fn))}</small></p>'
            if html.strip():
                cur["parts"].append(html)
            continue

        # ── 文本 / 公式 / 其他 ──
        if not text:
            continue
        ensure_unit()
        raw = _translation_of(b, translations) or text
        seg = convert(raw)
        seg = claim_binding(seg, b, cur)
        seg = claim_footnotes(seg, b.get("page", 0))
        seg = _mathmlify(seg)
        source_line_boundary = (
            open_para is not None and b.get("page", 0) == open_page
            and (open_block_id in source_line_ids or b.get("id") in source_line_ids)
            and not _has_unclosed_quote(_visible_text(open_para))
            and not _visible_text(open_para).rstrip().endswith((":", "："))
            and (_visible_text(open_para).rstrip().endswith(",")
                 or _is_lower_continuation(_visible_text(seg))))
        numbered_note_boundary = (
            preserve_notes_order and b.get("type") == "text"
            and b.get("source_label") == "text"
            and (_FN_MARK.match(_visible_text(seg)) is not None
                 or _PAREN_NOTE_MARK.match(_visible_text(seg)) is not None))
        index_block_boundary = (
            preserve_index_blocks and b.get("type") == "text"
            and b.get("source_label") == "text")
        if (b.get("id") in contd_targets and open_para is not None
                and not _is_bibliographic_label(open_para)
                and not _is_bibliographic_label(seg)):
            open_para = _dehyphen_join(open_para, seg)
            open_page = b.get("page", open_page)
        elif (open_para is not None and open_chain < _MERGE_CHAIN_MAX
                and not source_line_boundary
                and not numbered_note_boundary
                and not index_block_boundary
                and not preserve_back_cover_blocks
                and not (preserve_ref_text_blocks and b.get("source_label") == "ref_text")
                and (b.get("contd", -1) < 0 or b.get("contd") in contd_block_ids)
                and open_block_id not in unresolved_contd_sources
                and (b.get("source_label") != "footer" or b.get("contd", -1) >= 0)
                and not open_footer_boundary
                and _rule_merge_ok(open_para, seg,
                                   b.get("page", 0), open_page,
                                   _previous_text_bbox(blocks, block_index), b.get("bbox"),
                                   open_source)):
            # 规则回捞（病例 018）：LLM contd 未标注/丢失时的信号制兜底
            open_para = _dehyphen_join(open_para, seg)
            open_page = b.get("page", open_page)
            open_chain += 1
            rule_merged[0] += 1
        else:
            flush_para()
            open_para = seg
            open_page = b.get("page", 0)
            open_chain = 0
        open_source = seg
        open_block_id = b.get("id")
        open_footer_boundary = (b.get("source_label") == "footer"
                                and b.get("contd", -1) < 0)

    flush_style()
    flush_para()
    flush_footnotes()
    if rule_merged[0]:
        logger.info(f"  段落规则合并: {rule_merged[0]} 处（contd 标注之外回捞）")
    return units


def _sub_nav_tree(subs: list) -> list:
    """把 _render_popo_body 的扁平 subs 折叠成 nav 树（纯数据，便于单测）。

    subs 项为 (rel_level, title, anchor)：rel_level=1 是章下第一级（节=h3），
    2 是第二级（小节=h4）。返回节点列表：
      {"title": str, "anchor": str, "children": [{"title", "anchor"}, ...]}

    失败方向=不动作：第二级出现在第一级之前（数据异常）时挂到章下，不丢条目。
    """
    nodes = []
    for item in subs or []:
        try:
            rel, title, anchor = int(item[0]), item[1], item[2]
        except (TypeError, ValueError, IndexError):
            continue
        if rel <= 1 or not nodes:
            nodes.append({"title": title, "anchor": anchor, "children": []})
        else:
            nodes[-1]["children"].append({"title": title, "anchor": anchor})
    return nodes


def _unit_heading_html(unit: dict) -> str:
    """单元正文标题 HTML：binding 命中标题 marker 时用 title_html（已含
    noteref），否则旧口径 _mathmlify(_convert_latex_sup(title))。"""
    claimed = unit.get("title_html")
    if isinstance(claimed, str) and claimed:
        return _mathmlify(claimed)
    return _mathmlify(_convert_latex_sup(unit["title"]))


def _unit_lead_html(unit: dict) -> str:
    lead = unit.get("heading_lead")
    if not lead:
        return ""
    return f'<p class="heading-lead" id="lead_{lead["block_id"]}">{lead["html"]}</p>\n'


def _emit_popo_body(units: list, book, spine: list, css,
                    chapter_idx: int, lang: str) -> tuple:
    """把 _render_popo_body 的单元写入 EPUB，返回 (body_spine_info, chapter_idx)。

    TOC 结构（最多 NAV_MAX_DEPTH=3 层）：
    - 编(divider) → Section 嵌套章链接
    - 章(chapter) → Link；有子标题的章 → (Section(href), 子标题导航...)
    - 无编书：章 → 节 Section → 小节 Link（第 3 层）
    """
    body_spine_info = []
    group_info = {"parent_link": None, "children_links": []}

    def close_group():
        nonlocal group_info
        if group_info["parent_link"] or group_info["children_links"]:
            body_spine_info.append(group_info)
        group_info = {"parent_link": None, "children_links": []}

    for unit in units:
        # nav 显示层：数学段降级纯文本（C5-G7 后 H4 进 nav，gaoshu/qft 曾裸出
        # "三、 $\Gamma$ 函数"）；正文标题仍走 _mathmlify，不受影响。
        title_display = _nav_text(
            unit.get("title_display") or _display_title(unit["title"]))
        if unit["kind"] == "divider":
            close_group()
            parts = [
                _unit_lead_html(unit) + f'<h1 class="part-title">{_unit_heading_html(unit)}</h1>'
            ] + unit["parts"]
            divider = epub.EpubHtml(
                title=title_display,
                file_name=f"part_{chapter_idx:03d}.xhtml",
                lang=lang,
            )
            divider.content = "\n".join(parts)
            if "<math" in divider.content:
                divider.properties.append("mathml")
            divider.add_item(css)
            book.add_item(divider)
            spine.append(divider)
            group_info = {
                "parent_link": epub.Link(
                    divider.file_name, title_display, f"part_{chapter_idx}"
                ),
                "children_links": [],
            }
            chapter_idx += 1
        else:
            parts = [
                _unit_lead_html(unit) + f'<h2 class="chapter-title">{_unit_heading_html(unit)}</h2>'
            ] + unit["parts"]
            file_name = f"chapter_{chapter_idx:03d}.xhtml"
            chapter = epub.EpubHtml(
                title=title_display, file_name=file_name, lang=lang
            )
            chapter.content = promote_lone_display_math("\n".join(parts))
            if "<math" in chapter.content:
                chapter.properties.append("mathml")
            chapter.add_item(css)
            book.add_item(chapter)
            spine.append(chapter)
            if unit["subs"]:
                nav_nodes = _sub_nav_tree(unit["subs"])
                sub_links = []
                for gi, node in enumerate(nav_nodes):
                    node_href = f"{file_name}#{node['anchor']}"
                    kids = node["children"]
                    if kids:
                        # 节(Section) → 小节(Links)：nav 第 3 层
                        sub_links.append((
                            epub.Section(_nav_text(node["title"]),
                                         href=node_href),
                            tuple(
                                epub.Link(
                                    f"{file_name}#{kid['anchor']}",
                                    _nav_text(kid["title"]),
                                    f"sub_{chapter_idx}_{gi}_{gk}")
                                for gk, kid in enumerate(kids)
                            ),
                        ))
                    else:
                        sub_links.append(epub.Link(
                            node_href, _nav_text(node["title"]),
                            f"sub_{chapter_idx}_{gi}"))
                group_info["children_links"].append(
                    (epub.Section(title_display, href=file_name),
                     tuple(sub_links))
                )
            else:
                group_info["children_links"].append(
                    epub.Link(file_name, title_display, f"ch_{chapter_idx}")
                )
            chapter_idx += 1

    close_group()
    return body_spine_info, chapter_idx


# ── 图片收集 ────────────────────────────────────────────────────

def _collect_images(content_list: list, images_dir: str) -> list:
    """从 content_list 中提取图片信息，尝试从 images_dir 或 CWD 加载"""
    image_info = []
    seen = set()

    for block in content_list:
        if block.get("type") not in ("image", "chart"):
            continue
        img_path = block.get("img_path", "") or block.get("image_path", "")
        if not img_path:
            continue
        img_name = Path(img_path).name
        if img_name in seen:
            continue
        seen.add(img_name)
        image_info.append((img_name, img_path))

    # 搜索图片文件的候选目录
    search_dirs = []
    if images_dir and os.path.isdir(images_dir):
        search_dirs.append(images_dir)
    # MinerU SDK 可能将图片保存在 CWD/images/ 下
    cwd_images = Path("images")
    if cwd_images.is_dir():
        search_dirs.append(str(cwd_images))

    loaded = []
    for img_name, img_path in image_info:
        for search_dir in search_dirs:
            candidate = Path(search_dir) / img_name
            if candidate.is_file():
                loaded.append((img_name, str(candidate)))
                break
        else:
            # 也尝试直接用 img_path（如果是绝对路径）
            if os.path.isabs(img_path) and os.path.isfile(img_path):
                loaded.append((img_name, img_path))

    return loaded


# ── 封面提取 ────────────────────────────────────────────────────

def _extract_cover_image(pdf_path: str, output_dir: str) -> Optional[str]:
    """从 PDF 首页渲染高清封面图片

    Returns:
        封面图片路径，失败时返回 None
    """
    try:
        doc = fitz.open(pdf_path)
        page = doc[0]
        # 2x 缩放 = 约 144 DPI，画质足够且体积可控
        mat = fitz.Matrix(2, 2)
        pix = page.get_pixmap(matrix=mat)

        cover_path = Path(output_dir) / "cover.jpg"
        pix.save(str(cover_path))
        doc.close()
        logger.info(f"  封面: 从 PDF 首页提取 ({pix.width}x{pix.height})")
        return str(cover_path)
    except Exception as e:
        logger.warning(f"  封面提取失败: {e}")
        return None


def ensure_cover_asset(output_dir: str, pdf_path: str = "") -> Optional[str]:
    """确保 <work_dir>/cover.jpg 就位（EPUB 渲染与 md/tex 导出共用）。

    顺序：已有根级 cover.jpg → 旧 md/tex images 里的 cover.jpg → 从 PDF 首页提取。
    失败方向 = 返回 None（不造封面、不阻塞渲染）。
    """
    work = Path(output_dir)
    root = work / "cover.jpg"
    if root.is_file():
        return str(root)
    for cand in (work / "md" / "images" / "cover.jpg",
                 work / "tex" / "images" / "cover.jpg"):
        if cand.is_file():
            try:
                shutil.copy2(cand, root)
                logger.info(f"  封面: 从 {cand.relative_to(work)} 复用")
                return str(root)
            except OSError:
                return None
    if pdf_path and os.path.isfile(pdf_path):
        return _extract_cover_image(pdf_path, str(work))
    return None


# ── 主函数 ──────────────────────────────────────────────────────

def generate_epub(
    book_name: str,
    mineru_info: dict,
    structure: dict,
    output_dir: str,
    pdf_path: str = "",
    translations: dict = None,
    stem: str = "",
) -> Path:
    """
    生成 EPUB 文件。

    Args:
        book_name: 书名
        mineru_info: Stage 1 输出 {markdown, content_list, images_dir}
        structure: Stage 2 输出 {metadata, front_matter, body, back_matter, noise_ranges}
        output_dir: 输出目录
        pdf_path: 源 PDF 路径（用于提取封面）
        translations: Stage 4 输出 {key: 译文}（可选，提供时正文/前后页用译文渲染）
        stem: 输出文件名覆写（不带 .epub；双出时译文侧加语言后缀用，
              空则沿用元数据标题）
    """
    logger.info("Stage 3 开始: 生成 EPUB")

    content_list = mineru_info.get("content_list", [])
    images_dir = mineru_info.get("images_dir", "")
    meta = structure.get("metadata", {})
    body_items = structure.get("body", [])

    # 噪音页（只跳过空白页）
    noise_pages = set()
    for noise in structure.get("noise_ranges", []):
        if noise.get("type") == "blank_page":
            for p in noise.get("pages", []):
                noise_pages.add(p)

    # 按页组织 blocks
    pages = _classify_blocks_by_page(content_list)

    # Popo/Hybrid 引擎：加载标注 blocks 与正文页码范围
    popo_blocks = None
    popo_body = None
    if structure.get("engine") in ("popo", "hybrid", "vlm-hybrid"):
        blocks_file = structure.get("popo_blocks_file")
        blocks_path = Path(output_dir) / blocks_file if blocks_file else None
        if blocks_path and blocks_path.is_file():
            with open(blocks_path, "r", encoding="utf-8") as f:
                popo_blocks = json.load(f)
            total_pages = max(
                (b.get("page_idx", 0) + 1 for b in content_list), default=0
            )
            popo_body = _body_range(structure, total_pages)
            logger.info(
                f"  Popo 引擎: {len(popo_blocks)} 标注块, "
                f"正文页范围 {popo_body[0]}-{popo_body[1]}"
            )
        else:
            logger.error("  Popo 引擎但找不到标注 blocks 文件，正文将为空")
    if popo_blocks:
        # R5：前后页渲染优先 popo 类型（Stage2 R3 已把章末注标为 page_footnote）
        # 阶段1：同时把 popo-only 视觉块（image 块/表格图片兜底）补进前后页渲染。
        _prefer_popo_page_content(pages, popo_blocks, structure,
                                  workdir=str(output_dir))
        _prefer_popo_page_types(pages, popo_blocks, structure)

    # 脚注 binding（可选数据层）：无文件 = None → 旧行为逐字节不变。
    # 只消费预校验通过的条目（marker/注文可渲染、页码在渲染范围内）。
    footnote_bindings = load_footnote_bindings(str(output_dir))
    binding_state = None
    if footnote_bindings and popo_blocks:
        _annotate_popo_ids(pages, popo_blocks, structure)
        renderable = set()
        if popo_body:
            for block in popo_blocks:
                if not isinstance(block, dict):
                    continue
                block_id, page = block.get("id"), block.get("page")
                if _is_int(block_id) and _is_int(page) \
                        and popo_body[0] <= page <= popo_body[1]:
                    renderable.add(block_id)
        for page_blocks in pages.values():
            for block in page_blocks:
                if isinstance(block, dict) and _is_int(block.get("_popo_id")):
                    renderable.add(block["_popo_id"])
        render_ranges = _footnote_render_ranges(
            structure, popo_body, front_keep_only=True, back_keep_only=False)
        binding_state = _prepare_footnote_bindings(
            footnote_bindings, popo_blocks, translations,
            renderable_block_ids=renderable, page_ranges=render_ranges)
        if binding_state:
            logger.info(
                f"  脚注 binding: {len(binding_state['bindings'])} 条 "
                f"marker→注文（{len(binding_state['notes'])} 条注文待渲染）")
        else:
            logger.info("  脚注 binding: 无可消费条目（走旧行为）")

    # 确定 spine 层级和分组（旧引擎；Popo 引擎 body 为空，以下分组自然跳过）
    spine_level = _determine_spine_level(body_items)
    spine_groups = _build_spine_groups(body_items, spine_level)
    logger.info(
        f"  层级: spine=level {spine_level}, "
        f"{len(spine_groups)} 个分组, "
        f"{sum(len(g['children']) for g in spine_groups)} 个 spine 章节"
    )

    # 是否中文标点转换
    chinese_punct = meta.get("language", "zh") == "zh"

    # 创建 EPUB
    book = epub.EpubBook()

    # 元数据
    title = meta.get("title") or book_name
    book.set_identifier(f"books-converter-{hash(title) & 0xFFFFFFFF:08x}")
    book.set_title(title)
    book.set_language(meta.get("language", "zh"))

    authors = meta.get("authors", [])
    if authors:
        for author in authors:
            book.add_author(author)

    translator = meta.get("translator")
    if translator and translator != "null":
        book.add_metadata("DC", "contributor", translator, {"role": "trl"})

    publisher = meta.get("publisher")
    if publisher and publisher != "null":
        book.add_metadata("DC", "publisher", publisher)

    # 封面（已有 → 旧 md/tex images 复用 → PDF 首页提取；三格式共用同一资产就位逻辑）
    cover_image_path = ensure_cover_asset(output_dir, pdf_path)
    if cover_image_path and os.path.isfile(cover_image_path):
        logger.info(f"  封面已就位: cover.jpg")

    # CSS
    css = epub.EpubItem(
        uid="style",
        file_name="style/default.css",
        media_type="text/css",
        content=DEFAULT_CSS,
    )
    book.add_item(css)

    # 图片（Stage1 images + 阶段1 popo 资产：image 块 asset / 表格图片兜底）
    loaded_images = _collect_images(content_list, images_dir)
    popo_asset_images = _collect_popo_assets(popo_blocks or [],
                                             str(output_dir))
    if popo_asset_images:
        seen_image_names = {name for name, _path in loaded_images}
        for asset_name, asset_path in popo_asset_images:
            if asset_name in seen_image_names:
                continue
            seen_image_names.add(asset_name)
            loaded_images.append((asset_name, asset_path))
        logger.info(f"  popo 图片资产: {len(popo_asset_images)} 张")
    for img_name, img_path in loaded_images:
        try:
            with open(img_path, "rb") as f:
                img_data = f.read()
            ext = Path(img_name).suffix.lower().lstrip(".")
            media_type = f"image/{'jpeg' if ext == 'jpg' else ext}"
            item = epub.EpubItem(
                uid=f"img_{img_name}",
                file_name=f"images/{img_name}",
                media_type=media_type,
                content=img_data,
            )
            book.add_item(item)
        except Exception as e:
            logger.warning(f"  无法添加图片 {img_name}: {e}")
    if loaded_images:
        logger.info(f"  加载 {len(loaded_images)} 张图片")

    # Spine 和 TOC
    spine = ["nav"]
    front_toc = []       # 前页 TOC 条目（扁平）
    body_spine_info = [] # 正文：记录 (group_idx, type, epub_obj) 用于构建嵌套 TOC
    back_toc = []        # 后页 TOC 条目（扁平）
    chapter_idx = 0

    # ── 前页 ──
    for i, fm in enumerate(structure.get("front_matter", [])):
        if not fm.get("keep", False):
            continue
        fm_html = _render_pages_html(
            fm.get("page_start", 0),
            fm.get("page_end", 0),
            pages, images_dir, noise_pages, chinese_punct, translations,
            workdir=str(output_dir),
            binding_state=binding_state,
            preserve_index_lines=fm.get("type") == "toc",
        )
        if not fm_html.strip():
            continue

        fm_html = promote_lone_display_math(fm_html)
        fm_source_title = _explicit_toc_source_title(fm, popo_blocks or content_list)
        fm_label = _matter_display_label(
            fm.get("label", fm.get("type", "front")), fm_html, meta.get("language"),
            fm_source_title, fm.get("type"))
        chapter = epub.EpubHtml(
            title=fm_label,
            file_name=f"front_{i:02d}.xhtml",
            lang="zh",
        )
        chapter.content = _matter_content_with_label(
            fm_label, fm_html, fm_source_title, fm.get("type"))
        chapter.add_item(css)
        book.add_item(chapter)
        spine.append(chapter)
        front_toc.append(epub.Link(chapter.file_name, fm_label, f"fm_{i}"))

    # ── 正文（Popo 引擎：线性渲染标注 blocks） ──
    if structure.get("engine") in ("popo", "hybrid", "vlm-hybrid"):
        units = []
        if popo_blocks:
            units = _render_popo_body(
                popo_blocks, content_list, popo_body[0], popo_body[1],
                chinese_punct, title,
                toc_entries=structure.get("toc_entries"),
                translations=translations,
                images_dir=images_dir,
                workdir=str(output_dir),
                binding_state=binding_state,
                footnote_bindings=footnote_bindings,
                heading_attachments=structure.get("heading_attachments"),
            )
            logger.info(
                f"  Popo 渲染: {len(units)} 个单元 "
                f"({sum(1 for u in units if u['kind'] == 'divider')} 编, "
                f"{sum(1 for u in units if u['kind'] == 'chapter')} 章)"
            )
        bi, chapter_idx = _emit_popo_body(
            units, book, spine, css, chapter_idx, meta.get("language", "zh")
        )
        body_spine_info.extend(bi)

    # ── 正文（层级嵌套，旧引擎；Popo 引擎时 spine_groups 为空，自动跳过） ──
    for group in spine_groups:
        parent = group.get("parent")
        children = group["children"]

        group_info = {"parent_link": None, "children_links": []}

        # 父级分隔页（编）
        if parent:
            divider_parts = [
                f'<h1 class="part-title">{_mathmlify(_convert_latex_sup(parent["title"]))}</h1>'
            ]
            # 渲染编的引言页（编起始 → 第一个章起始之前）
            if children:
                intro_end = children[0]["item"]["page_start"] - 1
                if parent["page_start"] <= intro_end:
                    intro_html = _render_pages_html(
                        parent["page_start"], intro_end,
                        pages, images_dir, noise_pages, chinese_punct, translations,
                        workdir=str(output_dir),
                    )
                    if intro_html.strip():
                        divider_parts.append(intro_html)

            divider = epub.EpubHtml(
                title=parent["title"],
                file_name=f"part_{chapter_idx:03d}.xhtml",
                lang="zh",
            )
            divider.content = "\n".join(divider_parts)
            divider.add_item(css)
            book.add_item(divider)
            spine.append(divider)
            group_info["parent_link"] = epub.Link(
                divider.file_name, parent["title"], f"part_{chapter_idx}"
            )
            chapter_idx += 1

        # 每个章（spine item）
        for child in children:
            ch_item = child["item"]
            sub_headings = child["sub_headings"]

            ch_html = _render_chapter_html(
                ch_item, sub_headings, pages, images_dir,
                noise_pages, chinese_punct,
                complete_outline=structure.get("complete_outline", []),
            )

            file_name = f"chapter_{chapter_idx:03d}.xhtml"
            chapter = epub.EpubHtml(
                title=ch_item["title"], file_name=file_name, lang="zh"
            )
            chapter.content = promote_lone_display_math(ch_html)
            chapter.add_item(css)
            book.add_item(chapter)
            spine.append(chapter)
            group_info["children_links"].append(
                epub.Link(file_name, ch_item["title"], f"ch_{chapter_idx}")
            )
            chapter_idx += 1

        body_spine_info.append(group_info)

    # ── 后页 ──
    for i, bm in enumerate(structure.get("back_matter", [])):
        if bm.get("keep") is False:
            continue
        bm_html = _render_pages_html(
            bm.get("page_start", 0),
            bm.get("page_end", 0),
            pages, images_dir, noise_pages, chinese_punct, translations,
            merge=False,
            workdir=str(output_dir),
            binding_state=binding_state,
            preserve_notes_order=bm.get("type") == "notes",
            preserve_index_lines=bm.get("type") == "index",
            preserve_bibliography_contd=bm.get("type") == "bibliography",
            popo_blocks=popo_blocks,
        )
        if not bm_html.strip():
            continue

        bm_html = promote_lone_display_math(bm_html)
        bm_source_title = _explicit_toc_source_title(bm, popo_blocks or content_list)
        bm_label = _matter_display_label(
            bm.get("label", bm.get("type", "back")), bm_html, meta.get("language"),
            bm_source_title, bm.get("type"))
        chapter = epub.EpubHtml(
            title=bm_label,
            file_name=f"back_{i:02d}.xhtml",
            lang="zh",
        )
        chapter.content = _matter_content_with_label(bm_label, bm_html, bm_source_title)
        chapter.add_item(css)
        book.add_item(chapter)
        spine.append(chapter)
        back_toc.append(
            epub.Link(chapter.file_name, bm_label, f"bm_{i}")
        )

    # 脚注 binding 兜底：最终未被 marker 认领的绑定注文 → 最后一个内容页
    # （内容绝不丢；无 marker 可回链故不写 id/链接，失败方向=不造悬空引用）
    if binding_state:
        n_recovered = _append_binding_recovery_notes(
            spine, binding_state, chinese_punct)
        if n_recovered:
            logger.warning(
                f"  脚注 binding: {n_recovered} 条注文未被 marker 认领，已兜底渲染")

    # ── 封面页 ──
    if cover_image_path:
        with open(cover_image_path, "rb") as f:
            cover_data = f.read()
        # 注册封面元数据（阅读器据此显示封面；原先手动 EpubItem 缺元数据）
        book.set_cover("images/cover.jpg", cover_data, create_page=False)
        # 添加封面页
        cover_html = epub.EpubHtml(
            title="封面",
            file_name="cover.xhtml",
            lang="zh",
        )
        cover_html.content = (
            '<html><body style="text-align:center;margin:0;padding:0;">'
            '<img src="images/cover.jpg" style="max-width:100%;max-height:100%;"/>'
            '</body></html>'
        )
        cover_html.add_item(css)
        book.add_item(cover_html)
        # 插入到 spine 最前面（在 "nav" 之后）
        spine.insert(1, cover_html)
        # 封面加入 TOC 最前面（必须在下方 toc_entries 快照之前执行）
        front_toc.insert(0, epub.Link("cover.xhtml", "封面", "cover"))

    # ── 构建嵌套 TOC ──
    toc_entries = list(front_toc)
    for group_info in body_spine_info:
        parent_link = group_info["parent_link"]
        children = group_info["children_links"]
        if parent_link and children:
            # 有父级（编）→ 嵌套：Section(编标题, (章链接...))，编本身可点击
            toc_entries.append((
                epub.Section(parent_link.title, href=parent_link.href),
                tuple(children),
            ))
        elif parent_link:
            # 有父级但无子章 → 单独添加
            toc_entries.append(parent_link)
        else:
            # 无父级 → 扁平添加所有章
            toc_entries.extend(children)
    toc_entries.extend(back_toc)

    # ── 组装 ──
    book.toc = tuple(toc_entries)
    book.spine = spine
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())

    epub_path = Path(output_dir) / f"{_sanitize_filename(stem or title)}.epub"
    # epub3_pages 关闭：本管线不生成 pagebreak 锚点，开启时 ebooklib 会把
    # 脚注回链（<a epub:type="noteref" id="fnref_N">）误收进 page-list，
    # nav.xhtml 混入 fnref_* 条目（病例 Feeling Great）
    epub.write_epub(str(epub_path), book, {"epub3_pages": False})

    logger.info(
        f"  EPUB 已生成: {epub_path} "
        f"({epub_path.stat().st_size / 1024:.0f} KB, "
        f"{chapter_idx} 个章节)"
    )
    return epub_path
