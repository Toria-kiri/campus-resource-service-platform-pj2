# INIT-003：共同基础建设

日期2026-12-08；基于本地main `9efd180`，分支feat/INIT-003-common-foundation。方案经用户确认，AI实现待人工验收，不代填全组审核；不提交/推送/合并/部署，不操作共享或生产库。

## 范围

落实[ADR-0006](../adr/0006-sqlite-foundation-and-runtime.md)：统一SQLite、各模块独立文件，只建立D资料和配置表。保留M3已有代码、六份迁移及路径。新增D网络入口、显式迁移/演示初始化及运行配置。没有实现D03等业务查询，没有假身份权限或永远空闲结果。

## 验收与测试对应

| 验收 | tests/test_foundation.py中的测试 |
| --- | --- |
| 空库、重复跳过、九室450席180标记、保留已有配置、仅D表 | test_migrations_seed_and_preserve_changes |
| 已有版本升级、失败DDL回滚、已应用脚本变化拒绝 | test_existing_version_upgrade_and_failed_ddl_rollback |
| 首次失败不留下半套表/成功版本 | test_initial_migration_failure_leaves_no_partial_tables |
| 非法演示及中途失败整批回滚，恢复后可重试 | test_invalid_demo_and_mid_insert_failure_are_atomic |
| health不等于ready、无自动建库、缺表503 | test_health_ready_and_no_auto_create |
| 缺配置、路径冲突、不输出敏感地址值、显式文件优先级 | test_configuration_failures_and_explicit_file |
| 实际命令执行、重复执行、production拒绝且文件不变 | test_actual_maintenance_commands_and_production_guard |
| 真实回环HTTP、缺库503、迁移后ready、业务未实现404 | test_real_http_entry_and_process_failure |
| 损坏及无法打开数据库明确失败 | test_corrupt_or_unopenable_database |
| 同库并发迁移、外键和时长/开放时段约束 | test_concurrent_migration_and_real_constraints |
| M1/M2/M3通过统一启动器真实HTTP响应、未自动建库 | test_original_modules_start_through_uniform_launcher（3项） |
| 新代码追加已知迁移升级旧库、保留数据，初始化兼容默认新列 | test_new_code_upgrades_old_database_and_seed_handles_new_columns |
| 旧代码拒绝未知新版本，CLI/ready明确提示更新代码且不改文件 | test_unknown_newer_version_rejected_without_changing_database |
| M3_D_BASE_URL非法地址启动前拒绝且不泄露凭据、合法值保留 | test_m3_actual_d_address_is_validated（6项）与test_valid_m3_d_address_is_preserved（2项） |

## 实际运行方式

先在根目录准备README的Python/uv环境，复制.env.example为忽略的.env.development。配置格式及模块启动见[运行说明](../../backend/runtime/README.md)。

```text
uv sync --locked --dev
uv run --locked python -m database.migrate --env-file .env.development
uv run --locked python -m database.seed_demo --env-file .env.development
uv run --locked python -m backend.runtime d --env-file .env.development
```

其他终端以相同方式执行backend.runtime m1/m2/m3。M3需业务数据库时，在该终端设置原M3_DB_PATH，仍执行原`uv run --locked python -m backend.modules.m3.store`；D工具不代跑M3迁移。M1/M2本期不创建数据库文件或表。服务启动不自动迁移/导入；本期维护命令拒绝production。

## 验证结果

2026-12-08实际执行：

```text
.venv/Scripts/python.exe -m pytest tests/test_foundation.py -p no:cacheprovider -q
.venv/Scripts/python.exe -m pytest -p no:cacheprovider -q
.venv/Scripts/ruff.exe check .
.venv/Scripts/ruff.exe format --check .
git diff --check
```

- 首轮新增13项通过，完整后端86项通过（76.83秒）。随后按用户批准修复未知新版本误判、初始化省略列名和M3_D_BASE_URL漏检，基础测试扩展至23项。新版本的完整回归结果见下方补充，不把首轮结果当作修复后的证据。
- 四模块均通过真实回环HTTP启动验证；D未迁移时ready503且不建库，显式迁移/导入后ready200，未实现的D业务路由仍404。
- 用.env.example生成隔离test配置，实际运行迁移→导入→再迁移→再导入，四次命令成功。首次应用1版，再次0版；落库9教室、450座位、180插座。临时测试目录执行后释放，不操作开发/共享/生产库。
- 故障注入使用失败SQL和写入中途SQLite触发器，验证回滚；另将“保留已有时长配置”短暂变异为“覆盖”，对应测试按预期失败（4/1而非3/2），恢复原实现后该测试通过。变异未保留。
- 既有FastAPI/Starlette测试客户端有一条httpx弃用警告，本期不升级依赖。初次pytest缓存目录受本机权限限制，后续统一关闭缓存提供器运行；测试本身不依赖缓存。
- 当前PATH未找到uv，实际使用项目已有.venv执行等价Python模块命令，未修改依赖或锁文件。没有验证全新Ubuntu或远端CI，不能宣称已部署。
- 尝试运行原contracts静态检查器，但其既有临时目录无法导入jsonschema的Draft202012Validator，未取得本期完整OpenAPI校验结果；未为此安装无关业务依赖。D业务OpenAPI未改，新增状态契约由真实HTTP测试覆盖，Markdown本地链接另检查。

测试使用真实隔离SQLite及回环HTTP，不以mock冒充数据库；原M3测试的D替身仅为已有模块回归，不作为真实D联调证据。当前实现待人工审核；未创建PR，未核实或代填相关成员意见。

### 同日缺陷修复与版本原则

用户明确批准：数据库允许后续升级，旧库补执行已知版本并保留数据；未知更新迁移表示代码过旧，迁移/初始化/ready拒绝且提示更新代码，不降级、删库、重建或删记录。初始化SQL显式列名，保持轻量迁移，无ORM/Alembic。本次只新增测试用d_002夹具，不增加正式表或迁移。公共配置校验M3_D_BASE_URL，M3实现保持原样。

修复后23项基础测试通过；分别短暂禁用未知迁移保护、M3_D_BASE_URL校验后，对应回归测试均按预期失败（DID NOT RAISE），恢复原实现后完整后端回归96项通过（81.01秒）。Ruff代码检查和97个Python文件格式检查通过，452个Markdown本地链接及git diff --check通过。变异未保留，M3代码/六份迁移和依赖文件与main一致。仍有原测试客户端一条弃用警告；Ubuntu、远端CI及真实M3→D业务联调未执行，不在本次结论中宣称通过。

## 交接与限制

M2提供D身份，M3提供D邮件审计，本期不接管。M3现有Cookie/CSRF与当前契约差异另协调；D基础ready不表示这些能力就绪。SQLite串行写的业务并发后续单独验证。生产迁移、数据库回退和发布不在本期执行范围；已共享版本用新迁移修复。缩短开放时间影响已有预约的规则仍未决定。
