# M3 交付验收表

截至 2026-12-26，基线为 `main 384100f`。报修主流程和跨模块停用均已在真实本地服务、隔离数据库及浏览器上验证。下表汇总可复跑的证据。课程人工验收、部署和外部邮件送达分别记录。

## 已合入的功能和证据

| 验收项 | 已验证的结果 | 合入与复跑依据 |
| --- | --- | --- |
| 报修选房与提交 | M301 按报修权限选房，授权学生也能报修已停用教室。M302 可提交并在本人详情查看。 | [PR #65](https://github.com/Toria-kiri/campus-resource-service-platform-pj2/pull/65) · [选房验证](DELIVERY.md#2026-12-17-报修选房复验) |
| 工单闭环 | 统一登录后完成评估、派单、维修、独立验收、安全恢复及评价。核对刷新、切换账号、越权拒绝及手机布局。 | [PR #74](https://github.com/Toria-kiri/campus-resource-service-platform-pj2/pull/74) · [T47 单座浏览器验收](DELIVERY.md#m3-t47-统一登录后的报修闭环) |
| 同源停用、恢复及跨模块取消 | 单座或整室停用按范围生效。M1、M2 在同一整室工单下分别显示取消；恢复后座位重新可用，取消历史保留。另有多来源隔离、单侧回调失败和迟到成功回执的真实联动。 | [PR #64](https://github.com/Toria-kiri/campus-resource-service-platform-pj2/pull/64) · [#71](https://github.com/Toria-kiri/campus-resource-service-platform-pj2/pull/71) · [#75](https://github.com/Toria-kiri/campus-resource-service-platform-pj2/pull/75) · [#76](https://github.com/Toria-kiri/campus-resource-service-platform-pj2/pull/76) · [跨模块浏览器验收](DELIVERY.md#m3-t47-整室停用的跨模块浏览器验收) |
| 计划窗口与未开工撤回 | 未来窗口冲突会被拒绝。未生效可按来源撤回。停用已生效时，迟到的普通撤回会失败；拒绝回执丢失可补查。 | [PR #68](https://github.com/Toria-kiri/campus-resource-service-platform-pj2/pull/68) · [#73](https://github.com/Toria-kiri/campus-resource-service-platform-pj2/pull/73) · [T28/T40 边界](DELIVERY.md#m3-t28t40-计划撤回生效边界) |
| 误停用与恢复异常 | 派单前误停用由独立人员核实、更正及安全清理。恢复中出现新隐患进入新一轮维修。解除回执丢失时，M3 重启后可核实原请求并结案。 | [PR #67](https://github.com/Toria-kiri/campus-resource-service-platform-pj2/pull/67) · [#69](https://github.com/Toria-kiri/campus-resource-service-platform-pj2/pull/69) · [#72](https://github.com/Toria-kiri/campus-resource-service-platform-pj2/pull/72) · [T49](M3-T49.md) · [T37 重启恢复](DELIVERY.md#m3-t37-安全恢复回执丢失后重启) |
| M3 通知与公共审计 | D18/D19 及工单通知通过本地 SMTP 回环验证。D20 持久接收 M3 的审计交接，D21 按权限和教室范围查询。 | [PR #61](https://github.com/Toria-kiri/campus-resource-service-platform-pj2/pull/61) · [#66](https://github.com/Toria-kiri/campus-resource-service-platform-pj2/pull/66) · [邮件记录](D-MAIL-AUDIT.md) · [公共审计记录](D20-D21-audit.md) |

**可复跑验收。** 在仓库根目录运行 `uv run --locked pytest -q` 和 `npm --prefix frontend test`。构建命令为 `npm --prefix frontend run build`。分支与主线的检查结果分别以 GitHub 对应提交为准。

## PR #78 分支增量（待联合复核）

| 验收项 | 核对结果与依据 |
| --- | --- |
| F02、R11 取消和驳回 | [工单测试](../../backend/modules/m3/tests/test_dispatch.py)检查本人详情和他人越权。原始记录按工单、终止动作和版本匹配，不返回内部评估意见。 |
| A13 审计 | [四服务测试](../../tests/test_d_audit_http.py)核实四条审批链路事件的操作者、权限错配拒绝及旧队列隔离。Edge 验证学生拒绝、审计员翻页、教室筛选、空结果和窄屏。 |
| T48 计划回执 | [回执丢失回归](../../tests/test_m3_planned_work.py)在 30 秒内查询原操作，允许短暂读取超时，明确失败立即停止。未放宽业务截止时间。 |

课堂展示见 [M3 演示步骤](DELIVERY.md)。

**演示步骤。** 安装前端依赖并配置 Edge 后，运行 `uv run --locked python -m tests.course_browser` 验证单座闭环，或加 `--cross-repair` 验证 202 教室整室停用、M1/M2 取消、维修验收及恢复。手动演示的启动和账号说明见 [DELIVERY](DELIVERY.md#在-windows-上演示)。

## 交付前仍需确认

| 事项 | 当前进度与后续条件 |
| --- | --- |
| A08 外部邮件 | 本地邮件回环已复验。按本次范围不做外部收件验证。 |
| A13 公共审计 | M3 与 D20/D21 已联调。M2 对接及查询页在分支待复核，M1 业务接入及人工签收另行跟进。 |
| A14/T34 迟到停用通知纠错 | 草稿分支已用真实 M3 工单触发迟到通知，验证撤销误记、重算月资格和重复投递。见 [A14/T34 联调](DELIVERY.md#a14t34-迟到停用通知撤销误记违约)。 |
| 联合复核与发布 | P0 已有合并及隔离环境证据。D02/D20 委托绑定、T49 新增 M319/M320 仍应核对团队复核记录。实际发布和人工签收单独登记。 |

## 计划施工 P1

[PR #78](https://github.com/Toria-kiri/campus-resource-service-platform-pj2/pull/78) 已按 [P1 方案草案](M3-P1-planned-work.md) 实现计划开工、改期及到期保护。开工前若有后续预约冲突，先改期。实际开工后到期仍继续停用，直至安全恢复。默认关闭，团队共同复核后再纳入主线。
