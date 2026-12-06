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
            first_name="林",
            last_name="老师",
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
        self.assertContains(response, "林老师")
        self.assertNotContains(response, "teacher-page")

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


class TeacherAccountLifecycleTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.admin = User.objects.create_user(
            username="lifecycle-admin",
            password="test-password",
            is_superuser=True,
        )
        apps.get_model("accounts", "UserProfile").objects.create(
            user=cls.admin,
            role="ADMIN",
        )
        cls.teacher = User.objects.create_user(
            username="lifecycle-teacher",
            password="OldPass-2026",
            first_name="林老师",
        )
        cls.teacher_profile = apps.get_model(
            "accounts", "UserProfile"
        ).objects.create(
            user=cls.teacher,
            role="TEACHER",
        )

    def test_admin_can_update_teacher_without_changing_username(self):
        from accounts.services import update_teacher_account

        update_teacher_account(
            actor=self.admin,
            user_id=self.teacher.pk,
            display_name="沈老师",
            is_active=False,
            password="NewPass-2026",
        )

        self.teacher.refresh_from_db()
        self.assertEqual(self.teacher.username, "lifecycle-teacher")
        self.assertEqual(self.teacher.first_name, "沈老师")
        self.assertFalse(self.teacher.is_active)
        self.assertTrue(self.teacher.check_password("NewPass-2026"))
        audit = apps.get_model("audit_logs", "AuditEvent").objects.get(
            action="ACCOUNT",
            details__action="UPDATED",
        )
        self.assertEqual(audit.actor, self.admin)

    def test_admin_can_soft_delete_find_and_restore_teacher(self):
        from accounts.services import (
            delete_teacher_account,
            restore_teacher_account,
        )

        delete_teacher_account(
            actor=self.admin,
            user_id=self.teacher.pk,
        )
        self.teacher.refresh_from_db()
        self.teacher_profile.refresh_from_db()
        self.assertFalse(self.teacher.is_active)
        self.assertIsNotNone(self.teacher_profile.deleted_at)
        self.assertEqual(self.teacher_profile.deleted_by, self.admin)
        self.assertTrue(
            get_user_model().objects.filter(pk=self.teacher.pk).exists()
        )

        restore_teacher_account(
            actor=self.admin,
            user_id=self.teacher.pk,
        )
        self.teacher.refresh_from_db()
        self.teacher_profile.refresh_from_db()
        self.assertIsNone(self.teacher_profile.deleted_at)
        self.assertIsNone(self.teacher_profile.deleted_by)
        self.assertFalse(self.teacher.is_active)
        self.assertEqual(
            set(
                apps.get_model("audit_logs", "AuditEvent")
                .objects.filter(action="ACCOUNT")
                .values_list("details__action", flat=True)
            ),
            {"DELETED", "RESTORED"},
        )

    def test_deleted_teacher_session_is_terminated_on_next_request(self):
        from accounts.services import delete_teacher_account

        self.client.force_login(self.teacher)
        delete_teacher_account(
            actor=self.admin,
            user_id=self.teacher.pk,
        )

        response = self.client.get(reverse("teacher-dashboard"))

        self.assertRedirects(response, reverse("login"))

    def test_teacher_cannot_update_or_delete_accounts(self):
        from accounts.services import (
            AccountManagementError,
            delete_teacher_account,
            update_teacher_account,
        )

        with self.assertRaises(AccountManagementError):
            update_teacher_account(
                actor=self.teacher,
                user_id=self.teacher.pk,
                display_name="越权修改",
                is_active=True,
            )

        with self.assertRaises(AccountManagementError):
            delete_teacher_account(
                actor=self.teacher,
                user_id=self.teacher.pk,
            )

    def test_edit_form_rejects_mismatched_new_passwords(self):
        from accounts.forms import TeacherAccountEditForm

        form = TeacherAccountEditForm(
            {
                "display_name": "林老师",
                "password1": "NewPass-2026",
                "password2": "DifferentPass-2026",
            },
            user=self.teacher,
        )

        self.assertFalse(form.is_valid())
        self.assertIn("password2", form.errors)

    def test_admin_can_edit_teacher_from_management_page(self):
        self.client.force_login(self.admin)

        response = self.client.post(
            reverse("admin-teacher-edit", args=[self.teacher.pk]),
            {
                "display_name": "周老师",
                "is_active": "on",
                "password1": "",
                "password2": "",
            },
        )

        self.assertRedirects(response, reverse("admin-management"))
        self.teacher.refresh_from_db()
        self.assertEqual(self.teacher.first_name, "周老师")
        self.assertTrue(self.teacher.is_active)

        edit_page = self.client.get(
            reverse("admin-teacher-edit", args=[self.teacher.pk])
        )
        self.assertContains(edit_page, "lifecycle-teacher")
        self.assertContains(edit_page, "readonly")

    def test_management_default_hides_deleted_accounts(self):
        from accounts.services import delete_teacher_account

        delete_teacher_account(
            actor=self.admin,
            user_id=self.teacher.pk,
        )
        self.client.force_login(self.admin)

        current = self.client.get(reverse("admin-management"))
        deleted = self.client.get(
            reverse("admin-management"),
            {"account_status": "deleted"},
        )

        self.assertNotContains(current, "lifecycle-teacher")
        self.assertContains(deleted, "lifecycle-teacher")
        self.assertContains(deleted, "已删除")

    def test_account_filter_keeps_total_user_metric(self):
        self.client.force_login(self.admin)

        response = self.client.get(
            reverse("admin-management"),
            {"account_status": "deleted"},
        )

        self.assertEqual(
            response.context["user_total"],
            get_user_model().objects.count(),
        )

    def test_admin_can_delete_and_restore_from_management_actions(self):
        self.client.force_login(self.admin)

        deleted = self.client.post(
            reverse("admin-management"),
            {
                "action": "delete_teacher",
                "user_id": self.teacher.pk,
            },
        )
        self.assertRedirects(deleted, reverse("admin-management"))
        self.teacher_profile.refresh_from_db()
        self.assertIsNotNone(self.teacher_profile.deleted_at)

        restored = self.client.post(
            reverse("admin-management"),
            {
                "action": "restore_teacher",
                "user_id": self.teacher.pk,
            },
        )
        self.assertRedirects(restored, reverse("admin-management"))
        self.teacher_profile.refresh_from_db()
        self.assertIsNone(self.teacher_profile.deleted_at)

    def test_teacher_cannot_open_teacher_edit_route(self):
        self.client.force_login(self.teacher)

        response = self.client.get(
            reverse("admin-teacher-edit", args=[self.teacher.pk])
        )

        self.assertEqual(response.status_code, 403)
