# -*- coding: utf-8 -*-
"""FIXLOG 123：未传 --translate 时复用磁盘 translations.json，三格式统一译文。

用户 2026-11-01 拍板：三格式统一译文。旧行为：EPUB 只在本次跑 Stage4 才有
译文，md/tex 导出层按磁盘文件出译文 → 同一次运行 EPUB 原文 / MD·TeX 译文。
本测试覆盖语言决策与复用读取的纯函数（管线集成由真书回归覆盖）。
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from pipeline import _epub_langs, _load_existing_translations  # noqa: E402


class TestExistingTranslations(unittest.TestCase):
    def test_missing_file_returns_none(self):
        with tempfile.TemporaryDirectory() as td:
            self.assertIsNone(_load_existing_translations(td))

    def test_nested_format_loaded(self):
        with tempfile.TemporaryDirectory() as td:
            Path(td, "translations.json").write_text(json.dumps(
                {"translations": {"k1": "v1", "k2": "v2"}, "glossary": {}}),
                encoding="utf-8")
            got = _load_existing_translations(td)
            self.assertEqual(got, {"k1": "v1", "k2": "v2"})

    def test_flat_format_returns_none(self):
        """旧档平铺格式没有 translations 内层：不当作译文（失败方向=不动作）。"""
        with tempfile.TemporaryDirectory() as td:
            Path(td, "translations.json").write_text(
                json.dumps({"k1": "v1"}), encoding="utf-8")
            self.assertIsNone(_load_existing_translations(td))

    def test_empty_translations_returns_none(self):
        with tempfile.TemporaryDirectory() as td:
            Path(td, "translations.json").write_text(
                json.dumps({"translations": {}, "glossary": {}}), encoding="utf-8")
            self.assertIsNone(_load_existing_translations(td))

    def test_corrupt_json_returns_none(self):
        with tempfile.TemporaryDirectory() as td:
            Path(td, "translations.json").write_text("{bad json", encoding="utf-8")
            self.assertIsNone(_load_existing_translations(td))


class TestEpubLangs(unittest.TestCase):
    def test_auto_with_trans_returns_trans(self):
        self.assertEqual(_epub_langs("auto", True), ["trans"])

    def test_auto_without_trans_returns_orig(self):
        self.assertEqual(_epub_langs("auto", False), ["orig"])

    def test_orig_always_orig(self):
        self.assertEqual(_epub_langs("orig", True), ["orig"])

    def test_both_with_trans_returns_both(self):
        self.assertEqual(_epub_langs("both", True), ["orig", "trans"])

    def test_both_without_trans_returns_orig(self):
        self.assertEqual(_epub_langs("both", False), ["orig"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
