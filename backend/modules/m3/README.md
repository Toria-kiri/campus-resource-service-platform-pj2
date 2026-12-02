# M3：物业报修工单

需求详见 [M3 需求](../../../docs/requirements/M3-requirements.md)，答复以 [需求确认文件](../../../docs/requirements/requirements_confirm.md) 为权威。

负责报修、评估、人工派改派、维修、分阶段超时、独立验收、安全恢复、评价及历史。普通维修仅提示；紧急停用向 D 请求立即阻断，再协调 M1/M2 取消；验收及授权安全确认后请求 D 只解除本工单来源。计划首轮仅申请/冲突检查/未生效未开工撤回，实际开工/改期待后续。不能直接写预约或资源表。

## 已实现的接口

| 操作 | 入口 | 行为 |
| --- | --- | --- |
| M301 | `GET /api/v1/m3/rooms` | 以 REPAIR 用途查询 D 授权教室，支持楼栋和分页 |
| M302 | `POST /api/v1/m3/work-orders` | 核验会话、CSRF、报修权限、教室与座位，将工单和幂等回执原子写入 M3 |
| M303 | `GET /api/v1/m3/work-orders/my` | 按本人归属和日期、教室、状态筛选，支持分页 |
| M304 | `GET /api/v1/m3/work-orders/{workOrderId}` | 校验归属、当前维修分配或教室管理权限，无权查看返回 404 |

字段和错误以 [M3 OpenAPI](../../../contracts/openapi/m3.json) 为准。M302 保存首次返回的快照，以便相同请求重放。疑似安全问题进入紧急待评估队列，截止时间为提交后 15 分钟，普通报修为 2 小时。

## 本地运行

在仓库根目录执行。SQLite 仅用于 M3 本地开发和测试，默认文件为 `tmp/m3/db.sqlite3`，可用 `M3_DB_PATH` 指定独立文件。迁移命令按版本执行，可在已有工单的数据库上安全重跑。

```sh
uv sync --locked
uv run python -m backend.modules.m3.store
uv run uvicorn backend.modules.m3.main:app
uv run pytest -q backend/modules/m3
```

用 `M3_D_BASE_URL` 配置可信 D 服务地址。读请求通过 D01 验证 `campus_session`，教室和座位使用 D03–D05。D02 的服务凭据通过环境变量 `M3_D_SERVICE_TOKEN` 注入。

**D 联调依赖（U01）**：D01 的响应只含身份、权限和范围，D02 要求可信的 `authorizationRef`。契约尚未指定委托签发方式。M3 提供一个服务端接入点：由认证层根据当前会话把 `WriteSession` 放入本次 ASGI 请求的 `request.state.m3_write_session`，包含可信用户、会话 CSRF 令牌、允许的 Origin 和可由 D02 校验的委托引用。M302 核对用户和 CSRF/Origin，新建前再向 D02 核验动作及教室。普通客户端请求头不能填充此状态。单独启动 M3 可检查 `/health`；若已经登录且请求格式正确，但认证层尚未接入，提交返回 503。

[接口测试](tests/test_intake.py) 使用临时 SQLite 和回环 HTTP 的 D 测试替身，覆盖契约示例 09、同键并发和冲突、授权、查询筛选、隐私与失败路径。真实 D 联调待 D 服务及会话接入可用后执行。
