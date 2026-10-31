"""exam.readability_prop —— 轻量“可读性 prop”（不是整书 gold）：...

用途（C6）：把 BCA readability_scan 的 13 项候选按一本书的“可接受上限”冻结成
prop（exam/props/<book>.json），exam 可以对同一本书的任意管线输出跑它：
- 任一 high 候选 → fail（forbidden_severities）；
- 某项候选总数超过 max_total → count_regression fail；
- total 为 None 的检查项（quote/readability_sample）只做 high 检查，不判计数。
prop 只读，不改管线产物；失败方向=不放行（候选变多即回归）。

用法：
    python -m exam.readability_prop --book izuno --run _regress/agent-runs/bca-b-001/izuno
    python -m exam.readability_prop --prop exam/props/izuno.json --run <dir> --out r.json
"""

import argparse
import json
import sys
from pathlib import Path

PROP_DIR = Path(__file__).resolve().parent / "props"
CHECKS = (
    "running_head", "chapter_boundary", "note_block", "section_number_body",
    "paragraph_continuation", "quote_pair", "quote", "readability_sample",
    "heading_coverage", "latex_glyph", "cover_guard", "jp_proofread",
    "table_structure",
)


def prop_path(book):
    return PROP_DIR / (str(book) + ".json")


def load_prop(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("prop 顶层必须是对象：{}".format(path))
    checks = data.get("checks")
    if not isinstance(checks, dict) or not checks:
        raise ValueError("prop.checks 必须是非空对象：{}".format(path))
    return data


def _scan(run_dir, checks=None):
    """调用 BCA readability_scan（只读）；导入失败/工具失败都转成 error 报告。"""
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    import bca.scan_tools  # noqa: F401  —— import 触发 @tool 注册
    from bca.context import BcaContext
    from bca.registry import call_tool
    ctx = BcaContext(str(run_dir))
    return call_tool("readability_scan", {"checks": list(checks or CHECKS)}, ctx)


def _report_error(book, run_dir, message):
    return {"kind": "readability_prop", "book": book, "run": str(run_dir),
            "pass": False, "error": str(message), "findings": [], "summary": {}}


def run_prop(run_dir, prop=None, book=None):
    """跑一本书的 readability prop，返回报告 dict（只读）。"""
    path = Path(prop) if prop else prop_path(book)
    try:
        data = load_prop(path)
    except (OSError, ValueError) as exc:
        return _report_error(book or "?", run_dir, "读取 prop 失败：{}".format(exc))
    book = data.get("book") or book or path.stem
    checks_spec = data["checks"]
    try:
        scan = _scan(run_dir, list(checks_spec))
    except Exception as exc:  # noqa: BLE001 —— 环境/依赖错误统一转报告
        return _report_error(book, run_dir, "readability_scan 调用失败：{}".format(exc))
    if not scan.get("ok"):
        return _report_error(book, run_dir, "readability_scan 失败：{}".format(scan.get("error")))
    results = scan.get("results")
    if not isinstance(results, dict) or not results:
        # 单 check 时 readability_scan 返回平铺旧契约（total/candidates）
        flat_check = scan.get("check") or next(iter(checks_spec), None)
        if flat_check:
            results = {flat_check: scan}
        else:
            results = {}
    forbidden = set(data.get("forbidden_severities") or ["high"])
    allowed_high = data.get("allowed_high") or []
    findings = []
    allowed = []
    summary = {}
    for name, spec in checks_spec.items():
        spec = spec if isinstance(spec, dict) else {}
        result = results.get(name)
        if not isinstance(result, dict):
            findings.append({"check": name, "kind": "check_missing",
                             "severity": "medium",
                             "detail": "readability_scan 没有返回该 check"})
            continue
        total = result.get("total")
        max_total = spec.get("max_total")
        summary[name] = {"total": total, "max_total": max_total}
        if isinstance(total, int) and isinstance(max_total, int) and total > max_total:
            findings.append({"check": name, "kind": "count_regression",
                             "severity": "medium", "total": total,
                             "max_total": max_total,
                             "detail": "{} 候选 {} 条 > prop 上限 {} 条".format(
                                 name, total, max_total)})
        for candidate in result.get("candidates") or []:
            severity = candidate.get("severity")
            if severity in forbidden:
                # 书内已证伪/已挂账的特定 high 候选：prop 显式 allowlist（带理由）
                if any(
                        isinstance(item, dict)
                        and item.get("check") == name
                        and (item.get("kind") in (None, candidate.get("kind")))
                        and (item.get("page") in (None, candidate.get("page")))
                        for item in allowed_high):
                    allowed.append({
                        "check": name, "kind": candidate.get("kind"),
                        "page": candidate.get("page"),
                        "block_id": candidate.get("block_id"),
                    })
                    continue
                findings.append({
                    "check": name, "kind": "forbidden_severity",
                    "severity": severity,
                    "page": candidate.get("page"),
                    "block_id": candidate.get("block_id"),
                    "detail": "{} 出现 {} 候选：{}".format(
                        name, severity, candidate.get("detail") or candidate.get("kind")),
                })
    return {
        "kind": "readability_prop",
        "book": book,
        "run": str(run_dir),
        "prop": str(path),
        "pass": not findings,
        "summary": summary,
        "findings": findings,
        "allowed_high": allowed,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="可读性 prop：按一本书冻结的候选上限检查管线输出（只读）")
    parser.add_argument("--book", default=None, help="书键（读 exam/props/<book>.json）")
    parser.add_argument("--prop", default=None, help="prop JSON 路径（优先于 --book）")
    parser.add_argument("--run", required=True, help="管线输出目录（含 popo_blocks.json）")
    parser.add_argument("--out", default=None, help="报告 JSON 路径；缺省打印到 stdout")
    args = parser.parse_args(argv)
    if not args.prop and not args.book:
        parser.error("--book 或 --prop 必须给一个")
    report = run_prop(args.run, prop=args.prop, book=args.book)
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        out_path = Path(args.out)
        try:
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(text + "\n", encoding="utf-8")
        except OSError as exc:
            print("写入 {} 失败：{}".format(out_path, exc), file=sys.stderr)
        print("pass={} findings={}".format(report.get("pass"), len(report.get("findings") or [])))
    else:
        print(text)
    return 0 if report.get("pass") else 1


if __name__ == "__main__":
    sys.exit(main())