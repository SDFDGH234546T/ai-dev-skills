#!/usr/bin/env python3
"""校验合集内每个 skill 的结构、frontmatter、相对链接与清单一致性。

零第三方依赖（仅使用 Python 标准库），可本地执行：
  python .github/scripts/validate_skills.py

校验项：
  1. 每个 SKILL.md 位于 skills/<skill-name>/SKILL.md
  2. SKILL.md 以 --- 包裹的 YAML frontmatter 开头，含非空 name / description
  3. name 与所在目录名一致、符合 kebab-case、不以 -en 结尾
  4. description 有实质内容（20~1024 字符），正文非空壳（>= 100 字符）
  5. SKILL.md 中的相对链接（文件/目录）实际存在
  6. 仓库级插件清单（plugin.json / .claude-plugin/marketplace.json）与 skills/ 同步
  7. 根目录 README.md 索引包含所有已存在的 skill
  8. 警告提示：空子目录、缺少 skill 级 README.md、SKILL.md 硬编码客户端路径
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SKILLS_ROOT = ROOT / "skills"
NAME_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
LINK_RE = re.compile(r"\]\((?!https?://|mailto:|#)([^)\s]+)\)")
HARDCODED_CLIENT_PATH_RE = re.compile(r"(?:~/|\.)(?:agent|claude|workbuddy)/skills/")
SKIP_DIRS = {".git", ".github", "node_modules", "__pycache__", ".venv", "tests"}

DESC_MIN = 20
DESC_MAX = 1024
BODY_MIN = 100
NAME_FORBIDDEN_SUFFIX = "-en"


def parse_frontmatter(text: str) -> tuple[dict[str, str] | None, str]:
    """返回 (frontmatter 字典, 正文)。解析失败时 frontmatter 为 None。"""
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

    return data, "\n".join(lines[end + 1 :])


def check_skill(skill_dir: Path) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    rel = skill_dir.relative_to(ROOT).as_posix()

    if skill_dir.parent != SKILLS_ROOT:
        errors.append(f"{rel}: Skill 必须位于 skills/<skill-name>/ 目录下")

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

    if len(body.strip()) < BODY_MIN:
        errors.append(f"{rel}/SKILL.md: frontmatter 之后的正文过短（{len(body.strip())} 字符）")

    for target in LINK_RE.findall(text):
        clean = target.split("#", 1)[0]
        if not clean:
            continue
        if not (skill_dir / clean).exists():
            errors.append(f"{rel}/SKILL.md: 相对链接指向的文件不存在 -> {clean}")

    if HARDCODED_CLIENT_PATH_RE.search(body):
        warnings.append(f"{rel}/SKILL.md: 正文含硬编码客户端路径（如 ~/.agent/skills/），建议改为相对本 Skill 目录说明")

    for sub in ("references", "scripts"):
        sub_dir = skill_dir / sub
        if sub_dir.is_dir() and not any(sub_dir.iterdir()):
            warnings.append(f"{rel}/{sub}/ 是空目录")

    if not (skill_dir / "README.md").is_file():
        warnings.append(f"{rel}: 建议补一个面向人类的 README.md")

    return errors, warnings


def check_repo_sync(skills: list[Path]) -> list[str]:
    errors: list[str] = []
    expected_rel = sorted(f"./{s.relative_to(ROOT).as_posix()}" for s in skills)

    # 1. Antigravity plugin.json
    root_plugin = ROOT / "plugin.json"
    if root_plugin.is_file():
        try:
            data = json.loads(root_plugin.read_text(encoding="utf-8"))
            for field in ("name", "description"):
                if not data.get(field):
                    errors.append(f"plugin.json: 缺少必填字段 '{field}'")
        except json.JSONDecodeError as exc:
            errors.append(f"plugin.json: JSON 解析失败 ({exc})")

    # 2. Claude Code .claude-plugin/plugin.json
    claude_plugin = ROOT / ".claude-plugin" / "plugin.json"
    if claude_plugin.is_file():
        try:
            data = json.loads(claude_plugin.read_text(encoding="utf-8"))
            if not data.get("name"):
                errors.append(".claude-plugin/plugin.json: 缺少必填字段 'name'")
        except json.JSONDecodeError as exc:
            errors.append(f".claude-plugin/plugin.json: JSON 解析失败 ({exc})")

    # 3. Claude Code .claude-plugin/marketplace.json
    marketplace = ROOT / ".claude-plugin" / "marketplace.json"
    if marketplace.is_file():
        try:
            data = json.loads(marketplace.read_text(encoding="utf-8"))
            plugins = data.get("plugins") or []
            if not plugins or not isinstance(plugins, list):
                errors.append(".claude-plugin/marketplace.json: plugins 不能为空")
            else:
                listed = sorted(plugins[0].get("skills") or [])
                if listed != expected_rel:
                    errors.append(
                        f".claude-plugin/marketplace.json: skills 列表与仓库不一致 -> 期望 {expected_rel}，实际 {listed}"
                    )
        except json.JSONDecodeError as exc:
            errors.append(f".claude-plugin/marketplace.json: JSON 解析失败 ({exc})")

    # 4. Root README.md catalog links
    root_readme = ROOT / "README.md"
    if root_readme.is_file():
        readme_text = root_readme.read_text(encoding="utf-8")
        for s in skills:
            link_target = f"./{s.relative_to(ROOT).as_posix()}"
            if link_target not in readme_text:
                errors.append(f"README.md: Skills 索引表缺少 {link_target}")

    return errors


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

    sync_errors = check_repo_sync(skills)
    if sync_errors:
        print("\n[FAIL] 仓库清单/文档同步校验")
        for err in sync_errors:
            print(f"   - {err}")
        all_errors.extend(sync_errors)
    else:
        print("[PASS] 仓库插件清单与 README 索引同步")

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
