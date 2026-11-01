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


class ChapterBannerTitleGuardTest(unittest.TestCase):
    """R3：页顶唯一「第X章」banner + 紧邻章名 → 合并为章首标题（失败方向=不动作）。"""

    def _all(self, blocks):
        pages = content_list_to_pages(blocks, doc_id="t")
        return [b for p in pages.values() for b in p]

    def test_number_only_banner_merged_with_name(self):
        blocks = [
            blk("header", "第一章", page=1, bbox=(100, 20, 300, 60)),
            blk("text", "祸起中原", page=1, bbox=(100, 70, 400, 120)),
            blk("text", "正文第一段。", page=1, bbox=(100, 140, 800, 200)),
        ]
        got = self._all(blocks)
        titles = [b for b in got if b["type"] == "title"]
        self.assertEqual(len(titles), 1)
        self.assertEqual(titles[0]["content"], "第一章 祸起中原")
        self.assertEqual(
            [b["content"] for b in got if b["type"] == "text"],
            ["正文第一段。"])  # 章名块不重复出现

    def test_full_banner_kept_as_text_old_behavior(self):
        """完整章题 banner 不晋升（页眉也常是完整章题；失败方向=旧行为 text）。"""
        blocks = [blk("header", "第一章 祸起中原", page=1, bbox=(100, 20, 500, 60)),
                  blk("text", "正文。", page=1, bbox=(100, 100, 800, 160))]
        got = self._all(blocks)
        self.assertIn(("text", "第一章 祸起中原"), {(b["type"], b["content"]) for b in got})
        self.assertFalse([b for b in got if b["type"] == "title"])

    def test_long_paragraph_not_merged(self):
        blocks = [
            blk("header", "第一章", page=1, bbox=(100, 20, 300, 60)),
            blk("text", "这一章要讨论的是一个非常复杂的问题，涉及多个方面的历史背景与制度变迁。" + "补充说明" * 5,
                page=1, bbox=(100, 70, 800, 400)),
        ]
        got = self._all(blocks)
        self.assertFalse([b for b in got if b["type"] == "title"])

    def test_far_name_not_merged(self):
        blocks = [
            blk("header", "第一章", page=1, bbox=(100, 20, 300, 60)),
            blk("text", "祸起中原", page=1, bbox=(100, 700, 400, 750)),
        ]
        self.assertFalse([b for b in self._all(blocks) if b["type"] == "title"])

    def test_midgap_name_merged(self):
        """章名在 banner 下方较远处（居中标题版式，chengshi 实测 gap≈0.21）也合并。"""
        blocks = [
            blk("header", "第一章", page=1, bbox=(80, 137, 192, 164)),
            blk("text", "蠢材的天堂", page=1, bbox=(83, 371, 338, 405)),
        ]
        got = self._all(blocks)
        titles = [b for b in got if b["type"] == "title"]
        self.assertEqual(len(titles), 1)
        self.assertEqual(titles[0]["content"], "第一章 蠢材的天堂")

    def test_name_above_banner_merged(self):
        """章名块在列表里出现在 banner 之前（阅读顺序不同）也能配对。"""
        blocks = [
            blk("text", "蠢材的天堂", page=1, bbox=(83, 371, 338, 405)),
            blk("header", "第一章", page=1, bbox=(80, 137, 192, 164)),
        ]
        got = self._all(blocks)
        titles = [b for b in got if b["type"] == "title"]
        self.assertEqual(len(titles), 1)
        self.assertEqual(titles[0]["content"], "第一章 蠢材的天堂")

    def test_repeated_full_chapter_header_first_occurrence_title(self):
        """完整章题页眉每页重复：第一次出现（章首页）晋升，其余跳过（R3b）。"""
        blocks = [
            blk("header", "第六章 技术革命和圈地运动", page=1, bbox=(68, 69, 341, 88)),
            blk("text", "正文第一段。", page=1, bbox=(86, 141, 887, 203)),
            blk("header", "第六章 技术革命和圈地运动", page=2, bbox=(62, 67, 332, 84)),
            blk("text", "第二页正文。", page=2, bbox=(86, 141, 887, 203)),
        ]
        got = self._all(blocks)
        titles = [b for b in got if b["type"] == "title"]
        self.assertEqual(len(titles), 1)
        self.assertEqual(titles[0]["content"], "第六章 技术革命和圈地运动")
        self.assertNotIn("第六章 技术革命和圈地运动",
                         [b.get("content") for b in got if b["type"] == "text"])

    def test_same_chapter_variant_not_promoted_twice(self):
        """同一章已恢复章题后，页眉 OCR 变体不再晋升（R3 去重）。"""
        blocks = [
            blk("header", "第一章", page=1, bbox=(80, 137, 192, 164)),
            blk("text", "蠢材的天堂", page=1, bbox=(83, 371, 338, 405)),
            blk("header", "第一章 蠲材的天堂", page=2, bbox=(77, 64, 270, 83)),
            blk("header", "第一章 蠲材的天堂", page=3, bbox=(77, 64, 270, 83)),
        ]
        got = self._all(blocks)
        titles = [b for b in got if b["type"] == "title"]
        self.assertEqual([b["content"] for b in titles], ["第一章 蠢材的天堂"])

    def test_fn_marker_stripped_from_merged_title(self):
        blocks = [
            blk("header", "第一章", page=1, bbox=(80, 137, 192, 164)),
            blk("text", "蠢材的天堂 $^{1}$", page=1, bbox=(83, 371, 338, 405)),
        ]
        got = self._all(blocks)
        titles = [b for b in got if b["type"] == "title"]
        self.assertEqual(len(titles), 1)
        self.assertEqual(titles[0]["content"], "第一章 蠢材的天堂")

    def test_repeated_banner_still_skipped(self):
        blocks = [
            blk("header", "第一章", page=1, bbox=(100, 20, 300, 60)),
            blk("header", "第一章", page=2, bbox=(100, 20, 300, 60)),
            blk("text", "祸起中原", page=1, bbox=(100, 70, 400, 120)),
        ]
        got = self._all(blocks)
        self.assertFalse([b for b in got if b["type"] == "title"])
        self.assertNotIn("第一章", [b.get("content") for b in got])

    def test_name_on_next_page_not_merged(self):
        blocks = [
            blk("header", "第一章", page=1, bbox=(100, 20, 300, 60)),
            blk("text", "祸起中原", page=2, bbox=(100, 70, 400, 120)),
        ]
        self.assertFalse([b for b in self._all(blocks) if b["type"] == "title"])

    def test_body_position_chapter_header_old_behavior(self):
        blocks = [blk("header", "第一章", page=1, bbox=(100, 300, 300, 350))]
        got = self._all(blocks)
        self.assertEqual([(b["type"], b["content"]) for b in got], [("text", "第一章")])


if __name__ == "__main__":
    unittest.main()
