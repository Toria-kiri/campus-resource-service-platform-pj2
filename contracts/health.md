# 最小健康检查约定

- 任务：INIT-002；关联 ENG-04、ENG-09；AI 草案待人工验收。
- 提供方：M1、M2、M3 各自的 FastAPI 应用；调用方：开发者、基础测试。
- `GET /health` 无请求体、无需凭据，返回 HTTP 200、`Content-Type: application/json` 和 `{"status":"ok"}`。
- 当前仅表示进程可响应请求，不检查数据库、依赖或业务就绪状态；不返回配置或敏感信息。
- `POST /health` 返回 HTTP 405 和 `{"detail":"Method Not Allowed"}`，Allow 包含 GET；未知路径返回 HTTP 404 和 `{"detail":"Not Found"}`。
- 无状态、只读、幂等，无写回、补偿、来源记录或时区字段；当前没有业务调用方与迁移步骤。
- 验证：各模块 `tests/test_health.py` 使用真实 ASGI 路由；本地网络启动证据见 [INIT-002](../docs/requirements/INIT-002-dev-environment.md)。

此约定不替代未来 M1/M2/M3 → D 资源请求及 D 协调业务模块的契约；后续变更需同步测试与文档并接受人工评审。

## INIT-003：D基础状态检查

2026-12-08用户批准新增，待相关模块人工审核合并。原M1/M2/M3语义不改；状态入口与业务OpenAPI分开维护，与既有health方式相同，不伪称M3真实D联调完成。

- D的`GET /health`无需凭据、只读幂等，200 `{"status":"ok"}`；仅进程，不检查数据库/业务。POST为405，未知路径404。
- `GET /ready`无需凭据、只读。数据库可读、本期所需迁移已登记/校验和匹配、基础表可查时，200 `{"status":"ready","scope":"d_foundation"}`。
- 缺库、不可访问、缺迁移/不匹配、缺表/损坏等，503 `{"status":"not_ready","scope":"d_foundation","reason":"DATABASE_OR_MIGRATION_UNAVAILABLE"}`，不暴露路径/SQL/凭据。
- ready不会自动建库/导入，空数据但结构完整也可ready；成功不代表身份、资源业务、邮件或M3认证可用。
- 必需配置缺失在启动阶段明确报错；运行后的数据库故障通过ready表达，health仍仅进程。响应Content-Type为application/json。
- 验证为真实回环HTTP及隔离SQLite，见[INIT-003](../docs/requirements/INIT-003-common-foundation.md)。

INIT-003缺陷修复补充：若数据库迁移记录包含当前代码无法识别的更新版本，ready返回503，`reason`为`CODE_VERSION_TOO_OLD`，并增加安全的`message`：“当前代码版本过旧，数据库包含无法识别的迁移，请更新代码”。不打印数据库路径或版本记录内容，不改库。已知版本尚未执行完整仍使用原DATABASE_OR_MIGRATION_UNAVAILABLE；可显式执行已知迁移向前升级，而不是删库或固定为当前版本。
