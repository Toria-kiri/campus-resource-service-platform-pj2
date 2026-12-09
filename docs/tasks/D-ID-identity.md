# D-ID 公共身份与权限

开发基线为 GitHub main 的 `e299041`。本任务对应 D-01、D-R08、A09/A13。依据 [D 需求](../requirements/D-requirements.md)、[D 契约](../../contracts/openapi/d.json)、[ADR-0005](../adr/0005-public-layer-and-business-baseline.md)与 [ADR-0006](../adr/0006-sqlite-foundation-and-runtime.md)。实现属于 D 层，M2 组主要负责；M1/M2/M3 通过公开 HTTP 调用。验收及受影响模块确认待团队人工审核。

| 操作 | 分支状态 |
| --- | --- |
| D01、D32–D34 | 学生注册、登录、当前身份和注销；真实 HTTP 回环用例覆盖完整过程 |
| D28、D39、D44–D48 | 角色和权限目录、角色分配、教室范围授权及通知邮箱维护；写入检查权限、版本和请求幂等，待同步审计和业务变更同一事务 |
| D02 | 实现服务身份校验与 D 内部委托引用签发、核验；验证用户、模块、动作和教室绑定，并重查当前授权。调用方如何通过受审接口取得引用、M1 的动作映射，仍需 M1/M2/M3 共同确认 |
| D29 | 可核实 M3 服务凭据；现有草案请求只有教室与分页，无法将名单查询与具体调度人绑定。缺少证明时返回 503，待批准后完成成功路径 |

密码以带盐 scrypt 存储，不返回给客户端或写入日志。用户凭据使用显式 Bearer，默认有效八小时，退出仅失效当前凭据。D02 内部委托最长五分钟，同时受用户会话有效期与退出状态约束。D01 的权限和教室范围是身份快照，调用方必须按动作和教室重新鉴权，不能把两个数组视为任意组合。学生注册只创建普通账户，保留公共教室身份范围，从角色或明确范围授权取得对应动作权限。身份管理目前只接受全局身份管理员，因为现有契约没有定义用户管理范围的映射。权限代码与启动策略须按本任务的技术评审确认。

## 如何验证

在独立本机开发或测试配置中执行：

```text
uv sync --locked --dev
uv run --locked python -m database.migrate --env-file .env.development
uv run --locked python -m database.seed_demo --env-file .env.development
uv run --locked python -m backend.runtime d --env-file .env.development
```

学生通过 D32 注册，再用学号和密码调用 D33。若需合成管理员，可在交互终端显式创建，命令只允许开发与测试并在终端询问密码：

```text
uv run --locked python -m backend.modules.d.provision_identity --env-file .env.development --account demo-admin --email demo-admin@example.test --display-name 演示管理员 --identity-admin
```

各真实模块的 D 服务凭据分别由 `D_M1_SERVICE_TOKEN`、`D_M2_SERVICE_TOKEN`、`D_M3_SERVICE_TOKEN` 配置，至少 32 个字符、彼此不同，部署时使用随机高熵值。有凭据的请求也必须满足用户和范围验证。人工验证时使用合成账号及脱敏证据。

测试入口：

```text
uv run --locked pytest backend/modules/d/tests/test_identity.py tests/test_d_queries_http.py tests/test_foundation.py
```

本次在临时 Python 3.12 环境按锁文件安装依赖。完整后端 pytest 为 121 项通过，Ruff 检查和格式检查、契约静态校验均通过。

重点覆盖真实 D 网络注册至注销、凭据和会话绑定、全局与教室范围权限、越权、重复请求、失效委托、角色版本、审计待同步及既有库升级。D 查询测试使用隔离身份替身验证 D03–D05 的成功路径；其正式接口仍需要经过共同评审的身份和用途接入。未执行真实 M1/M2/M3 联调。

## 联调和回退

- M1：D01 可用于验证登录身份；D03–D05 的权限及服务查询范围、M1 委托动作名须共同确认。
- M2：可在本地验证 D01/D32–D34；本分支没有实现整室申请与审批。
- M3：现有 Cookie/CSRF 客户端需由相关模块按评审方案适配 Bearer。D29 调度授权传递及 D20/D21 审计同步仍待评审和联调。D-ID 待同步记录中的邮箱变更只记版本，不写邮箱明文。
- D：在旧 D 库上显式执行新增迁移，保留原数据。旧应用可能拒绝识别新迁移；应用代码回退时保留数据库并前向修复，共享/生产恢复方案由管理员另行审核。本分支不执行生产迁移或部署。
