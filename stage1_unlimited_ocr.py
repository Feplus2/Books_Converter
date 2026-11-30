"""Stage 1 Unlimited-OCR 2 云 API Provider。

百度智能云「文档解析（Unlimited-OCR）」异步任务 API → content_list 契约。
接口文档：https://cloud.baidu.com/doc/OCR/s/fmr1p39gb（2026-10-27 版）

流程：
  1) GET  {base}/oauth/2.0/token  (client_credentials, AK/SK) → access_token
  2) POST {base}/rest/2.0/brain/online/v2/unlimited-ocr-parser/task
         x-www-form-urlencoded: file_data=base64(pdf), file_name=xxx.pdf
         → result.task_id
  3) POST .../task/query  (task_id) 轮询 status: pending/running/success/failed
         → result.markdown_url / parse_result_url（链接有效期 30 天）
  4) GET parse_result_url → JSON: pages[].{page_num, markdown, layouts[], tables[],
         images[], meta{page_width, page_height}}

硬限制：PDF ≤500 页；base64 文件 ≤50MB（超过需 file_url，本项目不采用）；
提交 QPS 2 / 查询 QPS 2（2026-11-22官方文档）。分片按页数 500 与原始字节 35MB 双天花板物理切片
（35MB × 4/3 ≈ 47MB base64，留余量），page_idx 按片偏移校正。

失败方向 = 不动作（铁律 0）：页数对不上、任务失败、结果缺字段 → 明确报错，
绝不产出错位缓存；图片下载失败 → 丢图保文（告警，不静默改页码）。
"""

import base64
import json
import logging
import os
import re
import time
import urllib.parse
from pathlib import Path

import fitz  # PyMuPDF：页数 / 物理切片
import requests

import config
from stage1_mineru import _split_pdf_chunks

logger = logging.getLogger(__name__)

_SUBMIT_PATH = "/rest/2.0/brain/online/v2/unlimited-ocr-parser/task"
_QUERY_PATH = "/rest/2.0/brain/online/v2/unlimited-ocr-parser/task/query"
_TOKEN_PATH = "/oauth/2.0/token"

# 官方硬限制：PDF ≤500 页、base64 ≤50MB（>50MB 需 file_url）。
# 字节按 35MB 原始文件控片（base64 膨胀 4/3 → ≈47MB）。
_MAX_PAGES_PER_TASK = 500
_CHUNK_MAX_BYTES = 35 * 1024 * 1024
_SUBMIT_TIMEOUT = 300
_DOWNLOAD_TIMEOUT = 300

# access_token 失效/过期（百度错误码），换 token 重试一次
_TOKEN_INVALID_CODES = {100, 110, 111}

_TITLE_LEVEL_RE = re.compile(r"title_(\d+)$")
# 模块导入时固化请求异常类型，避免测试替换 requests 模块后解析失败
_REQUEST_EXC = (requests.RequestException, TimeoutError)


class _TokenInvalid(Exception):
    """access_token 失效（error_code 110/111）：上层刷新后重试一次。"""


class _ApiError(RuntimeError):
    """API 明确返回的业务错误；retryable=False 的（配额/鉴权/参数）不重试。"""

    def __init__(self, message: str, retryable: bool = False) -> None:
        super().__init__(message)
        self.retryable = retryable


def _count_pages(pdf_path: str) -> int:
    doc = fitz.open(pdf_path)
    n = doc.page_count
    doc.close()
    return n


def _api_url(path: str) -> str:
    return config.UNLIMITED_OCR_API_URL.rstrip("/") + path


def _checked_json(resp, action: str) -> dict:
    """校验 HTTP 状态 + 百度 error_code；token 失效抛 _TokenInvalid。"""
    if resp.status_code >= 400:
        raise _ApiError(
            f"Unlimited OCR {action}失败 HTTP {resp.status_code}: "
            f"{resp.text[:300]}",
            retryable=resp.status_code >= 500 or resp.status_code == 429)
    try:
        data = resp.json()
    except ValueError as e:
        raise _ApiError(
            f"Unlimited OCR {action}返回非 JSON: {resp.text[:300]}",
            retryable=True) from e
    code = int(data.get("error_code") or 0)
    if code != 0:
        if code in _TOKEN_INVALID_CODES:
            raise _TokenInvalid(data.get("error_msg") or str(code))
        raise _ApiError(
            f"Unlimited OCR {action}失败（error_code={code}）: "
            f"{data.get('error_msg') or data}")
    return data


class UnlimitedOcrProvider:
    """百度智能云 文档解析（Unlimited-OCR）→ content_list.json + images/ + md。"""

    name = "unlimited_ocr"

    def __init__(self) -> None:
        self._token: str | None = None

    # ------------------------------------------------------------------
    # 主入口
    # ------------------------------------------------------------------
    def parse(self, pdf_path: str, work_dir: str, ocr: bool = True,
              progress=None, **_opts) -> dict:
        if not config.UNLIMITED_OCR_AK or not config.UNLIMITED_OCR_SK:
            raise RuntimeError(
                "未配置 UNLIMITED_OCR_AK / UNLIMITED_OCR_SK，无法调用 "
                "Unlimited-OCR 云 API（在百度智能云控制台创建应用取 AK/SK 后"
                "填入 .env 或设置面板）")

        pdf_path = Path(pdf_path)
        stem = pdf_path.stem
        out_dir = Path(work_dir) / self.name
        out_dir.mkdir(parents=True, exist_ok=True)
        images_out = out_dir / "images"
        images_out.mkdir(parents=True, exist_ok=True)
        report = progress or (lambda *a, **kw: None)

        total_pages = _count_pages(str(pdf_path))
        chunk_dir = out_dir / "_chunks"
        run_tag = f"uocr-{os.getpid()}"
        chunks = _split_pdf_chunks(
            pdf_path, chunk_dir, max_pages=_MAX_PAGES_PER_TASK,
            max_bytes=_CHUNK_MAX_BYTES, run_tag=run_tag)
        logger.info(f"Stage 1: Unlimited-OCR 解析 '{pdf_path.name}'")
        logger.info(f"  {total_pages} 页，分 {len(chunks)} 片提交云端"
                    f"（单任务 ≤{_MAX_PAGES_PER_TASK} 页/≤35MB）")

        all_blocks: list[dict] = []
        md_parts: list[str] = []
        try:
            for idx, (chunk_path, start, end) in enumerate(chunks):
                expect = end - start + 1
                report(f"片 {idx + 1}/{len(chunks)}: 第 {start + 1}-{end + 1} 页"
                       f" 正在提交...", idx / len(chunks))
                logger.info(f"  片 {idx + 1}/{len(chunks)}: "
                            f"第 {start + 1}-{end + 1} 页 ...")
                t0 = time.time()
                result = self._run_chunk(chunk_path, report)
                pages = result.get("pages") or []
                if len(pages) != expect:
                    raise RuntimeError(
                        f"Unlimited OCR 页数不一致（片 {idx + 1}）：期望 {expect} 页，"
                        f"返回 {len(pages)} 页。拒绝写入可能错位的缓存。")
                page_mds: list[str] = []
                for i, page in enumerate(pages):
                    page_num = page.get("page_num")
                    local = (page_num if isinstance(page_num, int)
                             and 0 <= page_num < expect else i)
                    global_idx = start + local
                    blocks, page_md = _convert_page(page, global_idx, images_out)
                    all_blocks.extend(blocks)
                    page_mds.append(page_md)
                # 整份 Markdown 优先（官方文档：整份结果优先使用 markdown_url）
                chunk_md = str(result.get("_markdown_text") or "").strip()
                md_parts.append(chunk_md or "\n\n".join(m for m in page_mds if m))
                report(f"片 {idx + 1}/{len(chunks)}: 完成 — {len(pages)} 页, "
                       f"耗时 {time.time() - t0:.0f}s", (idx + 1) / len(chunks))
                logger.info(f"    完成: {len(pages)} 页, 累计 "
                            f"{len(all_blocks)} blocks, 耗时 {time.time() - t0:.0f}s")
        finally:
            self._cleanup_chunks(chunk_dir)

        merged_md = "\n\n".join(md for md in md_parts if md).strip()
        (out_dir / f"{stem}.md").write_text(merged_md, encoding="utf-8")
        (out_dir / f"{stem}_content_list.json").write_text(
            json.dumps(all_blocks, ensure_ascii=False, indent=2), encoding="utf-8")
        logger.info(f"  合并完成: {len(merged_md):,} 字符, "
                    f"{len(all_blocks)} 个内容块")
        return {
            "markdown": merged_md,
            "content_list": all_blocks,
            "images_dir": str(images_out),
        }

    @staticmethod
    def _cleanup_chunks(chunk_dir: Path) -> None:
        # 只清本 provider 自己创建的临时切片目录；原文件零拷贝场景目录不存在
        try:
            if not chunk_dir.exists():
                return
            for p in chunk_dir.glob("*.pdf"):
                try:
                    p.unlink()
                except OSError:
                    pass
            chunk_dir.rmdir()
        except OSError as e:
            logger.warning(f"  临时切片清理失败（不影响产物）: {e}")

    # ------------------------------------------------------------------
    # 单个分片：token → 提交 → 轮询 → 下载 JSON/Markdown
    # ------------------------------------------------------------------
    def _run_chunk(self, chunk_path: Path, report) -> dict:
        last_error: Exception | None = None
        for attempt in range(3):
            try:
                token = self._get_token()
                task_id = self._submit(token, chunk_path)
                logger.info(f"    taskId: {task_id}")
                result = self._wait_task(token, task_id, report)
                return self._download_result(result)
            except _TokenInvalid as e:
                logger.warning(f"    access_token 失效（{e}），刷新后重试")
                self._token = None
                last_error = e
            except _ApiError as e:
                # 业务错误（配额/鉴权/参数）重试也不会好，直接抛
                if not e.retryable:
                    raise
                last_error = e
                if attempt < 2:
                    wait = (attempt + 1) * 10
                    logger.warning(f"    尝试 {attempt + 1}/3 失败，"
                                   f"{wait}s 后重试: {e}")
                    time.sleep(wait)
            except _REQUEST_EXC as e:
                last_error = e
                if attempt < 2:
                    wait = (attempt + 1) * 10
                    logger.warning(f"    尝试 {attempt + 1}/3 失败，"
                                   f"{wait}s 后重试: {e}")
                    time.sleep(wait)
        assert last_error is not None
        raise last_error

    def _get_token(self) -> str:
        if self._token:
            return self._token
        params = {
            "grant_type": "client_credentials",
            "client_id": config.UNLIMITED_OCR_AK,
            "client_secret": config.UNLIMITED_OCR_SK,
        }
        resp = requests.get(_api_url(_TOKEN_PATH), params=params, timeout=30)
        if resp.status_code >= 400:
            raise RuntimeError(
                f"Unlimited OCR 获取 access_token 失败 HTTP "
                f"{resp.status_code}: {resp.text[:300]}")
        try:
            data = resp.json()
        except ValueError as e:
            raise RuntimeError("Unlimited OCR token 返回非 JSON") from e
        token = data.get("access_token")
        if not token:
            raise RuntimeError(
                f"Unlimited OCR 获取 access_token 失败: "
                f"{data.get('error_description') or data}")
        self._token = str(token)
        return self._token

    def _submit(self, token: str, chunk_path: Path) -> str:
        url = _api_url(_SUBMIT_PATH) + "?" + urllib.parse.urlencode(
            {"access_token": token})
        file_data = base64.b64encode(chunk_path.read_bytes()).decode("ascii")
        data = {"file_data": file_data, "file_name": chunk_path.name}
        resp = requests.post(url, data=data, timeout=_SUBMIT_TIMEOUT)
        payload = _checked_json(resp, "提交任务")
        raw_result = payload.get("result")
        result = raw_result if isinstance(raw_result, dict) else {}
        task_id = result.get("task_id")
        if not task_id:
            raise RuntimeError(f"Unlimited OCR 提交未返回 task_id: {payload}")
        return str(task_id)

    def _wait_task(self, token: str, task_id: str, report) -> dict:
        url = _api_url(_QUERY_PATH) + "?" + urllib.parse.urlencode(
            {"access_token": token})
        deadline = time.monotonic() + config.UNLIMITED_OCR_TIMEOUT
        while True:
            resp = requests.post(url, data={"task_id": task_id}, timeout=60)
            payload = _checked_json(resp, "查询任务")
            raw_result = payload.get("result")
            result = raw_result if isinstance(raw_result, dict) else {}
            status = str(result.get("status") or "")
            if status == "success":
                if not result.get("parse_result_url"):
                    raise RuntimeError(
                        f"Unlimited OCR 任务 {task_id} 未返回 parse_result_url")
                if result.get("cost_page_num") is not None:
                    logger.info(f"    计费页数: {result.get('cost_page_num')}")
                return result
            if status == "failed":
                raise RuntimeError(
                    f"Unlimited OCR 任务 {task_id} 失败: "
                    f"{result.get('task_error') or result}")
            report(f"解析中（{status or 'pending'}）...", None)
            if time.monotonic() >= deadline:
                raise TimeoutError(
                    f"Unlimited OCR 任务 {task_id} 超时"
                    f"（>{config.UNLIMITED_OCR_TIMEOUT}s）")
            time.sleep(config.UNLIMITED_OCR_POLL_INTERVAL)

    def _download_result(self, result: dict) -> dict:
        parse_url = str(result.get("parse_result_url") or "")
        resp = requests.get(parse_url, timeout=_DOWNLOAD_TIMEOUT)
        if resp.status_code >= 400:
            raise RuntimeError(
                f"Unlimited OCR 下载解析结果失败 HTTP {resp.status_code}")
        try:
            data = json.loads(resp.content.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as e:
            raise RuntimeError("Unlimited OCR 解析结果不是合法 JSON") from e
        if not isinstance(data, dict) or not data.get("pages"):
            raise RuntimeError("Unlimited OCR 解析结果缺少 pages 字段")
        md_url = str(result.get("markdown_url") or "")
        if md_url:
            try:
                md_resp = requests.get(md_url, timeout=_DOWNLOAD_TIMEOUT)
                if md_resp.status_code < 400:
                    data["_markdown_text"] = md_resp.text
            except requests.RequestException as e:
                logger.warning(f"    markdown_url 下载失败（回退按页 markdown）: {e}")
        return data


# ======================================================================
# 结果 JSON → content_list 契约
# ======================================================================

_TEXT_TYPES = {"text", "title"}
_NOISE_TYPES = {"header", "footer", "page_number", "aside_text"}
_FOOTNOTE_TYPES = {"footnote", "page_footnote"}
_IMAGE_TYPES = {"image", "figure", "chart"}
_CAPTION_TYPES = {"image_caption", "image_footnote"}


def _convert_page(page: dict, page_idx: int, images_out: Path) -> tuple[list[dict], str]:
    """一页的 parse_result.pages[i] → (content_list 块列表, 该页 Markdown)。"""
    layouts = page.get("layouts") or []
    tables = {str(t.get("layout_id")): t for t in page.get("tables") or []}
    images = {str(im.get("layout_id")): im for im in page.get("images") or []}
    meta = page.get("meta") or {}
    page_w = _to_int(meta.get("page_width"))
    page_h = _to_int(meta.get("page_height"))
    if not page_w or not page_h:
        page_w, page_h = _infer_page_size(layouts)

    blocks: list[dict] = []
    n = len(layouts)
    for i, layout in enumerate(layouts):
        block = _layout_to_block(layout, i, n, page_idx, page_w, page_h,
                                 tables, images, images_out)
        if block is not None:
            blocks.append(block)
    blocks = _bind_captions(blocks)
    md = str(page.get("markdown") or "").strip()
    if not md:
        md = "\n\n".join(str(x.get("text") or "") for x in layouts).strip()
    return blocks, md


def _layout_to_block(layout: dict, index: int, total: int, page_idx: int,
                     page_w: int, page_h: int, tables: dict, images: dict,
                     images_out: Path) -> dict | None:
    typ = str(layout.get("type") or "").strip().lower()
    text = str(layout.get("text") or "").strip()
    bbox = _norm_bbox(layout, page_w, page_h) or _fallback_bbox(index, total)

    if typ in _NOISE_TYPES:
        return {"type": typ, "text": text, "bbox": bbox, "page_idx": page_idx}
    if typ in _FOOTNOTE_TYPES:
        return {"type": "page_footnote", "text": text,
                "bbox": bbox, "page_idx": page_idx}
    if typ == "equation":
        return {"type": "equation", "text": text,
                "bbox": bbox, "page_idx": page_idx}
    if typ == "table":
        table = tables.get(str(layout.get("layout_id"))) or {}
        body = (table.get("table_html") or table.get("markdown")
                or layout.get("html") or text)
        if not body:
            return None
        return {"type": "table", "table_body": body, "table_caption": [],
                "bbox": bbox, "page_idx": page_idx}
    if typ in _IMAGE_TYPES:
        image = images.get(str(layout.get("layout_id"))) or {}
        name = _save_image(image.get("data_url"),
                           f"p{page_idx:03d}_{index:03d}", images_out)
        if not name:
            logger.warning(f"    第 {page_idx + 1} 页图片块无可用 data_url"
                           f"（layout={layout.get('layout_id')}），丢图保文")
            return None
        return {"type": "image", "img_path": name, "image_caption": [],
                "bbox": bbox, "page_idx": page_idx}
    if typ in _CAPTION_TYPES:
        if not text:
            return None
        return {"type": "__caption__", "text": text,
                "bbox": bbox, "page_idx": page_idx}
    if typ == "seal":
        return None
    if typ == "title":
        level = _title_level(layout)
        return {"type": "text", "text": text, "text_level": level,
                "bbox": bbox, "page_idx": page_idx}
    if typ and typ not in _TEXT_TYPES:
        logger.debug(f"    未识别 layout type={typ!r}，按 text 处理")
    if not text:
        return None
    return {"type": "text", "text": text, "bbox": bbox, "page_idx": page_idx}


def _title_level(layout: dict) -> int:
    """sub_type title_1/title_2/... → text_level；缺省按 1 级。"""
    sub = str(layout.get("sub_type") or "")
    m = _TITLE_LEVEL_RE.search(sub)
    if m:
        return max(1, int(m.group(1)))
    return 1


def _bind_captions(blocks: list[dict]) -> list[dict]:
    """图注/图脚注绑定到同页最近图片；无图可绑 → 降级为普通 text（不丢内容）。"""
    out: list[dict] = []
    for idx, block in enumerate(blocks):
        if block.get("type") != "__caption__":
            out.append(block)
            continue
        text = block.get("text") or ""
        target = None
        for prev in reversed(out):
            if prev.get("type") == "image":
                target = prev
                break
            if prev.get("type") in ("table",):
                break
        if target is None:
            for nxt in blocks[idx + 1:]:
                if nxt.get("type") == "image":
                    target = nxt
                    break
                if nxt.get("type") == "table":
                    break
        if target is not None:
            target.setdefault("image_caption", []).append(text)
        else:
            out.append({"type": "text", "text": text,
                        "bbox": block["bbox"], "page_idx": block["page_idx"]})
    return out


# ----------------------------------------------------------------------
# bbox / 图片工具
# ----------------------------------------------------------------------

def _to_int(value) -> int:
    try:
        return int(round(float(value)))
    except (TypeError, ValueError):
        return 0


def _norm_bbox(layout: dict, page_w: int, page_h: int) -> list[int] | None:
    """position [x, y, w, h] + 页面宽高 → 0-1000 千分位 xyxy。"""
    if not page_w or not page_h:
        return None
    pos = layout.get("position")
    if not isinstance(pos, (list, tuple)) or len(pos) < 4:
        poly = layout.get("polygon")
        if not isinstance(poly, list) or not poly:
            return None
        xs = [_to_int(p[0]) for p in poly if isinstance(p, (list, tuple)) and len(p) >= 2]
        ys = [_to_int(p[1]) for p in poly if isinstance(p, (list, tuple)) and len(p) >= 2]
        if not xs or not ys:
            return None
        x1, y1, x2, y2 = min(xs), min(ys), max(xs), max(ys)
    else:
        x, y, w, h = (_to_int(v) for v in pos[:4])
        x1, y1, x2, y2 = x, y, x + w, y + h
    vals = [round(x1 / page_w * 1000), round(y1 / page_h * 1000),
            round(x2 / page_w * 1000), round(y2 / page_h * 1000)]
    vals = [min(max(v, 0), 1000) for v in vals]
    if vals[2] <= vals[0] or vals[3] <= vals[1]:
        return None
    return vals


def _infer_page_size(layouts: list[dict]) -> tuple[int, int]:
    """meta 缺 page_width/height 时的兜底：用全部 layout 的最大 extent 估页面尺寸。"""
    max_x = max_y = 0
    for layout in layouts:
        pos = layout.get("position")
        if isinstance(pos, (list, tuple)) and len(pos) >= 4:
            max_x = max(max_x, _to_int(pos[0]) + _to_int(pos[2]))
            max_y = max(max_y, _to_int(pos[1]) + _to_int(pos[3]))
        for point in layout.get("polygon") or []:
            if isinstance(point, (list, tuple)) and len(point) >= 2:
                max_x = max(max_x, _to_int(point[0]))
                max_y = max(max_y, _to_int(point[1]))
    return (max_x, max_y) if max_x >= 100 and max_y >= 100 else (0, 0)


def _fallback_bbox(index: int, total: int) -> list[int]:
    """缺 bbox 的块：按页内顺序合成单调递增 bbox（下游位置语义只需保序）。"""
    n = max(total, 1)
    step = 900 / n
    y1 = 20 + index * step
    return [20, round(y1), 980, round(min(y1 + step, 990))]


def _save_image(data_url, base_name: str, images_out: Path) -> str | None:
    """data:image/... 或 http(s) URL → 本地 images/ 文件；失败返回 None。"""
    if not data_url:
        return None
    try:
        if str(data_url).startswith("data:"):
            header, _, b64 = str(data_url).partition(",")
            mime = header[5:].split(";")[0]
            raw = base64.b64decode(b64)
        else:
            resp = requests.get(str(data_url), timeout=120)
            resp.raise_for_status()
            raw = resp.content
            mime = resp.headers.get("Content-Type", "")
        if not raw:
            return None
        ext = _guess_ext(raw, mime)
        name = f"{base_name}.{ext}"
        (images_out / name).write_bytes(raw)
        return name
    except Exception as e:  # noqa: BLE001 - 图片失败方向=丢图保文
        logger.warning(f"    图片保存失败（{base_name}）: {e}")
        return None


def _guess_ext(raw: bytes, mime: str) -> str:
    if raw[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if raw[:3] == b"\xff\xd8\xff":
        return "jpg"
    if raw[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "webp"
    mime = (mime or "").lower()
    for key, ext in (("png", "png"), ("jpeg", "jpg"), ("jpg", "jpg"),
                     ("webp", "webp"), ("gif", "gif"), ("bmp", "bmp")):
        if key in mime:
            return ext
    return "png"
