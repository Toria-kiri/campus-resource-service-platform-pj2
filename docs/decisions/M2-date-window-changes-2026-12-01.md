# M2 日期窗口与审批截止：本次完整修改清单

日期：2026-12-01。依据：用户要求按日期提前第3～7天申请，以及随后明确要求“在个人预约开放前完成终审及D占用确认”。本报告比较的是**本次任务开始时的工作区**与本次完成后的文件，不以Git HEAD为基准，因此不会把先前未提交的需求/接口草案混算成本次改动。差异中 `-` 是本次修改前、`+` 是修改后，`@@` 给出对应行号。

## 1. 规则变化

- 首次受理日期与使用日期均取Asia/Shanghai校园日期，使用日为受理日+3～+7天，含端点，不按小时；9月1日17:00可约9月4日08:00–10:00及9月8日合法时段，9月1/2/3/9日拒绝。
- 两级每级最多24小时，但共同上界为使用日前一天22:00；阶段截止取较早值。日期窗仅首次创建校验，审批与原请求恢复不重套。
- M2批准落库及D原子占用确认须严格早于该上界；22:00起不准新批/新建，确认中跨截止先核实并清理再过期。旧APPROVED响应晚到只查既有结果，不属于补批。
- D请求新增必填confirmBefore，D自己推导核对并返回confirmedAt；M2保存日期依据、finalizeBefore及approvedAt。仍保留D统一冲突裁决，不改变待审不占用、两级隔离、单次1–8小时及半小时起止。
- 契约包由0.1.0-draft修订为0.2.0-draft，新增必填字段属于草案破坏性变化，不能混用旧调用。没有业务实现/数据库变更，没有执行Git提交或发布。

## 2. 文件与行号索引

本次变更文件如下；本报告自身为额外新增的审阅入口。各文件下方附**完整本次差异**，包含JSON示例和验证脚本，不省略相关文件。

| 文件 | 变化 | 修改后首个相关行 | 主要内容 |
| --- | --- | --- | --- |
| [README.md](../../README.md) | 修改 | 8 | M2功能范围及草案版本说明同步 |
| [backend/modules/m2/README.md](../../backend/modules/m2/README.md) | 修改 | 2 | M2日期窗口与确认截止摘要同步 |
| [contracts/README.md](../../contracts/README.md) | 修改 | 1 | 草案版本与新增字段兼容入口 |
| [contracts/conventions.md](../../contracts/conventions.md) | 修改 | 1 | 日期/审批规则、兼容字段说明与版本更新 |
| [contracts/examples/03-conflict-and-privacy.json](../../contracts/examples/03-conflict-and-privacy.json) | 修改 | 1 | 合法日期示例及日期/截止边界，或场景索引更新 |
| [contracts/examples/05-room-approval.json](../../contracts/examples/05-room-approval.json) | 修改 | 1 | 合法日期示例及日期/截止边界，或场景索引更新 |
| [contracts/examples/11-m2-calendar-window.json](../../contracts/examples/11-m2-calendar-window.json) | 新增 | 1 | 合法日期示例及日期/截止边界，或场景索引更新 |
| [contracts/examples/12-m2-confirmation-cutoff.json](../../contracts/examples/12-m2-confirmation-cutoff.json) | 新增 | 1 | 合法日期示例及日期/截止边界，或场景索引更新 |
| [contracts/examples/README.md](../../contracts/examples/README.md) | 修改 | 18 | 合法日期示例及日期/截止边界，或场景索引更新 |
| [contracts/interface-inventory.md](../../contracts/interface-inventory.md) | 修改 | 1 | 仅契约包版本/修订日期同步，无新增端点 |
| [contracts/open-questions.md](../../contracts/open-questions.md) | 修改 | 15 | 已明确规则改为日期窗口及个人开放前确认 |
| [contracts/openapi/common.json](../../contracts/openapi/common.json) | 修改 | 579 | 申请日期/批准时刻、整室confirmBefore/confirmedAt及条件Schema |
| [contracts/openapi/d.json](../../contracts/openapi/d.json) | 修改 | 2 | D原子创建核对截止，返回真实确认时间，包版本更新 |
| [contracts/openapi/m1.json](../../contracts/openapi/m1.json) | 修改 | 2 | 仅统一包版本与修订说明，未改变这些模块操作规则 |
| [contracts/openapi/m2.json](../../contracts/openapi/m2.json) | 修改 | 2 | 创建及审批语义同步，包版本0.2.0-draft |
| [contracts/openapi/m3.json](../../contracts/openapi/m3.json) | 修改 | 2 | 仅统一包版本与修订说明，未改变这些模块操作规则 |
| [contracts/operation-catalog.json](../../contracts/operation-catalog.json) | 修改 | 174 | M203/M208/D07机器清单说明同步 |
| [contracts/review-checklist.md](../../contracts/review-checklist.md) | 修改 | 1 | 评审项补齐日期/终审/D截止边界 |
| [contracts/tools/validate_contracts.py](../../contracts/tools/validate_contracts.py) | 修改 | 4 | 新增示例日期/响应时间自洽检查，不执行业务逻辑 |
| [contracts/traceability.md](../../contracts/traceability.md) | 修改 | 1 | M2需求、Q05、T边界追踪及新示例入口 |
| [contracts/validation.md](../../contracts/validation.md) | 修改 | 1 | 更新12组/44次结构校验及11个日期例/10个申请快照的记录 |
| [contracts/workflows/resource-operations.md](../../contracts/workflows/resource-operations.md) | 修改 | 18 | 跨截止的核实、清理和过期协议改为finalizeBefore |
| [docs/adr/0003-unified-resource-ownership.md](../adr/0003-unified-resource-ownership.md) | 修改 | 34 | 历史ADR保留，新增0004关联/索引 |
| [docs/adr/0004-m2-calendar-booking-window.md](../adr/0004-m2-calendar-booking-window.md) | 新增 | 1 | 新决策，含候选比较、用户进一步确认、兼容与验收 |
| [docs/adr/README.md](../adr/README.md) | 修改 | 4 | 历史ADR保留，新增0004关联/索引 |
| [docs/architecture/data-ownership.md](../architecture/data-ownership.md) | 修改 | 1 | 日期错峰职责、持久化日期/成功时刻、D确认上界及公示，保留原子保护 |
| [docs/architecture/module-boundaries.md](../architecture/module-boundaries.md) | 修改 | 1 | 日期错峰职责、持久化日期/成功时刻、D确认上界及公示，保留原子保护 |
| [docs/requirements/M1-requirements.md](../requirements/M1-requirements.md) | 修改 | 231 | R17说明个人开放时从D公示已确认整室占用 |
| [docs/requirements/M2-requirements.md](../requirements/M2-requirements.md) | 修改 | 1 | V0.2；R06/R10/R11、状态表、P0范围、参数表及T05/T16/T22同步 |
| [docs/requirements/README.md](../requirements/README.md) | 修改 | 20 | 跨模块整室预约的时间窗口与公示追踪 |
| [docs/requirements/integrated-requirements.md](../requirements/integrated-requirements.md) | 修改 | 1 | M2日期窗口、终审/过期、Q05、冲突风险与来源版本同步 |
| [docs/decisions/requirements_confirm.md](requirements_confirm.md) | 修改 | 14 | 新增12月1日权威补充，替换Q05旧窗口与审批截止答复 |
| [tests/README.md](../../tests/README.md) | 修改 | 4 | 验证方向增加校园日期/22点边界 |

## 3. 完整逐文件差异

### README.md

M2功能范围及草案版本说明同步。

```diff
--- 任务前/README.md
+++ 任务后/README.md
@@ -8,14 +8,14 @@

 已初始化 Python 3.12 + uv 统一后端环境、M1/M2/M3 最小 FastAPI 入口、健康检查、pytest 与 Ruff，以及 Windows/Ubuntu 双平台基础 CI 配置。预约、审批、报修及 D 业务均未实现；没有数据库表、迁移、Docker 或部署配置。验证证据见 [INIT-002 任务记录](../requirements/docs/tasks/INIT-002-dev-environment.md)，Ubuntu CI 是否通过以 GitHub Actions 实际运行结果为准。AI 变更待人工验收。

-已整理 [统一接口契约草案](../requirements/contracts/README.md)：先评审接口清单和未决问题，再阅读 D/M1/M2/M3 OpenAPI、跨模块协议、示例及需求追踪。当前为 `0.1.0-draft`，待提供方与调用方共同评审；静态校验不代表业务实现、真实集成或接口冻结。
+已整理 [统一接口契约草案](../requirements/contracts/README.md)：先评审接口清单和未决问题，再阅读 D/M1/M2/M3 OpenAPI、跨模块协议、示例及需求追踪。当前为 `0.2.0-draft`（2026-12-01 M2日期窗口与确认截止修订），待提供方与调用方共同评审；静态校验不代表业务实现、真实集成或接口冻结。

 ## 功能范围

 | 模块 | 计划职责 |
 | --- | --- |
 | M1 自习座位预约 | 条件搜索、整点小时预约（单次固定最多 4 小时，无每日累计额度）、签到、提醒、违约、历史复用与运营查询 |
-| M2 整教室预约与审批 | 权限门槛、申请、多级通过/驳回、超时自动撤销、座位占用写回 |
+| M2 整教室预约与审批 | 按校园日期提前第3～7天申请、两级审批、使用日前一天22:00前完成终审及D占用确认、超时安全清理 |
 | M3 物业报修工单 | 故障上报、派单、维修中、超时升级、完工验收与评价、维修下架写回 |
 | D 公共层 | RBAC、主数据、统一资源占用/限制与原子冲突裁决、可用性查询、通知、操作审计 |

```

### backend/modules/m2/README.md

M2日期窗口与确认截止摘要同步。

```diff
--- 任务前/backend/modules/m2/README.md
+++ 任务后/backend/modules/m2/README.md
@@ -2,6 +2,6 @@

 需求详见 [M2 需求](../../../docs/requirements/M2-requirements.md)，答复以 [需求确认文件](../../../docs/decisions/requirements_confirm.md) 为权威。

-负责按教室授权的申请、两级隔离审批、超时、撤销和历史。创建采用滚动提前 2–336 小时、单次 1–8 小时和半小时边界；每级最多 24 小时且不晚于开始。待审不占用，终审向 D 请求整室占用，D 与本地记录均确认才批准。开始后不提供本人提前结束。停用时更新自身业务并请求 D 仅释放本申请。
+负责按教室授权的申请、两级隔离审批、超时、撤销和历史。创建仅限受理日期后第3～7天（含两端），按Asia/Shanghai日期，不按小时；单次1–8小时和半小时边界。每级最多24小时，且终审和D占用确认必须严格早于使用日前一天22:00；确认中跨截止先安全清理再过期，迟到成功不补批。待审不占用，终审向 D 请求整室占用，D 与本地记录均确认才批准。开始后不提供本人提前结束。停用时更新自身业务并请求 D 仅释放本申请。

 资源统一归 D，各模块只保留自己的业务状态、历史、来源和操作恢复。未决契约与共同评审见确认文件；当前仅有 `main.py` FastAPI 及 `GET /health`，没有业务实现。`tests/test_health.py` 验证 200/405/404。命令见 [根 README](../../../README.md#本地开发与基础验证)，健康契约见 [health](../../../contracts/health.md)。
```

### contracts/README.md

草案版本与新增字段兼容入口。

```diff
--- 任务前/contracts/README.md
+++ 任务后/contracts/README.md
@@ -1,6 +1,6 @@
 # 统一接口契约草案

-文档版本：0.1.0-draft；日期：2026-11-29。任务标识 CONTRACT-DRAFT-001（草案标识，团队任务登记待补）。提供方和调用方共同评审后方可冻结；没有成员签字、业务实现、数据库或集成通过证据。本次只交付契约文档，不选部署拓扑、不改依赖、不生成业务代码。
+文档版本：0.2.0-draft；日期：2026-12-01。任务标识 CONTRACT-DRAFT-001（草案标识，团队任务登记待补）。提供方和调用方共同评审后方可冻结；没有成员签字、业务实现、数据库或集成通过证据。本次只交付契约文档，不选部署拓扑、不改依赖、不生成业务代码。

 请按以下顺序阅读：

@@ -12,6 +12,10 @@
 6. [请求响应示例](../requirements/examples/README.md)、[需求追踪](../requirements/traceability.md)、[评审清单](../requirements/review-checklist.md)、[静态验证记录](../requirements/validation.md)。

 [operation-catalog.json](../requirements/operation-catalog.json) 为机器可读清单；operationId与OpenAPI及追踪表对应，不能用清单代替字段和时序协议。相对路径只说明逻辑模块边界，不代表同一主机/网关或已经确定四套服务。
+
+## 2026-12-01修订兼容性
+
+M2改为按校园日期提前第3～7天申请，且终审/D占用及M2批准须严格早于使用日前一天22:00。整室D请求新增必填confirmBefore，申请响应新增日期依据、finalizeBefore及approvedAt，整室资源新增confirmedAt。0.2.0-draft与旧草案不可混用；接口字段仍待共同评审。依据见 [ADR-0004](../docs/adr/0004-m2-calendar-booking-window.md)。

 ## 架构与交付边界

```

### contracts/conventions.md

日期/审批规则、兼容字段说明与版本更新。

```diff
--- 任务前/contracts/conventions.md
+++ 任务后/contracts/conventions.md
@@ -1,6 +1,6 @@
 # 共同接口规范（草案）

-版本：0.1.0-draft；日期：2026-11-29。先读 [接口清单](../requirements/interface-inventory.md) 和 [未决问题](../requirements/open-questions.md)。业务规则来自 [需求确认文件](../docs/decisions/requirements_confirm.md) 及补充澄清；URL、字段、状态码、分页、版本控制均为本次技术提案，待提供方/调用方共同评审。尚无业务端点、数据库或集成运行证据。
+版本：0.2.0-draft；日期：2026-12-01。先读 [接口清单](../requirements/interface-inventory.md) 和 [未决问题](../requirements/open-questions.md)。业务规则来自 [需求确认文件](../docs/decisions/requirements_confirm.md) 及补充澄清；URL、字段、状态码、分页、版本控制均为本次技术提案，待提供方/调用方共同评审。尚无业务端点、数据库或集成运行证据。

 ## 1. 表达形式与唯一依据

@@ -32,8 +32,8 @@
 | M1 签到 | 本人正确当日教室码，`startAt - 15min <= now < startAt + 16min`；09:15:59可以，09:16:00不可以 |
 | M1 提前结束 | 已签到且`startAt <= now < endAt`；实际11:10就按11:10请求D截短，下次个人预约最早12:00 |
 | M1 月违约 | 第三次未签到禁新约并取消已有有效预约；更正误记只重算月资格，无日额度；误判清理后的补救待U07 |
-| M2 申请 | 同日07:00–22:00与D开放时间交集、半小时起止、单次1–8小时；创建时提前量闭区间[2h,336h]，336h按受理时刻滚动 |
-| M2 审批 | 申请人不得自审、同人不得审同一申请两级；每级截止=min(进入本级+24h,计划开始)，`now >= deadline`不可审批；终审不重套提前2小时 |
+| M2 申请 | 同日07:00–22:00与D开放时间交集、半小时起止、单次1–8小时；首次受理时按Asia/Shanghai日期校验：使用日期在受理日期后第3～7天（含），忽略提交时分，不折算小时 |
+| M2 审批 | 申请人不得自审、同人不得审同一申请两级；finalizeBefore=使用日前一天22:00；每级截止=min(进入本级+24h,finalizeBefore)，`now >= deadline`不可审批；D占用和M2批准均须早于finalizeBefore；终审不重套创建日期窗 |
 | M2 撤销 | 待审可撤销，已批准只在开始前；开始起无本人主动提前结束接口 |
 | M3 影响 | 普通仅提示；紧急先D阻断再协调取消；计划冲突拒绝，不覆盖预约；首轮计划实际施工/改期不开启 |
 | M3 生效 | 首轮取授权人员在M3服务端确认时刻，D保存；发现时间另存，不擅自追溯；未知结束不按预计完工/22点自动解封 |
@@ -81,10 +81,19 @@

 列表按创建时间降序及稳定ID排序，跨页遇并发可能变化；本草案不承诺快照分页。日期范围上限、限流、重试次数及人工介入阈值未选，不以随意数字暗增政策。客户端轮询须可退避，后台恢复不得因客户端停止轮询而丢失。

-`/v1`是提案主版本，`0.1.0-draft`为文档版本。字段语义、错误、授权、状态及时间规则的破坏性变化须共同评审，记录兼容与调用方迁移；草案冻结前也须同步清单/示例/追踪，不静默改名。开放响应新增字段的客户端兼容策略仍应评审；请求严格拒绝未知字段，服务端不要随意新增必填请求。
+`/v1`是提案主版本，`0.2.0-draft`为文档版本。字段语义、错误、授权、状态及时间规则的破坏性变化须共同评审，记录兼容与调用方迁移；草案冻结前也须同步清单/示例/追踪，不静默改名。开放响应新增字段的客户端兼容策略仍应评审；请求严格拒绝未知字段，服务端不要随意新增必填请求。

 ## 7. 范围与审查

 健康接口继续遵守 [health.md](../requirements/health.md)，包括原有未认证200/405/404行为，不被新业务错误结构覆盖。后台违约、审批超时、工单超时和通知恢复不暴露普通用户触发接口。M3同一管理员可具备两项权限但不能验收本人参与的维修；组合验收/安全确认仍分别保存事实。

 契约只为后续实现提供输入。具体来源版本、关闭屏障、回调协议是待评审技术方案；未达成安全保证前保持对应能力未冻结，不能以mock显示成功替代。未答隐私、主数据、身份或通知政策回填 [未决问题](../requirements/open-questions.md)，不要自行创建数据库、发布或编写业务实现。
+
+
+## 8. 2026-12-01 M2草案兼容变化
+
+按 `Asia/Shanghai` 取首次受理日期 `submittedDate` 和使用日期 `useDate`，仅允许 `submittedDate + 3 天 <= useDate <= submittedDate + 7 天`，含两端；不按小时累计，不比较提交与使用时分。
+
+`finalizeBefore = 使用日前一天 22:00:00（Asia/Shanghai）`；M2 终审结果成功落库及 D 原子占用确认都必须严格早于 finalizeBefore。恰好 22:00:00 起拒绝新的终审/占用确认；若仍在确认中，先按原请求核实并安全清理可能已建立的占用，再收敛为 EXPIRED，迟到成功不能重新批准。截止前已持久确认为 APPROVED 的记录不因客户端晚收到响应而失效。D的WHOLE_ROOM请求新增必填confirmBefore，D从使用日期推导并核对其值，原子建立时必须now<confirmBefore。资源返回confirmedAt。M2保存submittedAt/submittedDate/useDate/finalizeBefore和真实批准落库时刻approvedAt，原幂等受理时间持久不变，午夜重试不变成新申请。
+
+该日期关系依赖服务端时钟，OpenAPI中的x-calendar-date-window仅为说明性扩展，不是标准JSON Schema可自动执行的时间策略。旧草案调用方不发送confirmBefore将不符合新结构，不可混用；生产/共享存量适用须另审。详细决策见 [ADR-0004](../docs/adr/0004-m2-calendar-booking-window.md)。
```

### contracts/examples/03-conflict-and-privacy.json

合法日期示例及日期/截止边界，或场景索引更新。

```diff
--- 任务前/contracts/examples/03-conflict-and-privacy.json
+++ 任务后/contracts/examples/03-conflict-and-privacy.json
@@ -1,9 +1,9 @@
 {
-  "scenario": "整室与任一座位冲突，仅D裁决；错误不泄露另一学生预约ID",
+  "scenario": "异常/旧数据夹具：已有个人占用时D仍拒绝整室冲突，不强制挤占；正常新窗口不会制造该冲突，保护不可删除",
   "steps": [
     {
       "operationId": "D07",
-      "serverClock": "2026-11-29T22:05:00+08:00",
+      "serverClock": "2026-11-28T17:00:00+08:00",
       "request": {
         "method": "POST",
         "path": "/service/v1/d/claims",
@@ -24,7 +24,8 @@
           "delegation": {
             "actorId": "reviewer-demo-02",
             "authorizationRef": "synthetic-reviewer-delegation"
-          }
+          },
+          "confirmBefore": "2026-11-29T22:00:00+08:00"
         }
       },
       "response": {
```

### contracts/examples/05-room-approval.json

合法日期示例及日期/截止边界，或场景索引更新。

```diff
--- 任务前/contracts/examples/05-room-approval.json
+++ 任务后/contracts/examples/05-room-approval.json
@@ -1,9 +1,9 @@
 {
-  "scenario": "一级通过后的独立终审夹具；确认D和本地记录之前只显示处理中",
+  "scenario": "11月27日17:05首次申请11月30日（第3天），两级批准及D确认早于11月29日22:00；一级通过后的独立终审夹具",
   "steps": [
     {
       "operationId": "M203",
-      "serverClock": "2026-11-29T22:05:00+08:00",
+      "serverClock": "2026-11-27T17:05:00+08:00",
       "request": {
         "method": "POST",
         "path": "/api/v1/m2/applications",
@@ -31,10 +31,15 @@
           "status": "PENDING_L1",
           "version": 1,
           "currentStage": 1,
-          "deadlineAt": "2026-11-30T09:00:00+08:00",
+          "deadlineAt": "2026-11-28T17:05:00+08:00",
           "approvalRecords": [],
           "cancelReason": null,
-          "actualEndAt": null
+          "actualEndAt": null,
+          "submittedAt": "2026-11-27T17:05:00+08:00",
+          "submittedDate": "2026-11-27",
+          "useDate": "2026-11-30",
+          "finalizeBefore": "2026-11-29T22:00:00+08:00",
+          "approvedAt": null
         },
         "headers": {
           "X-Request-Id": "ui-app-demo-01"
@@ -43,7 +48,7 @@
     },
     {
       "operationId": "M208",
-      "serverClock": "2026-11-29T22:20:00+08:00",
+      "serverClock": "2026-11-27T17:20:00+08:00",
       "request": {
         "method": "POST",
         "path": "/api/v1/m2/applications/app-demo-01/decisions",
@@ -65,7 +70,7 @@
           "module": "M2",
           "status": "RESULT_UNKNOWN",
           "operationType": "FINAL_APPROVAL",
-          "updatedAt": "2026-11-29T22:05:00+08:00",
+          "updatedAt": "2026-11-27T17:20:00+08:00",
           "statusUrl": "/api/v1/m2/operations/approve-demo-02",
           "targetId": "app-demo-01",
           "resultId": "app-demo-01",
@@ -79,7 +84,7 @@
     },
     {
       "operationId": "M205",
-      "serverClock": "2026-11-29T22:21:00+08:00",
+      "serverClock": "2026-11-27T17:21:00+08:00",
       "request": {
         "method": "GET",
         "path": "/api/v1/m2/applications/app-demo-01",
@@ -105,17 +110,22 @@
               "stage": 1,
               "reviewerId": "reviewer-demo-01",
               "decision": "APPROVE",
-              "decidedAt": "2026-11-29T22:10:00+08:00"
+              "decidedAt": "2026-11-27T17:10:00+08:00"
             },
             {
               "stage": 2,
               "reviewerId": "reviewer-demo-02",
               "decision": "APPROVE",
-              "decidedAt": "2026-11-29T22:20:00+08:00"
+              "decidedAt": "2026-11-27T17:20:00+08:00"
             }
           ],
           "cancelReason": null,
-          "actualEndAt": null
+          "actualEndAt": null,
+          "submittedAt": "2026-11-27T17:05:00+08:00",
+          "submittedDate": "2026-11-27",
+          "useDate": "2026-11-30",
+          "finalizeBefore": "2026-11-29T22:00:00+08:00",
+          "approvedAt": "2026-11-27T17:20:10+08:00"
         },
         "headers": {
           "X-Request-Id": "query-example-correlation"
```

### contracts/examples/11-m2-calendar-window.json

合法日期示例及日期/截止边界，或场景索引更新。

```diff
--- 任务前/contracts/examples/11-m2-calendar-window.json
+++ 任务后/contracts/examples/11-m2-calendar-window.json
@@ -0,0 +1,454 @@
+{
+  "scenario": "独立的M203申请夹具，其他权限/容量/资源条件均合法；日期关系预期供人工与后续真实业务测试核对，静态Schema不执行时钟政策",
+  "steps": [
+    {
+      "operationId": "M203",
+      "serverClock": "2026-09-01T17:00:00+08:00",
+      "request": {
+        "method": "POST",
+        "path": "/api/v1/m2/applications",
+        "headers": {
+          "Authorization": "<user-credential>",
+          "Idempotency-Key": "calendar-case-1"
+        },
+        "body": {
+          "roomId": "room-demo-101",
+          "startAt": "2026-09-04T08:00:00+08:00",
+          "endAt": "2026-09-04T10:00:00+08:00",
+          "purpose": "学院学生学术交流活动",
+          "participantCount": 20
+        }
+      },
+      "response": {
+        "status": 201,
+        "body": {
+          "applicationId": "app-calendar-1",
+          "roomId": "room-demo-101",
+          "startAt": "2026-09-04T08:00:00+08:00",
+          "endAt": "2026-09-04T10:00:00+08:00",
+          "purpose": "学院学生学术交流活动",
+          "participantCount": 20,
+          "status": "PENDING_L1",
+          "version": 1,
+          "currentStage": 1,
+          "deadlineAt": "2026-09-02T17:00:00+08:00",
+          "approvalRecords": [],
+          "cancelReason": null,
+          "actualEndAt": null,
+          "submittedAt": "2026-09-01T17:00:00+08:00",
+          "submittedDate": "2026-09-01",
+          "useDate": "2026-09-04",
+          "finalizeBefore": "2026-09-03T22:00:00+08:00",
+          "approvedAt": null
+        },
+        "headers": {
+          "X-Request-Id": "calendar-case-1"
+        }
+      },
+      "calendarExpectation": {
+        "allowed": true,
+        "reason": "第3天早于提交时分仍可申请"
+      }
+    },
+    {
+      "operationId": "M203",
+      "serverClock": "2026-09-01T17:00:00+08:00",
+      "request": {
+        "method": "POST",
+        "path": "/api/v1/m2/applications",
+        "headers": {
+          "Authorization": "<user-credential>",
+          "Idempotency-Key": "calendar-case-2"
+        },
+        "body": {
+          "roomId": "room-demo-101",
+          "startAt": "2026-09-08T08:00:00+08:00",
+          "endAt": "2026-09-08T10:00:00+08:00",
+          "purpose": "学院学生学术交流活动",
+          "participantCount": 20
+        }
+      },
+      "response": {
+        "status": 201,
+        "body": {
+          "applicationId": "app-calendar-2",
+          "roomId": "room-demo-101",
+          "startAt": "2026-09-08T08:00:00+08:00",
+          "endAt": "2026-09-08T10:00:00+08:00",
+          "purpose": "学院学生学术交流活动",
+          "participantCount": 20,
+          "status": "PENDING_L1",
+          "version": 1,
+          "currentStage": 1,
+          "deadlineAt": "2026-09-02T17:00:00+08:00",
+          "approvalRecords": [],
+          "cancelReason": null,
+          "actualEndAt": null,
+          "submittedAt": "2026-09-01T17:00:00+08:00",
+          "submittedDate": "2026-09-01",
+          "useDate": "2026-09-08",
+          "finalizeBefore": "2026-09-07T22:00:00+08:00",
+          "approvedAt": null
+        },
+        "headers": {
+          "X-Request-Id": "calendar-case-2"
+        }
+      },
+      "calendarExpectation": {
+        "allowed": true,
+        "reason": "第7天包含上界"
+      }
+    },
+    {
+      "operationId": "M203",
+      "serverClock": "2026-09-01T17:00:00+08:00",
+      "request": {
+        "method": "POST",
+        "path": "/api/v1/m2/applications",
+        "headers": {
+          "Authorization": "<user-credential>",
+          "Idempotency-Key": "calendar-case-3"
+        },
+        "body": {
+          "roomId": "room-demo-101",
+          "startAt": "2026-09-01T08:00:00+08:00",
+          "endAt": "2026-09-01T10:00:00+08:00",
+          "purpose": "学院学生学术交流活动",
+          "participantCount": 20
+        }
+      },
+      "response": {
+        "status": 400,
+        "body": {
+          "code": "INVALID_TIME",
+          "message": "使用日期不在受理日期后第3至7天内",
+          "requestId": "calendar-case-3"
+        },
+        "headers": {
+          "X-Request-Id": "calendar-case-3"
+        }
+      },
+      "calendarExpectation": {
+        "allowed": false,
+        "reason": "当天不允许"
+      }
+    },
+    {
+      "operationId": "M203",
+      "serverClock": "2026-09-01T17:00:00+08:00",
+      "request": {
+        "method": "POST",
+        "path": "/api/v1/m2/applications",
+        "headers": {
+          "Authorization": "<user-credential>",
+          "Idempotency-Key": "calendar-case-4"
+        },
+        "body": {
+          "roomId": "room-demo-101",
+          "startAt": "2026-09-02T08:00:00+08:00",
+          "endAt": "2026-09-02T10:00:00+08:00",
+          "purpose": "学院学生学术交流活动",
+          "participantCount": 20
+        }
+      },
+      "response": {
+        "status": 400,
+        "body": {
+          "code": "INVALID_TIME",
+          "message": "使用日期不在受理日期后第3至7天内",
+          "requestId": "calendar-case-4"
+        },
+        "headers": {
+          "X-Request-Id": "calendar-case-4"
+        }
+      },
+      "calendarExpectation": {
+        "allowed": false,
+        "reason": "第1天不允许"
+      }
+    },
+    {
+      "operationId": "M203",
+      "serverClock": "2026-09-01T17:00:00+08:00",
+      "request": {
+        "method": "POST",
+        "path": "/api/v1/m2/applications",
+        "headers": {
+          "Authorization": "<user-credential>",
+          "Idempotency-Key": "calendar-case-5"
+        },
+        "body": {
+          "roomId": "room-demo-101",
+          "startAt": "2026-09-03T08:00:00+08:00",
+          "endAt": "2026-09-03T10:00:00+08:00",
+          "purpose": "学院学生学术交流活动",
+          "participantCount": 20
+        }
+      },
+      "response": {
+        "status": 400,
+        "body": {
+          "code": "INVALID_TIME",
+          "message": "使用日期不在受理日期后第3至7天内",
+          "requestId": "calendar-case-5"
+        },
+        "headers": {
+          "X-Request-Id": "calendar-case-5"
+        }
+      },
+      "calendarExpectation": {
+        "allowed": false,
+        "reason": "第2天不允许"
+      }
+    },
+    {
+      "operationId": "M203",
+      "serverClock": "2026-09-01T17:00:00+08:00",
+      "request": {
+        "method": "POST",
+        "path": "/api/v1/m2/applications",
+        "headers": {
+          "Authorization": "<user-credential>",
+          "Idempotency-Key": "calendar-case-6"
+        },
+        "body": {
+          "roomId": "room-demo-101",
+          "startAt": "2026-09-09T08:00:00+08:00",
+          "endAt": "2026-09-09T10:00:00+08:00",
+          "purpose": "学院学生学术交流活动",
+          "participantCount": 20
+        }
+      },
+      "response": {
+        "status": 400,
+        "body": {
+          "code": "INVALID_TIME",
+          "message": "使用日期不在受理日期后第3至7天内",
+          "requestId": "calendar-case-6"
+        },
+        "headers": {
+          "X-Request-Id": "calendar-case-6"
+        }
+      },
+      "calendarExpectation": {
+        "allowed": false,
+        "reason": "第8天不允许"
+      }
+    },
+    {
+      "operationId": "M203",
+      "serverClock": "2026-09-01T23:59:59+08:00",
+      "request": {
+        "method": "POST",
+        "path": "/api/v1/m2/applications",
+        "headers": {
+          "Authorization": "<user-credential>",
+          "Idempotency-Key": "calendar-case-7"
+        },
+        "body": {
+          "roomId": "room-demo-101",
+          "startAt": "2026-09-04T08:00:00+08:00",
+          "endAt": "2026-09-04T10:00:00+08:00",
+          "purpose": "学院学生学术交流活动",
+          "participantCount": 20
+        }
+      },
+      "response": {
+        "status": 201,
+        "body": {
+          "applicationId": "app-calendar-7",
+          "roomId": "room-demo-101",
+          "startAt": "2026-09-04T08:00:00+08:00",
+          "endAt": "2026-09-04T10:00:00+08:00",
+          "purpose": "学院学生学术交流活动",
+          "participantCount": 20,
+          "status": "PENDING_L1",
+          "version": 1,
+          "currentStage": 1,
+          "deadlineAt": "2026-09-02T23:59:59+08:00",
+          "approvalRecords": [],
+          "cancelReason": null,
+          "actualEndAt": null,
+          "submittedAt": "2026-09-01T23:59:59+08:00",
+          "submittedDate": "2026-09-01",
+          "useDate": "2026-09-04",
+          "finalizeBefore": "2026-09-03T22:00:00+08:00",
+          "approvedAt": null
+        },
+        "headers": {
+          "X-Request-Id": "calendar-case-7"
+        }
+      },
+      "calendarExpectation": {
+        "allowed": true,
+        "reason": "午夜前第3天"
+      }
+    },
+    {
+      "operationId": "M203",
+      "serverClock": "2026-09-02T00:00:00+08:00",
+      "request": {
+        "method": "POST",
+        "path": "/api/v1/m2/applications",
+        "headers": {
+          "Authorization": "<user-credential>",
+          "Idempotency-Key": "calendar-case-8"
+        },
+        "body": {
+          "roomId": "room-demo-101",
+          "startAt": "2026-09-04T08:00:00+08:00",
+          "endAt": "2026-09-04T10:00:00+08:00",
+          "purpose": "学院学生学术交流活动",
+          "participantCount": 20
+        }
+      },
+      "response": {
+        "status": 400,
+        "body": {
+          "code": "INVALID_TIME",
+          "message": "使用日期不在受理日期后第3至7天内",
+          "requestId": "calendar-case-8"
+        },
+        "headers": {
+          "X-Request-Id": "calendar-case-8"
+        }
+      },
+      "calendarExpectation": {
+        "allowed": false,
+        "reason": "午夜后变成第2天"
+      }
+    },
+    {
+      "operationId": "M203",
+      "serverClock": "2026-09-01T16:30:00Z",
+      "request": {
+        "method": "POST",
+        "path": "/api/v1/m2/applications",
+        "headers": {
+          "Authorization": "<user-credential>",
+          "Idempotency-Key": "calendar-case-9"
+        },
+        "body": {
+          "roomId": "room-demo-101",
+          "startAt": "2026-09-04T08:00:00+08:00",
+          "endAt": "2026-09-04T10:00:00+08:00",
+          "purpose": "学院学生学术交流活动",
+          "participantCount": 20
+        }
+      },
+      "response": {
+        "status": 400,
+        "body": {
+          "code": "INVALID_TIME",
+          "message": "使用日期不在受理日期后第3至7天内",
+          "requestId": "calendar-case-9"
+        },
+        "headers": {
+          "X-Request-Id": "calendar-case-9"
+        }
+      },
+      "calendarExpectation": {
+        "allowed": false,
+        "reason": "UTC显示9月1日但校园已是9月2日"
+      }
+    },
+    {
+      "operationId": "M203",
+      "serverClock": "2026-12-29T17:00:00+08:00",
+      "request": {
+        "method": "POST",
+        "path": "/api/v1/m2/applications",
+        "headers": {
+          "Authorization": "<user-credential>",
+          "Idempotency-Key": "calendar-case-10"
+        },
+        "body": {
+          "roomId": "room-demo-101",
+          "startAt": "2027-01-01T08:00:00+08:00",
+          "endAt": "2027-01-01T10:00:00+08:00",
+          "purpose": "学院学生学术交流活动",
+          "participantCount": 20
+        }
+      },
+      "response": {
+        "status": 201,
+        "body": {
+          "applicationId": "app-calendar-10",
+          "roomId": "room-demo-101",
+          "startAt": "2027-01-01T08:00:00+08:00",
+          "endAt": "2027-01-01T10:00:00+08:00",
+          "purpose": "学院学生学术交流活动",
+          "participantCount": 20,
+          "status": "PENDING_L1",
+          "version": 1,
+          "currentStage": 1,
+          "deadlineAt": "2026-12-30T17:00:00+08:00",
+          "approvalRecords": [],
+          "cancelReason": null,
+          "actualEndAt": null,
+          "submittedAt": "2026-12-29T17:00:00+08:00",
+          "submittedDate": "2026-12-29",
+          "useDate": "2027-01-01",
+          "finalizeBefore": "2026-12-31T22:00:00+08:00",
+          "approvedAt": null
+        },
+        "headers": {
+          "X-Request-Id": "calendar-case-10"
+        }
+      },
+      "calendarExpectation": {
+        "allowed": true,
+        "reason": "跨年日期相加第3天"
+      }
+    },
+    {
+      "operationId": "M203",
+      "serverClock": "2026-12-29T17:00:00+08:00",
+      "request": {
+        "method": "POST",
+        "path": "/api/v1/m2/applications",
+        "headers": {
+          "Authorization": "<user-credential>",
+          "Idempotency-Key": "calendar-case-11"
+        },
+        "body": {
+          "roomId": "room-demo-101",
+          "startAt": "2027-01-05T08:00:00+08:00",
+          "endAt": "2027-01-05T10:00:00+08:00",
+          "purpose": "学院学生学术交流活动",
+          "participantCount": 20
+        }
+      },
+      "response": {
+        "status": 201,
+        "body": {
+          "applicationId": "app-calendar-11",
+          "roomId": "room-demo-101",
+          "startAt": "2027-01-05T08:00:00+08:00",
+          "endAt": "2027-01-05T10:00:00+08:00",
+          "purpose": "学院学生学术交流活动",
+          "participantCount": 20,
+          "status": "PENDING_L1",
+          "version": 1,
+          "currentStage": 1,
+          "deadlineAt": "2026-12-30T17:00:00+08:00",
+          "approvalRecords": [],
+          "cancelReason": null,
+          "actualEndAt": null,
+          "submittedAt": "2026-12-29T17:00:00+08:00",
+          "submittedDate": "2026-12-29",
+          "useDate": "2027-01-05",
+          "finalizeBefore": "2027-01-04T22:00:00+08:00",
+          "approvedAt": null
+        },
+        "headers": {
+          "X-Request-Id": "calendar-case-11"
+        }
+      },
+      "calendarExpectation": {
+        "allowed": true,
+        "reason": "跨年日期相加第7天"
+      }
+    }
+  ]
+}
```

### contracts/examples/12-m2-confirmation-cutoff.json

合法日期示例及日期/截止边界，或场景索引更新。

```diff
--- 任务前/contracts/examples/12-m2-confirmation-cutoff.json
+++ 任务后/contracts/examples/12-m2-confirmation-cutoff.json
@@ -0,0 +1,301 @@
+{
+  "scenario": "独立夹具：21:59:59成功以D及M2均已在截止前确认作前提；22:00拒绝新批/新建；未知须清理后过期；原APPROVED响应晚到可查询，但未成功者不能补批",
+  "steps": [
+    {
+      "operationId": "D07",
+      "serverClock": "2026-09-03T21:59:59+08:00",
+      "request": {
+        "method": "POST",
+        "path": "/service/v1/d/claims",
+        "headers": {
+          "Authorization": "<service-credential>",
+          "Idempotency-Key": "d-create-before-cutoff"
+        },
+        "body": {
+          "source": {
+            "module": "M2",
+            "businessId": "app-calendar",
+            "resourceKey": "app-calendar-room-1"
+          },
+          "kind": "WHOLE_ROOM",
+          "roomId": "room-demo-101",
+          "startAt": "2026-09-04T08:00:00+08:00",
+          "endAt": "2026-09-04T10:00:00+08:00",
+          "confirmBefore": "2026-09-03T22:00:00+08:00",
+          "delegation": {
+            "actorId": "reviewer-demo-02",
+            "authorizationRef": "synthetic-reviewer-delegation"
+          }
+        }
+      },
+      "response": {
+        "status": 201,
+        "headers": {
+          "X-Request-Id": "d-create-before-cutoff"
+        },
+        "body": {
+          "claimId": "claim-calendar-01",
+          "source": {
+            "module": "M2",
+            "businessId": "app-calendar",
+            "resourceKey": "app-calendar-room-1"
+          },
+          "kind": "WHOLE_ROOM",
+          "roomId": "room-demo-101",
+          "plannedStartAt": "2026-09-04T08:00:00+08:00",
+          "plannedEndAt": "2026-09-04T10:00:00+08:00",
+          "effectiveStartAt": "2026-09-04T08:00:00+08:00",
+          "effectiveEndAt": "2026-09-04T10:00:00+08:00",
+          "status": "ESTABLISHED",
+          "revision": 1,
+          "confirmedAt": "2026-09-03T21:59:59.500000+08:00"
+        }
+      }
+    },
+    {
+      "operationId": "M208",
+      "serverClock": "2026-09-03T21:59:59+08:00",
+      "request": {
+        "method": "POST",
+        "path": "/api/v1/m2/applications/app-calendar/decisions",
+        "headers": {
+          "Authorization": "<user-credential>",
+          "Idempotency-Key": "approve-before-cutoff"
+        },
+        "body": {
+          "expectedVersion": 2,
+          "stage": 2,
+          "decision": "APPROVE",
+          "comment": "满足场地使用条件"
+        }
+      },
+      "response": {
+        "status": 200,
+        "body": {
+          "applicationId": "app-calendar",
+          "roomId": "room-demo-101",
+          "startAt": "2026-09-04T08:00:00+08:00",
+          "endAt": "2026-09-04T10:00:00+08:00",
+          "purpose": "学院学生学术交流活动",
+          "participantCount": 20,
+          "status": "APPROVED",
+          "version": 4,
+          "currentStage": null,
+          "deadlineAt": null,
+          "approvalRecords": [
+            {
+              "stage": 1,
+              "reviewerId": "reviewer-demo-01",
+              "decision": "APPROVE",
+              "decidedAt": "2026-09-02T23:00:00+08:00"
+            },
+            {
+              "stage": 2,
+              "reviewerId": "reviewer-demo-02",
+              "decision": "APPROVE",
+              "decidedAt": "2026-09-03T21:59:59+08:00"
+            }
+          ],
+          "cancelReason": null,
+          "actualEndAt": null,
+          "submittedAt": "2026-09-01T23:30:00+08:00",
+          "submittedDate": "2026-09-01",
+          "useDate": "2026-09-04",
+          "finalizeBefore": "2026-09-03T22:00:00+08:00",
+          "approvedAt": "2026-09-03T21:59:59.900000+08:00"
+        },
+        "headers": {
+          "X-Request-Id": "approve-before-cutoff"
+        }
+      }
+    },
+    {
+      "operationId": "M208",
+      "serverClock": "2026-09-03T22:00:00+08:00",
+      "request": {
+        "method": "POST",
+        "path": "/api/v1/m2/applications/app-calendar/decisions",
+        "headers": {
+          "Authorization": "<user-credential>",
+          "Idempotency-Key": "approve-at-cutoff"
+        },
+        "body": {
+          "expectedVersion": 2,
+          "stage": 2,
+          "decision": "APPROVE",
+          "comment": "满足场地使用条件"
+        }
+      },
+      "response": {
+        "status": 409,
+        "body": {
+          "code": "APPROVAL_EXPIRED",
+          "message": "已到使用日前一天22:00，不能新批准",
+          "requestId": "approve-at-cutoff"
+        },
+        "headers": {
+          "X-Request-Id": "approve-at-cutoff"
+        }
+      }
+    },
+    {
+      "operationId": "D07",
+      "serverClock": "2026-09-03T22:00:00+08:00",
+      "request": {
+        "method": "POST",
+        "path": "/service/v1/d/claims",
+        "headers": {
+          "Authorization": "<service-credential>",
+          "Idempotency-Key": "d-create-at-cutoff"
+        },
+        "body": {
+          "source": {
+            "module": "M2",
+            "businessId": "app-calendar",
+            "resourceKey": "app-calendar-room-1"
+          },
+          "kind": "WHOLE_ROOM",
+          "roomId": "room-demo-101",
+          "startAt": "2026-09-04T08:00:00+08:00",
+          "endAt": "2026-09-04T10:00:00+08:00",
+          "confirmBefore": "2026-09-03T22:00:00+08:00",
+          "delegation": {
+            "actorId": "reviewer-demo-02",
+            "authorizationRef": "synthetic-reviewer-delegation"
+          }
+        }
+      },
+      "response": {
+        "status": 409,
+        "body": {
+          "code": "APPROVAL_EXPIRED",
+          "message": "已到整室占用确认截止，未完成的创建被拒绝",
+          "requestId": "d-create-at-cutoff"
+        },
+        "headers": {
+          "X-Request-Id": "d-create-at-cutoff"
+        }
+      }
+    },
+    {
+      "operationId": "M209",
+      "serverClock": "2026-09-03T22:00:00+08:00",
+      "request": {
+        "method": "GET",
+        "path": "/api/v1/m2/operations/expire-clean-calendar",
+        "headers": {
+          "Authorization": "<user-credential>"
+        }
+      },
+      "response": {
+        "status": 200,
+        "body": {
+          "requestId": "expire-clean-calendar",
+          "module": "M2",
+          "status": "RESULT_UNKNOWN",
+          "operationType": "EXPIRE_AND_CLEAN",
+          "targetId": "app-calendar",
+          "updatedAt": "2026-09-03T22:00:00+08:00",
+          "statusUrl": "/api/v1/m2/operations/expire-clean-calendar"
+        },
+        "headers": {
+          "X-Request-Id": "query-expire-clean"
+        }
+      }
+    },
+    {
+      "operationId": "M205",
+      "serverClock": "2026-09-03T22:01:00+08:00",
+      "request": {
+        "method": "GET",
+        "path": "/api/v1/m2/applications/app-calendar",
+        "headers": {
+          "Authorization": "<user-credential>"
+        }
+      },
+      "response": {
+        "status": 200,
+        "body": {
+          "applicationId": "app-calendar",
+          "roomId": "room-demo-101",
+          "startAt": "2026-09-04T08:00:00+08:00",
+          "endAt": "2026-09-04T10:00:00+08:00",
+          "purpose": "学院学生学术交流活动",
+          "participantCount": 20,
+          "status": "EXPIRED",
+          "version": 3,
+          "currentStage": null,
+          "deadlineAt": null,
+          "approvalRecords": [
+            {
+              "stage": 1,
+              "reviewerId": "reviewer-demo-01",
+              "decision": "APPROVE",
+              "decidedAt": "2026-09-02T23:00:00+08:00"
+            }
+          ],
+          "cancelReason": null,
+          "actualEndAt": null,
+          "submittedAt": "2026-09-01T23:30:00+08:00",
+          "submittedDate": "2026-09-01",
+          "useDate": "2026-09-04",
+          "finalizeBefore": "2026-09-03T22:00:00+08:00",
+          "approvedAt": null
+        },
+        "headers": {
+          "X-Request-Id": "query-expired-after-clean"
+        }
+      }
+    },
+    {
+      "operationId": "M205",
+      "serverClock": "2026-09-03T22:01:00+08:00",
+      "request": {
+        "method": "GET",
+        "path": "/api/v1/m2/applications/app-calendar",
+        "headers": {
+          "Authorization": "<user-credential>"
+        }
+      },
+      "response": {
+        "status": 200,
+        "body": {
+          "applicationId": "app-calendar",
+          "roomId": "room-demo-101",
+          "startAt": "2026-09-04T08:00:00+08:00",
+          "endAt": "2026-09-04T10:00:00+08:00",
+          "purpose": "学院学生学术交流活动",
+          "participantCount": 20,
+          "status": "APPROVED",
+          "version": 4,
+          "currentStage": null,
+          "deadlineAt": null,
+          "approvalRecords": [
+            {
+              "stage": 1,
+              "reviewerId": "reviewer-demo-01",
+              "decision": "APPROVE",
+              "decidedAt": "2026-09-02T23:00:00+08:00"
+            },
+            {
+              "stage": 2,
+              "reviewerId": "reviewer-demo-02",
+              "decision": "APPROVE",
+              "decidedAt": "2026-09-03T21:59:59+08:00"
+            }
+          ],
+          "cancelReason": null,
+          "actualEndAt": null,
+          "submittedAt": "2026-09-01T23:30:00+08:00",
+          "submittedDate": "2026-09-01",
+          "useDate": "2026-09-04",
+          "finalizeBefore": "2026-09-03T22:00:00+08:00",
+          "approvedAt": "2026-09-03T21:59:59.900000+08:00"
+        },
+        "headers": {
+          "X-Request-Id": "query-prior-committed-success"
+        }
+      }
+    }
+  ]
+}
```

### contracts/examples/README.md

合法日期示例及日期/截止边界，或场景索引更新。

```diff
--- 任务前/contracts/examples/README.md
+++ 任务后/contracts/examples/README.md
@@ -18,3 +18,6 @@
 固定日期仅用于格式与冻结时钟的验收设计。运行接口测试时须设置相应受控服务端时钟，不直接向当前服务提交过期预约。每步未列query参数时可从request.path解析；模板路径仅为无路径参数的真实接口，参数化路径均须替换后发送。

 校验区分结构与业务：09:16签到的请求结构合法，因服务端时间被拒；评分0的请求结构非法，requestSchemaExpectedValid=false；其余请求应通过结构校验。跨字段的审批阶段、角色、重叠、时区换算与幂等保证仍须真实实现后的行为测试。未决协议的示例只是待评审方案，不能作为已批准政策。
+
+
+2026-12-01新增：[M2日期窗口边界](../requirements/11-m2-calendar-window.json)（11个独立夹具）与 [M2终审及D确认截止](../requirements/12-m2-confirmation-cutoff.json)（7次独立请求响应）。05整室审批场景改为11月27日申请11月30日；03冲突场景明确为异常/旧数据防护，不把正常日期错峰重新解释为会挤占个人预约。12中的原APPROVED晚到查询与未知清理后EXPIRED是不同夹具，不是同一记录先过期又复活。
```

### contracts/interface-inventory.md

仅契约包版本/修订日期同步，无新增端点。

```diff
--- 任务前/contracts/interface-inventory.md
+++ 任务后/contracts/interface-inventory.md
@@ -1,6 +1,6 @@
 # 接口清单（先评审此清单，再读详细契约）

-版本：0.1.0-draft，2026-11-29；任务标识 CONTRACT-DRAFT-001（本草案标识，团队任务登记待补）。所有路径、operationId、分页/版本/鉴权载荷都是待共同评审的接口提案，不是已实现端点。需求依据为 [确认文件及补充澄清](../docs/decisions/requirements_confirm.md)，其次为 M1/M2/M3 和整合需求。相冲突的旧资源链路不沿用。
+版本：0.2.0-draft，2026-12-01；任务标识 CONTRACT-DRAFT-001（本草案标识，团队任务登记待补）。所有路径、operationId、分页/版本/鉴权载荷都是待共同评审的接口提案，不是已实现端点。需求依据为 [确认文件及补充澄清](../docs/decisions/requirements_confirm.md)，其次为 M1/M2/M3 和整合需求。相冲突的旧资源链路不沿用。

 先读 [未决问题](../requirements/open-questions.md)，再评审下表。`Uxx` 表示启用相关行为前必须解决的依赖，不表示可以默认放行。U01 认证及 U09 版本/部署为全体操作共同依赖，表中只列附加或重点依赖，完整标记见 OpenAPI。没有附加 U 标记也不表示接口已冻结；所有接口均待提供方/调用方人工评审。P1 仅保留交付范围，不能作为 P0 已交付能力。

```

### contracts/open-questions.md

已明确规则改为日期窗口及个人开放前确认。

```diff
--- 任务前/contracts/open-questions.md
+++ 任务后/contracts/open-questions.md
@@ -15,6 +15,6 @@
 | U09 版本与部署 | 服务地址、进程/网关、数据库隔离、接口冻结日期、兼容及迁移顺序 | 相对路径无生产server；HTTP/JSON和/api/v1是本草案提案 | 全组 | 不据URL推断四个服务/数据库或已发布，不绕过ADR评审 |
 | U10 迭代范围 | 原座位再约、基础运营查询、计划开工/改期/异常延期最终迭代与负责人 | P1显式标记；无计划实际施工端点；S04统计口径作候选 | 对应模块、D | 不以模拟演示标记P0或P1交付 |

-已明确不再询问：D 为资源唯一权威；M1 无每日累计额度；M1 整点/单次固定1–4小时，M2 半小时/1–8小时及滚动336小时窗口；M1签到至开始后第15分钟末，页面小时刻度但实际业务时间不取整。课程差异与正式评审证据仍须如实保留。
+已明确不再询问：D 为资源唯一权威；M1 无每日累计额度；M1 整点/单次固定1–4小时，M2半小时/1–8小时、按校园日期后第3～7天申请，以及使用日前一天22:00前完成终审/D占用确认；M1签到至开始后第15分钟末，页面小时刻度但实际业务时间不取整。课程差异与正式评审证据仍须如实保留。

 每项回填：结论____；提供方评审人____；调用方评审人____；日期____；需求/ADR/PR____；修改的operationId____。个人意见不自动等于全组签字。可先评审不受该问题影响的契约，受影响行为保持未冻结。
```

### contracts/openapi/common.json

申请日期/批准时刻、整室confirmBefore/confirmedAt及条件Schema。

```diff
--- 任务前/contracts/openapi/common.json
+++ 任务后/contracts/openapi/common.json
@@ -579,6 +579,9 @@
           },
           "kind": {
             "const": "WHOLE_ROOM"
+          },
+          "confirmBefore": {
+            "$ref": "#/components/schemas/Timestamp"
           }
         },
         "required": [
@@ -587,10 +590,11 @@
           "startAt",
           "endAt",
           "delegation",
-          "kind"
-        ],
-        "additionalProperties": false,
-        "description": "仅M2。"
+          "kind",
+          "confirmBefore"
+        ],
+        "additionalProperties": false,
+        "description": "仅M2。confirmBefore必须等于使用日前一天22:00（Asia/Shanghai），D自己推导核对，并在原子建立时检查now<confirmBefore；不按D调用当日重套创建日期窗。"
       },
       "ClaimCreate": {
         "oneOf": [
@@ -649,6 +653,9 @@
           },
           "revision": {
             "$ref": "#/components/schemas/Version"
+          },
+          "confirmedAt": {
+            "$ref": "#/components/schemas/Timestamp"
           }
         },
         "required": [
@@ -664,7 +671,26 @@
           "revision"
         ],
         "additionalProperties": false,
-        "description": "服务响应仅来源调用方可见；区间到期即失效，不等后台更新status。完全释放可有效起止相等但保留原计划，不能用于新建零时长预约。"
+        "description": "服务响应仅来源调用方可见；区间到期即失效，不等后台更新status。完全释放可有效起止相等但保留原计划，不能用于新建零时长预约。 WHOLE_ROOM必须返回真实原子建立的confirmedAt，须严格早于其创建confirmBefore；不能用响应到达时刻冒充。",
+        "allOf": [
+          {
+            "if": {
+              "properties": {
+                "kind": {
+                  "const": "WHOLE_ROOM"
+                }
+              },
+              "required": [
+                "kind"
+              ]
+            },
+            "then": {
+              "required": [
+                "confirmedAt"
+              ]
+            }
+          }
+        ]
       },
       "ClaimRelease": {
         "type": "object",
@@ -1915,7 +1941,15 @@
           "participantCount"
         ],
         "additionalProperties": false,
-        "description": "去空白后用途长度；人数<=D有效容量；滚动2–336小时、同日1–8小时、半小时粒度。"
+        "description": "用途去空白后校验长度；人数<=D有效容量；Asia/Shanghai首次受理日期后第3～7天（含两端），非小时窗口；同日1–8小时、半小时粒度。仅首次创建校验，审批/原请求恢复不重算。",
+        "x-calendar-date-window": {
+          "timezone": "Asia/Shanghai",
+          "minimumDays": 3,
+          "maximumDays": 7,
+          "inclusive": true,
+          "evaluateAt": "first-server-acceptance",
+          "description": "说明性扩展，跨字段/服务端日期关系由后端校验，不由标准JSON Schema执行。"
+        }
       },
       "Decision": {
         "type": "object",
@@ -2081,6 +2115,29 @@
           },
           "resourceOperation": {
             "$ref": "#/components/schemas/Operation"
+          },
+          "submittedAt": {
+            "$ref": "#/components/schemas/Timestamp"
+          },
+          "submittedDate": {
+            "$ref": "#/components/schemas/Date"
+          },
+          "useDate": {
+            "$ref": "#/components/schemas/Date"
+          },
+          "finalizeBefore": {
+            "$ref": "#/components/schemas/Timestamp"
+          },
+          "approvedAt": {
+            "anyOf": [
+              {
+                "$ref": "#/components/schemas/Timestamp"
+              },
+              {
+                "type": "null"
+              }
+            ],
+            "description": "M2本地批准成功持久化时刻；须早于finalizeBefore。未批准为null，原成功查询不改此值。"
           }
         },
         "required": [
@@ -2096,10 +2153,36 @@
           "deadlineAt",
           "approvalRecords",
           "cancelReason",
-          "actualEndAt"
-        ],
-        "additionalProperties": false,
-        "description": "用途及审批身份仅本人和授权审批者可见，不能传公共时间轴。"
+          "actualEndAt",
+          "submittedAt",
+          "submittedDate",
+          "useDate",
+          "finalizeBefore",
+          "approvedAt"
+        ],
+        "additionalProperties": false,
+        "description": "用途及审批身份仅本人和授权审批者可见，不能传公共时间轴。 日期依据由后端持久化，finalizeBefore为使用日前一天22:00；M2和D均在此前成功才批准；未知跨截止只清理，不补批。",
+        "allOf": [
+          {
+            "if": {
+              "properties": {
+                "status": {
+                  "const": "APPROVED"
+                }
+              },
+              "required": [
+                "status"
+              ]
+            },
+            "then": {
+              "properties": {
+                "approvedAt": {
+                  "$ref": "#/components/schemas/Timestamp"
+                }
+              }
+            }
+          }
+        ]
       },
       "WorkOrderCreate": {
         "type": "object",
@@ -2921,5 +3004,5 @@
     }
   },
   "x-status": "DRAFT shared schema fragment; not a standalone OpenAPI API",
-  "x-version": "0.1.0-draft"
+  "x-version": "0.2.0-draft"
 }
```

### contracts/openapi/d.json

D原子创建核对截止，返回真实确认时间，包版本更新。

```diff
--- 任务前/contracts/openapi/d.json
+++ 任务后/contracts/openapi/d.json
@@ -2,8 +2,8 @@
   "openapi": "3.1.0",
   "info": {
     "title": "Campus D API 契约草案",
-    "version": "0.1.0-draft",
-    "description": "待提供方/调用方共同评审；没有业务实现。需求权威 requirements_confirm.md 及2026-11-29澄清。所有路径、字段和认证载荷为技术提案；x-review-blockers未解除不启用对应行为。"
+    "version": "0.2.0-draft",
+    "description": "待提供方/调用方共同评审；没有业务实现。需求权威 requirements_confirm.md 及2026-11-29澄清。所有路径、字段和认证载荷为技术提案；x-review-blockers未解除不启用对应行为。 2026-12-01 M2更新：按校园日期提前第3～7天，且终审及D占用确认早于使用日前一天22:00。"
   },
   "x-conventions": "../conventions.md",
   "paths": {
@@ -1303,7 +1303,7 @@
       "post": {
         "operationId": "D07",
         "summary": "原子建立个人或整室占用",
-        "description": "D 同一冲突域裁决座位/整室/维修/长期禁用/同人重叠。查询可用不构成预留；没有日额度字段。",
+        "description": "D 同一冲突域裁决座位/整室/维修/长期禁用/同人重叠。查询可用不构成预留；没有日额度字段。 对WHOLE_ROOM须核对confirmBefore等于校园使用日前一天22:00，在原子建立时检查now<confirmBefore并返回confirmedAt；截止后未完成的新建拒绝APPROVAL_EXPIRED，不因排队/重试而迟建。旧成功只返回历史，不重新创建。",
         "tags": [
           "D"
         ],
```

### contracts/openapi/m1.json

仅统一包版本与修订说明，未改变这些模块操作规则。

```diff
--- 任务前/contracts/openapi/m1.json
+++ 任务后/contracts/openapi/m1.json
@@ -2,8 +2,8 @@
   "openapi": "3.1.0",
   "info": {
     "title": "Campus M1 API 契约草案",
-    "version": "0.1.0-draft",
-    "description": "待提供方/调用方共同评审；没有业务实现。需求权威 requirements_confirm.md 及2026-11-29澄清。所有路径、字段和认证载荷为技术提案；x-review-blockers未解除不启用对应行为。"
+    "version": "0.2.0-draft",
+    "description": "待提供方/调用方共同评审；没有业务实现。需求权威 requirements_confirm.md 及2026-11-29澄清。所有路径、字段和认证载荷为技术提案；x-review-blockers未解除不启用对应行为。 2026-12-01 M2更新：按校园日期提前第3～7天，且终审及D占用确认早于使用日前一天22:00。"
   },
   "x-conventions": "../conventions.md",
   "paths": {
```

### contracts/openapi/m2.json

创建及审批语义同步，包版本0.2.0-draft。

```diff
--- 任务前/contracts/openapi/m2.json
+++ 任务后/contracts/openapi/m2.json
@@ -2,8 +2,8 @@
   "openapi": "3.1.0",
   "info": {
     "title": "Campus M2 API 契约草案",
-    "version": "0.1.0-draft",
-    "description": "待提供方/调用方共同评审；没有业务实现。需求权威 requirements_confirm.md 及2026-11-29澄清。所有路径、字段和认证载荷为技术提案；x-review-blockers未解除不启用对应行为。"
+    "version": "0.2.0-draft",
+    "description": "待提供方/调用方共同评审；没有业务实现。需求权威 requirements_confirm.md 及2026-11-29澄清。所有路径、字段和认证载荷为技术提案；x-review-blockers未解除不启用对应行为。 2026-12-01 M2更新：按校园日期提前第3～7天，且终审及D占用确认早于使用日前一天22:00。"
   },
   "x-conventions": "../conventions.md",
   "paths": {
@@ -298,7 +298,7 @@
       "post": {
         "operationId": "M203",
         "summary": "提交待一级审批申请",
-        "description": "滚动2–336小时，仅创建校验最低提前量；1–8小时、半小时起止；不建立占用。",
+        "description": "首次受理时按Asia/Shanghai日期：使用日期为受理日期后第3～7天（含），不比较提交时分；同日1–8小时、半小时起止；不建立占用。持久保存submittedAt/submittedDate/useDate/finalizeBefore。",
         "tags": [
           "M2"
         ],
@@ -430,6 +430,12 @@
               }
             }
           }
+        },
+        "x-calendar-date-window": {
+          "timezone": "Asia/Shanghai",
+          "minimumDaysAfterSubmission": 3,
+          "maximumDaysAfterSubmission": 7,
+          "inclusive": true
         }
       }
     },
@@ -1069,7 +1075,7 @@
       "post": {
         "operationId": "M208",
         "summary": "本级通过或驳回",
-        "description": "本级通过或驳回。执行前重新核实权限、资源范围和合法业务状态；错误分类见共同规范。",
+        "description": "日期窗只首次创建校验；本级截止=min(进入本级+24小时,使用日前一天22:00)。终审D确认与M2批准落库都须严格早于finalizeBefore；确认中跨截止先核实/安全清理再过期，迟到成功不补批，既有APPROVED查询除外。",
         "tags": [
           "M2"
         ],
```

### contracts/openapi/m3.json

仅统一包版本与修订说明，未改变这些模块操作规则。

```diff
--- 任务前/contracts/openapi/m3.json
+++ 任务后/contracts/openapi/m3.json
@@ -2,8 +2,8 @@
   "openapi": "3.1.0",
   "info": {
     "title": "Campus M3 API 契约草案",
-    "version": "0.1.0-draft",
-    "description": "待提供方/调用方共同评审；没有业务实现。需求权威 requirements_confirm.md 及2026-11-29澄清。所有路径、字段和认证载荷为技术提案；x-review-blockers未解除不启用对应行为。"
+    "version": "0.2.0-draft",
+    "description": "待提供方/调用方共同评审；没有业务实现。需求权威 requirements_confirm.md 及2026-11-29澄清。所有路径、字段和认证载荷为技术提案；x-review-blockers未解除不启用对应行为。 2026-12-01 M2更新：按校园日期提前第3～7天，且终审及D占用确认早于使用日前一天22:00。"
   },
   "x-conventions": "../conventions.md",
   "paths": {
```

### contracts/operation-catalog.json

M203/M208/D07机器清单说明同步。

```diff
--- 任务前/contracts/operation-catalog.json
+++ 任务后/contracts/operation-catalog.json
@@ -174,7 +174,7 @@
     ],
     "phase": "P0",
     "query": [],
-    "notes": "D 同一冲突域裁决座位/整室/维修/长期禁用/同人重叠。查询可用不构成预留；没有日额度字段。",
+    "notes": "D 同一冲突域裁决座位/整室/维修/长期禁用/同人重叠。查询可用不构成预留；没有日额度字段。 整室新增confirmBefore，D核对校园使用日前一天22:00并在原子建立时拒绝截止后新建；返回confirmedAt。",
     "async_": true
   },
   {
@@ -1154,7 +1154,7 @@
     "blockers": [],
     "phase": "P0",
     "query": [],
-    "notes": "滚动2–336小时，仅创建校验最低提前量；1–8小时、半小时起止；不建立占用。",
+    "notes": "按Asia/Shanghai首次受理日期后第3～7天（含），不按小时；1–8小时、半小时起止；不建立占用。",
     "async_": false
   },
   {
@@ -1277,7 +1277,7 @@
     "blockers": [],
     "phase": "P0",
     "query": [],
-    "notes": "",
+    "notes": "两级审批与D确认、M2批准落库须早于使用日前一天22:00；日期窗不在审批时重套，截止未完成则安全清理后过期。",
     "async_": true
   },
   {
```

### contracts/review-checklist.md

评审项补齐日期/终审/D截止边界。

```diff
--- 任务前/contracts/review-checklist.md
+++ 任务后/contracts/review-checklist.md
@@ -1,6 +1,6 @@
 # 提供方与调用方共同评审清单

-版本0.1.0-draft，2026-11-29。AI草案待人工审查；不预先勾选，不把静态检查当业务验收。
+版本0.2.0-draft，2026-12-01。AI草案待人工审查；不预先勾选，不把静态检查当业务验收。

 ## 1. 先审清单和未决项

@@ -14,7 +14,8 @@
 - [ ] D与M1/M2/M3双方认同来源、业务ID、操作ID、事件ID、版本和查询方式；不会按教室整体清空。
 - [ ] 用户/服务身份及委托可信机制可执行；用户不能直接调用D资源写入，操作者与时间不取自不可信表单。
 - [ ] OpenAPI请求、响应、错误、必填/可空、条件校验及公开字段足以实现；动态码/凭据不回显或进日志。
-- [ ] M1整点与M2半小时、分钟末签到、取消与审批边界、实际时间不取整逐项核对。
+- [ ] M1整点与M2半小时、M2按校园日期后第3～7天（含）、分钟末签到、取消与审批边界、实际时间不取整逐项核对。
+- [ ] M2终审/D原子占用及M2成功落库均严格早于使用日前一天22:00；confirmBefore由后端推导并经D核对；截止后新建/补批拒绝，未知先安全清理；午夜幂等重试不重算创建日期窗。
 - [ ] 201/200/202与业务状态区分；未受理/待发送/未知/明确拒绝分别处理；503不会让已受理写入被误认为没发生。
 - [ ] 幂等先识别已完成原操作再检查重试旧版本；变内容409；跨动作不复用键，不靠key过期忘记未知创建。
 - [ ] U04的关闭屏障能防旧创建复活，U05的接收回执与完成回执可区分，解除先到仍能核对历史停用影响。
```

### contracts/tools/validate_contracts.py

新增示例日期/响应时间自洽检查，不执行业务逻辑。

```diff
--- 任务前/contracts/tools/validate_contracts.py
+++ 任务后/contracts/tools/validate_contracts.py
@@ -4,6 +4,7 @@
 import json
 import re
 import sys
+from datetime import datetime, timedelta, timezone
 from pathlib import Path
 from urllib.parse import parse_qs, unquote, urlsplit

@@ -88,6 +89,15 @@

 steps = 0
 negative_requests = 0
+calendar_examples = 0
+application_snapshots = 0
+campus_tz = timezone(timedelta(hours=8))
+
+
+def campus_time(value):
+    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(campus_tz)
+
+
 for file in sorted((CONTRACTS / "examples").glob("*.json")):
     scenario = json.loads(file.read_text(encoding="utf-8"))
     for step in scenario["steps"]:
@@ -149,6 +159,38 @@
             "application/json"
         ]["schema"]
         checker(response_schema).validate(response["body"])
+        # Check documentary example consistency, never execute M2 business logic.
+        if file.name == "11-m2-calendar-window.json":
+            submitted = campus_time(step["serverClock"]).date()
+            use_date = campus_time(request["body"]["startAt"]).date()
+            date_is_allowed = 3 <= (use_date - submitted).days <= 7
+            assert (response["status"] == 201) == date_is_allowed, (
+                file.name,
+                request["headers"].get("Idempotency-Key"),
+            )
+            calendar_examples += 1
+        payload = response["body"]
+        if "applicationId" in payload:
+            submitted = campus_time(payload["submittedAt"])
+            use_time = campus_time(payload["startAt"])
+            deadline = (use_time - timedelta(days=1)).replace(
+                hour=22, minute=0, second=0, microsecond=0
+            )
+            assert payload["submittedDate"] == submitted.date().isoformat()
+            assert payload["useDate"] == use_time.date().isoformat()
+            assert 3 <= (use_time.date() - submitted.date()).days <= 7
+            assert campus_time(payload["finalizeBefore"]) == deadline
+            if payload["status"] == "APPROVED":
+                assert campus_time(payload["approvedAt"]) < deadline
+            application_snapshots += 1
+        if oid == "D07" and request.get("body", {}).get("kind") == "WHOLE_ROOM":
+            use_time = campus_time(request["body"]["startAt"])
+            deadline = (use_time - timedelta(days=1)).replace(
+                hour=22, minute=0, second=0, microsecond=0
+            )
+            assert campus_time(request["body"]["confirmBefore"]) == deadline
+            if response["status"] == 201:
+                assert campus_time(payload["confirmedAt"]) < deadline
         if response["status"] == 202:
             assert "Location" in response.get("headers", {}), (file.name, oid)
         for name, definition in (
@@ -202,3 +244,7 @@
     f"{steps} example exchanges ({negative_requests} intentional invalid request), "
     f"requirement coverage, and {links} local Markdown links."
 )
+print(
+    f"Checked documentary dates in {calendar_examples} calendar examples and "
+    f"{application_snapshots} application snapshots; this does not test backend behavior."
+)
```

### contracts/traceability.md

M2需求、Q05、T边界追踪及新示例入口。

```diff
--- 任务前/contracts/traceability.md
+++ 任务后/contracts/traceability.md
@@ -1,6 +1,6 @@
 # 需求—接口—协议—验收追踪

-版本0.1.0-draft；日期2026-11-29。状态均为草案待评审/待实现/待验证，没有代码位置、PR、运行证据或成员审查结论。提供方/调用方见 [接口清单](../requirements/interface-inventory.md)。自动生成的交叉引用不是测试通过证据。
+版本0.2.0-draft；日期2026-12-01。状态均为草案待评审/待实现/待验证，没有代码位置、PR、运行证据或成员审查结论。提供方/调用方见 [接口清单](../requirements/interface-inventory.md)。自动生成的交叉引用不是测试通过证据。

 ## 1. 业务需求逐项覆盖

@@ -49,7 +49,7 @@
 | M2-F05 | 审批工作台 | M207 | [M2需求](../docs/requirements/M2-requirements.md)；共同规范及两份工作流 |
 | M2-F06 | 申请撤销 | M206 | [M2需求](../docs/requirements/M2-requirements.md)；共同规范及两份工作流 |
 | M2-R05 | 时间标准与区间 | M203 | [M2需求](../docs/requirements/M2-requirements.md)；共同规范及两份工作流 |
-| M2-R06 | 申请时间窗口（Q05 答复） | M203 | [M2需求](../docs/requirements/M2-requirements.md)；共同规范及两份工作流 |
+| M2-R06 | 申请日期窗口（2026-12-01补充确认） | M203 | [M2需求](../docs/requirements/M2-requirements.md)；共同规范及两份工作流 |
 | M2-R07 | 申请前资格校验 | D04, M202, M203 | [M2需求](../docs/requirements/M2-requirements.md)；共同规范及两份工作流 |
 | M2-R08 | 幂等提交 | M203 | [M2需求](../docs/requirements/M2-requirements.md)；共同规范及两份工作流 |
 | M2-R09 | 一级审批 | M208 | [M2需求](../docs/requirements/M2-requirements.md)；共同规范及两份工作流 |
@@ -108,7 +108,7 @@
 | Q01/Q13 | D07–D14、M114/M115/M210/M211、两份工作流 | 统一D资源；认证/回调/版本等U01/U04/U05待冻结 |
 | Q02/Q04/S01 | M104/M107–M111、D17–D19、共同时间规则 | 取消日额度，固定单次上限，分钟末签到；U02/U03与课程差异记录保留 |
 | Q03/Q06/Q07/S02-M3 | M302–M318、D10/D12/D15/D16、停用协议 | 独立验收/分段连续时限/计划P0边界；正式共同评审证据待补 |
-| Q05/S02-M2 | M203/M206–M208、D07/D09 | 滚动2–336h、半小时、两级隔离审批；具体授权映射待U01 |
+| Q05/S02-M2 | M203/M206–M208、D07/D09 | 校园日期后第3～7天、半小时、两级隔离审批及使用日前一天22:00前终审/D确认；具体授权映射待U01 |
 | Q08/Q09 | M114/M210、D10/D30/D31、停用处理矩阵 | 真实生效时间及在途取消，不追溯发现时间；历史更正权限待定 |
 | Q10/Q11/Q15 | D08–D14、M112/M209/M318、资源恢复协议 | 原ID、查询404非终局、关闭屏障提案U04，明确失败不无限处理中 |
 | S04 | M103/M105/M113/M207/M305 | 页面/工作台字段；占用人数统计口径及P1运营U10；实际时间不取整 |
@@ -135,7 +135,7 @@
 | C10；M2-T02/T03；M3-T44 | D02/D23/D25，Q12待决 | 写前重验授权/主数据，失败不默认许可；未决存量政策先确认 |
 | C11；M3-T27–T29/T48 | M314/M317、D10/D12/D14 | 计划冲突拒绝，P0不能实际开工/改期，预计结束不自动安全开放 |
 | M2-T01–T11 | M201–M208、D01–D07 | 权限、窗口、输入、预检、幂等与待审不占用 |
-| M2-T19–T26 | M208/M206/M209、D07–D14 | 终审、冲突、未知、撤销和自然完成 |
+| M2-T19–T26 | M208/M206/M209、D07–D14 | 终审/D确认须早于使用日前一天22:00；截止未知安全清理后过期，旧批准查询不复活新申请；保留冲突、撤销及完成 |
 | M2-T27–T31 | M210/M211、D10–D12/D31 | 维修、恢复与隐私；公共时间轴不能用申请详情 |
 | M2-T32/T33 | 未来迁移/故障注入 | 本次不创建数据库；迁移与变异测试仍待真实实现后执行 |
 | M3-T01–T08 | M301–M304/D02 | 报修授权、字段、幂等、禁用教室可报修及重复记录 |
@@ -153,8 +153,11 @@

 ## 4. 人工评审与交付记录

-- 版本/提交：0.1.0-draft；实现PR与运行证据：未提供。
+- 版本/提交：0.2.0-draft；实现PR与运行证据：未提供。
 - D提供方评审人____；M1调用方/提供方____；M2____；M3____；前端调用方____；日期____。
 - 已接受operationId____；尚有分歧的U编号与影响行为____。
 - Schema/错误/身份/来源/时间/恢复的修改____；兼容及调用方迁移安排____。
 - 后续实现中每项需求补充代码/PR/契约测试/真实集成证据；AI草案不替代人工验收。
+
+
+2026-12-01新增边界证据为静态示例：[日期窗口](../requirements/examples/11-m2-calendar-window.json)、[终审/D确认截止](../requirements/examples/12-m2-confirmation-cutoff.json)。对应M2-T05/T16/T22及C02/C03/C09；示例通过不表示真实网络或业务已实现。新决定见 [ADR-0004](../docs/adr/0004-m2-calendar-booking-window.md)。
```

### contracts/validation.md

更新12组/44次结构校验及11个日期例/10个申请快照的记录。

```diff
--- 任务前/contracts/validation.md
+++ 任务后/contracts/validation.md
@@ -1,12 +1,12 @@
 # 草案静态验证记录

-日期：2026-11-29。本文件仅记录契约文档结构、引用和合成示例检查，不是业务、网络集成、并发、数据库或发布验收。
+日期：2026-12-01（0.2.0-draft日期窗口及确认截止修订复核）。本文件仅记录契约文档结构、引用和合成示例检查，不是业务、网络集成、并发、数据库或发布验收。

 校验脚本：[tools/validate_contracts.py](../requirements/tools/validate_contracts.py)。工具依赖在临时目录，未加入项目依赖或锁文件：openapi-spec-validator 0.7.2、jsonschema 4.25.1；第三方来源为 Python 包索引分发的同名校验工具。协议规范依据 [OpenAPI 3.1.0](https://spec.openapis.org/oas/v3.1.0)。

 结果：通过。四份 OpenAPI 3.1 文档经 openapi-spec-validator 校验；所有本地 `$ref` 可解析，75 个 operationId 唯一且与清单一致。M1 的24条R/6条F、M2的23条R/6条F、M3的24条R/6条F均有接口/协议追踪。

-10组场景共26次请求响应通过结构检查，包括请求类型/条件约束、响应结构、参数/头部、202查询地址和日期时间格式；其中评分0是故意无效的请求，按预期未通过请求Schema并对应422示例。其余失败例表示结构合法但业务条件不符，不在静态校验中冒充已执行权限/时间判断。
+12组场景共44次请求响应通过结构检查，包括请求类型/条件约束、响应结构、参数/头部、202查询地址和日期时间格式；其中评分0是故意无效的请求，按预期未通过请求Schema并对应422示例。其余失败例表示结构合法但业务条件不符，不在静态校验中冒充已执行权限/时间判断。

 Markdown本地链接检查通过，校验脚本 Ruff 检查与格式检查通过，Git差异格式检查通过。现有健康契约没有改变，未运行无关业务测试、真实网络集成、数据库迁移、并发/故障注入或发布；这些场景需真实实现后验证。未核实远程CI或分支保护，也未创建提交/推送。

@@ -28,4 +28,6 @@

 如果工具已安装到临时目录，运行时可传 `--packages <校验包绝对路径>`，不修改项目环境。现有基础CI没有自动安装这些校验依赖，不声称本次已将草案验证接入CI。

+新增静态一致性检查：11个日期窗口示例按校园日期核对，10个申请响应快照核对submittedAt/submittedDate/useDate/finalizeBefore；APPROVED快照的approvedAt须早于截止，整室请求confirmBefore须匹配使用日前一天22:00。只检查示例数据自洽，不执行后端业务。
+
 脚本范围：校验四份OpenAPI、共享组件的相对引用、operationId/路径参数/幂等与鉴权标记、清单一致性、请求响应示例、包含无效评分请求的负例、需求编号覆盖及Markdown本地链接。不检查业务并发/权限实现，也不把JSON Schema通过当作动态码、停用时序、网络、数据库或成员评审已通过。
```

### contracts/workflows/resource-operations.md

跨截止的核实、清理和过期协议改为finalizeBefore。

```diff
--- 任务前/contracts/workflows/resource-operations.md
+++ 任务后/contracts/workflows/resource-operations.md
@@ -18,7 +18,7 @@
     B-->>C: 确认后201预约/200批准；未知则202操作查询
 ```

-M1自动确认不等于人工审批：技术上的预约确认中是操作进度。M2待审不建立资源，只有合法终审推进后调用D07。D检查座位与全室的共同冲突域、有效维修/长期禁用及同用户重叠，普通维修提示不阻断；不能先各模块查空闲再各自写入成功。
+M1自动确认不等于人工审批：技术上的预约确认中是操作进度。M2按受理日期后第3～7天创建；待审不建立资源，只有合法终审推进后调用D07，并携带confirmBefore=使用日前一天22:00。D须在原子建立时重新检查上界，入队在截止前不等于允许截止后建立。D检查座位与全室的共同冲突域、有效维修/长期禁用及同用户重叠，普通维修提示不阻断；不能先各模块查空闲再各自写入成功。

 M1资格与第三次违约需在同一学生范围持久协调到创建结果收敛：违约先成立不得因后台延迟放行，违约并发时核对已确认和在途请求；已建立但尚未业务确认的占用也要同源清理，迟到响应不能恢复有效预约。D不读M1表或维护另一套处罚；M1决定资格后请求D执行资源动作。

@@ -58,7 +58,7 @@
 - 旧release只作用旧restrictionId/resourceKey，恢复中发现新隐患要先持久停止完成意图，再建立新代次；旧响应不能证明新代次已释放。
 - 同一来源建立成功但响应丢失，按原键返回原结果；同一key携带不同内容返回409。未知不重新生成业务ID创建第二条。
 - 到期资源不因业务任务晚执行而继续占用。计划停用预计结束不等于完成安全确认；未来ACTIVE也不等于当前生效。
-- 对M2：终审确认跨越计划开始时，先查询/安全清理可能成功的占用，再确认过期；不得留下资源而把业务写EXPIRED。
+- 对M2：finalizeBefore为使用日前一天22:00；D原子建立及M2批准落库都须严格早于它。确认中达到上界后仅查询/安全清理，迟到成功不得补批，清理确认后才EXPIRED；截止前已保存APPROVED的原成功查询除外。
 - 对M3：工单完成须独立验收、安全确认（有停用时）、所有本来源限制解除/不存在、待发送创建已撤销、在途创建安全结束、普通提示已撤除。普通工单不调用“清空教室”。

 ## 5. 待执行的网络验收
```

### docs/adr/0003-unified-resource-ownership.md

历史ADR保留，新增0004关联/索引。

```diff
--- 任务前/docs/adr/0003-unified-resource-ownership.md
+++ 任务后/docs/adr/0003-unified-resource-ownership.md
@@ -34,6 +34,10 @@

 验证涵盖同座位/同用户/整室竞争、多来源、重复乱序、部分失败/重启、第三次违约清理及累计超过 4 小时仍允许、单次超 4 小时拒绝。本文没有测试通过、发布或全组审查证据。

+## 后续关联
+
+2026-12-01 的 M2 日期窗口及终审/D确认截止见 [ADR-0004](../adr/0004-m2-calendar-booking-window.md)。D资源唯一权威及本记录其他决定不变，历史正文不覆盖。
+
 ## 仍待完成

 D 子域分工、工作量均衡、契约治理、故障责任与正式共同评审记录；认证/回调、错误、来源版本和在途关闭；通知渠道、动态码安全、主数据存量及隐私政策。部署拓扑、数据库隔离、框架/队列和发布窗口不由本次文档选择。
```

### docs/adr/0004-m2-calendar-booking-window.md

新决策，含候选比较、用户进一步确认、兼容与验收。

```diff
--- 任务前/docs/adr/0004-m2-calendar-booking-window.md
+++ 任务后/docs/adr/0004-m2-calendar-booking-window.md
@@ -0,0 +1,41 @@
+# ADR-0004：M2 按日期提前3～7天申请并在个人预约开放前确认
+
+- 日期：2026-12-01。
+- 状态：用户已明确授权的需求/架构同步；相关提供方/调用方共同评审与签字记录待补。
+- 决策来源：用户本次修改描述及随后明确确认“同时要求在个人预约开放前完成终审及D占用确认”。不伪造其他成员意见。
+- 权威需求：[requirements_confirm.md](requirements_confirm.md) 本日补充、M2-R06/R10/R11/R15/R16；资源边界仍遵守 [ADR-0003](../adr/0003-unified-resource-ownership.md)。
+
+## 背景与候选
+
+旧M2采用滚动小时申请窗口及每级24小时、最迟计划开始的审批截止。它可能在M1个人预约开放后才申请/批准，从而因一个座位被预约而使整室不可用。
+
+| 方案 | 影响 | 结论 |
+| --- | --- | --- |
+| 旧滚动小时窗口 | 不满足用户按日期选第3～7天的要求 | 由本次规则替代 |
+| 仅修改日期窗口 | 仍可能迟批：9月1日23:30提交9月4日，两级各24小时可到9月3日23:30，晚于M1的9月3日22:00开放 | 不足以满足目标 |
+| 日期窗口加终审/D确认上界 | 正常整室结果在个人开放前已进入D并公示，保留异常冲突裁决 | 用户进一步明确采用 |
+| 待审即预占/强制取消个人预约 | 改变现有待审不占用及不挤占原则 | 本次不采用 |
+
+## 决定
+
+按 `Asia/Shanghai` 取首次受理日期 `submittedDate` 和使用日期 `useDate`，仅允许 `submittedDate + 3 天 <= useDate <= submittedDate + 7 天`，含两端；不按小时累计，不比较提交与使用时分。9月1日17:00可申请9月4日08:00–10:00及9月8日合法时段，不能申请9月1/2/3/9日。开放时间07:00–22:00、单次1–8小时、半小时起止及同日要求不变；日期合法不是任何钟点都开放。
+
+`finalizeBefore = 使用日前一天 22:00:00（Asia/Shanghai）`；阶段截止为min(本级进入时刻+24小时, finalizeBefore)。日期窗口仅首次创建判断，审批和原请求恢复不按当前日重算。
+
+M2 终审结果成功落库及 D 原子占用确认都必须严格早于 finalizeBefore。恰好 22:00:00 起拒绝新的终审/占用确认；若仍在确认中，先按原请求核实并安全清理可能已建立的占用，再收敛为 EXPIRED，迟到成功不能重新批准。截止前已持久确认为 APPROVED 的记录不因客户端晚收到响应而失效。
+
+M2在服务端推导并持久保存日期依据及上界，将confirmBefore传给D；D不能仅靠调用开始早于截止，而须原子建立时也早于截止，并返回confirmedAt供核实。D截止后重放旧请求可返回既有历史结果，但不能新建；M2不得据迟到结果新批准。截止前APPROVED已落库只是响应晚到时，允许原操作查询恢复其既有成功。
+
+## 影响、兼容与迁移
+
+D继续唯一管理资源，M2继续管理审批及历史，M1查询D公示占用。保留D冲突检查、来源版本、未知关闭和异常保护，不新增队列/网关/数据库。
+
+同步需求、架构、目录说明、契约、示例、追踪及验证记录。契约包修订为0.2.0-draft：整室D请求新增必填confirmBefore，申请响应保存submittedAt/submittedDate/useDate/finalizeBefore/approvedAt，整室资源返回confirmedAt；属于草案破坏性变化，调用双方不可混用旧约定，具体字段仍待共同评审。
+
+当前业务尚未实现、无业务表或运行版本切换，不执行数据库迁移或部署。若另有已部署/共享业务数据，须另评审存量适用、备份及迁移，不据本记录擅自取消真实预约。
+
+## 验证与评审
+
+应验证第3/7天含端点、第2/8天及当天拒绝、当天时分不影响、跨午夜/月/年及UTC换算；日期窗只创建校验；21:59:59与22:00审批/D建立交错；响应丢失/重启/截止清理；原APPROVED迟到查询与未成功申请迟到补批的区别。静态示例校验不等于真实业务通过。
+
+提供方D评审人____；调用方M2____；M1____；日期____；接口/PR/真实验证证据____。
```

### docs/adr/README.md

历史ADR保留，新增0004关联/索引。

```diff
--- 任务前/docs/adr/README.md
+++ 任务后/docs/adr/README.md
@@ -4,4 +4,6 @@

 当前：[0001 仓库组织与模块边界](../adr/0001-repository-boundaries.md)、[0002 Python 开发环境与基础 CI](../adr/0002-python-environment-and-ci.md)，均保留原评审状态；[0003 D 统一资源权威](../adr/0003-unified-resource-ownership.md) 按 2026-11-29 用户授权同步并替代 0001 的资源归属部分，正式共同评审记录待补。历史正文保留，新 ADR 与旧记录互链。

+新增：[0004 M2日期窗口与个人开放前确认](../adr/0004-m2-calendar-booking-window.md)，按2026-12-01用户明确授权同步，正式共同评审记录待补；不覆盖0001–0003历史决定。
+
 下一批：D 归属（均衡/契约/故障责任/一致过程）、网络与部署拓扑、数据所有权/隔离、状态一致性/补偿、工具版本、环境与发布回滚；插件技术在主线成熟后讨论。
```

### docs/architecture/data-ownership.md

日期错峰职责、持久化日期/成功时刻、D确认上界及公示，保留原子保护。

```diff
--- 任务前/docs/architecture/data-ownership.md
+++ 任务后/docs/architecture/data-ownership.md
@@ -1,6 +1,6 @@
 # 数据所有权与一致性

-同步日期：2026-11-29。依据：[需求确认文件](requirements_confirm.md)、本次用户授权与 [ADR-0003](../adr/0003-unified-resource-ownership.md)。保留工作区已将资源占用所有者改为 D 的修改，并同步其他职责。这里只说明逻辑事实归属，不创建 Schema、迁移或接口；正式人工评审和验收记录待补。
+同步日期：2026-12-01。依据：[需求确认文件](requirements_confirm.md)、本次用户授权与 [ADR-0003](../adr/0003-unified-resource-ownership.md)。保留工作区已将资源占用所有者改为 D 的修改，并同步其他职责。这里只说明逻辑事实归属，不创建 Schema、迁移或接口；正式人工评审和验收记录待补。

 ## 1. 权威归属矩阵

@@ -60,3 +60,12 @@
 公共页面展示教室预约人数、脱敏时段/原因，不公开他人身份、预约编号、用途全文、审批意见、故障全文或评价。完整业务记录按本人/分配/管理范围授权。

 Q12 主数据存量、Q14 申诉留存删除、Q11 来源版本/在途关闭、Q13 服务身份/回调、S03 角色映射及动态码/通知渠道仍待明确。资源所有权已统一至 D，不再二选一；Schema、正式评审和真实验证尚待完成。
+
+
+## M2 日期错峰与资源确认截止（2026-12-01）
+
+按 `Asia/Shanghai` 取首次受理日期 `submittedDate` 和使用日期 `useDate`，仅允许 `submittedDate + 3 天 <= useDate <= submittedDate + 7 天`，含两端；不按小时累计，不比较提交与使用时分。
+
+`finalizeBefore = 使用日前一天 22:00:00（Asia/Shanghai）`；每级截止取本级进入后24小时与该上界较早者。M2 终审结果成功落库及 D 原子占用确认都必须严格早于 finalizeBefore。恰好 22:00:00 起拒绝新的终审/占用确认；若仍在确认中，先按原请求核实并安全清理可能已建立的占用，再收敛为 EXPIRED，迟到成功不能重新批准。截止前已持久确认为 APPROVED 的记录不因客户端晚收到响应而失效。
+
+M2持久保存submittedAt、submittedDate、useDate、finalizeBefore及成功时的approvedAt；D接收并校验整室占用confirmBefore，在原子建立时检查排他截止，资源结果保存confirmedAt作为核实依据。日期窗不在审批/恢复时重新计算。正常M2先于M1开放完成，M1从D公示；仍保留异常竞争、多来源、幂等及清理职责，不因错峰取消D统一裁决。依据见 [ADR-0004](../adr/0004-m2-calendar-booking-window.md)。
```

### docs/architecture/module-boundaries.md

日期错峰职责、持久化日期/成功时刻、D确认上界及公示，保留原子保护。

```diff
--- 任务前/docs/architecture/module-boundaries.md
+++ 任务后/docs/architecture/module-boundaries.md
@@ -1,6 +1,6 @@
 # 模块边界与业务交互

-同步日期：2026-11-29。依据：[需求确认文件](requirements_confirm.md)及用户本次明确的同步授权；变更见 [ADR-0003](../adr/0003-unified-resource-ownership.md)。本文描述需求边界，不表示业务、接口或部署已经实现。正式共同评审与具体契约记录仍待补。
+同步日期：2026-12-01。依据：[需求确认文件](requirements_confirm.md)及用户本次明确的同步授权；变更见 [ADR-0003](../adr/0003-unified-resource-ownership.md)。本文描述需求边界，不表示业务、接口或部署已经实现。正式共同评审与具体契约记录仍待补。

 ## 1. 当前边界

@@ -42,3 +42,12 @@
 ## 5. 未决与评审出口

 Q12 主数据存量、Q14 隐私留存/申诉、S03 权限映射、通知渠道、动态码安全、服务认证/回调、版本与在途创建安全关闭仍须契约和共同评审。Q08 首轮按 M3 服务端授权确认时刻，追溯到发现时间的机制未启用。尚无业务集成、实现或人工验收通过证据。
+
+
+## M2 日期错峰与资源确认截止（2026-12-01）
+
+按 `Asia/Shanghai` 取首次受理日期 `submittedDate` 和使用日期 `useDate`，仅允许 `submittedDate + 3 天 <= useDate <= submittedDate + 7 天`，含两端；不按小时累计，不比较提交与使用时分。
+
+`finalizeBefore = 使用日前一天 22:00:00（Asia/Shanghai）`；每级截止取本级进入后24小时与该上界较早者。M2 终审结果成功落库及 D 原子占用确认都必须严格早于 finalizeBefore。恰好 22:00:00 起拒绝新的终审/占用确认；若仍在确认中，先按原请求核实并安全清理可能已建立的占用，再收敛为 EXPIRED，迟到成功不能重新批准。截止前已持久确认为 APPROVED 的记录不因客户端晚收到响应而失效。
+
+M2持久保存submittedAt、submittedDate、useDate、finalizeBefore及成功时的approvedAt；D接收并校验整室占用confirmBefore，在原子建立时检查排他截止，资源结果保存confirmedAt作为核实依据。日期窗不在审批/恢复时重新计算。正常M2先于M1开放完成，M1从D公示；仍保留异常竞争、多来源、幂等及清理职责，不因错峰取消D统一裁决。依据见 [ADR-0004](../adr/0004-m2-calendar-booking-window.md)。
```

### docs/requirements/M1-requirements.md

R17说明个人开放时从D公示已确认整室占用。

```diff
--- 任务前/docs/requirements/M1-requirements.md
+++ 任务后/docs/requirements/M1-requirements.md
@@ -231,7 +231,7 @@

 ### M1-R17 M2 整室占用

-M2 仅在两级审批完成且 D 成功建立整室占用后正式生效。
+M2 仅在两级审批完成且 D 成功建立整室占用后正式生效。按2026-12-01补充确认，M2申请日期为受理日期后第3～7天（含），且终审及D确认严格早于使用日前一天22:00；M1从该时刻开放个人预约时，应查询D并公示已有整室占用，不能预约对应座位。

 对应时段内，所有所属座位禁止新个人预约，时间轴显示黄色。普通整室申请不得覆盖已确认的个人预约。

```

### docs/requirements/M2-requirements.md

V0.2；R06/R10/R11、状态表、P0范围、参数表及T05/T16/T22同步。

```diff
--- 任务前/docs/requirements/M2-requirements.md
+++ 任务后/docs/requirements/M2-requirements.md
@@ -1,8 +1,8 @@
-# M2 整教室预约与审批模块需求规格说明书 V0.1
+# M2 整教室预约与审批模块需求规格说明书 V0.2

 > 项目名称：校园资源服务平台
 > 模块：M2 — 整教室预约与审批
-> 版本：V0.1
+> 版本：V0.2（2026-12-01日期窗口与确认截止修订）
 > 状态：**需求评审稿 /  开发输入稿（尚未实现或验收）**
 > 适用阶段：第一次功能迭代，兼顾后续跨模块联调
 > 关联模块：D（公共资源、身份权限、统一占用）、M1（个人自习座位预约）、M3（物业报修）
@@ -128,7 +128,7 @@

 ### M2-F03 提交申请

-表单至少包含：教室、预约开始时间、结束时间、用途、预计参与人数。申请人身份由服务端获取。
+表单至少包含：教室、预约开始时间、结束时间、用途、预计参与人数。申请人身份由服务端获取。页面按服务端校园日期提供第3～7天可选日期，显示使用日前一天22:00的最终确认上界；日期合法仍须符合开放时间，提交后端重验。

 - 用途为非空字符串，去除首尾空白后长度 `5～200` 个字符（确认文件 S02-M2）。
 - 预计人数为 `1` 至 D 返回的教室有效容量，不能为小数；容量未知时不得跳过人数校验并默许申请成功。
@@ -155,7 +155,7 @@

 ## 四、整教室申请业务规则

-> **参数依据**：本节采用确认文件 Q05/S02-M2：滚动 336 小时窗口、最低提前 2 小时、单次 1–8 小时、半小时边界、每级 24 小时且不晚于开始。M1 无每日累计额度，两个模块的单次时间规则分别执行。
+> **参数依据**：本节采用确认文件 Q05/S02-M2：提交日期后第 3～7 天（含两端）、单次 1–8 小时、半小时边界；每级最多 24 小时且终审/D占用确认须早于使用日前一天22:00。M1 无每日累计额度，两个模块的单次时间规则分别执行。

 ### M2-R05 时间标准与区间

@@ -165,12 +165,14 @@
 - 起止时刻须位于整点或半点，秒和更小单位必须为零；例如 `09:00～10:30` 合法，`09:15～10:15` 非法。
 - 整室可申请时段 `07:00～22:00`，并同时受 D 返回的教室开放时间限制；两者取交集。特殊时段若需开放，先变更经评审的配置而不是绕过后端校验。

-### M2-R06 申请时间窗口（Q05 答复）
-
-- 申请时计划开始时间须**至少晚于或等于当前服务端时间 2 小时**。
-- 以服务端受理时刻滚动计算，最早可提前 **336 小时**提交，`startAt <= now + 336 hours`，恰好上限允许。11 月 28 日 00:10 提交时上限为 12 月 12 日 00:10；结合每日开放及半小时边界，最晚可选 12 月 11 日 21:00～22:00。
-- 单次申请最短 **1 小时**、最长 **8 小时**，上下限均包含。
-- 以上是 M2 特有规则，与 M1 的前一晚 22:00 开放、单次固定最多 4 小时且无每日累计额度互不混用。
+### M2-R06 申请日期窗口（2026-12-01 补充确认）
+
+- 按 `Asia/Shanghai` 取首次受理日期 `submittedDate` 和使用日期 `useDate`，仅允许 `submittedDate + 3 天 <= useDate <= submittedDate + 7 天`，含两端；不按小时累计，不比较提交与使用时分。
+- 例如 9 月 1 日 17:00 提交，可申请 9 月 4 日至 9 月 8 日任一合法时段，9 月 4 日 08:00–10:00 合法；9 月 1、2、3 日及 9 月 9 日以后不合法。日期合法后仍须满足 R05 的开放时间、半小时粒度和同日规则。
+- 跨月、跨年按日历日期加天。例如 12 月 29 日可申请次年 1 月 1 日至 1 月 5 日；校园日期午夜切换窗口，不能按 UTC 日期直接判断。
+- 日期窗口只在首次受理新申请时校验，持久保存 submittedAt、submittedDate、useDate 和 finalizeBefore。相同幂等请求继续查询/恢复既有结果，审批不按当日重新套日期窗；新申请用新的受理日期校验。
+- 单次最短 1 小时、最长 8 小时，含上下限；不改变 M1 前一晚 22:00 开放、单次固定最多 4 小时及无日额度。
+- `finalizeBefore = 使用日前一天 22:00:00（Asia/Shanghai）`。本窗口使整室申请早于 M1 开放，终审及 D 确认的完成上界由 R10/R11 保证；待审仍不占用，不向学生公示为已批准。

 ### M2-R07 申请前资格校验

@@ -182,7 +184,7 @@
 4. 用途和预计人数符合 F03。
 5. D 当前可用性检查未发现阻断来源；D 查询失败则本次申请返回明确失败，不能把未知视为可用。

-本次可用性预检不是占用操作；提交后到终审之间，M1 或其他 M2 可能合法占用该教室。预检通过后创建申请为 `PENDING_L1`，不调用 D 创建整室占用。
+本次可用性预检不是占用操作；新规则下正常 M1 尚未开放该使用日，但其他 M2、维修或主数据变化仍可能产生冲突。不能删除 D 冲突检查，异常/旧数据出现个人占用也不能强制挤占。预检通过后创建申请为 `PENDING_L1`，不调用 D 创建整室占用。

 ### M2-R08 幂等提交

@@ -206,18 +208,18 @@

 **通过：**在 M2 中以同一个审批请求标识锁定该申请的终审处理权，先将状态置为 `CONFIRMING`（正在向 D 确认），再经 D **原子**建立与该申请关联的整室占用。只有确认 D 成功、M2 保存对应占用引用之后，状态才进入 `APPROVED`。将二级审批通过的动作、处理人、时间和 D 确认结果关联记录，不能把“审批意见同意”直接等同于“可使用教室”。

-终审时必须重新校验资源是否可用、教室开放时间和禁用状态是否仍合法，并要求 `now < startAt`。**R06 中“至少提前 2 小时”只在首次提交申请时检查，不能在终审时重新套用，否则正常的两级审批会被错误拒绝。**D 发现已有 M1 占用、其他 M2 占用或 M3 限制时，拒绝本次占用；M2 将申请结束为 `CONFLICT_FAILED`，清楚展示“审批阶段教室已不可用”，保留终审处理记录，不强行挤占任何已有预约。
+终审时重新校验授权、资源可用性、开放时间和禁用状态，并要求 `now < finalizeBefore`。**R06 的提前 3～7 天日期窗只在首次受理时检查，不按终审当天重套。**M2 向 D 的整室创建请求必须携带后端推导的 `confirmBefore=finalizeBefore`；D 以校园使用日期核对该值，并在原子建立占用时再次检查 `now < confirmBefore`，不能先入队后在截止后建立。M2 仅在 D 成功且本地批准结果也严格早于 finalizeBefore 保存成功时进入 APPROVED，并记录真实批准落库时刻 approvedAt；不能用审批请求到达时间冒充完成。D 发现已有 M1 占用、其他 M2 占用或 M3 限制时，拒绝本次占用；M2 将申请结束为 `CONFLICT_FAILED`，清楚展示“审批阶段教室已不可用”，保留终审处理记录，不强行挤占任何已有预约。

 若 D 网络调用超时/返回结果未知，不得立即认定失败并用新来源重复创建；应保留 `CONFIRMING`，以固定的 `applicationId` 和请求标识查询/幂等重试 D 的原操作，直至结果被确认或安全地清理。此期间页面显示“最终确认中”，不可宣称已批准。

 ### M2-R11 两级审批超时自动撤销（Q05 答复）

 - 每个审批阶段最多等待 **24 小时**（从进入该阶段的时间起计算）。
-- 每阶段实际截止时刻 = `min(该阶段进入时间 + 24 小时, 计划开始时间)`。
+- 每阶段实际截止时刻 = `min(该阶段进入时间 + 24 小时, finalizeBefore)`；最终上界为使用日前一天 22:00:00（Asia/Shanghai）。
 - 若处于 `PENDING_L1` 或 `PENDING_L2`，且服务端当前时间 `>=` 当前阶段截止时刻，则申请自动进入 `EXPIRED`，记录发生阶段和超时原因；这就是 M2 的“超时自动撤销”。
 - 精确到边界：若截止时刻为 10:00:00，09:59:59 仍可审批，10:00:00 起不得再审批，无论定时任务是否运行。
-- 已进入 `APPROVED` 的申请不因后续经过 24 小时而“审批超时”，而是在活动结束时完成。
-- `CONFIRMING` 若跨过计划开始时间，必须先通过 D 的幂等查询/释放接口确认没有遗留占用，才能进入 `EXPIRED`；结果仍不确定时维持处理中并持续安全重试，不能假设从未占用。
+- 截止前已进入 `APPROVED` 的申请不因随后经过24小时或finalizeBefore而审批过期，而是在活动结束时完成；响应晚到只查询原成功，不重建占用。
+- `CONFIRMING` 若达到 finalizeBefore，禁止新的批准。即便 D 在截止前建了占用，但 M2 尚未在截止前保存 APPROVED，也须核实并同源释放，或按未知创建关闭协议安全终结，再进入 EXPIRED；资源未知时保持过期清理中的操作进度，不假设从未占用。迟到成功响应不得补批。截止前已保存 APPROVED 的正常请求重放不属于补批。
 - 超时任务正常运行时每 **60 秒**扫描一次；每次执行应幂等。**业务截止的判断以服务端时间为准，不能靠定时任务执行延迟延长可审批时间**。

 ### M2-R12 申请人主动撤销
@@ -251,7 +253,7 @@
 | `CONFIRMING` | 二级同意，D 最终占用确认未结束 | 不确定，必须向 D 核实 |
 | `APPROVED` | D 已确认整室占用，已批准 | 在 `[startAt,endAt)` 有效 |
 | `REJECTED` | 任一级人工驳回 | 否 |
-| `EXPIRED` | 待审超时；或确认过程中超出开始时刻且资源已安全清理 | 否 |
+| `EXPIRED` | 待审超时；或确认达到 finalizeBefore 且资源已安全清理 | 否 |
 | `WITHDRAWN` | 申请人合法主动撤销 | 否 |
 | `CONFLICT_FAILED` | 二级通过后 D 明确拒绝建立整室占用 | 否 |
 | `SYSTEM_CANCELLED` | 与紧急维修停用重叠而被系统撤销 | 否（需确保释放本来源的剩余占用） |
@@ -267,9 +269,9 @@
 | `PENDING_L1`、`PENDING_L2` | 当前级到达截止时刻 | `EXPIRED` |
 | `PENDING_L1`、`PENDING_L2` | 本人主动撤销 | `WITHDRAWN` |
 | `PENDING_L2` | 二级通过并发起 D 原子占用 | `CONFIRMING` |
-| `CONFIRMING` | D 确认占用成功且申请仍有效 | `APPROVED` |
+| `CONFIRMING` | D 占用及 M2 批准结果均在 finalizeBefore 前确认且申请仍有效 | `APPROVED` |
 | `CONFIRMING` | D 明确以资源冲突拒绝 | `CONFLICT_FAILED` |
-| `CONFIRMING` | 已过开始时刻，确认无占用或已安全释放 | `EXPIRED` |
+| `CONFIRMING` | 已到 finalizeBefore，确认无占用或已安全释放 | `EXPIRED` |
 | `APPROVED` | 开始前本人撤销且释放成功 | `WITHDRAWN` |
 | `APPROVED` | 到达结束时刻 | `COMPLETED` |
 | `APPROVED` | 紧急停用命中且有效终止发生于预约结束前 | `SYSTEM_CANCELLED` |
@@ -294,6 +296,8 @@
 6. 若 M1 正在与 M2 并发争用同一教室时段，D 最多允许冲突的一方成功，**不能两方均成功**。

 ### M2-R16 与 M1 既有预约冲突
+
+正常链路中，M2 在使用日前一天22:00之前批准并由D确认占用，M1从该时刻开放预约时即可查询并公示整室占用，相关座位不可预约。日期错峰加终审截止消除正常新申请对既有个人预约的挤占动机；仍保留以下并发/异常保护。

 **普通整室申请不具有强制清场权限。**只要目标时段任意座位存在已确认、仍有效的 M1 占用，D 就不得接受 M2 的整室占用。不得由 M2 擅自取消个人座位预约来“解决冲突”。

@@ -466,7 +470,7 @@
 1. 登录授权与 M2 角色门槛；有权申请的教室/时段查询。
 2. 表单申请提交及本人的申请列表/详情/撤销。
 3. 两级人工审批的待办、通过、驳回、角色与顺序控制。
-4. 24 小时/开始时刻双重截止下的审批超时自动撤销。
+4. 24 小时/使用日前一天22:00双重截止下的审批超时自动撤销。
 5. 终审通过后经 D 原子建立整室占用；占用失败明确展示，M1 座位时间轴联动。
 6. 已批准且尚未开始时的申请撤销与来源占用释放；到期自然完成。
 7. M3 紧急停用的接收与安全取消闭环（在 D/M3 联调具备后验收）。
@@ -484,9 +488,9 @@
 | --- | --- | --- |
 | 申请资格 | D 中显式授予 `M2_APPLY` | 由 D 组确认权限配置与人员范围 |
 | 审批责任 | 2 级人工，一级院系/区域，二级校级/终审 | 明确审批人及教室管理范围，禁止本人审批 |
-| 申请开放范围 | 最迟开始前 2 小时、最早滚动提前 336 小时 | 若调整，更新规则、表单与边界测试 |
+| 申请开放范围 | 受理日期后第 3～7 天，含两端、按校园日期 | 若调整，更新规则、表单与边界测试 |
 | 申请时长 | 1～8 小时，半小时粒度 | 与教室开放时间和 D 资源能力校验一致 |
-| 审批时限 | 每级 24 小时，且不晚于计划开始 | 统一服务端截止判断和定时任务 |
+| 审批时限 | 每级 24 小时，且终审/D确认严格早于使用日前一天22:00 | 统一服务端截止判断和定时任务 |
 | D 资源接口 | D 原子建立/查询/释放 `M2` 来源整室占用 | 开发前确认接口、鉴权、幂等和错误码 |
 | M3 通知链路 | D 先建限制再通知 M2 | 明确回调认证、事件 ID、延迟及重试 |
 | 撤销中/占用确认中 | 对外显示处理中，后台持久化核实结果 | 不得假成功或遗留来源占用 |
@@ -505,7 +509,7 @@
 | M2-T02 | 只有 M1 座位权限的学生创建 M2 申请 | `403`，不因 M1 权限自动获批 |
 | M2-T03 | 用户提交自己无权限访问的教室 | 拒绝，不暴露无权限信息 |
 | M2-T04 | 时间不在开放区间、跨日、非半小时边界或长短不合规 | 后端拒绝；不产生申请 |
-| M2-T05 | 开始恰好为当前时间+2小时/略早，或受理时刻+336小时/略晚；跨日滚动窗口 | 合法选时且其他条件相同，两个边界允许、边界外拒绝；不按自然日扩窗，最低提前量仅创建时检查 |
+| M2-T05 | 9月1日17:00申请9月4日08:00–10:00、9月8日合法时段，以及9月1/2/3/9日；跨午夜/月/年和UTC偏移 | 第3/7天合法时段允许，窗口外拒绝；按Asia/Shanghai日期，不比较时分或折算小时；审批不重套日期窗 |
 | M2-T06 | 申请时段已有一个有效 M1 座位预约 | 申请可用性预检拒绝；不得强制取消 M1 |
 | M2-T07 | D 无法查询可用性 | 创建失败并给出依赖错误；不假设空闲 |
 | M2-T08 | 相同申请人的同一 `Idempotency-Key` 重试 | 返回同一申请 ID，不重复建单 |
@@ -516,13 +520,13 @@
 | M2-T13 | 申请人自己审批，或同一人同时审两级 | 拒绝；不得因兼有角色放行 |
 | M2-T14 | 非管理范围内的审批人审单 | `403`；申请不变 |
 | M2-T15 | 两人并发审批同一待办 | 至多一个审批操作推动状态；审批日志不重复 |
-| M2-T16 | 截止时间前 1 秒与恰好截止时刻审批 | 前者满足时间条件；后者拒绝且进入/最终收敛到 `EXPIRED` |
+| M2-T16 | 阶段截止及使用日前一天22:00前1秒/恰好22:00审批；D占用与M2批准在截止两侧交错 | 前者须全部确认才批准；恰好截止拒绝新批准，确认中/迟到成功须安全清理后EXPIRED；旧APPROVED查询不受影响 |
 | M2-T17 | 一级已等待 24 小时；二级尚未截止 | 仅超时对应阶段；另一条申请不受影响 |
 | M2-T18 | 定时任务延迟执行后才发起过期审批 | 不因任务延迟放行；最终记超时 |
 | M2-T19 | 二级通过，D 成功建立整室占用 | 状态 `APPROVED`，占用来源 M2 可追溯，所属全部座位对应时段黄色且无法再约 |
 | M2-T20 | 已有 M1 预约与 M2 终审确认并发发生 | D 最多一方成功；失败方保持正确业务状态；M1 不被强制取消 |
 | M2-T21 | 两个不同 M2 申请竞争同一教室重叠时段 | 最多一个建立整室占用；另一个 `CONFLICT_FAILED` |
-| M2-T22 | 终审调 D 超时且 D 可能已创建占用 | 保持 `CONFIRMING` 并幂等核实，不重复占用、不假成功 |
+| M2-T22 | 终审调D超时，D可能已创建；确认跨finalizeBefore及晚到重试 | 截止前原请求核实；截止起只核实/清理，不补批；D拒绝截止后新建，旧创建安全关闭后才EXPIRED |
 | M2-T23 | 待审申请本人撤销，随后原审批人点击通过 | 申请停留 `WITHDRAWN`，不建立占用 |
 | M2-T24 | 已批准申请在开始前本人撤销 | 仅释放本申请来源，占用消失，其他来源保持 |
 | M2-T25 | 已批准申请在开始时刻/开始后尝试本人普通撤销 | 拒绝；不直接释放进行中的占用 |
@@ -578,4 +582,4 @@

 ---

-**文档状态说明**：本文件是基于课程任务书和 M1 V0.4 形成的 **M2 设计建议与可执行需求基线草案**，不是已实现功能的证明。开发前应先与 D、M1、M3 负责人确认第十节决策点，其中业务参数按确认文件答复执行，仍需冻结具体权限映射、D 原子占用契约与紧急停用回调。正式实现和验收过程中，在 Git 中持续维护本规格、ADR、需求到测试的追踪关系。
+**文档状态说明**：本文件是基于课程任务书和 M1 V0.4 形成的 **M2 设计建议与可执行需求基线草案**，本次日期与确认截止以确认文件2026-12-01补充为准，不是已实现功能的证明。开发前应先与 D、M1、M3 负责人确认第十节决策点，其中业务参数按确认文件答复执行，仍需冻结具体权限映射、D 原子占用契约与紧急停用回调。正式实现和验收过程中，在 Git 中持续维护本规格、ADR、需求到测试的追踪关系。
```

### docs/requirements/README.md

跨模块整室预约的时间窗口与公示追踪。

```diff
--- 任务前/docs/requirements/README.md
+++ 任务后/docs/requirements/README.md
@@ -20,7 +20,7 @@
 | D-02 | 附件 1 | 空间/座位登记注销、唯一编号、可用性、开放时间、院系限制/插座属性 | 待细化/实现 |
 | D-03 | 第二节 | 通知/审计，渠道、保留期限、追溯查询待定 | 待细化/实现 |
 | INT-01 | 第二节跨模块 | M3 向 D 请求限制；普通维修提示、紧急停用全室阻断、独立验收及安全确认后仅恢复对应来源，多来源并存；与原“维修中全室下架”口径差异待核对 | 待细化/实现 |
-| INT-02 | 第二节跨模块 | M2 终审后请求 D 原子整室占用；未占用的驳回/超时无需释放，已建立仅同源撤销；不能覆盖个人预约 | 待细化/实现 |
+| INT-02 | 第二节跨模块 | M2按受理日期提前第3～7天申请，终审及D占用须在使用日前一天22:00前完成，M1开放即公示；超时/未知先安全清理，不覆盖个人预约 | 待细化/实现 |
 | INT-03 | 第二节跨模块 | D 资源来源 M1/M2/M3 可追溯至各业务记录，各模块保存业务状态/历史；旧 M1 资源权威已由 ADR-0003 替代 | 待细化/实现 |
 | ENG-01 | 第二/六节 | 模块认领/D 归属，书面记录均衡、契约、故障责任及一致过程 | 待确认 |
 | ENG-02 | 第三节人机协作 | 规则版本化，任务有范围/约束/验收且先方案，质量隐患及人工验证有证据 | 规范初建，待实践 |
```

### docs/requirements/integrated-requirements.md

M2日期窗口、终审/过期、Q05、冲突风险与来源版本同步。

```diff
--- 任务前/docs/requirements/integrated-requirements.md
+++ 任务后/docs/requirements/integrated-requirements.md
@@ -1,6 +1,6 @@
 # M1 / M2 / M3 整合需求分析草案

-状态：按需求确认文件同步，未完成实现与正式人工验收。初稿日期：2026-10-26；本次同步日期：2026-11-29。AI 辅助整理；任务 ID、负责人、评审人及评审结论待团队补充。本文描述计划需求，不表示功能已实现，也不代替接口契约或数据库设计。
+状态：按需求确认文件同步，未完成实现与正式人工验收。初稿日期：2026-10-26；本次同步日期：2026-12-01。AI 辅助整理；任务 ID、负责人、评审人及评审结论待团队补充。本文描述计划需求，不表示功能已实现，也不代替接口契约或数据库设计。

 > 同步依据：2026-11-29 用户指定 [requirements_confirm.md](requirements_confirm.md) 为权威，并明确资源管理统一归 D、取消 M1 每日个人预约额度。本文同步明确答复；仍留空或明确待共同评审的事项不视为已决定。业务实现与正式人工验收尚未完成。

@@ -13,7 +13,7 @@
 | G | [AGENTS.md](../../AGENTS.md) §1–4、§8–9 | 按用户明确授权同步 D 边界，其他工程/人工评审约束保持 |
 | P | [根 README](../../README.md)、[初始需求追踪](../requirements/README.md) | 仓库现状与课程要求索引；不是完整批准基线，本文未重新逐页核验任务书 PDF |
 | S1 | [M1 V0.5](../requirements/M1-requirements.md) | 原文状态为需求评审稿，保留 M1-R01–R24、M1-F01–F06 |
-| S2 | [M2 V0.1](../requirements/M2-requirements.md) | 需求评审/开发输入稿，保留 M2-R01–R23、M2-F01–F06、M2-T01–T33；业务参数按确认文件同步，具体角色映射/字段与接口仍待评审 |
+| S2 | [M2 V0.2](../requirements/M2-requirements.md) | 需求评审/开发输入稿，保留 M2-R01–R23、M2-F01–F06、M2-T01–T33；业务参数按确认文件同步，具体角色映射/字段与接口仍待评审 |
 | S3 | [M3 V0.2](../requirements/M3-requirements.md) | 当前为需求评审稿，保留 M3-R01–R24、M3-F01–F06 和 M3-T01–T53；业务参数按填写答复同步，具体契约及正式共同评审记录仍待补 |
 | A | [ADR-0001](../adr/0001-repository-boundaries.md)、[ADR-0002](../adr/0002-python-environment-and-ci.md) | 保留原评审状态；资源归属由 ADR-0003 及本次用户授权同步，正式共同评审记录待补 |

@@ -317,9 +317,9 @@

 **M2-R06 申请时间窗口与时长**

-至少提前 2 小时、最早滚动提前 336 小时申请，边界包含，单次使用 1–8 小时。M2 保留整点或半点边界，M1 只允许整点且无每日累计额度。最低提前 2 小时仅在提交时校验。
-
-滚动窗口按服务端受理时刻起 336 小时，不按自然日。例：11 月 28 日 00:10 提交，上限为 12 月 12 日 00:10；结合开放时段，最晚可选 12 月 11 日 21:00～22:00。
+按 `Asia/Shanghai` 取首次受理日期 `submittedDate` 和使用日期 `useDate`，仅允许 `submittedDate + 3 天 <= useDate <= submittedDate + 7 天`，含两端；不按小时累计，不比较提交与使用时分。单次使用1–8小时、半小时起止，日期窗仅首次创建校验；审批和原请求恢复不按新的当前日期重套。
+
+9月1日17:00可申请9月4日08:00–10:00及9月8日任一合法时段；9月1/2/3/9日不可申请。跨月/跨年按日期加天，不折算小时。`finalizeBefore = 使用日前一天 22:00:00（Asia/Shanghai）`，两级终审及D占用均须在此之前完成。

 **M2-R07 提交前校验**

@@ -337,15 +337,15 @@

 **M2-R10 二级审批与占用确认**

-二级通过后先进入“确认中”（`CONFIRMING`），重新检查开放、禁用和当前时间仍早于开始时间等条件。资源占用和本地关联记录都确认后，才转为“已批准”（`APPROVED`）。
+二级通过后先进入“确认中”（`CONFIRMING`），重新检查授权、开放、禁用和当前时间严格早于finalizeBefore等条件。向D携带confirmBefore，由D在原子建立时核对；只有D占用和M2本地批准结果都在使用日前一天22:00之前确认，才转为“已批准”（`APPROVED`）。

 冲突时转为 `CONFLICT_FAILED`。结果未知时按固定来源核实，不重复创建占用。

 **M2-R11 审批超时自动撤销**

-每级审批最多 24 小时，实际截止取“进入本级后 24 小时”和“使用开始时间”两者较早值。到点仍待审则转为“已过期”（`EXPIRED`），后台正常每 60 秒检查。
-
-若占用确认过程跨过使用开始时间，须先清理可能建立的占用，再确认过期，不能遗留占用。
+每级审批最多 24 小时，实际截止取“进入本级后24小时”和“使用日前一天22:00”两者较早值。到点仍待审则转为“已过期”（`EXPIRED`），后台正常每 60 秒检查。
+
+若占用确认达到finalizeBefore，禁止补批；先按原请求核实并安全清理可能建立的占用，再确认过期。D在截止后不能新建；迟到成功不复活已过期意图。

 **M2-R12 申请人主动撤销**

@@ -367,7 +367,7 @@

 先完成审批，再确认资源占用。成功后该时段内全部座位显示整室占用的黄色状态。

-终审占用与 M1 个人预约并发时，冲突双方至多一方成功，不能都通过。
+正常M2须在M1使用日前一天22:00开放前完成批准与D占用，M1开放时即可公示并阻止相关座位预约。仍保留D的统一原子冲突检查，异常并发至多一方成功。

 **M2-R16 不覆盖已有个人预约**

@@ -648,7 +648,7 @@
 | Q02 签到与提醒 | 动态教室码；开始前 15 分钟至开始后第 15 分钟末可签到；首迭代三类提醒 | 业务规则已同步；编码安全与投递具体渠道仍待契约确认 |
 | Q03 维修何时停用 | 普通仅提示、紧急先阻断、计划冲突拒绝；独立验收与安全恢复分别授权 | 按填写意见同步；课程差异及正式共同评审证据待补 |
 | Q04 预约粒度与延期 | M1 整点 1–4 小时且上限固定；再约与运营查询建议后续迭代 | 保留课程可配置要求差异和延期验收 |
-| Q05 M2 审批资格与时间 | 按教室授权两级隔离审批；提前 2–336 小时；1–8 小时半小时边界；每级 24 小时且不晚于开始 | 具体角色映射仍待 D 确认 |
+| Q05 M2 审批资格与时间 | 按教室授权两级隔离审批；按受理日期提前第3～7天（含）；1–8小时半小时边界；每级24小时且终审/D确认早于使用日前一天22:00 | 具体角色映射仍待 D 确认 |
 | Q06 M3 来源与编号 | 以 M3 V0.2 及本次问卷同步修订为输入，引用 R/F/T 编号 | 旧章节与正文缺失说法已同步，正式版本评审证据待补 |
 | Q07 M3 验收与超时 | 采用分段时限、连续时间、60 秒检查和独立验收；无人合格保留待验收 | 角色映射与正式评审记录仍待补 |
 | Q08 停用可信时间 | 首轮采用 M3 授权人员服务端确认时间，由 D 保存并协调；不以通知到达时间替代 | 历史追溯更正权限/证据仍待确认；签到边界见问卷新增澄清 |
@@ -667,14 +667,14 @@
 | 风险 | 来源 | 风险及应核验结果 |
 | --- | --- | --- |
 | C01 并发预约 | M1-R08–R10/R15；M2-R15–R16 | 查询后写入有竞争；同座位、同用户跨座位、同用户不重叠且累计超过 4 小时允许、第三次违约到期同时创建均需测试；冲突至多一成功、无日额度限制、不以延迟计数放行 |
-| C02 整室与座位竞争 | M1-R17；M2-R10/R15 | 锁不同对象可双成功；必须覆盖“教室范围与其全部座位”共同冲突域；待审不锁定，终审与个人创建串行裁决 |
+| C02 整室与座位竞争 | M1-R17；M2-R10/R15 | 锁不同对象可双成功；必须覆盖“教室范围与其全部座位”共同冲突域；待审不锁定，正常终审先于个人开放；D仍原子裁决异常并发 |
 | C03 跨模块部分成功 | M1-R10/R23；M2-R19–R21；M3-R05/R22 | 占用已建、响应丢失、本地保存失败、进程重启会遗留占用；固定来源核实、恢复或仅释放本来源；未知不成功、不换新请求重建 |
 | C04 紧急与创建/签到竞争 | M1-R19–R22；M2-R18；M3-R18/R19 | 先取消后阻断会产生新预约；先建立限制再处理业务，阻断后的创建拒绝，阻断前已确认记录最终取消；停用和 CONFIRMING 并发不得漏单，见 Q09 |
 | C05 紧急与超时/完成竞争 | M1-R14–R16/R22；M2-R18 | 消息处理时间不能代替生效时间；截止时刻之前/恰好/之后停用分别验证免责边界；误记撤销留痕，重算月资格；结束后生效不误改 |
 | C06 签到边界与任务延迟 | M1-R12/R14/R23–R24 | 开始后第 15 分钟末仍能签到，开始后 16 分钟起拒绝；后台晚跑不能延窗；取消/签到、签到/超时只有一个合法结果，重试不重复违约 |
 | C07 截短与后续预约 | M1-R08/R13；M2-R12–R14 | 实际 11:10 释放不能舍入11:00；释放未知不可假成功；提前结束、终止与新约竞争保持资源裁决一致，不设额度，历史不被覆盖 |
 | C08 多来源与乱序 | M1-R21–R22；M2-R14/R18；M3-R20/R21 | 工单 A/B 与长期禁用并存，恢复 A 不能清 B；重复创建/解除、解除先到、旧创建晚到不复活，已取消不恢复；须保留历史，见 Q11 |
-| C09 审批/派单并发 | M2-R03/R09–R12/R20；M3-R07–R09 | 同级多人审批、审批与截止/撤销、改派与旧维修人完工竞争；至多一有效决定/当前维修人，旧写权限失效，不越级 |
+| C09 审批/派单并发 | M2-R03/R09–R12/R20；M3-R07–R09 | 同级多人审批、审批与阶段截止/使用日前一天22:00/撤销、改派与旧维修人完工竞争；至多一有效决定/当前维修人，旧写权限失效，不越级 |
 | C10 主数据及范围变化 | M1-R01/R09；M2-R07/R10；M3-R07 | 预检后禁用/改开放/收回资格需重验，旧缓存不得绕过；既有预约如何处置须 Q12 确认，不能以新规则静默清除 |
 | C11 计划限制与恢复 | M1-R19；M2-R17；M3-R08/R17/R20 | 计划与既有占用冲突拒绝、不取消；未来 ACTIVE 不代表已生效；不得在未确认阻断前开需停用施工；到期/延长/验收未知不自行释放，见 Q11 |

```

### docs/decisions/requirements_confirm.md

新增12月1日权威补充，替换Q05旧窗口与审批截止答复。

```diff
--- 任务前/docs/decisions/requirements_confirm.md
+++ 任务后/docs/decisions/requirements_confirm.md
@@ -14,6 +14,18 @@
 - 本次授权解决文档同步口径，不伪造全组签字、课程要求变更批准、接口冻结或运行验收。动态码安全细节、通知具体渠道、人工介入阈值、主数据变更的共同结论、隐私留存等未答事项继续保留。

 架构变更依据与影响见 [ADR-0003](../adr/0003-unified-resource-ownership.md)。
+
+## 2026-12-01 M2 日期窗口与终审截止补充确认
+
+用户本次明确修改并补充确认，替代 Q05 原先的滚动小时窗口及以计划开始为审批上限的答复：
+
+- 按 `Asia/Shanghai` 取首次受理日期 `submittedDate` 和使用日期 `useDate`，仅允许 `submittedDate + 3 天 <= useDate <= submittedDate + 7 天`，含两端；不按小时累计，不比较提交与使用时分。例如 9 月 1 日 17:00 可申请 9 月 4 日至 9 月 8 日任一符合开放时间/时长/半小时粒度的时段，包括 9 月 4 日 08:00–10:00；9 月 1、2、3 日及 9 月 9 日以后均不可申请。跨月/跨年按日历日期加天，不折算为 72–168 小时。
+- 用户进一步确认：整室终审及 D 占用确认必须在个人预约开放前完成。`finalizeBefore = 使用日前一天 22:00:00（Asia/Shanghai）`；每级截止改为 `min(进入本级时刻 + 24 小时, finalizeBefore)`，审批和资源确认均使用排他上界。
+- M2 终审结果成功落库及 D 原子占用确认都必须严格早于 finalizeBefore。恰好 22:00:00 起拒绝新的终审/占用确认；若仍在确认中，先按原请求核实并安全清理可能已建立的占用，再收敛为 EXPIRED，迟到成功不能重新批准。截止前已持久确认为 APPROVED 的记录不因客户端晚收到响应而失效。
+- 日期窗口仅在首次创建申请时校验。审批继续核实当前授权、截止和 D 资源，不按审批当天重套提前 3～7 天；原已受理请求的同键查询/恢复也不被新日期误判为新申请。单次 1–8 小时、半小时粒度、两级隔离审批、待审不占用保持。
+- 已批准且在 D 确认的整室占用，应在 M1 使用日前一天 22:00 开放预约时从 D 查询结果公示；M1 不得预约对应座位。仍保留 D 的统一原子冲突裁决和按来源恢复，不能用日期错峰代替并发/异常保护。
+
+决策依据为用户 2026-12-01 的两次明确指令，不代填组员签字。见 [ADR-0004](../adr/0004-m2-calendar-booking-window.md)；接口字段及失败恢复草案仍需提供方/调用方共同评审。

 ## 如何理解标记、如何填写

@@ -142,9 +154,9 @@

 - 谁可获得申请权限？一级、二级审批分别对应什么角色和教室范围？建议由 D 向已登录用户显式授予整室申请权限和教室范围。M1 座位预约权限和管理员身份均不自动授予整室申请资格。一级由获授权的院系或区域管理人员负责，二级由获授权的校级终审人员负责，两级均限于各自获授权的教室。具体角色和授权范围与 D 共同确认。
 - 是否采用两级审批、申请人不得自审及两级审批人员隔离？具体规则：采用两级依次人工审批。申请人不可自审，同一人即使兼具两级权限，也只能审批同一申请的其中一级。后端每次审批均核验当前权限、教室范围、审批阶段和截止时间。
-- 是否采用开始前至少 2 小时申请、最早提前 14 天、单次 1–8 小时、半小时边界、07:00–22:00 且受教室开放时间限制？逐项修改：采用这些参数，提前量与时长均包含上下限。以 `Asia/Shanghai` 的服务端时间为准，起止须为整点或半点，区间左闭右开，且同日在 07:00–22:00 与教室实际开放时间的交集内。最低提前 2 小时仅在创建时校验。
-- “14 天”按自然日还是从提交时刻滚动 14×24 小时？请给一组跨日例子的允许最晚开始时刻：按服务端受理时刻滚动 336 小时，计划开始恰好等于上限时允许。11 月 28 日 00:10 提交，上限为 12 月 12 日 00:10。若教室每日 07:00–22:00 开放，最晚可选 12 月 11 日 21:00 开始、22:00 结束，12 月 12 日 07:00 已超出申请窗口。
-- 是否每级 24 小时且最迟不超过计划开始？临近开始无法走完审批时如何提示和终止？采用本级进入时刻加 24 小时与计划开始时刻的较早者作为截止。页面显示本级截止，同时提示临近活动开始可能无法完成两级审批。到达截止即禁止审批，待审申请自动过期并注明阶段。若终审占用仍在确认且已到开始时刻，先核实原操作并清理可能遗留的占用，确认后再显示过期。
+- 申请日期窗口、时长和每日时段最终采用什么规则？2026-12-01 用户更新：提交日期后第 3～7 天（含两端、按日期），单次 1–8 小时、半小时边界、同日 07:00–22:00 与 D 开放时间交集。日期窗仅创建时校验。
+- 天数如何计算？采用校园日期相加，不按滚动小时。9 月 1 日 17:00 受理，可预约 9 月 4 日 08:00–10:00，也可选 9 月 8 日合法时段；9 月 3 日和 9 月 9 日均不可选。旧滚动窗口答复由本次更新替代。
+- 审批与资源确认何时截止？每级截止为 min(本级进入时刻+24小时, 使用日前一天22:00)。两级审批、D占用确认和M2批准结果均须严格早于该最终上界；确认中跨截止先核实并清理后过期，不迟到补批。

 依据：整合需求 Q05；M2-R01–R06/R09–R11、§10.3。

```

### tests/README.md

验证方向增加校园日期/22点边界。

```diff
--- 任务前/tests/README.md
+++ 任务后/tests/README.md
@@ -4,6 +4,6 @@

 模块内测试随代码维护；此目录后续加入契约、真实网络集成、端到端及迁移验证。当前没有业务集成或数据库验证，TestClient 不等同于跨模块网络集成。命令见[根 README](../README.md#本地开发与基础验证)。

-关键验证：权限/院系限制、M1 整点与固定单次 1–4 小时、无日累计额度；M2 半小时与滚动 336 小时窗口、每日动态教室编码、提醒/取消三个时点、分钟末签到边界（09:15:59 允许、09:16:00 起超时）、第三次月违约禁新约并请求 D 清理已有有效预约、M2→D 整室占用与同源撤销、M3→D 普通维修提示/紧急停用/验收安全确认后恢复、多来源并存/追溯、重复或失败写回、空库迁移及旧数据升级。未定政策先形成验收标准。
+关键验证：权限/院系限制、M1 整点与固定单次 1–4 小时、无日累计额度；M2 半小时与校园日期后第3～7天窗口（含两端、跨午夜/月/年）；终审/D确认须早于使用日前一天22:00、迟到成功清理不补批、每日动态教室编码、提醒/取消三个时点、分钟末签到边界（09:15:59 允许、09:16:00 起超时）、第三次月违约禁新约并请求 D 清理已有有效预约、M2→D 整室占用与同源撤销、M3→D 普通维修提示/紧急停用/验收安全确认后恢复、多来源并存/追溯、重复或失败写回、空库迁移及旧数据升级。未定政策先形成验收标准。

 禁止常量断言、mock 被测逻辑或用模拟接口冒充链路打通。关键规则经可控破坏/故障注入验证测试失败，再恢复并记录证据。测试库与生产隔离，用合成数据，协调部署窗口。文档初始化只验证目录/链接/差异，不构造无意义业务测试。
```

## 4. 验证与待人工验收

四份OpenAPI、75个操作、共享引用和需求编号覆盖校验通过；12组/44次请求响应结构通过（含1个故意无效评分负例），11个日期窗口例及10个申请快照日期一致。Ruff及差异格式检查通过。业务尚未实现，不声称已通过真实网络、并发/故障注入、数据库迁移或发布验收；具体契约字段仍待共同评审。
