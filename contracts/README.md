# 网络接口契约与实施范围

0.4.0-draft，2026-12-04。业务依据[最新决定](../docs/requirements/decisions-2026-12-04.md)已确认；字段及实现方案待人工技术检查，业务端点、数据库和真实集成尚未实现。接口结构通过不等于业务通过。

先读[当前决定](open-questions.md)、[主要实现方及接口清单](interface-inventory.md)、[逐操作说明](operation-details.md)、[共同规范](conventions.md)，再读D/M1/M2/M3的openapi/*.json及公共定义。机器清单operation-catalog.json同步x-implementation-owner、需求和阶段。D由M1实现主数据/资源/配置/教室码，M2实现身份角色权限，M3实现邮件审计，公共代码只实现一份。

全部跨模块公开HTTP网络调用，UserBearer与ServiceBearer分开，用户不能直写D资源；无Cookie/CSRF、复杂安全、通知中心或双渠道。M1签到09:15截止，默认4小时上限可配且仅新约；教室默认07–22可配、管理员启停。历史再约和管理员查询本期完成。一般故障免责和人工更正P1；可信维修晚到纠错P0。

参考[资源与恢复](workflows/resource-operations.md)、[停用协调](workflows/emergency-stop.md)、[实现与验收设计](workflows/implementation-design.md)、[示例](examples/README.md)、[追踪](traceability.md)、[检查单](review-checklist.md)、[静态记录](validation.md)。课程新增注销等延期功能继续记录，D22～D27历史编号不删除不复用；D36～D38不在本期公开文档，M116/M117明确后续。

开发顺序见[任务表](../docs/requirements/development-plan.md)。主要实现方与调用方共同检查公开接口，保持权限、请求/返回、错误、来源、重复操作和未知恢复一致；不导入内部代码、不跨表，不添加独立队列或复杂重试平台。
