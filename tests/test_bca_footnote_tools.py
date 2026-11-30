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
  replace 覆盖、text 型目标写入前整批拒绝、evidence 归一；
- footnote_audit：无 binding 文件不炸、悬空 marker 块/注文块、marker 不在块内、
  一 marker 多目标、未引用注文 info、report_unbound/report_notes_unreferenced 开关、
  未绑原因五分类（unbound_by_cause，整页丢号与有号不符分开）、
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
        # 章末证据：注节之后的下一个标题就是下一章（spine 层）
        _block(23, "title", "第二章 继续", 6, 1),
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
    _write_json(work / "paddleocr" / (BOOK + "_content_list.json"), [])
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
    def test_non_numeric_page_footnotes_stay_in_page_sections(self):
        _write_json(self.work / "popo_blocks.json", [
            _block(1, "page_footnote", "a. 注一", 20),
            _block(2, "page_footnote", "b. 注二", 20),
            _block(3, "page_footnote", "c. 注三", 20),
            _block(4, "page_footnote", "† 符号注一", 21),
            _block(5, "page_footnote", "* 符号注二", 21),
        ])
        self.ctx = BcaContext(self.work, run_dir=self.run)
        result = self.ok("footnote_inventory", {})
        self.assertEqual(result["counts"]["page_footnote_total"], 5)
        self.assertEqual(
            [section["block_ids"] for section in result["note_sections"]],
            [[1, 2, 3], [4, 5]])

    def test_non_numeric_sequences_do_not_form_note_runs(self):
        _write_json(self.work / "popo_blocks.json", [
            _block(1, "text", "a. 端面平面度要求", 20),
            _block(2, "text", "b. 表面粗糙度要求", 20),
            _block(3, "text", "c. 表面不应有裂纹", 20),
            _block(4, "text", "* 星号技术条目", 21),
            _block(5, "text", "† 另一技术条目", 21),
            _block(6, "text", "1. 数字注文一", 22),
            _block(7, "text", "2. 数字注文二", 22),
            _block(8, "text", "3. 数字注文三", 22),
        ])
        self.ctx = BcaContext(self.work, run_dir=self.run)
        result = self.ok("footnote_inventory", {})
        self.assertEqual(result["counts"]["text_run_note_total"], 3)
        self.assertEqual(
            [note["snippet"] for note in result["notes"]
             if note["note_kind"] == "text_run"],
            ["1. 数字注文一", "2. 数字注文二", "3. 数字注文三"])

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

    def test_spaced_latex_sup_candidates_and_binding(self):
        _write_json(self.work / "popo_blocks.json", [
            _block(115, "text", "贝卡利亚 $ ^{*} $ 指出。", 15),
            _block(117, "page_footnote", "$ ^{*} $ 贝卡利亚注。", 15),
            _block(125, "text", "把死刑简化 $ ^{[1]} $ 为唯一形式。", 18),
            _block(126, "page_footnote", "[1] 死刑注。", 18),
            _block(1913, "text", "(ii) f 在点 $ x_{0} $ 有定义且极限存在 $ ^{①} $，但。", 78),
            _block(1933, "page_footnote", "① 这里指有限极限。", 78),
        ])
        self.ctx = BcaContext(self.work, run_dir=self.run)
        result = self.ok("footnote_candidates", {"max_markers": 100})
        self.assertEqual(result["counts"]["markers_total"], 3)
        entries = {(item["marker_block_id"], item["marker"]): item
                   for item in result["markers"]}
        expected = {(115, "*"): 117, (125, "[1]"): 126, (1913, "①"): 1933}
        self.assertEqual(set(entries), set(expected))
        bindings = []
        for key, note_id in expected.items():
            block_id, marker = key
            candidates = entries[key]["candidates"]
            self.assertEqual(len(candidates), 1)
            self.assertEqual(candidates[0]["note_block_id"], note_id)
            self.assertEqual(candidates[0]["confidence"], "high")
            bindings.append({"marker_block_id": block_id, "marker": marker,
                             "note_block_id": note_id, "confidence": "high"})
        dry = self.ok("footnote_bind", {"bindings": bindings, "dry_run": True})
        self.assertEqual(dry["added"], 3)
        self.assertFalse(dry["written"])
        self.assertFalse((self.work / BINDINGS_NAME).exists())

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


# ── 章界证据：普通小节前的注节不得冒充章末 ──────────────────────

def _boundary_structure():
    """编=1、章=2、节=3 的三级目录，渲染层 spine 层=2（与 stage3 同口径）。"""
    return {
        "engine": "popo",
        "metadata": {"title": "章界小书", "language": "zh"},
        "popo_blocks_file": "popo_blocks.json",
        "toc_entries": [
            {"text": "第一部分 上编", "level": 1, "page": 40},
            {"text": "第一章 发展陷阱", "level": 2, "page": 41},
            {"text": "一、小节甲", "level": 3, "page": 42},
            {"text": "二、小节乙", "level": 3, "page": 52},
        ],
        "front_matter": [],
        "back_matter": [],
        "noise_ranges": [],
        "tree": [],
    }


def _boundary_blocks(next_title="二、小节乙", next_level=3, next_page=52):
    """注节（p51 连续两条页脚注）之后紧跟一个指定层级的标题。"""
    return [
        _block(1, "title", "第一部分 上编", 40, 1),
        _block(2, "title", "第一章 发展陷阱", 41, 2),
        _block(3, "title", "一、小节甲", 42, 3),
        _block(4, "text", "续页正文引用 $^{①}$ 与 $^{②}$。", 50),
        _block(5, "page_footnote", "① 续页页脚注一", 51),
        _block(6, "page_footnote", "② 续页页脚注二", 51),
        _block(7, "title", next_title, next_page, next_level),
        _block(8, "text", "后续正文。", next_page),
    ]


def _competition_blocks():
    """s1=已证章末、s2=未证注节、s3=已证章末；s2/s3 之间只有一个同号 marker。

    完整注节池的竞争窗口是 (s2.end, s3.start] → 只数到 p24 这一条（=1 → high）；
    误把 s2 从池里缩掉时窗口变成 (s1.end, s3.start] → 连 p14 也计入（=2 → medium）。
    """
    return [
        _block(1, "title", "第一部分 上编", 1, 1),
        _block(2, "title", "第一章 开始", 2, 2),
        _block(3, "page_footnote", "① 章末注一", 10),
        _block(4, "page_footnote", "② 章末注二", 10),
        _block(5, "title", "第二章 继续", 11, 2),
        _block(6, "text", "前一节的正文引用 ③。", 14),
        _block(7, "title", "一、小节甲", 15, 3),
        _block(8, "page_footnote", "① 小节注一", 18),
        _block(9, "page_footnote", "② 小节注二", 18),
        _block(10, "page_footnote", "③ 小节注三", 18),
        _block(11, "title", "二、小节乙", 19, 3),
        _block(12, "text", "目标正文引用 ③。", 24),
        _block(13, "page_footnote", "③ 章末注三", 25),
        _block(14, "page_footnote", "④ 章末注四", 25),
        _block(15, "title", "第三章 再继续", 27, 2),
    ]


class ChapterEndEvidenceTest(FootnoteToolsBase):
    """chapter_end 必须有章界证据：注节之后的下一个标题须到 spine 层（≤）。"""

    def _use_blocks(self, blocks, structure=None):
        _write_json(self.work / "structure.json",
                    structure if structure is not None else _boundary_structure())
        _write_json(self.work / "popo_blocks.json", blocks)
        self.ctx = BcaContext(self.work, run_dir=self.run)

    def _section(self):
        inventory = self.ok("footnote_inventory", {})
        sections = {item["section_id"]: item for item in inventory["note_sections"]}
        self.assertEqual(len(sections), 1)
        return sections["s1"], inventory

    def _candidates_by_marker(self):
        result = self.ok("footnote_candidates", {})
        return {(item["marker_block_id"], item["marker"]): item["candidates"]
                for item in result["markers"]}, result

    def test_section_level_next_heading_is_not_chapter_end(self):
        # baci s14 同型：注节之后是 level=3 小节标题 → 章界未证
        self._use_blocks(_boundary_blocks())
        section, inventory = self._section()
        self.assertEqual(section["scope"], "unresolved")
        self.assertEqual(
            inventory["counts"]["note_sections_by_scope"].get("unresolved"), 1)
        entries, result = self._candidates_by_marker()
        self.assertEqual(entries[(4, "①")], [])
        self.assertEqual(entries[(4, "②")], [])
        self.assertEqual(result["counts"]["candidates_total"], 0)

    def test_real_next_chapter_keeps_chapter_end(self):
        # defend s4 同型：注节之后是下一章标题（level=2 = spine 层）
        self._use_blocks(_boundary_blocks("第二章 另一条路", 2, 52))
        section, _inventory = self._section()
        self.assertEqual(section["scope"], "chapter_end")
        entries, _result = self._candidates_by_marker()
        candidate = entries[(4, "①")][0]
        self.assertEqual(candidate["note_block_id"], 5)
        self.assertEqual(candidate["confidence"], "high")
        self.assertIn("endnote", [item["kind"] for item in candidate["evidence"]])

    def test_partition_next_heading_is_chapter_end(self):
        # 章界可以更高：注节之后是编标题（level=1 < spine 层）
        self._use_blocks(_boundary_blocks("第二部分 下编", 1, 52))
        section, _inventory = self._section()
        self.assertEqual(section["scope"], "chapter_end")

    def test_missing_structure_evidence_stays_unresolved(self):
        # 无目录词形、无标题块：章界判不出来 → 不动作，不产 endnote 候选
        structure = _boundary_structure()
        structure.pop("toc_entries")
        self._use_blocks([
            _block(1, "text", "续页正文引用 $^{①}$。", 50),
            _block(2, "page_footnote", "① 无证据注文", 51),
        ], structure)
        section, _inventory = self._section()
        self.assertEqual(section["scope"], "unresolved")
        entries, _result = self._candidates_by_marker()
        self.assertEqual(entries[(1, "①")], [])

    def test_nearer_unresolved_section_still_blocks_farther_high(self):
        # 更近的注节章界未证（unresolved）时，更远的章末注节不得因此升为 high
        self._use_blocks([
            _block(1, "title", "第一部分 上编", 40, 1),
            _block(2, "title", "第一章 发展陷阱", 41, 2),
            _block(3, "title", "一、小节甲", 42, 3),
            _block(4, "text", "续页正文引用 $^{①}$。", 50),
            _block(5, "page_footnote", "① 近处小节注文", 51),
            _block(6, "title", "二、小节乙", 52, 3),
            _block(7, "text", "小节正文。", 52),
            _block(8, "page_footnote", "① 远处章末注一", 54),
            _block(9, "page_footnote", "② 远处章末注二", 54),
            _block(10, "title", "第二章 另一条路", 56, 2),
        ])
        entries, _result = self._candidates_by_marker()
        candidates = entries[(4, "①")]
        self.assertEqual([item["note_block_id"] for item in candidates], [8])
        self.assertEqual(candidates[0]["confidence"], "medium")
        self.assertTrue(any("最近的注节" in item["detail"]
                            for item in candidates[0]["evidence"]))

    def test_endnote_competition_uses_full_section_pool(self):
        # mode=endnote 的"同编号竞争"必须按完整注节池算窗口：缩池会把 s1/s2 之间
        # 的同号 marker 也算进来，把本来 high 的目标误降为 medium。
        self._use_blocks(_competition_blocks())
        endnote = self.ok("footnote_candidates", {"mode": "endnote"})
        pairs = {(item["marker_block_id"], item["marker"]): item
                 for item in endnote["candidates"]}
        candidate = pairs[(12, "③")]
        self.assertEqual(candidate["note_block_id"], 13)
        self.assertEqual(candidate["section_id"], "s3")
        self.assertEqual(candidate["confidence"], "high")
        self.assertFalse(any("同编号 marker" in item["detail"]
                             for item in candidate["evidence"]))
        # s2（未证注节）本身仍不产候选
        self.assertNotIn("s2", {item["section_id"] for item in endnote["candidates"]})

    def test_endnote_mode_gives_no_candidate_when_nearest_unresolved_owns_number(self):
        # 情形 B：更近的 unresolved 注节也含同编号 → mode=endnote 完全不给候选；
        # 默认 candidates 仍给更远章末注节 medium（供人工复核，不升 high）。
        self._use_blocks([
            _block(1, "title", "第一部分 上编", 40, 1),
            _block(2, "title", "第一章 发展陷阱", 41, 2),
            _block(3, "text", "续页正文引用 $^{①}$。", 50),
            _block(4, "page_footnote", "① 近处小节注文", 51),
            _block(5, "page_footnote", "② 近处小节注文二", 51),
            _block(6, "title", "二、小节乙", 52, 3),
            _block(7, "text", "小节正文。", 52),
            _block(8, "page_footnote", "① 远处章末注一", 54),
            _block(9, "page_footnote", "② 远处章末注二", 54),
            _block(10, "title", "第二章 另一条路", 56, 2),
        ])
        endnote = self.ok("footnote_candidates", {"mode": "endnote"})
        self.assertEqual(
            [item for item in endnote["candidates"]
             if (item["marker_block_id"], item["marker"]) == (3, "①")], [])
        entries, _result = self._candidates_by_marker()
        candidates = entries[(3, "①")]
        self.assertEqual([item["note_block_id"] for item in candidates], [8])
        self.assertEqual(candidates[0]["confidence"], "medium")

    def test_notes_after_last_heading_stay_unresolved(self):
        # 注节之后再也没有标题（=书末或章末都无从证明）→ 不猜 chapter_end
        self._use_blocks([
            _block(1, "title", "第一章 开始", 1, 1),
            _block(2, "text", "正文引用 $^{①}$。", 5),
            _block(3, "page_footnote", "① 末尾注一", 6),
            _block(4, "page_footnote", "② 末尾注二", 6),
        ])
        section, _inventory = self._section()
        self.assertEqual(section["scope"], "unresolved")
        entries, _result = self._candidates_by_marker()
        self.assertEqual(entries[(2, "①")], [])

    def test_same_page_mapping_untouched(self):
        # 同页映射负例：marker 与注文同页 → scope=page，high 同页候选不受章界收紧影响
        blocks = _boundary_blocks()
        blocks[3] = _block(4, "text", "同页正文引用 $^{①}$。", 51)
        blocks[4] = _block(5, "page_footnote", "① 同页注文", 51)
        blocks[5] = _block(6, "page_footnote", "② 同页注文二", 51)
        self._use_blocks(blocks)
        section, _inventory = self._section()
        self.assertEqual(section["scope"], "page")
        entries, _result = self._candidates_by_marker()
        candidate = entries[(4, "①")][0]
        self.assertEqual(candidate["note_block_id"], 5)
        self.assertEqual(candidate["confidence"], "high")
        self.assertEqual(candidate["distance_pages"], 0)
        self.assertEqual([item["kind"] for item in candidate["evidence"]],
                         ["same_page"])


class SpineRuleReuseTest(unittest.TestCase):
    """spine/partition 判据必须运行时复用渲染层（stage3_epub），不留第二份副本。

    副本一旦与渲染层分叉，表现是"标签悄悄变松 → 多给 high → 自动绑定"，不会报错，
    所以这里既断言"没有副本"，也断言"toc 分支与渲染层 helper 逐口径一致"。
    """

    def test_no_copied_hint_regexes_or_toc_parser(self):
        from bca import footnote_tools
        for name in ("_SPINE_CHAPTER_HINT", "_SPINE_PARTITION_HINT",
                     "_spine_level_from_toc"):
            with self.subTest(name=name):
                self.assertFalse(
                    hasattr(footnote_tools, name),
                    "判据必须复用 stage3_epub，不要复制第二份（{}）".format(name))

    def test_toc_branch_matches_render_layer(self):
        import stage3_epub
        from bca import footnote_tools
        cases = (
            # 编/章/节三级（baci 同型）→ 章层=2
            ([{"text": "第一部分 上编", "level": 1},
              {"text": "第一章 发展陷阱", "level": 2},
              {"text": "一、小节甲", "level": 3}], 2),
            # 无章词形命中（defend 同型）→ 渲染层认不出 → 回退标题层级
            ([{"text": "one 7 JANUARY 1976", "level": 1},
              {"text": "two 14 JANUARY 1976", "level": 1}], None),
            # QFT 反例：多级数字小节不是章，章层=1
            ([{"text": "1. Introduction", "level": 1},
              {"text": "1.1 Overview", "level": 2}], 1),
        )
        for toc, expected in cases:
            with self.subTest(toc=toc):
                _partition, spine = stage3_epub._spine_from_toc(toc)
                outline = footnote_tools._heading_outline(
                    [], {"toc_entries": toc})
                self.assertEqual(outline["spine_level"], spine)
                self.assertEqual(outline["spine_level"], expected)

    def test_render_layer_unavailable_yields_none(self):
        # 渲染层不可用 → 判不出 spine 层 → None（注节一律 unresolved，不猜 spine=1）
        from unittest import mock
        from bca import footnote_tools
        with mock.patch.object(footnote_tools, "_load_stage3_epub",
                               return_value=None):
            outline = footnote_tools._heading_outline(
                [_block(1, "title", "第一章 甲", 1, 2)], {"toc_entries": []})
        self.assertIsNone(outline["spine_level"])

    def test_heading_fallback_and_no_headings_difference(self):
        from bca import footnote_tools
        # 顶层多为"编" → 取第二层作章层
        outline = footnote_tools._heading_outline([
            _block(1, "title", "第一部分 上编", 1, 1),
            _block(2, "title", "第一章 甲", 2, 2),
            _block(3, "title", "第二章 乙", 3, 2),
        ], {"toc_entries": []})
        self.assertEqual(outline["spine_level"], 2)
        # 只有一级标题 → 章层=1
        outline = footnote_tools._heading_outline([
            _block(1, "title", "one 7 JANUARY 1976", 1, 1),
            _block(2, "title", "two 14 JANUARY 1976", 2, 1),
        ], {"toc_entries": []})
        self.assertEqual(outline["spine_level"], 1)
        # 有意分歧：渲染层无标题时默认 spine=1，本判据返回 None（判不出就不动作）
        self.assertIsNone(footnote_tools._heading_outline(
            [], {"toc_entries": []})["spine_level"])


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
            # 章界证据：注节之后是下一章标题
            _block(13, "title", "第二章 下一章", 5, 1),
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
            {"marker_block_id": 4, "marker": "3", "note_block_id": 13},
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
        self.assertEqual(result["notes_unreferenced_total"], 2)  # 12/30
        self.assertEqual(result["warnings"], [])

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
        self.assertEqual(sorted(document["notes_unreferenced"]), [12, 30])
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

    def test_text_target_rejected_before_write(self):
        """text 型注文目标：写入前整批拒绝，不再"写成功但渲染静默忽略"。"""
        self.ok("footnote_bind", {"dry_run": False, "bindings": [
            {"marker_block_id": 1, "marker": "①", "note_block_id": 10}]})
        before = (self.work / BINDINGS_NAME).read_bytes()
        # 块 20 是 text 型、开头编号 1 与 marker 1 严格对应：旧行为写成功但渲染忽略
        result = self.call("footnote_bind", {"dry_run": False, "bindings": [
            {"marker_block_id": 2, "marker": "②", "note_block_id": 11},
            {"marker_block_id": 5, "marker": "1", "note_block_id": 20},
        ]})
        self.assertFalse(result["ok"])
        self.assertIn("未做任何改动", result["error"])
        self.assertIn("page_footnote", result["error"])
        self.assertEqual((self.work / BINDINGS_NAME).read_bytes(), before)
        # dry_run 同样拒绝：闸门在校验期，不是"写盘时跳过"
        dry = self.call("footnote_bind", {"bindings": [
            {"marker_block_id": 5, "marker": "1", "note_block_id": 20}]})
        self.assertFalse(dry["ok"])
        self.assertIn("page_footnote", dry["error"])
        # page_footnote 目标照旧可写
        written = self.ok("footnote_bind", {"dry_run": False, "bindings": [
            {"marker_block_id": 2, "marker": "②", "note_block_id": 11}]})
        self.assertTrue(written["written"])

    def test_marker_validation(self):
        cases = (
            {"marker_block_id": 1, "marker": "②", "note_block_id": 10},   # 不在块里
            {"marker_block_id": 10, "marker": "①", "note_block_id": 10},  # 注文块当 marker 容器
            {"marker_block_id": 1, "marker": "注", "note_block_id": 10},  # 不可识别
            {"marker_block_id": 1, "marker": "①", "note_block_id": 6},    # 不是注文
            {"marker_block_id": 1, "marker": "①", "note_block_id": 20},   # text 型目标（写入前拒绝）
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
        # 两个同号 page_footnote 目标（块 10/11 都是以 ① 开头的页脚注）
        _write_json(self.work / "popo_blocks.json", [
            _block(1, "text", "正文 $^{①}$。", 2),
            _block(10, "page_footnote", "① 注文甲", 2),
            _block(11, "page_footnote", "① 同号注文乙", 2),
        ])
        self.ctx = BcaContext(self.work, run_dir=self.run)
        self.ok("footnote_bind", {"dry_run": False, "bindings": [
            {"marker_block_id": 1, "marker": "①", "note_block_id": 10}]})
        before = (self.work / BINDINGS_NAME).read_bytes()
        conflict = self.call("footnote_bind", {"dry_run": False, "bindings": [
            {"marker_block_id": 1, "marker": "①", "note_block_id": 11}]})
        self.assertFalse(conflict["ok"])
        self.assertIn("冲突", conflict["error"])
        self.assertEqual((self.work / BINDINGS_NAME).read_bytes(), before)

        duplicate = self.ok("footnote_bind", {"bindings": [
            {"marker_block_id": 1, "marker": "①", "note_block_id": 10},
            {"marker_block_id": 1, "marker": "①", "note_block_id": 10}]})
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
            {"marker_block_id": 5, "marker": "1", "note_block_id": 12}]})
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


# ── footnote_audit：未绑原因分类（Task 2）──────────────────────

UNBOUND_CAUSES = ("candidate_available", "no_candidate", "no_page_footnote",
                  "notes_unnumbered", "number_mismatch", "low_conf")


def _cause_blocks():
    """六个未绑原因各一条：只用现有证据判定，不做文本猜测。"""
    return [
        # low_conf：同页 1 个 marker + 1 条无编号注文 → 只有 low 候选
        _block(1, "text", "正文带标记 ①", 10),
        _block(2, "page_footnote", "也有别的划分法和阶段，如第三中间期。", 10),
        # no_page_footnote：本页没有任何 page_footnote 注文块（且无候选）
        _block(3, "text", "正文带标记 ②", 11),
        # notes_unnumbered：同页两条注文全部丢号（整页丢号，且无候选）
        _block(4, "text", "正文带标记 ③", 12),
        _block(5, "page_footnote", "王国维：《殷周制度论》。", 12),
        _block(6, "page_footnote", "傅斯年：《夷夏东西说》。", 12),
        # number_mismatch：同页注文有号但无同形同号（且无候选）
        _block(7, "text", "正文带标记 ④", 13),
        _block(8, "page_footnote", "⑤ 别号注文", 13),
        # no_candidate：同页有严格同号注文，但块首圈码被列表编号规则跳过（无候选）
        _block(9, "text", "⑤ 块首圈码像列表编号", 14),
        _block(10, "page_footnote", "⑤ 同号注文", 14),
        # candidate_available：同页严格同号注文 + high 候选（有候选但未绑）
        _block(11, "text", "正文带标记 ⑥", 15),
        _block(12, "page_footnote", "⑥ 同号注文", 15),
        # candidate_available（跨页）：本页无 page_footnote，注节给了跨页候选
        _block(13, "text", "正文带标记 ⑦", 16),
        _block(14, "page_footnote", "⑦ 别页同号注文", 18),
        # 章界证据：跨页注节之后是下一章标题
        _block(20, "title", "第二章 下一章", 19, 1),
    ]


class FootnoteAuditCauseTest(FootnoteToolsBase):
    def setUp(self):
        super().setUp()
        _write_json(self.work / "popo_blocks.json", _cause_blocks())
        self.ctx = BcaContext(self.work, run_dir=self.run)

    def _audit(self, **params):
        params.setdefault("max_findings", 100)
        return self.ok("footnote_audit", params)

    def test_unbound_by_cause_is_a_partition(self):
        counts = self._audit(report_unbound="all")["counts"]
        self.assertEqual(counts["unbound_markers_total"], 7)
        self.assertEqual(tuple(sorted(counts["unbound_by_cause"])),
                         tuple(sorted(UNBOUND_CAUSES)))
        self.assertEqual(counts["unbound_by_cause"], {
            "candidate_available": 2, "no_candidate": 1, "no_page_footnote": 1,
            "notes_unnumbered": 1, "number_mismatch": 1, "low_conf": 1})
        # 一条 marker 恰落一个原因：和等于未绑总数，不重复计
        self.assertEqual(sum(counts["unbound_by_cause"].values()),
                         counts["unbound_markers_total"])

    def test_cause_reported_per_finding(self):
        result = self._audit(report_unbound="all")
        causes = {(finding["marker_block_id"], finding["marker"]): finding["cause"]
                  for finding in result["findings"]
                  if finding["kind"] == "unbound_marker"}
        self.assertEqual(causes, {
            (1, "①"): "low_conf",
            (3, "②"): "no_page_footnote",
            (4, "③"): "notes_unnumbered",
            (7, "④"): "number_mismatch",
            (9, "⑤"): "no_candidate",
            (11, "⑥"): "candidate_available",
            (13, "⑦"): "candidate_available",
        })
        for finding in result["findings"]:
            if finding["kind"] == "unbound_marker":
                self.assertIn("原因", finding["detail"])

    def test_candidate_available_never_claims_missing_candidate(self):
        """I1 回归：有候选未绑 ≠ 候选层没给候选。"""
        result = self._audit(report_unbound="all")
        by_marker = {(finding["marker_block_id"], finding["marker"]): finding
                     for finding in result["findings"]
                     if finding["kind"] == "unbound_marker"}
        # 同页 high 候选 → candidate_available，detail 不得写「no_candidate」
        self.assertEqual(by_marker[(11, "⑥")]["cause"], "candidate_available")
        self.assertIn("原因=candidate_available", by_marker[(11, "⑥")]["detail"])
        self.assertNotIn("原因=no_candidate", by_marker[(11, "⑥")]["detail"])
        self.assertIn("候选注文块 id=12", by_marker[(11, "⑥")]["detail"])
        # 本页无页脚注但注节给了跨页候选 → candidate_available，不是 no_page_footnote
        self.assertEqual(by_marker[(13, "⑦")]["cause"], "candidate_available")
        self.assertNotIn("原因=no_page_footnote", by_marker[(13, "⑦")]["detail"])
        # 真 no_candidate：候选层确实没给候选（块首圈码被列表编号规则跳过）
        self.assertEqual(by_marker[(9, "⑤")]["cause"], "no_candidate")
        self.assertIn("没有候选注文", by_marker[(9, "⑤")]["detail"])
        # 真 no_page_footnote：本页没有注文，也没有任何候选
        self.assertEqual(by_marker[(3, "②")]["cause"], "no_page_footnote")
        self.assertIn("没有候选注文", by_marker[(3, "②")]["detail"])

    def test_page_numbering_axis_is_auxiliary(self):
        """页级编号旁轴：有候选的 slot 仍能看出整页丢号/有号不符（对照 baseline 16/73/155）。"""
        counts = self._audit(report_unbound="all")["counts"]
        self.assertEqual(counts["unbound_page_numbering"], {
            "no_page_footnote": 2, "notes_unnumbered": 2,
            "number_mismatch": 1, "same_number_numbered": 2})
        self.assertEqual(sum(counts["unbound_page_numbering"].values()),
                         counts["unbound_markers_total"])

    def test_counts_are_full_in_every_report_mode(self):
        expected = {"candidate_available": 2, "no_candidate": 1,
                    "no_page_footnote": 1, "notes_unnumbered": 1,
                    "number_mismatch": 1, "low_conf": 1}
        for mode in ("with_candidates", "all", "none"):
            with self.subTest(report_unbound=mode):
                counts = self._audit(report_unbound=mode)["counts"]
                self.assertEqual(counts["unbound_markers_total"], 7)
                self.assertEqual(counts["unbound_markers_with_candidates"], 3)
                self.assertEqual(counts["unbound_by_cause"], expected)
        self.assertEqual(
            self._audit(report_unbound="all")["counts"]["by_kind"]["unbound_marker"], 7)
        self.assertEqual(
            self._audit(report_unbound="with_candidates")["counts"]["by_kind"]
            ["unbound_marker"], 3)
        none_counts = self._audit(report_unbound="none")["counts"]
        self.assertNotIn("unbound_marker", none_counts["by_kind"])


# ── 候选截断：同页证据可见性（p15 反例）──────────────────────

def _p15_blocks():
    """p15 反例：同页 1 个 marker + 1 条无编号注文，另有 5 条跨页同号注文。"""
    blocks = [
        _block(1, "text", "正文带标记 ①，讲到第三中间期。", 10),
        _block(2, "page_footnote", "也有别的划分法和阶段，如第三中间期、晚期王国等。", 10),
    ]
    for offset, page in enumerate((20, 30, 40, 50, 60)):
        blocks.append(_block(100 + offset, "page_footnote",
                             "① 别页注文（p{}）".format(page), page))
    # 章界证据：这些跨页注节之后是下一章标题（否则一律 unresolved，不给跨页候选）
    blocks.append(_block(200, "title", "第二章 下一章", 61, 1))
    return blocks


class CandidateCapSamePageTest(FootnoteToolsBase):
    def setUp(self):
        super().setUp()
        _write_json(self.work / "popo_blocks.json", _p15_blocks())
        self.ctx = BcaContext(self.work, run_dir=self.run)

    def _candidates(self, cap):
        result = self.ok("footnote_candidates", {"max_candidates": cap})
        entries = {(item["marker_block_id"], item["marker"]): item
                   for item in result["markers"]}
        return entries[(1, "①")]["candidates"]

    def test_same_page_low_not_displaced_by_cross_page_medium(self):
        candidates = self._candidates(5)
        self.assertEqual(len(candidates), 5)
        self.assertEqual([c["note_block_id"] for c in candidates],
                         [100, 101, 102, 103, 2])
        self.assertEqual([c["confidence"] for c in candidates],
                         ["medium", "medium", "medium", "medium", "low"])
        self.assertEqual([c["distance_pages"] for c in candidates],
                         [10, 20, 30, 40, 0])

    def test_truncation_only_drops_farthest_cross_page(self):
        full = self._candidates(6)
        self.assertEqual(len(full), 6)
        # 排序语义不变：置信度优先，low 仍排最后
        self.assertEqual([c["confidence"] for c in full],
                         ["medium"] * 5 + ["low"])
        self.assertEqual(full[-1]["note_block_id"], 2)
        capped = self._candidates(5)
        kept = {c["note_block_id"] for c in capped}
        dropped = [c["note_block_id"] for c in full
                   if c["note_block_id"] not in kept]
        self.assertEqual(dropped, [104])       # 只丢最远的跨页候选
        self.assertIn(2, kept)                 # 同页 low 仍在

    def test_cap_one_keeps_strongest_first_candidate(self):
        # M1：cap=1 时不得把最强首候选换成更弱的同页 low（保位替换只从第二位起）
        candidates = self._candidates(1)
        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0]["note_block_id"], 100)
        self.assertEqual(candidates[0]["confidence"], "medium")
        self.assertEqual(candidates[0]["distance_pages"], 10)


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


class SplitCircledMarkerTest(unittest.TestCase):
    def test_split_thirty_four_key_and_display(self):
        from bca.footnote_tools import _display_marker, _marker_key
        self.assertEqual(_marker_key("③4"), ("circled", 34))
        self.assertEqual(_display_marker("③4"), "㉞")

    def test_split_thirty_four_occurrence_does_not_abort(self):
        from bca.footnote_tools import _marker_occurrences
        occurrences = _marker_occurrences("行政责任 $^{③4}$ 。")
        self.assertEqual(len(occurrences), 1)
        self.assertEqual(occurrences[0]["key"], ("circled", 34))
        self.assertEqual(occurrences[0]["form"], "latex_sup")

    def test_unrelated_marker_shapes_unchanged(self):
        from bca.footnote_tools import _display_marker, _marker_key
        self.assertEqual(_marker_key("①"), ("circled", 1))
        self.assertEqual(_display_marker("①"), "①")
        self.assertEqual(_marker_key("34"), ("number", 34))
        self.assertIsNone(_marker_key("①I247.5"))
        self.assertIsNone(_marker_key("③④"))

    def test_legacy_stage3_marker_matches_renderer(self):
        from bca.footnote_tools import _stage3_fn_marker
        self.assertEqual(_stage3_fn_marker("③4Hucker"), "㉞")
        self.assertEqual(_stage3_fn_marker("$^{③4}$"), "㉞")


class PlainSymbolMarkerTest(FootnoteToolsBase):
    def _symbol_book(self, extended=False):
        blocks = [
            _block(1, "text", "A fantastic TEAM.*", 20),
            _block(10, "page_footnote", "* The A in TEAM is Assessment of Resistance.", 20),
        ]
        if extended:
            blocks[1:1] = [
                _block(2, "text", "* 普通列表项", 20),
                _block(3, "text", "计算 2*3 与 x * y，不是注号。", 20),
                _block(4, "text", "Another claim†", 21),
                _block(11, "page_footnote", "† 另一条符号注文", 21),
                _block(5, "text", "孤立的星号*", 22),
            ]
        _write_json(self.work / "popo_blocks.json", blocks)
        self.ctx = BcaContext(self.work, run_dir=self.run)

    def test_candidates_require_same_page_symbol_note(self):
        self._symbol_book(extended=True)
        result = self.ok("footnote_candidates", {})
        self.assertEqual(result["counts"]["markers_total"], 2)
        self.assertEqual({row["marker_block_id"] for row in result["markers"]}, {1, 4})
        for row in result["markers"]:
            self.assertEqual(row["form"], "plain_symbol")
            self.assertEqual(row["candidates"][0]["note_block_id"],
                             10 if row["marker_block_id"] == 1 else 11)
            self.assertEqual(row["candidates"][0]["confidence"], "high")

    def test_paired_star_emphasis_is_not_a_footnote_marker(self):
        _write_json(self.work / "popo_blocks.json", [
            _block(1, "title", "Five Secrets of Effective Communication (EAR)*", 424),
            _block(2, "text", "*You're right— I was frustrated and got overly aggressive "
                              "with her* (disarming technique). *I'm feeling guilty and ashamed "
                              "right now* (\"I feel\" statement).", 424),
            _block(3, "page_footnote", "* Copyright 1991 by David D. Burns, MD.", 424),
        ])
        self.ctx = BcaContext(self.work, run_dir=self.run)
        result = self.ok("footnote_candidates", {})
        self.assertEqual(result["counts"]["markers_total"], 1)
        self.assertEqual(result["markers"][0]["marker_block_id"], 1)

    def _page_evidence(self):
        import fitz
        import hashlib
        self.run.mkdir(parents=True, exist_ok=True)
        path = self.run / "symbol-page-20.png"
        with fitz.open() as doc:
            page = doc.new_page(width=120, height=120)
            page.insert_text((10, 30), "symbol marker evidence")
            page.get_pixmap().save(path)
        return {"kind": "page_image", "detail": "p20原页", "path": path.name,
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "page": 20}

    def test_same_page_symbol_binding_dry_run(self):
        self._symbol_book()
        result = self.ok("footnote_bind", {"bindings": [{
            "marker_block_id": 1, "marker": "*", "note_block_id": 10,
            "confidence": "low", "evidence": self._page_evidence(),
        }]})
        self.assertTrue(result["dry_run"])
        self.assertFalse(result["written"])
        self.assertEqual(result["added"], 1)
        self.assertFalse((self.work / BINDINGS_NAME).exists())

    def test_existing_symbol_binding_audit_uses_same_shape(self):
        self._symbol_book()
        _write_json(self.work / BINDINGS_NAME, {"version": 1, "book": BOOK, "bindings": [{
            "marker_block_id": 1, "page": 20, "marker": "*", "note_block_id": 10,
            "confidence": "low", "evidence": {"kind": "same_page", "detail": "p20原页"},
        }]})
        result = self.ok("footnote_audit", {"report_unbound": "all"})
        self.assertEqual(result["counts"]["markers_total"], 1)
        self.assertFalse(any(row["kind"] == "binding_marker_not_in_block"
                             for row in result["findings"]))


# ── footnote_audit：marker 覆盖率与共享注（Task 1 质量门）────────

class FootnoteAuditCoverageTest(FootnoteToolsBase):
    """覆盖率的分子/分母必须来自 _marker_slots 与 bound_map，不是 bindings 行数。"""

    def setUp(self):
        super().setUp()
        _write_json(self.work / "popo_blocks.json", [
            _block(1, "text", "正文①。", 2),
            _block(2, "page_footnote", "共享注文内容（无开头编号）。", 2),
            _block(3, "text", "正文②。", 2),
        ])
        self.ctx = BcaContext(self.work, run_dir=self.run)

    def _bind_both(self):
        self.ok("footnote_bind", {"dry_run": False, "bindings": [
            {"marker_block_id": 1, "marker": "①", "note_block_id": 2},
            {"marker_block_id": 3, "marker": "②", "note_block_id": 2}]})

    def test_marker_coverage_uses_marker_slots_not_binding_rows(self):
        self._bind_both()
        # 悬空 binding 行（块不存在）只影响 bindings_total，不影响 marker 分母
        document = self.bindings_doc()
        document["bindings"].append({
            "marker_block_id": 999, "page": 9, "marker": "①",
            "note_block_id": 2, "confidence": "medium",
            "evidence": {"kind": "same_page", "detail": "悬空行"}})
        _write_json(self.work / BINDINGS_NAME, document)
        counts = self.ok("footnote_audit", {})["counts"]
        self.assertEqual(counts["markers_total"], 2)
        self.assertEqual(counts["markers_bound"], 2)
        self.assertEqual(counts["marker_coverage"], 1.0)
        self.assertEqual(counts["bindings_total"], 3)

    def test_marker_coverage_none_without_markers(self):
        _write_json(self.work / "popo_blocks.json", [
            _block(1, "text", "没有 markdown 标记的正文。", 2)])
        self.ctx = BcaContext(self.work, run_dir=self.run)
        counts = self.ok("footnote_audit", {})["counts"]
        self.assertEqual(counts["markers_total"], 0)
        self.assertEqual(counts["markers_bound"], 0)
        self.assertIsNone(counts["marker_coverage"])

    def test_note_multi_source_flags_shared_note_as_medium(self):
        self._bind_both()
        result = self.ok("footnote_audit", {"max_findings": 100})
        findings = [finding for finding in result["findings"]
                    if finding["kind"] == "note_multi_source"]
        self.assertEqual(len(findings), 1)
        finding = findings[0]
        self.assertEqual(finding["severity"], "medium")
        self.assertEqual(finding["note_block_id"], 2)
        self.assertEqual(sorted(finding["marker_block_ids"]), [1, 3])
        self.assertEqual(sorted(finding["markers"]), ["①", "②"])
        self.assertEqual(finding["page"], 2)
        self.assertIn("页图", finding["detail"])
        self.assertIn("共享", finding["detail"])
        counts = result["counts"]
        self.assertEqual(counts["by_kind"]["note_multi_source"], 1)
        # 六类处置轴与页级编号轴仍与未绑总数一致
        self.assertEqual(sum(counts["unbound_by_cause"].values()),
                         counts["unbound_markers_total"])
        self.assertEqual(sum(counts["unbound_page_numbering"].values()),
                         counts["unbound_markers_total"])

    def test_note_multi_source_exposes_each_claimant_number_status(self):
        _write_json(self.work / "popo_blocks.json", [
            _block(1, "text", "正文①。", 2),
            _block(2, "page_footnote", "② 第二处注文。", 2),
            _block(3, "text", "正文②。", 2),
        ])
        self.ctx = BcaContext(self.work, run_dir=self.run)
        _write_json(self.work / BINDINGS_NAME, {
            "version": 1, "book": BOOK,
            "bindings": [
                {"marker_block_id": 1, "page": 2, "marker": "①",
                 "note_block_id": 2, "confidence": "high",
                 "evidence": {"kind": "same_page", "detail": "历史正确绑定"}},
                {"marker_block_id": 3, "page": 2, "marker": "②",
                 "note_block_id": 2, "confidence": "high",
                 "evidence": {"kind": "same_page", "detail": "历史错配"}},
            ],
            "unbound": [], "notes_unreferenced": [],
        })
        finding = next(item for item in self.ok("footnote_audit", {})["findings"]
                       if item["kind"] == "note_multi_source")
        self.assertEqual([slot["note_number_status"]
                          for slot in finding["marker_slots"]],
                         ["mismatch", "match"])

    def test_note_multi_source_unnumbered_claimants_remain_reviewable(self):
        self._bind_both()
        finding = next(item for item in self.ok("footnote_audit", {})["findings"]
                       if item["kind"] == "note_multi_source")
        self.assertEqual([slot["note_number_status"]
                          for slot in finding["marker_slots"]],
                         ["unnumbered", "unnumbered"])

    def test_single_target_note_is_not_multi_source(self):
        self.ok("footnote_bind", {"dry_run": False, "bindings": [
            {"marker_block_id": 1, "marker": "①", "note_block_id": 2}]})
        result = self.ok("footnote_audit", {"max_findings": 100})
        kinds = [finding["kind"] for finding in result["findings"]]
        self.assertNotIn("note_multi_source", kinds)
        self.assertEqual(result["counts"]["markers_bound"], 1)
        self.assertEqual(result["counts"]["marker_coverage"], 0.5)


class FootnoteBindPageEvidenceTest(FootnoteBindTest):
    def _artifact(self):
        import fitz
        import hashlib
        self.run.mkdir(parents=True, exist_ok=True)
        path = self.run / "footnote-page-2.png"
        with fitz.open() as doc:
            page = doc.new_page(width=120, height=120)
            page.insert_text((10, 30), "footnote evidence")
            page.get_pixmap().save(path)
        self.assertTrue(path.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))
        return {"kind": "page_image", "detail": "p2 注区人工核对",
                "path": "footnote-page-2.png",
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "page": 2}

    def test_low_requires_real_page_evidence_without_overwriting(self):
        self.ok("footnote_bind", {"dry_run": False, "bindings": self._valid_batch()})
        before = (self.work / BINDINGS_NAME).read_bytes()
        low = dict(self._valid_batch()[1], confidence="low")
        for dry_run in (True, False):
            result = self.call("footnote_bind", {"dry_run": dry_run, "bindings": [low]})
            self.assertFalse(result["ok"])
            self.assertIn("page_image", result["error"])
            self.assertEqual((self.work / BINDINGS_NAME).read_bytes(), before)

    def test_low_accepts_verified_page_evidence(self):
        evidence = self._artifact()
        result = self.ok("footnote_bind", {"dry_run": False, "bindings": [
            dict(self._valid_batch()[0], confidence="low", evidence=evidence)]})
        self.assertTrue(result["written"])
        saved = self.bindings_doc()["bindings"][0]
        self.assertEqual(saved["confidence"], "low")
        self.assertEqual(saved["evidence"]["path"], "footnote-page-2.png")
        self.assertEqual(saved["evidence"]["sha256"], evidence["sha256"])

    def _merged_actual_page_book(self):
        blocks = _popo_blocks()
        blocks[1] = _block(2, "text", "块起始页的正文②，跨页后的正文①。", 2)
        blocks.append(_block(50, "page_footnote", "① 下一物理页的注文", 3))
        _write_json(self.work / "popo_blocks.json", blocks)
        self.ctx = BcaContext(self.work, run_dir=self.run)
        return {"marker_block_id": 2, "marker": "①", "note_block_id": 50,
                "page": 3, "confidence": "low"}

    def test_low_actual_marker_page_uses_matching_page_image(self):
        binding = self._merged_actual_page_book()
        artifact = dict(self._artifact(), page=3)
        result = self.ok("footnote_bind", {
            "dry_run": False,
            "bindings": [dict(binding, evidence=artifact)],
        })
        self.assertTrue(result["written"])
        saved = next(item for item in self.bindings_doc()["bindings"]
                     if item["marker_block_id"] == 2 and item["marker"] == "①")
        self.assertEqual(saved["page"], 3)
        self.assertEqual(saved["evidence"]["page"], 3)
        audit = self.ok("footnote_audit", {})
        self.assertFalse(any(
            finding["kind"] == "binding_page_evidence_invalid"
            and finding.get("marker_block_id") == 2
            and finding.get("marker") == "①"
            for finding in audit["findings"]))

    def test_low_actual_marker_page_rejects_block_page_image(self):
        binding = self._merged_actual_page_book()
        result = self.call("footnote_bind", {
            "dry_run": False,
            "bindings": [dict(binding, evidence=self._artifact())],
        })
        self.assertFalse(result["ok"])
        self.assertIn("页图 page=2", result["error"])
        self.assertIn("marker 页 3", result["error"])
        self.assertFalse((self.work / BINDINGS_NAME).exists())

    def test_non_low_cannot_override_marker_block_page(self):
        binding = self._merged_actual_page_book()
        artifact = dict(self._artifact(), page=3)
        for confidence in ("medium", "high"):
            with self.subTest(confidence=confidence):
                result = self.call("footnote_bind", {
                    "dry_run": False,
                    "bindings": [dict(binding, confidence=confidence,
                                      evidence=artifact)],
                })
                self.assertFalse(result["ok"])
                self.assertIn("page=3", result["error"])
                self.assertFalse((self.work / BINDINGS_NAME).exists())

    def test_medium_numbering_works_but_fake_page_image_is_rejected(self):
        self.ok("footnote_bind", {"dry_run": False, "bindings": self._valid_batch()})
        before = (self.work / BINDINGS_NAME).read_bytes()
        for evidence in (
                {"kind": "page_image", "detail": "越界", "path": "../outside.png",
                 "sha256": "0" * 64, "page": 2},
                dict(self._artifact(), sha256="0" * 64),
                dict(self._artifact(), page=999),
        ):
            result = self.call("footnote_bind", {"dry_run": False, "bindings": [
                dict(self._valid_batch()[1], confidence="medium", evidence=evidence)]})
            self.assertFalse(result["ok"])
            self.assertNotIn("low 仅", result["error"])
            self.assertEqual((self.work / BINDINGS_NAME).read_bytes(), before)

    def test_low_rejects_wrong_page_and_mixed_evidence_preserves_artifact(self):
        self.ok("footnote_bind", {"dry_run": False, "bindings": self._valid_batch()})
        before = (self.work / BINDINGS_NAME).read_bytes()
        low = dict(self._valid_batch()[1], confidence="low",
                   evidence=dict(self._artifact(), page=999))
        result = self.call("footnote_bind", {"dry_run": False, "bindings": [low]})
        self.assertFalse(result["ok"])
        self.assertIn("999", result["error"])
        self.assertIn("2", result["error"])
        self.assertEqual((self.work / BINDINGS_NAME).read_bytes(), before)

        mixed = [{"kind": "numbering", "detail": "编号复核"}, self._artifact()]
        written = self.ok("footnote_bind", {"dry_run": False, "replace": True,
            "bindings": [dict(self._valid_batch()[1], confidence="low", evidence=mixed)]})
        self.assertTrue(written["written"])
        saved = self.bindings_doc()["bindings"][0]["evidence"]
        artifacts = [item for item in saved if item["kind"] == "page_image"]
        self.assertEqual(artifacts[0]["sha256"], mixed[1]["sha256"])

    def test_medium_endnote_accepts_its_note_page(self):
        blocks = [
            _block(40, "page_footnote", "1. 书末注甲", 7)
            if block["id"] == 40 else block for block in _popo_blocks()
        ]
        _write_json(self.work / "popo_blocks.json", blocks)
        self.ctx = BcaContext(self.work, run_dir=self.run)
        artifact = dict(self._artifact(), page=7)
        result = self.ok("footnote_bind", {"dry_run": False, "bindings": [
            {"marker_block_id": 5, "marker": "1", "note_block_id": 40,
             "confidence": "medium", "evidence": artifact}]})
        self.assertTrue(result["written"])
        saved = self.bindings_doc()["bindings"][0]
        self.assertEqual(saved["page"], 4)
        self.assertEqual(saved["evidence"]["page"], 7)


# ── footnote_bind：结构失效重建（rebuild_invalid，Task B）──────
#
# 口径（docs/superpowers/plans/2026-11-05-bca-footnote-next.md Task B）：
# - 只有"结构硬失效"才考虑重建：marker 块缺失 / 注文块缺失 / marker 原串不在块 /
#   目标非可渲染 page_footnote / 同一 marker 多目标冲突；
# - note_multi_source（共享注）、legacy 低置信缺页图证据 = 待证，不触发重建；
# - 结构仍合法的中/高/低置信原样保留在 bindings 里；
# - 失效行移出 bindings，但原文（含 evidence）完整留在文件内 rebuild_log；
# - 无旧文件 / 无硬失效 / 本批无合法新增 → 不写、不拍快照、原文件字节不动；
# - 绝不按旧 id 猜新映射：旧 marker 内容漂移后不会被自动改绑。

REBUILD_HARD_REASONS = (
    "binding_marker_block_missing",
    "binding_marker_container_invalid",
    "binding_marker_not_in_block",
    "binding_note_block_missing",
    "binding_note_not_renderable",
    "binding_note_number_mismatch",
    "marker_multi_target",
)


def _rebuild_blocks():
    return [
        _block(1, "title", "第一章 开始 $^{①}$", 2, 1),
        _block(2, "text", "正文……②", 2),
        _block(3, "text", "引用文献[1]。", 3),
        _block(4, "text", "无 marker 的正文。", 4),
        # 内容已漂移：旧文件把 ① 绑在这里，现在这块只有 ③
        _block(5, "text", "内容已漂移的块 $^{③}$", 5),
        _block(6, "text", "另一段 $^{④}$", 6),
        _block(7, "text", "指向非注文块的引用 $^{⑤}$", 7),
        _block(8, "text", "冲突引用 $^{⑥}$", 8),
        _block(9, "text", "共享注引用 $^{⑦}$", 7),
        # 页脚注
        _block(10, "page_footnote", "① 注文甲", 2),
        _block(11, "page_footnote", "② 注文乙", 2),
        _block(12, "page_footnote", "1 注文丙", 3),
        _block(13, "page_footnote", "⑤ 共享注文", 7),
        _block(14, "page_footnote", "③ 旧注文", 5),
        _block(17, "page_footnote", "③ 新注文", 5),
        # text 型"注文"：渲染层不消费，属非可渲染目标
        _block(15, "text", "20. 普通正文，不是注文", 8),
    ]


def _legacy_rebuild_doc():
    """10 行旧文件：4 行结构合法（high/medium/low/共享注），6 行硬失效。"""
    return {
        "version": 1,
        "book": BOOK,
        "updated": "2026-10-31T22:00:00+0800",
        "bindings": [
            {"marker_block_id": 1, "page": 2, "marker": "①",
             "note_block_id": 10, "confidence": "high",
             "evidence": {"kind": "same_page", "detail": "同页 p2"}},
            {"marker_block_id": 2, "page": 2, "marker": "②",
             "note_block_id": 11, "confidence": "medium",
             "evidence": {"kind": "numbering", "detail": "编号对应"}},
            {"marker_block_id": 3, "page": 3, "marker": "[1]",
             "note_block_id": 12, "confidence": "low",
             "evidence": {"kind": "same_page", "detail": "legacy 无页图证据"}},
            {"marker_block_id": 9, "page": 7, "marker": "⑦",
             "note_block_id": 10, "confidence": "medium",
             "evidence": {"kind": "same_page", "detail": "共享注（同前注）"}},
            {"marker_block_id": 5, "page": 5, "marker": "①",
             "note_block_id": 14, "confidence": "medium",
             "evidence": {"kind": "same_page", "detail": "漂移旧行"}},
            {"marker_block_id": 6, "page": 6, "marker": "④",
             "note_block_id": 999, "confidence": "medium",
             "evidence": {"kind": "numbering", "detail": "注文块已丢"}},
            {"marker_block_id": 777, "page": 9, "marker": "①",
             "note_block_id": 10, "confidence": "high",
             "evidence": {"kind": "same_page", "detail": "marker 块已丢"}},
            {"marker_block_id": 7, "page": 7, "marker": "⑤",
             "note_block_id": 15, "confidence": "high",
             "evidence": {"kind": "same_page", "detail": "目标不是 page_footnote"}},
            {"marker_block_id": 8, "page": 8, "marker": "⑥",
             "note_block_id": 13, "confidence": "high",
             "evidence": {"kind": "numbering", "detail": "冲突甲"}},
            {"marker_block_id": 8, "page": 8, "marker": "⑥",
             "note_block_id": 14, "confidence": "medium",
             "evidence": {"kind": "numbering", "detail": "冲突乙"}},
        ],
        "unbound": [],
        "notes_unreferenced": [],
    }


def _shared_note_blocks():
    """只有软异常（共享注）与 legacy 低置信：不得触发重建。"""
    return [
        _block(1, "text", "正文 $^{①}$", 2),
        _block(2, "text", "正文 $^{②}$", 2),
        _block(9, "text", "共享注引用 $^{⑦}$", 2),
        _block(10, "page_footnote", "① 注文甲", 2),
        _block(11, "page_footnote", "② 注文乙", 2),
    ]


class FootnoteBindRebuildTest(FootnoteToolsBase):
    def setUp(self):
        super().setUp()
        _write_json(self.work / "popo_blocks.json", _rebuild_blocks())
        self.ctx = BcaContext(self.work, run_dir=self.run)

    def write_legacy(self, doc=None):
        _write_json(self.work / BINDINGS_NAME, doc or _legacy_rebuild_doc())
        return (self.work / BINDINGS_NAME).read_bytes()

    def new_batch(self):
        """块 5 漂移后真实存在的 marker ③ → 同页新注文 17（独立候选，不来自旧行）。"""
        return [{"marker_block_id": 5, "marker": "③", "note_block_id": 17,
                 "confidence": "high",
                 "evidence": {"kind": "same_page", "detail": "同页 p5 唯一 high"}}]

    def snapshot_dirs(self):
        root = self.run / "backups"
        return sorted(path for path in root.glob("*") if path.is_dir()) \
            if root.is_dir() else []

    def active_keys(self):
        return {(item["marker_block_id"], item["marker"])
                for item in self.bindings_doc()["bindings"]}

    # 1) 正例：失效行移出、合法 medium/high/low 保留、新绑定写入
    def test_rebuild_keeps_valid_rows_and_archives_only_invalid(self):
        before = self.write_legacy()
        result = self.ok("footnote_bind", {
            "dry_run": False, "rebuild_invalid": True,
            "bindings": self.new_batch(),
            "reason": "单测：结构失效重建"})
        self.assertTrue(result["written"])
        rebuild = result["rebuild"]
        self.assertTrue(rebuild["requested"])
        self.assertEqual(rebuild["status"], "rebuilt")
        self.assertEqual(rebuild["invalid_total"], 6)
        self.assertEqual(rebuild["by_reason"], {
            "binding_marker_not_in_block": 1,
            "binding_note_block_missing": 1,
            "binding_marker_block_missing": 1,
            "binding_note_not_renderable": 1,
            "marker_multi_target": 2,
        })
        self.assertEqual(rebuild["preserved_total"], 4)
        self.assertEqual(rebuild["preserved_by_confidence"],
                         {"high": 1, "medium": 2, "low": 1})
        self.assertEqual(rebuild["removed_total"], 6)
        self.assertEqual(rebuild["pending_total"], 6)
        self.assertEqual(rebuild["superseded_total"], 0)
        self.assertEqual(result["added"], 1)
        self.assertEqual(result["merged_total"], 5)

        document = self.bindings_doc()
        self.assertEqual(self.active_keys(), {
            (1, "①"), (2, "②"), (3, "[1]"), (9, "⑦"), (5, "③")})
        preserved = {(item["marker_block_id"], item["marker"]): item
                     for item in document["bindings"]}
        # 合法 medium 原样保留（evidence 不被重写）
        self.assertEqual(preserved[(2, "②")]["confidence"], "medium")
        self.assertEqual(preserved[(2, "②")]["evidence"]["detail"], "编号对应")
        self.assertEqual(preserved[(3, "[1]")]["confidence"], "low")
        self.assertEqual(preserved[(9, "⑦")]["note_block_id"], 10)

        log = document["rebuild_log"]
        self.assertEqual(len(log), 1)
        record = log[0]
        self.assertEqual(record["mode"], "rebuild_invalid")
        self.assertEqual(record["reason"], "单测：结构失效重建")
        self.assertIn("at", record)
        archived = record["removed"]
        self.assertEqual(len(archived), 6)
        archived_keys = {(item["binding"]["marker_block_id"],
                          item["binding"]["marker"]) for item in archived}
        self.assertEqual(archived_keys, {
            (5, "①"), (6, "④"), (777, "①"), (7, "⑤"), (8, "⑥")})
        for item in archived:
            self.assertIn(item["invalid_reason"], REBUILD_HARD_REASONS)
            self.assertIn(item["status"], ("pending", "superseded"))
            self.assertTrue(item["invalid_detail"])
            # 原文逐字保留（含 evidence 与 confidence）
            for field in ("marker_block_id", "page", "marker", "note_block_id",
                          "confidence", "evidence"):
                self.assertIn(field, item["binding"])
        drift = next(item for item in archived
                     if item["binding"]["marker_block_id"] == 5)
        self.assertEqual(drift["binding"]["evidence"]["detail"], "漂移旧行")
        self.assertEqual(drift["status"], "pending")
        self.assertIsNone(drift["superseded_by"])

        # 快照里有重建前的完整旧文件
        self.assertIsNotNone(result["backup"])
        snapshot_file = Path(result["backup_dir"]) / BINDINGS_NAME
        self.assertEqual(snapshot_file.read_bytes(), before)

        # 重建后审计不再报这些硬失效
        audit = self.ok("footnote_audit", {"report_unbound": "all"})
        counts = audit["counts"]["by_kind"]
        self.assertEqual(counts.get("binding_marker_not_in_block", 0), 0)
        self.assertEqual(counts.get("binding_marker_container_invalid", 0), 0)
        self.assertEqual(counts.get("binding_note_not_renderable", 0), 0)
        self.assertEqual(counts.get("binding_note_number_mismatch", 0), 0)
        self.assertEqual(counts.get("marker_multi_target", 0), 0)

    # 2) 无合法新增：不写、不拍快照
    def test_rebuild_refused_when_batch_adds_nothing(self):
        before = self.write_legacy()
        result = self.call("footnote_bind", {
            "dry_run": False, "rebuild_invalid": True,
            "bindings": [{"marker_block_id": 1, "marker": "①",
                          "note_block_id": 10}]})
        self.assertFalse(result["ok"])
        self.assertIn("未做任何改动", result["error"])
        self.assertIn("新增", result["error"])
        self.assertEqual((self.work / BINDINGS_NAME).read_bytes(), before)
        self.assertEqual(self.snapshot_dirs(), [])

    # 3) 只有软异常（共享注 + legacy low）：禁止重建
    def test_rebuild_refused_without_structural_invalid(self):
        _write_json(self.work / "popo_blocks.json", _shared_note_blocks())
        self.ctx = BcaContext(self.work, run_dir=self.run)
        before = self.write_legacy({
            "version": 1, "book": BOOK,
            "bindings": [
                {"marker_block_id": 1, "page": 2, "marker": "①",
                 "note_block_id": 10, "confidence": "high",
                 "evidence": {"kind": "same_page", "detail": "同页"}},
                {"marker_block_id": 9, "page": 2, "marker": "⑦",
                 "note_block_id": 10, "confidence": "medium",
                 "evidence": {"kind": "same_page", "detail": "共享注"}},
                {"marker_block_id": 2, "page": 2, "marker": "②",
                 "note_block_id": 11, "confidence": "low",
                 "evidence": {"kind": "same_page", "detail": "legacy 无页图"}},
            ],
            "unbound": [], "notes_unreferenced": []})
        audit = self.ok("footnote_audit", {})
        self.assertEqual(audit["counts"]["note_multi_source"], 1)

        result = self.call("footnote_bind", {
            "dry_run": False, "rebuild_invalid": True,
            "bindings": [{"marker_block_id": 1, "marker": "①",
                          "note_block_id": 10}]})
        self.assertFalse(result["ok"])
        self.assertIn("未做任何改动", result["error"])
        self.assertIn("结构", result["error"])
        self.assertEqual((self.work / BINDINGS_NAME).read_bytes(), before)
        self.assertEqual(self.snapshot_dirs(), [])

    # 4) 无旧文件：禁止 rebuild
    def test_rebuild_refused_without_existing_file(self):
        result = self.call("footnote_bind", {
            "dry_run": False, "rebuild_invalid": True,
            "bindings": self.new_batch()})
        self.assertFalse(result["ok"])
        self.assertIn("未做任何改动", result["error"])
        self.assertFalse((self.work / BINDINGS_NAME).exists())
        self.assertEqual(self.snapshot_dirs(), [])

    # 5) preview 只读
    def test_rebuild_dry_run_is_readonly_and_reports_plan(self):
        before = self.write_legacy()
        result = self.ok("footnote_bind", {
            "rebuild_invalid": True, "bindings": self.new_batch()})
        self.assertTrue(result["dry_run"])
        self.assertFalse(result["written"])
        self.assertIsNone(result["backup"])
        self.assertEqual(result["rebuild"]["status"], "would_rebuild")
        self.assertEqual(result["rebuild"]["invalid_total"], 6)
        self.assertEqual(result["rebuild"]["preserved_total"], 4)
        self.assertEqual(len(result["rebuild"]["removed"]), 6)
        self.assertEqual((self.work / BINDINGS_NAME).read_bytes(), before)
        self.assertEqual(self.snapshot_dirs(), [])

    # 6) 批次有非法条目：整批不写、不拍快照（无部分写）
    def test_rebuild_invalid_batch_leaves_file_untouched(self):
        before = self.write_legacy()
        batch = self.new_batch() + [
            {"marker_block_id": 5, "marker": "⑨", "note_block_id": 17}]
        result = self.call("footnote_bind", {
            "dry_run": False, "rebuild_invalid": True, "bindings": batch})
        self.assertFalse(result["ok"])
        self.assertIn("未做任何改动", result["error"])
        self.assertEqual((self.work / BINDINGS_NAME).read_bytes(), before)
        self.assertEqual(self.snapshot_dirs(), [])

    # 7) 旧文件损坏：不猜、不覆盖
    def test_rebuild_never_overwrites_corrupt_legacy_file(self):
        path = self.work / BINDINGS_NAME
        path.write_text("{not json", encoding="utf-8")
        result = self.call("footnote_bind", {
            "dry_run": False, "rebuild_invalid": True,
            "bindings": self.new_batch()})
        self.assertFalse(result["ok"])
        self.assertEqual(path.read_text(encoding="utf-8"), "{not json")
        self.assertEqual(self.snapshot_dirs(), [])

    # 7b) 旧文件 rebuild_log 结构非法：不猜、不覆盖（历史归档不可丢）
    def test_rebuild_refuses_broken_rebuild_log(self):
        doc = _legacy_rebuild_doc()
        doc["rebuild_log"] = {"not": "a list"}
        _write_json(self.work / BINDINGS_NAME, doc)
        before = (self.work / BINDINGS_NAME).read_bytes()
        result = self.call("footnote_bind", {
            "dry_run": False, "rebuild_invalid": True,
            "bindings": self.new_batch()})
        self.assertFalse(result["ok"])
        self.assertIn("rebuild_log", result["error"])
        self.assertEqual((self.work / BINDINGS_NAME).read_bytes(), before)
        self.assertEqual(self.snapshot_dirs(), [])

    # 8) 快照 rollback 恢复旧文件
    def test_rebuild_snapshot_rollback_restores_legacy_file(self):
        before = self.write_legacy()
        result = self.ok("footnote_bind", {
            "dry_run": False, "rebuild_invalid": True,
            "bindings": self.new_batch()})
        self.assertTrue(result["written"])
        self.assertNotEqual((self.work / BINDINGS_NAME).read_bytes(), before)
        rolled = self.ok("snapshot", {"action": "rollback",
                                      "snapshot": result["backup"],
                                      "dry_run": False})
        self.assertIn(BINDINGS_NAME, rolled["restored"])
        self.assertEqual((self.work / BINDINGS_NAME).read_bytes(), before)

    # 9) 漂移的旧 marker 不会被自动改绑
    def test_rebuild_does_not_rebind_drifted_marker(self):
        self.write_legacy()
        self.ok("footnote_bind", {
            "dry_run": False, "rebuild_invalid": True,
            "bindings": self.new_batch()})
        keys = self.active_keys()
        self.assertNotIn((5, "①"), keys)          # 旧行不留在活动映射里
        self.assertIn((5, "③"), keys)             # 新行来自本批候选，不是猜的
        document = self.bindings_doc()
        new_row = next(item for item in document["bindings"]
                       if (item["marker_block_id"], item["marker"]) == (5, "③"))
        self.assertEqual(new_row["note_block_id"], 17)
        self.assertEqual(new_row["evidence"]["detail"], "同页 p5 唯一 high")
        # 旧注文 14 不再被任何活动行引用（恢复需要人工/页图，不自动猜）
        self.assertNotIn(14, {item["note_block_id"] for item in document["bindings"]})
        archived = document["rebuild_log"][0]["removed"]
        drift = next(item for item in archived
                     if item["binding"]["marker_block_id"] == 5)
        self.assertEqual(drift["binding"]["note_block_id"], 14)
        self.assertEqual(drift["binding"]["marker"], "①")

    # 9b) marker 容器非法 / note 首号不对应 → 结构失效；无号续注保留
    def test_rebuild_treats_container_and_number_mismatch_as_invalid(self):
        blocks = _rebuild_blocks() + [
            # page_footnote 被当成正文 marker 容器（原串虽在，渲染层不从注文块取 marker）
            _block(18, "page_footnote", "① 注文丁", 6),
            # 无开头编号的续注：不得仅凭"无号"判失效
            _block(19, "page_footnote", "续注：没有开头编号的注文", 5),
        ]
        _write_json(self.work / "popo_blocks.json", blocks)
        self.ctx = BcaContext(self.work, run_dir=self.run)
        before = self.write_legacy({
            "version": 1, "book": BOOK,
            "bindings": [
                {"marker_block_id": 2, "page": 2, "marker": "②",
                 "note_block_id": 11, "confidence": "medium",
                 "evidence": {"kind": "numbering", "detail": "合法 medium"}},
                {"marker_block_id": 5, "page": 5, "marker": "③",
                 "note_block_id": 19, "confidence": "low",
                 "evidence": {"kind": "same_page", "detail": "legacy 无页图·无号续注"}},
                {"marker_block_id": 18, "page": 6, "marker": "①",
                 "note_block_id": 11, "confidence": "high",
                 "evidence": {"kind": "same_page", "detail": "容器非法"}},
                {"marker_block_id": 6, "page": 6, "marker": "④",
                 "note_block_id": 13, "confidence": "medium",
                 "evidence": {"kind": "numbering", "detail": "首号不符"}},
            ],
            "unbound": [], "notes_unreferenced": []})
        result = self.ok("footnote_bind", {
            "dry_run": False, "rebuild_invalid": True,
            "bindings": [{"marker_block_id": 1, "marker": "①", "note_block_id": 10,
                          "confidence": "high",
                          "evidence": {"kind": "same_page", "detail": "同页 p2"}}]})
        rebuild = result["rebuild"]
        self.assertEqual(rebuild["status"], "rebuilt")
        self.assertEqual(rebuild["invalid_total"], 2)
        self.assertEqual(rebuild["by_reason"], {
            "binding_marker_container_invalid": 1,
            "binding_note_number_mismatch": 1,
        })
        # 合法 medium 与无号续注（legacy 无页图）都保留
        self.assertEqual(rebuild["preserved_total"], 2)
        self.assertEqual(rebuild["preserved_by_confidence"],
                         {"high": 0, "medium": 1, "low": 1})
        self.assertEqual(rebuild["pending_total"], 2)
        by_key = {(entry["marker_block_id"], entry["marker"]): entry
                  for entry in rebuild["removed"]}
        self.assertIn("page_footnote", by_key[(18, "①")]["invalid_detail"])
        self.assertIn("⑤", by_key[(6, "④")]["invalid_detail"])
        self.assertIn("④", by_key[(6, "④")]["invalid_detail"])
        self.assertTrue(all(entry["status"] == "pending"
                            for entry in by_key.values()))
        keys = self.active_keys()
        self.assertEqual(keys, {(2, "②"), (5, "③"), (1, "①")})
        self.assertEqual((Path(result["backup_dir"]) / BINDINGS_NAME).read_bytes(),
                         before)


    def test_normal_append_semantics_unchanged(self):
        before = self.write_legacy()
        result = self.ok("footnote_bind", {
            "dry_run": False, "bindings": self.new_batch()})
        self.assertTrue(result["written"])
        self.assertFalse(result["rebuild"]["requested"])
        self.assertEqual(result["rebuild"]["invalid_total"], 6)
        self.assertIsNone(result["rebuild"].get("log"))
        document = self.bindings_doc()
        # 旧 10 行里 (8,⑥) 是同一 marker 两目标的重复行，普通合并只留第一条
        # （既有 append 语义，未因本次改动变化）；失效行一律照旧留在文件里。
        self.assertEqual(len(document["bindings"]), 10)
        keys = self.active_keys()
        for stale in ((5, "①"), (6, "④"), (777, "①"), (7, "⑤"), (8, "⑥")):
            self.assertIn(stale, keys)
        self.assertIn((5, "③"), keys)
        self.assertNotIn("rebuild_log", document)
        self.assertTrue(any("777" in item for item in result["warnings"]))
        self.assertTrue(any("999" in item for item in result["warnings"]))
        self.assertNotEqual((self.work / BINDINGS_NAME).read_bytes(), before)


def _legacy_row(block_id, marker, note_id, confidence="high",
                evidence=None, page=None):
    row = {"marker_block_id": block_id, "marker": marker,
           "note_block_id": note_id, "confidence": confidence,
           "evidence": (evidence if evidence is not None
                        else {"kind": "same_page", "detail": "legacy"})}
    if page is not None:
        row["page"] = page
    return row


class FootnoteRebuildSharedNoteTest(FootnoteToolsBase):
    """I1：共享注只在「首号与至少一个结构合法 claimant 对应」时才豁免；
    块首列表编号不能充当 claimant；两条都对不上的不能互相合法化。"""

    def setUp(self):
        super().setUp()
        _write_json(self.work / "popo_blocks.json", _rebuild_blocks())
        self.ctx = BcaContext(self.work, run_dir=self.run)

    def use_blocks(self, blocks):
        _write_json(self.work / "popo_blocks.json", blocks)
        self.ctx = BcaContext(self.work, run_dir=self.run)

    def write_legacy(self, rows, log=None):
        doc = {"version": 1, "book": BOOK, "bindings": rows,
               "unbound": [], "notes_unreferenced": []}
        if log is not None:
            doc["rebuild_log"] = log
        _write_json(self.work / BINDINGS_NAME, doc)
        return (self.work / BINDINGS_NAME).read_bytes()

    def new_batch(self):
        return [{"marker_block_id": 5, "marker": "③", "note_block_id": 17,
                 "confidence": "high",
                 "evidence": {"kind": "same_page", "detail": "同页 p5 唯一 high"}}]

    def rebuild(self, **extra):
        params = {"dry_run": False, "rebuild_invalid": True,
                  "bindings": self.new_batch()}
        params.update(extra)
        return self.ok("footnote_bind", params)

    # 两条首号都对不上同一注文：不得互相合法化，且必须可被 rebuild 清掉
    def test_two_wrong_rows_sharing_a_note_are_both_invalid(self):
        self.use_blocks(_rebuild_blocks() + [
            _block(30, "text", "甲段 $^{①}$", 2),
            _block(31, "text", "乙段 $^{①}$", 2),
            _block(32, "page_footnote", "② 注文（首号与两个 marker 都不符）", 2),
        ])
        before = self.write_legacy([
            _legacy_row(30, "①", 32),
            _legacy_row(31, "①", 32),
        ])
        result = self.rebuild()
        rebuild = result["rebuild"]
        self.assertEqual(rebuild["invalid_total"], 2)
        self.assertEqual(rebuild["by_reason"], {"binding_note_number_mismatch": 2})
        self.assertEqual(rebuild["shared_notes"], 0)
        self.assertEqual(rebuild["shared_note_unverified"], 1)
        self.assertEqual(rebuild["preserved_total"], 0)
        keys = {(item["marker_block_id"], item["marker"])
                for item in self.bindings_doc()["bindings"]}
        self.assertEqual(keys, {(5, "③")})
        self.assertNotEqual((self.work / BINDINGS_NAME).read_bytes(), before)

    # 块首列表编号不能当共享注 claimant
    def test_list_numbering_marker_is_not_a_shared_claimant(self):
        self.use_blocks(_rebuild_blocks() + [
            _block(33, "text", "① 段首列表编号不是脚注 marker", 2),
            _block(34, "text", "正文引用 $^{②}$", 2),
            _block(35, "page_footnote", "① 注文", 2),
        ])
        self.write_legacy([
            _legacy_row(33, "①", 35),
            _legacy_row(34, "②", 35),
        ])
        result = self.rebuild()
        rebuild = result["rebuild"]
        self.assertEqual(rebuild["invalid_total"], 1)
        self.assertEqual(rebuild["by_reason"], {"binding_note_number_mismatch": 1})
        self.assertEqual(rebuild["shared_notes"], 0)
        keys = {(item["marker_block_id"], item["marker"])
                for item in self.bindings_doc()["bindings"]}
        self.assertIn((33, "①"), keys)       # 自身首号对得上，保留
        self.assertNotIn((34, "②"), keys)    # 借列表编号"共享"的错配被清出活动映射

    # 真正同前注：首号对得上第一个 claimant → 保留并计数
    def test_genuine_shared_note_is_preserved_and_counted(self):
        self.use_blocks(_rebuild_blocks() + [
            _block(36, "text", "甲 $^{①}$", 2),
            _block(37, "text", "乙 $^{②}$", 2),
            _block(38, "page_footnote", "① 同前注（共享）", 2),
        ])
        self.write_legacy([
            _legacy_row(36, "①", 38),
            _legacy_row(37, "②", 38, confidence="medium"),
            _legacy_row(777, "①", 38),        # 让 rebuild 有可写的新增
        ])
        result = self.rebuild()
        rebuild = result["rebuild"]
        self.assertEqual(rebuild["invalid_total"], 1)
        self.assertEqual(rebuild["by_reason"], {"binding_marker_block_missing": 1})
        self.assertEqual(rebuild["shared_notes"], 1)
        self.assertEqual(rebuild["shared_note_unverified"], 0)
        self.assertEqual(rebuild["preserved_total"], 2)
        keys = {(item["marker_block_id"], item["marker"])
                for item in self.bindings_doc()["bindings"]}
        self.assertEqual(keys, {(36, "①"), (37, "②"), (5, "③")})


class FootnoteRebuildSoftPendingTest(FootnoteToolsBase):
    """I2 + Minor：无号目标只 pending、不判失效但必须可见；evidence 原样保留；
    preserved 计数与 base_map 去重同口径；rebuild_log 逐条校验。"""

    def setUp(self):
        super().setUp()
        _write_json(self.work / "popo_blocks.json", _rebuild_blocks())
        self.ctx = BcaContext(self.work, run_dir=self.run)

    def use_blocks(self, blocks):
        _write_json(self.work / "popo_blocks.json", blocks)
        self.ctx = BcaContext(self.work, run_dir=self.run)

    def write_legacy(self, rows, log=None):
        doc = {"version": 1, "book": BOOK, "bindings": rows,
               "unbound": [], "notes_unreferenced": []}
        if log is not None:
            doc["rebuild_log"] = log
        _write_json(self.work / BINDINGS_NAME, doc)
        return (self.work / BINDINGS_NAME).read_bytes()

    def new_batch(self):
        return [{"marker_block_id": 5, "marker": "③", "note_block_id": 17,
                 "confidence": "high",
                 "evidence": {"kind": "same_page", "detail": "同页 p5 唯一 high"}}]

    def rebuild(self, **extra):
        params = {"dry_run": False, "rebuild_invalid": True,
                  "bindings": self.new_batch()}
        params.update(extra)
        return self.ok("footnote_bind", params)

    # 无编号目标：保留在活动 bindings，但必须 pending 可见（不是"已证合法"）
    def test_unnumbered_note_is_preserved_but_reported_pending(self):
        self.use_blocks(_rebuild_blocks() + [
            _block(39, "text", "正文 $^{①}$", 2),
            _block(40, "page_footnote",
                   "Bye, Trevor. 这其实是正文对话，被误标成 page_footnote。", 2),
        ])
        self.write_legacy([
            _legacy_row(39, "①", 40, confidence="medium"),
            _legacy_row(777, "①", 40),        # 无硬失效就没法重建，用它制造可写条件
        ])
        result = self.rebuild()
        rebuild = result["rebuild"]
        self.assertEqual(rebuild["invalid_total"], 1)
        self.assertEqual(rebuild["preserved_total"], 1)
        self.assertEqual(rebuild["preserved_soft"],
                         {"unnumbered_note": 1,
                          "legacy_low_without_page_image": 0})
        pending = rebuild["preserved_pending"]
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0]["marker_block_id"], 39)
        self.assertEqual(pending[0]["note_block_id"], 40)
        self.assertEqual(pending[0]["reason"], "binding_note_unnumbered")
        keys = {(item["marker_block_id"], item["marker"])
                for item in self.bindings_doc()["bindings"]}
        self.assertIn((39, "①"), keys)        # 不删，只标记待证
        # audit 必须同时报出该行（不能静默当合法）
        audit = self.ok("footnote_audit", {})
        unnumbered = [item for item in audit["findings"]
                      if item["kind"] == "binding_note_unnumbered"]
        self.assertEqual(len(unnumbered), 1)
        self.assertEqual(unnumbered[0]["note_block_id"], 40)

    # legacy 低置信缺页图：保留且计入 preserved_soft
    def test_legacy_low_without_page_image_is_counted_soft(self):
        self.write_legacy([
            _legacy_row(3, "[1]", 12, confidence="low",
                        evidence={"kind": "same_page", "detail": "legacy 无页图"}),
            _legacy_row(777, "①", 12),
        ])
        rebuild = self.rebuild()["rebuild"]
        self.assertEqual(rebuild["preserved_soft"]["legacy_low_without_page_image"], 1)
        self.assertEqual(rebuild["preserved_soft"]["unnumbered_note"], 0)
        reasons = [item["reason"] for item in rebuild["preserved_pending"]]
        self.assertEqual(reasons, ["binding_legacy_low_without_page_image"])

    # 保留行的 evidence 原样保留（数组不折叠）
    def test_preserved_evidence_keeps_original_array(self):
        evidence = [{"kind": "same_page", "detail": "同页 p2"},
                    {"kind": "numbering", "detail": "编号对应"}]
        self.write_legacy([
            _legacy_row(1, "①", 10, confidence="medium", evidence=evidence),
            _legacy_row(777, "①", 10),
        ])
        self.rebuild()
        saved = [item for item in self.bindings_doc()["bindings"]
                 if (item["marker_block_id"], item["marker"]) == (1, "①")][0]
        self.assertEqual(saved["evidence"], evidence)

    # preserved 计数与 base_map 去重同口径
    def test_preserved_counts_dedupe_like_base_map(self):
        self.write_legacy([
            _legacy_row(1, "①", 10),
            _legacy_row(1, "①", 10),
            _legacy_row(2, "②", 11, confidence="medium"),
            _legacy_row(777, "①", 10),
        ])
        result = self.rebuild()
        rebuild = result["rebuild"]
        self.assertEqual(rebuild["preserved_rows_total"], 3)
        self.assertEqual(rebuild["preserved_total"], 2)
        self.assertEqual(rebuild["deduplicated_total"], 1)
        self.assertEqual(rebuild["preserved_by_confidence"],
                         {"high": 1, "medium": 1, "low": 0})
        self.assertEqual(result["merged_total"], 3)

    # rebuild_log 逐条校验；未知扩展字段保留
    def test_rebuild_log_entries_validated_and_extensions_kept(self):
        good = {
            "at": "2026-11-05T10:00:00+0800", "mode": "rebuild_invalid",
            "removed": [{
                "binding": {"marker_block_id": 8, "marker": "⑥",
                            "note_block_id": 13, "confidence": "medium",
                            "evidence": {"kind": "numbering", "detail": "旧记录"}},
                "invalid_reason": "marker_multi_target",
                "invalid_detail": "同 marker 多目标", "status": "pending",
                "superseded_by": None}],
            "pending_total": 1, "note": "历史扩展字段必须保留",
        }
        before = self.write_legacy([_legacy_row(777, "①", 10)], log=[good])
        self.rebuild()
        log = self.bindings_doc()["rebuild_log"]
        self.assertEqual(len(log), 2)
        self.assertEqual(log[0]["note"], "历史扩展字段必须保留")

        snapshots_before = len(self.snapshot_dirs())
        for garbage in ([{"garbage": True}], ["not-an-object"],
                        [{"removed": [{"binding": {}, "invalid_reason": "x",
                                       "status": "pending"}]}]):
            with self.subTest(log=garbage):
                before = self.write_legacy([_legacy_row(777, "①", 10)],
                                           log=garbage)
                result = self.call("footnote_bind", {
                    "dry_run": False, "rebuild_invalid": True,
                    "bindings": self.new_batch()})
                self.assertFalse(result["ok"])
                self.assertIn("rebuild_log", result["error"])
                self.assertEqual((self.work / BINDINGS_NAME).read_bytes(), before)
                self.assertEqual(len(self.snapshot_dirs()), snapshots_before)

    def snapshot_dirs(self):
        root = self.run / "backups"
        return sorted(path for path in root.glob("*") if path.is_dir()) \
            if root.is_dir() else []


class FootnoteAuditStructureKindTest(FootnoteToolsBase):
    """m6：audit 与 rebuild 用同一份结构判据（容器/首号/无号），
    且既有 marker_not_in_block / note_not_note_like 口径不被挪动。"""

    def setUp(self):
        super().setUp()
        _write_json(self.work / "popo_blocks.json", _rebuild_blocks() + [
            _block(18, "page_footnote", "① 注文丁", 6),
            _block(39, "text", "正文 $^{①}$", 2),
            _block(40, "page_footnote", "没有开头编号的注文", 2),
            _block(36, "text", "甲 $^{①}$", 2),
            _block(37, "text", "乙 $^{②}$", 2),
            _block(41, "page_footnote", "无号共享注", 2),
        ])
        self.ctx = BcaContext(self.work, run_dir=self.run)
        _write_json(self.work / BINDINGS_NAME, {
            "version": 1, "book": BOOK,
            "bindings": [
                _legacy_row(5, "①", 14),                      # 原串不在块
                _legacy_row(18, "①", 11),                     # 容器非法（原串在）
                _legacy_row(6, "④", 13),                      # 首号不符（⑤ vs ④）
                _legacy_row(7, "⑤", 15),                      # 非 page_footnote
                _legacy_row(39, "①", 40, confidence="medium"),  # 单 claimant 无号
                _legacy_row(36, "①", 41, confidence="medium"),  # 共享无号注
                _legacy_row(37, "②", 41, confidence="medium"),
            ],
            "unbound": [], "notes_unreferenced": []})

    def _kinds(self):
        audit = self.ok("footnote_audit", {})
        return audit["findings"], audit["counts"]["by_kind"]

    def test_container_and_number_mismatch_kinds(self):
        findings, by_kind = self._kinds()
        container = [item for item in findings
                     if item["kind"] == "binding_marker_container_invalid"]
        self.assertEqual(len(container), 1)
        self.assertEqual(container[0]["marker_block_id"], 18)
        self.assertIn("page_footnote", container[0]["detail"])
        # 既有口径不动：原串不在块只算一次（容器非法不重复计入）
        self.assertEqual(by_kind.get("binding_marker_not_in_block"), 1)
        mismatch = [item for item in findings
                    if item["kind"] == "binding_note_number_mismatch"]
        # audit 逐行全报（同一行可同时命中 marker 与 note），但目标行必须在
        self.assertGreaterEqual(len(mismatch), 1)
        self.assertIn({"marker_block_id": 6, "note_block_id": 13},
                      [{"marker_block_id": item["marker_block_id"],
                        "note_block_id": item["note_block_id"]}
                       for item in mismatch])
        # 非 page_footnote 目标：既有 note_not_note_like 保留，并新增 not_renderable
        self.assertEqual(by_kind.get("binding_note_not_note_like"), 1)
        self.assertEqual(by_kind.get("binding_note_not_renderable"), 1)

    def test_unnumbered_kind_only_for_single_claimant(self):
        findings, by_kind = self._kinds()
        unnumbered = [item for item in findings
                      if item["kind"] == "binding_note_unnumbered"]
        self.assertEqual(len(unnumbered), 1)
        self.assertEqual(unnumbered[0]["note_block_id"], 40)
        self.assertEqual(unnumbered[0]["note_page"], 2)
        self.assertNotIn(41, [item["note_block_id"] for item in unnumbered])
        self.assertEqual(by_kind.get("binding_note_unnumbered"), 1)


class CandidateSpanHintTest(FootnoteToolsBase):
    def _install(self, blocks):
        _write_json(self.work / "popo_blocks.json", blocks)
        self.ctx = BcaContext(self.work, run_dir=self.run)

    def _pair_blocks(self):
        return [
            _block(1, "text", "第一处末尾 $^{①}$", 83),
            _block(2, "text", "按照计划，投资占比 $16\\%$ 左右①，成为后续年份投资比重最高的时期。", 83),
            _block(10, "page_footnote", "① 起始页注文", 83),
            _block(3, "text", "下一页正文 $^{②}$", 84),
            _block(11, "page_footnote", "① 下一页注文", 84),
            _block(12, "page_footnote", "② 下一页另一注文", 84),
        ]

    def _span(self, marker_id=2):
        from bca.footnote_tools import _analyze, _marker_slots, _marker_span_next_page
        analysis = _analyze(self.ctx)
        slot = next(slot for slot in _marker_slots(analysis)
                    if slot["marker_block_id"] == marker_id)
        return _marker_span_next_page(analysis, slot)

    def test_duplicate_marker_in_span_offers_next_page_as_medium_only(self):
        self._install(self._pair_blocks())
        result = self.ok("footnote_candidates", {
            "marker_block_ids": [1, 2], "max_candidates": 20})
        first, second = result["markers"]
        self.assertEqual([item["note_block_id"] for item in first["candidates"]], [10])
        self.assertEqual([item["note_block_id"] for item in second["candidates"]],
                         [10, 11])
        self.assertTrue(all(item["confidence"] == "medium"
                            for item in second["candidates"]))
        hint = second["candidates"][1]
        self.assertIn("块起始页", hint["evidence"][0]["detail"])
        self.assertIn("页图核对", hint["evidence"][0]["detail"])

    def test_span_requires_one_occurrence_and_adjacent_next_body_page(self):
        self._install(self._pair_blocks())
        self.assertEqual(self._span(2), 84)
        self.assertIsNone(self._span(1))
        blocks = self._pair_blocks()
        blocks[1]["content"] = "同串①出现两次①"
        self._install(blocks)
        self.assertIsNone(self._span(2))
        blocks = self._pair_blocks()
        blocks[3]["page"] = 85
        self._install(blocks)
        self.assertIsNone(self._span(2))

    def test_unique_marker_keeps_original_high_without_span_candidate(self):
        self._install([
            _block(1, "text", "唯一 marker $^{①}$", 83),
            _block(10, "page_footnote", "① 起始页注文", 83),
            _block(3, "text", "下一页正文", 84),
            _block(11, "page_footnote", "① 下一页注文", 84),
        ])
        result = self.ok("footnote_candidates", {"marker_block_ids": [1]})
        self.assertEqual([item["note_block_id"] for item in
                          result["markers"][0]["candidates"]], [10])
        self.assertEqual(result["markers"][0]["candidates"][0]["confidence"], "high")


class CaptionMarkerTest(FootnoteToolsBase):
    def test_caption_can_be_candidate_and_dry_run_binding(self):
        for caption_type in ("image_caption", "table_caption"):
            with self.subTest(caption_type=caption_type):
                _write_json(self.work / "popo_blocks.json", [
                    _block(1, caption_type, "图3-11 数据①", 1),
                    _block(2, "page_footnote", "① 图注来源", 1),
                ])
                self.ctx = BcaContext(self.work, run_dir=self.run)
                result = self.ok("footnote_candidates", {"marker_block_ids": [1]})
                self.assertEqual([item["note_block_id"] for item in
                                  result["markers"][0]["candidates"]], [2])
                binding = {
                    "marker_block_id": 1, "marker": "①", "note_block_id": 2,
                    "confidence": "medium",
                    "evidence": {"kind": "same_page", "detail": "图题与注文同页"},
                }
                written = self.ok("footnote_bind", {
                    "bindings": [binding], "dry_run": True})
                self.assertTrue(written["dry_run"])
                self.assertEqual(written["merged_total"], 1)
                self.assertFalse((self.work / BINDINGS_NAME).exists())


class NestedFootnoteAuditTest(FootnoteToolsBase):
    @staticmethod
    def _visual(block_id, block_type, source_id, page=1):
        return {"id": block_id, "type": block_type, "source_id": source_id,
                "source_label": block_type, "content": None if block_type == "image" else "<table/>",
                "bbox": [0, 0, 1, 1], "page": page, "contd": -1,
                "level": -1, "image": -1}

    def _write_source(self, records):
        _write_json(self.work / "paddleocr" / (BOOK + "_content_list.json"), records)
        self.ctx.invalidate()

    def _write_visuals(self, blocks):
        _write_json(self.work / "popo_blocks.json", blocks)
        self.ctx.invalidate()

    def _nested(self, result):
        self.assertTrue(result["ok"], result.get("error"))
        return [finding for finding in result["findings"]
                if finding["kind"] == "nested_note_unmapped"]

    def test_missing_nested_preserves_original_indices_and_types(self):
        self._write_visuals([
            self._visual(1, "image", "fnbook:0"),
            self._visual(2, "table", "fnbook:1", page=2),
        ])
        self._write_source([
            {"type": "image", "page_idx": 0, "image_footnote": ["", "瓦文"]},
            {"type": "table", "page_idx": 1, "table_body": "<table/>",
             "table_footnote": ["数据来源"]},
        ])
        result = self.ok("footnote_audit", {})
        findings = self._nested(result)
        self.assertEqual(result["counts"].get("nested_unmapped_total"), 2)
        self.assertEqual([row["source_id"] for row in findings],
                         ["fnbook:0.fn1", "fnbook:1.fn0"])
        self.assertEqual([row["note_type"] for row in findings],
                         ["image_footnote", "table_footnote"])
        self.assertEqual([row["parent_block_id"] for row in findings], [1, 2])
        self.assertEqual([row["page"] for row in findings], [1, 2])
        self.assertEqual({row["reason"] for row in findings}, {"missing_binding"})

    def test_exact_mapping_and_wrong_parent_are_distinguished(self):
        self._write_visuals([
            self._visual(1, "image", "fnbook:0"),
            self._visual(2, "table", "fnbook:1", page=2),
            dict(self._visual(3, "image_footnote", "fnbook:0.fn0"), image=1,
                 content="甲"),
            dict(self._visual(4, "image_footnote", "fnbook:0.fn1"), image=2,
                 content="乙"),
            dict(self._visual(5, "table_footnote", "fnbook:1.fn0"), image=2,
                 content="数据来源"),
        ])
        self._write_source([
            {"type": "image", "page_idx": 0, "image_footnote": ["甲", "乙"]},
            {"type": "table", "page_idx": 1, "table_body": "<table/>",
             "table_footnote": ["数据来源"]},
        ])
        result = self.ok("footnote_audit", {})
        findings = self._nested(result)
        self.assertEqual(result["counts"].get("nested_unmapped_total"), 1)
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["source_id"], "fnbook:0.fn1")
        self.assertEqual(findings[0]["reason"], "wrong_parent")
        self.assertEqual(findings[0]["parent_block_id"], 1)

    def test_invalid_parents_duplicates_and_empty_values_fail_closed(self):
        self._write_visuals([
            self._visual(1, "image", "fnbook:0"),
            self._visual(2, "image", "fnbook:2"),
            self._visual(3, "image", "fnbook:3"),
            self._visual(4, "image", "fnbook:3"),
            self._visual(5, "image", "fnbook:4"),
            self._visual(6, "image", "fnbook:5"),
        ])
        self._write_source([
            {"type": "image", "page_idx": 0, "image_footnote": ["相同", "相同"]},
            {"type": "image", "page_idx": 1, "image_footnote": ["无父块"]},
            {"type": "text", "page_idx": 2, "text": "正文", "image_footnote": ["错源类型"]},
            {"type": "image", "page_idx": 3, "image_footnote": ["重复父块"]},
            {"type": "image", "page_idx": 4, "image_footnote": [42]},
            {"type": "image", "page_idx": 5, "image_footnote": [None, "", "  "]},
        ])
        result = self.ok("footnote_audit", {})
        findings = self._nested(result)
        self.assertEqual(result["counts"].get("nested_unmapped_total"), 6)
        self.assertEqual([row["reason"] for row in findings], [
            "ambiguous_content", "ambiguous_content", "missing_parent",
            "parent_type_mismatch", "ambiguous_parent", "invalid_value",
        ])
        self.assertEqual([row["source_id"] for row in findings], [
            "fnbook:0.fn0", "fnbook:0.fn1", "fnbook:1.fn0",
            "fnbook:2.fn0", "fnbook:3.fn0", "fnbook:4.fn0",
        ])
        self.assertEqual([row["parent_block_id"] for row in findings],
                         [1, 1, None, 2, None, 5])

    def test_wrong_nested_block_type_is_not_a_mapping(self):
        self._write_visuals([
            self._visual(1, "image", "fnbook:0"),
            dict(self._visual(2, "table_footnote", "fnbook:0.fn0"), image=1,
                 content="甲"),
        ])
        self._write_source([
            {"type": "image", "page_idx": 0, "image_footnote": ["甲"]},
        ])
        result = self.ok("footnote_audit", {})
        findings = self._nested(result)
        self.assertEqual(result["counts"].get("nested_unmapped_total"), 1)
        self.assertEqual(findings[0]["reason"], "wrong_type")
        self.assertEqual(findings[0]["note_type"], "image_footnote")
        self.assertEqual(findings[0]["parent_block_id"], 1)

    def test_non_list_nested_field_is_invalid_not_silent(self):
        self._write_visuals([self._visual(1, "image", "fnbook:0")])
        self._write_source([
            {"type": "image", "page_idx": 0, "image_footnote": "甲"},
        ])
        result = self.ok("footnote_audit", {})
        findings = self._nested(result)
        self.assertEqual(result["counts"].get("nested_unmapped_total"), 1)
        self.assertEqual(findings[0]["reason"], "invalid_value")
        self.assertEqual(findings[0]["source_id"], "fnbook:0")
        self.assertEqual(findings[0]["parent_block_id"], 1)

    def test_stage1_unavailable_does_not_report_zero(self):
        (self.work / "paddleocr" / (BOOK + "_content_list.json")).unlink()
        self.ctx.invalidate()
        result = self.call("footnote_audit", {})
        self.assertFalse(result["ok"])
        self.assertIn("Stage1", result["error"])

    def test_nested_count_is_full_before_finding_cap(self):
        self._write_visuals([self._visual(1, "image", "fnbook:0")])
        self._write_source([
            {"type": "image", "page_idx": 0, "image_footnote": ["甲", "乙"]},
        ])
        result = self.ok("footnote_audit", {"max_findings": 1})
        self.assertEqual(result["counts"].get("nested_unmapped_total"), 2)
        self.assertTrue(result["truncated"])
        self.assertEqual(len(result["findings"]), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
