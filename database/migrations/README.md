# SQLite版本化迁移

统一SQLite技术，D/M1/M2/M3各自拥有独立文件，跨模块只通过HTTP。依据[ADR-0006](../../docs/adr/0006-sqlite-foundation-and-runtime.md)，D 按子域增加新版本，保留 M3 原实现和六份 SQL。

## D基础

显式执行`uv run --locked python -m database.migrate --env-file .env.development`，CAMPUS_ENV必须development或test，目标由D_DB_PATH指定，不随服务启动运行。

只执行 D 的显式清单，不扫描 M3 脚本。[d_001](d_001_foundation.sql) 建立 D 基础与主数据；[d_002](d_002_identity.sql)、[d_003](d_003_identity_authorization.sql)、[d_004](d_004_identity_delegation.sql) 依次新增身份、角色权限及委托。通过SQLite完整语句边界解析，不按分号切割。结构和版本在同一事务提交；待执行批次失败回滚，已有成功版本保留。重复运行按版本/校验和跳过；已应用内容变化报错，Git换行转换不导致伪变更。

## 后续版本升级原则

- 数据库结构不固定为当前一版。后续增加经评审的SQL文件并更新代码中的有序迁移清单；旧库保留原数据，显式执行迁移补齐新版本。
- 数据库低于代码支持版本时，ready报告尚未就绪，维护命令允许执行缺少的已知迁移；不得要求删除旧库再初始化。
- 数据库已执行当前代码不认识的迁移时，迁移、演示初始化和ready均拒绝，明确提示“当前代码版本过旧，请更新代码”。不是数据库损坏，不自动降级、删库、重建或删除版本记录。
- 初始化SQL显式指定列名，兼容后续有默认值或可空的新列；不承诺兼容任意破坏性结构变更，不引入ORM、Alembic或复杂多版本机制。

## 多人协作及恢复

- 脚本注明所属模块/子域、需求和依赖，按模块前缀与递增编号命名。新增前检查main及相关PR；目录集中不授权跨模块改表。
- 新增 D 子域迁移须主要实现方协调显式清单，D-ID 迁移只添加本任务所需表结构。
- 已共享或应用脚本不重写，用新迁移前向修复。未共享且未应用成功的失败脚本可以修正重试。
- 开发迁移前停止相关进程，防止写入竞争。失败不能伪报成功，应用回退不等于删表降级。
- 共享/生产库需另行明确授权和备份/恢复方案。本期维护命令拒绝production，不提供破坏性降级。

## 已有M3

保留m3_001_intake～m3_006_overdue_scan.sql、原文件路径和版本记录，仍由`python -m backend.modules.m3.store`管理，见[M3说明](../../backend/modules/m3/README.md)。D工具不会代跑M3迁移，D测试不代表M3旧数据升级验收。

本期不创建M1/M2业务迁移或数据库。运行和验证见[INIT-003](../../docs/tasks/INIT-003-common-foundation.md)。
