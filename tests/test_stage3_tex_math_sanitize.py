"""TeX 数学导出窄修单测（tests/test_stage3_tex_math_sanitize.py）。

覆盖 task-10（math-stress 压测定位的两类窄修）：
1) stage3_epub._strip_alignment_amp：对齐标记 & 由“删成空串”改为“替换为空格”
   （旧行为把 & 删成空串：quad&x<0 → quadx<0 未定义命令，高数 popo id2521 p138 三格式同损）；
2) stage3_export 数学段编号命令清洗（_sanitize_math_tags，经 _clean_latex /
   _tex_math_sanitize 生效）：
   - 多个 tag 只保留最后一个完整 tag（MinerU 双 tag = 截断残片 + 正确印刷号，
     qft 28 处；保留最后与书中印刷编号一致，并消除 amsmath Multiple tag）；
   - 畸形 tag（未闭合 / 内含括号命令）整条删除（gaoshu 7 处）；
   - 单个正常 tag（含带星号形态）原样保留。

全合成数据，无网络。运行：
    .venv/Scripts/python.exe tests/test_stage3_tex_math_sanitize.py
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from stage3_epub import _strip_alignment_amp
from stage3_export import (_clean_latex, _sanitize_math_tags,
                           _tex_math_sanitize, render_unit_md,
                           render_unit_tex)


def _unit(alttext: str) -> dict:
    html = (
        "<h2>第一章 测试</h2>"
        "<p>公式 "
        '<math alttext="' + alttext + '" display="inline"></math>'
        " 结束。</p>"
    )
    return {"kind": "chapter", "title": "第一章 测试", "parts": [html], "subs": []}


class TestStripAlignmentAmp(unittest.TestCase):
    """& 必须替换为空格，不能删成空串（防命令粘连）。"""

    def test_quad_amp_token_glue_regression(self):
        # 高数 popo id2521 p138 实证：aligned 里 \quad&x<0
        latex = r"f(x)=\left\{\begin{aligned}\sin x,\quad&x<0,\\ \ln(1+x),\quad&x\geqslant0;\end{aligned}\right."
        cleaned = _strip_alignment_amp(latex)
        self.assertNotIn("&", cleaned)
        self.assertIn(r"\quad x<0", cleaned)          # 旧行为会粘连成 \quadx<0
        self.assertNotIn(r"\quadx", cleaned)
        self.assertIn(r"\quad x\geqslant0", cleaned)

    def test_plain_amp_becomes_space(self):
        self.assertEqual(_strip_alignment_amp("a&b"), "a b")

    def test_escaped_amp_is_preserved(self):
        out = _strip_alignment_amp(r"a\&b&c")
        self.assertIn(r"\&", out)                     # 字面 & 原样
        self.assertNotIn("&c", out)
        self.assertTrue(out.endswith(" c"))

    def test_alignment_matrix(self):
        out = _strip_alignment_amp(r"a&=b\\c&=d")
        self.assertNotIn("&", out)
        self.assertIn("a =b", out)


class TestSanitizeMathTags(unittest.TestCase):
    """数学段 \tag 清洗：多个留最后、畸形整条删、单个不动。"""

    def test_multiple_tags_keep_last(self):
        out = _sanitize_math_tags(r"T^{\mu\nu}\tag {2}\tag{2.41}")
        self.assertEqual(out.count("\\tag"), 1)
        self.assertIn(r"\tag{2.41}", out)
        self.assertNotIn(r"\tag {2}", out)

    def test_three_tags_keep_last(self):
        out = _sanitize_math_tags(r"x\tag{3.3}\tag{3.174}\tag{3.175}")
        self.assertEqual(out.count("\\tag"), 1)
        self.assertNotIn(r"\tag{3.3}", out)
        self.assertIn(r"\tag{3.175}", out)

    def test_starred_multiple_keep_last(self):
        out = _sanitize_math_tags(r"x\tag*{A}\tag*{B}")
        self.assertEqual(out.count("\\tag"), 1)
        self.assertIn(r"\tag*{B}", out)

    def test_single_tag_untouched(self):
        for latex in (r"x\tag{1-1}", r"x\tag*{2.41}", r"x=1"):
            self.assertEqual(_sanitize_math_tags(latex), latex)

    def test_malformed_unclosed_removed(self):
        # 高数 p271 实证：\tag{\( (4-1') \}
        out = _sanitize_math_tags(r"\int_a^b f(x)\\mathrm{d}x,\tag{\( (4-1') \}")
        self.assertNotIn("\\tag", out)
        self.assertIn(r"\int_a^b f(x)\\mathrm{d}x,", out)

    def test_malformed_balanced_with_paren_cmd_removed(self):
        out = _sanitize_math_tags(r"0 = C_{2}.\tag{\( \\frac{1}{2} \\}")
        self.assertNotIn("\\tag", out)
        self.assertEqual(out, "0 = C_{2}.")

    def test_tag_without_brace_removed(self):
        self.assertEqual(_sanitize_math_tags("x\\tag y"), "xy")

    def test_double_backslash_tag_not_treated(self):
        # 双反斜杠 + 文本 tag（换行后文字），不是编号命令 → 原样
        latex = r"a\\tag{2}"
        self.assertEqual(_sanitize_math_tags(latex), latex)

    def test_mixed_malformed_and_good_keeps_last_good(self):
        # 畸形 tag 内容含括号命令（花括号本身配对）→ 整条删；后面的正常 tag 保留
        out = _sanitize_math_tags(r"x\tag{\(bad\)}\tag{7.12}")
        self.assertEqual(out.count("\\tag"), 1)
        self.assertIn(r"\tag{7.12}", out)
        self.assertNotIn("bad", out)

    def test_idempotent(self):
        once = _sanitize_math_tags(r"x\tag{2}\tag{2.41}")
        self.assertEqual(_sanitize_math_tags(once), once)


class TestCleanLatexAndTexMathSanitize(unittest.TestCase):
    """md/tex 的共同入口（_clean_latex）与 tex 出口（_tex_math_sanitize）都清洗。"""

    def test_clean_latex_dedupes_tags(self):
        out = _clean_latex(r"x=1\tag{2}\tag{2.41}")
        self.assertEqual(out.count("\\tag"), 1)
        self.assertIn(r"\tag{2.41}", out)

    def test_clean_latex_unescapes_entities_first(self):
        out = _clean_latex("x=1 &amp; y")
        self.assertIn("x=1 & y", out)

    def test_tex_math_sanitize_dedupes_tags(self):
        out = _tex_math_sanitize(r"x=1\tag{2}\tag{2.41}")
        self.assertEqual(out.count("\\tag"), 1)
        self.assertIn(r"\tag{2.41}", out)

    def test_tex_math_sanitize_keeps_single_number(self):
        self.assertIn(r"\tag{3.47}", _tex_math_sanitize(r"H = \sum_i p_i \dot q_i - L\tag{3.47}"))


class TestRenderUnitIntegration(unittest.TestCase):
    """端到端：同一 alttext 经 md/tex 发射器，输出只保留最后一个编号。"""

    def test_md_and_tex_keep_last_tag(self):
        unit = _unit(r"x=1\tag {2}\tag{2.41}")
        md = render_unit_md(unit)
        tex = render_unit_tex(unit)
        for text in (md, tex):
            self.assertEqual(text.count("\\tag"), 1)
            self.assertIn(r"\tag{2.41}", text)
            self.assertNotIn(r"\tag{2}\tag", text)

    def test_md_and_tex_drop_malformed_tag(self):
        unit = _unit(r"0=C_{2}.\tag{\( \\frac{1}{2} \\}")
        md = render_unit_md(unit)
        tex = render_unit_tex(unit)
        for text in (md, tex):
            self.assertNotIn("\\tag", text)
            self.assertIn("0=C_{2}.", text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
