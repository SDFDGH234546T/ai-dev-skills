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

> 下文用 `~/.agent/skills/` 代表**任意 agent 客户端的 user-level skills 根目录**。WorkBuddy 是 `~/.workbuddy/skills/`，Claude Code 是 `~/.claude/skills/`，换成你所用客户端的路径即可。

**方式一：全局安装（推荐，所有项目可用）**

```bash
git clone https://github.com/SDFDGH234546T/ai-dev-skills.git
mkdir -p ~/.agent/skills
cp -r ai-dev-skills/rag-eval-diagnosis ~/.agent/skills/
```

Windows（PowerShell）：

```powershell
git clone https://github.com/SDFDGH234546T/ai-dev-skills.git
Copy-Item -Recurse ai-dev-skills\rag-eval-diagnosis "$env:USERPROFILE\.agent\skills\"
```

**方式二：项目内安装（随仓库走，团队共享）**

```bash
git clone https://github.com/SDFDGH234546T/ai-dev-skills.git
mkdir -p .agent/skills
cp -r ai-dev-skills/rag-eval-diagnosis .agent/skills/
```

**方式三：zip 解压**
把压缩包内的 `rag-eval-diagnosis/` 整个目录放到上述任一位置即可。

安装后在会话里说「RAG 召回率低，帮我诊断一下」即可触发，或直接用 `/rag-eval-diagnosis`。

---

## 快速开始

在**项目根目录**执行（脚本以当前目录为基准找 `eval/` 和 `logs/`）：

```bash
python .agent/skills/rag-eval-diagnosis/scripts/analyze_eval.py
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

### 实际输出示例

下面是在一个真实项目（私有产品手册 + 联网搜索）上的实际运行结果，5 道评估题、7 轮历史评估。产品名与网页标题已脱敏，指标数值与输出结构未改动。

```text
============================================================================================
一、多轮离线评估均值对比
============================================================================================
File                             N |   Faith |   Relev |    Prec |  Recall |    Corr
------------------------------------------------------------------------------------
result_plan2.csv                 5 |  0.9318 |  0.7492 |  0.3778 |  0.4667 |  0.3969
result.csv                       5 |  0.9025 |  0.5891 |  0.2286 |  0.4667 |  0.3986
result_planB.csv                 5 |  0.8216 |  0.7681 |  0.2200 |  0.4667 |  0.3857
result_20261127_110124.csv       5 |  0.8383 |  0.6135 |  0.6000 |  0.4667 |  0.3631
result_20261127_113246.csv       5 |  0.9800 |  0.7825 |  0.7333 |  0.8667 |  0.5548
result_20261127_113725.csv       5 |  1.0000 |  0.8635 |  0.6667 |  0.6667 |  0.4258
result_20261127_135814.csv       5 |  0.9926 |  0.8187 |  0.7977 |  0.9333 |  0.5008
------------------------------------------------------------------------------------
Delta (Latest vs Prev)             | -0.0074 | -0.0448 | +0.1310 | +0.2667 | +0.0751

============================================================================================
二、最新轮逐题明细 (result_20261127_135814.csv)
============================================================================================
Q#   |  Faith |  Relev |   Prec | Recall |   Corr | Notes / Question
--------------------------------------------------------------------
Q1   | 1.0000 | 0.9660 | 0.7679 | 1.0000 | 0.6120 | xx180烫金机：为什么不建议把设备放在加热器、空调、电风扇或水附近？
Q2   | 1.0000 | 0.9203 | 1.0000 | 1.0000 | 0.5418 | xx180烫金机：为什么不要在卡纸或设备内部有纸张散落时继续使用？
Q3   | 0.9630 | 0.7527 | 1.0000 | 1.0000 | 0.4348 | [CHECK_F1_VERBOSE] xx180烫金机：清洁设备内外部时禁止使用哪些清洁方式/材料？推荐用什
Q4   | 1.0000 | 0.7649 | 0.6333 | 0.6667 | 0.5252 | xx180烫金机：设备对使用环境的温湿度有什么要求？
Q5   | 1.0000 | 0.6895 | 0.5873 | 1.0000 | 0.3902 | [CHECK_F1_VERBOSE] xx180烫金机：设备电源规格是什么？

============================================================================================
三、阶段漏斗与告警诊断 (logs\20261127\eval_135809.log)
============================================================================================

--- Q1: xx180烫金机：为什么不建议把设备放在加热器、空调、电风扇或水附近？ ---
  [2a查询净化] 原query=xx180烫金机：为什么不建议把设备放在加热器、空调、电风扇或水附近？ -> 检索query=为什么不建议把设备放在加热器、空调、电风扇或水附近？
  [2a Top3]
    [#1] | type=milvus | score=0.7099 | title=## 设备_1
    [#2] | type=milvus | score=0.6973 | title=## 设备_2
    [#3] | type=milvus | score=0.6789 | title=## 设备
  [3-RRF Top3]
    [#1] | type=milvus | score=0.0164 | title=## 设备_1 | from=embedding#1(0.7099)+hyde#1(0.7198)
    [#2] | type=milvus | score=0.0160 | title=## 设备_2 | from=embedding#2(0.6973)+hyde#3(0.7060)
    [#3] | type=milvus | score=0.0156 | title=## 设备 | from=embedding#3(0.6789)+hyde#5(0.6824)
  [4a Rerank Top5]
    [#1] | type=milvus | score=0.9979 | title=## 设备_1
    [#2] | type=milvus | score=0.9963 | title=## 设备_2
    [#3] | type=web | score=0.9766 | title=产品安全手册
    [#4] | type=milvus | score=0.9520 | title=## 设备
    [#5] | type=web | score=0.9472 | title=产品安全手册
  [阶段4b-分路动态截断] trace_id=eval_**** | 分路截断 | milvus=5/10(未触发断崖(保留5条)) | web=2/4(保留2条(门槛>=0.5))
  [阶段5-答案生成输入] trace_id=eval_**** | item_names=['XX品牌 XX180'] | rewritten_query=... | 送入LLM切片=7条(milvus=5, web=2) | 有效历史=1条
  [耗时] node_item_name_confirm=7041ms, node_search_embedding=348ms, node_web_search_mcp=1882ms, node_search_embedding_hyde=4473ms, node_rrf=13ms, node_rerank=3544ms, node_answer_output=5530ms

--- Q4: xx180烫金机：设备对使用环境的温湿度有什么要求？ ---
  [2a Top3]
    [#1] | type=milvus | score=0.6782 | title=## 设备_1
    [#2] | type=milvus | score=0.6541 | title=## 电源线_1
    [#3] | type=milvus | score=0.6457 | title=## 设备_2
  [3-RRF Top3]
    [#1] | type=milvus | score=0.0161 | title=## 设备_1 | from=embedding#1(0.6782)+hyde#3(0.7002)
    [#2] | type=milvus | score=0.0155 | title=## 设备_2 | from=embedding#3(0.6457)+hyde#6(0.6616)
    [#3] | type=milvus | score=0.0155 | title=## 设备_3 | from=embedding#4(0.6362)+hyde#5(0.6634)
  [4a Rerank Top5]
    [#1] | type=milvus | score=0.9976 | title=## 设备_1
    [#2] | type=web | score=0.9970 | title=xx 品牌官网
    [#3] | type=web | score=0.9963 | title=xx 品牌官网
    [#4] | type=milvus | score=0.8278 | title=## 设备
    [#5] | type=milvus | score=0.7044 | title=## 电源线_1
  [阶段4b-分路动态截断] trace_id=eval_**** | 分路截断 | milvus=4/10(第4条后断崖(0.5661->0.3563, ratio=0.3706)) | web=2/4(保留2条(门槛>=0.5))
  [阶段5-答案生成输入] trace_id=eval_**** | item_names=['XX品牌 XX180'] | rewritten_query=... | 送入LLM切片=6条(milvus=4, web=2) | 有效历史=1条
  [耗时] node_item_name_confirm=1701ms, node_search_embedding=162ms, node_web_search_mcp=785ms, node_search_embedding_hyde=4502ms, node_rrf=13ms, node_rerank=492ms, node_answer_output=3191ms

总 RAG 推理耗时: 73.17s

[诊断告警汇总]
  [OK] 未发现私有库归零或 Rerank 耗时异常。
```

**这段输出里能直接读出三件事**：

1. 第 5 轮（`113246`）到第 6 轮（`113725`）`Context Recall` 从 `0.8667` 掉到 `0.6667`，而 `Faithfulness` 涨到满分 —— 典型的"答案更保守、召回反而变差"，值得下钻而非庆祝。
2. Q3 和 Q5 被标了 `CHECK_F1_VERBOSE`：`Faithfulness ≈ 1.0`、`Recall = 1.0`，但 `Answer Correctness` 只有 `0.43 / 0.39`。不是幻觉，是答案比 `ground_truth` 更详尽被 F1 扣分（见反模式 5）。
3. Q4 的 4b 阶段触发了断崖（`0.5661 -> 0.3563`，`ratio=0.3706`），私库只保留 4 条、网页补 2 条；而 Q1 没触发断崖、私库保留 5 条。同一套参数在两道题上的行为不同 —— 这正是"混池共用一条断崖线"的隐患所在（见反模式 2）。

完整输出还有 Q2、Q3、Q5 的漏斗，此处省略。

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
