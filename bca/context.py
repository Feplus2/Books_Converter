"""BCA 工具上下文：一本书的产物目录 + 真值 PDF + Stage1 缓存定位。

约定（所有 bca 工具共享）：
- workdir：管线产物目录，含 structure.json / popo_blocks.json；
- run_dir：本次 BCA 会话目录（默认 workdir 的父目录），放 bca_session.json、
  backups/、archive/、bca_actions.jsonl、报告；
- pdf_path：真值 PDF。解析顺序：显式参数 > 环境变量 BCA_PDF >
  <run_dir>/bca_session.json 的 pdf 字段；
- 失败方向 = 不动作：找不到就抛 BcaError，由 registry 统一包成
  {"ok": false, "error": ..., "needs_human": ...}，绝不猜。
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

STRUCTURE_NAME = "structure.json"
POPO_NAME = "popo_blocks.json"
SESSION_NAME = "bca_session.json"
ACTION_LOG_NAME = "bca_actions.jsonl"
DEFAULT_POLICY = "conservative"


class BcaError(Exception):
    """工具可预期的失败（参数/数据/前置条件不满足）。"""

    def __init__(self, message, needs_human=False):
        super().__init__(message)
        self.needs_human = bool(needs_human)


def read_json(path):
    """读 JSON；失败统一抛 BcaError（不吞异常、不猜）。"""
    path = Path(path)
    try:
        # utf-8-sig：容忍 Windows 工具/历史会话写出的 BOM（hanyu run_hanyu/
        # bca_session.json 实测带 BOM，未显式 --pdf 的调用会读 session 失败）。
        with open(path, "r", encoding="utf-8-sig") as f:
            return json.load(f)
    except OSError as exc:
        raise BcaError("读取失败 {}: {}".format(path, exc))
    except ValueError as exc:
        raise BcaError("JSON 解析失败 {}: {}".format(path, exc))


def write_json_atomic(path, data):
    """原子写 JSON（先写 .tmp 再 replace），UTF-8 不转义中文。"""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(str(tmp), str(path))


def _now_tag():
    return time.strftime("%Y%m%d-%H%M%S")


class BcaContext:
    """一次修书会话的上下文。工具函数签名统一为 fn(ctx, params) -> dict。"""

    def __init__(self, workdir, run_dir=None, pdf_path=None):
        self.workdir = Path(workdir).resolve()
        if not self.workdir.is_dir():
            raise BcaError("workdir 不存在或不是目录: {}".format(self.workdir))
        self.book = self.workdir.name
        self.run_dir = (
            Path(run_dir).resolve() if run_dir else self.workdir.parent
        )
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self._structure = None
        self._popo_blocks = None
        self._stage1 = None
        self._pdf_path = None
        if pdf_path:
            self._pdf_path = Path(pdf_path).resolve()
        else:
            self._load_pdf_from_session()

    # ---------- 路径 ----------

    @property
    def structure_path(self):
        return self.workdir / STRUCTURE_NAME

    @property
    def popo_blocks_path(self):
        return self.workdir / POPO_NAME

    @property
    def backup_root(self):
        return self.run_dir / "backups"

    @property
    def archive_dir(self):
        return self.run_dir / "archive"

    @property
    def action_log_path(self):
        return self.run_dir / ACTION_LOG_NAME

    @property
    def report_dir(self):
        return self.run_dir

    # ---------- PDF ----------

    def _load_pdf_from_session(self):
        raw = os.environ.get("BCA_PDF")
        if raw:
            self._pdf_path = Path(raw).resolve()
            return
        session_path = self.run_dir / SESSION_NAME
        if not session_path.is_file():
            return
        data = read_json(session_path)
        if isinstance(data, dict) and isinstance(data.get("pdf"), str):
            pdf = Path(data["pdf"])
            if not pdf.is_absolute():
                pdf = (self.run_dir / pdf).resolve()
            self._pdf_path = pdf

    @property
    def pdf_path(self):
        return self._pdf_path

    def ensure_pdf(self):
        if self._pdf_path is None:
            raise BcaError(
                "未配置真值 PDF：请传 --pdf，或写 {}/{} 的 pdf 字段".format(
                    self.run_dir, SESSION_NAME))
        if not self._pdf_path.is_file():
            raise BcaError("真值 PDF 不存在: {}".format(self._pdf_path))
        return self._pdf_path

    # ---------- 产物 ----------

    @property
    def structure(self):
        if self._structure is None:
            data = read_json(self.structure_path)
            if not isinstance(data, dict):
                raise BcaError("structure.json 顶层不是对象: {}".format(
                    self.structure_path))
            self._structure = data
        return self._structure

    @property
    def popo_blocks(self):
        if self._popo_blocks is None:
            data = read_json(self.popo_blocks_path)
            if not isinstance(data, list):
                raise BcaError("popo_blocks.json 顶层不是列表: {}".format(
                    self.popo_blocks_path))
            self._popo_blocks = data
        return self._popo_blocks

    def invalidate(self):
        self._structure = None
        self._popo_blocks = None
        self._stage1 = None

    def save_structure(self):
        if self._structure is None:
            raise BcaError("structure 未加载，无可保存内容")
        write_json_atomic(self.structure_path, self._structure)

    def save_popo_blocks(self):
        if self._popo_blocks is None:
            raise BcaError("popo_blocks 未加载，无可保存内容")
        write_json_atomic(self.popo_blocks_path, self._popo_blocks)

    @property
    def engine(self):
        engine = self.structure.get("engine")
        return engine if isinstance(engine, str) else ""

    # ---------- Stage1 ----------

    def _candidate_engine_dirs(self):
        candidates = []
        stamp = self.workdir / "stage1_engine.json"
        if stamp.is_file():
            try:
                data = read_json(stamp)
            except BcaError:
                data = None
            engine = data.get("engine") if isinstance(data, dict) else None
            if isinstance(engine, str):
                engine = engine.strip()
                if engine and Path(engine).name == engine and engine not in (".", ".."):
                    d = self.workdir / engine
                    if d.is_dir():
                        candidates.append(d)
        engine = self.engine.strip()
        if engine:
            d = self.workdir / engine
            if d.is_dir() and d not in candidates:
                candidates.append(d)
        for d in sorted(self.workdir.iterdir()):
            if d.is_dir() and d not in candidates:
                candidates.append(d)
        return candidates

    def discover_stage1(self):
        """定位原始产物：本次运行引擎标记优先，再按 structure.engine 与旧目录回退。

        返回的 engine 保留 structure.engine（Stage 2 别名）；真实 Stage 1 来源以
        dir/content_list_path 为准，双缓存时不能用 engine 猜 source_id 属于哪套缓存。
        """
        if self._stage1 is not None:
            return self._stage1
        for d in self._candidate_engine_dirs():
            cl_files = sorted(d.glob("*content_list*.json"))
            if not cl_files:
                continue
            content_list = read_json(cl_files[0])
            if not isinstance(content_list, list):
                continue
            md_files = sorted(d.glob("*.md"))
            markdown = ""
            md_path = ""
            if md_files:
                md_path = str(md_files[0])
                try:
                    markdown = md_files[0].read_text(encoding="utf-8")
                except OSError as exc:
                    raise BcaError("读 Stage1 markdown 失败 {}: {}".format(
                        md_files[0], exc))
            images = d / "images"
            self._stage1 = {
                "engine": self.engine or d.name,
                "dir": str(d),
                "content_list_path": str(cl_files[0]),
                "content_list": content_list,
                "markdown_path": md_path,
                "markdown": markdown,
                "images_dir": str(images) if images.is_dir() else "",
            }
            return self._stage1
        raise BcaError(
            "找不到 Stage1 content_list（在 {} 的子目录里找 *content_list*.json）"
            .format(self.workdir))

    # ---------- 审计 ----------

    def record_action(self, tool_name, params, summary, extra=None):
        """往 <run_dir>/bca_actions.jsonl 追加一条审计记录；失败不影响主流程。"""
        record = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "book": self.book,
            "tool": tool_name,
            "summary": summary,
            "params": params,
        }
        if extra:
            record["extra"] = extra
        try:
            self.action_log_path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.action_log_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(record, ensure_ascii=False) + "\n")
        except OSError:
            pass

    def save_removed_blocks(self, blocks, reason, evidence=None):
        """被移除的块归档（不丢内容证据）：archive/removed_blocks_<ts>[-N].jsonl。

        同一秒内多次调用时，文件名加唯一后缀（-2/-3…）且用独占创建（"x"），
        绝不覆盖已有归档（task-24：圣殿 L1/P4 的同秒两次 remove 曾被覆盖丢 9 条，
        只能从 dry-run 证据补写）。只改文件名生成，归档内容与返回语义不变。
        """
        self.archive_dir.mkdir(parents=True, exist_ok=True)
        tag = _now_tag()
        path = self.archive_dir / "removed_blocks_{}.jsonl".format(tag)
        seq = 2
        while True:
            try:
                fh = open(path, "x", encoding="utf-8", newline="\n")
                break
            except FileExistsError:
                path = self.archive_dir / "removed_blocks_{}-{}.jsonl".format(tag, seq)
                seq += 1
        with fh:
            for block in blocks:
                record = {
                    "removed_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                    "reason": reason,
                    "evidence": evidence,
                    "block": block,
                }
                fh.write(json.dumps(record, ensure_ascii=False) + "\n")
        return str(path)
