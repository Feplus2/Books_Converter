"""exam.common — 各检查模块共用的小工具。只放纯函数与常量，不放业务逻辑。"""

import difflib
import json
import re
import unicodedata
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
GOLD_ROOT = REPO_ROOT / "_regress" / "gold"
BOOKS = ("saint", "minfa", "baci", "defend", "born")

# 判定只有四种。无法判定一律 UNKNOWN，绝不当 PASS（铁律 0：失效方向 = 不动作）
PASS, FAIL, UNKNOWN, ERROR = "pass", "fail", "unknown", "error"
VERDICTS = (PASS, FAIL, UNKNOWN, ERROR)


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def load_jsonl(path):
    out = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                out.append(json.loads(line))
    return out


def norm(s):
    """文本规整：NFKC，只保留字母/数字/汉字（去空白、标点、符号、控制符），小写。
    用于标题/正文的宽松比对。None -> ''。"""
    if not s:
        return ""
    s = unicodedata.normalize("NFKC", str(s)).lower()
    return "".join(ch for ch in s if unicodedata.category(ch)[0] in ("L", "N"))


def summarize(items):
    """items: 含 'verdict' 键的 dict 列表 -> 各判定计数。"""
    counts = {v: 0 for v in VERDICTS}
    for it in items:
        counts[it.get("verdict", UNKNOWN)] = counts.get(it.get("verdict", UNKNOWN), 0) + 1
    counts["total"] = len(items)
    return counts


# 标题开头的"序号标签"：英文 Chapter/Part/Section/Book + 数字/罗马数字，
# 或中文"第 + 数词 + 章节部分篇卷"。只允许出现一个，且必须紧贴开头。
_LABEL_RE = re.compile(
    r"^\s*(?:chapter|part|section|book)\s*[0-9ivxlc]+\s*[:：.\-—–]?\s*"
    # "部分" 是两字单位，必须整体匹配；否则"第二部分"会被剥成"第…部"+"分"
    r"|^\s*第\s*[零〇一二三四五六七八九十百千0-9]+\s*(?:部分|[章节篇卷])\s*",
    re.IGNORECASE,
)


def label_strip(text):
    """去掉一个开头的序号标签，返回剩余原文本（不 norm）。

    无标签返回原文本；非字符串返回 ""。
    """
    if not isinstance(text, str):
        return ""
    return _LABEL_RE.sub("", text, count=1)


def is_bare_label(text):
    """整条文本就是"第四章"/"Chapter 7"/"第二部分"这类纯序号标签。"""
    return not label_strip(text).strip()


def title_match(a, b):
    """两条原文本是否算同一标题（函数内部自行 norm）。

    依次判定，任一为真即 True：
      ① norm 后相等且非空；
      ② 各自去掉序号标签再 norm，剩余部分都非空、长度均 >= 3 且相等；
      ③ 较短者（norm 后）长度 >= 4、是较长者的子串、且 短/长 >= 0.7；
      ④ 一方是纯序号标签、另一方不是：另一方的 norm 以标签的 norm 开头。
    任何一方 norm 后为空 -> False。
    """
    na, nb = norm(a), norm(b)
    if not na or not nb:
        return False
    if na == nb:
        return True
    ra, rb = norm(label_strip(a)), norm(label_strip(b))
    if len(ra) >= 3 and len(rb) >= 3 and ra == rb:
        return True
    short, long = (na, nb) if len(na) <= len(nb) else (nb, na)
    if len(short) >= 4 and short in long and len(short) / len(long) >= 0.7:
        return True
    if is_bare_label(a) and not is_bare_label(b):
        if nb.startswith(na):
            return True
    if is_bare_label(b) and not is_bare_label(a):
        if na.startswith(nb):
            return True
    return False


def similar(a, b):
    """norm 后的 SequenceMatcher 相似度；任一为空返回 0.0。"""
    na, nb = norm(a), norm(b)
    if not na or not nb:
        return 0.0
    return difflib.SequenceMatcher(None, na, nb).ratio()
