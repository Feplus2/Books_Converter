#!/usr/bin/env python3
"""test_bca_pdf_read.py —— BCA pdf_read（M1 合并后：mode=page|search|vlm）回归测试。

覆盖：

基础（旧 pdf_read，mode 缺省=page，行为不变）：
  - 文字层页：source=text_layer、has_text、text 内容正确、quality=ok；
  - 空白页（无文字层）vlm=false：source=none、quality=suspect、notes=no_text_layer；
  - 短文字层（chars<40）：quality=suspect；max_chars 截断只影响 text，不改变 quality；
  - 多页顺序 / 越界页软失败 {error: page_out_of_range}；
  - 空白页 vlm=true：monkeypatch _vlm_ocr_png 替身（不真调网络）→ source=vlm；
  - 文字层过短 < min_text_chars：vlm=true 时触发 VLM 兜底；
  - VLM 失败/未配置：整次调用仍 ok=true，该页 error + note，不编造文字、不崩；
  - 参数校验：缺 pages / 非列表 / 空列表 / 超 64 页 / dpi 越界 / vlm 非布尔 / 未知参数；
  - 只读：调用前后产物 sha256 不变；未配置真值 PDF：ok=false（BcaError 包装）。

mode=search（吸收旧 pdf_text(mode=search) 全部行为）：
  - 命中页 + snippet 压白 + offset；压白匹配、ASCII 大小写不敏感；
  - pages 页范围（去重）、越界页整次拒绝；limit 截断；context_chars；
  - query 必填/类型错误；limit/context_chars 下界；跨 mode 拒绝 page 专属参数。

mode=vlm（强制 VLM OCR，不经文字层判定）：
  - pages 必填、dpi 默认 200/范围校验、max_chars_per_page 截断；
  - 每页强制 OCR（即使有文字层）、source=vlm；失败页 error+notes 不中断整次调用；
  - 渲染失败软处理；越界页软失败；跨 mode 拒绝 search/page 专属参数。

合并治理：mode 回显（缺省/显式/None）、非法 mode 拒绝、旧名 pdf_text 注册已删除。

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
from bca.registry import TOOLS, call_tool  # noqa: E402


LONG_TEXT = "This is a text-layer paragraph long enough to be treated as real text."
SHORT_TEXT = "abc"
#: 足够长（strip 后 >= 40 字符）的 VLM 替身文本 -> quality=ok
LONG_VLM_TEXT = ("Forced VLM OCR transcription of this page, "
                 "long enough for the quality check to say ok.")
SHORT_VLM_TEXT = "スキャンした本文の転写です。"  # strip 后 < 40 -> suspect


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


class _VlmPatchMixin(object):
    """VLM 替身（不真调网络）：_vlm_ocr_png / _render_page_png monkeypatch。"""

    def _patch_vlm(self, impl):
        original = pdf_tools._vlm_ocr_png
        calls = []

        def fake(png_bytes, dpi, page=None):
            calls.append({"png": png_bytes, "dpi": dpi, "page": page})
            return impl(png_bytes, dpi, page)

        pdf_tools._vlm_ocr_png = fake
        self.addCleanup(setattr, pdf_tools, "_vlm_ocr_png", original)
        return calls

    def _patch_render(self, impl):
        original = pdf_tools._render_page_png
        calls = []

        def fake(doc, page_no, dpi):
            calls.append({"page": page_no, "dpi": dpi})
            return impl(doc, page_no, dpi)

        pdf_tools._render_page_png = fake
        self.addCleanup(setattr, pdf_tools, "_render_page_png", original)
        return calls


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
        self.assertEqual(page["quality"], "ok")          # chars 70 >= 40
        self.assertIsNone(result["dpi"])
        self.assertFalse(result["vlm"])
        self.assertEqual(result["mode"], "page")

    def test_blank_page_without_vlm(self):
        result = self.call({"pages": [2]})
        self.assertTrue(result["ok"], result)
        page = result["pages"][0]
        self.assertFalse(page["has_text"])
        self.assertFalse(page["has_text_layer"])
        self.assertEqual(page["source"], "none")
        self.assertEqual(page["text"], "")
        self.assertEqual(page["quality"], "suspect")     # chars=0 < 40
        self.assertEqual(result["notes"],
                         [{"page": 2, "note": "no_text_layer"}])

    def test_short_text_layer_quality_suspect(self):
        result = self.call({"pages": [5]})
        page = result["pages"][0]
        self.assertEqual(page["chars"], len(SHORT_TEXT))
        self.assertEqual(page["quality"], "suspect")
        self.assertEqual(page["source"], "text_layer")

    def test_out_of_range_page_is_soft(self):
        result = self.call({"pages": [99, 1]})
        self.assertTrue(result["ok"], result)
        # 越界页软失败，不编造 quality（失败方向=不动作）
        self.assertEqual(result["pages"][0],
                         {"page": 99, "error": "page_out_of_range"})
        self.assertEqual(result["pages"][1]["page"], 1)
        self.assertEqual(result["page_count"], 6)

    def test_multiple_pages_order_and_quality(self):
        result = self.call({"pages": [5, 3, 2]})
        pages = result["pages"]
        self.assertEqual([p["page"] for p in pages], [5, 3, 2])
        self.assertEqual([p["quality"] for p in pages],
                         ["suspect", "ok", "suspect"])
        self.assertEqual(result["page_count"], 6)

    def test_max_chars_truncation(self):
        result = self.call({"pages": [3], "max_chars_per_page": 10})
        page = result["pages"][0]
        self.assertEqual(len(page["text"]), 10)
        self.assertTrue(page["truncated"])
        # quality 按全页有效字符数判定，不按返回截断
        self.assertGreater(page["chars"], 10)
        self.assertEqual(page["quality"], "ok")

    def test_default_mode_equals_explicit_page(self):
        legacy = self.call({"pages": [2, 3]})
        explicit = self.call({"mode": "page", "pages": [2, 3]})
        self.assertEqual(legacy, explicit)
        self.assertEqual(legacy["mode"], "page")

    def test_mode_none_defaults_to_page(self):
        result = self.call({"mode": None, "pages": [3]})
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["mode"], "page")

    def test_old_call_shape_unchanged_plus_mode(self):
        result = self.call({"pages": [3]})
        for key in ("pdf", "page_count", "vlm", "dpi", "pages", "notes"):
            self.assertIn(key, result)
        self.assertIn("mode", result)
        for key in ("page", "has_text", "has_text_layer", "chars", "text",
                    "truncated", "source", "quality"):
            self.assertIn(key, result["pages"][0])

    def test_read_only_artifacts_unchanged(self):
        watched = [self.pdf_path, self.workdir / "structure.json",
                   self.workdir / "popo_blocks.json"]
        before = [_sha256(p) for p in watched]
        self.call({"pages": [1, 2, 3]})
        after = [_sha256(p) for p in watched]
        self.assertEqual(before, after)


class TestVlmFallback(_VlmPatchMixin, PdfReadTestBase):
    """mode=page + vlm=true：文字层不足时 VLM 兜底（旧 pdf_read 行为不变）。"""

    def test_vlm_on_blank_page(self):
        calls = self._patch_vlm(lambda png, dpi, page: {
            "ok": True, "text": SHORT_VLM_TEXT, "error": ""})
        result = self.call({"pages": [2], "vlm": True, "dpi": 150})
        self.assertTrue(result["ok"], result)
        page = result["pages"][0]
        self.assertEqual(page["source"], "vlm")
        self.assertTrue(page["has_text"])
        self.assertEqual(page["text"], SHORT_VLM_TEXT)
        self.assertEqual(page["quality"], "suspect")   # VLM 文字 < 40
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]["page"], 2)
        self.assertEqual(calls[0]["dpi"], 150)
        self.assertTrue(calls[0]["png"].startswith(b"\x89PNG"))
        self.assertEqual(result["notes"], [])
        self.assertEqual(result["dpi"], 150)
        self.assertEqual(result["mode"], "page")

    def test_vlm_success_long_text_quality_ok(self):
        self._patch_vlm(lambda png, dpi, page: {
            "ok": True, "text": LONG_VLM_TEXT, "error": ""})
        result = self.call({"pages": [2], "vlm": True})
        page = result["pages"][0]
        self.assertEqual(page["source"], "vlm")
        self.assertEqual(page["chars"], len(LONG_VLM_TEXT.strip()))
        self.assertEqual(page["quality"], "ok")

    def test_vlm_triggered_when_text_layer_too_short(self):
        calls = self._patch_vlm(lambda png, dpi, page: {
            "ok": True, "text": "短い文字層を VLM で補完した本文。", "error": ""})
        result = self.call({"pages": [5], "vlm": True})
        page = result["pages"][0]
        self.assertEqual(page["source"], "vlm")
        self.assertEqual(len(calls), 1)
        self.assertIn("補完", page["text"])
        self.assertEqual(page["quality"], "suspect")

    def test_text_layer_not_replaced_when_long_enough(self):
        calls = self._patch_vlm(lambda png, dpi, page: {
            "ok": True, "text": "VLM 不应被调用", "error": ""})
        result = self.call({"pages": [3], "vlm": True})
        self.assertEqual(calls, [])
        self.assertEqual(result["pages"][0]["source"], "text_layer")
        self.assertEqual(result["pages"][0]["quality"], "ok")

    def test_vlm_failure_is_soft(self):
        self._patch_vlm(lambda png, dpi, page: {
            "ok": False, "text": "", "error": "VLM_API_KEY 未配置（见 .env.example）"})
        result = self.call({"pages": [2], "vlm": True})
        self.assertTrue(result["ok"], result)
        page = result["pages"][0]
        self.assertFalse(page["has_text"])
        self.assertEqual(page["source"], "none")
        self.assertIn("VLM_API_KEY", page["error"])
        self.assertEqual(page["quality"], "suspect")
        self.assertEqual(result["notes"],
                         [{"page": 2, "note": "vlm_unavailable_or_failed"}])

    def test_render_failure_is_soft(self):
        self._patch_vlm(lambda png, dpi, page: {
            "ok": True, "text": "不该被调用", "error": ""})

        def boom(doc, page_no, dpi):
            raise RuntimeError("render boom")

        self._patch_render(boom)
        result = self.call({"pages": [2], "vlm": True})
        self.assertTrue(result["ok"], result)
        page = result["pages"][0]
        self.assertIn("render_failed", page["error"])
        self.assertEqual(page["quality"], "suspect")
        self.assertEqual(result["notes"],
                         [{"page": 2, "note": "render_failed_vlm_skipped"}])

    def test_mixed_pages(self):
        self._patch_vlm(lambda png, dpi, page: {
            "ok": True, "text": "VLM 文字", "error": ""})
        result = self.call({"pages": [2, 3], "vlm": True})
        sources = [page.get("source") for page in result["pages"]]
        self.assertEqual(sources, ["vlm", "text_layer"])
        self.assertEqual(result["notes"], [])


class TestSearchMode(PdfReadTestBase):
    """mode=search：吸收旧 pdf_text(mode=search) 行为（压白 + ASCII 折叠）。"""

    def test_search_hit_and_contract(self):
        result = self.call({"mode": "search", "query": "text-layer paragraph"})
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(result["mode"], "search")
        self.assertEqual(result["page_count"], 6)
        self.assertEqual(Path(result["pdf"]).resolve(),
                         Path(self.pdf_path).resolve())
        self.assertEqual(result["scanned_pages"], 6)
        self.assertEqual([hit["page"] for hit in result["hits"]], [3])
        snippet = result["hits"][0]["snippet"]
        self.assertNotIn(" ", snippet)
        self.assertNotIn("\n", snippet)
        self.assertIn("text-layer", snippet)
        self.assertIsInstance(result["hits"][0]["offset"], int)
        self.assertFalse(result["truncated"])

    def test_search_whitespace_tolerant(self):
        result = self.call({"mode": "search", "query": "text-layer   paragraph"})
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual([hit["page"] for hit in result["hits"]], [3])

    def test_search_ascii_case_insensitive(self):
        result = self.call({"mode": "search", "query": "TEXT-LAYER PARAGRAPH"})
        self.assertEqual([hit["page"] for hit in result["hits"]], [3])

    def test_search_pages_scope_and_dedupe(self):
        result = self.call({"mode": "search", "query": "text-layer",
                            "pages": [2, 2, 3]})
        self.assertEqual(result["scanned_pages"], 2)     # 去重后 2 页
        self.assertEqual([hit["page"] for hit in result["hits"]], [3])

    def test_search_pages_scope_no_hit(self):
        result = self.call({"mode": "search", "query": "text-layer",
                            "pages": [2]})
        self.assertEqual(result["scanned_pages"], 1)
        self.assertEqual(result["hits"], [])

    def test_search_limit_truncation(self):
        result = self.call({"mode": "search", "query": "e", "limit": 1})
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(len(result["hits"]), 1)
        self.assertTrue(result["truncated"])

    def test_search_context_chars(self):
        result = self.call({"mode": "search", "query": "paragraph",
                            "context_chars": 0})
        self.assertEqual(result["hits"][0]["snippet"], "paragraph")
        wide = self.call({"mode": "search", "query": "paragraph",
                          "context_chars": 5})
        self.assertGreater(len(wide["hits"][0]["snippet"]),
                           len("paragraph"))

    def test_search_no_hit(self):
        result = self.call({"mode": "search", "query": "不存在的词组"})
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(result["hits"], [])
        self.assertFalse(result["truncated"])
        self.assertEqual(result["scanned_pages"], 6)

    def test_search_empty_pages_scope(self):
        result = self.call({"mode": "search", "query": "text-layer", "pages": []})
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(result["scanned_pages"], 0)
        self.assertEqual(result["hits"], [])

    def test_search_out_of_range_pages_rejected(self):
        result = self.call({"mode": "search", "query": "text-layer",
                            "pages": [0, 99]})
        self.assertFalse(result["ok"])
        self.assertIn("越界", result["error"])

    def test_search_query_required(self):
        result = self.call({"mode": "search"})
        self.assertFalse(result["ok"])
        self.assertIn("query", result["error"])
        result = self.call({"mode": "search", "limit": 3})
        self.assertFalse(result["ok"])
        self.assertIn("query", result["error"])

    def test_search_query_type_errors(self):
        result = self.call({"mode": "search", "query": 5})
        self.assertFalse(result["ok"])
        self.assertIn("字符串", result["error"])
        result = self.call({"mode": "search", "query": "   "})
        self.assertFalse(result["ok"])
        self.assertIn("空字符串", result["error"])

    def test_search_limit_and_context_bounds(self):
        low = self.call({"mode": "search", "query": "e", "limit": 0})
        self.assertFalse(low["ok"])
        self.assertIn("limit", low["error"])
        self.assertIn("不能小于", low["error"])
        ctx_neg = self.call({"mode": "search", "query": "e", "context_chars": -1})
        self.assertFalse(ctx_neg["ok"])
        self.assertIn("context_chars", ctx_neg["error"])

    def test_search_bad_pages_type(self):
        result = self.call({"mode": "search", "query": "e", "pages": "3"})
        self.assertFalse(result["ok"])
        self.assertIn("整数列表", result["error"])

    def test_search_rejects_page_only_params(self):
        for name, value in (("max_chars_per_page", 10), ("vlm", True),
                            ("dpi", 150), ("min_text_chars", 10)):
            with self.subTest(param=name):
                result = self.call({"mode": "search", "query": "e",
                                    name: value})
                self.assertFalse(result["ok"])
                self.assertIn("不接受参数", result["error"])
                self.assertIn(name, result["error"])


class TestVlmMode(_VlmPatchMixin, PdfReadTestBase):
    """mode=vlm：强制 VLM OCR 逐页重读（不经文字层判定）。"""

    def test_vlm_requires_pages(self):
        result = self.call({"mode": "vlm"})
        self.assertFalse(result["ok"])
        self.assertIn("pages", result["error"])

    def test_vlm_basic_contract(self):
        calls = self._patch_vlm(lambda png, dpi, page: {
            "ok": True, "text": LONG_VLM_TEXT, "error": ""})
        result = self.call({"mode": "vlm", "pages": [2]})
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["mode"], "vlm")
        self.assertTrue(result["vlm"])
        self.assertEqual(result["dpi"], 200)              # 默认 200
        self.assertEqual(result["notes"], [])
        self.assertEqual(result["page_count"], 6)
        self.assertEqual(len(calls), 1)
        page = result["pages"][0]
        self.assertEqual(page["page"], 2)
        self.assertEqual(page["source"], "vlm")
        self.assertTrue(page["has_text"])
        self.assertEqual(page["chars"], len(LONG_VLM_TEXT.strip()))
        self.assertEqual(page["text"], LONG_VLM_TEXT)
        self.assertFalse(page["truncated"])
        self.assertEqual(page["quality"], "ok")
        self.assertNotIn("has_text_layer", page)          # vlm 模式不看文字层

    def test_vlm_ignores_text_layer(self):
        calls = self._patch_vlm(lambda png, dpi, page: {
            "ok": True, "text": LONG_VLM_TEXT, "error": ""})
        result = self.call({"mode": "vlm", "pages": [3]})  # p3 有长文字层
        self.assertEqual(len(calls), 1)
        self.assertEqual(result["pages"][0]["source"], "vlm")
        self.assertEqual(result["pages"][0]["text"], LONG_VLM_TEXT)

    def test_vlm_custom_dpi_passed_through(self):
        calls = self._patch_vlm(lambda png, dpi, page: {
            "ok": True, "text": LONG_VLM_TEXT, "error": ""})
        result = self.call({"mode": "vlm", "pages": [2], "dpi": 150})
        self.assertEqual(result["dpi"], 150)
        self.assertEqual(calls[0]["dpi"], 150)

    def test_vlm_failure_is_soft_and_does_not_abort(self):
        def impl(png, dpi, page):
            if page == 2:
                return {"ok": False, "text": "", "error": "VLM_API_KEY 未配置"}
            return {"ok": True, "text": LONG_VLM_TEXT, "error": ""}

        self._patch_vlm(impl)
        result = self.call({"mode": "vlm", "pages": [2, 3]})
        self.assertTrue(result["ok"], result)
        failed, ok_page = result["pages"]
        self.assertEqual(failed["page"], 2)
        self.assertIn("VLM_API_KEY", failed["error"])
        self.assertFalse(failed["has_text"])
        self.assertEqual(failed["text"], "")
        self.assertEqual(failed["source"], "none")
        self.assertEqual(failed["quality"], "suspect")
        self.assertEqual(ok_page["source"], "vlm")
        self.assertEqual(result["notes"],
                         [{"page": 2, "note": "vlm_unavailable_or_failed"}])

    def test_vlm_render_failure_is_soft(self):
        calls = self._patch_vlm(lambda png, dpi, page: {
            "ok": True, "text": "不该被调用", "error": ""})

        def boom(doc, page_no, dpi):
            raise RuntimeError("render boom")

        self._patch_render(boom)
        result = self.call({"mode": "vlm", "pages": [2]})
        self.assertTrue(result["ok"], result)
        self.assertEqual(calls, [])                       # 渲染失败不调 OCR
        page = result["pages"][0]
        self.assertIn("render_failed", page["error"])
        self.assertEqual(page["source"], "none")
        self.assertEqual(page["quality"], "suspect")
        self.assertEqual(result["notes"],
                         [{"page": 2, "note": "render_failed_vlm_skipped"}])

    def test_vlm_out_of_range_page_is_soft(self):
        self._patch_vlm(lambda png, dpi, page: {
            "ok": True, "text": LONG_VLM_TEXT, "error": ""})
        result = self.call({"mode": "vlm", "pages": [99]})
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["pages"],
                         [{"page": 99, "error": "page_out_of_range"}])
        self.assertEqual(result["notes"], [])

    def test_vlm_max_chars_truncation(self):
        self._patch_vlm(lambda png, dpi, page: {
            "ok": True, "text": LONG_VLM_TEXT, "error": ""})
        result = self.call({"mode": "vlm", "pages": [2],
                            "max_chars_per_page": 10})
        page = result["pages"][0]
        self.assertEqual(len(page["text"]), 10)
        self.assertTrue(page["truncated"])
        self.assertEqual(page["chars"], len(LONG_VLM_TEXT.strip()))
        self.assertEqual(page["quality"], "ok")           # 按全量字符数

    def test_vlm_dpi_out_of_range(self):
        low = self.call({"mode": "vlm", "pages": [1], "dpi": 10})
        high = self.call({"mode": "vlm", "pages": [1], "dpi": 500})
        self.assertFalse(low["ok"])
        self.assertFalse(high["ok"])
        self.assertIn("dpi", low["error"])
        self.assertIn("dpi", high["error"])

    def test_vlm_pages_validation(self):
        empty = self.call({"mode": "vlm", "pages": []})
        self.assertFalse(empty["ok"])
        self.assertIn("空列表", empty["error"])
        too_many = self.call({"mode": "vlm", "pages": list(range(1, 66))})
        self.assertFalse(too_many["ok"])
        self.assertIn("64", too_many["error"])
        not_list = self.call({"mode": "vlm", "pages": 3})
        self.assertFalse(not_list["ok"])
        self.assertIn("整数列表", not_list["error"])

    def test_vlm_rejects_other_mode_params(self):
        cases = {"query": "x", "limit": 3, "context_chars": 10,
                 "vlm": True, "min_text_chars": 10}
        for name, value in cases.items():
            with self.subTest(param=name):
                result = self.call({"mode": "vlm", "pages": [1], name: value})
                self.assertFalse(result["ok"])
                self.assertIn("不接受参数", result["error"])
                self.assertIn(name, result["error"])


class TestModeDispatch(PdfReadTestBase):
    def test_mode_echoed_for_all_modes(self):
        page = self.call({"pages": [3]})
        self.assertEqual(page["mode"], "page")
        search = self.call({"mode": "search", "query": "text-layer"})
        self.assertEqual(search["mode"], "search")

    def test_bad_mode_rejected(self):
        result = self.call({"mode": "ocr", "pages": [1]})
        self.assertFalse(result["ok"])
        self.assertIn("mode 只允许", result["error"])
        self.assertIn("page/search/vlm", result["error"])

    def test_mode_not_string_rejected(self):
        for bad in (5, ""):
            with self.subTest(mode=bad):
                result = self.call({"mode": bad, "pages": [1]})
                self.assertFalse(result["ok"])
                self.assertIn("mode 必须是字符串", result["error"])

    def test_page_mode_rejects_search_params(self):
        for name, value in (("query", "x"), ("limit", 3),
                            ("context_chars", 10)):
            with self.subTest(param=name):
                result = self.call({"pages": [1], name: value})
                self.assertFalse(result["ok"])
                self.assertIn("不接受参数", result["error"])
                self.assertIn(name, result["error"])

    def test_legacy_pdf_text_name_removed(self):
        self.assertNotIn("pdf_text", TOOLS)
        result = call_tool("pdf_text", {"mode": "page", "pages": [3]}, self.ctx)
        self.assertFalse(result["ok"])
        self.assertIn("未知工具", result["error"])


class TestValidation(PdfReadTestBase):
    def test_missing_pages(self):
        result = self.call({})
        self.assertFalse(result["ok"])
        self.assertIn("pages", result["error"])
        result = self.call({"pages": None})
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
        self.assertIn("dpi", low["error"])
        self.assertIn("dpi", high["error"])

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
        search = call_tool("pdf_read", {"mode": "search", "query": "x"}, ctx)
        self.assertFalse(search["ok"])
        self.assertIn("PDF", search["error"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
