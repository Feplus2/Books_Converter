#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_exam_readability_prop.py —— C6 可读性 prop 回归。

覆盖：
- 合成书（popo/structure）: 上限内 pass；候选超上限 count_regression fail；
- high 候选 forbidden_severity fail（latex_glyph 缺字 log）；
- prop 文件缺失/坏 JSON -> error 报告（pass=False，不抛）；
- 只读：调用前后产物 sha256 不变；
- 真实 izuno prop：exam/props/izuno.json 跑 bca-b-001/izuno 必须 pass（存在才跑）。
"""

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from exam.readability_prop import run_prop  # noqa: E402

STRUCTURE = {
    "engine": "hybrid",
    "metadata": {"title": "可读性 prop 测试书", "language": "zh"},
    "front_matter": [], "back_matter": [], "noise_ranges": [],
    "toc_entries": [], "toc_source": None,
    "popo_blocks_file": "popo_blocks.json",
    "tree": {"children": []},
}


def write_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")


def make_book(root, popo=None, name="propbook"):
    base = root / name
    base.mkdir(parents=True)
    write_json(base / "structure.json", STRUCTURE)
    blocks = popo if popo is not None else [{
        "id": 1, "page": 1, "type": "text",
        "content": "这是完整的一句话，没有跨块断段。", "level": -1}]
    write_json(base / "popo_blocks.json", blocks)
    return base


def make_prop(root, checks, name="prop.json", forbidden=None, allowed_high=None):
    path = root / name
    data = {"book": "propbook", "checks": checks,
            "forbidden_severities": forbidden or ["high"]}
    if allowed_high is not None:
        data["allowed_high"] = allowed_high
    write_json(path, data)
    return path


class ReadabilityPropTest(unittest.TestCase):

    def test_within_limits_passes(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            book = make_book(root)
            prop = make_prop(root, {"paragraph_continuation": {"max_total": 0}})
            report = run_prop(book, prop=prop)
            self.assertTrue(report["pass"], report)
            self.assertEqual(report["findings"], [])
            self.assertEqual(report["book"], "propbook")

    def test_count_over_limit_fails(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            popo = [{"id": 1, "page": 1, "type": "text",
                     "content": "第一段没有结束、", "level": -1},
                    {"id": 2, "page": 1, "type": "text",
                     "content": "第二段接着写完整。", "level": -1}]
            book = make_book(root, popo=popo)
            prop = make_prop(root, {"paragraph_continuation": {"max_total": 0}})
            report = run_prop(book, prop=prop)
            self.assertFalse(report["pass"], report)
            kinds = [f["kind"] for f in report["findings"]]
            self.assertIn("count_regression", kinds)

    def test_high_candidate_forbidden(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            book = make_book(root)
            (book / "tex").mkdir()
            (book / "tex" / "book.log").write_text(
                "Missing character: There is no X in font lmroman12-regular!\n",
                encoding="utf-8")
            (book / "tex" / "book.tex").write_text("正文\n", encoding="utf-8")
            prop = make_prop(root, {"latex_glyph": {"max_total": 0}})
            report = run_prop(book, prop=prop)
            self.assertFalse(report["pass"], report)
            self.assertIn("forbidden_severity",
                          [f["kind"] for f in report["findings"]])
            self.assertIn("latex_glyph",
                          [f["check"] for f in report["findings"]])

    def test_allowed_high_skips_known_false_positive(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            book = make_book(root)
            (book / "tex").mkdir()
            (book / "tex" / "book.log").write_text(
                "Missing character: There is no X in font lmroman12-regular!\n",
                encoding="utf-8")
            (book / "tex" / "book.tex").write_text("正文\n", encoding="utf-8")
            prop = make_prop(
                root, {"latex_glyph": {"max_total": 1}},
                allowed_high=[{"check": "latex_glyph",
                               "kind": "missing_glyph", "page": None}])
            report = run_prop(book, prop=prop)
            self.assertTrue(report["pass"], report)
            self.assertEqual(len(report["allowed_high"]), 1)

    def test_missing_prop_is_error_report(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            book = make_book(root)
            report = run_prop(book, prop=root / "missing.json")
            self.assertFalse(report["pass"])
            self.assertIn("error", report)

    def test_read_only(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            book = make_book(root)
            prop = make_prop(root, {"paragraph_continuation": {"max_total": 0}})
            targets = [book / "popo_blocks.json", book / "structure.json"]
            before = {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in targets}
            run_prop(book, prop=prop)
            after = {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in targets}
            self.assertEqual(before, after)

    def test_real_izuno_prop_passes(self):
        izuno = REPO_ROOT / "_regress/agent-runs/bca-b-001/izuno"
        prop = REPO_ROOT / "exam/props/izuno.json"
        if not (izuno / "popo_blocks.json").is_file():
            self.skipTest("izuno 工作区不存在")
        report = run_prop(izuno, prop=prop)
        self.assertTrue(report["pass"], report)
        self.assertEqual(report["findings"], [])


if __name__ == "__main__":
    unittest.main()