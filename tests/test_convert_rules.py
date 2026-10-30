# -*- coding: utf-8 -*-
"""规则层 R1/R2 测试：popo/convert.py 的转义工件修复与页眉几何分类。

- R1 _unescape_md：反斜杠加 $ 或 _ 的保守反转义（失败方向=不动作）；
- R2 页眉分类：页顶重复运行头整类丢弃；页顶唯一 header 保留首现 text；
  正文位 header 不参与首现去重（防"引言"被吞）；正文位 part header 保留 title。

运行：.venv/Scripts/python tests/test_convert_rules.py
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from popo.convert import _unescape_md, content_list_to_pages


def blk(type_, text=None, page=1, bbox=(100, 100, 500, 200), **kwargs):
    b = {"type": type_, "page_idx": page - 1, "bbox": list(bbox)}
    if text is not None:
        b["text"] = text
    b.update(kwargs)
    return b


class UnescapeMdTest(unittest.TestCase):
    def test_plain_escaped_dollar(self):
        self.assertEqual(_unescape_md(r"around \$3"), "around $3")

    def test_escaped_underscore(self):
        self.assertEqual(_unescape_md("who \\_” said"), "who _” said")

    def test_mixed_math_untouched(self):
        """有真数学区（$x$）时混排拿不准 → 整段原样（失败方向=不动作）。"""
        s = "cost is $x$ and \\$3"
        self.assertEqual(_unescape_md(s), s)

    def test_latex_math_delimiter_untouched(self):
        s = "\\(\\alpha\\) and \\$3"
        self.assertEqual(_unescape_md(s), s)

    def test_no_escape_unchanged(self):
        self.assertEqual(_unescape_md("plain text"), "plain text")

    def test_non_string_unchanged(self):
        self.assertIsNone(_unescape_md(None))

    def test_double_escape_not_touched(self):
        """双反斜杠（非目标工件）不替换。"""
        s = "a \\\\$ b"
        self.assertEqual(_unescape_md(s), s)


class HeaderClassificationTest(unittest.TestCase):
    def _pages(self, blocks):
        return content_list_to_pages(blocks, doc_id="t")

    def _all(self, pages):
        return [b for p in pages.values() for b in p]

    def test_repeated_top_header_skipped(self):
        """同一文本页顶 header 出现 ≥2 次 = 运行头 → 整类丢弃。"""
        blocks = [
            blk("header", "SOCIETY MUST BE DEFENDED", page=1, bbox=(100, 20, 500, 60)),
            blk("header", "SOCIETY MUST BE DEFENDED", page=2, bbox=(100, 20, 500, 60)),
            blk("text", "body 1"),
            blk("text", "body 2", page=2),
        ]
        contents = [b.get("content") for b in self._all(self._pages(blocks))]
        self.assertNotIn("SOCIETY MUST BE DEFENDED", contents)
        self.assertIn("body 1", contents)

    def test_unique_top_header_kept_as_text(self):
        """只出现 1 次的页顶 header 可能是章节首页真实标题 → 保留首现 text。"""
        blocks = [blk("header", "参考文献", bbox=(100, 20, 500, 60)), blk("text", "正文")]
        kinds = {(b["type"], b.get("content")) for b in self._all(self._pages(blocks))}
        self.assertIn(("text", "参考文献"), kinds)

    def test_top_part_header_skipped(self):
        """页顶 + 编/篇/卷/部 形状 = 运行头 → skip（P1-A）。"""
        blocks = [blk("header", "第二部分 关于全球危机", bbox=(100, 20, 700, 70)), blk("text", "正文")]
        contents = [b.get("content") for b in self._all(self._pages(blocks))]
        self.assertNotIn("第二部分 关于全球危机", contents)

    def test_body_position_header_not_deduped(self):
        """正文位 header（y2>0.10）重复出现也不吞：两页都 emit text（P2-A）。"""
        blocks = [
            blk("header", "引言", page=1, bbox=(140, 101, 230, 131)),
            blk("text", "以下文字是……", page=1),
            blk("header", "引言", page=2, bbox=(140, 300, 230, 330)),
            blk("text", "以下文字是……", page=2),
        ]
        yinyan = [b for b in self._all(self._pages(blocks)) if b.get("content") == "引言"]
        self.assertEqual(len(yinyan), 2, "正文位 header 不应被首现去重吞掉")
        self.assertTrue(all(b["type"] == "text" for b in yinyan))

    def test_body_position_part_header_is_title(self):
        blocks = [blk("header", "第三编 权利变动", bbox=(100, 300, 700, 350))]
        kinds = {(b["type"], b.get("content")) for b in self._all(self._pages(blocks))}
        self.assertIn(("title", "第三编 权利变动"), kinds)

    def test_running_head_text_blocks_unaffected(self):
        """运行头若被引擎标成 text（非 header），本规则不处理（由 stage2/扫描工具管）。"""
        blocks = [blk("text", "乙女の港", bbox=(300, 50, 500, 80))]
        contents = [b.get("content") for b in self._all(self._pages(blocks))]
        self.assertIn("乙女の港", contents)


if __name__ == "__main__":
    unittest.main()
