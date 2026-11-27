#!/usr/bin/env python3
"""
RAG 离线评估一键诊断脚本（零第三方依赖，仅使用 Python 标准库）。

核心能力：
1. 自动扫描并对比多轮离线评估 CSV（默认匹配 eval/result*.csv），输出各轮均值与最新轮 Delta；
2. 展开最新一轮逐题明细，自动标注 RECALL=0 与疑似 Ragas F1 详尽回答惩罚（CHECK_F1_VERBOSE）；
3. 解析标准 JSONL 阶段日志（默认匹配 logs/**/eval_*.jsonl），输出每题检索/融合/精排/截断/生成输入漏斗、
   节点耗时与风险告警（私有库归零、Rerank 耗时异常）。
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from pathlib import Path
from typing import Any

DEFAULT_METRICS = [
    "Faithfulness",
    "Answer Relevancy",
    "Context Precision",
    "Context Recall",
    "Answer Correctness",
]

DEFAULT_KB_SOURCES = ("kb", "milvus", "local", "private")


def force_utf8() -> None:
    """Windows 下管道默认可能是 cp1252/cp936，统一强制 UTF-8 避免中文输出报错。"""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
        except (AttributeError, ValueError):
            pass


def _safe_float(val: Any) -> float | None:
    if val is None:
        return None
    if isinstance(val, (int, float)):
        return None if math.isnan(float(val)) else float(val)
    text = str(val).strip()
    if not text or text.lower() == "nan":
        return None
    try:
        num = float(text)
        return None if math.isnan(num) else num
    except ValueError:
        return None


def _discover_csv_files(eval_dir: Path, pattern: str = "result*.csv") -> list[Path]:
    if not eval_dir.exists():
        return []
    files = [p for p in eval_dir.glob(pattern) if p.is_file()]
    return sorted(files, key=lambda p: (p.stat().st_mtime, p.name))


def _load_csv_rows(csv_path: Path) -> list[dict[str, str]]:
    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def _resolve_metrics(rows: list[dict[str, str]], requested: list[str] | None) -> list[str]:
    if requested:
        return requested
    if not rows:
        return DEFAULT_METRICS
    cols = list(rows[0].keys())
    matched = [m for m in DEFAULT_METRICS if m in cols]
    if matched:
        return matched
    inferred: list[str] = []
    ignored = {"question", "query", "answer", "response", "contexts", "ground_truth", "reference", "id", "query_id"}
    for col in cols:
        if col.lower() in ignored:
            continue
        if any(_safe_float(r.get(col)) is not None for r in rows):
            inferred.append(col)
    return inferred or DEFAULT_METRICS


def _compute_means(rows: list[dict[str, str]], metrics: list[str]) -> dict[str, float | None]:
    means: dict[str, float | None] = {}
    for m in metrics:
        vals = [v for r in rows if (v := _safe_float(r.get(m))) is not None]
        means[m] = (sum(vals) / len(vals)) if vals else None
    return means


def _fmt_score(val: float | None) -> str:
    return f"{val:.4f}" if val is not None else "   NaN"


def _fmt_delta(curr: float | None, prev: float | None) -> str:
    if curr is None or prev is None:
        return "     -"
    diff = curr - prev
    sign = "+" if diff >= 0 else ""
    return f"{sign}{diff:.4f}"


def _short_col(name: str) -> str:
    aliases = {
        "Faithfulness": "Faith",
        "Answer Relevancy": "Relev",
        "Context Precision": "Prec",
        "Context Recall": "Recall",
        "Answer Correctness": "Corr",
    }
    return aliases.get(name, name[:7])


def report_csv_comparison(
    eval_dir: Path,
    latest_csv: Path | None = None,
    pattern: str = "result*.csv",
    requested_metrics: list[str] | None = None,
) -> None:
    files = _discover_csv_files(eval_dir, pattern=pattern)
    if latest_csv and latest_csv.exists() and latest_csv not in files:
        files.append(latest_csv)

    if not files:
        print(f"[WARN] 未在 {eval_dir} 找到匹配 {pattern} 的评估文件。")
        return

    sample_rows = _load_csv_rows(files[-1])
    metrics = _resolve_metrics(sample_rows, requested_metrics)

    print("=" * 92)
    print("一、多轮离线评估均值对比")
    print("=" * 92)
    metric_headers = " | ".join(f"{_short_col(m):>7}" for m in metrics)
    header = f"{'File':<30} {'N':>3} | {metric_headers}"
    print(header)
    print("-" * len(header))

    all_means: list[tuple[Path, list[dict[str, str]], dict[str, float | None]]] = []
    for p in files:
        rows = _load_csv_rows(p)
        means = _compute_means(rows, metrics)
        all_means.append((p, rows, means))
        score_cols = " | ".join(f"{_fmt_score(means[m]):>7}" for m in metrics)
        print(f"{p.name:<30} {len(rows):>3} | {score_cols}")

    if len(all_means) >= 2:
        prev_means = all_means[-2][2]
        curr_means = all_means[-1][2]
        print("-" * len(header))
        delta_cols = " | ".join(f"{_fmt_delta(curr_means[m], prev_means[m]):>7}" for m in metrics)
        print(f"{'Delta (Latest vs Prev)':<34} | {delta_cols}")

    target_path, target_rows, _ = all_means[-1]
    if latest_csv and latest_csv.exists():
        for item in all_means:
            if item[0].resolve() == latest_csv.resolve():
                target_path, target_rows, _ = item
                break

    print()
    print("=" * 92)
    print(f"二、最新轮逐题明细 ({target_path.name})")
    print("=" * 92)
    q_metric_headers = " | ".join(f"{_short_col(m):>6}" for m in metrics)
    q_header = f"{'Q#':<4} | {q_metric_headers} | Notes / Question"
    print(q_header)
    print("-" * len(q_header))
    for idx, row in enumerate(target_rows, 1):
        scores = {m: _safe_float(row.get(m)) for m in metrics}
        notes: list[str] = []
        rc_s = scores.get("Context Recall")
        f_s = scores.get("Faithfulness")
        c_s = scores.get("Answer Correctness")
        if rc_s is not None and rc_s == 0.0:
            notes.append("RECALL=0")
        if f_s is not None and rc_s is not None and c_s is not None:
            if f_s >= 0.95 and rc_s >= 0.95 and c_s < 0.50:
                notes.append("CHECK_F1_VERBOSE")
        tag = f"[{','.join(notes)}] " if notes else ""
        q_text = (row.get("question") or row.get("query") or "").replace("\n", " ").strip()[:36]
        score_str = " | ".join(f"{_fmt_score(scores[m]):>6}" for m in metrics)
        print(f"Q{idx:<3} | {score_str} | {tag}{q_text}")


def _discover_latest_trace(logs_dir: Path) -> Path | None:
    if not logs_dir.exists():
        return None
    candidates = [p for p in logs_dir.rglob("eval_*.jsonl") if p.is_file()]
    if not candidates:
        candidates = [p for p in logs_dir.rglob("*.jsonl") if p.is_file()]
    if not candidates:
        return None
    return sorted(candidates, key=lambda p: (p.stat().st_mtime, str(p)))[-1]


def _load_jsonl_records(trace_path: Path) -> tuple[list[dict[str, Any]], dict[str, Any] | None, int]:
    queries: list[dict[str, Any]] = []
    summary: dict[str, Any] | None = None
    bad_lines = 0

    with trace_path.open("r", encoding="utf-8-sig", errors="replace") as f:
        for raw in f:
            line = raw.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                bad_lines += 1
                continue
            if not isinstance(obj, dict):
                bad_lines += 1
                continue
            if obj.get("record_type") == "run_summary":
                summary = obj
            else:
                queries.append(obj)

    return queries, summary, bad_lines


def _format_chunk(chunk: dict[str, Any], default_rank: int) -> str:
    rank = chunk.get("rank", default_rank)
    source = chunk.get("source") or chunk.get("type") or "-"
    score = _safe_float(chunk.get("score"))
    score_str = f"{score:.4f}" if score is not None else "-"
    title = str(chunk.get("title") or chunk.get("chunk_id") or "-").replace("\n", " ").strip()[:45]
    origin = chunk.get("from") or chunk.get("channel") or ""

    parts = [
        f"[#{rank}]",
        f"source={source}",
        f"score={score_str}",
        f"title={title}",
    ]
    if origin:
        parts.append(f"from={str(origin).strip()}")
    return " | ".join(parts)


def _format_source_counts(counts: dict[str, Any]) -> str:
    return ", ".join(f"{k}={v}" for k, v in counts.items())


def report_trace_funnel(
    trace_path: Path,
    top_n: int = 5,
    kb_sources: tuple[str, ...] = DEFAULT_KB_SOURCES,
    rerank_warn_ms: int = 5000,
) -> list[str]:
    if not trace_path.exists():
        print(f"[WARN] Trace 文件不存在：{trace_path}")
        return []

    queries, summary, bad_lines = _load_jsonl_records(trace_path)
    if bad_lines:
        print(f"[WARN] Trace 文件包含 {bad_lines} 行非法 JSON，已跳过：{trace_path}")
    if not queries:
        print(f"[WARN] 未在 Trace 文件中找到有效的评估题目记录：{trace_path}")
        return []

    print()
    print("=" * 92)
    print(f"三、阶段漏斗与告警诊断 ({trace_path})")
    print("=" * 92)

    kb_set = {s.lower() for s in kb_sources}
    alerts: list[str] = []

    for idx, rec in enumerate(queries, 1):
        qid = str(rec.get("query_id") or f"Q{idx}")
        q_text = str(rec.get("question") or rec.get("query") or "-").replace("\n", " ").strip()
        print(f"\n--- {qid}: {q_text} ---")

        cleanup = rec.get("query_cleanup")
        if isinstance(cleanup, dict) and (cleanup.get("raw") or cleanup.get("cleaned")):
            print(f"  [Query Cleanup] raw={cleanup.get('raw', '-')} -> cleaned={cleanup.get('cleaned', '-')}")

        stages = rec.get("stages") if isinstance(rec.get("stages"), dict) else {}

        retrieval = stages.get("retrieval")
        if isinstance(retrieval, list) and retrieval:
            print("  [Stage 2 Retrieval Top3]")
            for r_idx, chunk in enumerate(retrieval[:3], 1):
                if isinstance(chunk, dict):
                    print(f"    {_format_chunk(chunk, r_idx)}")

        fusion = stages.get("fusion")
        if isinstance(fusion, list) and fusion:
            print("  [Stage 3 RRF/Fusion Top3]")
            for r_idx, chunk in enumerate(fusion[:3], 1):
                if isinstance(chunk, dict):
                    print(f"    {_format_chunk(chunk, r_idx)}")

        rerank = stages.get("rerank")
        if isinstance(rerank, list) and rerank:
            print(f"  [Stage 4a Rerank Top{top_n}]")
            for r_idx, chunk in enumerate(rerank[:top_n], 1):
                if isinstance(chunk, dict):
                    print(f"    {_format_chunk(chunk, r_idx)}")

        cutoff = stages.get("cutoff")
        if isinstance(cutoff, dict):
            cutoff_summary = cutoff.get("summary")
            if cutoff_summary:
                print(f"  [Stage 4b Cutoff] {cutoff_summary}")
            elif isinstance(cutoff.get("kept_by_source"), dict):
                dropped = cutoff.get("dropped_count")
                suffix = f" | dropped={dropped}" if dropped is not None else ""
                print(f"  [Stage 4b Cutoff] kept=({_format_source_counts(cutoff['kept_by_source'])}){suffix}")

        gen_in = stages.get("generation_input")
        if isinstance(gen_in, dict):
            src_counts = gen_in.get("source_counts") if isinstance(gen_in.get("source_counts"), dict) else {}
            total_chunks = gen_in.get("total_chunks")
            if total_chunks is None and src_counts:
                total_chunks = sum(int(v) for v in src_counts.values() if isinstance(v, (int, float)))
            entities = rec.get("entities")
            parts: list[str] = []
            if entities:
                parts.append(f"entities={entities}")
            if total_chunks is not None:
                src_str = f" ({_format_source_counts(src_counts)})" if src_counts else ""
                parts.append(f"chunks={total_chunks}{src_str}")
            if gen_in.get("history_turns") is not None:
                parts.append(f"history_turns={gen_in['history_turns']}")
            if parts:
                print(f"  [Stage 5 Generation Input] {' | '.join(parts)}")

            if src_counts:
                kb_total = sum(
                    int(v)
                    for k, v in src_counts.items()
                    if str(k).lower() in kb_set and isinstance(v, (int, float))
                )
                if kb_total == 0:
                    alerts.append(f"{qid}: Stage 5 送入 LLM 的私有库切片为 0（警惕网页挤占或假繁荣）")

        latencies = rec.get("latencies_ms")
        if isinstance(latencies, dict) and latencies:
            dur_str = ", ".join(f"{k}={v}ms" for k, v in latencies.items())
            print(f"  [Latency] {dur_str}")
            for node_name, ms in latencies.items():
                ms_val = _safe_float(ms)
                if ms_val is not None and "rerank" in str(node_name).lower() and ms_val > rerank_warn_ms:
                    alerts.append(f"{qid}: {node_name} 耗时异常偏高 ({int(ms_val)}ms > {rerank_warn_ms}ms)")

    if isinstance(summary, dict) and _safe_float(summary.get("total_duration_ms")) is not None:
        total_ms = float(summary["total_duration_ms"])
        print(f"\n总 RAG 推理耗时: {total_ms / 1000:.2f}s")

    print("\n[诊断告警汇总]")
    if alerts:
        for a in alerts:
            print(f"  [ALERT] {a}")
    else:
        print("  [OK] 未发现私有库归零或 Rerank 耗时异常。")

    return alerts


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="RAG 离线评估结果与标准 JSONL 阶段日志一键诊断工具")
    parser.add_argument("--eval-dir", type=Path, default=Path("eval"), help="评估 CSV 目录（默认 eval）")
    parser.add_argument("--csv-pattern", type=str, default="result*.csv", help="CSV 文件匹配模式（默认 result*.csv）")
    parser.add_argument("--latest-csv", type=Path, default=None, help="指定展开逐题明细的 CSV 文件")
    parser.add_argument("--metrics", type=str, default=None, help="自定义评估列名，逗号分隔（默认自动识别 Ragas 指标）")
    parser.add_argument("--logs-dir", type=Path, default=Path("logs"), help="JSONL Trace 日志根目录（默认 logs）")
    parser.add_argument(
        "--trace-path",
        "--log-path",
        dest="trace_path",
        type=Path,
        default=None,
        help="指定要解析的 JSONL Trace 文件路径",
    )
    parser.add_argument("--top-n", type=int, default=5, help="Stage 4a Rerank 展示前 N 条（默认 5）")
    parser.add_argument(
        "--kb-sources",
        type=str,
        default=",".join(DEFAULT_KB_SOURCES),
        help="视为私有知识库的 source 名称列表，逗号分隔（默认 kb,milvus,local,private）",
    )
    parser.add_argument("--rerank-warn-ms", type=int, default=5000, help="Rerank 耗时告警阈值毫秒数（默认 5000）")
    parser.add_argument("--csv-only", action="store_true", help="仅输出 CSV 多轮对比")
    parser.add_argument(
        "--trace-only",
        "--log-only",
        dest="trace_only",
        action="store_true",
        help="仅输出 JSONL 阶段漏斗",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    force_utf8()
    parser = build_parser()
    args = parser.parse_args(argv)

    requested_metrics = [m.strip() for m in args.metrics.split(",") if m.strip()] if args.metrics else None
    kb_sources = tuple(s.strip() for s in args.kb_sources.split(",") if s.strip()) or DEFAULT_KB_SOURCES

    if not args.trace_only:
        report_csv_comparison(
            args.eval_dir,
            latest_csv=args.latest_csv,
            pattern=args.csv_pattern,
            requested_metrics=requested_metrics,
        )

    if not args.csv_only:
        trace_path = args.trace_path or _discover_latest_trace(args.logs_dir)
        if trace_path:
            report_trace_funnel(
                trace_path,
                top_n=args.top_n,
                kb_sources=kb_sources,
                rerank_warn_ms=args.rerank_warn_ms,
            )
        else:
            print(f"[WARN] 未在 {args.logs_dir} 找到可用 JSONL Trace 文件（eval_*.jsonl / *.jsonl）。")

    return 0


if __name__ == "__main__":
    sys.exit(main())
