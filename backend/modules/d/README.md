# D模块

M3 负责的 [D18/D19 即时邮件与回执](../../../docs/tasks/D-MAIL-AUDIT.md)已在分支接入。先执行 d_008 迁移，再按说明配置 SMTP。[D20/D21 和独立审计授权](../../../docs/tasks/D20-D21-audit.md)需升级 d_009。

模块内部测试位于 [tests/test_queries.py](tests/test_queries.py)，覆盖查询、分页、筛选和错误处理。独立进程网络检查位于根目录 [tests/test_d_queries_http.py](../../../tests/test_d_queries_http.py)，迁移验证保留在根目录 tests。两类测试由现有 pytest 配置自动发现，不需要分别安装环境。

D-DATA 提供 D03～D05 SQLite 查询及分页，并已接入 D-ID 的 UserBearer。范围内可读，未经验证的凭据返回 401。分页及插座筛选见[查询任务与 PowerShell 检查](../../../docs/tasks/D-DATA-query.md)。


[D-ID 实现状态和账号初始化](../../../docs/tasks/D-ID.md)记录注册、登录、退出、角色、权限、邮箱和维修人员目录，以及 D02 的委托验证。M3 已接入 D 统一身份与委托校验。D03 的 REPAIR 查询仅返回当前用户有 M3_REPORT 权限的教室，包含停用教室。M3 已接入用户 Bearer。服务查询范围另行确认。下文 INIT-003 为历史阶段。


当前负责：公共层：M1主要实现资料/资源/配置/码，M2身份权限，M3邮件审计。主要实现组不改变D数据所有权，全部跨模块公开HTTP网络调用，不能导入内部服务或跨表。

需求以[最新业务决定](../../../docs/decisions/decisions-2026-12-04.md)为准，详见[D规格](../../../docs/requirements/D-requirements.md)及[接口清单](../../../contracts/interface-inventory.md)。M1默认4小时可调仅新约、09:15截止、邮件发送前复查、历史再约及管理员查询本期；一般故障/人工更正延期但维修可信历史纠错保留。管理启停和开放配置本期，新增注销后续课程补齐。

INIT-003已提供D独立SQLite基础表、显式迁移/演示初始化、网络入口health/ready。运行见[基础任务](../../../docs/tasks/INIT-003-common-foundation.md)和[配置](../../runtime/README.md)。没有实现D业务查询、身份、资源占用、邮件或审计；ready不等于业务就绪。M3原实现不改，各模块只经HTTP取D数据。任务及验收见[开发计划](../../../docs/tasks/development-plan.md)与[验收清单](../../../docs/acceptance/acceptance-2026-12-04.md)，AI变更待人工验收。
