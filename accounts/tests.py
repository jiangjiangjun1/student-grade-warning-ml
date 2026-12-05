from django.apps import apps
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from datetime import date, datetime
from zoneinfo import ZoneInfo


class UserProfileTests(TestCase):
    def test_profile_defaults_to_teacher_role(self):
        user = get_user_model().objects.create_user(
            username="teacher-a",
            password="test-password",
        )

        profile = apps.get_model("accounts", "UserProfile").objects.create(user=user)

        self.assertEqual(profile.role, "TEACHER")
        self.assertEqual(user.profile, profile)


class LoginPageTests(TestCase):
    def test_health_endpoint_is_public(self):
        response = self.client.get(reverse("health"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})

    def test_login_page_renders_username_and_password_fields(self):
        response = self.client.get(reverse("login"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'name="username"')
        self.assertContains(response, 'type="password"')
        self.assertContains(response, "auth-experience")

    def test_login_removes_secondary_brand_and_role_tabs(self):
        response = self.client.get(reverse("login"))

        self.assertNotContains(response, "Academic Risk Intelligence")
        self.assertNotContains(response, "使用您的教师或教务账号继续")
        self.assertNotContains(response, "auth-role-tabs")

    def test_dashboard_requires_authentication(self):
        response = self.client.get(reverse("teacher-dashboard"))

        self.assertRedirects(response, f"{reverse('login')}?next=/")

    def test_authenticated_user_can_open_dashboard(self):
        user = get_user_model().objects.create_user(
            username="teacher-a",
            password="test-password",
        )
        self.client.force_login(user)

        response = self.client.get(reverse("teacher-dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "教师工作台")
        self.assertContains(response, "app-shell")


class PageFoundationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.teacher = User.objects.create_user(
            username="teacher-page",
            password="test-password",
        )
        apps.get_model("accounts", "UserProfile").objects.create(
            user=cls.teacher,
            role="TEACHER",
        )
        cls.admin = User.objects.create_user(
            username="admin-page",
            password="test-password",
        )
        apps.get_model("accounts", "UserProfile").objects.create(
            user=cls.admin,
            role="ADMIN",
        )
        term = apps.get_model("academics", "Term").objects.create(
            code="2026-fall",
            start_date=date(2026, 9, 1),
            end_date=date(2026, 12, 20),
            total_weeks=16,
        )
        course = apps.get_model("academics", "Course").objects.create(
            code="CS101",
            name="程序设计基础",
            credits=4,
            course_type="专业必修",
        )
        tz = ZoneInfo("Asia/Shanghai")
        apps.get_model("academics", "CourseOffering").objects.create(
            term=term,
            course=course,
            class_code="A",
            teacher=cls.teacher,
            cutoff_week=8,
            start_at=datetime(2026, 9, 1, 8, 0, tzinfo=tz),
            end_at=datetime(2026, 12, 20, 18, 0, tzinfo=tz),
            cutoff_at=datetime(2026, 10, 26, 23, 59, tzinfo=tz),
        )

    def test_teacher_course_page_uses_scope(self):
        self.client.force_login(self.teacher)

        response = self.client.get(reverse("my-courses"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "CS101")

    def test_management_page_requires_admin(self):
        self.client.force_login(self.teacher)
        self.assertEqual(
            self.client.get(reverse("admin-management")).status_code,
            403,
        )
        self.client.force_login(self.admin)
        self.assertEqual(
            self.client.get(reverse("admin-management")).status_code,
            200,
        )

    def test_model_center_requires_admin(self):
        self.client.force_login(self.teacher)
        self.assertEqual(
            self.client.get(reverse("model-center")).status_code,
            403,
        )
        self.client.force_login(self.admin)
        self.assertEqual(
            self.client.get(reverse("model-center")).status_code,
            200,
        )

    def test_prediction_run_page_is_available_to_teacher(self):
        self.client.force_login(self.teacher)

        response = self.client.get(reverse("prediction-run-list"))

        self.assertEqual(response.status_code, 200)

    def test_explanatory_page_copy_is_not_rendered(self):
        login = self.client.get(reverse("login"))
        self.assertNotContains(login, "连接过程数据、机器学习预测")
        self.assertNotContains(login, 'class="auth-desc"')

        self.client.force_login(self.teacher)
        teacher_cases = (
            ("teacher-dashboard", "这是今天最需要关注"),
            ("my-courses", "教师数据范围仅包含本人课程班"),
            ("warning-list", "聚焦高风险学生"),
        )
        for route_name, copy in teacher_cases:
            response = self.client.get(reverse(route_name))
            self.assertNotContains(response, copy)
            self.assertNotContains(response, 'class="page-subtitle"')

        self.client.force_login(self.admin)
        admin_cases = (
            ("admin-management", "维护用户角色、学期、课程"),
            ("model-center", "训练、评估并启用可追溯"),
        )
        for route_name, copy in admin_cases:
            response = self.client.get(reverse(route_name))
            self.assertNotContains(response, copy)
            self.assertNotContains(response, 'class="page-subtitle"')

    def test_admin_can_create_teacher_account(self):
        self.client.force_login(self.admin)

        response = self.client.post(
            reverse("admin-management"),
            {
                "action": "create_teacher",
                "username": "teacher-new",
                "display_name": "陈老师",
                "password1": "StrongPass-2026",
                "password2": "StrongPass-2026",
                "is_active": "on",
            },
        )

        self.assertRedirects(response, reverse("admin-management"))
        user = get_user_model().objects.get(username="teacher-new")
        self.assertEqual(user.profile.role, "TEACHER")
        self.assertTrue(user.is_active)
        self.assertFalse(user.is_staff)
        audit = apps.get_model("audit_logs", "AuditEvent").objects.get(
            action="ACCOUNT"
        )
        self.assertEqual(audit.actor, self.admin)
        self.assertEqual(audit.object_id, str(user.pk))

    def test_duplicate_teacher_username_is_rejected(self):
        self.client.force_login(self.admin)

        response = self.client.post(
            reverse("admin-management"),
            {
                "action": "create_teacher",
                "username": self.teacher.username,
                "display_name": "重复老师",
                "password1": "StrongPass-2026",
                "password2": "StrongPass-2026",
                "is_active": "on",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "该账号已存在")

    def test_teacher_cannot_manage_accounts(self):
        self.client.force_login(self.teacher)

        response = self.client.post(
            reverse("admin-management"),
            {
                "action": "toggle_active",
                "user_id": self.admin.pk,
            },
        )

        self.assertEqual(response.status_code, 403)

    def test_admin_can_toggle_teacher_account(self):
        self.client.force_login(self.admin)

        response = self.client.post(
            reverse("admin-management"),
            {
                "action": "toggle_active",
                "user_id": self.teacher.pk,
            },
        )

        self.assertRedirects(response, reverse("admin-management"))
        self.teacher.refresh_from_db()
        self.assertFalse(self.teacher.is_active)
        audit = apps.get_model("audit_logs", "AuditEvent").objects.get(
            action="ACCOUNT"
        )
        self.assertEqual(audit.details["action"], "DISABLED")

    def test_teacher_account_form_rejects_password_errors(self):
        from accounts.forms import TeacherAccountForm

        mismatch = TeacherAccountForm(
            {
                "username": "teacher-mismatch",
                "display_name": "陈老师",
                "password1": "StrongPass-2026",
                "password2": "DifferentPass-2026",
            }
        )
        weak = TeacherAccountForm(
            {
                "username": "teacher-weak",
                "display_name": "陈老师",
                "password1": "12345678",
                "password2": "12345678",
            }
        )

        self.assertFalse(mismatch.is_valid())
        self.assertIn("password2", mismatch.errors)
        self.assertFalse(weak.is_valid())
        self.assertIn("password1", weak.errors)
