"""D44 action vocabulary. Legacy bundles stay distinct until callers migrate."""

LEGACY = {
    "M1_REPORT_READ": "按授权教室查询个人预约记录",
    "M1_VIOLATION_READ": "核实有关违约的预约详情",
    "ROOM_CODE_DISPLAY": "展示每日教室签到码",
    "ROOM_MANAGE": "启停及配置教室",
    "M2_APPLY": "申请整间教室",
    "M2_APPROVE_L1": "一级审批",
    "M2_APPROVE_L2": "二级审批",
    "D_AUDIT_READ": "按授权教室只读查询公共审计",
    "M2_AUDIT_READ": "只读审核整室申请历史",
    "M3_REPORT": "提交报修",
    "M3_DISPATCH": "调度工单",
    "M3_WORK": "维修工单",
    "M3_ACCEPT": "验收维修",
    "M3_RESOURCE_CONTROL": "管控维修资源限制",
}


LABELS = {
    "M1_ROOM_READ": "查看自习室",
    "M1_SEAT_READ": "查看座位及插座",
    "M1_AVAILABILITY_READ": "查看资源可用性",
    "M1_RESERVE": "创建预约",
    "M1_CANCEL": "取消预约",
    "M1_CHECK_IN": "签到",
    "M1_END": "提前结束",
    "M1_HISTORY_READ": "查看当前与历史预约",
    "M1_VIOLATION_SELF": "查看违约与更正",
    "M1_ELIGIBILITY_READ": "查看预约资格",
    "M1_ROOM_REPORT": "查看教室预约情况",
    "M1_SEAT_REPORT": "查询座位预约状态",
    "M1_REPORT_DETAIL": "查看必要的预约详情",
    "M1_VIOLATION_READ": "核查违约相关预约",
    "ROOM_CONFIG_READ": "查看教室配置",
    "ROOM_WINDOW_EDIT": "修改开放时间",
    "ROOM_ENABLE": "启用",
    "ROOM_DISABLE": "停用",
    "ROOM_STOP_READ": "查询停用进度",
    "ROOM_POLICY_READ": "查看预约规则",
    "ROOM_POLICY_EDIT": "修改预约时长上限",
    "ROOM_CODE_DISPLAY": "查看当日教室码",
    "M2_ROOM_READ": "查询可申请教室",
    "M2_SUBMIT": "提交整室申请",
    "M2_OWN_READ": "查看本人申请",
    "M2_WITHDRAW": "撤销本人申请",
    "M2_REVIEW_L1_READ": "查看一级待办",
    "M2_REVIEW_L1_APPROVE": "一级通过",
    "M2_REVIEW_L1_REJECT": "一级驳回",
    "M2_REVIEW_L2_READ": "查看二级待办",
    "M2_REVIEW_L2_APPROVE": "二级通过",
    "M2_REVIEW_L2_REJECT": "二级驳回",
    "M2_AUDIT_READ": "查看整室申请历史",
    "M3_REPORT": "提交报修",
    "M3_OWN_READ": "查看本人记录",
    "M3_CANCEL_OWN": "取消本人报修",
    "M3_EVALUATE_OWN": "评价维修结果",
    "M3_DISPATCH_READ": "查看调度工单",
    "M3_ASSESS": "评估影响",
    "M3_ASSIGN": "派单",
    "M3_REASSIGN": "改派",
    "M3_REJECT": "驳回",
    "M3_WORK_READ": "查看本人任务",
    "M3_START": "开工",
    "M3_PROGRESS": "更新进度",
    "M3_FINISH": "提交完成",
    "M3_ACCEPT_READ": "查看待验收工单",
    "M3_ACCEPT_PASS": "验收通过",
    "M3_ACCEPT_RETURN": "验收驳回",
    "M3_STOP": "确认停用",
    "M3_RESTORE": "安全恢复",
    "M3_PLAN": "计划施工管理",
    "D_AUDIT_READ": "查询公共审计",
    "D_ACCOUNT_READ": "查询账号",
    "D_ROLE_READ": "查看角色",
    "D_ROLE_CREATE": "创建角色",
    "D_ROLE_EDIT": "编辑角色",
    "D_ROLE_STATUS": "停用与启用角色",
    "D_ROLE_ASSIGN": "分配角色",
    "D_ROLE_REVOKE": "撤销角色",
    "D_SCOPE_EDIT": "调整范围",
    "D_ACCESS_READ": "查看有效权限",
    "D_CHANGE_READ": "查看权限变更记录",
    "M3_CORRECTION_REQUEST": "发起误停用更正",
    "M3_CORRECTION_REVIEW": "独立核实误停用更正",
    "D_EMAIL_EDIT": "维护通知邮箱",
}
STUDENT = frozenset(
    """
M1_ROOM_READ M1_SEAT_READ M1_AVAILABILITY_READ M1_RESERVE M1_CANCEL
M1_CHECK_IN M1_END M1_HISTORY_READ M1_VIOLATION_SELF M1_ELIGIBILITY_READ
""".split()
)
SYSTEM = {k for k in LABELS if k.startswith("D_") and k != "D_AUDIT_READ"}
GLOBAL = {"ROOM_POLICY_READ", "ROOM_POLICY_EDIT"}
SELF = STUDENT - {"M1_ROOM_READ", "M1_SEAT_READ", "M1_AVAILABILITY_READ"} | {
    "M2_OWN_READ",
    "M2_WITHDRAW",
    "M3_OWN_READ",
    "M3_CANCEL_OWN",
    "M3_EVALUATE_OWN",
}
ASSIGNABLE = (LABELS.keys() | LEGACY.keys()) - STUDENT - SYSTEM
REQUIRES = {
    "ROOM_WINDOW_EDIT": ["ROOM_CONFIG_READ"],
    "M3_ASSIGN": ["M3_DISPATCH_READ"],
    "M3_REASSIGN": ["M3_DISPATCH_READ"],
    "M3_FINISH": ["M3_WORK_READ"],
    **{
        f"M2_REVIEW_{level}_{action}": [f"M2_REVIEW_{level}_READ"]
        for level in ("L1", "L2")
        for action in ("APPROVE", "REJECT")
    },
}


def scope_type(code):
    if code in SYSTEM:
        return "SYSTEM"
    if code in GLOBAL:
        return "GLOBAL"
    return "SELF" if code in SELF else "ROOM"


def catalog(roles):
    return [
        dict(
            permission=code,
            description=text,
            module=code[:2] if code.startswith("M") else "D",
            scopeType=scope_type(code),
            requires=REQUIRES.get(code, []),
            assignable=code in ASSIGNABLE,
            roleIds=[role["roleId"] for role in roles if code in role["permissions"]],
        )
        for code, text in sorted((LEGACY | LABELS).items())
    ]
