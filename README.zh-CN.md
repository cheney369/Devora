# Devora

[English](README.md) | [简体中文](README.zh-CN.md)

![Devora——从产品意图到审核完成的交付流程](docs/assets/devora-banner.png)

**面向 Coding Agent、理解项目上下文、由规格驱动的研发交付流程。**

Devora 将产品意图转化为可追踪的实现与评审流程。它会在项目中安装一组轻量的命令、模板和确定性的项目状态脚本。真正的研发工作仍由 Coding Agent 完成，包括读取代码库、作出技术判断、实现代码以及执行验证。

Devora 面向真实的功能交付，而不是一次性的提示词调用：

- 需求可以来自产品文档、设计稿、图片、工单、链接、API 描述和对话；
- Agent 会在定义变更前核实相关项目上下文；
- 需求规格、技术方案、测试用例和任务之间保持关联；
- 分析发现会明确交给 Agent、用户或外部责任人处理；
- 实现状态与验证状态分别跟踪；
- 独立评审和明确的人工批准构成最终的 PR 前置关卡。

Devora 不是代码索引、RAG 服务、AST 引擎、Coding Agent 运行时或多 Agent 编排器。它负责定义交付流程，并把具体项目工作委托给所接入的 Agent。

## 快速开始

从 PyPI 安装 CLI：

```bash
uv tool install devora-cli
devora --version
```

在已有项目中初始化：

```bash
cd /path/to/your-project
devora init . --integration codex
```

如果项目比较陌生或复杂，可以先建立项目上下文：

```text
$devora-project-context
$devora-specify 为管理员增加一个禁用用户的操作
```

然后继续执行完整交付流程：

```text
$devora-clarify          # 可选，仅在产品意图存在歧义时使用
$devora-plan
$devora-tasks
$devora-analyze
$devora-resolve          # 仅在分析结果为 NOT_READY 时使用
$devora-implement
$devora-review
```

在 Codex 中，Skill 使用 `$devora-*` 调用，而不是 `/devora-*`。其他已支持的集成使用斜杠命令。

## 支持的 Coding Agent

| 集成 | 初始化参数 | 安装位置 | 调用方式 |
|---|---|---|---|
| Codex | `--integration codex` | `.agents/skills/devora-*/SKILL.md` | `$devora-*` |
| Claude Code | `--integration claude` | `.claude/skills/devora-*/SKILL.md` | `/devora-*` |
| OpenCode | `--integration opencode` | `.opencode/commands/devora-*.md` | `/devora-*` |
| Cursor | `--integration cursor` | `.cursor/commands/devora-*.md` | `/devora-*` |
| 通用 Markdown | `--integration generic` | `.devora/commands/devora.*.md` | `/devora.*` |

Codex 是默认集成：

```bash
devora init .
```

切换 Coding Agent 时不需要重新初始化项目。可以在保留 Devora 共享状态和功能产物的情况下切换当前集成：

```bash
devora integration use opencode .
devora integration use cursor .
```

旧集成中未被修改的文件会被删除；用户修改过的文件会保留，并在命令结果中明确报告。

## 工作流程

```text
project-context（可选）
        ↓
constitution（需要时初始化或修订项目规则）
        ↓
specify → clarify（可选）
        ↓
plan → tasks
        ↓
analyze → resolve（发现问题时）
        ↓
implement
        ↓
review → 人工明确批准
```

| 阶段 | 产出 | 人工参与 |
|---|---|---|
| `project-context` | 基于证据、可持续更新的项目快照 | 可选 |
| `constitution` | 项目特有的研发与交付规则 | 仅在规则需要决策时 |
| `specify` | 可追踪的需求输入、规格和人工摘要 | 批准范围或进入澄清 |
| `clarify` | 已解决的产品歧义 | 仅处理重要产品决策 |
| `plan` | 技术方案和一等公民测试用例 | 审查重要技术取舍 |
| `tasks` | 有依赖关系、可执行的任务列表 | 通常不需要 |
| `analyze` | 只读的一致性与就绪度报告 | 通常不需要 |
| `resolve` | 同步修复后的流程产物和重新分析结果 | 仅处理真正需要用户决定的问题 |
| `implement` | 代码、验证证据和任务状态 | 被外部条件阻塞时参与 |
| `review` | 独立的 PR 前评审结果和批准材料 | 最终批准或提出修改 |

影响分析会在 `specify` 内部执行，不需要额外运行一个命令。后续的 `analyze` 有不同的职责：它检查完整的规格、方案、测试用例和任务是否足够安全、一致，可以进入实现阶段。

## 产品输入与人工控制

`specify` 可以使用当前 Agent 真正能够访问的任何需求来源。Devora 不会重复实现一套文档解析器或浏览器，而是让 Agent 清点可访问的输入，并在 `intake.md` 中记录稳定的来源 ID、访问状态、冲突、假设以及需求追踪关系。

`summary.md` 是面向人的控制界面。它集中展示范围、决策、风险、实现进度、验证状态和下一步动作，用户不需要逐份阅读偏机器执行用途的产物。

当分析发现问题时：

- `AUTO_FIX`：由 Agent 自动修复流程产物；
- `USER_DECISION`：由 Agent 提供容易理解的选项、影响和建议；
- `EXTERNAL_BLOCKED`：记录明确的外部责任人和所需动作；
- `ACCEPTED_RISK`：必须由用户明确接受风险。

用户不会被要求手动编辑 Devora 生成的文档。

## 语言和脚本后端

产物语言默认为 `auto`。在执行 `specify` 时，每个功能会根据主要产品输入锁定产物语言：

```bash
devora init . --language auto
devora init . --language zh-CN
devora init . --language en
```

代码标识符、API 名称、精确的协议字符串和来源术语会保持原始形式。

Python 是默认的工作流脚本后端，支持 Windows、macOS 和 Linux：

```bash
devora init . --script-type py
```

Bash 后端仍作为兼容选项保留：

```bash
devora init . --script-type sh
```

所选后端会记录在 `.devora/init-options.json` 中。安装 Agent 命令时，Devora 会自动注入正确的脚本调用方式。

## 升级和集成生命周期

升级分为两步：

1. 升级全局安装的 CLI 包；
2. 升级每个项目中已经安装的工作流文件。

```bash
uv tool upgrade devora-cli

cd /path/to/your-project
devora integration upgrade .
```

Devora 使用相互独立的所有权清单：

```text
.devora/integrations/
├── core.manifest.json
└── <integration>.manifest.json
```

升级过程中，Devora 会：

- 自动更新仍与历史哈希一致的托管文件；
- 删除已经废弃且未被修改的托管文件；
- 保留并报告用户修改过的文件；
- 拒绝不安全、格式损坏、逃逸项目目录或经过符号链接的清单路径；
- 永远不覆盖 `.devora/memory/constitution.md`。

只有在确定要替换用户定制过的托管文件时，才使用 `--force`：

```bash
devora integration upgrade . --force
```

可以直接管理 Agent 集成：

```bash
devora integration list
devora integration use cursor .
devora integration uninstall cursor .
```

## 安装后的项目结构

```text
.devora/
├── init-options.json
├── feature.json                     # 当前功能指针
├── integrations/
│   ├── core.manifest.json
│   └── <integration>.manifest.json
├── memory/
│   ├── constitution.md
│   └── project-context.md           # 运行可选命令后创建
├── scripts/
│   ├── python/                      # 默认跨平台后端
│   └── bash/                        # 兼容后端
└── templates/

specs/
└── 001-feature-name/
    ├── intake.md
    ├── spec.md
    ├── summary.md
    ├── plan.md
    ├── test-cases.md
    ├── tasks.md
    ├── analysis.md
    ├── review.md
    └── 按需生成的设计产物
```

任务复选框代表“完整完成”，而不只是“代码已经写完”。每个任务分别记录实现和验证状态；只有依赖项全部完成，并且声明的验证证据通过后，任务才能被勾选。

## 已有项目和旧版 Devora

在已有应用中运行 `devora init` 不会扫描或重写业务代码，只会安装工作流文件。

升级由旧版 Devora 初始化的项目：

```bash
uv tool upgrade devora-cli
devora integration upgrade .
```

旧版的合并清单会迁移为独立的核心文件和集成文件所有权。已有功能产物和项目宪章都会保留。

## 参与开发

```bash
git clone https://github.com/cheney369/Devora.git
cd Devora
uv sync --extra test
uv run pytest
uvx ruff format --check src tests scripts/python scripts/ci
uvx ruff check src tests scripts/python scripts/ci
```

构建并冒烟验证 wheel：

```bash
uv build
python scripts/ci/wheel_smoke.py
```

CI 会在 Ubuntu、macOS 和 Windows 上验证 Python 3.11 与 3.14。wheel 冒烟测试会把构建结果安装进全新环境，并执行真实的项目初始化和完整功能脚本链。

## 架构

Python CLI 负责安装、安全升级、集成选择和确定性的功能路径初始化。Coding Agent 负责检查代码库、进行技术推理、编写流程产物、实现代码和执行验证。

详细的运行模型、所有权、安全机制和责任边界见 [docs/architecture.md](docs/architecture.md)。

## 许可证

Devora 使用 [Apache License 2.0](LICENSE)。
