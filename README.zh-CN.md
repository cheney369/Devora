# Devora

[English](README.md) | [简体中文](README.zh-CN.md)

![Devora](docs/assets/devora-banner.png)

[![CI](https://github.com/cheney369/Devora/actions/workflows/ci.yml/badge.svg)](https://github.com/cheney369/Devora/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
[![License](https://img.shields.io/badge/License-Apache--2.0-blue.svg)](LICENSE)

Devora 为 AI Coding Agent 建立可持续维护的项目背景，并用轻量研发流程控制变更和风险。它与现有 Agent 配合使用，不引入独立模型运行时，也不会要求团队为每个普通任务填写一套复杂文档。

## 核心思路

- **治理模式**：从代码、文档和人的澄清中逐步沉淀产品、工程、架构、规则、风险与决策背景。
- **能力构建**：优先发现并复用经过审查的 Skill，确实缺失时再把项目特有流程创建到 `.devora/skills/`；由 Agent 按任务选择，而不是依赖固定前后端角色。
- **研发模式**：每个实际开发任务自动建立一个最小 Change；普通任务只有 `change.md`，复杂任务再按需增加其他产物。
- **质量保障**：发现项目测试能力，按风险和变更类型生成验证矩阵，并保留可独立审查的发布证据；不会因为发现问题而自动扩大修改范围。

## 快速开始

Devora 需要 Python 3.11 或更高版本。推荐使用 [uv](https://docs.astral.sh/uv/)：

```bash
uv tool install devora-cli
cd /path/to/project
devora init . --integration codex --language zh-CN
```

然后在 Coding Agent 中描述任务并调用主入口：

```text
$devora

实现订单取消功能。相关资料在 ./requirements/order-cancel/。
```

使用斜杠命令的集成请调用 `/devora`。

## 项目文件

初始化后的核心结构保持精简：

```text
.devora/
├── project.md
├── context/
│   ├── product.md
│   ├── engineering.md
│   ├── architecture.md
│   ├── rules.md
│   ├── risks.md
│   └── decisions.md
├── skills/
├── changes/
│   └── history/
└── state.json
```

- `project.md`：项目入口、当前理解和可用能力。
- `context/`：可被 Agent 直接阅读的长期项目背景；内容会随澄清和研发持续演进。
- `skills/`：当前项目专属的 Agent Skill。
- `changes/`：当前任务的临时工作区与压缩后的历史记录。
- `state.json`：机器可读的流程、依赖、策略与新鲜度状态；可供人和 Agent 阅读的项目知识仍保留在 Markdown 中。

Devora 不再创建 `roles/`、`custom/`、项目内 `scripts/` 或独立 `integrations/` 目录。项目规则与能力直接维护在对应的 context 和 skills 中。

项目 Skill 使用标准的 `<name>/SKILL.md` 结构。Agent 会先搜索已安装 Skill、已批准目录和合适的上游仓库；复用时在本地审查并固定来源版本，没有合适实现时使用标准 Skill 创建器或最小 `skill create` 命令。验证会记录治理 scope、Finding、Control、公司强制规则和可观察场景。所有声明场景通过前 Skill 保持 pending；Skill 内容或治理依赖变化后自动变为 `stale`：

```bash
devora skill list --json
devora skill install /tmp/reviewed-release-check \
  --source https://example.com/skills/release-check \
  --revision abc123 --json
devora skill create order-change \
  --description "修改已治理的订单行为" \
  --instructions "保留已确认的状态与支付控制"
devora skill validate order-change --scope orders \
  --finding orders/cancel-rule \
  --scenario "cancel-unshipped=仅取消未发货订单" --json
devora skill scenario order-change cancel-unshipped \
  --result passed --evidence "场景测试通过" --json
```

网络发现和内容审查由连接的 Agent 完成。CLI 只安装已经下载并审查过的本地 Skill 包，不直接执行任意远程内容。

## Change 如何工作

Agent 会根据当前任务和已有状态直接判断继续当前 Change 还是创建新 Change，无需单独的分类器，也通常不需要用户手动选择。

普通低风险任务：

```text
.devora/changes/order-copy-fix/
└── change.md
```

复杂、高风险或需要审批的任务可以指定归属模块，再按需扩展：

```text
.devora/changes/payments/payment-refund/
├── change.md
├── tasks.md       # 可选
├── review.md      # 可选
├── evidence/      # 可选
└── handoff/       # 仅跨仓库协作时
```

完成后，扁平 Change 会压缩到 `.devora/changes/history/`，模块 Change 则进入 `.devora/changes/history/<module>/`。每个 Change 只指定一个归属模块；其他受影响模块记录在 `change.md` 中，避免重复或继续嵌套目录。可长期复用的结论应回写到 `context/` 或 `skills/`，而不是无限堆积在活动目录。

高级用户和 Agent 可使用确定性 CLI：

```bash
devora status --json
devora change start order-cancel --json
devora change start release-audit --profile validation-only \
  --exclude src --type security --json
devora change start payment-refund --module payments --scope payments \
  --skill payment-change --allow services/payments \
  --exclude services/auth --type api --type database --json
devora change ensure --tasks --evidence --json
devora change setup design --json
devora change complete design --json
devora change expand --reason "新增退款行为" \
  --scope refunds --allow services/refunds --json
devora change audit --json
devora change validate refund-boundary --result passed \
  --execution automatic --target services/payments/refund.py \
  --evidence "边界测试通过" --json
devora quality gate --json
devora change close --result completed --json
```

每个 Change 都有一个标准 profile。`implementation` 是默认模式，只允许在授权范围内修改业务文件；`validation-only` 执行项目质量矩阵，但不允许修改业务文件；`governance-only` 记录治理工作，不额外生成实施型检查。两个只读 profile 始终进入受控流程，确保发现项必须经过明确 Review。

Design、Build、Review 对普通实施任务仍是按风险启用的受控流程，对只读 profile 则是标准路径。完成 Build 只表示计划工作或验证执行已经结束，不代表发布门禁通过。失败或阻塞的验证可以进入 Review 并记录为 `changes_required` 或 `blocked`，但不能被批准。
执行中授权范围或风险上升时，`change expand` 可以增加 scope、Skill、允许/保护路径和高风险产物，但不会替换最初基线。

### 多源需求

真实需求可以同时包含对话、本地 PRD、目录、在线链接、UI 图片或设计稿、工单和 API 资料。连接的 Agent 负责读取这些输入；Devora 只在现有 Change 中登记重要来源和统一需求基线，不增加新的项目目录。仅依赖简单用户描述的小任务保持默认的 `not_required` 基线。

```bash
devora change source record refund-prd --kind url \
  --location https://example.com/prd/refund --status read \
  --revision v3 --summary "退款允许时间为 30 分钟" --json
devora change source record refund-ui --kind image \
  --location requirements/refund.png --status read \
  --summary "订单详情页提供退款入口" --json
devora change requirement clarify refund-window --kind conflict \
  --source refund-prd --source refund-ui \
  --summary "两个来源表达了不同的退款时限" \
  --impact "这会改变资产操作和按钮可用性" --json
devora change requirement resolve refund-window \
  --resolution "采用 PRD 的 30 分钟限制" --actor product-owner --json
devora change requirement confirm \
  --summary "已支付订单在 30 分钟内可以退款" \
  --acceptance "超过 30 分钟后接口拒绝退款" \
  --actor product-owner --json
```

本地文件和目录会自动生成内容指纹；远程资料可以记录可观察到的版本和 SHA-256 快照摘要。待读取、无法访问且未明确接受限制、存在未解决的重要冲突或本地内容发生漂移的来源，会阻止 Design 完成、进入 Build 和发布。已经确认的重要来源被更新后，相关阶段和验证证据会失效，Agent 必须重新整理并确认需求。版本化契约源是一个有边界的例外：生产端与消费端确认契约并进入 Build 后，Devora 会把授权的契约实现修改识别为预期变化，避免状态机死锁；Build 前的漂移仍然会被阻止。

## 质量控制

质量是覆盖现有项目、Skill 和 Change 的控制面，不会再创建一套 `.devora` 目录。只读、有边界的扫描会登记项目声明的 pytest/Jest/Vitest、Storybook、Playwright/Cypress、视觉和可访问性工具、OpenAPI/Pact、数据库迁移、依赖扫描、SAST/DAST 及基础设施规划能力：

```bash
devora quality scan --json
devora quality status --json
```

每个 Change 可以重复选择 `frontend`、`api`、`database`、`authorization`、`security`、`dependency`、`infrastructure` 和 `cross-repository` 等策略类型。Devora 会把类型策略、治理验证 ID 与 L1-L4 风险策略合并。安全 Change、依赖 Change，以及已发现依赖审计能力的 L3/L4 Change，都会强制要求 `dependency-vulnerability-audit`。缺失环境只能记录为 `blocked` 或 `not_run`；高风险任务不能因为普通单元测试通过就获得发布就绪。

`not_applicable` 是需要原因和证据的独立结果，只用于确实不相关的策略检查；风险、Control 或已发现依赖所要求的门禁不能用它绕过。验证的 `--target` 只描述只读覆盖范围，因此可以指向受保护源码；真实写入仍由独立范围审计约束。`.devora` 内保留的证据必须使用 `.json`、`.snapshot`、`.log`、`.txt` 等报告或快照扩展名，避免宿主 lint/build 工具把临时证据当成源码发现。

验证证据明确区分 `automatic`、`manual` 和 `external`，并可以记录工具或审核人、检查的代码范围、关联的治理风险与 Control，以及本地报告或外部地址：

```bash
devora change validate static-security-analysis --result passed \
  --execution external --provider codeql \
  --target services/auth/policy.py \
  --risk authorization/admin-boundary \
  --control authorization/deny-fixture \
  --artifact reports/codeql.sarif \
  --evidence "授权范围内没有高危发现" --json
```

对于本地自动检查，`quality run` 会以无 shell 方式执行单条命令，应用超时限制，记录退出状态，并把完整的标准输出和错误输出保留到当前 Change 的 `evidence/executions/`：

```bash
devora quality run unit-regression \
  --command "python -m pytest tests/payments -q" \
  --timeout 600 --provider pytest --environment devcontainer \
  --target services/payments --fail-on-result --json
```

命令无法启动或超时会记录为 `blocked`，其他非零退出默认记录为 `failed`；只有项目证据确认属于环境问题时才使用 `--nonzero-result blocked`。执行器不会使用 shell、不会根据输出文字猜测成功，也不会把“发现了能力”或“环境可用”当作测试通过。

`devora quality gate` 会重新执行实际文件范围审计，并在 Change 原有的 `evidence/` 中生成 JSON 和 Markdown 发布准入摘要。准入状态区分待完成、阻塞、等待明确批准和就绪。

## 风险治理

Devora 同时区分：

- **技术风险**：数据写入、权限、基础设施、兼容性、并发、生产操作和回滚能力等。
- **业务风险**：支付和资产、隐私、定价、库存、用户权益、合规、审批和批量业务操作等。

当证据不足时，Agent 只针对会实质改变行为或控制条件的问题请求澄清。遗留代码不规范本身不会自动授权重构，已经确认的例外也可以作为项目背景保留。

治理从一次有边界的只读扫描开始，识别语言、manifest、命令、入口点、五类上下文来源候选、模块候选以及基于路径的技术/业务风险线索，同时排除 Devora 自身文件和常见依赖、构建目录。这些候选只用于引导 Agent 继续查看证据，不会自动升级成事实或模块边界。

Agent 会登记有证据的 Finding、冲突/依赖/替代关系、L1-L4 风险、所需 Control 和验证 ID。多轮澄清保存在有边界的 scope 中，确认结论写入受保护上下文而不覆盖团队内容。project/module/focused profile 约束覆盖范围；未解决的知识关系或缺少 Control 的高风险会阻止完成，已确认未知或不可用控制形成 `limited`。完成治理前还会比较启动快照，保证只读治理不会悄悄吸收业务代码修改。Change 绑定的 scope 重新打开后会暂停研发，并使相关 Skill 变为 stale。

```bash
devora govern scan --json
devora govern status --json
devora govern start order-refund --profile focused --json
devora govern observe order-refund refund-threshold \
  --category business_risk \
  --statement "代码中没有退款审批阈值" \
  --evidence src/payments/refund.py --target risks \
  --risk-level L4 --validation refund-boundary --json
devora govern record order-refund refund-threshold \
  --category business_risk \
  --finding refund-threshold \
  --observation "代码中没有已确认的退款阈值" \
  --question "多大金额需要人工审批？" \
  --impact "错误阈值可能导致资产未经审批转出"
devora govern resolve order-refund refund-threshold \
  --outcome rule --answer "500 元及以上需要人工审批"
devora govern control order-refund manual-approval \
  --finding refund-threshold --kind approve \
  --statement "500 元及以上退款需要财务审批" --mandatory
devora govern complete order-refund --json
```

## 持续治理与企业策略

治理 scope 完成时会封存本地证据指纹。后续 `devora govern drift` 会区分支撑结论的代码、配置或文档是否变化；受影响 scope 会阻塞对应 Change，依赖它的 Skill 也会变为 stale，直到重新治理。测试能力结构单独比较，不会把普通业务代码改动误判为测试能力变化。

公司默认策略和强制策略以结构化状态维护，并写入现有 `context/rules.md` 的受保护区块，不覆盖团队人工备注。Change 启动时冻结当时适用的策略版本及已批准例外；规则更新或例外过期会显式阻塞发布。经过审查的项目内 JSON 文件可以作为团队共享、带版本的策略来源：

```bash
devora govern drift --json
devora govern policy payment-approval \
  --statement "资产变动需要财务审批" \
  --enforcement mandatory --scope module:payments \
  --validation finance-approval --risk-level L4 --no-exceptions --json
devora govern policy-sync company-baseline --file config/devora-policies.json --json
devora govern exception legacy-window --policy compatibility-default \
  --scope path:services/legacy --reason "迁移窗口" \
  --approver platform-owner --expires-at 2026-12-31T23:59:59+08:00 --json
devora change policy-refresh --reason "采用已批准的策略版本" --json
```

跨仓库研发仍只使用现有的可选 handoff：先登记仓库，再把带版本的生产者/消费者契约写入活动 Change。`cross-repository` Change 在契约缺失或仍为 proposed 时不能发布。事故和 Review 反馈只会重开明确指定的治理 scope、使明确指定的 Skill 陈旧。`devora govern coverage` 汇总治理、Skill、测试能力、策略、例外、契约和未关闭反馈的新鲜度。

```bash
devora govern repository orders-api --location ../orders --role producer --json
devora govern repository checkout-web --location ../checkout --role consumer --json
devora change contract order-created --producer orders-api \
  --consumer checkout-web --kind event --version 2.0.0 \
  --source contracts/order-created.json --json
devora change contract-status order-created --status confirmed \
  --evidence "生产者和消费者已批准 v2" --actor platform-review --json
devora govern feedback refund-incident --kind incident --severity L4 \
  --summary "退款审批被绕过" --evidence INC-42 \
  --scope payments --skill payment-change \
  --action "重新治理审批边界" --json
devora govern coverage --json
```

## 项目健康检查与试点验收

`devora doctor` 提供有边界、只读的项目健康检查。standard profile 用于日常提示，不会修改治理状态；pilot profile 会更严格，要求治理结论仍然有效、质量基线完整、项目 Skill 已激活、生命周期状态干净、没有未完成 Change、Agent 适配器完整，并且至少完成过一次有代表性的 Change 闭环。

```bash
devora doctor . --json
devora doctor . --profile pilot --report reports/devora-pilot.md --json
devora doctor . --profile pilot --fail-on-issues --json
```

生命周期对象通过显式操作关闭，不会直接覆盖或删除原始记录：

```bash
devora govern policy-status review-default --status retired \
  --reason "已迁移到公司基线" --actor platform-owner --json
devora govern exception-revoke legacy-window \
  --reason "迁移已经完成" --actor platform-owner --json
devora govern feedback-status refund-incident --status addressed \
  --evidence "整改评审已通过" --actor incident-owner --json
devora change contract-status order-created --status confirmed \
  --evidence "生产者和消费者已批准 v2" --actor platform-review --json
```

这些命令主要供 Agent 确定性记录状态；正常使用仍然只需要 `$devora`。

## 支持的集成

| Coding Agent | 集成名称 | 主入口 |
|---|---|---|
| Codex | `codex` | `$devora` |
| Claude Code | `claude` | `/devora` |
| OpenCode | `opencode` | `/devora` |
| Cursor | `cursor` | `/devora` |
| 通用 Markdown Agent | `generic` | `/devora` |

```bash
devora integrations
devora integration use claude .
devora integration upgrade .
devora integration uninstall claude .
```

## 本地开发

```bash
uv sync --extra test
uv run pytest
uvx ruff format --check src tests scripts/ci
uvx ruff check src tests scripts/ci
```

相关文档：

- [v2 架构说明](docs/architecture.md)
- [v2 开发计划](docs/v2-development-plan.md)
- [v2 状态 JSON Schema](docs/schema/devora-state.schema.json)
- [M4 Alpha 验收映射](docs/m4-alpha-validation.md)
- [M5 Beta 验收映射](docs/m5-beta-validation.md)
- [M6 RC 验收映射](docs/m6-rc-validation.md)
- [RC2 硬化验收映射](docs/rc2-hardening-validation.md)
- [RC3 多源需求验收映射](docs/rc3-requirements-validation.md)
- [更新记录](CHANGELOG.md)

Devora 当前处于 Release Candidate 阶段，v2 企业治理体验仍会继续迭代。

## 许可证

Devora 基于 [Apache License 2.0](LICENSE) 开源。
