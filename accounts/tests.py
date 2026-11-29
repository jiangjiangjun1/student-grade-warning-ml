from django.apps import apps
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse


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
    def test_login_page_renders_username_and_password_fields(self):
        response = self.client.get(reverse("login"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'name="username"')
        self.assertContains(response, 'type="password"')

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
