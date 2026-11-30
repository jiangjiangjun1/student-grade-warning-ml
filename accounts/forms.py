from django import forms
from django.contrib.auth.forms import AuthenticationForm


class StyledAuthenticationForm(AuthenticationForm):
    username = forms.CharField(
        label="账号",
        widget=forms.TextInput(
            attrs={
                "class": "form-input auth-input",
                "placeholder": "请输入工号或账号",
                "autocomplete": "username",
                "autofocus": True,
            }
        ),
    )
    password = forms.CharField(
        label="密码",
        strip=False,
        widget=forms.PasswordInput(
            attrs={
                "class": "form-input auth-input",
                "placeholder": "请输入登录密码",
                "autocomplete": "current-password",
            }
        ),
    )
