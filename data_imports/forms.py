from django import forms

from .models import DatasetBatch


class DatasetImportForm(forms.Form):
    import_type = forms.ChoiceField(
        label="导入类型",
        choices=DatasetBatch.ImportType.choices,
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    file = forms.FileField(
        label="CSV 文件",
        widget=forms.ClearableFileInput(
            attrs={"accept": ".csv,text/csv", "class": "form-input"}
        ),
    )
