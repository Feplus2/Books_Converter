"""exam 目录小题（出题 + 判分）回归测试。

全部使用 tempfile 手造的小数据，不依赖 `_regress/`；末尾有一个
"真实 baci 数据存在才跑"的冒烟测试，不存在则 skip。

运行：.venv/Scripts/python.exe tests/test_exam_toc.py
"""
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from exam.build_questions import build_book_questions
from exam.common import (
    REPO_ROOT,
    is_bare_label,
    label_strip,
    similar,
    title_match,
)
from exam.toc_exam import grade


LONG_100 = "a" * 100
SHORT_70 = "a" * 70
SHORT_69 = "a" * 69


def _write_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False)


def _write_text(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def _make_gold(tmp, book, entries, pages=()):
    """在 tmp 下造金标目录，返回 gold_root。pages 为页 dict 列表。"""
    gold_root = Path(tmp) / "gold"
    v1 = gold_root / book / "gold" / "v1"
    _write_json(v1 / "toc.json", {"book": book, "entries": entries})
    for page in pages:
        _write_json(v1 / "pages" / ("p%03d.json" % page["scan_page"]), page)
    return gold_root


def _page(scan_page, blocks, page_type="body", refused=None):
    page = {"scan_page": scan_page, "page_type": page_type, "blocks": blocks}
    if refused is not None:
        page["refused"] = refused
    return page


def _heading(text):
    return {"type": "heading", "text": text, "level": 1, "id": 1}


def _text(text):
    return {"type": "text", "text": text, "id": 2}


def _make_run(tmp, blocks=None, raw_blocks=None):
    """造管线输出目录；blocks 为 list（可 None 表示不写文件）。"""
    run = Path(tmp) / "run"
    run.mkdir(parents=True, exist_ok=True)
    if raw_blocks is not None:
        _write_text(run / "popo_blocks.json", raw_blocks)
    elif blocks is not None:
        _write_json(run / "popo_blocks.json", blocks)
    return run


def _question(text, expect_page, qid="baci-toc-001", kind="heading_on_page"):
    return {
        "id": qid,
        "book": "baci",
        "kind": kind,
        "text": text,
        "level": 1,
        "expect_page": expect_page,
        "derived_by": "gold_page_corroborated",
    }


# ---------------------------------------------------------------- 匹配函数

class TestLabelHelpers(unittest.TestCase):
    def test_label_strip(self):
        self.assertEqual(label_strip("Chapter 7: Fufi"), "Fufi")
        self.assertEqual(label_strip("CHAPTER 7: Fufi"), "Fufi")
        self.assertEqual(label_strip("Part I"), "")
        self.assertEqual(label_strip("第一部分 中国的 8 次危机"), "中国的 8 次危机")
        self.assertEqual(label_strip("第四章"), "")
        self.assertEqual(label_strip("正文标题"), "正文标题")
        self.assertEqual(label_strip("第一编 民法导论"), "第一编 民法导论")  # 编不在标签集里

    def test_is_bare_label(self):
        self.assertTrue(is_bare_label("第四章"))
        self.assertTrue(is_bare_label("Chapter 7"))
        self.assertTrue(is_bare_label("第二部分"))
        self.assertTrue(is_bare_label("Part I"))
        self.assertFalse(is_bare_label("第四章 1997 和 2008 年"))
        self.assertFalse(is_bare_label("Chapter 7: Fufi"))
        self.assertFalse(is_bare_label("引言"))


class TestTitleMatch(unittest.TestCase):
    def test_rule1_norm_equal(self):
        self.assertTrue(title_match("第一章 测试", "第一章测试"))
        self.assertTrue(title_match("François", "François"))
        # 不做重音折叠：NFKC 只做兼容分解，不把 ç 变成 c
        self.assertFalse(title_match("François", "Francois"))
        self.assertFalse(title_match("Francois", "François"))
        # 任何一方 norm 后为空 -> False
        self.assertFalse(title_match("", "第一章"))
        self.assertFalse(title_match("第一章", "   "))
        self.assertFalse(title_match("（）", "一"))  # norm 后为空

    def test_rule2_label_stripped_equal(self):
        self.assertTrue(title_match("Chapter 7: Fufi", "FUFI"))
        self.assertTrue(title_match("第4章 发展陷阱", "发展陷阱"))
        # 剩余部分不足 3 字符不走规则②（"引言"只有 2 字）
        self.assertFalse(title_match("第四章 引言", "引言"))
        # 已知可接受的宽松：编号不同但剩余标题相同时判真。
        # 出题侧靠"同页出题"兜底——候选必须出现在同一个金标页上，
        # 因此 Chapter 7 的条目不会因此匹配到另一页的 Chapter 8 标题。
        self.assertTrue(title_match("Chapter 7: Fufi", "Chapter 8: Fufi"))

    def test_rule3_substring_ratio_boundary(self):
        self.assertTrue(title_match(SHORT_70, LONG_100))   # 70% 命中
        self.assertFalse(title_match(SHORT_69, LONG_100))  # 69% 不命中
        self.assertFalse(title_match("abc", "abcdefgh"))   # 短者不足 4 字符

    def test_rule4_bare_label_prefix(self):
        full = "第四章 1997 和 2008 年中国 2 次“输入型”危机的发生、应对及影响"
        self.assertTrue(title_match("第四章", full))
        self.assertTrue(title_match(full, "第四章"))
        self.assertTrue(title_match("第四章", "第四章"))  # 走规则①
        self.assertFalse(title_match("第四章", "第五章 1997 和 2008 年中国 2 次危机"))
        self.assertTrue(title_match("Chapter 7", "Chapter 7: Fufi"))
        self.assertFalse(title_match("Chapter 7", "Chapter 8: Fufi"))

    def test_similar(self):
        self.assertEqual(similar("", "abc"), 0.0)
        self.assertEqual(similar("abc", ""), 0.0)
        self.assertAlmostEqual(similar("abc", "abc"), 1.0)
        self.assertGreaterEqual(
            similar("二、危机五：1989—1990 年改革以来的第二次经济危机",
                    "二、危机五：1988—1990 年改革以来的第二次经济危机"),
            0.85,
        )


# ---------------------------------------------------------------- 出题（有 scan_page）

class TestBuildScanPage(unittest.TestCase):
    """规则 a/d：scan_page 只作提示页，必须由该页正文候选佐证。"""

    def test_scan_page_corroborated_uses_gold_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            gold_root = _make_gold(
                tmp,
                "baci",
                [{"text": "第一章 起点", "level": 2, "scan_page": 12}],
                pages=[_page(12, [_heading("第一章 起点")])],
            )
            questions, stats = build_book_questions("baci", gold_root=gold_root)
        self.assertEqual(len(questions), 1)
        q = questions[0]
        self.assertEqual(q["id"], "baci-toc-001")
        self.assertEqual(q["book"], "baci")
        self.assertEqual(q["kind"], "heading_on_page")
        self.assertEqual(q["text"], "第一章 起点")
        self.assertEqual(q["toc_text"], "第一章 起点")
        self.assertEqual(q["level"], 2)
        self.assertEqual(q["expect_page"], 12)
        self.assertEqual(q["derived_by"], "gold_page_corroborated")
        self.assertEqual(q["corroboration"], {"page": 12, "sim": 1.0})
        self.assertEqual(stats["entries"], 1)
        self.assertEqual(stats["questions"], 1)
        self.assertEqual(stats["derived_gold_page_corroborated"], 1)
        self.assertEqual(stats["skipped_total"], 0)

    def test_scan_page_without_gold_pages_is_skipped(self):
        """没有正文页佐证时宁可不出题（旧规则会直接拿 scan_page 出题）。"""
        with tempfile.TemporaryDirectory() as tmp:
            gold_root = _make_gold(
                tmp, "baci", [{"text": "没有页文件", "level": 1, "scan_page": 3}]
            )
            questions, stats = build_book_questions("baci", gold_root=gold_root)
        self.assertEqual(questions, [])
        self.assertEqual(stats["skipped_uncorroborated"], 1)
        self.assertEqual(stats["skipped_total"], 1)

    def test_heading_text_preferred_and_ids_stable(self):
        """题号用目录条目顺序号，跳过的条目不重排。"""
        with tempfile.TemporaryDirectory() as tmp:
            gold_root = _make_gold(
                tmp,
                "baci",
                [
                    {"text": "", "heading_text": "  ", "scan_page": 1},
                    {"text": "旧标题", "heading_text": "新标题", "scan_page": 4},
                    {"text": "第三条", "scan_page": 6},
                ],
                pages=[
                    _page(4, [_heading("新标题")]),
                    _page(6, [_heading("第三条")]),
                ],
            )
            questions, stats = build_book_questions("baci", gold_root=gold_root)
        self.assertEqual([q["text"] for q in questions], ["新标题", "第三条"])
        self.assertEqual(
            [q["id"] for q in questions], ["baci-toc-002", "baci-toc-003"]
        )
        self.assertEqual(stats["skipped_empty_title"], 1)

    def test_missing_level_is_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            gold_root = _make_gold(
                tmp,
                "baci",
                [{"text": "无级别", "scan_page": 2}],
                pages=[_page(2, [_heading("无级别")])],
            )
            questions, _ = build_book_questions("baci", gold_root=gold_root)
        self.assertIsNone(questions[0]["level"])

    def test_missing_toc_returns_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            questions, stats = build_book_questions("baci", gold_root=tmp)
        self.assertEqual(questions, [])
        self.assertEqual(stats["questions"], 0)
        self.assertIn("error", stats)

    def test_toc_page_yields_no_candidates(self):
        """page_type == "toc" 的页不产生候选。"""
        with tempfile.TemporaryDirectory() as tmp:
            gold_root = _make_gold(
                tmp,
                "saint",
                [{"text": "只出现在目录页", "level": 1, "scan_page": 4}],
                pages=[
                    _page(4, [_heading("只出现在目录页")], page_type="toc"),
                ],
            )
            questions, stats = build_book_questions("saint", gold_root=gold_root)
        self.assertEqual(questions, [])
        self.assertEqual(stats["skipped_uncorroborated"], 1)

    def test_refused_page_yields_no_candidates(self):
        with tempfile.TemporaryDirectory() as tmp:
            gold_root = _make_gold(
                tmp,
                "saint",
                [{"text": "拒读页标题", "level": 1, "scan_page": 4}],
                pages=[_page(4, [_heading("拒读页标题")], refused=True)],
            )
            questions, stats = build_book_questions("saint", gold_root=gold_root)
        self.assertEqual(questions, [])
        self.assertEqual(stats["skipped_uncorroborated"], 1)

    def test_corrupt_page_json_does_not_raise(self):
        """金标页 JSON 损坏 -> 该页无候选，不抛异常。"""
        with tempfile.TemporaryDirectory() as tmp:
            gold_root = _make_gold(
                tmp,
                "baci",
                [{"text": "坏页上的标题", "scan_page": 4}],
            )
            _write_text(
                Path(gold_root) / "baci" / "gold" / "v1" / "pages" / "p004.json",
                "{not valid json",
            )
            questions, stats = build_book_questions("baci", gold_root=gold_root)
        self.assertEqual(questions, [])
        self.assertEqual(stats["skipped_uncorroborated"], 1)

    def test_toc_typo_corrected_by_gold_page(self):
        """目录写 1989、正文页实为 1988（similar >= 0.85）-> 出题且用正文用词。"""
        toc_text = "二、危机五：1989—1990 年改革以来的第二次经济危机及“三农”应对"
        gold_text = "二、危机五：1988—1990 年改革以来的第二次经济危机及“三农”应对"
        with tempfile.TemporaryDirectory() as tmp:
            gold_root = _make_gold(
                tmp,
                "baci",
                [{"text": toc_text, "level": 3, "scan_page": 138}],
                pages=[_page(138, [_heading(gold_text)])],
            )
            questions, _ = build_book_questions("baci", gold_root=gold_root)
        self.assertEqual(len(questions), 1)
        q = questions[0]
        self.assertEqual(q["text"], gold_text)
        self.assertIn("1988—1990", q["text"])
        self.assertNotIn("1989—1990", q["text"])
        self.assertEqual(q["toc_text"], toc_text)
        self.assertEqual(q["expect_page"], 138)
        self.assertGreaterEqual(q["corroboration"]["sim"], 0.85)

    def test_title_on_next_page_is_nearby(self):
        """scan_page 指向章号页/题词页，标题在下一页 -> 出题并记 nearby。"""
        with tempfile.TemporaryDirectory() as tmp:
            gold_root = _make_gold(
                tmp,
                "born",
                [{"text": "Chapter 7: Fufi", "level": 2, "scan_page": 144}],
                pages=[
                    _page(144, [_text("In South Africa, black people have dogs.")]),
                    _page(145, [_heading("FUFI")]),
                ],
            )
            questions, stats = build_book_questions("born", gold_root=gold_root)
        self.assertEqual(len(questions), 1)
        q = questions[0]
        self.assertEqual(q["text"], "FUFI")
        self.assertEqual(q["expect_page"], 145)
        self.assertEqual(q["derived_by"], "gold_page_nearby")
        self.assertEqual(stats["derived_gold_page_nearby"], 1)

    def test_hint_page_hit_wins_over_plus_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            gold_root = _make_gold(
                tmp,
                "born",
                [{"text": "Chapter 1: Run", "level": 2, "scan_page": 5}],
                pages=[
                    _page(5, [_heading("RUN")]),
                    _page(6, [_heading("RUN")]),
                ],
            )
            questions, stats = build_book_questions("born", gold_root=gold_root)
        self.assertEqual(len(questions), 1)
        self.assertEqual(questions[0]["expect_page"], 5)
        self.assertEqual(questions[0]["derived_by"], "gold_page_corroborated")
        self.assertEqual(stats["skipped_ambiguous"], 0)

    def test_plus_one_and_plus_two_without_hint_is_skipped(self):
        """窗口内 +1、+2 都命中但不含 hint -> 多页歧义，跳过。"""
        with tempfile.TemporaryDirectory() as tmp:
            gold_root = _make_gold(
                tmp,
                "born",
                [{"text": "某标题", "level": 2, "scan_page": 5}],
                pages=[
                    _page(5, [_text("不相干的短句")]),
                    _page(6, [_heading("某标题")]),
                    _page(7, [_heading("某标题")]),
                ],
            )
            questions, stats = build_book_questions("born", gold_root=gold_root)
        self.assertEqual(questions, [])
        self.assertEqual(stats["skipped_ambiguous"], 1)
        self.assertEqual(stats["skipped_total"], 1)

    def test_text_block_in_first_three_is_candidate(self):
        """金标把标题标成 text（前 3 块、norm 后 <= 40）也能出题。"""
        with tempfile.TemporaryDirectory() as tmp:
            gold_root = _make_gold(
                tmp,
                "baci",
                [{"text": "正文短标题", "level": 2, "scan_page": 3}],
                pages=[_page(3, [_text("正文短标题")])],
            )
            questions, _ = build_book_questions("baci", gold_root=gold_root)
        self.assertEqual(len(questions), 1)
        self.assertEqual(questions[0]["text"], "正文短标题")
        self.assertEqual(questions[0]["expect_page"], 3)

    def test_long_text_block_is_not_candidate(self):
        """norm 后超过 40 字的 text 块不算标题候选。"""
        long_title = "长" * 50
        with tempfile.TemporaryDirectory() as tmp:
            gold_root = _make_gold(
                tmp,
                "baci",
                [{"text": long_title, "scan_page": 3}],
                pages=[_page(3, [_text(long_title)])],
            )
            questions, stats = build_book_questions("baci", gold_root=gold_root)
        self.assertEqual(questions, [])
        self.assertEqual(stats["skipped_uncorroborated"], 1)

    def test_text_block_after_first_three_is_not_candidate(self):
        with tempfile.TemporaryDirectory() as tmp:
            gold_root = _make_gold(
                tmp,
                "baci",
                [{"text": "目标标题", "scan_page": 3}],
                pages=[
                    _page(
                        3,
                        [_text("甲"), _text("乙"), _text("丙"), _text("目标标题")],
                    )
                ],
            )
            questions, stats = build_book_questions("baci", gold_root=gold_root)
        self.assertEqual(questions, [])
        self.assertEqual(stats["skipped_uncorroborated"], 1)

    def test_adjacent_candidates_concatenated(self):
        """"第四章" + "1997 和…" 两个相邻候选拼接后匹配 -> 出题。"""
        full = "第四章 1997 和 2008 年中国 2 次“输入型”危机的发生、应对及影响"
        with tempfile.TemporaryDirectory() as tmp:
            gold_root = _make_gold(
                tmp,
                "baci",
                [{"text": full, "level": 2, "scan_page": 185}],
                pages=[
                    _page(
                        185,
                        [_text("第四章"), _text("1997 和 2008 年中国 2 次“输入型”危机的发生、应对及影响")],
                    )
                ],
            )
            questions, _ = build_book_questions("baci", gold_root=gold_root)
        self.assertEqual(len(questions), 1)
        self.assertEqual(questions[0]["text"], full)
        self.assertEqual(questions[0]["expect_page"], 185)

    def test_tie_prefers_earlier_single_candidate(self):
        """heading_text 与完整 text 各与一个候选 100% 相似时，取页内先出现的候选。

        baci 第二部分（p251）即此形态：题目文本落回"第二部分"这个纯标签，
        判分时才能暴露"部标题被挪到 p254"的管线问题（拼接候选同分不抢跑）。
        """
        full = "第二部分 关于全球危机与中国对策研究的简报和会议记录选辑"
        with tempfile.TemporaryDirectory() as tmp:
            gold_root = _make_gold(
                tmp,
                "baci",
                [{"text": full, "heading_text": "第二部分", "level": 1, "scan_page": 251}],
                pages=[
                    _page(
                        251,
                        [
                            _heading("第二部分"),
                            _heading("关于全球危机与中国对策研究的简报和会议记录选辑"),
                        ],
                    )
                ],
            )
            questions, _ = build_book_questions("baci", gold_root=gold_root)
        self.assertEqual(len(questions), 1)
        self.assertEqual(questions[0]["text"], "第二部分")
        self.assertEqual(questions[0]["toc_text"], full)
        self.assertEqual(questions[0]["expect_page"], 251)


# ---------------------------------------------------------------- 出题（无 scan_page，全书搜索）

class TestBuildPageSearch(unittest.TestCase):
    """规则 a：无 scan_page 时在全书范围内找唯一佐证页。"""

    def test_unique_hit_builds_question(self):
        with tempfile.TemporaryDirectory() as tmp:
            gold_root = _make_gold(
                tmp,
                "saint",
                [{"text": "第一章 测试", "level": 1}],
                pages=[_page(3, [_heading("第一章 测试")])],
            )
            questions, stats = build_book_questions("saint", gold_root=gold_root)
        self.assertEqual(len(questions), 1)
        self.assertEqual(questions[0]["expect_page"], 3)
        self.assertEqual(questions[0]["derived_by"], "gold_page_search")
        self.assertEqual(stats["derived_gold_page_search"], 1)

    def test_zero_hits_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            gold_root = _make_gold(
                tmp,
                "saint",
                [{"text": "目录里有但正文没有", "level": 1}],
                pages=[_page(3, [_heading("完全不同的标题")])],
            )
            questions, stats = build_book_questions("saint", gold_root=gold_root)
        self.assertEqual(questions, [])
        self.assertEqual(stats["skipped_uncorroborated"], 1)
        self.assertEqual(stats["skipped_total"], 1)

    def test_two_pages_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            gold_root = _make_gold(
                tmp,
                "saint",
                [{"text": "重复的标题", "level": 1}],
                pages=[
                    _page(3, [_heading("重复的标题")]),
                    _page(5, [_heading("重复的标题")]),
                ],
            )
            questions, stats = build_book_questions("saint", gold_root=gold_root)
        self.assertEqual(questions, [])
        self.assertEqual(stats["skipped_ambiguous"], 1)

    def test_toc_page_hit_is_ignored(self):
        """目录页上的 heading 命中不能拿来做题。"""
        with tempfile.TemporaryDirectory() as tmp:
            gold_root = _make_gold(
                tmp,
                "saint",
                [{"text": "只出现在目录页", "level": 1}],
                pages=[_page(4, [_heading("只出现在目录页")], page_type="toc")],
            )
            questions, stats = build_book_questions("saint", gold_root=gold_root)
        self.assertEqual(questions, [])
        self.assertEqual(stats["skipped_uncorroborated"], 1)

    def test_toc_page_hit_ignored_body_hit_used(self):
        with tempfile.TemporaryDirectory() as tmp:
            gold_root = _make_gold(
                tmp,
                "saint",
                [{"text": "正文里的标题", "level": 1}],
                pages=[
                    _page(4, [_heading("正文里的标题")], page_type="toc"),
                    _page(9, [_heading("正文里的标题")]),
                ],
            )
            questions, stats = build_book_questions("saint", gold_root=gold_root)
        self.assertEqual(len(questions), 1)
        self.assertEqual(questions[0]["expect_page"], 9)
        self.assertEqual(stats["skipped_ambiguous"], 0)

    def test_empty_titles_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            gold_root = _make_gold(
                tmp,
                "saint",
                [
                    {"text": "", "level": 1},
                    {"text": None, "heading_text": "", "level": 1},
                    {"text": "   ", "level": 1},
                ],
            )
            questions, stats = build_book_questions("saint", gold_root=gold_root)
        self.assertEqual(questions, [])
        self.assertEqual(stats["skipped_empty_title"], 3)

    def test_70_percent_boundary(self):
        """短/长 = 70% 命中；69% 不命中。"""
        with tempfile.TemporaryDirectory() as tmp:
            gold_root = _make_gold(
                tmp,
                "saint",
                [
                    {"text": SHORT_70, "level": 1},
                    {"text": SHORT_69, "level": 1},
                ],
                pages=[_page(3, [_heading(LONG_100)])],
            )
            questions, stats = build_book_questions("saint", gold_root=gold_root)
        self.assertEqual(len(questions), 1)
        self.assertEqual(questions[0]["expect_page"], 3)
        self.assertEqual(questions[0]["derived_by"], "gold_page_search")
        self.assertEqual(stats["skipped_uncorroborated"], 1)


# ---------------------------------------------------------------- 判分

class TestGrade(unittest.TestCase):
    """判分：pass / fail / error / unknown。"""

    def test_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = _make_run(
                tmp,
                [
                    {"type": "title", "content": "第一章 测试", "page": 5, "level": 1},
                    {"type": "text", "content": "正文内容", "page": 5, "level": 0},
                ],
            )
            report = grade([_question("第一章 测试", 5)], run)
        self.assertEqual(report["kind"], "toc_exam")
        self.assertEqual(report["summary"]["total"], 1)
        self.assertEqual(report["summary"]["pass"], 1)
        self.assertEqual(report["pass_rate"], 1.0)
        result = report["results"][0]
        self.assertEqual(result["verdict"], "pass")
        self.assertEqual(result["id"], "baci-toc-001")
        self.assertEqual(result["book"], "baci")
        self.assertEqual(result["kind"], "heading_on_page")
        self.assertEqual(result["text"], "第一章 测试")
        self.assertEqual(result["expect_page"], 5)
        self.assertIsNone(result["in_nav"])

    def test_fail_wrong_page_off_by_one_is_fail(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = _make_run(
                tmp, [{"type": "title", "content": "第一章 测试", "page": 5, "level": 1}]
            )
            report = grade([_question("第一章 测试", 6)], run)
        result = report["results"][0]
        self.assertEqual(result["verdict"], "fail")
        self.assertIn("第5页", result["reason"])
        self.assertIn("第6页", result["reason"])
        self.assertEqual(result["evidence"]["found_pages"], [5])
        self.assertEqual(report["pass_rate"], 0.0)

    def test_fail_title_not_found(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = _make_run(
                tmp, [{"type": "title", "content": "别的标题", "page": 5, "level": 1}]
            )
            report = grade([_question("第一章 测试", 5)], run)
        result = report["results"][0]
        self.assertEqual(result["verdict"], "fail")
        self.assertEqual(result["reason"], "管线输出里找不到该标题")
        self.assertEqual(result["evidence"]["found_pages"], [])

    def test_error_when_blocks_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = _make_run(tmp)
            report = grade([_question("第一章 测试", 5)], run)
        self.assertEqual(report["summary"]["error"], 1)
        self.assertEqual(report["results"][0]["verdict"], "error")
        self.assertIn("reason", report["results"][0])
        self.assertIn("evidence", report["results"][0])
        self.assertIsNone(report["pass_rate"])

    def test_error_when_blocks_malformed(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = _make_run(tmp, raw_blocks="{not a list")
            report = grade([_question("第一章 测试", 5)], run)
        self.assertEqual(report["results"][0]["verdict"], "error")

    def test_unknown_when_expect_page_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = _make_run(
                tmp, [{"type": "title", "content": "第一章 测试", "page": 5, "level": 1}]
            )
            report = grade([_question("第一章 测试", None)], run)
        self.assertEqual(report["results"][0]["verdict"], "unknown")
        self.assertIn("reason", report["results"][0])

    def test_unknown_when_expect_page_not_int(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = _make_run(
                tmp, [{"type": "title", "content": "第一章 测试", "page": 5, "level": 1}]
            )
            report = grade([_question("第一章 测试", "5")], run)
        self.assertEqual(report["results"][0]["verdict"], "unknown")

    def test_unknown_for_unsupported_kind(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = _make_run(
                tmp, [{"type": "title", "content": "第一章 测试", "page": 5, "level": 1}]
            )
            report = grade([_question("第一章 测试", 5, kind="other_kind")], run)
        self.assertEqual(report["results"][0]["verdict"], "unknown")

    def test_unknown_when_question_title_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = _make_run(
                tmp, [{"type": "title", "content": "第一章 测试", "page": 5, "level": 1}]
            )
            report = grade([_question("   ", 5)], run)
        self.assertEqual(report["results"][0]["verdict"], "unknown")

    def test_70_percent_boundary_in_grade(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = _make_run(
                tmp, [{"type": "title", "content": LONG_100, "page": 5, "level": 1}]
            )
            ok = grade([_question(SHORT_70, 5, qid="q70")], run)
            bad = grade([_question(SHORT_69, 5, qid="q69")], run)
        self.assertEqual(ok["results"][0]["verdict"], "pass")
        self.assertEqual(bad["results"][0]["verdict"], "fail")

    def test_txt_split_removed_before_compare(self):
        """content 里的 <|txt_split|> 不能污染比对。"""
        with tempfile.TemporaryDirectory() as tmp:
            run = _make_run(
                tmp,
                [{"type": "title", "content": "第一章<|txt_split|>测试", "page": 5, "level": 1}],
            )
            report = grade([_question("第一章 测试", 5)], run)
        self.assertEqual(report["results"][0]["verdict"], "pass")

    def test_txt_split_with_spaces(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = _make_run(
                tmp,
                [{"type": "title", "content": "前言 <|txt_split|> 说明", "page": 2, "level": 1}],
            )
            report = grade([_question("前言 说明", 2)], run)
        self.assertEqual(report["results"][0]["verdict"], "pass")

    def test_title_blocks_preferred_over_text_blocks(self):
        """同一标题 title 块在 5 页、text 标题块在 7 页：按 title 判，7 页是 fail。"""
        with tempfile.TemporaryDirectory() as tmp:
            run = _make_run(
                tmp,
                [
                    {"type": "title", "content": "第一章 测试", "page": 5, "level": 1},
                    {"type": "text", "content": "第一章 测试", "page": 7, "level": 2},
                ],
            )
            report = grade([_question("第一章 测试", 7)], run)
        result = report["results"][0]
        self.assertEqual(result["verdict"], "fail")
        self.assertEqual(result["evidence"]["found_pages"], [5])
        self.assertEqual(result["evidence"]["block_kind"], "title")

    def test_text_blocks_with_level_accepted_as_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = _make_run(
                tmp,
                [
                    {"type": "text", "content": "第一章 测试", "page": 7, "level": 2},
                    {"type": "text", "content": "第一章 测试", "page": 9, "level": 0},
                    {"type": "text", "content": "第一章 测试", "page": 11, "level": 7},
                ],
            )
            report = grade([_question("第一章 测试", 7)], run)
        result = report["results"][0]
        self.assertEqual(result["verdict"], "pass")
        self.assertEqual(result["evidence"]["found_pages"], [7])
        self.assertEqual(result["evidence"]["block_kind"], "text")

    def test_blocks_without_page_are_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = _make_run(
                tmp, [{"type": "title", "content": "第一章 测试", "level": 1}]
            )
            report = grade([_question("第一章 测试", 5)], run)
        self.assertEqual(report["results"][0]["verdict"], "fail")

    def test_empty_questions(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = _make_run(tmp, [])
            report = grade([], run)
        self.assertEqual(report["summary"]["total"], 0)
        self.assertIsNone(report["pass_rate"])
        self.assertIsNone(report["nav_rate"])

    def test_label_prefix_matches_pipeline_title(self):
        """"FUFI" 与管线 "Chapter 7: Fufi" 判为同一标题（规则②，标签前缀不同）。"""
        with tempfile.TemporaryDirectory() as tmp:
            run = _make_run(
                tmp, [{"type": "title", "content": "Chapter 7: Fufi", "page": 5, "level": 2}]
            )
            report = grade([_question("FUFI", 5)], run)
        self.assertEqual(report["results"][0]["verdict"], "pass")

    def test_bare_label_matches_prefixed_pipeline_title(self):
        """纯标签"第四章"与管线"第四章\\n1997 和…"判为同一标题（规则④）。"""
        with tempfile.TemporaryDirectory() as tmp:
            run = _make_run(
                tmp,
                [
                    {
                        "type": "title",
                        "content": "第四章\n1997 和 2008 年中国 2 次“输入型”危机的发生、应对及影响",
                        "page": 5,
                        "level": 2,
                    }
                ],
            )
            report = grade([_question("第四章", 5)], run)
        self.assertEqual(report["results"][0]["verdict"], "pass")

    def test_bare_label_with_wrong_number_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = _make_run(
                tmp,
                [
                    {
                        "type": "title",
                        "content": "第五章\n1997 和 2008 年中国 2 次危机的发生、应对及影响",
                        "page": 5,
                        "level": 2,
                    }
                ],
            )
            report = grade([_question("第四章", 5)], run)
        self.assertEqual(report["results"][0]["verdict"], "fail")

    def test_accent_not_folded_when_grading(self):
        """判分同样不做重音折叠：François 与 Francois 不算同一标题。"""
        with tempfile.TemporaryDirectory() as tmp:
            run = _make_run(
                tmp,
                [{"type": "title", "content": "Foreword: Francois Ewald", "page": 5, "level": 1}],
            )
            report = grade([_question("Foreword: François Ewald", 5)], run)
        self.assertEqual(report["results"][0]["verdict"], "fail")


NAV_XHTML = """<?xml version='1.0' encoding='utf-8'?>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops">
  <head><title>t</title></head>
  <body>
    <nav epub:type="landmarks"><ol><li><a href="cover.xhtml">封面</a></li></ol></nav>
    <nav epub:type="toc" id="id" role="doc-toc">
      <h2>目录</h2>
      <ol>
        <li><a href="c1.xhtml">第一章 &amp; 测试</a></li>
        <li><a href="c2.xhtml">第二章
多行标题</a></li>
      </ol>
    </nav>
  </body>
</html>
"""

NCX_XML = """<?xml version='1.0' encoding='utf-8'?>
<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/">
  <navMap>
    <navPoint id="n1"><navLabel><text>第一章 测试</text></navLabel><content src="c1.xhtml"/></navPoint>
  </navMap>
</ncx>
"""


def _make_epub(run, nav_text=None, ncx_text=None):
    epub_dir = Path(run) / "epub"
    epub_dir.mkdir(parents=True, exist_ok=True)
    path = epub_dir / "test.epub"
    with zipfile.ZipFile(path, "w") as archive:
        if nav_text is not None:
            archive.writestr("EPUB/nav.xhtml", nav_text)
        if ncx_text is not None:
            archive.writestr("EPUB/toc.ncx", ncx_text)
    return path


class TestNav(unittest.TestCase):
    """EPUB 导航：in_nav 是附加字段，不影响 verdict。"""

    def _blocks(self):
        return [
            {"type": "title", "content": "第一章 & 测试", "page": 5, "level": 1},
            {"type": "title", "content": "第二章 多行标题", "page": 9, "level": 1},
        ]

    def test_in_nav_true_false_and_rate(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = _make_run(tmp, self._blocks())
            _make_epub(run, nav_text=NAV_XHTML)
            report = grade(
                [
                    _question("第一章 & 测试", 5, qid="q1"),
                    _question("第二章 多行标题", 9, qid="q2"),
                    _question("第三章 不在导航", 12, qid="q3"),
                ],
                run,
            )
        verdicts = [r["verdict"] for r in report["results"]]
        navs = [r["in_nav"] for r in report["results"]]
        self.assertEqual(verdicts, ["pass", "pass", "fail"])
        self.assertEqual(navs, [True, True, False])
        self.assertEqual(report["nav_rate"], round(2 / 3, 4))

    def test_nav_does_not_change_verdict(self):
        """in_nav=True 但页码错，仍是 fail。"""
        with tempfile.TemporaryDirectory() as tmp:
            run = _make_run(tmp, self._blocks())
            _make_epub(run, nav_text=NAV_XHTML)
            report = grade([_question("第一章 & 测试", 99)], run)
        result = report["results"][0]
        self.assertEqual(result["verdict"], "fail")
        self.assertIs(result["in_nav"], True)

    def test_no_epub_gives_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = _make_run(tmp, self._blocks())
            report = grade([_question("第一章 & 测试", 5)], run)
        self.assertIsNone(report["results"][0]["in_nav"])
        self.assertIsNone(report["nav_rate"])

    def test_broken_epub_gives_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = _make_run(tmp, self._blocks())
            epub_dir = Path(run) / "epub"
            epub_dir.mkdir(parents=True, exist_ok=True)
            with open(epub_dir / "bad.epub", "wb") as f:
                f.write(b"this is not a zip")
            report = grade([_question("第一章 & 测试", 5)], run)
        self.assertEqual(report["results"][0]["verdict"], "pass")
        self.assertIsNone(report["results"][0]["in_nav"])

    def test_ncx_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = _make_run(tmp, self._blocks())
            _make_epub(run, ncx_text=NCX_XML)
            report = grade([_question("第一章 测试", 5)], run)
        self.assertIs(report["results"][0]["in_nav"], True)

    def test_nav_without_toc_nav_falls_back_to_ncx(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = _make_run(tmp, self._blocks())
            nav_no_toc = "<html><body><nav epub:type='landmarks'><a href='x'>x</a></nav></body></html>"
            _make_epub(run, nav_text=nav_no_toc, ncx_text=NCX_XML)
            report = grade([_question("第一章 测试", 5)], run)
        self.assertIs(report["results"][0]["in_nav"], True)

    def test_nav_uses_title_match_label_prefix(self):
        """导航比对也用 common.title_match：题目"FUFI"能对上导航"Chapter 7: Fufi"。"""
        nav = (
            "<html><body><nav epub:type='toc'><ol>"
            "<li><a href='c7.xhtml'>Chapter 7: Fufi</a></li>"
            "</ol></nav></body></html>"
        )
        with tempfile.TemporaryDirectory() as tmp:
            run = _make_run(
                tmp, [{"type": "title", "content": "FUFI", "page": 5, "level": 2}]
            )
            _make_epub(run, nav_text=nav)
            report = grade([_question("FUFI", 5)], run)
        self.assertIs(report["results"][0]["in_nav"], True)


class TestRealDataSmoke(unittest.TestCase):
    """真实数据冒烟：存在才跑，不存在 skip。"""

    def test_baci_questions_and_grade(self):
        toc_path = REPO_ROOT / "_regress" / "gold" / "baci" / "gold" / "v1" / "toc.json"
        run_dir = REPO_ROOT / "_regress" / "night-batch" / "baci"
        if not (toc_path.is_file() and (run_dir / "popo_blocks.json").is_file()):
            self.skipTest("缺少 baci 真实数据（_regress），跳过冒烟")
        questions, stats = build_book_questions("baci")
        self.assertGreaterEqual(len(questions), 60)
        self.assertEqual(stats["questions"], len(questions))
        # 目录笔误（1989—1990）必须被正文页用词（1988—1990）修正或整条跳过，
        # 绝不能把目录的笔误原样当成题目文字。
        for question in questions:
            self.assertNotIn("1989—1990", question["text"])
        report = grade(questions, run_dir)
        self.assertEqual(report["summary"]["total"], len(questions))
        self.assertGreaterEqual(report["summary"]["pass"], 50)


if __name__ == "__main__":
    unittest.main()
