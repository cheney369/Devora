# Devora

[English](README.md) | [简体中文](README.zh-CN.md)

![Devora](docs/assets/devora-banner.png)

[![CI](https://github.com/cheney369/Devora/actions/workflows/ci.yml/badge.svg)](https://github.com/cheney369/Devora/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
[![License](https://img.shields.io/badge/License-Apache--2.0-blue.svg)](LICENSE)

Devora 是一套面向 AI Coding Agent 的项目级研发工作流。它可以接入已有代码仓库，为需求设计、功能实现、工程验证和研发交付提供统一流程，并持续保留清晰的变更记录。

Devora 与现有 Coding Agent 配合使用，通过安装原生指令和项目级工作流文件提供能力，不引入独立的模型运行环境。

## 为什么使用 Devora

- **统一研发流程**：通过 Design、Build、Review 三个阶段规范功能交付。
- **理解真实项目**：结合仓库代码、项目文档和工程约定开展研发工作。
- **适配研发角色**：为前端、后端和全栈项目提供不同的研发关注点。
- **完整变更记录**：集中管理设计、任务、进度、审查结果和交付信息。
- **支持团队定制**：按公司级、项目级和个人级加载可复用规则与 Skill。
- **兼容多种 Agent**：在支持的 Coding Agent 之间复用一致的研发方式。

## 快速开始

### 1. 安装 Devora

Devora 需要 Python 3.11 或更高版本。推荐使用 [uv](https://docs.astral.sh/uv/) 安装：

```bash
uv tool install devora-cli
```

确认安装结果：

```bash
devora --version
```

### 2. 初始化项目

进入需要使用 Devora 的代码仓库并执行：

```bash
cd /path/to/project
devora init . --integration codex --role frontend --language zh-CN
```

请选择与当前 Coding Agent 对应的集成，以及与代码仓库匹配的研发角色。初始化操作只会安装 Devora 工作流文件，不会修改业务代码。

### 3. 发起第一个研发任务

使用 Coding Agent 打开项目，通过清晰的任务目标和相关资料启动 Devora：

```text
$devora

实现订单取消功能。

相关资料：
- ./requirements/order-cancel/
- ./docs/order-api.md
- https://www.figma.com/design/...
```

除了直接描述任务，还可以提供项目文件、资料目录、产品文档、接口文档、工单链接和 UI 设计等信息。

对于使用斜杠命令的集成，请使用 `/devora` 代替 `$devora`。

### 4. 查看研发结果

Devora 会为每项研发任务创建独立的变更目录：

```text
.devora/changes/order-cancel/
├── design.md
├── tasks.md
├── summary.md
├── review.md
└── handoff/
```

通过 `summary.md` 查看当前进度，通过 `review.md` 查看最终审查结果，通过 `handoff/` 获取集成和交付信息。

## 工作流程

```text
Design  →  Build  →  Review  →  人工确认
```

| 阶段 | 主要职责 | 核心产物 |
|---|---|---|
| Design | 理解研发目标并确定实现方案 | `design.md`、`tasks.md`、`summary.md` |
| Build | 完成研发任务并执行必要的工程验证 | 代码变更、验证结果、交付资料 |
| Review | 根据设计目标和交付要求审查实现结果 | `review.md`、更新后的 `summary.md` |

主入口会根据项目当前状态进入相应阶段。熟悉工作流后，也可以直接调用指定阶段：

| 阶段 | Codex | 斜杠命令集成 |
|---|---|---|
| 完整工作流 | `$devora` | `/devora` |
| Design | `$devora-design` | `/devora-design` |
| Build | `$devora-build` | `/devora-build` |
| Review | `$devora-review` | `/devora-review` |

## 研发角色

每个代码仓库需要选择一个研发角色：

| 角色 | 推荐场景 | 主要关注点 |
|---|---|---|
| `frontend` | Web 前端和客户端项目 | 页面交互、组件、应用状态、接口集成与视觉验证 |
| `backend` | 服务端和后端项目 | 业务逻辑、服务契约、数据、权限、可靠性与集成验证 |
| `full-stack` | 前后端一体项目或端到端研发 | 前端与后端的协同交付 |

通过 CLI 查看或切换角色：

```bash
devora role list
devora role current .
devora role use backend .
```

## 自定义配置

Devora 支持从三个范围加载 Markdown 规则和 Agent Skill：

| 范围 | 位置 | 典型用途 |
|---|---|---|
| 公司级 | `~/.config/devora/company/` | 公司统一的工程规范 |
| 项目级 | `<project>/.devora/custom/` | 当前仓库的开发约定和工作方式 |
| 个人级 | `~/.config/devora/personal/` | 个人偏好和可复用 Skill |

每个范围均可包含：

```text
rules/                  Markdown 规则文件
skills/<name>/SKILL.md  Agent Skill
```

个人级配置还可以包含 `preferences.md`。

## 支持的集成

| Coding Agent | 集成名称 | 主入口 |
|---|---|---|
| Codex | `codex` | `$devora` |
| Claude Code | `claude` | `/devora` |
| OpenCode | `opencode` | `/devora` |
| Cursor | `cursor` | `/devora` |
| 通用 Markdown Agent | `generic` | `/devora` |

查看、切换或升级集成：

```bash
devora integrations
devora integration use claude .
devora integration upgrade .
```

使用 `devora <command> --help` 查看完整的 CLI 参数说明。

## 本地开发

```bash
uv sync --extra test
uv run pytest
uvx ruff format --check src tests scripts/python scripts/ci
uvx ruff check src tests scripts/python scripts/ci
```

相关文档：

- [架构说明](docs/architecture.md)
- [更新记录](CHANGELOG.md)
- [问题反馈](https://github.com/cheney369/Devora/issues)

## 项目状态

Devora 当前处于 Alpha 阶段，在稳定版本发布前，命令接口和生成的工作流文件可能继续调整。

## 许可证

Devora 基于 [Apache License 2.0](LICENSE) 开源。
