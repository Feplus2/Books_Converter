"""Task 3 — page images and bounded tool results, in two separate lanes.

``image_blocks(render_result, max_images, max_bytes, max_base64_bytes)``
    Turn a ``render_page`` registry payload into MCP image content dicts. Each
    dict validates as ``mcp.types.ImageContent`` (``type``/``data``/``mimeType``)
    and carries ``page`` / ``pages`` / ``page_px`` / ``path`` / ``width`` /
    ``height`` / ``bytes`` inside ``_meta`` — MCP keeps ``_meta`` on the wire but
    silently drops unknown top-level fields, so that is the only honest place.

    ``max_bytes`` caps cumulative *raw* PNG bytes; ``max_base64_bytes`` caps what
    actually crosses the wire. The adapter passes the latter, because the shared
    ``MAX_TRANSPORT_BYTES`` bus has to pay for base64 inflation too.

``bounded_result(payload, max_bytes)``
    Keep one tool payload inside the adapter's transport budget by replacing
    oversized values with locator records. The dict then carries
    ``adapter_truncated: true`` and ``remaining`` (locator, kind, item count,
    kept/elided counts, elided locators, identifying samples).

Lane discipline: a tool's own semantic ``truncated`` is never written, rewritten
or removed here. ``adapter_truncated`` only ever reports *transport* bounding.

Failure direction (铁律 0): when unsure, inline less and say more.

- an omitted page image is always listed in the notice with ``reason``, its
  ``page``/``pages`` and its on-disk ``path``;
- an elided list is never rendered as ``[]`` — that would read as "the tool found
  nothing", so it becomes a marker object instead;
- a string cut down to fit says so inside the string itself;
- when the budget is too small for any envelope, the result says
  ``fits: false`` instead of pretending the payload arrived.

Pagination of the notice is index-honest, not "everything after N": because a
later page can still be inlined after an earlier one was skipped, the notice
reports ``remaining.first_omitted_index`` plus the exact ``omitted_indexes`` /
``pages``, and ``all_from_first_omitted`` says whether a "from here on" reading
would be true. (The old ``start_index`` field claimed the latter and was false
whenever an omission was not a suffix; it is gone.)
"""

from __future__ import annotations

import base64
import hashlib
import json
import pathlib
from typing import Any

DEFAULT_MAX_IMAGES = 2
DEFAULT_IMAGE_MAX_BYTES = 4_000_000
DEFAULT_RESULT_MAX_BYTES = 512_000

_ENVELOPE_RESERVE = 600  # adapter_* keys plus one record skeleton
_SMALL_VALUE = 512  # always keep values below this, budget is handled by _shrink_to_fit
_MAX_LOCATORS = 20
_MAX_SAMPLE = 6
_SUMMARY_TEXT_BYTES = 160  # identifying text in a sample; bulk strings stay out
_SUMMARY_BULK_BYTES = 256

_MAGIC = (
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"\xff\xd8\xff", "image/jpeg"),
    (b"GIF87a", "image/gif"),
    (b"GIF89a", "image/gif"),
)


# ── 通用：序列化字节数 ────────────────────────────────────────────


def serialized_size(value: Any) -> int:
    """UTF-8 bytes of the JSON the adapter would put on the wire."""
    return len(json.dumps(value, ensure_ascii=False, default=str).encode("utf-8"))


def _mime_of(raw: bytes) -> str | None:
    for magic, mime in _MAGIC:
        if raw.startswith(magic):
            return mime
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "image/webp"
    return None


def _head_by_bytes(text: str, budget: int) -> str:
    """Longest prefix of ``text`` whose UTF-8 encoding fits ``budget`` bytes."""
    if budget <= 0:
        return ""
    encoded = text.encode("utf-8")
    if len(encoded) <= budget:
        return text
    return encoded[:budget].decode("utf-8", errors="ignore")


def _b64_bytes(raw_len: int) -> int:
    return 4 * ((raw_len + 2) // 3)


def _check_cap(name: str, value: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError("{} 必须是非负整数，收到 {!r}".format(name, value))
    return value


# ── 图像块 ────────────────────────────────────────────────────────


def _image_meta(entry: dict, raw: bytes, base64_len: int) -> dict:
    pages = [page for page in (entry.get("pages") or []) if isinstance(page, int)]
    return {
        "page": pages[0] if len(pages) == 1 else None,
        "pages": pages,
        "page_px": entry.get("page_px") or [],
        "path": entry.get("path"),
        "mode": entry.get("mode"),
        "width": entry.get("width"),
        "height": entry.get("height"),
        "bytes": len(raw),
        "base64_bytes": base64_len,
        # Content hash of the exact bytes that went on the wire: evidence can link
        # a received image back to the file render_page wrote without guessing.
        "sha256": hashlib.sha256(raw).hexdigest(),
    }


def _omit_record(entry: dict, index: int, reason: str, raw_len: int | None = None) -> dict:
    pages = [page for page in (entry.get("pages") or []) if isinstance(page, int)]
    record = {
        "index": index,
        "page": pages[0] if len(pages) == 1 else None,
        "pages": pages,
        "path": entry.get("path"),
        "reason": reason,
    }
    if raw_len is not None:
        record["bytes"] = raw_len
        record["base64_bytes"] = _b64_bytes(raw_len)
    return record


_SIZE_REASONS = frozenset({"max_bytes", "max_base64"})
_SIZE_ADVICE = (
    "单张页图超出传输预算时三选一：降低 dpi（例如 dpi=150）、用 bbox 只渲染目标区域、"
    "或改为只请求 1 页后重新调用 render_page；没内联不等于工具没产出页图。"
)


def _single_page(entry: dict) -> int | None:
    pages = [page for page in (entry.get("pages") or []) if isinstance(page, int)]
    return pages[0] if len(pages) == 1 else None


def _notice(images: list, inlined_indexes: list[int], inlined_pages: list[int],
            omitted: list[dict], read_failed: list[dict], max_images: int, max_bytes: int,
            max_base64_bytes: int | None, inlined_bytes: int,
            inlined_base64_bytes: int) -> dict:
    truncated = bool(omitted)
    remaining = None
    if truncated:
        omitted_indexes = sorted(record["index"] for record in omitted)
        first = omitted_indexes[0]
        remaining = {
            # Non-contiguous safe: pages 2 and 3 can be omitted while page 4 is
            # still inlined, so "start_index" would lie. These fields say exactly
            # which indexes are missing, and whether the old "everything from
            # here on is omitted" reading happens to be true this time.
            "first_omitted_index": first,
            "omitted_indexes": omitted_indexes,
            "pages": [page for record in omitted for page in record["pages"]],
            "paths": [record["path"] for record in omitted],
            "inlined_indexes": list(inlined_indexes),
            "inlined_pages": list(inlined_pages),
            "all_from_first_omitted": omitted_indexes
            == list(range(first, len(images))),
        }
    reasons = sorted({record["reason"] for record in omitted}) or sorted(
        {record["reason"] for record in read_failed}
    )
    lines = [
        "页图未全部内联：内联 {}/{} 张（reason={}）。".format(
            len(inlined_indexes), len(images), ", ".join(reasons)
        ),
        "adapter 上限 max_images={}、max_bytes={}、max_base64_bytes={}；"
        "本次内联原始字节 {}、base64 字节 {}。".format(
            max_images,
            max_bytes,
            "unbounded" if max_base64_bytes is None else max_base64_bytes,
            inlined_bytes,
            inlined_base64_bytes,
        ),
    ]
    if not inlined_indexes:
        lines.append(
            "本次一张页图都没有内联，但工具确实产出了 {} 张：省略页 {} 的 path 与 reason "
            "见 _meta.omitted。".format(len(images), remaining["pages"] if remaining else [])
        )
    if _SIZE_REASONS & set(reasons):
        lines.append(_SIZE_ADVICE)
    lines.append(
        "这不是「工具没有产出页图」：未内联的页与文件见 _meta.omitted / _meta.remaining，"
        "需要看图请按 path 打开文件，或减少页数/降低 dpi 后重新调用 render_page。"
    )
    if read_failed:
        lines.append(
            "另有 {} 张读取失败（见 _meta.read_failed：{}）。".format(
                len(read_failed), ", ".join(sorted({r["reason"] for r in read_failed}))
            )
        )
    meta = {
        "adapter_truncated": truncated,
        "adapter_error": bool(read_failed),
        "inlined": len(inlined_indexes),
        "requested": len(images),
        "max_images": max_images,
        "max_bytes": max_bytes,
        "max_base64_bytes": max_base64_bytes,
        "inlined_bytes": inlined_bytes,
        "inlined_base64_bytes": inlined_base64_bytes,
        "inlined_pages": list(inlined_pages),
        "omitted_pages": [page for record in omitted for page in record["pages"]],
        # "zero images inline" must be a named, greppable state, not a silence.
        "image_elided": bool(truncated) and not inlined_indexes,
        "omitted": omitted,
        "read_failed": read_failed,
        "remaining": remaining,
    }
    return {"type": "text", "text": "\n".join(lines), "_meta": meta}


def image_blocks(render_result, max_images: int = DEFAULT_MAX_IMAGES,
                 max_bytes: int = DEFAULT_IMAGE_MAX_BYTES,
                 max_base64_bytes: int | None = None) -> list[dict]:
    """``render_page`` payload -> MCP image content dicts plus a truncation notice.

    ``max_bytes`` is measured on the *raw* PNG bytes read from disk; base64
    inflation is reported as ``inlined_base64_bytes``. ``max_base64_bytes`` (when
    given) caps the cumulative base64 payload — that is the number the shared
    transport bus is actually charged. Images are considered in tool order; the
    first ones that fit every cap are inlined, every other one is declared in the
    notice.

    Cheap caps are evaluated from the file size before any bytes are read, so an
    over-budget page costs one ``stat`` instead of a full read.
    """
    max_images = _check_cap("max_images", max_images)
    max_bytes = _check_cap("max_bytes", max_bytes)
    if max_base64_bytes is not None:
        max_base64_bytes = _check_cap("max_base64_bytes", max_base64_bytes)

    if not isinstance(render_result, dict) or render_result.get("ok") is not True:
        return []
    images = render_result.get("images")
    if not isinstance(images, list) or not images:
        return []

    blocks: list[dict] = []
    omitted: list[dict] = []
    read_failed: list[dict] = []
    inlined_indexes: list[int] = []
    inlined_pages: list[int] = []
    inlined_bytes = 0
    inlined_base64_bytes = 0

    for index, entry in enumerate(images):
        if not isinstance(entry, dict):
            read_failed.append({"index": index, "page": None, "pages": [], "path": None,
                                "reason": "bad_entry"})
            continue
        path = entry.get("path")
        try:
            raw_len = pathlib.Path(path).stat().st_size if isinstance(path, str) and path else 0
        except OSError:
            read_failed.append(_omit_record(entry, index, "missing_file"))
            continue
        if raw_len <= 0:
            read_failed.append(_omit_record(entry, index, "missing_file"))
            continue
        if len(blocks) >= max_images:
            omitted.append(_omit_record(entry, index, "max_images", raw_len))
            continue
        if inlined_bytes + raw_len > max_bytes:
            omitted.append(_omit_record(entry, index, "max_bytes", raw_len))
            continue
        if (max_base64_bytes is not None
                and inlined_base64_bytes + _b64_bytes(raw_len) > max_base64_bytes):
            omitted.append(_omit_record(entry, index, "max_base64", raw_len))
            continue
        try:
            raw = pathlib.Path(path).read_bytes()
        except OSError:
            read_failed.append(_omit_record(entry, index, "missing_file", raw_len))
            continue
        mime = _mime_of(raw)
        if mime is None:
            read_failed.append(_omit_record(entry, index, "unsupported_image", len(raw)))
            continue

        data = base64.b64encode(raw).decode("ascii")
        blocks.append({
            "type": "image",
            "data": data,
            "mimeType": mime,
            "_meta": _image_meta(entry, raw, len(data)),
        })
        inlined_indexes.append(index)
        page = _single_page(entry)
        if page is not None:
            inlined_pages.append(page)
        inlined_bytes += len(raw)
        inlined_base64_bytes += len(data)

    if omitted or read_failed:
        blocks.append(_notice(images, inlined_indexes, inlined_pages, omitted, read_failed,
                              max_images, max_bytes, max_base64_bytes,
                              inlined_bytes, inlined_base64_bytes))
    return blocks


# ── 结果截断 ──────────────────────────────────────────────────────


def _absorb(summary: dict, key: str, item: Any) -> bool:
    """Copy one identifying field into a sample; bulk strings become a size only."""
    if isinstance(item, str):
        if len(item.encode("utf-8")) > _SUMMARY_BULK_BYTES:
            summary.setdefault("bulk", {})[key] = len(item)
        else:
            summary[key] = _head_by_bytes(item, _SUMMARY_TEXT_BYTES)
        return True
    if isinstance(item, (int, float, bool)) or item is None:
        summary[key] = item
        return True
    if isinstance(item, list) and all(isinstance(part, int) for part in item):
        summary[key] = item
        return True
    return False


def _summary(value: Any, locator: str) -> dict:
    """Small identifying footprint of an elided value (never its bulk).

    Base64 ``data`` and multi-KB text are the payload the adapter just refused to
    send; re-sending a head of them inside the locator would defeat the bound, so
    only their length is reported under ``bulk``.
    """
    summary: dict = {"locator": locator}
    if isinstance(value, str):
        _absorb(summary, "text", value)
        summary["chars"] = len(value)
        return summary
    if isinstance(value, dict):
        fields = 0
        for key, item in value.items():
            if fields >= _MAX_SAMPLE * 2:
                break
            if _absorb(summary, key, item):
                fields += 1
            elif isinstance(item, dict) and serialized_size(item) <= _SMALL_VALUE:
                for sub_key, sub_item in item.items():
                    if _absorb(summary, sub_key, sub_item):
                        fields += 1
        return summary
    if isinstance(value, list):
        summary["items"] = len(value)
        return summary
    summary["value"] = value
    return summary


def _bound_value(key: str, value: Any, room: int) -> tuple[Any, dict]:
    """Replace one oversized value with what still fits plus a locator record."""
    locator = "/{}".format(key)
    size = serialized_size(value)

    if isinstance(value, list):
        kept: list = []
        used = 0
        for item in value:
            item_size = serialized_size(item)
            if used + item_size > room:
                break
            kept.append(item)
            used += item_size
        elided = len(value) - len(kept)
        bounded = kept if kept else {
            "adapter_elided": "list",
            "locator": locator,
            "items": len(value),
            "bytes": size,
        }
        record = {
            "locator": locator,
            "kind": "list",
            "items": len(value),
            "kept": len(kept),
            "elided": elided,
            "bytes": size,
        }
        if elided:
            first = len(kept)
            window = value[first:first + _MAX_LOCATORS]
            record["elided_locators"] = ["{}/{}".format(locator, index)
                                         for index in range(first, first + len(window))]
            record["locators_truncated"] = elided > _MAX_LOCATORS
            record["sample"] = [
                _summary(item, "{}/{}".format(locator, first + offset))
                for offset, item in enumerate(value[first:first + _MAX_SAMPLE])
            ]
        return bounded, record

    if isinstance(value, dict):
        keys = list(value.keys())
        bounded = {
            "adapter_elided": "dict",
            "locator": locator,
            "items": len(keys),
            "keys": keys[:_MAX_LOCATORS],
            "bytes": size,
        }
        record = {
            "locator": locator,
            "kind": "dict",
            "items": len(keys),
            "kept": 0,
            "elided": len(keys),
            "bytes": size,
            "sample": [_summary(value, locator)],
        }
        return bounded, record

    if isinstance(value, str):
        head = _head_by_bytes(value, max(0, room - 80))
        if head:
            bounded_str = "{}…[adapter_elided {} chars of {}]".format(head, len(value) - len(head), len(value))
        else:
            bounded_str = None
        bounded = bounded_str if bounded_str is not None else {
            "adapter_elided": "str",
            "locator": locator,
            "chars": len(value),
            "bytes": size,
        }
        record = {
            "locator": locator,
            "kind": "str",
            "items": 1,
            "kept": 1 if head else 0,
            "elided": 1 if len(head) < len(value) else 0,
            "chars": len(value),
            "kept_chars": len(head),
            "bytes": size,
        }
        return bounded, record

    # Numbers/bools/None have no bulk to remove; _shrink_to_fit handles overflow.
    return value, {
        "locator": locator,
        "kind": type(value).__name__,
        "items": 1,
        "kept": 0,
        "elided": 1,
        "bytes": size,
    }


def _candidate(payload: dict, original: int, max_bytes: int) -> tuple[dict, list[dict]]:
    """Keep small values first, then bound the big ones into locator records.

    Two passes on purpose: a dictionary's key order must not decide who survives.
    Previously a 400 KB string could consume the whole room before a 1 KB
    metadata value was even considered, so the metadata was elided while the bulk
    head survived — the opposite of what a locator view is for.
    """
    kept: dict = {}
    records: list[dict] = []
    pending: list[tuple[str, Any]] = []
    for key, value in payload.items():
        if serialized_size(value) <= _SMALL_VALUE:
            kept[key] = value
        else:
            pending.append((str(key), value))
    for key, value in pending:
        size = serialized_size(value)
        room = max_bytes - serialized_size(kept) - serialized_size(records) - _ENVELOPE_RESERVE
        if size <= room:
            kept[key] = value
            continue
        bounded, record = _bound_value(key, value, room)
        kept[key] = bounded
        records.append(record)
    return kept, records


def _envelope(kept: dict, original: int, max_bytes: int, records: list[dict]) -> dict:
    result = dict(kept)
    result["adapter_truncated"] = True
    result["adapter_original_bytes"] = original
    result["adapter_max_bytes"] = max_bytes
    result["remaining"] = records
    result["adapter_hint"] = (
        "结果超过 adapter 传输上限，超出部分已替换为 remaining 里的定位记录；"
        "ok/truncated 仍是工具原义，adapter_truncated 只表示传输截断。"
    )
    return result


def _trim_records(env: dict, samples: int, locators: int) -> dict:
    trimmed = []
    for record in env.get("remaining") or []:
        item = dict(record)
        if "sample" in item:
            item["sample"] = item["sample"][:samples]
        if "elided_locators" in item:
            item["elided_locators"] = item["elided_locators"][:locators]
        trimmed.append(item)
    return {**env, "remaining": trimmed}


def _minimal_records(env: dict) -> dict:
    minimal = [
        {
            "locator": record.get("locator"),
            "kind": record.get("kind"),
            "items": record.get("items"),
            "kept": record.get("kept"),
            "elided": record.get("elided"),
            "bytes": record.get("bytes"),
        }
        for record in env.get("remaining") or []
    ]
    return {**env, "remaining": minimal}


def _remaining_locators_only(env: dict) -> dict:
    kept = {key: value for key, value in env.items() if key != "remaining"}
    kept["remaining_count"] = len(env.get("remaining") or [])
    kept["remaining_locators"] = [
        record.get("locator") for record in (env.get("remaining") or [])[:10]
    ]
    return kept


def _drop_prose(env: dict) -> dict:
    return {key: value for key, value in env.items() if key not in ("adapter_hint", "error")}


def _drop_markers(env: dict) -> dict:
    """Keep the truth-bearing keys only; markers were only ever summaries."""
    out = {key: value for key, value in env.items() if key in (
        "ok", "tool", "truncated", "needs_human", "error",
        "adapter_truncated", "adapter_original_bytes", "adapter_max_bytes",
        "adapter_hint", "remaining", "remaining_count", "remaining_locators",
    )}
    return out


def _shrink_to_fit(env: dict, max_bytes: int) -> dict:
    """Reduce the envelope stepwise until it fits, never dropping the truth."""
    steps = (
        lambda candidate: candidate,
        lambda candidate: _trim_records(candidate, 1, 5),
        lambda candidate: _trim_records(candidate, 0, 5),
        lambda candidate: _drop_prose(_trim_records(candidate, 0, 0)),
        lambda candidate: _minimal_records(_drop_prose(candidate)),
        lambda candidate: _remaining_locators_only(_drop_prose(candidate)),
        lambda candidate: _drop_markers(_remaining_locators_only(candidate)),
    )
    for step in steps:
        candidate = step(env)
        if serialized_size(candidate) <= max_bytes:
            return candidate
    floor = {
        "ok": env.get("ok"),
        "tool": env.get("tool"),
        "adapter_truncated": True,
        "adapter_original_bytes": env.get("adapter_original_bytes"),
        "adapter_max_bytes": max_bytes,
        "fits": False,
    }
    return floor


def bounded_result(payload, max_bytes: int = DEFAULT_RESULT_MAX_BYTES) -> dict:
    """Return ``payload`` unchanged when it fits, else a bounded, self-describing dict.

    Only top-level values are bounded; a nested oversized value is elided whole at
    its top-level key (``remaining[].locator`` = ``/key``), which matches the flat
    shape registry payloads have today.
    """
    max_bytes = _check_cap("max_bytes", max_bytes)
    if not isinstance(payload, dict):
        return {
            "ok": False,
            "tool": None,
            "error": "bounded_result 只接受 dict，收到 {}".format(type(payload).__name__),
            "needs_human": True,
            "adapter_truncated": False,
        }

    original = serialized_size(payload)
    if original <= max_bytes:
        return payload

    kept, records = _candidate(payload, original, max_bytes)
    env = _envelope(kept, original, max_bytes, records)
    return _shrink_to_fit(env, max_bytes)
