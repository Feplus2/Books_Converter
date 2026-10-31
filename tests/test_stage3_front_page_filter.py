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


if __name__ == "__main__":
    unittest.main(verbosity=2)
