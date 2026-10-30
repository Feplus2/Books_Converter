# -*- coding: utf-8 -*-
"""规则层 P2-B / P1-B' 单测。

- P2-B：_dedup_anchored_titles 同名锚点组按扫描页团簇细分——跨章重名真标题各自保留，
  仅相邻页差<=8 的团簇内做“章题页/章首页重复”式降格；
- P1-B'：_rescue_truncated_part_titles 将“第二部分”这类被 OCR 读成 text 的截断篇题
  提升为 title（page=None 顶层目录条目 + 短 part 形状 + 同页副题含条目键 + 候选唯一）。

运行：.venv/Scripts/python tests/test_stage2_rules_p2b_p1b.py
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from stage2_common import (
    _calibrate_levels,
    _dedup_anchored_titles,
    _rescue_truncated_part_titles,
)


def blk(page, kind, text, level=-1, **kw):
    b = {"page": page, "type": kind, "content": text, "level": level}
    b.update(kw)
    return b


class DedupClusterTest(unittest.TestCase):
    """P2-B：同名标题按页簇细分，跨章重名不互杀。"""

    TOC = [{"text": "引言", "level": 2, "page": 35},
           {"text": "第一章 发展陷阱", "level": 2, "page": 41}]

    def test_cross_chapter_same_title_kept(self):
        blocks = [blk(35, "title", "引言", 2), blk(253, "title", "引言", 2),
                  blk(41, "title", "第一章 发展陷阱", 2)]
        n = _dedup_anchored_titles(blocks, self.TOC)
        titles = [b for b in blocks if b["type"] == "title"]
        self.assertEqual(n, 0)
        self.assertEqual(len(titles), 3, "跨章同名真标题不应互杀（P2-B）")

    def test_same_cluster_duplicate_demoted(self):
        blocks = [blk(35, "title", "引言", 2), blk(37, "title", "引言", 2),
                  blk(41, "title", "第一章 发展陷阱", 2)]
        n = _dedup_anchored_titles(blocks, self.TOC)
        keep = [b for b in blocks if b["type"] == "title" and b["content"] == "引言"]
        self.assertEqual(n, 1)
        self.assertEqual(len(keep), 1, "同簇重复（章题页/章首页）仍应只留一个")


    def test_toc_page_duplicate_demoted(self):
        """目录页行被抬成 title 时与正文真标题重名 → 按旧逻辑降格（P2-B 不适用）。"""
        blocks = [blk(27, "title", "第三章 改革", 2),
                  blk(77, "title", "第三章 改革", 2),
                  blk(41, "title", "第一章 发展陷阱", 2)]
        toc = [{"text": "第三章 改革", "level": 2, "page": 77},
               {"text": "第一章 发展陷阱", "level": 2, "page": 41}]
        n = _dedup_anchored_titles(blocks, toc, toc_pages={23, 24, 25, 26, 27})
        kept = [b for b in blocks if b["type"] == "title" and b["content"] == "第三章 改革"]
        self.assertEqual(len(kept), 1, "目录页重复应降格，P2-B 不适用")
        self.assertGreaterEqual(n, 1)


class PartTitleRescueTest(unittest.TestCase):
    """P1-B'：截断篇题救援（失败方向=不动作）。"""

    TOC = [
        {"text": "简报和会议记录选辑", "level": 1, "page": None},
        {"text": "第一部分 中国的 8 次危机", "level": 1, "page": 33},
        {"text": "第一章 发展陷阱", "level": 2, "page": 41},
    ]

    def _blocks(self):
        return [
            blk(33, "title", "第一部分 中国的 8 次危机", 1),
            blk(251, "text", "第二部分", -1),
            blk(251, "title",
                "关于全球危机与中国对策研究的\n简报和会议记录选辑 $^{①}$", -1),
            blk(253, "title", "引言", 2),
        ]

    def test_truncated_part_promoted(self):
        blocks = self._blocks()
        n = _rescue_truncated_part_titles(blocks, self.TOC)
        self.assertEqual(n, 1)
        part = [b for b in blocks if b.get("content") == "第二部分"][0]
        self.assertEqual(part["type"], "title")
        self.assertEqual(part["level"], 1)
        # 内容零改
        self.assertEqual(part["content"], "第二部分")

    def test_no_page_none_entry_no_action(self):
        toc = [dict(e) for e in self.TOC]
        toc[0]["page"] = 9
        blocks = self._blocks()
        self.assertEqual(_rescue_truncated_part_titles(blocks, toc), 0)
        part = [b for b in blocks if b.get("content") == "第二部分"][0]
        self.assertEqual(part["type"], "text")

    def test_ambiguous_candidates_no_action(self):
        blocks = self._blocks()
        # 第二个同形篇题对（不同页、同一条目键）→ 候选不唯一，不动作
        blocks += [
            blk(300, "text", "第三部分", -1),
            blk(300, "text", "附录 简报和会议记录选辑", -1),
        ]
        self.assertEqual(_rescue_truncated_part_titles(blocks, self.TOC), 0)


class BodyHeaderRescueTest(unittest.TestCase):
    """病例 066 补充：正文位 header（bbox 下缘>0.10）精确命中锚点时豁免位置闸门。"""

    TOC = [
        {"text": "第一章 发展陷阱", "level": 2, "page": 100},
        {"text": "第二章 工业化", "level": 2, "page": 200},
        {"text": "第三章 改革", "level": 2, "page": 300},
        {"text": "引言", "level": 2, "page": 221},
    ]

    def _blocks(self, y1):
        return [
            blk(120, "title", "第一章 发展陷阱", 2),
            blk(220, "title", "第二章 工业化", 2),
            blk(320, "title", "第三章 改革", 2),
            blk(35, "text", "引言", -1,
                source_label="header", bbox=[0.14, 0.10, 0.23, y1]),
        ]

    def test_body_header_exempts_position_gate(self):
        blocks = self._blocks(0.131)
        _calibrate_levels(blocks, self.TOC)
        yy = blocks[-1]
        self.assertEqual(yy["type"], "title", "正文位 header 应豁免位置闸门获救")
        self.assertEqual(yy["level"], 2)

    def test_top_header_not_exempt(self):
        blocks = self._blocks(0.07)   # 页顶运行头带 → 不豁免
        _calibrate_levels(blocks, self.TOC)
        self.assertEqual(blocks[-1]["type"], "text")


if __name__ == "__main__":
    unittest.main()
