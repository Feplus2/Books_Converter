#!/usr/bin/env python3
"""test_bca_format_tools.py —— BCA 三格式一致性工具 check_format_consistency 回归测试。

合成书（tempfile + zipfile 手搓 EPUB + md/tex）覆盖：
  - 全一致 -> consistent=true；
  - EPUB 少一条 page_footnote（md/tex 有）-> footnotes.epub.missing_total≥1；
  - md 少一个 popo 文本块 -> md.missing_blocks 命中；
  - EPUB 少一个 title（nav + 标题标签都没有）-> missing_titles 命中；
  - 封面只有 md/tex 有 -> cover.consistent=false（部分缺，missing_formats 明确）；
  - 封面三格式全缺 -> cover.consistent=false 且 cover.all_missing=true（旧版假绿回归）；
  - 某格式文件缺失 -> 该格式 error、consistent=false 但不抛；
  - max_samples 截断（12 条缺失 -> total=12，samples≤max_samples）；
  - min_block_chars / include_* / formats 子集 / 默认参数 / 未知格式。
归一化口径正反例（真实数据驱动，见 _regress/agent-runs/bca-a1-001/evidence/format-normalization.md）：
  - Markdown pipe table 语法（|---| 分隔行、行内 "|"）剥掉后，popo table 块不再误报；
  - dash/横线变体（popo U+2500「─」vs TeX U+2014「—」）统一折 "-" 后不再误报；
  - 真缺失（正文里根本没有该句）仍照常报 missing（防归一化过宽）。
末尾真实只读集成（目录不存在自动 skipTest）：
  - baci live-002：EPUB 缺前页 7 条 page_footnote（P5 证据），md/tex 齐全；
  - born / defend live-003：冒烟（三格式可读、脚注齐全、封面一致）；
  - izuno 真实产物：归一化修复后 md/tex 各只剩 3 条真缺失（id 2/12/13，均属
    front_matter keep=false 的有意略过页），id=3327（md 表格）/2505（tex dash）
    两条误报消失；调用前后产物 sha256 不变；
  - 调用前后产物 sha256 不变（只读）。

运行：
  $env:PYTHONIOENCODING='utf-8'; .venv/Scripts/python.exe tests/test_bca_format_tools.py
"""

import hashlib
import html
import json
import sys
import tempfile
import unittest
import uuid
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

import bca.format_tools  # noqa: E402,F401  —— import 即通过 @tool 注册
from bca.context import BcaContext  # noqa: E402
from bca.registry import TOOLS, call_tool  # noqa: E402


EXPECTED_TOOL = "check_format_consistency"  # 第 5 场审计：与 compare_epub_text 语义不同，保持独立

TEXT_PARAGRAPH = "这是第一段正文，内容足够长，三种格式都应该包含它。"
FOOTNOTE_ONE = "①这是第一条脚注，内容足够长用于一致性检查。"
FOOTNOTE_TWO = "①第二条脚注，也应出现在三种格式里。"
TITLE_ONE = "第一章 起点与终点的故事"
TITLE_TWO = "第二章 幻影标题的真相"

BASE_POPO = [
    {"id": 1, "page": 1, "type": "text", "content": TEXT_PARAGRAPH, "level": -1},
    {"id": 2, "page": 1, "type": "text", "content": "短句", "level": -1},
    {"id": 3, "page": 2, "type": "title", "content": TITLE_ONE,
     "level": 1, "title_level": 1},
    {"id": 4, "page": 2, "type": "page_footnote", "content": FOOTNOTE_ONE,
     "level": -1},
    {"id": 5, "page": 3, "type": "title", "content": TITLE_TWO,
     "level": 1, "title_level": 1},
    {"id": 6, "page": 3, "type": "page_footnote", "content": FOOTNOTE_TWO,
     "level": -1},
]

CONTAINER_XML = (
    '<?xml version="1.0" encoding="utf-8"?>'
    '<container version="1.0" '
    'xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
    '<rootfiles><rootfile full-path="EPUB/content.opf" '
    'media-type="application/oebps-package+xml"/></rootfiles></container>'
)


# ---------------------------------------------------------------------------
# 合成产物
# ---------------------------------------------------------------------------

def write_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2),
                    encoding="utf-8")


def xhtml_page(body_html, title="page"):
    return (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<html xmlns="http://www.w3.org/1999/xhtml"><head><title>{}</title>'
        '</head><body>{}</body></html>'
    ).format(html.escape(title), body_html)


def nav_xhtml(entries):
    items = "".join(
        '<li><a href="{}">{}</a></li>'.format(
            html.escape(href, quote=True), html.escape(title))
        for title, href in entries)
    return xhtml_page('<nav epub:type="toc"><ol>{}</ol></nav>'.format(items),
                      title="nav")


def build_epub(path, blocks, omit_ids=(), cover=True):
    titles = [block for block in blocks
              if block["type"] == "title" and block["id"] not in omit_ids]
    paragraphs = [block for block in blocks
                  if block["type"] in ("text", "page_footnote")
                  and block["id"] not in omit_ids]
    headings = "".join(
        "<h2>{}</h2>".format(html.escape(block["content"]))
        for block in titles)
    body = "".join("<p>{}</p>".format(html.escape(block["content"]))
                   for block in paragraphs)
    files = {
        "EPUB/nav.xhtml": nav_xhtml([
            (block["content"], "chap{}.xhtml".format(index + 1))
            for index, block in enumerate(titles)]),
        "EPUB/chap1.xhtml": xhtml_page(headings + body),
    }
    if cover:
        files["EPUB/images/cover.jpg"] = b"\xff\xd8\xff\xe0fake-cover"
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(str(path), "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("mimetype", "application/epub+zip")
        archive.writestr("META-INF/container.xml", CONTAINER_XML)
        for name, content in files.items():
            archive.writestr(name, content)
    return path


def build_md(path, blocks, omit_ids=(), cover=True):
    lines = []
    if cover:
        lines.append("![封面](images/cover.jpg)")
    footnote_index = 0
    for block in blocks:
        if block["id"] in omit_ids:
            continue
        if block["type"] == "title":
            lines.append("# " + block["content"])
        elif block["type"] == "text":
            lines.append(block["content"])
        elif block["type"] == "page_footnote":
            footnote_index += 1
            lines.append("[^{}]: {}".format(footnote_index, block["content"]))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n\n".join(lines) + "\n", encoding="utf-8")
    return path


def build_tex(path, blocks, omit_ids=(), cover=True):
    lines = ["\\documentclass{ctexbook}", "\\begin{document}"]
    if cover:
        lines.append("\\begin{center}\\includegraphics[width=0.8\\linewidth]"
                     "{images/cover.jpg}\\end{center}")
    for block in blocks:
        if block["id"] in omit_ids:
            continue
        if block["type"] == "title":
            lines.append("\\chapter{{{}}}".format(block["content"]))
        elif block["type"] == "text":
            lines.append(block["content"])
        elif block["type"] == "page_footnote":
            lines.append("\\footnote{{{}}}".format(block["content"]))
    lines.append("\\end{document}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def build_book(root, name="book", *, popo=None, epub_omit=(), md_omit=(),
               tex_omit=(), epub_cover=True, md_cover=True, tex_cover=True,
               drop_md=False, drop_tex=False, structure=None):
    base = root / name
    base.mkdir(parents=True)
    blocks = popo if popo is not None else BASE_POPO
    write_json(base / "popo_blocks.json", blocks)
    write_json(base / "structure.json", structure or {
        "engine": "hybrid",
        "metadata": {"title": "合成书", "language": "zh"},
        "front_matter": [], "back_matter": [], "noise_ranges": [],
        "toc_entries": [],
        "popo_blocks_file": "popo_blocks.json",
    })
    build_epub(base / "epub" / "book.epub", blocks,
               omit_ids=epub_omit, cover=epub_cover)
    if not drop_md:
        build_md(base / "md" / "book.md", blocks,
                 omit_ids=md_omit, cover=md_cover)
    if not drop_tex:
        build_tex(base / "tex" / "book.tex", blocks,
                  omit_ids=tex_omit, cover=tex_cover)
    return base


# ---------------------------------------------------------------------------
# 1. 契约 / 合成书场景
# ---------------------------------------------------------------------------

class FormatConsistencyTestBase(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.TemporaryDirectory()
        cls.root = Path(cls._tmpdir.name)

    @classmethod
    def tearDownClass(cls):
        cls._tmpdir.cleanup()

    def make_book(self, **kwargs):
        name = "book_" + uuid.uuid4().hex[:10]
        return build_book(self.root, name, **kwargs)

    def run_tool(self, workdir, params=None):
        ctx = BcaContext(workdir, run_dir=self.root / "run")
        return call_tool(EXPECTED_TOOL, params or {}, ctx)

    def call_book(self, workdir, params=None):
        result = self.run_tool(workdir, params)
        self.assertTrue(result["ok"], result.get("error"))
        return result


class TestSymbolFootnoteNormalization(FormatConsistencyTestBase):
    def _symbol_book(self):
        popo = [
            {"id": 1, "page": 1, "type": "title", "level": 3,
             "content": "Positive Feelings Survey*"},
            {"id": 2, "page": 1, "type": "page_footnote", "level": -1,
             "content": "* Copyright © 2004 by David D. Burns, MD."},
            {"id": 3, "page": 1, "type": "text", "level": -1,
             "content": "A sufficiently long paragraph with a symbol footnote.*"},
            {"id": 4, "page": 1, "type": "page_footnote", "level": -1,
             "content": "* The A in TEAM used to be described as Agenda Setting."},
            {"id": 603, "page": 169, "type": "page_footnote", "level": -1,
             "content": "*“that was the military armature of Gaul” does not figure."},
        ]
        book = self.make_book(popo=popo)
        (book / "md" / "book.md").write_text(
            "![封面](images/cover.jpg)\n\n### Positive Feelings Survey[^3]\n\n"
            "A sufficiently long paragraph with a symbol footnote.[^1]\n\n"
            "[^1]: The A in TEAM used to be described as Agenda Setting.\n\n"
            "[^3]: Copyright © 2004 by David D. Burns, MD.\n\n"
            "[^5]: “that was the military armature of Gaul” does not figure.\n", encoding="utf-8")
        (book / "tex" / "book.tex").write_text(
            "\\begin{center}\\includegraphics[width=0.8\\linewidth]{images/cover.jpg}\\end{center}\n"
            "\\subsection*{Positive Feelings Survey*}\n"
            "A sufficiently long paragraph with a symbol footnote."
            "\\footnote{The A in TEAM used to be described as Agenda Setting.}\n"
            "\\paragraph{Notes}\n\\begin{itemize}\n"
            "\\item Copyright © 2004 by David D. Burns, MD.\n\\end{itemize}\n"
            "\\footnote{“that was the military armature of Gaul” does not figure.}\n",
            encoding="utf-8")
        return book

    def test_bound_symbol_display_forms_are_not_missing(self):
        result = self.call_book(self._symbol_book(), {})
        self.assertTrue(result["consistent"], result)
        for fmt in ("epub", "md", "tex"):
            self.assertEqual(result["formats"][fmt]["missing_blocks_total"], 0, fmt)
            self.assertEqual(result["formats"][fmt]["missing_titles_total"], 0, fmt)
            self.assertEqual(result["footnotes"][fmt]["missing_total"], 0, fmt)

    def test_actual_symbol_note_loss_still_reported(self):
        book = self._symbol_book()
        path = book / "md" / "book.md"
        path.write_text(path.read_text(encoding="utf-8").replace(
            "The A in TEAM used to be described as Agenda Setting.", "unrelated content"),
            encoding="utf-8")
        result = self.call_book(book, {})
        self.assertFalse(result["consistent"])
        self.assertIn(4, [row["id"] for row in result["footnotes"]["md"]["missing_samples"]])

    def test_symbol_prefix_requires_whitespace(self):
        from bca.format_tools import _footnote_needle
        self.assertFalse(_footnote_needle("* actual note").startswith("*"))
        self.assertTrue(_footnote_needle("*literal emphasis*").startswith("*"))
    def test_compact_symbol_prefix_only_stripped_for_typed_note(self):
        from bca.format_tools import _check_text_coverage, _footnote_needle
        block = {"id": 603, "page": 169, "type": "page_footnote",
                 "content": "*“that was the military armature of Gaul” does not figure."}
        data = {"body": "", "footnote_text": "“that was the military armature of Gaul” does not figure."}
        self.assertEqual(_check_text_coverage([block], data), [])
        self.assertTrue(_footnote_needle("*literal emphasis*").startswith("*"))


class TestToolContract(FormatConsistencyTestBase):

    def test_registered(self):
        self.assertIn(EXPECTED_TOOL, TOOLS)
        spec = TOOLS[EXPECTED_TOOL]
        self.assertEqual(tuple(spec.tags), ("format", "read"))
        self.assertTrue(spec.summary)
        self.assertTrue(spec.params)
        self.assertTrue(spec.returns)
        # Approved read mode does not merge the independent before/after comparison.
        self.assertEqual(spec.params['mode']['enum'],['check','read'])
        self.assertNotIn("before", spec.params)

    def test_dispatch_params_rejected(self):
        book = self.make_book()
        for params in ({"mode": "consistency"}, {"before": "a.epub"}):
            with self.subTest(params=params):
                result = self.run_tool(book, params)
                self.assertFalse(result["ok"])
                self.assertIn("mode" if 'mode' in params else "未知参数", result["error"])

    def test_unknown_format_rejected(self):
        book = self.make_book()
        result = self.run_tool(book, {"formats": ["pdf"]})
        self.assertFalse(result["ok"])
        self.assertIn("未知格式", result["error"])
        self.assertIn("epub", result["error"])

    def test_bad_params_rejected(self):
        book = self.make_book()
        result = self.run_tool(book, {"max_samples": 0})
        self.assertFalse(result["ok"])
        self.assertIn("max_samples", result["error"])
        result = self.run_tool(book, {"min_block_chars": "x"})
        self.assertFalse(result["ok"])
        self.assertIn("min_block_chars", result["error"])


class TestFormatScenarios(FormatConsistencyTestBase):

    def test_all_consistent(self):
        book = self.make_book()
        result = self.call_book(book)
        self.assertTrue(result["consistent"], result)
        self.assertEqual(set(result["formats"]), {"epub", "md", "tex"})
        for name in ("epub", "md", "tex"):
            fmt = result["formats"][name]
            self.assertIsNone(fmt["error"], name)
            self.assertTrue(fmt["source"], name)
            self.assertEqual(fmt["blocks_checked"], 5, name)  # 短块被 min_block_chars 过滤
            self.assertEqual(fmt["missing_blocks_total"], 0, name)
            self.assertEqual(fmt["missing_blocks"], [], name)
            self.assertEqual(fmt["missing_titles_total"], 0, name)
        self.assertEqual(result["footnotes"]["expected_total"], 2)
        for name in ("epub", "md", "tex"):
            self.assertEqual(result["footnotes"][name]["found"], 2, name)
            self.assertEqual(result["footnotes"][name]["missing_total"], 0, name)
        self.assertTrue(result["cover"]["consistent"])
        self.assertEqual(result["cover"]["present_count"], 3)
        self.assertEqual(result["cover"]["missing_formats"], [])
        self.assertFalse(result["cover"]["all_missing"])
        for name in ("epub", "md", "tex"):
            self.assertTrue(result["cover"][name]["present"], name)
        self.assertIn("近似", result["note"])

    def test_keep_false_pages_excluded_from_coverage(self):
        """structure 明确不渲染的页（封面/印刷目次 keep=false、noise 页）不参与比对。

        旧行为会把"结构层有意略过"的封面 OCR/目次表格报成三格式 missing（izuno
        实证 id=2/12/13）；修复后这些块进入 excluded，不再产生假阳性。
        """
        structure = {
            "engine": "hybrid",
            "metadata": {"title": "合成书", "language": "zh"},
            "front_matter": [
                {"type": "cover", "label": "封面",
                 "page_start": 1, "page_end": 1, "keep": False},
                {"type": "toc", "label": "目次",
                 "page_start": 2, "page_end": 2, "keep": False},
            ],
            "back_matter": [],
            "noise_ranges": [{"type": "blank_page", "pages": [7]}],
            "toc_entries": [],
            "popo_blocks_file": "popo_blocks.json",
        }
        kept = [
            {"id": 1, "page": 3, "type": "title",
             "content": "第三章 只渲染这一章", "level": 1, "title_level": 1},
            {"id": 2, "page": 3, "type": "text",
             "content": "这一段正文会出现在三种格式里，用于覆盖检查。", "level": -1},
        ]
        ignored = [
            {"id": 101, "page": 1, "type": "text",
             "content": "封面上的书名与作者文字足够长，但结构层有意不渲染。", "level": -1},
            {"id": 102, "page": 2, "type": "table",
             "content": "<table><tr><td>●目次条目一……八</td></tr></table>", "level": -1},
        ]
        book = self.make_book(popo=kept, structure=structure)
        # 模拟：popo 块表里仍有 keep=false 页的块，但三格式产物按 structure 略过
        write_json(book / "popo_blocks.json", kept + ignored)
        result = self.call_book(book)
        for name in ("epub", "md", "tex"):
            self.assertEqual(result["formats"][name]["missing_blocks_total"], 0, name)
        self.assertTrue(result["consistent"])
        self.assertTrue(result["excluded"]["structure_available"])
        self.assertEqual(result["excluded"]["pages"], [1, 2, 7])
        self.assertEqual(result["excluded"]["blocks"], 2)
        self.assertIn("keep=false", result["excluded"]["reason"])

    def test_kept_page_missing_still_reported(self):
        """排除面只限 structure 明确不渲染的页；保留页的缺失仍必须报。"""
        book = self.make_book()
        write_json(book / "popo_blocks.json", BASE_POPO + [
            {"id": 99, "page": 5, "type": "text",
             "content": "这一页不在任何 keep=false 区间里，三格式都没有它。", "level": -1},
        ])
        result = self.call_book(book)
        self.assertFalse(result["consistent"])
        self.assertEqual(result["excluded"]["pages"], [])
        for name in ("epub", "md", "tex"):
            self.assertEqual(result["formats"][name]["missing_blocks_total"], 1, name)
            self.assertEqual(result["formats"][name]["missing_blocks"][0]["id"], 99)

    def test_default_params_work(self):
        book = self.make_book()
        result = self.run_tool(book, {})
        self.assertTrue(result["ok"], result.get("error"))
        self.assertTrue(result["consistent"])

    def test_epub_missing_footnote(self):
        book = self.make_book(epub_omit=[6])
        result = self.call_book(book)
        self.assertFalse(result["consistent"])
        footnotes = result["footnotes"]
        self.assertEqual(footnotes["epub"]["missing_total"], 1)
        self.assertEqual([item["id"] for item in footnotes["epub"]["missing_samples"]], [6])
        self.assertEqual(footnotes["md"]["missing_total"], 0)
        self.assertEqual(footnotes["tex"]["missing_total"], 0)
        self.assertGreaterEqual(result["formats"]["epub"]["missing_blocks_total"], 1)

    def test_md_missing_text_block(self):
        book = self.make_book(md_omit=[1])
        result = self.call_book(book)
        self.assertFalse(result["consistent"])
        md = result["formats"]["md"]
        self.assertGreaterEqual(md["missing_blocks_total"], 1)
        self.assertIn(1, [item["id"] for item in md["missing_blocks"]])
        self.assertIn("第一段正文", md["missing_blocks"][0]["snippet"])
        self.assertEqual(result["formats"]["epub"]["missing_blocks_total"], 0)
        self.assertEqual(result["formats"]["tex"]["missing_blocks_total"], 0)

    def test_epub_missing_title(self):
        book = self.make_book(epub_omit=[5])
        result = self.call_book(book)
        self.assertFalse(result["consistent"])
        epub = result["formats"]["epub"]
        self.assertGreaterEqual(epub["missing_titles_total"], 1)
        self.assertIn(TITLE_TWO, [item["text"] for item in epub["missing_titles"]])
        self.assertEqual(result["formats"]["md"]["missing_titles_total"], 0)
        self.assertEqual(result["formats"]["tex"]["missing_titles_total"], 0)

    def test_cover_only_md_tex(self):
        book = self.make_book(epub_cover=False)
        result = self.call_book(book)
        self.assertFalse(result["consistent"])
        cover = result["cover"]
        self.assertFalse(cover["consistent"])
        self.assertFalse(cover["all_missing"])
        self.assertEqual(cover["present_count"], 2)
        self.assertEqual(cover["missing_formats"], ["epub"])
        self.assertIn("epub", cover["detail"])
        self.assertFalse(cover["epub"]["present"])
        self.assertTrue(cover["md"]["present"])
        self.assertTrue(cover["tex"]["present"])

    def test_cover_all_missing_is_inconsistent(self):
        # 旧口径 len(set(presents))<=1 把"三格式全缺"判成一致（假绿）；
        # 修复后封面必须三格式全 present 才 consistent。
        book = self.make_book(epub_cover=False, md_cover=False, tex_cover=False)
        result = self.call_book(book)
        self.assertFalse(result["consistent"])
        cover = result["cover"]
        self.assertTrue(cover["all_missing"])
        self.assertFalse(cover["consistent"])
        self.assertEqual(cover["present_count"], 0)
        self.assertEqual(cover["missing_formats"], ["epub", "md", "tex"])
        self.assertIn("三格式全缺", cover["detail"])
        for name in ("epub", "md", "tex"):
            self.assertFalse(cover[name]["present"], name)

    def test_missing_format_file_is_error_not_raise(self):
        book = self.make_book(drop_md=True)
        result = self.run_tool(book)
        self.assertTrue(result["ok"], result.get("error"))
        self.assertFalse(result["consistent"])
        self.assertIsNotNone(result["formats"]["md"]["error"])
        self.assertIn("md", result["formats"]["md"]["error"])
        self.assertIsNone(result["formats"]["epub"]["error"])
        self.assertIsNone(result["formats"]["tex"]["error"])

    def test_all_products_missing(self):
        empty = self.root / "empty_book"
        empty.mkdir()
        write_json(empty / "popo_blocks.json", BASE_POPO)
        result = self.run_tool(empty)
        self.assertTrue(result["ok"], result.get("error"))
        self.assertFalse(result["consistent"])
        for name in ("epub", "md", "tex"):
            self.assertIsNotNone(result["formats"][name]["error"], name)

    def test_max_samples_truncation(self):
        extra = [
            {"id": 100 + index, "page": 10 + index, "type": "text",
             "content": "第{}条正文内容足够长用于截断测试。".format(index)}
            for index in range(12)
        ]
        popo = BASE_POPO + extra
        omit = [block["id"] for block in extra]
        book = self.make_book(popo=popo, md_omit=omit)
        result = self.call_book(book, {"max_samples": 3})
        self.assertFalse(result["consistent"])
        md = result["formats"]["md"]
        self.assertEqual(md["blocks_checked"], 5 + 12)
        self.assertEqual(md["missing_blocks_total"], 12)
        self.assertLessEqual(len(md["missing_blocks"]), 3)
        self.assertEqual([item["id"] for item in md["missing_blocks"]],
                         [block["id"] for block in extra[:3]])

    def test_min_block_chars(self):
        # 短块（id=2）在三种格式里都没有：默认 min_block_chars=10 下应被忽略
        book = self.make_book(epub_omit=[2], md_omit=[2], tex_omit=[2])
        default = self.call_book(book)
        self.assertTrue(default["consistent"])
        self.assertEqual(default["formats"]["epub"]["blocks_checked"], 5)
        result = self.call_book(book, {"min_block_chars": 1})
        self.assertFalse(result["consistent"])
        self.assertEqual(result["formats"]["epub"]["blocks_checked"], 6)
        self.assertIn(2, [item["id"] for item in result["formats"]["epub"]["missing_blocks"]])

    def test_include_flags_off(self):
        book = self.make_book()
        result = self.call_book(book, {
            "include_titles": False,
            "include_footnotes": False,
            "include_cover": False,
        })
        self.assertTrue(result["consistent"])
        for name in ("epub", "md", "tex"):
            self.assertEqual(result["formats"][name]["missing_titles_total"], 0)
        self.assertFalse(result["footnotes"]["checked"])
        self.assertEqual(result["footnotes"]["expected_total"], 0)
        self.assertFalse(result["cover"]["checked"])
        self.assertFalse(result["cover"]["consistent"])

    def test_formats_subset(self):
        book = self.make_book()
        result = self.call_book(book, {"formats": ["md", "epub"]})
        self.assertTrue(result["consistent"])
        self.assertEqual(set(result["formats"]), {"epub", "md"})
        self.assertEqual(set(result["cover"]),
                         {"checked", "consistent", "epub", "md",
                          "present_count", "missing_formats", "all_missing",
                          "detail"})
        self.assertEqual(set(result["footnotes"]),
                         {"checked", "expected_total", "epub", "md"})

    def test_read_only(self):
        book = self.make_book()
        paths = [book / "popo_blocks.json",
                 book / "epub" / "book.epub",
                 book / "md" / "book.md",
                 book / "tex" / "book.tex"]
        before = {str(path): hashlib.sha256(path.read_bytes()).hexdigest()
                  for path in paths}
        self.call_book(book)
        after = {str(path): hashlib.sha256(path.read_bytes()).hexdigest()
                 for path in paths}
        self.assertEqual(before, after)


class TestTexQuoteLigature(unittest.TestCase):
    """FIXLOG 071 后 TeX 成对引号写成 ``…''；跨格式比对必须先还原成直引号，
    否则含引号的正文/脚注会被误报 missing（第四场 defend 257 条脚注 tex 缺 41）。"""

    def test_restores_double_quote_ligature(self):
        mod = bca.format_tools
        text = mod._tex_to_text("He said, ``hello world'' and left.")
        self.assertIn('"hello world"', text)
        self.assertEqual(mod.normalize(text),
                         mod.normalize('He said, "hello world" and left.'))

    def test_keeps_apostrophes_and_open_single_quote(self):
        mod = bca.format_tools
        text = mod._tex_to_text("Foucault's ``book'' and `quoted'")
        self.assertIn('"book"', text)
        self.assertIn("Foucault's", text)
        self.assertIn("'quoted'", text)


class TestNormalizationFixes(unittest.TestCase):
    """归一化误报修复正反例（证据：_regress/agent-runs/bca-a1-001/evidence/
    format-normalization.md）。

    - md pipe table 语法（|---| 分隔行、行内 "|"）打断 popo table 块的 needle
      连续性 -> 误报；剥掉后命中；
    - popo 的 U+2500「─」与 TeX 的 U+2014「—」是同一条横线 -> 折成 "-" 后命中；
    - 正文里确实没有该句时仍必须报 missing（防归一化过宽）。
    """

    def test_md_pipe_table_syntax_stripped(self):
        mod = bca.format_tools
        popo_content = ("<table><tr><td>振替 東京五十一三五二番</td></tr>"
                        "<tr><td>東京都新宿区市ガ谷砂土原町三の五</td></tr>"
                        "</table>")
        blocks = [{"id": 3327, "page": 311, "type": "table",
                   "content": popo_content}]
        markdown = ("| 振替 東京五十一三五二番 |\n"
                    "|---|\n"
                    "| 東京都新宿区市ガ谷砂土原町三の五 |\n")
        needle = mod._coverage_needle(popo_content)
        self.assertTrue(needle)
        # 修复前：md 表格分隔符打断连续匹配 -> 误报
        self.assertNotIn(needle, mod.normalize(markdown))
        data = {"body": mod.normalize(mod._clean_md(markdown)),
                "footnote_text": ""}
        self.assertIn(needle, data["body"])
        self.assertEqual(mod._check_text_coverage(blocks, data), [])

    def test_md_missing_table_still_reported(self):
        mod = bca.format_tools
        popo_content = ("<table><tr><td>振替 東京五十一三五二番</td></tr>"
                        "<tr><td>東京都新宿区市ガ谷砂土原町三の五</td></tr>"
                        "</table>")
        blocks = [{"id": 3327, "page": 311, "type": "table",
                   "content": popo_content}]
        data = {"body": mod.normalize("完全无关的正文内容"), "footnote_text": ""}
        missing = mod._check_text_coverage(blocks, data)
        self.assertEqual([item["id"] for item in missing], [3327])

    def test_dash_variants_folded(self):
        mod = bca.format_tools
        popo_content = ("三千子も赤くなりながら、心のなかで、自問自答してみる。"
                        "──クラスのお友だちが、こんなに、")
        tex_style = popo_content.replace("\u2500\u2500", "\u2014\u2014")
        self.assertNotEqual(popo_content, tex_style)
        # U+2500（popo）与 U+2014（TeX）是同一条横线，归一后必须相等
        self.assertEqual(mod.normalize(popo_content),
                         mod.normalize(tex_style))
        self.assertEqual(mod.normalize("A\u2500B"), mod.normalize("A-B"))
        blocks = [{"id": 2505, "page": 230, "type": "text",
                   "content": popo_content}]
        data = {"body": mod.normalize(tex_style), "footnote_text": ""}
        self.assertEqual(mod._check_text_coverage(blocks, data), [])

    def test_dash_missing_still_reported(self):
        mod = bca.format_tools
        popo_content = ("三千子も赤くなりながら、心のなかで、自問自答してみる。"
                        "──クラスのお友だちが、こんなに、")
        blocks = [{"id": 2505, "page": 230, "type": "text",
                   "content": popo_content}]
        data = {"body": mod.normalize("完全无关的正文内容"), "footnote_text": ""}
        missing = mod._check_text_coverage(blocks, data)
        self.assertEqual([item["id"] for item in missing], [2505])


# ---------------------------------------------------------------------------
# 2. 真实产物只读集成（目录不存在自动 skipTest）
# ---------------------------------------------------------------------------

BACI_RUN = REPO_ROOT / "_regress" / "agent-runs" / "bca-live-002" / "baci-run"
BACI_BOOK = BACI_RUN / "baci"
LIVE3 = REPO_ROOT / "_regress" / "agent-runs" / "bca-live-003"
BORN_BOOK = LIVE3 / "born-run" / "born"
DEFEND_BOOK = LIVE3 / "defend-run" / "defend"

#: P5：EPUB 缺的前页 page_footnote 块 id（bca live-002 改前态）
P5_MISSING_FOOTNOTE_IDS = {65, 71, 84, 99, 102, 109, 117}


class TestRealBooks(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        if not BACI_BOOK.is_dir():
            raise unittest.SkipTest("baci 真实产物不存在: {}".format(BACI_BOOK))

    def _ctx(self, book):
        return BcaContext(book, run_dir=book.parent)

    def test_baci_p5_epub_footnotes_missing(self):
        result = call_tool(EXPECTED_TOOL, {}, self._ctx(BACI_BOOK))
        self.assertTrue(result["ok"], result.get("error"))
        self.assertFalse(result["consistent"])
        footnotes = result["footnotes"]
        self.assertGreaterEqual(footnotes["expected_total"], 100)
        self.assertEqual(footnotes["epub"]["missing_total"], 7)
        missing_ids = {item["id"] for item in footnotes["epub"]["missing_samples"]}
        self.assertEqual(missing_ids, P5_MISSING_FOOTNOTE_IDS)
        self.assertEqual(footnotes["md"]["missing_total"], 0)
        self.assertEqual(footnotes["tex"]["missing_total"], 0)
        self.assertTrue(result["cover"]["consistent"])
        self.assertTrue(result["formats"]["epub"]["source"])

    def test_born_smoke(self):
        if not BORN_BOOK.is_dir():
            self.skipTest("born 真实产物不存在: {}".format(BORN_BOOK))
        result = call_tool(EXPECTED_TOOL, {}, self._ctx(BORN_BOOK))
        self.assertTrue(result["ok"], result.get("error"))
        for name in ("epub", "md", "tex"):
            self.assertIsNone(result["formats"][name]["error"], name)
            self.assertTrue(result["formats"][name]["source"], name)
        self.assertEqual(result["footnotes"]["expected_total"], 1)
        for name in ("epub", "md", "tex"):
            self.assertEqual(result["footnotes"][name]["missing_total"], 0, name)
        self.assertTrue(result["cover"]["consistent"])

    def test_defend_smoke(self):
        if not DEFEND_BOOK.is_dir():
            self.skipTest("defend 真实产物不存在: {}".format(DEFEND_BOOK))
        result = call_tool(EXPECTED_TOOL, {}, self._ctx(DEFEND_BOOK))
        self.assertTrue(result["ok"], result.get("error"))
        for name in ("epub", "md", "tex"):
            self.assertIsNone(result["formats"][name]["error"], name)
        self.assertGreaterEqual(result["footnotes"]["expected_total"], 10)
        for name in ("epub", "md", "tex"):
            self.assertEqual(result["footnotes"][name]["missing_total"], 0, name)
        self.assertTrue(result["cover"]["consistent"])

    def test_real_books_read_only(self):
        book = BACI_BOOK
        paths = [book / "popo_blocks.json"]
        for pattern in ("epub/*.epub", "md/*.md", "tex/*.tex"):
            paths.extend(sorted(book.glob(pattern)))
        watched = [path for path in paths if path.is_file()]
        before = {str(path): hashlib.sha256(path.read_bytes()).hexdigest()
                  for path in watched}
        call_tool(EXPECTED_TOOL, {}, self._ctx(book))
        after = {str(path): hashlib.sha256(path.read_bytes()).hexdigest()
                 for path in watched}
        self.assertEqual(before, after)


IZUNO_BOOK = REPO_ROOT / "_regress" / "agent-runs" / "bca-prod-001" / "izuno"


class TestRealIzunoNormalization(unittest.TestCase):
    """izuno 真实产物：归一化 + 排除面修复后 missing 清零回归（误报修复证据）。

    修复前基线（_regress/agent-runs/bca-a1-001/evidence/format_baseline_before.json）：
      epub missing 3（id 2/12/13）、md missing 4（+3327）、tex missing 4（+2505）。
    修复后：
      - 归一化：md pipe table（3327）、tex dash 码点（2505）两条误报消除；
      - 排除面：id 2/12/13 落在 structure.front_matter keep=false 页（封面/印刷目次，
        结构层明确不渲染），进入 excluded 不参与比对；
      三格式 missing 归零，consistent=true（封面三格式都在）。
    """

    @classmethod
    def setUpClass(cls):
        if not IZUNO_BOOK.is_dir():
            raise unittest.SkipTest("izuno 真实产物不存在: {}".format(IZUNO_BOOK))

    def test_izuno_missing_after_normalization_fixes(self):
        watched = [IZUNO_BOOK / "structure.json",
                   IZUNO_BOOK / "popo_blocks.json"]
        for pattern in ("epub/*.epub", "md/*.md", "tex/*.tex"):
            watched.extend(sorted(IZUNO_BOOK.glob(pattern)))
        watched = [path for path in watched if path.is_file()]
        before = {str(path): hashlib.sha256(path.read_bytes()).hexdigest()
                  for path in watched}
        result = call_tool(EXPECTED_TOOL, {},
                           BcaContext(IZUNO_BOOK, run_dir=IZUNO_BOOK.parent))
        after = {str(path): hashlib.sha256(path.read_bytes()).hexdigest()
                 for path in watched}
        self.assertEqual(before, after, "check_format_consistency 必须只读")
        self.assertTrue(result["ok"], result.get("error"))
        self.assertTrue(result["consistent"], result)
        for name in ("epub", "md", "tex"):
            fmt = result["formats"][name]
            self.assertIsNone(fmt["error"], name)
            self.assertEqual(fmt["missing_blocks_total"], 0, name)
            self.assertEqual(fmt["missing_blocks"], [], name)
            self.assertEqual(fmt["missing_titles_total"], 0, name)
        # 排除面：封面(p1)/印刷目次(p4/p5) 在 front_matter keep=false，进 excluded
        self.assertTrue(result["excluded"]["structure_available"])
        for page in (1, 4, 5):
            self.assertIn(page, result["excluded"]["pages"])
        self.assertGreaterEqual(result["excluded"]["blocks"], 3)
        # 封面口径修复不误伤 izuno（三格式封面都在）
        self.assertTrue(result["cover"]["consistent"])
        self.assertFalse(result["cover"]["all_missing"])
        self.assertEqual(result["cover"]["present_count"], 3)



class TestMathNeedle(unittest.TestCase):
    """C5-G5：数学密集块的 needle 只取公式之间的纯文本段（hanyu 509 条误报根因）。"""

    def test_needle_uses_plain_segment_between_math(self):
        mod = bca.format_tools
        content = "公式 $x+y$ 之间的纯文本是核心内容，三格式都应保留。"
        needle = mod._coverage_needle(content)
        self.assertTrue(needle)
        self.assertNotIn("$", needle)
        self.assertIn(needle, mod.normalize("公式 之间的纯文本是核心内容，三格式都应保留。"))

    def test_pure_math_block_has_empty_needle(self):
        mod = bca.format_tools
        self.assertEqual(mod._coverage_needle("$a^2+b^2=c^2$"), "")
        self.assertEqual(mod._coverage_needle("$$\\sum_i p_i$$"), "")

    def test_plain_block_needle_unchanged(self):
        mod = bca.format_tools
        self.assertEqual(mod._coverage_needle("这是普通正文一段。"),
                         mod.normalize("这是普通正文一段。")[:mod.NEEDLE_LEN])


class TestNestedNoteCoverage(FormatConsistencyTestBase):
    def note_blocks(self):
        return [
            {"id": 1, "page": 1, "type": "image", "content": "",
             "image_footnote": ["Photo credit and location from the original page."]},
            {"id": 2, "page": 1, "type": "image_footnote", "image": 1,
             "source_id": "book:1.fn0", "content": "Photo credit and location from the original page."},
            {"id": 3, "page": 2, "type": "table", "content": ""},
            {"id": 4, "page": 2, "type": "table_footnote", "table": 3,
             "source_id": "book:3.fn0", "content": "Source: original statistical table and survey."},
            {"id": 5, "page": 1, "type": "image_caption",
             "content": "An existing caption under the photo."},
            {"id": 6, "page": 2, "type": "page_footnote",
             "content": "An existing numbered footnote for the page."},
        ]

    def nested_book(self, omit=None, structure=None):
        blocks = self.note_blocks()
        display = [dict(block, type="text") for block in blocks]
        missing = omit or {}
        book = self.make_book(popo=display, epub_omit=missing.get("epub", ()),
                              md_omit=missing.get("md", ()), tex_omit=missing.get("tex", ()),
                              structure=structure)
        write_json(book / "popo_blocks.json", blocks)
        return book

    def test_nested_note_loss_reports_format_page_and_source(self):
        book = self.nested_book({"epub": [2], "md": [4], "tex": [2, 4]})
        result = self.call_book(book)
        self.assertFalse(result["consistent"])
        for fmt, ids in (("epub", [2]), ("md", [4]), ("tex", [2, 4])):
            missing = result["formats"][fmt]["missing_blocks"]
            self.assertEqual([row["id"] for row in missing], ids)
            for row in missing:
                block = next(block for block in self.note_blocks() if block["id"] == row["id"])
                self.assertEqual(row["source_id"], block["source_id"])
                self.assertEqual(row["page"], block["page"])

    def test_present_notes_and_parent_fields_do_not_duplicate_obligations(self):
        book = self.nested_book()
        before = {p.relative_to(book): hashlib.sha256(p.read_bytes()).hexdigest()
                  for p in book.rglob("*") if p.is_file()}
        result = self.call_book(book)
        self.assertTrue(result["consistent"], result)
        for fmt in ("epub", "md", "tex"):
            self.assertEqual(result["formats"][fmt]["blocks_checked"], 4)
            self.assertEqual(result["formats"][fmt]["missing_blocks_total"], 0)
        after = {p.relative_to(book): hashlib.sha256(p.read_bytes()).hexdigest()
                 for p in book.rglob("*") if p.is_file()}
        self.assertEqual(before, after)

    def test_nested_notes_on_explicitly_omitted_pages_are_excluded(self):
        structure = {"front_matter": [{"page_start": 1, "page_end": 1, "keep": False}],
                     "back_matter": [{"page_start": 2, "page_end": 2, "keep": False}]}
        result = self.call_book(self.nested_book({fmt: [2, 4] for fmt in ("epub", "md", "tex")},
                                                structure=structure))
        self.assertTrue(result["consistent"], result)
        self.assertEqual(result["excluded"]["blocks"], 5)

    def test_short_notes_obey_the_existing_text_threshold(self):
        book = self.nested_book({"epub": [2]})
        blocks = self.note_blocks()
        blocks[1]["content"] = "短注"
        write_json(book / "popo_blocks.json", blocks)
        self.assertTrue(self.call_book(book, {"formats": ["epub"]})["consistent"])
        result = self.call_book(book, {"formats": ["epub"], "min_block_chars": 1})
        self.assertEqual([row["id"] for row in result["formats"]["epub"]["missing_blocks"]], [2])


class TestTexLiteralSymbolCoverage(FormatConsistencyTestBase):
    def literal_book(self, *, lost=False):
        paragraph = "Growth is 30% for A & B, with a $5 price and an unchanged sentence."
        book = self.make_book(popo=[{"id": 1, "page": 1, "type": "text", "content": paragraph}])
        text = ("The actual paragraph was lost." if lost else
                "Growth is 30\\% for A \\& B, with a \\$5 price and an unchanged sentence.")
        (book / "tex/book.tex").write_text(
            "\\includegraphics{images/cover.jpg}\n" + text + "\n", encoding="utf-8")
        return book

    def test_literal_escaped_punctuation_is_present_in_actual_tex(self):
        result = self.call_book(self.literal_book())
        self.assertTrue(result["consistent"], result)
        self.assertEqual(result["formats"]["tex"]["missing_blocks"], [])

    def test_real_missing_paragraph_still_reported(self):
        result = self.call_book(self.literal_book(lost=True))
        self.assertFalse(result["consistent"])
        self.assertEqual([row["id"] for row in result["formats"]["tex"]["missing_blocks"]], [1])

    def test_font_symbols_and_literal_escapes_use_distinct_markers(self):
        body, _ = bca.format_tools._clean_tex(
            r"30\% \& \$5 \textasciitilde{} \textasciicircum{} \textbackslash{}")
        self.assertIn("30%", body)
        self.assertIn("&", body)
        self.assertIn("$5", body)
        self.assertIn("~", body)
        self.assertIn("^", body)

    def test_actual_comment_does_not_become_literal_percentage(self):
        body, _ = bca.format_tools._clean_tex("30\\% retained % omitted comment\nNext line")
        self.assertIn("30% retained", body)
        self.assertNotIn("omitted comment", body)
        self.assertIn("Next line", body)


class TestTexDiagonalArrowCoverage(FormatConsistencyTestBase):
    def arrow_book(self, *, missing=False, arrow="↘", command=r"\searrow"):
        content = f"Princeton University Press {arrow} Princeton and Oxford"
        book = self.make_book(popo=[{"id": 1, "page": 1, "type": "text", "content": content}])
        actual = "A different publisher line." if missing else f"Princeton University Press ${command}$ Princeton and Oxford"
        (book / 'tex/book.tex').write_text('\\includegraphics{images/cover.jpg}\n' + actual, encoding='utf-8')
        return book

    def test_actual_exported_arrows_preserve_reference_text(self):
        for arrow, command in [("↘", r"\searrow"), ("↗", r"\nearrow")]:
            result = self.call_book(self.arrow_book(arrow=arrow, command=command), {"formats": ["tex"]})
            self.assertTrue(result['consistent'], result)
            self.assertEqual(result['formats']['tex']['missing_blocks_total'], 0)

    def test_really_missing_publisher_remains_missing(self):
        result = self.call_book(self.arrow_book(missing=True), {"formats": ["tex"]})
        self.assertFalse(result['consistent'])
        self.assertEqual([row['id'] for row in result['formats']['tex']['missing_blocks']], [1])

    def test_unknown_command_with_arrow_prefix_is_not_guessed(self):
        for command in [r"\searrowPrinceton", r"\nearrowCustom"]:
            text = bca.format_tools._tex_math_text(command)
            self.assertNotIn('↘', text)
            self.assertNotIn('↗', text)


class HtmlSupNeedleTest(unittest.TestCase):
    def test_latex_and_html_sup_are_equivalent_but_real_missing_stays(self):
        from bca.format_tools import _coverage_needle
        source = "The solution seems obvious, $^{61}$ and it's the same solution."
        html_sup = "The solution seems obvious, <sup>61</sup> and it's the same solution."
        self.assertEqual(_coverage_needle(source), _coverage_needle(html_sup))
        self.assertNotEqual(
            _coverage_needle(source),
            _coverage_needle("A completely different paragraph that is absent."))
        from bca.format_tools import _check_text_coverage, _clean_md
        block = {"id": 297, "page": 136, "type": "text", "content": source}
        data = {"body": _clean_md(html_sup), "footnote_text": ""}
        self.assertEqual(_check_text_coverage([block], data), [])
        plain = html_sup.replace("<sup>61</sup>", "61")
        self.assertEqual(_check_text_coverage([block], {"body": plain, "footnote_text": ""}), [])


class TestTexHspaceUnwrap(unittest.TestCase):
    """C5-G5：T3 标题间距 \\hspace{…} 在 TeX 文本抽取里必须整段去掉，
    否则标题候选多出 "0.45em" 导致成批 missing_titles。"""

    def test_hspace_argument_removed(self):
        mod = bca.format_tools
        text = mod._tex_to_text("第一章\\\\hspace{0.45em}语义研究")
        self.assertEqual(mod.normalize(text), mod.normalize("第一章语义研究"))

    def test_title_regex_allows_hspace_group(self):
        from bca.format_tools import _TEX_TITLE_RE, _tex_to_text
        raw = "本章" + chr(92) + "chapter*{第一章" + chr(92) + "hspace{0.45em}现代思想的成年}"
        match = _TEX_TITLE_RE.search(raw)
        self.assertIsNotNone(match)
        self.assertEqual(bca.format_tools.normalize(_tex_to_text(match.group(1))),
                         bca.format_tools.normalize("第一章现代思想的成年"))
class TestFootnoteNeedleArtifacts(unittest.TestCase):
    """C6 脚注映射：\\* 转义工件与 \\textcircled{N} 圈码要在 needle/TeX 文本里对齐。"""

    def test_backslash_escape_removed_from_needle(self):
        mod = bca.format_tools
        needle = mod._footnote_needle("① \\* 这个符号表示不能成立。")
        self.assertNotIn("\\", needle)
        self.assertIn("*这个符号表示不能成立", needle)

    def test_textcircled_mapped_in_tex_text(self):
        mod = bca.format_tools
        text = mod._tex_to_text("\\textcircled{2} 这里的“他”")
        self.assertIn("②", text)

    def test_space_separated_note_number_is_not_part_of_needle(self):
        mod = bca.format_tools
        raw = "1 The candidacy presentation drawn up by Michel Foucault ends here"
        needle = mod._footnote_needle(raw)
        self.assertTrue(needle.startswith("thecandidacy"), needle)
        self.assertIn(needle, mod.normalize(
            "The candidacy presentation drawn up by Michel Foucault ends here"))
        self.assertEqual(mod._footnote_needle("2026 年出版的注文"),
                         mod.normalize("2026 年出版的注文")[:mod.FOOTNOTE_NEEDLE_LEN])
        self.assertTrue(mod._footnote_needle("1月出版的注文").startswith("1月"))
        self.assertIn(mod._footnote_needle("2 It was published by Editions Gallimard"),
                      mod.normalize("It was published by Editions Gallimard"))
        for text in ("100 页处的注文", "20 世纪 80 年代的注文", "12 3 月的注文",
                     "3 cm 厚度的注文", "2 mm 宽度的注文"):
            with self.subTest(text=text):
                self.assertEqual(mod._footnote_needle(text),
                                 mod.normalize(text)[:mod.FOOTNOTE_NEEDLE_LEN])

class CrossFormatNormalizationRound2Test(unittest.TestCase):
    """C5-G5 第二轮：罗马数字/短标题/无效 level/数学占比的归一与少报口径。"""

    def test_roman_numerals_folded(self):
        mod = bca.format_tools
        self.assertEqual(mod.normalize("阿伦特Ⅱ"), mod.normalize("阿伦特II"))
        self.assertEqual(mod.normalize("第Ⅻ章"), mod.normalize("第XII章"))

    def test_short_title_fuzzy_threshold(self):
        mod = bca.format_tools
        self.assertTrue(mod._title_hit(mod.normalize("人名索引"),
                                      [mod.normalize("人名索引①")]))

    def test_invalid_level_title_not_checked(self):
        mod = bca.format_tools
        blocks = [{"id": 1, "page": 2, "type": "title", "level": -1,
                   "content": "语言学教材"}]
        data = {"body": "", "title_candidates": []}
        self.assertEqual(mod._check_titles(blocks, data), [])

    def test_math_heavy_block_skipped_in_coverage(self):
        mod = bca.format_tools
        content = "$x+y=z$ $a^2+b^2=c^2$ $\\langle xi\\rangle$ $^{\\triangle}$"
        blocks = [{"id": 1, "page": 1, "type": "text", "content": content}]
        data = {"body": mod.normalize("无关正文"), "footnote_text": ""}
        self.assertEqual(mod._check_text_coverage(blocks, data), [])

class TestAngleBracketMathCaliber(unittest.TestCase):
    """2026-10-31：数学不等式里的 '<' '>' 不得被 _strip_tags 当 HTML 标签吞掉。

    math-stress 实测：gaoshu md 614K→361K 字符，一处吞 551 字符（含目标句），
    导致数学密集书 check_format 系统性误报。修法：_TAG_RE 只认"像标签"的片段
    + md 先剔数学段 + TeX 数学段角度符全角化（normalize 再折回半角）。
    """

    def setUp(self):
        import bca.format_tools as fmt
        self.fmt = fmt

    def test_strip_tags_keeps_plain_inequality(self):
        text = "当 a < b 且 c > d 时有结论"
        self.assertEqual(self.fmt._strip_tags(text), text)

    def test_clean_md_removes_math_keeps_text(self):
        out = self.fmt._clean_md("前文 $a<b>c$ 后文结论")
        self.assertIn("前文", out)
        self.assertIn("后文结论", out)
        self.assertNotIn("$", out)

    def test_clean_tex_keeps_text_around_inequality(self):
        body, _fn = self.fmt._clean_tex("前文 $a<b>c$ 后文结论。")
        self.assertIn("前文", body)
        self.assertIn("后文结论", body)

    def test_html_tags_still_stripped(self):
        out = self.fmt._strip_tags("<p>正文<sub>注</sub></p>")
        self.assertNotIn("<p>", out)
        self.assertNotIn("<sub>", out)
        self.assertIn("正文", out)


class CrossFormatMathAndCircledTest(unittest.TestCase):
    """C5-G5 第三轮：md/EPUB 数学段剔除、hspace 先剥离、圈码统一剔除。"""

    def test_md_math_source_removed(self):
        mod = bca.format_tools
        text = mod._clean_md("正文 $x+y$ 与 $$z$$ 结束")
        self.assertNotIn("$", text)
        self.assertIn("正文", text)

    def test_tex_hspace_removed_before_math_split(self):
        mod = bca.format_tools
        body, _fn = mod._clean_tex(
            chr(92) + "subsection*{02" + chr(92) + "hspace{0.45em}标题}")
        self.assertNotIn("0.45em", mod.normalize(body))

    def test_circled_markers_removed_in_normalize(self):
        mod = bca.format_tools
        self.assertEqual(mod.normalize("想法①与②"), mod.normalize("想法与"))


class CurrencyMathBoundaryTest(unittest.TestCase):
    def test_currency_does_not_hide_real_prose(self):
        paragraph = ("Perhaps a glaring income split, even if new wealth is concentrated at the very top, need not be cause for concern. "
                     "From the point of view of justice, what matters is really the fate of the disadvantaged: according to John Rawls's theory of justice, income inequalities can be justified if they benefit the less well off. "
                     "In the United States, however, the poor have gotten poorer: In November 2012, the U.S. Census Bureau reported that more than 16 percent of the U.S. population lived in poverty, including almost 20 percent of children (the highest level since 1993), up from 14.3 percent in 2009. $^{97}$ "
                     "And the poorest of the poor are even worse off: In 2011, extreme poverty in the United States, meaning the number of households living on less than $2 per day before government benefits, was double 1996 levels at 1.5 million households, including 2.8 million children. $^{98}$ "
                     "In short, the problem is not just that the superrich are getting richer but also that the poorest of the poor are getting poorer.")
        raw = "more than $50 million annually increased. " + paragraph
        cleaned = bca.format_tools._clean_md(raw)
        self.assertIn("Perhaps a glaring income split", cleaned)
        self.assertIn("less than $2 per day", cleaned)
        block = {"id": 126, "page": 53, "type": "text", "content": paragraph}
        self.assertEqual(bca.format_tools._check_text_coverage(
            [block], {"body": cleaned, "footnote_text": ""}), [])

    def test_currency_units_and_formula_boundaries(self):
        cleaned = bca.format_tools._clean_md(
            "$150,000 in income, $350,000 in net wealth, $400,000 a year, "
            "$1,600 a month, and $19,000, compared with $2.7 billion in assets. "
            "The formula is $2x^2+3x$. More prose follows.")
        self.assertIn("$150,000 in income", cleaned)
        self.assertIn("$350,000 in net wealth", cleaned)
        self.assertIn("$400,000 a year", cleaned)
        self.assertIn("$1,600 a month", cleaned)
        self.assertIn("$19,000, compared", cleaned)
        self.assertIn("$2.7 billion in assets", cleaned)
        self.assertNotIn("$2x^2+3x$", cleaned)
        self.assertIn("More prose follows", cleaned)


class EscapedCurrencyTexCoverageTest(unittest.TestCase):
    def test_real_tex_paragraph_is_not_hidden_by_currency_math_cleanup(self):
        content = ("The third cause of corruption is the low salaries of public officials. "
                   "China's President Xi Jinping makes an annual salary of roughly U.S. \\$19,000, "
                   "compared to U.S. President Barack Obama's \\$400,000 a year. "
                   "Former Prime Minister Wen Jiabao's similarly meager salary did not prevent his family members "
                   "from accumulating a hidden trove of wealth estimated at \\$2.7 billion. "
                   "Fallen political leader Bo Xilai had an official salary of \\$1,600 a month "
                   "but his family owned assets valued at \\$130 million. $^{59}$ Lower-level officials earn less.")
        raw_tex = ("The third cause of corruption is the low salaries of public officials. "
                   "China's President Xi Jinping makes an annual salary of roughly U.S. \\textbackslash{}$19,000, "
                   "compared to U.S. President Barack Obama's $400,000 a year. "
                   "Former Prime Minister Wen Jiabao's similarly meager salary did not prevent his family members "
                   "from accumulating a hidden trove of wealth estimated at \\textbackslash{}$2.7 billion. "
                   "Fallen political leader Bo Xilai had an official salary of $1,600 a month "
                   "but his family owned assets valued at \\textbackslash{}\\$130 million. 59 Lower-level officials earn less.")
        self.assertIn("The third cause of corruption", raw_tex)
        body, footnotes = bca.format_tools._clean_tex(raw_tex)
        self.assertIn("1,600 a month", body)
        block = {"id": 295, "page": 135, "type": "text", "content": content}
        self.assertEqual(bca.format_tools._check_text_coverage(
            [block], {"body": body, "footnote_text": footnotes}), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
