# D模块

模块内部测试位于 [tests/test_queries.py](tests/test_queries.py)，覆盖查询、分页、筛选和错误处理。独立进程网络检查位于根目录 [tests/test_d_queries_http.py](../../../tests/test_d_queries_http.py)，迁移验证保留在根目录 tests。两类测试由现有 pytest 配置自动发现，不需要分别安装环境。

D-DATA 已准备 D03 教室列表、D04 详情、D05 座位列表的 SQLite 查询与 HTTP 路由。分页及插座筛选见[查询任务与 PowerShell 检查](../../../docs/tasks/D-DATA-query.md)。D03–D05 尚未接入已实现的 D-ID 基础身份，正式查询入口缺凭据 401，带凭据但无法核实 503；隔离检查入口仅身份使用替身，不作为正式联调证据。REPAIR 用途含义待确认，不擅自返回全部教室。下文“没有实现查询”为 INIT-003 当时状态。

当前负责：公共层：M1主要实现资料/资源/配置/码，M2身份权限，M3邮件审计。主要实现组不改变D数据所有权，全部跨模块公开HTTP网络调用，不能导入内部服务或跨表。

需求以[最新业务决定](../../../docs/decisions/decisions-2026-12-04.md)为准，详见[D规格](../../../docs/requirements/D-requirements.md)及[接口清单](../../../contracts/interface-inventory.md)。M1默认4小时可调仅新约、09:15截止、邮件发送前复查、历史再约及管理员查询本期；一般故障/人工更正延期但维修可信历史纠错保留。管理启停和开放配置本期，新增注销后续课程补齐。

INIT-003已提供D独立SQLite基础表、显式迁移/演示初始化、网络入口health/ready。运行见[基础任务](../../../docs/tasks/INIT-003-common-foundation.md)和[配置](../../runtime/README.md)。该阶段尚无业务功能。ready只验证迁移和基础结构，不等于业务就绪。M3原实现不改，各模块只经HTTP取D数据。任务及验收见[开发计划](../../../docs/tasks/development-plan.md)与[验收清单](../../../docs/acceptance/acceptance-2026-12-04.md)，AI变更待人工验收。

D-ID 在分支中实现注册、登录、退出、角色和权限管理及 D02 委托核验。D29、D-DATA 真实鉴权和跨模块加载委托仍待共同评审联调。操作与限度见 [D-ID 任务记录](../../../docs/tasks/D-ID-identity.md)。
