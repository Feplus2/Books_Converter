# -*- coding: utf-8 -*-
"""规则层 R5 单测：前后页渲染优先采用 popo 的 page_footnote 类型。"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from stage3_epub import _prefer_popo_page_content, _prefer_popo_page_types


def cblock(text, type_="text"):
    return {"type": type_, "text": text}


class PreferPopoPageTypesTest(unittest.TestCase):
    def test_same_page_match_marked_footnote(self):
        note = "1. Claude Lévi-Strauss, Paroles données (Paris: Plon, 1984), p. 9."
        pages = {1: [cblock(note)], 2: [cblock("正文段落")]}
        popo = [{"page": 1, "type": "page_footnote", "content": note}]
        structure = {"front_matter": [{"page_start": 1, "page_end": 1}]}
        self.assertEqual(_prefer_popo_page_types(pages, popo, structure), 1)
        self.assertEqual(pages[1][0]["type"], "page_footnote")
        self.assertEqual(pages[1][0]["text"], note)          # 文本零改
        self.assertEqual(pages[2][0]["type"], "text")        # 范围外不动

    def test_outside_matter_range_no_action(self):
        note = "1. A note"
        pages = {5: [cblock(note)]}
        popo = [{"page": 5, "type": "page_footnote", "content": note}]
        structure = {"front_matter": [{"page_start": 1, "page_end": 1}]}
        self.assertEqual(_prefer_popo_page_types(pages, popo, structure), 0)

    def test_no_popo_footnote_no_action(self):
        pages = {1: [cblock("1. A note")]}
        popo = [{"page": 1, "type": "text", "content": "1. A note"}]
        structure = {"front_matter": [{"page_start": 1, "page_end": 1}]}
        self.assertEqual(_prefer_popo_page_types(pages, popo, structure), 0)

    def test_back_matter_range_also_applies(self):
        note = "1. Index note text, long enough to match"
        pages = {330: [cblock(note)]}
        popo = [{"page": 330, "type": "page_footnote", "content": note}]
        structure = {"back_matter": [{"page_start": 329, "page_end": 333}]}
        self.assertEqual(_prefer_popo_page_types(pages, popo, structure), 1)


class PreferPopoPageContentTest(unittest.TestCase):
    """A2/H6：前后页渲染文本优先采用 popo 已修正内容（同页 + 精确 bbox 才动作）。"""

    def _book(self):
        return {"front_matter": [{"page_start": 1, "page_end": 1}],
                "back_matter": [{"page_start": 329, "page_end": 333}]}

    def test_same_bbox_content_replaced(self):
        pages = {1: [{"type": "text", "text": "九〇一（明治三四）",
                      "bbox": [496, 96, 614, 489]}]}
        popo = [{"page": 1, "type": "text", "content": "一九〇一（明治三四）",
                 "bbox": [0.496, 0.096, 0.614, 0.489]}]
        self.assertEqual(_prefer_popo_page_content(pages, popo, self._book()), 1)
        self.assertEqual(pages[1][0]["text"], "一九〇一（明治三四）")

    def test_bbox_mismatch_no_action(self):
        pages = {1: [{"type": "text", "text": "旧", "bbox": [10, 10, 20, 20]}]}
        popo = [{"page": 1, "type": "text", "content": "新",
                 "bbox": [0.5, 0.5, 0.6, 0.6]}]
        self.assertEqual(_prefer_popo_page_content(pages, popo, self._book()), 0)
        self.assertEqual(pages[1][0]["text"], "旧")

    def test_non_text_block_untouched(self):
        pages = {1: [{"type": "table", "text": "旧表", "bbox": [100, 100, 300, 300]}]}
        popo = [{"page": 1, "type": "text", "content": "新表",
                 "bbox": [0.1, 0.1, 0.3, 0.3]}]
        self.assertEqual(_prefer_popo_page_content(pages, popo, self._book()), 0)
        self.assertEqual(pages[1][0]["text"], "旧表")

    def test_ambiguous_same_bbox_skipped(self):
        pages = {1: [{"type": "text", "text": "旧", "bbox": [100, 100, 300, 300]}]}
        popo = [{"page": 1, "type": "text", "content": "A", "bbox": [0.1, 0.1, 0.3, 0.3]},
                {"page": 1, "type": "text", "content": "B", "bbox": [0.1, 0.1, 0.3, 0.3]}]
        self.assertEqual(_prefer_popo_page_content(pages, popo, self._book()), 0)
        self.assertEqual(pages[1][0]["text"], "旧")

    def test_outside_matter_range_no_action(self):
        pages = {5: [{"type": "text", "text": "旧", "bbox": [100, 100, 300, 300]}]}
        popo = [{"page": 5, "type": "text", "content": "新", "bbox": [0.1, 0.1, 0.3, 0.3]}]
        self.assertEqual(_prefer_popo_page_content(pages, popo, self._book()), 0)

    def test_back_matter_and_footnote_types_allowed(self):
        pages = {330: [{"type": "text", "text": "旧注", "bbox": [10, 20, 30, 40]}]}
        popo = [{"page": 330, "type": "page_footnote", "content": "新注",
                 "bbox": [0.010, 0.020, 0.030, 0.040]}]
        self.assertEqual(_prefer_popo_page_content(pages, popo, self._book()), 1)
        self.assertEqual(pages[330][0]["text"], "新注")     # 只改文本，类型由 _prefer_popo_page_types 管


if __name__ == "__main__":
    unittest.main()
