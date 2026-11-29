from django import forms

from dastyar.core.models import EXCLUDED_THEME_COLORS, UserTheme, hex_color
from dastyar.customers.validators import validate_national_id


class NewCaseForm(forms.Form):
    service = forms.ModelChoiceField(label="نوع خدمت", queryset=None, empty_label=None)
    first_name_fa = forms.CharField(label="نام (فارسی)", max_length=100, required=False)
    last_name_fa = forms.CharField(
        label="نام خانوادگی (فارسی)", max_length=100, required=False,
        help_text="شماره پرونده با همین نام خانوادگی ساخته می‌شود؛ اگر گذرنامه نام فارسی ندارد خالی بگذارید.",
    )
    first_name_en = forms.CharField(label="نام (انگلیسی، مطابق گذرنامه)", max_length=100)
    last_name_en = forms.CharField(label="نام خانوادگی (انگلیسی، مطابق گذرنامه)", max_length=100)
    national_id = forms.CharField(
        label="کد ملی (اختیاری)", max_length=10, required=False, validators=[validate_national_id]
    )
    phone_mobile = forms.CharField(label="تلفن همراه", max_length=32, required=False)
    # تصمیم درباره مشتری احتمالاً تکراری: "" = هنوز تصمیم نگرفته، "new" = مشتری جدید، یا شناسه مشتری موجود
    customer_choice = forms.CharField(required=False, widget=forms.HiddenInput)

    def __init__(self, *args, services=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["service"].queryset = services
        for name in ("first_name_en", "last_name_en", "national_id", "phone_mobile"):
            self.fields[name].widget.attrs["class"] = "ltr"

    def clean_last_name_en(self):
        return self.cleaned_data["last_name_en"].strip().upper()

    def clean_first_name_en(self):
        return self.cleaned_data["first_name_en"].strip().upper()


class CustomerForm(forms.Form):
    first_name_fa = forms.CharField(label="نام (فارسی)", max_length=100)
    last_name_fa = forms.CharField(label="نام خانوادگی (فارسی)", max_length=100)
    first_name_en = forms.CharField(label="نام (انگلیسی)", max_length=100)
    last_name_en = forms.CharField(label="نام خانوادگی (انگلیسی)", max_length=100)
    national_id = forms.CharField(label="کد ملی", max_length=10, required=False, validators=[validate_national_id])
    phone_mobile = forms.CharField(label="تلفن همراه", max_length=32, required=False)
    phone_home = forms.CharField(label="تلفن منزل", max_length=32, required=False)
    email = forms.EmailField(label="ایمیل", required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in ("first_name_en", "last_name_en", "national_id", "phone_mobile", "phone_home", "email"):
            self.fields[name].widget.attrs["class"] = "ltr"


class UploadForm(forms.Form):
    file = forms.FileField(label="فایل (عکس یا PDF، حداکثر ۴۰ مگابایت)")


class ThemeForm(forms.ModelForm):
    class Meta:
        model = UserTheme
        fields = ("primary", "background", "text")
        labels = {"primary": "رنگ اصلی", "background": "رنگ زمینه", "text": "رنگ متن"}
        widgets = {
            "primary": forms.TextInput(attrs={"type": "color"}),
            "background": forms.TextInput(attrs={"type": "color"}),
            "text": forms.TextInput(attrs={"type": "color"}),
        }

    def clean(self):
        data = super().clean()
        for key in ("primary", "background", "text"):
            if key in data and data[key]:
                data[key] = data[key].upper()
                hex_color(data[key])
                if data[key] in EXCLUDED_THEME_COLORS:
                    self.add_error(key, "این رنگ در پالت اپ نیست.")
        return data
