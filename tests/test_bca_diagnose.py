# -*- coding: utf-8 -*-
"""tests/test_bca_diagnose.py — diagnose / verify 两个诊断验收工具的测试。

第 5 场工具治理审计结论：两者输入/生命周期不同（诊断扫 workdir；验对比 before/after
报告），保持两个独立工具。diagnose 的可选领域门与 verify 共用页图证据。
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
    _write_json(work / "paddleocr" / "baci_content_list.json", [])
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

    def test_quality_gate_is_opt_in(self):
        self.assertNotIn("quality_gate", call_tool("diagnose", {}, self.ctx))
        result = call_tool("diagnose", {"include_quality_gate": True}, self.ctx)
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["quality_gate"]["status"], "pass")
        self.assertNotIn("accepted", result)
        self.assertFalse((self.ctx.run_dir / "report_before.json").exists())

    def test_quality_gate_rejects_bad_flag_and_unrequested_evidence(self):
        for params in ({"include_quality_gate": "yes"}, {"domain_evidence": []},
                       {"include_quality_gate": False, "domain_evidence": []}):
            with self.subTest(params=params):
                result = call_tool("diagnose", params, self.ctx)
                self.assertFalse(result["ok"], result)

    def test_quality_gate_failure_is_reported(self):
        from unittest.mock import patch
        with patch("bca.diagnose_tools._quality_gate", side_effect=BcaError("test gate unavailable")):
            result = call_tool("diagnose", {"include_quality_gate": True}, self.ctx)
        self.assertFalse(result["ok"], result)
        self.assertIn("test gate unavailable", result["error"])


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


# ── verify 三域质量门（Task 2）────────────────────────────────

def _binding(marker_block_id, marker, note_block_id, page=1):
    return {"marker_block_id": marker_block_id, "page": page, "marker": marker,
            "note_block_id": note_block_id, "confidence": "high",
            "evidence": {"kind": "same_page", "detail": "test"}}


FOOTNOTE_BLOCKS = [
    {"id": 1, "page": 1, "type": "text", "level": -1, "content": "正文①。"},
    {"id": 2, "page": 1, "type": "page_footnote", "level": -1,
     "content": "共享注文内容（无开头编号）。"},
    {"id": 3, "page": 1, "type": "text", "level": -1, "content": "正文②。"},
]


class VerifyQualityGateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.run = self.root / "run"
        self.run.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def _book(self, blocks, bindings=None):
        work = _make_book(self.root, blocks)
        (work / "footnote_bindings.json").unlink(missing_ok=True)
        if bindings is not None:
            _write_json(work / "footnote_bindings.json",
                        {"version": 1, "bindings": bindings,
                         "unbound": [], "notes_unreferenced": []})
        self.work = work
        self.ctx = BcaContext(work, run_dir=self.run)
        return work

    def _write(self, name, data):
        _write_json(self.run / name, data)

    def _fixed_reports(self):
        self._write("report_before.json", _report([
            {"id": "q1", "verdict": "fail", "text": "A", "expect_page": 1}]))
        self._write("report_after.json", _report([
            {"id": "q1", "verdict": "pass", "text": "A", "expect_page": 1}]))

    def _no_change_reports(self):
        self._write("report_before.json", _report([]))
        self._write("report_after.json", _report([]))

    def _artifact(self, data=None, name="p001.png"):
        import fitz
        path = self.run / "evidence" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with fitz.open() as doc:
            page = doc.new_page(width=120, height=120)
            page.insert_text((10, 30), "footnote evidence")
            page.get_pixmap().save(path)
        content = path.read_bytes()
        self.assertTrue(content.startswith(b"\x89PNG\r\n\x1a\n"))
        return "evidence/" + name, hashlib.sha256(content).hexdigest()

    def _evidence(self, kind, block_id, action, note_block_id=None, **overrides):
        path, sha = self._artifact()
        item = {"kind": kind, "block_id": block_id, "action": action,
                "page": 1, "path": path, "sha256": sha}
        if note_block_id is not None:
            item["note_block_id"] = note_block_id
        item.update(overrides)
        return item

    def _gate(self, result):
        self.assertTrue(result["ok"], result.get("error"))
        return result["quality_gate"]

    def test_empty_domains_pass_and_keep_original_acceptance(self):
        self._book([{"id": 1, "page": 1, "type": "text", "level": -1,
                     "content": "x"}])
        self._fixed_reports()
        result = call_tool("verify", {}, self.ctx)
        gate = self._gate(result)
        self.assertEqual(gate["status"], "pass")
        self.assertEqual(gate["issues"], [])
        self.assertEqual(gate["accepted_exceptions"], [])
        self.assertTrue(result["accepted"])

    def test_no_change_still_not_accepted_but_gate_passes(self):
        self._book([{"id": 1, "page": 1, "type": "text", "level": -1,
                     "content": "x"}])
        self._no_change_reports()
        strict = call_tool("verify", {}, self.ctx)
        self.assertEqual(self._gate(strict)["status"], "pass")
        self.assertFalse(strict["accepted"])
        loose = call_tool("verify", {"require_fixed": False}, self.ctx)
        self.assertEqual(self._gate(loose)["status"], "pass")
        self.assertTrue(loose["accepted"])

    def test_note_multi_source_pending_then_shared_note_evidence_passes(self):
        self._numbered_shared_book()
        pending = call_tool("verify", {}, self.ctx)
        gate = self._gate(pending)
        self.assertEqual(gate["status"], "pending_evidence")
        self.assertFalse(pending["accepted"])
        kinds = [issue["kind"] for issue in gate["unresolved"]]
        self.assertIn("note_multi_source", kinds)
        issue = [item for item in gate["unresolved"]
                 if item["kind"] == "note_multi_source"][0]
        self.assertEqual(issue["note_block_id"], 2)
        self.assertEqual(sorted(issue["marker_block_ids"]), [1, 3])
        self.assertEqual(issue["block_id"], 1)
        self.assertEqual(issue["note_page"], 1)

        evidence = [self._evidence("footnote_shared", block_id, "shared_note",
                                   note_block_id=2, page=1) for block_id in (1, 3)]
        resolved = call_tool("verify", {"domain_evidence": evidence}, self.ctx)
        gate = self._gate(resolved)
        self.assertEqual(gate["status"], "pass")
        self.assertTrue(resolved["accepted"])
        self.assertEqual(len(gate["accepted_exceptions"]), 1)
        self.assertEqual(gate["accepted_exceptions"][0]["kind"],
                         "note_multi_source")

    def test_diagnose_runs_same_pending_gate_without_exam_reports(self):
        self._numbered_shared_book()
        expected = self._gate(call_tool("verify", {}, self.ctx))
        (self.run / "report_before.json").unlink()
        (self.run / "report_after.json").unlink()
        before = {p.relative_to(self.work): hashlib.sha256(p.read_bytes()).hexdigest()
                  for p in self.work.rglob("*") if p.is_file()}
        result = call_tool("diagnose", {"include_quality_gate": True}, self.ctx)
        self.assertEqual(self._gate(result), expected)
        self.assertEqual(result["quality_gate"]["status"], "pending_evidence")
        self.assertNotIn("accepted", result)
        after = {p.relative_to(self.work): hashlib.sha256(p.read_bytes()).hexdigest()
                 for p in self.work.rglob("*") if p.is_file()}
        self.assertEqual(before, after)
        self.assertFalse((self.run / "report_before.json").exists())

    def test_diagnose_applies_same_page_evidence_contract(self):
        self._numbered_shared_book()
        evidence = [self._evidence("footnote_shared", block_id, "shared_note",
                                   note_block_id=2) for block_id in (1, 3)]
        params = {"include_quality_gate": True, "domain_evidence": evidence}
        result = call_tool("diagnose", params, self.ctx)
        self.assertEqual(self._gate(result)["status"], "pass")
        evidence[0]["page"] = 2
        wrong_page = call_tool("diagnose", params, self.ctx)
        self.assertEqual(self._gate(wrong_page)["status"], "pending_evidence")
        evidence[0]["sha256"] = "0" * 64
        wrong_hash = call_tool("diagnose", params, self.ctx)
        self.assertFalse(wrong_hash["ok"], wrong_hash)

    def _numbered_shared_book(self):
        self._book([
            {"id": 1, "page": 1, "type": "text", "level": -1, "content": "前文②。"},
            {"id": 2, "page": 1, "type": "page_footnote", "level": -1,
             "content": "② 两个位置共同引用的注文。"},
            {"id": 3, "page": 1, "type": "text", "level": -1, "content": "后文②。"},
        ], bindings=[_binding(1, "②", 2), _binding(3, "②", 2)])
        self._fixed_reports()

    def _verify_with_shared_slots(self, slots):
        self._book([
            {"id": 1, "page": 1, "type": "text", "level": -1,
             "content": "前一处①与后一处②共同指向合注。"},
            {"id": 2, "page": 1, "type": "page_footnote", "level": -1,
             "content": "两处引用共享的注文（无编号）。"},
        ], bindings=[_binding(1, "①", 2), _binding(1, "②", 2)])
        self._fixed_reports()
        audit = call_tool("footnote_audit", {}, self.ctx)
        finding = next(row for row in audit["findings"]
                       if row["kind"] == "note_multi_source")
        finding["marker_slots"] = slots
        original = bca.diagnose_tools._load_footnote_audit
        bca.diagnose_tools._load_footnote_audit = lambda: lambda ctx, params: audit
        try:
            evidence = [self._evidence("footnote_shared", 1, "shared_note",
                                       note_block_id=2, marker=marker)
                        for marker in ("①", "②")]
            return call_tool("verify", {"domain_evidence": evidence}, self.ctx)
        finally:
            bca.diagnose_tools._load_footnote_audit = original

    def test_shared_note_missing_marker_never_falls_back_to_block_evidence(self):
        result = self._verify_with_shared_slots([
            {"block_id": 1, "marker": None, "page": 1, "note_number_status": "unnumbered"},
            {"block_id": 1, "marker": "②", "page": 1, "note_number_status": "unnumbered"},
        ])
        issue = next(item for item in self._gate(result)["unresolved"]
                     if item["kind"] == "note_multi_source")
        self.assertFalse(result["accepted"])
        self.assertTrue(any(row.get("marker_slot_invalid")
                            for row in issue["claimants_pending_evidence"]))

    def test_shared_note_empty_slots_keeps_action_hint(self):
        result = self._verify_with_shared_slots([])
        issue = next(item for item in self._gate(result)["unresolved"]
                     if item["kind"] == "note_multi_source")
        self.assertEqual(issue["status"], "pending_evidence")
        self.assertEqual(issue["required_action"], ["shared_note"])

    def test_shared_note_all_claimants_with_page_evidence_passes(self):
        self._numbered_shared_book()
        evidence = [self._evidence("footnote_shared", block_id, "shared_note",
                                   note_block_id=2) for block_id in (1, 3)]
        result = call_tool("verify", {"domain_evidence": evidence}, self.ctx)
        gate = self._gate(result)
        self.assertEqual(gate["status"], "pass")
        exception = next(item for item in gate["accepted_exceptions"]
                         if item["kind"] == "note_multi_source")
        self.assertEqual(sorted(exception["claimant_evidence"]), ["1:②", "3:②"])

    def test_shared_note_one_claimant_evidence_does_not_clear_other(self):
        self._numbered_shared_book()
        evidence = self._evidence("footnote_shared", 1, "shared_note", note_block_id=2)
        result = call_tool("verify", {"domain_evidence": [evidence]}, self.ctx)
        issue = next(item for item in self._gate(result)["unresolved"]
                     if item["kind"] == "note_multi_source")
        self.assertEqual(issue["status"], "pending_evidence")
        self.assertEqual(issue["claimants_pending_evidence"],
                         [{"block_id": 3, "marker": "②", "page": 1}])
        self.assertEqual(sorted(issue["claimant_evidence"]), ["1:②"])

    def test_shared_note_same_block_slots_require_distinct_marker_evidence(self):
        self._book([
            {"id": 1, "page": 1, "type": "text", "level": -1,
             "content": "前一处①与后一处②共同指向合注。"},
            {"id": 2, "page": 1, "type": "page_footnote", "level": -1,
             "content": "两处引用共享的注文（无编号）。"},
        ], bindings=[_binding(1, "①", 2), _binding(1, "②", 2)])
        self._fixed_reports()
        one = self._evidence("footnote_shared", 1, "shared_note",
                             note_block_id=2, marker="①")
        partial = call_tool("verify", {"domain_evidence": [one]}, self.ctx)
        issue = next(item for item in self._gate(partial)["unresolved"]
                     if item["kind"] == "note_multi_source")
        self.assertEqual(issue["claimants_pending_evidence"],
                         [{"block_id": 1, "marker": "②", "page": 1}])
        self.assertEqual(sorted(issue["claimant_evidence"]), ["1:①"])
        both = [one, self._evidence("footnote_shared", 1, "shared_note",
                                    note_block_id=2, marker="②")]
        resolved = call_tool("verify", {"domain_evidence": both}, self.ctx)
        gate = self._gate(resolved)
        self.assertEqual(gate["status"], "pass")
        exception = next(item for item in gate["accepted_exceptions"]
                         if item["kind"] == "note_multi_source")
        self.assertEqual(sorted(exception["claimant_evidence"]), ["1:①", "1:②"])

    def test_shared_note_mixed_mismatch_and_missing_reports_both_actions(self):
        blocks = [dict(FOOTNOTE_BLOCKS[0]),
                  dict(FOOTNOTE_BLOCKS[1], content="① 第一处注文。"),
                  dict(FOOTNOTE_BLOCKS[2])]
        self._book(blocks, bindings=[_binding(1, "①", 2), _binding(3, "②", 2)])
        self._fixed_reports()
        evidence = self._evidence("footnote_shared", 1, "shared_note",
                                  note_block_id=2, marker="①")
        result = call_tool("verify", {"domain_evidence": [evidence]}, self.ctx)
        issue = next(item for item in self._gate(result)["unresolved"]
                     if item["kind"] == "note_multi_source")
        self.assertEqual(issue["required_action"], ["fix_data", "shared_note"])

    def test_shared_note_number_mismatch_cannot_be_evidence_exempted(self):
        blocks = [dict(FOOTNOTE_BLOCKS[0]),
                  dict(FOOTNOTE_BLOCKS[1], content="① 第一处注文。"),
                  dict(FOOTNOTE_BLOCKS[2])]
        self._book(blocks, bindings=[_binding(1, "①", 2), _binding(3, "②", 2)])
        self._fixed_reports()
        evidence = [self._evidence("footnote_shared", block_id, "shared_note",
                                   note_block_id=2) for block_id in (1, 3)]
        result = call_tool("verify", {"domain_evidence": evidence}, self.ctx)
        issue = next(item for item in self._gate(result)["unresolved"]
                     if item["kind"] == "note_multi_source")
        self.assertEqual(issue["status"], "pending_evidence")
        self.assertEqual(issue["claimant_number_mismatches"],
                         [{"block_id": 3, "marker": "②", "page": 1}])
        self.assertEqual(issue["required_action"], ["fix_data"])
        self.assertNotIn("claimants_pending_evidence", issue)
        self.assertEqual(sorted(issue["claimant_evidence"]), ["1:①"])

    def test_multi_source_with_wrong_note_evidence_stays_pending(self):
        self._book(FOOTNOTE_BLOCKS, bindings=[
            _binding(1, "①", 2), _binding(3, "②", 2)])
        self._fixed_reports()
        evidence = self._evidence("footnote_shared", 1, "shared_note",
                                  note_block_id=99, page=1)
        result = call_tool("verify", {"domain_evidence": [evidence]}, self.ctx)
        self.assertEqual(self._gate(result)["status"], "pending_evidence")

    def test_multi_source_forged_hash_rejected(self):
        self._book(FOOTNOTE_BLOCKS, bindings=[
            _binding(1, "①", 2), _binding(3, "②", 2)])
        self._fixed_reports()
        evidence = self._evidence("footnote_shared", 1, "shared_note",
                                  note_block_id=2, sha256="0" * 64)
        result = call_tool("verify", {"domain_evidence": [evidence]}, self.ctx)
        self.assertFalse(result["ok"])
        self.assertTrue(result.get("needs_human"))
        self.assertIn("哈希", result["error"])

    def test_unbound_marker_pending_and_not_a_marker_evidence(self):
        self._book([{"id": 1, "page": 1, "type": "text", "level": -1,
                     "content": "正文①。"}])
        self._fixed_reports()
        pending = call_tool("verify", {}, self.ctx)
        self.assertEqual(self._gate(pending)["status"], "pending_evidence")
        self.assertIn("unbound_marker",
                      [issue["kind"] for issue in pending["quality_gate"]["unresolved"]])

        evidence = self._evidence("not_a_marker", 1, "not_a_marker", page=1)
        resolved = call_tool("verify", {"domain_evidence": [evidence]}, self.ctx)
        self.assertEqual(self._gate(resolved)["status"], "pass")
        self.assertTrue(resolved["accepted"])

    def test_dangling_binding_fails_even_when_exam_improved(self):
        self._book([{"id": 1, "page": 1, "type": "text", "level": -1,
                     "content": "正文①。"}],
                   bindings=[_binding(1, "①", 999)])
        self._fixed_reports()
        result = call_tool("verify", {}, self.ctx)
        gate = self._gate(result)
        self.assertEqual(gate["status"], "fail")
        self.assertFalse(result["accepted"])
        self.assertIn("binding_note_block_missing",
                      [issue["kind"] for issue in gate["unresolved"]])

    def test_text_target_binding_not_note_like_fails_without_excuse(self):
        self._book([
            {"id": 1, "page": 1, "type": "text", "level": -1, "content": "正文①。"},
            {"id": 2, "page": 1, "type": "text", "level": -1, "content": "1. 注文"},
        ], bindings=[_binding(1, "①", 2)])
        self._fixed_reports()
        evidence = self._evidence("footnote_shared", 1, "shared_note",
                                  note_block_id=2, page=1)
        result = call_tool("verify", {"domain_evidence": [evidence]}, self.ctx)
        gate = self._gate(result)
        self.assertEqual(gate["status"], "fail")
        self.assertFalse(result["accepted"])
        self.assertIn("binding_note_not_note_like",
                      [issue["kind"] for issue in gate["unresolved"]])

    def test_contd_dangling_fails(self):
        self._book([{"id": 1, "page": 1, "type": "text", "level": -1,
                     "content": "第一段结束。", "contd": 999}])
        self._fixed_reports()
        result = call_tool("verify", {}, self.ctx)
        gate = self._gate(result)
        self.assertEqual(gate["status"], "fail")
        self.assertFalse(result["accepted"])
        self.assertIn("contd_dangling",
                      [issue["kind"] for issue in gate["unresolved"]])

    def test_contd_blocked_requires_actual_resolution_not_an_action_claim(self):
        self._book([{"id": 1, "page": 1, "type": "text", "level": -1,
                     "content": "第一段结束。", "contd": 1}])
        self._fixed_reports()
        pending = call_tool("verify", {}, self.ctx)
        self.assertEqual(self._gate(pending)["status"], "pending_evidence")

        evidence = self._evidence("contd", 1, "merge", page=1)
        still_blocked = call_tool("verify", {"domain_evidence": [evidence]}, self.ctx)
        self.assertEqual(self._gate(still_blocked)["status"], "pending_evidence")
        self.assertFalse(still_blocked["accepted"])
        self.assertFalse(self._gate(still_blocked)["accepted_exceptions"])

        fixed = call_tool("popo_update", {
            "edits": [{"id": 1, "set": {"contd": -1}}],
            "reason": "页图确认这是完整段落，清掉错误自指", "evidence": "合成页图反例",
            "dry_run": False}, self.ctx)
        self.assertTrue(fixed["ok"], fixed)
        resolved = call_tool("verify", {}, self.ctx)
        self.assertEqual(self._gate(resolved)["status"], "pass")
        self.assertTrue(resolved["accepted"])

    def test_contd_unsupported_can_be_kept_with_page_evidence(self):
        import bca.diagnose_tools as diagnose_tools
        self._book([{"id": 1, "page": 1, "type": "text", "level": -1,
                     "content": "完整段落。", "contd": 2},
                    {"id": 2, "page": 2, "type": "text", "level": -1,
                     "content": "另一个独立段落。"}])
        original = diagnose_tools._load_readability_scan
        diagnose_tools._load_readability_scan = lambda: lambda ctx, params: {
            "results": {"contd_chain": {"candidates": [{
                "kind": "unsupported", "block_id": 1, "page": 1, "contd": 2,
                "next_page": 2, "why": "完整句末", "target_found": True}]},
                        "paragraph_continuation": {
                            "scope": {"render_model": "test"}, "candidates": []}}}
        try:
            found, _ = diagnose_tools._contd_gate(self.ctx, {})
            self.assertEqual(found[0]["kind"], "contd_unsupported")
            evidence = self._evidence("contd", 1, "keep", page=1, target_block_id=2)
            index = diagnose_tools._evidence_index(self.ctx, [evidence])
            found, exceptions = diagnose_tools._contd_gate(self.ctx, index)
            self.assertFalse(found)
            self.assertEqual(exceptions[0]["status"], "accepted_exception")
        finally:
            diagnose_tools._load_readability_scan = original

    def test_contd_keep_evidence_must_match_declared_target(self):
        import bca.diagnose_tools as diagnose_tools
        self._book([{"id": 1, "page": 1, "type": "text", "level": -1,
                     "content": "完整段落。", "contd": 2},
                    {"id": 2, "page": 2, "type": "text", "level": -1,
                     "content": "另一个独立段落。"}])
        original = diagnose_tools._load_readability_scan
        diagnose_tools._load_readability_scan = lambda: lambda ctx, params: {
            "results": {"contd_chain": {"candidates": [{
                "kind": "unsupported", "block_id": 1, "page": 1, "contd": 2,
                "next_page": 2, "why": "完整句末", "target_found": True}]},
                        "paragraph_continuation": {
                            "scope": {"render_model": "test"}, "candidates": []}}}
        try:
            for target, should_accept in ((None, False), (99, False), (2, True)):
                with self.subTest(target=target):
                    extra = {} if target is None else {"target_block_id": target}
                    evidence = self._evidence("contd", 1, "keep", page=1, **extra)
                    index = diagnose_tools._evidence_index(self.ctx, [evidence])
                    found, exceptions = diagnose_tools._contd_gate(self.ctx, index)
                    if should_accept:
                        self.assertFalse(found)
                        self.assertEqual(exceptions[0]["target_block_id"], 2)
                    else:
                        self.assertFalse(exceptions)
                        self.assertEqual(found[0]["status"], "pending_evidence")
                        self.assertEqual(found[0]["target_block_id"], 2)
        finally:
            diagnose_tools._load_readability_scan = original

    def test_paragraph_merge_claim_does_not_replace_actual_merge(self):
        import bca.diagnose_tools as diagnose_tools
        self._book([{"id": 1, "page": 1, "type": "text", "level": -1,
                     "content": "未完的句子"}], )
        original = diagnose_tools._load_readability_scan
        diagnose_tools._load_readability_scan = lambda: lambda ctx, params: {
            "results": {"contd_chain": {"candidates": []},
                        "paragraph_continuation": {
                            "scope": {"render_model": "test"},
                            "candidates": [{"block_id": 1, "page": 1,
                                            "classification": "real_break_suspect",
                                            "marker": "next_text_mismatch"}]}}}
        try:
            merge = self._evidence("contd", 1, "merge")
            index = diagnose_tools._evidence_index(self.ctx, [merge])
            found, exceptions = diagnose_tools._contd_gate(self.ctx, index)
            self.assertEqual(found[0]["status"], "pending_evidence")
            self.assertFalse(exceptions)
            keep = self._evidence("contd", 1, "keep")
            index = diagnose_tools._evidence_index(self.ctx, [keep])
            found, exceptions = diagnose_tools._contd_gate(self.ctx, index)
            self.assertFalse(found)
            self.assertEqual(exceptions[0]["status"], "accepted_exception")
        finally:
            diagnose_tools._load_readability_scan = original

    def test_paragraph_keep_evidence_must_match_declared_target(self):
        import bca.diagnose_tools as diagnose_tools
        self._book([{"id": 1, "page": 1, "type": "text", "level": -1,
                     "content": "完整段落。", "contd": 2},
                    {"id": 2, "page": 2, "type": "text", "level": -1,
                     "content": "另一个独立段落。"}])
        candidate = {"block_id": 1, "page": 1, "classification": "real_break_suspect",
                     "marker": "declared_contd", "declared_contd": 2,
                     "declared_target": {"id": 2, "page": 2, "type": "text"},
                     "declared_target_matches_next_text": True}
        original = diagnose_tools._load_readability_scan
        diagnose_tools._load_readability_scan = lambda: lambda ctx, params: {
            "results": {"contd_chain": {"candidates": []},
                        "paragraph_continuation": {
                            "scope": {"render_model": "test"}, "candidates": [candidate]}}}
        try:
            for target, actual_target, should_accept in (
                    (None, {"id": 2}, False), (99, {"id": 2}, False),
                    (2, {"id": 2}, True), (2, None, False)):
                with self.subTest(target=target, actual_target=actual_target):
                    candidate["declared_target"] = actual_target
                    extra = {} if target is None else {"target_block_id": target}
                    evidence = self._evidence("contd", 1, "keep", page=1, **extra)
                    index = diagnose_tools._evidence_index(self.ctx, [evidence])
                    found, exceptions = diagnose_tools._contd_gate(self.ctx, index)
                    if should_accept:
                        self.assertFalse(found)
                        self.assertEqual(exceptions[0]["target_block_id"], 2)
                    else:
                        self.assertFalse(exceptions)
                        self.assertEqual(found[0]["status"], "pending_evidence")
                        if actual_target is None:
                            self.assertEqual(found[0]["target_block_id"], 2)
                            self.assertTrue(found[0]["evidence_target_required"])
        finally:
            diagnose_tools._load_readability_scan = original

    def test_pseudo_high_candidate_needs_evidence(self):
        self._book([{"id": 1, "page": 1, "type": "text", "level": -1,
                     "content": "正文开始" + "啊" * 12 + "结束"}])
        self._fixed_reports()
        pending = call_tool("verify", {}, self.ctx)
        self.assertEqual(self._gate(pending)["status"], "pending_evidence")

        evidence = self._evidence("pseudo_text", 1, "keep", page=1)
        resolved = call_tool("verify", {"domain_evidence": [evidence]}, self.ctx)
        self.assertEqual(self._gate(resolved)["status"], "pass")
        self.assertTrue(resolved["accepted"])

    def test_pseudo_delete_candidate_requires_block_gone(self):
        self._book([{"id": 1, "page": 1, "type": "text", "level": -1,
                     "content": "正文开始" + "啊" * 12 + "结束"}])
        self._fixed_reports()
        evidence = self._evidence("pseudo_text", 1, "delete_candidate", page=1)
        still_there = call_tool("verify", {"domain_evidence": [evidence]},
                                self.ctx)
        self.assertEqual(self._gate(still_there)["status"], "pending_evidence")

        # 目标确实已不在当前 popo → delete_candidate 才算处置
        _write_json(self.work / "popo_blocks.json", [
            {"id": 2, "page": 1, "type": "text", "level": -1, "content": "剩余正文。"}])
        self.ctx = BcaContext(self.work, run_dir=self.run)
        removed = call_tool("verify", {"domain_evidence": [evidence]}, self.ctx)
        self.assertEqual(self._gate(removed)["status"], "pass")

    def test_missing_popo_blocks_fails_closed(self):
        work = self._book([{"id": 1, "page": 1, "type": "text", "level": -1,
                            "content": "x"}])
        (work / "popo_blocks.json").unlink()
        self.ctx = BcaContext(work, run_dir=self.run)
        self._fixed_reports()
        result = call_tool("verify", {}, self.ctx)
        gate = self._gate(result)
        self.assertEqual(gate["status"], "fail")
        self.assertFalse(result["accepted"])

    def test_domain_evidence_rejects_unknown_kind_and_non_list(self):
        self._book([{"id": 1, "page": 1, "type": "text", "level": -1,
                     "content": "x"}])
        self._fixed_reports()
        bad_kind = call_tool("verify", {"domain_evidence": [
            {"kind": "bogus", "block_id": 1, "action": "keep", "page": 1,
             "path": "evidence/p001.png", "sha256": "0" * 64}]}, self.ctx)
        self.assertFalse(bad_kind["ok"])
        self.assertIn("kind", bad_kind["error"])
        not_list = call_tool("verify", {"domain_evidence": "nope"}, self.ctx)
        self.assertFalse(not_list["ok"])
        self.assertIn("domain_evidence", not_list["error"])

    def test_evidence_for_other_block_does_not_clear(self):
        self._book(FOOTNOTE_BLOCKS, bindings=[
            _binding(1, "①", 2), _binding(3, "②", 2)])
        self._fixed_reports()
        evidence = self._evidence("footnote_shared", 2, "shared_note",
                                  note_block_id=2, page=1)
        result = call_tool("verify", {"domain_evidence": [evidence]}, self.ctx)
        self.assertEqual(self._gate(result)["status"], "pending_evidence")

    def test_non_content_region_evidence_is_not_a_block_wildcard(self):
        """无块区域证据只处置图版记录，不能顺带清掉真实块的伪文字候选。"""
        self._book([{"id": 1, "page": 1, "type": "text", "level": -1,
                     "content": "正文开始" + "啊" * 12 + "结束"}])
        self._fixed_reports()
        evidence = self._evidence(
            "pseudo_text", None, "non_content_region", page=1,
            bbox=[513.3, 137.0, 895.0, 491.1])
        result = call_tool("verify", {"domain_evidence": [evidence]}, self.ctx)
        gate = self._gate(result)
        self.assertEqual(gate["status"], "pending_evidence")
        self.assertEqual(gate["accepted_exceptions"], [])

    def test_missing_block_id_is_only_allowed_for_non_content_region(self):
        self._book([{"id": 1, "page": 1, "type": "text", "level": -1,
                     "content": "x"}])
        self._fixed_reports()
        evidence = self._evidence("pseudo_text", None, "keep", page=1)
        result = call_tool("verify", {"domain_evidence": [evidence]}, self.ctx)
        self.assertFalse(result["ok"], result)
        self.assertIn("block_id", result["error"])

    def test_corrupt_bindings_file_fails_closed(self):
        work = self._book([{"id": 1, "page": 1, "type": "text", "level": -1,
                            "content": "正文①。"}])
        (work / "footnote_bindings.json").write_text("{not json", encoding="utf-8")
        self.ctx = BcaContext(work, run_dir=self.run)
        self._fixed_reports()
        result = call_tool("verify", {}, self.ctx)
        gate = self._gate(result)
        self.assertEqual(gate["status"], "fail")
        self.assertFalse(result["accepted"])
        self.assertIn("footnote_bindings_unavailable",
                      [issue["kind"] for issue in gate["unresolved"]])

    def test_render_model_unavailable_fails_closed(self):
        import bca.scan_tools as scan_tools
        self._book([{"id": 1, "page": 1, "type": "text", "level": -1,
                     "content": "x"}])
        self._fixed_reports()
        original = scan_tools._continuation_render_state
        scan_tools._continuation_render_state = lambda blocks, ctx: {
            "available": False, "owners": {}, "model": "helpers_unavailable",
            "notes": ["渲染模块不可用"]}
        try:
            result = call_tool("verify", {}, self.ctx)
        finally:
            scan_tools._continuation_render_state = original
        gate = self._gate(result)
        self.assertEqual(gate["status"], "fail")
        self.assertFalse(result["accepted"])
        self.assertIn("contd_render_unavailable",
                      [issue["kind"] for issue in gate["unresolved"]])

    def test_every_domain_rejects_an_artifact_for_the_wrong_page(self):
        cases = [
            (FOOTNOTE_BLOCKS, [_binding(1, "①", 2), _binding(3, "②", 2)],
             "footnote_shared", 3, "shared_note", 2, 1, "note_multi_source"),
            ([{"id": 1, "page": 2, "type": "text", "level": -1,
               "content": "正文①。"}], None,
             "not_a_marker", 1, "not_a_marker", None, 2, "unbound_marker"),
            ([{"id": 1, "page": 4, "type": "text", "level": -1,
               "content": "跨页句", "contd": 1}], None,
             "contd", 1, "merge", None, 3, "contd_blocked"),
            ([{"id": 1, "page": 3, "type": "text", "level": -1,
               "content": "正文开始" + "啊" * 12 + "结束"}], None,
             "pseudo_text", 1, "keep", None, 3, "pseudo_candidate"),
        ]
        self._fixed_reports()
        for blocks, bindings, kind, block_id, action, note_id, page, issue_kind in cases:
            with self.subTest(issue_kind=issue_kind, page="wrong"):
                self._book(blocks, bindings=bindings)
                evidence = self._evidence(kind, block_id, action,
                                          note_block_id=note_id, page=999)
                if issue_kind == "contd_blocked":
                    evidence["target_block_id"] = block_id
                result = call_tool("verify", {"domain_evidence": [evidence]}, self.ctx)
                gate = self._gate(result)
                self.assertEqual(gate["status"], "pending_evidence")
                issue = next(item for item in gate["unresolved"]
                             if item["kind"] == issue_kind)
                self.assertEqual(issue["evidence_page_mismatch"],
                                 [{"block_id": block_id, "declared_page": 999}])
            with self.subTest(issue_kind=issue_kind, page="matching"):
                evidence = self._evidence(kind, block_id, action,
                                          note_block_id=note_id, page=page)
                supplied = [evidence]
                if issue_kind == "note_multi_source":
                    supplied.append(self._evidence("footnote_shared", 1, "shared_note",
                                                   note_block_id=note_id, page=page))
                if issue_kind == "contd_blocked":
                    evidence["target_block_id"] = block_id
                    supplied.append(self._evidence("contd", block_id, "keep", page=page))
                result = call_tool("verify", {"domain_evidence": supplied}, self.ctx)
                gate = self._gate(result)
                if issue_kind == "contd_blocked":
                    self.assertEqual(gate["status"], "pending_evidence")
                    issue = next(item for item in gate["unresolved"]
                                 if item["kind"] == issue_kind)
                    self.assertEqual(issue["expected_pages"], [3, 4, 5])
                    self.assertEqual(issue["evidence_not_applied"]["page"], page)
                else:
                    self.assertEqual(gate["status"], "pass", gate)
                    accepted = next(item for item in gate["accepted_exceptions"]
                                    if item["kind"] == issue_kind)
                    self.assertIn("expected_pages", accepted)

    def test_shared_endnote_note_page_does_not_replace_marker_pages(self):
        blocks = [
            {"id": 1, "page": 5, "type": "text", "level": -1, "content": "正文①"},
            {"id": 3, "page": 6, "type": "text", "level": -1, "content": "正文②"},
            {"id": 2, "page": 20, "type": "page_footnote", "level": -1,
             "content": "共享注文"},
        ]
        self._book(blocks, bindings=[_binding(1, "①", 2, page=5),
                                     _binding(3, "②", 2, page=6)])
        self._fixed_reports()
        note_only = [self._evidence("footnote_shared", block_id, "shared_note",
                                    note_block_id=2, page=20) for block_id in (1, 3)]
        result = call_tool("verify", {"domain_evidence": note_only}, self.ctx)
        self.assertEqual(self._gate(result)["status"], "pending_evidence")
        actual = [self._evidence("footnote_shared", block_id, "shared_note",
                                 note_block_id=2, page=page)
                  for block_id, page in ((1, 5), (3, 6))]
        result = call_tool("verify", {"domain_evidence": actual}, self.ctx)
        self.assertEqual(self._gate(result)["status"], "pass")

    def test_shared_merged_block_uses_saved_actual_marker_page(self):
        blocks = [
            {"id": 1, "page": 5, "type": "text", "level": -1, "content": "跨页正文①"},
            {"id": 3, "page": 6, "type": "text", "level": -1, "content": "正文②"},
            {"id": 2, "page": 20, "type": "page_footnote", "level": -1,
             "content": "共享注文"},
        ]
        self._book(blocks, bindings=[_binding(1, "①", 2, page=6),
                                     _binding(3, "②", 2, page=6)])
        self._fixed_reports()
        evidence = [self._evidence("footnote_shared", block_id, "shared_note",
                                   note_block_id=2, page=6) for block_id in (1, 3)]
        result = call_tool("verify", {"domain_evidence": evidence}, self.ctx)
        self.assertEqual(self._gate(result)["status"], "pass")
        audit = call_tool("footnote_audit", {}, self.ctx)
        finding = next(row for row in audit["findings"]
                       if row["kind"] == "note_multi_source")
        slot = finding["marker_slots"][0]
        self.assertEqual(slot["page"], 5)
        self.assertEqual(slot["block_page"], 5)
        self.assertEqual(slot["actual_marker_page"], 6)
        for page in (5, 20):
            with self.subTest(page=page):
                wrong = [self._evidence("footnote_shared", 1, "shared_note",
                                        note_block_id=2, page=page), evidence[1]]
                result = call_tool("verify", {"domain_evidence": wrong}, self.ctx)
                gate = self._gate(result)
                self.assertEqual(gate["status"], "pending_evidence")
                issue = next(row for row in gate["unresolved"]
                             if row["kind"] == "note_multi_source")
                self.assertEqual(issue["claimants_pending_evidence"],
                                 [{"block_id": 1, "marker": "①", "page": 6}])
                self.assertEqual(issue["evidence_page_policy"],
                                 "each_claimant_actual_marker_page")

    def test_notes_without_any_markers_fail_instead_of_empty_domain_pass(self):
        self._book([
            {"id": 1, "page": 1, "type": "page_footnote", "level": -1,
             "content": "① 第一条注文"},
            {"id": 2, "page": 2, "type": "page_footnote", "level": -1,
             "content": "② 第二条注文"},
        ])
        self._fixed_reports()
        result = call_tool("verify", {}, self.ctx)
        gate = self._gate(result)
        self.assertEqual(gate["status"], "fail")
        self.assertFalse(result["accepted"])
        issue = next(item for item in gate["unresolved"]
                     if item["kind"] == "footnote_markers_missing")
        self.assertEqual(issue["required_action"], ["page_evidence", "structure_fix"])

    def test_notes_only_page_requires_disposition_or_continuation_evidence(self):
        self._book(FOOTNOTE_BLOCKS + [
            {"id": 4, "page": 2, "type": "page_footnote", "level": -1,
             "content": "上一页注文的续文"},
            {"id": 5, "page": 2, "type": "page_footnote", "level": -1,
             "content": "另一段续注"},
        ], bindings=[_binding(1, "①", 2), _binding(3, "②", 2)])
        self._fixed_reports()
        shared = [self._evidence("footnote_shared", block_id, "shared_note",
                                 note_block_id=2) for block_id in (1, 3)]
        result = call_tool("verify", {"domain_evidence": shared}, self.ctx)
        gate = self._gate(result)
        issue = next(item for item in gate["unresolved"]
                     if item["kind"] == "footnote_page_without_markers")
        self.assertEqual(issue["status"], "pending_evidence")
        self.assertEqual(issue["note_block_ids"], [4, 5])
        self.assertIn("marker_recovery", issue["required_action"])

        continuation = self._evidence("footnote", 4, "continuation",
                                      note_block_id=4, page=1)
        partial = call_tool("verify", {"domain_evidence": shared + [continuation]}, self.ctx)
        self.assertEqual(self._gate(partial)["status"], "pending_evidence")
        second = self._evidence("footnote", 5, "continuation",
                                note_block_id=5, page=2)
        resolved = call_tool("verify", {
            "domain_evidence": shared + [continuation, second]}, self.ctx)
        gate = self._gate(resolved)
        self.assertEqual(gate["status"], "pass")
        accepted = next(item for item in gate["accepted_exceptions"]
                        if item["kind"] == "footnote_page_without_markers")
        self.assertEqual(set(accepted["note_evidence"]), {4, 5})
        self.assertEqual(accepted["expected_pages_by_action"],
                         {"continuation": [1, 2], "no_marker_in_source": [2]})

    def test_no_marker_in_source_requires_nonblank_reason(self):
        self._book(FOOTNOTE_BLOCKS + [
            {"id": 4, "page": 2, "type": "page_footnote", "level": -1,
             "content": "独立图版说明"},
        ], bindings=[_binding(1, "①", 2), _binding(3, "②", 2)])
        self._fixed_reports()
        shared = [self._evidence("footnote_shared", block_id, "shared_note",
                                 note_block_id=2) for block_id in (1, 3)]
        evidence = self._evidence("footnote", 4, "no_marker_in_source",
                                  note_block_id=4, page=2)
        result = call_tool("verify", {"domain_evidence": shared + [evidence]}, self.ctx)
        self.assertEqual(self._gate(result)["status"], "pending_evidence")
        evidence["note"] = "已读该页，只有独立图版说明，未见正文注号"
        resolved = call_tool("verify", {"domain_evidence": shared + [evidence]}, self.ctx)
        self.assertEqual(self._gate(resolved)["status"], "pass")

    def test_missing_page_note_metadata_fails_closed(self):
        import bca.diagnose_tools as diagnose_tools
        self._book([{"id": 1, "page": 1, "type": "text", "level": -1,
                     "content": "普通正文"}])
        audit = call_tool("footnote_audit", {}, self.ctx)
        audit.pop("pages_with_notes_without_markers")
        audit.pop("note_pages_without_markers")
        found, _ = diagnose_tools._footnote_page_gate(audit, {})
        self.assertEqual(found[0]["status"], "fail")
        self.assertEqual(found[0]["kind"], "footnote_page_audit_unavailable")

    def test_referenced_cross_page_notes_are_info_not_false_pending(self):
        self._book(FOOTNOTE_BLOCKS + [
            {"id": 4, "page": 2, "type": "page_footnote", "level": -1,
             "content": "① 上一页注文的续文"},
            {"id": 5, "page": 1, "type": "text", "level": -1,
             "content": "上一页正文①"},
        ], bindings=[_binding(1, "①", 2), _binding(3, "②", 2),
                     _binding(5, "①", 4)])
        self._fixed_reports()
        result = call_tool("verify", {}, self.ctx)
        gate = self._gate(result)
        self.assertNotIn("footnote_page_without_markers",
                         [item["kind"] for item in gate["unresolved"]])
        info = next(item for item in gate["issues"]
                    if item["kind"] == "footnote_cross_page_notes")
        self.assertEqual(info["pages"], [2])
        shared = [self._evidence("footnote_shared", block_id, "shared_note",
                                 note_block_id=2) for block_id in (1, 3)]
        result = call_tool("verify", {"domain_evidence": shared}, self.ctx)
        self.assertEqual(self._gate(result)["status"], "pass")

    def test_pseudo_scan_error_or_unreadable_blocks_fail_closed(self):
        import bca.diagnose_tools as diagnose_tools
        self._book([{"id": 1, "page": 1, "type": "text", "level": -1,
                     "content": "x"}])
        original = diagnose_tools._load_readability_scan
        diagnose_tools._load_readability_scan = lambda: lambda ctx, params: {
            "ok": False, "error": "broken block table", "candidates": []}
        try:
            found, _ = diagnose_tools._pseudo_gate(self.ctx, {})
        finally:
            diagnose_tools._load_readability_scan = original
        self.assertEqual(found[0]["status"], "fail")
        self.assertEqual(found[0]["kind"], "pseudo_scan_unavailable")

    def test_continuation_observation_cannot_be_silently_ignored_by_contd(self):
        self._book([{"id": 1, "page": 1, "type": "text", "level": -1,
                     "content": "跨页句", "contd": 1}])
        self._fixed_reports()
        evidence = self._evidence("continuation", 1, "keep")
        result = call_tool("verify", {"domain_evidence": [evidence]}, self.ctx)
        self.assertFalse(result["ok"])
        self.assertIn("kind", result["error"])

    def test_dangling_binding_does_not_create_a_shared_note_candidate(self):
        work = self._book(FOOTNOTE_BLOCKS, bindings=[
            _binding(1, "①", 2), _binding(999, "③", 2)])
        self._fixed_reports()
        audit = call_tool("footnote_audit", {"max_findings": 100}, self.ctx)
        self.assertTrue(audit["ok"], audit)
        self.assertNotIn("note_multi_source", audit["counts"]["by_kind"])
        result = call_tool("verify", {}, self.ctx)
        self.assertEqual(self._gate(result)["status"], "fail")
        self.assertEqual(work, self.work)

    def test_legacy_low_or_invalid_artifact_cannot_pass_by_existing_file(self):
        legacy = dict(_binding(1, "①", 2), confidence="low")
        bindings = [_binding(3, "②", 2), legacy]
        self._book(FOOTNOTE_BLOCKS, bindings=bindings)
        self._fixed_reports()
        result = call_tool("verify", {}, self.ctx)
        gate = self._gate(result)
        self.assertEqual(gate["status"], "pending_evidence")
        issue = next(item for item in gate["unresolved"]
                     if item["kind"] == "binding_page_evidence_invalid")
        self.assertEqual(issue["block_id"], 1)
        self.assertEqual(issue["confidence"], "low")

        corrected = dict(legacy, evidence=self._evidence(
            "not_a_marker", 1, "not_a_marker"))
        corrected["evidence"]["kind"] = "page_image"
        corrected["evidence"]["detail"] = "已人工核对同页弱候选"
        for key in ("block_id", "action", "resolved_path", "domain", "artifact"):
            corrected["evidence"].pop(key, None)
        written = call_tool("footnote_bind", {
            "dry_run": False, "replace": True,
            "bindings": [bindings[0], corrected]}, self.ctx)
        self.assertTrue(written["ok"], written)
        evidence = [self._evidence("footnote_shared", block_id, "shared_note",
                                   note_block_id=2) for block_id in (1, 3)]
        result = call_tool("verify", {"domain_evidence": evidence}, self.ctx)
        self.assertEqual(self._gate(result)["status"], "pass")

        invalid = dict(_binding(1, "①", 2), confidence="medium",
                       evidence={"kind": "page_image", "detail": "坏哈希",
                                 "path": "evidence/p001.png", "sha256": "0" * 64,
                                 "page": 1})
        self._book(FOOTNOTE_BLOCKS[:2], bindings=[invalid])
        result = call_tool("verify", {}, self.ctx)
        gate = self._gate(result)
        self.assertIn("binding_page_evidence_invalid",
                      [item["kind"] for item in gate["unresolved"]])

    def test_multi_source_pending_lists_all_claimant_pages(self):
        blocks = [
            {"id": 1, "page": 5, "type": "text", "level": -1, "content": "正文①"},
            {"id": 3, "page": 6, "type": "text", "level": -1, "content": "正文②"},
            {"id": 2, "page": 20, "type": "page_footnote", "level": -1,
             "content": "共享注文"},
        ]
        self._book(blocks, bindings=[_binding(1, "①", 2, page=5),
                                     _binding(3, "②", 2, page=6)])
        self._fixed_reports()
        evidence = self._evidence("footnote_shared", 1, "shared_note",
                                  note_block_id=2, page=19)
        result = call_tool("verify", {"domain_evidence": [evidence]}, self.ctx)
        issue = next(item for item in self._gate(result)["unresolved"]
                     if item["kind"] == "note_multi_source")
        self.assertEqual(issue["expected_pages"], [5, 6, 20])
        self.assertEqual(issue["evidence_page_mismatch"],
                         [{"block_id": 1, "declared_page": 19}])


class VerifyUnnumberedNoteTest(VerifyQualityGateTest):
    """I2：无号注文目标必须可见且走待证路径，不 fail、不无证据 pass。"""

    BLOCKS = [
        {"id": 1, "page": 1, "type": "text", "level": -1, "content": "正文①。"},
        {"id": 2, "page": 1, "type": "page_footnote", "level": -1,
         "content": "Bye, Trevor. 这其实是正文对话，被误标成 page_footnote。"},
    ]

    def _pending(self, evidence=None):
        self._book(self.BLOCKS, bindings=[_binding(1, "①", 2)])
        self._fixed_reports()
        params = {"domain_evidence": evidence} if evidence else {}
        return call_tool("verify", params, self.ctx)

    def test_unnumbered_binding_is_pending_not_fail_and_not_pass(self):
        result = self._pending()
        gate = self._gate(result)
        self.assertEqual(gate["status"], "pending_evidence")
        self.assertFalse(result["accepted"])
        kinds = [issue["kind"] for issue in gate["unresolved"]]
        self.assertIn("binding_note_unnumbered", kinds)
        issue = [item for item in gate["unresolved"]
                 if item["kind"] == "binding_note_unnumbered"][0]
        self.assertEqual(issue["note_block_id"], 2)
        self.assertEqual(issue["note_page"], 1)
        self.assertIn("no_marker_in_source", issue["required_action"])

    def test_unnumbered_accepts_no_marker_in_source_evidence(self):
        evidence = self._evidence("footnote", 2, "no_marker_in_source",
                                  note_block_id=2, page=1,
                                  note="页图该注文确实没有编号")
        result = self._pending([evidence])
        gate = self._gate(result)
        self.assertEqual(gate["status"], "pass", gate)
        self.assertTrue(result["accepted"])
        self.assertEqual(len(gate["accepted_exceptions"]), 1)

    def test_unnumbered_accepts_continuation_evidence(self):
        evidence = self._evidence("footnote", 2, "continuation",
                                  note_block_id=2, page=1)
        result = self._pending([evidence])
        self.assertEqual(self._gate(result)["status"], "pass")

    def test_unnumbered_needs_note_text_for_no_marker_claim(self):
        evidence = self._evidence("footnote", 2, "no_marker_in_source",
                                  note_block_id=2, page=1)
        result = self._pending([evidence])
        gate = self._gate(result)
        self.assertEqual(gate["status"], "pending_evidence")
        self.assertFalse(result["accepted"])

    def test_container_invalid_and_number_mismatch_fail(self):
        blocks = [
            {"id": 1, "page": 1, "type": "text", "level": -1, "content": "正文①。"},
            {"id": 2, "page": 1, "type": "page_footnote", "level": -1,
             "content": "① 注文"},
            {"id": 3, "page": 1, "type": "text", "level": -1, "content": "正文②。"},
            {"id": 4, "page": 1, "type": "page_footnote", "level": -1,
             "content": "③ 另一条注文"},
        ]
        # 行 1：marker 块是注文块（原串在）→ 容器非法；目标首号 ③ ≠ ① → 首号不符
        # 行 2：marker ② → 目标首号 ③ → 首号不符
        self._book(blocks, bindings=[_binding(2, "①", 4), _binding(3, "②", 4)])
        self._fixed_reports()
        result = call_tool("verify", {}, self.ctx)
        gate = self._gate(result)
        kinds = [issue["kind"] for issue in gate["unresolved"]]
        self.assertEqual(gate["status"], "fail", gate)
        self.assertFalse(result["accepted"])
        self.assertIn("binding_marker_container_invalid", kinds)
        self.assertIn("binding_note_number_mismatch", kinds)


class MatterCoverageVerifyTest(VerifyTest):
    def _sources(self, blocks):
        _write_json(self.work / "paddleocr" / "baci_content_list.json", blocks)
        self.ctx = BcaContext(self.work, run_dir=self.run)

    def _structure(self):
        return {
            "engine": "hybrid",   # 合法 structure：Stage2 引擎名（缺字段=旧引擎，续写域不可判）
            "front_matter": [
                {"type": "cover", "label": "封面", "page_start": 1,
                 "page_end": 1, "keep": False},
                {"type": "preface", "label": "前言", "page_start": 3,
                 "page_end": 3, "keep": True},
            ],
            "back_matter": [
                {"type": "appendix", "label": "附录", "page_start": 5,
                 "page_end": 5, "keep": True},
            ],
            "tree": {"children": [
                {"type": "chapter", "level": 1, "location": [{"page": 4}], "children": []},
            ]},
        }

    def _verify(self):
        self._write("same.json", _report([]))
        return call_tool("verify", {"before": "same.json", "after": "same.json",
                                    "require_fixed": False}, self.ctx)

    def test_kept_matter_text_requires_source_identity_not_metadata(self):
        from stage2_common import _complete_matter_coverage
        raw = [
            {"page_idx": 0, "type": "text", "text": "封面文字"},
            {"page_idx": 2, "type": "text", "text": "已保留前言"},
            {"page_idx": 2, "type": "text", "text": "未保留书名页文字"},
            {"page_idx": 4, "type": "text", "text": "已保留附录"},
            {"page_idx": 2, "type": "footer", "text": "非本文本角色"},
            {"page_idx": 3, "type": "text", "text": "页范围外正文"},
        ]
        structure = self._structure()
        _complete_matter_coverage(structure, raw)
        _write_json(self.work / "structure.json", structure)
        self._sources(raw)
        _write_json(self.work / "popo_blocks.json", [
            {"id": 1, "page": 3, "type": "text", "source_id": "baci:1", "content": "已保留前言"},
            {"id": 3, "page": 5, "type": "text", "source_id": "baci:3", "content": "已保留附录"},
        ])
        self.ctx = BcaContext(self.work, run_dir=self.run)
        result = self._verify()
        gate = result["quality_gate"]
        self.assertEqual(gate["status"], "pending_evidence")
        issues = [issue for issue in gate["unresolved"]
                  if issue["kind"] == "structure_source_block_unaccounted"]
        self.assertEqual([issue["stage1_idx"] for issue in issues], [2])
        self.assertEqual(issues[0]["page"], 3)
        self.assertEqual(issues[0]["scope"], "front")
        blocks = json.loads((self.work / "popo_blocks.json").read_text(encoding="utf-8"))
        blocks.append({"id": 4, "page": 3, "type": "text", "source_id": "baci:2",
                       "content": "未保留书名页文字"})
        _write_json(self.work / "popo_blocks.json", blocks)
        self.ctx = BcaContext(self.work, run_dir=self.run)
        result = self._verify()
        self.assertTrue(result["accepted"], result.get("acceptance_reasons"))
        self.assertEqual(result["quality_gate"]["status"], "pass")

    def test_source_merged_suffix_is_not_unaccounted(self):
        from stage2_common import _complete_matter_coverage
        raw = [
            {"page_idx": 2, "type": "text", "text": "Chapter 1"},
            {"page_idx": 2, "type": "text", "text": "A descriptive subtitle"},
            {"page_idx": 4, "type": "text", "text": "the continuation is preserved"},
        ]
        structure = self._structure()
        _complete_matter_coverage(structure, raw)
        _write_json(self.work / "structure.json", structure)
        self._sources(raw)
        _write_json(self.work / "popo_blocks.json", [
            {"id": 1, "page": 3, "type": "title", "level": 3,
             "source_id": "baci:0", "content": "Chapter 1 A descriptive subtitle"},
            {"id": 2, "page": 4, "type": "text",
             "source_id": "baci:10", "content": "A longer note: the continuation is preserved"},
        ])
        self.ctx = BcaContext(self.work, run_dir=self.run)
        result = self._verify()
        self.assertTrue(result["accepted"], result.get("acceptance_reasons"))
        self.assertEqual(result["quality_gate"]["status"], "pass")

    def test_source_summary_remains_available_when_gate_is_transport_bounded(self):
        from bca_runtime.adapter.images import bounded_result
        from stage2_common import _complete_matter_coverage
        raw = [
            {"page_idx": 0, "type": "text", "text": "封面文字"},
            {"page_idx": 2, "type": "text", "text": "已保留前言"},
            {"page_idx": 2, "type": "text", "text": "未保留书名页文字"},
            {"page_idx": 4, "type": "text", "text": "已保留附录"},
            {"page_idx": 2, "type": "footer", "text": "非本文本角色"},
            {"page_idx": 3, "type": "text", "text": "页范围外正文"},
        ]
        structure = self._structure()
        _complete_matter_coverage(structure, raw)
        _write_json(self.work / "structure.json", structure)
        self._sources(raw)
        _write_json(self.work / "popo_blocks.json", [
            {"id": 1, "page": 3, "type": "text", "source_id": "baci:1", "content": "已保留前言"},
            {"id": 3, "page": 5, "type": "text", "source_id": "baci:3", "content": "已保留附录"},
        ])
        self.ctx = BcaContext(self.work, run_dir=self.run)
        report = call_tool("diagnose", {"include_quality_gate": True}, self.ctx)
        report["quality_gate"]["issues"].extend(
            {"detail": "x" * 2000} for _ in range(400))
        bounded = bounded_result(report)
        self.assertIn("source_block_coverage", bounded)
        self.assertIn("adapter_elided", bounded["quality_gate"])
        self.assertEqual(bounded["source_block_coverage"]["status"], "pending_evidence")
        self.assertEqual(bounded["source_block_coverage"]["total"], 1)
        self.assertEqual(bounded["source_block_coverage"]["items"][0]["stage1_idx"], 2)

    def _toc_exclusion_book(self, entries=None, keep=False):
        structure = self._structure()
        structure["tree"]["children"][0]["location"][0]["page"] = 100
        structure["back_matter"][0].update({"page_start": 120, "page_end": 120})
        if entries is None:
            entries = [{"type": "toc", "label": "目录", "page_start": 7,
                        "page_end": 8, "keep": keep}]
        structure["front_matter"].extend(entries)
        _write_json(self.work / "structure.json", structure)
        toc_page = entries[0]["page_end"]
        raw = [
            {"page_idx": 2, "type": "text", "text": "已保留前言"},
            {"page_idx": 119, "type": "text", "text": "已保留附录"},
        ] + [
            {"page_idx": toc_page - 1, "type": "text", "text": f"目录行 {index}"}
            for index in range(11)
        ]
        self._sources(raw)
        _write_json(self.work / "popo_blocks.json", [
            {"id": 1, "page": 3, "type": "text", "source_id": "baci:0",
             "content": "已保留前言"},
            {"id": 2, "page": 120, "type": "text", "source_id": "baci:1",
             "content": "已保留附录"},
        ] + [
            {"id": index + 10, "page": toc_page, "type": "text",
             "source_id": f"baci:{index + 2}", "content": f"目录行 {index}"}
            for index in range(11)
        ])
        self.ctx = BcaContext(self.work, run_dir=self.run)
        return structure

    def test_toc_exclusion_summary_surfaces_real_blocks_without_changing_gate(self):
        structure = self._toc_exclusion_book()
        before = ((self.work / "structure.json").read_bytes(),
                  (self.work / "popo_blocks.json").read_bytes())
        report = call_tool("diagnose", {"include_quality_gate": True}, self.ctx)
        coverage = report.get("source_toc_exclusion_coverage", {"total": 0, "items": []})
        self.assertEqual(coverage["total"], 1, coverage)
        self.assertEqual(coverage["status"], report["quality_gate"]["status"])
        item = coverage["items"][0]
        self.assertEqual(item["kind"], "source_toc_excluded")
        self.assertEqual(item["status"], "pending_evidence")
        self.assertEqual((item["scope"], item["page"], item["page_end"]),
                         ("front", 7, 8))
        self.assertEqual(item["popo_pages"], [8])
        self.assertEqual(item["popo_count"], 11)
        self.assertEqual(item["block_ids"], list(range(10, 21)))
        self.assertNotIn("source_toc_excluded", {
            issue["kind"] for issue in report["quality_gate"]["issues"]})
        self.assertEqual(before, ((self.work / "structure.json").read_bytes(),
                                  (self.work / "popo_blocks.json").read_bytes()))
        structure["front_matter"][-1]["keep"] = True
        _write_json(self.work / "structure.json", structure)
        self.ctx = BcaContext(self.work, run_dir=self.run)
        restored = call_tool("diagnose", {"include_quality_gate": True}, self.ctx)
        self.assertEqual(restored["source_toc_exclusion_coverage"]["total"], 0)

    def test_toc_exclusion_summary_does_not_flag_cover_or_other_exclusions(self):
        structure = self._toc_exclusion_book(keep=True)
        structure["front_matter"][-1].update({"type": "preface", "keep": False})
        _write_json(self.work / "structure.json", structure)
        self.ctx = BcaContext(self.work, run_dir=self.run)
        report = call_tool("diagnose", {"include_quality_gate": True}, self.ctx)
        coverage = report.get("source_toc_exclusion_coverage", {"total": 0, "items": []})
        self.assertEqual(coverage["total"], 0, coverage)
        self.assertEqual(coverage["items"], [])

    def test_toc_exclusion_summary_is_bounded_and_skips_invalid_ranges(self):
        entries = [
            {"type": "toc", "label": f"目录{index}", "page_start": 7 + index * 2,
             "page_end": 8 + index * 2, "keep": False}
            for index in range(35)
        ] + [
            {"type": "toc", "page_start": 90, "page_end": 89, "keep": False},
            {"type": "toc", "page_start": True, "page_end": 92, "keep": False},
        ]
        self._toc_exclusion_book(entries=entries)
        report = call_tool("diagnose", {"include_quality_gate": True}, self.ctx)
        coverage = report.get("source_toc_exclusion_coverage",
                              {"total": 0, "items": [], "items_truncated": False})
        self.assertEqual(coverage["total"], 35, coverage)
        self.assertEqual(len(coverage["items"]), 32)
        self.assertTrue(coverage["items_truncated"])
        self.assertNotIn("source_toc_excluded", {
            issue["kind"] for issue in report["quality_gate"]["issues"]})

    def _index_range_book(self, content, pdf_text=None):
        structure = self._structure()
        structure["tree"]["children"][0]["location"][0]["page"] = 100
        structure["back_matter"][0].update({
            "type": "index", "label": "INDEX", "page_start": 120,
            "page_end": 120, "keep": True})
        _write_json(self.work / "structure.json", structure)
        self._sources([
            {"page_idx": 2, "type": "text", "text": "已保留前言"},
            {"page_idx": 119, "type": "text", "text": content},
        ])
        import fitz
        self.index_pdf = self.run / "index-source.pdf"
        with fitz.open() as doc:
            for _ in range(120):
                doc.new_page(width=612, height=792)
            doc[119].insert_text((72, 72), (content if pdf_text is None else pdf_text).replace("–", "-"))
            doc.save(self.index_pdf)
        _write_json(self.work / "popo_blocks.json", [
            {"id": 1, "page": 3, "type": "text", "source_id": "baci:0",
             "content": "已保留前言"},
            {"id": 2, "page": 120, "type": "text", "source_id": "baci:1",
             "content": content},
        ])
        self.ctx = BcaContext(self.work, self.run, self.index_pdf)
        return structure

    def test_index_reverse_range_surfaces_candidate_without_changing_gate(self):
        self._index_range_book(
            "Xi Jinping: anticorruption efforts by, 112–41n7, 242–43n15; "
            "efforts of, to see authentic, 69, 237n170",
            pdf_text="Xi Jinping: anticorruption efforts by, 112, 240–41n7, 242–43n15; "
                     "efforts of, to seem authentic, 69, 237n170")
        before = (self.work / "popo_blocks.json").read_bytes()
        report = call_tool("diagnose", {"include_quality_gate": True}, self.ctx)
        self.assertTrue(report["ok"], report)
        coverage = report.get("source_index_range_coverage", {"total": 0, "items": []})
        self.assertEqual(coverage["total"], 1, coverage)
        self.assertEqual(coverage["status"], report["quality_gate"]["status"])
        item = coverage["items"][0]
        self.assertEqual(item["kind"], "source_index_reverse_page_range")
        self.assertEqual(item["status"], "pending_evidence")
        self.assertEqual(item["block_id"], 2)
        self.assertEqual(item["match"], "112–41n7")
        self.assertNotIn("source_index_reverse_page_range", {
            issue["kind"] for issue in report["quality_gate"]["issues"]})
        self.assertEqual(before, (self.work / "popo_blocks.json").read_bytes())
        _write_json(self.work / "popo_blocks.json", [
            {"id": 1, "page": 3, "type": "text", "source_id": "baci:0",
             "content": "已保留前言"},
            {"id": 2, "page": 120, "type": "text", "source_id": "baci:1",
             "content": "Xi Jinping: anticorruption efforts by, 112, 240–41n7; "
                        "efforts of, to seem authentic, 69, 237n170"},
        ])
        self.ctx = BcaContext(self.work, self.run, self.index_pdf)
        restored = call_tool("diagnose", {"include_quality_gate": True}, self.ctx)
        self.assertEqual(restored["source_index_range_coverage"]["total"], 0)

    def test_index_range_valid_ranges_and_non_index_are_not_flagged(self):
        structure = self._index_range_book("Valid compressed range, 112, 240–41n7")
        structure["back_matter"][0]["type"] = "appendix"
        _write_json(self.work / "structure.json", structure)
        self.ctx = BcaContext(self.work, self.run, self.index_pdf)
        report = call_tool("diagnose", {"include_quality_gate": True}, self.ctx)
        self.assertTrue(report["ok"], report)
        coverage = report.get("source_index_range_coverage", {"total": 0, "items": []})
        self.assertEqual(coverage["total"], 0, coverage)
        self.assertEqual(coverage["items"], [])

    def test_index_range_summary_is_bounded_and_skips_invalid_data(self):
        self._index_range_book(
            "Valid compressed range, 240–41n7",
            pdf_text="Valid compressed range, 240–41n7\nNo raw reverse candidate appears here")
        blocks = json.loads((self.work / "popo_blocks.json").read_text(encoding="utf-8"))
        blocks.extend(
            {"id": index + 100, "page": 120, "type": "text",
             "content": f"Entry {index}: {200 + index}–41n7"}
            for index in range(35))
        blocks.extend([
            {"id": 999, "page": None, "type": "text", "content": "999–41n7"},
            {"id": 998, "page": 120, "type": "text", "content": None},
        ])
        _write_json(self.work / "popo_blocks.json", blocks)
        self.ctx = BcaContext(self.work, self.run, self.index_pdf)
        report = call_tool("diagnose", {"include_quality_gate": True}, self.ctx)
        self.assertTrue(report["ok"], report)
        coverage = report.get("source_index_range_coverage",
                              {"total": 0, "items": [], "items_truncated": False})
        self.assertEqual(coverage["total"], 35, coverage)
        self.assertEqual(len(coverage["items"]), 32)
        self.assertTrue(coverage["items_truncated"])
        structure = json.loads((self.work / "structure.json").read_text(encoding="utf-8"))
        structure["back_matter"][0]["keep"] = False
        _write_json(self.work / "structure.json", structure)
        self.ctx = BcaContext(self.work, self.run, self.index_pdf)
        excluded = call_tool("diagnose", {"include_quality_gate": True}, self.ctx)
        self.assertEqual(excluded["source_index_range_coverage"]["total"], 0)

    def _cover_exclusion_book(self, raw, blocks=None, entries=None):
        structure = self._structure()
        structure["front_matter"] = entries or [
            {"type": "cover", "label": "封面", "page_start": 1,
             "page_end": 2, "keep": False},
            structure["front_matter"][1],
        ]
        structure["tree"]["children"][0]["location"][0]["page"] = 100
        structure["back_matter"][0].update({"page_start": 120, "page_end": 120})
        _write_json(self.work / "structure.json", structure)
        self._sources(raw)
        _write_json(self.work / "popo_blocks.json", blocks or [])
        self.ctx = BcaContext(self.work, run_dir=self.run)
        return structure

    def test_cover_tail_unaccounted_sources_are_reported_without_mutation(self):
        raw = [
            {"page_idx": 0, "type": "text", "text": "封面书名"},
            {"page_idx": 1, "type": "text", "text": "社科学术文库"},
            {"page_idx": 1, "type": "text", "text": "定价：158.00元"},
            {"page_idx": 1, "type": "footer", "text": "扫一扫\n获得更多新书信息",
             "bbox": [581, 910, 711, 938]},
            {"page_idx": 1, "type": "footer",
             "text": "The image provided is a QR code; no textual content can be extracted.",
             "bbox": [581, 816, 709, 907]},
            {"page_idx": 1, "type": "footer", "text": "ISBN 978-7-5161-7709-9",
             "bbox": [732, 822, 918, 925]},
        ]
        self._cover_exclusion_book(raw, [
            {"id": 1, "page": 2, "type": "text", "source_id": "book:1",
             "content": "社科学术文库"},
            {"id": 2, "page": 2, "type": "text", "source_id": "book:2",
             "content": "定价：158.00元"},
        ])
        before = ((self.work / "structure.json").read_bytes(),
                  (self.work / "popo_blocks.json").read_bytes(),
                  (self.work / "paddleocr" / "baci_content_list.json").read_bytes())
        report = call_tool("diagnose", {"include_quality_gate": True}, self.ctx)
        coverage = report.get("source_cover_exclusion_coverage", {"total": 0, "items": []})
        self.assertEqual(coverage["total"], 3, coverage)
        self.assertEqual(coverage["status"], report["quality_gate"]["status"])
        self.assertEqual([item["stage1_idx"] for item in coverage["items"]], [3, 4, 5])
        self.assertEqual([item["source_id"] for item in coverage["items"]],
                         ["book:3", "book:4", "book:5"])
        item = coverage["items"][0]
        self.assertEqual((item["kind"], item["status"]), (
            "source_cover_tail_unaccounted", "pending_evidence"))
        self.assertEqual((item["scope"], item["page"], item["source_label"]),
                         ("front", 2, "footer"))
        self.assertEqual(item["bbox"], [581, 910, 711, 938])
        self.assertNotIn("source_cover_tail_unaccounted", {
            issue["kind"] for issue in report["quality_gate"]["issues"]})
        self.assertEqual(before, ((self.work / "structure.json").read_bytes(),
                                  (self.work / "popo_blocks.json").read_bytes(),
                                  (self.work / "paddleocr" / "baci_content_list.json").read_bytes()))
        self._cover_exclusion_book(raw, [
            {"id": 1, "page": 2, "type": "text", "source_id": "book:1",
             "content": "社科学术文库"},
            {"id": 2, "page": 2, "type": "text", "source_id": "book:2",
             "content": "定价：158.00元"},
            {"id": 3, "page": 2, "type": "text", "source_id": "other:3",
             "content": "错误书名的来源不能核销"},
        ])
        wrong_identity = call_tool("diagnose", {"include_quality_gate": True}, self.ctx)
        self.assertEqual(wrong_identity["source_cover_exclusion_coverage"]["total"], 3)

    def test_cover_tail_blank_duplicate_and_accounted_sources_stay_silent(self):
        raw = [
            {"page_idx": 0, "type": "text", "text": "封面书名"},
            {"page_idx": 1, "type": "text", "text": "封面\n书名"},
            {"page_idx": 1, "type": "footer", "text": " \n"},
            {"page_idx": 1, "type": "footer", "text": "ISBN 978-7-5161-7709-9"},
        ]
        self._cover_exclusion_book(raw, [
            {"id": 1, "page": 2, "type": "text", "source_id": "book:3",
             "content": "ISBN 978-7-5161-7709-9"},
        ])
        report = call_tool("diagnose", {"include_quality_gate": True}, self.ctx)
        self.assertEqual(report.get("source_cover_exclusion_coverage",
                                    {"total": 0, "items": []})["total"], 0)

    def test_cover_exclusion_requires_an_excluded_nonfirst_cover_page(self):
        isbn = {"page_idx": 1, "type": "footer", "text": "ISBN 978-7-5161-7709-9"}
        cases = {
            "ordinary_one_page_cover": [
                {"type": "cover", "page_start": 1, "page_end": 1, "keep": False}],
            "kept_cover_tail": [
                {"type": "cover", "page_start": 1, "page_end": 2, "keep": True}],
            "other_excluded_matter": [
                {"type": "cover", "page_start": 1, "page_end": 1, "keep": False},
                {"type": "preface", "page_start": 2, "page_end": 2, "keep": False}],
            "invalid_range": [
                {"type": "cover", "page_start": True, "page_end": 2, "keep": False}],
        }
        for name, entries in cases.items():
            with self.subTest(name=name):
                self._cover_exclusion_book([isbn], entries=entries)
                report = call_tool("diagnose", {"include_quality_gate": True}, self.ctx)
                self.assertEqual(report.get("source_cover_exclusion_coverage",
                                            {"total": 0, "items": []})["total"], 0)
        self._cover_exclusion_book([isbn], entries=[
            {"type": "cover", "page_start": 1, "page_end": 1, "keep": True},
            {"type": "cover", "page_start": 2, "page_end": 2, "keep": False},
        ])
        split = call_tool("diagnose", {"include_quality_gate": True}, self.ctx)
        self.assertEqual(split.get("source_cover_exclusion_coverage", {"total": 0})["total"], 1)

    def test_cover_exclusion_missing_stage1_fails_silent_and_is_bounded(self):
        self._cover_exclusion_book([
            {"page_idx": 1, "type": "text", "text": f"独立封二来源 {index}"}
            for index in range(35)
        ] + [
            {"page_idx": True, "type": "text", "text": "非法页"},
            {"page_idx": 1, "type": "header", "text": "页眉"},
            {"page_idx": 1, "type": "image", "text": "没有OCR文字不能虚构视觉证据"},
            {"page_idx": 1, "type": "text", "text": None},
        ])
        report = call_tool("diagnose", {"include_quality_gate": True}, self.ctx)
        coverage = report.get("source_cover_exclusion_coverage",
                              {"total": 0, "items": [], "items_truncated": False})
        self.assertEqual(coverage["total"], 35, coverage)
        self.assertEqual(len(coverage["items"]), 32)
        self.assertTrue(coverage["items_truncated"])
        (self.work / "paddleocr" / "baci_content_list.json").unlink()
        self.ctx = BcaContext(self.work, run_dir=self.run)
        missing = call_tool("diagnose", {"include_quality_gate": True}, self.ctx)
        self.assertEqual(missing["source_cover_exclusion_coverage"]["total"], 0)
        self.assertEqual(missing["source_cover_exclusion_coverage"]["items"], [])
        self.assertEqual(missing["quality_gate"]["status"], "fail")

    def test_imprint_coverage_uses_existing_predicate_and_source_identity(self):
        imprint = "Princeton University Press ↘ Princeton and Oxford"
        raw = [
            {"page_idx": 3, "type": "text", "text": "THE CHINA MODEL",
             "bbox": [362, 124, 628, 460]},
            {"page_idx": 3, "type": "footer", "text": imprint,
             "bbox": [136, 849, 848, 875]},
            {"page_idx": 4, "type": "text", "text": "Copyright © 2015 by Princeton University Press",
             "bbox": [183, 129, 820, 219]},
        ]
        structure = self._structure()
        structure["front_matter"].append(
            {"type": "copyright", "label": "版权页", "page_start": 4,
             "page_end": 4, "keep": True})
        _write_json(self.work / "structure.json", structure)
        self._sources(raw)
        _write_json(self.work / "popo_blocks.json", [
            {"id": 1, "page": 3, "type": "text", "source_id": "baci:0",
             "content": "THE CHINA MODEL"},
        ])
        self.ctx = BcaContext(self.work, run_dir=self.run)
        report = call_tool("diagnose", {"include_quality_gate": True}, self.ctx)
        coverage = report["source_imprint_coverage"]
        self.assertEqual(coverage["total"], 1)
        self.assertEqual(coverage["status"], report["quality_gate"]["status"])
        self.assertEqual(coverage["items"][0]["status"], "pending_evidence")
        self.assertEqual(coverage["items"][0]["stage1_idx"], 1)
        self.assertEqual(coverage["items"][0]["page"], 4)
        self.assertEqual(coverage["items"][0]["scope"], "front")
        self.assertEqual(coverage["items"][0]["snippet"], imprint)
        blocks = json.loads((self.work / "popo_blocks.json").read_text(encoding="utf-8"))
        blocks.append({"id": 4, "page": 4, "type": "text", "source_id": "baci:1",
                       "content": imprint})
        _write_json(self.work / "popo_blocks.json", blocks)
        self.ctx = BcaContext(self.work, run_dir=self.run)
        restored = call_tool("diagnose", {"include_quality_gate": True}, self.ctx)
        self.assertEqual(restored["source_imprint_coverage"]["total"], 0)
        for text, bbox in [("Page 42", [136, 849, 848, 875]), (imprint, None)]:
            with self.subTest(text=text, bbox=bbox):
                negative = [dict(raw[0]), dict(raw[1], text=text, bbox=bbox), raw[2]]
                self._sources(negative)
                self.ctx = BcaContext(self.work, run_dir=self.run)
                result = call_tool("diagnose", {"include_quality_gate": True}, self.ctx)
                self.assertEqual(result["source_imprint_coverage"]["total"], 0)
        excluded = structure
        excluded["front_matter"][1]["keep"] = False
        excluded["front_matter"][2]["keep"] = False
        _write_json(self.work / "structure.json", excluded)
        self._sources(raw)
        self.ctx = BcaContext(self.work, run_dir=self.run)
        excluded_result = call_tool("diagnose", {"include_quality_gate": True}, self.ctx)
        self.assertEqual(excluded_result["source_imprint_coverage"]["total"], 0)

    def test_imprint_arrow_text_without_visual_asset_is_pending(self):
        raw = [
            {"page_idx": 3, "type": "text", "text": "THE CHINA MODEL",
             "bbox": [362, 124, 628, 460]},
            {"page_idx": 3, "type": "footer",
             "text": "Princeton University Press ↘ Princeton and Oxford",
             "bbox": [136, 849, 848, 875]},
            {"page_idx": 4, "type": "text", "text": "Copyright © 2015 by Princeton University Press",
             "bbox": [183, 129, 820, 219]},
        ]
        structure = self._structure()
        structure["front_matter"].append(
            {"type": "copyright", "label": "版权页", "page_start": 4,
             "page_end": 4, "keep": True})
        _write_json(self.work / "structure.json", structure)
        self._sources(raw)
        _write_json(self.work / "popo_blocks.json", [
            {"id": 4, "page": 4, "type": "text", "source_id": "baci:1",
             "content": "Princeton University Press\nPrinceton and Oxford"},
        ])
        self.ctx = BcaContext(self.work, run_dir=self.run)
        coverage = call_tool("diagnose", {"include_quality_gate": True}, self.ctx)["source_imprint_coverage"]
        self.assertEqual(coverage["total"], 1)
        self.assertEqual(coverage["items"][0]["kind"], "source_imprint_visual_unaccounted")
        self.assertEqual(coverage["items"][0]["status"], "pending_evidence")

    def test_imprint_visual_asset_with_real_bbox_is_not_pending(self):
        raw = [
            {"page_idx": 3, "type": "text", "text": "THE CHINA MODEL",
             "bbox": [362, 124, 628, 460]},
            {"page_idx": 3, "type": "footer",
             "text": "Princeton University Press ↘ Princeton and Oxford",
             "bbox": [136, 849, 848, 875]},
            {"page_idx": 4, "type": "text", "text": "Copyright © 2015 by Princeton University Press",
             "bbox": [183, 129, 820, 219]},
        ]
        structure = self._structure()
        structure["front_matter"].append(
            {"type": "copyright", "label": "版权页", "page_start": 4,
             "page_end": 4, "keep": True})
        _write_json(self.work / "structure.json", structure)
        self._sources(raw)
        (self.work / "assets").mkdir()
        (self.work / "assets" / "logo.png").write_bytes(b"\x89PNG")
        _write_json(self.work / "popo_blocks.json", [
            {"id": 4, "page": 4, "type": "text", "source_id": "baci:1",
             "content": "Princeton University Press\nPrinceton and Oxford"},
            {"id": 5, "page": 4, "type": "image", "asset": "assets/logo.png",
             "bbox": [0.486, 0.840, 0.560, 0.880]},
        ])
        self.ctx = BcaContext(self.work, run_dir=self.run)
        self.assertEqual(call_tool("diagnose", {"include_quality_gate": True}, self.ctx)["source_imprint_coverage"]["total"], 0)

    def test_imprint_visual_guard_rejects_wrong_or_missing_assets(self):
        raw = [
            {"page_idx": 3, "type": "text", "text": "THE CHINA MODEL",
             "bbox": [362, 124, 628, 460]},
            {"page_idx": 3, "type": "footer",
             "text": "Princeton University Press ↘ Princeton and Oxford",
             "bbox": [136, 849, 848, 875]},
            {"page_idx": 4, "type": "text", "text": "Copyright © 2015 by Princeton University Press",
             "bbox": [183, 129, 820, 219]},
        ]
        structure = self._structure()
        structure["front_matter"].append(
            {"type": "copyright", "label": "版权页", "page_start": 4,
             "page_end": 4, "keep": True})
        _write_json(self.work / "structure.json", structure)
        self._sources(raw)
        for image in ({"asset": "assets/other.png", "bbox": [0.1, 0.1, 0.2, 0.2]},
                      {"asset": "assets/missing.png", "bbox": [0.486, 0.840, 0.560, 0.880]},
                      {"asset": "assets/other.png", "bbox": None}):
            with self.subTest(image=image):
                _write_json(self.work / "popo_blocks.json", [
                    {"id": 4, "page": 4, "type": "text", "source_id": "baci:1",
                     "content": "Princeton University Press\nPrinceton and Oxford"},
                    dict(image, id=5, page=4, type="image"),
                ])
                self.ctx = BcaContext(self.work, run_dir=self.run)
                coverage = call_tool("diagnose", {"include_quality_gate": True}, self.ctx)["source_imprint_coverage"]
                self.assertEqual(coverage["total"], 1)
                self.assertEqual(coverage["items"][0]["kind"], "source_imprint_visual_unaccounted")

    def test_unassigned_nonempty_fails_then_completion_passes(self):
        from stage2_common import _complete_matter_coverage
        _write_json(self.work / "structure.json", self._structure())
        self._sources([
            {"page_idx": 1, "type": "text", "text": "图注"},
            {"page_idx": 3, "type": "text", "text": "正文"},
            {"page_idx": 5, "type": "text", "text": "版权"},
        ])
        result = self._verify()
        kinds = [issue["kind"] for issue in result["quality_gate"]["unresolved"]]
        self.assertFalse(result["accepted"])
        self.assertEqual(result["quality_gate"]["status"], "fail")
        self.assertIn("structure_page_unassigned", kinds)
        structure = json.loads((self.work / "structure.json").read_text(encoding="utf-8"))
        completed = _complete_matter_coverage(structure, json.loads(
            (self.work / "paddleocr" / "baci_content_list.json").read_text(encoding="utf-8")))
        self.assertEqual(completed["issues"], [])
        _write_json(self.work / "structure.json", structure)
        blocks = json.loads((self.work / "popo_blocks.json").read_text(encoding="utf-8"))
        next_id = max((block.get("id", 0) for block in blocks), default=0) + 1
        for stage1_idx, source in enumerate(json.loads(
                (self.work / "paddleocr" / "baci_content_list.json").read_text(encoding="utf-8"))):
            if source.get("type") != "text":
                continue
            blocks.append({"id": next_id, "page": source["page_idx"] + 1,
                           "type": "text", "source_id": f"baci:{stage1_idx}",
                           "content": source["text"], "contd": -1, "level": -1, "image": -1})
            next_id += 1
        _write_json(self.work / "popo_blocks.json", blocks)
        self.ctx = BcaContext(self.work, run_dir=self.run)
        result = self._verify()
        self.assertTrue(result["accepted"], result.get("acceptance_reasons"))
        self.assertEqual(result["quality_gate"]["status"], "pass")

    def test_empty_and_explicit_exclusions_do_not_fail(self):
        _write_json(self.work / "structure.json", self._structure())
        self._sources([
            {"page_idx": 1, "type": "header", "text": "页眉"},
            {"page_idx": 3, "type": "text", "text": "正文"},
            {"page_idx": 5, "type": "footer", "text": "页脚"},
        ])
        result = self._verify()
        self.assertTrue(result["accepted"], result.get("acceptance_reasons"))
        self.assertEqual(result["quality_gate"]["status"], "pass")

    def test_invalid_ranges_fail_without_mutation(self):
        structure = self._structure()
        structure["front_matter"][1]["page_end"] = 0
        _write_json(self.work / "structure.json", structure)
        before = (self.work / "structure.json").read_bytes()
        self._sources([{"page_idx": 1, "type": "text", "text": "图注"}])
        result = self._verify()
        self.assertFalse(result["accepted"])
        self.assertIn("structure_range_invalid", {
            issue["kind"] for issue in result["quality_gate"]["unresolved"]})
        self.assertEqual((self.work / "structure.json").read_bytes(), before)

    def test_missing_source_fails_closed(self):
        _write_json(self.work / "structure.json", self._structure())
        (self.work / "paddleocr" / "baci_content_list.json").unlink()
        result = self._verify()
        self.assertFalse(result["accepted"])
        self.assertIn("structure_source_unavailable", {
            issue["kind"] for issue in result["quality_gate"]["unresolved"]})


class MatterRoleVerifyTest(MatterCoverageVerifyTest):
    def test_front_covering_body_is_not_satisfied_by_completion(self):
        structure = self._structure()
        structure["front_matter"] = [
            {"type": "preface", "label": "前言", "page_start": 1,
             "page_end": 10, "keep": True},
        ]
        structure["back_matter"] = []
        structure["tree"] = {"children": [
            {"type": "chapter", "level": 1, "location": [{"page": 8}], "children": []},
        ]}
        _write_json(self.work / "structure.json", structure)
        self._sources([
            {"page_idx": 1, "type": "text", "text": "图注"},
            {"page_idx": 7, "type": "text", "text": "正文"},
        ])
        result = self._verify()
        self.assertFalse(result["accepted"])
        self.assertIn("structure_front_body_overlap", {
            issue["kind"] for issue in result["quality_gate"]["unresolved"]})

    def test_supplement_in_body_is_rejected(self):
        structure = self._structure()
        structure["front_matter"] = [
            {"type": "supplement", "label": "补充前页", "page_start": 2,
             "page_end": 10, "keep": True},
        ]
        structure["back_matter"] = []
        structure["tree"] = {"children": [
            {"type": "chapter", "level": 1, "location": [{"page": 8}], "children": []},
        ]}
        _write_json(self.work / "structure.json", structure)
        self._sources([
            {"page_idx": 1, "type": "text", "text": "图注"},
            {"page_idx": 7, "type": "text", "text": "正文"},
        ])
        result = self._verify()
        self.assertFalse(result["accepted"])
        self.assertIn("structure_supplement_in_body", {
            issue["kind"] for issue in result["quality_gate"]["unresolved"]})


class PlateGateTest(VerifyTest):
    """图版证据门：Stage 1 来源按**产物目录名**识别（`stage1_tools._stage1_info` 口径）。

    合法组合 = structure.engine 是 Stage2 名（hybrid）+ Stage1 产物落在 `vlm/` 目录。
    夹具因此把 `_make_book` 初始的 `paddleocr/` 整体改名成 `vlm/`（保留内容，不改任何
    验收断言）：`discover_stage1()` 返回的 `engine` 会是 "hybrid"（Stage2 名），
    但 `Path(stage1["dir"]).name == "vlm"` —— 图像证据门必须按后者触发。
    """

    #: Stage 1 产物目录名（= 图版证据门唯一认的来源）
    STAGE1_DIR = "vlm"

    def _stage1_dir(self):
        """把 Stage1 产物放进 `<book>/vlm/`（幂等；内容原样搬过去）。"""
        target = self.work / self.STAGE1_DIR
        source = self.work / "paddleocr"
        if not target.is_dir() and source.is_dir():
            source.rename(target)
        return target

    def _plate(self, status="pending_evidence", reason="pairing_geometry_mismatch"):
        stage1 = self._stage1_dir()
        _write_json(stage1 / "metadata.json", {
            "plate_evidence": [{"status": status, "reason": reason, "page": 1,
                                "source_blocks": [{"block_index": 9}]}],
        })
        self.ctx = BcaContext(self.work, run_dir=self.run)

    def _verify(self):
        self._write("same.json", _report([]))
        return call_tool("verify", {"before": "same.json", "after": "same.json",
                                    "require_fixed": False}, self.ctx)

    def _evidence(self, note="pairing_reviewed"):
        import fitz
        path = self.run / "plate.png"
        with fitz.open() as doc:
            doc.new_page(width=50, height=50).get_pixmap().save(path)
        return {"kind": "pseudo_text", "block_id": 9, "page": 1,
                "action": "keep", "note": note, "path": "plate.png",
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}

    def test_geometry_pending_then_real_review_passes(self):
        self._plate()
        result = self._verify()
        self.assertFalse(result["accepted"])
        self.assertIn("plate_evidence_pending", {
            issue["kind"] for issue in result["quality_gate"]["unresolved"]})
        self._write("evidence.json", _report([]))
        result = call_tool("verify", {"before": "same.json", "after": "evidence.json",
                                      "require_fixed": False,
                                      "domain_evidence": [self._evidence()]}, self.ctx)
        self.assertTrue(result["accepted"], result.get("acceptance_reasons"))
        self.assertEqual(result["quality_gate"]["status"], "pass")

    def test_pending_without_explanation_or_bad_hash_does_not_pass(self):
        self._plate()
        self._write("same.json", _report([]))
        result = call_tool("verify", {"before": "same.json", "after": "same.json",
                                      "require_fixed": False,
                                      "domain_evidence": [self._evidence("looks fine")]}, self.ctx)
        self.assertTrue(result["ok"], result)
        self.assertFalse(result["accepted"])
        bad = self._evidence()
        bad["sha256"] = "0" * 64
        result = call_tool("verify", {"before": "same.json", "after": "same.json",
                                      "require_fixed": False,
                                      "domain_evidence": [bad]}, self.ctx)
        self.assertFalse(result["ok"])

    def test_legacy_images_without_evidence_fail_closed(self):
        for records, expected in ((None, "plate_metadata_stale"),
                                  ([], "plate_evidence_incomplete")):
            self._plate()
            stage1 = self.work / self.STAGE1_DIR
            metadata = {"images": 3}
            if records is not None:
                metadata["plate_evidence"] = records
                _write_json(stage1 / "baci_content_list.json", [
                    {"page_idx": 0, "type": "image",
                     "img_path": "images/p{}.png".format(index)}
                    for index in range(3)])
            _write_json(stage1 / "metadata.json", metadata)
            result = self._verify()
            self.assertTrue(result["ok"], result)
            self.assertIn(expected, {
                issue["kind"] for issue in result["quality_gate"]["unresolved"]})
            self.assertFalse(result["accepted"])

    def test_plate_review_must_use_the_recorded_artifact(self):
        self._plate()
        stage1 = self.work / self.STAGE1_DIR
        evidence = self._evidence()
        metadata = json.loads(
            (stage1 / "metadata.json").read_text(encoding="utf-8"))
        metadata["images"] = 1
        metadata["plate_evidence"][0].update(
            img_path="images/plate.png", sha256=evidence["sha256"])
        _write_json(stage1 / "metadata.json", metadata)
        _write_json(stage1 / "baci_content_list.json", [
            {"page_idx": 0, "type": "image", "img_path": "images/plate.png"}])
        other = self.run / "other.png"
        other.write_bytes(b"a different page image")
        mismatched = dict(evidence, path="other.png",
                          sha256=hashlib.sha256(other.read_bytes()).hexdigest())
        self._write("same.json", _report([]))
        result = call_tool("verify", {
            "before": "same.json", "after": "same.json", "require_fixed": False,
            "domain_evidence": [mismatched]}, self.ctx)
        self.assertTrue(result["ok"], result)
        self.assertFalse(result["accepted"])
        result = call_tool("verify", {
            "before": "same.json", "after": "same.json", "require_fixed": False,
            "domain_evidence": [evidence]}, self.ctx)
        self.assertTrue(result["accepted"], result)

    def test_cached_pending_review_is_info_not_blocker(self):
        self._plate(status="pending_review", reason="cached_pairing_unverified")
        result = self._verify()
        self.assertTrue(result["accepted"], result.get("acceptance_reasons"))
        self.assertIn("plate_pending_review", {
            issue["kind"] for issue in result["quality_gate"]["issues"]
            if issue["status"] == "info"})

    def test_plate_gate_reads_stage1_dir_name_not_stage2_engine(self):
        """`structure.engine` 是 Stage2 名（hybrid），Stage1 来源看产物目录名（vlm）。

        这是本门唯一合法的识别口径：同一本书 `discover_stage1()["engine"]` 会是
        "hybrid"，只有 `Path(stage1["dir"]).name` 才是 "vlm"。
        """
        stage1 = self._stage1_dir()
        self._plate()
        structure = json.loads(
            (self.work / "structure.json").read_text(encoding="utf-8"))
        self.assertEqual(structure["engine"], "hybrid")
        info = self.ctx.discover_stage1()
        self.assertEqual(info["engine"], "hybrid")            # Stage2 名（别名）
        self.assertEqual(Path(info["dir"]).name, self.STAGE1_DIR)  # 真实 Stage1 来源
        self.assertEqual(Path(info["dir"]), stage1)
        result = self._verify()
        kinds = {issue["kind"] for issue in result["quality_gate"]["unresolved"]}
        self.assertIn("plate_evidence_pending", kinds, result["quality_gate"])
        self.assertFalse(result["accepted"])

    def test_stage2_engine_alias_is_not_stage1_dir_name(self):
        """反例：`structure.engine="vlm"` 但产物在 `paddleocr/` → 证据门不得触发。

        别名（Stage2 引擎名）与目录名（Stage1 来源）不是一回事：按别名触发会在
        非 VLM 来源的产物上虚构图版证据域。
        """
        structure = json.loads(
            (self.work / "structure.json").read_text(encoding="utf-8"))
        structure["engine"] = "vlm"
        _write_json(self.work / "structure.json", structure)
        _write_json(self.work / "paddleocr" / "metadata.json", {
            "plate_evidence": [{"status": "pending_evidence",
                                "reason": "pairing_geometry_mismatch", "page": 1,
                                "source_blocks": [{"block_index": 9}]}],
        })
        self.ctx = BcaContext(self.work, run_dir=self.run)
        info = self.ctx.discover_stage1()
        self.assertEqual(info["engine"], "vlm")               # Stage2 名（别名）
        self.assertEqual(Path(info["dir"]).name, "paddleocr")  # 真实 Stage1 来源
        result = self._verify()
        kinds = {issue["kind"] for issue in result["quality_gate"]["unresolved"]}
        self.assertFalse([kind for kind in kinds if kind.startswith("plate_")],
                         result["quality_gate"])

    # -- non_content_region：无来源块区域（空白书页/装饰边缘）的处置证据 ---------
    # 它接受的是「这块区域不是内容图版」的处置，不是把区域确认为合法 plate，
    # 也不删除/改写 metadata 里的待审记录。

    #: 千分位归一化 bbox（真实样本 qinhan p98 右侧空白区域）
    NON_CONTENT_BBOX = [513.3, 137.0, 895.0, 491.1]

    def _record(self, **overrides):
        """真实 metadata 里 `reason=image_without_source_block` 记录的最小形态。"""
        record = {"status": "pending_evidence",
                  "reason": "image_without_source_block", "page": 1,
                  "source_blocks": [], "img_path": None, "sha256": None,
                  "bbox": list(self.NON_CONTENT_BBOX)}
        record.update(overrides)
        return record

    def _records(self, records):
        stage1 = self._stage1_dir()
        _write_json(stage1 / "metadata.json", {"plate_evidence": records})
        self.ctx = BcaContext(self.work, run_dir=self.run)

    def _non_content_evidence(self, **overrides):
        """无来源块区域证据：定向到具体区域（bbox），且不带任何块 id。"""
        item = self._evidence()
        item.pop("block_id")
        item.update({"action": "non_content_region", "page": 1,
                     "bbox": list(self.NON_CONTENT_BBOX),
                     "note": "pairing_reviewed：区域为空白书页/装饰边缘，无正文图版"})
        item.update(overrides)
        return item

    def _gate_for(self, domain_evidence):
        self._write("same.json", _report([]))
        return call_tool("verify", {"before": "same.json", "after": "same.json",
                                    "require_fixed": False,
                                    "domain_evidence": domain_evidence}, self.ctx)

    def test_blank_or_decorative_region_accepted_as_exception_only(self):
        record = self._record()
        self._records([record])
        pending = self._verify()
        self.assertFalse(pending["accepted"])
        self.assertIn("plate_evidence_pending", {
            issue["kind"] for issue in pending["quality_gate"]["unresolved"]})

        result = self._gate_for([self._non_content_evidence()])
        self.assertTrue(result["ok"], result.get("error"))
        self.assertTrue(result["accepted"], result.get("acceptance_reasons"))
        gate = result["quality_gate"]
        self.assertEqual(gate["status"], "pass")
        self.assertEqual([issue["kind"] for issue in gate["accepted_exceptions"]],
                         ["plate_non_content_region"])
        exception = gate["accepted_exceptions"][0]
        self.assertEqual(exception["status"], "accepted_exception")
        self.assertIsNone(exception.get("block_id"))
        self.assertEqual(exception["page"], 1)
        self.assertEqual(exception["reason"], "image_without_source_block")
        self.assertFalse([issue for issue in gate["unresolved"]
                          if issue["kind"].startswith("plate_")], gate)
        # 原始 metadata 与待审记录不被改写、不被删除
        metadata = json.loads(
            (self.work / self.STAGE1_DIR / "metadata.json")
            .read_text(encoding="utf-8"))
        self.assertEqual(metadata["plate_evidence"], [record])

    def test_non_content_region_rejects_a_real_block_id(self):
        """无来源块区域不得绑定任何实际块 id（否则就是给正文块开豁免）。"""
        self._records([self._record()])
        result = self._gate_for([self._non_content_evidence(block_id=0)])
        self.assertFalse(result["ok"], result)
        self.assertIn("block_id", result["error"])
        self.assertIn("non_content_region", result["error"])

    def test_non_content_region_action_belongs_to_pseudo_text_only(self):
        self._records([self._record()])
        result = self._gate_for([self._non_content_evidence(kind="contd")])
        self.assertFalse(result["ok"], result)
        self.assertIn("non_content_region", result["error"])

    def test_non_content_region_needs_reason_without_blocks_and_without_image(self):
        cases = {
            "reason": {"reason": "pairing_geometry_mismatch"},
            "source_blocks": {"source_blocks": [{"block_index": 0}]},
            "img_path": {"img_path": "images/p0097_0.png"},
        }
        for label, overrides in cases.items():
            with self.subTest(case=label):
                self._records([self._record(**overrides)])
                result = self._gate_for([self._non_content_evidence()])
                self.assertTrue(result["ok"], result.get("error"))
                gate = result["quality_gate"]
                self.assertEqual(gate["status"], "pending_evidence", gate)
                self.assertEqual(gate["accepted_exceptions"], [])
                self.assertFalse(result["accepted"])

    def test_non_content_region_bbox_must_be_finite_ordered_and_normalized(self):
        missing = object()
        cases = {
            "missing": missing,
            "none": None,
            "three": [513.3, 137.0, 895.0],
            "five": [513.3, 137.0, 895.0, 491.1, 0.0],
            "zero_area": [513.3, 137.0, 513.3, 491.1],
            "reversed": [895.0, 137.0, 513.3, 491.1],
            "negative": [-1.0, 137.0, 895.0, 491.1],
            "over_limit": [513.3, 137.0, 1000.1, 491.1],
            "bool": [513.3, 137.0, True, 491.1],
            "nan": [513.3, 137.0, float("nan"), 491.1],
            "inf": [513.3, 137.0, float("inf"), 491.1],
            "string": [513.3, 137.0, "895.0", 491.1],
            "not_a_list": {"x0": 513.3, "y0": 137.0},
        }
        for label, bbox in cases.items():
            with self.subTest(bbox=label):
                record = self._record()
                if bbox is missing:
                    record.pop("bbox")
                else:
                    record["bbox"] = bbox
                self._records([record])
                result = self._gate_for([self._non_content_evidence()])
                self.assertTrue(result["ok"], result.get("error"))
                gate = result["quality_gate"]
                self.assertEqual(gate["status"], "pending_evidence", gate)
                self.assertEqual(gate["accepted_exceptions"], [])

    def test_non_content_region_must_use_the_recorded_page(self):
        self._records([self._record()])
        result = self._gate_for([self._non_content_evidence(page=2)])
        gate = result["quality_gate"]
        self.assertEqual(gate["status"], "pending_evidence")
        self.assertEqual(gate["accepted_exceptions"], [])
        issue = [item for item in gate["unresolved"]
                 if item["kind"] == "plate_evidence_pending"][0]
        self.assertIn("evidence_page_mismatch", issue)
        self.assertEqual(issue["expected_pages"], [1])

    def test_non_content_region_requires_pairing_reviewed_note(self):
        self._records([self._record()])
        for label in ("no_phrase", "no_note"):
            with self.subTest(case=label):
                evidence = self._non_content_evidence()
                if label == "no_note":
                    evidence.pop("note")
                else:
                    evidence["note"] = "看了一眼，是空白页"
                result = self._gate_for([evidence])
                self.assertTrue(result["ok"], result.get("error"))
                gate = result["quality_gate"]
                self.assertEqual(gate["status"], "pending_evidence", gate)
                self.assertEqual(gate["accepted_exceptions"], [])

    def test_non_content_region_artifact_is_still_hash_checked(self):
        self._records([self._record()])
        forged = self._non_content_evidence()
        forged["sha256"] = "0" * 64
        result = self._gate_for([forged])
        self.assertFalse(result["ok"], result)
        self.assertIn("哈希", result["error"])
        result = self._gate_for([self._non_content_evidence(path="nope.png")])
        self.assertFalse(result["ok"], result)
        self.assertIn("不存在", result["error"])

    def test_non_content_region_does_not_clear_a_real_plate(self):
        """真实图版（有来源块）不得被一条无块区域证据放行。"""
        self._plate()
        result = self._gate_for([self._non_content_evidence()])
        self.assertTrue(result["ok"], result.get("error"))
        gate = result["quality_gate"]
        self.assertEqual(gate["status"], "pending_evidence")
        self.assertEqual(gate["accepted_exceptions"], [])
        self.assertIn("plate_evidence_pending", {
            issue["kind"] for issue in gate["unresolved"]})

    def test_keep_evidence_does_not_clear_a_non_content_region(self):
        self._records([self._record()])
        result = self._gate_for([self._evidence()])
        gate = result["quality_gate"]
        self.assertEqual(gate["status"], "pending_evidence", gate)
        self.assertEqual(gate["accepted_exceptions"], [])

    def test_keep_evidence_without_block_id_is_rejected(self):
        """`block_id=None` 只对 non_content_region 开放，不能当 keep 的通配符。"""
        self._records([self._record()])
        evidence = self._evidence()
        evidence.pop("block_id")
        result = self._gate_for([evidence])
        self.assertFalse(result["ok"], result)
        self.assertIn("block_id", result["error"])

    # -- Fix 1：证据必须定向到具体区域（bbox），非法 bbox 不得崩 ------------------

    #: 同页第二个区域（与 NON_CONTENT_BBOX 完全不重叠）
    OTHER_BBOX = [10.0, 20.0, 300.0, 400.0]

    def _region_pending(self, gate, page=1):
        return [item for item in gate["unresolved"]
                if item["kind"] == "plate_evidence_pending"
                and item.get("page") == page]

    def test_plate_bbox_ok_rejects_huge_integers_without_raising(self):
        """合法 JSON 的超大整数是非法 bbox，不是内部错误。"""
        import bca.diagnose_tools as diagnose_tools
        huge = [10 ** 400, 0, 1, 1]
        self.assertFalse(diagnose_tools._plate_bbox_ok(huge))
        self.assertFalse(diagnose_tools._plate_bbox_ok([0, 0, 10 ** 400, 1]))
        self.assertTrue(diagnose_tools._plate_bbox_ok(self.NON_CONTENT_BBOX))
        self.assertTrue(diagnose_tools._plate_bbox_ok([0, 0, 1000, 1000]))

    def test_huge_integer_bbox_stays_pending_with_diagnostics(self):
        self._records([self._record(bbox=[10 ** 400, 0, 1, 1])])
        result = self._gate_for([self._non_content_evidence()])
        self.assertTrue(result["ok"], result.get("error"))
        gate = result["quality_gate"]
        self.assertEqual(gate["status"], "pending_evidence", gate)
        self.assertEqual(gate["accepted_exceptions"], [])
        issue = self._region_pending(gate)[0]
        self.assertTrue(issue["bbox_invalid"])
        self.assertEqual(issue["expected_pages"], [1])

    def test_invalid_bbox_pending_records_bbox_and_pages(self):
        """非法数据保持 pending：带上实际 bbox 与页码，不用证据豁免。"""
        self._records([self._record(bbox=[300.0, 20.0, 10.0, 400.0])])
        result = self._gate_for([self._non_content_evidence(
            bbox=[300.0, 20.0, 10.0, 400.0])])
        self.assertTrue(result["ok"], result.get("error"))
        gate = result["quality_gate"]
        self.assertEqual(gate["status"], "pending_evidence", gate)
        self.assertEqual(gate["accepted_exceptions"], [])
        issue = self._region_pending(gate)[0]
        self.assertTrue(issue["bbox_invalid"])
        self.assertEqual(issue["bbox"], [300.0, 20.0, 10.0, 400.0])
        self.assertEqual(issue["expected_pages"], [1])

    def test_non_content_region_evidence_must_carry_bbox(self):
        self._records([self._record()])
        evidence = self._non_content_evidence()
        evidence.pop("bbox")
        result = self._gate_for([evidence])
        self.assertFalse(result["ok"], result)
        self.assertIn("bbox", result["error"])
        null_bbox = self._non_content_evidence(bbox=None)
        result = self._gate_for([null_bbox])
        self.assertFalse(result["ok"], result)
        self.assertIn("bbox", result["error"])

    def test_non_content_region_evidence_bbox_must_equal_the_record(self):
        self._records([self._record()])
        mismatched = self._non_content_evidence(bbox=list(self.OTHER_BBOX))
        result = self._gate_for([mismatched])
        self.assertTrue(result["ok"], result.get("error"))
        gate = result["quality_gate"]
        self.assertEqual(gate["status"], "pending_evidence", gate)
        self.assertEqual(gate["accepted_exceptions"], [])
        issue = self._region_pending(gate)[0]
        self.assertEqual(issue["bbox"], self.NON_CONTENT_BBOX)
        self.assertEqual(issue["evidence_bbox_mismatch"][0]["evidence_bbox"],
                         self.OTHER_BBOX)
        # 非法（不可规范化）的证据 bbox 同样不放行
        result = self._gate_for([self._non_content_evidence(bbox=[1, 2, 3])])
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(result["quality_gate"]["accepted_exceptions"], [])

    def test_same_page_two_regions_need_two_matching_evidences(self):
        first = self._record(bbox=list(self.NON_CONTENT_BBOX))
        second = self._record(bbox=list(self.OTHER_BBOX))
        self._records([first, second])

        only_first = self._gate_for([self._non_content_evidence()])
        self.assertTrue(only_first["ok"], only_first.get("error"))
        gate = only_first["quality_gate"]
        self.assertEqual(gate["status"], "pending_evidence", gate)
        self.assertEqual(len(gate["accepted_exceptions"]), 1)
        self.assertEqual(gate["accepted_exceptions"][0]["bbox"],
                         self.NON_CONTENT_BBOX)
        pending = self._region_pending(gate)
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0]["bbox"], self.OTHER_BBOX)
        self.assertFalse(only_first["accepted"])

        # 对称反例：只交第二个区域的证据时，只能接受第二条记录。
        only_second = self._gate_for(
            [self._non_content_evidence(bbox=list(self.OTHER_BBOX))])
        self.assertTrue(only_second["ok"], only_second.get("error"))
        gate = only_second["quality_gate"]
        self.assertEqual(gate["status"], "pending_evidence", gate)
        self.assertEqual([item["bbox"] for item in gate["accepted_exceptions"]],
                         [self.OTHER_BBOX])
        self.assertEqual(
            [item["bbox"] for item in self._region_pending(gate)],
            [self.NON_CONTENT_BBOX])

        both = self._gate_for([
            self._non_content_evidence(),
            self._non_content_evidence(bbox=list(self.OTHER_BBOX)),
        ])
        self.assertTrue(both["ok"], both.get("error"))
        gate = both["quality_gate"]
        self.assertEqual(gate["status"], "pass", gate)
        self.assertEqual(
            sorted(tuple(item["bbox"]) for item in gate["accepted_exceptions"]),
            sorted((tuple(self.NON_CONTENT_BBOX), tuple(self.OTHER_BBOX))))
        self.assertTrue(both["accepted"], both.get("acceptance_reasons"))

    def test_region_records_keep_image_count_reconciliation(self):
        """一张真实图片 + pending_review + 两个区域：不得误触发 incomplete。"""
        record = self._record()
        stage1 = self._stage1_dir()
        _write_json(stage1 / "metadata.json", {
            "images": 1,
            "plate_evidence": [
                {"status": "pending_review", "reason": None, "page": 1,
                 "source_blocks": [{"block_index": 0}],
                 "img_path": "images/plate.png", "sha256": "0" * 64},
                record,
                self._record(bbox=list(self.OTHER_BBOX)),
            ],
        })
        _write_json(stage1 / "baci_content_list.json", [
            {"page_idx": 0, "type": "image", "img_path": "images/plate.png"}])
        self.ctx = BcaContext(self.work, run_dir=self.run)

        result = self._gate_for([
            self._non_content_evidence(),
            self._non_content_evidence(bbox=list(self.OTHER_BBOX)),
        ])
        self.assertTrue(result["ok"], result.get("error"))
        gate = result["quality_gate"]
        kinds = {item["kind"] for item in gate["issues"]}
        self.assertNotIn("plate_evidence_incomplete", kinds)
        self.assertNotIn("plate_image_count_mismatch", kinds)
        self.assertEqual(gate["status"], "pass", gate)
        self.assertEqual(len(gate["accepted_exceptions"]), 2)

    def test_non_content_region_needs_explicit_null_img_path_and_sha256(self):
        without_key = self._record()
        without_key.pop("img_path")
        declared_hash = self._record(sha256="0" * 64)
        empty_path = self._record(img_path="")
        for label, record in (("no_img_path_key", without_key),
                              ("declared_sha256", declared_hash),
                              ("empty_img_path", empty_path)):
            with self.subTest(case=label):
                self._records([record])
                result = self._gate_for([self._non_content_evidence()])
                self.assertTrue(result["ok"], result.get("error"))
                gate = result["quality_gate"]
                self.assertEqual(gate["status"], "pending_evidence", gate)
                self.assertEqual(gate["accepted_exceptions"], [])


class NestedFootnoteGateTest(VerifyQualityGateTest):
    def _nested_book(self, mapped=False, wrong_parent=False, duplicate=False):
        parent = {"id": 10, "page": 1, "type": "image", "level": -1,
                  "source_id": "book:0", "source_label": "image", "content": None,
                  "bbox": [0, 0, 1, 1], "contd": -1, "image": -1}
        other = {"id": 11, "page": 1, "type": "image", "level": -1,
                 "source_id": "book:9", "source_label": "image", "content": None,
                 "bbox": [0, 0, 1, 1], "contd": -1, "image": -1}
        blocks = [parent, other]
        if mapped:
            blocks.append({"id": 20, "page": 1, "type": "image_footnote", "level": -1,
                           "source_id": "book:0.fn0", "source_label": "image",
                           "content": "图下说明", "bbox": [0, 0, 1, 1],
                           "contd": -1, "image": 11 if wrong_parent else 10})
        work = self._book(blocks)
        _write_json(work / "paddleocr" / "baci_content_list.json", [{
            "type": "image", "page_idx": 0, "bbox": [0, 0, 1, 1],
            "image_footnote": ["相同注文", "相同注文"] if duplicate else ["图下说明"],
        }])
        self.ctx.invalidate()
        return work

    def _nested_issues(self, result):
        self.assertTrue(result["ok"], result.get("error"))
        return [issue for issue in result["quality_gate"]["unresolved"]
                if issue["kind"] == "nested_note_unmapped"]

    def test_nested_restore_clears_default_gate(self):
        self._nested_book()
        self._no_change_reports()
        result = call_tool("verify", {"require_fixed": False}, self.ctx)
        issues = self._nested_issues(result)
        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0]["reason"], "missing_binding")
        self.assertEqual(issues[0]["required_action"], ["nested_note_restore"])
        inserted = call_tool("popo_insert", {
            "items": [{"stage1_idx": 0, "position": {"after_id": 10},
                       "set": {"type": "image_footnote", "content": "图下说明"}}],
            "reason": "按原嵌套字段恢复", "evidence": "Stage1 image_footnote[0]",
            "dry_run": False,
        }, self.ctx)
        self.assertTrue(inserted["ok"], inserted.get("error"))
        self.ctx.invalidate()
        result = call_tool("verify", {"require_fixed": False}, self.ctx)
        self.assertEqual(self._nested_issues(result), [])

    def test_nested_relink_clears_default_gate(self):
        self._nested_book(mapped=True, wrong_parent=True)
        self._no_change_reports()
        result = call_tool("verify", {"require_fixed": False}, self.ctx)
        issues = self._nested_issues(result)
        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0]["reason"], "wrong_parent")
        self.assertEqual(issues[0]["required_action"], ["nested_note_relink"])
        updated = call_tool("popo_update", {
            "op": "update", "edits": [{"id": 20, "set": {"image": 10}}],
            "reason": "按原source_id纠正父图", "evidence": "book:0.fn0→book:0",
            "dry_run": False,
        }, self.ctx)
        self.assertTrue(updated["ok"], updated.get("error"))
        self.ctx.invalidate()
        result = call_tool("verify", {"require_fixed": False}, self.ctx)
        self.assertEqual(self._nested_issues(result), [])

    def test_duplicate_nested_content_requires_source_review(self):
        self._nested_book(duplicate=True)
        self._no_change_reports()
        result = call_tool("verify", {"require_fixed": False}, self.ctx)
        issues = self._nested_issues(result)
        self.assertEqual(len(issues), 2)
        self.assertEqual({issue["reason"] for issue in issues}, {"ambiguous_content"})
        self.assertEqual({tuple(issue["required_action"]) for issue in issues},
                         {("nested_note_source_review",)})

    def test_nested_audit_unavailable_fails_closed(self):
        work = self._nested_book()
        (work / "paddleocr" / "baci_content_list.json").unlink()
        self.ctx.invalidate()
        self._no_change_reports()
        result = call_tool("verify", {"require_fixed": False}, self.ctx)
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(result["quality_gate"]["status"], "fail")
        kinds = {issue["kind"] for issue in result["quality_gate"]["unresolved"]}
        self.assertIn("footnote_audit_unavailable", kinds)


class SourceHeadingLeadCoverageTest(unittest.TestCase):
    """病例367：原章号几何候选与有效归属核销，绝不自动建立关系。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.raw = [
            {"type": "text", "text": "Chapter Name", "text_level": 1,
             "page_idx": 0, "bbox": [300, 200, 500, 230]},
            {"type": "header", "text": "1", "page_idx": 0,
             "bbox": [480, 120, 520, 140]},
        ]
        self.blocks = [
            {"id": 1, "type": "text", "source_id": "baci:1",
             "source_label": "header", "content": "1", "page": 1,
             "bbox": [0.48, 0.12, 0.52, 0.14], "contd": -1, "level": -1,
             "image": -1},
            {"id": 2, "type": "title", "source_id": "baci:0",
             "source_label": "text", "content": "Chapter Name", "page": 1,
             "bbox": [0.3, 0.2, 0.5, 0.23], "contd": -1, "level": 1,
             "image": -1, "title_level": 1},
        ]
        self.work = _make_book(self.root, self.blocks, {
            "toc_entries": [{"text": "Chapter Name", "level": 1, "page": 1}],
        })
        _write_json(self.work / "paddleocr" / "baci_content_list.json", self.raw)
        self.work = self.work.rename(self.root / "baci")
        self.ctx = BcaContext(self.work, run_dir=self.root / "run")

    def tearDown(self):
        self.tmp.cleanup()

    def _coverage(self):
        result = call_tool("diagnose", {"include_quality_gate": True}, self.ctx)
        self.assertTrue(result["ok"], result.get("error"))
        self.assertIn("source_heading_lead_coverage", result)
        return result

    def _attach(self):
        from heading_attachments import block_sha256
        from PIL import Image
        image = self.root / "page.png"
        Image.new("RGB", (4, 4), "white").save(image)
        digest = hashlib.sha256(image.read_bytes()).hexdigest()
        sealed = self.work / "heading_evidence" / (digest + ".png")
        sealed.parent.mkdir()
        sealed.write_bytes(image.read_bytes())
        record = {"version": 1, "source_id": "baci:1", "target_source_id": "baci:0",
                  "source_sha256": block_sha256(self.blocks[0]),
                  "target_sha256": block_sha256(self.blocks[1]), "page": 1,
                  "layout": "single_column_horizontal", "note": "原页已核章号在章题上方",
                  "evidence": {"kind": "page_image", "path": "heading_evidence/" + digest + ".png",
                               "sha256": digest, "page": 1}}
        structure = json.loads((self.work / "structure.json").read_text(encoding="utf-8"))
        structure["heading_attachments"] = [record]
        _write_json(self.work / "structure.json", structure)
        self.ctx.invalidate()

    def test_present_source_without_attachment_is_pending(self):
        result = self._coverage()
        coverage = result["source_heading_lead_coverage"]
        self.assertEqual(coverage["total"], 1)
        issue = coverage["items"][0]
        self.assertEqual(issue["kind"], "source_heading_lead_unaccounted")
        self.assertEqual(issue["reason"], "missing_valid_attachment")
        self.assertEqual(issue["source_id"], "baci:1")
        self.assertEqual(issue["target_source_id"], "baci:0")
        self.assertTrue(issue["source_present"])
        self.assertEqual(issue["required_action"], ["review_heading_lead"])

    def test_missing_source_is_not_replaced_by_merged_heading_text(self):
        self.blocks.pop(0)
        self.blocks[0]["content"] = "1 Chapter Name"
        _write_json(self.work / "popo_blocks.json", self.blocks)
        self.ctx.invalidate()
        issue = self._coverage()["source_heading_lead_coverage"]["items"][0]
        self.assertEqual(issue["reason"], "missing_source")
        self.assertFalse(issue["source_present"])

    def test_valid_attachment_clears_only_its_candidate(self):
        self._attach()
        result = self._coverage()
        self.assertEqual(result["source_heading_lead_coverage"]["total"], 0)
        self.assertEqual(result["source_heading_lead_coverage"]["items"], [])

    def test_stale_attachment_sha_does_not_clear_candidate(self):
        self._attach()
        self.blocks[0]["content"] = "9"
        _write_json(self.work / "popo_blocks.json", self.blocks)
        self.ctx.invalidate()
        self.assertEqual(self._coverage()["source_heading_lead_coverage"]["total"], 1)

    def test_page_number_below_title_and_section_are_not_candidates(self):
        self.raw[1].update({"type": "page_number", "bbox": [480, 800, 520, 820]})
        _write_json(self.work / "paddleocr" / "baci_content_list.json", self.raw)
        self.ctx.invalidate()
        self.assertEqual(self._coverage()["source_heading_lead_coverage"]["total"], 0)
        self.raw[1].update({"type": "header", "bbox": [480, 120, 520, 140]})
        self.blocks[1]["level"] = 2
        _write_json(self.work / "paddleocr" / "baci_content_list.json", self.raw)
        _write_json(self.work / "popo_blocks.json", self.blocks)
        self.ctx.invalidate()
        self.assertEqual(self._coverage()["source_heading_lead_coverage"]["total"], 0)

    def test_invalid_geometry_does_not_create_a_candidate(self):
        for bbox in ([480, 120, 480, 140], [10**400, 120, 520, 140]):
            with self.subTest(bbox=bbox):
                self.raw[1]["bbox"] = bbox
                _write_json(self.work / "paddleocr" / "baci_content_list.json", self.raw)
                self.ctx.invalidate()
                self.assertEqual(self._coverage()["source_heading_lead_coverage"]["total"], 0)

    def test_malformed_current_source_is_pending_not_an_error(self):
        self.blocks[0]["content"] = None
        _write_json(self.work / "popo_blocks.json", self.blocks)
        self.ctx.invalidate()
        result = self._coverage()
        self.assertEqual(result["source_heading_lead_coverage"]["items"][0]["reason"],
                         "source_identity_mismatch")


if __name__ == "__main__":
    unittest.main(verbosity=2)
