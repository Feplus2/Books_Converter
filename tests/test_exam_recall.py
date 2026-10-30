"""exam.text_recall 单元测试：文字召回/多余率（防"删内容过关"）。

全部用 tempfile 手造小型金标目录与 popo_blocks，不依赖 _regress；
末尾附一个 baci 冒烟（样本存在才跑）。

运行：.venv/Scripts/python.exe tests/test_exam_recall.py
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from exam.common import GOLD_ROOT, REPO_ROOT
from exam.text_recall import grade, page_scores


def _cjk(count, start=0x4E00):
    """生成互不重复的汉字串（保证 n-gram 不会意外重叠）。"""
    return "".join(chr(start + i) for i in range(count))


def _write_page(gold_root, book, page, text="", blocks=None, confidence="high",
                page_type="body", refused=False, scan_page=None):
    """手造金标页 pNNN.json。page_type=None 表示字段缺失。"""
    pages_dir = Path(gold_root) / book / "gold" / "v1" / "pages"
    pages_dir.mkdir(parents=True, exist_ok=True)
    if blocks is None:
        blocks = [("text", text)] if text else []
    obj = {
        "scan_page": page if scan_page is None else scan_page,
        "blocks": [{"type": t, "text": s} for t, s in blocks],
        "refused": refused,
        "confidence": confidence,
    }
    if page_type is not None:
        obj["page_type"] = page_type
    (pages_dir / f"p{page:03d}.json").write_text(
        json.dumps(obj, ensure_ascii=False), encoding="utf-8")


def _write_run(run_dir, entries):
    """手造管线 popo_blocks.json。entries: [(page, type, content), ...]。"""
    root = Path(run_dir)
    root.mkdir(parents=True, exist_ok=True)
    blocks = [{"type": t, "page": p, "content": c} for p, t, c in entries]
    (root / "popo_blocks.json").write_text(
        json.dumps(blocks, ensure_ascii=False), encoding="utf-8")


class TestPageScores(unittest.TestCase):
    def test_identical_recall_one(self):
        text = _cjk(40)
        sc = page_scores(text, text)
        self.assertAlmostEqual(sc["recall"], 1.0)
        self.assertAlmostEqual(sc["extra"], 0.0)
        self.assertEqual(sc["gold_len"], 36)  # 40 字 → 36 个 5-gram

    def test_missing_half_recall_about_half(self):
        gold = _cjk(120)
        run = gold[:60]  # 管线只留下一半
        sc = page_scores(gold, run)
        self.assertGreater(sc["recall"], 0.35)
        self.assertLess(sc["recall"], 0.65)
        self.assertLess(sc["recall"], 0.80)  # 会判 fail

    def test_extra_content_detected(self):
        gold = _cjk(60)
        run = gold + _cjk(40, start=0x6000)  # 管线多出金标没有的内容
        sc = page_scores(gold, run)
        self.assertAlmostEqual(sc["recall"], 1.0)
        self.assertIsNotNone(sc["extra"])
        self.assertGreater(sc["extra"], 0.35)

    def test_neighbor_gold_excuses_extra(self):
        """邻页金标内容出现在管线本页（跨页漂移）不算多余。"""
        gold = _cjk(40)
        neighbor = _cjk(30, start=0x7000)
        # 管线 P 页只有邻页内容（漂移过来），窗口里含本页金标 → recall 满、extra 0
        sc = page_scores(gold, gold + neighbor,
                         run_page_text=neighbor, gold_neighbors=[neighbor])
        self.assertAlmostEqual(sc["recall"], 1.0)
        self.assertEqual(sc["extra"], 0.0)

    def test_norm_ignores_punctuation_and_space(self):
        sc = page_scores("第一章：绪论 2024 年！", "第一章绪论2024年")
        self.assertAlmostEqual(sc["recall"], 1.0)
        self.assertEqual(page_scores("第一章 绪论", "第一章绪论")["recall"], 1.0)

    def test_short_gold_has_no_recall(self):
        sc = page_scores("短", "短")
        self.assertIsNone(sc["recall"])
        self.assertIsNone(sc["extra"])


class TestGrade(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.gold = Path(self._tmp.name) / "gold"
        self.run = Path(self._tmp.name) / "run"

    def test_pass_identical(self):
        text = _cjk(60)
        _write_page(self.gold, "b", 1, text)
        _write_run(self.run, [(1, "text", text)])
        rep = grade("b", self.run, gold_root=self.gold)
        self.assertNotIn("error", rep)
        self.assertEqual(rep["pages_graded"], 1)
        self.assertEqual(rep["results"][0]["verdict"], "pass")
        self.assertAlmostEqual(rep["recall_median"], 1.0)
        self.assertAlmostEqual(rep["recall_p10"], 1.0)
        self.assertEqual(rep["pages_recall_lt_0.8"], 0)
        self.assertEqual(rep["pages_extra_gt_0.35"], 0)

    def test_deleted_half_fails(self):
        gold = _cjk(120)
        _write_page(self.gold, "b", 1, gold)
        _write_run(self.run, [(1, "text", gold[:60])])
        rep = grade("b", self.run, gold_root=self.gold)
        self.assertEqual(rep["pages_graded"], 1)
        entry = rep["results"][0]
        self.assertEqual(entry["verdict"], "fail")
        self.assertIn("召回", entry["reason"])
        self.assertEqual(rep["pages_recall_lt_0.8"], 1)

    def test_pipeline_extra_fails(self):
        # 金标页要够长（5-gram 数 >= MIN_GOLD_GRAMS_FOR_EXTRA），否则多余率不判 fail
        gold = _cjk(120)
        _write_page(self.gold, "b", 1, gold)
        _write_run(self.run, [(1, "text", gold + _cjk(80, start=0x6000))])
        rep = grade("b", self.run, gold_root=self.gold)
        entry = rep["results"][0]
        self.assertEqual(entry["verdict"], "fail")
        self.assertIn("多出", entry["reason"])
        self.assertAlmostEqual(entry["recall"], 1.0)
        self.assertEqual(rep["pages_extra_gt_0.35"], 1)

    def test_table_html_content_recalled(self):
        """表格块 content 是 HTML：剥掉标签后表格文本要算进召回（baci p72 形态）。"""
        head = "表格前的正文内容测试样本甲乙丙丁戊己庚辛壬癸"
        cells = "项目总数 按建设性质分 按建设地区分 改建扩建 新建 东北 内地"
        _write_page(self.gold, "b", 1, head + cells)
        html = ("<table><tr><td>项目总数</td><td>按建设性质分</td>"
                "<td>按建设地区分</td></tr><tr><td>改建扩建</td><td>新建</td>"
                "<td>东北</td><td>内地</td></tr></table>")
        _write_run(self.run, [(1, "text", head), (1, "table", html)])
        rep = grade("b", self.run, gold_root=self.gold)
        entry = rep["results"][0]
        self.assertAlmostEqual(entry["recall"], 1.0)
        self.assertEqual(entry["verdict"], "pass")

    def test_sparse_gold_extra_unknown_not_fail(self):
        """金标页文本太少 + 多余率高 -> unknown（分不清金标漏读还是管线多出）。"""
        gold = _cjk(40)                      # 5-gram 36 个 < MIN_GOLD_GRAMS_FOR_EXTRA
        _write_page(self.gold, "b", 1, gold)
        _write_run(self.run, [(1, "text", gold + _cjk(200, start=0x6000))])
        rep = grade("b", self.run, gold_root=self.gold)
        entry = rep["results"][0]
        self.assertEqual(entry["verdict"], "unknown")
        self.assertIn("金标页文本过少", entry["reason"])
        self.assertEqual(rep["pages_extra_gt_0.35"], 0)
        self.assertEqual(rep["summary"]["unknown"], 0)  # unknown 不进统计
        self.assertEqual(rep["pages_graded"], 0)

    def test_cross_page_drift_still_recalls(self):
        """金标页 P 的最后一段落在管线 P+1 页：窗口取 P±1 → recall 仍≈1。"""
        head = _cjk(60)
        tail = _cjk(60, start=0x5000)
        _write_page(self.gold, "b", 5, blocks=[("text", head), ("text", tail)])
        _write_run(self.run, [(5, "text", head), (6, "text", tail)])
        rep = grade("b", self.run, gold_root=self.gold)
        self.assertEqual(rep["pages_graded"], 1)
        entry = rep["results"][0]
        self.assertEqual(entry["page"], 5)
        self.assertAlmostEqual(entry["recall"], 1.0)
        self.assertEqual(entry["verdict"], "pass")

    def test_excluded_pages_not_counted(self):
        """低置信 / refused / 非正文页型 / 缺 page_type 一律不参与。"""
        text = _cjk(30)
        _write_page(self.gold, "b", 1, text)                       # 参与
        _write_page(self.gold, "b", 2, text, confidence="medium")  # 低置信
        _write_page(self.gold, "b", 3, text, refused=True)         # 拒答
        _write_page(self.gold, "b", 4, text, page_type="toc")      # 非正文
        _write_page(self.gold, "b", 5, text, page_type=None)       # 字段缺失
        _write_page(self.gold, "b", 6, text, page_type="cover")    # 非正文
        _write_run(self.run, [(1, "text", text)])
        rep = grade("b", self.run, gold_root=self.gold)
        self.assertEqual(rep["pages_graded"], 1)
        self.assertEqual([r["page"] for r in rep["results"]], [1])
        self.assertEqual(rep["summary"]["total"], 1)

    def test_short_gold_excluded(self):
        """norm 后 <5 字的页不参与；恰好 5 字的页参与。"""
        _write_page(self.gold, "b", 1, "一二三四")      # 4 字
        _write_page(self.gold, "b", 2, "一二三四五")    # 5 字
        _write_run(self.run, [(2, "text", "一二三四五")])
        rep = grade("b", self.run, gold_root=self.gold)
        self.assertEqual(rep["pages_graded"], 1)
        self.assertEqual([r["page"] for r in rep["results"]], [2])
        self.assertAlmostEqual(rep["recall_median"], 1.0)

    def test_corrupt_gold_page_unknown_not_raise(self):
        good = _cjk(30)
        _write_page(self.gold, "b", 1, good)
        pages_dir = self.gold / "b" / "gold" / "v1" / "pages"
        (pages_dir / "p002.json").write_text("{ 这不是 JSON", encoding="utf-8")
        _write_run(self.run, [(1, "text", good)])
        rep = grade("b", self.run, gold_root=self.gold)  # 不抛异常
        self.assertNotIn("error", rep)
        self.assertEqual(rep["pages_graded"], 1)
        unknown = [r for r in rep["results"] if r["verdict"] == "unknown"]
        self.assertEqual(len(unknown), 1)
        self.assertEqual(unknown[0]["page"], 2)
        self.assertIsNotNone(unknown[0]["reason"])
        # unknown 不进统计
        self.assertEqual(rep["summary"]["unknown"], 0)
        self.assertEqual(rep["summary"]["total"], 1)
        self.assertAlmostEqual(rep["recall_median"], 1.0)

    def test_window_only_pm1(self):
        """窗口取 P±1：P-1 页的内容算召回，P-2 页的不算。"""
        text = _cjk(60)
        _write_page(self.gold, "b", 5, text)

        run_prev = Path(self._tmp.name) / "run_prev"
        _write_run(run_prev, [(4, "text", text)])       # P-1 → 算
        rep_prev = grade("b", run_prev, gold_root=self.gold)
        self.assertAlmostEqual(rep_prev["results"][0]["recall"], 1.0)

        run_p2 = Path(self._tmp.name) / "run_p2"
        _write_run(run_p2, [(3, "text", text)])         # P-2 → 不算
        rep_p2 = grade("b", run_p2, gold_root=self.gold)
        entry = rep_p2["results"][0]
        self.assertAlmostEqual(entry["recall"], 0.0)
        self.assertEqual(entry["verdict"], "fail")

    def test_txt_split_marker_removed(self):
        gold = "abcdefghij"
        _write_page(self.gold, "b", 1, gold)
        _write_run(self.run, [(1, "text", "abcde<|txt_split|>fghij")])
        rep = grade("b", self.run, gold_root=self.gold)
        self.assertAlmostEqual(rep["results"][0]["recall"], 1.0)

    def test_missing_run_returns_error(self):
        _write_page(self.gold, "b", 1, _cjk(30))
        rep = grade("b", self.run, gold_root=self.gold)
        self.assertEqual(rep["kind"], "text_recall")
        self.assertIn("error", rep)

    def test_missing_gold_returns_error(self):
        _write_run(self.run, [(1, "text", _cjk(30))])
        rep = grade("b", self.run, gold_root=self.gold)
        self.assertEqual(rep["kind"], "text_recall")
        self.assertIn("error", rep)

    def test_no_participating_pages(self):
        _write_page(self.gold, "b", 1, _cjk(30), confidence="low")
        _write_run(self.run, [(1, "text", _cjk(30))])
        rep = grade("b", self.run, gold_root=self.gold)
        self.assertNotIn("error", rep)
        self.assertEqual(rep["pages_graded"], 0)
        self.assertIsNone(rep["recall_median"])
        self.assertIsNone(rep["recall_mean"])
        self.assertIsNone(rep["recall_p10"])
        self.assertIsNone(rep["extra_median"])
        self.assertEqual(rep["worst"], [])


class TestSmoke(unittest.TestCase):
    def test_baci_smoke(self):
        pages_dir = GOLD_ROOT / "baci" / "gold" / "v1" / "pages"
        run_dir = REPO_ROOT / "_regress" / "night-batch" / "baci"
        if not pages_dir.is_dir() or not (run_dir / "popo_blocks.json").is_file():
            self.skipTest("缺少 _regress 样本")
        rep = grade("baci", run_dir)
        self.assertNotIn("error", rep)
        self.assertGreater(rep["pages_graded"], 0)


if __name__ == "__main__":
    unittest.main()
