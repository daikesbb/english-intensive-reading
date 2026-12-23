# English Intensive Reading（英语精读单文件离线网页生成器 / AI Skill）

将真实高考/四六级英语试卷 PDF（阅读理解、七选五、完形填空、选句填空、语法填空）转换为**单文件、零依赖、完全离线**的交互式英语精读 HTML 网页，兼容低配 Windows 7 机器上的 Firefox 115 ESR 与 Edge 109（`file://` 直接双击打开，无 CDN、无外部字体、无网络请求）。

既可以作为标准 Python 构建工具链独立使用，也可以直接作为 Agent Skill（包含 `SKILL.md`）导入 Gemini / Claude Code / OpenCode 等 AI 编程助手。

## 核心特性

- **逐词点击查词**：内置清洗后的 7,033 词本地词典（初中/高中/四级/六级合并，已剔除国别音译/威妥玛残渣与方括号标签，按阅读高频词性排序），区分「本文义」与「常用义项」，支持熟词生义对比与词典例句。
- **固定短语与句子成分高亮**：支持非连续短语、句子主干/成分着色、语法点与双语译文切换。
- **全题型覆盖**：阅读理解（含表格与插图内联）、七选五、完形填空、选句填空、语法填空，支持「挖空 / 还原」模式与答案核对（无标答时可安全留空）。
- **四道零成本确定性校验（v1.0.0）**：
  1. 正文 + 题干 + 选项全覆盖「译文 × 本文义」交叉校验（拦截默认首义项错标，如 `film` 在“薄膜”语境误标为“电影”）。
  2. 屈折变化 × 本文义词性冲突校验（拦截动词过去式/分词误标为 `n./adj./int.`，如 `initiated` 误标为名词）。
  3. 高频功能词与异常词性校验（拦截 `a → abbr.`、`my → int.` 等词典排序陷阱）。
  4. 词表卫生校验（拦截选项标号 `b/c/d`、所有格独立词条与脏音译标签）。

## 目录结构

```text
english-intensive-reading/
├── SKILL.md                   # AI Agent Skill 规范与工作流
├── README.md                  # 项目说明
├── LICENSE                    # MIT 协议
├── assets/template/           # 离线阅读器前端模板（HTML / CSS / JS，无 ES Modules）
├── dict/dict_base.json        # 清洗后的 7,033 词本地基础词典（~2.1 MB）
├── references/                # 数据结构说明、示例 JSON 与质量检查清单
├── schema/article.schema.json # JSON Schema 定义
└── scripts/
    ├── vocab_base.py          # 从本地词典预生成词表（支持所有格与不规则变化）
    ├── sense_sheet.py         # 无歧义预填（--prefill）+ 紧凑选义表导出/回填（--apply）
    ├── reader_data.py         # 数据编译、弯/直撇号与所有格自动回退、结构校验
    ├── validate.py            # 结构校验 + 4 道语境/词性/卫生硬门禁
    ├── build.py               # 单文件离线 HTML 构建器
    └── merge_dict.py          # 词书合并与清洗脚本
```

## 快速开始（Python 3.9+，仅使用标准库）

```bash
# 1. 从试卷纯文本预生成基础词表
python3 scripts/vocab_base.py work/src/reading-a.txt -o work/vocab_base_a.json

# 2. 合并词表到文章 JSON 后，运行零成本无歧义预填
python3 scripts/sense_sheet.py data/articles/reading-a.json --prefill

# 3. 仅导出剩余有歧义的多义词紧凑表（覆盖正文 + 题干 + 选项）
python3 scripts/sense_sheet.py data/articles/reading-a.json --only-unset -o work/senses_a.txt

# 4. 写好 {"lemma": "sense_id"} 映射后回填
python3 scripts/sense_sheet.py data/articles/reading-a.json --apply work/senses_a_map.json

# 5. 严格校验全部文章
python3 scripts/validate.py data/articles/*.json

# 6. 构建单文件离线精读 HTML
python3 scripts/build.py data/articles/*.json --out dist/paper.html --title "英语精读试卷"
```

## 浏览器兼容性

- 不使用 ES Modules、不使用 `fetch`、不使用可选链（`?.`）或空值合并（`??`）、零外部资源。
- 面向低配 Windows 7 环境的 **Firefox 115 ESR** 与 **Edge 109**，同时兼容现代 Chrome / Safari / Edge / Firefox。

## License

[MIT](./LICENSE)
