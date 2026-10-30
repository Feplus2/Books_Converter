#!/usr/bin/env python3
"""test_bca_format_tools.py —— BCA 三格式一致性工具 check_format_consistency 回归测试。

合成书（tempfile + zipfile 手搓 EPUB + md/tex）覆盖：
  - 全一致 -> consistent=true；
  - EPUB 少一条 page_footnote（md/tex 有）-> footnotes.epub.missing_total≥1；
  - md 少一个 popo 文本块 -> md.missing_blocks 命中；
  - EPUB 少一个 title（nav + 标题标签都没有）-> missing_titles 命中；
  - 封面只有 md/tex 有 -> cover.consistent=false；
  - 某格式文件缺失 -> 该格式 error、consistent=false 但不抛；
  - max_samples 截断（12 条缺失 -> total=12，samples≤max_samples）；
  - min_block_chars / include_* / formats 子集 / 默认参数 / 未知格式。
末尾真实只读集成（目录不存在自动 skipTest）：
  - baci live-002：EPUB 缺前页 7 条 page_footnote（P5 证据），md/tex 齐全；
  - born / defend live-003：冒烟（三格式可读、脚注齐全、封面一致）；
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
               drop_md=False, drop_tex=False):
    base = root / name
    base.mkdir(parents=True)
    blocks = popo if popo is not None else BASE_POPO
    write_json(base / "popo_blocks.json", blocks)
    write_json(base / "structure.json", {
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


class TestToolContract(FormatConsistencyTestBase):

    def test_registered(self):
        self.assertIn(EXPECTED_TOOL, TOOLS)
        spec = TOOLS[EXPECTED_TOOL]
        self.assertEqual(tuple(spec.tags), ("format", "read"))
        self.assertTrue(spec.summary)
        self.assertTrue(spec.params)
        self.assertTrue(spec.returns)
        # 独立工具：不接受 mode/action 之类分派参数，也不接受 compare_epub_text 的参数
        self.assertNotIn("mode", spec.params)
        self.assertNotIn("before", spec.params)

    def test_dispatch_params_rejected(self):
        book = self.make_book()
        for params in ({"mode": "consistency"}, {"before": "a.epub"}):
            with self.subTest(params=params):
                result = self.run_tool(book, params)
                self.assertFalse(result["ok"])
                self.assertIn("未知参数", result["error"])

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
        for name in ("epub", "md", "tex"):
            self.assertTrue(result["cover"][name]["present"], name)
        self.assertIn("近似", result["note"])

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
        self.assertFalse(cover["epub"]["present"])
        self.assertTrue(cover["md"]["present"])
        self.assertTrue(cover["tex"]["present"])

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
        self.assertEqual(set(result["cover"]), {"checked", "consistent", "epub", "md"})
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


if __name__ == "__main__":
    unittest.main(verbosity=2)
