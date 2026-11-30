"""exam.prop_checks — 无需金标的"不该出现"体检（marker/跨页重复/页眉泄漏）。

产出的不是对错裁决，而是"嫌疑清单"：每条 finding 带页码、块 id、
snippet 与一句中文理由，交给人或 Agent 复核。铁律是"失败方向=少报"：
任何拿不准的情况（$ 数量可疑、bbox 解析不了、重叠位置像自然续写）一律不报。

运行：
    PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -m exam.prop_checks \
        --run _regress/night-batch/baci --out report.json

也可 import：run_checks(run_dir) -> dict；三个独立检查函数各接收
popo_blocks 的 list，返回 findings 列表。
"""

import argparse
import difflib
import json
import re
import sys
from pathlib import Path

from exam.common import norm

# popo_blocks 的 content 里可能有内部分隔符，比对前先替换成空格
TXT_SPLIT = "<|txt_split|>"

CHECK_NAMES = ("marker_leak", "cross_page_dup", "header_leak", "epub_residue")

# 按 SPEC 顺序排列；一个块最多报第一个命中（拿不准的 $ 情况另行跳过）
_MARKER_PATTERNS = (
    (re.compile(r"\$[^$\n]{1,80}\$"), "行内数学"),
    (re.compile(r"\^\{[^}]{0,20}\}"), "LaTeX 上标"),
    (re.compile(r"_\{[^}]{0,20}\}"), "LaTeX 下标"),
    (re.compile(r"\\(?:circ|times|frac|mathrm|text|rm|sqrt|left|right|cdot|degree|%)\b|\\\\%"),
     "LaTeX 命令"),
    (re.compile(r"<br\s*/?>|</?(?:p|div|span|b|i|sup|sub)\b[^>]*>"), "HTML 标签"),
    (re.compile(r"\*\*[^*\n]{1,60}\*\*"), "Markdown 加粗"),
)
_MARKER_TYPES = ("text", "title", "page_footnote")

# 脚注上标是中间稿约定（后续阶段会转成脚注链接），不算泄漏：先整体抹掉再检查
_FOOTNOTE_SUP = re.compile(
    r"\$\s*\^\{[^}]{0,8}\}\s*\$"            # $^{①}$ / $^{26}$
    r"|\^\{[0-9①-⑳*†‡]{1,4}\}")            # 裸 ^{26}

_PAGE_TOP_Y1 = 0.10   # y1 < 0.10 视为页面顶部
_PAGE_BOTTOM_Y2 = 0.92  # y2 > 0.92 视为页面底部
_MIN_PAGES = 6        # 同一书眉至少出现在这么多不同页才可能是页眉
_MIN_EDGE_RATIO = 0.8  # 出现实例中位于页顶/页底的比例


# ---------------------------------------------------------------- 小工具

def _content(block):
    """取块文本并剔除内部分隔符；非字符串一律当空。"""
    c = block.get("content")
    if not isinstance(c, str):
        return ""
    return c.replace(TXT_SPLIT, " ")


def _page_of(block):
    """块的扫描页码（int）；拿不到就返回 None（调用方跳过该块）。"""
    try:
        return int(block.get("page"))
    except (TypeError, ValueError):
        return None


def _snippet(text, start, end, pad=30):
    """命中位置前后各至多 pad 字的片段（换行压成空格）。"""
    s = max(0, start - pad)
    e = min(len(text), end + pad)
    return text[s:e].replace("\n", " ").strip()


def _parse_bbox(raw):
    """bbox -> [x1, y1, x2, y2] 浮点列表；解析不了返回 None。

    SPEC 写的是字符串 "[x1,y1,x2,y2]"，但实测管线产物是 JSON 列表，
    两种都接受；其余形态（缺项、非数值、坏 JSON）一律跳过。
    """
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except (TypeError, ValueError):
            return None
    if not isinstance(raw, (list, tuple)) or len(raw) != 4:
        return None
    try:
        return [float(v) for v in raw]
    except (TypeError, ValueError):
        return None


def _make(check, block, page, snippet, reason, evidence=None):
    finding = {
        "check": check,
        "page": page,
        "block_id": block.get("id"),
        "snippet": snippet,
        "reason": reason,
    }
    if evidence is not None:
        finding["evidence"] = evidence
    return finding


# ---------------------------------------------------------------- 检查一：标记泄漏

def check_marker_leak(blocks):
    """正文/标题/脚注里出现 LaTeX、HTML、Markdown 标记 -> 逐块报一条。"""
    findings = []
    for block in blocks:
        if not isinstance(block, dict):
            continue
        if block.get("type") not in _MARKER_TYPES:
            continue
        page = _page_of(block)
        if page is None:
            continue
        content = _FOOTNOTE_SUP.sub(" ", _content(block))
        if not content.strip():
            continue

        hit = None
        for pattern, label in _MARKER_PATTERNS:
            m = pattern.search(content)
            if m is None:
                continue
            # 美元符号总数是奇数：可能只是货币符号，宁可漏报
            if label == "行内数学" and content.count("$") % 2 == 1:
                continue
            hit = (m, label)
            break
        if hit is None:
            continue

        m, label = hit
        findings.append(_make(
            "marker_leak", block, page,
            _snippet(content, m.start(), m.end()),
            "正文疑似残留{}标记（内容可能未经转换直接导出）".format(label),
        ))
    return findings


# ---------------------------------------------------------------- 检查二：跨页段落重复

_MIN_BLOCK_NORM = 40   # 相邻页的块要够长才比对，短句重复太常见
_MIN_OVERLAP = 20      # 公共子串至少这么长才算"重复"（中文为主）
_MIN_OVERLAP_LATIN = 60  # 拉丁字母为主的重叠门槛
_EDGE_SLACK = 10       # 距块首尾这么近的重叠视为自然续写
_MIN_DIGIT_RATIO = 0.15  # 重叠段数字占比达此值视为索引/数字表 -> 不报
# 索引页同一行会合法地跨页重复（defend p326→327：monarchy 与 monarchy, French
# 条目下都列 "absolute, 120-22, 128-29, 136, 152-54, 170, 200, 203"，
# 数字占比 0.77）。数字密集的重叠分不清"重复输出"与"索引/表格本身重复"，
# 失败方向 = 少报（宁可漏，不冤枉）。


def check_cross_page_dup(blocks):
    """相邻页 (P, P+1)：上页末个 text 块与下页首个 text 块大段重合 -> 报。

    三条"少报"守卫：自然续写不报；数字密集的重叠（索引页/数字表）不报；
    块太短不报。
    """
    findings = []
    ordered = []
    for idx, block in enumerate(blocks):
        if not isinstance(block, dict) or block.get("type") != "text":
            continue
        page = _page_of(block)
        if page is None:
            continue
        if not _content(block):
            continue
        ordered.append((page, idx, block))
    # 按 (page, 原列表顺序) 排
    ordered.sort(key=lambda t: (t[0], t[1]))

    by_page = {}
    for page, _idx, block in ordered:
        by_page.setdefault(page, []).append(block)

    for page in sorted(by_page):
        if page + 1 not in by_page:
            continue
        a_block = by_page[page][-1]      # 上页最后一个 text 块
        b_block = by_page[page + 1][0]   # 下页第一个 text 块
        na = norm(_content(a_block))
        nb = norm(_content(b_block))
        if len(na) < _MIN_BLOCK_NORM or len(nb) < _MIN_BLOCK_NORM:
            continue

        matcher = difflib.SequenceMatcher(None, na, nb, autojunk=False)
        i, j, size = matcher.find_longest_match(0, len(na), 0, len(nb))
        # 英文去掉空格后常见短语很容易撞上 20 字，拉丁字母为主的重叠要求更长
        overlap = na[i:i + size]
        latin = sum(1 for ch in overlap if ch.isascii() and ch.isalpha())
        need = _MIN_OVERLAP_LATIN if latin * 2 > len(overlap) else _MIN_OVERLAP
        if size < need:
            continue
        # A 的结尾接着 B 的开头 = 自然续写（上一页段落被截断），不算重复
        if len(na) - (i + size) <= _EDGE_SLACK and j <= _EDGE_SLACK:
            continue
        # 数字密集的重叠（索引页/数字表）宁可漏报：见 _MIN_DIGIT_RATIO 注释
        digits = sum(1 for ch in overlap if ch.isdigit())
        if digits / size >= _MIN_DIGIT_RATIO:
            continue

        findings.append(_make(
            "cross_page_dup", b_block, page + 1,
            _snippet(nb, j, j + size),
            "第{}页末段与第{}页首段有{}字重合，疑似跨页重复输出".format(
                page, page + 1, size),
            evidence={"overlap_len": size, "from_page": page, "to_page": page + 1},
        ))
    return findings


# ---------------------------------------------------------------- 检查三：页眉页码泄漏

_HEADER_NORM_MIN = 2
_HEADER_NORM_MAX = 40


def check_header_leak(blocks):
    """同一短文本在 >=6 个不同页反复出现在页顶/页底 -> 判为书眉页码泄漏。"""
    entries = []  # (block, page, key, edge)
    for block in blocks:
        if not isinstance(block, dict) or block.get("type") != "text":
            continue
        page = _page_of(block)
        if page is None:
            continue
        text = _content(block)
        n = norm(text)
        if not (_HEADER_NORM_MIN <= len(n) <= _HEADER_NORM_MAX):
            continue
        bbox = _parse_bbox(block.get("bbox"))
        if bbox is None:
            continue
        edge = bbox[1] < _PAGE_TOP_Y1 or bbox[3] > _PAGE_BOTTOM_Y2
        # 书眉常带页码，比较时抹掉阿拉伯数字（"第三章 123" -> "第三章"）
        key = re.sub(r"[0-9]", "", n)
        if not key:
            continue
        entries.append((block, page, key, edge))

    groups = {}
    for entry in entries:
        groups.setdefault(entry[2], []).append(entry)

    findings = []
    for key, group in groups.items():
        pages = {e[1] for e in group}
        if len(pages) < _MIN_PAGES:
            continue
        edge_count = sum(1 for e in group if e[3])
        if edge_count * 100 < _MIN_EDGE_RATIO * 100 * len(group):
            continue
        for block, page, _key, edge in group:
            if not edge:
                continue
            findings.append(_make(
                "header_leak", block, page,
                _snippet(_content(block), 0, len(_content(block))),
                "同一文本在{}页的页顶/页底反复出现，疑似书眉或页码泄漏进正文".format(
                    len(pages)),
                evidence={"pages_seen": len(pages), "edge_ratio":
                          round(edge_count / len(group), 2)},
            ))
    return findings


# ---------------------------------------------------------------- 检查四：成品 EPUB 残留标记

_EPUB_MAX_PER_KIND = 5   # 每类每文件最多报这么多条，防刷屏
_INLINE_MATH_RE = re.compile(r"\$[^$\n]{1,80}\$")
_ESCAPED_DOLLAR_RE = re.compile(r"\\\$")
_LATEX_MD_RE = re.compile(
    r"\\(?:circ|times|frac|mathrm|sqrt|cdot|degree)\b|\*\*[^*\n]{1,60}\*\*")

_EPUB_RESIDUE_REASONS = {
    "footnote_superscript_residue":
        "成品 EPUB 仍残留脚注上标写法，应已转成脚注链接",
    "inline_math":
        "成品 EPUB 仍残留行内数学 $...$ 标记",
    "escaped_dollar":
        "成品 EPUB 残留转义的美元符号（\\$），疑似货币符号被错误转义",
    "latex_or_markdown":
        "成品 EPUB 仍残留 LaTeX 命令或 Markdown 加粗标记",
}


_MATHML_ANNOTATION_RE = re.compile(
    r"<annotation\b[^>]*>(?:(?!</?annotation\b).)*?</annotation\s*>", re.S | re.I)


def _epub_plain_text(raw):
    """XHTML -> 正文纯文本：排除 MathML 不可见 LaTeX 源码副本。"""
    from html import unescape

    raw = _MATHML_ANNOTATION_RE.sub(" ", raw)
    return unescape(re.sub(r"<[^>]+>", "", raw))


def _epub_spans(text, pattern, limit=_EPUB_MAX_PER_KIND):
    """pattern 在 text 里的前 limit 个命中位置 [(start, end), ...]。"""
    spans = []
    for match in pattern.finditer(text):
        spans.append((match.start(), match.end()))
        if len(spans) >= limit:
            break
    return spans


def _epub_text_hits(text):
    """一段纯文本 -> [(kind, snippet), ...]；每类最多 _EPUB_MAX_PER_KIND 条。"""
    hits = []
    # 1. 脚注上标残留（中间稿约定，成品里应已转成脚注链接）
    for start, end in _epub_spans(text, _FOOTNOTE_SUP):
        hits.append(("footnote_superscript_residue",
                     _snippet(text, start, end)))

    # 2. 行内数学：先抹掉第 1 类与转义美元，剩下的 $ 成对（偶数）才报；
    #    奇数视为货币符号，宁可漏报
    base = _FOOTNOTE_SUP.sub(" ", text).replace("\\$", " ")
    if base.count("$") % 2 == 0:
        for start, end in _epub_spans(base, _INLINE_MATH_RE):
            hits.append(("inline_math", _snippet(base, start, end)))

    # 3. 转义美元符号（真实病例：around \$3）
    for start, end in _epub_spans(text, _ESCAPED_DOLLAR_RE):
        hits.append(("escaped_dollar", _snippet(text, start, end)))

    # 4. LaTeX 命令 / Markdown 加粗
    for start, end in _epub_spans(text, _LATEX_MD_RE):
        hits.append(("latex_or_markdown", _snippet(text, start, end)))
    return hits


def _epub_content_names(names):
    """zip 内需要扫描的内容文件（.xhtml/.html），跳过 nav.xhtml 与目录项。"""
    out = []
    for name in names:
        if name.endswith("/"):
            continue
        lower = name.lower()
        if not (lower.endswith(".xhtml") or lower.endswith(".html")):
            continue
        if lower.rsplit("/", 1)[-1] == "nav.xhtml":
            continue
        out.append(name)
    return out


def _epub_findings_from_archive(archive, epub_name):
    """扫描一个已打开的 zip -> findings 列表（单文件读失败只跳过该文件）。"""
    findings = []
    for name in _epub_content_names(archive.namelist()):
        try:
            raw = archive.read(name).decode("utf-8", errors="replace")
        except Exception:  # 单文件损坏不影响其它文件
            continue
        text = _epub_plain_text(raw)
        if not text:
            continue
        for kind, snippet in _epub_text_hits(text):
            findings.append({
                "check": "epub_residue",
                "kind": kind,
                "page": None,
                "block_id": None,
                "file": name,
                "epub": epub_name,
                "snippet": snippet,
                "reason": _EPUB_RESIDUE_REASONS[kind],
            })
    return findings


def check_epub_residue(run_dir):
    """扫描 run_dir/epub/*.epub 正文里的残留标记（脚注上标/行内数学/转义$/LaTeX·MD）。

    没有 epub 目录或没有 epub 文件 -> []（不报错、不算问题）；
    zip 损坏 -> 跳过该文件，绝不抛异常（失败方向 = 不动作）。
    """
    import zipfile

    epub_dir = Path(run_dir) / "epub"
    if not epub_dir.is_dir():
        return []
    findings = []
    for epub_path in sorted(epub_dir.glob("*.epub")):
        try:
            with zipfile.ZipFile(epub_path) as archive:
                findings.extend(
                    _epub_findings_from_archive(archive, epub_path.name))
        except Exception:  # zip 损坏形态多样（BadZipFile/CRC/加密等），统一跳过
            continue
    return findings


# ---------------------------------------------------------------- 汇总与命令行

def run_checks(run_dir):
    """读 <run_dir>/popo_blocks.json 跑三件检查；任何读取/解析失败都返回 error 字典。"""
    path = Path(run_dir) / "popo_blocks.json"
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError) as exc:
        return {"kind": "prop_checks", "error": "读取 {} 失败：{}".format(path, exc)}
    if not isinstance(data, list):
        return {"kind": "prop_checks",
                "error": "{} 顶层不是列表".format(path)}

    findings = []
    findings.extend(check_marker_leak(data))
    findings.extend(check_cross_page_dup(data))
    findings.extend(check_header_leak(data))
    findings.extend(check_epub_residue(run_dir))
    findings.sort(key=lambda x: (x.get("page") or 0,
                                 CHECK_NAMES.index(x.get("check")),
                                 str(x.get("block_id"))))

    counts = {name: 0 for name in CHECK_NAMES}
    for finding in findings:
        counts[finding["check"]] = counts.get(finding["check"], 0) + 1
    return {
        "kind": "prop_checks",
        "counts": counts,
        "total": len(findings),
        "findings": findings,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="对管线输出做无需金标的体检（标记泄漏/跨页重复/页眉泄漏）")
    parser.add_argument("--run", required=True, help="管线输出目录（含 popo_blocks.json）")
    parser.add_argument("--out", default=None, help="报告 JSON 路径；缺省打印到 stdout")
    args = parser.parse_args(argv)

    report = run_checks(args.run)
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        out_path = Path(args.out)
        try:
            out_path.parent.mkdir(parents=True, exist_ok=True)
            with open(out_path, "w", encoding="utf-8") as f:
                f.write(text + "\n")
        except OSError as exc:
            print("写入 {} 失败：{}".format(out_path, exc), file=sys.stderr)
        print("counts={} total={}".format(
            report.get("counts", {}), report.get("total", 0)))
    else:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
