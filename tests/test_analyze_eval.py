#!/usr/bin/env python3
"""Zero-dependency unit tests for skills/rag-eval-diagnosis/scripts/analyze_eval.py."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT_PATH = ROOT / "skills" / "rag-eval-diagnosis" / "scripts" / "analyze_eval.py"
EXAMPLES_DIR = ROOT / "skills" / "rag-eval-diagnosis" / "examples"


def _load_module():
    spec = importlib.util.spec_from_file_location("analyze_eval", SCRIPT_PATH)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


analyze_eval = _load_module()


def _run_main(argv: list[str]) -> tuple[int, str]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = analyze_eval.main(argv)
    return code, buf.getvalue()


class AnalyzeEvalTests(unittest.TestCase):
    def test_examples_end_to_end(self) -> None:
        code, out = _run_main(
            [
                "--eval-dir",
                str(EXAMPLES_DIR / "eval"),
                "--logs-dir",
                str(EXAMPLES_DIR / "logs"),
            ]
        )
        self.assertEqual(code, 0)
        self.assertIn("Delta (Latest vs Prev)", out)
        self.assertIn("[CHECK_F1_VERBOSE]", out)
        self.assertIn("[Query Cleanup]", out)
        self.assertIn("[Stage 5 Generation Input]", out)
        self.assertIn("总 RAG 推理耗时: 38.29s", out)
        self.assertIn("[OK] 未发现私有库归零或 Rerank 耗时异常。", out)

    def test_recall_zero_and_inferred_metrics(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            eval_dir = Path(tmp) / "eval"
            eval_dir.mkdir()
            csv_path = eval_dir / "result_1.csv"
            csv_path.write_text(
                "question,Faithfulness,Context Recall,Answer Correctness\n"
                "Q zero,0.90,0.0,0.20\n",
                encoding="utf-8",
            )
            code, out = _run_main(["--eval-dir", str(eval_dir), "--csv-only"])
            self.assertEqual(code, 0)
            self.assertIn("[RECALL=0]", out)

            custom_csv = eval_dir / "custom.csv"
            custom_csv.write_text("query,ndcg,mrr\nhello,0.85,0.75\n", encoding="utf-8")
            code, out = _run_main(
                [
                    "--eval-dir",
                    str(eval_dir),
                    "--csv-pattern",
                    "custom.csv",
                    "--csv-only",
                ]
            )
            self.assertEqual(code, 0)
            self.assertIn("ndcg", out)
            self.assertIn("0.8500", out)

    def test_alerts_kb_zero_and_slow_rerank(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            trace = Path(tmp) / "eval_test.jsonl"
            record = {
                "query_id": "Q9",
                "question": "Power specs?",
                "stages": {
                    "generation_input": {
                        "total_chunks": 2,
                        "source_counts": {"kb": 0, "web": 2},
                    }
                },
                "latencies_ms": {"node_rerank": 6200},
            }
            trace.write_text(json.dumps(record, ensure_ascii=False) + "\n", encoding="utf-8")

            code, out = _run_main(["--trace-path", str(trace), "--trace-only", "--rerank-warn-ms", "5000"])
            self.assertEqual(code, 0)
            self.assertIn("[ALERT] Q9: Stage 5 送入 LLM 的私有库切片为 0", out)
            self.assertIn("[ALERT] Q9: node_rerank 耗时异常偏高 (6200ms > 5000ms)", out)

    def test_custom_kb_sources(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            trace = Path(tmp) / "eval_custom_kb.jsonl"
            record = {
                "query_id": "Q1",
                "question": "Check custom source",
                "stages": {
                    "generation_input": {
                        "total_chunks": 3,
                        "source_counts": {"qdrant": 2, "web": 1},
                    }
                },
            }
            trace.write_text(json.dumps(record) + "\n", encoding="utf-8")

            code, out = _run_main(
                ["--trace-path", str(trace), "--trace-only", "--kb-sources", "qdrant,kb"]
            )
            self.assertEqual(code, 0)
            self.assertIn("[OK]", out)

    def test_corrupted_jsonl_lines_skipped(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            trace = Path(tmp) / "eval_bad.jsonl"
            trace.write_text(
                "{broken json\n"
                + json.dumps({"query_id": "Q1", "question": "Valid question"})
                + "\n",
                encoding="utf-8",
            )
            code, out = _run_main(["--trace-path", str(trace), "--trace-only"])
            self.assertEqual(code, 0)
            self.assertIn("非法 JSON", out)
            self.assertIn("--- Q1: Valid question ---", out)

    def test_empty_dirs_graceful_exit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            code, out = _run_main(
                [
                    "--eval-dir",
                    str(Path(tmp) / "missing_eval"),
                    "--logs-dir",
                    str(Path(tmp) / "missing_logs"),
                ]
            )
            self.assertEqual(code, 0)
            self.assertIn("[WARN]", out)


if __name__ == "__main__":
    unittest.main()
