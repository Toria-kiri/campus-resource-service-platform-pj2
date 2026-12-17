# D-MAIL-AUDIT · M3 分支验证

2026-12-17，依据 main `6200573`、[D-03](../requirements/D-requirements.md)、[D18/D19](../../contracts/interface-inventory.md) 和 A08。待人工评审。D20/D21 另行处理，现有 D20 请求没有可验证的操作者委托字段，D 身份也尚未定义独立公共审计查询权限。不能把业务服务名称当成操作用户，或用整室审核权限代替公共审计授权。

## 即时邮件

- D18 以服务凭据确定 M1、M2 或 M3，校验消息种类，按 recipientId 查询 D 账号的当前邮箱。业务方负责发送前复查状态和选择必要收件人。只发送 title 和 content，不拼接内部原因或原始表单。
- 同模块的 eventKey 和 Idempotency-Key 分别绑定事件和请求。内容不同返回 409。重试读取同一回执，换请求键也不重发。提交事件后才接触 SMTP，等待期间不持有写锁。D19 仅向原服务返回单渠道状态、次数和时间。
- HTTP 201 表示产生了发送记录。仅 SMTP 接受对应 DELIVERED / ACCEPTED，不证明已读。缺配置记 FAILED、0 次，明确拒收记 FAILED、1 次。交接期间断线或进程中断保留 DELIVERY_UNKNOWN，须核实邮件服务记录，不自动补发。次数按开始交接计。业务结果不依赖邮件成功。

## 配置和验证

先按[迁移说明](../../database/migrations/README.md)升级隔离 D 库。开发环境使用带证书校验的隐式 TLS，设置 D_SMTP_HOST、D_SMTP_FROM、D_SMTP_PORT（默认 465）。需要认证时同时注入 D_SMTP_USERNAME 和 D_SMTP_PASSWORD。凭据只放本机环境或密钥管理服务，不写入仓库。测试环境只允许无凭据的 127.0.0.1 测试收件箱，不能连接外部邮箱。

`uv run --locked python -m pytest -q tests/test_d_notifications_http.py` 通过 4 个用例。真实回环 HTTP 和 SMTP 验证旧库升级保留账号、并发重放、重启查询、跨服务隔离、邮件内容、拒收、回执丢失和未配置。测试使用合成账号，不连接外部服务。仍须用授权测试邮箱核实外部收件，并与调用方验证提醒时点、状态变化后抑制和业务端通知接入。未完成 A08 最终验收。
