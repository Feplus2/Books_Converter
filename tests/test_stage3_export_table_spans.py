"""md/TeX 表格 colspan/rowspan 展开验收（task-8）。

背景（T2 报告 §5.1，hanyu 实测）：
- 修复前 `stage3_export._walk()` 的 table 分支只按 `<tr>` 顺序收集 `<td>` 文本，
  **丢弃 colspan/rowspan**；md/TeX 发射器只把各行按 `max(len)` 补尾空，
  合并单元格之后的单元格整体左移 → 例：p372 姻亲表 md 曾产出
  `| 岳父 WF | тесть |  |  |  |`（应为 `|  | 岳父 WF |  |  | тесть |`）。
- EPUB 走 HTML 原样（浏览器按 span 渲染）不受影响，本修复只动 md/TeX 共用事件流。

状态：**task-8 已实现**（2026-10-31）。实现：`_walk` 的 table 分支调
`_expand_table_grid()` 生成显式网格（失败方向=回退旧口径，不新增/丢失文本）。
展开口径（Lead 拍板 A，详见 T2-span展开-只读准备.md）：
- colspan=c → 该格取文本，其后 c-1 格置空；
- rowspan=r → 全表按网格占用计算，被覆盖的下方格置空（文本不重复，内容守卫恒友好）；
- TeX 不引 multirow（longtable 跨页 + multirow 已知不稳），同样展开。

样例来源：hanyu 工作区 popo_blocks.json（2026-10-31 T2 修复后状态；页图核对见
_regress/agent-runs/bca-b-001/evidence_hanyu/t2_src_tables/）。
运行：.venv/Scripts/python.exe tests/test_stage3_export_table_spans.py
"""
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from stage3_export import render_unit_md, render_unit_tex

# ---------------------------------------------------------------------------
# 真实 hanyu 表 HTML 样例（popo_blocks.json）
# ---------------------------------------------------------------------------

# p70 id=314：已修复的干净 4 列表（无 span）——展开逻辑的恒等用例
P70_CLEAN = "<table><tr><td>义位</td><td>亲属关系</td><td>性别</td><td>长幼关系</td></tr><tr><td>丈夫</td><td>(近亲属)←→(配偶关系)</td><td>+(男性)</td><td></td></tr><tr><td>妻子</td><td>(近亲属)←→(配偶关系)</td><td>-(男性)</td><td></td></tr><tr><td>父亲</td><td>(近亲属)→(生育关系)</td><td>+(男性)</td><td></td></tr><tr><td>母亲</td><td>(近亲属)→(生育关系)</td><td>-(男性)</td><td></td></tr><tr><td>儿子</td><td>(近亲属)←(生育关系)</td><td>+(男性)</td><td></td></tr><tr><td>女儿</td><td>(近亲属)←(生育关系)</td><td>-(男性)</td><td></td></tr><tr><td>哥哥</td><td>(近亲属)←→(同胞关系)</td><td>+(男性)</td><td>→(年长)</td></tr><tr><td>弟弟</td><td>(近亲属)←→(同胞关系)</td><td>+(男性)</td><td>←(年长)</td></tr><tr><td>姐姐</td><td>(近亲属)←→(同胞关系)</td><td>-(男性)</td><td>→(年长)</td></tr><tr><td>妹妹</td><td>(近亲属)←→(同胞关系)</td><td>-(男性)</td><td>←(年长)</td></tr></table>"

# p442 id=3293：显式 2 列×3 行网格（T2 已改为无 span）——恒等用例
P442_EXPLICIT = "<table><tr><td>语言的有形方面</td><td>语音</td></tr><tr><td></td><td>语素↓词→词组→句</td></tr><tr><td>语言的无形方面</td><td>义素→义位→义丛→句义↑语素义</td></tr></table>"

# p47 id=208：表头 colspan=3（"单数"跨阳性/中性/阴性三列）——横向合并用例
P47_COLSPAN_HEADER = "<table><tr><td colspan=\"3\">单数</td><td>复数</td></tr><tr><td>阳性</td><td>中性</td><td>阴性</td><td>三性相同</td></tr><tr><td>великий(伟大的)</td><td>великое</td><td>великая</td><td>великие</td></tr><tr><td>новый(新的)</td><td>новое</td><td>новая</td><td>новые</td></tr><tr><td>хороший(好的)</td><td>хорошее</td><td>хорошая</td><td>хорошие</td></tr></table>"

# p363 id=2883：多行 rowspan 分组（汉语×4、英语×5）+ 印刷空行——纵向合并用例
P363_ROWSPAN_BLOCKS = "<table><tr><td rowspan=\"4\">汉语</td><td>早点</td><td>(餐)</td><td>(第一)</td><td>-(正式)</td><td rowspan=\"4\"></td></tr><tr><td>早饭</td><td>(餐)</td><td>(第一)</td><td>+(正式)</td></tr><tr><td>午饭</td><td>(餐)</td><td>(第二)</td><td>+(正式)</td></tr><tr><td>晚饭</td><td>(餐)</td><td>(第三)</td><td>+(正式)</td></tr><tr><td rowspan=\"5\">英语</td><td>breakfast</td><td>(餐)</td><td>(第一)</td><td rowspan=\"5\"></td><td>-(主要)</td></tr><tr><td>lunch</td><td>(餐)</td><td>(第二)</td><td>-(主要)</td></tr><tr><td>dinner</td><td>(餐)</td><td>(第三)v</td><td>+(主要)</td></tr><tr><td></td><td></td><td>(第二)</td><td></td></tr><tr><td>supper</td><td>(餐)</td><td>(第三)</td><td>-(主要)</td></tr></table>"

# p372 id=2926：最大规模 rowspan 分组（19 行×5 列，组号/译词跨行）——纵向合并用例
P372_ROWSPAN_GROUPS = "<table><tr><td></td><td>汉语</td><td>英语</td><td>法语</td><td>俄语</td></tr><tr><td rowspan=\"2\">1</td><td>公公 HF</td><td rowspan=\"2\">father-in-lawH/WF</td><td rowspan=\"2\">beau-père</td><td>свёкор</td></tr><tr><td>岳父 WF</td><td>тесть</td></tr><tr><td rowspan=\"2\">2</td><td>婆婆 HM</td><td rowspan=\"2\">mother-in-lawH/WM</td><td rowspan=\"2\">belle-mère</td><td>свекровь</td></tr><tr><td>岳母 WM</td><td>тёща</td></tr><tr><td rowspan=\"6\">3</td><td>大伯子 HBe</td><td rowspan=\"6\">brother-in-law(H/WB)/(SH)</td><td rowspan=\"6\">beau-frère</td><td rowspan=\"2\">деверьHB</td></tr><tr><td>小叔子 HBy</td></tr><tr><td>内兄 WBe</td><td rowspan=\"2\">шуринWB</td></tr><tr><td>内弟 WBy</td></tr><tr><td>姐夫 SeH</td><td rowspan=\"2\">зятьS/dH</td></tr><tr><td>妹夫 SyH</td></tr><tr><td rowspan=\"6\">4</td><td>大姑子 HSe</td><td rowspan=\"6\">sister-in-law(H/WS)/(BW)</td><td rowspan=\"6\">belle-soeur</td><td rowspan=\"2\">золовкаНS</td></tr><tr><td>小姑子 HSy</td></tr><tr><td>大姨子 WSe</td><td rowspan=\"2\">свояченицаШS</td></tr><tr><td>小姨子 WSy</td></tr><tr><td>嫂子 BeW</td><td rowspan=\"2\">невесткаВ/sW</td></tr><tr><td>弟媳妇 ByW</td></tr><tr><td>5</td><td>女婿 dH</td><td>son-in-law</td><td>beau-fils</td><td>зятьS/dH</td></tr><tr><td>6</td><td>儿媳妇 sW</td><td>daughter-in-law</td><td>belle-fille</td><td>невесткаВ/sW</td></tr></table>"

# 期望网格（展开口径：colspan→首格有值余空；rowspan→首行有值余空；不重复文本）
P70_EXPECTED = [["义位","亲属关系","性别","长幼关系"],["丈夫","(近亲属)←→(配偶关系)","+(男性)",""],["妻子","(近亲属)←→(配偶关系)","-(男性)",""],["父亲","(近亲属)→(生育关系)","+(男性)",""],["母亲","(近亲属)→(生育关系)","-(男性)",""],["儿子","(近亲属)←(生育关系)","+(男性)",""],["女儿","(近亲属)←(生育关系)","-(男性)",""],["哥哥","(近亲属)←→(同胞关系)","+(男性)","→(年长)"],["弟弟","(近亲属)←→(同胞关系)","+(男性)","←(年长)"],["姐姐","(近亲属)←→(同胞关系)","-(男性)","→(年长)"],["妹妹","(近亲属)←→(同胞关系)","-(男性)","←(年长)"]]
P442_EXPECTED = [["语言的有形方面","语音"],["","语素↓词→词组→句"],["语言的无形方面","义素→义位→义丛→句义↑语素义"]]
P47_EXPECTED = [["单数","","","复数"],["阳性","中性","阴性","三性相同"],["великий(伟大的)","великое","великая","великие"],["новый(新的)","новое","новая","новые"],["хороший(好的)","хорошее","хорошая","хорошие"]]
P363_EXPECTED = [["汉语","早点","(餐)","(第一)","-(正式)",""],["","早饭","(餐)","(第一)","+(正式)",""],["","午饭","(餐)","(第二)","+(正式)",""],["","晚饭","(餐)","(第三)","+(正式)",""],["英语","breakfast","(餐)","(第一)","","-(主要)"],["","lunch","(餐)","(第二)","","-(主要)"],["","dinner","(餐)","(第三)v","","+(主要)"],["","","","(第二)","",""],["","supper","(餐)","(第三)","","-(主要)"]]
P372_EXPECTED = [["","汉语","英语","法语","俄语"],["1","公公 HF","father-in-lawH/WF","beau-père","свёкор"],["","岳父 WF","","","тесть"],["2","婆婆 HM","mother-in-lawH/WM","belle-mère","свекровь"],["","岳母 WM","","","тёща"],["3","大伯子 HBe","brother-in-law(H/WB)/(SH)","beau-frère","деверьHB"],["","小叔子 HBy","","",""],["","内兄 WBe","","","шуринWB"],["","内弟 WBy","","",""],["","姐夫 SeH","","","зятьS/dH"],["","妹夫 SyH","","",""],["4","大姑子 HSe","sister-in-law(H/WS)/(BW)","belle-soeur","золовкаНS"],["","小姑子 HSy","","",""],["","大姨子 WSe","","","свояченицаШS"],["","小姨子 WSy","","",""],["","嫂子 BeW","","","невесткаВ/sW"],["","弟媳妇 ByW","","",""],["5","女婿 dH","son-in-law","beau-fils","зятьS/dH"],["6","儿媳妇 sW","daughter-in-law","belle-fille","невесткаВ/sW"]]


def _unit(html: str) -> dict:
    """最小章单元（与 tests/test_stage3_export.py 同构）。"""
    return {"kind": "chapter", "title": "第三章 测试", "parts": [html], "subs": []}


def _md_rows(md: str) -> list:
    """从渲染后的 md 里提取连续 pipe 表行（去掉 GFM 分隔行），返回 cells 列表。"""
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
    r"""从渲染后的 tex 中提取 longtable 行（去掉行尾换行宏与 \relax / \midrule），返回 cells。"""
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
        # 单元格内字面 & 已由发射器转义为 \&；只按未转义的 & 分列（空首格 "& x" 也要算一列）
        rows.append([c.strip() for c in re.split(r"(?<!\\)&", s)])
    return rows


def _plain_text(html: str) -> str:
    return re.sub(r"\s+", "", re.sub(r"<[^>]+>", "", html))


class TestCleanTablesNoRegression(unittest.TestCase):
    """无 span 的表：内容与列数必须保持不变（现在即应通过）。"""

    def test_p70_clean_md_identity(self):
        rows = _md_rows(render_unit_md(_unit(P70_CLEAN)))
        self.assertEqual(rows, P70_EXPECTED)

    def test_p70_clean_tex_identity(self):
        rows = _tex_rows(render_unit_tex(_unit(P70_CLEAN)))
        self.assertEqual(len(rows), len(P70_EXPECTED))
        self.assertTrue(all(len(r) == 4 for r in rows))

    def test_p442_explicit_grid_md_identity(self):
        rows = _md_rows(render_unit_md(_unit(P442_EXPLICIT)))
        self.assertEqual(rows, P442_EXPECTED)

    def test_p442_explicit_grid_tex_identity(self):
        rows = _tex_rows(render_unit_tex(_unit(P442_EXPLICIT)))
        self.assertEqual(len(rows), len(P442_EXPECTED))
        self.assertTrue(all(len(r) == 2 for r in rows))


class TestSpanExpansion(unittest.TestCase):
    """span 展开验收（task-8 已实现）：md/TeX 每个数据行都应是完整网格。"""

    def test_p47_header_colspan_md(self):
        rows = _md_rows(render_unit_md(_unit(P47_COLSPAN_HEADER)))
        self.assertEqual(rows, P47_EXPECTED)

    def test_p47_header_colspan_tex(self):
        rows = _tex_rows(render_unit_tex(_unit(P47_COLSPAN_HEADER)))
        self.assertEqual(len(rows), len(P47_EXPECTED))
        self.assertTrue(all(len(r) == 4 for r in rows))

    def test_p363_rowspan_blocks_md(self):
        rows = _md_rows(render_unit_md(_unit(P363_ROWSPAN_BLOCKS)))
        self.assertEqual(rows, P363_EXPECTED)

    def test_p363_rowspan_blocks_tex(self):
        rows = _tex_rows(render_unit_tex(_unit(P363_ROWSPAN_BLOCKS)))
        self.assertEqual(len(rows), len(P363_EXPECTED))
        self.assertTrue(all(len(r) == 6 for r in rows))

    def test_p372_rowspan_groups_md(self):
        rows = _md_rows(render_unit_md(_unit(P372_ROWSPAN_GROUPS)))
        self.assertEqual(rows, P372_EXPECTED)

    def test_p372_rowspan_groups_tex(self):
        rows = _tex_rows(render_unit_tex(_unit(P372_ROWSPAN_GROUPS)))
        self.assertEqual(len(rows), len(P372_EXPECTED))
        self.assertTrue(all(len(r) == 5 for r in rows))

    def test_span_expansion_no_text_added_or_lost(self):
        """内容守卫：展开只搬位置不加字——拼回全文 == 原 HTML 去标签去空白。"""
        for html in (P47_COLSPAN_HEADER, P363_ROWSPAN_BLOCKS, P372_ROWSPAN_GROUPS):
            rows = _md_rows(render_unit_md(_unit(html)))
            got = re.sub(r"\s+", "", "".join("".join(r) for r in rows))
            self.assertEqual(got, _plain_text(html))


if __name__ == "__main__":
    unittest.main(verbosity=2)
