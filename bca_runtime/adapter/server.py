"""MCP stdio adapter over the BCA tool registry (``mcp==2.3.0`` ``MCPServer``).

This is a thin transport, not a second implementation:

- ``tools/list`` = :meth:`ToolSpec.brief` name/summary plus the full
  ``inputSchema`` built by :mod:`adapter.schema`, optionally narrowed by the
  ``BCA_RUNTIME_TOOL_ALLOWLIST`` read-only allowlist (the allowlist lives here, not
  in the DSH YAML: DSH's MCP client mounts every tool the server advertises);
- ``tools/call`` = :func:`bca.registry.call_tool` with a :class:`BcaContext`
  built by :class:`adapter.guard.Guard` — the registry stays the only
  parameter validator;
- ``ok: false`` becomes ``isError`` with ``ok``/``error``/``needs_human`` kept
  verbatim inside the JSON text block;
- truncation is kept in two separate lanes: a tool's own semantic
  ``truncated: true`` passes through untouched, while a result that exceeds the
  adapter's transport cap is bounded with ``adapter_truncated: true`` plus
  locator records (never "the tool found nothing").

Content is multi-block. Page images travel only as MCP ``ImageContent`` blocks
(Task 3's :func:`adapter.images.image_blocks`); the JSON text block keeps the
tool payload plus an ``attachments`` locator summary with the base64 removed, so
an image is never billed twice across the two channels. Whatever the mix,
``MAX_TRANSPORT_BYTES`` bounds the *sum* of image base64 and text JSON on the
wire — one bus, measured on the serialized ``CallToolResult``.

Start it with the spike interpreter from the run directory::

    venv/Scripts/python.exe -m bca_runtime.adapter.server

Configuration is fail closed: ``BCA_RUNTIME_WORK_ROOT``, ``BCA_RUNTIME_RUN_ROOT``
and optional ``BCA_RUNTIME_PDF`` / ``BCA_RUNTIME_ALLOW_WRITE`` /
``BCA_RUNTIME_TOOL_ALLOWLIST``. Without the roots the process prints the reason to
stderr and exits non-zero instead of serving tools. An allowlist that names an
unknown tool refuses to start instead of silently exposing a different surface.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import bca.registry as registry  # noqa: E402
from mcp import types as mcp_types  # noqa: E402
from mcp.server.mcpserver import MCPServer  # noqa: E402

from bca_runtime.adapter import schema as schema_module  # noqa: E402
from bca_runtime.adapter.guard import Guard, GuardError  # noqa: E402
from bca_runtime.adapter.images import bounded_result, image_blocks, serialized_size  # noqa: E402

SERVER_NAME = "bca"
SERVER_VERSION = "0.1.0"

# One transport bus for both channels: image base64 + text JSON must fit here.
MAX_TRANSPORT_BYTES = 512_000

# Task 3's cap, unchanged: a real scanned page at dpi=300 can exceed the whole bus
# on its own, so the model is asked to page through rather than receive a pile.
MAX_INLINE_IMAGES = 2

# Only this tool's result may contribute image paths (Task 3 C4): no other tool
# payload, and no model-supplied path, is ever read as an image.
IMAGE_SOURCE_TOOL = "render_page"

_TEXT_MIN_BYTES = 4_000
_WIRE_OVERHEAD_BYTES = 256
_COMPOSE_ATTEMPTS = 4
_ATTACHMENT_FIELDS = (
    "page",
    "pages",
    "page_px",
    "path",
    "width",
    "height",
    "bytes",
    "base64_bytes",
    "sha256",
)


class BcaAdapter:
    """Registry calls behind one guard. Returns the registry's dict verbatim."""

    def __init__(self, guard: Guard) -> None:
        self.guard = guard

    def call(self, name: str, arguments) -> dict:
        arguments = arguments or {}
        try:
            self.guard.check_tool(name)
            self.guard.check_arguments(name, arguments)
            ctx = self.guard.context()
        except GuardError as exc:
            return {
                "ok": False,
                "tool": name,
                "error": str(exc),
                "needs_human": exc.needs_human,
                "guard": exc.code,
            }
        return registry.call_tool(name, arguments, ctx)


_ACTIVE: dict[str, BcaAdapter | None] = {"adapter": None}


def configure(guard: Guard) -> BcaAdapter:
    _ACTIVE["adapter"] = BcaAdapter(guard)
    return _ACTIVE["adapter"]


def reset() -> None:
    _ACTIVE["adapter"] = None


def call(name: str, arguments) -> dict:
    """Adapter-level entry point used by the server and by tests."""
    adapter = _ACTIVE["adapter"]
    if adapter is None:
        return {
            "ok": False,
            "tool": name,
            "error": "adapter not configured: 需要先 configure(Guard(...)) 或用 BCA_RUNTIME_* 环境变量启动",
            "needs_human": True,
        }
    return adapter.call(name, arguments)


# ── 多段 content 与单通道总线预算 ────────────────────────────────


def wire_bytes(result: mcp_types.CallToolResult) -> int:
    """UTF-8 bytes of the content this adapter would put on the wire.

    Measured on the serialized ``CallToolResult`` blocks — not on the source
    payload — so image base64 and text JSON are charged to the same bus and a
    test cannot accidentally verify only one side.
    """
    dumped = [
        block.model_dump(by_alias=True, exclude_none=True, mode="json")
        for block in result.content
    ]
    return serialized_size(dumped)


def _image_source(payload) -> dict | None:
    """``render_page`` results are the only allowed source of image paths."""
    if not isinstance(payload, dict) or payload.get("ok") is not True:
        return None
    if payload.get("tool") != IMAGE_SOURCE_TOOL:
        return None
    images = payload.get("images")
    if not isinstance(images, list) or not images:
        return None
    return payload


def _attachments(blocks: list[dict]) -> dict:
    """Locator-only view of the images sent as their own content blocks."""
    images = [block for block in blocks if block.get("type") == "image"]
    notices = [block for block in blocks if block.get("type") == "text"]
    notice_meta = (notices[0].get("_meta") or {}) if notices else {}
    omitted = notice_meta.get("omitted") or []
    summary: dict = {
        "count": len(images),
        "delivery": "页图只以 MCP image content 块传送；此处仅保留定位信息，不重复 base64。",
        "images": [
            {field: (block.get("_meta") or {}).get(field) for field in _ATTACHMENT_FIELDS}
            for block in images
        ],
        "adapter_truncated": False,
        "image_elided": False,
        "omitted_pages": [],
        "omitted_paths": [],
        "omitted": [],
        "read_failed": [],
        "first_omitted_index": None,
    }
    if notices:
        summary.update({
            "adapter_truncated": notice_meta.get("adapter_truncated"),
            "image_elided": notice_meta.get("image_elided"),
            "omitted_pages": notice_meta.get("omitted_pages") or [],
            "omitted_paths": [record.get("path") for record in omitted],
            "omitted": omitted,
            "read_failed": notice_meta.get("read_failed") or [],
            "first_omitted_index": (notice_meta.get("remaining") or {}).get("first_omitted_index"),
        })
    return summary


def _text_payload(payload: dict, attachments: dict | None) -> dict:
    """Payload copy for the text channel: any base64 is removed, never repeated.

    ``attachments`` goes first so the locator summary is never the value a
    preceding multi-KB field crowds out of the budget.
    """
    view: dict = {}
    if attachments is not None:
        view["attachments"] = attachments
    for key, value in payload.items():
        if key == "image_blocks":
            continue
        view[key] = value
    if "image_blocks" in payload:
        view["image_blocks_removed"] = (
            "image_blocks 的 base64 只能以 image content 块送达；JSON 侧不再重复。"
        )
    return view


def _text_cap(budget: int, used_bytes: int) -> int:
    room = budget - used_bytes - _WIRE_OVERHEAD_BYTES
    preferred = max(room, min(_TEXT_MIN_BYTES, budget - _WIRE_OVERHEAD_BYTES))
    return max(64, min(preferred, budget))


def _content_used(blocks: list[dict]) -> int:
    """Bytes the image and notice blocks already charge to the bus."""
    image_bytes = sum(len(block["data"]) for block in blocks if block.get("type") == "image")
    notice_bytes = sum(
        len(block["text"].encode("utf-8")) for block in blocks if block.get("type") == "text"
    )
    return image_bytes + notice_bytes


def _text_block(payload: dict, blocks: list[dict], budget: int, cap: int | None = None) -> dict:
    attachments = _attachments(blocks) if blocks else None
    limit = _text_cap(budget, _content_used(blocks)) if cap is None else max(64, min(cap, budget))
    text = bounded_result(_text_payload(payload, attachments), max_bytes=limit)
    return {"type": "text", "text": json.dumps(text, ensure_ascii=False, default=str)}


def _image_blocks_for(payload: dict, source: dict | None, budget: int,
                      max_images: int) -> list[dict]:
    """Images are the evidence, so they claim the bus first; text takes the rest.

    ``_TEXT_MIN_BYTES`` is held back so a bounded locator view can always be sent
    alongside; a page that cannot fit even then is omitted by ``image_blocks``
    with ``reason=max_base64`` and an explicit "lower dpi / bbox / one page" hint.
    """
    if source is None:
        return []
    image_budget = max(0, budget - _TEXT_MIN_BYTES - _WIRE_OVERHEAD_BYTES * 3)
    return image_blocks(source, max_images=max_images, max_base64_bytes=image_budget)


def _as_result(content: list[dict], payload: dict) -> mcp_types.CallToolResult:
    blocks: list = []
    for block in content:
        if block.get("type") == "image":
            blocks.append(mcp_types.ImageContent(**block))
        else:
            blocks.append(mcp_types.TextContent(**block))
    return mcp_types.CallToolResult(content=blocks, is_error=payload.get("ok") is not True)


def _wire_budget_fallback(payload: dict, budget: int) -> mcp_types.CallToolResult:
    """Last resort: no image fits the bus at all. Say so with locators, never silence."""
    images = [image for image in payload.get("images") or [] if isinstance(image, dict)]
    view = {key: value for key, value in payload.items() if key != "image_blocks"}
    view["attachments"] = {
        "count": 0,
        "image_elided": True,
        "reason": "wire_budget",
        "wire_budget_bytes": budget,
        "delivery": "页图没有在总线预算内送达；不是工具没有产出页图，按 pages/paths 可定位原文件。",
        "omitted_pages": [page for image in images for page in (image.get("pages") or [])],
        "omitted_paths": [image.get("path") for image in images],
    }
    text = bounded_result(view, max_bytes=max(64, budget - _WIRE_OVERHEAD_BYTES))
    return _as_result(
        [{"type": "text", "text": json.dumps(text, ensure_ascii=False, default=str)}], payload
    )


def to_call_tool_result(
    payload: dict,
    max_bytes: int | None = None,
    max_images: int = MAX_INLINE_IMAGES,
) -> mcp_types.CallToolResult:
    """Map a registry payload onto MCP as bounded multi-block content.

    The image set is fixed first (it is the evidence), then the JSON text block is
    fitted into what remains. The correction loop measures the serialized
    ``CallToolResult``, so the per-block JSON envelope is charged to the same bus
    instead of being wished away with a constant.
    """
    budget = MAX_TRANSPORT_BYTES if max_bytes is None else int(max_bytes)
    source = _image_source(payload)
    blocks = _image_blocks_for(payload, source, budget, max_images)
    used = _content_used(blocks)

    result: mcp_types.CallToolResult | None = None
    cap: int | None = None
    for _attempt in range(_COMPOSE_ATTEMPTS):
        text_block = _text_block(payload, blocks, budget, cap)
        result = _as_result([*blocks, text_block], payload)
        total = wire_bytes(result)
        if total <= budget:
            return result
        text_bytes = len(text_block["text"].encode("utf-8"))
        overhead = total - used - text_bytes
        cap = budget - used - overhead - 32
        if cap < 64:
            break

    if result is not None and wire_bytes(result) <= budget:
        return result
    return _wire_budget_fallback(payload, budget)


class BcaServer(MCPServer):
    """``MCPServer`` whose tools are the BCA registry, schema included."""

    def __init__(self, adapter: BcaAdapter, allowlist=None) -> None:
        super().__init__(name=SERVER_NAME, version=SERVER_VERSION)
        self._adapter = adapter
        self._allowlist = None if not allowlist else frozenset(allowlist)

    def exposes(self, name: str) -> bool:
        return self._allowlist is None or name in self._allowlist

    async def list_tools(self) -> list[mcp_types.Tool]:
        return [
            mcp_types.Tool(
                name=entry["name"],
                description=entry["description"],
                input_schema=entry["inputSchema"],
                _meta={"tags": entry["tags"]},
            )
            for entry in (schema_module.tool_entry(spec) for spec in registry.list_tools())
            if self.exposes(entry["name"])
        ]

    async def call_tool(self, name: str, arguments, context=None) -> mcp_types.CallToolResult:
        if not self.exposes(name):
            return to_call_tool_result({
                "ok": False,
                "tool": name,
                "error": (
                    "工具未在本次 spike 的只读白名单中暴露: {}"
                    "（白名单由 BCA_RUNTIME_TOOL_ALLOWLIST 指定）".format(name)
                ),
                "needs_human": True,
                "guard": "tool_not_exposed",
            })
        return to_call_tool_result(self._adapter.call(name, arguments or {}))


def guard_from_env(env=None) -> Guard:
    values = os.environ if env is None else env
    work_root = values.get("BCA_RUNTIME_WORK_ROOT")
    run_root = values.get("BCA_RUNTIME_RUN_ROOT")
    missing = [
        key
        for key, value in (("BCA_RUNTIME_WORK_ROOT", work_root), ("BCA_RUNTIME_RUN_ROOT", run_root))
        if not value
    ]
    if missing:
        raise GuardError(
            "adapter 配置缺失: {} 未设置（fail closed，不启动 server）".format(", ".join(missing)),
            "config_missing",
            needs_human=True,
        )
    allow_write = (values.get("BCA_RUNTIME_ALLOW_WRITE") or "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }
    return Guard(
        work_root=work_root,
        run_root=run_root,
        pdf_path=values.get("BCA_RUNTIME_PDF") or None,
        allow_write=allow_write,
        write_permit=values.get('BCA_RUNTIME_WRITE_PERMIT'),
        permit_token=values.get('BCA_RUNTIME_PERMIT_TOKEN'),
    )


def allowlist_from_env(env=None) -> tuple[str, ...]:
    """Read-only tool allowlist. Fail closed: no value means "do not start".

    A missing or blank allowlist must never fall back to the whole 30-tool
    registry — that would silently widen the surface this profile exists to
    narrow. The explicit value ``*`` means "all tools" and exists only so the
    Task 2 contract tests can still enumerate every tool.
    """
    values = os.environ if env is None else env
    raw = (values.get("BCA_RUNTIME_TOOL_ALLOWLIST") or "").strip()
    if not raw:
        raise GuardError(
            "BCA_RUNTIME_TOOL_ALLOWLIST 未设置或为空：拒绝启动（fail closed，不暴露全量工具）",
            "config_missing",
            needs_human=True,
        )
    if raw == "*":
        return ("*",)
    entries = tuple(part.strip() for part in raw.split(",") if part.strip())
    if not entries:
        raise GuardError(
            "BCA_RUNTIME_TOOL_ALLOWLIST 只含分隔符：拒绝启动（fail closed）",
            "config_missing",
            needs_human=True,
        )
    return entries


def validate_allowlist(allowlist) -> tuple[str, ...] | None:
    """An allowlist that names an unknown tool is a configuration error, not a guess."""
    if not allowlist:
        return None
    if tuple(allowlist) == ("*",):
        return None
    known = {spec.name for spec in registry.list_tools()}
    unknown = sorted(set(allowlist) - known)
    if unknown:
        raise GuardError(
            "BCA_RUNTIME_TOOL_ALLOWLIST 含未知工具: {}（fail closed，不启动 server）".format(
                ", ".join(unknown)
            ),
            "config_missing",
            needs_human=True,
        )
    return tuple(allowlist)


def build_server(guard: Guard | None = None, allowlist=None) -> BcaServer:
    adapter = configure(guard) if guard is not None else _ACTIVE["adapter"]
    if adapter is None:
        raise GuardError("adapter 未配置，拒绝启动 server", "config_missing", needs_human=True)
    return BcaServer(adapter, allowlist=validate_allowlist(allowlist))


def main() -> int:
    try:
        guard = guard_from_env()
        allowlist = validate_allowlist(allowlist_from_env())
    except GuardError as exc:
        print("bca adapter refuses to start: {}".format(exc), file=sys.stderr)
        return 2
    build_server(guard, allowlist=allowlist).run("stdio")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
