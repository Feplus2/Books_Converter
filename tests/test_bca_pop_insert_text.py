# -*- coding: utf-8 -*-
"""BCA popo_insert_text 单测（tests/test_bca_pop_insert_text.py）。

覆盖：插入 Stage1 不存在的合成块（title/text）、新块 id=max+1 绝不复用、
字段契约（title 写 title_level / bbox=null / source_label=bca_insert_text /
source_id 可追溯、_bca_insert_anchor 保留真实定位关系）、before_id/after_id/position(start|end) 定位与多条目顺序、
同页同 type 同内容去重护栏（skipped 不报错）、dry_run 默认不写盘、真写前
自动快照 + 审计日志、all-or-nothing 失败方向（资料全量与逐条用例）、不自动
重渲染、返回契约字段齐全。

运行：$env:PYTHONIOENCODING='utf-8'; .venv/Scripts/python.exe tests/test_bca_pop_insert_text.py
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

import bca.mutate_tools  # noqa: F401,E402  —— import 触发 @tool 注册
import bca.safety_tools  # noqa: F401,E402
from bca.context import BcaContext  # noqa: E402
from bca.registry import call_tool  # noqa: E402

BOOK = "insertbook"


# ── 合成小书 fixture ───────────────────────────────────────────

def _structure():
    return {
        "engine": "popo",
        "metadata": {"title": "插块测试书", "language": "zh"},
        "toc_entries": [],
        "front_matter": [],
        "back_matter": [],
        "noise_ranges": [],
        "popo_blocks_file": "popo_blocks.json",
        "tree": {},
    }


def _block(block_id, btype, content, page, level=-1):
    item = {
        "id": block_id,
        "type": btype,
        "content": content,
        "bbox": [0.1, 0.1, 0.9, 0.2],
        "contd": -1,
        "image": -1,
        "source_label": btype,
        "source_id": "{}:{}".format(BOOK, block_id),
        "page": page,
        "level": level,
    }
    if btype == "title":
        item["title_level"] = level
    return item


def _popo_blocks():
    return [
        _block(1, "title", "第一章", 1, level=1),
        _block(2, "text", "第一章正文。", 1),
        _block(3, "title", "第二章", 2, level=1),
        _block(4, "text", "第二章第一段。", 2),
        _block(5, "text", "第二章第二段。", 2),
    ]


def _write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


class PopoInsertTextTest(unittest.TestCase):
    """公共 fixture：临时目录里的合成小书（2 页 5 块）。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="bca-insert-text-")
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name)
        self.workdir = self.base / BOOK
        self.workdir.mkdir(parents=True)
        _write_json(self.workdir / "structure.json", _structure())
        _write_json(self.workdir / "popo_blocks.json", _popo_blocks())
        self.ctx = BcaContext(self.workdir, run_dir=self.base)

    # ── 调用/断言助手 ──

    def call(self, params, ctx=None):
        return call_tool("popo_insert_text", params, ctx or self.ctx)

    def ok(self, params, ctx=None):
        result = self.call(params, ctx)
        self.assertTrue(result.get("ok"), msg="工具失败: {}".format(result))
        return result

    def bad(self, params, ctx=None):
        result = self.call(params, ctx)
        self.assertFalse(result.get("ok"), msg="本应失败却成功: {}".format(result))
        return result

    def new_ctx(self):
        return BcaContext(self.workdir, run_dir=self.base)

    def popo_bytes(self):
        return (self.workdir / "popo_blocks.json").read_bytes()

    def read_popo(self):
        return _read_json(self.workdir / "popo_blocks.json")

    def write_popo(self, blocks):
        _write_json(self.workdir / "popo_blocks.json", blocks)

    def backups_dir(self):
        return self.base / "backups"

    def backup_dirs(self):
        if not self.backups_dir().is_dir():
            return []
        return sorted(path for path in self.backups_dir().iterdir() if path.is_dir())

    def assert_no_writes(self):
        self.assertFalse(self.backups_dir().exists(), "不应产生快照")

    def audit_lines(self):
        path = self.base / "bca_actions.jsonl"
        if not path.is_file():
            return []
        return [json.loads(line)
                for line in path.read_text(encoding="utf-8").splitlines() if line]

    # ── dry_run 契约 ──

    def test_dry_run_is_default_and_does_not_write(self):
        before = self.popo_bytes()
        result = self.ok({
            "items": [{"page": 1, "content": "一", "level": 2, "before_id": 2}],
            "evidence": "页图 p1 左上「一」区切标题，OCR 丢失",
        })
        self.assertTrue(result["dry_run"])
        self.assertFalse(result["written"])
        self.assertIsNone(result["backup"])
        for key in ("dry_run", "written", "inserted", "skipped", "backup"):
            self.assertIn(key, result)
        self.assertEqual(result["skipped"], [])
        self.assertEqual(len(result["inserted"]), 1)
        inserted = result["inserted"][0]
        self.assertEqual(inserted["new_id"], 6)  # 现有最大 id 5 + 1
        self.assertEqual(inserted["page"], 1)
        self.assertEqual(inserted["type"], "title")
        self.assertEqual(inserted["level"], 2)
        self.assertEqual(inserted["content"], "一")
        self.assertEqual(inserted["anchor"],
                         {"kind": "before_id", "anchor_id": 2})
        self.assertEqual(self.popo_bytes(), before)
        self.assert_no_writes()
        self.assertEqual(self.audit_lines(), [])

    # ── 真写：字段 / 顺序 ──

    def test_write_inserts_blocks_with_expected_fields(self):
        before_ids = [block["id"] for block in self.read_popo()]
        result = self.ok({
            "items": [
                {"page": 1, "content": "一", "level": 2, "before_id": 2},
                {"page": 2, "content": "第三章补文", "type": "text",
                 "after_id": 4},
            ],
            "evidence": "页图 p1/p2 比对 OCR 结果",
            "reason": "OCR 丢失区切标题与一段正文",
            "dry_run": False,
        })
        self.assertFalse(result["dry_run"])
        self.assertTrue(result["written"])
        self.assertIsNotNone(result["backup"])
        self.assertEqual([item["new_id"] for item in result["inserted"]], [6, 7])

        saved = self.read_popo()
        by_id = {block["id"]: block for block in saved}
        # 原块一个不少、id 不冲突
        for block_id in before_ids:
            self.assertIn(block_id, by_id)
        self.assertEqual(len(saved), len(before_ids) + 2)

        title = by_id[6]
        self.assertEqual(title["type"], "title")
        self.assertEqual(title["title_level"], 2)
        self.assertEqual(title["level"], 2)
        self.assertEqual(title["content"], "一")
        self.assertEqual(title["page"], 1)
        self.assertEqual(title["contd"], -1)
        self.assertEqual(title["image"], -1)
        self.assertIsNone(title["bbox"], msg="合成块没有几何证据，bbox 必须是 null")
        self.assertEqual(title["source_label"], "bca_insert_text")
        self.assertEqual(title["source_id"],
                         "{}:bca_insert_text:p1:i0".format(BOOK))
        self.assertEqual(title.get("_bca_insert_anchor"),
                         {"direction": "before", "anchor_id": 2})

        text = by_id[7]
        self.assertEqual(text["type"], "text")
        self.assertEqual(text["level"], -1)
        self.assertNotIn("title_level", text)
        self.assertEqual(text["source_label"], "bca_insert_text")
        self.assertEqual(text.get("_bca_insert_anchor"),
                         {"direction": "after", "anchor_id": 4})

        # 位置：id6 在 id2 之前；id7 在 id4 之后
        order = [block["id"] for block in saved]
        self.assertLess(order.index(6), order.index(2))
        self.assertEqual(order[order.index(4) + 1], 7)

        # 快照只含 popo_blocks.json
        snapshot_dir = self.backups_dir() / result["backup"]
        manifest = _read_json(snapshot_dir / "manifest.json")
        self.assertEqual([entry["name"] for entry in manifest["files"]],
                         ["popo_blocks.json"])

        # 审计日志：工具/原因/证据/新 id
        records = self.audit_lines()
        self.assertEqual(len(records), 1)
        record = records[0]
        self.assertEqual(record["tool"], "popo_insert_text")
        self.assertEqual(record["params"]["reason"], "OCR 丢失区切标题与一段正文")
        self.assertEqual(record["params"]["evidence"], "页图 p1/p2 比对 OCR 结果")
        self.assertEqual(record["params"]["new_ids"], [6, 7])
        self.assertEqual(record["extra"]["snapshot"], result["backup"])

    def test_position_start_end_keeps_request_order(self):
        result = self.ok({
            "items": [
                {"page": 2, "content": "页首补文甲", "type": "text",
                 "position": "start"},
                {"page": 2, "content": "页首补文乙", "type": "text",
                 "position": "start"},
                {"page": 2, "content": "页末补注甲", "type": "text",
                 "position": "end"},
                {"page": 2, "content": "页末补注乙", "type": "text",
                 "position": "end"},
            ],
            "evidence": "页图 p2 上下留白处各缺一段",
            "dry_run": False,
        })
        self.assertEqual([item["new_id"] for item in result["inserted"]],
                         [6, 7, 8, 9])
        saved = self.read_popo()
        self.assertEqual([block["id"] for block in saved],
                         [1, 2, 6, 7, 3, 4, 5, 8, 9])
        contents = [block["content"] for block in saved]
        self.assertEqual(contents, ["第一章", "第一章正文。", "页首补文甲",
                                    "页首补文乙", "第二章", "第二章第一段。",
                                    "第二章第二段。", "页末补注甲", "页末补注乙"])
        by_id = {block["id"]: block for block in saved}
        for new_id, direction in ((6, "before"), (7, "before"),
                                  (8, "after"), (9, "after")):
            self.assertEqual(by_id[new_id].get("_bca_insert_anchor"),
                             {"direction": direction, "anchor_id": None})

    # ── 去重护栏 ──

    def test_duplicate_on_page_is_skipped_not_error(self):
        before = self.popo_bytes()
        result = self.ok({
            "items": [{"page": 1, "content": "  第一章 ", "type": "title"}],
            "evidence": "重复插入演练",
            "dry_run": False,
        })
        self.assertFalse(result["written"])
        self.assertIsNone(result["backup"])
        self.assertEqual(result["inserted"], [])
        self.assertEqual(len(result["skipped"]), 1)
        skipped = result["skipped"][0]
        self.assertEqual(skipped["item_index"], 0)
        self.assertEqual(skipped["reason"], "duplicate_on_page")
        self.assertEqual(skipped["page"], 1)
        self.assertIn("note", result)
        self.assertEqual(self.popo_bytes(), before)
        self.assert_no_writes()
        self.assertEqual(self.audit_lines(), [])

    def test_duplicate_mixed_with_new_insert(self):
        before = self.popo_bytes()
        result = self.ok({
            "items": [
                {"page": 1, "content": "第一章", "type": "title"},  # 已存在
                {"page": 1, "content": "第一节 新标题", "level": 2},
            ],
            "evidence": "一条重复一条新",
            "dry_run": False,
        })
        self.assertTrue(result["written"])
        self.assertEqual([item["new_id"] for item in result["inserted"]], [6])
        self.assertEqual(len(result["skipped"]), 1)
        self.assertEqual(result["skipped"][0]["reason"], "duplicate_on_page")
        saved = self.read_popo()
        self.assertEqual(len(saved), len(_popo_blocks()) + 1)
        self.assertEqual(self.popo_bytes() != before, True)

    def test_duplicate_guard_is_type_sensitive(self):
        # 同页同内容但 type 不同（text vs title）不算重复：允许插入
        result = self.ok({
            "items": [{"page": 1, "content": "第一章正文。", "type": "title",
                       "level": 2}],
            "evidence": "正文被误标为章节标题，需要并存一个标题块",
        })
        self.assertEqual(len(result["inserted"]), 1)
        self.assertEqual(result["skipped"], [])

    def test_duplicate_within_same_request_kept_once(self):
        result = self.ok({
            "items": [
                {"page": 1, "content": "新标题甲", "level": 2},
                {"page": 1, "content": " 新标题甲 ", "level": 2},
            ],
            "evidence": "同一次请求里重复提交",
            "dry_run": False,
        })
        self.assertEqual([item["new_id"] for item in result["inserted"]], [6])
        self.assertEqual(len(result["skipped"]), 1)
        self.assertEqual(result["skipped"][0]["item_index"], 1)
        saved = self.read_popo()
        self.assertEqual(sum(1 for block in saved if block["content"] == "新标题甲"), 1)

    def test_second_call_all_skipped_is_idempotent(self):
        params = {
            "items": [{"page": 1, "content": "一", "level": 2, "before_id": 2}],
            "evidence": "首次插入",
        }
        first = self.ok(dict(params, dry_run=False))
        after_first = self.popo_bytes()
        backups_after_first = self.backup_dirs()

        second = self.ok(dict(params, dry_run=False), ctx=self.new_ctx())
        self.assertFalse(second["written"])
        self.assertIsNone(second["backup"])
        self.assertEqual(second["inserted"], [])
        self.assertEqual(len(second["skipped"]), 1)
        self.assertEqual(second["skipped"][0]["reason"], "duplicate_on_page")
        self.assertEqual(self.popo_bytes(), after_first)
        self.assertEqual(self.backup_dirs(), backups_after_first)
        self.assertEqual(len(self.audit_lines()), 1)

    # ── 定位 / 页码校验 ──

    def test_page_out_of_book_range_rejected(self):
        before = self.popo_bytes()
        for page in (0, -1, 3, 999):
            with self.subTest(page=page):
                result = self.bad({
                    "items": [{"page": page, "content": "x"}],
                    "evidence": "越界页",
                })
                self.assertIn("超出全书页范围", result["error"])
                self.assertEqual(self.popo_bytes(), before)
                self.assert_no_writes()

    def test_page_without_blocks_cannot_position(self):
        self.write_popo([
            _block(1, "title", "第一章", 1, level=1),
            _block(2, "title", "第二章", 4, level=1),
        ])
        result = self.bad({
            "items": [{"page": 2, "content": "补文", "type": "text",
                       "position": "end"}],
            "evidence": "中间空白页",
        }, ctx=self.new_ctx())
        self.assertIn("没有任何块", result["error"])

    def test_anchor_validation(self):
        cases = (
            ([{"page": 1, "content": "x", "before_id": 99}], "不存在"),
            ([{"page": 1, "content": "x", "before_id": 3}], "不同页"),
            ([{"page": 1, "content": "x", "before_id": 2, "after_id": 3}], "语义冲突"),
            ([{"page": 1, "content": "x", "before_id": 2, "position": "end"}],
             "不能再给 position"),
            ([{"page": 1, "content": "x", "position": "middle"}], "只允许 start/end"),
            ([{"page": 1, "content": "x", "before_id": "2"}], "必须是整数块 id"),
        )
        for items, needle in cases:
            with self.subTest(needle=needle):
                result = self.bad({"items": items, "evidence": "锚点用例"})
                self.assertIn(needle, result["error"])
        self.assert_no_writes()

    # ── 参数契约 ──

    def test_items_param_validation(self):
        cases = (
            ({"items": {"page": 1, "content": "x"}}, "items 必须是非空数组"),
            ({"items": []}, "items 必须是非空数组"),
            ({"items": [{"page": 1, "content": "x"}],
              "bogus": True}, "未知参数"),
            ({"items": [{"page": "1", "content": "x"}]}, "page 必须是整数"),
            ({"items": [{"content": "x"}]}, "page 必须是整数"),
            ({"items": [{"page": 1, "content": ""}]}, "content 必须是非空字符串"),
            ({"items": [{"page": 1, "content": "  "}]}, "content 必须是非空字符串"),
            ({"items": [{"page": 1, "content": 123}]}, "content 必须是非空字符串"),
            ({"items": [{"page": 1, "content": "x", "type": "header"}]},
             "type 只允许 title/text"),
            ({"items": [{"page": 1, "content": "x", "type": "title",
                          "level": 0}]}, "必须在 1..6"),
            ({"items": [{"page": 1, "content": "x", "type": "title",
                          "level": 7}]}, "必须在 1..6"),
            ({"items": [{"page": 1, "content": "x", "type": "title",
                          "level": True}]}, "level 必须是整数"),
            ({"items": [{"page": 1, "content": "x", "type": "text",
                          "level": 2}]}, "只能是 -1"),
            ({"items": [{"page": 1, "content": "x", "bogus": 1}]}, "未知字段"),
            ({"items": ["not-a-dict"]}, "必须是对象"),
        )
        for params, needle in cases:
            with self.subTest(needle=needle):
                full = dict(params)
                full.setdefault("evidence", "参数用例")
                result = self.bad(full)
                self.assertIn(needle, result["error"])
        self.assert_no_writes()

    def test_too_many_items_rejected(self):
        items = [{"page": 1, "content": "标题{}".format(i), "level": 2}
                 for i in range(51)]
        result = self.bad({"items": items, "evidence": "超量"})
        self.assertIn("最多 50", result["error"])
        self.assert_no_writes()

    def test_evidence_and_reason_validation(self):
        items = [{"page": 1, "content": "x", "level": 2}]
        # evidence 缺失由 registry 拦、空串由工具拦
        result = self.bad({"items": items})
        self.assertIn("缺少必填参数", result["error"])
        result = self.bad({"items": items, "evidence": "   "})
        self.assertIn("evidence", result["error"])
        result = self.bad({"items": items, "evidence": "e", "reason": 123})
        self.assertIn("reason 必须是字符串", result["error"])
        result = self.bad({"items": items, "evidence": "e", "dry_run": "yes"})
        self.assertIn("dry_run 必须是 bool", result["error"])

    def test_all_or_nothing_on_invalid_item(self):
        before = self.popo_bytes()
        result = self.bad({
            "items": [
                {"page": 1, "content": "合法标题", "level": 2},
                {"page": 1, "content": "非法标题", "before_id": 99},
            ],
            "evidence": "一条非法应全不插",
            "dry_run": False,
        })
        self.assertIn("99", result["error"])
        self.assertEqual(self.popo_bytes(), before)
        self.assert_no_writes()
        self.assertEqual(self.audit_lines(), [])

    # ── id 分配 / 不重渲染 ──

    def test_new_ids_never_reuse_gaps(self):
        self.write_popo([
            _block(1, "title", "第一章", 1, level=1),
            _block(2, "text", "正文。", 1),
            _block(5, "text", "末尾正文。", 2),
        ])
        result = self.ok({
            "items": [{"page": 2, "content": "补文", "type": "text"}],
            "evidence": "id 有空洞（3/4 已被移除）也不复用",
            "dry_run": False,
        }, ctx=self.new_ctx())
        self.assertEqual(result["inserted"][0]["new_id"], 6)
        saved = self.read_popo()
        self.assertIn(6, [block["id"] for block in saved])
        self.assertNotIn(3, [block["id"] for block in saved])
        self.assertNotIn(4, [block["id"] for block in saved])

    def test_does_not_auto_render(self):
        self.ok({
            "items": [{"page": 1, "content": "一", "level": 2}],
            "evidence": "不自动重渲染",
            "dry_run": False,
        })
        for name in ("epub", "md", "tex"):
            self.assertFalse((self.workdir / name).exists(),
                             msg="popo_insert_text 不应自动触发 {} 渲染".format(name))
        self.assertTrue((self.workdir / "structure.json").is_file())


if __name__ == "__main__":
    unittest.main(verbosity=2)
