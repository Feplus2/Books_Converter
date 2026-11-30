#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_bca_pseudo_text.py —— readability_scan 新 check pseudo_text（生成失败伪文字检测）。

政策背景：docs/BCA-修复边界与责任分层.md §4.1（2026-11-01 用户批准）——图片内文字被
OCR 成正文 / 幻觉循环 / 乱码串允许"归档式删除 + 裁图兜底"；本 check 只做**只读检测**，
只报候选、失败方向=少报，删除必须由 BCA 用页图复核后走 popo_remove。

覆盖（SOP 检查项准入：正例 + 负例 + 边界 + 只读 + 契约 + 软失败）：
- 正例：image_overlap（图片区域内长文本）/ ngram_loop（n-gram 循环）/ char_run（同字符长串）/
  kana_noise（中文书里的假名噪声）/ mojibake（经典乱码组合）/
  ocr_assessment_text（三短语共现的 OCR 自评说明）/ bare_figure_placeholder（孤立[插图]占位）；
  占位候选要求原始text身份、同页无图块，medium置信度，只读且不自动删除；
- 负例：正常正文、合法短图注/摄影署名、图片区域内 ISBN 数字、数学串、短文本、
  正常日文书（metadata.language=ja 不误伤假名）；
- 边界：pages 页过滤、min_len、max_candidates cap（total 全量 + truncated）、
  无 PDF 软失败（ok=true）、popo_blocks 缺失软失败、未知参数拒绝；
- pdf_text_mismatch：给了真值 PDF 且该页有文字层时，图片区域内"文字层找不到"的块 → high；
  文字层能对上的块不报（少报）；use_pdf_text=false 可关闭；
- 契约：单 check 返回平铺旧契约、多 check 返回 results 分组、规范 check 名/参数注册；
- 只读断言：检测前后 structure/popo sha256 不变，书目录无新增文件。

运行：
  $env:PYTHONIOENCODING='utf-8'; .venv/Scripts/python.exe tests/test_bca_pseudo_text.py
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

import bca.scan_tools  # noqa: E402,F401  —— import 即通过 @tool 注册
from bca.context import BcaContext  # noqa: E402
from bca.registry import call_tool  # noqa: E402
from bca.scan_tools import (  # noqa: E402
    _CHECK_IMPLS,
    _CHECK_PARAMS,
    _READABILITY_CHECKS,
)

# ---------------------------------------------------------------------------
# 合成小书 fixture（tempfile，不碰真实书）
# ---------------------------------------------------------------------------

STRUCTURE_ZH = {
    "engine": "hybrid",
    "metadata": {"title": "伪文字检测合成书", "language": "zh"},
    "front_matter": [],
    "back_matter": [],
    "noise_ranges": [],
    "toc_entries": [],
    "toc_source": None,
    "popo_blocks_file": "popo_blocks.json",
}

STRUCTURE_JA = dict(STRUCTURE_ZH)
STRUCTURE_JA["metadata"] = {"title": "正常日文合成书", "language": "ja"}

#: 页 1：图片区域 [0, 0.2, 1, 0.45]（正文/图注在区域外，ISBN 在区域内）
PAGE1_IMAGE = [0.0, 0.2, 1.0, 0.45]
#: 图片区域内的长文本（>=60 字）：image_overlap 正例
LONG_IMAGE_TEXT = (
    "多快好省总路线，照得我们笑开颜，全体社具立大志，苦战三年不休。"
    "到那时大变，全社面像苏联，农业生产机械化，工厂林立象山，牛羊成群活，"
    "林遮日不见天，苹果结的查西瓜，棉花桃儿象。"
)
#: 合法摄影署名（短、无其它可疑信号）→ 即便在图片区域内也不报
LEGIT_CAPTION = "吉年 / 摄 《人民画报》提供"
#: 图片区域内的 ISBN 数字（短）→ 不报
LEGIT_ISBN = "9787512017825"
#: 正常正文
BODY_TEXT = "这是一个正常的正文段落，讲的是很普通的事情，没有重复字符，也没有乱码。"
#: 假名噪声（中文书里出现日文假名）
KANA_NOISE_TEXT = "調査  - 電気の効率の測定の結果の分析"
#: n-gram 循环
NGRAM_LOOP_TEXT = (
    "（一）在各地区和部门间，在各地区和部门间，在各地区和部门间，"
    "在各地区和部门间，在各地区和部门"
)
#: 同字符长串（片假名中点）
CHAR_RUN_TEXT = "・・・・・・"
#: 长同字符串
LONG_CHAR_RUN_TEXT = "啊啊啊啊啊啊啊啊啊啊"
#: 经典乱码组合
MOJIBAKE_TEXT = "锟斤拷锟斤拷这是正常的中文内容用于测试"
#: 数学串（不应报）
MATH_TEXT = "$5825\\times10^{-4}=480$"
#: 短文本（低于默认 min_len）
SHORT_TEXT = "短文本"
#: 正常日文正文（日文书不误伤）
JP_BODY = "これは日本語の正常な本文です。特に異常はありません。"
#: 正常英文长段落（拉丁字母唯一字符率天然低：低唯一字符率信号不得对英文生效）
EN_BODY = (
    "The genius of apartheid was convincing people who were the overwhelming "
    "majority to turn on each other. You separate people into groups and make "
    "them see that one group is better than the other, and let them fight it "
    "out. Apart hate is what it was, and it worked everywhere it was applied."
)


def _block(block_id, page, block_type, content, bbox, level=-1):
    return {
        "id": block_id,
        "page": page,
        "type": block_type,
        "content": content,
        "bbox": bbox,
        "level": level,
        "title_level": level if isinstance(level, int) and level > 0 else 0,
        "source_label": block_type,
        "image": -1,
    }


POPO_ZH = [
    _block(1, 1, "image", None, PAGE1_IMAGE),
    _block(2, 1, "text", LONG_IMAGE_TEXT, [0.1, 0.25, 0.9, 0.4]),
    _block(3, 1, "text", LEGIT_CAPTION, [0.0, 0.85, 0.3, 0.88]),
    _block(4, 1, "text", LEGIT_ISBN, [0.1, 0.28, 0.25, 0.33]),
    _block(5, 1, "text", BODY_TEXT, [0.1, 0.5, 0.9, 0.6]),
    _block(6, 2, "text", KANA_NOISE_TEXT, [0.3, 0.2, 0.4, 0.6]),
    _block(7, 2, "text", NGRAM_LOOP_TEXT, [0.1, 0.3, 0.9, 0.42]),
    _block(8, 2, "text", CHAR_RUN_TEXT, [0.07, 0.45, 0.13, 0.47]),
    _block(9, 2, "text", LONG_CHAR_RUN_TEXT, [0.1, 0.5, 0.9, 0.52]),
    _block(10, 2, "text", MOJIBAKE_TEXT, [0.1, 0.55, 0.9, 0.57]),
    _block(11, 2, "text", MATH_TEXT, [0.1, 0.6, 0.9, 0.62]),
    _block(12, 2, "text", SHORT_TEXT, [0.1, 0.65, 0.9, 0.67]),
]

POPO_JA = [
    _block(1, 1, "text", JP_BODY, [0.1, 0.2, 0.9, 0.4]),
]

POPO_EN = [
    _block(1, 1, "text", EN_BODY, [0.1, 0.2, 0.9, 0.4]),
]

STRUCTURE_EN_BOOK = dict(STRUCTURE_ZH)
STRUCTURE_EN_BOOK["metadata"] = {"title": "正常英文合成书", "language": "en"}

#: 页 2 的真值 PDF 文字层（只用于 pdf_text_mismatch 用例）
PDF_PAGE_TEXT = ("This page has a text layer with the real scanned source words "
                 "and more content for the mismatch test.")
#: 图片区域内、文字层里找不到的英文块（长文本 → image_overlap + pdf_text_mismatch）
PDF_MISS_TEXT = (
    "zzzz qqqq xxxx vvvv wwww uuuu tttt rrrr ssss oooo nnnn mmmm llll"
)
#: 图片区域内、文字层里能对上的英文块（不报 pdf_text_mismatch）
PDF_HIT_TEXT = ("This page has a text layer with the real scanned source words "
                "and more content for the mismatch test")

POPO_PDF = [
    _block(1, 1, "image", None, [0.0, 0.2, 1.0, 0.9]),
    _block(2, 1, "text", PDF_MISS_TEXT, [0.1, 0.25, 0.9, 0.35]),
    _block(3, 1, "text", PDF_HIT_TEXT, [0.1, 0.45, 0.9, 0.55]),
]

STRUCTURE_EN = dict(STRUCTURE_ZH)
STRUCTURE_EN["metadata"] = {"title": "pdf mismatch 合成书", "language": "en"}


def write_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")


def make_book(root, structure, popo, name="pseudo-book"):
    book = root / name
    book.mkdir(parents=True, exist_ok=True)
    write_json(book / "structure.json", structure)
    if popo is not None:
        write_json(book / "popo_blocks.json", popo)
    return book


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


def sha256_of(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def call_scan(ctx, **params):
    payload = {"checks": ["pseudo_text"]}
    payload.update(params)
    return call_tool("readability_scan", payload, ctx)


def _by_id(result):
    return {candidate["block_id"]: candidate for candidate in result["candidates"]}


class FacsimileTranscriptTest(unittest.TestCase):
    def _book(self, include_caption=True, include_popo_target=True):
        book = make_book(Path(self._tmp.name), STRUCTURE_ZH, POPO_ZH)
        target = _block(9, 1, "text", "漢 涿郡崔寔撰 金谿刷莫濤校 比立春日食生菜不過多取迎新之意",
                        [0.677, 0.528, 0.789, 0.856])
        target["source_id"] = "pseudo-book:4"
        write_json(book / "popo_blocks.json", [target] if include_popo_target else POPO_ZH)
        rows = [
            {"type": "text", "page_idx": 0, "bbox": [0.084, 0.072, 0.853, 0.159], "text": ""},
            {"type": "text", "page_idx": 0, "bbox": [0.084, 0.218, 0.858, 0.424], "text": "正文"},
            {"type": "text", "page_idx": 0, "bbox": [0.1, 0.5, 0.2, 0.6], "text": "另一段正文"},
            {"type": "text", "page_idx": 0, "bbox": [0.483, 0.528, 0.679, 0.858], "text": ""},
            {"type": "text", "page_idx": 0, "bbox": [0.677, 0.528, 0.789, 0.856],
             "text": target["content"]},
        ]
        if include_caption:
            rows.append({"type": "footer", "page_idx": 0,
                         "bbox": [0.267, 0.879, 0.444, 0.9], "text": "《四民月令》书页"})
        write_json(book / "paddleocr" / "pseudo-book_content_list.json", rows)
        return book

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()

    def test_blank_placeholder_caption_and_vertical_transcript_are_candidate(self):
        result = call_scan(BcaContext(self._book()))
        candidate = _by_id(result)[9]
        self.assertIn("facsimile_transcript", candidate["kinds"])
        self.assertEqual(candidate["confidence"], "high")
        evidence = candidate["evidence"]["signals"]["facsimile_transcript"]
        self.assertEqual(evidence["placeholder_index"], 3)
        self.assertEqual(evidence["caption_index"], 5)
        self.assertGreaterEqual(evidence["vertical_overlap"], 0.8)

    def test_transcript_must_be_on_placeholder_page(self):
        book = self._book()
        rows = json.loads((book / "paddleocr" / "pseudo-book_content_list.json").read_text(encoding="utf-8"))
        rows[4]["page_idx"] = 1
        write_json(book / "paddleocr" / "pseudo-book_content_list.json", rows)
        result = call_scan(BcaContext(book))
        self.assertFalse(any("facsimile_transcript" in candidate["kinds"]
                             for candidate in result["candidates"]))

    def test_transcript_content_must_match_popo(self):
        book = self._book()
        target = json.loads((book / "popo_blocks.json").read_text(encoding="utf-8"))[0]
        target["content"] = "这段文字不是 Stage 1 的转录内容"
        write_json(book / "popo_blocks.json", [target])
        result = call_scan(BcaContext(book))
        self.assertFalse(any("facsimile_transcript" in candidate["kinds"]
                             for candidate in result["candidates"]))

    def test_blank_header_without_vertical_transcript_is_not_candidate(self):
        book = self._book()
        rows = json.loads((book / "paddleocr" / "pseudo-book_content_list.json").read_text(encoding="utf-8"))
        write_json(book / "paddleocr" / "pseudo-book_content_list.json", rows[:2] + rows[4:])
        result = call_scan(BcaContext(book))
        self.assertFalse(any("facsimile_transcript" in candidate["kinds"]
                             for candidate in result["candidates"]))

    def test_missing_caption_or_popo_mapping_is_not_candidate(self):
        for include_caption, include_popo_target in ((False, True), (True, False)):
            with self.subTest(include_caption=include_caption,
                              include_popo_target=include_popo_target):
                result = call_scan(BcaContext(self._book(include_caption, include_popo_target)))
                self.assertFalse(any("facsimile_transcript" in candidate["kinds"]
                                     for candidate in result["candidates"]))


# ---------------------------------------------------------------------------
# 1. 正例 / 负例
# ---------------------------------------------------------------------------

class PseudoTextSignalsTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls._tmp.name)
        cls.book = make_book(cls.root, STRUCTURE_ZH, POPO_ZH)
        cls.ctx = BcaContext(cls.book)
        cls.result = call_scan(cls.ctx)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_ok_and_totals(self):
        self.assertTrue(self.result["ok"], self.result.get("error"))
        self.assertEqual(self.result["total"], 6)
        self.assertFalse(self.result["truncated"])
        self.assertEqual(self.result["counts"], {
            "image_overlap": 1,
            "kana_noise": 1,
            "ngram_loop": 1,
            "char_run": 2,
            "mojibake": 1,
        })

    def test_image_overlap_long_text_inside_image(self):
        hit = _by_id(self.result)[2]
        self.assertIn("image_overlap", hit["kinds"])
        self.assertEqual(hit["confidence"], "medium")
        self.assertAlmostEqual(hit["overlap"], 1.0, places=3)
        self.assertEqual(hit["image_ids"], [1])
        self.assertEqual(len(hit["bbox"]), 4)
        self.assertGreaterEqual(hit["len"], 60)
        self.assertIn("图片区域内", hit["detail"])
        self.assertEqual(hit["evidence"]["page"], 1)
        self.assertEqual(hit["evidence"]["block"]["id"], 2)

    def test_kana_noise_in_chinese_book(self):
        hit = _by_id(self.result)[6]
        self.assertEqual(hit["kinds"], ["kana_noise"])
        self.assertEqual(hit["confidence"], "high")
        self.assertEqual(hit["evidence"]["signals"]["kana_noise"]["kana_count"], 4)

    def test_ngram_loop(self):
        hit = _by_id(self.result)[7]
        self.assertIn("ngram_loop", hit["kinds"])
        self.assertEqual(hit["confidence"], "high")
        loop = hit["evidence"]["signals"]["ngram_loop"]
        self.assertGreaterEqual(loop["count"], 3)
        self.assertGreaterEqual(loop["coverage"], 0.5)
        self.assertIn("n-gram 循环", hit["detail"])

    def test_char_run(self):
        hit = _by_id(self.result)[8]
        self.assertIn("char_run", hit["kinds"])
        self.assertEqual(hit["evidence"]["signals"]["char_run"]["run_char"], "・")
        self.assertEqual(hit["evidence"]["signals"]["char_run"]["run_len"], 6)
        long_run = _by_id(self.result)[9]
        self.assertIn("char_run", long_run["kinds"])
        self.assertEqual(long_run["confidence"], "high")
        self.assertEqual(long_run["evidence"]["signals"]["char_run"]["run_len"], 10)

    def test_mojibake(self):
        hit = _by_id(self.result)[10]
        self.assertEqual(hit["kinds"], ["mojibake"])
        self.assertGreaterEqual(
            hit["evidence"]["signals"]["mojibake"]["mojibake_chars"], 2)

    def test_legit_short_image_content_not_reported(self):
        """合法短图注 / 图片区域内 ISBN 数字：image_overlap 不单独报（失败方向=少报）。"""
        ids = set(_by_id(self.result))
        self.assertNotIn(3, ids)   # 摄影署名
        self.assertNotIn(4, ids)   # ISBN
        self.assertNotIn(5, ids)   # 正常正文
        self.assertNotIn(11, ids)  # 数学串
        self.assertNotIn(12, ids)  # 短文本

    def test_candidate_schema(self):
        for candidate in self.result["candidates"]:
            for key in ("page", "block_id", "type", "bbox", "snippet", "len",
                        "kinds", "confidence", "overlap", "evidence"):
                self.assertIn(key, candidate)
            self.assertIn(candidate["confidence"], ("high", "medium", "low"))
            self.assertTrue(candidate["kinds"])
            self.assertIn("signals", candidate["evidence"])
            self.assertIn("language", candidate["evidence"])

    def test_scope(self):
        scope = self.result["scope"]
        self.assertEqual(scope["language"], "zh")
        self.assertEqual(scope["blocks_scanned"], 10)
        self.assertEqual(scope["image_blocks"], 1)
        self.assertIsNone(scope["pdf"])
        self.assertEqual(scope["pdf_text_pages"], 0)

    def test_note_mentions_kinds_and_policy(self):
        note = self.result["note"]
        for token in ("image_overlap", "ngram_loop", "char_run", "kana_noise",
                      "mojibake", "pdf_text_mismatch", "popo_remove"):
            self.assertIn(token, note)


class PseudoTextNoFalsePositiveTest(unittest.TestCase):
    """正常文献不误报：正常日文书（language=ja）不报假名信号。"""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.book = make_book(Path(cls._tmp.name), STRUCTURE_JA, POPO_JA,
                             name="jp-book")
        cls.result = call_scan(BcaContext(cls.book))

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_normal_japanese_book_not_reported(self):
        self.assertTrue(self.result["ok"], self.result.get("error"))
        self.assertEqual(self.result["total"], 0)
        self.assertEqual(self.result["candidates"], [])


class PseudoTextScriptAwareTest(unittest.TestCase):
    """文种回归：char_run 的低唯一字符率只对 CJK 生效（英文书不得整本误报）。"""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.book = make_book(Path(cls._tmp.name), STRUCTURE_EN_BOOK, POPO_EN,
                             name="en-book")
        cls.result = call_scan(BcaContext(cls.book))

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_english_long_paragraph_not_reported(self):
        self.assertTrue(self.result["ok"], self.result.get("error"))
        self.assertEqual(self.result["total"], 0)

    def test_char_run_helper_is_script_aware(self):
        from bca.scan_tools import _pseudo_char_run
        self.assertIsNone(_pseudo_char_run(EN_BODY))
        # 低唯一字符率只对 CJK 生效；拉丁语气拖长（Yeahhhhhh）不算乱码串
        self.assertIsNone(_pseudo_char_run('"Yeahhhhhh!"'))
        info = _pseudo_char_run("部门间部门间部门间部门间部门间部门间部门间")
        self.assertIsNotNone(info)
        self.assertIn("unique_ratio", info)

    def test_ngram_helper_ignores_normal_text(self):
        from bca.scan_tools import _pseudo_ngram_loop
        self.assertIsNone(_pseudo_ngram_loop(BODY_TEXT))
        self.assertIsNone(_pseudo_ngram_loop(EN_BODY))
        # 电话号共享前缀 / 目录点线：正常排版，不算 n-gram 循环
        self.assertIsNone(_pseudo_ngram_loop(
            "发行电话：（010）65210056 65210060 65210062 65210063"))
        self.assertIsNone(_pseudo_ngram_loop(
            "推荐序 ..... 001 自序 ..... 003 概念提示 ..... 013"))

    def test_kana_helper_skips_japanese_books(self):
        from bca.scan_tools import _pseudo_kana_noise
        self.assertIsNone(_pseudo_kana_noise(JP_BODY, "ja"))
        self.assertIsNotNone(_pseudo_kana_noise(JP_BODY, "zh"))
        # 书目里的日文书名多为片假名专名（无平假名）→ 不算日文乱码正文
        self.assertIsNone(_pseudo_kana_noise(
            "日本润滑学会. 润滑ハンドブック（改订版）. 东京：养贤堂，1987。", "zh"))

    def test_overlap_math(self):
        from bca.scan_tools import _pseudo_overlap
        self.assertAlmostEqual(
            _pseudo_overlap([0.2, 0.2, 0.4, 0.4], [0.0, 0.0, 1.0, 1.0]), 1.0)
        self.assertAlmostEqual(
            _pseudo_overlap([0.0, 0.0, 0.5, 0.5], [0.5, 0.5, 1.0, 1.0]), 0.0)
        self.assertAlmostEqual(
            _pseudo_overlap([0.0, 0.0, 1.0, 1.0], [0.0, 0.0, 0.5, 1.0]), 0.5)


# ---------------------------------------------------------------------------
# 2. 边界：pages / min_len / cap
# ---------------------------------------------------------------------------

class PseudoTextParamsTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.book = make_book(Path(cls._tmp.name), STRUCTURE_ZH, POPO_ZH)
        cls.ctx = BcaContext(cls.book)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_pages_filter(self):
        result = call_scan(self.ctx, pages=[1])
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(result["total"], 1)
        self.assertEqual(result["candidates"][0]["block_id"], 2)
        self.assertEqual(result["scope"]["pages"], 1)

    def test_min_len(self):
        result = call_scan(self.ctx, min_len=30)
        self.assertTrue(result["ok"], result.get("error"))
        ids = set(_by_id(result))
        self.assertEqual(ids, {2, 7})  # 长图片文本 + n-gram 循环
        self.assertEqual(result["scope"]["min_len"], 30)

    def test_max_candidates_cap_and_full_total(self):
        result = call_scan(self.ctx, max_candidates=2)
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(len(result["candidates"]), 2)
        self.assertEqual(result["total"], 6)
        self.assertTrue(result["truncated"])

    def test_unknown_param_rejected(self):
        result = call_tool("readability_scan",
                           {"checks": ["pseudo_text"], "count": 2}, self.ctx)
        self.assertFalse(result["ok"])
        self.assertIn("不接受参数", result["error"])


# ---------------------------------------------------------------------------
# 3. 软失败：无 PDF（默认）/ popo_blocks 缺失
# ---------------------------------------------------------------------------

class PseudoTextSoftFailureTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        root = Path(cls._tmp.name)
        cls.book = make_book(root, STRUCTURE_ZH, POPO_ZH)
        # 只有 structure、没有 popo_blocks.json
        cls.no_popo = make_book(root, STRUCTURE_ZH, None, name="no-popo-book")

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_no_pdf_is_soft_success(self):
        result = call_scan(BcaContext(self.book))
        self.assertTrue(result["ok"], result.get("error"))
        self.assertIn("未配置真值 PDF", result["note"])
        self.assertIn("pdf_text_mismatch", result["note"])

    def test_missing_popo_is_soft_failure(self):
        result = call_scan(BcaContext(self.no_popo))
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(result["total"], 0)
        self.assertIn("软失败", result["note"])


# ---------------------------------------------------------------------------
# 4. pdf_text_mismatch（给了真值 PDF 且页有文字层）
# ---------------------------------------------------------------------------

class PseudoTextPdfMismatchTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        root = Path(cls._tmp.name)
        cls.book = make_book(root, STRUCTURE_EN, POPO_PDF, name="pdf-book")
        cls.pdf_path = root / "source.pdf"
        make_pdf(cls.pdf_path, [PDF_PAGE_TEXT])
        cls.ctx = BcaContext(cls.book, pdf_path=cls.pdf_path)
        cls.result = call_scan(cls.ctx)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_text_layer_mismatch_is_high_confidence(self):
        self.assertTrue(self.result["ok"], self.result.get("error"))
        hit = _by_id(self.result)[2]
        self.assertIn("image_overlap", hit["kinds"])
        self.assertIn("pdf_text_mismatch", hit["kinds"])
        self.assertEqual(hit["confidence"], "high")
        evidence = hit["evidence"]["signals"]["pdf_text_mismatch"]
        self.assertLess(evidence["coverage"], 0.5)
        self.assertGreaterEqual(evidence["page_text_chars"], 30)

    def test_text_layer_hit_not_mismatch(self):
        hit = _by_id(self.result)[3]
        self.assertIn("image_overlap", hit["kinds"])
        self.assertNotIn("pdf_text_mismatch", hit["kinds"])

    def test_pdf_scope(self):
        self.assertEqual(self.result["scope"]["pdf_text_pages"], 1)
        self.assertEqual(self.result["scope"]["pdf"], str(self.pdf_path.resolve()))

    def test_use_pdf_text_false_disables_signal(self):
        result = call_scan(self.ctx, use_pdf_text=False)
        self.assertTrue(result["ok"], result.get("error"))
        for candidate in result["candidates"]:
            self.assertNotIn("pdf_text_mismatch", candidate["kinds"])
        self.assertEqual(result["scope"]["pdf_text_pages"], 0)


# ---------------------------------------------------------------------------
# 5. 契约：注册表 / 单 check 平铺 / 多 check 分组
# ---------------------------------------------------------------------------

class PseudoTextContractTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.book = make_book(Path(cls._tmp.name), STRUCTURE_ZH, POPO_ZH)
        cls.ctx = BcaContext(cls.book)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_registered(self):
        self.assertIn("pseudo_text", _READABILITY_CHECKS)
        self.assertEqual(len(_READABILITY_CHECKS), 16)
        self.assertIn("pseudo_text", _CHECK_PARAMS)
        self.assertIn("pseudo_text", _CHECK_IMPLS)
        self.assertEqual(tuple(_CHECK_PARAMS["pseudo_text"]),
                         ("max_candidates", "min_len", "pages", "use_pdf_text"))

    def test_single_check_flat_contract(self):
        result = call_scan(self.ctx)
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(result["check"], "pseudo_text")
        self.assertEqual(result["checks"], ["pseudo_text"])
        for key in ("candidates", "counts", "total", "truncated", "scope", "note"):
            self.assertIn(key, result)
        self.assertNotIn("results", result)

    def test_multi_check_results_grouping(self):
        result = call_tool("readability_scan",
                           {"checks": ["pseudo_text", "note_block"]}, self.ctx)
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(result["checks"], ["pseudo_text", "note_block"])
        self.assertNotIn("candidates", result)
        self.assertIn("results", result)
        self.assertEqual(set(result["results"]),
                         {"pseudo_text", "note_block"})
        self.assertEqual(result["results"]["pseudo_text"]["total"], 6)
        self.assertIn("candidates", result["results"]["note_block"])


# ---------------------------------------------------------------------------
# 6. 只读纪律
# ---------------------------------------------------------------------------

class PseudoTextReadOnlyTest(unittest.TestCase):

    def test_scan_does_not_touch_books(self):
        with tempfile.TemporaryDirectory() as tmp:
            book = make_book(Path(tmp), STRUCTURE_ZH, POPO_ZH)
            ctx = BcaContext(book)
            targets = [book / "structure.json", book / "popo_blocks.json"]
            before_hashes = {str(path): sha256_of(path) for path in targets}
            before_entries = sorted(item.name for item in book.iterdir())
            call_scan(ctx)
            call_scan(ctx, pages=[2])
            call_scan(ctx, min_len=10, max_candidates=1)
            after_hashes = {str(path): sha256_of(path) for path in targets}
            after_entries = sorted(item.name for item in book.iterdir())
            self.assertEqual(before_hashes, after_hashes)
            self.assertEqual(before_entries, after_entries)


class PlateContextAnnotationTest(unittest.TestCase):
    def test_script_mix_is_observational_and_language_guarded(self):
        from bca.scan_tools import _pseudo_script_mix
        result = _pseudo_script_mix("這是繁體書寫", "zh-Hans")
        self.assertGreater(result["traditional_count"], 0)
        self.assertGreater(result["traditional_ratio"], 0)
        self.assertTrue(result["observational_only"])
        self.assertIsNone(_pseudo_script_mix("這是繁體書寫", "zh-Hant"))
        self.assertIsNone(_pseudo_script_mix("これは日本語です", "ja"))
        self.assertNotIn("史部象", result["traditional_sample"])

    def test_annotation_never_adds_candidates_or_changes_existing_signals(self):
        with tempfile.TemporaryDirectory() as tmp:
            ctx = BcaContext(make_book(Path(tmp), STRUCTURE_ZH, POPO_ZH))
            result = call_scan(ctx)
            self.assertEqual(result["total"], 6)
            self.assertEqual(result["counts"], {
                "image_overlap": 1, "kana_noise": 1, "ngram_loop": 1,
                "char_run": 2, "mojibake": 1,
            })
            expected = {2: "medium", 6: "high", 7: "high", 8: "low",
                        9: "high", 10: "medium"}
            for candidate in result["candidates"]:
                self.assertEqual(candidate["confidence"], expected[candidate["block_id"]])
                self.assertNotIn("facsimile_transcript", candidate["kinds"])
                context = candidate["evidence"]["plate_context"]
                self.assertEqual(context["same_page_image_blocks"],
                                 1 if candidate["page"] == 1 else 0)
                self.assertIn("需页图证据", context["note"])
                self.assertNotIn("traditional_count", candidate["evidence"]["signals"])


class OcrFailureNoticeTest(unittest.TestCase):
    def test_exact_ocr_failure_notice_requires_review(self):
        notice = "The image is too blurry to recognize any text content."
        blocks = [
            _block(456, 78, "text", notice, [0.0, 0.0, 0.997, 0.995]),
            _block(457, 79, "text", notice[:-1], [0.0, 0.0, 0.997, 0.995]),
            _block(458, 80, "text", notice + " Additional prose.", [0.0, 0.0, 0.997, 0.995]),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            ctx = BcaContext(make_book(Path(tmp), STRUCTURE_EN_BOOK, blocks))
            result = call_scan(ctx, use_pdf_text=False)
        self.assertEqual(result["total"], 1)
        self.assertEqual(result["counts"], {"ocr_failure_notice": 1})
        candidate = result["candidates"][0]
        self.assertEqual(candidate["block_id"], 456)
        self.assertEqual(candidate["kinds"], ["ocr_failure_notice"])
        self.assertEqual(candidate["confidence"], "high")
        self.assertEqual(candidate["evidence"]["signals"]["ocr_failure_notice"],
                         {"exact_notice": notice.casefold()})
        self.assertEqual(candidate["evidence"]["plate_context"]["same_page_image_blocks"], 0)


OCR_ASSESSMENT_TEXT = (
    "The Ground Truth image displays a single, solid horizontal line. "
    "According to Rule 2 (UNDERSCORE & LINE RULES), this is a stylistic or "
    "background line, not a placeholder underscore. Therefore, the OCR result "
    "must ignore it. The provided OCR content is \"\\_\\_\\_\\_\", which consists "
    "of four underscores. This is an incorrect interpretation of the line as a "
    "placeholder, violating the rule that stylistic lines must be ignored. "
    "The OCR has hallucinated text (underscores) where none should exist, "
    "violating the rule to ignore such lines. Hence, the OCR result is "
    "inconsistent with the Ground Truth."
)


class OcrAssessmentTextTest(unittest.TestCase):
    def test_real_assessment_text_is_high_review_candidate_without_writes(self):
        variant = OCR_ASSESSMENT_TEXT.replace(
            "where none should exist, violating the rule to ignore such lines.",
            "where none should exist in the GT. This adheres to the strict "
            "requirement to ignore stylistic lines and not output any underscores.",
        )
        blocks = [
            _block(2140, 346, "text", OCR_ASSESSMENT_TEXT, [0.0, 0.001, 0.997, 1.0]),
            _block(2143, 348, "text", variant, [0.0, 0.0, 0.997, 0.997]),
            _block(999, 349, "text", EN_BODY, [0.1, 0.1, 0.9, 0.4]),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            book = make_book(Path(tmp), STRUCTURE_ZH, blocks)
            targets = [book / "structure.json", book / "popo_blocks.json"]
            before = {str(path): sha256_of(path) for path in targets}
            result = call_scan(BcaContext(book), use_pdf_text=False)
            after = {str(path): sha256_of(path) for path in targets}
        self.assertEqual(before, after)
        self.assertEqual(result["total"], 2, result)
        self.assertEqual(result["counts"], {"ocr_assessment_text": 2})
        for block_id in (2140, 2143):
            candidate = _by_id(result)[block_id]
            self.assertEqual(candidate["kinds"], ["ocr_assessment_text"])
            self.assertEqual(candidate["confidence"], "high")
            self.assertIn("不自动删除", candidate["detail"])
            signals = candidate["evidence"]["signals"]["ocr_assessment_text"]
            self.assertEqual(len(signals["matched_markers"]), 3)
        self.assertNotIn(999, _by_id(result))

    def test_partial_assessment_phrases_do_not_create_candidates(self):
        blocks = [
            _block(1, 1, "text", "The Ground Truth image displays a line. "
                   "The provided OCR content is available.", [0.1, 0.1, 0.9, 0.2]),
            _block(2, 2, "text", "Hence, the OCR result is inconsistent with "
                   "the Ground Truth, according to the reviewer.", [0.1, 0.1, 0.9, 0.2]),
            _block(3, 3, "text", OCR_ASSESSMENT_TEXT.replace(
                "The Ground Truth image displays", "The reproduced page image displays"),
                   [0.1, 0.1, 0.9, 0.8]),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            result = call_scan(BcaContext(make_book(Path(tmp), STRUCTURE_EN_BOOK, blocks)),
                               use_pdf_text=False)
        self.assertEqual(result["total"], 0, result)
        self.assertEqual(result["candidates"], [])


class BareFigurePlaceholderTest(unittest.TestCase):
    def test_exact_isolated_placeholder_is_review_only(self):
        blocks = [
            _block(3697, 156, "text", "[插图]", [0.11, 0.574, 0.89, 0.592]),
            _block(314, 96, "text", "[插图]", [0.11, 0.574, 0.89, 0.592]),
            _block(315, 96, "text", "这里提到[插图]但不是孤立占位", [0.1, 0.1, 0.9, 0.2]),
            _block(316, 96, "page_footnote", "[插图]", [0.11, 0.574, 0.89, 0.592]),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            book = make_book(Path(tmp), STRUCTURE_ZH, blocks)
            targets = [book / "structure.json", book / "popo_blocks.json"]
            before = {str(path): sha256_of(path) for path in targets}
            result = call_scan(BcaContext(book), use_pdf_text=False)
            after = {str(path): sha256_of(path) for path in targets}
        self.assertEqual(before, after)
        self.assertEqual(result["total"], 2, result)
        self.assertEqual(result["counts"], {"bare_figure_placeholder": 2})
        for block_id in (3697, 314):
            candidate = _by_id(result)[block_id]
            self.assertEqual(candidate["kinds"], ["bare_figure_placeholder"])
            self.assertEqual(candidate["confidence"], "medium")
            self.assertEqual(candidate["evidence"]["plate_context"]["same_page_image_blocks"], 0)
            self.assertIn("原页", candidate["detail"])
            self.assertIn("不自动删除", candidate["detail"])
        self.assertNotIn(315, _by_id(result))
        self.assertNotIn(316, _by_id(result))

    def test_placeholder_with_image_on_same_page_is_not_candidate(self):
        blocks = [
            _block(1, 96, "image", None, [0.1, 0.1, 0.9, 0.5]),
            _block(314, 96, "text", "[插图]", [0.11, 0.574, 0.89, 0.592]),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            result = call_scan(BcaContext(make_book(Path(tmp), STRUCTURE_ZH, blocks)),
                               use_pdf_text=False)
        self.assertEqual(result["total"], 0, result)

    def test_placeholder_requires_original_text_source_label(self):
        block = _block(314, 96, "text", "[插图]", [0.11, 0.574, 0.89, 0.592])
        block["source_label"] = "header"
        with tempfile.TemporaryDirectory() as tmp:
            result = call_scan(BcaContext(make_book(Path(tmp), STRUCTURE_ZH, [block])),
                               use_pdf_text=False)
        self.assertEqual(result["total"], 0, result)


if __name__ == "__main__":
    unittest.main(verbosity=2)
