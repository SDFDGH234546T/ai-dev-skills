# Contributing to ai-dev-skills

感谢贡献！本仓库旨在沉淀高信噪比、跨客户端可用的 AI 应用开发实战 Skill。

## 1. 使用脚手架初始化新 Skill

```bash
python scripts/new_skill.py <skill-name> --desc "简明说明适用场景与英文触发词"
```

规则：
- `<skill-name>` 必须为小写 `kebab-case`，且不以 `-en` 结尾；
- 所有 Skill 必须位于 `skills/<skill-name>/` 目录下。

## 2. 编写规范

- **`SKILL.md`**：
  - `description` 需清晰描述触发时机（建议中英文触发词结合，20~1024 字符）；
  - 正文保持可执行、可复现，避免硬编码特定客户端目录（如 `~/.agent/skills/` 或 `~/.claude/skills/`）；
  - 长资料拆分到 `references/`，在 `SKILL.md` 中用相对路径按需引用。
- **`scripts/`（如有）**：
  - 尽量零第三方依赖（兼容 Python 3.9+ 标准库）；
  - 支持 `--help`，并在缺少输入数据时打印 `[WARN]` 并 `exit 0`；
  - Windows 控制台/管道输出中文需做好 UTF-8 兜底。
- **`examples/` & `tests/`**：
  - 带脚本的 Skill 应提供脱敏可运行样例，并在 `tests/` 补充零依赖 `unittest` 用例。

## 3. 同步清单与索引

新增或删除 Skill 后，需同步更新以下两处（CI 会自动强制校验）：
1. 根目录 `README.md` 的 Skills 索引表；
2. `.claude-plugin/marketplace.json` 的 `plugins[0].skills` 列表。

## 4. 提交前本地验证

```bash
python .github/scripts/validate_skills.py
python .github/scripts/smoke_test.py
python -m unittest discover -s tests -v
```
