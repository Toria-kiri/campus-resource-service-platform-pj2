# 网络接口清单

版本0.4.0-draft；2026-12-04业务已确认，字段与实现方案待共同技术检查；全部业务未实现。D的“提供方”与“主要实现方”不同：实现方不改变D所有权。用户和模块均显式携带各自基础网络凭据，无Cookie/CSRF。普通用户不能调用服务资源写入。

| ID | 提供方 | 主要实现方 | 调用方 | 方法与路径 | 用途 | 阶段 | 需求 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| D01 | D | M2 | USER | `GET /api/v1/d/context` | 查询当前可信身份、权限和资源范围 | P0 | D-01, Q01, S03 |
| D02 | D | M2 | SERVICE | `POST /service/v1/d/authorization-checks` | 核实受委托用户的操作资格 | P0 | D-01, Q05, Q07, S03, M3-R02 |
| D03 | D | M1 | EITHER | `GET /api/v1/d/rooms` | 查询授权教室主数据 | P0 | D-02, M1-F01, M2-F01, M3-F01 |
| D04 | D | M1 | EITHER | `GET /api/v1/d/rooms/{roomId}` | 查询教室主数据 | P0 | D-02, M1-F01, M2-R07, M3-R04 |
| D05 | D | M1 | EITHER | `GET /api/v1/d/rooms/{roomId}/seats` | 查询教室座位 | P0 | D-02, M1-F02, M3-R04 |
| D06 | D | M1 | EITHER | `GET /api/v1/d/availability` | 查询脱敏资源区间快照 | P0 | Q01, Q12, M1-F03, M2-F02, M3-F06, M1-R21, D-R01 |
| D07 | D | M1 | SERVICE | `POST /service/v1/d/claims` | 原子建立个人或整室占用 | P0 | Q01, Q15, M1-R08, M1-R09, M1-R10, M2-R15, M2-R16, M1-R17, D-R02 |
| D08 | D | M1 | SERVICE | `GET /service/v1/d/claims/{claimId}` | 核实本来源占用 | P0 | Q15, M1-R10, M2-R19, M1-R16, M2-R13, D-R02, D-R04 |
| D09 | D | M1 | SERVICE | `POST /service/v1/d/claims/{claimId}/release` | 按来源释放或截短占用 | P0 | M1-R11, M1-R13, M1-R14, M1-R15, M2-R14, Q11, M1-R20, M2-R18, D-R02, D-R04 |
| D10 | D | M1 | SERVICE | `POST /service/v1/d/restrictions` | 建立计划/紧急教室或单座位限制 | P0 | Q01, Q03, Q08, M3-R17, M3-R18, M1-R19, M2-R17, M3-R13, D-R03 |
| D11 | D | M1 | SERVICE | `GET /service/v1/d/restrictions/{restrictionId}` | 查询限制及历史来源 | P0 | M3-R20, M3-R21, Q11, D-R03 |
| D12 | D | M1 | SERVICE | `POST /service/v1/d/restrictions/{restrictionId}/release` | 只解除指定版本的本来源限制 | P0 | M3-R20, M3-R21, Q11, M1-R21, M3-R13, D-R03 |
| D13 | D | M1 | SERVICE | `GET /service/v1/d/operations/{requestId}` | 按原请求核实资源操作 | P0 | Q10, Q11, Q15, M3-R22, M2-R21, M3-R23, D-R04 |
| D14 | D | M1 | SERVICE | `POST /service/v1/d/operations/{requestId}/close` | 封存创建请求并清理确切来源 | P0 | Q11, Q15, M3-R22, M2-R21, M3-R21, D-R04 |
| D15 | D | M1 | SERVICE | `POST /service/v1/d/maintenance-notices` | 发布普通维修脱敏提示 | P0 | M3-R16, M3-F06, M1-R18, M2-R17, D-R05 |
| D16 | D | M1 | SERVICE | `POST /service/v1/d/maintenance-notices/{noticeId}/retract` | 撤除本工单提示 | P0 | M3-R16, M3-R20, M3-F06, D-R05 |
| D17 | D | M1 | SERVICE | `POST /service/v1/d/check-in-code-verifications` | 核验当日六位教室动态码 | P0 | Q02, M1-R12, D-R06 |
| D18 | D | M3 | SERVICE | `POST /service/v1/d/notifications` | 即时邮件单渠道通知 | P0 | Q02, Q14, M1-R24, M1-R14, M1-R20, M1-R29 |
| D19 | D | M3 | SERVICE | `GET /service/v1/d/notifications/{notificationId}` | 查询邮件发送结果 | P0 | Q14, D-03, M1-R24, M1-R29 |
| D20 | D | M3 | SERVICE | `POST /service/v1/d/audit-events` | 记录必要公共审计 | P0 | D-03, M3-R24, M2-R22, M3-R15 |
| D21 | D | M3 | USER | `GET /api/v1/d/audit-events` | 授权查询公共审计 | P0 | D-03, Q14 |
| D28 | D | M2 | USER | `PUT /api/v1/d/grants/{grantId}` | 配置受限单项权限授权 | P0 | D-01, S03 |
| D29 | D | M2 | SERVICE | `GET /service/v1/d/maintenance-workers` | 查询授权教室的可派维修人员 | P0 | M3-R07, S03 |
| D30 | D | M1 | SERVICE | `GET /service/v1/d/coordination/{coordinationId}` | 查询停用逐模块协调进度 | P0 | M3-R19, M3-R22, Q10, D-R05 |
| D31 | D | M1 | SERVICE | `GET /service/v1/d/restriction-events/{eventId}` | 核实可信事件及历史区间 | P0 | M1-R22, M2-R18, M3-R21, D-R05, M1-R30 |
| D32 | D | M2 | ANONYMOUS | `POST /api/v1/d/accounts/students` | 学生自助注册 | P0 | D-01, U01, D-R08 |
| D33 | D | M2 | ANONYMOUS | `POST /api/v1/d/sessions` | 账号密码登录 | P0 | D-01, U01 |
| D34 | D | M2 | USER | `POST /api/v1/d/sessions/logout` | 退出当前会话 | P0 | D-01, U01 |
| D35 | D | M1 | USER | `GET /api/v1/d/rooms/{roomId}/check-in-code` | 管理员读取当日教室码 | P0 | Q02, M1-R12, U02, D-R06 |
| D39 | D | M2 | USER | `PATCH /api/v1/d/users/{userId}/email` | 授权管理员维护通知邮箱 | P0 | D-01, D-03, U03, D-R08 |
| D40 | D | M1 | USER | `GET /api/v1/d/reservation-policy` | 读取M1个人预约时长配置 | P0 | D-R07, M1-R27 |
| D41 | D | M1 | USER | `PUT /api/v1/d/reservation-policy` | 管理员调整新预约最大时长 | P0 | D-R07, M1-R27 |
| D42 | D | M1 | USER | `PUT /api/v1/d/rooms/{roomId}/status` | 管理员立即启用或停用教室 | P0 | D-02, D-R03, M1-R28 |
| D43 | D | M1 | USER | `PUT /api/v1/d/rooms/{roomId}/opening-windows` | 管理员修改教室开放时间 | P0 | D-02, M1-R28 |
| D44 | D | M2 | USER | `GET /api/v1/d/permissions` | 查询系统权限目录 | P0 | D-01 |
| D45 | D | M2 | USER | `GET /api/v1/d/roles` | 查询角色列表 | P0 | D-01 |
| D46 | D | M2 | USER | `PUT /api/v1/d/roles/{roleId}` | 新增或修改角色权限 | P0 | D-01 |
| D47 | D | M2 | USER | `GET /api/v1/d/users/{userId}/roles` | 查询用户角色分配 | P0 | D-01 |
| D48 | D | M2 | USER | `PUT /api/v1/d/users/{userId}/roles` | 分配用户角色 | P0 | D-01 |
| D49 | D | M2 | SERVICE | `POST /service/v1/d/applicant-student-numbers` | 查询 M2 审批所需的申请人学号 | P0 | D-01, M2-F05 |
| D50 | D | M1 | SERVICE | `POST /service/v1/d/restrictions/{restrictionId}/start` | 确认计划开工并持续阻断 | P1 | M3-R17, M3-R22, D-R03 |
| D51 | D | M1 | SERVICE | `POST /service/v1/d/restrictions/{restrictionId}/reschedule` | 原子改期未开工且不在生效窗口的计划 | P1 | M3-R17, M3-R22, D-R03 |
| D52 | D | M2 | USER | `GET /api/v1/d/users` | 搜索授权对象 | P0 | D-01 |
| D53 | D | M2 | USER | `GET /api/v1/d/roles/{roleId}/members` | 查询角色成员及影响范围 | P0 | D-01 |
| D54 | D | M2 | USER | `GET /api/v1/d/users/{userId}/effective-access` | 查询有效权限来源和历史授权 | P0 | D-01 |
| D55 | D | M2 | USER | `GET /api/v1/d/role-scope-rooms` | 查询可选授权教室 | P0 | D-01 |
| D56 | D | M1 | USER | `GET /api/v1/d/rooms/{roomId}/stop-progress/{coordinationId}` | 查询管理员停用教室的处理进度 | P0 | D-02, D-R03, M1-R28 |
| D57 | D | M2 | USER | `GET /api/v1/d/permission-changes` | 查询权限变更记录 | P0 | D-01 |
| D58 | D | M2 | USER | `POST /api/v1/d/permission-preview` | 预览权限变更 | P0 | D-01 |
| M101 | M1 | M1 | USER | `GET /api/v1/m1/rooms` | 查询个人预约教室 | P0 | M1-F01, M1-R01 |
| M102 | M1 | M1 | USER | `GET /api/v1/m1/rooms/{roomId}/seats` | 查询座位与插座 | P0 | M1-F02 |
| M103 | M1 | M1 | USER | `GET /api/v1/m1/availability` | 查看脱敏座位时间轴 | P0 | M1-F03, S04, M1-R17, M1-R18, M1-F04, M3-F06 |
| M104 | M1 | M1 | USER | `POST /api/v1/m1/reservations` | 创建个人预约 | P0 | M1-R02, M1-R04, M1-R05, M1-R06, M1-R07, M1-R08, M1-R09, M1-R10, Q15, M1-R14, M1-R15, M1-F04, M1-R25, M1-R27 |
| M105 | M1 | M1 | USER | `GET /api/v1/m1/reservations/my` | 本人当前和历史预约 | P0 | M1-F05, M1-R03, M1-R16, M1-R25 |
| M106 | M1 | M1 | USER | `GET /api/v1/m1/reservations/{reservationId}` | 查询本人或授权只读预约详情 | P0 | M1-F05, M1-R03, M1-R16 |
| M107 | M1 | M1 | USER | `POST /api/v1/m1/reservations/{reservationId}/cancel` | 开始前超过15分钟取消 | P0 | M1-R11 |
| M108 | M1 | M1 | USER | `POST /api/v1/m1/reservations/{reservationId}/check-in` | 输入当日教室码签到 | P0 | M1-R12, Q02, M1-R30 |
| M109 | M1 | M1 | USER | `POST /api/v1/m1/reservations/{reservationId}/finish` | 签到后提前结束 | P0 | M1-R13 |
| M110 | M1 | M1 | USER | `GET /api/v1/m1/eligibility` | 查询当月资格及清理进度 | P0 | M1-F06, M1-R15, M1-R14 |
| M111 | M1 | M1 | USER | `GET /api/v1/m1/violations/my` | 本人违约及更正依据 | P0 | M1-F06, M1-R14, M1-R15, M1-R22 |
| M112 | M1 | M1 | USER | `GET /api/v1/m1/operations/{requestId}` | 查询本人操作进度 | P0 | M1-R10, M1-R23, Q15, M1-R24, M1-R29 |
| M113 | M1 | M1 | USER | `GET /api/v1/m1/reports/reservations` | 管理员查询教室和座位预约记录 | P0 | M1-R26, M1-06 |
| M114 | M1 | M1 | SERVICE | `POST /service/v1/m1/restriction-events` | 受理D停用/解除协调事件 | P0 | M1-R18, M1-R19, M1-R20, M1-R21, M1-R22, M3-R19, M1-R28, M1-R30 |
| M115 | M1 | M1 | SERVICE | `GET /service/v1/m1/restriction-events/{eventId}/receipt` | 查询事件处理完成回执 | P0 | M1-R23, M1-R22 |
| M116 | M1 | M1 | USER | `GET /api/v1/m1/admin/violations` | 管理员查询学生违约 | P1 | M1-R15, M1-F06, U07 |
| M117 | M1 | M1 | USER | `POST /api/v1/m1/admin/violations/{violationId}/correction` | 管理员撤销误判违约 | P1 | M1-R15, M1-R22, U07 |
| M201 | M2 | M2 | USER | `GET /api/v1/m2/rooms` | 查询整室申请教室 | P0 | M2-F01, M2-R01 |
| M202 | M2 | M2 | USER | `GET /api/v1/m2/availability` | 查询整室可用性快照 | P0 | M2-F02, M2-R07, M2-R17, M3-F06 |
| M203 | M2 | M2 | USER | `POST /api/v1/m2/applications` | 提交待一级审批申请 | P0 | M2-F03, M2-R05, M2-R06, M2-R07, M2-R08, M2-R23 |
| M204 | M2 | M2 | USER | `GET /api/v1/m2/applications/my` | 查询本人申请历史 | P0 | M2-F04, M2-R04, M2-R13 |
| M205 | M2 | M2 | USER | `GET /api/v1/m2/applications/{applicationId}` | 查看申请及审批历史 | P0 | M2-F04, M2-R04, M2-R13, M2-R22 |
| M206 | M2 | M2 | USER | `POST /api/v1/m2/applications/{applicationId}/withdraw` | 合法阶段撤销申请 | P0 | M2-F06, M2-R12, M2-R14 |
| M207 | M2 | M2 | USER | `GET /api/v1/m2/approvals/tasks` | 查询本级待办和本人已处理 | P0 | M2-F05, M2-R02 |
| M208 | M2 | M2 | USER | `POST /api/v1/m2/applications/{applicationId}/decisions` | 本级通过或驳回 | P0 | M2-R03, M2-R09, M2-R10, M2-R11, M2-R20, M1-R17, M2-R23 |
| M209 | M2 | M2 | USER | `GET /api/v1/m2/operations/{requestId}` | 查询本人或有权审批的操作 | P0 | M2-R19, M2-R21 |
| M210 | M2 | M2 | SERVICE | `POST /service/v1/m2/restriction-events` | 受理D停用/解除协调事件 | P0 | M2-R18, M2-R19, M2-R18, M2-R19, M2-R23, M3-R19 |
| M211 | M2 | M2 | SERVICE | `GET /service/v1/m2/restriction-events/{eventId}/receipt` | 查询事件处理完成回执 | P0 | M2-R19, M2-R18 |
| M301 | M3 | M3 | USER | `GET /api/v1/m3/rooms` | 查询可报修教室（包含不可预约教室） | P0 | M3-F01, M3-R01 |
| M302 | M3 | M3 | USER | `POST /api/v1/m3/work-orders` | 提交报修 | P0 | M3-F01, M3-R04, M3-R05, M3-R01 |
| M303 | M3 | M3 | USER | `GET /api/v1/m3/work-orders/my` | 本人报修列表 | P0 | M3-F02, M3-R03 |
| M304 | M3 | M3 | USER | `GET /api/v1/m3/work-orders/{workOrderId}` | 查询授权工单详情 | P0 | M3-F02, M3-F04, M3-F05, M3-R03 |
| M305 | M3 | M3 | USER | `GET /api/v1/m3/tasks` | 调度/维修/验收工作台 | P0 | M3-F03, M3-F04, M3-F05, M3-R02, M3-R14, M3-R15, M3-R24 |
| M306 | M3 | M3 | USER | `POST /api/v1/m3/work-orders/{workOrderId}/assessment` | 评估有效性及紧急度 | P0 | M3-R06 |
| M307 | M3 | M3 | USER | `POST /api/v1/m3/work-orders/{workOrderId}/reject` | 驳回无效报修 | P0 | M3-R11 |
| M308 | M3 | M3 | USER | `POST /api/v1/m3/work-orders/{workOrderId}/cancel` | 本人合法取消报修 | P0 | M3-R11 |
| M309 | M3 | M3 | USER | `POST /api/v1/m3/work-orders/{workOrderId}/assignments` | 派单或改派 | P0 | M3-R07 |
| M310 | M3 | M3 | USER | `POST /api/v1/m3/work-orders/{workOrderId}/start` | 开始当前普通/紧急维修 | P0 | M3-R08 |
| M311 | M3 | M3 | USER | `POST /api/v1/m3/work-orders/{workOrderId}/progress` | 追加本人维修进度 | P0 | M3-R08 |
| M312 | M3 | M3 | USER | `POST /api/v1/m3/work-orders/{workOrderId}/finish` | 提交本轮完工 | P0 | M3-R09 |
| M313 | M3 | M3 | USER | `POST /api/v1/m3/work-orders/{workOrderId}/acceptance` | 独立技术验收或退回返修 | P0 | M3-R03, M3-R10 |
| M314 | M3 | M3 | USER | `POST /api/v1/m3/work-orders/{workOrderId}/resource-impact` | 授权确认提示/计划/紧急影响 | P0 | M3-R16, M3-R17, M3-R18, M3-R13 |
| M315 | M3 | M3 | USER | `POST /api/v1/m3/work-orders/{workOrderId}/recovery` | 确认安全恢复并请求同源解除 | P0 | M3-R20 |
| M316 | M3 | M3 | USER | `POST /api/v1/m3/work-orders/{workOrderId}/evaluation` | 本人完成后一次评价 | P0 | M3-R12 |
| M317 | M3 | M3 | USER | `POST /api/v1/m3/work-orders/{workOrderId}/planned-restrictions/{restrictionId}/withdraw` | 撤回未生效且未开工计划 | P0 | M3-R17, M3-R22 |
| M318 | M3 | M3 | USER | `GET /api/v1/m3/operations/{requestId}` | 查询本模块操作进度 | P0 | M3-R23, M3-R24, M3-R22 |
| M319 | M3 | M3 | USER | `POST /api/v1/m3/work-orders/{workOrderId}/stop-corrections` | 申请派单前停用更正 | P0 | M3-R03, M3-R11, M3-R20 |
| M320 | M3 | M3 | USER | `POST /api/v1/m3/work-orders/{workOrderId}/stop-corrections/review` | 独立核实停用更正 | P0 | M3-R03, M3-R11, M3-R20 |
| M321 | M3 | M3 | USER | `POST /api/v1/m3/work-orders/{workOrderId}/planned-restrictions/{restrictionId}/reschedule` | 申请计划施工改期 | P1 | M3-R17, M3-R22 |

## 编号和阶段历史

D22～D27保留原登记/注销等编号历史，最终交付前补契约，不重用成无关操作；本期教室启停及配置使用D40～D43。D36～D38通知中心退出本期且不列最终必交。M116/M117人工核实更正为P1，普通故障自动免责后续；M114维修可信历史自动纠错为P0。M113现为必须实现的管理员记录查询，不是人数统计。历史再约复用M105/M106及M104，必须重新选时段和校验。
