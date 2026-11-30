#!/usr/bin/env python3
"""test_bca_epub_tools.py —— BCA EPUB 层只读工具回归测试（第 5 场工具治理后）。

合成小 EPUB（zipfile 手搓，不依赖 ebooklib）覆盖：
  - epub_inspect(mode=locate)：块找到/找不到/过短不判/页级 missing/query 命中/
    nav_matches/默认与显式路径；
  - compare_epub_text（独立工具，不并进三格式一致性）：
    真丢失(real_loss)/段落合并位移(boundary)/合法新增(real_added)/
    默认前后路径/max_samples 截断/同版零差异。
末尾是真实 baci 只读集成（目录不存在自动 skipTest）：
  - epub_inspect(mode=locate, block_ids=[1490]) found=true（P1 篇标题在产物里能找到）；
  - epub_inspect(mode=locate, pages=[9]) 有 missing（P5：page_footnote 被 convert 丢弃）；
  - epub_inspect(mode=locate, query='$^{①}$') 有命中（P3a：残留标记）；
  - compare_epub_text(round1 归档旧 EPUB -> bca-live-001 当前 EPUB) content_preserved=true；
  - 调用前后 EPUB / popo_blocks 哈希不变（只读）。

运行：
  $env:PYTHONIOENCODING='utf-8'; .venv/Scripts/python.exe tests/test_bca_epub_tools.py
"""

import hashlib
import html
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

import bca.epub_read_tools  # noqa: E402,F401  —— import 即通过 @tool 注册
from bca.context import BcaContext  # noqa: E402
from bca.registry import TOOLS, call_tool  # noqa: E402


EXPECTED_TOOLS = {"epub_inspect", "compare_epub_text"}

CONTAINER_XML = (
    '<?xml version="1.0" encoding="utf-8"?>'
    '<container version="1.0" '
    'xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
    '<rootfiles><rootfile full-path="EPUB/content.opf" '
    'media-type="application/oebps-package+xml"/></rootfiles></container>'
)


# ---------------------------------------------------------------------------
# 合成 EPUB 小工具
# ---------------------------------------------------------------------------

def write_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")


def xhtml_page(body_html, title="page"):
    return (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<html xmlns="http://www.w3.org/1999/xhtml"><head><title>{}</title></head>'
        '<body>{}</body></html>'
    ).format(html.escape(title), body_html)


def nav_xhtml(entries):
    items = "".join(
        '<li><a href="{}">{}</a></li>'.format(
            html.escape(href, quote=True), html.escape(title))
        for title, href in entries)
    return xhtml_page('<nav epub:type="toc"><ol>{}</ol></nav>'.format(items),
                      title="nav")


def build_epub(path, files):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(str(path), "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("mimetype", "application/epub+zip")
        zf.writestr("META-INF/container.xml", CONTAINER_XML)
        for name, content in files.items():
            zf.writestr(name, content)
    return path


def text_epub(path, paragraphs, nav=None):
    """一版正文 EPUB：每段一个 <p>；nav 可选。"""
    body = "".join("<p>{}</p>".format(html.escape(p)) for p in paragraphs)
    files = {"EPUB/chap1.xhtml": xhtml_page(body)}
    if nav:
        files["EPUB/nav.xhtml"] = nav_xhtml(nav)
    return build_epub(path, files)


def build_locate_book(root):
    """合成一本可定位的小书：workdir/popo_blocks.json + workdir/epub/book.epub。"""
    book = root / "book"
    (book / "epub").mkdir(parents=True)
    epub_path = book / "epub" / "book.epub"
    build_epub(epub_path, {
        "EPUB/nav.xhtml": nav_xhtml([
            ("第一章 起点", "chap1.xhtml"),
            ("第二章 幻影标题", "chap2.xhtml"),
        ]),
        "EPUB/chap1.xhtml": xhtml_page(
            "<h1>第一章 起点</h1>"
            "<p>第二段：完整的正文段落，用于定位测试。</p>"),
        "EPUB/chap2.xhtml": xhtml_page(
            "<p>第三章的正文，幻影标题在块表里凭空多出。</p>"),
    })
    popo_blocks = [
        {"id": 1, "page": 1, "type": "title", "content": "第一章 起点",
         "level": 1, "title_level": 1},
        {"id": 2, "page": 1, "type": "text",
         "content": "第二段：完整的正文段落，用于定位测试。", "level": -1},
        {"id": 3, "page": 2, "type": "text",
         "content": "第三章的正文，幻影标题在块表里凭空多出。", "level": -1},
        {"id": 4, "page": 2, "type": "text",
         "content": "这一段在 EPUB 里被 convert 丢掉了。", "level": -1},
        {"id": 5, "page": 2, "type": "page_footnote", "content": "①很短",
         "level": -1},
        {"id": 6, "page": 2, "type": "title", "content": "第二章 幻影标题",
         "level": 1, "title_level": 1},
    ]
    write_json(book / "popo_blocks.json", popo_blocks)
    return book, epub_path


# ---------------------------------------------------------------------------
# 1. 注册/契约
# ---------------------------------------------------------------------------

class TestEpubToolsContract(unittest.TestCase):

    def test_two_tools_registered(self):
        missing = sorted(EXPECTED_TOOLS - set(TOOLS))
        self.assertEqual(missing, [], "缺工具: {}".format(missing))
        tags = {"epub_inspect": ("epub", "render", "read"),
                "compare_epub_text": ("epub", "read")}
        for name in EXPECTED_TOOLS:
            spec = TOOLS[name]
            self.assertEqual(tuple(spec.tags), tags[name])
            self.assertTrue(spec.summary)
            self.assertTrue(spec.params)
            self.assertTrue(spec.returns)

    def test_mode_dispatch_contract(self):
        spec = TOOLS["epub_inspect"]
        self.assertIn("mode", spec.params)
        self.assertEqual(spec.params["mode"].get("enum"),
                         ["nav", "validate", "locate", "read"])
        compare = TOOLS["compare_epub_text"]
        for param in ("before", "after", "max_samples"):
            self.assertIn(param, compare.params)

    def test_epub_inspect_rejects_locate_params_for_nav(self):
        with tempfile.TemporaryDirectory() as tmp:
            ctx = BcaContext(tmp, run_dir=Path(tmp) / "run")
            result = call_tool("epub_inspect", {"mode": "nav", "block_ids": [1]},
                               ctx)
        self.assertFalse(result["ok"])
        self.assertIn("block_ids", result["error"])
        self.assertFalse(result["ok"])
        self.assertIn("block_ids", result["error"])


# ---------------------------------------------------------------------------
# 2. epub_locate（合成 fixture）
# ---------------------------------------------------------------------------

class TestEpubLocate(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.TemporaryDirectory()
        cls.root = Path(cls._tmpdir.name)
        cls.book, cls.epub_path = build_locate_book(cls.root)
        cls.ctx = BcaContext(cls.book, run_dir=cls.root / "run")

    @classmethod
    def tearDownClass(cls):
        cls._tmpdir.cleanup()

    def call(self, params):
        payload = dict(params or {})
        payload.setdefault("mode", "locate")
        return call_tool("epub_inspect", payload, self.ctx)

    def test_locate_block_ids_found_missing_too_short(self):
        result = self.call({"block_ids": [1, 4, 5]})
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(Path(result["epub"]).resolve(), self.epub_path.resolve())
        blocks = {entry["block_id"]: entry for entry in result["blocks"]}
        self.assertEqual(set(blocks), {1, 4, 5})

        found = blocks[1]
        self.assertTrue(found["found"])
        self.assertIn("EPUB/chap1.xhtml", found["files"])
        self.assertIn("第一章 起点", found["content_snippet"])

        missing = blocks[4]
        self.assertFalse(missing["found"])
        self.assertEqual(missing["files"], [])

        too_short = blocks[5]
        self.assertIsNone(too_short["found"])
        self.assertEqual(too_short["note"], "too_short")

        self.assertEqual(result["summary"], {
            "requested_blocks": 3,
            "found_blocks": 1,
            "missing_blocks": 1,
            "requested_pages": 0,
        })

    def test_locate_pages_reports_missing(self):
        result = self.call({"pages": [1, 2]})
        self.assertTrue(result["ok"], result.get("error"))
        page1, page2 = result["pages"]
        self.assertEqual(page1["page"], 1)
        self.assertEqual(page1["blocks_total"], 2)
        self.assertTrue(page1["found"])
        self.assertEqual(page1["missing"], [])

        self.assertEqual(page2["page"], 2)
        self.assertEqual(page2["blocks_total"], 4)
        self.assertFalse(page2["found"])
        self.assertEqual([item["block_id"] for item in page2["missing"]], [4])
        self.assertEqual(page2["missing"][0]["type"], "text")
        self.assertIn("EPUB/chap2.xhtml", page2["files"])
        self.assertEqual(result["summary"]["requested_pages"], 2)
        # blocks 列表按页去重汇总
        self.assertEqual({entry["block_id"] for entry in result["blocks"]},
                         {1, 2, 3, 4, 5, 6})

    def test_locate_query_hits(self):
        result = self.call({"query": "幻影标题"})
        self.assertTrue(result["ok"], result.get("error"))
        files = [hit["file"] for hit in result["query_hits"]]
        self.assertIn("EPUB/chap2.xhtml", files)
        self.assertIn("EPUB/nav.xhtml", files)
        for hit in result["query_hits"]:
            self.assertLessEqual(len(hit["snippet"]), 120)

    def test_locate_query_no_hit(self):
        result = self.call({"query": "不存在的词组"})
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(result["query_hits"], [])
        self.assertEqual(result["summary"]["requested_blocks"], 0)

    def test_locate_nav_matches_for_title_block(self):
        result = self.call({"block_ids": [6]})
        self.assertTrue(result["ok"], result.get("error"))
        entry = result["blocks"][0]
        self.assertTrue(entry["found"])  # 在 nav.xhtml 里能找到
        self.assertIn(
            {"title": "第二章 幻影标题", "href": "chap2.xhtml"},
            entry["nav_matches"])

    def test_locate_short_title_has_no_nav_match(self):
        result = self.call({"block_ids": [1]})  # "第一章 起点" 归一后 5 字 < 6
        entry = result["blocks"][0]
        self.assertEqual(entry["nav_matches"], [])

    def test_locate_requires_filter(self):
        result = self.call({})
        self.assertFalse(result["ok"])
        self.assertIn("至少需要一个过滤条件", result["error"])

    def test_locate_explicit_epub_path(self):
        result = self.call({"block_ids": [1], "epub_path": str(self.epub_path)})
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(Path(result["epub"]).resolve(),
                         self.epub_path.resolve())

    def test_locate_bad_epub_path(self):
        result = self.call({"block_ids": [1], "epub_path": "Z:/no/such/book.epub"})
        self.assertFalse(result["ok"])
        self.assertIn("文件不存在", result["error"])

    def test_locate_block_id_not_in_popo(self):
        result = self.call({"block_ids": [999]})
        self.assertTrue(result["ok"], result.get("error"))
        entry = result["blocks"][0]
        self.assertFalse(entry["found"])
        self.assertEqual(entry["note"], "block_not_in_popo")
        self.assertEqual(result["summary"]["missing_blocks"], 1)

    def test_locate_bad_param_type(self):
        result = self.call({"block_ids": "1"})
        self.assertFalse(result["ok"])
        self.assertIn("block_ids", result["error"])
        self.assertIn("整数列表", result["error"])


# ---------------------------------------------------------------------------
# 3. compare_epub_text（合成 fixture）
# ---------------------------------------------------------------------------

class TestCompareEpubText(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.TemporaryDirectory()
        cls.root = Path(cls._tmpdir.name)

    @classmethod
    def tearDownClass(cls):
        cls._tmpdir.cleanup()

    def make_ctx(self, name):
        book = self.root / name / "book"
        book.mkdir(parents=True)
        return BcaContext(book, run_dir=self.root / name / "run"), book

    def call(self, ctx, params):
        return call_tool("compare_epub_text", params or {}, ctx)

    def test_real_loss_detected(self):
        ctx, book = self.make_ctx("loss")
        before = book / "before.epub"
        after = book / "after.epub"
        text_epub(before, ["甲段内容一", "乙段内容二", "丙段内容三"])
        text_epub(after, ["甲段内容一", "乙段内容二"])
        result = self.call(ctx, {"before": str(before), "after": str(after)})
        self.assertTrue(result["ok"], result.get("error"))
        self.assertFalse(result["content_preserved"])
        self.assertEqual(result["real_loss_total"], 1)
        self.assertIn("丙段内容三", result["real_loss"][0])
        self.assertEqual(result["missing_paragraphs_total"], 1)
        missing = result["missing_paragraphs"][0]
        self.assertEqual(missing["reason"], "real_loss")
        self.assertEqual(result["paragraphs_before"], 3)
        self.assertEqual(result["paragraphs_after"], 2)
        self.assertGreater(result["missing_5grams"], 0)
        self.assertIn("口径", result["note"])

    def test_display_change_not_counted_as_loss(self):
        """P3b：^{26} → <sup>26</sup> 只改显示形态，不算内容丢失（第三阶段 defend 实测）。"""
        ctx, book = self.make_ctx("display")
        before = book / "before.epub"
        after = book / "after.epub"
        text_epub(before, [
            "Or do we have to say that domination is a continued form of war?^{26}",
            "另一段正文",
        ])
        text_epub(after, [
            "Or do we have to say that domination is a continued form of war? 26",
            "另一段正文",
        ])
        result = self.call(ctx, {"before": str(before), "after": str(after)})
        self.assertTrue(result["ok"], result.get("error"))
        self.assertTrue(result["content_preserved"])
        self.assertEqual(result["real_loss"], [])
        self.assertEqual(result["real_loss_total"], 0)
        self.assertEqual(result["display_changes_total"], 1)
        self.assertEqual(result["display_changes"][0]["ratio"] >= 0.90, True)
        self.assertEqual(result["missing_paragraphs"][0]["reason"], "display_change")

    def test_boundary_merge_not_counted_as_loss(self):
        ctx, book = self.make_ctx("merge")
        before = book / "before.epub"
        after = book / "after.epub"
        text_epub(before, ["长段落A前半部分内容", "长段落A后半部分内容"])
        text_epub(after, ["长段落A前半部分内容长段落A后半部分内容"])
        result = self.call(ctx, {"before": str(before), "after": str(after)})
        self.assertTrue(result["ok"], result.get("error"))
        self.assertTrue(result["content_preserved"])
        self.assertEqual(result["real_loss"], [])
        reasons = {item["reason"] for item in result["missing_paragraphs"]}
        self.assertEqual(reasons, {"boundary"})
        self.assertEqual(result["missing_paragraphs_total"], 2)
        self.assertEqual(result["added_paragraphs_total"], 1)
        self.assertEqual(result["added_paragraphs"][0]["reason"], "boundary")

    def test_added_recovery_not_counted_as_loss(self):
        ctx, book = self.make_ctx("added")
        before = book / "before.epub"
        after = book / "after.epub"
        text_epub(before, ["一段正文"])
        text_epub(after, ["一段正文", "从 Stage1 原样恢复的段落"])
        result = self.call(ctx, {"before": str(before), "after": str(after)})
        self.assertTrue(result["ok"], result.get("error"))
        self.assertTrue(result["content_preserved"])
        self.assertEqual(result["added_paragraphs_total"], 1)
        self.assertEqual(result["added_paragraphs"][0]["reason"], "real_added")
        self.assertEqual(result["missing_paragraphs_total"], 0)

    def test_mathml_annotation_ignored_in_compare(self):
        """MathML <annotation>（LaTeX 源码副本，阅读器不显示）不参与正文比较（FIXLOG 120）。

        旧口径会把 after 的 annotation 当新增正文，数学书出现假 missing/added；
        修复后：只差 annotation 的两版应判内容完全一致。
        """
        ctx, book = self.make_ctx("annotation")
        before = book / "before.epub"
        after = book / "after.epub"
        math_no_ann = (
            '<math xmlns="http://www.w3.org/1998/Math/MathML">'
            '<mrow><mi>x</mi><mo>=</mo><mn>1</mn></mrow></math>')
        math_ann = (
            '<math xmlns="http://www.w3.org/1998/Math/MathML">'
            '<mrow><mi>x</mi><mo>=</mo><mn>1</mn></mrow>'
            '<annotation encoding="application/x-tex">x = \\frac{1}{2}</annotation>'
            '</math>')
        build_epub(before, {"EPUB/chap1.xhtml": xhtml_page(
            "<p>公式前正文{}</p><p>公式后正文</p>".format(math_no_ann))})
        build_epub(after, {"EPUB/chap1.xhtml": xhtml_page(
            "<p>公式前正文{}</p><p>公式后正文</p>".format(math_ann))})
        result = self.call(ctx, {"before": str(before), "after": str(after)})
        self.assertTrue(result["ok"], result.get("error"))
        self.assertTrue(result["content_preserved"], result.get("real_loss"))
        self.assertEqual(result["real_loss_total"], 0)
        self.assertEqual(result["added_paragraphs_total"], 0)
        self.assertEqual(result["missing_5grams"], 0)
        self.assertEqual(result["added_5grams"], 0)
        self.assertEqual(result["chars_before"], result["chars_after"])
        self.assertIn("annotation", result["note"])

    def test_same_epub_zero_diff(self):
        ctx, book = self.make_ctx("same")
        epub = book / "same.epub"
        text_epub(epub, ["甲段内容一", "乙段内容二"])
        result = self.call(ctx, {"before": str(epub), "after": str(epub)})
        self.assertTrue(result["ok"], result.get("error"))
        self.assertTrue(result["content_preserved"])
        self.assertEqual(result["missing_paragraphs_total"], 0)
        self.assertEqual(result["added_paragraphs_total"], 0)
        self.assertEqual(result["missing_5grams"], 0)
        self.assertEqual(result["added_5grams"], 0)
        self.assertEqual(result["chars_before"], result["chars_after"])

    def test_default_before_after_paths(self):
        ctx, book = self.make_ctx("defaults")
        archive_dir = ctx.archive_dir / "epub_20200101-000000"
        archive_dir.mkdir(parents=True)
        old = archive_dir / "old.epub"
        new = book / "epub" / "new.epub"
        text_epub(old, ["相同段落一", "相同段落二"], nav=[("第一章", "chap1.xhtml")])
        text_epub(new, ["相同段落一", "相同段落二"], nav=[("第一章", "chap1.xhtml")])
        result = self.call(ctx, {})
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(Path(result["before"]).resolve(), old.resolve())
        self.assertEqual(Path(result["after"]).resolve(), new.resolve())
        self.assertTrue(result["content_preserved"])

    def test_max_samples_truncates_samples(self):
        ctx, book = self.make_ctx("samples")
        before = book / "before.epub"
        after = book / "after.epub"
        paragraphs = ["第{:02d}段独立内容".format(i) for i in range(30)]
        text_epub(before, paragraphs)
        text_epub(after, [])
        result = self.call(ctx, {"before": str(before), "after": str(after),
                                 "max_samples": 5})
        self.assertTrue(result["ok"], result.get("error"))
        self.assertFalse(result["content_preserved"])
        self.assertEqual(result["missing_paragraphs_total"], 30)
        self.assertLessEqual(len(result["missing_paragraphs"]), 5)
        self.assertLessEqual(len(result["real_loss"]), 5)
        self.assertEqual(result["real_loss_total"], 30)
        self.assertLessEqual(len(result["missing_5gram_samples"]), 5)

    def test_missing_before_path_is_readable_error(self):
        ctx, _book = self.make_ctx("badpath")
        result = self.call(ctx, {"before": "Z:/no/such/old.epub"})
        self.assertFalse(result["ok"])
        self.assertIn("文件不存在", result["error"])

    def test_bad_max_samples_rejected(self):
        ctx, book = self.make_ctx("badmax")
        epub = book / "x.epub"
        text_epub(epub, ["一段正文"])
        result = self.call(ctx, {"before": str(epub), "after": str(epub),
                                 "max_samples": 0})
        self.assertFalse(result["ok"])
        self.assertIn("max_samples", result["error"])
        self.assertIn("不能小于", result["error"])


# ---------------------------------------------------------------------------
# 4. 真实 baci 只读集成（目录不存在自动 skipTest）
# ---------------------------------------------------------------------------

BACI_RUN = REPO_ROOT / "_regress" / "agent-runs" / "bca-live-001"
BACI_BOOK = BACI_RUN / "baci"


class TestBaciEpubRealEvidence(unittest.TestCase):
    """用真实 baci 产物验证 P5/P3a 取证链与改前/改后内容不丢（只读）。"""

    @classmethod
    def setUpClass(cls):
        if not BACI_BOOK.is_dir():
            raise unittest.SkipTest("baci 真实产物不存在: {}".format(BACI_BOOK))
        cls.ctx = BcaContext(BACI_BOOK, run_dir=BACI_RUN)
        epub_dir = BACI_BOOK / "epub"
        epubs = sorted(epub_dir.glob("*.epub")) if epub_dir.is_dir() else []
        if not epubs:
            raise unittest.SkipTest("baci EPUB 不存在: {}".format(epub_dir))

    @staticmethod
    def latest_archive_epub():
        directories = sorted((BACI_RUN / "archive").glob("epub_*"))
        for directory in reversed(directories):
            files = sorted(directory.glob("*.epub"))
            if files:
                return files[0].resolve()
        return None

    def test_locate_p1_part_title_found(self):
        result = call_tool("epub_inspect", {"mode": "locate", "block_ids": [1490]}, self.ctx)
        self.assertTrue(result["ok"], result.get("error"))
        entry = result["blocks"][0]
        self.assertEqual(entry["block_id"], 1490)
        self.assertTrue(entry["found"])
        self.assertTrue(entry["files"])
        self.assertIn("第二部分", entry["content_snippet"])
        self.assertEqual(result["summary"]["found_blocks"], 1)

    def test_locate_p9_missing_footnote_is_p5_evidence(self):
        result = call_tool("epub_inspect", {"mode": "locate", "pages": [9]}, self.ctx)
        self.assertTrue(result["ok"], result.get("error"))
        page = result["pages"][0]
        self.assertEqual(page["page"], 9)
        self.assertGreaterEqual(page["blocks_total"], 4)
        self.assertFalse(page["found"])
        missing_ids = [item["block_id"] for item in page["missing"]]
        self.assertIn(65, missing_ids)               # page_footnote 块被 convert 丢失
        footnote = next(item for item in page["missing"] if item["block_id"] == 65)
        self.assertEqual(footnote["type"], "page_footnote")
        self.assertIn("中国经验解析", footnote["content_snippet"])

    def test_query_residue_marker_is_p3a_evidence(self):
        result = call_tool("epub_inspect", {"mode": "locate", "query": "$^{①}$"}, self.ctx)
        self.assertTrue(result["ok"], result.get("error"))
        self.assertGreaterEqual(len(result["query_hits"]), 1)
        for hit in result["query_hits"]:
            self.assertLessEqual(len(hit["snippet"]), 120)
        self.assertTrue(result["query_hits"][0]["file"].endswith(".xhtml"))

    def test_compare_round1_render_preserves_content(self):
        before = self.latest_archive_epub()
        self.assertIsNotNone(before, "找不到 archive/epub_* 归档 EPUB")
        result = call_tool("compare_epub_text",
                           {"before": str(before), "max_samples": 10}, self.ctx)
        self.assertTrue(result["ok"], result.get("error"))
        self.assertTrue(result["content_preserved"], result.get("real_loss"))
        self.assertEqual(result["real_loss"], [])
        self.assertEqual(result["real_loss_total"], 0)
        self.assertGreater(result["paragraphs_before"], 2000)
        self.assertLess(abs(result["chars_before"] - result["chars_after"]), 1000)
        for item in result["missing_paragraphs"]:
            self.assertEqual(item["reason"], "boundary")

    def test_compare_default_paths(self):
        result = call_tool("compare_epub_text", {}, self.ctx)
        self.assertTrue(result["ok"], result.get("error"))
        self.assertIn("archive", result["before"])
        self.assertTrue(result["after"].endswith(".epub"))
        self.assertTrue(result["content_preserved"])

    def test_epub_tools_do_not_modify_files(self):
        before_epub = self.latest_archive_epub()
        after_epub = sorted((BACI_BOOK / "epub").glob("*.epub"))[0].resolve()
        watch = [before_epub, after_epub, BACI_BOOK / "popo_blocks.json"]
        before_hashes = {str(p): hashlib.sha256(p.read_bytes()).hexdigest()
                         for p in watch if p is not None}
        call_tool("epub_inspect", {"mode": "locate", "block_ids": [1490]}, self.ctx)
        call_tool("epub_inspect", {"mode": "locate", "pages": [9]}, self.ctx)
        call_tool("epub_inspect", {"mode": "locate", "query": "$^{①}$"}, self.ctx)
        call_tool("compare_epub_text",
                  {"before": str(before_epub), "after": str(after_epub)}, self.ctx)
        after_hashes = {str(p): hashlib.sha256(p.read_bytes()).hexdigest()
                        for p in watch if p is not None}
        self.assertEqual(before_hashes, after_hashes)


class TestCompareInsertedRunningHead(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def make_ctx(self, name):
        book = self.root / name / "book"
        book.mkdir(parents=True)
        return BcaContext(book, run_dir=self.root / name / "run"), book

    def test_original_character_sequence_with_header_is_not_loss(self):
        ctx, book = self.make_ctx("running-head")
        first = "一年生もすっかり学校になれて、それぞれなかよしをつくったり、おねえさまをもったりして、"
        second = "無邪気ななかにも、少女らしい競争心をはたらかせ、繊細な感情のもつれもおこるようになった。"
        before = book / "before.epub"
        after = book / "after.epub"
        text_epub(before, [first + second])
        text_epub(after, [first + "乙女の港" + second])
        result = call_tool("compare_epub_text", {"before": str(before), "after": str(after)}, ctx)
        self.assertTrue(result["ok"], result.get("error"))
        self.assertTrue(result["content_preserved"], result)
        self.assertEqual(result["real_loss_total"], 0)
        self.assertEqual(result["missing_paragraphs"][0]["reason"], "boundary")

    def test_real_suffix_deletion_still_fails(self):
        ctx, book = self.make_ctx("running-head-loss")
        first = "一年生もすっかり学校になれて、それぞれなかよしをつくったり、おねえさまをもったりして、"
        second = "無邪気ななかにも、少女らしい競争心をはたらかせ、繊細な感情のもつれもおこるようになった。"
        before = book / "before.epub"
        after = book / "after.epub"
        text_epub(before, [first + second])
        text_epub(after, [first + "乙女の港"])
        result = call_tool("compare_epub_text", {"before": str(before), "after": str(after)}, ctx)
        self.assertTrue(result["ok"], result.get("error"))
        self.assertFalse(result["content_preserved"])
        self.assertEqual(result["real_loss_total"], 1)


    def test_header_as_separate_paragraph_does_not_hide_original_text(self):
        ctx, book = self.make_ctx("running-head-split")
        first = "一年生もすっかり学校になれて、それぞれなかよしをつくったり、おねえさまをもったりして、"
        second = "無邪気ななかにも、少女らしい競争心をはたらかせ、繊細な感情のもつれもおこるようになった。"
        before = book / "before.epub"
        after = book / "after.epub"
        text_epub(before, [first + second])
        text_epub(after, [first, "乙女の港", second])
        result = call_tool("compare_epub_text", {"before": str(before), "after": str(after)}, ctx)
        self.assertTrue(result["ok"], result.get("error"))
        self.assertTrue(result["content_preserved"], result)
        self.assertEqual(result["real_loss_total"], 0)
        self.assertEqual(result["missing_paragraphs"][0]["reason"], "boundary")


    def test_replaced_sentence_is_not_boundary(self):
        ctx, book = self.make_ctx("replaced-sentence")
        before = book / "before.epub"
        after = book / "after.epub"
        text_epub(before, ["研究必须专门校勘善本，不能随意删掉原句。"])
        text_epub(after, ["研究必须专门核对拓片，不能随意删掉原句。",
                          "另一段也提到校勘善本，旧词仍出现于书中。"])
        result = call_tool("compare_epub_text", {"before": str(before), "after": str(after)}, ctx)
        self.assertTrue(result["ok"], result.get("error"))
        self.assertFalse(result["content_preserved"], result)
        self.assertEqual(result["real_loss_total"], 1)

    def test_reordered_paragraphs_are_not_boundary(self):
        ctx, book = self.make_ctx("reordered-paragraphs")
        before = book / "before.epub"
        after = book / "after.epub"
        text_epub(before, ["第一段完整保留原句内容，后面还有第二段。"])
        text_epub(after, ["后面还有第二段。", "第一段完整保留原句内容，"])
        result = call_tool("compare_epub_text", {"before": str(before), "after": str(after)}, ctx)
        self.assertTrue(result["ok"], result.get("error"))
        self.assertFalse(result["content_preserved"], result)
        self.assertEqual(result["real_loss_total"], 1)


    def test_tail_replacement_with_old_words_next_block_is_not_boundary(self):
        prefix = "版本目录学和史学根本就是两种学问，做史料研究的人不必专门去"
        for old_tail, new_tail in (("校勘善本", "核对拓片"),
                                   ("版本校勘善本", "重新核对拓片"),
                                   ("专门校勘善本", "改查出土拓片")):
            with self.subTest(old_tail=old_tail):
                ctx, book = self.make_ctx("tail-replacement-" + old_tail)
                before = book / "before.epub"
                after = book / "after.epub"
                text_epub(before, [prefix + old_tail])
                text_epub(after, [prefix + new_tail,
                                  "有人曾经说过，" + old_tail + "这件事并不轻松。"])
                result = call_tool("compare_epub_text", {
                    "before": str(before), "after": str(after)}, ctx)
                self.assertTrue(result["ok"], result.get("error"))
                self.assertFalse(result["content_preserved"], result)
                self.assertEqual(result["real_loss_total"], 1)

    def test_unpunctuated_neighbor_prefix_cannot_hide_tail_replacement(self):
        original = "版本目录学和史学根本就是两种学问，做史料研究的人不必专门去校勘善本"
        changed = "版本目录学和史学根本就是两种学问，做史料研究的人不必专门去核对拓片"
        for prefix in ("有人曾经说过", "由此可知"):
            with self.subTest(prefix=prefix):
                ctx, book = self.make_ctx("unpunctuated-neighbor-" + prefix)
                before = book / "before.epub"
                after = book / "after.epub"
                text_epub(before, [original])
                text_epub(after, [changed, prefix + "校勘善本这件事并不轻松。"])
                result = call_tool("compare_epub_text", {
                    "before": str(before), "after": str(after)}, ctx)
                self.assertTrue(result["ok"], result.get("error"))
                self.assertFalse(result["content_preserved"], result)
                self.assertEqual(result["real_loss_total"], 1)

    def test_duplicate_marker_collapse_is_display_change(self):
        ctx, book = self.make_ctx("duplicate-marker")
        original = "③③罗世烈：《墨家的专制主义》，载《四川大学学报》（哲学社会科学版）1999年第5期。"
        collapsed = original[1:]
        before = book / "before.epub"
        after = book / "after.epub"
        text_epub(before, [original])
        text_epub(after, [collapsed])
        result = call_tool("compare_epub_text", {"before": str(before), "after": str(after)}, ctx)
        self.assertTrue(result["ok"], result.get("error"))
        self.assertTrue(result["content_preserved"], result)
        self.assertEqual(result["display_changes_total"], 1)

    def test_deleting_text_after_duplicate_is_not_duplicate_fold(self):
        ctx, book = self.make_ctx("not-duplicate-fold")
        before = book / "before.epub"
        after = book / "after.epub"
        text_epub(before, ["③③罗世烈"])
        text_epub(after, ["③"])
        result = call_tool("compare_epub_text", {"before": str(before), "after": str(after)}, ctx)
        self.assertTrue(result["ok"], result.get("error"))
        self.assertFalse(result["content_preserved"], result)
        self.assertEqual(result["real_loss_total"], 1)

    def test_punctuation_and_superscript_are_display_change(self):
        ctx, book = self.make_ctx("punctuation-display")
        before = book / "before.epub"
        after = book / "after.epub"
        text_epub(before, ["この本について（村松定孝）^{26}"])
        text_epub(after, ["この本について(村松定孝), 26"])
        result = call_tool("compare_epub_text", {"before": str(before), "after": str(after)}, ctx)
        self.assertTrue(result["ok"], result.get("error"))
        self.assertTrue(result["content_preserved"], result)
        self.assertEqual(result["real_loss_total"], 0)
        self.assertEqual(result["display_changes_total"], 1)

    def test_short_original_split_across_header_is_boundary(self):
        ctx, book = self.make_ctx("short-split")
        original = "因此，秦汉史研究的史料基本上不太依靠所谓的珍本、善本、孤本、稿本这一类的文献，除非专门做版本校勘，而且版本目录学和史学根本就是两种学问。"
        before = book / "before.epub"
        after = book / "after.epub"
        text_epub(before, [original])
        text_epub(after, [original[:40], "秦汉史研究", original[40:]])
        result = call_tool("compare_epub_text", {"before": str(before), "after": str(after)}, ctx)
        self.assertTrue(result["ok"], result.get("error"))
        self.assertTrue(result["content_preserved"], result)
        self.assertEqual(result["real_loss_total"], 0)
        self.assertEqual(result["missing_paragraphs"][0]["reason"], "boundary")

    def test_short_prefix_unrelated_block_and_suffix_are_boundary(self):
        ctx, book = self.make_ctx("short-prefix-split")
        original = "甲乙丙丁戊己庚辛壬癸" * 3
        before = book / "before.epub"
        after = book / "after.epub"
        text_epub(before, [original])
        text_epub(after, [original[:15], "另一段完全无关的话。", original[15:]])
        result = call_tool("compare_epub_text", {"before": str(before), "after": str(after)}, ctx)
        self.assertTrue(result["ok"], result.get("error"))
        self.assertTrue(result["content_preserved"], result)
        self.assertEqual(result["real_loss_total"], 0)
        self.assertEqual(result["missing_paragraphs"][0]["reason"], "boundary")

    def test_local_middle_deletion_is_not_hidden_by_similarity(self):
        ctx, book = self.make_ctx("local-deletion")
        prefix = "因此，秦汉史研究的史料基本上不太依靠所谓的珍本、善本、孤本、稿本这一类的文献，"
        suffix = "除非专门做版本校勘，而且版本目录学和史学根本就是两种学问。"
        before = book / "before.epub"
        after = book / "after.epub"
        text_epub(before, [prefix + "这些原文证据必须逐字保留，不能由相似度豁免。" + suffix])
        text_epub(after, [prefix + "这些原文证据必须逐字保留，由相似度豁免。" + suffix])
        result = call_tool("compare_epub_text", {"before": str(before), "after": str(after)}, ctx)
        self.assertTrue(result["ok"], result.get("error"))
        self.assertFalse(result["content_preserved"], result)
        self.assertEqual(result["real_loss_total"], 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
