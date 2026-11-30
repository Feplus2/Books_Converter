"""render_tools.py — 渲染层：render_outputs（epub/md/tex 一次产出）+ render_page（页图）。

工具面（第 5 场治理后本模块注册 2 个）：
- render_outputs(formats=[epub|md|tex])：合并旧 render_epub + refresh_exports。
  顺序固定「先 EPUB 后 md/tex」，一次调用让三格式同口径（防 md/tex 过期）；
  旧产物先归档、可回滚；失败方向 = 不动作。
  内部实现：_render_epub_impl（本模块）与 export_tools._refresh_exports_impl。
- render_page：PyMuPDF 渲染页 -> PNG + Pillow 后处理（裁切/拼图/缩略图墙/二值化），
  供多模态模型读版式；唯一新工具面（不再新增 crop/stitch/contact 工具）。

EPUB 读取（nav/validate）实现保留在本模块，由 epub_read_tools.epub_inspect 按 mode 调用：
- _nav_dump_impl：解析 nav.xhtml，输出扁平 nav 树；
- _validate_epub_impl：zip/nav/链接/锚点/opf-spine 检查，只记 issue 不抛异常。
"""

from __future__ import annotations

import hashlib
import copy
import html as _html
import io
import logging
import math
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

import fitz

from .context import BcaError
from .export_tools import _refresh_exports_impl
from .pdf_tools import open_pdf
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


# ── render_epub（render_outputs(formats=epub) 的实现）─────────

def _render_epub_impl(ctx, params):
    dry_run = params.get("dry_run", False)
    if not isinstance(dry_run, bool):
        raise BcaError("dry_run 必须是 bool（true/false）")
    stem = params.get("stem")
    if stem is not None:
        if not isinstance(stem, str) or not stem.strip():
            raise BcaError("stem 必须是非空字符串")
        stem = stem.strip()
    export_lang = params.get("export_lang", "orig")
    if export_lang not in ("auto", "orig", "trans", "both"):
        raise BcaError("export_lang 只允许 auto/orig/trans/both，收到 {!r}".format(
            export_lang))
    trans_lang = params.get("trans_lang", "zh")
    if not isinstance(trans_lang, str) or not trans_lang.strip():
        raise BcaError("trans_lang 必须是非空字符串")
    trans_lang = trans_lang.strip()

    structure = ctx.structure
    metadata = structure.get("metadata")
    title = metadata.get("title") if isinstance(metadata, dict) else None
    book_name = title if isinstance(title, str) and title.strip() else ctx.book
    stem = stem or book_name
    from pipeline import _epub_langs, _load_existing_translations
    from stage3_export import LANG_SUFFIX
    translations = _load_existing_translations(str(ctx.workdir))
    languages = _epub_langs(export_lang, translations is not None)
    suffix = LANG_SUFFIX.get(trans_lang, trans_lang)
    output_stems = [stem if language == "orig" else "{}_{}".format(stem, suffix)
                    for language in languages]

    stage1 = ctx.discover_stage1()
    # Stage3 adds render-local identities/types. Never leave display overrides
    # behind in a reused BcaContext's immutable Stage1 cache.
    content_list = copy.deepcopy(stage1.get("content_list") or [])
    epub_dir = ctx.workdir / "epub"
    old_epubs = sorted(epub_dir.glob("*.epub")) if epub_dir.is_dir() else []
    old_epubs = [p for p in old_epubs if p.is_file()]
    out_names = [_sanitize_filename(name) + ".epub" for name in output_stems]
    out_name = out_names[-1]

    if dry_run:
        return {
            "dry_run": True,
            "book": book_name,
            "content_blocks": len(content_list),
            "engine": structure.get("engine", ""),
            "toc_entries_count": len(structure.get("toc_entries") or []),
            "expected_output": str(epub_dir / out_name),
            "expected_outputs": [str(epub_dir / name) for name in out_names],
            "export_lang": export_lang,
            "old_epub": [str(p) for p in old_epubs],
        }

    pdf_path = ""
    if ctx.pdf_path is not None and Path(ctx.pdf_path).is_file():
        pdf_path = str(ctx.pdf_path)

    # 封面持久化兜底（2026-10-31 修复）：render 成功会把 workdir/cover.jpg 归档，
    # 若下一次渲染没有 pdf_path（PDF 首页重建不可用），封面会静默丢失。
    # 这里在 run_dir/assets 保留一份，并在渲染前恢复；旧归档目录里的 cover.jpg
    # 也作为一次性来源（修复历史产物）。
    cover_root = ctx.workdir / "cover.jpg"
    cover_asset = Path(ctx.run_dir) / "assets" / "cover.jpg"
    if not cover_root.is_file() and pdf_path == "":
        candidates = [cover_asset]
        try:
            candidates.extend(sorted(
                ctx.archive_dir.glob("*/cover.jpg"),
                key=lambda item: item.stat().st_mtime, reverse=True))
        except OSError:
            pass
        for candidate in candidates:
            if candidate.is_file():
                try:
                    cover_asset.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(str(candidate), str(cover_root))
                except OSError as exc:
                    raise BcaError(
                        "恢复封面失败 {} → {}: {}".format(candidate, cover_root, exc))
                break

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
    generated = []
    try:
        for language, output_stem in zip(languages, output_stems):
            language_structure = structure
            language_translations = None
            if language == "trans":
                translated_meta = dict(metadata or {})
                translated_meta.update(title=translated_meta.get("title_zh") or book_name,
                                       language=trans_lang)
                language_structure = {**structure, "metadata": translated_meta}
                language_translations = translations
            generated.append(generate_epub(
                book_name, mineru_info, language_structure, str(ctx.workdir),
                pdf_path=pdf_path, translations=language_translations, stem=output_stem))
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
        for name in out_names:
            partial = ctx.workdir / name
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

    # cover.jpg 归档（不留在 workdir 根级）；归档前在 run_dir/assets 保留持久副本，
    # 保证下一次无 pdf_path 渲染仍能恢复封面（2026-10-31 封面丢失 bug）。
    cover_archived = False
    cover_path = ctx.workdir / "cover.jpg"
    if cover_path.is_file():
        try:
            cover_asset.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(str(cover_path), str(cover_asset))
        except OSError as exc:
            raise BcaError(
                "保存封面持久副本失败 {} → {}: {}".format(
                    cover_path, cover_asset, exc))
        try:
            # 归档副本，但保留根级 cover.jpg：md/tex 导出在 EPUB 之后运行，
            # 需要同一个封面资产（2026-10-31 三格式封面一致性修复）。
            shutil.copy2(str(cover_path), str(archive_dir / "cover.jpg"))
            cover_archived = True
        except OSError as exc:
            raise BcaError(
                "归档 cover.jpg 失败 {}: {}（新 EPUB 已生成于 {}）".format(
                    cover_path, exc, generated))

    generated_paths = [Path(path) for path in generated]
    missing = [path for path in generated_paths if not path.is_file()]
    if missing:
        raise BcaError("generate_epub 返回但产物不存在: {}；旧 EPUB 未改动".format(missing))
    destinations = []
    try:
        epub_dir.mkdir(parents=True, exist_ok=True)
        for generated_path in generated_paths:
            destination = epub_dir / generated_path.name
            os.replace(str(generated_path), str(destination))
            destinations.append(destination)
    except OSError as exc:
        raise BcaError("移动新 EPUB 到 {} 失败: {}（已移动: {}）".format(
            epub_dir, exc, [str(path) for path in destinations]))

    # 旧 EPUB 已归档（副本在 archive），从 epub/ 移除；保留新产物
    for path in old_epubs:
        try:
            if any(path.resolve() == destination.resolve() for destination in destinations):
                continue
        except OSError:
            continue
        try:
            path.unlink()
        except OSError:
            pass

    destination = destinations[-1]
    size = destination.stat().st_size
    digest = _sha256_file(destination)
    ctx.record_action(
        "render_epub", {"stem": stem, "export_lang": export_lang, "dry_run": False},
        "重渲染 EPUB -> {}".format([str(path) for path in destinations]),
        extra={"archive_dir": str(archive_dir), "sha256": digest, "bytes": size,
               "previous_epub_archived": bool(archived_old),
               "cover_archived": cover_archived})
    return {
        "dry_run": False,
        "epub_path": str(destination),
        "epub_paths": [str(path) for path in destinations],
        "export_lang": export_lang,
        "bytes": size,
        "sha256": digest,
        "previous_epub_archived": bool(archived_old),
        "cover_archived": cover_archived,
        "log_tail": log_tail,
        "archive_dir": str(archive_dir),
    }


# ── nav_dump（epub_inspect(mode=nav) 的实现）──────────────────

def _nav_dump_impl(ctx, params):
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


def _validate_epub_impl(ctx, params):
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

# ── render_outputs：epub/md/tex 一次产出（合并 render_epub+refresh_exports）──

_RENDER_FORMAT_CHOICES = ("epub", "md", "tex")
_EXPORT_FORMAT_CHOICES = ("md", "tex")
_MD_ONLY_PARAMS = ("md_split", "md_dialect")
_TEX_ONLY_PARAMS = ("tex_full",)
_EXPORT_OPTION_PARAMS = ("export_lang", "trans_lang")


def _render_outputs_formats(params):
    raw = params.get("formats")
    if not isinstance(raw, list) or not raw:
        raise BcaError("formats 必须是非空字符串数组，取值 epub/md/tex"
                       "（如 ['epub'] 或 ['epub','md','tex']）")
    formats = []
    for item in raw:
        if not isinstance(item, str) or item.strip() not in _RENDER_FORMAT_CHOICES:
            raise BcaError("formats 只允许 epub/md/tex，收到 {!r}".format(item))
        fmt = item.strip()
        if fmt not in formats:
            formats.append(fmt)
    return formats


def _check_mode_param(params, names, condition, message):
    if condition:
        return
    given = [name for name in names if name in params]
    if given:
        raise BcaError("{}：{}".format(message, ", ".join(given)))


@tool(
    name="render_outputs",
    summary="按当前 structure.json/popo_blocks.json 重新产出交付格式 "
            "formats=[epub|md|tex]（一次调用固定先渲染 EPUB 再刷新 md/tex，防 md/tex 过期；"
            "旧产物先归档、可回滚；dry_run 默认 true）",
    params={
        "formats": {"type": "list[str]", "required": True,
                    "desc": "要产出的格式，取值 epub/md/tex，可多选；执行顺序固定 epub→md→tex"},
        "dry_run": {"type": "bool", "required": False,
                    "desc": "true 只预览不写盘（默认 true；写工具统一默认）"},
        "stem": {"type": "str", "required": False,
                 "desc": "仅 epub：输出基础文件名（不带 .epub），默认 structure.metadata.title 或书名；"
                         "译文另加语言后缀"},
        "md_split": {"type": "bool", "required": False,
                     "desc": "仅 md：按章拆分（index.md+chapters/），默认 false"},
        "md_dialect": {"type": "str", "required": False,
                       "desc": "仅 md：方言 gfm|pandoc，默认 gfm"},
        "tex_full": {"type": "bool", "required": False,
                     "desc": "仅 tex：完整可编译文档，默认 true"},
        "export_lang": {"type": "str", "required": False,
                        "desc": "三种格式共用：导出语言 auto|orig|trans|both，默认 orig；"
                                "auto 在 translations.json 有译文时输出译文"},
        "trans_lang": {"type": "str", "required": False,
                       "desc": "三种格式共用：译文语言后缀与 EPUB metadata 目标语言（默认 zh）"},
    },
    returns={
        "formats": "list[str]：本次产出的格式（回显，去重保序）",
        "dry_run": "bool",
        "written": "bool：是否真写了产物",
        "epub": "dict|null：EPUB 渲染结果（epub_path/epub_paths/bytes/sha256/"
                "previous_epub_archived/cover_archived/log_tail/archive_dir/dry_run）",
        "exports": "dict|null：md/tex 导出结果（同旧 refresh_exports 返回：produced/archived/"
                   "backup/cover/note/log_tail/dry_run）",
        "produced": "dict fmt -> list[产物路径]（真写时；含 epub，both 时两个 EPUB 都列出）",
        "archived": "str|null：最近一次归档目录（EPUB 或 md/tex）",
        "backup": "str|null：md/tex 导出前快照名",
        "cover": "dict|null：md/tex 封面就位情况",
        "log_tail": "list[str]：stage3_epub + stage3_export 日志尾部",
        "note": "str（仅 md/tex 封面不可用时）",
    },
    tags=("render", "export", "write"),
)
def render_outputs(ctx, params):
    formats = _render_outputs_formats(params)
    dry_run = params.get("dry_run", True)
    if not isinstance(dry_run, bool):
        raise BcaError("dry_run 必须是 bool（true/false）")
    _check_mode_param(params, ("stem",), "epub" in formats,
                      "formats 不含 epub 时不接受参数")
    _check_mode_param(params, _MD_ONLY_PARAMS, "md" in formats,
                      "formats 不含 md 时不接受参数")
    _check_mode_param(params, _TEX_ONLY_PARAMS, "tex" in formats,
                      "formats 不含 tex 时不接受参数")

    result = {
        "formats": formats,
        "dry_run": dry_run,
        "written": False,
        "epub": None,
        "exports": None,
        "produced": {},
        "archived": None,
        "backup": None,
        "cover": None,
        "log_tail": [],
    }

    # 1) EPUB 先渲染（md/tex 导出读磁盘上的 structure/popo，与 EPUB 同口径）
    if "epub" in formats:
        epub_params = {"dry_run": dry_run}
        if "stem" in params:
            epub_params["stem"] = params["stem"]
        for name in _EXPORT_OPTION_PARAMS:
            if name in params:
                epub_params[name] = params[name]
        epub_payload = _render_epub_impl(ctx, epub_params)
        result["epub"] = epub_payload
        result["log_tail"].extend(epub_payload.get("log_tail") or [])
        if not dry_run:
            epub_path = epub_payload.get("epub_path")
            result["produced"]["epub"] = epub_payload.get("epub_paths") or (
                [epub_path] if epub_path else [])
            if epub_payload.get("archive_dir"):
                result["archived"] = epub_payload.get("archive_dir")

    # 2) md/tex 刷新（一次调用防 md/tex 过期）
    export_formats = [fmt for fmt in formats if fmt in _EXPORT_FORMAT_CHOICES]
    if export_formats:
        export_params = {"formats": export_formats, "dry_run": dry_run}
        for name in _MD_ONLY_PARAMS + _TEX_ONLY_PARAMS + _EXPORT_OPTION_PARAMS:
            if name in params:
                export_params[name] = params[name]
        try:
            export_payload = _refresh_exports_impl(ctx, export_params)
        except BcaError as exc:
            if result["epub"] is not None and not dry_run:
                raise BcaError(
                    "EPUB 已渲染（{}），但 md/tex 导出失败：{}"
                    "（旧 md/tex 未改动；EPUB 旧版在归档目录可回滚）".format(
                        result["epub"].get("epub_path"), exc))
            raise
        result["exports"] = export_payload
        result["log_tail"].extend(export_payload.get("log_tail") or [])
        for key in ("archived", "backup", "cover"):
            if export_payload.get(key) is not None:
                result[key] = export_payload.get(key)
        if export_payload.get("note"):
            result["note"] = export_payload["note"]
        if not dry_run:
            for fmt, paths in (export_payload.get("produced") or {}).items():
                result["produced"][fmt] = paths

    result["written"] = bool(not dry_run and result["produced"])
    if not dry_run:
        ctx.record_action(
            "render_outputs", {"formats": formats},
            "重新产出 {}（{}）".format("/".join(formats), ctx.book),
            extra={"produced": {fmt: len(paths)
                                for fmt, paths in result["produced"].items()}})
    return result


# ── render_page：页图（PyMuPDF 渲染 + Pillow 后处理）───────────

_RENDER_PAGE_MODES = ("page", "stitch", "contact")
_RENDER_PAGE_MIN_DPI = 36
_RENDER_PAGE_MAX_DPI = 600
_RENDER_PAGE_MAX_PAGES = 64
_RENDER_PAGE_MAX_PIXELS = 20_000_000      # 单页图（mode=page）
_RENDER_CANVAS_MAX_PIXELS = 40_000_000    # 拼图/缩略图墙画布
_RENDER_GAP_PX = 6
_RENDER_CONTACT_LABEL_H = 18
_STITCH_DEFAULT_COLS = 2
_CONTACT_DEFAULT_COLS = 4


def _render_pillow():
    try:
        from PIL import Image, ImageDraw
    except Exception as exc:  # noqa: BLE001
        raise BcaError("缺少 Pillow（渲染页图需要）：{}: {}".format(
            type(exc).__name__, exc))
    return Image, ImageDraw


def _render_page_mode(params):
    mode = params.get("mode", "page")
    if not isinstance(mode, str) or not mode.strip():
        raise BcaError("mode 必须是字符串（page/stitch/contact），收到 {!r}".format(mode))
    mode = mode.strip()
    if mode not in _RENDER_PAGE_MODES:
        raise BcaError("mode 只允许 {}，收到 {!r}".format(
            "/".join(_RENDER_PAGE_MODES), mode))
    return mode


def _render_page_dpi(params):
    raw = params.get("dpi", 150)
    if isinstance(raw, bool) or not isinstance(raw, int):
        raise BcaError("dpi 必须是整数，收到 {!r}".format(raw))
    if raw < _RENDER_PAGE_MIN_DPI or raw > _RENDER_PAGE_MAX_DPI:
        raise BcaError("dpi 必须在 {}..{} 之间（防爆内存护栏），收到 {}".format(
            _RENDER_PAGE_MIN_DPI, _RENDER_PAGE_MAX_DPI, raw))
    return raw


def _render_page_pages(params):
    raw = params.get("pages")
    if not isinstance(raw, list) or not raw:
        raise BcaError("pages 必须是非空整数数组（1-based 页码）")
    pages = []
    seen = set()
    for item in raw:
        if isinstance(item, bool) or not isinstance(item, int):
            raise BcaError("pages 必须是整数数组（收到 {!r}）".format(item))
        # 越界页（含 <1）走软失败 page_out_of_range，不在这里抛（与 pdf_read 同口径）
        if item in seen:
            continue
        seen.add(item)
        pages.append(item)
    if len(pages) > _RENDER_PAGE_MAX_PAGES:
        raise BcaError("一次最多渲染 {} 页（收到 {}；防爆内存护栏，"
                       "多页请分次或用 contact 缩略图墙）".format(
                           _RENDER_PAGE_MAX_PAGES, len(pages)))
    return pages


def _render_page_bbox(params):
    raw = params.get("bbox")
    if raw is None:
        return None
    if isinstance(raw, (list, tuple)) and len(raw) == 4:
        coords = []
        for value in raw:
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise BcaError("bbox 必须是 4 个数字 [x0,y0,x1,y1]（页内归一化 0..1）")
            number = float(value)
            if number < 0.0 or number > 1.0:
                raise BcaError(
                    "bbox 使用页内归一化坐标 0..1（与 popo block bbox 同口径，"
                    "不是磅值）：收到 {}；[x0,y0,x1,y1]，左上原点、y 向下".format(number))
            coords.append(number)
        x0, y0, x1, y1 = coords
        if x1 <= x0 or y1 <= y0:
            raise BcaError("bbox 必须 x1>x0 且 y1>y0，收到 {}".format(coords))
        return coords
    raise BcaError("bbox 必须是 4 个数字的数组 [x0,y0,x1,y1]（页内归一化 0..1）")


def _render_page_cols(params, mode, page_count):
    if mode == "page":
        if "cols" in params:
            raise BcaError("mode=page 不接受参数 cols（只有 stitch/contact 用）")
        return None
    raw = params.get("cols")
    default = _STITCH_DEFAULT_COLS if mode == "stitch" else _CONTACT_DEFAULT_COLS
    if raw is None:
        raw = default
    if isinstance(raw, bool) or not isinstance(raw, int):
        raise BcaError("cols 必须是整数，收到 {!r}".format(raw))
    if raw < 1 or raw > 8:
        raise BcaError("cols 必须在 1..8 之间，收到 {}".format(raw))
    return min(raw, page_count)


def _render_page_out_dir(ctx, params):
    raw = params.get("out_dir")
    if raw is None:
        out_dir = ctx.run_dir / "_bca_previews" / time.strftime("%Y%m%d-%H%M%S")
    else:
        if not isinstance(raw, str) or not raw.strip():
            raise BcaError("out_dir 必须是非空字符串（缺省 <run_dir>/_bca_previews/<ts>/）")
        path = Path(raw.strip())
        out_dir = path if path.is_absolute() else (ctx.run_dir / path)
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise BcaError("创建 out_dir 失败 {}: {}".format(out_dir, exc))
    return out_dir.resolve()


def _render_page_unique_path(out_dir, name):
    candidate = out_dir / name
    index = 1
    while candidate.exists():
        index += 1
        candidate = out_dir / "{}-{}.png".format(Path(name).stem, index)
    return candidate


def _render_page_crop_rect(page, bbox):
    rect = page.rect
    if bbox is None:
        return fitz.Rect(rect)
    return fitz.Rect(
        rect.x0 + bbox[0] * rect.width,
        rect.y0 + bbox[1] * rect.height,
        rect.x0 + bbox[2] * rect.width,
        rect.y0 + bbox[3] * rect.height,
    )


def _render_page_image(doc, page_no, dpi, bbox):
    """渲染一页 -> (PIL RGB Image, 裁切宽 pt, 裁切高 pt)。"""
    Image, _ImageDraw = _render_pillow()
    page = doc[page_no - 1]
    clip = _render_page_crop_rect(page, bbox)
    scale = dpi / 72.0
    pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), clip=clip, alpha=False)
    try:
        image = Image.open(io.BytesIO(pix.tobytes("png"))).convert("RGB")
    except Exception as exc:  # noqa: BLE001
        raise BcaError("页 {} 渲染结果解码失败: {}: {}".format(
            page_no, type(exc).__name__, exc))
    return image, clip.width, clip.height


def _render_page_binarize(image):
    """灰度 -> Otsu 全局阈值 -> 二值 RGB（扫描件发灰时让字更明显）。"""
    gray = image.convert("L")
    histogram = gray.histogram()
    total = sum(histogram)
    if total <= 0:
        return gray.convert("RGB")
    sum_all = sum(index * count for index, count in enumerate(histogram))
    sum_back = 0
    weight_back = 0
    best_variance = -1.0
    threshold = 127
    for index, count in enumerate(histogram):
        weight_back += count
        if weight_back == 0:
            continue
        weight_fore = total - weight_back
        if weight_fore == 0:
            break
        sum_back += index * count
        mean_back = sum_back / float(weight_back)
        mean_fore = (sum_all - sum_back) / float(weight_fore)
        variance = weight_back * weight_fore * (mean_back - mean_fore) ** 2
        if variance > best_variance:
            best_variance = variance
            threshold = index
    return gray.point(lambda value: 255 if value > threshold else 0).convert("RGB")


def _render_page_pixel_dpi(width_px, width_pt):
    if not width_pt:
        return None
    return int(round(width_px / (width_pt / 72.0)))


def _render_page_files_mode(doc, valid, page_count, dpi, bbox, binarize, out_dir,
                            notes):
    Image, _ImageDraw = _render_pillow()
    images = []
    for page_no in valid:
        clip = _render_page_crop_rect(doc[page_no - 1], bbox)
        pixels = clip.width * clip.height * (dpi / 72.0) ** 2
        effective_dpi = dpi
        if pixels > _RENDER_PAGE_MAX_PIXELS:
            scale = math.sqrt(_RENDER_PAGE_MAX_PIXELS / float(pixels))
            effective_dpi = int(math.floor(dpi * scale))
            if effective_dpi < _RENDER_PAGE_MIN_DPI:
                raise BcaError(
                    "页 {} 裁切后单页像素超上限（{}MP），降到最小 dpi 仍无法满足："
                    "请降低 dpi 或缩小 bbox".format(
                        page_no, _RENDER_PAGE_MAX_PIXELS / 1e6))
            notes.append("页 {} 单页像素超上限，dpi {}→{}".format(
                page_no, dpi, effective_dpi))
        image, clip_w, _clip_h = _render_page_image(
            doc, page_no, effective_dpi, bbox)
        if binarize:
            image = _render_page_binarize(image)
        path = _render_page_unique_path(out_dir, "page_p{:03d}.png".format(page_no))
        try:
            image.save(str(path), format="PNG")
        except OSError as exc:
            raise BcaError("写页图失败 {}: {}".format(path, exc))
        images.append({
            "mode": "page",
            "pages": [page_no],
            "path": str(path),
            "width": image.width,
            "height": image.height,
            "page_px": [{
                "page": page_no,
                "width": image.width,
                "height": image.height,
                "dpi": _render_page_pixel_dpi(image.width, clip_w),
            }],
        })
        del image
    return images


def _render_page_grid_mode(doc, valid, dpi, bbox, binarize, out_dir, notes,
                           mode, cols):
    """stitch / contact：一次渲染多页到一张图。

    - stitch：每页按 dpi 渲染、按 cols 列平铺（行优先），页间 6px 白缝；
    - contact：缩略图墙，每格长边≈dpi*2.4px（夹 160..480），左上角标页码。
    """
    Image, ImageDraw = _render_pillow()
    gap = _RENDER_GAP_PX
    first_clip = _render_page_crop_rect(doc[valid[0] - 1], bbox)
    if first_clip.width <= 0 or first_clip.height <= 0:
        raise BcaError("裁切区域为空（bbox 非法），无法渲染")
    aspect = first_clip.width / float(first_clip.height)
    rows = int(math.ceil(len(valid) / float(cols)))
    per_page = []
    label_h = _RENDER_CONTACT_LABEL_H if mode == "contact" else 0

    if mode == "stitch":
        cell_w = max(1, int(round(first_clip.width * dpi / 72.0)))
        cell_h = max(1, int(round(first_clip.height * dpi / 72.0)))
        canvas_w = cols * cell_w + gap * (cols - 1)
        canvas_h = rows * cell_h + gap * (rows - 1)
        effective_dpi = dpi
        if canvas_w * canvas_h > _RENDER_CANVAS_MAX_PIXELS:
            scale = math.sqrt(
                _RENDER_CANVAS_MAX_PIXELS / float(canvas_w * canvas_h))
            effective_dpi = int(math.floor(dpi * scale))
            if effective_dpi < _RENDER_PAGE_MIN_DPI:
                raise BcaError(
                    "拼图画布 {}x{} 超内存上限（{}MP），降 dpi 后低于下限 {}："
                    "请减少页数/列数或降低 dpi".format(
                        canvas_w, canvas_h, _RENDER_CANVAS_MAX_PIXELS / 1e6,
                        _RENDER_PAGE_MIN_DPI))
            cell_w = max(1, int(round(first_clip.width * effective_dpi / 72.0)))
            cell_h = max(1, int(round(first_clip.height * effective_dpi / 72.0)))
            canvas_w = cols * cell_w + gap * (cols - 1)
            canvas_h = rows * cell_h + gap * (rows - 1)
            notes.append("拼图画布超内存上限，dpi {}→{}（每页 {}x{}px）".format(
                dpi, effective_dpi, cell_w, cell_h))
        canvas = Image.new("RGB", (canvas_w, canvas_h), (255, 255, 255))
        for index, page_no in enumerate(valid):
            image, clip_w, clip_h = _render_page_image(
                doc, page_no, effective_dpi, bbox)
            if binarize:
                image = _render_page_binarize(image)
            image.thumbnail((cell_w, cell_h))
            col = index % cols
            row = index // cols
            x = col * (cell_w + gap) + (cell_w - image.width) // 2
            y = row * (cell_h + gap) + (cell_h - image.height) // 2
            canvas.paste(image, (x, y))
            per_page.append({
                "page": page_no,
                "width": image.width,
                "height": image.height,
                "dpi": _render_page_pixel_dpi(image.width, clip_w),
            })
            del image
        name = "stitch_p{:03d}-p{:03d}.png".format(valid[0], valid[-1])
    else:
        # contact：缩略图墙
        thumb_long = int(round(min(max(dpi * 2.4, 160.0), 480.0)))
        if aspect >= 1:
            thumb_w, thumb_h = thumb_long, max(1, int(round(thumb_long / aspect)))
        else:
            thumb_h, thumb_w = thumb_long, max(1, int(round(thumb_long * aspect)))
        canvas_w = cols * thumb_w + gap * (cols - 1)
        canvas_h = rows * (thumb_h + label_h) + gap * (rows - 1)
        if canvas_w * canvas_h > _RENDER_CANVAS_MAX_PIXELS:
            scale = math.sqrt(
                _RENDER_CANVAS_MAX_PIXELS / float(canvas_w * canvas_h))
            thumb_w = max(1, int(math.floor(thumb_w * scale)))
            thumb_h = max(1, int(math.floor(thumb_h * scale)))
            if max(thumb_w, thumb_h) < 80:
                raise BcaError(
                    "缩略图墙 {}x{} 超内存上限，缩放后每格小于 80px："
                    "请减少页数/列数或降低 dpi".format(canvas_w, canvas_h))
            canvas_w = cols * thumb_w + gap * (cols - 1)
            canvas_h = rows * (thumb_h + label_h) + gap * (rows - 1)
            notes.append("缩略图墙超内存上限，每格缩到 {}x{}px".format(
                thumb_w, thumb_h))
        source_dpi = min(dpi, 200)
        cell_w = thumb_w
        cell_h = thumb_h + label_h
        canvas = Image.new("RGB", (canvas_w, canvas_h), (235, 235, 235))
        draw = ImageDraw.Draw(canvas)
        cell_w = thumb_w
        cell_h = thumb_h + label_h
        for index, page_no in enumerate(valid):
            image, clip_w, clip_h = _render_page_image(
                doc, page_no, source_dpi, bbox)
            if binarize:
                image = _render_page_binarize(image)
            image.thumbnail((thumb_w, thumb_h))
            col = index % cols
            row = index // cols
            cell_x = col * (thumb_w + gap)
            cell_y = row * (cell_h + gap)
            draw.rectangle(
                [cell_x, cell_y, cell_x + cell_w - 1, cell_y + cell_h - 1],
                fill=(255, 255, 255), outline=(150, 150, 150))
            draw.text((cell_x + 3, cell_y + 3), "p{}".format(page_no),
                      fill=(0, 0, 0))
            paste_x = cell_x + (thumb_w - image.width) // 2
            paste_y = cell_y + label_h + (thumb_h - image.height) // 2
            canvas.paste(image, (paste_x, paste_y))
            per_page.append({
                "page": page_no,
                "width": image.width,
                "height": image.height,
                "dpi": _render_page_pixel_dpi(image.width, clip_w),
            })
            del image
        name = "contact_p{:03d}-p{:03d}.png".format(valid[0], valid[-1])

    path = _render_page_unique_path(out_dir, name)
    try:
        canvas.save(str(path), format="PNG")
    except OSError as exc:
        raise BcaError("写页图失败 {}: {}".format(path, exc))
    image_payload = {
        "mode": mode,
        "pages": list(valid),
        "path": str(path),
        "cols": cols,
        "width": canvas.width,
        "height": canvas.height,
        "page_px": per_page,
    }
    del canvas
    return [image_payload]


@tool(
    name="render_page",
    summary="把真值 PDF 的页渲染成 PNG 供多模态模型看版式（可裁切/拼图/缩略图墙/二值化）："
            "mode=page 每页一张 / stitch 多页平铺一张 / contact 缩略图墙（标页码）；"
            "bbox 用页内归一化坐标 0..1；mode=artifact读取EPUB/MD/TeX实际引用图片像素，无需PDF",
    params={
        "pages": {"type": "list[int]", "required": False,
                  "desc": "1-based 页码列表（越界页软失败：跳过并记 page_out_of_range）"},
        "dpi": {"type": "int", "required": False, "default": 150,
                "desc": "渲染分辨率 36..600（默认 150；越大字越清楚、越占内存）"},
        "bbox": {"type": "list[float]", "required": False,
                 "desc": "可选裁切区域 [x0,y0,x1,y1]，页内归一化坐标 0..1（左上原点、y 向下，"
                         "与 popo block bbox 同口径；不是磅值），用于放大页眉条带/章首框等局部"},
        "mode": {"type": "str", "required": False, "default": "page",
                 "enum": ["page", "stitch", "contact", "artifact"],
                 "desc": "page=每页一张；stitch=多页平铺一张（目录对开/页眉条带）；"
                         "contact=缩略图墙；artifact=主成品实际引用图片，给artifact_format/src，EPUB还需file；不接受PDF页图参数"},
        "cols": {"type": "int", "required": False,
                 "desc": "仅 stitch/contact：列数（stitch 默认 2，contact 默认 4；1..8）"},
        "binarize": {"type": "bool", "required": False, "default": False,
                     "desc": "true=灰度+Otsu 阈值二值化（扫描件发灰时字更明显；可能吃掉细笔画/"
                             "装饰框，核对版式请用 false 看原图）"},
        "out_dir": {"type": "str", "required": False,
                    "desc": "图片输出目录（相对路径按 run_dir 解析；缺省 <run_dir>/_bca_previews/<ts>/）"},
        "artifact_format": {"type":"str","required":False,"enum":["epub","md","tex"],"desc":"仅mode=artifact：实际成品格式，不需要PDF"},
        "file": {"type":"str","required":False,"desc":"仅artifact EPUB：精确XHTML成员名"},
        "src": {"type":"str","required":False,"desc":"仅artifact：主成品/XHTML实际图片引用原串；非任意路径"},
    },
    returns={
        "asset": "artifact模式：原资产身份、sha256/bytes/width/height；images为可缩放PNG预览，SHA不同不能混称",
        "pdf": "str：真值 PDF 绝对路径",
        "page_count": "int：PDF 总页数",
        "mode": "str：page|stitch|contact（回显）",
        "dpi": "int：请求的 dpi（回显）",
        "bbox": "list[float]|null：本次裁切 bbox（回显）",
        "binarize": "bool：是否二值化（回显）",
        "out_dir": "str：图片输出目录绝对路径",
        "images": "list[{mode, pages, path, width, height, cols?, page_px}]；"
                  "page_px=list[{page, width, height, dpi}] 是每页在产物图里的有效像素"
                  "（小字/脚注判读建议长边 ≥800px）",
        "notes": "list[str]：越界页/降 dpi 等说明（越界页软失败不崩）",
    },
    tags=("render", "image", "read"),
)
def render_page(ctx, params):
    if params.get('mode') == 'artifact':
        if any(k in params for k in {'pages','dpi','bbox','binarize','cols'}):
            raise BcaError('artifact模式不接受PDF页图参数')
        from .artifact_read import preview_image
        return preview_image(ctx,params)
    if any(k in params for k in {'artifact_format','file','src'}):
        raise BcaError('成品图片参数仅适用于mode=artifact')
    Image, _ImageDraw = _render_pillow()
    mode = _render_page_mode(params)
    pages = _render_page_pages(params)
    dpi = _render_page_dpi(params)
    bbox = _render_page_bbox(params)
    binarize = params.get("binarize", False)
    if not isinstance(binarize, bool):
        raise BcaError("binarize 必须是 bool（true/false）")
    cols = _render_page_cols(params, mode, len(pages))
    out_dir = _render_page_out_dir(ctx, params)
    pdf_path = ctx.ensure_pdf()
    doc = open_pdf(pdf_path)
    try:
        page_count = doc.page_count
        notes = []
        valid = [page for page in pages if 1 <= page <= page_count]
        for page in pages:
            if page < 1 or page > page_count:
                notes.append("page {} 越界（page_out_of_range；PDF 共 {} 页），已跳过".format(
                    page, page_count))
        if not valid:
            return {
                "pdf": str(pdf_path),
                "page_count": page_count,
                "mode": mode,
                "dpi": dpi,
                "bbox": bbox,
                "binarize": binarize,
                "out_dir": str(out_dir),
                "images": [],
                "notes": notes + ["没有可渲染的有效页（全部越界），未生成图片"],
            }
        if mode == "page":
            images = _render_page_files_mode(
                doc, valid, page_count, dpi, bbox, binarize, out_dir,
                notes)
        else:
            # cols 已按 len(pages) 截断；valid 可能更少（越界页），再截一次
            cols = max(1, min(cols, len(valid)))
            images = _render_page_grid_mode(
                doc, valid, dpi, bbox, binarize, out_dir, notes, mode, cols)
    finally:
        doc.close()
    notes.append(
        "共 {} 页；每页有效像素见 images[].page_px（dpi 是产物实际比例尺；"
        "小字/脚注判读建议长边 ≥800px，不够就降低单图页数或提高 dpi）".format(
            len(valid)))
    if binarize:
        notes.append("binarize=true：已灰度+Otsu 阈值二值化（可能吃掉细笔画/装饰框；"
                     "核对版式请用 binarize=false 看原图）")
    return {
        "pdf": str(pdf_path),
        "page_count": page_count,
        "mode": mode,
        "dpi": dpi,
        "bbox": bbox,
        "binarize": binarize,
        "out_dir": str(out_dir),
        "images": images,
        "notes": notes,
    }

