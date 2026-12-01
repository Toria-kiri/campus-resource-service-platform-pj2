# M3：物业报修工单

需求详见 [M3 需求](../../../docs/requirements/M3-requirements.md)，答复以 [需求确认文件](../../../docs/requirements/requirements_confirm.md) 为权威。

负责报修、评估、人工派改派、维修、分阶段超时、独立验收、安全恢复、评价及历史。普通维修仅提示；紧急停用向 D 请求立即阻断，再协调 M1/M2 取消；验收及授权安全确认后请求 D 只解除本工单来源。计划首轮仅申请/冲突检查/未生效未开工撤回，实际开工/改期待后续。不能直接写预约或资源表。

资源统一归 D，各模块只保留自己的业务状态、历史、来源和操作恢复。未决契约与共同评审见确认文件；当前仅有 `main.py` FastAPI 及 `GET /health`，没有业务实现。`tests/test_health.py` 验证 200/405/404。命令见 [根 README](../../../README.md#本地开发与基础验证)，健康契约见 [health](../../../contracts/health.md)。
