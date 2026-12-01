# 草案静态验证记录

日期：2026-12-01；版本0.3.0-draft。仅记录契约结构与合成示例检查，不是业务、网络、并发、数据库或发布验收。

校验脚本：[tools/validate_contracts.py](tools/validate_contracts.py)。既有临时依赖目录提供openapi-spec-validator 0.7.2、jsonschema 4.25.1，未安装新依赖或修改项目环境/锁文件。OpenAPI采用3.1.0 JSON及相对共享组件引用。

本轮结果：四份OpenAPI通过规范校验，本地引用可解析；79个operationId唯一，路径/权限/标题/需求与清单一致。15组场景共60次请求响应通过结构检查，其中评分0、五位签到码及SEAT缺少seatId为3个预期非法请求，均匹配422示例。11个日期窗口示例、10个申请快照的日期依据与确认截止一致。

额外核对提供方、前置条件/状态效果、用户Session与服务身份边界、用户写入CSRF、逐操作说明覆盖、D22–D27退出及155个本地Markdown链接。M1的24R/6F、M2的23R/6F、M3的24R/6F仍有接口或协议追踪；编号覆盖不是验收标准已执行的证明。

Ruff lint及格式检查通过；git diff --check通过，只有Git未来LF/CRLF转换提示。复现命令（PowerShell，从仓库根目录）：

```powershell
$taskPackages = Join-Path $env:TEMP 'campus-contract-draft-validation-20261129'
.venv/Scripts/python.exe contracts/tools/validate_contracts.py --packages $taskPackages
.venv/Scripts/ruff.exe check contracts/tools/validate_contracts.py
.venv/Scripts/ruff.exe format --check contracts/tools/validate_contracts.py
git diff --check
```

若独立环境已安装上述校验依赖，可直接执行`python contracts/tools/validate_contracts.py`。现有CI没有安装这些校验依赖，本轮没有修改CI，不声称已自动执行契约校验。

原始回答及个人评审记录保留；没有改业务代码、Schema、依赖、拓扑或部署，没有提交。健康代码及health契约本轮未改，未重跑无关健康测试。业务端点及数据库尚不存在，未执行真实业务、网络、并发、故障注入或迁移；A01–A18是后续测试方案。课程PDF本轮未重新逐页核验，课程差异依据现有需求/ADR索引留待团队核对；未核实远程CI或保护设置。
