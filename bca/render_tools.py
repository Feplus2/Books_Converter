"""render_tools.py — 渲染与 EPUB 验收：render_epub / nav_dump / validate_epub。

- render_epub：用当前 structure.json / popo_blocks.json 重渲染 EPUB
  （generate_epub 写到 workdir 根级，再移到 workdir/epub/；旧 EPUB 与 cover.jpg
  归档到 <run_dir>/archive/epub_<ts>/；失败时旧 EPUB 不动作）；
- nav_dump：独立解析 EPUB 内 nav.xhtml（zipfile + html.parser），输出扁平 nav 树；
- validate_epub：zip 完整性 / nav 链接 / fragment 锚点 / opf-spine 结构检查，
  只记 issue 不抛异常（坏 zip 也返回 valid=false 而不是报错）。

渲染/解析都只读 workdir 的产物；render_epub 是唯一的写工具，失败方向 = 不动作。
"""

from __future__ import annotations

import hashlib
import html as _html
import logging
import os
import posixpath
import re
import shutil
import sys
import time
import urllib.parse
import zipfile
from html.parser import HTMLParser
from pathlib import Path

from .context import BcaError
from .registry import tool

_REPO_ROOT = Path(__file__).resolve().parents[1]
_LOG_TAIL_LIMIT = 20

_LOGGER_NAME = "stage3_epub"


# ── 基础助手 ────────────────────────────────────────────────────

def _sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _sanitize_filename(name):
    return re.sub(r'[<>:"/\\|?*]', "_", name).strip()


def _load_generate_epub():
    """懒加载 stage3_epub.generate_epub（缺依赖时给 BcaError，不猜）。"""
    try:
        from stage3_epub import generate_epub
        return generate_epub
    except ImportError:
        pass
    except Exception as exc:  # noqa: BLE001 —— 依赖加载失败统一转 BcaError
        raise BcaError("加载 stage3_epub 失败: {}: {}".format(type(exc).__name__, exc))
    if str(_REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(_REPO_ROOT))
    try:
        from stage3_epub import generate_epub
        return generate_epub
    except Exception as exc:  # noqa: BLE001
        raise BcaError(
            "无法加载 stage3_epub.generate_epub: {}: {}（需在仓库根目录运行，"
            "并安装 ebooklib/PyMuPDF/Pillow）".format(type(exc).__name__, exc))


class _ListLogHandler(logging.Handler):
    def __init__(self):
        super().__init__()
        self.lines = []

    def emit(self, record):
        try:
            self.lines.append(self.format(record))
        except Exception:  # noqa: BLE001 —— 日志采集绝不影响主流程
            pass


# ── EPUB 定位 ──────────────────────────────────────────────────

def _pick_epub(ctx, epub_path):
    """定位要读的 EPUB：显式路径优先；否则 workdir/epub 下唯一/最新的 .epub。"""
    if epub_path is not None:
        if not isinstance(epub_path, str) or not epub_path.strip():
            raise BcaError("epub_path 必须是非空字符串")
        path = Path(epub_path.strip())
        if not path.is_absolute():
            path = (ctx.workdir / path).resolve()
        if not path.is_file():
            raise BcaError("EPUB 不存在或不是文件: {}".format(path))
        return path, []
    epub_dir = ctx.workdir / "epub"
    candidates = sorted(epub_dir.glob("*.epub")) if epub_dir.is_dir() else []
    candidates = [p for p in candidates if p.is_file()]
    if not candidates:
        raise BcaError(
            "workdir/epub 下没有 EPUB（先渲染，或显式传 epub_path）: {}".format(epub_dir))
    candidates.sort(key=lambda p: (p.stat().st_mtime, p.name))
    chosen = candidates[-1]
    others = [str(p) for p in candidates[:-1]]
    return chosen, others


def _find_nav_entry(names):
    exact = [n for n in names if n == "nav.xhtml"]
    if exact:
        return exact[0]
    candidates = [n for n in names if n.endswith("/nav.xhtml")]
    if not candidates:
        candidates = [n for n in names if n.lower().endswith("nav.xhtml")]
    if not candidates:
        return None
    return sorted(candidates, key=len)[0]


def _read_nav_text(zf):
    """返回 (nav_name, text)；无 nav.xhtml 时 nav_name=None。"""
    names = zf.namelist()
    nav_name = _find_nav_entry(names)
    if nav_name is None:
        return None, ""
    try:
        raw = zf.read(nav_name)
    except KeyError:
        return nav_name, ""
    return nav_name, raw.decode("utf-8", errors="replace")


# ── nav.xhtml 解析（zipfile + html.parser，不依赖 ebooklib） ─────

class _NavParser(HTMLParser):
    """按文档顺序收集 <a>，depth 由 <ol> 嵌套层数推断（首个 ol = 0 层）。"""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.entries = []
        self._ol_depth = 0
        self._in_a = False
        self._a_href = ""
        self._a_depth = 0
        self._a_text = []

    def handle_starttag(self, tag, attrs):
        if tag == "ol":
            self._ol_depth += 1
        elif tag == "a":
            attrs_map = dict(attrs)
            self._in_a = True
            self._a_href = attrs_map.get("href") or ""
            self._a_depth = max(self._ol_depth - 1, 0)
            self._a_text = []

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag):
        if tag == "ol":
            if self._ol_depth > 0:
                self._ol_depth -= 1
        elif tag == "a" and self._in_a:
            title = re.sub(r"\s+", " ", "".join(self._a_text)).strip()
            self.entries.append({"depth": self._a_depth, "title": title,
                                 "href": _html.unescape(self._a_href)})
            self._in_a = False
            self._a_text = []

    def handle_data(self, data):
        if self._in_a:
            self._a_text.append(data)


def _parse_nav_text(nav_text):
    parser = _NavParser()
    try:
        parser.feed(nav_text)
        parser.close()
    except Exception as exc:  # noqa: BLE001 —— 解析失败交给调用方记 issue/BcaError
        raise BcaError("解析 nav.xhtml 失败: {}: {}".format(type(exc).__name__, exc))
    return parser.entries


# ── render_epub ────────────────────────────────────────────────

@tool(
    name="render_epub",
    summary="用当前 structure.json/popo_blocks.json 重新渲染 EPUB（旧 EPUB 先归档）",
    params={
        "dry_run": {"type": "bool", "required": False,
                    "desc": "true 只预览不渲染（默认 false）"},
        "stem": {"type": "str", "required": False,
                 "desc": "输出文件名（不带 .epub），默认 structure.metadata.title 或书名"},
    },
    returns={
        "dry_run": "bool",
        "epub_path": "str 新 EPUB 绝对路径（真渲染时）",
        "bytes": "int",
        "sha256": "str",
        "previous_epub_archived": "bool",
        "cover_archived": "bool",
        "log_tail": "list[str] stage3_epub 最后约 20 行日志",
    },
    tags=("render", "write"),
)
def render_epub(ctx, params):
    dry_run = params.get("dry_run", False)
    if not isinstance(dry_run, bool):
        raise BcaError("dry_run 必须是 bool（true/false）")
    stem = params.get("stem")
    if stem is not None:
        if not isinstance(stem, str) or not stem.strip():
            raise BcaError("stem 必须是非空字符串")
        stem = stem.strip()

    structure = ctx.structure
    metadata = structure.get("metadata")
    title = metadata.get("title") if isinstance(metadata, dict) else None
    book_name = title if isinstance(title, str) and title.strip() else ctx.book
    stem = stem or book_name

    stage1 = ctx.discover_stage1()
    content_list = stage1.get("content_list") or []
    epub_dir = ctx.workdir / "epub"
    old_epubs = sorted(epub_dir.glob("*.epub")) if epub_dir.is_dir() else []
    old_epubs = [p for p in old_epubs if p.is_file()]
    out_name = _sanitize_filename(stem) + ".epub"

    if dry_run:
        return {
            "dry_run": True,
            "book": book_name,
            "content_blocks": len(content_list),
            "engine": structure.get("engine", ""),
            "toc_entries_count": len(structure.get("toc_entries") or []),
            "expected_output": str(epub_dir / out_name),
            "old_epub": [str(p) for p in old_epubs],
        }

    pdf_path = ""
    if ctx.pdf_path is not None and Path(ctx.pdf_path).is_file():
        pdf_path = str(ctx.pdf_path)

    # 归档目录：<run_dir>/archive/epub_<ts>/（同秒重名加序号）
    ts = time.strftime("%Y%m%d-%H%M%S")
    archive_dir = ctx.archive_dir / "epub_{}".format(ts)
    index = 1
    while archive_dir.exists():
        index += 1
        archive_dir = ctx.archive_dir / "epub_{}-{}".format(ts, index)
    try:
        archive_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise BcaError("创建归档目录失败 {}: {}".format(archive_dir, exc))

    # 旧 EPUB 先复制归档（不移动：渲染失败时旧产物保持原样）
    archived_old = []
    for path in old_epubs:
        try:
            shutil.copy2(str(path), str(archive_dir / path.name))
        except OSError as exc:
            raise BcaError(
                "归档旧 EPUB 失败 {}: {}（未渲染，旧产物未改动）".format(path, exc))
        archived_old.append(str(archive_dir / path.name))

    generate_epub = _load_generate_epub()
    mineru_info = {
        "content_list": content_list,
        "images_dir": stage1.get("images_dir", ""),
        "markdown": stage1.get("markdown", ""),
    }

    log_handler = _ListLogHandler()
    log_handler.setFormatter(logging.Formatter("%(levelname)s %(message)s"))
    stage3_logger = logging.getLogger(_LOGGER_NAME)
    old_level = stage3_logger.level
    level_changed = stage3_logger.getEffectiveLevel() > logging.INFO
    if level_changed:
        stage3_logger.setLevel(logging.INFO)
    stage3_logger.addHandler(log_handler)
    try:
        generated = generate_epub(
            book_name, mineru_info, structure, str(ctx.workdir),
            pdf_path=pdf_path, stem=stem)
    except Exception as exc:  # noqa: BLE001 —— 渲染失败必须不吞，且说明残留
        log_tail = list(log_handler.lines[-_LOG_TAIL_LIMIT:])
        residual = []
        cover_path = ctx.workdir / "cover.jpg"
        if cover_path.is_file():
            try:
                os.replace(str(cover_path), str(archive_dir / "cover.jpg"))
                residual.append(str(archive_dir / "cover.jpg"))
            except OSError:
                residual.append(str(cover_path))
        partial = ctx.workdir / out_name
        if partial.is_file():
            residual.append(str(partial))
        raise BcaError(
            "EPUB 渲染失败（旧 EPUB 未改动，副本已归档 {}）: {}: {}；"
            "残留: {}；日志尾部: {}".format(
                archive_dir, type(exc).__name__, exc,
                "; ".join(residual) or "无（未生成新文件）",
                " | ".join(log_tail[-5:]) or "无"))
    finally:
        stage3_logger.removeHandler(log_handler)
        if level_changed:
            stage3_logger.setLevel(old_level)
    log_tail = list(log_handler.lines[-_LOG_TAIL_LIMIT:])

    # cover.jpg 归档（不留在 workdir 根级）
    cover_archived = False
    cover_path = ctx.workdir / "cover.jpg"
    if cover_path.is_file():
        try:
            os.replace(str(cover_path), str(archive_dir / "cover.jpg"))
            cover_archived = True
        except OSError as exc:
            raise BcaError(
                "归档 cover.jpg 失败 {}: {}（新 EPUB 已生成于 {}）".format(
                    cover_path, exc, generated))

    generated_path = Path(generated)
    if not generated_path.is_file():
        raise BcaError("generate_epub 返回但产物不存在: {}".format(generated_path))
    try:
        epub_dir.mkdir(parents=True, exist_ok=True)
        destination = epub_dir / generated_path.name
        os.replace(str(generated_path), str(destination))
    except OSError as exc:
        raise BcaError("移动新 EPUB 到 {} 失败: {}（产物仍在 {}）".format(
            epub_dir, exc, generated_path))

    # 旧 EPUB 已归档（副本在 archive），从 epub/ 移除；保留新产物
    for path in old_epubs:
        try:
            if path.resolve() == destination.resolve():
                continue
        except OSError:
            continue
        try:
            path.unlink()
        except OSError:
            pass

    size = destination.stat().st_size
    digest = _sha256_file(destination)
    ctx.record_action(
        "render_epub", {"stem": stem, "dry_run": False},
        "重渲染 EPUB -> {}".format(destination),
        extra={"archive_dir": str(archive_dir), "sha256": digest, "bytes": size,
               "previous_epub_archived": bool(archived_old),
               "cover_archived": cover_archived})
    return {
        "dry_run": False,
        "epub_path": str(destination),
        "bytes": size,
        "sha256": digest,
        "previous_epub_archived": bool(archived_old),
        "cover_archived": cover_archived,
        "log_tail": log_tail,
        "archive_dir": str(archive_dir),
    }


# ── nav_dump ──────────────────────────────────────────────────

@tool(
    name="nav_dump",
    summary="解析 EPUB 内 nav.xhtml，输出扁平 nav 树（depth/title/href）",
    params={
        "epub_path": {"type": "str", "required": False,
                      "desc": "EPUB 路径；默认 workdir/epub 下唯一或最新的 .epub"},
    },
    returns={
        "epub": "str",
        "nav": "list[{depth, title, href}]",
        "flat_count": "int",
    },
    tags=("render", "read"),
)
def nav_dump(ctx, params):
    path, others = _pick_epub(ctx, params.get("epub_path"))
    try:
        with zipfile.ZipFile(str(path)) as zf:
            nav_name, nav_text = _read_nav_text(zf)
    except (OSError, zipfile.BadZipFile) as exc:
        raise BcaError("读取 EPUB 失败 {}: {}: {}".format(
            path, type(exc).__name__, exc))
    if nav_name is None:
        raise BcaError("EPUB 内没有 nav.xhtml: {}".format(path))
    nav = _parse_nav_text(nav_text)
    payload = {"epub": str(path), "nav": nav, "flat_count": len(nav)}
    if others:
        payload["others"] = others
    return payload


# ── validate_epub ─────────────────────────────────────────────

def _resolve_href_target(nav_name, href):
    """把 nav href 解析成 zip 内路径 + fragment。"""
    href = (href or "").strip()
    if "#" in href:
        target, fragment = href.split("#", 1)
    else:
        target, fragment = href, ""
    target = urllib.parse.unquote(target)
    if not target:
        return "", urllib.parse.unquote(fragment)
    if target.startswith("/"):
        path = posixpath.normpath(target.lstrip("/"))
    else:
        path = posixpath.normpath(
            posixpath.join(posixpath.dirname(nav_name), target))
    return path, urllib.parse.unquote(fragment)


def _has_anchor(text, fragment):
    if not fragment:
        return True
    for candidate in {fragment, _html.unescape(fragment)}:
        if not candidate:
            continue
        pattern = re.compile(
            r"(?:id|name)\s*=\s*([\"'])" + re.escape(candidate) + r"\1")
        if pattern.search(text):
            return True
    return False


def _check_opf(zf, names, name_set, issues):
    opfs = [n for n in names if n.lower().endswith(".opf")]
    if not opfs:
        issues.append({"kind": "opf", "detail": "EPUB 内没有 content.opf"})
        return
    opf_name = sorted(opfs, key=len)[0]
    try:
        text = zf.read(opf_name).decode("utf-8", errors="replace")
    except (KeyError, OSError) as exc:
        issues.append({"kind": "opf", "detail": "读 content.opf 失败: {}".format(exc)})
        return
    opf_dir = posixpath.dirname(opf_name)
    manifest = {}
    for match in re.finditer(r"<item\b[^>]*>", text):
        tag = match.group(0)
        id_match = re.search(r'\bid\s*=\s*"([^"]*)"', tag) or \
            re.search(r"\bid\s*=\s*'([^']*)'", tag)
        href_match = re.search(r'\bhref\s*=\s*"([^"]*)"', tag) or \
            re.search(r"\bhref\s*=\s*'([^']*)'", tag)
        if id_match is None:
            continue
        href = href_match.group(1) if href_match is not None else ""
        manifest[id_match.group(1)] = href
        if href:
            target = urllib.parse.unquote(href.split("#", 1)[0])
            resolved = posixpath.normpath(posixpath.join(opf_dir, target))
            if resolved not in name_set:
                issues.append({"kind": "manifest",
                               "detail": "manifest 资源缺失: {} -> {}".format(
                                   href, resolved)})
    itemrefs = re.findall(r"<itemref\b[^>]*>", text)
    if not itemrefs:
        issues.append({"kind": "spine", "detail": "spine 为空或缺失"})
        return
    for tag in itemrefs:
        idref_match = re.search(r'\bidref\s*=\s*"([^"]*)"', tag) or \
            re.search(r"\bidref\s*=\s*'([^']*)'", tag)
        if idref_match is None:
            issues.append({"kind": "spine",
                           "detail": "itemref 缺少 idref: {}".format(tag[:80])})
            continue
        idref = idref_match.group(1)
        if idref not in manifest:
            issues.append({"kind": "spine",
                           "detail": "spine 引用了不存在的 manifest id: {}".format(idref)})


def _validate_open_epub(zf, issues, stats):
    try:
        bad_entry = zf.testzip()
    except Exception as exc:  # noqa: BLE001
        issues.append({"kind": "zip", "detail": "ZIP 完整性检查失败: {}: {}".format(
            type(exc).__name__, exc)})
        bad_entry = None
    if bad_entry:
        issues.append({"kind": "zip", "detail": "ZIP 条目损坏: {}".format(bad_entry)})

    names = zf.namelist()
    name_set = set(names)
    stats["xhtml_files"] = sum(
        1 for n in names if n.lower().endswith((".xhtml", ".html", ".htm")))

    nav_name, nav_text = _read_nav_text(zf)
    if nav_name is None:
        issues.append({"kind": "nav", "detail": "EPUB 内没有 nav.xhtml"})
    else:
        try:
            entries = _parse_nav_text(nav_text)
        except BcaError as exc:
            issues.append({"kind": "nav", "detail": str(exc)})
            entries = []
        for entry in entries:
            href = (entry.get("href") or "").strip()
            if not href:
                continue
            stats["nav_links"] += 1
            target, fragment = _resolve_href_target(nav_name, href)
            if not target:
                if not _has_anchor(nav_text, fragment):
                    issues.append({"kind": "missing_anchor",
                                   "detail": "nav 同文件锚点不存在: {}".format(href)})
                    stats["broken_links"] += 1
                continue
            if target not in name_set:
                issues.append({"kind": "broken_link",
                               "detail": "nav 链接目标不存在: {} -> {}".format(
                                   href, target)})
                stats["broken_links"] += 1
                continue
            if fragment:
                try:
                    data = zf.read(target).decode("utf-8", errors="replace")
                except (KeyError, OSError):
                    data = ""
                if not _has_anchor(data, fragment):
                    issues.append({"kind": "missing_anchor",
                                   "detail": "锚点不存在: {}#{}".format(
                                       target, fragment)})
                    stats["broken_links"] += 1

    _check_opf(zf, names, name_set, issues)


@tool(
    name="validate_epub",
    summary="检查 EPUB 合法性（zip/nav/链接/悬空锚点/opf-spine），只记 issue 不抛异常",
    params={
        "epub_path": {"type": "str", "required": False,
                      "desc": "EPUB 路径；默认 workdir/epub 下唯一或最新的 .epub"},
    },
    returns={
        "epub": "str",
        "valid": "bool",
        "issues": "list[{kind, detail}]",
        "stats": "{xhtml_files, nav_links, broken_links}",
    },
    tags=("render", "read"),
)
def validate_epub(ctx, params):
    path, _others = _pick_epub(ctx, params.get("epub_path"))
    issues = []
    stats = {"xhtml_files": 0, "nav_links": 0, "broken_links": 0}
    try:
        zf = zipfile.ZipFile(str(path))
    except (OSError, zipfile.BadZipFile) as exc:
        return {"epub": str(path), "valid": False,
                "issues": [{"kind": "zip",
                            "detail": "无法打开 ZIP: {}: {}".format(
                                type(exc).__name__, exc)}],
                "stats": {}}
    try:
        _validate_open_epub(zf, issues, stats)
    except (OSError, zipfile.BadZipFile) as exc:
        issues.append({"kind": "zip", "detail": "读取 ZIP 失败: {}: {}".format(
            type(exc).__name__, exc)})
    finally:
        try:
            zf.close()
        except Exception:  # noqa: BLE001
            pass
    return {"epub": str(path), "valid": not issues, "issues": issues,
            "stats": stats}
