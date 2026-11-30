#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_bca_scan_tools.py —— BCA 可读性巡检层（scan_tools）回归测试。

第 5 场工具治理后只注册 1 个只读工具 readability_scan(checks=[...])，
2026-10-31 阶段 A1 扩到 12 项、阶段 C1 增至 13 项 check；本文件按 check 组织断言（单 check 平铺旧契约，
多 check 返回 results 分组）：
  running_head / chapter_boundary / note_block / section_number_body /
  paragraph_continuation / quote_pair / quote / readability_sample
  （4 项阶段 A1 新 check —— heading_coverage / latex_glyph / cover_guard /
  jp_proofread —— 的详细 fixture 在 tests/test_bca_scan_extra.py）

三层夹具：
1) 合成 "dirty" 小书（tempfile，6 页）：structure/popo/content_list/epub/md/tex/PDF
   同时含 4 类可读性缺陷（运行头泄漏 + 边界吞章 + text 型注文 + 同侧引号/裸 ASCII），
   每工具都有正例/负例/失败方向断言；
2) "clean" 小书与空目录：负例（无缺陷不误报）与失败方向（产物缺失 → BcaError）；
3) 集成：对冻结基线 _regress/agent-runs/bca-live-003/defend-run/defend 只读断言
   （目录不存在 skipTest）——第四场用户验收暴露的 4 类问题必须在这里被抓到：
   p25 id165 / p26 id168 运行头、Introduction page_end=28 吞 p24 id157、
   p21 id130-155 共 26 条 text 型注文、成品 PDF 首屏同侧引号、tex 裸 ASCII 双引号；
   并校验巡检前后结构/块表/EPUB 哈希不变（只读）。

运行：
  $env:PYTHONIOENCODING='utf-8'; .venv/Scripts/python.exe tests/test_bca_scan_tools.py
"""

import hashlib
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import fitz  # noqa: E402

import bca.scan_tools  # noqa: E402,F401  —— import 即通过 @tool 注册
from bca.context import BcaContext  # noqa: E402
from bca.registry import TOOLS, call_tool, get_tool  # noqa: E402

EXPECTED_TOOLS = {
    # 第 5 场工具治理：5 个只读巡检合并为 1 个工具（checks 选择子检查）
    "readability_scan": ("scan", "read"),
}

# 冻结基线（第三场 defend 验收态；只读，不得修改）
LIVE003 = REPO_ROOT / "_regress/agent-runs/bca-live-003/defend-run/defend"
ACCEPT_PDF = REPO_ROOT / "output/BCA验收-2026-10-30/03-defend-必须保卫社会.pdf"


# ---------------------------------------------------------------------------
# 合成 fixture
# ---------------------------------------------------------------------------

STRUCTURE = {
    "engine": "hybrid",
    "metadata": {"title": "巡检合成书", "language": "en"},
    "front_matter": [
        {"type": "cover", "label": "Cover", "page_start": 1, "page_end": 1,
         "keep": False},
        {"type": "introduction", "label": "Introduction: A Note",
         "page_start": 2, "page_end": 3, "keep": True},
    ],
    "back_matter": [
        {"type": "appendix", "label": "Appendix", "page_start": 6, "page_end": 6,
         "keep": True},
    ],
    "noise_ranges": [],
    "toc_entries": [
        {"text": "Prologue: Before", "level": 1, "page": 2},
        {"text": "Introduction: A Note", "level": 1, "page": None},
        {"text": "one 1 JANUARY 2020", "level": 1, "page": 1},
        {"text": "two 8 JANUARY 2020", "level": 1, "page": 3},
        {"text": "Appendix", "level": 1, "page": 3},
    ],
    "toc_source": None,
    "popo_blocks_file": "popo_blocks.json",
}


def _block(block_id, page, block_type, content, bbox, level=-1, source="text"):
    return {
        "id": block_id, "page": page, "type": block_type, "content": content,
        "level": level, "title_level": level if level > 0 else 0,
        "source_label": source, "bbox": bbox,
    }


POPO_BLOCKS = [
    _block(1, 1, "title", "Prologue: Before", [0.3, 0.2, 0.7, 0.25], 1),
    _block(2, 1, "text", "COVER TEXT", [0.3, 0.4, 0.7, 0.5]),
    _block(3, 2, "title", "Introduction: A Note", [0.3, 0.2, 0.7, 0.25], 1),
    _block(4, 2, "text",
           "Introduction body paragraph long enough to be real text for the page.",
           [0.1, 0.3, 0.9, 0.6]),
    _block(5, 3, "title", "one 1 JANUARY 2020", [0.3, 0.25, 0.7, 0.3], 1, "header"),
    _block(6, 3, "text", "1. First note.", [0.1, 0.80, 0.9, 0.83]),
    _block(7, 3, "text", "2. Second note.", [0.1, 0.84, 0.9, 0.87]),
    _block(8, 3, "text", "3. Third note.", [0.1, 0.88, 0.9, 0.91]),
    _block(9, 3, "text", "4. Fourth note.", [0.1, 0.92, 0.9, 0.95]),
    _block(10, 4, "text", "RUNNING HEAD X", [0.1, 0.05, 0.9, 0.09],
           source="header"),
    _block(11, 4, "text", "42", [0.85, 0.03, 0.95, 0.07], source="header"),
    _block(12, 4, "text",
           "Page four body paragraph that is long enough for a first body line.",
           [0.1, 0.2, 0.9, 0.6]),
    _block(13, 4, "text", "RUNNING HEAD Y", [0.1, 0.06, 0.9, 0.10]),
    _block(14, 4, "text", "one 1 JANUARY 2020", [0.1, 0.12, 0.9, 0.15]),
    _block(15, 5, "title", "two 8 JANUARY 2020", [0.3, 0.25, 0.7, 0.3], 1, "header"),
    _block(16, 5, "text", "two 8 JANUARY 2020", [0.1, 0.05, 0.9, 0.09],
           source="header"),
    _block(17, 5, "page_footnote", "1 Footnote one text.", [0.1, 0.85, 0.9, 0.88]),
    _block(18, 5, "page_footnote", "2 Footnote two text.", [0.1, 0.89, 0.9, 0.92]),
    _block(19, 5, "page_footnote", "3 Footnote three text.", [0.1, 0.93, 0.9, 0.96]),
    _block(20, 5, "text", "RUNNING HEAD Y", [0.1, 0.06, 0.9, 0.10]),
    _block(21, 6, "title", "Appendix", [0.3, 0.2, 0.7, 0.25], 1),
    _block(22, 6, "text", "RUNNING HEAD Y", [0.1, 0.06, 0.9, 0.10]),
    _block(23, 6, "text", "5. Fifth note.", [0.1, 0.60, 0.9, 0.63]),
    _block(24, 6, "text", "7. Seventh note.", [0.1, 0.64, 0.9, 0.67]),
    _block(25, 6, "text", "short frag", [0.1, 0.30, 0.9, 0.33]),
]

CONTENT_LIST = [
    {"type": "text", "page_idx": 0, "bbox": [60, 60, 500, 100],
     "text": "COVER TEXT"},
    {"type": "header", "page_idx": 1, "bbox": [60, 50, 500, 80],
     "text": "Introduction: A Note"},
    {"type": "text", "page_idx": 1, "bbox": [60, 100, 500, 400],
     "text": "Introduction body paragraph long enough to be real text for the page."},
    {"type": "page_number", "page_idx": 2, "bbox": [60, 700, 100, 730],
     "text": "iii"},
    {"type": "header", "page_idx": 3, "bbox": [60, 50, 500, 80],
     "text": "RUNNING HEAD X"},
    {"type": "page_number", "page_idx": 3, "bbox": [60, 40, 100, 70],
     "text": "42"},
    {"type": "text", "page_idx": 3, "bbox": [60, 100, 500, 400],
     "text": "Page four body paragraph that is long enough for a first body line."},
    {"type": "header", "page_idx": 4, "bbox": [60, 50, 500, 80],
     "text": "RUNNING HEAD X"},
    {"type": "header", "page_idx": 5, "bbox": [60, 50, 500, 80],
     "text": "Appendix"},
]

DIRTY_EPUB_XHTML = u"""<?xml version='1.0' encoding='utf-8'?>
<html xmlns="http://www.w3.org/1999/xhtml"><body>
<p>He said \u201DWrong side\u201D loudly.</p>
<p>Mix "straight" with \u201Ccurly\u201D text.</p>
</body></html>
"""

CLEAN_EPUB_XHTML = u"""<?xml version='1.0' encoding='utf-8'?>
<html xmlns="http://www.w3.org/1999/xhtml"><body>
<p>He said \u201Chello\u201D kindly.</p>
</body></html>
"""

DIRTY_MD = u"""# Clean Markdown

He said \u201Chello\u201D and then left.
"""

DIRTY_TEX = u"""\\documentclass{book}
\\begin{document}
\\chapter{A Chapter}
This is "plain ASCII" quote in TeX.
\\end{document}
"""

CLEAN_TEX = u"""\\documentclass{book}
\\begin{document}
\\chapter{A Chapter}
This is \u0060\u0060paired'' TeX quote.
\\end{document}
"""

#: 合成 PDF：p1 同侧弯引号、p2/p3 也是右引号（制造 U+201C/U+201D 失衡），p4-6 正常
PDF_PAGE_TEXTS = [
    u"\u201DSame side\u201D quote on the first page",
    u"\u201DSecond page\u201D quote",
    u"\u201DThird page\u201D quote",
    "plain page four text",
    "plain page five text",
    "plain page six text",
]


def write_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")


def make_pdf(path, page_texts):
    path.parent.mkdir(parents=True, exist_ok=True)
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


def make_epub(path, xhtml):
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(str(path), "w") as archive:
        archive.writestr("mimetype", "application/epub+zip")
        archive.writestr("EPUB/body.xhtml", xhtml)


def build_dirty_book(root):
    book = root / "scan-book"
    book.mkdir()
    write_json(book / "structure.json", STRUCTURE)
    write_json(book / "popo_blocks.json", POPO_BLOCKS)
    engine = book / "paddleocr"
    write_json(engine / "scan-book_content_list.json", CONTENT_LIST)
    (engine / "scan-book.md").write_text("# scan\n", encoding="utf-8")
    make_epub(book / "epub" / "scan-book.epub", DIRTY_EPUB_XHTML)
    (book / "md").mkdir()
    (book / "md" / "scan-book.md").write_text(DIRTY_MD, encoding="utf-8")
    (book / "tex").mkdir()
    (book / "tex" / "scan-book.tex").write_text(DIRTY_TEX, encoding="utf-8")
    pdf_path = root / "source.pdf"
    make_pdf(pdf_path, PDF_PAGE_TEXTS)
    return book, pdf_path


def build_clean_book(root):
    book = root / "clean-book"
    (book / "epub").mkdir(parents=True)
    make_epub(book / "epub" / "clean-book.epub", CLEAN_EPUB_XHTML)
    (book / "md").mkdir()
    (book / "md" / "clean-book.md").write_text(
        u"# Clean\n\nHe said \u201Chello\u201D kindly.\n", encoding="utf-8")
    (book / "tex").mkdir()
    (book / "tex" / "clean-book.tex").write_text(CLEAN_TEX, encoding="utf-8")
    return book


STRUCTURE_TOC = {
    "engine": "hybrid",
    "metadata": {"title": "目录页合成书", "language": "en"},
    "front_matter": [
        {"type": "cover", "label": "Cover", "page_start": 1, "page_end": 1,
         "keep": False},
        {"type": "toc", "label": "Table of Contents", "page_start": 2,
         "page_end": 3, "keep": False},
    ],
    "back_matter": [],
    "noise_ranges": [],
    "toc_entries": [
        {"text": "one 1 JANUARY 2020", "level": 1, "page": 1},
    ],
    "toc_source": None,
}

POPO_TOC_BLOCKS = [
    _block(1, 2, "text", "one 1 JANUARY 2020", [0.3, 0.4, 0.7, 0.45]),
    _block(2, 4, "title", "one 1 JANUARY 2020", [0.3, 0.2, 0.7, 0.25], 1),
    _block(3, 4, "text",
           "Page four body paragraph that is long enough for a first body line.",
           [0.1, 0.3, 0.9, 0.6]),
]


def build_toc_book(root):
    """目录页上有同名条目、正文里才是真标题：不能误报 dup_title。"""
    book = root / "toc-book"
    book.mkdir()
    write_json(book / "structure.json", STRUCTURE_TOC)
    write_json(book / "popo_blocks.json", POPO_TOC_BLOCKS)
    return book


def build_no_stage1_book(root):
    book = root / "nostage1-book"
    book.mkdir()
    write_json(book / "structure.json", STRUCTURE)
    write_json(book / "popo_blocks.json", POPO_BLOCKS)
    return book


def build_empty_book(root):
    book = root / "empty-book"
    book.mkdir()
    return book


def sha256_of(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class ScanFixtureBase(unittest.TestCase):
    """合成夹具（dirty / clean / no-stage1 / empty），各测试类共用。"""

    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.TemporaryDirectory()
        root = Path(cls._tmpdir.name)
        cls.book_dir, cls.pdf_path = build_dirty_book(root)
        cls.clean_dir = build_clean_book(root)
        cls.no_stage1_dir = build_no_stage1_book(root)
        cls.toc_dir = build_toc_book(root)
        cls.empty_dir = build_empty_book(root)
        cls.ctx = BcaContext(cls.book_dir, pdf_path=cls.pdf_path)
        cls.clean_ctx = BcaContext(cls.clean_dir)
        cls.no_stage1_ctx = BcaContext(cls.no_stage1_dir)
        cls.toc_ctx = BcaContext(cls.toc_dir)
        cls.empty_ctx = BcaContext(cls.empty_dir)

    @classmethod
    def tearDownClass(cls):
        cls._tmpdir.cleanup()

    def call(self, name, params, ctx=None):
        return call_tool(name, params, ctx if ctx is not None else self.ctx)


# ---------------------------------------------------------------------------
# 1. 注册/契约层
# ---------------------------------------------------------------------------

class TestScanRegistryContract(ScanFixtureBase):

    def test_one_tool_registered_with_tags(self):
        missing = sorted(set(EXPECTED_TOOLS) - set(TOOLS))
        self.assertEqual(missing, [], "缺工具: {}".format(missing))
        for name, tags in EXPECTED_TOOLS.items():
            spec = TOOLS[name]
            self.assertEqual(tuple(spec.tags), tags, name)
            self.assertTrue(spec.summary, name)
            self.assertTrue(spec.params, name)
            self.assertTrue(spec.returns, name)
            self.assertIn("read", spec.tags, name)

    def test_checks_dispatch_and_validation(self):
        # 单 check 平铺旧契约、多 check 分组到 results
        single = self.call("readability_scan", {"checks": ["running_head"]})
        self.assertTrue(single["ok"], single.get("error"))
        self.assertEqual(single["checks"], ["running_head"])
        self.assertEqual(single["check"], "running_head")
        self.assertIn("candidates", single)
        self.assertNotIn("results", single)
        multi = self.call("readability_scan",
                          {"checks": ["running_head", "chapter_boundary"]})
        self.assertTrue(multi["ok"], multi.get("error"))
        self.assertEqual(multi["checks"], ["running_head", "chapter_boundary"])
        self.assertEqual(set(multi["results"]),
                         {"running_head", "chapter_boundary"})
        self.assertEqual(multi["results"]["chapter_boundary"]["body_start"], 4)
        # 未知 check / 空 checks / 参数与 check 不匹配都要拒绝
        for params in ({"checks": ["nope"]}, {"checks": []},
                       {"checks": ["running_head"], "formats": ["epub"]},
                       {"checks": ["quote"], "count": 5}):
            with self.subTest(params=params):
                bad = self.call("readability_scan", params)
                self.assertFalse(bad["ok"], bad)

    def test_describe_contract_complete(self):
        for name in EXPECTED_TOOLS:
            spec = get_tool(name)
            payload = spec.describe()
            self.assertEqual(payload["name"], name)
            for param_name, meta in payload["params"].items():
                self.assertIn("type", meta, (name, param_name))
                self.assertIn("desc", meta, (name, param_name))
            self.assertGreaterEqual(len(payload["returns"]), 3, name)

    def test_all_checks_dispatch(self):
        # 注册表/文档同步：16 项 check 都能一次跑通（多 check 返回 results 分组）
        from bca.scan_tools import _READABILITY_CHECKS
        self.assertEqual(len(_READABILITY_CHECKS), 16)
        result = self.call("readability_scan", {"checks": list(_READABILITY_CHECKS)})
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(set(result["results"]), set(_READABILITY_CHECKS))
        for check, payload in result["results"].items():
            self.assertIn("note", payload, check)
            if check != "readability_sample":  # sample 契约是 pages/summary，不是候选列表
                self.assertIn("candidates", payload, check)

    def test_unknown_param_is_readable_error(self):
        result = self.call("readability_scan", {"checks": ["running_head"], "bogus": 1})
        self.assertFalse(result["ok"])
        self.assertIn("未知参数", result["error"])
        self.assertIn("bogus", result["error"])

    def test_bad_param_type_is_readable_error(self):
        result = self.call("readability_scan", {"checks": ["readability_sample"], "count": "20"})
        self.assertFalse(result["ok"])
        self.assertIn("count", result["error"])
        result = self.call("readability_scan", {"checks": ["quote"], "formats": "epub"})
        self.assertFalse(result["ok"])
        self.assertIn("formats", result["error"])


# ---------------------------------------------------------------------------
# 2. running_head_scan
# ---------------------------------------------------------------------------

class TestRunningHeadScan(ScanFixtureBase):

    def setUp(self):
        self.result = self.call("readability_scan", {"checks": ["running_head"], })

    def test_ok_and_counts(self):
        self.assertTrue(self.result["ok"], self.result.get("error"))
        self.assertEqual(self.result["counts"].get("header_leak"), 1)
        self.assertEqual(self.result["counts"].get("page_number_leak"), 1)
        self.assertEqual(self.result["counts"].get("repeated_header_text"), 1)
        self.assertEqual(self.result["total"], 3)
        self.assertFalse(self.result["truncated"])

    def test_header_leak_high_confidence_with_evidence(self):
        hits = [item for item in self.result["candidates"]
                if item["check"] == "header_leak"]
        self.assertEqual(len(hits), 1)
        hit = hits[0]
        self.assertEqual(hit["page"], 4)
        self.assertEqual(hit["block_id"], 10)
        self.assertEqual(hit["confidence"], "high")
        self.assertEqual(hit["stage1_type"], "header")
        self.assertIn("RUNNING HEAD X", hit["snippet"])
        self.assertEqual(hit["stage1_text"], "RUNNING HEAD X")
        self.assertIn("reason", hit)

    def test_page_number_leak_high_confidence(self):
        hits = [item for item in self.result["candidates"]
                if item["check"] == "page_number_leak"]
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["page"], 4)
        self.assertEqual(hits[0]["block_id"], 11)
        self.assertEqual(hits[0]["snippet"], "42")

    def test_multipage_top_repeat_medium(self):
        hits = [item for item in self.result["candidates"]
                if item["check"] == "repeated_header_text"]
        self.assertEqual(len(hits), 1)
        hit = hits[0]
        self.assertEqual(hit["confidence"], "medium")
        self.assertEqual(hit["snippet"], "RUNNING HEAD Y")
        self.assertEqual(hit["pages"], [4, 5, 6])
        self.assertEqual(hit["occurrences"], 3)

    def test_title_blocks_not_reported_as_running_head(self):
        ids = {item["block_id"] for item in self.result["candidates"]}
        self.assertNotIn(3, ids)   # Introduction 标题块
        self.assertNotIn(5, ids)   # one 章节标题块
        for item in self.result["candidates"]:
            self.assertNotEqual(item["type"], "title")

    def test_max_candidates_cap_and_total(self):
        result = self.call("readability_scan", {"checks": ["running_head"], "max_candidates": 1})
        self.assertTrue(result["ok"])
        self.assertEqual(len(result["candidates"]), 1)
        self.assertGreater(result["total"], 1)
        self.assertTrue(result["truncated"])
        self.assertEqual(result["counts"]["header_leak"], 1)  # counts 仍是全量

    def test_scope_fields(self):
        scope = self.result["scope"]
        self.assertEqual(scope["book"], "scan-book")
        self.assertEqual(scope["popo_blocks"], len(POPO_BLOCKS))
        self.assertEqual(scope["stage1_header_blocks"], 6)
        self.assertTrue(Path(scope["stage1_content_list"]).is_file())

    def test_missing_stage1_is_soft_failure(self):
        result = self.call("readability_scan", {"checks": ["running_head"], }, self.no_stage1_ctx)
        self.assertFalse(result["ok"])
        self.assertIn("Stage1", result["error"])


# ---------------------------------------------------------------------------
# 3. chapter_boundary_audit
# ---------------------------------------------------------------------------

class TestChapterBoundaryAudit(ScanFixtureBase):

    def setUp(self):
        self.result = self.call("readability_scan", {"checks": ["chapter_boundary"], })

    def test_body_range(self):
        self.assertTrue(self.result["ok"], self.result.get("error"))
        self.assertEqual(self.result["body_start"], 4)
        self.assertEqual(self.result["body_end"], 5)
        self.assertEqual(self.result["total_pages"], 6)

    def test_front_matter_swallow_candidate(self):
        hits = [item for item in self.result["candidates"]
                if item["check"] == "front_matter_swallow"]
        self.assertEqual(len(hits), 1)
        hit = hits[0]
        self.assertEqual(hit["front_matter_index"], 1)
        self.assertEqual(hit["label"], "Introduction: A Note")
        self.assertEqual(hit["page_start"], 2)
        self.assertEqual(hit["page_end"], 3)
        self.assertEqual(hit["title_page"], 3)
        self.assertEqual(hit["title_block_id"], 5)
        self.assertEqual(hit["title_text"], "one 1 JANUARY 2020")
        self.assertEqual(hit["matched_toc"]["text"], "one 1 JANUARY 2020")
        self.assertIn("吞章", hit["evidence"])

    def test_toc_title_before_body_candidate(self):
        hits = [item for item in self.result["candidates"]
                if item["check"] == "toc_title_before_body"]
        self.assertEqual(len(hits), 1)
        hit = hits[0]
        self.assertEqual(hit["title_page"], 1)
        self.assertEqual(hit["title_block_id"], 1)
        self.assertEqual(hit["matched_toc"]["text"], "Prologue: Before")
        self.assertEqual(hit["matched_toc"]["page"], 2)

    def test_matter_own_title_not_flagged(self):
        # Appendix 后页条目自己的标题（p6）不是吞章；Introduction 自己的标题（p2）也不是
        for item in self.result["candidates"]:
            self.assertNotIn(item["title_block_id"], (3, 21))

    def test_counts_and_total(self):
        self.assertEqual(self.result["counts"].get("front_matter_swallow"), 1)
        self.assertEqual(self.result["counts"].get("toc_title_before_body"), 1)
        self.assertEqual(self.result["total"], 2)
        self.assertFalse(self.result["truncated"])

    def test_max_candidates_cap(self):
        result = self.call("readability_scan", {"checks": ["chapter_boundary"], "max_candidates": 1})
        self.assertEqual(len(result["candidates"]), 1)
        self.assertTrue(result["truncated"])
        self.assertEqual(result["total"], 2)

    def test_missing_structure_is_error(self):
        result = self.call("readability_scan", {"checks": ["chapter_boundary"], }, self.empty_ctx)
        self.assertFalse(result["ok"])
        self.assertIn("structure", result["error"])


# ---------------------------------------------------------------------------
# 4. note_block_scan
# ---------------------------------------------------------------------------

class TestNoteBlockScan(ScanFixtureBase):

    def setUp(self):
        self.result = self.call("readability_scan", {"checks": ["note_block"], })

    def test_text_note_run_candidate(self):
        self.assertTrue(self.result["ok"], self.result.get("error"))
        self.assertEqual(len(self.result["candidates"]), 1)
        hit = self.result["candidates"][0]
        self.assertEqual(hit["check"], "note_block_run")
        self.assertEqual(hit["page"], 3)
        self.assertEqual(hit["block_ids"], [6, 7, 8, 9])
        self.assertEqual(hit["ids_total"], 4)
        self.assertEqual(hit["marker_range"], [1, 4])
        self.assertEqual(hit["type"], "text")
        self.assertEqual(hit["confidence"], "high")
        self.assertTrue(hit["is_front_matter"])
        self.assertFalse(hit["is_back_matter"])
        self.assertEqual(hit["scope"], "front_matter")
        self.assertIn("Introduction", hit["matter_label"])

    def test_page_footnote_run_is_info(self):
        self.assertEqual(len(self.result["infos"]), 1)
        hit = self.result["infos"][0]
        self.assertEqual(hit["check"], "page_footnote_run")
        self.assertEqual(hit["page"], 5)
        self.assertEqual(hit["block_ids"], [17, 18, 19])
        self.assertEqual(hit["type"], "page_footnote")

    def test_non_consecutive_numbers_not_reported(self):
        # p6 的 5./7. 编号不连续，不能报
        for entry in self.result["candidates"] + self.result["infos"]:
            self.assertNotIn(23, entry["block_ids"])
            self.assertNotIn(24, entry["block_ids"])

    def test_counts_and_scope(self):
        self.assertEqual(self.result["counts"].get("note_block_run"), 1)
        self.assertEqual(self.result["counts"].get("page_footnote_run"), 1)
        self.assertEqual(self.result["total"], 2)
        self.assertEqual(self.result["scope"]["book"], "scan-book")

    def test_max_candidates_cap(self):
        result = self.call("readability_scan", {"checks": ["note_block"], "max_candidates": 1})
        self.assertEqual(len(result["candidates"]), 1)
        self.assertTrue(result["truncated"])

    def test_missing_structure_is_error(self):
        result = self.call("readability_scan", {"checks": ["note_block"], }, self.empty_ctx)
        self.assertFalse(result["ok"])
        self.assertIn("structure", result["error"])


class SourceTextNoteRoleTest(ScanFixtureBase):
    def _role_context(self, with_stage1=True):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        work = root / 'role-book'
        work.mkdir(parents=True)
        structure = {'metadata': {'language': 'zh'}, 'front_matter': [
            {'type': 'cover', 'label': '封面', 'page_start': 1, 'page_end': 1, 'keep': True}],
            'back_matter': [{'type': 'appendix', 'label': '后页', 'page_start': 4,
                             'page_end': 4, 'keep': True}], 'toc_entries': []}
        (work / 'structure.json').write_text(json.dumps(structure, ensure_ascii=False), encoding='utf-8')
        blocks = [
            {'id': 10, 'page': 2, 'type': 'page_footnote', 'source_label': 'text',
             'source_id': 'role-book:0', 'content': '（1）正文列举，不是注文。',
             'bbox': [0.112, 0.256, 0.907, 0.382]},
            {'id': 11, 'page': 2, 'type': 'page_footnote', 'source_label': 'page_footnote',
             'source_id': 'role-book:1', 'content': '① 真正的页脚注。',
             'bbox': [0.112, 0.90, 0.907, 0.95]},
            {'id': 12, 'page': 2, 'type': 'page_footnote', 'source_label': 'text',
             'source_id': 'role-book:2', 'content': '（2）文字已被改动，不能冒充原块。',
             'bbox': [0.112, 0.40, 0.907, 0.48]},
            {'id': 13, 'page': 1, 'type': 'page_footnote', 'source_label': 'text',
             'source_id': 'role-book:3', 'content': '（1）前后页角色仍需另行复核。',
             'bbox': [0.112, 0.40, 0.907, 0.48]},
        ]
        (work / 'popo_blocks.json').write_text(json.dumps(blocks, ensure_ascii=False), encoding='utf-8')
        if with_stage1:
            (work / 'mineru').mkdir()
            raw = [
                {'page_idx': 1, 'type': 'text', 'text': '（1）正文列举，不是注文。',
                 'bbox': [112, 256, 907, 382]},
                {'page_idx': 1, 'type': 'page_footnote', 'text': '① 真正的页脚注。',
                 'bbox': [112, 900, 907, 950]},
                {'page_idx': 1, 'type': 'text', 'text': '（2）原始文字不同。',
                 'bbox': [112, 400, 907, 480]},
                {'page_idx': 0, 'type': 'text', 'text': '（1）前后页角色仍需另行复核。',
                 'bbox': [112, 400, 907, 480]},
            ]
            (work / 'mineru/role-book_content_list.json').write_text(
                json.dumps(raw, ensure_ascii=False), encoding='utf-8')
        return BcaContext(work, pdf_path=self.pdf_path)

    def test_exact_raw_text_note_role_candidate(self):
        ctx = self._role_context()
        result = self.call('readability_scan', {'checks': ['note_block']}, ctx=ctx)
        hits = [row for row in result['candidates'] if row['check'] == 'source_text_note_role_review']
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]['block_id'], 10)
        self.assertEqual(hits[0]['page'], 2)
        self.assertEqual(hits[0]['source_id'], 'role-book:0')
        self.assertEqual(hits[0]['stage1_index'], 0)
        self.assertEqual(hits[0]['stage1_type'], 'text')
        self.assertEqual(hits[0]['confidence'], 'medium')
        self.assertIn('page_image', hits[0]['required_evidence'])
        self.assertEqual(result['counts']['source_text_note_role_review'], 1)

    def test_true_note_text_mismatch_and_front_matter_do_not_get_candidate(self):
        result = self.call('readability_scan', {'checks': ['note_block']}, ctx=self._role_context())
        hits = [row for row in result['candidates'] if row['check'] == 'source_text_note_role_review']
        self.assertNotIn(11, [row['block_id'] for row in hits])
        self.assertNotIn(12, [row['block_id'] for row in hits])
        self.assertNotIn(13, [row['block_id'] for row in hits])

    def test_note_role_scan_does_not_write_and_missing_stage1_is_no_clearance(self):
        ctx = self._role_context()
        before = ctx.popo_blocks_path.read_bytes()
        result = self.call('readability_scan', {'checks': ['note_block']}, ctx=ctx)
        self.assertTrue(result['ok'])
        self.assertEqual(ctx.popo_blocks_path.read_bytes(), before)
        missing = self.call('readability_scan', {'checks': ['note_block']},
                            ctx=self._role_context(with_stage1=False))
        self.assertTrue(missing['ok'])
        self.assertFalse(any(row['check'] == 'source_text_note_role_review'
                             for row in missing['candidates']))
        self.assertIn('不能', missing['note'])


# ---------------------------------------------------------------------------
# 5. quote_scan
# ---------------------------------------------------------------------------

class TestQuoteScan(ScanFixtureBase):

    def test_epub_same_side_curly_is_candidate(self):
        result = self.call("readability_scan", {"checks": ["quote"], "formats": ["epub"]})
        self.assertTrue(result["ok"], result.get("error"))
        hits = [item for item in result["candidates"]
                if item["check"] == "same_side_quote"]
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["format"], "epub")
        self.assertIn("Wrong side", hits[0]["snippet"])
        self.assertIsNotNone(hits[0]["line"])

    def test_epub_straight_curly_mix_is_info_only(self):
        result = self.call("readability_scan", {"checks": ["quote"], "formats": ["epub"]})
        infos = [item for item in result["infos"]
                 if item["check"] == "straight_curly_mixed"]
        self.assertEqual(len(infos), 1)
        self.assertEqual(infos[0]["format"], "epub")
        candidates = [item for item in result["candidates"]
                      if item["check"] == "straight_curly_mixed"]
        self.assertEqual(candidates, [], "EPUB 直/弯混用按 DoD 只报 info")

    def test_tex_bare_ascii_dquote_with_line_number(self):
        result = self.call("readability_scan", {"checks": ["quote"], "formats": ["tex"]})
        hits = [item for item in result["candidates"]
                if item["check"] == "bare_ascii_dquote"]
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["format"], "tex")
        self.assertEqual(hits[0]["line"], 4)
        self.assertIn("plain ASCII", hits[0]["snippet"])
        self.assertEqual(result["counts"]["bare_ascii_dquote"], 1)

    def test_md_clean_file_no_findings(self):
        result = self.call("readability_scan", {"checks": ["quote"], "formats": ["md"]})
        self.assertEqual(result["candidates"], [])
        self.assertEqual(result["infos"], [])
        self.assertEqual(result["counts"]["same_side_quote"], 0)
        self.assertEqual(result["counts"]["bare_ascii_dquote"], 0)

    def test_clean_book_no_findings(self):
        result = self.call("readability_scan", {"checks": ["quote"], }, self.clean_ctx)
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(result["candidates"], [])
        self.assertEqual(result["infos"], [])
        self.assertEqual(result["counts"]["straight_curly_mixed"], 0)

    def test_pdf_same_side_first_screen(self):
        result = self.call("readability_scan", {"checks": ["quote"], "formats": [], "pdf_path": str(self.pdf_path)})
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(result["scanned"]["pdf"]["pages"], 6)
        hits = [item for item in result["candidates"]
                if item["check"] == "same_side_quote"]
        self.assertGreaterEqual(len(hits), 1)
        first = hits[0]
        self.assertEqual(first["format"], "pdf")
        self.assertEqual(first["page"], 1)
        self.assertEqual(first["line"], 1)
        self.assertIn("Same side", first["snippet"])

    def test_pdf_curly_imbalance(self):
        result = self.call("readability_scan", {"checks": ["quote"], "formats": [], "pdf_path": str(self.pdf_path)})
        hits = [item for item in result["candidates"]
                if item["check"] == "curly_imbalance" and item["format"] == "pdf"]
        self.assertEqual(len(hits), 1)
        self.assertIn("U+201D", hits[0]["detail"])

    def test_empty_formats_list_is_error(self):
        result = self.call("readability_scan", {"checks": ["quote"], "formats": []})
        self.assertFalse(result["ok"])
        self.assertIn("formats", result["error"])

    def test_unknown_format_is_error(self):
        result = self.call("readability_scan", {"checks": ["quote"], "formats": ["docx"]})
        self.assertFalse(result["ok"])
        self.assertIn("未知格式", result["error"])

    def test_missing_artifacts_are_error(self):
        result = self.call("readability_scan", {"checks": ["quote"], }, self.empty_ctx)
        self.assertFalse(result["ok"])
        self.assertIn("没有可巡检的产物", result["error"])

    def test_missing_pdf_path_is_error(self):
        result = self.call("readability_scan", {"checks": ["quote"], "formats": ["epub"],
                                          "pdf_path": "no/such/file.pdf"})
        self.assertFalse(result["ok"])
        self.assertIn("文件不存在", result["error"])


# ---------------------------------------------------------------------------
# 6. readability_sample
# ---------------------------------------------------------------------------

class TestReadabilitySample(ScanFixtureBase):

    def test_explicit_pages_digest_and_flags(self):
        result = self.call("readability_scan", {"checks": ["readability_sample"], "pages": [3, 4, 5]})
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(result["sample"]["source"], "explicit")
        self.assertEqual([page["page"] for page in result["pages"]], [3, 4, 5])
        by_page = {page["page"]: page for page in result["pages"]}
        self.assertIn("boundary", by_page[3]["flags"])
        self.assertIn("note_marker", by_page[3]["flags"])
        self.assertIn("running_head_like", by_page[4]["flags"])
        self.assertIn("page_number_like", by_page[4]["flags"])
        self.assertIn("dup_title", by_page[3]["flags"])
        self.assertEqual(by_page[3]["title_blocks"][0]["block_id"], 5)
        self.assertTrue(by_page[4]["first_body"])

    def test_suspicious_summary(self):
        result = self.call("readability_scan", {"checks": ["readability_sample"], "pages": [3, 4, 5]})
        summary = result["summary"]
        self.assertEqual(summary["suspicious_total"], 3)
        self.assertGreater(summary["flag_counts"].get("running_head_like", 0), 0)
        self.assertGreater(summary["flag_counts"].get("boundary", 0), 0)

    def test_clean_page_has_no_flags(self):
        result = self.call("readability_scan", {"checks": ["readability_sample"], "pages": [2]})
        self.assertEqual(result["pages"][0]["flags"], [])
        self.assertEqual(result["summary"]["suspicious_total"], 0)

    def test_toc_listing_is_not_dup_title(self):
        # 目录页（p2）上的同名条目是正常目录文本，只有正文标题（p4）一处不算重复
        result = self.call("readability_scan", {"checks": ["readability_sample"], "pages": [4]}, self.toc_ctx)
        self.assertTrue(result["ok"], result.get("error"))
        self.assertNotIn("dup_title", result["pages"][0]["flags"])

    def test_default_title_boundary_sampling(self):
        result = self.call("readability_scan", {"checks": ["readability_sample"], })
        self.assertEqual(result["sample"]["source"], "title_boundary")
        self.assertLessEqual(len(result["pages"]), 20)
        pages = [page["page"] for page in result["pages"]]
        self.assertEqual(pages, sorted(pages))
        self.assertIn(3, pages)  # Introduction 内那个被吞的章节标题页在抽样里

    def test_count_limits_sample(self):
        result = self.call("readability_scan", {"checks": ["readability_sample"], "count": 2})
        self.assertLessEqual(len(result["pages"]), 2)

    def test_page_range_sampling(self):
        result = self.call("readability_scan", {"checks": ["readability_sample"], "page_start": 4, "page_end": 5, "count": 10})
        self.assertEqual(result["sample"]["source"], "page_range")
        self.assertEqual([page["page"] for page in result["pages"]], [4, 5])

    def test_pages_and_page_range_are_mutually_exclusive(self):
        result = self.call("readability_scan", {"checks": ["readability_sample"], "pages": [3], "page_start": 4})
        self.assertFalse(result["ok"])
        self.assertIn("不能同时给", result["error"])

    def test_empty_pages_is_error(self):
        result = self.call("readability_scan", {"checks": ["readability_sample"], "pages": []})
        self.assertFalse(result["ok"])
        self.assertIn("pages", result["error"])

    def test_page_start_beyond_total_is_error(self):
        result = self.call("readability_scan", {"checks": ["readability_sample"], "page_start": 99})
        self.assertFalse(result["ok"])
        self.assertIn("越界", result["error"])

    def test_without_stage1_still_works(self):
        result = self.call("readability_scan", {"checks": ["readability_sample"], "pages": [3, 4]},
                           self.no_stage1_ctx)
        self.assertTrue(result["ok"], result.get("error"))
        by_page = {page["page"]: page for page in result["pages"]}
        self.assertIn("note_marker", by_page[3]["flags"])
        self.assertIn("running_head_like", by_page[4]["flags"])

    def test_output_is_small(self):
        result = self.call("readability_scan", {"checks": ["readability_sample"], })
        self.assertLess(len(json.dumps(result, ensure_ascii=False)), 12000)


# ---------------------------------------------------------------------------
# 7. 只读纪律
# ---------------------------------------------------------------------------

class TestReadOnlyDiscipline(ScanFixtureBase):

    def test_scan_tools_do_not_touch_products(self):
        targets = [
            self.book_dir / "structure.json",
            self.book_dir / "popo_blocks.json",
            self.book_dir / "epub" / "scan-book.epub",
            self.book_dir / "tex" / "scan-book.tex",
        ]
        before = {str(path): sha256_of(path) for path in targets}
        self.call("readability_scan", {"checks": ["running_head"], })
        self.call("readability_scan", {"checks": ["chapter_boundary"], })
        self.call("readability_scan", {"checks": ["note_block"], })
        self.call("readability_scan", {"checks": ["quote"], })
        self.call("readability_scan", {"checks": ["readability_sample"], })
        after = {str(path): sha256_of(path) for path in targets}
        self.assertEqual(before, after)


# ---------------------------------------------------------------------------
# 8. 集成：冻结基线 defend（第三场验收态，只读）
# ---------------------------------------------------------------------------

def _baseline_available():
    return (LIVE003 / "structure.json").is_file() and \
        (LIVE003 / "popo_blocks.json").is_file()


class StructuralBodyChecksTest(unittest.TestCase):
    """2026-10-31 开发者验收发现的三类正文结构问题：检测函数 + 注册契约。"""

    def test_standalone_section_number(self):
        from bca.scan_tools import _standalone_section_number
        for text in ("四", "【四】", "（二）", "[12]", "１２"):
            self.assertTrue(_standalone_section_number(text), text)
        for text in ("四、危机化解", "第四章", "十四岁的我", "（四）从危机化解"):
            self.assertFalse(_standalone_section_number(text), text)

    def test_paragraph_continuation(self):
        from bca.scan_tools import _paragraph_continuation
        self.assertEqual(_paragraph_continuation("彼は言った、"), "、")
        self.assertEqual(_paragraph_continuation("「そうでしょう。"), "unclosed_quote")
        self.assertIsNone(_paragraph_continuation("彼は言った。"))
        self.assertIsNone(_paragraph_continuation("「そうでしょう。」"))

    def test_quote_imbalance(self):
        from bca.scan_tools import _quote_imbalance
        self.assertEqual(_quote_imbalance("「そうでしょう。」"), [])
        self.assertTrue(_quote_imbalance("「そうでしょう。"))
        self.assertTrue(_quote_imbalance("そうでしょう。」"))

    def test_new_checks_registered(self):
        from bca.scan_tools import (
            _CHECK_IMPLS, _CHECK_PARAMS, _READABILITY_CHECKS)
        expected = ("section_number_body", "paragraph_continuation", "quote_pair",
                    "heading_coverage", "latex_glyph", "cover_guard", "jp_proofread")
        for name in expected:
            self.assertIn(name, _READABILITY_CHECKS)
            self.assertIn(name, _CHECK_IMPLS)
            self.assertIn(name, _CHECK_PARAMS)
        self.assertEqual(len(_READABILITY_CHECKS), 16)
        # 新 check 的参数按契约注册（其余参数拒绝由 readability_scan 统一处理）
        self.assertEqual(tuple(_CHECK_PARAMS["heading_coverage"]),
                         ("max_candidates", "page_tolerance"))
        self.assertEqual(tuple(_CHECK_PARAMS["latex_glyph"]),
                         ("max_candidates", "include_text_formats"))
        self.assertEqual(tuple(_CHECK_PARAMS["cover_guard"]), ("max_candidates",))
        self.assertEqual(tuple(_CHECK_PARAMS["jp_proofread"]), ("max_candidates",))


class ImageTextOverlapTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.work = self.root / "book"
        (self.work / "assets").mkdir(parents=True)
        (self.work / "assets/crop.png").write_bytes(b"\x89PNG\r\n")
        write_json(self.work / "structure.json", {
            "engine": "hybrid", "metadata": {"title": "测试书", "language": "zh"},
            "front_matter": [], "back_matter": [], "noise_ranges": [],
        })
        self.text = _block(7, 2, "text", "定价：158.00元",
                           [0.75, 0.944, 0.9, 0.964])
        self.text["source_id"] = "book:7"
        self.image = _block(99, 2, "image", None,
                            [0.55, 0.8, 0.96, 0.975], source="bca_insert_image")
        self.image.update(source_id="book:bca_insert_image:p2:i0",
                          asset="assets/crop.png")
        self._scan([self.text, self.image])

    def tearDown(self):
        self.tmp.cleanup()

    def _scan(self, blocks, **params):
        write_json(self.work / "popo_blocks.json", blocks)
        self.ctx = BcaContext(self.work, run_dir=self.root / "run")
        return self.call("readability_scan", dict(params, checks=["image_text_overlap"]))

    def call(self, name, params):
        return call_tool(name, params, self.ctx)

    def test_new_synthetic_crop_covering_short_existing_text_is_pending(self):
        before = ((self.work / "popo_blocks.json").read_bytes(),
                  (self.work / "structure.json").read_bytes(),
                  (self.work / "assets/crop.png").read_bytes())
        result = self._scan([self.text, self.image])
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["total"], 1, result)
        self.assertEqual(result["counts"], {"synthetic_image_text_overlap": 1})
        item = result["candidates"][0]
        self.assertEqual(item["kind"], "synthetic_image_text_overlap")
        self.assertEqual(item["status"], "pending_evidence")
        self.assertEqual((item["block_id"], item["image_id"], item["page"]), (7, 99, 2))
        self.assertEqual(item["image_source_id"], "book:bca_insert_image:p2:i0")
        self.assertEqual(item["asset"], "assets/crop.png")
        self.assertEqual(item["overlap"], 1.0)
        self.assertEqual(item["bbox"], [0.75, 0.944, 0.9, 0.964])
        self.assertEqual(item["image_bbox"], [0.55, 0.8, 0.96, 0.975])
        self.assertEqual(before, ((self.work / "popo_blocks.json").read_bytes(),
                                  (self.work / "structure.json").read_bytes(),
                                  (self.work / "assets/crop.png").read_bytes()))

    def test_nonoverlap_original_images_and_invalid_evidence_stay_silent(self):
        variants = {
            "nonoverlap": dict(self.image, bbox=[0.1, 0.1, 0.4, 0.4]),
            "original_image": dict(self.image, source_label="image"),
            "wrong_source_book": dict(self.image, source_id="other:bca_insert_image:p2:i0"),
            "missing_asset": dict(self.image, asset="assets/missing.png"),
            "invalid_image_bbox": dict(self.image, bbox=None),
            "invalid_text_bbox": dict(self.image),
            "running_header": dict(self.image),
        }
        for name, image in variants.items():
            with self.subTest(name=name):
                text = dict(self.text)
                if name == "invalid_text_bbox":
                    text["bbox"] = None
                elif name == "running_header":
                    text["source_label"] = "header"
                result = self._scan([text, image])
                self.assertTrue(result["ok"], result)
                self.assertEqual(result["total"], 0, result)
        self._scan([self.text, self.image])
        (self.work / "popo_blocks.json").unlink()
        self.ctx = BcaContext(self.work, run_dir=self.root / "run")
        missing = self.call("readability_scan", {"checks": ["image_text_overlap"]})
        self.assertTrue(missing["ok"], missing)
        self.assertEqual(missing["total"], 0)
        self.assertIn("不可读", missing["note"])

    def test_overlap_cap_and_original_pseudo_short_text_exclusion(self):
        texts = [dict(self.text, id=index, content=f"独立短行 {index}",
                      bbox=[0.6, 0.82 + index * 0.01, 0.7, 0.83 + index * 0.01])
                 for index in range(3)]
        result = self._scan(texts + [self.image], max_candidates=2)
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["total"], 3)
        self.assertEqual(len(result["candidates"]), 2)
        self.assertTrue(result["truncated"])
        pseudo = self.call("readability_scan", {
            "checks": ["pseudo_text"], "use_pdf_text": False})
        self.assertTrue(pseudo["ok"], pseudo)
        self.assertEqual(pseudo["total"], 0)


class TestDefendBaseline(unittest.TestCase):
    """第四场用户验收暴露的 4 类问题必须被新巡检工具抓到（基线缺失则 skip）。"""

    @classmethod
    def setUpClass(cls):
        if not _baseline_available():
            raise unittest.SkipTest("冻结基线不存在: {}".format(LIVE003))
        cls.ctx = BcaContext(LIVE003)

    def call(self, name, params=None):
        return call_tool(name, params or {}, self.ctx)

    # ---- running_head_scan ----

    def test_defend_running_head_hits_p25_p26_high(self):
        result = self.call("readability_scan", {"checks": ["running_head"], })
        self.assertTrue(result["ok"], result.get("error"))
        high = {(item["page"], item["block_id"]) for item in result["candidates"]
                if item["check"] == "header_leak"
                and item["confidence"] == "high"}
        self.assertIn((25, 165), high, "应报 p25 id165（SOCIETY MUST BE DEFENDED）")
        self.assertIn((26, 168), high, "应报 p26 id168（one 7 JANUARY 1976）")
        # 页眉/页码泄漏必须有量（defend 全书多章页眉都漏进正文）
        self.assertGreaterEqual(result["counts"].get("header_leak", 0), 19)

    def test_defend_running_head_has_page_number_leaks(self):
        result = self.call("readability_scan", {"checks": ["running_head"], })
        self.assertGreaterEqual(result["counts"].get("page_number_leak", 0), 2)

    def test_defend_running_head_no_title_noise(self):
        result = self.call("readability_scan", {"checks": ["running_head"], })
        for item in result["candidates"]:
            self.assertNotEqual(item["type"], "title")

    # ---- chapter_boundary_audit ----

    def test_defend_introduction_swallows_one(self):
        result = self.call("readability_scan", {"checks": ["chapter_boundary"], })
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(result["body_start"], 29)
        self.assertEqual(result["total_pages"], 333)
        hits = [item for item in result["candidates"]
                if item["check"] == "front_matter_swallow"]
        self.assertEqual(len(hits), 1)
        hit = hits[0]
        self.assertIn("Introduction", hit["label"])
        self.assertEqual(hit["page_end"], 28)
        self.assertEqual(hit["title_page"], 24)
        self.assertEqual(hit["title_block_id"], 157)
        self.assertEqual(hit["title_text"], "one 7 JANUARY 1976")
        self.assertEqual(hit["matched_toc"]["text"], "one 7 JANUARY 1976")

    # ---- note_block_scan ----

    def test_defend_p21_26_text_notes(self):
        result = self.call("readability_scan", {"checks": ["note_block"], })
        self.assertTrue(result["ok"], result.get("error"))
        hits = [item for item in result["candidates"]
                if item["check"] == "note_block_run" and item["page"] == 21]
        self.assertEqual(len(hits), 1)
        hit = hits[0]
        self.assertEqual(hit["block_ids"], list(range(130, 156)))
        self.assertEqual(hit["ids_total"], 26)
        self.assertEqual(hit["marker_range"], [1, 26])
        self.assertEqual(hit["type"], "text")
        self.assertTrue(hit["is_front_matter"])

    def test_defend_existing_page_footnotes_are_info(self):
        result = self.call("readability_scan", {"checks": ["note_block"], })
        self.assertGreaterEqual(len(result["infos"]), 1)
        for item in result["infos"]:
            self.assertEqual(item["check"], "page_footnote_run")
            self.assertEqual(item["type"], "page_footnote")

    # ---- quote_scan ----

    def test_defend_pdf_first_screen_same_side_quote(self):
        if not ACCEPT_PDF.is_file():
            self.skipTest("成品 PDF 不存在: {}".format(ACCEPT_PDF))
        result = self.call("readability_scan", {"checks": ["quote"], "pdf_path": str(ACCEPT_PDF)})
        self.assertTrue(result["ok"], result.get("error"))
        hits = [item for item in result["candidates"]
                if item["check"] == "same_side_quote" and item["format"] == "pdf"]
        self.assertGreaterEqual(len(hits), 1)
        self.assertEqual(hits[0]["page"], 1, "首屏（PDF 第 1 页）应有同侧引号")
        self.assertIn("Society Must Be Defended", hits[0]["snippet"])

    def test_defend_tex_bare_ascii_dquotes(self):
        result = self.call("readability_scan", {"checks": ["quote"], "formats": ["tex"]})
        self.assertTrue(result["ok"], result.get("error"))
        hits = [item for item in result["candidates"]
                if item["check"] == "bare_ascii_dquote"]
        self.assertGreaterEqual(len(hits), 1)
        self.assertGreaterEqual(result["counts"]["bare_ascii_dquote"], 100)
        first = hits[0]
        self.assertIsNotNone(first["line"])
        self.assertIn("Society Must Be Defended", first["snippet"])

    def test_defend_epub_straight_curly_mix_is_info(self):
        result = self.call("readability_scan", {"checks": ["quote"], "formats": ["epub"]})
        self.assertTrue(result["ok"], result.get("error"))
        infos = [item for item in result["infos"]
                 if item["check"] == "straight_curly_mixed"]
        self.assertEqual(len(infos), 1)
        self.assertEqual(infos[0]["format"], "epub")

    # ---- readability_sample ----

    def test_defend_p24_p26_suspicious(self):
        result = self.call("readability_scan", {"checks": ["readability_sample"], "pages": [24, 25, 26]})
        self.assertTrue(result["ok"], result.get("error"))
        by_page = {page["page"]: page for page in result["pages"]}
        self.assertIn("boundary", by_page[24]["flags"])
        self.assertIn("running_head_like", by_page[25]["flags"])
        self.assertIn("running_head_like", by_page[26]["flags"])
        suspicious = {item["page"] for item in result["summary"]["suspicious_pages"]}
        self.assertEqual(suspicious, {24, 25, 26})

    # ---- 只读 ----

    def test_defend_scan_does_not_touch_baseline(self):
        targets = [LIVE003 / "structure.json", LIVE003 / "popo_blocks.json"]
        epub_files = sorted((LIVE003 / "epub").glob("*.epub"))
        targets.extend(epub_files)
        before = {str(path): sha256_of(path) for path in targets}
        self.call("readability_scan", {"checks": ["running_head"], })
        self.call("readability_scan", {"checks": ["chapter_boundary"], })
        self.call("readability_scan", {"checks": ["note_block"], })
        self.call("readability_scan", {"checks": ["quote"], })
        self.call("readability_scan", {"checks": ["readability_sample"], "pages": [24, 25, 26]})
        # 阶段 A1 新增 4 项同样必须只读
        for check in ("heading_coverage", "latex_glyph", "cover_guard", "jp_proofread"):
            self.call("readability_scan", {"checks": [check]})
        after = {str(path): sha256_of(path) for path in targets}
        self.assertEqual(before, after)

    # ---- 口径对齐 ----

    def test_defend_body_range_parity_with_stage3_epub(self):
        try:
            import stage3_epub
        except Exception as exc:  # noqa: BLE001 —— 渲染层依赖缺失时跳过
            self.skipTest("stage3_epub 不可导入: {}".format(exc))
        structure = json.loads(
            (LIVE003 / "structure.json").read_text(encoding="utf-8"))
        popo = json.loads(
            (LIVE003 / "popo_blocks.json").read_text(encoding="utf-8"))
        total_pages = max(
            block.get("page") for block in popo
            if isinstance(block.get("page"), int))
        self.assertEqual(
            bca.scan_tools._body_range(structure, total_pages),
            stage3_epub._body_range(structure, total_pages))


class BookTitleRunningHeadTest(unittest.TestCase):
    """病例370：正文重复书名只给原页复核候选，不把合法title算入候选。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.work = self.root / "book"
        self.raw = []
        self.blocks = []

    def tearDown(self):
        self.tmp.cleanup()

    def _text(self, block_id, page, content):
        return {"id": block_id, "page": page, "type": "text", "content": content,
                "level": -1, "title_level": 2, "source_label": "text",
                "source_id": f"book:{block_id}", "bbox": [0.063, 0.04, 0.479, 0.065],
                "contd": -1, "image": -1}

    def _write_book(self, body_texts, title_type="title"):
        self.blocks = [
            {"id": 1, "page": 1, "type": title_type, "content": "The Innocent Anthropologist",
             "level": 1, "title_level": 1, "source_label": "text",
             "source_id": "book:1", "bbox": [0.063, 0.108, 0.479, 0.13]},
            self._text(2, 2, body_texts[0]), self._text(3, 3, body_texts[1]),
            self._text(4, 2, "Chapter Name"), self._text(5, 3, "Next Chapter"),
        ]
        self.raw = [
            {"type": "text", "text": block["content"], "text_level": 2,
             "page_idx": block["page"] - 1, "bbox": block["bbox"]}
            for block in self.blocks
        ]
        self.work.mkdir(parents=True, exist_ok=True)
        (self.work / "structure.json").write_text(json.dumps({
            "engine": "hybrid",
            "metadata": {"title": "The Innocent Anthropologist: Notes from a Mud Hut",
                         "language": "en"},
            "front_matter": [{"type": "title_page", "page_start": 1, "page_end": 1,
                              "keep": True}],
            "back_matter": [], "noise_ranges": [],
            "toc_entries": [{"text": "Chapter Name", "level": 1, "page": 2},
                            {"text": "Next Chapter", "level": 1, "page": 3}],
        }), encoding="utf-8")
        (self.work / "popo_blocks.json").write_text(json.dumps(self.blocks), encoding="utf-8")
        raw = self.work / "paddleocr" / "book_content_list.json"
        raw.parent.mkdir()
        raw.write_text(json.dumps(self.raw), encoding="utf-8")
        self.ctx = BcaContext(self.work, run_dir=self.root / "run")

    def _candidates(self):
        result = self.call("readability_scan", {"checks": ["running_head"]}, self.ctx)
        self.assertTrue(result["ok"], result.get("error"))
        return result["candidates"]

    def call(self, name, params, ctx=None):
        return call_tool(name, params, ctx)

    def test_two_body_pages_with_exact_book_title_are_review_candidates(self):
        self._write_book(["The Innocent Anthropologist", "The Innocent Anthropologist"])
        hits = [c for c in self._candidates() if c["check"] == "repeated_header_text"]
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["block_ids"], [2, 3])
        self.assertEqual(hits[0]["pages"], [2, 3])
        self.assertEqual(hits[0]["confidence"], "medium")
        self.assertNotIn(1, hits[0]["block_ids"])

    def test_two_unrelated_texts_do_not_get_relaxed_threshold(self):
        self._write_book(["Ordinary chapter label", "Ordinary chapter label"])
        self.assertEqual(self._candidates(), [])

    def test_actual_title_blocks_are_not_candidates(self):
        self._write_book(["The Innocent Anthropologist", "The Innocent Anthropologist"],
                         title_type="title")
        self.blocks[1]["type"] = "title"
        self.blocks[2]["type"] = "title"
        (self.work / "popo_blocks.json").write_text(json.dumps(self.blocks), encoding="utf-8")
        self.assertEqual(self._candidates(), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
