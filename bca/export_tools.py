"""export_tools.py — 平行导出刷新：refresh_exports（md/tex 与当前结构/块表同口径重建）。

第一场遗留：修完 structure/popo 后只重渲染了 EPUB，md/tex 仍是旧产物。
本工具用官方 stage3_export.export_book 从磁盘重读 structure.json / popo_blocks.json /
Stage1 缓存重新导出，并把产物摆成交付布局 <workdir>/md/、<workdir>/tex/（含 images/）。

纪律：
- dry_run 默认 true，只报告现状与将要导出的格式；
- 真写先把现有 md/tex 目录复制归档到 <run_dir>/archive/exports_<ts>/（可回滚），
  再导出；导出失败旧目录不动；
- 只碰 md/tex（+其 images）；不碰 structure/popo/epub；不碰 exam/真实 run 之外的东西；
- 导出前确保 <workdir>/cover.jpg 就位（旧 md/tex 封面优先，其次真值 PDF 首页提取；
  标记为临时文件，导出成功后清理），否则 md/tex 会丢封面行；两路都无则不猜、继续导出；
- 成功/失败都写审计记录（record_action）。
"""

from __future__ import annotations

import logging
import shutil
import sys
import time
from pathlib import Path

from .context import BcaError
from .registry import tool
from .safety_tools import create_snapshot

_REPO_ROOT = Path(__file__).resolve().parents[1]
_EXPORT_LOGGER = "stage3_export"
_LOG_TAIL_LIMIT = 20
_FORMAT_CHOICES = ("md", "tex")
_FORMAT_DIR = {"md": "md", "tex": "tex"}
_BACKUP_FILES = ("structure.json", "popo_blocks.json")


# ── 参数/环境小工具 ────────────────────────────────────────────

def _require_str(params, key, default=None):
    value = params.get(key, default)
    if value is None:
        raise BcaError("缺少必填参数: {}".format(key))
    if not isinstance(value, str):
        raise BcaError("{} 必须是字符串".format(key))
    value = value.strip()
    if not value:
        raise BcaError("{} 不能为空".format(key))
    return value


def _get_bool(params, key, default):
    value = params.get(key, default)
    if not isinstance(value, bool):
        raise BcaError("{} 必须是 bool（true/false）".format(key))
    return value


def _tolerant_bool(params, key, default):
    """bool 参数容忍 "true"/"false" 字符串（CLI 传 JSON 时常见）。"""
    value = params.get(key, default)
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in ("true", "1", "yes", "on"):
            return True
        if lowered in ("false", "0", "no", "off"):
            return False
    raise BcaError("{} 必须是 bool（true/false）".format(key))


def _load_stage3_export():
    try:
        import stage3_export as module
        return module
    except ImportError:
        pass
    except Exception as exc:  # noqa: BLE001
        raise BcaError("加载 stage3_export 失败: {}: {}".format(
            type(exc).__name__, exc))
    if str(_REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(_REPO_ROOT))
    try:
        import stage3_export as module
        return module
    except Exception as exc:  # noqa: BLE001
        raise BcaError(
            "无法加载 stage3_export: {}: {}（需在仓库根目录运行）".format(
                type(exc).__name__, exc))


def _load_stage3_epub():
    """懒加载 stage3_epub（只为 _extract_cover_image 用；失败由调用方静默降级）。"""
    try:
        import stage3_epub as module
        return module
    except ImportError:
        pass
    except Exception:  # noqa: BLE001
        return None
    if str(_REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(_REPO_ROOT))
    try:
        import stage3_epub as module
        return module
    except Exception:  # noqa: BLE001
        return None


# ── 封面就位（export_markdown/_copy_images 只认 <workdir>/cover.jpg） ──

def _existing_cover_in_formats(workdir):
    """旧产物里的封面文件：md/images/cover.jpg 优先，其次 tex/images/cover.jpg。"""
    workdir = Path(workdir)
    for fmt in ("md", "tex"):
        candidate = workdir / _FORMAT_DIR[fmt] / "images" / "cover.jpg"
        if candidate.is_file():
            return fmt, candidate
    return None, None


def _would_provide_cover(ctx):
    """dry_run：报告封面来源（不写盘）。"""
    if (ctx.workdir / "cover.jpg").is_file():
        return "existing_root"
    fmt, _path = _existing_cover_in_formats(ctx.workdir)
    if fmt is not None:
        return "existing_md"
    if ctx.pdf_path is not None and Path(ctx.pdf_path).is_file():
        return "pdf"
    return None


def _provide_cover(ctx):
    """导出前确保 <workdir>/cover.jpg 存在。

    Returns:
        (cover_info, temp_cover_path_or_none)
        - 已存在根级 cover.jpg -> 不动作（source='existing_root'，temp=None）
        - 复用旧 md/tex images/cover.jpg -> 复制到根级（source='existing_md'，temp=路径）
        - 从真值 PDF 首页提取 -> （source='pdf'，temp=路径）
        - 都没有/提取失败 -> 不猜，继续导出（provided=False，source=None）
    """
    root_cover = ctx.workdir / "cover.jpg"
    if root_cover.is_file():
        return {"provided": True, "source": "existing_root"}, None

    fmt, candidate = _existing_cover_in_formats(ctx.workdir)
    if candidate is not None:
        try:
            shutil.copy2(str(candidate), str(root_cover))
            return {"provided": True, "source": "existing_md"}, root_cover
        except OSError:
            pass  # 静默降级到 PDF

    pdf_path = ctx.pdf_path
    if pdf_path is not None and Path(pdf_path).is_file():
        module = _load_stage3_epub()
        if module is not None:
            try:
                module._extract_cover_image(str(pdf_path), str(ctx.workdir))
            except Exception:  # noqa: BLE001 —— 内部函数，失败静默降级
                pass
            if root_cover.is_file():
                return {"provided": True, "source": "pdf"}, root_cover
    return {"provided": False, "source": None}, None


def _remove_temp_cover(temp_cover):
    """清理本工具创建的临时 <workdir>/cover.jpg（已存在的不动）。"""
    if temp_cover is None:
        return
    try:
        if Path(temp_cover).is_file():
            Path(temp_cover).unlink()
    except OSError:
        pass


_COVER_NOTE = ("封面不可用：旧 md/tex 无 images/cover.jpg，且无可提取的真值 PDF"
               "（或提取失败）；导出继续，但 md/tex 无封面行（不猜）")


class _ListLogHandler(logging.Handler):
    def __init__(self):
        super().__init__()
        self.lines = []

    def emit(self, record):
        try:
            self.lines.append(self.format(record))
        except Exception:  # noqa: BLE001
            pass


def _unique_archive_dir(ctx):
    stamp = time.strftime("%Y%m%d-%H%M%S")
    archive_dir = ctx.archive_dir / "exports_{}".format(stamp)
    index = 1
    while archive_dir.exists():
        index += 1
        archive_dir = ctx.archive_dir / "exports_{}-{}".format(stamp, index)
    return archive_dir


def _dir_state(root):
    """dry_run 用：报告目录现状（不递归，避免巨量条目）。"""
    root = Path(root)
    if not root.is_dir():
        return {"exists": False, "entries": [], "bytes": 0}
    entries = []
    total = 0
    for child in sorted(root.iterdir()):
        if child.is_file():
            size = child.stat().st_size
            total += size
            entries.append({"name": child.name, "bytes": size})
        else:
            entries.append({"name": child.name, "dir": True})
    return {"exists": True, "entries": entries, "bytes": total}


# ── 产物摆放 / 清理 / 回滚 ─────────────────────────────────────

def _place_format(workdir, fmt, produced_paths, archive_dir, archived_formats):
    """把 export_book 的根级产物摆成交付布局 <workdir>/<fmt>/（含 images/）。

    布局口径与 pipeline._deliver 一致：单个分章 bundle 平铺，多产物各占子目录。
    """
    dest = workdir / _FORMAT_DIR[fmt]
    if dest.exists():
        shutil.rmtree(str(dest))
    dest.mkdir(parents=True)
    flatten = len(produced_paths) <= 1
    placed = []
    for raw_path in produced_paths:
        path = Path(raw_path)
        if path.is_dir():
            if flatten:
                for child in list(path.iterdir()):
                    target = dest / child.name
                    if target.exists():
                        if target.is_dir():
                            shutil.rmtree(str(target))
                        else:
                            target.unlink()
                    shutil.move(str(child), str(target))
                    placed.append(str(target))
            else:
                target = dest / path.name
                shutil.move(str(path), str(target))
                placed.append(str(target))
        else:
            target = dest / path.name
            shutil.move(str(path), str(target))
            placed.append(str(target))

    # 导出器在 workdir 根生成 images/（引擎图片 + 若有根 cover.jpg）；复制进格式目录
    root_images = workdir / "images"
    images_dest = dest / "images"
    if root_images.is_dir():
        images_dest.mkdir(parents=True, exist_ok=True)
        for child in root_images.iterdir():
            if child.is_file():
                shutil.copy2(str(child), str(images_dest / child.name))
    # 封面回填：新导出没有根 cover.jpg 时，从旧归档恢复（封面不随正文刷新变化）
    cover_dest = images_dest / "cover.jpg"
    if not cover_dest.is_file():
        for other_fmt in archived_formats:
            candidate = archive_dir / _FORMAT_DIR[other_fmt] / "images" / "cover.jpg"
            if candidate.is_file():
                shutil.copy2(str(candidate), str(cover_dest))
                break
    return placed


def _cleanup_root_products(workdir, produced_raw, root_images_existed):
    """清掉 export_book 留在 workdir 根级的原始导出（与 pipeline._cleanup_root_exports 同口径）。"""
    for paths in produced_raw.values():
        for raw_path in paths:
            path = Path(raw_path)
            try:
                if path.is_dir():
                    shutil.rmtree(str(path))
                elif path.is_file():
                    path.unlink()
            except OSError:
                pass
    if root_images_existed:
        return
    root_images = workdir / "images"
    if root_images.is_dir():
        try:
            shutil.rmtree(str(root_images))
        except OSError:
            pass


def _restore_archived_dirs(workdir, archive_dir, archived_formats):
    """摆放失败时把旧 md/tex 从归档复制回去（尽力而为，失败方向=不丢旧产物）。"""
    if archive_dir is None:
        return
    for fmt in archived_formats:
        src = archive_dir / _FORMAT_DIR[fmt]
        if not src.is_dir():
            continue
        dest = workdir / _FORMAT_DIR[fmt]
        try:
            if dest.exists():
                shutil.rmtree(str(dest))
            shutil.copytree(str(src), str(dest))
        except OSError:
            pass


# ── refresh_exports ───────────────────────────────────────────

@tool(
    name="refresh_exports",
    summary="结构/块表改动后按当前内容重新导出 md/tex（旧目录先归档，可回滚）",
    params={
        "formats": {"type": "list[str]", "required": False,
                    "desc": "要刷新的格式，默认 ['md','tex']"},
        "dry_run": {"type": "bool", "required": False,
                    "desc": "true 只报告现状不写盘（默认 true）"},
        "md_split": {"type": "bool", "required": False,
                     "desc": "Markdown 按章拆分（index.md+chapters/），默认 false"},
        "md_dialect": {"type": "str", "required": False,
                       "desc": "Markdown 方言 gfm|pandoc，默认 gfm"},
        "tex_full": {"type": "bool", "required": False,
                     "desc": "TeX 完整可编译文档，默认 true"},
        "export_lang": {"type": "str", "required": False,
                        "desc": "导出语言 auto|orig|trans|both，默认 orig"},
        "trans_lang": {"type": "str", "required": False,
                       "desc": "译文语言后缀（默认 zh）"},
    },
    returns={
        "dry_run": "bool",
        "formats": "list[str]",
        "produced": "dict fmt -> list[产物路径]（真写时）",
        "archived": "str|null 旧 md/tex 归档目录",
        "backup": "str|null 快照名",
        "log_tail": "list[str] stage3_export 最后约 20 行日志",
        "cover": "{provided: bool, source: 'existing_md'|'pdf'|'existing_root'|null}",
        "would_provide_cover": "str|null（dry_run：封面将取自哪里）",
        "note": "str（仅封面不可用时）",
    },
    tags=("export", "write"),
)
def refresh_exports(ctx, params):
    raw_formats = params.get("formats", ["md", "tex"])
    if not isinstance(raw_formats, list) or not raw_formats:
        raise BcaError("formats 必须是非空字符串数组")
    formats = []
    for fmt in raw_formats:
        if not isinstance(fmt, str) or fmt.strip() not in _FORMAT_CHOICES:
            raise BcaError("formats 只允许 md/tex，收到: {!r}".format(fmt))
        fmt = fmt.strip()
        if fmt not in formats:
            formats.append(fmt)
    dry_run = _get_bool(params, "dry_run", True)
    md_split = _tolerant_bool(params, "md_split", False)
    tex_full = _tolerant_bool(params, "tex_full", True)
    md_dialect = _require_str(params, "md_dialect", "gfm")
    if md_dialect not in ("gfm", "pandoc"):
        raise BcaError("md_dialect 只允许 gfm/pandoc，收到 {!r}".format(md_dialect))
    export_lang = _require_str(params, "export_lang", "orig")
    if export_lang not in ("auto", "orig", "trans", "both"):
        raise BcaError("export_lang 只允许 auto/orig/trans/both，收到 {!r}".format(
            export_lang))
    trans_lang = _require_str(params, "trans_lang", "zh")

    structure = ctx.structure
    metadata = structure.get("metadata")
    title = metadata.get("title") if isinstance(metadata, dict) else None
    title = title if isinstance(title, str) and title.strip() else ctx.book
    engine = structure.get("engine", "")

    module = _load_stage3_export()
    safe_stem = module._safe_stem(_safe_name(title))
    expected = {}
    if "md" in formats:
        expected["md"] = safe_stem + ("_md" if md_split else ".md")
    if "tex" in formats:
        expected["tex"] = safe_stem + ".tex"

    if dry_run:
        would_provide = _would_provide_cover(ctx)
        payload = {
            "dry_run": True,
            "formats": formats,
            "book": title,
            "engine": engine,
            "existing": {fmt: _dir_state(ctx.workdir / _FORMAT_DIR[fmt])
                         for fmt in formats},
            "expected": expected,
            "options": {"md_split": md_split, "md_dialect": md_dialect,
                        "tex_full": tex_full, "export_lang": export_lang,
                        "trans_lang": trans_lang},
            "produced": {},
            "archived": None,
            "backup": None,
            "log_tail": [],
            "cover": {"provided": False, "source": None},
            "would_provide_cover": would_provide,
        }
        if would_provide is None:
            payload["note"] = _COVER_NOTE
        return payload

    # 1) 旧 md/tex 复制归档（不移动：导出失败时旧目录保持原样）
    archive_dir = None
    archived_formats = []
    for fmt in formats:
        source_dir = ctx.workdir / _FORMAT_DIR[fmt]
        if not source_dir.is_dir():
            continue
        if archive_dir is None:
            archive_dir = _unique_archive_dir(ctx)
        try:
            archive_dir.mkdir(parents=True, exist_ok=True)
            shutil.copytree(str(source_dir),
                            str(archive_dir / _FORMAT_DIR[fmt]))
        except OSError as exc:
            raise BcaError(
                "归档旧 {} 目录失败: {}: {}（未导出，旧目录未改动）".format(
                    fmt, source_dir, exc))
        archived_formats.append(fmt)

    # 2) 快照结构/块表（记录本次导出输入，便于回滚/审计）
    snapshot = create_snapshot(ctx, label="refresh_exports",
                               files=list(_BACKUP_FILES))

    # 3) 封面就位：export_markdown/_copy_images 只认 <workdir>/cover.jpg；
    #    render_epub 已把根级 cover.jpg 归档走，不补这一步 md/tex 会丢封面行
    cover_info, temp_cover = _provide_cover(ctx)

    # 4) 调官方导出器（日志采集）
    log_handler = _ListLogHandler()
    log_handler.setFormatter(logging.Formatter("%(levelname)s %(message)s"))
    export_logger = logging.getLogger(_EXPORT_LOGGER)
    old_level = export_logger.level
    level_changed = export_logger.getEffectiveLevel() > logging.INFO
    if level_changed:
        export_logger.setLevel(logging.INFO)
    export_logger.addHandler(log_handler)
    root_images_existed = (ctx.workdir / "images").is_dir()
    try:
        produced_raw = module.export_book(
            str(ctx.workdir), set(formats),
            md_split=md_split, md_dialect=md_dialect, tex_full=tex_full,
            export_lang=export_lang, trans_lang=trans_lang)
    except Exception as exc:  # noqa: BLE001 —— 导出失败必须说明归档位置，不吞
        log_tail = list(log_handler.lines[-_LOG_TAIL_LIMIT:])
        _remove_temp_cover(temp_cover)
        raise BcaError(
            "导出失败（旧 md/tex 已归档到 {}，旧目录未改动）: {}: {}；"
            "日志尾部: {}".format(
                archive_dir if archive_dir else "无旧目录可归档",
                type(exc).__name__, exc,
                " | ".join(log_tail[-5:]) or "无"))
    finally:
        export_logger.removeHandler(log_handler)
        if level_changed:
            export_logger.setLevel(old_level)
    log_tail = list(log_handler.lines[-_LOG_TAIL_LIMIT:])

    # 5) 校验产物并摆成交付布局（失败则从归档恢复旧目录）
    produced = {}
    try:
        for fmt in formats:
            paths = produced_raw.get(fmt) or []
            if not paths:
                raise BcaError("export_book 未返回 {} 产物".format(fmt))
            checked = []
            for raw_path in paths:
                path = Path(raw_path)
                if not path.exists():
                    raise BcaError("导出产物不存在: {}".format(path))
                checked.append(path)
            produced[fmt] = _place_format(
                ctx.workdir, fmt, checked, archive_dir, archived_formats)
        for fmt, paths in produced.items():
            if not paths:
                raise BcaError("{} 产物为空".format(fmt))
        _cleanup_root_products(ctx.workdir, produced_raw, root_images_existed)
        _remove_temp_cover(temp_cover)
    except (BcaError, OSError) as exc:
        _restore_archived_dirs(ctx.workdir, archive_dir, archived_formats)
        _remove_temp_cover(temp_cover)
        raise BcaError(
            "导出产物摆放失败，已尽力恢复旧目录（归档: {}）: {}".format(
                archive_dir if archive_dir else "无", exc))

    ctx.record_action(
        "refresh_exports", {"formats": formats, "md_split": md_split,
                            "md_dialect": md_dialect, "tex_full": tex_full,
                            "export_lang": export_lang},
        "刷新导出 {}（{}）".format("/".join(formats), ctx.book),
        extra={"archive_dir": str(archive_dir) if archive_dir else None,
               "snapshot": snapshot["snapshot"],
               "produced": {fmt: len(paths) for fmt, paths in produced.items()}})
    result = {"dry_run": False, "formats": formats, "produced": produced,
              "archived": str(archive_dir) if archive_dir else None,
              "backup": snapshot["snapshot"], "written": True,
              "backup_dir": snapshot["dir"], "log_tail": log_tail,
              "cover": cover_info}
    if not cover_info.get("provided"):
        result["note"] = _COVER_NOTE
    return result


def _safe_name(name):
    """书名里的路径分隔符先粗清一遍（_safe_stem 只在本工具算期望名时用）。"""
    return str(name).replace("/", "_").replace("\\", "_")
