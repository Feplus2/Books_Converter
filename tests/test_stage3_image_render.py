"""tests/test_stage3_image_render.py — 渲染层图片资产/表格图片兜底单测（阶段2a 新口径）。

覆盖（新文件，避免与 Lead 的 test_bca_epub_tools/test_stage3_render_consistency 冲突）：
- stage3_epub._render_block_to_html：popo image 块 asset 渲染、表格 render_as_image
  渲染、asset 越界（../、绝对路径）窄守卫不渲染；
- _prefer_popo_page_content：前/后页补入 popo-only 视觉块（image / 表格图片兜底），
  同 bbox 文本同步逻辑不变，重复调用不重复插入；
- build_units：正文 image 块 asset 与表格兜底进入 md/tex 单元 HTML；
- 端到端 render_outputs(epub,md,tex)：
  * EPUB 内 images/<资产> 注册、章节 XHTML 出现 img、跨页表格兜底只渲染一次；
  * 前页扉页肖像图片进入 front_xx.xhtml；
  * md/tex 产物出现图片链接且 images/ 有资产副本；
  * EPUB validate valid；
- 资产缺失时渲染不崩、不产生悬空图链接，表格兜底回退 HTML 表（内容不丢）。

全部用临时 workdir 合成小书 + 现场生成 fitz 小 PDF，只写 tempdir，不碰仓库产物。
运行：.venv/Scripts/python.exe tests/test_stage3_image_render.py
"""

import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

import stage3_epub  # noqa: E402
import stage3_export  # noqa: E402
import bca.render_tools  # noqa: F401,E402  —— import 触发 @tool 注册
from bca.context import BcaContext  # noqa: E402
from bca.registry import call_tool  # noqa: E402

try:
    import fitz  # PyMuPDF：造小 PDF
except ImportError:  # pragma: no cover
    fitz = None

try:
    from PIL import Image  # Pillow：造小资产
except ImportError:  # pragma: no cover
    Image = None

BOOK = "imgbook"
TITLE = "图片渲染测试"

SIMPLE_TABLE = (
    '<table><thead><tr><th>项目</th><th>数值</th></tr></thead>'
    '<tbody><tr><td>甲</td><td>1</td></tr></tbody></table>')


def _structure():
    return {
        "engine": "popo",
        "metadata": {"title": TITLE, "authors": ["测试作者"],
                     "translator": None, "publisher": None,
                     "language": "zh"},
        "toc_entries": [],
        "toc_source": None,
        # 扉页区间：popo-only 图片块要靠 _prefer_popo_page_content 补进 EPUB 前页
        "front_matter": [{"type": "portrait", "label": "扉页",
                          "page_start": 1, "page_end": 1, "keep": True}],
        "back_matter": [],
        "noise_ranges": [],
        "popo_blocks_file": "popo_blocks.json",
        "tree": [],
    }


def _render_as_image(asset, block_ids, primary, pages, bboxes):
    return {
        "asset": asset,
        "pages": pages,
        "source": "pdf_crop",
        "block_ids": block_ids,
        "primary_block_id": primary,
        "dpi": 200,
        "bboxes": bboxes,
        "width": 100,
        "height": 50,
        "created": "2026-10-31T12:00:00+0800",
        "reason": "复杂表格图片兜底",
        "evidence": "测试页图",
    }


def _popo_blocks():
    return [
        # 正文：图片块（Stage1 没产出，BCA 注入）+ caption
        {"id": 1, "type": "title", "content": "第一章 图像", "level": 1,
         "title_level": 1, "bbox": [0.1, 0.1, 0.9, 0.2], "page": 2,
         "contd": -1, "image": -1, "source_label": "title",
         "source_id": "{}:1".format(BOOK)},
        {"id": 2, "type": "text", "content": "正文第一段。", "level": -1,
         "title_level": 0, "bbox": [0.1, 0.25, 0.9, 0.4], "page": 2,
         "contd": -1, "image": -1, "source_label": "text",
         "source_id": "{}:2".format(BOOK)},
        {"id": 3, "type": "image", "content": None, "level": -1,
         "title_level": 0, "bbox": [0.1, 0.45, 0.5, 0.75], "page": 2,
         "contd": -1, "image": -1, "source_label": "bca_insert_image",
         "source_id": "{}:bca_insert_image:p2:i0".format(BOOK),
         "asset": "assets/portrait.png"},
        {"id": 4, "type": "image_caption", "content": "图 1 肖像", "level": -1,
         "title_level": 0, "bbox": None, "page": 2, "contd": -1, "image": 3,
         "source_label": "bca_insert_image_caption",
         "source_id": "{}:bca_insert_image:p2:c0".format(BOOK)},
        # 表格兜底（单块）：primary 渲染一次；id=11 是同组非 primary（应跳过）
        {"id": 10, "type": "table", "content": SIMPLE_TABLE, "level": -1,
         "title_level": 0, "bbox": [0.1, 0.2, 0.9, 0.5], "page": 3,
         "contd": -1, "image": -1, "source_label": "table",
         "source_id": "{}:10".format(BOOK), "table_merge": -1,
         "render_as_image": _render_as_image(
             "assets/table.png", [10], 10, [3], [[0.1, 0.2, 0.9, 0.5]])},
        {"id": 11, "type": "table", "content": None, "level": -1,
         "title_level": 0, "bbox": [0.1, 0.55, 0.9, 0.7], "page": 3,
         "contd": -1, "image": -1, "source_label": "table",
         "source_id": "{}:11".format(BOOK), "table_merge": -1,
         "render_as_image": _render_as_image(
             "assets/table.png", [10], 10, [3], [[0.1, 0.2, 0.9, 0.5]])},
        # 跨页表格兜底：id=20 primary（table_merge=21 会被 merge_cross_page_tables
        # 合并、id=21 移出渲染序列）；资产应为 stitch 后的一张图。
        {"id": 20, "type": "table", "content": SIMPLE_TABLE, "level": -1,
         "title_level": 0, "bbox": [0.1, 0.2, 0.9, 0.4], "page": 3,
         "contd": -1, "image": -1, "source_label": "table",
         "source_id": "{}:20".format(BOOK), "table_merge": 21,
         "render_as_image": _render_as_image(
             "assets/table2.png", [20, 21], 20, [3, 4],
             [[0.1, 0.2, 0.9, 0.4], [0.1, 0.2, 0.9, 0.4]])},
        {"id": 21, "type": "table", "content": SIMPLE_TABLE, "level": -1,
         "title_level": 0, "bbox": [0.1, 0.2, 0.9, 0.4], "page": 4,
         "contd": -1, "image": -1, "source_label": "table",
         "source_id": "{}:21".format(BOOK), "table_merge": -1,
         "render_as_image": _render_as_image(
             "assets/table2.png", [20, 21], 20, [3, 4],
             [[0.1, 0.2, 0.9, 0.4], [0.1, 0.2, 0.9, 0.4]])},
        # 前页（扉页）：popo-only 图片块（EPUB 走 pages 渲染，需要补入）
        {"id": 30, "type": "image", "content": None, "level": -1,
         "title_level": 0, "bbox": [0.2, 0.5, 0.8, 0.85], "page": 1,
         "contd": -1, "image": -1, "source_label": "bca_insert_image",
         "source_id": "{}:bca_insert_image:p1:i0".format(BOOK),
         "asset": "assets/front.png"},
        {"id": 31, "type": "image_caption", "content": "扉页肖像", "level": -1,
         "title_level": 0, "bbox": None, "page": 1, "contd": -1, "image": 30,
         "source_label": "bca_insert_image_caption",
         "source_id": "{}:bca_insert_image:p1:c0".format(BOOK)},
    ]


def _content_list():
    def item(page_idx, text, bbox=(0.1, 0.1, 0.9, 0.3)):
        return {"type": "text", "page_idx": page_idx, "bbox": list(bbox),
                "text": text, "text_level": 0}
    return [
        item(0, "扉页文字", (0.1, 0.1, 0.9, 0.3)),
        item(1, "第一章 图像", (0.1, 0.1, 0.9, 0.2)),
        item(1, "正文第一段。", (0.1, 0.25, 0.9, 0.4)),
        item(2, "表格页文字", (0.1, 0.1, 0.9, 0.15)),
        item(3, "跨页表格页文字", (0.1, 0.1, 0.9, 0.15)),
    ]


def _write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2),
                    encoding="utf-8")


def _write_png(path, size=(120, 160)):
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, (180, 60, 60)).save(str(path), format="PNG")


def _make_pdf(path):
    doc = fitz.open()
    for _index in range(4):
        page = doc.new_page(width=400, height=600)
        page.insert_text((20, 40), "synthetic image render page")
    doc.save(str(path))
    doc.close()


class Stage3ImageRenderTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="bca-s3img-")
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name)
        self.workdir = self.base / BOOK
        (self.workdir / "paddleocr").mkdir(parents=True)
        (self.workdir / "images").mkdir()
        _write_json(self.workdir / "structure.json", _structure())
        _write_json(self.workdir / "popo_blocks.json", _popo_blocks())
        _write_json(
            self.workdir / "paddleocr" / (BOOK + "_content_list.json"),
            _content_list())
        for name, size in (("portrait.png", (120, 160)),
                           ("table.png", (320, 100)),
                           ("table2.png", (360, 120)),
                           ("front.png", (100, 120))):
            _write_png(self.workdir / "assets" / name, size)
        self.pdf = self.base / "source.pdf"
        if fitz is None or Image is None:  # pragma: no cover
            self.skipTest("PyMuPDF/Pillow 不可用，跳过渲染层用例")
        _make_pdf(self.pdf)
        self.ctx = BcaContext(self.workdir, run_dir=self.base,
                              pdf_path=str(self.pdf))

    # ── 调用助手 ──

    def call(self, name, params, ctx=None):
        return call_tool(name, params, ctx or self.ctx)

    def ok(self, name, params=None, ctx=None):
        result = self.call(name, params or {}, ctx)
        self.assertTrue(result.get("ok"), msg="工具失败: {}".format(result))
        return result

    def render_all(self, formats=None):
        return self.ok("render_outputs", {
            "formats": formats or ["epub", "md", "tex"],
            "dry_run": False,
        })

    # ── EPUB 读取助手 ──

    def epub_path(self):
        candidates = sorted((self.workdir / "epub").glob("*.epub"))
        self.assertTrue(candidates, "没有产出 EPUB")
        return candidates[-1]

    def epub_names(self):
        with zipfile.ZipFile(str(self.epub_path())) as zf:
            return zf.namelist()

    def epub_texts(self):
        """返回 {zip 内路径: 文本}（只读 xhtml）。"""
        out = {}
        with zipfile.ZipFile(str(self.epub_path())) as zf:
            for name in zf.namelist():
                if name.lower().endswith((".xhtml", ".html", ".htm")):
                    out[name] = zf.read(name).decode("utf-8", errors="replace")
        return out

    # ── 单元级：block -> HTML ──

    def test_render_block_image_asset(self):
        html = stage3_epub._render_block_to_html(
            {"type": "image", "asset": "assets/portrait.png",
             "image_caption": "图 1"}, "", workdir=str(self.workdir))
        self.assertIn('src="images/portrait.png"', html)
        self.assertIn("图 1", html)
        self.assertIn('width="120" height="160"', html)

    def test_render_block_table_fallback_image(self):
        block = {"type": "table", "table_body": SIMPLE_TABLE,
                 "table_caption": "表 1",
                 "render_as_image": _render_as_image(
                     "assets/table.png", [10], 10, [3], [[0, 0, 1, 1]])}
        html = stage3_epub._render_block_to_html(
            block, "", workdir=str(self.workdir))
        self.assertIn('src="images/table.png"', html)
        self.assertIn("表 1", html)
        self.assertNotIn("<table", html)

    def test_render_block_asset_guard_rejects_escape(self):
        outside = self.base / "outside.png"
        _write_png(outside, (40, 40))
        cases = ("../outside.png", str(outside), "assets/missing.png")
        for asset in cases:
            with self.subTest(asset=asset):
                html = stage3_epub._render_block_to_html(
                    {"type": "image", "asset": asset}, "",
                    workdir=str(self.workdir))
                self.assertNotIn("<img", html)

    def test_render_block_table_asset_missing_falls_back_to_html(self):
        block = {"type": "table", "table_body": SIMPLE_TABLE,
                 "table_caption": "表 1",
                 "render_as_image": _render_as_image(
                     "assets/missing.png", [10], 10, [3], [[0, 0, 1, 1]])}
        html = stage3_epub._render_block_to_html(
            block, "", workdir=str(self.workdir))
        self.assertIn("<table", html)
        self.assertNotIn("<img", html)

    # ── 前后页视觉块补入 ──

    def test_prefer_popo_page_content_merges_front_image(self):
        structure = _structure()
        pages = stage3_epub._classify_blocks_by_page(_content_list())
        popo_blocks = _popo_blocks()
        changed = stage3_epub._prefer_popo_page_content(
            pages, popo_blocks, structure, workdir=str(self.workdir))
        self.assertGreaterEqual(changed, 1)
        front_blocks = pages.get(1, [])
        image_blocks = [block for block in front_blocks
                        if block.get("asset") == "assets/front.png"]
        self.assertEqual(len(image_blocks), 1)
        self.assertEqual(image_blocks[0].get("image_caption"), ["扉页肖像"])
        # 重复调用不重复插入（_bca_visual 去重）
        stage3_epub._prefer_popo_page_content(
            pages, popo_blocks, structure, workdir=str(self.workdir))
        image_blocks = [block for block in pages.get(1, [])
                        if block.get("asset") == "assets/front.png"]
        self.assertEqual(len(image_blocks), 1)
        # 文本同步逻辑保持：扉页文字仍在
        texts = [block.get("text") for block in front_blocks]
        self.assertIn("扉页文字", texts)

    def test_prefer_popo_page_content_without_workdir_keeps_old_behavior(self):
        structure = _structure()
        pages = stage3_epub._classify_blocks_by_page(_content_list())
        changed = stage3_epub._prefer_popo_page_content(
            pages, _popo_blocks(), structure)
        self.assertEqual(changed, 0)
        self.assertFalse(any(block.get("asset")
                             for block in pages.get(1, [])))

    # ── build_units（md/tex 共用） ──

    def test_build_units_include_asset_images(self):
        units = stage3_export.build_units(self.workdir,
                                          use_translations=False)
        html = "\n".join("\n".join(unit.get("parts", []))
                         for unit in units)
        self.assertIn("images/portrait.png", html)
        self.assertIn("images/table.png", html)
        self.assertIn("images/table2.png", html)
        # 同组非 primary 表格块不重复渲染
        self.assertEqual(html.count("images/table.png"), 1)

    # ── 端到端：EPUB / md / TeX ──

    def test_render_outputs_images_in_three_formats(self):
        self.render_all()
        names = self.epub_names()
        for asset in ("portrait.png", "table.png", "table2.png",
                      "front.png"):
            self.assertIn("EPUB/images/{}".format(asset), names,
                          "EPUB 缺资产: {}".format(asset))
        texts = self.epub_texts()
        all_html = "\n".join(texts.values())
        self.assertIn('src="images/portrait.png"', all_html)
        self.assertIn('src="images/table.png"', all_html)
        self.assertIn('src="images/table2.png"', all_html)
        self.assertIn('src="images/front.png"', all_html,
                      "前页扉页图片必须补入 front_xx.xhtml")
        self.assertEqual(all_html.count('src="images/table.png"'), 1)
        self.assertEqual(all_html.count('src="images/table2.png"'), 1)
        # 正文内容不丢
        self.assertIn("正文第一段。", all_html)
        # front matter 文件里确实有图
        front_files = [text for name, text in texts.items()
                       if "front_" in name]
        self.assertTrue(front_files)
        self.assertIn('src="images/front.png"', "\n".join(front_files))

        validation = self.ok("epub_inspect", {"mode": "validate"})
        self.assertTrue(validation["valid"],
                        msg="issues: {}".format(validation["issues"]))
        self.assertEqual(validation["stats"]["broken_links"], 0)

        # md：图片链接 + 资产副本
        md_files = sorted((self.workdir / "md").glob("*.md"))
        self.assertTrue(md_files)
        md_text = "\n".join(path.read_text(encoding="utf-8")
                            for path in md_files)
        self.assertIn("images/portrait.png", md_text)
        self.assertIn("images/table.png", md_text)
        for asset in ("portrait.png", "table.png", "table2.png",
                      "front.png"):
            self.assertTrue(
                (self.workdir / "md" / "images" / asset).is_file(),
                "md 缺资产副本: {}".format(asset))

        # tex：includegraphics + 资产副本
        tex_files = sorted((self.workdir / "tex").glob("*.tex"))
        self.assertTrue(tex_files)
        tex_text = "\n".join(path.read_text(encoding="utf-8")
                             for path in tex_files)
        self.assertIn("images/portrait.png", tex_text)
        self.assertIn("images/table.png", tex_text)
        for asset in ("portrait.png", "table.png", "table2.png",
                      "front.png"):
            self.assertTrue(
                (self.workdir / "tex" / "images" / asset).is_file(),
                "tex 缺资产副本: {}".format(asset))

    def test_render_with_missing_assets_no_dangling_links(self):
        for name in ("portrait.png", "table.png", "table2.png", "front.png"):
            (self.workdir / "assets" / name).unlink()
        self.render_all(formats=["epub"])
        names = self.epub_names()
        self.assertFalse(any(name.startswith("EPUB/images/")
                             and name.endswith(tuple(
                                 ["portrait.png", "table.png",
                                  "table2.png", "front.png"]))
                             for name in names))
        texts = self.epub_texts()
        all_html = "\n".join(texts.values())
        for asset in ("portrait.png", "table.png", "table2.png",
                      "front.png"):
            self.assertNotIn('src="images/{}"'.format(asset), all_html)
        # 表格兜底资产缺失 -> 回退 HTML 表（内容不丢）
        self.assertIn("<table", all_html)
        # caption 仍渲染（内容不丢）
        self.assertIn("图 1 肖像", all_html)
        validation = self.ok("epub_inspect", {"mode": "validate"})
        self.assertTrue(validation["valid"],
                        msg="issues: {}".format(validation["issues"]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
