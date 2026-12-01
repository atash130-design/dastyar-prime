from django.urls import path

from . import views

urlpatterns = [
    path("backup/", views.backup_page, name="backup_page"),
    path("backup/office-export/", views.office_export_download, name="backup_office_export"),
    path("cases/<uuid:case_id>/archive/retry/", views.archive_retry, name="archive_retry"),
    path("cases/<uuid:case_id>/export/case/", views.case_export_download, name="case_export"),
    path("cases/<uuid:case_id>/archive/file/", views.archive_file, name="archive_file"),
]
