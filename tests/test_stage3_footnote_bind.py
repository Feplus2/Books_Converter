# -*- coding: utf-8 -*-
"""脚注 binding 渲染消费测试（task-13）：无 binding 旧行为逐字节不变 + 有
binding 的 noteref/回链/md [^id]/悬空防御/跨文件抑制。

口径见 docs/BCA-脚注映射-挂账.md §8。运行：
    .venv/Scripts/python.exe tests/test_stage3_footnote_bind.py
"""
import json
import re
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import stage3_epub as s3          # noqa: E402
import stage3_export as ex        # noqa: E402


def _write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def _bindings_file(wd: Path, bindings, **extra) -> Path:
    payload = {"version": 1, "bindings": bindings,
               "unbound": extra.get("unbound", []),
               "notes_unreferenced": extra.get("notes_unreferenced", [])}
    _write(wd / "footnote_bindings.json", payload)
    return wd / "footnote_bindings.json"


def _binding(block_id, note_id, marker, page=1, kind="same_page"):
    return {"marker_block_id": block_id, "page": page, "marker": marker,
            "note_block_id": note_id, "confidence": "high",
            "evidence": {"kind": kind, "detail": "test"}}


def _render(blocks, bindings=None, **kwargs):
    return s3._render_popo_body(blocks, [], 1, 9, False, "fallback",
                                toc_entries=[], translations=None,
                                footnote_bindings=bindings, **kwargs)


def _html(units):
    return "\n".join(p for u in units for p in u.get("parts", []))


def _noterefs(html):
    return re.findall(
        r'<a epub:type="noteref" id="(fnref_\d+)" href="#(fn_\d+)">(.*?)</a>',
        html)


def _note_items(html):
    return re.findall(r'<p class="footnote" id="(fn_\d+)">(.*?)</p>', html)


# 合成夹具：章标题 + 正文标记 + 同页脚注
_GOLDEN_BLOCKS = [
    {"id": 1, "type": "title", "content": "第一章 测试", "level": 2, "page": 1},
    {"id": 2, "type": "text", "content": "正文一段，带标记①。",
     "level": -1, "contd": -1, "page": 1},
    {"id": 3, "type": "page_footnote", "content": "① 注文甲。",
     "level": -1, "contd": -1, "page": 1},
    {"id": 4, "type": "text", "content": "正文第二段。",
     "level": -1, "contd": -1, "page": 1},
]
_GOLDEN_PARTS = [
    '<p>正文一段，带标记<a epub:type="noteref" id="fnref_1" href="#fn_1">①</a>。</p>',
    "<p>正文第二段。</p>",
    '<aside class="footnotes"><hr/><p class="footnote" id="fn_1">'
    '<a href="#fnref_1">①</a> 注文甲。</p></aside>',
]


class TestLoadBindings(unittest.TestCase):
    def test_missing_file_returns_none(self):
        with tempfile.TemporaryDirectory() as td:
            self.assertIsNone(s3.load_footnote_bindings(td))

    def test_bad_json_returns_none(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "footnote_bindings.json"
            p.write_text("{not json", encoding="utf-8")
            self.assertIsNone(s3.load_footnote_bindings(td))

    def test_bad_shape_returns_none(self):
        with tempfile.TemporaryDirectory() as td:
            _write(Path(td) / "footnote_bindings.json", {"version": 1})
            self.assertIsNone(s3.load_footnote_bindings(td))
            _write(Path(td) / "footnote_bindings.json", ["x"])
            self.assertIsNone(s3.load_footnote_bindings(td))

    def test_normalize_and_index(self):
        with tempfile.TemporaryDirectory() as td:
            _bindings_file(Path(td), [
                _binding(7, 8, "$^{①}$"),
                _binding(7, 8, "$^{①}$"),     # 完全重复 → 去重
                _binding(7, 9, "②"),           # 同块不同 marker → 保留
                _binding("bad", 8, "①"),       # 非法 id → 跳过
                _binding(7, 8, ""),            # 空 marker → 跳过
            ])
            data = s3.load_footnote_bindings(td)
            self.assertIsNotNone(data)
            self.assertEqual(len(data["bindings"]), 2)
            self.assertEqual(data["note_ids"], [8, 9])
            self.assertEqual(len(data["by_block"][7]), 2)
            self.assertEqual(data["bindings"][0]["marker_core"], "①")

    def test_same_block_marker_conflict_dropped(self):
        """同块同 marker 指向不同注文 = 歧义 → 整组不动作（不猜）。"""
        with tempfile.TemporaryDirectory() as td:
            _bindings_file(Path(td), [
                _binding(7, 8, "①"),
                _binding(7, 9, "①"),
            ])
            data = s3.load_footnote_bindings(td)
            self.assertEqual(data["bindings"], [])
            self.assertIsNone(s3._prepare_footnote_bindings(
                data, [{"id": 7, "type": "text", "content": "x①", "page": 1},
                       {"id": 8, "type": "page_footnote", "content": "① a", "page": 1},
                       {"id": 9, "type": "page_footnote", "content": "① b", "page": 1}]))


class TestNoBindingUnchanged(unittest.TestCase):
    """无 binding 文件 = 旧行为逐字节不变（golden 冻结）。"""

    def test_render_popo_body_golden(self):
        units = _render([dict(b) for b in _GOLDEN_BLOCKS])
        self.assertEqual(len(units), 1)
        self.assertEqual(units[0]["parts"], _GOLDEN_PARTS)
        self.assertNotIn("title_html", units[0])
        self.assertNotIn("title_noteref_ids", units[0])

    def test_none_binding_state_identical(self):
        a = _render([dict(b) for b in _GOLDEN_BLOCKS])
        b = _render([dict(b) for b in _GOLDEN_BLOCKS], binding_state=None)
        self.assertEqual(a[0]["parts"], b[0]["parts"])

    def test_render_pages_html_golden(self):
        pages = {1: [
            {"type": "text", "text": "前页文字①。", "page_idx": 0,
             "bbox": [0, 0, 100, 100]},
            {"type": "page_footnote", "text": "① 注文乙。", "page_idx": 0,
             "bbox": [0, 200, 100, 300]},
        ]}
        html = s3._render_pages_html(1, 1, pages, "", set(), False)
        self.assertEqual(
            html,
            '<p>前页文字①。</p>\n<aside class="footnotes"><hr/>'
            '<p class="footnote"><sup>①</sup> 注文乙。</p></aside>')

    def test_md_tex_golden_without_binding(self):
        unit = {"kind": "chapter", "title": "第一章 测试",
                "title_display": "第一章 测试",
                "parts": ['<p>正文<a epub:type="noteref" id="fnref_1" '
                          'href="#fn_1">①</a>。</p>',
                          '<aside class="footnotes"><hr/>'
                          '<p class="footnote" id="fn_1">'
                          '<a href="#fnref_1">①</a> 注文甲。</p></aside>'],
                "subs": []}
        md = ex.render_unit_md(unit)
        self.assertIn("正文[^1]。", md)
        self.assertIn("[^1]: 注文甲。", md)
        tex = ex.render_unit_tex(unit)
        self.assertIn(r"\footnote{注文甲。}", tex)


class TestSamePageBinding(unittest.TestCase):
    def _state(self, blocks, binding, **kwargs):
        with tempfile.TemporaryDirectory() as td:
            _bindings_file(Path(td), binding if isinstance(binding, list) else [binding])
            norm = s3.load_footnote_bindings(td)
        return s3._prepare_footnote_bindings(norm, blocks, None, **kwargs)

    def test_noteref_target_and_backlink(self):
        blocks = [dict(b) for b in _GOLDEN_BLOCKS]
        state = self._state(blocks, _binding(2, 3, "①"))
        self.assertIsNotNone(state)
        units = _render(blocks, binding_state=state)
        html = _html(units)
        refs = _noterefs(html)
        self.assertEqual(len(refs), 1)
        ref_id, target, label = refs[0]
        self.assertEqual(ref_id, "fnref_2")     # 注文 id 占 1，链接 id 占 2
        self.assertEqual(target, "fn_1")
        self.assertIn('id="fn_1"', html)
        self.assertIn(f'href="#{ref_id}"', html)   # 回链存在
        self.assertEqual(html.count("注文甲。"), 1)
        # 旧规则不得二次包裹（无嵌套 <a>）
        self.assertNotIn("<a epub:type=\"noteref\" id=\"fnref_2\" href=\"#fn_1\"><a",
                         html)

    def test_spaced_numeric_sup_not_linked_without_normalized_input(self):
        blocks = [
            {"id": 1, "type": "title", "content": "第一章 测试", "level": 2, "page": 1},
            {"id": 2, "type": "text", "content": "极限存在 $ ^{1} $，但有限。", "page": 1},
            {"id": 3, "type": "page_footnote", "content": "1. 这里指有限极限。", "page": 1},
        ]
        state = self._state(blocks, _binding(2, 3, "1"))
        units = _render(blocks, binding_state=state)
        html = _html(units)
        self.assertEqual(_noterefs(html), [])
        self.assertNotIn("fnref_", html)
        self.assertEqual(html.count("这里指有限极限。"), 1)

    def test_unbound_marker_still_claimed_by_old_rule(self):
        """binding 只消费绑定的 marker；同页未绑定的另一 marker 仍走旧规则。"""
        blocks = [
            {"id": 1, "type": "title", "content": "章", "level": 2, "page": 1},
            {"id": 2, "type": "text", "content": "甲① 乙②。", "page": 1},
            {"id": 3, "type": "page_footnote", "content": "① 注甲。", "page": 1},
            {"id": 4, "type": "page_footnote", "content": "② 注乙。", "page": 1},
        ]
        state = self._state(blocks, _binding(2, 4, "②"))
        units = _render(blocks, binding_state=state)
        html = _html(units)
        self.assertEqual(len(_noterefs(html)), 2)
        self.assertIn("注甲。", html)
        self.assertIn("注乙。", html)

    def test_wrong_marker_text_not_claimed(self):
        """marker 在块文本里定位不到 → 预校验拒绝，注文回旧规则（不搬不链）。"""
        blocks = [dict(b) for b in _GOLDEN_BLOCKS]
        state = self._state(blocks, _binding(2, 3, "②"))  # 块里只有 ①
        self.assertIsNone(state)
        units = _render(blocks, binding_state=state)
        html = _html(units)
        # 旧规则照旧锚定同页 ①（1 条链接 + 1 条注文，内容不丢）
        self.assertEqual(len(re.findall(r'id="fn_', html)), 1)


class TestCrossPageAndMulti(unittest.TestCase):
    def test_chapter_end_cross_page(self):
        blocks = [
            {"id": 1, "type": "title", "content": "章", "level": 2, "page": 1},
            {"id": 2, "type": "text", "content": "正文含注①。", "page": 1},
            {"id": 3, "type": "text", "content": "正文第二页。", "page": 2},
            {"id": 4, "type": "page_footnote", "content": "① 章末注文。", "page": 2},
        ]
        with tempfile.TemporaryDirectory() as td:
            _bindings_file(Path(td), [_binding(2, 4, "①", kind="numbering")])
            norm = s3.load_footnote_bindings(td)
        state = s3._prepare_footnote_bindings(norm, blocks, None)
        html = _html(_render(blocks, binding_state=state))
        refs = _noterefs(html)
        self.assertEqual(len(refs), 1)
        self.assertIn('href="#fn_1"', html)
        self.assertEqual(html.count("章末注文。"), 1)
        # 注文渲染在 marker 所在单元的 aside 内（章末尾注原地不重复）
        self.assertEqual(html.count('<aside class="footnotes">'), 1)

    def test_deferred_note_contd_does_not_collect_continuation(self):
        blocks = [
            {"id": 0, "type": "title", "content": "第一章 测试", "level": 2, "page": 1},
            {"id": 1, "type": "text", "content": "正文带标记①。", "page": 1},
            {"id": 2, "type": "page_footnote", "content": "① Psychanalyse et", "page": 1, "contd": 3},
            {"id": 3, "type": "text", "content": "transversalité, note continued.", "page": 2},
        ]
        self.assertEqual(set(s3._footnote_contd_continuations(blocks)), {2})
        with tempfile.TemporaryDirectory() as td:
            _bindings_file(Path(td), [_binding(1, 2, "①", kind="numbering")])
            norm = s3.load_footnote_bindings(td)
        state = s3._prepare_footnote_bindings(norm, blocks, None)
        self.assertIsNotNone(state)
        self.assertEqual(s3._footnote_contd_continuations(
            blocks, state["deferred_note_ids"]), {})
        units = _render(blocks, binding_state=state)
        html = _html(units)
        self.assertEqual(len(_noterefs(html)), 1)
        items = _note_items(html)
        self.assertEqual(len(items), 1)
        self.assertIn("Psychanalyse et", items[0][1])
        self.assertNotIn("transversalité", items[0][1])
        self.assertEqual(html.count("Psychanalyse et"), 1)
        self.assertEqual(html.count("transversalité"), 1)
        self.assertEqual(state["pending"], set())
        md = ex.render_unit_md(units[0])
        self.assertEqual(re.findall(r"(?m)^\[\^\d+\]: (.*)$", md), ["Psychanalyse et"])
        self.assertEqual(md.count("transversalité"), 1)
        tex = ex.render_unit_tex(units[0])
        self.assertIn(r"\footnote{Psychanalyse et}", tex)
        self.assertNotIn(r"\footnote{Psychanalyse et transversalité", tex)
        self.assertEqual(tex.count("transversalité"), 1)

    def test_multi_marker_same_note(self):
        blocks = [
            {"id": 1, "type": "title", "content": "章", "level": 2, "page": 1},
            {"id": 2, "type": "text", "content": "甲处①。", "page": 1},
            {"id": 3, "type": "text", "content": "乙处①。", "page": 2},
            {"id": 4, "type": "page_footnote", "content": "① 同名注文。", "page": 2},
        ]
        with tempfile.TemporaryDirectory() as td:
            _bindings_file(Path(td), [_binding(2, 4, "①"), _binding(3, 4, "①")])
            norm = s3.load_footnote_bindings(td)
        state = s3._prepare_footnote_bindings(norm, blocks, None)
        units = _render(blocks, binding_state=state)
        html = _html(units)
        refs = _noterefs(html)
        self.assertEqual(len(refs), 2)
        self.assertNotEqual(refs[0][0], refs[1][0])   # 两个唯一 noteref id
        self.assertEqual(len({t for _r, t, _l in refs}), 1)  # 同一目标
        items = _note_items(html)
        self.assertEqual(len(items), 1)               # 注文只渲染一次
        fn_id, item = items[0]
        self.assertEqual(len(re.findall(r'href="#fnref_\d+"', item)), 2)  # 双回链
        for _r, target, _l in refs:
            self.assertEqual(target, fn_id)           # 链接目标 = 唯一注文 id
        self.assertEqual(html.count("同名注文。"), 1)

    def test_cross_range_note_deferred_and_rendered_once(self):
        """marker 在前页、注文在正文：注文在 marker 文件渲染一次，正文侧抑制。"""
        popo_blocks = [
            {"id": 10, "type": "text", "content": "前页标记①。", "page": 1},
            {"id": 11, "type": "page_footnote", "content": "① 跨区注文。", "page": 2},
            {"id": 12, "type": "text", "content": "正文没有标记。", "page": 2},
        ]
        with tempfile.TemporaryDirectory() as td:
            _bindings_file(Path(td), [_binding(10, 11, "①", kind="endnote")])
            norm = s3.load_footnote_bindings(td)
        ranges = [(1, 1), (2, 2)]
        state = s3._prepare_footnote_bindings(
            norm, popo_blocks, None,
            renderable_block_ids={10, 11, 12}, page_ranges=ranges)
        self.assertIsNotNone(state)
        pages = {1: [{"type": "text", "text": "前页标记①。",
                      "page_idx": 0, "bbox": [0, 0, 100, 100],
                      "_popo_id": 10}]}
        front = s3._render_pages_html(1, 1, pages, "", set(), False, None,
                                      True, "", state)
        self.assertEqual(len(_noterefs(front)), 1)
        self.assertEqual(front.count("跨区注文。"), 1)
        body_units = s3._render_popo_body(
            popo_blocks, [], 2, 2, False, "fallback", toc_entries=[],
            translations=None, binding_state=state)
        body = _html(body_units)
        self.assertNotIn("跨区注文。", body)     # 正文侧抑制，不重复
        self.assertEqual(front.count("跨区注文。") + body.count("跨区注文。"), 1)


class TestTitleMarker(unittest.TestCase):
    def test_title_noteref_epub_and_md(self):
        blocks = [
            {"id": 1, "type": "title", "content": "第一章 $^{①}$ 测试",
             "level": 2, "page": 1},
            {"id": 2, "type": "text", "content": "正文。", "page": 1},
            {"id": 3, "type": "page_footnote", "content": "① 题注。", "page": 1},
        ]
        with tempfile.TemporaryDirectory() as td:
            _bindings_file(Path(td), [_binding(1, 3, "①")])
            norm = s3.load_footnote_bindings(td)
        state = s3._prepare_footnote_bindings(norm, blocks, None)
        units = _render(blocks, binding_state=state)
        unit = units[0]
        self.assertIn("noteref", unit["title_html"])
        self.assertEqual(len(unit["title_noteref_ids"]), 1)
        fn_id = unit["title_noteref_ids"][0]
        self.assertIn(f'href="#fn_{fn_id}"', unit["title_html"])
        # 正文标题渲染含链接（_emit_popo_body 消费 title_html）
        self.assertIn("noteref", s3._unit_heading_html(unit))
        # md：标题行补 [^id]，定义随章末 aside 发一次
        md = ex.render_unit_md(unit)
        self.assertIn(f"[^{fn_id}]", md)
        self.assertIn(f"[^{fn_id}]: 题注。", md)
        # TeX：标题不进 \footnote（自动编号语义不变），注文进章末列表
        tex = ex.render_unit_tex(unit)
        self.assertNotIn(r"\footnote", tex.splitlines()[0])
        self.assertIn(r"\paragraph{注释}", tex)

    def test_subheading_title_marker(self):
        blocks = [
            {"id": 1, "type": "title", "content": "第一章", "level": 2, "page": 1},
            {"id": 2, "type": "title", "content": "第一节 $^{①}$",
             "level": 3, "page": 1},
            {"id": 3, "type": "text", "content": "正文。", "page": 1},
            {"id": 4, "type": "page_footnote", "content": "① 题注。", "page": 1},
        ]
        with tempfile.TemporaryDirectory() as td:
            _bindings_file(Path(td), [_binding(2, 4, "①")])
            norm = s3.load_footnote_bindings(td)
        state = s3._prepare_footnote_bindings(norm, blocks, None)
        html = _html(_render(blocks, binding_state=state))
        self.assertIn('<h3 id="h2">', html)
        self.assertIn("noteref", html)
        self.assertEqual(html.count("题注。"), 1)


class TestDanglingDefense(unittest.TestCase):
    def _assert_old_behavior(self, bindings):
        blocks = [dict(b) for b in _GOLDEN_BLOCKS]
        with tempfile.TemporaryDirectory() as td:
            _bindings_file(Path(td), bindings)
            norm = s3.load_footnote_bindings(td)
        state = s3._prepare_footnote_bindings(norm, blocks, None)
        self.assertIsNone(state)      # 无有效条目 = 旧行为
        units = _render(blocks, binding_state=state)
        self.assertEqual(units[0]["parts"], _GOLDEN_PARTS)

    def test_missing_note_block(self):
        self._assert_old_behavior([_binding(2, 999, "①")])

    def test_missing_marker_block(self):
        self._assert_old_behavior([_binding(999, 3, "①")])

    def test_non_footnote_target_ignored(self):
        # 注文目标是 text 块：本轮只认 page_footnote，失败方向=旧行为
        blocks = [dict(b) for b in _GOLDEN_BLOCKS]
        blocks.append({"id": 9, "type": "text", "content": "① 不是注文块", "page": 1})
        with tempfile.TemporaryDirectory() as td:
            _bindings_file(Path(td), [_binding(2, 9, "①")])
            norm = s3.load_footnote_bindings(td)
        self.assertIsNone(s3._prepare_footnote_bindings(norm, blocks, None))

    def test_page_out_of_render_range(self):
        blocks = [dict(b) for b in _GOLDEN_BLOCKS]
        with tempfile.TemporaryDirectory() as td:
            _bindings_file(Path(td), [_binding(2, 3, "①")])
            norm = s3.load_footnote_bindings(td)
        self.assertIsNone(s3._prepare_footnote_bindings(
            norm, blocks, None, page_ranges=[(5, 9)]))


class TestPagesHtmlBinding(unittest.TestCase):
    def test_front_page_binding_link_integrity(self):
        popo_blocks = [
            {"id": 10, "type": "text", "content": "前页标记①。", "page": 1},
            {"id": 11, "type": "page_footnote", "content": "① 前页注文。", "page": 1},
        ]
        with tempfile.TemporaryDirectory() as td:
            _bindings_file(Path(td), [_binding(10, 11, "①")])
            norm = s3.load_footnote_bindings(td)
        state = s3._prepare_footnote_bindings(
            norm, popo_blocks, None, renderable_block_ids={10, 11},
            page_ranges=[(1, 1)])
        pages = {1: [
            {"type": "text", "text": "前页标记①。", "page_idx": 0,
             "bbox": [0, 0, 100, 100], "_popo_id": 10},
            {"type": "page_footnote", "text": "① 前页注文。", "page_idx": 0,
             "bbox": [0, 200, 100, 300], "_popo_id": 11},
        ]}
        html = s3._render_pages_html(1, 1, pages, "", set(), False, None,
                                     True, "", state)
        refs = _noterefs(html)
        self.assertEqual(len(refs), 1)
        ref_id, target, _label = refs[0]
        self.assertIn(f'id="{target}"', html)
        self.assertIn(f'href="#{ref_id}"', html)
        self.assertEqual(html.count("前页注文。"), 1)
        self.assertEqual(html.count('<p class="footnote"'), 1)

    def test_annotate_popo_ids_by_bbox(self):
        pages = {1: [{"type": "text", "text": "x", "bbox": [0, 0, 0.5, 0.2]},
                     {"type": "page_footnote", "text": "① y",
                      "bbox": [0, 0.9, 0.5, 1.0]}]}
        popo = [{"id": 5, "type": "text", "content": "x",
                 "page": 1, "bbox": [0, 0, 500, 200]},
                {"id": 6, "type": "page_footnote", "content": "① y",
                 "page": 1, "bbox": [0, 900, 500, 1000]}]
        structure = {"front_matter": [{"page_start": 1, "page_end": 1,
                                       "keep": True}],
                     "back_matter": []}
        n = s3._annotate_popo_ids(pages, popo, structure)
        self.assertGreaterEqual(n, 2)
        self.assertEqual(pages[1][0]["_popo_id"], 5)
        self.assertEqual(pages[1][1]["_popo_id"], 6)


class TestSyntheticWorkdirEndToEnd(unittest.TestCase):
    """最小合成 workdir：EPUB 链接图 + md [^id] 定义/引用。"""

    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.wd = Path(self._td.name)
        popo = [
            {"id": 1, "type": "title", "content": "第一章 测试",
             "level": 2, "page": 1},
            {"id": 2, "type": "text", "content": "正文标记①。", "page": 1},
            {"id": 3, "type": "page_footnote", "content": "① 注文甲。", "page": 1},
            {"id": 4, "type": "text", "content": "第二页正文。", "page": 2},
        ]
        _write(self.wd / "popo_blocks.json", popo)
        structure = {
            "engine": "popo", "popo_blocks_file": "popo_blocks.json",
            "metadata": {"title": "测试书", "language": "zh"},
            "front_matter": [], "back_matter": [], "body": [],
            "toc_entries": [{"text": "第一章", "level": 2, "page": 1}],
            "noise_ranges": [],
        }
        _write(self.wd / "structure.json", structure)
        content_list = [
            {"type": "text", "text": "正文标记①。", "page_idx": 0},
            {"type": "page_footnote", "text": "① 注文甲。", "page_idx": 0},
            {"type": "text", "text": "第二页正文。", "page_idx": 1},
        ]
        _write(self.wd / "paddleocr" / "content_list.json", content_list)
        (self.wd / "paddleocr" / "images").mkdir(parents=True, exist_ok=True)
        self.structure = structure
        self.content_list = content_list

    def tearDown(self):
        self._td.cleanup()

    def test_epub_links_resolve(self):
        _bindings_file(self.wd, [_binding(2, 3, "①")])
        epub = s3.generate_epub(
            "测试书", {"content_list": self.content_list, "images_dir": ""},
            self.structure, str(self.wd), pdf_path="", stem="测试书")
        with zipfile.ZipFile(epub) as z:
            names = [n for n in z.namelist() if n.endswith(".xhtml")]
            self.assertTrue(names)
            noteref = note_ids = 0
            for name in names:
                from bs4 import BeautifulSoup
                soup = BeautifulSoup(z.read(name).decode("utf-8", "replace"),
                                     "html.parser")
                ids = {t.get("id") for t in soup.find_all(attrs={"id": True})}
                for a in soup.find_all("a"):
                    href = a.get("href") or ""
                    if "noteref" in (a.get("epub:type") or ""):
                        noteref += 1
                        self.assertIn(href.removeprefix("#"), ids)  # 不悬空
                    elif href.startswith("#fnref_"):
                        self.assertIn(href[1:], ids)
                note_ids += len(soup.find_all(
                    "p", class_="footnote",
                    attrs={"id": re.compile(r"^fn_")}))
        self.assertEqual(noteref, 1)
        self.assertEqual(note_ids, 1)

    def test_build_units_md_refs_and_defs(self):
        _bindings_file(self.wd, [_binding(2, 3, "①")])
        units = ex.build_units(self.wd, use_translations=False)
        md = "\n".join(ex.render_unit_md(u) for u in units)
        refs = re.findall(r"\[\^([^\]]+)\](?!:)", md)
        defs = re.findall(r"^\[\^([^\]]+)\]:", md, re.M)
        self.assertEqual(len(refs), 1)
        self.assertEqual(len(defs), 1)
        self.assertEqual(refs[0], defs[0])
        self.assertIn("注文甲。", md)

    def test_build_units_without_binding_golden(self):
        """无 footnote_bindings.json：build_units md 与旧 golden 逐字节一致。"""
        units = ex.build_units(self.wd, use_translations=False)
        md = ex.render_unit_md(units[0])
        self.assertIn("## 第一章 测试", md)
        self.assertIn("正文标记[^1]。", md)
        self.assertIn("[^1]: 注文甲。", md)


class TestExamFootnoteLinkAudit(unittest.TestCase):
    """exam.footnote_link_audit（可选审计件）：覆盖率/悬空/未引用；失败方向=少报。"""

    def _workdir(self, td: Path) -> Path:
        wd = td / "book"
        wd.mkdir(parents=True)
        popo = [
            {"id": 1, "type": "title", "content": "第一章 测试",
             "level": 2, "page": 1},
            {"id": 2, "type": "text", "content": "正文标记①。", "page": 1},
            {"id": 3, "type": "page_footnote", "content": "① 注文甲。", "page": 1},
        ]
        _write(wd / "popo_blocks.json", popo)
        _write(wd / "structure.json", {
            "engine": "popo", "popo_blocks_file": "popo_blocks.json",
            "metadata": {"title": "测试书", "language": "zh"},
            "front_matter": [], "back_matter": [], "body": [],
            "toc_entries": [{"text": "第一章", "level": 2, "page": 1}],
            "noise_ranges": []})
        content_list = [
            {"type": "text", "text": "正文标记①。", "page_idx": 0},
            {"type": "page_footnote", "text": "① 注文甲。", "page_idx": 0},
        ]
        _write(wd / "paddleocr" / "content_list.json", content_list)
        (wd / "paddleocr" / "images").mkdir(parents=True, exist_ok=True)
        return wd

    def _render_products(self, wd: Path):
        structure = json.loads((wd / "structure.json").read_text(
            encoding="utf-8"))
        content_list = json.loads(
            (wd / "paddleocr" / "content_list.json").read_text(
                encoding="utf-8"))
        s3.generate_epub(
            "测试书", {"content_list": content_list, "images_dir": ""},
            structure, str(wd), pdf_path="", stem="测试书")
        ex.export_book(str(wd), {"md"}, export_lang="orig", trans_lang="zh")

    def test_pass_with_clean_binding(self):
        from exam.footnote_link_audit import audit_workdir
        with tempfile.TemporaryDirectory() as td:
            wd = self._workdir(Path(td))
            _bindings_file(wd, [_binding(2, 3, "①")])
            self._render_products(wd)
            report = audit_workdir(wd)
            self.assertEqual(report["verdict"], "pass")
            self.assertEqual(report["stats"]["bindings_valid"], 1)
            self.assertEqual(report["stats"]["markers_bound"], 1)
            self.assertEqual(report["stats"]["dangling_href"], 0)
            self.assertEqual(report["stats"]["note_content_lost"], 0)

    def test_dangling_binding_is_fail(self):
        from exam.footnote_link_audit import audit_workdir
        with tempfile.TemporaryDirectory() as td:
            wd = self._workdir(Path(td))
            _bindings_file(wd, [_binding(2, 999, "①")])
            self._render_products(wd)
            report = audit_workdir(wd)
            self.assertEqual(report["verdict"], "fail")
            self.assertTrue(any(f["kind"] == "binding_dangling"
                                for f in report["findings"]))

    def test_missing_products_unknown_not_fail(self):
        from exam.footnote_link_audit import audit_workdir
        with tempfile.TemporaryDirectory() as td:
            wd = self._workdir(Path(td))
            _bindings_file(wd, [_binding(2, 3, "①")])
            report = audit_workdir(wd)
            self.assertEqual(report["verdict"], "unknown")
            self.assertFalse(any(f["severity"] == "fail"
                                 for f in report["findings"]))

    def test_dangling_epub_href_detected(self):
        from exam.footnote_link_audit import audit_workdir
        with tempfile.TemporaryDirectory() as td:
            wd = self._workdir(Path(td))
            _bindings_file(wd, [_binding(2, 3, "①")])
            epub = wd / "broken.epub"
            with zipfile.ZipFile(epub, "w") as z:
                z.writestr("EPUB/ch1.xhtml",
                           '<html><body><p>正文<a epub:type="noteref" '
                           'href="#fn_9">①</a>。</p></body></html>')
            report = audit_workdir(wd, epub_path=str(epub))
            self.assertEqual(report["verdict"], "fail")
            self.assertTrue(any(f["kind"] == "epub_dangling_noteref"
                                for f in report["findings"]))

    def test_md_dangling_ref_detected(self):
        from exam.footnote_link_audit import audit_workdir
        with tempfile.TemporaryDirectory() as td:
            wd = self._workdir(Path(td))
            _bindings_file(wd, [_binding(2, 3, "①")])
            md = wd / "broken.md"
            md.write_text("# 章\n\n正文[^7]。\n", encoding="utf-8")
            report = audit_workdir(wd, md_path=str(md))
            self.assertEqual(report["verdict"], "fail")
            self.assertTrue(any(f["kind"] == "md_dangling_ref"
                                for f in report["findings"]))

    def _workdir_with_unbound_markers(self, td: Path) -> Path:
        wd = self._workdir(td)
        popo = json.loads((wd / "popo_blocks.json").read_text(encoding="utf-8"))
        popo.extend([
            # 同页有注文但编号不符（② 对同页 ①）
            {"id": 4, "type": "text", "content": "第二个标记②。", "page": 1},
            # 本页没有任何页脚注（无目标可绑）
            {"id": 5, "type": "text", "content": "第三个标记③。", "page": 2},
        ])
        _write(wd / "popo_blocks.json", popo)
        return wd

    def test_coverage_reported_and_default_keeps_old_verdict(self):
        from exam.footnote_link_audit import audit_workdir
        with tempfile.TemporaryDirectory() as td:
            wd = self._workdir_with_unbound_markers(Path(td))
            _bindings_file(wd, [_binding(2, 3, "①")])
            report = audit_workdir(wd)          # min_coverage 默认 None = 旧判定
            stats = report["stats"]
            self.assertEqual(stats["markers_total"], 3)
            self.assertEqual(stats["markers_bound"], 1)
            self.assertAlmostEqual(stats["marker_coverage"], 1 / 3, places=4)
            self.assertEqual(stats["unbound_markers_total"], 2)
            self.assertEqual(stats["unbound_by_cause"]["number_mismatch"], 1)
            self.assertEqual(stats["unbound_by_cause"]["no_page_footnote"], 1)
            self.assertFalse(any(f["kind"] == "binding_coverage_below_min"
                                 for f in report["findings"]))
            self.assertEqual([f for f in report["findings"]
                              if f["severity"] == "fail"], [])

    def test_min_coverage_below_threshold_fails_and_reasons_not_exempted(self):
        from exam.footnote_link_audit import audit_workdir
        with tempfile.TemporaryDirectory() as td:
            wd = self._workdir_with_unbound_markers(Path(td))
            _bindings_file(wd, [_binding(2, 3, "①")])
            report = audit_workdir(wd, min_coverage=1.0)
            self.assertEqual(report["verdict"], "fail")
            findings = [f for f in report["findings"]
                        if f["kind"] == "binding_coverage_below_min"]
            self.assertEqual(len(findings), 1)
            self.assertEqual(findings[0]["severity"], "fail")
            evidence = findings[0]["evidence"]
            self.assertEqual(evidence["markers_total"], 3)
            self.assertEqual(evidence["markers_bound"], 1)
            self.assertAlmostEqual(evidence["marker_coverage"], 1 / 3, places=4)
            self.assertEqual(evidence["min_coverage"], 1.0)
            self.assertIn("不抵扣", findings[0]["reason"])
            # 原因只作证据：已分类的未绑 marker 不算豁免
            self.assertEqual(evidence["unbound_by_cause"]["no_page_footnote"], 1)

    def test_min_coverage_met_keeps_pass(self):
        from exam.footnote_link_audit import audit_workdir
        with tempfile.TemporaryDirectory() as td:
            wd = self._workdir(Path(td))
            _bindings_file(wd, [_binding(2, 3, "①")])
            self._render_products(wd)
            report = audit_workdir(wd, min_coverage=0.5)
            self.assertEqual(report["verdict"], "pass")
            self.assertEqual(report["stats"]["marker_coverage"], 1.0)

    def test_cli_min_coverage_flag(self):
        from exam.footnote_link_audit import main
        with tempfile.TemporaryDirectory() as td:
            wd = self._workdir_with_unbound_markers(Path(td))
            _bindings_file(wd, [_binding(2, 3, "①")])
            out = Path(td) / "report.json"
            code = main(["--workdir", str(wd), "--min-coverage", "1.0",
                         "--out", str(out)])
            self.assertEqual(code, 0)
            report = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(report["verdict"], "fail")

    def _workdir_with_bca_number_forms(self, td: Path) -> Path:
        """⑪ / $^{*}$ / ④ 三种"注文其实有号"的形态（BCA 口径）。"""
        wd = self._workdir(td)
        popo = json.loads((wd / "popo_blocks.json").read_text(encoding="utf-8"))
        popo.extend([
            {"id": 4, "type": "text", "content": "第二个标记②。", "page": 2},
            {"id": 5, "type": "page_footnote",
             "content": "⑪ 此外还有葛织品和毛织品。", "page": 2},
            {"id": 6, "type": "text", "content": "第三个标记③。", "page": 3},
            {"id": 7, "type": "page_footnote",
             "content": "$^{*}$ 参见霍布斯《利维坦》。", "page": 3},
            {"id": 8, "type": "text", "content": "第四个标记$^{4}$。", "page": 4},
            {"id": 9, "type": "page_footnote", "content": "④ 关于汉代染织业。",
             "page": 4},
        ])
        _write(wd / "popo_blocks.json", popo)
        return wd

    def test_note_numbering_matches_bca_rules(self):
        """I2：⑪ / $^{*}$ / 4↔④ 都是「有号不符」，不是「整页丢号」。"""
        from exam.footnote_link_audit import audit_workdir
        with tempfile.TemporaryDirectory() as td:
            wd = self._workdir_with_bca_number_forms(Path(td))
            _bindings_file(wd, [_binding(2, 3, "①")])
            stats = audit_workdir(wd)["stats"]
            self.assertEqual(stats["markers_total"], 4)
            self.assertEqual(stats["unbound_markers_total"], 3)
            self.assertEqual(stats["unbound_by_cause"]["notes_unnumbered"], 0)
            self.assertEqual(stats["unbound_by_cause"]["number_mismatch"], 3)

    def test_block_start_circled_is_not_ghost_marker(self):
        from exam.footnote_link_audit import audit_workdir
        with tempfile.TemporaryDirectory() as td:
            wd = self._workdir(Path(td))
            popo = json.loads((wd / "popo_blocks.json").read_text(encoding="utf-8"))
            popo.append({"id": 4, "type": "text",
                         "content": "⑪列表编号项一。", "page": 1})
            _write(wd / "popo_blocks.json", popo)
            stats = audit_workdir(wd)["stats"]
            # 块首 ⑪ 是列表编号：不造幽灵 marker，分母不因扩到 ㉟ 而虚增
            self.assertEqual(stats["markers_total"], 1)
            self.assertEqual(stats["unbound_markers_total"], 1)

    def test_marker_coverage_uses_markers_bound(self):
        from exam.footnote_link_audit import audit_workdir
        with tempfile.TemporaryDirectory() as td:
            wd = self._workdir_with_unbound_markers(Path(td))
            _bindings_file(wd, [_binding(2, 3, "①")])
            stats = audit_workdir(wd)["stats"]
            self.assertEqual(
                stats["marker_coverage"],
                round(stats["markers_bound"] / stats["markers_total"], 4))

    def test_missing_popo_blocks_has_stable_schema(self):
        from exam.footnote_link_audit import audit_workdir
        with tempfile.TemporaryDirectory() as td:
            wd = Path(td) / "empty"
            wd.mkdir()
            report = audit_workdir(wd)
            self.assertEqual(report["verdict"], "unknown")
            stats = report["stats"]
            self.assertEqual(stats["markers_total"], 0)
            self.assertEqual(stats["markers_bound"], 0)
            self.assertIsNone(stats["marker_coverage"])
            self.assertEqual(stats["unbound_markers_total"], 0)
            self.assertEqual(set(stats["unbound_by_cause"]), set(
                ("no_page_footnote", "notes_unnumbered", "number_mismatch",
                 "same_number_unbound")))
            self.assertEqual(sum(stats["unbound_by_cause"].values()), 0)

    def test_min_coverage_reason_mentions_missing_products_and_no_binding(self):
        from exam.footnote_link_audit import audit_workdir
        with tempfile.TemporaryDirectory() as td:
            wd = self._workdir_with_unbound_markers(Path(td))
            # 无 binding 文件、无产物：覆盖率 0 → fail，但必须说清同时缺什么
            report = audit_workdir(wd, min_coverage=0.5)
            self.assertEqual(report["verdict"], "fail")
            finding = [f for f in report["findings"]
                       if f["kind"] == "binding_coverage_below_min"][0]
            self.assertFalse(finding["evidence"]["binding_file"])
            self.assertIn("epub_missing", finding["evidence"]["products_missing"])
            self.assertIn("md_missing", finding["evidence"]["products_missing"])
            self.assertIn("无 footnote_bindings.json", finding["reason"])
            self.assertIn("产物缺失", finding["reason"])
            self.assertIn("不代表成品验收通过", finding["reason"])
            self.assertIn("不抵扣", finding["reason"])


class TestClaimFailureRecovery(unittest.TestCase):
    """认领失败（如译文丢 marker）时注文兜底渲染：内容绝不丢。"""

    def _workdir(self, wd: Path) -> None:
        popo = [
            {"id": 1, "type": "title", "content": "第一章 测试",
             "level": 2, "page": 1, "source_id": "t:1"},
            {"id": 2, "type": "text", "content": "正文标记①。", "page": 1,
             "source_id": "t:2"},
            {"id": 3, "type": "page_footnote", "content": "① 注文甲。",
             "page": 1, "source_id": "t:3"},
        ]
        _write(wd / "popo_blocks.json", popo)
        _write(wd / "structure.json", {
            "engine": "popo", "popo_blocks_file": "popo_blocks.json",
            "metadata": {"title": "测试书", "language": "zh"},
            "front_matter": [], "back_matter": [], "body": [],
            "toc_entries": [{"text": "第一章", "level": 2, "page": 1}],
            "noise_ranges": []})
        _write(wd / "paddleocr" / "content_list.json", [
            {"type": "text", "text": "正文标记①。", "page_idx": 0},
            {"type": "page_footnote", "text": "① 注文甲。", "page_idx": 0}])
        (wd / "paddleocr" / "images").mkdir(parents=True, exist_ok=True)
        _bindings_file(wd, [_binding(2, 3, "①")])

    def test_translation_lost_marker_recovers_note(self):
        with tempfile.TemporaryDirectory() as td:
            wd = Path(td) / "book"
            wd.mkdir()
            self._workdir(wd)
            # 译文把 marker 弄丢 → 渲染层认领失败 → 兜底渲染（内容不丢）
            _write(wd / "translations.json",
                   {"translations": {"t:2": "译文没有标记。"}})
            units = ex.build_units(wd, use_translations=True)
            html = "\n".join(p for u in units for p in u.get("parts", []))
            self.assertIn("注文甲。", html)          # 兜底保留
            self.assertNotIn("noteref", html)        # 不造悬空链接
            md = "\n".join(ex.render_unit_md(u) for u in units)
            self.assertIn("注文甲。", md)
            self.assertNotIn("[^1]", md)


class TestCrossUnitMultiMarker(unittest.TestCase):
    def test_second_unit_marker_not_linked(self):
        """同一注文的 marker 落在不同单元：只在首单元链接，绝不造跨文件悬空。"""
        blocks = [
            {"id": 1, "type": "title", "content": "第一章", "level": 2, "page": 1},
            {"id": 2, "type": "text", "content": "甲处①。", "page": 1},
            {"id": 3, "type": "title", "content": "第二章", "level": 2, "page": 2},
            {"id": 4, "type": "text", "content": "乙处①。", "page": 2},
            {"id": 5, "type": "page_footnote", "content": "① 注文甲。", "page": 2},
        ]
        with tempfile.TemporaryDirectory() as td:
            _bindings_file(Path(td), [_binding(2, 5, "①"), _binding(4, 5, "①")])
            norm = s3.load_footnote_bindings(td)
        state = s3._prepare_footnote_bindings(norm, blocks, None)
        units = _render(blocks, binding_state=state)
        html_all = _html(units)
        self.assertEqual(len(_noterefs(html_all)), 1)      # 只第一条链接
        self.assertEqual(html_all.count("注文甲。"), 1)     # 注文只渲染一次
        # 目标与链接在同一单元（不跨文件）
        unit_a, unit_b = units[0], units[1]
        self.assertIn("noteref", "\n".join(unit_a["parts"]))
        self.assertNotIn("noteref", "\n".join(unit_b["parts"]))


class TestGlobalFootnoteIds(unittest.TestCase):
    """binding 模式脚注 id 全局唯一（task-15）：front/body/back 共享序号。"""

    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.wd = Path(self._td.name) / "book"
        self.wd.mkdir(parents=True)

    def tearDown(self):
        self._td.cleanup()

    def _structure(self):
        return {
            "engine": "popo", "popo_blocks_file": "popo_blocks.json",
            "metadata": {"title": "测试书", "language": "zh"},
            "front_matter": [{"label": "前言", "type": "preface",
                              "page_start": 1, "page_end": 1, "keep": True}],
            "back_matter": [{"label": "附录", "type": "appendix",
                             "page_start": 3, "page_end": 3, "keep": True}],
            "body": [],
            "toc_entries": [{"text": "第一章", "level": 2, "page": 2}],
            "noise_ranges": [],
        }

    def _content_list(self):
        return [
            {"type": "text", "text": "前页标记①。", "page_idx": 0,
             "bbox": [0, 0, 1000, 100]},
            {"type": "page_footnote", "text": "① 前页注。", "page_idx": 0,
             "bbox": [0, 900, 1000, 1000]},
            {"type": "title", "text": "第一章", "page_idx": 1,
             "bbox": [0, 0, 1000, 100]},
            {"type": "text", "text": "正文标记②。", "page_idx": 1,
             "bbox": [0, 200, 1000, 400]},
            {"type": "page_footnote", "text": "② 正文注。", "page_idx": 1,
             "bbox": [0, 900, 1000, 1000]},
            {"type": "text", "text": "后页标记③。", "page_idx": 2,
             "bbox": [0, 200, 1000, 400]},
            {"type": "page_footnote", "text": "③ 后页注。", "page_idx": 2,
             "bbox": [0, 900, 1000, 1000]},
        ]

    def _build_workdir(self, with_bindings=True):
        wd = self.wd
        popo = [
            {"id": 1, "type": "text", "content": "前页标记①。", "page": 1,
             "source_id": "t:1", "bbox": [0, 0, 1, 0.1]},
            {"id": 2, "type": "page_footnote", "content": "① 前页注。",
             "page": 1, "source_id": "t:2", "bbox": [0, 0.9, 1, 1.0]},
            {"id": 3, "type": "title", "content": "第一章", "level": 2,
             "page": 2, "source_id": "t:3", "bbox": [0, 0, 1, 0.1]},
            {"id": 4, "type": "text", "content": "正文标记②。", "page": 2,
             "source_id": "t:4", "bbox": [0, 0.2, 1, 0.4]},
            {"id": 5, "type": "page_footnote", "content": "② 正文注。",
             "page": 2, "source_id": "t:5", "bbox": [0, 0.9, 1, 1.0]},
            {"id": 6, "type": "text", "content": "后页标记③。", "page": 3,
             "source_id": "t:6", "bbox": [0, 0.2, 1, 0.4]},
            {"id": 7, "type": "page_footnote", "content": "③ 后页注。",
             "page": 3, "source_id": "t:7", "bbox": [0, 0.9, 1, 1.0]},
        ]
        _write(wd / "popo_blocks.json", popo)
        _write(wd / "structure.json", self._structure())
        _write(wd / "paddleocr" / "content_list.json", self._content_list())
        (wd / "paddleocr" / "images").mkdir(parents=True, exist_ok=True)
        if with_bindings:
            _bindings_file(wd, [_binding(1, 2, "①"), _binding(4, 5, "②"),
                                _binding(6, 7, "③")])
        return popo

    def _render_products(self):
        structure = self._structure()
        content_list = self._content_list()
        epub = s3.generate_epub(
            "测试书", {"content_list": content_list, "images_dir": ""},
            structure, str(self.wd), pdf_path="", stem="测试书")
        ex.export_book(str(self.wd), {"md"}, export_lang="orig",
                       trans_lang="zh")
        return epub

    def test_epub_and_md_ids_globally_unique(self):
        self._build_workdir()
        epub = self._render_products()
        all_ids, noteref = [], 0
        with zipfile.ZipFile(epub) as z:
            for name in z.namelist():
                if not name.endswith(".xhtml"):
                    continue
                text = z.read(name).decode("utf-8", "replace")
                ids = re.findall(r'id="([^"]+)"', text)
                self.assertEqual(len(ids), len(set(ids)),
                                 f"{name} 文件内重复 id")
                all_ids.extend(ids)
                idset = set(ids)
                for tag in re.findall(r'<a\b[^>]*epub:type="noteref"[^>]*>',
                                      text):
                    noteref += 1
                    m = re.search(r'href="#([^"]+)"', tag)
                    self.assertTrue(m)
                    self.assertIn(m.group(1), idset)   # 同文件可解析
        self.assertEqual(len(all_ids), len(set(all_ids)),
                         "跨文件重复 id: "
                         f"{[i for i in all_ids if all_ids.count(i) > 1]}")
        fn_ids = [i for i in all_ids if i.startswith("fn_")]
        self.assertEqual(len(fn_ids), 3)
        # 全局序号贯穿 front→body→back：注文 id 1/3/5，noteref 2/4/6
        self.assertEqual(sorted(int(i[3:]) for i in fn_ids), [1, 3, 5])
        self.assertEqual(noteref, 3)
        # md：3 个引用 + 3 个唯一定义
        units = ex.build_units(self.wd, use_translations=False)
        md = "\n".join(ex.render_unit_md(u) for u in units)
        refs = re.findall(r"\[\^([^\]]+)\](?!:)", md)
        defs = re.findall(r"^\[\^([^\]]+)\]:", md, re.M)
        self.assertEqual(len(refs), 3)
        self.assertEqual(len(defs), len(set(defs)))
        self.assertEqual(len(defs), 3)
        for ref in refs:
            self.assertIn(ref, defs)

    def test_exam_pass_and_no_cross_file_dup(self):
        from exam.footnote_link_audit import audit_workdir
        self._build_workdir()
        self._render_products()
        report = audit_workdir(self.wd)
        self.assertEqual(report["verdict"], "pass")
        self.assertEqual(report["stats"]["cross_file_duplicate_ids"], 0)
        self.assertEqual(report["stats"]["md_duplicate_defs"], 0)

    def test_exam_detects_cross_file_duplicate_ids(self):
        from exam.footnote_link_audit import audit_workdir
        self._build_workdir()
        epub = self.wd / "dup.epub"
        with zipfile.ZipFile(epub, "w") as z:
            for name in ("EPUB/ch1.xhtml", "EPUB/ch2.xhtml"):
                z.writestr(name, '<html><body><p class="footnote" '
                                 'id="fn_9">注</p></body></html>')
        report = audit_workdir(self.wd, epub_path=str(epub))
        self.assertEqual(report["verdict"], "fail")
        self.assertGreater(report["stats"]["cross_file_duplicate_ids"], 0)
        self.assertTrue(any(f["kind"] == "epub_duplicate_id_cross_file"
                            and f["severity"] == "fail"
                            for f in report["findings"]))

    def test_exam_detects_duplicate_md_definitions(self):
        from exam.footnote_link_audit import audit_workdir
        self._build_workdir()
        md = self.wd / "dup.md"
        md.write_text("# 章\n\n正文[^1]。\n\n[^1]: 甲。\n\n[^1]: 乙。\n",
                      encoding="utf-8")
        report = audit_workdir(self.wd, md_path=str(md))
        self.assertEqual(report["verdict"], "fail")
        self.assertTrue(any(f["kind"] == "md_duplicate_def"
                            and f["severity"] == "fail"
                            for f in report["findings"]))

    def test_exam_legacy_cross_file_dup_only_info(self):
        """无 binding（legacy）跨文件同号是既有格式：只报 info 不判 fail。"""
        from exam.footnote_link_audit import audit_workdir
        self._build_workdir(with_bindings=False)
        epub = self.wd / "legacy.epub"
        with zipfile.ZipFile(epub, "w") as z:
            for name in ("EPUB/ch1.xhtml", "EPUB/ch2.xhtml"):
                z.writestr(name, '<html><body><p class="footnote" '
                                 'id="fn_1">注</p></body></html>')
        report = audit_workdir(self.wd, epub_path=str(epub))
        self.assertFalse(any(f["severity"] == "fail"
                             for f in report["findings"]))
        self.assertTrue(any(f["kind"] == "epub_duplicate_id_cross_file"
                            and f["severity"] == "info"
                            for f in report["findings"]))


class TestSharedNoteBacklinks(unittest.TestCase):
    def test_same_label_is_visible_once_but_all_hrefs_survive(self):
        fn = {"id": 5, "marker": "③", "text": "③ 共享注文。",
              "backlinks": [("fnref_10", "③"), ("fnref_11", "③")]}
        html = s3._bound_note_item_html(fn, lambda text: text)
        self.assertEqual(html.count(">③</a>"), 1)
        self.assertIn('href="#fnref_10"', html)
        self.assertIn('href="#fnref_11"', html)
        self.assertIn('aria-label="返回引用位置③"', html)
        self.assertEqual(html.count("共享注文。"), 1)

    def test_different_labels_remain_visible(self):
        fn = {"id": 6, "marker": "①", "text": "① 共享注文。",
              "backlinks": [("fnref_12", "①"), ("fnref_13", "②")]}
        html = s3._bound_note_item_html(fn, lambda text: text)
        self.assertIn(">①</a>", html)
        self.assertIn(">②</a>", html)


class TestCaptionBinding(unittest.TestCase):
    def test_image_and_table_caption_noteref_and_md(self):
        for caption_type in ("image_caption", "table_caption"):
            with self.subTest(caption_type=caption_type):
                visual_type = "image" if caption_type == "image_caption" else "table"
                visual = {"id": 2, "type": visual_type, "page": 1,
                          "content": "<table><tr><td>图</td></tr></table>"
                          if visual_type == "table" else None}
                if visual_type == "image":
                    visual["source_id"] = "book:0"
                blocks = [
                    {"id": 1, "type": "title", "content": "章", "level": 2, "page": 1},
                    visual,
                    {"id": 3, "type": caption_type, "content": "图3-11 数据①",
                     "page": 1, "image": 2},
                    {"id": 4, "type": "page_footnote", "content": "① 图注来源。",
                     "page": 1},
                ]
                with tempfile.TemporaryDirectory() as td:
                    _bindings_file(Path(td), [_binding(3, 4, "①")])
                    normalized = s3.load_footnote_bindings(td)
                state = s3._prepare_footnote_bindings(normalized, blocks, None)
                self.assertIsNotNone(state)
                units = s3._render_popo_body(
                    blocks, [{"img_path": "images/chart.jpg"}], 1, 9, False,
                    "fallback", toc_entries=[], translations=None,
                    binding_state=state)
                html = _html(units)
                self.assertIn("图3-11 数据", html)
                self.assertEqual(len(_noterefs(html)), 1)
                self.assertEqual(html.count("图注来源。"), 1)
                md = ex.render_unit_md(units[0])
                self.assertIn("图3-11 数据[^", md)
                self.assertIn("图注来源。", md)


class TestChartEpubPackaging(unittest.TestCase):
    def test_chart_reference_is_packed_in_real_epub(self):
        from popo.convert import content_list_to_pages
        with tempfile.TemporaryDirectory() as td:
            work = Path(td)
            content = [{
                "type": "chart", "page_idx": 0, "bbox": [100, 200, 800, 600],
                "img_path": "images/chart.jpg", "chart_caption": ["图3-11 数据①"],
            }]
            converted = content_list_to_pages(content, doc_id="chart")
            blocks = [block for page in converted.values() for block in page]
            for index, block in enumerate(blocks, start=1):
                block.update({"id": index, "page": 1, "level": -1, "contd": -1})
            blocks[1]["image"] = blocks[0]["id"]
            _write(work / "popo_blocks.json", blocks)
            _write(work / "structure.json", {
                "engine": "popo", "metadata": {"title": "chart-test"},
                "popo_blocks_file": "popo_blocks.json", "toc_entries": [],
                "front_matter": [], "back_matter": [], "body": [], "noise_ranges": [],
            })
            image_dir = work / "mineru/images"
            image_dir.mkdir(parents=True)
            expected = b"test-chart-image"
            (image_dir / "chart.jpg").write_bytes(expected)
            epub = s3.generate_epub(
                "chart-test", {"content_list": content, "images_dir": str(image_dir)},
                json.loads((work / "structure.json").read_text(encoding="utf-8")),
                str(work))
            with zipfile.ZipFile(epub) as archive:
                names = set(archive.namelist())
                self.assertIn("EPUB/images/chart.jpg", names)
                self.assertEqual(archive.read("EPUB/images/chart.jpg"), expected)
                for name in names:
                    if not name.endswith(".xhtml"):
                        continue
                    text = archive.read(name).decode("utf-8")
                    for src in re.findall(r'<img[^>]+src="images/([^"]+)"', text):
                        self.assertIn("EPUB/images/" + src, names)


class TestCaptionAudit(unittest.TestCase):
    def test_caption_markers_are_counted_in_link_audit(self):
        from exam.footnote_link_audit import audit_workdir
        with tempfile.TemporaryDirectory() as td:
            work = Path(td)
            _write(work / "popo_blocks.json", [
                {"id": 1, "type": "image_caption", "content": "图3-11 数据①", "page": 1},
                {"id": 2, "type": "page_footnote", "content": "① 图注来源。", "page": 1},
            ])
            report = audit_workdir(work)
            self.assertEqual(report["stats"]["markers_total"], 1)
            self.assertEqual(report["stats"]["unbound_markers_total"], 1)
            _bindings_file(work, [_binding(1, 2, "①")])
            report = audit_workdir(work)
            self.assertEqual(report["stats"]["markers_total"], 1)
            self.assertEqual(report["stats"]["markers_bound"], 1)
            self.assertEqual(report["stats"]["marker_coverage"], 1.0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
