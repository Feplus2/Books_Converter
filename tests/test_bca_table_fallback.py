"""tests/test_bca_table_fallback.py — 表格图片兜底单测（table_complexity_scan / table_fallback_mark）。

覆盖：
- table_complexity_scan（只读、失败方向=少报）：干净表不报；格内嵌图+多层表头 -> fallback；
  data 行 colspan 跨表头 -> restorable；超宽表 -> review；ids 过滤/非法 ids；
  cap/truncated；已标 render_as_image 的块跳过；popo 不可读软失败；全程不写盘。
- table_fallback_mark：dry_run 不落盘；真写单页（资产+render_as_image+快照+审计）；
  多块跨页纵向 stitch（同一资产、primary_block_id、高度=各块高之和+gap）；
  跨块宽度不同 -> 拒绝且不动作；ids 页序校验；非 table/不存在块/缺 evidence/reason 拒绝；
  重名自动加后缀；padding bbox 外扩。

全部用临时 workdir 合成小书 + 现场生成 fitz 小 PDF，只写 tempdir，不碰仓库产物。
运行：.venv/Scripts/python.exe tests/test_bca_table_fallback.py
"""

import json
import math
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

import bca.image_asset_tools  # noqa: F401,E402  —— import 触发 @tool 注册
from bca.context import BcaContext  # noqa: E402
from bca.registry import call_tool  # noqa: E402

try:
    import fitz  # PyMuPDF：造小 PDF
except ImportError:  # pragma: no cover
    fitz = None

try:
    from PIL import Image  # Pillow：读产物像素
except ImportError:  # pragma: no cover
    Image = None

BOOK = "baci"
TITLE = "表格兜底测试小书"

CLEAN_TABLE = (
    '<table><thead><tr><th>项目</th><th>数值</th></tr></thead><tbody>'
    '<tr><td>甲</td><td>1</td></tr>'
    '<tr><td>乙</td><td>2</td></tr></tbody></table>')

CLEAN_TABLE_2 = (
    '<table><thead><tr><th>名称</th><th>备注</th></tr></thead><tbody>'
    '<tr><td>一号</td><td>正常</td></tr></tbody></table>')

#: 多层表头 + 格内嵌图（强信号 -> fallback）
COMPLEX_TABLE = (
    '<table><thead><tr><th colspan="2">参数</th><th rowspan="2">说明</th></tr>'
    '<tr><th>A</th><th>B</th></tr></thead><tbody>'
    '<tr><td>1</td><td><img src="images/x.png"/></td><td>2</td></tr>'
    '<tr><td>3</td><td>4</td><td>5</td></tr></tbody></table>')

#: data 行 colspan 跨过多个表头列（可还原 -> restorable；与 hanyu p70 同型）
RESTORABLE_TABLE = (
    '<table><tr><td>义位</td><td>亲属关系</td><td>性别</td></tr>'
    '<tr><td>丈夫</td><td colspan="2">(近亲属)⟷(配偶关系)+(男性)</td></tr>'
    '<tr><td>妻子</td><td colspan="2">(近亲属)⟷(配偶关系)-(男性)</td></tr>'
    '</table>')

#: 超宽表（13 列 -> review）
WIDE_TABLE = (
    '<table><thead><tr>'
    + "".join("<th>H{}</th>".format(index) for index in range(1, 14))
    + '</tr></thead><tbody><tr>'
    + "".join("<td>{}</td>".format(index) for index in range(1, 14))
    + '</tr><tr>'
    + "".join("<td>{}</td>".format(index * 2) for index in range(1, 14))
    + '</tr></tbody></table>')


def _structure():
    return {
        "engine": "popo",
        "metadata": {"title": TITLE, "authors": ["测试作者"],
                     "translator": None, "publisher": None,
                     "language": "zh"},
        "toc_entries": [],
        "toc_source": None,
        "front_matter": [],
        "back_matter": [],
        "noise_ranges": [],
        "popo_blocks_file": "popo_blocks.json",
        "tree": [],
    }


def _popo_blocks():
    def block(block_id, btype, content, page, bbox, source_label,
              table_merge=-1):
        return {
            "id": block_id, "type": btype, "content": content,
            "bbox": bbox, "source_label": source_label,
            "source_id": "{}:{}".format(BOOK, block_id),
            "title_level": 0, "page": page, "contd": -1, "level": -1,
            "image": -1, "table_merge": table_merge,
        }
    return [
        block(1, "title", "第一章 开始", 1, [0.1, 0.1, 0.9, 0.2], "title"),
        block(10, "table", COMPLEX_TABLE, 2, [0.1, 0.2, 0.8, 0.5], "table",
              table_merge=11),
        block(11, "table", CLEAN_TABLE, 3, [0.1, 0.2, 0.8, 0.5], "table"),
        block(12, "table", CLEAN_TABLE_2, 3, [0.1, 0.6, 0.5, 0.8], "table"),
        block(13, "table", RESTORABLE_TABLE, 4, [0.1, 0.2, 0.9, 0.5], "table"),
        block(14, "table", WIDE_TABLE, 4, [0.1, 0.55, 0.9, 0.9], "table"),
        block(15, "table", CLEAN_TABLE, 4, [0.05, 0.05, 0.3, 0.15], "table"),
    ]


def _content_list():
    def item(page_idx, text, text_level=0):
        return {"type": "text", "page_idx": page_idx, "bbox": [0, 0, 1, 1],
                "text": text, "text_level": text_level}
    return [item(0, "第一章 开始", 1), item(1, "表格页"), item(2, "表格页"),
            item(3, "表格页")]


def _write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2),
                    encoding="utf-8")


def _read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _make_pdf(path):
    doc = fitz.open()
    for _index in range(5):
        page = doc.new_page(width=400, height=600)
        page.insert_text((20, 40), "synthetic table page")
    doc.save(str(path))
    doc.close()


def _expected_px(page_size, bbox, dpi):
    width = page_size[0] * (bbox[2] - bbox[0]) * dpi / 72.0
    height = page_size[1] * (bbox[3] - bbox[1]) * dpi / 72.0
    return math.ceil(width), math.ceil(height)


class BcaTableTestCase(unittest.TestCase):
    """公共 fixture：临时目录里的合成小书（含 6 个 table 块）+ 5 页 PDF。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="bca-table-")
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
        if fitz is None:  # pragma: no cover
            self.skipTest("PyMuPDF 不可用，跳过表格兜底用例")
        _make_pdf(self.pdf)
        self.ctx = BcaContext(self.workdir, run_dir=self.base,
                              pdf_path=str(self.pdf))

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

    def popo_bytes(self):
        return (self.workdir / "popo_blocks.json").read_bytes()

    def read_popo(self):
        return _read_json(self.workdir / "popo_blocks.json")

    def blocks_by_id(self):
        return {block["id"]: block for block in self.read_popo()}

    def backups_dir(self):
        return self.base / "backups"

    def snapshot_dirs(self):
        if not self.backups_dir().is_dir():
            return []
        return sorted(path for path in self.backups_dir().iterdir()
                      if path.is_dir())

    def action_log(self):
        path = self.base / "bca_actions.jsonl"
        if not path.is_file():
            return ""
        return path.read_text(encoding="utf-8")

    def assert_no_writes(self):
        self.assertFalse(self.backups_dir().exists(), "不应产生快照")
        self.assertFalse((self.workdir / "assets").exists(), "不应产生资产")


# ── table_complexity_scan（只读）───────────────────────────────

class TableComplexityScanTest(BcaTableTestCase):
    def scan(self, params=None):
        return self.ok("table_complexity_scan", params or {})

    def test_clean_table_not_reported(self):
        result = self.scan({"ids": [15]})
        self.assertEqual(result["fallback_candidates"], [])
        self.assertEqual(result["total"], 0)
        self.assertEqual(result["counts"], {})
        self.assertEqual(result["scope"]["tables_scanned"], 1)

    def test_cell_image_multi_header_table_is_fallback(self):
        result = self.scan({"ids": [10]})
        self.assertEqual(result["total"], 1)
        candidate = result["fallback_candidates"][0]
        self.assertEqual(candidate["block_id"], 10)
        self.assertEqual(candidate["page"], 2)
        self.assertEqual(candidate["verdict"], "fallback")
        self.assertEqual(candidate["severity"], "high")
        self.assertEqual(candidate["suggested_action"], "fallback")
        kinds = {reason["kind"] for reason in candidate["reasons"]}
        self.assertIn("table_cell_image", kinds)
        self.assertEqual(candidate["metrics"]["img_count"], 1)
        self.assertTrue(candidate["metrics"]["multi_level_header"])
        self.assertIn("说明", candidate["snippet"])
        self.assertEqual(result["verdict_counts"]["fallback"], 1)

    def test_colspan_over_header_table_is_restorable(self):
        result = self.scan({"ids": [13]})
        candidate = result["fallback_candidates"][0]
        self.assertEqual(candidate["verdict"], "restorable")
        self.assertEqual(candidate["severity"], "medium")
        kinds = {reason["kind"] for reason in candidate["reasons"]}
        self.assertIn("table_colspan_over_header", kinds)
        self.assertGreaterEqual(
            candidate["metrics"]["colspan_over_header"], 1)

    def test_wide_table_is_review(self):
        result = self.scan({"ids": [14]})
        candidate = result["fallback_candidates"][0]
        self.assertEqual(candidate["verdict"], "review")
        self.assertEqual(candidate["severity"], "low")
        kinds = {reason["kind"] for reason in candidate["reasons"]}
        self.assertIn("table_over_wide", kinds)
        self.assertEqual(candidate["metrics"]["cols"], 13)

    def test_default_scan_scope_order_and_counts(self):
        before = self.popo_bytes()
        result = self.scan()
        self.assertEqual(result["scope"]["tables_scanned"], 6)
        self.assertEqual(result["total"], 3)   # 10 fallback / 13 restorable / 14 review
        self.assertEqual(result["verdict_counts"],
                         {"fallback": 1, "restorable": 1, "review": 1})
        self.assertFalse(result["truncated"])
        severities = [item["severity"]
                      for item in result["fallback_candidates"]]
        self.assertEqual(severities[0], "high")   # failback 排最前
        self.assertEqual(self.popo_bytes(), before)
        self.assert_no_writes()

    def test_ids_filter_and_write_nothing(self):
        before = self.popo_bytes()
        result = self.scan({"ids": [10, 13]})
        self.assertEqual([item["block_id"]
                          for item in result["fallback_candidates"]],
                         [10, 13])
        self.assertEqual(self.popo_bytes(), before)
        self.assert_no_writes()

    def test_unknown_or_non_table_ids_rejected(self):
        self.bad("table_complexity_scan", {"ids": [999]})
        self.bad("table_complexity_scan", {"ids": [1]})
        self.bad("table_complexity_scan", {"ids": []})

    def test_max_candidates_truncates_but_total_kept(self):
        result = self.scan({"max_candidates": 1})
        self.assertEqual(len(result["fallback_candidates"]), 1)
        self.assertTrue(result["truncated"])
        self.assertEqual(result["total"], 3)
        self.assertEqual(sum(result["verdict_counts"].values()), 3)

    def test_already_marked_table_skipped(self):
        blocks = self.read_popo()
        for block in blocks:
            if block["id"] == 10:
                block["render_as_image"] = {"asset": "assets/x.png",
                                            "pages": [2],
                                            "source": "pdf_crop"}
        _write_json(self.workdir / "popo_blocks.json", blocks)
        result = self.ok("table_complexity_scan", {"ids": [10]})
        self.assertEqual(result["fallback_candidates"], [])
        self.assertEqual(result["scope"]["skipped_already_marked"], 1)

    def test_unreadable_popo_soft_fails(self):
        (self.workdir / "popo_blocks.json").write_text("{broken json",
                                                       encoding="utf-8")
        result = self.scan()
        self.assertTrue(result["ok"])
        self.assertEqual(result["fallback_candidates"], [])
        self.assertIn("不可读", result["note"])


# ── table_fallback_mark ────────────────────────────────────────

class TableFallbackMarkTest(BcaTableTestCase):
    def mark(self, params):
        payload = {"evidence": "PDF p2/p3 页图核对：表格框线/合并已不可靠还原",
                   "reason": "表格过于复杂，改为图片兜底"}
        payload.update(params)
        return payload

    def test_mark_dry_run_does_not_write(self):
        before = self.popo_bytes()
        result = self.ok("table_fallback_mark", self.mark({"ids": [10]}))
        self.assertTrue(result["dry_run"])
        self.assertFalse(result["written"])
        self.assertEqual(result["asset"], "assets/table_p002_id10.png")
        self.assertEqual(result["pages"], [2])
        self.assertEqual(len(result["bboxes"]), 1)
        self.assertEqual(result["marked"], [])
        self.assertIsNone(result["render_as_image"])
        self.assertIsNone(result["backup"])
        self.assertEqual(self.popo_bytes(), before)
        self.assert_no_writes()

    def test_mark_write_single_table(self):
        result = self.ok("table_fallback_mark",
                         self.mark({"ids": [10], "dry_run": False}))
        self.assertTrue(result["written"])
        self.assertIsNotNone(result["backup"])
        snapshot_dir = self.backups_dir() / result["backup"]
        manifest = _read_json(snapshot_dir / "manifest.json")
        self.assertEqual([entry["name"] for entry in manifest["files"]],
                         ["popo_blocks.json"])

        asset = self.workdir / result["asset"]
        self.assertTrue(asset.is_file())
        self.assertEqual(asset.read_bytes()[:8], b"\x89PNG\r\n\x1a\n")
        # PyMuPDF pixmap 按角点取整，尺寸与理论 ceil 最多差 1~2px
        expected_w, expected_h = _expected_px(
            (400, 600), [0.1, 0.2, 0.8, 0.5], 200)
        self.assertLessEqual(abs(result["width"] - expected_w), 2)
        self.assertLessEqual(abs(result["height"] - expected_h), 2)
        with Image.open(str(asset)) as image:
            self.assertEqual(image.size, (result["width"], result["height"]))

        blocks = self.blocks_by_id()
        marked = blocks[10]["render_as_image"]
        self.assertEqual(marked["asset"], result["asset"])
        self.assertEqual(marked["pages"], [2])
        self.assertEqual(marked["source"], "pdf_crop")
        self.assertEqual(marked["block_ids"], [10])
        self.assertEqual(marked["primary_block_id"], 10)
        self.assertEqual(marked["dpi"], 200)
        self.assertEqual(marked["bboxes"], [[0.1, 0.2, 0.8, 0.5]])
        self.assertLessEqual(abs(marked["width"] - expected_w), 2)
        self.assertLessEqual(abs(marked["height"] - expected_h), 2)
        self.assertIn("created", marked)
        self.assertIn("表格过于复杂", marked["reason"])
        self.assertIn("页图核对", marked["evidence"])
        for block_id in (1, 11, 12, 13, 14, 15):
            self.assertNotIn("render_as_image", blocks[block_id])
        self.assertEqual(result["marked"],
                         [{"id": 10, "page": 2, "primary_block_id": 10}])
        log = self.action_log()
        self.assertIn("table_fallback_mark", log)
        self.assertIn("assets/table_p002_id10.png", log)

    def test_mark_multi_block_cross_page_stitch(self):
        result = self.ok("table_fallback_mark",
                         self.mark({"ids": [10, 11], "dry_run": False}))
        self.assertTrue(result["written"])
        self.assertEqual(result["pages"], [2, 3])
        per_page = result["page_px"]
        self.assertEqual([item["page"] for item in per_page], [2, 3])
        self.assertEqual(per_page[0]["width"], per_page[1]["width"])
        self.assertEqual(result["width"], per_page[0]["width"])
        self.assertEqual(result["height"],
                         per_page[0]["height"] + per_page[1]["height"])
        asset = self.workdir / result["asset"]
        with Image.open(str(asset)) as image:
            self.assertEqual(image.size, (result["width"], result["height"]))
        blocks = self.blocks_by_id()
        self.assertEqual(blocks[10]["render_as_image"],
                         blocks[11]["render_as_image"])
        marked = blocks[10]["render_as_image"]
        self.assertEqual(marked["block_ids"], [10, 11])
        self.assertEqual(marked["pages"], [2, 3])
        self.assertEqual(marked["primary_block_id"], 10)
        self.assertEqual(len(marked["bboxes"]), 2)
        self.assertEqual(result["marked"],
                         [{"id": 10, "page": 2, "primary_block_id": 10},
                          {"id": 11, "page": 3, "primary_block_id": 10}])

    def test_mark_rejects_cross_block_width_mismatch(self):
        before = self.popo_bytes()
        result = self.bad("table_fallback_mark",
                          self.mark({"ids": [10, 12], "dry_run": False}))
        self.assertIn("宽", result["error"])
        self.assertEqual(self.popo_bytes(), before)
        self.assert_no_writes()

    def test_mark_rejects_ids_not_in_page_order(self):
        result = self.bad("table_fallback_mark",
                          self.mark({"ids": [12, 10], "dry_run": False}))
        self.assertIn("页序", result["error"])
        self.assert_no_writes()

    def test_mark_validation_failures(self):
        cases = [
            {"ids": [999]},
            {"ids": [1]},                          # 非 table 块
            {"ids": []},
            {"ids": [10], "padding": 0.5},
            {"ids": [10], "padding": -0.1},
        ]
        for extra in cases:
            with self.subTest(extra=extra):
                self.bad("table_fallback_mark", self.mark(extra))
        self.bad("table_fallback_mark", {"ids": [10],
                                         "reason": "缺少 evidence"})
        self.bad("table_fallback_mark", {"ids": [10],
                                         "evidence": "缺少 reason"})
        self.assert_no_writes()

    def test_mark_conflict_auto_suffix(self):
        first = self.ok("table_fallback_mark",
                        self.mark({"ids": [15], "out_name": "tab.png",
                                   "dry_run": False}))
        first_bytes = (self.workdir / first["asset"]).read_bytes()
        second = self.ok("table_fallback_mark",
                         self.mark({"ids": [13], "out_name": "tab.png",
                                    "dry_run": False}))
        self.assertEqual(first["asset"], "assets/tab.png")
        self.assertEqual(second["asset"], "assets/tab-2.png")
        self.assertEqual(second["conflict"], "suffixed")
        self.assertEqual((self.workdir / first["asset"]).read_bytes(),
                         first_bytes)

    def test_mark_padding_expands_bbox(self):
        result = self.ok("table_fallback_mark",
                         self.mark({"ids": [10], "padding": 0.02}))
        bbox = result["bboxes"][0]
        for actual, expected in zip(bbox, [0.08, 0.18, 0.82, 0.52]):
            self.assertAlmostEqual(actual, expected, places=6)


if __name__ == "__main__":
    unittest.main(verbosity=2)
