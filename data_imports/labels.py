PROCESS_HEADERS = (
    "student_no",
    "course_offering_id",
    "observed_through_week",
    "data_updated_at",
    "assignment_completion_rate",
    "assignment_average_score",
    "late_submission_count",
    "missing_submission_count",
    "quiz_completion_rate",
    "quiz_average_score",
    "quiz_recent_delta",
    "attendance_rate",
    "absence_count",
    "midterm_score",
    "midterm_rank_percentile",
    "platform_active_days",
    "platform_study_minutes",
    "discussion_posts",
    "prior_course_average",
    "prior_failed_courses",
)

OUTCOME_HEADERS = (
    "student_no",
    "course_offering_id",
    "final_total_score",
    "published_at",
)

PROCESS_HEADER_LABELS = (
    "学号",
    "课程班ID",
    "数据截止周次",
    "数据更新时间",
    "作业完成率",
    "作业平均分",
    "迟交次数",
    "缺交次数",
    "测验完成率",
    "测验平均分",
    "最近测验变化",
    "出勤率",
    "缺勤次数",
    "期中成绩",
    "期中成绩百分位",
    "平台活跃天数",
    "平台学习时长（分钟）",
    "讨论参与次数",
    "前序课程平均分",
    "前序不及格门次",
)

OUTCOME_HEADER_LABELS = (
    "学号",
    "课程班ID",
    "期末总评成绩",
    "成绩发布时间",
)

PROCESS_TEMPLATE_HEADERS = (
    PROCESS_HEADER_LABELS[0],
    "姓名",
    *PROCESS_HEADER_LABELS[1:],
)

OUTCOME_TEMPLATE_HEADERS = (
    OUTCOME_HEADER_LABELS[0],
    "姓名",
    *OUTCOME_HEADER_LABELS[1:],
)

FIELD_LABELS = {
    **dict(zip(PROCESS_HEADERS, PROCESS_HEADER_LABELS)),
    **dict(zip(OUTCOME_HEADERS, OUTCOME_HEADER_LABELS)),
    "student_name": "姓名",
}

HEADER_ALIASES = {
    **{field: field for field in FIELD_LABELS},
    **{label: field for field, label in FIELD_LABELS.items()},
    "性别": "gender",
    "民族": "ethnicity",
    "家庭收入": "family_income",
    "期末考试原始分": "exam_score",
    "补考成绩": "makeup_score",
}
