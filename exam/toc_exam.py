"""exam.toc_exam —— 目录小题判分：金标页码 vs 管线输出。

只读被测产物：`run_dir/popo_blocks.json`，以及可选的 `run_dir/epub/*.epub`
（只用于算附加字段 in_nav，不影响判定）。

严格口径：标题必须出现在金标页码上，差 1 页也是 fail，不容差。
拿不准 -> unknown / error，绝不判 pass。

用法：
    python -m exam.toc_exam --questions q.jsonl --run <管线输出目录> [--out report.json]
"""

import argparse
import json
import re
import sys
import zipfile
from pathlib import Path

from exam.common import (
    ERROR,
    FAIL,
    PASS,
    UNKNOWN,
    load_json,
    load_jsonl,
    norm,
    summarize,
    title_match,
)

TXT_SPLIT = "<|txt_split|>"


def _clean_content(value):
    """管线 content 里可能带 <|txt_split|>，比对前替换成空格。"""
    if not isinstance(value, str):
        return ""
    return value.replace(TXT_SPLIT, " ")


def _load_blocks(run_dir):
    """返回 (blocks, error)；popo_blocks.json 缺失/解析失败返回 (None, 原因)。"""
    path = Path(run_dir) / "popo_blocks.json"
    if not path.is_file():
        return None, "popo_blocks.json 不存在"
    try:
        data = load_json(path)
    except (OSError, ValueError) as exc:
        return None, "popo_blocks.json 解析失败：%s" % exc
    if not isinstance(data, list):
        return None, "popo_blocks.json 不是 list"
    return data, None


def _heading_blocks(blocks):
    """返回 (title 块, text 且 level 1~6 的块)，每项为 (page, 原文本)。

    保留原文本供 common.title_match 使用（norm 只用于去空）。
    标题块优先用 type == "title"；没有匹配的 title 时才退回 text 标题块。
    """
    titles = []
    text_headings = []
    for block in blocks:
        if not isinstance(block, dict):
            continue
        page = block.get("page")
        if isinstance(page, bool) or not isinstance(page, int):
            continue
        text = _clean_content(block.get("content"))
        if not norm(text):
            continue
        block_type = block.get("type")
        if block_type == "title":
            titles.append((page, text))
        elif block_type == "text":
            level = block.get("level")
            if isinstance(level, int) and not isinstance(level, bool) and 1 <= level <= 6:
                text_headings.append((page, text))
    return titles, text_headings


def _find_pages(question_text, titles, text_headings):
    """返回 (命中页列表, 命中的块类别)；title 优先。"""
    pages = sorted({page for page, text in titles if title_match(question_text, text)})
    if pages:
        return pages, "title"
    pages = sorted(
        {page for page, text in text_headings if title_match(question_text, text)}
    )
    return pages, "text"


# ---------- EPUB 导航（只算 in_nav，不影响判定） ----------

def _unescape(value):
    """最小 HTML 实体还原，避免引入额外依赖。"""
    def _num(match):
        raw = match.group(1)
        try:
            if raw.lower().startswith("x"):
                return chr(int(raw[1:], 16))
            return chr(int(raw))
        except (ValueError, OverflowError):
            return match.group(0)

    value = re.sub(r"&#(x[0-9a-fA-F]+|\d+);", _num, value)
    for entity, char in (
        ("&amp;", "&"),
        ("&lt;", "<"),
        ("&gt;", ">"),
        ("&quot;", '"'),
        ("&apos;", "'"),
    ):
        value = value.replace(entity, char)
    return value


def _plain_text(fragment):
    """去标签 + 还原实体 + strip。"""
    return _unescape(re.sub(r"<[^>]+>", "", fragment)).strip()


def _parse_nav_xhtml(raw):
    """EPUB3：<nav epub:type="toc"> 里的 <a> 文本。找不到 toc nav 返回 []。"""
    match = re.search(
        r"<nav\b[^>]*epub:type\s*=\s*[\"']toc[\"'][^>]*>(.*?)</nav>",
        raw,
        re.IGNORECASE | re.DOTALL,
    )
    if not match:
        return []
    items = re.findall(r"<a\b[^>]*>(.*?)</a>", match.group(1), re.IGNORECASE | re.DOTALL)
    return [text for text in (_plain_text(item) for item in items) if text]


def _parse_ncx(raw):
    """EPUB2 回退：<navLabel><text> 文本。"""
    items = re.findall(r"<navLabel\b[^>]*>(.*?)</navLabel>", raw, re.IGNORECASE | re.DOTALL)
    texts = []
    for item in items:
        match = re.search(r"<text\b[^>]*>(.*?)</text>", item, re.IGNORECASE | re.DOTALL)
        if match:
            text = _plain_text(match.group(1))
            if text:
                texts.append(text)
    return texts


def _load_nav_entries(run_dir):
    """读 run_dir/epub/*.epub 的导航文本 -> 原文本列表。

    没有任何 epub、或全部解析失败 -> None（in_nav 记为 None，不误判）。
    """
    epub_dir = Path(run_dir) / "epub"
    if not epub_dir.is_dir():
        return None
    epubs = sorted(epub_dir.glob("*.epub"))
    if not epubs:
        return None
    entries = []
    parsed_any = False
    for epub_path in epubs:
        try:
            with zipfile.ZipFile(epub_path) as archive:
                names = archive.namelist()
                nav_name = next(
                    (n for n in names if n == "nav.xhtml" or n.endswith("/nav.xhtml")),
                    None,
                )
                texts = []
                if nav_name:
                    raw = archive.read(nav_name).decode("utf-8", errors="replace")
                    texts = _parse_nav_xhtml(raw)
                if not texts:
                    ncx_name = next(
                        (n for n in names if n.lower().endswith(".ncx")), None
                    )
                    if ncx_name:
                        raw = archive.read(ncx_name).decode("utf-8", errors="replace")
                        texts = _parse_ncx(raw)
        except (OSError, zipfile.BadZipFile, KeyError):
            continue
        if texts:
            parsed_any = True
            entries.extend(text for text in texts if norm(text))
    if not parsed_any:
        return None
    return entries


# ---------- 判分 ----------

def _grade_one(question, blocks_error, titles, text_headings, nav_entries):
    """判一道题，返回结果 dict。"""
    result = {
        "id": question.get("id"),
        "book": question.get("book"),
        "kind": question.get("kind"),
        "verdict": UNKNOWN,
        "text": question.get("text"),
        "expect_page": question.get("expect_page"),
    }
    question_text = question.get("text")
    title_norm = norm(question_text)

    # 附加字段 in_nav：只看题目文本能否在导航里找到
    if nav_entries is None or not title_norm:
        result["in_nav"] = None
    else:
        result["in_nav"] = any(title_match(question_text, nav) for nav in nav_entries)

    if blocks_error is not None:
        result["verdict"] = ERROR
        result["reason"] = "管线输出不可用：%s" % blocks_error
        result["evidence"] = {"error": blocks_error}
        return result

    if question.get("kind") != "heading_on_page":
        result["reason"] = "不支持的题型：%s" % question.get("kind")
        result["evidence"] = {"kind": question.get("kind")}
        return result

    expect_page = question.get("expect_page")
    if isinstance(expect_page, bool) or not isinstance(expect_page, int):
        result["reason"] = "题目缺少有效页码，无法判定"
        result["evidence"] = {"expect_page": expect_page}
        return result

    if not title_norm:
        result["reason"] = "题目标题为空，无法判定"
        result["evidence"] = {"expect_page": expect_page}
        return result

    found_pages, block_kind = _find_pages(question_text, titles, text_headings)
    if not found_pages:
        result["verdict"] = FAIL
        result["reason"] = "管线输出里找不到该标题"
        result["evidence"] = {"expect_page": expect_page, "found_pages": []}
        return result

    if expect_page in found_pages:
        result["verdict"] = PASS
        result["evidence"] = {
            "expect_page": expect_page,
            "found_pages": found_pages,
            "block_kind": block_kind,
        }
        return result

    result["verdict"] = FAIL
    found_text = "、".join(str(page) for page in found_pages)
    result["reason"] = "标题出现在第%s页而非第%d页" % (found_text, expect_page)
    result["evidence"] = {
        "expect_page": expect_page,
        "found_pages": found_pages,
        "block_kind": block_kind,
    }
    return result


def grade(questions, run_dir):
    """判分入口：questions 为题目 dict 列表，run_dir 为管线输出目录。"""
    run_dir = Path(run_dir)
    blocks, blocks_error = _load_blocks(run_dir)
    if blocks is None:
        titles, text_headings = [], []
    else:
        titles, text_headings = _heading_blocks(blocks)
    nav_entries = _load_nav_entries(run_dir)

    results = [
        _grade_one(question, blocks_error, titles, text_headings, nav_entries)
        for question in questions
    ]

    summary = summarize(results)
    decided = summary[PASS] + summary[FAIL]
    pass_rate = round(summary[PASS] / decided, 4) if decided else None
    nav_true = sum(1 for r in results if r.get("in_nav") is True)
    nav_false = sum(1 for r in results if r.get("in_nav") is False)
    nav_rate = round(nav_true / (nav_true + nav_false), 4) if (nav_true + nav_false) else None

    return {
        "kind": "toc_exam",
        "summary": summary,
        "pass_rate": pass_rate,
        "nav_rate": nav_rate,
        "results": results,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description="目录小题判分（vs 管线输出）")
    parser.add_argument("--questions", required=True, help="题目 JSONL 路径")
    parser.add_argument("--run", required=True, help="管线输出目录")
    parser.add_argument("--out", help="报告输出路径；缺省打印到 stdout")
    args = parser.parse_args(argv)

    questions = load_jsonl(args.questions)
    report = grade(questions, args.run)
    payload = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        with open(args.out, "w", encoding="utf-8", newline="\n") as f:
            f.write(payload + "\n")
    else:
        sys.stdout.write(payload + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
