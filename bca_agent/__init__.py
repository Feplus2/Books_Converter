"""BCA Loop v0：半自动修书循环（规则策略库 + 执行器）。"""

__version__ = "0.1.0"

from .loop import run_case  # noqa: F401
from .strategies import STRATEGIES, get_strategy  # noqa: F401
