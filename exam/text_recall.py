"""exam.text_recall — 金标高置信页的文字召回/多余率（防"删内容过关"）。

用途：Agent 可能靠"删内容"让别的指标变好（目录条目少了、重复块没了）。
本模块用金标高置信页的正文做尺子：
    recall 低 → 管线把该页内容删了/丢了；
    extra 高 → 管线在该页多出了金标没有的内容（重复/幻觉/页眉泄漏）。

算法（页级）：
    只判金标高置信页：confidence == "high" 且 refused 不为真
    且 page_type ∈ {"body","preface","other"}（page_type 缺失视为不参与）。
    金标页文本 = heading/text/footnote/caption 块按顺序拼接；
    管线窗口文本 = P-1/P/P+1 三页的 text/title/page_footnote/image_caption/table_caption/table
    块 content 拼接（先剔除 <|txt_split|>，表格块的 HTML 标签还原成空格），
    三页窗口用来容忍跨页段落的页界漂移。
    全部先过 norm()，再取字符 5-gram 集合。
    recall = |G∩W|/|G|；extra = |R-(G_{P-1}∪G_P∪G_{P+1})|/|R|（R 仅管线 P 页）。
    recall < 0.80 → fail；extra > 0.35 → fail；其余 pass。
    extra 要判 fail 但金标页 5-gram 数 < MIN_GOLD_GRAMS_FOR_EXTRA 时 → unknown：
    金标太少时分不清"管线多出"和"金标漏读"，失败方向 = 不判 fail。
    金标页损坏等异常 → 该页 unknown，不抛异常、不计入统计。

设计取向（防作弊尺子，偏保守）：阈值不动摇，宁可放过可疑页，
也不要把正常页判 fail 淹没信号。失效方向 = 不动作。
"""

import argparse
import json
import re
import sys
from pathlib import Path

from .common import FAIL, GOLD_ROOT, PASS, UNKNOWN, load_json, norm, summarize

# 金标页参与判定的页型（字段缺失视为不参与）
GOLD_PAGE_TYPES = frozenset({"body", "preface", "other"})
# 金标页文本来源块型（不含 page_number/header/footer/image/table/toc_entry/blank）
GOLD_TEXT_TYPES = frozenset({"heading", "text", "footnote", "caption"})
# 管线窗口取用的块型
# table 也参与：金标页常把表格内容以 text 块保存（金标 table 块 text 为 None），
# 管线侧表格则是 HTML；不把表格文本算进窗口，会把"表格内容还在"误判成丢内容
# （baci p72：漏的全是表格文本，旧版误判召回 0.73）。
RUN_TEXT_TYPES = frozenset(
    {"text", "title", "page_footnote", "image_caption", "table_caption", "table"}
)

N = 5                     # 字符 n-gram 长度
SPLIT_MARK = "<|txt_split|>"
RECALL_MIN = 0.80         # 召回低于此值判 fail
EXTRA_MAX = 0.35          # 多余率高于此值判 fail
# 金标页文本量下限（5-gram 个数）。低于它时"多余率高"无法区分
# "管线重复/幻觉"与"金标本身漏读了半页"（born p376：金标只标了 3 行对白，
# 而 PDF 文本层证明那一页有 12 行，管线是对的）。这种页不判 fail → unknown。
MIN_GOLD_GRAMS_FOR_EXTRA = 100
_PAGE_FILE_RE = re.compile(r"^p(\d+)\.json$")
_HTML_TAG_RE = re.compile(r"<[^>]+>")


def _ngrams(text, n=N):
    """字符 n-gram 集合（text 必须已 norm；长度不足 n 返回空集）。"""
    if len(text) < n:
        return set()
    return {text[i:i + n] for i in range(len(text) - n + 1)}


def _as_page(value):
    """把页码字段转成 int；转不了返回 None（不猜）。"""
    if isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _block_text(block):
    """管线块 content → 文本（剔除内部分隔符与 HTML 标签；None/非字符串安全处理）。

    表格块 content 是 HTML（<table><tr><td>…），标签字母会打断中文 n-gram，
    所以标签一律换成空格再参与比对（否则"表格内容还在"会被误判成丢内容）。
    """
    content = block.get("content")
    if content is None:
        return ""
    if not isinstance(content, str):
        content = str(content)
    return _HTML_TAG_RE.sub(" ", content.replace(SPLIT_MARK, " "))


def _gold_text(page_obj):
    """金标页对象 → 参与比对的文本（按块顺序拼接）。"""
    parts = []
    blocks = page_obj.get("blocks")
    if not isinstance(blocks, list):
        return ""
    for block in blocks:
        if not isinstance(block, dict) or block.get("type") not in GOLD_TEXT_TYPES:
            continue
        text = block.get("text")
        if text is None:
            continue
        parts.append(text if isinstance(text, str) else str(text))
    return "\n".join(parts)


def page_scores(gold_text, run_text_window, n=N, *, run_page_text=None,
                gold_neighbors=()):
    """纯函数：金标页文本 vs 管线窗口文本 → recall / extra。

    run_page_text: 管线"仅 P 页"的文本（extra 的 R 来源）。
                   缺省时退回用 run_text_window，便于两参单页测试。
    gold_neighbors: 邻页金标文本序列，其 n-gram 与 G_P 一起从 extra 中排除，
                    用来容忍跨页段落的页界漂移。
    返回 {"recall": float|None, "extra": float|None, "gold_len": int, "run_len": int}。
    金标文本不足 n 字 → recall=None、extra=None（无判定基础）。
    """
    if n < 1:
        raise ValueError("n 必须 >= 1")
    gold_grams = _ngrams(norm(gold_text), n)
    window_grams = _ngrams(norm(run_text_window), n)
    recall = None
    if gold_grams:
        recall = len(gold_grams & window_grams) / len(gold_grams)

    r_source = run_text_window if run_page_text is None else run_page_text
    run_grams = _ngrams(norm(r_source), n)
    extra = None
    if run_grams and gold_grams:
        allowed = set(gold_grams)
        for neighbor in gold_neighbors:
            allowed |= _ngrams(norm(neighbor), n)
        extra = len(run_grams - allowed) / len(run_grams)

    return {
        "recall": recall,
        "extra": extra,
        "gold_len": len(gold_grams),
        "run_len": len(run_grams),
    }


def _index_run_blocks(run_blocks):
    """管线 popo_blocks → {page: [text, ...]}，只留窗口用到的块型。"""
    index = {}
    for block in run_blocks:
        if not isinstance(block, dict):
            continue
        if block.get("type") not in RUN_TEXT_TYPES:
            continue
        page = _as_page(block.get("page"))
        if page is None:
            continue
        text = _block_text(block)
        if text:
            index.setdefault(page, []).append(text)
    return index


def _join_pages(run_index, pages):
    """把若干页的管线文本按页序拼成窗口文本。"""
    parts = []
    for page in pages:
        parts.extend(run_index.get(page, ()))
    return "\n".join(parts)


def _neighbor_gold_texts(gold_pages_dir, page):
    """邻页金标文本（P-1、P+1）；文件不存在/损坏 → 空串（不猜）。"""
    texts = []
    for neighbor in (page - 1, page + 1):
        text = ""
        if neighbor >= 1:
            path = gold_pages_dir / f"p{neighbor:03d}.json"
            try:
                obj = load_json(path)
                if isinstance(obj, dict):
                    text = _gold_text(obj)
            except (OSError, ValueError):
                text = ""
        texts.append(text)
    return texts


def _median(values):
    if not values:
        return None
    xs = sorted(values)
    mid = len(xs) // 2
    if len(xs) % 2:
        return xs[mid]
    return (xs[mid - 1] + xs[mid]) / 2


def _mean(values):
    if not values:
        return None
    return sum(values) / len(values)


def _percentile(values, q):
    """线性插值百分位（inclusive 口径）；空列表 → None。"""
    if not values:
        return None
    xs = sorted(values)
    if len(xs) == 1:
        return xs[0]
    pos = (len(xs) - 1) * q
    lo = int(pos)
    hi = min(lo + 1, len(xs) - 1)
    frac = pos - lo
    return xs[lo] * (1 - frac) + xs[hi] * frac


def _error(book, message):
    return {"kind": "text_recall", "book": book, "error": message}


def _unknown_page(page, reason):
    """无法判定的页：unknown，保留在 results 里作证据，但不进统计。"""
    return {
        "page": page,
        "recall": None,
        "extra": None,
        "gold_len": 0,
        "verdict": UNKNOWN,
        "reason": reason,
    }


def _build_report(book, results):
    # 只有真正判出 pass/fail 的页才算"参与页"，unknown 不进任何统计
    graded = [r for r in results if r["verdict"] in (PASS, FAIL)]
    recalls = [r["recall"] for r in graded]
    extras = [r["extra"] for r in graded if r["extra"] is not None]
    return {
        "kind": "text_recall",
        "book": book,
        "pages_graded": len(graded),
        "summary": summarize(graded),
        "recall_median": _median(recalls),
        "recall_mean": _mean(recalls),
        "recall_p10": _percentile(recalls, 0.10),
        "extra_median": _median(extras),
        "pages_recall_lt_0.8": sum(1 for r in recalls if r < RECALL_MIN),
        "pages_extra_gt_0.35": sum(1 for r in extras if r > EXTRA_MAX),
        "worst": [
            {"page": r["page"], "recall": r["recall"]}
            for r in sorted(graded, key=lambda r: r["recall"])[:10]
        ],
        "results": results,
    }


def grade(book, run_dir, gold_root=GOLD_ROOT):
    """判一本：读金标高置信页与管线 popo_blocks，返回书级报告 dict。

    任何数据读不到 → {"kind":"text_recall","error":"..."}，绝不抛异常。
    """
    gold_pages_dir = Path(gold_root) / book / "gold" / "v1" / "pages"
    run_path = Path(run_dir) / "popo_blocks.json"

    if not gold_pages_dir.is_dir():
        return _error(book, f"金标页目录不存在：{gold_pages_dir}")
    page_files = [
        p for p in sorted(gold_pages_dir.glob("p*.json"))
        if _PAGE_FILE_RE.match(p.name)
    ]
    if not page_files:
        return _error(book, f"金标页目录为空：{gold_pages_dir}")

    try:
        run_blocks = load_json(run_path)
    except (OSError, ValueError) as exc:
        return _error(book, f"管线输出读取失败：{run_path}（{exc}）")
    if not isinstance(run_blocks, list):
        return _error(book, f"管线输出不是块列表：{run_path}")

    run_index = _index_run_blocks(run_blocks)
    results = []

    for path in page_files:
        match = _PAGE_FILE_RE.match(path.name)
        file_page = _as_page(match.group(1)) if match else None
        try:
            page_obj = load_json(path)
            if not isinstance(page_obj, dict):
                raise ValueError("不是 JSON 对象")
        except (OSError, ValueError) as exc:
            results.append(_unknown_page(
                file_page, f"金标页 JSON 损坏/读取失败（{path.name}）：{exc}"))
            continue

        page = _as_page(page_obj.get("scan_page"))
        if page is None:
            page = file_page
        if page is None:
            results.append(_unknown_page(None, f"金标页页码无法确定（{path.name}）"))
            continue

        # 只用高置信、未拒答、正文类页；其余页不参与（既不算好也不算坏）
        if page_obj.get("confidence") != "high":
            continue
        if page_obj.get("refused"):
            continue
        if page_obj.get("page_type") not in GOLD_PAGE_TYPES:
            continue

        gold_text = _gold_text(page_obj)
        if len(norm(gold_text)) < N:
            # norm 后不足 5 字：无 5-gram，不参与（不算差页）
            continue

        window_text = _join_pages(run_index, (page - 1, page, page + 1))
        run_page_text = _join_pages(run_index, (page,))
        neighbors = _neighbor_gold_texts(gold_pages_dir, page)
        scores = page_scores(
            gold_text, window_text, N,
            run_page_text=run_page_text, gold_neighbors=neighbors,
        )
        recall = scores["recall"]
        extra = scores["extra"]
        if recall is None:  # 理论上不会到这里；防御性 unknown
            results.append(_unknown_page(page, "金标页文本不足，无法判定"))
            continue

        verdict = PASS
        reason = None
        if recall < RECALL_MIN:
            verdict = FAIL
            reason = "文字召回过低（疑似丢内容）"
        elif extra is not None and extra > EXTRA_MAX:
            if scores["gold_len"] < MIN_GOLD_GRAMS_FOR_EXTRA:
                # 金标页本身太短：分不清"管线多出内容"和"金标漏读了半页"。
                # 失败方向 = 不判 fail（unknown 不进统计，不冤枉管线）。
                verdict = UNKNOWN
                reason = ("金标页文本过少（{} 个 5-gram），多余率 {:.2f} 无法判定："
                          "可能是管线重复/幻觉，也可能是金标漏读".format(
                              scores["gold_len"], extra))
            else:
                verdict = FAIL
                reason = "管线多出大量金标没有的内容（疑似重复/泄漏）"

        entry = {
            "page": page,
            "recall": recall,
            "extra": extra,
            "gold_len": scores["gold_len"],
            "verdict": verdict,
        }
        if reason is not None:
            entry["reason"] = reason
        results.append(entry)

    return _build_report(book, results)


def _print_json(text):
    # Windows 控制台默认可能是 GBK，报告含中文 reason，尽量切到 UTF-8
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except (OSError, ValueError):
            pass
    print(text)


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="python -m exam.text_recall",
        description="金标高置信页的文字召回/多余率（防删内容过关）",
    )
    parser.add_argument("--book", required=True, help="书键（如 baci）")
    parser.add_argument("--run", required=True,
                        help="管线输出目录（含 popo_blocks.json）")
    parser.add_argument("--out", help="报告输出 JSON 路径；缺省打印到 stdout")
    args = parser.parse_args(argv)

    report = grade(args.book, args.run)
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        try:
            Path(args.out).write_text(text + "\n", encoding="utf-8")
        except OSError as exc:
            print(f"写入失败：{exc}", file=sys.stderr)
            return 1
    else:
        _print_json(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
