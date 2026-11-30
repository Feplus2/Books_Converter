# -*- coding: utf-8 -*-
"""tests/test_bca_agent.py — BCA Loop v0（规则策略执行器）测试。

全部用 tempfile 合成最小书（fitz 造小 PDF）；真实书只在 _regress 运行脚本里跑。
"""

import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import bca  # noqa: E402,F401  （触发工具模块注册）
from bca.context import BcaContext  # noqa: E402
from bca.registry import TOOLS  # noqa: E402
import bca_agent.loop as loop_module  # noqa: E402
from bca_agent import run_case  # noqa: E402


def _write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def _make_book(root, popo_blocks, content_list, pdf_pages, toc_entries):
    work = root / "book"
    _write_json(work / "structure.json", {
        "engine": "hybrid",
        "popo_blocks_file": "popo_blocks.json",
        "metadata": {"title": "测试书", "language": "zh"},
        "front_matter": [],
        "body": [],
        "back_matter": [],
        "noise_ranges": [],
        "toc_entries": toc_entries,
    })
    _write_json(work / "popo_blocks.json", popo_blocks)
    engine = work / "paddleocr"
    _write_json(engine / "baci_content_list.json", content_list)
    (engine / "baci.md").write_text("# test\n", encoding="utf-8")
    (engine / "images").mkdir(parents=True, exist_ok=True)
    (work / "epub").mkdir(parents=True, exist_ok=True)

    import fitz
    doc = fitz.open()
    for text in pdf_pages:
        page = doc.new_page()
        page.insert_text((72, 72), text, fontsize=12)
    pdf = root / "source.pdf"
    doc.save(str(pdf))
    doc.close()
    return work, pdf


class AgentLoopTestBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def make_promote_book(self):
        popo = [{"id": 1, "page": 1, "type": "text", "level": -1,
                 "content": "Part Two", "bbox": [0.1, 0.1, 0.9, 0.2]}]
        content_list = [{"page_idx": 0, "type": "text", "text": "Part Two"}]
        return _make_book(self.root, popo, content_list,
                          ["Part Two"], [{"text": "Part Two", "level": 1, "page": 1}])

    def ctx_for(self, work, pdf):
        return BcaContext(work, run_dir=self.root / "run", pdf_path=pdf)

    def case_promote(self):
        return {"case_id": "promote", "kind": "text_title_promote",
                "params": {"block_id": 1}, "render": False,
                "content_check": False, "refresh_exports": False}


class PreviewTest(AgentLoopTestBase):
    def test_preview_does_not_modify(self):
        work, pdf = self.make_promote_book()
        ctx = self.ctx_for(work, pdf)
        out = run_case(ctx, self.case_promote(), apply=False)
        self.assertEqual(out["status"], "preview_ready")
        blocks = json.loads((work / "popo_blocks.json").read_text(encoding="utf-8"))
        self.assertEqual(blocks[0]["type"], "text")
        self.assertEqual(blocks[0]["level"], -1)
        self.assertIn("previews", out["result"])
        self.assertTrue(Path(out["journal"]).is_file())
        self.assertFalse((self.root / "run" / "backups").exists())


class ApplyTest(AgentLoopTestBase):
    def test_apply_promote(self):
        work, pdf = self.make_promote_book()
        ctx = self.ctx_for(work, pdf)
        out = run_case(ctx, self.case_promote(), apply=True)
        self.assertEqual(out["status"], "applied", out)
        blocks = json.loads((work / "popo_blocks.json").read_text(encoding="utf-8"))
        self.assertEqual(blocks[0]["type"], "title")
        self.assertEqual(blocks[0]["level"], 1)
        backup_dir = self.root / "run" / "backups"
        self.assertTrue(backup_dir.is_dir())
        self.assertGreaterEqual(len(list(backup_dir.iterdir())), 1)
        result_path = self.root / "run" / "agent" / "promote.result.json"
        self.assertTrue(result_path.is_file())
        journal_lines = Path(out["journal"]).read_text(encoding="utf-8").strip().splitlines()
        events = [json.loads(line)["event"] for line in journal_lines]
        self.assertIn("detect", events)
        self.assertIn("tool_call", events)
        self.assertIn("case_end", events)

    def test_rollback_on_apply_failure(self):
        work, pdf = self.make_promote_book()
        ctx = self.ctx_for(work, pdf)
        real_call = loop_module.call_tool

        def fake_call(tool, params, call_ctx):
            if (tool == "popo_update" and params.get("dry_run") is False
                    and params.get("op", "update") == "update"):
                return {"ok": False, "error": "模拟 apply 失败"}
            if tool == "snapshot" and params.get("action") == "rollback":
                return {"ok": True, "restored": ["popo_blocks.json"]}
            return real_call(tool, params, call_ctx)

        with mock.patch.object(loop_module, "call_tool", side_effect=fake_call):
            out = run_case(ctx, self.case_promote(), apply=True)
        self.assertEqual(out["status"], "escalate")
        self.assertTrue(out["result"]["needs_human"])
        self.assertIn("已回滚", out["result"]["reason"])
        self.assertTrue(out["result"]["rollback"]["ok"])
        self.assertTrue(out["products_stale"])
        self.assertTrue(out["result"]["products_stale"])
        self.assertTrue(out["result"]["rollback"]["products_stale"])
        self.assertIn("重渲", out["result"]["reason"])
        events = [json.loads(line)["event"] for line in
                  Path(out["journal"]).read_text(encoding="utf-8").splitlines()]
        self.assertIn("products_stale", events)

    def test_no_strategy_escalates(self):
        work, pdf = self.make_promote_book()
        ctx = self.ctx_for(work, pdf)
        case = {"case_id": "unknown", "kind": "no_such_kind"}
        out = run_case(ctx, case, apply=False)
        self.assertEqual(out["status"], "escalate")
        self.assertIn("没有匹配的策略", out["result"]["reason"])

    def test_budget_exceeded_stops(self):
        work, pdf = self.make_promote_book()
        ctx = self.ctx_for(work, pdf)
        case = self.case_promote()
        case["budget"] = {"max_tool_calls": 1}
        out = run_case(ctx, case, apply=False)
        self.assertEqual(out["status"], "escalate")
        self.assertIn("预算耗尽", out["result"]["reason"])


class InsertStrategyTest(AgentLoopTestBase):
    @unittest.skipUnless("popo_insert" in TOOLS, "popo_insert 尚未注册（v0.2 工具）")
    def test_insert_missing_stage1_title(self):
        popo = [{"id": 1, "page": 1, "type": "text", "level": -1, "content": "Body"}]
        content_list = [
            {"page_idx": 0, "type": "text", "text": "Body"},
            {"page_idx": 1, "type": "header", "text": "Introduction",
             "bbox": [142, 101, 230, 131]},
        ]
        work, pdf = _make_book(self.root, popo, content_list,
                               ["Body", "Introduction"],
                               [{"text": "Introduction", "level": 2, "page": 2}])
        ctx = self.ctx_for(work, pdf)
        case = {"case_id": "insert", "kind": "insert_missing_stage1_title",
                "params": {"stage1_idx": 1, "before_id": 1, "page": 2},
                "render": False, "content_check": False, "refresh_exports": False}
        out = run_case(ctx, case, apply=True)
        self.assertEqual(out["status"], "applied", out)
        blocks = json.loads((work / "popo_blocks.json").read_text(encoding="utf-8"))
        inserted = [b for b in blocks if b.get("content") == "Introduction"]
        self.assertEqual(len(inserted), 1)
        self.assertEqual(inserted[0]["type"], "title")
        self.assertEqual(inserted[0]["level"], 2)
        self.assertEqual(inserted[0]["page"], 2)
        body = next(b for b in blocks if b.get("content") == "Body")
        self.assertGreater(blocks.index(inserted[0]), -1)
        self.assertGreater(inserted[0].get("id"), body.get("id"))


class UnescapeStrategyTest(AgentLoopTestBase):
    @unittest.skipUnless("popo_update" in TOOLS, "popo_update 尚未注册")
    def test_unescape_escaped_markdown(self):
        popo = [
            {"id": 1, "page": 1, "type": "text", "level": -1,
             "content": "around \\$3 and \\_x"},
            {"id": 2, "page": 1, "type": "text", "level": -1,
             "content": "math \\$x$ and \\$y"},
        ]
        content_list = [{"page_idx": 0, "type": "text", "text": "x"}]
        work, pdf = _make_book(self.root, popo, content_list, ["x"], [])
        ctx = self.ctx_for(work, pdf)
        case = {"case_id": "unescape", "kind": "md_unescape", "params": {},
                "render": False, "content_check": False, "refresh_exports": False}
        out = run_case(ctx, case, apply=True)
        self.assertEqual(out["status"], "applied", out)
        blocks = json.loads((work / "popo_blocks.json").read_text(encoding="utf-8"))
        self.assertEqual(blocks[0]["content"], "around $3 and _x")
        self.assertEqual(blocks[1]["content"], "math \\$x$ and \\$y")
        events = [json.loads(line) for line in Path(out["journal"]).read_text(
            encoding="utf-8").strip().splitlines()]
        detect = [e for e in events if e["event"] == "detect"][0]
        self.assertTrue(detect["result"]["skipped"])


class FormatCheckInvariantTest(AgentLoopTestBase):
    def _make_format_book(self):
        """合成一本三格式小书：epub 缺页脚注，md/tex 有 → 应触发关键不变量回滚。"""
        import zipfile as _zip
        popo = [
            {"id": 1, "page": 1, "type": "text", "level": -1, "content": "Part Two"},
            {"id": 2, "page": 1, "type": "page_footnote", "level": -1,
             "content": "① 这是一条足够长的前页注文内容甲乙丙丁"},
        ]
        content_list = [{"page_idx": 0, "type": "text", "text": "Part Two"}]
        work, pdf = _make_book(self.root, popo, content_list, ["Part Two"], [])
        # EPUB：有正文、缺注文
        with _zip.ZipFile(work / "epub" / "book.epub", "w") as archive:
            archive.writestr("EPUB/chapter_001.xhtml",
                             "<html><body><h1>Part Two</h1><p>Part Two</p></body></html>")
        # MD/TEX：有正文、有注文
        (work / "md").mkdir(exist_ok=True)
        note = "这是一条足够长的前页注文内容甲乙丙丁"
        (work / "md" / "book.md").write_text(
            "# Part Two\n\nPart Two\n\n" + note + "\n", encoding="utf-8")
        (work / "tex").mkdir(exist_ok=True)
        (work / "tex" / "book.tex").write_text(
            "\\chapter*{Part Two}\nPart Two\n\\footnote{" + note + "}\n", encoding="utf-8")
        return work, pdf

    def test_format_footnote_loss_rolls_back(self):
        if "check_format_consistency" not in TOOLS:
            self.skipTest("check_format_consistency 尚未注册")
        work, pdf = self._make_format_book()
        ctx = BcaContext(work, run_dir=self.root / "run", pdf_path=pdf)
        case = {"case_id": "fmt", "kind": "text_title_promote",
                "params": {"block_id": 1}, "render": False,
                "content_check": False, "refresh_exports": False}
        out = run_case(ctx, case, apply=True)
        self.assertEqual(out["status"], "escalate")
        self.assertTrue(out["result"]["needs_human"])
        self.assertIn("三格式关键一致性", out["result"]["reason"])
        self.assertTrue(out["result"]["rollback"]["ok"])
        self.assertTrue(out["result"]["products_stale"])
        self.assertTrue(out["result"]["rollback"]["products_stale"])
        self.assertIn("重渲", out["result"]["reason"])
        self.assertFalse(out["result"]["format_check"]["critical_ok"])
        blocks = json.loads((work / "popo_blocks.json").read_text(encoding="utf-8"))
        self.assertEqual(blocks[0]["type"], "text")  # 已回滚


class EscalationStrategyTest(AgentLoopTestBase):
    def test_missing_in_epub_escalates(self):
        popo = [{"id": 1, "page": 1, "type": "text", "level": -1,
                 "content": "this content disappeared from epub"}]
        content_list = [{"page_idx": 0, "type": "text", "text": "x"}]
        work, pdf = _make_book(self.root, popo, content_list, ["x"], [])
        with zipfile.ZipFile(work / "epub" / "test.epub", "w") as archive:
            archive.writestr("EPUB/chapter_001.xhtml",
                             "<html><body><p>other content</p></body></html>")
        ctx = self.ctx_for(work, pdf)
        case = {"case_id": "missing", "kind": "missing_in_epub",
                "params": {"pages": [1]}, "render": False,
                "content_check": False, "refresh_exports": False}
        out = run_case(ctx, case, apply=False)
        self.assertEqual(out["status"], "escalate")
        self.assertTrue(out["result"]["needs_human"])
        self.assertGreaterEqual(len(out["result"]["missing"]), 1)
        self.assertEqual(out["result"]["missing"][0]["id"], 1)


class LoopToolMigrationTest(AgentLoopTestBase):
    """第 5 场工具治理：loop 必须只调用新工具名（旧名已从注册表移除）。"""

    def test_loop_uses_new_tool_names(self):
        work, pdf = self.make_promote_book()
        ctx = self.ctx_for(work, pdf)
        recorded = []
        real_call = loop_module.call_tool

        def recording_call(tool, params, call_ctx):
            recorded.append((tool, dict(params or {})))
            return real_call(tool, params, call_ctx)

        case = self.case_promote()
        with mock.patch.object(loop_module, "call_tool", side_effect=recording_call):
            out = run_case(ctx, case, apply=True)
        self.assertEqual(out["status"], "applied", out)
        names = [tool for tool, _params in recorded]
        for required in ("diagnose", "popo_update", "snapshot"):
            self.assertIn(required, names)
        for legacy in ("exam", "format_audit", "rollback", "diff_report",
                       "render_epub", "refresh_exports", "popo_unescape",
                       # 2026-11-01 工具合并：backup 并入 snapshot(action=create)
                       "backup"):
            self.assertNotIn(legacy, names)
        snapshots = [params for tool, params in recorded if tool == "snapshot"]
        self.assertTrue(any(params.get("action") == "diff" for params in snapshots))
        self.assertTrue(any(params.get("action") == "create" for params in snapshots),
                        "写前快照必须走 snapshot(action=create)")

    def test_render_and_refresh_use_one_render_outputs_call(self):
        work, pdf = self.make_promote_book()
        ctx = self.ctx_for(work, pdf)
        calls = []
        real_call = loop_module.call_tool

        def fake_call(tool, params, call_ctx):
            calls.append((tool, dict(params or {})))
            if tool == "render_outputs":
                return {"ok": True, "formats": params.get("formats"),
                        "epub": {"epub_path": "fake.epub", "bytes": 1},
                        "produced": {"epub": ["fake.epub"],
                                     "md": ["fake.md"], "tex": ["fake.tex"]}}
            if tool == "compare_epub_text":
                return {"ok": True, "content_preserved": True,
                        "real_loss": [], "chars_before": 10, "chars_after": 10}
            return real_call(tool, params, call_ctx)

        case = self.case_promote()
        case["render"] = True
        case["refresh_exports"] = True
        with mock.patch.object(loop_module, "call_tool", side_effect=fake_call):
            out = run_case(ctx, case, apply=True)
        self.assertEqual(out["status"], "applied", out)
        renders = [params for tool, params in calls if tool == "render_outputs"]
        self.assertEqual(len(renders), 1, "render+refresh 必须合并成一次 render_outputs")
        self.assertEqual(renders[0]["formats"], ["epub", "md", "tex"])
        self.assertFalse(renders[0]["dry_run"])
        self.assertEqual(out["result"]["render"]["formats"],
                         ["epub", "md", "tex"])


class FootnoteHighConfidenceStrategyTest(AgentLoopTestBase):
    def make_footnote_book(self, include_weak=True):
        popo = [
            {"id": 1, "page": 1, "type": "text", "level": -1,
             "content": "正文 $^{①}$，第二个引用 $^{②}$。"},
            {"id": 10, "page": 1, "type": "page_footnote", "level": -1,
             "content": "① 第一条注文"},
            {"id": 11, "page": 1, "type": "page_footnote", "level": -1,
             "content": "② 第二条注文"},
        ]
        if include_weak:
            popo.extend([
                {"id": 2, "page": 2, "type": "text", "level": -1,
                 "content": "需要页图的弱候选 $^{9}$。"},
                {"id": 12, "page": 2, "type": "page_footnote", "level": -1,
                 "content": "没有编号的注文"},
            ])
        return _make_book(self.root, popo, [], ["第一页", "第二页"], [])

    def case_footnotes(self):
        return {"case_id": "footnote-high", "kind": "footnote_high_confidence_bind",
                "params": {"batch_size": 1}, "render": False,
                "content_check": False, "refresh_exports": False}

    def test_preview_is_readonly_and_only_plans_unique_high_candidates(self):
        work, pdf = self.make_footnote_book()
        ctx = self.ctx_for(work, pdf)
        out = run_case(ctx, self.case_footnotes(), apply=False)
        self.assertEqual(out["status"], "preview_ready", out)
        bindings = out["result"]["plan"][0]["params"]["bindings"]
        self.assertEqual(len(bindings), 2)
        self.assertEqual({item["note_block_id"] for item in bindings}, {10, 11})
        self.assertTrue(all(item["confidence"] == "high" for item in bindings))
        self.assertFalse((work / "footnote_bindings.json").exists())
        self.assertFalse((self.root / "run" / "backups").exists())

    def test_apply_binds_high_atomically_and_preserves_weak_marker(self):
        from bca.registry import call_tool
        work, pdf = self.make_footnote_book()
        ctx = self.ctx_for(work, pdf)
        before = (work / "popo_blocks.json").read_bytes()
        out = run_case(ctx, self.case_footnotes(), apply=True)
        self.assertEqual(out["status"], "applied", out)
        audit = call_tool("footnote_audit", {"report_unbound": "all"}, ctx)
        self.assertEqual(audit["counts"]["markers_bound"], 2)
        self.assertEqual(audit["counts"]["unbound_markers_total"], 1)
        self.assertEqual((work / "popo_blocks.json").read_bytes(), before)
        document = json.loads((work / "footnote_bindings.json").read_text(encoding="utf-8"))
        self.assertEqual(len(document["bindings"]), 2)
        self.assertTrue(all(item["confidence"] == "high"
                            for item in document["bindings"]))

    def test_ambiguous_or_unrenderable_high_targets_do_not_bind(self):
        from bca_agent import strategies
        from bca_agent.strategies import get_strategy
        work, pdf = self.make_footnote_book(include_weak=False)
        ctx = self.ctx_for(work, pdf)
        real_call = strategies.call_tool

        def candidates(note_id, note_kind):
            return [{"note_block_id": note_id, "note_kind": note_kind,
                     "confidence": "high",
                     "evidence": [{"kind": "endnote", "detail": "测试"}]}]

        def fake_call(tool, params, call_ctx):
            if tool == "footnote_candidates":
                return {"ok": True, "truncated": False, "markers": [
                    {"marker_block_id": 1, "page": 1, "marker": "①",
                     "candidates": candidates(20, "text")},
                    {"marker_block_id": 1, "page": 1, "marker": "②",
                     "candidates": candidates(11, "page_footnote")
                     + candidates(21, "text")},
                ]}
            return real_call(tool, params, call_ctx)

        with mock.patch.object(strategies, "call_tool", side_effect=fake_call):
            detection = get_strategy("footnote_high_confidence_bind").detect(
                ctx, self.case_footnotes(), {})
        self.assertEqual(detection["status"], "escalate")
        self.assertFalse((work / "footnote_bindings.json").exists())

    def rollback_after_format_failure(self, existing):
        work, pdf = self.make_footnote_book()
        (work / "md").mkdir()
        binding_path = work / "footnote_bindings.json"
        if existing:
            _write_json(binding_path, {"version": 1, "bindings": [],
                                       "unbound": [], "notes_unreferenced": []})
        before = binding_path.read_bytes() if binding_path.exists() else None
        ctx = self.ctx_for(work, pdf)
        real_call = loop_module.call_tool

        def fake_call(tool, params, call_ctx):
            if tool == "check_format_consistency":
                return {"ok": True, "consistent": False,
                        "formats": {}, "cover": {"consistent": True},
                        "footnotes": {"md": {"missing_total": 1}}}
            return real_call(tool, params, call_ctx)

        with mock.patch.object(loop_module, "call_tool", side_effect=fake_call):
            out = run_case(ctx, self.case_footnotes(), apply=True)
        self.assertEqual(out["status"], "escalate", out)
        rollback = out["result"]["rollback"]
        self.assertTrue(rollback["ok"], rollback)
        if existing:
            self.assertEqual(binding_path.read_bytes(), before)
            self.assertIn("footnote_bindings.json", rollback["restored"])
        else:
            self.assertFalse(binding_path.exists())
            self.assertIn("footnote_bindings.json", rollback["removed"])
        pre = self.root / "run" / "backups" / rollback["pre_rollback_snapshot"]
        self.assertTrue((pre / "footnote_bindings.json").is_file())
        self.assertTrue(any(change.get("file") == "footnote_bindings.json"
                            for change in out["result"]["diff"]["changes"]))

    def test_rollback_removes_binding_created_after_snapshot(self):
        self.rollback_after_format_failure(existing=False)

    def test_rollback_restores_existing_binding_file(self):
        self.rollback_after_format_failure(existing=True)


class FootnoteRebuildStrategyTest(AgentLoopTestBase):
    """footnote_high_confidence_bind 只有在旧文件存在结构硬失效时才规划 rebuild。"""

    def make_drift_book(self):
        popo = [
            {"id": 1, "page": 1, "type": "text", "level": -1,
             "content": "正文 $^{①}$，第二个引用 $^{②}$。"},
            {"id": 10, "page": 1, "type": "page_footnote", "level": -1,
             "content": "① 第一条注文"},
            {"id": 11, "page": 1, "type": "page_footnote", "level": -1,
             "content": "② 第二条注文"},
            {"id": 2, "page": 2, "type": "text", "level": -1,
             "content": "漂移后的块 $^{③}$。"},
            {"id": 12, "page": 2, "type": "page_footnote", "level": -1,
             "content": "③ 第三条注文"},
        ]
        return _make_book(self.root, popo, [], ["第一页", "第二页"], [])

    def _row(self, block_id, marker, note_id, confidence, detail):
        return {"marker_block_id": block_id, "page": 1, "marker": marker,
                "note_block_id": note_id, "confidence": confidence,
                "evidence": {"kind": "same_page", "detail": detail}}

    def legacy_with_drift(self):
        """块 2 旧行是 ① → 12，块内容漂移后只剩 ③：marker_not_in_block。"""
        return {"version": 1, "book": "book",
                "bindings": [
                    self._row(1, "①", 10, "high", "同页 p1"),
                    self._row(1, "②", 11, "medium", "编号对应"),
                    self._row(2, "①", 12, "medium", "已漂移的旧行"),
                ],
                "unbound": [], "notes_unreferenced": []}

    def legacy_all_valid(self):
        return {"version": 1, "book": "book",
                "bindings": [self._row(1, "①", 10, "high", "同页 p1")],
                "unbound": [], "notes_unreferenced": []}

    def case_footnotes(self):
        return {"case_id": "footnote-rebuild", "kind": "footnote_high_confidence_bind",
                "params": {"batch_size": 10}, "render": False,
                "content_check": False, "refresh_exports": False}

    def test_preview_plans_rebuild_only_when_structural_invalid(self):
        work, pdf = self.make_drift_book()
        _write_json(work / "footnote_bindings.json", self.legacy_with_drift())
        before = (work / "footnote_bindings.json").read_bytes()
        ctx = self.ctx_for(work, pdf)
        out = run_case(ctx, self.case_footnotes(), apply=False)
        self.assertEqual(out["status"], "preview_ready", out)
        plan = out["result"]["plan"][0]
        self.assertEqual(plan["tool"], "footnote_bind")
        self.assertTrue(plan["params"].get("rebuild_invalid"))
        self.assertEqual(out["result"]["previews"][0]["params"]["dry_run"], True)
        bindings = plan["params"]["bindings"]
        self.assertEqual([(item["marker_block_id"], item["marker"])
                          for item in bindings], [(2, "③")])
        self.assertTrue(all(item["confidence"] == "high" for item in bindings))
        self.assertEqual((work / "footnote_bindings.json").read_bytes(), before)
        self.assertFalse((self.root / "run" / "backups").exists())

    def test_no_structural_invalid_plans_plain_append(self):
        work, pdf = self.make_drift_book()
        _write_json(work / "footnote_bindings.json", self.legacy_all_valid())
        before = (work / "footnote_bindings.json").read_bytes()
        ctx = self.ctx_for(work, pdf)
        out = run_case(ctx, self.case_footnotes(), apply=False)
        self.assertEqual(out["status"], "preview_ready", out)
        params = out["result"]["plan"][0]["params"]
        self.assertFalse(params.get("rebuild_invalid"))
        self.assertEqual(len(params["bindings"]), 2)  # ② / ③ 各自唯一 high
        self.assertEqual((work / "footnote_bindings.json").read_bytes(), before)

    def test_apply_archives_drift_and_preserves_valid_rows(self):
        work, pdf = self.make_drift_book()
        _write_json(work / "footnote_bindings.json", self.legacy_with_drift())
        ctx = self.ctx_for(work, pdf)
        out = run_case(ctx, self.case_footnotes(), apply=True)
        self.assertEqual(out["status"], "applied", out)
        document = json.loads(
            (work / "footnote_bindings.json").read_text(encoding="utf-8"))
        keys = {(item["marker_block_id"], item["marker"])
                for item in document["bindings"]}
        self.assertEqual(keys, {(1, "①"), (1, "②"), (2, "③")})
        log = document["rebuild_log"]
        self.assertEqual(len(log), 1)
        archived = log[0]["removed"]
        self.assertEqual([(item["binding"]["marker_block_id"],
                           item["binding"]["marker"]) for item in archived],
                         [(2, "①")])
        self.assertEqual(archived[0]["invalid_reason"],
                         "binding_marker_not_in_block")
        self.assertEqual(archived[0]["status"], "pending")
        backups = self.root / "run" / "backups"
        self.assertTrue(backups.is_dir())
        self.assertTrue(any((path / "footnote_bindings.json").is_file()
                            for path in backups.iterdir() if path.is_dir()))

    def test_weak_candidates_do_not_touch_stale_rows(self):
        from bca_agent import strategies
        from bca_agent.strategies import get_strategy
        work, pdf = self.make_drift_book()
        _write_json(work / "footnote_bindings.json", self.legacy_with_drift())
        before = (work / "footnote_bindings.json").read_bytes()
        ctx = self.ctx_for(work, pdf)
        real_call = strategies.call_tool

        def fake_call(tool, params, call_ctx):
            if tool == "footnote_candidates":
                return {"ok": True, "truncated": False, "markers": [
                    {"marker_block_id": 2, "page": 2, "marker": "③",
                     "candidates": [{"note_block_id": 12, "note_kind": "page_footnote",
                                     "confidence": "low",
                                     "evidence": [{"kind": "same_page",
                                                   "detail": "需页图"}]}]}]}
            return real_call(tool, params, call_ctx)

        with mock.patch.object(strategies, "call_tool", side_effect=fake_call):
            detection = get_strategy("footnote_high_confidence_bind").detect(
                ctx, self.case_footnotes(), {})
        self.assertEqual(detection["status"], "escalate")
        self.assertEqual((work / "footnote_bindings.json").read_bytes(), before)
        self.assertFalse((self.root / "run" / "backups").exists())

    def test_loop_rollback_restores_legacy_bindings_after_failure(self):
        work, pdf = self.make_drift_book()
        (work / "md").mkdir()
        _write_json(work / "footnote_bindings.json", self.legacy_with_drift())
        before = (work / "footnote_bindings.json").read_bytes()
        ctx = self.ctx_for(work, pdf)
        real_call = loop_module.call_tool

        def fake_call(tool, params, call_ctx):
            if tool == "check_format_consistency":
                return {"ok": True, "consistent": False,
                        "formats": {}, "cover": {"consistent": True},
                        "footnotes": {"md": {"missing_total": 1}}}
            return real_call(tool, params, call_ctx)

        with mock.patch.object(loop_module, "call_tool", side_effect=fake_call):
            out = run_case(ctx, self.case_footnotes(), apply=True)
        self.assertEqual(out["status"], "escalate", out)
        rollback = out["result"]["rollback"]
        self.assertTrue(rollback["ok"], rollback)
        self.assertIn("footnote_bindings.json", rollback["restored"])
        self.assertEqual((work / "footnote_bindings.json").read_bytes(), before)


if __name__ == "__main__":
    unittest.main(verbosity=2)
