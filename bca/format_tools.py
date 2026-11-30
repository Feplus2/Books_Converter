"""BCA 渲染层工具：check_format_consistency（三格式一致性体检）。

为什么保持独立工具（第 5 场工具治理审计结论）：本工具是"同一本书三种格式之间"的
不变量体检（文本覆盖/标题/脚注/封面），而 compare_epub_text 是"改前/改后两版 EPUB"
的差异归因（real_loss/boundary），语义、输入、返回契约完全不同；硬塞成
format_audit(mode=...) 只会让两者契约都变糊。质量优先，故不合并。

本工具对同一本书的三种产物做只读对照，暴露渲染层格式间
不一致（P5：EPUB 前页脚注丢失；P3a：标题/目录残留上标；封面行缺失；文本块丢失等）：
- 文本覆盖：popo 指定类型块归一后取前 40 字 needle，在各格式纯文本里找；
- 标题：popo title 块是否出现在 EPUB nav anchor + h1-6、MD 标题行、TEX 标题命令实参里；
- 脚注：popo page_footnote 块（归一 ≥10 字）在三种格式里是否都存在；
- 封面：三格式是否都引用 cover.jpg（include_cover=true 时**必须三格式全 present**
  才判一致；三格式全缺或部分缺都判不一致，cover.all_missing / present_count /
  missing_formats / detail 明确说明）；
- 排除面：structure.front_matter/back_matter 中 keep=false 的页与 noise_ranges 页
  （封面/印刷目次等明确不渲染的内容）不参与文本/标题/脚注比对，见 excluded。

失败方向 = 不动作：某格式产物缺失/读不了只在该格式记 error，不抛；consistent 由
各项计数汇总。只读，不写盘。

近似口径（与 note 一致）：跨格式比对前统一归一——全角标点折半角、dash/横线变体
（—、―、─、－…）统一折成 "-"、ASCII 大小写折叠、压掉全部空白、去 HTML 标签、
去 LaTeX 上标/脚注引用标记；EPUB 正文排除 nav.xhtml（标题另查 nav anchor + h1-6）；
MD 去图片/链接/标题符号/脚注引用，并把 Markdown 表格语法（|---| 分隔行、行内 "|"）
剥成单元格文本（否则 popo table 块会被误报缺失）；TEX 去命令名保留花括号实参、
脚注正文单独计入、数学段做近似降级（\\times→× 等，保留数字与常见符号）、
去注释行/换行命令/~。因此这是近似文本比对，不判标点宽度与数学排版差异。
"""

from __future__ import annotations

import html
import re
import zipfile

from .context import BcaError
from .footnote_tools import _block_marker_occurrences, _symbol_note_keys_by_page
from .pdf_tools import optional_bool, optional_int, optional_str_list
from .registry import tool

FORMATS = ("epub", "md", "tex")
BLOCK_TYPES = ("text", "title", "page_footnote", "image_caption",
               "table_caption", "image_footnote", "table_footnote", "table")
FOOTNOTE_MIN_CHARS = 10
NEEDLE_LEN = 40
FOOTNOTE_NEEDLE_LEN = 30
TITLE_MIN_FUZZY = 4
SAMPLE_SNIPPET_CHARS = 80
ERROR_MAX_CHARS = 300

_WS_RE = re.compile(r"\s+")
# 只剥"像标签"的片段：'<' 后必须紧跟字母（或 /字母）且不含 '<'。
# 旧口径 r"<[^>]+>" 会把数学不等式（'a < b 且 c > d'）当标签整段吞掉
# （math-stress 实测 gaoshu md 614K→361K，一处吞 551 字符含目标句）。
_TAG_RE = re.compile(r"</?[A-Za-z][A-Za-z0-9:_-]*(?:\s[^<>]*?)?/?>")
_SCRIPT_RE = re.compile(r"<(script|style)\b.*?</\1\s*>", re.S | re.I)
_LATEX_SUP_RE = re.compile(r"\$\^\{[^}]*\}\$|\^\{[^}]*\}")
_HTML_SUP_RE = re.compile(r"<sup\b[^>]*>.*?</sup>", re.S | re.I)
_MD_FN_REF_RE = re.compile(r"\[\^[^\]]*\]")
_MD_NUM_REF_RE = re.compile(r"\[[0-9]{1,3}\]")
_MD_IMG_RE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_MD_LINK_RE = re.compile(r"\[([^\]]*)\]\([^)]*\)")
_MD_HEAD_RE = re.compile(r"^[ \t]*#{1,6}[ \t]*", re.M)
_MD_QUOTE_RE = re.compile(r"^[ \t]*>[ \t]?", re.M)
#: Markdown 表格的分隔行字符集（|---| 行整行丢弃；行内 "|" 当单元格分隔符去掉）
_MD_TABLE_CHARS = frozenset("|-: \t")

#: 全角标点 -> 半角（跨格式比对时抹平排版差异）
_PUNCT_MAP = str.maketrans({
    "，": ",", "。": ".", "：": ":", "；": ";", "！": "!", "？": "?",
    "（": "(", "）": ")", "【": "[", "】": "]", "“": "\"", "”": "\"",
    "‘": "'", "’": "'", "、": ",", "—": "-", "–": "-", "～": "~",
    "·": ".", "\u3000": " ",
    # dash/horizontal-bar 变体：popo 里可能是 U+2500「─」，TeX/md 渲染成 U+2014
    # 「—」或 ASCII "-"；不统一会把同一句判成 missing（izuno id=2505 实证）。
    "―": "-", "‐": "-", "‑": "-", "‒": "-", "−": "-",
    "─": "-", "━": "-", "﹘": "-", "﹣": "-",
})

#: TEX 数学段近似降级用的符号表
_MATH_SYMBOLS = {
    "\\times": "×", "\\ldots": "…", "\\dots": "…", "\\cdot": "·",
    "\\sim": "~", "\\leq": "≤", "\\geq": "≥", "\\to": "→",
    "\\rightarrow": "→", "\\pm": "±", "\\mp": "∓", "\\infty": "∞",
    "\\searrow": "↘", "\\nearrow": "↗",
}
_ROMAN_MAP = str.maketrans({
    "Ⅰ": "I", "Ⅱ": "II", "Ⅲ": "III", "Ⅳ": "IV", "Ⅴ": "V", "Ⅵ": "VI",
    "Ⅶ": "VII", "Ⅷ": "VIII", "Ⅸ": "IX", "Ⅹ": "X", "Ⅺ": "XI", "Ⅻ": "XII",
    "ⅰ": "i", "ⅱ": "ii", "ⅲ": "iii", "ⅳ": "iv", "ⅴ": "v", "ⅵ": "vi",
    "ⅶ": "vii", "ⅷ": "viii", "ⅸ": "ix", "ⅹ": "x", "ⅺ": "xi", "ⅻ": "xii",
})

_CIRCLED = "①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳"
_TEX_SENTINELS = {
    "\\$": "\u0001", "\\%": "\u0002", "\\&": "\u0003", "\\_": "\u0004",
    "\\#": "\u0005", "\\{": "\u0006", "\\}": "\u0007",
}
_TEX_SENTINEL_BACK = {value: key[1:] for key, value in _TEX_SENTINELS.items()}
_TEX_FOOTNOTE_RE = re.compile(r"\\(?:footnote|footnotetext)\*?(?:\[[^\]]*\])?\{", re.S)
_TEX_TITLE_RE = re.compile(
    r"\\(?:part|chapter|section|subsection|subsubsection|paragraph|subparagraph)"
    r"\*?(?:\[[^\]]*\])?\s*\{((?:[^{}]|\{[^{}]*\})*)\}")


# ---------------------------------------------------------------------------
# 跨格式归一
# ---------------------------------------------------------------------------

def _strip_tags(fragment):
    if not isinstance(fragment, str):
        return ""
    text = _SCRIPT_RE.sub(" ", fragment)
    text = _HTML_SUP_RE.sub("", text)
    text = _TAG_RE.sub(" ", text)
    return html.unescape(text)


def _narrow(text):
    """全角 ASCII 区（！..～）折半角。"""
    out = []
    for ch in text:
        code = ord(ch)
        if 0xFF01 <= code <= 0xFF5E:
            out.append(chr(code - 0xFEE0))
        else:
            out.append(ch)
    return "".join(out)


def _fold_ascii(text):
    return "".join(chr(ord(ch) + 32) if "A" <= ch <= "Z" else ch
                   for ch in text)


def normalize(text):
    """匹配口径：全角折半角 + 标点归并 + 压白 + ASCII 折叠。"""
    if not isinstance(text, str):
        return ""
    # C5-G5 第二轮：跨格式归一去掉反斜杠转义工件（popo/md/epub 里 \~、\* 等，
    # TeX 侧命令剥离后本来就不留反斜杠；失败方向=少报，避免转义写法造成假缺失）。
    text = text.replace(chr(92), "")
    # 圈码引用标记（①-⑳/㉑-㉟）跨格式呈现不同（正文/上标/命令），比对前统一剔除
    text = re.sub(r"[①-⑳㉑-㉟]", "", text)
    text = _narrow(text).translate(_PUNCT_MAP).translate(_ROMAN_MAP)
    text = _WS_RE.sub("", text)
    text = re.sub(r"-{2,}", "-", text)
    text = re.sub(r"\.{2,}", ".", text)
    return _fold_ascii(text)


def _clip(text, limit=SAMPLE_SNIPPET_CHARS):
    if not isinstance(text, str):
        return ""
    text = _WS_RE.sub(" ", text).strip()
    if len(text) <= limit:
        return text
    return text[:limit] + "…"


def _display_text(fragment):
    """去标签/实体后的可读文本（snippet 用，保留单空格）。"""
    return _WS_RE.sub(" ", _strip_tags(fragment)).strip()


#: 块内公式段（行间 $$..$$ / 行内 $..$）——needle 只取公式之间的纯文本段
_MATH_SEG_RE = re.compile(r"\$\$.*?\$\$|\$[^$\n]*\$", re.S)
_CURRENCY_SIGN_RE = re.compile(
    r"\$(?=\d[\d,]*(?:\.\d+)?(?:"
    r"\s+(?:per\s+day|million|billion|in|a\s+(?:year|month))\b"
    r"|,\s+compared\b))", re.I)
_CURRENCY_SENTINEL = "\u0008"


def _protect_currency_signs(text):
    return _CURRENCY_SIGN_RE.sub(_CURRENCY_SENTINEL, text)


def _coverage_needle(content, for_footnote=False, allow_compact_symbol=False):
    """popo 块 -> 文本覆盖 needle：去标签/LaTeX 上标/脚注引用后归一取前 40 字。

    C5-G5：块内含公式时，needle 不能直接把 LaTeX 源码计入（md/tex 会渲染成
    不同数学表示，数学密集书因此系统性误报；hanyu 509 条 missing 实证）。
    失败方向=少报：needle 只取公式之间的最长纯文本段（该段三格式都会保留）；
    纯公式块返回空 needle（不参与比对），绝不猜。
    allow_compact_symbol 仅在调用方确认块为 page_footnote 时启用；
    私有旧调用缺省不剥无空格星号，避免把成对强调误判为注号。
    """
    text = _HTML_SUP_RE.sub("", content)
    text = _strip_tags(text)
    text = _LATEX_SUP_RE.sub("", text)
    if for_footnote:
        text = re.sub(
            r"^\s*(?:[①-⑳]|\[\^?[0-9]{1,3}\]|[0-9]{1,3}[.、．:：)\]]|[0-9]{1,3}\s+(?=[A-Z][A-Za-z]))?\s*",
            "", text)
        if allow_compact_symbol:
            text = re.sub(r"^\s*[*†‡§¶]\s*", "", text)
        else:
            text = re.sub(r"^\s*[*†‡§¶](?=\s)", "", text)
    text = _MD_FN_REF_RE.sub("", text)
    text = _MD_NUM_REF_RE.sub("", text)
    # TeX 侧命令剥离后不会留下反斜杠（\textbackslash{} → *），needle 同步去掉
    # 反斜杠转义工件，否则 popo 的 "\*" 与 TeX 的 "*" 对不上（hanyu id1781 实测）。
    text = text.replace("\\", "")
    if not for_footnote and "$" in text:
        text = _protect_currency_signs(text)
        segments = [seg for seg in _MATH_SEG_RE.split(text) if normalize(seg)]
        if not segments:
            return ""
        text = max(segments, key=lambda seg: len(normalize(seg)))
        text = text.replace(_CURRENCY_SENTINEL, "$")
    return normalize(text)[:NEEDLE_LEN]


def _footnote_needle(content, allow_compact_symbol=False):
    return _coverage_needle(
        content, for_footnote=True,
        allow_compact_symbol=allow_compact_symbol)[:FOOTNOTE_NEEDLE_LEN]


# ---------------------------------------------------------------------------
# MD / TEX 纯文本清洗
# ---------------------------------------------------------------------------

def _strip_md_table_syntax(text):
    """去掉 Markdown 表格语法（表格分隔行 + 行内 "|"），保留单元格文本。

    popo 的 table 块是 HTML（单元格文本直接相接），md 导出成 pipe table 后
    单元格之间多 "|"、表头/分隔行多 "---"；不剥掉会让 table 块在跨格式比对中
    被误报 missing（izuno id=3327 版权页表格实证）。失败方向=少报：只动表格行，
    不删任何单元格文本（"|" 换成空格，normalize 随后压白）。
    """
    lines = []
    for line in text.splitlines():
        stripped = line.strip()
        if (stripped and set(stripped) <= _MD_TABLE_CHARS
                and "|" in stripped and "-" in stripped):
            continue  # 分隔行 |---| / |:--:| 无正文
        lines.append(line.replace("|", " "))
    return "\n".join(lines)


def _clean_md(raw_text):
    text = _SCRIPT_RE.sub(" ", raw_text)
    # 已核金额语境的 $ 不是公式定界符，保护到两轮数学清理后再恢复。
    text = _protect_currency_signs(text)
    # 数学段先整体剔除再剥标签：md 保留的 $a<b$ 里的 '<' 会被旧 _TAG_RE 当标签
    # 吞掉（math 密集书 check_format 系统性误报，2026-10-31 修复）。
    text = _MATH_SEG_RE.sub(" ", text)
    text = _strip_tags(text)
    text = _MD_IMG_RE.sub(" ", text)
    text = _MD_LINK_RE.sub(lambda match: match.group(1), text)
    text = _MD_FN_REF_RE.sub(" ", text)
    text = _MD_NUM_REF_RE.sub(" ", text)
    text = _MD_HEAD_RE.sub(" ", text)
    text = _MD_QUOTE_RE.sub(" ", text)
    text = _strip_md_table_syntax(text)
    # C5-G5 第二轮：md 保留的 $...$ 数学源码与 popo needle（已剔公式段）不对齐，
    # 跨格式比对前先整体剔除公式段（失败方向=少报；数学块 needle 另已跳过）。
    text = _MATH_SEG_RE.sub(" ", text)
    return text.replace(_CURRENCY_SENTINEL, "$")


def _tex_extract_brace(text, start):
    """start 指向 '{' 之后，返回 (实参, 结束下标)；支持嵌套花括号。"""
    depth = 1
    index = start
    while index < len(text):
        ch = text[index]
        if ch == "\\":
            index += 2
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[start:index], index + 1
        index += 1
    return text[start:], len(text)


def _tex_math_text(segment):
    """数学段近似降级：保留数字/常见符号，去掉上下标与未知命令。"""
    segment = re.sub(r"\\hspace\*?\{[^{}]*\}", " ", segment)
    segment = re.sub(r"\^\s*\{[^{}]*\}", "", segment)
    segment = re.sub(r"_\s*\{[^{}]*\}", "", segment)
    segment = re.sub(
        r"\\textcircled\s*\{([0-9]{1,2})\}",
        lambda match: (_CIRCLED[int(match.group(1)) - 1]
                       if 1 <= int(match.group(1)) <= 20 else ""),
        segment)
    for command, symbol in _MATH_SYMBOLS.items():
        if command in ("\\searrow", "\\nearrow"):
            # These newly supported commands must not guess longer macro names.
            segment = re.sub(re.escape(command) + r"(?![A-Za-z@])", symbol, segment)
        else:
            segment = segment.replace(command, symbol)
    segment = re.sub(r"\\[a-zA-Z@]+\*?", " ", segment)
    segment = segment.replace("{", " ").replace("}", " ")
    # 数学里的 '<' '>' 先换成全角再交给 _strip_tags：否则 a<b>c 会被当 HTML
    # 标签吃掉（normalize 的 _narrow 会把全角折回半角，匹配口径不变）。
    segment = segment.replace("<", "＜").replace(">", "＞")
    return " " + segment + " "


def _tex_to_text(body):
    body = _protect_currency_signs(body)
    # 标题编号间距命令先整体去掉（即使被数学切分吃掉也不会留下 0.45em 数字）
    body = re.sub(r"\\hspace\*?\{[^{}]*\}", " ", body)
    # 脚注上标写法：$\textasciicircum{}\{\textcircled{1}\}\$（末尾 $ 已变哨兵）
    body = re.sub(r"\$[^$\u0001]{0,120}\u0001", " ", body)
    body = re.sub(r"(?<!\$)\$\$(?!\$).*?(?<!\$)\$\$(?!\$)",
                  lambda match: _tex_math_text(match.group(0)), body, flags=re.S)
    body = re.sub(r"\$([^$]*)\$",
                  lambda match: _tex_math_text(match.group(1)), body)
    body = re.sub(r"\\\\", " ", body)
    # C5-G5：标题编号间距 \hspace{0.45em}（T3 修复引入）带参数，generic 命令剥离
    # 会留下 "0.45em" 打断标题匹配 → 先整体去掉（hanyu/liuqing 大量标题误报根因）。
    # 字体符号的临时标记与 _TEX_SENTINELS 的转义标记分开，避免改写 $、%、&。
    body = body.replace(chr(92) + "textasciitilde", "\ue001")
    body = body.replace(chr(92) + "textasciicircum", "\ue002")
    body = body.replace(chr(92) + "textbackslash", "\ue003")
    body = re.sub(r"\\hspace\*?\{[^{}]*\}", " ", body)
    # \textcircled{N} → 圈码字符（脚注编号在 TeX 脚注正文里是命令形式，
    # 不还原会被拆成数字而匹配不上 popo 的 ①②，hanyu id2626 实测）。
    body = re.sub(
        r"\\textcircled\s*\{([0-9]{1,2})\}",
        lambda match: (_CIRCLED[int(match.group(1)) - 1]
                       if 1 <= int(match.group(1)) <= 20 else " "),
        body)
    body = re.sub(r"\\[a-zA-Z@]+\*?(?:\[[^\]]*\])?", " ", body)
    body = body.replace("{", " ").replace("}", " ").replace("~", " ")
    body = body.replace("\ue001", "~").replace("\ue002", "^").replace("\ue003", "")
    for sentinel, original in _TEX_SENTINEL_BACK.items():
        body = body.replace(sentinel, original)
    # TeX 成对引号 ligature：第四场 FIXLOG 071 后 tex 导出把 ASCII " 转成
    # ``…''，不还原成直引号会让含引号的正文/脚注在跨格式比对里被误报 missing
    # （与 normalize 把 “” 折成直引号同口径；单反引号 → 单引号）。
    body = body.replace("``", '"').replace("''", '"').replace("`", "'")
    return _strip_tags(body.replace(_CURRENCY_SENTINEL, "$"))


def _clean_tex(raw_text):
    """返回 (正文文本, 脚注文本)：正文不含 \\footnote{} 内联内容（避免打断 needle）。"""
    text = raw_text
    for old, new in _TEX_SENTINELS.items():
        text = text.replace(old, new)
    lines = [re.sub(r"%.*$", "", line) for line in text.splitlines()]
    text = "\n".join(lines)
    footnotes = []
    parts = []
    pos = 0
    while True:
        match = _TEX_FOOTNOTE_RE.search(text, pos)
        if not match:
            break
        parts.append(text[pos:match.start()])
        argument, end = _tex_extract_brace(text, match.end())
        footnotes.append(argument)
        parts.append(" ")
        pos = end
    parts.append(text[pos:])
    body = _tex_to_text("".join(parts))
    footnote_text = _tex_to_text("\n".join(footnotes))
    return body, footnote_text


# ---------------------------------------------------------------------------
# 产物定位与各格式抽取（失败只记 error）
# ---------------------------------------------------------------------------

def _newest(files):
    return max(files, key=lambda path: (path.stat().st_mtime, path.name))


def _error_text(exc):
    text = "{}: {}".format(type(exc).__name__, exc)
    return text[:ERROR_MAX_CHARS]


def _locate_epub(ctx):
    directory = ctx.workdir / "epub"
    if not directory.is_dir():
        raise BcaError("找不到 EPUB 目录: {}".format(directory))
    files = [path for path in directory.glob("*.epub") if path.is_file()]
    if not files:
        raise BcaError("EPUB 目录下没有 .epub: {}".format(directory))
    return _newest(files).resolve()


def _read_epub_format(path):
    with zipfile.ZipFile(str(path)) as archive:
        names = archive.namelist()
        xhtml = [name for name in names
                 if name.lower().endswith((".xhtml", ".html", ".htm"))]
        if not xhtml:
            raise BcaError("EPUB 里找不到 xhtml: {}".format(path))
        nav_files = [name for name in xhtml if "nav" in name.lower()]
        body_files = [name for name in xhtml if name not in nav_files]
        raws = {name: archive.read(name).decode("utf-8", errors="replace")
                for name in xhtml}
        opf_files = [name for name in names if name.endswith(".opf")]
        opf_raw = (archive.read(opf_files[0]).decode("utf-8", errors="replace")
                   if opf_files else "")
    body_text = " ".join(
        _strip_tags(re.sub(r"<math\b.*?</math>", " ", raws[name], flags=re.S | re.I))
        for name in body_files)
    nav_titles = []
    for name in nav_files:
        for match in re.finditer(r"<a\b[^>]*>(.*?)</a>", raws[name],
                                 re.S | re.I):
            title = normalize(_strip_tags(match.group(1)))
            if title:
                nav_titles.append(title)
    headings = []
    for name in body_files:
        for match in re.finditer(r"<h([1-6])\b[^>]*>(.*?)</h\1\s*>",
                                 raws[name], re.S | re.I):
            heading = normalize(_strip_tags(match.group(2)))
            if heading:
                headings.append(heading)
    cover_path = next((name for name in names
                       if name.lower().endswith("images/cover.jpg")), None)
    cover_meta = bool(re.search(r"cover-image|name=[\"']cover[\"']", opf_raw,
                                re.I))
    return {
        "source": str(path),
        "body": body_text,
        "title_candidates": nav_titles + headings,
        "footnote_text": "",
        "cover_present": bool(cover_path) or cover_meta,
        "cover_detail": (cover_path if cover_path
                         else ("content.opf cover 元数据" if cover_meta
                               else "未发现 cover.jpg")),
    }


def _locate_md(ctx):
    directory = ctx.workdir / "md"
    if not directory.is_dir():
        raise BcaError("找不到 md 目录: {}".format(directory))
    root_files = [path for path in directory.glob("*.md") if path.is_file()]
    if root_files:
        return _newest(root_files).resolve()
    bundles = sorted(path for path in directory.iterdir()
                     if path.is_dir() and path.name.endswith("_md")
                     and (path / "index.md").is_file())
    if bundles:
        return bundles[0].resolve()
    raise BcaError("md 目录下找不到 *.md 或 <stem>_md/index.md: {}".format(directory))


def _read_md_format(path):
    if path.is_dir():  # bundle 形态：index + chapters 拼接
        files = [path / "index.md"]
        files += [item for item in sorted(path.rglob("*.md"))
                  if item != path / "index.md"]
        raw = "\n".join(item.read_text(encoding="utf-8") for item in files
                        if item.is_file())
        source = str(path / "index.md")
    else:
        raw = path.read_text(encoding="utf-8")
        source = str(path)
    text = _clean_md(raw)
    titles = []
    for line in raw.splitlines():
        stripped = line.lstrip()
        if not stripped.startswith("#"):
            continue
        heading = re.sub(r"^#{1,6}[ \t]*", "", stripped).strip()
        heading = re.sub(r"[ \t]*#+[ \t]*$", "", heading).strip()
        if heading:
            title = normalize(_MD_FN_REF_RE.sub("", heading))
            if title:
                titles.append(title)
    cover_lines = [line.strip() for line in raw.splitlines()
                   if "cover.jpg" in line]
    return {
        "source": source,
        "body": text,
        "title_candidates": titles,
        "footnote_text": "",
        "cover_present": bool(cover_lines),
        "cover_detail": (cover_lines[0][:120] if cover_lines
                         else "未发现 cover.jpg"),
    }


def _locate_tex(ctx):
    directory = ctx.workdir / "tex"
    if not directory.is_dir():
        raise BcaError("找不到 tex 目录: {}".format(directory))
    files = [path for path in directory.glob("*.tex") if path.is_file()]
    if not files:
        raise BcaError("tex 目录下没有 .tex: {}".format(directory))
    return _newest(files).resolve()


def _read_tex_format(path):
    raw = path.read_text(encoding="utf-8")
    body, footnote_text = _clean_tex(raw)
    titles = []
    for match in _TEX_TITLE_RE.finditer(raw):
        title = normalize(_tex_to_text(match.group(1)))
        if title:
            titles.append(title)
    cover_detail = ""
    if "includegraphics" in raw and "cover.jpg" in raw:
        for line in raw.splitlines():
            if "includegraphics" in line and "cover.jpg" in line:
                cover_detail = line.strip()[:120]
                break
        cover_present = True
    else:
        cover_present = False
        cover_detail = "未发现 includegraphics{cover.jpg}"
    return {
        "source": str(path),
        "body": body,
        "title_candidates": titles,
        "footnote_text": footnote_text,
        "cover_present": cover_present,
        "cover_detail": cover_detail,
    }


_LOADERS = {
    "epub": (_locate_epub, _read_epub_format),
    "md": (_locate_md, _read_md_format),
    "tex": (_locate_tex, _read_tex_format),
}


def _load_format(ctx, name):
    locate, read = _LOADERS[name]
    try:
        path = locate(ctx)
        data = read(path)
    except Exception as exc:  # noqa: BLE001 —— 契约：单格式读不到只记 error
        return {"error": _error_text(exc), "source": None}
    data["error"] = None
    return data


# ---------------------------------------------------------------------------
# 匹配
# ---------------------------------------------------------------------------

def _title_hit(title_norm, candidates):
    """标题命中：归一后完全相等，或互相包含且较长一方 ≥6 字（容忍目录富化）。"""
    if not title_norm:
        return False
    for candidate in candidates:
        if not candidate:
            continue
        if candidate == title_norm:
            return True
        if (title_norm in candidate or candidate in title_norm) \
                and max(len(title_norm), len(candidate)) >= TITLE_MIN_FUZZY:
            return True
    return False


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _block_content(block):
    content = block.get("content")
    return content if isinstance(content, str) else ""


#: structure 里"明确不渲染"的前/后页来源
_MATTER_KEYS = ("front_matter", "back_matter")


def _ignored_pages(structure):
    """返回 structure 明确不渲染的扫描页集合（只读口径，不因脏数据扩大范围）。

    - front_matter / back_matter 中 keep is False 的页（如封面、印刷目次：
      由 nav 承载/有意略过，不参与三格式正文比对）；
    - noise_ranges（blank_page 等噪音页）。
    失败方向=不动作：字段缺失/类型异常一律跳过，绝不猜测扩大排除面。
    """
    pages = set()
    if not isinstance(structure, dict):
        return pages
    for key in _MATTER_KEYS:
        entries = structure.get(key)
        if not isinstance(entries, list):
            continue
        for entry in entries:
            if not isinstance(entry, dict) or entry.get("keep") is not False:
                continue
            start = entry.get("page_start")
            end = entry.get("page_end")
            if not _is_int(start) or not _is_int(end) or start > end:
                continue
            pages.update(range(start, end + 1))
    noises = structure.get("noise_ranges")
    if isinstance(noises, list):
        for noise in noises:
            if not isinstance(noise, dict):
                continue
            start = noise.get("page_start")
            end = noise.get("page_end")
            if _is_int(start) and _is_int(end) and start <= end:
                pages.update(range(start, end + 1))
            raw_pages = noise.get("pages")
            if isinstance(raw_pages, list):
                pages.update(p for p in raw_pages if _is_int(p))
    return pages


def _page_of(block):
    return block.get("page") if isinstance(block, dict) else None


def _split_ignored(blocks, ignored_pages):
    """把落在 structure 明确不渲染页的块剔除；返回 (保留块, 剔除数)。"""
    if not ignored_pages:
        return blocks, 0
    kept = []
    excluded = 0
    for block in blocks:
        page = _page_of(block)
        if _is_int(page) and page in ignored_pages:
            excluded += 1
            continue
        kept.append(block)
    return kept, excluded


def _count_ignored_blocks(popo_blocks, ignored_pages):
    """统计被排除的 popo 比对块数（BLOCK_TYPES 口径，用于 excluded 回显）。"""
    if not ignored_pages:
        return 0
    count = 0
    for block in popo_blocks:
        if not isinstance(block, dict) or block.get("type") not in BLOCK_TYPES:
            continue
        page = _page_of(block)
        if _is_int(page) and page in ignored_pages:
            count += 1
    return count


def _coverage_blocks(popo_blocks, min_block_chars, ignored_pages=None):
    blocks = []
    for block in popo_blocks:
        if not isinstance(block, dict):
            continue
        if block.get("type") not in BLOCK_TYPES:
            continue
        page = _page_of(block)
        if ignored_pages and _is_int(page) and page in ignored_pages:
            continue
        content = _block_content(block)
        if len(normalize(_strip_tags(content))) < min_block_chars:
            continue
        blocks.append(block)
    return blocks


def _title_content_variants(block, symbol_analysis):
    content = _block_content(block)
    variants = [content]
    if block.get("type") != "title":
        return variants
    for occurrence in _block_marker_occurrences(symbol_analysis, block):
        if occurrence["form"] != "plain_symbol":
            continue
        if occurrence["start"] + len(occurrence["marker"]) == len(content.rstrip()):
            stripped = content[:occurrence["start"]]
            if stripped.strip():
                variants.append(stripped)
    return variants


def _plain_note_markers(blocks):
    markers = set()
    for block in blocks:
        content = _block_content(block)
        for match in re.finditer(r"\$\^\{(\d{1,2})\}\$|<sup>(\d{1,2})</sup>", content, re.I):
            markers.add(match.group(1) or match.group(2))
    return markers


def _strip_plain_note_markers(text, markers):
    for marker in sorted(markers):
        text = re.sub(r"(?<=[。！？!?．.,，])\s*" + re.escape(marker) + r"(?=\s)", "", text)
    return text


def _check_text_coverage(blocks, data, symbol_analysis=None):
    if symbol_analysis is None:
        symbol_analysis = {"symbol_keys_by_page": _symbol_note_keys_by_page(blocks)}
    raw_body = data.get("body") or ""
    body = normalize(raw_body)
    footnote_text = normalize(data.get("footnote_text") or "")
    missing = []
    for block in blocks:
        content = _block_content(block)
        block_type = block.get("type")
        variants = _title_content_variants(block, symbol_analysis)
        needles = [_coverage_needle(
            variant, for_footnote=(block_type == "page_footnote"),
            allow_compact_symbol=(block_type == "page_footnote"))
            for variant in variants]
        if not any(needles):
            continue
        haystack = body
        if block_type == "page_footnote":
            haystack = body + footnote_text
        markers = _plain_note_markers([block])
        if markers and not any(needle and needle in haystack for needle in needles):
            haystack = normalize(_strip_plain_note_markers(raw_body, markers)) + footnote_text
        if any(needle and needle in haystack for needle in needles):
            continue
        missing.append({
            "id": block.get("id"),
            "page": block.get("page"),
            "type": block_type,
            "source_id": block.get("source_id"),
            "snippet": _clip(_display_text(content)),
        })
    return missing


def _check_titles(blocks, data, symbol_analysis=None):
    if symbol_analysis is None:
        symbol_analysis = {"symbol_keys_by_page": _symbol_note_keys_by_page(blocks)}
    candidates = data.get("title_candidates") or []
    missing = []
    for block in blocks:
        if block.get("type") != "title":
            continue
        # C5-G5 第二轮：产品渲染层按 level 判定标题；level 无效的 title 型块
        # 各格式都会渲染成正文（hanyu 12 个“title 型非标题”块），不是格式差异。
        level = block.get("level")
        if not (isinstance(level, int) and not isinstance(level, bool)
                and 1 <= level <= 6):
            continue
        titles = [normalize(_LATEX_SUP_RE.sub("", _strip_tags(content)))
                  for content in _title_content_variants(block, symbol_analysis)]
        if any(title and _title_hit(title, candidates) for title in titles):
            continue
        missing.append({
            "page": block.get("page"),
            "text": _clip(_display_text(_block_content(block))),
        })
    return missing


# ---------------------------------------------------------------------------
# 工具：check_format_consistency
# ---------------------------------------------------------------------------

_NOTE = (
    "口径（近似文本比对）：三种格式先统一归一——全角标点折半角、ASCII 大小写折叠、"
    "压掉全部空白、去 HTML 标签、去 LaTeX 上标/脚注引用标记；EPUB 正文排除 nav.xhtml"
    "（标题另查 nav anchor + h1-6）；MD 去图片/链接/标题符号/脚注引用；TEX 去命令名"
    "保留花括号实参、\\footnote{} 正文单独计入、数学段做近似降级（\\times→× 等，保留"
    "数字与常见符号）、去注释行/换行命令/~。文本覆盖=popo 指定类型块归一后 ≥ "
    "min_block_chars 的前 40 字 needle（含独立 image_footnote/table_footnote 块，"
    "检查文字存在性，父图归属另行核验）；标题=每个格式的标题候选 exact 或（互相包含"
    "且较长一方 ≥6 字）；脚注=去掉上标/编号标记后的前 30 字 needle；封面=三格式是否"
    "都引用 cover.jpg（include_cover=true 时三格式必须全 present 才一致——全缺也判"
    "不一致，见 cover.missing_formats / all_missing / detail）。各 missing 列表按 "
    "max_samples 截断，总数看 *_total。structure.front_matter/back_matter 中 keep=false "
    "的页与 noise_ranges 页（封面/印刷目次等明确不渲染的内容）不参与文本/标题/脚注"
    "比对，排除范围见 excluded。consistent = 所有被请求格式无 error 且文本覆盖/标题/"
    "脚注无缺失且封面一致；include_* 关闭的检查项不参与 consistent。"
)


def _consistency_impl(ctx, params):
    raw_formats = optional_str_list(params, "formats")
    if raw_formats is None:
        formats = list(FORMATS)
    else:
        formats = []
        for name in raw_formats:
            if name not in FORMATS:
                raise BcaError("formats 含未知格式 {}；可选: {}".format(
                    name, "/".join(FORMATS)))
            if name not in formats:
                formats.append(name)
        if not formats:
            raise BcaError("formats 不能是空列表；可选: {}".format("/".join(FORMATS)))
    include_titles = optional_bool(params, "include_titles", True)
    include_footnotes = optional_bool(params, "include_footnotes", True)
    include_cover = optional_bool(params, "include_cover", True)
    min_block_chars = optional_int(params, "min_block_chars", 10, minimum=1)
    max_samples = optional_int(params, "max_samples", 10, minimum=1)

    popo_blocks = ctx.popo_blocks
    # structure 明确不渲染的页（前/后页 keep=false、noise_ranges）不参与比对：
    # 否则封面 OCR/印刷目次等"有意略过"的块会被误报成三格式 missing（izuno 实证）。
    # 失败方向=不动作：structure.json 缺失/不可读时不做排除（保持旧行为，只报真实比对）。
    try:
        structure = ctx.structure
    except BcaError:
        structure = None
    ignored_pages = _ignored_pages(structure)
    from .heading_attachments import heading_state
    attachments = (heading_state(ctx) if structure is not None else
                   {"source_ids": set(), "pending": []})
    blocks = _coverage_blocks(popo_blocks, min_block_chars, ignored_pages)
    title_blocks = []
    for block in popo_blocks:
        if not isinstance(block, dict) or block.get("type") != "title":
            continue
        if block.get("id") in attachments["source_ids"]:
            continue  # Still checked in text coverage; not an independent heading.
        page = _page_of(block)
        if ignored_pages and _is_int(page) and page in ignored_pages:
            continue
        if normalize(_LATEX_SUP_RE.sub("", _strip_tags(_block_content(block)))):
            title_blocks.append(block)
    footnote_blocks = []
    for block in popo_blocks:
        if not isinstance(block, dict) or block.get("type") != "page_footnote":
            continue
        page = _page_of(block)
        if ignored_pages and _is_int(page) and page in ignored_pages:
            continue
        content = _block_content(block)
        if len(normalize(_strip_tags(content))) >= FOOTNOTE_MIN_CHARS:
            footnote_blocks.append(block)

    loaded = {name: _load_format(ctx, name) for name in formats}
    symbol_analysis = {"symbol_keys_by_page": _symbol_note_keys_by_page(popo_blocks)}

    format_results = {}
    for name in formats:
        data = loaded[name]
        result = {
            "source": data.get("source"),
            "blocks_checked": len(blocks),
            "missing_blocks_total": 0,
            "missing_blocks": [],
            "missing_titles_total": 0,
            "missing_titles": [],
            "error": data.get("error"),
        }
        if result["error"] is None:
            missing_blocks = _check_text_coverage(blocks, data, symbol_analysis)
            result["missing_blocks_total"] = len(missing_blocks)
            result["missing_blocks"] = missing_blocks[:max_samples]
            if include_titles:
                missing_titles = _check_titles(title_blocks, data, symbol_analysis)
                result["missing_titles_total"] = len(missing_titles)
                result["missing_titles"] = missing_titles[:max_samples]
        format_results[name] = result

    footnotes = {
        "checked": include_footnotes,
        "expected_total": len(footnote_blocks) if include_footnotes else 0,
    }
    for name in formats:
        data = loaded[name]
        summary = {"found": 0, "missing_total": 0, "missing_samples": []}
        if include_footnotes and data.get("error") is None:
            body = normalize(data.get("body") or "")
            haystack = body + normalize(data.get("footnote_text") or "")
            missing = []
            for block in footnote_blocks:
                needle = _footnote_needle(_block_content(block), allow_compact_symbol=True)
                if needle and needle not in haystack:
                    missing.append({
                        "id": block.get("id"),
                        "page": block.get("page"),
                        "snippet": _clip(_display_text(_block_content(block))),
                    })
            summary["found"] = len(footnote_blocks) - len(missing)
            summary["missing_total"] = len(missing)
            summary["missing_samples"] = missing[:max_samples]
        footnotes[name] = summary

    cover = {"checked": include_cover}
    if include_cover:
        for name in formats:
            data = loaded[name]
            if data.get("error") is not None:
                cover[name] = {"present": False,
                               "detail": "格式不可用: {}".format(data["error"])}
            else:
                cover[name] = {"present": bool(data.get("cover_present")),
                               "detail": data.get("cover_detail") or ""}
        missing_formats = [name for name in formats
                           if not cover[name]["present"]]
        present_count = len(formats) - len(missing_formats)
        cover["present_count"] = present_count
        cover["missing_formats"] = missing_formats
        cover["all_missing"] = present_count == 0
        cover["consistent"] = not missing_formats
        if missing_formats:
            cover["detail"] = "封面缺失：{}{}".format(
                "/".join(missing_formats),
                "（三格式全缺）" if present_count == 0 else "（部分格式缺）")
        else:
            cover["detail"] = "三格式均引用 cover.jpg"
    else:
        cover["present_count"] = 0
        cover["missing_formats"] = []
        cover["all_missing"] = False
        cover["consistent"] = False

    consistent = bool(formats)
    if attachments["pending"]:
        consistent = False
    for name in formats:
        result = format_results[name]
        if result["error"] is not None:
            consistent = False
            break
        if result["missing_blocks_total"]:
            consistent = False
            break
        if include_titles and result["missing_titles_total"]:
            consistent = False
            break
    if consistent and include_footnotes:
        for name in formats:
            if footnotes[name]["missing_total"]:
                consistent = False
                break
    if consistent and include_cover:
        consistent = cover["consistent"]

    return {
        "heading_attachments": {"active_sources": sorted(attachments["source_ids"]),
                                "pending": attachments["pending"]},
        "formats": format_results,
        "cover": cover,
        "footnotes": footnotes,
        "excluded": {
            "structure_available": structure is not None,
            "pages": sorted(ignored_pages),
            "blocks": _count_ignored_blocks(popo_blocks, ignored_pages),
            "reason": "structure.front_matter/back_matter keep=false 与 noise_ranges 页"
                      "（明确不渲染：封面/印刷目次等）不参与文本/标题/脚注比对",
        },
        "consistent": consistent,
        "note": _NOTE,
    }

# ---------------------------------------------------------------------------
# 工具：check_format_consistency（三格式一致性体检；独立工具，不并进 compare_epub_text）
# ---------------------------------------------------------------------------

@tool(
    name="check_format_consistency",
    summary="三格式（EPUB/md/tex）一致性体检：文本覆盖/标题/脚注/封面（封面必须三格式全 present），"
            "暴露格式间不一致；mode=read直接分页读取唯一MD/TeX原文与静态图片引用",
    params={
        "mode": {"type":"str","required":False,"default":"check","enum":["check","read"],
                 "desc":"check保持三格式体检；read读取实际MD/TeX原文，不执行TeX"},
        "read_format": {"type":"str","required":False,"enum":["md","tex"],"desc":"仅mode=read：唯一主成品格式"},
        "offset": {"type":"int","required":False,"default":0,"desc":"仅read：0-based字符位置，可接next_offset续读长行"},
        "limit": {"type":"int","required":False,"default":50,"desc":"仅read：最多200行片段、16K原文字符"},
        "formats": {"type": "list[str]", "required": False,
                    "default": ["epub", "md", "tex"],
                    "desc": "要检查的格式，取值 epub/md/tex（可只查部分）"},
        "include_titles": {"type": "bool", "required": False, "default": True,
                           "desc": "是否检查 popo title 块在三种格式里的标题存在性"},
        "include_footnotes": {"type": "bool", "required": False, "default": True,
                              "desc": "是否检查 page_footnote 块在三种格式里的存在性"},
        "include_cover": {"type": "bool", "required": False, "default": True,
                          "desc": "是否检查三格式封面引用一致性"},
        "min_block_chars": {"type": "int", "required": False, "default": 10,
                            "desc": "popo 块归一后短于该长度不参与文本覆盖"},
        "max_samples": {"type": "int", "required": False, "default": 10,
                        "desc": "每个 missing 列表最多列多少条（总数另见 *_total）"},
    },
    returns={
        "lines": "mode=read:[{line,char_start,text,line_continues}]，保留原换行，最多16K原文字符",
        "file/sha256/next_offset/image_refs": "mode=read:唯一主文件路径、原文件SHA、下一字符位置或null、实际静态图片引用；不执行TeX",
        "formats": "dict{epub|md|tex: {source, blocks_checked, missing_blocks_total, "
                   "missing_blocks:[{id,page,type,source_id,snippet}], missing_titles_total, "
                   "missing_titles:[{page,text}], error}}",
        "cover": "dict{checked, epub|md|tex: {present, detail}, present_count, "
                 "missing_formats, all_missing, consistent, detail}（include_cover=true 时"
                 "三格式全 present 才 consistent；全缺/fail 见 all_missing/detail）",
        "footnotes": "dict{checked, expected_total, epub|md|tex: {found, missing_total, "
                     "missing_samples:[{id,page,snippet}]}}",
        "excluded": "dict{pages:[int], blocks:int, reason:str}：structure 明确不渲染"
                    "（前/后页 keep=false、noise_ranges）的页与块，不参与比对",
        "consistent": "bool：所有被请求格式无 error、无 missing、脚注齐全、封面一致",
        "heading_attachments": "{active_sources:[block_id],pending:list}：标签仍查文本覆盖，有效附属标签不要求独立标题；pending不判一致",
        "note": "str：比较口径说明",
    },
    tags=("format", "read"),
)
def check_format_consistency(ctx, params):
    mode = params.get('mode','check')
    if mode == 'read':
        if any(k in params for k in {'formats','include_titles','include_footnotes','include_cover','min_block_chars','max_samples'}):
            raise BcaError('mode=read不接受体检专用参数')
        from .artifact_read import read_text
        return read_text(ctx,params)
    if mode != 'check' or any(k in params for k in {'read_format','offset','limit'}):
        raise BcaError('mode须为check/read，read专用参数不能用于check')
    return _consistency_impl(ctx, params)

