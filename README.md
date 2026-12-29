# 校园资源服务平台

[202 教室审批交接演示](docs/tasks/D-ID-RBAC.md#rbac-06-手动验收)使用独立入口 `uv run --locked python -m tests.rbac_demo`，请先关闭占用相同端口的常规演示。

[课程演示启动与验收记录](docs/tasks/DELIVERY.md) · 运行 `uv run --locked python -m tests.course_demo` 可启动四个本地服务，使用独立临时库和合成账号。五个板块共用校园登录。课程演示从当天北京时间 08:00 暂停开始，网页顶部用终端打印的独立口令调时，详见[时间控制与登录演示](docs/tasks/DELIVERY.md#第-19-次时间控制与统一登录)。M1、D、M2 已完成整室占用与停用联调。本分支已验证 M3 统一登录和 [D18/D19 本地邮件](docs/tasks/D-MAIL-AUDIT.md)，已用浏览器从选房、选座走通报修提交和详情查询。外部邮件收件仍待验证。

六人协作的《软件过程管理与工程伦理》课程实践项目（PJ）。以自习座位预约为核心，连接校园空间申请与物业维护，提升资源利用率，并形成可审查的人机协作、测试、发布和伦理实践证据。

需求依据：[课程任务书及附件 1](docs/reference/Pj-任务书.pdf)（2026-10-08，共 6 页）。课程重视规划、验证与可交付过程；自然语言业务代理是附加项，不替代主功能和工程化要求。

## 开始开发先读

先阅读[AI操作规则](AGENTS.md)、[当前共同规则](CURRENT.md)和[变更记录](CHANGELOG.md)，再按CURRENT中的模块入口查requirements、contracts、ADR和验收。`main`是全组当前版本；分支中的新规则须经过规定审核并合并main才生效，个人决定、较新日期或AI声明不能代替审核合并。

本次首次建立协作入口时，上一轮业务文档仍有未提交、未合并内容。以下业务说明与CURRENT中的拟纳入主线规则，须连同对应需求、接口、ADR完成审核，不能仅合并摘要便宣称全组已采用。规则生效也不等于功能已经实现。

## 当前状态

czr 分支 [D-ID](docs/tasks/D-ID.md) 和 [M2-FLOW](docs/tasks/M2-FLOW.md)准备了 D 账号及授权、M2 整室申请审批、页面和独立 SQLite 迁移。任务记录说明实际检查和仍缺的 D 资源、邮件、审计联调。以下条目保留原阶段状态。

D-DATA 本轮增加 D03～D05 的真实 SQLite 查询和接口处理；M2 身份尚未实现，正式入口拒绝未核实身份。可按[查询检查说明](docs/tasks/D-DATA-query.md)亲自通过 HTTP 检查九室、450 席和插座筛选；该隔离检查仅身份使用测试替身，不代表真实登录联调完成。REPAIR 用途筛选仍需明确含义，未擅自决定。

2026-12-08 INIT-003分支已增加D独立SQLite资料库、版本迁移、显式演示初始化及网络health/ready；详见[共同基础](docs/tasks/INIT-003-common-foundation.md)。尚未提供D业务查询/身份/占用/邮件。以下M3进展保留，不能再将全仓库描述成无数据库实现。

已初始化 Python 3.12 + uv 统一后端环境、M1/M2/M3 最小 FastAPI 入口、健康检查、pytest 与 Ruff，以及 Windows/Ubuntu 双平台基础 CI 配置。[M3 已实现 M301～M318](backend/modules/m3/README.md)，含本地 SQLite 迁移和接口测试，指定教室报修、派单、验收和恢复已通过真实 D 联调。[M3 前端](frontend/README.md) 已接入报修提交、本人记录、取消、调度、维修、验收及评价，支持从派单到完工、独立验收、资源恢复和报修人评分。F06 提供座位和整室的[只读资源查询入口](frontend/README.md#m3-f06-预约页面维修提示)，第 12 次已用真实 M103/M202 验证资源查询。[M1 已接入真实 D 查询、预约创建和结果恢复](docs/tasks/M1-CORE.md)，[座位预约导航与登录](frontend/README.md#座位预约导航)复用 D 身份。验证证据见 [INIT-002 任务记录](docs/tasks/INIT-002-dev-environment.md)，Ubuntu CI 是否通过以 GitHub Actions 实际运行结果为准。AI 变更待人工验收。


已整理 [统一接口契约草案](contracts/README.md)：先评审接口清单和未决问题，再阅读 D/M1/M2/M3 OpenAPI、跨模块协议、示例及需求追踪。当前为 `0.4.0-draft`（2026-12-04业务决定及公共分工同步），待提供方与调用方共同评审；静态校验不代表业务实现、真实集成或接口冻结。


## 功能范围

| 模块 | 计划职责 |
| --- | --- |
| M1 自习座位预约 | 条件搜索、整点小时预约（单次默认最多4小时、上限管理员可调，无每日累计额度）、签到、提醒、违约、历史复用与运营查询 |
| M2 整教室预约与审批 | 按校园日期提前第3～7天申请、两级审批、使用日前一天22:00前完成终审及D占用确认、超时安全清理 |
| M3 物业报修工单 | 故障上报、派单、维修中、超时升级、完工验收与评价、维修下架写回 |
| D 公共层 | RBAC、主数据、统一资源占用/限制与原子冲突裁决、可用性查询、通知、操作审计 |

当前业务见[2026-12-04决定与课程对照](docs/decisions/decisions-2026-12-04.md)：九间校管公共室全校学生可约，无院系限制；管理员可立即启停并取消受影响预约不计个人违约。默认开放07:00～22:00可改，M1默认4小时上限可改且只影响新预约；09:15即09:00预约签到截止。邮件单渠道、发送前复查；历史再约和管理员教室座位预约查询本期完成，无人数统计。一般故障免责/人工更正延期，可信维修历史晚到自动撤销误记本期保留。新增注销教室座位等课程管理延期但最终交付前补齐；演示数据不是真实学校信息。

## 技术与架构

后端工具为Python 3.12、uv 0.13.1、FastAPI、pytest、Ruff，依赖见uv.lock。统一采用SQLite，各模块独立文件，保留M3实现；PostgreSQL旧规划由[ADR-0006](docs/adr/0006-sqlite-foundation-and-runtime.md)替代。Windows开发、Ubuntu为目标，CI覆盖双平台；前端Vue/TypeScript由frontend/package-lock.json锁定。Docker及云发布尚未落地。

根目录单一 `pyproject.toml`、`uv.lock` 和 `.venv` 管理后端依赖，开发依赖归入 `dev` 组，不将每个领域目录包装为独立发布包。依据与备选见 [ADR-0002](docs/adr/0002-python-environment-and-ci.md)（待团队评审）。

## 本地开发与基础验证

学生登录 `/#/seats` 默认进入[找座位与可用时间轴](frontend/README.md#学生找座位)，可[提交预约、核实进度与取消](frontend/README.md#学生预约与取消)，也可[签到、提前结束、历史再约和查看自动更正](frontend/README.md#学生签到与历史)。[第 9 次历史再约、资格和管理员查询](docs/tasks/M1-CORE.md#第-9-次) 从座位预约导航进入，管理人员可[按教室和座位逐日核对资源状态](frontend/README.md#管理员预约查询与资源状态)，[第 11 次停用回执与维修纠错](docs/tasks/M1-CORE.md#第-11-次) 需要升级 M1 独立库至 m1_005。在 D 和 M1 配置相同的 `D_M1_SERVICE_TOKEN`，与 `M1_D_SERVICE_TOKEN` 分开。D 用 `M1_BASE_URL` 回调，M1 用 `D_BASE_URL` 核实。使用 M1 前先按 [M1-CORE](docs/tasks/M1-CORE.md) 配置服务凭据，执行 `uv run --locked python -m backend.modules.m1.migrate --env-file .env.development`。

D17/D35 已提供[教室每日码展示与在线核验](docs/tasks/D-CODE.md)。已有开发库先执行下方迁移至 d_007。核验通过不会修改 M1 预约。管理人员可使用[教室配置与签到码页面](frontend/README.md#管理员配置与签到码)，停用进度限于提交时的回执。

### INIT-003：统一配置、D初始化和启动

准备下述uv环境后，复制根`.env.example`为忽略的`.env.development`。仅含合成开发配置，没有真实密码或令牌；已有进程环境优先。

```text
uv sync --locked --dev
uv run --locked python -m database.migrate --env-file .env.development
uv run --locked python -m database.seed_demo --env-file .env.development
uv run --locked python -m backend.runtime d --env-file .env.development
```

分别在其他终端运行`backend.runtime m1`、`backend.runtime m2`、`backend.runtime m3`，同样带`--env-file .env.development`。默认端口D/M1/M2/M3为8000/8001/8002/8003，可配置。M3业务库仍按其原说明显式迁移，D工具不代跑M3，不创建M1/M2文件。

访问D的`http://127.0.0.1:8000/health`只检查进程，`/ready`只检查D资料库及迁移；缺库/迁移返回503且不自动建库。迁移完整但未导入演示数据也可ready，不代表业务可用。所有服务启动均不会自动迁移或导入D演示数据，production拒绝本期维护命令。

演示初始化应有九室450席180插座，重复执行不覆盖已有配置；失败整批回滚。开发测试及生产路径分开，SQLite必须本地持久磁盘，不放网络共享盘。更多变量、错误和原入口兼容说明见[运行配置](backend/runtime/README.md)，测试证据见[INIT-003](docs/tasks/INIT-003-common-foundation.md)。下面的原有入口可继续使用，原健康语义不变。

以下命令均在仓库根目录执行。Windows PowerShell 与 Ubuntu shell 使用相同的 uv 命令，无需激活虚拟环境或设置 `PYTHONPATH`。

先按 [uv 官方安装说明](https://docs.astral.sh/uv/getting-started/installation/)安装 uv 0.13.1。Windows 已有 Python 和 pip 时可执行 `py -m pip install uv==0.13.1`，安装后确认 `uv --version`。项目所需 Python 由 uv 安装，不要求系统默认版本已为 3.12。

```text
uv python install 3.12
uv sync --locked --dev
uv run --locked python --version
```

VS Code 打开仓库根目录，安装 Microsoft Python 扩展，通过“Python: Select Interpreter”选择根目录 `.venv`：Windows 为 `.venv/Scripts/python.exe`，Ubuntu 为 `.venv/bin/python`。不将本机绝对路径写入共享配置。

拉取依赖变更后执行 `uv sync --locked --dev`。新增或升级依赖时显式更新配置与锁文件，并将两者一起交付评审：

```text
uv add <依赖名>
uv add --dev <开发依赖名>
uv lock --upgrade-package <依赖名>
uv sync --locked --dev
```

本地与两个 CI 平台使用相同检查：

```text
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked pytest
```

修正格式使用 `uv run --locked ruff format .`，随后检查差异。pytest 通过 importlib 模式收集同名模块测试，路径配置集中在 `pyproject.toml`。

在三个终端中分别启动应用（端口仅为本地开发约定）：

```text
uv run --locked uvicorn backend.modules.m1.main:app --reload --port 8001
uv run --locked uvicorn backend.modules.m2.main:app --reload --port 8002
uv run --locked uvicorn backend.modules.m3.main:app --reload --port 8003
```

分别访问 `http://127.0.0.1:8001/health`、`http://127.0.0.1:8002/health`、`http://127.0.0.1:8003/health`，应返回HTTP 200和`{"status":"ok"}`。约定见[health契约](contracts/health.md)。Ctrl+C停止。原M1/M2健康入口不依赖业务库；M3及新增D按各自配置运行，统一启动命令需要显式配置。真实密钥不进入仓库。

基础 CI 在所有 PR 及 `main` Push 时运行，使用 Windows/Ubuntu 矩阵、同一 `.python-version`、固定 uv 版本和 `uv.lock`，依次同步依赖、检查代码与格式、运行 pytest。GitHub 分支保护还需将两个矩阵检查设为必需并要求人工评审；当前未核实远程保护设置。

采用 Monorepo，前后端分离，后端按 M1/M2/M3/D 组织。模块目录不等于已经确定的微服务。跨模块业务通过公开网络 API 交互，禁止访问其他模块内部服务或数据表，以支持任务书要求的真实网络调用演示。进程数量、路由/网关、数据库物理隔离及一致性方案待 ADR 确认。

按 [需求确认文件](docs/decisions/requirements_confirm.md) 和 2026-11-29 同步授权，D 是资源占用、限制、冲突裁决与可用性的唯一权威；M1/M2/M3 保存各自业务状态、历史和操作恢复记录，只能向 D 提出资源操作请求。M1 全面取消每日累计额度。变更见 [ADR-0003](docs/adr/0003-unified-resource-ownership.md)，正式共同评审记录待补，D主要实现分工见ADR-0005。

| 链路 | 要求 |
| --- | --- |
| M3 → D → M1/M2 | 普通维修仅提示；紧急停用先由 D 阻断，再协调业务取消；验收及安全恢复后请求 D 仅解除本工单来源 |
| M2 → D | 终审后请求整室占用，D 原子检查与座位等共享冲突；合法撤销仅释放本申请，未占用的驳回/超时不执行释放 |
| M1 → D；D 来源追溯 | M1 请求个人占用/释放，D 保存所有资源来源和结果，业务模块各保留自身记录与结果引用 |

恢复或回滚只撤销对应来源的限制，再计算可用性，不能覆盖其他工单、教室占用或个人预约。冲突、重复请求、失败重试、顺序和补偿先写入[契约](contracts/README.md)，再实现。

`plugins/` 为附加自然语言业务代理保留独立安装、配置、调用与交付空间。任务书建议接入 DeepSeek Harness（DSH）；本次不选定 SDK、协议或框架。插件只调用公开 API，沿用权限/审计，不直连业务库、不复制业务逻辑，未来将构建、安装、配置、调用验证和部署纳入 CI/CD。

## 当前目录

以下展示主要目录；另有根目录 `pyproject.toml`、`uv.lock`、`.python-version` 和 `.github/workflows/ci.yml`，M1/M2/M3 各有 `main.py` 和 `tests/test_health.py`。

```text
.
├── README.md
├── AGENTS.md
├── .gitignore
├── .gitattributes
├── .github/README.md
├── frontend/README.md
├── backend/
│   ├── README.md
│   └── modules/
│       ├── m1/README.md
│       ├── m2/README.md
│       ├── m3/README.md
│       └── d/README.md
├── contracts/README.md
├── tests/README.md
├── database/
│   ├── migrations/README.md
│   └── seeds/README.md
├── ops/README.md
├── plugins/README.md
└── docs/
    ├── requirements/
    │   ├── README.md
    │   ├── integrated-requirements.md
    │   └── D/M1/M2/M3-requirements.md
    ├── tasks/                  # 开发计划、任务记录及手动检查
    ├── acceptance/             # 验收清单与课程追踪
    ├── decisions/              # 业务决定及确认记录
    ├── reference/Pj-任务书.pdf
    ├── archive/                # 历史答复快照
    ├── adr/
    │   ├── README.md
    │   └── 0001-repository-boundaries.md
    └── ethics/README.md
```

| 目录 | 职责 |
| --- | --- |
| frontend | Web 页面、功能分区及共享 UI 基础设施 |
| backend/modules | 四个领域的服务实现和模块内单元测试，D 不收容任意业务逻辑 |
| contracts | 公开 API、跨模块交互、错误与兼容性约定，后续加入可验证 OpenAPI 描述 |
| tests | 契约、真实跨模块集成、端到端与迁移验证，不重复模块内单元测试 |
| database/migrations、seeds | 有序版本化结构演进与幂等初始化数据，均标注所属模块 |
| ops | 后续容器、环境模板、华为云基础设施/部署脚本与发布回滚记录 |
| .github | Windows/Ubuntu 基础 CI；PR 模板和平台保护设置仍待完善 |
| plugins | 独立插件包及安装、配置、调用、构建/部署约定 |
| docs | [分类目录](docs/README.md)：requirements仅放总体与模块需求；tasks记录实现过程，acceptance存验收资料，decisions存业务决定，其余为参考、历史、架构和伦理资料 |

## 协作与版本管理

建议六人分为三个模块组，每组约两人认领 M1/M2/M3；前端、D、契约和发布责任由团队平衡分配。具体人员由组内安排；D主要实现组已由用户确定，分工及故障责任见ADR-0005，不伪造组员签字。

采用main共同主线和任务分支；具体分支、提交、PR及变更批准流程统一见下节，不另建重复协作指南。AI生成变更人工验收，冲突由人处理，未经授权不提交、推送或合并。实际远程保护配置需另行核实，不能用文档存在代替平台设置。

## Git 协作与提交规范

为保证六人协作开发过程清晰、可追踪、可审查，本项目统一使用功能分支开发、约定式提交（Conventional Commits）和 Pull Request（PR）评审机制。

### 1. 分支管理策略

项目采用简化的功能分支工作流：

- `main`为全组共同主分支，保存经过规定审核合并的规则、需求、契约和代码。其他分支相对main的变化在合并前不对全组生效。
- 每项独立开发任务从最新的 `main` 创建新分支。
- 开始前检查工作区和开发依据的main提交；由成员同步远端，AI未经相应授权不自动切分支或覆盖修改。未联网核实只能称本地main；现有分支与新main有差异时先核对受影响规则。
- 同一任务可以包含多个相关 Commit，不需要每次 Commit 都创建新分支。
- 开发完成后，将分支推送到 GitHub，通过 PR 申请合并到 `main`。
- PR 必须经过至少一名其他组员的人工评审，满足已配置的质量检查要求后才能合并。
- 涉及跨模块接口、公共层或数据库Schema的变更，须主要实现方及受影响模块共同审核；全组规则变更须覆盖M1/M2/M3负责人确认。具体审核记录真实可查，不能只由作者自己勾选清单代替。
- 不直接向 `main` 提交普通开发变更，不绕过 PR 评审。
- Git 合并冲突由组员人工处理，AI 可以辅助分析，但不得自行解决冲突或执行冲突合并。
- PR 合并后，可以删除已完成任务的远程分支。

推荐的开发流程：

```text
检查工作区，由成员同步最新main并记录依据
    ↓
创建任务分支
    ↓
若改变需求/公共接口/架构：先分析影响并取得相关批准
    ↓
开发并进行相关测试
    ↓
提交一个或多个 Commit
    ↓
推送任务分支至 GitHub
    ↓
创建 Pull Request
    ↓
人工代码评审 + 自动化检查
    ↓
合并到 main
    ↓
删除已合并的任务分支
```

### 2. 分支命名规范

统一采用以下格式：

```text
<type>/<task-id>-<short-description>
```

各字段含义：

- `type`：任务类型，使用小写英文前缀。
- `task-id`：任务编号，例如 `INIT-001`、`M1-001`、`M2-001`、`M3-001`、`D-001`。
- `short-description`：简短英文描述，使用小写字母及连字符 `-` 分隔单词。

分支类型原则上与 Commit 类型保持一致；一个任务涉及多种文件变更时，分支类型以主要任务目标为准。

示例：

```text
chore/INIT-001-project-setup
feat/M1-001-seat-reservation
feat/M2-001-room-approval
feat/M3-001-repair-order
feat/D-001-rbac
fix/M1-002-booking-conflict
docs/DOC-001-api-specification
test/M1-003-reservation-tests
ci/DEVOPS-001-github-actions
refactor/M2-002-approval-service
```

任务编号由团队统一管理，同一任务的分支、需求记录、PR 应使用一致的任务 ID。

### 3. Commit Message 规范

本项目采用 Conventional Commits（约定式提交）规范。

提交信息由 Summary（标题）和可选的 Description（正文）组成。

格式：

```text
<type>(<scope>): <中文简要描述>

<中文详细描述>
```

其中：

- `type`：必填，使用约定的英文类型前缀。
- `scope`：可选，表示影响的模块或范围，例如 `m1`、`m2`、`m3`、`d`、`frontend`、`backend`。
- 标题描述：必填，统一使用中文，简洁说明本次修改。
- 正文：可选，统一使用中文，说明修改内容、原因及必要的影响。
- 涉及具体任务时，应在 Commit 正文或关联 PR 中标注任务 ID。

#### Commit 类型

| 类型 | 使用场合 |
|---|---|
| `feat` | 新增功能或业务能力 |
| `fix` | 修复 Bug 或错误行为 |
| `docs` | 修改 README、AGENTS.md、需求文档、API 文档等 |
| `style` | 调整代码格式、缩进、空格等，不改变程序行为 |
| `refactor` | 重构代码结构，不新增功能或修复 Bug |
| `perf` | 优化程序性能 |
| `test` | 新增、修改或完善测试 |
| `build` | 修改依赖、构建系统、打包配置等 |
| `ci` | 修改 GitHub Actions 等持续集成和部署流水线 |
| `chore` | 项目初始化、日常维护及其他不属于上述类型的工程事务 |
| `revert` | 撤销先前的提交 |

以上是本项目约定使用的类型集合，并非 Conventional Commits 规范要求的唯一类型集合。

#### Commit 示例

**示例 1：初始化项目**

```text
chore: 初始化项目目录结构与开发规范
```

**示例 2：新增功能**

```text
feat(m1): 实现自习座位查询功能
```

**示例 3：修复问题**

```text
fix(m1): 修复重复预约导致的座位冲突
```

**示例 4：更新文档**

```text
docs: 补充 Git 分支与提交规范
```

**示例 5：新增测试**

```text
test(m3): 增加维修状态写回的集成测试
```

**示例 6：修改 CI/CD**

```text
ci: 添加 Pull Request 自动测试工作流
```

对于内容较多的提交，建议补充正文：

```text
feat(m1): 实现座位预约接口

- 增加座位预约的输入校验
- 检查预约时间段是否存在冲突
- 增加对应的单元测试

关联任务：M1-002
```

#### 破坏性变更

如果修改破坏了已有接口或兼容性，应明确标识 Breaking Change，并在 PR 中说明影响及迁移方案。

示例：

```text
feat(m1)!: 调整座位预约接口的数据格式

BREAKING CHANGE: 原预约时间字段已替换，
旧版本调用方需要同步更新。
```

### 4. Commit 编写要求

- 使用约定的英文类型前缀，描述统一使用中文。
- 一个 Commit 应围绕一个明确的修改目的，避免混入无关变更。
- Summary 应描述实际完成的修改，避免使用“修改代码”“更新文件”等含糊表述。
- 复杂变更应通过正文说明修改原因、主要内容和影响。
- 不得提交密钥、虚拟环境、构建缓存或无关临时文件。
- AI 生成的变更必须经过人工检查，不能仅根据 AI 的完成声明直接合并。

### 5. Pull Request 规范

PR 标题建议与 Commit Message 使用相同风格：

```text
<type>(<scope>): <中文描述>
```

使用[统一PR模板](.github/pull_request_template.md)，每个PR至少包含：

- **关联任务**：任务 ID、需求 ID 或对应 Issue。
- **变更说明**：本次实现或修改的内容及原因。
- **验证结果**：已执行的测试及结果，未执行的检查需说明原因。
- **影响范围**：涉及的模块、API、数据库或部署配置。
- **待确认事项**：尚未完成的工作、已知风险或需要评审的决策。
- **规则和批准**：是否改变已确认需求/架构/接口；若改变，附事先影响分析、相关负责人明确批准记录、CURRENT及CHANGELOG变更编号。
- **模块影响**：公共变更逐项列出M1、M2、M3和D；无影响也解释原因，不能只写“应该没影响”。

PR经人工评审、处理审核意见并通过要求的检查后，方可合并main。修改内容明显变化、main更新影响本PR，或原批准前提不成立时，重新核对受影响部分并取得相关审核。需求方案批准不能代替最终实现审查；提交前人工验收和PR审核也不由AI完成。冲突不得交给AI编辑或继续合并。

团队应在 GitHub 中配置相应的分支保护和状态检查。README 中的流程约定不代表平台保护功能已经启用。

### 6. 需求与公共接口变更流程

本流程适用于改变已确认的业务、模块边界、D职责、公共接口和项目协作规则。普通模块实现、在原约定内修复缺陷或不改含义的文字修正，可以按任务范围推进，不要求为每次编辑重新审批。

例如M1按十五分钟截止实现签到，不是需求变更；想改为二十分钟，即使只改一行，也必须先走本流程。M3负责发邮件不代表可以改M1提醒时点，M1负责D资源也不能单方面改M2所依赖的冲突规则。

1. **提出变化。**在现有Issue、PR描述或适用ADR提案中说明原来怎样、准备怎样、为什么。讨论阶段不修改有效规则；草案明确写提案，不先把CURRENT改成已生效。不新增另一套提案登记文件。
2. **分析影响。**逐项检查M1/M2/M3、D及主要实现方、前端、数据、测试、部署和课程要求。公共接口还要检查参数、返回、错误、权限、时间规则、重复请求、失败恢复及旧调用方是否仍可使用。
3. **取得明确批准。**公共需求由相关业务负责人、D主要实现方和受影响模块确认；全组规则须覆盖三个模块确认。批准附真实链接或原文位置，记录范围；无人回复不算同意，单个成员不能代替其他受影响负责人。存在分歧时只暂停受影响修改，不阻止独立工作。
4. **在分支同步修改。**获批后准备可审查变更，同步相关requirements、contracts、CURRENT、CHANGELOG，重大架构决定补ADR并链接旧记录。调用方、示例、追踪和验收一起检查。确实不影响某项时在PR写“无需修改及原因”，不为凑齐文件制造无意义修改。延期保留需求编号、原因、依赖与后续计划。
5. **验证并最终审核。**运行实际支持的相关检查；公共变更需要相关主要实现方和调用方复核。破坏旧调用时说明同步修改、发布顺序及数据处理方案，不用“测试通过”替代需求同意。
6. **合并后生效。**至少一名非作者成员审核，所需模块确认、必需检查和审核意见处理全部满足后，由获授权的人合并main。CURRENT保存新结果，CHANGELOG保留变化及真实PR依据；分支实施批准和最终合并不是一回事。

| 变更种类 | 需要谁确认 | 需要同步或说明 |
| --- | --- | --- |
| 本模块普通实现，不改规则 | 任务授权范围内推进，至少一名非作者PR审核 | 代码、相关测试/运行说明；无规则变化可不改CURRENT/CHANGELOG |
| 本模块业务规则变化 | 本模块业务负责人；有外部影响再加受影响方 | requirements、验收、CURRENT、CHANGELOG；contracts是否需改明确说明 |
| D或公共接口变化 | D子功能主要实现方、相关业务负责人及受影响调用方；M1/M2/M3逐项说明影响 | 需求、contracts、调用方、示例/测试、CURRENT、CHANGELOG；架构变化加ADR |
| 全组规则、架构或模块职责变化 | 覆盖M1/M2/M3负责人确认；受影响公共能力主要实现方参与 | CURRENT、AGENTS/相关说明、CHANGELOG及适用需求/契约；重大架构变化加ADR |

本表中的“谁确认”指对应职责，不虚构人员名单。D主要实现分工见CURRENT，不能各模块各写一套公共功能。没有GitHub账号对应表时不随意创建CODEOWNERS。

CHANGELOG沿用稳定变更编号，分别写提出、批准准备、审核合并状态。AI不得编造审批人、批准、PR、合并日期或版本；不能只改CURRENT、AGENTS或日期让建议自动生效。main中的需求、摘要和契约出现矛盾，应报告并走修正流程，不能用个人选择覆盖。

### 7. 首次建立共同基线

首次引入CURRENT和CHANGELOG时，先确认它们引用的需求/契约/ADR是否已在main。尚未合并的业务基线可先单独审核合并，再合并协作入口；也可由相关负责人对同一个PR中的完整业务基线和协作规则一起审核。不能只合并摘要、遗漏依赖文件或把当前用户授权写成全组已签字。

本轮只准备文档，不因此授权提交、推送、建PR或合并。后续实际Git操作仍按用户授权和现有人工审核规则执行。

## 环境与部署规划

开发、测试、生产环境由本组独占、组内模块共用；配置、数据和凭据隔离。模板进仓库，真实密钥使用本地环境或 CI/云密钥管理；禁止真实学生资料、凭据、生产数据入库。

已提供锁文件及统一本地配置/启动方式；D采用已获准的版本SQL轻量迁移、独立SQLite文件和显式演示初始化，M3原迁移保留。后续新增迁移/生产维护仍需评审及授权，Docker与华为云发布脚本尚待完成。

当前 Actions 配置只覆盖 PR 和 main Push 的基础检查与测试；托管执行结果、必需检查及人工评审保护仍需在 GitHub 核实。后续补充构建交付、测试环境自动部署、生产人工审批与回滚，并协调发布顺序，通过部署窗口或等效机制避免集成误报。迁移与插件交付逐步纳入流水线。

课程不设统一完成日期：启动确认分工与 D 归属；第一次 Review 提交需求基线、任务依赖、架构/首轮功能、AI 规则和风险；第二次 Review 打通主功能/集成、迁移流水线和提交到部署流程；期末现场演示新环境部署、变更触发构建测试、schema 演进、生产发布/回退、一次网络跨模块写回。完成附加项则再演示会话操作。

# 团队开发环境与依赖同步操作手册

**适用项目：** 校园资源服务平台  
**适用人员：** M1、M2、M3 及公共模块 D 的所有开发成员  
**开发环境：** Windows + VS Code + GitHub Desktop  
**技术环境：** Python 3.12 + uv + FastAPI + pytest + Ruff

## 一、核心原则

团队使用 GitHub 共享项目代码和依赖配置，每位成员在自己的电脑上维护独立的 Python 虚拟环境。

需要记住以下四条规则：

1. **GitHub 不存储每个人的 Python 虚拟环境。** `.venv/` 只保存在本地，不提交到仓库。
2. **新增或修改项目依赖，必须同时提交 `pyproject.toml` 和 `uv.lock`。** 不能只在本地安装依赖。
3. **拉取其他成员已合并的依赖更新后，必须执行 `uv sync --locked --dev`。** Git Pull 不会自动将新库安装到本地虚拟环境。
4. **功能代码及其测试一起提交 PR。** GitHub Actions 自动验证代码和依赖，但不会自动把依赖安装到其他成员的电脑。

---

## 二、项目中与开发环境有关的文件

| 文件或目录 | 功能 | 是否提交 GitHub |
|---|---|---|
| `pyproject.toml` | 声明项目依赖和工具配置 | 是 |
| `uv.lock` | 锁定依赖解析结果 | 是 |
| `.python-version` | 约定 Python 版本 | 是 |
| `.venv/` | 本地 Python 虚拟环境 | **否** |
| `.github/workflows/ci.yml` | 配置 GitHub 自动检查 | 是 |
| `.gitignore` | 规定不应提交的本地文件 | 是 |
| `backend/` | 后端功能实现和模块测试 | 是 |

其中，最需要关注的是：

**`pyproject.toml` + `uv.lock` + `.venv/`**

前两个文件描述团队应该使用什么依赖，最后一个目录存放当前电脑实际安装的依赖。

---

## 三、新组员第一次加入项目

### 第一步：准备本地工具

确保已安装：

- GitHub Desktop
- VS Code
- uv

打开 VS Code，在项目根目录执行：

```powershell
uv --version
```

如果提示找不到 uv，需要先按照项目 README 安装团队约定版本的 uv。

### 第二步：克隆 GitHub 仓库

使用 GitHub Desktop：

`File → Clone repository`

选择团队仓库，并指定本地目录。

克隆完成后，选择 `Repository → Open in Visual Studio Code`。

### 第三步：安装项目 Python 环境

在 VS Code 终端中，确保当前目录是仓库根目录，然后执行：

```powershell
uv python install
uv sync --locked --dev
```

第一条命令根据 `.python-version` 准备 Python。

第二条命令根据项目配置和锁文件：

- 创建或更新根目录的 `.venv`。
- 安装 FastAPI 等运行依赖。
- 安装 pytest、Ruff 等开发依赖。
- 校验锁文件与依赖声明是否一致。

**不需要手动创建 `.venv`，也不需要复制其他成员的虚拟环境。**

### 第四步：验证环境

```powershell
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked pytest
```

三项检查全部通过，说明本地基础环境已经准备好。

注意：这些命令验证的是当前项目基础检查，并不意味着将来所有数据库、外部服务或部署环境都已经准备好。

---

## 四、开发者新增功能时的操作流程

假设 M1 组员要开发座位预约功能，需要新增 SQLAlchemy 依赖。

### 第一步：同步最新代码并创建功能分支

在 GitHub Desktop：

1. 确认没有未处理的本地修改。
2. 切换到 `main`。
3. 点击 `Fetch origin`，如有更新则 `Pull origin`。
4. 从最新 `main` 创建功能分支。

例如：

`feat/M1-003-seat-reservation`

**禁止直接在 main 上开发业务功能。**

### 第二步：同步当前项目环境

在 VS Code 项目根目录执行：

```powershell
uv sync --locked --dev
```

这一步确保开始开发时，本地环境与当前分支的依赖配置一致。

### 第三步：新增项目依赖

如果需要 SQLAlchemy，执行：

```powershell
uv add sqlalchemy
```

uv 通常会自动完成：

- 修改 `pyproject.toml`。
- 更新 `uv.lock`。
- 将新依赖安装到当前 `.venv`。

如果新增的是仅用于测试或代码检查的开发工具，例如 pytest-cov：

```powershell
uv add --dev pytest-cov
```

**不要仅通过 `pip install` 增加项目依赖，否则依赖可能只存在于个人电脑中。**

如果需要删除依赖，应使用：

```powershell
uv remove sqlalchemy
```

### 第四步：编写功能代码及对应测试

例如：

```text
backend/
└── modules/
    └── m1/
        ├── reservation.py
        └── tests/
            └── test_reservation.py
```

新增功能时，应同步增加能够验证其行为的测试。

### 第五步：本地执行检查

开发完成后执行：

```powershell
uv sync --locked --dev
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked pytest
```

只有所有适用检查通过，才应提交 PR。

如果某项检查失败，需要先排查。不得简单删除测试或屏蔽错误来获得通过结果。

### 第六步：使用 GitHub Desktop 提交

在 GitHub Desktop 的 `Changes` 页面检查文件。

如果新增了依赖，本次提交应当包含：

```text
backend/modules/m1/reservation.py
backend/modules/m1/tests/test_reservation.py
pyproject.toml
uv.lock
```

不要提交：

```text
.venv/
__pycache__/
.env
个人密钥或本地缓存
```

填写 Commit 信息并提交，然后点击 `Push origin` 或 `Publish branch`。

### 第七步：创建 PR

在 GitHub 上创建指向 `main` 的 Pull Request。

PR 描述应说明：

- 新增了什么功能。
- 新增或修改了哪些依赖。
- 增加了哪些测试。
- 本地验证结果。
- 是否涉及跨模块接口或数据库结构变化。

随后 GitHub Actions 将自动执行 CI。

CI 通过并经其他成员人工审核后，才能按照团队约定合并。

---

## 五、其他组员如何同步最新代码和依赖？

这是所有成员需要重复执行的流程。

假设 M1 组员已经把新增 SQLAlchemy 的 PR 合并进 `main`。

### 情况 A：准备开始新的开发任务

**第一步：Pull 最新 main**

打开 GitHub Desktop：

1. 切换到 `main`。
2. 点击 `Fetch origin`。
3. 有远程更新时，点击 `Pull origin`。

Git 会将最新的 `pyproject.toml`、`uv.lock` 以及业务代码下载到本地。

**第二步：同步 Python 环境**

在 VS Code 项目根目录执行：

```powershell
uv sync --locked --dev
```

uv 会根据新的依赖配置调整 `.venv`：

- 安装新增依赖。
- 根据锁文件更新需要更新的依赖。
- 移除不再需要的受管理依赖。

**第三步：运行检查**

```powershell
uv run --locked pytest
```

建议同时运行 Ruff 检查，确保当前开发环境能够正常工作。

**第四步：从最新 main 创建新的任务分支。**

此时就可以继续开发了。

### 情况 B：已经在自己的功能分支开发，别人更新了 main

例如你正在开发 M2，而 M1 的新依赖已经合并进 `main`。

此时不建议直接切换到 main 后就忘记了自己正在开发的分支。

推荐流程：

1. 先保存或提交当前功能分支中的工作，避免丢失未提交修改。
2. 在 GitHub Desktop 中切换到 `main`。
3. Fetch/Pull 最新 `main`。
4. 切换回自己的 M2 功能分支。
5. 使用 GitHub Desktop 的分支更新功能，将最新 `main` 合并到当前功能分支，或按团队约定使用 Rebase。
6. 如有合并冲突，由组员人工判断并解决。
7. 在当前功能分支执行：

```powershell
uv sync --locked --dev
uv run --locked pytest
```

注意：**仅更新本地 main，不代表正在开发的功能分支也已经获得 main 的新提交。** 需要进行第 5 步。

如果两个分支同时修改过 `pyproject.toml` 或 `uv.lock`，可能产生冲突。不要直接保留某一方的旧锁文件而忽略另一方新增的依赖，应先人工确认依赖声明，再通过 uv 重新解析和生成一致的锁文件，并进行测试。
---



## 下一步与待决事项

1. 落实已确认D主要实现分工，补组内技术检查、契约维护及发布协调，参照历史 [ADR-0001](docs/adr/0001-repository-boundaries.md)。
2. 完善需求与可执行验收标准，讨论其他集成点，确定优先级和迭代安排。
3. 按已确定网络调用和D数据所有权，选择部署拓扑、数据库和事务/恢复实现；不重新讨论资源归属。
4. 人工验收INIT-003基础与CI，核实GitHub双平台结果和保护设置；SQLite及迁移边界已明确，云资源及生产配置另评审。
5. 逐步实现服务与真实验证、迁移和流水线，持续维护需求、决策、伦理和发布证据。
6. 主线成熟后评估 DSH 插件、代理意图澄清与写操作确认、安装及交付方案。


## 2026-12-04 公共层分工与任务

M1主要实现D空间座位/启停/配置/统一资源/动态码；M2身份角色权限和邮箱；M3邮件通知及审计。公共功能只实现一份，经HTTP调用，不直接引用内部代码或表。[D规格](docs/requirements/D-requirements.md)、[ADR-0005](docs/adr/0005-public-layer-and-business-baseline.md)、[开发任务](docs/tasks/development-plan.md)、[验收](docs/acceptance/acceptance-2026-12-04.md)。main已有M3业务；INIT-003新增D基础库及初始化工具，不代表管理查询、身份、资源占用或邮件已完成。组内审核和AI人工验收仍需真实记录。

## RBAC-01 开发库升级

核实 .env.development 指向本人的隔离开发库，停止旧 D 并备份数据库后，在根目录执行 `uv run --locked python -m database.migrate --env-file .env.development`。d_010 升级到 d_011 首次新增 1 个版本，重复运行新增 0 个。失败时检查缺失或重复角色及迁移记录，修复来源数据后重试。禁止重建旧库或改写已共享脚本。旧程序会拒绝新版本，恢复时使用匹配的代码与升级前备份，或用追加迁移向前修复。见[升级、权限映射和验证](docs/tasks/D-ID-RBAC.md)。

## RBAC-02 管理接口验收

本分支沿用上面的开发库备份与迁移命令。已有 d_011 库首次新增 1 版，空库共 12 版，重复执行新增 0 版。d_012 只写入角色模板，不给现有账号增加业务权限。按[PowerShell 验收步骤](docs/tasks/D-ID-RBAC.md#windows-powershell-手动验收)可在独立库检查 202 审批、203 管理、停用及恢复，无需启动前端。管理页面进度见下方 RBAC-04。

## RBAC-03 业务权限验收

沿用 d_012，无新迁移。先更新 D，再更新 M1、M2、M3，核对[旧授权兼容](contracts/conventions.md#rbac-03-业务检查)。在仓库根目录运行 `uv run --locked pytest -v tests/test_rbac_actions.py`，自动启动隔离服务验证 202 审批交接、预约查询、教室配置与维修分工。另见[手动验收](docs/tasks/D-ID-RBAC.md#rbac-03-手动验收)。业务页面仍未接入全部细项。

## RBAC-04 统一权限管理

最高管理员登录后，在账号旁进入「权限管理」或访问 `/#/permissions`。账号管理可按角色和教室查人、按角色设置范围、检查权限来源及缩减历史授权。角色管理支持编辑、启停和成员维护。权限目录显示前提和关联角色。使用已有 d_012 及 D 接口，详见[隔离环境和操作步骤](docs/tasks/D-ID-RBAC.md#rbac-04-手动验收)。RBAC-05 已增加权限刷新、确认弹窗和变更记录，请先更新 D 再更新页面，沿用原数据库。见[双窗口验收](docs/tasks/D-ID-RBAC.md#rbac-05-手动验收)。
