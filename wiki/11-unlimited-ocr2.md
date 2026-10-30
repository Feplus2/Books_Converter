# 11 百度 Unlimited-OCR 2（文心）—— 调研与本地部署评估

> 日期：2026-10-27（模型发布当日；同日晚已接入云 API 引擎，见 §14）。状态：**云 API 引擎已实现并通过单测/GUI 验证；真书联调待 AK/SK**。
> 目的：回答四个问题——模型多大 / 质量与速度如何 / 是否真的"只能本地部署没有 API" / 一键本地部署可行吗。
> 口径：【事实】官方 README / config / 代码 / 可复现抓取；【官方口径】官方自称、未独立复现；【第三方】独立测评（当前几乎全部针对 v1）；【媒体】媒体转述；【推测】推断；【未证实】无直接证据。
> 本轮调查：Lead + deploy-scout（部署面）+ api-bench-scout（API/基准面）并行；来源清单见 §12。
> 阅读路径：只想看结论 → §0；能否接进本项目 → §7–§8；复核证据 → §3/§5/§12。

## 0. 一页结论

| 你问的 | 结论 |
|---|---|
| **模型尺寸** | **3.34B 总参数**（3,343,978,497，HF safetensors 元数据）。BF16 权重两片共 **6.59GiB**，HF 仓库合计 7.10GB（含推理代码/wheel/PDF/演示图）。MoE 结构：DeepSeek-V2 式 12 层解码器 + 64 路由专家（top-6）+2 共享专家、hidden 1280；视觉编码器 SAM-ViT-B + CLIP-L/14-224。单 token 激活参数约 1.1B（推算）。**MIT 许可**。 |
| **质量** | 官方自测：MPDocBench 84.6 / 自建 MarathonDocBench 77.1，均称 SOTA（**分数只在榜单图片里，正文无文字版；v2 尚无论文**）。第三方独立实测目前**全部是 v1**：长文档上限确实高、表格结构好，但有**复读、漏页、页分隔符不稳、竖排弱、标题层级弱（HeadingTEDS 60.1/48.2）**等已证失败模式。中文整书独立实测：**未找到**。 |
| **速度** | 官方：SR-SWA 单步解码比 Full Attention 快 **7×**、比 v1 R-SWA 快 **5.6×**（百页场景，自测）；官方 demo 3623 页 90 分钟 ≈ **1.5 s/页**（媒体转述，硬件未说明）。v2 消费卡实测：**未找到**（发布第 1 天）。v1 独立实测 5–41 s/页（卡与模式差异大）。 |
| **API** | **有，而且官方接口文档已写"基于最新文心 Unlimited-OCR 2"**。百度智能云 / AI 开放平台是**同一套**「文档解析（Unlimited-OCR）」异步接口（AK/SK → access_token；PDF ≤500 页；限时免费）。你听到的"只能本地部署"是 **2026-06-26 第三方测评（API 公测前 6 天）的过时结论**；官方 7/2 已开公测。**结论恰好相反：在 Windows 上，API 很容易，本地部署才是难的。** |
| **一键本地部署** | **有条件可行，但不建议做成"内置权重的一键包"**。官方首选推理栈（定制 SGLang wheel）实质 **Linux-only**；Windows 只能 WSL2/Docker（需 Win11 + NVIDIA 驱动 + GPU 直通 + 10GB+ 磁盘）。权重 6.7GB + CUDA 运行时 ≈10GB，现有 61MB 的 PyInstaller sidecar 承载不了。可行形态 = **薄客户端 + 独立运行时 + 首启下载权重**（可选组件，而非默认安装）。 |

**一句话建议**：本轮**记录、挂账观察，不立项实现**。若近期就要动，最便宜的一步是"云 API 适配"（约 1–2 人日，§7.2）；本地引擎等三件事任一发生再评估：① v2 出现 Windows / Transformers 跑通记录；② 出现独立的中文整书实测；③ 官方出 Docker 镜像 / 量化 / Windows 发行版。"内置权重的一键安装包"不建议做（§8）。

## 1. 发布事实

- **v2 发布：2026-10-27**（GitHub/HF 建仓 2026-10-26）。官方英文名 *Unlimited OCR Works 2*，中文"文心 Unlimited OCR 2"；口号 *From Long- to Unlimited-Horizon Parsing*。
- **v1 发布：2026-06-22**（同日 arXiv 2606.23050、ModelScope 上线、HF Space demo；6/28 支持 vLLM；7/3 上线百度云；7/21 支持 ms-swift 训练）。v1 是 R-SWA（Reference Sliding Window Attention），32K 上下文、一次几十页；v2 换成 SR-SWA（Sparse Reference Sliding Window Attention），宣称"任意页数"。
- **仓库**：GitHub [baidu/Unlimited-OCR](https://github.com/baidu/Unlimited-OCR)（v2 在 main，v1 在分支 UnlimitedOCR1.0）；HF [baidu/Unlimited-OCR-2](https://huggingface.co/baidu/Unlimited-OCR-2)；ModelScope **只有 v1**（PaddlePaddle/Unlimited-OCR），v2 未上架；HF Space demo 为 v1。
- **许可**：GitHub LICENSE 原文 "Copyright (c) 2026 Baidu"，MIT；HF card 标记 license: mit。【事实】
- **媒体口径**（【媒体】，未独立核实）：一次解析《哈利·波特》全系列 7 部 3600+ 页；MPDocBench 84.6 / MarathonDocBench 77.1，领先 Qwen 3.8-Max、Gemini-3.8-Flash、GLM-5.3-Flash、DeepSeek-4.1-Flash 等；11 月 12 日百度世界 2026 大会进一步展示。v1 累计 HF 下载 1000 万、GitHub 2.85 万星、LeCun 转发。
- **v2 没有新论文**：arXiv 2606.23050 是 v1 技术报告（R-SWA、32K、数十页）；v2 的 SR-SWA 细节目前只有 README 与发布稿。

## 2. 模型尺寸与架构（事实 + 推算）

### 2.1 尺寸

| 项 | 值 | 来源 |
|---|---|---|
| 总参数 | 3,343,978,497（BF16 3,343,978,240 + I64 257） | HF safetensors 元数据 / API |
| 权重体积 | 2 个 safetensors 分片，合计 6.59GiB | HF 文件（model-00001/00002-of-00002） |
| 仓库总体积 | 7,102,782,199 B ≈ 7.10GB（含 wheel、Unlimited-OCR-2.pdf、演示图） | HF API usedStorage |
| 精度 | 官方只发 BF16；无官方 FP8 / INT4 / AWQ | HF 文件树 |
| 加载要求 | 必须 `trust_remote_code=True`（自带 modeling 代码） | README / config auto_map |
| 许可 | MIT（权重可再分发，需附版权与许可声明） | GitHub LICENSE / HF |

### 2.2 架构（config.json）

- 顶层：`model_type: unlimited-ocr`，`architectures: UnlimitedOCRForCausalLM`；`hidden_size: 1280`，`intermediate_size: 6848`，`max_position_embeddings: 131072`，`ring_window: 128`。
- 语言模型（language_config）：**12 层**、`n_routed_experts: 64`、`n_shared_experts: 2`、`num_experts_per_tok: 6`、`moe_intermediate_size: 896`、`vocab_size: 129280`；RoPE 用 YaRN（factor 4，原 32768）；`sliding_window_size: 128`。这是 DeepSeek-OCR 同源的 V2 式 MoE 解码器。
- 视觉：`deepencoder` 由 SAM-ViT-B（`build_sam_vit_b`）+ CLIP-L/14-224（`build_clip_l`）组成；候选分辨率 [[1024,1024]]；`global_view_pos: head`。
- **参数量拆解（推测）**：视觉 ≈0.4B、LLM ≈2.9B、单 token 激活 ≈1.1B。注意 vLLM 旧 recipe 写的是 "dense 3B"，与 config 的 MoE 结构矛盾——以 config 为准。
- **"3B" 成立**：媒体/评测文章说"约 3B"与 3.34B 总参数一致。

### 2.3 v2 改了什么

- **SR-SWA**：把 text↔visual attention 从"全序列"压缩到一组**固定大小的 working references**（README 举例 512 tokens）；Page Gate 先把每个 query 的视觉参考范围缩到相关页，再用得分最高的 visual token buckets 捕捉长距依赖。效果是**单步解码延迟与显存占用基本不随文档长度增长**（官方口径）。
- **Unlimited-Horizon Decoding**：配合 SR-SWA 在有限上下文窗口内做"无限页数"解析；v1 的 R-SWA 已是恒定 KV cache，v2 进一步省掉冗余视觉计算。
- **注意"无限"的工程含义**：模型 config 的位置编码仍是 131072；官方 `infer.py` 把服务端 `max_model_len` 设为 **MPDocBench 131072 / MarathonDocBench 786432**，靠 SGLang 的 **page-window 调度**（默认 10 页/窗，复用上一窗 KV 尾）实现 300–400 页单请求。"任意页数"是**服务层窗口机制**，不是单次 attention 真的无界。

## 3. 质量证据

### 3.1 官方榜单（数字只存在于 README 的 leaderboard.png；正文无文字表）

Overall（实心 = MPDocBench 数十页；斜纹 = MarathonDocBench 百页级）：

| 模型 | MPDocBench | MarathonDocBench |
|---|---|---|
| **Unlimited-OCR 2** | **84.6** | **77.1** |
| Qwen3.8-Max | 78.3 | 22.9 |
| Qwen-3.8-Flash-Next | 77.4 | 27.8 |
| Gemini-3.8-Flash | 76.2 | 28.6 |
| Gemini-3.1-Pro Preview | 71.8 | 27.0 |
| GLM-5.3-Flash | 68.0 | 7.5 |
| DeepSeek-4.1-Flash | 66.2 | 12.3 |
| MiniMax-M3 | 62.6 | 18.0 |
| Unlimited-OCR（v1） | 61.9 | 0.0 |
| Kimi-K3 | 60.8 | 33.7 |

分项（v2，MPDocBench / Marathon）：T-Text 90.0/87.7、T-Table 89.5/71.1、Text 94.8/89.6、Formula 89.4/87.9、Table 87.8/82.2、Figure 72.9/71.8、ReadOrder 92.3/85.3、**Heading 60.1/48.2（最弱项）**。图注 "+6.3 on MPDocBench / +43.3 on MarathonDocBench" 为相对最佳竞品的差值。

### 3.2 基准来源与口径（重要）

- **MPDocBench-Parse**：第三方基准（中科大 + 阿里通义，[arXiv 2605.22100](https://arxiv.org/abs/2605.22100)，2026-05-21）。433 份文档 / 3246 页 / 15 类 / 中英，文档级端到端，8 项指标（Text、T-Text、Table、T-Table、Formula、Heading、Figure、ReadOrder）。**84.6 是百度按该协议自跑**，不是官方榜单复现。
- **MarathonDocBench**：**百度自建**（HF [datasets/baidu/MarathonDocBench](https://huggingface.co/datasets/baidu/MarathonDocBench)，2026-10-26 建）。100 份文档、100–300 页、约 1.8 万页 / 20.5 万标注元素、中英混合、跨页结构密集；数据集 Apache-2.0；Overall = 8 项均值。榜上所有竞品分数均为**官方自测**。
- **缺 OmniDocBench / olmOCR-Bench 文字成绩**：v1 官方曾报 OmniDocBench 93.92%（v1.6），v2 只有榜单图，无文字成绩。【未证实】
- 结论：**v2 的"第一"目前只有官方口径**；独立复现要等社区。考虑到发布仅 1 天，这正常，但不能当决策依据。

### 3.3 第三方实测（注意：全部是 v1）

- omkamal（4090，[链接](https://omkamal.github.io/articles/unlimited-ocr/unlimited-ocr.html)）：14 页论文 ≈5s/页；39 页阿拉伯扫描出现 **2 页复读（跑到约 3.1 万 token）**、10/39 页混入 CJK 杂字；切 `image_mode=base` 可止损。
- Qiita（2026-07-07，[链接](https://qiita.com/kloysova/items/2612a78101fd7e4ef518)）：4 页日文 PDF 24.4s（同机 MinerU 8.9s）；HTML 表格结构好；**图表数值 0/100**；英文分词错误。
- Medium「OCR Showdown」（[daily.dev 镜像](https://daily.dev/posts/ocr-showdown-evaluating-three-ocr-models-ch9qm0xde)）：历史拉丁文 CER 0.2987（幻觉字符）、竖排日文弱、单页 35–41s、显存 7.2–10.1GB。
- **GitHub issue（已核 exact title/date）**：
  - [#107](https://github.com/baidu/Unlimited-OCR/issues/107) *Inconsistent Page Separator Extraction During Multi-Page OCR Inference*（2026-10-18，open）→ 多页 `<PAGE>` 分隔不稳，vLLM 更明显，**页码错位**；
  - [#100](https://github.com/baidu/Unlimited-OCR/issues/100) *model is 8-19x slower than Tesseract per page*（2026-09-28，open，T4）；
  - [#82](https://github.com/baidu/Unlimited-OCR/issues/82) *Output texts keeps on repeating infinitely*（llama.cpp / Ubuntu，2026-07-25）；
  - [#81](https://github.com/baidu/Unlimited-OCR/issues/81) *CPU works after removing hardcoded .cuda(); MPS crashes*（2026-07-23）→ **代码硬编码 `.cuda()`**；
  - [#99](https://github.com/baidu/Unlimited-OCR/issues/99) GGUF / Intel Arc Vulkan 路径（文档请求，已有社区跑通）；
  - [#113](https://github.com/baidu/Unlimited-OCR/issues/113) *critical security issue*（2026-10-26，open）→ 定制 SGLang wheel 的 logit processor 走 `dill.loads`，**有 RCE 面**。
- 中文整书独立实测：**未找到**。整书数据只有官方/媒体 demo（3623 页 90 分钟、5026 页四大名著、300 页账本 0 漏项），不能作为独立证据。

### 3.4 对"书籍解析"这个场景的启示

**强项**（相对现有 Stage 1 云引擎）：
- 长文档一次性读、跨页上下文；对**跨页表格/跨页段落**有原生 `cross_*` / `append_*` / `<MERGE>` 标记（本书库 Stage 2 的 `_rule_table_merge` 恰是弱项，todo T3 还挂着）；
- 块级 bbox（0–1000）+ 版面标签（header/footer/page_number/aside_text/page_footnote/equation…），**和本项目 content_list 契约天然接近**（§7）；
- 阅读顺序与表格 HTML（含 colspan/rowspan）质量好；图注/图脚注有独立标签。

**弱项/风险**：
- **标题层级最弱**（HeadingTEDS 60.1/48.2）——但本项目 Stage 2 本来就以印刷目录为结构真值、正文标题为噪声候选，层级重建是规则层的强项，这点未必是硬伤；
- 页眉页脚/页码会以标签形式出现，需要映射后交给 Stage 2 元数据逻辑（本项目已有页眉泄漏病例 005/028 的教训）；
- 竖排、古籍、超宽表、图表数值读取的失败模式（v1 已证，v2 未验证是否改善）；
- **复读/页分隔不稳**（#82/#107）会直接破坏 page_idx 对齐——对"目录页码锚定"是致命类缺陷，必须兜底（页数校验 + 失败重跑 + 与 PDF 页数对账）。
- 没有专门的 TOC 标签：目录页大概率是 `text/title` 块，仍需 Stage 2 规则识别（【推测】，待实测）。

## 4. 速度

- **官方口径**：百页文档单步解码 SR-SWA vs Full Attention **7×**、vs v1 R-SWA **5.6×**；单步延迟/显存"几乎不随文档长度增长"。【官方口径/媒体转述】
- **官方 demo**：3623 页 90 分钟 ≈ **1.5 s/页**（媒体转述，硬件未说明，大概率 A800 + 批处理）。【媒体，未证实】
- **v1 独立实测**（供参考，v2 未验证）：
  - 4090-24G + SGLang：约 20GB 显存（含 11.8GB KV），8 并发 ~845 tok/s，base 模式 ~5s/页；
  - T4：14.6–30.9s/页（#100）；
  - Qiita：4 页 PDF 24.4s（≈6s/页）；
  - Medium：单页 35–41s；
  - Windows 便携包（RTX 4060 8G）：gundam 6.6s/张；CPU：单页数十秒~550s。
- **v2 消费卡实测：未找到**（发布第 1 天）。
- 对本书库的量级感觉（【推测】）：300 页书，1.5s/页≈7.5 分钟；5s/页≈25 分钟；15s/页≈75 分钟。与现有 MinerU 云（按页计费、分钟级）相比，本地单卡吞吐是另一个量级的问题，需实测。

## 5. API 可用性（重点纠正）

### 5.1 事实：托管 API 存在，且文档已写 v2

- 官方文档 [cloud.baidu.com/doc/OCR/s/fmr1p39gb](https://cloud.baidu.com/doc/OCR/s/fmr1p39gb)「文档解析（Unlimited-OCR）」——百度智能云与百度 AI 开放平台**同一套服务**（接口域名就是 `aip.baidubce.com`），产品页 [ai.baidu.com/tech/ocr/doc_parser](https://ai.baidu.com/tech/ocr/doc_parser) 称"同步接入 Unlimited OCR 最新模型"。【官方文档】
- 接口形态（文档抓取，2026-10-27；该页为 JS 渲染，以下为文档正文）【事实】：
  - 异步任务：提交 `POST https://aip.baidubce.com/rest/2.0/brain/online/v2/unlimited-ocr-parser/task`，轮询 `/task/query`；AK/SK 换 access_token；
  - 限制：PDF ≤500 页（file_url ≤100MB / base64 ≤50MB），图片 ≤10MB；提交 QPS 2、查询 QPS 5；
  - 免费：**限时免费**（个人实名 200 页、企业 1000 页额度；以文档为准）；
  - 返回：整份 `markdown_url` + `parse_result_url`（JSON 存 BOS，30 天有效）。
  - 计费：**没有 Unlimited 专属单价**；产品价格页上的 0.03–0.09 元/页、9 元/千页是"文档解析标准版 / PaddleOCR-VL"产品线，不是 Unlimited。【事实】
- **"v2 已上线"是文档单方口径**：接口文档开头写"基于最新文心 Unlimited-OCR 2"，但"功能发布记录"末条仍是 2026-07-16、无 10/27 条目，接口无版本参数、无价格表。要当事实用，需先用一次真实调用核对输出质量/页数。【未证实但强线索】

### 5.2 第三方佐证

- [pdf-craft 的 OCR_BACKENDS 文档](https://github.com/oomol-lab/pdf-craft/blob/main/docs/zh-CN/OCR_BACKENDS.md) 提供 `UnlimitedOCRVendorConfig(ak, sk, base_url=https://aip.baidubce.com, poll_interval_seconds=2)`——说明社区早已按 AK/SK 调这套 API。【事实】
- 国际开发者需中国手机号+实名，或用转售服务。【第三方】

### 5.3 "只能本地部署"的出处

- 2026-06-26（v1 发布后第 4 天、API 公测前）第三方 SEO 测评标注 *Managed API ❌ Self-host only*——这是"只能本地部署、没有 API"说法最可能的源头。【调研员查证】
- 官方 **2026-07-02 公测**（AI 开放平台功能发布记录），7/3 README 增加百度云链接。所以该说法 **在 7 月就已过时**，10/27 v2 发布稿也重申"同步上线百度智能云平台和百度 AI 开放平台"。【事实】
- ⚠️ 给用户的表述建议：不要再写"百度不给 API"。准确说法是"**开源权重 + 托管 API 并存；API 有 500 页/任务上限、限时免费、需实名**"。

### 5.4 对 Books_Converter 的含义

- 云 API 是**最省事的接入形态**：异步任务 + 每页结构化 JSON，不需要 GPU、不需要模型运行时；缺点是 500 页/任务（整书要切）、上传书稿的隐私、百度账号/实名/AK-SK 门槛、限时免费随时可能收费。
- 返回的 JSON 已含每页 `markdown/text/layouts(position/polygon/type)/tables(html, merge_table begin-end)/images`——结构化程度**高于本地模型原始 DSL**，对 Stage 2 更友好。

## 6. 输出格式（本地 vs 托管）

### 6.1 本地模型：不是 Markdown，是自定义块 DSL

官方后处理脚本 `utils/process_unlimitedOCR2.py` 开头明说 *"Unlimited OCR 2 does NOT emit Markdown"*，原始输出形如（缩进代码块）：

    <PAGE><BLOCK>title<LEVEL1>[x1,y1,x2,y2]<FORK>标题文字
    <BLOCK>text[x1,y1,x2,y2]<FORK>正文……
    <PAGE><BLOCK>cross_table[bbox]<FORK><table>……</table>

要点【事实】：
- $PAGE 分隔页；**保留空页**（下游转换时不合并，避免页码平移）；
- $BLOCK 后跟 label（text / title / header / footer / page_number / image / figure / chart / seal / table / image_caption / image_footnote / page_footnote / equation / ref_text / aside_text / algorithm），可带 $LEVELn 与 bbox（0–1000 千分位）；
- $FORK 分隔"块声明"与"内容"；$MERGE 表示同页分栏合并；
- 跨页续接用 `cross_*` / `append_*` 前缀 + 并查集分组（脚本里约 250 行解析/合并/渲染逻辑，MIT 可借鉴）；
- 图片块只给 bbox + 占位，**裁剪要自己做**（脚本输出 `![](pageN_x1_y1_x2_y2.jpg)` 由下游按坐标裁）；
- 官方 `infer.py` 的采样配置：temperature 0、`skip_special_tokens=False`、no-repeat n-gram logit processor（ngram 35）、gundam（动态切块）默认、多页 prompt = `<PAGE><image>` × n + "Multi page parsing."。

### 6.2 托管 API：整份 Markdown + 逐页 JSON

- `markdown_url`：整本书的 Markdown；
- `parse_result_url`：JSON（BOS，30 天），每页含 markdown/text/layouts（position/polygon/type）/tables（html、merge_table begin-end）/images（data_url）。
- 对本项目：**layout type + bbox polygon + 表格合并标记齐备**，理论上比本地 DSL 更容易映射 content_list；但 500 页限制意味着 >500 页的书要在切分点丢跨页上下文。


## 7. 接进 Books_Converter 的工程量

### 7.1 现有接入面（代码级）

| 位置 | 现状 | 新增引擎要做什么 |
|---|---|---|
| `ocr_provider.py:6-15` | 契约：`parse() -> {content_list, images_dir, markdown}`，落盘 `<work_dir>/<engine>/{stem}_content_list.json / {stem}.md / images/` | 实现 `OcrProvider` 协议 |
| `ocr_provider.py:27-44` | 协议定义（无状态、可重复实例化） | 新类 + `parse()` |
| `ocr_provider.py:57-61` | `_BUILTIN = {mineru, paddleocr, vlm}` 懒加载表 | 加 `("unlimited_ocr", ("stage1_unlimited_ocr", "UnlimitedOcrProvider"))` |
| `pipeline.py:131-136` | `--engine` choices = `provider_names()` | 自动获得新选项 |
| `pipeline.py:303-308` | `get_provider(engine).parse(...)` + progress 回调 | 实现进度回调 |
| `pipeline.py:89-104` | 各引擎 Stage 1 时长估算（mineru/paddleocr/vlm 系数） | 加新引擎系数 |
| `pipeline.py:338-342` | `engine == "vlm"` 走 stage2_vlm，其余走 Hybrid | 新引擎**默认走 Hybrid**（复用锚点系统） |
| `pipeline.py:720-734` | `_save_stage1_metadata` / `_load_stage1_cache(work_dir, engine)` | 无需改动（自动按引擎缓存） |
| `config.py:56` | `OCR_PROVIDER = env("OCR_PROVIDER", "mineru")` | 增加默认值/设置项 |
| `stage1_layout.py:6-8` | **bbox 是契约必需字段**（0–1000 千分位） | 映射时保留 bbox（Unlimited 原生有） |
| `popo/convert.py:65-67` | 无 bbox / 无 page_idx 的块被**直接丢弃** | 必须保证每块都有 bbox 与 page_idx |
| `gui/src/pages/Convert.tsx:211-227` | ruleEngine 选项只有 mineru / paddleocr，且按 token 是否填写置灰 | 加引擎选项 + 可用性检查（GPU/运行时） |
| `gui/src/pages/Settings.tsx` | 目前是 MinerU / PaddleOCR token 输入 | 新增"本地引擎"设置区（路径/端口/安装状态/下载进度） |
| `books_converter_cli.spec` | sidecar 为 PyInstaller onefile，`excludes` 显式排除 torch/transformers | **本地引擎不能塞进现有 sidecar**（§8） |

### 7.2 两种接入形态与工作量（推测）

**A. 云 API 引擎（unlimited_ocr_api）—— 约 1–2 人日 + 回归**
- 复用 `stage1_paddleocr.py` 的"异步任务 + 轮询 + 分片 + page_idx 偏移"骨架；
- 新增 JSON→content_list 映射（layouts 的 type/polygon 已有）；
- 超过 500 页切分；设置页加 AK/SK；进度与失败重试；新单测（映射、分片偏移、错误语义）。
- 无 GPU、无运行时、无安装包膨胀。**建议先做这个做 A/B 评估，而不是直接上本地引擎。**

**B. 本地引擎（unlimited_ocr_local）—— 约 3–5 人日 + 打包/回归，另加运行时安装器**
- 新 `stage1_unlimited_ocr.py`（估计 350–450 行）：PyMuPDF 逐页渲染 → 调 SGLang OpenAI 兼容接口（或 Transformers）→ 解析 DSL → 映射 content_list → 按 bbox 裁剪图片 → 分块/页码偏移 → 进度/元数据；
- 解析器可借鉴官方 `process_unlimitedOCR2.py`（MIT，保留版权声明），但要补"跨页续接 → content_list"与"图注绑定"（可复用 `stage1_layout._bind_figure_captions` 的标签词汇：figure_title/table_title）；
- 运行时：WSL2/Docker 里跑定制 SGLang（首选），或 Windows 便携 Python3.10+torch2.13（未验证）；
- GUI：安装状态检测、模型目录、端口、首次下载（6.7GB）、显存检查、失败引导；
- 单测：DSL 解析 golden case（空页/跨页表/图注/脚注/页眉），真书回归按 AGENTS 强制链。

### 7.3 标签映射草案（本地 DSL → content_list）

| Unlimited-OCR label | content_list 字段 | 备注 |
|---|---|---|
| title + LEVELn | `text` + `text_level` | LEVEL 语义需实测校准（本项目 text_level 从 1 起） |
| text / ref_text / algorithm | `text` | ref_text 若为参考文献可保留 text |
| header / footer / page_number / aside_text | 同名 type | Stage 2 元数据会读文本；不要直接丢 |
| page_footnote | `page_footnote` | 本项目脚注链的关键输入 |
| equation | `equation` | 文本即 LaTeX |
| image / figure / chart / seal | `image` + `img_path` | 按 bbox 从渲染页裁剪 |
| image_caption / image_footnote | `image_caption`（或 `figure_title` 再绑定） | 复用 `_bind_figure_captions` |
| table / append_table / cross_table | `table_body`（HTML） | 跨页合并可交给模型侧或 Stage 2 |
| MERGE / 分栏 | 阅读顺序合并 | 解析器处理 |

### 7.4 风险与"失败方向 = 不动作"

- 渲染/裁剪失败 → 图片块降级为文字占位（不丢内容），与 `stage1_vlm` 同样思路；
- 页数/页序对账：`<PAGE>` 数量必须等于输入页数，否则整块失败并报错（#107 的教训）；
- 复读/截断检测：输出 token 数异常、重复 n-gram 检测；失败页留空记录，由 QC 连续页覆盖兜底（stage1_vlm 已有先例）；
- 本地运行时崩溃/端口不通 → Stage 1 明确失败，不产出半成品缓存（与 pipeline 现有错误语义一致）。

### 7.5 验收（沿用 AGENTS.md 强制验证链）

- 新单测进 `tests/`（DSL 解析、映射、分片偏移、图注绑定）；
- 真书至少 2 本（中文有印刷目录 + 英文无目录），`--skip-mineru` 复用缓存对比；
- `qc_book.py` 全绿之外**必须亲读产物**（nav 层级、章首归属、垃圾条目）；
- 与 MinerU / PaddleOCR 同书 A/B：块数、目录条目数、脚注链数、表格良构率、耗时、显存。

## 8. 一键本地部署可行性分级

| 形态 | 用户要做什么 | 体积/门槛 | 现状判定 |
|---|---|---|---|
| **A. 云 API**（推荐先做） | 注册百度智能云 → 实名 → 拿 AK/SK → 填设置 | 0 下载；无 GPU；书稿上传云端 | **现在可用**（v2 待真实调用核对） |
| **B. WSL2/Docker + SGLang**（官方路径） | 装 WSL2/Docker、NVIDIA 驱动、GPU 直通、.wslconfig；拉镜像/装 wheel；首启下载 6.7GB | 10GB+ 磁盘；需 NVIDIA GPU；Win11 | 官方 Linux 栈，Windows 需 WSL2；24G 卡跑 300–400 页**未验证** |
| **C. Windows 原生 Transformers** | 便携 Python3.10 + torch2.13 + triton-windows；自备模型 | 6.7GB + CUDA；显存门槛未明 | **未证实**：代码硬编码 `.cuda()`（#81）、CUDA 路径依赖 Triton、无 no-repeat logit processor、131K 上下文（24G 推算 100–200 页） |
| **D. 内置权重一键安装包** | 双击安装 | 安装包 10GB+；需 NVIDIA GPU | **不建议**：现有 sidecar 61MB/Py3.13/排除 torch；运行时与权重都进包，构建/更新/分发成本高 |

其他约束：
- **许可**：权重 MIT，可随包分发（附版权+许可声明）；定制 SGLang wheel 为 Apache-2.0，需 NOTICE。【事实】
- **安全**：#113 指出定制 wheel 的 logit processor 走 `dill.loads`，有 RCE 面——本地服务必须只绑 `127.0.0.1`、只接可信调用，并固定 wheel commit。
- **用户群现实**：Books_Converter 的用户是 Windows 普通用户，多数没有 NVIDIA 显卡。"一键本地"只能覆盖少数有卡用户；对多数人，本地部署=不可用。
- **可借鉴模式**：MinerU 官方 PC 客户端（拖拽即用 + 云 API 兜底）、Ollama（原生安装器 + 按需下载 GGUF）、PaddleOCR-VL（Docker Compose 一键服务化）。共同点是**薄客户端 + 独立运行时 + 按需下载**，而不是把权重塞进主安装包。


## 9. 如果要做：T0–T2 预研与决策门（建议，非承诺）

**T0（0.5–1 天）本地质量/速度实测**：一台 24GB 卡（或 A800）+ WSL2/Docker，按官方 SGLang 起服务；跑两本书（中文有印刷目录、英文无目录；先复制到 `_regress/`，遵守书库隔离），量：显存峰值、总时长、`<PAGE>` 数 vs PDF 页数、目录页/脚注/表格/跨页表质量；与 MinerU/PaddleOCR 的 content_list 做块覆盖对比。

**T1（0.5–1 天）云 API 实测**：用真实 AK/SK 调一次「文档解析（Unlimited-OCR）」，拿一本 300 页书跑通映射到 content_list，核对返回 JSON 是否含 v2 的跨页标记/表格合并；记录成本与限额。**这一步同时验证"v2 已上线"到底是不是文档口径。**

**T2（0.5 天，仅在必须原生 Windows 时）**：Windows + triton-windows + 打补丁去掉硬编码 `.cuda()`，验证能否跑通、复读行为、显存上限。

**决策门（全部满足才立项）**：
1. T1 证实托管 API 确为 v2 且书籍质量 ≥ 现有 MinerU/PaddleOCR（块覆盖、目录、脚注、表格不劣化）；
2. 若做本地：T0 在 24GB 卡上 300 页书可跑、页序稳定、速度可接受；
3. 独立第三方出现中文整书正面证据；
4. 有明确的用户需求信号（隐私/离线/成本），而不只是"技术很酷"。

## 10. 结论

1. **模型本身值得关注**：3.34B/MIT、长文档能力是当前开源 OCR 的上限区间，输出格式（块级 bbox + 版面标签 + 跨页合并标记）和本项目契约意外地契合。
2. **但 v2 是"发布第 1 天"的技术**：官方自测 SOTA、独立证据为零（全是 v1）、Windows/消费卡/量化生态为零。
3. **API 是真实存在且免费的（限时）**，"只能本地部署"是过时信息；如果只是想试效果，云 API 是最低成本的路径。
4. **"给用户一键部署到本地"在 Windows 上不是一键，是十步**：WSL2/Docker + 驱动 + 10GB 磁盘 + NVIDIA 卡 + 首启 6.7GB 下载。产品上应定位为"高级可选组件"，而不是默认安装。
5. **本轮建议：记录 + 挂账观察，不立项实现**。等 ① v2 独立评测（尤其中文书）② Windows/量化生态 ③ 官方 API 定价正式化，三者出现再评估。

## 11. 未证实清单

- v2 在消费卡（4090/3090/4060Ti）上的显存下限与速度；
- v2 在 Windows 原生 / WSL2 的实际跑通记录；
- v2 的 GGUF / llama.cpp / MLX / INT4/FP8 量化（现有社区版本全部对应 v1）；
- ModelScope v2、官方 v2 Docker 镜像、官方 v2 vLLM recipe；
- 托管 API 返回的到底是不是 Unlimited-OCR 2 权重（文档口径 vs 发布记录滞后）；
- 官方 3623 页/90 分钟的硬件、批处理与并发条件；
- v1 "HF 1000 万下载 / 2.85 万星 / LeCun 转发"（媒体口径）；
- 中文整书、竖排/古籍、数学书公式在 v2 上的失效模式（v1 的失败模式是否改善）。

## 12. 来源清单

**官方**
- GitHub：<https://github.com/baidu/Unlimited-OCR>（README、infer.py、utils/process_unlimitedOCR2.py、wheel/sglang-0.5.20.dev10+g8d62f5fb9c-py3-none-any.whl、LICENSE）
- HF 模型卡：<https://huggingface.co/baidu/Unlimited-OCR-2>；config.json / safetensors 元数据
- HF 数据集：<https://huggingface.co/datasets/baidu/MarathonDocBench>
- v1 论文：<https://arxiv.org/abs/2606.23050>（2026-06-22，R-SWA、32K）
- MPDocBench-Parse：<https://arxiv.org/abs/2605.22100>（第三方基准）
- 百度智能云文档「文档解析（Unlimited-OCR）」：<https://cloud.baidu.com/doc/OCR/s/fmr1p39gb>；正文数据源（便于复核）：<https://bce.bdstatic.com/p3m/bce-doc/online/OCR/doc/OCR/s/page-data/fmr1p39gb/page-data.json>
- 百度 AI 开放平台产品页：<https://ai.baidu.com/tech/ocr/doc_parser>；企业服务新闻：<https://ai.baidu.com/support/news?action=detail&id=3274>
- HF Space demo：<https://huggingface.co/spaces/baidu/Unlimited-OCR>；ModelScope v1：<https://modelscope.cn/models/PaddlePaddle/Unlimited-OCR>
- vLLM v1 recipe：<https://recipes.vllm.ai/baidu/Unlimited-OCR>；SGLang v1 cookbook：<https://docs.sglang.io/cookbook/autoregressive/Baidu/Unlimited-OCR>；SGLang 安装文档：<https://docs.sglang.io/docs/get-started/install>

**第三方**
- explainx.ai：<https://explainx.ai/blog/baidu-unlimited-ocr-2-sr-swa-3b-mit-hundred-page-document-parsing-how-to-run-2026>（3B/MIT、口径批评）
- pdf-craft OCR_BACKENDS：<https://github.com/oomol-lab/pdf-craft/blob/main/docs/zh-CN/OCR_BACKENDS.md>（AK/SK 供应商配置）
- omkamal（v1，4090）：<https://omkamal.github.io/articles/unlimited-ocr/unlimited-ocr.html>
- Qiita（v1）：<https://qiita.com/kloysova/items/2612a78101fd7e4ef518>；<https://qiita.com/engchina/items/6dff7010af1b28e8c30a>
- OCR Showdown（v1）：<https://daily.dev/posts/ocr-showdown-evaluating-three-ocr-models-ch9qm0xde>
- Windows 便携包：<https://www.cnblogs.com/qianchilang/articles/22128814>；Windows 自编 SGLang：<https://aicity.blog.csdn.net/article/details/163399094>
- GitHub issues：#107 #100 #82 #81 #99 #113（见 §3.3 链接）
- triton-windows：<https://pypi.org/project/triton-windows>；sgl-kernel：<https://pypi.org/project/sgl-kernel>
- NVIDIA WSL GPU 指南：<https://docs.nvidia.com/cuda/wsl-user-guide>；WSL 配置：<https://learn.microsoft.com/windows/wsl/wsl-config>
- MinerU 客户端：<https://www.sh-lab.cn/news/5444050>；PaddleOCR-VL：<https://paddleocr.ai/latest/version3.x/pipeline_usage/PaddleOCR-VL.html>；Ollama Windows：<https://docs.ollama.com/windows>

**媒体（仅作背景，不作证据）**
- IT之家：<https://it.ithome.com/archiver/1/018/249.htm>（84.6/77.1、3600 页、SR-SWA 7×/5.6×）
- 南方都市报（东财转载）：<https://guba.eastmoney.com/news,hk09888,1787710500.html>
- x-techcon：<https://www.x-techcon.com/article/202768.html>（抓取失败，仅索引）
- 新智元 2026-10-27（3623 页/90 分钟，转述）

## 13. 调查过程

- 2026-10-27 当天，Lead 直查官方仓库/模型卡/config/infer.py/后处理脚本 + 榜单图片，并对接代码级集成面；deploy-scout 负责部署/Windows/打包面，api-bench-scout 负责 API/基准/第三方实测面（两者均只读、未写文件）。任务板：task-1（部署）、task-2（API/基准），均已完成。
- §1–§13 为调研记录（成文时未改源码、未安装、未跑真书）。§14 为同日晚根据用户“优先 API”拍板完成的落地记录；HF 直连在本机不可达，模型信息经 hf-mirror 镜像核对。

## 14. 落地记录：云 API 引擎（2026-10-27 晚）

用户拍板“优先 API”后，已完成 Stage 1 第五引擎 **unlimited_ocr** 的接入（纯云端，无本地运行时）。接口契约仍以 §5/§6 为准，本节只记实现与验证状态。

### 14.1 实现

- 新增 `stage1_unlimited_ocr.py`：AK/SK → access_token → 提交（file_data 的 PDF base64 + file_name）→ 轮询 task/query（默认 5s，可配）→ 下载 parse_result / markdown；按 **500 页 / 35MB** 双天花板复用 `stage1_mineru._split_pdf_chunks` 分片，page_idx 按片偏移；页数与请求不一致直接报错（失败方向 = 不动作）。
- 结果映射：`pages[].meta.page_width/page_height` 归一化 bbox（0–1000）；`title` 的 `sub_type: title_N` → `text_level`；`table` 取 `tables[].table_html`（保留单元格合并）；`image` 取 `images[].data_url` 落盘 `images/`；`image_caption`/`image_footnote` 绑定最近图片（无图降级 `text`）；`header/footer/page_number/aside_text/page_footnote/equation` 按契约透传；`seal` 丢弃。整份 `markdown_url` 优先于逐页 markdown。
- 接入面：`config.py`（UNLIMITED_OCR_AK/SK/API_URL/TIMEOUT/POLL_INTERVAL）、`.env.example`、`ocr_provider.py` `_BUILTIN` 注册、`pipeline.py`（显示名 / OCR 日志 / 时长预估）、`books_converter_cli.spec` hiddenimports。
- GUI：设置页 AK/SK（`type=password`）、Convert 页引擎选项（AK+SK 缺一不可选）、precheck 拦截、strings / reconvert / protocol 同步；缓存目录 `<work_dir>/unlimited_ocr/`。

### 14.2 验证

- `tests/test_stage1_unlimited_ocr.py`：**15/15**（mock 无网络：token/submit 载荷、轮询、结果映射、分片偏移、页数不一致、错误码、凭据缺失、图注绑定、图片 data_url）。
- AGENTS 强制链 10 项 + 新测试全部通过（`PYTHONIOENCODING=utf-8`；11 个文件 exit=0）。
- GUI：`pnpm vitest` **95/95**、`tsc --noEmit` 0、`vite build` 0（GUI 改动由 gui-wirer 完成、Lead 复核 diff 并重跑）。

### 14.3 未完成 / 挂账

- **真书联调未做**：本机无百度智能云 AK/SK。待用户提供后按 AGENTS 强制链在 `_regress/` 暂存副本上跑一本 300 页中文书 + 一本英文书，与 MinerU/PaddleOCR A/B（块覆盖 / 目录 / 脚注 / 表格 / 耗时），跑 `qc_book.py` 并亲读产物。
- 官方文档的 `layouts.type` 列表**未列 footnote/page_footnote**（本地模型 DSL 有）；已做兼容映射，但托管 API 实际返回哪种需真机确认——若注文落在 `footer`，Stage 2 会把脚注当页脚清洗，属高优先验证项。
- 页面旋转/竖排、`merge_table`（文档提“开启 merge_tables 后生效”，但请求参数表未列该参数）需实测确认；当前未传，跨页表格合并仍依赖 Stage 2。
- 计费：官方“限时免费（个人实名 200 页 / 企业实名 1000 页测试资源）”，正式单价未公布；规模化前需再查价格页。另：免费资源页写明“公测阶段，暂不支持开通付费，可申请调额”。
- 未消费字段：`merge_text`/`merge_column`（跨栏/跨页续接标记）、`page_angle`（旋转页 bbox 是否在矫正后坐标系未证实）、`cost_page_num`（已打日志核对计费页数）；是否映射给 Stage 2 待真机样张评估。
