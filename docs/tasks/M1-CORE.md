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

## 第 9 次

M1-CORE / M1-ADMIN 分支 feat/M105-M113-history-admin，基线 07dd115（#50）。按 M1-F06、R15、R22、R25、R26、ADR-0003/0005/0006 和现有契约实现。待 M1、D 身份负责人及非作者人工审核。未更改公共接口参数、业务要求和审批状态。

### 运行和手动检查

沿用上方开发环境与合成学生。先备份本机开发库，停止旧版 M1，运行以下命令。D、M1 和前端分别在独立终端启动。

```powershell
uv run --locked python -m backend.modules.m1.migrate --env-file .env.development
uv run --locked python -m backend.runtime d --env-file .env.development
uv run --locked python -m backend.runtime m1 --env-file .env.development
npm.cmd --prefix frontend ci
npm.cmd --prefix frontend run dev
```

- 打开 Vite 输出地址下的 /#/seats。使用上方注册的 $id、$pw 登录。此页只支持从已有记录再约，首次预约按第 7 次的 M104 示例创建。登录凭据仅保留在页面内存。
- 在“我的预约”选日期、状态并查询。按计划开始日期筛选，包含首尾日期，每页十条。选择“详情与再约”，重新输入日期和整点时段。M106 提供原座位，M104 重新检查资格、开放时间、限制和冲突。成功新增一条记录，冲突不换座、不改历史。202 或网络异常时在原页面核实原请求。
- M110 显示当月已确认次数及能否新约。沿用 M104 已过截止但尚未结算的保护，待核实记录可能暂时阻止新约，不进入正式次数。M111 在“违约与更正”按计划开始月份查本人记录，不填月份查询全部。每笔预约最多一次违约，因此以预约编号标识违约，发生时间为计划开始后 15 分钟。查询不生成处罚。
- 身份管理员通过 D28 或角色向测试管理账号显式授予 M1_REPORT_READ，范围仅 101。重新登录进入“教室预约记录”，起止日期必填。选同一天查看 D06 时间轴，留空座位号查看整室占用和限制，输入 1 查看 10101 的状态。M113 仅列对应个人预约，不统计人数。改查 102 应返回 403。授权变更后后端逐次核验，菜单刷新需重新登录。
- M1_VIOLATION_READ 单独授予核实人员，M106 只开放范围内已违约或已更正的预约详情，其他人的无关记录返回 404。M113 的查询权不提供此权限。两个名称是本分支在 D 权限目录中的实现映射，无默认授权，不启用 M116/M117 人工更正。

用前文的 $m 和 $h 可直接检查学生接口。$managerHeaders 使用已获授权管理账号通过 D 登录取得的 Bearer 请求头。示例日期按实际预约调整。

```powershell
Invoke-RestMethod "$m/eligibility" -Headers $h
Invoke-RestMethod "$m/violations/my?month=2026-12&page=1&size=10" -Headers $h
Invoke-RestMethod "$m/reports/reservations?roomId=101&seatId=10101&dateFrom=2026-12-01&dateTo=2026-12-31&page=1&size=10" -Headers $managerHeaders
```

### 数据与验证

m1_003 新增查询索引、更正依据表以及每月清理进度表。已有预约与旧迁移保留，失败回滚，已共享迁移用新版本修复。后续任务写入 NO_SHOW、更正信息和清理进度，查询只读。清理未登记时显示 NONE。未实现定时结算、邮件、自动清理或维修纠错。

2026-12-14 本地执行结果：

- uv run --locked pytest -q --tb=short --basetemp tmp/m109-full 共 175 项通过，有既有 Starlette TestClient 弃用提示。uv run --locked ruff check . 与 uv run --locked ruff format --check . 通过。
- tests/test_m1_http.py 使用真实 Uvicorn、D 登录与授权、独立 SQLite 验证同座再约冲突、分页隔离、越权和撤权。违约、更正、清理阶段使用隔离 M1 库构造后续任务的输出，未执行后续任务。
- Edge 无头浏览器连接 Vite、实际 D 和 M1，隔离测试时钟下登录学生，从已取消的 10101 预约选择 10:00 至 11:00，新旧记录同时存在。管理员浏览同日 101 教室 01 号预约和时间轴，改查未授权的 102 后提示错误并清空列表。
- npm.cmd --prefix frontend run build 成功，npm.cmd --prefix frontend test 共 35 项通过。重新抓取 origin/main 仍为 07dd115，git diff --check origin/main 通过。未提交、推送或创建 PR，GitHub CI 与人工审核待进行。

## 第 10 次

分支 `feat/M1-background-reminders-violations`，基线为 `072cf3c`。新增 `m1_004_background.sql`，保存提醒、超时取消、系统清理和通知交接状态。后台每两秒扫描一次，但判断使用预约时间，不使用扫描时间代替业务边界。

提醒会在开始前 15 分钟和开始后 10 分钟创建。发送前重新读取预约状态。已签到、已取消、已完成或已经失效的提醒不会发送。达到开始后 15 分钟时，M1 先通过 D09 释放本来源占用，确认成功后才写入 `NO_SHOW` 和违约事实。第三次 `NO_SHOW` 后，M1 清理该学生其他有效预约，写成 `SYSTEM_CANCELLED`，不新增违约。

通知通过 D18 的公开 HTTP 接口提交，使用稳定事件编号去重。D18 当前在 main 中仍只有契约，没有可运行实现。本分支用真实 M1/D HTTP、隔离 SQLite 和最小通知接收替身检查请求字段、重复事件和失败保留。邮件已接受不表示学生已读，通知失败不回滚预约结果。

迁移和测试命令如下。

```powershell
uv run --locked python -m backend.modules.m1.migrate --env-file .env.development
uv run --locked pytest -v backend/modules/m1 tests/test_m1_http.py
```

本地验证覆盖 15 分钟和 10 分钟边界、已签到后旧提醒不发送、D09 释放失败重试、第三次违约清理、重复扫描不重复违约及通知失败。未实现 D18 的真实邮件投递、邮箱服务商联调、M1 页面提醒中心和复杂重试。


## 第 11 次

2026-12-15，分支 `feat/M114-M115-stop-correction`，基线 `origin/main cf41484`。对应 M1-R18～R22、A06、A14。按现有契约实现，M1 新迁移和代码待人工评审。

D42 管理员停用整室或 D10 紧急维修后，D 用 M114 通知 M1。M1 比对 D31 原始事件和 D11 当前限制的实际解除时间，保存事件、请求编号和命中的预约。普通提示和计划施工不触发取消。首次返回 202，D 通过 M115 查询进度。M1 关闭在途请求，核对每笔原占用并只释放剩余时段，确认清理和本地通知记录后才返回 COMPLETED。重试时通过 D08 核实已释放部分。邮件失败不回滚取消。

例如 09:00 开始，09:17 收到 09:12 或 09:15 生效的停用，保留原计划和更正记录，撤销该次违约。09:15:01 才生效则保留违约。M110、M111 和创建校验均按更正后的记录查询，旧预约不会复活。已签到的预约保留签到时刻，并记录实际终止时间。只向页面显示取消原因，原始事件和来源留在 M1 内部。

### 开发验证

在独立开发环境按根 README 配置并初始化 D。D 与 M1 配置一致的 D_M1_SERVICE_TOKEN 和 M1_D_SERVICE_TOKEN，两方向凭据必须不同。检查 M1_BASE_URL 与 D_BASE_URL 能从对方进程访问。备份已有 M1 开发库后执行以下命令，两个服务分终端运行。

```powershell
uv run --locked python -m backend.modules.m1.migrate --env-file .env.development
uv run --locked python -m backend.runtime d --env-file .env.development
uv run --locked python -m backend.runtime m1 --env-file .env.development
```

m1_005 仅增加 M1 表及索引。失败时检查迁移版本、路径和写权限后重试，已共享版本用新脚本向前修复，不删库降级。

- `uv run --locked pytest -q --tb=short --basetemp tmp/m111-full` 183 项通过。细分更正通知后重跑 `uv run --locked pytest -q tests/test_m1_http.py backend/modules/m1/tests --tb=short --basetemp tmp/m111-final` 27 项通过。两次都有既有 Starlette 弃用警告。复跑请换用未占用的临时目录。
- `uv run --locked pytest -q tests/test_m1_http.py -k test_stop` 可复核隔离 SQLite、真实 D/M1 HTTP、自动投递及 D30 进度、跨座位隔离、多来源、乱序解除、重复与伪造、截止边界、资格恢复和在途创建。测试注入 D09 执行成功后响应丢失，确认回执先保持处理中，恢复后每笔占用只释放一次。
- `uv run --locked ruff check .` 和 `uv run --locked ruff format --check .` 通过。前端 `npm.cmd --prefix frontend run build` 通过，`npm.cmd --prefix frontend test` 35 项通过。
- Edge 无头浏览器连接 Vite 与隔离的真实 D、M1，在受控时间下用合成学生账号登录 /#/seats，确认当月剩 2 次违约。选择“违约与更正”查询，打开已更正的关联预约，显示系统取消且不计违约。
- 该阶段 D18 尚未接通，后续已完成[本地邮件验证](D-MAIL-AUDIT.md)。M1 保存系统取消或违约更正通知并尝试交接，未验证实际邮件投递。未改公共契约、D、M2、M3 或页面。

## 第 12 次

2026-12-15，分支 `feat/M1-frontend-navigation`，基线 `origin/main 4a95193`。复用 Vue 和现有地址导航。学生、教室查询管理员和整室申请人共用[座位预约登录入口](../../frontend/README.md#座位预约导航)，不修改 M2、M3 业务页面、后端、迁移或契约。AI 实现待非作者人工验收。

D33 登录后用 D01 读取权限。D01 没有列出学生默认的个人预约权限，因此用 D03 个人用途查询确认学生入口，保留禁约期间查看历史的能力。403 不开放对应入口，服务故障单独报错。M110 只负责当前资格。管理员需有 M1_REPORT_READ，具体教室仍由 M113 校验。用户凭据只放当前页面内存，401 清除身份，退出时使用 D34。M103/M202 查询使用同一登录凭据，分别校验返回的教室、座位和时段。整室默认查询 07:00～08:00，避免旧默认 15 小时超过 M2 单次上限。

### 验证证据

- `npm.cmd --prefix frontend run build` 通过。执行 `npm.cmd --prefix frontend test`，40 项通过。覆盖权限分流、原地址、未授权直达、无效身份、非 JSON 错误、同源凭据、重复请求编号、错误快照等。
- `uv run --locked ruff check .` 和 `uv run --locked ruff format --check .` 通过。执行 `uv run --locked pytest -q --tb=short --basetemp tmp/m112-full`，183 项通过，已有 Starlette 弃用警告一项。复跑用新的临时目录。
- Edge 无头浏览器使用 Vite、本机 D/M1/M2 真实 HTTP 和独立测试 SQLite，合成账号及受控预约时间。桌面 1160 像素和窄屏 360 像素验证登录、预约记录与管理查询，320 像素检查整室结果宽度。浏览器调试脚本仅用于本地检查，未纳入 CI。
- 复核步骤：学生先输错误密码再登录，查看个人预约，切到违约与更正，再查 101 教室 01 号座位。直接打开管理员地址应被拦截，后退恢复查询入口。退出后用只授权 101 的查询账号查有记录的同一天，先查 101，再查 102，确认提示无权且旧结果消失。进入整室申请再返回须重新登录。用授权整室申请账号查询 101 教室，确认返回整室时段和查询时间。
- 本阶段不新增选座创建页、签到操作页或管理员配置页。未验证 M3 报修流程或全站单点登录。

## 第 13 次

2026-12-15，分支 `feat/M101-M103-seat-map`，基线 `origin/main 8850012`。M1-F01～F03 和 F04 时间选择，对应 M101～M103、D06、D40。沿用现有身份和公开契约，未改业务规则、数据库或后端。AI 实现待人工验收。

- 学生登录后默认打开[找座位](../../frontend/README.md#学生找座位)。管理员及原查询地址保留。按位置或编号查教室，展示容量、开放区间及停用状态。插座筛选使用 M102 返回的 hasSocket，保留座位在图上的位置。演示布局并非真实学校平面图。
- 整室查询不包含单座占用，选定教室和日期后逐座读取开放区间，最多并行 4 个 M103 请求。切换教室或日期取消旧请求。不同座位的查询时刻可能不同，切换时段复用当前结果，手动刷新重新查配置与状态。预约提交留给后续阶段。
- 按实际交叠区间显示状态，维修和停用优先于整室，整室优先于个人。普通提示单独展示。点击小时查看公开原因和具体起止时间，未知结束时间保留提示。不展示他人预约信息。

### 验证记录

- `npm.cmd --prefix frontend run build` 通过。`npm.cmd --prefix frontend test` 46 项通过。新增分页异常、跨室数据、11:10 边界、重叠限制、开放时段、预约窗口、并发上限和旧响应隔离等检查。
- `uv run --locked ruff check .` 和 `uv run --locked ruff format --check .` 通过。`uv run --locked pytest -q --tb=short --basetemp tmp/m113-map-full` 183 项通过，已有 Starlette 弃用警告一项。复跑请使用新的临时目录。
- Edge 无头浏览器连接 Vite、真实 M1 和 D、隔离 SQLite 与合成账号。逐间核对 9 室、450 个唯一座位、180 个插座。101 室 09:00～10:00 的测试场景中 03 维修、09 已约、48 席空闲，普通提示不阻断。检查 15 个小时格、20 席有插座和 30 席无插座、楼层搜索、快速切换、无匹配项、返回我的预约及 1160、360、320 像素宽度。
- 故障检查在浏览器中仅阻断 10108 的查询，确认仅 1 席未知，恢复网络并点击重试后重新显示正确状态。浏览器脚本和截图为本地验证资料，未纳入 CI。整室占用与多来源配色使用前端自动化用例验证。

## 第 14 次

2026-12-15，分支 `feat/M104-M107-student-reservations`，开发依据 `origin/main f549a86`。覆盖 M1-F04/F05、R10/R11/R25、A10/A12。复用 M104～M107、M110、M112。仅 M1 前端、测试及文档，不变更公共业务、接口、架构和数据库。AI 变更待非作者审核。

[操作步骤](../../frontend/README.md#学生预约与取消)。座位图、历史再约和取消共用确认框。单次操作保留请求编号，未核实时阻止重复写入。收到 202 或网络结果未知时以 M112 核实，未查到也不视为失败。只允许按原内容原编号重试。冲突保留原选择并刷新座位状态。取消同时检查后端允许的操作、预约版本和开始前 15 分钟的排他边界。前端时间提示依赖设备时钟，最终由服务器裁决。未新增签到或提前结束页面。

### 本地验证

- `uv run --locked ruff check .`、`uv run --locked ruff format --check .` 通过。`uv run --locked pytest -q --tb=short --basetemp tmp/m114-student` 183 项通过，有一项既有 Starlette 弃用警告。复跑请用新临时目录。
- `npm.cmd --prefix frontend run build` 和 `npm.cmd --prefix frontend test` 通过，51 项前端测试。新增 5 项覆盖取消截止与权限、丢失响应、原编号重试、取消版本及 202、冲突失败及错误回执。
- Edge 无头浏览器连接 Vite、真实 M1 与 D HTTP，使用独立 SQLite、合成账号和受控时间。桌面 1160 像素、窄屏 360 像素。另一名学生先约 101 室 09 号，原用户提交收到冲突并看到座位状态更新。15 号双击确认只发一次创建。浏览器丢弃已成功响应，切到我的预约后通过 M112 找回结果。
- 09:00 开始的预约在模拟浏览器时钟 08:45:00 不提供取消，08:44:59 可见。验证保留预约、确认取消。注入 D09 释放后响应丢失，M1 返回 202，页面先显示取消处理中，最终显示本人取消，原时段恢复空闲。随后原座再约 11:00 至 12:00，新旧记录均可见。隔离库核实共三笔预约（含另一学生）及一笔取消操作。浏览器调试脚本、截图仅作本地验证，未纳入 CI。

## 第 15 次

M1-CORE · 学生签到、提前结束、历史与违约。基于第 14 次本地提交 `8191b75`，待人工验收。[操作步骤](../../frontend/README.md#学生签到与历史)。

- M1-R12、R13 对接 M108、M109。页面同时核对时段与后端允许的操作，到达时间边界重新读取。签到码不写入网址、操作记录或本地存储。未知结果通过 M112 查询，未查到签到请求时提示重新核对，不能自动重发验证码。
- 沿用 M105、M106 查历史和详情、M104 再约、M110/M111 读取违约与资格。页面显示更正时间、原因和资格，不自行撤销违约或恢复预约。未改后端、公共契约、数据库和业务规则。
- 本地 `uv run --locked ruff check .`、`uv run --locked ruff format --check .` 通过。`uv run --locked pytest -q --tb=short --basetemp tmp/m115-student` 183 项通过，含真实 SQLite、HTTP，已有 Starlette 弃用警告。重复运行请使用新的空临时路径。
- `npm.cmd --prefix frontend run build` 通过，`npm.cmd --prefix frontend test` 55 项通过。新增四项覆盖签到起止、提前结束边界、首位零和错码、处理中与错误回执。
- 本地 Edge 无头浏览器两组通过，Vite 代理访问真实 M1 与 D，隔离 SQLite，使用受控测试时间。390 像素宽度下检查短码禁用、102 教室码被 101 拒绝、正确签到。1140 像素宽度下核对 09:05 提前结束，筛选历史后再约 11:00 至 12:00，清除筛选后两笔都在。360 像素宽度下验证迟到维修更正后显示两次有效违约、允许新约、关联记录系统取消，查空月份仍显示当月资格。初次脚本未清除历史筛选且复用调试端口，修正后两组同轮通过。临时浏览器脚本不纳入 CI。

## 第 17 次

2026-12-16，M1-ADMIN，基线 `133c1ef`，对应 M1-R26、A17。[手动验收](../../frontend/README.md#管理员预约查询与资源状态)。

- 从学生历史页拆出管理员查询，保留原地址。先由 M113 核实教室和查询条件，再读取 D06 的逐日状态。教室级只看整室，座位级同时看整室及指定座位。D06 反映查询时仍有效的资源记录，不能据此还原已解除占用的历史。预约历史以 M113 为准。未修改契约、后端、数据库或业务规则。
- 本地 `uv run --locked ruff check .`、`uv run --locked ruff format --check .` 通过。`uv run --locked pytest -q --tb=short --basetemp tmp/m117-verified1` 183 项通过，含真实 HTTP 和 SQLite，已有 Starlette 弃用警告。复跑请另用空临时目录。
- `npm.cmd --prefix frontend run build` 通过。`npm.cmd --prefix frontend test` 67 项通过。新增 6 项覆盖分页、跨日、筛选参数、授权、错误范围、故障和多来源状态。
- 本地 Edge 通过 Vite 访问真实 M1、D 和隔离 SQLite，使用受控时间。101 不支持整室申请，改用 202。通过 D 的服务接口准备整室占用和维修数据，未运行完整 M2 审批、M3 工单流程。1140 像素下验证 11 条记录分 10+1 翻页、切日、点击座位。360 像素下验证 15 号个人占用与整室活动、16 号无个人记录仍显示维修停用、普通提示、状态筛选。浏览器临时注入 D06 503 后保留列表，恢复请求后重新核实成功。超出授权范围被拒，学生不能直接访问。临时浏览器脚本未纳入 CI，待人工审核。
