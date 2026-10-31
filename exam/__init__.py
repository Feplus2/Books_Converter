"""exam — 书籍转换"考卷"工具包（判卷器 v0）。

设计取向：不做整本书的完美金标，而是出很多"小题"，每题独立可判，
Agent 改动后看"哪些题从错变对、有没有原来对的题变错"。

模块分工（互相独立，只共享 exam.common）：
    build_questions  金标目录 -> 目录小题（exam/questions/<book>.jsonl）
    toc_exam         目录小题 vs 管线 structure.json
    prop_checks      无需金标的"不该出现"检查（标记泄漏/跨页重复/页眉页码泄漏）
    readability_prop 轻量可读性 prop（按书冻结候选上限；无整书 gold 也能跑）
    text_recall      金标高置信页的文字召回/多余率（防"删内容过关"）
规格见 exam/SPEC.md。
"""
