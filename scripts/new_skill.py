#!/usr/bin/env python3
"""快速初始化符合本仓库规范的新 Skill 目录。

用法：
  python scripts/new_skill.py my-new-skill --desc "技能描述与触发条件..."
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILLS_ROOT = ROOT / "skills"
NAME_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


def force_utf8() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
        except (AttributeError, ValueError):
            pass


def build_skill_md(name: str, desc: str) -> str:
    return f"""---
name: {name}
description: >-
  {desc}
---

# {name}

简明说明本 Skill 解决的核心问题与适用前提。

---

## Step 1：核查现状

说明执行前必须确认的上下文、输入文件或约束条件。

## Step 2：核心执行步骤

1. 明确每一步的输入、判断条件与产出。
2. 如需参考深度资料，通过相对路径按需链接到 `references/`。

## Step 3：验证与收尾

说明如何验证结果符合预期，以及需要记录或提醒的副作用。
"""


def build_readme_md(name: str, desc: str) -> str:
    return f"""# {name}

{desc}

## 安装

```bash
npx skills add SDFDGH234546T/ai-dev-skills --skill {name}
```

## 目录结构

```text
{name}/
├── SKILL.md
└── README.md
```
"""


def main(argv: list[str] | None = None) -> int:
    force_utf8()
    parser = argparse.ArgumentParser(description="初始化符合仓库规范的新 Skill 模板")
    parser.add_argument("name", help="Skill 名称（kebab-case，例如 prompt-regression-eval）")
    parser.add_argument(
        "--desc",
        default="在此填写 20 字符以上的触发条件与功能说明。Use when ...",
        help="SKILL.md frontmatter 中的 description",
    )
    parser.add_argument("--with-references", action="store_true", help="创建 references/ 目录并附占位文档")
    args = parser.parse_args(argv)

    name: str = args.name.strip()
    if not NAME_RE.match(name) or name.endswith("-en"):
        print(f"[FAIL] 非法名称 '{name}'：必须为小写 kebab-case 且不能以 -en 结尾。")
        return 1

    target = SKILLS_ROOT / name
    if target.exists():
        print(f"[FAIL] 目标目录已存在：{target.relative_to(ROOT).as_posix()}")
        return 1

    target.mkdir(parents=True)
    (target / "SKILL.md").write_text(build_skill_md(name, args.desc.strip()), encoding="utf-8")
    (target / "README.md").write_text(build_readme_md(name, args.desc.strip()), encoding="utf-8")
    if args.with_references:
        ref_dir = target / "references"
        ref_dir.mkdir()
        (ref_dir / "guide.md").write_text(f"# {name} Reference\n\n补充详细参考资料。\n", encoding="utf-8")

    rel = target.relative_to(ROOT).as_posix()
    print(f"[OK] 已创建 {rel}/")
    print("后续请同步更新以下两处后运行校验：")
    print(f"  1. README.md Skills 索引表添加 [{name}](./{rel})")
    print(f"  2. .claude-plugin/marketplace.json 的 skills 数组添加 \"./{rel}\"")
    print("  3. 运行 python .github/scripts/validate_skills.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
