import csv
import io
import shutil
import tempfile
from datetime import date, datetime
from zoneinfo import ZoneInfo

from django.apps import apps
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse


PROCESS_HEADERS = [
    "student_no",
    "course_offering_id",
    "observed_through_week",
    "data_updated_at",
    "assignment_completion_rate",
    "assignment_average_score",
    "late_submission_count",
    "missing_submission_count",
    "quiz_completion_rate",
    "quiz_average_score",
    "quiz_recent_delta",
    "attendance_rate",
    "absence_count",
    "midterm_score",
    "midterm_rank_percentile",
    "platform_active_days",
    "platform_study_minutes",
    "discussion_posts",
    "prior_course_average",
    "prior_failed_courses",
]

OUTCOME_HEADERS = [
    "student_no",
    "course_offering_id",
    "final_total_score",
    "published_at",
]


def process_row(student_no, offering_id):
    return {
        "student_no": student_no,
        "course_offering_id": str(offering_id),
        "observed_through_week": "8",
        "data_updated_at": "2026-10-24T12:00:00+08:00",
        "assignment_completion_rate": "0.90",
        "assignment_average_score": "82",
        "late_submission_count": "1",
        "missing_submission_count": "0",
        "quiz_completion_rate": "0.85",
        "quiz_average_score": "78",
        "quiz_recent_delta": "4",
        "attendance_rate": "0.93",
        "absence_count": "1",
        "midterm_score": "75",
        "midterm_rank_percentile": "0.62",
        "platform_active_days": "32",
        "platform_study_minutes": "640",
        "discussion_posts": "5",
        "prior_course_average": "76",
        "prior_failed_courses": "0",
    }


def csv_upload(headers, rows, name="process.csv"):
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=headers)
    writer.writeheader()
    writer.writerows(rows)
    return SimpleUploadedFile(
        name,
        buffer.getvalue().encode("utf-8"),
        content_type="text/csv",
    )


class ImportTestCase(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.media_root = tempfile.mkdtemp(prefix="grade-import-tests-")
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
            start_at=datetime(2026, 9, 1, 8, 0, tzinfo=tz),
            end_at=datetime(2026, 12, 20, 18, 0, tzinfo=tz),
            cutoff_at=datetime(2026, 10, 26, 23, 59, tzinfo=tz),
        )
        student = Student.objects.create(
            student_no=student_no,
            display_name=f"学生{student_no}",
        )
        Enrollment.objects.create(student=student, course_offering=offering)
        return offering


class ProcessImportTests(ImportTestCase):
    def test_valid_process_csv_creates_validated_batch_and_record(self):
        from data_imports.services import import_dataset

        teacher = self.make_user("teacher-a", "TEACHER")
        offering = self.make_enrollment(teacher, "S0001")
        upload = csv_upload(PROCESS_HEADERS, [process_row("S0001", offering.pk)])

        result = import_dataset(upload, "PROCESS", teacher)

        self.assertTrue(result.created)
        self.assertEqual(result.batch.status, "VALIDATED")
        self.assertEqual(result.batch.total_rows, 1)
        self.assertEqual(result.batch.valid_rows, 1)
        self.assertEqual(result.batch.invalid_rows, 0)
        self.assertEqual(result.batch.process_records.count(), 1)
        audit = apps.get_model("audit_logs", "AuditEvent").objects.get()
        self.assertEqual(audit.action, "IMPORT")
        self.assertEqual(audit.result, "SUCCESS")
        self.assertEqual(audit.actor, teacher)

    def test_chinese_process_headers_are_accepted(self):
        from data_imports.labels import PROCESS_HEADER_LABELS, PROCESS_HEADERS
        from data_imports.services import import_dataset

        teacher = self.make_user("teacher-chinese", "TEACHER")
        offering = self.make_enrollment(teacher, "S0001")
        english_row = process_row("S0001", offering.pk)
        chinese_row = {
            label: english_row[field]
            for field, label in zip(PROCESS_HEADERS, PROCESS_HEADER_LABELS)
        }

        result = import_dataset(
            csv_upload(PROCESS_HEADER_LABELS, [chinese_row]),
            "PROCESS",
            teacher,
        )

        self.assertEqual(result.batch.status, "VALIDATED")
        self.assertEqual(result.batch.valid_rows, 1)

    def test_process_import_accepts_matching_student_name(self):
        from data_imports.labels import PROCESS_HEADER_LABELS
        from data_imports.services import import_dataset

        teacher = self.make_user("teacher-name-match", "TEACHER")
        offering = self.make_enrollment(teacher, "S0001")
        row = process_row("S0001", offering.pk)
        chinese_row = {
            label: row[field]
            for field, label in zip(PROCESS_HEADERS, PROCESS_HEADER_LABELS)
        }
        headers = [
            PROCESS_HEADER_LABELS[0],
            "姓名",
            *PROCESS_HEADER_LABELS[1:],
        ]
        chinese_row["姓名"] = "学生S0001"

        result = import_dataset(
            csv_upload(headers, [chinese_row], name="named-process.csv"),
            "PROCESS",
            teacher,
        )

        self.assertEqual(result.batch.status, "VALIDATED")
        self.assertEqual(result.batch.valid_rows, 1)
        self.assertNotIn(
            "student_name",
            {
                field.name
                for field in result.batch.process_records.model._meta.fields
            },
        )

    def test_named_process_template_requires_student_name(self):
        from data_imports.labels import PROCESS_HEADER_LABELS
        from data_imports.services import import_dataset

        teacher = self.make_user("teacher-name-required", "TEACHER")
        offering = self.make_enrollment(teacher, "S0001")
        row = process_row("S0001", offering.pk)
        chinese_row = {
            label: row[field]
            for field, label in zip(PROCESS_HEADERS, PROCESS_HEADER_LABELS)
        }
        chinese_row["姓名"] = ""

        result = import_dataset(
            csv_upload(
                [
                    PROCESS_HEADER_LABELS[0],
                    "姓名",
                    *PROCESS_HEADER_LABELS[1:],
                ],
                [chinese_row],
                name="missing-name.csv",
            ),
            "PROCESS",
            teacher,
        )

        self.assertEqual(result.batch.status, "VALIDATION_FAILED")
        error = result.batch.errors.get()
        self.assertEqual(error.field_name, "student_name")
        self.assertEqual(error.error_code, "STUDENT_NAME_REQUIRED")

    def test_named_process_template_rejects_mismatched_student_name(self):
        from data_imports.labels import PROCESS_HEADER_LABELS
        from data_imports.services import import_dataset

        teacher = self.make_user("teacher-name-mismatch", "TEACHER")
        offering = self.make_enrollment(teacher, "S0001")
        row = process_row("S0001", offering.pk)
        chinese_row = {
            label: row[field]
            for field, label in zip(PROCESS_HEADERS, PROCESS_HEADER_LABELS)
        }
        chinese_row["姓名"] = "其他学生"

        result = import_dataset(
            csv_upload(
                [
                    PROCESS_HEADER_LABELS[0],
                    "姓名",
                    *PROCESS_HEADER_LABELS[1:],
                ],
                [chinese_row],
                name="mismatched-name.csv",
            ),
            "PROCESS",
            teacher,
        )

        self.assertEqual(result.batch.status, "VALIDATION_FAILED")
        error = result.batch.errors.get()
        self.assertEqual(error.field_name, "student_name")
        self.assertEqual(error.error_code, "STUDENT_NAME_MISMATCH")

    def test_invalid_score_rejects_batch_with_row_level_error(self):
        from data_imports.services import import_dataset

        teacher = self.make_user("teacher-a", "TEACHER")
        offering = self.make_enrollment(teacher, "S0001")
        row = process_row("S0001", offering.pk)
        row["assignment_average_score"] = "101"
        upload = csv_upload(PROCESS_HEADERS, [row])

        result = import_dataset(upload, "PROCESS", teacher)

        self.assertEqual(result.batch.status, "VALIDATION_FAILED")
        self.assertEqual(result.batch.process_records.count(), 0)
        error = result.batch.errors.get()
        self.assertEqual(error.row_number, 2)
        self.assertEqual(error.field_name, "assignment_average_score")
        self.assertEqual(error.error_code, "INVALID_SCORE_RANGE")

    def test_teacher_cannot_import_another_teachers_course(self):
        from data_imports.services import import_dataset

        owner = self.make_user("teacher-owner", "TEACHER")
        other = self.make_user("teacher-other", "TEACHER")
        offering = self.make_enrollment(owner, "S0001")
        upload = csv_upload(PROCESS_HEADERS, [process_row("S0001", offering.pk)])

        result = import_dataset(upload, "PROCESS", other)

        self.assertEqual(result.batch.status, "VALIDATION_FAILED")
        self.assertEqual(result.batch.errors.get().error_code, "FORBIDDEN_OFFERING")

    def test_repeated_file_hash_returns_existing_batch(self):
        from data_imports.services import import_dataset

        teacher = self.make_user("teacher-a", "TEACHER")
        offering = self.make_enrollment(teacher, "S0001")
        content = csv_upload(
            PROCESS_HEADERS,
            [process_row("S0001", offering.pk)],
        ).read()

        first = import_dataset(
            SimpleUploadedFile("first.csv", content, content_type="text/csv"),
            "PROCESS",
            teacher,
        )
        second = import_dataset(
            SimpleUploadedFile("second.csv", content, content_type="text/csv"),
            "PROCESS",
            teacher,
        )

        self.assertTrue(first.created)
        self.assertFalse(second.created)
        self.assertEqual(first.batch.pk, second.batch.pk)
        self.assertEqual(
            list(
                apps.get_model("audit_logs", "AuditEvent")
                .objects.values_list("result", flat=True)
            ),
            ["DUPLICATE", "SUCCESS"],
        )

    def test_non_csv_file_is_rejected_by_server(self):
        from data_imports.services import import_dataset

        teacher = self.make_user("teacher-a", "TEACHER")
        self.make_enrollment(teacher, "S0001")
        upload = SimpleUploadedFile(
            "process.txt",
            b"student_no,course_offering_id\nS0001,1\n",
            content_type="text/plain",
        )

        result = import_dataset(upload, "PROCESS", teacher)

        self.assertEqual(result.batch.status, "VALIDATION_FAILED")
        self.assertEqual(
            result.batch.errors.get().error_code,
            "INVALID_FILE_TYPE",
        )

    def test_forbidden_final_score_field_rejects_file(self):
        from data_imports.services import import_dataset

        teacher = self.make_user("teacher-a", "TEACHER")
        offering = self.make_enrollment(teacher, "S0001")
        headers = [*PROCESS_HEADERS, "final_total_score"]
        row = {**process_row("S0001", offering.pk), "final_total_score": "59"}

        result = import_dataset(
            csv_upload(headers, [row]),
            "PROCESS",
            teacher,
        )

        self.assertEqual(result.batch.status, "VALIDATION_FAILED")
        self.assertEqual(
            result.batch.errors.get().error_code,
            "FORBIDDEN_FEATURE_FIELD",
        )

    def test_observation_after_cutoff_week_is_rejected(self):
        from data_imports.services import import_dataset

        teacher = self.make_user("teacher-a", "TEACHER")
        offering = self.make_enrollment(teacher, "S0001")
        row = process_row("S0001", offering.pk)
        row["observed_through_week"] = "9"

        result = import_dataset(
            csv_upload(PROCESS_HEADERS, [row]),
            "PROCESS",
            teacher,
        )

        self.assertEqual(result.batch.status, "VALIDATION_FAILED")
        error = result.batch.errors.get()
        self.assertEqual(error.field_name, "observed_through_week")
        self.assertEqual(error.error_code, "INVALID_OBSERVATION_WEEK")

    def test_historical_outcome_creates_training_label_record(self):
        from data_imports.services import import_dataset

        teacher = self.make_user("teacher-a", "TEACHER")
        offering = self.make_enrollment(teacher, "S0001")
        row = {
            "student_no": "S0001",
            "course_offering_id": str(offering.pk),
            "final_total_score": "72.5",
            "published_at": "2026-12-21T09:00:00+08:00",
        }

        result = import_dataset(
            csv_upload(OUTCOME_HEADERS, [row]),
            "HISTORICAL_OUTCOME",
            teacher,
        )

        self.assertEqual(result.batch.status, "VALIDATED")
        self.assertEqual(result.batch.historical_outcomes.count(), 1)

    def test_chinese_outcome_headers_are_accepted(self):
        from data_imports.labels import OUTCOME_HEADER_LABELS
        from data_imports.services import import_dataset

        teacher = self.make_user("teacher-outcome-cn", "TEACHER")
        offering = self.make_enrollment(teacher, "S0001")
        row = {
            "学号": "S0001",
            "课程班ID": str(offering.pk),
            "期末总评成绩": "72.5",
            "成绩发布时间": "2026-12-21T09:00:00+08:00",
        }

        result = import_dataset(
            csv_upload(OUTCOME_HEADER_LABELS, [row]),
            "HISTORICAL_OUTCOME",
            teacher,
        )

        self.assertEqual(result.batch.status, "VALIDATED")
        self.assertEqual(result.batch.historical_outcomes.count(), 1)

    def test_followup_import_creates_result_record(self):
        from data_imports.services import import_dataset

        teacher = self.make_user("teacher-a", "TEACHER")
        offering = self.make_enrollment(teacher, "S0001")
        row = {
            "student_no": "S0001",
            "course_offering_id": str(offering.pk),
            "final_total_score": "58",
            "published_at": "2026-12-21T09:00:00+08:00",
        }

        result = import_dataset(
            csv_upload(OUTCOME_HEADERS, [row], name="followup.csv"),
            "FOLLOW_UP",
            teacher,
        )

        self.assertEqual(result.batch.status, "VALIDATED")
        self.assertEqual(result.batch.followup_results.count(), 1)

    def test_named_followup_template_validates_student_name(self):
        from data_imports.services import import_dataset

        teacher = self.make_user("teacher-followup-name", "TEACHER")
        offering = self.make_enrollment(teacher, "S0001")
        row = {
            "学号": "S0001",
            "姓名": "学生S0001",
            "课程班ID": str(offering.pk),
            "期末总评成绩": "58",
            "成绩发布时间": "2026-12-21T09:00:00+08:00",
        }

        result = import_dataset(
            csv_upload(
                ["学号", "姓名", "课程班ID", "期末总评成绩", "成绩发布时间"],
                [row],
                name="named-followup.csv",
            ),
            "FOLLOW_UP",
            teacher,
        )

        self.assertEqual(result.batch.status, "VALIDATED")
        self.assertEqual(result.batch.followup_results.count(), 1)

    def test_discussion_posts_are_not_limited_by_calendar_days(self):
        from data_imports.services import import_dataset

        teacher = self.make_user("teacher-a", "TEACHER")
        offering = self.make_enrollment(teacher, "S0001")
        row = process_row("S0001", offering.pk)
        row["discussion_posts"] = "1000"

        result = import_dataset(
            csv_upload(PROCESS_HEADERS, [row], name="discussion.csv"),
            "PROCESS",
            teacher,
        )

        self.assertEqual(result.batch.status, "VALIDATED")


class ImportPageTests(ImportTestCase):
    def test_anonymous_user_is_redirected_to_login(self):
        response = self.client.get(reverse("import-upload"))

        self.assertRedirects(
            response,
            f"{reverse('login')}?next={reverse('import-upload')}",
        )

    def test_teacher_can_upload_process_csv(self):
        teacher = self.make_user("teacher-a", "TEACHER")
        offering = self.make_enrollment(teacher, "S0001")
        self.client.force_login(teacher)
        upload = csv_upload(
            PROCESS_HEADERS,
            [process_row("S0001", offering.pk)],
        )

        response = self.client.post(
            reverse("import-upload"),
            {"import_type": "PROCESS", "file": upload},
        )

        batch = apps.get_model("data_imports", "DatasetBatch").objects.get()
        self.assertRedirects(
            response,
            reverse("import-batch-detail", args=[batch.pk]),
        )
        self.assertEqual(batch.status, "VALIDATED")

    def test_upload_page_uses_three_type_tabs_without_dropdown(self):
        teacher = self.make_user("teacher-tabs", "TEACHER")
        self.client.force_login(teacher)

        response = self.client.get(reverse("import-upload"))

        self.assertContains(response, "过程数据")
        self.assertContains(response, "历史结果")
        self.assertContains(response, "期末回验")
        self.assertNotContains(response, '<select name="import_type"')
        self.assertNotContains(response, "选择模板")

    def test_import_tab_selects_followup_type(self):
        teacher = self.make_user("teacher-followup-tab", "TEACHER")
        self.client.force_login(teacher)

        response = self.client.get(
            reverse("import-upload"),
            {"type": "FOLLOW_UP"},
        )

        self.assertEqual(response.context["selected_import_type"], "FOLLOW_UP")
        self.assertContains(
            response,
            'name="import_type" value="FOLLOW_UP"',
        )

    def test_upload_post_requires_csrf_token(self):
        teacher = self.make_user("csrf-teacher", "TEACHER")
        self.client.force_login(teacher)
        csrf_client = self.client_class(enforce_csrf_checks=True)
        csrf_client.force_login(teacher)

        response = csrf_client.post(
            reverse("import-upload"),
            {
                "import_type": "PROCESS",
                "file": csv_upload(PROCESS_HEADERS, []),
            },
        )

        self.assertEqual(response.status_code, 403)

    def test_teacher_history_excludes_other_teachers_batches(self):
        from data_imports.services import import_dataset

        teacher_a = self.make_user("teacher-a", "TEACHER")
        teacher_b = self.make_user("teacher-b", "TEACHER")
        offering_a = self.make_enrollment(teacher_a, "S0001", class_code="A")
        offering_b = self.make_enrollment(teacher_b, "S0002", class_code="B")
        import_dataset(
            csv_upload(
                PROCESS_HEADERS,
                [process_row("S0001", offering_a.pk)],
                name="teacher-a.csv",
            ),
            "PROCESS",
            teacher_a,
        )
        import_dataset(
            csv_upload(
                PROCESS_HEADERS,
                [process_row("S0002", offering_b.pk)],
                name="teacher-b.csv",
            ),
            "PROCESS",
            teacher_b,
        )
        self.client.force_login(teacher_a)

        response = self.client.get(reverse("import-batch-list"))

        self.assertContains(response, "teacher-a.csv")
        self.assertNotContains(response, "teacher-b.csv")

    def test_batch_operator_displays_teacher_name(self):
        from data_imports.services import import_dataset

        teacher = self.make_user("teacher-operator", "TEACHER")
        teacher.first_name = "陈"
        teacher.last_name = "老师"
        teacher.save(update_fields=["first_name", "last_name"])
        offering = self.make_enrollment(teacher, "S0001")
        result = import_dataset(
            csv_upload(
                PROCESS_HEADERS,
                [process_row("S0001", offering.pk)],
            ),
            "PROCESS",
            teacher,
        )
        self.client.force_login(teacher)

        batch_list = self.client.get(reverse("import-batch-list"))
        batch_detail = self.client.get(
            reverse("import-batch-detail", args=[result.batch.pk])
        )

        self.assertContains(batch_list, "陈老师")
        self.assertNotContains(batch_list, "teacher-operator")
        self.assertContains(batch_detail, "陈老师")
        self.assertNotContains(batch_detail, "teacher-operator")

    def test_process_template_contains_exact_headers(self):
        teacher = self.make_user("teacher-a", "TEACHER")
        self.client.force_login(teacher)

        response = self.client.get(
            reverse("import-template", args=["PROCESS"])
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.content.startswith(b"\xef\xbb\xbf"))
        self.assertEqual(
            response.content.decode("utf-8-sig").strip(),
            ",".join(
                (
                    "学号",
                    "姓名",
                    "课程班ID",
                    "数据截止周次",
                    "数据更新时间",
                    "作业完成率",
                    "作业平均分",
                    "迟交次数",
                    "缺交次数",
                    "测验完成率",
                    "测验平均分",
                    "最近测验变化",
                    "出勤率",
                    "缺勤次数",
                    "期中成绩",
                    "期中成绩百分位",
                    "平台活跃天数",
                    "平台学习时长（分钟）",
                    "讨论参与次数",
                    "前序课程平均分",
                    "前序不及格门次",
                )
            ),
        )

    def test_batch_error_displays_chinese_field_label(self):
        from data_imports.services import import_dataset

        teacher = self.make_user("teacher-error-copy", "TEACHER")
        offering = self.make_enrollment(teacher, "S0001")
        row = process_row("S0001", offering.pk)
        row["assignment_average_score"] = "101"
        result = import_dataset(
            csv_upload(PROCESS_HEADERS, [row]),
            "PROCESS",
            teacher,
        )
        self.client.force_login(teacher)

        response = self.client.get(
            reverse("import-batch-detail", args=[result.batch.pk])
        )

        self.assertContains(response, "作业平均分")

    def test_batch_pages_distinguish_total_and_error_rows(self):
        from data_imports.services import import_dataset

        teacher = self.make_user("teacher-batch-rows", "TEACHER")
        offering = self.make_enrollment(teacher, "S0001")
        row = process_row("S0001", offering.pk)
        row["assignment_average_score"] = "101"
        row["attendance_rate"] = "2"
        result = import_dataset(
            csv_upload(
                PROCESS_HEADERS,
                [row],
                name="row-errors.csv",
            ),
            "PROCESS",
            teacher,
        )
        self.client.force_login(teacher)

        batch_list = self.client.get(reverse("import-batch-list"))
        batch_detail = self.client.get(
            reverse("import-batch-detail", args=[result.batch.pk])
        )

        self.assertEqual(result.batch.total_rows, 1)
        self.assertEqual(result.batch.invalid_rows, 1)
        self.assertEqual(result.batch.errors.count(), 2)
        self.assertContains(batch_list, "文件总行数")
        self.assertContains(batch_list, "错误行数")
        self.assertContains(batch_detail, "文件总行数")
        self.assertContains(batch_detail, "错误行数")
        self.assertContains(batch_detail, "查看错误明细（1 行）")
        self.assertContains(batch_detail, "第 2 行")
        self.assertContains(batch_detail, "作业平均分")
        self.assertContains(batch_detail, "出勤率")
