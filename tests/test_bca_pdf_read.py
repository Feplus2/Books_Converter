#!/usr/bin/env python3
"""test_bca_pdf_read.py —— BCA pdf_read（页级文字读取 / VLM OCR 兜底）回归测试。

覆盖：
  - 文字层页：source=text_layer、has_text、text 内容正确；
  - 空白页（无文字层）vlm=false：source=none、notes=no_text_layer，不报错；
  - 空白页 vlm=true：monkeypatch _vlm_ocr_png 替身（不真调网络）→ source=vlm；
  - 文字层过短 < min_text_chars：vlm=true 时触发 VLM 兜底；
  - VLM 失败/未配置：整次调用仍 ok=true，该页 error + note，不编造文字、不崩；
  - 页越界：该页软失败 {error: page_out_of_range}，其余页正常；
  - 参数校验：缺 pages / 非列表 / 空列表 / 超 64 页 / dpi 越界 / vlm 非布尔 / 未知参数；
  - max_chars_per_page 截断；
  - 只读：调用前后产物 sha256 不变；
  - 未配置真值 PDF：ok=false（BcaError 包装）。

运行：
  $env:PYTHONIOENCODING='utf-8'; .venv/Scripts/python.exe tests/test_bca_pdf_read.py
"""

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

import fitz  # noqa: E402

import bca.pdf_tools as pdf_tools  # noqa: E402,F401  —— import 即注册 @tool
from bca.context import BcaContext  # noqa: E402
from bca.registry import call_tool  # noqa: E402


LONG_TEXT = "This is a text-layer paragraph long enough to be treated as real text."
SHORT_TEXT = "abc"


def _write_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")


def _structure():
    return {
        "engine": "vlm",
        "metadata": {"title": "PDF 读取小书", "authors": ["测试"], "language": "ja"},
        "front_matter": [],
        "back_matter": [],
        "noise_ranges": [],
        "tree": [],
        "toc_entries": [],
        "popo_blocks_file": "popo_blocks.json",
    }


def _sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class PdfReadTestBase(unittest.TestCase):
    """合成 6 页 PDF：p3 有长文字层、p5 有短文字层，其余空白。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="bca-pdf-read-")
        root = Path(self.tmp.name)
        self.workdir = root / "book"
        self.run_dir = root / "run"
        self.workdir.mkdir()
        self.run_dir.mkdir()
        _write_json(self.workdir / "structure.json", _structure())
        _write_json(self.workdir / "popo_blocks.json", [])
        self.pdf_path = root / "book.pdf"

        doc = fitz.open()
        for index in range(6):
            page = doc.new_page()
            if index == 2:  # p3
                page.insert_text((72, 72), LONG_TEXT, fontsize=11)
            elif index == 4:  # p5
                page.insert_text((72, 72), SHORT_TEXT, fontsize=11)
        doc.save(str(self.pdf_path))
        doc.close()

        self.ctx = BcaContext(workdir=str(self.workdir), run_dir=str(self.run_dir),
                              pdf_path=str(self.pdf_path))

    def tearDown(self):
        self.tmp.cleanup()

    def call(self, args):
        return call_tool("pdf_read", args, self.ctx)


class TestTextLayer(PdfReadTestBase):
    def test_text_layer_page(self):
        result = self.call({"pages": [3]})
        self.assertTrue(result["ok"], result)
        page = result["pages"][0]
        self.assertEqual(page["page"], 3)
        self.assertTrue(page["has_text_layer"])
        self.assertTrue(page["has_text"])
        self.assertEqual(page["source"], "text_layer")
        self.assertIn("text-layer paragraph", page["text"])
        self.assertIsNone(result["dpi"])
        self.assertFalse(result["vlm"])

    def test_blank_page_without_vlm(self):
        result = self.call({"pages": [2]})
        self.assertTrue(result["ok"], result)
        page = result["pages"][0]
        self.assertFalse(page["has_text"])
        self.assertFalse(page["has_text_layer"])
        self.assertEqual(page["source"], "none")
        self.assertEqual(page["text"], "")
        self.assertEqual(result["notes"],
                         [{"page": 2, "note": "no_text_layer"}])

    def test_out_of_range_page_is_soft(self):
        result = self.call({"pages": [99, 1]})
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["pages"][0],
                         {"page": 99, "error": "page_out_of_range"})
        self.assertEqual(result["pages"][1]["page"], 1)
        self.assertEqual(result["page_count"], 6)

    def test_max_chars_truncation(self):
        result = self.call({"pages": [3], "max_chars_per_page": 10})
        page = result["pages"][0]
        self.assertEqual(len(page["text"]), 10)
        self.assertTrue(page["truncated"])

    def test_read_only_artifacts_unchanged(self):
        watched = [self.pdf_path, self.workdir / "structure.json",
                   self.workdir / "popo_blocks.json"]
        before = [_sha256(p) for p in watched]
        self.call({"pages": [1, 2, 3]})
        after = [_sha256(p) for p in watched]
        self.assertEqual(before, after)


class TestVlmFallback(PdfReadTestBase):
    def _patch(self, impl):
        original = pdf_tools._vlm_ocr_png
        calls = []

        def fake(png_bytes, dpi, page=None):
            calls.append({"png": png_bytes, "dpi": dpi, "page": page})
            return impl(png_bytes, dpi, page)

        pdf_tools._vlm_ocr_png = fake
        self.addCleanup(setattr, pdf_tools, "_vlm_ocr_png", original)
        return calls

    def test_vlm_on_blank_page(self):
        calls = self._patch(lambda png, dpi, page: {
            "ok": True, "text": "スキャンした本文の転写です。", "error": ""})
        result = self.call({"pages": [2], "vlm": True, "dpi": 150})
        self.assertTrue(result["ok"], result)
        page = result["pages"][0]
        self.assertEqual(page["source"], "vlm")
        self.assertTrue(page["has_text"])
        self.assertEqual(page["text"], "スキャンした本文の転写です。")
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]["page"], 2)
        self.assertEqual(calls[0]["dpi"], 150)
        self.assertTrue(calls[0]["png"].startswith(b"\x89PNG"))
        self.assertEqual(result["notes"], [])
        self.assertEqual(result["dpi"], 150)

    def test_vlm_triggered_when_text_layer_too_short(self):
        calls = self._patch(lambda png, dpi, page: {
            "ok": True, "text": "短い文字層を VLM で補完した本文。", "error": ""})
        result = self.call({"pages": [5], "vlm": True})
        page = result["pages"][0]
        self.assertEqual(page["source"], "vlm")
        self.assertEqual(len(calls), 1)
        self.assertIn("補完", page["text"])

    def test_text_layer_not_replaced_when_long_enough(self):
        calls = self._patch(lambda png, dpi, page: {
            "ok": True, "text": "VLM 不应被调用", "error": ""})
        result = self.call({"pages": [3], "vlm": True})
        self.assertEqual(calls, [])
        self.assertEqual(result["pages"][0]["source"], "text_layer")

    def test_vlm_failure_is_soft(self):
        self._patch(lambda png, dpi, page: {
            "ok": False, "text": "", "error": "VLM_API_KEY 未配置（见 .env.example）"})
        result = self.call({"pages": [2], "vlm": True})
        self.assertTrue(result["ok"], result)
        page = result["pages"][0]
        self.assertFalse(page["has_text"])
        self.assertEqual(page["source"], "none")
        self.assertIn("VLM_API_KEY", page["error"])
        self.assertEqual(result["notes"],
                         [{"page": 2, "note": "vlm_unavailable_or_failed"}])

    def test_mixed_pages(self):
        self._patch(lambda png, dpi, page: {
            "ok": True, "text": "VLM 文字", "error": ""})
        result = self.call({"pages": [2, 3], "vlm": True})
        sources = [page.get("source") for page in result["pages"]]
        self.assertEqual(sources, ["vlm", "text_layer"])
        self.assertEqual(result["notes"], [])


class TestValidation(PdfReadTestBase):
    def test_missing_pages(self):
        result = self.call({})
        self.assertFalse(result["ok"])
        self.assertIn("pages", result["error"])

    def test_pages_not_list(self):
        result = self.call({"pages": 3})
        self.assertFalse(result["ok"])
        self.assertIn("pages", result["error"])

    def test_empty_pages(self):
        result = self.call({"pages": []})
        self.assertFalse(result["ok"])
        self.assertIn("空列表", result["error"])

    def test_too_many_pages(self):
        result = self.call({"pages": list(range(1, 66))})
        self.assertFalse(result["ok"])
        self.assertIn("64", result["error"])

    def test_dpi_out_of_range(self):
        low = self.call({"pages": [1], "dpi": 10})
        high = self.call({"pages": [1], "dpi": 500})
        self.assertFalse(low["ok"])
        self.assertFalse(high["ok"])

    def test_vlm_not_bool(self):
        result = self.call({"pages": [1], "vlm": "yes"})
        self.assertFalse(result["ok"])
        self.assertIn("vlm", result["error"])

    def test_unknown_param_rejected(self):
        result = self.call({"pages": [1], "ocr": True})
        self.assertFalse(result["ok"])
        self.assertIn("未知参数", result["error"])

    def test_no_pdf_configured(self):
        ctx = BcaContext(workdir=str(self.workdir), run_dir=str(self.run_dir))
        result = call_tool("pdf_read", {"pages": [1]}, ctx)
        self.assertFalse(result["ok"])
        self.assertIn("PDF", result["error"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
