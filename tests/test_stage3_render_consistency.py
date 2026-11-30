# -*- coding: utf-8 -*-
"""stage3 渲染层一致性测试（P3a/P3b/P5 + 共享显示标题 + 封面就位）。

覆盖：
- _display_title：$^{①}$→①、白名单裸 ^{26}→26、剥 HTML、数学区/转义混排不动；
- _convert_latex_sup：紧凑 LaTeX 上标 + 裸上标白名单；外层空白形式不做全局转换；数学区/非白名单/转义混排不动；
- _render_pages_html：前后页 page_footnote 不再被丢（P5），注文进入 HTML；
- _render_popo_body：单元带 title_display（EPUB nav/<title> 用）；
- stage3_export.render_unit_md / render_unit_tex：标题走显示层（P3a）；
- ensure_cover_asset：根级无封面时从旧 md/images 复用。
"""

import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import stage3_epub as s3  # noqa: E402
import stage3_export as ex  # noqa: E402


class DisplayTitleTest(unittest.TestCase):
    def test_latex_sup_marker_removed(self):
        out = s3._display_title("Ⅱ 中国构筑战略回旋空间要靠两条腿走出去 $^{①}$")
        self.assertNotIn("$^{", out)
        self.assertTrue(out.endswith("①"))

    def test_bare_sup_whitelist_removed(self):
        self.assertEqual(s3._display_title("标题 ^{26}"), "标题 26")
        self.assertEqual(s3._display_title("注 ^{a}"), "注 a")

    def test_html_tags_stripped(self):
        self.assertEqual(s3._display_title("冒号<sub>：</sub>后"), "冒号：后")

    def test_plain_title_unchanged(self):
        self.assertEqual(s3._display_title("普通标题"), "普通标题")

    def test_math_span_untouched(self):
        src = "公式 $x^{2}$ 标题"
        self.assertEqual(s3._display_title(src), src)

    def test_escaped_dollar_mix_untouched(self):
        src = "价格 \\$3 与公式 $x$"
        self.assertEqual(s3._display_title(src), src)


class ConvertLatexSupTest(unittest.TestCase):
    def test_latex_sup_converted(self):
        self.assertEqual(s3._convert_latex_sup("文 $^{①}$ 注"), "文 <sup>①</sup> 注")

    def test_spaced_latex_sup_not_converted_globally(self):
        src = "(ii) f 在点 $ x_{0} $ 有定义且极限 $ \\lim_{x\\to x_{0}}f(x) $ 存在 $ ^{①} $，但。"
        self.assertEqual(s3._convert_latex_sup(src), src)
        title = "二、旋转曲面的面积 $ ^{①} $"
        self.assertEqual(s3._display_title(title), title)
        self.assertIsNone(s3._fn_marker_of("$ ^{*} $ 贝卡利亚注"))
        self.assertEqual(s3._fn_marker_of("$^{*}$ 贝卡利亚注"), "*")

    def test_bare_sup_converted(self):
        self.assertEqual(s3._convert_latex_sup("结尾 ^{26}"), "结尾 <sup>26</sup>")
        self.assertEqual(s3._convert_latex_sup("圈 ^{①}"), "圈 <sup>①</sup>")

    def test_math_untouched(self):
        src = "公式 $x^{2}$ 不动"
        self.assertEqual(s3._convert_latex_sup(src), src)

    def test_non_whitelist_untouched(self):
        src = "复杂 ^{i\\pi} 不动"
        self.assertEqual(s3._convert_latex_sup(src), src)

    def test_escaped_dollar_mix_untouched(self):
        src = "\$3 与 $x$"
        self.assertEqual(s3._convert_latex_sup(src), src)


class FrontBackFootnoteTest(unittest.TestCase):
    def test_page_footnote_rendered_not_dropped(self):
        pages = {1: [
            {"type": "text", "text": "前页正文甲"},
            {"type": "page_footnote", "text": "① 前页注文乙"},
            {"type": "text", "text": "前页正文丙"},
        ]}
        html = s3._render_pages_html(1, 1, pages, "", set(), False)
        self.assertIn("前页正文甲", html)
        self.assertIn("前页正文丙", html)
        self.assertIn("前页注文乙", html)
        self.assertIn("<sup>①</sup>", html)

    def test_no_footnote_no_aside(self):
        pages = {1: [{"type": "text", "text": "只有正文"}]}
        html = s3._render_pages_html(1, 1, pages, "", set(), False)
        self.assertNotIn("footnotes", html)
        self.assertIn("只有正文", html)


class PopoUnitTitleDisplayTest(unittest.TestCase):
    def test_unit_has_title_display(self):
        blocks = [
            {"id": 1, "page": 1, "type": "text", "level": -1, "content": "正文"},
            {"id": 2, "page": 1, "type": "title", "level": 1,
             "content": "Ⅱ 章题 $^{①}$", "title_level": 1},
        ]
        units = s3._render_popo_body(blocks, [], 1, 1, False, "fallback")
        self.assertTrue(units)
        chapter = [u for u in units if u.get("kind") == "chapter"][-1]
        self.assertNotIn("$^{", chapter["title_display"])
        self.assertIn("①", chapter["title_display"])


class ExportTitleDisplayTest(unittest.TestCase):
    def test_md_title_uses_display(self):
        unit = {"kind": "chapter", "title": "Ⅱ 章题 $^{①}$",
                "title_display": "Ⅱ 章题 ①",
                "parts": ["<p>正文</p>"], "subs": [], "fn_list": []}
        md = ex.render_unit_md(unit)
        first = md.strip().splitlines()[0]
        # A2：单元标题默认 H2（书题唯一 H1）
        self.assertEqual(first, "## Ⅱ 章题 ①")
        self.assertNotIn("$^{", md)

    def test_tex_title_uses_display(self):
        unit = {"kind": "chapter", "title": "Ⅱ 章题 $^{①}$",
                "title_display": "Ⅱ 章题 ①",
                "parts": ["<p>正文</p>"], "subs": [], "fn_list": []}
        tex = ex.render_unit_tex(unit)
        # tex 会做转义：Ⅱ→II、①→\textcircled{1}；关键是没有 $^{ 残留且标题走了显示层
        self.assertIn("\\chapter*{II 章题 \\textcircled{1}}", tex)
        self.assertNotIn("$^{", tex)


class CoverAssetTest(unittest.TestCase):
    def test_reuse_old_md_cover(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            (work / "md" / "images").mkdir(parents=True)
            cover = work / "md" / "images" / "cover.jpg"
            cover.write_bytes(b"fake-jpeg")
            out = s3.ensure_cover_asset(str(work), "")
            self.assertEqual(out, str(work / "cover.jpg"))
            self.assertTrue((work / "cover.jpg").is_file())

    def test_no_source_returns_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = s3.ensure_cover_asset(tmp, "")
            self.assertIsNone(out)
            self.assertFalse((Path(tmp) / "cover.jpg").exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
