"""tests/test_bca_export_tools.py — 写工具层：popo_update(op=unescape) + render_outputs。

第 5 场工具治理后：
- popo_unescape 降级为 popo_update(op="unescape")：保守机械反转义 MinerU 工件
  （'\\$' -> '$'、'\\_' -> '_'），no_escape / ambiguous_math / field_missing 跳过；
- refresh_exports 合并进 render_outputs(formats=["md","tex"])：md/tex 与当前
  structure/popo 同口径重导出，旧目录归档、二次刷新、失败保留旧目录、md_split 布局。
  （本文件 helper ok_export/bad_export 返回旧 refresh_exports 契约的 exports 子树。）

全部 tempfile 合成小书，只写临时目录；不碰 _regress 真实 run 产物。

运行：.venv/Scripts/python.exe tests/test_bca_export_tools.py
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

import bca.render_tools  # noqa: F401,E402  —— import 触发 render_outputs 注册
import bca.export_tools  # noqa: F401,E402
from bca.context import BcaContext  # noqa: E402
from bca.registry import call_tool  # noqa: E402

try:
    import fitz  # PyMuPDF：造小 PDF（封面提取用例）
except ImportError:  # pragma: no cover
    fitz = None


BOOK = "baci"
TITLE = "测试小书"


# ── 合成小书 fixture（与 test_bca_mutate_tools.py 同口径） ──────

def _structure():
    return {
        "engine": "popo",
        "metadata": {"title": TITLE, "authors": ["测试作者"], "translator": None,
                     "publisher": None, "language": "zh"},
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
            "source_id": "{}:{}".format(BOOK, block_id),
            "title_level": 1 if level > 0 else 0,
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
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2),
                    encoding="utf-8")


def _read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _make_pdf(path, pages=3):
    doc = fitz.open()
    for i in range(pages):
        page = doc.new_page()
        page.insert_text((72, 72), "synthetic page {} sample text".format(i + 1))
    doc.save(str(path))
    doc.close()


class ExportToolTestCase(unittest.TestCase):
    """公共 fixture：临时目录里的合成小书（engine=popo + paddleocr 缓存）。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="bca-export-")
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name)
        self.workdir = self.base / BOOK
        engine_dir = self.workdir / "paddleocr"
        (engine_dir / "images").mkdir(parents=True)
        _write_json(self.workdir / "structure.json", _structure())
        _write_json(self.workdir / "popo_blocks.json", _popo_blocks())
        _write_json(engine_dir / (BOOK + "_content_list.json"), _content_list())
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

    # ── 合并工具 helper（返回旧工具契约 payload）──

    def ok_unescape(self, params=None, ctx=None):
        payload = {"op": "unescape"}
        payload.update(params or {})
        return self.ok("popo_update", payload, ctx)

    def bad_unescape(self, params=None, ctx=None):
        payload = {"op": "unescape"}
        payload.update(params or {})
        return self.bad("popo_update", payload, ctx)

    def call_export(self, params=None, ctx=None):
        payload = dict(params or {})
        payload.setdefault("formats", ["md", "tex"])
        return self.call("render_outputs", payload, ctx)

    def ok_export(self, params=None, ctx=None):
        result = self.call_export(params, ctx)
        self.assertTrue(result.get("ok"), msg="工具失败: {}".format(result))
        return result["exports"]

    def bad_export(self, params=None, ctx=None):
        result = self.call_export(params, ctx)
        self.assertFalse(result.get("ok"), msg="本应失败却成功: {}".format(result))
        return result

    # ── 文件助手 ──

    def read_popo(self):
        return _read_json(self.workdir / "popo_blocks.json")

    def write_popo(self, blocks):
        _write_json(self.workdir / "popo_blocks.json", blocks)

    def popo_bytes(self):
        return (self.workdir / "popo_blocks.json").read_bytes()

    def make_old_export_dirs(self):
        md = self.workdir / "md"
        (md / "images").mkdir(parents=True, exist_ok=True)
        (md / "旧书.md").write_text("STALE MD", encoding="utf-8")
        (md / "images" / "cover.jpg").write_bytes(b"FAKE COVER")
        tex = self.workdir / "tex"
        (tex / "images").mkdir(parents=True, exist_ok=True)
        (tex / "旧书.tex").write_text("STALE TEX", encoding="utf-8")
        (tex / "images" / "cover.jpg").write_bytes(b"FAKE COVER")
        return md, tex


# ── popo_unescape ──────────────────────────────────────────────

class PopoUnescapeTest(ExportToolTestCase):
    @staticmethod
    def _block(block_id, content, page):
        return {
            "id": block_id, "type": "text", "content": content,
            "bbox": [0, 0, 1, 1], "source_label": "text",
            "source_id": "{}:{}".format(BOOK, block_id), "title_level": 0,
            "page": page, "contd": -1, "level": -1, "image": -1,
        }

    def setUp(self):
        super().setUp()
        self.write_popo([
            self._block(1, "I sold my discs for 30 rand, around \\$3.", 269),
            self._block(2, "He said he knew somebody who \\_”", 309),
            self._block(3, "plain text with no escape", 1),
            self._block(4, "inline math $x + 1$ and price \\$5", 2),
            self._block(5, "only \\$5 left", 3),
        ])

    def test_dry_run_changes_and_skips(self):
        before = self.popo_bytes()
        result = self.ok_unescape({
            "reason": "反转义 MinerU 工件",
            "evidence": "mineru markdown 原样写着 \\$3 / \\_",
        })
        self.assertTrue(result["dry_run"])
        self.assertFalse(result["written"])
        changes = {(c["id"], c["field"]): c for c in result["changes"]}
        self.assertEqual(set(changes), {(1, "content"), (2, "content"),
                                        (5, "content")})
        self.assertEqual(changes[(5, "content")]["before"], "only \\$5 left")
        self.assertEqual(changes[(5, "content")]["after"], "only $5 left")
        self.assertIn("around $3.", changes[(1, "content")]["after"])
        self.assertNotIn("\\$", changes[(1, "content")]["after"])
        self.assertIn("_”", changes[(2, "content")]["after"])
        skipped = {(s["id"], s["field"]): s["reason"]
                   for s in result["skipped"]}
        self.assertEqual(skipped[(3, "content")], "no_escape")
        self.assertEqual(skipped[(4, "content")], "ambiguous_math")
        self.assertEqual(result["skipped_total"], 2)
        self.assertFalse(result["skipped_truncated"])
        self.assertEqual(self.popo_bytes(), before)
        self.assertFalse((self.base / "backups").exists())

    def test_write_creates_backup_and_only_touches_safe_fields(self):
        result = self.ok_unescape({
            "reason": "反转义 MinerU 工件",
            "evidence": "mineru markdown 原样写着 \\$3 / \\_",
            "dry_run": False,
        })
        self.assertTrue(result["written"])
        self.assertIsNotNone(result["backup"])
        snapshot_dir = self.base / "backups" / result["backup"]
        self.assertTrue((snapshot_dir / "manifest.json").is_file())
        blocks = {b["id"]: b for b in self.read_popo()}
        self.assertNotIn("\\$", blocks[1]["content"])
        self.assertIn("$3", blocks[1]["content"])
        self.assertNotIn("\\_", blocks[2]["content"])
        self.assertEqual(blocks[3]["content"], "plain text with no escape")
        self.assertIn("\\$5", blocks[4]["content"])   # ambiguous -> 未动
        log = (self.base / "bca_actions.jsonl").read_text(encoding="utf-8")
        self.assertIn("popo_update", log)

    def test_ids_filter(self):
        result = self.ok_unescape({
            "ids": [1, 3],
            "reason": "只处理指定块",
            "evidence": "测试",
        })
        self.assertEqual([c["id"] for c in result["changes"]], [1])
        self.assertEqual([(s["id"], s["reason"]) for s in result["skipped"]],
                         [(3, "no_escape")])

    def test_fields_with_missing_field(self):
        result = self.ok_unescape({
            "fields": ["content", "no_such_field"],
            "reason": "多字段扫描",
            "evidence": "测试",
        })
        self.assertEqual([c["id"] for c in result["changes"]], [1, 2, 5])
        missing = [s for s in result["skipped"]
                   if s["field"] == "no_such_field"]
        self.assertEqual(len(missing), 5)
        self.assertTrue(all(s["reason"] == "field_missing" for s in missing))

    def test_skipped_list_summarized_for_large_scan(self):
        blocks = [self._block(i, "plain text {}".format(i), 1)
                  for i in range(1, 400)]
        blocks.append(self._block(400, "inline math $x$ and price \\$5", 2))
        self.write_popo(blocks)
        result = self.ok_unescape({
            "reason": "大范围扫描",
            "evidence": "测试：no_escape 折叠成计数",
        })
        self.assertEqual(result["changes"], [])
        self.assertEqual(result["skipped_total"], 400)
        self.assertEqual(result["skipped_counts"],
                         {"no_escape": 399, "ambiguous_math": 1})
        self.assertTrue(result["skipped_truncated"])
        self.assertEqual(len(result["skipped"]), 300)
        # 非 no_escape 明细优先保留；靠后的 no_escape 明细允许截掉
        self.assertTrue(any(s["reason"] == "ambiguous_math"
                            for s in result["skipped"]))
        self.assertFalse(any(s["id"] == 399 for s in result["skipped"]))

    def test_no_safe_changes_does_not_write(self):
        before = self.popo_bytes()
        result = self.ok_unescape({
            "ids": [3, 4],
            "reason": "只有不安全/无工件字段",
            "evidence": "测试",
            "dry_run": False,
        })
        self.assertFalse(result["written"])
        self.assertIsNone(result["backup"])
        self.assertEqual(result["changes"], [])
        self.assertEqual(self.popo_bytes(), before)
        self.assertFalse((self.base / "backups").exists())

    def test_unknown_id_rejected(self):
        before = self.popo_bytes()
        result = self.bad_unescape({
            "ids": [1, 999],
            "reason": "包含不存在的块",
            "evidence": "测试",
        })
        self.assertIn("999", result["error"])
        self.assertEqual(self.popo_bytes(), before)

    def test_required_params(self):
        self.bad_unescape({"evidence": "测试"})
        self.bad_unescape({"reason": "测试"})


# ── refresh_exports ────────────────────────────────────────────

class RefreshExportsTest(ExportToolTestCase):
    def test_dry_run_reports_state_no_write(self):
        md, tex = self.make_old_export_dirs()
        before_md = (md / "旧书.md").read_bytes()
        result = self.ok_export({})
        self.assertTrue(result["dry_run"])
        self.assertEqual(result["formats"], ["md", "tex"])
        self.assertEqual(result["book"], TITLE)
        self.assertEqual(result["engine"], "popo")
        self.assertTrue(result["existing"]["md"]["exists"])
        md_names = [entry["name"] for entry in result["existing"]["md"]["entries"]]
        self.assertIn("旧书.md", md_names)
        self.assertEqual(result["expected"],
                         {"md": TITLE + ".md", "tex": TITLE + ".tex"})
        self.assertEqual(result["produced"], {})
        self.assertIsNone(result["archived"])
        self.assertIsNone(result["backup"])
        # 封面：旧 md/images/cover.jpg 可复用（dry_run 不落盘）
        self.assertEqual(result["would_provide_cover"], "existing_md")
        self.assertEqual(result["cover"], {"provided": False, "source": None})
        # 不写盘
        self.assertFalse((self.base / "archive").exists())
        self.assertFalse((self.base / "backups").exists())
        self.assertEqual((md / "旧书.md").read_bytes(), before_md)
        self.assertFalse((self.workdir / (TITLE + ".md")).exists())
        self.assertFalse((self.workdir / (TITLE + ".tex")).exists())
        self.assertFalse((self.workdir / "cover.jpg").exists())

    def test_refresh_writes_md_tex_and_archives_old(self):
        md, tex = self.make_old_export_dirs()
        result = self.ok_export({"dry_run": False})
        self.assertFalse(result["dry_run"])
        self.assertTrue(result["written"])

        archived = Path(result["archived"])
        self.assertTrue(archived.is_dir())
        self.assertEqual((archived / "md" / "旧书.md").read_text(
            encoding="utf-8"), "STALE MD")
        self.assertEqual((archived / "tex" / "旧书.tex").read_text(
            encoding="utf-8"), "STALE TEX")

        new_md = self.workdir / "md" / (TITLE + ".md")
        self.assertTrue(new_md.is_file())
        md_text = new_md.read_text(encoding="utf-8")
        self.assertIn("# " + TITLE, md_text)
        self.assertIn("第一章 开始", md_text)
        self.assertNotIn("STALE", md_text)
        new_tex = self.workdir / "tex" / (TITLE + ".tex")
        self.assertTrue(new_tex.is_file())
        tex_text = new_tex.read_text(encoding="utf-8")
        self.assertIn("\\begin{document}", tex_text)
        # 封面行：md 有 ![封面](images/cover.jpg)，tex 有 includegraphics
        self.assertIn("![封面](images/cover.jpg)", md_text)
        self.assertIn("images/cover.jpg", tex_text)
        self.assertEqual(result["cover"],
                         {"provided": True, "source": "existing_md"})
        # 临时根级 cover.jpg 导出后已清理
        self.assertFalse((self.workdir / "cover.jpg").exists())

        # 产物路径指向交付布局
        self.assertEqual([Path(p) for p in result["produced"]["md"]], [new_md])
        self.assertEqual([Path(p) for p in result["produced"]["tex"]], [new_tex])

        # images 复制 + 旧封面回填
        md_cover = self.workdir / "md" / "images" / "cover.jpg"
        tex_cover = self.workdir / "tex" / "images" / "cover.jpg"
        self.assertTrue(md_cover.is_file())
        self.assertTrue(tex_cover.is_file())
        self.assertEqual(md_cover.read_bytes(), b"FAKE COVER")
        self.assertEqual(tex_cover.read_bytes(), b"FAKE COVER")

        # 快照 + 日志 + 根级清理
        snapshot_dir = self.base / "backups" / result["backup"]
        self.assertTrue((snapshot_dir / "manifest.json").is_file())
        self.assertIsInstance(result["log_tail"], list)
        self.assertTrue(result["log_tail"])
        self.assertEqual(sorted(p.name for p in self.workdir.glob("*.md")), [])
        self.assertEqual(sorted(p.name for p in self.workdir.glob("*.tex")), [])
        self.assertFalse((self.workdir / "images").exists())
        log = (self.base / "bca_actions.jsonl").read_text(encoding="utf-8")
        self.assertIn("refresh_exports", log)

    def test_second_refresh_archives_previous_output(self):
        self.make_old_export_dirs()
        first = self.ok_export({"dry_run": False})
        first_md = Path(first["produced"]["md"][0])
        first_md_bytes = first_md.read_bytes()
        second = self.ok_export({"dry_run": False})
        self.assertNotEqual(first["archived"], second["archived"])
        archived_previous = Path(second["archived"]) / "md" / first_md.name
        self.assertTrue(archived_previous.is_file())
        self.assertEqual(archived_previous.read_bytes(), first_md_bytes)
        archive_dirs = sorted((self.base / "archive").glob("exports_*"))
        self.assertEqual(len(archive_dirs), 2)
        self.assertEqual(len(list((self.workdir / "md").glob("*.md"))), 1)

    def test_formats_md_only_leaves_tex(self):
        md, tex = self.make_old_export_dirs()
        result = self.ok_export({"formats": ["md"],
                                             "dry_run": False})
        self.assertEqual(result["formats"], ["md"])
        md_file = self.workdir / "md" / (TITLE + ".md")
        self.assertTrue(md_file.is_file())
        self.assertIn("![封面](images/cover.jpg)",
                      md_file.read_text(encoding="utf-8"))
        self.assertFalse((self.workdir / "cover.jpg").exists())
        self.assertEqual((tex / "旧书.tex").read_text(encoding="utf-8"),
                         "STALE TEX")
        archived = Path(result["archived"])
        self.assertTrue((archived / "md").is_dir())
        self.assertFalse((archived / "tex").exists())
        self.assertNotIn("tex", result["produced"])

    def test_md_split_layout(self):
        self.ok_export({"formats": ["md"], "md_split": True,
                                    "dry_run": False})
        md_dir = self.workdir / "md"
        self.assertTrue((md_dir / "index.md").is_file())
        self.assertTrue((md_dir / "chapters").is_dir())
        chapters = list((md_dir / "chapters").glob("*.md"))
        self.assertGreaterEqual(len(chapters), 1)
        self.assertIn(TITLE, (md_dir / "index.md").read_text(encoding="utf-8"))

    def test_export_failure_keeps_old_dirs(self):
        md, tex = self.make_old_export_dirs()
        # 合法 structure + 损坏 popo -> 导出阶段才失败（归档已做）
        (self.workdir / "popo_blocks.json").write_text(
            "{ this is not json", encoding="utf-8")
        result = self.bad_export({"dry_run": False})
        self.assertIn("导出失败", result["error"])
        self.assertIn("归档", result["error"])
        self.assertEqual((md / "旧书.md").read_text(encoding="utf-8"),
                         "STALE MD")
        self.assertEqual((tex / "旧书.tex").read_text(encoding="utf-8"),
                         "STALE TEX")
        archive_dirs = sorted((self.base / "archive").glob("exports_*"))
        self.assertEqual(len(archive_dirs), 1)
        self.assertTrue((archive_dirs[0] / "md" / "旧书.md").is_file())
        self.assertTrue((archive_dirs[0] / "tex" / "旧书.tex").is_file())
        # 失败路径也要清掉临时根级 cover.jpg（失败方向=不添乱）
        self.assertFalse((self.workdir / "cover.jpg").exists())

    def test_cover_from_pdf_when_no_old_dirs(self):
        if fitz is None:  # pragma: no cover
            self.skipTest("PyMuPDF 不可用")
        pdf = self.base / "source.pdf"
        _make_pdf(pdf)
        ctx = BcaContext(self.workdir, run_dir=self.base, pdf_path=str(pdf))
        dry = self.ok_export({"formats": ["md"]}, ctx)
        self.assertEqual(dry["would_provide_cover"], "pdf")
        self.assertFalse((self.workdir / "cover.jpg").exists())
        result = self.ok_export({"formats": ["md"],
                                             "dry_run": False}, ctx)
        self.assertEqual(result["cover"], {"provided": True, "source": "pdf"})
        md_file = self.workdir / "md" / (TITLE + ".md")
        self.assertTrue(md_file.is_file())
        self.assertIn("![封面](images/cover.jpg)",
                      md_file.read_text(encoding="utf-8"))
        self.assertTrue((self.workdir / "md" / "images" / "cover.jpg").is_file())
        self.assertFalse((self.workdir / "cover.jpg").exists())

    def test_no_cover_source_still_succeeds_with_note(self):
        # 无旧 md/tex 封面、ctx 无真值 PDF -> 不猜，继续导出但 note 说明
        dry = self.ok_export({})
        self.assertIsNone(dry["would_provide_cover"])
        self.assertIn("封面", dry.get("note", ""))
        self.assertFalse((self.workdir / "cover.jpg").exists())

        result = self.ok_export({"dry_run": False})
        self.assertTrue(result["written"])
        self.assertEqual(result["cover"], {"provided": False, "source": None})
        self.assertIn("封面", result.get("note", ""))
        md_text = (self.workdir / "md" / (TITLE + ".md")).read_text(
            encoding="utf-8")
        self.assertNotIn("![封面]", md_text)
        tex_text = (self.workdir / "tex" / (TITLE + ".tex")).read_text(
            encoding="utf-8")
        self.assertNotIn("images/cover.jpg", tex_text)
        self.assertFalse((self.workdir / "cover.jpg").exists())

    def test_invalid_params(self):
        self.bad_export({"formats": ["pdf"]})       # 未知格式（epub 现在也是合法 formats）
        self.bad_export({"formats": []})
        self.bad_export({"md_dialect": "no_such_dialect"})
        self.bad_export({"export_lang": "xx"})
        self.bad_export({"dry_run": "yes-please"})
        # 参数与 formats 不匹配也要拒绝（未知/无关参数一律拒绝）
        result = self.call("render_outputs", {"formats": ["md"], "tex_full": True})
        self.assertFalse(result["ok"])
        self.assertIn("tex_full", result["error"])

    def test_render_outputs_one_call_epub_md_tex(self):
        """一次调用先 EPUB 后 md/tex：三格式同口径产出（防 md/tex 过期）。"""
        result = self.call("render_outputs",
                           {"formats": ["epub", "md", "tex"], "dry_run": False})
        self.assertTrue(result.get("ok"), result)
        self.assertEqual(result["formats"], ["epub", "md", "tex"])
        self.assertTrue(result["written"])
        self.assertEqual(set(result["produced"]), {"epub", "md", "tex"})
        epub_path = Path(result["produced"]["epub"][0])
        self.assertTrue(epub_path.is_file())
        self.assertEqual(epub_path.parent, self.workdir / "epub")
        self.assertIsNotNone(result["exports"])
        self.assertTrue((self.workdir / "md" / (TITLE + ".md")).is_file())
        self.assertTrue((self.workdir / "tex" / (TITLE + ".tex")).is_file())
        log = (self.base / "bca_actions.jsonl").read_text(encoding="utf-8")
        self.assertIn("render_epub", log)
        self.assertIn("refresh_exports", log)
        self.assertIn("render_outputs", log)


if __name__ == "__main__":
    unittest.main(verbosity=2)
