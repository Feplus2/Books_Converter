# -*- coding: utf-8 -*-
"""E1 修复回归（task-19）：export_book images_dir 口径 + TeX 缺字形符号映射。

运行：.venv/Scripts/python.exe tests/test_stage3_export_fixes.py
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from stage3_export import (_resolve_images_dir, export_book, render_unit_tex)

# 1x1 PNG（最小合法图片字节；仅用于 _copy_images 复制断言，不解码）
_PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4"
    "890000000d49444154789c6360000002000154a24f8f0000000049454e44ae42"
    "6082")


def _make_workdir(root: Path, *, with_paddle_images=True, with_paddle_cache=True):
    """构造最小 Stage3 工作区：engine=hybrid，mineru 空壳目录（旧 bug 触发点）。"""
    root.mkdir(parents=True, exist_ok=True)
    (root / "mineru").mkdir(exist_ok=True)  # 旧实现：存在即选它，images/ 却不存在
    structure = {
        "engine": "hybrid",
        "popo_blocks_file": "popo_blocks.json",
        "toc_entries": [],
        "front_matter": [],
        "back_matter": [],
        "metadata": {"title": "测试书", "authors": ["作者"], "language": "zh"},
    }
    (root / "structure.json").write_text(json.dumps(structure, ensure_ascii=False),
                                         encoding="utf-8")
    (root / "popo_blocks.json").write_text("[]", encoding="utf-8")
    paddle = root / "paddleocr"
    paddle.mkdir(exist_ok=True)
    if with_paddle_cache:
        (paddle / "x_content_list.json").write_text(json.dumps(
            [{"type": "text", "page_idx": 0, "text": "正文一段。",
              "bbox": [0, 0, 100, 100]}], ensure_ascii=False), encoding="utf-8")
    if with_paddle_images:
        (paddle / "images").mkdir(exist_ok=True)
        (paddle / "images" / "a.png").write_bytes(_PNG)
    return root


class TestResolveImagesDir(unittest.TestCase):
    def test_skips_engine_without_images_dir(self):
        """task-19 E1：mineru 空壳目录不得再抢占 images_dir。"""
        with tempfile.TemporaryDirectory() as td:
            root = _make_workdir(Path(td))
            got = _resolve_images_dir(root, json.loads((root / "structure.json")
                                                       .read_text(encoding="utf-8")))
            self.assertEqual(Path(got), root / "paddleocr" / "images")

    def test_fallback_when_no_engine_cache(self):
        """无任何缓存时回退已知引擎目录（不返回空串以外的错误目录）。"""
        with tempfile.TemporaryDirectory() as td:
            root = _make_workdir(Path(td), with_paddle_cache=False)
            got = _resolve_images_dir(root, json.loads((root / "structure.json")
                                                       .read_text(encoding="utf-8")))
            self.assertEqual(Path(got), root / "paddleocr" / "images")

    def test_empty_when_no_images_anywhere(self):
        with tempfile.TemporaryDirectory() as td:
            root = _make_workdir(Path(td), with_paddle_images=False)
            got = _resolve_images_dir(root, json.loads((root / "structure.json")
                                                       .read_text(encoding="utf-8")))
            self.assertEqual(got, "")


class TestExportBookImages(unittest.TestCase):
    def test_export_copies_images_from_effective_engine(self):
        """export_book 出口：md/images 必须包含 paddleocr/images 的图（旧实现为空）。"""
        with tempfile.TemporaryDirectory() as td:
            root = _make_workdir(Path(td))
            produced = export_book(root, {"md"}, md_split=False)
            md_path = Path(produced["md"][0])
            self.assertTrue(md_path.is_file())
            # export_markdown 的 out_dir 就是 work_dir 本身（pipeline 再包 md/ 目录）
            self.assertTrue((root / "images" / "a.png").is_file(),
                            "修复后 images/ 应有 Stage1 图；旧实现只拷 assets/封面")


class TestTexSymbolFallback(unittest.TestCase):
    def _unit(self, text: str):
        return {"kind": "chapter", "title": "测试", "parts": [f"<p>{text}</p>"], "subs": []}

    def test_missing_glyph_symbols_are_mapped(self):
        """task-19 ④：・/☑ 缺字形 → TeX 显示层映射；◎ 由 CJK 字符类保留原字符。"""
        tex = render_unit_tex(self._unit("符号：・◎☑"))
        self.assertNotIn("・", tex)
        self.assertNotIn("☑", tex)
        self.assertIn("·", tex)          # ・ → ·
        self.assertIn("√", tex)          # ☑ → √
        self.assertIn("◎", tex)          # ◎ 保留原字符（导言区 CJK 字符类）

    def test_normal_text_untouched(self):
        tex = render_unit_tex(self._unit("普通正文，含标点：、“”（）"))
        self.assertIn("普通正文", tex)


class TestTexMathE3NarrowFixes(unittest.TestCase):
    """E3 窄修：\\cdot 粘连大写 + 数学段 \\AA 缺字形（Å）。"""

    def test_cdot_uppercase_glue_adds_space(self):
        from stage3_export import _tex_math_sanitize
        out = _tex_math_sanitize(r"\nabla\cdotE=0")
        self.assertIn(r"\cdot E", out)
        self.assertNotIn(r"\cdotE", out)

    def test_cdot_normal_and_cdots_untouched(self):
        from stage3_export import _tex_math_sanitize
        self.assertEqual(_tex_math_sanitize(r"a \cdot b"), r"a \cdot b")
        self.assertIn(r"\cdots", _tex_math_sanitize(r"a\cdots b"))

    def test_math_aa_becomes_text_shell(self):
        """condensed 实态：数学段内 \\AA 走 cmmi12 缺 Å → 换文本壳（Times 有字形）。"""
        from stage3_export import _tex_math_sanitize
        out = _tex_math_sanitize(r"|\vec{a}_1| = 6.73\AA")
        self.assertIn(r"\text{\AA}", out)
        self.assertNotIn(r"\AA", out.replace(r"\text{\AA}", ""))

    def test_math_aa_already_in_text_untouched(self):
        from stage3_export import _tex_math_sanitize
        out = _tex_math_sanitize(r"unit is \text{\AA} here")
        self.assertEqual(out, r"unit is \text{\AA} here")

    def test_math_angstrom_literal_wrapped_by_nonascii_rule(self):
        """math 内的字面 Å（非 \\AA）仍走 non-ASCII 文本壳，不进数学字体。"""
        from stage3_export import _tex_math_sanitize
        out = _tex_math_sanitize("4.65 Å")
        self.assertIn("Å", out)

    def test_text_angstrom_outside_math_untouched(self):
        """math 外的 Å 属正文，不进数学清洗（text 字体有字形）。"""
        unit = {"kind": "chapter", "title": "测试",
                "parts": ["<p>晶格常数 4.65 Å。</p>"], "subs": []}
        tex = render_unit_tex(unit)
        self.assertIn("Å", tex)


if __name__ == "__main__":
    unittest.main(verbosity=2)
