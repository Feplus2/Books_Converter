"""导出器单测（tests/test_stage3_export.py）：md/tex 双发射器 + 编排选项。
全合成数据，无网络。

运行：.venv/Scripts/python.exe tests/test_stage3_export.py
"""
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from stage3_export import (build_units, export_book, export_markdown, export_tex,
                           render_unit_md, render_unit_tex)

_HTML = """
<h2>第一章 测试</h2>
<p>正文一段，含行内公式 <math alttext="E=mc^2" display="inline"></math> 与
<a epub:type="noteref" id="fnref_1" href="#fn_1">①</a> 脚注引用。</p>
<p><math alttext="H = \\sum_i p_i \\dot q_i - L \\qquad (3.47)" display="block"></math></p>
<p>含 &amp; 符号 &amp; 特殊%字符 的段落。</p>
<blockquote>引用块。</blockquote>
<img src="images/p0033_0.png" alt="图1-1 示例"/>
<table><thead><tr><th>情绪</th><th>程度</th></tr></thead>
<tbody><tr><td>焦虑 | 紧张</td><td>80%</td></tr></tbody></table>
<aside class="footnotes"><hr/><p class="footnote" id="fn_1"><a href="#fnref_1">①</a> 参见《某书》第 7 页。</p></aside>
"""


def _unit(kind="chapter", title="第一章 测试"):
    return {"kind": kind, "title": title, "parts": [_HTML], "subs": []}


class TestMarkdown(unittest.TestCase):
    def test_basic_shapes(self):
        md = render_unit_md(_unit())
        # A2：单元标题默认 H2（书题才是 H1，见 TestMarkdownHeadingHierarchy）
        self.assertIn("## 第一章 测试", md)
        self.assertIn("$E=mc^2$", md)                                  # 行内
        self.assertIn("$$H = \\sum_i p_i \\dot q_i - L \\qquad (3.47)$$", md)  # display
        self.assertIn("[^1]", md)                                      # 脚注引用
        self.assertIn("[^1]: 参见《某书》第 7 页。", md)                  # 脚注定义（回链已剥）
        self.assertIn("![图1-1 示例](images/p0033_0.png)", md)
        self.assertIn("\n\n$$H = \\sum_i", md)  # display 公式空行环绕成独立段落（居中渲染前提）
        self.assertIn("| 情绪 | 程度 |", md)
        self.assertIn("焦虑 \\| 紧张", md)                             # 单元格 | 转义
        self.assertIn("> 引用块。", md)
        self.assertNotIn("<", md)                                      # 无 HTML 残留

    def test_special_chars_not_escaped_in_md(self):
        md = render_unit_md(_unit())
        self.assertIn("含 & 符号 & 特殊%字符", md)                     # md 不需转义


class TestTex(unittest.TestCase):
    def test_basic_shapes(self):
        tex = render_unit_tex(_unit())
        self.assertIn("\\chapter*{第一章\\hspace{0.45em}测试}", tex)   # 星号命令+手动入 TOC（标题自带书编号）
        self.assertIn("\\addcontentsline{toc}{chapter}{第一章\\hspace{0.45em}测试}", tex)
        self.assertIn("$E=mc^2$", tex)
        self.assertIn("\\[H = \\sum_i p_i \\dot q_i - L \\qquad (3.47)\\]", tex)
        self.assertIn("\\footnote{参见《某书》第 7 页。}", tex)          # 内联脚注
        self.assertIn("含 \\& 符号 \\& 特殊\\%字符", tex)               # 特殊字符转义
        self.assertIn("\\begin{figure}[H]", tex)            # 图片精确就位不漂移
        self.assertIn("\\includegraphics[width=\\linewidth,height=0.92\\textheight,"
                      "keepaspectratio]{images/p0033_0.png}", tex)
        self.assertIn("\\begin{longtable}", tex)
        self.assertIn("\\toprule", tex)

    def test_full_vs_fragment(self):
        with tempfile.TemporaryDirectory() as td:
            full = export_tex([_unit()], Path(td), "t", "测试书", "", full=True, lang="zh")[0]
            frag = export_tex([_unit()], Path(td), "t2", "测试书", "", full=False, lang="zh")[0]
            self.assertIn("\\documentclass", full.read_text(encoding="utf-8"))
            self.assertIn("ctexbook", full.read_text(encoding="utf-8"))
            self.assertNotIn("\\documentclass", frag.read_text(encoding="utf-8"))

    def test_full_first_line_xelatex_magic(self):
        """病例 056 防呆：完整文档首行 = xelatex magic comment
        （TeXworks/TeXShop/LaTeX-Workshop 据此自动选 xelatex，
        防 pdflatex 误编译中文文档）。"""
        with tempfile.TemporaryDirectory() as td:
            for lang in ("zh", "en", "ja"):
                p = export_tex([_unit()], Path(td), f"t-{lang}", "测试书", "",
                               full=True, lang=lang)[0]
                first = p.read_text(encoding="utf-8").splitlines()[0]
                self.assertEqual(first, "% !TeX program = xelatex")

    def test_fragment_header_warns_not_compilable(self):
        """病例 056 防呆：片段首行起为注释警告块（不能直接编译、\\input
        用法、开启「完整 TeX 文档」指引），且正文内容不受注释影响。"""
        with tempfile.TemporaryDirectory() as td:
            p = export_tex([_unit()], Path(td), "t", "测试书", "",
                           full=False, lang="zh")[0]
            txt = p.read_text(encoding="utf-8")
            lines = txt.splitlines()
            self.assertTrue(lines[0].startswith("%"))
            self.assertIn("不能直接编译", txt)
            self.assertIn("\\input", txt)
            self.assertIn("完整 TeX 文档", txt)
            # 注释不影响既有内容（正文断言与整文档形态一致）
            self.assertIn("\\chapter*{第一章\\hspace{0.45em}测试}", txt)
            self.assertNotIn("\\documentclass", txt)

    def test_booktabs_rule_relax(self):
        """booktabs 规则后 \\relax：首列以 '(' 起头的行不被吞成 trim 参数
        （FG '(Sad) blue…' 单元格 207 个 Undefined control sequence 实测）。"""
        tex = render_unit_tex(_unit())
        self.assertIn("\\toprule\\relax", tex)
        self.assertIn("\\midrule\\relax", tex)
        self.assertNotIn("\rel", tex.replace("\\relax", ""))  # 防 \r 回车逃逸

    def test_empty_body_table_midrule_no_relax(self):
        """病例 056 编译验证实测：单行表（仅表头无数据行）\midrule\relax
        紧跟 \bottomrule 断 \noalign 连锁（Misplaced \noalign）→ 空表体
        省略 \\relax；有数据行时保留（FG '(' 防护不回归）。"""
        one_row = {"kind": "chapter", "title": "章",
                   "parts": ["<table><thead><tr><th>甲</th><th>乙</th></tr></thead>"
                             "<tbody></tbody></table>"], "subs": []}
        tex1 = render_unit_tex(one_row)
        self.assertIn("\\midrule\n", tex1)          # 空表体：无 \relax
        self.assertNotIn("\\midrule\\relax", tex1)
        two_row = {"kind": "chapter", "title": "章",
                   "parts": ["<table><thead><tr><th>甲</th><th>乙</th></tr></thead>"
                             "<tbody><tr><td>(Sad) blue</td><td>x</td></tr>"
                             "</tbody></table>"], "subs": []}
        tex2 = render_unit_tex(two_row)
        self.assertIn("\\midrule\\relax", tex2)     # 有数据行：\relax 保留

    def test_preamble_lang_selection(self):
        """ja → xeCJK+日文字体（izuno lmroman 缺字 xelatex 段错误实测）；
        三 preamble 全带 slashed（QFT \\slashed undefined 实测）。"""
        with tempfile.TemporaryDirectory() as td:
            ja = export_tex([_unit()], Path(td), "ja", "伊豆の踊子", "",
                            full=True, lang="ja")[0].read_text(encoding="utf-8")
            self.assertIn("xeCJK", ja)
            self.assertIn("Yu Gothic", ja)
            self.assertIn("slashed", ja)
            en = export_tex([_unit()], Path(td), "en", "QFT", "",
                             full=True, lang="en")[0].read_text(encoding="utf-8")
            self.assertIn("slashed", en)
            self.assertIn("xeCJK", en)  # EN 也带 CJK 兜底（[插图：]占位符实测）
            # fontspec 必须先于 \IfFontExistsTF（EN preamble 顺序事故实测）
            self.assertLess(en.find("fontspec"), en.find("IfFontExistsTF"))
            zh = export_tex([_unit()], Path(td), "zh", "测试书", "",
                             full=True, lang="zh")[0].read_text(encoding="utf-8")
            # A2 C-R1：三份 preamble 都把 U+25CB 归入 CJK 字符类
            # （默认落西文字体 lmroman → TeX PDF 空白，izuno 年譜/版权页实测）
            marker = '\\xeCJKDeclareCharClass{CJK}{"25CB}'
            for lang, text in (("zh", zh), ("en", en), ("ja", ja)):
                self.assertIn(marker, text, msg="%s preamble 缺 ○ 字符类" % lang)

    def test_sub_accent_atom(self):
        """E_\\bar\\nu → E_{\\bar{\\nu}}（QFT l.8272 Missing { 实测）。"""
        from stage3_export import _tex_math_sanitize
        self.assertEqual(_tex_math_sanitize(r"E_\bar\nu"), r"E_{\bar{\nu}}")
        self.assertEqual(_tex_math_sanitize(r"x_\hat p"), r"x_{\hat{p}}")
        # 已带花括号的原子不动（不动作）
        self.assertEqual(_tex_math_sanitize(r"E_{\bar{\nu}}"), r"E_{\bar{\nu}}")

    def test_ctrl_chars_stripped(self):
        """C0 控制字符（VLM 工件，must_defend U+0019 实测）进 tex 前剥除。"""
        from stage3_export import _tex_escape
        self.assertEqual(_tex_escape("abc\x19def"), "abcdef")
        self.assertEqual(_tex_escape("换行\n保留\t制表"), "换行\n保留\t制表")

    def test_checkmark_mapped(self):
        """✓/✔ → $\\checkmark$（FG 量表 (✓) 列 lmroman 缺字形实测）。"""
        from stage3_export import _tex_escape, _tex_math_sanitize
        self.assertEqual(_tex_escape("(✓)"), r"($\checkmark$)")
        self.assertEqual(_tex_math_sanitize("✓"), r"\checkmark")

    def test_notes_label_localized(self):
        """尾注标题随书语言：英文书 'Notes'（FG '注释' 缺字形实测），日文 '注'。"""
        html = ('<p>正文。</p><aside class="footnotes"><hr/>'
                '<p class="footnote">¹ orphan.</p></aside>')
        unit = {"kind": "chapter", "title": "Ch", "parts": [html], "subs": []}
        self.assertIn("\\paragraph{Notes}", render_unit_tex(unit, lang="en"))
        self.assertIn("\\paragraph{注释}", render_unit_tex(unit, lang="zh"))
        self.assertIn("**Notes**", render_unit_md(unit, lang="en"))

    def test_display_math_demoted_in_cell(self):
        """单元格内 display 数学降级行内（机械手册 21 处 Missing $ 级联实测）。"""
        html = ('<table><thead><tr><th>公式</th><th>说明</th></tr></thead>'
                '<tbody><tr><td><math alttext="\\Delta P" display="block"></math></td>'
                '<td>单元格</td></tr></tbody></table>')
        tex = render_unit_tex({"kind": "chapter", "title": "Ch", "parts": [html], "subs": []})
        self.assertNotIn("\\[\n", tex)
        self.assertIn("$\\Delta P$", tex)

    def test_col_spec_weighted_p(self):
        """longtable 列宽加权 p 列（'l' 列 4386pt Overfull 实测）。"""
        from stage3_export import _col_spec_tex
        rows = [["型号", "一段很长很长很长很长很长很长很长很长的说明文字"], ["G1", "短"]]
        spec = _col_spec_tex(rows, 2)
        self.assertIn("\\raggedright", spec)
        self.assertIn("p{", spec)
        self.assertNotIn("}{l}", spec)

    def test_bracket_cell_after_rowbreak(self):
        """非末行 \\ 后 \\relax：'[' 起头单元格不被吞成 \\\\[dimen]（机械手册
        '[图]'/'[图：…]' 单元格实测）；末行无 \\relax——\\bottomrule 的
        \\noalign 必须紧跟 \\\\（Misplaced \\noalign 599 实测）。"""
        html = ('<table><thead><tr><th>A</th><th>B</th></tr></thead>'
                '<tbody><tr><td>x</td><td>y</td></tr>'
                '<tr><td>[图]</td><td>说明</td></tr></tbody></table>')
        tex = render_unit_tex({"kind": "chapter", "title": "Ch", "parts": [html], "subs": []})
        self.assertRegex(tex, r"x & y \\\\ \\relax")
        self.assertRegex(tex, r"\[图\] & 说明 \\\\(\s*)\\bottomrule")
        self.assertNotIn("\\relax\\bottomrule", tex)

    def test_fullwidth_space_mapped(self):
        """U+3000 全角空格 → 空格（Times 无字形，机械手册 1582 处实测）。"""
        from stage3_export import _tex_escape
        self.assertEqual(_tex_escape("值　≦　☆"), "值 $\\leqq$ $\\star$")

    def test_text_shell_with_superscript_unwrapped(self):
        """\\text{^\\circ\\mathrm{C}} 文本壳塞上下标必炸 → 纯 ASCII 拆壳
        （机械手册 Missing $ 实测）；含 CJK 的合法 \\text 不动。"""
        from stage3_export import _tex_math_sanitize
        self.assertEqual(_tex_math_sanitize(r"(\text{^\circ\mathrm{C}})"),
                         r"(^\circ\mathrm{C})")
        # ℃ 先被 unicode 映射进壳内再拆（顺序事故，机械手册 l.12350 实测）
        self.assertEqual(_tex_math_sanitize(r"(\text{℃})"), r"(^\circ\mathrm{C})")
        self.assertEqual(_tex_math_sanitize(r"\text{实际值}"), r"\text{实际值}")


class TestMarkdownLayout(unittest.TestCase):
    def test_single_vs_split(self):
        with tempfile.TemporaryDirectory() as td:
            units = [_unit("chapter", "第一章 甲"), _unit("chapter", "第二章 乙")]
            single = export_markdown(units, Path(td) / "s", "书", "书", "", split=False)
            self.assertEqual(len(single), 1)
            self.assertIn("第二章 乙", single[0].read_text(encoding="utf-8"))
            split = export_markdown(units, Path(td) / "sp", "书", "书", "", split=True)
            # 分章形态自含交付：返回 <书名>_md/ 目录，内含 index.md + chapters/ + images/
            self.assertEqual(split, [Path(td) / "sp" / "书_md"])
            bundle = split[0]
            idx = (bundle / "index.md").read_text(encoding="utf-8")
            self.assertIn("chapters/00-第一章_甲.md", idx)
            self.assertTrue((bundle / "chapters" / "01-第二章_乙.md").is_file())
            self.assertTrue((bundle / "images").is_dir())

    def test_pandoc_front_matter(self):
        with tempfile.TemporaryDirectory() as td:
            out = export_markdown([_unit()], Path(td), "书", "我的书", "", dialect="pandoc")
            self.assertTrue(out[0].read_text(encoding="utf-8").startswith("---\ntitle: 我的书"))


_TABLE_MATH_HTML = """
<h2>第二章 微分</h2>
<table><thead><tr><th>导数公式</th></tr></thead>
<tbody><tr><td><math alttext="(x^{\\mu})#x27;=\\mu x^{\\mu-1}" display="inline"></math> 链式</td></tr></tbody></table>
<p>公式尾脚注 <math alttext="E=1\\;&lt;a href=&quot;#fn_1&quot;&gt;&lt;sup&gt;①&lt;/sup&gt;&lt;/a&gt;\\;," display="block"></math></p>
"""


class TestCleanLatex(unittest.TestCase):
    def test_alttext_sanitize(self):
        from stage3_export import _clean_latex
        # 实体残骸修复 + 泄漏标签剥除 + 不误杀正常 LaTeX
        self.assertEqual(_clean_latex("(x^{\\mu})#x27;=\\mu"), "(x^{\\mu})'=\\mu")
        self.assertEqual(_clean_latex('E=1\\;<a href="#fn_1"><sup>①</sup></a>\\;,'),
                         "E=1\\;①\\;,")
        self.assertEqual(_clean_latex("\\frac{1}{2}"), "\\frac{1}{2}")

    def test_table_cell_math_survives(self):
        unit = {"kind": "chapter", "title": "第二章 微分",
                "parts": [_TABLE_MATH_HTML], "subs": []}
        md = render_unit_md(unit)
        self.assertIn("$(x^{\\mu})'=\\mu x^{\\mu-1}$", md)  # 单元格公式不再扁平
        self.assertNotIn("#x27", md)
        self.assertIn("$$E=1\\;①\\;,$$", md)                # alttext 标签剥除
        tex = render_unit_tex(unit)
        self.assertIn("$(x^{\\mu})'=\\mu x^{\\mu-1}$", tex)
        self.assertNotIn("#x27", tex)
        self.assertIn("\\text{\\textcircled{1}}", tex)  # 数学模式圈码走 \textcircled


class TestExportBookLang(unittest.TestCase):
    def _mk_workdir(self, with_trans: bool) -> Path:
        td = Path(tempfile.mkdtemp())
        (td / "structure.json").write_text(json.dumps({
            "engine": "vlm", "metadata": {"title": "测试书", "language": "zh"},
            "toc_entries": [], "front_matter": [], "back_matter": [],
            "popo_blocks_file": "popo_blocks.json"}), encoding="utf-8")
        (td / "popo_blocks.json").write_text(json.dumps([
            {"id": 0, "type": "title", "content": "第一章 测试", "level": 1, "page": 1, "source_id": "t:0"},
            {"id": 1, "type": "text", "content": "正文。", "page": 1, "source_id": "t:1"},
        ]), encoding="utf-8")
        (td / "vlm").mkdir()
        (td / "vlm" / "x_content_list.json").write_text(json.dumps([
            {"type": "text", "text": "x", "bbox": [0, 0, 1, 1], "page_idx": 0}]), encoding="utf-8")
        if with_trans:
            (td / "translations.json").write_text(json.dumps({"t:1": "译文。"}), encoding="utf-8")
        return td

    def test_lang_selection(self):
        td = self._mk_workdir(with_trans=True)
        r = export_book(td, {"md"}, export_lang="both")
        names = [p.name for p in r["md"]]
        # 062 命名口径：原文直出原名，译文带语言后缀
        self.assertIn("测试书.md", names)
        self.assertIn("测试书_cn.md", names)
        # 平铺整 sid 键命中：译文进 trans 产物，原文产物不受影响
        orig = [p for p in r["md"] if p.name == "测试书.md"][0]
        trans = [p for p in r["md"] if p.name == "测试书_cn.md"][0]
        self.assertIn("译文。", trans.read_text(encoding="utf-8"))
        self.assertNotIn("译文。", orig.read_text(encoding="utf-8"))
        # auto：有译文用译文
        r2 = export_book(td, {"md"}, export_lang="auto")
        self.assertEqual([p.name for p in r2["md"]], ["测试书_cn.md"])
        # orig
        r3 = export_book(td, {"md"}, export_lang="orig")
        self.assertEqual([p.name for p in r3["md"]], ["测试书.md"])
        self.assertIn("正文。", r3["md"][0].read_text(encoding="utf-8"))

    def test_nested_translations_shape(self):
        # stage4 真实落盘 {"translations": {key: 译文}, "glossary": {...}}；
        # build_units 曾按平铺直读 → 译文导出静默退回原文（病例 061）
        td = self._mk_workdir(with_trans=False)
        (td / "translations.json").write_text(json.dumps(
            {"translations": {"t:1": "译文。"}, "glossary": {"Drude": "德鲁德"}}),
            encoding="utf-8")
        r = export_book(td, {"md"}, export_lang="both")
        orig = [p for p in r["md"] if p.name == "测试书.md"][0]
        trans = [p for p in r["md"] if p.name == "测试书_cn.md"][0]
        self.assertIn("译文。", trans.read_text(encoding="utf-8"))
        self.assertNotIn("译文。", orig.read_text(encoding="utf-8"))

    def test_both_split_gives_two_named_bundles(self):
        # 062：双出 + 分章 → 两个命名 bundle（原文 _md / 译文 _cn_md），
        # 交付层据此分仓，不再平铺互覆
        td = self._mk_workdir(with_trans=True)
        r = export_book(td, {"md"}, md_split=True, export_lang="both")
        names = sorted(p.name for p in r["md"])
        self.assertEqual(names, ["测试书_cn_md", "测试书_md"])

    def test_split_export_cleans_stale_chapters(self):
        # 分章导出整目录清写：两次导出间章题变化（如译文介入）不留旧章文件
        td = self._mk_workdir(with_trans=False)
        r1 = export_book(td, {"md"}, md_split=True)
        bundle = r1["md"][0]
        stale = bundle / "chapters" / "99-残留旧章.md"
        stale.write_text(" stale ", encoding="utf-8")
        r2 = export_book(td, {"md"}, md_split=True)
        self.assertFalse(stale.exists())
        self.assertTrue((r2["md"][0] / "chapters").is_dir())

    def test_images_dir_shipped_with_products(self):
        # images/ 落在工作目录与产物同邻；produced 只报文件/目录本体，
        # 交付层（pipeline._deliver）按 <书名>/<格式>/ 复制并附带 images/
        td = self._mk_workdir(with_trans=False)
        imgs = Path(td) / "vlm" / "images"
        imgs.mkdir(exist_ok=True)
        (imgs / "p0001_0.png").write_bytes(b"\x89PNG")
        r = export_book(td, {"md", "tex"})
        self.assertTrue((Path(td) / "images" / "p0001_0.png").is_file())
        self.assertTrue(all(p.is_file() for f in ("md", "tex") for p in r[f]))

    def test_front_back_matter_included(self):
        # 前页（前言 p1 keep）与后页（附录 p3 keep）不丢：md/tex 导出包含
        td = self._mk_workdir(with_trans=False)
        st = json.loads((Path(td) / "structure.json").read_text(encoding="utf-8"))
        st["front_matter"] = [{"type": "preface", "label": "前言",
                               "page_start": 1, "page_end": 1, "keep": True}]
        st["back_matter"] = [{"type": "appendix", "label": "附录",
                              "page_start": 3, "page_end": 3, "keep": True}]
        (Path(td) / "structure.json").write_text(
            json.dumps(st, ensure_ascii=False), encoding="utf-8")
        pb = json.loads((Path(td) / "popo_blocks.json").read_text(encoding="utf-8"))
        pb[0]["page"], pb[1]["page"] = 2, 2  # 正文 → p2
        pb.append({"id": 90, "type": "text", "content": "前言正文。",
                   "page": 1, "source_id": "t:1"})
        pb.append({"id": 91, "type": "text", "content": "附录正文。",
                   "page": 3, "source_id": "t:1"})
        (Path(td) / "popo_blocks.json").write_text(
            json.dumps(pb, ensure_ascii=False), encoding="utf-8")
        units = build_units(td, use_translations=False)
        titles = [u["title"] for u in units]
        self.assertEqual(titles[0], "前言")
        self.assertEqual(titles[-1], "附录")
        self.assertIn("第一章 测试", titles)
        self.assertIn("前言正文。", units[0]["parts"][0])

    def test_no_trans_falls_back_orig(self):
        td = self._mk_workdir(with_trans=False)
        r = export_book(td, {"md", "tex"}, export_lang="auto")
        self.assertIn("正文。", r["md"][0].read_text(encoding="utf-8"))
        self.assertTrue(r["tex"][0].read_text(encoding="utf-8").startswith("% !TeX"))

    def test_empty_engine_dir_skipped(self):
        """病例 054：structure.engine=hybrid（非缓存目录名），工作目录残留
        只有 vlm_state.db 的空壳 vlm/ → 必须跳过，继续找有缓存的 mineru/；
        否则空 content_list 让 body_range 塌空，md/tex 只剩前后页（秦汉史实测）。"""
        td = Path(tempfile.mkdtemp())
        (td / "structure.json").write_text(json.dumps({
            "engine": "hybrid", "metadata": {"title": "测试书", "language": "zh"},
            "toc_entries": [], "front_matter": [], "back_matter": [],
            "popo_blocks_file": "popo_blocks.json"}), encoding="utf-8")
        (td / "popo_blocks.json").write_text(json.dumps([
            {"id": 0, "type": "title", "content": "第一章 测试", "level": 1, "page": 1, "source_id": "t:0"},
            {"id": 1, "type": "text", "content": "正文。", "page": 1, "source_id": "t:1"},
        ], ensure_ascii=False), encoding="utf-8")
        # 空壳 vlm/（只有 state db，无缓存）+ 真缓存 mineru/
        (td / "vlm").mkdir()
        (td / "vlm" / "vlm_state.db").write_bytes(b"sqlite")
        (td / "mineru").mkdir()
        (td / "mineru" / "x_content_list.json").write_text(json.dumps([
            {"type": "text", "text": "x", "bbox": [0, 0, 1, 1], "page_idx": 0}]), encoding="utf-8")
        units = build_units(td, use_translations=False)
        self.assertIn("第一章 测试", [u["title"] for u in units])


class TestOrphanFootnotes(unittest.TestCase):
    """未锚定尾注（aside 无 id）：md 退化为显式注释列表、tex 注释列表，
    绝不产 [^]: 空标（QFT 90 处上标数字尾注实测）。"""
    _HTML_ORPHAN = """
    <p>正文一段。</p>
    <aside class="footnotes"><hr/>
    <p class="footnote">² 无锚尾注内容。</p></aside>
    """

    def test_split_chapter_images_up_one_level(self):
        """分章 md：chapters/ 内图片链接 '../images/…'（index.md 在包级保持
        'images/…'）——分章打开全部图片加载失败实测。"""
        from stage3_export import export_markdown
        unit = {"kind": "chapter", "title": "第一章 测试",
                "parts": ['<img src="images/p0001_0.png" alt="图"/>'], "subs": []}
        with tempfile.TemporaryDirectory() as td:
            bundle = export_markdown([unit], Path(td), "t", "测试书", "",
                                     split=True)[0]
            ch = next((bundle / "chapters").glob("*.md")).read_text(encoding="utf-8")
            self.assertIn("](../images/p0001_0.png)", ch)
            idx = (bundle / "index.md").read_text(encoding="utf-8")
            self.assertNotIn("](../images/", idx)

    def test_md_orphan(self):
        md = render_unit_md({"kind": "chapter", "title": "章", "parts": [self._HTML_ORPHAN]})
        self.assertNotIn("[^]:", md)
        self.assertIn("**注释**", md)
        self.assertIn("² 无锚尾注内容。", md)

    def test_tex_orphan(self):
        tex = render_unit_tex({"kind": "chapter", "title": "章", "parts": [self._HTML_ORPHAN]})
        self.assertIn("\\paragraph{注释}", tex)
        self.assertIn("无锚尾注内容", tex)


class TestTexUnreferencedFootnote(unittest.TestCase):
    """B1 hanyu 实证：脚注引用落在数学块内（HTML 无 noteref，只有 \textcircled）
    时，fndef 无 FNREF 对应；TeX 若不兜底会静默丢整条脚注（EPUB/md 完整）。
    规则：未被引用的 fndef 与未锚定尾注一并进章末注释列表（失败方向=多列不少列）。"""

    _HTML = """
    <p>正文，脚注引用在下面公式里。</p>
    <p><math alttext="\text{上义词}^{\\textcircled{1}}" display="block"></math></p>
    <aside class="footnotes"><hr/>
    <p class="footnote" id="fn_9"><a href="#fnref_9">①</a> 我们说的上义词（hyponym）相对的上坐标词（superordinate）。</p>
    </aside>
    """

    def test_unreferenced_footnote_kept_as_endnote(self):
        tex = render_unit_tex({"kind": "chapter", "title": "章",
                               "parts": [self._HTML]})
        self.assertIn(r"\paragraph{注释}", tex)
        self.assertIn("hyponym", tex)
        self.assertIn("superordinate", tex)

    def test_referenced_footnote_still_inline(self):
        html = ('<p>正文<a epub:type="noteref" id="fnref_1" href="#fn_1">①</a>。</p>'
                '<aside class="footnotes"><hr/><p class="footnote" id="fn_1">'
                '<a href="#fnref_1">①</a> 内联脚注内容。</p></aside>')
        tex = render_unit_tex({"kind": "chapter", "title": "章",
                               "parts": [html]})
        self.assertIn(r"\footnote{内联脚注内容。}", tex)
        self.assertNotIn(r"\paragraph{注释}", tex)


class TestTexGlyphFallback(unittest.TestCase):
    """B1 hanyu 实证：⇌/∵/∴ 未映射时 Times 缺字形（PDF □）→ amssymb 映射。"""

    def test_math_symbols_mapped(self):
        from stage3_export import _tex_math_sanitize
        out = _tex_math_sanitize("a ⇌ b ∵ c ∴ d")
        self.assertIn(r"\rightleftharpoons", out)
        self.assertIn(r"\because", out)
        self.assertIn(r"\therefore", out)
        self.assertNotIn("⇌", out)
        self.assertNotIn("∵", out)
        self.assertNotIn("∴", out)


class TestTexUserReportedFixes(unittest.TestCase):
    """B1 用户实测两处 TeX 显示层问题：
    ① 三线表右侧出头（列宽没扣 tabcolsep 内边距）；
    ② 标题编号与标题文字之间空格被 xeCJK 吞掉（PDF 显示「第一章语义研究」）。"""

    def test_col_spec_subtracts_tabcolsep(self):
        from stage3_export import _col_spec_tex
        spec = _col_spec_tex([["义位", "亲属关系", "性别", "长幼关系"],
                              ["丈夫", "(近亲属)", "+", "→"]], 4)
        self.assertIn("\\dimexpr", spec)
        self.assertIn("-8\\tabcolsep", spec)          # 2 * ncol
        self.assertNotIn("0.", spec)                  # 不再用裸比例线宽

    def test_title_numbering_space_preserved_in_tex(self):
        unit = {"kind": "chapter", "title": "第一章 语义研究", "parts": ["<p>正文。</p>"]}
        tex = render_unit_tex(unit)
        self.assertIn(r"\chapter*{第一章\hspace{0.45em}语义研究}", tex)
        self.assertIn(r"\addcontentsline{toc}{chapter}{第一章\hspace{0.45em}语义研究}", tex)
        unit2 = {"kind": "chapter", "title": "章", "parts": ["<h3>一 语言是人类的基本工具之一</h3>"]}
        tex2 = render_unit_tex(unit2)
        self.assertIn(r"\subsection*{一\hspace{0.45em}语言是人类的基本工具之一}", tex2)

    def test_title_without_numbering_unchanged(self):
        unit = {"kind": "chapter", "title": "序", "parts": ["<p>正文。</p>"]}
        tex = render_unit_tex(unit)
        self.assertIn("\\chapter*{序}", tex)
        self.assertNotIn("\u3000", tex.split("\\chapter*{")[1].split("}")[0])

    def test_md_keeps_plain_space(self):
        unit = {"kind": "chapter", "title": "第一章 语义研究", "parts": ["<p>正文。</p>"]}
        md = render_unit_md(unit)
        self.assertIn("## 第一章 语义研究", md)
        self.assertNotIn("\u3000", md)


class TestTexQuotes(unittest.TestCase):
    """病例 071：TeX 导出英文成对 ASCII 双引号方向（显示层窄守卫）。

    规则：偶数个 ASCII 双引号 → LaTeX 开/闭引号；落单/奇数 → 整串不动作；
    已存在弯引号、数学区不动；md/EPUB 发射器不受影响。失败方向 = 不动作。
    """

    @staticmethod
    def _unit(html, title="章"):
        return {"kind": "chapter", "title": title, "parts": [html], "subs": []}

    def test_pure_pair(self):
        from stage3_export import _tex_quotes
        self.assertEqual(_tex_quotes('"Society Must Be Defended"'),
                         "``Society Must Be Defended''")
        self.assertEqual(_tex_quotes('"a" and "b"'), "``a'' and ``b''")

    def test_pure_odd_untouched(self):
        # 落单 / 三个 → 整串原样（绝不制造半对引号）
        from stage3_export import _tex_quotes
        self.assertEqual(_tex_quotes('He said "hello'), 'He said "hello')
        self.assertEqual(_tex_quotes('"a" "b'), '"a" "b')
        self.assertEqual(_tex_quotes('"'), '"')
        self.assertEqual(_tex_quotes(""), "")

    def test_pure_curly_untouched(self):
        from stage3_export import _tex_quotes
        self.assertEqual(_tex_quotes("“弯引号”"), "“弯引号”")
        self.assertEqual(_tex_quotes('“a” and "b"'), "“a” and ``b''")

    def test_tex_escape_compat_and_opt_in(self):
        # 默认调用不变（兼容既有调用点）；单串路径显式 quotes=True
        from stage3_export import _tex_escape
        self.assertEqual(_tex_escape('"a"'), '"a"')
        self.assertEqual(_tex_escape('"a"', quotes=True), "``a''")
        self.assertEqual(_tex_escape('"a', quotes=True), '"a')   # 落单不动作
        self.assertEqual(_tex_escape('"a"', quotes=False), '"a"')

    def test_body_pair(self):
        tex = render_unit_tex(self._unit('<p>"Society Must Be Defended": lectures</p>'))
        self.assertIn("``Society Must Be Defended'': lectures", tex)
        self.assertNotIn('"Society', tex)

    def test_body_odd_untouched(self):
        tex = render_unit_tex(self._unit('<p>He said "hello</p>'))
        self.assertIn('He said "hello', tex)
        self.assertNotIn("``hello", tex)

    def test_body_three_quotes_untouched(self):
        tex = render_unit_tex(self._unit('<p>"a" "b</p>'))
        self.assertIn('"a" "b', tex)
        self.assertNotIn("``a", tex)

    def test_pair_across_math(self):
        # 开口/闭口分属两个文本段、中间是数学占位符 → 跨段共享状态配对
        html = '<p>"the value <math alttext="x" display="inline"></math>"</p>'
        tex = render_unit_tex(self._unit(html))
        self.assertIn("``the value $x$''", tex)
        self.assertNotIn('"the value', tex)

    def test_odd_across_math_untouched(self):
        html = '<p>"the value <math alttext="x" display="inline"></math></p>'
        tex = render_unit_tex(self._unit(html))
        self.assertIn('"the value $x$', tex)
        self.assertNotIn("``the", tex)

    def test_math_quotes_untouched(self):
        # math 占位符内部不经过文本引号转换
        html = ('<p>公式 <math alttext="a &quot;b&quot; c" display="inline">'
                '</math> 不动</p>')
        tex = render_unit_tex(self._unit(html))
        self.assertIn('$a "b" c$', tex)
        self.assertNotIn("``a", tex)

    def test_curly_quotes_untouched_in_body(self):
        tex = render_unit_tex(self._unit('<p>“弯引号” 与直引号 "直"</p>'))
        self.assertIn("“弯引号”", tex)          # 已存在弯引号不动
        self.assertIn("``直''", tex)     # ASCII 成对才转

    def test_title_path(self):
        unit = {"kind": "chapter", "title": '"Society Must Be Defended"',
                "parts": ["<p>正文。</p>"], "subs": []}
        tex = render_unit_tex(unit)
        self.assertIn("\\chapter*{``Society Must Be Defended''}", tex)
        self.assertIn("\\markboth{``Society Must Be Defended''}{}", tex)
        self.assertIn("\\addcontentsline{toc}{chapter}{``Society"
                      " Must Be Defended''}", tex)

    def test_heading_path(self):
        tex = render_unit_tex(self._unit('<h2>The "One"</h2><p>正文。</p>'))
        self.assertIn("\\section*{The ``One''}", tex)

    def test_caption_path(self):
        html = '<img src="images/p1.png" alt="The &quot;One&quot; figure"/>'
        tex = render_unit_tex(self._unit(html))
        self.assertIn("\\caption*{The ``One'' figure}", tex)

    def test_footnote_path(self):
        html = ('<p>正文<a epub:type="noteref" href="#fn_1">①</a>。</p>'
                '<aside class="footnotes"><hr/><p class="footnote" id="fn_1">'
                '<a href="#fnref_1">①</a> See "The One".</p></aside>')
        tex = render_unit_tex(self._unit(html))
        self.assertIn("\\footnote{See ``The One''.}", tex)

    def test_orphan_footnote_path(self):
        html = ('<p>正文。</p><aside class="footnotes"><hr/>'
                '<p class="footnote">² See "The One".</p></aside>')
        tex = render_unit_tex(self._unit(html))
        self.assertIn("``The One''", tex)
        self.assertNotIn('"The One"', tex)

    def test_table_cell_pair(self):
        html = ('<table><thead><tr><th>"H"</th><th>B</th></tr></thead>'
                '<tbody><tr><td>"x"</td><td>y</td></tr></tbody></table>')
        tex = render_unit_tex(self._unit(html))
        self.assertIn("\\textbf{``H''}", tex)
        self.assertIn("``x''", tex)

    def test_export_title_author_path(self):
        with tempfile.TemporaryDirectory() as td:
            p = export_tex([self._unit("<p>正文。</p>")], Path(td), "t",
                           '"Society Must Be Defended"', "", full=True, lang="en",
                           author='"Michel Foucault"')[0]
            txt = p.read_text(encoding="utf-8")
            self.assertIn("\\title{``Society Must Be Defended''}", txt)
            self.assertIn("\\author{``Michel Foucault''}", txt)

    def test_markdown_emitter_untouched(self):
        # 只影响 tex 显示层；md 发射器（EPUB 侧同理）内容不动
        md = render_unit_md(self._unit('<p>"Society Must Be Defended"</p>'))
        self.assertIn('"Society Must Be Defended"', md)
        self.assertNotIn("`", md)


# ---------------------------------------------------------------------------
# A2（2026-10-31 渲染层修复）：md 标题层级
#   书题唯一 H1 / front-back-编-章 H2 / 章内小节 H3+；编下章 H3（小节 H4）；
#   分章形态每章独立文件：章题 H1、小节 H2；同名作品/章不重复 H1（内容保留）。
# ---------------------------------------------------------------------------

def _unit_parts(kind, title, parts, matter=None):
    unit = {"kind": kind, "title": title, "title_display": title,
            "parts": parts, "subs": []}
    if matter is not None:
        unit["matter"] = matter
    return unit


def _headings(md_text):
    return [(len(m.group(1)), m.group(2))
            for m in (re.match(r"^(#{1,6})\s+(.*)$", ln)
                      for ln in md_text.splitlines()) if m]


def _body_lines(md_text):
    return [ln for ln in md_text.splitlines()
            if ln.strip() and not re.match(r"^#{1,6}\s", ln)]


class TestMarkdownHeadingHierarchy(unittest.TestCase):
    """A2：md 标题层级映射（书题 H1 唯一、单元 H2、小节相对下移）。"""

    _SECTION = "<h3>小节 甲</h3><p>小节正文。</p>"
    _BODY = "<p>正文。</p>"

    def test_single_file_hierarchy(self):
        units = [
            _unit_parts("chapter", "前页 甲", ["<h3>前页小节</h3>"], matter="front"),
            _unit_parts("chapter", "第一章 乙", [self._SECTION]),
            _unit_parts("chapter", "后页 丙", ["<h3>后页小节</h3>"], matter="back"),
        ]
        with tempfile.TemporaryDirectory() as td:
            md = export_markdown(units, Path(td), "书", "书题", "")[0].read_text(
                encoding="utf-8")
        heads = _headings(md)
        self.assertEqual([t for lv, t in heads if lv == 1], ["书题"])
        self.assertEqual([t for lv, t in heads if lv == 2],
                         ["前页 甲", "第一章 乙", "后页 丙"])
        self.assertEqual([t for lv, t in heads if lv == 3],
                         ["前页小节", "小节 甲", "后页小节"])

    def test_divider_chapter_nesting(self):
        units = [
            _unit_parts("divider", "第一部 编", ["<p>编引言。</p>"]),
            _unit_parts("chapter", "第一章 甲", [self._SECTION]),
        ]
        with tempfile.TemporaryDirectory() as td:
            md = export_markdown(units, Path(td), "书", "书题", "")[0].read_text(
                encoding="utf-8")
        heads = _headings(md)
        self.assertEqual([t for lv, t in heads if lv == 2], ["第一部 编"])
        self.assertEqual([t for lv, t in heads if lv == 3], ["第一章 甲"])
        self.assertEqual([t for lv, t in heads if lv == 4], ["小节 甲"])

    def test_title_level_parameter(self):
        unit = _unit_parts("chapter", "章题", [self._SECTION])
        md2 = render_unit_md(unit, title_level=2)
        self.assertEqual(_headings(md2)[0], (2, "章题"))
        self.assertIn((3, "小节 甲"), _headings(md2))
        md3 = render_unit_md(unit, title_level=3)
        self.assertEqual(_headings(md3)[0], (3, "章题"))
        self.assertIn((4, "小节 甲"), _headings(md3))

    def test_body_content_preserved_across_levels(self):
        unit = _unit_parts("chapter", "章题", [self._SECTION])
        rendered = {lv: render_unit_md(unit, title_level=lv) for lv in (1, 2, 3, 4)}
        bodies = {lv: _body_lines(md) for lv, md in rendered.items()}
        self.assertEqual(bodies[1], bodies[2])
        self.assertEqual(bodies[2], bodies[3])
        self.assertEqual(bodies[3], bodies[4])

    def test_split_chapter_h1_and_sections_h2(self):
        units = [_unit_parts("chapter", "第一章 甲", [self._SECTION])]
        with tempfile.TemporaryDirectory() as td:
            bundle = export_markdown(units, Path(td), "书", "书题", "",
                                     split=True)[0]
            chapter_md = next((bundle / "chapters").glob("*.md")).read_text(
                encoding="utf-8")
            index_md = (bundle / "index.md").read_text(encoding="utf-8")
        heads = _headings(chapter_md)
        self.assertEqual(heads[0], (1, "第一章 甲"))   # 独立文档：章题 H1
        self.assertIn((2, "小节 甲"), heads)           # 小节降到 H2
        self.assertIn("# 书题", index_md)              # 包级 index 书题 H1
        self.assertIn("## 目录", index_md)

    def test_duplicate_book_title_single_h1(self):
        # 「两个 H1 伊豆の踊子」：书题 H1 + 同名作品/章 H2，内容保留（不删标题）
        units = [_unit_parts("chapter", "同名书", [self._BODY])]
        with tempfile.TemporaryDirectory() as td:
            md = export_markdown(units, Path(td), "书", "同名书", "")[0].read_text(
                encoding="utf-8")
        self.assertEqual([t for lv, t in _headings(md) if lv == 1], ["同名书"])
        self.assertIn("## 同名书", md)
        self.assertIn("正文。", md)


if __name__ == "__main__":
    unittest.main(verbosity=2)
