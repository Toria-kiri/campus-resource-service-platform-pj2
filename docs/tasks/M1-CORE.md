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

## 第 8 次

基线 origin/main 91e1d89（#49），分支 feat/M107-M109-reservation-lifecycle。沿用 M1-CORE，覆盖 M1-R11～R13、R16、R23 及 R24 的到期和操作恢复部分。按 ADR-0003、0005、0006 使用独立 SQLite 及 D 公开 HTTP，不改公共契约。新增 M1 表和索引待人工审核。

### 开发库升级和检查

按上文准备独立开发环境。升级前备份，停下旧版 M1，执行以下命令。迁移失败先检查路径、版本和权限，成功应用后若有问题通过新版本修复，不重写 m1_001、不降级。服务启动不会自动迁移。

```powershell
uv run --locked python -m backend.modules.m1.migrate --env-file .env.development
uv run --locked python -m backend.runtime m1 --env-file .env.development
```

D 同样须运行，D_BASE_URL、M1_D_SERVICE_TOKEN 配置同上。时间测试可在任意时刻从仓库根目录单独运行，无需修改系统时钟。测试自行启动两个服务，在临时库生成合成学生和获准展示教室码的账号。

```powershell
uv run --locked pytest -v backend/modules/m1 tests/test_m1_http.py
```

手动验收沿用上文已确认成功的 $op、$m 和学生登录头 $h。以下命令准备本人预约及提交函数，每次新操作重新读取当前 version，超时重试保留原编号和原请求体。取消和签到用不同预约测试。

```powershell
$url = "$m/reservations/$($op.resultId)"
Invoke-RestMethod $url -Headers $h
function Send-ReservationAction([string]$Action, [hashtable]$Payload, [string]$RequestId) {
    $headers = $h + @{'Idempotency-Key'=$RequestId}
    Invoke-RestMethod "$url/$Action" -Method Post -Headers $headers -ContentType application/json -Body ($Payload | ConvertTo-Json)
}
```

1. M107 取消。09:00 开始时，08:44:59 仍可取消，08:45:00 起拒绝。成功返回 200、CANCELLED，随后从 M103 确认占用消失。

```powershell
$v = (Invoke-RestMethod $url -Headers $h).version
$actionId = [guid]::NewGuid().ToString()
Send-ReservationAction 'cancel' @{expectedVersion=$v} $actionId
```

2. M108 签到。改用另一条本人预约并更新 $url。由[获展示权限的管理员](D-CODE.md)读取当日教室码，学生仅输入。09:00 开始时窗口为 08:45:00 至 09:15:00 前。D17 在线核码，D08 核对原占用，D06 检查限制，最后在 M1 写入前复查本人、版本、窗口和日期。成功返回 CHECKED_IN 和 checkedInAt。错码或格式错误 422，修改编码再提交须换新请求编号。

```powershell
$v = (Invoke-RestMethod $url -Headers $h).version
$actionId = [guid]::NewGuid().ToString()
$digits = Read-Host '输入本教室六位码'
Send-ReservationAction 'check-in' @{expectedVersion=$v;code=$digits} $actionId
```

3. M109 提前结束。已签到且到达开始时刻、尚未到计划结束时可操作。成功返回 EARLY_FINISHED，actualEndAt 保存首次合法受理时间，endAt 保持原计划。另选已签到预约不操作，到期由恢复任务标记 COMPLETED，实际结束时间为计划结束时间。D 原占用在上界自然失效。

```powershell
$v = (Invoke-RestMethod $url -Headers $h).version
$actionId = [guid]::NewGuid().ToString()
Send-ReservationAction 'finish' @{expectedVersion=$v} $actionId
```

取消和提前结束均按原来源、占用编号和版本调用 D09。202 表示尚未确认，M112 可用 `Invoke-RestMethod "$m/operations/$actionId" -Headers $h` 查询。后台沿用首次时间及同一 D 请求编号重试，处理期间不允许再变更。409 检查预约版本、时间窗口、限制和请求编号。401 检查登录，404 核实本人归属，503 排查数据库、服务地址和凭据。

### 验证边界

- M1 不保存明文教室码或学生令牌。签到请求内容摘要使用服务凭据计算，凭据轮换后旧请求重放可能冲突，可按原编号查 M112 和本人记录。
- 只实现截止拒签。未签到自动取消、违约、邮件和可信停用纠错仍属后续任务，未签到预约不会被到期任务误判为已完成。D06 只能提供查询当时的限制，跨服务期间新发生的停用仍依赖 M114/M115 后续协调。
- 现有查询页未新增操作按钮，浏览器测试区分页面操作与带学生凭据的网络请求。

### 2026-12-14 本地验证记录

- uv run --locked ruff check . 和 uv run --locked ruff format --check . 通过，150 个文件符合格式。uv run --locked pytest -q --tb=short --basetemp tmp/m108-full-a 共 171 项通过。追加提前结束跨到期恢复测试后，uv run --locked pytest -q backend/modules/m1 tests/test_m1_http.py --tb=short --basetemp tmp/m108-extra 共 16 项通过。两组有重叠，均有既有 Starlette TestClient 弃用提示。
- 真实 HTTP、D 身份、D35 读码、D17 核验和独立 SQLite 通过。可控校园时间覆盖 08:44:59、08:45、09:14:59、09:15 和 09:15:01，以及核码后抵达截止。验证错误教室、重复并发、权限、单座停用与普通提示。11:10 提前结束后 D06 返回 UTC 03:10，按实际时刻比较一致。
- 旧库升级保留预约且重复迁移跳过。隔离库触发器强制 D09 成功后 M1 写入失败，确认 202 和操作互斥，重启能完成取消或按原时刻结束，已过计划结束仍保留真实结束时间。
- npm.cmd --prefix frontend run build 成功，npm.cmd --prefix frontend test 33 项通过。Edge 临时同源环境验证匿名查询提示、整室切换，并用真实学生凭据从浏览器查询 9 室及 20 个插座座位，提交 M107 返回 200 CANCELLED。
- git fetch origin main 复核基线未变，git diff --check origin/main 通过。未提交、推送或发起 PR，待 GitHub CI 和非作者人工审核。
