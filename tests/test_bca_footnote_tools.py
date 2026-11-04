# -*- coding: utf-8 -*-
"""tests/test_bca_footnote_tools.py — BCA 脚注映射工具面单测。

覆盖 bca/footnote_tools.py 的 4 个工具（全部用 tempfile 合成小书，不碰真实书/产物）：

- footnote_inventory：marker 形态（LaTeX 上标/裸圈码/方括号）、page_footnote 注文、
  连续编号注释节（章末/书末）、CIP 噪声块跳过、旧规则链接估算、只读；
- footnote_candidates：mode=candidates（默认）同页高置信、方括号编号、章末注节配对、
  无候选说明、marker_block_ids 过滤、已绑定跳过、max_candidates 上限；mode=endnote
  （原 endnote_pair 合并入口）章末/书末注节按编号配对、同页页脚注交给 candidates 模式、
  readonly；另覆盖 mode 分派/回显、非法 mode、跨 mode 参数拒绝、旧名消失；
- footnote_bind：dry_run 默认安全、真写 schema/unbound/notes_unreferenced、旧文件备份、
  同一 marker 改绑冲突拒绝、非法批次整批不写（含已存在文件不被覆盖）、
  replace 覆盖、text 型注文校验与渲染层提示、evidence 归一；
- footnote_audit：无 binding 文件不炸、悬空 marker 块/注文块、marker 不在块内、
  一 marker 多目标、未引用注文 info、report_unbound/report_notes_unreferenced 开关、
  binding 文件损坏软处理、mode=products 产物统计与软失败；
- 工具契约（describe 完整、只读/写标签、dry_run 只在写工具）。

运行：.venv/Scripts/python.exe tests/test_bca_footnote_tools.py
"""

import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import bca  # noqa: E402,F401  —— import 触发全部 @tool 注册
from bca.context import BcaContext, BcaError  # noqa: E402
from bca.registry import TOOLS, call_tool, get_tool  # noqa: E402

BOOK = "fnbook"
BINDINGS_NAME = "footnote_bindings.json"
FOOTNOTE_TOOLS = (
    "footnote_inventory",
    "footnote_candidates",
    "footnote_bind",
    "footnote_audit",
)


# ── 合成 fixture ────────────────────────────────────────────────

def _write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _structure():
    return {
        "engine": "popo",
        "metadata": {"title": "脚注小书", "language": "zh"},
        "popo_blocks_file": "popo_blocks.json",
        "toc_entries": [{"text": "第一章 开始", "level": 1, "page": 2}],
        "front_matter": [
            {"type": "cover", "label": "封面", "page_start": 1, "page_end": 1,
             "keep": False},
            {"type": "preface", "label": "前言", "page_start": 2, "page_end": 2,
             "keep": True},
        ],
        "back_matter": [
            {"type": "notes", "label": "注释", "page_start": 7, "page_end": 7,
             "keep": True},
        ],
        "noise_ranges": [],
        "tree": [],
    }


def _block(block_id, block_type, content, page, level=-1):
    return {
        "id": block_id,
        "type": block_type,
        "content": content,
        "bbox": [0, 0, 1, 1],
        "source_label": block_type,
        "source_id": "{}:{}".format(BOOK, block_id),
        "title_level": level if level > 0 else 0,
        "page": page,
        "contd": -1,
        "level": level,
        "image": -1,
    }


def _popo_blocks():
    return [
        # 正文/标题 marker
        _block(1, "title", "第一章 开始 $^{①}$", 2, 1),          # latex 圈码
        _block(2, "text", "正文第一段……②", 2),                    # 裸圈码
        _block(3, "text", "引用文献[1]。", 3),                     # 方括号编号
        _block(4, "text", "上标形式 $^{3}$ 的正文。", 3),          # latex 数字
        _block(5, "text", "章末注引用 $^{1}$ 与 $^{2}$。", 4),     # 两个 marker 同块
        _block(6, "text", "无标记正文。", 6),
        _block(7, "text", "孤立标记 $^{9}$。", 8),                 # 无候选正例
        # 页脚注
        _block(10, "page_footnote", "① 标题注文", 2),
        _block(11, "page_footnote", "② 正文注文", 2),
        _block(12, "page_footnote", "1 方括号对应注文", 3),
        _block(13, "page_footnote", "3. 上标对应注文", 3),
        # 章末注（text 型连续编号注释节）
        _block(20, "text", "1. 章末注一", 5),
        _block(21, "text", "2. 章末注二", 5),
        _block(22, "text", "3. 章末注三", 5),
        _block(30, "page_footnote", "④ 未被引用注文", 6),
        # 书末注（back_matter 内的连续编号注释节）
        _block(40, "text", "1. 参考文献甲", 7),
        _block(41, "text", "2. 参考文献乙", 7),
        _block(42, "text", "3. 参考文献丙", 7),
    ]


def _make_book(root):
    work = root / BOOK
    work.mkdir(parents=True, exist_ok=True)
    _write_json(work / "structure.json", _structure())
    _write_json(work / "popo_blocks.json", _popo_blocks())
    return work


def _write_bad_bindings(work):
    """手工构造含多种问题的 binding 文件（audit 用）。"""
    doc = {
        "version": 1,
        "book": BOOK,
        "bindings": [
            # 正常
            {"marker_block_id": 1, "page": 2, "marker": "①",
             "note_block_id": 10, "confidence": "high",
             "evidence": {"kind": "same_page", "detail": "同页"}},
            # marker 块不存在
            {"marker_block_id": 999, "page": 9, "marker": "①",
             "note_block_id": 10, "confidence": "high",
             "evidence": {"kind": "same_page", "detail": "悬空"}},
            # marker 不在块里（块 2 只有 ②）
            {"marker_block_id": 2, "page": 2, "marker": "①",
             "note_block_id": 10, "confidence": "medium",
             "evidence": {"kind": "same_page", "detail": "错块"}},
            # 注文块不存在
            {"marker_block_id": 4, "page": 3, "marker": "3",
             "note_block_id": 888, "confidence": "medium",
             "evidence": {"kind": "same_page", "detail": "悬空"}},
            # 注文块不像注文（普通正文块）
            {"marker_block_id": 4, "page": 3, "marker": "3",
             "note_block_id": 6, "confidence": "low",
             "evidence": {"kind": "same_page", "detail": "不像注文"}},
            # 同一 marker 多目标（冲突）
            {"marker_block_id": 2, "page": 2, "marker": "②",
             "note_block_id": 11, "confidence": "high",
             "evidence": {"kind": "same_page", "detail": "对"}},
            {"marker_block_id": 2, "page": 2, "marker": "②",
             "note_block_id": 10, "confidence": "low",
             "evidence": {"kind": "same_page", "detail": "错"}},
        ],
        "unbound": [],
        "notes_unreferenced": [],
    }
    _write_json(work / BINDINGS_NAME, doc)
    return doc


class FootnoteToolsBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.work = _make_book(self.root)
        self.run = self.root / "run"
        self.ctx = BcaContext(self.work, run_dir=self.run)

    def tearDown(self):
        self.tmp.cleanup()

    def call(self, name, params=None):
        result = call_tool(name, params or {}, self.ctx)
        self.assertIn("ok", result)
        return result

    def ok(self, name, params=None):
        result = self.call(name, params)
        self.assertTrue(result["ok"], msg=str(result.get("error")))
        return result

    def bindings_doc(self):
        return _read_json(self.work / BINDINGS_NAME)


# ── footnote_inventory ─────────────────────────────────────────

class FootnoteInventoryTest(FootnoteToolsBase):
    def test_inventory_counts_and_shapes(self):
        result = self.ok("footnote_inventory", {})
        counts = result["counts"]
        self.assertEqual(counts["markers_total"], 7)
        self.assertEqual(counts["markers_by_form"],
                         {"latex_sup": 5, "circled": 1, "bracket": 1})
        self.assertEqual(counts["markers_by_block_type"], {"title": 1, "text": 6})
        self.assertEqual(counts["page_footnote_total"], 5)
        self.assertEqual(counts["text_run_note_total"], 6)
        self.assertEqual(counts["note_sections_total"], 6)
        self.assertEqual(counts["notes_by_kind"],
                         {"page_footnote": 5, "text_run": 6})
        self.assertFalse(result["truncated"])
        self.assertFalse(result["bindings_file"]["exists"])

        markers = {(item["marker_block_id"], item["marker"]): item
                   for item in result["markers"]}
        self.assertEqual(markers[(1, "①")]["form"], "latex_sup")
        self.assertEqual(markers[(2, "②")]["form"], "circled")
        self.assertEqual(markers[(3, "[1]")]["form"], "bracket")
        self.assertEqual(markers[(3, "[1]")]["key"],
                         {"kind": "number", "value": 1})
        self.assertEqual(markers[(4, "3")]["key"],
                         {"kind": "number", "value": 3})
        self.assertTrue(markers[(1, "①")]["has_page_footnote_on_page"])
        self.assertFalse(markers[(7, "9")]["has_page_footnote_on_page"])

        # 旧规则（stage3 同页同名匹配）估算：①/② 可链，[1]/3. 形态不同不链
        self.assertEqual(counts["markers_current_rule_linked"], 2)
        self.assertEqual(counts["page_footnote_current_rule_linked"], 2)
        self.assertEqual(counts["page_footnote_current_rule_unlinked"], 3)

        notes = {item["note_block_id"]: item for item in result["notes"]}
        self.assertEqual(notes[10]["note_kind"], "page_footnote")
        self.assertEqual(notes[20]["note_kind"], "text_run")
        self.assertEqual(notes[20]["section_id"], "s4")
        self.assertEqual(notes[40]["section_id"], "s6")
        sections = {item["section_id"]: item for item in result["note_sections"]}
        self.assertEqual(sections["s1"]["scope"], "page")
        self.assertEqual(sections["s4"]["scope"], "chapter_end")
        self.assertEqual(sections["s6"]["scope"], "book_end")
        self.assertEqual(sections["s4"]["note_count"], 3)

    def test_inventory_skips_cip_like_block(self):
        blocks = _popo_blocks()
        blocks.append(_block(99, "text", "I. ①八… II. ①温… IV. ①F124.8", 3))
        _write_json(self.work / "popo_blocks.json", blocks)
        self.ctx = BcaContext(self.work, run_dir=self.run)
        result = self.ok("footnote_inventory", {})
        self.assertGreaterEqual(result["counts"]["cip_like_blocks_skipped"], 1)
        self.assertNotIn(99, {item["marker_block_id"] for item in result["markers"]})

    def test_inventory_readonly_and_caps(self):
        before = {path.name: (path.stat().st_mtime_ns, path.stat().st_size)
                  for path in self.work.iterdir() if path.is_file()}
        result = self.ok("footnote_inventory", {"max_markers": 2, "max_notes": 3,
                                                "max_sections": 2})
        self.assertTrue(result["truncated"])
        self.assertEqual(len(result["markers"]), 2)
        self.assertEqual(len(result["notes"]), 3)
        self.assertEqual(len(result["note_sections"]), 2)
        after = {path.name: (path.stat().st_mtime_ns, path.stat().st_size)
                 for path in self.work.iterdir() if path.is_file()}
        self.assertEqual(before, after)
        self.assertFalse((self.work / BINDINGS_NAME).exists())
        self.assertFalse((self.run / "bca_actions.jsonl").exists())

    def test_list_numbering_markers_flagged_and_skipped(self):
        blocks = _popo_blocks()
        blocks.extend([
            _block(50, "text", "[1]施事格", 9),
            _block(51, "text", "①撞击 ②相遇 ③没有把握地试探", 9),
        ])
        _write_json(self.work / "popo_blocks.json", blocks)
        self.ctx = BcaContext(self.work, run_dir=self.run)
        inventory = self.ok("footnote_inventory", {})
        flagged = [item for item in inventory["markers"]
                   if "block_start" in item["flags"]]
        self.assertEqual({(item["marker_block_id"], item["marker"])
                          for item in flagged},
                         {(50, "[1]"), (51, "①")})
        self.assertEqual(
            inventory["counts"]["markers_flagged_list_numbering"], 2)
        candidates = self.ok("footnote_candidates", {})
        self.assertGreaterEqual(
            candidates["counts"]["skipped_list_numbering"], 2)
        ids = {item["marker_block_id"] for item in candidates["markers"]}
        self.assertNotIn(50, ids)
        endnote = self.ok("footnote_candidates", {"mode": "endnote"})
        self.assertEqual(endnote["mode"], "endnote")
        self.assertGreaterEqual(
            endnote["counts"]["skipped_list_numbering"], 2)

    def test_inventory_without_popo_returns_structured_failure(self):
        empty = self.root / "empty_book"
        empty.mkdir()
        ctx = BcaContext(empty, run_dir=self.root / "run_empty")
        result = call_tool("footnote_inventory", {}, ctx)
        self.assertFalse(result["ok"])
        self.assertIn("error", result)
        self.assertNotIn("internal error", result["error"])


# ── footnote_candidates ────────────────────────────────────────

class FootnoteCandidatesTest(FootnoteToolsBase):
    def _entries(self, params=None):
        result = self.ok("footnote_candidates", params or {"max_candidates": 3})
        self.assertEqual(result["mode"], "candidates")
        return {(item["marker_block_id"], item["marker"]): item
                for item in result["markers"]}, result

    def test_same_page_high_and_endnote_high(self):
        entries, result = self._entries()
        self.assertEqual(result["counts"]["markers_with_candidates"], 6)
        self.assertEqual(result["counts"]["markers_without_candidates"], 1)
        for marker, note_id in (((1, "①"), 10), ((2, "②"), 11),
                                ((3, "[1]"), 12), ((4, "3"), 13)):
            block_id, marker_text = marker
            candidate = entries[(block_id, marker_text)]["candidates"][0]
            self.assertEqual(candidate["note_block_id"], note_id)
            self.assertEqual(candidate["confidence"], "high")
            self.assertEqual(candidate["distance_pages"], 0)
            self.assertIn("same_page",
                          [item["kind"] for item in candidate["evidence"]])
        # 同页已有编号对应 → 不再给跨页注节候选
        self.assertEqual(len(entries[(3, "[1]")]["candidates"]), 1)
        self.assertEqual(len(entries[(1, "①")]["candidates"]), 1)
        # 章末注节配对（跨页）
        candidate = entries[(5, "1")]["candidates"][0]
        self.assertEqual(candidate["note_block_id"], 20)
        self.assertEqual(candidate["confidence"], "high")
        self.assertEqual(candidate["distance_pages"], 1)
        self.assertIn("endnote",
                      [item["kind"] for item in candidate["evidence"]])

    def test_no_candidate_is_explained(self):
        entries, result = self._entries()
        entry = entries[(7, "9")]
        self.assertEqual(entry["candidates"], [])
        self.assertIn("无候选", entry["note"])

    def test_marker_block_filter_and_invalid_id(self):
        entries, _ = self._entries({"marker_block_ids": [1]})
        self.assertEqual(list(entries), [(1, "①")])
        bad = self.call("footnote_candidates", {"marker_block_ids": [4242]})
        self.assertFalse(bad["ok"])
        self.assertIn("不存在", bad["error"])
        empty = self.call("footnote_candidates", {"marker_block_ids": []})
        self.assertFalse(empty["ok"])

    def test_candidates_skip_bound_and_cap(self):
        self.ok("footnote_bind", {"dry_run": False, "bindings": [
            {"marker_block_id": 1, "marker": "①", "note_block_id": 10}]})
        entries, result = self._entries()
        self.assertEqual(result["counts"]["skipped_bound"], 1)
        self.assertNotIn((1, "①"), entries)
        self.assertEqual(result["counts"]["markers_considered"], 6)

        entries_all, result_all = self._entries(
            {"max_candidates": 1, "only_unbound": False})
        self.assertIn((1, "①"), entries_all)
        self.assertTrue(entries_all[(1, "①")]["bound"])
        self.assertEqual(entries_all[(1, "①")]["bound_note_block_id"], 10)
        for entry in entries_all.values():
            self.assertLessEqual(len(entry["candidates"]), 1)
        self.assertGreaterEqual(result_all["counts"]["candidates_total"], 1)


# ── footnote_bind ─────────────────────────────────────────────

class CandidateCompetitionTest(FootnoteToolsBase):
    """注节前同编号 marker 多次出现 → 归属歧义，置信度降为 medium。"""

    def setUp(self):
        super().setUp()
        blocks = [
            _block(1, "text", "甲处正文 $^{1}$", 2),
            _block(2, "text", "乙处正文 $^{1}$", 3),
            _block(10, "text", "1. 注一", 4),
            _block(11, "text", "2. 注二", 4),
            _block(12, "text", "3. 注三", 4),
        ]
        _write_json(self.work / "popo_blocks.json", blocks)
        self.ctx = BcaContext(self.work, run_dir=self.run)

    def test_same_key_competition_downgrades_confidence(self):
        result = self.ok("footnote_candidates", {})
        self.assertEqual(result["mode"], "candidates")
        entries = {item["marker_block_id"]: item
                   for item in result["markers"]}
        for block_id in (1, 2):
            candidate = entries[block_id]["candidates"][0]
            self.assertEqual(candidate["confidence"], "medium")
            self.assertTrue(any("歧义" in item["detail"]
                                for item in candidate["evidence"]))
        endnote = self.ok("footnote_candidates", {"mode": "endnote"})
        self.assertEqual(endnote["mode"], "endnote")
        self.assertEqual(endnote["counts"]["pairs_total"], 2)
        for candidate in endnote["candidates"]:
            self.assertEqual(candidate["confidence"], "medium")
            self.assertTrue(any("歧义" in item["detail"]
                                for item in candidate["evidence"]))


class FootnoteBindTest(FootnoteToolsBase):
    def _valid_batch(self):
        return [
            {"marker_block_id": 1, "marker": "①", "note_block_id": 10,
             "confidence": "high",
             "evidence": [{"kind": "same_page", "detail": "同页 p2"},
                          {"kind": "numbering", "detail": "编号 ① 对应"}]},
            {"marker_block_id": 2, "marker": "②", "note_block_id": 11},
            {"marker_block_id": 5, "marker": "1", "note_block_id": 20,
             "evidence": {"kind": "endnote", "detail": "章末注节"}},
        ]

    def test_dry_run_is_default_and_writes_nothing(self):
        result = self.ok("footnote_bind", {"bindings": self._valid_batch()})
        self.assertTrue(result["dry_run"])
        self.assertFalse(result["written"])
        self.assertIsNone(result["backup"])
        self.assertFalse((self.work / BINDINGS_NAME).exists())
        self.assertEqual(result["added"], 3)
        self.assertEqual(result["merged_total"], 3)
        self.assertEqual(result["unbound_total"], 4)  # 7 markers - 3
        self.assertEqual(result["notes_unreferenced_total"], 3)  # 12/13/30
        self.assertTrue(any("不是 page_footnote" in text
                            for text in result["warnings"]))

    def test_real_write_schema_backup_and_audit(self):
        first = self.ok("footnote_bind", {
            "dry_run": False, "bindings": self._valid_batch(),
            "reason": "单测写入", "evidence": "合成小书"})
        self.assertTrue(first["written"])
        self.assertIsNone(first["backup"])  # 首次写无旧文件
        document = self.bindings_doc()
        self.assertEqual(document["version"], 1)
        self.assertEqual(document["book"], BOOK)
        self.assertEqual(len(document["bindings"]), 3)
        first_binding = document["bindings"][0]
        self.assertEqual(first_binding["marker_block_id"], 1)
        self.assertEqual(first_binding["marker"], "①")
        self.assertEqual(first_binding["note_block_id"], 10)
        self.assertEqual(first_binding["evidence"]["kind"], "same_page")
        self.assertIn("同页 p2", first_binding["evidence"]["detail"])
        self.assertIn("编号 ① 对应", first_binding["evidence"]["detail"])
        self.assertEqual(len(document["unbound"]), 4)
        self.assertEqual(sorted(document["notes_unreferenced"]), [12, 13, 30])
        self.assertTrue((self.run / "bca_actions.jsonl").is_file())

        second = self.ok("footnote_bind", {
            "dry_run": False, "bindings": self._valid_batch()})
        self.assertTrue(second["written"])
        self.assertEqual(second["already_bound"], 3)
        self.assertEqual(second["added"], 0)
        self.assertIsNotNone(second["backup"])
        backup_dir = Path(second["backup_dir"])
        self.assertTrue((backup_dir / BINDINGS_NAME).is_file())

    def test_invalid_batch_rejected_whole_and_file_untouched(self):
        self.ok("footnote_bind", {"dry_run": False,
                                  "bindings": self._valid_batch()})
        before = (self.work / BINDINGS_NAME).read_bytes()
        result = self.call("footnote_bind", {"dry_run": False, "bindings": [
            {"marker_block_id": 2, "marker": "②", "note_block_id": 11},
            {"marker_block_id": 999, "marker": "①", "note_block_id": 10},
        ]})
        self.assertFalse(result["ok"])
        self.assertIn("未做任何改动", result["error"])
        self.assertEqual((self.work / BINDINGS_NAME).read_bytes(), before)

    def test_marker_validation(self):
        cases = (
            {"marker_block_id": 1, "marker": "②", "note_block_id": 10},   # 不在块里
            {"marker_block_id": 10, "marker": "①", "note_block_id": 10},  # 注文块当 marker 容器
            {"marker_block_id": 1, "marker": "注", "note_block_id": 10},  # 不可识别
            {"marker_block_id": 1, "marker": "①", "note_block_id": 6},    # 不是注文
            {"marker_block_id": 1, "marker": "①", "note_block_id": 20},   # text 型编号不匹配
            {"marker_block_id": 1, "marker": "①", "note_block_id": 10,
             "confidence": "certain"},
            {"marker_block_id": 1, "marker": "①", "note_block_id": 10,
             "evidence": {"kind": "guess", "detail": "x"}},
            {"marker_block_id": 1, "marker": "①", "note_block_id": 10,
             "bogus": 1},
        )
        for index, binding in enumerate(cases):
            with self.subTest(index=index):
                result = self.call("footnote_bind", {"bindings": [binding]})
                self.assertFalse(result["ok"])
                self.assertFalse((self.work / BINDINGS_NAME).exists())

    def test_conflicts_and_duplicates(self):
        # (5, "1") → note 20 先落盘；note 40 也是编号 1 的注文（改绑目标 → 冲突）
        self.ok("footnote_bind", {"dry_run": False, "bindings": [
            {"marker_block_id": 5, "marker": "1", "note_block_id": 20}]})
        before = (self.work / BINDINGS_NAME).read_bytes()
        conflict = self.call("footnote_bind", {"dry_run": False, "bindings": [
            {"marker_block_id": 5, "marker": "1", "note_block_id": 40}]})
        self.assertFalse(conflict["ok"])
        self.assertIn("冲突", conflict["error"])
        self.assertEqual((self.work / BINDINGS_NAME).read_bytes(), before)

        duplicate = self.ok("footnote_bind", {"bindings": [
            {"marker_block_id": 5, "marker": "1", "note_block_id": 20},
            {"marker_block_id": 5, "marker": "1", "note_block_id": 20}]})
        self.assertEqual(duplicate["duplicates"], 1)
        self.assertEqual(duplicate["already_bound"], 1)

    def test_replace_overwrites_old_bindings(self):
        self.ok("footnote_bind", {"dry_run": False, "bindings": [
            {"marker_block_id": 1, "marker": "①", "note_block_id": 10}]})
        result = self.ok("footnote_bind", {
            "dry_run": False, "replace": True,
            "bindings": [{"marker_block_id": 2, "marker": "②",
                          "note_block_id": 11}]})
        self.assertEqual(result["merged_total"], 1)
        document = self.bindings_doc()
        self.assertEqual(len(document["bindings"]), 1)
        self.assertEqual(document["bindings"][0]["marker_block_id"], 2)

    def test_corrupt_existing_file_blocks_write(self):
        path = self.work / BINDINGS_NAME
        path.write_text("{not json", encoding="utf-8")
        result = self.call("footnote_bind", {"dry_run": False, "bindings": [
            {"marker_block_id": 1, "marker": "①", "note_block_id": 10}]})
        self.assertFalse(result["ok"])
        self.assertEqual(path.read_text(encoding="utf-8"), "{not json")
        # 只读工具遇到坏文件软处理，不抛
        inventory = self.ok("footnote_inventory", {})
        self.assertTrue(inventory["bindings_file"]["error"])
        audit = self.ok("footnote_audit", {})
        self.assertTrue(audit["bindings_file"]["error"])
        self.assertEqual(audit["counts"]["bindings_total"], 0)

    def test_bind_invalid_json_returns_structured_failure(self):
        result = call_tool("footnote_bind", {"bindings": "nope"}, self.ctx)
        self.assertFalse(result["ok"])
        self.assertIn("bindings", result["error"])
        result = call_tool("footnote_bind", {"bindings": [], "bogus": 1},
                           self.ctx)
        self.assertFalse(result["ok"])
        self.assertIn("未知参数", result["error"])


# ── footnote_audit ─────────────────────────────────────────────

class FootnoteAuditTest(FootnoteToolsBase):
    def test_audit_without_bindings_file(self):
        result = self.ok("footnote_audit", {})
        self.assertFalse(result["bindings_file"]["exists"])
        counts = result["counts"]
        self.assertEqual(counts["bindings_total"], 0)
        self.assertEqual(counts["unbound_markers_total"], 7)
        self.assertEqual(counts["unbound_markers_with_candidates"], 6)
        self.assertEqual(counts["notes_total"], 5)
        self.assertEqual(counts["notes_unreferenced"], 5)
        kinds = counts["by_kind"]
        self.assertEqual(kinds.get("unbound_marker"), 6)
        self.assertEqual(kinds.get("unreferenced_note"), 5)
        self.assertEqual(counts["by_severity"].get("medium"), 6)
        self.assertEqual(counts["by_severity"].get("info"), 5)
        self.assertFalse(result["truncated"])

    def test_audit_findings_for_bad_bindings(self):
        _write_bad_bindings(self.work)
        result = self.ok("footnote_audit", {"max_findings": 500})
        kinds = result["counts"]["by_kind"]
        self.assertEqual(kinds.get("binding_marker_block_missing"), 1)
        self.assertEqual(kinds.get("binding_marker_not_in_block"), 1)
        self.assertEqual(kinds.get("binding_note_block_missing"), 1)
        self.assertEqual(kinds.get("binding_note_not_note_like"), 1)
        # (2,②) 与 (4,3) 各有一 marker 多目标冲突
        self.assertEqual(kinds.get("marker_multi_target"), 2)
        self.assertGreaterEqual(kinds.get("unbound_marker", 0), 1)
        self.assertGreaterEqual(kinds.get("unreferenced_note", 0), 1)
        self.assertEqual(result["counts"]["bindings_total"], 7)
        severities = {finding["kind"]: finding["severity"]
                      for finding in result["findings"]}
        self.assertEqual(severities["binding_marker_block_missing"], "high")
        self.assertEqual(severities["binding_note_block_missing"], "high")
        self.assertEqual(severities["marker_multi_target"], "high")
        self.assertEqual(severities["unreferenced_note"], "info")

    def test_audit_report_switch(self):
        result = self.ok("footnote_audit", {
            "report_unbound": "none", "report_notes_unreferenced": False})
        kinds = result["counts"]["by_kind"]
        self.assertNotIn("unbound_marker", kinds)
        self.assertNotIn("unreferenced_note", kinds)
        self.assertEqual(result["counts"]["findings_total"], 0)

        all_unbound = self.ok("footnote_audit", {"report_unbound": "all"})
        self.assertEqual(all_unbound["counts"]["by_kind"].get("unbound_marker"), 7)

    def test_audit_products_soft_failure_and_scan(self):
        soft = self.ok("footnote_audit", {"mode": "products"})
        self.assertIn("error", soft["products"]["epub"])
        self.assertIn("error", soft["products"]["md"])

        epub_dir = self.work / "epub"
        epub_dir.mkdir()
        epub_path = epub_dir / "book.epub"
        xhtml = (
            '<html><body><p>正文'
            '<a epub:type="noteref" href="#fn_1">1</a>'
            '<a epub:type="noteref" href="#fn_9">9</a>'
            '</p>'
            '<aside epub:type="footnote" id="fn_1">注一</aside>'
            '<aside epub:type="footnote" id="fn_2">注二</aside>'
            '</body></html>'
        )
        with zipfile.ZipFile(str(epub_path), "w") as archive:
            archive.writestr("EPUB/text/ch001.xhtml", xhtml)
        md_dir = self.work / "md"
        md_dir.mkdir()
        (md_dir / "book.md").write_text(
            "# 第一章\n\n正文[^1] 与悬空[^2]。\n\n[^1]: 注一\n", encoding="utf-8")

        result = self.ok("footnote_audit", {"mode": "products"})
        epub_stats = result["products"]["epub"]
        self.assertEqual(epub_stats["noteref_count"], 2)
        self.assertEqual(epub_stats["dangling_noteref_count"], 1)
        self.assertEqual(epub_stats["footnote_anchor_count"], 2)
        self.assertEqual(epub_stats["footnote_anchors_without_noteref_count"], 1)
        md_stats = result["products"]["md"]
        self.assertEqual(md_stats["noteref_count"], 2)
        self.assertEqual(md_stats["footnote_definition_count"], 1)
        self.assertEqual(md_stats["dangling_ref_count"], 1)
        kinds = result["counts"]["by_kind"]
        self.assertEqual(kinds.get("product_dangling_noteref"), 1)
        self.assertEqual(kinds.get("product_dangling_md_ref"), 1)

        bad_mode = self.call("footnote_audit", {"mode": "data",
                                                "epub_path": "x.epub"})
        self.assertFalse(bad_mode["ok"])
        self.assertIn("不接受", bad_mode["error"])


# ── footnote_candidates(mode=endnote)，吸收原 endnote_pair ─────

class CandidatesEndnoteModeTest(FootnoteToolsBase):
    def test_endnote_default(self):
        result = self.ok("footnote_candidates", {"mode": "endnote"})
        self.assertEqual(result["mode"], "endnote")
        counts = result["counts"]
        self.assertEqual(counts["sections_total"], 2)  # 章末注节 + 书末注节
        self.assertEqual(counts["skipped_same_page"], 4)
        self.assertEqual(counts["markers_with_candidate"], 2)
        self.assertEqual(counts["markers_without_candidate"], 1)
        pairs = {(item["marker_block_id"], item["marker"]): item
                 for item in result["candidates"]}
        self.assertEqual(pairs[(5, "1")]["note_block_id"], 20)
        self.assertEqual(pairs[(5, "1")]["confidence"], "high")
        self.assertEqual(pairs[(5, "2")]["note_block_id"], 21)
        self.assertEqual(pairs[(5, "1")]["distance_pages"], 1)
        kinds = [item["kind"] for item in pairs[(5, "1")]["evidence"]]
        self.assertIn("endnote", kinds)
        self.assertIn("numbering", kinds)
        scopes = {item["scope"] for item in result["sections"]}
        self.assertEqual(scopes, {"chapter_end", "book_end"})
        # 只读：不写 binding 文件/审计日志
        self.assertFalse((self.work / BINDINGS_NAME).exists())
        self.assertFalse((self.run / "bca_actions.jsonl").exists())

    def test_endnote_old_params_still_accepted(self):
        # 旧 endnote_pair 专有参数在 mode=endnote 下原样生效
        result = self.ok("footnote_candidates",
                         {"mode": "endnote", "max_sections": 1,
                          "max_pairs": 1, "max_distance": 10,
                          "include_text_notes": True,
                          "include_page_sections": False})
        self.assertEqual(result["mode"], "endnote")
        self.assertEqual(len(result["sections"]), 1)
        self.assertEqual(len(result["candidates"]), 1)
        self.assertTrue(result["truncated"])

    def test_endnote_page_sections_and_text_notes_switch(self):
        with_page = self.ok("footnote_candidates",
                            {"mode": "endnote", "include_page_sections": True})
        self.assertEqual(with_page["counts"]["sections_total"], 3)
        self.assertEqual(with_page["counts"]["skipped_same_page"], 0)
        self.assertGreaterEqual(with_page["counts"]["markers_with_candidate"], 4)

        no_text = self.ok("footnote_candidates",
                          {"mode": "endnote", "include_text_notes": False})
        self.assertEqual(no_text["counts"]["sections_total"], 0)
        self.assertEqual(no_text["candidates"], [])

    def test_endnote_skip_bound(self):
        self.ok("footnote_bind", {"dry_run": False, "bindings": [
            {"marker_block_id": 5, "marker": "1", "note_block_id": 20}]})
        result = self.ok("footnote_candidates", {"mode": "endnote"})
        pairs = {(item["marker_block_id"], item["marker"])
                 for item in result["candidates"]}
        self.assertNotIn((5, "1"), pairs)
        self.assertIn((5, "2"), pairs)
        self.assertEqual(result["counts"]["skipped_bound"], 1)


# ── footnote_candidates mode 分派 / 跨参数拒绝 / 旧名消失 ──────

class FootnoteCandidatesModeDispatchTest(FootnoteToolsBase):
    def test_default_mode_is_candidates(self):
        result = self.ok("footnote_candidates", {})
        self.assertEqual(result["mode"], "candidates")
        self.assertIn("markers", result)
        self.assertNotIn("sections", result)
        explicit = self.ok("footnote_candidates", {"mode": "candidates"})
        self.assertEqual(explicit["mode"], "candidates")
        self.assertEqual(explicit["counts"], result["counts"])
        self.assertEqual(
            [(item["marker_block_id"], item["marker"])
             for item in explicit["markers"]],
            [(item["marker_block_id"], item["marker"])
             for item in result["markers"]])

    def test_invalid_mode_rejected(self):
        result = self.call("footnote_candidates", {"mode": "nope"})
        self.assertFalse(result["ok"])
        self.assertIn("只允许 candidates/endnote", result["error"])

    def test_candidates_mode_rejects_endnote_params(self):
        for param, value in (("include_text_notes", False),
                             ("include_page_sections", True),
                             ("max_sections", 2),
                             ("max_pairs", 2),
                             ("max_distance", 30)):
            with self.subTest(param=param):
                result = self.call("footnote_candidates", {param: value})
                self.assertFalse(result["ok"])
                self.assertIn("mode=candidates 不接受参数", result["error"])
                self.assertIn(param, result["error"])

    def test_endnote_mode_rejects_candidates_params(self):
        for param, value in (("marker_block_ids", [1]),
                             ("max_candidates", 2),
                             ("max_markers", 2),
                             ("max_section_distance", 30)):
            with self.subTest(param=param):
                result = self.call("footnote_candidates",
                                   {"mode": "endnote", param: value})
                self.assertFalse(result["ok"])
                self.assertIn("mode=endnote 不接受参数", result["error"])
                self.assertIn(param, result["error"])

    def test_only_unbound_shared_by_both_modes(self):
        candidates = self.ok("footnote_candidates", {"only_unbound": False})
        self.assertEqual(candidates["mode"], "candidates")
        endnote = self.ok("footnote_candidates",
                          {"mode": "endnote", "only_unbound": False})
        self.assertEqual(endnote["mode"], "endnote")

    def test_legacy_endnote_pair_removed(self):
        self.assertNotIn("endnote_pair", TOOLS)
        with self.assertRaises(BcaError):
            get_tool("endnote_pair")
        result = call_tool("endnote_pair", {}, self.ctx)
        self.assertFalse(result["ok"])
        self.assertIn("未知工具", result["error"])


# ── 工具契约 ──────────────────────────────────────────────────

class FootnoteToolContractTest(unittest.TestCase):
    def test_describe_contract(self):
        for name in FOOTNOTE_TOOLS:
            with self.subTest(tool=name):
                spec = get_tool(name)
                self.assertEqual(spec.name, name)
                self.assertGreaterEqual(len(spec.summary), 8)
                self.assertIn("footnote", spec.tags)
                self.assertTrue(spec.params)
                self.assertTrue(spec.returns)
                self.assertTrue(callable(spec.fn))
                for param_name, meta in spec.params.items():
                    self.assertIn("type", meta, (name, param_name))
                    self.assertIn("desc", meta, (name, param_name))

    def test_write_read_tags(self):
        self.assertIn("write", get_tool("footnote_bind").tags)
        self.assertIn("dry_run", get_tool("footnote_bind").params)
        for name in FOOTNOTE_TOOLS:
            if name == "footnote_bind":
                continue
            with self.subTest(tool=name):
                self.assertNotIn("write", get_tool(name).tags)
                self.assertIn("read", get_tool(name).tags)
                self.assertNotIn("dry_run", get_tool(name).params)

    def test_candidates_mode_contract(self):
        spec = get_tool("footnote_candidates")
        mode = spec.params["mode"]
        self.assertIs(mode["required"], False)
        self.assertEqual(mode["default"], "candidates")
        self.assertEqual(set(mode["enum"]), {"candidates", "endnote"})
        for param in ("marker_block_ids", "max_candidates", "max_markers",
                      "max_section_distance", "only_unbound", "max_sections",
                      "max_pairs", "max_distance", "include_text_notes",
                      "include_page_sections"):
            self.assertIn(param, spec.params)
        self.assertIn("mode", spec.returns)
        # 旧工具名已从注册表移除
        self.assertNotIn("endnote_pair", TOOLS)

    def test_unknown_params_rejected(self):
        for name in FOOTNOTE_TOOLS:
            with self.subTest(tool=name):
                result = call_tool(name, {"bogus": 1}, None)
                self.assertFalse(result["ok"])
                self.assertIn("未知参数", result["error"])


class UnicodeSuperscriptMarkerTest(unittest.TestCase):
    """用户验收（2026-11-04）：Unicode 上标数字 ¹²³ 作为脚注 marker 的识别。

    chengshi 标题「第一章 蠢材的天堂¹」的 marker 是裸 Unicode 上标；旧工具
    markers_total=0 且 footnote_bind 传 ¹ 会因 int("¹") 抛 ValueError。
    """

    def test_marker_key_unicode_sup(self):
        from bca.footnote_tools import _marker_key
        self.assertEqual(_marker_key("¹"), ("number", 1))
        self.assertEqual(_marker_key("²"), ("number", 2))
        self.assertEqual(_marker_key("¹²"), ("number", 12))

    def test_occurrences_detect_title_sup(self):
        from bca.footnote_tools import _marker_occurrences
        occ = _marker_occurrences("第一章 蠢材的天堂¹")
        self.assertEqual(len(occ), 1)
        self.assertEqual(occ[0]["marker"], "¹")
        self.assertEqual(occ[0]["form"], "unicode_sup")
        self.assertEqual(occ[0]["key"], ("number", 1))

    def test_occurrences_skip_units(self):
        from bca.footnote_tools import _marker_occurrences
        self.assertEqual(_marker_occurrences("面积 10m²，体积 10³ 立方米"), [])
        self.assertEqual(_marker_occurrences("m³ 是单位"), [])

    def test_occurrences_detect_mid_sentence(self):
        from bca.footnote_tools import _marker_occurrences
        occ = _marker_occurrences("原文如此²，下一句。")
        self.assertEqual([o["marker"] for o in occ], ["²"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
