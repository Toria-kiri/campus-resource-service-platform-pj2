# D-ID 身份、授权和维修人员目录

开发依据为本地记录的 origin/main `e299041`（PR #32），含 PR #30 的公共规则与契约和 PR #31 的 SQLite 基础。本分支实现关联 D-01、D-R08、A09、A13。接口继续采用当前 `0.4.0-draft` OpenAPI 路径和 DTO。相关负责人仍须人工评审。

## 实现

- D32 只注册学生，D33 发放可撤销的基础 Bearer，D01 按当前会话解析身份，D34 退出。密码采用随机盐 PBKDF2-HMAC-SHA256。数据库不保存可直接登录的原始 Bearer，凭据不会进入错误或审计内容。同一有效登录请求可按原凭据重新推导出原令牌，令牌的开发默认有效期为 8 小时。
- D28、D39、D44～D48 提供受限权限、邮箱与版本化角色管理。受限授权按权限分别计算教室范围，不能用学生个人浏览范围放宽另外一项权限。D46、D48、D28 的变更和原结果在同一事务保存，记录操作者、对象、理由和旧新值。D20/D21 审计归 M3，当前记录仍保留在 D 身份子域等待审计出口接入。
- D02 先核实配置中唯一匹配的 M1/M2/M3 服务凭据，再验证与服务、用户、动作和教室绑定的不透明引用，重新读取当前会话和授权。D01 的平面会话快照仅用于界面。写入以 D02 的动作范围为准。引用编码与授权期限、M1 所需动作码、角色与授予范围须由调用方一并检查。
- D29 只对经核实的 M3 服务开放，在 D 配置的调度教室范围内按 M3_WORK 筛选候选并分页。M3 的调用路径在原工作流中须先通过 D02 校验调度员资格。只返回维修人员编号、显示名和资格。
- D03～D05 的 UserBearer 查询接入实际身份，个人用途和整室用途分别裁剪。ServiceBearer 的教室查询范围和 REPAIR 资料用途仍待共同确认。M3 的旧 Cookie/CSRF 调用方仍需由 M3 和 D 共同适配，详见 ADR-0006。

## 开发环境使用

复制或沿用本机忽略的开发配置，仅显式迁移本人的开发库。原迁移不改写，新增 `d_002_identity.sql`，保留资料与修改历史。

```powershell
uv run --locked python -m database.migrate --env-file .env.development
uv run --locked python -m database.seed_demo --env-file .env.development
uv run --locked python -m backend.modules.d.provision --env-file .env.development --account demo-operator --name "演示管理员" --email operator@example.test --identity-admin
uv run --locked python -m backend.runtime d --env-file .env.development
```

配置时为各模块设置独立的服务凭据。D29 另需显式授权的 `D_M3_DISPATCH_ROOMS`。首次身份管理员通过上述本机命令交互输入密码，命令拒绝生产库，公开注册不会获得管理权限。当前邮箱只保存投递地址。

## 验证与待审

- 已用隔离 SQLite 验证由 D 基础版本升级、迁移重跑、演示资料、密码登录与重放、角色、按教室授权与撤销、跨服务／跨教室委托拒绝和退出。该检查使用现有 Python 3.8 的兼容加载器直接执行领域代码，不代表 Python 3.12 上的 HTTP 或 CI 已通过。
- 新增 [D 身份路由验收](../../backend/modules/d/tests/test_identity.py) 和更新的基础迁移及 D 查询回归。标准 Python 3.12、FastAPI/pytest、Ruff 本机未运行，因项目工具链不在本机且下载未获授权。D20/D21、D29 的 M3 正式调用及跨模块正式网络验收待完成。

RBAC-01、02 已分别合入 #80、#81。RBAC-03 已合入 #82，RBAC-05 的 D57/D58 及审计联动见[阶段验证](D-ID-RBAC.md#rbac-05-实施记录)。RBAC-04 已合入 #83，提供[权限管理页面](D-ID-RBAC.md#rbac-04-手动验收)，见[后端验收](D-ID-RBAC.md#rbac-03-实施记录)。RBAC-02 的角色模板、成员与来源查询、启停和手动验收见[统一权限管理设计与六次开发任务](D-ID-RBAC.md)，包括角色编辑、按角色分配教室范围和 202 审批交接验收。
