# Standard JSONL Trace Protocol (`eval_*.jsonl`)

`scripts/analyze_eval.py` 解析与语言、框架无关的标准 **JSONL（JSON Lines）** 阶段日志。任意 RAG 系统（LangGraph / LlamaIndex / LangChain / Dify / 自研链路）只需每跑完 1 道评估题追加 1 行 JSON，即可直接接入一键漏斗诊断。

---

## 文件命名与隔离建议

- 推荐输出路径：`logs/<YYYYMMDD>/eval_<HHMMSS>.jsonl`
- 每次离线评估写入带时间戳的独立文件，避免覆盖历史基线或触发文件锁冲突。
- `analyze_eval.py` 默认扫描 `--logs-dir` 下最新的 `eval_*.jsonl`（若无则回退到最新 `*.jsonl`），也支持通过 `--trace-path` 显式指定。

---

## 记录格式规范

### 1. 题目诊断记录（每题一行，必需）

所有字段均为可选兜底（缺省阶段自动跳过，不会抛异常），但建议至少补齐 `question`、`stages.rerank`、`stages.generation_input.source_counts` 与 `latencies_ms`：

```json
{
  "query_id": "Q1",
  "question": "Device X180: Why should it not be placed near heaters or water?",
  "rewritten_query": "Why should X180 not be placed near heaters or water?",
  "entities": ["BrandX X180"],
  "query_cleanup": {
    "raw": "Device X180: Why should it not be placed near heaters or water?",
    "cleaned": "Why should it not be placed near heaters or water?"
  },
  "stages": {
    "retrieval": [
      {"rank": 1, "source": "kb", "score": 0.7099, "title": "## Safety_1", "channel": "dense"}
    ],
    "fusion": [
      {"rank": 1, "source": "kb", "score": 0.0164, "title": "## Safety_1", "from": "dense#1(0.7099)+hyde#1(0.7198)"}
    ],
    "rerank": [
      {"rank": 1, "source": "kb", "score": 0.9979, "title": "## Safety_1"},
      {"rank": 2, "source": "web", "score": 0.9766, "title": "Product Safety Guide"}
    ],
    "cutoff": {
      "summary": "kb=4/10 (cliff at #4: 0.5661->0.3563, ratio=0.3706) | web=2/4 (threshold>=0.5)",
      "kept_by_source": {"kb": 4, "web": 2},
      "dropped_count": 8
    },
    "generation_input": {
      "total_chunks": 6,
      "source_counts": {"kb": 4, "web": 2},
      "history_turns": 1
    }
  },
  "latencies_ms": {
    "entity_confirm": 1701,
    "dense_retrieval": 162,
    "web_search": 785,
    "hyde_retrieval": 4502,
    "rrf": 13,
    "rerank": 492,
    "generation": 3191
  }
}
```

### 字段说明

| 字段 | 说明 | 告警联动 |
|---|---|---|
| `query_id` | 题目编号（缺省按行序生成 `Q1`, `Q2`...） | 用于告警定位 |
| `question` / `query` | 原始问题文本 | 展示标题 |
| `entities` | 阶段 1 识别出的实体列表 | 展示在 Stage 5 摘要 |
| `query_cleanup` | 阶段 2 单主体局部净化前后对比（`raw` / `cleaned`） | 可选展示 |
| `stages.retrieval` | 阶段 2 粗排 Top-N（每项含 `rank`, `source`, `score`, `title`, `channel`/`from`） | 展示 Top 3 |
| `stages.fusion` | 阶段 3 RRF/多路融合 Top-N | 展示 Top 3 |
| `stages.rerank` | 阶段 4a 精排打分排序列表（截断前全量） | 展示 Top `--top-n`（默认 5） |
| `stages.cutoff` | 阶段 4b 断崖/配额截断摘要（`summary` 或 `kept_by_source` + `dropped_count`） | 展示截断原因 |
| `stages.generation_input` | 阶段 5 送入 LLM 的切片统计（`total_chunks`, `source_counts`, `history_turns`） | 当 `source_counts` 中私有库（默认 `kb`/`milvus`/`local`/`private`，可用 `--kb-sources` 自定义）总数为 `0` 时触发 `[ALERT]` |
| `latencies_ms` | 各阶段耗时（毫秒） | 键名包含 `rerank` 且耗时超过 `--rerank-warn-ms`（默认 `5000`）时触发 `[ALERT]` |

### 2. 整轮汇总记录（文件末尾可选）

```json
{"record_type": "run_summary", "total_duration_ms": 73170}
```

---

## 零依赖 Python 打点模板

直接复制到项目的离线评估脚本中即可接入：

```python
import json
from datetime import datetime
from pathlib import Path
from typing import Any


class EvalTraceWriter:
    def __init__(self, logs_dir: str | Path = "logs") -> None:
        now = datetime.now()
        out_dir = Path(logs_dir) / now.strftime("%Y%m%d")
        out_dir.mkdir(parents=True, exist_ok=True)
        self.path = out_dir / f"eval_{now.strftime('%H%M%S')}.jsonl"

    def write_query(self, record: dict[str, Any]) -> None:
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")

    def write_summary(self, total_duration_ms: float) -> None:
        self.write_query({"record_type": "run_summary", "total_duration_ms": round(total_duration_ms, 2)})
```
