# -*- coding: utf-8 -*-
"""exam.footnote_link_audit — 脚注 binding / 产物链接图审计（task-13 可选件）。

输入（全部只读）：
  <workdir>/popo_blocks.json（或 structure.json 的 popo_blocks_file）
  <workdir>/footnote_bindings.json（可选；schema 见 docs/BCA-脚注映射-挂账.md §8.1）
  产物：<workdir>/epub/*.epub、<workdir>/md/*.md（也可 --epub/--md 显式指定）

输出（结构化 dict）：
  stats   覆盖率 marker_coverage、未绑计数与原因 unbound_by_cause、悬空/重复/未引用
  findings [{kind, severity(fail|info|unknown), reason, evidence}]
  verdict pass|fail|unknown（有 fail=findings 即 fail；产物缺失=unknown；否则 pass）

编号口径（与 BCA 单一来源）：marker 识别与注文开头编号直接复用
`bca.footnote_tools` 的 `_marker_occurrences`/`_occurrence_flags`/`_note_leading`/
`_marker_key`（块首/紧邻圈码按列表编号少报，数学区与 CIP 编套同样不扫），不再自己
维护一套圈码/上标正则。原因分类只做 data-side 的 4 类：no_page_footnote/
notes_unnumbered/number_mismatch/same_number_unbound；后两类是「有号不符」与
「同形同号注文存在但未绑」。本模块没有候选层证据，不复制 BCA 的 low_conf/
candidate_available/no_candidate，需要它们看 BCA footnote_audit。

min_coverage（默认 None = 旧判定不变）：显式给出门槛时，marker 绑定覆盖率低于门槛
报 binding_coverage_below_min（fail）。未绑原因只作证据，不抵扣覆盖率——
"原因已分类"不等于通过；若同时缺 binding 文件或产物缺失，reason/evidence 会写明
「不代表成品验收通过」，不会让 fail 看起来像成品已验收。

失败方向=少报：拿不准（产物缺失/结构异常/无法定位）一律 unknown 或省略，
绝不把不确定判成 fail；未引用注文只报 info（内容保留是合法状态）。

运行（仓库根）：
  PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -m exam.footnote_link_audit \
      --workdir _regress/agent-runs/bca-fn-001/<book> --out report.json \
      [--min-coverage 0.9]
"""

import argparse
import json
import re
import sys
import zipfile
from pathlib import Path

try:                                    # 尽量复用 exam.common.norm（只读）
    from exam.common import norm
except ImportError:                     # -m / -I 场景兜底
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from exam.common import norm

try:                                    # 编号口径单一来源：BCA footnote_tools
    from bca.footnote_tools import (
        _is_cip_like,
        _is_list_numbering_marker,
        _marker_key,
        _marker_occurrences,
        _note_leading,
        _occurrence_flags,
        MARKER_CONTAINER_TYPES,
    )
except ImportError:                     # 脚本目录/ -I 场景兜底
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from bca.footnote_tools import (
        _is_cip_like,
        _is_list_numbering_marker,
        _marker_key,
        _marker_occurrences,
        _note_leading,
        _occurrence_flags,
        MARKER_CONTAINER_TYPES,
    )

TXT_SPLIT = "<|txt_split|>"

_HTML_TAG_RE = re.compile(r"<[^>]+>")
_FNREF_RE = re.compile(
    r'<a\b[^>]*epub:type="noteref"[^>]*>', re.S)
_ID_RE = re.compile(r'\bid="([^"]+)"')
_HREF_RE = re.compile(r'\bhref="#([^"]+)"')
_MD_REF_RE = re.compile(r"\[\^([^\]]+)\](?!:)")
_MD_DEF_RE = re.compile(r"^\[\^([^\]]+)\]:", re.M)


# ---------------------------------------------------------------- 基本功

def _load_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError):
        return None


def _content(block) -> str:
    c = block.get("content") if isinstance(block, dict) else None
    return c.replace(TXT_SPLIT, " ") if isinstance(c, str) else ""


def _markers(text: str) -> list:
    """块文本里可被渲染层 claim 的 marker（BCA 口径 + 列表编号少报守卫）。

    单一来源：`_marker_occurrences` 负责形态（latex/html/unicode 上标、方括号、
    圈码①-㉟），`_occurrence_flags` + `_is_list_numbering_marker` 负责把
    块首圈码/紧邻圈码按列表编号少报（不造幽灵 marker）。
    """
    out = []
    for occurrence in _marker_occurrences(text):
        marker = occurrence["marker"]
        if marker in out:
            continue
        flagged = dict(occurrence, flags=_occurrence_flags(text, occurrence))
        if _is_list_numbering_marker(flagged):
            continue
        out.append(marker)
    return out


def _marker_core(marker: str) -> str:
    """marker 外壳归一（$^{x}$ / ^{x} / <sup>x</sup> → x）。"""
    core = (marker or "").strip()
    for _ in range(2):
        m = re.match(r"^\$?\^\{([^{}]+)\}\$?$", core) or \
            re.match(r"^<sup>(.*?)</sup>$", core, re.S)
        if not m:
            break
        core = m.group(1).strip()
    return core


def _marker_found_in_block(block, marker: str) -> bool:
    """binding.marker 能否在块文本里定位（外壳归一后：<sup>x</sup> / 裸 x）。

    与渲染层同口径：先把 $^{x}$ / ^{x} 归一成 <sup>x</sup> 再查，否则
    MinerU 上标形态会被误判成"marker 对不上"。
    """
    core = _marker_core(marker)
    if not core:
        return False
    text = _content(block)
    text = re.sub(r"\$\^\{([^{}]+)\}\$", r"<sup>\1</sup>", text)
    text = re.sub(r"\^\{([^{}]+)\}", r"<sup>\1</sup>", text)
    return f"<sup>{core}</sup>" in text or core in text


def _note_key(block):
    """注文块开头编号 key（BCA `_note_leading` 同口径）；无编号返回 None。

    ①-㉟ / $^{x}$ / <sup>x</sup> / [n] / N. / 字母 / *†‡§¶ 都算「有号」，
    不再只有 ①-⑩ 与裸数字。
    """
    leading = _note_leading(_content(block), allow_space_number=True)
    return leading["key"] if leading else None


def _note_text(block) -> str:
    """注文正文（剥首编号）用于"内容仍在产物里"核对。"""
    t = _content(block).strip()
    t = re.sub(r"^\$\^\{[^{}]*\}\$", "", t)
    t = re.sub(r"^<sup>.*?</sup>", "", t)
    t = re.sub(r"^[①②③④⑤⑥⑦⑧⑨⑩]\s*", "", t)
    t = re.sub(r"^\d{1,2}[.、]\s*", "", t)
    t = re.sub(r"^\*\s*", "", t)
    return t.strip()


def _find_product(workdir: Path, explicit, subdir: str, patterns) -> Path | None:
    if explicit:
        p = Path(explicit)
        return p if p.is_file() else None
    d = workdir / subdir
    if d.is_dir():
        files = [p for p in d.rglob("*") if p.is_file()
                 and any(p.match(pat) for pat in patterns)]
        if files:
            return sorted(files)[-1]
    files = [p for p in workdir.glob(patterns[0]) if p.is_file()]
    return sorted(files)[-1] if files else None


# ---------------------------------------------------------------- 数据层审计

UNBOUND_CAUSES = ("no_page_footnote", "notes_unnumbered", "number_mismatch",
                  "same_number_unbound")


def _unbound_cause(marker: str, page, page_notes: dict) -> str:
    """未绑原因（只做 data-side 4 类；与 BCA 编号口径同源）。

    - no_page_footnote：本页没有 page_footnote 注文块；
    - notes_unnumbered：本页注文全部无开头编号（BCA `_note_leading` 口径，
      ⑪/$^{*}$/<sup>/[n] 都算有号）；
    - number_mismatch：本页注文有号，但没有一条与 marker 同形同号（4 对 ④ 也算不符）；
    - same_number_unbound：本页有同形同号注文，但该 marker 未绑。本模块没有候选层，
      不区分「有候选未绑（BCA candidate_available）」与「候选层没给候选
      （BCA no_candidate）」，也不复制 low_conf。
    """
    notes = page_notes.get(page, []) if isinstance(page, int) else []
    if not notes:
        return "no_page_footnote"
    numbered = [key for key in (_note_key(n) for n in notes) if key is not None]
    if not numbered:
        return "notes_unnumbered"
    key = _marker_key(_marker_core(marker))
    if key is not None and any(note_key == key for note_key in numbered):
        return "same_number_unbound"
    return "number_mismatch"


def _marker_stats(stats: dict, marker_pairs: list, notes: list, bound: set):
    """补齐 marker 覆盖率与未绑原因（bound=(marker_block_id, core) 集合）。"""
    page_notes = {}
    for note in notes:
        page = note.get("page")
        if isinstance(page, int):
            page_notes.setdefault(page, []).append(note)
    total = len(marker_pairs)
    unbound = [(mid, marker, page) for mid, marker, page in marker_pairs
               if (mid, _marker_core(marker)) not in bound]
    causes = dict.fromkeys(UNBOUND_CAUSES, 0)
    for _mid, marker, page in unbound:
        causes[_unbound_cause(marker, page, page_notes)] += 1
    stats["unbound_markers_total"] = len(unbound)
    stats["unbound_by_cause"] = causes
    stats["unbound_by_cause_note"] = (
        "原因只作证据，不抵扣覆盖率；本模块无候选层，只报 data-side 4 类"
        "（same_number_unbound = 同形同号注文存在但未绑，对应 BCA 的 "
        "candidate_available/no_candidate 两类合并）；low_conf 看 BCA footnote_audit")
    # 覆盖率与 min_coverage 门槛统一取 markers_bound 一个来源
    stats["markers_bound"] = total - len(unbound)
    stats["marker_coverage"] = (
        round(stats["markers_bound"] / total, 4) if total else None)


def _audit_bindings(workdir: Path, blocks: list, findings: list) -> dict:
    by_id = {b.get("id"): b for b in blocks if isinstance(b, dict)}
    notes = [b for b in blocks if isinstance(b, dict)
             and b.get("type") == "page_footnote"]
    markers_total = 0
    marker_pairs = []
    for b in blocks:
        if not isinstance(b, dict):
            continue
        if b.get("type") not in MARKER_CONTAINER_TYPES:
            continue
        content = _content(b)
        if _is_cip_like(content):
            # CIP/版权编目串里的圈码是分类号，不是 footian marker（BCA 同口径少报）
            continue
        for marker in _markers(content):
            markers_total += 1
            marker_pairs.append((b.get("id"), marker, b.get("page")))
    bpath = workdir / "footnote_bindings.json"
    stats = {"markers_total": markers_total, "markers_bound": 0,
             "bindings_total": 0, "bindings_valid": 0,
             "dangling_bindings": 0, "ambiguous_bindings": 0,
             "bindings_unsupported_target": 0,
             "notes_total": len(notes), "notes_targeted": 0,
             "notes_unreferenced": 0}
    if not bpath.is_file():
        stats["binding_file"] = False
        stats["notes_unreferenced"] = len(notes)
        _marker_stats(stats, marker_pairs, notes, set())
        return stats
    raw = _load_json(bpath)
    if not isinstance(raw, dict) or not isinstance(raw.get("bindings"), list):
        findings.append({"kind": "binding_file_broken", "severity": "unknown",
                         "reason": "footnote_bindings.json 无法解析，跳过绑定审计",
                         "evidence": {"path": str(bpath)}})
        _marker_stats(stats, marker_pairs, notes, set())
        return stats
    stats["binding_file"] = True
    bindings = [x for x in raw.get("bindings") or [] if isinstance(x, dict)]
    stats["bindings_total"] = len(bindings)
    grouped = {}
    targeted = set()
    for b in bindings:
        mid, nid = b.get("marker_block_id"), b.get("note_block_id")
        marker = b.get("marker")
        if not isinstance(marker, str) or not marker.strip():
            stats["dangling_bindings"] += 1
            findings.append({"kind": "binding_bad_marker", "severity": "fail",
                             "reason": "binding.marker 为空/非字符串",
                             "evidence": {"binding": b}})
            continue
        core = _marker_core(marker)
        grouped.setdefault((mid, core), []).append(b)
        mb, nb = by_id.get(mid), by_id.get(nid)
        marker_ok = (isinstance(mb, dict)
                     and _marker_found_in_block(mb, marker))
        if not isinstance(mb, dict) or not marker_ok:
            stats["dangling_bindings"] += 1
            findings.append({
                "kind": "binding_dangling", "severity": "fail",
                "reason": ("marker 块不存在 / marker 文本在块里定位不到"
                           "（渲染层会忽略，不造链接）"),
                "evidence": {"marker_block_id": mid, "note_block_id": nid,
                             "marker": marker,
                             "marker_block_exists": isinstance(mb, dict),
                             "marker_found": marker_ok}})
        elif not isinstance(nb, dict):
            stats["dangling_bindings"] += 1
            findings.append({
                "kind": "binding_dangling", "severity": "fail",
                "reason": "注文块不存在（渲染层会忽略，不造链接）",
                "evidence": {"marker_block_id": mid, "note_block_id": nid,
                             "marker": marker}})
        elif nb.get("type") != "page_footnote":
            # 数据层可理解但本轮渲染层只消费 page_footnote：info 不判失败
            stats["bindings_unsupported_target"] += 1
            findings.append({
                "kind": "binding_target_type_unsupported", "severity": "info",
                "reason": ("注文目标不是 page_footnote（本轮只消费 "
                           "page_footnote，渲染层会忽略该条；内容不丢）"),
                "evidence": {"marker_block_id": mid, "note_block_id": nid,
                             "note_type": nb.get("type"),
                             "marker": marker}})
        else:
            stats["bindings_valid"] += 1
            targeted.add(nid)
    for (mid, core), items in grouped.items():
        if len({x.get("note_block_id") for x in items}) > 1:
            stats["ambiguous_bindings"] += 1
            findings.append({
                "kind": "binding_ambiguous", "severity": "fail",
                "reason": "同块同 marker 指向多个注文（渲染层整组丢弃）",
                "evidence": {"marker_block_id": mid, "marker": core}})
    bound_keys = {(mid, core) for (mid, core) in grouped
                  if by_id.get(mid)} & {(mid, _marker_core(marker))
                                        for mid, marker, _page in marker_pairs}
    _marker_stats(stats, marker_pairs, notes, bound_keys)
    stats["notes_targeted"] = len(targeted)
    stats["notes_unreferenced"] = len(
        [n for n in notes if n.get("id") not in targeted])
    dangling_notes = [n.get("id") for n in notes
                      if n.get("id") not in targeted]
    if dangling_notes:
        # 未引用注文只报 info（doc §5：不判失败，保留）
        findings.append({
            "kind": "notes_unreferenced", "severity": "info",
            "reason": f"{len(dangling_notes)} 条页脚注/章末注未被 binding 引用"
                      "（旧规则/原位置保留，内容不丢）",
            "evidence": {"note_block_ids": dangling_notes[:50],
                         "count": len(dangling_notes)}})
    return stats


# ---------------------------------------------------------------- 产物审计

def _epub_files_text(epub: Path):
    """[(name, text)]；坏 zip 返回 None。"""
    try:
        with zipfile.ZipFile(epub) as z:
            out = []
            for name in z.namelist():
                if not name.endswith((".xhtml", ".html")):
                    continue
                out.append((name, z.read(name).decode("utf-8", "replace")))
            return out
    except (OSError, zipfile.BadZipFile):
        return None


def _audit_epub(epub: Path | None, findings: list,
                strict_ids: bool = False) -> dict:
    """EPUB 链接图审计。strict_ids=True（binding 模式）时跨文件重复 id 判
    fail；legacy 无 binding 的跨文件同号是既有格式，只报 info（失败方向=少报）。"""
    stats = {"epub": str(epub) if epub else "", "epub_files": 0,
             "noteref": 0, "note_ids": 0, "backlinks": 0,
             "dangling_href": 0, "dangling_backlink": 0, "duplicate_ids": 0,
             "cross_file_duplicate_ids": 0}
    if epub is None:
        findings.append({"kind": "epub_missing", "severity": "unknown",
                         "reason": "未找到 EPUB 产物，跳过链接图审计",
                         "evidence": {}})
        return stats
    files = _epub_files_text(epub)
    if files is None:
        findings.append({"kind": "epub_broken", "severity": "unknown",
                         "reason": "EPUB 无法解包，跳过链接图审计",
                         "evidence": {"path": str(epub)}})
        return stats
    all_text = []
    id_files = {}       # id -> [文件名]（跨文件重复检查）
    for name, text in files:
        stats["epub_files"] += 1
        all_text.append(text)
        ids = _ID_RE.findall(text)
        id_set = set(ids)
        for ident in id_set:
            id_files.setdefault(ident, []).append(name)
        if len(ids) != len(id_set):
            stats["duplicate_ids"] += len(ids) - len(id_set)
            findings.append({"kind": "epub_duplicate_id", "severity": "fail",
                             "reason": f"{name} 存在重复 id",
                             "evidence": {"file": name}})
        for href in _HREF_RE.findall(text):
            if href.startswith("fnref_"):
                stats["backlinks"] += 1
                if href not in id_set:
                    stats["dangling_backlink"] += 1
                    findings.append({
                        "kind": "epub_dangling_backlink", "severity": "fail",
                        "reason": "注文回链目标 fnref_* 不在同一文件",
                        "evidence": {"file": name, "href": "#" + href}})
        for tag in _FNREF_RE.findall(text):
            stats["noteref"] += 1
            m = re.search(r'\bhref="#([^"]+)"', tag)
            target = m.group(1) if m else ""
            if not target or target not in id_set:
                stats["dangling_href"] += 1
                findings.append({
                    "kind": "epub_dangling_noteref", "severity": "fail",
                    "reason": "noteref 链接目标不在同一文件（悬空）",
                    "evidence": {"file": name, "href": "#" + target}})
        stats["note_ids"] += len(re.findall(
            r'<p\b[^>]*class="footnote"[^>]*\bid="fn_\d+"', text))
    cross_dups = {ident: names for ident, names in id_files.items()
                  if len(names) > 1}
    stats["cross_file_duplicate_ids"] = len(cross_dups)
    if cross_dups:
        sample = dict(sorted(cross_dups.items())[:20])
        findings.append({
            "kind": "epub_duplicate_id_cross_file",
            "severity": "fail" if strict_ids else "info",
            "reason": (f"{len(cross_dups)} 个 id 在多个 xhtml 文件重复出现"
                       + ("（跨文件 #id 可能命中错误目标）" if strict_ids
                          else "（legacy 无 binding 的既有格式，本轮挂账不改）")),
            "evidence": {"ids": sample}})
    stats["_plain"] = norm("".join(_HTML_TAG_RE.sub(" ", t) for t in all_text))
    return stats


def _audit_md(md: Path | None, findings: list,
              strict_ids: bool = False) -> dict:
    stats = {"md": str(md) if md else "", "md_refs": 0, "md_defs": 0,
             "md_dangling": 0, "md_unreferenced_defs": 0,
             "md_duplicate_defs": 0}
    if md is None:
        findings.append({"kind": "md_missing", "severity": "unknown",
                         "reason": "未找到 Markdown 产物，跳过 [^id] 审计",
                         "evidence": {}})
        return stats
    try:
        text = md.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        findings.append({"kind": "md_broken", "severity": "unknown",
                         "reason": "Markdown 无法读取", "evidence": {}})
        return stats
    refs = _MD_REF_RE.findall(text)
    defs = _MD_DEF_RE.findall(text)
    stats["md_refs"], stats["md_defs"] = len(refs), len(defs)
    dangling = [r for r in refs if r not in defs]
    unreferenced = [d for d in defs if d not in refs]
    dup_defs = sorted({d for d in defs if defs.count(d) > 1})
    stats["md_dangling"] = len(dangling)
    stats["md_unreferenced_defs"] = len(unreferenced)
    stats["md_duplicate_defs"] = len(dup_defs)
    if dangling:
        findings.append({"kind": "md_dangling_ref", "severity": "fail",
                         "reason": f"{len(dangling)} 个 [^id] 引用没有定义",
                         "evidence": {"refs": dangling[:20]}})
    if unreferenced:
        findings.append({"kind": "md_unreferenced_def", "severity": "info",
                         "reason": f"{len(unreferenced)} 个 [^id] 定义无引用"
                                   "（多单元同号/GMF 容错，内容不丢）",
                         "evidence": {"defs": unreferenced[:20]}})
    if dup_defs:
        findings.append({
            "kind": "md_duplicate_def",
            "severity": "fail" if strict_ids else "info",
            "reason": (f"{len(dup_defs)} 个 [^id] 定义重复"
                       + ("（binding 模式必须全局唯一）" if strict_ids
                          else "（legacy 多单元序号独立，既有格式挂账）")),
            "evidence": {"defs": dup_defs[:20]}})
    stats["_plain"] = norm(_HTML_TAG_RE.sub(" ", text))
    return stats


def _audit_content_presence(workdir: Path, blocks: list, epub_stats: dict,
                            md_stats: dict, findings: list) -> int:
    """binding 指向的注文正文是否仍出现在产物里（多格式都缺=内容丢失）。"""
    bpath = workdir / "footnote_bindings.json"
    raw = _load_json(bpath)
    if not isinstance(raw, dict) or not isinstance(raw.get("bindings"), list):
        return 0
    by_id = {b.get("id"): b for b in blocks if isinstance(b, dict)}
    epub_plain = epub_stats.get("_plain") or ""
    md_plain = md_stats.get("_plain") or ""
    lost = 0
    for b in raw.get("bindings") or []:
        if not isinstance(b, dict):
            continue
        nb = by_id.get(b.get("note_block_id"))
        if not isinstance(nb, dict) or nb.get("type") != "page_footnote":
            continue
        snippet = norm(_note_text(nb))[:24]
        if len(snippet) < 8:
            continue
        in_epub = snippet in epub_plain if epub_plain else None
        in_md = snippet in md_plain if md_plain else None
        if in_epub is False and in_md is False:
            lost += 1
            findings.append({
                "kind": "note_content_lost", "severity": "fail",
                "reason": "绑定注文正文在 EPUB 与 Markdown 产物里都找不到",
                "evidence": {"note_block_id": nb.get("id"),
                             "page": nb.get("page"),
                             "snippet": snippet}})
    return lost


# ---------------------------------------------------------------- 入口

def _audit_min_coverage(stats: dict, findings: list, min_coverage: float):
    """覆盖率门槛（显式传入才生效）：原因只作证据，不抵扣覆盖率。"""
    total = stats.get("markers_total") or 0
    if total <= 0:
        # 没有 marker 就谈不上覆盖率：失败方向=少报，不判 fail
        return
    bound = stats.get("markers_bound") or 0
    coverage = bound / total
    if coverage >= min_coverage:
        return
    products_missing = sorted({
        finding["kind"] for finding in findings
        if finding.get("kind") in ("epub_missing", "epub_broken",
                                   "md_missing", "md_broken")
    })
    has_binding_file = bool(stats.get("binding_file"))
    reason = (f"marker 绑定覆盖率 {coverage:.1%} 低于门槛 {min_coverage:.1%}："
              f"{total - bound}/{total} 个 marker 未绑定"
              "（未绑原因只作证据，不抵扣覆盖率）")
    if not has_binding_file or products_missing:
        missing = []
        if not has_binding_file:
            missing.append("无 footnote_bindings.json")
        if products_missing:
            missing.append("产物缺失/无法解析：{}".format("/".join(products_missing)))
        reason += ("；同时存在{}，本判定只基于数据层绑定覆盖率，"
                   "不代表成品验收通过").format("；".join(missing))
    findings.append({
        "kind": "binding_coverage_below_min",
        "severity": "fail",
        "reason": reason,
        "evidence": {"marker_coverage": round(coverage, 4),
                     "min_coverage": min_coverage,
                     "markers_total": total,
                     "markers_bound": bound,
                     "binding_file": has_binding_file,
                     "products_missing": products_missing,
                     "unbound_by_cause": dict(stats.get("unbound_by_cause") or {})}})


def audit_workdir(workdir, epub_path=None, md_path=None,
                  min_coverage=None) -> dict:
    """审计一个工作目录（只读）：返回 {verdict, stats, findings}。

    min_coverage=None（默认）不做覆盖率判定，与旧行为一致；显式给门槛
    （0..1）时覆盖率不足判 fail，且未绑原因不构成豁免。
    """
    if min_coverage is not None and not (
            isinstance(min_coverage, (int, float))
            and not isinstance(min_coverage, bool)
            and 0 <= min_coverage <= 1):
        raise ValueError("min_coverage 必须是 0..1 的数值或 None，收到 {!r}".format(
            min_coverage))
    workdir = Path(workdir)
    findings = []
    structure = _load_json(workdir / "structure.json") or {}
    popo_file = structure.get("popo_blocks_file") or "popo_blocks.json"
    blocks = _load_json(workdir / popo_file)
    if not isinstance(blocks, list):
        # 早退也保持稳定 schema：Task 5 的报表读取器不需要容忍缺键
        return {"verdict": "unknown", "workdir": str(workdir),
                "findings": [{"kind": "popo_missing", "severity": "unknown",
                              "reason": "popo_blocks 缺失/不可解析，无法审计",
                              "evidence": {"path": str(workdir / popo_file)}}],
                "stats": {"workdir": str(workdir),
                          "binding_file": (workdir / "footnote_bindings.json").is_file(),
                          "markers_total": 0,
                          "markers_bound": 0,
                          "marker_coverage": None,
                          "unbound_markers_total": 0,
                          "unbound_by_cause": dict.fromkeys(UNBOUND_CAUSES, 0),
                          "unbound_by_cause_note": "popo_blocks 缺失，未做原因分类"}}
    stats = {"workdir": str(workdir)}
    stats.update(_audit_bindings(workdir, blocks, findings))
    epub = _find_product(workdir, epub_path, "epub", ("*.epub",))
    md = _find_product(workdir, md_path, "md", ("*.md",))
    # binding 模式（有 binding 文件且有条目）= 脚注 id 必须全局唯一 →
    # 跨文件重复 id/重复 [^id] 定义判 fail；legacy 只报 info（失败方向=少报）
    strict_ids = bool(stats.get("binding_file") and stats.get("bindings_total"))
    epub_stats = _audit_epub(epub, findings, strict_ids=strict_ids)
    md_stats = _audit_md(md, findings, strict_ids=strict_ids)
    lost = _audit_content_presence(workdir, blocks, epub_stats, md_stats,
                                   findings)
    for source in (epub_stats, md_stats):
        plain = source.pop("_plain", None)
        stats.update({k: v for k, v in source.items() if not k.startswith("_")})
    stats["note_content_lost"] = lost
    if min_coverage is not None:
        _audit_min_coverage(stats, findings, min_coverage)
    fails = [f for f in findings if f.get("severity") == "fail"]
    unknowns = [f for f in findings if f.get("severity") == "unknown"]
    verdict = "fail" if fails else ("unknown" if unknowns else "pass")
    return {"verdict": verdict, "stats": stats,
            "findings": findings, "exam_version": "footnote_link_audit v1"}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description="脚注 binding / EPUB · md 链接图审计（只读，失败方向=少报）")
    ap.add_argument("--workdir", required=True, help="管线工作目录")
    ap.add_argument("--epub", default=None, help="显式 EPUB 路径（缺省自动找）")
    ap.add_argument("--md", default=None, help="显式 Markdown 路径（缺省自动找）")
    ap.add_argument("--out", default=None, help="JSON 报告路径（缺省 stdout）")
    ap.add_argument("--min-coverage", type=float, default=None,
                    help="可选：marker 绑定覆盖率门槛（0..1）；缺省不做覆盖率判定")
    args = ap.parse_args(argv)
    report = audit_workdir(args.workdir, args.epub, args.md,
                           min_coverage=args.min_coverage)
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")
        print(f"footnote_link_audit: {report['verdict']} -> {args.out}")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
