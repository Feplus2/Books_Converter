"""BCA 工具台 CLI：所有工具都能被 JSON 方式调用（为将来 MCP 契约预留）。

用法：
    python -m bca list [--tag read] [--pretty]
    python -m bca describe <tool>
    python -m bca call <tool> --workdir <书的产物目录> [--pdf <真值.pdf>]
                            [--run-dir <会话目录>] [--args '<JSON>'] [--args-file f.json]

输出：stdout 一律是单个 JSON 对象；工具失败时 ok=false 但进程退出码仍为 0
（结构化失败是正常结果，只有用法错误才非 0）。

编码（第 5 场修复）：Windows 默认 GBK 控制台下，工具摘要里的 ⑳ 等字符会让
stdout.write 抛 UnicodeEncodeError（实测 python -m bca list 直接崩）。main() 入口
统一把 sys.stdout 重新配置成 UTF-8；若流不支持 reconfigure，_print 再用 UTF-8/转义兜底，
保证任何控制台都能输出完整 JSON。
"""

from __future__ import annotations

import argparse
import json
import sys

from .context import BcaContext, BcaError
from .registry import call_tool, get_tool, list_tools


def _ensure_utf8_stdout():
    """把 sys.stdout 切到 UTF-8（GBK 控制台下 ⑳ 等字符否则会 UnicodeEncodeError）。

    StringIO / 测试 capture 没有 reconfigure 方法 -> 跳过（它们本来不会编码失败）。
    返回是否成功 reconfigure（仅用于诊断/测试断言）。
    """
    stream = sys.stdout
    reconfigure = getattr(stream, "reconfigure", None)
    if reconfigure is None:
        return False
    try:
        reconfigure(encoding="utf-8", errors="replace")
        return True
    except (TypeError, ValueError, OSError):
        return False


def _write(text):
    try:
        sys.stdout.write(text)
    except UnicodeEncodeError:
        # 兜底：stdout 不能改编码时按 UTF-8 字节写 buffer；再不行写成 JSON 可解析的转义
        buffer = getattr(sys.stdout, "buffer", None)
        if buffer is not None:
            buffer.write(text.encode("utf-8", errors="replace"))
            buffer.flush()
        else:
            sys.stdout.write(
                text.encode("ascii", "backslashreplace").decode("ascii"))


def _print(obj):
    _write(json.dumps(obj, ensure_ascii=False, indent=2) + "\n")


def _parse_args(raw, args_file):
    if args_file:
        try:
            with open(args_file, "r", encoding="utf-8") as f:
                data = json.load(f)
        except OSError as exc:
            raise BcaError("读 --args-file 失败: {}".format(exc))
        except ValueError as exc:
            raise BcaError("--args-file JSON 解析失败: {}".format(exc))
        if not isinstance(data, dict):
            raise BcaError("--args-file 顶层必须是 JSON 对象")
        return data
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except ValueError as exc:
        raise BcaError("--args JSON 解析失败: {}".format(exc))
    if not isinstance(data, dict):
        raise BcaError("--args 顶层必须是 JSON 对象")
    return data


def main(argv=None):
    _ensure_utf8_stdout()
    parser = argparse.ArgumentParser(
        prog="bca", description="BCA 工具台（JSON 契约命令行）")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_list = sub.add_parser("list", help="列出全部工具")
    p_list.add_argument("--tag", default=None)
    p_list.add_argument("--pretty", action="store_true")

    p_desc = sub.add_parser("describe", help="查看一个工具的完整契约")
    p_desc.add_argument("name")

    p_call = sub.add_parser("call", help="调用一个工具")
    p_call.add_argument("name")
    p_call.add_argument("--workdir", required=True)
    p_call.add_argument("--run-dir", default=None)
    p_call.add_argument("--pdf", default=None)
    p_call.add_argument("--args", default="{}")
    p_call.add_argument("--args-file", default=None)

    args = parser.parse_args(argv)

    try:
        if args.cmd == "list":
            specs = list_tools(args.tag)
            if args.pretty:
                _print({"ok": True, "count": len(specs),
                        "tools": [s.describe() for s in specs]})
            else:
                _print({"ok": True, "count": len(specs),
                        "tools": [s.brief() for s in specs]})
            return 0
        if args.cmd == "describe":
            spec = get_tool(getattr(args, "name"))
            _print({"ok": True, "tool": spec.describe()})
            return 0
        # call
        params = _parse_args(args.args, args.args_file)
        ctx = BcaContext(args.workdir, run_dir=args.run_dir, pdf_path=args.pdf)
        result = call_tool(args.name, params, ctx)
        _print(result)
        return 0 if result.get("ok") else 1
    except BcaError as exc:
        _print({"ok": False, "error": str(exc), "needs_human": True})
        return 2


if __name__ == "__main__":
    sys.exit(main())
