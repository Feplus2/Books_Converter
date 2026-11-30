"""注文数学通道 + 段首反斜杠工件单测（tests/test_stage3_note_math_channel.py）。

task-11 两类窄修：
A) md/TeX 注释区数学重复：_walk 对 aside.footnotes 内 p.footnote 旧用
   _text_of（BeautifulSoup get_text），把 MathML 可见文字与
   annotation encoding=application/x-tex 的源码同时取出 → 注文出现
   "f(x)f(x)"、"x0x_0"。修法：含 math 的注文改走内联占位通道
   (_inline_html_to_text → MATHI)，md/tex 发射器用 _emit_tokens_md /
   _emit_tokens_tex 渲染；纯文本注文必须逐字节不变。
B) QFT 段首 "反斜杠+连字符+空格" 工件（Stage1 markdown 列表转义残留）：正文/注文纯文本段
   行首的 "反斜杠 + 连字符 + 空白" 归一为 "- "；其它位置/其它反斜杠不动。

全合成数据，无网络。运行：
    .venv/Scripts/python.exe tests/test_stage3_note_math_channel.py
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from stage3_export import (render_unit_md, render_unit_tex,
                           _footnote_text, _normalize_text_artifacts)


def _math(alttext: str, display: str = "inline", inner: str = "x_0") -> str:
    """构造带 MathML 可见文字 + annotation x-tex 的 math 节点（复现重复源）。"""
    return (
        '<math alttext="' + alttext + '" display="' + display + '">'
        '<semantics><mrow><mtext>' + inner + '</mtext></mrow>'
        '<annotation encoding="application/x-tex">' + alttext + '</annotation>'
        '</semantics></math>'
    )


def _unit(parts: list) -> dict:
    return {"kind": "chapter", "title": "第一章 测试", "parts": parts, "subs": []}


def _note_unit(note_body: str) -> dict:
    html = (
        "<h2>第一章 测试</h2>"
        '<p>正文<a epub:type="noteref" id="fnref_1" href="#fn_1">①</a>。</p>'
        '<aside class="footnotes"><p class="footnote" id="fn_1">'
        '<a href="#fnref_1">①</a> ' + note_body + '</p></aside>'
    )
    return _unit([html])


class TestNoteMathChannel(unittest.TestCase):
    """A：注文数学走占位通道，不重复且数学正确。"""

    def test_md_note_math_not_duplicated(self):
        md = render_unit_md(_note_unit("又 " + _math("x_0") + " 成立。"))
        self.assertIn("[^1]: 又 $x_0$ 成立。", md)
        self.assertNotIn("x0x_0", md)
        self.assertNotIn("x_0x_0", md)
        line = next(l for l in md.splitlines() if l.startswith("[^1]:"))
        self.assertEqual(line.count("x_0"), 1)
        self.assertNotIn("annotation", line)

    def test_tex_note_math_not_duplicated(self):
        tex = render_unit_tex(_note_unit("又 " + _math("x_0") + " 成立。"))
        self.assertIn("\\footnote{又 $x_0$ 成立。}", tex)
        self.assertNotIn("x0x_0", tex)
        self.assertNotIn("x_0x_0", tex)

    def test_display_math_in_note_degrades_inline(self):
        md = render_unit_md(_note_unit("有 " + _math("y=3x+2", display="block") + " 成立。"))
        line = next(l for l in md.splitlines() if l.startswith("[^1]:"))
        self.assertIn("$y=3x+2$", line)
        self.assertNotIn("$$", line)

    def test_orphan_note_with_math(self):
        html = (
            "<h2>第一章 测试</h2><p>正文。</p>"
            '<aside class="footnotes"><p class="footnote" id="fn_9">'
            "注文 " + _math("x_0") + " 尾。</p></aside>"
        )
        md = render_unit_md(_unit([html]))
        self.assertIn("$x_0$", md)
        self.assertNotIn("x0x_0", md)


class TestHeadingMathChannel(unittest.TestCase):
    """两本真实书的数学标题不得同时取出可见文本和 annotation 源码。"""

    def test_md_real_book_math_headings_not_duplicated(self):
        html = (
            "<h2>第一章 测试</h2>"
            "<h3>2. 正传动 " + _math("x_{1} + x_{2} > 0", inner="x1+x2&gt;0") + "</h3>"
            "<h4>5.2 减数分裂将染色体数由 " + _math("2n", inner="2n")
            + " 减为 " + _math("n", inner="n") + "</h4>"
        )
        md = render_unit_md(_unit([html]))
        self.assertIn("### 2. 正传动 $x_{1} + x_{2} > 0$", md)
        self.assertIn("#### 5.2 减数分裂将染色体数由 $2n$ 减为 $n$", md)
        self.assertNotIn("(x1+x2>0)(x_{1}", md)
        self.assertNotIn("2n2n", md)

    def test_tex_real_book_math_headings_not_duplicated(self):
        html = (
            "<h2>第一章 测试</h2>"
            "<h3>2. 正传动 " + _math("x_{1} + x_{2} > 0", inner="x1+x2&gt;0") + "</h3>"
            "<h4>5.2 减数分裂将染色体数由 " + _math("2n", inner="2n")
            + " 减为 " + _math("n", inner="n") + "</h4>"
        )
        tex = render_unit_tex(_unit([html]))
        self.assertIn("2. 正传动 $x_{1} + x_{2} > 0$", tex)
        self.assertIn("5.2 减数分裂将染色体数由 $2n$ 减为 $n$", tex)
        self.assertNotIn("(x1+x2>0)(x", tex)
        self.assertNotIn("2n2n", tex)

    def test_tex_math_heading_keeps_chapter_number_spacing(self):
        html = "<h2>第一章 测试</h2><h3>第3章 " + _math(r"\Gamma", inner="Γ") + " 函数</h3>"
        tex = render_unit_tex(_unit([html]))
        self.assertIn(r"\subsection*{第3章\hspace{0.45em}$\Gamma$ 函数}", tex)
        self.assertNotIn("Γ\\Gamma", tex)

    def test_plain_heading_event_unchanged(self):
        from bs4 import BeautifulSoup
        from stage3_export import _walk
        events = []
        _walk(BeautifulSoup("<h3>1.1 纯文本</h3>", "html.parser").h3, events)
        self.assertEqual(events, [("h", 3, "1.1 纯文本")])

    def test_noteref_heading_event_unchanged(self):
        from bs4 import BeautifulSoup
        from stage3_export import _walk
        events = []
        html = ('<h3>含注 ' + _math("x_0")
                + '<a epub:type="noteref" href="#fn_1">①</a></h3>')
        _walk(BeautifulSoup(html, "html.parser").h3, events)
        self.assertEqual(events[0][0], "h_inline")
        self.assertEqual(events[0][1], 3)


class TestPureTextNoteByteIdentical(unittest.TestCase):
    """A 的失败方向：纯文本注文输出逐字节不变。"""

    NOTE = "纯文本注文，无公式。"

    def test_footnote_text_pure_is_old_get_text(self):
        from bs4 import BeautifulSoup
        p = BeautifulSoup('<p class="footnote" id="fn_2">' + self.NOTE + "</p>",
                          "html.parser").find("p")
        self.assertEqual(_footnote_text(p), self.NOTE)

    def test_md_pure_note_identical(self):
        md = render_unit_md(_note_unit(self.NOTE))
        self.assertIn("[^1]: " + self.NOTE, md)

    def test_tex_pure_note_identical(self):
        tex = render_unit_tex(_note_unit(self.NOTE))
        self.assertIn("\\footnote{" + self.NOTE + "}", tex)

    def test_unreferenced_pure_note_identical(self):
        # 无 id 的注文 → orphanfn，走章末显式注释列表（不是 [^id] 定义）
        html = (
            "<h2>第一章 测试</h2><p>正文。</p>"
            '<aside class="footnotes"><p class="footnote">'
            + self.NOTE + "</p></aside>"
        )
        md = render_unit_md(_unit([html]))
        tex = render_unit_tex(_unit([html]))
        self.assertIn("- " + self.NOTE, md)
        self.assertIn("\\item " + self.NOTE, tex)


class TestTextArtifactNormalization(unittest.TestCase):
    """B：段首 "反斜杠-空格" 归一为 "- "；其它反斜杠/位置不动。"""

    def test_line_start_artifact_md(self):
        unit = _unit(["<h2>第一章 测试</h2><p>\\- A historical introduction.</p>"])
        md = render_unit_md(unit)
        self.assertIn("- A historical introduction.", md)
        self.assertNotIn("\\- A historical", md)

    def test_line_start_artifact_tex(self):
        unit = _unit(["<h2>第一章 测试</h2><p>\\- A historical introduction.</p>"])
        tex = render_unit_tex(unit)
        self.assertIn("- A historical introduction.", tex)
        self.assertNotIn("\\- A historical", tex)

    def test_mid_line_artifact_untouched(self):
        self.assertEqual(_normalize_text_artifacts("a \\- b"), "a \\- b")
        unit = _unit(["<h2>第一章 测试</h2><p>见 a \\- b 处。</p>"])
        md = render_unit_md(unit)
        self.assertIn("a \\- b", md)

    def test_other_backslashes_untouched(self):
        for raw in ("\\alpha 符号", "C:\\Users\\x", "\\-x"):
            self.assertEqual(_normalize_text_artifacts(raw), raw)

    def test_note_line_start_artifact(self):
        md = render_unit_md(_note_unit("\\- 注文首工件。"))
        self.assertIn("[^1]: - 注文首工件。", md)
        tex = render_unit_tex(_note_unit("\\- 注文首工件。"))
        self.assertIn("\\footnote{- 注文首工件。}", tex)


if __name__ == "__main__":
    unittest.main(verbosity=2)
