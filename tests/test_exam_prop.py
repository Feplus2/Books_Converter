"""exam.prop_checks 回归：无金标体检的三条 "不该出现" 规则。

覆盖每条的 正例 / 反例 / 边界（宁可漏报的方向）：
- marker_leak：奇数 $ 不报、table/image 不看、$39^{\\circ}$ C 要报
- cross_page_dup：自然续写不报、中间位置重复报、块长 <40 不报、19/20 字分界、
  数字密集的重叠（索引页/数字表）不报
- header_leak：5 页不报 / 6 页报、带页码书眉可聚合、非页顶底不报、坏 bbox 跳过

运行：PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe tests/test_exam_prop.py
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from exam import prop_checks as pc  # noqa: E402


def blk(content, page, type_="text", bid=0, bbox=None):
    """手造 popo 块。bbox 用 SPEC 的字符串形态；显式传 list 时原样保留。"""
    b = {"type": type_, "content": content, "page": page, "id": bid}
    if bbox is not None:
        b["bbox"] = bbox
    return b


# 跨页测试用的固定片段
TAIL = "上一页末尾自然延续下来的一句话内容文本甲乙"          # 21 字，>=20
DUP20 = "跨页重复二十个字符的测试样本甲乙丙丁戊己"            # 20 字
DUP19 = "跨页重复十九个字符的测试样本甲乙丙丁戊"              # 19 字


class TestMarkerLeak(unittest.TestCase):
    def test_footnote_superscripts_whitelisted(self):
        """脚注上标 $^{①}$ / $^{10}$ / 裸 ^{26} 是中间稿约定，不算泄漏。"""
        blocks = [
            blk("批判政策学 $^{①}$", 9, bid=1),
            blk("eighteenth century, $^{10}$ and Montesquieu$^{11}$", 9, bid=2),
            blk("another conception of power.^{26}", 9, bid=3),
        ]
        self.assertEqual(pc.check_marker_leak(blocks), [])

    def test_superscript_does_not_mask_real_leak(self):
        """同一块里既有脚注上标又有 $39^{\\circ}$ C：真泄漏仍要报。"""
        out = pc.check_marker_leak([blk("体温 $39^{\\circ}$ C 左右 $^{①}$", 7, bid=1)])
        self.assertEqual(len(out), 1)

    def test_inline_math_with_degree_reported(self):
        """$39^{\\circ}$ C：真实病例形态，必须报且只报一条。"""
        out = pc.check_marker_leak([blk("体温 $39^{\\circ}$ C 左右", 7, bid=11)])
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["check"], "marker_leak")
        self.assertEqual(out[0]["page"], 7)
        self.assertEqual(out[0]["block_id"], 11)
        self.assertIn("$39", out[0]["snippet"])

    def test_odd_dollar_count_not_reported(self):
        """$ 总数为奇数：可能只是货币符号，宁可漏报。"""
        blocks = [blk("价格 $3 到 $5，共 $8 元", 3, bid=1)]
        self.assertEqual(pc.check_marker_leak(blocks), [])

    def test_table_and_image_blocks_skipped(self):
        """HTML 表格/图片块本来就带标签，不检查。"""
        blocks = [
            blk("<td>1</td><td>2</td>", 4, type_="table", bid=1),
            blk("**图注**", 4, type_="image", bid=2),
        ]
        self.assertEqual(pc.check_marker_leak(blocks), [])

    def test_plain_text_no_marker(self):
        """正常正文（含单个词内下划线之外的普通标点）不报。"""
        blocks = [blk("这是一段普通的正文，没有数学公式。", 5, bid=1)]
        self.assertEqual(pc.check_marker_leak(blocks), [])

    def test_html_br_and_bold_reported(self):
        """<br> 与 Markdown 加粗都是泄漏形态。"""
        blocks = [
            blk("第一段<br>第二段", 6, bid=1),
            blk("这里是**重点内容**说明", 6, bid=2),
        ]
        out = pc.check_marker_leak(blocks)
        self.assertEqual([f["block_id"] for f in out], [1, 2])

    def test_subscript_and_footnote_type(self):
        """_{...} 下标 + page_footnote 类型也在检查范围内。"""
        blocks = [blk("x_{i} 表示第 i 项", 8, bid=1),
                  blk("圆周 \\circ 说明", 8, type_="page_footnote", bid=2)]
        self.assertEqual(len(pc.check_marker_leak(blocks)), 2)

    def test_title_type_checked(self):
        """title 类型同样检查（章标题里的 \\times 是真实泄漏）。"""
        out = pc.check_marker_leak([blk("第 2\\times 3 章", 9, type_="title", bid=1)])
        self.assertEqual(len(out), 1)

    def test_one_finding_per_block(self):
        """一个块命中多个模式也只报第一条。"""
        out = pc.check_marker_leak([blk("$a$ 与 **b** 都在", 10, bid=1)])
        self.assertEqual(len(out), 1)

    def test_snippet_context_limited(self):
        """snippet 前后各不超过 30 字。"""
        long = "甲" * 100 + "$x$" + "乙" * 100
        out = pc.check_marker_leak([blk(long, 11, bid=1)])
        self.assertEqual(len(out), 1)
        self.assertLessEqual(len(out[0]["snippet"]), 3 + 60)

    def test_txt_split_replaced(self):
        """content 里的 <|txt_split|> 先替换成空格，不影响命中。"""
        out = pc.check_marker_leak([blk("温度 $39<|txt_split|>^{\\circ}$", 12, bid=1)])
        self.assertEqual(len(out), 1)


class TestCrossPageDup(unittest.TestCase):
    def _pages(self, a, b, pa=1, pb=2, bid_a=1, bid_b=2):
        return [blk(a, pa, bid=bid_a), blk(b, pb, bid=bid_b)]

    def test_latin_short_overlap_not_reported(self):
        """英文去空格后 30 字的常见短语重合 < 60 -> 不报（真书里 81 条误报的来源）。"""
        phrase = "thelevelofstrategicintelligibility"          # 34 个拉丁字母
        a = "a" * 40 + phrase + "b" * 40
        b = "c" * 40 + phrase + "d" * 40
        self.assertEqual(pc.check_cross_page_dup(self._pages(a, b)), [])

    def test_latin_long_overlap_reported(self):
        """英文重合 >= 60 字 -> 仍然报。"""
        phrase = ("thelevelofstrategicintelligibilityofdiscourseisinfactthe"
                  "levelofstrategicintelligibility")           # > 60 个拉丁字母
        a = "a" * 40 + phrase + "b" * 40
        b = "c" * 40 + phrase + "d" * 40
        self.assertEqual(len(pc.check_cross_page_dup(self._pages(a, b))), 1)

    def test_natural_continuation_not_reported(self):
        """上页末尾与下页开头相连 = 自然续写，不报。"""
        a = "甲" * 40 + TAIL
        b = TAIL + "乙" * 40
        self.assertEqual(pc.check_cross_page_dup(self._pages(a, b)), [])

    def test_numeric_index_overlap_not_reported(self):
        """索引页同一行合法跨页重复（数字占比高）-> 不报（defend p326→327 形态）。"""
        line = "absolute, 120-22, 128-29, 136, 152-54, 170, 200, 203"
        a = "甲" * 40 + line + "乙" * 40
        b = "丙" * 40 + line + "丁" * 40
        self.assertEqual(pc.check_cross_page_dup(self._pages(a, b)), [])

    def test_low_digit_overlap_still_reported(self):
        """只有零星数字的重叠仍要报：守卫只看数字占比是否达 15%。"""
        phrase = "第3章跨页重复二十个字符的内容样本甲乙丙丁"
        self.assertEqual(len(phrase), 21)
        a = "甲" * 40 + phrase + "乙" * 40
        b = "丙" * 40 + phrase + "丁" * 40
        self.assertEqual(len(pc.check_cross_page_dup(self._pages(a, b))), 1)

    def test_middle_repeat_reported(self):
        """重合落在两块中间（距边界 >10 字）-> 报，页码记 P+1。"""
        a = "甲" * 30 + DUP20 + "乙" * 30
        b = "丙" * 30 + DUP20 + "丁" * 30
        out = pc.check_cross_page_dup(self._pages(a, b, pa=5, pb=6, bid_a=51, bid_b=52))
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["check"], "cross_page_dup")
        self.assertEqual(out[0]["page"], 6)
        self.assertEqual(out[0]["block_id"], 52)
        self.assertEqual(out[0]["evidence"]["overlap_len"], 20)
        self.assertEqual(out[0]["evidence"]["from_page"], 5)

    def test_block_shorter_than_40_not_reported(self):
        """上页末块 norm 只有 30 字 -> 不比对。"""
        a = DUP20 + "甲" * 10                    # 30 < 40
        b = "丙" * 20 + DUP20 + "丁" * 10
        self.assertEqual(pc.check_cross_page_dup(self._pages(a, b)), [])

    def test_overlap_19_not_reported(self):
        """公共子串 19 字 < 20 阈值 -> 不报。"""
        a = "甲" * 30 + DUP19 + "乙" * 30
        b = "丙" * 30 + DUP19 + "丁" * 30
        self.assertEqual(pc.check_cross_page_dup(self._pages(a, b)), [])

    def test_overlap_20_reported(self):
        """公共子串正好 20 字 -> 报（分界点）。"""
        a = "甲" * 30 + DUP20 + "乙" * 30
        b = "丙" * 30 + DUP20 + "丁" * 30
        self.assertEqual(len(pc.check_cross_page_dup(self._pages(a, b))), 1)

    def test_uses_last_and_first_text_block(self):
        """取上页最后一个 text 块与下页第一个 text 块；中间夹的块不参与。"""
        blocks = [
            blk("甲" * 30 + DUP20 + "乙" * 30, 3, bid=1),
            blk("无关的中段内容" * 5, 3, bid=2),
            blk("无关的下页首块" * 5, 4, bid=3),
            blk("丙" * 30 + DUP20 + "丁" * 30, 4, bid=4),
        ]
        self.assertEqual(pc.check_cross_page_dup(blocks), [])

    def test_title_blocks_ignored(self):
        """只有 type=text 参与跨页比对。"""
        blocks = [
            blk("甲" * 30 + DUP20 + "乙" * 30, 1, type_="title", bid=1),
            blk("丙" * 30 + DUP20 + "丁" * 30, 2, type_="title", bid=2),
        ]
        self.assertEqual(pc.check_cross_page_dup(blocks), [])

    def test_non_adjacent_pages_not_compared(self):
        """页号不连续（1 与 3）不做相邻页比对。"""
        a = "甲" * 30 + DUP20 + "乙" * 30
        b = "丙" * 30 + DUP20 + "丁" * 30
        self.assertEqual(pc.check_cross_page_dup(self._pages(a, b, pa=1, pb=3)), [])


TOP = "[0.1,0.05,0.9,0.08]"
BOTTOM = "[0.1,0.94,0.9,0.97]"
MIDDLE = "[0.1,0.4,0.9,0.6]"


class TestHeaderLeak(unittest.TestCase):
    def _headers(self, n_pages, text_fn, bbox=TOP):
        return [blk(text_fn(i), i, bid=100 + i, bbox=bbox) for i in range(1, n_pages + 1)]

    def test_five_pages_not_reported(self):
        """同一短文本只出现 5 个不同页 -> 不报。"""
        blocks = self._headers(5, lambda i: "某某书 前言")
        self.assertEqual(pc.check_header_leak(blocks), [])

    def test_six_pages_reported(self):
        """6 个不同页 -> 每块报一条。"""
        blocks = self._headers(6, lambda i: "某某书 前言")
        out = pc.check_header_leak(blocks)
        self.assertEqual(len(out), 6)
        self.assertTrue(all(f["check"] == "header_leak" for f in out))
        self.assertEqual(sorted(f["page"] for f in out), [1, 2, 3, 4, 5, 6])

    def test_page_numbered_header_aggregates(self):
        """'第三章 123' / '第三章 124' … 抹掉数字后聚合成同一书眉。"""
        blocks = self._headers(6, lambda i: "第三章 {}".format(120 + i))
        out = pc.check_header_leak(blocks)
        self.assertEqual(len(out), 6)
        self.assertEqual(out[0]["evidence"]["pages_seen"], 6)

    def test_bottom_edge_also_counts(self):
        """页底（y2 > 0.92）同样算书眉位置。"""
        blocks = self._headers(6, lambda i: "某某书 前言", bbox=BOTTOM)
        self.assertEqual(len(pc.check_header_leak(blocks)), 6)

    def test_not_at_page_edge_not_reported(self):
        """在页面中部 -> 不算书眉，不报。"""
        blocks = self._headers(6, lambda i: "某某书 前言", bbox=MIDDLE)
        self.assertEqual(pc.check_header_leak(blocks), [])

    def test_broken_bbox_skipped_without_exception(self):
        """bbox 字符串损坏 / 形态不对：跳过，不抛异常。"""
        for bad in ("not-a-bbox", "[0.1,0.2]", "{}", None):
            blocks = self._headers(6, lambda i: "某某书 前言", bbox=bad)
            self.assertEqual(pc.check_header_leak(blocks), [], msg=repr(bad))

    def test_bbox_list_form_supported(self):
        """实测管线 bbox 是 JSON 列表，也应能解析。"""
        blocks = self._headers(6, lambda i: "某某书 前言", bbox=[0.1, 0.05, 0.9, 0.08])
        self.assertEqual(len(pc.check_header_leak(blocks)), 6)

    def test_same_page_repeats_do_not_count_as_pages(self):
        """同一页重复 6 次只算 1 个不同页 -> 不报。"""
        blocks = [blk("某某书 前言", 1, bid=i, bbox=TOP) for i in range(6)]
        self.assertEqual(pc.check_header_leak(blocks), [])

    def test_edge_ratio_below_80_percent_not_reported(self):
        """6 次页顶 + 2 次页中 = 75% 命中，低于 80% -> 不报。"""
        blocks = self._headers(6, lambda i: "某某书 前言", bbox=TOP)
        blocks += [blk("某某书 前言", 1, bid=900, bbox=MIDDLE),
                   blk("某某书 前言", 2, bid=901, bbox=MIDDLE)]
        self.assertEqual(pc.check_header_leak(blocks), [])

    def test_non_text_blocks_ignored(self):
        """只有 type=text 参与页眉检查。"""
        blocks = [blk("某某书 前言", i, type_="title", bid=i, bbox=TOP)
                  for i in range(1, 7)]
        self.assertEqual(pc.check_header_leak(blocks), [])


class TestRunChecks(unittest.TestCase):
    def test_missing_file_returns_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = pc.run_checks(tmp)
        self.assertEqual(report["kind"], "prop_checks")
        self.assertIn("error", report)
        self.assertNotIn("findings", report)

    def test_malformed_json_returns_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "popo_blocks.json").write_text("{坏掉的 JSON", encoding="utf-8")
            report = pc.run_checks(tmp)
        self.assertIn("error", report)

    def test_non_list_top_level_returns_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "popo_blocks.json").write_text(
                json.dumps({"blocks": []}, ensure_ascii=False), encoding="utf-8")
            report = pc.run_checks(tmp)
        self.assertIn("error", report)

    def test_report_structure_and_counts(self):
        # 页眉各页只放一条；跨页重复放到没有页眉的第 7、8 页，互不干扰
        blocks = [blk("某某书 前言", i, bid=100 + i, bbox=TOP) for i in range(1, 7)]
        blocks += [
            blk("体温 $39^{\\circ}$ C", 1, bid=1),
            blk("甲" * 30 + DUP20 + "乙" * 30, 7, bid=7),
            blk("丙" * 30 + DUP20 + "丁" * 30, 8, bid=8),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "popo_blocks.json").write_text(
                json.dumps(blocks, ensure_ascii=False), encoding="utf-8")
            report = pc.run_checks(tmp)

        self.assertEqual(report["kind"], "prop_checks")
        self.assertEqual(set(report["counts"]), set(pc.CHECK_NAMES))
        self.assertEqual(report["total"], len(report["findings"]))
        self.assertEqual(report["total"], sum(report["counts"].values()))
        self.assertEqual(report["counts"]["marker_leak"], 1)
        self.assertEqual(report["counts"]["cross_page_dup"], 1)
        self.assertEqual(report["counts"]["header_leak"], 6)
        # 每条 finding 都带齐五个必填字段
        for finding in report["findings"]:
            for key in ("check", "page", "block_id", "snippet", "reason"):
                self.assertIn(key, finding)
        # 报告必须可 JSON 序列化（ensure_ascii=False 的中文不转义）
        self.assertIn("书眉", json.dumps(report, ensure_ascii=False))


BAC = (Path(__file__).resolve().parents[1]
       / "_regress" / "night-batch" / "baci" / "popo_blocks.json")


class TestSmokeBaci(unittest.TestCase):
    def test_real_run_structure(self):
        """可选冒烟：_regress 里真有 baci 管线输出时跑一遍，缺数据就跳过。"""
        if not BAC.exists():
            self.skipTest("缺少 _regress/night-batch/baci/popo_blocks.json")
        report = pc.run_checks(BAC.parent)
        self.assertEqual(report["kind"], "prop_checks")
        self.assertNotIn("error", report)
        self.assertEqual(report["total"], len(report["findings"]))
        self.assertEqual(set(report["counts"]), set(pc.CHECK_NAMES))


if __name__ == "__main__":
    unittest.main()
