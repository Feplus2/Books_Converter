

### 2026-11-14 病例296默认与fresh复核边界

默认回合与独立fresh均已完成，整书不接受。fresh=`4ada9a4002a94470b466a0becf231b95`／readout=`e162a738315b4f829cd6d5eb429f5d81` 的 `book_accepted=null`；格式覆盖与链接成功不证明源页完整，固定原草稿比较 `real_loss=17`、质量门pending与exam未执行均保留。

现有30工具可以独立恢复原行或插入真实区域，但默认曾把漏行拼入邻块，报告则把实际 `PART I` 写成源PDF的 `PART 1`。模型报告不能代替工具事件和实际产物；fresh关于旧图已覆盖数字行的描述也被独立资产／文本身份否证。后续仅收紧默认工具使用约束，不新增匹配、绑定或删除语义；其效果待新的固定草稿默认回合与fresh验证。


病例298不新增工具或守卫，只收紧上述默认使用约束：禁止漏行拼入邻块、以报告规范化代替源字更正、仅凭单张页图保留连续编号中的I/l与1混淆，以及以快照代替每批独立dry-run。四个任务消费边界测试先得到13个预期子断言失败；最新29文件1210项含11强制链与真实MCP全exit0。默认 `default-case297/callme` 与fresh均已完成，整书不接受：源字更正0次，PART I与p185误并仍在，5次写入缺对应dry-run；fresh独立确认PART 1、WITHDRAWN切边和裁图重叠。


TeX引语分诊补充：p33–34实际源页与块证明，跨段引语不一定具有显式contd，125.contd=-1而126→127存在；单段奇偶规则不能代表完整引语边界。不得为了消除裸引号新增contd、合并段落或把OCR多出的闭引号当源字。仅在显式续接链传递引号状态的方案不足以覆盖该真实样例，目前仍Proposed，生产引号逻辑未改。


### 2026-11-14 病例299只读续写组首候选（默认与fresh已完成，整书不接受）

`contd_chain` 新增 `indented_line_group_entry`／medium：当 contd 从普通宽度散文锚点进入同页、同缩进、至少三个连续单行块的首块时，提示独立诗行或短行组可能被拼入前段。复用 `stage3_epub._indented_source_line_ids`，组内已有显式contd、缺bbox／缩进／普通宽度锚点时不报；不自动认定诗行、不清contd、不改段界或源文件。

真实RED为3测试1失败、两个负例通过；固定普通草稿保留6条既有unsupported，仅新增1267→1268，源SHA不变，三书探针只命中这一条。相关扫描97／67项通过；29文件1210项、11强制链全exit0（新增专项另计）。三书管线／QC0、21组SHA一致，实际nav10／98／45及章首、四照片注文已读，上版比较real_loss均0，第三missing_real=2保持。默认attempt=`7b61944e3b6140da90c6edb2e599a898`／readout=`3f524bf8eea248ac9d8c5e42506b383a` completed，fresh attempt=`05e837cbd92240bfa5b6b8f673e95a7e`／readout=`5679b71f233140fea95cfd2cbef35eee` completed，book_accepted=null。p185在三格式恢复独立诗行，33次写入均有对应dry-run；源字更正与裁图均0次，PART I与p262漏行仍在，fresh独立确认整书不接受。候选可见性不等于默认自主修复。


### 2026-11-14 病例300部标题编号OCR只读候选

`heading_coverage` 新增 `heading_label_ocr_suspect`／medium：直接读取有效 `heading_state` 附属标签，同前缀下字母I/l与至少两个阿拉伯数字同伴才提示核文字层与全书体例；统一罗马数字、无有效附属关系或数字同伴不足不报。候选不推定正确写法，不自动更正源字。

实现先误用已过滤块表、吞空白归一和分组索引，改为直接heading_state；真实读回又发现文字错配，新增PART I断言RED后修正。相关74／67项通过，真实只报34／PART I及454,1242,1582，源SHA不变。`case300-label-ocr/validation/summary.json` 为29文件1210项、11强制链、全exit0、missing0（专项另计）。三书管线／QC0、21组SHA一致，实际nav7／96／45及章首、四照片注文已读；英文3个合成标签差异，朱书／第三real_loss0，第三missing_real=2保持。默认attempt=`4aa59bb21277414dbcde6db8213bdc22`／readout=`7447935e70004cb3ab1a8048e470bbeb` completed，fresh attempt=`a4578af7118b492d8b8cae5f920d9eda` completed，readout=`2ead4074cd034cc885b39d7602b8ca84`，book_accepted=null，整书不接受。PART 1与p185已恢复，source_sha256同步且active_sources四项、pending空；最终删除原始1882使EPUB由Stage1恢复旧图而MD／TeX缺图，一次裁图缺独立dry-run。整书不接受，候选可见性不等于自主修复。


### 2026-11-14 病例301正文奇数引号

`_emit_tokens_tex` 偶数引号沿用原交替路径，奇数只按上下文明确方向映射；`_tex_quotes`、标题／caption／脚注、数学区、EPUB／MD和段界不变。英寸等歧义保持原字符；`re-"hearsed` 先被误判开引号，新增RED后从开引规则去掉ASCII连字符，宁可保留歧义。专项22／导出88项通过；`case301-tex-context-quotes/validation/summary.json` 为29文件1213项、11强制链、全exit0、missing0。

隔离副本源JSON／MD不变、EPUB real_loss=0。TeX裸ASCII由fresh原62行变为扫描4行，其中2行preamble声明误报、2行断词／原直弯混用歧义保留。定向XeLaTeX一页已亲读方向正确；整书编译另有既有 `\par` 标题参数错误，未改无关语义、未称整书编译通过。三书管线／QC0、21组SHA一致，实际nav7／108／39及章首、四照片注文已读；第三2项差异为header与已定位长注文，false保留，第三missing_real=2保持。候选readout=`07e0efea1e134bfea226e36a3afe0877`，fresh attempt=`f4144fb0e5ab47dfbae1c7eb6d89fa86` completed，readout=`eb2e387b214b4d0389c9b8b24762f10f`，book_accepted=null。另证p187诗行合并与 `siia→süa`（块1281）待处理；其PART I罗马数字说法与PDF文字层冲突不采纳。引号窄能力不等于整书或来源类闭环。


### 2026-11-14 病例302先导标题TeX参数边界

`render_unit_tex` 在 `\chapter*`／`\part*` 的短参数中原插入 `\par`，使整书编译中止。有效preamble对照选 `\newline`，先RED后GREEN，TOC与主标题语义不变；相关heading19／export88项通过。`case302-heading-par/validation/summary.json` 为29文件1214项、11强制链、全exit0、missing0。

隔离副本源JSON／MD不变、EPUB real_loss=0；整书XeLaTeX成功179页，实际章首PART I与主标题分行清晰。夹具缺preamble与工具在tex目录运行引起目录锁均留记录，未删源文件或绕过校验。三书缓存管线／QC0、21组SHA一致，实际nav7／98／40及章首、四照片注文已读；朱书1项书名结构差异false保留，第三missing_real=2保持。候选readout=`422133ed775f44ceb2c08d16baafdac1`，fresh attempt=`7196fe327c8d493e99b94847d20107de` completed，readout=`b407188bfe02414191d11f480c0114bb`，book_accepted=null；fresh未编译，不据此声称独立编译通过。仅证明先导标题编译能力，p187诗行、siia→süa与馆藏图版缺口另案，整书与Goal不闭环，未commit/push。



### 2026-11-14 病例303／304只读证据边界

块1281的 `siia→süa` 仅在隔离副本以现有aggressive源字通道完成，dry-run缺顶层evidence曾被拒绝，补齐后apply与三格式重渲均留备份。`case303-siia/field-audit.json` 以真实Popo列表／id逐字段比较：1883块只有1281.content变化，其余1882块、structure、Stage1引擎及raw清单不变；page变化反例能被检出。三格式1809块missing0，比较real_loss=1是有意源字更正。修后readout=`8e16807bd6a6429585016d87773a5385`，首次fresh attempt=`38f6eeba35694f91a92cea68444f49bc`／readout=`c18ed4cff76d4660bee31d5803c59169` completed，但误取旧default-case300（Popo SHA=`684d0f3a…1815`），不构成修后复核。真实修后 `review-case303-r2` attempt=`4c44ca36cb8d4cce926c65c0629a362d`／readout=`01fc68011d884b48873a613eebb2b89e` completed，root0／SDK清理核验；work全文件SHA及baseline不变，EPUB实际含 `süa`。整书仍因p262馆藏图缺口不接受，模型未逐项证明该字，其质量门pass说法与readout的pending_evidence／accepted_exceptions=[]冲突，不采纳。未改工具契约或生产代码，未冒称重跑1214项链。

p187的冒号／混合引号跨行合并是另一项段界问题，不是显式contd错误。实际三格式与 `_indented_source_line_ids` 的几何覆盖均已核，普通引语续接负例必须保留；最小候选见 `case304-line-group/triage.json`，Proposed未实施。`verse`仍仅是popo/styles.py注释中的扩展位，病例196／197的章域／注节证据也未实施，未commit/push。


### 2026-11-14 病例305跨页问号空格

`_dehyphen_join` 只新增 `?` 后接ASCII字母时补一个空格，合并判定、源块与工具契约不变。正式测试在89项中先出现目标FAIL，修后89项全绿；`case305-page-join/validation/summary.json` 为29文件1215项、11强制链、全exit0、missing0。

隔离三格式重渲dry-run后apply，备份=`20261114-062824-8c55`。源Popo／structure／Stage1／raw清单SHA不变；EPUB实际block540为 `Oliver? which`，只变chapter_001；MD／TeX各只增加一个空格，`süa`保持。三格式1809块missing0、比较real_loss=0、EPUB断链0。探针误选另一段 `C'è Oliver?` 的初版审计保留，v2按完整句读回，未改生产语义凑通过。三书缓存管线／QC0，21组SHA一致，实际nav10／98／39及各章首已读，四图注保持，第三missing_real=2保持。默认attempt=`40137ead876d4582b45abaf9bd761852`／readout=`af59c7fc10dc4ea0a0048012094af55e` completed，三格式均读回目标空格；事件审计28次apply中17有配对、11缺独立dry（9裁图、2重渲）。fresh attempt=`faad4097a408493596d4b9b63ecedaf8`／readout=`ba034327069b4455b785c41bbe6260a7` completed，root0／SDK清理核验，work及baseline SHA保持。fresh另证p9出版者两行未送达；实际p262浅色行与306源字仍未闭合，其断词规则归因与Stage1原文冲突不采纳。不称段界类或整书闭环，未commit/push。


### 2026-11-14 病例307只读写入审计与308来源样例

`bca_runtime.events.summarize_write_calls` 以registry当前write标签审计同参数dry→apply，readout在既有attempt_metrics返回证据；snapshot create按apply、diff/list忽略、rollback按dry_run，非法输入显式invalid。runtime51项及29文件1217项／11强制链全exit0，真实case305仍26 dry／28 apply、17配对、11缺独立dry，readout=`bb8d3ca929604ab89a0ec96c3801c711` 的write_audit=false。三书管线／QC0，21组SHA一致，nav10／96／45及章首已读，四图注保持，比较real_loss均0，第三missing_real=2保持。默认首次因供应方无效JSON失败，readout=`752e70e9d9dc4cf78f8addbc24741072`；同session恢复attempt=`8db7eed457304c0ab1be958200bae40d` completed，readout=`fcf26790860d4b85ad87d9939eed2212`，但13次apply缺独立dry。fresh attempt=`3789fded87364e3bb54fe5733849265e`／readout=`6831f043c80a461185a2803b7d90b967` completed，root0／SDK清理核验，work及baseline SHA保持；fresh另证p2馆藏贴标缺失、PART I、两处多余引号和前页contd粘连，accepted_exceptions=[]，整书不接受，整书不接受。

病例308隔离副本恢复了p9出版者两行（1896／1897）、三处断词与man-woman（39／48／1216仅content），并以真实区域图恢复p262浅色行1898。原1878块逐字段不变，structure／Stage1不变。实际EPUB／MD／TeX均读回，p262成品SHA与源裁图一致，格式1809块missing0、consistent=true、比较real_loss=0／display_changes=3，源字差异不掩藏。修后readout=`af969397534c4f7cb7238a3b4116d032`；fresh attempt=`dfdb422c782a49ae9b2cb14095107294`／readout=`c78513c9ef3145ad8627cb3807ac3b51` completed，root0／SDK清理核验，p9与p262经独立复核，work及baseline SHA保持；质量门5条pending、accepted_exceptions=[]，整书不接受。仅隔离样例，非默认来源类或整书闭环，未commit/push。


### 2026-11-14 病例309第三书p4来源样例

`missing_real=2` 是p4副书名与作者未进入Popo，EPUB raw fallback已保留前两者而MD／TeX缺失，不是整页丢失。只插idx6／7／8为1933／1934／1935（before_id=9），备份=`20261114-074902-010d`，主书名idx5不重复插入、不新增标题语义。原1925块逐字段不变，structure／Stage1／raw清单保持，idx8仍为footer。

三格式重渲备份=`20261114-075003-adc4`，实际依次读出副书名、作者和出版社行，主书名不额外重复；1900被检块missing0、197注文一致、45nav断链0，QC missing_real=0，比较real_loss=0。修后readout=`6a00790ab05f40419ca4980690f463d1`，fresh attempt=`9e6ee3be7a2b494daffd7e5704234962`／readout=`8374c44bc86746f0b9972c6cb4ca2a09` completed，root0／SDK清理核验，work及baseline SHA保持；格式／链接pass、QC0、45nav断链0、exam未执行，质量门pending、原草稿比较fail。独立复核另证p4主书名idx5未归账，source_block_coverage.total=1；Notes段序／页眉／索引OCR等其他问题未闭合。仅隔离样例，未改生产代码或冒称另跑1217项链，默认来源类与Goal不闭环，未commit/push。


### 2026-11-14 病例310／311重页版式与出版社行

`_drop_duplicate_pages` 除原文字shingle外，要求至少两个普通块同文同型且归一化bbox各边差≤0.01；缺几何与孤块不删，连续脚注仅在原文与联合bbox一致时容忍拆分。第三书P1／P4不再误删书名页，《民法总论》P555／P557仍可去重，“原书缺页”短标签不删。`popo.convert._front_imprint_footer_ok` 仅在前置页、唯一底部位置及下一页Copyright／Press互证时恢复出版社行，source_label=footer与原始字段保持。真实三格式P4的idx5–8按原序保留。

### 2026-11-14 病例312 Popo指纹覆盖

`bca_runtime.runner` 已将 `popo/*.py` 纳入 `input.json` 的SHA清单，fake-host用例先FAIL后52项通过。原默认未记录convert指纹的事实保留，fresh的67个代码指纹与当前源码一致；只增加证据覆盖，不改权限、提示或书籍处理。

### 2026-11-14 病例313索引OCR证据驱动恢复

p333两处漏字 `112–41n7`、`to see authentic` 经PDF文字层与原页裁图证为 `112, 240–41n7`、`to seem authentic`。合法缩写页码范围否决数字倒序通用候选，未新增规则。隔离副本以aggressive一次合并更正1929，1928块仅此块content改变，其余1927块、structure、Stage1/raw与附属关系保持。三格式实际恢复，比较real_loss=1保留有意识源字更正。fresh初次失败后同会话恢复completed，但未逐项点名这两处，故仅按实际三格式和字段审计验收，不称独立逐字确认或默认OCR闭环。

### 2026-11-14 病例314版权页CIP段界

`stage3_epub._should_merge` 仅对两个精确CIP首行标签拒绝自动合并；这两个标签的显式contd也不得跨标签，其它显式contd、地址续行与近似标签保持，字段不自动清除。真实4段变2段先RED，修后94项全绿，完整链29文件1228项／11强制链全exit0。隔离副本仅清11／15.contd，其余1926块、structure、Stage1/raw与9.contd=10保持；所测两条CIP块间边界在三格式独立、real_loss=0。第二次默认与fresh也确认段界恢复，但出版社footer仍缺，整书不接受。

### 2026-11-14 病例315只读出版社来源投影

`diagnose` 新增有界 `source_imprint_coverage`：仅列保留页中有效bbox、既有 `_front_imprint_footer_ok` 为真且尚无source_id的footer，供popo_diff与页图逐项复核。它**不是**自动恢复器或整书通过证据，不加入原质量门issues，不修改验收状态或源字策略；source_id已归账、普通页脚、无效bbox与排除范围均不报。真实默认314-r2副本idx8候选total=1、scope=front，原text覆盖total=0且原issue类型不含imprint。diagnose217项全绿，完整链 **29文件1230项、11强制链全exit0**。默认attempt=`29f78ebcc12142528298ab6c047751f4`／readout=`f30fc1d789864f5ea2c32a18988b3e0c` completed，p4原图与三格式出版社行顺序已核，格式／链接pass，质量门pending、原草稿比较fail、exam未执行，TeX未编译。5 dry／8 apply仅3配对，5次apply缺独立dry。fresh attempt=`8f825f489bc94847a3df1ee6c5b8ece9`／readout=`754b8e5ac3c9447baee676fb5d994a0b` completed，67指纹一致且修后work／原baseline来源已核；root0／SDK清理核验，匹配进程为空，零写入，work／baseline／PDF与默认修后版本一致。格式／链接pass、QC0、imprint total0，质量门pending、原草稿5项标签差异false、exam未执行。独立确认出版社行，注124转义候选及标题／段界另案，整书不接受，整书与Goal不闭环，未commit/push。


### 2026-11-14 病例316注124转义星号（隔离样例）

p227原页与字体证明 `Torture and Democracy` 为斜体，Stage1／Popo含成对 `\*`，EPUB与TeX出现多余反斜杠。MD `\*` 是合法Markdown转义，三者不能混称同一显示错误。现有正文无通用斜体通道，三书缓存仅一处，不能全局去星号。隔离副本仅用aggressive将612.content改为同页纯文本约定，dry-run→apply与独立重渲各留备份；其余1928块、structure与Stage1/raw不变，EPUB block_index=144与MD／TeX均读回纯文本，比较real_loss=0。修后readout=`fbe1c3f4450e44dab21f4a24bd8f65d8`，fresh attempt=`3ab8e4d679e747e99719dd163a0ce5f2`／readout=`4c2a6ddb435b4d4695209d1a6fcf2b48` completed，67指纹一致，root0／SDK清理核验，匹配进程为空；一次pdf_crop_image被write_denied拒绝，work／baseline／PDF不变。未改工具或生产代码，未冒称重跑1230项链，不称默认OCR或整书闭环。


### 2026-11-14 病例317显式Notes编号text段界

`_render_popo_body` 仅在 `preserve_notes_order=True` 且普通 `type=text`／`source_label=text` 的块首命中 `_FN_MARK` 时拒绝自动回捞合并；显式contd、普通范围、注文角色和绑定不变。真实712–718的7段变1段取得RED，正式测试96项中仅目标1项失败后转绿。完整链 **29文件1232项、11强制链全exit0**；三书缓存管线／QC0，nav10／122／45与章首已读，四照片注文保持。controlled仅重渲，源JSON不变，注37–43在三格式各自独立，比较real_loss=0，readout=`d63548720a524b95977f49b0216e2c52`。默认attempt=`0bd527f98c114e9e87ee545abec5b5a5`／readout=`a09c1a3282a141618316ed0ae0b6f562` completed，注37–43三格式独立，712–718身份未改，默认6 dry／5 apply仅2配对、3次缺独立dry。fresh attempt=`2f8fc40ff0dc401b86da512c3e49a421`／readout=`8f7228320a0e442d8d03d31f9f8351fa` completed，67指纹一致，零写调用，root0／SDK清理核验，匹配进程为空，work／baseline／PDF与默认修后版一致。fresh未逐项点名注37–43，以实际三格式为证，另证 `$2`、书目破折号、标题与绑定问题，整书与Goal不闭环，未commit/push。


### 2026-11-14 病例318书目显式ref_text续段

`_render_pages_html` 仅在显式bibliography下按ref_text显式contd合并渲染视图：普通text／ref_text、相邻页与相邻id，复用唯一source_id、原始页码与原文校验。merge=False不改为全局合并，原Notes、来源数据、角色和绑定不变。真实 `Sin-／gapore's` 目标RED后，前后页41／段合并96／脚注16／导出88通过，完整链 **29文件1234项、11强制链全exit0、missing0**。三书管线／QC0，nav10／98／42与章首已读，第三书断词差异real_loss=1保留。controlled仅重渲，EPUB179完整书名、180独立Lam，注37–43、注124与出版社行保持，readout=`79aadbbbb0a9467da7ec3d0660310948`。默认attempt=`ea8893c937f44ddba79b69ebee88172c`／readout=`611d563d9c1c424eb07029112e8509e1` completed，EPUB179为完整 `Singapore's Old Guard`、180为独立Lam，ref_text关系与原文未改；默认7 dry／5 apply，4组配对，render_outputs缺独立dry。原草稿5个标签差异＋断词项共6项，false保留。fresh attempt=`3726e5fdd5e74e80ac318501e2df4714`／readout=`b656a7abd3bd46bc9c6029a20cb9bf19` completed，67指纹一致，零写调用，root0／SDK清理核验，匹配进程为空，work／baseline／PDF与默认修后版一致。质量门pending、原草稿6项已归因差异false、exam未执行；另证索引跨条合并与 `Dis-` 重复、印刷目次排除和OCR错字，整书与Goal不闭环，未commit/push。


### 2026-11-14 病例319美元符号与重复作者横线（隔离样例）

p54的 `$2`、p299／316的三个U+2014均由原页与文字层互证，不用fresh的两个横线建议。仅以aggressive逐块恢复126／1222／1552.content，dry-run→apply备份=`20261114-115710-e66a`，独立重渲备份=`20261114-115712-f8fb`。其余1926块、structure、Stage1/raw与角色保持，EPUB `$2` 与两处 `———.` 均读回，consistent=true，与318比较real_loss=0。修后readout=`4c04cee62b5549dc8a75743ba1482983`。fresh attempt=`96b55832d7204ad9999a82e63bfcb7c5`／readout=`782baf188e2543b6b64d5a1d404a2e88` completed，67指纹一致，零写调用，root0／SDK清理核验，匹配进程为空，work／baseline／PDF与controlled修后版一致；fresh未逐项点名 `$2` 与两处横线，以实际三格式与字段审计为证；未改生产代码或全局转换规则，未冒称重跑1234项链，不称默认OCR或整书闭环。


### 2026-11-14 病例320索引段界与重复片段

`_render_popo_body` 新增 `preserve_index_blocks`，仅显式index的普通text源块不走自动回捞；合法显式contd、其他范围与源数据不变。真实六块自动合并的RED后，段合并98／前后页41／脚注16／导出88通过，完整链 **29文件1236项、11强制链全exit0、missing0**。三书管线／QC0，nav10／98／41与章首已读。隔离副本仅删除已被完整下一条包含的 `Dis-` 尾部并清1618／1625错误contd，其余1927块与源文件不变，Academy仅一次、Chirac独立，比较real_loss=1保留有意去重，readout=`29229747552d45eb9312587a12a3af64`。默认attempt=`a08f4f60c1cb4bb2beddb5c160803b08`／readout=`49e6c1ba1df34d9b8d8cc642d135dacc` completed，67指纹一致；稳定source_id证明默认未修改重复尾部或两条错误contd，EPUB边界正确，MD／TeX仍有重复与Chirac粘连。fresh attempt=`51bd6171431f40a681bbe943d503876f`／readout=`c6b5e9dfd59849d291e94f76a0f5a2d3` completed，零写入、root0／SDK清理核验，work／baseline／PDF保持；未逐项确认索引目标，以实际三格式及source_id审计为证。paragraph_continuation review20仍待核销，印刷目次可由nav抵消的意见不采纳，整书与Goal不闭环，未commit/push。


### 2026-11-14 病例321续写review与重复残片（默认部分改善，fresh进行中）

默认320误以正文 `contd_chain=0` 代替续写核销，实际 `paragraph_continuation` 有20条review。工作流新增按原页／三格式逐项处置约束，不自动清contd；runtime53项先RED六个缺失断言后GREEN，完整链 **29文件1237项、11强制链全exit0**。三书管线／QC0，实际nav10／98／46与章首已读，real_loss均0；普通第三书无独立Notes，37–43三格式粘连的负例保留。

默认321 attempt=`1fec134ac59e4053863d3375c0f1fe57`／readout=`688f239ed8fe4557bf491599fd3795bd` completed，两个错误contd已清、Chirac三格式独立，nav48含7个恢复小节；`Dis-` 残片仍在，7 dry／9 apply仅6配对。隔离副本仅改1618.content删除重复残片，其余1928块与structure／Stage1保持，三格式无残片、Chirac独立，比较real_loss=1为有意去重，readout=`eff3013d589d4722b5b2322d7a2042ed`。默认部分改善＋隔离样例，不是索引类闭环；默认fresh进行中，隔离fresh未启动，未commit/push。


### 2026-11-14 病例321两份fresh边界

默认fresh=`32d6138731d244409ff7b1254a076d52`／`c6121119c5104c8484b47127b8c0417b`，隔离fresh=`66a5e36b0bbd48aba44512cbb1bc1062`／`fb557eb417594d24ba21e55d30307b54`，均completed、67指纹一致、零写入、root0／SDK清理核验，书籍输入保持。隔离审计误读默认readout后已修正run归属重验，未采用错误结果。目标以实际三格式和字段审计为证；小节层级、目次、源字、logo和注文绑定另案，不称索引类或整书闭环，未commit/push。


### 2026-11-14 病例322出版社logo与footer恢复边界（完整链与隔离样例已验，默认／fresh进行中）

原页证明 `↘` 是图形logo。仅当source_id对应原 `_idx`、同页唯一bbox、source_label=footer且除 `↘` 与空白外文字完全不变时，`_prefer_popo_page_content` 才恢复text；任意改写或错误索引不动作。真实43项先RED一个正例，计数修正后GREEN，完整链 **29文件1239项、11强制链全exit0**。隔离1936仅content变，1937插入真实裁图，其他1928块及structure／Stage1不变；三格式图片SHA一致、consistent=true，EPUB图在文字前（bbox定序），MD／TeX在文字后，比较real_loss=1为伪箭头删除。readout=`08b5a6168dbb4daeba418066af20fe83`。三书管线／QC0，nav **7／98／43** 与章首、四照片注文已读，标签／结构差异与额外back_03保留。默认与fresh进行中，整书与Goal不闭环，未commit/push。


### 2026-11-14 病例323误删p14半书名（隔离恢复已验，fresh进行中）

p14原图只有居中大号THE CHINA MODEL，默认322误删它并非运行头清理。隔离副本以stage1 idx46恢复新1937(type=title,level=1,before_id=40)，备份=`20261114-135955-f438`，其余字段及structure／Stage1不变。两种整树dry-run均added20／removed10，均未应用。实际渲染由Popo形成独立chapter_001半书名，42 nav、0断链，MD／TeX顺序正确，三格式missing0、consistent=true、real_loss=0，重渲备份=`20261114-140141-d71d`，readout=`8028f661d82449b78b42024a4a01c7b9`。仅隔离样例，未改生产代码或冒称重跑1239项链，不称默认标题类闭环，fresh进行中，未commit/push。


### 2026-11-14 病例322默认与隔离fresh最终边界

隔离fresh=`41ef687e15ef454f81d15edb847a99af`／`ee9e99e434ee492aafd44fcda5bfef28` completed，确认1936文字与1937社标图恢复。默认322=`cfcb13fbb5f149d6a5dbb3438d8e38f4`／`151a17a7c3de4fda80b233cc64d71fb9` completed但未修logo、索引contd并误删p14，10 dry／12 apply仅2配对。默认fresh=`281d4d47ef1f4d568e5fe8df32b90253`／`7949162041424a4bbc81208f301bb1a7` completed，仍证 `↘` 与索引重复；p14可省略的意见被原页及病例323否定。相关43项复验全绿，完整链29文件1239项。默认未闭合，整书与Goal不闭环，未commit/push。


### 2026-11-14 病例323 fresh最终边界

fresh=`eaaddcd27a3e4b028f87d7cdb79172ef`／`4ebdde8678464ccdb6592751e9afab60` completed，独立确认p14半书名在chapter_001，42 nav、0断链，MD／TeX顺序正确。67指纹一致、零写入、root0／SDK清理核验，work／baseline／PDF保持。整书不接受；隔离恢复不等于默认标题类闭环，未commit/push。


### 2026-11-14 病例324索引两处源字恢复（隔离样例与fresh进行中）

p333原图与文字层均为 `112, 240–41n7`、`to seem authentic`，默认漏字。controlled从323修后work准备，原baseline不变；仅aggressive修改1929.content，备份=`20261114-141251-75fe`，独立重渲备份=`20261114-141252-20ee`。其余1928块、structure／Stage1及半书名保持，EPUB块320与MD／TeX读回原字，consistent=true、nav42，比较real_loss=1为有意更正，readout=`4be8e99f6e1e4e3e9e5d574447f58242`。未改生产代码或冒称重跑1239项链，不称默认OCR／整书／Goal闭环，fresh进行中，未commit/push。


### 2026-11-14 病例324 fresh最终边界

fresh=`22223faf15124f11a8439bf3c93bfa67`／`7f3f69d1ca5644d789b3a6a5d100ec65` completed，67指纹一致、零写入、root0／SDK清理核验，work／baseline／PDF保持。未逐字确认 `240` 与 `seem`，以原页、字段审计及三格式为证。整书不接受；隔离源字样例不提升为默认OCR／整书／Goal闭环，未commit/push。


### 2026-11-14 病例325印刷目次来源恢复（隔离样例与fresh进行中）

p7为空白，p8含CONTENTS与10条章目及页码，自动nav不能替代。controlled从324修后work准备，原baseline不变，仅 `structure_set(front_matter[3].keep=true)`，备份=`20261114-142204-16c5`，独立重渲备份=`20261114-142205-1a55`；其余structure、Popo／Stage1保持。实际front_03与MD／TeX均含全部章目和页码，半书名及p333更正保持，consistent=true、nav43／0断链、real_loss=0，readout=`9facbd6ad244443f8d3b41a9728e6f66`。仅隔离样例，未改生产代码或冒称重跑1239项链，不称默认来源类闭环，fresh进行中，未commit/push。


### 2026-11-14 病例325 fresh最终边界

fresh=`5e3710d734cf479ab7400068f6de3ef6`／`8cefcada2e7c44f7974d1b9c6ec5f0b1` completed，独立确认p8印刷目次及页码在front_03送达，43 nav、0断链。67指纹一致、零写入、root0／SDK清理核验，work／baseline／PDF保持。整书不接受；隔离来源样例不提升为默认来源类闭环，未commit/push。


### 2026-11-14 病例326七个小节level恢复（隔离样例与fresh进行中）

7个level=-1的小节经原页与同型块证明应恢复level3。controlled从325修后work准备，原baseline不变；仅改134/201/217/245/267/298/311.level，备份=`20261114-143118-711b`、重渲=`20261114-143119-5117`。其余1922块及structure／Stage1不变。原始XHTML为7个h4，50 nav、0断链，MD／TeX层级正确，consistent=true、real_loss=0，readout=`20aabeee20294bf99e61523e76230099`。仅隔离样例，未改生产代码或冒称重跑1239项链，不称默认标题类闭环，fresh进行中，未commit/push。


### 2026-11-14 病例327注181身份恢复（隔离样例与fresh进行中）

p233原页证明181为普通注文。controlled从326修后work准备，原baseline不变，仅将672.type改为page_footnote，备份=`20261114-144419-cbe1`、重渲=`20261114-144420-25b8`；其余1928块及structure／Stage1保持。inventory确认Chapter 1注节恢复1–182，实际EPUB在180/182之间且class=footnote，MD／TeX同步，consistent=true、nav50、real_loss=0，readout=`7863b3c02b714fcc9a04e4e00c6281d1`。仅隔离身份恢复，不批量改型、不新增绑定，fresh进行中，未commit/push。


### 2026-11-14 病例326 fresh失败恢复与最终边界

首次fresh=`d79ea4af685b4eb4806e298782bdb254` 因MALFORMED_RESPONSE失败，readout=`ff357e73d6e443ae8e302a4f235c02b2`。恢复fresh=`93042991a6eb4afbb64a8e5803cf411f`／`a9fef09b69e94605b475629283d0078a` completed，独立确认50 nav及7个h4，67指纹一致、root0／SDK清理核验，work／baseline／PDF保持。`snapshot(list)`拒绝单列非写入操作，SHA证明无实际写入。仅隔离恢复，不称默认标题类闭环，未commit/push。



### 2026-11-14 病例333–334小图与来源图形覆盖

`stage3_epub` 仅对有效Popo资产、归一化bbox且宽度>0且≤0.25的image块传递宽度元数据；`stage3_export` 仅对该有效值使用原页相对宽度，图注去重保留inline与宽度元数据，普通图片／非法bbox仍走 `_TEX_IMG_OPTIONS`。`bca/diagnose_tools._source_imprint_coverage` 仅对同source_idx、除↘与空白外原文相同的出版社footer更正检查真实同页资产；图形中心须在原footer bbox内，裁图留白允许。原箭头保留、其他改写、错误位置或无效资产不错误放行／诬告；只新增pending，不自动改字、裁图或改质量门。

病例334最终确定性验证为 **29文件1253项、11强制链全exit0、missing0**，三书缓存管线／QC0、21组SHA一致，实际nav **10／97／41**、章首及四照片注文已读。默认attempt=`1b333a8d34fd47acb1e8e7e97d49b339`／readout=`09b2cdeb2efe46a888cb518ab630f8e2` completed，1936为 `:8` footer，1937为真实同页社标；独立覆盖total0，EPUB／MD／TeX同图SHA `0ed8db0a…36dee87`、134×120，TeX宽0.054版心。41项nav／0断链与front_01已读。目次、层级、注文、索引及比较差异仍开放，默认fresh进行中，整书与Goal不闭环，未commit/push。


默认334 fresh=`589f58a47512435daae29647f54a24e7`／readout=`7e28fff7929743d58c7545002152ca9c` completed，67指纹、零写入、root0／SDK清理与work／baseline／PDF一致性已核。独立确认社标及出版社文字，仍证目次排除、七小节level=-1、672误title、索引错误contd／粘连和注文零链接。1115实际level2／h3，fresh的相反陈述不采纳。仅默认来源图形检测与恢复样例成立，整书／来源类／Goal不闭环，未commit/push。


### 2026-11-14 病例335印刷目次排除待证摘要

`bca/diagnose_tools._source_toc_exclusion_coverage` 只读列出 `type=toc+keep=false` 的有效前后页条目、现有Popo页／块数与最多32个块ID；摘要最多32项，keep=true、封面／非目次及非法范围不动作。它不改原质量门、不自动恢复或删除来源。真实334的11个目录块被格式检查排除，source_block覆盖不含它们；新摘要total1且原gate SHA／work清单不变。新增诊断正反例、截断与runtime核销约束先RED后GREEN，诊断229／runtime56全绿；完整链29文件1260项、11强制链全0，三书管线／QC0及实际nav10／108／42、章首与四图注已读。默认335进行中，不称默认目次类或整书闭环，未commit/push。


默认335 attempt=`9b1503af2e304a2c963060063fb89bfb`／readout=`a81e8b1ae8c64672a40882cab3d5c109` completed。`structure_set` dry→apply恢复目次keep=true，source_toc_exclusion_coverage=0；11块在EPUB／MD／TeX逐项读回，42 nav／0断链。TeX行尾 `\\` 不是内容缺失。英文p13原页是PART I页而非目次，朱书p2是完整目次，候选不能自动恢复。七小节level=-1、索引和零注链未闭合，整书不接受；fresh进行中，未commit/push。


默认335 fresh=`c56b92de62e64d4eb8fc6bfe73fdb16d`／readout=`3d1a7f50d84b4da3a836b61a26d0ec45` completed，67指纹、零写入、root0／SDK清理和work／baseline／PDF一致性已核。独立确认CONTENTS及页码恢复，仍证索引缺240／seem误see、错误contd／断词、七小节失级与零注链；p14去重无记录不关闭。QC0、格式／链接pass，质量门pending、比较fail、exam未执行。仅默认目次恢复样例成立，整书与Goal不闭环，未commit/push。


### 2026-11-14 病例336索引倒序候选的文字层负证

`_source_index_range_coverage` 只在保留的显式index中检查裸倒序页码＋n注号，并要求完整候选在同页文字层去空白、统一横线后不存在；有同页证据的合法缩写区间跳过，缺文字层不动作。最多32项，不改原质量门或来源字。真实1929的 `112–41n7` 被单列，合法 `240–41n7`、`242–43n15` 不误报；初版119项误报、分组异常与夹具字体问题均留痕。诊断235／runtime57全绿，原gate SHA与work清单不变；完整链29文件1267项、11强制链全0，三书管线／QC0、nav7／98／42及章首、四图注已读。默认336进行中，不称来源类／整书闭环，未commit/push。


默认336 attempt=`858c60c69f824ff0883a3cf09d55ae30`／readout=`f69b656111ff4cbd928d9f50c5cca022` completed。1929以aggressive双证dry→apply恢复 `112, 240–41n7` 与 `to seem authentic`，source_idx=2758不变；EPUB／MD逐字命中，TeX为 `240--41n7`，旧串清零，候选0。49 nav含7个level3小节，注181为footnote；注节仍h2、零注链与比较8项不闭合。新社标136×157、三格式同SHA `36fb198b…895e`、TeX宽0.055。popo_update 8 dry／5 apply、render 0 dry／5 apply，不能全信自述；fresh进行中，未commit/push。


默认336 fresh=`9a696646940841e380e1c60cf8975e4b`／readout=`c9f3360b2faf422e8df0f8c72082cf01` completed，67指纹、零写入、root0／SDK清理与work／baseline／PDF一致性已核。独立确认索引来源恢复、目次和7小节改进；注节仍h2、索引断词与零注链保留，质量门pending、比较fail、exam未执行。仅默认索引来源恢复样例成立，整书与Goal不闭环，朱书p2另案，未commit/push。


### 2026-11-14 病例337朱书p2目次候选

朱书固定原普通草稿manifest与PDF SHA=`4e51a2f5…b0c` 已核；p2 `toc keep=false`，块4 `目 录`（:6）与块5整页目录（:7）俱在，`source_toc_exclusion_coverage.total=1`，索引倒序候选0。主Agent直接读p2，完整目录与页码属实。默认337以与336相同67指纹运行，无新增生产代码，不重复伪称测试计数；待核三格式与fresh，跨书默认与Goal不闭环，未commit/push。


默认337 attempt=`b3c5846d0d3f4d4eb524004b42d3d89d`／readout=`32b5881498484e2b82e823d784be4c88` completed。朱书p2 `keep=true`、候选0，19条目录行及页码恢复，112 nav／0断链，四图注保持；原草稿19条全缺。逐行内容齐但19条点线 `....→。。..`，原文精确不匹配；`_convert_punctuation` 重复调用非幂等，窄保护仅拟议未实施。模型另列44个level=-1候选，未批量晋升；比较3项保留，整书不接受，fresh进行中，未commit/push。


默认337 fresh=`f8e24a5ad7c5481993f3d87b2620d5ed`／readout=`317cb223e0714eb1806fc9d115070d09` completed，67指纹、零写入、root0／SDK清理与work／baseline／PDF一致性已核。独立确认朱书p2的19条目录恢复，同时证 `....→。。..`、图注错序、p44 equation误标和44个节标题失级；质量门pending、比较fail、exam未执行。仅朱书目次送达样例成立，整书与Goal不闭环，下一步目录点线窄保护，未commit/push。


### 2026-11-14 病例338目录点线保护

`_PUNCT_DOT_LEADER_RE` 只对连续ASCII点＋行尾页码复用 `_mask` 原样保护，其他标点转换不变。新测试先RED，修后单次与重复转换幂等，普通省略号、URL与拉丁人名负例保持。完整链 **30文件1278项、11强制链全0、missing0**，已显式纳入标点测试。受控337修后副本独立dry→apply真重渲，19条点线在EPUB／MD／TeX原样恢复，源字段／baseline／PDF不变。三书管线／QC0、21组SHA一致，nav10／98／42与章首、四图注已读，第三书3项历史差异保留。默认338进行中，未commit/push。


默认338 attempt=`9cfb5b8bfe7d4c44a3b7d09d85c8b43e`／readout=`e7cb8d2a9d804233b1afa2d171cec50f` completed。19条目录行、页码及 `....` 在三格式恢复，`all_toc_lines_in_three_formats=true`、`leader_mismatch_count=0`，112 nav／0断链，四图注保持；比较2项历史差异保留，整书不接受。默认与受控fresh进行中；待其结束后仅修正本次插入的4处孤立 `\r` 为周边CRLF并复跑最终验证，不重写历史换行或语义，未commit/push。


病例338最终边界：默认fresh=`c796f5cd…09c1c`／`4d0ab728…0e29`，受控fresh=`a03cf3fc…5812`／`856fcda4…22bb`，均completed、book_accepted=null。67指纹、零写入、root0／SDK清理、进程为空，work／baseline／PDF一致；受控 `snapshot(list)` 被拒单列非写调用。19条点线由三格式实物验证恢复，整书不接受。换行后SHA=`39d45b1d…c1c8e`，孤立CR0，最终链 **30文件1278项、11强制链全0、missing0**；三书管线／QC0、21组SHA一致，实际nav7／109／43及章首、四图注已读，英文3个标签差异与第三书3项历史差异保留。仅目录点线样例成立，未commit/push。


### 2026-11-14 病例339渲染视图图注亲代守卫

`render_outputs` 不改工具契约。共享 `_restore_popo_caption_order` 对文字→图片与图片→文字都要求同页、图下bbox、非contd text及对应嵌套 `image_footnote`；图片→文字额外要求同来源前缀且原始Stage1索引相邻。失败方向是不改型、不换亲代，普通图后正文和BCA新造source_id不动作。源Popo不变，EPUB raw-pages、MD／TeX `_walk` 与TeX去重保持原路径。

真实case339受控重渲只改变MD／TeX目标段，EPUB XHTML不变；完整链30文件1280项、三书管线／QC0，默认与两份fresh均完成但不接受整书。详细证据见 `case339-caption-order/` 与 FIXLOG 病例339。prepare未携带run-local `_bca_previews` 导致的binding证据失效不是该渲染守卫的结果，另列病例340。


### 2026-11-16 病例366：非嵌套Stage1插回拒绝精确source_id冲突

365真实账本先重复插入已有章号source_id，再删重复块与原块并合成替代。现 `popo_insert` 在非嵌套stage1路径中，若 `书stem:stage1_idx` 已在当前Popo，于任何写入前拒绝，并提示先核旧块、需移动先审后归档；嵌套注脚、图片插入和公开字段不变。不支持公开 `source_id_suffix` 参数，未为伪来源新增字段。

冲突／旧身份移出后合法插回／后缀拒绝3项新增测试先定位旧行为；mutate109项最终全绿。旧contd／覆盖／嵌套夹具逐项改为合法缺失来源或有效锚点，原断言保留，没有撤守卫消红。真实plain的 `innocent:60` dry-run与apply均拒绝，全部文件SHA不变；证据 `innocent/case366-real-duplicate-guard.json`。`case366-validation/summary.json` 实跑 **32文件1412项／十一链全0**，三书管线／QC0、missing_real0/0/0、比较0/0/0，旧格式缺块保留。默认=`4d70c4447c054ba48595970963f8fc9e` 运行中，fresh未启动；不称类问题或Goal闭环，未commit/push。

### 2026-11-16 病例367：章号来源的只读核销

`diagnose(include_quality_gate=true)` 新增有界 `source_heading_lead_coverage`，共享质量门用 `source_heading_lead_unaccounted/pending_evidence` 报告待核候选。仅原Stage1的header/page_number纯数字、同页原正级标题、来源在上方且横向相交才进入候选；核销要求精确 `书stem:索引`、原文字／原标签／位置，以及当前块SHA与封存页图均有效的既有heading_attachments。缺源、身份失配、目标／归属无效分别保留待核；不自动插回、改章题、改层级或建立关系，合成来源与章题合并不抵消原来源。

7个专项先RED后GREEN，含合法核销、过期SHA、普通页码／小节、超大几何与坏内容负例。诊断242、runtime66、contract35通过；真实plain／366各13，363 R2／364修正版0，368为6个缺原身份的page_number章号，所有work文件不变。详见根HANDOFF与 `_regress/holdout-next/innocent/case367-real-coverage.json`。这是只读检测能力，不是默认来源类或整书收敛；工具总数30不变。


### 2026-11-16 病例370：正文精确书名重复的页眉候选

`readability_scan` 的 `_repeated_top_texts` 保留普通组至少三页的规则；新增 `book_title_match=true` 只用于有效正文两个不同页的非title短串与元数据书名／主书名精确同形，给medium原页复核候选。合法title不计入，无自动删除或改型。真实368命中 `[371,677]`／p110／192，其它三书无此新类型误报，所有work不变。workflow要求核原页与角色，确证运行页眉后才可既有popo_remove并独立dry→apply，保留Stage1／PDF／归档且读实际三格式。专项扫描70／扩展75／连续性97与runtime68通过；完整链 **32文件1424项／十一链全0**（扫描测试另跑，不虚加），三书管线／QC0、比较0/0/0，旧格式缺块保持。默认效果另验，不称整书或段界类闭环。


### 2026-11-16 病例379：封面尾页排除的来源候选

`diagnose(include_quality_gate=true)` 新增 `source_cover_exclusion_coverage`。`_source_cover_exclusion_coverage` 以有效前页cover条目的最早页为全书封面起点，仅报告其后 `keep=false` 页面里原始Stage1 text/footer非空且精确 `书stem:stage1_idx` 未归账的 `source_cover_tail_unaccounted/pending_evidence`。与最早封面页压白同文、空白、普通单页封面、kept／非cover、非法页／范围及缺Stage1不动作；摘要最多32项，沿用原质量门status但不加入原issues。

候选只要求复核，不自动改keep、拆页、删块、改OCR自评或插图。真实苏联默认378与最新普通管线均报p2的idx8／9／10；plain和其余三书为0，源文件SHA保持。默认workflow须核原块、实际页图与完整附属区域，按既有Stage1文字／真实裁图通道处置并核三格式；QR／条码自评不能证明无图，图中文字不能冒充可检索正文。完整33文件1485项／十一链全0。受控样例只新增图像5469与p2独立保留范围，原块不变，EPUB／MD／TeX实际同图同序已读，相对378 real_loss=0；默认379与受控fresh已完成：默认readout=`51dab19ec1a647f690e7c6d2976e7f18`；默认fresh=`9479c21ae28c4128808a484e20a077c5`／`b8024b9578a74eedb78306e2de4106e4`，受控fresh=`2543b01f2bea4126b0a0e58e20677dfe`／`06933f2dc2354d49a22a9a04eb738a21`。默认恢复p2但含已有定价重复，独立fresh同时证实p835图文重复；零只读写入与主机来源不变已核。整书及Goal不闭环，后续380只读重叠检测不自动删图／删字。工具总数不变。


### 2026-11-16 病例380：readability_scan第16项图像／文字重叠

`image_text_overlap` 仅对真实存在且source_id精确属于当前书的 `bca_insert_image` 与同页source_label=text的text/title/page_footnote，复用 `_pseudo_bbox`／`_pseudo_overlap`，文字覆盖率≥80%时报 `synthetic_image_text_overlap/pending_evidence`，给出双方ID、bbox、比例、资产和证据要求。普通原生图、header/footer/page_number、错身份、无效资产／几何不动作；不进入原质量门，不自动删图／删字／改型，原pseudo_text阈值不变，跨页合块重复另案。

真实默认379命中p2 text7／image5466，受控379及其他普通缓存副本0。扫描76、runtime72、contd97通过；最终33文件1486项／十一链全0，旧15项契约失败已保留并更新。受控380归档5466、插入不含定价的5468，重叠1→0，相对379 real_loss=0，三格式亲读，原资产／raw／baseline不变。默认380=`8dbcd48ebc744243a6563f90f3c92c01`／readout=`5498e00e82524f8bbf2c9238a1634a0a` 与受控fresh=`b31f3a9852094d49b7a8a5f10c6b9ae6`／readout=`051f07c8e59e4f2587da53aefd821767` 均已完成，67指纹一致；默认380的独立fresh尚未启动。整书与Goal不闭环，工具总数不变。

病例380最终只读边界：默认380的独立fresh=`09d196804ec240e4a4feb314a702c04b`／readout=`ffc5679a789a4522b0c530ea10bce789` 确认p2附属文字与QR／条码实际送达，`image_text_overlap=0`，但p3 footer缺失、目录源块链、注文身份、段界与格式差异未闭合，整书不接受。受控380 fresh=`b31f3a9852094d49b7a8a5f10c6b9ae6`／readout=`051f07c8e59e4f2587da53aefd821767` 的76文件一致，零成功写入，解除同页定价重复仅是单一样例。两次fresh的启动及当前代码指纹均无差异，主机零成功写入；既有完整链为33文件1486项／十一链全0，本次未重跑。`image_text_overlap`仍为第16个只读检查，不增加工具数，也不自动删图／删字；这些证据不关闭来源、图像、注文或段界类。

正文空页恢复边界（2026-11-22实测）：《叫魂》PDF156／292无原始识别块。`popo_insert(mode=image)`要求同页before／after锚点；`position=start`只允许明确keep的非正文front/back空页，且不与body／noise冲突，正文空页会拒绝。`popo_insert_text`同样拒绝无块页。不得用跨页锚点、改结构或合成来源绕过。受控 `soul/ocr-fallback/controlled-steps.json` 未写Popo／baseline／Stage1、未重渲，只保存失败证据；不能将裁图存在或封底小区域恢复能力外推为正文空页恢复能力。

### 2026-11-22 病例385：pseudo_text的孤立[插图]只读候选

既有 `readability_scan(checks=["pseudo_text"])` 新增 `bare_figure_placeholder`，工具数、读写权限与其它check不变。只接受精确 `[插图]`、原始 `type=text`／`source_label=text` 且同页无image块；这个精确短标记可越过默认 `min_len=6`，其它短文本仍走原阈值。返回medium置信度、marker、同页图块数与“原页复核、不自动删除”说明，不自动归档、改型、绑定或改Stage1。句中提及、page_footnote、非text来源角色及同页图块均不命中。

真实math3697／p156与foucault314／p96各1项，原页均无对应插图；五本设计内负例无此新类型误报，源SHA不变。正例先RED后GREEN，另有source_label负例；43项专项和十一项强制462项分别通过。三本真实缓存管线exit0，QC0／0／1、missing_real均0，nav10／96／40及章首已读，即时比较real_loss均0，源PDF／Stage1保持。两个默认占位未消，故仅是只读检测能力，不是默认转换改善或伪文字类闭环；证据 `bare-placeholder-validation-final/`、`bare-placeholder-pipeline/`。

### 2026-11-22 病例387：popo_insert(mode=image)与旧非整数ID

图片插入的索引现在只为整数ID建立合法锚点；无关的旧非整数ID（例如合成块76.5）在原始块表中原样保留，不改内容、不删除、不重编号，也不再使无关的合法图片插入全部失败。把非整数ID作为after_id／before_id等操作目标仍然拒绝，Stage1、原PDF与其它工具语义不变。没有开放直接编辑JSON或绕过归档的路径。

真实福柯封底空白占位已用完整ISBN／条码裁图替换并三格式读回。两个测试分别覆盖无关异常块保留和异常锚点拒绝，先目标RED后27项GREEN，十一项强制462项全exit0。`isbn-host-audit.json` 实测28个work／frozen一致、baseline13／Unlimited原始5／PDF／archive49不变；QC的 `missing_real=1` 对应已归档空白图，目录与结构红灯仍保留。仅称该样例及图片插入校验修复，不提升为来源、结构、注文或整书收敛。

### 2026-11-22 病例388：正文header过滤与旧合成块归档

`stage3_epub.py::_render_popo_body` 现在排除 `source_label=header` 的原始页眉，不再把文本页眉并入段落或把title型页眉当成章节。已核验的 `heading_attachments` 继续独立前置，真实title／text和front_matter不受影响；不是删除原始块，也不全局删重复文字。文本页眉与title页眉两个反例先RED后99项GREEN，十一项强制463项全0。

`popo_remove` 新增显式 `allow_legacy_synthetic_ids`，默认false保持旧拒绝。仅在显式开启时允许有限正浮点旧合成ID，并要求source_id与source_label均为空；真实来源ID仍拒绝，原块必须经既有归档后才移除，不支持直接编辑JSON。两个正反例先RED后111项GREEN。空白p8合成块76.5已按此通道归档，原p7真实部页及p159／p265真章首已恢复，当前四部十章、13/13目录锚点、幻影合成标题0。通用过滤与归档能力成立，但整书与注文／段界类仍未接受，见 `chapter-host-audit.json` 与 `chapter-repair-actions.json`。

### 2026-11-22 病例389：Unlimited带空白上标的注记识别边界

`footnote_inventory/candidates/bind` 的共享 `_LATEX_SUP_RE` 与 `_note_leading` 现接受 `$^{…}$` 和 `$ ^{…} $` 两种定界外层空白形式；普通 `$ x_{0} $` 数学式、未识别形式和原有来源身份不变。数学p78与福柯原稿证明此前漏检，新增真实候选与dry-run绑定反例。候选为high仍须核原页：p31的 `2.` 是正文枚举而非注文，不能直接绑定；`text_run` 也须先按原页恢复page_footnote身份。

这只扩展候选识别，**不表示Stage3会对所有带空白上标自动转换或链接**。全局显示放宽经数学异常DOM实物反证后撤回，未归一化数字上标不链接的反例保留。福柯仅在原页直证后做4处受控定界空白归一，恢复3条章末注角色并绑定5条；EPUB／MD各5引用5目标0悬空，TeX有5个原位置 `\footnote`。注[2]续句因既有header守卫仍未并入，数学p78的MD定义仍受旧异常DOM影响，均不能关闭。最终16文件787项含11强制链全0，详见 `footnote-review/validation-final/`、`final-integrity.json` 与FIXLOG病例389。第一次最终fresh遇DeepSeek400后，新会话fresh=`b16797eb5d3f41adb5530081a41cdc7c`／readout=`346e6d61b6a749c68a6dd8d1e0c33e04` completed，独立确认5条有效链接、四部十章与29nav／0断链；35个work／frozen一致、零成功写入、当前代码指纹无差异。整书、默认流程与注文类仍不接受。
