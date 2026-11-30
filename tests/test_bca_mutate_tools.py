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

    def drop_source_identity(self, ctx, source_id):
        blocks = self.read_popo()
        kept = [block for block in blocks if block.get("source_id") != source_id]
        self.assertLess(len(kept), len(blocks))
        _write_json(self.workdir / "popo_blocks.json", kept)
        ctx.invalidate()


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

    def test_remove_legacy_synthetic_id_archives_only_with_explicit_flag(self):
        synthetic = {"id": 76.5, "type": "title", "content": "空白页合成部标题",
                     "page": 8, "level": 1, "source_id": None, "source_label": None,
                     "bbox": [0, 0, 1, 0.05], "contd": -1, "image": -1}
        blocks = self.read_popo()
        blocks.append(synthetic)
        _write_json(self.workdir / "popo_blocks.json", blocks)
        self.ctx.invalidate()
        params = {"ids": [76.5], "reason": "空白页上的合成节点",
                  "evidence": "原PDF p8全白，源Stage1没有该块",
                  "allow_legacy_synthetic_ids": True, "dry_run": False}
        before = self.popo_bytes()
        preview = self.ok("popo_remove", dict(params, dry_run=True))
        self.assertFalse(preview["written"])
        self.assertEqual(self.popo_bytes(), before)
        result = self.ok("popo_remove", params)
        self.assertTrue(result["written"])
        self.assertNotIn(76.5, [block["id"] for block in self.read_popo()])
        archive = Path(result["archive_path"])
        self.assertTrue(archive.is_file())
        self.assertIn("76.5", archive.read_text(encoding="utf-8"))

    def test_legacy_synthetic_id_rejects_real_source_identity(self):
        synthetic = {"id": 76.5, "type": "title", "content": "真实来源标题",
                     "page": 8, "level": 1, "source_id": "book:76.5",
                     "source_label": "text", "bbox": [0, 0, 1, 0.05],
                     "contd": -1, "image": -1}
        blocks = self.read_popo()
        blocks.append(synthetic)
        _write_json(self.workdir / "popo_blocks.json", blocks)
        self.ctx.invalidate()
        before = self.popo_bytes()
        result = self.bad("popo_remove", {
            "ids": [76.5], "reason": "真实来源不得按旧合成块移除",
            "evidence": "存在source_id/source_label，不能使用旧合成块豁免",
            "allow_legacy_synthetic_ids": True, "dry_run": False})
        self.assertIn("source_id", result["error"])
        self.assertEqual(self.popo_bytes(), before)
        self.assert_no_writes()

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

    def test_insert_rejects_existing_source_identity_without_writes(self):
        before = self.popo_bytes()
        result = self.bad("popo_insert", {
            "items": [{"stage1_idx": 1, "position": {"before_id": 2}}],
            "reason": "重复来源不得再次插回",
            "evidence": "当前Popo已持有baci:1，重复会使归属歧义",
            "dry_run": False,
        })
        self.assertIn("source_id已存在", result["error"])
        self.assertIn("baci:1", result["error"])
        self.assertEqual(self.popo_bytes(), before)
        self.assert_no_writes()

    def test_insert_allows_same_source_after_old_identity_removed(self):
        blocks = [block for block in self.read_popo()
                  if block.get("source_id") != "baci:1"]
        _write_json(self.workdir / "popo_blocks.json", blocks)
        self.ctx.invalidate()
        result = self.ok("popo_insert", {
            "items": [{"stage1_idx": 1, "position": {"before_id": 2}}],
            "reason": "旧块经审查移出后恢复原来源身份",
            "evidence": "当前Popo不再持有baci:1，允许真实来源插回",
            "dry_run": False,
        })
        self.assertTrue(result["written"])
        self.assertEqual(result["inserted"][0]["source_id"], "baci:1")

    def test_insert_rejects_source_suffix_field_without_writes(self):
        before = self.popo_bytes()
        result = self.bad("popo_insert", {
            "items": [{"stage1_idx": 1, "position": {"before_id": 2},
                       "set": {"source_id_suffix": ".restored"}}],
            "reason": "公开插回契约不支持后缀字段",
            "evidence": "不得借内部嵌套后缀机制伪造另一来源身份",
            "dry_run": False,
        })
        self.assertIn("source_id_suffix", result["error"])
        self.assertEqual(self.popo_bytes(), before)
        self.assert_no_writes()

    def test_insert_dry_run_no_write(self):
        self.drop_source_identity(self.ctx, "baci:1")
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
        self.drop_source_identity(ctx, "baci:1")
        result = self.ok("popo_insert", {
            "items": [
                {"stage1_idx": 5, "position": {"before_id": 2}},
                # 第二个：after_id 定位 + 默认字段（Stage1 header -> 默认 type=text）
                {"stage1_idx": 1, "position": {"after_id": 2}},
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
        self.assertEqual(len(blocks), 5)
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
        self.assertEqual(order, [5, 2, 6, 3, 4])

        log = (self.base / "bca_actions.jsonl").read_text(encoding="utf-8")
        self.assertIn("popo_insert", log)

    def test_insert_after_same_anchor_preserves_normalized_order(self):
        ctx = self._rewrite_content_list([
            {"type": "text", "page_idx": 3, "text": "TITLE"},
            {"type": "text", "page_idx": 3, "text": "SUBTITLE"},
            {"type": "text", "page_idx": 3, "text": "AUTHOR"},
            {"type": "footer", "page_idx": 3, "text": "PUBLISHER"},
        ])
        self.ok("popo_insert", {
            "items": [
                {"stage1_idx": 5, "position": {"after_id": 1}},
                {"stage1_idx": 6, "position": {"after_id": 1}},
                {"stage1_idx": 7, "position": {"after_id": 1}},
                {"stage1_idx": 8, "position": {"after_id": 1}},
            ],
            "reason": "按源顺序恢复书名页四块",
            "evidence": "Stage1 idx4/5/6/7依次是书名、副题、作者、出版社",
            "dry_run": False,
        }, ctx)
        blocks = self.read_popo()
        self.assertEqual([block["source_id"] for block in blocks if block["page"] == 4],
                         ["baci:5", "baci:6", "baci:7", "baci:8"])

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
        self.drop_source_identity(self.ctx, "baci:1")
        result = self.ok("popo_insert", {
            "items": [{"stage1_idx": 1, "position": {"before_id": 2},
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
    def _nested_fixture(self):
        visual = [
            {"id": 1, "type": "image", "source_id": "baci:0", "source_label": "image",
             "content": None, "bbox": [0, 0, 1, 1], "page": 1,
             "contd": -1, "level": -1, "image": -1},
            {"id": 2, "type": "text", "source_id": "baci:1", "source_label": "text",
             "content": "后段正文", "bbox": [0, 0, 1, 1], "page": 1,
             "contd": -1, "level": -1, "image": -1},
            {"id": 3, "type": "table", "source_id": "baci:2", "source_label": "table",
             "content": "<table/>", "bbox": [0, 0, 1, 1], "page": 2,
             "contd": -1, "level": -1, "image": -1},
        ]
        _write_json(self.workdir / "popo_blocks.json", visual)
        source = [
            {"type": "image", "page_idx": 0, "bbox": [10, 20, 90, 100],
             "image_footnote": ["东武东间居赀不更睢", "瓦文"]},
            {"type": "text", "page_idx": 0, "bbox": [10, 110, 90, 120], "text": "后段正文"},
            {"type": "table", "page_idx": 1, "bbox": [10, 20, 90, 100],
             "table_body": "<table/>", "table_footnote": ["数据来源"]},
        ]
        _write_json(self.workdir / "paddleocr" / (BOOK + "_content_list.json"), source)
        self.ctx.invalidate()

    def test_nested_insert_preserves_multiple_and_table_parent(self):
        self._nested_fixture()
        params = {
            "items": [
                {"stage1_idx": 0, "position": {"after_id": 1},
                 "set": {"type": "image_footnote", "content": "东武东间居赀不更睢"}},
                {"stage1_idx": 0, "position": {"after_id": 1},
                 "set": {"type": "image_footnote", "content": "瓦文"}},
                {"stage1_idx": 2, "position": {"after_id": 3},
                 "set": {"type": "table_footnote", "content": "数据来源"}},
            ],
            "reason": "按原始嵌套字段恢复注文",
            "evidence": "原始 image_footnote 和 table_footnote 数组",
        }
        preview = self.ok("popo_insert", dict(params, dry_run=True))
        self.assertEqual([item["source_id"] for item in preview["inserted"]],
                         ["baci:0.fn0", "baci:0.fn1", "baci:2.fn0"])
        self.assertEqual([item["image"] for item in preview["inserted"]], [1, 1, 3])
        self.assertFalse(preview["written"])
        result = self.ok("popo_insert", dict(params, dry_run=False))
        self.assertEqual(len(result["inserted"]), 3)
        blocks = self.read_popo()
        self.assertEqual([block["id"] for block in blocks], [1, 4, 5, 2, 3, 6])
        self.assertEqual([block["source_id"] for block in blocks[1:3]],
                         ["baci:0.fn0", "baci:0.fn1"])
        self.assertEqual([block["content"] for block in blocks[1:3]],
                         ["东武东间居赀不更睢", "瓦文"])
        self.assertEqual([block["image"] for block in blocks[1:3]], [1, 1])
        self.assertEqual(blocks[1]["source_label"], "image")
        self.assertEqual(blocks[-1]["type"], "table_footnote")
        self.assertEqual(blocks[-1]["source_id"], "baci:2.fn0")
        self.assertEqual(blocks[-1]["source_label"], "table")
        self.assertEqual(blocks[-1]["image"], 3)

    def test_nested_insert_rejects_wrong_source_content_or_parent(self):
        self._nested_fixture()
        before = self.popo_bytes()
        cases = [
            ({"content": "伪造的注文"}, "唯一匹配"),
            ({"content": "瓦文", "source_label": "image_footnote"}, "source_label"),
            ({"content": "瓦文", "image": 3}, "父块"),
            ({"content": ""}, "非空"),
            ({"content": "数据来源", "type": "table_footnote"}, "source.type"),
            ({"content": "瓦文", "source_id_suffix": ".fn1"}, "不允许字段"),
        ]
        for override, message in cases:
            with self.subTest(override=override):
                result = self.bad("popo_insert", {
                    "items": [{"stage1_idx": 0, "position": {"after_id": 1},
                               "set": dict(override, type=override.get("type", "image_footnote"))}],
                    "reason": "错误来源应被拒绝",
                    "evidence": "原始嵌套字段",
                    "dry_run": False,
                })
                self.assertIn(message, result["error"])
                self.assertEqual(self.popo_bytes(), before)
        visual = self.read_popo()
        visual[0]["source_id"] = "baci:missing"
        _write_json(self.workdir / "popo_blocks.json", visual)
        self.ctx.invalidate()
        result = self.bad("popo_insert", {
            "items": [{"stage1_idx": 0, "position": {"after_id": 1},
                       "set": {"type": "image_footnote", "content": "瓦文"}}],
            "reason": "缺父块应被拒绝", "evidence": "原始嵌套字段", "dry_run": False,
        })
        self.assertIn("父块不存在", result["error"])
        self.assert_no_writes()

    def test_nested_insert_rejects_empty_ambiguous_and_duplicate_fields(self):
        self._nested_fixture()
        before = self.popo_bytes()
        source_path = self.workdir / "paddleocr" / (BOOK + "_content_list.json")
        for field, content, message in [
            (["", "  "], "任何文字", "非空字段"),
            (["瓦文", "瓦文"], "瓦文", "歧义"),
        ]:
            with self.subTest(field=field):
                source = _read_json(source_path)
                source[0]["image_footnote"] = field
                _write_json(source_path, source)
                self.ctx.invalidate()
                result = self.bad("popo_insert", {
                    "items": [{"stage1_idx": 0, "position": {"after_id": 1},
                               "set": {"type": "image_footnote", "content": content}}],
                    "reason": "不可用字段应被拒绝", "evidence": "原始嵌套字段",
                    "dry_run": False,
                })
                self.assertIn(message, result["error"])
                self.assertEqual(self.popo_bytes(), before)
        source = _read_json(source_path)
        source[0]["image_footnote"] = ["东武东间居赀不更睢", "瓦文"]
        _write_json(source_path, source)
        self.ctx.invalidate()
        item = {"stage1_idx": 0, "position": {"after_id": 1},
                "set": {"type": "image_footnote", "content": "瓦文"}}
        result = self.bad("popo_insert", {
            "items": [item, item], "reason": "同字段重复恢复应被拒绝",
            "evidence": "原始嵌套字段", "dry_run": False,
        })
        self.assertIn("fn1", result["error"])
        self.assertIn("重复", result["error"])
        self.assertEqual(self.popo_bytes(), before)
        self.assert_no_writes()

    def test_unrelated_insert_does_not_relink_existing_nested_note(self):
        self._nested_fixture()
        visual = self.read_popo()
        visual.extend([
            {"id": 4, "type": "image", "source_id": "baci:9", "source_label": "image",
             "content": None, "bbox": [0, 0, 1, 1], "page": 1,
             "contd": -1, "level": -1, "image": -1},
            {"id": 5, "type": "image_footnote", "source_id": "baci:9.fn0",
             "source_label": "image", "content": "既有注文", "bbox": [0, 0, 1, 1],
             "page": 1, "contd": -1, "level": -1, "image": -1},
        ])
        _write_json(self.workdir / "popo_blocks.json", visual)
        self.ctx.invalidate()
        self.drop_source_identity(self.ctx, "baci:1")
        visual = self.read_popo()
        result = self.ok("popo_insert", {
            "items": [{"stage1_idx": 1, "position": {"after_id": 1}}],
            "reason": "只插入普通文本", "evidence": "不得改变既有注文归属",
            "dry_run": False,
        })
        self.assertEqual([row["new_id"] for row in result["inserted"]], [6])
        after = self.read_popo()
        self.assertEqual([block for block in after if block["id"] != 6], visual)
        self.assertEqual(next(block for block in after if block["id"] == 5)["image"], -1)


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

    def _translation_fixture(self):
        structure = _structure()
        structure["metadata"]["language"] = "en"
        structure["metadata"]["title_zh"] = "中文书名"
        _write_json(self.workdir / "structure.json", structure)
        _write_json(self.workdir / "translations.json", {"translations": {
            "baci:1": "Chapter One Start",
            "baci:2": "This is the translated chapter body.",
            "baci:3": "phantom header",
            "baci:4": "This is the translated afterword.",
        }})

    def test_render_epub_auto_uses_existing_translation(self):
        self._translation_fixture()
        dry = self.render({"dry_run": True, "export_lang": "auto"})
        self.assertTrue(dry["expected_output"].endswith("_cn.epub"))
        self.assertFalse((self.workdir / "epub").exists())
        ctx = self._render_ctx()
        result = self.ok("render_outputs", {
            "formats": ["epub"], "export_lang": "auto", "dry_run": False}, ctx)
        paths = result["produced"]["epub"]
        self.assertEqual(len(paths), 1)
        path = Path(paths[0])
        self.assertEqual(path.name, TITLE + "_cn.epub")
        with zipfile.ZipFile(str(path)) as zf:
            raw = "".join(zf.read(name).decode("utf-8") for name in zf.namelist()
                          if name.endswith((".xhtml", ".opf")))
        self.assertIn("This is the translated chapter body.", raw)
        self.assertNotIn("这是第一章的正文内容。", raw)
        self.assertIn("中文书名", raw)

    def test_render_epub_both_preserves_original_and_translation(self):
        self._translation_fixture()
        ctx = self._render_ctx()
        result = self.ok("render_outputs", {
            "formats": ["epub"], "export_lang": "both", "dry_run": False}, ctx)
        paths = [Path(path) for path in result["produced"]["epub"]]
        self.assertEqual({path.name for path in paths},
                         {TITLE + ".epub", TITLE + "_cn.epub"})
        texts = {}
        for path in paths:
            with zipfile.ZipFile(str(path)) as zf:
                texts[path.name] = "".join(
                    zf.read(name).decode("utf-8") for name in zf.namelist()
                    if name.endswith(".xhtml"))
        self.assertIn("这是第一章的正文内容。", texts[TITLE + ".epub"])
        self.assertNotIn("This is the translated chapter body.", texts[TITLE + ".epub"])
        self.assertIn("This is the translated chapter body.", texts[TITLE + "_cn.epub"])
        self.assertNotIn("这是第一章的正文内容。", texts[TITLE + "_cn.epub"])

    def test_render_both_all_formats_in_one_call(self):
        self._translation_fixture()
        ctx = self._render_ctx()
        result = self.ok("render_outputs", {
            "formats": ["epub", "md", "tex"], "export_lang": "both",
            "dry_run": False}, ctx)
        self.assertEqual(len(result["produced"]["epub"]), 2)
        self.assertEqual(len(result["produced"]["md"]), 2)
        self.assertEqual(len(result["produced"]["tex"]), 2)
        for fmt in ("md", "tex"):
            original = next(Path(path) for path in result["produced"][fmt]
                            if "_cn" not in Path(path).name)
            translated = next(Path(path) for path in result["produced"][fmt]
                              if "_cn" in Path(path).name)
            original_text = original.read_text(encoding="utf-8") if original.is_file() \
                else "\n".join(path.read_text(encoding="utf-8")
                               for path in original.rglob("*") if path.is_file())
            translated_text = translated.read_text(encoding="utf-8") \
                if translated.is_file() else "\n".join(
                    path.read_text(encoding="utf-8")
                    for path in translated.rglob("*") if path.is_file())
            self.assertIn("这是第一章的正文内容。", original_text)
            self.assertNotIn("This is the translated chapter body.", original_text)
            self.assertIn("This is the translated chapter body.", translated_text)
            self.assertNotIn("这是第一章的正文内容。", translated_text)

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


# ── contd 写通道与删块守卫 ────────────────────────────────────

class ContdGuardWriteTest(BcaToolTestCase):
    """contd 写通道（update/insert 同一校验）与 popo_remove 悬空续写守卫。

    contd 语义：≥0 = 本块续写到该 id；-1 = 无续写。指向不存在/被删块 = 悬空。
    """

    def _contd_blocks(self):
        """fixture 上加两条续写：id1→id2（存活目标）、id2→id4（跨页）。"""
        blocks = _popo_blocks()
        by_id = {block["id"]: block for block in blocks}
        by_id[1]["contd"] = 2
        by_id[2]["contd"] = 4
        _write_json(self.workdir / "popo_blocks.json", blocks)
        return BcaContext(self.workdir, run_dir=self.base)

    def _contd_map(self):
        return {block["id"]: block.get("contd", -1) for block in self.read_popo()}

    def _popo_sha(self):
        return hashlib.sha256(self.popo_bytes()).hexdigest()

    def _snapshot_names(self):
        root = self.backups_dir()
        if not root.exists():
            return []
        return sorted(path.name for path in root.iterdir() if path.is_dir())

    def _archive_files(self):
        archive = self.base / "archive"
        if not archive.exists():
            return []
        return sorted(path.name for path in archive.iterdir())

    def _audit_records(self, tool_name):
        path = self.base / "bca_actions.jsonl"
        if not path.is_file():
            return []
        records = [json.loads(line) for line in
                   path.read_text(encoding="utf-8").splitlines() if line.strip()]
        return [record for record in records if record.get("tool") == tool_name]

    # ── popo_update：contd 字段校验 ──

    def test_update_rejects_invalid_contd_values(self):
        ctx = self._contd_blocks()
        before = self.popo_bytes()
        before_sha = self._popo_sha()
        for value in ("4", 4.5, True, None, -2, -100, 999, [4]):
            with self.subTest(contd=value):
                result = self.bad("popo_update", {
                    "edits": [{"id": 2, "set": {"contd": value}}],
                    "reason": "写续写引用",
                    "dry_run": False,
                }, ctx)
                self.assertIn("contd", result["error"])
        self.assertEqual(self.popo_bytes(), before)
        self.assertEqual(self._popo_sha(), before_sha)
        self.assertFalse(self.backups_dir().exists())

    def test_update_accepts_existing_id_and_minus_one(self):
        ctx = self._contd_blocks()
        result = self.ok("popo_update", {
            "edits": [{"id": 3, "set": {"contd": 4}}],
            "reason": "页尾块续写到下一页首块",
        }, ctx)
        self.assertEqual(result["changes"], [
            {"id": 3, "field": "contd", "before": -1, "after": 4}])
        result = self.ok("popo_update", {
            "edits": [{"id": 2, "set": {"contd": -1}}],
            "reason": "断开续写",
            "dry_run": False,
        }, ctx)
        self.assertTrue(result["written"])
        self.assertEqual(self._contd_map(), {1: 2, 2: -1, 3: -1, 4: -1})

    def test_update_contd_all_or_nothing(self):
        ctx = self._contd_blocks()
        before = self.popo_bytes()
        result = self.bad("popo_update", {
            "edits": [
                {"id": 3, "set": {"contd": 4}},
                {"id": 2, "set": {"contd": 999}},
            ],
            "reason": "一条悬空应全不改",
            "dry_run": False,
        }, ctx)
        self.assertIn("999", result["error"])
        self.assertEqual(self.popo_bytes(), before)
        self.assertFalse(self.backups_dir().exists())

    def test_update_rejects_contd_over_independent_body_paragraph(self):
        ctx = self._contd_blocks()
        before = self.popo_bytes()
        result = self.bad("popo_update", {
            "edits": [{"id": 2, "set": {"contd": 4}}],
            "reason": "试图越过独立正文段",
            "dry_run": False,
        }, ctx)
        self.assertIn("独立正文", result["error"])
        self.assertEqual(self.popo_bytes(), before)
        self.assertFalse(self.backups_dir().exists())

    def test_update_rejects_contd_over_real_section_title(self):
        blocks = _popo_blocks()
        blocks[2].update(type="title", source_label="title", level=2, title_level=2,
                         content="第四节 连续的历史，循环的怪圈")
        _write_json(self.workdir / "popo_blocks.json", blocks)
        before = self.popo_bytes()
        result = self.bad("popo_update", {
            "edits": [{"id": 2, "set": {"contd": 4}}],
            "reason": "试图越过真实章节标题",
            "dry_run": False,
        })
        self.assertIn("独立正文", result["error"])
        self.assertEqual(self.popo_bytes(), before)
        self.assertFalse(self.backups_dir().exists())

    def test_update_contd_ignores_body_like_title(self):
        blocks = _popo_blocks()
        blocks[2].update(type="title", source_label="title", level=-1, title_level=0,
                         content="正文型短句，不是章节标题")
        _write_json(self.workdir / "popo_blocks.json", blocks)
        result = self.ok("popo_update", {
            "edits": [{"id": 2, "set": {"contd": 4}}],
            "reason": "正文型title不是章节边界",
        })
        self.assertEqual(result["changes"][0]["after"], 4)

    def test_update_allows_contd_over_passive_footnote(self):
        blocks = _popo_blocks()
        blocks[2].update(type="page_footnote", source_label="page_footnote",
                         content="① 页底注文。")
        _write_json(self.workdir / "popo_blocks.json", blocks)
        ctx = BcaContext(self.workdir, run_dir=self.base)
        result = self.ok("popo_update", {
            "edits": [{"id": 2, "set": {"contd": 4}}],
            "reason": "只隔页脚注的合法续写",
        }, ctx)
        self.assertEqual(result["changes"][0]["after"], 4)

    # ── popo_insert：contd 字段校验 ──

    def test_insert_rejects_contd_over_independent_body_paragraph(self):
        self.drop_source_identity(self.ctx, "baci:1")
        before = self.popo_bytes()
        result = self.bad("popo_insert", {
            "items": [{"stage1_idx": 1, "position": {"after_id": 2},
                       "set": {"type": "text", "contd": 4}}],
            "reason": "插回时试图越过独立正文段",
            "evidence": "Stage1 idx=1",
            "dry_run": False,
        })
        self.assertIn("独立正文", result["error"])
        self.assertEqual(self.popo_bytes(), before)
        self.assertFalse(self.backups_dir().exists())

    def test_insert_rejects_invalid_contd_values(self):
        ctx = self._contd_blocks()
        self.drop_source_identity(ctx, "baci:1")
        before = self.popo_bytes()
        for value in ("4", 4.5, True, None, -2, 999):
            with self.subTest(contd=value):
                result = self.bad("popo_insert", {
                    "items": [{"stage1_idx": 1, "position": {"append": True},
                               "set": {"contd": value}}],
                    "reason": "插回时写续写引用",
                    "evidence": "Stage1 idx=1",
                    "dry_run": False,
                }, ctx)
                self.assertIn("contd", result["error"])
        self.assertEqual(self.popo_bytes(), before)
        self.assertFalse(self.backups_dir().exists())

    def test_insert_accepts_existing_and_batch_contd(self):
        """contd 可指向既有块，也可指向同批新块（写后存在，不算悬空）。"""
        ctx = self._contd_blocks()
        self.drop_source_identity(ctx, "baci:1")
        result = self.ok("popo_insert", {
            "items": [
                {"stage1_idx": 1, "position": {"append": True},
                 "set": {"contd": 6}},        # 同批新块（后插入的那条）
                {"stage1_idx": 0, "position": {"append": True},
                 "set": {"contd": 4}},        # 既有块
            ],
            "reason": "插回两块并补续写引用",
            "evidence": "Stage1 idx=1/0",
            "dry_run": False,
        }, ctx)
        self.assertTrue(result["written"])
        contd = self._contd_map()
        self.assertEqual(contd[5], 6)
        self.assertEqual(contd[6], 4)
        self.assertIn(4, contd)
        self.assertTrue(all(value == -1 or value in contd
                            for value in contd.values()), msg=contd)

    # ── popo_remove：悬空续写守卫 ──

    def test_remove_dry_run_reports_dangling_contd(self):
        ctx = self._contd_blocks()
        before = self.popo_bytes()
        result = self.ok("popo_remove", {
            "ids": [4],
            "reason": "删前先看会不会断链",
            "evidence": "PDF p3 无此行",
        }, ctx)
        self.assertTrue(result["dry_run"])
        self.assertEqual(result["dangling_contd"], [{
            "id": 2, "page": 2, "contd": 4, "content": "这是第一章的正文内容。",
        }])
        self.assertEqual(self.popo_bytes(), before)
        self.assertEqual(self._archive_files(), [])
        self.assertFalse(self.backups_dir().exists())

    def test_remove_dry_run_without_dangling_is_empty(self):
        result = self.ok("popo_remove", {
            "ids": [3], "reason": "幻影页眉", "evidence": "PDF p2 无此行"})
        self.assertEqual(result["dangling_contd"], [])

    def test_remove_apply_refuses_dangling_without_clear_contd(self):
        ctx = self._contd_blocks()
        before = self.popo_bytes()
        before_sha = self._popo_sha()
        for extra in ({}, {"clear_contd": False}):
            with self.subTest(params=extra):
                result = self.bad("popo_remove", dict({
                    "ids": [4],
                    "reason": "幻影块",
                    "evidence": "PDF p3 无此行",
                    "dry_run": False,
                }, **extra), ctx)
                self.assertIn("clear_contd", result["error"])
                self.assertIn("contd", result["error"])
        # 拒绝发生在归档/快照/写盘之前：三者都不变
        self.assertEqual(self.popo_bytes(), before)
        self.assertEqual(self._popo_sha(), before_sha)
        self.assertEqual(self._archive_files(), [])
        self.assertFalse(self.backups_dir().exists())
        self.assertEqual(self._audit_records("popo_remove"), [])

    def test_remove_apply_without_dangling_keeps_old_behavior(self):
        """没有悬空时不需要授权：照旧一次归档+一次快照+一次写。"""
        ctx = self._contd_blocks()
        result = self.ok("popo_remove", {
            "ids": [3],
            "reason": "幻影页眉",
            "evidence": "PDF p2 无此行",
            "dry_run": False,
        }, ctx)
        self.assertTrue(result["written"])
        self.assertEqual(result["dangling_contd"], [])
        self.assertEqual(result["cleared_contd"], [])
        self.assertEqual(len(self._snapshot_names()), 1)
        self.assertEqual(len(self._archive_files()), 1)
        self.assertEqual(self._contd_map(), {1: 2, 2: 4, 4: -1})

    def test_remove_clear_contd_clears_only_links_to_removed(self):
        ctx = self._contd_blocks()
        before = self._contd_map()
        result = self.ok("popo_remove", {
            "ids": [4],
            "reason": "幻影块",
            "evidence": "PDF p3 无此行",
            "clear_contd": True,
            "dry_run": False,
        }, ctx)
        self.assertTrue(result["written"])
        self.assertEqual(result["dangling_contd"], [{
            "id": 2, "page": 2, "contd": 4, "content": "这是第一章的正文内容。",
        }])
        self.assertEqual(result["cleared_contd"], [
            {"id": 2, "field": "contd", "before": 4, "after": -1}])
        after = self._contd_map()
        self.assertNotIn(4, after)
        self.assertEqual(after, {1: 2, 2: -1, 3: -1})
        # 绝不自动重连下一块：指向存活块的 contd 原样保留，指向被删块的置 -1
        self.assertEqual(after[1], before[1])
        self.assertEqual(after[3], before[3])
        self.assertEqual(after[2], -1)

    def test_remove_chain_does_not_count_removed_blocks_own_contd(self):
        """同批一起删的块的 contd 不算悬空（两条都删，引用自然消失）。"""
        ctx = self._contd_blocks()
        result = self.ok("popo_remove", {
            "ids": [2, 4],
            "reason": "整条续写链一起删",
            "evidence": "PDF p2/p3 均为幻影",
        }, ctx)
        self.assertEqual(result["dangling_contd"], [{
            "id": 1, "page": 2, "contd": 2, "content": "第一章 开始",
        }])
        result = self.ok("popo_remove", {
            "ids": [2, 4],
            "reason": "整条续写链一起删",
            "evidence": "PDF p2/p3 均为幻影",
            "clear_contd": True,
            "dry_run": False,
        }, ctx)
        self.assertTrue(result["written"])
        self.assertEqual(result["cleared_contd"], [
            {"id": 1, "field": "contd", "before": 2, "after": -1}])
        self.assertEqual(self._contd_map(), {1: -1, 3: -1})

    def test_remove_clear_contd_is_single_snapshot_archive_audit(self):
        ctx = self._contd_blocks()
        result = self.ok("popo_remove", {
            "ids": [4],
            "reason": "幻影块",
            "evidence": "PDF p3 无此行",
            "clear_contd": True,
            "dry_run": False,
        }, ctx)
        # 一次快照：删块与清引用是同一次原子写的产物
        snapshots = self._snapshot_names()
        self.assertEqual(snapshots, [result["backup"]])
        snap_popo = _read_json(
            self.backups_dir() / result["backup"] / "popo_blocks.json")
        self.assertEqual(
            {block["id"]: block.get("contd", -1) for block in snap_popo},
            {1: 2, 2: 4, 3: -1, 4: -1})
        # 一次归档：只含被删块（未清引用前的原样内容）
        archives = self._archive_files()
        self.assertEqual(len(archives), 1)
        records = [json.loads(line) for line in
                   (self.base / "archive" / archives[0])
                   .read_text(encoding="utf-8").splitlines() if line.strip()]
        self.assertEqual([record["block"]["id"] for record in records], [4])
        # 一次审计：同一条记录里既有删除也有清除
        audit = self._audit_records("popo_remove")
        self.assertEqual(len(audit), 1)
        self.assertTrue(audit[0]["params"]["clear_contd"])
        self.assertEqual(audit[0]["params"]["cleared_contd"],
                         [{"id": 2, "field": "contd", "before": 4, "after": -1}])
        self.assertEqual(audit[0]["params"]["ids"], [4])

    # ── popo_insert：合法 contd 目标集必须来自"实际插入的块表"（I1）──

    def test_insert_contd_target_must_exist_in_final_table(self):
        """I1：合法目标集 = 实际写入块表的 id，不是 items 条数推算出来的 id 空间。

        模拟一条"通过校验却最终没插入"的路径（静默跳过）：指向该条目的 contd
        必须拒绝 —— 否则块表里会留下永远不存在的引用。修复前实现按
        `range(len(items))` 白名单，会把这条幽灵 id 当成合法目标写进去。
        """
        import bca.mutate_tools as mutate_tools
        ctx = self._contd_blocks()
        self.drop_source_identity(ctx, "baci:1")
        before = self.popo_bytes()
        real_build = mutate_tools._insert_build_blocks

        def silent_skip_last(blocks, normalized, book):
            work, inserted = real_build(blocks, normalized, book)
            return work[:-1], inserted[:-1]      # 最后一条静默消失

        with mock.patch("bca.mutate_tools._insert_build_blocks",
                        side_effect=silent_skip_last):
            result = self.bad("popo_insert", {
                "items": [
                    {"stage1_idx": 1, "position": {"append": True},
                     "set": {"contd": 6}},       # 6 属于将被静默跳过的那条
                    {"stage1_idx": 0, "position": {"append": True}},
                ],
                "reason": "指向被静默跳过的新块",
                "evidence": "Stage1 idx=1/0",
                "dry_run": False,
            }, ctx)
        self.assertIn("contd", result["error"])
        self.assertIn("6", result["error"])
        self.assertEqual(self.popo_bytes(), before)
        self.assertFalse(self.backups_dir().exists())

    def test_insert_contd_rejects_id_beyond_batch(self):
        """边界用例：批次外的 id 从来不是合法目标（首版实现与修复版都拒绝）。

        注：相对任务前实现为红（当时 popo_insert 完全不校验 contd）。
        """
        ctx = self._contd_blocks()
        self.drop_source_identity(ctx, "baci:1")
        before = self.popo_bytes()
        result = self.bad("popo_insert", {
            "items": [{"stage1_idx": 1, "position": {"append": True},
                       "set": {"contd": 7}}],   # 本批只会有 id=5
            "reason": "批次外 id",
            "evidence": "Stage1 idx=1",
            "dry_run": False,
        }, ctx)
        self.assertIn("7", result["error"])
        self.assertEqual(self.popo_bytes(), before)
        self.assertFalse(self.backups_dir().exists())

    # ── popo_remove：clear_contd 参数类型与 dry_run 预览 ──

    def test_remove_rejects_non_bool_clear_contd(self):
        ctx = self._contd_blocks()
        before = self.popo_bytes()
        before_sha = self._popo_sha()
        for value in ("true", "false", 1, 0, None, [True]):
            with self.subTest(clear_contd=value):
                result = self.bad("popo_remove", {
                    "ids": [4],
                    "reason": "类型错误",
                    "evidence": "PDF p3 无此行",
                    "clear_contd": value,
                    "dry_run": False,
                }, ctx)
                self.assertIn("clear_contd", result["error"])
                self.assertIn("bool", result["error"])   # 必须是类型错误，不是未知参数
        self.assertEqual(self.popo_bytes(), before)
        self.assertEqual(self._popo_sha(), before_sha)
        self.assertEqual(self._archive_files(), [])
        self.assertFalse(self.backups_dir().exists())
        self.assertEqual(self._audit_records("popo_remove"), [])

    def test_remove_dry_run_clear_contd_preview_has_no_side_effects(self):
        """dry_run=true + clear_contd=true：只预览，cleared_contd 恒空、零副作用。"""
        ctx = self._contd_blocks()
        before = self.popo_bytes()
        before_sha = self._popo_sha()
        result = self.ok("popo_remove", {
            "ids": [4],
            "reason": "预演授权后的清引用",
            "evidence": "PDF p3 无此行",
            "clear_contd": True,
        }, ctx)
        self.assertTrue(result["dry_run"])
        self.assertFalse(result["written"])
        self.assertTrue(result["clear_contd"])
        self.assertEqual(result["cleared_contd"], [])
        self.assertEqual(result["dangling_contd"], [{
            "id": 2, "page": 2, "contd": 4, "content": "这是第一章的正文内容。",
        }])
        self.assertIsNone(result["archive_path"])
        self.assertIsNone(result["backup"])
        self.assertEqual(self.popo_bytes(), before)
        self.assertEqual(self._popo_sha(), before_sha)
        self.assertEqual(self._archive_files(), [])
        self.assertFalse(self.backups_dir().exists())
        self.assertEqual(self._audit_records("popo_remove"), [])

    # ── M1 现状登记：自指/环不在本任务校验范围 ──

    def test_contd_self_reference_is_not_validated_here(self):
        """M1：本任务只校验"目标块存在"，**不**校验自指/环（无证据不加语义守卫）。

        自指（contd = 自身 id）与 A→B→A 环都能通过 `_checked_contd`。这类语义
        问题留给只读巡检（Task 3 的 contd_chain）与页图复核，不在写通道猜。
        本用例只固定现状，避免读者误以为"id 存在 ⇒ 引用语义合法"。
        """
        ctx = self._contd_blocks()
        result = self.ok("popo_update", {
            "edits": [{"id": 2, "set": {"contd": 2}}],
            "reason": "登记：自指不被写通道拦截",
        }, ctx)
        self.assertEqual(result["changes"], [
            {"id": 2, "field": "contd", "before": 4, "after": 2}])
        self.assertEqual(self._contd_map(), {1: 2, 2: 4, 3: -1, 4: -1})

    # ── popo_insert_text 不接受 contd（新块恒 -1）──

    def test_insert_text_still_rejects_contd_field(self):
        ctx = self._contd_blocks()
        result = self.bad("popo_insert_text", {
            "items": [{"page": 2, "content": "合成区切标题", "contd": 4}],
            "evidence": "页图 p2 有该标题",
        }, ctx)
        self.assertIn("未知字段", result["error"])


if __name__ == "__main__":
    pass



class ExplicitNotesIdentityTest(BcaToolTestCase):
    def _use_notes(self):
        structure = self.read_structure()
        structure["back_matter"] = [{
            "type": "notes", "label": "NOTES",
            "page_start": 3, "page_end": 4, "keep": True,
        }]
        _write_json(self.workdir / "structure.json", structure)

        def block(block_id, block_type, content, page, source_id=None):
            return {
                "id": block_id, "type": block_type, "content": content,
                "page": page, "level": -1, "title_level": None,
                "source_label": "text", "source_id": source_id or f"{BOOK}:{block_id}",
                "bbox": [0, 0, 1, 1], "contd": -1, "image": -1,
            }

        _write_json(self.workdir / "popo_blocks.json", [
            block(10, "page_footnote", "16. The sixteenth note.", 3),
            block(11, "page_footnote", "17. The seventeenth note.", 4),
            block(12, "text", "continuation without a note number", 4),
            block(13, "page_footnote", "17. The seventeenth note.", 4,
                  source_id=f"{BOOK}:11"),
        ])
        self.ctx.invalidate()

    def test_numbered_note_cannot_be_retyped_for_display_order(self):
        self._use_notes()
        before = self.popo_bytes()
        result = self.bad("popo_update", {
            "edits": [{"id": 11, "set": {"type": "text"}}],
            "reason": "把注17改成正文以调整显示顺序",
            "dry_run": False,
        })
        self.assertIn("编号注文", result["error"])
        self.assertEqual(self.popo_bytes(), before)
        self.assert_no_writes()

    def test_numbered_note_cannot_be_folded_into_another_block(self):
        self._use_notes()
        before = self.popo_bytes()
        result = self.bad("popo_update", {
            "edits": [{"id": 10, "set": {
                "content": "16. The sixteenth note. 17. The seventeenth note.",
            }}],
            "reason": "把注17完整并入注16",
            "evidence": "PDF notes pages",
            "dry_run": False,
        })
        self.assertIn("独立", result["error"])
        self.assertEqual(self.popo_bytes(), before)
        self.assert_no_writes()

    def test_unique_numbered_note_cannot_be_removed(self):
        self._use_notes()
        _write_json(self.workdir / "popo_blocks.json", [
            block for block in self.read_popo() if block["id"] != 13
        ])
        self.ctx.invalidate()
        before = self.popo_bytes()
        result = self.bad("popo_remove", {
            "ids": [11], "reason": "注17已并入注16，删除独立块",
            "evidence": "合并后的注16保留原文",
        })
        self.assertIn("独立", result["error"])
        self.assertEqual(self.popo_bytes(), before)
        self.assertFalse((self.base / "archive").exists())
        self.assert_no_writes()

    def test_numbered_note_is_protected_before_notes_structure_is_rebuilt(self):
        self._use_notes()
        structure = self.read_structure()
        structure["back_matter"] = [{
            "type": "afterword", "label": "后记",
            "page_start": 3, "page_end": 4, "keep": True,
        }]
        _write_json(self.workdir / "structure.json", structure)
        self.ctx.invalidate()
        before = self.popo_bytes()
        result = self.bad("popo_update", {
            "edits": [{"id": 11, "set": {"type": "text"}}],
            "reason": "notes结构尚未重建时尝试改型",
            "dry_run": False,
        })
        self.assertIn("编号注文", result["error"])
        self.assertEqual(self.popo_bytes(), before)
        self.assert_no_writes()

    def test_unnumbered_continuation_can_still_be_merged(self):
        self._use_notes()
        before = self.popo_bytes()
        result = self.ok("popo_update", {
            "edits": [{"id": 10, "set": {
                "content": "16. The sixteenth note. continuation without a note number",
            }}],
            "reason": "合并无号续段",
            "evidence": "PDF notes pages",
        })
        self.assertTrue(result["dry_run"])
        self.assertEqual(self.popo_bytes(), before)

    def test_exact_same_source_duplicate_can_be_removed(self):
        self._use_notes()
        result = self.ok("popo_remove", {
            "ids": [13], "reason": "移除同源同文的重复注文",
            "evidence": "id11保留相同source_id和全文",
            "dry_run": False,
        })
        self.assertTrue(result["written"])
        remaining = {block["id"]: block for block in self.read_popo()}
        self.assertNotIn(13, remaining)
        self.assertEqual(remaining[11]["content"], "17. The seventeenth note.")

    def test_non_notes_back_matter_keeps_existing_retype_behavior(self):
        before = self.popo_bytes()
        result = self.ok("popo_update", {
            "edits": [{"id": 2, "set": {"type": "page_footnote"}}],
            "reason": "普通后页块角色修正",
        })
        self.assertTrue(result["dry_run"])
        self.assertEqual(self.popo_bytes(), before)


if __name__ == "__main__":
    unittest.main(verbosity=2)
