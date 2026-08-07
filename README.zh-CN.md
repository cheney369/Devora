# Devora

[English](README.md) | [简体中文](README.zh-CN.md)

![Devora](docs/assets/devora-banner.png)

**面向 Coding Agent、理解真实项目、支持角色化交付的 AI 研发工作流。**

Devora 将自由形式的研发输入转化为可执行、可验证、可交付的项目变更。它不要求产品文档遵循固定模板，也不实现自己的模型运行时；真正的理解、设计、编码和验证由接入的 Coding Agent 完成。

## 核心体验

研发流程只有三个阶段：

```text
Design → Build → Review
```

普通用户只需记住一个入口：

```text
$devora
```

Devora 根据当前状态自动开始或继续 Design、Build、Review，直到完成、遇到无法安全推断的重要决策、具体外部阻塞，或需要人工批准。

## 安装

```bash
uv tool install devora-cli
cd /path/to/project
devora init . --role frontend
```

内置研发角色：

```text
frontend
backend
full-stack
```

也可以指定 Agent 集成：

```bash
devora init . --integration codex --role backend
devora init . --integration claude --role frontend
devora init . --integration cursor --role full-stack
```

## 需求输入

输入可以是任意组合：自然语言、产品文档、目录、PDF、图片、UI 设计、接口文档、工单、链接或代码路径。

```text
$devora

开发订单取消功能。

相关资料：
- ./requirements/order-cancel/
- ./docs/order-api/
- UI 设计：https://figma.com/...

补充说明：前端可以先使用 Mock，后端完成后再对接。
```

当用户提供目录时，Agent 会递归清点并读取相关资料，忽略依赖、构建、缓存和临时目录。输入不需要符合 Devora 模板，也不存在形式化完整性门禁。

信息不足时，Agent 优先检查资料、真实代码和 Rules，作出合理推断并记录重要假设。只有无法安全推断且会实质改变产品行为的问题才询问用户。

## 三阶段流程

### Design

- 读取自由形式需求和资料目录；
- 检查真实项目、既有行为和约定；
- 根据角色补充合理设计；
- 生成 `design.md`、`tasks.md` 和 `summary.md`；
- 内部检查一致性并自动处理可修复问题。

### Build

- 按依赖执行任务；
- 分别记录实现和验证状态；
- 运行角色与项目要求的开发验证；
- 生成另一个 AI 可独立理解的 Handoff Package。

### Review

- 独立检查真实实现和差异；
- 重新运行关键验证；
- 检查 Design 覆盖和 Handoff 质量；
- 形成结论并等待明确人工批准。

高级用户可以直接调用：

```text
$devora-design
$devora-build
$devora-review
```

## Change 工作区

每个需求使用可读名称展示在项目中，与 Git 分支无关：

```text
.devora/changes/
├── order-cancel/
│   ├── design.md
│   ├── tasks.md
│   ├── summary.md
│   ├── review.md
│   └── handoff/
├── product-search/
└── user-disable/
```

`.devora/change.json` 只保存当前活动变更和三阶段状态。

## 角色

`frontend` 重点处理产品资料、UI 设计、页面状态、组件、API/Mock、浏览器和视觉验证。

`backend` 重点处理业务规则、契约、数据、权限、事务、幂等、兼容性、可观测性和集成验证。

`full-stack` 根据真实项目组合前后端关注点，先定义契约，再完成生产方、消费方和端到端验证。

切换角色：

```bash
devora role list
devora role current .
devora role use backend .
```

## Handoff Package

Build 输出：

```text
handoff/
├── handoff.md
├── manifest.json
└── contracts/
```

它包含交付能力、消费者契约、请求响应或 Mock、集成方式、验证证据和已知限制。前端先行的 Mock 契约标记为 `PROPOSED`；已交付能力标记为 `IMPLEMENTED`。

## 轻量定制

公司级：

```text
~/.config/devora/company/
├── rules/
└── skills/
```

项目级：

```text
.devora/custom/
├── rules/
└── skills/
```

个人级：

```text
~/.config/devora/personal/
├── preferences.md
├── rules/
└── skills/
```

`rules/` 直接接受普通 Markdown，不要求子目录或固定格式。`skills/` 使用 `<name>/SKILL.md`。自定义 Skill 使用 `company:`、`project:`、`personal:` 命名空间。

优先级：

```text
Core > Company > Project > Personal
```

个人明确表达的长期偏好可以写入 `preferences.md`；AI 推断的偏好只能作为未激活候选记录，不能静默生效。

## 支持的 Coding Agent

| 集成 | 参数 | 调用方式 |
|---|---|---|
| Codex | `codex` | `$devora` |
| Claude Code | `claude` | `/devora` |
| OpenCode | `opencode` | `/devora` |
| Cursor | `cursor` | `/devora` |
| 通用 Markdown | `generic` | `/devora` |

## 开发验证

```bash
uv sync --extra test
uv run pytest
uvx ruff format --check src tests scripts/python scripts/ci
uvx ruff check src tests scripts/python scripts/ci
```

Devora 使用 Apache-2.0 许可证。

产品范围见 [Devora v1 Product Requirements](docs/v1-product-requirements.md)，技术设计见 [Architecture](docs/architecture.md)。
