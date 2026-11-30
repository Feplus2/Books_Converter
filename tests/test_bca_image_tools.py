"""tests/test_bca_image_tools.py — 图片资产工具单测（pdf_crop_image / popo_insert(mode=image)）。

覆盖：
- pdf_crop_image：单页裁图成功（PNG/像素/审计）、默认 dry_run 不落盘、bbox clamp、
  非法 bbox/页号/dpi 拒绝且不动作、多页纵向 stitch（高度=各页高+gap）、
  跨页宽度不同 -> 拒绝、重名自动加后缀、out_name 校验、裁切小于 1px 拒绝；
- popo_insert(mode=image)（原 popo_insert_image，2026-11-01 工具合并）：dry_run/真写（快照+审计+image/caption 块/id 分配/插入顺序）、
  asset 越界（../、绝对路径、目录、非图片、不存在）拒绝、bbox/页码/锚点校验、
  all-or-nothing、同页同 asset 同 bbox 去重、crop -> insert 集成；
  明确保留且无Popo块的前后页按原页序定位，keep=false、noise、未明确范围与非单调页序拒绝。

全部用临时 workdir 合成小书 + 现场生成 fitz 小 PDF，只写 tempdir，不碰仓库产物。
运行：.venv/Scripts/python.exe tests/test_bca_image_tools.py
"""

import hashlib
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
    from PIL import Image  # Pillow：造小资产/读产物像素
except ImportError:  # pragma: no cover
    Image = None

BOOK = "baci"
TITLE = "图片工具测试小书"


# ── 合成小书 fixture ───────────────────────────────────────────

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
    def block(block_id, btype, content, page, level=(-1), source_label="text"):
        return {
            "id": block_id, "type": btype, "content": content,
            "bbox": [0.1, 0.1, 0.9, 0.9], "source_label": source_label,
            "source_id": "{}:{}".format(BOOK, block_id),
            "title_level": 1 if level > 0 else 0,
            "page": page, "contd": -1, "level": level, "image": -1,
        }
    return [
        block(1, "title", "第一章 开始", 1, 1, "title"),
        block(2, "text", "这是第一章的正文内容。", 2),
        block(3, "text", "第一章第二段。", 2),
        block(4, "text", "这是后记的正文内容。", 3),
    ]


def _content_list():
    def item(page_idx, text, text_level=0):
        return {"type": "text", "page_idx": page_idx, "bbox": [0, 0, 1, 1],
                "text": text, "text_level": text_level}
    return [item(0, "第一章 开始", 1), item(1, "这是第一章的正文内容。"),
            item(1, "第一章第二段。"), item(2, "这是后记的正文内容。")]


def _write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2),
                    encoding="utf-8")


def _read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _make_pdf(path):
    """5 页小 PDF：p1-p4 400x600pt，p5 300x500pt（造跨页不同宽用）。"""
    doc = fitz.open()
    for width, height in ((400, 600), (400, 600), (400, 600), (400, 600),
                          (300, 500)):
        page = doc.new_page(width=width, height=height)
        # 注意：new_page 会令旧 Page 句柄失效，必须紧跟着写入
        page.insert_text((20, 40), "synthetic crop page")
    doc.save(str(path))
    doc.close()


def _write_png(path, size=(120, 80), color=(200, 30, 30)):
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, color).save(str(path), format="PNG")


def _expected_px(page_size, bbox, dpi):
    """PyMuPDF pixmap 对 clip 尺寸向上取整（实测 ceil）。"""
    width = page_size[0] * (bbox[2] - bbox[0]) * dpi / 72.0
    height = page_size[1] * (bbox[3] - bbox[1]) * dpi / 72.0
    return math.ceil(width), math.ceil(height)


class BcaImageTestCase(unittest.TestCase):
    """公共 fixture：临时目录里的合成小书 + 5 页 fitz PDF。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="bca-image-")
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
            self.skipTest("PyMuPDF 不可用，跳过图片工具用例")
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

    def asset_path(self, rel):
        return self.workdir / rel


# ── pdf_crop_image ─────────────────────────────────────────────

class PdfCropImageTest(BcaImageTestCase):
    def test_crop_success_metadata_and_audit(self):
        bbox = [0.1, 0.2, 0.6, 0.7]
        result = self.ok("pdf_crop_image", {
            "page": 2, "bbox": bbox, "dpi": 200, "dry_run": False,
        })
        expected_w, expected_h = _expected_px((400, 600), bbox, 200)
        self.assertEqual(result["asset"], "assets/crop_p002.png")
        self.assertEqual(result["out_name"], "crop_p002.png")
        self.assertEqual(result["conflict"], "none")
        self.assertTrue(result["asset"].startswith("assets/"))
        target = self.asset_path(result["asset"])
        self.assertTrue(target.is_file())
        self.assertEqual(target.resolve(), Path(result["asset_path"]).resolve())
        self.assertEqual(target.read_bytes()[:8], b"\x89PNG\r\n\x1a\n")
        self.assertEqual(result["width"], expected_w)
        self.assertEqual(result["height"], expected_h)
        self.assertEqual(result["page_px"][0]["page"], 2)
        self.assertEqual(result["page_px"][0]["width"], expected_w)
        self.assertAlmostEqual(result["bbox"][0], 0.1)
        self.assertFalse(result["bbox_clamped"])
        self.assertTrue(result["written"])
        self.assertFalse(result["dry_run"])
        self.assertIsNone(result["backup"])
        self.assertEqual(result["bytes"], target.stat().st_size)
        self.assertEqual(result["sha256"],
                         hashlib.sha256(target.read_bytes()).hexdigest())
        log = self.action_log()
        self.assertIn("pdf_crop_image", log)
        self.assertIn("crop_p002.png", log)
        self.assert_no_writes()

    def test_crop_default_dry_run_does_not_write(self):
        result = self.ok("pdf_crop_image", {
            "page": 1, "bbox": [0, 0, 0.5, 0.5],
        })
        self.assertTrue(result["dry_run"])
        self.assertFalse(result["written"])
        self.assertEqual(result["asset"], "assets/crop_p001.png")
        self.assertFalse((self.workdir / "assets").exists(), "dry_run 不应建目录")
        self.assertIsNone(result["bytes"])
        self.assertIsNone(result["sha256"])
        self.assertGreaterEqual(result["width"], 1)

    def test_crop_bbox_clamped(self):
        result = self.ok("pdf_crop_image", {
            "page": 1, "bbox": [-0.2, 0.1, 1.2, 0.6], "dpi": 100,
        })
        self.assertTrue(result["bbox_clamped"])
        self.assertEqual(result["bbox"], [0.0, 0.1, 1.0, 0.6])
        expected_w, expected_h = _expected_px((400, 600),
                                              [0.0, 0.1, 1.0, 0.6], 100)
        self.assertEqual((result["width"], result["height"]),
                         (expected_w, expected_h))
        self.assertTrue(any("clamp" in note for note in result["notes"]))

    def test_crop_rejects_invalid_bbox(self):
        for bbox in ([0.6, 0.2, 0.1, 0.7],       # x1 < x0
                     [0.1, 0.2, 0.3],             # 长度非 4
                     ["a", 0, 1, 1],              # 非数字
                     [float("nan"), 0, 1, 1],     # 非有限
                     None):
            with self.subTest(bbox=bbox):
                self.bad("pdf_crop_image", {
                    "page": 1, "bbox": bbox, "dpi": 100,
                })
        self.assertFalse((self.workdir / "assets").exists())

    def test_crop_rejects_page_out_of_range(self):
        for params in ({"page": 0, "bbox": [0, 0, 1, 1]},
                       {"page": 99, "bbox": [0, 0, 1, 1]},
                       {"pages": [1, 99], "bbox": [0, 0, 1, 1]},
                       {"page": 1, "pages": [1, 2], "bbox": [0, 0, 1, 1]}):
            with self.subTest(params=params):
                result = self.bad("pdf_crop_image", params)
                self.assertTrue(
                    "越界" in result["error"] or "只能给一个" in result["error"],
                    msg=result["error"])
        self.assertFalse((self.workdir / "assets").exists())

    def test_crop_rejects_bad_dpi(self):
        for dpi in (35, 401, 0, 200.5):
            with self.subTest(dpi=dpi):
                self.bad("pdf_crop_image", {
                    "page": 1, "bbox": [0, 0, 1, 1], "dpi": dpi,
                })

    def test_crop_multi_page_vertical_stitch(self):
        bbox = [0.0, 0.0, 1.0, 0.5]
        result = self.ok("pdf_crop_image", {
            "pages": [2, 3], "bbox": bbox, "dpi": 100, "gap": 10,
            "dry_run": False,
        })
        expected_w, expected_h = _expected_px((400, 600), bbox, 100)
        self.assertEqual(result["pages"], [2, 3])
        self.assertEqual(result["width"], expected_w)
        self.assertEqual(result["height"], expected_h * 2 + 10)
        self.assertEqual([item["page"] for item in result["page_px"]], [2, 3])
        self.assertEqual([item["width"] for item in result["page_px"]],
                         [expected_w, expected_w])
        target = self.asset_path(result["asset"])
        with Image.open(str(target)) as image:
            self.assertEqual(image.size, (expected_w, expected_h * 2 + 10))
        self.assertTrue(any("stitch" in note for note in result["notes"]))

    def test_crop_multi_page_width_mismatch_rejected(self):
        # p2=400pt 宽，p5=300pt 宽；同一归一化 bbox 渲染宽不同 -> 拒绝
        result = self.bad("pdf_crop_image", {
            "pages": [2, 5], "bbox": [0, 0, 1, 0.5], "dpi": 100,
            "dry_run": False,
        })
        self.assertIn("宽", result["error"])
        self.assertFalse((self.workdir / "assets").exists())

    def test_crop_conflict_auto_suffix_never_overwrites(self):
        first = self.ok("pdf_crop_image", {
            "page": 1, "bbox": [0, 0, 0.3, 0.3], "out_name": "fig",
            "dry_run": False,
        })
        self.assertEqual(first["asset"], "assets/fig.png")
        first_bytes = self.asset_path(first["asset"]).read_bytes()
        second = self.ok("pdf_crop_image", {
            "page": 2, "bbox": [0, 0, 0.3, 0.3], "out_name": "fig.png",
            "dry_run": False,
        })
        self.assertEqual(second["asset"], "assets/fig-2.png")
        self.assertEqual(second["conflict"], "suffixed")
        self.assertEqual(self.asset_path(first["asset"]).read_bytes(),
                         first_bytes, "既有资产不得被覆盖")

    def test_crop_out_name_validation(self):
        good = self.ok("pdf_crop_image", {
            "page": 1, "bbox": [0, 0, 0.5, 0.5], "out_name": "myfig",
        })
        self.assertEqual(good["asset"], "assets/myfig.png")
        for name in ("../escape.png", "sub/fig.png", "fig.jpg", ".."):
            with self.subTest(name=name):
                self.bad("pdf_crop_image", {
                    "page": 1, "bbox": [0, 0, 0.5, 0.5], "out_name": name,
                })

    def test_crop_tiny_region_rejected(self):
        result = self.bad("pdf_crop_image", {
            "page": 1, "bbox": [0, 0, 0.0001, 0.0001], "dpi": 36,
        })
        self.assertIn("过小", result["error"])


# ── popo_insert(mode=image)（原 popo_insert_image，2026-11-01 合并）────

class PopoInsertImageModeTest(BcaImageTestCase):
    def setUp(self):
        super().setUp()
        _write_png(self.workdir / "assets" / "fig.png", size=(120, 80))
        _write_png(self.workdir / "assets" / "fig2.png", size=(60, 40))

    def test_insert_image_dry_run_no_write(self):
        before = self.popo_bytes()
        result = self.ok("popo_insert", {"mode": "image", 
            "items": [{"page": 2, "asset": "assets/fig.png",
                       "bbox": [0.1, 0.6, 0.5, 0.9], "caption": "图 1",
                       "after_id": 2}],
            "evidence": "PDF p2 页图有图",
        })
        self.assertTrue(result["dry_run"])
        self.assertFalse(result["written"])
        self.assertEqual(len(result["inserted"]), 1)
        inserted = result["inserted"][0]
        self.assertEqual(inserted["new_id"], 5)      # fixture max id = 4
        self.assertEqual(inserted["caption_id"], 6)
        self.assertEqual(inserted["page"], 2)
        self.assertEqual(inserted["asset"], "assets/fig.png")
        self.assertEqual(inserted["width"], 120)
        self.assertEqual(inserted["anchor"],
                         {"kind": "after_id", "anchor_id": 2})
        self.assertIsNone(result["backup"])
        self.assertEqual(self.popo_bytes(), before)
        self.assert_no_writes()
        self.assertEqual(self.action_log(), "")

    def test_insert_image_preserves_unrelated_noninteger_block(self):
        blocks = self.read_popo()
        malformed = {"id": 76.5, "type": "title", "content": "旧合成部标题",
                     "page": 2, "level": 1, "source_id": None, "source_label": None,
                     "bbox": [0, 0, 1, 0.05], "contd": -1}
        blocks.insert(1, malformed)
        _write_json(self.workdir / "popo_blocks.json", blocks)
        self.ctx.invalidate()
        result = self.ok("popo_insert", {"mode": "image",
            "items": [{"page": 2, "asset": "assets/fig.png",
                       "bbox": [0.1, 0.6, 0.5, 0.9], "after_id": 2}],
            "evidence": "真实页图证明待插图存在；无关异常块原样保留",
            "dry_run": False})
        self.assertTrue(result["written"])
        current = self.read_popo()
        self.assertIn(malformed, current)
        self.assertTrue(any(block.get("type") == "image" and block.get("asset") == "assets/fig.png"
                            for block in current))

    def test_insert_image_rejects_noninteger_anchor_without_writes(self):
        blocks = self.read_popo()
        blocks.insert(1, {"id": 76.5, "type": "title", "content": "旧合成部标题",
                          "page": 2, "level": 1, "source_id": None, "source_label": None,
                          "bbox": [0, 0, 1, 0.05], "contd": -1})
        _write_json(self.workdir / "popo_blocks.json", blocks)
        self.ctx.invalidate()
        before = self.popo_bytes()
        result = self.bad("popo_insert", {"mode": "image",
            "items": [{"page": 2, "asset": "assets/fig.png",
                       "bbox": [0.1, 0.6, 0.5, 0.9], "after_id": 76.5}],
            "evidence": "非整数锚点不得作为合法插入目标",
            "dry_run": False})
        self.assertIn("整数", result["error"])
        self.assertEqual(self.popo_bytes(), before)
        self.assert_no_writes()

    def test_insert_image_write_creates_blocks_backup_audit(self):
        result = self.ok("popo_insert", {"mode": "image", 
            "items": [{"page": 2, "asset": "assets/fig.png",
                       "bbox": [0.1, 0.6, 0.5, 0.9], "caption": "图 1 测试",
                       "after_id": 2}],
            "evidence": "PDF p2 页图核对：确有整页图",
            "reason": "恢复 OCR 丢失的图片块",
            "dry_run": False,
        })
        self.assertTrue(result["written"])
        self.assertIsNotNone(result["backup"])
        snapshot_dir = self.backups_dir() / result["backup"]
        self.assertTrue((snapshot_dir / "manifest.json").is_file())
        manifest = _read_json(snapshot_dir / "manifest.json")
        self.assertEqual([entry["name"] for entry in manifest["files"]],
                         ["popo_blocks.json"])

        blocks = self.read_popo()
        self.assertEqual([block["id"] for block in blocks], [1, 2, 5, 6, 3, 4])
        image_block = next(block for block in blocks if block["id"] == 5)
        self.assertEqual(image_block["type"], "image")
        self.assertIsNone(image_block["content"])
        self.assertEqual(image_block["asset"], "assets/fig.png")
        self.assertEqual(image_block["page"], 2)
        self.assertEqual(image_block["bbox"], [0.1, 0.6, 0.5, 0.9])
        self.assertEqual(image_block["source_label"], "bca_insert_image")
        self.assertEqual(image_block["level"], -1)
        self.assertEqual(image_block["image"], -1)
        self.assertIn("bca_insert_image", image_block["source_id"])

        caption_block = next(block for block in blocks if block["id"] == 6)
        self.assertEqual(caption_block["type"], "image_caption")
        self.assertEqual(caption_block["content"], "图 1 测试")
        self.assertEqual(caption_block["image"], 5)
        self.assertEqual(caption_block["page"], 2)
        self.assertIsNone(caption_block["bbox"])

        log = self.action_log()
        self.assertIn('"tool": "popo_insert"', log)
        self.assertIn('"mode": "image"', log)
        self.assertIn("恢复 OCR 丢失的图片块", log)
        self.assertIn("assets/fig.png", log)

    def test_insert_image_positions_start_end(self):
        params = {
            "items": [
                {"page": 2, "asset": "assets/fig.png",
                 "bbox": [0.1, 0.6, 0.5, 0.9], "position": "start"},
                {"page": 3, "asset": "assets/fig2.png",
                 "bbox": [0.1, 0.1, 0.4, 0.4], "position": "end"},
            ],
            "evidence": "页图证据",
            "dry_run": False,
        }
        result = self.ok("popo_insert", dict(params, mode="image"))
        self.assertTrue(result["written"])
        blocks = self.read_popo()
        # page2 的块从下标 1 开始 -> before 插在 id=1 之后；page3 end -> 追加在 id=4 后
        self.assertEqual([block["id"] for block in blocks], [1, 5, 2, 3, 4, 6])
        self.assertEqual(blocks[1]["page"], 2)   # page2 首块之前
        self.assertEqual(blocks[-1]["page"], 3)  # page3 末块之后

    def test_insert_image_asset_must_stay_inside_workdir(self):
        before = self.popo_bytes()
        outside = self.base / "outside.png"
        _write_png(outside)
        cases = ("../outside.png", str(outside),
                 "assets/missing.png", "assets")
        for asset in cases:
            with self.subTest(asset=asset):
                self.bad("popo_insert", {"mode": "image", 
                    "items": [{"page": 2, "asset": asset,
                               "bbox": [0, 0, 0.5, 0.5]}],
                    "evidence": "x",
                })
        notes = self.workdir / "notes.txt"
        notes.write_text("not an image", encoding="utf-8")
        result = self.bad("popo_insert", {"mode": "image", 
            "items": [{"page": 2, "asset": "notes.txt",
                       "bbox": [0, 0, 0.5, 0.5]}],
            "evidence": "x",
        })
        self.assertIn("图片", result["error"])
        self.assertEqual(self.popo_bytes(), before)

    def test_insert_image_all_or_nothing_on_bad_item(self):
        before = self.popo_bytes()
        result = self.bad("popo_insert", {"mode": "image", 
            "items": [
                {"page": 2, "asset": "assets/fig.png",
                 "bbox": [0.1, 0.6, 0.5, 0.9]},
                {"page": 2, "asset": "assets/fig2.png",
                 "bbox": [0.5, 0.5, 0.2, 0.9]},   # 非法 bbox
            ],
            "evidence": "x",
            "dry_run": False,
        })
        self.assertIn("校验失败", result["error"])
        self.assertEqual(self.popo_bytes(), before)
        self.assert_no_writes()

    def test_insert_image_validation_errors(self):
        good_item = {"page": 2, "asset": "assets/fig.png",
                     "bbox": [0.1, 0.6, 0.5, 0.9]}
        cases = [
            [],
            [dict(good_item, page=99)],
            [dict(good_item, unknown_field=1)],
            [dict(good_item, bbox=[0.5, 0.5, 0.2, 0.8])],
            [dict(good_item, bbox=[0.1, 0.1, 1.1, 0.5])],
            [dict(good_item, before_id=999)],
            [dict(good_item, before_id=4)],           # 第 3 页块，与 page=2 不同页
            [dict(good_item, before_id=2, after_id=3)],
            [dict(good_item, position="middle")],
            [dict(good_item, caption=123)],
            [dict(good_item, bbox=None)],
        ]
        for items in cases:
            with self.subTest(items=items):
                self.bad("popo_insert", {"mode": "image", 
                    "items": items, "evidence": "x",
                })
        self.bad("popo_insert", {"mode": "image", "items": [good_item]})  # 缺 evidence
        self.assertEqual([block["id"] for block in self.read_popo()],
                         [1, 2, 3, 4])
        self.assert_no_writes()

    def test_insert_image_deduplicates_same_asset_bbox(self):
        params = {
            "items": [
                {"page": 2, "asset": "assets/fig.png",
                 "bbox": [0.1, 0.6, 0.5, 0.9]},
                {"page": 2, "asset": "assets/fig.png",
                 "bbox": [0.1, 0.6, 0.5, 0.9]},
            ],
            "evidence": "页图证据",
            "dry_run": False,
        }
        result = self.ok("popo_insert", dict(params, mode="image"))
        self.assertTrue(result["written"])
        self.assertEqual(len(result["inserted"]), 1)
        self.assertEqual(len(result["skipped"]), 1)
        self.assertEqual(result["skipped"][0]["reason"],
                         "duplicate_asset_on_page")
        count_after_first = len(self.snapshot_dirs())
        self.assertEqual(count_after_first, 1)

        again = self.ok("popo_insert", dict(params, mode="image"))
        self.assertFalse(again["written"])
        self.assertEqual(again["inserted"], [])
        self.assertIn("去重", again["note"])
        self.assertEqual(len(self.snapshot_dirs()), count_after_first,
                         "全部去重跳过时不应再拍快照")

    def test_insert_image_same_asset_different_bbox_allowed(self):
        result = self.ok("popo_insert", {"mode": "image", 
            "items": [
                {"page": 2, "asset": "assets/fig.png",
                 "bbox": [0.1, 0.6, 0.5, 0.9]},
                {"page": 2, "asset": "assets/fig.png",
                 "bbox": [0.1, 0.1, 0.5, 0.4]},
            ],
            "evidence": "页图证据",
            "dry_run": False,
        })
        self.assertEqual(len(result["inserted"]), 2)
        self.assertEqual(result["skipped"], [])

    def test_crop_then_insert_image_integration(self):
        cropped = self.ok("pdf_crop_image", {
            "page": 2, "bbox": [0.05, 0.55, 0.95, 0.95], "dpi": 150,
            "out_name": "izuno_p2_portrait.png", "dry_run": False,
        })
        inserted = self.ok("popo_insert", {"mode": "image", 
            "items": [{"page": 2, "asset": cropped["asset"],
                       "bbox": [0.05, 0.55, 0.95, 0.95],
                       "caption": "伊豆の踊子 肖像", "position": "start"}],
            "evidence": "PDF p2 页图上半部确有整页肖像",
            "reason": "恢复 Stage1 丢失的 image 块",
            "dry_run": False,
        })
        self.assertTrue(inserted["written"])
        blocks = self.read_popo()
        image_block = next(block for block in blocks
                           if block["type"] == "image")
        self.assertEqual(image_block["asset"], cropped["asset"])
        self.assertEqual(image_block["page"], 2)
        self.assertTrue(self.asset_path(image_block["asset"]).is_file())

    def test_legacy_name_removed_and_mode_default_is_stage1(self):
        """2026-11-01 合并：popo_insert_image 旧名消失；不传 mode 默认 stage1。"""
        result = self.bad("popo_insert_image", {
            "items": [{"page": 2, "asset": "assets/fig.png",
                       "bbox": [0.1, 0.6, 0.5, 0.9]}],
            "evidence": "x",
        })
        self.assertIn("未知工具", result["error"])
        # image 形态的 items 在默认 stage1 模式下不合法（缺 stage1_idx）；
        # stage1 分支仍按旧契约必填 reason（registry 层 required=False 是为了兼容 image 模式）。
        default_mode = self.bad("popo_insert", {
            "items": [{"page": 2, "asset": "assets/fig.png",
                       "bbox": [0.1, 0.6, 0.5, 0.9]}],
            "evidence": "x",
        })
        self.assertIn("缺少必填参数: reason", default_mode["error"])
        default_mode = self.bad("popo_insert", {
            "items": [{"page": 2, "asset": "assets/fig.png",
                       "bbox": [0.1, 0.6, 0.5, 0.9]}],
            "evidence": "x", "reason": "x",
        })
        self.assertIn("stage1_idx", default_mode["error"])
        self.bad("popo_insert", {"mode": "bogus", "items": [], "evidence": "x"})
        self.assertEqual([block["id"] for block in self.read_popo()],
                         [1, 2, 3, 4])


class PopoInsertImageEmptyMatterPageTest(BcaImageTestCase):
    def setUp(self):
        super().setUp()
        _write_png(self.workdir / "assets" / "fig.png", size=(120, 80))

    def prepare_page(self, target=2, keep=True, noise=None, monotonic=True):
        blocks = _popo_blocks()
        if target == 1:
            blocks = [block for block in blocks if block["page"] != 1]
        else:
            blocks = [block for block in blocks if block["page"] != 2]
        if not monotonic:
            blocks.reverse()
        _write_json(self.workdir / "popo_blocks.json", blocks)
        structure = _structure()
        matter = {"type": "endpaper", "label": "环衬", "page_start": target,
                  "page_end": target, "keep": keep}
        if keep is not None:
            structure["back_matter" if target == 2 else "front_matter"] = [matter]
        structure["noise_ranges"] = noise or []
        _write_json(self.workdir / "structure.json", structure)
        self.ctx.invalidate()

    def params(self, page=2, position="end"):
        return {"mode": "image", "items": [{"page": page, "asset": "assets/fig.png",
                "bbox": [0.2, 0.1, 0.8, 0.9], "position": position}],
                "evidence": "真实页图证明保留页存在视觉来源"}

    def test_empty_kept_matter_page_dry_run_preserves_source(self):
        self.prepare_page()
        before = self.popo_bytes()
        result = self.ok("popo_insert", self.params())
        self.assertTrue(result["dry_run"])
        self.assertFalse(result["written"])
        self.assertEqual(result["inserted"][0]["page"], 2)
        self.assertEqual(result["inserted"][0]["anchor"], {"kind": "end", "anchor_id": None})
        self.assertEqual(self.popo_bytes(), before)
        self.assert_no_writes()

    def test_empty_kept_matter_page_insert_preserves_page_order(self):
        self.prepare_page()
        result = self.ok("popo_insert", dict(self.params(), dry_run=False))
        self.assertTrue(result["written"])
        blocks = self.read_popo()
        self.assertEqual([block["id"] for block in blocks], [1, 5, 4])
        self.assertEqual([block["page"] for block in blocks], [1, 2, 3])
        inserted = blocks[1]
        self.assertEqual(inserted["source_label"], "bca_insert_image")
        self.assertEqual(inserted["source_id"], "baci:bca_insert_image:p2:i0")
        self.assertIsNone(inserted["content"])
        self.assertEqual(len(self.snapshot_dirs()), 1)

    def test_empty_page_without_previous_block_inserts_before_next(self):
        self.prepare_page(target=1)
        result = self.ok("popo_insert", dict(self.params(page=1, position="start"), dry_run=False))
        self.assertTrue(result["written"])
        blocks = self.read_popo()
        self.assertEqual([block["id"] for block in blocks], [5, 2, 3, 4])
        self.assertEqual([block["page"] for block in blocks], [1, 2, 2, 3])
        self.assertEqual(result["inserted"][0]["anchor"], {"kind": "start", "anchor_id": None})

    def test_empty_page_rejects_unkept_noise_or_nonmonotonic_sources(self):
        cases = [
            {"keep": False},
            {"noise": [{"type": "blank_page", "pages": [2]}]},
            {"monotonic": False},
            {"keep": None},
        ]
        for case in cases:
            with self.subTest(case=case):
                self.prepare_page(**case)
                before = self.popo_bytes()
                self.bad("popo_insert", dict(self.params(), dry_run=False))
                self.assertEqual(self.popo_bytes(), before)
                self.assert_no_writes()


if __name__ == "__main__":
    unittest.main(verbosity=2)
