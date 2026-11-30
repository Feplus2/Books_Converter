# -*- coding: utf-8 -*-
"""tests/test_bca_evidence.py — 页图证据契约（Task 1 的 bca/evidence.py）。

口径：证据只能是「本任务 run_dir 内的页图 + 64 位 sha256 + 正整数页」；
任何越界/缺文件/坏哈希/缺字段/类型错误都用 BcaError(needs_human=True) 拒绝，
绝不去读用户书库。

运行：.venv/Scripts/python.exe tests/test_bca_evidence.py
"""

import hashlib
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from bca.context import BcaContext, BcaError  # noqa: E402
from bca.evidence import checked_page_evidence  # noqa: E402

PNG_BYTES = b"\x89PNG\r\n\x1a\n fake page image bytes"


class EvidenceContractTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.work = self.root / "book"
        self.work.mkdir()
        (self.work / "structure.json").write_text("{}", encoding="utf-8")
        (self.work / "popo_blocks.json").write_text("[]", encoding="utf-8")
        self.run = self.root / "run"
        self.run.mkdir()
        self.ctx = BcaContext(self.work, run_dir=self.run)
        self.artifact = self.run / "evidence" / "p001.png"
        self.artifact.parent.mkdir(parents=True)
        self.artifact.write_bytes(PNG_BYTES)
        self.sha = hashlib.sha256(PNG_BYTES).hexdigest()

    def tearDown(self):
        self.tmp.cleanup()

    def evidence(self, **overrides):
        item = {"kind": "page_image", "path": "evidence/p001.png",
                "sha256": self.sha, "page": 3}
        item.update(overrides)
        return item

    def assert_rejected(self, raw, expected_kind="footnote", needle=None):
        with self.assertRaises(BcaError) as caught:
            checked_page_evidence(self.ctx, raw, expected_kind)
        self.assertTrue(caught.exception.needs_human)
        if needle:
            self.assertIn(needle, str(caught.exception))

    def test_valid_page_image_returns_normalized_fields(self):
        normalized = checked_page_evidence(self.ctx, self.evidence(), "footnote")
        self.assertEqual(normalized["artifact"], "page_image")
        self.assertEqual(normalized["domain"], "footnote")
        self.assertEqual(normalized["page"], 3)
        self.assertEqual(normalized["sha256"], self.sha)
        self.assertEqual(normalized["path"], "evidence/p001.png")
        self.assertTrue(Path(normalized["resolved_path"]).is_file())

    def test_page_image_accepted_for_every_domain(self):
        for domain in ("footnote", "contd", "pseudo_text"):
            with self.subTest(domain=domain):
                normalized = checked_page_evidence(
                    self.ctx, self.evidence(), domain)
                self.assertEqual(normalized["domain"], domain)

    def test_domain_kind_accepted_only_for_its_domain(self):
        item = self.evidence(kind="footnote_shared", action="shared_note")
        self.assertEqual(
            checked_page_evidence(self.ctx, item, "footnote")["kind"],
            "footnote_shared")
        self.assert_rejected(item, "contd", "kind")

    def test_non_dict_rejected(self):
        for raw in (None, "evidence", [self.evidence()], 3):
            with self.subTest(raw=raw):
                self.assert_rejected(raw, needle="对象")

    def test_path_required_and_string(self):
        for path in (None, "", 3, ["evidence/p001.png"]):
            with self.subTest(path=path):
                self.assert_rejected(self.evidence(path=path), needle="path")

    def test_sha256_must_be_64_lower_hex(self):
        for sha in (None, "", self.sha[:-1], self.sha.upper(),
                    "g" * 64, "sha256:" + self.sha):
            with self.subTest(sha=sha):
                self.assert_rejected(self.evidence(sha256=sha), needle="sha256")

    def test_page_must_be_positive_int_and_bool_rejected(self):
        for page in (None, 0, -1, True, False, "3", 3.0):
            with self.subTest(page=page):
                self.assert_rejected(self.evidence(page=page), needle="page")

    def test_block_id_and_note_block_id_type_checked(self):
        for key in ("block_id", "note_block_id"):
            for value in ("1", True, 1.5):
                with self.subTest(key=key, value=value):
                    self.assert_rejected(
                        self.evidence(**{key: value}), needle=key)

    def test_contd_target_block_id_is_checked_and_preserved(self):
        for value in ("2", True, 1.5):
            with self.subTest(value=value):
                self.assert_rejected(self.evidence(target_block_id=value),
                                     "contd", "target_block_id")
        normalized = checked_page_evidence(
            self.ctx, self.evidence(target_block_id=2), "contd")
        self.assertEqual(normalized["target_block_id"], 2)
        self.assert_rejected(self.evidence(target_block_id=2),
                             "footnote", "target_block_id")

    def test_absolute_path_outside_run_dir_rejected(self):
        outside = self.root / "outside.png"
        outside.write_bytes(PNG_BYTES)
        self.assert_rejected(self.evidence(path=str(outside)), needle="run_dir")

    def test_relative_escape_rejected(self):
        outside = self.root / "outside.png"
        outside.write_bytes(PNG_BYTES)
        self.assert_rejected(self.evidence(path="../outside.png"), needle="run_dir")

    def test_missing_file_rejected(self):
        self.assert_rejected(self.evidence(path="evidence/missing.png"),
                             needle="不存在")

    def test_hash_mismatch_rejected(self):
        self.assert_rejected(self.evidence(sha256="0" * 64), needle="哈希")

    def test_expected_kind_must_be_known(self):
        self.assert_rejected(self.evidence(), "layout", "expected_kind")

    def test_action_and_note_type_checked(self):
        self.assert_rejected(self.evidence(action=3), needle="action")
        self.assert_rejected(self.evidence(note=3), needle="note")

    def test_valid_artifact_can_be_reused(self):
        first = checked_page_evidence(self.ctx, self.evidence(), "footnote")
        second = checked_page_evidence(self.ctx, self.evidence(), "footnote")
        self.assertEqual(first, second)

    def test_does_not_touch_user_library(self):
        """越界路径拒绝发生在读文件之前：书库路径不会被读取。"""
        library = self.root / "My_Library" / "book.epub"
        library.parent.mkdir(parents=True)
        library.write_bytes(b"library")
        self.assert_rejected(self.evidence(path=str(library)), needle="run_dir")

    def test_block_id_none_stays_absent_so_none_is_never_a_block_key(self):
        """`block_id=None` 不被正则化成任何整数或哨兵；是否允许由调用方按动作决定。"""
        normalized = checked_page_evidence(
            self.ctx,
            self.evidence(kind="pseudo_text", block_id=None,
                          action="non_content_region"), "pseudo_text")
        self.assertNotIn("block_id", normalized)
        self.assertEqual(normalized["action"], "non_content_region")

    def test_non_content_region_action_still_needs_a_real_page_image(self):
        item = self.evidence(kind="pseudo_text", block_id=None,
                             action="non_content_region")
        self.assert_rejected(dict(item, sha256="0" * 64), "pseudo_text", "哈希")
        self.assert_rejected(dict(item, page=0), "pseudo_text", "page")
        self.assert_rejected(dict(item, path=""), "pseudo_text", "path")

    def test_bbox_is_passed_through_for_the_region_action(self):
        bbox = [513.3, 137.0, 895.0, 491.1]
        normalized = checked_page_evidence(
            self.ctx, self.evidence(kind="pseudo_text", block_id=None,
                                    action="non_content_region", bbox=bbox),
            "pseudo_text")
        self.assertEqual(normalized["bbox"], bbox)
        # 本 helper 不对 bbox 做二次判定（由 plate 门按记录定向校验），
        # 也不因其它动作携带 bbox 而新增拒绝：其它动作的校验口径不变。
        passthrough = checked_page_evidence(
            self.ctx, self.evidence(bbox=["odd", 2, 3, 4]), "footnote")
        self.assertEqual(passthrough["bbox"], ["odd", 2, 3, 4])

    def test_bbox_absent_stays_absent(self):
        normalized = checked_page_evidence(self.ctx, self.evidence(),
                                          "pseudo_text")
        self.assertNotIn("bbox", normalized)


if __name__ == "__main__":
    unittest.main(verbosity=2)
