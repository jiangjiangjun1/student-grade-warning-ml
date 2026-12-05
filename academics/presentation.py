TERM_LABELS = {
    "2025-AUTUMN": "2025-2026学年第一学期",
    "2026-SPRING": "2025-2026学年第二学期",
    "2026-AUTUMN": "2026-2027学年第一学期",
    "2026-fall": "2026-2027学年第一学期",
}


def user_display_name(user):
    full_name = f"{user.first_name}{user.last_name}".strip()
    return full_name or user.get_username()


def offering_display_label(offering):
    term = TERM_LABELS.get(offering.term.code, offering.term.code)
    return (
        f"{term} · {offering.course.name} · "
        f"{offering.class_code}班"
    )
