# 请求响应示例

全部为合成数据和冻结服务端时钟，凭据/动态码占位不是真实凭据，也不能作为生产默认码。示例不发网络请求，不表示集成已通过。文件按operationId引用OpenAPI；request/response是演示包装，不是实际API外壳。每个场景须按scenario说明设置前置数据；独立失败夹具不能机械串成一条真实操作历史。

| 文件 | 场景 |
| --- | --- |
| [01-personal-success.json](01-personal-success.json) | M1与D成功后才显示预约成功；两个HTTP调用的幂等ID分别持久化 |
| [02-unknown-result.json](02-unknown-result.json) | 客户端超时后原键查询，重启主动恢复；未知不等于失败 |
| [03-conflict-and-privacy.json](03-conflict-and-privacy.json) | 整室与任一座位冲突，仅D裁决；错误不泄露另一学生预约ID |
| [04-check-in-boundary.json](04-check-in-boundary.json) | 两个独立测试夹具，每项从同一个未签到初始状态开始；动态码仅合成占位，未模拟生产码服务 |
| [05-room-approval.json](05-room-approval.json) | 一级通过后的独立终审夹具；确认D和本地记录之前只显示处理中 |
| [06-emergency-late-event.json](06-emergency-late-event.json) | M3在09:10确认，M1在09:40收到；按09:10更正而非到达时刻；202接收不是取消已完成 |
| [07-close-unknown-create.json](07-close-unknown-create.json) | 先查询404不证明失败；只有close屏障持久确认后才安全结束，晚到原创建必须被拒绝 |
| [08-multiple-sources.json](08-multiple-sources.json) | 解除工单A后B仍有效；查询结果不泄露B工单全文 |
| [09-repair-input-and-permission.json](09-repair-input-and-permission.json) | 报修字段与权限失败；评分0为结构非法请求，独立夹具中维修参与者不可自验收 |
| [10-no-daily-quota.json](10-no-daily-quota.json) | 夹具中已预约07–11及11–15；仍允许15–19，不增加每日额度字段 |

固定日期仅用于格式与冻结时钟的验收设计。运行接口测试时须设置相应受控服务端时钟，不直接向当前服务提交过期预约。每步未列query参数时可从request.path解析；模板路径仅为无路径参数的真实接口，参数化路径均须替换后发送。

校验区分结构与业务：09:16签到的请求结构合法，因服务端时间被拒；评分0的请求结构非法，requestSchemaExpectedValid=false；其余请求应通过结构校验。跨字段的审批阶段、角色、重叠、时区换算与幂等保证仍须真实实现后的行为测试。未决协议的示例只是待评审方案，不能作为已批准政策。


2026-12-01新增：[M2日期窗口边界](11-m2-calendar-window.json)（11个独立夹具）与 [M2终审及D确认截止](12-m2-confirmation-cutoff.json)（7次独立请求响应）。05整室审批场景改为11月27日申请11月30日；03冲突场景明确为异常/旧数据防护，不把正常日期错峰重新解释为会挤占个人预约。12中的原APPROVED晚到查询与未知清理后EXPIRED是不同夹具，不是同一记录先过期又复活。

新增回答同步示例：

- [13：十个新增操作](13-answers-new-operations.json)：匿名注册/登录、退出、管理员取码、通知列表/未读/已读、邮箱维护、违约查询/更正。
- [14：失败边界](14-answers-failure-boundaries.json)：学生取码403、更正越权403、他人通知404、非六位码422。

0.3.0示例统一使用固定资源ID、Cookie/CSRF与独立服务凭据占位。012345是保留前导零的合成码，不是默认生产码；学校域名、密码及Session期限仍待策略确认。



- [15：单座位限制](15-seat-restriction.json)：合法SEAT范围及缺少seatId的结构失败；单席不阻断整室的行为仍须A15验证。
