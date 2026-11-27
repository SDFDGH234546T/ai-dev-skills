# ai-dev-skills

[![CI](https://github.com/SDFDGH234546T/ai-dev-skills/actions/workflows/ci.yml/badge.svg)](https://github.com/SDFDGH234546T/ai-dev-skills/actions/workflows/ci.yml)

A collection of practical Agent Skills for AI application development, starting with RAG evaluation and optimization. | AI 应用开发实战 Skill 合集，涵盖 RAG 评测与优化、Agent 工程化等工作流。

每个 Skill 都是一个独立目录，遵循 `SKILL.md` + `references/` + `scripts/` 的标准结构，可直接被支持 Agent Skills 的客户端加载。

每次 push 与 PR 都会自动校验：所有 `SKILL.md` 的 frontmatter 合法性、相对链接有效性、名称与目录一致性，以及脚本在 Python 3.9 / 3.12 / 3.13 下的可编译性与空数据兜底行为（Ubuntu + Windows）。

---

## Skills

| Skill | 说明 | 依赖 |
|---|---|---|
| [rag-eval-diagnosis](./rag-eval-diagnosis) | RAG 检索链路的评估诊断与单变量迭代 Runbook。含 5 步排障方法论、5 类高频反模式对照表，以及一个零依赖的评估 CSV + 阶段日志一键诊断脚本。 | Python 3.8+，无第三方包 |

---

## 安装

**全局安装（所有项目可用）**

```bash
git clone https://github.com/SDFDGH234546T/ai-dev-skills.git
# 把需要的 skill 目录链接/复制到 skills 根目录
ln -s "$(pwd)/ai-dev-skills/rag-eval-diagnosis" ~/.workbuddy/skills/rag-eval-diagnosis
```

Windows 下用软链接需要管理员权限，直接复制即可：

```powershell
Copy-Item -Recurse ai-dev-skills\rag-eval-diagnosis "$env:USERPROFILE\.workbuddy\skills\"
```

**项目内安装（随仓库走，团队共享）**

```bash
git clone https://github.com/SDFDGH234546T/ai-dev-skills.git
mkdir -p .agents/skills
cp -r ai-dev-skills/rag-eval-diagnosis .agents/skills/
```

**只装单个 skill（不 clone 全仓）**

```bash
curl -L https://github.com/SDFDGH234546T/ai-dev-skills/archive/refs/heads/main.tar.gz \
  | tar -xz --strip-components=2 --wildcards "*/rag-eval-diagnosis"
```

---

## 结构约定

```
<skill-name>/
├── SKILL.md            # 必需。YAML frontmatter（name / description）+ 正文指令
├── README.md           # 面向人类的说明：解决什么问题、如何安装、前置约定
├── references/         # 可选。按需加载的深度资料，避免撑大 SKILL.md
└── scripts/            # 可选。可执行脚本，尽量零依赖、参数化、无硬编码路径
```

---

## 本地校验

CI 跑的就是这两个脚本，提交前可以先本地过一遍（零依赖，只用标准库）：

```bash
python .github/scripts/validate_skills.py   # 结构与 frontmatter
python .github/scripts/smoke_test.py        # 脚本 --help + 空目录兜底
```

`validate_skills.py` 会拦掉这些常见错误：

| 检查项 | 为什么值得拦 |
|---|---|
| `name` 与目录名不一致 | 客户端按目录名或按 name 加载，两者不一致会出现"装了但调不到" |
| `description` 过短 | description 是模型判断"该不该触发"的唯一依据，太短等于随机命中 |
| 相对链接指向不存在的文件 | `references/xxx.md` 写错文件名，模型会按指令去读一个不存在的文件 |
| 正文过短 | 只有标题的 SKILL.md 等于没有指令 |
| `name` 非 kebab-case | 部分客户端不接受大写与下划线 |

`smoke_test.py` 则保证脚本在**没有输入数据**时优雅降级（打印 WARN 并 `exit 0`），而不是抛栈崩掉 —— 这是脚本类 skill 上线后最常见的翻车点。

---

## License

MIT, see [LICENSE](./LICENSE).
