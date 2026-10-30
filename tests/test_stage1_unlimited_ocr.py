"""Unlimited-OCR 2 云 API Provider 单测：契约映射 / 分片偏移 / 失败方向。

全部 mock，无网络。对应调研记录 wiki/11-unlimited-ocr2.md。
运行：.venv/Scripts/python.exe tests/test_stage1_unlimited_ocr.py
"""
import base64
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import fitz  # noqa: E402

import config  # noqa: E402
import stage1_unlimited_ocr as uocr  # noqa: E402
from stage1_unlimited_ocr import (  # noqa: E402
    UnlimitedOcrProvider,
    _bind_captions,
    _convert_page,
    _infer_page_size,
    _norm_bbox,
    _save_image,
    _title_level,
)

_PNG_1PX = base64.b64encode(
    base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8"
        "z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")).decode("ascii")


def _make_pdf(path: Path, n_pages: int = 3) -> None:
    doc = fitz.open()
    for i in range(n_pages):
        page = doc.new_page()
        page.insert_text((72, 72), f"test page {i}")
    doc.save(str(path))
    doc.close()


def _layout(typ, text="", position=None, **kw):
    item = {"type": typ, "text": text, "position": position or [100, 100, 300, 40]}
    item.update(kw)
    return item


def _page(layouts, page_num=0, page_w=1000, page_h=2000,
          tables=None, images=None, markdown=""):
    return {
        "page_num": page_num,
        "markdown": markdown,
        "layouts": layouts,
        "tables": tables or [],
        "images": images or [],
        "meta": {"page_width": page_w, "page_height": page_h},
    }


class _Resp:
    def __init__(self, status=200, payload=None, content=b"", headers=None):
        self.status_code = status
        self._payload = payload
        self.content = content
        self.text = content.decode("utf-8", errors="replace") if content else ""
        self.headers = headers or {}

    def json(self):
        if self._payload is None:
            raise ValueError("no json")
        return self._payload


class _FakeHttp:
    """按 URL 路由的假 requests：token / submit / query / parse / markdown。"""

    def __init__(self, results, markdown="MD"):
        self._results = list(results) if isinstance(results, list) else [results]
        self._markdown = markdown
        self.calls = []
        self._parse_idx = 0
        self._queries = 0

    def get(self, url, params=None, timeout=None):
        self.calls.append(("GET", url, params))
        if "oauth/2.0/token" in url:
            return _Resp(200, {"access_token": "tok-123"})
        if url.startswith("https://parse.example/"):
            idx = min(self._parse_idx, len(self._results) - 1)
            self._parse_idx += 1
            payload = self._results[idx]
            if isinstance(payload, Exception):
                raise payload
            return _Resp(200, content=json.dumps(payload).encode("utf-8"))
        if url.startswith("https://md.example/"):
            return _Resp(200, content=self._markdown.encode("utf-8"))
        raise AssertionError(f"unexpected GET {url}")

    def post(self, url, data=None, timeout=None):
        self.calls.append(("POST", url, data))
        if "/task/query" in url:
            self._queries += 1
            self._queries_total = getattr(self, "_queries_total", 0) + 1
            result = {
                "task_id": "task-x",
                "status": "success",
                "markdown_url": "https://md.example/doc.md",
                "parse_result_url": "https://parse.example/doc.json",
            }
            return _Resp(200, {"error_code": 0, "error_msg": "success",
                               "result": result})
        if "/unlimited-ocr-parser/task" in url:
            return _Resp(200, {"error_code": 0, "error_msg": "success",
                               "result": {"task_id": "task-x"}})
        raise AssertionError(f"unexpected POST {url}")


class _Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.pdf = self.tmp / "tiny.pdf"
        _make_pdf(self.pdf, 3)
        self._ak, self._sk = config.UNLIMITED_OCR_AK, config.UNLIMITED_OCR_SK
        config.UNLIMITED_OCR_AK = "ak-test"
        config.UNLIMITED_OCR_SK = "sk-test"
        self._sleep = uocr.time.sleep
        uocr.time.sleep = lambda *_: None  # 重试退避不真睡

    def tearDown(self):
        config.UNLIMITED_OCR_AK, config.UNLIMITED_OCR_SK = self._ak, self._sk
        uocr.time.sleep = self._sleep


class ConversionTest(unittest.TestCase):
    def test_title_level_from_sub_type(self):
        self.assertEqual(_title_level({"sub_type": "title_3"}), 3)
        self.assertEqual(_title_level({"sub_type": "title_12"}), 12)
        self.assertEqual(_title_level({"sub_type": ""}), 1)
        self.assertEqual(_title_level({}), 1)

    def test_norm_bbox_scales_to_0_1000(self):
        lay = {"position": [100, 200, 300, 100]}
        self.assertEqual(_norm_bbox(lay, 1000, 2000), [100, 100, 400, 150])
        self.assertEqual(_norm_bbox({"position": [0, 0, 1000, 2000]}, 1000, 2000),
                         [0, 0, 1000, 1000])
        # 越界截断
        self.assertEqual(_norm_bbox({"position": [-50, -50, 2000, 3000]}, 1000, 2000),
                         [0, 0, 1000, 1000])
        # 非法 / 缺失页面尺寸
        self.assertIsNone(_norm_bbox({"position": [10, 10, 0, 0]}, 1000, 2000))
        self.assertIsNone(_norm_bbox({"position": [10, 10, 20, 20]}, 0, 0))

    def test_norm_bbox_polygon_fallback(self):
        lay = {"polygon": [[10, 20], [210, 20], [210, 120], [10, 120]]}
        self.assertEqual(_norm_bbox(lay, 1000, 2000), [10, 10, 210, 60])

    def test_infer_page_size_from_layouts(self):
        layouts = [{"position": [0, 0, 800, 1000]},
                   {"polygon": [[0, 0], [1200, 0], [1200, 500]]}]
        self.assertEqual(_infer_page_size(layouts), (1200, 1000))
        self.assertEqual(_infer_page_size([]), (0, 0))

    def test_official_sample_json_mapping(self):
        """官方文档「页面结果示例」原样 JSON → 契约（bbox 归一化/标题层级）。"""
        parse_result = {
            "file_name": "example.png",
            "file_id": "file-example",
            "pages": [{
                "page_id": "page-example",
                "page_num": 0,
                "page_angle": 0,
                "layouts": [{
                    "layout_id": "layout-example",
                    "type": "title",
                    "sub_type": "",
                    "text": "数学 第五节练习",
                    "position": [55, 103, 230, 33],
                    "polygon": [[55, 103], [285, 103], [285, 136], [55, 136]],
                }],
                "tables": [],
                "images": [],
                "meta": {"page_width": 1240, "page_height": 1754},
            }],
        }
        page = parse_result["pages"][0]
        with tempfile.TemporaryDirectory() as td:
            blocks, _md = _convert_page(page, 0, Path(td))
        self.assertEqual(len(blocks), 1)
        block = blocks[0]
        self.assertEqual(block["type"], "text")
        self.assertEqual(block["text"], "数学 第五节练习")
        self.assertEqual(block["text_level"], 1)
        self.assertEqual(block["bbox"], [44, 59, 230, 78])
        self.assertEqual(block["page_idx"], 0)
    def test_convert_page_maps_all_types(self):
        layouts = [
            _layout("title", "第二章", [50, 50, 900, 60],
                    sub_type="title_2"),
            _layout("text", "正文第一段", [50, 120, 900, 100]),
            _layout("table", "单元格", [50, 240, 900, 200],
                    layout_id="t1"),
            _layout("image", "", [50, 460, 900, 300], layout_id="i1"),
            _layout("image_caption", "图1 示意图", [50, 770, 900, 40]),
            _layout("equation", "x^2+y^2=1", [50, 830, 300, 40]),
            _layout("header", "书名", [50, 10, 600, 30]),
            _layout("page_number", "12", [450, 1950, 100, 30]),
            _layout("seal", "", [700, 1500, 200, 200]),
        ]
        tables = [{"layout_id": "t1", "table_html": "<table><tr><td>A</td></tr></table>",
                   "markdown": "| A |"}]
        images = [{"layout_id": "i1",
                   "data_url": f"data:image/png;base64,{_PNG_1PX}"}]
        page = _page(layouts, page_num=0, page_w=1000, page_h=2000,
                     tables=tables, images=images)
        with tempfile.TemporaryDirectory() as td:
            blocks, md = _convert_page(page, 5, Path(td))
            types = [b["type"] for b in blocks]
            self.assertEqual(types, ["text", "text", "table", "image",
                                     "equation", "header", "page_number"])
            title = blocks[0]
            self.assertEqual(title["text_level"], 2)
            self.assertEqual(title["page_idx"], 5)
            self.assertEqual(title["bbox"], [50, 25, 950, 55])
            self.assertIn("<table>", blocks[2]["table_body"])
            self.assertEqual(blocks[2]["table_caption"], [])
            img = blocks[3]
            self.assertEqual(img["image_caption"], ["图1 示意图"])
            self.assertTrue((Path(td) / img["img_path"]).exists())
            # 页 markdown 缺失时按 layout 文本回退（留档用）
            self.assertIn("第二章", md)


class ParseTest(_Base):
    def _result(self, n_pages=3, page_num_start=0):
        pages = []
        for i in range(n_pages):
            pages.append(_page(
                [_layout("title", f"第{i + 1}章", [50, 50, 900, 60],
                         sub_type="title_1"),
                 _layout("text", f"正文{i + 1}", [50, 120, 900, 100])],
                page_num=page_num_start + i))
        return {"file_name": "tiny.pdf", "pages": pages}

    def test_parse_end_to_end(self):
        fake = _FakeHttp(self._result(3), markdown="整份 MD")
        out = self.tmp / "book"
        with mock.patch.object(uocr, "requests", fake):
            info = UnlimitedOcrProvider().parse(
                str(self.pdf), str(out), progress=lambda *a, **k: None)
        self.assertEqual(len(info["content_list"]), 6)
        self.assertEqual([b["page_idx"] for b in info["content_list"]],
                         [0, 0, 1, 1, 2, 2])
        md = (out / "unlimited_ocr" / "tiny.md").read_text(encoding="utf-8")
        self.assertEqual(md, "整份 MD")
        cl = json.loads((out / "unlimited_ocr" /
                         "tiny_content_list.json").read_text(encoding="utf-8"))
        self.assertEqual(len(cl), 6)
        self.assertTrue((out / "unlimited_ocr" / "images").is_dir())
        # 提交载荷：file_data 必须是 PDF 的 base64，file_name 带 .pdf
        posts = [c for c in fake.calls if c[0] == "POST"]
        submit = next(c for c in posts
                       if "unlimited-ocr-parser/task" in c[1])
        raw = base64.b64decode(submit[2]["file_data"])
        self.assertTrue(raw.startswith(b"%PDF"))
        self.assertTrue(submit[2]["file_name"].endswith(".pdf"))
        self.assertIn("access_token=tok-123", submit[1])
        # token 只取一次（提交+轮询复用）
        gets = [c for c in fake.calls if c[0] == "GET" and "oauth" in c[1]]
        self.assertEqual(len(gets), 1)
        self.assertEqual(gets[0][2]["client_id"], "ak-test")

    def test_chunk_page_offsets(self):
        fake = _FakeHttp([self._result(2, 0), self._result(1, 0)])
        out = self.tmp / "book"
        with mock.patch.object(uocr, "_split_pdf_chunks", lambda *a, **k: [
                (self.pdf, 0, 1), (self.pdf, 2, 2)]), \
                mock.patch.object(uocr, "requests", fake):
            info = UnlimitedOcrProvider().parse(str(self.pdf), str(out))
        self.assertEqual([b["page_idx"] for b in info["content_list"]],
                         [0, 0, 1, 1, 2, 2])


    def test_token_refresh_on_invalid_token_code(self):
        """官方错误码 100/110/111：刷新 access_token 后重试成功。"""
        fake = _FakeHttp(self._result(3))
        real_post = fake.post
        state = {"first": True}

        def flaky_post(url, data=None, timeout=None):
            if "/task/query" in url and state["first"]:
                state["first"] = False
                return _Resp(200, {"error_code": 110,
                                   "error_msg": "access token invalid"})
            return real_post(url, data=data, timeout=timeout)
        fake.post = flaky_post
        out = self.tmp / "book"
        with mock.patch.object(uocr, "requests", fake):
            info = UnlimitedOcrProvider().parse(str(self.pdf), str(out))
        self.assertEqual(len(info["content_list"]), 6)
        token_gets = [c for c in fake.calls
                      if c[0] == "GET" and "oauth" in c[1]]
        self.assertEqual(len(token_gets), 2)  # 首次 + 失效后刷新
    def test_missing_credentials_raises(self):
        config.UNLIMITED_OCR_AK = ""
        with self.assertRaises(RuntimeError) as ctx:
            UnlimitedOcrProvider().parse(str(self.pdf), str(self.tmp / "book"))
        self.assertIn("UNLIMITED_OCR_AK", str(ctx.exception))

    def test_api_error_code_raises(self):
        fake = _FakeHttp(self._result(3))
        real_post = fake.post

        def bad_post(url, data=None, timeout=None):
            if "/task/query" in url:
                return _Resp(200, {"error_code": 282007,
                                   "error_msg": "task not exist"})
            return real_post(url, data=data, timeout=timeout)
        fake.post = bad_post
        with mock.patch.object(uocr, "requests", fake):
            with self.assertRaises(RuntimeError) as ctx:
                UnlimitedOcrProvider().parse(str(self.pdf), str(self.tmp / "book"))
        self.assertIn("282007", str(ctx.exception))

    def test_page_count_mismatch_fails(self):
        fake = _FakeHttp(self._result(1))
        out = self.tmp / "book"
        with mock.patch.object(uocr, "requests", fake):
            with self.assertRaises(RuntimeError) as ctx:
                UnlimitedOcrProvider().parse(str(self.pdf), str(out))
        self.assertIn("页数不一致", str(ctx.exception))
        # 失败方向=不动作：不产出 content_list 缓存
        self.assertFalse((out / "unlimited_ocr" /
                          "tiny_content_list.json").exists())

    def test_task_failed_message(self):
        fake = _FakeHttp(self._result(3))

        def failed_post(url, data=None, timeout=None):
            if "/task/query" in url:
                return _Resp(200, {"error_code": 0, "result": {
                    "task_id": "task-x", "status": "failed",
                    "task_error": "额度不足"}})
            return _Resp(200, {"error_code": 0,
                               "result": {"task_id": "task-x"}})
        fake.post = failed_post
        with mock.patch.object(uocr, "requests", fake):
            with self.assertRaises(RuntimeError) as ctx:
                UnlimitedOcrProvider().parse(str(self.pdf), str(self.tmp / "book"))
        self.assertIn("额度不足", str(ctx.exception))


class CaptionAndImageTest(unittest.TestCase):
    def test_caption_without_image_degrades_to_text(self):
        blocks = [{"type": "__caption__", "text": "图注", "bbox": [0, 0, 10, 10],
                   "page_idx": 0}]
        out = _bind_captions(blocks)
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["type"], "text")
        self.assertEqual(out[0]["text"], "图注")

    def test_caption_after_image_binds(self):
        image = {"type": "image", "img_path": "a.png", "image_caption": [],
                 "bbox": [0, 0, 10, 10], "page_idx": 0}
        cap = {"type": "__caption__", "text": "图1", "bbox": [0, 0, 10, 10],
               "page_idx": 0}
        out = _bind_captions([image, cap])
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["image_caption"], ["图1"])

    def test_save_image_data_url(self):
        with tempfile.TemporaryDirectory() as td:
            name = _save_image(f"data:image/png;base64,{_PNG_1PX}", "p000_001",
                               Path(td))
            self.assertEqual(name, "p000_001.png")
            self.assertTrue((Path(td) / name).stat().st_size > 0)

    def test_save_image_bad_data_returns_none(self):
        with tempfile.TemporaryDirectory() as td:
            self.assertIsNone(_save_image("data:image/png;base64,!!!!", "x",
                                          Path(td)))
            self.assertIsNone(_save_image(None, "x", Path(td)))


if __name__ == "__main__":
    unittest.main(verbosity=2)
