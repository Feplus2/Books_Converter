# -*- coding: utf-8 -*-
"""test_bca_scan_contd_chain.py —— readability_scan 的 contd_chain 检查。

contd 语义 = "本块续写到哪一块"。写通道（popo_update / popo_insert）除目标存在外，
还拒绝越过未并入链的独立正文；自指、A→B→A 环、跨图版续段等其余语义问题
**不写盘、不猜**，归本只读 check 报候选。渲染／巡检另对同页冒号后的缩进引文
使用同一几何守卫，缺 bbox 不多拦。

判据与渲染层同一套 helper（`_rule_merge_ok` / `_should_merge` / `_dehyphen_join` /
`_MERGE_CHAIN_MAX` / `popo.styles.block_style`），复现的是 Popo 生产的**一遍**块级路径
（`_render_popo_body → _emit_popo_body`）：

1. **全文档**段落状态机：`contd` 目标并入当前段；**中间正文块也可能被
   `_rule_merge_ok`/`_should_merge` 回捞**（未闭合引号、段末延续标点、短续行等信号），
   回捞了就不算断链（qinhan 2333、saint 50 实测同段）；
2. **没有第二遍 `<p>` 合并**：`_merge_broken_paragraphs` 只挂旧引擎，生产
   `_render_popo_body → _emit_popo_body` 不调用它（FIXLOG 018）。旧版巡检按单元复现了
   这一遍，会把真实的两段并成一段，从而漏报 blocked（公共反例
   `contd-asset-boundary/probe-post-pass-public.json`）；Task 9 已移除。元素节点
   （图/表/标题/**风格容器**）仍然把段落流打断；
3. **风格容器**：`style` 白名单块先 `flush_para` 再进容器，contd 的段落拼接根本不执行
   （defend 829→830 实测 `<p class="epigraph-line">` 两条独立行）。

覆盖（正例 + 负例 + 边界 + 只读）：
- dangling（high）：contd 指向不存在块；非整数/非法负值同样无法解析成块。
- blocked（high）：一遍状态机走完后源块与目标块**仍不同段**——风格容器 / image·table·
  title 断链 / 中间正文块另起一段（渲染不回捞）/ 源块或目标块非正文块 / 自指。
  `blockers` 只指**真正断开段落的那一块**：passive 块（page_footnote、已绑图 caption、
  空正文）不参与归因（qinhan 485→489 的真 blocker 是 image 487，不是脚注 486）。
- unsupported（medium）：两块确实同段、源块已句末 且 `_should_merge` 判 False
  （声明与文本证据不符，需人看页图）。
- indented_line_group_entry（medium）：从普通宽度散文锚点进入同页同缩进连续单行组首块；
  仅报告可能的独立诗行或短行组，须核原页，不自动清除续写；组内已有显式 contd 或缺几何证据不报。
- 不报（负例）：contd=-1/缺字段；直连 id；中间只隔 page_footnote（正常版式）；
  中间正文块被规则回捞；中间块本身也是 contd 目标；源块句末但 _should_merge=True。
- 只读：巡检前后 popo_blocks.json 字节不变（sha256）。
- cap/total/truncated、确定性（两次结果相同）、软失败（无 popo）不改契约。
- 冻结真实样本：qinhan（2333 不再报 blocked、485 的 blocker 必须是 image）、
  saint（50 同段不报；2399→2414 / 3184→3185 两条真 dangling）、
  defend-styled（829→830 风格容器报 blocked）。
- 未建模范围有 note 断言：`render_as_image` 表格资产、`merge_cross_page_tables`
  仍未建模（note 必须写清）。
- 图版资产可达性（M-1）：`image` 只有在渲染真能产出 `<img>` 时才算"段内图"——
  direct asset（`stage3_epub._popo_asset_path`：workdir 内真实文件）或旧回退
  （`source_id` 末段整数索引 `content_list` 的 `img_path/image_path` 非空）。
  两者都不成立时不记 `inline_image`，图版只是 `flush_para` 的硬边界。
- 生产路径一致性（`PopoProductionPathTest`）：probe 三块真实英文样本（page 2→1→3）
  先由 `_render_popo_body` 证明源段/目标段是两段，再由公共 `readability_scan` 断言
  contd_chain 报 blocked、paragraph_continuation 报 real_break_suspect；四元返回的
  第四项是节点身份映射，不是第二遍归并结果。

运行：
  .venv/Scripts/python.exe tests/test_bca_scan_contd_chain.py
"""

import base64
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import bca.scan_tools  # noqa: E402,F401  —— import 即通过 @tool 注册
from bca.context import BcaContext  # noqa: E402
from bca.registry import call_tool  # noqa: E402

#: 冻结真实样本（qinhan review-fix 产物；存在才跑，缺失 skip）
QINHAN = (REPO_ROOT / "_regress/agent-runs/bca-review-fix-001/qinhan"
          / "output/qinhan")

#: 圣殿样本（ocr-clean 产物；含 2 条真悬空 contd）
SAINT = REPO_ROOT / "_regress/agent-runs/bca-ocr-clean-001/saint"

#: 带 style 标注的 defend（epigraph 风格容器：829→830 真断链）
DEFEND_STYLED = REPO_ROOT / "_regress/agent-runs/bca-live-005/defend"

_SENT_END_SRC = "经济运行机制赋予了借贷关系以不同性质，这又表现为一个完整句号。"
_SENT_END_TGT = "「这是另一句话，开头就是引号。」"

#: 合法的 4x4 PNG（真实资产文件；`_popo_asset_path` 只认 workdir 内真实文件）
_PNG_4X4 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAQAAAAECAIAAAAmkwkpAAAAE0lEQVR4nGP8"
    "//8/AwwwwVl4OQCWbgMF7ZjH1AAAAABJRU5ErkJggg==")


def write_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2),
                    encoding="utf-8")


def add_real_asset(book, rel="assets/plate.png"):
    """在 workdir 内落一个真实图片文件（正例的 direct asset）。"""
    path = book / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(_PNG_4X4)
    return path


def add_stage1_content_list(book, content_list, engine="mineru"):
    """落 Stage1 content_list（source_id 回退的索引源）。"""
    write_json(book / engine / "derived_content_list.json", content_list)


def popo_pages(blocks):
    """块表覆盖的页码集合（Stage1 夹具按它铺页，保持"清单覆盖全书"的真实形状）。"""
    pages = set()
    for block in blocks or []:
        page = block.get("page") if isinstance(block, dict) else None
        if isinstance(page, int) and not isinstance(page, bool) and page > 0:
            pages.add(page)
    return pages


def stage1_pages(entries, pages):
    """显式夹具条目 + 补齐其余页的占位条目（既有条目的下标不变）。

    真实 Stage1 content_list 覆盖全书页；只给少数条目是为了固定 `source_id` 下标，
    补齐占位条让总页数（= max page_idx+1）与块表一致——否则正文范围会退化成
    第 1 页，把夹具变成"块全在正文外"。
    """
    entries = [dict(entry) for entry in entries]
    covered = {entry.get("page_idx") for entry in entries}
    for page in sorted(pages):
        if page - 1 not in covered:
            entries.append({"page_idx": page - 1, "type": "text",
                            "text": "page {}".format(page)})
    return entries


def sha256_of(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def blk(block_id, page, block_type, content, contd=-1, level=-1, **extra):
    block = {"id": block_id, "page": page, "type": block_type,
             "content": content, "level": level, "contd": contd}
    block.update(extra)
    return block


def make_book(root, popo, name="contd-book", structure=None,
              assets=(), stage1_content_list="derive", stage1_pad=True,
              engine="hybrid", front_matter=(), back_matter=(),
              toc_entries=(), toc_source=None):
    """合成书：structure + popo_blocks + Stage1 content_list + 可选真资产。

    `stage1_content_list`：
      - `"derive"`（默认）→ 按块表页码铺一份占位清单（= 清单覆盖全书，正文范围
        覆盖所有块，沿用既有夹具语义）；
      - `None` → **不落 Stage 1**（真缺失场景：正文范围不可确定）；
      - 列表 → 用给定条目（`source_id` 下标），`stage1_pad` 时其余页补占位条目
        （见 `stage1_pages`）；`stage1_pad=False` 用于"清单只覆盖部分页"的场景。
    """
    book = root / name
    book.mkdir(parents=True, exist_ok=True)
    if structure is None:
        structure = {
            "engine": engine,
            "metadata": {"title": "续写链合成书", "language": "zh"},
            "front_matter": [dict(entry) for entry in front_matter],
            "body": [],
            "back_matter": [dict(entry) for entry in back_matter],
            "noise_ranges": [],
            "toc_entries": [dict(entry) for entry in toc_entries],
        }
        if toc_source is not None:
            structure["toc_source"] = toc_source
    write_json(book / "structure.json", structure)
    if popo is not None:
        write_json(book / "popo_blocks.json", popo)
    for rel in assets:
        add_real_asset(book, rel)
    pages = popo_pages(popo)
    if stage1_content_list == "derive":
        content_list = stage1_pages([], pages)
    elif stage1_content_list is None:
        content_list = None
    else:
        content_list = (stage1_pages(stage1_content_list, pages)
                        if stage1_pad else list(stage1_content_list))
    if content_list is not None:
        add_stage1_content_list(book, content_list)
    return book


def call_scan(ctx, checks=("contd_chain",), **params):
    payload = {"checks": list(checks)}
    payload.update(params)
    return call_tool("readability_scan", payload, ctx)


def scan_blocks(popo, assets=(), stage1_content_list="derive",
                checks=("contd_chain",), stage1_pad=True, engine="hybrid",
                front_matter=(), back_matter=(), toc_entries=(),
                toc_source=None, structure=None, **params):
    """合成块表 → 跑一次巡检，返回 (result, ctx, tmpdir)。"""
    tmp = tempfile.TemporaryDirectory()
    book = make_book(Path(tmp.name), popo, assets=assets,
                     stage1_content_list=stage1_content_list,
                     stage1_pad=stage1_pad, engine=engine, structure=structure,
                     front_matter=front_matter, back_matter=back_matter,
                     toc_entries=toc_entries, toc_source=toc_source)
    ctx = BcaContext(book)
    return call_scan(ctx, checks=checks, **params), ctx, tmp


def kinds_of(result):
    return [candidate["kind"] for candidate in result["candidates"]]


def by_block(result):
    return {candidate["block_id"]: candidate for candidate in result["candidates"]}


class RegistryTest(unittest.TestCase):
    """contd_chain 的注册面（_READABILITY_CHECKS / PARAMS / IMPLS 三处同步）。"""

    def test_registered_as_fifteenth_check(self):
        from bca.scan_tools import (
            _CHECK_IMPLS, _CHECK_PARAMS, _READABILITY_CHECKS)
        self.assertEqual(len(_READABILITY_CHECKS), 16)
        self.assertEqual(_READABILITY_CHECKS[-1], "contd_chain")
        for table in (_CHECK_PARAMS, _CHECK_IMPLS):
            self.assertIn("contd_chain", table)
        self.assertEqual(tuple(_CHECK_PARAMS["contd_chain"]),
                         ("max_candidates",))

    def test_single_check_flat_contract(self):
        result, _ctx, tmp = scan_blocks([
            blk(1, 1, "text", "句子。"),
        ])
        try:
            self.assertTrue(result["ok"], result.get("error"))
            self.assertEqual(result["check"], "contd_chain")
            self.assertEqual(result["checks"], ["contd_chain"])
            for key in ("candidates", "counts", "total", "truncated",
                        "scope", "note"):
                self.assertIn(key, result)
            self.assertIn("contd", result["note"])
        finally:
            tmp.cleanup()

    def test_rejects_unshared_param(self):
        result, _ctx, tmp = scan_blocks([blk(1, 1, "text", "句子。")],
                                        pages=[1])
        try:
            self.assertFalse(result["ok"])
            self.assertIn("不接受参数", result["error"])
        finally:
            tmp.cleanup()


class DanglingTest(unittest.TestCase):
    """dangling（high）：contd 指向不存在块 / 无法解析成块的值。"""

    def test_target_missing_is_dangling(self):
        result, _ctx, tmp = scan_blocks([
            blk(1, 2, "text", "他转过身来，看着窗外的雨", contd=99),
            blk(2, 3, "text", "一直下到天亮。"),
        ])
        try:
            self.assertTrue(result["ok"], result.get("error"))
            self.assertEqual(kinds_of(result), ["dangling"])
            candidate = result["candidates"][0]
            self.assertEqual(candidate["block_id"], 1)
            self.assertEqual(candidate["contd"], 99)
            self.assertEqual(candidate["confidence"], "high")
            self.assertEqual(candidate["page"], 2)
            self.assertIsNone(candidate["next_page"])
            self.assertFalse(candidate["target_found"])
            self.assertIn("99", candidate["why"])
            self.assertEqual(result["counts"], {"dangling": 1})
            self.assertEqual(result["total"], 1)
        finally:
            tmp.cleanup()

    def test_non_int_and_illegal_negative_are_dangling(self):
        result, _ctx, tmp = scan_blocks([
            blk(1, 1, "text", "甲块内容。", contd="7"),
            blk(2, 1, "text", "乙块内容。", contd=-5),
            blk(3, 1, "text", "丙块内容。", contd=True),
        ])
        try:
            self.assertEqual(sorted(c["block_id"] for c in result["candidates"]),
                             [1, 2, 3])
            self.assertEqual(set(kinds_of(result)), {"dangling"})
        finally:
            tmp.cleanup()

    def test_contd_unset_is_not_reported(self):
        result, _ctx, tmp = scan_blocks([
            blk(1, 1, "text", "甲块内容。"),
            blk(2, 2, "text", "乙块内容。", contd=-1),
        ])
        try:
            self.assertEqual(result["total"], 0)
            self.assertEqual(result["candidates"], [])
            self.assertEqual(result["counts"], {})
        finally:
            tmp.cleanup()


class BlockedTest(unittest.TestCase):
    """blocked（high）：声明了续写，但当前渲染在这条链上会断。"""

    def _blocked(self, popo, block_id=1, expect_types=()):
        result, _ctx, tmp = scan_blocks(popo)
        try:
            self.assertTrue(result["ok"], result.get("error"))
            self.assertEqual(kinds_of(result), ["blocked"])
            candidate = result["candidates"][0]
            self.assertEqual(candidate["block_id"], block_id)
            self.assertEqual(candidate["confidence"], "high")
            self.assertTrue(candidate["target_found"])
            self.assertTrue(candidate["why"])
            for block_type in expect_types:
                self.assertIn(block_type, candidate["between_types"])
            if expect_types:
                self.assertTrue(candidate["evidence"]["blockers"])
            return candidate
        finally:
            tmp.cleanup()

    def test_cross_page_note_continuation_is_not_body_break(self):
        result, _ctx, tmp = scan_blocks([
            blk(1, 1, "page_footnote", "1. Psychanalyse et", contd=2),
            blk(2, 2, "text", "transversalité, note continued."),
        ])
        try:
            self.assertTrue(result["ok"], result.get("error"))
            self.assertEqual(kinds_of(result), ["note_continuation"])
            candidate = result["candidates"][0]
            self.assertEqual(candidate["block_id"], 1)
            self.assertEqual(candidate["contd"], 2)
            self.assertEqual(candidate["next_page"], 2)
            self.assertIn("续注", candidate["why"])
        finally:
            tmp.cleanup()

    def test_incomplete_note_does_not_promote_uppercase_body_to_note(self):
        result, _ctx, tmp = scan_blocks([
            blk(1, 1, "page_footnote", "1. Psychanalyse et", contd=2),
            blk(2, 2, "text", "Second, this is a new body paragraph."),
        ])
        try:
            self.assertTrue(result["ok"], result.get("error"))
            self.assertEqual(kinds_of(result), ["blocked"])
            self.assertNotEqual(kinds_of(result), ["note_continuation"])
        finally:
            tmp.cleanup()

    def test_image_between_blocks_chain(self):
        candidate = self._blocked([
            blk(1, 2, "text", "他转过身来，看着窗外的雨", contd=3),
            blk(2, 2, "image", ""),
            blk(3, 3, "text", "一直下到天亮。"),
        ], expect_types=("image",))
        self.assertEqual(candidate["next_page"], 3)
        self.assertEqual(candidate["between_types"], ["image"])

    def test_image_with_real_contd_is_not_blocked(self):
        # 正例必须有**真实**资产：无资产时渲染不产出 <img>，巡检不得再记内联
        # （M-1；旧版本用无资产块表断言 total=0，那是把"巡检没看资产"写成了正确）
        result, _ctx, tmp = scan_blocks([
            blk(1, 2, "text", "他在中央领导集体的小范围内提出了以苏为鉴的思想，他所作", contd=3),
            blk(2, 2, "image", "", asset="assets/plate.png"),
            blk(3, 3, "text", "的《论十大关系》的讲话，集全党智慧之大成，具有长远的指导意义。"),
        ], assets=("assets/plate.png",))
        try:
            self.assertEqual(result["total"], 0, result["candidates"])
        finally:
            tmp.cleanup()

    def test_consecutive_images_with_real_contd_not_blocked_or_unsupported(self):
        result, _ctx, tmp = scan_blocks([
            blk(62, 22, "text", "因此，秦汉史研究的史料基本上不太依靠所谓的珍本、善本、孤本、稿本这一类的文献，除非专门做版本校勘，而且版本目录学和史学根", contd=66),
            blk(63, 23, "image", "", asset="assets/left.png"),
            blk(64, 23, "image", "", asset="assets/right.png"),
            blk(65, 23, "image_caption", "睡虎地秦简", image=63),
            blk(66, 23, "text", "本就是两种学问。秦汉史的新材料主要在于地下的材料。应该说这些年来地下的考古挖掘屡次有很惊人的发现，而且往往是一次发现就相当于以前所有发现的总和。"),
        ], assets=("assets/left.png", "assets/right.png"))
        try:
            self.assertEqual(result["total"], 0, result["candidates"])
        finally:
            tmp.cleanup()

    def test_consecutive_images_layout_normal_in_paragraph_scan(self):
        result, _ctx, tmp = scan_blocks([
            blk(62, 22, "text", "因此，秦汉史研究的史料基本上不太依靠所谓的珍本、善本、孤本、稿本这一类的文献，除非专门做版本校勘，而且版本目录学和史学根", contd=66),
            blk(63, 23, "image", "", asset="assets/left.png"),
            blk(64, 23, "image", "", asset="assets/right.png"),
            blk(65, 23, "image_caption", "睡虎地秦简", image=63),
            blk(66, 23, "text", "本就是两种学问。秦汉史的新材料主要在于地下的材料。应该说这些年来地下的考古挖掘屡次有很惊人的发现，而且往往是一次发现就相当于以前所有发现的总和。"),
        ], assets=("assets/left.png", "assets/right.png"),
            checks=("paragraph_continuation",))
        try:
            self.assertEqual(result["candidates"], [])
            self.assertEqual(result["counts"]["paragraph_continuation_real_break_suspect"], 0)
            self.assertGreaterEqual(result["counts"]["paragraph_continuation_layout_normal"], 1)
        finally:
            tmp.cleanup()

    def test_complete_sentence_with_image_is_still_blocked(self):
        self._blocked([
            blk(1, 2, "text", "这个句子已经完整。", contd=3),
            blk(2, 2, "image", ""),
            blk(3, 3, "text", "这里是另一个独立段落，不应与前面的完整句子直接拼接。"),
        ], expect_types=("image",))

    def test_table_between_blocks_chain(self):
        self._blocked([
            blk(1, 2, "text", "他转过身来，看着窗外的雨", contd=3),
            blk(2, 2, "table", "<table><tr><td>甲</td><td>乙</td></tr></table>"),
            blk(3, 3, "text", "一直下到天亮。"),
        ], expect_types=("table",))

    def test_title_between_blocks_chain(self):
        self._blocked([
            blk(1, 2, "text", "他转过身来，看着窗外的雨", contd=3),
            blk(2, 2, "title", "第二节 雨夜", level=2),
            blk(3, 3, "text", "一直下到天亮。"),
        ], expect_types=("title",))

    def test_bare_text_between_steals_open_para(self):
        """中间裸 text 块另起一段（渲染不会回捞）→ 目标接错伙伴。"""
        candidate = self._blocked([
            blk(1, 2, "text",
                "他转过身来看着窗外的雨，很久都没有再说一句话，也没有动。", contd=3),
            blk(2, 2, "text",
                "这个中间段落本身也是一段完整的话，长度显然超过三十个字符的阈值。"),
            blk(3, 3, "text", "一直下到天亮，他仍旧站在原地没有动。"),
        ], expect_types=("text",))
        self.assertIn("另起一段", candidate["why"])

    def test_intermediate_text_recovered_by_rule_merge_is_not_blocked(self):
        """中间 text 被 `_rule_merge_ok` 回捞进源段 → 链不断（qinhan 2333 形态）。"""
        result, _ctx, tmp = scan_blocks([
            blk(1, 485, "text",
                "而魏晋以降各代的公私借贷利率则大大高于此数，这又表现为——", contd=3),
            blk(2, 486, "text", "（3）信贷资本向经营资本转化的趋势。"),
            blk(3, 486, "text",
                "封建经济中的高利贷与近代金融资本在经济职能上的根本区别在于利率水平。"),
        ])
        try:
            self.assertEqual(result["total"], 0, result["candidates"])
        finally:
            tmp.cleanup()

    def test_styled_source_is_blocked(self):
        """源块走风格容器 → contd 的段落拼接根本不会执行（defend 829 形态）。"""
        candidate = self._blocked([
            blk(1, 238, "text",
                "The political reworking of the idea of the nation during the",
                contd=2, style="epigraph", style_group="ch-10-ten"),
            blk(2, 238, "text", "Revolution: Sieyès. - Theoretical implications.",
                style="epigraph", style_group="ch-10-ten"),
        ])
        self.assertIn("风格容器", candidate["why"])
        self.assertIn("epigraph", candidate["why"])

    def test_styled_intermediate_is_blocked(self):
        """中间块走风格容器 → flush 源段且不成为 open_para。"""
        candidate = self._blocked([
            blk(1, 238, "text", "他转过身来，看着窗外的雨", contd=3),
            blk(2, 238, "text", "章首提要第一行，独立成框。",
                style="epigraph", style_group="g1"),
            blk(3, 239, "text", "一直下到天亮。"),
        ], expect_types=("text",))
        self.assertIn("风格容器", candidate["why"])

    def test_passive_footnote_not_blamed_as_blocker(self):
        """page_footnote 属正常版式，不能当 blocker（qinhan 485→489 形态）。

        中间顺序是 页脚注 → 页脚注 → image：真正 flush 段落的是 image，
        `blockers`/`why` 必须指 image 而不是脚注。
        """
        candidate = self._blocked([
            blk(1, 485, "text", "而魏晋以降各代的公私借贷利率则大大高于此数。", contd=5),
            blk(2, 485, "page_footnote", "⑪《汉书·王莽传》。"),
            blk(3, 485, "page_footnote", "② 彭信威：《中国货币史》。"),
            blk(4, 486, "image", ""),
            blk(5, 486, "text", "礼其来已久，未封诸侯时已逾公制。"),
        ], expect_types=("page_footnote", "image"))
        blockers = candidate["evidence"]["blockers"]
        self.assertEqual(len(blockers), 1)
        self.assertEqual(blockers[0]["type"], "image")
        self.assertEqual(blockers[0]["id"], 4)
        self.assertNotIn("page_footnote", candidate["why"])
        self.assertNotIn("脚注", candidate["why"])
        self.assertIn("image", candidate["why"])

    def test_self_reference_is_blocked(self):
        candidate = self._blocked([
            blk(1, 2, "text", "他转过身来，看着窗外的雨", contd=1),
        ])
        self.assertIn("自身", candidate["why"])

    def test_backward_reference_is_blocked(self):
        candidate = self._blocked([
            blk(1, 2, "text", "他转过身来，看着窗外的雨"),
            blk(2, 3, "text", "一直下到天亮。", contd=1),
        ], block_id=2)
        self.assertIn("上游", candidate["why"])


class PopoProductionPathTest(unittest.TestCase):
    """Popo 巡检复现的必须是 `_render_popo_body` 的真实块级路径：**没有**第二遍 `<p>` 合并。

    第二遍合并（`_merge_broken_paragraphs`）只挂旧引擎，生产
    `_render_popo_body → _emit_popo_body` 不经过它（FIXLOG 018）。公共反例
    `contd-asset-boundary/probe-post-pass-public.json`：真实 HTML 是
    「源段 / 中间段+声明目标」两段，旧的第二遍模型却把三块全归 p:1，
    于是 contd_chain 漏报 blocked、paragraph_continuation 把 real_break_suspect
    降级成 review（两个检查共用同一 owner）。样本本身带阅读序回退（page 2 → 1 → 3）。
    """

    #: probe 的三块真实英文样本（page 2 → 1 → 3）
    PROBE = [
        blk(1, 2, "text",
            "This is a long English sentence that keeps going ", contd=3),
        blk(2, 1, "text",
            "with a lowercase continuation that should not be stitched backwards."),
        blk(3, 3, "text", "and the actual declared target."),
    ]

    def _rendered_html(self):
        from stage3_epub import _render_popo_body
        units = _render_popo_body(self.PROBE, [], 1, 3, False, "probe")
        return "\n".join(part for unit in units for part in unit["parts"])

    def test_render_keeps_source_and_declared_target_apart(self):
        """预言机：真实渲染是两段，源句没有接到中间块/声明目标上。"""
        html = self._rendered_html()
        self.assertEqual(html.splitlines(), [
            "<p>This is a long English sentence that keeps going</p>",
            "<p>with a lowercase continuation that should not be stitched backwards."
            "and the actual declared target.</p>",
        ])
        self.assertNotIn("keeps going with a lowercase", html)

    def test_contd_chain_reports_blocked_on_real_two_paragraph_render(self):
        result, _ctx, tmp = scan_blocks(self.PROBE)
        try:
            self.assertTrue(result["ok"], result.get("error"))
            flagged = by_block(result)
            self.assertEqual(sorted(flagged), [1], result["candidates"])
            candidate = flagged[1]
            self.assertEqual(candidate["kind"], "blocked")
            self.assertEqual(candidate["confidence"], "high")
            self.assertIn("另起一段", candidate["why"])
            self.assertNotIn("第二遍", candidate["why"])
        finally:
            tmp.cleanup()

    def test_paragraph_continuation_recovers_real_break_suspect(self):
        result, _ctx, tmp = scan_blocks(
            self.PROBE, checks=("paragraph_continuation",))
        try:
            self.assertTrue(result["ok"], result.get("error"))
            flagged = by_block(result)
            self.assertEqual(sorted(flagged), [1], result["candidates"])
            candidate = flagged[1]
            self.assertEqual(candidate["marker"], "declared_contd")
            self.assertEqual(candidate["classification"], "real_break_suspect")
            self.assertNotEqual(candidate["render_owner_source"],
                                candidate["render_owner_declared_target"])
            self.assertEqual(
                result["counts"]["paragraph_continuation_real_break_suspect"], 1)
            self.assertEqual(result["counts"]["paragraph_continuation_review"], 0)
            self.assertNotIn("post_pass", result["scope"]["render_model"])
        finally:
            tmp.cleanup()

    def test_render_groups_fourth_item_is_first_pass_identity(self):
        """四元返回的第四项：第一遍节点身份映射（兼容形状，不是第二遍归并结果）。"""
        from bca.scan_tools import (_contd_render_groups, _contd_render_helpers,
                                    _contd_unit_levels)
        helpers = _contd_render_helpers()
        levels = _contd_unit_levels(self.PROBE, helpers, [])
        owner, transitions, nodes, groups = _contd_render_groups(
            self.PROBE, helpers, levels)
        self.assertEqual(owner, {1: "p:1", 2: "p:2", 3: "p:2"})
        self.assertEqual(transitions, {1: "start", 2: "start", 3: "contd_join"})
        self.assertEqual(groups, {token: token for token in nodes})


class StaleQuoteRenderModelTest(unittest.TestCase):
    def test_latest_balanced_complete_block_starts_new_paragraph(self):
        blocks = [
            blk(930, 274, "text", "Take the example of sexuality (the famous controls represent this aspect of disciplinary control of sexuality. But because it also has procreative effects, sexuality exists at the point", contd=931),
            blk(931, 275, "text", "where body and population meet. And so it is a matter for discipline, but also a matter for regularization."),
            blk(932, 275, "text", "It is, I think, the privileged position it occupies between organism and population. Medicine therefore has both disciplinary and regulatory effects."),
            blk(933, 275, "text", "In more general terms still, we can say that there is one element that will circulate between the disciplinary and the regulatory. The element", contd=934),
            blk(934, 276, "text", "that circulates between the two is the norm. It covers the whole surface that lies between body and population."),
            blk(935, 276, "text", "We are, then, in a power that has taken control of both the body and life."),
        ]
        from bca.scan_tools import (_contd_render_groups, _contd_render_helpers,
                                    _contd_unit_levels)
        helpers = _contd_render_helpers()
        owner, transitions, _nodes, _groups = _contd_render_groups(
            blocks, helpers, _contd_unit_levels(blocks, helpers, []))
        self.assertEqual(owner, {
            930: "p:930", 931: "p:930", 932: "p:932",
            933: "p:933", 934: "p:933", 935: "p:935",
        })
        self.assertEqual(transitions[930], "start")
        self.assertEqual(transitions[931], "contd_join")
        self.assertEqual(transitions[932], "start")
        self.assertEqual(transitions[933], "start")
        self.assertEqual(transitions[934], "contd_join")
        self.assertEqual(transitions[935], "start")


#: 正文范围夹具：front=1，body=2..5，back=6..7（`_body_range` 直接可算）
RANGE_FRONT = ({"kind": "title_page", "page_start": 1, "page_end": 1},)
RANGE_BACK = ({"kind": "afterword", "page_start": 6, "page_end": 7},)


def scan_ranged(popo, checks=("contd_chain",), **kwargs):
    """带 front/back matter 的合成书（正文 2..5），跑一次巡检。"""
    return scan_blocks(popo, checks=checks, front_matter=RANGE_FRONT,
                       back_matter=RANGE_BACK, **kwargs)


def stage1_total_pages(ctx):
    content_list = ctx.discover_stage1()["content_list"]
    return max(item.get("page_idx", 0) + 1 for item in content_list)


class BodyRangeScopeTest(unittest.TestCase):
    """Task 8：段落归属只覆盖真实 body 渲染范围（`_render_popo_body` 第一刀）。

    `_render_popo_body` 第一步就是 `body_start <= page <= body_end` 切片，之后的
    contd_targets、标题层级回退与 img_lookup 只看切片内的块。巡检必须同口径：
    body 外的目标不能被当成"同段"或 `layout_normal`；范围不可确定时不得退化成
    "全书都是正文"。每条判据都与真实 `_render_popo_body` 的输出对照。
    """

    #: 正文最后一段 + 后记续文（目标在 back matter）
    BACK_TARGET = [
        blk(10, 5, "text", "正文最后一段还没说完，", contd=60),
        blk(60, 6, "text", "后记里的续文。"),
        blk(70, 7, "text", "版权页附记。"),
    ]

    def _scope(self, ctx):
        from bca.scan_tools import _contd_body_scope, _contd_render_helpers
        return _contd_body_scope(ctx, _contd_render_helpers())

    def _render(self, popo, start, end):
        from stage3_epub import _render_popo_body
        units = _render_popo_body(popo, [], start, end, False, "range")
        return "\n".join(part for unit in units for part in unit["parts"])

    def test_scope_range_matches_stage3_body_range(self):
        """`scope.body_start/body_end` = stage3 `_body_range(structure, total_pages)`。"""
        from stage3_epub import _body_range as stage3_body_range
        _result, ctx, tmp = scan_ranged(self.BACK_TARGET)
        try:
            scope = self._scope(ctx)
            self.assertTrue(scope["available"], scope)
            self.assertEqual(scope["model"], "contd_body_scope_v1")
            total = stage1_total_pages(ctx)
            self.assertEqual(scope["total_pages"], total)
            self.assertEqual((scope["body_start"], scope["body_end"]),
                             stage3_body_range(ctx.structure, total))
            self.assertEqual((scope["body_start"], scope["body_end"]), (2, 5))
            self.assertEqual(sorted(block["id"] for block in scope["blocks"]),
                             [10], scope["blocks"])
        finally:
            tmp.cleanup()

    def test_target_outside_body_is_blocked_not_dangling(self):
        """目标真实存在但在 back matter：blocked + 说明实际 body 范围，不报 dangling。"""
        result, _ctx, tmp = scan_ranged(self.BACK_TARGET)
        try:
            self.assertTrue(result["ok"], result.get("error"))
            self.assertEqual(len(result["candidates"]), 1, result["candidates"])
            candidate = result["candidates"][0]
            self.assertEqual(candidate["block_id"], 10)
            self.assertEqual(candidate["kind"], "blocked")
            self.assertEqual(candidate["confidence"], "high")
            self.assertTrue(candidate["target_found"])
            self.assertIn("正文渲染范围", candidate["why"])
            self.assertIn("第 2–5 页", candidate["why"])
            self.assertNotIn("悬空", candidate["why"])
            self.assertEqual(result["scope"]["render_model"],
                             "contd_body_scope_v1")
            self.assertEqual(result["scope"]["body_start"], 2)
            self.assertEqual(result["scope"]["body_end"], 5)
        finally:
            tmp.cleanup()

    def test_render_oracle_never_stitches_beyond_body(self):
        """真实渲染：body 切片里的段落不含后记续文（不能只信内部 owner）。"""
        popo = self.BACK_TARGET
        html = self._render(popo, 2, 5)
        self.assertIn("正文最后一段还没说完", html)
        self.assertNotIn("后记里的续文", html)
        whole = self._render(popo, 1, 7)
        self.assertIn("后记里的续文", whole)  # 同一份块表在全书范围里是渲染的

    def test_source_outside_body_is_not_judged(self):
        """源块在 front matter：body 渲染不含它，不虚构 front matter 的 contd 语义。"""
        popo = [
            blk(1, 1, "text", "版权页说明文字，", contd=20),
            blk(20, 2, "text", "正文第一段。"),
            blk(70, 7, "text", "版权页附记。"),
        ]
        result, ctx, tmp = scan_ranged(popo)
        try:
            self.assertTrue(result["ok"], result.get("error"))
            self.assertEqual(result["total"], 0, result["candidates"])
            self.assertEqual(result["scope"]["declarations_outside_body"], 1)
            self.assertEqual(result["scope"]["blocks_in_body"], 1)
            from bca.scan_tools import _continuation_render_state
            state = _continuation_render_state(ctx.popo_blocks, ctx)
            self.assertTrue(state["available"], state)
            self.assertNotIn(1, state["owners"])
            self.assertEqual(state["body_start"], 2)
            self.assertEqual(state["body_end"], 5)
        finally:
            tmp.cleanup()

    def test_front_to_back_cross_region_is_neither_judged_nor_rendered(self):
        popo = [
            blk(1, 1, "text", "扉页题记跨页，", contd=60),
            blk(10, 3, "text", "正文段落。"),
            blk(60, 6, "text", "后记续文。"),
            blk(70, 7, "text", "版权页附记。"),
        ]
        result, _ctx, tmp = scan_ranged(popo)
        try:
            self.assertEqual(result["total"], 0, result["candidates"])
            html = self._render(popo, 2, 5)
            self.assertNotIn("扉页题记", html)
            self.assertNotIn("后记续文", html)
        finally:
            tmp.cleanup()

    def test_title_level_fallback_uses_body_titles_only(self):
        """无目录：标题层级回退只看 body 切片，不用 front matter 的 H1 代替。"""
        from bca.scan_tools import _contd_render_helpers, _contd_unit_levels
        popo = [
            blk(1, 1, "title", "书名", level=1),
            blk(10, 2, "title", "第一章", level=2),
            blk(11, 2, "text", "正文。"),
            blk(70, 7, "text", "版权页附记。"),
        ]
        _result, ctx, tmp = scan_ranged(popo)
        try:
            helpers = _contd_render_helpers()
            scope = self._scope(ctx)
            self.assertEqual(scope["toc_entries"], [])
            self.assertEqual(
                _contd_unit_levels(scope["blocks"], helpers, []), (None, 2))
            ordered = [block for block in ctx.popo_blocks
                       if isinstance(block, dict)]
            self.assertEqual(_contd_unit_levels(ordered, helpers, []), (None, 1))
        finally:
            tmp.cleanup()

    def test_stage1_missing_marks_scope_unavailable(self):
        """真缺 Stage 1：owner 为空、range 不可推断；contd_chain 只报可确定的 dangling。"""
        popo = [
            blk(10, 5, "text", "正文最后一段还没说完，", contd=60),
            blk(60, 6, "text", "后记里的续文。"),
            blk(80, 7, "text", "真悬空声明。", contd=999),
        ]
        result, ctx, tmp = scan_ranged(popo, stage1_content_list=None)
        try:
            self.assertTrue(result["ok"], result.get("error"))
            scope = self._scope(ctx)
            self.assertFalse(scope["available"])
            self.assertEqual(scope["model"], "unavailable:stage1_missing")
            self.assertEqual(scope["blocks"], [])
            self.assertIsNone(scope["body_start"])
            self.assertIsNone(scope["body_end"])
            self.assertTrue(any("Stage 1" in note for note in scope["notes"]),
                            scope["notes"])
            self.assertEqual(kinds_of(result), ["dangling"], result["candidates"])
            self.assertEqual(result["candidates"][0]["block_id"], 80)
            self.assertEqual(result["scope"]["render_model"],
                             "unavailable:stage1_missing")
            self.assertIsNone(result["scope"]["body_start"])
        finally:
            tmp.cleanup()

    def test_stage1_missing_paragraph_never_claims_same_paragraph(self):
        popo = [
            blk(10, 5, "text", "正文最后一段还没说完，", contd=60),
            blk(60, 6, "text", "后记里的续文。"),
        ]
        result, ctx, tmp = scan_ranged(
            popo, checks=("paragraph_continuation",), stage1_content_list=None)
        try:
            self.assertTrue(result["ok"], result.get("error"))
            self.assertTrue(
                str(result["scope"]["render_model"]).startswith("unavailable"),
                result["scope"])
            for candidate in result["candidates"]:
                self.assertNotEqual(candidate["classification"], "layout_normal")
                self.assertIsNone(candidate["render_owner_source"])
            self.assertEqual(
                result["counts"]["paragraph_continuation_layout_normal"], 0)
        finally:
            tmp.cleanup()

    def test_empty_content_list_is_not_missing(self):
        """Stage 1 文件在但清单为空：按真实 `_body_range` 处理，不当缺失也不铺全书。"""
        popo = [
            blk(10, 1, "text", "首页文字。"),
            blk(11, 5, "text", "正文文字。"),
        ]
        result, ctx, tmp = scan_ranged(popo, stage1_content_list=[],
                                       stage1_pad=False)
        try:
            scope = self._scope(ctx)
            self.assertTrue(scope["available"], scope)
            self.assertEqual(scope["total_pages"], 0)
            # `_body_range(structure, 0)` = (2, max(0,2)) —— front matter 之后就是终点
            self.assertEqual((scope["body_start"], scope["body_end"]),
                             (2, 2))
            self.assertEqual(scope["blocks"], [])
            self.assertTrue(any("空" in note for note in scope["notes"]),
                            scope["notes"])
            self.assertEqual(result["scope"]["blocks_in_body"], 0)
        finally:
            tmp.cleanup()

    def test_illegal_page_idx_is_unavailable(self):
        popo = [blk(10, 2, "text", "正文文字。")]
        result, ctx, tmp = scan_ranged(
            popo, stage1_content_list=[{"page_idx": "x"}], stage1_pad=False)
        try:
            scope = self._scope(ctx)
            self.assertFalse(scope["available"])
            self.assertEqual(scope["model"], "unavailable:stage1_invalid_pages")
            self.assertEqual(scope["blocks"], [])
            self.assertEqual(result["scope"]["render_model"],
                             "unavailable:stage1_invalid_pages")
        finally:
            tmp.cleanup()

    def test_non_popo_engine_is_unavailable(self):
        """旧引擎不套 Popo body 模型（`_render_popo_body` 根本不参与渲染）。"""
        popo = [blk(10, 5, "text", "正文最后一段还没说完，", contd=60),
                blk(60, 6, "text", "后记里的续文。")]
        result, ctx, tmp = scan_ranged(popo, engine="mineru")
        try:
            scope = self._scope(ctx)
            self.assertFalse(scope["available"])
            self.assertEqual(scope["model"], "unavailable:engine_not_popo")
            self.assertEqual(scope["blocks"], [])
            self.assertEqual(result["total"], 0, result["candidates"])
        finally:
            tmp.cleanup()

    def test_engine_list_matches_stage3_gate_exactly(self):
        """引擎名单必须等于 stage3 的渲染闸门（不借"以后统一命名"扩权）。

        `stage3_epub.generate_epub` 的闸门字面就是这三个值；多一个值就等于宣称
        `_render_popo_body` 会渲染一本它其实不渲染的书。
        """
        from bca.scan_tools import _CONTD_POPO_ENGINES
        source = (REPO_ROOT / "stage3_epub.py").read_text(encoding="utf-8")
        gate_lines = [
            line for line in source.splitlines()
            if 'structure.get("engine") in (' in line]
        self.assertEqual(len(gate_lines), 2, gate_lines)
        gates = set()
        for line in gate_lines:
            body = line.split("in (", 1)[1].split(")", 1)[0]
            gates.update(token.strip().strip('"\'') for token in body.split(","))
        self.assertEqual(set(_CONTD_POPO_ENGINES), gates)
        self.assertEqual(tuple(_CONTD_POPO_ENGINES),
                         ("popo", "hybrid", "vlm-hybrid"))

    def test_bare_vlm_engine_is_not_a_popo_engine(self):
        """`engine="vlm"` 是 Stage 1 目录名，不是 Popo 渲染证据：不套 Popo 模型。"""
        popo = [blk(10, 5, "text", "正文最后一段还没说完，", contd=60),
                blk(60, 6, "text", "后记里的续文。"),
                blk(80, 7, "text", "真悬空声明。", contd=999)]
        result, ctx, tmp = scan_ranged(popo, engine="vlm")
        try:
            scope = self._scope(ctx)
            self.assertFalse(scope["available"], scope)
            self.assertEqual(scope["model"], "unavailable:engine_not_popo")
            self.assertEqual(scope["blocks"], [])
            self.assertIsNone(scope["body_start"])
            self.assertTrue(any("engine" in note or "引擎" in note
                                for note in scope["notes"]), scope["notes"])
            # 公共入口：只留可确定的 dangling，不给 body 内同段结论
            self.assertEqual(kinds_of(result), ["dangling"], result["candidates"])
            self.assertEqual(result["scope"]["render_model"],
                             "unavailable:engine_not_popo")
            self.assertEqual(result["scope"]["blocks_in_body"], 0)
        finally:
            tmp.cleanup()

    def test_missing_engine_field_is_unavailable(self):
        """缺 `engine` 字段：stage3 成员测试为 False（走旧引擎），巡检不得默认 Popo。"""
        popo = [blk(10, 5, "text", "正文最后一段还没说完，", contd=60),
                blk(60, 6, "text", "后记里的续文。")]
        structure = {
            "metadata": {"title": "无引擎字段", "language": "zh"},
            "front_matter": list(RANGE_FRONT),
            "body": [],
            "back_matter": list(RANGE_BACK),
            "noise_ranges": [],
            "toc_entries": [],
        }
        result, ctx, tmp = scan_ranged(popo, structure=structure)
        try:
            scope = self._scope(ctx)
            self.assertFalse(scope["available"], scope)
            self.assertEqual(scope["model"], "unavailable:engine_not_popo")
            self.assertEqual(scope["blocks"], [])
            self.assertEqual(result["total"], 0, result["candidates"])
            self.assertEqual(result["scope"]["render_model"],
                             "unavailable:engine_not_popo")
            paragraph = call_scan(ctx, checks=("paragraph_continuation",))
            self.assertEqual(
                paragraph["counts"]["paragraph_continuation_layout_normal"], 0)
            for candidate in paragraph["candidates"]:
                self.assertIsNone(candidate["render_owner_source"])
                self.assertNotEqual(candidate["classification"],
                                    "layout_normal")
        finally:
            tmp.cleanup()

    def test_engine_blank_or_non_string_is_unavailable(self):
        """空串/空白/非字符串引擎同样不可用（成员式判断，没有第二套口径）。"""
        popo = [blk(10, 5, "text", "正文最后一段还没说完，", contd=60),
                blk(60, 6, "text", "后记里的续文。")]
        for engine in ("", "   ", None, 7, ["hybrid"]):
            with self.subTest(engine=engine):
                structure = {
                    "engine": engine,
                    "metadata": {"title": "引擎取值", "language": "zh"},
                    "front_matter": list(RANGE_FRONT),
                    "body": [],
                    "back_matter": list(RANGE_BACK),
                    "noise_ranges": [],
                    "toc_entries": [],
                }
                result, ctx, tmp = scan_ranged(popo, structure=structure)
                try:
                    scope = self._scope(ctx)
                    self.assertFalse(scope["available"], (engine, scope))
                    self.assertEqual(scope["model"],
                                     "unavailable:engine_not_popo")
                    self.assertEqual(result["total"], 0, result["candidates"])
                finally:
                    tmp.cleanup()

    def test_vlm_hybrid_engine_keeps_the_popo_model(self):
        """`vlm-hybrid` 是 stage2_vlm 的真实取值：合法路径保留。"""
        popo = [blk(10, 5, "text", "正文最后一段还没说完，", contd=60),
                blk(60, 6, "text", "后记里的续文。")]
        result, ctx, tmp = scan_ranged(popo, engine="vlm-hybrid")
        try:
            scope = self._scope(ctx)
            self.assertTrue(scope["available"], scope)
            self.assertEqual(scope["model"], "contd_body_scope_v1")
            self.assertEqual((scope["body_start"], scope["body_end"]), (2, 5))
            self.assertEqual(result["scope"]["render_model"],
                             "contd_body_scope_v1")
            self.assertEqual(kinds_of(result), ["blocked"], result["candidates"])
        finally:
            tmp.cleanup()

    def test_stage1_missing_with_image_never_claims_same_paragraph(self):
        """整本缺 Stage 1 + contd→image：scan 级不崩、不给 owner、不判同段。

        `test_missing_content_list_does_not_crash` 只直测 `_contd_image_renderable`；
        这里补公共入口的集成反例（资产/清单两侧都取不到）。
        """
        popo = [
            blk(10, 5, "text", AssetReachabilityTest.SRC, contd=12),
            blk(11, 5, "image", "", source_id="blk:0"),
            blk(12, 6, "text", AssetReachabilityTest.TGT),
        ]
        chain, ctx, tmp = scan_ranged(popo, stage1_content_list=None)
        try:
            self.assertTrue(chain["ok"], chain.get("error"))
            self.assertEqual(chain["candidates"], [])
            self.assertEqual(chain["scope"]["render_model"],
                             "unavailable:stage1_missing")
            self.assertEqual(chain["scope"]["blocks_in_body"], 0)
        finally:
            tmp.cleanup()
        paragraph, ctx, tmp = scan_ranged(
            popo, checks=("paragraph_continuation",),
            stage1_content_list=None)
        try:
            self.assertTrue(paragraph["ok"], paragraph.get("error"))
            self.assertTrue(
                str(paragraph["scope"]["render_model"]).startswith("unavailable"),
                paragraph["scope"])
            self.assertEqual(
                paragraph["counts"]["paragraph_continuation_layout_normal"], 0)
            for candidate in paragraph["candidates"]:
                self.assertIsNone(candidate["render_owner_source"])
                self.assertIsNone(candidate["render_owner_declared_target"])
                self.assertNotEqual(candidate["classification"],
                                    "layout_normal")
        finally:
            tmp.cleanup()

    def test_paragraph_target_outside_body_is_review_not_layout_normal(self):
        """相邻块但目标在 back matter：无 body owner → 保守 review（不自动重连）。"""
        result, _ctx, tmp = scan_ranged(
            self.BACK_TARGET, checks=("paragraph_continuation",))
        try:
            self.assertTrue(result["ok"], result.get("error"))
            hits = [candidate for candidate in result["candidates"]
                    if candidate["block_id"] == 10]
            self.assertEqual(len(hits), 1, result["candidates"])
            candidate = hits[0]
            self.assertEqual(candidate["classification"], "review")
            self.assertIsNone(candidate["render_owner_declared_target"])
            self.assertFalse(candidate["render_target_in_body"])
            self.assertEqual(
                result["counts"]["paragraph_continuation_layout_normal"], 0)
        finally:
            tmp.cleanup()

    def test_direct_contd_inside_body_still_joins(self):
        """正文内合法 direct contd 不受范围守卫影响（正例）。"""
        popo = [
            blk(10, 3, "text", "他转过身来，看着窗外的雨", contd=11),
            blk(11, 3, "text", "一直下到天亮。"),
            blk(70, 7, "text", "版权页附记。"),
        ]
        result, _ctx, tmp = scan_ranged(popo)
        try:
            self.assertEqual(result["total"], 0, result["candidates"])
            self.assertEqual(result["scope"]["blocks_in_body"], 2)
            self.assertIn("看着窗外的雨一直下到天亮", self._render(popo, 2, 5))
        finally:
            tmp.cleanup()

    def test_rule_join_inside_body_is_still_layout_normal(self):
        """跨页 rule_join（段末逗号）仍是正常版式，不被范围守卫改成 review。"""
        popo = [
            blk(10, 3, "text", "窗外的雨一直没停，他站在那儿听着，"),
            blk(11, 4, "text", "屋里只剩下钟摆的声音。"),
            blk(70, 7, "text", "版权页附记。"),
        ]
        result, _ctx, tmp = scan_ranged(popo,
                                        checks=("paragraph_continuation",))
        try:
            self.assertEqual(result["total"], 0, result["candidates"])
            self.assertGreaterEqual(
                result["counts"]["paragraph_continuation_layout_normal"], 1)
        finally:
            tmp.cleanup()

    def test_asset_guard_still_applies_inside_body(self):
        """资产守卫与范围守卫可叠加：图版有资产→同段；无资产→阻断（正反例）。"""
        popo = [
            blk(10, 3, "text", AssetReachabilityTest.SRC, contd=12),
            blk(11, 3, "image", "", asset="assets/plate.png"),
            blk(12, 4, "text", AssetReachabilityTest.TGT),
            blk(70, 7, "text", "版权页附记。"),
        ]
        clean, _c1, t1 = scan_ranged(popo, assets=("assets/plate.png",))
        try:
            self.assertEqual(clean["total"], 0, clean["candidates"])
        finally:
            t1.cleanup()
        blocked, _c2, t2 = scan_ranged(popo)
        try:
            self.assertEqual(kinds_of(blocked), ["blocked"], blocked["candidates"])
            self.assertEqual(
                blocked["candidates"][0]["evidence"]["blockers"][0]["type"],
                "image")
        finally:
            t2.cleanup()

    def test_note_documents_body_scope(self):
        result, _ctx, tmp = scan_ranged(self.BACK_TARGET)
        try:
            self.assertIn("正文渲染范围", result["note"])
        finally:
            tmp.cleanup()
        paragraph, _ctx2, tmp2 = scan_ranged(
            self.BACK_TARGET, checks=("paragraph_continuation",))
        try:
            self.assertIn("正文渲染范围", paragraph["note"])
        finally:
            tmp2.cleanup()

    def test_unknown_target_page_why_does_not_claim_a_page(self):
        """目标块缺页码：措辞不能说"在…外"（没有页码证据），但仍要说明不在切片内。"""
        popo = [
            blk(10, 5, "text", "正文最后一段还没说完，", contd=60),
            {"id": 60, "type": "text", "content": "后记里的续文。", "contd": -1,
             "level": -1},
            blk(70, 7, "text", "版权页附记。"),
        ]
        result, _ctx, tmp = scan_ranged(popo)
        try:
            self.assertTrue(result["ok"], result.get("error"))
            self.assertEqual(kinds_of(result), ["blocked"], result["candidates"])
            why = result["candidates"][0]["why"]
            self.assertIn("页码未知", why)
            self.assertIn("不在正文切片内", why)
            self.assertNotIn("渲染范围（第", why)
            self.assertTrue(result["candidates"][0]["target_found"])
        finally:
            tmp.cleanup()


class AssetReachabilityTest(unittest.TestCase):
    """M-1：图版只有渲染真能产出 `<img>` 时才算"段内图"（与 `image_html` 同口径）。

    资产来源同 `stage3_epub._render_popo_body` 的 image 分支：
    1. direct asset：`_popo_asset_path` 只认 workdir 内**真实文件**（绝对路径/`..`/
       不存在的文件一律拒绝）；
    2. 旧回退：`source_id` 末段整数索引 `content_list` 的 `img_path`/`image_path`
       非空即成立（渲染只取文件名，不要求该文件在盘上）；
    3. 直接 asset 无效时仍允许回退，反之亦然；
    4. 两条都不成立 → `image_html` 为空 → `flush_para` 收束源段，图版不内联。
    """

    SRC = "他在中央领导集体的小范围内提出了以苏为鉴的思想，他所作"
    TGT = "的《论十大关系》的讲话，集全党智慧之大成，具有长远的指导意义。"
    CONTENT_LIST = [{"img_path": "images/plate.png"}]

    def _scan(self, image_extra, **kwargs):
        result, _ctx, tmp = scan_blocks([
            blk(1, 2, "text", self.SRC, contd=3),
            blk(2, 2, "image", "", **image_extra),
            blk(3, 3, "text", self.TGT),
        ], **kwargs)
        return result, tmp

    def _blocked(self, result):
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(kinds_of(result), ["blocked"], result["candidates"])
        candidate = result["candidates"][0]
        self.assertEqual(candidate["between_types"], ["image"])
        blocker = candidate["evidence"]["blockers"][0]
        self.assertEqual(blocker["type"], "image")
        self.assertIn("资产", blocker["why"])
        return candidate

    def _clean(self, result):
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(result["total"], 0, result["candidates"])

    def test_no_asset_image_is_not_inline(self):
        """RED 起点：长续句 + contd + 无资产 image + 续文 → blocked（渲染 2 个 `<p>`）。"""
        result, tmp = self._scan({})
        try:
            self._blocked(result)
        finally:
            tmp.cleanup()

    def test_direct_asset_keeps_image_inline(self):
        result, tmp = self._scan({"asset": "assets/plate.png"},
                                 assets=("assets/plate.png",))
        try:
            self._clean(result)
        finally:
            tmp.cleanup()

    def test_source_id_fallback_keeps_image_inline(self):
        result, tmp = self._scan({"source_id": "blk:0"},
                                 stage1_content_list=self.CONTENT_LIST)
        try:
            self._clean(result)
        finally:
            tmp.cleanup()

    def test_image_path_key_also_keeps_image_inline(self):
        """回退认 `img_path` 或 `image_path`（渲染同一行 `or`）。"""
        result, tmp = self._scan({"source_id": "blk:0"},
                                 stage1_content_list=[{"image_path": "images/x.jpg"}])
        try:
            self._clean(result)
        finally:
            tmp.cleanup()

    def test_invalid_direct_asset_still_falls_back(self):
        """direct asset 有 `..` 逃逸 → 拒绝，但 source_id 回退仍成立。"""
        result, tmp = self._scan({"asset": "../escape.png", "source_id": "blk:0"},
                                 stage1_content_list=self.CONTENT_LIST)
        try:
            self._clean(result)
        finally:
            tmp.cleanup()

    def test_missing_direct_asset_still_falls_back(self):
        result, tmp = self._scan({"asset": "assets/nope.png", "source_id": "blk:0"},
                                 stage1_content_list=self.CONTENT_LIST)
        try:
            self._clean(result)
        finally:
            tmp.cleanup()

    def test_fallback_needs_only_non_empty_path(self):
        """回退只取文件名（B 侧复制资产是另一回事），不要求该文件已在盘上。"""
        result, tmp = self._scan({"source_id": "blk:0"},
                                 stage1_content_list=[{"img_path": "images/absent.jpg"}])
        try:
            self._clean(result)
        finally:
            tmp.cleanup()

    def test_absolute_direct_asset_is_rejected(self):
        result, tmp = self._scan({"asset": "C:/Windows/plate.png"})
        try:
            self._blocked(result)
        finally:
            tmp.cleanup()

    def test_invalid_direct_asset_without_fallback_is_blocked(self):
        result, tmp = self._scan({"asset": "../escape.png"})
        try:
            self._blocked(result)
        finally:
            tmp.cleanup()

    def test_missing_direct_asset_without_fallback_is_blocked(self):
        result, tmp = self._scan({"asset": "assets/nope.png"})
        try:
            self._blocked(result)
        finally:
            tmp.cleanup()

    def test_source_id_without_integer_suffix_is_blocked(self):
        result, tmp = self._scan({"source_id": "blk:x"},
                                 stage1_content_list=self.CONTENT_LIST)
        try:
            self._blocked(result)
        finally:
            tmp.cleanup()

    def test_source_id_index_out_of_range_is_blocked(self):
        result, tmp = self._scan({"source_id": "blk:9"},
                                 stage1_content_list=self.CONTENT_LIST)
        try:
            self._blocked(result)
        finally:
            tmp.cleanup()

    def test_empty_img_path_is_blocked(self):
        result, tmp = self._scan({"source_id": "blk:0"},
                                 stage1_content_list=[{"img_path": "",
                                                       "image_path": ""}])
        try:
            self._blocked(result)
        finally:
            tmp.cleanup()

    def test_missing_content_list_does_not_crash(self):
        """Stage1 清单解不出 `source_id` → 不内联、不抛异常（失败方向=不动作）。

        Task 8 起，整本缺 Stage 1 会让正文范围不可确定（`contd_chain` 只报 dangling），
        所以"清单取不到"这一层改在 `_contd_image_renderable` 上直接测——那里的行为
        没变：`content_list=None` → 回退不成立 → 图版不内联。
        """
        from bca.scan_tools import _contd_image_renderable, _contd_render_helpers
        helpers = _contd_render_helpers()
        block = blk(2, 2, "image", "", source_id="blk:0")
        self.assertFalse(_contd_image_renderable(
            block, helpers, {"workdir": ".", "content_list": None}))
        # 资产来源整个取不到时按可渲染处理（少报，不新增误报）
        self.assertTrue(_contd_image_renderable(block, helpers, None))


class SharedAssetModelTest(unittest.TestCase):
    """两个检查共用同一渲染模型：`paragraph_continuation` 也看到资产可达性。

    `_contd_render_groups` 同时服务 `contd_chain`（`_contd_chain_impl`）与
    `paragraph_continuation`（`_continuation_render_state`）；资产判据必须进这个
    共用模型，否则两处结论会再次不一致。
    """

    SRC = AssetReachabilityTest.SRC
    TGT = AssetReachabilityTest.TGT

    def _candidate(self, image_extra, expect_candidate=True, **kwargs):
        result, _ctx, tmp = scan_blocks([
            blk(1, 2, "text", self.SRC, contd=3),
            blk(2, 2, "image", "", **image_extra),
            blk(3, 3, "text", self.TGT),
        ], checks=("paragraph_continuation",), **kwargs)
        try:
            self.assertTrue(result["ok"], result.get("error"))
            if not expect_candidate:
                return result
            hits = [c for c in result["candidates"] if c["block_id"] == 1]
            self.assertTrue(hits, result["candidates"])
            return hits[0]
        finally:
            tmp.cleanup()

    def test_owner_evidence_tracks_asset_reachability(self):
        without_asset = self._candidate({})
        self.assertTrue(without_asset["render_model_available"])
        self.assertNotEqual(without_asset["render_owner_source"],
                            without_asset["render_owner_declared_target"])
        with_asset = self._candidate({"asset": "assets/plate.png"},
                                     assets=("assets/plate.png",), expect_candidate=False)
        self.assertEqual(with_asset["candidates"], [])
        self.assertEqual(with_asset["counts"]["paragraph_continuation_layout_normal"], 1)


class WordingTest(unittest.TestCase):
    """`why` 文案必须干净可读：不许出现"源块块/中间块块/目标块块"这类重复。"""

    def _all_whys(self, popo):
        result, _ctx, tmp = scan_blocks(popo)
        try:
            self.assertTrue(result["ok"], result.get("error"))
            whys = [c["why"] for c in result["candidates"]]
            whys += [b["why"] for c in result["candidates"]
                     for b in c["evidence"]["blockers"]]
            return whys
        finally:
            tmp.cleanup()

    def test_no_duplicated_block_word_styled(self):
        whys = self._all_whys([
            blk(1, 238, "text", "The political reworking of the idea of the nation",
                contd=2, style="epigraph", style_group="g1"),
            blk(2, 238, "text", "Revolution: Sieyès.", style="epigraph",
                style_group="g1"),
        ])
        self.assertTrue(whys)
        for why in whys:
            self.assertNotIn("块块", why)
        self.assertTrue(any("风格容器" in why for why in whys))

    def test_no_duplicated_block_word_passive_then_image(self):
        whys = self._all_whys([
            blk(1, 485, "text", "而魏晋以降各代的公私借贷利率则大大高于此数。", contd=3),
            blk(2, 485, "page_footnote", "⑪《汉书·王莽传》。"),
            blk(3, 486, "image", ""),
            blk(4, 486, "text", "礼其来已久，未封诸侯时已逾公制。"),
        ])
        self.assertTrue(whys)
        for why in whys:
            self.assertNotIn("块块", why)
        self.assertFalse(any("脚注" in why for why in whys))

    def test_no_duplicated_block_word_text_killer(self):
        whys = self._all_whys([
            blk(1, 2, "text",
                "他转过身来看着窗外的雨，很久都没有再说一句话，也没有动。", contd=3),
            blk(2, 2, "text",
                "这个中间段落本身也是一段完整的话，长度显然超过三十个字符的阈值。"),
            blk(3, 3, "text", "一直下到天亮，他仍旧站在原地没有动。"),
        ])
        self.assertTrue(whys)
        for why in whys:
            self.assertNotIn("块块", why)


class UnmodeledRangeTest(unittest.TestCase):
    """已声明的未建模范围必须在 note 里写清（失败方向=少报，不假装覆盖）。"""

    def test_note_documents_missing_asset_range(self):
        result, _ctx, tmp = scan_blocks([
            blk(1, 2, "text", "他转过身来，看着窗外的雨", contd=3),
            blk(2, 2, "image", ""),
            blk(3, 3, "text", "一直下到天亮。"),
        ])
        try:
            note = result["note"]
            for token in ("资产", "未建模", "merge_cross_page_tables"):
                self.assertIn(token, note)
        finally:
            tmp.cleanup()

    def test_image_between_still_blocked_without_asset_evidence(self):
        """无资产证据时仍按"图版是硬边界"报——以有资产的产物为准（口径写在 note）。"""
        result, _ctx, tmp = scan_blocks([
            blk(1, 2, "text", "他转过身来，看着窗外的雨", contd=3),
            blk(2, 2, "image", ""),
            blk(3, 3, "text", "一直下到天亮。"),
        ])
        try:
            self.assertEqual(kinds_of(result), ["blocked"])
            self.assertEqual(result["candidates"][0]["evidence"]["blockers"][0]["type"],
                             "image")
        finally:
            tmp.cleanup()


class ColonIndentGuardTest(unittest.TestCase):
    def test_colon_indented_quote_starts_new_paragraph_in_scanner(self):
        from bca.scan_tools import _contd_render_groups, _contd_render_helpers
        blocks = [
            blk(1, 1, "text", "王莽下诏他的治国纲领曰：",
                bbox=[0.133, 0.4, 0.9, 0.5]),
            blk(2, 1, "text", "古者设庐井八家。",
                bbox=[0.183, 0.54, 0.91, 0.8]),
        ]
        owner, transitions, _nodes, _groups = _contd_render_groups(
            blocks, _contd_render_helpers(), (None, 1))
        self.assertEqual(transitions[2], "start")
        self.assertNotEqual(owner[1], owner[2])

    def test_small_indent_colon_continuation_still_joins_in_scanner(self):
        from bca.scan_tools import _contd_render_groups, _contd_render_helpers
        blocks = [
            blk(1, 1, "text", "这些情况试述如下：",
                bbox=[0.139, 0.2, 0.9, 0.3]),
            blk(2, 1, "text", "第一，继续展开具体内容。",
                bbox=[0.139, 0.31, 0.9, 0.5]),
        ]
        owner, transitions, _nodes, _groups = _contd_render_groups(
            blocks, _contd_render_helpers(), (None, 1))
        self.assertEqual(transitions[2], "rule_join")
        self.assertEqual(owner[1], owner[2])


class NegativeTest(unittest.TestCase):
    """负例：正常版式/正常声明绝不报（失败方向=少报）。"""

    def test_direct_neighbour_chain_is_clean(self):
        result, _ctx, tmp = scan_blocks([
            blk(1, 2, "text", "他转过身来，看着窗外的雨", contd=2),
            blk(2, 2, "text", "一直下到天亮。"),
        ])
        try:
            self.assertEqual(result["total"], 0)
        finally:
            tmp.cleanup()

    def test_page_footnote_gap_is_clean(self):
        """跨页中间只隔页脚注 = 正常版式（基线 75 条 layout_negative 的口径）。"""
        result, _ctx, tmp = scan_blocks([
            blk(1, 2, "text", "他转过身来，看着窗外的雨", contd=3),
            blk(2, 2, "page_footnote", "① 注文。"),
            blk(3, 3, "text", "一直下到天亮。"),
        ])
        try:
            self.assertEqual(result["total"], 0, result["candidates"])
        finally:
            tmp.cleanup()

    def test_intervening_contd_target_keeps_chain(self):
        """中间 text 本身也是 contd 目标 → 它并入源段，链仍成立（不报该声明）。"""
        result, _ctx, tmp = scan_blocks([
            blk(1, 2, "text", "他转过身来，看着窗外的雨", contd=3),
            blk(2, 2, "text", "屋里很静", contd=3),
            blk(3, 3, "text", "一直下到天亮。"),
            blk(4, 4, "text", "另一段文字。", contd=2),
        ])
        try:
            flagged = {c["block_id"]: c["kind"] for c in result["candidates"]}
            self.assertNotIn(1, flagged, result["candidates"])
            # 4 的回指另算：它和 2 落在同一段，所以不是 blocked（可能只是 unsupported）
            self.assertNotEqual(flagged.get(4), "blocked", result["candidates"])
        finally:
            tmp.cleanup()

    def test_caption_bound_to_image_does_not_block(self):
        result, _ctx, tmp = scan_blocks([
            blk(1, 2, "text", "他转过身来，看着窗外的雨", contd=3),
            blk(2, 2, "image", ""),
            blk(3, 2, "image_caption", "图1 雨夜", image=2),
            blk(4, 3, "text", "一直下到天亮。"),
        ])
        try:
            self.assertEqual(kinds_of(result), ["blocked"])
            self.assertEqual(result["candidates"][0]["between_types"], ["image"])
        finally:
            tmp.cleanup()


class IndentedLineGroupEntryTest(unittest.TestCase):
    @staticmethod
    def fixture(*, explicit_inside=False, missing_geometry=False):
        source = blk(1267, 185, "text",
                     "Along the way we caught sight of a human statue of Dante and the crowd around him,",
                     contd=1268, bbox=[0.05, 0.419, 0.86, 0.74])
        rows = [
            blk(1268, 185, "text", "Guido, vorrei che tu e Lapo ed io",
                bbox=None if missing_geometry else [0.101, 0.765, 0.524, 0.788]),
            blk(1269, 185, "text", "fossimo presi per incantamento,",
                contd=1270 if explicit_inside else -1,
                bbox=None if missing_geometry else [0.101, 0.79, 0.513, 0.813]),
            blk(1270, 185, "text", "e messi ad un vascel, ch'ad ogni vento",
                bbox=None if missing_geometry else [0.101, 0.816, 0.582, 0.838]),
        ]
        return [source] + rows

    def test_contd_into_indented_line_group_is_reported_without_mutation(self):
        result, ctx, tmp = scan_blocks(self.fixture())
        try:
            self.assertEqual(kinds_of(result), ["indented_line_group_entry"], result["candidates"])
            candidate = result["candidates"][0]
            self.assertEqual(candidate["block_id"], 1267)
            self.assertEqual(candidate["contd"], 1268)
            self.assertEqual(candidate["confidence"], "medium")
            self.assertTrue(candidate["target_found"])
            self.assertEqual(candidate["evidence"].get("geometry_guard"),
                             "same_page_indented_single_line_group")
            before = sha256_of(ctx.popo_blocks_path)
            call_scan(ctx)
            self.assertEqual(sha256_of(ctx.popo_blocks_path), before)
        finally:
            tmp.cleanup()

    def test_explicit_contd_inside_group_does_not_create_candidate(self):
        result, _ctx, tmp = scan_blocks(self.fixture(explicit_inside=True))
        try:
            self.assertEqual(result["total"], 0, result["candidates"])
        finally:
            tmp.cleanup()

    def test_missing_geometry_does_not_create_candidate(self):
        result, _ctx, tmp = scan_blocks(self.fixture(missing_geometry=True))
        try:
            self.assertEqual(result["total"], 0, result["candidates"])
        finally:
            tmp.cleanup()


class UnsupportedTest(unittest.TestCase):
    """unsupported（medium）：源块已句末，且 _should_merge 判 False。"""

    def test_sentence_end_unsupported(self):
        result, _ctx, tmp = scan_blocks([
            blk(1, 2, "text", _SENT_END_SRC, contd=2),
            blk(2, 3, "text", _SENT_END_TGT),
        ])
        try:
            self.assertEqual(kinds_of(result), ["unsupported"])
            candidate = result["candidates"][0]
            self.assertEqual(candidate["confidence"], "medium")
            self.assertTrue(candidate["target_found"])
            self.assertIn("句末", candidate["why"])
            self.assertEqual(result["counts"], {"unsupported": 1})
        finally:
            tmp.cleanup()

    def test_sentence_end_but_rule_merge_agrees_is_clean(self):
        """源块句末但渲染规则（小写续行）也认为该合并 → 不报。"""
        result, _ctx, tmp = scan_blocks([
            blk(1, 2, "text", _SENT_END_SRC, contd=2),
            blk(2, 3, "text", "and then the sentence keeps going in lowercase"),
        ])
        try:
            self.assertEqual(result["total"], 0, result["candidates"])
        finally:
            tmp.cleanup()

    def test_dangling_wins_over_unsupported(self):
        result, _ctx, tmp = scan_blocks([
            blk(1, 2, "text", _SENT_END_SRC, contd=99),
        ])
        try:
            self.assertEqual(kinds_of(result), ["dangling"])
        finally:
            tmp.cleanup()

    def test_sentence_end_marker_forms_share_the_same_merge_gate(self):
        source = ("本就是两种学问。秦汉史的新材料主要在于地下的材料。应该说这些年来地下的考古挖掘屡次有很惊人的发现，"
                  "而且往往是一次发现就相当于以前所有发现的总和。前些年发现了里耶秦简，这一次发现的秦简三万多枚，"
                  "也超过了以前的睡虎地、青川这些地方出土所有秦简的总和。")
        target = ("这种大规模出土的简牍最近相当多，当然还有最近成为清华骄傲的清华简，一批楚简入藏清华大学，"
                  "不过这个和秦汉史扯不上什么太大关系了。真正和秦汉史关系比较大的，有民国年间出土的河西汉简。")
        for suffix in ("", " ①", " <sup>①</sup>", " $^{①}$"):
            with self.subTest(suffix=suffix):
                result, _ctx, tmp = scan_blocks([
                    blk(66, 23, "text", source + suffix, contd=67),
                    blk(67, 23, "text", target),
                ])
                try:
                    self.assertEqual(kinds_of(result), ["unsupported"], result["candidates"])
                    self.assertFalse(result["candidates"][0]["evidence"]["should_merge"])
                    self.assertTrue(result["candidates"][0]["evidence"]["source_sentence_end"])
                finally:
                    tmp.cleanup()
    def test_numeric_sup_end_is_unsupported(self):
        source = "礼其来已久，未封诸侯时已逾公制，封公之后更逾越天子规格，可见其不臣之心。"
        target = ("早秦考古发现的另一个特点是：与西周、春秋时代金文盛行，各国除诸侯外，贵族青铜器也多有铭文发现不同，"
                  "早秦乃至先秦秦国考古所见的秦公钟、秦公镈、秦石鼓等有文字的器物全属于国君。")
        for marker in (" $^{41}$", " <sup>41</sup>", " $^{22}$"):
            with self.subTest(marker=marker):
                result, _ctx, tmp = scan_blocks([
                    blk(491, 110, "text", source + marker, contd=492),
                    blk(492, 110, "text", target),
                ])
                try:
                    self.assertEqual(kinds_of(result), ["unsupported"], result["candidates"])
                    self.assertFalse(result["candidates"][0]["evidence"]["should_merge"])
                    self.assertTrue(result["candidates"][0]["evidence"]["source_sentence_end"])
                finally:
                    tmp.cleanup()


class ReadOnlyAndCapTest(unittest.TestCase):
    """只读、cap、确定性与软失败。"""

    def test_popo_bytes_unchanged(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            book = make_book(Path(tmp.name), [
                blk(1, 2, "text", "他转过身来，看着窗外的雨", contd=99),
                blk(2, 2, "text", "屋里很静。", contd=3),
                blk(3, 3, "text", "一直下到天亮。"),
            ])
            ctx = BcaContext(book)
            before = sha256_of(book / "popo_blocks.json")
            files_before = sorted(str(path.relative_to(book))
                                  for path in book.rglob("*") if path.is_file())
            result = call_scan(ctx)
            after = sha256_of(book / "popo_blocks.json")
            self.assertTrue(result["ok"], result.get("error"))
            self.assertEqual(before, after)
            self.assertFalse(any(book.glob("*.tmp")))
            self.assertEqual(files_before, sorted(
                str(path.relative_to(book))
                for path in book.rglob("*") if path.is_file()))
        finally:
            tmp.cleanup()

    def test_cap_keeps_total_and_counts(self):
        result, _ctx, tmp = scan_blocks([
            blk(1, 2, "text", "甲块内容。", contd=98),
            blk(2, 2, "text", "乙块内容。", contd=99),
        ], max_candidates=1)
        try:
            self.assertEqual(result["total"], 2)
            self.assertTrue(result["truncated"])
            self.assertEqual(len(result["candidates"]), 1)
            self.assertEqual(result["counts"], {"dangling": 2})
        finally:
            tmp.cleanup()

    def test_deterministic(self):
        popo = [
            blk(3, 5, "text", "丙块内容，需要续写", contd=4),
            blk(1, 2, "text", "甲块内容。", contd=97),
            blk(4, 6, "text", "丁块内容。"),
            blk(2, 3, "text", "乙块内容。", contd=1),
        ]
        first, _c1, t1 = scan_blocks(popo)
        second, _c2, t2 = scan_blocks(popo)
        try:
            def payload(result):
                # scope 含 workdir（临时目录名随机），只比候选面
                return json.dumps({key: result[key] for key in
                                   ("candidates", "counts", "total", "truncated")},
                                  ensure_ascii=False, sort_keys=True)
            self.assertEqual(payload(first), payload(second))
            pages = [(c["page"], c["block_id"]) for c in first["candidates"]]
            self.assertEqual(pages, sorted(pages))
            self.assertEqual(first["counts"].get("dangling"), 1)
            self.assertEqual(first["total"], len(first["candidates"]))
        finally:
            t1.cleanup()
            t2.cleanup()

    def test_missing_popo_is_soft_failure(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            book = make_book(Path(tmp.name), None)
            ctx = BcaContext(book)
            result = call_scan(ctx)
            self.assertTrue(result["ok"], result.get("error"))
            self.assertEqual(result["candidates"], [])
            self.assertEqual(result["total"], 0)
            self.assertIn("软失败", result["note"])
        finally:
            tmp.cleanup()


@unittest.skipUnless((QINHAN / "popo_blocks.json").is_file(),
                     "冻结 qinhan 样本缺失")
class RealSampleTest(unittest.TestCase):
    """冻结真实样本：只读、形状稳定、已知 review 候选不被误报。"""

    @classmethod
    def setUpClass(cls):
        cls.ctx = BcaContext(QINHAN)
        cls.before = sha256_of(QINHAN / "popo_blocks.json")
        cls.result = call_scan(cls.ctx)

    def test_ok_and_read_only(self):
        self.assertTrue(self.result["ok"], self.result.get("error"))
        self.assertEqual(self.before, sha256_of(QINHAN / "popo_blocks.json"))

    def test_candidates_have_kind_contract(self):
        allowed = {"dangling", "blocked", "unsupported"}
        for candidate in self.result["candidates"]:
            self.assertIn(candidate["kind"], allowed)
            self.assertEqual(candidate["confidence"],
                             "medium" if candidate["kind"] == "unsupported"
                             else "high")
            self.assertTrue(candidate["why"])
            self.assertIn("counts", self.result)

    def test_subheading_boundary_is_not_reported_as_blocked(self):
        """p485 块 2333 contd=2340：中间子标题被 `_rule_merge_ok` 回捞。

        渲染实测（`_render_popo_body` 同窗口）2333/2339/2340 **在同一段**，
        所以它只能留在基线 `review_candidates`（review_subheading_boundary），
        不能当 blocked 证据。
        """
        flagged = {c["block_id"]: c["kind"] for c in self.result["candidates"]}
        self.assertNotIn(2333, flagged, self.result["candidates"])

    def test_marker_bearing_sentence_end_is_unsupported_not_blocked(self):
        """p80 引文与①结束后另起缩进段：报 medium，不冒充断链或自动清除。"""
        flagged = {c["block_id"]: c for c in self.result["candidates"]}
        self.assertEqual(flagged[320]["kind"], "unsupported")
        self.assertTrue(flagged[320]["target_found"])
        self.assertTrue(flagged[320]["evidence"]["source_sentence_end"])
        self.assertFalse(flagged[320]["evidence"]["should_merge"])


@unittest.skipUnless((SAINT / "popo_blocks.json").is_file(),
                     "冻结 saint 样本缺失")
class SaintRealSampleTest(unittest.TestCase):
    """圣殿样本：未闭合括号把跨页块回捞进同段（saint 50→52 形态）。"""

    @classmethod
    def setUpClass(cls):
        cls.ctx = BcaContext(SAINT)
        cls.before = sha256_of(SAINT / "popo_blocks.json")
        cls.result = call_scan(cls.ctx)

    def test_read_only_and_stable(self):
        self.assertTrue(self.result["ok"], self.result.get("error"))
        self.assertEqual(self.before, sha256_of(SAINT / "popo_blocks.json"))

    def test_unclosed_bracket_chain_not_blocked(self):
        flagged = {c["block_id"]: c["kind"] for c in self.result["candidates"]}
        self.assertNotIn(50, flagged, self.result["candidates"])

    def test_two_real_dangling_kept(self):
        """块 2414 / 3185 已从块表消失，contd 悬空必须仍被报。"""
        dangling = {c["block_id"]: c["contd"] for c in self.result["candidates"]
                    if c["kind"] == "dangling"}
        self.assertEqual(dangling, {2399: 2414, 3184: 3185})


@unittest.skipUnless((DEFEND_STYLED / "popo_blocks.json").is_file(),
                     "带风格标注的 defend 样本缺失")
class DefendStyledSampleTest(unittest.TestCase):
    """带 style 标注的 defend（`_regress/agent-runs/bca-live-005/defend`）。

    829→830 两块都是 `style=epigraph`：渲染成 `<div class="epigraph">` 里两条独立
    `<p class="epigraph-line">`，contd 的段落拼接根本不执行（"during the" /
    "Revolution:" 就这样断着）——真实 blocked，必须报。
    """

    @classmethod
    def setUpClass(cls):
        cls.ctx = BcaContext(DEFEND_STYLED)
        cls.before = sha256_of(DEFEND_STYLED / "popo_blocks.json")
        cls.result = call_scan(cls.ctx)

    def test_read_only(self):
        self.assertTrue(self.result["ok"], self.result.get("error"))
        self.assertEqual(self.before, sha256_of(DEFEND_STYLED / "popo_blocks.json"))

    def test_styled_source_reported_blocked(self):
        hits = [c for c in self.result["candidates"] if c["block_id"] == 829]
        self.assertTrue(hits, "defend 829→830 的风格容器断链未被报出")
        self.assertEqual(hits[0]["kind"], "blocked")
        self.assertIn("风格容器", hits[0]["why"])
        self.assertIn("epigraph", hits[0]["why"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
