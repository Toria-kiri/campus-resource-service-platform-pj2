# M2-FLOW 整室申请与审批

依据为 czr 开发前的 `e299041`，与本地记录的 origin/main 一致。实现对应 [M2 规格](../requirements/M2-requirements.md)、[M201～M211](../../contracts/openapi/m2.json)、[ADR-0004](../adr/0004-m2-calendar-booking-window.md)和 M2-T01～T33。D 身份、权限、邮箱和维修资格另见 [D-ID](D-ID.md)。

## 实现与运行

- 整室列表、可用性预检、三至七天申请窗、两级审批与本人撤销、审批和申请历史、超时与自然结束、异步操作和限制回执通过 M2 网络入口提供。M2 独立 SQLite 存业务和恢复记录，教室资料与占用只通过 D 的公开接口获取和操作。
- 先持久保存终审或撤销操作，再以固定请求标识调用 D。终审过截止后查询与清理原来源，确认封存与清除才过期。停用根据 D 可信事件、来源和区间核对，已取消的业务不会随解封复活。审批、超时和取消的邮件与变更审计保留待发送记录，邮件失败不回滚业务。
- 前端入口为“整室申请”，包含学生注册／登录、教室及可用性、申请、本人历史、审批工作台及操作进度。前端使用 D 的显式用户凭据。需要审批的人须先在 D 获得对应教室授权。

```powershell
uv run --locked python -m backend.modules.m2.migrate --env-file .env.development
uv run --locked python -m backend.runtime m2 --env-file .env.development
cd frontend
npm ci
npm run dev
```

M2 迁移仅创建本模块的业务文件，拒绝操作生产及其他模块配置的数据库。重复执行跳过已应用版本。部署测试须先迁移 D 和 M2，再启动两个进程。M2 调用 D 默认 `http://127.0.0.1:8000`，需要配置与 D 一致的 `M2_D_SERVICE_TOKEN`，D 回调 M2 使用独立的 `D_M2_SERVICE_TOKEN`。不将真实凭据放在模板中。

## 实际验证与待联调

- 通过 6 项隔离 SQLite 领域检查，覆盖日期边界、幂等重放、自审／同人两级、审批截止、撤销、提前完成判定、迟到资源确认封存以及依赖故障不建单。检查使用本机 Python 3.8 的兼容加载器和用于隔离网络的 D 测试替身，无真实跨模块成功证明。
- 定向将日期窗下界在内存中改为第 2 天，边界用例按预期失败。恢复原规则后 6 项重新通过。
- 既有和新增前端 Node 测试共 30 项，使用 `node --experimental-strip-types --experimental-test-isolation=none --test tests/*.test.ts`。默认测试命令在本机沙箱受子进程限制。未运行锁定依赖的 Vue 构建、浏览器联调、Python 3.12 pytest、Ruff 或托管 CI。
- 真实资源快照、占用、释放、关闭、维修限制及邮件和审计仍依赖 [开发计划](development-plan.md) 的 D-RESOURCE、D-MAIL-AUDIT。当前分支不代建这些公共功能，D06 缺失时申请返回依赖错误。M2-T06/T19～T22/T24/T26～T30 的跨模块业务仍待真实网络验证。
- M2-F05 要求显示审批人履职所需的申请人信息，而 common.json 的 Application 禁止额外字段且未定义申请人资料字段。工作台目前使用已有教室、时段、人数、用途、提交时间、环节和截止字段。待相关负责人确认最小可见字段及版本后再补。M207 的 `view` 契约目前只定义字符串，本次页面与后端用 `PENDING`／`PROCESSED`，需人工确认调用方兼容性。
- 本次只准备既有规则的实现。权限范围、迟到占用的真实 D 行为及 M2 数据库变更须共同评审，保留任务和用例编号。
