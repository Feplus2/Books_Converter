# bca/ — BCA 工具台 v0.1

把"修一本书最后一公里"的动作封装成稳定 JSON 工具。本包不绑定任何 Agent 框架：
内置 BCA 可直接调 Python 函数，外部 Agent 可经 CLI（将来 MCP）调用同一套工具。

## 目录结构

| 文件 | 作用 |
|---|---|
| `context.py` | BcaContext：workdir / run_dir / 真值 PDF / Stage1 缓存定位、原子读写、审计日志 |
| `registry.py` | @tool 注册器 + JSON 契约 + 参数校验 + 统一错误包装 |
| `cli.py` / `__main__.py` | `python -m bca list|describe|call` |
| `pdf_tools.py` | 真值层：读 PDF 文字层/搜索/页面信息 |
| `stage1_tools.py` | Stage1 原始 OCR 层：列块/搜索 |
| `popo_tools.py` | Stage2 块层：列块/同页对照 Stage1 |
| `read_tools.py` | 跨层检索（search_everywhere）、单页全景（page_dossier）、书内事实（extract_facts） |
| `structure_tools.py` | 结构树读写（toc_entries 等） |
| `safety_tools.py` | backup / rollback / diff_report（写前备份、可回滚） |
| `mutate_tools.py` | popo_update（受控改块字段）/ popo_remove（归档后移除幻影块） |
| `render_tools.py` | render_epub / nav_dump / validate_epub |
| `diagnose_tools.py` | diagnose（判卷器体检）/ verify（改前改后验收） |

## 统一契约

```python
@tool(
    name="pdf_text_page",
    summary="读 PDF 某几页的文字层",
    params={"pages": {"type": "list[int]", "required": True, "desc": "..."}},
    returns={"pages": "list[{page, has_text, text, ...}]"},
    tags=("pdf", "read"),
)
def pdf_text_page(ctx, params):
    return {"pages": [...]}
```

- 成功：`{"ok": true, ...payload}`；失败：`{"ok": false, "error": "...", "needs_human": bool}`。
- 可预期失败抛 `BcaError(...)`；registry 统一包住，绝不把异常抛给 Agent。
- 所有输出必须 JSON-able、小、带证据定位（page / block_id / file / snippet）。

## 安全纪律

1. 写工具一律支持 `dry_run=true` 并返回 diff；
2. 真写前自动 `backup` 快照，`rollback` 可恢复；
3. 移除块必须先归档（`archive/removed_blocks_*.jsonl`），并写 reason + evidence；
4. 只读工具不改盘；写工具只碰 `structure.json` / `popo_blocks.json` / `epub/`；
5. 失败方向 = 不动作。

## 会话配置

`<run_dir>/bca_session.json` 示例：

```json
{"book": "baci", "pdf": "_regress/gold/baci/source.pdf"}
```

相对路径按 run_dir 解析；也可用 `--pdf` 或环境变量 `BCA_PDF` 覆盖。

## CLI 示例

```bash
.venv/Scripts/python.exe -m bca list
.venv/Scripts/python.exe -m bca describe popo_update
.venv/Scripts/python.exe -m bca call pdf_text_page \
    --workdir _regress/agent-runs/bca-live-001/baci \
    --args '{"pages": [251, 254]}'
```
