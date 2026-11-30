#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_bca_render_page.py —— render_page（真值 PDF 页 -> PNG，给多模态模型读版式）测试。

覆盖第 5 场新增的通用读页图工具：
- mode=page 每页一张 / stitch 多页平铺 / contact 缩略图墙（标页码）；
- bbox 页内归一化裁切、dpi、binarize 二值化；
- 越界页软失败（page_out_of_range，不崩）、参数/内存护栏（dpi 上限、单次页数上限、
  单页像素超限自动降 dpi 并记 note）；
- 每页有效像素元数据 page_px（谨防字太小，§13 经验）；
- 只写 out_dir 预览图，绝不改 structure/popo 产物。

全部 tempfile 合成 3 页 fitz 小 PDF；不碰真实书.。
"""

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import fitz  # noqa: E402
from PIL import Image  # noqa: E402

import bca.render_tools  # noqa: E402,F401  —— import 触发 render_page 注册
from bca.context import BcaContext  # noqa: E402
from bca.registry import TOOLS, call_tool  # noqa: E402


def _write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _make_pdf(path, pages=3, width=595, height=842):
    doc = fitz.open()
    for index in range(pages):
        page = doc.new_page(width=width, height=height)
        page.insert_textbox(
            fitz.Rect(60, 60, width - 60, height - 60),
            "synthetic page {} sample text 第 {} 页 目录 脚注小字".format(
                index + 1, index + 1),
            fontname="china-s", fontsize=11)
    doc.save(str(path))
    doc.close()


class RenderPageTestBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.TemporaryDirectory(prefix="bca-render-page-")
        cls.root = Path(cls._tmpdir.name)
        cls.work = cls.root / "book"
        cls.work.mkdir()
        _write_json(cls.work / "structure.json", {
            "engine": "hybrid",
            "metadata": {"title": "页图测试书", "language": "zh"},
            "front_matter": [], "body": [], "back_matter": [],
            "noise_ranges": [], "toc_entries": [],
        })
        _write_json(cls.work / "popo_blocks.json", [
            {"id": 1, "page": 1, "type": "text", "level": -1, "content": "正文"},
        ])
        cls.pdf = cls.root / "source.pdf"
        _make_pdf(cls.pdf)
        cls.ctx = BcaContext(cls.work, run_dir=cls.root / "run",
                             pdf_path=cls.pdf)

    @classmethod
    def tearDownClass(cls):
        cls._tmpdir.cleanup()

    def call(self, params):
        return call_tool("render_page", params, self.ctx)

    @staticmethod
    def _image_size(path):
        with Image.open(str(path)) as image:
            return image.size, image.mode


class RenderPageContractTest(RenderPageTestBase):
    def test_registered_contract(self):
        self.assertIn("render_page", TOOLS)
        spec = TOOLS["render_page"]
        self.assertEqual(tuple(spec.tags), ("render", "image", "read"))
        for param in ("pages", "dpi", "bbox", "mode", "cols", "binarize",
                      "out_dir"):
            self.assertIn(param, spec.params)
        self.assertEqual(spec.params["pages"].get("required"), False)
        self.assertIn('artifact',spec.params['mode']['enum'])
        self.assertEqual(spec.params["dpi"].get("default"), 150)
        self.assertEqual(spec.params["mode"].get("default"), "page")

    def test_unknown_param_rejected(self):
        result = self.call({"pages": [1], "bogus": 1})
        self.assertFalse(result["ok"])
        self.assertIn("未知参数", result["error"])

    def test_invalid_args_rejected(self):
        for params in ({"pages": []}, {"pages": "1"}, {"pages": [1], "dpi": 9999},
                       {"pages": [1], "dpi": 0}, {"pages": [1], "mode": "wall"},
                       {"pages": [1], "cols": 2}, {"pages": [1], "binarize": "yes"},
                       {"pages": [list(range(1, 66))]}):
            with self.subTest(params=params):
                result = self.call(params)
                self.assertFalse(result["ok"], result)


class RenderPageModePageTest(RenderPageTestBase):
    def test_page_mode_one_image_per_page(self):
        result = self.call({"pages": [1, 2]})
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(result["mode"], "page")
        self.assertEqual(result["page_count"], 3)
        self.assertEqual(len(result["images"]), 2)
        for image in result["images"]:
            path = Path(image["path"])
            self.assertTrue(path.is_file())
            size, mode = self._image_size(path)
            self.assertEqual((image["width"], image["height"]), size)
            self.assertEqual(mode, "RGB")
            meta = image["page_px"][0]
            self.assertEqual(meta["width"], size[0])
            self.assertEqual(meta["height"], size[1])
            # dpi=150 on 595x842pt page -> ~1240x1754px
            self.assertGreater(image["width"], 1100)
            self.assertAlmostEqual(meta["dpi"], 150, delta=2)
        self.assertIn("page_px", result["notes"][-1])

    def test_dpi_controls_pixel_size(self):
        low = self.call({"pages": [1], "dpi": 72})
        high = self.call({"pages": [1], "dpi": 144})
        self.assertTrue(low["ok"] and high["ok"], (low, high))
        self.assertLess(low["images"][0]["width"], high["images"][0]["width"])
        self.assertAlmostEqual(low["images"][0]["page_px"][0]["dpi"], 72, delta=2)
        self.assertAlmostEqual(high["images"][0]["page_px"][0]["dpi"], 144, delta=2)

    def test_bbox_normalized_crop(self):
        full = self.call({"pages": [1], "dpi": 100})
        crop = self.call({"pages": [1], "dpi": 100,
                          "bbox": [0.0, 0.0, 0.5, 0.5]})
        self.assertTrue(crop["ok"], crop.get("error"))
        full_w = full["images"][0]["width"]
        full_h = full["images"][0]["height"]
        crop_w = crop["images"][0]["width"]
        crop_h = crop["images"][0]["height"]
        self.assertAlmostEqual(crop_w / float(full_w), 0.5, delta=0.05)
        self.assertAlmostEqual(crop_h / float(full_h), 0.5, delta=0.05)

    def test_bbox_rejects_point_coordinates(self):
        result = self.call({"pages": [1], "bbox": [0, 0, 300, 400]})
        self.assertFalse(result["ok"])
        self.assertIn("归一化", result["error"])
        result = self.call({"pages": [1], "bbox": [0.6, 0.0, 0.4, 1.0]})
        self.assertFalse(result["ok"])

    def test_out_of_range_pages_soft_fail(self):
        result = self.call({"pages": [1, 0, 99]})
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(len(result["images"]), 1)
        self.assertTrue(any("page_out_of_range" in note for note in result["notes"]))
        all_bad = self.call({"pages": [99, 100]})
        self.assertTrue(all_bad["ok"], all_bad.get("error"))
        self.assertEqual(all_bad["images"], [])
        self.assertIn("没有可渲染的有效页", all_bad["notes"][-1])

    def test_binarize_outputs_black_white(self):
        result = self.call({"pages": [1], "dpi": 100, "binarize": True})
        self.assertTrue(result["ok"], result.get("error"))
        self.assertTrue(result["binarize"])
        with Image.open(result["images"][0]["path"]) as image:
            gray = image.convert("L")
            histogram = gray.histogram()
        values = set()
        for value, count in enumerate(histogram):
            if count:
                values.add(value)
        self.assertTrue(values.issubset({0, 255}), values)
        self.assertIn(0, values)
        self.assertIn(255, values)
        self.assertTrue(any("binarize=true" in note for note in result["notes"]))

    def test_single_page_pixel_guardrail(self):
        """dpi 600 时 A4 单页像素超 20MP -> 自动降 dpi 并记 note（不爆内存）。"""
        result = self.call({"pages": [1], "dpi": 600})
        self.assertTrue(result["ok"], result.get("error"))
        image = result["images"][0]
        self.assertLess(image["width"] * image["height"], 21000000)
        self.assertLess(image["page_px"][0]["dpi"], 600)
        self.assertTrue(any("上限" in note for note in result["notes"]))

    def test_out_dir_explicit(self):
        out_dir = self.ctx.run_dir / "previews"
        result = self.call({"pages": [1], "out_dir": "previews"})
        self.assertTrue(result["ok"], result.get("error"))
        path = Path(result["images"][0]["path"])
        self.assertEqual(path.parent, out_dir.resolve())


class RenderPageGridModeTest(RenderPageTestBase):
    def test_stitch_two_pages_one_image(self):
        result = self.call({"pages": [1, 2], "mode": "stitch", "dpi": 72})
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(result["mode"], "stitch")
        self.assertEqual(len(result["images"]), 1)
        image = result["images"][0]
        self.assertEqual(image["pages"], [1, 2])
        self.assertEqual(image["cols"], 2)
        self.assertEqual(len(image["page_px"]), 2)
        self.assertIn("stitch_p001-p002", Path(image["path"]).name)
        size, _mode = self._image_size(Path(image["path"]))
        self.assertEqual((image["width"], image["height"]), size)
        # 两页并排：宽 > 单页宽，高 == 单页高
        single = self.call({"pages": [1], "dpi": 72})["images"][0]
        self.assertGreater(image["width"], single["width"])
        self.assertEqual(image["height"], single["height"])

    def test_stitch_with_bbox(self):
        result = self.call({"pages": [1, 2], "mode": "stitch", "dpi": 100,
                            "bbox": [0.0, 0.0, 1.0, 0.2]})
        self.assertTrue(result["ok"], result.get("error"))
        image = result["images"][0]
        self.assertEqual(len(image["page_px"]), 2)
        # 页眉条带：高度远小于宽度
        self.assertLess(image["height"], image["width"])

    def test_contact_sheet_labels_each_page(self):
        result = self.call({"pages": [1, 2, 3], "mode": "contact", "dpi": 72})
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(result["mode"], "contact")
        image = result["images"][0]
        self.assertEqual(image["cols"], 3)  # 默认 4 列，3 页 -> cols=min(4,3)=3
        self.assertEqual(len(image["page_px"]), 3)
        self.assertIn("contact_p001-p003", Path(image["path"]).name)
        self.assertTrue(Path(image["path"]).is_file())

    def test_contact_default_cols_and_thumb_metadata(self):
        result = self.call({"pages": [1, 2, 3], "mode": "contact"})
        image = result["images"][0]
        self.assertEqual(image["cols"], 3)
        self.assertEqual([item["page"] for item in image["page_px"]], [1, 2, 3])
        for meta in image["page_px"]:
            self.assertGreater(meta["width"], 0)
            self.assertGreater(meta["height"], 0)
            self.assertIsNotNone(meta["dpi"])


class RenderPageReadOnlyTest(RenderPageTestBase):
    def test_does_not_touch_products(self):
        targets = [self.work / "structure.json", self.work / "popo_blocks.json"]
        before = {str(path): hashlib.sha256(path.read_bytes()).hexdigest()
                  for path in targets}
        self.call({"pages": [1, 2, 3], "mode": "contact"})
        self.call({"pages": [1], "bbox": [0, 0, 0.5, 0.5], "binarize": True})
        after = {str(path): hashlib.sha256(path.read_bytes()).hexdigest()
                 for path in targets}
        self.assertEqual(before, after)


if __name__ == "__main__":
    unittest.main(verbosity=2)
