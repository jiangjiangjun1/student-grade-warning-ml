from django import forms

from .models import DatasetBatch


class DatasetImportForm(forms.Form):
    import_type = forms.ChoiceField(
        choices=DatasetBatch.ImportType.choices,
        widget=forms.HiddenInput,
    )
    file = forms.FileField(
        label="CSV 文件",
        widget=forms.ClearableFileInput(
            attrs={"accept": ".csv,text/csv", "class": "form-input"}
        ),
    )
