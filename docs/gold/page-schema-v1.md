# Gold 页面标注 Schema v1（书：圣殿）

每个 scan_page 一个 JSON：_regress/gold/saint/readers/<reader>/pages/pXXX.json。
所有文字必须来自页图直读；禁止参考现有转换产物。UTF-8，JSON 不允许注释。

## 顶层字段

{
  "scan_page": 18,
  "printed_page": "003",
  "page_type": "body",
  "running_head": "序篇·追逐梦想",
  "footer": null,
  "columns": 1,
  "blocks": [],
  "refused": false,
  "refusal_reason": null,
  "confidence": "high",
  "notes": ""
}

page_type 取值：cover | copyright | dedication | title_page | toc | preface |
part_divider | body | illustration | blank | colophon | back_cover | other

## block 字段

公共：id（页内 1 起）、type、confidence、note。

- type=heading：text（完整标题含副题）、level（1=篇/部分，2=章，3=节，4=更深；判不准 null 并说明）
- type=text：text（页内换行合并成一段；保留原文标点与错字；不翻译、不改写）
- type=footnote：text（注文全文，保留开头编号）、marker（正文对应标记，如 ①、1、*）
- type=image：image_index（页内第几张）、bbox（[x1,y1,x2,y2] 0-1000，估计即可）、caption（图注原文或 null）
- type=table：table_html（HTML 表格，保留 rowspan/colspan）、caption（表注原文或 null）
- type=caption：text、for_image 或 for_table
- type=page_number / header / footer：text
- type=toc_entry：text、level、printed_page（仅目录页；也可用 toc.json）
- type=blank：无 text

## 文本规则

1. 保留原书文字：不改错字、不补字、不繁简转换、不把全角改半角（规范另有约定除外）。
2. 页内自动换行合并为段落；段落之间用 block 边界表达，不用空行。
3. 页首/页尾的页码、书眉、装饰性大字单独成 block，不混进正文。
4. 目录页：先左栏后右栏，一条一个 toc_entry block；页码放 printed_page。
5. 表格优先 HTML，合并单元格用 rowspan/colspan，文字原样保留。
6. 图片只记 bbox 与 caption，不描述图片内容。
7. 看不清的字用「□」占位并在 notes 说明，不要猜。
8. 整页拒答：blocks 为空、refused=true、notes 写明；不要编造。

## 拿不准时的强制动作（不计成本）

- 字符/页眉/脚注/表格单元格拿不准：用 tools/crop.py 对选区按 300-400dpi 放大渲染，
  自己看放大图后再落字；仍不确定则标 confidence=low 并写 notes。
- 表格：先放大整表，再逐单元格核对；合并单元格用 rowspan/colspan 如实表达。
- 目录页：先左栏后右栏；页码在前的照实记录，不要重排。
- 插图：bbox 估计即可，caption 必须逐字核对。
- 内容审核拒答：记录 refused 后继续；可换更中性的转写指令重试一次；不要跳过不记。

## 文件与索引

- 每页一个文件；完成后生成 index.json（scan_page/file/confidence）。
- 已存在且合法的页文件跳过（断点续跑）。
- 最终写 _manifest.json，含 issues 列表（refused / low confidence / 缺页）。
