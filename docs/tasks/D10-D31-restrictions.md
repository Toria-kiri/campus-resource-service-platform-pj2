# D-RESOURCE 第 5 次 · 维修限制和停用协调

基于 main 3516756，D-R03～D-R05、A10～A12/A14/A15。沿用[停用流程](../../contracts/workflows/emergency-stop.md)及 [D 接口](../../contracts/openapi/d.json)。分支待人工评审。

## 行为

- D10/D11/D12 按 M3 工单和资源代次建立、查询、解除。未来计划与已确认占用冲突时返回 409。首版只支持计划窗口和撤回。紧急停用持续到带安全依据的同源解除。多个来源分别保留。
- D15/D16 发布和撤回普通提示。D06 展示公开原因，普通提示不阻断。D07 在创建写事务中核对限制。单席维修只阻断该座位，整室停用覆盖全室。D13 可查询 M3 写入结果，D14 可封存迟到请求、撤回未开始的计划或提示，已建立的紧急限制仍须 D12。
- D42 和紧急停用在同一写事务中保存限制与事件。整室发给 M1、M2，单席仅 M1。解除事件保留原生效时间及实际解除时间，独立协调编号。D31 按接收模块或来源核实快照。D30 只返回已收到的授权回执，空数组仍待确认。重放 D42 返回原始结果，管理员直接查 D30 仍需契约评审。

## 运行与失败恢复

在隔离开发库使用根目录示例配置。D 和 M3 设置相同的 M3_D_SERVICE_TOKEN，M3 通过现有签名助手生成绑定操作者、M3_RESOURCE_CONTROL 和教室的委托。D15 暂沿用该授权，D16 由原 M3 服务按提示编号和版本撤回。该分工和 d_006 需 M1、M2、M3 共同评审。

在 D 设置 M1_BASE_URL、M2_BASE_URL 和分别与接收方匹配的 D_M1_SERVICE_TOKEN、D_M2_SERVICE_TOKEN。接收方回查 D 使用 D_BASE_URL 和各自的 M1_D_SERVICE_TOKEN、M2_D_SERVICE_TOKEN。各方向独立配置，不提交凭据。缺少地址或凭据时对应事件留库，配置后重启。D 在事务外投递，收件方离线时保留事件，已接收则查回执，回执丢失重新投递原事件。只有收到匹配的 COMPLETED 才结束轮询。

```powershell
uv run --locked python -m database.migrate --env-file .env.development
uv run --locked python -m database.seed_demo --env-file .env.development
uv run --locked python -m backend.runtime d --env-file .env.development
```

## 本地证据

- `uv run --locked pytest -q --tb=short --basetemp tmp/d10-14all-a` 全仓 156 项通过，1 条测试客户端弃用提示。Ruff check 和 format --check 通过。
- `uv run --locked pytest backend/modules/d/tests/test_restrictions.py -q` 可重现真实登录和授权、计划与预约并发、多个限制、提示、历史、越权和注入事件写入故障后整体回滚。测试用 HTTP 客户端模拟 M3 请求端，D 和 SQLite 为真实实现。
- `uv run --locked pytest tests/test_m2_http.py -k d_stop_restarts -q` 在 M2 离线时建立整室限制，重启 D 后实际投递至 M2，由 M2 回查 D31，再核对 D30。该例无存量整室预约，M1 离线。旧 D42 迁移验证见 tests/test_foundation.py。
- frontend 的 npm run build 通过，npm test 33 项通过。Edge 加载构建产物，切换座位与整室，匿名访问 D11 返回 401。没有验证从维修页面到学生收到邮件的全流程。

M1 接收、取消、免违约和迟到纠错留到第 11 次。M3 当前 write_reference 依赖可信会话中间件，需联合验证其委托签发与 D 的校验。CI 待推送后核实。
