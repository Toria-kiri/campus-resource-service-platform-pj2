# D06 资源可用性查询

本阶段实现 D06 `GET /api/v1/d/availability`，使用当前 D07-D09 的 `d_resource_claims` 事实生成脱敏时间片段。

## 已完成

- 支持教室级查询和指定座位查询。
- 校验教室、座位归属、带时区时间和开始/结束顺序。
- 教室级查询只展示整室占用，单座位个人占用不会误报为整室不可用。
- 座位级查询展示整室占用和指定座位个人占用。
- 返回 `available`、`asOf`、`resourceRevision` 和脱敏 `segments`。
- 不返回来源字符串、学生 ID、预约 ID 或其他私有字段。
- 数据读取真实 D SQLite 数据库，查询不会写入、迁移或初始化数据库。
- 使用真实回环 HTTP 测试查询路由。

## 当前限制

`d_restrictions` 的建立、查询和解除属于 D10-D12，当前尚未实现。因此 D06 当前会读取已存在的占用事实，维修和管理员停用限制要等 D10-D12 接入后才会出现在快照中。没有擅自从 M3 数据库或工单表读取维修状态。

## 验证

新增 `backend/modules/d/tests/test_availability.py`，覆盖脱敏字段、教室级/座位级投影、无效时间、错误座位、数据库故障和真实回环 HTTP。D06、身份、基础迁移相关回归共 32 项通过。新增文件的 Ruff 检查和格式检查通过。

本阶段没有新增迁移。现有 D10-D12 限制写入接口尚未实现，D06 当前只能读取 D07-D09 的占用事实。全仓 Ruff 仍会报告 main 分支已有的压缩旧实现 `backend/modules/d/resources.py` 和 `backend/modules/d/resource_api.py`，该问题不由 D06 代码引入，后续 D-RESOURCE 整理阶段处理。
