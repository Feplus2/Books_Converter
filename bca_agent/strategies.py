"""BCA Loop v0 策略库：每类失败形态怎么取证、怎么规划修复。

设计（与 docs/BCA-方向 §5.5 一致）：
- 策略 = 规则化的「detect（取证）→ plan（工具调用计划）」；
- 只做**可机械确证**的修复，失败方向=不动作（拿不准就 escalate）；
- 修复只从冗余材料原样取回，不做生成式改写；
- v0 是半自动：执行器跑闭环，人工先看 preview 再 apply；不是自主 Agent。
"""

from __future__ import annotations

import re

from bca.registry import call_tool

STRATEGIES = {}


def strategy(cls):
    STRATEGIES[cls.kind] = cls()
    return cls


def get_strategy(kind):
    return STRATEGIES.get(kind)


def _norm(text):
    return re.sub(r"\s+", "", text or "")


def _squash_lower(text):
    return _norm(text).lower()


def _pdf_page_text(ctx, page):
    """PDF 某页文字层（拿不到返回空串，不抛）。"""
    try:
        import fitz
    except Exception:  # noqa: BLE001
        return ""
    try:
        with fitz.open(str(ctx.ensure_pdf())) as doc:
            if isinstance(page, int) and 1 <= page <= doc.page_count:
                return doc[page - 1].get_text("text") or ""
    except Exception:  # noqa: BLE001
        return ""
    return ""


def _block_by_id(ctx, block_id):
    for block in ctx.popo_blocks:
        if isinstance(block, dict) and block.get("id") == block_id:
            return block
    return None


def _blocks_on_page(ctx, page):
    return [b for b in ctx.popo_blocks if isinstance(b, dict) and b.get("page") == page]


def _find_toc_entry(ctx, text):
    key = _norm(text)
    if not key:
        return None
    for entry in ctx.structure.get("toc_entries") or []:
        if isinstance(entry, dict) and _norm(entry.get("text")) == key:
            return entry
    return None


def _epub_texts(ctx):
    """当前 EPUB 各 xhtml 的纯文本（读失败返回空 dict）。"""
    import zipfile
    from pathlib import Path

    epub_dir = Path(ctx.workdir) / "epub"
    try:
        files = sorted(epub_dir.glob("*.epub"))
    except OSError:
        return {}
    if not files:
        return {}
    target = max(files, key=lambda p: p.stat().st_mtime)
    out = {}
    try:
        with zipfile.ZipFile(target) as archive:
            for name in archive.namelist():
                if not name.lower().endswith((".xhtml", ".html")):
                    continue
                raw = archive.read(name).decode("utf-8", errors="replace")
                text = re.sub(r"<[^>]+>", " ", raw)
                text = re.sub(r"&[a-zA-Z#0-9]+;", " ", text)
                out[name] = _norm(text)
    except Exception:  # noqa: BLE001
        return {}
    return out


@strategy
class PromoteTextTitle:
    """把『实际是标题、但产物里是 text/level<0』的块晋升为 title（P1 形态）。"""

    kind = "text_title_promote"
    description = "PDF 页面文字层确证 → popo_update 晋升 title"

    def detect(self, ctx, case, diagnosis):
        params = case.get("params") or {}
        block_id = params.get("block_id")
        block = _block_by_id(ctx, block_id)
        if block is None:
            return {"status": "escalate",
                    "reason": "块不存在：{}".format(block_id)}
        if block.get("type") != "text" or block.get("level", -1) >= 0:
            return {"status": "escalate",
                    "reason": "块不是待晋升的 text/level<0 形态",
                    "block": {k: block.get(k) for k in ("id", "type", "level")}}
        page = block.get("page")
        text = (block.get("content") or "").strip()
        pdf_text = _pdf_page_text(ctx, page) if isinstance(page, int) else ""
        if not _norm(text) or _norm(text) not in _norm(pdf_text):
            return {"status": "escalate",
                    "reason": "PDF 该页文字层找不到该文本，无法机械确证",
                    "page": page, "text": text}
        toc_entry = _find_toc_entry(ctx, text)
        level = params.get("level") or (toc_entry or {}).get("level") or 1
        return {
            "status": "ready",
            "block": block,
            "page": page,
            "text": text,
            "level": int(level),
            "evidence": {
                "block_id": block_id, "page": page, "text": text,
                "pdf_page_has_text": True,
                "toc_entry": toc_entry,
                "chosen_level": int(level),
            },
        }

    def plan(self, ctx, case, detection):
        block = detection["block"]
        return [{
            "tool": "popo_update",
            "params": {
                "edits": [{
                    "id": block["id"],
                    "set": {
                        "type": "title",
                        "level": detection["level"],
                        "title_level": detection["level"],
                    },
                }],
                "reason": "BCA loop/text_title_promote：PDF 页面文字层确证该页标题，产物中为 text 掉级",
                "evidence": "PDF p{} 文字层含『{}』；块 id={}".format(
                    detection["page"], detection["text"], block["id"]),
            },
        }]


@strategy
class InsertMissingStage1Title:
    """Stage1 有、Stage2 丢掉的标题块（P2 形态）→ 从 Stage1 原样插回。"""

    kind = "insert_missing_stage1_title"
    description = "Stage1 块缺失 + PDF 文字层确证 + 目录层级 → popo_insert 原样插回"

    def detect(self, ctx, case, diagnosis):
        params = case.get("params") or {}
        idx = params.get("stage1_idx")
        if not isinstance(idx, int) or isinstance(idx, bool):
            return {"status": "escalate", "reason": "缺少 stage1_idx"}
        stage1 = ctx.discover_stage1()
        items = stage1.get("content_list") or []
        if not (0 <= idx < len(items)):
            return {"status": "escalate",
                    "reason": "stage1_idx 越界：{}（共 {}）".format(idx, len(items))}
        item = items[idx]
        text = (item.get("text") or "").strip()
        if not text:
            return {"status": "escalate", "reason": "Stage1 块文本为空"}
        page = int(item.get("page_idx", 0)) + 1
        same = [b for b in _blocks_on_page(ctx, page)
                if _norm(b.get("content")) == _norm(text)]
        if same:
            return {"status": "noop",
                    "reason": "popo 该页已有同文本块，不需要插入",
                    "popo_ids": [b.get("id") for b in same]}
        pdf_text = _pdf_page_text(ctx, page)
        if _norm(text) not in _norm(pdf_text):
            return {"status": "escalate",
                    "reason": "PDF 该页文字层不含该文本，无法机械确证",
                    "page": page, "text": text}
        toc_entry = _find_toc_entry(ctx, text)
        if toc_entry is None:
            return {"status": "escalate",
                    "reason": "目录里找不到同文本条目，无法确定层级（不猜）",
                    "page": page, "text": text}
        before_id = params.get("before_id")
        if before_id is not None and _block_by_id(ctx, before_id) is None:
            return {"status": "escalate",
                    "reason": "position.before_id 不存在：{}".format(before_id)}
        level = params.get("level") or toc_entry.get("level")
        if not isinstance(level, int):
            return {"status": "escalate", "reason": "层级不是整数：{}".format(level)}
        return {
            "status": "ready",
            "stage1_idx": idx,
            "text": text,
            "page": page,
            "level": level,
            "before_id": before_id,
            "evidence": {
                "stage1_idx": idx,
                "stage1_type": item.get("type"),
                "text": text,
                "page": page,
                "pdf_page_has_text": True,
                "toc_entry": toc_entry,
                "before_id": before_id,
            },
        }

    def plan(self, ctx, case, detection):
        position = {"append": True}
        if detection.get("before_id") is not None:
            position = {"before_id": detection["before_id"]}
        return [{
            "tool": "popo_insert",
            "params": {
                "items": [{
                    "stage1_idx": detection["stage1_idx"],
                    "position": position,
                    "set": {
                        "type": "title",
                        "level": detection["level"],
                        "title_level": detection["level"],
                    },
                }],
                "reason": "BCA loop/insert_missing_stage1_title：Stage1 有、Stage2 丢失的标题块，原样插回",
                "evidence": "Stage1 idx={} type={}；PDF p{} 文字层含『{}』；目录层级={}".format(
                    detection["stage1_idx"], detection["evidence"].get("stage1_type"),
                    detection["page"], detection["text"], detection["level"]),
            },
        }]


@strategy
class MdUnescape:
    """MinerU/Stage1 markdown 转义工件（P4 形态）→ 保守机械反转义。"""

    kind = "md_unescape"
    description = "扫描 \\$ / \\_ 工件，保守反转义（混排数学则跳过）"

    def detect(self, ctx, case, diagnosis):
        hits = []
        skipped = []
        for block in ctx.popo_blocks:
            if not isinstance(block, dict):
                continue
            content = block.get("content")
            if not isinstance(content, str):
                continue
            if "\\$" not in content and "\\_" not in content:
                continue
            if content.replace("\\$", "").count("$") > 0:
                skipped.append({"id": block.get("id"),
                                "reason": "ambiguous_math"})
                continue
            hits.append({"id": block.get("id"), "page": block.get("page"),
                         "before": content[:160]})
        if not hits:
            return {"status": "noop",
                    "reason": "未发现可机械反转义的转义工件",
                    "skipped": skipped[:20]}
        return {"status": "ready", "ids": [h["id"] for h in hits],
                "hits": hits, "skipped": skipped[:20],
                "evidence": {"candidate_ids": [h["id"] for h in hits],
                             "skipped": skipped[:20]}}

    def plan(self, ctx, case, detection):
        return [{
            "tool": "popo_update",
            "params": {
                "op": "unescape",
                "ids": detection["ids"],
                "fields": ["content"],
                "reason": "BCA loop/md_unescape：Stage1/MinerU markdown 转义工件，机械反转义（非生成式改写）",
                "evidence": "候选块 id={}；只做 \\$→$、\\_→_ 白名单替换；混排数学跳过".format(
                    detection["ids"]),
            },
        }]


@strategy
class MissingInEpub:
    """产物层内容缺失（P5 形态）：只取证、不修复，返回 escalate。"""

    kind = "missing_in_epub"
    description = "指定页的 popo 块在 EPUB 中缺失 → 取证并升级（需源码/渲染层修复）"

    def detect(self, ctx, case, diagnosis):
        params = case.get("params") or {}
        pages = params.get("pages") or []
        epub_texts = _epub_texts(ctx)
        if not epub_texts:
            return {"status": "escalate", "reason": "找不到可读 EPUB"}
        all_text = "".join(epub_texts.values())
        missing = []
        checked = 0
        for page in pages:
            for block in _blocks_on_page(ctx, page):
                content = (block.get("content") or "").strip()
                key = _norm(content)
                if len(key) < 10:
                    continue
                checked += 1
                if key not in all_text:
                    missing.append({
                        "id": block.get("id"),
                        "page": page,
                        "type": block.get("type"),
                        "content_snippet": content[:120],
                    })
        if not missing:
            return {"status": "noop",
                    "reason": "指定页的块都能在 EPUB 中找到",
                    "checked": checked}
        return {
            "status": "escalate",
            "reason": "检测到产物层内容缺失：块在 popo_blocks 存在但 EPUB 中找不到，产物工具无法恢复（需渲染源码修复）",
            "needs_human": True,
            "missing": missing,
            "checked": checked,
            "recommendation": "按 FIXLOG 对应病例走源码补丁（不在 BCA 产物层权限内），先向用户报告",
        }


@strategy
class FootnoteHighConfidenceBind:
    """全书唯一 high 且可渲染目标的候选配对；其余保留取证，不猜绑。

    旧 `footnote_bindings.json` 若被检出「结构硬失效」（marker 块/注文块缺失、
    marker 容器非法或原串不在块、目标非 page_footnote 或开头编号不对应、
    同 marker 多目标），才在计划里带 `rebuild_invalid=True`（只移出失效行并归档，
    合法中/高/低置信原样保留）；无硬失效时保持普通追加，永不按旧绑定猜目标。
    """

    kind = "footnote_high_confidence_bind"
    description = "全书分批取得唯一 high/page_footnote 候选，原子 footnote_bind" \
                  "（旧文件有结构硬失效时附带 rebuild_invalid 归档重建）"

    def detect(self, ctx, case, diagnosis):
        params = case.get("params") or {}
        batch_size = params.get("batch_size", 100)
        if isinstance(batch_size, bool) or not isinstance(batch_size, int) \
                or not 1 <= batch_size <= 300:
            return {"status": "escalate",
                    "reason": "batch_size 必须是 1–300 的整数，避免被默认 cap 截断"}
        audit = call_tool("footnote_audit", {
            "report_unbound": "all", "report_notes_unreferenced": False,
            "max_findings": 100000}, ctx)
        if not audit.get("ok"):
            return {"status": "escalate",
                    "reason": "脚注审计失败：{}".format(audit.get("error"))}
        unbound = [finding for finding in audit.get("findings") or []
                   if finding.get("kind") == "unbound_marker"]
        if not unbound:
            return {"status": "noop", "reason": "没有未绑注号，不需要新增绑定"}
        block_ids = list(dict.fromkeys(
            finding.get("marker_block_id") for finding in unbound
            if isinstance(finding.get("marker_block_id"), int)))
        bindings = []
        ambiguous = []
        batches = 0
        for start in range(0, len(block_ids), batch_size):
            payload = call_tool("footnote_candidates", {
                "marker_block_ids": block_ids[start:start + batch_size],
                "max_markers": 100000,
                "only_unbound": True}, ctx)
            if not payload.get("ok"):
                return {"status": "escalate",
                        "reason": "候选生成失败：{}".format(payload.get("error"))}
            if payload.get("truncated") \
                    or (payload.get("counts") or {}).get("markers_truncated"):
                return {"status": "escalate",
                        "reason": "候选结果被 cap 截断；拒绝把部分清单当全书结果"}
            batches += 1
            for marker in payload.get("markers") or []:
                candidates = [candidate for candidate in marker.get("candidates") or []
                              if candidate.get("confidence") == "high"]
                if len(candidates) != 1:
                    if candidates:
                        ambiguous.append({
                            "marker_block_id": marker.get("marker_block_id"),
                            "marker": marker.get("marker"),
                            "reason": "multiple_high_targets"})
                    continue
                candidate = candidates[0]
                if candidate.get("note_kind") != "page_footnote":
                    ambiguous.append({
                        "marker_block_id": marker.get("marker_block_id"),
                        "marker": marker.get("marker"),
                        "note_block_id": candidate.get("note_block_id"),
                        "reason": "target_not_renderable_page_footnote"})
                    continue
                bindings.append({
                    "marker_block_id": marker["marker_block_id"],
                    "page": marker.get("page"),
                    "marker": marker["marker"],
                    "note_block_id": candidate["note_block_id"],
                    "confidence": "high",
                    "evidence": candidate.get("evidence"),
                })
        if not bindings:
            return {
                "status": "escalate",
                "reason": "没有可机械确认的唯一 high/page_footnote 配对；"
                          "low/medium/歧义目标必须页图复核，不自动绑定"
                          "（旧 binding 的结构失效行也不在无新增时清理，保持原样待重建）",
                "unbound_total": len(unbound), "ambiguous": ambiguous[:50],
            }
        # 只读预演：让 footnote_bind 自己判定旧文件有没有「结构硬失效」，
        # 策略不另写一套失效规则（单一真源），也不据此猜任何新目标。
        probe = call_tool("footnote_bind", {"bindings": bindings, "dry_run": True}, ctx)
        if not probe.get("ok"):
            return {"status": "escalate",
                    "reason": "rebuild 预演失败：{}".format(probe.get("error"))}
        rebuild = probe.get("rebuild") or {}
        invalid_total = rebuild.get("invalid_total") or 0
        return {
            "status": "ready", "bindings": bindings,
            "batches": batches, "unbound_total": len(unbound),
            "remaining_unbound_total": len(unbound) - len(bindings),
            "ambiguous": ambiguous[:50],
            "rebuild_invalid": bool(invalid_total),
            "rebuild": {
                "invalid_total": invalid_total,
                "by_reason": rebuild.get("by_reason") or {},
                "preserved_total": rebuild.get("preserved_total") or 0,
                "pending_total": rebuild.get("pending_total") or 0,
            },
            "evidence": {
                "policy": "unique_high_and_page_footnote_only",
                "low_medium_policy": "preserve_for_page_evidence",
                "existing_bindings_policy": ("rebuild_invalid_archive_only"
                                             if invalid_total else "only_unbound_no_rebind"),
                "batches": batches,
            },
        }

    def plan(self, ctx, case, detection):
        params = {
            "bindings": detection["bindings"],
            "reason": "BCA loop/footnote_high_confidence_bind："
                      "仅唯一 high 且 page_footnote 目标；low/medium/歧义保留页图复核",
            "evidence": "全书 {} 批候选；唯一 high 配对 {} 条；"
                        "不改既有绑定，未决 {} 条不猜绑".format(
                            detection["batches"], len(detection["bindings"]),
                            detection["remaining_unbound_total"]),
        }
        if detection.get("rebuild_invalid"):
            rebuild = detection.get("rebuild") or {}
            params["rebuild_invalid"] = True
            params["evidence"] += (
                "；旧文件结构硬失效 {} 条（{}）：仅移出并逐字归档，保留 {} 条合法映射，"
                "pending {} 条不声称已修复".format(
                    rebuild.get("invalid_total"), rebuild.get("by_reason"),
                    rebuild.get("preserved_total"), rebuild.get("pending_total")))
        return [{"tool": "footnote_bind", "params": params}]
