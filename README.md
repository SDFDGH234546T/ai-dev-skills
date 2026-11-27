# ai-dev-skills

[![CI](https://github.com/SDFDGH234546T/ai-dev-skills/actions/workflows/ci.yml/badge.svg)](https://github.com/SDFDGH234546T/ai-dev-skills/actions/workflows/ci.yml)

A collection of practical Agent Skills for AI application development, starting with RAG evaluation and optimization. | AI 应用开发实战 Skill 合集，涵盖 RAG 评测与优化、Agent 工程化等工作流。

每个 Skill 均位于 `skills/<skill-name>/` 独立目录，遵循 `SKILL.md` + `references/` + `scripts/` + `examples/` 的标准结构，支持 `npx skills add`、Claude Code 插件市场、Antigravity 插件及通用 Agent 客户端加载。

每次 push 与 PR 都会自动校验：所有 `SKILL.md` 的 frontmatter 与相对链接、插件清单与 README 索引同步、脚本在 Python 3.9 / 3.12 / 3.13 下的可编译性，以及 Ubuntu + Windows 跨平台冒烟与单元测试。

---

## Skills

| Skill | 说明 | 依赖 |
|---|---|---|
| [rag-eval-diagnosis](./skills/rag-eval-diagnosis) | RAG 检索链路的评估诊断与单变量迭代 Runbook。含 5 步排障方法论、5 类高频反模式对照表、语言无关的标准 JSONL Trace 协议，以及零依赖的 CSV + JSONL 一键诊断脚本。 | Python 3.9+，无第三方包 |

---

## 安装

### 方式一：Agent Skills CLI 一键安装（推荐，支持主流多客户端）

```bash
# 安装全部 skills
npx skills add SDFDGH234546T/ai-dev-skills

# 或只安装单个 skill
npx skills add SDFDGH234546T/ai-dev-skills --skill rag-eval-diagnosis
```

### 方式二：作为客户端插件安装

- **Claude Code**：

  ```text
  /plugin marketplace add SDFDGH234546T/ai-dev-skills
  /plugin install ai-dev-skills@ai-dev-skills
  ```

- **Antigravity**：直接将本仓库克隆到用户插件目录即可自动加载（根目录已内置 `plugin.json`）：

  ```bash
  git clone https://github.com/SDFDGH234546T/ai-dev-skills.git ~/.gemini/config/plugins/ai-dev-skills
  ```

### 方式三：手动软链 / 复制（通用客户端）

> 下文用 `~/.agent/skills/` 代表任意客户端的 user-level skills 目录，按需替换：
> - 通用约定：`~/.agent/skills/`（项目级 `.agent/skills/`）
> - Claude Code：`~/.claude/skills/`（项目级 `.claude/skills/`）
> - WorkBuddy：`~/.workbuddy/skills/`（项目级 `.workbuddy/skills/`）

```bash
git clone https://github.com/SDFDGH234546T/ai-dev-skills.git
mkdir -p ~/.agent/skills
# 软链接优于复制：后续 git pull 即可自动更新
ln -s "$(pwd)/ai-dev-skills/skills/rag-eval-diagnosis" ~/.agent/skills/rag-eval-diagnosis
```

Windows（PowerShell）：

```powershell
git clone https://github.com/SDFDGH234546T/ai-dev-skills.git
Copy-Item -Recurse ai-dev-skills\skills\rag-eval-diagnosis "$env:USERPROFILE\.agent\skills\"
```

---

## 目录规范

```text
ai-dev-skills/
├── plugin.json                     # Antigravity 插件清单
├── .claude-plugin/                 # Claude Code 插件与市场清单
├── skills/
│   └── <skill-name>/
│       ├── SKILL.md                # 必需。YAML frontmatter（name / description）+ 正文指令
│       ├── README.md               # 面向人类的说明：解决什么问题、如何安装与运行
│       ├── references/             # 可选。按需加载的深度资料与协议文档
│       ├── scripts/                # 可选。可执行 CLI 脚本（零第三方依赖、跨平台 UTF-8）
│       └── examples/               # 可选。脱敏可运行样例数据
├── scripts/
│   └── new_skill.py                # 新增 Skill 脚手架脚本
├── tests/                          # 零依赖 unittest 功能测试
└── .github/                        # CI 工作流与结构校验/冒烟脚本
```

---

## 本地校验与测试

CI 运行以下三项检查（零第三方依赖，仅用 Python 3.9+ 标准库）：

```bash
python .github/scripts/validate_skills.py       # 结构、frontmatter、相对链接、清单与 README 同步
python .github/scripts/smoke_test.py            # 脚本 --help + 空目录优雅降级
python -m unittest discover -s tests -v         # 带脱敏样例的功能单元测试
```

---

## 贡献新 Skill

欢迎提交实用的 AI 应用开发 Skill。新增步骤、脚手架用法与 PR 检查清单见 [CONTRIBUTING.md](./CONTRIBUTING.md)。

---

## License

MIT, see [LICENSE](./LICENSE).
