from datetime import date, datetime
from zoneinfo import ZoneInfo

from django.apps import apps
from django.contrib.auth import get_user_model
from django.db import IntegrityError
from django.test import TestCase


class AcademicsTestCase(TestCase):
    def make_user(self, username, role):
        user = get_user_model().objects.create_user(
            username=username,
            password="test-password",
        )
        apps.get_model("accounts", "UserProfile").objects.create(
            user=user,
            role=role,
        )
        return user

    def make_offering(self, teacher, class_code):
        Term = apps.get_model("academics", "Term")
        Course = apps.get_model("academics", "Course")
        CourseOffering = apps.get_model("academics", "CourseOffering")
        term, _ = Term.objects.get_or_create(
            code="2026-fall",
            defaults={
                "start_date": date(2026, 9, 1),
                "end_date": date(2026, 12, 20),
                "total_weeks": 16,
            },
        )
        course, _ = Course.objects.get_or_create(
            code="CS101",
            defaults={
                "name": "程序设计基础",
                "credits": 4,
                "course_type": "专业必修",
            },
        )
        tz = ZoneInfo("Asia/Shanghai")
        return CourseOffering.objects.create(
            term=term,
            course=course,
            class_code=class_code,
            teacher=teacher,
            start_at=datetime(2026, 9, 1, 8, 0, tzinfo=tz),
            end_at=datetime(2026, 12, 20, 18, 0, tzinfo=tz),
            cutoff_at=datetime(2026, 10, 26, 23, 59, tzinfo=tz),
        )


class CourseOfferingVisibilityTests(AcademicsTestCase):
    def test_teacher_sees_only_own_course_offerings(self):
        teacher_a = self.make_user("teacher-a", "TEACHER")
        teacher_b = self.make_user("teacher-b", "TEACHER")
        own_offering = self.make_offering(teacher_a, "A")
        self.make_offering(teacher_b, "B")

        visible = apps.get_model("academics", "CourseOffering").objects.visible_to(
            teacher_a
        )

        self.assertQuerySetEqual(visible, [own_offering])

    def test_admin_sees_all_course_offerings(self):
        teacher = self.make_user("teacher-a", "TEACHER")
        admin = self.make_user("admin-a", "ADMIN")
        first = self.make_offering(teacher, "A")
        second = self.make_offering(teacher, "B")

        visible = apps.get_model("academics", "CourseOffering").objects.visible_to(
            admin
        )

        self.assertQuerySetEqual(visible, [first, second], ordered=False)

    def test_inactive_teacher_sees_no_course_offerings(self):
        teacher = self.make_user("teacher-a", "TEACHER")
        self.make_offering(teacher, "A")
        teacher.is_active = False
        teacher.save(update_fields=["is_active"])

        visible = apps.get_model("academics", "CourseOffering").objects.visible_to(
            teacher
        )

        self.assertFalse(visible.exists())


class EnrollmentConstraintTests(AcademicsTestCase):
    def test_student_cannot_enroll_twice_in_same_offering(self):
        teacher = self.make_user("teacher-a", "TEACHER")
        offering = self.make_offering(teacher, "A")
        Student = apps.get_model("academics", "Student")
        Enrollment = apps.get_model("academics", "Enrollment")
        student = Student.objects.create(student_no="S0001", display_name="测试学生")
        Enrollment.objects.create(student=student, course_offering=offering)

        with self.assertRaises(IntegrityError):
            Enrollment.objects.create(student=student, course_offering=offering)
