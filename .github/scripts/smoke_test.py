#!/usr/bin/env python3
"""对合集内每个 skill 的脚本做冒烟测试。

约定：scripts/ 下的脚本都是可直接运行的 CLI。因此对每个脚本跑两种情况：

  1. `--help` —— 验证参数定义本身不报错（argparse 构造失败会在这里暴露）
  2. 空目录下无参运行 —— 验证「没有输入数据」时是优雅降级（WARN + exit 0），
     而不是抛栈崩掉。CI 环境里没有用户的 eval/logs，这一条最能兜住回归。

本地执行： python .github/scripts/smoke_test.py
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SKIP_DIRS = {".git", ".github", "node_modules", "__pycache__", ".venv"}
TIMEOUT = 120


def force_utf8() -> None:
    """Windows 下管道默认是 cp1252/cp936，print 中文会直接抛 UnicodeEncodeError。"""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
        except (AttributeError, ValueError):
            pass


def find_scripts() -> list[Path]:
    found = []
    for candidate in sorted(ROOT.rglob("*.py")):
        if any(part in SKIP_DIRS for part in candidate.parts):
            continue
        if candidate.parent.name != "scripts":
            continue
        found.append(candidate)
    return found


def run(args: list[str], cwd: Path) -> tuple[int, str]:
    # 子进程也强制 UTF-8：被测脚本里全是中文输出，父子两端编码必须一致，
    # 否则 Windows 上不是父进程崩就是日志变问号。
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    try:
        proc = subprocess.run(
            args,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            timeout=TIMEOUT,
        )
    except subprocess.TimeoutExpired:
        return 124, f"超时（>{TIMEOUT}s）"
    except OSError as exc:  # 例如解释器不可执行
        return 127, str(exc)
    return proc.returncode, (proc.stdout + proc.stderr).strip()


def main() -> int:
    force_utf8()
    scripts = find_scripts()
    if not scripts:
        print("[FAIL] 未在 skills 的 scripts/ 下找到任何 .py")
        return 1

    failures: list[str] = []
    print(f"发现 {len(scripts)} 个脚本\n")

    for script in scripts:
        rel = script.relative_to(ROOT).as_posix()
        print(f"[..] {rel}")

        code, out = run([sys.executable, str(script), "--help"], ROOT)
        if code != 0:
            failures.append(f"{rel} --help 退出码 {code}")
            print(f"     [FAIL] --help 退出码 {code}\n{_indent(out)}")
            continue

        with tempfile.TemporaryDirectory() as tmp:
            code, out = run([sys.executable, str(script)], Path(tmp))
        if code != 0:
            failures.append(f"{rel} 空目录无参运行退出码 {code}")
            print(f"     [FAIL] 空目录退出码 {code}\n{_indent(out)}")
            continue

        print("     [PASS] --help 与空目录无参运行均正常")

    print()
    if failures:
        print(f"[FAIL] {len(failures)} 项冒烟失败")
        for item in failures:
            print(f"   - {item}")
        return 1
    print(f"[PASS] {len(scripts)} 个脚本冒烟通过")
    return 0


def _indent(text: str, prefix: str = "       ") -> str:
    lines = text.splitlines()[-15:]  # 只回显尾部，避免刷屏
    return "\n".join(prefix + line for line in lines)


if __name__ == "__main__":
    sys.exit(main())
