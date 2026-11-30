"""Boundaries for the MCP adapter: which paths, which PDF, and which writes.

The guard is a gate in front of ``bca.registry.call_tool``; it never edits
arguments and never validates them (the registry owns that). It answers three
questions only:

- does this tool carry the ``write`` tag while writes are not enabled?
- do the path-shaped arguments authorize the file the tool will *actually* open?
- is the PDF the one that was allowlisted, including via ``BCA_PDF`` or a
  ``bca_session.json`` the tool would otherwise trust?

Path authorization mirrors the tool's own resolution, because checking a
relative path against ``work_root`` alone is not enough: ``_resolve_input_path``
in ``bca/epub_read_tools.py``, ``bca/scan_tools.py`` and ``bca/footnote_tools.py``
tries ``Path.cwd() / raw`` FIRST, then ``workdir / raw``, then ``run_dir / raw``.
A model-supplied ``epub_path="leak.epub"`` therefore used to pass the guard
(``work_root/leak.epub`` exists) while the tool opened ``CWD/leak.epub``. The
guard now walks the same candidate list in the same order and authorizes the
first existing candidate — the file the tool would open — instead of guessing.

Every doubt is a refusal: an unknown root, a missing allowlisted PDF, a name
with a separator, an out-of-tree candidate. Each parameter is judged against the
roots its own kind may touch — input/report files may use the work or the run
tree, but ``out_dir`` may only land in the run tree and ``snapshot.files`` only
in the work tree, because ``render_page`` writes PNGs despite being a read tool.
An absolute path is judged whether or not it exists; only a *relative* path with
no existing candidate anywhere is handed to the tool (it then reports its own
"file not found"). Strategy refusals carry ``needs_human=True`` so the model does
not retry a call that can never succeed; errors raised by the BCA tools
themselves keep whatever value they set.
"""

from __future__ import annotations

import os
from pathlib import Path

import bca.registry as registry
from bca.context import BcaContext

# How the owning BCA tool resolves each path-shaped parameter:
#   "input"  -> try cwd/raw, workdir/raw, run_dir/raw in that order (first hit wins)
#   "report" -> try run_dir/raw, then cwd/raw (bca.diagnose_tools._resolve_report_path)
#   "run"    -> run_dir/raw only, created on demand (render_page.out_dir)
#   "work"   -> workdir/raw only (snapshot files list)
PATH_PARAMS = {
    "epub_path": "input",
    "md_path": "input",
    "pdf_path": "input",
    "before": "input",
    "after": "input",
    "out_dir": "run",
    "files": "work",
}

# Same parameter name, different owner: `verify` reads exam reports with
# _resolve_report_path, whose order is run_dir first and cwd as the fallback.
TOOL_PATH_KINDS = {
    ("verify", "before"): "report",
    ("verify", "after"): "report",
}

# Which trees each kind may touch. Every kind is narrower than "any allowlisted
# root": `render_page` is tagged *read* but writes PNGs, so its out_dir may only
# land in the session dir; `snapshot.files` are workdir names, so they may only
# land in the work root. Reading input/report files may use either tree because
# the tools themselves look in both.
KIND_SCOPES = {
    "input": {"work", "run"},
    "report": {"work", "run"},
    "run": {"run"},
    "work": {"work"},
}

# These parameters are bare names in the BCA contract; a separator is a bug.
NAME_ONLY_PARAMS = {"out_name", "snapshot", "stem"}


class GuardError(Exception):
    """A refusal. ``code`` is stable for callers and evidence."""

    def __init__(self, message: str, code: str = "guard_error", needs_human: bool = True) -> None:
        super().__init__(message)
        self.code = code
        # A guard refusal is a strategy decision the model cannot fix by
        # retrying the same call, so it defaults to asking a human.
        self.needs_human = bool(needs_human)


def _norm(path) -> str:
    return os.path.normcase(str(Path(path).resolve()))


def _is_within(path, root) -> bool:
    try:
        Path(_norm(path)).relative_to(Path(_norm(root)))
    except ValueError:
        return False
    return True


def _input_candidates(raw: str, work_root: Path, run_root: Path) -> list[Path]:
    """``bca.*._resolve_input_path``: cwd first, then workdir, then run_dir."""
    path = Path(raw)
    if path.is_absolute():
        return [path]
    return [Path.cwd() / path, work_root / path, run_root / path]


def _report_candidates(raw: str, work_root: Path, run_root: Path) -> list[Path]:
    """``bca.diagnose_tools._resolve_report_path``: run_dir first, then cwd."""
    path = Path(raw)
    if path.is_absolute():
        return [path]
    return [run_root / path, Path.cwd() / path]


class Guard:
    """Allowlist of trees, one PDF, and the write switch."""

    def __init__(self, work_root, run_root, pdf_path=None, allow_write: bool = False,
                 write_permit=None, permit_token=None) -> None:
        self.work_root = Path(work_root).resolve()
        if not self.work_root.is_dir():
            raise GuardError(
                "work_root 不存在或不是目录: {}".format(self.work_root), "work_root_missing"
            )
        self.run_root = Path(run_root).resolve()
        if _is_within(self.run_root, self.work_root):
            raise GuardError('run_root必须位于工作副本之外，避免默认预览写入书籍', 'run_root_overlaps_work')
        try:
            self.run_root.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise GuardError(
                "run_root 无法创建 {}: {}".format(self.run_root, exc), "run_root_unusable"
            )
        if not self.run_root.is_dir():
            raise GuardError(
                "run_root 不是目录: {}".format(self.run_root), "run_root_unusable"
            )
        self.allow_write = bool(allow_write)
        self.write_permit = Path(write_permit).resolve() if write_permit else None
        self.permit_token = permit_token
        if self.allow_write and (not self.write_permit or not permit_token
                                 or _is_within(self.write_permit, self.work_root)
                                 or _is_within(self.write_permit, self.run_root)):
            raise GuardError('写模式需要单书权限外的宿主预检许可', 'write_permit_missing')
        self.pdf_path = None
        if pdf_path:
            resolved = Path(pdf_path).resolve()
            if not resolved.is_file():
                raise GuardError(
                    "授权 PDF 不存在: {}".format(resolved), "pdf_missing"
                )
            self.pdf_path = resolved

    # ---------- tool gate ----------

    def check_tool(self, name: str):
        """Refuse write-tagged tools unless writes were explicitly enabled."""
        spec = registry.TOOLS.get(name)
        if spec is None:
            return None
        if "write" in spec.tags and not self.allow_write:
            raise GuardError(
                "工具 {} 带 write 标记；本适配器 allow_write=False，写操作一律拒绝".format(name),
                "write_denied",
            )
        if "write" in spec.tags and self.allow_write:
            try:
                permitted = self.write_permit.read_text(encoding='utf-8') == self.permit_token
            except OSError:
                permitted = False
            if not permitted:
                raise GuardError('宿主尚未通过预检或已关闭写许可', 'write_permit_denied')
        return spec

    # ---------- argument bounds ----------

    def check_arguments(self, name: str, arguments) -> None:
        if registry.TOOLS.get(name) is None or not isinstance(arguments, dict):
            return
        # This experimental profile uses cached OCR and local page images only.
        # Block both forced OCR and the page-mode fallback before invoking BCA.
        mode = arguments.get("mode", "page")
        if name == "pdf_read" and (
            (isinstance(mode, str) and mode.strip().lower() == "vlm")
            or bool(arguments.get("vlm", False))
        ):
            raise GuardError(
                "本开发端MVP仅使用缓存和本地页图；pdf_read 外部OCR未启用",
                "external_ocr_denied",
            )
        for key, value in arguments.items():
            if key in PATH_PARAMS:
                for item in value if isinstance(value, list) else [value]:
                    if item is None:
                        continue
                    self._check_path(name, key, item)
            elif key in NAME_ONLY_PARAMS and isinstance(value, str):
                self._check_name_only(key, value)

    def _kind(self, tool: str, key: str) -> str:
        return TOOL_PATH_KINDS.get((tool, key), PATH_PARAMS[key])

    def _check_path(self, tool: str, key: str, raw) -> None:
        if not isinstance(raw, str) or not raw.strip():
            raise GuardError(
                "参数 {} 必须是非空路径字符串，收到 {!r}".format(key, raw), "path_out_of_bounds"
            )
        kind = self._kind(tool, key)
        code = "pdf_out_of_bounds" if key == "pdf_path" else "path_out_of_bounds"
        path = Path(raw)

        if path.is_absolute():
            # An absolute path is judged on its own, whether or not it exists:
            # the absolute boundary must not depend on a file being present.
            resolved = path.resolve()
            if self._authorized(key, kind, resolved):
                return
            raise GuardError(
                "参数 {} 越界：绝对路径 {} 不在允许范围内（kind={} 只允许 {}；"
                "work_root={}, run_root={}, pdf={}）".format(
                    key, resolved, kind, sorted(KIND_SCOPES[kind]),
                    self.work_root, self.run_root, self.pdf_path,
                ),
                code,
            )

        if kind in {"input", "report"}:
            candidates = (
                _input_candidates(raw, self.work_root, self.run_root)
                if kind == "input"
                else _report_candidates(raw, self.work_root, self.run_root)
            )
            target = next((path for path in candidates if path.is_file()), None)
            if target is None:
                # No relative candidate exists anywhere, so the tool can only
                # report its own "file not found" (its original needs_human).
                # This passthrough is deliberately limited to *relative* paths:
                # an absolute path was already judged above.
                return
            resolved = target.resolve()
            if self._authorized(key, kind, resolved):
                return
            raise GuardError(
                "参数 {} 越界：工具会打开 {}（按 {} 的解析顺序先命中），不在允许范围内"
                "（work_root={}, run_root={}, pdf={}）".format(
                    key, resolved, kind, self.work_root, self.run_root, self.pdf_path
                ),
                code,
            )

        base = self.run_root if kind == "run" else self.work_root
        resolved = (base / path).resolve()
        if self._authorized(key, kind, resolved):
            return
        raise GuardError(
            "参数 {} 越界：{} 不在允许范围内（kind={} 只允许 {}；"
            "work_root={}, run_root={}, pdf={}）".format(
                key, resolved, kind, sorted(KIND_SCOPES[kind]),
                self.work_root, self.run_root, self.pdf_path,
            ),
            code,
        )

    def _authorized(self, key: str, kind: str, resolved: Path) -> bool:
        """Authorize against the roots this *kind* is allowed to touch."""
        if kind == 'run' and any(_is_within(resolved, protected) for protected in (
                self.work_root, self.run_root / 'baseline', self.run_root / 'inputs')):
            return False  # Nested read roots never become preview write destinations.
        if (
            key == "pdf_path"
            and self.pdf_path is not None
            and _norm(resolved) == _norm(self.pdf_path)
        ):
            return True
        scopes = KIND_SCOPES[kind]
        if "work" in scopes and _is_within(resolved, self.work_root):
            return True
        if "run" in scopes and _is_within(resolved, self.run_root):
            return True
        return False

    def _check_name_only(self, key: str, value: str) -> None:
        if any(marker in value for marker in ("/", "\\", ":", "..")):
            raise GuardError(
                "参数 {} 只接受名字、不接受路径: {!r}".format(key, value), "path_out_of_bounds"
            )

    # ---------- context ----------

    def context(self) -> BcaContext:
        """Build the tool context, refusing an out-of-bounds PDF from any source."""
        env_pdf = os.environ.get("BCA_PDF")
        if env_pdf:
            resolved = Path(env_pdf).resolve()
            if self.pdf_path is None or _norm(resolved) != _norm(self.pdf_path):
                raise GuardError(
                    "环境变量 BCA_PDF 指向未授权的 PDF: {}（仅允许 {}）".format(
                        resolved, self.pdf_path
                    ),
                    "pdf_out_of_bounds",
                )
        ctx = BcaContext(workdir=self.work_root, run_dir=self.run_root, pdf_path=self.pdf_path)
        if ctx.pdf_path is not None and (
            self.pdf_path is None or _norm(ctx.pdf_path) != _norm(self.pdf_path)
        ):
            raise GuardError(
                "上下文 PDF 未通过授权: {}（可能来自 bca_session.json）".format(ctx.pdf_path),
                "pdf_out_of_bounds",
            )
        return ctx
