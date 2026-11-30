# -*- coding: utf-8 -*-
"""规则层 R3/R4 单测。

- R3 _classify_text_note_runs：章末连续编号 text 注文 → page_footnote（强守卫、不删内容）；
- R4 _fix_matter_boundaries_by_titles：前页收窄（吞章）/ 后页对齐（唯一标题可双向纠偏，多义不动）。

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


def blk(page, kind, text, level=-1, bbox=(0.12, 0.82, 0.88, 0.86), **kw):
    # 默认页底 bbox（E3 守卫要求证据之一）；需要版面中部/无 bbox 的用例显式传。
    b = {"page": page, "type": kind, "content": text, "level": level}
    if bbox is not None:
        b["bbox"] = list(bbox)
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
            blk(11, "text", "SOCIETY MUST BE DEFENDED", source_label="header"),
            blk(11, "text", "7 January 1976", source_label="header"),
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
            blk(11, "text", "SOCIETY MUST BE DEFENDED", source_label="header"),
            blk(11, "text", "7 January 1976", source_label="header"),
            blk(11, "text", "one 7 JANUARY 1976", source_label="header"),
            blk(11, "text", "some short furniture", source_label="header"),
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

    # ---- E3 窄守卫（页底位置 / 正文上标引用）正反例 ----

    def test_midpage_numbered_list_no_action(self):
        """gaoshu 实态：版面中部的习题编号列表（无页底/引用证据）不得转注文。"""
        mid = (0.10, 0.30, 0.90, 0.34)
        blocks = [
            blk(31, "text", "1. 求下列函数的定义域：", bbox=mid),
            blk(31, "text", "2. 设 $f(x)$ 为奇函数，证明……", bbox=mid),
            blk(31, "text", "3. 下列函数中哪些是偶函数？", bbox=mid),
            blk(31, "title", "第二节 数列的极限", 2, bbox=(0.2, 0.1, 0.8, 0.14)),
        ]
        self.assertEqual(self._run(blocks), 0)

    def test_chapter_end_notes_with_sup_refs_classified(self):
        """defend 实态：章末注版面中部，但正文有 1..3 上标引用 → 仍应转注文。"""
        blocks = [
            blk(20, "text", "正文引用 $^{1}$ 与 $^{2}$、$^{3}$ 的注文。",
                bbox=(0.1, 0.2, 0.9, 0.24)),
            blk(21, "text", "1. Claude Lévi-Strauss, Paroles données, p. 9.",
                bbox=(0.1, 0.35, 0.9, 0.39)),
            blk(21, "text", "2. Ibid., p. 12.", bbox=(0.1, 0.40, 0.9, 0.44)),
            blk(21, "text", "3. See also the editor's note.", bbox=(0.1, 0.45, 0.9, 0.49)),
            blk(22, "title", "two 14 JANUARY 1976", 1, bbox=(0.2, 0.1, 0.8, 0.14)),
        ]
        self.assertEqual(self._run(blocks), 3)

    def test_circled_sup_refs_classified(self):
        """baci 实态：① 注文（版面中部），正文 $^{①}$… 上标引用覆盖 1..3 → 转注文。"""
        blocks = [
            blk(80, "text", "政策扩张 $^{①}$，数据 $^{②}$，来源 $^{③}$。",
                bbox=(0.1, 0.2, 0.9, 0.24)),
            blk(81, "text", "① 胡鞍钢：《中国政治经济史论》，第247页。",
                bbox=(0.1, 0.30, 0.9, 0.34)),
            blk(81, "text", "② 根据统计数据库计算。", bbox=(0.1, 0.35, 0.9, 0.39)),
            blk(81, "text", "③ 见《改革内参》1996年第21期。", bbox=(0.1, 0.40, 0.9, 0.44)),
            blk(81, "title", "四、危机的应对", 4, bbox=(0.2, 0.1, 0.8, 0.14)),
        ]
        self.assertEqual(self._run(blocks), 3)

    def test_ref_coverage_insufficient_no_action(self):
        """只有 1 条引用覆盖不了 3 条注文 → 证据不足，不动作。"""
        blocks = [
            blk(80, "text", "正文只有一条引用 $^{①}$。", bbox=(0.1, 0.2, 0.9, 0.24)),
            blk(81, "text", "① 甲。", bbox=(0.1, 0.30, 0.9, 0.34)),
            blk(81, "text", "② 乙。", bbox=(0.1, 0.35, 0.9, 0.39)),
            blk(81, "text", "③ 丙。", bbox=(0.1, 0.40, 0.9, 0.44)),
            blk(81, "title", "四、危机的应对", 4, bbox=(0.2, 0.1, 0.8, 0.14)),
        ]
        self.assertEqual(self._run(blocks), 0)

    def test_body_after_cross_page_numbering_is_not_note_furniture(self):
        """soviet p102-103：页底列表跨页后仍有普通正文，不得整体转注文。"""
        blocks = [
            blk(100, "text", "更早段落的另一个旧引用 $^{②}$。", bbox=(0.1, 0.2, 0.9, 0.3),
                source_label="text"),
            blk(101, "text", "前一段的旧引用 $^{①}$。", bbox=(0.1, 0.2, 0.9, 0.3),
                source_label="text"),
            blk(102, "text", "（1）代表人民的愿望，明确宣布俄国革命是社会主义革命，号召人",
                bbox=(0.125, 0.874, 0.87, 0.895), source_label="text"),
            blk(102, "text", "苏联兴亡史纲", bbox=(0.153, 0.09, 0.288, 0.108),
                source_label="header"),
            blk(102, "page_footnote", "①《列宁全集》（中文第二版），第33卷，第300页。",
                source_label="page_footnote"),
            blk(103, "text", "民相信党的纲领，学会管理国家，建设社会主义新生活。",
                bbox=(0.114, 0.108, 0.743, 0.129), source_label="text"),
            blk(103, "text", "（2）在各群众团体中成立党的小组或支部。",
                bbox=(0.112, 0.135, 0.907, 0.182), source_label="text"),
            blk(103, "text", "（3）发挥党员在苏维埃中的先进作用。",
                bbox=(0.112, 0.187, 0.909, 0.287), source_label="text"),
            blk(103, "text", "（4）依靠党严格的纪律和威信统一各机关。",
                bbox=(0.114, 0.291, 0.907, 0.34), source_label="text"),
            blk(103, "text", "这样，党对国家的领导无论在组织上或在政策上都具有完备、确定的形式。",
                bbox=(0.114, 0.344, 0.909, 0.445), source_label="text"),
            blk(110, "title", "第三章 后续章节", 2, source_label="text"),
        ]
        self.assertEqual(self._run(blocks), 0)
        self.assertTrue(all(b["type"] == "text" for b in blocks if b["source_label"] == "text" and b["type"] != "title"))
        self.assertEqual(blocks[3]["type"], "text")
        self.assertEqual(blocks[4]["type"], "page_footnote")

    def test_mixed_numbered_body_before_real_paragraph_is_not_note_run(self):
        """soviet p275：（1）（2）与①②③④邻接，后续普通正文否决注区。"""
        blocks = [
            blk(273, "text", "先前段落的引用 $^{②}$。", bbox=(0.1, 0.2, 0.9, 0.3),
                source_label="text"),
            blk(274, "page_footnote", "⑦《斯大林文集》，第179页。", source_label="page_footnote"),
            blk(275, "text", "概括起来说，他的这些思想意图主要集中于以下几方面。",
                bbox=(0.112, 0.178, 0.905, 0.252), source_label="text"),
            blk(275, "text", "（1）所谓党史就是一部党内斗争史。",
                bbox=(0.112, 0.256, 0.907, 0.382), source_label="text"),
            blk(275, "text", "（2）按斯大林本人的说明和解释改写的党史，明显违背历史真实。",
                bbox=(0.114, 0.388, 0.905, 0.435), source_label="text"),
            blk(275, "text", "①与列宁的思想相反，把布尔什维克作为政党存在的时间推迟。",
                bbox=(0.112, 0.441, 0.907, 0.646), source_label="text"),
            blk(275, "text", "②《简明教程》按照伏罗希洛夫的说法写国内战争。",
                bbox=(0.112, 0.65, 0.907, 0.777), source_label="text"),
            blk(275, "text", "③把一部《简明教程》变成了阐释斯大林社会主义模式论的历史。",
                bbox=(0.112, 0.782, 0.909, 0.91), source_label="text"),
            blk(276, "text", "④ “辩证唯物主义和历史唯物主义”一节的通俗解释仍有其限度。",
                bbox=(0.081, 0.167, 0.877, 0.319), source_label="text"),
            blk(276, "text", "《简明教程》于1938年出版后，联共（布）中央通过专门决议。",
                bbox=(0.079, 0.324, 0.879, 0.583), source_label="text"),
            blk(276, "title", "二 斯大林关于国家的理论", 3, source_label="text"),
        ]
        self.assertEqual(self._run(blocks), 0)
        self.assertEqual([b["type"] for b in blocks],
                         ["text", "page_footnote"] + ["text"] * 8 + ["title"])

    def test_existing_note_restart_ends_numbered_body_candidate(self):
        """已有注文的①重新起号不能被越过去支撑下一组正文（1）—（4）。"""
        blocks = [
            blk(824, "text", "历史引用 $^{①}$、$^{②}$、$^{③}$、$^{④}$。",
                bbox=(0.1, 0.2, 0.9, 0.3), source_label="text"),
            blk(825, "text", "（1）叶利钦等人公开以主人自居，排斥取代中央。",
                bbox=(0.096, 0.702, 0.896, 0.856), source_label="text"),
            blk(825, "page_footnote", "① 参见《哈萨克斯坦真理报》。", source_label="page_footnote"),
            blk(826, "text", "（2）越俎代庖，取代中央政权向全国发号施令。",
                bbox=(0.04, 0.266, 0.84, 0.5), source_label="text"),
            blk(826, "text", "（3）提出修改边界等要求，引起其他加盟共和国不满。",
                bbox=(0.04, 0.502, 0.838, 0.762), source_label="text"),
            blk(826, "text", "（4）使用各种手段，夺取苏联政府大权。",
                bbox=(0.04, 0.766, 0.84, 0.893), source_label="text"),
            blk(826, "text", "苏联兴亡史纲", source_label="header"),
            blk(826, "page_footnote", "① 唐修哲、孙润玉：《克里姆林宫易主纪实》。",
                source_label="page_footnote"),
            blk(827, "title", "二 乌克兰独立倾向的迅速发展", 5, source_label="text"),
        ]
        self.assertEqual(self._run(blocks), 0)
        self.assertEqual([b["type"] for b in blocks],
                         ["text", "text", "page_footnote", "text", "text", "text",
                          "text", "page_footnote", "title"])

    def test_bibliography_list_no_action(self):
        """liuqing 实态：章末“参考文献/阅读书单”条目（中部、无引用）不得转注文。"""
        blocks = [
            blk(363, "title", "参考文献", 2, bbox=(0.2, 0.1, 0.8, 0.14)),
            blk(363, "text", "1. 以赛亚·伯林：《观念的力量》，译林出版社，2019年。",
                bbox=(0.1, 0.30, 0.9, 0.34)),
            blk(363, "text", "2. 马歇尔·伯曼：《一切坚固的东西都烟消云散了》，商务印书馆，2013年。",
                bbox=(0.1, 0.35, 0.9, 0.39)),
            blk(363, "text", "3. 哈贝马斯：《现代性的哲学话语》，译林出版社，2011年。",
                bbox=(0.1, 0.40, 0.9, 0.44)),
            blk(364, "title", "补充讲解", 1, bbox=(0.2, 0.1, 0.8, 0.14)),
        ]
        self.assertEqual(self._run(blocks), 0)

    def test_no_bbox_and_no_refs_no_action(self):
        """旧缓存无 bbox 且无引用证据 → 失败方向=不动作。"""
        blocks = [
            blk(10, "text", "1. a", bbox=None), blk(10, "text", "2. b", bbox=None),
            blk(10, "text", "3. c", bbox=None),
            blk(11, "title", "第一章", 1, bbox=None),
        ]
        self.assertEqual(self._run(blocks), 0)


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

    def test_back_matter_printed_pages_realign_to_unique_actual_titles(self):
        """LLM 把印刷页当扫描页时，唯一实际标题可双向纠正，不能只提前。"""
        back = [
            {"label": "Course Summary", "page_start": 265, "page_end": 272},
            {"label": "Situating the Lectures", "page_start": 273, "page_end": 294},
            {"label": "Index", "page_start": 295, "page_end": 310},
        ]
        blocks = [
            blk(288, "title", "COURSE SUMMARY", 1),
            blk(296, "title", "Situating the Lectures: Alessandro Fontana and Mauro Bertani", 1),
            blk(318, "title", "INDEX", 1),
            blk(333, "text", "last index entry"),
        ]
        changed = _fix_matter_boundaries_by_titles(blocks, [], back, [])
        self.assertEqual([(item["page_start"], item["page_end"]) for item in back],
                         [(288, 295), (296, 317), (318, 333)])
        self.assertEqual(len(changed["back"]), 3)

    def test_back_matter_deduplicates_fully_covered_unassigned_supplement(self):
        back = [
            {"label": "Course Summary", "page_start": 265, "page_end": 272},
            {"label": "Situating the Lectures", "page_start": 273, "page_end": 294},
            {"label": "Index", "page_start": 295, "page_end": 310},
            {"label": "补充后页", "page_start": 311, "page_end": 316,
             "coverage": "unassigned_nonempty"},
            {"label": "补充后页", "page_start": 318, "page_end": 333,
             "coverage": "unassigned_nonempty"},
        ]
        blocks = [
            blk(288, "title", "COURSE SUMMARY", 1),
            blk(296, "title", "Situating the Lectures: Alessandro Fontana and Mauro Bertani", 1),
            blk(318, "title", "INDEX", 1),
            blk(333, "text", "last index entry"),
        ]
        with self.assertLogs("stage2_common", level="INFO") as logs:
            changed = _fix_matter_boundaries_by_titles(blocks, [], back, [])
        self.assertEqual([(item["page_start"], item["page_end"]) for item in back],
                         [(288, 295), (296, 317), (318, 333)])
        self.assertEqual(len(changed["back"]), 3)
        self.assertEqual(changed["removed_supplements"], 2)
        self.assertIn("后页兜底区间去重: 2 段（完整覆盖）", "\n".join(logs.output))
        from stage2_common import _complete_matter_coverage
        coverage = _complete_matter_coverage(
            {"front_matter": [], "back_matter": back,
             "tree": {"level": 1, "type": "title", "location": [{"page": 24}], "children": []}},
            [{"page_idx": 332, "type": "text", "text": "last index entry"}])
        self.assertEqual(coverage["issues"], [])
        self.assertEqual(coverage["added_back"], [])

    def test_back_matter_partially_covered_supplement_is_not_deduplicated(self):
        back = [
            {"label": "Course Summary", "page_start": 265, "page_end": 272},
            {"label": "Situating the Lectures", "page_start": 273, "page_end": 294},
            {"label": "Index", "page_start": 295, "page_end": 310},
            {"label": "补充后页", "page_start": 311, "page_end": 319,
             "coverage": "unassigned_nonempty"},
        ]
        before = [dict(item) for item in back]
        blocks = [
            blk(288, "title", "COURSE SUMMARY", 1),
            blk(296, "title", "Situating the Lectures: Alessandro Fontana and Mauro Bertani", 1),
            blk(318, "title", "INDEX", 1),
            blk(333, "text", "last index entry"),
        ]
        changed = _fix_matter_boundaries_by_titles(blocks, [], back, [])
        self.assertEqual(changed["back"], [])
        self.assertEqual(back, before)

    def test_back_matter_non_fallback_duplicate_is_not_deduplicated(self):
        back = [
            {"label": "Course Summary", "page_start": 265, "page_end": 272},
            {"label": "Situating the Lectures", "page_start": 273, "page_end": 294},
            {"label": "Index", "page_start": 295, "page_end": 310},
            {"label": "补充后页", "page_start": 318, "page_end": 333},
        ]
        before = [dict(item) for item in back]
        blocks = [
            blk(288, "title", "COURSE SUMMARY", 1),
            blk(296, "title", "Situating the Lectures: Alessandro Fontana and Mauro Bertani", 1),
            blk(318, "title", "INDEX", 1),
            blk(333, "text", "last index entry"),
        ]
        changed = _fix_matter_boundaries_by_titles(blocks, [], back, [])
        self.assertEqual(changed["back"], [])
        self.assertEqual(back, before)

    def test_back_matter_late_match_is_not_made_when_ambiguous(self):
        back = [{"label": "Index", "page_start": 295, "page_end": 310}]
        blocks = [blk(318, "title", "INDEX", 1), blk(330, "title", "Index", 1)]
        changed = _fix_matter_boundaries_by_titles(blocks, [], back, [])
        self.assertEqual(back[0], {"label": "Index", "page_start": 295, "page_end": 310})
        self.assertEqual(changed["back"], [])

    def test_back_matter_label_substring_never_moves_body(self):
        for label, title, page in (("Notes", "Notes on Method", 50),
                                   ("Index", "Index of Subjects", 400),
                                   ("Notes", "Notes-2", 50)):
            back = [{"label": label, "page_start": 295, "page_end": 310}]
            blocks = [blk(page, "title", title, 1)]
            changed = _fix_matter_boundaries_by_titles(blocks, [], back, [])
            self.assertEqual(back[0], {"label": label, "page_start": 295, "page_end": 310})
            self.assertEqual(changed["back"], [])

    def test_back_matter_rejects_multiple_titles_on_candidate_page(self):
        back = [{"label": "Course Summary", "page_start": 265, "page_end": 272}]
        blocks = [blk(288, "title", "Preface", 1),
                  blk(288, "title", "COURSE SUMMARY", 1)]
        changed = _fix_matter_boundaries_by_titles(blocks, [], back, [])
        self.assertEqual(back[0]["page_start"], 265)
        self.assertEqual(changed["back"], [])

    def test_back_matter_single_title_inside_declared_range_realigns_start(self):
        back = [{"label": "Selected Bibliography", "page_start": 283, "page_end": 306}]
        blocks = [blk(298, "title", "SELECTED BIBLIOGRAPHY", 1)]
        changed = _fix_matter_boundaries_by_titles(blocks, [], back, [])
        self.assertEqual(back[0]["page_start"], 298)
        self.assertEqual(back[0]["page_end"], 306)
        self.assertEqual(len(changed["back"]), 1)

    def test_back_matter_toc_evidenced_multiple_titles_align(self):
        back = [
            {"label": "Notes", "page_start": 199, "page_end": 282},
            {"label": "Selected Bibliography", "page_start": 283, "page_end": 306},
            {"label": "补充后页", "page_start": 307, "page_end": 320,
             "coverage": "unassigned_nonempty"},
            {"label": "Index", "page_start": 322, "page_end": 333},
        ]
        blocks = [blk(214, "title", "NOTES", 1),
                  blk(214, "title", "Introduction", 1),
                  blk(298, "title", "SELECTED BIBLIOGRAPHY", 1),
                  blk(322, "title", "INDEX", 1)]
        toc = [{"text": "Introduction", "level": 1, "page": 1},
               {"text": "Notes", "level": 1, "page": 199},
               {"text": "Selected Bibliography", "level": 1, "page": 283},
               {"text": "Index", "level": 1, "page": 307}]
        changed = _fix_matter_boundaries_by_titles(blocks, [], back, toc)
        self.assertEqual([(item["page_start"], item["page_end"]) for item in back],
                         [(214, 297), (298, 306), (307, 320), (322, 333)])
        self.assertEqual(len(changed["back"]), 2)

    def test_back_matter_type_and_exact_toc_align_localized_labels(self):
        back = [
            {"type": "notes", "label": "注释", "page_start": 216, "page_end": 232},
            {"type": "bibliography", "label": "参考文献", "page_start": 233, "page_end": 253},
            {"type": "index", "label": "索引", "page_start": 254, "page_end": 318},
            {"type": "supplement", "label": "补充后页", "page_start": 319, "page_end": 320,
             "coverage": "unassigned_nonempty"},
            {"type": "supplement", "label": "补充后页", "page_start": 322, "page_end": 333,
             "coverage": "unassigned_nonempty"},
        ]
        blocks = [blk(214, "title", "NOTES", 1),
                  blk(214, "title", "Introduction", 1),
                  blk(298, "title", "SELECTED BIBLIOGRAPHY", 1),
                  blk(320, "text", "Zhu, Jiangnan. Why Are Offices for Sale in China?"),
                  blk(322, "title", "INDEX", 1),
                  blk(333, "text", "last index entry")]
        toc = [{"text": "Introduction", "level": 1, "page": 1},
               {"text": "Notes", "level": 1, "page": 199},
               {"text": "Selected Bibliography", "level": 1, "page": 283},
               {"text": "Index", "level": 1, "page": 307}]
        changed = _fix_matter_boundaries_by_titles(blocks, [], back, toc)
        self.assertEqual([(item["page_start"], item["page_end"]) for item in back],
                         [(214, 297), (298, 321), (322, 333)])
        self.assertEqual(len(changed["back"]), 3)
        self.assertEqual(changed["removed_supplements"], 2)

    def test_back_matter_type_toc_fallback_rejects_other_type(self):
        back = [{"type": "afterword", "label": "注释", "page_start": 216, "page_end": 232}]
        before = [dict(item) for item in back]
        blocks = [blk(214, "title", "NOTES", 1)]
        toc = [{"text": "Notes", "level": 1, "page": 199}]
        changed = _fix_matter_boundaries_by_titles(blocks, [], back, toc)
        self.assertEqual(back, before)
        self.assertEqual(changed["back"], [])

    def test_back_matter_type_toc_fallback_rejects_duplicate_titles(self):
        back = [{"type": "notes", "label": "注释", "page_start": 216, "page_end": 232}]
        before = [dict(item) for item in back]
        blocks = [blk(214, "title", "NOTES", 1), blk(220, "title", "Notes", 1)]
        toc = [{"text": "Notes", "level": 1, "page": 199}]
        changed = _fix_matter_boundaries_by_titles(blocks, [], back, toc)
        self.assertEqual(back, before)
        self.assertEqual(changed["back"], [])

    def test_back_matter_overlapping_input_does_not_get_repaired(self):
        back = [{"label": "Course Summary", "page_start": 265, "page_end": 300},
                {"label": "Index", "page_start": 295, "page_end": 310}]
        blocks = [blk(288, "title", "COURSE SUMMARY", 1),
                  blk(318, "title", "INDEX", 1)]
        changed = _fix_matter_boundaries_by_titles(blocks, [], back, [])
        self.assertEqual([item["page_start"] for item in back], [265, 295])
        self.assertEqual(changed["back"], [])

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
