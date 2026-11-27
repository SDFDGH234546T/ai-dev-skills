# rag-eval-diagnosis

一套面向 **RAG 检索链路**的评估诊断与单变量迭代方法论（Runbook），附带一个零依赖的诊断脚本。
适用于「文档入库 → 多路召回（向量 / 稀疏 / HyDE / 联网）→ RRF 融合 → Cross-Encoder Rerank → LLM 生成」这类典型系统。

不教你怎么搭 RAG，只解决一件事：**指标不好看时，怎么在 5 分钟内定位到底哪一环把正确切片弄丢了，然后只改一个变量去验证。**

---

## 它解决的典型问题

| 症状 | 你可能会误判成 | 真实原因（见 `references/anti-patterns.md`） |
|---|---|---|
| 网页结果 Rerank 齐刷刷 `0.99+`，私有库全被挤掉 | 精排模型不行 / 换更强的 Reranker | 精排前用 LLM 按问句"压缩"网页，人为造出虚高分 |
| 私有切片在召回和 RRF 排 `#1`，进 LLM 数量却是 `0` | 召回没命中 | 私库与网页混池共用同一条断崖线，被高分的网页一刀切死 |
| 含精确答案的正文块精排只有 `0.04~0.07` | 切片质量差 | 手册通篇写"本设备"，而问句带型号；Cross-Encoder 惩罚字面失配 |
| 粗排 `limit` 放宽了还是漏召回 | 召回能力不足 | 忘了联动放宽 RRF `Top-K`，融合阶段又被截断 |
| `Context Recall` 涨到 1.0 但线上不稳 | 优化生效了 | 假繁荣：私库仍归零，只是当次联网搜索碰巧命中 |
| `Faithfulness≈1.0`、`Recall≈1.0`，`Answer Correctness` 却降了 | 出现幻觉 | 答案多答了正确但 `ground_truth` 里没有的要点，被陈述级 F1 当 FP 扣分 |

---

## 安装

本 skill 隶属于 [`ai-dev-skills`](https://github.com/SDFDGH234546T/ai-dev-skills) 合集，单独安装时只需拷出本目录。

**方式一：全局安装（推荐，所有项目可用）**

```bash
git clone https://github.com/SDFDGH234546T/ai-dev-skills.git
cp -r ai-dev-skills/rag-eval-diagnosis ~/.workbuddy/skills/
```

Windows（PowerShell）：

```powershell
git clone https://github.com/SDFDGH234546T/ai-dev-skills.git
Copy-Item -Recurse ai-dev-skills\rag-eval-diagnosis "$env:USERPROFILE\.workbuddy\skills\"
```

**方式二：项目内安装（随仓库走，团队共享）**

```bash
git clone https://github.com/SDFDGH234546T/ai-dev-skills.git
mkdir -p .agents/skills
cp -r ai-dev-skills/rag-eval-diagnosis .agents/skills/
```

**方式三：zip 解压**
把压缩包内的 `rag-eval-diagnosis/` 整个目录放到上述任一位置即可。

安装后在会话里说「RAG 召回率低，帮我诊断一下」即可触发，或直接用 `/rag-eval-diagnosis`。

---

## 快速开始

在**项目根目录**执行（脚本以当前目录为基准找 `eval/` 和 `logs/`）：

```bash
python .agents/skills/rag-eval-diagnosis/scripts/analyze_eval.py
```

输出分三段：

1. **多轮评估均值对比** —— 自动扫描 `eval/result*.csv`，按修改时间排序，给出最新一轮相对上一轮的 `Delta`；
2. **最新轮逐题明细** —— 自动标注 `RECALL=0` 和疑似 `CHECK_F1_VERBOSE`（答案过于详尽被 F1 惩罚）；
3. **阶段漏斗与告警** —— 解析最新 `logs/**/eval_*.log`，逐题输出 2a / 3-RRF / 4a / 4b / 5 各阶段的 Top-N 与耗时，并对「私库切片归零」「`node_rerank` 耗时 > 5s」直接报警。

常用参数：

```bash
--eval-dir eval            # 评估 CSV 目录
--logs-dir logs            # 日志根目录
--latest-csv <path>        # 指定展开哪一轮
--log-path <path>          # 指定解析哪个日志
--metrics A,B,C            # 自定义指标列（默认自动识别 Ragas 五指标）
--top-n 5                  # 阶段 4a 展示条数
--csv-only / --log-only    # 只看一半
```

---

## 目录结构

```
rag-eval-diagnosis/
├── SKILL.md                    # 方法论主体：5 步闭环（诊断 → 漏斗定位 → 分阶段解法 → 指标解读 → 单变量验证）
├── references/
│   └── anti-patterns.md        # 5 类高频反模式的现象 / 根因 / 正确做法对照表
└── scripts/
    └── analyze_eval.py         # 零第三方依赖（仅标准库）的评估+日志一键诊断脚本
```

---

## 前置约定（重要）

诊断脚本的**日志解析依赖约定的日志格式**，需要你的链路把下面这些阶段标记打进日志（格式可自行改造脚本内的正则）：

- `[阶段2a-普通向量召回]`、`[阶段3-RRF多路融合]`、`[阶段4a-精排打分排序后]` —— 后接 `[#n] type=.. score=.. title=.. from=..` 形式的切片行；
- `[阶段4b-分路动态截断]`、`[阶段5-答案生成输入]` —— 后接 `milvus=3, web=2` 形式的来源计数；
- `[2a查询净化]`、`[node_xxx] 节点完成…耗时=1234ms`、`[n/m] 开始执行 RAG 推理`、`问题=...` —— 用于分块与耗时统计。

**如果你的系统还没有阶段级日志，请先补日志再做优化** —— 没有可观测性的调参只是在掷骰子，这是本方法论的第一原则。

多轮评估 CSV 的列名预期为 Ragas 默认五列：`Faithfulness` / `Answer Relevancy` / `Context Precision` / `Context Recall` / `Answer Correctness`，另需 `question` 或 `query` 列用于逐题展示。列名不同时用 `--metrics` 覆盖。

---

## 适用与不适用

**适用**：中大型私有知识库 + 联网搜索混合的问答系统；已有离线评估集（Ragas 等）但指标停滞；需要可归因的优化迭代。

**不适用**：纯 BM25 单路检索的小型系统（问题通常一眼可见）；没有评估集也没有日志、还不想补的；只想换个更强模型碰运气的。

---

## 许可

MIT，见 [LICENSE](./LICENSE)。
