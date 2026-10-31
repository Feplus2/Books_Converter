"""BCA（Books Converter Agent）工具包 v0.1。

设计目标：把"修一本书的最后一公里"所需的动作封装成稳定 JSON 工具，
供 BCA（内置 Agent / 用户自己的通用 Agent 经 MCP 调用）像人一样翻页、
核对、动手修、验收。

- 契约与调用方式见 bca/README.md 与 bca/registry.py；
- 工具命名是动词短语；读写分离；写工具必须 dry_run + 自动备份 + 可回滚；
- 失败方向 = 不动作（拿不准就 ok=false / needs_human=true，不猜）。
"""

__version__ = "0.1.0"

from .context import BcaContext, BcaError, DEFAULT_POLICY  # noqa: F401
from .registry import (  # noqa: F401
    TOOLS,
    call_tool,
    get_tool,
    list_tools,
)

# 工具模块在这里登记（模块 import 时通过 @tool 注册到 TOOLS）。
# 新增工具模块：写好文件后在此处补一行 from . import <module>。 # noqa
from . import pdf_tools  # noqa: F401
from . import stage1_tools  # noqa: F401
from . import popo_tools  # noqa: F401
from . import structure_tools  # noqa: F401
from . import read_tools  # noqa: F401
from . import safety_tools  # noqa: F401
from . import mutate_tools  # noqa: F401
from . import render_tools  # noqa: F401
from . import epub_read_tools  # noqa: F401
from . import export_tools  # noqa: F401
from . import format_tools  # noqa: F401
from . import diagnose_tools  # noqa: F401
from . import scan_tools  # noqa: F401
from . import audit_tools  # noqa: F401
from . import image_asset_tools  # noqa: F401
from . import footnote_tools  # noqa: F401