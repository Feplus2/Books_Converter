# -*- coding: utf-8 -*-
"""规则层 R5 单测：前后页渲染优先采用 popo 的 page_footnote 类型。"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from stage3_epub import _prefer_popo_page_types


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


if __name__ == "__main__":
    unittest.main()
