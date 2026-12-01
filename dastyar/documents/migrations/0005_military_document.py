from django.db import migrations
from django.db.models import Max

CODE = "military_service"
TITLE = "مدرک پایان خدمت / معافیت دائم (آقایان)"
SERVICE = "passport-renewal-adult"
REASON = "افزودن مدرک پایان خدمت / معافیت دائم (اختیاری، فقط آقایان) — تصمیم CTO، ۱ دسامبر ۲۰۲۶"


def add_military_item(apps, schema_editor):
    """هر دفتر نسخه جدید الگو می‌گیرد؛ نسخه‌های قبلی و پرونده‌های متصل به آن‌ها دست‌نخورده می‌مانند."""
    DocumentTemplate = apps.get_model("documents", "DocumentTemplate")
    TemplateItem = apps.get_model("documents", "TemplateItem")
    for current in DocumentTemplate.objects.filter(is_current=True, service__code=SERVICE):
        items = list(TemplateItem.objects.filter(template=current).order_by("order"))
        if any(i.code == CODE for i in items):
            continue
        last = DocumentTemplate.objects.filter(office=current.office, service=current.service).aggregate(v=Max("version"))["v"] or 0
        DocumentTemplate.objects.filter(pk=current.pk).update(is_current=False)
        new = DocumentTemplate.objects.create(office=current.office, service=current.service, version=last + 1, is_current=True,
                                              reason=REASON, published_by=current.published_by)
        for n, i in enumerate(items, start=1):
            TemplateItem.objects.create(template=new, code=i.code, title=i.title, is_required=i.is_required,
                                        multi_page=i.multi_page, order=n)
        TemplateItem.objects.create(template=new, code=CODE, title=TITLE, is_required=False, multi_page=True,
                                    order=len(items) + 1)


class Migration(migrations.Migration):

    dependencies = [("documents", "0004_document_reading"), ("services", "0001_initial")]

    operations = [migrations.RunPython(add_military_item, migrations.RunPython.noop)]
