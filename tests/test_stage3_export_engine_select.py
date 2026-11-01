# -*- coding: utf-8 -*-
"""FIXLOG 121：双缓存书 md/TeX 导出按 image 映射命中率选缓存引擎。

背景（全库回归批 1 发现）：民法总论/高等数学 popo 块来自 paddleocr，但
stage3_export.build_units 原先按硬编码顺序优先 mineru，image 块 source_id
映射错位 → md/TeX 图片大量丢失（minfa 91→4、gaoshu 196→111），EPUB 正常。
失败方向：无 image 块/命中率全为 0 时保持原顺序（旧行为不变）。
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from stage3_export import build_units  # noqa: E402


def _write_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")


def _make_book(root, image_source_id="book:1"):
    work = root / "book"
    work.mkdir(parents=True)
    _write_json(work / "structure.json", {
        "engine": "hybrid",
        "metadata": {"title": "双缓存测试书", "language": "zh"},
        "front_matter": [], "back_matter": [], "noise_ranges": [],
        "tree": [], "toc_entries": [], "popo_blocks_file": "popo_blocks.json",
    })
    _write_json(work / "popo_blocks.json", [
        {"id": 1, "page": 1, "type": "title", "content": "第一章 开始",
         "level": 1, "title_level": 1},
        {"id": 2, "page": 1, "type": "image", "content": None,
         "source_id": image_source_id, "page": 1, "level": -1},
        {"id": 3, "page": 1, "type": "text", "content": "正文段落。",
         "level": -1},
    ])
    # mineru 缓存：index 1 是 text（image 块 source_id 映射失败）
    _write_json(work / "mineru" / "book_content_list.json", [
        {"page_idx": 0, "type": "text", "text": "mineru-first"},
        {"page_idx": 0, "type": "text", "text": "not-an-image"},
    ])
    (work / "mineru" / "book.md").write_text("# min\n", encoding="utf-8")
    (work / "mineru" / "images").mkdir()
    (work / "mineru" / "images" / "wrong.jpg").write_bytes(b"\xff\xd8\xff")
    # paddleocr 缓存：index 1 是 image（正确来源）
    _write_json(work / "paddleocr" / "book_content_list.json", [
        {"page_idx": 0, "type": "text", "text": "paddle-first"},
        {"page_idx": 0, "type": "image", "img_path": "images/right.jpg"},
    ])
    (work / "paddleocr" / "book.md").write_text("# paddle\n", encoding="utf-8")
    (work / "paddleocr" / "images").mkdir()
    (work / "paddleocr" / "images" / "right.jpg").write_bytes(b"\xff\xd8\xff")
    return work


class TestExportEngineSelection(unittest.TestCase):
    def test_picks_cache_with_image_mapping(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = _make_book(Path(tmp))
            units = build_units(work)
            html = "\n".join(part for u in units for part in u.get("parts", []))
            self.assertIn("right.jpg", html)
            self.assertNotIn("wrong.jpg", html)

    def test_page_mismatch_tiebreak(self):
        """两个缓存都能映射到图片时，用页码一致率兜底（gaoshu 实测：只按命中率会选错 mineru）。"""
        with tempfile.TemporaryDirectory() as tmp:
            work = _make_book(Path(tmp))
            # mineru 也能在 idx=1 映射到图片，但页码对不上（page_idx=5 vs popo page=1）
            _write_json(work / "mineru" / "book_content_list.json", [
                {"page_idx": 0, "type": "text", "text": "mineru-first"},
                {"page_idx": 5, "type": "image", "img_path": "images/wrong.jpg"},
            ])
            (work / "mineru" / "images" / "wrong.jpg").write_bytes(b"\xff\xd8\xff")
            units = build_units(work)
            html = "\n".join(part for u in units for part in u.get("parts", []))
            self.assertIn("right.jpg", html)
            self.assertNotIn("wrong.jpg", html)

    def _make_tie_book(self, tmp):
        """两个缓存的 image 映射与页码都成立（评分并列）→ 默认按顺序取 mineru；
        显式 engine / stage1_engine.json 应该能纠正到 paddleocr。"""
        work = _make_book(Path(tmp))
        _write_json(work / "mineru" / "book_content_list.json", [
            {"page_idx": 0, "type": "text", "text": "mineru-first"},
            {"page_idx": 0, "type": "image", "img_path": "images/wrong.jpg"},
        ])
        (work / "mineru" / "images" / "wrong.jpg").write_bytes(b"\xff\xd8\xff")
        return work

    def test_explicit_engine_prefers_that_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = self._make_tie_book(tmp)
            units = build_units(work, engine="paddleocr")
            html = "\n".join(part for u in units for part in u.get("parts", []))
            self.assertIn("right.jpg", html)
            self.assertNotIn("wrong.jpg", html)

    def test_stage1_engine_stamp_prefers_that_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = self._make_tie_book(tmp)
            _write_json(work / "stage1_engine.json", {"engine": "paddleocr"})
            units = build_units(work)
            html = "\n".join(part for u in units for part in u.get("parts", []))
            self.assertIn("right.jpg", html)
            self.assertNotIn("wrong.jpg", html)

    def test_single_cache_unchanged(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = _make_book(Path(tmp))
            import shutil
            shutil.rmtree(work / "paddleocr")
            units = build_units(work)
            html = "\n".join(part for u in units for part in u.get("parts", []))
            self.assertNotIn("right.jpg", html)
            self.assertNotIn("wrong.jpg", html)  # mineru 映射失败=不渲染图（旧行为）

    def test_no_image_blocks_keeps_first_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = _make_book(Path(tmp))
            blocks = json.loads((work / "popo_blocks.json").read_text(encoding="utf-8"))
            blocks = [b for b in blocks if b.get("type") != "image"]
            _write_json(work / "popo_blocks.json", blocks)
            units = build_units(work)
            self.assertTrue(units)  # 不崩

    def test_engine_choice_can_be_seen_in_tex_export(self):
        """md/TeX 共用 build_units → 引擎选对后 tex 引用正确图名。"""
        with tempfile.TemporaryDirectory() as tmp:
            work = _make_book(Path(tmp))
            units = build_units(work)
            from stage3_export import render_unit_tex
            tex = "\n".join(render_unit_tex(u) for u in units)
            self.assertIn("images/right.jpg", tex)


if __name__ == "__main__":
    unittest.main(verbosity=2)
