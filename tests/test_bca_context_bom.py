# -*- coding: utf-8 -*-
"""bca.context.read_json / BcaContext 对 UTF-8 BOM 的容忍（2026-10-31）。

背景：_regress/agent-runs/bca-b-001/run_hanyu/bca_session.json 带 BOM，
未显式传 --pdf 的 BCA 调用会在读 session 时 JSON 解析失败（image-cap task-9 实测）。
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from bca.context import BcaContext, read_json  # noqa: E402


class BomToleranceTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def _write_bom_json(self, path, data):
        text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8-sig")

    def test_read_json_accepts_bom(self):
        path = self.root / "x.json"
        self._write_bom_json(path, {"pdf": "a.pdf"})
        self.assertEqual(read_json(path), {"pdf": "a.pdf"})

    def test_context_loads_session_with_bom(self):
        workdir = self.root / "book"
        workdir.mkdir()
        (workdir / "structure.json").write_text("{}", encoding="utf-8")
        (workdir / "popo_blocks.json").write_text("[]", encoding="utf-8")
        run_dir = self.root / "run"
        pdf = self.root / "book.pdf"
        pdf.write_bytes(b"%PDF-1.4\n")
        self._write_bom_json(run_dir / "bca_session.json", {"pdf": str(pdf)})
        ctx = BcaContext(workdir, run_dir)
        self.assertEqual(ctx.pdf_path, pdf.resolve())

    def test_plain_json_still_read(self):
        path = self.root / "y.json"
        path.write_text('{"a": 1}', encoding="utf-8")
        self.assertEqual(read_json(path), {"a": 1})


if __name__ == "__main__":
    unittest.main()
