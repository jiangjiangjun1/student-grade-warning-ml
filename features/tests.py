import shutil
import tempfile
from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.apps import apps
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from data_imports.services import import_dataset
from data_imports.tests import PROCESS_HEADERS, csv_upload, process_row


class FeatureSnapshotTestCase(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.media_root = tempfile.mkdtemp(prefix="grade-feature-tests-")
        cls.media_override = override_settings(MEDIA_ROOT=cls.media_root)
        cls.media_override.enable()
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.media_override.disable()
        shutil.rmtree(cls.media_root, ignore_errors=True)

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

    def make_enrollment(self, teacher, student_no, class_code="A"):
        Term = apps.get_model("academics", "Term")
        Course = apps.get_model("academics", "Course")
        CourseOffering = apps.get_model("academics", "CourseOffering")
        Student = apps.get_model("academics", "Student")
        Enrollment = apps.get_model("academics", "Enrollment")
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
        offering = CourseOffering.objects.create(
            term=term,
            course=course,
            class_code=class_code,
            teacher=teacher,
            cutoff_week=8,
            start_at=datetime(2026, 9, 1, 8, 0, tzinfo=tz),
            end_at=datetime(2026, 12, 20, 18, 0, tzinfo=tz),
            cutoff_at=datetime(2026, 10, 26, 23, 59, tzinfo=tz),
        )
        student = Student.objects.create(
            student_no=student_no,
            display_name=f"学生{student_no}",
        )
        enrollment = Enrollment.objects.create(
            student=student,
            course_offering=offering,
        )
        return offering, enrollment

    def import_process_batch(self, teacher, offering, student_no="S0001"):
        return import_dataset(
            csv_upload(
                PROCESS_HEADERS,
                [process_row(student_no, offering.pk)],
            ),
            "PROCESS",
            teacher,
        ).batch

    def build_snapshot(self, batch, offering, actor):
        from features.services import build_feature_snapshot

        return build_feature_snapshot(batch.pk, offering.pk, actor)


class FeatureSnapshotBuildTests(FeatureSnapshotTestCase):
    def test_build_creates_snapshot_and_feature_record(self):
        teacher = self.make_user("teacher-a", "TEACHER")
        offering, enrollment = self.make_enrollment(teacher, "S0001")
        batch = self.import_process_batch(teacher, offering)

        result = self.build_snapshot(batch, offering, teacher)

        self.assertTrue(result.created)
        self.assertEqual(result.snapshot.status, "READY")
        self.assertEqual(result.snapshot.record_count, 1)
        record = result.snapshot.records.get()
        self.assertEqual(record.enrollment, enrollment)
        self.assertEqual(record.completeness, Decimal("1.0000"))
        self.assertFalse(record.is_insufficient)
        self.assertEqual(len(record.features), 16)
        self.assertNotIn("student_no", record.features)
        self.assertNotIn("display_name", record.features)
        self.assertNotIn("final_total_score", record.features)

    def test_missing_features_mark_record_insufficient(self):
        teacher = self.make_user("teacher-a", "TEACHER")
        offering, _ = self.make_enrollment(teacher, "S0001")
        row = process_row("S0001", offering.pk)
        for field in (
            "midterm_score",
            "midterm_rank_percentile",
            "prior_course_average",
            "prior_failed_courses",
        ):
            row[field] = ""
        batch = import_dataset(
            csv_upload(PROCESS_HEADERS, [row]),
            "PROCESS",
            teacher,
        ).batch

        record = self.build_snapshot(batch, offering, teacher).snapshot.records.get()

        self.assertEqual(record.completeness, Decimal("0.7500"))
        self.assertTrue(record.is_insufficient)

    def test_repeated_build_returns_existing_snapshot(self):
        teacher = self.make_user("teacher-a", "TEACHER")
        offering, _ = self.make_enrollment(teacher, "S0001")
        batch = self.import_process_batch(teacher, offering)

        first = self.build_snapshot(batch, offering, teacher)
        second = self.build_snapshot(batch, offering, teacher)

        self.assertTrue(first.created)
        self.assertFalse(second.created)
        self.assertEqual(first.snapshot.pk, second.snapshot.pk)
        self.assertEqual(first.snapshot.records.count(), 1)

    def test_teacher_cannot_build_snapshot_for_other_teacher(self):
        from features.services import SnapshotAccessDenied

        owner = self.make_user("teacher-owner", "TEACHER")
        other = self.make_user("teacher-other", "TEACHER")
        offering, _ = self.make_enrollment(owner, "S0001")
        batch = self.import_process_batch(owner, offering)

        with self.assertRaises(SnapshotAccessDenied):
            self.build_snapshot(batch, offering, other)

    def test_records_after_cutoff_are_excluded(self):
        teacher = self.make_user("teacher-a", "TEACHER")
        offering, _ = self.make_enrollment(teacher, "S0001")
        batch = self.import_process_batch(teacher, offering)
        Student = apps.get_model("academics", "Student")
        Enrollment = apps.get_model("academics", "Enrollment")
        second_student = Student.objects.create(
            student_no="S0002",
            display_name="学生S0002",
        )
        second_enrollment = Enrollment.objects.create(
            student=second_student,
            course_offering=offering,
        )
        ProcessRecord = apps.get_model("data_imports", "ProcessRecord")
        ProcessRecord.objects.create(
            batch=batch,
            enrollment=second_enrollment,
            observed_through_week=9,
            data_updated_at=datetime(
                2026,
                10,
                27,
                9,
                0,
                tzinfo=ZoneInfo("Asia/Shanghai"),
            ),
        )

        snapshot = self.build_snapshot(batch, offering, teacher).snapshot

        self.assertEqual(snapshot.record_count, 1)
        self.assertFalse(
            snapshot.records.filter(enrollment=second_enrollment).exists()
        )

    def test_feature_records_are_append_only(self):
        teacher = self.make_user("teacher-a", "TEACHER")
        offering, _ = self.make_enrollment(teacher, "S0001")
        batch = self.import_process_batch(teacher, offering)
        record = self.build_snapshot(batch, offering, teacher).snapshot.records.get()
        record.features["assignment_average_score"] = 1

        with self.assertRaises(ValueError):
            record.save()

    def test_build_failure_is_recorded_when_batch_has_no_records(self):
        from features.services import SnapshotBuildError

        teacher = self.make_user("teacher-a", "TEACHER")
        offering, _ = self.make_enrollment(teacher, "S0001")
        batch = import_dataset(
            csv_upload(PROCESS_HEADERS, []),
            "PROCESS",
            teacher,
        ).batch

        with self.assertRaises(SnapshotBuildError):
            self.build_snapshot(batch, offering, teacher)

        snapshot = apps.get_model("features", "FeatureSnapshot").objects.get(
            batch=batch,
            course_offering=offering,
        )
        self.assertEqual(snapshot.status, "FAILED")
        batch.refresh_from_db()
        self.assertEqual(batch.status, "FEATURE_FAILED")

    def test_builds_snapshot_for_5000_records(self):
        teacher = self.make_user("teacher-a", "TEACHER")
        offering, _ = self.make_enrollment(teacher, "BASE")
        Student = apps.get_model("academics", "Student")
        Enrollment = apps.get_model("academics", "Enrollment")
        DatasetBatch = apps.get_model("data_imports", "DatasetBatch")
        ProcessRecord = apps.get_model("data_imports", "ProcessRecord")
        students = Student.objects.bulk_create(
            [
                Student(student_no=f"S{index:05d}", display_name=f"学生{index}")
                for index in range(5000)
            ],
            batch_size=1000,
        )
        enrollments = Enrollment.objects.bulk_create(
            [
                Enrollment(student=student, course_offering=offering)
                for student in students
            ],
            batch_size=1000,
        )
        batch = DatasetBatch.objects.create(
            import_type="PROCESS",
            uploaded_by=teacher,
            source_file="dataset_batches/smoke.csv",
            original_filename="smoke.csv",
            file_sha256="a" * 64,
            file_size=1,
            status="VALIDATED",
        )
        ProcessRecord.objects.bulk_create(
            [
                ProcessRecord(
                    batch=batch,
                    enrollment=enrollment,
                    observed_through_week=8,
                    data_updated_at=offering.cutoff_at,
                )
                for enrollment in enrollments
            ],
            batch_size=1000,
        )

        snapshot = self.build_snapshot(batch, offering, teacher).snapshot

        self.assertEqual(snapshot.record_count, 5000)
        self.assertEqual(snapshot.records.count(), 5000)


class FeatureSnapshotPageTests(FeatureSnapshotTestCase):
    def test_anonymous_user_is_redirected_to_login(self):
        response = self.client.get(reverse("feature-snapshot-list"))

        self.assertRedirects(
            response,
            f"{reverse('login')}?next={reverse('feature-snapshot-list')}",
        )

    def test_teacher_only_sees_own_snapshots(self):
        teacher_a = self.make_user("teacher-a", "TEACHER")
        teacher_b = self.make_user("teacher-b", "TEACHER")
        offering_a, _ = self.make_enrollment(teacher_a, "S0001", class_code="A")
        offering_b, _ = self.make_enrollment(teacher_b, "S0002", class_code="B")
        batch_a = self.import_process_batch(teacher_a, offering_a, "S0001")
        batch_b = self.import_process_batch(teacher_b, offering_b, "S0002")
        self.build_snapshot(batch_a, offering_a, teacher_a)
        self.build_snapshot(batch_b, offering_b, teacher_b)
        self.client.force_login(teacher_a)

        response = self.client.get(reverse("feature-snapshot-list"))

        snapshot_a = apps.get_model("features", "FeatureSnapshot").objects.get(
            batch=batch_a
        )
        snapshot_b = apps.get_model("features", "FeatureSnapshot").objects.get(
            batch=batch_b
        )
        self.assertContains(response, f"#{snapshot_a.pk}")
        self.assertNotContains(response, f"#{snapshot_b.pk}")

    def test_snapshot_detail_shows_features_teacher_name_and_chinese_offering(self):
        teacher = self.make_user("teacher-name", "TEACHER")
        teacher.first_name = "林"
        teacher.last_name = "老师"
        teacher.save(update_fields=["first_name", "last_name"])
        offering, _ = self.make_enrollment(teacher, "S0001")
        batch = self.import_process_batch(teacher, offering)
        snapshot = self.build_snapshot(batch, offering, teacher).snapshot
        self.client.force_login(teacher)

        response = self.client.get(
            reverse("feature-snapshot-detail", args=[snapshot.pk])
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "作业完成率")
        self.assertContains(response, "林老师")
        self.assertContains(response, "2026-2027学年第一学期")
        self.assertContains(response, "程序设计基础")

    def test_teacher_cannot_open_another_teachers_snapshot_detail(self):
        teacher_a = self.make_user("teacher-detail-a", "TEACHER")
        teacher_b = self.make_user("teacher-detail-b", "TEACHER")
        offering, _ = self.make_enrollment(teacher_a, "S0001")
        batch = self.import_process_batch(teacher_a, offering)
        snapshot = self.build_snapshot(batch, offering, teacher_a).snapshot
        self.client.force_login(teacher_b)

        response = self.client.get(
            reverse("feature-snapshot-detail", args=[snapshot.pk])
        )

        self.assertEqual(response.status_code, 404)
