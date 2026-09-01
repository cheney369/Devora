# Devora

[English](README.md)

![Devora — 面向 AI 编程的项目上下文与研发控制层](docs/assets/devora-banner-v2.png)

> **Devora 是运行在 Coding Agent 之上的项目上下文与研发控制层。**

Coding Agent 可以阅读代码，却无法可靠推断项目里的全部业务边界、工程规范、系统关系和历史决策。缺少这些背景，会让团队反复解释同一件事，也容易产生实现不一致、修改越界和高风险代码无法放心发布等问题。

Devora 补齐的是整个研发过程中的这一层：

- **开发之前**：把代码、文档和人的澄清沉淀为 Agent 可以持续读取的项目背景。
- **开发之中**：通过项目 Skill 固化正确做法，并把每个需求限制在明确的 Change 边界内。
- **发布之前**：根据技术风险与业务风险选择质量门禁，保留可复核的测试和 Review 证据。

Devora 可以配合 Codex、Claude Code、OpenCode、Cursor 或其他 Coding Agent 使用。它不替代 Agent、不运行另一套模型，也不会因为发现历史问题就自动修改代码。

## 三分钟开始使用

Devora 需要 Python 3.11 或更高版本。推荐使用 [uv](https://docs.astral.sh/uv/) 安装：

```bash
uv tool install devora-cli
cd /path/to/project
devora init . --integration codex --language zh-CN
```

然后回到 Coding Agent，调用 Devora 入口并直接描述目标：

```text
$devora

先了解这个项目，然后帮我实现订单取消功能。
PRD 和 UI 资料在 ./requirements/order-cancel/。
```

Claude Code、OpenCode、Cursor 和通用斜杠命令集成使用 `/devora`。

这就是日常使用方式。你不需要自己操作 Devora 的每一条 CLI 命令；连接的 Agent 会在需要时调用确定性的底层命令。

## 导入项目后会发生什么？

```text
初始化项目
    ↓
理解项目并澄清关键未知项
    ↓
复用或构建项目 Skill
    ↓
通过受控 Change 完成研发
    ↓
验证、Review 与 Handoff
    ↓
把长期有效的结论回写到项目背景
```

1. **初始化**：Devora 创建一个精简的 `.devora/` 工作区，以及当前 Coding Agent 的适配入口。
2. **理解与澄清**：Agent 在有限范围内读取代码和已有文档，只询问会影响行为或控制措施的未知项。治理的目标是澄清，不是要求团队重写旧代码。
3. **构建能力**：优先复用经过审查的 Skill，确实缺失时再创建项目专属 Skill。
4. **受控研发**：Change 记录需求、允许范围、风险、任务和证据。简单任务保持简单，复杂任务才按需展开。
5. **质量验证**：Devora 根据真实风险和项目已有能力选择门禁。“测试通过”和“允许发布”是两个不同结论。
6. **持续沉淀**：确认后的决策、规则、风险和可复用流程会回到项目背景与 Skill，而不是消失在聊天记录里。

## 只需要理解三个概念

| 概念 | 解决什么问题 | 通常包含什么 |
|---|---|---|
| **Governance（治理）** | 把项目边界和未知项说清楚 | 架构、工程规范、业务约束、风险、决策 |
| **Skill（能力）** | 把重复出现的项目流程固化下来 | 执行步骤、约束、场景和验证证据 |
| **Change（变更）** | 管理一项工作从需求到 Review 的过程 | 范围、来源、任务、测试、审批和交接 |

三者相互关联：Governance 定义项目中什么是真的、什么是允许的；Skill 固化重复工作的正确做法；Change 在具体任务中使用前两者，并在完成后回馈长期有效的经验。

## Devora 会生成什么？

初始化后的目录刻意保持精简：

```text
.devora/
├── project.md              # 项目入口和当前理解
├── context/                # 长期项目背景
│   ├── product.md
│   ├── engineering.md
│   ├── architecture.md
│   ├── rules.md
│   ├── risks.md
│   └── decisions.md
├── skills/                 # 项目专属 Skill
├── changes/                # 当前任务和精简历史
│   └── history/
└── state.json              # 机器可读的流程状态
```

Devora 不会再创建独立的 `roles/`、`custom/`、项目内 `scripts/` 或 `integrations/` 目录。人和 Agent 阅读的知识保留在 Markdown 中，确定性的流程状态保留在 `state.json` 中。

普通 Change 可以只有一个文件：

```text
.devora/changes/order-copy-fix/
└── change.md
```

复杂或跨仓库 Change 才会按需增加 `tasks.md`、`review.md`、`evidence/` 或 `handoff/`。完成后的 Change 会被压缩到 `changes/history/`，不会一直保持活动状态，也不会形成无限嵌套的目录树。

## 常见使用场景

### 第一次治理旧项目

```text
$devora

先治理这个项目。重点了解架构、工程规范、高风险业务操作，
以及无法仅从代码确认的关键问题。
```

扫描过程是只读的。发现的风险线索会成为待澄清的问题和证据，不会自动变成重构任务。

### 使用多种资料开发需求

```text
$devora

实现退款流程。需求来源包括 PRD 链接、./design/refund.png
和 ./openapi/refund.yaml。编码前先澄清它们之间的冲突。
```

Devora 可以在同一份需求基线中追踪对话、本地文件或目录、URL、UI 图、工单和 API 文档。关键冲突或来源漂移未处理前，不能直接进入开发。

### 只做验证，不修改业务代码

```text
$devora

只做本次发布验证，不修改业务代码。
检查 API 契约、依赖漏洞和回归测试。
```

Agent 会使用 `validation-only` Change。发现的问题仍会进入明确的 Review，但不会被悄悄扩大成修复范围。

### 只更新项目知识

```text
$devora

支付审批流程发生了变化。更新对应的项目背景和 Skill，
但不要实现业务功能。
```

Agent 会使用 `governance-only` Change，只更新受影响的治理范围。

## 安全与质量机制

Devora 同时关注两类风险：

- **技术风险**：数据库操作、权限、基础设施、兼容性、并发、生产操作和恢复。
- **业务风险**：支付与资产、隐私、定价、库存、用户权益、合规、审批和批量业务操作。

对于每个 Change，Devora 可以冻结允许修改的路径与适用策略版本，追踪需求来源和跨仓库契约，发现现有测试能力，保留可重复检查的证据，并审计实际修改是否超出确认范围。

质量门禁由风险驱动。单元测试通过，不能覆盖缺失的安全检查、未澄清的业务规则、过期契约或必要审批。最终 Review/Handoff 会保留结论背后的原因和证据。

## 支持的 Coding Agent

| Coding Agent | 集成名称 | 主入口 |
|---|---|---|
| Codex | `codex` | `$devora` |
| Claude Code | `claude` | `/devora` |
| OpenCode | `opencode` | `/devora` |
| Cursor | `cursor` | `/devora` |
| 通用 Markdown Agent | `generic` | `/devora` |

切换或刷新集成时不需要重建项目知识：

```bash
devora integrations
devora integration use claude .
devora integration upgrade .
```

## 常用 CLI 命令

大部分用户只需要使用 `$devora` 或 `/devora`。以下命令适合状态检查、自动化和问题排查：

```bash
devora status --json                 # 当前项目与 Change 状态
devora doctor . --json               # 只读健康检查
devora govern scan --json            # 只读扫描项目证据
devora govern status --json          # 治理就绪状态
devora skill list --json             # 项目 Skill 状态
devora quality scan --json           # 发现测试与安全能力
devora quality status --json         # 质量基线状态
devora quality gate --json           # 是否允许发布
devora change audit --json           # 检查修改是否超出范围
devora state restore .               # 恢复上一个有效状态
```

使用 `devora COMMAND --help` 查看完整的确定性命令接口。

## 常见问题

### Governance 会修改我的代码吗？

不会。治理从有限范围的只读扫描开始，在证据不足时向使用者澄清。发现历史问题本身不代表 Devora 获得了重构授权。

### 项目必须先有完善文档吗？

不需要。已有 PRD、Wiki、`AGENTS.md`、架构说明和团队经验都可以作为来源，但 Devora 支持通过证据和多轮澄清逐步建立项目背景。

### 每个需求都会生成很多文件吗？

不会。普通 Change 默认只有一个 `change.md`。只有复杂、高风险、需要审批或跨仓库的任务才会增加其他产物。

### Devora 会替代测试和安全工具吗？

不会。它负责发现并组织适合当前项目的工具、记录证据，并避免把“缺少必要检查”误判成“可以发布”。

### 以前的 Change 会一直叠加吗？

不会。完成的 Change 会被压缩归档；值得长期复用的结论会进入 `context/` 或 `skills/`，活动工作区始终保持精简。

## 进一步了解

- [架构设计](docs/architecture.md)
- [正式版验证报告](docs/ga-validation.md)
- [状态 JSON Schema](docs/schema/devora-state.schema.json)
- [v2 开发计划](docs/v2-development-plan.md)
- [版本记录](CHANGELOG.md)

Devora 2.0 是当前正式版本，支持 Python 3.11–3.14，并已在 Linux、macOS 和 Windows 上完成验证。

## License

Devora 使用 [Apache License 2.0](LICENSE)。
