# D-CODE 教室每日码（第 6 次，待人工评审）

依据 D-R06、M1-R12、D17、D35。覆盖 A03、A09、A17 的 D 部分。基线 7e22b43。

管理员在 101 展示当天六位数字。学生输入后，由 M1 代表学生在线核验。输入 102 的码、昨天的码或其他错误数字，D 返回 200 和 valid=false，允许继续尝试。六位数字按字符串传递，保留前导零。北京时间零点旧码立即失效，首次授权访问时生成新一天的九室码，无需定时任务。D 不登记签到。

## 接入和复验

按[根说明](../../README.md#本地开发与基础验证)准备隔离开发库、迁移至 d_007 并导入演示资料。服务端进程设置独立的 M1_D_SERVICE_TOKEN，不交给浏览器。以下命令在仓库根目录执行，测试自行启动真实 D 并创建临时 SQLite、账户和授权，无需手工提供凭据。

```powershell
uv run --locked pytest -v backend/modules/d/tests/test_checkin.py
```

- D35 使用登录凭据 GET /api/v1/d/rooms/101/check-in-code。通过现有角色或授权机制为非学生展示管理员授予覆盖全部公共教室的 ROOM_CODE_DISPLAY。仅配置教室或管理身份不会自动获得展示权。返回 roomId、code、validDate、expiresAt，禁止缓存。
- D17 由 M1 带服务凭据和独立 Idempotency-Key 调用 POST /service/v1/d/check-in-code-verifications。传入 roomId、reservationId、code、delegation。使用 backend.runtime.delegation.reference 按学生登录凭据、M1、学生 ID、M1_CHECK_IN、教室 ID 生成 authorizationRef。返回 valid、roomId、verifiedAt、verificationRef。每次重试重新检查身份，同日同键同内容返回原结果，换内容或跨天复用旧键返回 409。跨日须新请求重新核验。
- 未认证 401，权限不足 403，格式错误 422，数据库故障 503。禁止把码放入 URL、请求标识或日志。数据库保存随机种子和核验摘要，须保护数据库及备份。
- M108 仍须核对预约归属、实际教室、版本、有效停用、当天日期及签到时间。D 不读取 M1 数据。D、M1 和身份负责人需评审新增权限名、委托动作、跨日重试及迁移，未修改公共接口字段。

## 2026-12-14 本地验证

- uv run --locked ruff check . 和 uv run --locked ruff format --check . 通过。
- uv run --locked pytest -q --tb=short --basetemp tmp/d17-final-a 在新增测试收集前运行，原有 156 项通过。另跑上方签到码文件 3 项通过。存在 Starlette TestClient 弃用提醒。
- Uvicorn 真实 HTTP、D 身份和 SQLite 验证九室不同码、并发首读与重复提交、跨室、跨年零点、前导零、注销后拒绝重放、权限和错误输入。隔离库触发器强制写入失败，确认 503、事务回滚及移除故障后可重试。测试客户端模拟 M1 发请求，未运行 M108。
- npm.cmd --prefix frontend run build 通过，npm.cmd --prefix frontend test 通过 33 项。Edge 无头浏览器打开现有可用性页面，切换至整室查询输入框从 5 个变为 4 个，匿名读取 D35 得到 401。未新增页面，未验证完整学生签到。
- 未提交、推送或创建 PR，远端检查与非作者人工评审待进行。
