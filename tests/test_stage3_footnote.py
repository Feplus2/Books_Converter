"""stage3 脚注锚定回归（VLM 引擎病例）：正文裸圈码必须能锚定。

根因：claim_footnotes 的裸匹配守卫用 `not mark[0].isalnum()` 判定圈码，
但 ① 的 Unicode 类别是数字，isalnum() 判 True → 裸圈码永远进不了裸匹配
分支。MinerU 内容因有 $^{①}$ 上标约定从未暴露；VLM 引擎的裸圈码全灭。

运行：.venv/Scripts/python.exe tests/test_stage3_footnote.py
"""
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import stage3_epub as s3


def _units(popo):
    cl = [{"type": "text", "text": "x"}] * len(popo)
    return s3._render_popo_body(popo, cl, 0, 100, True, "测试",
                                toc_entries=[], translations=None)


class TestThreeDigitSourceMarker(unittest.TestCase):
    def test_three_digit_note_does_not_gain_placeholder(self):
        """病例241：已有page_footnote注号不得被无编号占位符覆盖。"""
        for number, text in (("100", "Michael Lewis, The Big Short."),
                             ("167", "Cummins, Good Thinking."),
                             ("181", "See concluding thoughts.")):
            with self.subTest(number=number):
                source = f"{number}. {text}"
                self.assertEqual(s3._fn_marker_of(source), f"{number}.")
                html = s3._render_page_footnote_html({"text": source})
                self.assertNotIn("※", html)
                self.assertIn(f"<sup>{number}.</sup> {text}", html)

    def test_marker_digit_boundaries_and_source_preservation(self):
        self.assertEqual(s3._fn_marker_of("99. Existing two-digit note."), "99.")
        self.assertIsNone(s3._fn_marker_of("1234. Not a supported note marker."))
        html = s3._render_page_footnote_html(
            {"text": "181. Chapter note."}, preserve_source=True)
        self.assertEqual(html, '<p class="footnote">181. Chapter note.</p>')


class TestUnmarkedContinuation(unittest.TestCase):
    def test_unmarked_continuation_has_no_synthetic_marker(self):
        rendered = {
            "helper": s3._render_page_footnote_html({"text": "(1842)"}),
            "full_page": s3._render_pages_html(
                191, 191, {191: [{"type": "page_footnote", "text": "(1842)"}]},
                "", set(), merge=False),
        }
        for path, html in rendered.items():
            with self.subTest(path=path):
                self.assertNotIn("※", html)
                self.assertIn("(1842)", html)

    def test_unclaimed_body_note_has_no_synthetic_marker(self):
        popo = [
            {"id": 0, "type": "title", "content": "Chapter 1", "level": 1,
             "page": 191, "source_id": "t:0"},
            {"id": 946, "type": "page_footnote", "content": "(1842)",
             "page": 191, "source_id": "t:946"},
            {"id": 947, "type": "page_footnote", "content": "1. W. Cooke Taylor",
             "page": 191, "source_id": "t:947"},
        ]
        content_list = [{"type": "text", "text": "x"}] * len(popo)
        units = s3._render_popo_body(
            popo, content_list, 0, 200, False, "Test",
            toc_entries=[], translations=None)
        html = "".join(part for unit in units for part in unit["parts"])
        self.assertNotIn("※", html)
        self.assertIn("(1842)", html)
        self.assertIn("1. W. Cooke Taylor", html)


class TestCircledMarkerClaim(unittest.TestCase):
    def test_bare_circled_marker_claims(self):
        """裸圈码（VLM/直排引擎形态）→ noteref 链接 + 脚注带 id 回链。"""
        popo = [
            {"id": 0, "type": "title", "content": "第一章 测试", "level": 2, "page": 24, "source_id": "t:0"},
            {"id": 1, "type": "text", "content": "市民法规则组成。① 公法与私法的划分被普遍接受。",
             "page": 24, "source_id": "t:1"},
            {"id": 2, "type": "page_footnote", "content": "① 参见《学说汇纂》（第一卷），第7页。",
             "page": 24, "source_id": "t:2"},
        ]
        html = "".join(p for u in _units(popo) for p in u["parts"])
        self.assertIn('epub:type="noteref"', html)
        self.assertIn('id="fn_', html)
        self.assertIn('href="#fnref_', html)

    def test_ascii_marker_never_bare_matched(self):
        """守卫不松：ASCII 数字标记仍只认 <sup>，正文的裸 "1" 不被误锚。"""
        popo = [
            {"id": 0, "type": "title", "content": "第一章 测试", "level": 2, "page": 24, "source_id": "t:0"},
            {"id": 1, "type": "text", "content": "本节共 1 个要点。首先是定义问题。",
             "page": 24, "source_id": "t:1"},
            {"id": 2, "type": "page_footnote", "content": "1. 参见某书。", "page": 24, "source_id": "t:2"},
        ]
        html = "".join(p for u in _units(popo) for p in u["parts"])
        self.assertNotIn('epub:type="noteref"', html)   # 正文无上标 → 不锚定
        self.assertIn("参见某书", html)                  # 脚注兜底渲染，内容不丢

    def test_sup_marker_still_claims(self):
        """既有 $^{①}$ 约定不破：MinerU 形态照常锚定。"""
        popo = [
            {"id": 0, "type": "title", "content": "第一章 测试", "level": 2, "page": 24, "source_id": "t:0"},
            {"id": 1, "type": "text", "content": "市民法规则组成。$^{①}$ 公法与私法。",
             "page": 24, "source_id": "t:1"},
            {"id": 2, "type": "page_footnote", "content": "① 参见《学说汇纂》。", "page": 24, "source_id": "t:2"},
        ]
        html = "".join(p for u in _units(popo) for p in u["parts"])
        self.assertIn('epub:type="noteref"', html)

    def test_same_page_title_does_not_flush_prematurely(self):
        """病例 033：页中新开章/节，同页脚注不得被标题提前冲走——
        锚点在本页后段才出现时必须仍能锚定。"""
        popo = [
            {"id": 0, "type": "title", "content": "第一章 测试", "level": 2, "page": 24, "source_id": "t:0"},
            {"id": 1, "type": "title", "content": "第一节 新节", "level": 3, "page": 24, "source_id": "t:1"},
            {"id": 2, "type": "text", "content": "正文里有标记① 在本页后段。",
             "page": 24, "source_id": "t:2"},
            {"id": 3, "type": "page_footnote", "content": "① 参见某书。", "page": 24, "source_id": "t:3"},
        ]
        html = "".join(p for u in _units(popo) for p in u["parts"])
        self.assertIn('epub:type="noteref"', html)
        self.assertIn("参见某书", html)


class TestSplitCircledMarkerDisplay(unittest.TestCase):
    def test_thirty_four_is_normalized_and_linked_in_all_formats(self):
        from stage3_export import render_unit_md, render_unit_tex
        popo = [
            {"id": 0, "type": "title", "content": "第一章 测试", "level": 1,
             "page": 32, "source_id": "wanli:0"},
            {"id": 1, "type": "text", "content": "行政责任 $^{③4}$ 。",
             "page": 32, "source_id": "wanli:1"},
            {"id": 2, "type": "page_footnote", "content": "③4Hucker，Governmental Organization 页29。",
             "page": 32, "source_id": "wanli:2"},
        ]
        units = _units(popo)
        self.assertEqual(len(units), 1)
        html = "".join(units[0]["parts"])
        self.assertEqual(html.count('epub:type="noteref"'), 1)
        self.assertIn("<sup>㉞</sup>", html)
        self.assertNotIn("③4", html)
        md = render_unit_md(units[0], lang="zh")
        tex = render_unit_tex(units[0], lang="zh")
        self.assertIn("行政责任 [^1] 。", md)
        self.assertIn("[^1]: Hucker，Governmental Organization 页29。", md)
        self.assertNotIn("③4", md)
        self.assertIn(r"\footnote{Hucker，Governmental Organization 页29。}", tex)
        self.assertNotIn(r"\textcircled{3}4", tex)
        for output in (html, md, tex):
            self.assertIn("Hucker", output)

    def test_unrelated_circled_sequences_are_unchanged(self):
        self.assertEqual(s3._convert_latex_sup("$^{③④}$"), "<sup>③④</sup>")
        self.assertEqual(s3._convert_latex_sup("$^{①I247.5}$"), "<sup>①I247.5</sup>")
        self.assertEqual(s3._convert_latex_sup("$^{①}$"), "<sup>①</sup>")


class TestFootnoteContd(unittest.TestCase):
    def test_cross_page_note_continuation_is_collected_not_body(self):
        popo = [
            {"id": 0, "type": "title", "content": "第一章 测试", "level": 2, "page": 1},
            {"id": 1, "type": "text", "content": "正文结束。", "page": 1},
            {"id": 2, "type": "page_footnote", "content": "1. Psychanalyse et", "page": 1, "contd": 3},
            {"id": 3, "type": "text", "content": "transversalité, note continued.", "page": 2},
        ]
        html = "".join(part for unit in _units(popo) for part in unit["parts"])
        body, aside = html.split('<aside class="footnotes">', 1)
        self.assertNotIn("transversalité", body)
        self.assertIn("Psychanalyse et transversalité, note continued.", aside)

    def test_hyphenated_note_continuation_does_not_add_space(self):
        popo = [
            {"id": 0, "type": "title", "content": "第一章 测试", "level": 2, "page": 1},
            {"id": 1, "type": "text", "content": "正文结束。", "page": 1},
            {"id": 2, "type": "page_footnote", "content": "11. philoso-", "page": 1, "contd": 3},
            {"id": 3, "type": "text", "content": "phischer Enwurf", "page": 2},
        ]
        html = "".join(part for unit in _units(popo) for part in unit["parts"])
        body, aside = html.split('<aside class="footnotes">', 1)
        self.assertNotIn("phischer Enwurf", body)
        self.assertIn("philosophischer Enwurf", aside)
        self.assertNotIn("philoso- phischer", aside)

    def test_note_continuation_has_visible_count(self):
        popo = [
            {"id": 0, "type": "title", "content": "第一章 测试", "level": 2, "page": 1},
            {"id": 1, "type": "text", "content": "正文结束。", "page": 1},
            {"id": 2, "type": "page_footnote", "content": "1. Psychanalyse et", "page": 1, "contd": 3},
            {"id": 3, "type": "text", "content": "transversalité, note continued.", "page": 2},
        ]
        with self.assertLogs(level="INFO") as logs:
            _units(popo)
        self.assertIn("跨页注文续接并入: 1 处", "\n".join(logs.output))

    def test_uppercase_continuation_of_incomplete_note_is_joined(self):
        """病例243：显式续段不应因大写开头被丢到普通正文。"""
        popo = [
            {"id": 0, "type": "title", "content": "CHAPTER 1", "level": 1, "page": 21},
            {"id": 542, "type": "page_footnote", "page": 21, "contd": 543,
             "content": "58. Nicolas Berggruen and Nathan Gardels, “Political Meritocracy and Direct"},
            {"id": 543, "type": "text", "page": 22, "contd": -1,
             "content": "Democracy: A Hybrid Experiment in California, ch. 6."},
            {"id": 544, "type": "page_footnote", "page": 22, "contd": -1,
             "content": "59. Next independent note."},
        ]
        html = "".join(part for unit in _units(popo) for part in unit["parts"])
        body, aside = html.split('<aside class="footnotes">', 1)
        self.assertNotIn("Democracy: A Hybrid Experiment", body)
        self.assertIn("Political Meritocracy and Direct Democracy: A Hybrid Experiment", aside)
        self.assertIn("59. Next independent note.", aside)

    def test_complete_note_does_not_consume_uppercase_body_paragraph(self):
        popo = [
            {"id": 0, "type": "title", "content": "CHAPTER 1", "level": 1, "page": 21},
            {"id": 542, "type": "page_footnote", "page": 21, "contd": 543,
             "content": "58. This note is already complete."},
            {"id": 543, "type": "text", "page": 22, "contd": -1,
             "content": "An independent uppercase paragraph."},
        ]
        html = "".join(part for unit in _units(popo) for part in unit["parts"])
        body, aside = html.split('<aside class="footnotes">', 1)
        self.assertIn("An independent uppercase paragraph.", body)
        self.assertNotIn("An independent uppercase paragraph.", aside)

    def test_incomplete_note_does_not_consume_uppercase_body_paragraph(self):
        popo = [
            {"id": 0, "type": "title", "content": "第一章 测试", "level": 2, "page": 1},
            {"id": 1, "type": "text", "content": "正文结束。", "page": 1},
            {"id": 2, "type": "page_footnote", "content": "1. Psychanalyse et", "page": 1, "contd": 3},
            {"id": 3, "type": "text", "content": "Second, this is a new body paragraph.", "page": 2},
        ]
        html = "".join(part for unit in _units(popo) for part in unit["parts"])
        body, aside = html.split('<aside class="footnotes">', 1)
        self.assertIn("Second, this is a new body paragraph.", body)
        self.assertNotIn("Psychanalyse et Second", aside)

    def test_complete_note_does_not_consume_next_body_paragraph(self):
        popo = [
            {"id": 0, "type": "title", "content": "第一章 测试", "level": 2, "page": 1},
            {"id": 1, "type": "text", "content": "正文结束。", "page": 1},
            {"id": 2, "type": "page_footnote", "content": "1. Complete note.", "page": 1, "contd": 3},
            {"id": 3, "type": "text", "content": "Next body paragraph", "page": 2},
        ]
        html = "".join(part for unit in _units(popo) for part in unit["parts"])
        body, aside = html.split('<aside class="footnotes">', 1)
        self.assertIn("Next body paragraph", body)
        self.assertNotIn("Next body paragraph", aside)

    def test_next_numbered_note_is_not_merged_into_previous_note(self):
        popo = [
            {"id": 0, "type": "title", "content": "第一章 测试", "level": 2, "page": 1},
            {"id": 1, "type": "text", "content": "正文结束。", "page": 1},
            {"id": 2, "type": "page_footnote", "content": "1. First part", "page": 1, "contd": 3},
            {"id": 3, "type": "text", "content": "2. Independent note", "page": 2},
        ]
        html = "".join(part for unit in _units(popo) for part in unit["parts"])
        body, aside = html.split('<aside class="footnotes">', 1)
        self.assertIn("2. Independent note", body)
        self.assertNotIn("First part 2. Independent note", aside)


class TestLatexAmpersandStrip(unittest.TestCase):
    def test_alignment_ampersand_stripped(self):
        """对齐 & 标记不得渲染成可见字符（QFT eq.5.46 亲读病例）；
        '\\&'=换行+对位同样要剥；\\&（字面 ampersand）保留。"""
        mathml = s3._latex_to_mathml(
            r"\begin{aligned}&\prod_{i=1}^{m}\int d^4x_i\\&=a+b\end{aligned}", True)
        self.assertIsNotNone(mathml)
        alt = re.search(r'alttext="([^"]*)"', mathml)
        self.assertIsNotNone(alt)
        # alttext 里不许有未转义的 &（&amp; 是 HTML 实体，不算）
        self.assertNotRegex(alt.group(1).replace("&amp;", ""), r"&")
        # 字面 \& 不丢（R&D 场景）
        mathml2 = s3._latex_to_mathml(r"\text{A\&B}", False)
        if mathml2 is not None:
            self.assertIn("&amp;", mathml2)

    def test_sanitize_latex_typos(self):
        """模型 LaTeX 笔误窄守卫：\\qqud→\\qquad；\\slashedp→\\slashed{p}；
        \\hbar 等固有命令不误伤。"""
        self.assertEqual(s3._sanitize_latex(r"x \qqud (3.47)"), r"x \qquad (3.47)")
        self.assertEqual(s3._sanitize_latex(r"\slashedp"), r"\slashed{p}")
        self.assertEqual(s3._sanitize_latex(r"\slashed{D}"), r"\slashed{D}")
        self.assertEqual(s3._sanitize_latex(r"\hbar"), r"\hbar")
        self.assertEqual(s3._sanitize_latex(r"\bar \psi"), r"\bar \psi")

    def test_sanitize_latex_preserves_ellipsis_commands(self):
        for source in (r"\dots", r"\ddots", r"\dot{s}"):
            with self.subTest(source=source):
                self.assertEqual(s3._sanitize_latex(source), source)
        self.assertEqual(s3._sanitize_latex(r"\dotx"), r"\dot{x}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
