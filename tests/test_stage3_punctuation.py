# -*- coding: utf-8 -*-
"""用户验收回归（2026-11-04）：英文人名/缩写里的 ASCII 点不能被转成中文句号。

背景：城市与国家财富（中文书）里 "Robert H. Jacobs" 被全角化成了
"Robert H。 Jacobs"；根因 stage3_epub._convert_punctuation 对所有非数字点
一律替换。修复口径：拉丁上下文保护（失败方向=保留 ASCII，不制造损伤）。
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from stage3_epub import _convert_punctuation


class PunctuationLatinGuardTest(unittest.TestCase):
    def test_english_name_initials_keep_dot(self):
        s = "感谢 Robert H. Jacobs 的帮助"
        out = _convert_punctuation(s)
        self.assertIn("Robert H. Jacobs", out)
        self.assertNotIn("Robert H。", out)

    def test_abbreviation_keep_dot(self):
        s = "他来自 U.S. Army，这是 e.g. 的例子"
        out = _convert_punctuation(s)
        self.assertIn("U.S.", out)
        self.assertIn("e.g.", out)
        self.assertNotIn("U。S。", out)

    def test_decimal_keep_dot(self):
        s = "圆周率约等于 3.14，不是 3。14"
        out = _convert_punctuation(s)
        self.assertIn("3.14", out)

    def test_chinese_sentence_end_still_converted(self):
        s = "这句话在中文里结束."
        out = _convert_punctuation(s)
        self.assertTrue(out.endswith("。"), out)

    def test_mixed_sentence(self):
        s = "他说：Robert H. Jacobs 是作者，U.S. 是缩写."
        out = _convert_punctuation(s)
        self.assertIn("Robert H. Jacobs", out)
        self.assertIn("U.S.", out)
        self.assertIn("作者，", out)
        self.assertTrue(out.endswith("。"), out)

    def test_common_abbreviations_keep_dot(self):
        s = "St. Lawrence 与 Mrs. Kirkpatrick 以及 U. S. and Japan"
        out = _convert_punctuation(s)
        for token in ("St. Lawrence", "Mrs. Kirkpatrick", "U. S."):
            self.assertIn(token, out)
        self.assertNotIn("St。", out)
        self.assertNotIn("Mrs。", out)

    def test_initial_chain_keep_dot(self):
        s = "作者 H. St. L. B. Moss 认为"
        out = _convert_punctuation(s)
        self.assertIn("H. St. L. B. Moss", out)
        self.assertNotIn("St。", out)

    def test_url_protected(self):
        s = "见 https://example.com/a.b?x=1 这个网址."
        out = _convert_punctuation(s)
        self.assertIn("https://example.com/a.b?x=1", out)


if __name__ == "__main__":
    unittest.main(verbosity=2)
