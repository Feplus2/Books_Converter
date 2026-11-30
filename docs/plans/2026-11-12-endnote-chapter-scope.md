# 章域证据约束尾注候选：最小提案

状态：Proposed，未实施。2026-11-12。仅涉及 `footnote_candidates(mode=endnote)` 的候选过滤与诊断，不自动绑定，不改长注识别、源字、bindings 或 GUI。

## 已复现问题

第三书原普通草稿有697个正文marker、671条当前工具可识别逻辑注文。`max_distance=400` 时697个候选全部medium、high=0，最近页距取代了章域归属：

- PDF p16 Introduction的注1→465（Introduction注1），这一例方向正确。
- PDF p29 Chapter1的注1也→465，而本章注节从485开始。
- PDF p78 Chapter2的注1→465/466，而本章注节从676开始。
- PDF p125 Chapter3的注1→465/466，而本章注节从865开始。
- PDF p166 Chapter4的注1→465，而本章注节当前从注4（1053）开始；注1–3漏识别，不能把Introduction注1当替代品。
- PDF p194 Concluding Thoughts的注1→465/466/467/468，而本章注节从1116开始。

证据：Kimi run `case196-chapter-map.json`；FIXLOG病例196。候选全部medium意味着不能把“结构候选存在”当成“可绑定”。

## 最小变化

复用 `_heading_outline` 已有的 spine 层，不新增标题文字匹配。以 Popo 块序中最近的章级标题确定章域：

1. 正文marker块与注节各有章级证据时，endnote候选只从同一章域产生；跨章错配不进入建议绑定，另列 `cross_chapter` 诊断原因，保留来源与目标便于复核。
2. 任一方章域缺失或spine层不可用时保持现有候选行为，不借新规则提高或降低置信度。普通同页候选、binding校验、cap、排序与其它mode不变。
3. 不改变 `footnote_bind` 的page_footnote目标、编号一致性和dry-run要求；过滤结果不是自动接受。未绑定、漏识别和源OCR重复继续明确挂账。
4. 不处理长注断run、title误角色或源OCR重叠重复；这些分别另案，避免一处扩成新识别范式。

## 验收矩阵

- 两个章域各重用注号1：p29不得再指465，应指本章485；p78→676，p125→865，p194→1116。
- p166的注1不得指465；本章注1–3缺失时宁可无候选，不能用其他章注补齐。实际注4可另行按章域证据评估1053。
- p16仍允许465；同章共享注、同页优先与既有legacy行为不回归。
- 任一方章域缺失时输出与旧版一致；`cross_chapter` 只作诊断，不写bindings。
- 单测RED→GREEN、footnote_tools与完整强制链、第三书只读候选复核。不得为通过测试批量apply或宣称697条配对正确。

这是单一候选过滤规则，预算1。批准前不改生产代码、不写bindings、不调整默认距离或置信度。


## 病例255补证（2026-11-13，仍Proposed，未实施）

在病例254显式 `back_matter.notes` 的当前副本上重新执行只读inventory/candidates：
- 697个marker仍有2条合法绑定。默认candidates的183个marker形成424条候选，按现有title块序归一并排除大小写／冒号差异后，424条全部跨章；其中206条目标是text_run。
- 默认endnote的183条也全部跨章，全部medium。`max_distance=400` 仅作诊断：695个未绑marker全部medium，176条同章、519条跨章，不能扩大默认距离或据此绑定。
- 512个零默认候选marker中，191个在本章有同号page_footnote但超过60页（Introduction 16、Chapter1 175）；305个在本章有同号text_run（Chapter2 174、Chapter3 131）；其余16个本章没有同号精确注文（Chapter2 7、Chapter3 9），须与长注run／角色分诊分开。
- 原页p156的Chapter3注号148与p229的Chapter1注148内容不同，实际跨章错配成立。p78正文注2与p233 Chapter2注2一一对应，目标677为text。另一text_run候选386→693的dry-run被整批拒绝且未写入。

证据：Kimi run `case255-note-triage/{inventory,candidates,endnote,endnote-distance400,summary,source-pages,text-target-dry-run}.json` 及四张原页。没有改变本提案的批准状态，没有改生产语义、书籍结构、类型或bindings，也没有把候选过滤写成已落地。实施前仍需批准；可先处理不依赖新匹配语义的独立根因。


## 病例263补证（2026-11-13，仍Proposed，未实施）

- 病例262最终候选的只读 `footnote_candidates(mode=candidates,max_markers=700)`：697个marker，183个有候选，424条候选全部跨章，全部medium；默认300个marker会截断，不能把默认空结果当作无候选。
- 候选目标为217个page_footnote与207个text_run；text_run不能由footnote_bind直接消费。`footnote_audit(products)` 仍为0绑定，注文存在性与链接功能必须分别报告。
- 章域归并只使用已经原页确认的章级标题页，未自动过滤、改型或新增绑定；完整结果在当前run的 `case263-note-triage/{candidates-full,summary,candidate-domains}.json`。
- 当前证据继续支持本提案的必要性，但不等于获得实施批准。章域自动过滤仍需明确批准；p54 `$2` 源字恢复走独立的aggressive证据通道，与本提案无关。
