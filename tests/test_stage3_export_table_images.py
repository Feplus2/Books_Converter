r"""task-8 P1：表格单元格内嵌图在 md/TeX 的可见占位 + 表后独立图片引用。

背景（math-stress 量化，jixie 机械设计手册）：593 张 popo 表中 91 张含
表内嵌图，共 **533 张 `<img>`**；旧口径 stage3_export 表格提取只取单元格
get_text（img 标签被剥掉），md/TeX **100% 静默丢失**，EPUB 正常。
（数据来源：_regress/agent-runs/bca-c-002/jixie/popo_blocks.json）

修复口径（Lead 拍板，2026-10-31）：
- 单元格保留可见占位：优先 alt/图名，缺省 `[图]`；多图按文档顺序空格连接；
- 表后按文档顺序补独立图片引用（md 图片语法 / TeX `\includegraphics`），
  图片文件由 `_copy_images` 现有逻辑带入产物 `images/`；
- 表格行列结构不变；脚注占位（FNREF）不被破坏。

样例：合成最小表 + 真实 jixie p20 id=134 的前两行（rowspan/colspan + 内嵌图）。
运行：.venv/Scripts/python.exe tests/test_stage3_export_table_images.py
"""
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from stage3_export import render_unit_md, render_unit_tex

# 合成样例：2 列 3 行；一张图有 alt（图名），一张无 alt（应为 [图]）
TABLE_WITH_IMGS = (
    "<table><tr><td>名称</td><td>图</td></tr>"
    "<tr><td>A</td><td><img src=\"images/a.jpg\" alt=\"图1\"/></td></tr>"
    "<tr><td>B</td><td><img src=\"images/b.jpg\"/></td></tr></table>"
)

# 真实 jixie 样例（id=134 p20，取前两 tr；1 张无 alt 内嵌图 + 多层 rowspan/colspan）
JIXIE_TABLE = "<table><tr><td rowspan=\"5\">直通式压注油杯(JB/T 7940.1-1995)</td><td rowspan=\"5\"><img src=\"images/136e66827bbad5e428f7a2ae23a0ab8b55ba611ec76cdede78afa1c386d6e2a7.jpg\"/></td><td colspan=\"3\" rowspan=\"5\">标记示例:d=M10×1,直通式压注油杯,标记为油杯 M10×1JB/T 7940.1-1995</td><td colspan=\"2\" rowspan=\"2\">d</td><td rowspan=\"2\">H</td><td colspan=\"2\" rowspan=\"2\">h</td><td rowspan=\"2\">h1</td><td colspan=\"4\">S</td><td colspan=\"3\" rowspan=\"2\">钢 球(GB/T 308.1-2013)</td></tr><tr><td colspan=\"2\">基本尺寸</td><td colspan=\"2\">极限偏差</td></tr></table>"

JIXIE_IMG = "images/136e66827bbad5e428f7a2ae23a0ab8b55ba611ec76cdede78afa1c386d6e2a7.jpg"

FOOTNOTE_TABLE = (
    "<table><tr><td>项</td><td>图</td></tr>"
    "<tr><td>A<a epub:type=\"noteref\" href=\"#fn_1\">①</a></td>"
    "<td><img src=\"images/f.jpg\"/></td></tr></table>"
    "<aside class=\"footnotes\"><hr/>"
    "<p class=\"footnote\" id=\"fn_1\"><a href=\"#fnref_1\">①</a> 图注说明。</p></aside>"
)


def _unit(html: str) -> dict:
    return {"kind": "chapter", "title": "第三章 测试", "parts": [html], "subs": []}


def _md_rows(md: str) -> list:
    """提取 md pipe 表行（去掉 GFM 分隔行），返回 cells。"""
    rows = []
    for ln in md.splitlines():
        s = ln.strip()
        if not s.startswith("|"):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if cells and all(re.fullmatch(r":?-{3,}:?", c) for c in cells):
            continue
        rows.append(cells)
    return rows


def _tex_rows(tex: str) -> list:
    r"""提取 longtable 行（去掉 \\、\relax、\midrule），返回 cells。"""
    start = tex.find("\\begin{longtable}")
    if start < 0:
        return []
    body = tex[start:tex.find("\\end{longtable}", start)]
    top = body.find("\\toprule\\relax")
    if top >= 0:
        body = body[top + len("\\toprule\\relax"):]
    body = body.split("\\bottomrule")[0]
    rows = []
    for ln in body.splitlines():
        s = ln.strip()
        if not s:
            continue
        s = re.sub(r"\\midrule(\\relax)?", "", s).strip()
        s = re.sub(r"\\\\\s*(\\relax)?\s*$", "", s).strip()
        if not s:
            continue
        rows.append([c.strip() for c in re.split(r"(?<!\\)&", s)])
    return rows


class TestImageCaptionDedupe(unittest.TestCase):
    """FIXLOG 122：图 alt 与图注段同文时，TeX 不再重复出图题（EPUB 不受影响）。"""

    def test_tex_drops_caption_alt_duplicate(self):
        unit = {"kind": "chapter", "title": "第三章 测试", "subs": [],
                "parts": ['<img src="images/a.jpg" alt="图 1-1 抗辩的分类"/>'
                          '<p class="no_indent"><small>图 1-1 抗辩的分类</small></p>']}
        tex = render_unit_tex(unit)
        self.assertEqual(tex.count("图 1-1 抗辩的分类"), 1)
        self.assertNotIn("\\caption*{图 1-1 抗辩的分类}", tex)
        self.assertIn("\\includegraphics", tex)

    def test_tex_keeps_caption_when_text_differs(self):
        unit = {"kind": "chapter", "title": "第三章 测试", "subs": [],
                "parts": ['<img src="images/a.jpg" alt="图 1-1"/>'
                          '<p class="no_indent"><small>补充说明文字</small></p>']}
        tex = render_unit_tex(unit)
        self.assertIn("\\caption*{图 1-1}", tex)
        self.assertIn("补充说明文字", tex)

    def test_md_keeps_alt_for_reader(self):
        """md 侧不改：alt 是图片替换文本，不丢可见图注。"""
        unit = {"kind": "chapter", "title": "第三章 测试", "subs": [],
                "parts": ['<img src="images/a.jpg" alt="图 1-1 抗辩的分类"/>'
                          '<p class="no_indent"><small>图 1-1 抗辩的分类</small></p>']}
        md = render_unit_md(unit)
        self.assertIn("![图 1-1 抗辩的分类](images/a.jpg)", md)
        self.assertIn("图 1-1 抗辩的分类", md)


class TestTableCellImages(unittest.TestCase):
    def test_md_cell_placeholder_and_refs(self):
        md = render_unit_md(_unit(TABLE_WITH_IMGS))
        rows = _md_rows(md)
        self.assertEqual(len(rows), 3)
        self.assertTrue(all(len(r) == 2 for r in rows))
        self.assertEqual(rows[1], ["A", "图1"])      # 有 alt → alt/图名占位
        self.assertEqual(rows[2], ["B", "[图]"])     # 无 alt → [图]
        self.assertIn("![图1](images/a.jpg)", md)    # 表后独立图片引用（有序）
        self.assertIn("![](images/b.jpg)", md)
        self.assertLess(md.index("![图1]"), md.index("![](images/b.jpg)"))

    def test_md_img_prefix_for_split_mode(self):
        md = render_unit_md(_unit(TABLE_WITH_IMGS), img_prefix="../")
        self.assertIn("](../images/a.jpg)", md)
        self.assertIn("](../images/b.jpg)", md)

    def test_tex_cell_placeholder_and_refs(self):
        tex = render_unit_tex(_unit(TABLE_WITH_IMGS))
        rows = _tex_rows(tex)
        self.assertEqual(len(rows), 3)
        self.assertTrue(all(len(r) == 2 for r in rows))
        self.assertIn("[图]", rows[2][1])
        self.assertIn("\\includegraphics[width=\\linewidth,height=0.92\\textheight,"
                      "keepaspectratio]{images/a.jpg}", tex)
        self.assertIn("\\includegraphics[width=\\linewidth,height=0.92\\textheight,"
                      "keepaspectratio]{images/b.jpg}", tex)
        self.assertIn("\\caption*{图1}", tex)
        self.assertLess(tex.index("{images/a.jpg}"), tex.index("{images/b.jpg}"))

    def test_no_img_table_emits_no_refs(self):
        clean = "<table><tr><td>甲</td><td>乙</td></tr><tr><td>1</td><td>2</td></tr></table>"
        md = render_unit_md(_unit(clean))
        tex = render_unit_tex(_unit(clean))
        self.assertNotIn("![", md)
        self.assertNotIn("includegraphics", tex)

    def test_footnote_placeholder_preserved(self):
        md = render_unit_md(_unit(FOOTNOTE_TABLE))
        row = _md_rows(md)[1]
        self.assertIn("[^1]", row[0])       # 脚注占位不被图片逻辑破坏
        self.assertIn("[图]", row[1])
        self.assertIn("[^1]: 图注说明。", md)
        tex = render_unit_tex(_unit(FOOTNOTE_TABLE))
        self.assertIn("\\footnote{图注说明。}", tex)

    def test_real_jixie_table_grid_and_images(self):
        md = render_unit_md(_unit(JIXIE_TABLE))
        rows = _md_rows(md)
        self.assertEqual(len(rows), 2)                    # 行数不变（2 个 tr）
        self.assertTrue(all(len(r) == 18 for r in rows))  # 展开后统一 18 列
        self.assertEqual(rows[0][1], "[图]")              # 内嵌图可见占位
        self.assertEqual(rows[0][0], "直通式压注油杯(JB/T 7940.1-1995)")
        self.assertEqual(rows[1][11], "基本尺寸")          # rowspan/colspan 网格位置
        self.assertEqual(rows[1][13], "极限偏差")
        self.assertIn(f"![]({JIXIE_IMG})", md)
        tex = render_unit_tex(_unit(JIXIE_TABLE))
        self.assertIn("\\includegraphics[width=\\linewidth,height=0.92\\textheight,"
                      "keepaspectratio]{" + JIXIE_IMG + "}", tex)
        self.assertEqual(len(_tex_rows(tex)), 2)


class TestCaptionStyle(unittest.TestCase):
    """用户验收（2026-11-04）：图注要跟正文区分——md 斜体段、TeX 居中+小字号。"""

    def _unit(self):
        return {"kind": "chapter", "title": "第三章 测试", "subs": [],
                "parts": ['<img src="images/a.jpg" alt="图 1-1 说明"/>'
                          '<p class="caption"><small>图 1-1 说明</small></p>']}

    def test_tex_caption_centered_small(self):
        from stage3_export import render_unit_tex
        tex = render_unit_tex(self._unit())
        self.assertIn("\\begin{center}\\small 图 1-1 说明\\end{center}", tex)
        self.assertNotIn("\\caption*{图 1-1 说明}", tex)  # dedupe：不重复出图题

    def test_md_caption_italic(self):
        from stage3_export import render_unit_md
        md = render_unit_md(self._unit())
        self.assertIn("*图 1-1 说明*", md)

    def test_caption_content_preserved(self):
        from stage3_export import render_unit_tex
        tex = render_unit_tex(self._unit())
        self.assertEqual(tex.count("图 1-1 说明"), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
