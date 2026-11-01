"""BCA EPUB 层只读工具：epub_inspect（mode=nav|validate|locate）与两版全文对比实现。

工具面（第 5 场治理后只注册 1 个）：epub_inspect 按 mode 分派——
- mode=nav：解析 nav.xhtml 输出扁平 nav 树（实现 _nav_dump_impl 在 render_tools）；
- mode=validate：zip/nav/链接/锚点/opf-spine 检查（实现 _validate_epub_impl 在 render_tools）；
- mode=locate：块/页/查询词 -> EPUB 文件定位（本模块 _locate_impl）。

另外两个独立工具（第 5 场治理后保持独立，语义不同不合并）：
- compare_epub_text（本模块）：前后两版 EPUB 的段落多重集与 5-gram 差异，并把缺段归因
  为 real_loss（真丢内容）或 boundary（段落合并/拆分/分章位移，不算丢失）；
  与 check_format_consistency（同一本书三格式不变量）语义/输入/返回都不同，故不合并。

独立读 EPUB（zipfile + 正则），不依赖 ebooklib；只读不写盘，不改任何产物。

取证缺口：
- epub_inspect(mode=locate)：把 popo 块/页/查询词落到 EPUB 的 xhtml 文件里，
  found=false 的块就是"产物里真丢了"的取证点（P5 脚注丢失 / P3a 残留标记）；
- compare_epub_text：改前/改后内容是否保住（real_loss 为零即 content_preserved；
  MathML <annotation> 的 LaTeX 源码副本不参与正文比较——FIXLOG 120）。

匹配口径：文本去标签、还原实体、压掉全部空白后做子串匹配（ASCII 大小写不敏感）；
title 块与 nav 节点文本做前缀/包含匹配，两侧都 ≥6 字才做（防误配）。
"""

from __future__ import annotations

import difflib
import html
import re
import zipfile
from collections import Counter
from pathlib import Path

from .context import BcaError
from .render_tools import _nav_dump_impl, _validate_epub_impl
from .pdf_tools import (
    find_offsets,
    needle_of,
    optional_int,
    optional_int_list,
    optional_str,
    snippet_at,
    squash_fold,
)
from .registry import tool

_XHTML_SUFFIXES = (".xhtml", ".html", ".htm")
_SCRIPT_STYLE_RE = re.compile(r"<(script|style)\b[^>]*>.*?</\1\s*>", re.S | re.I)
_TAG_RE = re.compile(r"<[^>]+>")
#: MathML annotation（LaTeX 源码副本，阅读器不显示）：正文比较/定位/段落抽取时剔除，
#: 否则数学书会把它当正文（FIXLOG 120：gaoshu compare_epub_text 曾报 265k→605k 假差）。
_ANNOTATION_RE = re.compile(r"<annotation\b[^>]*>.*?</annotation\s*>", re.S | re.I)
_WHITESPACE_RE = re.compile(r"\s+")
#: 段落抽取：p / h1-6 / li / td / th（契约口径）
_PARA_RE = re.compile(r"<(p|h1|h2|h3|h4|h5|h6|li|td|th)\b[^>]*>(.*?)</\1\s*>",
                      re.S | re.I)
_NAV_LINK_RE = re.compile(r"<a\b[^>]*?href\s*=\s*([\"'])(.*?)\1[^>]*>(.*?)</a>",
                          re.S | re.I)

#: 块 needle 长度（取归一内容前 40 字）
_NEEDLE_LEN = 40
#: 过短块（归一后 < 4 字）不做定位，避免误报
_MIN_NEEDLE = 4
#: nav 匹配最少字数（两侧都要 ≥6）
_MIN_NAV_MATCH = 6
#: snippet 上限
_MAX_SNIPPET = 120


# ---------------------------------------------------------------------------
# 通用小工具
# ---------------------------------------------------------------------------

def _clean_fragment(fragment):
    """去标签 + 还原实体 + 折叠连续空白（保留单个空格，英文可读）。"""
    if not isinstance(fragment, str):
        return ""
    text = _SCRIPT_STYLE_RE.sub(" ", fragment)
    text = _TAG_RE.sub(" ", text)
    text = html.unescape(text)
    return _WHITESPACE_RE.sub(" ", text).strip()


def _normalize(text):
    """统一匹配口径：去标签 + 压白 + ASCII 大小写折叠。"""
    return squash_fold(_clean_fragment(text))


def _clip(text, limit):
    if not isinstance(text, str):
        return ""
    text = text.strip()
    if len(text) <= limit:
        return text
    return text[:limit] + "…"


def _resolve_input_path(ctx, raw):
    """把用户给的路径解析成真实文件；依次试 cwd / workdir / run_dir。"""
    path = Path(raw)
    candidates = [path] if path.is_absolute() else [
        Path.cwd() / path, ctx.workdir / path, ctx.run_dir / path]
    for candidate in candidates:
        if candidate.is_file():
            return candidate.resolve()
    raise BcaError("文件不存在: {}（已试 {}）".format(
        raw, ", ".join(str(c) for c in candidates)))


def _find_latest_epub(directory):
    """目录下 .epub 唯一则直接返回，多个取 mtime 最新；返回 (path, count)。"""
    directory = Path(directory)
    files = [p for p in directory.glob("*.epub") if p.is_file()]
    if not files:
        return None, 0
    if len(files) == 1:
        return files[0].resolve(), 1
    return max(files, key=lambda p: (p.stat().st_mtime, p.name)).resolve(), len(files)


def _resolve_epub(ctx, raw):
    """epub_path 参数：显式路径优先；缺省用 workdir/epub 下唯一/最新 EPUB。"""
    if raw is not None:
        return _resolve_input_path(ctx, raw)
    directory = ctx.workdir / "epub"
    if not directory.is_dir():
        raise BcaError("找不到 EPUB 目录: {}".format(directory))
    found, _count = _find_latest_epub(directory)
    if found is None:
        raise BcaError("EPUB 目录下没有 .epub 文件: {}".format(directory))
    return found


def _default_before_epub(ctx):
    """before 缺省：ctx.archive_dir 下最新 epub_* 目录里的 EPUB。"""
    archive = ctx.archive_dir
    if not archive.is_dir():
        raise BcaError("找不到归档目录: {}（请显式传 before）".format(archive))
    candidates = []
    for directory in archive.iterdir():
        if not directory.is_dir() or not directory.name.startswith("epub_"):
            continue
        for epub_file in directory.glob("*.epub"):
            if epub_file.is_file():
                candidates.append((directory.name, epub_file))
    if not candidates:
        raise BcaError("归档目录下没有 epub_*/ *.epub: {}（请显式传 before）".format(archive))
    candidates.sort(key=lambda item: (item[0], item[1].stat().st_mtime))
    return candidates[-1][1].resolve()


def _default_after_epub(ctx):
    directory = ctx.workdir / "epub"
    if not directory.is_dir():
        raise BcaError("找不到 EPUB 目录: {}".format(directory))
    found, _count = _find_latest_epub(directory)
    if found is None:
        raise BcaError("EPUB 目录下没有 .epub 文件: {}".format(directory))
    return found


# ---------------------------------------------------------------------------
# EPUB 读取（zipfile / 纯文本 / nav 链接）
# ---------------------------------------------------------------------------

def _read_epub(path):
    """读一个 EPUB：xhtml 文件列表 + 展示文本 + 归一文本 + nav 链接。"""
    path = Path(path)
    try:
        with zipfile.ZipFile(str(path)) as zf:
            names = [n for n in zf.namelist()
                     if n.lower().endswith(_XHTML_SUFFIXES)]
            if not names:
                raise BcaError("EPUB 里找不到 xhtml 文件: {}".format(path))
            raws = {}
            for name in names:
                try:
                    raw = zf.read(name).decode("utf-8", errors="replace")
                    # FIXLOG 120：剔除 MathML annotation（LaTeX 源码副本，阅读器不显示），
                    # 否则数学书 compare/定位会把源码算成正文（假 missing/added）。
                    raws[name] = _ANNOTATION_RE.sub(" ", raw)
                except KeyError:  # 理论上不会发生（namelist 与 read 不一致）
                    continue
    except zipfile.BadZipFile as exc:
        raise BcaError("EPUB 解包失败 {}: {}".format(path, exc))
    except OSError as exc:
        raise BcaError("读取 EPUB 失败 {}: {}".format(path, exc))

    names = [n for n in names if n in raws]
    texts = {name: _clean_fragment(raws[name]) for name in names}
    flat = {name: squash_fold(texts[name]) for name in names}

    nav_names = [n for n in names if "nav" in n.lower()]
    if not nav_names:
        nav_names = [n for n in names if _NAV_LINK_RE.search(raws[n])]
    nav = []
    if nav_names:
        for match in _NAV_LINK_RE.finditer(raws[nav_names[0]]):
            href = match.group(2).strip()
            title = _clean_fragment(match.group(3))
            if title:
                nav.append({"title": title, "href": href})
    return {
        "path": str(path),
        "files": names,
        "raws": raws,
        "texts": texts,
        "flat": flat,
        "nav": nav,
    }


def _body_files(info):
    """正文 xhtml（排除 nav.xhtml；nav 是结构元数据，不参与正文比较）。"""
    return [name for name in info["files"] if "nav" not in name.lower()]


def _full_flat(info, names):
    return "".join(info["flat"][name] for name in names)


# ---------------------------------------------------------------------------
# epub_locate 的块定位
# ---------------------------------------------------------------------------

def _find_nav_matches(norm_text, block_type, nav):
    """title 块与 nav 节点文本做前缀/包含匹配（两侧 ≥6 字）。"""
    if block_type != "title" or len(norm_text) < _MIN_NAV_MATCH:
        return []
    matches = []
    for node in nav:
        title_norm = squash_fold(node["title"])
        if len(title_norm) < _MIN_NAV_MATCH:
            continue
        if (norm_text.startswith(title_norm) or title_norm.startswith(norm_text)
                or norm_text in title_norm or title_norm in norm_text):
            matches.append({"title": node["title"], "href": node["href"]})
    return matches


def _locate_block(block, info):
    block_id = block.get("id")
    block_type = block.get("type") if isinstance(block.get("type"), str) else ""
    content = block.get("content") if isinstance(block.get("content"), str) else ""
    display = _clean_fragment(content)
    norm = squash_fold(display)
    nav_matches = _find_nav_matches(norm, block_type, info["nav"])
    entry = {
        "block_id": block_id,
        "page": block.get("page"),
        "type": block_type,
        "content_snippet": _clip(display, 80),
        "found": False,
        "files": [],
        "nav_matches": nav_matches,
    }
    if len(norm) < _MIN_NEEDLE:
        entry["found"] = None
        entry["note"] = "too_short"
        return entry
    needle = norm[:_NEEDLE_LEN]
    files = [name for name in info["files"] if needle in info["flat"][name]]
    entry["found"] = bool(files)
    entry["files"] = files
    return entry


def _missing_popo_entry(block_id):
    return {
        "block_id": block_id,
        "page": None,
        "type": None,
        "content_snippet": "",
        "found": False,
        "files": [],
        "nav_matches": [],
        "note": "block_not_in_popo",
    }


# ---------------------------------------------------------------------------
# epub_inspect(mode=locate) 的实现：块/页/查询词定位
# ---------------------------------------------------------------------------

def _locate_impl(ctx, params):
    pages = optional_int_list(params, "pages")
    block_ids = optional_int_list(params, "block_ids")
    query = optional_str(params, "query")
    max_hits = optional_int(params, "max_hits", 50, minimum=1)
    if not pages and not block_ids and query is None:
        raise BcaError(
            "epub_locate 至少需要一个过滤条件：pages / block_ids / query"
            "（防止盲目扫全书）")
    needle = needle_of(query) if query is not None else None

    epub_path = _resolve_epub(ctx, optional_str(params, "epub_path"))
    info = _read_epub(epub_path)
    popo_blocks = ctx.popo_blocks
    by_id = {}
    for block in popo_blocks:
        if not isinstance(block, dict):
            continue
        block_id = block.get("id")
        if block_id is not None and block_id not in by_id:
            by_id[block_id] = block

    cache = {}

    def locate(block):
        block_id = block.get("id")
        if block_id not in cache:
            cache[block_id] = _locate_block(block, info)
        return cache[block_id]

    report_blocks = []
    seen_ids = set()
    for block_id in block_ids or []:
        block = by_id.get(block_id)
        entry = _missing_popo_entry(block_id) if block is None else locate(block)
        report_blocks.append(entry)
        seen_ids.add(block_id)

    page_results = []
    for page in pages or []:
        page_blocks = [b for b in popo_blocks
                       if isinstance(b, dict) and b.get("page") == page]
        entries = []
        for block in page_blocks:
            entry = locate(block)
            entries.append(entry)
            if entry["block_id"] not in seen_ids:
                report_blocks.append(entry)
                seen_ids.add(entry["block_id"])
        missing = [e for e in entries if e["found"] is False]
        files = []
        for entry in entries:
            for name in entry["files"]:
                if name not in files:
                    files.append(name)
        page_results.append({
            "page": page,
            "blocks_total": len(entries),
            "found": len(missing) == 0,
            "missing": [{"block_id": e["block_id"], "type": e["type"],
                         "content_snippet": e["content_snippet"]}
                        for e in missing],
            "files": files,
        })

    query_hits = []
    if needle is not None:
        for name in info["files"]:
            flat = info["flat"][name]
            for offset in find_offsets(flat, needle):
                if len(query_hits) >= max_hits:
                    break
                query_hits.append({
                    "file": name,
                    "snippet": snippet_at(flat, offset, len(needle), 40,
                                          _MAX_SNIPPET),
                })
            if len(query_hits) >= max_hits:
                break

    found_blocks = sum(1 for e in report_blocks if e["found"] is True)
    missing_blocks = sum(1 for e in report_blocks if e["found"] is False)
    return {
        "epub": str(epub_path),
        "blocks": report_blocks,
        "pages": page_results,
        "query_hits": query_hits,
        "summary": {
            "requested_blocks": len(report_blocks),
            "found_blocks": found_blocks,
            "missing_blocks": missing_blocks,
            "requested_pages": len(pages or []),
        },
    }


# ---------------------------------------------------------------------------
# 工具 2（v0.2）：compare_epub_text
# ---------------------------------------------------------------------------

_COMPARE_NOTE = (
    "口径：段落=正文 xhtml（排除 nav.xhtml）里 <p>/<h1-6>/<li>/<td>/<th> 的归一文本多重集；"
    "missing/added 段落按 max_samples 截断，总数见 *_total 字段。缺失段落归因："
    "该段归一文本前 80 字仍出现在 after 正文全文里 -> boundary（段落合并/拆分/分章位移，"
    "不算丢失）；否则与 added 段落做相似度匹配（difflib ratio≥0.90）-> display_change"
    "（只改显示形态，如 ^{26}→<sup>26</sup>、标题富化，不算丢失，配对记入 display_changes）；"
    "否则 real_loss。added 同理（出现在 before 正文里 -> boundary，否则 real_added，"
    "合法恢复内容不判失败；与 missing 配成 display_change 的 added 段不再列出）。"
    "MathML annotation（<annotation encoding=\"application/x-tex\"> 的 LaTeX 源码副本，"
    "阅读器不显示）不计入正文文本；"
    "5-gram 是压白正文字符的 5 字滑窗多重集差；"
    "content_preserved 只看 real_loss 是否为零，added/display_change 不判失败。"
)


def _extract_paragraphs(info):
    """正文 xhtml 的段落（归一文本 + 展示文本），保持文档顺序。"""
    paragraphs = []
    for name in _body_files(info):
        raw = info["raws"][name]
        for match in _PARA_RE.finditer(raw):
            display = _clean_fragment(match.group(2))
            norm = squash_fold(display)
            if norm:
                paragraphs.append((norm, display))
    return paragraphs


def _gram_diff_samples(before_flat, after_flat, max_samples):
    """5-gram 多重集差：返回 (missing 数, added 数, missing 样例, added 样例)。"""
    before_grams = Counter(before_flat[i:i + 5] for i in range(max(0, len(before_flat) - 4)))
    after_grams = Counter(after_flat[i:i + 5] for i in range(max(0, len(after_flat) - 4)))
    missing_total = sum(max(0, count - after_grams.get(gram, 0))
                        for gram, count in before_grams.items())
    added_total = sum(max(0, count - before_grams.get(gram, 0))
                      for gram, count in after_grams.items())

    missing_samples = []
    seen = set()
    for index in range(max(0, len(before_flat) - 4)):
        gram = before_flat[index:index + 5]
        if gram in seen or before_grams[gram] <= after_grams.get(gram, 0):
            continue
        seen.add(gram)
        missing_samples.append(gram)
        if len(missing_samples) >= max_samples:
            break
    added_samples = []
    seen = set()
    for index in range(max(0, len(after_flat) - 4)):
        gram = after_flat[index:index + 5]
        if gram in seen or after_grams[gram] <= before_grams.get(gram, 0):
            continue
        seen.add(gram)
        added_samples.append(gram)
        if len(added_samples) >= max_samples:
            break
    return missing_total, added_total, missing_samples, added_samples


# 显示层归一差异的相似度门槛：marker→<sup>/富化标题等只改显示形态时，
# 段落文本相似度仍很高；低于它才当"真丢失"（失败方向=不误报丢失）。
_DISPLAY_MATCH_MIN = 0.90


def _best_display_match(norm, candidates):
    """在候选段落里找与 norm 最相似的（difflib）；返回 (index, ratio) 或 (None, 0)。"""
    if not norm or not candidates:
        return None, 0.0
    best_index, best_ratio = None, 0.0
    # 只对候选做线性扫描；missing/added 通常是个位数，最多看前 200 个防极端
    for index, other in enumerate(candidates[:200]):
        if not other:
            continue
        matcher = difflib.SequenceMatcher(None, norm, other)
        if matcher.real_quick_ratio() < _DISPLAY_MATCH_MIN:
            continue
        ratio = matcher.ratio()
        if ratio > best_ratio:
            best_index, best_ratio = index, ratio
    return best_index, best_ratio


def _compare_epubs(before_info, after_info, max_samples):
    before_paragraphs = _extract_paragraphs(before_info)
    after_paragraphs = _extract_paragraphs(after_info)
    before_norm = [norm for norm, _display in before_paragraphs]
    after_norm = [norm for norm, _display in after_paragraphs]
    before_display = {}
    for norm, display in before_paragraphs:
        before_display.setdefault(norm, display)
    after_display = {}
    for norm, display in after_paragraphs:
        after_display.setdefault(norm, display)

    before_files = _body_files(before_info)
    after_files = _body_files(after_info)
    before_flat = _full_flat(before_info, before_files)
    after_flat = _full_flat(after_info, after_files)

    before_counter = Counter(before_norm)
    after_counter = Counter(after_norm)
    missing_norm = list((before_counter - after_counter).elements())
    added_norm = list((after_counter - before_counter).elements())

    missing_paragraphs = []
    real_loss = []
    display_changes = []
    added_left = list(added_norm)
    for norm in missing_norm:
        snippet = _clip(before_display.get(norm, norm), 100)
        if norm[:80] in after_flat:
            missing_paragraphs.append({"snippet": snippet, "reason": "boundary"})
            continue
        # 显示层归一差异（如 ^{26} → <sup>26</sup>、标题富化/清洗）：
        # 段落文本高度相似 → 不算丢失，记 display_change。
        match_index, match_ratio = _best_display_match(norm, added_left)
        if match_index is not None and match_ratio >= _DISPLAY_MATCH_MIN:
            matched = added_left.pop(match_index)
            display_changes.append({
                "before_snippet": snippet,
                "after_snippet": _clip(after_display.get(matched, matched), 100),
                "ratio": round(match_ratio, 3),
            })
            missing_paragraphs.append({"snippet": snippet, "reason": "display_change"})
            continue
        missing_paragraphs.append({"snippet": snippet, "reason": "real_loss"})
        real_loss.append(snippet)
    added_paragraphs = []
    for norm in added_left:
        reason = "boundary" if norm[:80] in before_flat else "real_added"
        snippet = _clip(after_display.get(norm, norm), 100)
        added_paragraphs.append({"snippet": snippet, "reason": reason})

    missing_5grams, added_5grams, missing_gram_samples, added_gram_samples = (
        _gram_diff_samples(before_flat, after_flat, max_samples))

    real_loss_count = len(real_loss)
    return {
        "chars_before": len(before_flat),
        "chars_after": len(after_flat),
        "paragraphs_before": len(before_norm),
        "paragraphs_after": len(after_norm),
        "missing_paragraphs": missing_paragraphs[:max_samples],
        "missing_paragraphs_total": len(missing_paragraphs),
        "added_paragraphs": added_paragraphs[:max_samples],
        "added_paragraphs_total": len(added_paragraphs),
        "missing_5grams": missing_5grams,
        "added_5grams": added_5grams,
        "missing_5gram_samples": missing_gram_samples,
        "added_5gram_samples": added_gram_samples,
        "display_changes": display_changes[:max_samples],
        "display_changes_total": len(display_changes),
        "real_loss": real_loss[:max_samples],
        "real_loss_total": real_loss_count,
        "content_preserved": real_loss_count == 0,
        "note": _COMPARE_NOTE,
    }


# ---------------------------------------------------------------------------
# compare_epub_text 的实现：两版正文对比
# ---------------------------------------------------------------------------

def _text_diff_impl(ctx, params):
    before_raw = optional_str(params, "before")
    after_raw = optional_str(params, "after")
    max_samples = optional_int(params, "max_samples", 10, minimum=1)
    before_path = (_resolve_input_path(ctx, before_raw) if before_raw is not None
                   else _default_before_epub(ctx))
    after_path = (_resolve_input_path(ctx, after_raw) if after_raw is not None
                  else _default_after_epub(ctx))
    before_info = _read_epub(before_path)
    after_info = _read_epub(after_path)
    result = _compare_epubs(before_info, after_info, max_samples)
    payload = {"before": str(before_path), "after": str(after_path)}
    payload.update(result)
    return payload

# ---------------------------------------------------------------------------
# 工具：epub_inspect（mode=nav|validate|locate；合并旧 nav_dump/validate_epub/epub_locate）
# ---------------------------------------------------------------------------

_EPUB_INSPECT_MODES = ("nav", "validate", "locate")
_EPUB_LOCATE_ONLY_PARAMS = ("pages", "block_ids", "query", "max_hits")


def _epub_inspect_mode(params):
    mode = params.get("mode")
    if not isinstance(mode, str) or not mode.strip():
        raise BcaError("mode 必须是字符串（nav/validate/locate），收到 {!r}".format(mode))
    mode = mode.strip()
    if mode not in _EPUB_INSPECT_MODES:
        raise BcaError("mode 只允许 {}，收到 {!r}".format(
            "/".join(_EPUB_INSPECT_MODES), mode))
    return mode


@tool(
    name="epub_inspect",
    summary="只读检查/定位 EPUB：mode=nav 解析 nav 树 / mode=validate 查 zip·nav·链接·锚点·opf-spine "
            "合法性 / mode=locate 把 popo 块/页/查询词定位到 xhtml（find=false 即产物真丢的取证点）",
    params={
        "mode": {"type": "str", "required": True, "enum": ["nav", "validate", "locate"],
                 "desc": "nav=解析 nav.xhtml；validate=合法性检查；locate=块/页/查询词定位"},
        "epub_path": {"type": "str", "required": False,
                      "desc": "EPUB 路径；缺省 workdir/epub 下唯一/最新 EPUB；locate 相对路径按 cwd/workdir 解析"},
        "pages": {"type": "list[int]", "required": False,
                  "desc": "仅 locate：可选 1-based 页码列表；逐页检查该页所有 popo 块是否能在 EPUB 里找到"},
        "block_ids": {"type": "list[int]", "required": False,
                      "desc": "仅 locate：可选 popo 块 id 列表；逐个检查是否能在 EPUB 里找到"},
        "query": {"type": "str", "required": False,
                  "desc": "仅 locate：可选在全书 xhtml 纯文本里搜压白 query（如残留标记 '$^{①}$'）"},
        "max_hits": {"type": "int", "required": False, "default": 50,
                     "desc": "仅 locate：query 命中最多返回条数"},
    },
    returns={
        "mode": "str：nav|validate|locate（回显本次模式）",
        "epub": "str：实际读取的 EPUB 路径",
        # nav
        "nav": "list[{depth, title, href}]（nav）",
        "flat_count": "int（nav）",
        "others": "list[str]（nav：同目录其它 EPUB，可选）",
        # validate
        "valid": "bool（validate）",
        "issues": "list[{kind, detail}]（validate）",
        "stats": "{xhtml_files, nav_links, broken_links}（validate）",
        # locate
        "blocks": "list[{block_id, page, type, content_snippet, found, files, nav_matches, note?}]；"
                  "found=false 表示全书 xhtml 里找不到（真丢/改写），found=null 表示块过短不判"
                  "（note='too_short'）（locate）",
        "pages": "list[{page, blocks_total, found, missing:[{block_id,type,content_snippet}], files}]（locate）",
        "query_hits": "list[{file, snippet}]（locate；snippet ≤120 字，压白文本坐标）",
        "summary": "{requested_blocks, found_blocks, missing_blocks, requested_pages}（locate）",
    },
    tags=("epub", "render", "read"),
)
def epub_inspect(ctx, params):
    mode = _epub_inspect_mode(params)
    if mode in ("nav", "validate"):
        given = [name for name in _EPUB_LOCATE_ONLY_PARAMS if name in params]
        if given:
            raise BcaError("mode={} 不接受参数 {}（属于 locate；未知参数一律拒绝）".format(
                mode, ", ".join(given)))
        sub_params = {}
        if "epub_path" in params:
            sub_params["epub_path"] = params["epub_path"]
        impl = _nav_dump_impl if mode == "nav" else _validate_epub_impl
        payload = impl(ctx, sub_params)
    else:
        payload = _locate_impl(ctx, params)
    payload["mode"] = mode
    return payload


# ---------------------------------------------------------------------------
# 工具：compare_epub_text（两版正文对比；独立工具，不并进三格式一致性）
# ---------------------------------------------------------------------------

@tool(
    name="compare_epub_text",
    summary="对比前后两版 EPUB 的正文：缺段归因为真丢失(real_loss)/边界位移(boundary)，给内容是否保住",
    params={
        "before": {"type": "str", "required": False,
                   "desc": "可选：改前 EPUB 路径；缺省 ctx.archive_dir 下最新 epub_* 目录里的 EPUB"},
        "after": {"type": "str", "required": False,
                  "desc": "可选：改后 EPUB 路径；缺省 workdir/epub 下唯一/最新 EPUB"},
        "max_samples": {"type": "int", "required": False, "default": 10,
                        "desc": "各列表最多返回样例数（总数另见 *_total 字段）"},
    },
    returns={
        "before": "str：改前 EPUB 路径",
        "after": "str：改后 EPUB 路径",
        "chars_before": "int：改前正文归一字符数",
        "chars_after": "int：改后正文归一字符数",
        "paragraphs_before": "int：改前正文段落数",
        "paragraphs_after": "int：改后正文段落数",
        "missing_paragraphs": "list[{snippet, reason:'real_loss'|'boundary'}]（≤max_samples）",
        "missing_paragraphs_total": "int：缺失段落总数",
        "added_paragraphs": "list[{snippet, reason:'real_added'|'boundary'}]（≤max_samples）",
        "added_paragraphs_total": "int：新增段落总数",
        "display_changes": "list[{before_snippet, after_snippet, ratio}]：只改显示形态的配对（≤max_samples）",
        "display_changes_total": "int：只改显示形态的配对数",
        "missing_5grams": "int",
        "added_5grams": "int",
        "missing_5gram_samples": "list[str]（≤max_samples）",
        "added_5gram_samples": "list[str]（≤max_samples）",
        "real_loss": "list[str]：真丢失段落样例（≤max_samples）",
        "real_loss_total": "int：真丢失段落总数",
        "content_preserved": "bool：无 real_loss 即 true（added 不判失败）",
        "note": "str：比较口径说明",
    },
    tags=("epub", "read"),
)
def compare_epub_text(ctx, params):
    return _text_diff_impl(ctx, params)

