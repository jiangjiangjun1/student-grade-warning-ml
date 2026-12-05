from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render

from .forms import DatasetImportForm
from .models import DatasetBatch
from .services import (
    import_template_csv,
    import_dataset,
)


@login_required
def upload_dataset(request):
    selected_import_type = (
        request.POST.get("import_type")
        or request.GET.get("type")
        or DatasetBatch.ImportType.PROCESS
    )
    if selected_import_type not in DatasetBatch.ImportType.values:
        selected_import_type = DatasetBatch.ImportType.PROCESS
    form = DatasetImportForm(
        request.POST or None,
        request.FILES or None,
        initial={"import_type": selected_import_type},
    )
    if request.method == "POST" and form.is_valid():
        result = import_dataset(
            form.cleaned_data["file"],
            form.cleaned_data["import_type"],
            request.user,
        )
        if not result.created:
            messages.info(request, "该文件已导入，已打开原批次。")
        elif result.batch.status == DatasetBatch.Status.VALIDATED:
            messages.success(request, "文件校验通过。")
        else:
            messages.error(request, "文件校验失败，请查看错误明细。")
        return redirect("import-batch-detail", pk=result.batch.pk)
    return render(
        request,
        "data_imports/upload.html",
        {
            "form": form,
            "selected_import_type": selected_import_type,
            "selected_import_label": DatasetBatch.ImportType(
                selected_import_type
            ).label,
            "import_type_tabs": (
                (
                    DatasetBatch.ImportType.PROCESS,
                    DatasetBatch.ImportType.PROCESS.label,
                ),
                (
                    DatasetBatch.ImportType.HISTORICAL_OUTCOME,
                    DatasetBatch.ImportType.HISTORICAL_OUTCOME.label,
                ),
                (
                    DatasetBatch.ImportType.FOLLOW_UP,
                    DatasetBatch.ImportType.FOLLOW_UP.label,
                ),
            ),
        },
    )


@login_required
def batch_list(request):
    batches = DatasetBatch.objects.visible_to(request.user)
    return render(request, "data_imports/batch_list.html", {"batches": batches})


@login_required
def batch_detail(request, pk):
    batch = get_object_or_404(
        DatasetBatch.objects.visible_to(request.user),
        pk=pk,
    )
    return render(
        request,
        "data_imports/batch_detail.html",
        {"batch": batch, "errors": batch.errors.all()},
    )


@login_required
def download_template(request, import_type):
    try:
        content = import_template_csv(import_type)
    except ValueError:
        raise Http404

    response = HttpResponse(
        content,
        content_type="text/csv; charset=utf-8",
    )
    response["Content-Disposition"] = (
        f'attachment; filename="{import_type.lower()}-template.csv"'
    )
    return response
