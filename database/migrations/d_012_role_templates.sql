-- D identity / RBAC-02 after d_011. No assignments or existing roles are changed.
-- Keep both on a collision. Never infer a protected identity from a name or ID.
WITH templates(id, title, actions, locked, note) AS (VALUES
    ('preset.student', '学生', '["M1_ROOM_READ","M1_SEAT_READ","M1_AVAILABILITY_READ","M1_RESERVE","M1_CANCEL","M1_CHECK_IN","M1_END","M1_HISTORY_READ","M1_VIOLATION_SELF","M1_ELIGIBILITY_READ"]', 1, '学生注册后自动取得'),
    ('preset.reports', '预约查询员', '["M1_ROOM_REPORT","M1_SEAT_REPORT","M1_REPORT_DETAIL"]', 0, ''),
    ('preset.violations', '违约核查员', '["M1_VIOLATION_READ"]', 0, ''),
    ('preset.rooms', '教室管理员', '["ROOM_CONFIG_READ","ROOM_WINDOW_EDIT","ROOM_ENABLE","ROOM_DISABLE","ROOM_STOP_READ"]', 0, ''),
    ('preset.policy', '预约规则管理员', '["ROOM_POLICY_READ","ROOM_POLICY_EDIT"]', 0, ''),
    ('preset.codes', '签到码展示员', '["ROOM_CODE_DISPLAY"]', 0, ''),
    ('preset.applicant', '整室申请人', '["M2_ROOM_READ","M2_SUBMIT","M2_OWN_READ","M2_WITHDRAW"]', 0, ''),
    ('preset.review-l1', '一级审批员', '["M2_REVIEW_L1_READ","M2_REVIEW_L1_APPROVE","M2_REVIEW_L1_REJECT"]', 0, ''),
    ('preset.review-l2', '二级审批员', '["M2_REVIEW_L2_READ","M2_REVIEW_L2_APPROVE","M2_REVIEW_L2_REJECT"]', 0, ''),
    ('preset.history', '整室申请审核员', '["M2_AUDIT_READ"]', 0, ''),
    ('preset.reporter', '报修人', '["M3_REPORT","M3_OWN_READ","M3_CANCEL_OWN","M3_EVALUATE_OWN"]', 0, ''),
    ('preset.dispatch', '维修调度员', '["M3_DISPATCH_READ","M3_ASSESS","M3_ASSIGN","M3_REASSIGN","M3_REJECT","M3_CORRECTION_REQUEST"]', 0, ''),
    ('preset.worker', '维修人员', '["M3_WORK_READ","M3_START","M3_PROGRESS","M3_FINISH"]', 0, ''),
    ('preset.acceptance', '维修验收员', '["M3_ACCEPT_READ","M3_ACCEPT_PASS","M3_ACCEPT_RETURN","M3_CORRECTION_REVIEW"]', 0, ''),
    ('preset.resources', '维修资源管理员', '["M3_STOP","M3_RESTORE","M3_PLAN"]', 0, ''),
    ('preset.audit', '公共审计员', '["D_AUDIT_READ"]', 0, ''),
    ('preset.admin', '最高管理员', '["D_ACCOUNT_READ","D_ROLE_READ","D_ROLE_CREATE","D_ROLE_EDIT","D_ROLE_STATUS","D_ROLE_ASSIGN","D_ROLE_REVOKE","D_SCOPE_EDIT","D_ACCESS_READ","D_CHANGE_READ"]', 1, '仅由受保护的身份管理账号取得')
)
INSERT INTO d_identity_roles(role_id, name, permissions, version, protected, description)
SELECT CASE WHEN EXISTS (SELECT 1 FROM d_identity_roles WHERE role_id=id)
            THEN id || '.' || lower(hex(randomblob(16))) ELSE id END,
       CASE WHEN EXISTS (SELECT 1 FROM d_identity_roles WHERE name=title)
            THEN title || '（预置）' ELSE title END,
       actions, 1, locked, note
FROM templates;
