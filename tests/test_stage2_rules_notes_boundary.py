# -*- coding: utf-8 -*-
"""规则层 R3/R4 单测。

- R3 _classify_text_note_runs：章末连续编号 text 注文 → page_footnote（强守卫、不删内容）；
- R4 _fix_matter_boundaries_by_titles：前页收窄（吞章）/ 后页对齐（标签↔标题，只提前不推后）。

运行：.venv/Scripts/python tests/test_stage2_rules_notes_boundary.py
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from stage2_common import (
    _classify_text_note_runs,
    _fix_matter_boundaries_by_titles,
)


def blk(page, kind, text, level=-1, **kw):
    b = {"page": page, "type": kind, "content": text, "level": level}
    b.update(kw)
    return b


class TextNoteRunsTest(unittest.TestCase):
    def _run(self, blocks, **kw):
        return _classify_text_note_runs(blocks, **kw)

    def test_numeric_run_classified(self):
        blocks = [
            blk(10, "text", "1. Claude Lévi-Strauss, Paroles données (Paris: Plon, 1984), p. 9."),
            blk(10, "text", "2. Ibid., p. 12."),
            blk(10, "text", "3. See also the editor’s note."),
            blk(11, "title", "第一章 发展陷阱", 1),
        ]
        self.assertEqual(self._run(blocks), 3)
        self.assertTrue(all(b["type"] == "page_footnote" for b in blocks[:3]))
        self.assertEqual(blocks[0]["content"],
                         "1. Claude Lévi-Strauss, Paroles données (Paris: Plon, 1984), p. 9.")

    def test_circled_run_classified(self):
        blocks = [
            blk(10, "text", "① 甲注"),
            blk(10, "text", "② 乙注"),
            blk(10, "text", "③ 丙注"),
            blk(11, "title", "第二章", 1),
        ]
        self.assertEqual(self._run(blocks), 3)

    def test_fullwidth_paren_run_classified(self):
        blocks = [
            blk(10, "text", "（1）かわらけ（ち）素焼きの器。"),
            blk(10, "text", "（2）撃劍（六）剣術、剣道のこと。"),
            blk(10, "text", "（3）予後（六）治療したあとのようす。"),
            blk(11, "title", "第三章", 1),
        ]
        self.assertEqual(self._run(blocks), 3)

    def test_too_short_no_action(self):
        blocks = [blk(10, "text", "1. a"), blk(10, "text", "2. b"),
                  blk(11, "title", "第一章", 1)]
        self.assertEqual(self._run(blocks), 0)
        self.assertTrue(all(b["type"] == "text" for b in blocks[:2]))

    def test_not_starting_at_one_no_action(self):
        blocks = [blk(10, "text", "2. a"), blk(10, "text", "3. b"),
                  blk(10, "text", "4. c"), blk(11, "title", "第一章", 1)]
        self.assertEqual(self._run(blocks), 0)

    def test_sequence_break_no_action(self):
        """跳号 >1（1,2,5）→ 不动作（只容忍单号缺失）。"""
        blocks = [blk(10, "text", "1. a"), blk(10, "text", "2. b"),
                  blk(10, "text", "5. c"), blk(11, "title", "第一章", 1)]
        self.assertEqual(self._run(blocks), 0)

    def test_long_note_block_kept_in_run(self):
        long_note = "5. " + ("很长的一段注文说明。" * 80)   # ~800 字
        blocks = [
            blk(10, "text", "1. a"), blk(10, "text", "2. b"),
            blk(10, "text", "3. c"), blk(10, "text", "4. d"),
            blk(10, "text", long_note),
            blk(11, "title", "第一章", 1),
        ]
        self.assertEqual(self._run(blocks), 5)

    def test_existing_page_footnote_keeps_sequence(self):
        blocks = [
            blk(10, "text", "1. a"),
            blk(10, "page_footnote", "2. b"),
            blk(10, "text", "3. c"),
            blk(11, "title", "第一章", 1),
        ]
        self.assertEqual(self._run(blocks), 2)
        self.assertEqual(blocks[1]["type"], "page_footnote")

    def test_followed_by_body_no_action(self):
        """run 后不是章标题/结尾 → 视为正文编号列表，不动作。"""
        blocks = [blk(10, "text", "1. a"), blk(10, "text", "2. b"),
                  blk(10, "text", "3. c"), blk(10, "text", "正文继续……")]
        self.assertEqual(self._run(blocks), 0)

    def test_continuation_block_tolerated(self):
        blocks = [
            blk(10, "text", "1. a"),
            blk(10, "text", "2. b"),
            blk(10, "text", "  续行（OCR 拆块，无编号）"),
            blk(10, "text", "3. c"),
            blk(11, "title", "第一章", 1),
        ]
        self.assertEqual(self._run(blocks), 3)

    def test_tail_running_head_then_title_ok(self):
        blocks = [
            blk(10, "text", "1. a"), blk(10, "text", "2. b"),
            blk(10, "text", "3. c"),
            blk(11, "text", "SOCIETY MUST BE DEFENDED"),
            blk(11, "text", "7 January 1976"),
            blk(12, "title", "one 7 JANUARY 1976", 1),
        ]
        self.assertEqual(self._run(blocks), 3)

    def test_missing_number_tolerated(self):
        blocks = [
            blk(10, "text", "1. a"), blk(10, "text", "2. b"),
            blk(10, "text", "4. d"), blk(10, "text", "5. e"),
            blk(10, "text", "6. f"), blk(11, "title", "第一章", 1),
        ]
        self.assertEqual(self._run(blocks), 5)

    def test_out_of_order_block_left_text(self):
        blocks = [
            blk(10, "text", "1. a"), blk(10, "text", "2. b"),
            blk(10, "text", "3. c"), blk(10, "text", "5. e"),
            blk(10, "text", "4. d"), blk(10, "text", "6. f"),
            blk(11, "title", "第一章", 1),
        ]
        n = self._run(blocks)
        self.assertEqual(n, 5)
        # 乱序/重复编号块中有一个保持 text（不转换）
        left = [b for b in blocks if b["type"] == "text"]
        self.assertEqual(len(left), 1)

    def test_tail_furniture_before_title_tolerated(self):
        blocks = [
            blk(10, "text", "1. a"), blk(10, "text", "2. b"),
            blk(10, "text", "3. c"),
            blk(11, "text", "SOCIETY MUST BE DEFENDED"),
            blk(11, "text", "7 January 1976"),
            blk(11, "text", "one 7 JANUARY 1976"),
            blk(11, "text", "some short furniture"),
            blk(12, "title", "one 7 JANUARY 1976", 1),
        ]
        self.assertEqual(self._run(blocks), 3)

    def test_long_body_text_before_title_no_action(self):
        blocks = [
            blk(10, "text", "1. a"), blk(10, "text", "2. b"),
            blk(10, "text", "3. c"),
            blk(10, "text", "x" * 1500),
            blk(12, "title", "第一章", 1),
        ]
        self.assertEqual(self._run(blocks), 0)

    def test_toc_page_skipped(self):
        blocks = [blk(4, "text", "1. a"), blk(4, "text", "2. b"),
                  blk(4, "text", "3. c"), blk(5, "title", "第一章", 1)]
        self.assertEqual(self._run(blocks, toc_pages={4}), 0)


class MatterBoundaryTest(unittest.TestCase):
    def test_front_matter_clamped_before_body_title(self):
        front = [{"label": "Introduction", "page_start": 13, "page_end": 28}]
        back = []
        toc = [{"text": "one 7 JANUARY 1976", "level": 1, "page": 24}]
        blocks = [blk(24, "title", "one 7 JANUARY 1976", 1)]
        out = _fix_matter_boundaries_by_titles(blocks, front, back, toc)
        self.assertEqual(front[0]["page_end"], 23)
        self.assertEqual(len(out["front"]), 1)

    def test_front_matter_fuzzy_anchor_far_page_no_action(self):
        """模糊命中（非精确）且锚点页码对不上 → 证据弱，不动作。"""
        front = [{"label": "Introduction", "page_start": 13, "page_end": 28}]
        toc = [{"text": "one 7 JANUARY", "level": 1, "page": 100}]
        blocks = [blk(24, "title", "one 7 JANUARY 1976", 1)]
        _fix_matter_boundaries_by_titles(blocks, front, [], toc)
        self.assertEqual(front[0]["page_end"], 28)

    def test_front_matter_clamped_when_anchor_page_wrong_but_exact(self):
        """目录页页码错（1 vs 24）但标题精确命中 → 仍应识别吞章（病例 070 defend）。"""
        front = [{"label": "Introduction", "page_start": 13, "page_end": 27}]
        toc = [{"text": "one 7 JANUARY 1976", "level": 1, "page": 1}]
        blocks = [blk(24, "title", "one 7 JANUARY 1976", 1)]
        _fix_matter_boundaries_by_titles(blocks, front, [], toc)
        self.assertEqual(front[0]["page_end"], 23)

    def test_back_matter_aligned_to_titles(self):
        back = [
            {"label": "Course Summary", "page_start": 288, "page_end": 311},
            {"label": "Situating the Lectures", "page_start": 312, "page_end": 328},
            {"label": "Index", "page_start": 329, "page_end": 333},
        ]
        blocks = [
            blk(288, "title", "COURSE SUMMARY", 1),
            blk(296, "title", "Situating the Lectures: Alessandro Fontana and Mauro Bertani", 1),
            blk(318, "title", "INDEX", 1),
        ]
        _fix_matter_boundaries_by_titles(blocks, [], back, [])
        self.assertEqual(back[1]["page_start"], 296)
        self.assertEqual(back[0]["page_end"], 295)
        self.assertEqual(back[2]["page_start"], 318)
        self.assertEqual(back[1]["page_end"], 317)

    def test_back_matter_no_match_no_action(self):
        back = [{"label": "Index", "page_start": 329, "page_end": 333}]
        blocks = [blk(318, "title", "Appendix", 1)]
        _fix_matter_boundaries_by_titles(blocks, [], back, [])
        self.assertEqual(back[0]["page_start"], 329)


class DemoteTocPageTitlesTest(unittest.TestCase):
    def test_toc_page_title_demoted(self):
        from stage2_common import _demote_titles_on_toc_pages
        blocks = [
            blk(27, "title", "第三章 改革 077", 2),
            blk(28, "title", "第一章 发展", 2),
            blk(41, "title", "第一章 发展", 2),
        ]
        n = _demote_titles_on_toc_pages(blocks, {23, 24, 25, 26, 27, 28})
        self.assertEqual(n, 2)
        self.assertEqual(blocks[0]["type"], "text")
        self.assertEqual(blocks[2]["type"], "title")


if __name__ == "__main__":
    unittest.main()


class DemoteTocPageTitlesTest(unittest.TestCase):
    def test_toc_page_title_demoted(self):
        from stage2_common import _demote_titles_on_toc_pages
        blocks = [
            blk(27, "title", "第三章 改革 077", 2),
            blk(28, "title", "第一章 发展", 2),
            blk(41, "title", "第一章 发展", 2),
        ]
        n = _demote_titles_on_toc_pages(blocks, {23, 24, 25, 26, 27, 28})
        self.assertEqual(n, 2)
        self.assertEqual(blocks[0]["type"], "text")
        self.assertEqual(blocks[2]["type"], "title")
