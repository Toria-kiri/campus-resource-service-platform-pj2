# D模块

当前负责：公共层：M1主要实现资料/资源/配置/码，M2身份权限，M3邮件审计。主要实现组不改变D数据所有权，全部跨模块公开HTTP网络调用，不能导入内部服务或跨表。

需求以[最新业务决定](../../../docs/requirements/decisions-2026-12-04.md)为准，详见[D规格](../../../docs/requirements/D-requirements.md)及[接口清单](../../../contracts/interface-inventory.md)。M1默认4小时可调仅新约、09:15截止、邮件发送前复查、历史再约及管理员查询本期；一般故障/人工更正延期但维修可信历史纠错保留。管理启停和开放配置本期，新增注销后续课程补齐。

INIT-003已提供D独立SQLite基础表、显式迁移/演示初始化、网络入口health/ready。运行见[基础任务](../../../docs/requirements/INIT-003-common-foundation.md)和[配置](../../runtime/README.md)。没有实现D业务查询、身份、资源占用、邮件或审计；ready不等于业务就绪。M3原实现不改，各模块只经HTTP取D数据。任务及验收见[开发计划](../../../docs/requirements/development-plan.md)与[验收清单](../../../docs/requirements/acceptance-2026-12-04.md)，AI变更待人工验收。
