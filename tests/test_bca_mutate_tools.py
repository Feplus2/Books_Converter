"""BCA 变更/安全/渲染层单测（tests/test_bca_mutate_tools.py）。

覆盖结构读写、快照（backup/snapshot diff·rollback·list）、受控改块/移除块（含
style/style_group 风格通道写入）、render_outputs 的 EPUB 渲染与 epub_inspect 的
nav/合法性检查。
全部用 tempfile 合成小书（structure.json + popo_blocks.json + paddleocr content_list
+ 3 页 fitz 小 PDF），只写 tempdir，不碰仓库既有产物。

运行：.venv/Scripts/python.exe tests/test_bca_mutate_tools.py
"""

import hashlib
import json
import os
import sys
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

import bca.structure_tools  # noqa: F401,E402  —— import 触发 @tool 注册
import bca.safety_tools  # noqa: F401,E402
import bca.mutate_tools  # noqa: F401,E402
import bca.render_tools  # noqa: F401,E402
import bca.scan_tools  # noqa: F401,E402  —— cover_guard 巡检（A2 封面进 nav 验证）
from bca.context import BcaContext  # noqa: E402
from bca.registry import call_tool  # noqa: E402

try:
    import fitz  # PyMuPDF：造小 PDF
except ImportError:  # pragma: no cover
    fitz = None


BOOK = "baci"
TITLE = "测试小书"


# ── 合成小书 fixture ───────────────────────────────────────────

def _structure():
    return {
        "engine": "popo",
        "metadata": {
            "title": TITLE,
            "authors": ["测试作者"],
            "translator": None,
            "publisher": None,
            "language": "zh",
        },
        "toc_entries": [
            {"text": "第一章 开始", "level": 1, "page": 2},
            {"text": "第一节 小标题", "level": 2, "page": 2},
        ],
        "toc_source": None,
        "front_matter": [
            {"type": "cover", "label": "封面",
             "page_start": 1, "page_end": 1, "keep": False},
        ],
        "back_matter": [
            {"type": "afterword", "label": "后记",
             "page_start": 3, "page_end": 3, "keep": True},
        ],
        "noise_ranges": [],
        "popo_blocks_file": "popo_blocks.json",
        "tree": [],
    }


def _popo_blocks():
    def block(block_id, btype, content, page, level, source_label):
        return {
            "id": block_id, "type": btype, "content": content,
            "bbox": [0, 0, 1, 1], "source_label": source_label,
            "source_id": "{}:{}".format(BOOK, block_id), "title_level": 1 if level > 0 else 0,
            "page": page, "contd": -1, "level": level, "image": -1,
        }
    return [
        block(1, "title", "第一章 开始", 2, 1, "title"),
        block(2, "text", "这是第一章的正文内容。", 2, -1, "text"),
        block(3, "text", "幻影页眉", 2, -1, "header"),
        block(4, "text", "这是后记的正文内容。", 3, -1, "text"),
    ]


def _content_list():
    def item(page_idx, text, text_level=0):
        return {"type": "text", "page_idx": page_idx, "bbox": [0, 0, 1, 1],
                "text": text, "text_level": text_level}
    return [
        item(0, "封面文字"),
        item(1, "第一章 开始", 1),
        item(1, "这是第一章的正文内容。"),
        item(1, "幻影页眉"),
        item(2, "这是后记的正文内容。"),
    ]


def _write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _make_pdf(path, pages=3):
    doc = fitz.open()
    for i in range(pages):
        page = doc.new_page()
        page.insert_text((72, 72), "synthetic page {} sample text".format(i + 1))
    doc.save(str(path))
    doc.close()


class BcaToolTestCase(unittest.TestCase):
    """公共 fixture：临时目录里的合成小书。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="bca-mutate-")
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
        self.pdf = self.base / "source.pdf"
        self.ctx = BcaContext(self.workdir, run_dir=self.base)

    # ── 调用/断言助手 ──

    def call(self, name, params, ctx=None):
        return call_tool(name, params, ctx or self.ctx)

    def ok(self, name, params=None, ctx=None):
        result = self.call(name, params or {}, ctx)
        self.assertTrue(result.get("ok"), msg="工具失败: {}".format(result))
        return result

    def bad(self, name, params=None, ctx=None):
        result = self.call(name, params or {}, ctx)
        self.assertFalse(result.get("ok"), msg="本应失败却成功: {}".format(result))
        return result

    # ── 文件助手 ──

    def structure_bytes(self):
        return (self.workdir / "structure.json").read_bytes()

    def popo_bytes(self):
        return (self.workdir / "popo_blocks.json").read_bytes()

    def read_structure(self):
        return _read_json(self.workdir / "structure.json")

    def read_popo(self):
        return _read_json(self.workdir / "popo_blocks.json")

    def backups_dir(self):
        return self.base / "backups"

    def assert_no_writes(self):
        self.assertFalse(self.backups_dir().exists(), "不应产生快照")


# ── structure_get / structure_set ──────────────────────────────

class StructureToolsTest(BcaToolTestCase):
    def test_get_default_shape(self):
        result = self.ok("structure_get", {})
        self.assertEqual(result["engine"], "popo")
        self.assertEqual(result["popo_blocks_file"], "popo_blocks.json")
        self.assertEqual(result["metadata"]["title"], TITLE)
        self.assertEqual(len(result["toc_entries"]), 2)
        self.assertEqual(result["toc_entries"][0]["text"], "第一章 开始")
        self.assertEqual(result["front_matter"][0]["label"], "封面")
        self.assertEqual(result["back_matter"][0]["label"], "后记")
        self.assertEqual(result["noise_ranges"], [])
        self.assertIn("tree", result["available_top_keys"])
        for key in ("engine", "popo_blocks_file", "metadata", "toc_entries",
                    "front_matter", "back_matter", "noise_ranges",
                    "available_top_keys"):
            self.assertIn(key, result)

    def test_get_keys_and_toc_range(self):
        result = self.ok("structure_get",
                         {"keys": ["metadata", "toc_entries"],
                          "toc_range": [1, 1]})
        self.assertEqual(
            set(k for k in result
                if k not in ("ok", "tool", "available_top_keys")),
            {"metadata", "toc_entries"})
        self.assertEqual(len(result["toc_entries"]), 1)
        self.assertEqual(result["toc_entries"][0]["text"], "第一节 小标题")
        self.assertIn("available_top_keys", result)

    def test_get_rejects_unknown_key_and_bad_range(self):
        self.bad("structure_get", {"keys": ["no_such_key"]})
        self.bad("structure_get", {"toc_range": [2, 1]})
        self.bad("structure_get", {"toc_range": [-1, 1]})
        self.bad("structure_get", {"keys": ["metadata"], "toc_range": [0, 1]})

    def test_get_does_not_write(self):
        before_structure = self.structure_bytes()
        before_popo = self.popo_bytes()
        self.ok("structure_get", {})
        self.assertEqual(self.structure_bytes(), before_structure)
        self.assertEqual(self.popo_bytes(), before_popo)

    def test_set_dry_run_no_write(self):
        before = self.structure_bytes()
        result = self.ok("structure_set", {
            "updates": [{"path": "toc_entries[0].text", "value": "第一章 新标题"}],
            "reason": "统一标题",
        })
        self.assertTrue(result["dry_run"])
        self.assertFalse(result["written"])
        self.assertIsNone(result["backup"])
        self.assertEqual(result["changes"], [{
            "path": "toc_entries[0].text",
            "before": "第一章 开始",
            "after": "第一章 新标题",
        }])
        self.assertEqual(self.structure_bytes(), before)
        self.assert_no_writes()

    def test_set_rejects_invalid_paths(self):
        before = self.structure_bytes()
        bad_paths = [
            "toc_entries[99].text",       # 下标越界（不允许新增数组元素）
            "toc_entries[0].no_field",    # 未知字段
            "metadata.no_such_key",       # 未知 metadata 键
            "engine",                     # 根键不允许
            "tree",                       # 根键不允许
            "toc_entries[0].text.extra",  # 穿到底层
            "toc_entries[-1].text",       # 负下标
        ]
        for path in bad_paths:
            with self.subTest(path=path):
                result = self.bad("structure_set", {
                    "updates": [{"path": path, "value": "x"}],
                    "reason": "测试非法 path",
                })
                self.assertIn("path", result["error"])
        self.assertEqual(self.structure_bytes(), before)
        self.assert_no_writes()

    def test_set_all_or_nothing(self):
        before = self.structure_bytes()
        result = self.bad("structure_set", {
            "updates": [
                {"path": "toc_entries[0].text", "value": "合法改动"},
                {"path": "toc_entries[5].text", "value": "非法改动"},
            ],
            "reason": "一条非法应全不改",
            "dry_run": False,
        })
        self.assertIn("path", result["error"])
        self.assertEqual(self.structure_bytes(), before)
        self.assert_no_writes()

    def test_set_write_creates_snapshot_and_updates(self):
        result = self.ok("structure_set", {
            "updates": [
                {"path": "toc_entries[0].text", "value": "第一章 新标题"},
                {"path": "metadata.title", "value": "新书名"},
                {"path": "front_matter[0].keep", "value": True},
            ],
            "reason": "结构修复测试",
            "dry_run": False,
        })
        self.assertFalse(result["dry_run"])
        self.assertTrue(result["written"])
        snapshot = result["backup"]
        self.assertIsNotNone(snapshot)
        snapshot_dir = self.backups_dir() / snapshot
        self.assertTrue((snapshot_dir / "manifest.json").is_file())
        manifest = _read_json(snapshot_dir / "manifest.json")
        self.assertEqual(manifest["schema"], 1)
        self.assertEqual([f["name"] for f in manifest["files"]], ["structure.json"])
        data = self.read_structure()
        self.assertEqual(data["toc_entries"][0]["text"], "第一章 新标题")
        self.assertEqual(data["metadata"]["title"], "新书名")
        self.assertTrue(data["front_matter"][0]["keep"])
        # 审计日志
        log = (self.base / "bca_actions.jsonl").read_text(encoding="utf-8")
        self.assertIn("structure_set", log)
        self.assertIn("结构修复测试", log)

    def test_set_can_replace_whole_toc_list(self):
        """补全目录条目：不允许新增 [n]，但允许整表替换根键 toc_entries。"""
        new_toc = self.read_structure()["toc_entries"] + [
            {"text": "第二部分 新篇", "level": 1, "page": 2},
        ]
        result = self.ok("structure_set", {
            "updates": [{"path": "toc_entries", "value": new_toc}],
            "reason": "补全目录条目",
            "dry_run": False,
        })
        self.assertEqual(result["changes"][0]["path"], "toc_entries")
        saved = self.read_structure()["toc_entries"]
        self.assertEqual(len(saved), 3)
        self.assertEqual(saved[-1]["text"], "第二部分 新篇")

    def test_set_rejects_nested_and_duplicate_paths(self):
        self.bad("structure_set", {
            "updates": [
                {"path": "metadata", "value": {}},
                {"path": "metadata.title", "value": "x"},
            ],
            "reason": "嵌套",
        })
        self.bad("structure_set", {
            "updates": [
                {"path": "metadata.title", "value": "a"},
                {"path": "metadata.title", "value": "b"},
            ],
            "reason": "重复",
        })


# ── snapshot(action=create|diff|rollback|list) ─────────────────

class SafetyToolsTest(BcaToolTestCase):
    def test_create_snapshot_and_manifest(self):
        result = self.ok("snapshot", {"action": "create", "label": "手动基线"})
        snapshot_dir = Path(result["dir"])
        self.assertTrue(snapshot_dir.is_dir())
        self.assertEqual(snapshot_dir.parent, self.backups_dir())
        self.assertEqual(snapshot_dir.name, result["snapshot"])
        self.assertEqual(len(result["files"]), 2)
        manifest = _read_json(snapshot_dir / "manifest.json")
        self.assertEqual(manifest["schema"], 1)
        self.assertEqual(manifest["label"], "手动基线")
        self.assertIn("created", manifest)
        names = sorted(f["name"] for f in manifest["files"])
        self.assertEqual(names, ["popo_blocks.json", "structure.json"])
        for entry in manifest["files"]:
            copied = snapshot_dir / Path(entry["name"]).name
            self.assertTrue(copied.is_file())
            self.assertEqual(entry["bytes"], copied.stat().st_size)
            self.assertEqual(entry["sha256"],
                             hashlib.sha256(copied.read_bytes()).hexdigest())
        self.assertEqual(result["created"], manifest["created"])

    def test_create_rejects_escape_and_missing(self):
        for files in (["../outside.json"],
                      [str(self.base / "outside.json")],
                      ["missing.json"]):
            with self.subTest(files=files):
                self.bad("snapshot", {"action": "create", "files": files})
        self.assert_no_writes()

    def test_create_custom_files(self):
        result = self.ok("snapshot", {"action": "create", "files": ["structure.json"]})
        self.assertEqual([f["name"] for f in result["files"]], ["structure.json"])

    def test_create_records_action_audit(self):
        result = self.ok("snapshot", {"action": "create", "label": "审计口径"})
        self.assertEqual(result["action"], "create")
        records = [json.loads(line) for line in
                   (self.base / "bca_actions.jsonl").read_text(
                       encoding="utf-8").splitlines()]
        record = next(r for r in records
                      if r.get("tool") == "snapshot"
                      and (r.get("params") or {}).get("action") == "create")
        self.assertEqual(record["extra"]["snapshot"], result["snapshot"])
        self.assertEqual(record["params"]["label"], "审计口径")

    def test_rollback_dry_run_then_restore(self):
        original = self.read_structure()
        snapshot = self.ok("snapshot", {"action": "create", "label": "改前"})["snapshot"]
        self.ok("structure_set", {
            "updates": [{"path": "toc_entries[0].text", "value": "改坏的标题"}],
            "reason": "制造改动",
            "dry_run": False,
        })
        changed = self.read_structure()
        self.assertNotEqual(changed, original)

        dry = self.ok("snapshot", {"action": "rollback", "snapshot": snapshot})
        self.assertTrue(dry["dry_run"])
        self.assertEqual(sorted(dry["restored"]),
                         ["popo_blocks.json", "structure.json"])
        self.assertIsNone(dry["pre_rollback_snapshot"])
        self.assertEqual(self.read_structure(), changed)  # dry_run 不写盘

        real = self.ok("snapshot", {"action": "rollback", "snapshot": snapshot, "dry_run": False})
        self.assertFalse(real["dry_run"])
        self.assertIsNotNone(real["pre_rollback_snapshot"])
        self.assertTrue((self.backups_dir() / real["pre_rollback_snapshot"]).is_dir())
        self.assertEqual(self.read_structure(), original)
        for change in real["changes"]:
            self.assertEqual(change["op"], "restore")
            self.assertIsNotNone(change["after_sha256"])
        log = (self.base / "bca_actions.jsonl").read_text(encoding="utf-8")
        self.assertIn("rollback", log)

    def test_rollback_rejects_corrupt_snapshot(self):
        snapshot = self.ok("snapshot", {"action": "create"})["snapshot"]
        snapshot_file = self.backups_dir() / snapshot / "structure.json"
        snapshot_file.write_bytes(snapshot_file.read_bytes() + b"tampered")
        before = self.structure_bytes()
        result = self.bad("snapshot", {"action": "rollback", "snapshot": snapshot, "dry_run": False})
        self.assertIn("快照", result["error"])
        self.assertEqual(self.structure_bytes(), before)

    def test_rollback_rejects_unknown_or_escaping_snapshot(self):
        self.bad("snapshot", {"action": "rollback", "snapshot": "no-such-snapshot"})
        self.bad("snapshot", {"action": "rollback", "snapshot": "../outside"})

    def test_diff_report_latest_and_changed_paths(self):
        snapshot = self.ok("snapshot", {"action": "create", "label": "diff 基线"})["snapshot"]
        empty = self.ok("snapshot", {"action": "diff", "snapshot": snapshot})
        self.assertEqual(empty["count"], 0)
        self.assertEqual(empty["changes"], [])
        self.assertFalse(empty["truncated"])

        written = self.ok("structure_set", {
            "updates": [{"path": "toc_entries[0].text", "value": "第一章 改过"}],
            "reason": "制造 diff",
            "dry_run": False,
        })
        report = self.ok("snapshot", {"action": "diff", "snapshot": snapshot})
        self.assertGreaterEqual(report["count"], 1)
        target = next(c for c in report["changes"]
                      if c["path"] == "toc_entries[0].text")
        self.assertEqual(target["file"], "structure.json")
        self.assertEqual(target["op"], "changed")
        self.assertEqual(target["before"], "第一章 开始")
        self.assertEqual(target["after"], "第一章 改过")

        latest = self.ok("snapshot", {"action": "diff", })
        self.assertEqual(latest["snapshot"], written["backup"])
        self.assertGreaterEqual(latest["count"], 1)

    def test_diff_report_keyed_list_aligns_by_id_under_index_shift(self):
        """popo_blocks 删块导致下标整体位移，diff 仍按 id 对齐、条数不膨胀。"""
        blocks = self.read_popo()
        for new_id in (5, 6):
            blocks.append({
                "id": new_id, "type": "text",
                "content": "第{}块".format(new_id), "page": 2, "level": -1,
                "title_level": 0, "bbox": [0, 0, 1, 1],
                "source_label": "text", "source_id": "baci:{}".format(new_id),
                "contd": -1, "image": -1,
            })
        _write_json(self.workdir / "popo_blocks.json", blocks)
        snapshot = self.ok("snapshot", {"action": "create"})["snapshot"]
        # 删 id=3（下标 2）→ id 4/5/6 整体前移；再改 id=6 的 level
        self.ok("popo_remove", {
            "ids": [3], "reason": "测试删块", "evidence": "测试", "dry_run": False,
        })
        self.ok("popo_update", {
            "edits": [{"id": 6, "set": {"level": 2}}],
            "reason": "测试改字段", "dry_run": False,
        })

        report = self.ok("snapshot", {"action": "diff", "snapshot": snapshot})
        paths = [change["path"] for change in report["changes"]]
        self.assertEqual(set(paths), {"popo_blocks[id=3]",
                                      "popo_blocks[id=6].level"})
        self.assertEqual(report["count"], 2)
        self.assertFalse(report["truncated"])
        removed = next(c for c in report["changes"]
                       if c["path"] == "popo_blocks[id=3]")
        self.assertEqual(removed["op"], "removed")
        self.assertIn("幻影页眉", removed["before"])
        self.assertIsNone(removed["after"])
        changed = next(c for c in report["changes"]
                       if c["path"] == "popo_blocks[id=6].level")
        self.assertEqual(changed["op"], "changed")
        self.assertEqual(changed["before"], "-1")
        self.assertEqual(changed["after"], "2")

    def test_diff_report_keyed_list_added_and_removed(self):
        snapshot = self.ok("snapshot", {"action": "create"})["snapshot"]
        blocks = self.read_popo()
        phantom = next(b for b in blocks if b["id"] == 3)
        remaining = [b for b in blocks if b["id"] != phantom["id"]]
        remaining.append({
            "id": 99, "type": "text", "content": "新增的块", "page": 2,
            "level": -1, "title_level": 0, "bbox": [0, 0, 1, 1],
            "source_label": "text", "source_id": "baci:99", "contd": -1,
            "image": -1,
        })
        _write_json(self.workdir / "popo_blocks.json", remaining)

        report = self.ok("snapshot", {"action": "diff", "snapshot": snapshot})
        paths = [change["path"] for change in report["changes"]]
        self.assertEqual(set(paths), {"popo_blocks[id=3]",
                                      "popo_blocks[id=99]"})
        self.assertEqual(report["count"], 2)
        removed = next(c for c in report["changes"]
                       if c["path"] == "popo_blocks[id=3]")
        self.assertEqual(removed["op"], "removed")
        self.assertIn("幻影页眉", removed["before"])
        added = next(c for c in report["changes"]
                     if c["path"] == "popo_blocks[id=99]")
        self.assertEqual(added["op"], "added")
        self.assertIsNone(added["before"])
        self.assertIn("新增的块", added["after"])

    def test_diff_report_falls_back_to_index_without_unique_ids(self):
        duplicate = [
            {"id": 1, "content": "a"},
            {"id": 1, "content": "b"},
        ]
        _write_json(self.workdir / "popo_blocks.json", duplicate)
        snapshot = self.ok("snapshot", {"action": "create"})["snapshot"]
        duplicate[1]["content"] = "B"
        _write_json(self.workdir / "popo_blocks.json", duplicate)
        report = self.ok("snapshot", {"action": "diff", "snapshot": snapshot})
        self.assertEqual([c["path"] for c in report["changes"]], ["[1].content"])
        self.assertEqual(report["changes"][0]["before"], "b")
        self.assertEqual(report["changes"][0]["after"], "B")

    def test_diff_report_non_json_file(self):
        binary = self.workdir / "notes.bin"
        binary.write_bytes(b"\x00\x01\x02")
        snapshot = self.ok("snapshot", {"action": "create", "files": ["notes.bin"]})["snapshot"]
        binary.write_bytes(b"\x03\x04\x05")
        report = self.ok("snapshot", {"action": "diff", "snapshot": snapshot})
        self.assertEqual(report["count"], 1)
        change = report["changes"][0]
        self.assertEqual(change["file"], "notes.bin")
        self.assertEqual(change["op"], "changed")
        self.assertEqual(change["note"], "binary/non-json")

    def test_diff_report_without_snapshots(self):
        self.bad("snapshot", {"action": "diff", })


# ── popo_update / popo_remove ─────────────────────────────────

class MutateToolsTest(BcaToolTestCase):
    def test_update_content_requires_evidence(self):
        before = self.popo_bytes()
        result = self.bad("popo_update", {
            "edits": [{"id": 2, "set": {"content": "新正文"}}],
            "reason": "改正文",
        })
        self.assertIn("改 content 必须给 evidence", result["error"])
        self.assertEqual(self.popo_bytes(), before)
        self.assert_no_writes()

    def test_update_dry_run_no_write(self):
        before = self.popo_bytes()
        result = self.ok("popo_update", {
            "edits": [{"id": 2, "set": {"content": "从 Stage1 原样取回的正文"}}],
            "reason": "改正文",
            "evidence": "Stage1 paddleocr baci:2 原文",
        })
        self.assertTrue(result["dry_run"])
        self.assertEqual(result["changes"], [{
            "id": 2, "field": "content",
            "before": "这是第一章的正文内容。",
            "after": "从 Stage1 原样取回的正文",
        }])
        self.assertEqual(self.popo_bytes(), before)
        self.assert_no_writes()

    def test_update_rejects_bad_fields_and_missing_ids(self):
        self.bad("popo_update", {
            "edits": [{"id": 2, "set": {"no_such_field": 1}}],
            "reason": "x",
        })
        result = self.bad("popo_update", {
            "edits": [{"id": 999, "set": {"level": 2}}],
            "reason": "x",
        })
        self.assertIn("999", result["error"])
        self.bad("popo_update", {
            "edits": [{"id": 2}],
            "reason": "x",
        })

    def test_update_all_or_nothing(self):
        before = self.popo_bytes()
        self.bad("popo_update", {
            "edits": [
                {"id": 2, "set": {"level": 2}},
                {"id": 999, "set": {"level": 1}},
            ],
            "reason": "一条不存在应全不改",
            "dry_run": False,
        })
        self.assertEqual(self.popo_bytes(), before)
        self.assert_no_writes()

    def test_update_write_creates_snapshot(self):
        result = self.ok("popo_update", {
            "edits": [
                {"id": 2, "set": {"content": "从 Stage1 原样取回的正文"}},
                {"id": 1, "set": {"level": 1, "title_level": 1}},
            ],
            "reason": "修块测试",
            "evidence": "Stage1 paddleocr baci:2 原文",
            "dry_run": False,
        })
        self.assertTrue(result["written"])
        blocks = {b["id"]: b for b in self.read_popo()}
        self.assertEqual(blocks[2]["content"], "从 Stage1 原样取回的正文")
        self.assertEqual(len(result["changes"]), 3)
        snapshot_dir = self.backups_dir() / result["backup"]
        self.assertTrue((snapshot_dir / "manifest.json").is_file())
        manifest = _read_json(snapshot_dir / "manifest.json")
        self.assertEqual([f["name"] for f in manifest["files"]], ["popo_blocks.json"])
        log = (self.base / "bca_actions.jsonl").read_text(encoding="utf-8")
        self.assertIn("popo_update", log)

    def test_remove_requires_evidence(self):
        self.bad("popo_remove", {"ids": [3], "reason": "幻影页眉"})
        self.bad("popo_remove", {"ids": [3], "reason": "幻影页眉", "evidence": ""})

    def test_remove_dry_run_no_archive(self):
        before = self.popo_bytes()
        result = self.ok("popo_remove", {
            "ids": [3],
            "reason": "页眉抬成的幻影块",
            "evidence": "PDF p2 无此行",
        })
        self.assertTrue(result["dry_run"])
        self.assertEqual(result["removed"], [{
            "id": 3, "page": 2, "type": "text", "content": "幻影页眉",
        }])
        self.assertIsNone(result["archive_path"])
        self.assertIsNone(result["backup"])
        self.assertEqual(self.popo_bytes(), before)
        self.assertFalse((self.base / "archive").exists())
        self.assert_no_writes()

    def test_remove_write_archives_content(self):
        result = self.ok("popo_remove", {
            "ids": [3],
            "reason": "页眉抬成的幻影块",
            "evidence": "PDF p2 无此行",
            "dry_run": False,
        })
        self.assertTrue(result["written"])
        archive_path = Path(result["archive_path"])
        self.assertTrue(archive_path.is_file())
        self.assertEqual(archive_path.parent, self.base / "archive")
        records = [json.loads(line) for line in
                   archive_path.read_text(encoding="utf-8").splitlines() if line.strip()]
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["reason"], "页眉抬成的幻影块")
        self.assertEqual(records[0]["evidence"], "PDF p2 无此行")
        self.assertEqual(records[0]["block"]["id"], 3)
        self.assertEqual(records[0]["block"]["content"], "幻影页眉")
        remaining_ids = [b["id"] for b in self.read_popo()]
        self.assertNotIn(3, remaining_ids)
        snapshot_dir = self.backups_dir() / result["backup"]
        self.assertTrue((snapshot_dir / "manifest.json").is_file())

    def test_remove_same_second_archives_are_unique(self):
        """task-24：同一秒两次 remove 必须两个归档文件、内容都在（绝不覆盖）。"""
        with mock.patch("bca.context._now_tag", return_value="TESTTAG"):
            r1 = self.ok("popo_remove", {
                "ids": [3], "reason": "第一次归档", "evidence": "PDF p2 无此行",
                "dry_run": False,
            })
            r2 = self.ok("popo_remove", {
                "ids": [2], "reason": "第二次归档", "evidence": "PDF p1 无此行",
                "dry_run": False,
            })
        p1, p2 = Path(r1["archive_path"]), Path(r2["archive_path"])
        self.assertNotEqual(p1, p2)
        self.assertEqual(p1.name, "removed_blocks_TESTTAG.jsonl")
        self.assertEqual(p2.name, "removed_blocks_TESTTAG-2.jsonl")
        self.assertTrue(p1.is_file())
        self.assertTrue(p2.is_file())
        rec1 = [json.loads(ln) for ln in p1.read_text(encoding="utf-8").splitlines() if ln.strip()]
        rec2 = [json.loads(ln) for ln in p2.read_text(encoding="utf-8").splitlines() if ln.strip()]
        self.assertEqual(len(rec1), 1)
        self.assertEqual(len(rec2), 1)
        self.assertEqual(rec1[0]["reason"], "第一次归档")
        self.assertEqual(rec1[0]["block"]["id"], 3)
        self.assertEqual(rec2[0]["reason"], "第二次归档")
        self.assertEqual(rec2[0]["block"]["id"], 2)
        remaining = [b["id"] for b in self.read_popo()]
        self.assertNotIn(3, remaining)
        self.assertNotIn(2, remaining)

    def test_remove_never_overwrites_existing_archive(self):
        """已存在的同秒归档文件绝不被覆盖：新记录走 -2 后缀。"""
        archive_dir = self.base / "archive"
        archive_dir.mkdir(parents=True, exist_ok=True)
        preexisting = archive_dir / "removed_blocks_TESTTAG.jsonl"
        preexisting.write_text("pre-existing-record\n", encoding="utf-8")
        with mock.patch("bca.context._now_tag", return_value="TESTTAG"):
            result = self.ok("popo_remove", {
                "ids": [3], "reason": "新归档", "evidence": "PDF p2 无此行",
                "dry_run": False,
            })
        path = Path(result["archive_path"])
        self.assertNotEqual(path, preexisting)
        self.assertEqual(path.name, "removed_blocks_TESTTAG-2.jsonl")
        self.assertEqual(preexisting.read_text(encoding="utf-8"), "pre-existing-record\n")
        self.assertTrue(path.is_file())

    def test_remove_missing_id_no_side_effects(self):
        before = self.popo_bytes()
        result = self.bad("popo_remove", {
            "ids": [3, 999],
            "reason": "有一条不存在",
            "evidence": "测试",
            "dry_run": False,
        })
        self.assertIn("999", result["error"])
        self.assertEqual(self.popo_bytes(), before)
        self.assertFalse((self.base / "archive").exists())
        self.assert_no_writes()


# ── popo_insert ────────────────────────────────────────────────

class PopoInsertTest(BcaToolTestCase):
    """把 Stage1 里完好的块原样插回 popo_blocks（P2 修复工具）。"""

    def _rewrite_content_list(self, extra_items):
        items = _content_list()
        items.extend(extra_items)
        _write_json(self.workdir / "paddleocr" / (BOOK + "_content_list.json"),
                    items)
        return BcaContext(self.workdir, run_dir=self.base)

    @staticmethod
    def _header_stage1_item():
        return {"type": "header", "page_idx": 252, "text": "引言",
                "bbox": [142, 101, 230, 131], "text_level": None}

    @staticmethod
    def _empty_stage1_item():
        return {"type": "text", "page_idx": 253, "text": "",
                "bbox": [0, 0, 1, 1]}

    def test_insert_dry_run_no_write(self):
        before = self.popo_bytes()
        result = self.ok("popo_insert", {
            "items": [{"stage1_idx": 1, "position": {"before_id": 2}}],
            "reason": "测试插回",
            "evidence": "Stage1 paddleocr idx=1",
        })
        self.assertTrue(result["dry_run"])
        self.assertFalse(result["written"])
        self.assertIsNone(result["backup"])
        self.assertEqual(len(result["inserted"]), 1)
        inserted = result["inserted"][0]
        self.assertEqual(inserted["new_id"], 5)  # fixture max id = 4
        self.assertEqual(inserted["stage1_idx"], 1)
        self.assertEqual(inserted["page"], 2)    # page_idx 1 + 1
        self.assertEqual(inserted["type"], "text")  # 默认类型
        self.assertEqual(inserted["level"], -1)
        self.assertIn("第一章 开始", inserted["content"])
        self.assertEqual(self.popo_bytes(), before)
        self.assert_no_writes()

    def test_insert_write_defaults_and_normalized_bbox(self):
        ctx = self._rewrite_content_list([self._header_stage1_item()])
        result = self.ok("popo_insert", {
            "items": [
                {"stage1_idx": 5, "position": {"before_id": 2}},
                # 第二个：after_id 定位 + 默认字段（Stage1 header -> 默认 type=text）
                {"stage1_idx": 1, "position": {"after_id": 1}},
            ],
            "reason": "插回被丢的引言块",
            "evidence": "Stage1 idx=5 是 p253 『引言』header",
            "dry_run": False,
        }, ctx)
        self.assertTrue(result["written"])
        self.assertIsNotNone(result["backup"])
        snapshot_dir = self.backups_dir() / result["backup"]
        self.assertTrue((snapshot_dir / "manifest.json").is_file())

        blocks = self.read_popo()
        self.assertEqual(len(blocks), 6)
        by_id = {b["id"]: b for b in blocks}
        self.assertIn(5, by_id)
        self.assertIn(6, by_id)

        header = by_id[5]
        self.assertEqual(header["type"], "text")   # 未覆盖 -> 默认 text
        self.assertEqual(header["content"], "引言")
        self.assertEqual(header["page"], 253)      # 252 + 1
        self.assertEqual(header["source_label"], "header")
        self.assertEqual(header["source_id"], "baci:5")
        self.assertEqual(header["level"], -1)
        self.assertIsNone(header["title_level"])
        self.assertEqual(header["contd"], -1)
        self.assertEqual(header["image"], -1)
        self.assertAlmostEqual(header["bbox"][0], 0.142)
        self.assertAlmostEqual(header["bbox"][1], 0.101)
        self.assertAlmostEqual(header["bbox"][2], 0.230)
        self.assertAlmostEqual(header["bbox"][3], 0.131)

        second = by_id[6]
        self.assertEqual(second["content"], "第一章 开始")
        self.assertEqual(second["source_id"], "baci:1")
        # 顺序：after_id=1 -> 紧跟 id1；before_id=2 -> 紧跟 id1 之后
        order = [b["id"] for b in blocks]
        self.assertEqual(order, [1, 6, 5, 2, 3, 4])

        log = (self.base / "bca_actions.jsonl").read_text(encoding="utf-8")
        self.assertIn("popo_insert", log)

    def test_insert_append_position(self):
        result = self.ok("popo_insert", {
            "items": [{"stage1_idx": 0, "position": {"append": True},
                       "set": {"type": "title", "level": 1,
                               "title_level": 1, "page": 9}}],
            "reason": "追加块",
            "evidence": "Stage1 idx=0",
            "dry_run": False,
        })
        self.assertTrue(result["written"])
        blocks = self.read_popo()
        last = blocks[-1]
        self.assertEqual(last["id"], 5)
        self.assertEqual(last["type"], "title")
        self.assertEqual(last["level"], 1)
        self.assertEqual(last["title_level"], 1)
        self.assertEqual(last["page"], 9)
        self.assertEqual(last["content"], "封面文字")

    def test_insert_all_or_nothing_and_reports_all_errors(self):
        ctx = self._rewrite_content_list([self._header_stage1_item(),
                                          self._empty_stage1_item()])
        before = self.popo_bytes()
        result = self.bad("popo_insert", {
            "items": [
                {"stage1_idx": 1, "position": {"before_id": 2}},
                {"stage1_idx": 999, "position": {"before_id": 2}},
                {"stage1_idx": 6, "position": {"before_id": 2}},
            ],
            "reason": "一条越界应全不改",
            "evidence": "测试",
            "dry_run": False,
        }, ctx)
        self.assertIn("999", result["error"])
        self.assertIn("文本为空", result["error"])
        self.assertEqual(self.popo_bytes(), before)
        self.assert_no_writes()

    def test_insert_position_and_set_validation(self):
        ctx = self._rewrite_content_list([self._header_stage1_item()])
        before = self.popo_bytes()
        bad_items = [
            {"stage1_idx": 1},                                    # 缺 position
            {"stage1_idx": 1, "position": {"before_id": 2, "after_id": 2}},
            {"stage1_idx": 1, "position": {"before_id": 999}},
            {"stage1_idx": 1, "position": {"append": False}},
            {"stage1_idx": 1, "position": {"append": True},
             "set": {"no_such_field": 1}},
        ]
        for item in bad_items:
            with self.subTest(item=item):
                result = self.bad("popo_insert", {
                    "items": [item],
                    "reason": "非法位置/字段",
                    "evidence": "测试",
                }, ctx)
                self.assertIn("校验失败", result["error"])
        # stage1_idx 重复
        result = self.bad("popo_insert", {
            "items": [
                {"stage1_idx": 1, "position": {"append": True}},
                {"stage1_idx": 1, "position": {"append": True}},
            ],
            "reason": "重复 idx",
            "evidence": "测试",
        }, ctx)
        self.assertIn("重复", result["error"])
        self.assertEqual(self.popo_bytes(), before)
        self.assert_no_writes()

    def test_insert_content_override(self):
        result = self.ok("popo_insert", {
            "items": [{"stage1_idx": 1, "position": {"before_id": 1},
                       "set": {"type": "title", "content": "覆盖的标题"}}],
            "reason": "覆盖 content 测试",
            "evidence": "Stage1 idx=1 原样取回并改写为标题",
            "dry_run": False,
        })
        self.assertTrue(result["written"])
        blocks = self.read_popo()
        self.assertEqual(blocks[0]["id"], 5)
        self.assertEqual(blocks[0]["content"], "覆盖的标题")
        self.assertEqual(blocks[0]["type"], "title")


# ── render_outputs / epub_inspect(mode=nav|validate) ───────────

class RenderToolsTest(BcaToolTestCase):
    def _render_ctx(self):
        if fitz is None:  # pragma: no cover
            self.skipTest("PyMuPDF 不可用，跳过渲染用例")
        _make_pdf(self.pdf)
        return BcaContext(self.workdir, run_dir=self.base, pdf_path=str(self.pdf))

    # ── render_outputs(formats=["epub"]) helper：返回旧 render_epub 契约 payload ──

    def render(self, params=None, ctx=None):
        payload = dict(params or {})
        payload.setdefault("formats", ["epub"])
        payload.setdefault("dry_run", False)
        result = self.ok("render_outputs", payload, ctx)
        return result["epub"]

    def render_bad(self, params=None, ctx=None):
        payload = dict(params or {})
        payload.setdefault("formats", ["epub"])
        payload.setdefault("dry_run", False)
        return self.bad("render_outputs", payload, ctx)

    # ── 合成最小 EPUB（不渲染，专测 nav/validate） ──

    def _write_fake_epub(self, path, nav_items, chapter_body=None, with_nav=True):
        if chapter_body is None:
            chapter_body = '<h1 id="sec1">第一章</h1><p>正文。</p>'
        nav = (
            '<?xml version="1.0" encoding="utf-8"?>\n'
            '<html xmlns="http://www.w3.org/1999/xhtml"><head><title>t</title></head>'
            '<body><nav epub:type="toc"><ol>' + nav_items +
            '</ol></nav></body></html>')
        opf = (
            '<?xml version="1.0" encoding="utf-8"?>\n'
            '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" '
            'unique-identifier="id"><metadata '
            'xmlns:dc="http://purl.org/dc/elements/1.1/">'
            '<dc:identifier id="id">fake</dc:identifier><dc:title>t</dc:title>'
            '<dc:language>zh</dc:language></metadata><manifest>'
            '<item href="nav.xhtml" id="nav" media-type="application/xhtml+xml"/>'
            '<item href="chapter_0.xhtml" id="ch0" '
            'media-type="application/xhtml+xml"/></manifest>'
            '<spine><itemref idref="nav"/><itemref idref="ch0"/></spine></package>')
        container = (
            '<?xml version="1.0"?><container version="1.0" '
            'xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles>'
            '<rootfile full-path="EPUB/content.opf" '
            'media-type="application/oebps-package+xml"/></rootfiles></container>')
        chapter = ('<?xml version="1.0" encoding="utf-8"?>'
                   '<html xmlns="http://www.w3.org/1999/xhtml"><body>'
                   + chapter_body + '</body></html>')
        path.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(str(path), "w") as zf:
            zf.writestr("mimetype", "application/epub+zip")
            zf.writestr("META-INF/container.xml", container)
            zf.writestr("EPUB/content.opf", opf)
            zf.writestr("EPUB/chapter_0.xhtml", chapter)
            if with_nav:
                zf.writestr("EPUB/nav.xhtml", nav)

    # ── render_epub ──

    def test_render_dry_run_does_not_write(self):
        result = self.render({"dry_run": True})
        self.assertTrue(result["dry_run"])
        self.assertEqual(result["book"], TITLE)
        self.assertEqual(result["content_blocks"], 5)
        self.assertEqual(result["engine"], "popo")
        self.assertEqual(result["toc_entries_count"], 2)
        expected = Path(result["expected_output"])
        self.assertEqual(expected.parent, self.workdir / "epub")
        self.assertEqual(expected.name, TITLE + ".epub")
        self.assertEqual(result["old_epub"], [])
        self.assertFalse((self.workdir / "epub").exists())
        self.assertFalse((self.workdir / "cover.jpg").exists())
        self.assertFalse((self.base / "archive").exists())
        self.assertEqual(self.read_structure(), _structure())

    def test_render_epub_end_to_end(self):
        ctx = self._render_ctx()
        result = self.render({}, ctx)
        self.assertFalse(result["dry_run"])
        epub_path = Path(result["epub_path"])
        self.assertTrue(epub_path.is_file())
        self.assertEqual(epub_path.parent, self.workdir / "epub")
        self.assertEqual(epub_path.name, TITLE + ".epub")
        content = epub_path.read_bytes()
        self.assertEqual(result["bytes"], len(content))
        self.assertEqual(result["sha256"], hashlib.sha256(content).hexdigest())
        self.assertFalse(result["previous_epub_archived"])
        self.assertTrue(result["cover_archived"])
        self.assertIsInstance(result["log_tail"], list)
        self.assertTrue(result["log_tail"])
        # FIXLOG 079：根级 cover.jpg 有意保留（供随后 md/tex 导出使用），
        # 同时持久化到 run_dir/assets 并归档一份；\*.epub 仍不留在根级。
        self.assertTrue((self.workdir / "cover.jpg").is_file())
        self.assertTrue((self.base / "assets" / "cover.jpg").is_file())
        self.assertEqual(list(self.workdir.glob("*.epub")), [])
        archive_dir = Path(result["archive_dir"])
        self.assertTrue((archive_dir / "cover.jpg").is_file())

        nav = self.ok("epub_inspect", {"mode": "nav", })
        titles = [entry["title"] for entry in nav["nav"]]
        self.assertIn("第一章 开始", titles)
        self.assertIn("后记", titles)
        self.assertEqual(nav["flat_count"], len(nav["nav"]))
        self.assertTrue(all(entry["depth"] == 0 for entry in nav["nav"]))
        self.assertEqual(Path(nav["epub"]), epub_path)

        validation = self.ok("epub_inspect", {"mode": "validate", })
        self.assertTrue(validation["valid"], msg="issues: {}".format(validation["issues"]))
        self.assertEqual(validation["issues"], [])
        self.assertEqual(Path(validation["epub"]), epub_path)
        # A2：封面进 nav 第 0 条（原 2 条不变，+1）
        self.assertEqual(validation["stats"]["nav_links"], 3)
        self.assertEqual(validation["stats"]["broken_links"], 0)
        self.assertGreaterEqual(validation["stats"]["xhtml_files"], 2)

        # 多 EPUB 时默认取最新，并把其它列在 others
        copy = epub_path.parent / "旧副本.epub"
        copy.write_bytes(content)
        old_time = time.time() - 3600
        os.utime(str(copy), (old_time, old_time))
        dump = self.ok("epub_inspect", {"mode": "nav", })
        self.assertEqual(Path(dump["epub"]), epub_path)
        self.assertIn(str(copy), dump["others"])

    def test_render_epub_cover_in_nav(self):
        """A2：封面页必须进 nav 第 0 条（cover_not_in_nav 归零）；原条目顺序不变。"""
        ctx = self._render_ctx()
        result = self.render({}, ctx)
        epub_path = Path(result["epub_path"])
        nav = self.ok("epub_inspect", {"mode": "nav", })
        entries = nav["nav"]
        self.assertEqual(len(entries), 3)
        self.assertEqual(entries[0]["title"], "封面")
        self.assertEqual(entries[0]["href"], "cover.xhtml")
        # 既有 2 条顺序不变，仅在最前加封面入口
        self.assertEqual([e["title"] for e in entries[1:]], ["第一章 开始", "后记"])
        self.assertTrue(all(e["depth"] == 0 for e in entries))
        validation = self.ok("epub_inspect", {"mode": "validate", })
        self.assertTrue(validation["valid"], msg="issues: {}".format(validation["issues"]))
        self.assertEqual(validation["stats"]["nav_links"], 3)
        self.assertEqual(validation["stats"]["broken_links"], 0)
        # cover_guard：nav 有入口 → cover_not_in_nav 不再报
        scan = self.ok("readability_scan", {"checks": ["cover_guard"], })
        self.assertEqual(scan["counts"].get("cover_not_in_nav", 0), 0)
        with zipfile.ZipFile(str(epub_path)) as zf:
            names = zf.namelist()
        self.assertTrue(any(n.endswith("cover.xhtml") for n in names))
        self.assertTrue(any(n.endswith("images/cover.jpg") for n in names))

    def test_render_epub_no_cover_source_keeps_nav(self):
        """失败方向=不动作：无封面源时 nav 不新增入口、不产生坏链。"""
        ctx = self._render_ctx()
        with mock.patch("stage3_epub.ensure_cover_asset", return_value=None):
            result = self.render({}, ctx)
        self.assertFalse(result["cover_archived"])
        nav = self.ok("epub_inspect", {"mode": "nav", })
        self.assertEqual([e["title"] for e in nav["nav"]], ["第一章 开始", "后记"])
        self.assertEqual(nav["flat_count"], 2)
        validation = self.ok("epub_inspect", {"mode": "validate", })
        self.assertTrue(validation["valid"], msg="issues: {}".format(validation["issues"]))
        self.assertEqual(validation["stats"]["broken_links"], 0)

    def test_promote_block_then_render_reflects_nav(self):
        """改块晋升标题 -> 重渲染 -> nav 里出现新标题（baci P1 的工具链预演）。"""
        ctx = self._render_ctx()
        self.ok("popo_update", {
            "edits": [{"id": 2, "set": {
                "type": "title", "level": 1, "title_level": 1,
                "content": "第二章 晋升",
            }}],
            "reason": "把正文块晋升为篇/章标题",
            "evidence": "PDF p2 文字层写着该标题",
            "dry_run": False,
        }, ctx)
        self.ok("popo_remove", {
            "ids": [3],
            "reason": "移除页眉抬成的幻影块",
            "evidence": "PDF p2 无此行",
            "dry_run": False,
        }, ctx)
        result = self.render({}, ctx)
        self.assertTrue(Path(result["epub_path"]).is_file())
        nav = self.ok("epub_inspect", {"mode": "nav", })
        titles = [entry["title"] for entry in nav["nav"]]
        self.assertIn("第二章 晋升", titles)
        # A2：封面进 nav 第 0 条 → 原 3 条变 4 条
        self.assertEqual(nav["flat_count"], 4)
        validation = self.ok("epub_inspect", {"mode": "validate", })
        self.assertTrue(validation["valid"], msg=validation["issues"])

    def test_render_epub_archives_previous_and_failure_keeps_old(self):
        ctx = self._render_ctx()
        first = self.render({}, ctx)
        first_path = Path(first["epub_path"])
        first_bytes = first_path.read_bytes()

        second = self.render({}, ctx)
        self.assertTrue(second["previous_epub_archived"])
        archive_dir = Path(second["archive_dir"])
        archived = list(archive_dir.glob("*.epub"))
        self.assertEqual(len(archived), 1)
        self.assertEqual(archived[0].read_bytes(), first_bytes)
        self.assertEqual(len(list((self.workdir / "epub").glob("*.epub"))), 1)

        # 渲染失败：旧 EPUB 不动作（仍在 epub/），BcaError 说明残留
        popo_path = self.workdir / "popo_blocks.json"
        good_popo = popo_path.read_bytes()
        popo_path.write_text("{broken json", encoding="utf-8")
        try:
            result = self.render_bad({}, ctx)
        finally:
            popo_path.write_bytes(good_popo)
        self.assertIn("渲染失败", result["error"])
        self.assertTrue(Path(second["epub_path"]).is_file())
        self.assertEqual(list(self.workdir.glob("*.epub")), [])

    # ── nav_dump ──

    def test_nav_dump_parses_nested_nav_and_entities(self):
        epub_dir = self.workdir / "epub"
        epub_dir.mkdir()
        path = epub_dir / "fake.epub"
        nav_items = (
            '<li><a href="chapter_0.xhtml">A &amp; B &#x2764; 标题</a>'
            '<ol><li><a href="chapter_0.xhtml#sec1">第一节 子标题</a></li></ol></li>'
            '<li><a href="chapter_0.xhtml#sec1">第二章</a></li>')
        self._write_fake_epub(path, nav_items)
        result = self.ok("epub_inspect", {"mode": "nav", })
        self.assertEqual(Path(result["epub"]), path)
        self.assertEqual(result["flat_count"], 3)
        self.assertEqual(result["nav"], [
            {"depth": 0, "title": "A & B ❤ 标题", "href": "chapter_0.xhtml"},
            {"depth": 1, "title": "第一节 子标题", "href": "chapter_0.xhtml#sec1"},
            {"depth": 0, "title": "第二章", "href": "chapter_0.xhtml#sec1"},
        ])

    def test_nav_dump_multiple_epubs_picks_latest(self):
        epub_dir = self.workdir / "epub"
        epub_dir.mkdir()
        old = epub_dir / "old.epub"
        new = epub_dir / "new.epub"
        self._write_fake_epub(old, '<li><a href="chapter_0.xhtml">旧</a></li>')
        self._write_fake_epub(new, '<li><a href="chapter_0.xhtml">新</a></li>')
        os.utime(str(old), (time.time() - 3600, time.time() - 3600))
        result = self.ok("epub_inspect", {"mode": "nav", })
        self.assertEqual(Path(result["epub"]), new)
        self.assertEqual([entry["title"] for entry in result["nav"]], ["新"])
        self.assertIn(str(old), result["others"])

    def test_nav_dump_rejects_bad_zip(self):
        broken = self.base / "broken.epub"
        broken.write_bytes(b"not a zip at all")
        self.bad("epub_inspect", {"mode": "nav", "epub_path": str(broken)})
        self.bad("epub_inspect", {"mode": "nav", "epub_path": str(self.base / "missing.epub")})

    # ── validate_epub ──

    def test_validate_epub_ok(self):
        path = self.base / "valid.epub"
        self._write_fake_epub(
            path, '<li><a href="chapter_0.xhtml">第一章</a>'
                  '<ol><li><a href="chapter_0.xhtml#sec1">第一节</a></li></ol></li>')
        result = self.ok("epub_inspect", {"mode": "validate", "epub_path": str(path)})
        self.assertTrue(result["valid"], msg="issues: {}".format(result["issues"]))
        self.assertEqual(result["issues"], [])
        self.assertEqual(result["stats"]["nav_links"], 2)
        self.assertEqual(result["stats"]["broken_links"], 0)
        self.assertEqual(result["stats"]["xhtml_files"], 2)

    def test_validate_epub_detects_broken_link_and_missing_anchor(self):
        broken = self.base / "broken-link.epub"
        self._write_fake_epub(broken, '<li><a href="missing_0.xhtml">坏链</a></li>')
        result = self.ok("epub_inspect", {"mode": "validate", "epub_path": str(broken)})
        self.assertFalse(result["valid"])
        kinds = [issue["kind"] for issue in result["issues"]]
        self.assertIn("broken_link", kinds)
        self.assertEqual(result["stats"]["broken_links"], 1)

        anchor = self.base / "missing-anchor.epub"
        self._write_fake_epub(anchor, '<li><a href="chapter_0.xhtml#nope">锚</a></li>')
        result = self.ok("epub_inspect", {"mode": "validate", "epub_path": str(anchor)})
        self.assertFalse(result["valid"])
        kinds = [issue["kind"] for issue in result["issues"]]
        self.assertIn("missing_anchor", kinds)
        self.assertEqual(result["stats"]["broken_links"], 1)

    def test_validate_epub_detects_missing_nav(self):
        path = self.base / "no-nav.epub"
        self._write_fake_epub(path, "", with_nav=False)
        result = self.ok("epub_inspect", {"mode": "validate", "epub_path": str(path)})
        self.assertFalse(result["valid"])
        kinds = [issue["kind"] for issue in result["issues"]]
        self.assertIn("nav", kinds)

    def test_validate_epub_bad_zip_is_soft_failure(self):
        broken = self.base / "garbage.epub"
        broken.write_bytes(b"this is definitely not a zip archive")
        result = self.ok("epub_inspect", {"mode": "validate", "epub_path": str(broken)})
        self.assertFalse(result["valid"])
        self.assertEqual(result["issues"][0]["kind"], "zip")
        self.assertEqual(result["stats"], {})




# ── snapshot(action=list) 新能力 ───────────────────────────────

class SnapshotListTest(BcaToolTestCase):
    def test_list_empty_then_after_backup(self):
        empty = self.ok("snapshot", {"action": "list"})
        self.assertEqual(empty["action"], "list")
        self.assertEqual(empty["count"], 0)
        self.assertIsNone(empty["latest"])
        self.assertTrue(Path(empty["root"]).name == "backups")

        created = self.ok("snapshot", {"action": "create", "label": "list 测试"})
        listing = self.ok("snapshot", {"action": "list"})
        self.assertEqual(listing["count"], 1)
        self.assertEqual(listing["latest"], created["snapshot"])
        entry = listing["snapshots"][0]
        self.assertEqual(entry["snapshot"], created["snapshot"])
        self.assertEqual(entry["label"], "list 测试")
        self.assertEqual([item["name"] for item in entry["files"]],
                         ["structure.json", "popo_blocks.json"])

    def test_snapshot_action_and_param_validation(self):
        for params in ({"action": "nope"}, {"action": "diff", "dry_run": True},
                       {"action": "list", "snapshot": "x"}, {"action": 1},
                       {"action": "create", "snapshot": "x"},
                       {"action": "create", "dry_run": True},
                       {"action": "diff", "label": "x"},
                       {"action": "diff", "files": ["structure.json"]},
                       {"action": "rollback", "snapshot": "x",
                        "files": ["structure.json"]},
                       {"action": "list", "label": "x"}):
            with self.subTest(params=params):
                self.bad("snapshot", params)

    def test_legacy_backup_name_removed(self):
        """2026-11-01 工具合并：backup 并入 snapshot(action=create)，旧名必须消失。"""
        result = self.bad("backup", {})
        self.assertIn("未知工具", result["error"])


# ── popo_update op=update|unescape（第 5 场合并）────────────────

class PopoUpdateOpTest(BcaToolTestCase):
    def test_op_defaults_to_update(self):
        result = self.ok("popo_update", {
            "edits": [{"id": 2, "set": {"level": 2}}], "reason": "默认 op",
        })
        self.assertEqual(result["op"], "update")

    def test_op_cross_params_rejected(self):
        self.bad("popo_update", {
            "op": "unescape", "edits": [{"id": 2, "set": {"level": 2}}],
            "reason": "x", "evidence": "y",
        })
        self.bad("popo_update", {
            "op": "update", "ids": [1], "reason": "x",
        })
        self.bad("popo_update", {"op": "nope", "reason": "x"})

    def test_unescape_requires_evidence(self):
        result = self.bad("popo_update", {"op": "unescape", "reason": "x"})
        self.assertIn("evidence", result["error"])


# ── 风格通道写入（popo_update 字段白名单 style/style_group）────

class StyleChannelWriteTest(BcaToolTestCase):
    """style/style_group 写入通道：白名单校验、空串/null 清除、不改 content 不要 evidence。"""

    def _blocks(self):
        return {block["id"]: block for block in self.read_popo()}

    def test_style_dry_run_diff_without_evidence(self):
        before = self.popo_bytes()
        result = self.ok("popo_update", {
            "edits": [{"id": 2, "set": {"style": "epigraph",
                                        "style_group": "ch-one"}}],
            "reason": "标注章首提要框（只加风格注解，不改内容）",
        })
        self.assertEqual(result["op"], "update")
        self.assertTrue(result["dry_run"])
        self.assertEqual(result["changes"], [
            {"id": 2, "field": "style", "before": None, "after": "epigraph"},
            {"id": 2, "field": "style_group", "before": None, "after": "ch-one"},
        ])
        self.assertEqual(self.popo_bytes(), before)

    def test_style_write_keeps_content_unchanged(self):
        original = {block_id: block["content"]
                    for block_id, block in self._blocks().items()}
        result = self.ok("popo_update", {
            "edits": [{"id": 2, "set": {"style": "epigraph",
                                        "style_group": "ch-one"}}],
            "reason": "标注章首提要框",
            "dry_run": False,
        })
        self.assertTrue(result["written"])
        self.assertIsNotNone(result["backup"])
        blocks = self._blocks()
        self.assertEqual(blocks[2]["style"], "epigraph")
        self.assertEqual(blocks[2]["style_group"], "ch-one")
        self.assertEqual({bid: b["content"] for bid, b in blocks.items()},
                         original)
        log = (self.base / "bca_actions.jsonl").read_text(encoding="utf-8")
        self.assertIn("popo_update", log)

    def test_style_normalized_case_insensitively(self):
        self.ok("popo_update", {
            "edits": [{"id": 2, "set": {"style": "  EPIGRAPH  "}}],
            "reason": "大小写/空白规范化",
            "dry_run": False,
        })
        self.assertEqual(self._blocks()[2]["style"], "epigraph")

    def test_unknown_style_rejected_and_no_write(self):
        before = self.popo_bytes()
        result = self.bad("popo_update", {
            "edits": [{"id": 2, "set": {"style": "fancy_frame"}}],
            "reason": "未知风格",
            "dry_run": False,
        })
        self.assertIn("未知 style", result["error"])
        self.assertIn("epigraph", result["error"])
        self.assertEqual(self.popo_bytes(), before)
        self.assertFalse((self.base / "backups").exists())

    def test_style_group_too_long_rejected(self):
        before = self.popo_bytes()
        result = self.bad("popo_update", {
            "edits": [{"id": 2, "set": {"style_group": "x" * 65}}],
            "reason": "组名超长",
            "dry_run": False,
        })
        self.assertIn("64", result["error"])
        self.assertEqual(self.popo_bytes(), before)

    def test_style_group_non_string_rejected(self):
        self.bad("popo_update", {
            "edits": [{"id": 2, "set": {"style_group": 123}}],
            "reason": "类型错误",
        })
        self.bad("popo_update", {
            "edits": [{"id": 2, "set": {"style": 123}}],
            "reason": "类型错误",
        })

    def test_style_clear_with_null_and_empty_string(self):
        self.ok("popo_update", {
            "edits": [{"id": 2, "set": {"style": "epigraph",
                                        "style_group": "ch-one"}}],
            "reason": "先标注",
            "dry_run": False,
        })
        self.assertIn("style", self._blocks()[2])
        result = self.ok("popo_update", {
            "edits": [{"id": 2, "set": {"style": None, "style_group": ""}}],
            "reason": "清除风格注解",
            "dry_run": False,
        })
        self.assertTrue(result["written"])
        blocks = self._blocks()
        self.assertNotIn("style", blocks[2])
        self.assertNotIn("style_group", blocks[2])

    def test_style_with_content_still_requires_evidence(self):
        result = self.bad("popo_update", {
            "edits": [{"id": 2, "set": {"style": "epigraph",
                                        "content": "新内容"}}],
            "reason": "混改内容",
        })
        self.assertIn("改 content 必须给 evidence", result["error"])

    def test_style_unknown_field_whitelist_unchanged(self):
        result = self.bad("popo_update", {
            "edits": [{"id": 2, "set": {"style_name": "epigraph"}}],
            "reason": "未知字段",
        })
        self.assertIn("不允许修改字段", result["error"])


if __name__ == "__main__":
    unittest.main(verbosity=2)

