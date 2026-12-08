# M1模块

当前负责：个人预约业务及D主数据/配置/启停/统一资源/动态码。主要实现组不改变D数据所有权，全部跨模块公开HTTP网络调用，不能导入内部服务或跨表。

需求以[最新业务决定](../../../docs/requirements/decisions-2026-12-04.md)为准，详见[D规格](../../../docs/requirements/D-requirements.md)及[接口清单](../../../contracts/interface-inventory.md)。M1默认4小时可调仅新约、09:15截止、邮件发送前复查、历史再约及管理员查询本期；一般故障/人工更正延期但维修可信历史纠错保留。管理启停和开放配置本期，新增注销后续课程补齐。

当前只有main.py健康接口及对应测试，没有业务实现。演示JSON不是已运行服务。任务及验收见[开发计划](../../../docs/requirements/development-plan.md)与[验收清单](../../../docs/requirements/acceptance-2026-12-04.md)，命令见根README。AI变更待人工验收。
