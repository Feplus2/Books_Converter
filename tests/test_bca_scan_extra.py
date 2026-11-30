#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_bca_scan_extra.py —— 2026-10-31 阶段 A1 新增 4 项 readability_scan 回归测试。

覆盖（SOP 检查项准入：正例 + 负例 + 边界；只报候选/只读；cap 覆盖全书含 back matter）：
- heading_coverage：印刷目次 ↔ Stage1 text_level ↔ popo title 三方覆盖；竖排/振り仮名/
  拆字合并；toc_entry_without_heading / stage1_heading_lost / title_page_mismatch /
  level_mismatch；page_tolerance；整书页码偏移推断（印刷目录页 vs 扫描页）；cap；
  heading_label_ocr_suspect：有效附属标签中的字母I/l与阿拉伯数字混排须核源，
  统一罗马数字序列不误报；软失败（无 structure/toc/popo/Stage1）。
- latex_glyph：tex/*.log 缺字形按字符聚合；tex/md/epub 文本 U+FFFD/U+FFFF/NUL；
  include_text_formats=false；cap；软失败（无产物）。
- cover_guard：三格式全缺必须报（check_format "全都没有=一致" 假绿的检查项侧）；
  三格式齐全不报；混报 cover_inconsistent；cover_not_in_nav；cover_missing_source；
  cap；软失败（无产物）。
- jp_proofread：年号年份越界（掉首「一」）/ 合法年号不报；拉丁 O / 阿拉伯 0；
  close-only 引号；open-only 不报；cap 截断保高严重度；软失败（无 popo）。
- cap 修复：quote_pair / paragraph_continuation 默认 cap 覆盖 izuno 全量（不截断）；
  readability_sample 默认抽样跨全书（含 back matter）；_cap_candidates 均匀抽样保尾部。
- 真实数据只读（_regress/agent-runs/bca-prod-001/izuno，存在才跑）：語注 p294/p296
  stage1_heading_lost、TeX 缺字 页/○、cover_not_in_nav、年譜掉首「一」/拉丁 O；
  巡检前后 sha256 不变。

运行：
  $env:PYTHONIOENCODING='utf-8'; .venv/Scripts/python.exe tests/test_bca_scan_extra.py
"""

import hashlib
import json
import shutil
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import bca.scan_tools  # noqa: E402,F401  —— import 即通过 @tool 注册
from bca.context import BcaContext  # noqa: E402
from bca.registry import call_tool  # noqa: E402

# 冻结基线（2026-10-31 six场验收 izuno 产物；只读，不存在则 skip）
IZUNO = REPO_ROOT / "_regress/agent-runs/bca-prod-001/izuno"


def _block(block_id, page, block_type, content, level=-1):
    return {
        "id": block_id, "page": page, "type": block_type, "content": content,
        "level": level,
        "title_level": level if isinstance(level, int) and level > 0 else 0,
    }


def write_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")


def sha256_of(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def call_scan(ctx, check, **params):
    payload = {"checks": [check]}
    payload.update(params)
    return call_tool("readability_scan", payload, ctx)


def make_epub(path, body_xhtml="", entries=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(str(path), "w") as archive:
        archive.writestr("mimetype", "application/epub+zip")
        archive.writestr("EPUB/body.xhtml", body_xhtml
                         or u"<html xmlns='http://www.w3.org/1999/xhtml'>"
                            u"<body><p>body</p></body></html>")
        for name, data in (entries or {}).items():
            archive.writestr(name, data)


# ---------------------------------------------------------------------------
# 1. heading_coverage
# ---------------------------------------------------------------------------

HEADING_STRUCTURE = {
    "engine": "hybrid",
    "metadata": {"title": "标题覆盖合成书", "language": "ja"},
    "front_matter": [
        {"type": "cover", "label": "封面", "page_start": 1, "page_end": 1,
         "keep": False},
    ],
    "back_matter": [],
    "noise_ranges": [],
    "toc_entries": [
        # 竖排/拆字 + 振り仮名：popo title 由相邻短块合成 → 覆盖（不误报）
        {"text": "高原", "level": 1, "page": 4},
        {"text": "花えらび", "level": 2, "page": 5},
        # 行内振り仮名：popo title "油あぶら" → 覆盖
        {"text": "油", "level": 1, "page": 6},
        # 目录有、popo 无标题 → toc_entry_without_heading
        {"text": "消えた章", "level": 1, "page": 7},
        # 标题页码漂移 → title_page_mismatch
        {"text": "ページずれ", "level": 1, "page": 8},
        # 层级漂移 → level_mismatch
        {"text": "階層ちがい", "level": 2, "page": 9},
        # 无页码目录条目：不检查（失败方向=少报）
        {"text": "扉の章", "level": 1, "page": None},
    ],
    "toc_source": None,
    "popo_blocks_file": "popo_blocks.json",
}

HEADING_POPO = [
    _block(1, 4, "title", "高", 1),
    _block(2, 4, "title", "原（たかはら）", 1),     # 振り仮名括注 + 拆字合并
    _block(3, 5, "title", "花", 2),                # 竖排/拆字：4 块合成 花えらび
    _block(4, 5, "title", "え", 2),
    _block(5, 5, "title", "ら", 2),
    _block(6, 5, "title", "び", 2),
    _block(7, 6, "title", "油あぶら", 1),          # 行内振り仮名
    _block(8, 7, "text", "消えた章の本文（見出しが無い）"),
    _block(9, 8, "text", "ページずれの前の本文"),
    _block(10, 12, "title", "ページずれ", 1),
    _block(11, 9, "title", "階層ちがい", 1),
    _block(12, 11, "text", "失われた見出し"),      # Stage1 标题在 popo 里是正文
    _block(13, 13, "text", "ふつうの本文"),
]

HEADING_CONTENT_LIST = [
    # p4 高原：popo 合并标题覆盖 → 不报
    {"type": "text", "page_idx": 3, "text": "高原", "text_level": 1},
    # p5 花えらび：popo 竖排合并标题覆盖 → 不报
    {"type": "text", "page_idx": 4, "text": "花えらび", "text_level": 1},
    # p11 Stage1 标标题、popo 只有正文 → stage1_heading_lost
    {"type": "text", "page_idx": 10, "text": "失われた見出し", "text_level": 1},
    # 边界噪声：正文碎片被 Stage1 标 text_level → 归一化过滤（不当标题）
    {"type": "text", "page_idx": 12, "text": "いた。", "text_level": 1},
    # 同页没有任何对应块的 Stage1 标题 → 少报（不报）
    {"type": "text", "page_idx": 14, "text": "消えただけの見出し", "text_level": 1},
]


def build_heading_book(directory, structure=None, popo=None, content_list=None):
    """最小书目录：structure.json / popo_blocks.json / <engine>/*content_list*.json。"""
    directory.mkdir(parents=True, exist_ok=True)
    if structure is not None:
        write_json(directory / "structure.json", structure)
    if popo is not None:
        write_json(directory / "popo_blocks.json", popo)
    if content_list is not None:
        write_json(directory / "paddleocr" / "book_content_list.json", content_list)
    return directory


class HeadingCoverageTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        root = Path(cls._tmp.name)
        cls.book = build_heading_book(
            root / "heading-book", HEADING_STRUCTURE, HEADING_POPO,
            HEADING_CONTENT_LIST)
        cls.ctx = BcaContext(cls.book)
        cls.result = call_scan(cls.ctx, "heading_coverage")

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def _hits(self, kind):
        return [item for item in self.result["candidates"]
                if item["kind"] == kind]

    def test_ok_and_counts(self):
        self.assertTrue(self.result["ok"], self.result.get("error"))
        self.assertEqual(self.result["counts"], {
            "toc_entry_without_heading": 1,
            "title_page_mismatch": 1,
            "level_mismatch": 1,
            "stage1_heading_lost": 1,
        })
        self.assertEqual(self.result["total"], 4)
        self.assertFalse(self.result["truncated"])
        scope = self.result["scope"]
        self.assertEqual(scope["toc_entries"], 7)
        self.assertEqual(scope["toc_entries_with_page"], 6)
        self.assertEqual(scope["popo_titles"], 9)
        self.assertEqual(scope["stage1_headings"], 4)  # "いた。" 碎片被过滤、无证据项仍计入
        self.assertEqual(scope["tolerance"], 2)

    def test_toc_entry_without_heading_evidence(self):
        hits = self._hits("toc_entry_without_heading")
        self.assertEqual(len(hits), 1)
        hit = hits[0]
        self.assertEqual(hit["severity"], "high")
        self.assertEqual(hit["page"], 7)
        self.assertEqual(hit["text"], "消えた章")
        self.assertEqual(hit["evidence"]["toc_text"], "消えた章")
        self.assertEqual(hit["evidence"]["popo_ids"], [])
        self.assertIn("找不到对应标题块", hit["detail"])

    def test_title_page_mismatch(self):
        hits = self._hits("title_page_mismatch")
        self.assertEqual(len(hits), 1)
        hit = hits[0]
        self.assertEqual(hit["page"], 8)
        self.assertEqual(hit["text"], "ページずれ")
        self.assertEqual(hit["evidence"]["popo_pages"], [12])
        self.assertIn("相差 4 页", hit["detail"])

    def test_level_mismatch(self):
        hits = self._hits("level_mismatch")
        self.assertEqual(len(hits), 1)
        hit = hits[0]
        self.assertEqual(hit["page"], 9)
        self.assertEqual(hit["evidence"]["toc_level"], 2)
        self.assertIn("level=1", hit["detail"])

    def test_stage1_heading_lost(self):
        hits = self._hits("stage1_heading_lost")
        self.assertEqual(len(hits), 1)
        hit = hits[0]
        self.assertEqual(hit["severity"], "high")
        self.assertEqual(hit["page"], 11)
        self.assertEqual(hit["text"], "失われた見出し")
        self.assertEqual(hit["evidence"]["popo_ids"], [12])
        self.assertEqual(hit["evidence"]["stage1_idx"], 2)

    def test_vertical_furigana_merge_is_covered(self):
        # 竖排拆字（花/え/ら/び）、括注振り仮名（原（たかはら））、行内振り仮名（油あぶら）
        texts = {item["text"] for item in self.result["candidates"]}
        for covered in ("高原", "花えらび", "油"):
            self.assertNotIn(covered, texts)

    def test_no_page_entry_is_not_checked(self):
        texts = {item["text"] for item in self.result["candidates"]}
        self.assertNotIn("扉の章", texts)

    def test_stage1_noise_is_not_reported(self):
        texts = {item["text"] for item in self.result["candidates"]}
        self.assertNotIn("いた。", texts)
        self.assertNotIn("消えただけの見出し", texts)

    def test_cap_and_total(self):
        result = call_scan(self.ctx, "heading_coverage", max_candidates=1)
        self.assertEqual(len(result["candidates"]), 1)
        self.assertEqual(result["total"], 4)
        self.assertTrue(result["truncated"])
        # 均匀抽取时保留首条（页序）
        self.assertEqual(result["candidates"][0]["page"], 7)

    def test_page_tolerance(self):
        result = call_scan(self.ctx, "heading_coverage", page_tolerance=5)
        self.assertEqual(result["counts"].get("title_page_mismatch", 0), 0)
        self.assertEqual(result["total"], 3)
        self.assertEqual(result["scope"]["tolerance"], 5)

    def test_read_only(self):
        targets = [self.book / "structure.json",
                   self.book / "popo_blocks.json",
                   self.book / "paddleocr" / "book_content_list.json"]
        before = {str(path): sha256_of(path) for path in targets}
        call_scan(self.ctx, "heading_coverage")
        after = {str(path): sha256_of(path) for path in targets}
        self.assertEqual(before, after)


PAGE_OFFSET_STRUCTURE = {
    "engine": "hybrid",
    "metadata": {"title": "页码偏移合成书", "language": "zh"},
    "front_matter": [], "back_matter": [], "noise_ranges": [],
    "toc_entries": [
        {"text": "第一章 偏移", "level": 1, "page": 1},
        {"text": "第二章 偏移", "level": 1, "page": 2},
        {"text": "第三章 偏移", "level": 1, "page": 3},
    ],
    "toc_source": None,
    "popo_blocks_file": "popo_blocks.json",
}


class HeadingCoveragePageOffsetTest(unittest.TestCase):
    """印刷目录页码 vs popo 扫描页存在整书固定偏移（defend 实证 +23）。"""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls._tmp.name)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def _run(self, name, popo):
        book = build_heading_book(self.root / name, PAGE_OFFSET_STRUCTURE, popo)
        result = call_scan(BcaContext(book), "heading_coverage")
        self.assertTrue(result["ok"], result.get("error"))
        return result

    def test_consistent_offset_inferred_no_false_mismatch(self):
        result = self._run("offset-book", [
            _block(1, 24, "title", "第一章 偏移", 1),
            _block(2, 25, "title", "第二章 偏移", 1),
            _block(3, 26, "title", "第三章 偏移", 1),
        ])
        self.assertEqual(result["counts"].get("title_page_mismatch", 0), 0)
        scope = result["scope"]
        self.assertEqual(scope["page_offset"], 23)
        self.assertEqual(scope["page_offset_pairs"], 3)
        self.assertEqual(scope["page_offset_agreement"], 3)
        self.assertIn("固定偏移 +23", result["note"])

    def test_inconsistent_offset_skips_page_mismatch(self):
        result = self._run("weird-offset-book", [
            _block(1, 24, "title", "第一章 偏移", 1),
            _block(2, 25, "title", "第二章 偏移", 1),
            _block(3, 50, "title", "第三章 偏移", 1),
        ])
        self.assertIsNone(result["scope"]["page_offset"])
        self.assertEqual(result["counts"].get("title_page_mismatch", 0), 0)
        self.assertIn("偏移不一致", result["note"])

    def test_single_pair_skips_page_mismatch(self):
        """仅 1 对匹配无法推断整书偏移：不得按 0 偏移硬比出假 title_page_mismatch。"""
        structure = dict(PAGE_OFFSET_STRUCTURE)
        structure["toc_entries"] = [
            {"text": "第一章 偏移", "level": 1, "page": 1}]
        book = build_heading_book(self.root / "single-pair-book", structure, [
            _block(1, 24, "title", "第一章 偏移", 1),
        ])
        result = call_scan(BcaContext(book), "heading_coverage")
        self.assertTrue(result["ok"], result.get("error"))
        self.assertIsNone(result["scope"]["page_offset"])
        self.assertEqual(result["scope"]["page_offset_pairs"], 1)
        self.assertEqual(result["counts"].get("title_page_mismatch", 0), 0)
        self.assertIn("仅 1 对", result["note"])

    def test_zero_offset_allows_real_mismatch(self):
        result = self._run("zero-offset-book", [
            _block(1, 1, "title", "第一章 偏移", 1),
            _block(2, 2, "title", "第二章 偏移", 1),
            _block(3, 30, "title", "第三章 偏移", 1),
        ])
        scope = result["scope"]
        self.assertEqual(scope["page_offset"], 0)
        facts = [item for item in result["candidates"]
                 if item["kind"] == "title_page_mismatch"]
        self.assertEqual(len(facts), 1)
        self.assertEqual(facts[0]["text"], "第三章 偏移")


class HeadingCoverageMatterFilterTest(unittest.TestCase):
    """front/back matter 页内 Stage1 标题不参与"标题丢失"（前后页由 label 承载）。"""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        root = Path(cls._tmp.name)
        structure = {
            "engine": "hybrid",
            "metadata": {"title": "前后页过滤合成书", "language": "ja"},
            "front_matter": [{"type": "title_page", "label": "扉・口絵",
                              "page_start": 2, "page_end": 3, "keep": True}],
            "back_matter": [{"type": "afterword", "label": "解説",
                             "page_start": 10, "page_end": 11, "keep": True}],
            "noise_ranges": [],
            "toc_entries": [{"text": "第一章 真标题", "level": 1, "page": 1}],
            "toc_source": None, "popo_blocks_file": "popo_blocks.json",
        }
        popo = [
            _block(1, 1, "title", "第一章 真标题", 1),
            _block(2, 2, "text", "扉の章題"),        # p2 前页 Stage1 标题同页正文
            _block(3, 10, "text", "解説の章題"),      # p10 后页
        ]
        content_list = [
            {"type": "text", "page_idx": 1, "text": "扉の章題", "text_level": 1,
             "bbox": [100, 100, 300, 130]},
            {"type": "text", "page_idx": 9, "text": "解説の章題", "text_level": 1,
             "bbox": [100, 100, 300, 130]},
        ]
        cls.book = build_heading_book(root / "matter-book", structure, popo,
                                       content_list)
        cls.result = call_scan(BcaContext(cls.book), "heading_coverage")

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_matter_page_headings_not_reported(self):
        self.assertTrue(self.result["ok"], self.result.get("error"))
        texts = {item["text"] for item in self.result["candidates"]}
        self.assertNotIn("扉の章題", texts)
        self.assertNotIn("解説の章題", texts)
        self.assertEqual(self.result["total"], 0)


class HeadingCoverageNoiseFilterTest(unittest.TestCase):
    """Stage1 侧假阳性过滤：keep=false 页（印刷目次）与页眉被误标标题。"""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        root = Path(cls._tmp.name)
        structure = {
            "engine": "hybrid",
            "metadata": {"title": "噪声过滤合成书", "language": "zh"},
            "front_matter": [
                {"type": "toc", "label": "目次", "page_start": 2,
                 "page_end": 3, "keep": False},
            ],
            "back_matter": [], "noise_ranges": [],
            "toc_entries": [{"text": "第一章 真标题", "level": 1, "page": 1}],
            "toc_source": None,
            "popo_blocks_file": "popo_blocks.json",
        }
        popo = [
            _block(1, 1, "title", "第一章 真标题", 1),
            # 以下同页正文块使"无过滤时一定会报"成为判别性前置：若 keep=false 过滤
            # 或页顶 header 过滤失效，这两类标题会被报成 stage1_heading_lost。
            _block(2, 2, "text", "CONTENTS"),
            _block(3, 3, "text", "four 28 JANUARY 1976"),
            _block(4, 20, "text", "Index"),
        ]
        content_list = [
            {"type": "text", "page_idx": 1, "text": "CONTENTS", "text_level": 1,
             "bbox": [100, 100, 300, 130]},
            {"type": "text", "page_idx": 2, "text": "four 28 JANUARY 1976",
             "text_level": 1, "bbox": [100, 150, 400, 180]},
            {"type": "header", "page_idx": 19, "text": "Index"},
            {"type": "text", "page_idx": 19, "text": "Index", "text_level": 1,
             "bbox": [648, 43, 714, 60]},  # 页顶 y0≈0.043：页眉被误标标题
        ]
        cls.book = build_heading_book(root / "noise-book", structure, popo,
                                       content_list)
        cls.result = call_scan(BcaContext(cls.book), "heading_coverage")

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_toc_page_headings_ignored(self):
        self.assertTrue(self.result["ok"], self.result.get("error"))
        texts = {item["text"] for item in self.result["candidates"]}
        self.assertNotIn("CONTENTS", texts)
        self.assertNotIn("four 28 JANUARY 1976", texts)

    def test_running_head_mislabeled_heading_ignored(self):
        texts = {item["text"] for item in self.result["candidates"]}
        self.assertNotIn("Index", texts)
        self.assertNotIn("CONTENTS", texts)
        self.assertNotIn("four 28 JANUARY 1976", texts)
        self.assertEqual(self.result["total"], 0)

    def test_midpage_heading_with_same_header_text_still_reported(self):
        """判别性正例：同文也在 header 出现、但标题项在页面中部（非页眉位）→ 必须报。

        证明 _stage1_running_head_norms 过滤只在"页顶 + 同文 header"时生效，
        不是把所有与页眉同文的标题一律吞掉（izuno p294 語注标题同理需要保留）。
        """
        root = Path(self._tmp.name)
        structure = {
            "engine": "hybrid",
            "metadata": {"title": "判别性正例书", "language": "ja"},
            "front_matter": [], "back_matter": [], "noise_ranges": [],
            "toc_entries": [{"text": "第一章 真标题", "level": 1, "page": 1}],
            "toc_source": None, "popo_blocks_file": "popo_blocks.json",
        }
        popo = [
            _block(1, 1, "title", "第一章 真标题", 1),
            _block(2, 30, "text", "Index"),
        ]
        content_list = [
            {"type": "header", "page_idx": 29, "text": "Index"},
            {"type": "text", "page_idx": 29, "text": "Index", "text_level": 1,
             "bbox": [600, 500, 700, 530]},  # 页中 y0=0.5：不是页眉位
        ]
        book = build_heading_book(root / "midpage-book", structure, popo,
                                  content_list)
        result = call_scan(BcaContext(book), "heading_coverage")
        hits = [item for item in result["candidates"]
                if item["kind"] == "stage1_heading_lost"]
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["page"], 30)
        self.assertEqual(hits[0]["text"], "Index")


class HeadingCoverageSoftFailureTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        root = Path(cls._tmp.name)
        no_structure = {
            key: value for key, value in HEADING_STRUCTURE.items()
            if key != "toc_entries"}
        no_toc = dict(no_structure)
        cls.empty = build_heading_book(root / "empty-book")
        cls.no_stage1 = build_heading_book(
            root / "no-stage1", HEADING_STRUCTURE, HEADING_POPO, None)
        cls.no_toc = build_heading_book(
            root / "no-toc", no_toc, HEADING_POPO, HEADING_CONTENT_LIST)
        cls.no_popo = build_heading_book(
            root / "no-popo", HEADING_STRUCTURE, None, HEADING_CONTENT_LIST)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_empty_book_is_soft_failure(self):
        result = call_scan(BcaContext(self.empty), "heading_coverage")
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(result["total"], 0)
        self.assertIn("structure 不可读", result["note"])
        self.assertIn("popo_blocks 不可读", result["note"])

    def test_missing_stage1_only_skips_stage1_part(self):
        result = call_scan(BcaContext(self.no_stage1), "heading_coverage")
        self.assertTrue(result["ok"], result.get("error"))
        self.assertIn("Stage1 缺失", result["note"])
        # 目录↔标题比对仍跑：消えた章 无标题必须报
        self.assertEqual(result["counts"].get("toc_entry_without_heading"), 1)
        self.assertEqual(result["total"], 3)

    def test_empty_toc_is_soft_failure_but_stage1_still_checked(self):
        result = call_scan(BcaContext(self.no_toc), "heading_coverage")
        self.assertTrue(result["ok"], result.get("error"))
        self.assertIn("目录条目为空", result["note"])
        self.assertEqual(result["counts"].get("stage1_heading_lost"), 1)
        self.assertEqual(result["scope"]["toc_entries"], 0)

    def test_missing_popo_is_soft_failure(self):
        result = call_scan(BcaContext(self.no_popo), "heading_coverage")
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(result["total"], 0)
        self.assertIn("popo_blocks 不可读", result["note"])


class HeadingLabelOCRTest(unittest.TestCase):
    source = (REPO_ROOT / "_regress/agent-runs/kimi-generalization-loop-20261112-001"
              / "default-case299/callme/book/work"
              / "Call me by your name (Aciman, André) (z-library.sk, 1lib.sk, z-lib.sk)")

    def setUp(self):
        if not self.source.is_dir():
            self.skipTest("真实部标题附属样本不存在")
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.book = Path(self._tmp.name) / self.source.name
        self.book.mkdir()
        for name in ("structure.json", "popo_blocks.json", "stage1_engine.json"):
            shutil.copy2(self.source / name, self.book / name)
        shutil.copytree(self.source / "heading_evidence", self.book / "heading_evidence")
        content_lists = list((self.source / "mineru").glob("*_content_list.json"))
        self.assertEqual(len(content_lists), 1)
        (self.book / "mineru").mkdir()
        shutil.copy2(content_lists[0], self.book / "mineru" / content_lists[0].name)
        self.ctx = BcaContext(self.book)

    def test_mixed_letter_and_arabic_part_labels_require_source_review(self):
        before = sha256_of(self.book / "popo_blocks.json")
        result = call_scan(self.ctx, "heading_coverage")
        self.assertEqual(sha256_of(self.book / "popo_blocks.json"), before)
        hits = [candidate for candidate in result["candidates"]
                if candidate["kind"] == "heading_label_ocr_suspect"]
        self.assertEqual(len(hits), 1, result["candidates"])
        self.assertEqual(hits[0]["block_id"], 34)
        self.assertEqual(hits[0]["text"], "PART I")
        self.assertEqual(hits[0]["page"], 13)
        self.assertEqual(hits[0]["severity"], "medium")
        self.assertEqual(hits[0]["evidence"]["peer_ids"], [454, 1242, 1582])
        self.assertEqual(hits[0]["evidence"]["peer_labels"], ["PART 2", "PART 3", "PART 4"])

    def test_consistent_roman_part_labels_do_not_create_candidate(self):
        blocks = json.loads((self.book / "popo_blocks.json").read_text(encoding="utf-8"))
        for block in blocks:
            if block["id"] == 454:
                block["content"] = "PART II"
            elif block["id"] == 1242:
                block["content"] = "PART III"
            elif block["id"] == 1582:
                block["content"] = "PART IV"
        write_json(self.book / "popo_blocks.json", blocks)
        listed = call_tool("popo_list", {"ids": [454, 1242, 1582]}, self.ctx)
        sha_by_source = {block["source_id"]: block["block_sha256"] for block in listed["blocks"]}
        structure = json.loads((self.book / "structure.json").read_text(encoding="utf-8"))
        for attachment in structure["heading_attachments"]:
            if attachment["source_id"] in sha_by_source:
                attachment["source_sha256"] = sha_by_source[attachment["source_id"]]
        write_json(self.book / "structure.json", structure)
        self.ctx = BcaContext(self.book)
        from bca.heading_attachments import heading_state
        self.assertEqual(heading_state(self.ctx)["pending"], [])
        result = call_scan(self.ctx, "heading_coverage")
        self.assertFalse([candidate for candidate in result["candidates"]
                          if candidate["kind"] == "heading_label_ocr_suspect"], result["candidates"])


# ---------------------------------------------------------------------------
# 2. latex_glyph
# ---------------------------------------------------------------------------

TEX_LOG = "\n".join([
    "This is XeTeX, Version 3.141592653-2.6-0.999995 (MiKTeX 24.1)",
    "Missing character: There is no 页 in font Yu Gothic Bold/OT:script=hani;language",
    "Missing character: There is no 页 in font Yu Gothic Regular/OT:script=hani;language",
    "Missing character: There is no ○ in font [lmroman12-regular]:mapping=tex-text;!",
    "Missing character: There is no 桩 in font Yu Gothic Regular/OT:script=hani;langu",
]) + "\n"

CLEAN_TEX_LOG = "\n".join([
    "This is XeTeX, Version 3.141592653-2.6-0.999995 (MiKTeX 24.1)",
    "Output written on book.pdf (12 pages).",
]) + "\n"


def build_glyph_book(directory, log_text=TEX_LOG, corrupt=True):
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "tex").mkdir(exist_ok=True)
    (directory / "tex" / "glyph-book.log").write_text(log_text, encoding="utf-8")
    tex_body = "\\documentclass{book}\n\\begin{document}\n"
    if corrupt:
        tex_body += u"损坏字符：\uFFFD 在此\n"
    tex_body += "\\end{document}\n"
    (directory / "tex" / "glyph-book.tex").write_text(tex_body, encoding="utf-8")
    (directory / "md").mkdir(exist_ok=True)
    md_body = u"# 标题\n\n正文正常。\n"
    if corrupt:
        md_body += u"损坏：\uFFFF 与 NUL：\x00\n"
    (directory / "md" / "glyph-book.md").write_text(md_body, encoding="utf-8")
    body = u"<html xmlns='http://www.w3.org/1999/xhtml'><body><p>正常</p></body></html>"
    if corrupt:
        body = (u"<html xmlns='http://www.w3.org/1999/xhtml'><body>"
                u"<p>损坏：\uFFFD</p></body></html>")
    make_epub(directory / "epub" / "glyph-book.epub", body)
    return directory


class LatexGlyphTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        root = Path(cls._tmp.name)
        cls.book = build_glyph_book(root / "glyph-book")
        cls.ctx = BcaContext(cls.book)
        cls.result = call_scan(cls.ctx, "latex_glyph")

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_ok_and_counts(self):
        self.assertTrue(self.result["ok"], self.result.get("error"))
        self.assertEqual(self.result["counts"],
                         {"missing_glyph": 3, "corrupt_char": 4})
        self.assertEqual(self.result["total"], 7)
        self.assertFalse(self.result["truncated"])
        self.assertEqual(self.result["scope"]["missing_glyph_occurrences"], 4)
        self.assertIn("glyph-book.log", self.result["scope"]["tex_logs"][0])

    def test_missing_glyph_aggregated_by_char(self):
        by_char = {item["char"]: item
                   for item in self.result["candidates"]
                   if item["kind"] == "missing_glyph"}
        self.assertEqual(set(by_char), {"页", "○", "桩"})
        self.assertEqual(by_char["页"]["count"], 2)
        self.assertEqual(by_char["页"]["severity"], "high")
        self.assertIsInstance(by_char["页"]["line"], int)
        self.assertIn("Yu Gothic Bold", by_char["页"]["detail"])

    def test_corrupt_chars_in_text_formats(self):
        corrupt = [item for item in self.result["candidates"]
                   if item["kind"] == "corrupt_char"]
        sources = {item["source"] for item in corrupt}
        chars = {item["char"] for item in corrupt}
        self.assertEqual(chars, {"U+FFFD", "U+FFFF", "NUL"})
        self.assertTrue(any(source.endswith("glyph-book.tex") for source in sources))
        self.assertTrue(any(source.endswith("glyph-book.md") for source in sources))
        self.assertTrue(any("#EPUB/body.xhtml" in source or "body.xhtml" in source
                            for source in sources))
        for item in corrupt:
            self.assertEqual(item["severity"], "high")
            self.assertIsInstance(item["line"], int)
            self.assertIn("损坏字符", item["detail"])

    def test_include_text_formats_false_only_scans_log(self):
        result = call_scan(self.ctx, "latex_glyph", include_text_formats=False)
        self.assertEqual(result["counts"], {"missing_glyph": 3, "corrupt_char": 0})
        self.assertEqual(result["total"], 3)

    def test_cap_and_total(self):
        result = call_scan(self.ctx, "latex_glyph", max_candidates=2)
        self.assertEqual(len(result["candidates"]), 2)
        self.assertEqual(result["total"], 7)
        self.assertTrue(result["truncated"])
        self.assertEqual(result["candidates"][0]["char"], "页")  # 按计数降序

    def test_clean_book_no_findings(self):
        with tempfile.TemporaryDirectory() as tmp:
            clean = build_glyph_book(Path(tmp) / "clean-book",
                                     log_text=CLEAN_TEX_LOG, corrupt=False)
            result = call_scan(BcaContext(clean), "latex_glyph")
            self.assertTrue(result["ok"], result.get("error"))
            self.assertEqual(result["total"], 0)
            self.assertEqual(result["counts"]["missing_glyph"], 0)

    def test_missing_artifacts_is_soft_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            empty = Path(tmp) / "empty-book"
            empty.mkdir()
            result = call_scan(BcaContext(empty), "latex_glyph")
            self.assertTrue(result["ok"], result.get("error"))
            self.assertEqual(result["total"], 0)
            self.assertIn("软失败", result["note"])

    def test_read_only(self):
        targets = [self.book / "tex" / "glyph-book.log",
                   self.book / "tex" / "glyph-book.tex",
                   self.book / "md" / "glyph-book.md",
                   self.book / "epub" / "glyph-book.epub"]
        before = {str(path): sha256_of(path) for path in targets}
        call_scan(self.ctx, "latex_glyph")
        after = {str(path): sha256_of(path) for path in targets}
        self.assertEqual(before, after)


# ---------------------------------------------------------------------------
# 3. cover_guard
# ---------------------------------------------------------------------------

COVER_OPF = u"""<?xml version='1.0' encoding='utf-8'?>
<package xmlns="http://www.idpf.org/2007/opf" version="3.0">
  <metadata><meta name="cover" content="cover-img"/></metadata>
  <manifest>
    <item href="images/cover.jpg" id="cover-img" media-type="image/jpeg" properties="cover-image"/>
    <item href="cover.xhtml" id="cover" media-type="application/xhtml+xml"/>
    <item href="nav.xhtml" id="nav" media-type="application/xhtml+xml"/>
  </manifest>
</package>
"""
COVER_XHTML = u"<html xmlns='http://www.w3.org/1999/xhtml'><body><img src='images/cover.jpg'/></body></html>"
NAV_WITH_COVER = u"<html xmlns='http://www.w3.org/1999/xhtml'><body><nav><ol><li><a href='cover.xhtml'>封面</a></li></ol></nav></body></html>"
NAV_WITHOUT_COVER = u"<html xmlns='http://www.w3.org/1999/xhtml'><body><nav><ol><li><a href='body.xhtml'>本文</a></li></ol></nav></body></html>"

COVER_BYTES = b"\xff\xd8\xff\xe0fake-jpeg-cover"


def add_epub_cover(book, nav_has_cover=True):
    entries = {
        "EPUB/content.opf": COVER_OPF,
        "EPUB/cover.xhtml": COVER_XHTML,
        "EPUB/nav.xhtml": NAV_WITH_COVER if nav_has_cover else NAV_WITHOUT_COVER,
        "EPUB/images/cover.jpg": COVER_BYTES,
    }
    make_epub(book / "epub" / "cover-book.epub", entries=entries)


def add_md_cover(book):
    (book / "md").mkdir(parents=True, exist_ok=True)
    (book / "md" / "cover-book.md").write_text(
        u"# 标题\n\n![封面](images/cover.jpg)\n\n正文。\n", encoding="utf-8")
    (book / "md" / "images").mkdir(exist_ok=True)
    (book / "md" / "images" / "cover.jpg").write_bytes(COVER_BYTES)


def add_tex_cover(book):
    (book / "tex").mkdir(parents=True, exist_ok=True)
    (book / "tex" / "cover-book.tex").write_text(
        u"\\documentclass{book}\n\\begin{document}\n"
        u"\\includegraphics[width=0.8\\linewidth]{images/cover.jpg}\n"
        u"\\end{document}\n", encoding="utf-8")
    (book / "tex" / "images").mkdir(exist_ok=True)
    (book / "tex" / "images" / "cover.jpg").write_bytes(COVER_BYTES)


def add_plain_artifacts(book):
    make_epub(book / "epub" / "cover-book.epub")
    (book / "md").mkdir(parents=True, exist_ok=True)
    (book / "md" / "cover-book.md").write_text(
        u"# 标题\n\n正文。\n", encoding="utf-8")
    (book / "tex").mkdir(parents=True, exist_ok=True)
    (book / "tex" / "cover-book.tex").write_text(
        u"\\documentclass{book}\n\\begin{document}\n正文\n\\end{document}\n",
        encoding="utf-8")


class CoverGuardTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        root = Path(cls._tmp.name)
        # 三格式全缺（check_format 会误判成 consistent 的场景）
        cls.all_missing = root / "cover-all-missing"
        add_plain_artifacts(cls.all_missing)
        # 三格式齐全 + 源图（不应报）
        cls.clean = root / "cover-clean"
        add_epub_cover(cls.clean)
        add_md_cover(cls.clean)
        add_tex_cover(cls.clean)
        (cls.clean / "cover.jpg").write_bytes(COVER_BYTES)
        # 混：只有 EPUB 有封面（+ 源图，避免 source 候选混入）
        cls.mixed = root / "cover-mixed"
        add_epub_cover(cls.mixed)
        (cls.mixed / "md").mkdir(parents=True, exist_ok=True)
        (cls.mixed / "md" / "cover-book.md").write_text(
            u"# 标题\n\n正文。\n", encoding="utf-8")
        (cls.mixed / "tex").mkdir(parents=True, exist_ok=True)
        (cls.mixed / "tex" / "cover-book.tex").write_text(
            u"\\documentclass{book}\n\\begin{document}\n正文\n\\end{document}\n",
            encoding="utf-8")
        (cls.mixed / "cover.jpg").write_bytes(COVER_BYTES)
        # 全齐但 EPUB 封面 xhtml 不在 nav 里
        cls.nav = root / "cover-nav"
        add_epub_cover(cls.nav, nav_has_cover=False)
        add_md_cover(cls.nav)
        add_tex_cover(cls.nav)
        (cls.nav / "cover.jpg").write_bytes(COVER_BYTES)
        # 有封面（EPUB 内嵌）但所有可复用源图缺失（下次重渲染可能丢封面）；
        # C5-G12 扩查后 workdir/run_dir/md|tex|epub images 都算源，故这里
        # EPUB 内嵌 cover 之外不落任何 images/cover.jpg。
        cls.source_missing = root / "cover-source-missing"
        # 只有 EPUB（内嵌 cover）：三格式不存在“缺封面”，但所有可复用源图缺失
        add_epub_cover(cls.source_missing)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_all_three_formats_missing_cover_must_report(self):
        result = call_scan(BcaContext(self.all_missing), "cover_guard")
        self.assertTrue(result["ok"], result.get("error"))
        kinds = result["counts"]
        for fmt in ("epub", "md", "tex"):
            self.assertEqual(kinds.get("cover_missing_" + fmt), 1, fmt)
        self.assertEqual(result["total"], 3)
        for item in result["candidates"]:
            self.assertEqual(item["severity"], "high")
            self.assertIn(item["format"], ("epub", "md", "tex"))

    def test_consistent_cover_is_clean(self):
        result = call_scan(BcaContext(self.clean), "cover_guard")
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(result["candidates"], [])
        self.assertEqual(result["total"], 0)
        self.assertIn(str(self.clean / "cover.jpg"),
                      result["scope"]["source_image"])

    def test_mixed_formats_inconsistent(self):
        result = call_scan(BcaContext(self.mixed), "cover_guard")
        kinds = result["counts"]
        self.assertEqual(kinds.get("cover_missing_md"), 1)
        self.assertEqual(kinds.get("cover_missing_tex"), 1)
        self.assertEqual(kinds.get("cover_inconsistent"), 1)
        hits = [item for item in result["candidates"]
                if item["kind"] == "cover_inconsistent"]
        self.assertEqual(hits[0]["severity"], "medium")

    def test_cover_xhtml_not_in_nav(self):
        result = call_scan(BcaContext(self.nav), "cover_guard")
        kinds = result["counts"]
        self.assertEqual(kinds.get("cover_not_in_nav"), 1)
        self.assertEqual(kinds.get("cover_inconsistent", 0), 0)
        hit = [item for item in result["candidates"]
               if item["kind"] == "cover_not_in_nav"][0]
        self.assertEqual(hit["severity"], "low")
        self.assertIn("cover.xhtml", hit["detail"])

    def test_source_image_missing(self):
        result = call_scan(BcaContext(self.source_missing), "cover_guard")
        kinds = result["counts"]
        self.assertEqual(kinds.get("cover_missing_source"), 1)
        for fmt in ("epub", "md", "tex"):
            self.assertEqual(kinds.get("cover_missing_" + fmt, 0), 0)
        hit = [item for item in result["candidates"]
               if item["kind"] == "cover_missing_source"][0]
        self.assertEqual(hit["severity"], "medium")

    def test_cap_and_total(self):
        result = call_scan(BcaContext(self.all_missing), "cover_guard",
                           max_candidates=2)
        self.assertEqual(len(result["candidates"]), 2)
        self.assertEqual(result["total"], 3)
        self.assertTrue(result["truncated"])

    def test_missing_artifacts_is_soft_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            empty = Path(tmp) / "empty-book"
            empty.mkdir()
            result = call_scan(BcaContext(empty), "cover_guard")
            self.assertTrue(result["ok"], result.get("error"))
            self.assertEqual(result["total"], 0)
            self.assertIn("软失败", result["note"])

    def test_read_only(self):
        targets = [self.clean / "cover.jpg",
                   self.clean / "epub" / "cover-book.epub",
                   self.clean / "md" / "images" / "cover.jpg",
                   self.clean / "tex" / "images" / "cover.jpg"]
        before = {str(path): sha256_of(path) for path in targets}
        call_scan(BcaContext(self.clean), "cover_guard")
        after = {str(path): sha256_of(path) for path in targets}
        self.assertEqual(before, after)


# ---------------------------------------------------------------------------
# 4. jp_proofread
# ---------------------------------------------------------------------------

JP_POPO = [
    # ① 年号年份越界（掉首「一」）：明治九〇一 = 901 > 64
    _block(1, 1, "text", "明治九〇一年に生まれた。"),
    # ① 昭和二三一 = 231 > 64
    _block(2, 1, "text", "（昭和二三一年一〇月）によって完結した。"),
    # ② 漢数字年份里的拉丁 O：一九六O（昭和三五）
    _block(3, 2, "text", "一九六O（昭和三五）六一歳。"),
    # ② 年号里的拉丁 O：昭和O九年
    _block(4, 2, "text", "昭和O九年の出来事。"),
    # ① 3 位西历年（九〇一 = 901，疑似掉首「一」，后跟（明治三四））
    _block(5, 3, "text", "九〇一（明治三四）二歳。"),
    # 负例：合法的西历年/年号年，不能报
    _block(6, 3, "text", "一九〇〇（明治三三）一歳。昭和元年、平成三年、令和七年。"),
    # ③ close-only：只有闭引号没有开引号（疑似跨段/跨页引用）
    _block(7, 4, "text", "彼は言った。そして、去った。」"),
    # 负例：引号成对
    _block(8, 4, "text", "「これは正しい引用です。」"),
    _block(9, 4, "text", "『正しい』"),
    # 负例：只有开引号（open-only 不归本 check 报）
    _block(10, 5, "text", "「……」長い引用は前の段落から続くかもしれない。"),
]


class JpProofreadTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        root = Path(cls._tmp.name)
        cls.book = build_heading_book(
            root / "jp-book", {"engine": "hybrid", "metadata": {}}, JP_POPO, None)
        cls.ctx = BcaContext(cls.book)
        cls.result = call_scan(cls.ctx, "jp_proofread")

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def _hits(self, kind):
        return [item for item in self.result["candidates"]
                if item["kind"] == kind]

    def test_ok_and_counts(self):
        self.assertTrue(self.result["ok"], self.result.get("error"))
        self.assertEqual(self.result["counts"], {
            "era_year_out_of_range": 2,
            "western_year_out_of_range": 1,
            "latin_o_in_year": 2,
            "close_only_quote": 1,
        })
        self.assertEqual(self.result["total"], 6)
        self.assertFalse(self.result["truncated"])
        self.assertEqual(self.result["scope"]["blocks_scanned"], 10)

    def test_era_year_out_of_range(self):
        hits = self._hits("era_year_out_of_range")
        self.assertEqual({item["year"] for item in hits}, {901, 231})
        for item in hits:
            self.assertEqual(item["severity"], "high")
            self.assertIn("年号年份越界", item["detail"])

    def test_latin_o_in_year(self):
        hits = self._hits("latin_o_in_year")
        self.assertEqual({item["year_text"] for item in hits},
                         {"一九六O", "O九"})
        for item in hits:
            self.assertEqual(item["severity"], "high")

    def test_western_year_out_of_range(self):
        hits = self._hits("western_year_out_of_range")
        self.assertEqual(len(hits), 1)
        hit = hits[0]
        self.assertEqual(hit["year"], 901)
        self.assertEqual(hit["severity"], "high")
        self.assertIn("掉首", hit["detail"])

    def test_close_only_quote(self):
        hits = self._hits("close_only_quote")
        self.assertEqual(len(hits), 1)
        hit = hits[0]
        self.assertEqual(hit["block_id"], 7)
        self.assertEqual(hit["pair"], "「」")
        self.assertEqual(hit["open_count"], 0)
        self.assertEqual(hit["close_count"], 1)
        self.assertEqual(hit["severity"], "low")
        self.assertIn("人工判断", hit["detail"])

    def test_valid_years_not_reported(self):
        reported = {item["block_id"] for item in self.result["candidates"]}
        self.assertNotIn(6, reported)  # 一九〇〇（明治三三）/昭和元年/平成三年/令和七年
        self.assertNotIn(8, reported)  # 引号成对
        self.assertNotIn(9, reported)  # 引号成对
        self.assertNotIn(10, reported)  # open-only 不归本 check 报

    def test_cap_keeps_high_severity_first(self):
        result = call_scan(self.ctx, "jp_proofread", max_candidates=3)
        self.assertEqual(len(result["candidates"]), 3)
        self.assertEqual(result["total"], 6)
        self.assertTrue(result["truncated"])
        self.assertEqual({item["severity"] for item in result["candidates"]},
                         {"high"})

    def test_missing_popo_is_soft_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            empty = Path(tmp) / "empty-book"
            empty.mkdir()
            result = call_scan(BcaContext(empty), "jp_proofread")
            self.assertTrue(result["ok"], result.get("error"))
            self.assertEqual(result["total"], 0)
            self.assertIn("软失败", result["note"])

    def test_read_only(self):
        targets = [self.book / "popo_blocks.json"]
        before = {str(path): sha256_of(path) for path in targets}
        call_scan(self.ctx, "jp_proofread")
        after = {str(path): sha256_of(path) for path in targets}
        self.assertEqual(before, after)


# ---------------------------------------------------------------------------
# 5. cap 修复（覆盖全书含 back matter）
# ---------------------------------------------------------------------------

class CapCoverageTest(unittest.TestCase):

    def test_cap_candidates_even_sample_keeps_tail(self):
        from bca.scan_tools import _cap_candidates
        items = list(range(400))
        capped = _cap_candidates(items, 200)
        self.assertEqual(len(capped), 200)
        self.assertEqual(capped[0], 0)
        self.assertEqual(capped[-1], 399)
        self.assertEqual(capped, sorted(capped))


@unittest.skipUnless(
    (IZUNO / "popo_blocks.json").is_file(), "冻结基线 izuno 不存在")
class IzunoCapsAndRealDataTest(unittest.TestCase):
    """真实样本：cap 论证 + 4 个新 check 的真实数据只读验证。"""

    @classmethod
    def setUpClass(cls):
        cls.ctx = BcaContext(IZUNO)

    def test_quote_pair_default_cap_covers_book(self):
        result = call_scan(self.ctx, "quote_pair")
        self.assertGreater(result["total"], 60, "旧默认 cap 60 会截断")
        self.assertFalse(result["truncated"])
        self.assertEqual(len(result["candidates"]), result["total"])

    def test_paragraph_continuation_default_cap_covers_book(self):
        result = call_scan(self.ctx, "paragraph_continuation")
        self.assertGreater(result["counts"]["paragraph_continuation_signals_total"], 60)
        self.assertGreater(result["counts"]["paragraph_continuation_signals_total"], result["total"])
        self.assertFalse(result["truncated"])
        self.assertEqual(len(result["candidates"]), result["total"])
        for entry in result["candidates"]:
            for key in ("next_block", "between", "blocked_by", "page_gap", "classification"):
                self.assertIn(key, entry)
            self.assertIn(entry["classification"], ("real_break_suspect", "review"))

    def test_readability_sample_default_spans_back_matter(self):
        result = call_scan(self.ctx, "readability_sample")
        pages = result["sample"]["pages"]
        self.assertLessEqual(len(pages), 20)
        self.assertLess(min(pages), 20)
        self.assertGreater(max(pages), 200)  # 年譜/解説（back matter）有代表

    def test_heading_coverage_finds_lost_headings(self):
        result = call_scan(self.ctx, "heading_coverage")
        self.assertTrue(result["ok"], result.get("error"))
        hits = {(item["page"], item["text"])
                for item in result["candidates"]
                if item["kind"] == "stage1_heading_lost"}
        self.assertIn((294, "伊豆の踊子"), hits)  # H1 語注 作品标题全是 text
        self.assertIn((296, "乙女の港"), hits)
        # izuno 的 5 个目录章条目标题都在：不能误报"目录有标题成品无"
        self.assertEqual(result["counts"].get("toc_entry_without_heading", 0), 0)
        self.assertEqual(result["counts"].get("title_page_mismatch", 0), 0)

    def test_latex_glyph_finds_izuno_missing_chars(self):
        result = call_scan(self.ctx, "latex_glyph")
        self.assertTrue(result["ok"], result.get("error"))
        by_char = {item["char"]: item
                   for item in result["candidates"]
                   if item["kind"] == "missing_glyph"}
        self.assertIn("页", by_char)
        self.assertIn("○", by_char)
        self.assertGreaterEqual(by_char["页"]["count"], 1)
        self.assertGreaterEqual(by_char["○"]["count"], 1)
        self.assertEqual(result["counts"].get("corrupt_char", 0), 0)

    def test_cover_guard_finds_nav_gap(self):
        result = call_scan(self.ctx, "cover_guard")
        self.assertTrue(result["ok"], result.get("error"))
        kinds = result["counts"]
        self.assertEqual(kinds.get("cover_not_in_nav"), 1)
        for fmt in ("epub", "md", "tex"):
            self.assertEqual(kinds.get("cover_missing_" + fmt, 0), 0)

    def test_jp_proofread_finds_nenpu_ocr(self):
        result = call_scan(self.ctx, "jp_proofread")
        self.assertTrue(result["ok"], result.get("error"))
        kinds = result["counts"]
        self.assertGreaterEqual(kinds.get("western_year_out_of_range", 0), 10)
        self.assertGreaterEqual(kinds.get("latin_o_in_year", 0), 2)
        self.assertGreaterEqual(kinds.get("era_year_out_of_range", 0), 1)
        self.assertGreaterEqual(kinds.get("close_only_quote", 0), 1)
        years = {item.get("year") for item in result["candidates"]
                 if item["kind"] == "western_year_out_of_range"}
        self.assertIn(901, years)  # id3280 九〇一（明治三四）

    def test_new_checks_do_not_touch_izuno(self):
        targets = [
            IZUNO / "structure.json",
            IZUNO / "popo_blocks.json",
            IZUNO / "tex" / "伊豆の踊子.log",
            IZUNO / "tex" / "伊豆の踊子.tex",
            IZUNO / "md" / "伊豆の踊子.md",
        ]
        epub_files = sorted((IZUNO / "epub").glob("*.epub"))
        targets.extend(epub_files)
        before = {str(path): sha256_of(path) for path in targets}
        for check in ("heading_coverage", "latex_glyph", "cover_guard",
                      "jp_proofread"):
            call_scan(self.ctx, check)
        call_scan(self.ctx, "readability_sample")
        after = {str(path): sha256_of(path) for path in targets}
        self.assertEqual(before, after)


#: qinhan 1733/1734/1735 的真实块文本（真书页码 379/379/380；中间块是同页 OCR 页）
QINHAN_1733_TEXT = "为什么那个时代会出现货币衰退和自然经济发展？大家可以看看东汉年间崔寔的《四民月令》，《四民月令》就已经体现出东汉经济发生了变化。大家知道，五口百亩之家的小农很难自给自足，他们往往需要交换，因此秦汉时代交换是比较活跃的。东汉开始到魏晋南北朝有很多是一个经济单元，“百室合户”“千丁共籍”，是一个比五口之家大得多的小共同体。这个小共同体就完全有可能或者有更多可能是自给自足的。小共同体“百室合户”“千丁共籍”，其中可以生产各种各"
QINHAN_1734_TEXT = "漢\n涿郡崔寔撰\n金谿刷莫濤校\n比立春日食生菜不過多取迎新之意而已乃進漿\n弼以導和氣聚類 正月之朔是謂正且躬率妻孥潔祀祖禰及祀日進\n酒降神畢室宋尊卑無大無小以次列于先祖之前\n子婦曾孫各上椒酒于家長稱觴舉壽頗聚作欣欣\n如也初學記。御覽引此文云元日進椒柏酒椒是\n次第當從小起\n以年少者爲先"
QINHAN_1735_TEXT = "样的产品，因此与外界交往就不那么需要了。"


class ContinuationContextTest(unittest.TestCase):
    """`paragraph_continuation` 的分类面（Task 8 起用真实产物上下文）。

    渲染段落归属只来自正文渲染范围（`_contd_body_scope`）：Stage 1 content_list 与
    structure.json 都必须像真实产物一样在盘上，才能拿到 owner。早先的
    `SimpleNamespace(popo_blocks=...)` 没有 Stage 1，等于"范围不可确定"，
    owner 派生结论一律 review——用它测 normal/real_break 会把不可用当正常。
    """

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self._books = 0

    def scan(self, blocks):
        from bca.scan_tools import _paragraph_continuation_impl
        self._books += 1
        pages = sorted({block["page"] for block in blocks
                        if isinstance(block.get("page"), int)
                        and block["page"] > 0})
        book = build_heading_book(
            Path(self._tmp.name) / "ctx-{}".format(self._books),
            structure={"engine": "hybrid",
                       "metadata": {"title": "段落续写夹具", "language": "zh"},
                       "front_matter": [], "body": [], "back_matter": [],
                       "noise_ranges": [], "toc_entries": [],
                       "popo_blocks_file": "popo_blocks.json"},
            popo=blocks,
            content_list=[{"page_idx": page - 1, "type": "text",
                           "text": "page {}".format(page)} for page in pages])
        return _paragraph_continuation_impl(BcaContext(book), {})

    def block(self, block_id, page, content, kind="text", **extra):
        return {"id": block_id, "page": page, "type": kind,
                "content": content, "level": -1, "contd": -1, **extra}

    def test_declared_link_and_page_edge_are_suspects_not_automatic_merges(self):
        declared = self.block(49, 19, "如果是埋在地里，两", contd=52,
                              bbox=[.1, .8, .9, .91])
        image = self.block(50, 20, None, "image")
        caption = self.block(51, 20, "《史记》书页", "image_caption", image=50)
        next_text = self.block(52, 20, "影印页转录")
        result = self.scan([declared, image, caption, next_text])
        self.assertEqual(result["total"], 1)
        item = result["candidates"][0]
        self.assertEqual(item["classification"], "real_break_suspect")
        self.assertEqual(item["marker"], "declared_contd")
        self.assertEqual(item["next_block"]["id"], 50)
        self.assertEqual([entry["id"] for entry in item["between"]], [50, 51])
        self.assertEqual(item["blocked_by"]["id"], 50)
        self.assertEqual(item["page_gap"], 1)
        self.assertEqual(item["next_text"]["id"], 52)

        edge = self.block(62, 22, "因此，秦汉史研究的史料基本上不太依靠所谓的珍本、善本、孤本、稿本这一类的文献，除非专门做版本校勘，而且版本目录学和史学根", bbox=[.1, .8, .9, .911])
        result = self.scan([edge, self.block(63, 23, None, "image"),
                            self.block(64, 23, None, "image"),
                            self.block(65, 23, "睡虎地秦简")])
        item = result["candidates"][0]
        self.assertEqual(item["classification"], "real_break_suspect")
        self.assertEqual(item["marker"], "page_edge_unterminated")
        self.assertEqual(item["confidence"], "medium")
        self.assertEqual(item["next_text"]["id"], 65)

        result = self.scan([
            self.block(1733, 379, QINHAN_1733_TEXT, contd=1735),
            self.block(1734, 379, QINHAN_1734_TEXT),
            self.block(1735, 380, QINHAN_1735_TEXT),
        ])
        item = result["candidates"][0]
        # 真实成品（qinhan EPUB）：源段与声明目标分属两个 `<p>`，Popo 生产路径没有
        # 第二遍 `<p>` 归并可回捞 → 这是真断段，不是 review（Task 9 纠正旧模型）
        self.assertEqual(item["classification"], "real_break_suspect")
        self.assertEqual(item["next_text"]["id"], 1734)
        self.assertFalse(item["declared_target_matches_next_text"])
        result = self.scan([self.block(1, 1, "未完", contd=999),
                            self.block(2, 2, "相邻正文")])
        self.assertEqual(result["candidates"][0]["classification"], "review")

    def test_only_page_footnote_gap_is_layout_normal(self):
        result = self.scan([
            self.block(1, 10, "尚未说完，", contd=3),
            self.block(2, 10, "① 页脚注", "page_footnote"),
            self.block(3, 11, "下一段继续。"),
        ])
        self.assertEqual(result["total"], 0)
        self.assertEqual(result["counts"]["paragraph_continuation_layout_normal"], 1)

    def test_title_is_chapter_boundary_but_short_text_subheading_is_review(self):
        title = self.block(2, 11, "下一章", "title", level=1)
        result = self.scan([self.block(1, 10, "尚未说完，"), title,
                            self.block(3, 11, "正文")])
        self.assertEqual(result["total"], 0)
        self.assertEqual(result["counts"]["paragraph_continuation_chapter_boundary"], 1)
        result = self.scan([
            self.block(2333, 485, "经济运行机制赋予了——", contd=2340),
            self.block(2334, 485, "⑪ 注文", "page_footnote"),
            self.block(2339, 486, "（3）信贷资本向经营资本转化的趋势。"),
            self.block(2340, 486, "后续正文"),
        ])
        self.assertEqual(result["candidates"][0]["classification"], "review")
        self.assertEqual(result["candidates"][0]["next_text"]["id"], 2339)

    def test_page_edge_title_continuation_stays_review(self):
        source = self.block(
            117, 20, "因此我们必须继续追问这些国家是否已经建立了社",
            bbox=[.078, .73, .919, .915])
        title = self.block(118, 21, "会和政治稳定？", "title", level=2,
                           bbox=[.08, .09, .205, .105])
        result = self.scan([source, title, self.block(119, 21, "下一段正文。")])
        self.assertEqual(result["total"], 1)
        item = result["candidates"][0]
        self.assertEqual(item["marker"], "page_edge_unterminated")
        self.assertEqual(item["classification"], "review")
        self.assertEqual(item["next_block"]["id"], 118)
        self.assertEqual(item["confidence"], "medium")

        for label, text, title_page, bbox in (
                ("complete_english", "This sentence is complete.", 21,
                 [.08, .09, .205, .105]),
                ("mid_page_title", "因此我们必须继续追问这些国家是否已经建立了社", 21,
                 [.08, .30, .205, .315]),
                ("non_adjacent_page", "因此我们必须继续追问这些国家是否已经建立了社", 22,
                 [.08, .09, .205, .105]),
                ("missing_title_bbox", "因此我们必须继续追问这些国家是否已经建立了社", 21,
                 None),
        ):
            with self.subTest(negative=label):
                negative_title = self.block(118, title_page, "合法标题", "title", level=2)
                if bbox is not None:
                    negative_title["bbox"] = bbox
                negative = self.scan([
                    self.block(117, 20, text, bbox=[.078, .73, .919, .915]),
                    negative_title, self.block(119, title_page, "下一段正文。"),
                ])
                self.assertEqual(negative["total"], 0)
                self.assertEqual(
                    negative["counts"]["paragraph_continuation_chapter_boundary"], 1)

    def test_decimal_data_is_not_a_section_boundary(self):
        for text in ("668.72亿元，比上年增长。", "22.9%，出口增长。", "3.2 倍，数据可能低估。"):
            result = self.scan([
                self.block(1, 1, "全国国有单位固定资产投资为", contd=2),
                self.block(2, 2, text),
            ])
            self.assertEqual(result["total"], 0, (text, result["candidates"]))
        result = self.scan([
            self.block(1, 1, "尚未说完", contd=2),
            self.block(2, 2, "3.1 The action principle"),
        ])
        self.assertEqual(result["candidates"][0]["classification"], "review")

    def test_table_lead_in_poetry_and_terminal_page_end_are_not_real_breaks(self):
        result = self.scan([
            self.block(1, 8, "见下表："),
            self.block(2, 8, "<tr><td>1</td></tr>", "table"),
            self.block(3, 8, "表后正文。"),
            self.block(4, 8, "细雨，"),
            self.block(5, 8, "微风。"),
            self.block(6, 8, "段落已经结束。", bbox=[.1, .8, .9, .91]),
            self.block(7, 9, None, "image"),
            self.block(8, 9, "下一页正文"),
        ])
        self.assertFalse([entry for entry in result["candidates"]
                          if entry["classification"] == "real_break_suspect"])
        self.assertGreaterEqual(result["counts"]["paragraph_continuation_layout_normal"], 1)


    def test_declared_mismatch_requires_an_actual_render_break(self):
        from bca.scan_tools import _continuation_context
        blocks = [self.block(1, 1, "未结束", contd=3),
                  self.block(2, 2, "中间正文"), self.block(3, 3, "声明目标")]
        same = _continuation_context(blocks, 0, render_state={
            "owners": {1: "p:1", 3: "p:1"}, "available": True,
            "body_ids": frozenset({1, 2, 3})})
        self.assertEqual(same["classification"], "review")
        different = _continuation_context(blocks, 0, render_state={
            "owners": {1: "p:1", 3: "p:3"}, "available": True,
            "body_ids": frozenset({1, 2, 3})})
        self.assertEqual(different["classification"], "real_break_suspect")
        unavailable = _continuation_context(blocks, 0, render_state={
            "owners": {}, "available": False})
        self.assertEqual(unavailable["classification"], "review")

    def test_visual_lead_in_stays_normal_when_following_text_is_on_next_page(self):
        for kind, content in (("table", "<tr><td>1</td></tr>"), ("image", None)):
            with self.subTest(kind=kind):
                result = self.scan([
                    self.block(1, 8, "见下图：" if kind == "image" else "可得下表："),
                    self.block(2, 8, content, kind),
                    self.block(3, 9, "下一页正文。"),
                ])
                self.assertEqual(result["total"], 0)
                self.assertEqual(result["counts"]["paragraph_continuation_layout_normal"], 1)

    def test_terminal_declaration_short_caption_and_raw_bbox_are_conservative(self):
        for source in (
                self.block(1, 1, "已经结束。", contd=3),
                self.block(1, 1, "《韩非子》书页", bbox=[.1, .8, .9, .91]),
                self.block(1, 1, "像素单位不能猜", bbox=[10, 600, 500, 750]),
        ):
            with self.subTest(source=source["content"]):
                result = self.scan([source, self.block(2, 2, None, "image"),
                                    self.block(3, 2, "下页正文")])
                self.assertTrue(all(entry["classification"] != "real_break_suspect"
                                    for entry in result["candidates"]))

    def test_text_with_heading_level_is_chapter_boundary(self):
        result = self.scan([self.block(1, 1, "尚未说完，"),
                            self.block(2, 2, "小节标题", level=2),
                            self.block(3, 2, "正文")])
        self.assertEqual(result["total"], 0)
        self.assertEqual(result["counts"]["paragraph_continuation_chapter_boundary"], 1)

    def test_default_cap_limits_actionable_candidates_not_normal_layouts(self):
        blocks = []
        for index in range(401):
            blocks.extend([
                self.block(index * 3, 1, "尚未说完，"),
                self.block(index * 3 + 1, 2, None, "image"),
                self.block(index * 3 + 2, 2, "后续正文"),
            ])
        blocks.extend([
            self.block(1200, 1, "正常续写，", contd=1202),
            self.block(1201, 1, "① 页脚注", "page_footnote"),
            self.block(1202, 2, "下段继续"),
        ])
        result = self.scan(blocks)
        self.assertEqual(result["total"], 401)
        self.assertEqual(len(result["candidates"]), 400)
        self.assertTrue(result["truncated"])
        self.assertGreaterEqual(result["counts"]["paragraph_continuation_layout_normal"], 1)


    def test_render_groups_real_qinhan_pages_keep_two_paragraphs(self):
        """真书页码（379/379/380）：中间块另起一段，声明目标进入后者——不能声称三块同段。

        同一组文本在**合成**页码 1/2/3 下才走 `rule_join` 合成一段（见下一条用例）；
        真书页码下 `_rule_merge_ok` 因同页保守不回捞，这正是兄弟用例判
        `real_break_suspect` 的真书形态。旧模型（第二遍 `<p>` 合并）会把 p:1734 并回
        p:1733，本断言即用于证明那一步是虚构的。
        """
        from bca.scan_tools import _contd_render_groups, _contd_render_helpers
        helpers = _contd_render_helpers()
        blocks = [self.block(1733, 379, QINHAN_1733_TEXT, contd=1735),
                  self.block(1734, 379, QINHAN_1734_TEXT),
                  self.block(1735, 380, QINHAN_1735_TEXT)]
        owner, transitions, nodes, groups = _contd_render_groups(
            blocks, helpers, (None, 1))
        self.assertEqual(transitions[1734], "start")
        self.assertEqual(groups, {token: token for token in nodes})
        effective = {key: groups.get(token, token) for key, token in owner.items()}
        self.assertNotEqual(effective[1733], effective[1734])
        self.assertEqual(effective[1735], effective[1734])

    def test_render_groups_synthetic_cross_page_rule_join(self):
        """纯合成跨页样本（页码 1/2/3 是合成设定，不是真书页码）：中间块被规则回捞成同段。"""
        from bca.scan_tools import _contd_render_groups, _contd_render_helpers
        helpers = _contd_render_helpers()
        blocks = [self.block(1, 1, "窗外的雨一直没停，他站在那儿听着，", contd=3),
                  self.block(2, 2, "屋里只剩下钟摆的声音。"),
                  self.block(3, 3, "直到天亮他才离开。")]
        owner, transitions, nodes, groups = _contd_render_groups(
            blocks, helpers, (None, 1))
        # 段末延续标点 + 跨页 → `_rule_merge_ok` 回捞，三块在第一遍就同段
        self.assertEqual(owner, {1: "p:1", 2: "p:1", 3: "p:1"})
        self.assertEqual(transitions[2], "rule_join")
        self.assertEqual(groups, {token: token for token in nodes})

    def test_render_groups_image_hard_boundary_is_two_paragraphs(self):
        """图版仍是 `flush_para` 的段落硬边界：源块与声明目标分属两段。"""
        from bca.scan_tools import _contd_render_groups, _contd_render_helpers
        helpers = _contd_render_helpers()
        blocks = [self.block(1, 1, "未结束", contd=3),
                  self.block(2, 2, None, "image"),
                  self.block(3, 3, "声明目标")]
        owner, transitions, _nodes, groups = _contd_render_groups(
            blocks, helpers, (None, 1))
        self.assertEqual(transitions[2], "element")
        self.assertEqual((owner[1], owner[3]), ("p:1", "p:3"))
        self.assertNotEqual(groups.get(owner[1], owner[1]),
                            groups.get(owner[3], owner[3]))

    def test_visual_lead_in_behind_page_footnote_is_not_suspect(self):
        result = self.scan([
            self.block(356, 20, "请看图四："),
            self.block(357, 20, "① 页脚注", "page_footnote"),
            self.block(358, 21, "<tr><td>1</td></tr>", "table"),
            self.block(359, 22, "后续正文"),
        ])
        self.assertEqual(result["total"], 0)
        self.assertEqual(result["counts"]["paragraph_continuation_layout_normal"], 1)

    def test_terminal_declared_target_in_same_final_paragraph_is_normal(self):
        from bca.scan_tools import _continuation_context
        blocks = [self.block(1, 1, "已经结束。", contd=3),
                  self.block(3, 3, "声明目标")]
        context = _continuation_context(blocks, 0, render_state={
            "available": True, "owners": {1: "p:1", 3: "p:1"},
            "body_ids": frozenset({1, 3})})
        self.assertEqual(context["classification"], "layout_normal")
        # 正文范围不可知（缺 body_ids）时不得凭邻接关系声称同段
        unknown = _continuation_context(blocks, 0, render_state={
            "available": True, "owners": {1: "p:1", 3: "p:1"}})
        self.assertEqual(unknown["classification"], "review")
        # 目标在正文范围外：owner 为空 → 只 review，不自动重连
        outside = _continuation_context(blocks, 0, render_state={
            "available": True, "owners": {1: "p:1"}, "body_ids": frozenset({1})})
        self.assertEqual(outside["classification"], "review")
        self.assertFalse(outside["render_target_in_body"])


if __name__ == "__main__":
    unittest.main(verbosity=2)


class TableStructureTest(unittest.TestCase):
    """C1 新增 readability_scan.table_structure：表格结构体检（只报候选）。"""

    def _ctx(self, directory, table_html):
        structure = {
            "engine": "hybrid",
            "metadata": {"title": "表格测试", "language": "zh"},
            "front_matter": [], "back_matter": [], "noise_ranges": [],
            "toc_entries": [], "toc_source": None,
            "popo_blocks_file": "popo_blocks.json", "tree": {"children": []},
        }
        popo = [{"id": 1, "page": 10, "type": "table", "content": table_html,
                 "bbox": [0.1, 0.1, 0.9, 0.5], "level": -1, "title_level": 0}]
        write_json(directory / "structure.json", structure)
        write_json(directory / "popo_blocks.json", popo)
        return BcaContext(directory)

    def test_colspan_over_header_flagged(self):
        html = ('<table><tr><td>义位</td><td>亲属关系</td><td>性别</td><td>长幼关系</td></tr>'
                '<tr><td>丈夫</td><td colspan="3">(近亲属)+(男性)</td></tr></table>')
        with tempfile.TemporaryDirectory() as td:
            result = call_scan(self._ctx(Path(td), html), "table_structure")
            self.assertTrue(result["ok"], result)
            self.assertIn("table_colspan_over_header", result["counts"])
            self.assertEqual(result["counts"]["table_colspan_over_header"], 1)

    def test_well_formed_table_not_flagged(self):
        html = ('<table><tr><td>义位</td><td>关系</td><td>性别</td></tr>'
                '<tr><td>丈夫</td><td>配偶</td><td>男</td></tr>'
                '<tr><td>妻子</td><td>配偶</td><td>女</td></tr></table>')
        with tempfile.TemporaryDirectory() as td:
            result = call_scan(self._ctx(Path(td), html), "table_structure")
            self.assertTrue(result["ok"], result)
            self.assertEqual(result["total"], 0)

    def test_row_column_mismatch_medium(self):
        html = ('<table><tr><td>a</td><td>b</td><td>c</td><td>d</td></tr>'
                '<tr><td>1</td><td>2</td><td>3</td></tr></table>')
        with tempfile.TemporaryDirectory() as td:
            result = call_scan(self._ctx(Path(td), html), "table_structure")
            self.assertIn("table_row_column_mismatch", result["counts"])
            self.assertEqual(result["candidates"][0]["severity"], "medium")

    def test_empty_column_flagged_medium(self):
        html = ('<table><tr><td>a</td><td>b</td><td>c</td></tr>'
                '<tr><td>1</td><td>2</td><td></td></tr>'
                '<tr><td>3</td><td>4</td><td></td></tr></table>')
        with tempfile.TemporaryDirectory() as td:
            result = call_scan(self._ctx(Path(td), html), "table_structure")
            self.assertIn("table_empty_column", result["counts"])

    def test_merged_header_not_flagged(self):
        html = ('<table><tr><td colspan="2">单数</td><td>复数</td></tr>'
                '<tr><td>阳性</td><td>中性</td><td>阴性</td></tr></table>')
        with tempfile.TemporaryDirectory() as td:
            result = call_scan(self._ctx(Path(td), html), "table_structure")
            self.assertEqual(result["total"], 0)

    def test_real_hanyu_p70_table_flagged(self):
        hanyu = REPO_ROOT / "_regress/agent-runs/bca-b-001/hanyu"
        if not (hanyu / "popo_blocks.json").is_file():
            self.skipTest("hanyu 工作区不存在")
        result = call_scan(BcaContext(hanyu), "table_structure", max_candidates=100)
        self.assertTrue(result["ok"], result)
        hits = [c for c in result["candidates"] if c.get("page") == 70]
        self.assertTrue(hits, "p70 亲属词表应被 table_structure 报出")
        self.assertEqual(hits[0]["severity"], "high")


class CoverSourceFallbackTest(unittest.TestCase):
    """C5-G12：cover_guard 源图候选扩查 md/tex/epub images（不再只查 workdir/run_dir）。"""

    def _book(self, root, with_source):
        work = root / "book"
        work.mkdir(parents=True)
        structure = {
            "engine": "hybrid", "popo_blocks_file": "popo_blocks.json",
            "metadata": {"title": "封面源测试", "language": "zh"},
            "front_matter": [], "back_matter": [], "noise_ranges": [],
            "toc_entries": [], "toc_source": None, "tree": {"children": []},
        }
        write_json(work / "structure.json", structure)
        write_json(work / "popo_blocks.json", [])
        # 三格式都引用封面；只有 md/images/cover.jpg 存在
        (work / "md" / "images").mkdir(parents=True)
        make_epub(work / "epub" / "book.epub",
                  body_xhtml=u"<html><body><p>x</p></body></html>",
                  entries={"EPUB/content.opf": (
                      '<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf">'
                      '<metadata><meta name="cover" content="cover"/></metadata>'
                      '<manifest><item id="cover" href="images/cover.jpg" '
                      'media-type="image/jpeg"/></manifest></package>'),
                      "EPUB/images/cover.jpg": u"x"})
        (work / "md" / "book.md").write_text("![封面](images/cover.jpg)\n正文\n", encoding="utf-8")
        (work / "md" / "images" / "cover.jpg").write_bytes(b"x")
        (work / "tex" / "book.tex").write_text(
            "\\includegraphics{images/cover.jpg}\n", encoding="utf-8")
        (work / "tex" / "images").mkdir(parents=True)
        (work / "tex" / "images" / "cover.jpg").write_bytes(b"x")
        return work

    def test_md_images_cover_counts_as_source(self):
        with tempfile.TemporaryDirectory() as td:
            work = self._book(Path(td), True)
            result = call_scan(BcaContext(work), "cover_guard")
            self.assertTrue(result["ok"], result)
            self.assertNotIn("cover_missing_source", result["counts"])
            self.assertTrue(result["scope"]["source_image"])
