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


if __name__ == "__main__":
    unittest.main(verbosity=2)
