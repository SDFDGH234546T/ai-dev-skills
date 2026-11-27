#!/usr/bin/env python3
"""
RAG 离线评估一键诊断脚本（零第三方依赖，仅使用 Python 标准库）。

核心能力：
1. 自动扫描并对比多轮离线评估 CSV（默认匹配 eval/result*.csv），输出各轮均值与最新轮 Delta；
2. 展开最新一轮逐题明细，自动标注 RECALL=0 与疑似 Ragas F1 详尽回答惩罚（CHECK_F1_VERBOSE）；
3. 自动解析最新阶段日志文件，输出每题 2a/3-RRF/4a/4b/5 漏斗摘要、节点耗时与风险告警（如本地库归零）。
"""

from __future__ import annotations

import argparse
import csv
import math
import re
import sys
from pathlib import Path

DEFAULT_METRICS = [
    "Faithfulness",
    "Answer Relevancy",
    "Context Precision",
    "Context Recall",
    "Answer Correctness",
]


def _safe_float(val: str | None) -> float | None:
    if val is None:
        return None
    text = val.strip()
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
    # 通用兜底：自动识别包含数值的评估指标列
    inferred: list[str] = []
    for col in cols:
        if col.lower() in {"question", "query", "answer", "response", "contexts", "ground_truth", "reference"}:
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


def _discover_latest_log(logs_dir: Path) -> Path | None:
    if not logs_dir.exists():
        return None
    candidates = [p for p in logs_dir.rglob("eval_*.log") if p.is_file()]
    if not candidates:
        candidates = [p for p in logs_dir.rglob("*.log") if p.is_file()]
    if not candidates:
        return None
    return sorted(candidates, key=lambda p: (p.stat().st_mtime, str(p)))[-1]


def _compact_chunk_line(line: str) -> str:
    """将日志中的长切片行压缩为高信息密度摘要，确保 title/from 不被截断。"""
    rank = re.search(r"\[#\d+\]", line)
    ctype = re.search(r"type=(\w+)", line)
    score = re.search(r"score=([^\s|]+)", line)
    src = re.search(r"from=([^|]+)", line)
    title = re.search(r"title=([^|\r\n]+)", line)
    parts = [
        rank.group(0) if rank else "[#?]",
        f"type={ctype.group(1)}" if ctype else "",
        f"score={score.group(1)}" if score else "",
        f"title={title.group(1).strip()[:45]}" if title else "",
        f"from={src.group(1).strip()}" if src else "",
    ]
    return " | ".join(p for p in parts if p)


def _extract_ranked_lines(block: str, stage_prefix: str, limit: int) -> list[str]:
    pattern = re.compile(
        rf"\[{re.escape(stage_prefix)}.*?\n((?:  \[#\d+\].*\n(?:      内容:.*\n)?)+)"
    )
    m = pattern.search(block)
    if not m:
        return []
    lines = [_compact_chunk_line(ln.strip()) for ln in m.group(1).splitlines() if ln.strip().startswith("[#")]
    return lines[:limit]


def report_log_funnel(log_path: Path, top_n: int = 5) -> None:
    if not log_path.exists():
        print(f"[WARN] 日志文件不存在：{log_path}")
        return

    text = log_path.read_text(encoding="utf-8", errors="replace")
    blocks = re.split(r"(?=\[\d+/\d+\] 开始执行 RAG 推理)", text)[1:]
    if not blocks:
        print(f"[WARN] 未在日志中匹配到标准评估题目块：{log_path}")
        return

    print()
    print("=" * 92)
    print(f"三、阶段漏斗与告警诊断 ({log_path})")
    print("=" * 92)

    alerts: list[str] = []
    for idx, block in enumerate(blocks, 1):
        q_m = re.search(r"问题=([^\r\n]+)", block)
        q_text = q_m.group(1).strip() if q_m else "-"
        print(f"\n--- Q{idx}: {q_text} ---")

        m_clean = re.search(r"\[2a查询净化\][^\r\n]+", block)
        if m_clean:
            print(f"  {m_clean.group(0)}")

        s2a = _extract_ranked_lines(block, "阶段2a-普通向量召回", 3)
        if s2a:
            print("  [2a Top3]")
            for ln in s2a:
                print(f"    {ln}")

        s3 = _extract_ranked_lines(block, "阶段3-RRF多路融合", 3)
        if s3:
            print("  [3-RRF Top3]")
            for ln in s3:
                print(f"    {ln}")

        s4a = _extract_ranked_lines(block, "阶段4a-精排打分排序后", top_n)
        if s4a:
            print(f"  [4a Rerank Top{top_n}]")
            for ln in s4a:
                print(f"    {ln}")

        m_4b = re.search(r"\[阶段4b-(?:分路动态截断|动态断崖截断)\][^\r\n]+", block)
        if m_4b:
            print(f"  {m_4b.group(0)}")

        m_s5 = re.search(r"\[阶段5-答案生成输入\][^\r\n]+", block)
        if m_s5:
            s5_line = m_s5.group(0)
            print(f"  {s5_line}")
            m_src = re.search(r"(?:milvus|kb|local)=(\d+),\s*web=(\d+)", s5_line)
            if m_src and int(m_src.group(1)) == 0:
                alerts.append(f"Q{idx}: Stage 5 送入 LLM 的私有库切片为 0（警惕网页挤占或假繁荣）")

        durs = re.findall(r"\[(node_\w+)\] 节点完成.*?耗时=(\d+)ms", block)
        if durs:
            dur_str = ", ".join(f"{n}={ms}ms" for n, ms in durs)
            print(f"  [耗时] {dur_str}")
            for n, ms in durs:
                if n == "node_rerank" and int(ms) > 5000:
                    alerts.append(f"Q{idx}: node_rerank 耗时异常偏高 ({ms}ms)")

    total_m = re.search(r"\[step_2_run_rag_queries\] 步骤完成，耗时=(\d+)ms", text)
    if total_m:
        print(f"\n总 RAG 推理耗时: {int(total_m.group(1)) / 1000:.2f}s")

    print("\n[诊断告警汇总]")
    if alerts:
        for a in alerts:
            print(f"  [ALERT] {a}")
    else:
        print("  [OK] 未发现私有库归零或 Rerank 耗时异常。")


def main() -> int:
    parser = argparse.ArgumentParser(description="RAG 离线评估结果与阶段日志一键诊断工具")
    parser.add_argument("--eval-dir", type=Path, default=Path("eval"), help="评估 CSV 目录（默认 eval）")
    parser.add_argument("--csv-pattern", type=str, default="result*.csv", help="CSV 文件匹配模式（默认 result*.csv）")
    parser.add_argument("--latest-csv", type=Path, default=None, help="指定展开逐题明细的 CSV 文件")
    parser.add_argument("--metrics", type=str, default=None, help="自定义评估列名，逗号分隔（默认自动识别 Ragas 指标）")
    parser.add_argument("--logs-dir", type=Path, default=Path("logs"), help="日志根目录（默认 logs）")
    parser.add_argument("--log-path", type=Path, default=None, help="指定要解析的评估日志路径")
    parser.add_argument("--top-n", type=int, default=5, help="阶段 4a 展示前 N 条（默认 5）")
    parser.add_argument("--csv-only", action="store_true", help="仅输出 CSV 多轮对比")
    parser.add_argument("--log-only", action="store_true", help="仅输出日志阶段漏斗")
    args = parser.parse_args()

    requested_metrics = [m.strip() for m in args.metrics.split(",") if m.strip()] if args.metrics else None

    if not args.log_only:
        report_csv_comparison(
            args.eval_dir,
            latest_csv=args.latest_csv,
            pattern=args.csv_pattern,
            requested_metrics=requested_metrics,
        )

    if not args.csv_only:
        log_path = args.log_path or _discover_latest_log(args.logs_dir)
        if log_path:
            report_log_funnel(log_path, top_n=args.top_n)
        else:
            print(f"[WARN] 未在 {args.logs_dir} 找到可用日志文件。")

    return 0


if __name__ == "__main__":
    sys.exit(main())
