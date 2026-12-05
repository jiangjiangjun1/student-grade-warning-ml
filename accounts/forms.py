from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.validators import UnicodeUsernameValidator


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


class TeacherAccountForm(forms.Form):
    username = forms.CharField(
        label="账号",
        max_length=150,
        validators=[UnicodeUsernameValidator()],
        widget=forms.TextInput(
            attrs={
                "class": "form-input",
                "placeholder": "教师登录账号",
                "autocomplete": "off",
            }
        ),
    )
    display_name = forms.CharField(
        label="教师姓名",
        max_length=80,
        widget=forms.TextInput(
            attrs={
                "class": "form-input",
                "placeholder": "例如：陈老师",
            }
        ),
    )
    password1 = forms.CharField(
        label="初始密码",
        strip=False,
        widget=forms.PasswordInput(
            attrs={
                "class": "form-input",
                "autocomplete": "new-password",
            }
        ),
    )
    password2 = forms.CharField(
        label="确认密码",
        strip=False,
        widget=forms.PasswordInput(
            attrs={
                "class": "form-input",
                "autocomplete": "new-password",
            }
        ),
    )
    is_active = forms.BooleanField(
        label="启用账号",
        required=False,
        initial=True,
    )

    def clean_username(self):
        User = get_user_model()
        username = User.normalize_username(
            self.cleaned_data["username"].strip()
        )
        if User.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError("该账号已存在")
        return username

    def clean(self):
        cleaned_data = super().clean()
        password1 = cleaned_data.get("password1")
        password2 = cleaned_data.get("password2")
        if password1 and password2 and password1 != password2:
            self.add_error("password2", "两次输入的密码不一致")
        if password1:
            candidate = get_user_model()(
                username=cleaned_data.get("username", "")
            )
            try:
                validate_password(password1, candidate)
            except forms.ValidationError as error:
                self.add_error("password1", error)
        return cleaned_data


class TeacherAccountEditForm(forms.Form):
    display_name = forms.CharField(
        label="教师姓名",
        max_length=80,
        widget=forms.TextInput(attrs={"class": "form-input"}),
    )
    is_active = forms.BooleanField(
        label="启用账号",
        required=False,
    )
    password1 = forms.CharField(
        label="新密码",
        required=False,
        strip=False,
        widget=forms.PasswordInput(
            attrs={
                "class": "form-input",
                "autocomplete": "new-password",
            }
        ),
    )
    password2 = forms.CharField(
        label="确认新密码",
        required=False,
        strip=False,
        widget=forms.PasswordInput(
            attrs={
                "class": "form-input",
                "autocomplete": "new-password",
            }
        ),
    )

    def __init__(self, *args, user=None, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)

    def clean(self):
        cleaned_data = super().clean()
        password1 = cleaned_data.get("password1")
        password2 = cleaned_data.get("password2")
        if password1 or password2:
            if password1 != password2:
                self.add_error(
                    "password2",
                    "两次输入的新密码不一致",
                )
            elif password1:
                try:
                    validate_password(password1, self.user)
                except forms.ValidationError as error:
                    self.add_error("password1", error)
        return cleaned_data
