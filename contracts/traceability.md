# 需求—接口—验收追踪

2026-12-04；M3 已有实现及独立测试记录，真实跨模块联调待完成。编号有映射不等于测试已执行。首版与延期分开，原编号不删除。

## 1. 业务需求逐项覆盖

| 需求 | 含义 | 接口operationId | 验收依据 |
| --- | --- | --- | --- |
| D-01 | 见对应模块规格 | D01, D02, D28, D32, D33, D34, D39, D44, D45, D46, D47, D48, D49, D52, D53, D54, D55, D57, D58 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| D-02 | 见对应模块规格 | D03, D04, D05, D42, D43, D56 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| D-03 | [D18/D19 邮件](../docs/tasks/D-MAIL-AUDIT.md)、[D20/D21 审计](../docs/tasks/D20-D21-audit.md) | D18, D19, D20, D21, D39 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| D-R03 | 见对应模块规格 | D10, D11, D12, D42, D56 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块规格 |
| D-R07 | 见对应模块规格 | D40, D41 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| M1-06 | 见对应模块规格 | M113 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| M1-F01 | 选择自习教室 | D03, D04, M101 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| M1-F02 | 选择座位 | D05, M102 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| M1-F03 | 可视化时间轴 | D06, M103 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| M1-F04 | 选择时间段 | M103, M104 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| M1-F05 | 我的预约 | M105, M106 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| M1-F06 | 违约查询 | M110, M111, M116 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| M1-R01 | 用户登录 | M101 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| M1-R02 | 无人工审批 | M104 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| M1-R03 | 个人预约隐私 | M105, M106 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| M1-R04 | 开放时间 | M104 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| M1-R05 | 预约开放窗口 | M104 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| M1-R06 | 单次预约时长 | M104 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| M1-R07 | 时间粒度 | M104 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| M1-R08 | 无每日累计额度，保留用户重叠限制 | D07, M104 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| M1-R09 | 预约冲突 | D07, M104 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| M1-R10 | 自动创建预约与未知结果恢复 | D07, D08, M104, M112 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| M1-R11 | 开始前取消 | D09, M107 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| M1-R12 | 动态教室码签到与时间窗口 | D17, D35, M108 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| M1-R13 | 签到后提前结束 | D09, M109 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| M1-R14 | 未签到违约 | D09, D18, M104, M110, M111 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| M1-R15 | 月度违约限制及清理已有预约 | D09, M104, M110, M111, M116, M117 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| M1-R16 | 自动完成 | D08, M105, M106 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| M1-R17 | M2 整室占用 | D07, M103, M208 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| M1-R18 | M3 普通维修 | D15, M103, M114 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| M1-R19 | M3 整室停用 | D10, M114 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| M1-R20 | 紧急维修冲突处理 | D09, D18, M114 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| M1-R21 | 停用恢复与多来源限制 | D06, D12, M114 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| M1-R22 | 延迟、重复与乱序通知 | D31, M111, M114, M115, M117 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| M1-R23 | 操作与错误处理 | M112, M115 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| M1-R24 | 后台任务与提醒 | D18, D19, M112 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| M1-R25 | 见对应模块规格 | M104, M105 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| M1-R26 | 见对应模块规格 | M113 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| M1-R27 | 见对应模块规格 | D40, D41, M104 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| M1-R28 | 见对应模块规格 | D42, D43, D56, M114 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| M1-R29 | 见对应模块规格 | D18, D19, M112 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块规格 |
| M1-R30 | 见对应模块规格 | D31, M108, M114 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块规格 |
| M2-F01 | 选择教室 | D03, M201 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| M2-F02 | 查询时段可用性 | D06, M202 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| M2-F03 | 提交申请 | M203 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| M2-F04 | 我的申请 | M204, M205 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| M2-F05 | 审批工作台 | M205, M207, D49 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| M2-F06 | 申请撤销 | M206 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| M2-R01 | 登录与可信身份 | M201 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| M2-R02 | 角色门槛 | M207 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| M2-R03 | 审批隔离 | M208 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| M2-R04 | 数据可见性 | M204, M205 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| M2-R05 | 时间标准与区间 | M203 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| M2-R06 | 申请日期窗口（2026-12-01补充确认） | M203 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| M2-R07 | 申请前资格校验 | D04, M202, M203 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| M2-R08 | 幂等提交 | M203 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| M2-R09 | 一级审批 | M208 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| M2-R10 | 二级审批与最终占用 | M208 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| M2-R11 | 两级审批超时自动撤销（Q05 答复） | M208 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| M2-R12 | 申请人主动撤销 | M206 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| M2-R13 | 正常结束 | D08, M204, M205 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| M2-R14 | 拒绝、撤销与来源隔离 | D09, M206 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| M2-R15 | 向 D 请求整室占用，M1 查询展示 | D07 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| M2-R16 | 与 M1 既有预约冲突 | D07 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| M2-R17 | M3 计划施工与普通维修 | D10, D15, M202 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| M2-R18 | M3 紧急停用、系统取消与恢复 | D09, D31, M210, M211 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| M2-R19 | 可追溯与错误处理 | D08, M209, M210, M211 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| M2-R20 | 原子状态流转 | M208 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| M2-R21 | 后台作业 | D13, D14, M209 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| M2-R22 | 错误与隐私 | D20, M205 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| M2-R23 | 工程交付要求 | M203, M208, M210 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| M3-F01 | 故障上报 | D03, M301, M302 | [M3需求](../docs/requirements/M3-requirements.md)；共同规范及两份工作流 |
| M3-F02 | [我的报修与预计完工](../docs/tasks/M3-ACCEPTANCE.md) | M303, M304, M309, M311, M312 | [M3需求](../docs/requirements/M3-requirements.md)；共同规范及两份工作流 |
| M3-F03 | 调度工作台 | D01, M304–M307, M309 | [M3需求](../docs/requirements/M3-requirements.md)；共同规范及两份工作流 |
| M3-F04 | 维修工作台 | D01, M304, M305, M310–M312 | [M3需求](../docs/requirements/M3-requirements.md)；共同规范及两份工作流 |
| M3-F05 | 验收与评价 | D01, M303–M305, M313, M315, M316, M318 | [M3需求](../docs/requirements/M3-requirements.md)；共同规范及两份工作流 |
| M3-F06 | 预约页面维修提示 | D06, D15, D16, M103, M202 | [M3需求](../docs/requirements/M3-requirements.md)；共同规范及两份工作流 |
| M3-R01 | 登录与可信身份 | M301, M302 | [M3需求](../docs/requirements/M3-requirements.md)；共同规范及两份工作流 |
| M3-R02 | 角色与管理范围 | D02, M305 | [M3需求](../docs/requirements/M3-requirements.md)；共同规范及两份工作流 |
| M3-R03 | 验收隔离与隐私 | M303, M304, M313 | [M3需求](../docs/requirements/M3-requirements.md)；共同规范及两份工作流 |
| M3-R04 | 报修内容校验 | D04, D05, M302 | [M3需求](../docs/requirements/M3-requirements.md)；共同规范及两份工作流 |
| M3-R05 | 幂等提交与操作 | M302 | [M3需求](../docs/requirements/M3-requirements.md)；共同规范及两份工作流 |
| M3-R06 | 故障评估 | M306 | [M3需求](../docs/requirements/M3-requirements.md)；共同规范及两份工作流 |
| M3-R07 | 派单与改派 | D29, M309, D18 | [维修通知验证](../docs/tasks/D-MAIL-AUDIT.md)；[M3需求](../docs/requirements/M3-requirements.md)；共同规范及两份工作流 |
| M3-R08 | 开始维修与进度 | M310, M311, D18 | [维修通知验证](../docs/tasks/D-MAIL-AUDIT.md)；[M3需求](../docs/requirements/M3-requirements.md)；共同规范及两份工作流 |
| M3-R09 | 提交完工 | M312, D18 | [维修通知验证](../docs/tasks/D-MAIL-AUDIT.md)；[M3需求](../docs/requirements/M3-requirements.md)；共同规范及两份工作流 |
| M3-R10 | 验收通过与退回 | M313, D18 | [维修通知验证](../docs/tasks/D-MAIL-AUDIT.md)；[M3需求](../docs/requirements/M3-requirements.md)；共同规范及两份工作流 |
| M3-R11 | 报修人取消与管理驳回、详情查看终止原因 | M304, M307, M308, M319, M320, D18 | [维修通知验证](../docs/tasks/D-MAIL-AUDIT.md)；[M3需求](../docs/requirements/M3-requirements.md)；共同规范及两份工作流 |
| M3-R12 | 完成后评价 | M316 | [M3需求](../docs/requirements/M3-requirements.md)；共同规范及两份工作流 |
| M3-R13 | 时间口径 | D10, D12, M314 | [M3需求](../docs/requirements/M3-requirements.md)；共同规范及两份工作流 |
| M3-R14 | 处理时限（确认文件 Q07） | M305 | [M3需求](../docs/requirements/M3-requirements.md)；共同规范及两份工作流 |
| M3-R15 | 超时升级 | D20, M305 | [M3需求](../docs/requirements/M3-requirements.md)；共同规范及两份工作流 |
| M3-R16 | 普通维修提示 | D15, D16, M314 | [M3需求](../docs/requirements/M3-requirements.md)；共同规范及两份工作流 |
| M3-R17 | 计划施工 | D10, M314, M317；P1 草案 D50/D51、M310/M321 | [M3需求](../docs/requirements/M3-requirements.md)；共同规范及两份工作流 |
| M3-R18 | 紧急整室停用 | D10, M314 | [M3需求](../docs/requirements/M3-requirements.md)；共同规范及两份工作流 |
| M3-R19 | M1 与 M2 的受影响预约 | D30, M114, M210 | [M3需求](../docs/requirements/M3-requirements.md)；共同规范及两份工作流 |
| M3-R20 | 验收后的恢复与关闭 | D11, D12, D16, M315, M319, M320 | [M3需求](../docs/requirements/M3-requirements.md)；共同规范及两份工作流 |
| M3-R21 | 多来源与重复乱序 | D11, D12, D14, D31 | [M3需求](../docs/requirements/M3-requirements.md)；共同规范及两份工作流 |
| M3-R22 | 部分失败与可恢复性 | D13, D14, D30, M317, M318；P1 草案 M321 | [M3需求](../docs/requirements/M3-requirements.md)；共同规范及两份工作流 |
| M3-R23 | 操作与错误处理 | D13, M318 | [M3需求](../docs/requirements/M3-requirements.md)；共同规范及两份工作流 |
| M3-R24 | [后台任务与审计](../docs/tasks/D20-D21-audit.md) | D20, M305, M318 | [M3需求](../docs/requirements/M3-requirements.md)；共同规范及两份工作流 |
| Q01 | 见对应模块规格 | D01, D06, D07, D10 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| Q02 | 见对应模块规格 | D17, D18, D35, M108 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| Q03 | 见对应模块规格 | D10 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| Q05 | 见对应模块规格 | D02 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| Q07 | 见对应模块规格 | D02 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| Q08 | 见对应模块规格 | D10 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| Q10 | 见对应模块规格 | D13, D30 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| Q11 | 见对应模块规格 | D09, D11, D12, D13, D14 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| Q12 | 见对应模块规格 | D06 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| Q14 | 见对应模块规格 | D18, D19, D21 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| Q15 | 见对应模块规格 | D07, D08, D13, D14, M104, M112 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| S03 | 见对应模块规格 | D01, D02, D28, D29 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| S04 | 见对应模块规格 | M103 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| U01 | 见对应模块规格 | D32, D33, D34 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| U02 | 见对应模块规格 | D35 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| U03 | 见对应模块规格 | D39 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| U07 | 见对应模块规格 | M116, M117 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块原R/F/T场景 |
| D-R01 | 见对应模块规格 | D06 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块规格 |
| D-R02 | 见对应模块规格 | D07, D08, D09 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块规格 |
| D-R04 | 见对应模块规格 | D08, D09, D13, D14 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块规格 |
| D-R05 | 见对应模块规格 | D15, D16, D30, D31 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块规格 |
| D-R06 | 见对应模块规格 | D17, D35 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块规格 |
| D-R08 | 见对应模块规格 | D32, D39 | [本次验收](../docs/acceptance/acceptance-2026-12-04.md)及对应模块规格 |

## 编号和阶段历史

D22～D27保留原登记/注销等编号历史，最终交付前补契约，不重用成无关操作；本期教室启停及配置使用D40～D43。D36～D38通知中心退出本期且不列最终必交。M116/M117人工核实更正为P1，普通故障自动免责后续；M114维修可信历史自动纠错为P0。M113现为必须实现的管理员记录查询，不是人数统计。历史再约复用M105/M106及M104，必须重新选时段和校验。







D-R09：登记/注销教室座位及独立座位管理由M1主要实现，课程最终交付前补齐；契约编号D22～D27保留历史，验收A16后续细化。无当前API不代表需求消失。

## 2. D、问题与跨模块覆盖

| 来源 | 契约覆盖 | 保留事项 |
| --- | --- | --- |
| D-01/S03 | D01/D02/D28/D29、全体security/x-permission | U01/U08角色映射、身份接入，未定义登录/发证实现 |
| D-02/Q12 | D03–D06、M1/M2/M3查询代理 | U06/U08固定主数据；D22–D27退出本期，课程范围差异待确认 |
| D-03/Q14 | D18–D21 | U03/U07渠道、隐私、申诉留存；不开放导出/任意更正 |
| Q01/Q13 | D07–D14、M114/M115/M210/M211、两份工作流 | 统一D资源；认证/回调/版本等U01/U04/U05待冻结 |
| Q02/Q04/S01 | M104/M107–M111、D17–D19、共同时间规则 | 取消日额度，单次上限默认4小时且管理员可调；开始后15分钟截止签到 |
| Q03/Q06/Q07/S02-M3 | M302–M318、D10/D12/D15/D16、停用协议 | 独立验收/分段连续时限/计划P0边界；正式共同评审证据待补 |
| Q05/S02-M2 | M203/M206–M208、D07/D09 | 校园日期后第3～7天、半小时、两级隔离审批及使用日前一天22:00前终审/D确认；具体授权映射待U01 |
| Q08/Q09 | M114/M210、D10/D30/D31、停用处理矩阵 | 真实生效时间及在途取消，不追溯发现时间；历史更正权限待定 |
| Q10/Q11/Q15 | D08–D14、M112/M209/M318、资源恢复协议 | 原ID、查询404非终局、关闭屏障提案U04，明确失败不无限处理中 |
| S04 | M103/M105/M113/M207/M305 | 页面/工作台字段；M1运营查询及座位预约状态必做，不要求额外人数统计；实际时间不取整 |
| X01 | D01–D06及各模块浏览 | 身份/资源公开查询 |
| X02/X03 | M104/M208→D07 | 个人/整室原子冲突域，业务及资源均确认 |
| X04 | M107/M109/M206→D09 | 合法取消、真实截短、到期不延长 |
| X05 | M314/M317→D10/D14/D15/D16 | 普通提示、计划冲突和安全撤回 |
| X06/X07 | M314/M315→D10/D12，D→M114/M210 | 停用先阻断、独立验收后同源恢复 |
| X08 | D13/D14/D31、M112/M209/M318 | 原来源核实、重复乱序/重启 |

## 3. 风险与现有验收场景

真实跨模块网络验收仍待完成；M3 已有独立测试及替身验证，详见后文。

| 风险/用例 | 重点契约 | 验收预期 |
| --- | --- | --- |
| C01/C02；M1 §9.2；M2-T20/T21 | M104/M208、D07 | 同座位/同用户/整室竞争至多一成功；累计超4小时合法，不恢复日额度 |
| C03；M2-T22；M3-T40 | D13/D14与各模块操作查询 | 成功丢响应/本地失败/重启，优先恢复或同源清理；查不到不安全终结 |
| C04/C05；M2-T28/T29；M3-T30–T35 | D10/D31、M114/M210 | 先阻断，核对在途，真实时间更正，迟到成功不复活 |
| C06；M1 §9.2 | M108、D17 | 09:14:59可、09:15:00起拒；错误编码/权限/并发失败，无重复违约 |
| C07；M1 §9.2；M2-T24/T25/T26 | M107/M109/M206、D09 | 取消截止不同；11:10截短不取整、未知不假成功，到期不延长 |
| C08；M3-T37–T42 | D11–D14/D31，停用协议 | 多来源并存，解除先到/旧创建晚到/旧解除盖新限制均被正确处理 |
| C09；M2-T12–T18；M3-T09–T17 | M208/M309/M313 | 越级、自审、同人两级、改派旧写、验收竞争均拒绝或唯一结果 |
| C10；M2-T02/T03；M3-T44 | D02/D04/D06，U06/U08范围裁剪待审 | 写前重验授权/主数据，失败不默认许可；未决存量政策先确认 |
| C11；M3-T27–T29/T48 | M314/M317、D10/D12/D14 | 计划冲突拒绝，P0不能实际开工/改期，预计结束不自动安全开放 |
| M2-T01–T11 | M201–M208、D01–D07 | 权限、窗口、输入、预检、幂等与待审不占用 |
| M2-T19–T26 | M208/M206/M209、D07–D14 | 终审/D确认须早于使用日前一天22:00；截止未知安全清理后过期，旧批准查询不复活新申请；保留冲突、撤销及完成 |
| M2-T27–T31 | M210/M211、D10–D12/D31 | 维修、恢复与隐私；公共时间轴不能用申请详情 |
| M2-T32/T33 | 未来迁移/故障注入 | 本次不创建数据库；迁移与变异测试仍待真实实现后执行 |
| M3-T01–T08 | M301–M304/D02 | 报修授权、字段、幂等、禁用教室可报修及重复记录 |
| M3-T09–T22 | M306–M316 | 派改派/维修/验收轮次/普通提示撤除/取消/评价 |
| M3-T23–T25/T53 | M305/M318后台观察点 | 连续时限、恰好截止、重启补查和阶段超时去重 |
| M3-T26–T42/T48 | D10–D16/D30/D31、M314/M315/M317 | 普通/计划/紧急、多来源、时序与恢复 |
| M3-T32/T41 | M314、D30/D31、M114/M210 | [四服务测试](../tests/test_m3_coordination.py)轮流模拟 M1、M2 回调 503，核实持续阻断、分别确认和同事件补偿 |
| M3-T33 | M314、D07/D08/D30、M114/M210 | [四服务测试](../tests/test_m3_inflight_reservations.py)验证 M1/M2 确认中收到停用，迟到成功回执不复活预约 |
| M3-T37 | M313/M315/M318、D12/D13 | [真实进程重启测试](../tests/test_m3_restart_recovery.py)验证丢失解除回执后从原请求确认并自动结案 |
| M3-T42 | M314/M315/M318、D10/D12/D13 | [真实服务测试](../tests/test_m3_late_release.py)确认迟到解除只更新原来源，新限制确认后进入第二轮维修 |
| M3-T43 | M304/M305、WorkOrder分级字段、D06公共投影 | 普通提示不泄露身份/全文；维修人不能越权读评价 |
| M3-T44 | D02/D04/D11/D13、M318 | 依赖失败或未知清楚区分，不伪造权限、停用或恢复成功 |
| M3-T45/T46 | 未来迁移与定向故障注入 | 本次没有Schema或业务实现，留待空库/升级/重复迁移与关键规则变异验证 |
| M3-T47 | M301–M318、D资源接口与M1/M2协调 | [真实服务的跨角色及跨模块浏览器回归](../docs/tasks/DELIVERY.md#m3-t47-整室停用的跨模块浏览器验收)覆盖单次紧急停用、取消与恢复。 |
| M3-T49 | M319/M320/M315/M307/M308、D12/D14 | 错误停用先独立核实、安全清理，再取消/驳回，停用历史不删除 |
| M3-T50 | M318、D13及QUEUED操作 | 未发送请求重启后同源恢复，不谎称已发送；未确认不准开工/完成 |
| M3-T51 | M318、D10/D12及错误字典 | 明确拒绝进入失败/调度处置，保留最后确认资源状态，不伪装未知 |
| M3-T52 | M314、D10/D31、U04/U05 | 分别保存发现/确认/生效/D建立时刻；首轮无历史追溯写入端点，不以单表回填宣称下游已更正 |

## 4. 人工评审与交付记录

- 版本/提交：0.3.0-draft；M3 实现与运行证据见后文；真实跨模块联调待完成。
- D提供方评审人____；M1调用方/提供方____；M2____；M3____；前端调用方____；日期____。
- 已接受operationId____；尚有分歧的U编号与影响行为____。
- Schema/错误/身份/来源/时间/恢复的修改____；兼容及调用方迁移安排____。
- 后续实现中每项需求补充代码/PR/契约测试/真实集成证据；AI草案不替代人工验收。


2026-12-01新增边界证据为静态示例：[日期窗口](examples/11-m2-calendar-window.json)、[终审/D确认截止](examples/12-m2-confirmation-cutoff.json)。对应M2-T05/T16/T22及C02/C03/C09；示例通过不表示真实网络或业务已实现。新决定见 [ADR-0004](../docs/adr/0004-m2-calendar-booking-window.md)。

## 5. 回答增量追踪（0.3.0-draft）

下表U编号是回答来源，不伪装成课程原需求ID；既有R/F/T/C编号保持。范围冲突见审查记录；真实跨模块验收待完成；M3 已有实现与测试记录见后文。

| 回答/需求来源 | 操作/协议 | 验收场景与状态 |
| --- | --- | --- |
| U01；D-01；M1-R01 | D01/D02/D28/D32–D34；所有UserSession入口 | 学生注册不可提权；会话过期/退出/CSRF拒绝；服务不可凭普通Cookie写D；待执行 |
| U02；Q02；M1-R12 | D17/D35/M108 | 六位前导零、午夜轮换、管理员屏幕、本人重复签到；A17，待执行 |
| U03；D-03；M1-R24 | D18/D19/D36–D39及业务通知 | 邮件单渠道/定时/发送前重新检查预约状态；不设通知中心或已读管理；A18，待执行 |
| U04；Q15；C01–C03/C08 | D07–D14及实现方案 | A01–A13逐项失败注入；待数据库选型和真实网络验证 |
| U05；C04–C06 | D30/D31、M114/M115/M210/M211 | A14持久恢复；统一网络调用；跨模块公共决策仍需共同确认 |
| U06/U08；D-02；C10 | D03–D06/D10、M314 | 固定九室450席/180插座，整室五间；D22–D27保留历史编号退出本期，课程差异待确认 |
| U08；M1-R09；M3-R18 | scope/seatId及范围事件 | A15单席维修不阻断整室，整室停用阻断所有座位；待M3/D共同评审 |
| U07；M1-R15/R22/F06 | M106/M116/M117、D18 | A16更正只重算资格不复活；课程期间保留；无在线申诉接口 |
| U09；ENG-01/ENG-10 | 全部HTTP契约 | 统一网络调用；共同评审记录待补 |

设计字段与示例的结构通过记录仅见validation.md，不等于上述场景业务通过。

### M3 报修入口实现

M301～M304 对应 M3-F01/F02、R01～R05 的报修与查询部分。见 [实现与对接条件](../backend/modules/m3/README.md) 和 [接口测试](../backend/modules/m3/tests/test_intake.py)。真实 D 选房和提交见[四服务联调记录](../docs/tasks/DELIVERY.md)，人工验收待完成。

### M3 调度、评估与派单

M305～M309 对应 M3-F03/F04/F05 的工作台及 M3-R05/R06/R07/R11 的工单动作。[接口测试](../backend/modules/m3/tests/test_dispatch.py) 覆盖 T09/T10、T19/T20、维修中改派交接、工作台权限与超时筛选、旧库升级和回执写入故障回滚。调度单项测试可预置资源影响；M314 的公开接口流程另见下节。原阶段未验证 D02/D29。RBAC-03 [真实 HTTP 测试](../tests/test_rbac_actions.py)已覆盖拒绝给只读账号派单、授权后派单和安全恢复。

### M3 资源影响与操作查询

M314、M318 对应 M3-R05/R06/R13/R16～R18/R21～R23 的确认、来源、错误和恢复部分。[接口测试](../backend/modules/m3/tests/test_impact.py) 覆盖两种评估顺序、派单、普通提示不阻断预约、计划冲突、紧急单席限制、未知结果、同键重试与跨操作者可见性。测试使用 D 的 HTTP 替身。安全恢复、计划撤回、实际预约变更和真实 D 联调须另外验收。

### M310～M313、M316 维修与验收

M3-R03/R08/R09/R10/R12/R20 的[公开接口测试](../backend/modules/m3/tests/test_repair.py)覆盖 T11～T18 的维修与交接、独立验收、验收竞争、退回返修和普通提示撤除，以及评价权限、同键重试和重复评分。通过 HTTP 的 D 测试替身验证 T37、T38 的其他工单限制保留及 T42 的新隐患优先。[四服务联调记录](../docs/tasks/DELIVERY.md)补充 T38 双工单、管理员停用、分人恢复、旧请求重放与原预约不复活的真实 HTTP 验证。

### M315、M317 分人安全恢复与计划撤回

[接口测试](../backend/modules/m3/tests/test_withdraw_recovery.py)覆盖 M3-R17/R20/R22 中的分人授权、恢复前置条件、按来源撤回、D14 确认及中断恢复，对应 T28/T36/T40 的 M3 行为。[T40 真实 D 联调](../docs/tasks/DELIVERY.md#m3-t40-创建结果未知时撤回计划)覆盖 D14 封存迟到创建、清理已建限制和丢回执后重试。[计划生效边界测试](../tests/test_m3_plan_cutoff.py)验证 D12/D14 拒绝迟到撤回，丢回执时通过 D13 核实失败。[T49 更正回归](../backend/modules/m3/tests/test_correction.py)和[四服务联调](../tests/test_course_delivery.py)覆盖 M319/M320 独立核实、M315 安全清理和另行终结。

### M3-R15/R24 后台超时升级

[超时扫描测试](../backend/modules/m3/tests/test_overdue.py)覆盖 T23～T25 中的截止边界、后台并发重复执行、离线重启补扫和异步恢复结束前补记。[调度接口测试](../backend/modules/m3/tests/test_dispatch.py)核对维修中改派保留旧负责人及截止，以及 M305 的超时筛选和授权范围。

T46 故障注入在临时副本中把“恰好到期即升级”改为“超过截止才升级”。整秒及带微秒的两项边界测试均在截止时缺少升级记录而失败，原实现通过相同用例。

### M3-F01/F02 报修人页面

[前端运行说明](../frontend/README.md)与[客户端测试](../frontend/tests/reporter.test.ts)覆盖 M301～M304、M308，以及 D05 座位查询。浏览器已验证报修提交响应丢失后的原键重试、本人记录筛选、取消和刷新持久化。该次验证使用真实 M3、临时 SQLite 及 D/会话替身。完整流程见[真实服务的跨角色及跨模块浏览器回归](../docs/tasks/DELIVERY.md#m3-t47-整室停用的跨模块浏览器验收)。

### M3-F03 调度工作台

[调度工作台](../frontend/src/m3/DispatchBoard.vue)与[操作表单](../frontend/src/m3/DispatchActions.vue)接入 D01、M304～M307、M309。[调度前端测试](../frontend/tests/dispatch.test.ts)检查授权视图查询、阶段分页和同步失败。浏览器验证有效与无效评估、派单与改派、维修中交接、驳回、当前超时及同步失败队列和无调度权限的账号。D29 候选资格与 D01 登录权限此次使用测试替身。真实 D 的派单闭环见[真实服务的跨角色及跨模块浏览器回归](../docs/tasks/DELIVERY.md#m3-t47-整室停用的跨模块浏览器验收)。

### M3-F04 维修工作台

[维修人列表](../frontend/src/m3/OrdersList.vue)使用 M305 的 WORK 视图。[维修操作表单](../frontend/src/m3/WorkActions.vue)与[回归测试](../frontend/tests/work.test.ts)对应 M3-R08/R09。浏览器验证开工、追加进度、完工转待验收、两个维修账号的任务隔离，以及报修人列表与详情。验证使用真实 M3 和 D/会话替身；真实 D 会话与跨角色流程见[真实服务的跨角色及跨模块浏览器回归](../docs/tasks/DELIVERY.md#m3-t47-整室停用的跨模块浏览器验收)。

### M3-F05 验收与评价

[验收与安全恢复](../frontend/src/m3/ReviewActions.vue)与[报修人评价](../frontend/src/m3/EvaluationForm.vue)对应 M3-R03、R10、R12、R20。[客户端测试](../frontend/tests/review.test.ts)覆盖轮次、退回原因、评分、异步状态及本人归属。浏览器连接真实 M3，验证普通通过、退回返修、分人安全确认、异步解除后结单及本人评价；D 与登录会话使用测试替身。后续通过[真实服务的跨角色及跨模块浏览器回归](../docs/tasks/DELIVERY.md#m3-t47-整室停用的跨模块浏览器验收)复验了分人操作与预约联动。

### M3-F06 预约资源维修提示

[只读查询页](../frontend/src/booking/BookingAvailability.vue)按座位或整室调用 M103/M202。[时段展示](../frontend/src/booking/ResourcePeriods.vue)使用共同的 D06 Availability，保留实际区间、各来源和单席范围。[回归测试](../frontend/tests/availability.test.ts)包含示例 08 剩余来源仍停用、红黄蓝重叠、普通提示、单席范围及查询失败。浏览器已用接口替身验证两条查询路径。M1/M2 正式预约页接入、D 公开快照及多来源解除后的真实联动仍待验证。

### M314 资源影响确认及 M3-T47 的 M3 流程

[资源影响表单](../frontend/src/m3/ImpactActions.vue)与[客户端测试](../frontend/tests/impact.test.ts)覆盖 M3-R06/R16～R18 的资源授权、公开原因、时间和范围。浏览器在同一张工单上完成报修至评价，独立测试计划停用、单席紧急停用和 M318 异步核实。验证使用真实 M3、隔离 SQLite 与 D/会话替身。后续[真实服务的跨角色及跨模块浏览器回归](../docs/tasks/DELIVERY.md#m3-t47-整室停用的跨模块浏览器验收)确认 M1/M2 的原记录在停用后取消，资源恢复后仍保留取消状态。

### M317 计划撤回页面

[撤回表单](../frontend/src/m3/WithdrawPlan.vue)从受权资源详情选择单一来源，按 M317 提交原因和工单版本，异步受理后通过 M318 查询。[前端回归](../frontend/tests/withdraw.test.ts)覆盖限制编号与来源编号的选择、混合来源、阶段校验和在途回执识别。[接口用例](../backend/modules/m3/tests/test_withdraw_recovery.py)涵盖已生效计划、来源隔离及原创建结果未知时的封存。D 组仍需核对 D12/D14 的真实边界行为和来源编号寻址约定。

### M3-T50 停用创建待发送时重启

[后端回归 `test_queued_stop_survives_restart_before_first_delivery`](../backend/modules/m3/tests/test_repair.py) 在 M314 落库后、领取发送任务前制造 SQLite 写锁竞争。M314 和 M318 均返回 `QUEUED`，工单显示 `CREATE_PENDING`，维修人无法开工或提前完工。重新启动 M3 恢复线程后，测试核对 D 收到的来源与幂等键、M318 的成功回执及 M310 开工，并重放原 M314 请求验证只有一次停用写入。同文件的 `test_acceptance_waits_for_queued_stop` 在待验收工单上追加紧急停用，验证验收请求保持处理中，待停用建立和清理得到确认后才结单。两项均使用临时 SQLite 和 D HTTP 契约替身。

[工单资源状态与前端回归](../frontend/tests/reporter.test.ts)按操作来源区分待发送、调用中和结果待核实。使用 Chrome、真实 M3 和受控 D 替身验证了同一紧急停用请求的三个阶段、重新打开工单仍显示待发送，以及 D 确认后显示限制已建立。

### M3-T51 明确失败的资源操作

[工单详情](../frontend/src/m3/OrderDetail.vue)同时展示每个来源的资源状态与操作结果。调度人员可查看失败原因和错误码；具有本教室资源管控权限的调度人员可进入对应工单的资源确认或安全恢复页面。[前端回归](../frontend/tests/dispatch.test.ts)覆盖建立失败、解除失败后限制仍保留、同批操作中已经解除的来源及终态工单。Chrome 在真实 M3 与 D 契约替身上验证了两种拒绝、两个处置入口，以及仅调度账号和报修人的显示范围。真实 D 拒绝回执留待共享环境联调。

### M3-T52 紧急停用时间核实

[回归用例](../backend/modules/m3/tests/test_impact.py)通过 M314 提交早于确认时刻的发现记录，核对 SQLite 中的发现时间、授权确认时间、请求生效时间和 D 返回的建立时间。客户端直接指定历史生效时间会被拒绝。模拟 D10 成功后丢响应，D13 返回成功，但 D11 返回不同生效时间或找不到限制时，M318 保持待核实。D11 恢复为匹配记录后，原操作确认成功，全程只发送一次 D10。该测试使用 D HTTP 契约替身；历史更正及 M1/M2 下游核实仍待跨组契约启用。

### M3-FLOW 统一登录接入

[四服务 HTTP 回归](../tests/test_course_delivery.py)使用真实 D 登录，验证 M302 报修提交、M304 工单查询、M314 普通提示、M318 回执、越权拒绝及退出失效。管理视图按 D02 的教室权限读取。M301 通过 D03 的 REPAIR 查询只列出有报修权限的教室。已验证停用教室仍可提交报修，见[联调记录](../docs/tasks/DELIVERY.md)。

### M3-T53 评估和派单分段计时

[超时回归](../backend/modules/m3/tests/test_overdue.py)通过 M302、M306 和 M314 分别验证先评估与先确认资源影响的顺序。普通工单每段 120 分钟，紧急工单每段 15 分钟。两项确认齐备后记录首次评估完成时间，重复评估和同键重试保留原派单截止。后台晚扫时，上一阶段的超时仍保留，待派单超时只记录一次。

在临时副本中把重复评估改为覆盖首次完成时间，新增四种组合均因起点被推迟而失败。原实现的相同用例全部通过。
