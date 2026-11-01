#!/usr/bin/env python3
"""test_bca_read_tools.py —— BCA 只读工具层（pdf / stage1 / popo / read）回归测试。

覆盖 6 个工具（2026-11-01 工具合并 M1/M3 后）：
  pdf_read(mode=page|search|vlm) / stage1(mode=list|search) / popo_list /
  popo_diff_stage1 / search_everywhere / page_dossier(mode=page|facts)
旧名 pdf_text -> pdf_read(mode=...)、extract_facts -> page_dossier(mode=facts)
已删除注册（调用旧名必须返回"未知工具"）。

主要用 tempfile 合成一本 4 页小书（structure.json / popo_blocks.json /
paddleocr content_list + markdown + 小 PDF），可复现 baci P1 的两个形状：
  - 篇副题被晋升：Stage1 type=text -> Stage2 type=title（p251 形态）
  - 页眉被抬成篇题：Stage1 type=header -> Stage2 type=title（p254 幻影篇题形态）
末尾两个集成类直接读 baci 真实产物（只读）：
  - TestBaciPreFixEvidence：改前证据指向冻结副本
    _regress/agent-runs/bca-live-001/verify/baci-before/（P1 修复前逐文件副本），
    永久回归"靶子长什么样"；
  - TestBaciLiveAfterFix：修复后不回退断言指向 live 副本
    _regress/agent-runs/bca-live-001/baci（P1 已用 bca 工具重放修复），
    并校验读工具不改盘（structure/popo 哈希前后一致）。
两处目录/PDF 不存在都自动 skipTest。

运行：
  $env:PYTHONIOENCODING='utf-8'; .venv/Scripts/python.exe tests/test_bca_read_tools.py
"""

import hashlib
import json
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

import fitz  # noqa: E402

import bca.pdf_tools  # noqa: E402,F401  —— import 即通过 @tool 注册
import bca.popo_tools  # noqa: E402,F401
import bca.read_tools  # noqa: E402,F401
import bca.stage1_tools  # noqa: E402,F401
from bca.context import BcaContext  # noqa: E402
from bca.registry import TOOLS, call_tool  # noqa: E402


EXPECTED_TOOLS = {
    "pdf_read": ("pdf", "read"),
    "stage1": ("stage1", "read"),
    "popo_list": ("popo", "read"),
    "popo_diff_stage1": ("popo", "stage1", "read"),
    "search_everywhere": ("read",),
    "page_dossier": ("read",),
}


# ---------------------------------------------------------------------------
# 合成 fixture（写全在 tempdir 里，绝不碰仓库既有文件）
# ---------------------------------------------------------------------------

PDF_PAGE_TEXTS = [
    "第一部分 中国的真实经验\n"
    "Panorama of ABC crisis and recovery\n"
    "这是一段足够长的正文，用来让文字层质量判定为 ok。",
    "关于全球危机与中国对策研究的\n"
    "简报和会议记录选辑\n"
    "12\n"
    "IV\n"
    "这一页的文字层用于搜索测试，请忽略。",
    "第二部分",
    "",
]

STRUCTURE = {
    "engine": "paddleocr",
    "metadata": {"title": "合成小书", "language": "zh"},
    "front_matter": [],
    "back_matter": [],
    "noise_ranges": [],
    "tree": {"type": "root", "title": "", "level": 0, "children": [], "content": []},
    "toc_entries": [
        {"text": "第一部分 中国的真实经验", "level": 1, "page": 1},
        {"text": "关于全球危机与中国对策研究的简报和会议记录选辑", "level": 2, "page": 2},
        {"text": "第二部分", "level": 1, "page": 3},
        {"text": "幻影篇题", "level": 1, "page": None},
    ],
    "toc_source": None,
    "popo_blocks_file": "popo_blocks.json",
}

POPO_BLOCKS = [
    {"id": 1, "page": 1, "type": "title", "content": "第一部分 中国的真实经验",
     "level": 1, "title_level": 1, "source_label": "text", "bbox": [0.1, 0.1, 0.9, 0.2]},
    {"id": 2, "page": 2, "type": "text", "content": "关于全球危机与中国对策研究的部分内容",
     "level": -1, "source_label": "text", "bbox": [0.1, 0.2, 0.9, 0.4]},
    {"id": 3, "page": 3, "type": "text", "content": "第二部分",
     "level": -1, "source_label": "text", "bbox": [0.1, 0.1, 0.4, 0.2]},
    {"id": 4, "page": 3, "type": "title", "content": "关于全球危机与中国对策研究的\n简报和会议记录选辑",
     "level": 1, "title_level": 1, "source_label": "text",
     "bbox": [0.1, 0.3, 0.9, 0.5]},
    {"id": 5, "page": 4, "type": "title",
     "content": "第二部分 关于全球危机与中国对策研究的简报和会议记录选辑",
     "level": 1, "title_level": 1, "source_label": "header",
     "bbox": [0.1, 0.05, 0.9, 0.1]},
    {"id": 6, "page": 4, "type": "text", "content": "在多次的不断讨论中，部分学者的认识有所深化。",
     "level": -1, "source_label": "text", "bbox": [0.1, 0.2, 0.9, 0.4]},
    {"id": 7, "page": 4, "type": "title", "content": "幻影标题",
     "level": 1, "title_level": 1, "source_label": "text", "bbox": [0.1, 0.5, 0.9, 0.6]},
]

CONTENT_LIST = [
    {"type": "title", "page_idx": 0, "bbox": [60, 60, 400, 90],
     "text": "第一部分 中国的真实经验", "text_level": 1},
    {"type": "text", "page_idx": 0, "bbox": [60, 100, 500, 200],
     "text": "Panorama of ABC crisis and recovery"},
    {"type": "text", "page_idx": 1, "bbox": [60, 60, 500, 120],
     "text": "关于全球危机与中国对策研究的"},
    {"type": "text", "page_idx": 1, "bbox": [60, 130, 500, 170],
     "text": "简报和会议记录选辑"},
    {"type": "page_number", "page_idx": 1, "bbox": [60, 700, 100, 730], "text": "12"},
    {"type": "text", "page_idx": 2, "bbox": [60, 60, 200, 90], "text": "第二部分"},
    {"type": "text", "page_idx": 2, "bbox": [60, 100, 500, 200], "text_level": 1,
     "text": "关于全球危机与中国对策研究的\n简报和会议记录选辑"},
    {"type": "header", "page_idx": 3, "bbox": [60, 50, 500, 80],
     "text": "第二部分 关于全球危机与中国对策研究的简报和会议记录选辑"},
    {"type": "text", "page_idx": 3, "bbox": [60, 90, 500, 200],
     "text": "在多次的不断讨论中，部分学者的认识有所深化。"},
    {"type": "page_number", "page_idx": 3, "bbox": [60, 700, 100, 730], "text": "222"},
    {"type": "image", "page_idx": 3, "bbox": [60, 300, 500, 500], "img_path": "images/x.jpg"},
]

MARKDOWN = """# 合成小书

第一部分 中国的真实经验

Panorama of ABC crisis and recovery

关于全球危机与中国对策研究的

简报和会议记录选辑

12

第二部分

关于全球危机与中国对策研究的
简报和会议记录选辑

第二部分 关于全球危机与中国对策研究的简报和会议记录选辑

在多次的不断讨论中，部分学者的认识有所深化。

222
"""


def write_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")


def make_pdf(path, page_texts):
    doc = fitz.open()
    try:
        for text in page_texts:
            page = doc.new_page(width=595, height=842)
            if text:
                page.insert_textbox(fitz.Rect(60, 60, 535, 800), text,
                                    fontname="china-s", fontsize=11)
        doc.save(str(path))
    finally:
        doc.close()


def build_book(root):
    """造一本 4 页小书；返回 (workdir, pdf_path)。"""
    book_dir = root / "baci-lite"
    book_dir.mkdir()
    pdf_path = root / "source.pdf"
    make_pdf(pdf_path, PDF_PAGE_TEXTS)
    write_json(book_dir / "structure.json", STRUCTURE)
    write_json(book_dir / "popo_blocks.json", POPO_BLOCKS)
    engine_dir = book_dir / "paddleocr"
    write_json(engine_dir / "baci-lite_content_list.json", CONTENT_LIST)
    (engine_dir / "baci-lite.md").write_text(MARKDOWN, encoding="utf-8")
    return book_dir, pdf_path


class BcaReadToolsTestBase(unittest.TestCase):
    """合成小书 fixture；子类共用。"""

    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.TemporaryDirectory()
        root = Path(cls._tmpdir.name)
        cls.book_dir, cls.pdf_path = build_book(root)
        cls.ctx = BcaContext(cls.book_dir, pdf_path=cls.pdf_path)
        # 刻意不传 pdf：构造一个"会话里没配真值 PDF"的上下文
        cls.ctx_no_pdf = BcaContext(cls.book_dir)

    @classmethod
    def tearDownClass(cls):
        cls._tmpdir.cleanup()

    def call(self, name, params, ctx=None):
        return call_tool(name, params, ctx if ctx is not None else self.ctx)

    def require_ctx_without_pdf(self):
        if self.ctx_no_pdf.pdf_path is not None:
            self.skipTest("环境变量 BCA_PDF 干扰了'未配置真值 PDF'用例")
        return self.ctx_no_pdf


# ---------------------------------------------------------------------------
# 1. 注册/契约层
# ---------------------------------------------------------------------------

class TestRegistryContract(BcaReadToolsTestBase):

    def test_six_tools_registered_with_tags(self):
        missing = sorted(set(EXPECTED_TOOLS) - set(TOOLS))
        self.assertEqual(missing, [], "缺工具: {}".format(missing))
        for name, tags in EXPECTED_TOOLS.items():
            spec = TOOLS[name]
            self.assertEqual(tuple(spec.tags), tags, name)
            self.assertTrue(spec.summary, name)
            self.assertTrue(spec.params, name)
            self.assertTrue(spec.returns, name)

    def test_legacy_tool_names_removed(self):
        for name in ("pdf_text", "extract_facts"):
            with self.subTest(name=name):
                self.assertNotIn(name, TOOLS)
                result = self.call(name, {}, None)
                self.assertFalse(result["ok"])
                self.assertIn("未知工具", result["error"])

    def test_unknown_param_is_readable_error(self):
        result = self.call("pdf_read", {"mode": "page", "pages": [1], "bogus": 1})
        self.assertFalse(result["ok"])
        self.assertIn("未知参数", result["error"])
        self.assertIn("bogus", result["error"])
        self.assertIn("pages", result["error"])

    def test_missing_required_param_is_readable_error(self):
        # mode 缺省=page；page 模式的 pages 按模式必填（registry 不强制）
        result = self.call("pdf_read", {"mode": "page", "max_chars_per_page": 10})
        self.assertFalse(result["ok"])
        self.assertIn("pages", result["error"])
        result = self.call("popo_diff_stage1", {})
        self.assertFalse(result["ok"])
        self.assertIn("pages", result["error"])

    def test_pdf_read_mode_dispatch_and_cross_params(self):
        # 不传 mode -> 默认 page（旧 pdf_read 调用兼容，行为与旧调用一致）
        legacy = self.call("pdf_read", {"pages": [1]})
        self.assertTrue(legacy["ok"], legacy.get("error"))
        self.assertEqual(legacy["mode"], "page")
        result = self.call("pdf_read", {"mode": "page"})
        self.assertFalse(result["ok"])
        self.assertIn("pages", result["error"])
        result = self.call("pdf_read", {"mode": "search"})
        self.assertFalse(result["ok"])
        self.assertIn("query", result["error"])
        result = self.call("pdf_read", {"mode": "ocr", "pages": [1]})
        self.assertFalse(result["ok"])
        self.assertIn("mode", result["error"])
        result = self.call("pdf_read", {"mode": "page", "pages": [1],
                                        "query": "x"})
        self.assertFalse(result["ok"])
        self.assertIn("query", result["error"])
        result = self.call("pdf_read", {"mode": "search", "query": "x",
                                        "max_chars_per_page": 10})
        self.assertFalse(result["ok"])
        self.assertIn("max_chars_per_page", result["error"])
        result = self.call("pdf_read", {"mode": "vlm", "pages": [1],
                                        "vlm": True})
        self.assertFalse(result["ok"])
        self.assertIn("不接受参数", result["error"])

    def test_page_dossier_mode_dispatch_and_cross_params(self):
        legacy = self.call("page_dossier", {"page": 1})
        self.assertTrue(legacy["ok"], legacy.get("error"))
        self.assertEqual(legacy["mode"], "page")
        result = self.call("page_dossier", {"mode": "page"})
        self.assertFalse(result["ok"])
        self.assertIn("page", result["error"])
        result = self.call("page_dossier", {"mode": "facts"})
        self.assertFalse(result["ok"])
        self.assertIn("pages", result["error"])
        result = self.call("page_dossier", {"mode": "bogus", "page": 1})
        self.assertFalse(result["ok"])
        self.assertIn("mode", result["error"])
        result = self.call("page_dossier", {"mode": "page", "page": 1,
                                            "pages": [1]})
        self.assertFalse(result["ok"])
        self.assertIn("pages", result["error"])
        result = self.call("page_dossier", {"mode": "facts", "pages": [1],
                                            "max_chars": 10})
        self.assertFalse(result["ok"])
        self.assertIn("max_chars", result["error"])

    def test_stage1_mode_dispatch_and_cross_params(self):
        result = self.call("stage1", {})
        self.assertFalse(result["ok"])
        self.assertIn("mode", result["error"])
        result = self.call("stage1", {"mode": "search"})
        self.assertFalse(result["ok"])
        self.assertIn("query", result["error"])
        result = self.call("stage1", {"mode": "list", "query": "x"})
        self.assertFalse(result["ok"])
        self.assertIn("query", result["error"])
        result = self.call("stage1", {"mode": "search", "query": "x",
                                      "types": ["text"]})
        self.assertFalse(result["ok"])
        self.assertIn("types", result["error"])

    def test_mode_echoed(self):
        self.assertEqual(self.call("pdf_read", {"pages": [1]})["mode"], "page")
        page = self.call("pdf_read", {"mode": "page", "pages": [1]})
        self.assertEqual(page["mode"], "page")
        search = self.call("pdf_read", {"mode": "search", "query": "中国"})
        self.assertEqual(search["mode"], "search")
        dossier = self.call("page_dossier", {"page": 3})
        self.assertEqual(dossier["mode"], "page")
        facts = self.call("page_dossier", {"mode": "facts", "pages": [1]})
        self.assertEqual(facts["mode"], "facts")
        listing = self.call("stage1", {"mode": "list", "limit": 1})
        self.assertEqual(listing["mode"], "list")

    def test_expected_bca_error_is_soft_and_readable(self):
        result = self.call("popo_list", {})
        self.assertFalse(result["ok"])
        self.assertIn("至少需要一个过滤条件", result["error"])
        self.assertFalse(result["needs_human"])

    def test_bad_param_type_is_readable_error(self):
        result = self.call("pdf_read", {"mode": "page", "pages": "251"})
        self.assertFalse(result["ok"])
        self.assertIn("pages", result["error"])
        self.assertIn("整数列表", result["error"])

    def test_bad_limit_rejected(self):
        result = self.call("pdf_read", {"mode": "search", "query": "中国", "limit": 0})
        self.assertFalse(result["ok"])
        self.assertIn("limit", result["error"])
        self.assertIn("不能小于", result["error"])

    def test_unconfigured_pdf_is_readable_error(self):
        ctx = self.require_ctx_without_pdf()
        result = self.call("pdf_read", {"mode": "page", "pages": [1]}, ctx=ctx)
        self.assertFalse(result["ok"])
        self.assertIn("未配置真值 PDF", result["error"])


# ---------------------------------------------------------------------------
# 2. PDF 真值层
# ---------------------------------------------------------------------------

class TestPdfReadTools(BcaReadToolsTestBase):
    """pdf_read(mode=page|search)：页级文字层 + 文字层全文搜索（合并旧 pdf_text）。"""

    def test_text_page_normal(self):
        result = self.call("pdf_read", {"mode": "page", "pages": [1, 2, 3, 4]})
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(result["mode"], "page")
        self.assertEqual(result["page_count"], 4)
        self.assertEqual(Path(result["pdf"]).resolve(), Path(self.pdf_path).resolve())
        p1, p2, p3, p4 = result["pages"]
        self.assertEqual(p1["page"], 1)
        self.assertTrue(p1["has_text"])
        self.assertTrue(p1["has_text_layer"])
        self.assertEqual(p1["source"], "text_layer")
        self.assertGreaterEqual(p1["chars"], 40)
        self.assertEqual(p1["quality"], "ok")
        self.assertIn("第一部分", p1["text"])
        self.assertFalse(p1["truncated"])
        self.assertEqual(p2["quality"], "ok")
        self.assertEqual(p3["quality"], "suspect")   # 短文字层 → 可疑
        self.assertTrue(p3["has_text"])
        self.assertFalse(p4["has_text"])
        self.assertEqual(p4["chars"], 0)
        self.assertEqual(p4["quality"], "suspect")

    def test_default_mode_is_page(self):
        # 旧调用（不传 mode）与显式 mode=page 完全等价
        legacy = self.call("pdf_read", {"pages": [1]})
        self.assertTrue(legacy["ok"], legacy.get("error"))
        self.assertEqual(legacy["mode"], "page")
        explicit = self.call("pdf_read", {"mode": "page", "pages": [1]})
        self.assertEqual(legacy, explicit)

    def test_text_page_truncation(self):
        result = self.call("pdf_read", {"mode": "page", "pages": [1],
                                        "max_chars_per_page": 10})
        page = result["pages"][0]
        self.assertTrue(page["truncated"])
        self.assertEqual(len(page["text"]), 10)
        self.assertGreater(page["chars"], 10)
        self.assertEqual(page["quality"], "ok")  # quality 按全页字符数，不按返回截断

    def test_text_page_out_of_range_is_soft(self):
        result = self.call("pdf_read", {"mode": "page", "pages": [0, 999]})
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(len(result["pages"]), 2)
        for entry, requested in zip(result["pages"], (0, 999)):
            self.assertEqual(entry["page"], requested)
            self.assertEqual(entry["error"], "page_out_of_range")

    def test_search_whitespace_tolerant(self):
        result = self.call("pdf_read", {"mode": "search",
                                        "query": "关于全球危机 与中国对策研究"})
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(result["mode"], "search")
        self.assertEqual(result["page_count"], 4)
        self.assertEqual(result["scanned_pages"], 4)
        self.assertEqual([hit["page"] for hit in result["hits"]], [2])
        snippet = result["hits"][0]["snippet"]
        self.assertNotIn(" ", snippet)
        self.assertNotIn("\n", snippet)
        self.assertIn("全球危机", snippet)
        self.assertIsInstance(result["hits"][0]["offset"], int)

    def test_search_ascii_case_insensitive(self):
        result = self.call("pdf_read", {"mode": "search",
                                        "query": "panorama of abc crisis"})
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual([hit["page"] for hit in result["hits"]], [1])

    def test_search_pages_scope(self):
        result = self.call("pdf_read", {"mode": "search", "query": "中国",
                                        "pages": [2]})
        self.assertEqual(result["scanned_pages"], 1)
        self.assertTrue(all(hit["page"] == 2 for hit in result["hits"]))
        self.assertTrue(result["hits"])

    def test_search_limit_truncation(self):
        result = self.call("pdf_read", {"mode": "search", "query": "中国",
                                        "limit": 1})
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(len(result["hits"]), 1)
        self.assertTrue(result["truncated"])

    def test_search_no_hit(self):
        result = self.call("pdf_read", {"mode": "search",
                                        "query": "不存在的词组"})
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(result["hits"], [])
        self.assertFalse(result["truncated"])
        self.assertEqual(result["scanned_pages"], 4)

    def test_search_out_of_range_pages_rejected(self):
        result = self.call("pdf_read", {"mode": "search", "query": "中国",
                                        "pages": [99]})
        self.assertFalse(result["ok"])
        self.assertIn("越界", result["error"])


# ---------------------------------------------------------------------------
# 3. Stage1 原始 OCR 层
# ---------------------------------------------------------------------------

class TestStage1Tools(BcaReadToolsTestBase):

    def test_list_all_blocks(self):
        result = self.call("stage1", {"mode": "list", })
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(result["engine"], "paddleocr")
        self.assertEqual(result["total_matched"], len(CONTENT_LIST))
        self.assertFalse(result["truncated"])
        self.assertEqual(len(result["blocks"]), len(CONTENT_LIST))
        first = result["blocks"][0]
        self.assertEqual(first["page"], 1)          # page_idx 0 -> 对外 page 1
        self.assertEqual(first["idx"], 0)           # content_list 下标
        self.assertEqual(first["type"], "title")
        self.assertEqual(first["text_level"], 1)
        self.assertEqual(first["bbox"], CONTENT_LIST[0]["bbox"])
        # page_idx 1 的块对外必须是 page=2
        self.assertTrue(any(b["page"] == 2 and b["idx"] == 2 for b in result["blocks"]))
        # 无 text_level 的块不硬塞该字段
        self.assertNotIn("text_level", result["blocks"][1])

    def test_list_filter_pages_and_types(self):
        result = self.call("stage1", {"mode": "list", "pages": [3]})
        self.assertEqual([b["idx"] for b in result["blocks"]], [5, 6])
        self.assertTrue(all(b["page"] == 3 for b in result["blocks"]))
        self.assertEqual(result["total_matched"], 2)

        result = self.call("stage1", {"mode": "list", "types": ["header"]})
        self.assertEqual([b["idx"] for b in result["blocks"]], [7])

        result = self.call("stage1", {"mode": "list", "pages": [4], "types": ["text"]})
        self.assertEqual([b["idx"] for b in result["blocks"]], [8])

    def test_list_limit_and_max_chars(self):
        result = self.call("stage1", {"mode": "list", "limit": 2})
        self.assertEqual(result["total_matched"], len(CONTENT_LIST))
        self.assertEqual(len(result["blocks"]), 2)
        self.assertTrue(result["truncated"])

        result = self.call("stage1", {"mode": "list", "pages": [1], "max_chars": 6})
        block = result["blocks"][0]
        self.assertEqual(len(block["text"]), 6)
        self.assertTrue(block["truncated"])

    def test_list_no_match_page(self):
        result = self.call("stage1", {"mode": "list", "pages": [99]})
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(result["total_matched"], 0)
        self.assertEqual(result["blocks"], [])
        self.assertFalse(result["truncated"])

    def test_search_content_list_and_markdown(self):
        result = self.call("stage1", {"mode": "search", "query": "全球危机"})
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(result["engine"], "paddleocr")
        hit_indexes = [hit["idx"] for hit in result["content_list_hits"]]
        self.assertEqual(hit_indexes, [2, 6, 7])
        self.assertEqual(result["content_list_hits"][0]["page"], 2)
        self.assertTrue(result["markdown_hits"])
        for hit in result["markdown_hits"]:
            self.assertGreaterEqual(hit["line"], 1)
            self.assertNotIn(" ", hit["snippet"])

    def test_search_can_skip_markdown(self):
        result = self.call("stage1", {"mode": "search", "query": "全球危机", "include_markdown": False})
        self.assertEqual(result["markdown_hits"], [])
        self.assertTrue(result["content_list_hits"])

    def test_search_limit_truncation(self):
        result = self.call("stage1", {"mode": "search", "query": "全球危机", "limit": 1})
        self.assertEqual(len(result["content_list_hits"]), 1)
        self.assertEqual(len(result["markdown_hits"]), 1)
        self.assertTrue(result["truncated"])

    def test_search_ascii_case_insensitive(self):
        result = self.call("stage1", {"mode": "search", "query": "panorama OF abc"})
        self.assertEqual([hit["idx"] for hit in result["content_list_hits"]], [1])
        self.assertTrue(any("Panorama" in hit["snippet"]
                            for hit in result["markdown_hits"]))

    def test_search_no_hit(self):
        result = self.call("stage1", {"mode": "search", "query": "不存在的词组"})
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(result["content_list_hits"], [])
        self.assertEqual(result["markdown_hits"], [])
        self.assertFalse(result["truncated"])


# ---------------------------------------------------------------------------
# 4. Stage2 块层 + 同页对照
# ---------------------------------------------------------------------------

class TestPopoTools(BcaReadToolsTestBase):

    def test_list_requires_filter(self):
        result = self.call("popo_list", {})
        self.assertFalse(result["ok"])
        self.assertIn("至少需要一个过滤条件", result["error"])

    def test_list_by_pages_keeps_file_order(self):
        result = self.call("popo_list", {"pages": [3]})
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(result["matched"], 2)
        self.assertEqual([b["id"] for b in result["blocks"]], [3, 4])
        self.assertEqual([b["type"] for b in result["blocks"]], ["text", "title"])
        self.assertIsNone(result["blocks"][0]["title_level"])
        self.assertEqual(result["blocks"][1]["title_level"], 1)

    def test_list_by_ids_and_types_and_query(self):
        result = self.call("popo_list", {"ids": [7, 3]})
        self.assertEqual([b["id"] for b in result["blocks"]], [3, 7])  # 原文件顺序

        result = self.call("popo_list", {"types": ["title"]})
        self.assertEqual([b["id"] for b in result["blocks"]], [1, 4, 5, 7])

        result = self.call("popo_list", {"query": "全球危机"})
        self.assertEqual([b["id"] for b in result["blocks"]], [2, 4, 5])

        result = self.call("popo_list", {"types": ["title"], "query": "幻影"})
        self.assertEqual([b["id"] for b in result["blocks"]], [7])  # 过滤条件是 AND

    def test_list_limit_and_max_chars(self):
        result = self.call("popo_list", {"types": ["title"], "limit": 2})
        self.assertEqual(result["matched"], 4)
        self.assertEqual(len(result["blocks"]), 2)
        self.assertTrue(result["truncated"])

        result = self.call("popo_list", {"ids": [1], "max_chars": 4})
        block = result["blocks"][0]
        self.assertEqual(len(block["content"]), 4)
        self.assertTrue(block["truncated"])

    def test_diff_text_to_title_promotion(self):
        result = self.call("popo_diff_stage1", {"pages": [3]})
        self.assertTrue(result["ok"], result.get("error"))
        page = result["pages"][0]
        self.assertEqual(page["page"], 3)
        self.assertEqual(page["stage1_count"], 2)
        self.assertEqual(page["popo_count"], 2)
        self.assertEqual(page["stage1_only"], [])
        self.assertEqual(page["popo_only"], [])
        self.assertEqual(len(page["type_changes"]), 1)
        change = page["type_changes"][0]
        self.assertEqual(change["stage1_type"], "text")
        self.assertEqual(change["popo_type"], "title")
        self.assertEqual(change["popo_id"], 4)
        self.assertEqual(change["level"], 1)

    def test_diff_header_to_title_phantom(self):
        result = self.call("popo_diff_stage1", {"pages": [4]})
        page = result["pages"][0]
        self.assertEqual(page["stage1_count"], 4)
        self.assertEqual(page["popo_count"], 3)
        self.assertEqual(len(page["type_changes"]), 1)
        change = page["type_changes"][0]
        self.assertEqual(change["stage1_type"], "header")   # 页眉
        self.assertEqual(change["popo_type"], "title")      # 被抬成篇题
        self.assertEqual(change["popo_id"], 5)
        self.assertEqual([b["idx"] for b in page["stage1_only"]], [9, 10])
        self.assertEqual([b["type"] for b in page["stage1_only"]],
                         ["page_number", "image"])
        self.assertEqual([b["id"] for b in page["popo_only"]], [7])
        self.assertEqual(page["popo_only"][0]["type"], "title")

    def test_diff_stage1_only_blocks(self):
        result = self.call("popo_diff_stage1", {"pages": [2]})
        page = result["pages"][0]
        self.assertEqual(page["stage1_count"], 3)
        self.assertEqual(page["popo_count"], 1)
        self.assertEqual(page["type_changes"], [])
        self.assertEqual([b["idx"] for b in page["stage1_only"]], [3, 4])
        self.assertEqual(page["popo_only"], [])

    def test_diff_note_says_approximate(self):
        result = self.call("popo_diff_stage1", {"pages": [3]})
        self.assertIn("近似", result["note"])
        self.assertIn("不是严格 diff", result["note"])

    def test_diff_include_level_off_by_default(self):
        """默认 false：不出现 level_changes，返回与显式 false 完全一致（旧契约不变）。"""
        default = self.call("popo_diff_stage1", {"pages": [3]})
        explicit = self.call("popo_diff_stage1",
                             {"pages": [3], "include_level": False})
        self.assertEqual(default, explicit)
        self.assertNotIn("level_changes", default["pages"][0])
        self.assertNotIn("include_level=true", default["note"])

    def test_diff_include_level_true(self):
        result = self.call("popo_diff_stage1",
                           {"pages": [3, 4], "include_level": True})
        self.assertTrue(result["ok"], result.get("error"))
        page3, page4 = result["pages"]
        # p3：Stage1「第二部分」无 text_level、popo level=-1 → 掉级可见
        self.assertEqual(len(page3["level_changes"]), 1)
        change = page3["level_changes"][0]
        self.assertEqual(change["text"], "第二部分")
        self.assertEqual(change["popo_id"], 3)
        self.assertEqual(change["stage1_type"], "text")
        self.assertIsNone(change["stage1_level"])
        self.assertEqual(change["popo_level"], -1)
        self.assertIsNone(change["popo_title_level"])
        # type_changes 照旧存在，不受 include_level 影响
        self.assertEqual(len(page3["type_changes"]), 1)
        # p4：idx8 text 命中 id6（level=-1）→ 报；idx7 header 命中 id5（level=1）→ 不报
        ids4 = [item["popo_id"] for item in page4["level_changes"]]
        self.assertIn(6, ids4)
        self.assertNotIn(5, ids4)
        self.assertIn("include_level=true", result["note"])

    def test_diff_include_level_bad_type(self):
        result = self.call("popo_diff_stage1",
                           {"pages": [3], "include_level": "yes"})
        self.assertFalse(result["ok"])
        self.assertIn("include_level", result["error"])
        self.assertIn("布尔", result["error"])

    def test_diff_empty_page(self):
        result = self.call("popo_diff_stage1", {"pages": [99]})
        self.assertTrue(result["ok"], result.get("error"))
        page = result["pages"][0]
        self.assertEqual(page["stage1_count"], 0)
        self.assertEqual(page["popo_count"], 0)
        self.assertEqual(page["stage1_only"], [])
        self.assertEqual(page["popo_only"], [])
        self.assertEqual(page["type_changes"], [])


# ---------------------------------------------------------------------------
# 5. 跨层只读工具
# ---------------------------------------------------------------------------

class TestReadTools(BcaReadToolsTestBase):

    def test_search_everywhere_default_layers(self):
        result = self.call("search_everywhere", {"query": "全球危机"})
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(result["counts"],
                         {"pdf": 1, "stage1": 3, "popo": 3, "structure": 1})
        self.assertFalse(result["truncated"])
        refs = {hit["ref"] for hit in result["hits"]}
        self.assertIn("pdf:p2", refs)
        self.assertIn("stage1:idx2", refs)
        self.assertIn("popo:id2", refs)
        self.assertIn("structure:toc_entries[1]", refs)
        for hit in result["hits"]:
            self.assertIn(hit["layer"], {"pdf", "stage1", "popo", "structure"})
            self.assertLessEqual(len(hit["snippet"]), 120)

    def test_search_everywhere_layers_and_refs(self):
        result = self.call("search_everywhere",
                           {"query": "幻影", "layers": ["popo", "structure"]})
        self.assertEqual(result["counts"], {"popo": 1, "structure": 1})
        self.assertEqual({hit["ref"] for hit in result["hits"]},
                         {"popo:id7", "structure:toc_entries[3]"})

    def test_search_everywhere_limit_per_layer(self):
        result = self.call("search_everywhere", {"query": "中国", "limit": 1})
        self.assertTrue(result["truncated"])
        per_layer = Counter(hit["layer"] for hit in result["hits"])
        for layer, count in per_layer.items():
            self.assertLessEqual(count, 1, layer)

    def test_search_everywhere_unknown_layer(self):
        result = self.call("search_everywhere", {"query": "中国", "layers": ["epub"]})
        self.assertFalse(result["ok"])
        self.assertIn("未知层", result["error"])

    def test_search_everywhere_no_hit(self):
        result = self.call("search_everywhere", {"query": "不存在的词组"})
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(result["hits"], [])
        self.assertEqual(result["counts"],
                         {"pdf": 0, "stage1": 0, "popo": 0, "structure": 0})
        self.assertFalse(result["truncated"])

    def test_search_everywhere_without_pdf_context(self):
        ctx = self.require_ctx_without_pdf()
        result = self.call("search_everywhere",
                           {"query": "第二部分", "layers": ["popo", "structure"]}, ctx=ctx)
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(result["counts"], {"popo": 2, "structure": 1})
        # 默认层含 pdf，没有真值 PDF 时必须明确失败而不是静默少搜一层
        result = self.call("search_everywhere", {"query": "中国"}, ctx=ctx)
        self.assertFalse(result["ok"])
        self.assertIn("未配置真值 PDF", result["error"])

    def test_page_dossier(self):
        result = self.call("page_dossier", {"page": 3})
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(result["mode"], "page")     # 缺省 mode 回显 page
        self.assertEqual(result["page"], 3)
        self.assertTrue(result["pdf"]["has_text"])
        self.assertIn("第二部分", result["pdf"]["text"])
        self.assertEqual([b["idx"] for b in result["stage1_blocks"]], [5, 6])
        self.assertEqual([b["id"] for b in result["popo_blocks"]], [3, 4])
        self.assertEqual([e["index"] for e in result["toc_entries"]], [2])
        self.assertEqual(result["toc_entries"][0]["text"], "第二部分")

    def test_page_dossier_default_equals_explicit_mode(self):
        legacy = self.call("page_dossier", {"page": 3})
        explicit = self.call("page_dossier", {"mode": "page", "page": 3})
        self.assertEqual(legacy, explicit)

    def test_page_dossier_max_chars(self):
        result = self.call("page_dossier", {"mode": "page", "page": 2,
                                            "max_chars": 10})
        pdf = result["pdf"]
        self.assertTrue(pdf["truncated"])
        self.assertTrue(pdf["text"].endswith("…"))
        self.assertEqual(len(pdf["text"]), 11)
        self.assertTrue(result["stage1_blocks"][0]["text"].endswith("…"))
        self.assertTrue(result["popo_blocks"][0]["content"].endswith("…"))
        self.assertTrue(result["toc_entries"][0]["text"].endswith("…"))

    def test_page_dossier_out_of_range(self):
        result = self.call("page_dossier", {"page": 999})
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(result["pdf"]["error"], "page_out_of_range")
        self.assertEqual(result["stage1_blocks"], [])
        self.assertEqual(result["popo_blocks"], [])
        self.assertEqual(result["toc_entries"], [])

    def test_page_dossier_toc_page_null_not_matched(self):
        result = self.call("page_dossier", {"page": 4})
        self.assertEqual(result["toc_entries"], [])

    def test_page_dossier_facts(self):
        result = self.call("page_dossier", {"mode": "facts", "pages": [1, 2, 4]})
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(result["mode"], "facts")
        pages = {entry["page"]: entry for entry in result["pages"]}
        self.assertEqual(set(pages), {1, 2, 4})

        p1 = pages[1]
        self.assertIn("第一部分 中国的真实经验", p1["pdf_lines"])
        self.assertIn("第一部分 中国的真实经验", p1["part_titles"])
        self.assertTrue(any(c["source"] == "pdf" and c["line"] == 1
                            for c in p1["candidate_headings"]))
        self.assertTrue(any(c["source"] == "stage1" for c in p1["candidate_headings"]))

        p2 = pages[2]
        self.assertIn("12", p2["printed_page_numbers"])
        self.assertIn("IV", p2["printed_page_numbers"])
        self.assertIn("12", p2["pdf_lines"])

        p4 = pages[4]
        self.assertEqual(p4["pdf_lines"], [])
        self.assertTrue(any(c["source"] == "stage1" for c in p4["candidate_headings"]))
        self.assertIn("第二部分 关于全球危机与中国对策研究的简报和会议记录选辑",
                      p4["part_titles"])

        self.assertIn("只罗列", result["note"])

    def test_page_dossier_facts_empty_pages(self):
        result = self.call("page_dossier", {"mode": "facts", "pages": []})
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(result["mode"], "facts")
        self.assertEqual(result["pages"], [])

    def test_page_dossier_facts_out_of_range(self):
        result = self.call("page_dossier", {"mode": "facts", "pages": [99]})
        self.assertTrue(result["ok"], result.get("error"))
        page = result["pages"][0]
        self.assertEqual(page["error"], "page_out_of_range")
        self.assertEqual(page["pdf_lines"], [])
        self.assertEqual(page["part_titles"], [])


# ---------------------------------------------------------------------------
# 6. baci 真实产物只读集成（目录/PDF 不存在自动 skip）
#    改前证据 -> 冻结副本 verify/baci-before/
#    修复后不回退 -> live 副本 bca-live-001/baci
# ---------------------------------------------------------------------------

BACI_RUN = REPO_ROOT / "_regress" / "agent-runs" / "bca-live-001"
BACI_LIVE = BACI_RUN / "baci"
BACI_BEFORE = BACI_RUN / "verify" / "baci-before"
BACI_GOLD_PDF = REPO_ROOT / "_regress" / "gold" / "baci" / "source.pdf"

#: 被截断的篇题在 structure.toc_entries 里的下标（P1 根因①）
TOC_PART_ENTRY_INDEX = 41
#: 修复后被补全的篇题（文本原样取自 PDF p251 文字层，非生成式改写）
TOC_PART_TITLE_FULL = "第二部分 关于全球危机与中国对策研究的简报和会议记录选辑"
#: 修复前被截断的篇题
TOC_PART_TITLE_TRUNCATED = "简报和会议记录选辑"


class TestBaciPreFixEvidence(unittest.TestCase):
    """改前证据链：指向冻结副本 verify/baci-before/（P1 修复前的逐文件副本）。

    这些断言描述"修复前长什么样"（P1 靶子的取证形态），在修复后的 live 副本上
    必然不再成立；指向冻结副本后，改前证据可以永久可回归。
    """

    @classmethod
    def setUpClass(cls):
        if not BACI_BEFORE.is_dir():
            raise unittest.SkipTest("改前冻结副本不存在: {}".format(BACI_BEFORE))
        if not BACI_GOLD_PDF.is_file():
            raise unittest.SkipTest("baci 真值 PDF 不存在: {}".format(BACI_GOLD_PDF))
        cls.ctx = BcaContext(BACI_BEFORE, run_dir=BACI_RUN,
                             pdf_path=BACI_GOLD_PDF)

    def test_diff_shows_pre_fix_root_cause_shapes(self):
        result = call_tool("popo_diff_stage1", {"pages": [251, 254]}, self.ctx)
        self.assertTrue(result["ok"], result.get("error"))
        p251, p254 = result["pages"]

        # p251：Stage1 的 text 副题被 Stage2 改写成 title（类型被改写）
        p251_changes = {(c["stage1_type"], c["popo_type"], c["popo_id"])
                        for c in p251["type_changes"]}
        self.assertIn(("text", "title", 1491), p251_changes)

        # p254：页眉 header 被抬成 title —— 幻影篇题的来源
        p254_changes = {(c["stage1_type"], c["popo_type"], c["popo_id"])
                        for c in p254["type_changes"]}
        self.assertIn(("header", "title", 1499), p254_changes)
        self.assertTrue(any(b["type"] == "page_number"
                            for b in p254["stage1_only"]))

    def test_pre_fix_level_drop_visible_with_include_level(self):
        """改前 p251 id=1490：Stage1 是无 text_level 的 text，popo level=-1 → 掉级可见。"""
        result = call_tool("popo_diff_stage1",
                           {"pages": [251], "include_level": True}, self.ctx)
        self.assertTrue(result["ok"], result.get("error"))
        page = result["pages"][0]
        by_id = {item["popo_id"]: item for item in page["level_changes"]}
        self.assertIn(1490, by_id)
        dropped = by_id[1490]
        self.assertEqual(dropped["stage1_type"], "text")
        self.assertIsNone(dropped["stage1_level"])
        self.assertEqual(dropped["popo_level"], -1)
        self.assertIsNone(dropped["popo_title_level"])

    def test_pre_fix_page254_has_phantom_title_block(self):
        result = call_tool("page_dossier", {"page": 254}, self.ctx)
        self.assertTrue(result["ok"], result.get("error"))
        popo_by_id = {block["id"]: block for block in result["popo_blocks"]}
        self.assertIn(1499, popo_by_id)
        phantom = popo_by_id[1499]
        self.assertEqual(phantom["type"], "title")
        self.assertEqual(phantom["source_label"], "header")  # 页眉被抬成篇题
        # PDF 层：p254 顶部同一串是页眉位置，不是篇首
        self.assertTrue(result["pdf"]["has_text"])
        self.assertIn("关于全球危机与中国对策研究的", result["pdf"]["text"])

    def test_pre_fix_toc_entry_41_truncated(self):
        entries = self.ctx.structure.get("toc_entries") or []
        self.assertGreater(len(entries), TOC_PART_ENTRY_INDEX)
        entry = entries[TOC_PART_ENTRY_INDEX]
        self.assertEqual(entry["text"], TOC_PART_TITLE_TRUNCATED)  # 篇题被截断
        self.assertIsNone(entry["page"])                            # 拿不到篇首页码
        # 跨层检索能从 structure 层定位到这条截断条目
        result = call_tool("search_everywhere",
                           {"query": "简报和会议记录选辑", "limit": 5}, self.ctx)
        self.assertTrue(result["ok"], result.get("error"))
        for layer in ("pdf", "stage1", "popo", "structure"):
            self.assertGreater(result["counts"][layer], 0, layer)
        refs = {hit["ref"] for hit in result["hits"]}
        self.assertIn("structure:toc_entries[{}]".format(TOC_PART_ENTRY_INDEX), refs)
        self.assertIn("popo:id1499", refs)   # 幻影块此时还在块表里


class TestBaciLiveAfterFix(unittest.TestCase):
    """修复后不回退：live 副本（P1 已用 bca 工具重放修复，exam toc-043 fail→pass）。"""

    @classmethod
    def setUpClass(cls):
        if not BACI_LIVE.is_dir():
            raise unittest.SkipTest("修复后 live 副本不存在: {}".format(BACI_LIVE))
        cls.ctx = BcaContext(BACI_LIVE, run_dir=BACI_RUN)
        pdf = cls.ctx.pdf_path
        if pdf is None or not Path(pdf).is_file():
            raise unittest.SkipTest("baci 真值 PDF 不可用: {}".format(pdf))

    def test_pdf_text_layer_p251_facts_still_there(self):
        result = call_tool("pdf_read",
                           {"mode": "page", "pages": [251, 254], "max_chars_per_page": 3000}, self.ctx)
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(result["mode"], "page")
        self.assertEqual(result["page_count"], 350)
        p251, p254 = result["pages"]
        self.assertTrue(p251["has_text"])
        self.assertEqual(p251["quality"], "ok")
        for needle in ("第二部分", "关于全球危机与中国对策研究的", "简报和会议记录选辑"):
            self.assertIn(needle, p251["text"])
        self.assertIn("关于全球危机与中国对策研究的", p254["text"])

    def test_no_phantom_title_on_p254(self):
        diff = call_tool("popo_diff_stage1", {"pages": [254]}, self.ctx)
        self.assertTrue(diff["ok"], diff.get("error"))
        page = diff["pages"][0]
        # 修复后：p254 不再有 header→title（幻影篇题已降级/移除）
        self.assertEqual(
            [c for c in page["type_changes"] if c["popo_type"] == "title"], [])

        dossier = call_tool("page_dossier", {"page": 254}, self.ctx)
        self.assertTrue(dossier["ok"], dossier.get("error"))
        # 修复后：幻影块 id=1499 已不在 p254 块表；该页不应再出现 title 块
        self.assertNotIn(1499, [b["id"] for b in dossier["popo_blocks"]])
        self.assertNotIn("title", [b["type"] for b in dossier["popo_blocks"]])

        listed = call_tool("popo_list", {"pages": [254], "types": ["title"]}, self.ctx)
        self.assertTrue(listed["ok"], listed.get("error"))
        self.assertEqual(listed["matched"], 0)

    def test_p251_part_title_promoted(self):
        dossier = call_tool("page_dossier", {"page": 251}, self.ctx)
        self.assertTrue(dossier["ok"], dossier.get("error"))

        # Stage1 原始层仍是 text 的「第二部分」（原始 OCR 没被改）
        stage1_block = next(b for b in dossier["stage1_blocks"]
                            if b["text"] == "第二部分")
        self.assertEqual(stage1_block["type"], "text")

        # Stage2 块表：id=1490 已被提升为 title level=1（P1 修复目标）
        popo_by_id = {block["id"]: block for block in dossier["popo_blocks"]}
        self.assertIn(1490, popo_by_id)
        self.assertEqual(popo_by_id[1490]["type"], "title")
        self.assertEqual(popo_by_id[1490]["level"], 1)

        # PDF 真值层仍能搜到同一串（证据链未断）
        search = call_tool("pdf_read",
                           {"mode": "search", "query": "第二部分", "pages": [251]}, self.ctx)
        self.assertTrue(search["ok"], search.get("error"))
        self.assertEqual(search["mode"], "search")
        self.assertTrue(search["hits"])

        # include_level：修复后 id=1490 已 title/level=1，不再作为掉级上报
        diff = call_tool("popo_diff_stage1",
                         {"pages": [251], "include_level": True}, self.ctx)
        self.assertTrue(diff["ok"], diff.get("error"))
        level_ids = [item["popo_id"]
                     for item in diff["pages"][0]["level_changes"]]
        self.assertNotIn(1490, level_ids)

    def test_toc_entry_41_completed(self):
        entries = self.ctx.structure.get("toc_entries") or []
        self.assertGreater(len(entries), TOC_PART_ENTRY_INDEX)
        entry = entries[TOC_PART_ENTRY_INDEX]
        self.assertEqual(entry["text"], TOC_PART_TITLE_FULL)  # 文本补全
        self.assertEqual(entry["level"], 1)
        self.assertEqual(entry["page"], 251)                  # 篇首页码补上
        # 结构层仍可被跨层检索定位；PDF/Stage1 也应命中完整篇题
        result = call_tool("search_everywhere",
                           {"query": TOC_PART_TITLE_FULL, "limit": 5}, self.ctx)
        self.assertTrue(result["ok"], result.get("error"))
        refs = {hit["ref"] for hit in result["hits"]}
        self.assertIn("structure:toc_entries[{}]".format(TOC_PART_ENTRY_INDEX), refs)
        for layer in ("pdf", "stage1"):
            self.assertGreater(result["counts"][layer], 0, layer)

    def test_search_everywhere_layers_alive_and_no_phantom(self):
        result = call_tool("search_everywhere",
                           {"query": "简报和会议记录选辑", "limit": 5}, self.ctx)
        self.assertTrue(result["ok"], result.get("error"))
        for layer in ("pdf", "stage1", "popo", "structure"):
            self.assertGreater(result["counts"][layer], 0, layer)
        refs = {hit["ref"] for hit in result["hits"]}
        self.assertIn("structure:toc_entries[{}]".format(TOC_PART_ENTRY_INDEX), refs)
        self.assertNotIn("popo:id1499", refs)  # 幻影块不会从检索层回来

    def test_read_tools_do_not_modify_artifacts(self):
        paths = [BACI_LIVE / "structure.json", BACI_LIVE / "popo_blocks.json"]
        before = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
        call_tool("pdf_read", {"mode": "page", "pages": [251]}, self.ctx)
        call_tool("pdf_read", {"mode": "search", "query": "第二部分", "pages": [251, 254]}, self.ctx)
        call_tool("stage1", {"mode": "list", "pages": [251]}, self.ctx)
        call_tool("stage1", {"mode": "search", "query": "第二部分", "limit": 2}, self.ctx)
        call_tool("popo_list", {"pages": [251]}, self.ctx)
        call_tool("popo_diff_stage1", {"pages": [251, 254]}, self.ctx)
        call_tool("search_everywhere", {"query": "第二部分", "limit": 2}, self.ctx)
        call_tool("page_dossier", {"page": 251}, self.ctx)
        call_tool("page_dossier", {"mode": "facts", "pages": [251]}, self.ctx)
        after = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
        self.assertEqual(before, after)


if __name__ == "__main__":
    unittest.main(verbosity=2)
