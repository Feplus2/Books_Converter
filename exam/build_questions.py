"""exam.build_questions —— 从金标目录出"标题出现在第几页"的小题。

只读金标（`gold/v1/toc.json` 与 `gold/v1/pages/pNNN.json`），绝不读取任何管线输出。
拿不准就跳过：跳过只是少一道题，猜错会污染考卷（铁律 0：失效方向 = 不动作）。

出题原则：目录条目只负责"指路"，题目文字与页码以金标正文页里**实际出现的标题**
为准（标题转写笔误、目录指向章号页而标题印在下一页、目录条目根本不是标题等情况
都靠这条兜底）；正文页佐证不了的条目一律不出题。

用法：
    python -m exam.build_questions --book baci [--out questions.jsonl]
    python -m exam.build_questions --book all

stdout 只放 JSONL 题目；统计写 stderr。
"""

import argparse
import json
import sys
from pathlib import Path

from exam.common import (
    BOOKS,
    GOLD_ROOT,
    load_json,
    norm,
    similar,
    title_match,
)

# 佐证规则：标题匹配（title_match）之外，还接受"高度相似但措辞有小笔误"的候选
SIMILAR_THRESHOLD = 0.85
MIN_SIMILAR_LEN = 6
# 正文页里被当作标题的短 text 块：只看页面前 3 个短 text 块，且 norm 后不超过 40 字
TEXT_CANDIDATE_MAX_BLOCKS = 3
TEXT_CANDIDATE_MAX_LEN = 40
# 窗口：提示页及往后两页（不往前）
WINDOW_OFFSETS = (0, 1, 2)


def _entry_title(entry):
    """条目标题：heading_text 非空则用它，否则用 text。"""
    heading = entry.get("heading_text")
    if isinstance(heading, str) and heading.strip():
        return heading.strip()
    text = entry.get("text")
    if isinstance(text, str):
        return text.strip()
    return ""


def _entry_ref_texts(entry, title):
    """参与比对的目录文本：heading_text 与完整 text 都保留（去重）。

    标题文字可能只在其中一个里写对（如目录正文有转写笔误、heading_text 已修正），
    因此不能只取一个；比对时再挑与候选更相似的那个。
    """
    refs = []
    for value in (entry.get("heading_text"), entry.get("text")):
        if isinstance(value, str) and value.strip():
            text = value.strip()
            if text not in refs:
                refs.append(text)
    if not refs:
        refs.append(title)
    return refs


def _as_int(value):
    """把 scan_page 规整成 int；不是明确的整数就返回 None（不猜）。"""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return None


def _as_level(value):
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def _page_candidates(page):
    """金标页 -> 候选标题文本列表（页内顺序，末尾追加相邻候选拼接）。

    - 所有 type == "heading" 的块；
    - 页面前 3 个"type == text 且 norm 后长度 <= 40"的短块（金标有时把标题标成
      text）；page_number/header/footer/toc_entry/blank/footnote/caption/image/table
      这些类型不算文本标题候选；
    - 再追加"相邻两个候选用空格拼接"的组合（正文把标题拆成两块时靠它匹配）。
    refused 页与 page_type == "toc" 的页不产生候选。
    """
    if not isinstance(page, dict):
        return []
    if page.get("refused"):
        return []
    if (page.get("page_type") or "") == "toc":
        return []
    blocks = page.get("blocks")
    if not isinstance(blocks, list):
        return []
    candidates = []
    short_texts = 0
    for block in blocks:
        if not isinstance(block, dict):
            continue
        text = block.get("text")
        if not isinstance(text, str) or not text.strip():
            continue
        block_type = block.get("type")
        if block_type == "heading":
            candidates.append(text.strip())
        elif (
            block_type == "text"
            and short_texts < TEXT_CANDIDATE_MAX_BLOCKS
            and len(norm(text)) <= TEXT_CANDIDATE_MAX_LEN
        ):
            short_texts += 1
            candidates.append(text.strip())
    joined = [
        candidates[i] + " " + candidates[i + 1] for i in range(len(candidates) - 1)
    ]
    return candidates + joined


def _load_page_candidates(v1_dir):
    """读取 gold/v1/pages/pNNN.json -> {scan_page: [候选...]}。

    页文件缺失/JSON 损坏/不是 dict 一律跳过（该页无候选，不抛异常）。
    """
    pages = {}
    pages_dir = v1_dir / "pages"
    if not pages_dir.is_dir():
        return pages
    for path in sorted(pages_dir.glob("p*.json")):
        try:
            page = load_json(path)
        except (OSError, ValueError):
            continue
        if not isinstance(page, dict):
            continue
        scan_page = _as_int(page.get("scan_page"))
        if scan_page is None:
            stem = path.stem  # pNNN
            scan_page = _as_int(stem[1:]) if stem.startswith("p") else None
        if scan_page is None or scan_page in pages:
            continue
        pages[scan_page] = _page_candidates(page)
    return pages


def _best_corroboration(ref_texts, candidates):
    """该页最佳候选 -> (候选文本, sim) 或 None。

    每个候选先挑目录里与它更相似的文本（heading_text / text），再看能否佐证：
    title_match 为真，或 sim >= 0.85 且双方 norm 后长度均 >= 6。
    同分时保留先出现的候选（页内顺序；拼接候选排在最后，不会抢走同分的单块标题）。
    """
    best = None
    for candidate in candidates:
        ref = None
        ref_sim = -1.0
        for text in ref_texts:
            score = similar(text, candidate)
            if score > ref_sim:
                ref, ref_sim = text, score
        if ref is None:
            continue
        corroborated = title_match(ref, candidate) or (
            ref_sim >= SIMILAR_THRESHOLD
            and len(norm(ref)) >= MIN_SIMILAR_LEN
            and len(norm(candidate)) >= MIN_SIMILAR_LEN
        )
        if corroborated and (best is None or ref_sim > best[1]):
            best = (candidate, ref_sim)
    return best


def _find_pages_whole_book(ref_texts, page_candidates):
    """全书搜索：返回"有佐证的页"列表（升序）。"""
    hits = []
    for scan_page in sorted(page_candidates):
        candidates = page_candidates[scan_page]
        if not candidates:
            continue
        if _best_corroboration(ref_texts, candidates) is not None:
            hits.append(scan_page)
    return hits


def _corroborate_window(ref_texts, page_candidates, hint_page):
    """窗口（hint, hint+1, hint+2）内每页的最佳佐证 -> {page: (候选, sim)}。"""
    found = {}
    for offset in WINDOW_OFFSETS:
        page = hint_page + offset
        candidates = page_candidates.get(page)
        if not candidates:
            continue
        best = _best_corroboration(ref_texts, candidates)
        if best is not None:
            found[page] = best
    return found


def _new_stats(book):
    return {
        "book": book,
        "entries": 0,
        "questions": 0,
        "derived_gold_page_corroborated": 0,
        "derived_gold_page_nearby": 0,
        "derived_gold_page_search": 0,
        "skipped_empty_title": 0,
        "skipped_uncorroborated": 0,
        "skipped_ambiguous": 0,
        "skipped_total": 0,
    }


def build_book_questions(book, gold_root=GOLD_ROOT):
    """为一本书出题，返回 (questions, stats)。

    规则：
      a. 提示页 hint_page：条目 scan_page 为整数则用之；否则全书搜索唯一命中页；
         全书 0 页或多页命中 -> 跳过；
      b. 候选标题来自金标页：heading 块、前 3 块里 norm <= 40 的 text 块，
         以及相邻候选拼接；toc 页/refused 页/坏页无候选；
      c. 搜索窗口为 hint_page、hint_page+1、hint_page+2（只往后）；
      d. 候选佐证条目（title_match 或 similar >= 0.85）；窗口内含 hint 本页 ->
         选 hint 页；否则恰好 1 页 -> 选它；0 页或多页 -> 跳过；
      e. 题目 text 用选中页的候选原文（金标正文用词），toc_text 保留目录原文。
    """
    v1_dir = Path(gold_root) / book / "gold" / "v1"
    stats = _new_stats(book)
    toc_path = v1_dir / "toc.json"
    if not toc_path.is_file():
        stats["error"] = "toc.json 不存在"
        return [], stats
    try:
        toc = load_json(toc_path)
    except (OSError, ValueError) as exc:
        stats["error"] = "toc.json 读取失败：%s" % exc
        return [], stats
    entries = toc.get("entries") if isinstance(toc, dict) else None
    if not isinstance(entries, list):
        stats["error"] = "toc.json 缺少 entries"
        return [], stats
    stats["entries"] = len(entries)

    page_candidates = None  # 首次需要时才读页文件（缺页/坏页均安全）
    questions = []
    # 题号用目录条目顺序号（1 起），跳过的条目不重排——改规则前后同一条目 id 稳定
    for index, entry in enumerate(entries, 1):
        if not isinstance(entry, dict):
            stats["skipped_empty_title"] += 1
            continue
        title = _entry_title(entry)
        if not norm(title):
            stats["skipped_empty_title"] += 1
            continue
        if page_candidates is None:
            page_candidates = _load_page_candidates(v1_dir)
        ref_texts = _entry_ref_texts(entry, title)

        hint_page = _as_int(entry.get("scan_page"))
        from_search = False
        if hint_page is None:
            hits = _find_pages_whole_book(ref_texts, page_candidates)
            if not hits:
                stats["skipped_uncorroborated"] += 1
                continue
            if len(hits) > 1:
                stats["skipped_ambiguous"] += 1
                continue
            hint_page = hits[0]
            from_search = True

        corroborated = _corroborate_window(ref_texts, page_candidates, hint_page)
        if hint_page in corroborated:
            expect_page = hint_page
            candidate, sim = corroborated[hint_page]
            derived_by = (
                "gold_page_search" if from_search else "gold_page_corroborated"
            )
        elif len(corroborated) == 1:
            expect_page, (candidate, sim) = next(iter(corroborated.items()))
            derived_by = "gold_page_search" if from_search else "gold_page_nearby"
        else:
            if not corroborated:
                stats["skipped_uncorroborated"] += 1
            else:
                stats["skipped_ambiguous"] += 1
            continue

        toc_text = entry.get("text")
        if not isinstance(toc_text, str) or not toc_text.strip():
            toc_text = title
        questions.append({
            "id": "%s-toc-%03d" % (book, index),
            "book": book,
            "kind": "heading_on_page",
            "text": candidate,
            "level": _as_level(entry.get("level")),
            "expect_page": expect_page,
            "toc_text": toc_text,
            "derived_by": derived_by,
            "corroboration": {"page": expect_page, "sim": round(sim, 2)},
        })
        stats["derived_" + derived_by] += 1

    stats["questions"] = len(questions)
    stats["skipped_total"] = (
        stats["skipped_empty_title"]
        + stats["skipped_uncorroborated"]
        + stats["skipped_ambiguous"]
    )
    return questions, stats


def _format_stats(stats):
    book = stats.get("book", "?")
    if stats.get("error"):
        return "[%s] 出错：%s" % (book, stats["error"])
    return (
        "[%s] 条目 %d | 出题 %d（本页佐证 %d / 邻页 %d / 全书搜索 %d）| "
        "跳过 %d（空标题 %d / 无佐证 %d / 歧义 %d）"
        % (
            book,
            stats["entries"],
            stats["questions"],
            stats["derived_gold_page_corroborated"],
            stats["derived_gold_page_nearby"],
            stats["derived_gold_page_search"],
            stats["skipped_total"],
            stats["skipped_empty_title"],
            stats["skipped_uncorroborated"],
            stats["skipped_ambiguous"],
        )
    )


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="从金标目录生成目录小题（JSONL）",
    )
    parser.add_argument(
        "--book",
        required=True,
        choices=list(BOOKS) + ["all"],
        help="书键，或 all 表示五本全出",
    )
    parser.add_argument("--out", help="输出文件路径；缺省打印到 stdout")
    args = parser.parse_args(argv)

    books = list(BOOKS) if args.book == "all" else [args.book]
    lines = []
    total_entries = total_questions = total_skipped = 0
    for book in books:
        questions, stats = build_book_questions(book)
        print(_format_stats(stats), file=sys.stderr)
        total_entries += stats["entries"]
        total_questions += stats["questions"]
        total_skipped += stats["skipped_total"]
        for question in questions:
            lines.append(json.dumps(question, ensure_ascii=False))
    if args.book == "all":
        print(
            "[合计] 条目 %d | 出题 %d | 跳过 %d"
            % (total_entries, total_questions, total_skipped),
            file=sys.stderr,
        )

    payload = "".join(line + "\n" for line in lines)
    if args.out:
        with open(args.out, "w", encoding="utf-8", newline="\n") as f:
            f.write(payload)
    else:
        sys.stdout.write(payload)
    return 0


if __name__ == "__main__":
    sys.exit(main())
