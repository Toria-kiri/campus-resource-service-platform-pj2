# D-ID-RBAC 统一权限管理与六次开发计划

关联 D-01、D-ID、A09、A13。项目开发者已选定十项设计，第一阶段已通过 PR #80 合入 main，第二阶段已通过 PR #81 合入 main，第三阶段已通过 PR #82 合入 main，第四阶段已通过 PR #83 合入 main，第五阶段已通过 PR #84 合入 main，第六阶段见[202 交接演示](#rbac-06-手动验收)，待人工审核。D 公共变更仍需按阶段人工评审。以审核合入 main 的版本为共同依据。这里的权限编号只用于讨论和验收，不占用接口编号。

[现有身份实现](D-ID.md) · [开发计划](development-plan.md) · [D 需求](../requirements/D-requirements.md) · [接口约定](../../contracts/conventions.md) · [公共分工](../adr/0005-public-layer-and-business-baseline.md)

## 验收主线

最高管理员创建「一级审批员」，给张老师分配 202。后来给这个角色增加查看预约情况的权限，张老师随即可以查看 202。再给张老师分配 203 教室管理员，他可以管理 203，但不能审批 203。最后把 202 一级审批交给王老师，两人沿用原登录验证结果。每一步都能看到权限来源和变更记录。

## 已选定的十项设计

| 问题 | 决定 |
| --- | --- |
| 1 学生基础权益 A | 学生注册后自动取得受保护的基础权益。九间公共自习室面向全校学生。整室申请和报修另行授权。 |
| 2 最高管理员 A | 保留一个受保护的身份管理账号，沿用现有初始化方式。普通角色不能授予这个身份。 |
| 3 业务权限 A | 最高管理员默认只负责权限管理。业务操作另需明确授权，不能借管理身份绕过审批或给自己提权。 |
| 4 权限粒度 A | 按下表的具体业务操作划分。翻页、排序、普通导航不单独设权限。 |
| 5 管理范围 A | 每个账号的每个角色分别选择全部适用教室或指定教室。 |
| 6 单项授权 A | 新授权走角色。兼容已有直接授权，能查来源、缩减和撤销。旧调用方迁移后关闭新增直接授权的通道。 |
| 7 角色停用 A | 允许停用和重新启用，保留成员、范围和历史。停用期间该角色不贡献权限。 |
| 8 工作交接 B | 分别保存张老师和王老师的分配。先撤后授，允许短暂无人负责。第二次失败时明确显示已完成的第一步，重新核对后重试。 |
| 9 账号管理 A | 管理已有账号的授权。工作人员开户、停用账号、重置密码不在本次范围。 |
| 10 管理人员 A | 权限管理仅向最高管理员开放。禁止经自定义角色、直接授权或修改本人角色间接提权。 |

最高管理员的业务授权沿用禁止自授权的限制。若需要同一人兼岗，使用另一个已有业务账号。首阶段须明确旧管理员自身已有业务授权的兼容与保护，不能给唯一管理员留下自助提权入口。

## 权限如何生效

1. 角色定义决定可以做什么。编辑角色会影响所有当前成员，保留各人的范围。自定义角色只能组合系统已实现并允许分配的权限。
2. 为每个角色分别计算每个动作可用的教室，再按同一动作合并多个来源。对照学生基础权益、有效角色、历史单项授权。禁止先合并所有教室再套用所有动作。
3. 同一角色的教室类权限共用本次分配范围，按各项业务的适用教室再过滤。全部适用教室包含未来新增的适用教室。指定范围至少选一间，空列表不能表示全部。仅支持个人预约的教室不能办理整室审批。已停用教室仍按报修规则处理。
4. 本人记录、派给本人的任务仍检查归属。全局预约时长等权限单独标明全局影响，不能用局部范围伪装成局部操作。角色编辑新增全局权限时也要提示全部受影响人员。
5. 后端每次执行操作重新核实账号、动作、教室及业务条件。角色变化后下一次请求生效。列表先过滤再分页，详情和写入独立检查。学生有预约权仍受冲突、开放时间、时长和违约限制。禁止自审、同人审批同一申请的两级、越级或超时审批。维修沿用任务归属、独立验收和安全恢复要求。
6. 只撤销某一来源时，页面指出哪些权限仍由其他角色或旧授权提供。停用或重新启用时预览影响，保留历史记录和已完成审批的原审批人。

## 角色和权限目录

预置 17 个角色。最高管理员、学生受保护，其余为可编辑模板。创建模板不会自动给存量账号增加权限。下表列出业务能力，具体权限码和受保护项在第 1 次与现有接口逐项对照。M3 使用「修」前缀，避免与 D 公共接口混淆。

| 角色 | 权限项目 | 限制 |
| --- | --- | --- |
| 学生 | A01 查看自习室、A02 查看座位及插座、A03 查看资源可用性、A04 创建预约、A05 取消预约、A06 签到、A07 提前结束、A08 查看当前与历史预约、A09 查看违约与更正、A10 查看预约资格 | 公共室、本人。历史再约复用 A08 和 A04 |
| 预约查询员 | A11 查看教室预约情况、A12 查询座位预约状态、A13 查看必要的预约详情 | 授权教室，保护个人信息 |
| 违约核查员 | A14 核查违约相关预约 | 授权教室，限必要字段 |
| 教室管理员 | B01 查看教室配置、B02 修改开放时间、B03 启用、B04 停用、B05 查询停用进度 | 授权教室 |
| 预约规则管理员 | B06 查看预约规则、B07 修改预约时长上限 | 全局 |
| 签到码展示员 | B08 查看当日教室码 | 授权教室，学生仅可输入核验 |
| 整室申请人 | C01 查询可申请教室、C02 提交整室申请、C03 查看本人申请、C04 撤销本人申请 | 适用教室、本人 |
| 一级审批员 | C05 查看一级待办、C06 一级通过、C07 一级驳回 | 授权的整室教室 |
| 二级审批员 | C08 查看二级待办、C09 二级通过、C10 二级驳回 | 授权的整室教室 |
| 整室申请审核员 | C11 查看整室申请历史 | 授权教室，只读 |
| 报修人 | 修01 提交报修、修02 查看本人记录、修03 取消本人报修、修04 评价维修结果 | 本人记录沿用已确认规则，另核提交资格 |
| 维修调度员 | 修05 查看调度工单、修06 评估影响、修07 派单、修08 改派、修09 驳回 | 授权教室 |
| 维修人员 | 修10 查看本人任务、修11 开工、修12 更新进度、修13 提交完成 | 授权范围及本人任务 |
| 维修验收员 | 修14 查看待验收工单、修15 验收通过、修16 验收驳回 | 保留独立验收限制 |
| 维修资源管理员 | 修17 确认停用、修18 安全恢复、修19 计划施工管理、修20 误停用更正 | 按现有工单职责、独立核实及业务开放状态分别检查 |
| 公共审计员 | E11 查询公共审计 | 授权范围，只读 |
| 最高管理员 | E01 查询账号、E02 查看角色、E03 创建角色、E04 编辑角色、E05 停用与启用角色、E06 分配角色、E07 撤销角色、E08 调整范围、E09 查看有效权限、E12 查看权限变更记录 | 系统管理专用，E12 不授予全部业务审计读取权 |

E10 维护通知邮箱沿用 D39 现有管理要求，独立列入目录，不随业务模板自动下发。教室新增、注销、基础资料编辑等延期能力保留后续接入位置。未开放的业务不可通过赋权开启。

## 页面设计

在统一登录后的账号操作区、公共审计旁增加「权限管理」。默认进入账号管理。无权用户隐藏入口，直接访问显示「没有访问权限」，保留登录并允许返回。沿用现有 Vue、深绿色主题和移动端布局。宽屏使用列表加侧栏，窄屏使用单列详情。保存中阻止重复提交，提交失败保留草稿并给出原因。

### 账号管理

- 顶部按姓名或账号搜索，按角色、教室筛选。列表分页显示账号、姓名、角色、范围和「管理」。多角色分别展示范围。
- 账号详情分为角色分配、有效权限、变更记录。每项角色可修改范围或移除。添加时先选角色，预览权限，再选全部适用教室或分楼层勾选。显示已选数量，不适用的教室解释原因。
- 有效权限逐项展示「动作、范围、来源」。同一动作来自多个角色时可展开每个来源及范围。显示历史直接授权并提供受限撤销操作。保存前列出新增、失去和仍保留的权限，必填修改原因。

### 角色管理

- 搜索角色，列表展示名称、权限数、成员数、状态、编辑与成员入口。受保护的身份显示保护原因。成员页可查看各自范围、添加、调整、移除，复用账号授权流程。
- 新建与编辑表单包含名称、说明、权限搜索、分组勾选、已选数量。分组涵盖座位预约、教室配置、整室审批、维修、公共管理。审批决定需要对应待办，改开放时间需要看配置，派单需要看调度工单，完工需要看本人任务。缺少前提时提示补选，由管理员确认。
- 保存、停用、启用前显示新增与移除权限、受影响成员数量与名单、全局影响和修改原因。保存时再次核实版本和实际影响。冲突时提示刷新核对，禁止覆盖另一位操作者的修改。

### 权限目录

按模块、名称筛选，展示中文用途、允许的动作、本人或教室或全局范围、前提权限、关联角色。只列可核实的能力。管理员可以自行组合角色，不能在网页凭空创建业务动作。

### 变更记录

按日期、操作类型、账号查询，列表显示时间、操作人、对象、动作及结果。展开查看变更前后、范围、原因。例子为张老师一级审批范围由 202、203 调整为 203，原因是 202 工作交接。审计摘要不记录密码、令牌、签到码和无关个人信息。

## 现有实现与改动范围

- 本地已有 D01/D02、D28、D39、D44～D48、身份管理员标记、学生基础资格、角色定义、账号角色列表、直接授权和变更记录。现有角色授予覆盖全部未注销教室，角色分配只有角色编号列表。D01 的权限列表和教室汇总不能推断每项权限的范围。
- D44～D46 补权限中文分组、范围类型、前提、角色说明、状态、成员及影响预览。D47/D48 支持逐角色范围。D01 提供管理入口识别与页面所需范围信息。D02 复用按人、动作、教室校验。D28 兼容历史授权并收紧新增。D20/D21 核对授权变化的审计字段和读取边界。
- 补账号搜索、角色成员、可选教室、最终生效权限及来源、旧单项授权和修改影响查询。优先扩展已有接口，按最新清单分配新编号。仅返回必要字段。保留版本检查、重复请求保护和审计。旧客户端省略范围时不得扩大受限权限，必要时拒绝并提示更新。
- D SQLite 使用 database/migrations 下新增的版本脚本。角色补说明、状态和保护标记，账号角色分配增加逐角色范围，保持账号分配版本统一。已有角色沿用原范围，直接授权、账号、会话、审计和业务数据保留。旧粗权限拆分须逐项验证升级前后实际能力等价，不给旧授权附加新业务能力。预置角色不得覆盖同名自定义角色。
- 不重写共享迁移。实施时检查最新 main 的迁移清单、契约和 M3 新功能。验证空库、升级、重复执行、失败修复和旧版代码识别新库。其他模块只通过 D 公开 HTTP 接口使用授权。
- M2 主要负责 D 身份权限。M1 核对座位业务、教室配置、范围与签到码。M2 核对整室审批。M3 核对维修、资源更正和公共审计。权限体系改动共同评审，涉及重大决策按仓库流程记录 ADR。

## 六次对话任务

进度见文末。每次复制对应行的任务说明即可。按顺序核对之前阶段的实际产物，完成后在本文追加对应阶段的实现位置、验证结果、遗留项及评审状态。

| 阶段 | 依赖 | 可复制的任务说明 |
| --- | --- | --- |
| RBAC-01 | D-ID | 执行 docs/tasks/D-ID-RBAC.md 第 1 次。核对最新 main、现有权限与所有调用方，完成权限映射、接口契约、兼容和数据迁移方案。按评审结果同步需求、契约、CURRENT、CHANGELOG 和必要 ADR，落实版本脚本及升级测试。 |
| RBAC-02 | 01 | 执行 docs/tasks/D-ID-RBAC.md 第 2 次。实现 D 的角色、成员、账号搜索、逐角色教室范围、授权来源、历史授权处理、停用和有效权限计算。验证管理员保护、版本冲突、重复保存、旧库和多角色。 |
| RBAC-03 | 02 | 执行 docs/tasks/D-ID-RBAC.md 第 3 次。按权限映射核对并补齐 M1、M2、M3、D 的列表、详情、写操作和服务调用校验。验证越权、撤权、本人归属、跨教室、审批隔离和维修职责。 |
| RBAC-04 | 02、03 | 执行 docs/tasks/D-ID-RBAC.md 第 4 次。实现统一管理入口、账号管理、角色管理、成员、权限目录和有效权限页面。支持移动端、搜索分页、范围勾选、受保护项、错误提示与真实接口操作。 |
| RBAC-05 | 03、04 | 执行 docs/tasks/D-ID-RBAC.md 第 5 次。完成登录中权限刷新、影响预览与确认、变更记录页面及审计联动。进入板块、窗口恢复焦点、收到拒绝时刷新权限，撤权保留登录。核对审计隐私和失败恢复。 |
| RBAC-06 | 01～05 | 执行 docs/tasks/D-ID-RBAC.md 第 6 次。用合成账号完成 202 交接、编辑角色、跨模块权限、停用与恢复、多来源撤销全流程。完成真实浏览器、HTTP、SQLite、完整回归、演示说明和验收证据。 |

每次遵守根 AGENTS.md，先核对分支、工作区、main、需求与契约，报告影响及修改范围。按任务执行 Ruff、pytest、隔离 SQLite 与真实 HTTP，页面变更再跑前端构建、自动化和浏览器。记录实际通过、失败、未执行及原因，给出 Summary 和 Description。提交、推送和 PR 按当次授权执行，人工审核和合并按仓库规则执行。

## 202 教室最终验收

1. 用合成学生提交两条合规的 202 申请，另备 203 申请。使用预置角色，另以不同名称创建自定义一级审批角色验证新建流程。避免同名或重复授权干扰结果。
2. 给张老师分配仅限 202 的一级审批角色。王老师尚无此权限。张老师处理第一条，第二条待交接。两人都不能审批 203。
3. 编辑一级审批角色，增加 A11、A12。检查受影响成员预览。张老师原登录可以查看 202 预约情况，不能因此查看 203。再给张老师分配 203 教室管理员，验证能管理 203，不能停用 202 或审批 203。
4. 核清旧授权。先撤张老师的 202 一级审批，再授王老师同一角色仅限 202。张老师旧页面提交被拒，能继续管理 203。王老师无需重新登录即可处理交接前第二条待办，不能二审。第一条仍显示张老师的历史决定。
5. 检查本人自审、同人两级、无权账号直访和直接请求被拒。另测停用影响所有成员、重新启用恢复范围、重复来源撤销后保留的权限。核对每次变更记录，确认页面展示与后端决定一致。

## RBAC-01 实施记录

基于 main 68fb7ae。开发者在对话中答复“已确认，直接执行”。该阶段已通过 PR #80 合入 main（94ebeb4）。沿用 D 的 HTTP 边界、数据所有权和 SQLite 迁移方式，未引入新的部署或架构决策。

### 权限和调用方映射

下表与上方 65 项逐一对应。现有动作码和服务绑定继续有效。目标细分码在 RBAC-02 进入目录，RBAC-03 逐项接入并同步调用方，切换前禁止用一个细项反向授予整个旧权限组。受保护项目由系统判定。旧码保留原判断及原业务条件，禁止简单按角色名称猜测映射。

| 设计项 | 当前来源和检查点 | 按表中编号顺序的目标能力 |
| --- | --- | --- |
| A01～A10 | 学生身份、M1_RESERVE、M1_CHECK_IN、本人归属。M101～M110、M112 | 学生基础项沿用现有检查，不开放普通角色勾选 |
| A11～A13 | M1_REPORT_READ，M113 教室、座位、必要字段 | M1_ROOM_REPORT、M1_SEAT_REPORT、M1_REPORT_DETAIL |
| A14 | M106 违约关联详情 | M1_VIOLATION_READ |
| B01～B05 | D04、D43、D42、D56（D30 限服务），原 ROOM_MANAGE | ROOM_CONFIG_READ、ROOM_WINDOW_EDIT、ROOM_ENABLE、ROOM_DISABLE、ROOM_STOP_READ |
| B06～B08 | D40 公开规则，D41 旧 ROOM_MANAGE 须覆盖全部教室，D17 | 保留公开查看、ROOM_POLICY_EDIT、ROOM_CODE_DISPLAY。禁止把局部管理自动升级成全局规则修改 |
| C01～C04 | M201～M206，M2_APPLY 和本人 | M2_ROOM_READ、M2_SUBMIT、本人查看、M2_WITHDRAW |
| C05～C10 | M207/M208、D49，原 M2_APPROVE_L1/L2 | 每级分别 M2_REVIEW_L1_READ、M2_REVIEW_L1_APPROVE、M2_REVIEW_L1_REJECT，二级用 L2。同步审批学号查询、D20 操作绑定及两级隔离 |
| C11 | M205、审核查询 | M2_AUDIT_READ |
| 修01～04 | M301～M304、M308、M316，M3_REPORT 和本人 | M3_REPORT、本人查看、M3_CANCEL_OWN、M3_EVALUATE_OWN |
| 修05～09 | M305～M307、M309，M3_DISPATCH | M3_DISPATCH_READ、M3_ASSESS、M3_ASSIGN、M3_REASSIGN、M3_REJECT |
| 修10～13 | D29、M305、M310～M312，M3_WORK | M3_WORK_READ、M3_START、M3_PROGRESS、M3_FINISH，保留任务归属和维修人资格核查 |
| 修14～16 | M305、M313，M3_ACCEPT | M3_ACCEPT_READ、M3_ACCEPT_PASS、M3_ACCEPT_RETURN |
| 修17～19 | M314、M315、M317、M321，M3_RESOURCE_CONTROL | M3_STOP、M3_RESTORE、M3_PLAN。D50/D51 沿用计划开关。M318 只允许有权核实该操作的人读取 |
| 修20 | M319 由调度发起，M320 由独立验收人核实 | M3_CORRECTION_REQUEST 与 M3_CORRECTION_REVIEW 分开。资源管理员模板不自动取得两项，原职责分离优先 |
| E01～E09、E12 | D44～D48、D52～D55、D57、D58 | 身份管理员专用。创建和编辑共用 D46，成员调整共用 D48。E12 只看权限变更，RBAC-05 需单独限定读取路径 |
| E10、E11 | D39、D21 | 沿用身份管理员、D_AUDIT_READ 独立授权 |

权限切换涉及 D 的 identity、config_api、audit_api、D29 维修人目录与 D49 学号查询，M1 预约管理、M2 审批、M3 工单和前端 session、导航、各工作台。D02 继续校验模块前缀和签名。D28 仍被 tests/course_demo.py、各模块 HTTP 测试、D 的配置、签到码、占用与维修测试调用。先迁移正常授权场景到 D46/D48，保留旧授权回归，再限制 D28。禁止把旧单项授权叠加成额外角色。

### 数据升级与验收

- [第 11 版迁移](../../database/migrations/d_011_role_scopes.sql)在原表加角色说明、启用、保护标记和分配范围。保持角色编号列表、版本、会话和历史。旧角色按 ALL 回填。缺失角色或重复引用会回滚整个升级。空分配保持为空。只显式迁移隔离开发库，升级和失败处理见[根说明](../../README.md#rbac-01-开发库升级)。
- [D48 示例](../../contracts/examples/19-rbac-scope.json)与[契约](../../contracts/conventions.md#rbac-01-角色范围升级)约定范围、冲突和兼容。D01 返回按动作划分的教室，D47/D48 已接入范围读写。D02 及原有权限检查读取相同结果。新管理查询 D52～D55 和模板、角色启停写入留给 RBAC-02。
- 在仓库根目录运行 `uv run --locked pytest -q tests/test_rbac_upgrade.py tests/test_foundation.py backend/modules/d/tests/test_identity.py tests/test_d_audit_http.py`。Windows 默认临时目录不可用时追加 `--basetemp "tmp/rbac-$([guid]::NewGuid())"`。运行 `uv run --locked --with jsonschema --with openapi-spec-validator python contracts/tools/validate_contracts.py` 检查契约和示例。
- [真实网络测试](../../tests/test_rbac_upgrade.py)按 202 一级审批和 203 管理分别授权，检查 D47、D01、D02，模拟旧页面覆盖与重复保存，再撤销一级审批，用原登录复查。王老师原登录可接手 202 的 D 权限检查且无权审批 203。真实 M2 待办和页面交接由 RBAC-06 验收。
- 本地 `uv run --locked pytest -q --tb=short` 使用独立临时目录，收集时 251 项全部通过，1 条 TestClient 弃用提示。随后扩展空分配、重复角色及王老师交接，单独复跑 tests/test_rbac_upgrade.py 共 5 项通过。Ruff 检查及 187 个文件的格式检查通过。契约校验覆盖 4 份 OpenAPI、95 项操作及 78 组示例。仅后端及文档变更，前端和 GitHub CI 待后续验证。

## RBAC-02 实施记录

基于 origin/main 94ebeb4，分支 feat/RBAC-02-role-management，已通过 #81 合入。沿用 RBAC-01 的正式路径、字段、数据所有权和部署方式，无新公共接口或表结构。M2 负责 D 身份服务，M1、M2、M3 复核范围和旧权限兼容，M3 同时核对启停审计。

- [第 12 版迁移](../../database/migrations/d_012_role_templates.sql)只加 17 个模板。旧编号冲突给新模板另取编号，同名给新模板加「预置」，不覆盖旧角色、成员、会话或授权。升级库按 D45 的实际编号操作。学生和最高管理员的成员由账号身份确定，D53 显示只读模板版本，D47/D48 仅管理显式分配。禁止自授权，也禁止编辑最高管理员历史持有的业务角色以间接提权。
- [D44 目录](../../backend/modules/d/role_catalog.py)列出分组、适用范围、依赖和关联角色。65 项设计中修20拆成申请、复核两项，另保留旧动作组。D46 校验前提，不自动代选。D45 搜索角色，D52 先按姓名或账号及同一份角色范围过滤再分页，D53 查成员，D55 过滤适用教室，报修保留停用教室。见[管理查询](../../backend/modules/d/role_queries.py)和[HTTP 入口](../../backend/modules/d/identity_api.py)。
- [D01、D02、D54](../../backend/modules/d/identity.py)共用授权计算。每项动作分别合并有效来源，D54 另列历史单项及其版本。D40 公开读取由系统提供，D39 仍仅身份管理员操作。全局时长修改不能按指定教室分配。停用只移除该角色贡献，不清成员。成员添加、移除、调整范围时同步更新对应角色版本，D46 保存前重读 D45，409 时重新核实成员。D48 仍使用账号分配版本。两次保存之间没有跨账号锁定。
- D28 只接受原有动作，保留旧调用方兼容，包括原来的新增和调整。新授权使用角色。细项不会反向授予整个旧动作组。M1/M2/M3 和 D 业务入口逐项接入属于 RBAC-03。页面、影响预览确认、变更记录查询和完整交接分属 RBAC-04～06。本阶段只验证 D 的权限结果。
- [真实网络测试](../../tests/test_rbac_management.py)含模板与旧编号冲突、管理员保护、多来源撤销、停用后原登录、重复提交、分页、范围、错误版本及审计失败回滚。运行 `uv run --locked pytest -v tests/test_rbac_management.py tests/test_rbac_upgrade.py --basetemp "tmp/rbac02-$([guid]::NewGuid())"`。仅使用隔离 SQLite 和本机 HTTP。

### 本地验证结果

- 首轮回归发现 D29 缺少分页函数引用，导致维修人目录和 6 项 M3 派单联调失败。恢复引用后执行 `uv run --locked pytest -q --tb=short --basetemp "tmp/rbac02-final-$([guid]::NewGuid())"`，259 项全部通过（含新增的 6 项），耗时 519.83 秒。仅有一条 Starlette TestClient 弃用提示。
- `uv run --locked ruff check .` 和 `uv run --locked ruff format --check .` 通过，190 个文件格式正确。按 RBAC-01 的契约命令验证 4 份 OpenAPI、95 个操作、78 组示例。另用真实 D 和隔离库，比对 D44～D48、D52～D55 的 9 份成功响应与公共字段定义，均通过。
- 本机单独启动 D，用随机密码自动准备账号并执行下方 PowerShell 请求，未手工输入密码。迁移先 12 后 0，停用后原登录仅保留 203 教室管理，恢复后可见 202 一级审批。普通账号查询用户返回 403，旧版本保存返回 409。未修改前端，未运行浏览器和前端构建。GitHub CI 和人工评审待 PR。

### Windows PowerShell 手动验收

在仓库根目录打开两个新终端。下面使用随机命名的独立库和本机 18002 端口。确认端口空闲，任一步失败先停下检查。只用合成账号，在提示时输入临时密码。已有开发库请使用根 README 的升级步骤，勿在共享库执行此例。

终端一，创建隔离数据并启动 D。首次迁移应新增 12 版，第二次 0 版。

```powershell
$env:CAMPUS_ENV = 'test'
$env:D_DB_PATH = "tmp/rbac02-$([guid]::NewGuid())/d.sqlite3"
$env:D_HOST = '127.0.0.1'
$env:D_PORT = '18002'
uv run --locked python -m database.migrate
uv run --locked python -m database.migrate
uv run --locked python -m database.seed_demo
uv run --locked python -m backend.modules.d.provision --account operator --name "身份管理员" --email operator@example.test --identity-admin
uv run --locked python -m backend.modules.d.provision --account zhang --name "张老师" --email zhang@example.test
uv run --locked python -m backend.runtime d
```

终端二，登录并查目录。用刚才输入的两个密码，别把登录响应或请求头贴到 PR。

```powershell
$base = 'http://127.0.0.1:18002/api/v1/d'
function Get-RbacHeaders($account) {
    $credential = Get-Credential -UserName $account -Message "输入 $account 的临时密码"
    $body = @{account=$account;password=$credential.GetNetworkCredential().Password} | ConvertTo-Json
    $login = Invoke-RestMethod "$base/sessions" -Method Post -ContentType 'application/json' -Headers @{'Idempotency-Key'=[guid]::NewGuid().ToString()} -Body ([Text.Encoding]::UTF8.GetBytes($body))
    return @{Authorization="Bearer $($login.accessToken)"}
}
$admin = Get-RbacHeaders operator
$teacher = Get-RbacHeaders zhang
(Invoke-RestMethod "$base/roles?size=100" -Headers $admin).items | Format-Table roleId,name,enabled,protected,memberCount
(Invoke-RestMethod "$base/permissions" -Headers $admin).items | Where-Object permission -like 'M2_REVIEW_L1*'
(Invoke-RestMethod "$base/role-scope-rooms?roleId=preset.review-l1" -Headers $admin).items.roomId
$uid = (Invoke-RestMethod "$base/users?keyword=zhang" -Headers $admin).items[0].userId
```

应看到 17 个角色，学生和最高管理员受保护。一级审批仅有 202、203、301、302、303 可选。接下来只对新建的张老师账号授权。

```powershell
function Set-RbacValue($path, $payload) {
    $json = $payload | ConvertTo-Json -Depth 8
    $headers = $admin + @{'Idempotency-Key'=[guid]::NewGuid().ToString()}
    Invoke-RestMethod "$base/$path" -Headers $headers -Method Put -ContentType 'application/json' -Body ([Text.Encoding]::UTF8.GetBytes($json))
}
$assignment = @{
    subjectId=$uid; expectedVersion=0; reason='课程验收'
    roleIds=@('preset.review-l1','preset.rooms')
    roleScopes=@(
        @{roleId='preset.review-l1';scope='SELECTED';roomIds=@('202')}
        @{roleId='preset.rooms';scope='SELECTED';roomIds=@('203')}
    )
}
Set-RbacValue "users/$uid/roles" $assignment
(Invoke-RestMethod "$base/roles/preset.review-l1/members" -Headers $admin).items | ConvertTo-Json -Depth 6
(Invoke-RestMethod "$base/users/$uid/effective-access" -Headers $admin).sources | Format-Table permission,sourceId,roomIds
function Set-ReviewEnabled([bool]$enabled) {
    $role = (Invoke-RestMethod "$base/roles?keyword=preset.review-l1" -Headers $admin).items[0]
    Set-RbacValue "roles/$($role.roleId)" @{
        expectedVersion=$role.version; name=$role.name; permissions=$role.permissions
        enabled=$enabled; reason='核对角色状态'
    }
}
Set-ReviewEnabled $false
(Invoke-RestMethod "$base/context" -Headers $teacher).permissionRooms
Set-ReviewEnabled $true
(Invoke-RestMethod "$base/context" -Headers $teacher).permissionRooms
```

成功请求均为 200。停用后张老师只保留 203 管理动作。启用后原登录重新看到 202 一级审批动作，203 没有审批权。最后可分别运行以下两行，预期出现 403 和 409。若首次授权就出现 409，请先核实是否复用了旧库，不要盲目改版本覆盖。401 时重新登录。结束后在终端一按 Ctrl+C 停止服务并关闭两个终端。

```powershell
Invoke-RestMethod "$base/users" -Headers $teacher
Set-RbacValue "users/$uid/roles" $assignment
```

## RBAC-03 实施记录

基于 main e0a6673，分支 feat/RBAC-03-action-checks。开发者确认相关负责人同意 D56 管理摘要、M106 只读详情、M2 撤权后仍可按原条件撤销本人申请和 D49 分级待办查看。D 身份权限由 M2 负责，D56 由 M1 负责，D20 由 M3 负责。已通过 PR #82 合入 main（0c33863）。

- D 复用原角色与权限来源。全局时长、开放时间、启用、停用、进度独立检查。D04 仍允许在原访问范围查看教室基本资料。D56 仅返回教室编号、协调编号和进度。D30 不向管理员开放。D07、限制服务、D20、D29、D49 同步核实相应细项或旧授权。
- M1 把教室查询、座位查询、详情分开。查看不意味着可以代学生取消。本人取消和提前结束在写入前复查授权。
- M2 按教室和级别区分查看、通过、驳回。原登录下先撤再授，交接前的待办可由新审批人处理。仅查看不能作决定，不能自审或连审两级。学号只随符合条件的待办或本人已处理记录提供。
- M3 区分派单和改派、维修归属、验收通过和退回、停用和恢复、计划及纠错。仅有 102 维修权，即使另有 101 展码权也看不到 101 的维修任务。只读人员不能被派单。旧 D28 报修与自定义角色区别见[兼容说明](../../contracts/conventions.md#rbac-03-业务检查)。
- 不新增表、服务或依赖。未修改前端，角色管理、页面权限提示及完整 202 交接演示仍属 RBAC-04～06。下列测试只验证后端。

### RBAC-03 验证证据

- `uv run --locked ruff check .` 和 `uv run --locked ruff format --check .` 通过，191 个文件格式正确。
- 全量 `uv run --locked pytest -q --tb=short` 通过 263 项，耗时 777.38 秒。保留 1 条 Starlette 测试客户端弃用警告。该轮在最后收紧 D29 可派人员条件前启动，最后改动另做下列专项回归。
- 加强 202 交接、错误进度编号和只读维修人员拒派断言后，执行 `uv run --locked pytest -q tests/test_rbac_actions.py backend/modules/d/tests/test_identity.py backend/modules/m3/tests/test_dispatch.py`，20 项通过。通过 D46、D48 改变实际角色和教室后重复请求，验证拒绝后恢复授权可以继续操作。测试使用独立临时目录。
- 另用测试库初始化 12 版，使用临时账号和独立 D 进程，PowerShell 请求 203、202、203 的停用进度，依次为 PROCESSING、403、PROCESSING。同一登录未丢失。没有操作共享库或生产库。
- 接口检查使用 `uv run --locked --with jsonschema --with openapi-spec-validator python contracts/tools/validate_contracts.py`。通过 4 份 OpenAPI、96 个操作、79 组示例和 730 条本地文档链接检查。

### RBAC-03 手动验收

在仓库根目录用 PowerShell 执行本文件 RBAC-02 的两个终端步骤。使用新的隔离库，运行到 `Set-ReviewEnabled $true` 并查询张老师的权限为止，保留两个终端。张老师在 202 只能一级审批，在 203 管理教室。继续在终端二运行以下命令。

```powershell
$room = Invoke-RestMethod "$base/rooms/203" -Headers $teacher
$headers = $teacher + @{'Idempotency-Key'=[guid]::NewGuid().ToString()}
$body = @{disabled=$true;reason='RBAC-03';expectedVersion=$room.version} | ConvertTo-Json
$stop = Invoke-RestMethod "$base/rooms/203/status" -Method Put -Headers $headers -ContentType 'application/json' -Body $body
Invoke-RestMethod "$base/rooms/203/stop-progress/$($stop.coordinationId)" -Headers $teacher
Invoke-RestMethod "$base/rooms/202/stop-progress/$($stop.coordinationId)" -Headers $teacher
```

203 返回 200，仅三项。单独运行 D 时未收到 M1 和 M2 两份完成回执，预期 PROCESSING。最后一条应报 403。再查 203 应仍成功，不需要重新登录。若停用报 409，检查是否复用了旧测试库或版本已经变化。完成后停止隔离 D。

单独核验跨模块流程可执行以下命令。测试自动创建隔离 SQLite 库、启动四个服务、创建临时账号并通过 HTTP 登录。无需输入真实凭据。

```powershell
uv run --locked pytest -v tests/test_rbac_actions.py --basetemp "tmp/rbac03-$([guid]::NewGuid())"
```

[专项测试](../../tests/test_rbac_actions.py)中 first 和 reviewer 分别模拟张老师和王老师。检查一级交接、另一人二审、成功后撤销本人申请。其余三项检查 M1 预约和 D56 两份回执齐全后变为 COMPLETED、M3 维修及安全恢复、教室开放时间与全局时长分离。

## RBAC-04 实施记录

基于远端 main 0c33863（#82），分支 feat/RBAC-04-permission-management，已通过 #83 合入 main。复用统一登录和 D01 管理员标记。仅最高管理员显示入口，D 仍独立检查每次读写。[页面](../../frontend/src/rbac/PermissionAdmin.vue)调用 D44～D48、D52～D55 和 D28。D52 分页查账号，D47 补每人各角色的范围，首次未分配按版本 0 处理。D55 返回适用教室，D54 解释当前已保存的权限来源。历史授权仅可缩减或撤销。没有新增接口、迁移、依赖或业务规则。

- 账号列表每页 6 人，角色和成员每页 8 项。角色和教室选项读完所有页，目录按中文名称、编号和模块筛选。新角色由页面生成唯一编号。更改角色会影响所有成员。停用保留成员和分配范围。
- [前端自动测试](../../frontend/tests/rbac.test.ts)覆盖入口保护、前提、角色范围、来源、旧授权、分页、重复点击及重试。frontend 下 `npm test` 85 项通过，`npm run build` 通过。根目录 `uv run --locked ruff check .`、`uv run --locked ruff format --check .` 及 `uv run --locked pytest -q tests/test_rbac_management.py tests/test_rbac_upgrade.py tests/test_rbac_actions.py` 通过，后端 15 项，使用独立临时目录。未改后端，未重跑全库。
- 本地 Edge 无头浏览器通过 Vite 连接真实 D 和临时 SQLite。桌面检查受保护角色、新建、补选前提、禁止选 101、空范围报错、授予 202、编辑和启停。两个窗口先后保存同一账号，后一次 409，保留原因。390×844 检查范围增减、移除、撤销历史直接授权、从成员入口给王老师分配 202、按 203 筛选为空、目录搜索及页面宽度。普通工作人员直访被拒，仍保留登录。浏览器工具临时运行，不加入项目依赖。
- 本阶段只核对管理页面的交接。业务导航自动刷新、完整影响预览与确认、变更记录在 RBAC-05，完整跨业务演示在 RBAC-06。刷新数据将重新读取服务器状态，请先记下需保留的修改。D28 旧客户端兼容能力未变。

### RBAC-04 手动验收

在仓库根目录打开两个 PowerShell 终端。终端一创建独立测试库，分别输入临时密码。请勿使用共享环境或真实个人资料。

```powershell
$env:CAMPUS_ENV = 'test'
$env:D_DB_PATH = "tmp/rbac04-$([guid]::NewGuid())/d.sqlite3"
$env:D_HOST = '127.0.0.1'
$env:D_PORT = '18074'
uv run --locked python -m database.migrate
uv run --locked python -m database.seed_demo
uv run --locked python -m backend.modules.d.provision --account operator --name "最高管理员" --email operator@example.test --identity-admin
uv run --locked python -m backend.modules.d.provision --account zhang --name "张老师" --email zhang@example.test
uv run --locked python -m backend.modules.d.provision --account wang --name "王老师" --email wang@example.test
uv run --locked python -m backend.runtime d
```

终端二使用 Node.js 22.13 或更高版本，首次使用先安装锁定依赖。

```powershell
Set-Location frontend
npm ci
$env:CAMPUS_D_URL = 'http://127.0.0.1:18074'
npm run dev -- --host 127.0.0.1 --port 15174 --strictPort
```

1. 打开 http://127.0.0.1:15174/#/permissions ，用 operator 登录。默认进入账号管理。查看本人不能给自己加角色。角色管理中学生、最高管理员只能查看。
2. 新建「课程审批」，只勾选「一级通过」，按提示补选「查看一级待办」。填原因并保存。搜索该角色，编辑加上「一级驳回」。
3. 在账号管理查 zhang，点管理，选择课程审批并点添加角色。101 不适用，指定教室留空不能保存。只选 202，填原因保存。展开有效权限中的查看一级待办，确认来源为课程审批且范围只有 202。
4. 在角色管理停用该角色，成员仍有张老师，账号的有效权限中该来源消失。重新启用后恢复。成员中点调整或移除，移除张老师的该角色并保存。回到成员，添加 wang，只选 202 并保存。按角色和 202 筛选应只有王老师，换 203 应为空。
5. 两个窗口分别登录 operator 并打开同一账号。一个先保存，另一个用旧版本提交应提示刷新核对，不覆盖前一次保存。切换到 zhang 直访同一路径，显示「没有访问权限」，账号仍在。手机宽度用返回列表切换账号。
6. 查看历史授权需已有旧授权的隔离数据。新测试库默认没有，页面不提供新增直接授权。上述步骤只运行 D 和前端，不用于演示其他业务服务。验收后两个终端分别按 Ctrl+C 停止。

## RBAC-05 实施记录

基于远端 main 0c3db83（PR #83），分支 feat/RBAC-05-access-review。项目开发者在本次对话确认相关负责人同意 D57、D58 及原写入接口的可选预览校验值。D 身份由 M2 负责，M3 复核审计隐私，M1、M2、M3 核对各自页面。已通过 PR #84 合入 main。

- 进入板块、窗口重新获得焦点或业务请求被拒时，核对原登录的权限。仅权限变化时更新工作区。D 不可用时提示重试，不主动退出。后端始终独立核权。没有定时轮询，停留在同一窗口不操作时不保证立即更新。
- 管理页面先通过 D58 试算，显示前后设置、涉及成员、增加、失去和仍保留的权限及教室。返回修改不会保存。D28 缩减旧授权、D46 编辑角色和 D48 分配账号在确认时重新核对，旧预览失效返回 409。预览在独立事务中回滚试算，大角色会占用更长的 SQLite 写入时间。
- D57 读取原有身份变更表，只列已提交的角色、分配、直接授权。公共审计沿用原保存事务，写审计失败则整次撤回。身份管理员不会自动获得 D21 权限。按账号查直接调整，角色定义变动请查角色设置。历史名称按分配时的版本展示。没有增加业务表或迁移。
- [接口与兼容](../../contracts/conventions.md#rbac-05-预览与变更记录) · [权限变更页面](../../frontend/src/rbac/Changes.vue) · [后端回归](../../tests/test_rbac_management.py)。完整跨业务课程演示仍属 RBAC-06。

### RBAC-05 手动验收

1. 使用上方 [RBAC-04 两个终端的命令](#rbac-04-手动验收)创建新隔离库并启动 D 和前端。普通窗口打开 http://127.0.0.1:15174/#/permissions 登录 operator。另开 InPrivate 窗口访问 http://127.0.0.1:15174/#/seats 登录 zhang。使用各自创建时的密码。
2. 管理员新建「课程审批」，勾选一级通过、查看一级待办及查看教室预约情况。填写原因，保存后先检查预览，点返回修改，确认没有新记录，再保存并确认。所有保存均需在预览中点击确认保存。
3. 查张老师，给该角色指定 202。核对预览只增加 202 的相应权限。确认后切回张老师窗口，查看教室预约管理入口及教室选项。无需重新登录。只启动 D 可检查导航，实际查预约数据还需要 M1。
4. 管理员停用角色，预览应包含张老师和即将失去的权限。切回张老师窗口，入口消失，仍显示 zhang。恢复角色后重试。若存在其他相同授权，应以仍保留项为准。
5. 两个管理员窗口打开同一账号。第一个预览后暂不确认，第二个先提交另一项修改。第一个再确认应提示刷新核对，旧草稿保留，不能覆盖第二个窗口的保存。
6. 先撤张老师的角色，再给王老师分配 202。打开「变更记录」，按角色分配、王老师和北京时间日期搜索，展开核对操作者、范围和原因。账号详情的同名页仅查看该账号。普通工作人员直访权限管理显示没有访问权限。两次交接分别保存，第二次失败需检查第一步再处理。
7. 浏览器网络面板切到离线，重新聚焦后应提示刷新失败。恢复网络并重试，登录不丢失。若保存时断网，重新读取实际分配及变更记录核对结果，避免重复操作。

### RBAC-05 验证证据

- 根目录 `uv run --locked ruff check .`、`uv run --locked ruff format --check .` 通过。执行 `uv run --locked pytest -q tests/test_rbac_management.py tests/test_rbac_upgrade.py tests/test_rbac_actions.py tests/test_d_audit_http.py backend/modules/d/tests/test_identity.py backend/modules/m3/tests/test_audit.py`，隔离临时目录 33 项通过，1 条已有 Starlette 弃用警告。包含真实 SQLite 和 HTTP、并发过期、重复请求、隐私、历史角色更名和注入审计失败后回滚。
- frontend 下 `npm test` 87 项通过，`npm run build` 通过。真实 Edge 无头浏览器、Vite 和临时 D 测试库验证两个身份、预览取消与确认、旧版本 409、旧授权撤销、202 交接、手机 390×844 记录筛选。模拟焦点事件与拦截一次权限查询，验证获得和失去入口、重试成功、拒绝访问保留身份。浏览器检查仅启动 D 和前端，未逐项执行所有业务操作。未运行全部后端测试或 GitHub CI。

## RBAC-06 手动验收

基于 main 47dcff8（#84），分支 feat/RBAC-06-course-acceptance，待非作者人工验收。复用四个服务、已有迁移和合成账号，只新增[交接演示入口](../../tests/rbac_demo.py)和[跨模块回归](../../tests/test_rbac_handover.py)。不改业务代码、权限规则、接口、数据库结构或部署方式。

### 启动交接专场

先关闭常规演示，确保本机 8000～8003 和 5173 空闲。需要 uv、项目指定的 Python 3.12 和 Node.js 22.13 以上。两个 PowerShell 窗口都从仓库根目录开始。

窗口一启动 D、M1、M2、M3，保持窗口打开。

```powershell
uv run --locked python -m tests.rbac_demo
```

终端会显示本次随机口令和三条待一级审批的申请。合成学生 learner 已通过真实接口提交三天后 202 的读书会和研讨会、203 的班会。使用实际北京时间，不需要推进演示时钟。专场已撤销通用演示账号 first 的旧一级审批授权。不会修改常规演示或开发库。

窗口二启动前端。已安装锁定版本依赖时可以跳过 npm ci。

```powershell
Set-Location frontend
npm ci
$env:CAMPUS_D_URL = 'http://127.0.0.1:8000'
$env:CAMPUS_M1_URL = 'http://127.0.0.1:8001'
$env:CAMPUS_M2_URL = 'http://127.0.0.1:8002'
$env:CAMPUS_M3_URL = 'http://127.0.0.1:8003'
npm run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

### 现场操作顺序

每个账号使用独立新标签页，直接粘贴网址，避免复制已登录标签页。都用窗口一的口令。每次改动都填写原因，点保存，核对影响后点「确认保存」。

1. operator 打开 [权限管理](http://127.0.0.1:5173/#/permissions)。zhang 和 wang 分别打开[整室申请](http://127.0.0.1:5173/#/room-approval)，此时都应显示「没有访问权限」。两位老师全程保持原登录。
2. operator 在「角色管理」新建「课程审批」，勾选「一级通过」，点「补选所需权限」加上「查看一级待办」。在「账号管理」查询 zhang，点「管理」，选择「课程审批」后点「添加角色」，只选 202，保存分配。切回张老师，进入「审批工作台」，只看到两条 202。打开读书会，意见填「张老师初审」，点「通过」。研讨会仍待一级审批。
3. operator 编辑「课程审批」，加上「查看教室预约情况」「查询座位预约状态」，预览应包含张老师。再为 zhang 添加「教室管理员」，**只在新角色下选 203**。张老师打开「座位预约 → 教室预约管理」，教室只能选 202。先直接查询，再填座位号 15 查询。没有个人预约时列表为空属正常。教室配置只应有 203，整室审批不含 203。
4. 可选演示角色停用。取消「启用角色」并保存，张老师失去来自该角色的查询和审批，203 管理保留。重新启用后 202 权限恢复。张老师回到整室申请，打开研讨会，暂不处理。
5. operator 先移除 zhang 的「课程审批」，保留 203 教室管理员，确认保存。切回张老师通常已刷新为「没有访问权限」。如果旧按钮尚可点击，提交应被拒绝，不能生成审批记录。张老师仍能管理 203，进入故障报修被拒后也无需重新登录。
6. operator 再给 wang 添加「课程审批」，只选 202。两次保存独立，若第二次失败，先查两人有效权限和变更记录，再重试王老师这一步。切回王老师，打开原来的研讨会，填「王老师接手」并通过。王老师不能终审，无权审批 203。
7. final 登录整室申请，逐条核对一级审批意见并通过二审。若提示受理，点「查询操作进度」直到结果确认。learner 在「我的申请」打开两条 202 记录，各有两级决定，203 仍待一级审批。意见由人填写，页面不自动显示审批人姓名。自动测试另核对后台保存的两级审批人编号。
8. operator 在「变更记录」按 zhang、wang 分别查询，展开记录核对原因和前后范围。清空账号条件可查角色编辑。附加验证可在终审后给张老师同时分配「课程审批」和预置「一级审批员」，均选 202。移除前者后仍可查看一级待办，但失去 202 预约查询。再移除后者才失去审批权限。待办为空时可对照「有效权限」查看来源。

若页面未更新，切回窗口或切换板块触发核对。遇到刷新失败先确认四服务仍在运行，点「重试」。如端口冲突，先检查是否仍在运行另一场演示。演示结束在窗口二按 Ctrl+C，在窗口一按回车释放服务和临时库。重演时重新启动并使用新的口令。

### RBAC-06 验证证据

- Windows 本机运行 `uv run --locked python -m tests.rbac_demo`，验证固定端口、三个 PENDING_L1 申请和回车退出。自动化使用随机回环端口与隔离 SQLite，未接触共享库。
- `uv run --locked pytest -q tests/test_rbac_handover.py` 通过。D 预览成员与保存、变更记录顺序，M1 跨室拒绝及终审后 20215 两段整室占用，M2 旧请求 403、同一人兼有两级角色仍不能复审本人初审的申请、历史审批人编号，M3 调度员可读而张老师被拒。独立验证停用恢复和两个角色重复授权逐一撤销。本人申请自审另见[业务权限测试](../../tests/test_rbac_actions.py)。
- 本机真实 Edge 无头浏览器通过 Vite 连接四服务。五个独立登录窗口，自动触发窗口焦点事件。验证创建角色、范围、预览、编辑、202 教室及 15 号座位查询、停用恢复、撤权后旧按钮提交 403、保留 203 配置入口、拒绝报修、王老师接手、变更记录筛选、两次终审及学生查看两级意见。脚本在本机临时运行，仓库保留上述手动步骤和 HTTP 自动测试。
- `uv run --locked ruff check .` 和 `uv run --locked ruff format --check .` 通过。frontend 下 `npm test` 87 项通过，`npm run build` 通过。未在 GitHub 运行本分支 CI，未代替组内人工审核。
- 全量 `uv run --locked pytest -q --tb=short`（指定独立临时目录）267 项通过，耗时 797.83 秒，1 条已有 Starlette 测试客户端弃用警告。全量启动后完善了交接专场和断言，最终版另跑交接测试通过。契约工具验证 4 份 OpenAPI、98 个操作、81 组示例和 755 个本地链接通过。
