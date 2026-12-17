# D-DATA：教室和座位查询

## D03 报修查询更新（2026-12-17）

依据 [M3 报修要求](../requirements/M3-requirements.md)和 [M301](../../contracts/operation-details.md)，`purpose=REPAIR` 按 D 身份层返回的 `M3_REPORT` 教室范围查询。先限制范围和楼栋，再分页。保留已停用的授权教室，返回原有预约用途和停用标记。无权限仍返回 403。未增加数据库字段或改变预约规则。

[身份测试](../../backend/modules/d/tests/test_identity.py)覆盖授权、分页、楼栋与撤权。[四服务联调](DELIVERY.md)覆盖停用后报修。下文的 REPAIR 503 及相应 PowerShell 预期均为修复前记录。

> 以下记录保留 D-DATA 当时状态。UserBearer 接入及仍待联调的服务查询范围见 [D-ID](D-ID.md)。

2026-12-08，现有 D-DATA 任务的 D03～D05 部分。AI 实现待人工验收，未提交、推送或创建 PR。

## 依据、范围与当前限制

开始时工作区干净，分支为 `feat/INIT-003-common-foundation`，HEAD 为 `71783f3`。本地 main 和保存的 origin/main 均为 `9efd180`，不包含 INIT-003；未联网核实远端，不声明 INIT-003 已合并。按本次授权在原工作区准备查询，未切分支。整理 PR 前由成员同步实际主线并安排分支；AI 不处理合并冲突。

依据 [D需求](../requirements/D-requirements.md) D-02、[M1需求](../requirements/M1-requirements.md) M1-F01/F02、[D OpenAPI](../../contracts/openapi/d.json) D03～D05、[公共字段](../../contracts/openapi/common.json)、[共同规范](../../contracts/conventions.md)、[ADR-0005](../adr/0005-public-layer-and-business-baseline.md)、[ADR-0006](../adr/0006-sqlite-foundation-and-runtime.md)、[验收A01](../acceptance/acceptance-2026-12-04.md)。复用 INIT-003 数据库、迁移与初始化，无新表、迁移、依赖或公共契约修改。

用户本轮明确：M2 的 D 身份功能尚未实现，先预留接入位置，实现我们的查询。以下区分必须保留：

- 已实现数据库读取、分页、位置/已明确用途/插座筛选、字段转换、输入校验、错误体和请求编号。
- 正式入口 `backend.modules.d.main:app` 缺少凭据返回 401；带 Bearer 也不能凭字符串认定身份，返回 503 `IDENTITY_DEPENDENCY_UNAVAILABLE`。尚不能完成真实身份下的 200/403 联调，不能宣称完整 D03～D05 已交付。
- `query_api.query_access` 是预留接入位置：M2 的真实能力须核实实际调用者、操作、用途和教室范围，再产生本次查询的授权范围。它不是登录接口，不保存账户、角色或身份副本。生产入口没有测试令牌开关，设置测试环境变量也不会放行。
- 为亲自检查查询，单独提供 `tests/d_query_sandbox.py`：真实 HTTP、真实隔离 SQLite，只有身份由测试替身提供。这不是 M2 服务，不实现 D01/D02，不是正式联调证据。
- 全部资料来自 `database/seeds/demo-resources.json`，是合成演示资料，不是学校真实布局。`hasSocket` 只表示插座属性；返回 `disabled=false` 也不能证明任何时段空闲。

## 具体接口

| 操作 | 路径 | 查询条件 | 成功返回 |
| --- | --- | --- | --- |
| D03 | `GET /api/v1/d/rooms` | `purpose`、`building`、`page`、`size` | RoomPage |
| D04 | `GET /api/v1/d/rooms/{roomId}` | 教室编号 | Room |
| D05 | `GET /api/v1/d/rooms/{roomId}/seats` | `hasSocket`、`page`、`size` | SeatPage |

分页从 1 开始，size 默认 20、最大 100，返回 `items/page/size/hasMore`，没有 total。先限制授权教室，再分页；编号稳定排序。building 按保存的位置文字精确匹配，用途 PERSONAL 读取个人用途标记，WHOLE_ROOM 读取整室用途标记。未传 hasSocket 返回全部；true 有插座，false 无插座。查询只读打开既有数据库，不迁移、不导入、不创建文件，也不按教室是否停用推断预约能力。

Room/Seat 字段与公共定义保持对应，包括开放区间、版本、启停和插座属性。容量读取数据库；本阶段不计算实时空闲容量。未实现的管理员修改接口不在本任务范围。

## 待 M2 和调用方确认的最小接入方案

1. M2 提供真实登录及 D01 当前用户查询。先使用 D01 契约核实用户，不能把任意 Bearer 或请求中的用户编号当身份。跨模块接入只走公开 HTTP，不引用 M2 内部代码或数据库。
2. M2 与 M1/M3 确认 D03～D05 的具体权限名称、用途与 roomScopes 的含义。比如仅获准查询 101 的管理员，翻第二页也不能看到 102；学生可访问九室不能因此获得管理权限。当前 Context 的 permissions 只是字符串数组，未定义这些字符串如何与用途对应，不能由本次实现编造。
3. D03～D05 同时允许 ServiceBearer，而 D01 仅接受 UserBearer；D02 需要 delegation/action/roomId，D03 的服务查询没有这些参数。须明确服务凭据如何核验、可查哪些教室及用途，才能实现服务调用成功路径。不把服务凭据转当用户凭据，也不增加未经批准的请求头或接口。
4. D 的 `query_access` 接入审核后的能力，每次根据实际操作和查询用途提供已授权的教室集合。无权限拒绝；列表范围过滤后分页；M1/M2/M3 继续只调用公开的 D03～D05，不访问 D 表。

这些事项影响 M2（身份提供方）、M1（个人用途查询）、M3（报修选座及服务查询）和 D 的鉴权边界；需相关负责人共同检查。没有在本次修改契约或代填批准。正式身份接入后，仍需补充真实注册/登录、用户/服务凭据及权限变化的网络联调证据。当前无法给出真实登录取令牌的命令，因为 D33 尚未实现。

另一个待确认点：Purpose 枚举含 `REPAIR`，但 Room.purposes 和现有数据库/演示资料只保存 PERSONAL、WHOLE_ROOM。例：M3 传 purpose=REPAIR 查 101，是允许按报修范围查看所有教室，还是只查明确登记维修用途的教室？建议它表示报修查询范围，不新建维修业务资料；但尚未批准，不能擅自选定。此参数当前明确返回 503 `QUERY_POLICY_UNAVAILABLE`，不冒充空结果。需 M1/M2/M3 检查后再落实；PERSONAL/WHOLE_ROOM 不受此缺口影响。

## PowerShell 手动检查

在仓库根目录执行。以下使用已安装的 `.venv`；新成员先按根 README 执行 `uv sync --locked --dev`。端口示例使用 18000，避免占用正式默认端口 8000。

### 1. 正式开发配置与启动

已有 `.env.development` 不覆盖。这里初始化的是你自己的开发库，不能把配置改成共享库或生产库。

```powershell
if (-not (Test-Path -LiteralPath .env.development)) {
    Copy-Item -LiteralPath .env.example -Destination .env.development
}
$python = (Resolve-Path .venv/Scripts/python.exe).Path
& $python -m database.migrate --env-file .env.development
if ($LASTEXITCODE -ne 0) { throw '迁移失败，停止检查' }
& $python -m database.seed_demo --env-file .env.development
if ($LASTEXITCODE -ne 0) { throw '初始化失败，停止检查' }
& $python -m backend.runtime d --env-file .env.development
```

另开终端访问 `http://127.0.0.1:8000/health`，应 200；`/ready` 应 200 且 scope=d_foundation。它们不检查身份是否可用，也不证明演示资料已导入。未登录查询返回 401；目前任何 Bearer 都不能完成真实身份核实，查询返回 503，不应据此判断 SQLite 查询失败。正式查询成功需上述 M2 能力；下面用隔离身份替身检查我们的部分。

### 2. 准备独立的查询检查库

以下各段在**同一个 PowerShell 窗口**连续执行。每次新建一个独立目录，不覆盖原开发库。测试凭据随机生成，仅供隔离身份替身使用，没有真实账户或角色。不要复制它们到正式配置。

```powershell
$python = (Resolve-Path .venv/Scripts/python.exe).Path
$run = [guid]::NewGuid().ToString('N')
$env:CAMPUS_ENV = 'test'
$env:D_DB_PATH = "tmp/d-query-sandbox/manual-$run/db.sqlite3"
$env:D_QUERY_SANDBOX_TOKEN = [guid]::NewGuid().ToString('N')
$env:D_QUERY_SANDBOX_LIMITED_TOKEN = [guid]::NewGuid().ToString('N')
$env:D_QUERY_SANDBOX_DENIED_TOKEN = [guid]::NewGuid().ToString('N')
& $python -m database.migrate
if ($LASTEXITCODE -ne 0) { throw '隔离库迁移失败' }
& $python -m database.seed_demo
if ($LASTEXITCODE -ne 0) { throw '隔离库初始化失败' }
# 再执行一次，验证不会重复插入；后面通过 HTTP 核对数量。
& $python -m database.seed_demo
if ($LASTEXITCODE -ne 0) { throw '重复初始化失败' }
```

预期迁移成功、初始化两次均成功。隔离入口仅允许 CAMPUS_ENV=test 且 D_DB_PATH 位于仓库 tmp/d-query-sandbox 内，否则拒绝启动。主入口不导入这个测试文件。

### 3. 启动隔离检查服务并等待状态就绪

```powershell
$logDir = Split-Path -Parent $env:D_DB_PATH
$queryProcess = Start-Process -FilePath $python -ArgumentList @(
    '-m', 'uvicorn', '--app-dir', 'tests', 'd_query_sandbox:create_app',
    '--factory', '--host', '127.0.0.1', '--port', '18000', '--no-access-log'
) -WindowStyle Hidden -PassThru `
  -RedirectStandardOutput "$logDir/http.out.log" `
  -RedirectStandardError "$logDir/http.err.log"
$base = 'http://127.0.0.1:18000'
$headers = @{ Authorization = "Bearer $env:D_QUERY_SANDBOX_TOKEN" }
$started = $false
for ($attempt = 0; $attempt -lt 60; $attempt++) {
    if ($queryProcess.HasExited) { throw "启动失败，查看 $logDir/http.err.log" }
    try {
        $health = Invoke-RestMethod -Uri "$base/health"
        if ($health.status -eq 'ok') { $started = $true; break }
    } catch { Start-Sleep -Milliseconds 100 }
}
if (-not $started) { throw "服务未启动，查看 $logDir/http.err.log" }
Invoke-RestMethod -Uri "$base/ready" | Format-List
```

预期 ready、scope=d_foundation。若 18000 已被其他进程占用，请停止本次启动并另选空闲端口，同时修改 `$base`。不要误把其他服务的 health 当作本次启动成功。

### 4. 查询全部教室

```powershell
$response = Invoke-WebRequest -UseBasicParsing -Uri "$base/api/v1/d/rooms?page=1&size=20" -Headers $headers
$response.StatusCode
$roomPage = $response.Content | ConvertFrom-Json
$roomPage | ConvertTo-Json -Depth 8
```

预期 200、items 有九室、page=1、size=20、hasMore=false。名称为“演示自习室…”，不能当成真实学校资料。

### 5. 查询 101 详情、位置和用途

```powershell
$room101 = Invoke-RestMethod -Uri "$base/api/v1/d/rooms/101" -Headers $headers
$room101 | ConvertTo-Json -Depth 8
$building = [uri]::EscapeDataString($room101.building)
$sameBuilding = Invoke-RestMethod -Uri "$base/api/v1/d/rooms?building=$building&page=1&size=20" -Headers $headers
$sameBuilding | ConvertTo-Json -Depth 8
if (@($sameBuilding.items).Count -ne 3) { throw '按位置查询结果应为三间' }
Invoke-RestMethod -Uri "$base/api/v1/d/rooms?purpose=WHOLE_ROOM&page=1&size=20" -Headers $headers | ConvertTo-Json -Depth 8
```

均预期 200。101 的 roomId/code 为 101，capacity/effectiveCapacity=50，默认开放 07:00～22:00。同位置三室；WHOLE_ROOM 为 202、203、301、302、303 五室。读取基础资料不表示这些教室或座位当前可预约。

### 6. 分页查全 101 的 50 个座位

下面函数循环读取 hasMore，不依赖第一页包含所有内容。请求失败直接抛错，不把失败当空列表。

```powershell
function Get-DQueryItems {
    param([string]$Path, [string]$Extra = '')
    $page = 1
    do {
        $result = Invoke-RestMethod -Uri "$base${Path}?page=$page&size=13$Extra" -Headers $headers
        $result.items
        $page++
    } while ($result.hasMore)
}
$seats101 = @(Get-DQueryItems '/api/v1/d/rooms/101/seats')
$seats101.Count
$seats101 | Select-Object seatId, roomId, code, hasSocket
```

每次请求应 200，四页分别 13/13/13/11 席，hasMore 分别 true/true/true/false；共 50 席，seatId 从 10101 到 10150，roomId 都是 101。

### 7. 筛选 101 有插座和无插座的座位

```powershell
$socket101 = @(Get-DQueryItems '/api/v1/d/rooms/101/seats' '&hasSocket=true')
$plain101 = @(Get-DQueryItems '/api/v1/d/rooms/101/seats' '&hasSocket=false')
$socket101.Count
$plain101.Count
$socket101 | Select-Object seatId, code, hasSocket
```

预期 20 和 30；有插座是 01～20 号。false 不等于未传条件，未传应为 50。

### 8. 遍历教室和座位分页，核对 450/180/270

```powershell
$rooms = @(Get-DQueryItems '/api/v1/d/rooms')
$allSeats = @()
$socketSeats = @()
$plainSeats = @()
foreach ($room in $rooms) {
    $path = "/api/v1/d/rooms/$($room.roomId)/seats"
    $seats = @(Get-DQueryItems $path)
    if ($seats.Count -ne 50) { throw "教室 $($room.roomId) 座位数错误" }
    if (@($seats | Where-Object { $_.roomId -ne $room.roomId }).Count -ne 0) { throw '座位混入其他教室' }
    $allSeats += $seats
    $socketSeats += @(Get-DQueryItems $path '&hasSocket=true')
    $plainSeats += @(Get-DQueryItems $path '&hasSocket=false')
}
$unique = @($allSeats.seatId | Sort-Object -Unique)
$socketUnique = @($socketSeats.seatId | Sort-Object -Unique)
$plainUnique = @($plainSeats.seatId | Sort-Object -Unique)
[pscustomobject]@{
    Rooms = $rooms.Count; Seats = $allSeats.Count; UniqueSeats = $unique.Count
    Sockets = $socketSeats.Count; UniqueSockets = $socketUnique.Count
    WithoutSockets = $plainSeats.Count; UniqueWithoutSockets = $plainUnique.Count
} | Format-List
if ($rooms.Count -ne 9 -or $allSeats.Count -ne 450 -or $unique.Count -ne 450 -or
    $socketSeats.Count -ne 180 -or $socketUnique.Count -ne 180 -or
    $plainSeats.Count -ne 270 -or $plainUnique.Count -ne 270) { throw '数量不符' }
```

预期 9/450/450/180/180/270/270。这是在真实网络上执行 SQLite 查询，身份仍是测试替身。

### 9. 错误、空页和权限检查

以下函数同时适用 Windows PowerShell 5.1 和 PowerShell 7，只显示错误状态和公开错误信息。

```powershell
function Show-DQueryError {
    param([string]$Path, [hashtable]$RequestHeaders = @{})
    try {
        $r = Invoke-WebRequest -UseBasicParsing -Uri "$base$Path" -Headers $RequestHeaders
        [pscustomobject]@{ Status = [int]$r.StatusCode; Body = $r.Content } | Format-List
    } catch {
        if ($null -eq $_.Exception.Response) { throw }
        [pscustomobject]@{ Status = [int]$_.Exception.Response.StatusCode; Body = $_.ErrorDetails.Message } | Format-List
    }
}
Show-DQueryError '/api/v1/d/rooms/999' $headers
Show-DQueryError '/api/v1/d/rooms/101/seats?hasSocket=other' $headers
Show-DQueryError '/api/v1/d/rooms?size=101' $headers
Show-DQueryError '/api/v1/d/rooms'
Show-DQueryError '/api/v1/d/rooms' @{ Authorization = 'Bearer invalid-test-value' }
Show-DQueryError '/api/v1/d/rooms' @{ Authorization = "Bearer $env:D_QUERY_SANDBOX_DENIED_TOKEN" }
$limitedHeaders = @{ Authorization = "Bearer $env:D_QUERY_SANDBOX_LIMITED_TOKEN" }
Show-DQueryError '/api/v1/d/rooms/102/seats' $limitedHeaders
Invoke-RestMethod -Uri "$base/api/v1/d/rooms?page=1&size=1" -Headers $limitedHeaders | ConvertTo-Json -Depth 8
Invoke-RestMethod -Uri "$base/api/v1/d/rooms/101/seats?page=99&size=13" -Headers $headers | ConvertTo-Json -Depth 8
Show-DQueryError '/api/v1/d/rooms?purpose=REPAIR' $headers
```

依次预期：422、422、422、401、401、403、403、200（仅 101，hasMore=false）、200（items 空且 hasMore=false）、503 QUERY_POLICY_UNAVAILABLE。错误体含 code/message/requestId，参数错误另含 fieldErrors，响应头含 X-Request-Id。这里 401/403 成功拒绝的带凭据路径由**测试身份替身**提供，不是实际 M2 验证。

999 不在当前 RoomId 枚举，按契约属于非法编号，返回 422。合法编号但数据库缺少对应教室才是 404。要亲自检查 404，可以另建只有结构、尚未导入资料的隔离库，启动在 18001；不删除已有开发资料：

```powershell
$populatedPath = $env:D_DB_PATH
$env:D_DB_PATH = "$logDir/empty.sqlite3"
& $python -m database.migrate
if ($LASTEXITCODE -ne 0) { throw '空库迁移失败' }
$emptyProcess = Start-Process -FilePath $python -ArgumentList @(
    '-m', 'uvicorn', '--app-dir', 'tests', 'd_query_sandbox:create_app',
    '--factory', '--host', '127.0.0.1', '--port', '18001', '--no-access-log'
) -WindowStyle Hidden -PassThru `
  -RedirectStandardOutput "$logDir/empty.out.log" `
  -RedirectStandardError "$logDir/empty.err.log"
$env:D_DB_PATH = $populatedPath
$savedBase = $base
try {
    $base = 'http://127.0.0.1:18001'
    $emptyStarted = $false
    for ($attempt = 0; $attempt -lt 60; $attempt++) {
        if ($emptyProcess.HasExited) { throw '空库检查进程退出，请查看 empty.err.log' }
        try {
            $null = Invoke-RestMethod -Uri "$base/health"
            $emptyStarted = $true; break
        } catch { Start-Sleep -Milliseconds 100 }
    }
    if (-not $emptyStarted) { throw '空库检查服务未启动' }
    Show-DQueryError '/api/v1/d/rooms/101' $headers
    Show-DQueryError '/api/v1/d/rooms/101/seats' $headers
} finally {
    $base = $savedBase
    if (-not $emptyProcess.HasExited) { taskkill.exe /PID $emptyProcess.Id /T /F }
}
```

预期两次均 404 `ROOM_NOT_FOUND`，不是空座位列表。自动测试另覆盖数据库缺失、损坏、未知新迁移和丢失开放配置，均明确失败而非假空列表。

### 10. 停止检查与故障排查

```powershell
# 只结束本窗口启动的进程及其子进程；不按名称批量杀 Python。
if (-not $queryProcess.HasExited) {
    taskkill.exe /PID $queryProcess.Id /T /F
}
Remove-Item Env:D_QUERY_SANDBOX_TOKEN, Env:D_QUERY_SANDBOX_LIMITED_TOKEN, Env:D_QUERY_SANDBOX_DENIED_TOKEN
Remove-Item Env:CAMPUS_ENV, Env:D_DB_PATH
```

隔离库留在 tmp 中供检查，不自动删除或重置。重新执行第 2 节会生成另一个独立目录。进程环境优先于 env-file，检查结束请清除以上变量后再启动正常开发服务。

- 连不上：先看启动日志和端口，不应当成空结果。
- 401：隔离检查凭据缺失/不匹配；不要把它拿去当正式登录凭据。
- 403：当前测试身份没有操作/教室权限；不要用放开正式权限解决。
- 422：检查编号、页码、size、用途、布尔参数。
- 503 IDENTITY_DEPENDENCY_UNAVAILABLE：启动的是正式入口，等待 M2；不能靠换测试令牌解决。
- 503 DATABASE_UNAVAILABLE：检查文件、访问权限、是否显式迁移；查询不会代建库。
- CODE_VERSION_TOO_OLD：更新到理解现有迁移的代码，不删除版本记录或重建数据库。
- 数量少于演示预期：检查位置/用途/插座筛选、分页及隔离库是否被修改；重复 seed 不会覆盖已修改标记，不能靠自动重置掩盖问题。

## 验证记录

2026-12-08 实现阶段的验证记录如下。下方命令已按当前测试目录更新，原运行结果和日期保留；2026-12-09 目录整理后的实际结果见本节末尾。

```text
.venv/Scripts/python.exe -m pytest backend/modules/d/tests/test_queries.py tests/test_d_queries_http.py tests/test_foundation.py backend/modules/m1/tests/test_health.py backend/modules/m2/tests/test_health.py -q --tb=short -p no:cacheprovider
.venv/Scripts/ruff.exe check .
.venv/Scripts/ruff.exe format --check .
git diff --check
```

- 47 项通过，13.50 秒；Ruff 检查通过，102 个 Python 文件格式符合。修改文档的 84 个本地文件链接均存在；diff 检查通过（Git 有正常 LF/CRLF 提示）。
- 实际数据库：九室，每室分页查全 50 席，450 个唯一编号、180 插座、270 无插座；按教室隔离、位置与用途、非法输入、空页、空座位列表、未知新迁移、缺库/坏库、配置缺失、读取无写入。修改 10101 的插座标记后为 19/31，重复初始化仍保留修改。
- 真实 HTTP：独立进程启动，使用回环网络请求读取全部教室与座位；正式入口也单独启动并验证缺凭据 401、无法核实凭据 503。身份替身覆盖的 401/403 不冒充正式身份验证。
- 手动步骤：提取本页隔离检查的 PowerShell 段落，在 Windows PowerShell 5.1 实际执行，退出码 0。输出 9/450/450/180/180/270/270，中文位置筛选三室，错误状态顺序为 422/422/422/401/401/403/403，空页正常，REPAIR 明确 503，独立空库两个请求均为 404。执行后清理本次启动的服务进程。日志保留于忽略目录 `tmp/d-query-manual-verify.log`，不提交测试库、日志或临时凭据。
- 初次检查发现 PowerShell 5.1 中文 JSON 解码问题，已为查询 JSON 响应明确 UTF-8，并在最终手动检查重新验证。Windows 测试结束会清理本次启动进程的子进程，避免仅终止虚拟环境启动器后遗留服务；沙箱不允许此进程操作时，获授权后在沙箱外验证，使用新隔离目录解决临时目录权限差异。
- 定向验证测试有效性：临时移除插座 SQL 过滤，测试因 50 不等于 20 失败；临时移除教室范围校验，测试因 200 不等于 403 失败。两处均恢复，并重跑上述 47 项通过。
- 唯一提示是仓库原有 Starlette/httpx TestClient 弃用警告，本任务未调整依赖。未跑无关 M3 全量业务/前端套件、Ubuntu CI 或真实身份联调；未声明这些检查通过。

测试分为实际数据库行为、身份替身下的接口检查、正式入口拒绝未核实身份三类；真实身份联调仍等待 M2。现有 CI 会自动收集新增测试，无需为此增加业务框架或改流水线。本次不改变需求、架构或公共字段，因此不修改 contracts、ADR 和 CHANGELOG；更新 CURRENT 的进展及任务/运行说明，不将实现进展当作新规则。

### 2026-12-09 目录整理

依据用户明确要求整理，不修改业务规则。当前分支仍为 feat/INIT-003-common-foundation，保留上一轮未提交查询实现；本地 main 已为 e048b11（PR #31），包含 INIT-003，与本分支已提交代码的文件内容一致。没有切分支、提交、推送或处理冲突。

- D 内部查询和错误处理的 16 项参数化后用例移至 [模块测试](../../backend/modules/d/tests/test_queries.py)。
- 独立进程 HTTP、响应契约及隔离入口保护的 2 项用例放在 [网络测试](../../tests/test_d_queries_http.py)，身份替身 [d_query_sandbox.py](../../tests/d_query_sandbox.py)保留原位置。因此本页 PowerShell 服务启动命令不需要改。
- 本文件和 INIT 记录、开发计划移至 docs/tasks；验收、业务决定、原始任务书与旧答复按 [docs目录](../README.md)分类。requirements 仅留五份需求和索引；同步根规则、目录说明、文档链接和契约中的文档来源路径，不修改接口字段。
- 上述新路径下的查询、网络、基础、M1/M2健康回归共 47 项通过，19.03 秒；pytest 能发现全部用例，未减少覆盖范围。仅保留原有 TestClient 弃用提示。
- 仓库默认 pytest 收集到 114 项，包含拆分后的模块与网络测试；本轮实际执行的是上述相关 47 项，不把收集结果写成全量测试通过。
- 检查 561 个本地 Markdown 文件链接，无缺失；未发现已移动文件的旧路径引用。原任务书逐字节一致，全部迁移脚本不变，全部 OpenAPI 对象除文档来源路径外不变；Ruff 检查及 110 个 Python 文件格式检查通过，git diff --check 通过。
- 目录调整仅改变位置与引用，不将历史记录中的“待评审”改写成已批准；M2 身份接入及 REPAIR 用途含义仍按原记录保留。
