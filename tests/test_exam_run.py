"""exam 全套体检回归：epub_residue / run_all / compare。

全部使用 tempfile 手造的最小数据，不依赖 `_regress/`；
末尾有一个"baci 真实数据存在才跑"的冒烟（同一目录跑两次 -> NO_CHANGE），
不存在则 skip。

运行：PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe tests/test_exam_run.py
"""

import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from exam import prop_checks as pc  # noqa: E402
from exam.common import REPO_ROOT  # noqa: E402
from exam.compare import compare  # noqa: E402
from exam.run_all import run_all  # noqa: E402


# ---------------------------------------------------------------- 手造工具

def _write_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False)


def _write_text(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def _xhtml(body):
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<html xmlns="http://www.w3.org/1999/xhtml">'
        "<head><title>t</title></head><body>%s</body></html>" % body
    )


def _make_epub(run_dir, files, name="book.epub"):
    """在 run_dir/epub 下手造一个 zip；files = {zip 内文件名: 文本}。"""
    epub_dir = Path(run_dir) / "epub"
    epub_dir.mkdir(parents=True, exist_ok=True)
    path = epub_dir / name
    with zipfile.ZipFile(path, "w") as archive:
        for member, content in files.items():
            archive.writestr(member, content)
    return path


# ---------------------------------------------------------------- A. epub_residue

class TestEpubResidue(unittest.TestCase):
    def _check(self, files, name="book.epub"):
        with tempfile.TemporaryDirectory() as tmp:
            _make_epub(tmp, files, name=name)
            return pc.check_epub_residue(tmp)

    def test_footnote_superscript_residue(self):
        """真实病例：baci 的 $^{①}$ 残留在最终成品里。"""
        out = self._check({"EPUB/chapter_009.xhtml": _xhtml("……会辑要 $^{①}$")})
        self.assertEqual(len(out), 1)
        finding = out[0]
        self.assertEqual(finding["check"], "epub_residue")
        self.assertEqual(finding["kind"], "footnote_superscript_residue")
        self.assertEqual(finding["file"], "EPUB/chapter_009.xhtml")
        self.assertEqual(finding["epub"], "book.epub")
        self.assertIsNone(finding["page"])
        self.assertIsNone(finding["block_id"])
        self.assertIn("会辑要", finding["snippet"])
        self.assertTrue(finding["reason"])

    def test_bare_superscript_residue(self):
        """真实病例：defend 的 of power.^{26} 裸上标。"""
        out = self._check(
            {"EPUB/front_04.xhtml": _xhtml('of power.^{26}"Society')})
        self.assertEqual([f["kind"] for f in out],
                         ["footnote_superscript_residue"])

    def test_inline_math(self):
        out = self._check({"EPUB/ch1.xhtml": _xhtml("公式 $E=mc^2$ 成立")})
        self.assertEqual([f["kind"] for f in out], ["inline_math"])

    def test_escaped_dollar(self):
        """真实病例：born 的 around \\$3。"""
        out = self._check(
            {"EPUB/chapter_017.xhtml": _xhtml("around \\$3. A regular CD")})
        self.assertEqual([f["kind"] for f in out], ["escaped_dollar"])

    def test_latex_and_markdown(self):
        out = self._check({"EPUB/ch1.xhtml": _xhtml(
            "温度 39\\circ C 与 **重点内容** 都在")})
        self.assertEqual([f["kind"] for f in out], ["latex_or_markdown"] * 2)

    def test_mathml_annotation_source_is_not_residue(self):
        math = (
            '<math xmlns="http://www.w3.org/1998/Math/MathML">'
            '<mrow><mi>x</mi><mo>×</mo><mn>2</mn></mrow>'
            '<annotation encoding="application/x-tex">120 \\times 2</annotation>'
            '</math>')
        out = self._check({"EPUB/ch1.xhtml": _xhtml("<p>公式 {}</p>".format(math))})
        self.assertEqual(out, [])

    def test_real_latex_outside_annotation_still_reported(self):
        math = (
            '<math><mrow><mi>x</mi></mrow>'
            '<annotation encoding="application/x-tex">x \\times 2</annotation>'
            '</math>')
        out = self._check({"EPUB/ch1.xhtml": _xhtml(
            "<p>{} 和裸命令 \\cdot</p>".format(math))})
        self.assertEqual([f["kind"] for f in out], ["latex_or_markdown"])
        self.assertIn("裸命令", out[0]["snippet"])

    def test_unclosed_annotation_does_not_hide_visible_latex(self):
        raw = (
            '<math><annotation>\\times</math><p>可见正文 \\cdot</p>'
            '<math><annotation>\\frac</annotation></math>')
        text = pc._epub_plain_text(raw)
        self.assertIn("可见正文", text)
        self.assertIn("\\cdot", text)
        self.assertEqual([kind for kind, _snippet in pc._epub_text_hits(text)],
                         ["latex_or_markdown"])

    def test_nav_xhtml_skipped(self):
        """导航文件里的上标属于目录文本，不扫。"""
        out = self._check({
            "EPUB/nav.xhtml": _xhtml("$^{①}$ 目录"),
            "EPUB/ch1.xhtml": _xhtml("干净正文，没有标记。"),
        })
        self.assertEqual(out, [])

    def test_nested_nav_xhtml_skipped(self):
        out = self._check({"OEBPS/nav.xhtml": _xhtml("$^{①}$ 目录")})
        self.assertEqual(out, [])

    def test_currency_odd_dollars_not_reported(self):
        """$ 总数为奇数：视为货币，不报。"""
        out = self._check({"EPUB/ch1.xhtml": _xhtml("价格 $3 到 $5 共 $8 元")})
        self.assertEqual(out, [])

    def test_tags_and_entities_unescaped(self):
        """先去标签再用 html.unescape；&#36; 还原成 $ 后仍是行内数学。"""
        out = self._check(
            {"EPUB/ch1.xhtml": _xhtml("<p>价格 &#36;x&#36;</p>")})
        self.assertEqual([f["kind"] for f in out], ["inline_math"])

    def test_inline_math_after_footnote_removed(self):
        """先抹掉第 1 类（脚注上标）再找行内数学。"""
        out = self._check({"EPUB/ch1.xhtml": _xhtml("$^{①}$ 与 $x$")})
        self.assertEqual([f["kind"] for f in out],
                         ["footnote_superscript_residue", "inline_math"])

    def test_snippet_newlines_compressed(self):
        out = self._check(
            {"EPUB/ch1.xhtml": _xhtml("第一行\n$^{①}$\n第二行")})
        self.assertEqual(len(out), 1)
        self.assertNotIn("\n", out[0]["snippet"])

    def test_max_five_per_kind_per_file(self):
        body = " ".join("$^{①}$" for _ in range(9))
        out = self._check({"EPUB/ch1.xhtml": _xhtml(body)})
        self.assertEqual(len(out), 5)
        self.assertTrue(all(f["kind"] == "footnote_superscript_residue"
                            for f in out))

    def test_max_five_per_file_not_global(self):
        body = " ".join("$^{①}$" for _ in range(9))
        out = self._check({
            "EPUB/ch1.xhtml": _xhtml(body),
            "EPUB/ch2.xhtml": _xhtml(body),
        })
        self.assertEqual(len(out), 10)

    def test_no_epub_dir_returns_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(pc.check_epub_residue(tmp), [])

    def test_empty_epub_dir_returns_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "epub").mkdir()
            self.assertEqual(pc.check_epub_residue(tmp), [])

    def test_corrupt_zip_skipped_without_exception(self):
        with tempfile.TemporaryDirectory() as tmp:
            epub_dir = Path(tmp) / "epub"
            epub_dir.mkdir()
            (epub_dir / "bad.epub").write_bytes(b"this is not a zip file")
            self.assertEqual(pc.check_epub_residue(tmp), [])

    def test_corrupt_zip_does_not_hide_good_zip(self):
        with tempfile.TemporaryDirectory() as tmp:
            epub_dir = Path(tmp) / "epub"
            epub_dir.mkdir()
            (epub_dir / "bad.epub").write_bytes(b"broken")
            _make_epub(tmp, {"EPUB/ch1.xhtml": _xhtml("$x$")}, name="good.epub")
            out = pc.check_epub_residue(tmp)
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["epub"], "good.epub")

    def test_run_checks_integration(self):
        """run_checks 的 counts 里新增 epub_residue，且排序不因 page=None 崩。"""
        with tempfile.TemporaryDirectory() as tmp:
            _write_json(Path(tmp) / "popo_blocks.json", [])
            _make_epub(tmp, {"EPUB/ch1.xhtml": _xhtml("会辑要 $^{①}$")})
            report = pc.run_checks(tmp)
        self.assertEqual(report["counts"]["epub_residue"], 1)
        self.assertEqual(report["total"], 1)
        self.assertEqual(len(report["findings"]), 1)
        self.assertEqual(report["findings"][0]["check"], "epub_residue")


# ---------------------------------------------------------------- B. run_all

BODY_TEXT = "正文内容甲乙丙丁戊己庚辛壬癸子丑寅卯辰巳午未申酉戌亥"


def _make_mini_gold(tmp, book="baci", title="第一章 测试", scan_page=1):
    gold_root = Path(tmp) / "gold"
    v1 = gold_root / book / "gold" / "v1"
    _write_json(v1 / "toc.json", {
        "book": book,
        "entries": [{"text": title, "level": 1, "scan_page": scan_page}],
    })
    _write_json(v1 / "pages" / ("p%03d.json" % scan_page), {
        "scan_page": scan_page,
        "printed_page": str(scan_page),
        "page_type": "body",
        "blocks": [
            {"type": "heading", "text": title, "level": 1, "id": 1},
            {"type": "text", "text": BODY_TEXT, "id": 2},
        ],
        "refused": False,
        "confidence": "high",
    })
    return gold_root


def _make_mini_run(tmp, title="第一章 测试", page=1):
    run = Path(tmp) / "run"
    run.mkdir(parents=True, exist_ok=True)
    _write_json(run / "popo_blocks.json", [
        {"type": "title", "content": title, "page": page, "level": 1, "id": 1},
        {"type": "text", "content": BODY_TEXT, "page": page, "level": 0, "id": 2},
    ])
    return run


HEADLINE_KEYS = {
    "toc_pass", "toc_fail", "toc_unknown", "toc_error", "toc_pass_rate",
    "nav_rate", "prop_counts", "recall_median", "recall_p10",
    "pages_recall_lt_0.8", "pages_extra_gt_0.35", "readability_pass",
}


class TestRunAll(unittest.TestCase):
    def test_headline_fields_complete(self):
        with tempfile.TemporaryDirectory() as tmp:
            gold_root = _make_mini_gold(tmp)
            run = _make_mini_run(tmp)
            report = run_all("baci", run, gold_root=gold_root)
        self.assertEqual(report["kind"], "exam_run")
        self.assertEqual(report["book"], "baci")
        self.assertEqual(report["run"], str(run))
        self.assertEqual(set(report["headline"]), HEADLINE_KEYS)

        headline = report["headline"]
        self.assertEqual(
            (headline["toc_pass"], headline["toc_fail"],
             headline["toc_unknown"], headline["toc_error"]),
            (1, 0, 0, 0))
        self.assertEqual(headline["toc_pass_rate"], 1.0)
        self.assertIsNone(headline["nav_rate"])  # 没有 epub
        self.assertEqual(headline["prop_counts"], {
            "marker_leak": 0, "cross_page_dup": 0,
            "header_leak": 0, "epub_residue": 0,
        })
        self.assertAlmostEqual(headline["recall_median"], 1.0)
        self.assertAlmostEqual(headline["recall_p10"], 1.0)
        self.assertEqual(headline["pages_recall_lt_0.8"], 0)
        self.assertEqual(headline["pages_extra_gt_0.35"], 0)

        self.assertEqual(report["toc"]["summary"]["pass"], 1)
        self.assertEqual(report["prop"]["total"], 0)
        self.assertEqual(report["recall"]["summary"]["pass"], 1)

    def test_missing_run_dir_does_not_crash(self):
        """run_dir 不存在：toc 每题 error、prop/recall 记 error，整体不崩。"""
        with tempfile.TemporaryDirectory() as tmp:
            gold_root = _make_mini_gold(tmp)
            report = run_all("baci", Path(tmp) / "nope", gold_root=gold_root)
        self.assertEqual(report["kind"], "exam_run")
        self.assertEqual(report["toc"]["summary"]["error"], 1)
        self.assertEqual(report["headline"]["toc_error"], 1)
        self.assertIsNone(report["headline"]["prop_counts"])
        self.assertIsNone(report["headline"]["recall_median"])

    def test_missing_gold_marks_toc_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = _make_mini_run(tmp)
            report = run_all("nosuchbook", run,
                             gold_root=Path(tmp) / "gold")
        self.assertIn("error", report["toc"])
        self.assertIsNone(report["headline"]["toc_pass"])

    def test_epub_residue_counted_in_headline(self):
        with tempfile.TemporaryDirectory() as tmp:
            gold_root = _make_mini_gold(tmp)
            run = _make_mini_run(tmp)
            _make_epub(run, {"EPUB/ch1.xhtml": _xhtml("会辑要 $^{①}$")})
            report = run_all("baci", run, gold_root=gold_root)
        self.assertEqual(report["headline"]["prop_counts"]["epub_residue"], 1)


# ---------------------------------------------------------------- C. compare

def _toc_result(qid, verdict, text=None, page=1):
    return {
        "id": qid,
        "book": "baci",
        "kind": "heading_on_page",
        "verdict": verdict,
        "text": text if text is not None else qid,
        "expect_page": page,
        "evidence": {},
    }


def _toc_part(results):
    counts = {"pass": 0, "fail": 0, "unknown": 0, "error": 0}
    for item in results:
        counts[item["verdict"]] += 1
    decided = counts["pass"] + counts["fail"]
    summary = dict(counts)
    summary["total"] = len(results)
    return {
        "kind": "toc_exam",
        "summary": summary,
        "pass_rate": round(counts["pass"] / decided, 4) if decided else None,
        "nav_rate": None,
        "results": results,
    }


def _finding(check="marker_leak", page=1, block_id=1, snippet="嫌疑片段",
             kind=None, file=None):
    out = {
        "check": check,
        "page": page,
        "block_id": block_id,
        "snippet": snippet,
        "reason": "测试",
    }
    if kind is not None:
        out["kind"] = kind
    if file is not None:
        out["file"] = file
    return out


def _prop_part(findings):
    counts = {}
    for finding in findings:
        counts[finding["check"]] = counts.get(finding["check"], 0) + 1
    for name in ("marker_leak", "cross_page_dup", "header_leak", "epub_residue"):
        counts.setdefault(name, 0)
    return {
        "kind": "prop_checks",
        "counts": counts,
        "total": len(findings),
        "findings": findings,
    }


def _recall_result(page, recall, verdict="pass"):
    return {
        "page": page,
        "recall": recall,
        "extra": 0.0,
        "gold_len": 10,
        "verdict": verdict,
    }


def _recall_part(results, median=1.0, p10=1.0):
    summary = {"pass": 0, "fail": 0, "unknown": 0, "error": 0, "total": len(results)}
    for item in results:
        summary[item["verdict"]] += 1
    return {
        "kind": "text_recall",
        "book": "baci",
        "pages_graded": len(results),
        "summary": summary,
        "recall_median": median,
        "recall_mean": median,
        "recall_p10": p10,
        "extra_median": 0.0,
        "pages_recall_lt_0.8": 0,
        "pages_extra_gt_0.35": 0,
        "worst": [],
        "results": results,
    }


def _run_report(toc=None, prop=None, recall=None):
    return {
        "kind": "exam_run",
        "book": "baci",
        "run": "run",
        "headline": {},
        "toc": toc,
        "prop": prop,
        "recall": recall,
    }


def _report(toc_results=None, findings=None, recall_results=None,
            median=1.0, p10=1.0):
    return _run_report(
        toc=_toc_part(toc_results or []),
        prop=_prop_part(findings or []),
        recall=_recall_part(recall_results or [_recall_result(1, 1.0)],
                            median=median, p10=p10),
    )


class TestCompareToc(unittest.TestCase):
    def test_fixed_is_improved(self):
        before = _report(toc_results=[_toc_result("q1", "fail")])
        after = _report(toc_results=[_toc_result("q1", "pass")])
        out = compare(before, after)
        self.assertEqual(out["toc_fixed"], ["q1"])
        self.assertEqual(out["toc_broken"], [])
        self.assertEqual(out["verdict"], "IMPROVED")

    def test_broken_is_regression(self):
        before = _report(toc_results=[_toc_result("q1", "pass")])
        after = _report(toc_results=[_toc_result("q1", "fail")])
        out = compare(before, after)
        self.assertEqual(out["toc_broken"], ["q1"])
        self.assertEqual(out["verdict"], "REGRESSION")
        self.assertTrue(out["reasons"])

    def test_after_unknown_counts_as_broken(self):
        before = _report(toc_results=[_toc_result("q1", "pass")])
        after = _report(toc_results=[_toc_result("q1", "unknown")])
        out = compare(before, after)
        self.assertEqual(out["toc_broken"], ["q1"])
        self.assertEqual(out["verdict"], "REGRESSION")

    def test_after_error_counts_as_broken(self):
        before = _report(toc_results=[_toc_result("q1", "pass")])
        after = _report(toc_results=[_toc_result("q1", "error")])
        out = compare(before, after)
        self.assertEqual(out["toc_broken"], ["q1"])
        self.assertEqual(out["verdict"], "REGRESSION")

    def test_still_fail_and_missing(self):
        """still_fail 只算仍错；missing 单独列出，不算 broken 也不算 fixed。"""
        before = _report(toc_results=[
            _toc_result("q1", "fail"),
            _toc_result("q2", "fail"),
        ])
        after = _report(toc_results=[_toc_result("q1", "fail")])
        out = compare(before, after)
        self.assertEqual(out["toc_still_fail"], ["q1"])
        self.assertEqual(out["toc_missing"], ["q2"])
        self.assertEqual(out["toc_broken"], [])
        self.assertEqual(out["toc_fixed"], [])
        self.assertEqual(out["verdict"], "NO_CHANGE")

    def test_fixed_one_broken_one_is_regression(self):
        before = _report(toc_results=[
            _toc_result("q1", "fail"),
            _toc_result("q2", "pass"),
        ])
        after = _report(toc_results=[
            _toc_result("q1", "pass"),
            _toc_result("q2", "fail"),
        ])
        out = compare(before, after)
        self.assertEqual(out["toc_fixed"], ["q1"])
        self.assertEqual(out["toc_broken"], ["q2"])
        self.assertEqual(out["verdict"], "REGRESSION")


class TestCompareProp(unittest.TestCase):
    def test_prop_resolved_only_is_improved(self):
        old = _finding(snippet="旧的嫌疑")
        before = _report(findings=[old])
        after = _report(findings=[])
        out = compare(before, after)
        self.assertEqual(out["prop_resolved"], [old])
        self.assertEqual(out["prop_new"], [])
        self.assertEqual(out["verdict"], "IMPROVED")

    def test_prop_new_is_regression(self):
        new = _finding(check="epub_residue", kind="inline_math", page=None,
                       block_id=None, file="EPUB/ch1.xhtml", snippet="新嫌疑")
        before = _report(findings=[])
        after = _report(findings=[new])
        out = compare(before, after)
        self.assertEqual(out["prop_new"], [new])
        self.assertEqual(out["verdict"], "REGRESSION")

    def test_same_finding_not_new(self):
        before = _report(findings=[_finding(snippet="同样的嫌疑")])
        after = _report(findings=[_finding(snippet="同样的嫌疑")])
        out = compare(before, after)
        self.assertEqual(out["prop_new"], [])
        self.assertEqual(out["prop_resolved"], [])
        self.assertEqual(out["verdict"], "NO_CHANGE")

    def test_finding_key_uses_first_40_snippet_chars(self):
        """snippet 只取前 40 字，尾部不同视为同一条。"""
        f1 = _finding(snippet="x" * 40 + "甲")
        f2 = _finding(snippet="x" * 40 + "乙")
        out = compare(_report(findings=[f1]), _report(findings=[f2]))
        self.assertEqual(out["prop_new"], [])
        self.assertEqual(out["prop_resolved"], [])
        self.assertEqual(out["verdict"], "NO_CHANGE")

    def test_finding_key_includes_kind_and_file(self):
        f1 = _finding(check="epub_residue", kind="inline_math", page=None,
                      block_id=None, file="EPUB/ch1.xhtml")
        f2 = _finding(check="epub_residue", kind="escaped_dollar", page=None,
                      block_id=None, file="EPUB/ch2.xhtml")
        out = compare(_report(findings=[f1]), _report(findings=[f2]))
        self.assertEqual(out["prop_new"], [f2])
        self.assertEqual(out["prop_resolved"], [f1])

    def test_multiset_diff_counts_duplicates(self):
        finding = _finding(snippet="重复嫌疑")
        out = compare(_report(findings=[finding]),
                      _report(findings=[finding, finding]))
        self.assertEqual(len(out["prop_new"]), 1)
        self.assertEqual(out["prop_resolved"], [])

    def test_file_rename_is_moved_not_new(self):
        """同一嫌疑仅渲染文件重编号（chapter_009→010）→ moved，不算新增/消除。"""
        old = _finding(check="epub_residue", kind="footnote_superscript_residue",
                       page=None, block_id=None, file="EPUB/chapter_009.xhtml",
                       snippet="两条腿走出去 辑要 $^{①}$")
        new = dict(old)
        new["file"] = "EPUB/chapter_010.xhtml"
        out = compare(_report(findings=[old]), _report(findings=[new]))
        self.assertEqual(out["prop_new"], [])
        self.assertEqual(out["prop_resolved"], [])
        self.assertEqual(len(out["prop_moved"]), 1)
        self.assertEqual(out["prop_moved"][0]["from_file"], "EPUB/chapter_009.xhtml")
        self.assertEqual(out["prop_moved"][0]["to_file"], "EPUB/chapter_010.xhtml")
        self.assertEqual(out["verdict"], "NO_CHANGE")
        self.assertEqual(out["reasons"], [])

    def test_file_rename_with_toc_fix_is_improved(self):
        old = _finding(check="epub_residue", kind="footnote_superscript_residue",
                       page=None, block_id=None, file="EPUB/chapter_009.xhtml")
        new = dict(old)
        new["file"] = "EPUB/chapter_010.xhtml"
        out = compare(
            _report(toc_results=[_toc_result("q1", "fail")], findings=[old]),
            _report(toc_results=[_toc_result("q1", "pass")], findings=[new]))
        self.assertEqual(out["toc_fixed"], ["q1"])
        self.assertEqual(out["prop_new"], [])
        self.assertEqual(len(out["prop_moved"]), 1)
        self.assertEqual(out["verdict"], "IMPROVED")
        self.assertEqual(out["reasons"], [])

    def test_file_rename_does_not_hide_extra_duplicate(self):
        """内容相同但 after 多一份（另起文件）→ 多出的仍是新增，不能被 moved 吞掉。"""
        old = _finding(check="epub_residue", kind="x", page=None, block_id=None,
                       file="EPUB/a.xhtml", snippet="同一句嫌疑")
        same = dict(old)
        extra = dict(old)
        extra["file"] = "EPUB/b.xhtml"
        out = compare(_report(findings=[old]),
                      _report(findings=[same, extra]))
        self.assertEqual(len(out["prop_new"]), 1)
        self.assertEqual(out["prop_new"][0]["file"], "EPUB/b.xhtml")
        self.assertEqual(out["prop_moved"], [])
        self.assertEqual(out["verdict"], "REGRESSION")

    def test_multiple_moves(self):
        a = _finding(check="epub_residue", kind="k1", page=None, block_id=None,
                     file="EPUB/a9.xhtml", snippet="甲")
        b = _finding(check="epub_residue", kind="k2", page=None, block_id=None,
                     file="EPUB/b9.xhtml", snippet="乙")
        a2 = dict(a, file="EPUB/a10.xhtml")
        b2 = dict(b, file="EPUB/b10.xhtml")
        out = compare(_report(findings=[a, b]), _report(findings=[a2, b2]))
        self.assertEqual(len(out["prop_moved"]), 2)
        self.assertEqual(out["prop_new"], [])
        self.assertEqual(out["prop_resolved"], [])
        self.assertEqual(out["verdict"], "NO_CHANGE")


class TestCompareRecall(unittest.TestCase):
    def test_median_drop_over_threshold_is_regression(self):
        before = _report(median=0.90, p10=0.80)
        after = _report(median=0.87, p10=0.80)
        out = compare(before, after)
        self.assertAlmostEqual(out["recall_delta"]["median"], -0.03)
        self.assertAlmostEqual(out["recall_delta"]["p10"], 0.0)
        self.assertEqual(out["verdict"], "REGRESSION")

    def test_small_median_drop_is_no_change(self):
        before = _report(median=0.90, p10=0.80)
        after = _report(median=0.89, p10=0.80)
        out = compare(before, after)
        self.assertAlmostEqual(out["recall_delta"]["median"], -0.01)
        self.assertEqual(out["verdict"], "NO_CHANGE")

    def test_page_recall_regression(self):
        before = _report(
            median=0.90, p10=0.80,
            recall_results=[
                _recall_result(3, 0.90),
                _recall_result(4, 0.90),
                _recall_result(5, None, verdict="unknown"),
            ])
        after = _report(
            median=0.90, p10=0.80,
            recall_results=[
                _recall_result(3, 0.80),
                _recall_result(4, 0.87),
                _recall_result(5, 0.40),
            ])
        out = compare(before, after)
        self.assertEqual(out["recall_pages_regressed"], [3])
        self.assertEqual(out["verdict"], "REGRESSION")

    def test_delta_none_when_p10_missing(self):
        before = _report(median=0.90, p10=None)
        after = _report(median=0.90, p10=0.90)
        out = compare(before, after)
        self.assertIsNone(out["recall_delta"])
        self.assertEqual(out["verdict"], "NO_CHANGE")

    def test_recall_improved_no_change(self):
        before = _report(median=0.80, p10=0.70)
        after = _report(median=0.90, p10=0.80)
        out = compare(before, after)
        self.assertAlmostEqual(out["recall_delta"]["median"], 0.10)
        self.assertEqual(out["verdict"], "NO_CHANGE")


class TestCompareVerdict(unittest.TestCase):
    def test_identical_reports_no_change(self):
        report = _report(
            toc_results=[_toc_result("q1", "pass")],
            findings=[_finding()],
        )
        out = compare(report, report)
        self.assertEqual(out["verdict"], "NO_CHANGE")
        self.assertEqual(out["reasons"], [])
        self.assertEqual(out["recall_delta"], {"median": 0.0, "p10": 0.0})

    def test_missing_parts_is_regression(self):
        before = {"kind": "exam_run", "book": "baci", "run": "run"}
        after = _report(toc_results=[_toc_result("q1", "pass")])
        out = compare(before, after)
        self.assertEqual(out["verdict"], "REGRESSION")
        self.assertTrue(out["reasons"])
        self.assertEqual(out["toc_fixed"], [])
        self.assertEqual(out["prop_new"], [])
        self.assertIsNone(out["recall_delta"])

    def test_errored_part_is_regression(self):
        before = _run_report(
            toc={"kind": "toc_exam", "error": "坏掉了"},
            prop=_prop_part([]),
            recall=_recall_part([_recall_result(1, 1.0)]),
        )
        after = _report(toc_results=[_toc_result("q1", "pass")])
        out = compare(before, after)
        self.assertEqual(out["verdict"], "REGRESSION")
        self.assertTrue(any("toc" in reason for reason in out["reasons"]))


# ---------------------------------------------------------------- 冒烟

class TestSmokeBaci(unittest.TestCase):
    def test_same_run_compare_no_change(self):
        run = REPO_ROOT / "_regress" / "night-batch" / "baci"
        gold_toc = (REPO_ROOT / "_regress" / "gold" / "baci"
                    / "gold" / "v1" / "toc.json")
        if not ((run / "popo_blocks.json").is_file() and gold_toc.is_file()):
            self.skipTest("缺少 baci 真实数据（_regress），跳过冒烟")
        first = run_all("baci", run)
        second = run_all("baci", run)
        result = compare(first, second)
        self.assertEqual(result["verdict"], "NO_CHANGE")
        self.assertEqual(result["toc_fixed"], [])
        self.assertEqual(result["toc_broken"], [])
        self.assertEqual(result["prop_new"], [])
        self.assertEqual(result["prop_resolved"], [])


if __name__ == "__main__":
    unittest.main()
