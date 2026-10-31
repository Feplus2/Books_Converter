# -*- coding: utf-8 -*-
"""tests/test_bca_policy.py — source_text_policy 三档解析 + diagnose/写闸门测试。

用户 2026-10-30 拍板：源字错更正力度 = 用户设置（silent / conservative 默认 /
aggressive），不是 BCA 替他决定（docs/BCA-修复边界与责任分层.md §6）。
本文件覆盖本轮接口落地：

1. bca.policy.resolve_source_text_policy：三档解析 / 优先级（param > env > session >
   default）/ 非法值拒绝 / source 回显；
2. diagnose：返回 policy + policy_source + 对应档位 policy_note；非源字错 findings
   的分类/动作不随档位变化（硬约束：只作用于源字错）；
3. popo_update 源字更正闸门：conservative/silent 拒绝（needs_human）；aggressive +
   edits 逐条 evidence 才放行；缺 evidence 拒绝；不传参数时旧行为完全不变。

运行：.venv/Scripts/python.exe tests/test_bca_policy.py
"""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import bca  # noqa: E402,F401  （import 触发工具注册）
import bca.diagnose_tools as diagnose_tools  # noqa: E402
from bca.context import BcaContext, BcaError  # noqa: E402
from bca.policy import (  # noqa: E402
    ENV_VAR,
    POLICY_CHOICES,
    POLICY_NOTES,
    POLICY_SOURCES,
    resolve_source_text_policy,
)
from bca.registry import call_tool  # noqa: E402


def _write_json(path, data, encoding="utf-8"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2),
                    encoding=encoding)


def _popo_blocks():
    return [
        {"id": 1, "page": 1, "type": "title", "level": 1,
         "content": "第一章 测试", "bbox": [0, 0, 1, 1]},
        {"id": 2, "page": 1, "type": "text", "level": -1,
         "content": "公式残留 $\\frac{1}{2}$ 标记", "bbox": [0, 0, 1, 1]},
        {"id": 3, "page": 2, "type": "text", "level": -1,
         "content": "这是源字错的正文内容。", "bbox": [0, 0, 1, 1]},
    ]


def _make_book(root, name="book"):
    work = root / name
    _write_json(work / "structure.json", {
        "engine": "hybrid",
        "popo_blocks_file": "popo_blocks.json",
        "metadata": {"title": "策略测试书", "language": "zh"},
        "front_matter": [],
        "body": [],
        "back_matter": [],
        "noise_ranges": [],
        "toc_entries": [{"text": "第一章 测试", "level": 1, "page": 1}],
    })
    _write_json(work / "popo_blocks.json", _popo_blocks())
    (work / "epub").mkdir(parents=True, exist_ok=True)
    return work


class PolicyTestCase(unittest.TestCase):
    """公共 fixture：临时小书 + run_dir；每个用例前后隔离 BCA_SOURCE_TEXT_POLICY。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="bca-policy-")
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self._saved_env = os.environ.get(ENV_VAR)
        os.environ.pop(ENV_VAR, None)
        self.addCleanup(self._restore_env)
        self.work = _make_book(self.root)
        self.run_dir = self.root / "run"
        self.ctx = BcaContext(self.work, run_dir=self.run_dir)

    def _restore_env(self):
        if self._saved_env is None:
            os.environ.pop(ENV_VAR, None)
        else:
            os.environ[ENV_VAR] = self._saved_env

    # ── 助手 ──
    def resolve(self, params=None, ctx=None):
        return resolve_source_text_policy(ctx or self.ctx, params)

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

    def write_session(self, data, encoding="utf-8"):
        _write_json(self.run_dir / "bca_session.json", data, encoding=encoding)

    def popo_bytes(self):
        return (self.work / "popo_blocks.json").read_bytes()

    def read_popo(self):
        return json.loads(
            (self.work / "popo_blocks.json").read_text(encoding="utf-8"))

    def audit_records(self):
        path = self.run_dir / "bca_actions.jsonl"
        if not path.is_file():
            return []
        return [json.loads(line) for line in
                path.read_text(encoding="utf-8").splitlines() if line.strip()]


# ── 1. resolver：三档解析 / 优先级 / 非法值 ─────────────────────

class PolicyResolverTest(PolicyTestCase):
    def test_default_is_conservative(self):
        self.assertEqual(self.resolve(), ("conservative", "default"))
        self.assertEqual(self.resolve({}), ("conservative", "default"))

    def test_param_beats_env_and_session(self):
        os.environ[ENV_VAR] = "aggressive"
        self.write_session({"source_text_policy": "silent"})
        self.assertEqual(
            self.resolve({"source_text_policy": "conservative"}),
            ("conservative", "param"))

    def test_env_beats_session(self):
        os.environ[ENV_VAR] = "silent"
        self.write_session({"source_text_policy": "aggressive"})
        self.assertEqual(self.resolve(), ("silent", "env"))

    def test_session_used_when_no_param_or_env(self):
        for policy in POLICY_CHOICES:
            with self.subTest(policy=policy):
                self.write_session({"source_text_policy": policy})
                self.assertEqual(self.resolve(), (policy, "session"))
        # 优先级高于 default
        self.assertEqual(self.resolve({"source_text_policy": None}),
                         (POLICY_CHOICES[2], "session"))

    def test_none_param_falls_through_to_session(self):
        self.write_session({"source_text_policy": "silent"})
        self.assertEqual(self.resolve({"source_text_policy": None}),
                         ("silent", "session"))

    def test_empty_env_treated_as_unset(self):
        os.environ[ENV_VAR] = "   "
        self.assertEqual(self.resolve(), ("conservative", "default"))

    def test_whitespace_param_normalized(self):
        self.assertEqual(self.resolve({"source_text_policy": " aggressive "}),
                         ("aggressive", "param"))

    def test_invalid_values_rejected(self):
        cases = (
            ("param", {"source_text_policy": "yolo"}),
            ("param-empty", {"source_text_policy": ""}),
            ("param-number", {"source_text_policy": 1}),
        )
        for label, params in cases:
            with self.subTest(label=label):
                with self.assertRaises(BcaError) as cm:
                    self.resolve(params)
                self.assertIn("source_text_policy", str(cm.exception))
                self.assertIn("/".join(POLICY_CHOICES), str(cm.exception))

        os.environ[ENV_VAR] = "yolo"
        with self.assertRaises(BcaError) as cm:
            self.resolve()
        self.assertIn("环境变量", str(cm.exception))

        os.environ.pop(ENV_VAR, None)
        self.write_session({"source_text_policy": "yolo"})
        with self.assertRaises(BcaError) as cm:
            self.resolve()
        self.assertIn("会话文件", str(cm.exception))

    def test_session_null_field_falls_to_default(self):
        self.write_session({"source_text_policy": None})
        self.assertEqual(self.resolve(), ("conservative", "default"))

    def test_session_file_with_bom(self):
        # run_hanyu/bca_session.json 实测带 BOM；策略字段也必须能读
        self.write_session({"source_text_policy": "aggressive"},
                           encoding="utf-8-sig")
        self.assertEqual(self.resolve(), ("aggressive", "session"))

    def test_no_ctx_ignores_session(self):
        self.write_session({"source_text_policy": "silent"})
        self.assertEqual(resolve_source_text_policy(None, None),
                         ("conservative", "default"))

    def test_choices_and_notes_are_single_source(self):
        # diagnose 必须复用 policy.py 的三档定义（避免两处定义漂移）
        self.assertIs(diagnose_tools.POLICY_CHOICES, POLICY_CHOICES)
        self.assertEqual(set(POLICY_SOURCES),
                         {"param", "env", "session", "default"})
        self.assertEqual(set(POLICY_NOTES), set(POLICY_CHOICES))
        self.assertEqual(len(set(POLICY_NOTES.values())), 3)


# ── 2. diagnose：policy/policy_source/policy_note ─────────────

class DiagnosePolicyTest(PolicyTestCase):
    def test_default_policy_and_source(self):
        result = self.ok("diagnose", {})
        self.assertEqual(result["source_text_policy"], "conservative")
        self.assertEqual(result["policy_source"], "default")
        self.assertEqual(result["policy_note"], POLICY_NOTES["conservative"])
        self.assertIn("conservative", result["policy_note"])

    def test_param_policy_note(self):
        result = self.ok("diagnose", {"source_text_policy": "aggressive"})
        self.assertEqual(result["source_text_policy"], "aggressive")
        self.assertEqual(result["policy_source"], "param")
        self.assertEqual(result["policy_note"], POLICY_NOTES["aggressive"])
        self.assertIn("aggressive", result["policy_note"])

    def test_env_policy(self):
        with mock.patch.dict(os.environ, {ENV_VAR: "silent"}):
            result = self.ok("diagnose", {})
        self.assertEqual(result["source_text_policy"], "silent")
        self.assertEqual(result["policy_source"], "env")
        self.assertEqual(result["policy_note"], POLICY_NOTES["silent"])

    def test_session_policy(self):
        self.write_session({"source_text_policy": "aggressive"})
        result = self.ok("diagnose", {})
        self.assertEqual(result["source_text_policy"], "aggressive")
        self.assertEqual(result["policy_source"], "session")

    def test_param_beats_env_and_session(self):
        os.environ[ENV_VAR] = "silent"
        self.write_session({"source_text_policy": "silent"})
        result = self.ok("diagnose", {"source_text_policy": "aggressive"})
        self.assertEqual(result["source_text_policy"], "aggressive")
        self.assertEqual(result["policy_source"], "param")

    def test_invalid_env_rejected(self):
        with mock.patch.dict(os.environ, {ENV_VAR: "yolo"}):
            result = self.bad("diagnose", {})
        self.assertIn("source_text_policy", result["error"])

    def test_non_source_findings_unchanged_across_policies(self):
        """硬约束：三档只作用于源字错；加工损伤 findings 分类/动作不受影响。"""
        results = {}
        for policy in POLICY_CHOICES:
            self.write_session({"source_text_policy": policy})
            results[policy] = self.ok("diagnose", {})
        baseline = [
            (f.get("check"), f.get("category"), f.get("action"))
            for f in results["conservative"]["findings"]]
        self.assertTrue(any(f[0] == "marker_leak" for f in baseline))
        for policy in POLICY_CHOICES:
            with self.subTest(policy=policy):
                payload = results[policy]
                self.assertEqual(payload["counts"],
                                 results["conservative"]["counts"])
                self.assertEqual(
                    [(f.get("check"), f.get("category"), f.get("action"))
                     for f in payload["findings"]],
                    baseline)
                # 加工损伤仍然 fix（不受源字开关影响）
                for finding in payload["findings"]:
                    if finding["category"] == "加工损伤":
                        self.assertEqual(finding["action"], "fix")

    def test_explicit_conservative_matches_default_output(self):
        """不传参数（default）与显式 conservative（param）除策略元数据外输出一致。"""
        default = self.ok("diagnose", {})
        explicit = self.ok("diagnose", {"source_text_policy": "conservative"})
        self.assertEqual(explicit["policy_source"], "param")
        for key in ("counts", "total", "findings", "warning"):
            self.assertEqual(explicit[key], default[key], key)


# ── 3. popo_update 源字更正闸门 ───────────────────────────────

class PopoUpdateSourceGateTest(PolicyTestCase):
    SOURCE_EDIT = {
        "edits": [{"id": 3, "set": {"content": "这是源字正确的正文内容。"},
                   "evidence": "PDF p2 页面图像第 3 行原样：这是源字正确的正文内容。"}],
        "reason": "源字错更正（己/已）",
        "evidence": "PDF p2 页面图像 + Stage1 paddleocr 原文对照",
    }

    def _params(self, **overrides):
        params = json.loads(json.dumps(self.SOURCE_EDIT))
        params.update(overrides)
        return params

    def _assert_no_write(self):
        self.assertEqual(self.read_popo()[2]["content"], "这是源字错的正文内容。")
        self.assertFalse((self.run_dir / "backups").exists())
        self.assertFalse((self.run_dir / "bca_actions.jsonl").exists())

    def test_conservative_default_rejected(self):
        result = self.bad("popo_update",
                          self._params(source_text_correction=True))
        self.assertTrue(result["needs_human"])
        self.assertIn("aggressive", result["error"])
        self.assertIn("conservative", result["error"])
        self._assert_no_write()

    def test_silent_rejected(self):
        with mock.patch.dict(os.environ, {ENV_VAR: "silent"}):
            result = self.bad("popo_update",
                              self._params(source_text_correction=True))
        self.assertTrue(result["needs_human"])
        self.assertIn("silent", result["error"])
        self._assert_no_write()

    def test_param_policy_beats_aggressive_env_and_session(self):
        """闸门同样走 resolver：参数 conservative > 环境 aggressive > 会话 aggressive。"""
        os.environ[ENV_VAR] = "aggressive"
        self.write_session({"source_text_policy": "aggressive"})
        result = self.bad("popo_update", self._params(
            source_text_correction=True, source_text_policy="conservative"))
        self.assertIn("conservative（来源 param）", result["error"])
        self._assert_no_write()

    def test_aggressive_from_env_allows_dry_run(self):
        with mock.patch.dict(os.environ, {ENV_VAR: "aggressive"}):
            result = self.ok("popo_update",
                             self._params(source_text_correction=True))
        self.assertTrue(result["dry_run"])
        self.assertFalse(result["written"])
        self.assertEqual(result["source_text_policy"], "aggressive")
        self.assertEqual(result["policy_source"], "env")
        change = result["changes"][0]
        self.assertEqual(change["field"], "content")
        self.assertEqual(change["evidence"],
                         self.SOURCE_EDIT["edits"][0]["evidence"])
        self._assert_no_write()

    def test_aggressive_from_session_allows_dry_run(self):
        self.write_session({"source_text_policy": "aggressive"})
        result = self.ok("popo_update",
                         self._params(source_text_correction=True))
        self.assertEqual(result["policy_source"], "session")
        self.assertFalse(result["written"])

    def test_aggressive_from_param_allows_dry_run(self):
        os.environ[ENV_VAR] = "conservative"
        self.write_session({"source_text_policy": "conservative"})
        result = self.ok("popo_update", self._params(
            source_text_correction=True, source_text_policy="aggressive"))
        self.assertEqual(result["policy_source"], "param")
        self.assertTrue(result["dry_run"])

    def test_aggressive_missing_item_evidence_rejected(self):
        params = self._params(source_text_correction=True)
        del params["edits"][0]["evidence"]
        with mock.patch.dict(os.environ, {ENV_VAR: "aggressive"}):
            result = self.bad("popo_update", params)
        self.assertIn("evidence", result["error"])
        self.assertIn("edits[0]", result["error"])
        self._assert_no_write()

    def test_aggressive_empty_item_evidence_rejected(self):
        params = self._params(source_text_correction=True)
        params["edits"][0]["evidence"] = "   "
        with mock.patch.dict(os.environ, {ENV_VAR: "aggressive"}):
            result = self.bad("popo_update", params)
        self.assertIn("evidence", result["error"])
        self._assert_no_write()

    def test_aggressive_still_requires_content_evidence(self):
        """aggressive 只免"源字"解释，不免"改 content 必须给 evidence"。"""
        params = self._params(source_text_correction=True,
                              source_text_policy="aggressive")
        del params["evidence"]
        result = self.bad("popo_update", params)
        self.assertIn("改 content 必须给 evidence", result["error"])
        self._assert_no_write()

    def test_aggressive_write_snapshot_and_audit(self):
        result = self.ok("popo_update", self._params(
            source_text_correction=True, source_text_policy="aggressive",
            dry_run=False))
        self.assertTrue(result["written"])
        self.assertIsNotNone(result["backup"])
        backup_dir = self.run_dir / "backups" / result["backup"]
        self.assertTrue((backup_dir / "manifest.json").is_file())
        self.assertEqual(self.read_popo()[2]["content"],
                         "这是源字正确的正文内容。")
        records = [r for r in self.audit_records()
                   if r.get("tool") == "popo_update"]
        self.assertEqual(len(records), 1)
        self.assertTrue(records[0]["params"]["source_text_correction"])
        self.assertEqual(records[0]["params"]["source_text_policy"],
                         "aggressive")
        self.assertEqual(records[0]["params"]["policy_source"], "param")
        self.assertEqual(
            records[0]["params"]["item_evidence"][0]["evidence"],
            self.SOURCE_EDIT["edits"][0]["evidence"])
        self.assertIn("源字更正", records[0]["summary"])

    def test_flag_absent_behavior_unchanged(self):
        """不传 source_text_correction：旧契约完全不变（dry_run diff 无新增字段）。"""
        result = self.ok("popo_update", {
            "edits": [{"id": 2, "set": {"content": "从 Stage1 原样取回的正文"}}],
            "reason": "加工损伤修复（不受源字开关影响）",
            "evidence": "Stage1 paddleocr 原文",
        })
        self.assertTrue(result["dry_run"])
        self.assertNotIn("source_text_correction", result)
        self.assertNotIn("source_text_policy", result)
        self.assertNotIn("policy_source", result)
        self.assertNotIn("evidence", result["changes"][0])

    def test_evidence_key_on_edit_rejected_without_flag(self):
        """旧行为：edits 只允许 id/set；evidence 键是闸门专用，不传参数时仍拒绝。"""
        result = self.bad("popo_update", {
            "edits": [{"id": 3, "set": {"content": "新内容"},
                       "evidence": "PDF p2 页图"}],
            "reason": "普通改块",
            "evidence": "Stage1 原文",
        })
        self.assertIn("未知字段", result["error"])
        self.assertIn("evidence", result["error"])

    def test_policy_param_without_flag_rejected(self):
        result = self.bad("popo_update", {
            "edits": [{"id": 3, "set": {"level": -1}}],
            "reason": "普通改块",
            "source_text_policy": "aggressive",
        })
        self.assertIn("source_text_correction", result["error"])

    def test_non_bool_flag_rejected(self):
        result = self.bad("popo_update", self._params(
            source_text_correction="yes"))
        self.assertIn("source_text_correction", result["error"])

    def test_unescape_rejects_source_text_params(self):
        result = self.bad("popo_update", {
            "op": "unescape", "reason": "x", "evidence": "y",
            "source_text_correction": True,
        })
        self.assertIn("不接受参数", result["error"])
        self.assertIn("source_text_correction", result["error"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
