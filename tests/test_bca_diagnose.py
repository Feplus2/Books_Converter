# -*- coding: utf-8 -*-
"""tests/test_bca_diagnose.py — diagnose / verify 两个诊断验收工具的测试。

第 5 场工具治理审计结论：两者输入/生命周期不同（诊断扫 workdir；验对比 before/after
报告），参数零重叠，保持两个独立工具（不合成 exam(action=...)）。
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from bca.context import BcaContext, BcaError  # noqa: E402
from bca.registry import call_tool  # noqa: E402
import bca.diagnose_tools  # noqa: E402,F401  （import 触发注册）


def _write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def _make_book(root, blocks, structure_extra=None):
    work = root / "book"
    _write_json(work / "structure.json", {
        "engine": "hybrid",
        "popo_blocks_file": "popo_blocks.json",
        "metadata": {"title": "测试书", "language": "zh"},
        "front_matter": [],
        "body": [],
        "back_matter": [],
        "noise_ranges": [],
        "toc_entries": [{"text": "第一章", "level": 1, "page": 1}],
        **(structure_extra or {}),
    })
    _write_json(work / "popo_blocks.json", blocks)
    (work / "epub").mkdir(parents=True, exist_ok=True)
    return work


class DiagnoseTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        blocks = [
            {"id": 1, "page": 1, "type": "title", "level": 1, "content": "第一章 测试"},
            {"id": 2, "page": 1, "type": "text", "level": -1,
             "content": "公式残留 $\\frac{1}{2}$ 标记"},
            {"id": 3, "page": 2, "type": "text", "level": -1, "content": "正文二"},
            {"id": 4, "page": 2, "type": "text", "level": -1, "content": "正文三"},
        ]
        self.work = _make_book(self.root, blocks)
        self.ctx = BcaContext(self.work, run_dir=self.root / "run")

    def tearDown(self):
        self.tmp.cleanup()

    def test_diagnose_finds_marker_leak(self):
        result = call_tool("diagnose", {}, self.ctx)
        self.assertTrue(result["ok"], result)
        self.assertGreaterEqual(result["total"], 1)
        checks = [f["check"] for f in result["findings"]]
        self.assertIn("marker_leak", checks)
        finding = result["findings"][checks.index("marker_leak")]
        self.assertEqual(finding["category"], "加工损伤")
        self.assertEqual(finding["action"], "fix")
        self.assertIn("evidence_source", finding)
        self.assertEqual(result["source_text_policy"], "conservative")

    def test_diagnose_global_summary(self):
        result = call_tool("diagnose", {"include_global": True}, self.ctx)
        self.assertTrue(result["ok"], result)
        g = result["global"]
        self.assertEqual(g["engine"], "hybrid")
        self.assertEqual(g["popo_blocks"], 4)
        self.assertEqual(g["popo_pages"], 2)
        self.assertEqual(g["toc_entries"], 1)
        self.assertIn("block_type_counts", g)
        # 2*5 chars? "正文二"/"正文三" 各 3 字 < 20 → low_text_pages 含 2
        self.assertIn(2, g["low_text_pages"])

    def test_diagnose_policy_invalid(self):
        result = call_tool("diagnose", {"source_text_policy": "yolo"}, self.ctx)
        self.assertFalse(result["ok"])
        self.assertIn("source_text_policy", result["error"])

    def test_unknown_param_rejected(self):
        result = call_tool("diagnose", {"nope": 1}, self.ctx)
        self.assertFalse(result["ok"])
        self.assertIn("未知参数", result["error"])

    def test_diagnose_rejects_verify_params(self):
        # 契约收紧：diagnose 不接受 verify 的参数（未知参数一律拒绝）
        result = call_tool("diagnose", {"before": "x.json"}, self.ctx)
        self.assertFalse(result["ok"])
        self.assertIn("未知参数", result["error"])
        self.assertIn("before", result["error"])

    def test_diagnose_rejects_bad_global_flag(self):
        result = call_tool("diagnose", {"include_global": "yes"}, self.ctx)
        self.assertFalse(result["ok"])
        self.assertIn("include_global", result["error"])


def _report(toc_results, prop_findings=None, recall_median=1.0, recall_p10=1.0,
            recall_pages=None):
    pages = recall_pages or [{"page": 1, "recall": 1.0, "verdict": "pass"}]
    return {
        "kind": "exam_run",
        "book": "b",
        "headline": {},
        "toc": {"kind": "toc_exam", "results": toc_results,
                "summary": {"pass": 0, "fail": 0}},
        "prop": {"kind": "prop_checks", "findings": prop_findings or [],
                 "counts": {}, "total": 0},
        "recall": {"kind": "text_recall", "results": pages,
                   "recall_median": recall_median, "recall_p10": recall_p10,
                   "summary": {}, "pages_graded": len(pages)},
    }


class VerifyTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.work = _make_book(self.root, [{"id": 1, "page": 1, "type": "text",
                                           "level": -1, "content": "x"}])
        self.run = self.root / "run"
        self.ctx = BcaContext(self.work, run_dir=self.run)

    def tearDown(self):
        self.tmp.cleanup()

    def _write(self, name, data):
        _write_json(self.run / name, data)

    def test_verify_accepts_fixed_question(self):
        before = _report([
            {"id": "q1", "verdict": "fail", "text": "A", "expect_page": 1},
            {"id": "q2", "verdict": "pass", "text": "B", "expect_page": 2},
        ])
        after = _report([
            {"id": "q1", "verdict": "pass", "text": "A", "expect_page": 1},
            {"id": "q2", "verdict": "pass", "text": "B", "expect_page": 2},
        ])
        self._write("report_before.json", before)
        self._write("report_after.json", after)
        result = call_tool("verify", {}, self.ctx)
        self.assertTrue(result["ok"], result)
        self.assertTrue(result["accepted"], result)
        self.assertEqual(result["toc_fixed"], ["q1"])
        self.assertEqual(result["verdict"], "IMPROVED")

    def test_verify_rejects_diagnose_params(self):
        result = call_tool("verify", {"include_global": True}, self.ctx)
        self.assertFalse(result["ok"])
        self.assertIn("未知参数", result["error"])
        self.assertIn("include_global", result["error"])

    def test_verify_require_fixed_false_accepts_no_change(self):
        before = _report([])
        after = _report([])
        self._write("report_before.json", before)
        self._write("report_after.json", after)
        strict = call_tool("verify", {}, self.ctx)
        self.assertTrue(strict["ok"], strict)
        self.assertFalse(strict["accepted"], "NO_CHANGE 默认不算通过")
        loose = call_tool("verify", {"require_fixed": False}, self.ctx)
        self.assertTrue(loose["ok"], loose)
        self.assertNotIn("action", loose)

    def test_verify_rejects_broken_question(self):
        before = _report([
            {"id": "q1", "verdict": "pass", "text": "A", "expect_page": 1},
        ])
        after = _report([
            {"id": "q1", "verdict": "fail", "text": "A", "expect_page": 1},
        ])
        self._write("report_before.json", before)
        self._write("report_after.json", after)
        result = call_tool("verify", {}, self.ctx)
        self.assertTrue(result["ok"], result)
        self.assertFalse(result["accepted"])
        self.assertEqual(result["verdict"], "REGRESSION")

    def test_verify_missing_after_report(self):
        self._write("report_before.json", _report([]))
        result = call_tool("verify", {}, self.ctx)
        self.assertFalse(result["ok"])
        self.assertIn("after", result["error"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
