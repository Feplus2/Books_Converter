# -*- coding: utf-8 -*-
"""_merge_broken_paragraphs 信号制合并回归（病例 018）。

运行：.venv/Scripts/python tests/test_stage3_merge.py
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from stage3_epub import (
    _merge_broken_paragraphs,
    _should_merge,
    _visible_text,
    _is_lone_math_para,
)

_MATH = ('<math alttext="{alt}" display="inline" '
         'xmlns="http://www.w3.org/1998/Math/MathML">'
         '<mrow><mi>x</mi></mrow></math>')
_LONG_ALT = (r"\int \mathrm{e}^{ax}\sin^n bx\mathrm{d}x = "
             r"\frac{1}{a^2 + b^2n^2}\mathrm{e}^{ax}\sin^{n-1}bx")


def merge(html):
    return _merge_broken_paragraphs(html)


class MergeBasicTest(unittest.TestCase):
    def test_plain_break_merged(self):
        html = ("<p>There are three hundred seats, and five</p>\n"
                "<p>hundred people are crammed into them</p>")
        out, n = merge(html)
        self.assertEqual(n, 1)
        self.assertIn("five hundred people", out)
        self.assertEqual(out.count("<p>"), 1)

    def test_inline_tag_paragraph_merged(self):
        """含内联标记的段落参与合并（旧 _BROKEN_P 的 [^<] 完全跳过）"""
        html = (f"<p>the value of {_MATH.format(alt='f(x)')} and the value "
                f"of its derivative</p>\n"
                "<p>are both strictly positive on the interval</p>")
        out, n = merge(html)
        self.assertEqual(n, 1)
        self.assertIn("derivative are", out)

    def test_terminal_p1_not_merged(self):
        html = ("<p>他说完了整句话，这是一个足够长的段落，超过二十五字。</p>\n"
                "<p>这是一个新的段落，长度足够超过三十个字的限制，不会被合并掉的。</p>")
        out, n = merge(html)
        self.assertEqual(n, 0)
        self.assertEqual(out.count("<p>"), 2)

    def test_lowercase_signal_overrides_terminal(self):
        """p1 句点收尾但 p2 小写起首 → 续行强信号，合并"""
        html = ("<p>他说完了整句话，这是一个足够长的段落，超过二十五字。</p>\n"
                "<p>and then he left the room without saying a word</p>")
        out, n = merge(html)
        self.assertEqual(n, 1)

    def test_short_p2_fragment_merged(self):
        html = ("<p>这是一个完整的长段落，前面有足够多的文字内容，结尾正常。</p>\n"
                "<p>续。</p>")
        out, n = merge(html)
        self.assertEqual(n, 1)


class JoinSpacingTest(unittest.TestCase):
    def test_hyphen_dehyphenation(self):
        """英文断词：去连字符直拼（ar- + chaeology → archaeology）"""
        html = ("<p>this, and not the much debated and widely cited ar-</p>\n"
                "<p>chaeology of discursive formations</p>")
        out, _ = merge(html)
        self.assertIn("archaeology", out)
        self.assertNotIn("ar- chaeology", out)

    def test_ascii_space_join(self):
        """英-英词边界补空格"""
        html = ("<p>There are three hundred seats, and five</p>\n"
                "<p>hundred people</p>")
        out, _ = merge(html)
        self.assertIn("five hundred", out)

    def test_question_mark_cross_page_join_adds_space(self):
        from stage3_epub import _dehyphen_join, _render_popo_body, _visible_text
        left = "Where were you in my childhood, Oliver?"
        right = "which was yet another way of asking."
        self.assertEqual(
            _dehyphen_join(left, right),
            "Where were you in my childhood, Oliver? which was yet another way of asking.")
        blocks = [
            {"id": 998, "type": "text", "content": left,
             "bbox": [0.196, 0.8, 0.943, 0.891], "source_label": "text",
             "source_id": "fixture:998", "title_level": None, "page": 144,
             "contd": -1, "level": -1, "image": -1},
            {"id": 999, "type": "text", "content": right,
             "bbox": [0.196, 0.103, 0.946, 0.402], "source_label": "text",
             "source_id": "fixture:999", "title_level": None, "page": 146,
             "contd": -1, "level": -1, "image": -1},
        ]
        rendered = "".join(part for unit in _render_popo_body(
            blocks, [], 144, 146, False, "T") for part in unit["parts"])
        self.assertIn("Oliver? which", _visible_text(rendered))
        self.assertEqual(_dehyphen_join("说完？", "下一页"), "说完？下一页")

    def test_sentence_numeric_sup_join_preserves_word_boundary(self):
        from stage3_epub import (_convert_latex_sup, _dehyphen_join,
                                 _mathmlify, _render_popo_body, _visible_text)
        cases = [
            ("The new outlook has been termed “compassionate meritocracy.” $^{7}$",
             "Such debates over political merit have a long history in China.", "7", "Such"),
            ("The quite different tasks of politics can only be solved by violence.” $^{38}$",
             "In short, politics is the art of compromise.", "38", "In"),
        ]
        for source, following, marker, word in cases:
            with self.subTest(marker=marker):
                converted = _mathmlify(_convert_latex_sup(source))
                joined = _dehyphen_join(converted, following)
                self.assertIn(marker + " " + word, _visible_text(joined))
                if marker != "38":
                    continue
                blocks = [
                    {"id": 1, "type": "text", "content": source,
                     "page": 91, "level": -1, "contd": 2},
                    {"id": 2, "type": "text", "content": following,
                     "page": 92, "level": -1, "contd": -1},
                ]
                rendered = "".join(part for unit in _render_popo_body(
                    blocks, [], 91, 92, False, "T") for part in unit["parts"])
                self.assertIn(marker + " " + word, _visible_text(rendered))

    def test_ordinal_sup_join_does_not_add_space(self):
        from stage3_epub import _dehyphen_join
        self.assertEqual(_dehyphen_join("21<sup>st</sup>", "Century"),
                         "21<sup>st</sup>Century")

    def test_cjk_direct_join(self):
        """中文片段直拼，不补空格"""
        html = ("<p>这一段话在页末被扫描仪硬生生地截断了没有说完的话很多</p>\n"
                "<p>下一页继续讲完。</p>")
        out, _ = merge(html)
        self.assertIn("很多下一页", out)


class FormulaExceptionTest(unittest.TestCase):
    def test_lone_math_p2_not_merged(self):
        """后接 display 公式块不合并：p1 多为公式引导语（高等数学实测 1953 处）"""
        html = ("<p>由牛顿-莱布尼茨公式可以得到如下所示的重要结果与推论公式</p>\n"
                f"<p>{_MATH.format(alt=_LONG_ALT)}</p>")
        out, n = merge(html)
        self.assertEqual(n, 0)
        self.assertEqual(out.count("<p>"), 2)

    def test_lone_math_with_number_prefix_not_merged(self):
        """带编号的孤公式段（"(1) <math>…</math>"）同样豁免"""
        html = ("<p>于是我们得到下面的计算公式与相应的结果表达式如下所示</p>\n"
                f"<p>(1) {_MATH.format(alt=_LONG_ALT)}</p>")
        out, n = merge(html)
        self.assertEqual(n, 0)

    def test_lone_math_p1_not_merged(self):
        """p1 是孤公式段时不吞并后续行文（"其中 x 为…"说明句，实测 637 处）"""
        html = (f"<p>{_MATH.format(alt=_LONG_ALT)}</p>\n"
                "<p>其中 x 为常数，下同。</p>")
        out, n = merge(html)
        self.assertEqual(n, 0)

    def test_raw_dollar_lone_math_not_merged(self):
        """裸 $$…$$（mathmlify 失败退化 / 直喂原文）同样认作孤公式段"""
        html = (r"<p>于是我们得到下面的重要极限结果与相应的计算公式如下</p>" + "\n"
                r"<p>$$ \lim_{x\to\infty} \frac{1}{x} = 0 $$</p>")
        out, n = merge(html)
        self.assertEqual(n, 0)
        self.assertTrue(_is_lone_math_para(r"$$ x^2 + y^2 = z^2 $$"))
        self.assertTrue(_is_lone_math_para('(2) <code class="latex">x^2</code>'))
        self.assertFalse(_is_lone_math_para(r"$$ x^2 $$ 成立"))

    def test_math_with_narrative_not_exempt(self):
        """含叙述字的公式段不是公式块，正常参与合并"""
        html = (f"<p>{_MATH.format(alt='x=1')} "
                f"成立时我们有如下结论与推导过程需要继续展开说明和讨论</p>\n"
                "<p>并且进一步可以得到更多结果。</p>")
        self.assertFalse(_is_lone_math_para(_MATH.format(alt='x=1') + " 成立时我们有结论"))
        out, n = merge(html)
        self.assertEqual(n, 1)


class GuardTest(unittest.TestCase):
    def test_footnote_end_guard(self):
        html = ("<p>正文中被截断的长句子需要足够多的文字内容来避免标题的判定①</p>\n"
                "<p>and the continuation follows here</p>")
        out, n = merge(html)
        self.assertEqual(n, 0)

    def test_numeric_sup_end_guard(self):
        from stage3_epub import _rule_merge_ok
        source = "这是一段包含充分文字并且已经结束的陈述。"
        for marker in (" $^{41}$", " <sup>41</sup>", " $^{22}$"):
            with self.subTest(marker=marker):
                target = "and the next paragraph starts with lowercase text"
                self.assertFalse(_should_merge(source + marker, target))
                self.assertFalse(_rule_merge_ok(source + marker, target, 121, 121))
                self.assertFalse(_rule_merge_ok(source + marker, target, 121, 120))

    def test_numeric_sup_end_guard_supports_english_sentence_period(self):
        from stage3_epub import _rule_merge_ok
        source = "The level of corruption remained the highest. $^{60}$"
        target = "The solution seems obvious and it is a new paragraph."
        self.assertFalse(_should_merge(source, target))
        self.assertFalse(_rule_merge_ok(source, target, 135, 135))
        self.assertFalse(_rule_merge_ok(source, target, 136, 135))

    def test_numeric_sup_end_guard_supports_mathml_english_period(self):
        from stage3_epub import _mathmlify, _rule_merge_ok
        source = _mathmlify("The level of corruption remained the highest. $^{60}$")
        target = "The solution seems obvious and it is a new paragraph."
        self.assertFalse(_should_merge(source, target))
        self.assertFalse(_rule_merge_ok(source, target, 135, 135))
        self.assertFalse(_rule_merge_ok(source, target, 136, 135))

    def test_numeric_sup_end_guard_supports_three_digits(self):
        from stage3_epub import _mathmlify, _rule_merge_ok
        target = "More commonly, perhaps, this is another independent paragraph."
        sources = [
            "The argument is complete. $^{111}$",
            "The argument is complete. <sup>111</sup>",
            _mathmlify("The argument is complete. $^{111}$"),
        ]
        for source in sources:
            with self.subTest(source=source[-120:]):
                self.assertFalse(_should_merge(source, target))
                self.assertFalse(_rule_merge_ok(source, target, 62, 61))
                self.assertFalse(_rule_merge_ok(source, target, 61, 61))

    def test_numeric_sup_guard_keeps_four_digits_and_declared_contd(self):
        source = "The argument has not ended. $^{1234}$"
        self.assertTrue(_should_merge(source, "and the continuation follows"))
        from stage3_epub import _render_popo_body
        blocks = [
            {"id": 1, "type": "text", "content": "A complete statement. $^{111}$",
             "page": 58, "level": -1, "contd": 2},
            {"id": 2, "type": "text", "content": "But this is a declared continuation.",
             "page": 58, "level": -1, "contd": -1},
        ]
        out = "".join(part for unit in _render_popo_body(blocks, [], 1, 999, False, "T")
                      for part in unit["parts"])
        self.assertEqual(out.count("<p>"), 1)
        self.assertIn("<sup>111</sup>", out)
        self.assertIn("But this is a declared continuation.", out)

    def test_numeric_sup_guard_keeps_formula_and_plain_digits(self):
        for source in ("这里给出一个尚未结束的公式 $x^{2}$ 后续还要继续说明其几何意义",
                       "这里是一段具有充分长度且尚未结束的普通数字，年份为2022",
                       "这里是一段具有充分长度且尚未结束的普通编号，序号为41"):
            with self.subTest(source=source):
                self.assertTrue(_should_merge(source, "and the continuation follows here"))

    def test_numbered_short_p2_guard(self):
        html = ("<p>上面这些习题的完整内容都在这里列出来了请大家认真作答</p>\n"
                "<p>2. 求下列极限</p>")
        out, n = merge(html)
        self.assertEqual(n, 0)

    def test_heading_p1_guard(self):
        html = ("<p>第一章 函数与极限</p>\n<p>设有两个映射</p>")
        out, n = merge(html)
        self.assertEqual(n, 0)

    def test_heading_p2_guard(self):
        """p2 是短标题行时不合并（防章标题被吞进段落）"""
        html = ("<p>存在，那么此极限 k 是割线斜率的极限，也就是切线的斜率在内</p>\n"
                "<p>第二章 导数与微分</p>")
        out, n = merge(html)
        self.assertEqual(n, 0)

    def test_toc_line_p2_guard(self):
        """目录条目行（小写起首但含连续大写）不享受小写豁免"""
        html = ("<p>Introduction: Arnold I. Davidson</p>\n"
                "<p>one 7 JANUARY 1976</p>")
        out, n = merge(html)
        self.assertEqual(n, 0)

    def test_short_p1_gate(self):
        """p1 极短且无标点收尾 → 页码/星标碎片，不并"""
        for p1 in ("xxiii", "*", "定义", "图1-23"):
            html = f"<p>{p1}</p>\n<p>and a lowercase continuation that follows here</p>"
            out, n = merge(html)
            self.assertEqual(n, 0, p1)

    def test_short_p1_sentence_punct_not_gated(self):
        """p1 极短但以句末点收尾时不触发碎片闸（用户裁定口径：拦'无标点'）"""
        html = ("<p>他走了。</p>\n<p>and then she also left the room quietly</p>")
        out, n = merge(html)
        self.assertEqual(n, 1)

    def test_caption_class_hard_boundary(self):
        """带 class 的段（no_indent 图注 / footnote）不参与合并也不被跨过"""
        html = ("<p>正文段落在这里被截断没有句末标点因此需要继续下去才行</p>\n"
                '<p class="no_indent"><small>图1-23 函数图像</small></p>\n'
                "<p>and continues here with more text to follow</p>")
        out, n = merge(html)
        self.assertEqual(n, 0)
        self.assertIn('<p class="no_indent">', out)

    def test_chain_limit(self):
        """无标点短行排的防过度合并兜底：链长限 _MERGE_CHAIN_MAX"""
        frag = "and the row continues onward with enough words here"
        html = "<p>" + "</p>\n<p>".join(
            ["The first line starts the sequence without ending"] + [frag] * 8
        ) + "</p>"
        out, n = merge(html)
        # 链满 6 次后从第 7 段起开新累积段，再并 1 次：共 7 次、2 段
        self.assertEqual(n, 7)
        self.assertEqual(out.count("<p>"), 2)

    def test_non_adjacent_not_merged(self):
        """中间隔标题 → 硬边界"""
        html = ("<p>这一段在节标题前被截断了没有说完的话</p>\n"
                "<h3>小节标题</h3>\n"
                "<p>and continues after the heading here</p>")
        out, n = merge(html)
        self.assertEqual(n, 0)

    def test_heading_tag_not_swallowed(self):
        """标题标签原样保留、不被并进相邻段落；疑似标题段不作累积头
        （病例019 排查锁回归：合并永不跨 h 标签边界）"""
        html = ("<p>上一段在标题前的话没有说完</p>\n"
                "<h2>第三节 函数的极限</h2>\n"
                "<p>映射是现代数学中的一个基本概念而函数是微积分的研究对象</p>\n"
                "<p>第一节 映射与函数</p>\n"
                "<p>本节主要介绍映射函数及有关概念函数的性质与运算等</p>")
        out, n = merge(html)
        self.assertEqual(n, 0)
        self.assertIn("<h2>第三节 函数的极限</h2>", out)
        self.assertIn("<p>第一节 映射与函数</p>", out)


class TocLookupTest(unittest.TestCase):
    def test_fullwidth_slash_page_stripped(self):
        """目录条目展示文本剥'标题／页码'尾巴（病例019：扫描本自制书签形态）"""
        from stage3_epub import _build_toc_lookup, _enrich_title
        lookup = _build_toc_lookup(
            [{"text": "第一章 函数与极限／1", "level": 1, "page": 16}])
        self.assertEqual(_enrich_title("第一章", lookup), "第一章 函数与极限")


class VisibleTextTest(unittest.TestCase):
    def test_entity_unescaped(self):
        self.assertEqual(_visible_text("a &gt; b"), "a > b")

    def test_tags_stripped(self):
        # MathML 的 token 文本（<mi>x</mi>）属可见文本，参与信号判定
        self.assertEqual(
            _visible_text(f"值 {_MATH.format(alt='x')} <sup>①</sup>"),
            "值 x ①")


class DividerDedupSameKindTest(unittest.TestCase):
    """divider 判重只许同 kind 合并（病例 028 续·BAC：
    'PART III' 分区页被包含判重误并进标题以 'Part III: The Dance' 收尾的
    ch14——章被改名、分区页消失）"""

    def _render(self, blocks):
        from stage3_epub import _render_popo_body
        toc = [{"text": "Part I", "level": 1, "page": None},
               {"text": "Chapter 1: Run", "level": 2, "page": None}]
        return _render_popo_body(blocks, [], 1, 99, False, "Test Book",
                                 toc_entries=toc)

    def test_chapter_ending_with_part_word_not_swallowed(self):
        blocks = [
            {"id": 1, "type": "title", "content": "Chapter 13: Colorblind",
             "page": 10, "level": 2},
            {"id": 2, "type": "text", "content": "ch13 正文第一段。",
             "page": 10, "level": -1},
            {"id": 3, "type": "title",
             "content": "Chapter 14: A Young Man’s Long, Awkward, Occasionally "
                        "Tragic, and Frequently Humiliating Education in Affairs "
                        "of the Heart, Part III: The Dance",
             "page": 12, "level": 2},
            {"id": 4, "type": "text", "content": "ch14 正文。",
             "page": 12, "level": -1},
            {"id": 5, "type": "title", "content": "PART III",
             "page": 14, "level": 1},
            {"id": 6, "type": "text", "content": "Part III 分隔页后正文。",
             "page": 15, "level": -1},
        ]
        units = self._render(blocks)
        kinds = [(u["kind"], u["title"]) for u in units]
        self.assertTrue(
            any(k == "chapter" and t.startswith("Chapter 14") for k, t in kinds),
            f"ch14 丢失或被改名: {kinds}")
        self.assertTrue(
            any(k == "divider" and t == "PART III" for k, t in kinds),
            f"PART III 未独立成编: {kinds}")

    def test_divider_dedup_same_kind_still_merges(self):
        """正例：divider←divider 的相似合并保持（'Part II: 权利变动' 后紧跟
        碎片 '权利变动' → 合并，标题保留长形态）"""
        blocks = [
            {"id": 1, "type": "title", "content": "Part II: 权利变动",
             "page": 10, "level": 1},
            {"id": 2, "type": "title", "content": "权利变动",
             "page": 11, "level": 1},
            {"id": 3, "type": "text", "content": "正文。",
             "page": 12, "level": -1},
        ]
        units = self._render(blocks)
        dividers = [u for u in units if u["kind"] == "divider"]
        self.assertEqual(len(dividers), 1,
                         f"碎片 divider 未合并: {[u['title'] for u in units]}")
        self.assertEqual(dividers[0]["title"], "Part II: 权利变动")


class TitleDisplayTagStripTest(unittest.TestCase):
    """标题显示层剥 HTML 标签（病例 031：'第二章 土耳其<sub>：</sub>地缘…'
    不能挂进章题/nav）"""

    def test_sub_tag_stripped_from_title_display(self):
        from stage3_epub import _render_popo_body
        blocks = [
            {"id": 1, "type": "title",
             "content": "第二章 土耳其<sub>：</sub>地缘格局重构中的“土耳其症候”",
             "page": 5, "level": 2},
            {"id": 2, "type": "text", "content": "正文段落。", "page": 5, "level": -1},
        ]
        units = _render_popo_body(blocks, [], 1, 99, False, "T")
        titles = [u["title"] for u in units]
        self.assertTrue(any("<sub>" not in t and "土耳其：" in t for t in titles),
                        f"标签未剥除: {titles}")



class JapaneseContinuationTest(unittest.TestCase):
    """伊豆の踊子实测：日文竖排/跨页断句、跨块断引必须拼回（2026-10-31 开发者验收发现）。"""

    def test_short_continuation_with_ideographic_comma_merged(self):
        html = ("<p>彼は言った、</p>\n"
                "<p>「そうですか」と少女は答えた。</p>")
        out, n = _merge_broken_paragraphs(html)
        self.assertEqual(n, 1)
        self.assertIn("言った、「そうですか」", out)
        self.assertEqual(out.count("<p>"), 1)

    def test_unclosed_quote_merged(self):
        html = ("<p>「そうでしょう。それくらいのことは知っていました</p>\n"
                "<p>が、わたしは知らなかった。</p>")
        out, n = _merge_broken_paragraphs(html)
        self.assertEqual(n, 1)
        self.assertIn("知っていましたが、", out)

    def test_closed_dialogue_not_merged(self):
        html = ("<p>「そうでしょう。」</p>\n"
                "<p>「わたしは知りません。」</p>")
        out, n = _merge_broken_paragraphs(html)
        self.assertEqual(n, 0)
        self.assertEqual(out.count("<p>"), 2)

    def test_same_page_rule_merge_for_comma_and_quote(self):
        from stage3_epub import _rule_merge_ok
        self.assertTrue(_rule_merge_ok("彼は言った、", "「そうですか」", 10, 10))
        self.assertTrue(_rule_merge_ok("「そうでしょう。", "それくらいのこと", 10, 10))
        self.assertFalse(_rule_merge_ok("「そうでしょう。」", "「わたしは知りません。」", 10, 10))

    def test_popo_body_merges_split_japanese(self):
        from stage3_epub import _render_popo_body
        blocks = [
            {"id": 1, "type": "title", "content": "第一章", "page": 1, "level": 1},
            {"id": 2, "type": "text", "content": "彼は言った、", "page": 2, "level": -1},
            {"id": 3, "type": "text", "content": "「そうですか」と答えた。", "page": 2, "level": -1},
        ]
        units = _render_popo_body(blocks, [], 1, 99, False, "T")
        joined = "".join(part for u in units for part in (u.get("parts") or []))
        self.assertIn("言った、「そうですか」", joined)


def _render_blocks(*blocks):
    """popo blocks → 渲染出的 parts 拼接串（contd 表征测试共用）。"""
    from stage3_epub import _render_popo_body
    units = _render_popo_body(list(blocks), [], 1, 999, False, "T")
    return "".join(part for u in units for part in (u.get("parts") or []))


def _para(block_id, page, content, contd=-1):
    return {"id": block_id, "type": "text", "content": content,
            "page": page, "level": -1, "contd": contd}


class StaleQuoteGuardTest(unittest.TestCase):
    def test_stale_open_parenthesis_does_not_swallow_completed_blocks(self):
        out = _render_blocks(
            _para(930, 274, "Take the example of sexuality (the famous controls represent this aspect of disciplinary control of sexuality. But because it also has procreative effects, sexuality exists at the point", contd=931),
            _para(931, 275, "where body and population meet. And so it is a matter for discipline, but also a matter for regularization."),
            _para(932, 275, "It is, I think, the privileged position it occupies between organism and population. Medicine therefore has both disciplinary and regulatory effects."),
            _para(933, 275, "In more general terms still, we can say that there is one element that will circulate between the disciplinary and the regulatory. The element", contd=934),
            _para(934, 276, "that circulates between the two is the norm. It covers the whole surface that lies between body and population."),
            _para(935, 276, "We are, then, in a power that has taken control of both the body and life."),
        )
        self.assertEqual(out.count("<p>"), 4, out)
        for prefix in (
                "<p>Take the example of sexuality",
                "<p>It is, I think, the privileged position",
                "<p>In more general terms still",
                "<p>We are, then, in a power"):
            self.assertIn(prefix, out)
        self.assertIn("sexuality exists at the point where body and population meet", out)
        self.assertIn("The element that circulates between the two is the norm", out)

    def test_latest_unclosed_quote_keeps_same_page_bridge(self):
        out = _render_blocks(
            _para(1, 1, "「そうでしょう。"),
            _para(2, 1, "それくらいのことは知っていました"),
        )
        self.assertEqual(out.count("<p>"), 1, out)

    def test_stale_curly_quote_keeps_legacy_bridge(self):
        out = _render_blocks(
            _para(1, 1, "The narrator opens “a quotation", contd=2),
            _para(2, 1, "and completes this sentence."),
            _para(3, 1, "and the quotation continues in the next block."),
        )
        self.assertEqual(out.count("<p>"), 1, out)

    def test_latest_unclosed_parenthesis_keeps_same_page_bridge(self):
        out = _render_blocks(
            _para(1, 1, "(This sentence is complete but its parenthesis remains open."),
            _para(2, 1, "and this sentence continues within the same parenthesis.)"),
        )
        self.assertEqual(out.count("<p>"), 1, out)

    def test_multiblock_parenthesis_may_split_without_losing_text(self):
        out = _render_blocks(
            _para(1, 1, "The discourse begins (with a long explanation", contd=2),
            _para(2, 1, "and this sentence is locally complete."),
            _para(3, 1, "and the closing parenthesis arrives later.)"),
        )
        self.assertEqual(out.count("<p>"), 2, out)
        self.assertEqual(out.count("and the closing parenthesis arrives later."), 1)
        self.assertIn("and this sentence is locally complete.</p>", out)
        self.assertIn("<p>and the closing parenthesis arrives later.)</p>", out)

    def test_stale_quote_guard_does_not_change_cross_page_bridge(self):
        out = _render_blocks(
            _para(1, 1, "A sentence opens (without closing the parenthesis", contd=2),
            _para(2, 2, "and this sentence is now complete."),
            _para(3, 3, "A new sentence follows after a page turn."),
        )
        self.assertEqual(out.count("<p>"), 1, out)


class ColonIndentGuardTest(unittest.TestCase):
    def test_same_page_colon_preserves_indented_quote(self):
        cases = [
            ("王莽下诏他的治国纲领曰：", "古者设庐井八家。",
             [0.133, 0.4, 0.9, 0.5], [0.183, 0.54, 0.91, 0.8]),
            ("Discourse does not simply express social relations:",
             "Discourse battle and not discourse reflection.",
             [0.143, 0.25, 0.94, 0.47], [0.178, 0.49, 0.92, 0.67]),
        ]
        for source, target, source_bbox, target_bbox in cases:
            with self.subTest(source=source):
                first = _para(1, 1, source)
                second = _para(2, 1, target)
                first["bbox"] = source_bbox
                second["bbox"] = target_bbox
                out = _render_blocks(first, second)
                self.assertEqual(out.count("<p>"), 2, out)
                self.assertNotIn(source + target, out)

    def test_same_page_colon_keeps_small_indent_continuation(self):
        first = _para(1, 1, "这些情况试述如下：")
        second = _para(2, 1, "第一，继续展开具体内容。")
        first["bbox"] = [0.139, 0.2, 0.9, 0.3]
        second["bbox"] = [0.139, 0.31, 0.9, 0.5]
        out = _render_blocks(first, second)
        self.assertEqual(out.count("<p>"), 1, out)

    def test_nonpositive_title_bbox_is_used_for_colon_continuation(self):
        previous = _para(1, 1, "“前一段正文有未闭合引号，章题碎片仍会接在后面")
        previous["bbox"] = [0.099, 0.104, 0.878, 0.339]
        first = {"id": 2, "type": "title", "content": "周秦之变：",
                 "page": 1, "level": -1, "contd": -1,
                 "bbox": [0.374, 0.215, 0.62, 0.257]}
        second = _para(3, 1, "从族群社会到编户齐民（下）")
        second["bbox"] = [0.193, 0.27, 0.764, 0.308]
        out = _render_blocks(previous, first, second)
        self.assertEqual(out.count("<p>"), 1, out)

    def test_colon_indent_guard_preserves_old_behavior_without_bbox(self):
        out = _render_blocks(
            _para(1, 1, "这里没有几何信息："),
            _para(2, 1, "缺省坐标时仍按旧规则续写。"),
        )
        self.assertEqual(out.count("<p>"), 1, out)

    def test_other_continuation_punctuation_is_not_affected(self):
        first = _para(1, 1, "他转过身来，")
        second = _para(2, 1, "看着窗外的雨。")
        first["bbox"] = [0.1, 0.2, 0.9, 0.3]
        second["bbox"] = [0.2, 0.31, 0.9, 0.5]
        out = _render_blocks(first, second)
        self.assertEqual(out.count("<p>"), 1, out)


    def test_front_pages_preserve_indented_quote_without_binding(self):
        from stage3_epub import _render_pages_html
        pages = {1: [
            {"type": "text", "text": "“Although this strategic model keeps an opening quote unclosed",
             "bbox": [71, 541, 894, 907]},
            {"type": "text", "text": "Discourse does not simply express social relations:",
             "bbox": [143, 255, 945, 472]},
            {"type": "text", "text": "Discourse battle and not discourse reflection.",
             "bbox": [178, 498, 920, 669]},
        ]}
        out = _render_pages_html(1, 1, pages, "", set(), False)
        self.assertEqual(out.count("<p>"), 2, out)

    def test_front_pages_preserve_indented_quote_with_binding(self):
        from stage3_epub import _prepare_footnote_bindings, _render_pages_html
        source = "他说①："
        target = "古者设庐井八家。"
        popo = [
            {"id": 1, "type": "text", "content": source, "page": 1},
            {"id": 2, "type": "text", "content": target, "page": 1},
            {"id": 3, "type": "page_footnote", "content": "① 注文。", "page": 1},
        ]
        state = _prepare_footnote_bindings({"bindings": [{
            "marker_block_id": 1, "marker": "①", "note_block_id": 3,
            "confidence": "high", "evidence": {"kind": "numbering"},
        }]}, popo)
        self.assertIsNotNone(state)
        pages = {1: [
            {"type": "text", "text": source, "_popo_id": 1,
             "bbox": [0.133, 0.4, 0.9, 0.5]},
            {"type": "text", "text": target, "_popo_id": 2,
             "bbox": [0.183, 0.54, 0.91, 0.8]},
        ]}
        out = _render_pages_html(1, 1, pages, "", set(), False, None,
                                 True, "", state)
        self.assertEqual(out.count("<p>"), 2, out)
        self.assertEqual(out.count('<p class="footnote"'), 1, out)

    def test_front_pages_keep_small_indent_colon_continuation(self):
        from stage3_epub import _render_pages_html
        pages = {1: [
            {"type": "text", "text": "这些情况试述如下：",
             "bbox": [0.139, 0.2, 0.9, 0.3]},
            {"type": "text", "text": "第一，继续展开具体内容。",
             "bbox": [0.139, 0.31, 0.9, 0.5]},
        ]}
        out = _render_pages_html(1, 1, pages, "", set(), False)
        self.assertEqual(out.count("<p>"), 1, out)


class ContdChainRenderTest(unittest.TestCase):
    """contd 续写链的**渲染表征**（2026-11-05 Task 3）。

    这里钉住的是"当前渲染会怎么做"，不是"理想行为"：

    - 目标块直连（阅读序相邻）→ contd 合并生效；
    - 中间只隔 page_footnote（跨页脚注）→ contd 合并仍生效；
    - 中间隔 image（源段被 flush_para 收束）→ **当前不合并**，两段各自成段
      （readability_scan(checks=["contd_chain"]) 把这种声明报成 blocked）；
    - contd 指向不存在的块 → **当前不崩**，两段各自成段（报 dangling）。

    改这些断言前先改渲染实现与本测试的意图说明，别只改期望值。
    """

    def test_direct_target_is_merged(self):
        out = _render_blocks(
            _para(1, 2, "他转过身来，看着窗外的雨", contd=2),
            _para(2, 2, "一直下到天亮。"),
        )
        self.assertEqual(out.count("<p>"), 1)
        self.assertIn("窗外的雨一直下到天亮。", out)

    def test_page_footnote_gap_still_merged(self):
        out = _render_blocks(
            _para(1, 2, "他转过身来，看着窗外的雨", contd=3),
            {"id": 2, "type": "page_footnote", "content": "① 注文。",
             "page": 2, "level": -1, "contd": -1},
            _para(3, 3, "一直下到天亮。"),
        )
        self.assertEqual(out.count("<p>"), 1)
        self.assertIn("窗外的雨一直下到天亮。", out)

    def test_image_gap_not_merged_current_behaviour(self):
        out = _render_blocks(
            _para(1, 2, "他转过身来，看着窗外的雨", contd=3),
            {"id": 2, "type": "image", "content": "", "page": 2, "level": -1,
             "contd": -1},
            _para(3, 3, "一直下到天亮。"),
        )
        self.assertEqual(out.count("<p>"), 2)
        self.assertIn("<p>他转过身来，看着窗外的雨</p>", out)
        self.assertIn("<p>一直下到天亮。</p>", out)

    def test_real_contd_keeps_image_inside_paragraph(self):
        import tempfile
        from pathlib import Path
        from PIL import Image
        from stage3_epub import _render_popo_body
        with tempfile.TemporaryDirectory() as tmp:
            Image.new("RGB", (4, 4), "white").save(Path(tmp) / "plate.png")
            blocks = [
                _para(1, 2, "他在中央领导集体的小范围内提出了以苏为鉴的思想，他所作", contd=3),
                {"id": 2, "type": "image", "source_id": "x:0", "content": "",
                 "page": 2, "level": -1, "contd": -1},
                _para(3, 3, "的《论十大关系》的讲话，集全党智慧之大成，具有长远的指导意义。"),
                {"id": 4, "type": "image_caption", "image": 2, "content": "工作人员合影",
                 "page": 3, "level": -1, "contd": -1},
            ]
            out = "".join(
                part for unit in _render_popo_body(
                    blocks, [{"img_path": "images/plate.png"}], 1, 999, False, "T",
                    images_dir=tmp)
                for part in unit["parts"])
        self.assertEqual(out.count("<p>"), 1)
        self.assertLess(out.index("他所作"), out.index("<img"))
        self.assertLess(out.index("<img"), out.index('class="caption"><small>工作人员合影'))
        self.assertLess(out.index('class="caption"><small>工作人员合影'), out.index("的《论十大关系》"))
        self.assertIn('class="caption"><small>工作人员合影', out)

    def test_abbreviated_zhouli_continuation_keeps_image_inline(self):
        import tempfile
        from pathlib import Path
        from PIL import Image
        from stage3_epub import _render_popo_body
        with tempfile.TemporaryDirectory() as tmp:
            Image.new("RGB", (4, 4), "white").save(Path(tmp) / "plate.png")
            blocks = [
                _para(1, 109, "而且秦陵逾（周）制违（周）", contd=3),
                {"id": 2, "type": "image", "source_id": "x:0", "content": "",
                 "page": 110, "level": -1, "contd": -1},
                _para(3, 110, "礼其来已久，未封诸侯时已逾公制，封公之后更逾越天子规格，可见其不臣之心。"),
                {"id": 4, "type": "image_caption", "image": 2,
                 "content": "人殉之最：秦景公墓（秦公一号大墓）",
                 "page": 110, "level": -1, "contd": -1},
            ]
            out = "".join(
                part for unit in _render_popo_body(
                    blocks, [{"img_path": "images/plate.png"}], 1, 999, False, "T",
                    images_dir=tmp)
                for part in unit["parts"])
        self.assertEqual(out.count("<p>"), 1)
        self.assertIn("逾（周）制违（周）<img", out)
        self.assertIn("礼其来已久", out)
        self.assertIn('class="caption"><small>人殉之最', out)

    def test_parenthetical_suffix_does_not_merge_unrelated_paragraph(self):
        import tempfile
        from pathlib import Path
        from PIL import Image
        from stage3_epub import _render_popo_body
        for suffix in ("（周）", "（秦）"):
            with self.subTest(suffix=suffix), tempfile.TemporaryDirectory() as tmp:
                Image.new("RGB", (4, 4), "white").save(Path(tmp) / "plate.png")
                blocks = [
                    _para(1, 2, "这段文字以朝代简称收尾但后面并非周礼续词" + suffix, contd=3),
                    {"id": 2, "type": "image", "source_id": "x:0", "content": "",
                     "page": 2, "level": -1, "contd": -1},
                    _para(3, 3, "这是一个完全独立的新段落，后面还有足够多的叙述内容，不应拼接。"),
                ]
                out = "".join(
                    part for unit in _render_popo_body(
                        blocks, [{"img_path": "images/plate.png"}], 1, 999, False, "T",
                        images_dir=tmp)
                    for part in unit["parts"])
            self.assertEqual(out.count("<p>"), 2)

    def test_consecutive_images_keep_shared_continuation(self):
        import tempfile
        from pathlib import Path
        from PIL import Image
        from stage3_epub import _render_popo_body
        with tempfile.TemporaryDirectory() as tmp:
            Image.new("RGB", (4, 4), "white").save(Path(tmp) / "left.png")
            Image.new("RGB", (4, 4), "white").save(Path(tmp) / "right.png")
            blocks = [
                _para(62, 22, "因此，秦汉史研究的史料基本上不太依靠所谓的珍本、善本、孤本、稿本这一类的文献，除非专门做版本校勘，而且版本目录学和史学根", contd=66),
                {"id": 63, "type": "image", "asset": "left.png", "content": "",
                 "page": 23, "level": -1, "contd": -1},
                {"id": 64, "type": "image", "asset": "right.png", "content": "",
                 "page": 23, "level": -1, "contd": -1},
                {"id": 65, "type": "image_caption", "image": 63,
                 "content": "睡虎地秦简", "page": 23, "level": -1, "contd": -1},
                _para(66, 23, "本就是两种学问。秦汉史的新材料主要在于地下的材料。应该说这些年来地下的考古挖掘屡次有很惊人的发现，而且往往是一次发现就相当于以前所有发现的总和。"),
            ]
            out = "".join(
                part for unit in _render_popo_body(
                    blocks, [], 1, 999, False, "T", images_dir=tmp, workdir=tmp)
                for part in unit["parts"])
        self.assertEqual(out.count("<p>"), 1)
        self.assertIn("史学根", out)
        self.assertIn("本就是两种学问", out)
        self.assertIn('class="caption"><small>睡虎地秦简', out)

    def test_complete_sentence_still_breaks_at_image(self):
        import tempfile
        from pathlib import Path
        from PIL import Image
        from stage3_epub import _render_popo_body
        with tempfile.TemporaryDirectory() as tmp:
            Image.new("RGB", (4, 4), "white").save(Path(tmp) / "plate.png")
            blocks = [
                _para(1, 2, "这个句子已经完整。", contd=3),
                {"id": 2, "type": "image", "source_id": "x:0", "content": "",
                 "page": 2, "level": -1, "contd": -1},
                _para(3, 3, "这里是另一个独立段落，不应与前面的完整句子直接拼接。"),
            ]
            out = "".join(
                part for unit in _render_popo_body(
                    blocks, [{"img_path": "images/plate.png"}], 1, 999, False, "T",
                    images_dir=tmp)
                for part in unit["parts"])
        self.assertIn("<p>这个句子已经完整。</p><img", out)
        self.assertIn("<p>这里是另一个独立段落", out)

    def test_nested_image_footnote_follows_its_image(self):
        import tempfile
        from pathlib import Path
        from PIL import Image
        from stage3_epub import _render_popo_body
        with tempfile.TemporaryDirectory() as tmp:
            Image.new("RGB", (4, 4), "white").save(Path(tmp) / "plate.png")
            blocks = [
                {"id": 1, "type": "image", "source_id": "x:0", "content": "",
                 "page": 1, "level": -1, "contd": -1},
                {"id": 2, "type": "image_footnote", "image": 1,
                 "content": "张家山汉简", "page": 1, "level": -1, "contd": -1},
                _para(3, 1, "这里是图片之后的独立正文段落。"),
            ]
            out = "".join(
                part for unit in _render_popo_body(
                    blocks, [{"img_path": "images/plate.png"}], 1, 999, False, "T",
                    images_dir=tmp)
                for part in unit["parts"])
        self.assertLess(out.index("<img"), out.index("张家山汉简"))
        self.assertLess(out.index("张家山汉简"), out.index("这里是图片之后"))
        self.assertIn('class="no_indent"', out)

    def test_inline_image_footnote_precedes_following_text(self):
        import tempfile
        from pathlib import Path
        from PIL import Image
        from stage3_epub import _render_popo_body
        with tempfile.TemporaryDirectory() as tmp:
            Image.new("RGB", (4, 4), "white").save(Path(tmp) / "plate.png")
            blocks = [
                _para(1, 1, "他在中央领导集体的小范围内提出了以苏为鉴的思想，他所作", contd=3),
                {"id": 2, "type": "image", "source_id": "x:0", "content": "",
                 "page": 2, "level": -1, "contd": -1},
                {"id": 4, "type": "image_footnote", "image": 2,
                 "source_id": "x:0.fn0", "content": "图下说明",
                 "page": 2, "level": -1, "contd": -1},
                _para(3, 2, "的《论十大关系》的讲话，集全党智慧之大成，具有长远的指导意义。"),
            ]
            out = "".join(
                part for unit in _render_popo_body(
                    blocks, [{"img_path": "images/plate.png"}], 1, 999, False, "T",
                    images_dir=tmp)
                for part in unit["parts"])
        self.assertIn("<p>他在中央领导集体的小范围内提出了以苏为鉴的思想，他所作</p><img", out)
        self.assertIn('<p class="no_indent"><small>图下说明</small></p><p>的《论十大关系》的讲话，集全党智慧之大成，具有长远的指导意义。</p>', out)

    def test_image_before_first_paragraph_stays_element(self):
        import tempfile
        from pathlib import Path
        from PIL import Image
        from stage3_epub import _render_popo_body
        with tempfile.TemporaryDirectory() as tmp:
            Image.new("RGB", (4, 4), "white").save(Path(tmp) / "plate.png")
            blocks = [
                {"id": 1, "type": "image", "source_id": "x:0", "content": "",
                 "page": 1, "level": -1, "contd": -1},
                _para(2, 2, "他转过身来，看着窗外的雨", contd=3),
                _para(3, 3, "一直下到天亮。"),
            ]
            out = "".join(
                part for unit in _render_popo_body(
                    blocks, [{"img_path": "images/plate.png"}], 1, 999, False, "T",
                    images_dir=tmp)
                for part in unit["parts"])
        self.assertTrue(out.startswith("<img"))
        self.assertIn("<p>他转过身来，看着窗外的雨一直下到天亮。</p>", out)

    def test_image_hyphen_does_not_force_bad_word_join(self):
        import tempfile
        from pathlib import Path
        from PIL import Image
        from stage3_epub import _render_popo_body
        with tempfile.TemporaryDirectory() as tmp:
            Image.new("RGB", (4, 4), "white").save(Path(tmp) / "plate.png")
            blocks = [
                _para(1, 2, "This is a longer example that ends with lay-", contd=3),
                {"id": 2, "type": "image", "source_id": "x:0", "content": "",
                 "page": 2, "level": -1, "contd": -1},
                _para(3, 3, "out of the model town, with an independent following sentence."),
            ]
            out = "".join(
                part for unit in _render_popo_body(
                    blocks, [{"img_path": "images/plate.png"}], 1, 999, False, "T",
                    images_dir=tmp)
                for part in unit["parts"])
        self.assertNotIn("<p>This is a longer example that ends with lay-out", out)
        self.assertIn("<p>out of the model town", out)

    def test_dangling_contd_does_not_crash(self):
        out = _render_blocks(
            _para(1, 2, "他转过身来，看着窗外的雨", contd=99),
            _para(2, 3, "一直下到天亮。"),
        )
        self.assertEqual(out.count("<p>"), 2)
        self.assertIn("<p>一直下到天亮。</p>", out)

    def test_middle_target_joins_chain(self):
        """中间块自己也是 contd 目标（有别的块指向它）→ 它并入源段，三块仍成一段。"""
        out = _render_blocks(
            _para(1, 2, "他转过身来", contd=3),
            _para(2, 2, "看着窗外的雨", contd=3),
            _para(3, 3, "一直下到天亮。"),
            _para(4, 4, "这是另外一段与前半句无关的长文字，用来验证回指不会破坏已有的续写链。",
                  contd=2),
        )
        self.assertIn("他转过身来看着窗外的雨一直下到天亮。", out)
        self.assertEqual(out.count("<p>"), 2)

    def test_bare_text_between_breaks_chain_current_behaviour(self):
        """中间裸 text 块（渲染不会回捞）→ 目标会接到**它**后面（当前行为）。

        readability_scan(checks=["contd_chain"]) 把这种声明报成 blocked：声明说"源块续写到
        目标块"，实际拼接的伙伴却是中间块。
        """
        out = _render_blocks(
            _para(1, 2, "他转过身来", contd=3),
            _para(2, 2, "看着窗外的雨"),
            _para(3, 3, "一直下到天亮。"),
        )
        self.assertEqual(out.count("<p>"), 2)
        self.assertIn("<p>他转过身来</p>", out)
        self.assertIn("<p>看着窗外的雨一直下到天亮。</p>", out)

    def test_intermediate_text_recovered_by_rule_merge(self):
        """中间块被 `_rule_merge_ok` 回捞 → 目标仍并入源段（qinhan 2333 形态）。

        源块以「——」收尾（非句末），中间子标题因此被判给同一段；scanner 不能报 blocked。
        """
        out = _render_blocks(
            _para(1, 485, "而魏晋以降各代的公私借贷利率则大大高于此数，这又表现为——",
                  contd=3),
            _para(2, 486, "（3）信贷资本向经营资本转化的趋势。"),
            _para(3, 486,
                  "封建经济中的高利贷与近代金融资本在经济职能上的根本区别在于利率水平。"),
        )
        self.assertEqual(out.count("<p>"), 1)
        self.assertIn("这又表现为——（3）信贷资本向经营资本转化的趋势。", out)

    def test_styled_blocks_render_into_container_not_paragraph(self):
        """style 块走风格容器：contd 的段落拼接不执行（defend 829 形态，当前行为）。"""
        out = _render_blocks(
            {"id": 1, "type": "text", "content": "during the", "page": 238,
             "level": -1, "contd": 2, "style": "epigraph",
             "style_group": "ch-10-ten"},
            {"id": 2, "type": "text", "content": "Revolution: Sieyès.",
             "page": 238, "level": -1, "contd": -1, "style": "epigraph",
             "style_group": "ch-10-ten"},
        )
        self.assertIn('class="epigraph"', out)
        self.assertIn('class="epigraph-line">during the</p>', out)
        self.assertIn('class="epigraph-line">Revolution: Sieyès.</p>', out)
        self.assertNotIn("during theRevolution", out)

    def test_missing_asset_image_vanishes_from_html(self):
        """无资产时 image 块在 HTML 里完全消失——第二遍合并会跨越它（未建模范围）。

        `readability_scan(contd_chain)` 仍把 image/table 当硬边界（以**有资产**的产物为
        准）；这条钉住"无资产渲染"与"有资产产物"的差异，别把无资产跑出来的结构当真相。
        """
        from stage3_epub import _merge_broken_paragraphs
        out = _render_blocks(
            _para(1, 2, "而且这句话其实还没有说完因为后面还有很长的一段话要继续往下讲",
                  contd=3),
            {"id": 2, "type": "image", "content": "", "page": 2, "level": -1,
             "contd": -1},
            _para(3, 3, "一直下到天亮。"),
        )
        self.assertNotIn("<img", out)
        self.assertEqual(out.count("<p>"), 2)
        merged, n_merged = _merge_broken_paragraphs(out)
        self.assertEqual(n_merged, 1)
        self.assertEqual(merged.count("<p>"), 1)


class DialogueBoundaryTest(unittest.TestCase):
    def test_complete_sentence_new_quote_paragraph_does_not_merge(self):
        from stage3_epub import _rule_merge_ok
        p1 = '“Narrative ends along."'
        p2 = '"He snaps his fingers."'
        self.assertFalse(_should_merge(p1, p2))

    def test_rule_merge_ok_complete_sentence_new_quote_does_not_merge(self):
        from stage3_epub import _rule_merge_ok
        p1 = '“Narrative ends along."'
        p2 = '"He snaps his fingers."'
        self.assertFalse(_rule_merge_ok(p1, p2, 205, 205))
        self.assertFalse(_rule_merge_ok(p1, p2, 206, 205))

    def test_complete_sentence_new_quote_paragraph_does_not_merge_in_html(self):
        html = '<p>“Narrative ends along."</p>\n<p>"He snaps his fingers."</p>'
        out, n = merge(html)
        self.assertEqual(n, 0)
        self.assertEqual(out.count("<p>"), 2)

    def test_complete_dialogue_with_curly_close_does_not_merge_next_page(self):
        from stage3_epub import _rule_merge_ok
        p1 = "“好的，”王岐山说，“有你的支持，我将重组粤海。”"
        p2 = "王岐山然后回到发布会向媒体宣布，对朱镕基的报道有误，粤海集团的重组将按计划进行。"
        self.assertFalse(_should_merge(p1, p2))
        self.assertFalse(_rule_merge_ok(p1, p2, 68, 67))
        html = f"<p>{p1}</p>\n<p>{p2}</p>"
        out, n = merge(html)
        self.assertEqual(n, 0)
        self.assertEqual(out.count("<p>"), 2)
        self.assertTrue(_should_merge("“好的，”王岐山说，“有你的支持，", p2))

    def test_mixed_quote_before_note_does_not_swallow_new_paragraphs(self):
        """病例240：弯开引号后以直引号＋注号闭合，不能永久当作断引。"""
        from stage3_epub import _rule_merge_ok
        p1 = ('The problem is not just lack of time: as Jason Brennan puts it, '
              '“citizens are rationally ignorant. However, when you realize that '
              'your vote makes no difference, you probably decide not to bother."42 '
              'In short, voters lack the motivation to improve their political competence.')
        p2 = ('Even if voters had the time, they would be subject to biases: '
              '“organizations are better than individuals when they avoid errors.” '
              'Kahneman does not say this, but the voting booth seems almost designed '
              'to maximize irrational decision making.')
        p3 = 'Given that most voters lack the time, this is another indented paragraph.'
        for source, target in ((p1, p2), (p1 + ' ' + p2, p3)):
            self.assertFalse(_should_merge(source, target))
            self.assertFalse(_rule_merge_ok(source, target, 39, 38))
        html = f'<p>{p1}</p>\n<p>{p2}</p>\n<p>{p3}</p>'
        out, n = merge(html)
        self.assertEqual(n, 0)
        self.assertEqual(out.count('<p>'), 3)

    def test_unfinished_mixed_quote_without_note_still_merges(self):
        p1 = '“He said "hello and then he left'
        p2 = 'e nun te pagamo."'
        self.assertTrue(_should_merge(p1, p2))

    def test_unfinished_quote_continuation_still_merges(self):
        from stage3_epub import _rule_merge_ok
        p1 = '“ciai messo l\'acqua'
        p2 = 'e nun te pagamo."'
        self.assertTrue(_should_merge(p1, p2))
        self.assertTrue(_rule_merge_ok(p1, p2, 187, 187))
        self.assertTrue(_rule_merge_ok(p1, p2, 188, 187))

    def test_mixed_single_quote_before_period_preserves_real_boundaries(self):
        from stage3_epub import _rule_merge_ok
        p1 = ("They offer a blend of acceptable carvings and rubbish as "
              "‘genuine antiques'. The whole trade is practised as a game.")
        p2 = "The saddest cases are the diplomats who avoid the local community."
        p3 = "Far more interesting were the young French community."
        self.assertFalse(_should_merge(p1, p2))
        self.assertFalse(_rule_merge_ok(p1, p2, 23, 22))
        self.assertFalse(_rule_merge_ok(p2, p3, 23, 23))
        out = _render_blocks(_para(64, 22, p1), _para(65, 23, p2),
                             _para(66, 23, p3))
        self.assertEqual(out, f"<p>{p1}</p><p>{p2}</p><p>{p3}</p>")

    def test_unfinished_single_quote_after_sentence_still_merges(self):
        from stage3_epub import _rule_merge_ok
        p1 = "He described them as ‘genuine antiques and said the trade was a game."
        p2 = "The quotation continues on the next page."
        self.assertTrue(_should_merge(p1, p2))
        self.assertTrue(_rule_merge_ok(p1, p2, 23, 22))
        out = _render_blocks(_para(1, 22, p1), _para(2, 23, p2))
        self.assertEqual(out.count("<p>"), 1)

    def test_possessive_apostrophe_does_not_close_unfinished_single_quote(self):
        from stage3_epub import _has_unclosed_quote, _rule_merge_ok
        p1 = "He said ‘the sellers' offers were unreasonable."
        p2 = "The rest of his statement continues here."
        self.assertTrue(_has_unclosed_quote(p1))
        self.assertTrue(_should_merge(p1, p2))
        self.assertTrue(_rule_merge_ok(p1, p2, 24, 23))


class IndentedSourceLineGroupTest(unittest.TestCase):
    """病例292：有明确几何证据的诗行不被同页自动规则吞并。"""

    @staticmethod
    def _text(block_id, content, bbox, contd=-1):
        return {"id": block_id, "type": "text", "content": content,
                "bbox": bbox, "source_label": "text",
                "source_id": f"fixture:{block_id}", "page": 219,
                "contd": contd, "level": -1, "title_level": None, "image": -1}

    def _verse_blocks(self):
        return [
            self._text(1573, "The narrative closes softly,",
                       [0.058, 0.099, 0.854, 0.299]),
            self._text(1574, "Chiagneva sempe ca durmeva sola,",
                       [0.105, 0.323, 0.547, 0.345]),
            self._text(1575, "mo dorme co' li muorte accompagnata.",
                       [0.105, 0.348, 0.603, 0.37]),
            self._text(1576, "She always wept because she slept alone,",
                       [0.105, 0.397, 0.613, 0.418]),
            self._text(1577, "Now she sleeps among the dead.",
                       [0.105, 0.421, 0.518, 0.443]),
            self._text(1578, "I can still hear the voices.",
                       [0.058, 0.471, 0.854, 0.593]),
        ]

    def test_indented_comma_lines_keep_source_block_boundaries(self):
        out = _render_blocks(*self._verse_blocks())
        self.assertEqual(out.count("<p>"), 6, out)
        self.assertIn("<p>The narrative closes softly,</p>", out)
        for text in (
                "Chiagneva sempe ca durmeva sola,",
                "mo dorme co' li muorte accompagnata.",
                "She always wept because she slept alone,",
                "Now she sleeps among the dead."):
            self.assertIn(f"<p>{text}</p>", out)
        self.assertNotIn("softly,Chiagneva", out)
        self.assertNotIn("sola,mo", out)
        self.assertNotIn("alone,Now", out)

    def test_indented_lines_without_comma_keep_source_boundaries(self):
        out = _render_blocks(
            self._text(1267, "The prose introduction ends,",
                       [0.058, 0.099, 0.854, 0.299]),
            self._text(1268, "Guido, vorrei che tu e Lapo ed io",
                       [0.101, 0.765, 0.524, 0.788]),
            self._text(1269, "fossimo presi per incantamento,",
                       [0.101, 0.79, 0.513, 0.813]),
            self._text(1270, "e messi ad un vascel, ch'ad ogni vento",
                       [0.101, 0.816, 0.582, 0.838]),
            self._text(1271, "per mare andasse a voler vostro e mio.",
                       [0.101, 0.841, 0.585, 0.863]),
            self._text(1272, "The prose continues here.",
                       [0.058, 0.89, 0.854, 0.98]))
        self.assertEqual(out.count("<p>"), 6, out)
        self.assertIn("<p>Guido, vorrei che tu e Lapo ed io</p>", out)
        self.assertIn("<p>e messi ad un vascel, ch'ad ogni vento</p>", out)
        self.assertIn("<p>per mare andasse a voler vostro e mio.</p>", out)

    def test_line_group_without_geometry_keeps_legacy_merging(self):
        blocks = self._verse_blocks()
        for block in blocks:
            block.pop("bbox")
        out = _render_blocks(*blocks)
        self.assertEqual(out.count("<p>"), 3, out)

    def test_line_group_without_indent_keeps_legacy_merging(self):
        blocks = self._verse_blocks()
        for block in blocks:
            block["bbox"][0] = 0.058
        out = _render_blocks(*blocks)
        self.assertEqual(out.count("<p>"), 3, out)

    def test_cjk_semicolon_list_is_out_of_scope(self):
        out = _render_blocks(
            self._text(1, "·加强农业的地位，增加农业收入；",
                       [0.121, 0.369, 0.394, 0.385]),
            self._text(2, "·继续实行积极的财政政策，加速社会固定资产投资；",
                       [0.121, 0.397, 0.536, 0.412]),
            self._text(3, "·刺激消费需求，提高人民生活水平；推进国有企业改革；",
                       [0.121, 0.424, 0.571, 0.439]),
            self._text(4, "后续正文。", [0.058, 0.48, 0.854, 0.593]))
        self.assertEqual(
            out,
            "<p>·加强农业的地位，增加农业收入；·继续实行积极的财政政策，加速社会固定资产投资；"
            "·刺激消费需求，提高人民生活水平；推进国有企业改革；后续正文。</p>")

    def test_colon_and_unclosed_quote_bridges_are_unchanged(self):
        colon = _render_blocks(
            self._text(1, "The narrative introduces a note,",
                       [0.058, 0.099, 0.854, 0.299]),
            self._text(2, "Then I rewrote it:", [0.105, 0.323, 0.547, 0.345]),
            self._text(3, "Please don't avoid me.", [0.105, 0.348, 0.603, 0.37]),
            self._text(4, "Your silence is killing me.", [0.105, 0.397, 0.613, 0.418]))
        self.assertIn("Then I rewrote it:Please don't avoid me.", colon)
        quote = _render_blocks(
            self._text(1, "The narrative introduces a song,",
                       [0.058, 0.099, 0.854, 0.299]),
            self._text(2, "“ciai messo l'acqua", [0.105, 0.323, 0.547, 0.345]),
            self._text(3, "e nun te pagamo,", [0.105, 0.348, 0.603, 0.37]),
            self._text(4, "What do we care", [0.105, 0.397, 0.613, 0.418]))
        self.assertIn("“ciai messo l'acqua e nun te pagamo,", quote)

    def test_declared_contd_still_merges_within_indented_lines(self):
        out = _render_blocks(
            self._text(1, "First line,", [0.105, 0.323, 0.547, 0.345], contd=2),
            self._text(2, "second line,", [0.105, 0.348, 0.603, 0.37]),
            self._text(3, "third line.", [0.105, 0.397, 0.613, 0.418]))
        self.assertEqual(out, "<p>First line,second line,third line.</p>")


class BibliographicLabelBoundaryTest(unittest.TestCase):
    """病例314：仅原页已证的两个CIP标签保持独立段，不改其它段界。"""

    @staticmethod
    def _source(block_id, text, bbox):
        return {"type": "text", "text": text, "bbox": bbox, "page_idx": 4,
                "id": block_id, "contd": -1, "level": -1}

    def test_real_cip_labels_keep_source_paragraphs(self):
        from stage3_epub import _render_pages_html
        pages = {5: [
            self._source(11, "Library of Congress Cataloging-in-Publication Data",
                         [278, 337, 721, 357]),
            self._source(12, "Bell, Daniel (Daniel A.), 1964–\nThe China model : political meritocracy and the limits of democracy / Daniel A. Bell.",
                         [292, 367, 709, 424]),
            self._source(15, "3. Political leadership—China. 4. Elite (Social sciences)—Political activity—China. 5. Democracy—China. 6. China—Politics and government—1976–2002. 7. China—Politics and government—2002–I. Title.\nJQ1516.B45 2015\n306.20951—dc23 2014044502",
                         [167, 504, 834, 600]),
            self._source(16, "British Library Cataloging-in-Publication Data is available\nThis book has been composed in Electra LT Std\nPrinted on acid-free paper. ∞\nPrinted in the United States of America",
                         [253, 611, 748, 720]),
        ]}
        out = _render_pages_html(5, 5, pages, "", set(), merge=True)
        self.assertEqual(out.count("<p>"), 4, out)
        self.assertIn("<p>Library of Congress Cataloging-in-Publication Data</p>", out)
        self.assertIn("<p>Bell, Daniel (Daniel A.), 1964–", out)
        self.assertIn("<p>British Library Cataloging-in-Publication Data is available", out)

    def test_address_continuation_still_merges(self):
        from stage3_epub import _render_pages_html
        pages = {5: [
            self._source(9, "Copyright © 2015 by Princeton University Press\nPublished by Princeton University Press, 41 William Street,\nPrinceton, New Jersey 08540\nIn the United Kingdom: Princeton University Press, 6 Oxford Street,\nWoodstock, Oxfordshire OX20 1TW",
                         [183, 129, 820, 219]),
            self._source(10, "press.princeton.edu\nJacket photograph: A general view of the closing session.",
                         [167, 232, 834, 327]),
        ]}
        out = _render_pages_html(5, 5, pages, "", set(), merge=True)
        self.assertEqual(out.count("<p>"), 1, out)
        self.assertIn("Woodstock, Oxfordshire OX20 1TW press.princeton.edu", out)

    def test_near_label_does_not_activate_guard(self):
        self.assertTrue(_should_merge(
            "Library of Congress Cataloging-in-Publication Data Supplement",
            "Bell, Daniel (Daniel A.), 1964–"))

    def test_cip_label_is_not_a_continuation_target(self):
        from stage3_epub import _render_popo_body
        blocks = [
            {"id": 11, "type": "text", "content": "Library of Congress Cataloging-in-Publication Data",
             "bbox": [0.278, 0.337, 0.721, 0.357], "source_label": "text",
             "source_id": "fixture:11", "page": 5, "contd": 12, "level": -1},
            {"id": 12, "type": "text", "content": "Bell, Daniel (Daniel A.), 1964–\nThe China model : political meritocracy and the limits of democracy / Daniel A. Bell.",
             "bbox": [0.292, 0.367, 0.709, 0.424], "source_label": "text",
             "source_id": "fixture:12", "page": 5, "contd": -1, "level": -1},
            {"id": 15, "type": "text", "content": "JQ1516.B45 2015\n306.20951—dc23 2014044502",
             "bbox": [0.167, 0.504, 0.834, 0.600], "source_label": "text",
             "source_id": "fixture:15", "page": 5, "contd": 16, "level": -1},
            {"id": 16, "type": "text", "content": "British Library Cataloging-in-Publication Data is available",
             "bbox": [0.253, 0.611, 0.748, 0.720], "source_label": "text",
             "source_id": "fixture:16", "page": 5, "contd": -1, "level": -1},
        ]
        units = _render_popo_body(blocks, [], 1, 99, False, "T")
        out = "".join(part for unit in units for part in unit["parts"])
        self.assertIn("<p>Library of Congress Cataloging-in-Publication Data</p>", out)
        self.assertIn("<p>Bell, Daniel (Daniel A.), 1964–\nThe China model : political meritocracy and the limits of democracy / Daniel A. Bell.</p>", out)
        self.assertIn("<p>British Library Cataloging-in-Publication Data is available</p>", out)
        self.assertEqual(out.count("<p>"), 4, out)

    def test_explicit_contd_still_controls_merge(self):
        from stage3_epub import _render_popo_body
        blocks = [
            {"id": 1, "type": "text", "content": "An introductory sentence,",
             "bbox": [0.1, 0.1, 0.8, 0.2], "source_label": "text",
             "source_id": "fixture:1", "page": 5, "contd": 2, "level": -1},
            {"id": 2, "type": "text", "content": "continued here.",
             "bbox": [0.1, 0.2, 0.8, 0.3], "source_label": "text",
             "source_id": "fixture:2", "page": 5, "contd": -1, "level": -1},
        ]
        units = _render_popo_body(blocks, [], 1, 99, False, "T")
        out = "".join(part for unit in units for part in unit["parts"])
        self.assertIn("An introductory sentence,continued here.", out)
        self.assertEqual(out.count("<p>"), 1, out)


class ExplicitNotesTextBoundaryTest(unittest.TestCase):
    """病例317：显式Notes中的编号text注文不被自动合并。"""

    @staticmethod
    def _real_blocks():
        return [
            {"id": 712, "type": "text",
             "content": "37. Philippe Schmitter argues that political leaders in democratic societies have come to be viewed as living off politics rather than for politics, thus contributing to a sharp decline in the prestige of and trust in politicians. See Schmitter, “Reflections on Political Meritocracy: Its Manipulation and Transformation,\" in The East Asian Challenge for Democracy.",
             "bbox": [0.142, 0.819, 0.859, 0.875], "source_label": "text",
             "source_id": "fixture:1310", "page": 235, "contd": -1, "level": -1,
             "image": -1},
            {"id": 713, "type": "text",
             "content": "38. All quotations are from the English translation of Weber's lecture: http://anthropos-lab.net/wp/wp-content/uploads/2011/12/Weber-Politics-as-a-Vocation.pdf. I stick to male pronouns here because Weber probably had male politicians in mind.",
             "bbox": [0.133, 0.136, 0.852, 0.19], "source_label": "text",
             "source_id": "fixture:1314", "page": 236, "contd": -1, "level": -1,
             "image": -1},
            {"id": 714, "type": "text",
             "content": "39. Similarly, it is a mistake to think that all business organizations require the same types of leaders. Even within the same industry, different companies have different cultures and histories that require different abilities. For example, star analysts who switch from one Wall Street investment bank to another often suffer an immediate and lasting decline in performance because their earlier excellence depended heavily on their former firms' organizational cultures and networks. Boris Groysberg, Chasing Stars: The Myth of Talent and the Portability of Performance (Princeton, N.J.: Princeton University Press, 2010).",
             "bbox": [0.133, 0.19, 0.854, 0.334], "source_label": "text",
             "source_id": "fixture:1315", "page": 236, "contd": -1, "level": -1,
             "image": -1},
        ]

    def test_numbered_text_notes_keep_boundaries_only_in_explicit_notes(self):
        from stage3_epub import _render_popo_body
        units = _render_popo_body(self._real_blocks(), [], 1, 999, False, "T",
                                  preserve_notes_order=True)
        out = "".join(part for unit in units for part in unit["parts"])
        self.assertEqual(out.count("<p>"), 3, out)
        for number in (37, 38, 39):
            self.assertIn(f"<p>{number}. ", out)
        units = _render_popo_body(self._real_blocks(), [], 1, 999, False, "T")
        ordinary = "".join(part for unit in units for part in unit["parts"])
        self.assertEqual(ordinary.count("<p>"), 1, ordinary)

    def test_explicit_contd_still_merges_inside_explicit_notes(self):
        from stage3_epub import _render_popo_body
        blocks = [
            _para(712, 235, "37. A source note that continues", contd=713),
            _para(713, 236, "without a new note number."),
        ]
        units = _render_popo_body(blocks, [], 1, 999, False, "T",
                                  preserve_notes_order=True)
        out = "".join(part for unit in units for part in unit["parts"])
        self.assertEqual(out.count("<p>"), 1, out)
        self.assertIn("37. A source note that continues without a new note number.", out)


class IndexSourceBlockBoundaryTest(unittest.TestCase):
    """病例320：显式索引范围保留独立源块，显式contd仍可合并。"""

    @staticmethod
    def _book(blocks, start=323, end=325):
        import json
        import tempfile
        from pathlib import Path
        from stage3_export import build_units
        with tempfile.TemporaryDirectory(prefix="index-blocks-") as td:
            work = Path(td)
            structure = {
                "engine": "hybrid", "metadata": {"title": "Index", "language": "en"},
                "front_matter": [], "body": [], "noise_ranges": [], "toc_entries": [],
                "back_matter": [{"type": "index", "label": "INDEX",
                                 "page_start": start, "page_end": end, "keep": True}],
                "popo_blocks_file": "popo_blocks.json",
            }
            (work / "structure.json").write_text(
                json.dumps(structure, ensure_ascii=False), encoding="utf-8")
            (work / "popo_blocks.json").write_text(
                json.dumps(blocks, ensure_ascii=False), encoding="utf-8")
            units = build_units(work, use_translations=False, zh_override=False)
            return [part for unit in units if unit.get("matter") == "back"
                    for part in unit.get("parts", [])]

    def test_index_text_blocks_do_not_auto_merge(self):
        blocks = [
            _para(1632, 324, "citizenship, 21, 22, 36, 46–50, 212n124. See also voters"),
            _para(1633, 324, "civil servants: assessment of, by merit,\n230n115, 254n126; corruption of,\n249n83; in democratic meritocracies,"),
            _para(1634, 324, "Civil Service College (Singapore),\n221n40"),
            _para(1635, 324, "civil service examinations. See imperial examination system; public service examinations"),
            _para(1660, 325, "Democracy Is a Good Thing (Yu Keping), 15–16"),
            _para(1661, 325, "democratic meritocracy: horizontal models, 157–68; Jiang Qing's proposal for, 162–68; leadership qualities suited to, 239n118; Sun Yat-sen's proposal for, 157–59; three models, 9, 152; vertical models, 168–75, 194–95, 271n15"),
        ]
        for block in blocks:
            block["source_label"] = "text"
            block["source_id"] = f"fixture:{block['id']}"
        parts = self._book(blocks)
        self.assertEqual(len(parts), 6, parts)
        for prefix in ("citizenship,", "civil servants:", "Civil Service College",
                       "civil service examinations.", "Democracy Is a Good Thing",
                       "democratic meritocracy:"):
            self.assertTrue(any(part.split(">", 1)[1].startswith(prefix) for part in parts), parts)

    def test_index_explicit_contd_still_merges(self):
        blocks = [
            _para(1, 1, "An index entry that continues", contd=2),
            _para(2, 2, "across the next page."),
        ]
        for block in blocks:
            block["source_label"] = "text"
            block["source_id"] = f"fixture:{block['id']}"
        parts = self._book(blocks, start=1, end=2)
        self.assertEqual(len(parts), 1, parts)
        self.assertIn("An index entry that continues across the next page.", parts[0])


if __name__ == "__main__":
    unittest.main()
