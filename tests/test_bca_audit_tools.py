#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_bca_audit_tools.py —— BCA 结构四方一致性审计工具 structure_popo_nav_audit 回归测试。

合成书（tempfile 手搓 structure.json + popo_blocks.json + EPUB）覆盖：
  - 干净样例 0 findings；
  - 每个 kind 至少 1 个正例：tree_phantom_node / toc_entry_missing_heading /
    tree_title_missing_in_popo / popo_title_missing_in_tree / title_page_mismatch /
    title_level_mismatch / nav_missing_title / nav_extra_entry / nav_duplicate /
    nav_level_or_order_mismatch（层级 + 顺序）；
  - 前后页 label 的 nav 条目不算 nav_extra_entry（负例）；
  - 拆字/竖排拆分块：同页相邻 block 拼接后可匹配（不逐块误报），页码矛盾时
    evidence.joined=true（正例）；
  - nav 缺失 -> 软失败 ok=true + note（不抛）；
  - max_findings 截断（counts 仍为全量）；
  - 未知参数 / 非法 sources / 非法 max_findings / 显式 bad epub_path 拒绝；
  - sources 子集只查请求来源；
  - 纯只读：调用前后产物 sha256 不变。
末尾真实 izuno 只读集成（目录不存在自动 skipTest）。

运行：
  $env:PYTHONIOENCODING='utf-8'; .venv/Scripts/python.exe tests/test_bca_audit_tools.py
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

import bca.audit_tools  # noqa: E402,F401  —— import 即通过 @tool 注册
from bca.context import BcaContext  # noqa: E402
from bca.registry import TOOLS, call_tool  # noqa: E402


EXPECTED_TOOL = "structure_popo_nav_audit"
ALL_KINDS = {
    "tree_phantom_node",
    "toc_entry_missing_heading",
    "tree_title_missing_in_popo",
    "popo_title_missing_in_tree",
    "title_page_mismatch",
    "title_level_mismatch",
    "nav_missing_title",
    "nav_extra_entry",
    "nav_duplicate",
    "nav_level_or_order_mismatch",
}

#: 干净样例（四方完全一致）
CLEAN_TREE = [
    ("第一章 起点", 1, 1),
    ("第二章 终点", 10, 1),
]
CLEAN_POPO = [
    {"id": 1, "page": 1, "type": "title", "content": "第一章 起点",
     "level": 1, "title_level": 1},
    {"id": 2, "page": 10, "type": "title", "content": "第二章 终点",
     "level": 1, "title_level": 1},
]
CLEAN_TOC = [
    {"text": "第一章 起点", "level": 1, "page": 1},
    {"text": "第二章 终点", "level": 1, "page": 10},
]
CLEAN_NAV = [
    ("第一章 起点", "chapter1.xhtml"),
    ("第二章 终点", "chapter2.xhtml"),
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


def tree_node(title, page, level=1, node_type="text", children=None):
    location = [{"page": page, "bbox": [0.0, 0.0, 1.0, 1.0]}] if page else []
    return {
        "type": node_type,
        "title": title,
        "metadata": "",
        "content": "",
        "level": level,
        "location": location,
        "block_ids": [],
        "children": children or [],
    }


def make_tree(nodes):
    return {
        "type": "root",
        "title": "",
        "metadata": "",
        "content": "",
        "level": 0,
        "location": [],
        "block_ids": [],
        "children": nodes,
    }


def make_toc(entries):
    return [{"text": text, "level": level, "page": page}
            for text, level, page in entries]


def make_popo(titles):
    """titles: [(id, page, content, title_level)] -> popo_blocks 列表。"""
    blocks = []
    for block_id, page, content, title_level in titles:
        blocks.append({"id": block_id, "page": page, "type": "title",
                       "content": content, "level": title_level,
                       "title_level": title_level})
    return blocks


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


def build_epub(path, nav_entries):
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(str(path), "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("mimetype", "application/epub+zip")
        archive.writestr("META-INF/container.xml", CONTAINER_XML)
        archive.writestr("EPUB/nav.xhtml", nav_xhtml(nav_entries))
        archive.writestr("EPUB/chapter1.xhtml",
                         xhtml_page("<p>正文内容占位。</p>"))
    return path


def build_book(root, name="book", *, tree=None, popo=None, toc=None, nav=None,
               front_matter=None, back_matter=None, make_epub=True,
               epub_relative="epub/book.epub"):
    base = root / name
    base.mkdir(parents=True)
    if tree is None:
        tree = make_tree([tree_node(title, page, level)
                          for title, page, level in CLEAN_TREE])
    elif isinstance(tree, list):
        tree = make_tree(tree)
    popo = popo if popo is not None else list(CLEAN_POPO)
    toc = toc if toc is not None else list(CLEAN_TOC)
    nav = nav if nav is not None else list(CLEAN_NAV)
    write_json(base / "structure.json", {
        "engine": "hybrid",
        "popo_blocks_file": "popo_blocks.json",
        "metadata": {"title": "合成审计书", "language": "ja"},
        "front_matter": front_matter or [],
        "back_matter": back_matter or [],
        "noise_ranges": [],
        "tree": tree,
        "toc_entries": toc,
    })
    write_json(base / "popo_blocks.json", popo)
    if make_epub:
        build_epub(base / epub_relative, nav)
    return base


def findings_of(result):
    return result.get("findings") or []


def kinds_of(result):
    return {finding["kind"] for finding in findings_of(result)}


def findings_by_kind(result, kind):
    return [finding for finding in findings_of(result)
            if finding["kind"] == kind]


# ---------------------------------------------------------------------------
# 1. 契约 / 干净样例
# ---------------------------------------------------------------------------

class AuditTestBase(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.TemporaryDirectory()
        cls.root = Path(cls._tmpdir.name)

    @classmethod
    def tearDownClass(cls):
        cls._tmpdir.cleanup()

    def make_book(self, **kwargs):
        name = "audit_" + uuid.uuid4().hex[:10]
        return build_book(self.root, name, **kwargs)

    def run_tool(self, workdir, params=None):
        ctx = BcaContext(workdir, run_dir=self.root / "run")
        return call_tool(EXPECTED_TOOL, params or {}, ctx)

    def call_book(self, workdir, params=None):
        result = self.run_tool(workdir, params or {})
        self.assertTrue(result["ok"], result.get("error"))
        return result


class TestToolContract(AuditTestBase):

    def test_registered(self):
        self.assertIn(EXPECTED_TOOL, TOOLS)
        spec = TOOLS[EXPECTED_TOOL]
        self.assertEqual(tuple(spec.tags), ("structure", "epub", "read"))
        self.assertTrue(spec.summary)
        self.assertEqual(set(spec.params),
                         {"sources", "epub_path", "max_findings"})
        self.assertIn("findings", spec.returns)
        self.assertIn("counts", spec.returns)
        self.assertIn("truncated", spec.returns)
        self.assertIn("note", spec.returns)

    def test_unknown_param_rejected(self):
        book = self.make_book()
        result = self.run_tool(book, {"bogus": 1})
        self.assertFalse(result["ok"])
        self.assertIn("未知参数", result["error"])

    def test_invalid_sources_rejected(self):
        book = self.make_book()
        result = self.run_tool(book, {"sources": ["pdf"]})
        self.assertFalse(result["ok"])
        self.assertIn("未知来源", result["error"])
        result = self.run_tool(book, {"sources": []})
        self.assertFalse(result["ok"])
        self.assertIn("不能是空列表", result["error"])
        result = self.run_tool(book, {"sources": "tree"})
        self.assertFalse(result["ok"])
        self.assertIn("字符串列表", result["error"])

    def test_bad_max_findings_rejected(self):
        book = self.make_book()
        result = self.run_tool(book, {"max_findings": 0})
        self.assertFalse(result["ok"])
        self.assertIn("max_findings", result["error"])

    def test_explicit_missing_epub_rejected(self):
        book = self.make_book()
        result = self.run_tool(book, {"epub_path": "does-not-exist.epub"})
        self.assertFalse(result["ok"])
        self.assertIn("不存在", result["error"])


class TestCleanBook(AuditTestBase):

    def test_clean_book_has_no_findings(self):
        book = self.make_book()
        result = self.call_book(book)
        self.assertEqual(findings_of(result), [])
        self.assertEqual(result["counts"]["total"], 0)
        self.assertFalse(result["truncated"])
        self.assertEqual(result["sources"], {
            "tree_nodes": 2,
            "popo_titles": 2,
            "toc_entries": 2,
            "nav_entries": 2,
        })
        self.assertIn("口径", result["note"])

    def test_sources_subset(self):
        book = self.make_book()
        result = self.call_book(book, {"sources": ["popo"]})
        self.assertEqual(result["sources"]["popo_titles"], 2)
        self.assertEqual(result["sources"]["tree_nodes"], 0)
        self.assertEqual(result["sources"]["toc_entries"], 0)
        self.assertEqual(result["sources"]["nav_entries"], 0)
        self.assertEqual(findings_of(result), [])

    def test_explicit_epub_path_works(self):
        book = self.make_book(make_epub=False)
        epub_path = build_epub(book / "alt" / "book.epub", CLEAN_NAV)
        result = self.call_book(book, {"epub_path": str(epub_path)})
        self.assertEqual(result["sources"]["nav_entries"], 2)
        self.assertEqual(findings_of(result), [])

    def test_front_matter_label_not_extra(self):
        book = self.make_book(
            front_matter=[{"type": "photo", "label": "作者照片页",
                           "page_start": 1, "page_end": 1, "keep": True}],
            nav=[("作者照片页", "front.xhtml")] + list(CLEAN_NAV),
        )
        result = self.call_book(book)
        self.assertNotIn("nav_extra_entry", kinds_of(result))
        self.assertEqual(findings_of(result), [])

    def test_read_only(self):
        book = self.make_book()
        watched = [book / "structure.json", book / "popo_blocks.json",
                   book / "epub" / "book.epub"]
        before = {str(path): hashlib.sha256(path.read_bytes()).hexdigest()
                  for path in watched}
        self.call_book(book)
        after = {str(path): hashlib.sha256(path.read_bytes()).hexdigest()
                 for path in watched}
        self.assertEqual(before, after)


# ---------------------------------------------------------------------------
# 2. 每个 kind 的正例 / 负例
# ---------------------------------------------------------------------------

class TestTreePhantom(AuditTestBase):

    def test_placeholder_header_and_no_page(self):
        tree = [
            tree_node("Default Title", 1),
            tree_node("Page 9 - header", 9, level=-1, node_type="header"),
            tree_node("页眉节点", 3, level=-1, node_type="header"),
            tree_node("第一章 起点", 1),
            tree_node("第二章 终点", 10),
            # 无 page 的标题节点也按幻影节点报（low）
            tree_node("无页码标题", None),
        ]
        book = self.make_book(tree=tree)
        result = self.call_book(book, {"sources": ["tree"]})
        phantom = findings_by_kind(result, "tree_phantom_node")
        reasons = {finding["evidence"]["reason"] for finding in phantom}
        self.assertEqual(reasons, {"placeholder_title", "header_node",
                                   "page_header", "no_page"})
        self.assertIn("tree_phantom_node", kinds_of(result))

    def test_synthetic_placeholders_aggregated_low(self):
        """旧结构解析的 "Page N - <块类型>" 合成占位节点：聚合一条 low，不参与标题比对。"""
        tree = [tree_node(title, page, level)
                for title, page, level in CLEAN_TREE] + [
            tree_node("Page 10 - page_footnote", 10),
            tree_node("Page 100 - page_footnote", 100),
            tree_node("Page 108 - page_footnote", 108),
        ]
        book = self.make_book(tree=tree)
        result = self.call_book(book)
        self.assertEqual(kinds_of(result), {"tree_phantom_node"})
        phantom = findings_by_kind(result, "tree_phantom_node")
        self.assertEqual(len(phantom), 1)
        finding = phantom[0]
        self.assertEqual(finding["severity"], "low")
        self.assertEqual(finding["evidence"]["reason"], "synthetic_page_node")
        self.assertEqual(finding["evidence"]["count"], 3)
        self.assertEqual(finding["evidence"]["sample_pages"], [10, 100, 108])
        self.assertEqual(result["counts"]["low"], 1)


class TestNavLevelAmbiguity(AuditTestBase):
    def test_cross_level_nav_norm_skipped(self):
        """nav 里同名跨层（章 + 「注」内小标题）→ 层级比对不判（歧义、失败方向=少报）。"""
        from bca.audit_tools import _FindingBag, _check_nav_level
        bag = _FindingBag()
        nav_entries = [
            {"norm": "x", "title": "X", "level": 1, "nav_index": 0, "href": "c.xhtml"},
            {"norm": "x", "title": "X", "level": 2, "nav_index": 1, "href": "c.xhtml#h1"},
        ]
        source_entries = {"toc": [
            {"norm": "x", "title": "X", "level": 1, "page": 8, "entry_id": "toc:0"},
        ]}
        _check_nav_level(bag, nav_entries, source_entries, ["toc", "nav"])
        self.assertEqual(bag.sorted_items(), [])


class TestTocNearTitle(AuditTestBase):
    def test_one_char_difference_not_missing(self):
        """目次与正文标题只差一个字（书自身/排版差异）→ 不报 high。"""
        toc = list(CLEAN_TOC) + [
            {"text": "二 义素分析法的程序和方法(上)", "level": 2, "page": 58}]
        popo = make_popo([(1, 3, "第一章 起点", 1), (2, 9, "第二章 终点", 1),
                          (3, 58, "二 义素分析的程序和方法(上)", 2)])
        book = self.make_book(toc=toc, popo=popo)
        result = self.call_book(book, {"sources": ["popo", "toc"]})
        self.assertNotIn("toc_entry_missing_heading", kinds_of(result))

    def test_really_different_title_still_missing(self):
        toc = list(CLEAN_TOC) + [
            {"text": "二 义素分析法的程序和方法(上)", "level": 2, "page": 58}]
        popo = make_popo([(1, 3, "第一章 起点", 1), (2, 9, "第二章 终点", 1),
                          (3, 58, "完全不同的一个标题", 2)])
        book = self.make_book(toc=toc, popo=popo)
        result = self.call_book(book, {"sources": ["popo", "toc"]})
        self.assertIn("toc_entry_missing_heading", kinds_of(result))


class TestTocMissingHeading(AuditTestBase):

    def test_toc_entry_without_popo_title(self):
        toc = list(CLEAN_TOC) + [
            {"text": "第三章 幽灵目录", "level": 1, "page": 20}]
        book = self.make_book(toc=toc)
        result = self.call_book(book, {"sources": ["popo", "toc"]})
        self.assertEqual(kinds_of(result), {"toc_entry_missing_heading"})
        finding = findings_of(result)[0]
        self.assertEqual(finding["evidence"]["title"], "第三章 幽灵目录")
        self.assertEqual(finding["severity"], "high")


class TestTreeMissingInPopo(AuditTestBase):

    def test_tree_heading_without_popo_title(self):
        tree = make_tree([tree_node(title, page, level)
                          for title, page, level in CLEAN_TREE]
                         + [tree_node("幻影树标题", 5)])
        book = self.make_book(tree=tree)
        result = self.call_book(book, {"sources": ["tree", "popo"]})
        self.assertEqual(kinds_of(result), {"tree_title_missing_in_popo"})
        self.assertIn("幻影树标题",
                      [finding["evidence"]["title"]
                       for finding in findings_of(result)])


class TestPopoMissingInTree(AuditTestBase):

    def test_popo_title_not_written_back(self):
        popo = list(CLEAN_POPO) + [
            {"id": 3, "page": 30, "type": "title", "content": "新增章节",
             "level": 1, "title_level": 1}]
        book = self.make_book(popo=popo)
        result = self.call_book(book, {"sources": ["tree", "popo"]})
        self.assertEqual(kinds_of(result), {"popo_title_missing_in_tree"})
        finding = findings_of(result)[0]
        self.assertEqual(finding["severity"], "high")
        self.assertEqual(finding["evidence"]["block_id"], 3)


class TestPageMismatch(AuditTestBase):

    def test_tree_page_differs_from_toc(self):
        tree = make_tree([tree_node("第一章 起点", 2),
                          tree_node("第二章 终点", 10)])
        book = self.make_book(tree=tree)
        result = self.call_book(book, {"sources": ["tree", "popo", "toc"]})
        self.assertIn("title_page_mismatch", kinds_of(result))
        finding = findings_by_kind(result, "title_page_mismatch")[0]
        self.assertEqual(finding["evidence"]["pages"]["tree"], 2)
        self.assertEqual(finding["evidence"]["pages"]["toc"], 1)
        self.assertFalse(finding["evidence"].get("joined"))


class TestLevelMismatch(AuditTestBase):

    def test_popo_title_level_differs(self):
        popo = [
            {"id": 1, "page": 1, "type": "title", "content": "第一章 起点",
             "level": 2, "title_level": 2},
            {"id": 2, "page": 10, "type": "title", "content": "第二章 终点",
             "level": 1, "title_level": 1},
        ]
        book = self.make_book(popo=popo)
        result = self.call_book(book,
                                {"sources": ["tree", "popo", "toc"]})
        self.assertIn("title_level_mismatch", kinds_of(result))
        finding = findings_by_kind(result, "title_level_mismatch")[0]
        self.assertEqual(finding["evidence"]["levels"],
                         {"tree": 1, "popo": 2, "toc": 1})


class TestNavChecks(AuditTestBase):

    def test_nav_missing_title(self):
        nav = [("第一章 起点", "chapter1.xhtml")]
        book = self.make_book(nav=nav)
        result = self.call_book(book)
        self.assertIn("nav_missing_title", kinds_of(result))
        self.assertIn("第二章 终点",
                      [finding["evidence"]["title"]
                       for finding in findings_by_kind(
                           result, "nav_missing_title")])

    def test_nav_missing_prefers_popo_reference(self):
        """nav 缺失以 popo 为主参照：旧树里多出的节点不得造成 nav 假缺失洪泛。"""
        tree = make_tree([tree_node(title, page, level)
                          for title, page, level in CLEAN_TREE] + [
            tree_node("树里独有的小节", 30),
            tree_node("另一个树独有小节", 31),
        ])
        book = self.make_book(tree=tree,
                              nav=[("第一章 起点", "chapter1.xhtml")])
        result = self.call_book(book)
        missing = findings_by_kind(result, "nav_missing_title")
        titles = [finding["evidence"]["title"] for finding in missing]
        self.assertIn("第二章 终点", titles)
        self.assertNotIn("树里独有的小节", titles)
        self.assertNotIn("另一个树独有小节", titles)
        self.assertTrue(all(finding["evidence"]["source"] == "popo"
                            for finding in missing))

    def test_nav_missing_front_matter_title_skipped(self):
        """前页标题由 structure label 承载（非 popo 标题），不得报 nav 缺失。"""
        popo = list(CLEAN_POPO) + [
            {"id": 50, "page": 5, "type": "title",
             "content": "前页里的书名", "level": 1, "title_level": 1},
        ]
        book = self.make_book(
            popo=popo,
            front_matter=[{"type": "photo", "label": "写真",
                           "page_start": 4, "page_end": 6, "keep": True}])
        result = self.call_book(book)
        titles = [f["evidence"]["title"] for f in
                  findings_by_kind(result, "nav_missing_title")]
        self.assertNotIn("前页里的书名", titles)

    def test_nav_extra_cover_ignored(self):
        """A2：封面入口是合法 nav 条目（stage3_epub 封面页修复），不报 extra。"""
        nav = [("封面", "cover.xhtml")] + list(CLEAN_NAV)
        book = self.make_book(nav=nav)
        result = self.call_book(book)
        self.assertNotIn("nav_extra_entry", kinds_of(result))

    def test_nav_level_ambiguous_cross_level_skipped(self):
        """同名跨层（如「注」小标题与顶层章题同名）有歧义 → 不判层级矛盾。"""
        tree = make_tree([
            tree_node("第一章 起点", 1, level=1),
            tree_node("第一章 起点", 1, level=2),
        ])
        book = self.make_book(tree=tree)
        result = self.call_book(book, {"sources": ["tree", "nav"]})
        self.assertNotIn("nav_level_or_order_mismatch", kinds_of(result))

    def test_nav_extra_entry(self):
        nav = list(CLEAN_NAV) + [("天外飞仙", "weird.xhtml")]
        book = self.make_book(nav=nav)
        result = self.call_book(book)
        self.assertIn("nav_extra_entry", kinds_of(result))
        self.assertIn("天外飞仙",
                      [finding["evidence"]["title"]
                       for finding in findings_by_kind(
                           result, "nav_extra_entry")])

    def test_nav_duplicate(self):
        nav = list(CLEAN_NAV) + [("第一章 起点", "chapter1b.xhtml")]
        book = self.make_book(nav=nav)
        result = self.call_book(book)
        self.assertIn("nav_duplicate", kinds_of(result))
        finding = findings_by_kind(result, "nav_duplicate")[0]
        self.assertEqual(finding["evidence"]["count"], 2)
        self.assertEqual(finding["evidence"]["nav_indices"], [0, 2])
        # 同 norm 同 level 不同 href → 疑似重复 medium（不判 high）
        self.assertEqual(finding["severity"], "medium")
        self.assertFalse(finding["evidence"]["same_href"])

    def test_nav_duplicate_cross_level_is_legitimate(self):
        """跨层同名合法：如「注」章内作品小标题与顶层作品章题同名，不得报 high。

        直接对 _check_nav_duplicate 单测（EPUB nav 的 depth 由嵌套 <ol> 决定，
        构造最小 entries 更精确）。
        """
        from bca.audit_tools import _FindingBag, _check_nav_duplicate
        bag = _FindingBag()
        nav_entries = [
            {"norm": "x", "title": "X", "level": 0, "href": "a.xhtml",
             "nav_index": 0},
            {"norm": "x", "title": "X", "level": 1, "href": "b.xhtml",
             "nav_index": 1},
        ]
        _check_nav_duplicate(bag, nav_entries, ["nav"])
        self.assertEqual(bag.sorted_items(), [])

    def test_nav_duplicate_same_level_same_href_is_high(self):
        """同 norm + 同 level + 同 href（真重复链接）→ high。"""
        from bca.audit_tools import _FindingBag, _check_nav_duplicate
        bag = _FindingBag()
        nav_entries = [
            {"norm": "x", "title": "X", "level": 1, "href": "a.xhtml",
             "nav_index": 0},
            {"norm": "x", "title": "X", "level": 1, "href": "a.xhtml",
             "nav_index": 2},
        ]
        _check_nav_duplicate(bag, nav_entries, ["nav"])
        items = bag.sorted_items()
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["kind"], "nav_duplicate")
        self.assertEqual(items[0]["severity"], "high")
        self.assertTrue(items[0]["evidence"]["same_href"])

    def test_nav_duplicate_legitimate_repeat_suppressed(self):
        """第 3 层 nav 合法同名（每节末「思考题」）：主参照也多次同名 → 不报。

        C5-G7 nav 默认 3 层后，H4「思考题」类合法同名大量进入 nav；只有
        nav 同名次数超过主参照同名次数时才可能是真重复。
        """
        from bca.audit_tools import _FindingBag, _check_nav_duplicate
        bag = _FindingBag()
        nav_entries = [
            {"norm": "思考题", "title": "思考题", "level": 3,
             "href": "a.xhtml#h1", "nav_index": 0},
            {"norm": "思考题", "title": "思考题", "level": 3,
             "href": "a.xhtml#h2", "nav_index": 1},
        ]
        references = [{"norm": "思考题"}, {"norm": "思考题"}]
        _check_nav_duplicate(bag, nav_entries, ["nav"], references)
        self.assertEqual(bag.sorted_items(), [])

    def test_nav_duplicate_exceeding_reference_still_flagged(self):
        from bca.audit_tools import _FindingBag, _check_nav_duplicate
        bag = _FindingBag()
        nav_entries = [
            {"norm": "x", "title": "X", "level": 1,
             "href": "a.xhtml#h%d" % i, "nav_index": i}
            for i in range(3)
        ]
        _check_nav_duplicate(bag, nav_entries, ["nav"], [{"norm": "x"}])
        items = bag.sorted_items()
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["kind"], "nav_duplicate")

    def test_nav_level_mismatch(self):
        tree = make_tree([tree_node("第一章 起点", 1),
                          tree_node("第二章 终点", 10, level=2)])
        book = self.make_book(tree=tree)
        result = self.call_book(book, {"sources": ["tree", "nav"]})
        self.assertIn("nav_level_or_order_mismatch", kinds_of(result))
        mismatch = [finding for finding in findings_of(result)
                    if finding["evidence"].get("nav_level") is not None]
        self.assertEqual(len(mismatch), 1)
        self.assertEqual(mismatch[0]["evidence"]["nav_level"], 1)
        self.assertEqual(mismatch[0]["evidence"]["reference_level"], 2)

    def test_nav_order_mismatch(self):
        nav = [("第二章 终点", "chapter2.xhtml"),
               ("第一章 起点", "chapter1.xhtml")]
        book = self.make_book(nav=nav)
        result = self.call_book(book, {"sources": ["tree", "nav"]})
        order = [finding for finding in findings_of(result)
                 if finding["evidence"].get("inversions") is not None]
        self.assertEqual(len(order), 1)
        self.assertEqual(order[0]["evidence"]["inversions"], 1)
        self.assertEqual(order[0]["evidence"]["reference"], "tree")


class TestSplitBlocksJoined(AuditTestBase):

    def test_split_popo_blocks_join_and_no_false_missing(self):
        tree = make_tree([tree_node("第一章 起点", 1),
                          tree_node("第二章 终点", 10)])
        popo = make_popo([
            (1, 1, "第", 1),
            (2, 1, "一章 起点", 1),
            (3, 10, "第二章 终点", 1),
        ])
        book = self.make_book(tree=tree, popo=popo)
        result = self.call_book(book, {"sources": ["tree", "popo"]})
        self.assertNotIn("popo_title_missing_in_tree", kinds_of(result))
        self.assertNotIn("tree_title_missing_in_popo", kinds_of(result))
        self.assertEqual(findings_of(result), [])

    def test_split_popo_blocks_joined_page_mismatch_evidence(self):
        tree = make_tree([tree_node("第一章 起点", 1),
                          tree_node("第二章 终点", 10)])
        popo = make_popo([
            (1, 5, "第", 1),
            (2, 5, "一章 起点", 1),
            (3, 10, "第二章 终点", 1),
        ])
        book = self.make_book(tree=tree, popo=popo)
        result = self.call_book(book, {"sources": ["tree", "popo"]})
        mismatches = findings_by_kind(result, "title_page_mismatch")
        self.assertEqual(len(mismatches), 1, result)
        evidence = mismatches[0]["evidence"]
        self.assertTrue(evidence["joined"])
        self.assertEqual(evidence["joined_from"], ["popo:1", "popo:2"])
        self.assertEqual(evidence["pages"]["tree"], 1)
        self.assertEqual(evidence["pages"]["popo"], [5, 5])

    def test_split_tree_siblings_join(self):
        children = [tree_node("第", 5, level=2),
                    tree_node("一章 起点", 5, level=2)]
        tree = make_tree([tree_node("第一章 起点", 5, children=children)])
        popo = make_popo([(1, 5, "第一章 起点", 1)])
        book = self.make_book(tree=tree, popo=popo)
        result = self.call_book(book, {"sources": ["tree", "popo"]})
        self.assertNotIn("tree_title_missing_in_popo", kinds_of(result))
        self.assertNotIn("popo_title_missing_in_tree", kinds_of(result))
        self.assertEqual(findings_of(result), [])


# ---------------------------------------------------------------------------
# 3. 软失败 / 截断
# ---------------------------------------------------------------------------

class TestSoftFailAndTruncation(AuditTestBase):

    def test_nav_missing_soft_failure(self):
        book = self.make_book(make_epub=False)
        result = self.call_book(book)
        self.assertTrue(result["ok"])
        self.assertEqual(result["sources"]["nav_entries"], 0)
        self.assertIn("nav 软失败", result["note"])
        for kind in ("nav_missing_title", "nav_extra_entry",
                     "nav_duplicate", "nav_level_or_order_mismatch"):
            self.assertNotIn(kind, kinds_of(result))
        self.assertEqual(findings_of(result), [])

    def test_max_findings_truncation(self):
        popo = list(CLEAN_POPO) + [
            {"id": 100 + index, "page": 20 + index, "type": "title",
             "content": "新增章节{}".format(index), "level": 1,
             "title_level": 1}
            for index in range(5)
        ]
        book = self.make_book(popo=popo)
        result = self.call_book(book, {"sources": ["tree", "popo"],
                                       "max_findings": 2})
        self.assertTrue(result["truncated"])
        self.assertEqual(len(findings_of(result)), 2)
        self.assertEqual(result["counts"]["total"], 5)
        self.assertEqual(result["counts"]["high"], 5)


# ---------------------------------------------------------------------------
# 4. 真实 izuno 只读集成（目录不存在自动 skipTest）
# ---------------------------------------------------------------------------

IZUNO = (REPO_ROOT / "_regress" / "agent-runs" / "bca-prod-001" / "izuno")


class TestRealIzuno(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        if not IZUNO.is_dir():
            raise unittest.SkipTest("izuno 真实产物不存在: {}".format(IZUNO))

    def test_izuno_h3_findings_and_read_only(self):
        watched = [IZUNO / "structure.json", IZUNO / "popo_blocks.json"]
        watched += [path for path in (IZUNO / "epub").glob("*.epub")
                    if path.is_file()]
        before = {str(path): hashlib.sha256(path.read_bytes()).hexdigest()
                  for path in watched}
        ctx = BcaContext(IZUNO, run_dir=IZUNO.parent)
        result = call_tool(EXPECTED_TOOL, {}, ctx)
        after = {str(path): hashlib.sha256(path.read_bytes()).hexdigest()
                 for path in watched}
        self.assertEqual(before, after, "审计工具必须只读")
        self.assertTrue(result["ok"], result.get("error"))
        self.assertGreaterEqual(result["sources"]["popo_titles"], 10)
        self.assertGreaterEqual(result["sources"]["toc_entries"], 1)
        self.assertGreaterEqual(result["sources"]["nav_entries"], 1)
        kinds = kinds_of(result)
        self.assertIn("tree_phantom_node", kinds)
        self.assertIn("popo_title_missing_in_tree", kinds)
        self.assertIn("title_page_mismatch", kinds)
        # A2 降噪后：前页标题按 structure label 承载、同名跨层有歧义 → 不再报
        # nav_level_or_order_mismatch 假阳性（nav 缺失/顺序以 popo 为主参照）。
        self.assertNotIn("nav_level_or_order_mismatch", kinds)
        missing_tree = {finding["evidence"]["title"]
                        for finding in findings_by_kind(
                            result, "popo_title_missing_in_tree")}
        self.assertIn("油", missing_tree)
        phantom_titles = {finding["evidence"]["title"]
                          for finding in findings_by_kind(
                              result, "tree_phantom_node")}
        self.assertIn("Default Title", phantom_titles)
        self.assertGreaterEqual(result["counts"]["high"], 6)


if __name__ == "__main__":
    unittest.main(verbosity=2)


class TestPageOffsetInference(AuditTestBase):
    """C5-G9：印刷目录页 vs 扫描页整书偏移推断（audit title_page_mismatch 降噪）。"""

    _TITLES = [("第一章 起点", 1), ("第二章 终点", 10),
               ("第三章 转折", 20), ("第四章 收束", 30), ("第五章 尾声", 40)]

    def _book(self, toc_pages):
        titles = self._TITLES
        tree = make_tree([tree_node(t, page) for t, page in titles])
        popo = make_popo([(i + 1, page, t, 1)
                          for i, (t, page) in enumerate(titles)])
        toc = make_toc([(t, 1, page) for t, page in zip(
            [x[0] for x in titles], toc_pages)])
        nav = [(t, "c{}.xhtml".format(i)) for i, (t, _) in enumerate(titles)]
        return self.make_book(tree=tree, popo=popo, toc=toc, nav=nav)

    def test_consistent_offset_no_false_mismatch(self):
        book = self._book([24, 33, 43, 53, 63])  # 全为 +23 偏移
        result = self.call_book(book, {"sources": ["tree", "popo", "toc"]})
        self.assertNotIn("title_page_mismatch", kinds_of(result))

    def test_inconsistent_offset_skips_page_mismatch(self):
        book = self._book([24, 33, 47, 61, 70])  # 偏移不一致 -> 少报
        result = self.call_book(book, {"sources": ["tree", "popo", "toc"]})
        self.assertNotIn("title_page_mismatch", kinds_of(result))

    def test_offset_adjusted_real_mismatch_still_reported(self):
        book = self._book([24, 33, 43, 53, 68])  # 最后一条比 +23 多 5 页
        result = self.call_book(book, {"sources": ["tree", "popo", "toc"]})
        mismatches = findings_by_kind(result, "title_page_mismatch")
        self.assertEqual(len(mismatches), 1)
        self.assertEqual(mismatches[0]["evidence"]["page_offset"], 23)
        self.assertEqual(mismatches[0]["evidence"]["page_toc_raw"], 68)
