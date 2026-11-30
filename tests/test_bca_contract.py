# -*- coding: utf-8 -*-
"""tests/test_bca_contract.py — BCA 工具包契约层测试：context / registry / cli / 工具面。

第 5 场工具治理 + 2026-11-01 工具合并（35→30）后的契约门禁（质量优先，数量只作参考线）：
- 模型面工具预算 ≈20 是「防无限扩张」的参考线，不是硬性 DoD；当前 30 个，
  其中 diagnose/verify、check_format_consistency/compare_epub_text 因语义不同保持独立；
- 旧工具名必须从注册表移除（调用返回"未知工具"）；2026-11-01 合并批：
  backup→snapshot(action=create)、pdf_text→pdf_read(mode=page|search|vlm)、
  extract_facts→page_dossier(mode=facts)、endnote_pair→footnote_candidates(mode=endnote)、
  popo_insert_image→popo_insert(mode=image)；
- 合并工具的分派参数（mode/action/op/checks/formats）与跨参数拒绝仍在；
- 未知参数依旧被 registry 拒绝；
- CLI list 输出 count=30，且 Windows GBK 控制台不再 UnicodeEncodeError
  （第 5 场实测修复：stdout 统一 UTF-8 reconfigure + 兜底）。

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


#: 第 5 场治理后 22 个 + 阶段 A1 新增 4 个 = 26；阶段1（图片资产/表格兜底）再新增 4 个 = 30；
#: 脚注映射工具面（第 6 场）新增 5 个 = 35；2026-11-01 工具合并（M1–M5）35→30：
#:   backup → snapshot(action=create)
#:   pdf_text → pdf_read(mode=page|search|vlm)
#:   extract_facts → page_dossier(mode=facts)
#:   endnote_pair → footnote_candidates(mode=endnote)
#:   popo_insert_image → popo_insert(mode=image)
EXPECTED_TOOL_NAMES = (
    "check_format_consistency",
    "compare_epub_text",
    "diagnose",
    "epub_inspect",
    "footnote_audit",
    "footnote_bind",
    "footnote_candidates",
    "footnote_inventory",
    "page_dossier",
    "pdf_crop_image",
    "pdf_read",
    "popo_diff_stage1",
    "popo_insert",
    "popo_insert_text",
    "popo_list",
    "popo_remove",
    "popo_update",
    "readability_scan",
    "render_outputs",
    "render_page",
    "search_everywhere",
    "snapshot",
    "stage1",
    "structure_get",
    "structure_popo_nav_audit",
    "structure_rebuild",
    "structure_set",
    "table_complexity_scan",
    "table_fallback_mark",
    "verify",
)

#: 第 4 场结束时存在、第 5 场被合并/降级掉的旧工具名（必须从注册表消失）
LEGACY_TOOL_NAMES = (
    "rollback",              # -> snapshot(action=rollback)
    "diff_report",           # -> snapshot(action=diff)
    "pdf_text_page",         # -> pdf_text(mode=page)
    "pdf_text_search",       # -> pdf_text(mode=search)
    "stage1_list",           # -> stage1(mode=list)
    "stage1_search",         # -> stage1(mode=search)
    "render_epub",           # -> render_outputs(formats=[epub])
    "refresh_exports",       # -> render_outputs(formats=[md,tex])
    "nav_dump",              # -> epub_inspect(mode=nav)
    "validate_epub",         # -> epub_inspect(mode=validate)
    "epub_locate",           # -> epub_inspect(mode=locate)
    "running_head_scan",     # -> readability_scan(checks=[running_head])
    "chapter_boundary_audit",  # -> readability_scan(checks=[chapter_boundary])
    "note_block_scan",       # -> readability_scan(checks=[note_block])
    "quote_scan",            # -> readability_scan(checks=[quote])
    "readability_sample",    # -> readability_scan(checks=[readability_sample])
    "popo_unescape",         # -> popo_update(op=unescape)
    # 2026-11-01 工具合并（M1–M5）
    "backup",                # -> snapshot(action=create)
    "pdf_text",              # -> pdf_read(mode=page|search)
    "extract_facts",         # -> page_dossier(mode=facts)
    "endnote_pair",          # -> footnote_candidates(mode=endnote)
    "popo_insert_image",     # -> popo_insert(mode=image)
)

#: 保持独立（第 5 场审计：语义/输入/返回不同，不合并）；它们是合法工具名
INDEPENDENT_AFTER_AUDIT = ("diagnose", "verify", "check_format_consistency",
                           "compare_epub_text")

#: 合并工具的分派参数（name -> (param, enum 值集合)）
DISPATCH_PARAMS = {
    "snapshot": ("action", {"create", "diff", "rollback", "list"}),
    "pdf_read": ("mode", {"page", "search", "vlm"}),
    "stage1": ("mode", {"list", "search"}),
    "render_outputs": ("formats", None),
    "epub_inspect": ("mode", {"nav", "validate", "locate", "read"}),
    "readability_scan": ("checks", None),
    "popo_update": ("op", {"update", "unescape", "matter_text"}),
    "page_dossier": ("mode", {"page", "facts"}),
    "footnote_candidates": ("mode", {"candidates", "endnote"}),
    "popo_insert": ("mode", {"stage1", "image"}),
}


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

    def test_stage1_discovery_prefers_run_engine_stamp(self):
        _write_json(self.work / "mineru" / "other_content_list.json", [
            {"page_idx": 0, "type": "text", "text": "unrelated engine"},
        ])
        _write_json(self.work / "stage1_engine.json", {
            "engine": "paddleocr", "source": "cache",
        })
        stage1 = BcaContext(self.work, run_dir=self.run_dir).discover_stage1()
        self.assertEqual(Path(stage1["dir"]).name, "paddleocr")
        self.assertEqual(stage1["content_list"][0]["text"], "hello")
        self.assertEqual(stage1["engine"], "hybrid")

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


class ToolSurfaceContractTest(unittest.TestCase):
    """工具面门禁：数量参考线、旧名清零、契约完整、分派参数在。"""

    def test_tool_surface_matches_budgeted_list(self):
        names = sorted(spec.name for spec in list_tools())
        self.assertEqual(tuple(names), EXPECTED_TOOL_NAMES)
        self.assertEqual(len(TOOLS), 30)
        self.assertEqual([spec.name for spec in list_tools()],
                         list(EXPECTED_TOOL_NAMES))

    def test_legacy_tool_names_removed(self):
        for name in LEGACY_TOOL_NAMES:
            with self.subTest(name=name):
                self.assertNotIn(name, TOOLS)
                with self.assertRaises(BcaError):
                    get_tool(name)
                result = call_tool(name, {}, None)
                self.assertFalse(result["ok"])
                self.assertIn("未知工具", result["error"])

    def test_independent_tools_kept_after_audit(self):
        for name in INDEPENDENT_AFTER_AUDIT:
            spec = get_tool(name)
            if name == 'check_format_consistency':
                self.assertEqual(spec.params['mode']['enum'],['check','read'])
            else:
                self.assertNotIn("mode", spec.params, name)
            self.assertNotIn("action", spec.params, name)
            self.assertTrue(spec.summary)

    def test_every_tool_has_complete_contract(self):
        for spec in list_tools():
            with self.subTest(tool=spec.name):
                self.assertIsInstance(spec, ToolSpec)
                self.assertRegex(spec.name, r"^[a-z][a-z0-9_]*$")
                self.assertIsInstance(spec.summary, str)
                self.assertGreaterEqual(len(spec.summary), 8)
                self.assertIsInstance(spec.params, dict)
                self.assertTrue(spec.params)
                self.assertIsInstance(spec.returns, dict)
                self.assertTrue(spec.returns)
                self.assertTrue(spec.tags)
                self.assertTrue(callable(spec.fn))
                for param_name, meta in spec.params.items():
                    self.assertIsInstance(meta, dict, (spec.name, param_name))
                    self.assertIn("type", meta, (spec.name, param_name))
                    self.assertIn("desc", meta, (spec.name, param_name))

    def test_merged_tool_dispatch_params(self):
        for name, (param, allowed) in DISPATCH_PARAMS.items():
            with self.subTest(tool=name):
                spec = get_tool(name)
                self.assertIn(param, spec.params, name)
                meta = spec.params[param]
                if allowed is not None:
                    self.assertIsInstance(meta.get("enum"), list, name)
                    self.assertEqual(set(meta["enum"]), allowed, name)

    def test_verify_quality_gate_contract(self):
        """Task 2：verify 增加可选 domain_evidence 与 quality_gate；证据 helper 不是新工具。"""
        spec = get_tool("verify")
        self.assertIn("domain_evidence", spec.params)
        evidence_meta = spec.params["domain_evidence"]
        self.assertFalse(evidence_meta.get("required", False))
        self.assertIn("type", evidence_meta)
        self.assertIn("desc", evidence_meta)
        self.assertIn("quality_gate", spec.returns)
        counts_doc = get_tool("footnote_audit").returns["counts"]
        for key in ("markers_total", "markers_bound", "marker_coverage",
                    "note_multi_source"):
            self.assertIn(key, counts_doc)
        # 工具面仍 30：页图证据 helper 是共享模块，不注册成工具
        self.assertEqual(len(TOOLS), 30)
        self.assertNotIn("evidence", TOOLS)
        self.assertNotIn("quality_gate", TOOLS)

    def test_merged_tool_mode_defaults(self):
        """2026-11-01 合并后各 mode/action 分派参数：非必填 + 保留旧默认（旧调用不改也走原行为）。"""
        expectations = {
            ("pdf_read", "mode"): "page",
            ("page_dossier", "mode"): "page",
            ("footnote_candidates", "mode"): "candidates",
            ("popo_insert", "mode"): "stage1",
            ("snapshot", "action"): "diff",
        }
        for (name, param), default in expectations.items():
            with self.subTest(tool=name, param=param):
                meta = get_tool(name).params[param]
                self.assertFalse(meta.get("required", False), name)
                self.assertEqual(meta["default"], default, name)

    def test_write_tools_have_write_tag_and_dry_run(self):
        write_tools = {spec.name for spec in list_tools()
                       if "write" in spec.tags}
        self.assertEqual(write_tools, {
            "snapshot", "popo_update", "popo_insert", "popo_remove",
            "structure_set", "render_outputs",
            "structure_rebuild", "popo_insert_text",
            "pdf_crop_image", "table_fallback_mark",
            "footnote_bind",
        })
        for spec in list_tools():
            if "read" in spec.tags and "write" in spec.tags:
                self.assertIn("dry_run", spec.params, spec.name)

    def test_unknown_param_still_rejected(self):
        cases = (
            ("pdf_read", {"mode": "page", "pages": [1], "bogus": 1}),
            ("stage1", {"mode": "list", "bogus": 1}),
            ("diagnose", {"bogus": 1}),
            ("verify", {"bogus": 1}),
            ("snapshot", {"action": "list", "bogus": 1}),
            ("snapshot", {"action": "create", "bogus": 1}),
            ("popo_update", {"op": "update", "edits": [], "bogus": 1}),
            ("readability_scan", {"checks": ["quote"], "bogus": 1}),
            ("epub_inspect", {"mode": "nav", "bogus": 1}),
            ("check_format_consistency", {"bogus": 1}),
            ("compare_epub_text", {"bogus": 1}),
            ("render_page", {"pages": [1], "bogus": 1}),
            ("render_outputs", {"formats": ["epub"], "bogus": 1}),
            ("pdf_read", {"pages": [1], "bogus": 1}),
            ("structure_rebuild", {"bogus": 1}),
            ("popo_insert_text", {"items": [], "evidence": "x", "bogus": 1}),
            ("structure_popo_nav_audit", {"bogus": 1}),
            ("page_dossier", {"mode": "facts", "pages": [1], "bogus": 1}),
            ("footnote_candidates", {"mode": "endnote", "bogus": 1}),
            ("popo_insert", {"mode": "image", "items": [], "evidence": "x",
                             "bogus": 1}),
        )
        for name, params in cases:
            with self.subTest(tool=name):
                result = call_tool(name, params, None)
                self.assertFalse(result["ok"])
                self.assertIn("未知参数", result["error"])
                self.assertIn("bogus", result["error"])

    def test_missing_required_dispatch_param(self):
        for name in ("pdf_read", "stage1", "render_outputs", "readability_scan",
                     "popo_insert"):
            with self.subTest(tool=name):
                result = call_tool(name, {}, None)
                self.assertFalse(result["ok"])
                self.assertIn("缺少必填参数", result["error"])

    def test_mode_cross_param_rejected(self):
        cases = (
            ("pdf_read", {"mode": "page", "pages": [1], "query": "x"}),
            ("pdf_read", {"mode": "search", "query": "x", "max_chars_per_page": 1}),
            ("pdf_read", {"mode": "vlm", "pages": [1], "vlm": True}),
            ("stage1", {"mode": "list", "query": "x"}),
            ("stage1", {"mode": "search", "query": "x", "types": ["text"]}),
            ("epub_inspect", {"mode": "nav", "pages": [1]}),
            ("readability_scan", {"checks": ["quote"], "count": 3}),
            ("popo_update", {"op": "update", "ids": [1], "reason": "x"}),
            ("snapshot", {"action": "diff", "dry_run": True}),
            ("snapshot", {"action": "create", "snapshot": "x"}),
            ("snapshot", {"action": "list", "label": "x"}),
            ("page_dossier", {"mode": "page", "page": 1, "pages": [1]}),
            ("page_dossier", {"mode": "facts", "pages": [1], "max_chars": 10}),
            ("footnote_candidates", {"mode": "candidates",
                                     "include_text_notes": True}),
            ("footnote_candidates", {"mode": "endnote",
                                     "marker_block_ids": [1]}),
        )
        for name, params in cases:
            with self.subTest(tool=name):
                result = call_tool(name, params, None)
                self.assertFalse(result["ok"])
                self.assertIn("不接受参数", result["error"])

    def test_a1_new_tool_surface(self):
        """A1 新增 4 工具契约：写工具 dry_run 默认安全、只读工具无 write 标签。"""
        spec = get_tool("render_page")
        self.assertEqual(tuple(spec.tags), ("render", "image", "read"))
        self.assertNotIn("write", spec.tags)  # 只写预览图，不是产物写工具
        for param in ("pages", "dpi", "bbox", "mode", "cols",
                      "binarize", "out_dir"):
            self.assertIn(param, spec.params)
        self.assertEqual(set(spec.params["mode"]["enum"]),
                     {"page", "stitch", "contact", "artifact"})

        pdf_read = get_tool("pdf_read")
        self.assertEqual(tuple(pdf_read.tags), ("pdf", "read"))
        self.assertNotIn("write", pdf_read.tags)
        # 2026-11-01 合并 pdf_text：pages 由必填变"page/vlm 必填、search 可选"
        self.assertFalse(pdf_read.params["pages"]["required"])
        self.assertEqual(pdf_read.params["pages"]["type"], "list[int]")
        self.assertEqual(set(pdf_read.params["mode"]["enum"]),
                         {"page", "search", "vlm"})
        self.assertIs(pdf_read.params["vlm"]["default"], False)
        self.assertEqual(pdf_read.params["query"]["type"], "str")

        audit = get_tool("structure_popo_nav_audit")
        self.assertIn("read", audit.tags)
        self.assertNotIn("write", audit.tags)
        self.assertIn("sources", audit.params)

        rebuild = get_tool("structure_rebuild")
        self.assertIn("write", rebuild.tags)
        self.assertIn("dry_run", rebuild.params)

        insert_text = get_tool("popo_insert_text")
        self.assertIn("write", insert_text.tags)
        self.assertIn("dry_run", insert_text.params)
        self.assertTrue(insert_text.params["items"]["required"])


# ── registry 行为（测试专用假工具，用后即从注册表移除，不影响工具面门禁）──

_UNIT_TOOL_NAME = "unit_dummy"


def _unit_tool_fn(ctx, params):
    if params.get("need") == 13:
        raise BcaError("故意失败", needs_human=True)
    if params.get("need") == 14:
        raise RuntimeError("boom")
    return {"echo": params["need"]}


class RegistryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        bca.registry.tool(
            name=_UNIT_TOOL_NAME,
            summary="测试用假工具",
            params={
                "need": {"type": "int", "required": True, "desc": "必填"},
                "opt": {"type": "int", "default": 1, "desc": "可选"},
            },
            returns={},
            tags=("test",),
        )(_unit_tool_fn)

    @classmethod
    def tearDownClass(cls):
        TOOLS.pop(_UNIT_TOOL_NAME, None)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.work = _make_book(self.root)
        self.ctx = BcaContext(self.work, run_dir=self.root / "run")

    def tearDown(self):
        self.tmp.cleanup()

    def test_list_and_describe(self):
        names = [spec.name for spec in list_tools()]
        self.assertIn("pdf_read", names)
        self.assertIn(_UNIT_TOOL_NAME, names)
        spec = get_tool(_UNIT_TOOL_NAME)
        self.assertIsInstance(spec, ToolSpec)
        self.assertEqual(spec.params["need"]["required"], True)
        self.assertIn(_UNIT_TOOL_NAME, TOOLS)

    def test_unknown_tool(self):
        with self.assertRaises(BcaError):
            get_tool("no_such_tool")

    def test_missing_required_param(self):
        result = call_tool(_UNIT_TOOL_NAME, {}, self.ctx)
        self.assertFalse(result["ok"])
        self.assertIn("缺少必填参数", result["error"])

    def test_unknown_param(self):
        result = call_tool(_UNIT_TOOL_NAME, {"need": 1, "oops": 2}, self.ctx)
        self.assertFalse(result["ok"])
        self.assertIn("未知参数", result["error"])

    def test_ok_result(self):
        result = call_tool(_UNIT_TOOL_NAME, {"need": 7}, self.ctx)
        self.assertTrue(result["ok"])
        self.assertEqual(result["echo"], 7)
        self.assertEqual(result["tool"], _UNIT_TOOL_NAME)

    def test_bca_error_wrapped(self):
        result = call_tool(_UNIT_TOOL_NAME, {"need": 13}, self.ctx)
        self.assertFalse(result["ok"])
        self.assertTrue(result["needs_human"])
        self.assertIn("故意失败", result["error"])

    def test_unexpected_exception_wrapped(self):
        result = call_tool(_UNIT_TOOL_NAME, {"need": 14}, self.ctx)
        self.assertFalse(result["ok"])
        self.assertIn("internal error", result["error"])


class ReadabilityChecksContractTest(unittest.TestCase):
    """readability_scan 的 check 注册面（2026-11-05：14 → 15，新增 contd_chain）。

    单工具多 check 靠"一张注册表 + 参数表 + 实现表"分派；数量/顺序一变，文档、
    GUI 与测试会各自漂移，所以数量变化必须在契约层显式断言。
    """

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.work = _make_book(self.root)
        self.ctx = BcaContext(self.work)

    def tearDown(self):
        self.tmp.cleanup()

    def test_scan_tool_has_sixteen_checks(self):
        from bca.scan_tools import (
            _CHECK_IMPLS, _CHECK_PARAMS, _READABILITY_CHECKS)
        self.assertEqual(len(_READABILITY_CHECKS), 16)
        self.assertEqual(len(set(_READABILITY_CHECKS)), 16)
        self.assertEqual(_READABILITY_CHECKS[-1], "contd_chain")
        self.assertEqual(tuple(_CHECK_PARAMS["contd_chain"]), ("max_candidates",))
        self.assertIn("contd_chain", _CHECK_IMPLS)

    def test_describe_mentions_contd_chain(self):
        payload = get_tool("readability_scan").describe()
        desc = payload["params"]["checks"]["desc"]
        self.assertIn("contd_chain", desc)
        self.assertIn("共 16 项", desc)

    def test_contd_chain_is_read_only(self):
        before = (self.work / "popo_blocks.json").read_bytes()
        result = call_tool("readability_scan", {"checks": ["contd_chain"]},
                           self.ctx)
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(result["checks"], ["contd_chain"])
        self.assertEqual(result["check"], "contd_chain")
        self.assertIn("candidates", result)
        self.assertEqual(before, (self.work / "popo_blocks.json").read_bytes())

    def test_contd_chain_rejects_foreign_param(self):
        result = call_tool("readability_scan",
                           {"checks": ["contd_chain"], "count": 3}, self.ctx)
        self.assertFalse(result["ok"])
        self.assertIn("不接受参数", result["error"])


def _cli_json(argv):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = cli_main(argv)
    return code, json.loads(buf.getvalue())


class CliTest(unittest.TestCase):
    def test_cli_list_count_and_names(self):
        code, payload = _cli_json(["list"])
        self.assertEqual(code, 0)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["count"], 30)
        names = [item["name"] for item in payload["tools"]]
        self.assertEqual(tuple(sorted(names)), EXPECTED_TOOL_NAMES)
        for name in LEGACY_TOOL_NAMES:
            self.assertNotIn(name, names)

    def test_cli_describe_merged_tool(self):
        code, payload = _cli_json(["describe", "readability_scan"])
        self.assertEqual(code, 0)
        self.assertEqual(payload["tool"]["name"], "readability_scan")
        self.assertIn("checks", payload["tool"]["params"])
        self.assertEqual(payload["tool"]["params"]["checks"].get("type"),
                         "list[str]")

    def test_cli_describe_legacy_name_fails_cleanly(self):
        code, payload = _cli_json(["describe", "nav_dump"])
        self.assertEqual(code, 2)
        self.assertFalse(payload["ok"])
        self.assertIn("未知工具", payload["error"])

    def test_cli_list_survives_gbk_console(self):
        """回归：Windows GBK 控制台下 list 曾因 ⑳ 抛 UnicodeEncodeError。

        用 errors="strict" 的 gbk TextIOWrapper 模拟旧控制台：若不 reconfigure 成
        UTF-8，write 一定抛 UnicodeEncodeError；修复后输出必须是可解析的 UTF-8 JSON。
        """
        raw = io.BytesIO()
        fake = io.TextIOWrapper(raw, encoding="gbk", errors="strict",
                                newline="")
        old_stdout = sys.stdout
        sys.stdout = fake
        try:
            code = cli_main(["list"])
            fake.flush()
        finally:
            sys.stdout = old_stdout
        self.assertEqual(code, 0)
        payload = json.loads(raw.getvalue().decode("utf-8"))
        self.assertEqual(payload["count"], 30)
        text = json.dumps(payload, ensure_ascii=False)
        # 证明本用例真的覆盖旧 bug：输出里含 GBK 不能编码的字符（⑳）
        with self.assertRaises(UnicodeEncodeError):
            text.encode("gbk")

    def test_cli_write_to_plain_stringio_still_works(self):
        code, payload = _cli_json(["describe", "render_page"])
        self.assertEqual(code, 0)
        self.assertEqual(payload["tool"]["name"], "render_page")


if __name__ == "__main__":
    unittest.main(verbosity=2)
