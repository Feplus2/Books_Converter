"""exam.run_all —— 一本书 + 一个管线输出目录的全套体检（出题/判卷/体检/召回）。

把四步合成一份报告：build_questions 出题 -> toc_exam 判目录题 ->
prop_checks 无金标体检 -> text_recall 文字召回。任何一步抛异常都只把该部分
记为 {"error": ...}，其余照跑（体检报告宁可缺一块，也不能整体崩掉）。

用法：
    python -m exam.run_all --book baci --run _regress/night-batch/baci \
        --out report.json

也可 import：run_all(book, run_dir, gold_root=GOLD_ROOT) -> dict。
"""

import argparse
import json
import sys
from pathlib import Path

from exam.build_questions import build_book_questions
from exam.common import GOLD_ROOT
from exam.prop_checks import run_checks
from exam.readability_prop import run_prop as run_readability_prop
from exam.text_recall import grade as grade_recall
from exam.toc_exam import grade as grade_toc


def _error_part(kind, message):
    return {"kind": kind, "error": str(message)}


def _pick(part, key):
    """报告部分可用（dict 且无 error）时取字段，否则 None。"""
    if not isinstance(part, dict) or part.get("error"):
        return None
    return part.get(key)


def _build_headline(toc_report, prop_report, recall_report, readability_report=None):
    """从四份报告提取一页纸摘要；对应部分出错则该键为 None。"""
    summary = _pick(toc_report, "summary")
    if not isinstance(summary, dict):
        summary = {}

    def toc_count(verdict):
        value = summary.get(verdict)
        return value if isinstance(value, int) else None

    return {
        "toc_pass": toc_count("pass"),
        "toc_fail": toc_count("fail"),
        "toc_unknown": toc_count("unknown"),
        "toc_error": toc_count("error"),
        "toc_pass_rate": _pick(toc_report, "pass_rate"),
        "nav_rate": _pick(toc_report, "nav_rate"),
        "prop_counts": _pick(prop_report, "counts"),
        "recall_median": _pick(recall_report, "recall_median"),
        "recall_p10": _pick(recall_report, "recall_p10"),
        "pages_recall_lt_0.8": _pick(recall_report, "pages_recall_lt_0.8"),
        "pages_extra_gt_0.35": _pick(recall_report, "pages_extra_gt_0.35"),
        "readability_pass": _pick(readability_report, "pass"),
    }


def run_all(book, run_dir, gold_root=GOLD_ROOT, readability_prop=None):
    """对一本书 + 一个管线输出目录做全套体检，返回合并报告 dict。"""
    # 1. 出题 + 目录判卷（出题出错时 toc 部分记 error，不拿空卷当 0 分）
    try:
        questions, stats = build_book_questions(book, gold_root=gold_root)
    except Exception as exc:
        questions = None
        toc_report = _error_part("toc_exam", "出题失败：{}".format(exc))
    else:
        if stats.get("error"):
            toc_report = _error_part(
                "toc_exam", "出题失败：{}".format(stats["error"]))
        else:
            try:
                toc_report = grade_toc(questions, run_dir)
            except Exception as exc:
                toc_report = _error_part("toc_exam", exc)

    # 2. 无金标体检（run_checks 自己会把读不到 popo_blocks 记成 error）
    try:
        prop_report = run_checks(run_dir)
    except Exception as exc:
        prop_report = _error_part("prop_checks", exc)

    # 3. 文字召回（grade 自己会把坏数据记成 error）
    try:
        recall_report = grade_recall(book, run_dir, gold_root=gold_root)
    except Exception as exc:
        recall_report = _error_part("text_recall", exc)

    readability_report = None
    if readability_prop:
        try:
            readability_report = run_readability_prop(
                run_dir, prop=readability_prop)
        except Exception as exc:
            readability_report = _error_part("readability_prop", exc)

    return {
        "kind": "exam_run",
        "book": book,
        "run": str(run_dir),
        "headline": _build_headline(toc_report, prop_report, recall_report,
                                   readability_report),
        "toc": toc_report,
        "prop": prop_report,
        "recall": recall_report,
        "readability": readability_report,
    }


def _print_json(text):
    """Windows 控制台默认可能是 GBK，报告含中文，尽量切到 UTF-8。"""
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except (OSError, ValueError):
            pass
    print(text)


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="python -m exam.run_all",
        description="一本书 + 一个管线输出目录的全套体检合并报告",
    )
    parser.add_argument("--book", required=True, help="书键（如 baci）")
    parser.add_argument("--run", required=True,
                        help="管线输出目录（含 popo_blocks.json、epub/）")
    parser.add_argument("--out", help="报告输出 JSON 路径；缺省打印到 stdout")
    parser.add_argument("--gold-root", default=str(GOLD_ROOT),
                        help="金标根目录（默认 _regress/gold）")
    parser.add_argument("--readability-prop", default=None,
                        help="可读性 prop JSON 路径（可选；如 exam/props/izuno.json）")
    args = parser.parse_args(argv)

    report = run_all(args.book, args.run, gold_root=args.gold_root,
                     readability_prop=args.readability_prop)
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        out_path = Path(args.out)
        try:
            out_path.parent.mkdir(parents=True, exist_ok=True)
            with open(out_path, "w", encoding="utf-8", newline="\n") as f:
                f.write(text + "\n")
        except OSError as exc:
            print("写入 {} 失败：{}".format(out_path, exc), file=sys.stderr)
    else:
        _print_json(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
