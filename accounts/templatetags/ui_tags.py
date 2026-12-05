from django import template

from academics.presentation import offering_display_label, user_display_name
from data_imports.labels import FIELD_LABELS

register = template.Library()


@register.filter
def risk_class(value):
    return {
        "RED": "risk-red",
        "YELLOW": "risk-yellow",
        "BLUE": "risk-blue",
        "INSUFFICIENT": "risk-insufficient",
        "NONE": "risk-none",
    }.get(value, "risk-insufficient")


@register.filter
def status_class(value):
    return {
        "VALIDATED": "status-success",
        "FEATURE_READY": "status-success",
        "SUCCEEDED": "status-success",
        "COMPLETED": "status-success",
        "FOLLOWED_UP": "status-success",
        "ACTIVE": "status-success",
        "IN_PROGRESS": "status-primary",
        "PENDING": "status-pending",
        "QUEUED": "status-info",
        "RUNNING": "status-primary",
        "FAILED": "status-failed",
        "VALIDATION_FAILED": "status-failed",
        "FEATURE_FAILED": "status-failed",
        "CANCELLED": "status-muted",
        "RETIRED": "status-muted",
        "EVALUATED": "status-info",
        "DRAFT": "status-muted",
    }.get(value, "status-muted")


@register.filter
def percent(value, digits=0):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "—"
    return f"{number * 100:.{digits}f}%"


@register.filter
def ratio(value, digits=2):
    try:
        return f"{float(value):.{digits}f}"
    except (TypeError, ValueError):
        return "—"


@register.filter
def first_char(value):
    text = str(value or "").strip()
    return text[:1].upper() if text else "?"


@register.filter
def feature_label(value):
    return {
        "assignment_completion_rate": "作业完成率",
        "assignment_average_score": "作业均分",
        "late_submission_count": "迟交次数",
        "missing_submission_count": "缺交次数",
        "quiz_completion_rate": "测验完成率",
        "quiz_average_score": "测验均分",
        "quiz_recent_delta": "最近测验趋势",
        "attendance_rate": "出勤率",
        "absence_count": "缺勤次数",
        "midterm_score": "期中成绩",
        "midterm_rank_percentile": "期中班级位置",
        "platform_active_days": "平台活跃天数",
        "platform_study_minutes": "学习时长",
        "discussion_posts": "讨论参与次数",
        "prior_course_average": "前序课程均分",
        "prior_failed_courses": "历史不及格门次",
    }.get(value, value)


@register.filter
def import_field_label(value):
    if not value:
        return "整行"
    return FIELD_LABELS.get(value, value)


@register.filter
def person_name(user):
    return user_display_name(user)


@register.filter
def offering_label(offering):
    return offering_display_label(offering)


@register.filter
def status_label(value):
    return {
        "PENDING": "待处理",
        "IN_PROGRESS": "进行中",
        "COMPLETED": "已完成",
        "FOLLOWED_UP": "已回验",
        "CANCELLED": "已取消",
    }.get(value, value)


@register.filter
def direction_label(value):
    return {
        "increase": "增加风险",
        "decrease": "降低风险",
    }.get(value, value)


@register.filter
def absolute(value):
    try:
        return abs(float(value))
    except (TypeError, ValueError):
        return 0
