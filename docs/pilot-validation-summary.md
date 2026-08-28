# Devora 多项目试点验证总结

日期：2026-08-28

> 后续状态：本报告识别的四项 P0 已完成实现，并由精简 Java、Python、前端 fixture 固化为发布前回归。下一轮真实多仓库及 PRD + UI 图 + API 文档验证暂缓，待本轮回归稳定后再讨论。

## 结论

Devora 的核心体系已在三个不同技术栈的真实项目中完成验证：

- Java / Spring Boot REST
- Python / FastAPI / SQLAlchemy / Alembic
- TypeScript / React / Vite / Express

验证结果支持以下判断：

1. “项目治理 → Skill 构建或复用 → 模块化 Change → 原生质量与安全验证 → 风险复核 → 发布门禁”主链路可运行。
2. Devora 能区分代码风险与业务风险，也能区分“验证执行完成”和“项目可以发布”。
3. 全绿项目可以推进到人工批准；存在真实风险的项目可以被门禁阻止。
4. 当前适合受控内部试点和继续迭代，还不应宣称已达到企业级生产成熟度。工作流失败状态、依赖安全门禁和证据隔离仍有 P0 缺口。

## 项目结果矩阵

| 项目 | 上游快照 | 治理与 Change | 原生验证 | 运行时与安全 | 最终门禁 |
| --- | --- | --- | --- | --- | --- |
| Spring PetClinic REST | `698bd832`，2026-08-01 | `clinic-api/java-rest-pilot-validation`，L3，源码只读 | Maven `237/237` | 真实 Owner CRUD、H2 恢复、Basic Auth 401；ZAP 37 URL；Semgrep 与 SpotBugs | `awaiting_approval` |
| FastAPI Players | `f9b2a697`，2026-07-27 | `players-api/python-fastapi-pilot-validation`，L3，项目 Skill 激活 | pytest `25/25`，覆盖率 98%，Flake8/Black | Alembic 往返、26 条种子数据、CRUD/缓存；ZAP 7 URL；Semgrep 0 finding | `awaiting_approval` |
| React 2026 Boilerplate | `cf58b493`，2026-07-15 | `web-foundation/react-fullstack-pilot-validation`，L3，复用上游 Skill | Vitest `69/69`，Playwright `25/25`，ESLint/type-check/OpenAPI drift 通过 | 深度认证/CSRF/Cookie/加密偏好；Semgrep 0 finding；ZAP Spider 17 + OpenAPI 6 URL | `blocked` |

三个试点仓库最终均只有 `.agents/` 与 `.devora/` 新增，受保护的业务源码、契约、依赖清单和迁移没有差异。

## 各项目发现

### Java / Spring Boot

- OpenAPI 接受 1–20 位电话，而实体校验要求恰好 10 位；11 位电话请求返回 500。
- SpotBugs 报告 71 项基线质量告警，需要区分框架噪声、生成代码和真实并发风险。
- ZAP Path Traversal High 经定向载荷、源码和响应三方复核确认是误报。
- Devora 成功验证了数据库恢复、无认证与 Basic Auth 两种运行模式及高风险人工门禁。

### Python / FastAPI

- 原生质量、迁移往返、真实 API、自然键负例和缓存失效全部通过。
- 写接口没有认证授权，作为 L3 部署边界风险保留。
- 响应缺少 `X-Content-Type-Options`，作为 L2 HTTP 加固反馈保留。
- ZAP 两个 High 分别来自有状态 CRUD 与自然键冲突，经独立复现确认为误报；原始失败证据未删除。
- 用 `skill-creator` 生成的项目 Skill 完成三场景验证并激活。

### TypeScript / React / Express

- 原生 69 个单测和 25 个 E2E 全部通过，但视觉、可访问性和依赖检查仍正确阻止发布。
- production 依赖审计发现 2 个 High：直接 `react-router` 的 RSC CSRF 公告，以及 `express-rate-limit` 引入的 `ip-address` 信任边界公告；两者都有修复版本，需独立升级与适用性复核。
- 深色产品页普通文本对比度为 2.57:1，低于 WCAG AA 4.5:1。
- 阿拉伯语 RTL 已生效，但认证后产品页标题、说明和按钮仍为英文；现有 i18n E2E 的覆盖范围不足。
- `npm run build` 的实际基线错误比 `AGENTS.md` 记录多出 Helmet namespace 与 Vitest 配置两类，说明仅依赖文档声明不足以建立可靠基线。
- 上游 `api-first` Skill 被直接安装、验证并激活；`hidden-admin-auth` 因未执行凭据迁移保持 pending，未被错误标记为可用。

## 已验证的 Devora 能力

### 1. 治理模式

- 三个项目均形成 product、architecture、engineering、rules、risks/decisions 上下文。
- 能将未鉴权写面、数据库污染、业务自然键、认证会话、持久偏好、国际化和可访问性归入不同风险类型。
- 风险控制可以继承为 Change 的必需验证，并将测试证据回写为 verified。
- Review/incident feedback 能保留新发现，而不是直接要求修改上游项目。

### 2. 模块化 Change

- Change 路径按 `module/change-name` 组织，分别落在 `clinic-api`、`players-api`、`web-foundation`。
- 允许路径、保护路径、基线和风险等级能约束只读试点。
- 三个仓库最终均无受保护源码差异，范围审计有效。

### 3. Skill 构建与复用

- 可以从治理上下文生成窄范围项目 Skill。
- 可以安装并记录现有项目 Skill 的来源和固定 revision。
- Skill 不是“文件存在即激活”，必须完成依赖和场景验证；未执行的安全迁移 Skill 能保持 pending。

### 4. 质量与安全证据

- 能直接运行 Maven、pytest、Flake8、Black、ESLint、TypeScript、Vitest 和 Playwright 等项目原生命令。
- 能保留命令、环境、provider、风险、控制和报告引用。
- 支持数据库恢复、真实 API、浏览器状态、截图、Semgrep、npm audit 与 ZAP。
- 支持扫描器告警的定向复现和人工裁定，同时保留原始失败。

### 5. 门禁行为

- Java、Python 自动验证完成后只等待显式人工批准。
- 前端项目即使 69 + 25 项自动测试全绿，仍因真实可访问性、视觉和风险复核失败保持 blocked。
- 说明门禁没有把“测试通过”等同于“可发布”。

## Devora 加强项

### P0：进入更大范围试点前

#### 1. 修复失败验证的工作流死锁

当前必需验证失败时，`complete build` 拒绝执行；Review 又要求 Build 已完成，因此无法把 Change 正式推进到 `changes_required` 或 `blocked`。

建议：

- 将“工作执行完成”和“发布质量通过”拆成两个状态。
- 允许 `complete build --result passed|failed|blocked`，或允许带失败验证进入 Review。
- 失败验证进入 Review 后，只允许 `changes_required` / `blocked`，禁止 `approved`。

#### 2. 将依赖漏洞审计纳入安全类型必需门禁

前端质量扫描已识别 `dependency` capability，但 `frontend + api + security` Change 没有自动要求依赖漏洞验证；9 个漏洞和 2 个 production High 只能作为 optional 结果，再由人工风险复核兜底。

建议：

- 增加标准 validation `dependency-vulnerability-audit`。
- `security`、依赖变更或具有 lockfile 的 L3/L4 Change 默认要求执行。
- 支持 production/dev 分层、严重度阈值、适用性裁定、豁免到期时间和修复版本。

#### 3. 增加 validation-only / N/A 语义

只读试点没有业务实现，但 change type 策略会生成大量“变更型”验证；Java 试点还发现受保护源码不能作为 read-only validation target。

建议：

- Change 显式区分 `implementation`、`validation-only`、`governance-only`。
- 支持带原因和证据的 `not_applicable`，不可用与不适用分开。
- `--target` 仅作为验证覆盖元数据时，不应被允许路径/保护路径阻止。

#### 4. 隔离证据与宿主工程发现规则

前端 OpenAPI 临时证据最初使用 `.ts` 扩展，宿主 ESLint 扫描 `.devora/evidence` 后导致原生 CI 失败；改为无源码扩展快照后恢复。

建议：

- Devora evidence 默认使用 `.snapshot`、JSON、日志等非源码扩展。
- 初始化时为已识别的 lint/build/test 工具生成最小 ignore 适配，或把可执行临时产物放入项目外缓存。
- quality runner 在执行后检查“验证证据是否污染下一项验证”。

### P1：提高治理准确性和使用体验

#### 5. 自动建立“实测基线”，不要只信项目文档

前端项目文档只记录一种 build 错误，实测共有三类。Python 依赖安装还曾因本机镜像配置重写 lockfile，后续必须恢复。

建议：

- 初始化时可选运行无副作用的 lint/type/build/test baseline，并保存结构化错误指纹。
- Change 验证对比“新增、消失、保持”的错误，而不是只看退出码。
- 包管理器默认使用 frozen/locked 模式，并在前后自动核对 lockfile。

#### 6. 结构化安全告警裁定

当前可以覆盖失败结果，但 false positive 复核主要依赖自由文本。

建议：

- 为每个外部 finding 保存稳定 ID、原始严重度、置信度、请求/响应、源码位置、复现步骤、裁定和到期时间。
- 只有复现证据和裁定齐全时才允许从 failed 转为 passed-with-residual-risk。
- 后续扫描应自动检测同一裁定是否仍适用。

#### 7. 内建前端视觉与可访问性验证

原生 Playwright 全绿仍漏掉 2.57:1 对比度和认证后页面局部国际化。

建议：

- 提供标准 screenshot、WCAG contrast、axe、键盘导航和响应式 viewport profile。
- 治理中的 i18n/RTL/关键用户旅程自动生成覆盖矩阵，区分公共页和认证后页面。
- 支持截图基线、人工复核状态和设计来源关联。

#### 8. 降低治理反馈对 Skill/Change 的无关失效

控制状态或证据更新会使依赖 Skill stale；Change 扩展 Skill 后还会重新回到 Design。证据回写不应总被视为语义变化。

建议：

- 为治理内容计算 semantic digest 与 evidence/status digest。
- 仅相关规则、结论或控制语义变化时使 Skill stale。
- 纯证据补充和 verified 状态更新不重置已完成 Design。

#### 9. 改善长运行服务与日志管理

运行时 SQL/服务器日志可能非常大，停止服务时终端输出会淹没关键证据。

建议：

- runner 原生支持后台服务生命周期、健康检查、结构化日志文件和尾部摘要。
- 自动清理端口与子进程，并在 Change 结束时证明服务已停止。

### P2：形成企业级扩展能力

#### 10. 跨项目汇总命令

增加类似 `devora pilot report` / `devora portfolio status` 的机器可读矩阵，自动汇总：

- 项目与 revision
- 治理 readiness 和风险等级
- Skill active/stale/pending
- 必需/可选验证结果
- 残余风险、反馈和门禁决定

#### 11. Skill 来源治理

- 支持本地、注册表和 Git 仓库发现，固定 revision、许可证、维护状态和供应链扫描。
- 安装不等于激活；保留当前场景验证原则。
- 支持组织批准列表和项目覆盖层，避免把网络 Skill 直接当作可信代码执行。

#### 12. 扩展验证矩阵

本轮尚未覆盖：

- 多仓库 producer/consumer contract 与 handoff
- 企业 Policy 同步、例外到期与撤销
- PRD 链接、设计图、产品文档等多源需求的端到端真实接入
- PostgreSQL/MySQL、消息队列、云服务和外部身份提供商
- Windows/Linux 跨平台、多人并发 Change、CI 远端执行
- 大型 monorepo 的模块发现、增量扫描和性能

这些应成为下一轮 beta 验证，而不是由三个本地单仓库试点外推为已完成。

## 建议的下一阶段

1. 先修复四个 P0，尤其是失败验证到 Review 的状态机死锁和依赖漏洞必需门禁。
2. 为三种 Change 模式建立标准 profile：implementation、validation-only、governance-only。
3. 把本轮三个项目固化为可重复的回归夹具或精简 fixture，加入发布前 pilot smoke。
4. 下一轮选择一个真实多仓库业务项目，并接入 PRD + UI 图 + API 文档三类需求源，验证 Requirement、Contract 与 Handoff 全链路。

## 证据位置

- Java：`/Users/mac/ai/devora-pilots/spring-petclinic-rest/.devora/changes/clinic-api/java-rest-pilot-validation/`
- Python：`/Users/mac/ai/devora-pilots/python-samples-fastapi-restful/.devora/changes/players-api/python-fastapi-pilot-validation/`
- Frontend：`/Users/mac/ai/devora-pilots/react-2026-boilerplate/.devora/changes/web-foundation/react-fullstack-pilot-validation/`

Devora 自身最终回归：108 个 pytest 全部通过，Ruff 全部通过。
