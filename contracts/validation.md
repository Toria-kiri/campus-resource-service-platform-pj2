# 0.4.0-draft 静态验证记录

日期：2026-12-04。业务决定已确认；本次仅需求、契约、ADR、任务/验收、声明式演示数据和静态检查工具。没有业务代码、数据库表/迁移执行、部署、提交或推送。

## 已执行

- 四份OpenAPI规范校验、本地引用解析、85个operationId唯一及清单/标题/路径/权限/需求/主要实现方/阶段一致。
- 16组场景的71次请求响应结构检查，其中4个预期非法请求（评分、码长度、单席缺seatId、上限为零）被正确判为非法；结构成功不证明业务实现。
- 11个M2日期窗口示例和10个申请快照的文档日期/确认截止一致。
- 九间演示教室、450个唯一座位、180个插座标记，全量校验归属和每室01～20规则，符合公开Room/Seat结构；未导入数据库。
- 校验09:14:59成功、09:15:00与09:15:01拒绝的文档边界；确认M108权限条件无旧+16min、邮件仅EMAIL、无CSRF/Cookie示例、无人数必填、每项主要实现方正确、M113本期及M116/M117延期。
- 全部当前Markdown及历史快照的本地链接检查通过；历史报告中的代码块/引用差异不当作当前链接。完整检查范围为49份Markdown。
- Ruff代码检查和格式检查通过；git diff --check通过。Git提示未来LF/CRLF转换不属于业务验证结果。

## 复现

从仓库根目录执行；使用会话已有临时校验依赖，不修改项目pyproject.toml或uv.lock，不下载业务依赖：

```powershell
$taskPackages = Join-Path $env:TEMP 'campus-contract-draft-validation-20261129'
.venv/Scripts/python.exe contracts/tools/validate_contracts.py --packages $taskPackages
.venv/Scripts/ruff.exe check contracts/tools/validate_contracts.py
.venv/Scripts/ruff.exe format --check contracts/tools/validate_contracts.py
git diff --check
```

独立环境需要jsonschema、openapi-spec-validator及referencing校验依赖；当前基础CI未接入契约校验，不能宣称已在远端自动执行。检查器见[源文件](tools/validate_contracts.py)。

## 未执行与限制

业务尚未实现，未执行真实预约/角色/邮件/并发/网络回调/故障恢复/数据库迁移/发布回退；本次不重跑无关健康测试。未来按[业务验收表](../docs/requirements/acceptance-2026-12-04.md)执行，示例和格式通过不能替代。未核实远端CI、分支保护或成员人工签字；AI文档变更待人验收。

课程原PDF在前一检查轮已逐页读取六页，本次沿用该原文与最新用户决定对照；没有声称教师接受差异。原答复见history快照，历史ADR保留，新ADR记录替代关系。开放时间缩短命中已有预约的处理仍仅列保护候选，未暗中设定取消政策。
