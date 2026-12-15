# M1模块

当前负责：个人预约业务及D主数据/配置/启停/统一资源/动态码。主要实现组不改变D数据所有权，全部跨模块公开HTTP网络调用，不能导入内部服务或跨表。

需求以[最新业务决定](../../../docs/decisions/decisions-2026-12-04.md)为准，详见[D规格](../../../docs/requirements/D-requirements.md)及[接口清单](../../../contracts/interface-inventory.md)。M1默认4小时可调仅新约、09:15截止、邮件发送前复查、历史再约及管理员查询本期；一般故障/人工更正延期但维修可信历史纠错保留。管理启停和开放配置本期，新增注销后续课程补齐。

[M1-CORE](../../../docs/tasks/M1-CORE.md) 已接入 M101～M106 本人查询及预约创建、M112 操作恢复，[M107～M109](../../../docs/tasks/M1-CORE.md#第-8-次) 已接入取消、核码签到、提前结束及到期完成。[第 9 次](../../../docs/tasks/M1-CORE.md#第-9-次) 补充 M105/M106、M110/M111 及 M113。第 10 次接入后台提醒与未签到结算，[第 11 次](../../../docs/tasks/M1-CORE.md#第-11-次) 接入 M114/M115 停用回调、回执和误记纠正。真实邮件待 D18 联调。任务及验收见[开发计划](../../../docs/tasks/development-plan.md)与[验收清单](../../../docs/acceptance/acceptance-2026-12-04.md)，命令见根README。AI变更待人工验收。
