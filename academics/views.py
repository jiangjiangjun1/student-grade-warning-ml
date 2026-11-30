from django.contrib.auth.decorators import login_required
from django.db.models import Count
from django.shortcuts import render

from .models import CourseOffering


@login_required
def my_courses(request):
    offerings = (
        CourseOffering.objects.visible_to(request.user)
        .select_related("term", "course", "teacher")
        .annotate(enrollment_count=Count("enrollments", distinct=True))
        .order_by("term__start_date", "course__code")
    )
    return render(request, "academics/my_courses.html", {"offerings": offerings})
