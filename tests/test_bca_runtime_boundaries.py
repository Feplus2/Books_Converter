"""Contract + boundary tests for the Task 2 MCP adapter (schema and guard).

Everything here is pure Python: no MCP transport, no model request, no write
outside a temporary directory.

    venv/Scripts/python.exe -m unittest discover -s adapter/tests -p "test_*.py" -v
"""

from __future__ import annotations

import json
import os
import pathlib
import sys
import tempfile
import unittest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

import bca.registry as registry  # noqa: E402
from bca_runtime.adapter import guard as guard_module  # noqa: E402
from bca_runtime.adapter import schema as schema_module  # noqa: E402

Guard = guard_module.Guard
GuardError = guard_module.GuardError

JSON_TYPES = {"string", "integer", "number", "boolean", "array", "object"}


def spec(name: str) -> registry.ToolSpec:
    return registry.TOOLS[name]


class ToolSchemaTest(unittest.TestCase):
    """Step 1 contract: every registry tool converts to a usable JSON Schema."""

    def test_domain_evidence_keeps_array_of_open_objects(self):
        for tool in ['diagnose', 'verify']:
            schema = schema_module.tool_schema(spec(tool))['properties']['domain_evidence']
            self.assertEqual(schema['type'], 'array')
            self.assertEqual(schema['items'], {'type': 'object'})
            self.assertTrue(schema[schema_module.LOOSE_FLAG])

    def test_all_30_tools_produce_an_object_schema(self) -> None:
        specs = registry.list_tools()
        self.assertEqual(len(specs), 30)
        for one in specs:
            with self.subTest(tool=one.name):
                built = schema_module.tool_schema(one)
                self.assertEqual(built["type"], "object")
                self.assertFalse(built["additionalProperties"])
                self.assertEqual(list(built["properties"]), list(one.params))
                self.assertEqual(
                    built["required"],
                    [key for key, meta in one.params.items() if meta.get("required")],
                )

    def test_every_property_declares_a_json_schema_type(self) -> None:
        for one in registry.list_tools():
            built = schema_module.tool_schema(one)
            for key, prop in built["properties"].items():
                with self.subTest(tool=one.name, param=key):
                    self.assertIn(prop.get("type"), JSON_TYPES)
                    self.assertEqual(prop.get("x-bca-type"), one.params[key].get("type"))

    def test_scalar_and_list_type_mapping(self) -> None:
        mapping = {
            "str": {"type": "string"},
            "int": {"type": "integer"},
            "bool": {"type": "boolean"},
            "float": {"type": "number"},
            "list[int]": {"type": "array", "items": {"type": "integer"}},
            "list[str]": {"type": "array", "items": {"type": "string"}},
            "list[float]": {"type": "array", "items": {"type": "number"}},
        }
        params = {f"p{index}": {"type": token} for index, token in enumerate(mapping)}
        built = schema_module.tool_schema(
            registry.ToolSpec(name="probe", summary="probe", params=params)
        )
        for index, expected in enumerate(mapping.values()):
            prop = built["properties"][f"p{index}"]
            with self.subTest(token=list(mapping)[index]):
                for key, value in expected.items():
                    self.assertEqual(prop[key], value)
                self.assertNotIn("x-bca-schema-loose", prop)

    def test_enum_and_default_and_description_are_preserved(self) -> None:
        built = schema_module.tool_schema(spec("pdf_read"))
        mode = built["properties"]["mode"]
        self.assertEqual(mode["enum"], ["page", "search", "vlm"])
        self.assertEqual(mode["default"], "page")
        self.assertEqual(mode["description"], spec("pdf_read").params["mode"]["desc"])

    def test_required_params_are_declared(self) -> None:
        built = schema_module.tool_schema(spec("render_page"))
        # Artifact mode has no PDF pages; the PDF branch still validates pages.
        self.assertNotIn("pages", built["required"])
        self.assertIn('artifact',built['properties']['mode']['enum'])
        self.assertEqual(built["properties"]["pages"]["items"], {"type": "integer"})
        self.assertEqual(built["properties"]["dpi"]["default"], 150)

    def test_params_without_a_required_key_are_optional(self) -> None:
        """``verify`` declares every parameter with no ``required`` key at all."""
        raw = spec("verify").params
        self.assertNotIn("required", raw["before"])
        built = schema_module.tool_schema(spec("verify"))
        self.assertEqual(built["required"], [])
        self.assertNotIn("before", built["required"])
        self.assertEqual(built["properties"]["require_fixed"]["default"], True)

    def test_structural_list_keeps_description_and_is_marked_loose(self) -> None:
        """``list[{id, set, evidence?}]`` must not become an unconstrained object."""
        raw = spec("popo_update").params["edits"]
        built = schema_module.tool_schema(spec("popo_update"))["properties"]["edits"]
        self.assertEqual(built["type"], "array")
        self.assertTrue(built["x-bca-schema-loose"])
        self.assertEqual(built["x-bca-type"], "list[{id, set, evidence?}]")
        self.assertEqual(built["description"], raw["desc"])
        self.assertEqual(built["items"]["type"], "object")
        self.assertEqual(sorted(built["items"]["properties"]), ["evidence", "id", "set"])
        self.assertEqual(built["x-bca-schema-fields"], ["id", "set", "evidence"])

    def test_all_object_list_params_are_marked_loose(self) -> None:
        expected = {
            ("footnote_bind", "bindings"): [
                "marker_block_id",
                "marker",
                "note_block_id",
                "confidence",
                "evidence",
                "page",
            ],
            ("popo_update", "edits"): ["id", "set", "evidence"],
            ("popo_insert_text", "items"): [
                "page",
                "content",
                "type",
                "level",
                "before_id",
                "after_id",
                "position",
            ],
            ("structure_set", "updates"): ["path", "value"],
        }
        for (tool, param), fields in expected.items():
            built = schema_module.tool_schema(spec(tool))["properties"][param]
            with self.subTest(tool=tool, param=param):
                self.assertTrue(built.get("x-bca-schema-loose"))
                self.assertEqual(built["x-bca-schema-fields"], fields)

    def test_bare_list_param_is_marked_loose(self) -> None:
        """``popo_insert.items`` is declared as a bare ``list``."""
        raw = spec("popo_insert").params["items"]
        self.assertEqual(raw["type"], "list")
        built = schema_module.tool_schema(spec("popo_insert"))["properties"]["items"]
        self.assertEqual(built["type"], "array")
        self.assertTrue(built["x-bca-schema-loose"])
        self.assertEqual(built["description"], raw["desc"])

    def test_strict_lists_are_not_marked_loose(self) -> None:
        built = schema_module.tool_schema(spec("footnote_candidates"))
        for key in ("marker_block_ids",):
            with self.subTest(param=key):
                self.assertNotIn("x-bca-schema-loose", built["properties"][key])

    def test_every_schema_is_json_serializable(self) -> None:
        for one in registry.list_tools():
            with self.subTest(tool=one.name):
                json.dumps(schema_module.tool_schema(one), ensure_ascii=False)

    def test_tool_entry_uses_brief_name_and_summary_with_full_schema(self) -> None:
        entry = schema_module.tool_entry(spec("popo_list"))
        self.assertEqual(entry["name"], spec("popo_list").brief()["name"])
        self.assertEqual(entry["description"], spec("popo_list").brief()["summary"])
        self.assertEqual(entry["tags"], ["popo", "read"])
        self.assertEqual(entry["inputSchema"], schema_module.tool_schema(spec("popo_list")))
        self.assertTrue(entry["inputSchema"]["properties"])


class GuardTest(unittest.TestCase):
    """Step 1 boundary: out-of-bounds paths and unapproved writes fail closed."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = pathlib.Path(self._tmp.name)
        self.book = self.tmp / "books" / "book-a"
        self.run_root = self.tmp / "runs"
        self.source = self.tmp / "sources"
        self.outside = self.tmp / "outside"
        for directory in (self.book, self.run_root, self.source, self.outside):
            directory.mkdir(parents=True, exist_ok=True)
        (self.book / "structure.json").write_text(
            json.dumps({"engine": "mineru", "metadata": {"title": "T"}}), encoding="utf-8"
        )
        (self.book / "popo_blocks.json").write_text(
            json.dumps([{"id": 1, "page": 1, "type": "text", "content": "hello"}]),
            encoding="utf-8",
        )
        self.pdf = self.source / "book.pdf"
        self.pdf.write_bytes(b"%PDF-1.4 fake\n")
        self.other_pdf = self.source / "other.pdf"
        self.other_pdf.write_bytes(b"%PDF-1.4 fake\n")
        self.escape = self.outside / "evil.epub"
        self.escape.write_text("x", encoding="utf-8")
        self._saved_env = {
            key: os.environ.get(key) for key in ("BCA_PDF", "BCA_SOURCE_TEXT_POLICY")
        }
        os.environ.pop("BCA_PDF", None)

    def tearDown(self) -> None:
        for key, value in self._saved_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        self._tmp.cleanup()

    def make_guard(self, **kwargs: object) -> Guard:
        defaults = dict(
            work_root=self.book,
            run_root=self.run_root,
            pdf_path=self.pdf,
            allow_write=False,
        )
        defaults.update(kwargs)
        if defaults.get('allow_write'):
            permit = pathlib.Path(defaults['run_root']).parent / 'host-write.permit'
            permit.write_text('test-attempt', encoding='utf-8')
            defaults.update(write_permit=permit, permit_token='test-attempt')
        return Guard(**defaults)

    # ---- construction ----

    def test_valid_configuration_builds_a_context(self) -> None:
        ctx = self.make_guard().context()
        self.assertEqual(ctx.workdir, self.book.resolve())
        self.assertEqual(ctx.run_dir, self.run_root.resolve())
        self.assertEqual(ctx.pdf_path, self.pdf.resolve())

    def test_missing_work_root_fails_closed(self) -> None:
        with self.assertRaises(GuardError) as caught:
            self.make_guard(work_root=self.tmp / "absent")
        self.assertEqual(caught.exception.code, "work_root_missing")

    def test_work_root_that_is_a_file_fails_closed(self) -> None:
        with self.assertRaises(GuardError) as caught:
            self.make_guard(work_root=self.pdf)
        self.assertEqual(caught.exception.code, "work_root_missing")

    def test_missing_run_root_cannot_be_created_fails_closed(self) -> None:
        blocker = self.tmp / "blocked"
        blocker.write_text("not a directory", encoding="utf-8")
        with self.assertRaises(GuardError) as caught:
            self.make_guard(run_root=blocker / "runs")
        self.assertEqual(caught.exception.code, "run_root_unusable")

    def test_missing_allowlisted_pdf_fails_closed(self) -> None:
        with self.assertRaises(GuardError) as caught:
            self.make_guard(pdf_path=self.source / "absent.pdf")
        self.assertEqual(caught.exception.code, "pdf_missing")

    # ---- path bounds ----

    def test_epub_path_inside_work_root_is_allowed(self) -> None:
        built = self.make_guard()
        target = self.book / "epub" / "book.epub"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("x", encoding="utf-8")
        self.assertEqual(built.check_arguments("epub_inspect", {"epub_path": str(target)}), None)

    def test_epub_path_inside_run_root_is_allowed(self) -> None:
        built = self.make_guard()
        target = self.run_root / "archive" / "before.epub"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("x", encoding="utf-8")
        built.check_arguments("compare_epub_text", {"before": str(target)})

    def test_epub_path_outside_the_roots_fails_closed(self) -> None:
        built = self.make_guard()
        with self.assertRaises(GuardError) as caught:
            built.check_arguments("epub_inspect", {"epub_path": str(self.escape)})
        self.assertEqual(caught.exception.code, "path_out_of_bounds")
        self.assertIn("evil.epub", str(caught.exception))

    def test_directory_traversal_in_a_relative_path_fails_closed(self) -> None:
        built = self.make_guard()
        with self.assertRaises(GuardError) as caught:
            built.check_arguments(
                "render_page", {"pages": [1], "out_dir": "../../outside/shots"}
            )
        self.assertEqual(caught.exception.code, "path_out_of_bounds")

    def test_pdf_argument_must_be_the_allowlisted_pdf(self) -> None:
        built = self.make_guard()
        built.check_arguments("readability_scan", {"checks": ["quote"], "pdf_path": str(self.pdf)})
        with self.assertRaises(GuardError) as caught:
            built.check_arguments(
                "readability_scan", {"checks": ["quote"], "pdf_path": str(self.other_pdf)}
            )
        self.assertEqual(caught.exception.code, "pdf_out_of_bounds")

    def test_pdf_argument_outside_the_roots_fails_closed(self) -> None:
        built = self.make_guard(pdf_path=None)
        with self.assertRaises(GuardError) as caught:
            built.check_arguments(
                "readability_scan", {"checks": ["quote"], "pdf_path": str(self.escape)}
            )
        self.assertEqual(caught.exception.code, "pdf_out_of_bounds")

    def test_name_only_params_reject_separators(self) -> None:
        built = self.make_guard()
        with self.assertRaises(GuardError) as caught:
            built.check_arguments("pdf_crop_image", {"bbox": [0, 0, 1, 1], "out_name": "../x.png"})
        self.assertEqual(caught.exception.code, "path_out_of_bounds")

    def test_snapshot_files_must_stay_inside_the_work_root(self) -> None:
        built = self.make_guard()
        with self.assertRaises(GuardError) as caught:
            built.check_arguments(
                "snapshot", {"action": "create", "files": ["../../outside/evil.json"]}
            )
        self.assertEqual(caught.exception.code, "path_out_of_bounds")

    def test_md_path_outside_the_roots_fails_closed(self) -> None:
        built = self.make_guard()
        with self.assertRaises(GuardError) as caught:
            built.check_arguments(
                "footnote_audit", {"mode": "products", "md_path": str(self.escape)}
            )
        self.assertEqual(caught.exception.code, "path_out_of_bounds")

    def test_every_path_shaped_parameter_is_guarded(self) -> None:
        """Fail closed for future tools: a new *_path / *_dir param cannot slip past."""
        import re

        pathish = set()
        for one in registry.list_tools():
            for key in one.params:
                if re.search(r"(^|_)(path|dir)$", key) or key in {"before", "after", "files"}:
                    pathish.add(key)
        self.assertTrue(pathish)
        self.assertEqual(pathish - set(guard_module.PATH_PARAMS), set())

    def test_environment_pdf_override_fails_closed(self) -> None:
        """An ambient BCA_PDF must never redirect the context to another PDF."""
        os.environ["BCA_PDF"] = str(self.escape)
        built = self.make_guard()
        with self.assertRaises(GuardError) as caught:
            built.context()
        self.assertEqual(caught.exception.code, "pdf_out_of_bounds")
        self.assertIn("BCA_PDF", str(caught.exception))

    def test_environment_pdf_override_equal_to_allowlist_is_accepted(self) -> None:
        os.environ["BCA_PDF"] = str(self.pdf)
        self.assertEqual(self.make_guard().context().pdf_path, self.pdf.resolve())

    def test_session_pdf_outside_the_allowlist_fails_closed(self) -> None:
        (self.run_root / "bca_session.json").write_text(
            json.dumps({"pdf": str(self.escape)}), encoding="utf-8"
        )
        built = self.make_guard(pdf_path=None)
        with self.assertRaises(GuardError) as caught:
            built.context()
        self.assertEqual(caught.exception.code, "pdf_out_of_bounds")

    # ---- write gate ----

    def test_write_tools_are_denied_by_default(self) -> None:
        built = self.make_guard()
        with self.assertRaises(GuardError) as caught:
            built.check_tool("popo_remove")
        self.assertEqual(caught.exception.code, "write_denied")
        self.assertIn("popo_remove", str(caught.exception))

    def test_every_write_tagged_tool_is_denied_by_default(self) -> None:
        built = self.make_guard()
        write_tools = [one.name for one in registry.list_tools() if "write" in one.tags]
        self.assertTrue(write_tools)
        for name in write_tools:
            with self.subTest(tool=name):
                with self.assertRaises(GuardError):
                    built.check_tool(name)

    def test_read_tools_pass_the_write_gate(self) -> None:
        built = self.make_guard()
        built.check_tool("popo_list")
        built.check_tool("render_page")

    def test_write_tools_are_allowed_when_explicitly_enabled(self) -> None:
        built = self.make_guard(allow_write=True)
        built.check_tool("popo_remove")

    def test_unknown_tool_is_not_a_guard_error(self) -> None:
        """The registry owns the unknown-tool message; the guard must not pre-empt it."""
        self.make_guard().check_tool("no_such_tool")


class RelativePathResolutionTest(unittest.TestCase):
    """A relative path must be authorized at the file the tool will open.

    ``bca._resolve_input_path`` (epub_read_tools / scan_tools / footnote_tools)
    tries ``Path.cwd() / raw`` **before** ``workdir / raw``, so ``"leak.epub"``
    could pass a work_root-only check while the tool opened an out-of-tree CWD
    file. These tests reproduce that ordering instead of only testing ``../..``.
    """

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = pathlib.Path(self._tmp.name)
        self.book = self.tmp / "books" / "book-a"
        self.run_root = self.tmp / "runs"
        self.source = self.tmp / "sources"
        self.cwd = self.tmp / "cwd"
        for directory in (self.book, self.run_root, self.source, self.cwd):
            directory.mkdir(parents=True, exist_ok=True)
        (self.book / "structure.json").write_text(
            json.dumps({"engine": "mineru"}), encoding="utf-8"
        )
        (self.book / "popo_blocks.json").write_text(json.dumps([]), encoding="utf-8")
        self.pdf = self.source / "source.pdf"
        self.pdf.write_bytes(b"%PDF-1.4 fake\n")
        self._saved_cwd = os.getcwd()
        os.chdir(self.cwd)

    def tearDown(self) -> None:
        os.chdir(self._saved_cwd)
        self._tmp.cleanup()

    def make_guard(self, **kwargs: object) -> Guard:
        defaults = dict(
            work_root=self.book, run_root=self.run_root, pdf_path=self.pdf, allow_write=False
        )
        defaults.update(kwargs)
        if defaults.get('allow_write'):
            permit = pathlib.Path(defaults['run_root']).parent / 'host-write.permit'
            permit.write_text('test-attempt', encoding='utf-8')
            defaults.update(write_permit=permit, permit_token='test-attempt')
        return Guard(**defaults)

    def test_cwd_candidate_shadows_work_root_and_is_refused(self) -> None:
        (self.book / "leak.epub").write_text("in tree", encoding="utf-8")
        (self.cwd / "leak.epub").write_text("out of tree", encoding="utf-8")
        with self.assertRaises(GuardError) as caught:
            self.make_guard().check_arguments("epub_inspect", {"mode": "nav", "epub_path": "leak.epub"})
        self.assertEqual(caught.exception.code, "path_out_of_bounds")
        self.assertTrue(caught.exception.needs_human)
        self.assertIn(str(self.cwd / "leak.epub"), str(caught.exception))

    def test_work_root_candidate_is_used_when_cwd_has_none(self) -> None:
        (self.book / "leak.epub").write_text("in tree", encoding="utf-8")
        self.make_guard().check_arguments("epub_inspect", {"mode": "nav", "epub_path": "leak.epub"})

    def test_missing_file_is_left_to_the_tool(self) -> None:
        """No candidate exists: the tool's own "file not found" stays authoritative."""
        self.make_guard().check_arguments("epub_inspect", {"mode": "nav", "epub_path": "absent.epub"})

    def test_relative_subpath_is_resolved_like_the_tool(self) -> None:
        target = self.book / "epub" / "book.epub"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("in tree", encoding="utf-8")
        built = self.make_guard()
        built.check_arguments("epub_inspect", {"mode": "nav", "epub_path": "epub/book.epub"})
        shadow = self.cwd / "epub" / "book.epub"
        shadow.parent.mkdir(parents=True, exist_ok=True)
        shadow.write_text("out of tree", encoding="utf-8")
        with self.assertRaises(GuardError) as caught:
            built.check_arguments("epub_inspect", {"mode": "nav", "epub_path": "epub/book.epub"})
        self.assertIn(str(shadow), str(caught.exception))

    def test_verify_report_path_is_authorized_at_its_first_hit(self) -> None:
        """verify uses _resolve_report_path: run_dir first, cwd as the fallback."""
        built = self.make_guard()
        report = self.run_root / "report_before.json"
        report.write_text("{}", encoding="utf-8")
        built.check_arguments("verify", {"before": "report_before.json"})
        report.unlink()
        shadow = self.cwd / "report_before.json"
        shadow.write_text("{}", encoding="utf-8")
        with self.assertRaises(GuardError) as caught:
            built.check_arguments("verify", {"before": "report_before.json"})
        self.assertIn(str(shadow), str(caught.exception))

    def test_relative_pdf_first_hit_must_be_authorized(self) -> None:
        built = self.make_guard()
        (self.book / "book.pdf").write_bytes(b"%PDF-1.4 in tree\n")
        built.check_arguments("readability_scan", {"checks": ["quote"], "pdf_path": "book.pdf"})
        (self.cwd / "book.pdf").write_bytes(b"%PDF-1.4 out of tree\n")
        with self.assertRaises(GuardError) as caught:
            built.check_arguments("readability_scan", {"checks": ["quote"], "pdf_path": "book.pdf"})
        self.assertEqual(caught.exception.code, "pdf_out_of_bounds")

    def test_strategy_refusals_ask_for_a_human(self) -> None:
        built = self.make_guard()
        (self.cwd / "leak.epub").write_text("x", encoding="utf-8")
        cases = {
            "write_denied": lambda: built.check_tool("popo_remove"),
            "path_out_of_bounds": lambda: built.check_arguments(
                "epub_inspect", {"mode": "nav", "epub_path": "leak.epub"}
            ),
            "pdf_out_of_bounds": lambda: built.check_arguments(
                "readability_scan", {"checks": ["quote"], "pdf_path": "leak.epub"}
            ),
        }
        for expected, call in cases.items():
            with self.subTest(code=expected):
                with self.assertRaises(GuardError) as caught:
                    call()
                self.assertEqual(caught.exception.code, expected)
                self.assertTrue(caught.exception.needs_human)


class PerParameterRootTest(unittest.TestCase):
    """Each parameter kind may only touch its own roots (fix round 2/5).

    ``render_page`` is tagged *read* but writes PNG files, so an ``out_dir`` in
    the book workdir would pollute the book even with ``allow_write=False``.
    ``snapshot.files`` are workdir names and may not land in the run tree.
    """

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = pathlib.Path(self._tmp.name)
        self.book = self.tmp / "books" / "book-a"
        self.run_root = self.tmp / "runs"
        self.source = self.tmp / "sources"
        self.cwd = self.tmp / "cwd"
        for directory in (self.book, self.run_root, self.source, self.cwd):
            directory.mkdir(parents=True, exist_ok=True)
        (self.book / "structure.json").write_text(
            json.dumps({"engine": "mineru"}), encoding="utf-8"
        )
        (self.book / "popo_blocks.json").write_text(json.dumps([]), encoding="utf-8")
        self.pdf = self.source / "source.pdf"
        self.pdf.write_bytes(b"%PDF-1.4 fake")
        self._saved_cwd = os.getcwd()
        os.chdir(self.cwd)

    def tearDown(self) -> None:
        os.chdir(self._saved_cwd)
        self._tmp.cleanup()

    def make_guard(self, **kwargs: object) -> Guard:
        defaults = dict(
            work_root=self.book, run_root=self.run_root, pdf_path=self.pdf, allow_write=False
        )
        defaults.update(kwargs)
        if defaults.get('allow_write'):
            permit = pathlib.Path(defaults['run_root']).parent / 'host-write.permit'
            permit.write_text('test-attempt', encoding='utf-8')
            defaults.update(write_permit=permit, permit_token='test-attempt')
        return Guard(**defaults)

    def test_relative_out_dir_into_work_root_is_denied(self) -> None:
        built = self.make_guard()
        with self.assertRaises(GuardError) as caught:
            built.check_arguments(
                "render_page", {"pages": [1], "out_dir": "../books/book-a/shots"}
            )
        self.assertEqual(caught.exception.code, "path_out_of_bounds")
        self.assertTrue(caught.exception.needs_human)

    def test_absolute_out_dir_into_work_root_is_denied_without_creating_it(self) -> None:
        built = self.make_guard()
        target = self.book / "shots"
        with self.assertRaises(GuardError) as caught:
            built.check_arguments("render_page", {"pages": [1], "out_dir": str(target)})
        self.assertEqual(caught.exception.code, "path_out_of_bounds")
        self.assertIn(str(target), str(caught.exception))
        self.assertFalse(target.exists())

    def test_relative_out_dir_inside_run_root_is_allowed(self) -> None:
        self.make_guard().check_arguments(
            "render_page", {"pages": [1], "out_dir": "_bca_previews/run-1"}
        )

    def test_absolute_out_dir_inside_run_root_is_allowed(self) -> None:
        target = self.run_root / "shots"
        self.make_guard().check_arguments("render_page", {"pages": [1], "out_dir": str(target)})

    def test_absolute_out_dir_outside_all_roots_is_denied(self) -> None:
        target = self.tmp / "elsewhere" / "shots"
        with self.assertRaises(GuardError) as caught:
            self.make_guard().check_arguments(
                "render_page", {"pages": [1], "out_dir": str(target)}
            )
        self.assertEqual(caught.exception.code, "path_out_of_bounds")

    def test_snapshot_files_cannot_escape_into_the_run_root(self) -> None:
        built = self.make_guard()
        with self.assertRaises(GuardError) as caught:
            built.check_arguments(
                "snapshot", {"action": "create", "files": ["../../runs/evil.json"]}
            )
        self.assertEqual(caught.exception.code, "path_out_of_bounds")

    def test_absolute_snapshot_file_in_the_run_root_is_denied(self) -> None:
        built = self.make_guard()
        with self.assertRaises(GuardError) as caught:
            built.check_arguments(
                "snapshot", {"action": "create", "files": [str(self.run_root / "evil.json")]}
            )
        self.assertEqual(caught.exception.code, "path_out_of_bounds")

    def test_snapshot_files_inside_the_work_root_are_allowed(self) -> None:
        built = self.make_guard()
        built.check_arguments("snapshot", {"action": "create", "files": ["structure.json"]})
        built.check_arguments(
            "snapshot", {"action": "create", "files": ["structure.json", "sub/extra.json"]}
        )

    def test_absolute_input_path_outside_the_trees_is_denied_even_if_missing(self) -> None:
        absent = self.tmp / "outside" / "absent.epub"
        with self.assertRaises(GuardError) as caught:
            self.make_guard().check_arguments(
                "epub_inspect", {"mode": "nav", "epub_path": str(absent)}
            )
        self.assertEqual(caught.exception.code, "path_out_of_bounds")
        self.assertTrue(caught.exception.needs_human)

    def test_absolute_pdf_path_outside_the_trees_is_denied_even_if_missing(self) -> None:
        absent = self.tmp / "outside" / "absent.pdf"
        with self.assertRaises(GuardError) as caught:
            self.make_guard().check_arguments(
                "readability_scan", {"checks": ["quote"], "pdf_path": str(absent)}
            )
        self.assertEqual(caught.exception.code, "pdf_out_of_bounds")

    def test_absolute_input_path_inside_the_work_root_may_be_missing(self) -> None:
        """Inside the bounds the tool's own "file not found" stays authoritative."""
        self.make_guard().check_arguments(
            "epub_inspect", {"mode": "nav", "epub_path": str(self.book / "absent.epub")}
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
