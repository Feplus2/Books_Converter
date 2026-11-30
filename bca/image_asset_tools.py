"""image_asset_tools.py — 图片资产与表格图片兜底（阶段1，2026-10-31）。

工具面（2026-11-01 工具合并 35→30 后 3 个，全部失败方向=不动作）：
- pdf_crop_image：真值 PDF 指定页 + 页内归一化 bbox → PNG 资产存 <workdir>/assets/；
  可多页纵向 stitch（只允许同宽拼接，宽不同 -> BcaError 不动作）。
- popo_insert(mode=image) 的 image 插入实现（原 popo_insert_image 工具已并入
  mutate_tools.popo_insert；本模块只保留 insert_image_impl 实现函数，不再单独注册工具）：
  插入 image 块（+ 可选 image_caption 块），dry_run 默认 true / 真写前自动快照 /
  审计日志 / 页码/锚点/asset 越界校验。
- table_fallback_mark：把 table 块（可跨页续表）按块 bbox 裁成图片资产，
  在块上写 render_as_image 标记（供阶段2渲染层三格式输出该图）；
  多块跨页时纵向 stitch 成一张资产。
- table_complexity_scan：只读评估 table 块复杂度（列数/合并/多层表头/表内嵌图/
  框线字符/单元格文字/行列不齐/跨页续表），输出 fallback_candidates
  （verdict=fallback|restorable|review），失败方向=少报（只报有信号的表）。

纪律（与其它 BCA 写工具一致）：
- 写操作 dry_run 默认 true；真写前自动快照 popo_blocks.json；审计写
  <run_dir>/bca_actions.jsonl；
- 失败方向 = 不动作：参数/边界/数据异常一律 BcaError，且一条都不写；
- 资产只落在 <workdir>/assets/；asset 必须是 workdir 内相对 posix 路径
  （禁绝对路径、禁 .. 逃逸）；重名自动加 -2/-3 后缀，绝不覆盖既有资产；
- 新增资产不是覆盖式改写，故不需要 backup；popo_blocks 写操作仍拍快照。

字段口径（阶段2渲染层接口）：
- image 块：type="image" + asset（相对 workdir 的 posix 路径，如 assets/x.png）
  + bbox + page；content=null；兼容既有 source_id -> content_list img_path 路径。
- table 兜底：块字段 render_as_image = {
      "asset": str, "pages": [int], "source": "pdf_crop",
      "block_ids": [int], "primary_block_id": int, "dpi": int,
      "bboxes": [[x0,y0,x1,y1], ...], "width": int, "height": int,
      "created": str, "reason": str, "evidence": str }
  渲染层应按 primary_block_id 只渲染一次该资产（其余同组块跳过）。
"""

from __future__ import annotations

import copy
import hashlib
import io
import math
import os
import re
import time
from pathlib import Path

from .context import BcaError, write_json_atomic
from .mutate_tools import _index_blocks
from .pdf_tools import (open_pdf, optional_bool, optional_int, optional_str,
                        required_str)
from .registry import tool
from .safety_tools import create_snapshot

_POPO_NAME = "popo_blocks.json"
_ASSET_DIR_NAME = "assets"
_ASSET_REL_PREFIX = _ASSET_DIR_NAME + "/"

_DPI_DEFAULT = 200
_DPI_MIN = 36
_DPI_MAX = 400
_GAP_DEFAULT = 0
_GAP_MAX = 64

_MAX_CROP_PAGES = 32
_MAX_CROP_PIXELS = 20_000_000      # 单次裁图（跨页 stitch 前每页）像素上限
_MAX_STITCH_PIXELS = 40_000_000    # 纵向 stitch 画布像素上限
_MAX_INSERT_ITEMS = 20
_MAX_FALLBACK_BLOCKS = 20
_MAX_CAPTION_CHARS = 500

_IMAGE_INSERT_FIELDS = ("page", "asset", "bbox", "caption",
                        "before_id", "after_id", "position")
_INSERT_POSITIONS = ("start", "end")
_FALLBACK_FIELDS = ("render_as_image",)

#: 复杂框线字符（中文/英文排版常见的制表符与方块绘制字符）
_BORDER_CHARS = set(
    "─━│┃┄┅┆┇┈┉┊┋┌┍┎┏┐┑┒┓└┕┖┗┘┙┚┛├┝┞┟┠┡┢┣┤┥┦┧┨┩┪┫┬┭┮┯┰┱┲┳"
    "┴┵┶┷┸┹┺┻┼┽┾┿╀╁╂╃╄╅╆╇╈╉╊╋╔╗╚╝╠╣╦╩╬═║╒╓╕╖╘╙╛╜╞╟╡╢"
    "╤╥╧╨╪╫"
)

_TIME_FMT = "%Y-%m-%dT%H:%M:%S%z"


# ── 基础小工具 ──────────────────────────────────────────────────

def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _now_iso():
    return time.strftime(_TIME_FMT)


def _sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _pillow():
    try:
        from PIL import Image
    except Exception as exc:  # noqa: BLE001 —— 缺依赖是可控失败；不猜
        raise BcaError("缺少 Pillow（裁图/stitch 需要）：{}: {}".format(
            type(exc).__name__, exc))
    return Image


def _pillow_open(path):
    """打开图片读尺寸；失败 -> BcaError（asset 不是可解码图片）。"""
    Image = _pillow()
    try:
        with Image.open(str(path)) as image:
            image.load()
            width, height = image.size
    except Exception as exc:  # noqa: BLE001
        raise BcaError("asset 不是可解码图片 {}: {}: {}".format(
            path, type(exc).__name__, exc))
    return width, height


def _parse_bbox(raw, prefix="bbox", clamp=False):
    """解析页内归一化 bbox -> ([x0,y0,x1,y1], clamped)。

    clamp=True 时先把各坐标夹到 0..1（任务口径：归一化坐标 clamp 到 0..1），
    clamp 后仍须 x1>x0、y1>y0；clamp=False 时坐标越界直接拒绝（数据几何不可信）。
    """
    if not isinstance(raw, (list, tuple)) or len(raw) != 4:
        raise BcaError(
            "{} 必须是 4 个数字的数组 [x0,y0,x1,y1]（页内归一化 0..1），收到 {!r}".format(
                prefix, raw))
    coords = []
    for value in raw:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise BcaError(
                "{} 必须是 4 个数字 [x0,y0,x1,y1]（页内归一化 0..1），收到 {!r}".format(
                    prefix, raw))
        number = float(value)
        if not math.isfinite(number):
            raise BcaError("{} 含非有限数值 {!r}".format(prefix, value))
        coords.append(number)
    clamped = False
    if clamp:
        adjusted = [min(1.0, max(0.0, value)) for value in coords]
        clamped = any(abs(a - b) > 1e-12 for a, b in zip(adjusted, coords))
        coords = adjusted
    else:
        out_of_range = [value for value in coords if value < 0.0 or value > 1.0]
        if out_of_range:
            raise BcaError(
                "{} 使用页内归一化坐标 0..1（与 popo block bbox 同口径，不是磅值）："
                "越界值 {}".format(prefix, out_of_range))
    x0, y0, x1, y1 = coords
    if x1 <= x0 or y1 <= y0:
        raise BcaError("{} 必须 x1>x0 且 y1>y0，收到 {}".format(prefix, coords))
    return coords, clamped


def _parse_dpi(params):
    dpi = optional_int(params, "dpi", _DPI_DEFAULT)
    if dpi < _DPI_MIN or dpi > _DPI_MAX:
        raise BcaError("dpi 必须在 {}..{} 之间（默认 {}），收到 {}".format(
            _DPI_MIN, _DPI_MAX, _DPI_DEFAULT, dpi))
    return dpi


def _parse_gap(params):
    gap = optional_int(params, "gap", _GAP_DEFAULT, minimum=0)
    if gap > _GAP_MAX:
        raise BcaError("gap 不能大于 {}（页间白缝像素），收到 {}".format(
            _GAP_MAX, gap))
    return gap


def _parse_padding(params):
    raw = params.get("padding")
    if raw is None:
        return 0.0
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        raise BcaError("padding 必须是数字（归一化外扩，0..0.1），收到 {!r}".format(raw))
    value = float(raw)
    if not math.isfinite(value) or value < 0.0 or value > 0.1:
        raise BcaError("padding 必须在 0..0.1 之间（归一化坐标），收到 {!r}".format(raw))
    return value


def _parse_crop_pages(params):
    """pdf_crop_image 的页码：page 与 pages 二选一，pages 按给定顺序 stitch。"""
    has_page = "page" in params and params.get("page") is not None
    has_pages = "pages" in params and params.get("pages") is not None
    if has_page and has_pages:
        raise BcaError("page 与 pages 只能给一个（多页 stitch 用 pages）")
    if not has_page and not has_pages:
        raise BcaError("缺少页码：page（单页）或 pages（多页 stitch）必填其一")
    if has_page:
        page = params.get("page")
        if not _is_int(page):
            raise BcaError("page 必须是整数（1-based 页码），收到 {!r}".format(page))
        pages = [page]
    else:
        raw = params.get("pages")
        if not isinstance(raw, list) or not raw:
            raise BcaError("pages 必须是非空整数数组（1-based 页码，按给定顺序 stitch）")
        pages = []
        for item in raw:
            if not _is_int(item):
                raise BcaError("pages 必须是整数数组，收到 {!r}".format(item))
            if item not in pages:
                pages.append(item)
    if len(pages) > _MAX_CROP_PAGES:
        raise BcaError("一次最多裁 {} 页（收到 {} 页），请分批 stitch".format(
            _MAX_CROP_PAGES, len(pages)))
    return pages


def _parse_id_list(raw, key, prefix="", max_items=None):
    if not isinstance(raw, list) or not raw:
        raise BcaError("{} 必须是非空整数数组".format(key))
    ids = []
    seen = set()
    for item in raw:
        if not _is_int(item):
            raise BcaError("{} 必须是整数数组，收到 {!r}".format(key, item))
        if item in seen:
            raise BcaError("{} 有重复 id: {}".format(key, item))
        seen.add(item)
        ids.append(item)
    if max_items is not None and len(ids) > max_items:
        raise BcaError("{} 单次最多 {} 个（收到 {} 个）".format(
            key, max_items, len(ids)))
    return ids


# ── 资产路径 ────────────────────────────────────────────────────

def _sanitize_asset_name(raw):
    """out_name -> 安全 PNG 文件名（不含路径）。"""
    if not isinstance(raw, str) or not raw.strip():
        raise BcaError("out_name 必须是非空字符串（PNG 文件名，不含路径）")
    name = raw.strip()
    if "/" in name or "\\" in name:
        raise BcaError(
            "out_name 只能是文件名（不含路径；资产固定存 <workdir>/assets/），收到 {!r}".format(
                raw))
    if name in (".", "..") or ".." in name:
        raise BcaError("out_name 不能含 '..'，收到 {!r}".format(raw))
    name = re.sub(r'[<>:"|?*\x00-\x1f]', "_", name).strip(" .")
    if not name:
        raise BcaError("out_name 清洗后为空，拒绝执行")
    suffix = Path(name).suffix.lower()
    if suffix == "":
        name += ".png"
    elif suffix != ".png":
        raise BcaError("本工具只输出 PNG：out_name 后缀必须是 .png 或省略，收到 {!r}".format(
            raw))
    if not Path(name).stem.strip(" ."):
        raise BcaError("out_name 主干为空，拒绝执行: {!r}".format(raw))
    return name


def _asset_target(ctx, name):
    """资产名 -> (相对 workdir 的 posix 路径, 绝对路径, assets 目录)。"""
    asset_dir = (ctx.workdir / _ASSET_DIR_NAME).resolve()
    target = (asset_dir / name).resolve()
    try:
        target.relative_to(ctx.workdir.resolve())
    except ValueError:
        raise BcaError("asset 路径逃逸出 workdir，拒绝执行: {!r}".format(name))
    if target.parent != asset_dir:
        raise BcaError("asset 路径非法（必须直接位于 assets/ 下）: {!r}".format(name))
    return _ASSET_REL_PREFIX + name, target, asset_dir


def _unique_asset_name(ctx, name):
    """重名自动加 -2/-3 后缀（绝不覆盖既有资产）。返回 (实际名, 是否加了后缀)。"""
    asset_dir = (ctx.workdir / _ASSET_DIR_NAME).resolve()
    stem, suffix = os.path.splitext(name)
    candidate = name
    index = 1
    while (asset_dir / candidate).exists():
        index += 1
        candidate = "{}-{}{}".format(stem, index, suffix)
    return candidate, candidate != name


def _validate_asset_rel(ctx, raw):
    """校验 asset 参数：workdir 内相对路径且存在、可解码图片。返回 (rel, path, w, h)。"""
    if not isinstance(raw, str) or not raw.strip():
        raise BcaError("asset 必须是非空字符串（相对 workdir 的路径，如 assets/x.png）")
    text = raw.strip().replace("\\", "/")
    if os.path.isabs(text) or Path(text).is_absolute():
        raise BcaError("asset 必须是相对 workdir 的路径（不能是绝对路径）: {!r}".format(raw))
    parts = Path(text).parts
    if any(part == ".." for part in parts):
        raise BcaError("asset 不允许包含 '..'（禁止逃逸 workdir）: {!r}".format(raw))
    rel = os.path.normpath(text).replace(os.sep, "/")
    if rel in (".", "") or rel.startswith("../"):
        raise BcaError("asset 路径非法: {!r}".format(raw))
    target = (ctx.workdir / rel).resolve()
    try:
        target.relative_to(ctx.workdir.resolve())
    except ValueError:
        raise BcaError("asset 路径逃逸出 workdir，拒绝执行: {!r}".format(raw))
    if not target.is_file():
        raise BcaError("asset 不存在或不是文件: {}（相对 workdir: {}）".format(
            target, rel))
    width, height = _pillow_open(target)
    return rel, target, width, height


# ── 裁图实现（PyMuPDF + Pillow，与 render_page 同口径）──────────

def _page_clip(page, bbox):
    import fitz
    rect = page.rect
    return fitz.Rect(
        rect.x0 + bbox[0] * rect.width,
        rect.y0 + bbox[1] * rect.height,
        rect.x0 + bbox[2] * rect.width,
        rect.y0 + bbox[3] * rect.height,
    )


def _render_crop(doc, page_no, bbox, dpi):
    """渲染一页的归一化 bbox 区域 -> (PIL RGB Image, 像素 w, h, 有效 dpi)。"""
    import fitz
    Image = _pillow()
    page_count = doc.page_count
    if page_no < 1 or page_no > page_count:
        raise BcaError("page {} 越界（page_out_of_range；PDF 共 {} 页）".format(
            page_no, page_count))
    clip = _page_clip(doc[page_no - 1], bbox)
    if clip.width <= 0 or clip.height <= 0:
        raise BcaError("page {} 的裁切区域为空（bbox 非法）".format(page_no))
    scale = dpi / 72.0
    raw_w = clip.width * scale
    raw_h = clip.height * scale
    if raw_w < 1.0 or raw_h < 1.0:
        raise BcaError(
            "page {} 裁切区域过小（{:.2f}x{:.2f}px < 1px）：请放大 bbox 或提高 dpi".format(
                page_no, raw_w, raw_h))
    if raw_w * raw_h > _MAX_CROP_PIXELS:
        raise BcaError(
            "page {} 裁切区域像素超上限（{:.1f}MP > {}MP）：请降低 dpi 或缩小 bbox".format(
                page_no, raw_w * raw_h / 1e6, _MAX_CROP_PIXELS / 1e6))
    try:
        pix = doc[page_no - 1].get_pixmap(
            matrix=fitz.Matrix(scale, scale), clip=clip, alpha=False)
        image = Image.open(io.BytesIO(pix.tobytes("png"))).convert("RGB")
    except BcaError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise BcaError("page {} 裁图渲染失败: {}: {}".format(
            page_no, type(exc).__name__, exc))
    if image.width < 1 or image.height < 1:
        raise BcaError("page {} 裁切结果小于 1px，拒绝执行".format(page_no))
    effective_dpi = int(round(image.width / (clip.width / 72.0))) if clip.width else dpi
    return image, image.width, image.height, effective_dpi


def _stitch_vertical(images, gap):
    """多图纵向 stitch；各图宽度必须相同（不同宽 -> BcaError 不动作）。"""
    Image = _pillow()
    if not images:
        raise BcaError("没有可 stitch 的图片")
    if len(images) == 1:
        return images[0]
    widths = [image.width for image in images]
    if len(set(widths)) > 1:
        raise BcaError(
            "多页纵向 stitch 要求各页裁切宽度相同（宽不同无法无缝拼接，失败方向=不动作）："
            "收到宽度 {}；请调整 bbox 使各页裁切宽度一致".format(widths))
    width = widths[0]
    height = sum(image.height for image in images) + gap * (len(images) - 1)
    if width * height > _MAX_STITCH_PIXELS:
        raise BcaError(
            "stitch 画布 {}x{} 超上限（{}MP > {}MP）：请降低 dpi / 减小 bbox / 减少页数".format(
                width, height, width * height / 1e6, _MAX_STITCH_PIXELS / 1e6))
    canvas = Image.new("RGB", (width, height), (255, 255, 255))
    y = 0
    for index, image in enumerate(images):
        if index:
            y += gap
        canvas.paste(image, (0, y))
        y += image.height
    return canvas


def _save_png(ctx, image, name):
    """保存 PNG 到 <workdir>/assets/；重名自动加后缀。返回资产元数据。"""
    actual_name, suffixed = _unique_asset_name(ctx, name)
    rel, target, asset_dir = _asset_target(ctx, actual_name)
    try:
        asset_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise BcaError("创建资产目录失败 {}: {}".format(asset_dir, exc))
    try:
        image.save(str(target), format="PNG")
    except OSError as exc:
        raise BcaError("写资产失败 {}: {}".format(target, exc))
    except Exception as exc:  # noqa: BLE001
        raise BcaError("写资产失败 {}: {}: {}".format(
            target, type(exc).__name__, exc))
    return {
        "asset": rel,
        "asset_path": str(target),
        "bytes": target.stat().st_size,
        "sha256": _sha256_file(target),
        "conflict": "suffixed" if suffixed else "none",
        "out_name": actual_name,
    }


def _plan_png_path(ctx, name):
    """dry_run 用：只算计划中的资产路径（不建目录、不写盘、不覆盖）。"""
    actual_name, suffixed = _unique_asset_name(ctx, name)
    rel, target, _asset_dir = _asset_target(ctx, actual_name)
    return {
        "asset": rel,
        "asset_path": str(target),
        "conflict": "suffixed" if suffixed else "none",
        "out_name": actual_name,
    }


# ── 工具 1：pdf_crop_image ──────────────────────────────────────

def _default_crop_name(pages):
    if len(pages) == 1:
        return "crop_p{:03d}.png".format(pages[0])
    return "crop_p{:03d}-p{:03d}.png".format(pages[0], pages[-1])


@tool(
    name="pdf_crop_image",
    summary="真值 PDF 指定页 + 页内归一化 bbox 裁图存 <workdir>/assets/*.png"
            "（可多页纵向 stitch；dry_run 默认 true；重名自动加后缀，绝不覆盖）",
    params={
        "page": {"type": "int", "required": False,
                 "desc": "1-based 单页页码（与 pages 二选一）"},
        "pages": {"type": "list[int]", "required": False,
                  "desc": "1-based 多页页码，按给定顺序纵向 stitch（与 page 二选一；最多 32 页；"
                          "只允许同宽拼接）"},
        "bbox": {"type": "list[float]", "required": True,
                 "desc": "页内归一化裁切框 [x0,y0,x1,y1]（0..1，左上原点、y 向下，"
                         "与 popo block bbox 同口径；越界坐标 clamp 到 0..1，仍须 x1>x0、y1>y0）"},
        "dpi": {"type": "int", "required": False, "default": _DPI_DEFAULT,
                "desc": "渲染 dpi 36..400（默认 200；越大字越清楚越占内存）"},
        "out_name": {"type": "str", "required": False,
                     "desc": "PNG 文件名（不含路径；缺省 crop_pNNN.png / crop_pNNN-pMMM.png；"
                             "重名自动加 -2/-3 后缀）"},
        "gap": {"type": "int", "required": False, "default": _GAP_DEFAULT,
                "desc": "仅多页 stitch：页间白缝像素 0..64（默认 0=无缝）"},
        "dry_run": {"type": "bool", "required": False,
                    "desc": "true 只预览不写盘（默认 true）"},
    },
    returns={
        "pdf": "str：真值 PDF 绝对路径",
        "page_count": "int：PDF 总页数",
        "pages": "list[int]：本次裁切的页（按 stitch 顺序）",
        "dpi": "int：请求的 dpi（回显）",
        "gap": "int：页间白缝像素（回显）",
        "bbox": "list[float]：本次裁切 bbox（clamp 后）",
        "bbox_clamped": "bool：bbox 是否发生过 clamp",
        "width": "int：产物像素宽",
        "height": "int：产物像素高（多页=各页高之和+gap）",
        "page_px": "list[{page, width, height, dpi}]：每页在产物图里的有效像素",
        "asset": "str：资产相对 workdir 的 posix 路径（如 assets/x.png）",
        "asset_path": "str：资产绝对路径",
        "out_name": "str：实际使用的文件名（去重后）",
        "conflict": "str：none|suffixed（同名资产已存在时自动加后缀）",
        "dry_run": "bool",
        "written": "bool：是否真写盘",
        "bytes": "int|null：PNG 字节数（真写时）",
        "sha256": "str|null：PNG sha256（真写时）",
        "backup": "null：新增资产不是覆盖式改写，无需快照",
        "notes": "list[str]：stitch/clamp 等说明",
    },
    tags=("pdf", "image", "write"),
)
def pdf_crop_image(ctx, params):
    bbox, bbox_clamped = _parse_bbox(params.get("bbox"), prefix="bbox", clamp=True)
    pages = _parse_crop_pages(params)
    dpi = _parse_dpi(params)
    gap = _parse_gap(params)
    dry_run = optional_bool(params, "dry_run", True)
    out_name = optional_str(params, "out_name")
    name = _sanitize_asset_name(out_name) if out_name else _default_crop_name(pages)

    pdf_path = ctx.ensure_pdf()
    doc = open_pdf(pdf_path)
    try:
        page_count = doc.page_count
        bad = [page for page in pages if page < 1 or page > page_count]
        if bad:
            raise BcaError("pages 含越界页 {}（PDF 共 {} 页，合法 1..{}），未生成任何资产".format(
                bad, page_count, page_count))
        images = []
        page_px = []
        for page_no in pages:
            image, width, height, effective_dpi = _render_crop(
                doc, page_no, bbox, dpi)
            images.append(image)
            page_px.append({"page": page_no, "width": width, "height": height,
                            "dpi": effective_dpi})
        stitched = _stitch_vertical(images, gap)
        width, height = stitched.width, stitched.height
    finally:
        doc.close()

    notes = []
    if bbox_clamped:
        notes.append("bbox 越界坐标已 clamp 到 0..1（clamp 后 {}）".format(bbox))
    if len(pages) > 1:
        notes.append("多页纵向 stitch：{} 页、宽 {}、gap {}px（同宽校验通过）".format(
            len(pages), width, gap))

    if dry_run:
        planned = _plan_png_path(ctx, name)
        return {
            "pdf": str(pdf_path), "page_count": page_count, "pages": pages,
            "dpi": dpi, "gap": gap, "bbox": bbox, "bbox_clamped": bbox_clamped,
            "width": width, "height": height, "page_px": page_px,
            "dry_run": True, "written": False, "backup": None,
            "bytes": None, "sha256": None,
            **planned, "notes": notes,
        }

    saved = _save_png(ctx, stitched, name)
    ctx.record_action(
        "pdf_crop_image",
        {"pages": pages, "bbox": bbox, "dpi": dpi, "gap": gap,
         "asset": saved["asset"]},
        "裁图资产 {}（{}x{}，{} 页）".format(
            saved["asset"], width, height, len(pages)),
        extra={"asset": saved["asset"], "bytes": saved["bytes"],
               "sha256": saved["sha256"], "page_px": page_px})
    return {
        "pdf": str(pdf_path), "page_count": page_count, "pages": pages,
        "dpi": dpi, "gap": gap, "bbox": bbox, "bbox_clamped": bbox_clamped,
        "width": width, "height": height, "page_px": page_px,
        "dry_run": False, "written": True, "backup": None,
        **saved, "notes": notes,
    }


# ── mode=image 实现：insert_image_impl（原 popo_insert_image，已并入 popo_insert）──

def _insert_index(blocks):
    """块表索引：by_id / id->下标 / 每页块下标 / 全书页范围。数据异常 -> BcaError。"""
    by_id = _index_blocks(blocks)
    id_to_index = {}
    page_indices = {}
    pages = []
    anomalous = []
    for index, block in enumerate(blocks):
        if not isinstance(block, dict) or not _is_int(block.get("id")):
            anomalous.append("blocks[{}] 缺整数 id".format(index))
            continue
        if not _is_int(block.get("page")):
            anomalous.append("blocks[id={}] 的 page 不是整数".format(block["id"]))
            continue
        id_to_index[block["id"]] = index
        page_indices.setdefault(block["page"], []).append(index)
        pages.append(block["page"])
    if anomalous:
        raise BcaError("popo_blocks 数据异常，拒绝插入（未做任何改动）: "
                       + "；".join(anomalous))
    if not pages:
        raise BcaError("popo_blocks 为空，无法确定全书页范围（未做任何改动）")
    return by_id, id_to_index, page_indices, max(pages)


def _empty_matter_page_allowed(structure, page):
    if not isinstance(structure, dict):
        return False
    body = structure.get("body") or []
    if not isinstance(body, list):
        return False
    for entry in body:
        if not isinstance(entry, dict):
            return False
        start, end = entry.get("page_start"), entry.get("page_end")
        if _is_int(start) and _is_int(end) and start <= page <= end:
            return False
    noises = structure.get("noise_ranges") or []
    if not isinstance(noises, list):
        return False
    for noise in noises:
        if not isinstance(noise, dict):
            return False
        start, end = noise.get("page_start"), noise.get("page_end")
        if _is_int(start) and _is_int(end) and start <= page <= end:
            return False
        raw_pages = noise.get("pages")
        if raw_pages is not None and not isinstance(raw_pages, list):
            return False
        if isinstance(raw_pages, list) and page in raw_pages:
            return False
    matches = []
    for key in ("front_matter", "back_matter"):
        entries = structure.get(key) or []
        if not isinstance(entries, list):
            return False
        for entry in entries:
            if not isinstance(entry, dict):
                return False
            if entry.get("keep") is not True:
                continue
            start, end = entry.get("page_start"), entry.get("page_end")
            if not _is_int(start) or not _is_int(end) or start > end:
                return False
            if start <= page <= end:
                matches.append((key, start, end))
    return len(matches) == 1


def _empty_page_anchor(page, position, by_id, id_to_index, structure):
    if not _empty_matter_page_allowed(structure, page):
        return None
    ordered = sorted(id_to_index.items(), key=lambda item: item[1])
    pages = [by_id[block_id].get("page") for block_id, _ in ordered]
    if pages != sorted(pages):
        return None
    previous = [index for (_, index), current in zip(ordered, pages) if current < page]
    following = [index for (_, index), current in zip(ordered, pages) if current > page]
    if previous:
        direction, index = "after", previous[-1]
    elif following:
        direction, index = "before", following[0]
    else:
        return None
    return {"direction": direction, "index": index, "kind": position, "anchor_id": None}


def _image_anchor(item, prefix, page, by_id, id_to_index, page_indices, structure=None):
    """同页before/after或start/end；仅明确保留的无块前／后页按单调页序取邻页边界。"""
    has_before = "before_id" in item
    has_after = "after_id" in item
    if has_before and has_after:
        raise BcaError("{} 同时给了 before_id 和 after_id，语义冲突".format(prefix))
    if (has_before or has_after) and "position" in item:
        raise BcaError("{} 给了 before_id/after_id 时不能再给 position".format(prefix))
    if has_before or has_after:
        key = "before_id" if has_before else "after_id"
        target_id = item[key]
        if not _is_int(target_id):
            raise BcaError("{}.{} 必须是整数块 id".format(prefix, key))
        if target_id not in by_id:
            raise BcaError("{}.{} 指向的块不存在: {}".format(prefix, key, target_id))
        target_page = by_id[target_id].get("page")
        if target_page != page:
            raise BcaError(
                "{}.{} 的块在第 {} 页，与 page={} 不同页：图片块必须插在目标页".format(
                    prefix, key, target_page, page))
        return {"direction": "before" if has_before else "after",
                "index": id_to_index[target_id],
                "kind": key, "anchor_id": target_id}
    position = item.get("position", "end")
    if position not in _INSERT_POSITIONS:
        raise BcaError("{} position 只允许 start/end，收到 {!r}".format(
            prefix, position))
    indices = page_indices.get(page) or []
    if not indices:
        empty_anchor = _empty_page_anchor(page, position, by_id, id_to_index, structure)
        if empty_anchor is not None:
            return empty_anchor
        raise BcaError("{} page={} 这一页没有任何块，无法按 position={} 定位插入".format(
            prefix, page, position))
    return {"direction": "before" if position == "start" else "after",
            "index": indices[0] if position == "start" else indices[-1],
            "kind": position, "anchor_id": None}


def _validate_insert_items(ctx, blocks, by_id, id_to_index, page_indices,
                           max_page, items):
    """全量校验 items（all-or-nothing）；返回 (normalized, errors)。"""
    errors = []
    normalized = []
    for item_index, item in enumerate(items):
        prefix = "items[{}]".format(item_index)
        if not isinstance(item, dict):
            errors.append("{} 必须是对象".format(prefix))
            continue
        unknown = [key for key in item if key not in _IMAGE_INSERT_FIELDS]
        if unknown:
            errors.append("{} 含未知字段 {}；只允许 {}".format(
                prefix, ", ".join(unknown), "/".join(_IMAGE_INSERT_FIELDS)))
            continue
        page = item.get("page")
        if not _is_int(page):
            errors.append("{}.page 必须是整数".format(prefix))
            continue
        if page < 1 or page > max_page:
            errors.append("{}.page 超出全书页范围: {}（合法范围 1..{}）".format(
                prefix, page, max_page))
            continue
        try:
            asset, asset_path, width, height = _validate_asset_rel(
                ctx, item.get("asset"))
        except BcaError as exc:
            errors.append("{}.asset 非法: {}".format(prefix, exc))
            continue
        try:
            bbox, _clamped = _parse_bbox(
                item.get("bbox"), prefix="{}.bbox".format(prefix), clamp=False)
        except BcaError as exc:
            errors.append(str(exc))
            continue
        caption = item.get("caption")
        if caption is not None:
            if not isinstance(caption, str):
                errors.append("{}.caption 必须是字符串或 null".format(prefix))
                continue
            caption = caption.strip()
            if not caption:
                caption = None
            elif len(caption) > _MAX_CAPTION_CHARS:
                errors.append("{}.caption 超过 {} 字符".format(
                    prefix, _MAX_CAPTION_CHARS))
                continue
        try:
            anchor = _image_anchor(item, prefix, page, by_id, id_to_index,
                                   page_indices, ctx.structure)
        except BcaError as exc:
            errors.append(str(exc))
            continue
        normalized.append({
            "item_index": item_index,
            "page": page,
            "asset": asset,
            "asset_path": str(asset_path),
            "asset_width": width,
            "asset_height": height,
            "bbox": bbox,
            "caption": caption,
            "anchor": anchor,
        })
    return normalized, errors


def _image_bbox_key(bbox):
    return tuple(round(float(value), 6) for value in bbox)


def _skip_duplicate_images(blocks, normalized):
    """同页同 asset 同 bbox 的 image 块已存在 -> skipped（防重复插入，不报错）。"""
    existing = set()
    for block in blocks:
        if not isinstance(block, dict) or block.get("type") != "image":
            continue
        asset = block.get("asset")
        page = block.get("page")
        bbox = block.get("bbox")
        if not isinstance(asset, str) or not _is_int(page):
            continue
        if isinstance(bbox, (list, tuple)) and len(bbox) == 4:
            try:
                key = (page, asset, _image_bbox_key(bbox))
            except (TypeError, ValueError):
                continue
            existing.add(key)
    accepted = []
    skipped = []
    for spec in normalized:
        key = (spec["page"], spec["asset"], _image_bbox_key(spec["bbox"]))
        if key in existing:
            skipped.append({
                "item_index": spec["item_index"],
                "page": spec["page"],
                "asset": spec["asset"],
                "reason": "duplicate_asset_on_page",
            })
            continue
        existing.add(key)
        accepted.append(spec)
    return accepted, skipped


def _insert_image_apply(blocks, accepted, next_id, book):
    """把 accepted 的 image（+caption）块插入块表副本；id 从 next_id 起递增。"""
    before_slots = {}
    after_slots = {}
    inserted = []
    for spec in accepted:
        image_id = next_id
        next_id += 1
        anchor = spec["anchor"]
        image_block = {
            "type": "image",
            "content": None,
            "asset": spec["asset"],
            "bbox": list(spec["bbox"]),
            "source_label": "bca_insert_image",
            "source_id": "{}:bca_insert_image:p{}:i{}".format(
                book, spec["page"], spec["item_index"]),
            "page": spec["page"],
            "id": image_id,
            "contd": -1,
            "level": -1,
            "image": -1,
        }
        group = [image_block]
        caption_id = None
        if spec["caption"]:
            caption_id = next_id
            next_id += 1
            group.append({
                "type": "image_caption",
                "content": spec["caption"],
                "bbox": None,
                "source_label": "bca_insert_image_caption",
                "source_id": "{}:bca_insert_image:p{}:c{}".format(
                    book, spec["page"], spec["item_index"]),
                "page": spec["page"],
                "id": caption_id,
                "contd": -1,
                "level": -1,
                "image": image_id,
            })
        slots = before_slots if anchor["direction"] == "before" else after_slots
        slots.setdefault(anchor["index"], []).extend(group)
        inserted.append({
            "new_id": image_id,
            "caption_id": caption_id,
            "page": spec["page"],
            "asset": spec["asset"],
            "bbox": list(spec["bbox"]),
            "width": spec["asset_width"],
            "height": spec["asset_height"],
            "anchor": {"kind": anchor["kind"], "anchor_id": anchor["anchor_id"]},
        })

    work = []
    for index, block in enumerate(blocks):
        work.extend(before_slots.get(index, ()))
        work.append(block)
        work.extend(after_slots.get(index, ()))
    return work, inserted


def insert_image_impl(ctx, params):
    """popo_insert(mode=image) 的实现：插入 image 块（+ 可选 image_caption 块）。

    契约（参数/返回/安全默认）见 mutate_tools.popo_insert 的工具描述；
    本函数只做实现，从 mutate_tools.popo_insert 懒加载调用（避免循环 import）。
    """
    items = params.get("items")
    if not isinstance(items, list) or not items:
        raise BcaError("items 必须是非空数组")
    if len(items) > _MAX_INSERT_ITEMS:
        raise BcaError("items 单次最多 {} 条，收到 {} 条（拒绝执行，未做任何改动）".format(
            _MAX_INSERT_ITEMS, len(items)))
    evidence = required_str(params, "evidence")
    reason = params.get("reason")
    if reason is not None:
        if not isinstance(reason, str):
            raise BcaError("reason 必须是字符串")
        reason = reason.strip()
    dry_run = optional_bool(params, "dry_run", True)

    blocks = ctx.popo_blocks
    # 无关旧异常 ID 保留原条目，但不作为合法锚点。
    by_id, id_to_index, page_indices, max_page = _insert_index(
        [block for block in blocks if isinstance(block, dict) and _is_int(block.get("id"))])
    normalized, errors = _validate_insert_items(
        ctx, blocks, by_id, id_to_index, page_indices, max_page, items)
    if errors:
        raise BcaError("popo_insert(mode=image) 校验失败（未做任何改动）: "
                       + "；".join(errors))

    accepted, skipped = _skip_duplicate_images(blocks, normalized)
    existing_ids = [block["id"] for block in blocks if _is_int(block.get("id"))]
    next_id = (max(existing_ids) if existing_ids else 0) + 1
    work, inserted = _insert_image_apply(blocks, accepted, next_id, ctx.book)

    payload = {
        "dry_run": dry_run,
        "written": False,
        "inserted": inserted,
        "skipped": skipped,
        "backup": None,
    }
    if dry_run:
        return payload
    if not inserted:
        payload["note"] = ("全部条目都被去重护栏跳过（duplicate_asset_on_page），"
                           "未写盘、未拍快照")
        return payload

    snapshot = create_snapshot(ctx, label="popo_insert_image", files=[_POPO_NAME])
    write_json_atomic(ctx.popo_blocks_path, work)
    ctx.invalidate()
    ctx.record_action(
        "popo_insert",
        {"mode": "image", "reason": reason, "evidence": evidence,
         "new_ids": [item["new_id"] for item in inserted],
         "caption_ids": [item["caption_id"] for item in inserted
                         if item["caption_id"] is not None],
         "skipped": skipped},
        "插入 image 块 {} 个（{}）".format(
            len(inserted), reason or "未给 reason"),
        extra={"snapshot": snapshot["snapshot"], "snapshot_dir": snapshot["dir"],
               "assets": [item["asset"] for item in inserted]})
    payload.update({
        "written": True,
        "backup": snapshot["snapshot"],
        "backup_dir": snapshot["dir"],
    })
    return payload


# ── 工具 3：table_fallback_mark ─────────────────────────────────

def _expand_bbox(bbox, padding):
    if padding <= 0:
        return list(bbox)
    x0 = max(0.0, bbox[0] - padding)
    y0 = max(0.0, bbox[1] - padding)
    x1 = min(1.0, bbox[2] + padding)
    y1 = min(1.0, bbox[3] + padding)
    if x1 <= x0 or y1 <= y0:
        raise BcaError("padding 外扩后 bbox 为空，拒绝执行")
    return [x0, y0, x1, y1]


def _default_fallback_name(pages, ids):
    if len(pages) == 1:
        return "table_p{:03d}_id{}.png".format(pages[0], ids[0])
    return "table_p{:03d}-p{:03d}_id{}.png".format(
        pages[0], pages[-1], ids[0])


@tool(
    name="table_fallback_mark",
    summary="把 table 块（可跨页续表）按块 bbox 裁成图片资产并在块上写 render_as_image 标记，"
            "供渲染层三格式输出该图（多块跨页纵向 stitch；dry_run 默认 true、真写前快照、审计；"
            "失败方向=不动作）",
    params={
        "ids": {"type": "list[int]", "required": True,
                "desc": "要兜底的 table 块 id（按阅读顺序；可含跨页续表块，最多 20 个；"
                        "页码必须不递减）"},
        "evidence": {"type": "str", "required": True,
                     "desc": "证据定位（页图/评估报告证明这些表已无法可靠还原，写审计）"},
        "reason": {"type": "str", "required": True,
                   "desc": "为什么图片兜底（写审计）"},
        "out_name": {"type": "str", "required": False,
                     "desc": "PNG 文件名（不含路径；缺省 table_pNNN_idNNN.png；"
                             "重名自动加 -2/-3 后缀）"},
        "dpi": {"type": "int", "required": False, "default": _DPI_DEFAULT,
                "desc": "裁图 dpi 36..400（默认 200）"},
        "gap": {"type": "int", "required": False, "default": _GAP_DEFAULT,
                "desc": "多块 stitch：块间白缝像素 0..64（默认 0=无缝）"},
        "padding": {"type": "float", "required": False, "default": 0.0,
                    "desc": "块 bbox 外扩量（归一化 0..0.1，默认 0；用于把表格框线裁全）"},
        "dry_run": {"type": "bool", "required": False,
                    "desc": "true 只预览不写盘（默认 true）"},
    },
    returns={
        "dry_run": "bool",
        "written": "bool：是否真写盘",
        "ids": "list[int]：本次兜底的 table 块 id（回显）",
        "pages": "list[int]：各块所在页（按 ids 顺序）",
        "bboxes": "list[list[float]]：各块实际裁切 bbox（padding 外扩 + clamp 后）",
        "asset": "str：资产相对 workdir 的 posix 路径",
        "asset_path": "str：资产绝对路径",
        "out_name": "str：实际文件名（去重后）",
        "conflict": "str：none|suffixed",
        "width": "int：资产像素宽",
        "height": "int：资产像素高（多块=各块高之和+gap）",
        "page_px": "list[{block_id, page, width, height, dpi}]",
        "marked": "list[{id, page, primary_block_id}]：写入 render_as_image 的块",
        "render_as_image": "dict：写入块上的标记（同一组块内容一致）",
        "backup": "str|null：快照名（真写时）",
        "backup_dir": "str|null：快照目录（真写时）",
        "dpi": "int：请求 dpi（回显）",
        "gap": "int：块间白缝像素（回显）",
        "padding": "float：bbox 外扩量（回显）",
        "notes": "list[str]：stitch/padding 等说明",
    },
    tags=("popo", "table", "image", "write"),
)
def table_fallback_mark(ctx, params):
    ids = _parse_id_list(params.get("ids"), "ids", max_items=_MAX_FALLBACK_BLOCKS)
    evidence = required_str(params, "evidence")
    reason = required_str(params, "reason")
    dpi = _parse_dpi(params)
    gap = _parse_gap(params)
    padding = _parse_padding(params)
    dry_run = optional_bool(params, "dry_run", True)

    blocks = ctx.popo_blocks
    by_id = _index_blocks(blocks)
    missing = [block_id for block_id in ids if block_id not in by_id]
    if missing:
        raise BcaError("块不存在: {}（未做任何改动）".format(
            ", ".join(str(item) for item in missing)))

    targets = []
    pages = []
    bboxes = []
    clamp_any = False
    for block_id in ids:
        block = by_id[block_id]
        if block.get("type") != "table":
            raise BcaError("块 id={} 不是 table 类型（是 {!r}），拒绝兜底（未做任何改动）".format(
                block_id, block.get("type")))
        page = block.get("page")
        if not _is_int(page):
            raise BcaError("块 id={} 的 page 不是整数，拒绝兜底（未做任何改动）".format(
                block_id))
        bbox, clamped = _parse_bbox(
            block.get("bbox"), prefix="块 id={} 的 bbox".format(block_id),
            clamp=True)
        clamp_any = clamp_any or clamped
        bbox = _expand_bbox(bbox, padding)
        targets.append(block)
        pages.append(page)
        bboxes.append(bbox)
    if pages != sorted(pages):
        raise BcaError("ids 顺序必须按页序（页码不递减），收到页码 {}；"
                       "跨页续表请按阅读顺序给 ids（未做任何改动）".format(pages))

    name = optional_str(params, "out_name")
    name = _sanitize_asset_name(name) if name else _default_fallback_name(pages, ids)

    pdf_path = ctx.ensure_pdf()
    doc = open_pdf(pdf_path)
    try:
        page_count = doc.page_count
        bad = [page for page in pages if page < 1 or page > page_count]
        if bad:
            raise BcaError("块所在页越界 {}（PDF 共 {} 页），未做任何改动".format(
                bad, page_count))
        images = []
        page_px = []
        for block_id, page, bbox in zip(ids, pages, bboxes):
            image, width, height, effective_dpi = _render_crop(
                doc, page, bbox, dpi)
            images.append(image)
            page_px.append({"block_id": block_id, "page": page,
                            "width": width, "height": height,
                            "dpi": effective_dpi})
        stitched = _stitch_vertical(images, gap)
        width, height = stitched.width, stitched.height
    finally:
        doc.close()

    notes = []
    if len(ids) > 1:
        notes.append("跨页/多块纵向 stitch：{} 块、页 {}、宽 {}、gap {}px（同宽校验通过）".format(
            len(ids), pages, width, gap))
    if padding:
        notes.append("块 bbox 已外扩 padding={}（clamp 到 0..1）".format(padding))
    if clamp_any:
        notes.append("有块 bbox 坐标越界，已 clamp 到 0..1")

    if dry_run:
        planned = _plan_png_path(ctx, name)
        return {
            "dry_run": True, "written": False,
            "ids": ids, "pages": pages, "bboxes": bboxes,
            "width": width, "height": height, "page_px": page_px,
            "marked": [], "render_as_image": None,
            "backup": None, "backup_dir": None,
            "dpi": dpi, "gap": gap, "padding": padding,
            **planned, "notes": notes,
        }

    snapshot = create_snapshot(ctx, label="table_fallback_mark",
                               files=[_POPO_NAME])
    saved = _save_png(ctx, stitched, name)
    mark = {
        "asset": saved["asset"],
        "pages": list(pages),
        "source": "pdf_crop",
        "block_ids": list(ids),
        "primary_block_id": ids[0],
        "dpi": dpi,
        "bboxes": [list(bbox) for bbox in bboxes],
        "width": width,
        "height": height,
        "created": _now_iso(),
        "reason": reason,
        "evidence": evidence,
    }
    work = copy.deepcopy(blocks)
    work_by_id = _index_blocks(work)
    for block_id in ids:
        work_by_id[block_id]["render_as_image"] = copy.deepcopy(mark)
    try:
        write_json_atomic(ctx.popo_blocks_path, work)
    except Exception as exc:  # noqa: BLE001 —— 写失败回收刚生成的资产（不动作）
        try:
            Path(saved["asset_path"]).unlink()
        except OSError:
            pass
        raise BcaError("写 popo_blocks 失败，已回收本轮资产 {}：{}".format(
            saved["asset"], exc))
    ctx.invalidate()
    ctx.record_action(
        "table_fallback_mark",
        {"ids": ids, "reason": reason, "evidence": evidence,
         "asset": saved["asset"], "pages": pages},
        "表格图片兜底 {} 块 -> {}（{}）".format(len(ids), saved["asset"], reason),
        extra={"snapshot": snapshot["snapshot"], "snapshot_dir": snapshot["dir"],
               "asset_bytes": saved["bytes"], "width": width, "height": height})
    marked = [{"id": block_id, "page": page,
               "primary_block_id": ids[0]}
              for block_id, page in zip(ids, pages)]
    return {
        "dry_run": False, "written": True,
        "ids": ids, "pages": pages, "bboxes": bboxes,
        "width": width, "height": height, "page_px": page_px,
        "marked": marked, "render_as_image": mark,
        "backup": snapshot["snapshot"], "backup_dir": snapshot["dir"],
        "dpi": dpi, "gap": gap, "padding": padding,
        **saved, "notes": notes,
    }


# ── 工具 4：table_complexity_scan（只读）───────────────────────

_TABLE_COMPLEXITY_NOTE = (
    "表格复杂度评估（只读、只报候选、失败方向=少报）：解析 popo table 块的 HTML 结构，"
    "统计列数/行数/最大 colspan/rowspan/表头行数/数据行合并/表内 <img>/框线字符/"
    "单元格文字长度/行列不齐/跨页续表，给出 verdict："
    "fallback（强信号：格内嵌图/复杂框线/多层表头且行列错乱/大量合并且行列错乱 -> 建议图片兜底）/ "
    "restorable（可还原：colspan 跨表头/行列不齐/空列/数据行合并 -> 先尝试重排 HTML/重载数据）/ "
    "review（需人工评估：超宽/超长/单元格文字粘连/多层表头/跨页续表）。"
    "只比结构不判语义；失败方向=少报：没有信号的干净表不报。"
)


def _span(cell, name):
    try:
        value = int(cell.get(name) or 1)
    except (TypeError, ValueError):
        value = 1
    return max(1, min(value, 50))


def _table_metrics(content):
    """解析 table HTML -> 结构指标 dict；不可解析/过于简单 -> None（少报）。"""
    if not isinstance(content, str) or "<table" not in content.lower():
        return None
    from bs4 import BeautifulSoup
    try:
        soup = BeautifulSoup(content, "html.parser")
    except Exception:  # noqa: BLE001 —— 解析失败按"少报"跳过
        return None
    trs = soup.find_all("tr")
    if not trs:
        return None
    rows = []
    for tr in trs:
        cells = tr.find_all(["td", "th"], recursive=False)
        if not cells:
            cells = tr.find_all(["td", "th"])
        rows.append(cells)
    if len(rows) < 2:
        return None

    ncols = 0
    occupied = {}
    for row_index, cells in enumerate(rows):
        col_index = 0
        for cell in cells:
            while col_index in occupied.get(row_index, {}):
                col_index += 1
            colspan = _span(cell, "colspan")
            rowspan = _span(cell, "rowspan")
            text = cell.get_text(" ", strip=True)
            for dr in range(rowspan):
                target_row = row_index + dr
                occupied.setdefault(target_row, {})
                for dc in range(colspan):
                    occupied[target_row][col_index + dc] = text
            col_index += colspan
            ncols = max(ncols, col_index)
    if ncols < 2:
        return None
    row_filled = [sum(1 for key in occupied.get(index, {}) if key < ncols)
                  for index in range(len(rows))]

    def row_cells(index):
        return rows[index] if index < len(rows) else []

    header_rows = 0
    for cells in rows:
        if any(cell.name == "th" for cell in cells):
            header_rows += 1
        else:
            break
    header_source = "th"
    if header_rows == 0:
        header_rows = 1
        header_source = "assumed_first_row"
    multi_level_header = header_rows >= 2
    label_index = min(header_rows - 1, len(rows) - 1)
    labels = []
    for col in range(ncols):
        labels.append((occupied.get(label_index, {}).get(col) or "").strip())

    all_cells = [cell for cells in rows for cell in cells]
    max_colspan = max((_span(cell, "colspan") for cell in all_cells), default=1)
    max_rowspan = max((_span(cell, "rowspan") for cell in all_cells), default=1)
    data_cells = [cell for cells in rows[header_rows:] for cell in cells]
    data_merged_cells = sum(
        1 for cell in data_cells
        if _span(cell, "colspan") > 1 or _span(cell, "rowspan") > 1)

    data_rows = [occupied.get(index, {}) for index in range(header_rows, len(rows))]
    mismatch_rows = [index for index in range(header_rows, len(rows))
                     if row_filled[index] != ncols]
    row_col_mismatch = bool(mismatch_rows)
    empty_columns = []
    for col in range(ncols):
        if not labels[col]:
            continue
        if all(not (data_row.get(col) or "").strip() for data_row in data_rows):
            empty_columns.append(col)

    colspan_over_header = 0
    for row_index in range(header_rows, len(rows)):
        for cell in row_cells(row_index):
            colspan = _span(cell, "colspan")
            if colspan < 2:
                continue
            start = None
            col = 0
            for previous in row_cells(row_index):
                while col in occupied.get(row_index, {}) and previous is not cell:
                    break
                if previous is cell:
                    start = col
                    break
                col += _span(previous, "colspan")
            if start is None:
                continue
            non_empty = [label for label in labels[start:start + colspan] if label]
            if len(non_empty) >= 2:
                colspan_over_header += 1

    all_text = [cell.get_text(" ", strip=True) for cell in all_cells]
    max_cell_chars = max((len(text) for text in all_text), default=0)
    total_text_chars = sum(len(text) for text in all_text)
    border_char_count = 0
    for text in all_text:
        if text:
            border_char_count += sum(1 for char in text if char in _BORDER_CHARS)
    img_count = len(soup.find_all("img"))
    nested_tables = max(0, len(soup.find_all("table")) - 1)
    th_count = sum(1 for cell in all_cells if cell.name == "th")
    thead_present = soup.find("thead") is not None

    return {
        "rows": len(rows),
        "cols": ncols,
        "max_colspan": max_colspan,
        "max_rowspan": max_rowspan,
        "header_rows": header_rows,
        "header_source": header_source,
        "multi_level_header": multi_level_header,
        "thead_present": thead_present,
        "th_count": th_count,
        "row_filled": row_filled[:12],
        "row_col_mismatch": row_col_mismatch,
        "mismatch_rows": len(mismatch_rows),
        "data_merged_cells": data_merged_cells,
        "colspan_over_header": colspan_over_header,
        "empty_columns": len(empty_columns),
        "img_count": img_count,
        "nested_tables": nested_tables,
        "border_char_count": border_char_count,
        "max_cell_chars": max_cell_chars,
        "total_text_chars": total_text_chars,
        "labels": labels[:10],
    }


def _classify_table(metrics, block):
    """指标 -> (verdict, severity, reasons)。失败方向=少报：无信号 -> None。"""
    reasons = []

    def add(kind, severity, detail):
        reasons.append({"kind": kind, "severity": severity, "detail": detail})

    if metrics["img_count"] > 0:
        add("table_cell_image", "high",
            "表内嵌图 {} 张（格内图+文字无法可靠还原为 HTML 表）".format(
                metrics["img_count"]))
    if metrics["border_char_count"] >= 6:
        add("table_border_artifacts", "high",
            "单元格文字含复杂框线字符 {} 个（表格框线被 OCR 成文本）".format(
                metrics["border_char_count"]))
    if metrics["multi_level_header"] and metrics["row_col_mismatch"]:
        add("table_multi_header_misaligned", "high",
            "多层表头（{} 行）+ 行列错乱（{} 行与表头列数不符）".format(
                metrics["header_rows"], metrics["mismatch_rows"]))
    if (metrics["data_merged_cells"] >= 3
            and (metrics["multi_level_header"] or metrics["row_col_mismatch"])):
        add("table_heavy_merges", "high",
            "数据行合并单元格 {} 个且表格结构错乱".format(
                metrics["data_merged_cells"]))

    if metrics["colspan_over_header"] > 0:
        add("table_colspan_over_header", "medium",
            "数据行 colspan 跨过多个表头列 {} 处（表头与数据无法逐列对齐，"
            "可尝试按列重排/重载数据）".format(metrics["colspan_over_header"]))
    if metrics["row_col_mismatch"] and not any(
            reason["kind"] in ("table_multi_header_misaligned", "table_heavy_merges")
            for reason in reasons):
        add("table_row_column_mismatch", "medium",
            "表头 {} 列，数据行覆盖列数不一致（{} 行）".format(
                metrics["cols"], metrics["mismatch_rows"]))
    if metrics["empty_columns"] > 0:
        add("table_empty_column", "medium",
            "表头有标题但整列为空（{} 列）".format(metrics["empty_columns"]))
    if metrics["data_merged_cells"] > 0 and not any(
            reason["kind"] == "table_heavy_merges" for reason in reasons):
        add("table_merged_cells", "low",
            "数据行合并单元格 {} 个（若数据可还原，优先重排 HTML）".format(
                metrics["data_merged_cells"]))
    if metrics["multi_level_header"] and not any(
            reason["kind"] == "table_multi_header_misaligned" for reason in reasons):
        add("table_multi_level_header", "low",
            "多层表头（{} 行）：需核对 HTML th 是否忠实（可还原优先）".format(
                metrics["header_rows"]))
    if metrics["cols"] >= 12:
        add("table_over_wide", "low",
            "超宽表格（{} 列）：EPUB/TeX 可能溢出，需评估图片兜底".format(
                metrics["cols"]))
    if metrics["rows"] >= 30:
        add("table_long_rows", "low",
            "超长表格（{} 行）：跨页/分页渲染需评估".format(metrics["rows"]))
    if metrics["max_cell_chars"] >= 300:
        add("table_cell_text_bloat", "low",
            "单元格文字过长（最长 {} 字，可能粘连/错格）".format(
                metrics["max_cell_chars"]))

    contd = block.get("contd", -1)
    table_merge = block.get("table_merge", -1)
    cross_page = ((_is_int(contd) and contd >= 0)
                  or (_is_int(table_merge) and table_merge >= 0))
    if cross_page:
        add("table_cross_page", "low",
            "跨页续表标记（contd/table_merge）：渲染需拼接；图片兜底请用 stitch 资产")

    if not reasons:
        return None
    fallback_kinds = {"table_cell_image", "table_border_artifacts",
                      "table_multi_header_misaligned", "table_heavy_merges"}
    restorable_kinds = {"table_colspan_over_header", "table_row_column_mismatch",
                        "table_empty_column", "table_merged_cells"}
    kinds = {reason["kind"] for reason in reasons}
    if kinds & fallback_kinds:
        verdict, severity = "fallback", "high"
    elif kinds & restorable_kinds:
        verdict, severity = "restorable", "medium"
    else:
        verdict, severity = "review", "low"
    return verdict, severity, reasons


def _clip_text(text, limit=160):
    text = re.sub(r"\s+", " ", text or "").strip()
    if len(text) > limit:
        return text[:limit] + "…"
    return text


def _table_scan_candidate(block, metrics, verdict, severity, reasons):
    labels = [label for label in metrics.get("labels", []) if label]
    return {
        "block_id": block.get("id"),
        "page": block.get("page"),
        "verdict": verdict,
        "severity": severity,
        "suggested_action": verdict,
        "reasons": reasons,
        "metrics": metrics,
        "snippet": _clip_text(" / ".join(labels)),
    }


@tool(
    name="table_complexity_scan",
    summary="只读评估 popo table 块复杂度（列数/合并/多层表头/表内嵌图/框线字符/单元格文字/"
            "行列不齐/跨页续表），输出 fallback_candidates（verdict=fallback|restorable|review，"
            "带理由与建议），失败方向=少报",
    params={
        "ids": {"type": "list[int]", "required": False,
                "desc": "只评估这些 table 块 id（缺省扫描全部 table 块）"},
        "max_candidates": {"type": "int", "required": False, "default": 50,
                           "desc": "候选最多返回条数（默认 50；cap 只影响返回条数，"
                                   "total/counts 仍是全量）"},
    },
    returns={
        "fallback_candidates": "list[{block_id, page, verdict: fallback|restorable|review, "
                               "severity: high|medium|low, suggested_action, "
                               "reasons:[{kind, severity, detail}], metrics:{...}, "
                               "snippet}]（只含有信号的表）",
        "counts": "dict[kind -> int]：各信号命中表数（全量，cap 前）",
        "verdict_counts": "dict[fallback|restorable|review -> int]（全量）",
        "total": "int：候选总数（cap 前）",
        "truncated": "bool：候选数超过 max_candidates",
        "scope": "dict：tables_scanned / tables_with_signals / pages / max_candidates / "
                 "skipped_already_marked",
        "note": "str：口径说明（只读、只报候选、失败方向=少报）",
    },
    tags=("table", "read"),
)
def table_complexity_scan(ctx, params):
    max_candidates = optional_int(params, "max_candidates", 50, minimum=1)
    try:
        blocks = ctx.popo_blocks
    except BcaError as exc:
        return {
            "fallback_candidates": [], "counts": {}, "verdict_counts": {},
            "total": 0, "truncated": False,
            "scope": {"tables_scanned": 0, "tables_with_signals": 0, "pages": 0,
                      "max_candidates": max_candidates,
                      "skipped_already_marked": 0},
            "note": _TABLE_COMPLEXITY_NOTE
                    + "popo_blocks 不可读（{}）：跳过（软失败）".format(
                        _clip_text(str(exc), 120)),
        }

    filter_ids = None
    if "ids" in params and params.get("ids") is not None:
        filter_ids = _parse_id_list(params.get("ids"), "ids")
        by_id = _index_blocks(blocks)
        missing = [block_id for block_id in filter_ids if block_id not in by_id]
        if missing:
            raise BcaError("ids 含不存在的块: {}".format(
                ", ".join(str(item) for item in missing)))
        not_table = [block_id for block_id in filter_ids
                     if by_id[block_id].get("type") != "table"]
        if not_table:
            raise BcaError("ids 含非 table 块: {}（本工具只评估 table）".format(
                ", ".join(str(item) for item in not_table)))

    candidates = []
    tables_scanned = 0
    skipped_already_marked = 0
    pages = set()
    for block in blocks or []:
        if not isinstance(block, dict) or block.get("type") != "table":
            continue
        if filter_ids is not None and block.get("id") not in filter_ids:
            continue
        tables_scanned += 1
        page = block.get("page")
        if _is_int(page):
            pages.add(page)
        if isinstance(block.get("render_as_image"), dict):
            skipped_already_marked += 1
            continue
        metrics = _table_metrics(block.get("content"))
        if metrics is None:
            continue
        classified = _classify_table(metrics, block)
        if classified is None:
            continue
        verdict, severity, reasons = classified
        candidates.append(
            _table_scan_candidate(block, metrics, verdict, severity, reasons))

    severity_rank = {"high": 0, "medium": 1, "low": 2}
    candidates.sort(key=lambda item: (
        severity_rank.get(item["severity"], 3),
        item["page"] if _is_int(item["page"]) else 0,
        item["block_id"] if _is_int(item["block_id"]) else -1,
    ))
    counts = {}
    verdict_counts = {"fallback": 0, "restorable": 0, "review": 0}
    for candidate in candidates:
        verdict_counts[candidate["verdict"]] = (
            verdict_counts.get(candidate["verdict"], 0) + 1)
        for reason in candidate["reasons"]:
            counts[reason["kind"]] = counts.get(reason["kind"], 0) + 1
    capped = candidates[:max_candidates]
    note = _TABLE_COMPLEXITY_NOTE
    if filter_ids is not None and not candidates:
        note += "指定 ids 里没有需要报的表（干净/不可解析/已标图片兜底）。"
    elif not candidates:
        note += "没有命中信号的 table 块（干净表不报）。"
    return {
        "fallback_candidates": capped,
        "counts": counts,
        "verdict_counts": verdict_counts,
        "total": len(candidates),
        "truncated": len(candidates) > max_candidates,
        "scope": {"tables_scanned": tables_scanned,
                  "tables_with_signals": len(candidates),
                  "pages": len(pages),
                  "max_candidates": max_candidates,
                  "skipped_already_marked": skipped_already_marked},
        "note": note,
    }
