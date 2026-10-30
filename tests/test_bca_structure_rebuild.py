# -*- coding: utf-8 -*-
"""BCA structure_rebuild 单测（tests/test_bca_structure_rebuild.py）。

覆盖：tree 确定性重建（复用管线 popo.build_tree）、只替换 tree 其它键保留、
title_level→level→toc 层级证据、降级/失败方向（无 title / 全部无层级 /
绝大多数无层级 / 块表数据异常）、dry_run 默认不写盘、真写前自动快照 +
审计日志、幂等（第二次 0 变化不写盘）、快照可回滚、返回契约字段齐全。

真实样本（_regress/agent-runs/bca-prod-001/izuno，本地才有）只读：复制到
tempdir 后再跑，断言原样本字节不变、且不写回样本目录。

运行：$env:PYTHONIOENCODING='utf-8'; .venv/Scripts/python.exe tests/test_bca_structure_rebuild.py
"""

import hashlib
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

import bca.structure_tools  # noqa: F401,E402  —— import 触发 @tool 注册
import bca.safety_tools  # noqa: F401,E402  —— snapshot(action=rollback)
from bca.context import BcaContext  # noqa: E402
from bca.registry import call_tool  # noqa: E402

BOOK = "rebuildbook"
REAL_SAMPLE = REPO_ROOT / "_regress" / "agent-runs" / "bca-prod-001" / "izuno"


# ── 合成小书 fixture ───────────────────────────────────────────

def _stale_tree():
    """旧化的 tree（审计 H3 场景：块表改过后 tree 没重建）。"""
    return {
        "type": "root", "title": "", "metadata": "", "content": "", "level": 0,
        "location": [], "block_ids": [],
        "children": [{
            "type": "text", "title": "旧章节（已被改掉）", "metadata": "",
            "content": "", "level": 1,
            "location": [{"bbox": [0.1, 0.1, 0.9, 0.2], "page": 1}],
            "block_ids": [1],
            "children": [],
        }],
    }


def _structure():
    return {
        "engine": "popo",
        "metadata": {"title": "重建测试书", "language": "zh",
                     "authors": ["测试作者"], "translator": None},
        "toc_entries": [
            # 与 block id=3 同文；block 自身无有效层级 -> use_toc 时按 level=2 兜底
            {"text": "第二章 用 toc 兜底", "level": 2, "page": 3},
            {"text": "第一章", "level": 1, "page": 1},
        ],
        "toc_source": None,
        "front_matter": [
            {"type": "cover", "label": "封面",
             "page_start": 1, "page_end": 1, "keep": False},
        ],
        "back_matter": [
            {"type": "afterword", "label": "后记",
             "page_start": 4, "page_end": 4, "keep": True},
        ],
        "noise_ranges": [],
        "popo_blocks_file": "popo_blocks.json",
        "tree": _stale_tree(),
    }


def _block(block_id, btype, content, page, level=0, title_level=None):
    """一块合成 popo 块（字段与管线真实块一致）。"""
    item = {
        "id": block_id,
        "type": btype,
        "content": content,
        "bbox": [0.1, 0.1, 0.9, 0.2],
        "source_label": "title" if btype == "title" else "text",
        "source_id": "{}:{}".format(BOOK, block_id),
        "page": page,
        "contd": -1,
        "level": level if level else -1,
        "image": -1,
    }
    if btype == "title":
        if title_level is None:
            title_level = level if level > 0 else 0
        item["title_level"] = title_level
    return item


def _popo_blocks():
    return [
        _block(1, "title", "第一章", 1, level=1),
        _block(2, "text", "第一章正文。", 1),
        # 无有效层级（title_level=0、level=-1）——use_toc 时由 toc 条目兜底，
        # use_toc=false 时按管线语义降级为正文
        _block(3, "title", "第二章 用 toc 兜底", 3, level=-1, title_level=0),
        _block(4, "text", "第二章正文。", 3),
        _block(5, "title", "第三章", 4, level=1),
        _block(6, "image", "", 4),
    ]


def _write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _sha256_bytes(raw):
    return hashlib.sha256(raw).hexdigest()


def _flatten_tree(tree):
    """tree -> DFS 行（depth/type/title/level/block_ids/parent_title/children）。"""
    rows = []

    def walk(node, depth, parent_title):
        children = node.get("children") if isinstance(node, dict) else None
        rows.append({
            "depth": depth,
            "type": node.get("type"),
            "title": node.get("title"),
            "level": node.get("level"),
            "block_ids": node.get("block_ids"),
            "parent_title": parent_title,
            "children": len(children) if isinstance(children, list) else 0,
        })
        for child in children or []:
            if isinstance(child, dict):
                walk(child, depth + 1, node.get("title"))

    if isinstance(tree, dict):
        walk(tree, 0, None)
    return rows


def _text_titles(rows):
    """真实章节标题节点（排除 root / Default Title / 图表等非 text 组件）。"""
    return [row for row in rows
            if row["type"] == "text"
            and row["title"] not in ("", "Default Title", None)]


class StructureRebuildTest(unittest.TestCase):
    """公共 fixture：临时目录里的合成小书 + 旧化 tree。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="bca-rebuild-")
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name)
        self.workdir = self.base / BOOK
        self.workdir.mkdir(parents=True)
        _write_json(self.workdir / "structure.json", _structure())
        _write_json(self.workdir / "popo_blocks.json", _popo_blocks())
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

    def new_ctx(self):
        return BcaContext(self.workdir, run_dir=self.base)

    def structure_bytes(self):
        return (self.workdir / "structure.json").read_bytes()

    def popo_bytes(self):
        return (self.workdir / "popo_blocks.json").read_bytes()

    def read_structure(self):
        return _read_json(self.workdir / "structure.json")

    def backups_dir(self):
        return self.base / "backups"

    def backup_dirs(self):
        if not self.backups_dir().is_dir():
            return []
        return sorted(path for path in self.backups_dir().iterdir() if path.is_dir())

    def write_popo(self, blocks):
        _write_json(self.workdir / "popo_blocks.json", blocks)

    def assert_no_writes(self):
        self.assertFalse(self.backups_dir().exists(), "不应产生快照")

    def audit_lines(self):
        path = self.base / "bca_actions.jsonl"
        if not path.is_file():
            return []
        return [json.loads(line)
                for line in path.read_text(encoding="utf-8").splitlines() if line]

    # ── 层级证据主源选择（B1 hybrid 书实证）──

    def test_prefers_level_when_title_level_flat(self):
        """title_level 被 Stage1 压平（全 1）而 popo level 有层级 → 以 level 为主源。"""
        self.write_popo([
            _block(1, "title", "第一章", 1, level=1, title_level=1),
            _block(2, "title", "第一节", 1, level=2, title_level=1),
            _block(3, "title", "小目", 2, level=3, title_level=1),
            _block(4, "text", "正文。", 2),
        ])
        result = self.ok("structure_rebuild", {})
        counts = result["source_counts"]
        self.assertEqual(counts["primary_source"], "level")
        self.assertEqual(counts["title_level_distinct"], 1)
        self.assertEqual(counts["level_distinct"], 3)
        self.assertEqual(counts["from_level"], 3)
        # 层级 1→2→3 链式嵌套：preview 中 depth 递进
        title_rows = [row for row in result["preview"]
                      if row.get("type") == "text" and row.get("title")]
        depths = {row["title"]: row["depth"] for row in title_rows}
        self.assertEqual(depths.get("第一章"), 1)
        self.assertEqual(depths.get("第一节"), 2)
        self.assertEqual(depths.get("小目"), 3)

    def test_keeps_title_level_when_equally_informative(self):
        """两源信息量相同（如 izuno title_level 1/2 vs level 1/2）→ 保持 title_level 优先。"""
        self.write_popo([
            _block(1, "title", "第一章", 1, level=1, title_level=1),
            _block(2, "title", "第一节", 2, level=2, title_level=2),
            _block(3, "text", "正文。", 2),
        ])
        result = self.ok("structure_rebuild", {})
        counts = result["source_counts"]
        self.assertEqual(counts["primary_source"], "title_level")
        self.assertEqual(counts["from_title_level"], 2)
        self.assertEqual(counts["title_level_distinct"], 2)
        self.assertEqual(counts["level_distinct"], 2)

    # ── dry_run 契约 ──

    def test_dry_run_is_default_and_does_not_write(self):
        before_structure = self.structure_bytes()
        before_popo = self.popo_bytes()
        result = self.ok("structure_rebuild", {})

        self.assertTrue(result["dry_run"])
        self.assertFalse(result["written"])
        self.assertIsNone(result["backup"])
        self.assertTrue(result["changed"])
        self.assertEqual(set(result["changes"]), {
            "added", "removed", "moved", "retitled", "unchanged",
            "total_nodes"})
        self.assertGreater(result["changes"]["total_nodes"], 0)
        # 返回契约字段齐全
        for key in ("dry_run", "written", "changes", "changed", "preview",
                    "preview_truncated", "source_counts", "backup", "notes"):
            self.assertIn(key, result)
        for key in ("titles", "valid_levels", "from_title_level", "from_level",
                    "from_toc", "demoted", "matched", "toc_entries"):
            self.assertIn(key, result["source_counts"])
        self.assertEqual(result["source_counts"]["titles"], 3)
        self.assertEqual(result["source_counts"]["toc_entries"], 2)
        # 预览是扁平 DFS：root 在最前
        self.assertEqual(result["preview"][0]["type"], "root")
        self.assertEqual(result["preview"][0]["depth"], 0)
        self.assertFalse(result["preview_truncated"])
        # 干跑绝不写盘、不拍快照
        self.assertEqual(self.structure_bytes(), before_structure)
        self.assertEqual(self.popo_bytes(), before_popo)
        self.assert_no_writes()
        self.assertEqual(self.audit_lines(), [])

    def test_use_toc_rescues_missing_level_and_matched_count(self):
        with_toc = self.ok("structure_rebuild", {"use_toc": True})
        counts = with_toc["source_counts"]
        self.assertEqual(counts["valid_levels"], 3)
        self.assertEqual(counts["from_toc"], 1)
        # 两个 toc 条目文本都与同文 title 块对上（第一章 / 第二章…），但只有
        # 缺层级的那个真正用到 toc 兜底
        self.assertEqual(counts["matched"], 2)
        self.assertEqual(counts["demoted"], 0)
        titles = {row["title"]: row for row in _text_titles(with_toc["preview"])}
        self.assertEqual(titles["第二章 用 toc 兜底"]["level"], 2)
        # toc 层级兜底写进 notes（可审计）
        self.assertTrue(any("toc" in note and "兜底" in note for note in with_toc["notes"]),
                        msg=with_toc["notes"])

        without_toc = self.ok("structure_rebuild", {"use_toc": False})
        counts = without_toc["source_counts"]
        self.assertEqual(counts["valid_levels"], 2)
        self.assertEqual(counts["from_toc"], 0)
        self.assertEqual(counts["matched"], 0)
        self.assertEqual(counts["demoted"], 1)
        # 无有效层级的 title 按管线语义降级为正文（不出现为标题节点）
        self.assertNotIn("第二章 用 toc 兜底",
                         [row["title"] for row in _text_titles(without_toc["preview"])])
        self.assertTrue(any("降级为正文" in note for note in without_toc["notes"]),
                        msg=without_toc["notes"])

    # ── 真写 ──

    def test_write_rebuilds_tree_and_preserves_other_keys(self):
        original = self.read_structure()
        original_popo = self.popo_bytes()
        result = self.ok("structure_rebuild", {"dry_run": False})

        self.assertFalse(result["dry_run"])
        self.assertTrue(result["written"])
        self.assertIsNotNone(result["backup"])
        snapshot_dir = self.backups_dir() / result["backup"]
        self.assertTrue((snapshot_dir / "manifest.json").is_file())
        manifest = _read_json(snapshot_dir / "manifest.json")
        self.assertEqual([entry["name"] for entry in manifest["files"]],
                         ["structure.json"])

        saved = self.read_structure()
        # 只替换 tree：其它键逐键原样保留
        for key in original:
            if key == "tree":
                continue
            self.assertEqual(saved[key], original[key],
                             msg="键 {} 不应被改动".format(key))
        main = {key: value for key, value in original.items() if key != "tree"}
        self.assertEqual({key: value for key, value in saved.items() if key != "tree"},
                         main)
        # popo_blocks 只读（本工具只改 structure.json）
        self.assertEqual(self.popo_bytes(), original_popo)

        rows = _flatten_tree(saved["tree"])
        self.assertEqual(rows[0]["type"], "root")
        by_title = {row["title"]: row for row in _text_titles(rows)}
        self.assertEqual(by_title["第一章"]["level"], 1)
        self.assertEqual(by_title["第一章"]["parent_title"], "")
        self.assertEqual(by_title["第一章"]["block_ids"], [1, 2])
        self.assertEqual(by_title["第二章 用 toc 兜底"]["level"], 2)
        self.assertEqual(by_title["第二章 用 toc 兜底"]["parent_title"], "第一章")
        self.assertEqual(by_title["第三章"]["level"], 1)
        self.assertEqual(by_title["第三章"]["parent_title"], "")
        # 图片组件挂到最近的前一个标题下（与管线一致）
        images = [row for row in rows if row["type"] == "image"]
        self.assertEqual(len(images), 1)
        self.assertEqual(images[0]["block_ids"], [6])
        self.assertEqual(images[0]["parent_title"], "第三章")
        # 旧化标题被清掉（H3 的修复证据）
        self.assertNotIn("旧章节（已被改掉）", [row["title"] for row in rows])

        # 审计日志
        records = self.audit_lines()
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["tool"], "structure_rebuild")
        self.assertEqual(records[0]["extra"]["snapshot"], result["backup"])

    def test_backup_can_rollback_to_original(self):
        original_bytes = self.structure_bytes()
        result = self.ok("structure_rebuild", {"dry_run": False})
        self.assertNotEqual(self.structure_bytes(), original_bytes)
        rollback = self.ok("snapshot", {
            "action": "rollback", "snapshot": result["backup"],
            "dry_run": False,
        })
        self.assertEqual(rollback["restored"], ["structure.json"])
        self.assertEqual(self.structure_bytes(), original_bytes)

    def test_second_write_is_idempotent_noop(self):
        first = self.ok("structure_rebuild", {"dry_run": False})
        self.assertTrue(first["written"])
        after_first = self.structure_bytes()
        after_first_sha = _sha256_bytes(after_first)
        backups_after_first = self.backup_dirs()

        second = self.ok("structure_rebuild", {"dry_run": False})
        self.assertFalse(second["written"])
        self.assertIsNone(second["backup"])
        self.assertFalse(second["changed"])
        self.assertEqual(second["changes"]["added"], 0)
        self.assertEqual(second["changes"]["removed"], 0)
        self.assertEqual(second["changes"]["moved"], 0)
        self.assertEqual(second["changes"]["retitled"], 0)
        self.assertEqual(second["changes"]["unchanged"],
                         second["changes"]["total_nodes"])
        self.assertEqual(_sha256_bytes(self.structure_bytes()), after_first_sha)
        self.assertEqual(self.backup_dirs(), backups_after_first)
        self.assertTrue(any("0 变化" in note for note in second["notes"]))
        # 审计日志只有第一条真写记录
        self.assertEqual(len(self.audit_lines()), 1)

    # ── 失败方向：不动作 ──

    def test_rejects_book_without_titles(self):
        before = self.structure_bytes()
        self.write_popo([
            _block(1, "text", "只有正文。", 1),
            _block(2, "text", "还是正文。", 2),
        ])
        result = self.bad("structure_rebuild", {}, ctx=self.new_ctx())
        self.assertIn("title", result["error"])
        self.assertEqual(self.structure_bytes(), before)
        self.assert_no_writes()

    def test_rejects_all_titles_without_valid_level(self):
        before = self.structure_bytes()
        self.write_popo([
            _block(1, "title", "甲", 1, level=-1, title_level=0),
            _block(2, "title", "乙", 2, level=-1, title_level=7),
        ])
        result = self.bad("structure_rebuild", {}, ctx=self.new_ctx())
        self.assertIn("有效层级", result["error"])
        self.assertEqual(self.structure_bytes(), before)
        self.assert_no_writes()

    def test_rejects_vast_majority_invalid_titles(self):
        before = self.structure_bytes()
        # 3 个 title 只有 1 个有有效层级（1/3 <= 阈值）-> 拒绝建树
        self.write_popo([
            _block(1, "title", "甲", 1, level=1),
            _block(2, "title", "乙", 2, level=-1, title_level=0),
            _block(3, "title", "丙", 3, level=-1, title_level=0),
            _block(4, "text", "正文。", 3),
        ])
        result = self.bad("structure_rebuild", {}, ctx=self.new_ctx())
        self.assertIn("绝大多数", result["error"])
        self.assertEqual(self.structure_bytes(), before)
        self.assert_no_writes()

    def test_minority_invalid_titles_are_demoted_with_note(self):
        self.write_popo([
            _block(1, "title", "甲", 1, level=1),
            _block(2, "title", "乙", 2, level=1),
            _block(3, "title", "丙（无层级）", 2, level=-1, title_level=0),
            _block(4, "text", "正文。", 2),
        ])
        result = self.ok("structure_rebuild", {}, ctx=self.new_ctx())
        self.assertEqual(result["source_counts"]["demoted"], 1)
        self.assertTrue(any("降级为正文" in note for note in result["notes"]),
                        msg=result["notes"])
        self.assertNotIn("丙（无层级）",
                         [row["title"] for row in _text_titles(result["preview"])])

    def test_rejects_anomalous_block_data(self):
        before = self.structure_bytes()
        cases = [
            # 重复 id
            [_block(1, "title", "甲", 1), dict(_block(1, "title", "乙", 2))],
            # page 非整数
            [{"id": 1, "type": "title", "content": "甲", "page": "1",
              "bbox": [0, 0, 1, 1], "contd": -1, "image": -1, "level": 1}],
            # title 无内容
            [_block(1, "title", "", 1)],
            # id 非整数
            [{"id": "x", "type": "title", "content": "甲", "page": 1}],
        ]
        for index, blocks in enumerate(cases):
            with self.subTest(case=index):
                self.write_popo(blocks)
                result = self.bad("structure_rebuild", {}, ctx=self.new_ctx())
                self.assertTrue(result["error"])
                self.assertEqual(self.structure_bytes(), before)
                self.assert_no_writes()

    def test_rejects_bad_params(self):
        before = self.structure_bytes()
        self.bad("structure_rebuild", {"dry_run": "yes"})
        self.bad("structure_rebuild", {"use_toc": 1})
        result = self.bad("structure_rebuild", {"bogus": True})
        self.assertIn("未知参数", result["error"])
        self.assertEqual(self.structure_bytes(), before)
        self.assert_no_writes()


# ── 真实样本（只读）：复制到 tempdir 再跑 ───────────────────────

@unittest.skipUnless(
    (REAL_SAMPLE / "structure.json").is_file()
    and (REAL_SAMPLE / "popo_blocks.json").is_file(),
    "真实样本 _regress/agent-runs/bca-prod-001/izuno 不存在（本地暂存目录）")
class RealSampleReadOnlyTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="bca-rebuild-real-")
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name)
        self.workdir = self.base / "izuno"
        self.workdir.mkdir(parents=True)
        for name in ("structure.json", "popo_blocks.json"):
            shutil.copy2(str(REAL_SAMPLE / name), str(self.workdir / name))
        self.sample_sha = {
            name: _sha256_bytes((REAL_SAMPLE / name).read_bytes())
            for name in ("structure.json", "popo_blocks.json")
        }
        self.ctx = BcaContext(self.workdir, run_dir=self.base)

    def _call(self, params):
        result = call_tool("structure_rebuild", params, self.ctx)
        self.assertTrue(result.get("ok"), msg="工具失败: {}".format(result))
        return result

    def test_dry_run_then_write_on_copy_keeps_sample_readonly(self):
        dry = self._call({})
        self.assertTrue(dry["dry_run"])
        self.assertGreater(dry["changes"]["total_nodes"], 0)
        self.assertTrue(dry["preview"])
        # 干跑不写盘
        self.assertEqual(
            _sha256_bytes((self.workdir / "structure.json").read_bytes()),
            self.sample_sha["structure.json"])

        write = self._call({"dry_run": False})
        self.assertTrue(write["written"])
        saved = _read_json(self.workdir / "structure.json")
        self.assertEqual(saved["tree"]["type"], "root")
        # 重建后章节标题节点数 == 当前块表的 title 块数（每个有效 title 一个组件）
        blocks = _read_json(self.workdir / "popo_blocks.json")
        title_blocks = [block for block in blocks if block.get("type") == "title"]
        rebuilt_titles = _text_titles(_flatten_tree(saved["tree"]))
        self.assertEqual(len(rebuilt_titles), len(title_blocks))
        # 第二次跑：幂等，0 变化不写盘
        second = self._call({"dry_run": False})
        self.assertFalse(second["written"])
        self.assertFalse(second["changed"])

        # 原样本目录字节不变（本测试只碰 tempdir 副本）
        for name, sha in self.sample_sha.items():
            self.assertEqual(
                _sha256_bytes((REAL_SAMPLE / name).read_bytes()), sha,
                msg="真实样本 {} 不应被改动".format(name))


if __name__ == "__main__":
    unittest.main(verbosity=2)
