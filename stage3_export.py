"""Stage 3 平行导出器：Markdown / TeX。

复用 stage3 的单元判定（`_render_popo_body` 产出的 units 已完成切章/段落
合并/脚注锚定），转换其 HTML parts：
- 公式经 `<math alttext>` 回收 LaTeX 源码——display="block"/"inline" 即
  display/行内判定，与 `promote_lone_display_math` 同一口径（不重判，
  病例 015 教训）；
- 导出前对拼接后的章级 HTML 先调用 promote_lone_display_math（与 EPUB
  发射同一函数，判别结果与 EPUB 逐位一致）。

产物（<输出目录>/<词干>/ 下）：
  <书名>.md            Markdown（单文件形态）+ images/
  <书名>_md/           Markdown（分章形态）：index.md + chapters/NN-标题.md + images/
  <书名>.tex           TeX 完整文档（xelatex 可编译）或片段（--tex-fragment）
  images/              图片副本（各形态共用同一目录布局）

选项全部用户可选：--format epub,md,tex 多选；md 单文件/分章、GFM/Pandoc；
tex 完整/片段；导出语言 原文/译文/双出。
"""
import html as _html
import json
import logging
import re
import shutil
from pathlib import Path

logger = logging.getLogger(__name__)

# 译文产物文件名语言后缀（病例 062 用户裁定：原文直出原名，译文带后缀）。
# 键 = --translate 目标语言码；未收录语言直接用语言码本身
LANG_SUFFIX = {"zh": "cn", "ja": "jp", "en": "en"}

#: TeX 图片统一尺寸约束：宽度占满版心 + 高度不超 0.92 版心高（keepaspectratio 取满足者）。
#: 只给 width 时，旋转页/整页表格兜底图（jixie p409，1041×2081）高度超页会被 PDF 页边界
#: 裁掉约 5%（jixie 实战发现，FIXLOG 118）；普通宽图行为不变（width 先满足）。
_TEX_IMG_OPTIONS = "width=\\linewidth,height=0.92\\textheight,keepaspectratio"


def _tex_img_options_for_event(event: tuple) -> str:
    """仅采用 Popo 资产已核的归一化小图宽度，其余图片沿用统一尺寸。"""
    if len(event) <= 4 or event[4] is None:
        return _TEX_IMG_OPTIONS
    try:
        width = float(event[4])
    except (TypeError, ValueError):
        return _TEX_IMG_OPTIONS
    if not 0 < width <= 0.25:
        return _TEX_IMG_OPTIONS
    return f"width={width:.6f}\\linewidth,height=0.92\\textheight,keepaspectratio"

# ---------------------------------------------------------------------------
# 单元构建（复用 stage3 全部语义判定）
# ---------------------------------------------------------------------------


def _load_cache(work_dir: Path, engine: str) -> dict:
    """读 <work_dir>/<engine>/ 的 Stage 1 缓存（与 pipeline._load_stage1_cache 同口径）。"""
    eng_dir = work_dir / engine
    cl_files = sorted(eng_dir.glob("*content_list*.json"))
    content_list = json.loads(cl_files[0].read_text(encoding="utf-8")) if cl_files else []
    md_files = sorted(eng_dir.glob("*.md"))
    markdown = md_files[0].read_text(encoding="utf-8") if md_files else ""
    return {"content_list": content_list, "markdown": markdown,
            "images_dir": str(eng_dir / "images")}


def _resolve_images_dir(work_dir: Path, structure: dict) -> str:
    """选交付产物用的 Stage1 images 目录（与 build_units 同口径，task-19 E1 修复）。

    旧实现 export_book 只看"第一个存在的引擎目录"，work_dir/mineru 存在但没有
    images/ 时会把 images_dir 指到不存在的目录 → md/tex 图片全部漏拷（圣殿实测
    tex 缺 p004/p006 图、md/tex images 仅封面）。现按 build_units 的缓存口径：
    跳过无 content_list/markdown 的空壳引擎目录，只取有 images/ 的引擎；若全部
    引擎都无 images/，回退到常见引擎目录（paddleocr/mineru/vlm/unlimited_ocr）第一个存在者。
    失败方向=返回空串（调用方只拷 assets/，绝不指向错误目录）。
    """
    work_dir = Path(work_dir)
    candidates = [structure.get("engine") or "", "vlm", "mineru", "paddleocr", "unlimited_ocr"]
    found_engine_cache = False
    for eng in candidates:
        if not eng:
            continue
        eng_dir = work_dir / eng
        if not eng_dir.is_dir():
            continue
        cache = _load_cache(work_dir, eng)
        if not cache["content_list"] and not cache["markdown"]:
            continue
        found_engine_cache = True
        images = eng_dir / "images"
        if images.is_dir():
            return str(images)
    if not found_engine_cache:
        # 无任何可用缓存时按已知引擎目录兜底（失败方向=空串）
        for eng in ("paddleocr", "mineru", "vlm", "unlimited_ocr"):
            images = work_dir / eng / "images"
            if images.is_dir():
                return str(images)
    return ""


def _select_engine_cache(work_dir: Path, structure: dict, popo_blocks,
                          prefer_engine: str | None = None) -> tuple:
    """按 popo image 块 source_id 的"图片路径 + 页码"映射质量选择 Stage1 缓存。

    FIXLOG 121：双缓存书（民法总论/高等数学）的 popo 块来自 paddleocr，但导出层
    原先按硬编码顺序优先 mineru，image source_id 映射错位导致 md/TeX 图片大量丢失
    （EPUB 路径用流水线本次 engine，正常）。双缓存下"能映射到图片"可能同时成立，
    单看命中率会在 mineru/paddleocr 间选错（gaoshu 两缓存都接近 100%）——因此同时
    核对 content_list[item].page_idx 与 popo 块 page 是否一致（页码对得上才是同一份
    Stage1 来源）。得分 = (图片命中率, 页码一致率)，取字典序最大；全 0 或没有 image
    块时保持原顺序第一个（失败方向=旧行为不变）。
    返回 (content_list, images_dir, engine)。
    """
    order = [structure.get("engine") or "", "vlm", "mineru", "paddleocr", "unlimited_ocr"]
    popo_all = popo_blocks if isinstance(popo_blocks, list) else []
    image_blocks = [b for b in popo_all
                    if isinstance(b, dict) and b.get("type") == "image"]

    def _score(cache):
        cl = cache.get("content_list") or []
        if not cl or not image_blocks:
            return (-1.0, -1.0)
        hit = 0
        page_ok = 0
        for b in image_blocks:
            try:
                idx = int(str(b.get("source_id", "")).rsplit(":", 1)[1])
                src = cl[idx]
            except (ValueError, IndexError, TypeError):
                continue
            if src.get("img_path") or src.get("image_path"):
                hit += 1
                page = b.get("page")
                page_idx = src.get("page_idx")
                if (isinstance(page_idx, int) and not isinstance(page_idx, bool)
                        and isinstance(page, int) and not isinstance(page, bool)
                        and page_idx + 1 == page):
                    page_ok += 1
        n = float(len(image_blocks))
        return (hit / n, page_ok / n)

    candidates = []
    seen = set()
    for eng in order:
        if not eng or eng in seen:
            continue
        seen.add(eng)
        if not (work_dir / eng).is_dir():
            continue
        cache = _load_cache(work_dir, eng)
        if not cache["content_list"] and not cache["markdown"]:
            continue
        candidates.append((eng, cache, _score(cache)))
    if not candidates:
        return [], "", ""
    # 优先本次运行引擎（pipeline 显式传入）或 workdir 里记录的 stage1_engine.json；
    # 双缓存且两缓存都能映射时，只有"本次运行用哪个引擎"是唯一权威（gaoshu 实测）。
    _prefer = prefer_engine
    if not _prefer:
        _stamp = work_dir / "stage1_engine.json"
        if _stamp.is_file():
            try:
                _data = json.loads(_stamp.read_text(encoding="utf-8"))
                _prefer = _data.get("engine")
            except (OSError, ValueError):
                _prefer = None
    if _prefer:
        for _eng, _cache, _sc in candidates:
            if _eng == _prefer:
                logger.info("  缓存引擎选择: %s（显式 engine / stage1_engine.json；候选 %s）" % (
                    _eng, ", ".join(c[0] for c in candidates)))
                return _cache["content_list"], _cache["images_dir"], _eng
    best_i = 0
    for i, item in enumerate(candidates):
        if item[2] > candidates[best_i][2]:
            best_i = i
    chosen = candidates[best_i] if candidates[best_i][2][0] > 0 else candidates[0]
    if len(candidates) > 1 and chosen[2][0] > 0:
        logger.info("  缓存引擎选择: %s（image 命中率 %.0f%% / 页码一致率 %.0f%%；候选 %s）" % (
            chosen[0], chosen[2][0] * 100, chosen[2][1] * 100,
            ", ".join("%s=(%.0f%%,%.0f%%)" % (c[0], c[2][0] * 100, c[2][1] * 100)
                      for c in candidates)))
    return chosen[1]["content_list"], chosen[1]["images_dir"], chosen[0]


def _chapter_note_scopes(work_dir: Path, popo_blocks: list) -> dict:
    """只提供有章界证据的注节范围；分析失败时保持旧末尾兜底。"""
    if not any(isinstance(block, dict) and block.get("type") == "page_footnote"
               for block in popo_blocks):
        return {}
    from bca.context import BcaContext, BcaError
    from bca.footnote_tools import _analyze
    try:
        analysis = _analyze(BcaContext(work_dir, work_dir.parent))
    except (ImportError, BcaError):
        return {}
    return {
        block_id: section["scope"]
        for section in analysis["sections"]
        if section.get("scope") == "chapter_end"
        for block_id in section.get("block_ids") or []
    }


def build_units(work_dir: str | Path, use_translations: bool = True,
                zh_override: bool | None = None,
                footnote_bindings: dict | None = None,
                engine: str | None = None) -> list:
    """从工作目录缓存重建 stage3 单元（HTML parts 已含全部结构判定）。

    zh_override：强制中文标点转换开关（译文按目标语言定，与原文语言无关）；
    None 时按书籍元数据 language 判定。

    footnote_bindings：脚注 binding（None=从 <work_dir>/footnote_bindings.json
    读取；无文件/坏文件 → 旧行为逐字节不变）。binding 注文在 marker 所在单元
    渲染一次，原位置抑制；未被认领的注文追加到最后一个单元兜底（内容不丢）。
    显式 notes／章末注节的 orphanfn 在 MD/TeX 按事件原位置输出，不再统一延迟到单元末尾。"""
    import stage3_epub as s3
    work_dir = Path(work_dir)
    structure = json.loads((work_dir / "structure.json").read_text(encoding="utf-8"))
    blocks_file = structure.get("popo_blocks_file")
    popo_blocks = json.loads((work_dir / blocks_file).read_text(encoding="utf-8")) if blocks_file else []
    content_list, images_dir, _chosen_engine = _select_engine_cache(
        work_dir, structure, popo_blocks, prefer_engine=engine)
    note_section_scopes = _chapter_note_scopes(work_dir, popo_blocks)
    translations = None
    tfile = work_dir / "translations.json"
    if use_translations and tfile.is_file():
        raw = json.loads(tfile.read_text(encoding="utf-8"))
        # stage4 落盘 {"translations": {key: 译文}, "glossary": {...}}；旧档/
        # 测试夹具为平铺 {key: 译文}——两种都收。取不出内层时按平铺用，
        # 再查不中则由 _translation_of 回退原文（失败方向=不译，绝不错配）
        if isinstance(raw, dict):
            inner = raw.get("translations")
            translations = inner if isinstance(inner, dict) else raw
    total_pages = max((b.get("page_idx", 0) + 1 for b in content_list), default=0)
    body_start, body_end = s3._body_range(structure, total_pages)
    meta = structure.get("metadata", {})
    zh = zh_override if zh_override is not None else meta.get("language", "zh") == "zh"

    # 脚注 binding（可选数据层）：无文件 = None → 旧行为逐字节不变。
    if footnote_bindings is None:
        footnote_bindings = s3.load_footnote_bindings(work_dir)
    binding_state = None
    if footnote_bindings:
        render_ranges = s3._footnote_render_ranges(
            structure, (body_start, body_end),
            front_keep_only=True, back_keep_only=True)
        renderable = set()
        for block in popo_blocks:
            if not isinstance(block, dict):
                continue
            block_id, page = block.get("id"), block.get("page")
            if not s3._is_int(block_id) or not s3._is_int(page):
                continue
            if any(ps <= page <= pe for ps, pe in render_ranges):
                renderable.add(block_id)
        binding_state = s3._prepare_footnote_bindings(
            footnote_bindings, popo_blocks, translations,
            renderable_block_ids=renderable, page_ranges=render_ranges)
        if binding_state:
            logger.info(
                f"  脚注 binding: {len(binding_state['bindings'])} 条 "
                f"marker→注文（{len(binding_state['notes'])} 条注文待渲染）")
        else:
            logger.info("  脚注 binding: 无可消费条目（走旧行为）")

    def _preserve_explicit_matter_lines(parts: list, matter_type: str) -> list:
        if matter_type not in ("index", "toc"):
            return parts
        marked = []
        for part in parts:
            if part.startswith("<p>") and "\n" in _inline_html_to_text(part):
                part = part.replace("<p>", '<p class="index-lines">', 1)
            marked.append(part)
        return marked

    def _extra_units(entries: list, default_label: str, matter: str) -> list:
        """前页/后页 → 单元；显式 keep=false 与 EPUB 一致排除。
        front 缺省仍需 keep=true，back 缺省沿用 EPUB 的保留行为。
        matter：front/back——仅导出层用于 md 标题层级。
        后页非 Notes 的首个真实源标题保留；英文前页的纯ASCII源标题同样保留；
        显式 Notes 的精确 NOTES 首单元在有子节或正文时保留；
        显式toc的源标题须有首块层级证据；非ASCII还须与label压白同文，其他以label兜底。"""
        out = []
        for it in entries:
            if it.get("keep") is False or (matter == "front" and not it.get("keep")):
                continue
            label = it.get("label") or default_label
            us = s3._render_popo_body(
                popo_blocks, content_list,
                int(it.get("page_start", 0)), int(it.get("page_end", 0)),
                zh, label, toc_entries=None, translations=translations,
                workdir=str(work_dir), binding_state=binding_state,
                note_section_scopes=note_section_scopes,
                preserve_notes_order=it.get("type") == "notes",
                preserve_ref_text_blocks=it.get("type") == "bibliography",
                preserve_back_cover_blocks=it.get("type") == "back_cover",
                preserve_index_blocks=it.get("type") == "index")
            if not us:
                continue
            u = us[0]
            source_notes_title = (
                it.get("type") == "notes"
                and u.get("title", "").strip().casefold() == "notes"
                and (len(us) > 1 or bool(u.get("parts")))
            )
            if it.get("type") == "notes":
                parts = []
                for section in us:
                    title = section.get("title_display") or s3._display_title(
                        section.get("title", ""))
                    if section.get("parts") and title and title != label:
                        parts.append(f"<h3>{s3._escape_html_text(str(title))}</h3>")
                    parts.extend(section.get("parts", []))
                u["parts"] = parts
            else:
                for extra in us[1:]:
                    u["parts"].extend(extra.get("parts", []))
            if it.get("type") == "notes":
                u["notes_in_place"] = True
            source_title = str(u.get("title") or "").strip()
            keep_source_title = (
                matter == "back" and bool(u.get("title"))
                and (it.get("type") != "notes" or source_notes_title)
            ) or (
                matter == "front" and not zh and source_title.isascii()
                and bool(source_title)
                and any("\u4e00" <= char <= "\u9fff" for char in str(label))
            )
            u["parts"] = _preserve_explicit_matter_lines(u["parts"], it.get("type"))
            u["kind"] = "chapter"
            toc_source_title = s3._explicit_toc_source_title(it, popo_blocks)
            if (toc_source_title and u.get("parts")
                    and any("\u4e00" <= char <= "\u9fff" for char in str(label))
                    and (not zh or s3._same_matter_label(label, toc_source_title))):
                promoted = s3._promote_matter_source_title(
                    u["parts"][0], toc_source_title)
                if promoted != u["parts"][0]:
                    u["parts"][0] = promoted
                    u["title"] = toc_source_title
                    u["title_display"] = s3._display_title(toc_source_title)
                    keep_source_title = True
            if not keep_source_title:
                if not zh:
                    label = s3._MATTER_ROLE_LABELS_EN.get(it.get("type"), label)
                u["title"] = label
                u["title_display"] = s3._display_title(label)
            u["matter"] = matter
            out.append(u)
        return out

    units = _extra_units(structure.get("front_matter", []), "前页", "front")
    units += s3._render_popo_body(
        popo_blocks, content_list, body_start, body_end,
        zh,
        meta.get("title") or work_dir.name,
        toc_entries=structure.get("toc_entries"),
        translations=translations,
        workdir=str(work_dir), binding_state=binding_state,
        footnote_bindings=footnote_bindings,
        heading_attachments=structure.get("heading_attachments"),
        note_section_scopes=note_section_scopes,
    )
    units += _extra_units(structure.get("back_matter", []), "后页", "back")
    for u in units:
        u.setdefault("matter", "body")

    # 脚注 binding 兜底：未被 marker 认领的绑定注文 → 最后一个单元（内容不丢）
    if binding_state and binding_state["pending"]:
        def _convert(text: str) -> str:
            text = s3._convert_latex_sup(text)
            if zh:
                text = s3._convert_punctuation(text)
            return text
        pending = sorted(note_id for note_id in binding_state["pending"]
                         if s3._is_int(note_id))
        aside = s3._orphan_bound_notes_html(
            pending, binding_state["notes"], _convert)
        if aside and units:
            units[-1].setdefault("parts", []).append(aside)
            logger.warning(
                f"  脚注 binding: {len(pending)} 条注文未被 marker 认领，已兜底渲染")
    return units


def _unit_html(unit: dict) -> str:
    """单元 parts → 章级 HTML（与 stage3 发射同口径：先 promote 判别公式）。"""
    import stage3_epub as s3
    return s3.promote_lone_display_math("\n".join(unit.get("parts", [])))


# ---------------------------------------------------------------------------
# HTML → 中间事件流（md/tex 共用的最小 DOM 遍历）
# ---------------------------------------------------------------------------

_FN_DEF_RE = re.compile(r'^(?:<a[^>]*>)?(.*?)(?:</a>)?\s*$', re.S)


def _text_of(node) -> str:
    return node.get_text() if hasattr(node, "get_text") else str(node)


_ENTITY_WRECK_RE = re.compile(r"&#(x[0-9A-Fa-f]+|\d+);|#(x[0-9A-Fa-f]{2}|\d{2,3});")
_NAMED_WRECK_RE = re.compile(r"(gt|lt|amp|quot|apos);")
_NAMED_WRECK_MAP = {"gt": ">", "lt": "<", "amp": "&", "quot": '"', "apos": "'"}
_TAG_RE = re.compile(r"<[^>]+>")
_NONASCII_RUN_RE = re.compile(r"[^\x00-\x7f]+")

# 数学体 unicode → LaTeX 映射（模型常把 λ/−/₀ 直接写进 $…$；xelatex 数学
# 字体没这些字形。EPUB 侧 latex2mathml 自带 unicode 表，无需此映射）
_TEX_MATH_UNICODE = {
    "−": "-", "–": "-", "―": "-",
    "×": r"\times", "÷": r"\div", "±": r"\pm", "∓": r"\mp",
    "≤": r"\leq", "≥": r"\geq", "≠": r"\neq", "≈": r"\approx", "≡": r"\equiv",
    "∼": r"\sim", "∝": r"\propto", "∞": r"\infty", "∂": r"\partial", "∇": r"\nabla",
    "∈": r"\in", "∉": r"\notin", "∋": r"\ni", "⊂": r"\subset", "⊃": r"\supset",
    "⊆": r"\subseteq", "⊇": r"\supseteq", "∪": r"\cup", "∩": r"\cap",
    "∅": r"\emptyset", "∀": r"\forall", "∃": r"\exists", "¬": r"\neg",
    "∧": r"\wedge", "∨": r"\vee", "⊕": r"\oplus", "⊗": r"\otimes", "⊙": r"\odot",
    "→": r"\to", "←": r"\leftarrow", "↦": r"\mapsto", "↔": r"\leftrightarrow",
    "⇒": r"\Rightarrow", "⇐": r"\Leftarrow", "⇔": r"\Leftrightarrow",
    "↑": r"\uparrow", "↓": r"\downarrow", "↗": r"\nearrow", "↘": r"\searrow",
    "⟨": r"\langle", "⟩": r"\rangle", "⊥": r"\perp", "∥": r"\parallel",
    "∑": r"\sum", "∏": r"\prod", "∫": r"\int", "∮": r"\oint",
    "√": r"\surd", "·": r"\cdot", "⋯": r"\cdots", "…": r"\ldots",
    "∘": r"\circ", "∠": r"\angle", "°": r"^\circ",
    "′": "'", "″": "''", "‴": "'''", "‵": "`",
    "ℏ": r"\hbar", "ℓ": r"\ell", "ℜ": r"\Re", "ℑ": r"\Im", "ℵ": r"\aleph",
    "✓": r"\checkmark", "✔": r"\checkmark", "✗": r"\times", "✘": r"\times",
    "●": r"\bullet", "➡": r"\Rightarrow", "➜": r"\rightarrow",
    "≦": r"\leqq", "≧": r"\geqq", "☆": r"\star", "꜀": "'",
    "⁽": "^(", "⁾": "^)", "❖": r"\blacklozenge",
    "ℝ": r"\mathbb{R}", "ℤ": r"\mathbb{Z}", "ℕ": r"\mathbb{N}",
    "ℚ": r"\mathbb{Q}", "ℂ": r"\mathbb{C}",
    "⁰": "^0", "¹": "^1", "²": "^2", "³": "^3", "⁴": "^4", "⁵": "^5",
    "⁶": "^6", "⁷": "^7", "⁸": "^8", "⁹": "^9", "ⁿ": "^n", "⁺": "^+", "⁻": "^-",
    "₀": "_0", "₁": "_1", "₂": "_2", "₃": "_3", "₄": "_4", "₅": "_5",
    "₆": "_6", "₇": "_7", "₈": "_8", "₉": "_9", "₊": "_+", "₋": "_-", "₌": "_=",
}
_TEX_MATH_UNICODE.update({c: "\\" + n for c, n in zip(
    "αβγδεζηθικλμνξπρστυφχψω",
    "alpha beta gamma delta varepsilon zeta eta theta iota kappa lambda mu "
    "nu xi pi rho sigma tau upsilon phi chi psi omega".split())})
_TEX_MATH_UNICODE.update({c: "\\" + n for c, n in zip(
    "ΑΒΓΔΕΖΗΘΙΚΛΜΝΞΠΡΣΤΥΦΧΨΩ",
    "Alpha Beta Gamma Delta Epsilon Zeta Eta Theta Iota Kappa Lambda Mu "
    "Nu Xi Pi Rho Sigma Tau Upsilon Phi Chi Psi Omega".split())})
_TEX_MATH_UNICODE.update({"ϵ": r"\epsilon", "ϕ": r"\varphi", "ϑ": r"\vartheta",
                          "ς": r"\varsigma", "ϱ": r"\varrho", "ϖ": r"\varpi"})
# 长尾补齐：圈码进 \textcircled（数学字体无圈码字形）；数学粗体字母数字；
# 斜体不等号、修饰字母上标、华氏度
_TEX_MATH_UNICODE.update({chr(0x2460 + i): f"\\text{{\\textcircled{{{i + 1}}}}}"
                          for i in range(20)})
_TEX_MATH_UNICODE.update({chr(0x3251 + i): f"\\text{{\\textcircled{{{21 + i}}}}}"
                          for i in range(14)})
_TEX_MATH_UNICODE.update({chr(0x1D400 + i): f"\\mathbf{{{chr(65 + i)}}}"
                          for i in range(26)})
_TEX_MATH_UNICODE.update({chr(0x1D41A + i): f"\\mathbf{{{chr(97 + i)}}}"
                          for i in range(26)})
_TEX_MATH_UNICODE.update({chr(0x1D7CE + i): f"\\mathbf{{{i}}}"
                          for i in range(10)})
_TEX_MATH_UNICODE.update({
    "⩽": r"\leqslant", "⩾": r"\geqslant", "℉": r"^\circ\mathrm{F}", "℃": r"^\circ\mathrm{C}",
    "ˣ": "^x", "ʸ": "^y", "ʳ": "^r", "ˡ": "^l", "ˢ": "^s", "ʰ": "^h",
    "ᵗ": "^t", "ᵏ": "^k", "ᵐ": "^m", "ⁱ": "^i",
    "□": r"\square", "■": r"\blacksquare", "▪": r"\blacksquare",
    "∶": r"\colon", "△": r"\triangle",
    # B1 hanyu 实证：⇌/∵ 未映射 → Times 缺字形（PDF 显示 □）；amssymb 已加载
    "⇌": r"\rightleftharpoons", "∵": r"\because", "∴": r"\therefore",
})


_GREEK_GLUE_RE = re.compile(
    r"\\(alpha|beta|gamma|delta|varepsilon|epsilon|zeta|eta|theta|vartheta|iota|"
    r"kappa|lambda|mu|nu|xi|pi|rho|varrho|sigma|varsigma|tau|upsilon|phi|varphi|"
    r"chi|psi|omega|Gamma|Delta|Theta|Lambda|Xi|Pi|Sigma|Upsilon|Phi|Psi|Omega)"
    r"(?=[a-zA-Z])")


#: E3 窄修：Stage1 把 \cdot 与后续大写字母粘连（\cdotE）→ 未定义命令。
#: 只认 \cdot + 大写字母（\cdot 无参数，粘连必是漏空格；不碰其他命令防误伤）。
_CDOT_CAP_GLUE_RE = re.compile(r"\\cdot(?=[A-Z])")
#: E3 窄修：数学段内 \AA 走 cmmi12（无 Å 字形，condensed Missing char 2）；
#: 换成文本壳 \text{\AA}（Times/SimSun 有 Å），只动显示层。
_AA_MATH_RE = re.compile(r"(?<!\\text\{)\\AA")


_SUB_ACCENT_RE = re.compile(
    r"_(\\(?:bar|hat|tilde|vec|dot|ddot|breve|check|acute|grave))\s*"
    r"(\\[a-zA-Z]+|[a-zA-Z])")
# \text{^\circ\mathrm{C}}：文本壳里塞上下标必炸（Missing $，机械手册实测）；
# 内层为纯 ASCII 数学内容才拆壳（含 CJK 的 \text 是合法用法，不动）
_TEXT_MATH_SHELL_RE = re.compile(
    r"\\text\{((?:[^{}]|\{[^{}]*\})*[\^_](?:[^{}]|\{[^{}]*\})*)\}")
_TEXT_NEST_RE = re.compile(r"\\text\{\\text\{([^{}]*)\}\}")


#: LaTeX 数学段内的编号命令（反斜杠 + tag，可带 *）。
#: task-10 背景（math-stress 压测，证据见 bca-c-002 报告 §5.5）：
#: MinerU Stage1 会输出多重 tag（截断残片 + 正确印刷号，qft 28 处，如
#: tag{2}tag{2.41}）或畸形 tag（未闭合 / 内含括号命令，gaoshu 7 处）。
#: 前者触发 amsmath "Multiple tag" 编译错误，后者让 tag 参数吞掉后续至
#: 数学段末尾。清洗策略：多个只留最后一个完整 tag（与印刷编号一致），
#: 畸形整条删除；失败方向=保留印刷证据，不做印刷号校验、不猜。
_TAG_CMD = r"\tag"


def _scan_math_tags(s: str) -> list:
    """扫描数学段内未被转义的编号命令 -> [(start, end, content, malformed)]。

    - 命令前反斜杠为奇数个（双反斜杠 + 文本 tag）不算；
    - 花括号按 LaTeX 嵌套规则配对（被反斜杠转义的括号不计数）；
    - 未闭合 / 命令后无花括号 / 内容含左(或右)括号命令 → malformed=True。
    """
    out = []
    i = 0
    n = len(s)
    while i < n:
        i = s.find(_TAG_CMD, i)
        if i < 0:
            break
        backslashes = 0
        k = i - 1
        while k >= 0 and s[k] == "\\":
            backslashes += 1
            k -= 1
        if backslashes % 2 == 1:
            i += len(_TAG_CMD)
            continue
        j = i + len(_TAG_CMD)
        while j < n and s[j] in " \t\n":
            j += 1
        if j < n and s[j] == "*":
            j += 1
            while j < n and s[j] in " \t\n":
                j += 1
        if j >= n or s[j] != "{":
            out.append((i, j, "", True))
            i = max(j, i + 1)
            continue
        depth = 1
        content_start = j + 1
        j += 1
        while j < n and depth > 0:
            if s[j] == "\\":
                j += 2
                continue
            if s[j] == "{":
                depth += 1
            elif s[j] == "}":
                depth -= 1
            j += 1
        if depth == 0:
            content = s[content_start:j - 1]
            malformed = ("\\(" in content) or ("\\)" in content)
            out.append((i, j, content, malformed))
            i = j
        else:
            out.append((i, n, "", True))
            break
    return out


def _sanitize_math_tags(s: str) -> str:
    """数学段编号命令清洗（task-10，失败方向=保留印刷证据）：

    - 多个 tag：只保留**最后一个完整**的（MinerU 双 tag = 截断残片 + 正确印刷号，
      后者才是书中印刷编号；同时消除 amsmath "Multiple tag" 编译错误）；
    - 畸形 tag（未闭合 / 内含括号命令）：整条删除（保留必炸编译，编号本已损坏）；
    - 无 tag / 单个正常 tag（含带星号形态）：原样返回。
    """
    if _TAG_CMD not in s:
        return s
    tags = _scan_math_tags(s)
    if not tags:
        return s
    good = [tag for tag in tags if not tag[3]]
    keep = good[-1] if good else None
    remove = [tag for tag in tags if tag is not keep]
    if not remove:
        return s
    for start, end, _content, _bad in sorted(remove, key=lambda tag: tag[0],
                                             reverse=True):
        s = s[:start] + s[end:]
    return s


def _tex_math_sanitize(s: str) -> str:
    """数学体出闸：编号命令清洗（task-10）→ 希腊命令粘连字母补空格
    （\\lambdax→\\lambda x，unicode 映射与模型笔误同源）→ 下标裸重音命令补原子
    （E_\\bar\\nu→E_{\\bar{\\nu}}，QFT l.8272 Missing { 实测）→ unicode 映射
    （λ→\\lambda、₀→_0、′→'，命令后紧跟字母同样补空格）→ 剩余非 ASCII 连续段包
    \\text{}。"""
    s = _sanitize_math_tags(s)
    s = _GREEK_GLUE_RE.sub(r"\\\1 ", s)
    s = _CDOT_CAP_GLUE_RE.sub(r"\\cdot ", s)
    s = _AA_MATH_RE.sub(r"\\text{\\AA}", s)
    s = _SUB_ACCENT_RE.sub(r"_{\1{\2}}", s)
    s = _TEXT_MATH_SHELL_RE.sub(
        lambda m: m.group(1) if all(ord(c) < 128 for c in m.group(1))
        else m.group(0), s)
    out = []
    for i, ch in enumerate(s):
        rep = _TEX_MATH_UNICODE.get(ch)
        if rep is None:
            out.append(ch)
            continue
        nxt = s[i + 1] if i + 1 < len(s) else ""
        if rep[-1].isalpha() and nxt.isalpha():
            rep += " "
        out.append(rep)
    s = "".join(out)
    # unicode 映射可能在 \text{} 壳内造出上下标（℃→^\circ\mathrm{C}，
    # 机械手册 l.12350 Missing $ 实测）——拆壳在映射后再扫一遍
    s = _TEXT_MATH_SHELL_RE.sub(
        lambda m: m.group(1) if all(ord(c) < 128 for c in m.group(1))
        else m.group(0), s)
    s = _NONASCII_RUN_RE.sub(lambda m: f"\\text{{{m.group(0)}}}", s)
    # 壳内 CJK 被非 ASCII 包裹规则再包一层 → 塌缩回单层（合法但聒噪）
    return _TEXT_NEST_RE.sub(r"\\text{\1}", s)


def _clean_latex(s: str) -> str:
    """alttext 出闸清洗：实体解码 → 实体残骸修复（上游转换器吃掉 & 留下
    #x27; / gt; 之类）→ 剥泄漏的 HTML 标签（脚注锚定可能写进 alttext）。

    失败方向：只删可证明是标签/残骸的片段，其余原样保留。"""
    s = _html.unescape(s)
    s = _NAMED_WRECK_RE.sub(lambda m: _NAMED_WRECK_MAP[m.group(1)], s)

    def _wreck(m):
        g = m.group(1) or m.group(2)
        try:
            return chr(int(g[1:], 16) if g.startswith("x") else int(g))
        except (ValueError, OverflowError):
            return m.group(0)

    s = _ENTITY_WRECK_RE.sub(_wreck, s)
    # task-10：math alttext 是 md/tex 两格式数学体的共同来源（EPUB alttext 由
    # stage3_epub 写出），编号命令清洗放在这里对 md/tex 同时生效；HTML 标签剥除
    # 在清洗之后（tag 内容里的 < 已由实体解码还原，不应被当标签吃掉）。
    return _TAG_RE.sub("", _sanitize_math_tags(s))


def _table_cell_span(cell, attr: str) -> int:
    """colspan/rowspan 属性 -> 1..50（非法/缺失按 1，失败方向=不放大）。"""
    try:
        value = int(cell.get(attr) or 1)
    except (TypeError, ValueError):
        value = 1
    return max(1, min(value, 50))


_TABLE_IMG_PLACEHOLDER = "[图]"


def _table_cell_text(cell) -> str:
    """单元格文本（math/fnref 占位走内联通道）+ 表内嵌图可见占位。

    task-8 P1：jixie 表内嵌图 533 张在旧口径 md/TeX 100% 静默丢失（单元格
    文本走 get_text，img 标签被剥掉且没有替代物）。口径：有 alt 用 alt
    （图名），无 alt 用 "[图]"；多图按文档顺序空格连接。图片本体由发射器
    在表后按序补独立引用（md 图片语法 / TeX includegraphics），文件由
    _copy_images 现有逻辑带入产物 images/。
    """
    text = _inline_html_to_text(
        "".join(str(child) for child in cell.children)).strip()
    placeholders = []
    for img in cell.find_all("img"):
        alt = (img.get("alt") or "").strip()
        placeholders.append(alt or _TABLE_IMG_PLACEHOLDER)
    if placeholders:
        suffix = " ".join(placeholders)
        text = f"{text} {suffix}".strip() if text else suffix
    return text


def _table_cell_images(table_node) -> list:
    """表内图片（文档顺序）-> [(src, alt)]；供发射器在表后补独立图片引用。"""
    images = []
    for img in table_node.find_all("img"):
        src = (img.get("src") or "").strip()
        if not src:
            continue
        images.append((src, (img.get("alt") or "").strip()))
    return images


def _expand_table_grid(table_node) -> list:
    """<table> -> 显式字符串网格；colspan/rowspan 展开（md/TeX 共用）。

    口径（Lead 拍板 A，见 tests/test_stage3_export_table_spans.py）：
    - colspan=c：锚点格放文本，右侧 c-1 格置空；
    - rowspan=r：锚点格放文本，下方 r-1 行对应格置空（文本不重复，
      内容守卫恒友好）；
    - 行数 = <tr> 数（rowspan 越界按 HTML 语义裁到表尾，不造幻影行）；
    - 只动 md/TeX 共用事件流；EPUB 走 HTML 原样（浏览器按 span 渲染）不受影响。

    失败方向=不变：若展开后的非空文本多重集与旧口径（逐 tr 逐 cell 收集）
    不一致，回退旧口径（不展开）——绝不新增/丢失文本。
    """
    trs = table_node.find_all("tr")
    if not trs:
        return []
    legacy_rows = []
    grid: dict = {}
    occupied: dict = {}
    ncols = 0
    for row_index, tr in enumerate(trs):
        cells = tr.find_all(["th", "td"])
        legacy_row = []
        col = 0
        for cell in cells:
            text = _table_cell_text(cell)
            legacy_row.append(text)
            colspan = _table_cell_span(cell, "colspan")
            rowspan = _table_cell_span(cell, "rowspan")
            row_occ = occupied.setdefault(row_index, set())
            while col in row_occ:
                col += 1
            for dr in range(rowspan):
                target_row = row_index + dr
                if target_row >= len(trs):
                    break       # rowspan 越界：按 HTML 语义裁到表尾
                target_occ = occupied.setdefault(target_row, set())
                target_grid = grid.setdefault(target_row, {})
                for dc in range(colspan):
                    target_occ.add(col + dc)
                    target_grid.setdefault(col + dc, "")
            grid.setdefault(row_index, {})[col] = text
            col += colspan
            ncols = max(ncols, col)
        legacy_rows.append(legacy_row)
    if ncols < 1:
        return legacy_rows
    expanded_rows = [
        [grid.get(r, {}).get(c, "") for c in range(ncols)]
        for r in range(len(trs))
    ]
    legacy_texts = sorted(text for row in legacy_rows for text in row if text)
    expanded_texts = sorted(text for row in expanded_rows for text in row
                            if text)
    if legacy_texts != expanded_texts:
        return legacy_rows
    return expanded_rows


def _walk(node, events: list, in_footnotes: bool = False) -> None:
    """把章级 HTML 走成事件流：[("h", level, text)]/[("p", html)]/[("math", display, latex)]/
    [("img", src, alt, inline?, popo_width_fraction?)]/[("table", rows)]/
    [("fnref", fid, label)]/[("fndef", fid, text)]/
    [("quote", text)]/[("li", text, ordered, idx)]… 块级粒度，p 内联 html 保留给发射器；
    段内直接 img 按原位置提升为图片事件，两侧内联内容仍走原通道。"""
    from bs4 import BeautifulSoup, NavigableString, Tag

    if isinstance(node, NavigableString):
        return
    if not isinstance(node, Tag):
        return
    name = node.name
    if name in ("h1", "h2", "h3", "h4", "h5", "h6"):
        # 标题内 marker 被 binding 转成 noteref 时走 h_inline（保留内联通道，
        # md 才能发射 [^id]）；无 noteref 的纯文本标题严格走旧口径（逐字节不变）。
        # 无 noteref 的数学标题另走 h_math，避免 get_text 同时取出 MathML
        # 可见文本与 annotation x-tex 源码。
        has_noteref = node.find(
            lambda tag: tag.name == "a"
            and "noteref" in (tag.get("epub:type") or "")) is not None
        if has_noteref:
            events.append((
                "h_inline", int(name[1]),
                "".join(str(child) for child in node.children),
                _text_of(node).strip()))
        elif node.find("math") is not None:
            events.append((
                "h_math", int(name[1]),
                "".join(str(child) for child in node.children),
                _text_of(node).strip()))
        else:
            events.append(("h", int(name[1]), _text_of(node).strip()))
    elif name == "aside" and "footnotes" in (node.get("class") or []):
        for p in node.find_all("p", class_="footnote"):
            fid = (p.get("id") or "").removeprefix("fn_")
            # 多 marker → 同一注文时有多条回链：全部剥掉，只留注文
            for backlink in p.find_all("a"):
                if (backlink.get("href") or "").startswith("#fnref_"):
                    backlink.extract()
            text = _footnote_text(p)
            if fid:
                events.append(("fndef", fid, text))
            else:
                events.append(("orphanfn", text))
    elif name == "math":
        latex = _clean_latex(node.get("alttext", ""))
        display = node.get("display") == "block"
        events.append(("math", display, latex))
    elif name == "img":
        events.append(("img", node.get("src", ""), node.get("alt", ""), None,
                       node.get("data-popo-width-frac")))
    elif name == "table":
        # 单元格走内联通道：$...$/math 提取 alttext（否则 get_text 把公式
        # 压成扁平 unicode——高数导数公式表实测），fnref 一并占位。
        # task-8：colspan/rowspan 展开成显式网格（md/TeX 与 EPUB 视觉行列
        # 对等；展开异常自动回退旧口径，内容不加不丢）；表内嵌图另带
        # [(src, alt)]，由发射器在表后按序补独立图片引用（P1：jixie 533 张
        # 表内嵌图不再在 md/TeX 静默丢失）。
        rows = _expand_table_grid(node)
        if rows:
            events.append(("table", rows, _table_cell_images(node)))
    elif name == "div" and "epigraph" in (node.get("class") or []):
        # 风格通道：div.epigraph → 事件 ("epigraph", [行内 HTML…])，每行一个 p
        # （行内 HTML 交发射器走各自的内联通道，公式/脚注引用不丢）
        lines = []
        for p in node.find_all("p"):
            lines.append("".join(str(c) for c in p.children))
        if not lines:  # 防御：非标准容器不丢内容
            lines = [str(c) for c in node.children]
        events.append(("epigraph", lines))
    elif name == "pre" and "code-block" in (node.get("class") or []):
        # 风格通道：code_block → 事件 ("code", 原样文本)，行/换行不动
        # （发射器：md 围栏代码块、TeX verbatim，均不做文本转义/改写）
        events.append(("code", _text_of(node)))
    elif name in ("p", "blockquote", "li"):
        html_inner = "".join(str(c) for c in node.children)
        # 图注/表注（EPUB 渲染层的 p.caption）→ 独立事件，md/TeX 用居中样式，
        # 不再混作正文段落（用户验收 2026-11-04：图注要跟正文区分开）。
        if name == "p" and "caption" in (node.get("class") or []):
            events.append(("caption", html_inner))
            return
        if name == "p" and "index-lines" in (node.get("class") or []):
            events.append(("p_lines", html_inner))
            return
        kind = {"p": "p", "blockquote": "quote", "li": "li"}[name]
        if name == "p" and any(isinstance(child, Tag) and child.name == "img"
                               for child in node.children):
            inline_parts = []
            for child in node.children:
                if isinstance(child, Tag) and child.name == "span" and "caption" in (child.get("class") or []):
                    if inline_parts:
                        events.append((kind, "".join(inline_parts), "split"))
                        inline_parts = []
                    events.append(("caption", "".join(str(c) for c in child.children), "inline"))
                elif isinstance(child, Tag) and child.name == "img":
                    if inline_parts:
                        events.append((kind, "".join(inline_parts), "split"))
                        inline_parts = []
                    events.append(("img", child.get("src", ""), child.get("alt", ""), "inline",
                                   child.get("data-popo-width-frac")))
                else:
                    inline_parts.append(str(child))
            if inline_parts:
                events.append((kind, "".join(inline_parts), "split"))
            return
        events.append((kind, html_inner))
    else:
        for c in node.children:
            _walk(c, events)


def _inline_html_to_text(s: str) -> str:
    """段落内联 HTML → 含占位的文本：
    <math> → \\x00MATHI/B latex \\x00；noteref 链接 → \\x00FNREF fid \\x00；
    序数sup后缀 → \\x00SUP suffix \\x00；其余标签剥壳留文字。
    占位在发射器各自的转义**之后**替换（防 LaTeX 源码
    被 tex_escape 摧毁——初版教训）。"""
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(s, "html.parser")
    for m in soup.find_all("math"):
        latex = _clean_latex(m.get("alttext", ""))
        kind = "MATHB" if m.get("display") == "block" else "MATHI"
        m.replace_with(f"\x00{kind}\x00{latex}\x00")
    for sup in soup.find_all("sup"):
        value = sup.get_text().strip()
        if value.casefold() in ("st", "nd", "rd", "th"):
            sup.replace_with(f"\x00SUP\x00{value}\x00")
    for a in soup.find_all("a"):
        href = a.get("href", "")
        if "noteref" in (a.get("epub:type") or ""):
            a.replace_with(f"\x00FNREF\x00{href.removeprefix('#fn_')}\x00")
        else:
            a.replace_with(a.get_text())
    return re.sub(r"(\d)\s+\x00SUP\x00",
                  lambda match: match.group(1) + "\x00SUP\x00", soup.get_text())


_MARK_RE = re.compile(r"\x00(MATHI|MATHB|FNREF|SUP)\x00(.*?)\x00", re.S)

# md 围栏代码块内容的换行占位符：render_unit_md 末尾会把连续空行折叠
# （旧行为），代码块内容必须逐行原样，故先占位、拼接折叠后再还原。
_MD_CODE_NL = "\x00CODE_NL\x00"

#: task-11 B：Stage1 markdown 列表转义残留。Stage1 文本块以 "\- " 起头
#: （Markdown 转义连字符），被当普通文本输出后 md 裸出反斜杠、TeX 经
#: textbackslash 后在 PDF 可见（qft 109 处）。只认「行首/段首 + 反斜杠 +
#: 连字符 + 空白」的确定形态，其余位置/其余反斜杠一律不动（失败方向=不动）。
_LIST_ESCAPE_RE = re.compile(r"(?m)^([ \t]*)\\(?=-[ \t])")


def _normalize_text_artifacts(s: str) -> str:
    """正文/注文纯文本段的窄归一（task-11 B，失败方向=不动）。"""
    if "\\-" not in s:
        return s
    return _LIST_ESCAPE_RE.sub(r"\1", s)


def _footnote_text(p) -> str:
    """注文 p → 文本；含 MathML 时走内联占位通道（task-11 A）。

    旧实现 _text_of(p)（BeautifulSoup get_text）会把 MathML 可见文字与
    annotation encoding=application/x-tex 的源码同时取出，md/tex 注文
    出现 "f(x)f(x)"、"x0x_0" 这类重复（EPUB 无此问题）。含 math 时改用
    _inline_html_to_text 生成 MATHI 占位，由 md/tex 发射器渲染；纯文本注文
    仍走旧口径，输出逐字节不变。
    """
    if p.find("math") is None:
        return _text_of(p).strip()
    return _inline_html_to_text("".join(str(child) for child in p.children)).strip()


def _emit_note_md(text: str) -> str:
    """md 注文发射：有内联占位走 token 通道（A）；纯文本走 B 归一。"""
    if _MARK_RE.search(text):
        return _emit_tokens_md(text, inline_only=True)
    return _normalize_text_artifacts(text)


def _emit_note_tex(text: str, fns: dict[str, str]) -> str:
    """TeX 注文发射：有占位走 token 通道（A，注文内数学降级行内）；
    纯文本走 B 归一后转义。"""
    if _MARK_RE.search(text):
        return _emit_tokens_tex(text, fns, in_cell=True)
    return _tex_escape(_normalize_text_artifacts(text), quotes=True)


def _emit_tokens_md(txt: str, inline_only: bool = False) -> str:
    """占位符 → md。inline_only=True：注文单行定义内 MATHB 也降级行内
    （"[^id]:" 行容不下块级公式换行，task-11 A）。纯文本段顺带做 B 归一。"""
    def rep(m):
        kind, body = m.group(1), _html.unescape(m.group(2))
        if kind == "MATHI":
            return f"${body}$"
        if kind == "MATHB":
            if inline_only:
                return f"${body}$"
            # 空行环绕成独立段落——否则 Typora/GFM 把行内 $$ 退化为源码/行内
            # （实测：记作 $$…$$ 其中 被渲染成左对齐小字甚至源码块）
            return f"\n\n$${body}$$\n\n"
        if kind == "SUP":
            return f"<sup>{body}</sup>"
        return f"[^{body}]"
    out = []
    last = 0
    for m in _MARK_RE.finditer(txt):
        out.append(_normalize_text_artifacts(txt[last:m.start()]))
        out.append(rep(m))
        last = m.end()
    out.append(_normalize_text_artifacts(txt[last:]))
    return "".join(out)


def _emit_tokens_tex(txt: str, fns: dict[str, str], in_cell: bool = False) -> str:
    parts = _MARK_RE.split(txt)
    # 偶数 ASCII 双引号沿用原交替转换；奇数仅按上下文明确的开／闭方向转换，
    # 英寸等歧义保持原字符。math 占位符内部一律不碰（病例 071）。
    quote_total = sum(p.count('"') for p in parts[0::3])
    convert_quotes = quote_total > 0
    positional_quotes = quote_total % 2 == 1
    quote_open = True

    def _escape_text(seg: str) -> str:
        nonlocal quote_open
        # task-11 B：正文纯文本段的段首 "\- " 工件归一（数学占位段不走这里）
        seg = _normalize_text_artifacts(seg)
        if convert_quotes:
            seg, quote_open = _tex_quotes_span(seg, quote_open, positional=positional_quotes)
        return _tex_escape(seg)

    out = []
    # split 结果：[text, kind, body, text, kind, body, ...]
    i = 0
    while i < len(parts):
        if i + 2 <= len(parts) - 1 and parts[i + 1] in ("MATHI", "MATHB", "FNREF", "SUP"):
            out.append(_escape_text(parts[i]))
            kind, body = parts[i + 1], parts[i + 2]
            if kind == "MATHI":
                out.append(f"${_tex_math_sanitize(body)}$")
            elif kind == "MATHB":
                if in_cell:
                    # 表格单元格禁 display 数学（longtable l/p 列内 \\[\\] 必炸，
                    # 机械设计手册 21 处 Missing $ 级联实测）——降级行内
                    out.append(f"${_tex_math_sanitize(body)}$")
                else:
                    out.append(f"\n\\[{_tex_math_sanitize(body)}\\]\n")
            elif kind == "SUP":
                out.append(f"\\textsuperscript{{{body}}}")
            else:
                # task-11 A：注文含 MathML 占位时走 token 通道（否则 x-tex 源码
                # 与 MathML 文本双重输出）；纯文本逐字节沿用旧口径（含 B 归一）。
                out.append(f"\\footnote{{{_emit_note_tex(fns.get(body, ''), fns)}}}")
            i += 3
        else:
            out.append(_escape_text(parts[i]))
            i += 1
    return "".join(out)


def _col_spec_tex(rows: list[list[str]], ncol: int) -> str:
    """longtable 列宽按各列最大单元格长度加权（'l' 列不换行，长文本单元格
    做出 4386pt Overfull 实测）；raggedright 防窄列两端对齐拉花。

    B1 hanyu 用户实测：p{...} 宽度直接按 \\linewidth 比例相加时，每列还要另加
    两侧 \\tabcolsep 内边距（共 2*ncol*\\tabcolsep = 12~72pt），整表右侧出头
    （48 条 Overfull \\hbox in alignment）。故各列内容宽之和 = \\linewidth -
    2*ncol*\\tabcolsep，用 \\dimexpr 精确分配。
    """
    weights: list[int] = []
    for ci in range(ncol):
        w = max((len(_MARK_RE.sub("", r[ci])) for r in rows if ci < len(r)),
                default=1)
        weights.append(max(3, min(w, 30)))
    total = sum(weights)
    pad = 2 * ncol
    return "".join(
        ">{\\raggedright\\arraybackslash}p{\\dimexpr"
        "(\\linewidth-%d\\tabcolsep)*%d/%d\\relax}"
        % (pad, w, total) for w in weights)


# ---------------------------------------------------------------------------
# Markdown 发射器（GFM / Pandoc 方言）
# ---------------------------------------------------------------------------

_MD_IMG_RE = re.compile(r"^images/")


def _md_escape_cell(s: str) -> str:
    return s.replace("|", "\\|").replace("\n", " ")


_NOTES_LABEL = {"zh": "注释", "ja": "注"}
_TOC_LABEL = {"zh": "目录", "ja": "目次"}


def _notes_label(lang: str) -> str:
    """尾注列表标题随书语言（FG 英文书 EN preamble 下 '注释' 缺字形实测）。"""
    return _NOTES_LABEL.get(lang, "Notes")


def render_unit_md(unit: dict, dialect: str = "gfm", lang: str = "zh",
                   img_prefix: str = "", title_level: int = 2) -> str:
    """一个单元 → Markdown 文本。脚注定义收章末（[^N]: … 语法）；
    显式 notes／章末注节的 orphanfn 按原编号原位输出。
    img_prefix：分章形态下章节文件在 chapters/ 子目录，图片链接需 '../'
    上溯到包级 images/（分章 md 全部图片加载失败实测）。"""
    from bs4 import BeautifulSoup
    out = []
    fndefs: list[tuple[str, str]] = []
    orphans: list[str] = []
    # 标题显示：与 EPUB nav/<title> 共用 _display_title（P3a：标题上标标记不进产物标题）
    import stage3_epub as _s3
    title_display = unit.get("title_display") or _s3._display_title(unit.get("title", ""))
    title_level = max(1, min(int(title_level), 6))
    # 标题内 marker 的 binding 引用（EPUB 标题不在 unit["parts"]，md 补 [^id]；
    # 定义随本章 aside 的 fndef 发一次。无 binding 时该字段不存在，逐字节不变）
    title_refs = "".join(f"[^{fn_id}]" for fn_id in
                         unit.get("title_noteref_ids") or [])
    if unit.get("heading_lead"):
        lead = _emit_tokens_md(_inline_html_to_text(unit["heading_lead"]["html"]))
        out.append(f"\n{lead}\n")
    out.append(f"\n{'#' * title_level} {title_display}{title_refs}\n")
    events: list = []
    soup = BeautifulSoup(_unit_html(unit), "html.parser")
    for el in soup.find_all(recursive=False):
        _walk(el, events)
    # soup 顶层可能只有一层包装
    if not events:
        for el in soup.contents:
            _walk(el, events)
    fn_n = [0]

    def inline(s: str) -> str:
        return _emit_tokens_md(_inline_html_to_text(s))

    title_key = re.sub(r"\s+", "", title_display)
    for ev in events:
        if ev[0] == "h":
            if re.sub(r"\s+", "", ev[2]) == title_key:
                continue                      # 章题与单元标题重复 → 不重复吐
            out.append(f"\n{'#' * min(max(2, title_level + int(ev[1]) - 2), 6)} {ev[2]}\n")
        elif ev[0] == "h_inline":
            # 标题内脚注引用（binding）走内联通道 → md 标题里发 [^id]
            if re.sub(r"\s+", "", ev[3]) == title_key:
                continue
            level = min(max(2, title_level + int(ev[1]) - 2), 6)
            t = inline(ev[2]).strip()
            if t:
                out.append(f"\n{'#' * level} {t}\n")
        elif ev[0] == "h_math":
            if re.sub(r"\s+", "", ev[3]) == title_key:
                continue
            level = min(max(2, title_level + int(ev[1]) - 2), 6)
            t = inline(ev[2]).strip()
            if t:
                out.append(f"\n{'#' * level} {t}\n")
        elif ev[0] == "caption":
            # 图注/表注：md 用斜体独占段（与正文区分；内容不丢）
            t = inline(ev[1]).strip()
            if t:
                out.append("\n*" + t + "*\n")
        elif ev[0] == "p":
            t = inline(ev[1]).strip()
            if t:
                out.append(t + "\n")
        elif ev[0] == "p_lines":
            t = inline(ev[1]).strip()
            if t:
                out.append(t.replace("\n", "  \n") + "\n")
        elif ev[0] == "quote":
            t = inline(ev[1]).strip()
            out.append("> " + t.replace("\n", "\n> ") + "\n")
        elif ev[0] == "epigraph":
            # 风格通道：epigraph → 引用块；逐行一个 > 行，行末两空格硬换行
            lines = [inline(x).strip().replace("\n", " ") for x in ev[1]]
            lines = [ln for ln in lines if ln]
            if lines:
                out.append("")
                for ln in lines:
                    out.append(f"> {ln}  ")
                out.append("")
        elif ev[0] == "code":
            # 风格通道：code_block → 围栏代码块（语言留空），前后空行
            text = ev[1].replace("\r\n", "\n").rstrip("\n")
            fence = "```"
            while fence in text:   # 内容自带反引号围栏 → 加长围栏，绝不改内容
                fence += "`"
            out.append("")
            out.append(fence)
            out.append(text.replace("\n", _MD_CODE_NL))
            out.append(fence)
            out.append("")
        elif ev[0] == "li":
            out.append("- " + inline(ev[1]).strip())
        elif ev[0] == "math":
            _, display, latex = ev
            out.append(f"\n$${latex}$$\n" if display else f"${latex}$")
        elif ev[0] == "img":
            src, alt = ev[1], ev[2]
            out.append(f"\n![{alt}]({img_prefix}{src})\n")
        elif ev[0] == "table":
            rows = ev[1]
            images = ev[2] if len(ev) > 2 else []
            ncol = max(len(r) for r in rows)
            rows = [(r + [""] * ncol)[:ncol] for r in rows]
            out.append("")
            out.append("| " + " | ".join(_md_escape_cell(_emit_tokens_md(c))
                                          for c in rows[0]) + " |")
            out.append("|" + "---|" * ncol)
            for r in rows[1:]:
                out.append("| " + " | ".join(_md_escape_cell(_emit_tokens_md(c))
                                             for c in r) + " |")
            out.append("")
            # task-8 P1：表内嵌图（jixie 533 张）在表后按文档顺序补独立图片
            # 引用；单元格里已有可见占位（alt/[图]），表结构不变。
            for src, alt in images:
                out.append(f"![{alt}]({img_prefix}{src})")
            if images:
                out.append("")
        elif ev[0] == "fndef":
            fndefs.append((ev[1], ev[2]))
        elif ev[0] == "orphanfn":
            if unit.get("notes_in_place"):
                out.append(_emit_note_md(ev[1]) + "\n")
            else:
                orphans.append(ev[1])
    if fndefs:
        out.append("\n---\n")
        for fid, text in fndefs:
            # task-11 A/B：含数学占位走 token 通道，纯文本做段首工件归一
            out.append(f"[^{fid}]: {_emit_note_md(text)}")
    if orphans:
        # 未锚定尾注：GFM 不渲染无引用的 [^] 定义 → 退化为显式注释列表
        # （GFM/Pandoc 均安全；失败方向=不动作，内容不丢）
        out.append(f"\n**{_notes_label(lang)}**\n")
        for t in orphans:
            out.append(f"- {_emit_note_md(t)}")
    rendered = "\n".join(out).replace("\n\n\n", "\n\n").strip()
    return rendered.replace(_MD_CODE_NL, "\n") + "\n"


# ---------------------------------------------------------------------------
# TeX 发射器
# ---------------------------------------------------------------------------

_TEX_SPECIAL_BASE = {
    "#": r"\#", "$": r"\$", "%": r"\%", "&": r"\&",
    "_": r"\_", "{": r"\{", "}": r"\}", "~": r"\textasciitilde{}",
    "^": r"\textasciicircum{}", "\\": r"\textbackslash{}",
}
# 文本模式 unicode 兜底：数学命令类包 $…$，上下标补 {} 原子，罗马数字转 ASCII，
# 圈码用 \textcircled（lmroman 字体没这些字形，不映射就是满屏缺字符警告）
_TEX_TEXT_EXTRA: dict[str, str] = {}
for _ch, _cmd in _TEX_MATH_UNICODE.items():
    if _cmd.startswith("\\"):
        _TEX_TEXT_EXTRA[_ch] = f"${_cmd}$"
    elif _cmd.startswith(("^", "_")):
        _TEX_TEXT_EXTRA[_ch] = f"${{}}{_cmd}$"
    elif _cmd == "-":
        _TEX_TEXT_EXTRA[_ch] = "--"
    else:
        _TEX_TEXT_EXTRA[_ch] = _cmd
# 纯文本直替（非数学命令）：制表框线 → 破折号/竖线（izuno 96×'─' 缺字形实测）、
# 方向控制符剥除（must_defend U+200F 实测）
_TEX_TEXT_EXTRA.update({
    "─": "—", "│": "|", "┌": "+", "┐": "+", "└": "+", "┘": "+",
    "├": "+", "┤": "+", "┬": "+", "┴": "+", "┼": "+",
    "‏": "", "‎": "", "­": "",
    "　": " ",  # U+3000 全角空格（Times 无字形，机械手册 1582 处实测）
    # 圣殿（task-19）实测缺字形符号：OCR 着重号/勾选框在 SimSun/Times 均无字形，
    # 映射为同义可渲染字符（只改 TeX 显示层，md/EPUB/数据层原样）。
    # ◎ U+25CE 不映射：SimSun 有字形，归 CJK 字符类（导言区）即可保留原字符。
    "・": "·",          # U+30FB 片假名中点 → U+00B7 中点（SimSun/Times 均有字形）
    "☑": "√",          # U+2611 勾选框 → √（SimSun/Times 均有字形，等价勾选语义）
})
_TEX_TEXT_EXTRA.update({chr(0x2460 + i): f"\\textcircled{{{i + 1}}}"
                        for i in range(20)})
_TEX_TEXT_EXTRA.update({c: t for c, t in zip(
    "ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩⅪⅫ",
    ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII"])})
_TEX_SPECIAL = str.maketrans({**_TEX_SPECIAL_BASE, **_TEX_TEXT_EXTRA})
_TEX_LEVEL = {1: "chapter", 2: "section", 3: "subsection", 4: "subsubsection", 5: "paragraph"}


_CTRL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


# 英文成对引号（病例 071）：ASCII " 进 xelatex 文本模式被渲染成右双引号
# （defend PDF 首屏 ”Society Must Be Defended”：左右两个引号同侧实测）。
# 显示层窄守卫：仅 TeX 导出转 LaTeX 开/闭引号；落单（奇数个）整串不动作，
# 宁可保留原样也不制造半对引号。数学区不经过此路径（math 占位符独立发射）。
_TEX_QUOTE_OPEN = "``"
_TEX_QUOTE_CLOSE = "''"


def _tex_quotes(s: str) -> str:
    """纯函数：整串成对 ASCII 双引号 → ``…''；奇数个整串原样返回。"""
    if s.count('"') % 2:
        return s
    return _tex_quotes_span(s, True)[0]


def _tex_quotes_span(s: str, opening: bool, *, positional: bool = False) -> tuple[str, bool]:
    """偶数引号按原状态交替转换；positional 时仅处理方向明确的奇数引号。"""
    if not positional or s.count('"') % 2 == 0:
        out = []
        for ch in s:
            if ch == '"':
                out.append(_TEX_QUOTE_OPEN if opening else _TEX_QUOTE_CLOSE)
                opening = not opening
            else:
                out.append(ch)
        return "".join(out), opening
    out = []
    for index, ch in enumerate(s):
        if ch != '"':
            out.append(ch)
            continue
        before = s[index - 1] if index else ""
        after = s[index + 1] if index + 1 < len(s) else ""
        is_open = ((not before or before.isspace() or before in "([{—–")
                   and bool(after) and not after.isspace())
        is_close = ((not after or after.isspace() or after in ".,!?;:)]}—–-")
                    and bool(before) and not before.isspace() and not before.isdigit())
        if is_open and not is_close:
            out.append(_TEX_QUOTE_OPEN)
        elif is_close and not is_open:
            out.append(_TEX_QUOTE_CLOSE)
        else:
            out.append(ch)
    return "".join(out), opening


_TEX_TITLE_NUMBER_RE = re.compile(
    r"^(第?[一二三四五六七八九十百千零〇\d]+[章节编部]?|[一二三四五六七八九十百千零〇]+|\d{1,3})"
    r"[ \u3000]+")


def _tex_title_escape(s: str) -> str:
    """TeX 标题转义：编号与标题文字之间插入显式 0.45em 间隔（显示层窄修）。

    背景：xeCJK 默认忽略 CJK 字符之间的 ASCII 空格，PDF 里会渲染成
    「第一章语义研究」；md/EPUB 正常。全角空格 U+3000 会被 _TEX_TEXT_EXTRA
    归一成 ASCII 空格（字体缺字形兜底），仍会被吞，故用 \hspace 显式胶水；
    只改 TeX 标题显示，不改内容/锚点/md/EPUB。失败方向：不匹配则普通转义。
    """
    m = _TEX_TITLE_NUMBER_RE.match(s)
    if not m:
        return _tex_escape(s, quotes=True)
    return (_tex_escape(m.group(1), quotes=True) + r"\hspace{0.45em}"
            + _tex_escape(s[m.end():], quotes=True))

def _tex_math_title_tokens(html_text: str, fns: dict[str, str]) -> str:
    """数学标题走内联 token 通道，同时保留既有章号间距规则。"""
    txt = _inline_html_to_text(html_text)
    match = _TEX_TITLE_NUMBER_RE.match(txt)
    if not match:
        return _emit_tokens_tex(txt, fns)
    return (_tex_title_escape(txt[:match.end()])
            + _emit_tokens_tex(txt[match.end():], fns))


def _tex_escape(s: str, *, quotes: bool = False) -> str:
    # quotes=True：单串路径（标题/作者/caption/脚注）整串成对转换；正文由
    # _emit_tokens_tex 跨 math 段统一处理，此处不得二次转换（否则半对引号）
    if quotes:
        s = _tex_quotes(s)
    # C0 控制字符是 VLM 输出的工件（must_defend U+0019 实测），进 tex 即
    # "Text line contains an invalid character"——剥除，内容无损
    return _CTRL_CHARS_RE.sub("", s).translate(_TEX_SPECIAL)


def _referenced_fids(events):
    """收集单元内被 noteref 引用到的脚注 fid（用于识别"有正文但无引用"的脚注）。"""
    used = set()

    def scan(txt):
        for kind, body in _MARK_RE.findall(txt):
            if kind == "FNREF":
                used.add(body)

    for ev in events:
        kind = ev[0]
        if kind in ("p", "quote", "li", "caption"):
            scan(_inline_html_to_text(ev[1]))
        elif kind == "epigraph":
            for line in ev[1]:
                scan(_inline_html_to_text(line))
        elif kind == "table":
            for row in ev[1]:
                for cell in row:
                    scan(cell)
    return used


def _squash_plain(html_text):
    """HTML 片段 → 压白纯文本（仅用于图题重复判定，不改输出）。"""
    if not isinstance(html_text, str):
        return ""
    text = re.sub(r"<[^>]+>", " ", html_text)
    text = _html.unescape(text)
    return re.sub(r"\s+", "", text)


def _drop_duplicate_img_captions(events):
    """TeX 专用（FIXLOG 122）：图 alt 与紧随其后的图注段同文时，去掉 \caption*。

    现状：popo image 块同时发射 <img alt=cap> 与 <p><small>cap</small></p>。
    EPUB alt 不可见无重复；TeX 的 \caption* 与图注段都会显示 → 图题重复两行。
    段内图片的普通 caption 在图内保留 alt，抑制同原段落中同文的重复 caption 事件；
    带 noteref 的 caption 保留独立事件及链接，不只留纯文本 alt；
    去重只清空alt，inline与已核小幅Popo资产宽度元数据随事件保留。
    失败方向=不变：alt 为空 / 找不到对应 caption / 文本不同 → 原样保留。
    """
    covered_caption_indexes = set()
    out = []
    for i, ev in enumerate(events):
        if i in covered_caption_indexes:
            continue
        if ev[0] == "img":
            alt = _squash_plain(ev[2]) if len(ev) > 2 else ""
            if alt and len(ev) > 3 and ev[3] == "inline":
                next_index = next((j for j, following in enumerate(events[i + 1:], i + 1)
                                   if not (following[0] == "p" and len(following) > 2
                                           and following[2] == "split")
                                   and not (following[0] == "img" and len(following) > 3
                                            and following[3] == "inline")), None)
                if (next_index is not None and events[next_index][0] == "caption"
                        and alt == _squash_plain(events[next_index][1])):
                    if 'epub:type="noteref"' in events[next_index][1]:
                        out.append(("img", ev[1], "", *ev[3:]))
                    else:
                        out.append(ev)
                        covered_caption_indexes.add(next_index)
                    continue
            if (i + 1 < len(events) and events[i + 1][0] in ("p", "caption")
                    and alt and alt == _squash_plain(events[i + 1][1])):
                out.append(("img", ev[1], "", *ev[3:]))
                continue
        out.append(ev)
    return out


def render_unit_tex(unit: dict, lang: str = "zh") -> str:
    """一个单元 → TeX 片段。脚注直接用 \footnote{…} 内联。

    B1 hanyu 实证：脚注引用可能落在数学块内（HTML 里变成 \textcircled{1} 而非
    noteref），此时 fndef 无 FNREF 对应。若只按引用发射，该条脚注内容会从 TeX
    静默消失（EPUB/md 完整）→ 章末"注释"列表兜底，内容不丢（失败方向=多列不少列）。
    显式 notes／章末注节的 orphanfn 在单元标题之后按事件原位置输出，不走该兜底。
    """
    from bs4 import BeautifulSoup
    out = []
    fns: dict[str, str] = {}
    orphans: list[str] = []
    events: list = []
    soup = BeautifulSoup(_unit_html(unit), "html.parser")
    for el in soup.find_all(recursive=False):
        _walk(el, events)
    if not events:
        for el in soup.contents:
            _walk(el, events)
    events = _drop_duplicate_img_captions(events)
    for ev in events:
        if ev[0] == "fndef":
            fns[ev[1]] = ev[2]
        elif ev[0] == "orphanfn" and not unit.get("notes_in_place"):
            orphans.append(ev[1])
    # 标题携带书自身编号（"第二章 导数与微分"），一律星号命令+手动入 TOC，
    # 杜绝自动编号叠加成"第二章 第二章"（页眉/目录双重编号实测）
    # 标题显示与 EPUB nav 共用 _display_title（P3a：上标标记不进 tex 标题）
    import stage3_epub as _s3
    title_display = unit.get("title_display") or _s3._display_title(unit.get("title", ""))
    if unit.get("kind") == "divider":
        t = _tex_title_escape(title_display)
        out.append(f"\\part*{{{t}}}\n\\addcontentsline{{toc}}{{part}}{{{t}}}\n")
    else:
        t = _tex_title_escape(title_display)
        out.append(f"\\chapter*{{{t}}}\n\\addcontentsline{{toc}}{{chapter}}{{{t}}}\n"
                   f"\\markboth{{{t}}}{{}}\n")

    if unit.get("heading_lead"):
        # chapter/part clear the page before typesetting their argument. A
        # separate paragraph before the command would strand the lead on the
        # preceding page. Only the displayed argument changes, never the TOC.
        lead = _emit_tokens_tex(_inline_html_to_text(unit["heading_lead"]["html"]), fns)
        prefix = "{\\normalfont\\normalsize " + lead + "\\newline}\\medskip "
        command = "\\part*{" if unit.get("kind") == "divider" else "\\chapter*{"
        out[-1] = out[-1].replace(command, command + prefix, 1)

    def inline(s: str) -> str:
        return _emit_tokens_tex(_inline_html_to_text(s), fns)

    title_key = re.sub(r"\s+", "", title_display)
    for ev in events:
        if ev[0] == "h":
            if re.sub(r"\s+", "", ev[2]) == title_key:
                continue
            cmd = _TEX_LEVEL.get(min(ev[1], 5), "paragraph")
            t = _tex_title_escape(ev[2])
            line = f"\\{cmd}*{{{t}}}\n"
            if cmd in ("section", "subsection"):
                line += f"\\addcontentsline{{toc}}{{{cmd}}}{{{t}}}\n"
            out.append(line)
        elif ev[0] == "h_inline":
            # 标题内 marker 的注文不进 \section*（移动参数里 \footnote 脆弱）；
            # 标题文本按旧口径、注文由章末"注释"列表兜底（内容不丢，
            # 自动 footnote 编号/正文内联 \footnote 不受影响）
            if re.sub(r"\s+", "", ev[3]) == title_key:
                continue
            cmd = _TEX_LEVEL.get(min(ev[1], 5), "paragraph")
            t = _tex_title_escape(ev[3])
            line = f"\\{cmd}*{{{t}}}\n"
            if cmd in ("section", "subsection"):
                line += f"\\addcontentsline{{toc}}{{{cmd}}}{{{t}}}\n"
            out.append(line)
        elif ev[0] == "h_math":
            if re.sub(r"\s+", "", ev[3]) == title_key:
                continue
            cmd = _TEX_LEVEL.get(min(ev[1], 5), "paragraph")
            t = _tex_math_title_tokens(ev[2], fns)
            line = f"\\{cmd}*{{{t}}}\n"
            if cmd in ("section", "subsection"):
                line += f"\\addcontentsline{{toc}}{{{cmd}}}{{{t}}}\n"
            out.append(line)
        elif ev[0] == "caption":
            # 图注/表注：TeX 居中+小字号（\small），与正文段落区分；
            # 失败方向=内容照常输出（不在渲染层吞图注）
            t = inline(ev[1]).strip()
            if t:
                out.append("\\begin{center}\\small " + t + "\\end{center}\n")
        elif ev[0] == "p":
            t = inline(ev[1]).strip()
            if t:
                out.append(t + "\n")
        elif ev[0] == "p_lines":
            t = inline(ev[1]).strip()
            if t:
                out.append(t.replace("\n", " " + "\\\\" + "\n") + "\n")
        elif ev[0] == "quote":
            out.append("\\begin{quote}\n" + inline(ev[1]).strip() + "\n\\end{quote}\n")
        elif ev[0] == "epigraph":
            # 风格通道：epigraph → 居中方框（fbox + minipage 属 LaTeX 内核，
            # 模板无需新宏包）；逐行 _tex_escape(quotes=True)，行间 \\\\ 换行。
            # 行内有公式/脚注（占位符）时走内联通道，不丢内容。
            lines = []
            for line_html in ev[1]:
                txt = _inline_html_to_text(line_html)
                if "\x00" in txt:
                    rendered = _emit_tokens_tex(txt, fns).strip()
                else:
                    rendered = _tex_escape(txt.strip(), quotes=True)
                if rendered:
                    lines.append(rendered)
            if lines:
                body = " \\\\\n".join(lines)
                out.append(
                    "\\begin{center}\n"
                    "\\fbox{\\begin{minipage}{0.85\\linewidth}\n"
                    "\\centering\\itshape\n"
                    + body + "\n"
                    "\\end{minipage}}\n"
                    "\\end{center}\n")
        elif ev[0] == "code":
            # 风格通道：code_block → verbatim 原样（LaTeX 内核，无需新宏包）；
            # 不做 _tex_escape（代码/式子的 & % _ 等要按字面显示）
            text = ev[1].replace("\r\n", "\n").rstrip("\n")
            if "\\end{verbatim}" in text:
                # 兜底：内容自带环境结束标记会把 verbatim 提前截断 → 转义行
                # （内容不丢、可编译；绝不留下截断的 LaTeX）
                out.append("\\begin{quote}\n"
                           + "\\\\\n".join(_tex_escape(line)
                                             for line in text.split("\n"))
                           + "\n\\end{quote}\n")
            else:
                out.append("\\begin{verbatim}\n" + text + "\n\\end{verbatim}\n")
        elif ev[0] == "orphanfn" and unit.get("notes_in_place"):
            out.append(_emit_note_tex(ev[1], fns) + "\n")
        elif ev[0] == "li":
            out.append("\\begin{itemize}\n\\item " + inline(ev[1]).strip() + "\n\\end{itemize}\n")
        elif ev[0] == "math":
            _, display, latex = ev
            out.append(f"\n\\[{_tex_math_sanitize(latex)}\\]\n" if display
                       else f"${_tex_math_sanitize(latex)}$")
        elif ev[0] == "img":
            src, alt = ev[1], ev[2]
            cap = f"\\caption*{{{_tex_escape(alt, quotes=True)}}}" if alt else ""
            # [H] 精确就位 + \caption*（书自带图号"图 1-7"，自动编号叠加成
            # "图 11: 图 1-7" 实测；caption 宏包提供星号形式）
            out.append("\\begin{figure}[H]\n\\centering\n"
                       f"\\includegraphics[{_tex_img_options_for_event(ev)}]{{{src}}}\n{cap}\n\\end{{figure}}\n")
        elif ev[0] == "table":
            rows = ev[1]
            ncol = max(len(r) for r in rows)
            rows = [(r + [""] * ncol)[:ncol] for r in rows]
            spec = _col_spec_tex(rows, ncol)
            out.append("\\begin{longtable}{" + spec + "}\\toprule\\relax")
            if len(rows) > 1:
                out.append(" & ".join(f"\\textbf{{{_emit_tokens_tex(c, fns, in_cell=True)}}}" for c in rows[0])
                           + " \\\\ \\midrule\\relax")
            else:
                # 空表体（单行表）：\midrule\relax 后紧跟 \bottomrule 会断
                # \noalign 连锁（Misplaced \noalign 探针实测——韩非子目录
                # 单行表）；无数据行也没有 '(' 首单元格吞 trim 的 FG 场景，
                # \relax 本就多余
                out.append(" & ".join(f"\\textbf{{{_emit_tokens_tex(c, fns, in_cell=True)}}}" for c in rows[0])
                           + " \\\\ \\midrule")
            for ri, r in enumerate(rows[1:]):
                # 非末行 \\ 后 \relax：次行首字符为 '[' 的单元格不被吞成 \\[dimen]
                # 可选参数（机械手册 '[图]'/'[图：…]' 单元格实测）；末行不加——
                # \bottomrule 的 \noalign 必须紧跟 \\（Misplaced \noalign 599 实测）
                tail = " \\\\ \\relax" if ri < len(rows) - 2 else " \\\\"
                out.append(" & ".join(_emit_tokens_tex(c, fns, in_cell=True) for c in r)
                           + tail)
            out.append("\\bottomrule\\end{longtable}\n")
            # task-8 P1：表内嵌图在表后按文档顺序补独立图片引用
            # （\includegraphics；文件由 _copy_images 带入 images/）。
            for _src, _alt in (ev[2] if len(ev) > 2 else []):
                _cap = (f"\\caption*{{{_tex_escape(_alt, quotes=True)}}}\n"
                        if _alt else "")
                out.append("\\begin{figure}[H]\n\\centering\n"
                           f"\\includegraphics[{_TEX_IMG_OPTIONS}]{{{_src}}}\n"
                           + _cap + "\\end{figure}\n")
    # 未锚定尾注 + 未被引用的 fndef：章末显式注释列表（内容不丢）
    used_fids = _referenced_fids(events)
    unreferenced = [text for fid, text in fns.items() if fid not in used_fids]
    notes = unreferenced + orphans
    if notes:
        out.append(f"\n\\paragraph{{{_notes_label(lang)}}}\n\\begin{{itemize}}")
        for t in notes:
            # task-11 A/B：含数学占位走 token 通道；纯文本做段首工件归一
            out.append("\\item " + _emit_note_tex(t, fns))
        out.append("\\end{itemize}\n")
    return "\n".join(out).replace("\n\n\n", "\n\n")


# ---------------------------------------------------------------------------
# 出口编排
# ---------------------------------------------------------------------------

def _slug(title: str, idx: int) -> str:
    s = re.sub(r'[\\/:*?"<>|\s]+', "_", title.strip())[:48].strip("_")
    return f"{idx:02d}-{s or 'untitled'}"


def _safe_stem(name: str) -> str:
    """文件名安全化（Windows 禁冒号——否则写进 ADS 流，文件在目录里不可见）。"""
    s = re.sub(r'[\\/:*?"<>|]+', "_", name).rstrip(" .")
    return s or "book"


def _copy_images(images_dir: str, out_dir: Path,
                extra_dirs: tuple = ()) -> str:
    """把图片复制到 out_dir/images/，返回相对链接前缀 'images/'。无图则空目录。

    extra_dirs：阶段1 popo 图片资产目录（<workdir>/assets/）等额外来源；
    同名文件先到先得（Stage1 images 优先），绝不覆盖已复制文件。
    顺手带封面：工作目录根的 cover.jpg（stage3 封面提取产物）一并复制。"""
    dst = out_dir / "images"
    dst.mkdir(exist_ok=True)
    copied = set()
    source_dirs = []
    if images_dir:
        source_dirs.append(images_dir)
    source_dirs.extend(path for path in extra_dirs if path)
    for source_dir in source_dirs:
        if not Path(source_dir).is_dir():
            continue
        for f in Path(source_dir).iterdir():
            if not f.is_file() or f.name in copied:
                continue
            copied.add(f.name)
            shutil.copy2(f, dst / f.name)
    for cand in (out_dir / "cover.jpg", out_dir.parent / "cover.jpg"):
        if cand.is_file():
            shutil.copy2(cand, dst / "cover.jpg")
            break
    return "images"


def export_markdown(units: list, out_dir: Path, book_name: str, title: str,
                    images_dir: str, *, split: bool = False,
                    dialect: str = "gfm", lang: str = "zh",
                    assets_dir: str = "") -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    front = (f"---\ntitle: {title}\n---\n" if dialect == "pandoc"
             else f"# {title}\n")
    if split:
        # 分章形态自含交付：<书名>_md/ 内含 index.md + chapters/ + images/
        bundle = out_dir / f"{_safe_stem(book_name)}_md"
        bundle.mkdir(parents=True, exist_ok=True)
        _copy_images(images_dir, bundle, (assets_dir,))
        chapters_dir = bundle / "chapters"
        # 整目录清写：章题在两次导出间可能变化（译文/结构重判），残留旧章
        # 文件会与新疆文件混排（061 实测：trans 目录里英文章名与中文章名
        # 并存）。chapters/ 是导出器自有产物，清空后全量重写
        if chapters_dir.is_dir():
            shutil.rmtree(chapters_dir)
        chapters_dir.mkdir(exist_ok=True)
        index_lines = [front, f"\n## {_TOC_LABEL.get(lang, 'Contents')}\n"]
        idx = 0
        for u in units:
            # chapters/ 内的文件上溯一级取包级 images/（index.md 在包级不用）
            # 分章形态：每章是独立 md 文档 → 章题保持 H1，小节降到 H2
            md = render_unit_md(u, dialect, lang, "../", title_level=1)
            title_display = u.get("title_display") or u.get("title", "")
            fn = f"chapters/{_slug(title_display, idx)}.md"
            (bundle / fn).write_text(md, encoding="utf-8")
            index_lines.append(f"- [{title_display}]({fn})")
            idx += 1
        idx_path = bundle / "index.md"
        if (bundle / "images" / "cover.jpg").is_file():
            index_lines.insert(1, "\n![封面](images/cover.jpg)\n")
        idx_path.write_text("\n".join(index_lines) + "\n", encoding="utf-8")
        return [bundle]
    _copy_images(images_dir, out_dir, (assets_dir,))
    if (out_dir / "images" / "cover.jpg").is_file():
        front += "\n![封面](images/cover.jpg)\n"
    parts = []
    under_divider = False
    for u in units:
        if u.get("matter", "body") != "body":
            # 前后页是书籍标题下的平级一节
            level = 2
        elif u.get("kind") == "divider":
            # 编/部本身 H2，其下各章 H3
            level = 2
            under_divider = True
        else:
            level = 3 if under_divider else 2
        parts.append(render_unit_md(u, dialect, lang, title_level=level))
    body = front + "\n" + "\n\n".join(parts)
    md_path = out_dir / f"{_safe_stem(book_name)}.md"
    md_path.write_text(body, encoding="utf-8")
    return [md_path]


_TEX_PREAMBLE_ZH = r"""% !TeX program = xelatex
\documentclass[UTF8,12pt]{ctexbook}
\IfFontExistsTF{Times New Roman}{\setmainfont{Times New Roman}}{%
  \IfFontExistsTF{Liberation Serif}{\setmainfont{Liberation Serif}}{%
    \IfFontExistsTF{Noto Serif}{\setmainfont{Noto Serif}}{}}}
\usepackage{amsmath,amssymb}
\usepackage{graphicx}
\usepackage{booktabs}
\usepackage{array}
\usepackage{longtable}
\usepackage{float}
\usepackage{caption}
\usepackage{extarrows}
\usepackage{yhmath}
\usepackage{slashed}
\providecommand{\overparen}[1]{\wideparen{#1}}
\usepackage{hyperref}
% U+25CB ○ 归入 CJK 字符类（默认落西文字体 lmroman 无此字形 → TeX PDF 空白）
\xeCJKDeclareCharClass{CJK}{"25CB}
% U+25CE ◎ 同理归 CJK（SimSun 有字形；圣殿 task-19 实测保留原字符即可 0 missing）
\xeCJKDeclareCharClass{CJK}{"25CE}
"""
_TEX_PREAMBLE_EN = r"""% !TeX program = xelatex
\documentclass[12pt]{book}
\usepackage{fontspec}
\IfFontExistsTF{Times New Roman}{\setmainfont{Times New Roman}}{%
  \IfFontExistsTF{Liberation Serif}{\setmainfont{Liberation Serif}}{%
    \IfFontExistsTF{Noto Serif}{\setmainfont{Noto Serif}}{}}}
\usepackage{xeCJK}
\IfFontExistsTF{SimSun}{\setCJKmainfont{SimSun}}{%
  \IfFontExistsTF{Microsoft YaHei}{\setCJKmainfont{Microsoft YaHei}}{%
    \IfFontExistsTF{Yu Gothic}{\setCJKmainfont{Yu Gothic}}{%
      \IfFontExistsTF{Noto Sans CJK SC}{\setCJKmainfont{Noto Sans CJK SC}}{}}}}
\usepackage{amsmath,amssymb}
\usepackage{graphicx}
\usepackage{booktabs}
\usepackage{array}
\usepackage{longtable}
\usepackage{float}
\usepackage{caption}
\usepackage{extarrows}
\usepackage{yhmath}
\usepackage{slashed}
\providecommand{\overparen}[1]{\wideparen{#1}}
\usepackage{hyperref}
% U+25CB ○ 归入 CJK 字符类（默认落西文字体 lmroman 无此字形 → TeX PDF 空白）
\xeCJKDeclareCharClass{CJK}{"25CB}
% U+25CE ◎ 同理归 CJK（SimSun 有字形；圣殿 task-19 实测保留原字符即可 0 missing）
\xeCJKDeclareCharClass{CJK}{"25CE}
"""
_TEX_PREAMBLE_JA = r"""% !TeX program = xelatex
\documentclass[12pt]{book}
\usepackage{xeCJK}
\IfFontExistsTF{Yu Gothic}{\setCJKmainfont{Yu Gothic}}{%
  \IfFontExistsTF{MS Gothic}{\setCJKmainfont{MS Gothic}}{%
    \IfFontExistsTF{Noto Sans CJK JP}{\setCJKmainfont{Noto Sans CJK JP}}{%
      \IfFontExistsTF{MS Mincho}{\setCJKmainfont{MS Mincho}}{}}}}
\usepackage{amsmath,amssymb}
\usepackage{graphicx}
\usepackage{booktabs}
\usepackage{array}
\usepackage{longtable}
\usepackage{float}
\usepackage{caption}
\usepackage{extarrows}
\usepackage{yhmath}
\usepackage{slashed}
\providecommand{\overparen}[1]{\wideparen{#1}}
\usepackage{hyperref}
% U+25CB ○ 归入 CJK 字符类（默认落西文字体 lmroman 无此字形 → TeX PDF 空白）
\xeCJKDeclareCharClass{CJK}{"25CB}
% U+25CE ◎ 同理归 CJK（SimSun 有字形；圣殿 task-19 实测保留原字符即可 0 missing）
\xeCJKDeclareCharClass{CJK}{"25CE}
"""


_TEX_FRAGMENT_NOTICE = r"""% ======================================================================
% 注意：本文件是 TeX 片段（无导言区），不能直接编译！
% 用法：在你的主文档导言区之后用 \input{本文件名} 引入。
% 如需可直接编译的完整文档，请在转换设置中开启「完整 TeX 文档」。
% ======================================================================
"""


def export_tex(units: list, out_dir: Path, book_name: str, title: str,
               images_dir: str, *, full: bool = True, lang: str = "zh",
               author: str = "", assets_dir: str = "") -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    _copy_images(images_dir, out_dir, (assets_dir,))
    body = "\n".join(render_unit_tex(u, lang) for u in units)
    if full:
        pre = {"zh": _TEX_PREAMBLE_ZH, "ja": _TEX_PREAMBLE_JA}.get(
            lang, _TEX_PREAMBLE_EN)
        cover = ("\\begin{center}\\includegraphics[width=0.8\\linewidth]"
                 "{images/cover.jpg}\\end{center}\n"
                 if (out_dir / "images" / "cover.jpg").is_file() else "")
        doc = (pre + f"\\title{{{_tex_escape(title, quotes=True)}}}\n"
               + (f"\\author{{{_tex_escape(author, quotes=True)}}}\n" if author else "")
               + "\\begin{document}\n\\maketitle\n" + cover
               + "\\tableofcontents\n"
               + body + "\n\\end{document}\n")
    else:
        # 片段防呆：头部注释块明示不可直接编译（TeX 注释，不影响 \input）
        doc = _TEX_FRAGMENT_NOTICE + body + "\n"
    tex_path = out_dir / f"{_safe_stem(book_name)}.tex"
    tex_path.write_text(doc, encoding="utf-8")
    return [tex_path]


def export_book(work_dir: str | Path, formats: set[str], *,
                md_split: bool = False, md_dialect: str = "gfm",
                tex_full: bool = True, export_lang: str = "auto",
                trans_lang: str = "zh", progress=None,
                engine: str | None = None) -> dict:
    """导出编排：按语言选项构建单元（原文/译文/双出），按形态写产物。

    命名口径（病例 062 用户裁定）：原文产物恒为原名直出，译文产物恒带
    语言后缀——<书名>.md / <书名>_cn.md、<书名>_md/ / <书名>_cn_md/，
    EPUB 侧同口径（pipeline 内实现）。后缀映射见 LANG_SUFFIX。
    """
    _report = progress or (lambda *a, **kw: None)
    work_dir = Path(work_dir)
    structure = json.loads((work_dir / "structure.json").read_text(encoding="utf-8"))
    _blocks_file = structure.get("popo_blocks_file")
    _popo_blocks = (json.loads((work_dir / _blocks_file).read_text(encoding="utf-8"))
                    if _blocks_file else [])
    _cl, _selected_images_dir, _selected_engine = _select_engine_cache(
        work_dir, structure, _popo_blocks, prefer_engine=engine)
    meta = structure.get("metadata", {})
    author = ", ".join(meta.get("authors", []) or [])
    book_lang = meta.get("language", "zh") or "zh"

    has_trans = (work_dir / "translations.json").is_file()
    langs = (["orig", "trans"] if export_lang == "both" and has_trans
             else ["trans"] if export_lang in ("auto", "trans") and has_trans
             else ["orig"])

    # 命名（062）：原文 = 原书名直出；译文 = 原书名 + 语言后缀。
    # 文件名一律用原文书名（译文展示标题另用 title_zh）
    title_orig = meta.get("title") or work_dir.name
    title_disp = meta.get("title_zh") or title_orig
    suf = LANG_SUFFIX.get(trans_lang, trans_lang)

    produced: dict[str, list] = {}
    for lang in langs:
        is_trans = lang == "trans"
        units = build_units(
            work_dir, use_translations=is_trans,
            zh_override=(trans_lang == "zh") if is_trans else None,
            engine=engine)
        name = _safe_stem(f"{title_orig}_{suf}" if is_trans else title_orig)
        disp = title_disp if is_trans else title_orig
        unit_lang = trans_lang if is_trans else book_lang
        # 与 build_units 同口径选 Stage1 images 目录（FIXLOG 121：按 image 映射
        # 命中率选缓存；_select_engine_cache 同时服务 units 与图片拷贝，避免
        # "units 引用 paddleocr 图名、拷贝却用 mineru 目录" 的错位）
        images_dir = _selected_images_dir
        # 阶段1 popo 图片资产（image 块 block.asset / 表格图片兜底）：
        # 交付产物 images/ 需要这些文件，md/tex 的链接才不悬空。
        assets_dir = work_dir / "assets"
        assets_dir = str(assets_dir) if assets_dir.is_dir() else ""
        if "md" in formats:
            _report(f"导出 Markdown（{lang}）…", None)
            produced.setdefault("md", []).extend(export_markdown(
                units, work_dir, name, disp, images_dir,
                split=md_split, dialect=md_dialect, lang=unit_lang,
                assets_dir=assets_dir))
        if "tex" in formats:
            _report(f"导出 TeX（{lang}）…", None)
            produced.setdefault("tex", []).extend(export_tex(
                units, work_dir, name, disp, images_dir,
                full=tex_full, lang=unit_lang, author=author,
                assets_dir=assets_dir))
    logger.info(f"  导出完成: {{{', '.join(f'{k}: {len(v)}' for k, v in produced.items())}}}")
    return produced
