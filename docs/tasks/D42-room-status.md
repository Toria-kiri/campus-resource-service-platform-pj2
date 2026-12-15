# D40～D43 配置与教室启停

基于 main 9ec3a41，对应 D-02、D-R03、D-R07、M1-R27/R28。D40 登录可读，D41 仅写新上限。D42 和 D43 共用教室版本，保存成功后页面须使用返回的新版本。D43 返回完整教室。409 时应重新读取后再决定是否提交。网络超时重试使用原请求键及原内容。

## 范围与评审

- D42 在同一次 SQLite 写入中更新教室、版本，并在 d_configuration_changes 的 room-status 记录保存操作者、原因、前后状态、生效时间及停用协调编号。写入失败整体撤销。重放返回原快照，最新状态查 D04。
- D07 在创建前核实停用、开放时间和维修限制。已成功的旧请求重放只返回原结果。启用不撤销维修。D06 展示停用。
- PROCESSING 表示已保存待协调意图。第 5 次需接入逐模块投递、恢复、D30/D31。第 11 次由 M1 受理并取消受影响预约、免违约、经 D18 通知，M2 负责整室业务。当前不能显示取消或邮件已完成。启用的 NOT_NEEDED 仅指本次启用。D30 当前权限范围缺管理员读取进度，前端接入前需共同评审。
- 沿用现有表和协议。请 D、M1、M2 及受影响方审核 ROOM_MANAGE 按教室授权、全校上限要求覆盖所有在册教室、重复目标状态使用新键返回 409、缩短开放时间影响未结束占用时保留原配置的做法。D41 的新预约上限由后续 M1 创建时核验。

## Windows PowerShell 手动验收

本地验证通过 `uv run --locked ruff check .`、`uv run --locked ruff format --check .` 和 `uv run --locked pytest -q --tb=short --basetemp tmp/d42-verified-14`（144 项通过，1 条测试客户端弃用提示）。以下命令已检查 PowerShell 语法，交互式操作待人工验收。

在仓库根目录新开终端 A。使用新建隔离库，保留终端输出的教室管理员用户编号。两个账号分别输入密码。

```powershell
$env:CAMPUS_ENV = 'development'
$env:D_DB_PATH = "tmp/d/d42-$([guid]::NewGuid()).sqlite3"
uv run --locked python -m database.migrate --env-file .env.example
uv run --locked python -m database.seed_demo --env-file .env.example
uv run --locked python -m backend.modules.d.provision --env-file .env.example --account idadmin --name Identity --email idadmin@example.test --identity-admin
uv run --locked python -m backend.modules.d.provision --env-file .env.example --account operator --name Operator --email operator@example.test
uv run --locked python -m backend.runtime d --env-file .env.example
```

终端 B 依次执行。默认 D 端口 8000。用第二个账号的编号授权，身份管理员不能给自己授权。

```powershell
$base = 'http://127.0.0.1:8000/api/v1/d'
$uid = Read-Host 'operator userId'
function Invoke-DConfigWrite($method,$path,$data,$token,$key = [guid]::NewGuid().ToString()) {
    $headers = @{'Idempotency-Key'=$key}
    if ($token) { $headers.Authorization = "Bearer $token" }
    Invoke-RestMethod -Method $method -Uri "$base/$path" -Headers $headers -ContentType 'application/json' -Body ($data | ConvertTo-Json -Depth 6)
}
function Get-DConfigToken($account) {
    $cred = Get-Credential -UserName $account -Message "D login $account"
    (Invoke-DConfigWrite POST sessions @{account=$account;password=$cred.GetNetworkCredential().Password} $null).accessToken
}
$admin = Get-DConfigToken idadmin
$op = Get-DConfigToken operator
Invoke-DConfigWrite PUT grants/demo @{subjectId=$uid;expectedVersion=0;permissions=@('ROOM_MANAGE');roomIds=@('101','102','103','201','202','203','301','302','303');reason='demo'} $admin
$h = @{Authorization="Bearer $op"}
$policy = Invoke-RestMethod "$base/reservation-policy" -Headers $h
$policy
Invoke-DConfigWrite PUT reservation-policy @{expectedVersion=$policy.version;maxHours=3;reason='demo'} $op
$room = Invoke-RestMethod "$base/rooms/101" -Headers $h
$room = Invoke-DConfigWrite PUT rooms/101/opening-windows @{expectedVersion=$room.version;openingWindows=@(@{start='08:00';end='21:00'});reason='demo'} $op
$room.openingWindows
$stop = @{expectedVersion=$room.version;disabled=$true;reason='demo'}
$result = Invoke-DConfigWrite PUT rooms/101/status $stop $op 'stop-101'
$result | ConvertTo-Json -Depth 6
Invoke-DConfigWrite PUT rooms/101/status $stop $op 'stop-101'
Invoke-RestMethod "$base/availability?roomId=101&seatId=10101&startAt=2030-01-01T09:00:00%2B08:00&endAt=2030-01-01T10:00:00%2B08:00" -Headers $h
Invoke-DConfigWrite PUT rooms/101/status @{expectedVersion=$result.room.version;disabled=$false;reason='resume'} $op
```

成功请求均为 200。上限从 4 变 3，开放时间变为 08:00～21:00。停用后 room.disabled 为 true，重复请求返回相同 coordinationId。D06 返回 available=false。启用返回 room.disabled=false。另用新请求键提交旧版本应为 409，身份管理员单独写入应为 403。

```powershell
Invoke-DConfigWrite PUT rooms/101/status $stop $op
Invoke-DConfigWrite PUT rooms/101/status $stop $admin
uv run --locked pytest backend/modules/d/tests/test_config_api.py -q
```

401 检查登录，403 检查授权对象和教室范围，409 检查请求键、最新版本和仍有效的占用，503 检查 D 库路径与迁移。测试通过真实回环 HTTP 登录、授权和读写独立 SQLite，并注入配置记录写入故障检查回滚。

## 第 16 次

D-DATA、D-CODE，基于 main `aaeb3fe`。M1 管理端复用 D01、D03、D35 和 D40～D43。见[手动验收](../../frontend/README.md#管理员配置与签到码)。未改变接口、数据库、权限或业务规则，待人工验收。

- 变更前显示影响，提交原因、原版本和请求编号。发生 409 时重读，网络结果不明时保留原请求。D42 回执只代表该次操作，D03 刷新教室现状。当前 D30 仅面向后台服务，管理员不能查看最新逐模块进度。若需实时查询，建议由 D 按教室管理权限提供只读结果，仅返回处理阶段和更新时间，先由 D、M1、M2 及受影响方评审。未借用服务凭据，未核验实际取消或邮件送达。
- 本地 `uv run --locked ruff check .` 和 `uv run --locked ruff format --check .` 通过。`uv run --locked pytest -q --tb=short --basetemp tmp/m116-verified1` 183 项通过，含真实 SQLite 和 HTTP，已有 Starlette 弃用警告。复跑请另用空临时目录。
- `npm.cmd --prefix frontend run build` 及 `npm.cmd --prefix frontend test` 通过，61 项含新增 6 项。覆盖权限分离、分页、输入、响应丢失重试、回执错配、403/409、签到码跨室与换日边界。
- 用真实 Edge、Vite、隔离 M1/D 数据库及 HTTP 验证。1140 像素宽下将上限改成 3，有 09:00 预约时改为 10:00 开放被拒，仍为 07:00，改为 08:00 成功。360 像素宽下验证返回修改、确认停用、协调编号、重新启用、当日码显示和切室隐藏。等待退出请求完成后以学生重新登录，展示页拒绝访问。受控时间下执行，本地浏览器脚本未纳入 CI。
