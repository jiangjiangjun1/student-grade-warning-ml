from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
from django.contrib.auth import get_user_model
from django.db import transaction

from accounts.models import UserProfile
from academics.models import Course, CourseOffering, Enrollment, Student, Term
from data_imports.models import DatasetBatch, HistoricalOutcome
from features.models import FeatureRecord, FeatureSnapshot
from features.services import FEATURE_FIELDS


TARGET_FAILURE_RATE = 0.25

COURSE_CATALOG = (
    ("CS101", "程序设计基础", "专业必修"),
    ("CS201", "数据结构与算法", "专业必修"),
    ("CS202", "计算机组成原理", "专业必修"),
    ("CS203", "操作系统", "专业必修"),
    ("CS204", "计算机网络", "专业必修"),
    ("CS205", "数据库系统原理", "专业必修"),
    ("CS301", "软件工程", "专业必修"),
    ("CS302", "人工智能导论", "专业选修"),
    ("CS303", "机器学习基础", "专业选修"),
    ("CS304", "Web 应用开发", "专业选修"),
    ("CS305", "编译原理", "专业选修"),
    ("CS306", "信息安全基础", "专业选修"),
)

TERM_SPECS = (
    ("2025-AUTUMN", date(2025, 9, 1), date(2025, 12, 20)),
    ("2026-SPRING", date(2026, 2, 20), date(2026, 6, 20)),
    ("2026-AUTUMN", date(2026, 9, 1), date(2026, 12, 20)),
)

SURNAMES = (
    "王", "李", "张", "刘", "陈", "杨", "赵", "黄", "周", "吴",
    "徐", "孙", "胡", "朱", "高", "林", "何", "郭", "马", "罗",
    "梁", "宋", "郑", "谢", "韩", "唐", "冯", "于", "董", "萧",
    "程", "曹", "袁", "邓", "许", "傅", "沈", "曾", "彭", "吕",
)

GIVEN_NAMES = (
    "子涵", "梓轩", "雨桐", "浩然", "诗涵", "宇辰", "欣怡", "俊杰",
    "思远", "梦瑶", "嘉怡", "明轩", "佳宁", "博文", "雅琪", "天宇",
    "若曦", "子墨", "心怡", "睿泽", "语彤", "一凡", "嘉豪", "雨欣",
    "沐阳", "思琪", "晨曦", "安琪", "文博", "可欣", "泽宇", "婉清",
    "景行", "若琳", "书瑶", "志远", "佳琪", "逸飞", "诗雨", "承泽",
    "梦洁", "皓轩", "静怡", "梓萱", "亦辰", "诗琪", "远航", "雨泽",
    "思源", "嘉宁",
)


def generate_synthetic_dataframe(
    *,
    seed=42,
    student_count=1500,
    offering_count=24,
    record_count=5000,
):
    if student_count < 10 or offering_count < 3 or record_count < 20:
        raise ValueError("Synthetic data dimensions are too small")
    if record_count > student_count * offering_count:
        raise ValueError("Record count would create duplicate enrollments")

    rng = np.random.default_rng(seed)
    students = [
        _student_profile(seed, index)["student_no"]
        for index in range(student_count)
    ]
    offerings = []
    course_count = min(len(COURSE_CATALOG), offering_count)
    term_dates = [(start, end) for _, start, end in TERM_SPECS]
    for index in range(offering_count):
        term_index = index % 3
        course_index = index % course_count
        offerings.append(
            {
                "offering_key": f"SYN{seed:03d}-O{index:03d}",
                "term_index": term_index,
                "term_code": TERM_SPECS[term_index][0],
                "term_start_date": term_dates[term_index][0],
                "course_index": course_index,
            }
        )

    counts = [
        record_count // offering_count
        + (1 if index < record_count % offering_count else 0)
        for index in range(offering_count)
    ]
    rows = []
    for offering, count in zip(offerings, counts):
        for student_no in rng.choice(students, size=count, replace=False):
            rows.append({**offering, "student_no": str(student_no)})
    frame = pd.DataFrame(rows).sort_values(
        ["offering_key", "student_no"],
        ignore_index=True,
    )
    row_count = len(frame)

    assignment_completion = np.clip(rng.normal(0.82, 0.12, row_count), 0.15, 1)
    quiz_completion = np.clip(rng.normal(0.79, 0.14, row_count), 0.1, 1)
    attendance = np.clip(rng.normal(0.88, 0.09, row_count), 0.25, 1)
    assignment_score = np.clip(
        rng.normal(74, 11, row_count) + assignment_completion * 4,
        25,
        100,
    )
    quiz_score = np.clip(
        rng.normal(71, 12, row_count) + quiz_completion * 5,
        20,
        100,
    )
    midterm_score = np.clip(rng.normal(69, 14, row_count), 15, 100)

    risk_score = (
        3.4 * (0.8 - assignment_completion)
        + 2.8 * (0.8 - quiz_completion)
        + 3.2 * (0.88 - attendance)
        + (72 - assignment_score) / 20
        + (70 - quiz_score) / 24
        + (68 - midterm_score) / 30
        + rng.normal(0, 0.7, row_count)
    )
    intercept = _intercept_for_rate(risk_score, TARGET_FAILURE_RATE)
    probabilities = _sigmoid(risk_score + intercept)
    labels = (rng.random(row_count) < probabilities).astype(int)
    if labels.sum() == 0:
        labels[np.argmax(probabilities)] = 1
    if labels.sum() == row_count:
        labels[np.argmin(probabilities)] = 0

    final_scores = np.where(
        labels == 1,
        rng.integers(30, 60, row_count),
        rng.integers(60, 101, row_count),
    )
    frame["assignment_completion_rate"] = assignment_completion
    frame["assignment_average_score"] = assignment_score
    frame["late_submission_count"] = rng.poisson(1.1, row_count)
    frame["missing_submission_count"] = rng.poisson(0.8, row_count)
    frame["quiz_completion_rate"] = quiz_completion
    frame["quiz_average_score"] = quiz_score
    frame["quiz_recent_delta"] = np.clip(rng.normal(0, 7, row_count), -40, 40)
    frame["attendance_rate"] = attendance
    frame["absence_count"] = rng.poisson(1.4, row_count)
    frame["midterm_score"] = midterm_score
    frame["midterm_rank_percentile"] = np.clip(
        rng.normal(0.55, 0.2, row_count),
        0,
        1,
    )
    frame["platform_active_days"] = np.clip(
        rng.normal(30, 8, row_count),
        0,
        56,
    ).astype(int)
    frame["platform_study_minutes"] = np.clip(
        rng.normal(620, 180, row_count),
        0,
        3000,
    )
    frame["discussion_posts"] = rng.poisson(4.0, row_count)
    frame["prior_course_average"] = np.clip(
        rng.normal(75, 10, row_count),
        30,
        100,
    )
    frame["prior_failed_courses"] = rng.poisson(0.5, row_count)
    frame["label"] = labels
    frame["final_total_score"] = final_scores
    return frame


@transaction.atomic
def generate_synthetic_dataset(
    *,
    actor,
    seed=42,
    student_count=1500,
    offering_count=24,
    record_count=5000,
):
    frame = generate_synthetic_dataframe(
        seed=seed,
        student_count=student_count,
        offering_count=offering_count,
        record_count=record_count,
    )
    tz = ZoneInfo("Asia/Shanghai")
    term_dates = [(start, end) for _, start, end in TERM_SPECS]
    terms = [
        Term.objects.create(
            code=code,
            start_date=start,
            end_date=end,
            total_weeks=16,
        )
        for code, start, end in TERM_SPECS
    ]
    course_count = min(len(COURSE_CATALOG), offering_count)
    courses = [
        Course.objects.create(
            code=code,
            name=name,
            credits=3 if "Web" not in name else 2,
            course_type=course_type,
        )
        for code, name, course_type in COURSE_CATALOG[:course_count]
    ]
    offerings = {}
    for index in range(offering_count):
        term_index = index % 3
        course_index = index % course_count
        start_date, end_date = term_dates[term_index]
        key = f"SYN{seed:03d}-O{index:03d}"
        offerings[key] = CourseOffering.objects.create(
            term=terms[term_index],
            course=courses[course_index],
            class_code=f"{index + 1:02d}",
            teacher=actor,
            cutoff_week=8,
            start_at=datetime.combine(start_date, datetime.min.time(), tz),
            end_at=datetime.combine(
                end_date,
                datetime.max.time().replace(microsecond=0),
                tz,
            ),
            cutoff_at=datetime.combine(
                start_date + timedelta(weeks=8),
                datetime.max.time().replace(microsecond=0),
                tz,
            ),
        )

    student_profiles = [
        _student_profile(seed, index)
        for index in range(student_count)
    ]
    students = Student.objects.bulk_create(
        [
            Student(
                student_no=profile["student_no"],
                display_name=profile["display_name"],
            )
            for profile in student_profiles
        ]
    )
    student_map = {student.student_no: student for student in students}
    enrollment_rows = []
    for row in frame.itertuples():
        offering = offerings[row.offering_key]
        enrollment_rows.append(
            (
                row.student_no,
                offering.pk,
                Enrollment(
                    student=student_map[row.student_no],
                    course_offering=offering,
                ),
            )
        )
    enrollments = Enrollment.objects.bulk_create(
        [enrollment for _, _, enrollment in enrollment_rows]
    )
    enrollment_map = {
        (student_no, offering_id): enrollment
        for (student_no, offering_id, _), enrollment in zip(
            enrollment_rows,
            enrollments,
        )
    }

    snapshots = {}
    offering_counts = (
        frame.groupby("offering_key").size().astype(int).to_dict()
    )
    for index, (offering_key, offering) in enumerate(offerings.items()):
        row_count = offering_counts[offering_key]
        batch = DatasetBatch.objects.create(
            import_type=DatasetBatch.ImportType.PROCESS,
            uploaded_by=actor,
            source_file=f"dataset_batches/synthetic-{seed}-{index}.csv",
            original_filename=f"synthetic-{seed}-{index}.csv",
            file_sha256=f"{seed:02d}{index:062d}",
            file_size=row_count,
            status=DatasetBatch.Status.FEATURE_READY,
            total_rows=row_count,
            valid_rows=row_count,
            invalid_rows=0,
        )
        snapshots[offering_key] = FeatureSnapshot.objects.create(
            batch=batch,
            course_offering=offering,
            cutoff_at=offering.cutoff_at,
            schema_version="v1",
            feature_names=list(FEATURE_FIELDS),
            status=FeatureSnapshot.Status.READY,
            created_by=actor,
        )

    feature_records = []
    for row in frame.itertuples(index=False):
        offering = offerings[row.offering_key]
        enrollment = enrollment_map[(row.student_no, offering.pk)]
        feature_records.append(
            FeatureRecord(
                snapshot=snapshots[row.offering_key],
                enrollment=enrollment,
                features={field: float(getattr(row, field)) for field in FEATURE_FIELDS},
                completeness=1,
                is_insufficient=False,
            )
        )
    FeatureRecord.objects.bulk_create(feature_records, batch_size=1000)

    outcome_batch = DatasetBatch.objects.create(
        import_type=DatasetBatch.ImportType.HISTORICAL_OUTCOME,
        uploaded_by=actor,
        source_file=f"dataset_batches/synthetic-{seed}-outcomes.csv",
        original_filename=f"synthetic-{seed}-outcomes.csv",
        file_sha256=f"{seed:02d}" + "9" * 62,
        file_size=record_count,
        status=DatasetBatch.Status.VALIDATED,
        total_rows=record_count,
        valid_rows=record_count,
        invalid_rows=0,
    )
    outcomes = []
    for row in frame.itertuples(index=False):
        offering = offerings[row.offering_key]
        enrollment = enrollment_map[(row.student_no, offering.pk)]
        outcomes.append(
            HistoricalOutcome(
                batch=outcome_batch,
                enrollment=enrollment,
                final_total_score=row.final_total_score,
                published_at=offering.end_at + timedelta(days=1),
            )
        )
    HistoricalOutcome.objects.bulk_create(outcomes, batch_size=1000)
    for offering_key, snapshot in snapshots.items():
        snapshot.record_count = int((frame["offering_key"] == offering_key).sum())
        snapshot.save(update_fields=["record_count", "updated_at"])

    return {
        "seed": seed,
        "students": student_count,
        "offerings": offering_count,
        "records": record_count,
        "failure_rate": float(frame["label"].mean()),
        "data_fingerprint": _data_fingerprint(frame),
    }


def _intercept_for_rate(risk_score, target_rate):
    low, high = -20.0, 20.0
    for _ in range(60):
        middle = (low + high) / 2
        if _sigmoid(risk_score + middle).mean() < target_rate:
            low = middle
        else:
            high = middle
    return (low + high) / 2


def _sigmoid(values):
    return 1 / (1 + np.exp(-values))


def _data_fingerprint(frame):
    columns = ["student_no", "offering_key", "label", *FEATURE_FIELDS]
    payload = frame[columns].sort_values(
        ["offering_key", "student_no"]
    ).to_csv(index=False)
    import hashlib

    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _student_profile(seed, index):
    enrollment_year = 2022 + index % 4
    class_index = index // 40 + 1
    serial = index % 40 + 1
    surname = SURNAMES[index % len(SURNAMES)]
    given_name = GIVEN_NAMES[
        (index * 7 + index // len(SURNAMES) + seed) % len(GIVEN_NAMES)
    ]
    return {
        "student_no": (
            f"{enrollment_year}01{class_index:02d}{serial:02d}"
        ),
        "display_name": f"{surname}{given_name}",
    }
