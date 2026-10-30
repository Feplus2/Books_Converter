"""exam.compare —— 两次 run_all 报告的对比（fail-to-pass / pass-to-pass）。

输入是两份 exam.run_all 报告。输出哪些目录题从错变对、哪些原本对的题变坏、
嫌疑清单增减、召回变化，并给一个严格结论（失败方向 = 不放行）：
    REGRESSION  有题变坏 / 新增嫌疑 / 召回中位数明显下降 / 退步页 / 报告缺块
    IMPROVED    有题修好或嫌疑消除，且没有 REGRESSION 条件
    NO_CHANGE   其余

**嫌疑迁移（moved）容错**：嫌疑身份按 (check, kind, page, block_id, snippet40) 认定；
若某条嫌疑只是 **file 变了**（例如重渲染导致章节文件重编号 chapter_009→chapter_010），
它不是"新增"也不是"消除"，记入 prop_moved，不触发 REGRESSION、也不单独算 IMPROVED。

用法：
    python -m exam.compare --before a.json --after b.json [--out cmp.json]

也可 import：compare(before, after) -> dict。
"""

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

from exam.common import ERROR, FAIL, PASS, UNKNOWN, load_json

_FINDING_SNIPPET_KEY = 40   # finding 相等键里 snippet 只取前 40 字
_RECALL_MEDIAN_DROP = 0.02  # 召回中位数下降超过它就判回归
_RECALL_PAGE_DROP = 0.05    # 单页召回下降超过它就列入退步页
_EPS = 1e-9                 # 吸收浮点误差，阈值判断不因 1e-16 抖动误判


def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _part(report, name, required_list):
    """取报告的某一部分；缺失/出错/关键列表不是 list -> None。"""
    if not isinstance(report, dict):
        return None
    part = report.get(name)
    if not isinstance(part, dict) or part.get("error"):
        return None
    if not isinstance(part.get(required_list), list):
        return None
    return part


# ---------------------------------------------------------------- 目录题

def _toc_map(part):
    out = {}
    for item in part.get("results") or []:
        if isinstance(item, dict) and item.get("id") is not None:
            out.setdefault(item["id"], item)
    return out


def _compare_toc(before_part, after_part):
    """返回 (fixed, broken, still_fail, missing)，按 before 报告顺序。"""
    fixed, broken, still_fail, missing = [], [], [], []
    if before_part is None or after_part is None:
        return fixed, broken, still_fail, missing
    before = _toc_map(before_part)
    after = _toc_map(after_part)
    for qid, b in before.items():
        a = after.get(qid)
        if a is None:
            missing.append(qid)
            continue
        before_verdict = b.get("verdict")
        after_verdict = a.get("verdict")
        if before_verdict == FAIL and after_verdict == PASS:
            fixed.append(qid)
        elif before_verdict == PASS and after_verdict in (FAIL, ERROR, UNKNOWN):
            broken.append(qid)
        elif before_verdict == FAIL and after_verdict == FAIL:
            still_fail.append(qid)
    return fixed, broken, still_fail, missing


# ---------------------------------------------------------------- 嫌疑清单

def _snippet_key(finding):
    snippet = finding.get("snippet")
    if not isinstance(snippet, str):
        snippet = "" if snippet is None else str(snippet)
    return snippet[:_FINDING_SNIPPET_KEY]


def _finding_key(finding):
    """finding 的相等键（check, kind, page, block_id, file, snippet 前 40 字）。"""
    return (
        finding.get("check"),
        finding.get("kind"),
        finding.get("page"),
        finding.get("block_id"),
        finding.get("file"),
        _snippet_key(finding),
    )


def _content_key(finding):
    """嫌疑的内容身份：去掉 file（渲染产物名可随分章重编号变化）。"""
    return (
        finding.get("check"),
        finding.get("kind"),
        finding.get("page"),
        finding.get("block_id"),
        _snippet_key(finding),
    )


def _pair_moved(new, resolved):
    """把"内容身份相同、仅 file 不同"的新增/消除配对成 moved（不计新增/消除）。"""
    if not new or not resolved:
        return new, resolved, []
    pool = {}
    for finding in resolved:
        pool.setdefault(_content_key(finding), []).append(finding)
    consumed = set()
    new_left = []
    moved = []
    for finding in new:
        bucket = pool.get(_content_key(finding))
        if bucket:
            old = bucket.pop(0)
            consumed.add(id(old))
            moved.append({
                "finding": finding,
                "from_file": old.get("file"),
                "to_file": finding.get("file"),
            })
        else:
            new_left.append(finding)
    resolved_left = [f for f in resolved if id(f) not in consumed]
    return new_left, resolved_left, moved


def _compare_prop(before_part, after_part):
    """按相等键做多重集差；返回 (new, resolved, moved)。

    moved = 内容身份相同（check/kind/page/block_id/snippet）但 file 变了：
    典型场景是重渲染后章节文件重编号，同一嫌疑换了文件，不算新增也不算消除。
    """
    if before_part is None or after_part is None:
        return [], [], []
    before = [f for f in before_part.get("findings") or [] if isinstance(f, dict)]
    after = [f for f in after_part.get("findings") or [] if isinstance(f, dict)]

    remaining_before = Counter(_finding_key(f) for f in before)
    new = []
    for finding in after:
        key = _finding_key(finding)
        if remaining_before.get(key, 0) > 0:
            remaining_before[key] -= 1
        else:
            new.append(finding)

    remaining_after = Counter(_finding_key(f) for f in after)
    resolved = []
    for finding in before:
        key = _finding_key(finding)
        if remaining_after.get(key, 0) > 0:
            remaining_after[key] -= 1
        else:
            resolved.append(finding)
    new, resolved, moved = _pair_moved(new, resolved)
    return new, resolved, moved


# ---------------------------------------------------------------- 召回

def _page_recalls(part):
    """verdict 不是 unknown 的页 -> {page: recall}（recall 非数值的页不参与）。"""
    out = {}
    for item in part.get("results") or []:
        if not isinstance(item, dict):
            continue
        if item.get("verdict") == UNKNOWN:
            continue
        page = item.get("page")
        recall = item.get("recall")
        if isinstance(page, bool) or not isinstance(page, int):
            continue
        if not _is_number(recall):
            continue
        out[page] = recall
    return out


def _pages_regressed(before_part, after_part):
    """同一页 after 的 recall 比 before 低超过 0.05 -> 页号列表（升序）。"""
    before = _page_recalls(before_part)
    after = _page_recalls(after_part)
    pages = []
    for page in sorted(set(before) & set(after)):
        if before[page] - after[page] > _RECALL_PAGE_DROP + _EPS:
            pages.append(page)
    return pages


def _compare_recall(before_part, after_part):
    """返回 (recall_delta, pages_regressed, median_drop)。

    recall_delta = {"median": after-before, "p10": after-before}；任一为 None
    则整体记 None。median_drop 为原始差值（供阈值判断用），无法比较时 None。
    """
    if before_part is None or after_part is None:
        return None, [], None

    before_median = before_part.get("recall_median")
    after_median = after_part.get("recall_median")
    before_p10 = before_part.get("recall_p10")
    after_p10 = after_part.get("recall_p10")

    median_drop = None
    if _is_number(before_median) and _is_number(after_median):
        median_drop = before_median - after_median

    recall_delta = None
    if (median_drop is not None
            and _is_number(before_p10) and _is_number(after_p10)):
        recall_delta = {
            "median": round(after_median - before_median, 6),
            "p10": round(after_p10 - before_p10, 6),
        }
    return recall_delta, _pages_regressed(before_part, after_part), median_drop


# ---------------------------------------------------------------- 对比入口

def compare(before, after):
    """两份 exam.run_all 报告 -> 对比结果 dict（含 verdict 与中文 reasons）。"""
    before_toc = _part(before, "toc", "results")
    after_toc = _part(after, "toc", "results")
    before_prop = _part(before, "prop", "findings")
    after_prop = _part(after, "prop", "findings")
    before_recall = _part(before, "recall", "results")
    after_recall = _part(after, "recall", "results")

    toc_fixed, toc_broken, toc_still_fail, toc_missing = _compare_toc(
        before_toc, after_toc)
    prop_new, prop_resolved, prop_moved = _compare_prop(before_prop, after_prop)
    recall_delta, recall_pages_regressed, median_drop = _compare_recall(
        before_recall, after_recall)

    reasons = []
    regression = False

    missing_parts = []
    for side, toc_part, prop_part, recall_part in (
        ("before", before_toc, before_prop, before_recall),
        ("after", after_toc, after_prop, after_recall),
    ):
        if toc_part is None:
            missing_parts.append("{} 的目录（toc）".format(side))
        if prop_part is None:
            missing_parts.append("{} 的体检（prop）".format(side))
        if recall_part is None:
            missing_parts.append("{} 的召回（recall）".format(side))
    if missing_parts:
        regression = True
        reasons.append("报告缺关键部分或出错：{}，无法安全对比".format(
            "、".join(missing_parts)))

    if toc_broken:
        regression = True
        reasons.append("目录题变坏 {} 题（原本 pass，改动后非 pass）".format(
            len(toc_broken)))
    if prop_new:
        regression = True
        reasons.append("新增嫌疑 {} 条（after 有而 before 没有）".format(
            len(prop_new)))
    if median_drop is not None and median_drop > _RECALL_MEDIAN_DROP + _EPS:
        regression = True
        reasons.append("召回中位数下降 {:.4f}（超过 0.02）".format(median_drop))
    if recall_pages_regressed:
        regression = True
        reasons.append("{} 页召回归下降超过 0.05".format(
            len(recall_pages_regressed)))

    if regression:
        verdict = "REGRESSION"
    elif toc_fixed or prop_resolved:
        verdict = "IMPROVED"
    else:
        verdict = "NO_CHANGE"

    return {
        "kind": "compare",
        "toc_fixed": toc_fixed,
        "toc_broken": toc_broken,
        "toc_still_fail": toc_still_fail,
        "toc_missing": toc_missing,
        "prop_new": prop_new,
        "prop_resolved": prop_resolved,
        "prop_moved": prop_moved,
        "recall_delta": recall_delta,
        "recall_pages_regressed": recall_pages_regressed,
        "verdict": verdict,
        "reasons": reasons,
    }


# ---------------------------------------------------------------- 命令行摘要

def _toc_index(report):
    out = {}
    if not isinstance(report, dict):
        return out
    part = report.get("toc")
    if not isinstance(part, dict) or not isinstance(part.get("results"), list):
        return out
    for item in part["results"]:
        if isinstance(item, dict) and item.get("id") is not None:
            out.setdefault(item["id"], item)
    return out


def _toc_label(indexes, qid):
    """题 id -> "标题（第 N 页）"；找不到时退回题 id。"""
    for index in indexes:
        item = index.get(qid)
        if not isinstance(item, dict):
            continue
        text = item.get("text") or "（无标题）"
        page = item.get("expect_page")
        return "{}（第 {} 页）".format(text, page if page is not None else "?")
    return qid


def format_summary(result, before, after):
    """人能读的中文摘要（stdout 用）。"""
    indexes = (_toc_index(after), _toc_index(before))
    lines = [
        "目录题：修好 {} 题，变坏 {} 题，仍错 {} 题，缺失 {} 题".format(
            len(result.get("toc_fixed") or []),
            len(result.get("toc_broken") or []),
            len(result.get("toc_still_fail") or []),
            len(result.get("toc_missing") or []),
        )
    ]
    broken = result.get("toc_broken") or []
    if broken:
        lines.append("  变坏（最多列 10 题）：")
        for qid in broken[:10]:
            lines.append("    - {}".format(_toc_label(indexes, qid)))

    lines.append("嫌疑：新增 {} 条，消除 {} 条，迁移 {} 条（仅渲染文件重编号，不计新增/消除）".format(
        len(result.get("prop_new") or []),
        len(result.get("prop_resolved") or []),
        len(result.get("prop_moved") or []),
    ))

    delta = result.get("recall_delta")
    if delta is None:
        lines.append("召回：无法对比（报告缺召回部分或中位数缺失）")
    else:
        lines.append("召回：中位数变化 {:+.4f}，p10 变化 {:+.4f}".format(
            delta["median"], delta["p10"]))
    pages = result.get("recall_pages_regressed") or []
    if pages:
        shown = "、".join(str(page) for page in pages[:20])
        more = "…" if len(pages) > 20 else ""
        lines.append("  召回归下降超过 0.05 的页：{}{}".format(shown, more))

    lines.append("结论：{}".format(result.get("verdict")))
    if result.get("reasons"):
        lines.append("原因：")
        for reason in result["reasons"]:
            lines.append("  - {}".format(reason))
    return "\n".join(lines)


def _write_text(text):
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except (OSError, ValueError):
            pass
    print(text)


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="python -m exam.compare",
        description="对比两份 exam.run_all 报告（fail-to-pass / pass-to-pass）",
    )
    parser.add_argument("--before", required=True, help="改动前的 run_all 报告 JSON")
    parser.add_argument("--after", required=True, help="改动后的 run_all 报告 JSON")
    parser.add_argument("--out", help="对比结果 JSON 路径；缺省只打印中文摘要")
    args = parser.parse_args(argv)

    try:
        before = load_json(args.before)
        after = load_json(args.after)
    except (OSError, ValueError) as exc:
        print("读取报告失败：{}".format(exc), file=sys.stderr)
        return 2

    result = compare(before, after)
    if args.out:
        out_path = Path(args.out)
        try:
            out_path.parent.mkdir(parents=True, exist_ok=True)
            with open(out_path, "w", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
        except OSError as exc:
            print("写入 {} 失败：{}".format(out_path, exc), file=sys.stderr)

    _write_text(format_summary(result, before, after))
    return 0


if __name__ == "__main__":
    sys.exit(main())
