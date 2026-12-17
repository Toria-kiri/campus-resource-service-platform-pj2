# D-MAIL-AUDIT · M3 分支验证

后续 [D20/D21 公共审计](D20-D21-audit.md) 已补充 D02 绑定和独立查询权限。以下为邮件开发阶段记录。

2026-12-17，依据 main `6200573`、[D-03](../requirements/D-requirements.md)、[D18/D19](../../contracts/interface-inventory.md) 和 A08。待人工评审。D20/D21 另行处理，现有 D20 请求没有可验证的操作者委托字段，D 身份也尚未定义独立公共审计查询权限。不能把业务服务名称当成操作用户，或用整室审核权限代替公共审计授权。

## 即时邮件

- D18 以服务凭据确定 M1、M2 或 M3，校验消息种类，按 recipientId 查询 D 账号的当前邮箱。业务方负责发送前复查状态和选择必要收件人。只发送 title 和 content，不拼接内部原因或原始表单。
- 同模块的 eventKey 和 Idempotency-Key 分别绑定事件和请求。内容不同返回 409。重试读取同一回执，换请求键也不重发。提交事件后才接触 SMTP，等待期间不持有写锁。D19 仅向原服务返回单渠道状态、次数和时间。
- HTTP 201 表示产生了发送记录。仅 SMTP 接受对应 DELIVERED / ACCEPTED，不证明已读。缺配置记 FAILED、0 次，明确拒收记 FAILED、1 次。交接期间断线或进程中断保留 DELIVERY_UNKNOWN，须核实邮件服务记录，不自动补发。次数按开始交接计。业务结果不依赖邮件成功。

## 配置和验证

先按[迁移说明](../../database/migrations/README.md)升级隔离 D 库。开发环境使用带证书校验的隐式 TLS，设置 D_SMTP_HOST、D_SMTP_FROM、D_SMTP_PORT（默认 465）。需要认证时同时注入 D_SMTP_USERNAME 和 D_SMTP_PASSWORD。凭据只放本机环境或密钥管理服务，不写入仓库。测试环境只允许无凭据的 127.0.0.1 测试收件箱，不能连接外部邮箱。

`uv run --locked python -m pytest -q tests/test_d_notifications_http.py` 通过 4 个用例。真实回环 HTTP 和 SMTP 验证旧库升级保留账号、并发重放、重启查询、跨服务隔离、邮件内容、拒收、回执丢失和未配置。测试使用合成账号，不连接外部服务。仍须用授权测试邮箱核实外部收件，并与调用方验证提醒时点、状态变化后抑制和业务端通知接入。未完成 A08 最终验收。

## M3-FLOW 维修工单接入

2026-12-17 分支实现，沿用 D18，不增加公开接口。通知对象和时点见 [M3 说明](../../backend/modules/m3/README.md)。D 负责单一渠道投递结果，M3 仅保留本地业务交接进度。先部署具备 D18 的 D 服务，再升级 M3。旧工单不会因迁移补发历史消息。

- [四服务测试](../../tests/test_course_delivery.py)从已知座位报修，使用合成账号及本机 SMTP 收件箱逐步核实派单、开工、提交验收和安全恢复后完成四封邮件，确认收件人、正文和数量。技术验收后仍需安全确认时不提前发送完成邮件。
- [异常测试](../../backend/modules/m3/tests/test_notifications.py)覆盖改派、返修、请求重放、交接中断、回执串单和结果未知。发送失败后仍可完成维修与资源清理。可用 `uv run --locked pytest -q backend/modules/m3/tests/test_notifications.py tests/test_d_notifications_http.py tests/test_course_delivery.py` 复验。
- 仍需授权测试邮箱验证真实外部收件。未修改 M1/M2 发送时点或 D03 选房规则，公共审计仍待确认。

本次基于 main `2e0fcd3`。Python 3.12 全量回归 203 项通过，有一条 Starlette TestClient 依赖弃用提示。Ruff 检查、格式检查及契约校验通过。仅验证隔离环境，未发送外部邮件。
