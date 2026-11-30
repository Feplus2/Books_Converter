"""
MinerU 云 API content_list → Popo pages 格式转换（全新代码，非 vendor）。

把 Stage1 输出的 content_list.json（扁平 block 列表，bbox 为 0-1000 千分位
xyxy，page_idx 从 0 起）转成 Popo 推理所需的按页分组结构：
    {"1": [block, ...], "2": [...]}    # 页码 1 起 = page_idx + 1

每个输出 block：
    {
        "type": popo 类型,
        "content": str | None,
        "bbox": [x1, y1, x2, y2],       # 0..1 浮点 xyxy
        "source_label": 原始 MinerU type,
        "source_id": f"{doc_id}:{content_list 索引}",
        # title 另带 "title_level"（若原 block 有 text_level）
    }
"""

import logging
import re
from collections import Counter

logger = logging.getLogger(__name__)

# 直接丢弃的 MinerU block 类型
_SKIP_TYPES = {"header", "footer", "page_number", "aside_text", "discarded", "chart"}

# 编/篇/卷/部 形状的分隔页文本（常被 MinerU 误标为 header，需要捞回）
_PART_HEADER = re.compile(
    r"^第[一二三四五六七八九十百零〇0-9]+[编篇卷部]"
    r"|^(part|volume|book|teil|partie|tome)\b",
    re.I,
)

# 章/回 形状的分隔页文本（R3，病例：冷启动 chengshi；章号在装饰 banner 里被标
# header、章名单独一个无 text_level 的 text 块 → 章首标题从候选里消失）
_CHAPTER_HEADER = re.compile(
    r"^第[一二三四五六七八九十百零〇0-9]+[章节回]"
    r"|^(chapter|kapitel|chapitre)\s+[0-9IVXLC]+\b",
    re.I,
)
# 只有章号、没有章名（如 "第一章"）→ 章名在下方独立块
_CHAPTER_NUMBER_ONLY = re.compile(
    r"^\s*第[一二三四五六七八九十百零〇0-9]+[章节回]\s*$"
    r"|^\s*(chapter|kapitel|chapitre)\s+[0-9IVXLC]+\s*$",
    re.I,
)
#: 章名块的最大字符数（超过视为正文段落，不并入标题）
_TITLE_NAME_MAX = 40

#: 章号 token（用于 R3 章题去重：同一章只保留最先恢复的章题，防页眉 OCR 变体）
_CHAPTER_TOKEN = re.compile(
    r"(第[一二三四五六七八九十百零〇0-9]+[章节回])"
    r"|((?:chapter|kapitel|chapitre)\s+[0-9IVXLC]+)",
    re.I,
)


_FOOTER_CIRCLED_CHARS = "①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳"
_FOOTER_NOTE_RE = re.compile(r"^\s*([" + _FOOTER_CIRCLED_CHARS + r"])")
_LATEX_SUP_SHORT_RE = re.compile(r"\$\^\{([^{}]{1,8})\}\$")


_LONG_FOOTER_NOISE_RE = re.compile(
    r"责任编辑|出版发行|书号|ISBN|定价|资料来源|图片来源|版权所有|资助", re.I)
_LONG_FOOTER_SENTENCE_END_RE = re.compile(r"[。！？!?；;，,、：:][\"'”’」』）)]?$")


def _long_footer_body_ok(text):
    """长文本像正文或跨页正文片段才捞回；出版项与图注来源行不猜。"""
    return not _LONG_FOOTER_NOISE_RE.search(text) \
        and bool(_LONG_FOOTER_SENTENCE_END_RE.search(text))


def _front_imprint_footer_ok(content_list, index):
    """唯一前置出版社行须有下一页明确版权文字互证，其余页脚不猜。"""
    block = content_list[index]
    page = block.get("page_idx")
    text = block.get("text") or ""
    if not isinstance(page, int) or isinstance(page, bool) or not 0 <= page < 15:
        return False
    if not re.search(r"\bpress\b", text, re.I):
        return False
    for other in content_list[index + 1:]:
        if other.get("page_idx") != page + 1 or other.get("type") != "text":
            continue
        following = other.get("text") or ""
        if re.search(r"\bcopyright\b", following, re.I) \
                and re.search(r"\bpress\b", following, re.I):
            return True
    return False


def _footer_note_marker(text):
    match = _FOOTER_NOTE_RE.match(text) if isinstance(text, str) else None
    return match.group(1) if match else None


def _note_marker_matches(raw, marker):
    if not isinstance(raw, str):
        return []
    text = _LATEX_SUP_SHORT_RE.sub(lambda match: match.group(1), raw)
    matches = []
    for match in re.finditer(re.escape(marker), text):
        start = match.start()
        if not text[:start].strip():
            continue
        previous = text[start - 1] if start else ""
        following = text[start + 1] if start + 1 < len(text) else ""
        if (previous and previous in _FOOTER_CIRCLED_CHARS) \
                or (following and following in _FOOTER_CIRCLED_CHARS):
            continue
        matches.append(match)
    return matches


def _page_has_note_marker(page_blocks, marker):
    """原始同页正文有非块首、非连续圈码的对应 marker 才允许恢复注文。"""
    return any(str(other.get("type", "")) == "text"
               and _note_marker_matches(other.get("text") or "", marker)
               for _index, other in page_blocks)


def _span_footer_note_marker(content_list, footer_index, marker):
    """页底长块跨到 footer 页的唯一同号 marker 线索；没有跨度证据不恢复。"""
    footer_page = content_list[footer_index].get("page_idx")
    if not isinstance(footer_page, int) or isinstance(footer_page, bool):
        return False
    candidates = []
    for index, block in enumerate(content_list[:footer_index]):
        if not isinstance(block, dict) or block.get("type") != "text" \
                or block.get("page_idx") != footer_page - 1:
            continue
        bbox = _norm_bbox(block.get("bbox"))
        text = block.get("text") or ""
        if bbox is None or bbox[1] < 0.5 or len(re.sub(r"\s+", "", text)) < 80:
            continue
        if len(_note_marker_matches(text, marker)) != 1:
            continue
        for other in content_list[index + 1:]:
            if not isinstance(other, dict):
                break
            if other.get("type") in _SKIP_TYPES | {"page_footnote"}:
                continue
            if other.get("page_idx") == footer_page:
                candidates.append(index)
            break
    return len(candidates) == 1


def _looks_like_title_name(text: str) -> bool:
    """章名候选：短、无句末标点、不是纯页码。失败方向=不动作。"""
    if not isinstance(text, str):
        return False
    t = text.strip()
    if not t or len(t) > _TITLE_NAME_MAX or "\n" in t:
        return False
    if re.fullmatch(r"[0-9０-９]+", t):
        return False
    if re.search(r"[。！？!?；;：:，,、]$", t):
        return False
    return True


def _norm_bbox(bbox) -> list[float] | None:
    """千分位 xyxy → 0..1 浮点 xyxy（越界截断）；非法返回 None。"""
    if not isinstance(bbox, (list, tuple)) or len(bbox) != 4:
        return None
    try:
        vals = [float(v) / 1000.0 for v in bbox]
    except (TypeError, ValueError):
        return None
    vals = [min(max(v, 0.0), 1.0) for v in vals]
    if vals[2] < vals[0] or vals[3] < vals[1]:
        return None
    return vals


#: MinerU/PaddleOCR 带出的 Markdown 转义工件（病例 068）
_MD_ESCAPE_TRIGGER = ("\\$", "\\_")


def _unescape_md(text):
    """保守反转义 `\\$` / `\\_` 工件（病例 068 born）。

    失败方向 = 不动作：
    - 没有工件 token → 原样返回；
    - 除显式上标记号外，文本里仍有未转义 `$`（可能数学区）或含 `\\(`/`\\[` 数学定界 → 混排拿不准，整段原样；
    - 仅数字前的 `\\$` 还原为 `$`，`\\_`→`_`；真数学区保持原样。
    """
    if not isinstance(text, str) or not text:
        return text
    if not any(tok in text for tok in _MD_ESCAPE_TRIGGER):
        return text
    math_evidence = _LATEX_SUP_SHORT_RE.sub("", text)
    if re.search(r"(?<!\\)\$", math_evidence) or "\\(" in text or "\\[" in text:
        return text
    without = re.sub(r"(?<!\\)\\\$(?=\d)", "$", text)
    return re.sub(r"(?<!\\)\\_", "_", without)


def _link_nested_footnotes(blocks):
    """按嵌套字段索引和原始 source_id 链接父视觉块；无法对齐时保持 -1。"""
    parents = {}
    for block in blocks:
        if block.get("type") in ("image", "table"):
            parents[block.get("source_id")] = (block.get("id"), block["type"])
    linked = set()
    for block in blocks:
        block_type = block.get("type")
        if block_type not in ("image_footnote", "table_footnote"):
            continue
        parent_source, separator, field_index = str(block.get("source_id", "")).rpartition(".fn")
        if not separator or not field_index.isdigit():
            continue
        parent = parents.get(parent_source)
        expected_type = "image" if block_type == "image_footnote" else "table"
        if parent is None or parent[1] != expected_type:
            continue
        if not isinstance(parent[0], int) or isinstance(parent[0], bool):
            continue
        block["image"] = parent[0]
        linked.add(block["id"])
    return linked


def content_list_to_pages(content_list: list[dict], doc_id: str = "doc") -> dict[str, list[dict]]:
    """
    把 MinerU content_list 转成 Popo 的 pages dict。

    Args:
        content_list: Stage1 的 *_content_list.json 加载后的 block 列表。
        doc_id: 文档标识，用于生成 source_id。

    Returns:
        {"1": [block, ...], ...}，页码 1 起，按页码升序。
    """
    page_map: dict[int, list[dict]] = {}
    n_skipped = 0
    seen_header_texts: set[str] = set()
    promoted_chapters: set[str] = set()
    # R2：页眉文本全书出现次数。重复出现 = 运行头 → 整类丢弃；
    # 只出现一次 = 可能是章节首页的真实标题 → 保留首现为 text 交 stage2 裁决（旧行为）。
    header_counts: Counter = Counter()
    header_first_idx: dict = {}
    for _bi, _b in enumerate(content_list):
        if isinstance(_b, dict) and str(_b.get("type", "")) == "header":
            _t = _b.get("text") or ""
            if isinstance(_t, str) and _t.strip():
                _k = re.sub(r"\s+", "", _t)
                header_counts[_k] += 1
                header_first_idx.setdefault(_k, _bi)
    footer_counts = Counter(
        re.sub(r"\s+", "", _b.get("text") or "")
        for _b in content_list
        if isinstance(_b, dict) and str(_b.get("type", "")) == "footer"
    )

    # R3 预扫描：页顶唯一「第X章」banner（只有章号）+ 同页紧邻下方章名块
    # → 记录配对，供主循环合并成完整章题（失败方向=不动作：任一条件不满足则无配对）。
    follow_title_names: dict = {}
    consumed_title_names: set = set()
    _page_blocks: dict = {}
    for _j, _nb in enumerate(content_list):
        if isinstance(_nb, dict):
            _page_blocks.setdefault(_nb.get("page_idx"), []).append((_j, _nb))
    for _i, _blk in enumerate(content_list):
        if not isinstance(_blk, dict) or str(_blk.get("type", "")) != "header":
            continue
        _h = (_blk.get("text") or "").strip()
        if not _h or not _CHAPTER_HEADER.match(_h) or not _CHAPTER_NUMBER_ONLY.match(_h):
            continue
        if _PART_HEADER.match(_h):
            continue
        _hb = _norm_bbox(_blk.get("bbox"))
        # 章号 banner 允许略低于页顶（chengshi 实测 y2≈0.164）；上限 0.22
        if _hb is None or _hb[3] > 0.22:
            continue
        if header_counts.get(re.sub(r"\s+", "", _h), 1) >= 2:
            continue
        # 章名可能在 banner 上方/下方（各排版不同）：整页找"靠下最近"的短文本块
        _cands = []
        for _j, _nb in _page_blocks.get(_blk.get("page_idx"), []):
            if str(_nb.get("type", "")) not in ("text", "list", "code"):
                continue
            _nt = (_nb.get("text") or "").strip()
            _nbb = _norm_bbox(_nb.get("bbox"))
            if _nbb is None or not _looks_like_title_name(_nt):
                continue
            _gap = _nbb[1] - _hb[3]
            if _gap < -0.01 or _gap > 0.30:
                continue
            _cands.append((_nbb[1], _j, _nt, _nbb))
        if _cands:
            _cands.sort(key=lambda x: x[0])
            _j, _nt, _nbb = _cands[0][1], _cands[0][2], _cands[0][3]
            follow_title_names[_i] = (_j, _nt, _nbb)

    for idx, block in enumerate(content_list):
        bbox = _norm_bbox(block.get("bbox"))
        page_idx = block.get("page_idx")
        if bbox is None or page_idx is None:
            n_skipped += 1
            continue

        page_no = int(page_idx) + 1
        src_type = str(block.get("type", ""))
        source_id = f"{doc_id}:{idx}"
        if idx in consumed_title_names:
            # R3：章名块已并入上方章号 banner 的完整章题（内容不丢，不重复）
            continue

        def emit(btype, content, bbox_vals=None, sid=None, title_level=None):
            # image/table 允许空 content，其余类型空 content 跳过
            if btype not in ("image", "table"):
                if not isinstance(content, str) or not content.strip():
                    return
            if btype == "text" and isinstance(content, str):
                # 规则层 R1：文本类块的反转义工件修复（失败方向=不动作）
                content = _unescape_md(content)
            out = {
                "type": btype,
                "content": content.strip() if isinstance(content, str) else content,
                "bbox": list(bbox_vals) if bbox_vals is not None else list(bbox),
                "source_label": src_type,
                "source_id": sid if sid is not None else source_id,
            }
            if title_level is not None:
                out["title_level"] = title_level
            page_map.setdefault(page_no, []).append(out)

        if src_type == "text":
            text_level = block.get("text_level")
            if text_level is not None and int(text_level) >= 1:
                emit("title", block.get("text"), title_level=int(text_level))
            else:
                emit("text", block.get("text"))

        elif src_type == "title":
            text_level = block.get("text_level")
            emit("title", block.get("text"),
                 title_level=int(text_level) if text_level is not None else None)

        elif src_type == "image":
            emit("image", None)
            captions = block.get("image_caption")
            if isinstance(captions, list):
                for n, cap in enumerate(captions):
                    cap_text = str(cap).strip()
                    if not cap_text:
                        continue
                    # bbox 沿用 image，y1 微调到 y2 处表示在图下方
                    cap_bbox = [bbox[0], bbox[3], bbox[2], bbox[3]]
                    emit("image_caption", cap_text, bbox_vals=cap_bbox,
                         sid=f"{source_id}.cap{n}")
            footnotes = block.get("image_footnote")
            if isinstance(footnotes, list):
                for n, note in enumerate(footnotes):
                    if not isinstance(note, str) or not note.strip():
                        continue
                    emit("image_footnote", note,
                         bbox_vals=[bbox[0], bbox[3], bbox[2], bbox[3]],
                         sid=f"{source_id}.fn{n}")

        elif src_type == "table":
            captions = block.get("table_caption")
            if isinstance(captions, list):
                for n, cap in enumerate(captions):
                    cap_text = str(cap).strip()
                    if not cap_text:
                        continue
                    # bbox 沿用 table，y 调到表格上方，放在 table block 之前
                    cap_bbox = [bbox[0], bbox[1], bbox[2], bbox[1]]
                    emit("table_caption", cap_text, bbox_vals=cap_bbox,
                         sid=f"{source_id}.cap{n}")
            emit("table", block.get("table_body"))
            footnotes = block.get("table_footnote")
            if isinstance(footnotes, list):
                for n, note in enumerate(footnotes):
                    if not isinstance(note, str) or not note.strip():
                        continue
                    emit("table_footnote", note,
                         bbox_vals=[bbox[0], bbox[3], bbox[2], bbox[3]],
                         sid=f"{source_id}.fn{n}")

        elif src_type == "chart":
            image_path = block.get("img_path") or block.get("image_path")
            if not image_path:
                continue
            emit("image", None)
            captions = block.get("chart_caption")
            if isinstance(captions, list):
                for n, cap in enumerate(captions):
                    cap_text = str(cap).strip()
                    if not cap_text:
                        continue
                    cap_bbox = [bbox[0], bbox[3], bbox[2], bbox[3]]
                    emit("image_caption", cap_text, bbox_vals=cap_bbox,
                         sid=f"{source_id}.cap{n}")

        elif src_type in ("equation", "interline_equation"):
            emit("equation", block.get("text"))

        elif src_type == "code":
            emit("text", block.get("code_body") or block.get("text"))

        elif src_type == "list":
            items = block.get("list_items")
            if isinstance(items, list):
                emit("text", "\n".join(str(it) for it in items))
            else:
                emit("text", block.get("text"))

        elif src_type == "page_footnote":
            # 页脚注：保留，由 stage3 做锚点匹配并渲染为章末尾注
            emit("page_footnote", block.get("text"))

        elif src_type == "footer":
            # 唯一长文本可捞回正文；圈码注文须有同页或受限跨度证据。
            # 同文重复、页顶、块首列表或重复 footer 都不猜。
            footer_text = (block.get("text") or "").strip()
            footer_key = re.sub(r"\s+", "", footer_text)
            same_page_text = any(
                str(other.get("type", "")) == "text"
                and re.sub(r"\s+", "", other.get("text") or "") == footer_key
                for _j, other in _page_blocks.get(page_idx, []))
            note_marker = _footer_note_marker(footer_text)
            if note_marker is not None and bbox[1] >= 0.5 \
                    and footer_counts.get(footer_key, 0) == 1 and not same_page_text \
                    and (_page_has_note_marker(_page_blocks.get(page_idx, []), note_marker)
                         or _span_footer_note_marker(content_list, idx, note_marker)):
                emit("page_footnote", footer_text)
                continue
            if _front_imprint_footer_ok(content_list, idx) and note_marker is None \
                    and bbox[1] >= 0.5 and footer_counts.get(footer_key, 0) == 1 \
                    and not same_page_text:
                emit("text", footer_text)
                continue
            if len(footer_text) >= 80 and _long_footer_body_ok(footer_text) and bbox[1] >= 0.5 \
                    and footer_counts.get(footer_key, 0) == 1 and not same_page_text:
                emit("text", footer_text)
                continue

        elif src_type in _SKIP_TYPES:
            # 页眉分类（R2 规则层；病例 065 P1-A / 066 P2-A / 070 / 073）：
            # 1) 页顶运行头带（bbox[3] <= 0.10）：
            #    - 编/篇/卷/部 形状 → 运行头，跳过（P1-A，防幻影篇题）；
            #    - 同文本全书出现 ≥2 次 → 运行头，整类跳过（防每页书眉重复入正文）；
            #    - 只出现 1 次 → 可能是章节首页真实标题，保留首现为 text 交 stage2 裁决。
            # 2) 正文位 header（bbox[3] > 0.10）：
            #    - 编/篇/卷/部 形状 → 保留 title（真实分隔页）；
            #    - 其余 → 一律 text，且不参与首现去重（P2-A：防"引言"这类正文位真节标题被吞）。
            # 失败方向 = 不动作：证据不足时退回旧行为，不删正文内容。
            if src_type == "header":
                htext = (block.get("text") or "").strip()
                if htext:
                    key = re.sub(r"\s+", "", htext)
                    y2 = bbox[3]
                    is_part = bool(_PART_HEADER.match(htext))
                    # R3（病例：冷启动 chengshi）：页顶唯一「第X章」章号 banner
                    # + 同页章名（可能在 banner 下方任意位置）→ 合并成完整章题。
                    # 只处理"只有章号、章名独立成块"的版式（证据最强）；完整章题
                    # banner 不直接晋升（页眉也常是完整章题，OCR 变体逐页不同）。
                    # 失败方向=不动作：不成形状/找不到章名 → 维持旧行为。
                    if _CHAPTER_NUMBER_ONLY.match(htext):
                        follow = follow_title_names.get(idx)
                        if follow is not None:
                            j, ntext, nbbox = follow
                            # 章名里的脚注上标工件（$^{1}$）不进标题（显示层）
                            ntext_clean = re.sub(r"\$\^\{?\d+\}?\$", "", ntext).strip()
                            if ntext_clean:
                                ntext = ntext_clean
                            merged = htext + " " + ntext
                            _bbox = [min(bbox[0], nbbox[0]),
                                     min(bbox[1], nbbox[1]),
                                     max(bbox[2], nbbox[2]),
                                     max(bbox[3], nbbox[3])]
                            emit("title", merged, bbox_vals=_bbox,
                                 title_level=2)
                            consumed_title_names.add(j)
                            seen_header_texts.add(key)
                            _tok = _CHAPTER_TOKEN.search(htext)
                            if _tok:
                                promoted_chapters.add(
                                    (_tok.group(1) or _tok.group(2)).lower())
                            logger.info("R3 章首标题合并: %r + %r", htext, ntext)
                            continue
                    if y2 > 0.10:
                        if is_part:
                            emit("title", htext)
                        else:
                            emit("text", htext)
                        seen_header_texts.add(key)
                        continue
                    if is_part:
                        n_skipped += 1
                        continue
                    if header_counts.get(key, 1) >= 2:
                        # R3b（chengshi 实测）：完整章题页眉每页重复；第一次出现
                        # 通常是章首页 banner → 晋升 title，其余仍按运行头跳过。
                        _tok = _CHAPTER_TOKEN.search(htext)
                        _tok_key = (_tok.group(1) or _tok.group(2)).lower() if _tok else ""
                        if (_CHAPTER_HEADER.match(htext)
                                and not _CHAPTER_NUMBER_ONLY.match(htext)
                                and not _PART_HEADER.match(htext)
                                and _tok_key and _tok_key not in promoted_chapters
                                and header_first_idx.get(key) == idx):
                            emit("title", htext, title_level=2)
                            seen_header_texts.add(key)
                            promoted_chapters.add(_tok_key)
                            logger.info("R3b 章首页眉晋升: %r", htext)
                            continue
                        n_skipped += 1
                        continue
                    if key not in seen_header_texts:
                        seen_header_texts.add(key)
                        emit("text", htext)
                        continue
            n_skipped += 1
            continue

        else:
            # 未知类型按正文处理
            emit("text", block.get("text"))

    if n_skipped:
        logger.info(f"content_list 转换: 跳过 {n_skipped} 个 block（无 bbox 或被丢弃类型）")

    return {str(p): page_map[p] for p in sorted(page_map)}
