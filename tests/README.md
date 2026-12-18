# 验证组织

[第 18、19 次四服务验收](../docs/tasks/DELIVERY.md)使用 `test_course_delivery.py` 跑真实网络和 SQLite。手动运行 `python -m tests.course_demo` 启动隔离环境，`python -m tests.course_demo --check` 检查报修选房和邮件接口，`python -m tests.course_browser` 验证 Edge 下的演示时钟、五板块登录、跨月资格及 M3 完整报修闭环。`python -m tests.course_browser --cross-repair` 在 Edge 验证整室停用、M1 与 M2 取消以及资源恢复后的历史。用 `test_demo_clock.py` 检查时间边界与普通环境隔离。后两项不随 pytest 自动执行。

D 查询、分页、插座筛选和错误处理测试放在模块内的 [test_queries.py](../backend/modules/d/tests/test_queries.py)。本目录的 [test_d_queries_http.py](test_d_queries_http.py)负责独立 D 进程的真实 HTTP 检查、响应字段契约检查和隔离入口保护；[test_foundation.py](test_foundation.py)保留公共基础及数据库迁移验证。手动步骤和证据见[查询任务](../docs/tasks/D-DATA-query.md)。[d_query_sandbox.py](d_query_sandbox.py)是网络检查配套的身份替身，不是 M2 身份服务，生产入口不导入它。

2026-12-08补充：main已包含M3业务测试，旧“只有健康测试”是初始状态。INIT-003新增[test_foundation.py](test_foundation.py)，使用真实隔离SQLite、SQL故障注入及真实回环HTTP，覆盖迁移/初始化/配置/生产拦截。任务证据见[INIT-003](../docs/tasks/INIT-003-common-foundation.md)。原CI的pytest自动发现，无新依赖；原M3的D替身不作为真实D联调证明。

pytest包含M1/M2/M3健康及M3业务测试，新增D基础真实数据库/网络测试；预约等[完整业务验收](../docs/acceptance/acceptance-2026-12-04.md)未因此全部完成。模块测试随代码，tests放契约、真实网络集成、端到端和迁移测试。

重点：09:14:59可签、09:15:00/01拒绝；默认4上限可调只影响新约；可配开放时间、立即教室停用不违约/邮件；历史再约和管理记录查询；450席180插座演示数据；邮件发送前复查、单席维修、维修可信历史晚到撤销误记、月资格和在途清理、同资源并发和网络失败恢复。无院系预约限制、人数统计、站内信/双渠道、CSRF或人工更正首版要求。

M2日期第3～7天、终审/D占用严格早于使用日前一天22点、自审隔离；M3评估派单维修独立验收/安全恢复等原测试继续。业务测试真实执行被测逻辑，集成用真实网络和隔离库；关键实现故意破坏时测试应失败，恢复后记录。静态契约检查只查结构/链接/示例，不能证明权限/并发/邮件或部署。课程延期新增注销管理仍保留后续验收，不从清单删除。

本地命令见[根说明](../README.md)，INIT-003实际回归见任务记录。原契约静态方法见[契约验证记录](../contracts/validation.md)，不把旧记录冒充本期重新执行。
