from django.contrib import messages
from django.contrib.auth import logout
from django.shortcuts import redirect


class InactiveAccountMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        stale_session = (
            "_auth_user_id" in request.session
            and not request.user.is_authenticated
        )
        if stale_session:
            logout(request)
            messages.info(
                request,
                "账号已停用或删除，请联系教务管理员。",
            )
            return redirect("login")
        return self.get_response(request)
