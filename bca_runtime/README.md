# BCA开发端MVP

这是已获批准的可选开发入口，复用现有30个BCA工具及DSH。它管理单书副本、进度、停止／恢复、原始基线和自验封存。当前真实验证状态见根[HANDOFF](../HANDOFF.md)；GUI默认BCA、发布包及整书／缺陷类验收仍是独立事项。

## 环境与显式配置

使用装有主项目依赖和 [可选依赖](../requirements-bca-runtime.txt) 的独立Python环境。锁定组合为Node24.22.1、官方npm `@deepseek-ai/dsh@0.2.2-rc.1`、`deepseek-harness-sdk==0.2.1rc2`、`mcp==2.3.0`。独立Node及DSH安装位置由开发者显式指定，不自动搜索Codex安装或个人实验目录。DSH安装根须有 `package-lock.json`。

以下 `python` 指这个可选环境的解释器。密钥使用现有 `DEEPSEEK_API_KEY` 环境变量或仓库配置，不出现在命令参数和运行配置中。

```powershell
python -m bca_runtime configure --node "C:/BCA/node/node.exe" --dsh-bin "C:/BCA/dsh/node_modules/@deepseek-ai/dsh/lib/bin.js" --output "F:/BCA/runtime.json"
python -m bca_runtime prepare --source "F:/staged/My Book" --pdf "F:/staged/My Book.pdf" --run "F:/BCA/runs/book-001" --allow-upload
python -m bca_runtime run --run "F:/BCA/runs/book-001" --runtime "F:/BCA/runtime.json"
```

`--allow-upload` 表示操作者已获**这本书**发送DeepSeek的明确授权；缺此记录时不会启动模型任务。prepare复制已有草稿和PDF并保持stem及全部文件SHA；当source来自标准 `book/work/<stem>` 布局时，同根 `_bca_previews` 也按原相对路径和SHA复制，供冻结复核继续核验既有页图证据；无预览目录的普通草稿不新增语义。目标run不得嵌在源证据根内。运行目录必须全新，不能在输入书目录或用户书库中。configure记录版本和文件／profile摘要，已存在的配置拒绝覆盖；摘要改变须检查后显式生成新配置。

## 运行与中断

```powershell
python -m bca_runtime status --run "F:/BCA/runs/book-001"
python -m bca_runtime stop --run "F:/BCA/runs/book-001"
python -m bca_runtime resume --run "F:/BCA/runs/book-001"
python -m bca_runtime readout --run "F:/BCA/runs/book-001"
```

run在前台运行；status/stop可在另一个终端执行。resume沿用该运行目录的session和原模式；已结束会话也可继续。只读巡检从 `run --readonly` 开始；要独立新上下文复核，使用另一份prepare副本和新run，不把修复会话切成只读冒充独立判断。

独立复核修后成品时，prepare的 `--source` 指向冻结的修后书籍目录，另用 `--baseline` 显式指定同stem的原普通草稿。两者各自复制并校验，比较器仍能覆盖整轮变化；省略baseline则只比较该source自身，不得声称已核原始草稿的全部改动。冻结readout仅含work书目录；依赖原运行级 `book/archive` 移除账本或 `_bca_previews` 的派生修复／复核须显式携带并核SHA，不能假定随work自动提供。363 fresh的31份预览缺失与364补账后地图回捞消失是该边界的真实实例。

开发端补充试验可显式 `run --focus source-coverage`，集中核扫描件前后页／空识别框到实际产物的来源完整性；默认仍为whole-book。范围写入状态与prompt，resume缺省继承，亦可显式选择另一已定义范围。此参数不扩大工具／写权限，不增加识别器，也不把未读原区域判为无遗漏。增量修复副本须用 `--baseline` 保留真正起始草稿。

来源增量已在两书发现并修复此前全书巡检漏项，其局部原框核查步骤现纳入默认whole-book任务，仍须从普通草稿新副本验证能否一次完成；独立source-coverage保留为有记录的开发补查范围。无exam报告只表示额外开发对照未执行，不是新书拒绝的独立理由；现有verify契约不变。

stop撤回写许可、关闭宿主，保留已写中间态、审计、快照和预览，**不承诺原子回滚**。停止请求绑定本次attempt，不会停止下一轮。OS持有的排他锁防止两个宿主同时操作一书，进程崩溃会释放锁；status会把无活动宿主但仍记录running的情况标为recovery_needed，不按旧PID杀进程。

## 文件与自验口径

| 位置 | 内容 |
| --- | --- |
| `book/work/<stem>/` | 单书工作副本及真实产物 |
| `book/baseline/<stem>/` | 原普通草稿，运行前后校验全部文件SHA |
| `book/inputs/` | 授权PDF暂存，校验SHA |
| `book/_bca_previews/` | 标准run布局下随source原样复制的页图证据；复制前后清单与SHA一致 |
| `attempts/<id>/` | 实际prompt、代码指纹、去密钥事件、预检、回答、关闭和错误记录 |
| `state.json` | 完成／中断／失败状态及session；completed只指模型回合结束 |
| `runtime-home/` | DSH会话持久化，在单书工具权限之外 |
| `readouts/<id>/` | 独立检查原始返回、QC日志、实际书籍冻结副本与SHA |

readout逐项执行领域门、三格式文字覆盖、nav／链接、显式原草稿EPUB内容对照及原verify；缺exam报告时保留真实错误，**book_accepted始终留空，须人工／独立读回裁决**。它不编造金标报告，不把pending当已证缺陷，不将多个检查压成一个绿色通过信号。自验后仍须亲读实际nav、章首、原页、三格式及无告警样本。

宿主自验与BCA使用同一book证据根；exam路径显式指向本书报告，不回退到仓库其他报告。原始checks保留，execution_statuses另区分completed／execution_error／not_executed及pass／fail／pending_evidence／information／unknown；目录读出是信息，缺exam是额外比较未执行，均不自动判整书通过或拒绝。

MCP迁移自已验证的薄适配器，结构／文字／脚注语义仍在 `bca.registry`。路径、单PDF、只读、未知工具和外部OCR入口均保守拒绝；写模式也要在宿主工具面预检通过后才开放本attempt写许可。许可证及宿主记录在单书Guard根之外；模型不能通过BCA文件工具伪造它们。原字为空时不绕过插回守卫，可按既有裁图／图片插入能力保留来源区域，必须说明图片不是可检索文字。

预览的out_dir也排除工作副本、baseline和inputs子树；run_root不能位于工作副本内。单书大目录可读不代表其每个子目录都能写预览，默认预览仍落单独的运行证据位置。

这些是工具入口边界，不是OS网络／凭据隔离证明。SDK没有cancel/abort，当前使用close；宿主单独记录SDK根进程退出码，子进程清理须用平台进程树另核。无需启动GUI或重打sidecar即可使用本开发入口。

## 验证

`tests/test_bca_runtime.py` 覆盖复制、授权／身份／路径、排他锁、停止／同session恢复、预检写许可、只读改动与日志去密钥。`test_bca_runtime_boundaries.py` 覆盖30工具schema及路径／PDF边界。可选环境另跑 `test_bca_runtime_transport.py`，用真实本地MCP进程和PDF页图验证写许可／撤回、只读／外部OCR拒绝与图片通道，不调用模型。生产代码更改继续走仓库十一项强制链和真书回归。


日志脱敏同时移除HTTP URL全部查询参数，避免第三方客户端输出临时签名上传凭据；保留主机／路径及调用用量。已关闭的早期试跑日志用同规则清理，保留原字节摘要、不保存含凭据原文。


默认来源保留工作流要求非正文内容仍按前后页保留，不能擅自以keep=false/noise或删块替代；所查实质区域需明确来源→目标实际XHTML→三格式账目，别页同文不抵消。病例208另明确：`stage1(mode=list)` 不得用 `types=["text"]` 过滤掉header/footer/aside；每个所查页报账前须 `popo_diff_stage1` 并逐条归因 `stage1_only`，不能只凭Popo已有ID判整页完整。此为工作流约束，非新的确定性验收门。第三书首次留出工作流已按事前摘要封存；此后该书进入已见开发回归，不重复称陌生留出。


标题归属另按真实页图与既有块身份处理：候选已是 `title` 但 `level=-1` 时，只有原页证明它是现有部／章主标题，才先以 `popo_update` 恢复有效level，再用既有 `heading_attachments` 表达先导标签。`title_level` 只是一项证据，不能单凭字段晋升；`structure_rebuild` 不是必经步骤，不默认重建整树。普通正文、section或缺页图证据不晋升。这是默认工作流的工具使用约束，不新增自动匹配或改型语义；默认执行效果须由真实回合与独立fresh另验。


来源附属物同样不得因非作者正文或机器可读而排除：馆藏贴标、条码与EAN按原字或真实区域图保留。确认末页属于封底等后页时，使用现有类型建立back_matter，先修已证误标类型，不得因渲染缺陷撤销已证范围。默认仍须逐页核stage1_only、实际XHTML与三格式，不能把source_block_coverage.total=0或模型自报pass代替来源验收。

前后页显式contd须逐块与原页核对：独立书目、出版信息、ISBN、条码数字和馆藏行不得仅因非句末、短行或已有声明而并入前段；仅清除被原页否证的contd，保留合法跨页续段，剩余pending逐项给出处置或具体未决原因。裁图前先核完整附属区域的所有可见行（含浅色／未识别文字），不得只裁机器条码、社标或EAN而漏掉邻近来源行；裁图不得与现有文本重叠重复，覆盖不全须补缺失区域。原页或文字层证明OCR偶发错字时，可显式 `source_text_correction=true`、`source_text_policy="aggressive"` 逐条更正；改后重新 `popo_list` 读取完整块SHA，再同步heading_attachments.source_sha256，target_sha256和其他关系不动，不得只改文字使既有归属失效。这些是默认工具使用约束，真实默认效果另由固定草稿回合与fresh验证。

源字有争议时必须以 `pdf_read(mode="page", vlm=false)`、高清页图和来源体例交叉核对；已证OCR错字必须执行aggressive逐条更正，不得把conservative缺省当作跳过理由。附属区域不得只围绕空文本框，完全漏识别行也要对照旧裁图bbox与完整区域，未覆盖的可见内容必须补保留。自动行组守卫不覆盖显式contd；正文与前后页遇到独立缩进诗行时，必须按原页核对进入首行的contd，错误则仅清该条，不削弱合法显式续写。

病例296默认回合与独立fresh均完成，仍不接受整书。即使提示已加载，实际工具动作仍可能把漏识别行拼入邻块、在报告中规范化错字而不执行更正，或省去单批dry-run。fresh=`4ada9a4002a94470b466a0becf231b95`／readout=`e162a738315b4f829cd6d5eb429f5d81` 的来源完整性结论与源页／产物冲突，不能采纳。后续默认约束须保住来源行边界、实际执行aggressive及SHA同步，并保留每批独立dry-run证据；这些约束的交付效果只能由真实默认回合与fresh另验。


病例357另限定raw前后页恢复送达：原page_number只有在同页唯一bbox、数字原索引与source_id后缀、原文、Popo `type=text/source_label=text/contd=-1`全符时才在EPUB渲染副本按text处理。普通页码及来源／文字／位置歧义不动作；不改Stage1／Popo／structure，受控与默认证据分开。

病例359默认workflow现要求pseudo_text的low／info候选也按page/block_id核文字层与实际页图，合法重复保留，确证多字／少字走既有aggressive单块更正；不按run_len自动删字、不自动改型或删块。扫描阈值与 `_pseudo_gate` 级别不变。提示、31文件1367项及三书固定缓存已验；359默认已实际读p89页图／文字层并以aggressive dry→apply恢复五个“去”，三格式已核，readout=`0d6359a23c1c4f0885bd749d0e4df159`；fresh=`32d5813d066e4812b38d07bfba965132`／readout=`91e7920bfc534fdb9bccd020720702cb` completed，宿主valid=true、零真实写入、67指纹一致；仍有未配对写入及其它来源／段界缺陷，不能称为默认整书或类收敛。补充隔离受控p89单块更正已恢复五个“去”并核三格式，来源字段／Stage1／structure不变；只证明既有工具承载该样例，不替代默认／fresh。

工具观察能力仍有边界：EPUB mode=read可读DOM与资产身份，但不执行CSS／实际阅读器排版。病例199已批准并实现MD／TeX原文及成品实际引用图片像素读回，契约见下节；TeX编译仍须另验，不能把静态文本或引用存在当排版正确。默认整书后再由外层选择source-coverage是研发实验，不是宿主已实现自动两阶段循环。


既有已修候选可在新隔离副本做开发端受控重渲，再由新readonly会话复核；必须明确记为外层重渲一次，不能归功为模型自主修复，不覆盖原baseline／冻结。当前这类合并验证见根HANDOFF。新增三项语义／工具提案均须明确批准才实施；此前普通开发端MVP授权不自动覆盖新契约。


### 2026-11-12 三项已批准增量（病例198–200）

用户明确回复“批准，可以行动”，范围为三份2026-11-12方案，已实现：

- **notes顺序（198）**：只对实际输出的back_matter.type严格为notes，未绑定page_footnote保持原页原块位置和原编号，不添加※；绑定消费/去重/回链与普通前后页默认保持。不是自动notes分类或脚注配对。真实第三书受控仅back_00.xhtml变化，字母数字token多重集相同，Introduction下恢复1/2/3；MD/TeX和nav字节不变。
- **产物读回（199）**：check_format_consistency(mode=read,read_format=md|tex,offset=字符位置,limit<=200)读取唯一主成品实际UTF-8原文，单次16K原文字符，可续长行；file/SHA与静态图片引用单列，unsupported不当不存在，不执行TeX。render_page(mode=artifact,artifact_format=epub|md|tex,src=实际原引用,file=EPUB精确XHTML)读实际引用的栅格图片，无需PDF；原资产SHA/尺寸与缩放PNG预览分开报告，沿用MCP图像预算/elided。不支持任意路径、外链、歧义主文件/ZIP成员、symlink/junction、越界、超限解压/像素。原PDF模式仍要求pages；参数schema不再全局必填pages，artifact不接PDF参数。
- **matter_text（200）**：popo_update(op=matter_text,ids=[单块],page_evidence={kind:page_image,path,sha256,page,note},reason,enabled=true,dry_run=true)。只允许当前text与真实header/aside唯一source_id索引、同页精确bbox、来源原文或保守反转义一致、明确keep且非noise/实际正文。工具派生身份/摘要、验证已有页图并复制书内_bca_evidence/matter_text；不改source_label/bbox/源字。渲染重核身份、范围与资产哈希，失效不采用；enabled=false撤销。身份/页图哈希不是图像语义真值，BCA必须亲读。真实英文两块仅新增标记，受控只front_01.xhtml变化，两条各一次，其它XHTML、nav、MD/TeX不变；朱书XHTML全不变。此为开发者已知样例受控，不算模型自主。

29文件1075项含11强制与真实MCP图像通道全0；前一轮旧契约断言/新dict schema遗漏失败保留，修正后整链重跑，未删测试。三书正常缓存管线exit0／QC0；missing_real=0/0/2，nav10/97/42、正文单元2/22/9，四照片注文各一次紧邻照片且MD/TeX在。普通Stage2仍有旧结构波动，QC不能代替验收。

六份MD/TeX实际原文共194窗口全部重建字节相同；三格式实际引用共39次栅格预览，冻结SHA保持。主Agent读受控nav10/151/42、章首及变更区；另亲读新工具输出的三封面、任志刚推荐语/署名图，和两张原PDF局部。金额/馆藏OCR原字仅显示，未声明纠错或视觉布局完美。证据在当前run approved-three/{validation-final,controlled-summary.json,artifact-read-summary.json,artifact-read-*.json,preview-selection.json}，正常链pipeline-approved-product-results.json。首次产品阅读探针因GBK打印中止，UTF-8修后完成，书籍未写；历史日志保留。

模型自主试跑与新上下文复核是下一阶段，未据这些确定性证据接受整书；尾注跨章归属/漏识别/源重复（196/197）、索引段界、来源完整性等类继续开放。工具总数30、GUI自主BCA默认接入/发布未扩大。当前运行与后继只看根HANDOFF。


### 2026-11-12 后继窄修／模型反证（病例201–203）

三项最初1075版的三个模型回合全部completed／SDK根0且readout，原事件/报告保留。三者实际用了MD/TeX read、artifact模式；成品封面/推荐语PNG均曾被max_base64省略，不能把成功产出文件当收到图像。英文默认whole从同一原普通草稿自主修回四部/归属并分后页，但未用matter_text，仍漏价格/馆藏章等；模型称有条件接受不被开发端采纳，host book_accepted仍null，默认闭环不收敛。不得把已提供能力未执行报告成工具缺失；通用说明已补“先核模式并实际dry-run留拒绝证据”，ids描述也明确matter_text允许单块。不给已知页/ID答案。

**201已窄修**：成功核验matter_text的渲染本地块加classed p，复用既有段界硬屏障。真实英文两个块分别独立p，不再接到介绍；只front_01变化，字母数字token多重集相同，nav/MD/TeX/Popo/原冻结保持，朱书和第三书XHTML全不变。另render_outputs给Stage3一份deepcopy来源视图，避免注入_idx/type/display标记留在复用ctx缓存。实际公共工具缓存回归通过；最初缓存RED因夹具body缺title失败，不能算功能RED，修夹具后用“仅绕过新deepcopy”的隔离旧行为对照得到真正缓存差分RED，原日志全保留。

**202已窄修**：成品PNG预览自动缩小到240,000 bytes以内，为既有512K通道留base64/JSON空间；原资产SHA/原尺寸不变，预览实际宽高/SHA单列。三真实封面及任志刚图经实际image_blocks各内联1、无省略，base64260788/264572/313912/318888以内；主Agent亲读缩小后的图，书名/作者/署名可辨，但更细字符和CSS/实际阅读器排版仍不作保证，像素不足继续待证。

最新29文件1078项：11强制全绿；完整跑28文件绿、matter夹具title纠正后该7项单独重跑绿，results-final/summary-final明确组合，不冒称29文件又全重跑。随后只补runner新共享模块fingerprint与说明，runtime34项再绿；下一回合input需核matter_text.py/heading_attachments.py哈希。三书新缓存管线/QC全0，missing_real0/0/2，nav10/108/47、正文单元2/22/14，四照片注文保持；Stage2旧结构波动仍在。受控/普通产物已读，证据approved-three/{boundary-budget-control-summary.json,validation-boundary-budget/*final.json,matter-cache-red-controlled.log,artifact-budget-red.log}与pipeline-boundary-budget-product-results.json。

**203执行缺口仍开放**：英文原草稿默认修复明知header单格式真缺，却没有调用matter_text验证；又把可见非正文内容自行排除，违反通用保留要求。下一步从该候选用既有source-coverage继续验证，再做独立readonly；此为外层选focus一次，不是自动两阶段/默认收敛。能力窄修不扩大尾注自动绑定、源字策略、GUI默认接入或发布范围。


### 2026-11-12 病例211–216当前验证边界

病例211的图注窄规则同时作用于raw pages与Popo路径：只有相邻文字在图下、图片有嵌套注文且bbox完整时，才在渲染视图形成图→图注→署名；源数据不重排。病例215仅对已有chapter_end证据的未绑定注文做EPUB事件原位输出，普通页脚注、绑定和unresolved范围不变。病例216在显式notes下仅抑制源索引已消失且为合并注文精确后缀的相邻页续段，禁止全局文本去重。

最新本轮29文件1102项含11强制／真实MCP全exit0，三书缓存管线／QC0，missing_real=0/0/2。朱书p68、p44、p103/p22样例已修，default-r2仍未全部自主完成；第三书Notes注17在Chapter 1前、四条续段各一次、83处※清零。`review-combined/{zhurongji,china-model}` fresh最终结果见下节，不能据确定性证据接受整书或提升类问题等级。病例196章域方案未批准，病例197不全局去重，新留出书未授权上传。


### 2026-11-12 合并fresh、默认反证与病例221

两份合并fresh均completed/readout：朱书 `c689a3093b9946158eb60a5c813fec6b` 确认全部目标修复，第三书 `910112e4471c4de1a697094adf15d037` 确认注17／四条续段／※修复；两本整书均不接受。朱书病例218已修封底“熊度→態度”，第三书病例219已并回注80且保持注81独立，病例220只清理经页图证明的p18错误contd，其余unsupported不批量清除。

`default-r2/china-model` 的MALFORMED_RESPONSE原始失败保留；同会话恢复 `0e92b5866ec54f5ab7bdb93a9adfac81` completed/readout=69040618c2f741299350b53a41da14df，整书不接受。其fresh `6b96b67662854f36bb74d1157561e78f`／readout `00fb142ff937483f90e866dcb8c7eeb9` 也已完成：QC0、链接pass，三格式fail、质量门pending、比较real_loss=7、exam未执行；注文错位／碎片、注释层级、零链接、索引与标签问题仍在。未修改生产重试逻辑。

病例221在默认workflow补齐三项注文义务：独立尾注页段恢复 `back_matter.notes`；前序注文留在下一章标题前；无号续段并回原注且只出现一次，不得跨注拼接或新增※。新增提示测试在旧文本三项RED后GREEN，运行时36项及29文件1103项含11强制／真实MCP全exit0。default-r3最终结果见下节；不能据提示或受控修复宣称类收敛。病例196/197及两本新留出书仍开放。

### 2026-11-12 default-r3、病例222受控对照与病例223

default-r3 attempt=`d091d377386e40c5910a3bd376956b34`／readout `2b7d3e62b93b4e6e8b411e15febafa11` 与fresh `f210749190904574952a0ca4201b1b65`／readout `e9090e2f4b2a48a887e4512a7872d06e` 均completed且整书不接受。实际chapter_008只有注1–16，注17只在chapter_009；注94／137／149尾段跨注拼接，EPUB有80个※块，MD/TeX各缺4块＋2标题，零链接、索引与段界等未决。fresh关于chapter_008末尾另有注17的重复说法已被实际18个DOM块证伪。

病例222在 `case222-default-r3-control-r1` 隔离副本以dry-run→apply并回五条续段、归档移除分离块、恢复 `back_matter.notes` 和英文回目标签，只证明现有工具可修，不归功默认模型。病例223在 `stage3_export.py::_extra_units` 仅为显式Notes的非空注节恢复h3标题，避免扁平化丢弃后续单元标题；新测试旧代码FAIL后GREEN，专项12、导出69、脚注12项通过。

真实对照MD/TeX恢复六个Notes小节标题，missing均0；EPUB14个XHTML成员SHA完全不变且prefix real_loss=0。最新29文件1104项含11强制／真实MCP全exit0，三书缓存管线／QC0，missing_real=0/0/2，nav／章首／四图注已读。页眉481、注181角色、p4 footer、印刷目录、零链接、索引与段界继续开放；不宣称整书或注文类闭环。

病例224在另一隔离副本仅恢复481=header与672=page_footnote。实际EPUB注17在Chapter 1前、注181位于180／182之间，页眉与※均0命中，三格式missing0、consistent=true，prefix real_loss=0。MD/TeX仍有页眉及注180–182的※占位符，角色字段与表示层需分别验收。此次未改生产代码，未重跑1104项；不宣称默认或类闭环。

病例225用p16／p214原页完成Introduction注1单条合法绑定：41→465，其余696个marker不动。EPUB／MD各noteref=1与目标=1、无悬空，TeX inline footnote在，三格式missing0、real_loss=0。自动章域仍Proposed，长注、源重复和其余候选不批量处理；未改生产代码，未重跑1104项。

病例226按既有成功路径恢复p4出版社行和p8印刷目录，三格式均实际送达，missing0、consistent=true，原合法链接保持，prefix real_loss=0。readout=54a8b1e46b4d4f71a1b9123d4635a6c9的格式／链接pass，质量门pending、原草稿比较real_loss=9逐项解释，整书不接受。出版社行与版权同段、目录连段、书名重复及MD/TeX页眉／※占位另案开放；独立fresh最终结果见病例227，未改生产代码或重跑1104项。

病例226 fresh `c1209a0b3c534d36a83ff8e1aa7f56f5`／readout `8d066de3a78a4f938ea4b486aabef455` 证明run/evidence页图在冻结副本失效。病例227先改路径，第二次fresh `d696a8e2036b4113adc12baecb578a94`／readout `51e43f92093844389b63bed0f5f2f78c` 又证 `book/book/work` 多一层，说明当次上下文验证不足。病例230改用 `work/<书>/_bca_evidence` 并以run/book为证据根，当前质量门无invalid，readout=885de502e1ef4bacaf4472002b81101c；独立fresh进行中。证据路径必须同时满足run_dir边界与随工作副本冻结，且须以运行时实际根解析。


### 2026-11-12 病例230–232：证据根、受控样例与fresh边界

病例230的fresh=`44c2340a75334e1cad2c984d3c72b6f3` completed，readout=`8ff19b0a3d524a8e865ee30ddb33f2b1`。合法绑定页图应以运行时 `run/book` 为证据根，存为 `work/<书>/_bca_evidence`；readout冻结后相对工作副本仍可解析。`book/work/...` 会多套一层book，不能再用。两张页图及SHA在冻结副本可读，报告无 `binding_page_evidence_invalid`，但book_accepted=null。

病例231的七个小节标题在七张原页逐一证明后才改level=3；整树18新增／10删除／14移动／1改题经过实际nav与差异审查后apply。病例232则是生产代码的MD/TeX窄修：仅显式Notes启用未绑定注文原位原编号输出，并统一续段计算；非Notes、绑定和普通页脚注路径不变。29文件1107项含11强制与真实MCP全0；普通三书QC0但黄灯保留，nav7／92／42及章首已读。

最终fresh=`182d786442514454a499b715850886f7` completed，readout=`ee0442e263f24bc2b31598e02965aa5d`。三格式missing0／链接pass，质量门pending、原草稿real_loss=9、exam未执行，整书不接受。合法单条绑定仍应保留，fresh建议删除它只统一Notes外观的建议未被开发端采纳。

主Agent定点读回又确认：MD/TeX注83／95／167的续段已并回；EPUB raw-pages路径仍为分块。文字在不代表续段已合并，fresh“主体完整”不替代DOM证据。下一项只处理这条跨路径段界差异；不自动实施章域过滤、批量绑定或全局续段合并，GUI／发布不扩大。证据为 `case232-fresh-target-read.json` 与 `case232-pipeline-read.{json,md}`。


### 2026-11-12 病例233最终fresh与病例234来源执行边界

病例233含deferred-target守卫的最终专项18项通过，29文件1110项含11强制链／真实MCP全exit0。r3与r2全部XHTML／MD／TeX一致；注83／95／167各并回一次，合法fn1不变。守卫后三书三格式与已读的前版字节一致，nav 10／97／46，QC黄灯保留。

最终fresh=`1ff1396612214f1ab3c28242b9fd3eb1` completed，readout=`a8af96046ed14ed08ef62d98e615d00f`：格式／链接pass，质量门pending、原草稿real_loss=8、exam未执行，整书不接受。fresh建议删除合法绑定，开发端不采纳；不是工具欠缺或必须解绑的证据。普通结构、段界和其余注文问题仍开放。

病例234在另一隔离副本用现有popo_insert恢复p4书名／副题／作者三个源块，三格式实际读回，1903块missing0、prefix real_loss=0，候选readout=`8cb98dfd823e499bbf5458ad396f238d`；fresh=`9fd4148964794bae8b572d33b4479ea1`运行中。default-r3的popo_diff明明列出p4全部四个stage1_only，模型却只尝试出版社行，证明默认执行未闭合。样例与默认结果分开，未改生产代码，未重跑1110项。


### 2026-11-12 病例235逐块来源守卫

`_source_block_coverage_gate` 只检查保留front/back页的原始text：精确 `source_id` 已代表来源，或同页标题／相邻页注文的精确合并后缀可证明保留；metadata、别页同文不抵消。封面keep=false、页外正文、非text角色不纳入。未决只报 `structure_source_block_unaccounted/pending_evidence`，不自动插回、改型或绑定。

真实p4缺失候选只报idx5/6/7，病例234恢复后无该项；六个合法标题／注文合并不再误报。诊断213项、29文件1114项含11强制／真实MCP全exit0，三书缓存导出与上轮字节一致。新增门禁readout=`e0509c10685848f4a786e1ca566226f4`。

病例234 fresh=`9fd4148964794bae8b572d33b4479ea1`／readout=`7c6ea22b0bc34e929544ffe55c4c61ec` completed，整书不接受。其旧p4描述被实际1923块和该回合popo_diff的popo_count=4/stage1_only=[]证伪，不能拿模型误报推翻样例。

default-r4 attempt=`e943b5e9334f475d931ee40e81c57719`从固定普通草稿运行中；只有默认事件、实际三格式及独立复核都证明恢复，才可把本项作为默认能力候选，当前不关闭来源完整性类。


### 2026-11-12 病例236连续after锚点保序

default-r4 attempt=`e943b5e9334f475d931ee40e81c57719`／readout=`7c700214989e4b119a98f5fc5bef5ed8` 的p4四块均由模型自主插回，但四个相同after_id=5造成出版社→作者→副题→书名逆序。diagnose有adapter_truncated，不能声称新增来源门已送达或驱动修复。

`_insert_build_blocks` 现在将同一after锚点的后继插入沿已插入块继续向后排列，保持normalized顺序；before_id和嵌套注文保序不变。新增四块回归先RED后GREEN，全套mutate与29文件1115项含11强制／真实MCP全0。相同锚点的真实p4三格式恢复正确来源顺序，prefix real_loss=0、source_block_unaccounted=0；readout=`07851366470849e78cfc432264baba39`。

独立fresh=`b3c648ddaf15444f8d329cb17f007744`与default-r5=`7ff6a91e31ab431eafe96b9cb7401b11`运行中。当前只是通用工具能力与受控样例，不是默认来源类闭环；旧草稿其他未决保持。


### 2026-11-12 病例237来源摘要传输

default-r4的 `quality_gate` 在大报告中会被整体省略，只留下定位符，模型不能据此修复。`diagnose` 现增加有界 `source_block_coverage`：门禁状态、全部来源问题数、最多32条原问题与 `items_truncated`；原质量门和验收语义不变，不自动插回。

真实default-r5仅恢复出版社行，但即使原quality_gate被省略，摘要仍完整保留p4 idx5/6/7，见 `case237-default-r5-transport.json`。截断回归先RED后GREEN，诊断215项与29文件1117项含11强制／真实MCP全exit0。

病例236独立fresh=`b3c648ddaf15444f8d329cb17f007744`／readout=`f8bcc6093bf4477b8eece8c503a353e3` completed。default-r5=`7ff6a91e31ab431eafe96b9cb7401b11`／readout=`c680225a9b6749738331cb9feae2a98c` completed，仍漏三块。default-r6=`66068d1c487342d483ae1663c6f964ce`正在验证摘要是否真正驱动默认修复，不能把可见性实现直接当成默认闭环。


### 2026-11-12 病例238修复前来源早筛

default-r6 attempt=`66068d1c487342d483ae1663c6f964ce`／readout=`49562efa0a3d46438e1ab966d39b5ee0` 在第49步收到p4三块缺失，却用“只需记账”跳过，最终p4为空、MD缺独立副题／作者，并误用popo_insert_text被拒。默认流程因此把来源早筛放到修复及render_outputs之前。

新约束：若source_block_coverage.total>0，先按stage1_only与真实页图逐项处理；不得以“只需记账”、metadata、别页同文或front matter直接由Stage1渲染抵消；分别核EPUB／MD／TeX独立来源行，恢复使用popo_insert(mode="stage1")，不得用popo_insert_text替代。

提示回归先RED后GREEN，运行时37项全绿，`validation-case238/summary.json` 为29文件1118项、11强制链、全exit0。default-r7 attempt=`353f3484a05b4dd18f1fef3552e5f152`第一步已实际调用diagnose(include_quality_gate=true)，证明早筛进入执行路径；是否完成恢复与泛化仍待真实产物和fresh。


### 2026-11-12 病例238 default-r7默认恢复证据

default-r7 attempt=`353f3484a05b4dd18f1fef3552e5f152`／readout=`3411ff6582a04ded9dee320192b55aae` completed。模型第一步执行来源早筛，随后自主以popo_insert(mode="stage1")、before_id=9恢复p4全部四块。实际Popo／MD／TeX按书名→副题→作者→出版社排列，readout的source_block_coverage.total=0。

这证明前置来源门可驱动默认模型使用现有工具完成恢复，而不是只能由外层手工插回。它不是整书或来源完整性类闭环：formats因MD/TeX各缺1块＋2个后页标题而fail，原草稿比较real_loss=8，质量门pending，exam未执行。

独立fresh attempt=`16600de3ce2744cea5fda2318c17cd64`运行中。需核实际恢复、顺序、内容差分和其他未决，不能把默认执行改善写成整书通过或新留出书验证。


### 2026-11-12 病例238独立fresh最终边界

独立fresh=`16600de3ce2744cea5fda2318c17cd64`／readout=`ade9ce98f4504e95b81719aaba2efe69` completed，确认 `source_block_coverage.total=0` 以及p4书名／副题／作者和出版社行的正确相对顺序。默认早筛驱动了真实恢复，不只是提供工具或提示。

本项只能称为**默认执行改善**，不能称为整书或来源类闭环：formats因MD/TeX各缺1块＋2个后页标题而fail，原草稿比较real_loss=8且未逐项归因完，质量门pending，exam未执行，整书不接受。

### 2026-11-13 病例239后页源标题导出

真实探针证实后页英文源标题在Popo／Stage1及 `_render_popo_body` 的首单元title中，未进入parts；`stage3_export.py::_extra_units` 随后用分类label覆盖，造成MD/TeX源字缺失。现仅后页非Notes且首单元存在源标题时保留其title/title_display，无源标题继续label兜底；front、Notes和EPUB装订路径不变。新增真实bibliography/index形状回归先RED后GREEN，既有front与18项尾注顺序回归通过。

`validation-case239/summary.json` 为29文件1119项、11强制链、全exit0。default-r7隔离副本经正式render_outputs后，MD两个英文源标题各一次、TeX章节命令正确，三格式missing0／链接pass，来源摘要total0；全部EPUB正文XHTML字节不变，54条NCX导航语义相同，仅打包时间／随机ID变化，prefix real_loss=0。原草稿比较real_loss=8、质量门pending、exam未执行，整书不接受。三书完整三格式缓存链／QC均exit0，黄灯与第三missing_real=2保持；nav10/97/46及各XHTML章首、四照片注文已读。独立fresh=`91905f50107b4051980bc25af6716e0b`／readout=`a5d0643c25164037bd5f03d22af14103` completed，确认后页来源及格式／链接检查通过；原草稿比较real_loss=8、质量门pending、exam未执行，整书不接受。后续优先分诊跨页段粘连、尾注多余「※」与零注链；不将模型报告直接当修复依据，未commit/push。

### 2026-11-13 病例240混合闭引号与跨页段界

p38–40原页证明Even if／Given that均为独立缩进段；p156–158另证But the government／If nationalism同型。`_has_unclosed_quote` 原只按同形弯双引号计数，遇到句末直双引号＋注号（如 `"42`、`"153`）便形成永久未闭合状态，连吞后续完整段。现仅将该窄形态计入闭合，不修改源字，不放宽无注号混合引号、真实contd或普通引号路径。

新增三段连续RED及无注号断引负例，段合并77项通过；`validation-case240/summary.json` 为29文件1121项、11强制链、全exit0。病例239隔离副本实际EPUB／MD／TeX恢复目标独立段，只有chapter_002／004正文XHTML变化，prefix real_loss=0、源JSON不变。三书显式三格式缓存管线／QC均exit0，英文与朱书字节不变；实际nav10/97/46、章首和四图注已读。原草稿real_loss=8、质量门pending、exam未执行，整书不接受。独立fresh=`1adb5d317c4a4d279706d8ec4f3b35d5`／readout=`284219a109a94c3ba082a054d57a36f5` completed，未再将目标跨页误并列作缺陷，paragraph_continuation未报真实断段；p8目次未交付、注文体系未接通及Ch4注45–51合并另案开放。未commit/push。

### 2026-11-13 病例241三位注号占位符

真实100／167／181源块证明 `_FN_MARK` 的两位数字上限使 `_fn_marker_of` 返回None，渲染增加「※」。现支持1–3位数字注号，四位仍不识别；显式Notes的 `preserve_source` 原文路径不变，不批量改text型注文或建立绑定。新三项注号RED与两位／四位／原文负例通过。

既有尾注顺序测试中的3个断言曾把同一缺陷固化为「※」预期，已改为正确三位编号，原顺序约束保留；尾注18、段合并77、绑定53均通过。`validation-case241/summary.json` 为29文件1123项、11强制链、全exit0。病例240隔离副本三格式「※」均0，原注号保留，只有chapter_007正文XHTML变化，prefix real_loss=0、源JSON不变；候选readout=`658ec4a2f4e3474299ec448c3d80b716`。三书显式三格式缓存管线／QC0，英文与朱书字节保持，第三书仅注文章节占位符差；实际nav10/97/46、章首与四图注已读。原草稿real_loss=8、质量门pending、exam未执行，整书不接受。独立fresh=`2737c2d92fe74213a536850c2b549af6`／readout=`f8b8aff95ed34bd49792fa21c07cba0e` completed，明确确认「※」前缀清理、来源门total0；p8目次排除、前页角色、EPUB索引行结构及注文链接另案开放。未commit/push。

### 2026-11-13 病例242印刷目次来源恢复（隔离数据）

p8原页及11个Popo块直接证明CONTENTS、10条目录和印刷页码均在，自动nav不能替代这些源信息；当前仅 `front_matter[3].keep=false` 排除。隔离副本用 `structure_set` 仅将此开关置true，未改生产规则，也未批量保留其他目录。

三格式已实际读回全部目录与页码，nav54→55，prefix real_loss=0；除该开关外structure逐字段一致、Popo字节不变。候选readout=`a551ff74ee3341329b54e4fc9c7febb4`，格式／链接pass，质量门pending、原草稿real_loss=8、exam未执行，整书不接受。EPUB部分目录条目仍合并成段，合成中文label、前页角色、注文链接与段界另案。仅数据样例，未改生产代码，未重跑病例241的1123项链。独立fresh=`78b20ac2d4524747864e3db3e70d0999`／readout=`0a63fbd975a146c2a5a8ac39d090a5e8` completed，确认p8目次与页码送达、nav55、0断链；整书仍不接受，优先根因为Notes无编号续段错位与注文截断。章域Proposed不实施，未commit/push。

### 2026-11-13 病例243跨页注文续段

原PDF p221–225确认542→543、568→569、582→583、657→658为同注续段，但源 `contd=-1`，被当作普通正文。隔离副本只补这四个声明，不改型、不删块、不重建整树。另一独立缺陷是 `_footnote_contd_continuations` 额外拒绝大写续段，即使前注明显未完；现仅源注有未闭合引号时允许大写续段。直接删除该守卫被既有独立大写段RED否决，已收窄并复绿。

新真实形状RED与完整前注负例通过，脚注16／尾注18／段合并77均OK；`validation-case243/summary.json` 为29文件1125项、11强制链、全exit0。四条注文在三格式各恢复一次，只有chapter_007正文XHTML变化；原草稿real_loss=8→4，prefix仍保留3项续段归位差异，不写成0。候选readout=`dc5c2652cb564653ba3dbe201a4755d4`。三书显式三格式缓存管线／QC0，英文与朱书字节不变，第三书仅消费原有声明的大写续段；nav10/97/46、章首及四图注已读。Introduction注17位置、其他续段、绑定与章域继续开放。独立fresh=`5d15a89d226d46b5a087ce1f4840e022`／readout=`985dcf04c79848c291205549ca5ab343` completed，未再把四条目标续段列为截断缺陷；整书仍不接受。后续先按p216原页恢复显式Notes范围，不执行章域自动过滤或整树重建，未commit/push。

### 2026-11-13 病例244显式Notes与ref_text身份

p216原页明确Introduction注17在Chapter1注文标题之前；隔离副本仅将p214–297恢复为 `back_matter.type=notes`，原书目／索引项保持，Popo与病例243四个contd不变。实际注17在Chapter1注文标题前，58／83／95／167续文各一次，prefix real_loss=0；候选readout=`30d5022650554908b6ee68d605a3d4b2`。

定点复核另证raw `ref_text` 不参与 `_prefer_popo_page_types`，注83／167曾降为普通p。现允许已核 `ref_text` 对齐 `page_footnote`，不匹配ref_text仍不动作，不改源JSON、普通参考文献或绑定。新RED→GREEN后，两条注文独立p.footnote保留且续文完整。`validation-case244/summary.json` 为29文件1126项、11强制链、全exit0；三书显式三格式缓存管线／QC0且与上轮字节一致，nav10/97/46及章首、四图注已读。Notes小节nav49（原55）、原草稿real_loss=5、质量门pending、exam未执行，整书不接受。独立fresh=`73a7b2a918614bc796c53ad0128e1bee`／readout=`88686cfb5ed94f83b00955c29cf0c5c5` completed，确认Notes注节顺序正确、无已证来源缺文；注文链接、质量门和其他角色继续开放，未commit/push。

### 2026-11-13 病例245显式索引换行

原p322及源块证明索引逐行信息已在raw `text` 中，但普通HTML段落会折叠空白，导致EPUB视觉粘连。现仅 `back_matter.type=index` 为含原始换行的段落加 `p.index-lines` 和 `white-space: pre-line`，不按逗号猜条目，不改书目、普通正文、绑定或MD/TeX。新测试先RED后GREEN，bibliography负例不变。

`validation-case245/summary.json` 为29文件1127项、11强制链、全exit0。病例244冻结副本实际有30个index-lines段及CSS，Notes和四条续段保持，MD/TeX与源JSON不变，prefix real_loss=0；候选readout=`7ce721d82fa64587afce7475c20e7dc5`。三书显式三格式缓存管线／QC0，英文与朱书内容不变，第三书仅索引XHTML／CSS变化；nav10/97/46及章首、四图注已读。CSS像素效果未执行，整书不接受。独立fresh=`eb93a5ae5d2a4fb1831af83b41ba4a78`／readout=`1d88e4302fa8411691b55507b0bdb5e3` completed，未再报告索引条目粘连这一新问题；注文链接、质量门和其他角色继续开放，未commit/push。

### 2026-11-13 病例246单条合法注文绑定

p16原页和p214 Introduction注1均直接证明同一视频来源。仅绑定marker块41→注文465，其他三个同号候选及另外696个marker不动。`footnote_bindings.json` 以medium保存work内 `_bca_evidence/note1/page_p214.png` 与实际SHA，dry-run后才apply，未绕过证据校验。

正式重渲后，Introduction正文有noteref及 `fn_1` 目标，注文只出现一次；原Notes位置不重复，EPUB／MD各1引用1目标0悬空，TeX有内联footnote，prefix real_loss=0；候选readout=`ef563c00f3694bfcaa6193a80bcfcbb8`。这是已有工具在显式Notes下消费合法绑定的单一样例，不是自动配对、章域或整书闭环。独立fresh=`db9964e183304d478661af9000ead299`／readout=`fba3f377d23e42ab9e2f9e54ea54c3f5` completed，整书不接受；解绑建议不采纳，失效页图另立病例248。

### 2026-11-13 病例247–248半书名角色与证据可携带性

p14原页证明 `THE CHINA MODEL` 是独立半书名页。隔离副本仅将块39由text/level-1改为title/level1，文字不变；nav49→50，半书名chapter001、Introduction chapter002，致谢末尾不再误挂书名。该样例没有独立fresh，由病例248最终fresh覆盖。

证据路径须相对运行时的 `run/book`，即 `work/<书>/_bca_evidence/...`，不是相对整个run，也不能再重复 `book/`。病例248仅修正注1的path，配对、SHA、structure和Popo均不变；候选readout=`64942c3ec3e74a0dbb44c7239216503b`。新run从冻结副本读取同一页图，无 `binding_page_evidence_invalid`，EPUB／MD各1引用1目标0悬空，TeX内联脚注存在，prefix real_loss=0。

最终fresh=`bdd051274a594da690f1724100e39eef`／readout=`252a0a620a0f43bb974672aabeff4508` completed，QC0／格式／链接pass，质量门pending、原草稿real_loss=5、exam未执行，整书不接受。只读fresh的解绑、整树重建等建议不自动执行；未改生产代码，未重跑1127项链，未commit/push。


### 2026-11-13 病例249三位上标段界与真实复核

Stage2的 `popo.inference.merge_rules` 不再把完整句末1–3位显式注号作为续段候选；Stage3 `_NUMERIC_SUP_END` 同步支持三位。普通数字、四位注号及既有显式 `contd` 不放宽；错误声明只凭原页单独处理。Stage2有效RED与Stage3三种形态RED均转GREEN，完整验证为29文件1129项、11强制链、全exit0，相关convert62项通过。

仅守卫时No matter／More commonly独立，136→137仍被显式contd合并；凭p58原页仅清该字段后，三格式四段均独立，文字、structure与binding不变，prefix real_loss=0。候选readout=`eabf70f817e742c8bd1fec314e2db1e0`，QC0／格式／链接pass，质量门pending、原草稿real_loss=5、exam未执行，整书不接受。三书缓存管线／QC0，nav7/105/46及章首已读；模型结构波动与标签比较false另案保留，不混算为guard收益。最终fresh=`c1af7f5364b843689e3ac2319fcb648a`／readout=`c7cc0ff1d4f346b1b488bf87224fd76e` completed，QC0、nav50、格式／链接pass，质量门pending、原草稿real_loss=5、exam未执行，整书不接受。主Agent另核note68／80在MD／TeX已并回，只有EPUB raw Notes断段；raw源类型与续注识别只收page_footnote，真实text编号注文未覆盖。后续只在显式Notes内处理，不全局改型或批量绑定。解绑与整树重建建议不采纳，未commit/push。


### 2026-11-13 病例250显式Notes的text编号续段

raw Notes路径新增 `allow_numbered_text=True` 的私有调用：只接受显式Notes中带真实编号、已有contd且相邻跨页的text源注，原merge_rules、原_idx及deferred守卫不变；非Notes与默认调用不放宽。大写续句另仅在源句以定冠词the截断时允许，其他独立大写段不合并。源JSON不改型，不批量绑定。

68／80两个真实RED分别转GREEN，无编号与deferred负例保持；`validation-case250/summary.json` 为29文件1132项、11强制链、全exit0、missing0。实际EPUB两条注文各并回一次，MD／TeX与病例249逐字节一致，source JSON不变，prefix real_loss=0；候选readout=`b68adbc110a34260905b87f1fed17c0d`。三书最终缓存管线／QC0，实际nav10/97/44、章首与四照片注文已读。缓存比较英文0、朱书0、第三书2项标签／片段差异，false保留。质量门pending、原草稿real_loss=5、exam未执行，整书不接受。最终fresh=`f7791d3142704e6e96c06c05ab392873`／readout=`a6a1603e2d344063968a1631df39b30c` completed，QC0、nav50、格式／链接pass，质量门pending、原草稿real_loss=5、exam未执行，整书不接受。报告未点名note68／80，故这两条只按实际DOM与单测验收，不称已被独立逐项确认。其余contd、角色与链接开放；解绑、批量改型及整树重建建议不采纳。下一项仅核raw副标题已完整包含在前一标题中的重复显示，不全局去重，未commit/push。


### 2026-11-13 病例251显式Notes合并标题去重

新增 `_suppress_merged_note_heading_lines`，只在显式Notes中抑制已完整包含在前一title且没有独立Popo来源的raw副标题；完整标题保留，不同文本、独立来源和非Notes不动作，源JSON与tree不改。原p216的Chapter 1与副标题是同一标题单元，Popo合并后raw另发副标题是根因，不能全局按标题文本去重。

真实RED从两个标题变成一个，独立来源／不同文本／非Notes负例通过；`validation-case251/summary.json` 为29文件1134项、11强制链、全exit0、missing0。实际两章各保留一个h3，note68／80仍各一次，source JSON不变，MD／TeX与病例250一致，prefix real_loss=0；候选readout=`ba000ce8e3104c21ada7647bb17a7296`。三书最终缓存管线／QC0，实际nav7/98/42、章首与四照片注文已读。缓存比较只有分类标签／结构版本差异，非标签real_loss为空，比较false保留。质量门pending、原草稿real_loss=5、exam未执行，整书不接受。最终fresh=`d5c2a05136ed493d9ae2657bff55a9c2`／readout=`6d107e1f61ee44a6925045095343aa3e` completed，p216被独立确认合并为一个标题；QC0、nav50、格式／链接pass，质量门pending、原草稿real_loss=5、exam未执行，整书不接受。注1、其余注文类型／配对、段界与角色仍开放，解绑与整树重建建议不采纳。下一步只评估Chapter2注1的单块角色与直接来源绑定，不实施自动章域过滤或批量改型，未commit/push。


### 2026-11-13 病例252 Chapter2注1角色与单条绑定

p78／p233原页证明Chapter2注1：marker块176对应注文块676，其他章同号候选不采用。块676仅由text改为page_footnote，首号1和全文不变。误选177首次被工具拒绝（其实际为注3），inventory确认后改为176；replace=false，合并为41→465与176→676两条，其他695个marker不动。

EPUB／MD各2引用2目标0悬空，TeX两处内联footnote；第二章目标为fn_3，注文全文一次。审计无 `binding_page_evidence_invalid`，notes_total=200，referenced=2，unreferenced=198。structure不变，Popo仅676.type改变，prefix real_loss=0。候选readout=`cf3fc1de6a4440e5b51ae5dff6f002ce`，QC0／nav50／格式／链接pass，质量门pending、原草稿real_loss=5、exam未执行，整书不接受。最终fresh=`77bc7335d406443f8f40632144b6500e`／readout=`b7857621a1ea4ffeaf4f05e2b0599109` completed，QC0、nav50、格式／链接pass，质量门pending、原草稿real_loss=5、exam未执行，整书不接受。模型对MD／TeX的脚注数量低估，实际审计与原文均确认2个引用／目标和2处内联footnote，不采纳其数量描述或解绑、整树重建建议。未改生产代码，未重跑1134项链；其余695个marker与两本新留出书仍开放。下一步仅用aggressive源字通道恢复p54的 `$2` 与p333索引的 `240`、`m`，不批量扫改，未commit/push。


### 2026-11-13 病例253源字恢复与同块覆盖反例

原p54／p333证明 `$2 per day`、`112, 240–41n7` 与 `to seem authentic`。只改块126／1929的这三处，使用现有aggressive源字通道和页图SHA。初版生成器对同一块分别使用原始全文，后一编辑覆盖前一恢复，导致格式不一致；并非render或快照回写。改为同块一次合并更新后从病例252冻结原样另起r2。

r2的三处恢复均在三格式实际读到，TeX的 `112, 240--41n7` 为en dash表示，30个索引pre-line段与structure／绑定保持，prefix real_loss=1。readout=`cd5958ab30ea4f6bb18fa446d8b3ff62`，QC0／nav50／链接pass，质量门pending、原草稿real_loss=6、exam未执行，整书不接受。MD块126随后直接证实为货币误作数学区的清洗假阴性，不是段合并，另立病例254。mutate106项通过，工具文档已对齐实际守卫。未改生产语义，未重跑1134项链；独立fresh=`ef1439ae760f4fe39b083fad692dbfa1`／readout=`2f1205198a314a47841317e730d823cd` completed，整书不接受，未commit/push。


### 2026-11-13 病例254只读检查器的货币边界

`_clean_md` 不再把 `$50 million` 至 `$2 per day` 之间的正文当数学区删除；仅数字后紧跟已核 `million/billion/in/per day/a year/a month` 或 `, compared` 的 `$` 临时受保护，公式仍清理。只改 `bca/format_tools.py` 的只读检查，不改变runtime、渲染、绑定或验收语义。

两条新增RED及16个被测试文件中部入口遮蔽的旧测试均实际执行，格式68项全绿；`validation-case254/summary.json` 为29文件1152项、11强制链、全exit0。三书缓存管线／QC0，nav10/119/44与章首、四图注已读，英文／朱书real_loss0，第三书仅2个分类标签差异且false保留。候选readout=`0ea35dce13cc4762ab4806925ab8c08b`：三格式1908块missing0、来源摘要total0、prefix real_loss1，质量门pending、原草稿real_loss6、exam未执行，整书不接受。最终fresh=`b49c59c3d1d34f97a3fd29f52ea9f682`／readout=`c5f4d77f4347480ea47ff38a6fea97cc` completed，独立确认三格式1908块覆盖及 `consistent=true`；整书不接受。绑定位置争议、16条contd候选、空框未全核、TeX未编译与exam未执行保留，不解绑、不批量改型或整树重建；未commit/push。


### 2026-11-13 病例255默认候选复核边界（只读分诊）

当前第三书默认candidates424条全部跨章，其中206个目标是text_run；默认endnote183条也全部跨章，全部medium。400页只作诊断时695个未绑marker全部medium，176同章、519跨章，不能将candidate_available解释为同章可绑或默认执行指令。

零默认候选512条分为191个同章已类型化但超60页、305个同章text注文、16个同章无精确注文。p156／p229直接证明跨章错配，p78／p233证明同章text注2；text目标dry-run整批拒绝且未写入。证据 `case255-note-triage/`。只修正工具说明，不改runtime、匹配、书籍或bindings，未重跑1152项、未启动新模型。自动章域过滤仍Proposed，未实施；未commit/push。


### 2026-11-13 病例256跨页续写模型回写校验

`stage2_hybrid` 前向contd pair现须属于原始候选关系；短且未终止续写及backwards/self保持旧行为，不扩大 `merge_rules`、prompt、绑定或渲染语义。两个真实RED转GREEN，短句兼容与一次source解包错误修正后convert64项全绿；29文件1152项、11强制链全exit0，convert不计入29文件。

真实4对均被拒绝，新普通管线unsupported0；三格式独立段已读，旧副本16条不自动清洗。三书缓存管线／QC0，nav10/108/46及章首、四照片注文已读；英文／朱书real_loss0，第三书7个分类标签差异false保留。候选readout=`725d46e59ba343d3a8bd4d47fcd0c346`，source_block_coverage.total=3、TeX缺块295、formats false、质量门pending、原草稿real_loss=6、exam未执行。最终fresh=`e554bc9d60b6430bb038684015a3bf5d`／readout=`c8a6803972c54872a48bc8f0685e04ec` completed，未再把目标跨页误并列为缺陷，但p4来源、注文错序和TeX损伤仍成立，整书不接受；fresh未逐项点名目标段界，以实际DOM和单测为证。巡检文案同步后contd_chain94项与scan_tools67项通过；整书和默认BCA不因此闭环，未commit/push。


### 2026-11-13 病例257货币反转义与注号覆盖边界

`_unescape_md` 仅排除显式上标记号后识别真实数学区，数字前 `\$` 还原；`_mathmlify` 接受紧随1–3位显式注号，从共享 `$` 起算。`check_format_consistency` 在MD／TeX／needle共用独立货币哨兵，真实公式与缺文负例不变。

convert65、promote17、format69全绿，29文件1155项、11强制链全exit0，convert不计入29文件。初次注号坐标修正失败保留，随后按共享定界符修正。真实三格式块295缺失0，MD `$`、TeX `\$`，无伪MathML。三书缓存管线／QC0，nav10/110/39及章首、四照片注文已读；英文／朱书real_loss0，第三书5项差异false保留。候选readout=`3dec805a4884480e9bffd3cfe724dbb8`，source total3、原草稿real_loss10、formats fail、质量门pending、exam未执行。最终fresh=`47e76d64b94545b99801c1abb81aa404`／readout=`2b19a1e6df4f47a4829f818064fb17c6` completed，未再把块295或货币转义列为剩余缺陷；整书不接受，back_matter页码混用、p4出版社行真缺、注文零绑定与标题层级另案。Stage1缓存SHA一致，块295的source_id／类型／页码／bbox／level保持，仅5个 `\$` 还原，`$^{59}$` 保留；未commit/push。


病例298进一步固定上述执行边界：已有行保留source_id和边界，漏识别行不得并入邻块；报告写法不能代替实际aggressive、SHA同步和实际三格式读回；连续编号中的字母I/l与数字1须结合文字层和全书体例，不能仅看单张页图；任何批量写操作独立dry-run，快照或前一批dry-run不抵当前批次。四个消费边界测试先RED，最新29文件1210项、11强制链与真实MCP全exit0。三书缓存管线／QC0，实际nav7／96／43及章首、四照片注文已读；默认 `default-case297/callme` attempt=`b123b2a5e1e94f5d8df31d67dff0fdc4`／readout=`fcd82d591381469fa979d55c2c336d9f` 与fresh attempt=`29c5e57b0d604af6af769eb75ee6e0a2`／readout=`8f567417c7374c918f86a60e3e6a3661` 均已完成，整书不接受。源字更正0次、5次写入缺对应dry-run，PART I与p185误并仍在；fresh独立确认PART 1、WITHDRAWN切边和裁图重叠。提示送达仍不等于自主修复，后续用只读检测补足可见性，不以完成回合冒充闭环。


病例299默认attempt=`7b61944e3b6140da90c6edb2e599a898`／readout=`3f524bf8eea248ac9d8c5e42506b383a` 与fresh attempt=`05e837cbd92240bfa5b6b8f673e95a7e`／readout=`5679b71f233140fea95cfd2cbef35eee` 已完成，book_accepted=null。p185在实际三格式恢复独立诗行，33次写入均找到对应dry-run；但源字更正与裁图调用均0次，PART I和p262漏行仍在。fresh独立确认整书不接受，模型“可接受”不采纳；fresh未逐项点名p185，该恢复由开发端实际DOM／MD／TeX核验。


病例300默认attempt=`4aa59bb21277414dbcde6db8213bdc22`／readout=`7447935e70004cb3ab1a8048e470bbeb` completed，fresh attempt=`a4578af7118b492d8b8cae5f920d9eda` 进行中。PART 1已进入实际三格式，source_sha256=`f510291e…e478`同步，active_sources四项／pending空；p185恢复，漏行裁图已插入。最终 `popo_remove` 删除原始1882，EPUB从Stage1恢复旧馆藏图而MD／TeX缺图，另一次裁图缺独立dry-run。默认能力的局部进展不抵消新来源缺口，整书仍不接受。


病例300 fresh attempt=`a4578af7118b492d8b8cae5f920d9eda`／readout=`2ead4074cd034cc885b39d7602b8ca84` completed，整书不接受；PART 1与p185已实证，原始1882被删除使MD／TeX缺馆藏图。对idx2479实际dry-run补齐证据后仍因空文本拒绝，未恢复图片身份，源文件未改。其“EPUB陈旧”猜测不采纳，实际EPUB从Stage1回退旧图。

病例301候选readout=`07e0efea1e134bfea226e36a3afe0877`，fresh attempt=`f4144fb0e5ab47dfbae1c7eb6d89fa86` 进行中。正文奇数引号窄修及29文件1213项／11强制链已验证，隔离副本源JSON／MD不变、EPUB real_loss=0，定向XeLaTeX一页方向正确；整书编译的 `\par` 旧错误另列，未宣称整书或编译通过。


病例301 fresh attempt=`f4144fb0e5ab47dfbae1c7eb6d89fa86` completed，readout=`eb2e387b214b4d0389c9b8b24762f10f`，book_accepted=null。另证p187诗行合并与块1281 `siia→süa` 待处理；其PART I罗马数字说法与PDF文字层冲突不采纳。引号窄修与定向编译通过不等于整书或来源类闭环。


病例302候选readout=`422133ed775f44ceb2c08d16baafdac1`，fresh attempt=`7196fe327c8d493e99b94847d20107de` completed，readout=`b407188bfe02414191d11f480c0114bb`，book_accepted=null；fresh未编译，不能据此声称独立编译通过。先导标题 `\par` 改为 `\newline` 后，29文件1214项／11强制链通过，隔离副本源JSON／MD不变、EPUB real_loss=0，整书XeLaTeX成功179页。夹具与目录锁的失败均留记录，未删源文件或绕过校验。仅证明先导标题编译能力，p187诗行、siia→süa与馆藏图版缺口另案，整书与Goal不闭环，未commit/push。


### 2026-11-14 病例303修后副本与独立复核边界

`controlled-case303/callme` 的源字更正只涉及1281.content，字段审计与其余1882块／structure／Stage1／raw清单不变证据见 `case303-siia/field-audit.json`。实际三格式已读回 `süa`，PART 1及p185诗行保持；real_loss=1是有意更正。修后readout=`8e16807bd6a6429585016d87773a5385`。

首次fresh attempt=`38f6eeba35694f91a92cea68444f49bc`／readout=`c18ed4cff76d4660bee31d5803c59169` completed，但prepare误取 `run.json.source` 的旧default-case300（Popo SHA=`684d0f3a…1815`），不构成修后复核，旧run保留。真实修后 `review-case303-r2` attempt=`4c44ca36cb8d4cce926c65c0629a362d`／readout=`01fc68011d884b48873a613eebb2b89e` completed，root0／SDK清理核验；work全文件SHA及baseline保持，EPUB实际含 `süa`。整书仍因p262馆藏图缺口不接受；模型未逐项证明该字，其质量门pass说法与readout的pending_evidence／accepted_exceptions=[]冲突，不采纳。修后复核的 `--source` 必须取旧run的 `run.json` 中 `work` 指向的当前工作目录；`run.json.source` 是该轮输入指针，可能仍是旧副本，不能代替它。新会话结束后仍须readout、宿主状态与实际产物核对；完成不等于接受。

病例304 p187段界扩展只登记为Proposed，不全局改变冒号／混合引号规则、不实现verse；病例196／197接口语义也未获实施。当前无生产代码变化，未重跑1214项链，默认能力与Goal未闭环，未commit/push。


### 2026-11-14 病例305默认验证进行中

跨页问号后ASCII词间空格的窄修已完成确定性验证：merge89项先RED后GREEN，29文件1215项、11强制链全exit0。隔离三格式只增加目标空格，EPUB只变chapter_001，源JSON保持，三书缓存管线／QC0、21组SHA一致，实际nav10／98／39及章首已读；第三missing_real=2保持。探针误报与修正另存，不把格式覆盖或测试通过当作整书验收。

默认 `default-case305/callme` attempt=`40137ead876d4582b45abaf9bd761852`／readout=`af59c7fc10dc4ea0a0048012094af55e` completed，root0／SDK清理核验，三格式均读回 `Oliver? which`。input的stage3_epub SHA=`6fc539d4…66c2`与当前文件一致。真实write标签审计为26 dry／28 apply，17配对、**11次apply缺独立dry**（9裁图、2重渲），不能采纳模型“写入均dry”。fresh attempt=`faad4097a408493596d4b9b63ecedaf8`／readout=`ba034327069b4455b785c41bbe6260a7` completed，work及baseline SHA保持；fresh另证p9出版者两行未送达，实际p262浅色行与306源字仍未闭合，整书不接受。其断词规则归因与Stage1原文冲突，不采纳。病例304／196／197仍未实施，新留出书不上传，未commit/push。


### 2026-11-14 病例307只读写入配对审计（完整链、默认与fresh已验，整书不接受）

`bca_runtime.events.summarize_write_calls` 以registry当前write标签审计同参数dry→apply，`readout` 在既有attempt_metrics携带结果；snapshot create按apply、diff/list忽略、rollback按dry_run，非法输入显式invalid。runtime51项通过，最终 `case307-write-audit/validation-r2/summary.json` 为 **29文件1217项、11强制链、全exit0、missing0**。真实case305仍26 dry／28 apply、17配对、11缺独立dry，readout=`bb8d3ca929604ab89a0ec96c3801c711` 的write_audit=false。三书缓存管线／QC0，21组SHA一致，实际nav **10／96／45** 及章首已读，四图注保持，比较real_loss均0，第三missing_real=2保持。

默认首次attempt=`f8efe88c9da44fecaa8c3faf78de6cb1` 因供应方无效JSON失败，失败readout=`752e70e9d9dc4cf78f8addbc24741072`，中间状态保留。同session恢复attempt=`8db7eed457304c0ab1be958200bae40d` completed，readout=`fcf26790860d4b85ad87d9939eed2212`，但25 dry／30 apply中有 **13次apply缺独立dry**，模型“全部先dry”不采纳。p9、PART I与306源字未闭合，整书不接受。fresh attempt=`3789fded87364e3bb54fe5733849265e`／readout=`6831f043c80a461185a2803b7d90b967` completed，root0／SDK清理核验，work及baseline SHA保持；fresh另证p2馆藏贴标缺失、PART I、两处多余引号和前页contd粘连，accepted_exceptions=[]，整书不接受；审计不新增工具、不阻止写入、不改book_accepted，未commit/push。


### 2026-11-14 病例308隔离来源样例与fresh边界

p9 idx20／21以两个after_id=19连续插回1896／1897，备份=`20261114-071147-e3ae`；EPUB／MD／TeX均按作者→FARRAR, STRAUS AND GIROUX→NEW YORK读回，footer身份保持。39／48／1216仅以aggressive改content恢复sunglasses、namesake、Christmastime和man-woman，备份=`20261114-071429-b866`，同块第二个正确man-woman保持，未扩大helper。p262浅色行裁图SHA=`d9a379ec69cdf6770303fe70625ff5cad6ddca650e1796e511f8880ef3e752be`，1883后插入1898，备份=`20261114-071828-4fd0`；原条码图和BPL保留，非可检索原字恢复，未新增图片身份契约。

1884块仅三个新增块与三个既有content变化，其余1878块、structure、Stage1及raw清单不变。三格式1809块missing0、consistent=true、断链0，比较real_loss=0／display_changes=3，修后readout=`af969397534c4f7cb7238a3b4116d032`。fresh prepare直接取controlled当前work，Popo SHA=`ec0333b3…48ab`，baseline仍为原普通草稿；attempt=`dfdb422c782a49ae9b2cb14095107294`／readout=`c78513c9ef3145ad8627cb3807ac3b51` completed，root0／SDK清理核验，p9与p262经独立复核，work及baseline SHA保持；质量门5条pending、accepted_exceptions=[]，整书不接受。仅隔离样例，未改生产代码或冒称另跑1217项链，默认来源类与Goal不闭环，未commit/push。


### 2026-11-14 病例196／197与来源覆盖口径

病例196的跨章同号候选仍全部medium，不能因结构dry-run通过就自动绑定。病例197的p276原页有 `Notes to Chapter 4` 与连续1–4号注文，但库存因1363字长注断run，Stage2又因refs/evidence不足不转换；`_classify_text_note_runs` 仍只接受blocks/toc_pages，缺少原始header证据入口，注节证据提案未获批准，不能只放宽1200阈值。两项未改代码、类型或bindings，继续Proposed。

`source_block_coverage` 只检查保留页原始 `type=text` 来源块，原始footer不在其内；`total=0` 不能代替p9出版者行或馆藏贴标的完整性。相关页仍须逐页 `popo_diff_stage1` 与原页证据，不新增全局footer门禁。两本新留出书仍未获上传授权，已见第三书不重复冒充新留出；后续只读核第三书missing_real=2，未commit/push。


### 2026-11-14 病例309第三书p4来源样例与fresh边界

`missing_real=2` 是p4副书名与作者未进入Popo，EPUB raw fallback已保留前两者而MD／TeX缺失，不是整页丢失。只插idx6／7／8为1933／1934／1935（before_id=9），备份=`20261114-074902-010d`，主书名idx5不重复插入、不新增标题语义。原1925块逐字段不变，structure／Stage1／raw清单保持，idx8仍为footer。

三格式重渲备份=`20261114-075003-adc4`，实际依次读出副书名、作者和出版社行，主书名不额外重复；1900被检块missing0、197注文一致、45nav断链0，QC missing_real=0，比较real_loss=0。修后readout=`6a00790ab05f40419ca4980690f463d1`。fresh prepare直接取controlled当前work，Popo SHA=`0012bada…6668`，baseline仍为原普通草稿；attempt=`9e6ee3be7a2b494daffd7e5704234962`／readout=`8374c44bc86746f0b9972c6cb4ca2a09` completed，root0／SDK清理核验，修后work及baseline SHA保持；格式／链接pass、QC0、45nav断链0、exam未执行，质量门pending，原草稿比较fail。独立复核另证p4主书名idx5未归账，来源摘要total=1；Notes段序／页眉／索引OCR等其他问题未闭合。仅隔离样例，未改生产代码或冒称另跑1217项链，默认来源类与Goal不闭环，未commit/push。


### 2026-11-14 病例310／311重页版式与出版社行（确定性验证、默认与fresh已验，整书不接受）

精确P1／P4输入取得66过／2挂；重页现要求至少两个普通块同文同型、归一化bbox各边差≤0.01，缺几何与孤块不删，连续脚注仅在原文及联合bbox一致时容许拆分。《民法总论》P555／P557页图与全块探针证明后页可判重，“原书缺页”相邻页不删。结构70项通过，最终 `case310-duplicate-pages/validation-r3/summary.json` 为 **29文件1222项、11强制链、全exit0**。

短出版社footer另由 `popo.convert._front_imprint_footer_ok` 在前15页、页底、全书唯一且下一页Copyright／Press互证时恢复text，source_label=footer与原始字段保持，转换67项先FAIL后全绿。三书缓存管线／QC0，nav7／98／41及章首、四照片注文已读，P4的idx5–8在三格式按原序送达且footer不并入版权段。默认attempt=`7ed576a621a84499b5d761250a473ca9`／readout=`e09628a12faf4ed995f8bbeaf22ec18e` completed，root0／SDK清理核验，P4四来源恢复、格式／链接pass、QC0，质量门pending、原草稿比较5个合成标签差异、exam未执行，整书不接受。写入审计6 dry／11 apply，仅4配对，另有7次apply缺独立dry，模型“均先dry”不采纳。原默认input未收录convert；runner现纳入 `popo/*.py`，新fake-host用例先FAIL后52项通过，fresh attempt=`c544d44d9fa445f4a2ffd93987afe2fb`／readout=`f2a3ab07c4a84b1f82ac37ba1b698e78` completed，root0／SDK清理核验，work／baseline／PDF与Popo SHA保持；格式／链接pass、来源total0，质量门pending、原草稿比较fail、exam未执行，整书不接受（7个nav缺项、697个marker未绑、索引OCR等）。67个代码指纹已核。整书、来源类与Goal不闭环，未commit/push。


### 2026-11-14 病例313索引OCR隔离恢复与同会话fresh（整书不接受）

block1929两处漏字由PDF文字层与原页裁图直接互证；不新增数字倒序匹配，因为合法缩写范围存在。仅以aggressive在隔离副本同块一次更正，备份=`20261114-090544-07c2`，重渲=`20261114-090545-6f8d`；1928块仅此块content改变，其余1927块、structure、Stage1/raw与附属关系保持。EPUB／MD／TeX已读 `112, 240–41n7`（TeX `240--41n7`）与 `to seem authentic`，consistent=true，比较real_loss=1保留有意识更正。修后readout=`d22e0e61edc045d6acd4edaa9de0df76`。fresh来自controlled实际work与原baseline，初次attempt=`a879304981484db6b8a88e43faf51750` 因供应方无效JSON失败，失败readout=`0a880211722c47e4b6c1e47b46a03f37`；前置审计误比绝对／相对路径已用resolve修正。恢复attempt=`aed4eb9e77364446b0367e81d23383f5`／readout=`3c45a2bf9d4b421ab0e81ec92c3b06a9` completed，root0／SDK清理核验，work／baseline／PDF与Popo SHA保持。fresh未逐项点名这两处索引更正，以实际三格式与字段审计为证，不冒称独立逐字确认。仅隔离样例，未改生产代码或冒称重跑1223项链，默认OCR类与Goal不闭环，未commit/push。


### 2026-11-14 病例314版权页CIP段界（确定性验证已验，默认进行中）

只清11／15.contd仍会被 `_should_merge` 误并，真实RED为应4段变2段。现仅对两个精确CIP首行标签拒绝自动合并，近似标签、地址续行与普通显式contd保持，两个CIP首行标签的显式contd不得跨标签；94项段合并全绿，完整链 **29文件1228项、11强制链全exit0**。隔离副本仅清这两条，备份=`20261114-091954-7cd8`，重渲=`20261114-092724-783e`；其余1926块、structure、Stage1/raw与9.contd保持，313索引更正保留。EPUB／MD／TeX独立段、consistent=true、real_loss=0，readout=`329bb87b76cd493780b16de9792202ea`。三书管线／QC0，nav10／106／41差异已读。第一次默认attempt=`f6e2b8d372b5440cbf11cc380daddede`／readout=`35a039d8ce49465ca4d3252da5a7855a` completed，CIP在EPUB独立但MD／TeX被旧contd合并，已补真实RED并阻断两个标签的显式contd；第二轮默认attempt=`c1a7de40d4a74d0e90c01ebbf7492f0d`／readout=`bab66724de3a4c79abb3209c4eb0060b` completed，所测两条CIP块间边界三格式保持，写入审计4 dry／4 apply全配对；独立fresh进行中，67个代码指纹一致；独立fresh attempt=`c61d82ec1b05481bbcc01258c417b360`／readout=`cb681b01ee824041b53e21cd057f90df` completed，所测两条CIP块间边界独立，work／baseline／PDF不变，p4出版社footer仍缺，整书不接受；段界类与Goal不闭环，未commit/push。


### 2026-11-14 病例315出版社footer只读投影（投影已实现，完整验证进行中）

第二次默认314的 `source_block_coverage.total=0`，但p4原出版社footer idx8未归账且三格式未单独送达；`_front_imprint_footer_ok` 为真且popo_diff只剩该块，不能以p5出版信息抵消。`diagnose` 新增有界 `source_imprint_coverage`，复用同一imprint判定、保留页范围和source_id归账，只提示复核，不自动插入或修改原质量门issues／验收状态。真实默认副本idx8候选total=1、scope=front，原text覆盖total=0且原issue类型不含imprint。真实出版社形状先因缺键取得RED，夹具保留页结构与排除范围修正后diagnose217项全绿；恢复source_id后应为0，普通页脚、无效bbox与排除范围为负例。314 fresh attempt=`c61d82ec1b05481bbcc01258c417b360`／readout=`cb681b01ee824041b53e21cd057f90df` completed，所测两条CIP块间边界独立，work／baseline／PDF不变，但footer仍缺。`case315-imprint-coverage/validation/summary.json` 为 **29文件1230项、11强制链、全exit0、missing0**；三书缓存管线／QC0、21组SHA一致，最新nav10／111／42及差异逐项已读。默认attempt=`29f78ebcc12142528298ab6c047751f4`／readout=`f30fc1d789864f5ea2c32a18988b3e0c` completed，p4原图与实际三格式出版社行顺序已核，QC0、格式／链接pass，质量门pending、exam未执行，TeX未编译。默认5 dry／8 apply仅3配对，5次apply缺独立dry。fresh attempt=`8f825f489bc94847a3df1ee6c5b8ece9`／readout=`754b8e5ac3c9447baee676fb5d994a0b` completed，67指纹一致且prepare来自当前默认work、原baseline保持；root0／SDK清理核验，匹配进程为空，零写入，work／baseline／PDF与默认修后版本一致。格式／链接pass、QC0、imprint total0，质量门pending、原草稿5项标签差异false、exam未执行。独立确认出版社行，但注124转义候选、7个小节及段界仍开放，整书不接受，整书与Goal不闭环，未commit/push。


### 2026-11-14 病例316隔离源字修正的fresh边界

注124的 `\*Torture and Democracy\*` 经p227原页与 `ElectraLTStd-Cursive` 字体证明为源层转义／斜体标记问题，不新增全局去星号或正文斜体规则。controlled从315默认实际work准备，baseline为原普通草稿；仅612.content经aggressive更正，备份=`20261114-104519-b6ac`，独立重渲备份=`20261114-104520-3048`。其余1928块、structure与Stage1/raw不变，EPUB block_index=144及MD／TeX已读纯文本，比较real_loss=0。修后readout=`fbe1c3f4450e44dab21f4a24bd8f65d8`。fresh来自controlled当前work及原baseline，修后Popo SHA=`ae20aea52c8dc2377a2a8f82d8d5405d2d01f93a553bd3e0f125c85d8fe75f97`，fresh attempt=`3ab8e4d679e747e99719dd163a0ce5f2`／readout=`4c2a6ddb435b4d4695209d1a6fcf2b48` completed，67指纹一致；root0／SDK清理核验，匹配进程为空。一次pdf_crop_image被write_denied拒绝，work／baseline／PDF与controlled修后版本保持，零实际写入。MD合法转义与EPUB／TeX可见反斜杠分开记，不称默认OCR或整书闭环，未commit/push。


### 2026-11-14 病例317显式Notes编号text段界

病例317只改共享renderer的自动合并边界：显式Notes中的普通text编号块不参与自动回捞，显式contd与非Notes路径保持；不改类型、绑定或来源字。真实RED与负例见 `case317-note-paragraphs/{red,red-target,green}.log`，完整链为 **29文件1232项、11强制链全exit0、missing0**。三书缓存管线／QC0，nav10／122／45、章首与四照片注文已读；与315版比较real_loss均0。controlled仅重渲且原JSON不变，注37–43三格式各自独立，注124和出版社行保持，readout=`d63548720a524b95977f49b0216e2c52`。默认attempt=`0bd527f98c114e9e87ee545abec5b5a5`／readout=`a09c1a3282a141618316ed0ae0b6f562` completed，从固定普通草稿启动，67指纹一致；实际注37–43三格式独立且712–718身份未改。默认6 dry／5 apply仅2配对、3次缺独立dry。fresh attempt=`2f8fc40ff0dc401b86da512c3e49a421`／readout=`8f7228320a0e442d8d03d31f9f8351fa` completed，67指纹一致，零写调用，root0／SDK清理核验，匹配进程为空，work／baseline／PDF与默认修后版一致。质量门pending、原草稿5项标签差异false、exam未执行，fresh未逐项点名注37–43，另证 `$2`、书目破折号、标题与绑定问题，整书与Goal不闭环，未commit/push。


### 2026-11-14 病例318书目显式ref_text续段

病例318只在显式bibliography的raw渲染视图消费ref_text显式contd；相邻页与相邻id、唯一source_id和原文校验缺一不可，不打开全局合并或改变角色。真实 `generate_epub` RED后，前后页41／段合并96／脚注16／导出88通过，完整链 **29文件1234项、11强制链全exit0、missing0**。三书缓存管线／QC0，nav10／98／42及章首、四照片注文已读；第三书保留已证断词的real_loss=1，其他两书0。controlled仅重渲且源JSON不变，EPUB179完整书名、180独立Lam，注37–43、注124和出版社行保持，readout=`79aadbbbb0a9467da7ec3d0660310948`。默认attempt=`ea8893c937f44ddba79b69ebee88172c`／readout=`611d563d9c1c424eb07029112e8509e1` completed，从固定普通草稿启动，67指纹一致；EPUB179完整 `Singapore's Old Guard`、180独立Lam，ref_text关系与原文未改。默认7 dry／5 apply，4组配对，render_outputs缺独立dry。原草稿5个标签差异＋断词项共6项，false保留。fresh attempt=`3726e5fdd5e74e80ac318501e2df4714`／readout=`b656a7abd3bd46bc9c6029a20cb9bf19` completed，67指纹一致，零写调用，root0／SDK清理核验，匹配进程为空，work／baseline／PDF与默认修后版一致。质量门pending、原草稿6项已归因差异false、exam未执行；另证索引跨条合并与 `Dis-` 重复、印刷目次排除和OCR错字，整书与Goal不闭环，未commit/push。


### 2026-11-14 病例319隔离源字修正的fresh边界

p54 `$2` 与p299／316的三个U+2014经原页及文字层互证，fresh的两个横线建议不采纳。controlled从318修后work准备，baseline不变；126／1222／1552仅以aggressive改content，备份=`20261114-115710-e66a`，独立重渲备份=`20261114-115712-f8fb`。其余1926块、structure与Stage1/raw不变，EPUB `$2` 与两处 `———.` 均读回，consistent=true，与318比较real_loss=0。修后readout=`4c04cee62b5549dc8a75743ba1482983`。fresh attempt=`96b55832d7204ad9999a82e63bfcb7c5`／readout=`782baf188e2543b6b64d5a1d404a2e88` completed，来自controlled当前work及原baseline，67指纹一致，零写调用，root0／SDK清理核验，匹配进程为空，work／baseline／PDF与controlled修后版一致。fresh未逐项点名 `$2` 与两处横线，以实际三格式与字段审计为证，整书不接受。只证明隔离样例，未改生产代码或冒称重跑1234项链，整书与Goal不闭环，未commit/push。


### 2026-11-14 病例320索引段界与重复片段

`stage3_export.build_units` 仅显式index向 `_render_popo_body` 传入 `preserve_index_blocks`，普通text源块不走自动回捞；合法显式contd、其他范围和源数据不变。真实RED后段合并98／前后页41／脚注16／导出88通过，完整链 **29文件1236项、11强制链全exit0、missing0**。三书管线／QC0，nav10／98／41与章首、四照片注文已读。隔离副本仅删除已被完整下一条包含的 `Dis-` 尾部并清1618／1625错误contd，其余1927块与源文件保持，Academy仅一次、Chirac独立，比较real_loss=1保留有意去重，readout=`29229747552d45eb9312587a12a3af64`。默认attempt=`a08f4f60c1cb4bb2beddb5c160803b08`／readout=`49e6c1ba1df34d9b8d8cc642d135dacc` completed，67指纹一致；按稳定source_id核对，默认未改重复尾部或错误contd，EPUB边界正确而MD／TeX缺陷仍在，不能宣称默认字段处置完成。fresh attempt=`51bd6171431f40a681bbe943d503876f`／readout=`c6b5e9dfd59849d291e94f76a0f5a2d3` completed，67指纹一致、零写入、root0／SDK清理核验，work／baseline／PDF保持。未逐项确认索引目标，以实际三格式及source_id审计为证；paragraph_continuation review20仍待核销，印刷目次可由nav抵消的意见不采纳。整书与Goal不闭环，未commit/push。


### 2026-11-14 病例321续写review执行约束（完整链与默认已验，fresh进行中）

`workflow.txt` 要求 `paragraph_continuation` review按原页及实际三格式逐项核销；`contd_chain=0` 仅为其正文范围，不证明前后页无续写问题；不自动清除contd。真实默认320已有20条review，模型只总结正文contd_chain的0候选。新增提示组装测试先RED六个缺失断言，最小修改后runtime53项全绿；完整链 **29文件1237项、11强制链全exit0、missing0**。默认从固定普通草稿启动，除workflow外66个输入指纹不变；三书缓存管线／QC0、21组SHA一致，实际nav **10／98／46** 与各章首已读，三书real_loss=0。普通第三书无独立Notes，37–43在chapter_010三格式粘连，保留负例；书目断词与p4保持。默认与fresh仍待完成，不把提示变化冒称类闭环，未commit/push。


### 2026-11-14 病例321默认执行与隔离残片样例（fresh进行中）

默认attempt=`1fec134ac59e4053863d3375c0f1fe57`／readout=`688f239ed8fe4557bf491599fd3795bd` completed，两个错误contd已清、Chirac三格式独立，实际nav48含7个恢复小节；`Dis-` 残片仍在，7 dry／9 apply仅6配对、3次缺独立dry。隔离副本仅改1618.content删除该已被完整下一条包含的残片，其余1928块及structure／Stage1不变，三格式无残片、Chirac独立，比较real_loss=1为有意去重，readout=`eff3013d589d4722b5b2322d7a2042ed`。默认部分改善＋隔离样例，不是索引类或整书闭环；默认fresh进行中，隔离fresh未启动，未commit/push。


### 2026-11-14 病例321两份fresh封存

默认fresh=`32d6138731d244409ff7b1254a076d52`／`c6121119c5104c8484b47127b8c0417b`，隔离fresh=`66a5e36b0bbd48aba44512cbb1bc1062`／`fb557eb417594d24ba21e55d30307b54`，均completed、67指纹一致、零写入、root0／SDK清理核验，work／baseline／PDF保持。隔离审计先误读默认readout，改为强制run归属后重验通过，未采用错误审计。fresh未逐项确认索引目标，以实际三格式和字段审计为证；小节层级、目次、源字、logo及注文架构另案，整书与Goal不闭环，未commit/push。


### 2026-11-14 病例322出版社logo与footer恢复（完整链与隔离样例已验，默认／fresh进行中）

`_prefer_popo_page_content` 新增source_id对应原 `_idx`、唯一bbox且仅去除 `↘`／空白差异的恢复footer分支；source_label=footer保持，错误索引／任意改写不动作。真实43项先RED一个正例，文字同步＋角色恢复计数=2修正后GREEN，完整链 **29文件1239项、11强制链全exit0、missing0**。隔离1936仅content变，1937为真实logo图，其他1928块及structure／Stage1不变，重渲备份=`20261114-134239-b2ae`。三格式图SHA一致、consistent=true；EPUB为图在文字前（bbox定序），MD／TeX在文字后，比较real_loss=1为伪箭头删除。readout=`08b5a6168dbb4daeba418066af20fe83`。三书管线／QC0，nav **7／98／43** 与章首已读，差异及额外back_03保留。默认与fresh进行中，整书与Goal不闭环，未commit/push。


### 2026-11-14 病例323半书名误删与隔离恢复（fresh进行中）

默认322误将p14居中大号THE CHINA MODEL当页眉删除。隔离副本仅以stage1 idx46恢复新1937(title,level1,before_id=40)，备份=`20261114-135955-f438`；两种整树dry-run均added20／removed10，均未应用。实际EPUB形成独立chapter_001半书名，位于ACK与Introduction之间，42 nav、0断链，MD／TeX同序；三格式missing0、consistent=true、real_loss=0，重渲备份=`20261114-140141-d71d`，readout=`8028f661d82449b78b42024a4a01c7b9`。未改生产代码，只证明隔离恢复；默认322还未修logo与索引contd，整书与Goal不闭环，fresh进行中，未commit/push。


### 2026-11-14 病例322默认与隔离fresh最终边界

隔离fresh=`41ef687e15ef454f81d15edb847a99af`／`ee9e99e434ee492aafd44fcda5bfef28` completed，确认1936文字与1937社标图恢复。默认322=`cfcb13fbb5f149d6a5dbb3438d8e38f4`／`151a17a7c3de4fda80b233cc64d71fb9` completed但未修logo、索引contd并误删p14，10 dry／12 apply仅2配对。默认fresh=`281d4d47ef1f4d568e5fe8df32b90253`／`7949162041424a4bbc81208f301bb1a7` completed，仍证 `↘` 与索引重复；p14可省略的意见被原页与病例323否定。相关43项复验全绿，完整链29文件1239项；只称窄守卫与隔离样例，不称默认、整书或类问题收敛，未commit/push。


### 2026-11-14 病例323 fresh最终边界

fresh=`eaaddcd27a3e4b028f87d7cdb79172ef`／`4ebdde8678464ccdb6592751e9afab60` completed，独立确认p14半书名在chapter_001，42 nav、0断链，MD／TeX顺序正确。67指纹一致、零写入、root0／SDK清理核验，work／baseline／PDF与controlled修后版一致。整书不接受；隔离恢复不提升为默认标题类闭环，未commit/push。


### 2026-11-14 病例324索引源字隔离修正（fresh进行中）

p333原图与文字层明确 `112, 240–41n7`、`to seem authentic`。controlled从323修后work准备，原baseline不变；仅aggressive修改1929.content，备份=`20261114-141251-75fe`、重渲=`20261114-141252-20ee`，其余1928块及structure／Stage1不变。EPUB块320与MD／TeX均读回原字，consistent=true、nav42，比较real_loss=1为有意源字更正，readout=`4be8e99f6e1e4e3e9e5d574447f58242`。仅隔离样例，未改生产代码或冒称重跑1239项链，不称默认OCR／整书／Goal闭环，fresh进行中，未commit/push。


### 2026-11-14 病例324 fresh最终边界

fresh=`22223faf15124f11a8439bf3c93bfa67`／`7f3f69d1ca5644d789b3a6a5d100ec65` completed，67指纹一致、零写入、root0／SDK清理核验，work／baseline／PDF保持。未逐字确认两处索引更正，以原页、字段审计和三格式实读为证。整书不接受；仅隔离源字样例，未改生产代码或冒称重跑1239项链，未commit/push。


### 2026-11-14 病例325印刷目次来源恢复（隔离样例与fresh进行中）

p8的CONTENTS、10条章目与页码不能由自动nav抵消。controlled从324修后work准备，原baseline保持，仅 `structure_set(front_matter[3].keep=true)`，备份=`20261114-142204-16c5`，独立重渲备份=`20261114-142205-1a55`；其余structure、Popo／Stage1保持。front_03及MD／TeX均含全部章目与页码，半书名与p333更正保持，consistent=true、nav43／0断链、real_loss=0，readout=`9facbd6ad244443f8d3b41a9728e6f66`。仅隔离来源样例，未改生产代码或冒称重跑1239项链，不称默认来源类闭环，fresh进行中，未commit/push。


### 2026-11-14 病例325 fresh最终边界

fresh=`5e3710d734cf479ab7400068f6de3ef6`／`8cefcada2e7c44f7974d1b9c6ec5f0b1` completed，独立确认p8印刷目次及页码在front_03送达，43 nav、0断链。67指纹一致、零写入、root0／SDK清理核验，work／baseline／PDF保持。整书不接受；仅隔离来源样例，不称默认来源类闭环，未commit/push。


### 2026-11-14 病例326七个小节level恢复（隔离样例与fresh进行中）

7个level=-1的小节经原页与同型块证明应恢复level3。controlled从325修后work准备，原baseline不变；仅改134/201/217/245/267/298/311.level，备份=`20261114-143118-711b`，独立重渲备份=`20261114-143119-5117`。其余1922块、文字、title_level、source_id、structure／Stage1保持。原始XHTML证明h4均为body直接子元素，50 nav、0断链；MD／TeX层级正确，consistent=true、real_loss=0，readout=`20aabeee20294bf99e61523e76230099`。`epub_inspect(read)`漏列目标标题另记为读取差异。仅隔离样例，不称默认标题类闭环，fresh进行中，未commit/push。


### 2026-11-14 病例327注181身份恢复（隔离样例与fresh已验，整书不接受）

p233原页证明181与180/182为普通注文。controlled从326修后work准备，原baseline不变，仅将672.type改为page_footnote，备份=`20261114-144419-cbe1`、重渲=`20261114-144420-25b8`；其余1928块与structure／Stage1保持。inventory确认Chapter 1注节恢复1–182，实际EPUB在180/182之间且class=footnote，MD／TeX同步，consistent=true、nav50、real_loss=0，readout=`7863b3c02b714fcc9a04e4e00c6281d1`。仅隔离身份恢复，不批量改型、不新增绑定、不实施病例196/197，fresh进行中，未commit/push。


### 2026-11-14 病例326 fresh失败恢复与最终边界

首次fresh=`d79ea4af685b4eb4806e298782bdb254` 因MALFORMED_RESPONSE失败，readout=`ff357e73d6e443ae8e302a4f235c02b2`。恢复fresh=`93042991a6eb4afbb64a8e5803cf411f`／`a9fef09b69e94605b475629283d0078a` completed，独立确认50 nav及7个h4，67指纹一致、root0／SDK清理核验，work／baseline／PDF保持。`snapshot(list)`拒绝单列非写入操作，SHA证明无实际写入。仅隔离恢复，不称默认标题类闭环，未commit/push。


### 2026-11-14 病例327 fresh最终边界

fresh=`9f6a965cadbe4f8892ed061469739993`／`4b4e96211cc041beaad67d0d1b721e50` completed，book_accepted=null。宿主审计本轮确认67指纹一致、零写入、root0／SDK清理核验，work／baseline／PDF与controlled修后版一致。质量门pending、比较fail、exam未执行，整书不接受。仅隔离身份样例，不改生产代码或冒称重跑1239项链；索引contd／拆词及196/197另案，未commit/push。

### 2026-11-14 病例328注节标题level（隔离准备）

六页原图证明NOTES下六个分节标题层级，主463保持level1。拟仅修改464／483／674／864／1049／1115.level=1→2，其他字段与structure／Stage1不变，从327修后work准备且原baseline不变，不整树重建。此为外层隔离数据操作，不是新自动标题规则；实际三格式、nav、注文守恒及fresh待验。


### 2026-11-14 病例328注节标题与非空NOTES导出（完整链、最终重渲与fresh已验，整书不接受）

controlled从327修后work准备，原baseline不变，仅464／483／674／864／1049／1115.level=1→2，备份=`20261114-150642-27aa`；其余1923块、文字、type、title_level、source_id与structure／Stage1不变，主463不变。初渲EPUB层级正确，但MD／TeX主NOTES被分类label覆盖。`stage3_export._extra_units` 现仅精确非空NOTES首单元保留源标题；无源标题负例保持，普通后页及EPUB路径不变。真实测试先RED后GREEN，导出90项全绿；完整链 **29文件1241项、11强制链全exit0、missing0**，三书缓存管线／QC0、21组SHA一致，实际nav **10／98／43**、章首与四照片注文已读，第三书3项历史差异保留false。最终重渲=`20261114-152231-bd3b`，三格式主／子层级正确，注181身份及Chapter1完整1–182注节、50 nav／0断链、real_loss=0保持；最终controlled readout=`ea753279d5684b5fb54c17333fced589`。辅助脚本递归、误设锚点、readout指针遗漏均保留，不重复改书。fresh readonly从最终冻结副本启动，不热改生产代码；仅隔离样例＋精确导出窄修，不称默认标题类／整书／Goal闭环，未commit/push。


### 2026-11-14 病例328 fresh最终边界

fresh=`034635a238de48158bdfda4c093e29de`／`cfcbe67bfa7d40d7a66d001baf35d507` completed，book_accepted=null。直接宿主审计确认67指纹一致、零写入、root0／SDK清理核验，work／baseline／PDF与最终controlled一致。独立报告未逐项核实六处标签／TeX命令，以本轮实物和RED→GREEN为证；索引1618／1625由329另案，注文绑定与角色未闭合，nav建议不擅自扩大。整书不接受，未commit/push。

### 2026-11-14 病例329索引contd与拆词（隔离样例及fresh已验，整书不接受）

七张原页证否五条索引contd。controlled从328最终work准备，原baseline不变；1618清contd并精确移除已被1619完整包含的整行拆分重复片段，另清1625／1656／1724／1875.contd，备份=`20261114-153119-16d6`，重渲=`20261114-153121-48ba`。其余1924块、source_id、structure／Stage1不变。三格式Chirac独立，democracy／India／representation页续标保留且不再嵌入前段，`decentralizaIndia (cont.)`清零；50 nav／0断链、注181与Chapter1完整1–182注节保持。比较real_loss=1为有据去重，保留false；controlled readout=`0054b45f67c3435e810147746e85a9b1`。源字守卫逐条证据拒绝与辅助验收错误均保留，未重复写书。仅隔离样例，不全局清contd、不实施167/196/197、不重跑1241项链；fresh进行中，整书与Goal不闭环，未commit/push。


### 2026-11-14 病例329 fresh最终边界

fresh=`f15845e1b8cf4612be007bcbbbc0742a`／`e8442ddb1a35481d8fbd393289462bad` completed，book_accepted=null。直接宿主审计确认67指纹一致、零写入、root0／SDK清理核验，work／baseline／PDF与controlled一致。独立报告未再报五组错误contd；出版社伪箭头由330另案，注文零链接和索引断词版式边界保留。整书不接受，未commit/push。

### 2026-11-14 病例330出版社logo与伪箭头（隔离样例及controlled fresh已验，默认fresh进行中）

p4原页与本副本400dpi裁图确认真实社标，未混入出版社文字。controlled从329最终work准备，原baseline不变；1936仅content改为两行出版社原字，source_id／footer保持，更新=`20261114-154027-6c08`；新image id=1938，不覆盖1937半书名，插图=`20261114-154028-9052`，重渲=`20261114-154029-47c7`。其余1928个既有块、structure／Stage1不变。EPUB图在文字前，MD／TeX在其后，三格式图SHA一致；50 nav／0断链、Chapter1完整1–182注节与此前修正保持。比较real_loss=1为伪箭头删除，false保留；controlled readout=`d5df7dd143224f91944114d7181ce388`。仅隔离样例，未改生产代码或冒称重跑1241项链。默认330从原普通草稿启动，67实际指纹核验通过；历史预检异常保留，不称并发回滚。默认与controlled fresh进行中，整书与Goal不闭环，未commit/push。


### 2026-11-14 病例330 controlled fresh最终边界

fresh=`d2be3a3a33e9410f9dba29513863c8f1`／`5dad62528047480c9913707663bfd9b9` completed，book_accepted=null。直接宿主审计确认67指纹一致、零写入、root0／SDK清理核验，work／baseline／PDF与controlled一致。独立报告确认p4文字1933–1936与社标1938、三格式同图SHA及源id；TeX小图放大、索引标签／断词、注文零链接与元数据问题保留，整书不接受。仅隔离来源样例，未冒称重跑1241项链，未commit/push。

### 2026-11-14 默认330实际结果与fresh进行中

默认attempt=`632c93d315194e12ab84e181910badfc`／readout=`2093e692b93b4b5b8c65971f9088ce2a` completed，原baseline／PDF与67指纹保持。实际新增1933–1936，13个既有块只改7个level、2个type、4个content；p4来源、7小节、注181、p215 header和4处加工残留送达，48 nav／0断链、格式一致。仍有1936伪箭头无logo、1937未恢复、目次keep=false、六注节level1／h2、索引错误contd和Chirac／India粘连、注文零绑定。多次render_outputs／structure_rebuild缺独立dry，不能采纳“每次先dry”自述。默认fresh进行中，整书与Goal不闭环，未commit/push。


### 2026-11-14 默认330 fresh最终边界

fresh=`c9039687d62147eca0010cbc8587f880`／`ceec04355a59460888308debd7f275d7` completed，book_accepted=null。直接宿主审计确认67指纹一致、零写入、root0／SDK清理核验，work／baseline／PDF与默认修后版一致。独立报告证p8目次未送达、伪箭头、1618重复与索引粘连；p299 `____`／`——` 为待核源字候选，不自动更正。质量门pending、比较fail、exam未执行，整书不接受，未commit/push。

### 2026-11-14 病例331默认工作流增量（RED→GREEN已验，完整链与默认回合进行中）

默认330未修目次、注节子级与社标，fresh也证目次缺口。`bca_runtime/workflow.txt` 仅补执行约束：keep=false逐页复核，自动nav不能替代印刷目录及页码，确有来源页时structure_set恢复keep=true；图形社标不等于OCR箭头文字，真实裁图并保留来源id／角色；原页证为注节而非正文新章时主标题level不变、仅恢复其子级level并核三格式。title_level不能代替页图，不自动全局升降级、不新增索引匹配语义、不为导航重建整树。两个新runtime测试在旧提示上9断言失败，补后55项全绿；完整链、三书与默认331进行中，未证明默认执行改善，未commit/push。


### 2026-11-14 病例331确定性验证（完整链与三书已验，默认回合进行中）

`case331-workflow-roles/validation/summary.json` 为 **29文件1243项、11强制链全exit0、missing0**。三书缓存管线／QC0，21组SHA一致；实际nav **10／96／40**、各章首及四照片注文已读，先前口头误写98／43已更正。英文／朱书real_loss=0，第三书3项历史差异false保留。默认331只比330多workflow.txt指纹，真实执行是否改善未验收，未commit/push。

### 2026-11-14 病例332参考文献重复作者长横线（隔离样例及fresh已验，整书不接受）

p299原页、高清局部和文字层证明应为三个U+2014 `———. “On Meritocracy and Equality.”`。controlled从330最终work准备，原baseline不变；仅1222.content恢复3-em dash，source_id／ref_text保持，备份=`20261114-161952-a4b1`，重渲=`20261114-161954-e47d`。其余1929块不变，三格式读回原符号，50 nav／0断链、Chapter1完整1–182注节保持，比较real_loss=0，controlled readout=`f331779f29a94385916aa6f5aceccca7`。仅隔离源字样例，未改生产代码或冒称重跑1243项链，不全局替换下划线；fresh进行中，整书与Goal不闭环，未commit/push。


### 2026-11-14 病例332 fresh最终边界

fresh=`a188a2125ec94d978b1703ae393192f0`／`91a215cc5de644ffb08101c73203735d` completed，book_accepted=null。直接宿主审计确认67指纹一致、零写入、root0／SDK清理核验，work／baseline／PDF与controlled一致。原页、文字层和三格式证明重复作者条目为三个U+2014，模型报告的两个破折号不覆盖该事实。TeX小图放大、注文零链接与索引版式仍开放，整书不接受，未commit/push。


### 2026-11-14 默认331实测进展与未决根因（fresh进行中）

默认attempt=`60fe064c64164b2288a573cf55c447b7`／readout=`398e5826d8d44877a2fb8b0a95ab413a` completed，67指纹与baseline／PDF保持。自主恢复p4四块及footer原字、目次keep=true、六注节level2、七小节、p215 header及加工残留，nav50／0断链，NOTES h2→h3。仍有七小节level2与同型level3不一致；672.type=text且无footnote类；社标裁图因TeX满版宽被移除；索引错误contd和Chirac／India粘连、注文零绑定。工具事件12 dry／11 apply，render_outputs为1 dry／3 apply，不采纳“全部独立配对”自述。默认fresh进行中，整书与Goal不闭环，未commit/push。

### 2026-11-14 病例333小幅Popo资产TeX尺寸（测试RED已完成，fresh后实施）

默认331因小社标被拉满版心而移除来源图，330／332 fresh也独立指出同问题。拟仅对 `_popo_asset_path` 有效且bbox在0..1内、宽度>0且≤0.25的image块向TeX传原页相对宽度；普通图片、大图、非法／缺失bbox保持原值。三个真实块级测试覆盖0.074小图、较大图、非法bbox，旧实现仅小图RED，负例保持。待默认331 fresh结束再改生产代码并跑完整链，不扩大图片排版语义。


### 2026-11-14 默认331 fresh最终边界

fresh=`e788cfd91c1c481fb1137ed7b1d33090`／`2638b8af7e0b434f825e3bc05874b62b` completed，book_accepted=null。直接宿主审计确认67指纹一致、零写入、root0／SDK清理核验，work／baseline／PDF与默认修后版一致。独立报告证七小节被压成与父节同级、社标被略去、p14合成标题、索引contd／错字及零注链。整书不接受；333另处理小图，196/197保持Proposed，未commit/push。

### 2026-11-14 病例333小幅Popo资产TeX尺寸（完整链、三书与编译页已验，默认与controlled fresh进行中）

`stage3_epub` 仅对有效Popo资产且归一化bbox宽度>0且≤0.25的image块附加 `data-popo-width-frac`；`stage3_export` 仅对该有效值使用原页相对宽度。普通图片、大图、非法／缺失bbox和表内图片保持旧路径。三个真实块级测试在旧实现上仅小图RED，修后导出93项全绿；完整链 **29文件1246项、11强制链全exit0、missing0**。三书缓存管线／QC0，21组SHA一致，实际nav **10／98／41**、章首及四照片注文已读；英文／朱书real_loss=0，第三书3项历史差异保留false。controlled仅重渲，备份=`20261114-164508-4bd1`，TeX为 `width=0.074000\linewidth`，三格式图SHA一致，块／structure／Stage1不变、比较real_loss=0，readout=`3177ac67d5b3486c96626a3f62ddaa5f`。XeLaTeX exit0／329页，实际书名页亲读不再拉满版心；无 `Missing character` 日志，其他排版警告不伪称清零。仅合法小幅Popo资产，非图片类闭环；默认与controlled fresh进行中，整书与Goal不闭环，未commit/push。


### 2026-11-14 病例333图注去重缺口（新增RED，待修）

首轮小图／大图／非法bbox与完整链1246项通过后，自审补真实 `image_caption` 同文反例：`_drop_duplicate_img_captions` 以 `("img",src,"")` 重建事件，丢弃inline及 `data-popo-width-frac`，TeX回到 `width=\linewidth`。证据 `case333-small-image-size/caption-width-red.json`。拟仅保留原事件inline和宽度元数据，空alt去重行为不变，普通图片不变；当前模型不热改代码，修后重跑完整链与真实三格式。不能把小图首轮通过误写成图注路径已闭合，未commit/push。


### 2026-11-14 病例333 controlled fresh边界

fresh=`39c5849fae68410e86c239baeb5e0006`／`7bc3c6739a874c798cf62c898613189b` completed，book_accepted=null。直接宿主审计确认67指纹一致、零写入、root0／SDK清理核验，work／baseline／PDF与controlled一致。独立确认社标三格式同图、h2 NOTES→h3注节及既有层级恢复，来源小图已保留；版权页段界、注文链接与图注去重宽度缺口仍开放。整书不接受，默认与图注去重窄修待完成，未commit/push。


### 2026-11-14 病例334出版社图形来源覆盖检测（正反例已验，最终链与默认回合进行中）

默认333无image块或资产却移除伪箭头，旧 `source_imprint_coverage` 只认source_id。现仅对同source_idx且除↘与空白外原文完全相同的更正，检查有效同页资产及图形中心是否落在原footer bbox，允许裁图留白。原始箭头文本保留不强迫补图，其他改写、错误位置／不存在资产不误报通过或诬告，status沿用原质量门。三个测试先RED后GREEN，诊断223项全绿；真实默认缺图=1、controlled有图=0。千分位bbox误用、裁图留白及原箭头文本负例均按真实失败收窄。最终链与三书管线进行中，默认334从原普通草稿准备，未证明主动补图或类闭环，未commit/push。


### 2026-11-14 病例334最终确定性验证与默认回合进行中

`case334-imprint-visual-gate/validation-final/summary.json` 为 **29文件1253项、11强制链全exit0、missing0**。三书缓存管线／QC0，21组SHA一致；实际nav **10／97／41**、章首及四照片注文已读。英文／朱书real_loss=0，第三书3项历史差异false保留。真实默认缺图 `source_imprint_visual_unaccounted=1`、controlled有图=0，原质量门status保持pending。默认334从原普通草稿启动，等待实际图形资产、三格式和fresh，不称来源类闭环，未commit/push。



### 2026-11-14 默认334实物与fresh输入冻结

默认attempt=`1b333a8d34fd47acb1e8e7e97d49b339`／readout=`09b2cdeb2efe46a888cb518ab630f8e2` completed，67指纹零差异、baseline／PDF保持。主Agent直接核1936的 `:8` footer来源、1937的真实同页图片及 `source_imprint_coverage.total=0`；EPUB／MD／TeX各一次同图SHA `0ed8db0a…36dee87`，134×120，TeX原比例宽度0.054且保留高度约束。41项nav、front_01与注节h2→h3已读。模型自述不作为资产与覆盖真值。

新的默认readonly fresh从该work、原baseline和PDF准备，67输入指纹零差异，运行期间不热改生产代码；尚无fresh完成或宿主审计结论。默认仍有目次排除、七小节level=-1、672为title、索引／注文及6项比较差异，整书不接受。仅默认图形来源检测与恢复样例已验证，196/197不实施，新留出书未获上传授权，未commit/push。


### 2026-11-14 默认334 fresh最终边界

fresh=`589f58a47512435daae29647f54a24e7`／readout=`7e28fff7929743d58c7545002152ca9c` completed，book_accepted=null。直接宿主审计67指纹零差异、零真实写入、root0／SDK清理核验、匹配进程为空，work／baseline／PDF与默认修后版一致；无写入或非写dry-run拒绝。QC0、格式／链接pass，质量门pending、比较fail、exam未执行。独立确认社标及出版社文字，仍证目次、七小节、672、索引与零注链问题；1115实际level2／h3，不采纳fresh相反说法。整书不接受，仅默认图形样例成立，196/197不实施，未commit/push。


### 2026-11-14 病例335目次排除投影与默认复跑

`diagnose` 新增 `source_toc_exclusion_coverage`：仅对 `type=toc+keep=false` 的有效范围列页／现有Popo块线索，最多32项，原质量门不变，不自动恢复。工作流要求修复前逐项核销，不能以用于nav、有意省略或format consistent代替三格式送达。真实334缺字段→total1，11块与原gate SHA／work清单不变；诊断229项、runtime56项先RED后GREEN。完整链 **29文件1260项、11强制链全0**，三书缓存管线／QC0、21组SHA一致，实际nav10／108／42及章首、四照片注文已读。默认335从固定原普通草稿启动，67指纹仅诊断／workflow变化；尚无默认和fresh结论，整书与Goal不闭环，未commit/push。


### 2026-11-14 默认335实物与fresh启动

默认attempt=`9b1503af2e304a2c963060063fb89bfb`／readout=`a81e8b1ae8c64672a40882cab3d5c109` completed，67指纹、原baseline／PDF保持。structure_set dry→apply恢复keep=true，摘要0；主Agent核EPUB／MD／TeX全部11块及页码，42 nav／0断链，TeX硬换行不是缺失。新社标146×151、三格式同SHA `a7ecc466…8c`、TeX宽0.079；注181实际footnote。英文p13原页为PART I而非目次，朱书p2为完整目次，投影只提示复核不自动恢复。七小节level=-1、索引、零注链与p14移除仍开放，整书不接受。popo_update 7 dry／5 apply、render 0 dry／3 apply，不能采纳全配对自述。fresh已从默认冻结副本启动，尚无独立审计，未commit/push。


### 2026-11-14 默认335 fresh最终边界

fresh=`c56b92de62e64d4eb8fc6bfe73fdb16d`／readout=`3d1a7f50d84b4da3a836b61a26d0ec45` completed，book_accepted=null。直接宿主审计67指纹零差异、零真实写入、root0／SDK清理、匹配进程为空，work／baseline／PDF与默认修后版一致；无非写dry-run拒绝。QC0、格式／链接pass，质量门pending、比较fail、exam未执行。独立确认目次与页码改进，仍证索引来源数字／文字、contd／断词、七小节和零注链；p14无排除记录不关闭。仅默认目次恢复样例已验，整书与Goal不闭环，未commit/push。


### 2026-11-14 病例336索引来源候选与默认复跑

`diagnose` 新增 `source_index_range_coverage`：显式index中先取裸倒序的页码＋n注号，只有完整区间在同页PDF文字层不存在才列pending；合法缩写区间有源证据跳过，缺文字层不动作，不自动改字、不改原门。真实p333双证缺 `, 240` 及 `seem→see`，最终只报1929的 `112–41n7`，合法 `240–41n7`、`242–43n15` 不误报。初版119项误报、分组异常和夹具字体问题均留痕；诊断235／runtime57通过，原gate SHA／work清单不变。完整链 **29文件1267项、11强制链全0**，三书管线／QC0，21组SHA一致，实际nav7／98／42与章首、四图注已读。默认336从原普通草稿启动，67指纹仅诊断／workflow变化；尚无默认／fresh结论，未commit/push。


### 2026-11-14 默认336来源恢复与fresh启动

默认attempt=`858c60c69f824ff0883a3cf09d55ae30`／readout=`f69b656111ff4cbd928d9f50c5cca022` completed，67指纹与原baseline／PDF保持。1929以aggressive双证dry→apply恢复 `112, 240–41n7`／`to seem authentic`，source_id=:2758不变；EPUB／MD逐字命中，TeX为等价 `240--41n7`，旧串清零，候选0。49 nav含7个level3小节，注181为footnote；六个注节仍level1／h2，比较8项及零注链不闭合。新社标136×157、三格式同SHA `36fb198b…895e`、TeX宽0.055。popo_update 8 dry／5 apply、render 0 dry／5 apply，不能采纳全部配对自述。fresh已从默认冻结副本启动，尚无独立审计，未commit/push。


### 2026-11-14 默认336 fresh最终边界

fresh=`9a696646940841e380e1c60cf8975e4b`／readout=`c9f3360b2faf422e8df0f8c72082cf01` completed，book_accepted=null。直接宿主审计67指纹零差异、零真实写入、root0／SDK清理、匹配进程为空，work／baseline／PDF与默认修后版一致；无非写dry-run拒绝。QC0、格式／链接pass，质量门pending、比较fail、exam未执行。独立确认索引来源恢复、目次与7小节改进；注节仍h2、索引断词与零注链，整书不接受。仅默认索引来源恢复样例成立，朱书p2另案，未commit/push。


### 2026-11-14 病例337朱书p2目次默认复核

固定原普通草稿的manifest与PDF SHA=`4e51a2f5…b0c` 已核；p2 `toc keep=false`，块4 `目 录`（:6）与块5整页目录（:7），`source_toc_exclusion_coverage.total=1`，索引倒序候选0。主Agent直接读该PDF p2，完整目录与页码属实。默认337使用与336相同67代码指纹，无新增生产规则；目标是两个源块三格式实际恢复，而非只清候选。尚无默认三格式或fresh结论，跨书与Goal不闭环，未commit/push。


### 2026-11-14 默认337实物与fresh启动

默认attempt=`b3c5846d0d3f4d4eb524004b42d3d89d`／readout=`32b5881498484e2b82e823d784be4c88` completed，67指纹与原baseline／PDF保持。朱书p2 `keep=true`、候选0，19条目录行及页码恢复，112 nav／0断链，四图注保持；原草稿19条全缺。`all_toc_content_in_three_formats=true` 但精确原文检查false，19条点线 `....→。。..`；探针证明 `_convert_punctuation` 非幂等，窄保护仅拟议未实施。模型另列44个level=-1节标题候选，未批量晋升，整书不接受。fresh已从默认冻结副本启动，尚无独立审计，未commit/push。


### 2026-11-14 默认337 fresh最终边界

fresh=`f8e24a5ad7c5481993f3d87b2620d5ed`／readout=`317cb223e0714eb1806fc9d115070d09` completed，book_accepted=null。直接宿主审计67指纹零差异、零真实写入、root0／SDK清理、匹配进程为空，work／baseline／PDF与默认修后版一致；无非写dry-run拒绝。QC0、格式／链接pass，质量门pending、比较fail、exam未执行。独立确认朱书p2的19条目录恢复，同时证点线变形、图注错序、p44 equation误标与44个节标题失级，整书不接受。仅朱书目次送达样例成立，下一步目录点线窄保护，未commit/push。


### 2026-11-14 病例338目录点线保护与默认复跑

`_PUNCT_DOT_LEADER_RE` 仅对连续ASCII点＋行尾页码复用 `_mask` 原样保护，普通句点、URL／拉丁缩写、无页码省略号与数学段保持。正例先RED，修后11项标点测试通过。完整链 **30文件1278项、11强制链全0、missing0**，显式纳入标点测试。受控337修后副本dry→apply，19条点线在EPUB／MD／TeX恢复 `....`，源字段／baseline／PDF不变。三书管线／QC0，21组SHA一致，实际nav10／98／42及章首、四图注已读，第三书3项历史差异保留。默认338从固定原普通草稿启动，67指纹仅stage3_epub一项变化，尚无默认／fresh结论，未commit/push。


### 2026-11-14 默认338实物与两份fresh

默认attempt=`9cfb5b8bfe7d4c44a3b7d09d85c8b43e`／readout=`e7cb8d2a9d804233b1afa2d171cec50f` completed，67指纹与原baseline／PDF保持。19条目录行、页码及点线在三格式恢复，`all_toc_lines_in_three_formats=true`、`leader_mismatch_count=0`，112 nav／0断链，四图注保持。比较2项历史差异保留，整书不接受。默认与受控fresh进行中；待其结束后仅修正本次插入的4处孤立 `\r` 为周边CRLF并复跑最终验证，不重写历史换行或语义，未commit/push。


### 2026-11-14 病例338最终fresh与换行后验证

默认fresh=`c796f5cd99cf43be984b0f5729b09c1c`／`4d0ab7288e714386bb01c9eba0d30e29`，受控fresh=`a03cf3fca605469a96330ea6a12c5812`／`856fcda4a43d403ea5ac9ebd981022bb`，均completed、book_accepted=null。67指纹、零真实写入、root0／SDK清理、匹配进程为空，work／baseline／PDF一致；受控 `snapshot(list)` 被拒单列非写调用。QC0、格式／链接pass，质量门pending、比较fail、exam未执行，整书不接受。换行后SHA=`39d45b1d…c1c8e`，孤立CR0，最终链 **30文件1278项、11强制链全0、missing0**；三书管线／QC0、21组SHA一致，实际nav7／109／43与章首、四图注已读，英文3个标签差异和第三书3项历史差异保留。仅目录点线样例成立，未commit/push。


### 2026-11-14 病例339最终运行边界

默认 attempt=`8578e18724314a19b4812b716b8c457a`／readout=`a5e8d9548d344e4dbbb30ccbbe497fe4` completed；实际彩插三格式恢复p5“1996→樊如钧”、p6“图→1993→刘少山”。默认 readout 质量门pending、原草稿比较有1项已证源字更正、exam未执行，23 dry／25 apply且有未配对写调用，模型自述的“可接受”不采纳。

默认 fresh=`f9fa95abb497472182951de7c98a4063`／readout=`75653d35a40b48a48311a1a23aa00fae`，101工具／27图；修后版 fresh=`abe30f08f6a54760aa4ddc7d1b159ac0`／readout=`7ef2893805f74a7c8492559f9f6556e5`，121工具／32图。两者均 `book_accepted=null`、零真实写入、67指纹一致、root0／SDK清理、匹配进程为空，work／baseline／PDF与各自冻结源一致。修后版首次 `639975694d744a0ba973aa3a8f1822a4` 只有预检式回复、0工具，不能算独立巡检；同session恢复后才形成上述实质报告。

病例340前的 `prepare` 只复制work／baseline／PDF；work内相对 `run/book/_bca_previews` 的页图证据未随副本携带，导致3条binding页图证据失效。338默认fresh已有同型记录，339修后fresh再次证实。该问题单列病例340，不能用外层手工复制伪装成默认闭环；本轮复制边界与真实复核见下节。整书、缺陷类与长期Goal均未完成，未commit/push。


### 2026-11-14 病例340证据携带最终验证

`prepare` 现仅对标准 `book/work/<stem>` 输入复制同根 `_bca_previews`，保持相对路径与SHA；普通无预览草稿不新增目录，目标run嵌在源证据根时在创建前拒绝。`test_prepare_preserves_run_previews_without_recursive_copy` 先因目标证据不存在RED，修后58项runtime及30文件1281项完整链全绿。

默认339 `numbering` 输入有25个预览文件，338 `medium + page_image` 输入有32个，复制前后清单一致。后者3条原故障证据全部恢复，真实注文图已亲读。默认 fresh=`e4a909b585484cd88816e2bf774b7943`／readout=`beac02d9d5ce4b649cefbc78ad0bc869`，108工具／22图；原故障 fresh=`26f9da3393934b5fa199ea1e44ced2ee`／readout=`f753b07dc5964e2ea896897ec08c6625`，87工具／12图。均零真实写入、67指纹一致、root0／SDK清理、匹配进程为空，work／baseline／PDF一致；book_accepted=null、质量门pending、exam未执行，整书不接受。

三书最终管线／QC0、21组SHA一致，实际nav **10／98／40**。仅证据复制边界已验，不能把fresh中与原页矛盾的“中南哈应改中南海”或DOM压白“目录丢行”当成新缺陷。p21假章断句另列病例341；196／197、缺陷类和两本新留出书未闭环，未commit/push。


### 2026-11-14 病例341跨页续行误标题（隔离、默认反证、候选窄修、R2默认与独立fresh已验，整书不接受）

默认工作流现要求：已有正级 `title` 也须核上一页末段是否未完句；原页证明为跨页续行时恢复 `text` 并设置真实 `contd`，不将未完句当新章。`structure_rebuild` 仍非必经，若确需同步必须先 dry-run 逐项审查新增／删除／移动／改题，只有已审变化才 apply。

隔离副本将118恢复text/level=-1、117.contd=118，备份=`20261114-221456-7d7b`；tree差异逐项审后apply=`20261114-221724-09af`；重渲=`20261114-221746-7b88`。实际nav156→155，chapter_004恢复完整句，MD／TeX同步，格式各1333块缺失0、real_loss=0。其余1528块、structure非tree、baseline、PDF不变。

独立 fresh=`a54a3293e767403684db8904adc1436a`／readout=`a07cf383acfa42f38cc5bd22ed735043` completed，94工具／21图、零写入、root0／SDK清理、匹配进程为空；独立确认155 nav、无假章，整书仍不接受。后续提示变更与该fresh的67指纹差异已单列。

首轮默认 attempt=`0497ef547eef47a69f513080cffad08f`／readout=`f1ae3e7a31b14623a4565abc4e55a07c` 未修复：模型单页认定可能的原书标题，nav仍156，三格式均有假章。默认 fresh=`a85c74d462af4e5e8f71ccf4c66ef945`／`e7730f4110854697a90f20700fce0bc3` 以118工具／27图独立回读两页后确认同一句，零写入且work／baseline／PDF保持。根因是扫描器已有 `page_edge_unterminated`，却被 `has_title→chapter_boundary` 吞掉。现 `_near_page_start` 与窄优先级仅保留相邻下一页页顶title为review，英文完整句、页中部／跨多页标题、缺bbox不动作；`next_block.type=title` 候选必须回读两页原图，不自动改型／合并。

真实RED→GREEN后，扫描相关 **239项**、runtime59项及 **30文件1282项、11强制链全0**；三书管线／QC0、missing_real=0/0/0，实际nav **10／98／43** 与章首已读。普通Stage2非确定性使结构／Popo哈希变化，朱书2项real_loss仅为自动书名／补充后页标签，英文与第三书real_loss0，不能写成21组SHA一致。R2 attempt=`ffedba7c91bf4dc9978b1d2768cd0768`／readout=`aeba8312f63842ddbd72f6af5d99865c` completed：默认自主恢复118为text/level=-1、117.contd=118，实际nav155、假章清零，chapter_004第10段恢复完整句，MD／TeX同步；42项清单、baseline、PDF、Stage1与67指纹一致。目标写严格同批dry-run→apply；另4次写入仅reason/evidence差异、功能负载一致但严格同请求=false。readout质量门pending、accepted=[]，模型pass自述不采纳；title_level=2与隔离修正相同。独立fresh=`7fbbe80e4dee4173b194188c65db025d`／readout=`03724bbc4db84f49836ad604a1b80814` completed，88工具／15图、零写入，42文件work／frozen与R2默认一致，67指纹、baseline／PDF保持，root0／SDK清理、进程为空；独立确认目标字段、155 nav无假章及三格式完整句。341仅默认目标样例与fresh闭环，整书不接受；WTO来源标点另列342。两次structure_set严格同请求=false、负载排除reason/note后一致；fresh曾报p101“九五”开引号方向，主Agent核原图及四副本Popo／MD／TeX均为正确U+201C，该报告已反驳，不列新病例。仅候选能力成立，不称默认或标题类闭环，196／197及两本新留出书未闭环，未commit/push。


### 2026-11-14 病例342 WTO来源标点回退与目录转换（隔离、完整验证与fresh已验，目录改字建议被反驳）

R2 fresh指出后，主Agent直接读p156／p2：正文标题原图与PDF文字层均为全角 `第十章 WTO：龙来了`，原普通草稿1406相同；R2改成半角是新的源字回退，chapter_016／MD／TeX同步。p2原图印刷目录另为半角，原块5也保留半角，但front_01／MD／TeX转为全角，原半角后的空格保留，属独立转换问题；此处PDF文字层与原图不一致，不能只信文字层。

证据 `case342-wto-colon/triage.json`。下一步先恢复1406，再窄修目录转换并跑正反例与三格式，不把两种来源形式强行统一。341默认目标与fresh已验不变，整书不接受；p44 equation、p90源字、列表段界、跨页bbox和37空框待证，196／197及两本新留出书未闭环，未commit/push。


### 2026-11-14 病例342隔离产物与完整验证（fresh进行中）

1406经dry-run→apply恢复原全角，备份=`20261114-233232-d0ce`，与原普通草稿一致。`_PUNCT_TOC_ACRONYM_COLON_RE` 仅保护点线页码行的大写缩写冒号，普通冒号不变；真实RED后标点12项通过。默认工作流另要求两页各保留原标点，不得为统一体例改源字，三词组RED→GREEN，runtime60项全绿。

实际front_01保留半角，chapter_016恢复全角，MD／TeX同步；Popo仅1406变，EPUB正文仅front_01与chapter_016变，比较real_loss=0，341完整句保持。readout=`6d7734d2053542a5924b4db9e8987e42`。`validation-final-v2` 为30文件1284项、11强制链全0。三书管线／QC0、missing_real=0/0/0，nav10／98／40与章首已读；英文／朱书比较0损失，第三书仅自动补充后页标签差异，其余missing为boundary。fresh attempt=`ffd60936f38f4fce94c6e0de43907915`／readout=`913012f6ab6043ebb750c4d1d789d956` completed，91工具／29图、零写入，42文件work／frozen与隔离版一致，67指纹、baseline／PDF保持，root0／SDK清理、进程为空。独立确认1406全角、块5半角及MD／TeX、341完整句；其把p2误读为全角并建议改块5／toc_entries，主Agent直接读fresh原图明确为半角，已拒绝且未执行。仅隔离样例、目录窄能力与fresh成立，默认R3、整书／Goal不闭环，未commit/push。


### 2026-11-15 341／342默认R3组合复跑（默认与独立fresh已验，整书不接受）

attempt=`cc54b04324664bcdb1c65d15e9d4b4be`／readout=`243e3a098abe48449be819f63d4e0d76` completed。默认再次自主恢复118为text/level=-1、title_level=null、117.contd=118；目录块5半角、正文1406全角及跨页完整句保持，R2→R3 real_loss=0。nav155→152仅因p73三个子目降level4不再展开，WTO全角替代R2半角是恢复；152 nav与章首已读。57项清单、baseline、PDF、Stage1与67指纹一致。

写审计8 dry／7 apply，5对严格同批，另2次reason/evidence差异、功能负载一致但严格同请求=false；readout质量门pending、accepted=[]，模型自报例外不计入readout。独立fresh=`62e07e15d76548caa25c8883a0374b08`／readout=`fa291ab039684e99bec89c5b9272fa6b` completed，117工具／33图、零写入，57文件work／frozen与R3默认一致，67指纹、baseline／PDF保持，root0／SDK清理、进程为空。独立确认组合目标，整书因p67–68对白误并、p44 equation、前后页标题与段界等另案发现仍不接受，Goal不闭环，未commit/push。


### 2026-11-15 病例343完整对白跨页误并与p44 equation误型（隔离修复、完整验证与fresh已验，整书不接受）

p67完整对白与p68新叙述在原页各自缩进，Popo独立且contd=-1；`_SENTENCE_END` 漏掉右弯引号导致误并。真实RED后仅补 `”／’` 收尾，99项段合并测试通过，不改contd或其它合并语义。

p44块329按原页恢复text与 `“不要再用‘三角债’！明白吗？”`，aggressive dry-run→apply，备份=`20261115-002615-a0e2`，source_id保留equation来源角色。隔离重渲中，两处目标在EPUB／MD／TeX均恢复，p44无LaTeX残渣，R3→隔离版real_loss=0，341完整句保持；readout=`8548a0a4acca443da60daf299e7d3f3f`。

`validation-final` 为30文件1285项、11强制链全0、missing=[]。三书管线／QC0、missing_real=0/0/0，比较全部real_loss=0，实际nav10／96／40与章首已读。fresh attempt=`d75392ad04f044048070e2245dad3f40`／readout=`6cacdfdadae845c8af0344001fbaadd4` completed，92工具／29图、零写入，60文件work／frozen与隔离版一致，67指纹、baseline／PDF保持，root0／SDK清理、进程为空；独立确认p44原句、无LaTeX残渣及跨页完整句，整书因p167 `1504→1505`错误contd、目录抬头与行断等另案问题不接受。equation自动识别与Goal不闭环，未commit/push。


### 2026-11-15 病例344单点contd与readonly证据边界

隔离副本以现有 `popo_update` 仅清 `1504.contd:1505→-1`，三格式恢复独立段且real_loss=0，未改生产代码或structure。controlled readout=`235f0bbeb7ac4a0e8a54b7d25ea88233`；独立fresh attempt=`c7788f61f4364123b132e58fe30b4ed6`／readout=`b2b231ffb3e44cb28ea7c34bc18aa3a1` completed，80工具／26图、零真实写入，67指纹、60个work／frozen文件与修后版一致，baseline／PDF保持，root0／SDK清理、匹配进程为空。事件seq267／268实际读回chapter_018的目标两段。

`fresh-host-files.json` 曾把fresh新增页图误判为预览不一致；最终 `fresh-host-files-final.json` 改为验证源62项不丢不改、33个新readonly预览单列，`fresh-host-audit.json` valid=true。work只读不变不等于run-local证据目录禁止新增，二者须分开审计。仅隔离样例与fresh成立；封底裁切、中文显式TOC抬头、其余contd与空框未闭合，整书和Goal不接受，未commit/push。


### 2026-11-15 病例345图像来源与独立fresh

封底1530以真实PDF新范围 `[0.06,0.845,1.0,0.975]` 恢复QR顶部与ISBN框线，避免收入独立上架建议文字。成对remove／insert保留原id与 `p171:i0/i1`，共同锚点造成的图序错误已在重渲前经 `order-red.json` 纠正；最终仅1530 asset／bbox变化。三格式同图各一次且文字不重复，real_loss=0。

controlled=`f9c61158bd1b4feca8c5cb4ad7ff303b`；fresh=`576f1a8a048e4e0f8fc7bcf7503c65d1`／`6d89aa22206e4bb1a0cbef9d4a5bcc38` completed，95工具／29图、零真实写入，67指纹、63文件work／frozen与修后版一致，root0／SDK清理、进程为空。seq103／269／271分别读取EPUB／MD／TeX新图，源64预览不变、新增31只读预览。`fresh-host-audit.json` valid=true。仅该隔离样例与fresh已验，未改生产代码或重跑旧测试，整书与Goal不闭环，未commit/push。


### 2026-11-15 病例346中文显式TOC（默认与fresh进行中）

显示层仅对显式toc、首块有层级且与label压白同文的源标题去重，其它matter与Stage2目录页降级不变。完整链 **30文件1288项、11强制链全0、missing=[]**；受控三格式只保留源“目 录”，19行点线页码、344段界、345裁图保持，real_loss=0。三书相对343正文与Stage1零新增差异，nav10／96／40及章首已读；英文id8价格行和第三id482注节标题为343同型既有缺口。

controlled readout=`45d3f4f9531e4923acf0533ba8447afd`，63文件冻结一致。默认 attempt=`043a5a50bd5c4e429fb824fd9599d0af` 从固定原普通草稿运行，受控fresh=`50216f71fbd1443d854dc0185ab52766` readonly运行中。67指纹与当前源码一致，仅stage3_epub／stage3_export相对345变化。尚无默认或fresh结论，整书与Goal不闭环，未commit/push。


### 2026-11-15 病例346默认与两份fresh边界

默认=`043a5a50bd5c4e429fb824fd9599d0af`／`95da0300275045c4816ef514e6c85baf`，默认fresh=`96bd0da25d0446d3bc9c46121d7f9564`／`d1df0e88e8984b0f86e6f90ca7fbf860` completed，106工具／25图、零真实写入（structure_rebuild dry被readonly拒绝），42文件work／frozen一致、67指纹、root0／SDK清理、全局匹配进程为空；源65预览不变、新增30。受控fresh=`50216f71fbd1443d854dc0185ab52766`／`5ae874be4e5747048631c86b863b579c`为83工具／17图、63文件一致，seq54实际读front_01。

默认目录已恢复，155 nav已读；15 dry／22 apply且独立配对=false，1530旧裁切与p44 equation未闭合。p2 WTO半角改字被驳回；默认850英文部题缺右弯引号／空格则经本次原图和块字段证实，列347恢复并同步attachment hash。仅通用显示能力与样例成立，目录类、整书与Goal不闭环；两本新留出书书目／暂存位置待核，未commit/push。



### 2026-11-15 病例347英文部题源字与独立fresh

默认850按p103原页恢复 `THE “WAY” OF REFORM`，并以实际完整块SHA `331244a8…3428` 同步既有heading_attachment，其它身份、类型、层级、target和tree保持。controlled=`44659574bb9546b4ac9625af2e65fa38`，fresh=`49a31e1bfb0647df99b17a9ef01526d4`／`c0b7c903562f42cd84e36dbebfde0fbb` completed，138工具／39图、零真实写入，42文件work／frozen一致，67指纹、baseline／PDF保持，root0／SDK清理、匹配进程为空；源65预览不变，新增只读预览后共110。生产代码未改，不冒称本轮重跑346的1288项。fresh把p156建议改半角的说法被直接文字层反驳，正文全角保持。仅默认源字样例成立，p44、旧封底裁切和两行署名另案；整书、OCR类与Goal不闭环，未commit/push。



### 2026-11-15 病例348显式插入关系（受控已验，fresh进行中）

`popo_insert_text` 新块增加内部 `_bca_insert_anchor={direction,anchor_id}`，公开返回契约不变；前后页仅按明确before_id／after_id定位，原source index仅用于核raw `_idx`，不再猜页内首个锚点。缺失／跨页／重复锚点、非法索引、raw缺失／歧义、类型或bbox不符及空workdir均不动作，position无显式id不在前后页猜位置。3项EPUB页序／守卫及17项插入契约先RED后GREEN，完整链 **30文件1291项、11强制链全0、missing=[]**。

隔离副本正式remove／insert保留原文与身份，实际EPUB为标题→第一行→第二行→推荐语图→简介→上架建议→ISBN图，MD／TeX独立段；347→348 real_loss=0、5-gram差0。controlled=`5c9799f70ba5415e9a64610f96dac59e`，QC0、格式／链接pass，质量门pending、exam未执行。fresh=`80be790f8c42479493d537bae62d6469` readonly运行中，67指纹与源码一致；首次误用主.venv未建回合，复用已验证bca-dsh-spike可选环境，未安装新依赖。固定缓存三书重跑另核，不将漏参的首次包装列为最终回归。仅通用工具能力与隔离样例成立，默认、行界类、整书与Goal不闭环，196／197不实施，两本新留出书未验证。



### 2026-11-15 病例348独立fresh与宿主边界

fresh=`80be790f8c42479493d537bae62d6469`／`9a9c976a20ae493bbdf47d0f1a8f8f0c` completed，147工具／35图、零真实写入，42文件work／frozen／controlled一致，67指纹、固定baseline／PDF保持，root0／SDK清理；seq84实际读取封底正确DOM，冻结副本复读一致，源65预览不变、新增41只读预览，共106。`fresh-host-audit-final-v4.json` valid=true；QC0、格式／链接pass，质量门pending、exam未执行。

三书固定缓存管线／QC0、missing_real0/0/0，nav10／96／40及章首已读；三书无bca_insert_text候选，正文、图片、MD／TeX、nav及比较与346同输入一致。基线误取更早版本的比较已纠正为prepare实际固定的default-r1 work；进程命中证实是审计脚本自身及启动器父子，按精确脚本路径排除后为空，未kill进程。fresh另证封底缺一个U+2026，列349；默认p44 equation和旧裁切未闭合。仅通用能力与隔离样例成立，默认另跑，不称行界类、整书或Goal闭环，未commit/push。



### 2026-11-15 病例348默认R1反证与行界工作流（R2与fresh已另项登记）

R1 attempt=`9e57af72e50d49419fe377e5ef91edf3`／readout=`583f388ef5c949e49f3ddb6bfd1399c4` completed，173工具／36图，未调用popo_insert_text，1526与实际EPUB仍粘连；23 dry／21 apply且独立配对=false。受控能力不替代默认修复。

现仅当原页证明独立来源段（不是自然换行）被OCR合并为同一Stage1块，先popo_update保留真实首行且原source_id、bbox、类型不动，再 `popo_insert_text(type=text,level=-1,after_id=原块id)` 插入后续原行；多行沿新id锚定，bca_insert_text/bbox=null不伪造几何。整段stage1_only仍用popo_insert(stage1)，缺原字仍按真实区域裁图，不合成未读文字，拆段不冒称源字更正。提示先RED后GREEN，runtime61项及 **30文件1292项、11强制链全0、missing=[]**。R2从同一固定草稿验证中，尚不称默认闭环。

主Agent另证R1把原页“陼”“哈”误改成“阶”“海”，不是已证更正；见 `default-r1-source-triage-v2.json`。嵌套图注跨格式同步另案，整书和Goal不闭环，未commit/push。


### 2026-11-15 默认348 R2、350与351验证边界

受限行界工作流的默认R2 attempt=`b300916c1a104527a6653052db486fa0` 自主将1526拆为首行与第二行，并以after_id=1526插入1531；实际EPUB为两个独立段，MD／TeX同步。独立fresh=`a2b37a83b6d2433ab5fdd39f3c6cf9d3`／readout=`5d24e88668f04dcd91cacb40f009cb75`，103工具／42图、零真实写入，48文件一致、67指纹匹配，root0／SDK清理、匹配进程为空；宿主审计valid=true。模型接受整书自述不采纳，此结果只证明一个默认行界样例。

350只恢复723／1454经原图证实的“第三陼段”“一且”，不按常见词规范化原字；fresh=`e37f53e3b05940659f5c6246723b73de`／`9d63c23875664bc188d00533e446a08a`，94工具／17图、零真实写入，48文件与67指纹一致，宿主valid=true，book_accepted=null。插入图source_id重复、零高bbox另案，原字恢复不等于来源类闭环。

351允许已审image_footnote在严格父图、来源身份、同页图内／图后几何和唯一原位置条件下同步EPUB渲染副本；table_footnote与歧义不动作。真实generate_epub正反例先RED后GREEN，完整链30文件1294项、11强制链全0；三书缓存管线／QC0、missing_real0/0/0、nav10／96／40及章首已读，与346同输入读回逐字一致。英文id8与第三id482及4项历史差异保留，不能写成全格式绿灯。351未另做默认全书；真实负例受控重渲保持350→351正文与来源不变。独立fresh=`8a02ae953fb84e7eaf2d52dfe4db4a70`／readout=`0df5e12d41644bcb8f26174fe65364d9` completed，114工具／47图、零真实写入，48文件、67指纹、baseline／PDF一致，root0／SDK清理、进程为空，`fresh-host-audit.json` valid=true。fresh把原字“陼”误改为“階”的建议已驳回；p103题签、列表段界及重复来源身份不借复核关闭。

### 留出书输入边界

多本看似候选的库内PDF实际已有 `bca-regress-c-001`、`bca-lib-regress-001`、`bca-quality-gates-001` 等历史产物；目前两本真正未调试书均未选定，未上传或启动。详见 [留出书筛选报告](../_regress/holdout-next/REPORT.md)。需用户补充高质量PDF；不得用旧书新副本代替，也不得以351能力单测替代两本默认BCA＋独立fresh。当前无后台模型任务，未commit/push。


### 当前阻断：留出书输入

351 fresh已完成；两本未参与调试的新书仍缺，不能启动默认BCA／fresh或上传。Goal标记blocked而非完成。需用户提供两本高质量PDF及路径，再按 [筛选与恢复合同](../_regress/holdout-next/REPORT.md) 登记SHA、复制暂存并运行。无后台任务，未commit/push。


### 2026-11-15 新留出书输入与默认启动

用户补充三本新书后恢复Goal，三书均已在库内建档并复制暂存。两本扫描版留出书《新教伦理与资本主义精神》《不能承受的生命之轻》使用既有MinerU云端vlm通道，Unlimited OCR2缺本机凭据，未冒称MinerU4。韦伯256页普通草稿已读QC／17项nav／章首／三格式尾部，默认 `holdout-next/weber/default` 已启动；昆德拉400页普通草稿也已读QC／22项nav／章首／三格式尾部，默认 `holdout-next/kundera/default` 已启动。韦伯默认=`f086dd74ff9646e2b0bee5c665ebafe3`，昆德拉默认=`107f57bb5013469c84bae7d091772ee0`；两本prepare的源文件、baseline、清单与PDF均一致。默认结果、fresh和整书结论尚未产生，不以旧三书结果代替新书验证。


### 2026-11-15 两本默认完成，独立fresh运行中

韦伯默认 `f086dd74ff9646e2b0bee5c665ebafe3`／readout=`23fafa34a3994bf39bc81b422e3c0294` completed，198工具／39图；昆德拉默认 `107f57bb5013469c84bae7d091772ee0`／`13dbd19d7632419383ac1c02f4f20b6c` completed，166工具／36图。17／30 nav均零断链，实际章首与三格式已读，原PDF／Stage1与固定baseline保持。两本均有未决项，严格dry配对并非全部，book_accepted=null。

独立readonly fresh分别从 `holdout-next/{weber,kundera}/review` 启动，baseline为最初普通草稿，未携带默认对话。独立结果和宿主审计未出前，不称新书验证、注文类或Goal闭环。完整边界见根HANDOFF 229与 `_regress/holdout-next/REPORT.md`。


### 2026-11-15 两本新书fresh宿主最终边界

韦伯 fresh=`e2562fbe8987489db400bc95776b47af`／`2055e7b02e7341a785d49ae9f9756822` completed，104工具／27图；昆德拉 fresh=`603329cca883410abbb9049ddce7da5b`／`9eba6e76f2a54e46b72ee141468d5f44` completed，123工具／35图。两本均零真实写入，work／frozen／default、原普通baseline、PDF与67指纹一致，既有预览保持，root0／SDK清理、匹配进程为空；`{weber,kundera}/fresh-host-audit.json` valid=true。

这里的valid是只读宿主与冻结完整性，不是整书接受。fresh分别发现版权OCR事实错误／转义／层级问题，以及后记漏行、部名合并、contd误并等；两本book_accepted=null。不再连续追加修补回合，后续共同根因与产品／架构边界另报，第三本尚未启动。未commit/push。


### 当前阻断：留出验证完成后的范围决策

两本新书的普通草稿、默认BCA、独立fresh与宿主审计已完成，均有真实反证，book_accepted=null。注文身份、部／章层级及OCR漏行需重新限定专项或批准产品语义，不能在原范围内盲修。第三本白鹿原保持未调试；Goal blocked而非完成，无后台任务，未commit/push。当前证据与恢复条件见根HANDOFF 230–232及 `../_regress/holdout-next/REPORT.md`。


### 2026-11-15 病例353窄修后的默认复验

显式Notes的括号编号text源块现保留跨页段界，不改注文身份或普通正文。真实RED→GREEN、30文件1295项与十一强制链通过；韦伯隔离重渲目标分段恢复、EPUB内容不变，三书固定缓存／QC／实际读回完成。旧格式差异和其他新书反证不关闭。

韦伯353后默认 `766d1f02cac142b5a596161cc35a551c`／readout `a1cd887f82a14394a110c5cdfb9d8cd5`，昆德拉 `4239f4f288184d6f9ecdcd1b47e1cecd`／readout `d55341e225c9462a927b5a5e678f23c7`，均completed。24／28文件work／frozen一致，原普通草稿baseline、PDF及67指纹不变；17／30项nav与章首已读，目标（4）／（5）三格式独立。写审计仍有未配对项，real_loss=5／1及未决反证保留。独立readonly fresh=`0760c63643114a4390d136a995892171`／`063fb81a411d4fd186ca33cfa26308e3`、`14da7c70ddc64fe6b09daf96d6f84d29`／`c70b8ba976ad4022835d649b3b268d86` 均completed，零真实写入、24／28文件work／frozen／default一致，原baseline／PDF及67指纹保持，root0／SDK清理、匹配进程为空，宿主审计valid=true。两本仍不接受整书，fresh的来源、伪文字、段界与注文反证不归353关闭。353独立代码审查确认生产守卫无Critical／Important缺陷；legacy负例的换行盲区已补正面断言，变异体RED→真实25项GREEN，最新30文件1295项／十一链全0。台账明确未提交，不以空commit范围冒充审查证据。第三本白鹿原普通草稿运行中，尚无默认／fresh；不称整书／类问题／Goal闭环，未commit/push。


### 2026-11-15 病例354：延迟contd复核与白鹿原复验

短而未完候选的最终复核原先漏传源文本，可能将None解包并使全书回退。现复核沿用源文本，失效候选只记录不动作；既有合法短续段不变。最小RED同真实319堆栈，convert69项及31文件1364项／十一链全0。白鹿原固定OCR缓存重跑已恢复完整三格式、QC0，46项nav／章首已读，但TeX3条装饰行与其他质量反证保留。

默认白鹿原attempt=`5622f63dd5cf408080e9d05020befdce` 从固定普通草稿运行，fresh未启动。353及先前默认／fresh的源码指纹对应各自启动快照；354修改后新回合须重新核验，不回填旧回合。类问题、整书和Goal均未闭环，未commit/push。


354白鹿原默认readout=`954d6723cdd94e15847be25ce5bc6fe9` completed，52文件／67指纹／原baseline均核。46项nav／QC0／链接pass不替代亲读；写审计仍有未配对，比较3处点线→省略号保留。日期在MD／TeX存在而EPUB缺失，模型自述已按实物纠正。fresh=`c74f35313f494a41a4b110fc2f7d94c7` readonly运行中，尚无独立readout／宿主审计；整书不接受，未commit/push。


354白鹿原fresh=`c74f35313f494a41a4b110fc2f7d94c7`／readout=`bb96c2b35d2244fea35af18a4cc0a927` completed，52文件work／frozen／default一致，零真实写入，baseline／PDF／67指纹不变，root0／SDK清理、匹配进程为空，宿主valid=true。原普通块445与三格式反驳p160漏失误报，p645题字页未保留、p646签名伪文字仍成立，整书不接受；p5真实裁图已保留但文字不可检索，不与整页丢失混同。没有外层手工修书冒充默认闭环，后续来源缺口按真实根因分诊，当前无后台任务，未commit/push。


### 2026-11-15 病例355默认逐页来源取证

候选workflow曾要求 `pages_without_popo_blocks` 每页page_dossier＋pdf_read（vlm=false）＋真实页图，并按首／末独特句核Popo与三格式；不得只抽少数样例推断其余页已吸收。文字层缺失仍须读图。该变化针对默认354漏查p160，未改来源身份或自动配对。新提示RED→runtime62项GREEN，31文件1365项／十一链全0，三书固定缓存保持。默认 `default-after355` 运行中，fresh未做；提示存在不等于执行或类收敛，整书不接受，未commit/push。


355候选因p160漏文前提被原普通块445及三格式推翻，新增提示与测试均已撤回；workflow恢复354启动SHA，回退后31文件1364项／十一链全0。fresh355的启动快照与当前回退版分开记录，不以宿主valid字段代替实际内容证据。当前不接受整书，未commit/push。


355 fresh=`02e9cfad87d34ffe80d36807f5f29341`／readout=`657535ebe5314b2b8671d952d177b197` completed，零真实写入、32文件一致、原baseline／PDF不变，root0／SDK清理。启动67指纹同355默认，当前workflow已回退354；审计valid=false仅该版本差异，另存快照审计，不混写为全同。p160误报排除；p313–315页首续行误标header造成错序与3888字长段，需另案可审重排，不拿353／354覆盖。当前无后台任务，整书不接受，未commit/push。


病例356处置边界：running_head已检出825，contd_chain=0不证明页序。popo_remove／popo_insert支持有证据的Stage1原块重排，但未实际改D1；通用自动重排需另行批准，不把现有工具能力当作默认闭环。无新生产代码、无后台任务，未commit/push。


病例358无块保留页图片插入已窄化实现：仅唯一明确keep=true、非noise／非正文且原块页序单调的front/back无块页，按邻页边界插入有效资产；其它无块页继续原拒绝。同页锚点与既有文本路径不变。新4项RED→GREEN，完整链32文件1392项／十一链全0；p645真实资产受控三格式同SHA送达、源数据不变。默认与受控fresh另行验证，不能把工具能力或受控样例当成默认整书闭环。

358验收补充：默认 `5e3c86958c414b2297f2333b9799817a`／`28213f4b4f5740458f668e7fbbdbf47f` 实际经新增路径插入p645图像块1676，三格式同SHA；23 dry／21 apply仅12配对，不采纳模型全合规自述。受控fresh=`7b9dd14a33534d978f87b1d28063b9bc`／`95cad31bfb3d4838bb3611645b1ebcf6` 宿主valid=true（controlled_source_only）；默认fresh=`b86a2fecb92b4996a07f08402832c610`／`0af4ce51f72c4fbcb893599c05621464` completed，独立确认p645与47nav，零真实写入、work／frozen／default一致。默认fresh启动后360修改stage3，故当前host valid=false仅该指纹；启动67指纹与默认一致，见snapshot审计。整书不接受。

病例360当前仅完成受控验收：金陵默认／fresh发现单字符十章被十一的包含去重吞并。`_similar` 对单侧单字符且不同不合并，归一化相同和长近似标题旧行为保持。导出98项目标RED→GREEN，完整链 **32文件1395项／十一链全0**。`jinling/case360-controlled` 源JSON／Stage1不变，三格式恢复22nav及十／十一各自章首，与修前默认比较real_loss=0；QC27及段界／双图／来源问题不关闭。三书缓存最终有效 `jinling/case360-fixed-pipeline-r4/` 管线／QC0、missing_real0/0/0、nav10／96／40、比较0/0/0，正文／图片／MD／TeX与358一致，旧格式缺块保留。360受控fresh=`c8d08b6be6674fa9bf86231efe9c295d`／readout=`4dafaacc0a6d45499e7ac2eba0f99946` completed，宿主valid=true（controlled_source_only）、零真实写入，独立确认22nav与十／十一章首；整书不接受。360默认=`28c14afdf08246579d44e9cb60a0f663`／readout=`47bd9ff528d24a9889ed03e6f2bbde98` completed，21nav与十章独立；fresh=`16708e9b832b4fb2a458fae137175705`／`5cac7a1108f04d87b73fee628faa2d18` completed，零真实写入、独立确认目标章界，但EPUB封底定价与页脚仍开放。宿主原valid=true；361后当前重算仅stage3变化而false，启动指纹与默认一致，见pre361快照。

361新增 `_suppress_superseded_raw_visuals`：仅当前run真实popo_remove账本中未恢复的原始image/table，按书stem、原索引、页码、类型及明确保留非noise范围抑制EPUB渲染回捞；缺账／坏账、恢复／回滚与文本不动作，不改源文件。57项目标RED→GREEN，首轮完整链32文件1400项／十一链全0；补充非法source_id类型负例后前页58项全绿，`bailuyuan/case361-final-validation/summary.json` 最终 **32文件1401项／十一链全0**。`jinling/case361-fixed-pipeline/` 三书管线／QC0、missing_real0/0/0、nav10／96／40、比较0/0/0，正文／图片／MD／TeX与358一致，旧格式缺块保留。金陵受控readout=`fe569e7a700a4349bb67eeda7b965935`，只余完整封底图、即时比较0；Innocent=`ed97d9027eec486c8a04802bdf3982f0`，原始地图表0、真实地图三格式一次，4项标签转图差异与不可检索限制保留。两受控fresh=`2ee54ff7b1164721993d34c56552c319`／`7add22ad20cb44f0983cf03511d56295` completed，readout分别=`3c2aa3085c044d14be50013ce16be3d4`／`a2f491060a604f8e886a97b535de02b3`，零真实写入、冻结与baseline／PDF保持，目标双图／地图表消失；当前宿主valid=false仅因后续类型守卫的stage3差异。其它章序／段界／章号／社标问题保留，整书不接受。Innocent默认进行中；携带真实账本的受控输入不冒充默认运行，不称类问题／Goal闭环。

361合法替代补充：首次默认 `869a11a6522347bdb699665737b51c5c`／`50606d4486d340818b086edfddac72c8` 实际front_03仍有原始地图表＋真实图，table17是有效render_as_image而非移除。`_suppress_superseded_raw_visuals` 现接受合法表格转图，按唯一来源、同页、原索引、主块／pages与有效资产抑制原表；无合法标记不动作。60项测试GREEN，`case361-r2-controlled` readout=`60f7ac9d38f547f7b8625a2d385d945e` 无移除账本、表0／地图1、源不变，4项文字转图差异保留。最终 `case361-r2-validation/summary.json` 为 **32文件1403项／十一链全0**；三书最终缓存管线／QC0、missing_real0/0/0、nav10／96／40、比较0/0/0且与上轮相同。361默认r2=`325cca070ae04a2d9cf68718c8e4f8b7`／`0ee8be1833e646b59717eac71a22d78e` completed，真实地图页无原表回捞且合法marker日志命中，Stage1同plain，无外层账本；QC0／18nav／0断链，格式仍报table17标签文本missing1，比较46／pending，15 apply仅10配对。独立fresh进行中，不称类／Goal闭环。


### 病例362：恢复真实原始footer，不扩展matter_text语义

360默认封底定价1617为footer，MD／TeX有而EPUB无。既有恢复通道要求Popo type=text、source_label=footer、同页唯一bbox、原索引及原文一致；当前块仍footer才是缺口。初拟把footer纳入matter_text已被否决，未实施。受控 `case362-restored-footer` 仅type=footer→text并保留来源身份，独立dry→apply／render dry→apply后EPUB定价恰一次，MD／TeX各一次，与360默认比较real_loss=0，源不变；readout=`348d4c6c33e54a5a8db76f7a34c9aeaa`。workflow仅补此既有路径，runtime63项RED→GREEN，真实通道11项正反例全绿。362 `case362-validation/summary.json` 为 **32文件1406项／十一链全0**，三书缓存管线／QC0、missing_real0/0/0、nav10／96／40、比较0/0/0且与上轮相同。默认 `default-after362` 与受控fresh进行中。361合法替代fresh=`d278156388ca44a38de5f12adb65bb3f`／`15c57b6382c34b998f4f225d68613b02` completed，零真实写入、地图仅真实图，当前宿主false仅362 workflow差异；整书与Goal不闭环。


### 2026-11-16 病例361–363当前边界

361的Innocent默认r2及独立fresh均已完成。fresh=`b3d23ae762b04b0b81bea8e169ddff4a`／readout=`b85857d7abc341e1b6e55427b77a5dca`，独立session、24文件与默认／冻结一致、baseline／PDF／67指纹不变、零真实写入、root0／SDK清理，宿主valid=true。冻结EPUB地图页只有真实地图，原标签表0；MD／TeX引用同一真实图，实际地图已读。纯文本missing1和不可检索边界仍保留，整书不接受。

362的受控footer文本恢复成立，但默认 `a179746b90744b5fa88c0f05b364fe82`／`4a2b805fe9dd467c85de0f1d37f2c15d` 走的是另一条p225完整封底框裁图路径，没有保留原footer1617。EPUB封底为真实图像而非定价文本；MD／TeX里的同价文字属于版权页，不能抵作本目标。默认27 dry／31 apply仅17严格配对，QC1／pending／比较fail，exam与TeX编译未执行。不把受控能力记成默认命中，也不为不存在的目标形态追加fresh。

363章号受控样例的三格式已直接读回：EPUB `p("2")→h2("Be Prepared")`、MD独立2先于 `## Be Prepared`，TeX把 `2\newline` 嵌在章题命令中。先前目录误探针已由 `innocent/case363-heading-number/case363-actual-read-v2.json` 纠正；没有新生产语义、没有TeX编译证据。受控fresh=`34887c6061c74fa6be7674eb1d871f98` readonly运行中，整书／默认／类问题与Goal均不闭环。

363受控fresh=`34887c6061c74fa6be7674eb1d871f98`／`bd1e87926be24363a908ff583261b0c4` 已完成，宿主valid=true、25文件冻结一致、零真实写入；第2章章号送达，其余12章仍缺，整书不接受。原默认的真实拒绝显示先导源块不在Popo；现workflow只补先Stage1插回、保留原角色并读SHA、再写归属的顺序，不给不存在块建归属。新增测试经目标FAIL后64项GREEN，完整链 **32文件1407项／十一链全0**；三书缓存管线／QC0、比较0/0/0、nav10／96／40及章首已读，旧格式缺块保留。默认 `33a1f418f4cb4d74964442577820a316` 从固定普通草稿运行中，fresh未启动，不称默认或类收敛。

363默认R1 `688d9ed9fdb14a9e8a7291f182e4bff4` 经同session恢复完成，但实际13章仅第5章EPUB有错位数字、合法归属0，MD／TeX章号均缺；7个来源是原普通Popo既有text/header，不是已修数。模型接受自述不采纳，R1不做目标fresh。R2只补已存在先导也必须读SHA并归属，不按header/page_number排除，缺块路径不变。新测试最终65项GREEN，完整链 **32文件1408项／十一链全0**；三书缓存管线／QC0、missing_real0/0/0、比较0/0/0，旧格式缺块保留。R2默认=`7815ef3c18434ce9a24c0b32f3f56cbf` 新session运行中，fresh未启动；尚不称默认／类／Goal闭环。

363 R2默认 `7815ef3c18434ce9a24c0b32f3f56cbf`／`a78818fd36b4427ea9c769216cbb56bc` 已完成：13个章号唯一／相邻／有归属，三格式均位于章题前，19nav／0断链，Stage1与baseline不变。默认遇相邻拒绝后使用既有归档＋插回，未放宽契约。28 dry／22 apply仅14配对；质量门pending、原草稿比较47、exam／TeX编译未执行。R1→R2四项已分诊，p196真实封底引文缺失仍使整书不接受。独立fresh=`f3e92bfa35b4465d990fb99682971ff9` 运行中，不称类问题或Goal闭环。

363 R2 fresh=`f3e92bfa35b4465d990fb99682971ff9`／`209625776fe7423f93ed686bcf71388f` completed，独立确认13章号，37文件／67指纹／baseline／PDF一致且零真实写入；p196黑带、断词、前页段界等仍否决整书。宿主valid=false仅31份源预览未随readout工作目录派生副本携带，证据携带未闭合。

病例364从R2隔离副本恢复封底来源：文字变体补齐4份移除账本后仅新增目标引文；完整黑带变体另以300dpi真实区域图保留引语＋竖排ELAND，三格式同SHA，EPUB实际内图已读，无重复文本且不可检索。map原表0、Stage1／structure不变，与R2比较real_loss=0／added=0、QC0，readout=`4b829283b4974e73a09956a50e4bc67c`。受控fresh=`843011058635467aa048f618a3f4b165` 进行中；不称默认／来源类／Goal闭环。

364首次fresh `843011058635467aa048f618a3f4b165`／`e0b5a0dee43446eab679b631dbf8111a` 宿主valid=true但否决0.19裁图：低于原空框0.203，末行／ELAND裁切。现同隔离副本以0.205重裁，既有归档＋插图替换而非原地改asset；新SHA=`0a9e835f…0576`，三格式同图、旧引用0、Stage1／structure不变、比较0／added0、QC0，readout=`8431e10ea53843e5bf82f7971377d005`。图像仍不可检索；修正fresh=`984a8c8b4d6f4ba9aa029a83fa5d11c2` 进行中。生产语义未变，默认与Goal不闭环。

364修正fresh=`984a8c8b4d6f4ba9aa029a83fa5d11c2`／`db5e35ad36ca4c9ba7588e9c0d3387d7` completed，宿主valid=true、43文件一致、零真实写入；独立确认黑带引语／ELAND完整及三格式同图，不可检索限制保留。仅受控样例成立，整书不接受。365现有根因是省略的p196整页未重读空框／黑带，仅底部条码成功；拟只补省略页待核区域按原bbox重读的工作流约束，尚无生产修改，未commit/push。

### 病例365：省略页图重读约束

p196整页曾 `image_elided=true／omitted_pages=[1,196]`，随后只读底部条码而未读空框／黑带。workflow现要求省略页上的待核来源区域按原bbox或完整区域重读，同页其它区域不替代，未覆盖保持待证。新测试经目标FAIL后66项GREEN；完整链 **32文件1409项／十一链全0**，三书管线／QC0、比较0/0/0，旧格式缺块保持。默认=`cba5d4c998b543d3abfba9d2b3b9bb9d`／`592e40c6a3d040ec82430bb9ec7cf7eb` completed：补读非elided但7章号合成化、封底引文错锚p195且ELAND无图，整书不接受。重复source_id插入先于归属歧义，病例366精确冲突守卫仅拟议。fresh=`42e5fde312e44917b2a187b1bca449bc` 运行中。这是工作流约束，不是新检测器或类闭环；未commit/push。

365 fresh=`42e5fde312e44917b2a187b1bca449bc`／`dd5f1eee985743b09b1230713ed4bd92` 宿主valid=true、37文件／67指纹／52源预览保持、零真实写入；仍证运行页眉、封底归属／社标等，整书不接受。病例366拟仅拒绝非嵌套Stage1插回产生精确重复source_id，保留先审归档再插回与显式唯一后缀；3项测试先RED；公开后缀不支持改作负例，未新增API。守卫已实施，mutate109项经夹具修正后全绿；真实plain重复innocent:60的dry-run／apply均拒绝且文件不变。完整链 **32文件1412项／十一链全0**，三书管线／QC0、比较0/0/0，旧格式缺块保留。默认=`4d70c4447c054ba48595970963f8fc9e` 运行中，fresh未启动，未commit/push。

366默认 `4d70c4447c054ba48595970963f8fc9e`／`738561a77baa44cf80384370340da1d0` 改为章号并入章题，attachment0、原章号仅7个仍在，第3章正文仍夹带3；封底引文错锚p195且无黑带图，整书不接受。重复source_id守卫与1412项完整链仍是独立收益，不冒称默认章号或类闭环。fresh=`2a66410761514a3396e3fce2d30f9172` 运行中。367只读章号来源核销仅拟议，未实施，未commit/push。

### 2026-11-16 病例367／369：数字先导来源核销

`diagnose` 的有界 `source_heading_lead_coverage` 只读列出原Stage1数字header/page_number与同页正级标题几何相符、但原身份或有效heading_attachments未核销的候选；不自动修复，不扩大工具数或权限。默认whole-book workflow在 `total>0` 时逐项按stage1_idx/page读取原块并核原页，只有证实为章号才走现有原块插回／归属；禁止以合成文本、章题合并或重复插入替代，原有每批dry-run与真实三格式核验保持。真实版本区分与1422项完整链已验；369默认执行与独立fresh另验，不称来源类或整书闭环。


病例370补充：`readability_scan` 的 `book_title_match=true` 仅标记有效正文两页的非title短串与元数据书名／主书名精确同形，供原页复核，不自动删除。合法title不计入，普通重复组仍至少三页。默认workflow只在原页证实为运行页眉后使用既有popo_remove，保留归档／Stage1／PDF并独立dry→apply、读实际三格式。真实368命中371／677，三书无此新类型误报；完整链和默认效果另验，不提升为整书闭环。


### 2026-11-16 新书fresh与主机审计边界（371／372）

《围城》默认及独立fresh均已completed/readout。fresh=`ba1e6d78218e4634912104c1c63dadae`／`3e625084ca6a46aa88303fed05366e93`，work20／baseline17／归档43／PDF／67指纹一致，源预览31份不变，fresh另生成23份只读预览。一次pdf_crop_image被write_denied拒绝；主机证据将“尝试写入”“成功的书籍／归档写入”“允许的预览输出”分开，不能把一次拒绝写成发生实际写入，也不能把预览增加隐藏成全目录零变化。实际三格式仍证对白误并、章一合成来源、p8源字错误与注720未引用，整书不接受。证据 `_regress/holdout-next/weicheng/review/host-audit.json`、`weicheng/host-product-read.json`。

《苏联兴亡史纲》默认attempt=`8d31069c4f9546eaaff6923418222011` 为whole-book／write，从固定普通草稿运行，65个baseline文件／PDF／67指纹已核。主Agent已读印刷目录p11–22，旧结构只标p11–19造成目录范围／条目缺口，后四章正文／nav并未丢失。另有p346／348的上游OCR英文自检说明进入Stage1与成品；原页已亲读为无可读正文、仅轻微扫描杂点，未删块掩盖。默认结果、三格式与fresh待验；本轮没有新生产语义或新测试声称，GUI／发布、自动注文配对与新架构不扩大，未commit/push。


### 2026-11-16 病例372／373：长书默认fresh与只读OCR自评候选

苏联默认=`8d31069c4f9546eaaff6923418222011`／readout=`b61ed70290334e5a8559705b7e1c806d`，独立fresh=`3816128df9754ffcae8a7275bb0f8c13`／`efe31940654242149dff04032b0040ef` 完成。100项nav与后四章章首实际读回；p21–22目录文字在EPUB／MD的chapter_000伪章，不是正文丢失，front范围与toc条目仍未闭合。p835真实裁图三格式同SHA且正文完整，但图片不可检索。默认QC1／pending1573／格式fail／比较39／fail，21 apply仅8严格配对。fresh另证p2封底附属物、正文列表角色、后页层级与源字问题，整书不接受。

fresh的76个work／冻结文件与默认一致，baseline65／Stage1／PDF与184归档保持，19源预览不变、另增29只读预览，零实际书籍写入，root0／SDK清理。67启动指纹与默认一致；当前仅 `bca/scan_tools.py` 因373后改而不同，不把版本边界写成完整性失败或同版本通过。证据 `soviet/review/host-audit.json`、`host-source-target-read.json`。

373在现有 `pseudo_text` 新增三短语共现的 `ocr_assessment_text` high只读候选，仍由原 `_pseudo_gate` 进入pending、原页复核与归档处置，不自动删块或改源。真实跨书正例／负例先RED后GREEN；pseudo40、scan70、diagnose242、scan_extra75、contd_chain97分别通过，完整32文件1424项／十一强制链全0且不冒含另跑套件。真实苏联门禁恰新增两个pending；没有373默认模型效果或整书／类闭环声称，未commit/push。


### 2026-11-16 病例374：目录重试与验证入口

Stage2长目录现支持成对括号页码、连续目录采样扩界、仅目录源页的严格分段，以及复用现有全局提示的完整ID层级校准；任一分段／层级失败不采用部分结果，不自动修模型字符串或改变注文匹配。目录81/81，完整32文件1428项／十一链全0，真实苏联R3关键章级已核。详情见wiki/02、FIXLOG374及 `soviet/case374-final-validation/summary.json`。

验证时必须读日志中的“输出目录撞名避让”并定位实际交付品。R3及三书均曾交付到 `<stem> (1)`，同名缓存目录的旧EPUB不能作为本轮产物。`soviet/case374-delivery-audit-r2/` 记录当前源＋实际交付品的SHA、三格式、nav／章首与比较；早期同名读法已标stale，不作为缺陷或收益证据。R3仍有p2封底来源、chapter_000归属与格式问题，整书不接受。`default-after374` 使用固定R3实际交付候选和原普通baseline运行，无目标答案，独立fresh另验。固定候选p2的source_block／imprint覆盖均0，只有toc11–22待核1项，证据 `default-after374-source-gate.json`；0候选不等于无缺口。未commit/push。


### 2026-11-16 病例375：默认自验必须实际执行pseudo_text

374默认的实物改善与缺口均已入FIXLOG／HANDOFF；这里只新增一条工作流约束：自验至少单独执行一次 `readability_scan(checks=["pseudo_text"])`，不得只选其它checks让候选缺席。命中后仍按page/block_id核文字层与真实页图，保留／更正／归档沿用旧契约，不自动删除。

根因是374默认多次扫描均未选pseudo_text，且大诊断quality_gate被适配器截断；两个373候选没有原页读取或写操作。新runner测试只截取自验段，旧版5个断言RED，修后69项GREEN。完整32文件1429项／十一强制链全0；新默认 `fd1f49670df34429bf6f8866fcbba006`／readout=`5df20060d69742af8aedd184c6ee5e25` 从同一固定R3普通候选启动，不复用374修复结果，不注入答案。seq30组合扫描、seq438单项复扫均实际发生，p346／348各有1内联图，主Agent亦亲读空白；2140／2143经dry→apply归档，三格式目标短语0，原始OCR缓存不变。该样例改善不代表类收敛；正文／注文错位、错误段界、标点加工损伤和p2附属物仍开放，整书不接受。独立fresh首次attempt=`fb52a10f54194a4396cbe30fb0eeb90e` completed但answer为空，readout=`262ee5fd665940bd892ad2f3a28caf67`保留该部分；同一独立readonly恢复attempt=`8e1c2dab07864d48bda95c3a9e6c458c`／最终readout=`0569bdd420234054a8e668661bbae417`已形成正式报告。两attempt均零写调用、root0／SDK清理，76个work／frozen／default一致，baseline65／原始缓存21／PDF、95archive／13源预览不变，新增30预览；恢复时376 `stage2_common.py`晚于默认，不冒称同版。独立确认伪文字样例清除；p2、标点、后页标题、注文／段界仍开放，整书和Goal不闭环。374 fresh早于375提示，不冒称它已加载。未commit/push。


### 2026-11-16 病例377／378收尾边界

377只修 `_convert_punctuation` 对希腊／西里尔字母与罗马数字句点的保护，中文句末与普通英文缩写／URL／数学区保持；2个新反例RED→GREEN，33文件1475项含十一强制链全0。冻结375候选经显式外层一次dry→apply重渲，readout=`d2ad588552e541e898ca0020239c4963`；原数据、baseline、49实际资产均不变，目标CIP／注文三格式已读，EPUB／MD缺块0，与375即时比较0。fresh=`fc62a01402bb447d839796a61e61f7b0`／`9fb66bfa2d1744adaad6c36c699a3aee` completed，76文件work／frozen／受控一致，零成功写入、root0／SDK清理；archive143与源预览43保持，新增21预览。整书不接受，TeX42比对差异、旧角色、段界及p2来源仍开放。

378不增加工具数或写权限。现有 `note_block` 只把全page_footnote组记info且旧默认组合scan未选它；现新增原始Stage1 text误标page_footnote的待核候选，必须原始索引／页码／文字／bbox全符，不能自动改型。workflow要求单独note_block＋原始身份＋真实页图，证实正文才用既有popo_update，保留source_label/source_id/bbox／原文并独立dry→apply。真实旧候选83个待核、真注5128不报，376已纠正缓存0，全部文件SHA不变；1476项完整链与十一链全0，73项扫描另跑。默认=`5b61d5a031264991bf2312504fa66ccd`／readout=`64aa24f9985c4a56b22d8047388e3cd8` completed。83候选实际送达，仅645／1275恢复，余81待核；645三格式读回完整正文，其余误标仍在。73文件work／frozen一致，baseline／raw／PDF不变，root0／SDK清理；18 dry／15 apply仅5严格配对，质量门1599、TeX42、比较43／fail。没有p102／p200原页render_page，不把自述当视觉证据。fresh=`ecb2d78ed90444a0841787ba43511e11`／`7fb81c0a6256431dbd0df526f1ecc770` completed；73文件work／frozen／default一致，baseline／raw／PDF、archive92／源预览12保持，新增23预览，零成功写入、root0／SDK清理。独立仍证81角色候选、132条unsupported contd／6条blocked及p2等缺口，整书不接受。四书实际交付 `case378-delivery-audit/summary.json` 核41／15／19／5文件SHA，real_loss=14／0／0／0，nav97／10／105／41、链接有效；苏联格式缺块1／1／42，china QC1。旧中间目录结果已标superseded。候选数不等于修复，整书与Goal不闭环。


### 2026-11-16 病例379：封面尾页来源核销

`diagnose(include_quality_gate=true)` 新增有界 `source_cover_exclusion_coverage`，仅报告全书最早前页封面之后、keep=false封面尾页里精确source_id尚未归账的非空原始text/footer。空白、与首页压白同文、普通单页封面、kept／非cover、非法范围及缺Stage1不动作。摘要最多32项，沿用原质量门status但不加入issues；不自动改keep、删OCR自评或插图。

默认修复前须按stage1_idx/page读取原块并实际render_page；完好原字走既有Stage1插回，footer保留原身份与既有恢复通道。QR／条码OCR自评不等于无图，真实完整区域经裁图读回后才用既有image插入，不重复已有文字，并核EPUB／MD／TeX。自验复查该摘要，候选清零不能代替实物送达。

4组诊断正反例先RED，诊断250／运行时71GREEN，完整链 **33文件1485项／十一链全0**。真实默认378与最新普通管线各报idx8／9／10，plain／其余三书0；改名副本不用于身份核销。受控副本仅新增完整区域图5469及p2独立保留范围，p1排除不变；实际三格式同图同序已亲读，相对378 real_loss=0，原数据／baseline／PDF不变。图内文字不另作可检索正文，整书不接受。默认=`f7ef707d83244deabfa9afd7a8e26186`／readout=`51dab19ec1a647f690e7c6d2976e7f18` 与受控fresh=`2543b01f2bea4126b0a0e58e20677dfe`／`06933f2dc2354d49a22a9a04eb738a21` 均已完成。默认p2图像与目录已送达，但裁图重复已有定价；默认fresh=`9479c21ae28c4128808a484e20a077c5`／`b8024b9578a74eedb78306e2de4106e4` 独立确认该重复及p835图文重复。默认73文件与fresh一致，受控fresh76文件一致，均零成功写入、root0／SDK清理；baseline／raw／PDF保持。受控fresh未读p2资产，主Agent实物证据不冒称独立亲读。81角色候选、p3footer、段界和整书不接受，未commit/push。


### 2026-11-16 病例380：新增裁图与同页文字重叠

`readability_scan` 新增第16项 `image_text_overlap`。只检查真实资产、精确当前书prefix的 `bca_insert_image` 与同页原source_label=text的文字，复用 `_pseudo_bbox`／`_pseudo_overlap`，覆盖≥80%的每个pair报 `synthetic_image_text_overlap/pending_evidence`。不进入原质量门，不改变原伪文字60字／可疑信号阈值，不自动删图／删字／改型；跨页合块重复不借0候选关闭。

默认自验必须单独执行此check，按原页、实际裁图和三格式核销。扫描76／runtime72／contd97GREEN；真实默认379命中p2 text7／image5466，受控379及其他普通缓存副本0，源SHA不变。最终完整链 **33文件1486项／十一链全0**，扫描76／runtime72／contd97另跑；旧15项契约的失败和修正保留。四书实际交付41／15／19／5 SHA、nav99／7／96／42已核。受控379默认旧图5466归档，新图5468不含已有定价，重叠1→0，相对379比较0；实际三格式与QC已读，原资产／raw／baseline不变。默认380=`8dbcd48ebc744243a6563f90f3c92c01`／readout=`5498e00e82524f8bbf2c9238a1634a0a` 已完成，不继承379模型写入，baseline不变；受控fresh=`b31f3a9852094d49b7a8a5f10c6b9ae6`／readout=`051f07c8e59e4f2587da53aefd821767` 已完成。两者67指纹一致。整书和Goal不闭环。

### 病例380默认fresh与写入审计最终边界

默认380的独立readonly fresh=`09d196804ec240e4a4feb314a702c04b`／readout=`ffc5679a789a4522b0c530ea10bce789` 已完成正式报告，不接受整书。73个工作／冻结／默认文件一致，65个baseline、21个原始MinerU缓存和PDF不变；136份归档及19份携带预览保持，新增13份只读预览。事件没有成功书籍写入，root0／SDK清理与匹配宿主进程检查通过，启动与当前代码指纹均无差异。`book_accepted=null`、质量门pending、格式与比较fail不因QC0或候选0而改变。受控380 fresh的76文件同样一致、零成功写入。该结果验证readout／审计链，不证明整书或修复类收敛；后续改以未调试新书验证，不在旧书继续细修。

### Norman默认与fresh的实测边界

默认=`c020eb63f6fc41b0b7c8e7de4ac472e3`／readout=`cf99ae7878ce4a25a89d4831dbe072bb` 完成6次成功写入，9 dry／6 apply仅5严格配对，render_outputs缺独立dry，write_audit=false。默认工作／冻结255文件一致，baseline246与Stage1原始82文件不变；`default/host-audit-v2.json` 修正了第一版仅按`default`误匹配另一本书进程的范围错误，完整路径匹配为空。fresh=`f80f5cc92e8f430eb8c858d88ed15064`／readout=`022371221c6447b59154975edd507d32` 从默认冻结副本新会话只读复核，携带archive162／预览34并新增20份预览；fresh与默认255文件一致，baseline／PDF／原Stage1不变，零成功写入、root0／SDK清理、宿主匹配为空、启动与当前代码指纹一致。独立确认默认改善但不接受整书；其数学残留误报已由实际DOM证伪。该轮没有生产语义改动或类收敛声称。

### 《叫魂》默认、fresh与正文空页契约边界

默认=`b8c4451f5c574053ac270cc60ea17890`／readout=`8334718998344f8d9b1ce7d522f6b4db`，fresh=`598bbdebb55443c78710634162afad97`／readout=`f80da78882c345009fea7a083ca00da5`。默认15 dry／15 apply仅12严格配对，3次渲染缺独立dry，write_audit=false；67个work／frozen一致，baseline63／Stage1原始21／PDF不变，archive166保持。fresh与默认67文件一致，源预览38保持、新增21份只读预览，零成功写入、root0／SDK清理、宿主匹配为空、启动与当前代码指纹一致。

默认恢复117条目录、两个节标题和封底裁图，MD缺块17→0，但PDF156／292未送达。图像与文本插入都不支持无块正文页：跨页锚点被拒，`position=start`同样拒绝，不能借改结构或合成来源绕过。`soul/ocr-fallback/controlled-steps.json` 只保留失败证据和p156整页图，未写Popo／baseline／Stage1、未重渲，不是修复成功。独立fresh也未发现这两页，主Agent块表与产物检查补记。fresh另证英文标题缺失、边码、注文与层级缺陷，整书不接受；两书没有共享新根因，零新增生产规则。最终十一项强制链462项全exit0，详见根HANDOFF。

### 数学／福柯默认与fresh的最终边界

数学默认=`9d9ecb9e33634ccc9f992950eb313b56`／readout=`8147a0b3a8294b5b92b3319b06455637` completed；fresh=`0a5937557cc24dd1a96160e334c75295`／readout=`47bbea3a81e74f10a2aa433b82c87c0b` completed。314个work／frozen／default文件一致，baseline309／Stage1原始103／PDF与archive828不变，fresh零成功写入、root0／SDK清理、宿主匹配为空。默认修复p251并恢复章级结构，仍有目录图顺序／页属、目录V漏行、图版缺失、7条MD悬空引用和MathML字面noteref等问题；fresh“MD无目录图”被主Agent实物读回证伪，整书不接受。默认未加载后加检测，fresh已加载，启动版本差异单列。

福柯默认首次=`a4083e87bdf4403b9cb0bb4ffef4e3d5`与同session恢复=`9e2fc074f6df440ab1c0e9ad0d8b8d11`的原始turn/end均为供应商400 `Content Exists Risk`，分别57／0工具调用。第二次的本地外层 `error.json` 是预检状态不符，不能覆盖原始400证据；见 `foucault/default/supplier-failure-evidence.json`。fresh=`18844ea7a3b1490da0bf57dbd666a993` completed不等于默认完成；不做第三次盲试、不改提示规避、不换供应商或架构。当前Goal因这一真实外部阻断不能按“两本默认均完成”验收，保留中间态并报告blocked。2026-11-22补充：DeepSeek官方[内容安全说明](https://api-docs.deepseek.com/guides/safety/)明确 `400 Content Exists Risk` 为输入／输出未通过内容审核，输入还包括工具结果；不是余额不足或服务器崩溃的直接证据，具体触发片段未返回。它不能归因OCR供应商，不能用Unlimited／z.ai／MinerU的替换冒充解决。

### 2026-11-22 新会话恢复实例（默认完成，fresh另验）

普通DeepSeek健康检查成功，拒绝前 `footnote_candidates` 的71226字符工具结果单独回放也成功，不能把原400解释为余额不足、服务器崩溃或整书不可用。以未改动的Unlimited原稿另开 `foucault/unlimited-recovery`，默认attempt=`379dcac8fddd4d4b9d11eda21066d799`／readout=`4edca277c2664a0fa83847e37c68dadb` completed，约358秒，无400。封底定价／ISBN、目录范围、真实章题与35条星号注得到实际处置，三格式脚注109/109，30nav／0断链，原草稿比较pass。`host-audit-v2.json` 核18个work／frozen一致、baseline13、Unlimited原始5、PDF及archive28不变，10次成功写入、代码指纹一致、宿主匹配为空；审计的原始缓存目录口径已补 `unlimited_ocr/`，不再只检查mineru/vlm。独立readonly fresh=`ca61af0da61946e89190f243c332528c`／readout=`5929a743dbff45edbf6357f504fa44f4` 已完成，18个work／frozen／default一致，baseline13／Unlimited原始5／PDF不变，携带archive28／预览14保持，新增18只读预览，零成功写入、root0／SDK清理、宿主匹配为空、代码指纹一致。fresh确认上述改善，但另证运行页眉193处、跨页拆段118处、注文零绑定、两处章首错位、空白页合成块与封底仅数字无条码，整书不接受。主Agent读 `md/images/p001_002.png` 为空白图，不能采纳模型“条码已交付”的自述；同一会话继续 `source-coverage` attempt=`0250775b4ee947e29c17fed5778ac031` 补真实来源图，后续归档与fresh封存28份分开记录。

### 2026-11-22 封底条码受控修复与非整数ID边界

主Agent直接读 `md/images/p001_002.png` 为空白装饰框，fresh亦证条码只有数字；source-coverage只核文字不能替代图形完整性。已按p2原图三次校正裁图，最终 `assets/isbn-back-cover-3.png` 的ISBN／条码完整且无重复定价。`popo_insert(mode=image)` 原被旧合成块76.5拒绝，现仅在图片索引中排除不能作锚点的非整数ID，异常块原样保留、异常锚点仍拒绝。两测试先RED后27项GREEN，十一项强制462项全0。空白占位已归档，真实图插入并重渲三格式且已亲读，28个work／frozen一致，baseline13／原始5／PDF／archive49不变，宿主匹配为空；`isbn-host-audit.json`。这是主Agent受控修复，当前代码指纹与默认启动仅该工具文件不同，不冒充默认模型自主完成。QC `missing_real=1` 为归档空白图，运行页眉、跨页断段、注文绑定和结构树继续由同会话whole-book推进，整书与原Goal不宣称完成。单点外部失败的合法降级顺序已写入AGENTS和 `docs/BCA-研发闭环.md` §8.1：新会话／备用文本模型／既有工具／其他书可继续时不因一处失败停掉全局，但替代路径不得冒充原目标完成。

### 2026-11-22 运行页眉与真实章首修复

`stage3_epub.py` 正文渲染现排除原始 `source_label=header`，合法heading_attachment仍独立前置；不是删原始块，也不是按重复字符串删除正文。两个反例先RED后99项GREEN，十一项强制463项全0。原页确认的74／637／640／1057仅改type/level，front_matter去掉p7误归类，真实部章与三格式已读回。

`popo_remove` 新增显式 `allow_legacy_synthetic_ids`：默认false；仅当显式开启且source_id／source_label均空时，才归档有限正浮点旧合成ID，真实来源ID仍拒绝。空白p8合成块76.5已归档，随后 `structure_rebuild` 成功，四部十章、13/13目录锚点、幻影合成标题0、29nav／0断链。`chapter-host-audit.json` 实测28个work／frozen一致、baseline13／原始Stage1文件5／PDF／archive101不变，宿主匹配为空。QC黄灯为两个前页空标签；格式缺块EPUB345／MD343／TeX347主要是明确排除的运行页眉，不当作真实丢字，注文绑定／段界仍未闭合。最终readonly `chapter-review` attempt=`e424c06b3d1646f6a7b139346bebb000`／readout=`22b7ab8b0769474ab1b8a77e6c54fb0d` completed，28个work／frozen一致、零成功写入、root0／SDK清理，新增23份预览；独立确认章序和页眉清理，注文／题页／contd仍不接受。

### 2026-11-22 福柯受控五条注文与最终复核边界

`bca/footnote_tools.py` 的两处上标匹配现接受Unlimited `$ ^{…} $` 外层空白，候选识别有跨书证据；Stage3全局显示放宽经数学实物否决后撤回，不冒充默认渲染能力。福柯按原页只绑定115→117、125→206、176→207、204→210、687→688，EPUB／MD各5引用5目标0悬空，TeX在原位置有5个 `\footnote`。其中4个正文标记仅做受控定界空白归一，3个章末text块恢复page_footnote；p31正文枚举未误绑，原始Stage1／baseline／PDF不变。

候选readout=`6ae1f2186aad4a05b78f002569a9fd8a`，当前35个文件仅popo与三格式差异、新增绑定及6份页图，见 `footnote-review/final-integrity.json`。第一次最终fresh=`8c3474db0c384fdfa3901bd462ede5bf` 遇DeepSeek400且零写入；从同一冻结副本新开会话，fresh=`b16797eb5d3f41adb5530081a41cdc7c`／readout=`346e6d61b6a749c68a6dd8d1e0c33e04` completed，独立确认5条链接、四部十章与29nav／0断链，整书不接受。35个work／frozen／候选一致，archive149不变，新增19份只读预览，零成功写入、root0／SDK清理、宿主匹配为空、当前代码指纹无差异；默认启动的四处受控代码差异不倒填为模型自主能力。`207.contd=209` 被header块208的既有守卫拒绝，注[2]后半句未并入；数学异常DOM／MD定义边界、p188多一星、题页来源、ISBN图文重复及其他注文／contd均保留。`compare-with-final-structure.json` 保留1项注[2]比较差异。最终16文件787项含11强制链全0，整书与注文类不接受，原Goal仍blocked，未commit/push。
