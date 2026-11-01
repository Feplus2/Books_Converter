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
    - 文本里仍有未转义 `$`（可能数学区）或含 `\\(`/`\\[` 数学定界 → 混排拿不准，整段原样；
    - 否则 `\\$`→`$`、`\\_`→`_`。
    """
    if not isinstance(text, str) or not text:
        return text
    if not any(tok in text for tok in _MD_ESCAPE_TRIGGER):
        return text
    # 只替换"未被反斜杠转义的 +$ / +_"（双反斜杠 \$/\\_ 不属于目标工件）
    without = re.sub(r"(?<!\\)\\\$", "$", text)
    # 去掉转义后仍有未转义 $ / LaTeX 数学定界 → 拿不准，原样（不破坏 LaTeX）
    if re.search(r"(?<!\\)\$", text) or "\\(" in text or "\\[" in text:
        return text
    return re.sub(r"(?<!\\)\\_", "_", without)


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
