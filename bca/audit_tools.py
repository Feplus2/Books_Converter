# -*- coding: utf-8 -*-
"""audit_tools.py — 结构层四方一致性只读审计：structure_popo_nav_audit。

语义：把 structure.tree、popo 的 title 块、structure.toc_entries、EPUB nav.xhtml
放在同一张表上比对，暴露独立巡检 H3 一类问题：
- tree 旧化（popo 已提升的标题没回写 tree / tree 顺序与正文不一致）；
- tree 幻影节点（Default Title、页眉 header、无 page 的标题节点）；
- nav 重复 / nav 多出无承载条目 / nav 少标题；
- 印刷目次（toc_entries）在 popo 无 title 承载（目次无承载）；
- tree/popo/toc 之间的页码、层级矛盾。

工具契约（params / returns 见 @tool 声明）：
- sources 默认 ["tree","popo","toc","nav"]，可只查子集；未知来源 / 空列表拒绝；
- epub_path 可选：显式路径不存在 -> BcaError（不猜）；缺省自动找 workdir/epub
  下唯一/最新 EPUB，找不到或 nav 解析失败 -> nav 部分软失败（ok=true + note），
  其余来源照常审计；
- max_findings 默认 60：findings 列表按“严重度(high→low) + kind 固定顺序 +
  title/page”排序后截断；counts 是截断前全量计数；truncated 表示是否截断。

去重说明：同一 kind 下同一标题（归一后）只报一次（page/level 类证据合并进一条）；
nav_duplicate 按重复组报一次；nav 顺序类每个参照源（tree/toc）最多报一次。

匹配归一化（保守，失败方向=少报）：去 HTML 标签/实体 -> 去全假名括注（振り仮名）
-> 复用 format_tools.normalize（全半角/标点/压白/大小写折叠）-> 去首尾装饰符
（●○★＊*・… 等）。标题命中 = 归一后相等，或互相包含且较长一方 ≥6 字
（与 format_tools TITLE_HIT 同口径，容忍目录富化/作者括注）。
拆字/竖排拆分块：允许同页相邻、同层级、同父节点的块拼接后再匹配，命中时
evidence.joined=true 并给出 joined_from（块 id/path 列表）。
字段缺失不猜：page 缺失不做页码比对、level 缺失不做层级比对；不读/不写任何
产物，不写审计日志（纯只读）。
"""

from __future__ import annotations

import re

from .context import BcaError
from .structure_tools import _preferred_level_source
from .epub_read_tools import (
    _default_after_epub,
    _read_epub,
    _resolve_input_path,
)
from .format_tools import _strip_tags, normalize as _normalize_text
from .pdf_tools import optional_int, optional_str, optional_str_list
from .registry import tool
from .render_tools import _parse_nav_text

SOURCES = ("tree", "popo", "toc", "nav")
DEFAULT_MAX_FINDINGS = 60

#: 标题命中最小模糊长度：归一后互相包含时，较长一方需 ≥ 该长度才认（防短标题误配）
TITLE_MIN_FUZZY = 6
#: 模糊包含允许的"富化"字数（作者括注/卷次/编号等）；超过即视为不同标题（少报）
FUZZY_EXTRA_CHARS = 6
#: 短标题参与模糊包含的下限："六" 只有精确命中才算（防被"十六歳の日記"包含误配）
TITLE_MIN_FUZZY_SHORT = 3
#: 拆字/竖排拆分块最多拼几块
JOIN_MAX = 3
#: evidence 里标题展示上限
TITLE_DISPLAY_MAX = 80

_SEVERITY_RANK = {"high": 0, "medium": 1, "low": 2}
#: 排序用的 kind 固定顺序（同一严重度内稳定输出）
_KIND_ORDER = {
    "tree_phantom_node": 0,
    "toc_entry_missing_heading": 1,
    "popo_title_missing_in_tree": 2,
    "tree_title_missing_in_popo": 3,
    "title_page_mismatch": 4,
    "title_level_mismatch": 5,
    "nav_missing_title": 6,
    "nav_extra_entry": 7,
    "nav_duplicate": 8,
    "nav_level_or_order_mismatch": 9,
}

#: tree 占位标题（OCR/结构解析的默认名，不是真标题）
_PLACEHOLDER_TITLES = frozenset({
    "default title", "default-title", "untitled", "no title", "title",
})
#: tree 页眉节点标题形如 "Page 9 - header"（旧结构解析产物）
_HEADER_TITLE_RE = re.compile(r"^page\s*[0-9]+\s*-\s*header$", re.I)
#: tree 合成占位节点形如 "Page 10 - page_footnote"（旧结构解析按块补的占位节点；
#: 不是真标题，聚合报一条 low，避免几百条噪声淹没真信号）
_SYNTHETIC_NODE_RE = re.compile(r"^page\s*[0-9]+\s*-\s*[a-z_]+$", re.I)
#: 标题首尾装饰符（●/○/★/＊/・/…/dash 等；只在两端剥，不动正文）
_DECOR_CHARS = "●○◎◯◇◆■□▲△▼▽★☆＊*・·:：;；,，.。…‥—―─–-‐‑⁃※†‡〇"
#: 全假名括注（振り仮名/读音注），匹配时剥掉；含汉字/假名混排的括注（如（解説））保留
_RUBY_RE = re.compile(r"[（(]([ぁ-んァ-ヶー・\s]{1,20})[）)]")
_WS_RE = re.compile(r"\s+")

_NOTE = (
    "口径：tree=structure.tree 中有 title 的节点（含幻影节点）；popo=type=title 块；"
    "toc=structure.toc_entries；nav=EPUB nav.xhtml 的 <a>（depth 折层级）。"
    "标题匹配归一化=去标签/实体、去全假名括注、全半角/标点/压白/ASCII 折叠、"
    "去首尾装饰符；命中=相等或互相包含且较长一方 ≥6 字（容忍目录富化）；同页相邻"
    "同层同父的拆分块可拼接（evidence.joined=true）。nav_missing_title 只对主参照"
    "（popo 优先，其次 tree/toc；不做多源并集以免旧树造成假缺失）比对；nav_extra 用"
    "多源并集避免误报。旧结构解析的合成占位节点（Page N - <块类型>）聚合为一条 low。"
    "findings 按严重度+kind 排序后取前 max_findings 条（counts 为全量）；"
    "page/level 缺失不猜、不比对。"
    "纯只读：不写任何产物。"
)


# ---------------------------------------------------------------------------
# 标题归一与匹配
# ---------------------------------------------------------------------------

def _display_title(value):
    """evidence 展示用标题：去标签/压白/截断（不改变匹配口径）。"""
    if not isinstance(value, str):
        return ""
    text = _WS_RE.sub(" ", _strip_tags(value)).strip()
    if len(text) > TITLE_DISPLAY_MAX:
        return text[:TITLE_DISPLAY_MAX] + "…"
    return text


def normalize_title(value):
    """标题匹配口径：去标签/实体 -> 去振り仮名括注 -> format_tools.normalize -> 去装饰符。"""
    if not isinstance(value, str):
        return ""
    text = _strip_tags(value)
    text = _RUBY_RE.sub("", text)
    text = _normalize_text(text)
    return text.strip(_DECOR_CHARS)


def _fuzzy_contains(left, right):
    """保守互相包含：较短一方 ≥3 字、较长一方 ≥6 字，且长度差 ≤6 字。

    只容忍"目录富化/作者括注"级别差异：
    - "この本について" ⊂ "この本について（村松定孝）"（+6）→ 命中；
    - "七八六" ⊄ "十六歳の日記"（更短一侧 <3）→ 不命中；
    - "伊豆の踊子" ⊂ "伊豆の踊子ジニア版日本文学名作選——〈12〉川端康成"（+17）
      → 不命中（长的是封面/扉文字，不是同一标题的富化）。
    """
    if not left or not right or left == right:
        return False
    shorter, longer = (left, right) if len(left) <= len(right) else (right, left)
    if len(shorter) < TITLE_MIN_FUZZY_SHORT:
        return False
    if len(longer) < TITLE_MIN_FUZZY:
        return False
    if shorter not in longer:
        return False
    return len(longer) <= len(shorter) + FUZZY_EXTRA_CHARS


def _title_match(query_norm, entries, allow_joined=True):
    """在 entries 里找 query_norm：先精确、再同页相邻拼接、最后保守包含。

    返回 {"entry": 首个命中条目, "joined": bool, "entries": [命中条目...]} 或 None。
    """
    if not query_norm:
        return None
    for entry in entries:
        if entry["norm"] == query_norm:
            return {"entry": entry, "joined": False, "entries": [entry]}
    if allow_joined:
        joined = _joined_match(query_norm, entries)
        if joined is not None:
            return joined
    for entry in entries:
        if _fuzzy_contains(query_norm, entry["norm"]):
            return {"entry": entry, "joined": False, "entries": [entry]}
    return None


def _entries_joinable(left, right):
    """拆分块可拼接条件：同 page、同父节点、同层级（字段缺失则不拼，少报）。"""
    if left.get("page") is None or right.get("page") is None:
        return False
    if left["page"] != right["page"]:
        return False
    if left.get("parent_path") != right.get("parent_path"):
        return False
    left_level, right_level = left.get("level"), right.get("level")
    if left_level is not None and right_level is not None \
            and left_level != right_level:
        return False
    return True


def _joined_match(query_norm, entries):
    """同页相邻块拼接匹配（拆字/竖排拆分块），命中标 joined。"""
    count = len(entries)
    for start in range(count):
        combined = entries[start]["norm"]
        parts = [entries[start]]
        for index in range(start + 1, min(start + JOIN_MAX, count)):
            if not _entries_joinable(entries[index - 1], entries[index]):
                break
            combined += entries[index]["norm"]
            parts.append(entries[index])
            if combined == query_norm:
                return {"entry": parts[0], "joined": True, "entries": list(parts)}
    return None


def _join_evidence(match):
    """拼接命中的 evidence 字段；非拼接返回空。"""
    if not match or not match.get("joined"):
        return {}
    return {
        "joined": True,
        "joined_from": [entry.get("entry_id") for entry in match["entries"]],
        "joined_titles": [entry.get("title") for entry in match["entries"]],
    }


def _join_sequences(entries):
    """生成 entries 内同页相邻块的全部拼接候选（长度 2..JOIN_MAX）。"""
    sequences = []
    for start in range(len(entries)):
        parts = [entries[start]]
        combined = entries[start]["norm"]
        for index in range(start + 1, min(start + JOIN_MAX, len(entries))):
            if not _entries_joinable(entries[index - 1], entries[index]):
                break
            parts.append(entries[index])
            combined += entries[index]["norm"]
            sequences.append({"parts": list(parts), "norm": combined})
    return sequences


def _joined_coverage(entries, reference):
    """entries 内能通过"同页相邻拼接"命中 reference 的块 entry_id 集合。

    用于抑制拆分块的逐块误报：拼接后能对上另一方的单个标题，就不该把
    各碎片分别报 missing（失败方向=少报）。
    """
    covered = set()
    for sequence in _join_sequences(entries):
        if _title_match(sequence["norm"], reference,
                        allow_joined=False) is None:
            continue
        for part in sequence["parts"]:
            covered.add(part["entry_id"])
    return covered


def _exact_buckets(entries):
    buckets = {}
    for entry in entries:
        buckets.setdefault(entry["norm"], []).append(entry)
    return buckets


# ---------------------------------------------------------------------------
# findings 收集（去重 + 排序 + 截断）
# ---------------------------------------------------------------------------

class _FindingBag:
    """findings 容器：按 (kind, dedupe) 去重，输出前按严重度/kind/title 稳定排序。"""

    def __init__(self):
        self._items = []
        self._seen = set()

    def add(self, kind, severity, summary, evidence, dedupe=None):
        key = (kind, dedupe)
        if key in self._seen:
            return
        self._seen.add(key)
        self._items.append({
            "kind": kind,
            "severity": severity,
            "summary": summary,
            "evidence": evidence,
        })

    def sorted_items(self):
        def sort_key(item):
            evidence = item["evidence"]
            page = evidence.get("page")
            return (
                _SEVERITY_RANK.get(item["severity"], 9),
                _KIND_ORDER.get(item["kind"], 99),
                evidence.get("title") or "",
                page if isinstance(page, int) else 10 ** 9,
            )

        return sorted(self._items, key=sort_key)


# ---------------------------------------------------------------------------
# 四方来源读取
# ---------------------------------------------------------------------------

def _tree_children(tree):
    if isinstance(tree, dict):
        children = tree.get("children")
        return children if isinstance(children, list) else []
    return tree if isinstance(tree, list) else []


def _first_page(node):
    """tree 节点页码 = location 里最小 page；location 缺失/非法 -> None（不猜）。"""
    locations = node.get("location")
    if not isinstance(locations, list):
        return None
    pages = [loc.get("page") for loc in locations
             if isinstance(loc, dict)
             and isinstance(loc.get("page"), int)
             and not isinstance(loc.get("page"), bool)]
    return min(pages) if pages else None


def _collect_tree(ctx):
    """返回 tree 全部有 title 的节点（含幻影），及其中的真实标题节点。"""
    tree = ctx.structure.get("tree")
    if tree is None:
        raise BcaError(
            "structure.json 缺少 tree 字段，无法做 tree 来源审计")
    nodes = []

    def walk(node, path, parent_path):
        if not isinstance(node, dict):
            return
        title = node.get("title")
        if isinstance(title, str) and title.strip():
            level = node.get("level")
            level = level if isinstance(level, int) and not isinstance(level, bool) \
                else None
            nodes.append({
                "entry_id": "tree:" + path,
                "tree_path": path,
                "parent_path": parent_path,
                "title": _display_title(title),
                "norm": normalize_title(title),
                "node_type": node.get("type") if isinstance(node.get("type"), str) else "",
                "level": level if level is not None and level >= 1 else None,
                "page": _first_page(node),
                "block_ids": node.get("block_ids"),
            })
        children = node.get("children")
        if isinstance(children, list):
            for index, child in enumerate(children):
                walk(child, "{}[{}]".format(path, index), path)

    roots = _tree_children(tree)
    for index, root in enumerate(roots):
        walk(root, "tree[{}]".format(index), "tree")
    nodes = [node for node in nodes if node["norm"]]
    phantoms = []
    headings = []
    for node in nodes:
        reason = _phantom_reason(node)
        if reason:
            phantoms.append((node, reason))
        else:
            headings.append(node)
    return nodes, headings, phantoms


def _phantom_reason(node):
    """tree 幻影节点判定；返回 reason 或 None（不猜：只认明确特征）。"""
    raw = node["title"].strip()
    if raw.lower() in _PLACEHOLDER_TITLES:
        return "placeholder_title"
    if _HEADER_TITLE_RE.match(raw):
        return "page_header"
    if _SYNTHETIC_NODE_RE.match(raw):
        return "synthetic_page_node"
    if node["node_type"] == "header":
        return "header_node"
    if node["page"] is None:
        return "no_page"
    return None


def _collect_popo_titles(ctx):
    """popo type=title 块 -> 标题条目（保持块表顺序；page/level 缺失置 None）。"""
    entries = []
    # 与 structure_rebuild 同口径：按信息量选主层级证据（hybrid 书 title_level 常被
    # Stage1 压平，固定读它会产生大量假 level 差异）。
    primary, _stats = _preferred_level_source(ctx.popo_blocks)
    fallback = "title_level" if primary == "level" else "level"
    for index, block in enumerate(ctx.popo_blocks):
        if not isinstance(block, dict) or block.get("type") != "title":
            continue
        content = block.get("content")
        norm = normalize_title(content)
        if not norm:
            continue
        title_level = block.get(primary)
        if not isinstance(title_level, int) or isinstance(title_level, bool) \
                or title_level < 1:
            alt = block.get(fallback)
            title_level = alt if isinstance(alt, int) \
                and not isinstance(alt, bool) and alt >= 1 else None
        page = block.get("page")
        page = page if isinstance(page, int) and not isinstance(page, bool) else None
        entries.append({
            "entry_id": "popo:{}".format(block.get("id")),
            "block_id": block.get("id"),
            "index": index,
            "parent_path": None,
            "title": _display_title(content),
            "norm": norm,
            "level": title_level,
            "page": page,
        })
    return entries


def _collect_toc(ctx):
    """structure.toc_entries -> 标题条目（保持目次顺序）。"""
    raw_entries = ctx.structure.get("toc_entries")
    if not isinstance(raw_entries, list):
        raise BcaError(
            "structure.json 缺少 toc_entries 数组，无法做 toc 来源审计")
    entries = []
    for index, entry in enumerate(raw_entries):
        if not isinstance(entry, dict):
            continue
        text = entry.get("text")
        norm = normalize_title(text)
        if not norm:
            continue
        level = entry.get("level")
        level = level if isinstance(level, int) and not isinstance(level, bool) \
            and level >= 1 else None
        page = entry.get("page")
        page = page if isinstance(page, int) and not isinstance(page, bool) else None
        entries.append({
            "entry_id": "toc:{}".format(index),
            "toc_index": index,
            "title": _display_title(text),
            "norm": norm,
            "level": level,
            "page": page,
        })
    return entries


def _collect_nav(ctx, epub_path):
    """读 EPUB nav -> (条目列表, 软失败 note)。

    显式 epub_path 不存在 -> BcaError（用户给了错路径不静默吞掉）；
    缺省自动定位失败 / EPUB 读取 / nav 解析失败 -> 软失败（ok=true + note）。
    """
    if epub_path is not None:
        path = _resolve_input_path(ctx, epub_path)
    else:
        try:
            path = _default_after_epub(ctx)
        except BcaError as exc:
            return [], str(exc)
    try:
        info = _read_epub(path)
        nav_names = [name for name in info["files"] if "nav" in name.lower()]
        if not nav_names:
            return [], "EPUB 内没有 nav 文件: {}".format(path)
        parsed = _parse_nav_text(info["raws"][nav_names[0]])
    except BcaError as exc:
        return [], str(exc)
    except Exception as exc:  # noqa: BLE001 —— 契约：nav 读失败只软失败，不中断审计
        return [], "{}: {}".format(type(exc).__name__, exc)
    entries = []
    for index, node in enumerate(parsed):
        if not isinstance(node, dict):
            continue
        norm = normalize_title(node.get("title"))
        if not norm:
            continue
        depth = node.get("depth")
        depth = depth if isinstance(depth, int) and not isinstance(depth, bool) \
            and depth >= 0 else 0
        entries.append({
            "entry_id": "nav:{}".format(index),
            "nav_index": index,
            "title": _display_title(node.get("title")),
            "norm": norm,
            "depth": depth,
            "level": depth + 1,
            "href": node.get("href") if isinstance(node.get("href"), str) else "",
            "page": None,
            "parent_path": None,
        })
    return entries, ""


def _matter_labels(ctx):
    """front/back matter 的 label（nav 有承载的前后页条目标签），用于 nav_extra 判定。"""
    entries = []
    for key in ("front_matter", "back_matter"):
        matter = ctx.structure.get(key)
        if not isinstance(matter, list):
            continue
        for item in matter:
            if not isinstance(item, dict):
                continue
            label = item.get("label")
            norm = normalize_title(label)
            if norm:
                entries.append({
                    "entry_id": "{}:{}".format(key, label),
                    "title": _display_title(label),
                    "norm": norm,
                    "level": None,
                    "page": None,
                    "parent_path": None,
                })
    return entries


def _matter_page_set(ctx, key):
    """front/back matter 覆盖页集合（nav 在这些页用 structure label 承载，非 popo 标题）。"""
    pages = set()
    try:
        matter = ctx.structure.get(key)
    except BcaError:
        return pages
    if not isinstance(matter, list):
        return pages
    for item in matter:
        if not isinstance(item, dict):
            continue
        start = item.get("page_start")
        end = item.get("page_end")
        if not isinstance(start, int) or isinstance(start, bool) \
                or not isinstance(end, int) or isinstance(end, bool):
            continue
        if end >= start:
            pages.update(range(start, end + 1))
    return pages


# ---------------------------------------------------------------------------
# 各类检查
# ---------------------------------------------------------------------------

def _check_tree_phantoms(bag, phantoms):
    reasons = {
        # 占位标题是 popo.build_tree 对"首个 title 之前正文"的容器（旧结构解析产物），
        # 渲染层不读 tree，属元数据 cosmetic；不应作为高严重度阻塞验收。
        "placeholder_title": ("medium", "占位标题（不是真标题；tree 元数据，产物不受影响）"),
        "header_node": ("medium", "页眉 header 节点"),
        "page_header": ("medium", "页眉 header 节点"),
        "no_page": ("low", "无 page 的标题节点"),
    }
    synthetic = [(node, reason) for node, reason in phantoms
                 if reason == "synthetic_page_node"]
    for node, reason in phantoms:
        if reason == "synthetic_page_node":
            continue  # 聚合为一条 low（见下），避免几百条占位节点淹没真信号
        severity, reason_text = reasons.get(reason, ("medium", reason))
        bag.add(
            "tree_phantom_node", severity,
            "tree 幻影节点：{}（{}，level={}）".format(
                node["title"] or "(空)", reason_text,
                node["level"] if node["level"] is not None else "?"),
            {
                "tree_path": node["tree_path"],
                "title": node["title"],
                "title_norm": node["norm"],
                "node_type": node["node_type"],
                "level": node["level"],
                "page": node["page"],
                "reason": reason,
            },
            dedupe=node["entry_id"],
        )
    if synthetic:
        pages = sorted({node["page"] for node, _ in synthetic
                        if isinstance(node["page"], int)})
        bag.add(
            "tree_phantom_node", "low",
            "tree 含 {} 个合成占位节点（Page N - <块类型>，旧结构解析产物，"
            "不参与标题比对）".format(len(synthetic)),
            {
                "reason": "synthetic_page_node",
                "count": len(synthetic),
                "sample_pages": pages[:10],
                "sample_titles": [node["title"] for node, _ in synthetic[:5]],
            },
            dedupe="synthetic_page_node",
        )


def _near_title_match(norm, entries):
    """近似标题匹配：仅字符频率差 ≤2 且长度差 ≤2（容忍印刷目次/正文标题一字差）。

    目的：把"目次条目与正文标题只差一个字/调换一个字"的情况与"标题完全缺失"
    区分开——前者是书自身/排版差异，不应报 high。失败方向=少报：只在差异极小
    且唯一命中时认定近似。
    """
    if not norm or len(norm) < 4:
        return None
    from collections import Counter
    norm_counts = Counter(norm)
    candidates = []
    for entry in entries:
        other = entry.get("norm") or ""
        if not other or abs(len(other) - len(norm)) > 2:
            continue
        other_counts = Counter(other)
        diff = (sum((norm_counts - other_counts).values())
                + sum((other_counts - norm_counts).values()))
        if diff <= 2:
            candidates.append(entry)
    return candidates[0] if len(candidates) == 1 else None


def _check_toc_missing_heading(bag, toc_entries, popo_titles, tree_headings,
                               sources):
    """目次条目在 popo 无 title 承载（popo 未查时退回 tree）。"""
    if "popo" in sources:
        reference, reference_name = popo_titles, "popo"
    elif "tree" in sources:
        reference, reference_name = tree_headings, "tree"
    else:
        return
    for entry in toc_entries:
        match = _title_match(entry["norm"], reference)
        if match is not None:
            continue
        # 一字差/调序（书自身目录 vs 正文标题差异）不算标题缺失（失败方向=少报）
        if _near_title_match(entry["norm"], reference) is not None:
            continue
        bag.add(
            "toc_entry_missing_heading", "high",
            "目次条目无标题承载：{}（toc p{}，{} 无对应 title）".format(
                entry["title"], entry["page"], reference_name),
            {
                "title": entry["title"],
                "title_norm": entry["norm"],
                "toc_index": entry["toc_index"],
                "page": entry["page"],
                "level": entry["level"],
                "reference": reference_name,
            },
            dedupe=entry["norm"],
        )


def _check_tree_missing_in_popo(bag, tree_headings, popo_titles, sources):
    if "tree" not in sources or "popo" not in sources:
        return
    joined_covered = _joined_coverage(tree_headings, popo_titles)
    for node in tree_headings:
        if _title_match(node["norm"], popo_titles) is not None:
            continue
        if node["entry_id"] in joined_covered:
            continue  # 拆分块拼接后能对上 popo，不逐块误报
        bag.add(
            "tree_title_missing_in_popo", "medium",
            "tree 标题在 popo 无 title 块：{}（tree p{}，level={}）".format(
                node["title"], node["page"],
                node["level"] if node["level"] is not None else "?"),
            {
                "title": node["title"],
                "title_norm": node["norm"],
                "tree_path": node["tree_path"],
                "page": node["page"],
                "level": node["level"],
                "block_ids": node["block_ids"],
            },
            dedupe=node["norm"],
        )


def _check_popo_missing_in_tree(bag, popo_titles, tree_headings, sources):
    if "tree" not in sources or "popo" not in sources:
        return
    joined_covered = _joined_coverage(popo_titles, tree_headings)
    for entry in popo_titles:
        match = _title_match(entry["norm"], tree_headings)
        if match is not None:
            continue
        if entry["entry_id"] in joined_covered:
            continue  # 拆分块拼接后能对上 tree，不逐块误报
        bag.add(
            "popo_title_missing_in_tree", "high",
            "popo title 未回写 tree：{}（popo p{}，block_id={}）".format(
                entry["title"], entry["page"], entry["block_id"]),
            {
                "title": entry["title"],
                "title_norm": entry["norm"],
                "block_id": entry["block_id"],
                "page": entry["page"],
                "level": entry["level"],
            },
            dedupe=entry["norm"],
        )


def _page_mismatch_evidence(title, pages):
    evidence = {"title": title, "title_norm": title}
    evidence.update({"page_" + source: value for source, value in pages.items()})
    return evidence


def _add_page_mismatch(bag, title_norm, display, source_a, page_a,
                       source_b, page_b, extra_pages):
    pages = {source_a: page_a, source_b: page_b}
    pages.update(extra_pages)
    bag.add(
        "title_page_mismatch", "medium",
        "标题页码矛盾：{}（{} p{} vs {} p{}）".format(
            display, source_a, page_a, source_b, page_b),
        {
            "title": display,
            "title_norm": title_norm,
            "pages": pages,
            "page": page_a,
        },
        dedupe=title_norm,
    )


def _infer_page_offset(entries_a, entries_b, buckets_a, buckets_b):
    """推断两来源的整书页码偏移（印刷页 vs 扫描页；如 defend +23）。

    只在两方都有唯一精确匹配标题、页码为整数时统计差值；样本 >=3 且众数占比
    >=80% 才算一致偏移。返回 (offset, consistent, samples)：
    - 一致偏移：比对时用 page_b - offset；
    - 样本充足但偏移不一致：consistent=False（调用方跳过页码比对，失败方向=少报）；
    - 样本不足：offset=0/consistent=True（保持既有逐条比对，避免小书漏报）。
    """
    from collections import Counter
    deltas = []
    for norm in buckets_a.keys() & buckets_b.keys():
        matched_a = buckets_a[norm]
        matched_b = buckets_b[norm]
        if len(matched_a) != 1 or len(matched_b) != 1:
            continue
        page_a = matched_a[0].get("page")
        page_b = matched_b[0].get("page")
        if not (isinstance(page_a, int) and not isinstance(page_a, bool)):
            continue
        if not (isinstance(page_b, int) and not isinstance(page_b, bool)):
            continue
        deltas.append(page_b - page_a)
    if len(deltas) < 3:
        return 0, True, len(deltas)
    mode, count = Counter(deltas).most_common(1)[0]
    if count / len(deltas) >= 0.8:
        return mode, True, len(deltas)
    return 0, False, len(deltas)


def _check_page_mismatch(bag, tree_headings, popo_titles, toc_entries, sources):
    """tree/popo/toc 页码矛盾。只在各方该标题**唯一**且 page 都有值时比对（少报）。

    另做拼接块补充比对：一方单块、另一方同页拆分块拼接后命中且页码矛盾时，
    报一条并在 evidence 标 joined（拆字/竖排拆分块的页码矛盾不丢证据）。

    页码偏移（印刷目录页 vs 扫描页）先按唯一精确匹配推断整书偏移；偏移一致时
    按偏移折算后比对，偏移不一致时跳过该对页码比对（失败方向=少报）。
    """
    source_entries = {"tree": tree_headings, "popo": popo_titles,
                      "toc": toc_entries}
    buckets = {name: _exact_buckets(entries)
               for name, entries in source_entries.items()}
    pairs = []
    if "tree" in sources and "toc" in sources:
        pairs.append(("tree", "toc"))
    if "popo" in sources and "toc" in sources:
        pairs.append(("popo", "toc"))
    if "tree" in sources and "popo" in sources:
        pairs.append(("tree", "popo"))
    for source_a, source_b in pairs:
        entries_a = source_entries[source_a]
        entries_b = source_entries[source_b]
        buckets_a = buckets[source_a]
        buckets_b = buckets[source_b]
        offset, consistent, samples = _infer_page_offset(
            entries_a, entries_b, buckets_a, buckets_b)
        if not consistent:
            continue  # 偏移不一致：页码比对不可判 -> 少报
        for norm in sorted(buckets_a.keys() & buckets_b.keys()):
            matched_a = buckets_a[norm]
            matched_b = buckets_b[norm]
            if len(matched_a) != 1 or len(matched_b) != 1:
                continue
            page_a = matched_a[0]["page"]
            page_b = matched_b[0]["page"]
            if page_a is None or page_b is None or page_a == page_b - offset:
                continue
            extra = {}
            if offset:
                extra["page_offset"] = offset
                extra["page_%s_raw" % source_b] = page_b
            if source_a == "tree" and "popo" in sources:
                popo_exact = buckets["popo"].get(norm, [])
                if len(popo_exact) == 1 and popo_exact[0]["page"] is not None:
                    extra["popo"] = popo_exact[0]["page"]
            _add_page_mismatch(
                bag, norm, matched_a[0]["title"], source_a, page_a,
                source_b, page_b, extra)
        # 拼接块补充：单块 vs 同页相邻块拼接后命中的页码矛盾
        for entry in entries_a:
            if buckets_b.get(entry["norm"]):
                continue  # 精确命中已由上面的唯一性规则处理（多值不猜）
            match = _title_match(entry["norm"], entries_b)
            if match is None or not match.get("joined"):
                continue
            joined_pages = [part["page"] for part in match["entries"]
                            if part["page"] is not None]
            if entry["page"] is None or not joined_pages:
                continue
            joined_adjusted = [page - offset for page in joined_pages]
            if entry["page"] in joined_adjusted:
                continue
            evidence = {
                "title": entry["title"],
                "title_norm": entry["norm"],
                "pages": {source_a: entry["page"],
                          source_b: joined_pages},
                "page": entry["page"],
            }
            if offset:
                evidence["page_offset"] = offset
                evidence["pages_adjusted"] = {source_b: joined_adjusted}
            evidence.update(_join_evidence(match))
            bag.add(
                "title_page_mismatch", "medium",
                "标题页码矛盾（拼接块）：{}（{} p{} vs {} p{}）".format(
                    entry["title"], source_a, entry["page"],
                    source_b, "/".join(str(page) for page in joined_pages)),
                evidence,
                dedupe=entry["norm"],
            )


def _check_level_mismatch(bag, source_entries, sources):
    """tree/popo/toc 层级矛盾（各方该标题唯一且 level 都有值时比对）。"""
    order = [name for name in ("tree", "popo", "toc") if name in sources]
    if len(order) < 2:
        return
    buckets = {name: _exact_buckets(source_entries[name]) for name in order}
    norms = set()
    for name in order:
        norms |= set(buckets[name].keys())
    for norm in sorted(norms):
        levels = {}
        for name in order:
            exact = buckets[name].get(norm, [])
            if len(exact) == 1 and exact[0]["level"] is not None:
                levels[name] = exact[0]["level"]
        if len(levels) >= 2 and len(set(levels.values())) > 1:
            display = None
            for name in order:
                exact = buckets[name].get(norm, [])
                if exact:
                    display = exact[0]["title"]
                    break
            bag.add(
                "title_level_mismatch", "medium",
                "标题层级矛盾：{}（{}）".format(
                    display, "，".join("{}={}".format(k, v)
                                       for k, v in levels.items())),
                {"title": display, "title_norm": norm, "levels": levels},
                dedupe=norm,
            )


def _reference_entries(tree_headings, popo_titles, toc_entries, sources):
    references = []
    if "tree" in sources:
        references.extend(tree_headings)
    if "popo" in sources:
        references.extend(popo_titles)
    if "toc" in sources:
        references.extend(toc_entries)
    return references


def _nav_primary_reference(popo_titles, tree_headings, toc_entries, sources):
    """nav 缺失比对的主参照：popo 引擎的 nav 由 popo title 构建 → 优先 popo；
    否则依次 tree / toc。不做多源并集（旧树几百节点会造成 nav 假缺失洪泛）。"""
    if "popo" in sources and popo_titles:
        return popo_titles, "popo"
    if "tree" in sources and tree_headings:
        return tree_headings, "tree"
    if "toc" in sources and toc_entries:
        return toc_entries, "toc"
    return [], "none"


def _check_nav_missing_title(bag, nav_entries, references, sources,
                              skip_pages=None):
    if "nav" not in sources or not nav_entries:
        return
    for entry in references:
        # 前页标题由 structure label 承载（不是 popo 标题），不参与 nav 缺失判定
        page = entry.get("page")
        if skip_pages and isinstance(page, int) and page in skip_pages:
            continue
        if _title_match(entry["norm"], nav_entries) is not None:
            continue
        evidence = {
            "title": entry["title"],
            "title_norm": entry["norm"],
            "source": entry["entry_id"].split(":", 1)[0],
            "page": entry.get("page"),
        }
        for key in ("tree_path", "block_id", "toc_index"):
            if key in entry:
                evidence[key] = entry[key]
        bag.add(
            "nav_missing_title", "medium",
            "标题在 EPUB nav 无承载：{}（{}）".format(
                entry["title"], evidence["source"]),
            evidence,
            dedupe=entry["norm"],
        )


def _check_nav_extra_entry(bag, nav_entries, references, labels, sources):
    if "nav" not in sources or not nav_entries:
        return
    if "tree" not in sources and "toc" not in sources:
        return  # 无前后页 label 可判时不做 extra 判定（少报，避免误报 nav 前页条目）
    for entry in nav_entries:
        # 封面入口是 A2 有意加入 nav 的合法条目（stage3_epub 封面页修复）
        href = (entry.get("href") or "").split("#")[0].lower()
        if entry["norm"] == normalize_title("封面") or href.endswith("cover.xhtml"):
            continue
        if _title_match(entry["norm"], references) is not None:
            continue
        if labels and _title_match(entry["norm"], labels) is not None:
            continue
        bag.add(
            "nav_extra_entry", "medium",
            "nav 多出无承载条目：{}（href={}）".format(
                entry["title"], entry["href"] or "?"),
            {
                "title": entry["title"],
                "title_norm": entry["norm"],
                "nav_index": entry["nav_index"],
                "href": entry["href"],
                "level": entry["level"],
            },
            dedupe=entry["norm"],
        )


def _check_nav_duplicate(bag, nav_entries, sources, references=None):
    """nav 重复条目：区分"真重复"与"跨层同名合法"。

    - 同 norm + 同 level + 同 href → high（真重复条目）；
    - 同 norm + 同 level + 不同 href → medium（同深度同名，疑似重复，需 BCA 判断）；
    - 同 norm 但 level 不同 → 不报（合法：如「注」章内作品小标题与顶层作品章题同名）；
    - nav 同名次数 ≤ 主参照（popo title）同名次数 → 合法重复，不报（如 nav
      展开到第 3 层后每节末「思考题」大量同名）。失败方向=少报。
    """
    if "nav" not in sources or not nav_entries:
        return
    reference_counts = {}
    for item in references or []:
        norm = item.get("norm")
        if norm:
            reference_counts[norm] = reference_counts.get(norm, 0) + 1
    buckets = {}
    for entry in nav_entries:
        buckets.setdefault(entry["norm"], []).append(entry)
    for norm in sorted(buckets):
        entries = buckets[norm]
        if len(entries) < 2:
            continue
        levels = {entry["level"] for entry in entries}
        if len(levels) > 1:
            continue  # 跨层同名合法（失败方向=少报，不误报 high）
        # 第 3 层 nav 里每节末「思考题」这类合法同名大量出现；主参照同名
        # 次数不少于 nav 时视为合法重复（失败方向=少报，绝不误报）。
        if reference_counts.get(norm, 0) >= len(entries):
            continue
        hrefs = [entry["href"] for entry in entries]
        same_href = len(set(hrefs)) == 1
        bag.add(
            "nav_duplicate", "high" if same_href else "medium",
            "nav {}条目：{}（{} 次{}）".format(
                "重复" if same_href else "同层同名",
                entries[0]["title"], len(entries),
                "" if same_href else "，href 不同"),
            {
                "title": entries[0]["title"],
                "title_norm": norm,
                "nav_indices": [entry["nav_index"] for entry in entries],
                "hrefs": hrefs,
                "levels": sorted(levels),
                "count": len(entries),
                "same_href": same_href,
            },
            dedupe=norm,
        )


def _check_nav_level(bag, nav_entries, source_entries, sources):
    """nav depth 层级 vs tree/toc level 矛盾（标题唯一匹配时比对）。"""
    if "nav" not in sources or not nav_entries:
        return
    for source in ("tree", "toc"):
        if source not in sources:
            continue
        levels_by_norm = {}
        for item in source_entries[source]:
            if item.get("level") is not None:
                levels_by_norm.setdefault(item["norm"], set()).add(item["level"])
        nav_levels_by_norm = {}
        for entry in nav_entries:
            nav_levels_by_norm.setdefault(entry["norm"], set()).add(entry["level"])
        for nav_entry in nav_entries:
            # 同名跨层（如「注」内作品小标题 vs 顶层作品章题）有歧义 → 不判
            if len(levels_by_norm.get(nav_entry["norm"], set())) > 1:
                continue
            if len(nav_levels_by_norm.get(nav_entry["norm"], set())) > 1:
                continue
            match = _title_match(nav_entry["norm"], source_entries[source])
            if match is None or match["joined"]:
                continue
            reference = match["entry"]
            if reference["level"] is None:
                continue
            if reference["level"] == nav_entry["level"]:
                continue
            bag.add(
                "nav_level_or_order_mismatch", "medium",
                "nav 层级与 {} 不一致：{}（nav level={} vs {} level={}）".format(
                    source, nav_entry["title"], nav_entry["level"],
                    source, reference["level"]),
                {
                    "title": nav_entry["title"],
                    "title_norm": nav_entry["norm"],
                    "nav_index": nav_entry["nav_index"],
                    "nav_level": nav_entry["level"],
                    "reference": source,
                    "reference_level": reference["level"],
                },
                dedupe=("nav_level", source, nav_entry["norm"]),
            )


def _check_nav_order(bag, nav_entries, reference_entries, reference_name,
                     sources, skip_pages=None):
    """nav 正文顺序 vs 主参照（popo 优先，其次 tree/toc）：有倒序报一条。"""
    if "nav" not in sources or not reference_entries:
        return
    if skip_pages:
        reference_entries = [e for e in reference_entries
                             if not (isinstance(e.get("page"), int)
                                     and e["page"] in skip_pages)]
    matcher = _NavReferenceMatcher(reference_entries)
    pairs = []
    for nav_entry in nav_entries:
        index = matcher.match(nav_entry["norm"], nav_entry["title"])
        if index is not None:
            pairs.append((index, nav_entry))
    if len(pairs) < 2:
        return
    inversions = 0
    first_pair = None
    for outer in range(len(pairs)):
        for inner in range(outer + 1, len(pairs)):
            if pairs[outer][0] > pairs[inner][0]:
                inversions += 1
                if first_pair is None:
                    first_pair = {
                        "earlier_nav": pairs[outer][1]["title"],
                        "later_nav": pairs[inner][1]["title"],
                    }
    if not inversions:
        return
    bag.add(
        "nav_level_or_order_mismatch", "medium",
        "nav 顺序与 {} 顺序不一致（{} 处倒序）".format(reference_name, inversions),
        {
            "title": "nav_order",
            "reference": reference_name,
            "inversions": inversions,
            "first_pair": first_pair,
            "nav_order": [entry["title"] for _index, entry in pairs],
            "reference_order": [reference_entries[index]["title"]
                                for index in sorted(index for index, _ in pairs)],
        },
        dedupe=("nav_order", reference_name),
    )


class _NavReferenceMatcher:
    """nav 条目 -> 参照源条目下标（精确/包含匹配；每个参照条目最多用一次）。"""

    def __init__(self, reference_entries):
        self._entries = reference_entries
        self._used = set()

    def match(self, norm, title):
        if not norm:
            return None
        candidates = []
        for index, entry in enumerate(self._entries):
            if index in self._used or not entry["norm"]:
                continue
            if entry["norm"] == norm:
                candidates.append((0, index))
                continue
            if _fuzzy_contains(norm, entry["norm"]):
                candidates.append((1, index))
        if not candidates:
            return None
        candidates.sort()
        chosen = candidates[0][1]
        self._used.add(chosen)
        return chosen


# ---------------------------------------------------------------------------
# 工具：structure_popo_nav_audit
# ---------------------------------------------------------------------------

@tool(
    name="structure_popo_nav_audit",
    summary="只读审计 structure.tree / popo title / toc_entries / EPUB nav 四方一致性："
            "tree 旧化/幻影节点、目次无承载、页码层级矛盾、nav 重复/多出/缺失/顺序"
            "（H3 取证；纯只读不写盘）",
    params={
        "sources": {"type": "list[str]", "required": False,
                    "default": ["tree", "popo", "toc", "nav"],
                    "desc": "要审计的来源子集，取值 tree/popo/toc/nav；默认四项全查"},
        "epub_path": {"type": "str", "required": False,
                      "desc": "可选 EPUB 路径；缺省 workdir/epub 下唯一/最新 EPUB，"
                              "自动定位失败时 nav 部分软失败（ok=true + note）"},
        "max_findings": {"type": "int", "required": False, "default": 60,
                         "desc": "findings 最多返回条数（按严重度/kind 排序后截断；"
                                 "全量计数见 counts）"},
    },
    returns={
        "sources": "dict{tree_nodes,popo_titles,toc_entries,nav_entries}：各来源计入"
                   "条目数（tree_nodes 含幻影节点；未请求的来源计 0）",
        "findings": "list[{kind, severity:high|medium|low, summary, evidence}]："
                    "按严重度+kind+title/page 排序，≤max_findings；evidence 含 "
                    "title/title_norm/page/block_id/tree_path/nav_index/href/levels/"
                    "joined/joined_from 等（按 kind）",
        "counts": "dict{high,medium,low,total}：截断前全量计数",
        "truncated": "bool：findings 是否被 max_findings 截断",
        "heading_attachments": "{active_sources:[block_id],pending:list}：有效源标签不承担独立nav义务，失效关系不豁免",
        "note": "str：匹配口径 + nav 软失败原因（若有）",
    },
    tags=("structure", "epub", "read"),
)
def structure_popo_nav_audit(ctx, params):
    sources = _requested_sources(params)
    epub_path = optional_str(params, "epub_path")
    max_findings = optional_int(
        params, "max_findings", DEFAULT_MAX_FINDINGS, minimum=1)

    tree_nodes, tree_headings, tree_phantoms = [], [], []
    popo_titles, toc_entries, nav_entries = [], [], []
    notes = []
    if "tree" in sources:
        tree_nodes, tree_headings, tree_phantoms = _collect_tree(ctx)
    if "popo" in sources:
        popo_titles = _collect_popo_titles(ctx)
    if "toc" in sources:
        toc_entries = _collect_toc(ctx)
    if "nav" in sources:
        nav_entries, nav_note = _collect_nav(ctx, epub_path)
        if nav_note:
            notes.append("nav 软失败（其余来源照常审计）: " + nav_note)

    # A verified lead is represented by its target heading, not an independent
    # nav obligation. Filter by exact source block identity, never title text or
    # page alone; mixed/unknown tree nodes retain the original audit behavior.
    from .heading_attachments import heading_state
    attachments = heading_state(ctx)
    attached_ids = attachments["source_ids"]
    if attached_ids:
        lead_by_id = {lead["id"]: lead for lead in attachments["by_target"].values()}
        def attached_node(node):
            ids = node.get("block_ids")
            if not isinstance(ids, list) or not ids:
                return False
            if all(isinstance(i, int) and not isinstance(i, bool)
                   and i in attached_ids for i in ids):
                return True
            # popo.tree starts a title node with block_ids=[title.id], then
            # appends its body blocks. Recognize only that exact leading title
            # identity + page + normalized content; arbitrary mixed nodes stay.
            lead = lead_by_id.get(ids[0]) if isinstance(ids[0], int) and not isinstance(ids[0], bool) else None
            return bool(lead and node.get("page") == lead["page"]
                        and node.get("norm") == normalize_title(lead["content"]))
        popo_titles = [entry for entry in popo_titles if entry["block_id"] not in attached_ids]
        tree_nodes = [node for node in tree_nodes if not attached_node(node)]
        tree_headings = [node for node in tree_headings if not attached_node(node)]
        tree_phantoms = [(node, why) for node, why in tree_phantoms if not attached_node(node)]
        notes.append("有效heading_attachments的源标签由目标部/章承载，源块身份/来源字段原样保留")
    for pending in attachments["pending"]:
        notes.append("heading_attachment pending: " + pending["reason"])

    bag = _FindingBag()
    if "tree" in sources:
        _check_tree_phantoms(bag, tree_phantoms)
    if "toc" in sources:
        _check_toc_missing_heading(bag, toc_entries, popo_titles,
                                   tree_headings, sources)
    _check_tree_missing_in_popo(bag, tree_headings, popo_titles, sources)
    _check_popo_missing_in_tree(bag, popo_titles, tree_headings, sources)
    source_entries = {
        "tree": tree_headings,
        "popo": popo_titles,
        "toc": toc_entries,
    }
    _check_page_mismatch(bag, tree_headings, popo_titles, toc_entries, sources)
    _check_level_mismatch(bag, source_entries, sources)

    references = _reference_entries(
        tree_headings, popo_titles, toc_entries, sources)
    nav_reference, nav_reference_name = _nav_primary_reference(
        popo_titles, tree_headings, toc_entries, sources)
    front_pages = _matter_page_set(ctx, "front_matter")
    labels = _matter_labels(ctx) if ("tree" in sources or "toc" in sources) else []
    _check_nav_missing_title(bag, nav_entries, nav_reference, sources,
                             skip_pages=front_pages)
    _check_nav_extra_entry(bag, nav_entries, references, labels, sources)
    _check_nav_duplicate(bag, nav_entries, sources, nav_reference)
    _check_nav_level(bag, nav_entries, source_entries, sources)
    order_reference, order_name = nav_reference, nav_reference_name
    if not order_reference:
        if "tree" in sources:
            order_reference, order_name = tree_headings, "tree"
        elif "toc" in sources:
            order_reference, order_name = toc_entries, "toc"
    _check_nav_order(bag, nav_entries, order_reference, order_name, sources,
                     skip_pages=front_pages)

    all_findings = bag.sorted_items()
    counts = {"high": 0, "medium": 0, "low": 0,
              "total": len(all_findings)}
    for finding in all_findings:
        severity = finding["severity"]
        if severity in counts:
            counts[severity] += 1

    note = _NOTE
    if notes:
        note = note + "；" + "；".join(notes)
    return {
        "heading_attachments": {"active_sources": sorted(attached_ids),
                                "pending": attachments["pending"]},
        "sources": {
            "tree_nodes": len(tree_nodes),
            "popo_titles": len(popo_titles),
            "toc_entries": len(toc_entries),
            "nav_entries": len(nav_entries),
        },
        "findings": all_findings[:max_findings],
        "counts": counts,
        "truncated": len(all_findings) > max_findings,
        "note": note,
    }


def _requested_sources(params):
    """sources 参数校验：默认四项全查；未知来源/空列表/非字符串拒绝。"""
    raw = optional_str_list(params, "sources")
    if raw is None:
        return list(SOURCES)
    sources = []
    for name in raw:
        if name not in SOURCES:
            raise BcaError("sources 含未知来源 {}；可选: {}".format(
                name, "/".join(SOURCES)))
        if name not in sources:
            sources.append(name)
    if not sources:
        raise BcaError("sources 不能是空列表；可选: {}".format(
            "/".join(SOURCES)))
    return sources
