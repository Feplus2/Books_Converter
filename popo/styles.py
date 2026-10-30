"""风格通道注册表（style channel）：popo block 语义风格白名单。

背景（第 5 场，2026-10-30）：书里的特殊排版（章首提要框、诗歌、书信体、长引文…）
在 Stage2 一律退化为普通 text 块，EPUB/TeX/md 只剩普通段落。规则猜不准，改由
**模型读页图/产物后判断语义并标注**，渲染器按白名单还原。

数据面（向后兼容，旧产物零影响）：
- popo block 可选字段 `style`：语义风格名（本文件白名单里的名字）；
- popo block 可选字段 `style_group`：分组标识；连续若干块同一 (style, style_group)
  由渲染器合成**一个**容器（章首提要框通常 3–6 个短块成组）；
- 缺省/空/未知 style = 普通渲染；缺组 = 单块自成一组。**失败方向 = 不动作**：
  绝不乱套样式、绝不丢内容。
- `grouped: False` 的风格（如 code_block）**单块渲染、忽略 style_group**：相邻块
  各自成块，不合成容器（代码/式子行之间不能被合并）。

分工：
- 本模块只放**语义白名单与规范化**（三端共用的判定），避免 EPUB/TeX/md 说法不一；
- 格式映射在渲染器：stage3_epub（HTML/CSS）、stage3_export（md/tex）；
- 写入通道：bca.popo_update 的字段白名单（style/style_group），不新增工具；
- 新增风格流程：docs/BCA-风格词汇.md 写语义+版式证据 → 进 STYLES →
  实现三格式渲染 → 单测（已知样式各格式、未知回退、无字段旧行为不变、组内不丢内容）。

使用：
    from popo.styles import normalize_style, normalize_style_group, is_allowed_style
"""

from __future__ import annotations

# ── 白名单（第 5 场 epigraph；第 6 场 code_block；其余只留扩展位，不做半成品）
STYLES = {
    "epigraph": {
        "label": "章首提要框（boxed epigraph）",
        "desc": "章标题后、正文前的提要文字：居中、斜体、带装饰边框，可多行；"
                "通常一组连续短块，跨章重复出现（same layout every chapter）",
        # 该风格默认需要分组（多行成一个框）；单块也合法（自成一组）
        "grouped": True,
    },
    "code_block": {
        "label": "代码/等宽式子（fenced code）",
        "desc": "行保留的代码/式子/等宽排版：程序式短行、义素结构式、OCR 围栏"
                "（```txt / ```lisp）等。单个 text 块内部自带换行；"
                "不合并段落、不转标点、不翻译、逐行原样保留",
        # 单块风格：相邻 code_block 各自成块，不合成容器（行间不合并）
        "grouped": False,
    },
    # 扩展位（未实现渲染，登记语义与判断依据；实现前不得写进白名单工具面文档）
    # "verse": {"label": "诗歌/分行短句", "desc": "…", "grouped": True},
    # "letter": {"label": "书信体", "desc": "…", "grouped": False},
    # "quote_block": {"label": "长引文", "desc": "…", "grouped": False},
}

ALLOWED_STYLES = frozenset(STYLES)

#: style_group 最大长度（写侧校验；读侧超出视为无组 = 单块渲染）
STYLE_GROUP_MAX_LEN = 64


def is_allowed_style(value) -> bool:
    """写侧校验：是否是可写入白名单的合法风格名（非空、去空白、大小写不敏感）。"""
    if not isinstance(value, str):
        return False
    return value.strip().casefold() in ALLOWED_STYLES


def normalize_style(value):
    """读侧规范化：合法风格名 → 规范小写名；缺省/空/未知 → None（普通渲染）。"""
    if not isinstance(value, str):
        return None
    name = value.strip().casefold()
    return name if name in ALLOWED_STYLES else None


def style_is_grouped(value) -> bool:
    """该风格是否按 style_group 成组渲染（三端共用判定）。

    STYLES[name]["grouped"] 为 False 的风格（如 code_block）单块渲染、
    忽略 style_group，相邻块不合并；缺省/未知/未登记 grouped 的合法风格
    按 True（成组）处理。未知 style 返回 False（本就是普通渲染）。
    """
    name = normalize_style(value)
    if name is None:
        return False
    return bool(STYLES.get(name, {}).get("grouped", True))


def normalize_style_group(value):
    """读侧规范化：合法分组 → 去空白字符串；缺省/空/超长 → None（不成组）。"""
    if not isinstance(value, str):
        return None
    group = value.strip()
    if not group or len(group) > STYLE_GROUP_MAX_LEN:
        return None
    return group


def block_style(block):
    """取块上的规范风格名（None = 普通渲染）。"""
    if not isinstance(block, dict):
        return None
    return normalize_style(block.get("style"))


def block_style_group(block):
    """取块上的规范分组名（None = 单块自成一组）。"""
    if not isinstance(block, dict):
        return None
    return normalize_style_group(block.get("style_group"))
