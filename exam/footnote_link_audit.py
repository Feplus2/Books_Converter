# -*- coding: utf-8 -*-
"""exam.footnote_link_audit — 脚注 binding / 产物链接图审计（task-13 可选件）。

输入（全部只读）：
  <workdir>/popo_blocks.json（或 structure.json 的 popo_blocks_file）
  <workdir>/footnote_bindings.json（可选；schema 见 docs/BCA-脚注映射-挂账.md §8.1）
  产物：<workdir>/epub/*.epub、<workdir>/md/*.md（也可 --epub/--md 显式指定）

输出（结构化 dict）：
  stats   覆盖率/悬空/重复/未引用等计数
  findings [{kind, severity(fail|info|unknown), reason, evidence}]
  verdict pass|fail|unknown（有 fail=findings 即 fail；产物缺失=unknown；否则 pass）

失败方向=少报：拿不准（产物缺失/结构异常/无法定位）一律 unknown 或省略，
绝不把不确定判成 fail；未引用注文只报 info（内容保留是合法状态）。

运行（仓库根）：
  PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -m exam.footnote_link_audit \
      --workdir _regress/agent-runs/bca-fn-001/<book> --out report.json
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

TXT_SPLIT = "<|txt_split|>"

# 与 stage3_epub claim 口径一致的 marker 形态（只做检测，不改源数据）
_SUP_RE = re.compile(r"<sup>(.*?)</sup>", re.S)
_TEX_SUP_RE = re.compile(r"\$\^\{([^{}]{1,8})\}\$")
_BARE_SUP_RE = re.compile(r"\^\{([0-9①-⑳*†‡a-zA-Z]{1,4})\}")
_BARE_CIRC_RE = re.compile(r"[①②③④⑤⑥⑦⑧⑨⑩]")
_BRACKET_RE = re.compile(r"\[\d{1,3}\]")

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
    """块文本里可被渲染层 claim 的 marker（保序去重）。"""
    out = []
    for m in _SUP_RE.findall(text):
        if m and m not in out:
            out.append(m)
    for pat in (_TEX_SUP_RE, _BARE_SUP_RE):
        for m in pat.findall(text):
            if m and m not in out:
                out.append(m)
    for m in _BARE_CIRC_RE.findall(text):
        if m not in out:
            out.append(m)
    for m in _BRACKET_RE.findall(text):
        if m not in out:
            out.append(m)
    return out


def _marker_found_in_block(block, marker: str) -> bool:
    """binding.marker 能否在块文本里定位（外壳归一后：<sup>x</sup> / 裸 x）。

    与渲染层同口径：先把 $^{x}$ / ^{x} 归一成 <sup>x</sup> 再查，否则
    MinerU 上标形态会被误判成"marker 对不上"。
    """
    core = (marker or "").strip()
    for _ in range(2):
        m = re.match(r"^\$?\^\{([^{}]+)\}\$?$", core) or \
            re.match(r"^<sup>(.*?)</sup>$", core, re.S)
        if not m:
            break
        core = m.group(1).strip()
    if not core:
        return False
    text = _content(block)
    text = re.sub(r"\$\^\{([^{}]+)\}\$", r"<sup>\1</sup>", text)
    text = re.sub(r"\^\{([^{}]+)\}", r"<sup>\1</sup>", text)
    return f"<sup>{core}</sup>" in text or core in text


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

def _audit_bindings(workdir: Path, blocks: list, findings: list) -> dict:
    by_id = {b.get("id"): b for b in blocks if isinstance(b, dict)}
    notes = [b for b in blocks if isinstance(b, dict)
             and b.get("type") == "page_footnote"]
    markers_total = 0
    marker_pairs = []
    for b in blocks:
        if not isinstance(b, dict):
            continue
        if b.get("type") not in ("text", "title", "paragraph"):
            continue
        for marker in _markers(_content(b)):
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
        return stats
    raw = _load_json(bpath)
    if not isinstance(raw, dict) or not isinstance(raw.get("bindings"), list):
        findings.append({"kind": "binding_file_broken", "severity": "unknown",
                         "reason": "footnote_bindings.json 无法解析，跳过绑定审计",
                         "evidence": {"path": str(bpath)}})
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
        core = marker.strip()
        for _ in range(2):
            m = re.match(r"^\$?\^\{([^{}]+)\}\$?$", core) or \
                re.match(r"^<sup>(.*?)</sup>$", core, re.S)
            if not m:
                break
            core = m.group(1).strip()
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
    stats["markers_bound"] = len({(mid, core) for (mid, core) in grouped
                                  if by_id.get(mid)} & set(
        (mid, core) for mid, core, _page in marker_pairs))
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

def audit_workdir(workdir, epub_path=None, md_path=None) -> dict:
    """审计一个工作目录（只读）：返回 {verdict, stats, findings}。"""
    workdir = Path(workdir)
    findings = []
    structure = _load_json(workdir / "structure.json") or {}
    popo_file = structure.get("popo_blocks_file") or "popo_blocks.json"
    blocks = _load_json(workdir / popo_file)
    if not isinstance(blocks, list):
        return {"verdict": "unknown", "workdir": str(workdir),
                "findings": [{"kind": "popo_missing", "severity": "unknown",
                              "reason": "popo_blocks 缺失/不可解析，无法审计",
                              "evidence": {"path": str(workdir / popo_file)}}],
                "stats": {}}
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
    args = ap.parse_args(argv)
    report = audit_workdir(args.workdir, args.epub, args.md)
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")
        print(f"footnote_link_audit: {report['verdict']} -> {args.out}")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
