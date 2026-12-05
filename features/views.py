from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, render

from .models import FeatureSnapshot


@login_required
def snapshot_list(request):
    snapshots = FeatureSnapshot.objects.visible_to(request.user).select_related(
        "batch",
        "course_offering__course",
        "course_offering__term",
        "created_by",
    )
    return render(
        request,
        "features/snapshot_list.html",
        {"snapshots": snapshots},
    )


@login_required
def snapshot_detail(request, pk):
    snapshot = get_object_or_404(
        FeatureSnapshot.objects.visible_to(request.user).select_related(
            "batch",
            "course_offering__course",
            "course_offering__term",
            "created_by",
        ),
        pk=pk,
    )
    records = list(
        snapshot.records.select_related("enrollment__student").order_by(
            "enrollment__student__student_no"
        )
    )
    query = request.GET.get("q", "").strip()
    if query:
        records = [
            record
            for record in records
            if (
                query.lower()
                in record.enrollment.student.student_no.lower()
                or query.lower()
                in record.enrollment.student.display_name.lower()
            )
        ]

    selected_record = next(
        (
            record
            for record in records
            if str(record.pk) == request.GET.get("record")
        ),
        records[0] if records else None,
    )
    feature_schema = []
    for field in snapshot.feature_names:
        present_count = sum(
            1
            for record in records
            if record.features.get(field) not in (None, "")
        )
        feature_schema.append(
            {
                "field": field,
                "coverage": (
                    present_count / len(records) * 100 if records else 0
                ),
            }
        )
    selected_values = (
        [
            {
                "field": field,
                "value": selected_record.features.get(field, "—"),
            }
            for field in snapshot.feature_names
        ]
        if selected_record
        else []
    )
    return render(
        request,
        "features/snapshot_detail.html",
        {
            "snapshot": snapshot,
            "records": records,
            "selected_record": selected_record,
            "feature_schema": feature_schema,
            "selected_values": selected_values,
            "query": query,
        },
    )
