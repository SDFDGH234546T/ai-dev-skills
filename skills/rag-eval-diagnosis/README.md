# rag-eval-diagnosis

一套面向 **RAG 检索链路**的评估诊断与单变量迭代方法论（Runbook），附带一个零依赖的 CSV + 标准 JSONL Trace 一键诊断脚本。
适用于「文档入库 → 多路召回（向量 / 稀疏 / HyDE / 联网）→ RRF 融合 → Cross-Encoder Rerank → LLM 生成」这类典型系统。

不教你怎么搭 RAG，只解决一件事：**指标不好看时，怎么在 5 分钟内定位到底哪一环把正确切片弄丢了，然后只改一个变量去验证。**

---

## 它解决的典型问题

| 症状 | 你可能会误判成 | 真实原因（见 [references/anti-patterns.md](./references/anti-patterns.md)） |
|---|---|---|
| 网页结果 Rerank 齐刷刷 `0.99+`，私有库全被挤掉 | 精排模型不行 / 换更强的 Reranker | 精排前用 LLM 按问句"压缩"网页，人为造出虚高分 |
| 私有切片在召回和 RRF 排 `#1`，进 LLM 数量却是 `0` | 召回没命中 | 私库与网页混池共用同一条断崖线，被高分的网页一刀切死 |
| 含精确答案的正文块精排只有 `0.04~0.07` | 切片质量差 | 手册通篇写"本设备"，而问句带型号；Cross-Encoder 惩罚字面失配 |
| 粗排 `limit` 放宽了还是漏召回 | 召回能力不足 | 忘了联动放宽 RRF `Top-K`，融合阶段又被截断 |
| `Context Recall` 涨到 1.0 但线上不稳 | 优化生效了 | 假繁荣：私库仍归零，只是当次联网搜索碰巧命中 |
| `Faithfulness≈1.0`、`Recall≈1.0`，`Answer Correctness` 却降了 | 出现幻觉 | 答案多答了正确但 `ground_truth` 里没有的要点，被陈述级 F1 当 FP 扣分 |

---

## 安装

本 Skill 隶属于 [`ai-dev-skills`](https://github.com/SDFDGH234546T/ai-dev-skills) 合集。

**方式一：Agent Skills CLI 一键安装（推荐，自动识别多客户端）**

```bash
npx skills add SDFDGH234546T/ai-dev-skills --skill rag-eval-diagnosis
```

**方式二：手动安装**

Clone 仓库后，将 `skills/rag-eval-diagnosis/` 软链接或复制到你所用客户端的 skills 目录（详见[仓库根 README](../../README.md)）：

```bash
git clone https://github.com/SDFDGH234546T/ai-dev-skills.git
ln -s "$(pwd)/ai-dev-skills/skills/rag-eval-diagnosis" ~/.agent/skills/rag-eval-diagnosis
```

安装后在会话里说「RAG 召回率低，帮我诊断一下」即可触发，或直接使用 `/rag-eval-diagnosis`。

---

## 快速开始

先用内置脱敏样例体验完整诊断输出：

```bash
python skills/rag-eval-diagnosis/scripts/analyze_eval.py \
  --eval-dir skills/rag-eval-diagnosis/examples/eval \
  --logs-dir skills/rag-eval-diagnosis/examples/logs
```

在自己项目的**根目录**执行时，脚本默认查找 `./eval/result*.csv` 与 `./logs/**/eval_*.jsonl`：

```bash
python <path-to-skill>/scripts/analyze_eval.py
```

输出分三段：

1. **多轮评估均值对比** —— 自动扫描 `eval/result*.csv`，按修改时间排序，给出最新一轮相对上一轮的 `Delta`；
2. **最新轮逐题明细** —— 自动标注 `RECALL=0` 和疑似 `CHECK_F1_VERBOSE`（答案过于详尽被 F1 惩罚）；
3. **阶段漏斗与告警** —— 解析最新 `logs/**/eval_*.jsonl`，逐题输出 Stage 2 / 3 / 4a / 4b / 5 摘要与各节点耗时，并对「私有库切片归零」「Rerank 耗时超阈值」直接报警。

常用参数：

```bash
--eval-dir eval                    # 评估 CSV 目录
--logs-dir logs                    # JSONL Trace 日志根目录
--latest-csv <path>                # 指定展开逐题明细的 CSV
--trace-path <path>                # 指定解析哪个 JSONL Trace 文件（兼容别名 --log-path）
--metrics A,B,C                    # 自定义指标列（默认自动识别 Ragas 五指标）
--top-n 5                          # Stage 4a 展示条数
--kb-sources kb,milvus,local       # 自定义视为私有库的 source 名称
--rerank-warn-ms 5000              # Rerank 耗时告警阈值（毫秒）
--csv-only / --trace-only          # 只看 CSV 或只看漏斗（兼容别名 --log-only）
```

---

## 目录结构

```text
rag-eval-diagnosis/
├── SKILL.md                    # 方法论主体：5 步闭环（诊断 → 漏斗定位 → 分阶段解法 → 指标解读 → 单变量验证）
├── README.md                   # 面向人类的使用说明
├── references/
│   ├── anti-patterns.md        # 5 类高频反模式的现象 / 根因 / 正确做法对照表
│   └── trace-schema.md         # 语言无关的标准 JSONL Trace 协议与零依赖打点模板
├── scripts/
│   └── analyze_eval.py         # 零第三方依赖（Python 3.9+ 标准库）的评估 + JSONL Trace 诊断脚本
└── examples/
    ├── eval/                   # 脱敏两轮 Ragas 评估 CSV 样例
    └── logs/                   # 脱敏标准 JSONL Trace 样例
```

---

## 前置约定（重要）

1. **阶段日志格式**：脚本解析语言无关的标准 JSONL Trace（`eval_*.jsonl`），字段定义与 20 行零依赖 Python 打点模板见 [references/trace-schema.md](./references/trace-schema.md)。
2. **评估 CSV 列名**：默认自动识别 Ragas 五指标（`Faithfulness` / `Answer Relevancy` / `Context Precision` / `Context Recall` / `Answer Correctness`），或自动推断任意数值列，也可通过 `--metrics` 显式指定；另需 `question` 或 `query` 列用于逐题展示。

---

## 适用与不适用

**适用**：中大型私有知识库 + 联网搜索混合的问答系统；已有离线评估集（Ragas 等）但指标停滞；需要可归因的优化迭代。

**不适用**：纯 BM25 单路检索的小型系统（问题通常一眼可见）；没有评估集也没有日志、还不想补的；只想换个更强模型碰运气的。

---

## 许可

MIT，见 [LICENSE](./LICENSE)。
