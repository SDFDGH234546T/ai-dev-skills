#!/usr/bin/env python3
"""校验合集内每个 skill 的结构、frontmatter 与相对链接。

零第三方依赖（不 import yaml），可本地执行： python .github/scripts/validate_skills.py

校验项：
  1. SKILL.md 存在且以 --- 包裹的 YAML frontmatter 开头
  2. frontmatter 含非空 name / description
  3. name 与所在目录名一致，且符合 kebab-case
  4. name 不以 -en 结尾（部分客户端保留后缀）
  5. description 有实质内容（>= 20 字符）且不过长（<= 1024 字符）
  6. frontmatter 之后有正文，且正文不是空壳
  7. SKILL.md 中的相对链接（文件/目录）实际存在
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
NAME_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
LINK_RE = re.compile(r"\]\((?!https?://|mailto:|#)([^)\s]+)\)")
SKIP_DIRS = {".git", ".github", "node_modules", "__pycache__", ".venv"}

DESC_MIN = 20
DESC_MAX = 1024
BODY_MIN = 100
# 不带意义的前缀，写在这里方便统一调整
NAME_FORBIDDEN_SUFFIX = "-en"


def parse_frontmatter(text: str) -> tuple[dict[str, str] | None, str]:
    """返回 (frontmatter 字典, 正文)。解析失败时 frontmatter 为 None。

    只支持本仓库实际用到的子集：简单 key: value、块标量（>/| 及其变体）、
    折叠后按空格拼接。刻意不引入 PyYAML，避免 CI 装依赖。
    """
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None, text

    end = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            end = idx
            break
    if end is None:
        return None, text

    data: dict[str, str] = {}
    key: str | None = None
    buf: list[str] = []

    def flush() -> None:
        if key is not None:
            data[key] = " ".join(buf).strip()

    for raw in lines[1:end]:
        if not raw.strip():
            continue
        match = re.match(r"^([A-Za-z0-9_-]+):\s*(.*)$", raw)
        if match and not raw[:1].isspace():
            flush()
            key = match.group(1)
            value = match.group(2).strip()
            buf = [] if value in {">", ">-", ">+", "|", "|-", "|+"} else [value]
        elif key is not None:
            buf.append(raw.strip())
    flush()

    return data, "\n".join(lines[end + 1:])


def check_skill(skill_dir: Path) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    rel = skill_dir.relative_to(ROOT).as_posix()

    skill_md = skill_dir / "SKILL.md"
    if not skill_md.is_file():
        return [f"{rel}: 缺少 SKILL.md"], warnings

    text = skill_md.read_text(encoding="utf-8")
    meta, body = parse_frontmatter(text)
    if meta is None:
        return [f"{rel}/SKILL.md: 缺少以 --- 包裹的 YAML frontmatter"], warnings

    name = meta.get("name", "")
    desc = meta.get("description", "")

    if not name:
        errors.append(f"{rel}: frontmatter 缺少 name")
    else:
        if name != skill_dir.name:
            errors.append(f"{rel}: name '{name}' 与目录名 '{skill_dir.name}' 不一致")
        if not NAME_RE.match(name):
            errors.append(f"{rel}: name '{name}' 不符合 kebab-case（小写字母/数字/连字符）")
        if name.endswith(NAME_FORBIDDEN_SUFFIX):
            errors.append(f"{rel}: name 不应以 '{NAME_FORBIDDEN_SUFFIX}' 结尾")

    if not desc:
        errors.append(f"{rel}: frontmatter 缺少 description")
    else:
        if len(desc) < DESC_MIN:
            errors.append(f"{rel}: description 过短（{len(desc)} < {DESC_MIN} 字符），无法帮助模型判断触发时机")
        if len(desc) > DESC_MAX:
            errors.append(f"{rel}: description 过长（{len(desc)} > {DESC_MAX} 字符）")

    # 正文必须把「能做什么」说清楚，不能只有一个标题
    if len(body.strip()) < BODY_MIN:
        errors.append(f"{rel}/SKILL.md: frontmatter 之后的正文过短（{len(body.strip())} 字符）")

    # 相对链接必须真实存在：references/ 和 scripts/ 是最容易写错的地方
    for target in LINK_RE.findall(text):
        clean = target.split("#", 1)[0]
        if not clean:
            continue
        if not (skill_dir / clean).exists():
            errors.append(f"{rel}/SKILL.md: 相对链接指向的文件不存在 -> {clean}")

    # 目录规约：有 references/ 或 scripts/ 时不应为空
    for sub in ("references", "scripts"):
        sub_dir = skill_dir / sub
        if sub_dir.is_dir() and not any(sub_dir.iterdir()):
            warnings.append(f"{rel}/{sub}/ 是空目录")

    if not (skill_dir / "README.md").is_file():
        warnings.append(f"{rel}: 建议补一个面向人类的 README.md")

    return errors, warnings


def find_skills() -> list[Path]:
    found = []
    for candidate in sorted(ROOT.rglob("SKILL.md")):
        if any(part in SKIP_DIRS for part in candidate.parts):
            continue
        found.append(candidate.parent)
    return found


def force_utf8() -> None:
    """Windows 下管道默认是 cp1252/cp936，print 中文会直接抛 UnicodeEncodeError。"""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
        except (AttributeError, ValueError):
            pass


def main() -> int:
    force_utf8()
    skills = find_skills()
    if not skills:
        print("[FAIL] 未找到任何 SKILL.md，仓库结构可能被破坏")
        return 1

    all_errors: list[str] = []
    all_warnings: list[str] = []

    print(f"发现 {len(skills)} 个 skill\n")
    for skill_dir in skills:
        errors, warnings = check_skill(skill_dir)
        status = "FAIL" if errors else "PASS"
        print(f"[{status}] {skill_dir.relative_to(ROOT).as_posix()}")
        for err in errors:
            print(f"   - {err}")
        all_errors.extend(errors)
        all_warnings.extend(warnings)

    if all_warnings:
        print("\n警告（不阻断构建）：")
        for warn in all_warnings:
            print(f"   ! {warn}")

    print()
    if all_errors:
        print(f"[FAIL] {len(all_errors)} 个错误")
        return 1
    print(f"[PASS] {len(skills)} 个 skill 全部通过校验")
    return 0


if __name__ == "__main__":
    sys.exit(main())
