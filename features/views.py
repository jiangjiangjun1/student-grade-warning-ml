from django.contrib.auth.decorators import login_required
from django.shortcuts import render

from .models import FeatureSnapshot


@login_required
def snapshot_list(request):
    snapshots = FeatureSnapshot.objects.visible_to(request.user)
    return render(
        request,
        "features/snapshot_list.html",
        {"snapshots": snapshots},
    )
