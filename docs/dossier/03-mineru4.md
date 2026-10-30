# 03 · MinerU 4.0.x 现状与适配评估

> 调查员：mineru｜日期：2026-10-17｜范围：MinerU 4.0.x 官方发布/云 API/本地部署 + 本仓库接入面
> 方法：联网探测（GitHub Releases API、PyPI JSON、mineru.net 公开端点、官方文档站，抓取日期均为 2026-10-17）＋本机只读检查（`_regress/mineru4/venv`、前次实验产物）＋代码静态阅读。
> 证据落盘：`_regress/mineru4/probe-2026-10-17/`（github_releases.json / pypi_*.json / v1_health.txt / doc_*.txt）。
> 标注：**事实**=可复现的抓取或代码；**推测**=未直接验证的推断。

## 0. 三个决策问题的答案（先给结论）

**a) 云端现在能不能用 4.0？——「半个」。**（事实）
云侧已经上线 4.0 风格的 **v1 API**（`https://mineru.net/api/v1/health` 200，`version:1.0.0`；`/v1/tiers`、`/v1/models`、`/v1/usage` 匿名可读），但**公开可见的解析档位只有 `standard` 一档**，模型是 `MinerU2.5-Pro-2605-1.2B`（`/v1/tiers` 实测，见 §3）。4.0 的 flash/basic/advanced 三档没有对公开接口开放；旧的公开文档 `https://mineru.net/apiManage/docs` 仍是 v4 接口、`model_version` 仍只列 `pipeline/vlm/MinerU-HTML`。所以：**4.0 的 API 形状端上来了，4.0 的档位系统没有全端上来。**

**b) 适配改动面与成本——中到大，且现在不该动主链路。**（事实+推测）
现仓库走的是 `mineru-open-sdk 0.2.5`（v4 接口，2026-04-10 后未更新）；4.0 走的是新的 `mineru 4.0.x` 包 + v1 API/CLI，两组包的顶层模块名都叫 `mineru`、**不能装进同一个 venv**（实测 4.0.5 的 `mineru` 模块没有 `MinerU` 类）。要接 4.0 需同时换 SDK、参数（`tier`）、轮询协议、`content_list` 契约与缓存键，Stage1 之后的 Stage2 依赖 `text_level/page_idx`，契约一变就要回归验证。保守估 2–3 人日只做「云 v1 同契约适配」，多格式输入面另算 1–2 周（推测，见 §6）。

**c) 现在动还是挂账？——挂账跟踪 + 做一次 1 天以内的「契约预研」，不立项。**（决策建议）
判定条件（全部满足才启动 L1 适配）：① 官方 API 文档出现 v1 解析或 `tier` 说明；② 带 token 的 `/api/v1/tiers` 出现 ≥2 档（basic+standard），`/v1/models` 返回版本化模型 ID；③ 拿一本有缓存的书做 A/B：v4(vlm) vs v1(standard) 的 content_list 块数/目录条目数不下降、`qc_book.py` 全绿、亲读 EPUB nav 通过；④ 单书成本与时长不劣于现状。任一不满足 → 继续挂账。

## 1. 4.0.x 版本时间线（事实）

来源：`GET https://api.github.com/repos/opendatalab/MinerU/releases`、`GET https://pypi.org/pypi/mineru/json`（均 2026-10-17 抓取）。

- **4.0.0 正式版：2026-09-16**（GitHub published_at 2026-09-16T12:31:52Z）；此前有 v4.0.0a1（2026-07-14）到 a6（2026-08-14）六个 alpha。
- 之后进入高频小版本：4.0.1(9/17)、4.0.2(9/17)、4.0.3(9/18)、4.0.4(9/19)、**4.0.5(9/20)**、4.0.6(9/22)、4.0.7(9/23)、4.0.8(9/27)、4.0.9(9/28)、4.0.10(9/29)、4.0.11(10/08)、**4.0.12(10/11，截至抓取日最新)**。
- PyPI `mineru` 最新 4.0.12（上传 2026-10-11T02:24）。而 **`mineru-open-sdk` 停在 0.2.5（2026-04-10T13:51）**，此后无新版——这是本仓库当前 SDK 与 4.0 脱节的最硬证据。
- 与我们最相关的时间点：本机 `_regress/mineru4/venv` 的 `mineru-4.0.5.dist-info` 创建于 **2026-09-21 10:51**，即 4.0.5 发布次日；前次实验是紧跟发布的验证，不是陈旧资料。

4.0 发布节奏（约每周 1–2 个 patch，4.0.11→4.0.12 仍在加 v1 端点）说明两点：**接口还在快速演进**，现在深接会吃版本漂移；**同时 4.0.5 之后本地能力已稳定可用**（我们已有整书产物）。

## 2. 4.0 的架构变化（事实，来自 4.0.5 包内 README/METADATA 与官方文档站）

1. **档位制取代 3.x 的 backend 选择**：`pipeline/vlm/hybrid` 三个后端名被 `flash/basic/standard/advanced` 四个质量档位取代；`standard` 默认，`advanced` 只在显式指定时使用。官方 migration 文档明确「不要用旧后端名推断新默认」（`https://opendatalab.github.io/MinerU/reference/migration_4/`）。
2. **原生多格式输入**：PDF、图片、DOC/DOCX、PPT/PPTX、XLS/XLSX、RTF、ODT/ODS/ODP、EPUB、OFD、HTML/MHTML、CSV/TSV；PDF/图片支持全部四档，其余格式走**本地 flash 原生解析**，纯文本直读（`mineru-4.0.5.dist-info/METADATA` 的 README 与 Agent Guide 段）。
3. **本地文档库 + 面向 Agent 的读取**：新增 `doclib`、locator（`doc:{id}/tier:{tier}/page:{n}/block:{n}`）、`parse/read/search/find/scan/watch/server/config/usage` 等 CLI 子命令；默认 `mineru parse` 只读前 10 页并按 locator 续读——**这是为 Agent 设计的行为，不是为批量整书转换设计的**。
4. **统一 SDK/API/服务**：V1 API（`/v1/health`、`/v1/usage`、`/v1/uploads`、`/v1/parse/jobs`、`/v1/tiers`、`/v1/models`；4.0.12 又加 `/v1/tasks`、`/v1/file_parse`）、自部署 API server、Router、WebUI。
5. **输出契约**：一个文档模型支持 9 种渲染目标：Markdown、HTML、LaTeX、DOCX、EPUB、PDF、Structured Content、Content List V1/V2。**注意 Content List V2 新增 `page_header/page_footer/page_number/page_aside_text/page_footnote` 等页级类型**（`mineru/types.py:197-223`）——这对本项目「页眉窜正文」恰好是利好，但也意味着旧 flat content_list 契约要重新对齐。
6. **本地引擎/硬件**（官方 tiers 页 + README）：base 包 = ONNX + llama.cpp（CPU 可跑），basic 档模型约 0.8GB、standard/advanced 约 2GB；`[torch]` 需 8GB+ RAM（GPU/MPS 推荐）；`[full]`（vLLM/LMDeploy/mlx）建议 16GB+ 内存、8GB+ 显存。本机（RTX 5070 Ti Laptop 12GB / 32GB RAM / Ultra 9 275HX）落在可跑区间。

## 3. 云 API 现状（本次调查最关键的一节）

### 3.1 旧公开面（v4）没有变（事实）

`https://mineru.net/apiManage/docs`（抓取 2026-10-17）仍描述 `/api/v4/extract/task`、`/api/v4/file-urls/batch` 以及免鉴权的 `/api/v1/agent/parse/url|file`（轻量接口）。关键参数 `model_version`：**三个选项 pipeline / vlm / MinerU-HTML，默认 pipeline**；非 HTML 文件在 pipeline/vlm 中二选一。限额：单文件 **≤200MB、≤200 页**，每账号每天 1000 页最高优先级额度；轻量 agent 接口 **≤10MB、≤20 页**。**文档全文没有 `tier` 字段，也没有 4.0 档位。** 也就是说，本仓库 `stage1_mineru.py` 现在依赖的契约仍是官方公开文档所承认的那一套。

### 3.2 新公开面（v1）已经在线，但只开了一档（事实）

直接对 mineru.net 发 GET（均为 2026-10-17，无 token 匿名）：

- `GET https://mineru.net/api/v1/health` → `200 {"status":"ok","version":"1.0.0","features":{"webhook":true,"output_formats":["markdown","middle_json","content_list","structured_content","zip","docx","latex","html"],"sources":["file_id","url"]}}`
- `GET https://mineru.net/api/v1/tiers` → `200`，**只有一条**：`{"id":"standard","description":"VLM-based high-accuracy parsing tier.","current_model":"MinerU2.5-Pro-2605-1.2B"}`
- `GET https://mineru.net/api/v1/models` → 同样只有 `MinerU2.5-Pro-2605-1.2B`（created 为占位值 1700000000，owned_by mineru）。
- `GET https://mineru.net/api/v1/usage` → `200`，`access_level:"anonymous"`；`limits: {max_pages_per_file:200, max_file_size_bytes:209715200, max_files_per_job:200, max_concurrent_jobs:500, max_file_retention_days:30}`。

**结论（事实层）**：云侧 v1 的「tier + 版本化模型 + job」框架是真的，且与 `mineru 4.0.5` 客户端代码对得上（`mineru/parser/api_client.py:104` `DEFAULT_API_URL="https://mineru.net/api"`，载荷 `{files, output_formats, tier, ocr_mode}`，见 :208-222；`/v1/usage` :165-175；`/v1/health` :234-247；`/v1/uploads` :307-331）。**但云侧目前只暴露 `standard` 一档**，没有 flash/basic/advanced；模型 ID 仍是 2.5-Pro-2605（与 4.0 的 standard 档模型同名）。

**推测（可信度中）**：云侧 standard 档的后端很可能已跑 4.0 代码（v1 端点、tier/model 命名与 4.0 文档一致，且 4.0.11 release notes 明确 `/v1/models` 返回随服务版本变化的虚拟模型 ID，而公网返回的是固定 2605 模型名——更像官方托管服务的产品化包装而非自部署版本号）。**但外部无法确认云侧软件版本**：`/v1/health` 的 `version:1.0.0` 是 API 版本，不是 MinerU 版本；没有 `/v1/version` 可查。

### 3.3 计费/限流（事实缺口）

匿名 `/v1/usage` 只给了上述硬限额，**未给价格/积分/付费档**；v4 文档给了「每天 1000 页最高优先级」的口径。带 token 的 `/v1/usage`、`/v1/tiers` 是否能看到更多档位，本次**未验证**（避免读取 .env 里的 token 发请求）。这是决策前必须补的一步（见 §7 未知点 U1）。

## 4. 本机现状（事实）

### 4.1 `_regress/mineru4/venv` 装的是什么

- **`mineru 4.0.5`**（PyPI 发行版，非 `mineru-open-sdk`），Python 3.13.7（`pyvenv.cfg` home=C:\Python313）。
- 关键依赖：`mineru-llama-cpp 0.1.2`、`mineru_vl_utils 2.0.5`、`onnxruntime`、`opencv-python 5.0.0.93`、`openai 2.54`、`pydantic 2.13.5`；入口 `mineru.exe`、`mineru-kit.exe`、`mineru-api.exe`、`mineru-openai-server.exe`、`mineru-router.exe`、`mineru-webui.exe`。
- 顶层模块名同为 `mineru`；实测 `import mineru; hasattr(mineru,"MinerU") == False`——**与仓库 .venv 里的 `mineru-open-sdk 0.2.5`（顶层也是 `mineru`，导出 `MinerU` 类）互斥**，同一环境装不下，只能分 venv / 子进程 / 换客户端。

### 4.2 前次实验留下的东西（没有笔记/日志）

目录里除 venv 外只有产物，**没有 README/日志/笔记**：`home/models/`（4.0 ONNX 小模型：Layout PP-DocLayoutV2 214MB、MFR PP-FormulaNet_plus-M 591MB、OCR PP-OCRv6、Table slanet-plus/unet；VLM 为 `MinerU2.5-Pro-2605-1.2B-GGUF`：Q8_0 531MB + mmproj 709MB）、`out_p1_30/`、`out_full/`、`out_std3/`（1.7k 字残片）、`page21_sample.png`。

产物里的自证：`out_p1_30/x/model_output.json` 的 `metadata.producer = {"name":"mineru","version":"4.0.5"}`，`extensions.mineru = {"tier":"basic","parse_mode":"ocr"}`，`pages` 仅 30 页（全书 `page_count:382`）；`out_full/x/` 同结构但 `pages:382`、`markdown.md` 611,902 字节（216,054 字符），mtime 11:19:30。`out_p1_30` mtime 10:58:34。**两次都是 `tier=basic`（ONNX 小模型，未用 VLM 档）**。

**整书耗时（事实+推测）**：ONNX 模型 10:55–10:56 下载完，VLM GGUF 11:02:20 下载完；basic 档整书产物 11:19:30 落盘 → **382 页 basic 档 ≤17 分钟**（推测实际 12–17 分钟；非正式计时）。这与 wiki/10 T10 的判据「几十分钟=极有价值」相符。**但 T10 要求的 VRAM 占用与 standard/VLM 档整书 wall time 都没测**——前次实验只完成了 basic 档、没留测量笔记，**T10 不能算完成**。

### 4.3 输出契约与旧缓存不兼容（事实）

前次产物只有 `model_output.json / middle_json.json / structured_content.json / markdown.md`，**没有 `*_content_list.json`**（4.0 的 content_list 需要显式 `output_formats` 请求）。middle_json 形态是 `pages[].blocks[]{type,bbox,content,level}`，块类型为 `doc_title/text/footer/...`。而本仓库 Stage1 缓存加载器 `pipeline.py:734 _load_stage1_cache()` 的命中条件是「`*.md` + `*content_list*.json` 同时存在」（:747-754）；Stage2 还依赖块上的 `page_idx`、部分回退逻辑依赖 `text_level`（`pipeline.py:766-787`）。**若直接切 4.0 产物，缓存发现与 Stage2 都会失配。**

## 5. 当前接入面与 4.0 的破坏点（代码证据）

现链路（事实）：

- `stage1_mineru.py:13` `from mineru import MinerU`（=mineru-open-sdk 的类）；`:191` `client = MinerU(MINERU_TOKEN)`；`:200-208` `client.extract(path, model=MINERU_MODEL, ocr=..., formula=..., table=..., language=..., timeout=...)`；`:229` 判定 `result.state == "done"`；`:278` 取 `result.content_list`；`:291-298` 存 `result.images`（bytes）；`:317-323` 落盘 `<work_dir>/mineru/{book}.md` 与 `{book}_content_list.json`。
- `config.py:72` `MINERU_MODEL` 默认 `"vlm"`；SDK 把它映射成 v4 的 `model_version`（`mineru/client.py:27-31`：pipeline/vlm/MinerU-HTML）。
- 分片：`stage1_mineru.py:46-49` `CHUNK_MAX_PAGES=200 / 150MB`，`:97-154` 双天花板切片；轮询超时 `_CloudTimeout` 上抛后对半拆（`:219-259`）——这是围绕 v4 的 200MB/200 页配额长出来的工程。
- SDK 端点（事实）：`_constants.py` v4=`https://mineru.net/api/v4`，flash agent=`https://mineru.net/api/v1/agent`；flash 免鉴权、≤10MB/≤20 页（`exceptions.py:54-67`）。

4.0 的破坏点（事实/推测）：

| 面 | 现状 | 4.0 下需要 |
|---|---|---|
| 客户端 | mineru-open-sdk 0.2.5（停更 2026-04-10） | `mineru>=4.0,<5` 的 `MinerUApiParser`/HTTP v1，或 CLI 子进程；**与旧 SDK 同模块名冲突** |
| 参数 | `model=pipeline/vlm/MinerU-HTML` | `tier=flash/basic/standard/advanced` + `ocr_mode` + `page_range` + `output_formats` |
| 轮询 | v4 `state: pending/running/done/failed` | v1 job `queued/running/completed/partial/failed/canceled`（`api_client.py:54`），要处理 `partial` |
| 产物 | flat content_list（依赖 page_idx/text_level）+ images | 9 种输出；Content List V1/V2；V2 页级类型；**必须显式请求 content_list** |
| 缓存 | `mineru/{book}.md + {book}_content_list.json` | 缓存键需加 `tier`（否则同书不同档互相覆盖）；`_load_stage1_cache` 要认新文件名 |
| 错误语义 | `err_code/err_msg` | 新 error code 表（quality_tier_unavailable / quota_exceeded / remote_not_allowed…） |

## 6. 多格式输入对 Stage1 的意义（对应 wiki/07 挂账）

wiki/07（2026-09-19 落档，FIXLOG 病例 051）的口径是：机会在「规则模式输入面从 PDF 扩到电子书/图片/文档」，前提是「中后段吃 markdown 契约不变，理论上只动 Stage1 入口与任务参数面」，前置依赖是 **① API 正式开放 ② 官方格式清单确认（哪些格式、是否同一端点、计费/限速）③ 再接法评估**。

本次查证结果：

- **4.0 本地/自部署的格式清单已确认**（§2 第 2 条），云侧的格式清单**未确认**：v4 文档只承认 HTML 走 `MinerU-HTML`；v1 `/health` 只暴露 `sources:[file_id,url]` 与输出格式，**没有 supported_formats**。所以前置②仍不成立。
- **原「只动 Stage1 入口」的判断过于乐观（推测，高可信）**：现有 Stage1 产物是「markdown + flat content_list（page_idx/text_level）+ images」，Stage2 的目录页码锚定、header/footer 收编、章范围都建立在「物理页」上（`pipeline.py:766-787` 的回退结构也按 `page_idx` 建章）。EPUB/DOCX/HTML 没有物理页码，`page_idx` 语义与印刷页码锚定都会退化——多格式要么映射成「伪页/块」的新适配器，要么走一条不依赖页码的 Stage2 分支。**这不是「只改入口」的改动量。**
- 与 wiki/10 T9 的口径冲突（事实）：T9 写「`MINERU_MODEL` 预留 tier 取值（flash/basic/standard/advanced）」。在现有 SDK 0.2.5 下**做不到**：`MINERU_MODEL` 被原样塞进 v4 请求的 `model_version`，填 `standard` 会被服务端当非法 model_version；而 SDK 的 `flash` 是免鉴权 agent 接口（10MB/20 页），与 4.0 的 flash 档同名不同物。**这条挂账需要改写口径**：tier 只能在切换到 4.0 客户端后才能用。

## 7. 适配成本与必须先验证的未知点

**未知点（按优先级）**

- **U1（阻塞决策）**：带 token 的 `/api/v1/tiers` 是否露出 basic/advanced、`/v1/usage` 是否给出付费档/配额。方法：登录账号调一次只读 GET（不传文档）。
- **U2（阻塞 L1）**：v1 解析 job 的端到端真实契约——`POST /v1/parse/jobs` 的载荷/输出、`content_list` 是 V1 还是 V2、是否保留 `text_level/page_idx`、`partial` 语义、匿名是否可提交。方法：1 页自制无敏感 PDF，走 upload→job→下载，成本≈0。
- **U3**：云侧 standard 档是否就是 4.0 代码（只能靠官方公告/版本号，外部不可证）。
- **U4（T10 必测）**：本机 standard/VLM 档整书 VRAM 峰值与 wall time；basic 档已实测（§4.2）。
- **U5**：多格式在云侧的可提交清单（需官方文档或实测）。

**成本估计（推测，供 Lead 决策）**：L0「探测+契约预研」0.5–1 天、零主链路改动（探针脚本、1 页 PDF 跑通 v1、产出契约对照表）；L1「云 v1 同契约适配」2–3 天（客户端替换、tier/cache/契约映射、2 本书回归+QC+亲读）；L2「多格式输入面」1–2 周（新适配器 + Stage2 页码语义分支 + 每种格式各 1 本回归）。**不建议跳过 L0 直接 L1。**

## 8. 冲突信息与置信度

| 冲突 | 各方口径 | 处理 |
|---|---|---|
| 云单文件页数上限 | 官方 v4 文档与 `/v1/usage` 均 **200 页**；仓库注释与 SDK 异常文档写 **600 页**（`stage1_mineru.py:46`、`mineru/exceptions.py:27-28`） | 以 200 为准（双源实测）；600 可能旧口径/付费档，本仓库按 200 分片，暂不受影响 |
| `flash` 语义 | 4.0 的 flash=最低质量解析档；SDK 0.2.5 的 flash=免鉴权 agent 接口（10MB/20 页） | 明确区分；T9 口径需改 |
| 「4.0 已可用」 | 本地 4.0.12 已发布且全档可用；云 v1 只有 standard 一档 | 分开表述，不能对用户说「云端已 4.0 全档」 |
| 云侧软件版本 | v1 端点/tier 命名像 4.0；但模型 ID 固定 2605、无版本号 | 标注「推测」，不写死 |

**置信度**：版本/发布时间线、云 v1 端点与匿名限额、本机 venv 与产物、代码接入面 = 高（直接抓取/只读实测）；云侧后端软件版本、计费 = 中/低（未获证据）；多格式对 Stage2 的影响 = 中高（基于页码语义的推理，未实跑）。

## 9. 证据清单（可复现）

- 版本/发布：`GET https://api.github.com/repos/opendatalab/MinerU/releases`；`GET https://pypi.org/pypi/mineru/json`；`GET https://pypi.org/pypi/mineru-open-sdk/json`（2026-10-17，原始 JSON 在 `_regress/mineru4/probe-2026-10-17/github_releases.json`、`pypi_*.json`）。
- 云 API：`GET https://mineru.net/api/v1/health`、`/api/v1/tiers`、`/api/v1/models`、`/api/v1/usage`（2026-10-17，匿名）；`https://mineru.net/apiManage/docs`（页面快照 `doc_apiManage_docs.txt`）。
- 官方文档：`https://opendatalab.github.io/MinerU/usage/tiers/`、`/reference/migration_4/`、`/reference/output_files/`、`/quick_start/`、`/usage/sdk_api/`（快照 `doc_*.txt`）。
- 本机：`_regress/mineru4/venv` 的 pip metadata；`_regress/mineru4/out_p1_30/x/*.json`、`out_full/x/*.json`（`metadata.producer.version=4.0.5`、`extensions.mineru.tier=basic`）。
- 代码：`stage1_mineru.py:13/46-49/191/200-208/229/278/317-323`；`config.py:72`；`pipeline.py:734-763/766-787`；.venv `mineru/_constants.py`、`mineru/client.py:27-31`、`mineru/exceptions.py:23-28/54-67`；4.0.5 `mineru/parser/api_client.py:54/104/165-175/208-222/234-247/307-331`、`mineru/types.py:101-140/197-223`。

**一句话给 Lead**：4.0 已发布到 4.0.12（2026-10-11），本地 4.0.5 我们整本 382 页 basic 档已跑通（≤17 分钟、产物契约已变）；云端 v1 API 框架已上线但**只开 standard 一档、旧 v4 面未变**，现 SDK 0.2.5 与 4.0 客户端包名互斥。建议：挂账 + 0.5–1 天契约预研，按 §0c 的四条件决定是否立项。
