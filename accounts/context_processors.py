def role_context(request):
    user = getattr(request, "user", None)
    if not user or not user.is_authenticated:
        return {"current_role": "", "role_display": "", "user_initial": ""}
    profile = getattr(user, "profile", None)
    role = profile.role if profile else "TEACHER"
    display = dict(
        (
            ("TEACHER", "数据分析教师"),
            ("ADMIN", "教务管理者"),
        )
    ).get(role, role)
    display_name = f"{user.first_name}{user.last_name}".strip() or user.get_username()
    return {
        "current_role": role,
        "role_display": display,
        "user_initial": display_name[:1].upper(),
        "user_display_name": display_name,
    }
