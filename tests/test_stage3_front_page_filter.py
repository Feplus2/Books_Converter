"""tests/test_stage3_front_page_filter.py — M1（task-26）前后页整页图过滤单测。

背景：前/后页 EPUB 渲染走 Stage1 content_list；popo 已注入整页 image 资产时
（圣殿 P4/P5 艺术扉页），content_list 同页 OCR 标题文字/局部图碎片会与整页图
重复。修复：若 popo 同页存在可渲染的整页级 image 块（bbox 覆盖 ≥90%），该页
优先 popo-only 内容（过滤 content_list 同页重复 text/image 项，补回整页图
bbox 之外的真实 popo 文字）；无整页图时行为不变（失败方向=不动作）。

覆盖：整页图过滤（标题/图片碎片被滤、整页图+图注在、外侧真实文字保留）、
非整页图不动、无 asset 不动、无 workdir 不动、bbox 非法不动、阈值边界。

运行：.venv/Scripts/python.exe tests/test_stage3_front_page_filter.py
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

import stage3_epub  # noqa: E402
from stage3_epub import (_classify_blocks_by_page,  # noqa: E402
                         _prefer_popo_page_content, _render_pages_html)

try:
    from PIL import Image
except ImportError:  # pragma: no cover
    Image = None


def _write_png(path, size=(80, 120)):
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, (200, 160, 80)).save(str(path), format="PNG")


def _structure(page_end=1):
    return {
        "front_matter": [{"type": "art", "label": "艺术扉页",
                          "page_start": 1, "page_end": page_end, "keep": True}],
        "back_matter": [],
        "noise_ranges": [],
    }


def _popo_blocks(full_bbox=(0.0, 0.0, 1.0, 0.94), asset="assets/full.png"):
    return [
        {"id": 100, "page": 1, "type": "image", "level": -1,
         "content": None, "bbox": list(full_bbox),
         "asset": asset, "source_label": "bca_insert_image",
         "source_id": "test:bca_insert_image:p1:i0"},
        {"id": 101, "page": 1, "type": "image_caption", "level": -1,
         "content": "图注A", "bbox": None, "image": 100,
         "source_label": "bca_insert_image_caption",
         "source_id": "test:bca_insert_image:p1:c0"},
        # 整页图 bbox 之外的真实文字（应补回）
        {"id": 102, "page": 1, "type": "text", "level": -1,
         "content": "边角真实文字", "bbox": [0.05, 0.95, 0.5, 0.99],
         "source_id": "test:102"},
        # 整页图 bbox 之内的 OCR 文字（由整页图承载，不重复）
        {"id": 103, "page": 1, "type": "text", "level": -1,
         "content": "图内OCR标题", "bbox": [0.1, 0.1, 0.9, 0.5],
         "source_id": "test:103"},
    ]


def _content_list():
    return [
        {"page_idx": 0, "type": "text", "text": "重复标题文字",
         "bbox": [0.15, 0.2, 0.85, 0.45]},   # 不与任何 popo text bbox 重合
        {"page_idx": 0, "type": "image",
         "img_path": "images/p004_fragment.png", "bbox": [0.1, 0.1, 0.9, 0.9]},
        {"page_idx": 0, "type": "page_footnote", "text": "页脚注",
         "bbox": [0.1, 0.955, 0.9, 0.99]},
    ]


class FrontPageFilterTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="bca-fullpage-")
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name)
        self.workdir = self.base / "book"
        self.workdir.mkdir(parents=True)
        self.assets = self.workdir / "assets"
        _write_png(self.assets / "full.png")
        self.addCleanup(lambda: None)

    def _run(self, popo_blocks=None, content_list=None, workdir=True):
        pages = _classify_blocks_by_page(content_list or _content_list())
        popo = popo_blocks if popo_blocks is not None else _popo_blocks()
        changed = _prefer_popo_page_content(
            pages, popo, _structure(),
            workdir=str(self.workdir) if workdir else "")
        return pages, changed

    def _texts(self, pages):
        return [(block.get("type"), block.get("text", ""),
                 block.get("asset", ""), block.get("_bca_visual", ""))
                for block in pages.get(1, []) if isinstance(block, dict)]

    # ── 正例：整页图过滤 ──

    def test_full_page_image_filters_duplicate_content_list(self):
        pages, changed = self._run()
        self.assertGreater(changed, 0)
        page = pages[1]
        texts = [b.get("text") for b in page if isinstance(b, dict)]
        # content_list 重复标题文字被过滤
        self.assertNotIn("重复标题文字", texts)
        # content_list 局部图碎片被过滤
        self.assertFalse(any(isinstance(b, dict)
                             and b.get("img_path") == "images/p004_fragment.png"
                             for b in page))
        # 整页 popo image 块在，图注一并带上
        image_blocks = [b for b in page
                        if isinstance(b, dict) and b.get("asset") == "assets/full.png"]
        self.assertEqual(len(image_blocks), 1)
        self.assertEqual(image_blocks[0].get("image_caption"), ["图注A"])
        # 整页图之外的真实 popo 文字补回；图内 OCR 文字不重复
        self.assertIn("边角真实文字", texts)
        self.assertNotIn("图内OCR标题", texts)
        # 页脚注不被整页图过滤（内容不丢）
        self.assertTrue(any(isinstance(b, dict)
                            and b.get("type") == "page_footnote"
                            for b in page))

    def test_full_page_filtered_html_has_no_duplicate_title(self):
        pages, _changed = self._run()
        html = _render_pages_html(1, 1, pages, "", set(), False, None, True,
                                  str(self.workdir))
        self.assertIn('src="images/full.png"', html)
        self.assertIn("图注A", html)
        self.assertIn("边角真实文字", html)
        self.assertNotIn("重复标题文字", html)
        self.assertNotIn("p004_fragment.png", html)

    def test_threshold_boundary_90_percent_triggers(self):
        # 覆盖恰好 90% -> 按 >= 触发
        pages, _changed = self._run(popo_blocks=_popo_blocks(
            full_bbox=(0.0, 0.0, 1.0, 0.90)))
        texts = [b.get("text") for b in pages[1] if isinstance(b, dict)]
        self.assertNotIn("重复标题文字", texts)

    # ── 反例：非整页图不动 ──

    def test_partial_page_image_keeps_content_list_unchanged(self):
        pages, _changed = self._run(popo_blocks=_popo_blocks(
            full_bbox=(0.1, 0.1, 0.6, 0.6)))   # 面积 25% < 90%
        texts = [b.get("text") for b in pages[1] if isinstance(b, dict)]
        self.assertIn("重复标题文字", texts)
        self.assertTrue(any(isinstance(b, dict)
                            and b.get("img_path") == "images/p004_fragment.png"
                            for b in pages[1]))

    def test_below_threshold_89_percent_does_not_filter(self):
        pages, _changed = self._run(popo_blocks=_popo_blocks(
            full_bbox=(0.0, 0.0, 1.0, 0.89)))
        texts = [b.get("text") for b in pages[1] if isinstance(b, dict)]
        self.assertIn("重复标题文字", texts)

    # ── 失败方向=不动作 ──

    def test_missing_asset_does_not_filter(self):
        pages, _changed = self._run(popo_blocks=_popo_blocks(
            asset="assets/missing.png"))
        texts = [b.get("text") for b in pages[1] if isinstance(b, dict)]
        self.assertIn("重复标题文字", texts)

    def test_empty_workdir_does_not_filter(self):
        pages, _changed = self._run(workdir=False)
        texts = [b.get("text") for b in pages[1] if isinstance(b, dict)]
        self.assertIn("重复标题文字", texts)

    def test_invalid_full_page_bbox_does_not_filter(self):
        blocks = _popo_blocks()
        blocks[0]["bbox"] = [0.5, 0.5, 0.2, 0.2]   # 非法
        pages, _changed = self._run(popo_blocks=blocks)
        texts = [b.get("text") for b in pages[1] if isinstance(b, dict)]
        self.assertIn("重复标题文字", texts)

    def test_no_pop_image_block_does_not_filter(self):
        # 非 image 类型整页块（如 table）不在本窄修范围：保持旧行为
        blocks = _popo_blocks()
        blocks[0]["type"] = "table"
        pages, _changed = self._run(popo_blocks=blocks)
        texts = [b.get("text") for b in pages[1] if isinstance(b, dict)]
        self.assertIn("重复标题文字", texts)


class MatterKeepSemanticsTest(unittest.TestCase):
    def _book(self, keep):
        import json
        self._tmp = tempfile.TemporaryDirectory(prefix="matter-keep-")
        self.addCleanup(self._tmp.cleanup)
        work = Path(self._tmp.name) / "book"
        work.mkdir()
        back = {"type": "appendix", "label": "附录", "page_start": 2, "page_end": 2}
        if keep != "missing":
            back["keep"] = keep
        structure = {
            "engine": "popo", "metadata": {"title": "测试书", "language": "zh"},
            "front_matter": [], "back_matter": [back], "noise_ranges": [],
            "toc_entries": [], "popo_blocks_file": "popo_blocks.json",
        }
        blocks = [
            {"id": 1, "type": "title", "content": "正文", "level": 1,
             "page": 1, "source_id": "t:0"},
            {"id": 2, "type": "text", "content": "正文内容", "level": -1,
             "page": 1, "source_id": "t:1"},
            {"id": 3, "type": "text", "content": "后页独有内容", "level": -1,
             "page": 2, "source_id": "t:2"},
        ]
        (work / "structure.json").write_text(
            json.dumps(structure, ensure_ascii=False), encoding="utf-8")
        (work / "popo_blocks.json").write_text(
            json.dumps(blocks, ensure_ascii=False), encoding="utf-8")
        content = [
            {"page_idx": 0, "type": "text", "text": "正文内容", "bbox": [0, 0, 1, 1]},
            {"page_idx": 1, "type": "text", "text": "后页独有内容", "bbox": [0, 0, 1, 1]},
        ]
        return work, structure, content

    def _outputs(self, keep):
        import zipfile
        from stage3_export import build_units
        work, structure, content = self._book(keep)
        path = stage3_epub.generate_epub(
            "测试书", {"content_list": content, "images_dir": ""},
            structure, str(work), stem="book")
        with zipfile.ZipFile(path) as archive:
            text = "".join(archive.read(name).decode("utf-8")
                           for name in archive.namelist() if name.endswith(".xhtml"))
        titles = [unit["title"] for unit in build_units(work, use_translations=False)]
        return text, titles

    def test_explicit_back_keep_false_is_excluded_everywhere(self):
        text, titles = self._outputs(False)
        self.assertNotIn("后页独有内容", text)
        self.assertNotIn("附录", titles)

    def test_missing_back_keep_keeps_legacy_rendering_everywhere(self):
        text, titles = self._outputs("missing")
        self.assertIn("后页独有内容", text)
        self.assertIn("附录", titles)

    def test_none_back_keep_keeps_legacy_rendering_everywhere(self):
        text, titles = self._outputs(None)
        self.assertIn("后页独有内容", text)
        self.assertIn("附录", titles)


class RestoredFooterTextTest(unittest.TestCase):
    def source(self):
        return {"type": "footer", "text": "FARRAR, STRAUS AND GIROUX",
                "bbox": [234, 830, 871, 848], "page_idx": 0}

    def restored(self):
        return {"id": 20, "type": "text", "content": "FARRAR, STRAUS AND GIROUX",
                "source_label": "footer", "source_id": "book:20", "page": 1,
                "bbox": [0.234, 0.830, 0.871, 0.848], "level": -1}

    def test_explicit_restored_text_is_rendered_in_front_and_back(self):
        for key in ("front_matter", "back_matter"):
            with self.subTest(key=key):
                pages = {1: [self.source()]}
                structure = {key: [{"page_start": 1, "page_end": 1, "keep": True}]}
                changed = _prefer_popo_page_content(pages, [self.restored()], structure)
                self.assertEqual(changed, 1)
                self.assertEqual(pages[1][0]["type"], "text")
                self.assertIn("FARRAR, STRAUS AND GIROUX", _render_pages_html(1, 1, pages, "", set()))

    def test_verified_imprint_pseudo_arrow_correction_reaches_html(self):
        source = dict(self.source(), _idx=8,
                      text="Princeton University Press ↘ Princeton and Oxford")
        restored = dict(self.restored(), source_id="book:8",
                        content="Princeton University Press\nPrinceton and Oxford")
        pages = {1: [source]}
        changed = _prefer_popo_page_content(pages, [restored], _structure())
        self.assertEqual(changed, 2)
        self.assertEqual(pages[1][0]["type"], "text")
        html = _render_pages_html(1, 1, pages, "", set())
        self.assertIn("Princeton University Press", html)
        self.assertIn("Princeton and Oxford", html)
        self.assertNotIn("↘", html)

    def test_pseudo_arrow_correction_keeps_other_changes_hidden(self):
        corrected = "Princeton University Press\nPrinceton and Oxford"
        for source_id, content in (("book:99", corrected), ("book:8", "Different text")):
            with self.subTest(source_id=source_id, content=content):
                source = dict(self.source(), _idx=8,
                              text="Princeton University Press ↘ Princeton and Oxford")
                restored = dict(self.restored(), source_id=source_id, content=content)
                pages = {1: [source]}
                _prefer_popo_page_content(pages, [restored], _structure())
                self.assertEqual(pages[1][0]["type"], "footer")
                self.assertNotIn("Princeton University Press", _render_pages_html(1, 1, pages, "", set()))

    def test_missing_mismatched_or_ambiguous_restoration_keeps_footer(self):
        block = self.restored()
        for candidates in ([], [dict(block, source_label="text")], [dict(block, page=2)],
                           [dict(block, bbox=None)], [dict(block, content="Different text")],
                           [dict(block, type="page_footnote")], [block, dict(block, id=21)]):
            with self.subTest(candidates=candidates):
                pages = {1: [self.source()]}
                self.assertEqual(_prefer_popo_page_content(pages, candidates, _structure()), 0)
                self.assertEqual(pages[1][0]["type"], "footer")
                self.assertNotIn("FARRAR", _render_pages_html(1, 1, pages, "", set()))

    def test_body_footer_does_not_use_matter_restoration(self):
        pages = {1: [self.source()]}
        self.assertEqual(_prefer_popo_page_content(pages, [self.restored()],
                                                   {"front_matter": [], "back_matter": []}), 0)
        self.assertEqual(pages[1][0]["type"], "footer")

    def test_ambiguous_source_location_keeps_footer_hidden(self):
        for other_type in ("footer", "text"):
            with self.subTest(other_type=other_type):
                pages = {1: [self.source(), dict(self.source(), type=other_type)]}
                self.assertEqual(_prefer_popo_page_content(pages, [self.restored()], _structure()), 0)
                self.assertEqual(pages[1][0]["type"], "footer")

    def test_same_text_at_another_location_does_not_share_restoration(self):
        pages = {1: [self.source(), dict(self.source(), bbox=[100, 100, 500, 120])]}
        self.assertEqual(_prefer_popo_page_content(pages, [self.restored()], _structure()), 1)
        self.assertEqual([block["type"] for block in pages[1]], ["text", "footer"])
        fragment = _render_pages_html(1, 1, pages, "", set())
        self.assertEqual(fragment.count("FARRAR, STRAUS AND GIROUX"), 1)


class RestoredPageNumberTextTest(unittest.TestCase):
    def source(self):
        return {"type": "page_number", "text": "2013年8月", "_idx": "43",
                "bbox": [556, 890, 713, 912], "page_idx": 6}

    def restored(self):
        return {"id": 1675, "type": "text", "content": "2013年8月",
                "source_label": "text", "source_id": "book:43", "page": 7,
                "bbox": [0.556, 0.890, 0.713, 0.912], "level": -1, "contd": -1}

    def structure(self):
        return {"front_matter": [{"page_start": 7, "page_end": 7, "keep": True}],
                "back_matter": []}

    def test_restored_page_number_date_reaches_raw_html(self):
        pages = {7: [self.source()]}
        changed = _prefer_popo_page_content(pages, [self.restored()], self.structure())
        self.assertEqual(changed, 1)
        self.assertEqual(pages[7][0]["type"], "text")
        self.assertIn("2013年8月", _render_pages_html(7, 7, pages, "", set()))

    def test_unrestored_or_mismatched_page_number_stays_hidden(self):
        cases = [[], [dict(self.restored(), source_label="page_number")],
                 [dict(self.restored(), source_id="book:99")],
                 [dict(self.restored(), content="2014年8月")],
                 [dict(self.restored(), contd=1)], [self.restored(), self.restored()]]
        for candidates in cases:
            with self.subTest(candidates=candidates):
                pages = {7: [self.source()]}
                changed = _prefer_popo_page_content(pages, candidates, self.structure())
                self.assertEqual(changed, 0)
                self.assertEqual(pages[7][0]["type"], "page_number")
                self.assertNotIn("2013年8月", _render_pages_html(7, 7, pages, "", set()))
        source = self.source()
        del source["_idx"]
        pages = {7: [source]}
        self.assertEqual(_prefer_popo_page_content(pages, [self.restored()], self.structure()), 0)
        pages = {7: [self.source()]}
        self.assertEqual(_prefer_popo_page_content(pages, [self.restored()], {"front_matter": [], "back_matter": []}), 0)
        for invalid_index in ("not-an-index", None, False, 43.0):
            with self.subTest(invalid_index=invalid_index):
                pages = {7: [dict(self.source(), _idx=invalid_index)]}
                self.assertEqual(_prefer_popo_page_content(
                    pages, [self.restored()], self.structure()), 0)
        pages = {7: [self.source(), dict(self.source(), _idx="99")]}
        self.assertEqual(_prefer_popo_page_content(
            pages, [self.restored()], self.structure()), 0)
        self.assertNotIn("2013年8月", _render_pages_html(7, 7, pages, "", set()))


class RestoredFooterBoundaryTest(unittest.TestCase):
    def test_restored_footer_does_not_merge_with_next_copyright(self):
        source = dict(RestoredFooterTextTest().source(),
                      text="Princeton University Press ↘ Princeton and Oxford")
        restored = dict(RestoredFooterTextTest().restored(),
                        content="Princeton University Press ↘ Princeton and Oxford")
        pages = {1: [source], 2: [{"type": "text", "text": "Copyright © 2015 by Princeton University Press",
                                  "bbox": [183, 129, 820, 219], "page_idx": 1}]}
        popo = [restored, {"id": 21, "type": "text",
                           "content": "Copyright © 2015 by Princeton University Press",
                           "source_label": "text", "source_id": "book:9", "page": 2,
                           "bbox": [0.183, 0.129, 0.820, 0.219], "level": -1, "contd": -1}]
        structure = {"front_matter": [{"page_start": 1, "page_end": 2, "keep": True}]}
        self.assertEqual(_prefer_popo_page_content(pages, popo, structure), 1)
        html = _render_pages_html(1, 2, pages, "", set())
        self.assertEqual(
            html,
            '<p class="no_indent">Princeton University Press ↘ Princeton and Oxford</p>\n'
            '<p>Copyright © 2015 by Princeton University Press</p>')


class ReferenceTextSyncTest(unittest.TestCase):
    def source(self):
        return {"type": "ref_text", "text": "History to the 21 $^{st}$ Century.",
                "bbox": [145, 478, 859, 513], "page_idx": 0}

    def corrected(self):
        return {"id": 1, "type": "text", "content": "History to the 21st Century.",
                "bbox": [0.145, 0.478, 0.859, 0.513], "page": 1,
                "source_label": "ref_text", "level": -1}

    def test_exact_reference_correction_reaches_actual_html(self):
        for key in ("front_matter", "back_matter"):
            with self.subTest(key=key):
                pages = {1: [self.source()]}
                structure = {key: [{"page_start": 1, "page_end": 1}]}
                self.assertEqual(_prefer_popo_page_content(pages, [self.corrected()], structure), 1)
                self.assertEqual(pages[1][0]["type"], "ref_text")
                html = _render_pages_html(1, 1, pages, "", set(), merge=False)
                self.assertIn("History to the 21st Century.", html)
                self.assertNotIn("$^{st}$", html)

    def test_reference_origin_and_unique_location_are_required(self):
        import copy
        corrected = self.corrected()
        for candidates, sources in [
                ([dict(corrected, source_label="text")], [self.source()]),
                ([dict(corrected, type="title")], [self.source()]),
                ([dict(corrected, page=2)], [self.source()]),
                ([dict(corrected, bbox=None)], [self.source()]),
                ([corrected, dict(corrected, id=2)], [self.source()]),
                ([corrected], [self.source(), self.source()]),
                ([corrected], [self.source(), dict(self.source(), type="text")])]:
            with self.subTest(candidates=candidates, sources=sources):
                pages = {1: copy.deepcopy(sources)}
                before = copy.deepcopy(pages)
                self.assertEqual(_prefer_popo_page_content(pages, candidates, _structure()), 0)
                self.assertEqual(pages, before)

    def test_reference_outside_matter_or_at_other_location_is_unchanged(self):
        for structure, corrected in [({}, self.corrected()),
                                     (_structure(), dict(self.corrected(), bbox=[0.1, 0.1, 0.8, 0.2]))]:
            pages = {1: [self.source()]}
            self.assertEqual(_prefer_popo_page_content(pages, [corrected], structure), 0)
            self.assertEqual(pages[1][0], self.source())


class CorrectedMatterNoteTextTest(unittest.TestCase):
    def source(self):
        return {"_idx": "2489", "page_idx": 263, "type": "page_footnote",
                "text": "FICTION\nISBN-13: 978-0-374-29921-7\nISBN-10: 0-374-29921-8",
                "bbox": [111, 846, 300, 889]}

    def corrected(self):
        return {"id": 1893, "page": 264, "type": "text", "level": -1,
                "source_label": "page_footnote", "source_id": "book:2489",
                "content": "FICTION\nISBN-13: 978-0-374-29921-7\nISBN-10: 0-374-29921-8",
                "bbox": [0.111, 0.846, 0.3, 0.889], "contd": -1}

    def structure(self):
        return {"front_matter": [],
                "back_matter": [{"page_start": 264, "page_end": 264, "keep": True}]}

    def test_explicitly_corrected_non_note_is_rendered_as_text(self):
        pages = {264: [self.source()]}
        self.assertEqual(_prefer_popo_page_content(
            pages, [self.corrected()], self.structure()), 1)
        self.assertEqual(pages[264][0]["type"], "text")
        html = _render_pages_html(264, 264, pages, "", set())
        self.assertIn("FICTION", html)
        self.assertNotIn("※", html)

    def test_inverse_alignment_requires_original_note_and_exact_source(self):
        import copy
        corrected = self.corrected()
        for candidates, sources in [
                ([dict(corrected, source_label="text")], [self.source()]),
                ([dict(corrected, type="page_footnote")], [self.source()]),
                ([dict(corrected, content="Different")], [self.source()]),
                ([dict(corrected, source_id="book:999")], [self.source()]),
                ([dict(corrected, bbox=None)], [self.source()]),
                ([corrected, dict(corrected, id=1894)], [self.source()]),
                ([corrected], [self.source(), self.source()])]:
            with self.subTest(candidates=candidates, sources=sources):
                pages = {264: copy.deepcopy(sources)}
                before = copy.deepcopy(pages)
                self.assertEqual(_prefer_popo_page_content(
                    pages, candidates, self.structure()), 0)
                self.assertEqual(pages, before)


class MatterDisplayHeadingTest(unittest.TestCase):
    def product(self, *, label="前言", prefix=False, language=None,
                source_title="前言", back_label="附录", back_title="附录",
                toc_text=False, source_title_level=2, matter_type=None,
                source_type="title"):
        import copy
        import zipfile
        from xml.etree import ElementTree as ET
        temporary = tempfile.TemporaryDirectory(prefix='matter-title-')
        self.addCleanup(temporary.cleanup)
        work = Path(temporary.name) / 'book'
        work.mkdir()
        content = [{"page_idx":0,"type":"title","text":source_title,"text_level":1},
                   {"page_idx":0,"type":"text","text":"前言正文完整保留。"},
                   {"page_idx":1,"type":"title","text":"正文","text_level":1},
                   {"page_idx":1,"type":"text","text":"正文内容。"},
                   {"page_idx":2,"type":"title","text":back_title,"text_level":1},
                   {"page_idx":2,"type":"text","text":"附录内容。"}]
        if prefix:
            content.insert(0, {"page_idx":0,"type":"text","text":"先于标题的文字。"})
        structure = {"metadata":{"title":"测试"},"front_matter":[{"label":label,"page_start":1,"page_end":1,"keep":True}],
                     "back_matter":[{"label":back_label,"page_start":3,"page_end":3}],
                     "body":[{"title":"正文","level":1,"page_start":2,"page_end":2}],"noise_ranges":[]}
        if language is not None:
            structure["metadata"]["language"] = language
        if matter_type is not None:
            structure["front_matter"][0]["type"] = matter_type
        if source_type == "text":
            content[0]["type"] = "text"
            content[0].pop("text_level", None)
        if toc_text:
            content[0]["type"] = "text"
            content[0]["text_level"] = source_title_level
            structure["front_matter"][0]["type"] = "toc"
            structure["engine"] = "popo"
            structure["popo_blocks_file"] = "popo_blocks.json"
            (work / "popo_blocks.json").write_text(json.dumps([
                {"id": 19, "type": "text", "content": source_title,
                 "level": -1, "title_level": source_title_level,
                 "source_label": "text", "source_id": "t:19",
                 "page": 1, "contd": -1}], ensure_ascii=False), encoding="utf-8")
        original = copy.deepcopy(content)
        output = stage3_epub.generate_epub('测试', {'content_list':copy.deepcopy(content),'images_dir':''}, structure, str(work), stem='book')
        with zipfile.ZipFile(output) as archive:
            docs = {n:ET.fromstring(archive.read(n)) for n in archive.namelist() if n.endswith('.xhtml')}
        ns = {'x':'http://www.w3.org/1999/xhtml'}
        body = lambda name: docs[name].find('x:body',ns)
        headings = lambda name:[(''.join(n.itertext()),n.tag.split('}')[-1]) for n in body(name).iter() if n.tag.split('}')[-1] in ['h1','h2','h3']]
        nav = [''.join(n.itertext()) for n in docs['EPUB/nav.xhtml'].findall('.//x:nav//x:a',ns)]
        self.assertEqual(content, original)
        return headings, nav

    def test_same_leading_source_heading_is_not_preceded_by_duplicate_label(self):
        headings, nav = self.product()
        self.assertEqual(headings('EPUB/front_00.xhtml'), [('前言','h2')])
        self.assertEqual(headings('EPUB/back_00.xhtml'), [('附录','h2')])
        self.assertEqual(nav.count('前言'), 1)
        self.assertEqual(nav.count('附录'), 1)

    def test_different_language_label_and_original_heading_both_remain(self):
        headings, _ = self.product(label='Preface')
        self.assertEqual(headings('EPUB/front_00.xhtml'), [('Preface','h1'),('前言','h2')])

    def test_explicit_front_role_uses_english_label_without_source_heading(self):
        for matter_type, label, expected in (("copyright", "版权页", "Copyright"),
                                              ("dedication", "献词", "Dedication")):
            with self.subTest(matter_type=matter_type):
                headings, nav = self.product(label=label, language="en",
                                              matter_type=matter_type, source_type="text")
                self.assertEqual(headings("EPUB/front_00.xhtml"), [(expected, "h1")])
                self.assertIn(expected, nav)
                self.assertNotIn(label, nav)

    def test_unknown_front_role_keeps_original_label(self):
        headings, nav = self.product(label="自定义", language="en",
                                      matter_type="custom", source_type="text")
        self.assertEqual(headings("EPUB/front_00.xhtml"), [("自定义", "h1")])
        self.assertIn("自定义", nav)

    def test_english_cjk_role_label_yields_to_plain_ascii_source_heading(self):
        headings, nav = self.product(label="目录", language="en",
                                     source_title="CONTENTS",
                                     back_label="索引", back_title="INDEX")
        self.assertEqual(headings("EPUB/front_00.xhtml"), [("CONTENTS", "h2")])
        self.assertEqual(headings("EPUB/back_00.xhtml"), [("INDEX", "h2")])
        self.assertIn("CONTENTS", nav)
        self.assertIn("INDEX", nav)
        self.assertNotIn("目录", nav)
        self.assertNotIn("索引", nav)

    def test_toc_text_with_title_level_preserves_source_heading(self):
        headings, nav = self.product(label="目录", language="en",
                                     source_title="CONTENTS", toc_text=True)
        self.assertEqual(headings("EPUB/front_00.xhtml"), [("CONTENTS", "h2")])
        self.assertIn("CONTENTS", nav)
        self.assertNotIn("目录", nav)

    def test_chinese_toc_matching_label_preserves_source_heading(self):
        headings, nav = self.product(label="目录", language="zh",
                                     source_title="目 录", toc_text=True)
        self.assertEqual(headings("EPUB/front_00.xhtml"), [("目 录", "h2")])
        self.assertEqual(nav.count("目录"), 1)
        self.assertNotIn("目 录", nav)

    def test_toc_source_heading_requires_toc_level_and_matching_label(self):
        block = {"id": 4, "type": "text", "content": "目 录",
                 "title_level": 2, "level": -1, "page": 2, "contd": -1,
                 "source_label": "text", "source_id": "t:6",
                 "bbox": [0.4, 0.1, 0.6, 0.13], "image": -1}
        base = {"type": "toc", "label": "目录", "page_start": 2, "page_end": 2}
        cases = [
            (dict(base, type="preface"), block),
            (dict(base, label="其他"), block),
            (dict(base, page_start=3, page_end=3), block),
            (base, dict(block, title_level=None)),
            (base, dict(block, type="title")),
        ]
        for matter, candidate in cases:
            with self.subTest(matter=matter, candidate=candidate):
                self.assertIsNone(stage3_epub._explicit_toc_source_title(matter, [candidate]))
        body = "<p>目 录</p>"
        self.assertEqual(stage3_epub._matter_content_with_label("目录", body, "目 录"),
                         "<h1>目录</h1>\n<h2>目 录</h2>")

    def test_toc_text_without_title_level_keeps_original_role(self):
        headings, nav = self.product(label="目录", language="en",
                                     source_title="CONTENTS", toc_text=True,
                                     source_title_level=None)
        self.assertEqual(headings("EPUB/front_00.xhtml"), [("目录", "h1")])
        self.assertIn("目录", nav)

    def test_non_ascii_source_does_not_trigger_label_removal(self):
        headings, nav = self.product(label="版权页", language="en",
                                     source_title="前言")
        self.assertEqual(headings("EPUB/front_00.xhtml"),
                         [("版权页", "h1"), ("前言", "h2")])
        self.assertIn("版权页", nav)

    def test_later_heading_does_not_suppress_page_label(self):
        headings, _ = self.product(prefix=True)
        self.assertEqual(headings('EPUB/front_00.xhtml'), [('前言','h1'),('前言','h2')])

    def test_hidden_or_ambiguous_heading_is_not_treated_as_matching(self):
        for body in ['<h2 hidden>前言</h2>', '<h2><span hidden>前言</span></h2>',
                     '<h2><em>前言</em></h2>', '<!-- uncertain --><h2>前言</h2>', '<h2>前言一</h2>', '<p>前言</p>']:
            with self.subTest(body=body):
                self.assertTrue(stage3_epub._matter_content_with_label('前言',body).startswith('<h1>前言</h1>'))


class PopoInsertTextMatterTest(unittest.TestCase):
    def test_after_id_anchor_keeps_back_cover_text_order_in_epub(self):
        import zipfile
        from xml.etree import ElementTree as ET
        temporary = tempfile.TemporaryDirectory(prefix="insert-text-matter-")
        self.addCleanup(temporary.cleanup)
        work = Path(temporary.name)
        content = [{"page_idx": 170, "type": "title", "text": "全球唯一中文本",
                    "text_level": 1, "bbox": [0.134, 0.052, 0.707, 0.112]},
                   {"page_idx": 170, "type": "text", "text": "第一行",
                    "bbox": [0.131, 0.13, 0.769, 0.19]},
                   {"page_idx": 170, "type": "text", "text": "后续",
                    "bbox": [0.129, 0.52, 0.774, 0.734]}]
        (work / "popo_blocks.json").write_text(
            json.dumps(self._blocks(), ensure_ascii=False), encoding="utf-8")
        structure = {
            "engine": "hybrid", "metadata": {"title": "测试书", "language": "zh"},
            "front_matter": [], "back_matter": [{"type": "back_cover", "label": "封底",
                                                 "page_start": 171, "page_end": 171, "keep": True}],
            "body": [], "noise_ranges": [], "popo_blocks_file": "popo_blocks.json",
        }
        output = stage3_epub.generate_epub(
            "测试书", {"content_list": content, "images_dir": ""}, structure, str(work))
        with zipfile.ZipFile(output) as archive:
            root = ET.fromstring(archive.read("EPUB/back_00.xhtml"))
        paragraphs = ["".join(node.itertext()) for node in root.iter()
                      if node.tag.rsplit("}", 1)[-1] == "p"]
        self.assertEqual(paragraphs, ["第一行", "第二行", "后续"])

    def test_explicit_after_and_before_id_define_page_order(self):
        import copy
        blocks = self._real_blocks()
        original = copy.deepcopy(blocks)
        structure = {"front_matter": [], "back_matter": [
            {"page_start": 171, "page_end": 171}]}
        expected = {
            "after": ["全球唯一中文本", "第一行", "第二行", "后续"],
            "before": ["全球唯一中文本", "第二行", "第一行", "后续"],
        }
        with tempfile.TemporaryDirectory(prefix="insert-text-order-") as workdir:
            for direction, texts in expected.items():
                with self.subTest(direction=direction):
                    candidate = copy.deepcopy(blocks)
                    candidate[2]["_bca_insert_anchor"]["direction"] = direction
                    pages = self._real_pages()
                    stage3_epub._prefer_popo_page_content(
                        pages, candidate, structure, workdir)
                    self.assertEqual([item["text"] for item in pages[171]], texts)
                    self.assertEqual(candidate[2]["_bca_insert_anchor"], {
                        "direction": direction, "anchor_id": 1526})
                    self.assertEqual(candidate[2]["source_label"], "bca_insert_text")
                    self.assertIsNone(candidate[2]["bbox"])
            self.assertEqual(blocks, original)

    def test_insert_text_merge_is_idempotent_and_fails_closed(self):
        import copy
        blocks = self._real_blocks()
        original = copy.deepcopy(blocks)
        structure = {"front_matter": [], "back_matter": [
            {"page_start": 171, "page_end": 171}]}
        with tempfile.TemporaryDirectory(prefix="insert-text-merge-") as workdir:
            pages = self._real_pages()
            stage3_epub._prefer_popo_page_content(pages, blocks, structure, workdir)
            self.assertEqual([item["text"] for item in pages[171]],
                             ["全球唯一中文本", "第一行", "第二行", "后续"])
            self.assertEqual(pages[171][2]["source_id"], "book:bca_insert_text:p171:i0")
            self.assertIsNone(pages[171][2]["bbox"])
            self.assertEqual(blocks, original)
            stage3_epub._prefer_popo_page_content(pages, blocks, structure, workdir)
            self.assertEqual(len(pages[171]), 4)
            for changes in (
                {"type": "title"},
                {"bbox": [0.131, 0.161, 0.769, 0.19]},
                {"source_id": ""},
                {"content": ""},
                {"page": 170},
                {"_bca_insert_anchor": None},
                {"_bca_insert_anchor": {}},
                {"_bca_insert_anchor": {"direction": "above", "anchor_id": 1526}},
                {"_bca_insert_anchor": {"direction": "after", "anchor_id": "1526"}},
                {"_bca_insert_anchor": {"direction": "after", "anchor_id": True}},
                {"_bca_insert_anchor": {"direction": "after", "anchor_id": 9999}},
                {"_bca_insert_anchor": {"direction": "after", "anchor_id": 1531}},
            ):
                candidate_pages = copy.deepcopy(pages)
                before = copy.deepcopy(candidate_pages)
                candidate = copy.deepcopy(blocks)
                candidate[2].update(changes)
                stage3_epub._prefer_popo_page_content(candidate_pages, candidate, structure, workdir)
                self.assertEqual(candidate_pages, before, changes)
            orphan_pages = {171: []}
            stage3_epub._prefer_popo_page_content(orphan_pages, [blocks[2]], structure, workdir)
            self.assertEqual(orphan_pages[171], [])
            for mutate in (
                lambda candidate: candidate.append(dict(candidate[2], id=1532)),
                lambda candidate: candidate.append(copy.deepcopy(candidate[1])),
                lambda candidate: candidate[1].update(page=170),
                lambda candidate: candidate[1].update(source_id="book:unknown"),
                lambda candidate: candidate[1].update(source_id=None),
            ):
                candidate_pages = copy.deepcopy(pages)
                before = copy.deepcopy(candidate_pages)
                candidate = copy.deepcopy(blocks)
                mutate(candidate)
                stage3_epub._prefer_popo_page_content(candidate_pages, candidate, structure, workdir)
                self.assertEqual(candidate_pages, before)
            candidate_pages = copy.deepcopy(pages)
            candidate_pages[171].pop(1)
            before = copy.deepcopy(candidate_pages)
            stage3_epub._prefer_popo_page_content(candidate_pages, blocks, structure, workdir)
            self.assertEqual(candidate_pages, before)
            stage3_epub._prefer_popo_page_content(candidate_pages, blocks, structure, "")
            self.assertEqual(candidate_pages, before)

    @classmethod
    def _real_blocks(cls):
        blocks = cls._blocks()
        for block, source_index in zip(blocks, (1903, 1904, None, 1905)):
            if source_index is not None:
                block["source_id"] = "book:{}".format(source_index)
        return blocks

    @staticmethod
    def _real_pages():
        return {171: [
            {"_idx": "1903", "type": "title", "text": "全球唯一中文本",
             "text_level": 1, "bbox": [0.134, 0.052, 0.707, 0.112]},
            {"_idx": "1904", "type": "text", "text": "第一行",
             "bbox": [0.131, 0.13, 0.769, 0.19]},
            {"_idx": "1905", "type": "text", "text": "后续",
             "bbox": [0.129, 0.52, 0.774, 0.734]},
        ]}

    @staticmethod
    def _blocks():
        return [
            {"id": 1525, "type": "title", "content": "全球唯一中文本",
             "source_label": "text", "source_id": "book:0", "title_level": 1,
             "bbox": [0.134, 0.052, 0.707, 0.112], "page": 171,
             "level": 1, "contd": -1, "image": -1},
            {"id": 1526, "type": "text", "content": "第一行",
             "source_label": "text", "source_id": "book:1",
             "bbox": [0.131, 0.13, 0.769, 0.19], "page": 171,
             "level": -1, "contd": -1, "image": -1},
            {"id": 1531, "type": "text", "content": "第二行",
             "source_label": "bca_insert_text", "source_id": "book:bca_insert_text:p171:i0",
             "bbox": None, "page": 171, "level": -1, "contd": -1, "image": -1,
             "_bca_insert_anchor": {"direction": "after", "anchor_id": 1526}},
            {"id": 1527, "type": "text", "content": "后续",
             "source_label": "text", "source_id": "book:2",
             "bbox": [0.129, 0.52, 0.774, 0.734], "page": 171,
             "level": -1, "contd": -1, "image": -1},
        ]


class NestedImageFootnoteTextTest(unittest.TestCase):
    def test_reviewed_nested_text_reaches_epub_without_relabeling_source(self):
        import zipfile
        from xml.etree import ElementTree as ET
        with tempfile.TemporaryDirectory(prefix="nested-image-footnote-") as workdir:
            work = Path(workdir)
            (work / "popo_blocks.json").write_text(
                json.dumps(self._popo(), ensure_ascii=False), encoding="utf-8")
            structure = {
                "engine": "hybrid", "metadata": {"title": "测试书", "language": "zh"},
                "front_matter": [{"type": "dedication", "label": "彩插",
                                  "page_start": 3, "page_end": 3, "keep": True}],
                "back_matter": [], "body": [], "noise_ranges": [],
                "popo_blocks_file": "popo_blocks.json",
            }
            raw = [block for page in self._pages().values() for block in page]
            output = stage3_epub.generate_epub(
                "测试书", {"content_list": raw, "images_dir": ""}, structure, str(work))
            with zipfile.ZipFile(output) as archive:
                root = ET.fromstring(archive.read("EPUB/front_00.xhtml"))
            paragraphs = ["".join(node.itertext()) for node in root.iter()
                          if node.tag.rsplit("}", 1)[-1] == "p"]
            self.assertIn("已核新文", paragraphs)
            self.assertNotIn("原文", "\n".join(paragraphs))
            saved = json.loads((work / "popo_blocks.json").read_text(encoding="utf-8"))
            self.assertEqual(saved, self._popo())
            self.assertEqual(saved[1]["type"], "image_footnote")
            self.assertEqual(saved[1]["source_label"], "image")
            self.assertEqual(saved[1]["source_id"], "book:19.fn0")

    def test_nested_text_requires_valid_unique_parent_and_raw_location(self):
        import copy
        structure = {"front_matter": [{"page_start": 3, "page_end": 3}],
                     "back_matter": []}
        original_blocks = self._popo()
        pages = self._pages()
        stage3_epub._prefer_popo_page_content(pages, original_blocks, structure, "")
        self.assertEqual(pages[3][0]["text"], "已核新文")
        self.assertEqual(pages[3][0]["_idx"], "18")
        self.assertEqual(original_blocks, self._popo())
        for changes in (
            {"type": "table_footnote"},
            {"source_label": "text"},
            {"source_id": "book:19"},
            {"source_id": "book:18.fn0"},
            {"image": 999},
            {"contd": 0},
            {"bbox": [0.1, 0.1, 0.2, 0.2]},
        ):
            with self.subTest(changes=changes):
                candidate = copy.deepcopy(original_blocks)
                candidate[1].update(changes)
                candidate_pages = self._pages()
                before = copy.deepcopy(candidate_pages)
                stage3_epub._prefer_popo_page_content(candidate_pages, candidate, structure, "")
                self.assertEqual(candidate_pages, before)
        for changes in (
            {"source_label": "text"},
            {"source_id": "book:18"},
            {"bbox": [0.0, 0.9, 0.1, 0.95]},
        ):
            with self.subTest(parent_changes=changes):
                candidate = copy.deepcopy(original_blocks)
                candidate[0].update(changes)
                candidate_pages = self._pages()
                before = copy.deepcopy(candidate_pages)
                stage3_epub._prefer_popo_page_content(candidate_pages, candidate, structure, "")
                self.assertEqual(candidate_pages, before)
        for candidate in (
            original_blocks[1:],
            original_blocks + [copy.deepcopy(original_blocks[0])],
            original_blocks + [dict(original_blocks[1], id=999)],
        ):
            with self.subTest(duplicate_or_missing_parent=len(candidate)):
                candidate_pages = self._pages()
                before = copy.deepcopy(candidate_pages)
                stage3_epub._prefer_popo_page_content(candidate_pages, candidate, structure, "")
                self.assertEqual(candidate_pages, before)

    @staticmethod
    def _popo():
        return [
            {"id": 16, "type": "image", "content": None,
             "bbox": [0.085, 0.143, 0.912, 0.56], "source_label": "image",
             "source_id": "book:19", "page": 3, "level": -1, "contd": -1, "image": -1},
            {"id": 18, "type": "image_footnote", "content": "已核新文",
             "bbox": [0.112, 0.57, 0.673, 0.583], "source_label": "image",
             "source_id": "book:19.fn0", "page": 3, "level": -1, "contd": -1, "image": 16},
        ]

    @staticmethod
    def _pages():
        return {3: [
            {"_idx": "18", "page_idx": 2, "type": "text", "text": "原文",
             "bbox": [112, 570, 673, 583]},
            {"_idx": "19", "page_idx": 2, "type": "image", "text": None,
             "bbox": [85, 143, 912, 560]},
        ]}


class IndexLineBreakTest(unittest.TestCase):
    def test_explicit_index_preserves_source_line_breaks(self):
        """病例245：索引行保留由显式类型决定，不猜普通段内条目。"""
        import zipfile
        for matter_type in ("index", "bibliography"):
            with self.subTest(matter_type=matter_type), tempfile.TemporaryDirectory() as td:
                content = [
                    {"page_idx": 0, "type": "title", "text": "INDEX", "text_level": 2},
                    {"page_idx": 0, "type": "text",
                     "text": "Acemoglu, Daron, 39\nAdams, John, 66"},
                    {"page_idx": 1, "type": "title", "text": "Chapter", "text_level": 1},
                    {"page_idx": 1, "type": "text", "text": "正文。"},
                ]
                structure = {
                    "metadata": {"title": "Index", "language": "en"},
                    "front_matter": [],
                    "back_matter": [{"type": matter_type, "label": "INDEX",
                                     "page_start": 1, "page_end": 1, "keep": True}],
                    "noise_ranges": [],
                }
                output = stage3_epub.generate_epub(
                    "Index", {"content_list": content, "images_dir": ""}, structure, td)
                with zipfile.ZipFile(output) as archive:
                    html = archive.read("EPUB/back_00.xhtml").decode("utf-8")
                    css = archive.read("EPUB/style/default.css").decode("utf-8")
                if matter_type == "index":
                    self.assertIn('<p class="index-lines">Acemoglu, Daron, 39\nAdams, John, 66</p>', html)
                    self.assertIn("p.index-lines", css)
                    self.assertIn("white-space: pre-line", css)
                else:
                    self.assertIn("<p>Acemoglu, Daron, 39\nAdams, John, 66</p>", html)
                    self.assertNotIn('class="index-lines"', html)


class TocSourceBlockBoundaryTest(unittest.TestCase):
    def test_toc_single_line_source_blocks_stay_separate(self):
        raw = [
            {"_idx": "25", "type": "text",
             "text": "CHAPTER 4 Three Models of Democratic Meritocracy 151"},
            {"_idx": "26", "type": "text",
             "text": "CONCLUDING THOUGHTS: REALIZING THE CHINA MODEL 179"},
        ]
        popo = [
            {"id": block_id, "type": "text", "content": block["text"],
             "level": -1, "page": 8, "source_id": f"book:{block_id}", "contd": -1}
            for block_id, block in zip((25, 26), raw)
        ]
        html = stage3_epub._render_pages_html(
            8, 8, {8: raw}, "", set(), preserve_index_lines=True,
            popo_blocks=popo)
        self.assertEqual(
            html,
            '<p class="index-lines">CHAPTER 4 Three Models of Democratic Meritocracy 151</p>\n'
            '<p class="index-lines">CONCLUDING THOUGHTS: REALIZING THE CHINA MODEL 179</p>')

    def test_toc_explicit_contd_does_not_create_raw_merge(self):
        raw = [{"_idx": "25", "type": "text", "text": "An extended "},
               {"_idx": "26", "type": "text", "text": "description"}]
        popo = [
            {"id": 25, "type": "text", "content": raw[0]["text"],
             "level": -1, "page": 8, "source_id": "book:25", "contd": 26},
            {"id": 26, "type": "text", "content": raw[1]["text"],
             "level": -1, "page": 8, "source_id": "book:26", "contd": -1},
        ]
        html = stage3_epub._render_pages_html(
            8, 8, {8: raw}, "", set(), preserve_index_lines=True,
            popo_blocks=popo)
        self.assertEqual(
            html,
            '<p class="index-lines">An extended </p>\n'
            '<p class="index-lines">description</p>')

    def test_toc_missing_contd_target_does_not_merge(self):
        raw = [{"_idx": "25", "type": "text", "text": "An extended "},
               {"_idx": "26", "type": "text", "text": "description"}]
        popo = [
            {"id": 25, "type": "text", "content": raw[0]["text"],
             "level": -1, "page": 8, "source_id": "book:25", "contd": 99},
            {"id": 26, "type": "text", "content": raw[1]["text"],
             "level": -1, "page": 8, "source_id": "book:26", "contd": -1},
        ]
        html = stage3_epub._render_pages_html(
            8, 8, {8: raw}, "", set(), preserve_index_lines=True,
            popo_blocks=popo)
        self.assertEqual(
            html,
            '<p class="index-lines">An extended </p>\n'
            '<p class="index-lines">description</p>')


class ReferenceOrdinalSupTest(unittest.TestCase):
    def test_ref_text_converts_only_ordinal_sup(self):
        block = {"type": "ref_text",
                 "text": "History to 21 $^{st}$ Century. See note $^{7}$."}
        html = stage3_epub._render_block_to_html(block, "", False)
        self.assertIn("21 <sup>st</sup> Century", html)
        self.assertIn("See note $^{7}$.", html)


class TocLineBreakTest(unittest.TestCase):
    def test_only_explicit_toc_preserves_source_line_breaks(self):
        import zipfile
        for matter_type in ("toc", "preface"):
            with self.subTest(matter_type=matter_type), tempfile.TemporaryDirectory() as td:
                content = [
                    {"page_idx": 0, "type": "title", "text": "CONTENTS", "text_level": 2},
                    {"page_idx": 0, "type": "text", "text": "Acknowledgments\nix"},
                    {"page_idx": 1, "type": "title", "text": "Chapter", "text_level": 1},
                    {"page_idx": 1, "type": "text", "text": "正文。"},
                ]
                structure = {
                    "metadata": {"title": "Contents", "language": "en"},
                    "front_matter": [{"type": matter_type, "label": "目录",
                                      "page_start": 1, "page_end": 1, "keep": True}],
                    "back_matter": [], "noise_ranges": [],
                }
                output = stage3_epub.generate_epub(
                    "Contents", {"content_list": content, "images_dir": ""}, structure, td)
                with zipfile.ZipFile(output) as archive:
                    html = archive.read("EPUB/front_00.xhtml").decode("utf-8")
                if matter_type == "toc":
                    self.assertIn('<p class="index-lines">Acknowledgments\nix</p>', html)
                else:
                    self.assertNotIn('class="index-lines"', html)


class ReferenceContinuationTest(unittest.TestCase):
    """病例318：书目显式ref_text续段，不改变独立条目。"""

    def _render(self, shape="valid"):
        import json
        import zipfile
        raw = [
            {"page_idx": 0, "type": "ref_text",
             "text": "Kwok, Kian-Woon. “The Social Architect: Goh Keng Swee.” In Lee’s Lieutenants: Sin-",
             "bbox": [145, 855, 857, 873]},
            {"page_idx": 1, "type": "ref_text",
             "text": "gapore's Old Guard, ed. Peng Er Lam and Kevin Tan. St. Leonards, N.S.W.: Allen & Unwin, 1999.",
             "bbox": [160, 100, 852, 135]},
            {"page_idx": 1, "type": "ref_text",
             "text": "Lam, Peng Er. “The Voters Speak: Voices, Choices and Implications.”",
             "bbox": [138, 150, 850, 185]},
        ]
        blocks = [
            {"id": 1384, "type": "text", "content": raw[0]["text"],
             "bbox": [0.145, 0.855, 0.857, 0.873], "source_label": "ref_text",
             "source_id": "fixture:0", "page": 1, "contd": 1385, "level": -1},
            {"id": 1385, "type": "text", "content": raw[1]["text"],
             "bbox": [0.16, 0.1, 0.852, 0.135], "source_label": "ref_text",
             "source_id": "fixture:1", "page": 2, "contd": -1, "level": -1},
            {"id": 1386, "type": "text", "content": raw[2]["text"],
             "bbox": [0.138, 0.15, 0.85, 0.185], "source_label": "ref_text",
             "source_id": "fixture:2", "page": 2, "contd": -1, "level": -1},
        ]
        structure = {
            "engine": "hybrid", "metadata": {"title": "References", "language": "en"},
            "front_matter": [], "body": [], "noise_ranges": [], "toc_entries": [],
            "back_matter": [{"type": "bibliography", "label": "SELECTED BIBLIOGRAPHY",
                             "page_start": 1, "page_end": 2, "keep": True}],
            "popo_blocks_file": "popo_blocks.json",
        }
        if shape == "wrong_label":
            for block in blocks:
                block["source_label"] = "text"
        elif shape == "missing_target":
            blocks[0]["contd"] = 999
        elif shape == "duplicate_ids":
            blocks[1]["source_id"] = "fixture:0"
        elif shape == "nonadjacent":
            raw[1]["page_idx"] = 2
            blocks[1]["page"] = 3
            structure["back_matter"][0]["page_end"] = 3
        with tempfile.TemporaryDirectory(prefix="ref-contd-") as td:
            work = Path(td)
            (work / "popo_blocks.json").write_text(
                json.dumps(blocks, ensure_ascii=False), encoding="utf-8")
            output = stage3_epub.generate_epub(
                "References", {"content_list": raw, "images_dir": ""},
                structure, str(work), stem="book")
            with zipfile.ZipFile(output) as archive:
                return archive.read("EPUB/back_00.xhtml").decode("utf-8")

    def test_declared_reference_contd_is_merged_without_joining_next_entry(self):
        html = self._render()
        self.assertEqual(html.count("Singapore's Old Guard"), 1, html)
        self.assertNotIn("Sin-", html)
        self.assertEqual(html.count("<p>Lam, Peng Er."), 1, html)

    def test_reference_contd_requires_a_valid_unique_relation(self):
        for shape in ("wrong_label", "missing_target", "duplicate_ids", "nonadjacent"):
            with self.subTest(shape=shape):
                html = self._render(shape)
                self.assertIn("Sin-</p>", html)
                self.assertIn("<p>gapore's Old Guard", html)
                self.assertEqual(html.count("<p>Lam, Peng Er."), 1, html)


class RemovedRawBlockTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="removed-raw-visual-")
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name)
        self.workdir = self.base / "run/book/work/innocent"
        self.workdir.mkdir(parents=True)
        self.archive = self.base / "run/book/archive"
        self.archive.mkdir()
        self.matter = {
            "front_matter": [{"page_start": 1, "page_end": 300, "keep": True}],
            "back_matter": [], "noise_ranges": [],
        }

    def _write_removal(self, source_id="innocent:16", page=8, block_type="table",
                       source_label=None, content=None, bbox=None):
        block = {"id": 17, "type": block_type,
                 "source_label": source_label or block_type,
                 "source_id": source_id, "page": page, "content": content}
        if bbox is not None:
            block["bbox"] = bbox
        record = {"removed_at": "2026-11-16T02:00:00+0800",
                  "reason": "test removal", "evidence": "test page", "block": block}
        (self.archive / "removed_blocks_test.jsonl").write_text(
            json.dumps(record) + "\n", encoding="utf-8")

    def _render(self, pages, popo=None, structure=None):
        _prefer_popo_page_content(
            pages, popo if popo is not None else [{"source_id": "innocent:bca_insert_image:p8:i0"}],
            structure or self.matter, workdir=str(self.workdir))
        return pages

    def test_removed_raw_table_is_not_reintroduced(self):
        self._write_removal()
        pages = {8: [{"_idx": "16", "type": "table", "page_idx": 7,
                      "table_body": "<table><tr><td>Map label</td></tr></table>"}]}
        self.assertEqual(self._render(pages)[8], [])

    def test_removed_raw_image_is_not_reintroduced_but_text_stays(self):
        self._write_removal(source_id="jinling:1916", page=225, block_type="image")
        self.workdir = self.workdir.with_name("jinling")
        self.workdir.mkdir()
        image = {"_idx": "1916", "type": "image", "page_idx": 224,
                 "img_path": "images/old_barcode.jpg"}
        text = {"_idx": "1917", "type": "text", "page_idx": 224, "text": "定价"}
        pages = self._render({225: [image, text]})
        self.assertEqual(pages[225], [text])

    def test_restored_source_is_not_suppressed(self):
        self._write_removal(source_id="jinling:1916", page=225, block_type="image")
        self.workdir = self.workdir.with_name("jinling")
        self.workdir.mkdir()
        image = {"_idx": "1916", "type": "image", "page_idx": 224,
                 "img_path": "images/restored.jpg"}
        restored = {"type": "image", "source_id": "jinling:1916", "page": 225}
        self.assertEqual(self._render({225: [image]}, [restored])[225], [image])

    def test_removed_raw_text_is_not_reintroduced(self):
        content = "The Ground Truth image displays ____."
        self._write_removal(
            source_id="artelectronics:22", page=4, block_type="text",
            content=content, bbox=[0.0, 0.0, 0.996, 0.992])
        self.workdir = self.workdir.with_name("artelectronics")
        self.workdir.mkdir()
        removed = {"_idx": "22", "type": "text", "page_idx": 3,
                   "text": "The Ground Truth image displays \\_\\_\\_\\_.",
                   "bbox": [0, 0, 996, 992]}
        retained = {"_idx": "23", "type": "text", "page_idx": 3,
                    "text": "keep this source", "bbox": [0, 0, 1, 1]}
        self.assertEqual(self._render({4: [removed, retained]})[4], [retained])

    def test_removed_raw_code_is_not_reintroduced(self):
        content = '```txt\n"zip_password": "example",\n```'
        self._write_removal(
            source_id="feiniao:1243", page=195, block_type="text",
            source_label="code", content=content,
            bbox=[0.047, 0.224, 0.318, 0.239])
        self.workdir = self.workdir.with_name("feiniao")
        self.workdir.mkdir()
        removed = {"_idx": "1243", "type": "code", "page_idx": 194,
                   "code_body": content, "bbox": [47, 224, 318, 239]}
        retained = {"_idx": "1244", "type": "text", "page_idx": 194,
                    "text": "Document generated by the source.", "bbox": [37, 23, 653, 56]}
        self.assertEqual(self._render({195: [removed, retained]})[195], [retained])

    def test_removed_raw_text_duplicate_identity_does_not_suppress(self):
        content = "The Ground Truth image displays ____."
        self._write_removal(
            source_id="artelectronics:22", page=4, block_type="text",
            content=content, bbox=[0.0, 0.0, 0.996, 0.992])
        self.workdir = self.workdir.with_name("artelectronics")
        self.workdir.mkdir()
        matching = {"_idx": "22", "type": "text", "page_idx": 3,
                    "text": "The Ground Truth image displays \\_\\_\\_\\_.",
                    "bbox": [0, 0, 996, 992]}
        different = dict(matching, text="a different block with a duplicate identity")
        self.assertEqual(self._render({4: [matching, different]})[4],
                         [matching, different])

    def test_removed_raw_text_restored_source_is_not_suppressed(self):
        content = "The Ground Truth image displays ____."
        self._write_removal(
            source_id="artelectronics:22", page=4, block_type="text",
            content=content, bbox=[0.0, 0.0, 0.996, 0.992])
        self.workdir = self.workdir.with_name("artelectronics")
        self.workdir.mkdir()
        raw = {"_idx": "22", "type": "text", "page_idx": 3,
               "text": "The Ground Truth image displays \\_\\_\\_\\_.",
               "bbox": [0, 0, 996, 992]}
        restored = {"type": "text", "source_id": "artelectronics:22", "page": 4}
        self.assertEqual(self._render({4: [raw]}, [restored])[4], [raw])

    def test_removed_raw_text_requires_matching_identity(self):
        content = "The Ground Truth image displays ____."
        self._write_removal(
            source_id="artelectronics:22", page=4, block_type="text",
            content=content, bbox=[0.0, 0.0, 0.996, 0.992])
        self.workdir = self.workdir.with_name("artelectronics")
        self.workdir.mkdir()
        raw = {"_idx": "22", "type": "text", "page_idx": 3,
               "text": "The Ground Truth image displays \\_\\_\\_\\_.",
               "bbox": [0, 0, 996, 992]}
        variants = [
            dict(raw, _idx="23"),
            dict(raw, page_idx=4),
            dict(raw, type="title"),
            dict(raw, text="different source text"),
            dict(raw, bbox=[0, 0, 995, 992]),
        ]
        for variant in variants:
            with self.subTest(variant=variant):
                self.assertEqual(self._render({4: [dict(variant)]})[4], [variant])

    def test_missing_or_invalid_ledger_does_not_suppress(self):
        raw = {"_idx": "16", "type": "table", "page_idx": 7, "table_body": "<table/>"}
        self.workdir = self.base / "plain/book"
        self.workdir.mkdir(parents=True)
        self.assertEqual(self._render({8: [raw]})[8], [raw])
        self.workdir = self.base / "run/book/work/innocent"
        (self.archive / "removed_blocks_bad.jsonl").write_text("{broken\n", encoding="utf-8")
        self.assertEqual(self._render({8: [dict(raw)]})[8], [raw])

    def test_unretained_or_noise_page_does_not_suppress(self):
        self._write_removal()
        raw = {"_idx": "16", "type": "table", "page_idx": 7, "table_body": "<table/>"}
        for structure in [
            {"front_matter": [{"page_start": 8, "page_end": 8, "keep": False}],
             "back_matter": [], "noise_ranges": []},
            {"front_matter": [{"page_start": 8, "page_end": 8, "keep": True}],
             "back_matter": [], "noise_ranges": [{"pages": [8]}]},
        ]:
            with self.subTest(structure=structure):
                self.assertEqual(self._render({8: [dict(raw)]}, structure=structure)[8], [raw])


    def test_malformed_current_source_is_ignored_without_error(self):
        self._write_removal()
        raw = {"_idx": "16", "type": "table", "page_idx": 7, "table_body": "<table/>"}
        pages = self._render({8: [raw]}, [{"source_id": ["jinling:16"]}])
        self.assertEqual(pages[8], [])


    def _fallback_table(self, mark):
        return {"id": 17, "type": "table", "source_label": "table",
                "source_id": "innocent:16", "page": 8, "content": "",
                "bbox": [0.075, 0.251, 0.924, 0.729], "contd": -1,
                "level": -1, "image": -1, "table_merge": -1,
                "render_as_image": mark}

    def test_current_table_image_fallback_supersedes_raw_table(self):
        asset = self.workdir / "assets/map_p008.png"
        _write_png(asset)
        mark = {"source": "pdf_crop", "asset": "assets/map_p008.png",
                "pages": [8], "block_ids": [17], "primary_block_id": 17}
        raw = {"_idx": "16", "type": "table", "page_idx": 7, "table_body": "<table/>"}
        pages = self._render({8: [raw]}, [self._fallback_table(mark)])
        self.assertFalse(any(block.get("_idx") == "16" for block in pages[8]))
        self.assertEqual([block.get("render_as_image") for block in pages[8]], [mark])

    def test_invalid_image_fallback_keeps_raw_table(self):
        raw = {"_idx": "16", "type": "table", "page_idx": 7, "table_body": "<table/>"}
        for mark in [
            {"source": "pdf_crop", "asset": "assets/missing.png",
             "pages": [8], "block_ids": [17], "primary_block_id": 17},
            {"source": "pdf_crop", "asset": "assets/map_p008.png",
             "pages": [8], "block_ids": [17], "primary_block_id": 18},
        ]:
            with self.subTest(mark=mark):
                pages = self._render({8: [dict(raw)]}, [self._fallback_table(mark)])
                self.assertEqual(pages[8], [raw])


if __name__ == "__main__":
    unittest.main(verbosity=2)
