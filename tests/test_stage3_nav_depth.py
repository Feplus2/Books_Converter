# -*- coding: utf-8 -*-
"""EPUB nav 深度（C5-G7 用户口径：默认 3 层）回归测试。

规则（2026-10-31 用户拍板）：
- nav 最多 3 层嵌套：无「编」层书 = 章 → 节(h3) → 小节(h4)；
  有「编」层书 = 编 → 章 → 节（已 3 层，不再加深）。
- 更深标题（h5/h6）仍渲染为正文标题，只是不进 nav。
"""

import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import stage3_epub as s3  # noqa: E402


def _blocks(rows):
    """rows: [(page, type, level, content)] -> popo 块列表"""
    return [
        {"id": i + 1, "page": page, "type": btype,
         "level": level, "content": content, "bbox": [0, 0, 1, 0.05]}
        for i, (page, btype, level, content) in enumerate(rows)
    ]


def _render(rows, toc_entries=None):
    return s3._render_popo_body(
        _blocks(rows), [], 1, 20, False, "测试书", toc_entries=toc_entries)


class NavMaxDepthTest(unittest.TestCase):
    def test_constant_is_three(self):
        self.assertEqual(s3.NAV_MAX_DEPTH, 3)

    def test_no_partition_book_collects_two_levels_below_chapter(self):
        toc = [
            {"text": "第一章 绪论", "level": 2, "page": 1},
            {"text": "1.1 基本概念", "level": 3, "page": 2},
            {"text": "1.1.1 细节", "level": 4, "page": 3},
        ]
        units = _render([
            (1, "title", 2, "第一章 绪论"),
            (2, "title", 3, "1.1 基本概念"),
            (3, "title", 4, "1.1.1 细节"),
            (4, "title", 5, "1.1.1.1 更深的标题"),
            (5, "text", -1, "正文。"),
        ], toc)
        chapter = [u for u in units if u["kind"] == "chapter"][0]
        rels = [item[0] for item in chapter["subs"]]
        self.assertEqual(rels, [1, 2])
        titles = [item[1] for item in chapter["subs"]]
        self.assertEqual(titles, ["1.1 基本概念", "1.1.1 细节"])
        html = "\n".join(chapter["parts"])
        # 更深标题保留为正文标题（不降级为段落），但不进 nav
        self.assertIn("<h5", html)
        self.assertIn("更深的标题", html)
        self.assertNotIn("更深的标题", titles)

    def test_partition_book_keeps_one_level_below_chapter(self):
        toc = [
            {"text": "第一编 总论", "level": 1, "page": 1},
            {"text": "第一章 绪论", "level": 2, "page": 2},
        ]
        units = _render([
            (1, "title", 1, "第一编 总论"),
            (2, "title", 2, "第一章 绪论"),
            (3, "title", 3, "第一节 概念"),
            (4, "title", 4, "一、细节"),
        ], toc)
        types = [u["kind"] for u in units]
        self.assertIn("divider", types)
        chapter = [u for u in units if u["kind"] == "chapter"][0]
        # 编→章→节 已是 3 层，第 4 层不进 nav
        self.assertEqual([item[0] for item in chapter["subs"]], [1])
        self.assertEqual(chapter["subs"][0][1], "第一节 概念")
        html = "\n".join(chapter["parts"])
        self.assertIn("<h4", html)       # 一、细节 仍是正文标题
        self.assertIn("一、细节", html)

    def test_deep_heading_only_body_no_nav_when_beyond_cap(self):
        toc = [{"text": "第一章 绪论", "level": 2, "page": 1}]
        units = _render([
            (1, "title", 2, "第一章 绪论"),
            (2, "title", 3, "节"),
            (3, "title", 4, "小节"),
            (4, "title", 5, "小小节"),
            (5, "title", 6, "最深深层"),
        ], toc)
        chapter = [u for u in units if u["kind"] == "chapter"][0]
        self.assertEqual([item[1] for item in chapter["subs"]], ["节", "小节"])
        html = "\n".join(chapter["parts"])
        self.assertIn("<h5", html)
        self.assertIn("<h6", html)
        self.assertIn("小小节", html)
        self.assertIn("最深深层", html)


class NavTextTest(unittest.TestCase):
    """nav 显示层数学降级：H4 进 nav 后不得裸出 $...$（math-stress 实测）。"""

    def test_greek_command(self):
        self.assertEqual(s3._nav_text(r"三、 $\Gamma$ 函数"), "三、 Γ 函数")

    def test_frac_and_mathrm(self):
        self.assertEqual(s3._nav_text(r"$\frac{a}{b}$ 比"), "a/b 比")
        self.assertEqual(s3._nav_text(r"$\mathrm{d}x$"), "dx")

    def test_scripts_and_text(self):
        self.assertEqual(s3._nav_text(r"$x_1^2$"), "x12")
        self.assertEqual(s3._nav_text(r"$\text{年}$ 表"), "年 表")

    def test_plain_title_untouched(self):
        self.assertEqual(s3._nav_text("普通标题"), "普通标题")
        self.assertEqual(s3._nav_text("标题<sub>：</sub>后"), "标题：后")

    def test_failure_direction_keeps_title(self):
        self.assertEqual(s3._nav_text(r"$\quad$"), r"$\quad$")
        self.assertIsNone(s3._nav_text(None))
        self.assertEqual(s3._nav_text(""), "")


class SubNavTreeTest(unittest.TestCase):
    def test_nests_second_level_under_first(self):
        tree = s3._sub_nav_tree([
            (1, "节一", "h1"), (2, "小节一", "h2"),
            (1, "节二", "h3"), (2, "小节二", "h4"), (2, "小节三", "h5"),
        ])
        self.assertEqual([n["title"] for n in tree], ["节一", "节二"])
        self.assertEqual([c["title"] for c in tree[0]["children"]], ["小节一"])
        self.assertEqual([c["title"] for c in tree[1]["children"]],
                         ["小节二", "小节三"])
        self.assertEqual(tree[1]["anchor"], "h3")

    def test_orphan_second_level_kept_under_chapter(self):
        tree = s3._sub_nav_tree([(2, "孤儿小节", "h9")])
        self.assertEqual(len(tree), 1)
        self.assertEqual(tree[0]["title"], "孤儿小节")
        self.assertEqual(tree[0]["children"], [])

    def test_empty_and_malformed(self):
        self.assertEqual(s3._sub_nav_tree([]), [])
        self.assertEqual(s3._sub_nav_tree(None), [])
        self.assertEqual(s3._sub_nav_tree([(1,), ("x", "t", "a")]), [])


if __name__ == "__main__":
    unittest.main()
