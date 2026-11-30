# Heading Attachments Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.
> 本会话由主Agent依批准连续执行、分阶段留证；用户未要求commit，不新建缺失未提交成果的工作树，不暂停等待重复批准。

**Goal:** BCA可以用有源身份和页图证明的显式关系，把同页相邻先导标签放入既有部/章标题之前，三格式与owner一致。

**Architecture:** 根模块 `heading_attachments.py`统一身份/hash/边界/冲突/几何校验及有效关系解析。`structure_set`复用页图证据校验，验证通过才把证据封存为书内不可变hash资产并写结构关系；共享单元携带先导标签，EPUB/MD/TeX共同输出。无声明不动作；无效历史声明走旧渲染并出pending，不静默通过。

**Tech Stack:** Python、现有BCA registry/快照、EbookLib、BeautifulSoup、unittest；测试输入与输出限_regress。

---

### Task 1: 统一契约与正反例

Files: create `heading_attachments.py`, `tests/test_heading_attachments.py`.

1. 先写正序/反序同页双块、非邻接/跨页/正文外、重复身份/自环/冲突toc、hash过期、contd/绑定/资产/样式、布局不明、证据失效测试。
2. `.venv/Scripts/python.exe tests/test_heading_attachments.py`先确认RED，再实现最小统一校验；记录输出。
3. schema v1 records包含source/target source_id、双方完整块hash、page、layout=single_column_horizontal、note、evidence。目标为真实部/章标题。只在这一关系内抑制源的原类型，无整页排序。

### Task 2: 现有工具受控写入

Files: modify `bca/structure_tools.py`, `bca/popo_tools.py`, `bca/evidence.py`; extend new tests.

1. popo_list增加source_id/bbox/block_sha256便于模型提交真实身份/hash；structure_get暴露关系，structure_set只允许整根替换（首次缺键可创建），不开放任意字段。
2. dry-run验证页图并预览，不封存/快照/写书。真写将页图封存到书内 `heading_evidence/<hash>.png`，关系仅持有书内相对路径；源run目录移动不使书籍失效。共用校验器复核，再快照structure和本次新增资产的missing状态，原子写；异常回退原字节及删除本次新建文件。回滚复用已有机制。
3. 拒绝任一坏记录时整批零落盘；已有无效关系可通过整根置空移除；测试真实registry dry-run/apply/rollback与故障注入。

### Task 3: 三格式与扫描一致

Files: modify `stage3_epub.py`, `stage3_export.py`, `bca/scan_tools.py`, `bca/diagnose_tools.py`; extend new tests and relevant existing tests.

1. 正文 `_render_popo_body`追加可选关系/诊断参数，所有正文调用方传入；front/back不消费正文关系。计算层级时排除已附标签，主标题结构仍由原toc决定。
2. 源块跳过原分支，目标单元带heading_lead；EPUB在h1/h2之前、MD/TeX在单元标题之前输出同一标签，不添nav。有效目标不与前一近似标题静默去重，避免标签误归前单元。
3. `_contd_body_scope`使用统一关系解析，段落map把标签记为目标标题的独立element并收束正文；不影响前段正文累计状态。diagnose/verify将关系失效明确记pending。
4. 针对首标签空壳章、反序、译文选择、实际EPUB/nav、MD/TeX顺序和owner映射补测试；无关系样例输出不变。

### Task 4: 完整验证与BCA复验

1. 新测试及相关BCA结构/扫描/诊断/导出测试通过，再按AGENTS跑十一项强制链；保留日志和真实退出码。
2. 四类暂存书缓存管线回归（--skip-mineru），逐本QC、亲读EPUB nav/章首/垃圾项和三格式。先登记书单/缓存/基线；非目标既有告警不改判。
3. 两书另从封存终版复制，通过真实工具应用六组关系，核全部非目标变化、内容顺序、注/资产/正文owner与回滚。此为开发侧回归，不冒称自主修复。
4. fresh-context两书BCA复验仅给通用任务/新工具契约，不给六处答案；保存events、usage、审计、成品和独立读回。实验host仍隔离npm DSH，不改变ADR-0001。

### Task 5: 文档与交付

先更新长期wiki/BCA工具文档、SOP/看板与根HANDOFF，再追加FIXLOG实施/验证增量。核内部链接、轮次diff、继承文件和书库隔离。没有GUI可见改动则不伪称GUI验收；若涉及产品实例，按AGENTS重启dev加载后再交付。未经本轮实际运行的测试和产物均标历史/未验证。
