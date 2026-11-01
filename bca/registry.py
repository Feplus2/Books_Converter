"""BCA 工具注册表：统一 JSON 契约、参数校验、错误包装与调用入口。

每个工具模块用：

    from .registry import tool

    @tool(
        name="pdf_read",
        summary="读真值 PDF 页级文字（含可选 VLM OCR 兜底）",
        params={
            "mode": {"type": "str", "required": False, "default": "page",
                     "enum": ["page", "search", "vlm"]},
            "pages": {"type": "list[int]", "required": False,
                      "desc": "1-based 页码列表，例如 [251, 254]"},
        },
        returns={"pages": "list[{page, has_text, text, quality, ...}]"},
        tags=("pdf", "read"),
    )
    def pdf_read(ctx, params):
        ...
        return {"pages": [...]}

约定：
- fn(ctx, params) 返回 dict；registry 自动补 "ok": true；
- 工具想表达"软失败"可返回 {"ok": false, "error": ...}；
- 可预期失败抛 BcaError；其它异常也统一包住，绝不让 CLI 崩。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

from .context import BcaError

TOOLS = {}


@dataclass
class ToolSpec:
    name: str
    summary: str
    params: dict = field(default_factory=dict)
    returns: dict = field(default_factory=dict)
    tags: tuple = ()
    fn: Callable = None

    def brief(self):
        return {
            "name": self.name,
            "summary": self.summary,
            "tags": list(self.tags),
        }

    def describe(self):
        return {
            "name": self.name,
            "summary": self.summary,
            "tags": list(self.tags),
            "params": self.params,
            "returns": self.returns,
        }


def tool(name, summary, params=None, returns=None, tags=()):
    """注册一个工具。"""

    def decorator(fn):
        if name in TOOLS:
            raise ValueError("工具名重复: {}".format(name))
        TOOLS[name] = ToolSpec(
            name=name,
            summary=summary,
            params=params or {},
            returns=returns or {},
            tags=tuple(tags),
            fn=fn,
        )
        return fn

    return decorator


def get_tool(name):
    spec = TOOLS.get(name)
    if spec is None:
        raise BcaError(
            "未知工具 {}；可用工具: {}".format(name, ", ".join(sorted(TOOLS))))
    return spec


def list_tools(tag=None):
    specs = [TOOLS[k] for k in sorted(TOOLS)]
    if tag:
        specs = [s for s in specs if tag in s.tags]
    return specs


def validate_params(spec, params):
    """只做契约级校验：必填、未知参数（防止 Agent 传错字段被静默忽略）。"""
    if params is None:
        params = {}
    if not isinstance(params, dict):
        raise BcaError("params 必须是 JSON 对象（dict），收到 {}".format(
            type(params).__name__))
    unknown = [k for k in params if k not in spec.params]
    if unknown:
        raise BcaError("未知参数 {}；本工具参数: {}".format(
            ", ".join(sorted(unknown)), ", ".join(sorted(spec.params))))
    missing = [
        k for k, meta in spec.params.items()
        if meta.get("required") and k not in params
    ]
    if missing:
        raise BcaError("缺少必填参数: {}".format(", ".join(sorted(missing))))
    return params


def call_tool(name, params, ctx):
    """统一调用入口：校验 -> 执行 -> 错误包装；永远返回 JSON-able dict。"""
    try:
        spec = get_tool(name)
        params = validate_params(spec, params)
        payload = spec.fn(ctx, params)
        if not isinstance(payload, dict):
            payload = {"result": payload}
        result = {"ok": True, "tool": name}
        result.update(payload)
        return result
    except BcaError as exc:
        return {
            "ok": False,
            "tool": name,
            "error": str(exc),
            "needs_human": bool(exc.needs_human),
        }
    except Exception as exc:  # noqa: BLE001 —— 工具绝不能把异常抛给调用方
        return {
            "ok": False,
            "tool": name,
            "error": "internal error: {}: {}".format(type(exc).__name__, exc),
            "needs_human": False,
        }
