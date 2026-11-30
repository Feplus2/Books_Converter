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

    def test_currency_escape_and_note_marker_are_not_mixed_math(self):
        text = ("The third cause of corruption is the low salaries of public officials. "
                "China's President Xi Jinping makes an annual salary of roughly U.S. \\$19,000, "
                "compared to U.S. President Barack Obama's \\$400,000 a year. "
                "Former Prime Minister Wen Jiabao's similarly meager salary did not prevent his family members "
                "from accumulating a hidden trove of wealth estimated at \\$2.7 billion. "
                "Fallen political leader Bo Xilai had an official salary of \\$1,600 a month "
                "but his family owned assets valued at \\$130 million. $^{59}$ Lower-level officials earn less.")
        result = _unescape_md(text)
        self.assertIn("U.S. $19,000", result)
        self.assertIn("Obama's $400,000 a year", result)
        self.assertIn("estimated at $2.7 billion", result)
        self.assertIn("salary of $1,600 a month", result)
        self.assertIn("valued at $130 million. $^{59}$", result)
        self.assertNotIn("\\$", result)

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


class FooterBodyRescueTest(unittest.TestCase):
    def test_unique_long_footer_is_restored_as_text_not_note(self):
        body = "可见按赵岐的解释，古儒实际上不是把问题理解为应该不应该为，" * 3
        self.assertGreaterEqual(len(body), 80)
        pages = content_list_to_pages([
            blk("footer", body, page=1, bbox=(111, 612, 888, 723))], doc_id="t")
        self.assertEqual(pages["1"][0]["type"], "text")
        self.assertEqual(pages["1"][0]["content"], body)
        self.assertEqual(pages["1"][0]["source_label"], "footer")

    def test_unique_front_imprint_footer_before_copyright_is_restored(self):
        imprint = "Princeton University Press ↘ Princeton and Oxford"
        pages = content_list_to_pages([
            blk("text", "THE CHINA MODEL", page=4,
                bbox=(362, 124, 628, 460), text_level=1),
            blk("footer", imprint, page=4, bbox=(136, 849, 848, 875)),
            blk("text", "Copyright © 2015 by Princeton University Press",
                page=5, bbox=(183, 129, 820, 219)),
        ], doc_id="t")
        restored = [block for block in pages["4"]
                    if block["source_label"] == "footer"]
        self.assertEqual(len(restored), 1)
        self.assertEqual(restored[0]["type"], "text")
        self.assertEqual(restored[0]["content"], imprint)
        self.assertEqual(restored[0]["bbox"], [0.136, 0.849, 0.848, 0.875])
        self.assertEqual(restored[0]["source_id"], "t:1")
        self.assertEqual(pages["4"][0]["type"], "title")

    def test_front_imprint_requires_all_source_evidence(self):
        imprint = "Princeton University Press ↘ Princeton and Oxford"
        copyright_text = "Copyright © 2015 by Princeton University Press"
        footer = blk("footer", imprint, page=4, bbox=(136, 849, 848, 875))
        copyright_block = blk("text", copyright_text, page=5)
        cases = {
            "no_copyright": [footer, blk("text", "A normal preface", page=5)],
            "repeated": [footer, blk("footer", imprint, page=5), copyright_block],
            "page_top": [dict(footer, bbox=(136, 10, 848, 50)), copyright_block],
            "ordinary_footer": [dict(footer, text="Princeton and Oxford"), copyright_block],
            "late_page": [dict(footer, page_idx=16), dict(copyright_block, page_idx=17)],
            "same_page_text": [blk("text", imprint, page=4), footer, copyright_block],
        }
        for label, blocks in cases.items():
            with self.subTest(case=label):
                pages = content_list_to_pages(blocks, doc_id="t")
                self.assertFalse([block for page_blocks in pages.values()
                                  for block in page_blocks
                                  if block["source_label"] == "footer"])

    def test_repeated_long_or_short_footer_stays_skipped(self):
        long_text = "运行脚长文本" * 20
        pages = content_list_to_pages([
            blk("footer", long_text, page=1),
            blk("footer", long_text, page=2),
            blk("footer", "《汉书·高帝纪》书页", page=3),
        ], doc_id="t")
        self.assertFalse([b for blocks in pages.values() for b in blocks])

    def test_real_page_footnote_type_is_unchanged(self):
        pages = content_list_to_pages([
            blk("page_footnote", "① 真正的页脚注文")], doc_id="t")
        self.assertEqual(pages["1"][0]["type"], "page_footnote")

    def test_footer_does_not_duplicate_same_page_text(self):
        body = "这一页已经有相同的正文，不应再次从页脚重复捞回。" * 4
        pages = content_list_to_pages([
            blk("text", body, page=1),
            blk("footer", body, page=1, bbox=(111, 612, 888, 723)),
        ], doc_id="t")
        self.assertEqual([b["content"] for b in pages["1"]], [body])

    def test_page_top_long_footer_stays_skipped(self):
        body = "页顶长文本可能是运行头，不因长度被猜成正文。" * 4
        pages = content_list_to_pages([
            blk("footer", body, page=1, bbox=(111, 10, 888, 60)),
        ], doc_id="t")
        self.assertFalse(pages)

    def test_footer_same_text_on_other_page_does_not_block_rescue(self):
        body = "另一页的相同文字不能证明这一页的页脚是重复噪声。" * 4
        pages = content_list_to_pages([
            blk("text", body, page=1),
            blk("footer", body, page=2, bbox=(111, 612, 888, 723)),
        ], doc_id="t")
        self.assertEqual([b["content"] for b in pages["2"]], [body])

    def test_short_circled_footer_with_same_page_marker_is_page_footnote(self):
        note = "① 鞠海龙：《破日本雁阵 中国—东盟布新局》，《时代周报》，2009年4月23日。"
        for body in ("正文中间 $^{①}$ 的引用", "正文中间①的引用"):
            with self.subTest(body=body):
                pages = content_list_to_pages([
                    blk("text", body, page=1),
                    blk("footer", note, page=1, bbox=(176, 934, 847, 953)),
                ], doc_id="t")
                restored = [block for block in pages["1"]
                            if block["source_label"] == "footer"]
                self.assertEqual(len(restored), 1)
                self.assertEqual(restored[0]["type"], "page_footnote")
                self.assertEqual(restored[0]["content"], note)
                self.assertEqual(restored[0]["source_id"], "t:1")

    def test_short_circled_footer_without_strong_pairing_stays_skipped(self):
        note = "① 注释原文"
        cases = {
            "no_marker": ("正文", (176, 934, 847, 953)),
            "different_marker": ("正文 $^{②}$", (176, 934, 847, 953)),
            "block_start_list": ("① 列表而非脚注", (176, 934, 847, 953)),
            "page_top": ("正文 $^{①}$", (176, 10, 847, 50)),
            "same_text_already_present": (note, (176, 934, 847, 953)),
        }
        for label, (body, bbox) in cases.items():
            with self.subTest(case=label):
                pages = content_list_to_pages([
                    blk("text", body, page=1),
                    blk("footer", note, page=1, bbox=bbox),
                ], doc_id="t")
                self.assertFalse([block for blocks in pages.values() for block in blocks
                                  if block["type"] == "page_footnote"
                                  and block["source_label"] == "footer"])

    def test_repeated_short_circled_footer_stays_skipped(self):
        pages = content_list_to_pages([
            blk("text", "第一页正文 $^{①}$", page=1),
            blk("text", "第二页正文 $^{①}$", page=2),
            blk("footer", "① 重复注文", page=1, bbox=(176, 934, 847, 953)),
            blk("footer", "① 重复注文", page=2, bbox=(176, 934, 847, 953)),
        ], doc_id="t")
        self.assertFalse([block for blocks in pages.values() for block in blocks
                          if block["source_label"] == "footer"])

    def test_short_footer_can_follow_unique_bottom_block_span(self):
        body = "页底长块的开头，包含足够的正文来说明它确实跨越页面。" * 3 + "末尾①"
        pages = content_list_to_pages([
            blk("text", body, page=1, bbox=(139, 700, 869, 876)),
            blk("text", "下一页正文", page=2),
            blk("footer", "① 下一页注文", page=2, bbox=(176, 934, 847, 953)),
        ], doc_id="t")
        restored = [block for block in pages["2"]
                    if block["source_label"] == "footer"]
        self.assertEqual(len(restored), 1)
        self.assertEqual(restored[0]["type"], "page_footnote")
        self.assertEqual(restored[0]["content"], "① 下一页注文")

    def test_short_footer_span_requires_long_unique_bottom_evidence(self):
        note = "① 下一页注文"
        long_ambiguous = "重复①的跨页长块，不能只凭下一页猜测。" * 3 + "再出现①"
        cases = {
            "short_bottom_block": ("页底短段①", (139, 700, 869, 876)),
            "repeated_same_marker": (long_ambiguous, (139, 700, 869, 876)),
            "not_bottom": ("页顶长块，缺少页底跨度证据。" * 4 + "末尾①",
                           (139, 10, 869, 100)),
        }
        for label, (body, bbox) in cases.items():
            with self.subTest(case=label):
                pages = content_list_to_pages([
                    blk("text", body, page=1, bbox=bbox),
                    blk("text", "下一页正文", page=2),
                    blk("footer", note, page=2, bbox=(176, 934, 847, 953)),
                ], doc_id="t")
                self.assertFalse([block for block in pages["2"]
                                  if block["source_label"] == "footer"])

    def test_long_footer_noise_is_not_promoted_to_body(self):
        credit = ("版权所有 侵权必究 本书由全国哲学社会科学基金重大项目资助出版 "
                  "责任编辑：张三 封面设计：李四 出版发行：某某出版社 地址：某市某路 "
                  "邮编：100000 印刷：某印刷厂 开本：16开 印张：32 字数：450千字 "
                  "版次：2024年第1版 书号：ISBN978-7-0000-0000-0 定价：45.00元")
        source = ("资料来源：《中国统计年鉴（2009）》《中国乡镇企业统计年鉴（2008）》"
                  "1997年以后为乡镇集体企业口径，2003、2004年为规模以上企业口径，"
                  "图4-5 1990—2006年乡镇企业吸纳就业及反哺社区情况。")
        for label, text in (("credit", credit), ("source", source)):
            with self.subTest(case=label):
                self.assertGreaterEqual(len(text), 80)
                pages = content_list_to_pages([
                    blk("footer", text, page=1, bbox=(176, 934, 847, 953)),
                ], doc_id="t")
                self.assertFalse(pages)

    def test_short_body_fragment_does_not_gain_long_footer_rescue(self):
        text = "这是一个像正文的短片段，虽然以句号结尾，但不足长文本救援的原有阈值。"
        self.assertLess(len(text), 80)
        pages = content_list_to_pages([
            blk("footer", text, page=1, bbox=(176, 934, 847, 953)),
        ], doc_id="t")
        self.assertFalse(pages)


class ChartAssetTest(unittest.TestCase):
    def test_chart_asset_and_caption_survive_with_source_ids(self):
        pages = content_list_to_pages([
            blk("chart", page=1, bbox=(181, 187, 827, 394),
                img_path="images/chart.jpg",
                chart_caption=["图3-11 实际的M2/GDP①"]),
        ], doc_id="t")
        self.assertEqual([block["type"] for block in pages["1"]],
                         ["image", "image_caption"])
        image, caption = pages["1"]
        self.assertEqual(image["source_id"], "t:0")
        self.assertEqual(caption["source_id"], "t:0.cap0")
        self.assertEqual(caption["content"], "图3-11 实际的M2/GDP①")
        self.assertEqual(image["source_label"], "chart")
        self.assertEqual(caption["source_label"], "chart")

    def test_chart_without_asset_or_caption_stays_skipped(self):
        pages = content_list_to_pages([
            blk("chart", page=1, chart_caption=[]),
            blk("chart", page=2, chart_caption=None),
        ], doc_id="t")
        self.assertFalse(pages)
class ContdReadingOrderTest(unittest.TestCase):
    def _run_with_model_pairs(self, source, raw_pairs, title_pairs=None):
        from stage2_hybrid import run_inference_hybrid
        from unittest.mock import patch

        candidates = [
            {"idx": index, "content": block["text"], "page": block["page_idx"] + 1,
             "bbox": ["0", "0", "100", "100"]}
            for index, block in enumerate(source)
        ]

        def one_chunk(items, chunk_size):
            return ([[0, 0]], [items]) if items else ([], [])

        raw_pairs = "\n".join(
            "<|src_id|>" + line for line in raw_pairs.splitlines() if line)
        with patch("stage2_hybrid.OpenAI"), patch(
                "stage2_hybrid.pi.filter_contd", return_value=candidates), patch(
                "stage2_hybrid.pi.adaptive_chunk", side_effect=one_chunk), patch(
                "stage2_hybrid.pi.extract_label2", return_value=title_pairs or []), patch(
                "stage2_hybrid._deepseek_generate", return_value=raw_pairs):
            return run_inference_hybrid(source, "t")

    def test_contd_rejects_crossing_independent_body_paragraph(self):
        source = [
            blk("text", "源段已经完整结束。", page=1),
            blk("text", "这是独立中段，不属于源段。", page=2),
            blk("text", "这是另一个新段。", page=3),
        ]
        blocks = self._run_with_model_pairs(source, "0<|tgt_id|>2")
        self.assertEqual([block["contd"] for block in blocks], [-1, -1, -1])

    def test_deferred_short_pair_revalidation_does_not_change_contd(self):
        source = [
            blk("text", "未完短句", page=1),
            blk("text", "这是独立中段，不属于源段。", page=2),
            blk("text", "这是另一个新段。", page=3),
        ]
        blocks = self._run_with_model_pairs(source, "0<|tgt_id|>2")
        self.assertEqual([block["contd"] for block in blocks], [-1, -1, -1])

    def test_short_pair_acceptance_unchanged(self):
        source = [
            blk("text", "未完短句", page=1),
            blk("text", "后续。", page=2),
            blk("text", "这是另一个新段。", page=3),
        ]
        blocks = self._run_with_model_pairs(source, "0<|tgt_id|>1")
        self.assertEqual([block["contd"] for block in blocks], [2, -1, -1])

    def test_contd_rejects_crossing_real_section_titles(self):
        source = [
            blk("text", "源段已经完整结束。", page=1),
            blk("title", "第四节 连续的历史", text_level=2, page=2),
            blk("title", "一 秦制的辉煌和暗淡", text_level=3, page=2),
            blk("text", "这是新一节的历史观段。", page=3),
        ]
        blocks = self._run_with_model_pairs(
            source, "0<|tgt_id|>3",
            title_pairs=[{"id": 1, "level": 2}, {"id": 2, "level": 3}])
        self.assertEqual([block["contd"] for block in blocks], [-1, -1, -1, -1])

    def test_stage2_numbered_text_source_heading_is_blocked(self):
        source = [
            blk("text", "源段已经完整结束。", page=1),
            blk("text", "第四节 连续的历史", text_level=2, page=2),
            blk("text", "这是新一节的历史观段。", page=3),
        ]
        blocks = self._run_with_model_pairs(
            source, "0<|tgt_id|>2", title_pairs=[{"id": 1, "level": 2}])
        self.assertEqual([block["contd"] for block in blocks], [-1, -1, -1])
        self.assertEqual(blocks[1]["source_label"], "text")

    def test_stage2_unnumbered_text_source_heading_is_blocked_when_structural(self):
        source = [
            blk("text", "源段已经完整结束。", page=1),
            blk("text", "余论", text_level=2, page=2),
            blk("text", "这是新一节的历史观段。", page=3),
        ]
        blocks = self._run_with_model_pairs(
            source, "0<|tgt_id|>2", title_pairs=[{"id": 1, "level": 2}])
        self.assertEqual([block["contd"] for block in blocks], [-1, -1, -1])
        self.assertEqual(blocks[1]["source_label"], "text")

    def test_contd_title_guard_preserves_body_text_and_special_chain(self):
        from popo.inference import independent_text_between
        blocks = [
            {"id": 1, "type": "text", "level": -1, "content": "源段"},
            {"id": 2, "type": "title", "level": -1, "content": "正文型短句"},
            {"id": 3, "type": "text", "level": -1, "content": "目标段"},
            {"id": 4, "type": "title", "level": 2, "content": "已被纳入续写链的标题"},
            {"id": 5, "type": "text", "level": -1, "content": "下一文本"},
        ]
        self.assertEqual(independent_text_between(blocks, 0, 2), [])
        self.assertEqual(independent_text_between(blocks, 2, 4, contd_targets={4}), [])

    def test_contd_missing_structural_title_level_is_not_heading(self):
        from popo.inference import independent_text_between
        blocks = [
            {"id": 1, "type": "text", "level": -1, "content": "源段"},
            {"id": 2, "type": "title", "level": -1, "title_level": None,
             "source_label": "text", "content": "没有结构性标题元数据的普通正文"},
            {"id": 3, "type": "text", "level": -1, "content": "目标段"},
        ]
        self.assertEqual(independent_text_between(blocks, 0, 2), [])

    def test_contd_symbol_only_title_level_is_not_real_heading(self):
        from popo.inference import independent_text_between
        blocks = [
            {"id": 1, "type": "text", "level": -1, "content": "源段"},
            {"id": 2, "type": "title", "level": -1, "title_level": 1,
             "source_label": "text", "content": "*"},
            {"id": 3, "type": "title", "level": -1, "title_level": 1,
             "source_label": "text", "content": "+"},
            {"id": 4, "type": "text", "level": -1, "content": "目标段"},
        ]
        self.assertEqual(independent_text_between(blocks, 0, 3), [])

    def test_contd_non_ascii_digit_only_title_is_not_real_heading(self):
        from popo.inference import independent_text_between
        blocks = [
            {"id": 1, "type": "text", "level": -1, "content": "源段"},
            {"id": 2, "type": "title", "level": -1, "title_level": 1,
             "source_label": "text", "content": "①"},
            {"id": 3, "type": "title", "level": -1, "title_level": 1,
             "source_label": "text", "content": "１２３"},
            {"id": 4, "type": "title", "level": -1, "title_level": 2,
             "source_label": "text", "content": "余"},
            {"id": 5, "type": "title", "level": -1, "title_level": 1,
             "source_label": "text", "content": "3"},
            {"id": 6, "type": "text", "level": -1, "content": "目标段"},
        ]
        self.assertEqual(independent_text_between(blocks, 0, 5), [4, 5])

    def test_rejected_pair_target_does_not_legalize_another_pair(self):
        source = [
            blk("text", "X 段已经完整结束。", page=1),
            blk("text", "D 是独立正文段。", page=2),
            blk("text", "A 段已经完整结束。", page=3),
            blk("text", "B 是独立正文段。", page=4),
            blk("text", "C 是另一个新段。", page=5),
        ]
        blocks = self._run_with_model_pairs(
            source, "0<|tgt_id|>3\n2<|tgt_id|>4")
        self.assertEqual([block["contd"] for block in blocks], [-1] * 5)

    def test_contd_chain_acceptance_does_not_depend_on_pair_order(self):
        source = [
            blk("text", "源段尚未结束", page=1),
            blk("text", "中间内容也并入该段", page=2),
            blk("text", "目标续文。", page=3),
            blk("text", "另一处回指。", page=4),
        ]
        blocks = self._run_with_model_pairs(
            source, "0<|tgt_id|>2\n3<|tgt_id|>1\n1<|tgt_id|>2")
        self.assertEqual([block["contd"] for block in blocks], [3, 3, -1, 2])

    def test_contd_rejects_out_of_range_target_and_logs_reason(self):
        source = [blk("text", "第一段尚未结束", page=1),
                  blk("text", "第二段是合法目标。", page=2)]
        with self.assertLogs("stage2_hybrid", level="INFO") as logs:
            blocks = self._run_with_model_pairs(source, "0<|tgt_id|>9")
        self.assertEqual([block["contd"] for block in blocks], [-1, -1])
        self.assertIn("非法", "\n".join(logs.output))
        self.assertIn("src_id': 0", "\n".join(logs.output))
        self.assertIn("tgt_id': 9", "\n".join(logs.output))

    def test_contd_rejects_out_of_range_source_and_logs_reason(self):
        source = [blk("text", "第一段尚未结束", page=1),
                  blk("text", "第二段是合法目标。", page=2)]
        with self.assertLogs("stage2_hybrid", level="INFO") as logs:
            blocks = self._run_with_model_pairs(source, "9<|tgt_id|>0")
        self.assertEqual([block["contd"] for block in blocks], [-1, -1])
        messages = "\n".join(logs.output)
        self.assertIn("非法", messages)
        self.assertIn("src_id': 9", messages)
        self.assertIn("tgt_id': 0", messages)

    def test_contd_rejects_negative_indices_and_logs_reason(self):
        source = [blk("text", "第一段尚未结束", page=1),
                  blk("text", "第二段是合法目标。", page=2)]
        with self.assertLogs("stage2_hybrid", level="INFO") as logs:
            blocks = self._run_with_model_pairs(source, "-2<|tgt_id|>0\n0<|tgt_id|>-1")
        self.assertEqual([block["contd"] for block in blocks], [-1, -1])
        messages = "\n".join(logs.output)
        self.assertIn("非法", messages)
        self.assertIn("src_id': -2", messages)
        self.assertIn("tgt_id': -1", messages)

    def test_contd_valid_backwards_and_self_pairs_are_unchanged(self):
        source = [
            blk("text", "第一块", page=1),
            blk("text", "第二块", page=2),
            blk("text", "第三块", page=3),
        ]
        blocks = self._run_with_model_pairs(source, "2<|tgt_id|>0\n1<|tgt_id|>1")
        self.assertEqual([block["contd"] for block in blocks], [-1, 2, 1])

    def test_contd_allows_direct_and_passive_note_continuation(self):
        direct = self._run_with_model_pairs([
            blk("text", "这句话还没有说完", page=1),
            blk("text", "下一页接着说完。", page=2),
        ], "0<|tgt_id|>1")
        self.assertEqual(direct[0]["contd"], 2)

        with_note = self._run_with_model_pairs([
            blk("text", "这句话还没有说完", page=1),
            blk("page_footnote", "① 页底注文。", page=1),
            blk("text", "下一页接着说完。", page=2),
        ], "0<|tgt_id|>2")
        self.assertEqual(with_note[0]["contd"], 3)

    def test_contd_keeps_intervening_block_that_joins_same_paragraph(self):
        source = [
            blk("text", "源段尚未结束", page=1),
            blk("text", "中间内容也并入该段", page=2),
            blk("text", "目标续文。", page=3),
            blk("text", "另一处回指。", page=4),
        ]
        blocks = self._run_with_model_pairs(
            source, "0<|tgt_id|>2\n1<|tgt_id|>2\n3<|tgt_id|>1")
        self.assertEqual([block["contd"] for block in blocks], [3, 3, -1, 2])

    def test_contd_rejects_forward_pair_outside_original_candidates(self):
        source = [
            blk("text", "The problem is magnified when the wealthy class defends its interests against the interests of the majority of voters.", page=52),
            blk("text", "The influence of money on politics is the scourge of most existing democracies.", page=53),
        ]
        with self.assertLogs("stage2_hybrid", level="INFO") as logs:
            blocks = self._run_with_model_pairs(source, "0<|tgt_id|>1")
        self.assertEqual([block["contd"] for block in blocks], [-1, -1])
        self.assertIn("不在原始候选", "\n".join(logs.output))

    def test_contd_rejects_same_page_note_pair_outside_original_candidates(self):
        source = [
            blk("text", "Allowing for outsized rewards at the top. $^{101}$", page=54),
            blk("text", "In any case, income inequality is not worrisome to the point that it threatens the democratic political system.", page=54),
        ]
        with self.assertLogs("stage2_hybrid", level="INFO") as logs:
            blocks = self._run_with_model_pairs(source, "0<|tgt_id|>1")
        self.assertEqual([block["contd"] for block in blocks], [-1, -1])
        self.assertIn("不在原始候选", "\n".join(logs.output))

    def test_complete_sentence_with_three_digit_note_is_not_contd_candidate(self):
        from popo.inference import filter_contd
        source = [
            blk("text", "The argument is complete. $^{111}$", page=58),
            blk("text", "But China and Singapore start another complete paragraph here.", page=59),
        ]
        blocks = [{**block, "content": block["text"], "page": block["page_idx"] + 1} for block in source]
        self.assertEqual(filter_contd(blocks), [])

    def test_contd_candidate_filter_keeps_unterminated_and_plain_numbers(self):
        from popo.inference import filter_contd, merge_rules
        source = [
            blk("text", "The argument is not complete, $^{111}$", page=58),
            blk("text", "and this sentence continues on the next page.", page=59),
        ]
        blocks = [{**block, "content": block["text"], "page": block["page_idx"] + 1} for block in source]
        self.assertEqual(len(filter_contd(blocks)), 2)
        self.assertTrue(merge_rules("The result is 111", "and the continuation follows"))


class NestedFootnoteTest(unittest.TestCase):
    def test_nested_notes_keep_type_index_and_parent(self):
        from popo.convert import _link_nested_footnotes
        source = [
            {"type": "image", "page_idx": 22, "bbox": [558, 73, 853, 299],
             "image_footnote": ["东武东间居赀不更睢", "瓦文"]},
            {"type": "table", "page_idx": 84, "bbox": [143, 343, 865, 874],
             "table_body": "<table/>", "table_footnote": ["数据来源"]},
        ]
        pages = content_list_to_pages(source, doc_id="t")
        blocks = [block for _, page in sorted(pages.items()) for block in page]
        for index, block in enumerate(blocks, 1):
            block.update(id=index, contd=-1, level=-1, image=-1)
        notes = blocks[1:3] + blocks[4:]
        self.assertEqual([block["type"] for block in blocks],
                         ["image", "image_footnote", "image_footnote", "table", "table_footnote"])
        self.assertEqual([block["source_id"] for block in notes],
                         ["t:0.fn0", "t:0.fn1", "t:1.fn0"])
        self.assertEqual([block["content"] for block in notes],
                         ["东武东间居赀不更睢", "瓦文", "数据来源"])
        self.assertEqual([block["source_label"] for block in notes],
                         ["image", "image", "table"])
        self.assertEqual(blocks[1]["bbox"], [0.558, 0.299, 0.853, 0.299])
        self.assertEqual(_link_nested_footnotes(blocks), {2, 3, 5})
        self.assertEqual([block["image"] for block in notes], [1, 1, 4])

    def test_nested_empty_or_unmatched_parent_does_not_link(self):
        from popo.convert import _link_nested_footnotes
        source = [
            {"type": "image", "page_idx": 0, "bbox": [10, 20, 90, 100],
             "image_footnote": []},
            {"type": "table", "page_idx": 0, "bbox": [10, 20, 90, 100],
             "table_body": "<table/>", "table_footnote": None},
        ]
        pages = content_list_to_pages(source, doc_id="t")
        self.assertEqual([block["type"] for block in pages["1"]], ["image", "table"])
        blocks = [
            {"id": 1, "type": "image", "source_id": "t:9", "image": -1},
            {"id": 3, "type": "image_footnote", "source_id": "t:8.fn0", "image": -1},
            {"id": 4, "type": "image_footnote", "source_id": "t:9.fn", "image": -1},
            {"id": 5, "type": "image_footnote", "source_id": "t:9.fn0x", "image": -1},
            {"id": 6, "type": "table_footnote", "source_id": "t:9.fn0", "image": -1},
        ]
        self.assertEqual(_link_nested_footnotes(blocks), set())
        self.assertEqual([block["image"] for block in blocks[1:]], [-1, -1, -1, -1])

    def test_inference_preserves_nested_parent_over_wrong_model_pair(self):
        from stage2_hybrid import run_inference_hybrid
        from unittest.mock import patch
        source = [
            {"type": "image", "page_idx": 0, "bbox": [10, 20, 90, 100]},
            {"type": "image", "page_idx": 0, "bbox": [110, 20, 190, 100],
             "image_footnote": ["张家山汉简"]},
        ]
        with patch("stage2_hybrid.OpenAI"), patch(
                "stage2_hybrid._deepseek_generate", return_value="2<|tgt_id|>0"):
            blocks = run_inference_hybrid(source, "t")
        self.assertEqual([block["type"] for block in blocks],
                         ["image", "image", "image_footnote"])
        self.assertEqual(blocks[-1]["source_id"], "t:1.fn0")
        self.assertEqual(blocks[-1]["image"], 2)

    def test_large_block_linking_preserves_nested_parent(self):
        from stage2_hybrid import run_inference_hybrid
        from unittest.mock import patch
        source = [
            {"type": "image", "page_idx": 0, "bbox": [10, 20, 90, 100]},
            {"type": "image", "page_idx": 0, "bbox": [110, 20, 190, 100],
             "image_footnote": ["张家山汉简"]},
        ]
        with patch("stage2_hybrid.OpenAI"), patch(
                "stage2_hybrid._deepseek_generate", return_value="2<|tgt_id|>0"), patch(
                "stage2_hybrid.pi.filter_image", return_value=([], {2: 0})):
            blocks = run_inference_hybrid(source, "t")
        self.assertEqual(blocks[-1]["type"], "image_footnote")
        self.assertEqual(blocks[-1]["source_id"], "t:1.fn0")
        self.assertEqual(blocks[-1]["image"], 2)


if __name__ == "__main__":
    unittest.main()
