# M1-CORE 第 7 次 · 查询、预约创建和结果恢复

基线 origin/main 98e038d（#48），分支 feat/M101-M112-reservation-create。对应 M1-R01～R10、R15 的创建资格、R27，A02/A09/A10/A12 分项验证。未改变公共接口和业务规则，M1 独立表待人工审核。

## 开发环境复验

仅使用本机隔离开发库。按[根说明](../../README.md#本地开发与基础验证)准备 .env.development。检查 CAMPUS_ENV=development、D_BASE_URL=http://127.0.0.1:8000、M1_DB_PATH=tmp/m1/db.sqlite3，各库路径不同。为 M1_D_SERVICE_TOKEN 在该文件填写独立随机值，D 和 M1 使用同一份配置，不能与其他模块共用凭据。不要上传配置。进程环境优先于文件。

在仓库根目录运行，两个服务分别占用一个终端。

```powershell
uv sync --locked --dev
uv run --locked python -m database.migrate --env-file .env.development
uv run --locked python -m database.seed_demo --env-file .env.development
uv run --locked python -m backend.modules.m1.migrate --env-file .env.development
uv run --locked python -m backend.runtime d --env-file .env.development
```

```powershell
uv run --locked python -m backend.runtime m1 --env-file .env.development
```

第三个 PowerShell 窗口使用合成学生注册并登录。服务凭据只供后端使用。

```powershell
$d = 'http://127.0.0.1:8000/api/v1/d'
$m = 'http://127.0.0.1:8001/api/v1/m1'
$id = 'demo' + [guid]::NewGuid().ToString('N')
$pw = [guid]::NewGuid().ToString('N')
$reg = @{studentNumber=$id; email="$id@example.test"; password=$pw} | ConvertTo-Json
Invoke-RestMethod "$d/accounts/students" -Method Post -ContentType application/json -Headers @{'Idempotency-Key'=[guid]::NewGuid().ToString()} -Body $reg | Out-Null
$login = @{account=$id;password=$pw} | ConvertTo-Json
$session = Invoke-RestMethod "$d/sessions" -Method Post -ContentType application/json -Headers @{'Idempotency-Key'=[guid]::NewGuid().ToString()} -Body $login
$h = @{Authorization="Bearer $($session.accessToken)"}
(Invoke-RestMethod "$m/rooms?page=1&size=100" -Headers $h).items.Count
(Invoke-RestMethod "$m/rooms/101/seats?hasSocket=true&size=100" -Headers $h).items.Count
```

默认演示资料返回 9 和 20。以下操作会在开发库真实占用 101 教室 01 号座位一小时。默认开放时间下，21 点至 22 点没有新的整点可选，此时等待 22 点或运行隔离测试。

```powershell
$now = [DateTimeOffset]::UtcNow.ToOffset([TimeSpan]::FromHours(8))
if ($now.Hour -eq 21) { throw '请在 22 点开放次日预约后重试' }
$day = $now.Date
$hour = [Math]::Max(7, $now.Hour + 1)
if ($now.Hour -ge 22) { $day=$day.AddDays(1); $hour=7 }
$start = $day.AddHours($hour)
$from = $start.ToString('yyyy-MM-ddTHH:mm:ss') + '+08:00'
$to = $start.AddHours(1).ToString('yyyy-MM-ddTHH:mm:ss') + '+08:00'
$query = @{roomId='101';seatId='10101';startAt=$from;endAt=$to}
Invoke-RestMethod "$m/availability" -Headers $h -Body $query -Method Get
$key = [guid]::NewGuid().ToString()
$headers = $h + @{'Idempotency-Key'=$key}
$result = Invoke-RestMethod "$m/reservations" -Headers $headers -Method Post -ContentType application/json -Body ($query | ConvertTo-Json)
$result
$op = Invoke-RestMethod "$m/operations/$key" -Headers $h
$op
if ($op.status -eq 'SUCCEEDED') { Invoke-RestMethod "$m/reservations/$($op.resultId)" -Headers $h }
Invoke-RestMethod "$m/reservations/my?page=1&size=20" -Headers $h
```

M101～M103 通过 HTTP 读取 D03、D05、D06。公开时间轴不包含预约人。M104 校验 D01/D02、D04、D40 和本人月资格，D07 最终裁决。201 返回 RESERVED。202 通过 Location 或 M112 继续查询，保留原 key。409 检查冲突或同键换内容，422 检查整点、开放窗口及上限，401/403 检查身份权限，503 检查迁移、D 地址和服务凭据。M105 按本人、日期、状态分页，M106 仅本人。

## 数据和恢复

[m1_001](../../database/migrations/m1_001_reservations.sql) 分开保存请求与确认预约，不存登录令牌。迁移重复跳过，拒绝外库、未知版本和改写脚本。失败回滚，升级前备份，已共享版本用后续迁移修复。

网络调用前保存创建及关闭编号。每两秒扫描未完成记录，发送中超过 15 秒也会核查。D13 成功后以 D08 检查来源、时段、学生和座位。未查到原请求时先转为待关闭，D14 确认已封存和清理后才报失败。恢复时已到开始时间或资格不再满足也走同源清理。该保守处理及时间间隔是本分支实现选择，需评审。缺少服务地址或凭据时后台恢复不启动，health 仅表示进程存活。

## 2026-12-14 本地证据

- uv run --locked ruff check . 和 uv run --locked ruff format --check . 通过。
- uv run --locked pytest -q --tb=short --basetemp tmp/m1-full-a 当时 163 项通过。追加迁移保护及管理员调整上限测试后，uv run --locked pytest -q backend/modules/m1 tests/test_m1_http.py --tb=short --basetemp tmp/m1-b 共 9 项通过。存在 Starlette TestClient 弃用提示。
- 两个 Uvicorn 服务、独立 SQLite、真实学生和授权。固定 M1 校园时间验证前晚 22 点边界、同人重叠、抢座、相邻累计超过四小时、资格与隐私。隔离库触发器阻止写预约，重启恢复。另注入 D07 响应丢失和请求未送达，分别验证补存和封存。
- npm.cmd --prefix frontend run build 成功，npm.cmd --prefix frontend test 33 项通过。Edge 在临时同源环境打开现有查询页，提交匿名请求显示登录提示，切换整室输入框由 5 变 4。浏览器另带真实学生凭据请求 M101/M102，返回 9 室及 20 个插座座位。
- 待后续完成页面登录接入、取消签到、停用事件、违约结算及纠错。当前资格检查计入本月已标记 NO_SHOW 和已过签到截止仍未签到的 RESERVED，不写违约、不清理旧预约。未接入停用历史前可能暂时阻止应免责的学生。管理员违约核实未获可信授权映射，不能查看他人记录。未做 GitHub CI 或人工审核。
