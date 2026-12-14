# 统一运行配置与启动

本目录只提供技术启动工具，不访问其他模块内部业务代码或数据库。先按[INIT-003](../../docs/tasks/INIT-003-common-foundation.md)显式迁移及初始化D。

```text
uv run --locked python -m backend.runtime d --env-file .env.development
uv run --locked python -m backend.runtime m1 --env-file .env.development
uv run --locked python -m backend.runtime m2 --env-file .env.development
uv run --locked python -m backend.runtime m3 --env-file .env.development
```

各占一个终端、Ctrl+C停止。默认监听127.0.0.1，端口8000/8001/8002/8003。复制根.env.example为.env.development；--env-file显式读取，普通KEY=value、整行注释、可选成对引号，不支持变量替换或shell命令。进程环境优先，不自动扫描.env。相对数据库路径从仓库根解析。

| 变量 | 用途 |
| --- | --- |
| CAMPUS_ENV | 必填development/test/production，不从文件名猜环境 |
| D_DB_PATH | 必填D独立持久文件，不得为目录/内存库/与其他模块同路径 |
| M1_DB_PATH | M1 独立 SQLite 文件，按 [M1-CORE](../../docs/tasks/M1-CORE.md) 显式迁移 |
| M2_DB_PATH | M2独立SQLite文件，按 [M2-FLOW](../../docs/tasks/M2-FLOW.md) 显式创建 |
| M3_DB_PATH | 保留原默认tmp/m3/db.sqlite3和实现 |
| D_HOST/D_PORT等 | 各模块监听配置 |
| D_BASE_URL等 | 调用地址，HTTP/HTTPS且不能内嵌账号密码 |
| M3_D_BASE_URL | 原变量优先；与其他调用地址同样检查HTTP/HTTPS、端口格式、禁止内嵌凭据/查询参数/片段。未设置时由D_BASE_URL补地址，不补令牌或假身份，不修改M3业务实现 |

启动验证配置，不自动改库、导入或发邮件。D /health仅进程，/ready仅数据库迁移；原模块健康语义不变，M3缺认证接入时业务不因本工具而可用。旧直接uvicorn入口仍保留。

测试用CAMPUS_ENV=test和专用临时路径，不用开发数据库。生产配置独立，SQLite在本地持久磁盘，不放多机共享盘；本期迁移/演示命令拒绝production，生产维护另授权。示例不含真实凭据，日志不输出敏感配置。
