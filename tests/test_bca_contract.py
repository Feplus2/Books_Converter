# -*- coding: utf-8 -*-
"""tests/test_bca_contract.py — BCA 工具包契约层测试：context / registry / cli。

不依赖真实书；全部用 tempfile 合成最小产物。
"""

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import bca  # noqa: E402
from bca.context import BcaContext, BcaError  # noqa: E402
from bca.registry import TOOLS, ToolSpec, call_tool, get_tool, list_tools  # noqa: E402
from bca.cli import main as cli_main  # noqa: E402
import bca.diagnose_tools  # noqa: E402,F401


def _write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _make_book(root, name="book"):
    work = root / name
    _write_json(work / "structure.json", {
        "engine": "hybrid",
        "popo_blocks_file": "popo_blocks.json",
        "metadata": {"title": "契约测试书", "language": "zh"},
        "front_matter": [],
        "body": [],
        "back_matter": [],
        "noise_ranges": [],
        "toc_entries": [],
    })
    _write_json(work / "popo_blocks.json", [
        {"id": 1, "page": 1, "type": "text", "level": -1, "content": "hello"},
    ])
    engine = work / "paddleocr"
    engine.mkdir(parents=True, exist_ok=True)
    _write_json(engine / "baci_content_list.json", [
        {"page_idx": 0, "type": "text", "text": "hello", "bbox": [0, 0, 1, 1]},
    ])
    (engine / "baci.md").write_text("# hello\n", encoding="utf-8")
    (engine / "images").mkdir(exist_ok=True)
    (work / "epub").mkdir(exist_ok=True)
    return work


class ContextTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.work = _make_book(self.root)
        self.run_dir = self.root / "run"

    def tearDown(self):
        self.tmp.cleanup()

    def test_load_and_paths(self):
        ctx = BcaContext(self.work, run_dir=self.run_dir)
        self.assertEqual(ctx.book, "book")
        self.assertEqual(ctx.workdir, self.work.resolve())
        self.assertEqual(ctx.run_dir, self.run_dir.resolve())
        self.assertEqual(ctx.engine, "hybrid")
        self.assertEqual(len(ctx.popo_blocks), 1)
        self.assertEqual(ctx.structure["metadata"]["title"], "契约测试书")
        self.assertEqual(ctx.popo_blocks_path.name, "popo_blocks.json")
        self.assertEqual(ctx.action_log_path.name, "bca_actions.jsonl")

    def test_stage1_discovery(self):
        ctx = BcaContext(self.work, run_dir=self.run_dir)
        stage1 = ctx.discover_stage1()
        self.assertTrue(stage1["content_list_path"].endswith("baci_content_list.json"))
        self.assertEqual(len(stage1["content_list"]), 1)
        self.assertTrue(stage1["markdown"].startswith("# hello"))
        self.assertTrue(stage1["images_dir"].endswith("images"))

    def test_pdf_required(self):
        ctx = BcaContext(self.work, run_dir=self.run_dir)
        with self.assertRaises(BcaError) as cm:
            ctx.ensure_pdf()
        self.assertIn("PDF", str(cm.exception))

    def test_pdf_from_session_file(self):
        pdf = self.root / "fake.pdf"
        pdf.write_bytes(b"%PDF-1.4 fake")
        _write_json(self.run_dir / "bca_session.json", {"pdf": str(pdf)})
        ctx = BcaContext(self.work, run_dir=self.run_dir)
        self.assertEqual(ctx.ensure_pdf(), pdf.resolve())

    def test_save_structure_atomic(self):
        ctx = BcaContext(self.work, run_dir=self.run_dir)
        ctx.structure["metadata"]["title"] = "改后"
        ctx.save_structure()
        saved = json.loads((self.work / "structure.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["metadata"]["title"], "改后")
        self.assertFalse((self.work / "structure.json.tmp").exists())

    def test_record_action(self):
        ctx = BcaContext(self.work, run_dir=self.run_dir)
        ctx.record_action("unit_test", {"a": 1}, "测试动作")
        lines = ctx.action_log_path.read_text(encoding="utf-8").strip().splitlines()
        self.assertEqual(len(lines), 1)
        record = json.loads(lines[0])
        self.assertEqual(record["tool"], "unit_test")


@bca.registry.tool(
    name="unit_dummy",
    summary="测试用假工具",
    params={
        "need": {"type": "int", "required": True, "desc": "必填"},
        "opt": {"type": "int", "default": 1, "desc": "可选"},
    },
    returns={},
    tags=("test",),
)
def _dummy_tool(ctx, params):
    if params.get("need") == 13:
        raise BcaError("故意失败", needs_human=True)
    if params.get("need") == 14:
        raise RuntimeError("boom")
    return {"echo": params["need"]}


class RegistryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.work = _make_book(self.root)
        self.ctx = BcaContext(self.work, run_dir=self.root / "run")

    def tearDown(self):
        self.tmp.cleanup()

    def test_list_and_describe(self):
        names = [spec.name for spec in list_tools()]
        self.assertIn("diagnose", names)
        self.assertIn("unit_dummy", names)
        spec = get_tool("unit_dummy")
        self.assertIsInstance(spec, ToolSpec)
        self.assertEqual(spec.params["need"]["required"], True)
        self.assertIn("unit_dummy", TOOLS)

    def test_unknown_tool(self):
        with self.assertRaises(BcaError):
            get_tool("no_such_tool")

    def test_missing_required_param(self):
        result = call_tool("unit_dummy", {}, self.ctx)
        self.assertFalse(result["ok"])
        self.assertIn("缺少必填参数", result["error"])

    def test_unknown_param(self):
        result = call_tool("unit_dummy", {"need": 1, "oops": 2}, self.ctx)
        self.assertFalse(result["ok"])
        self.assertIn("未知参数", result["error"])

    def test_ok_result(self):
        result = call_tool("unit_dummy", {"need": 7}, self.ctx)
        self.assertTrue(result["ok"])
        self.assertEqual(result["echo"], 7)
        self.assertEqual(result["tool"], "unit_dummy")

    def test_bca_error_wrapped(self):
        result = call_tool("unit_dummy", {"need": 13}, self.ctx)
        self.assertFalse(result["ok"])
        self.assertTrue(result["needs_human"])
        self.assertIn("故意失败", result["error"])

    def test_unexpected_exception_wrapped(self):
        result = call_tool("unit_dummy", {"need": 14}, self.ctx)
        self.assertFalse(result["ok"])
        self.assertIn("internal error", result["error"])


class CliTest(unittest.TestCase):
    def test_cli_list_contains_diagnose(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = cli_main(["list"])
        self.assertEqual(code, 0)
        payload = json.loads(buf.getvalue())
        self.assertTrue(payload["ok"])
        names = [item["name"] for item in payload["tools"]]
        self.assertIn("diagnose", names)
        self.assertIn("verify", names)

    def test_cli_describe(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = cli_main(["describe", "diagnose"])
        self.assertEqual(code, 0)
        payload = json.loads(buf.getvalue())
        self.assertEqual(payload["tool"]["name"], "diagnose")
        self.assertIn("source_text_policy", payload["tool"]["params"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
