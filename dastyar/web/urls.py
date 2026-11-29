from django.urls import path

from . import views

urlpatterns = [
    path("", views.today, name="today"),
    path("cases/", views.case_list, name="case_list"),
    path("search/", views.case_search, name="case_search"),
    path("cases/new/", views.case_new, name="case_new"),
    path("cases/<uuid:case_id>/", views.case_detail, name="case_detail"),
    path("cases/<uuid:case_id>/status/", views.case_status, name="case_status"),
    path("cases/<uuid:case_id>/note/", views.case_note, name="case_note"),
    path("cases/<uuid:case_id>/assign/", views.case_assign, name="case_assign"),
    path("cases/<uuid:case_id>/customer/", views.customer_update, name="customer_update"),
    path("cases/<uuid:case_id>/documents/<int:doc_id>/upload/", views.document_upload, name="document_upload"),
    path("cases/<uuid:case_id>/documents/<int:doc_id>/reuse/", views.document_reuse, name="document_reuse"),
    path("cases/<uuid:case_id>/documents/<int:doc_id>/status/", views.document_status, name="document_status"),
    path("cases/<uuid:case_id>/files/<int:attachment_id>/", views.attachment_file, name="attachment_file"),
    path("cases/<uuid:case_id>/files/<int:attachment_id>/action/", views.attachment_action, name="attachment_action"),
    path("cases/<uuid:case_id>/files/<int:attachment_id>/preview/", views.attachment_preview, name="attachment_preview"),
    path("cases/<uuid:case_id>/files/<int:attachment_id>/pages/<int:page>.png", views.attachment_page, name="attachment_page"),
    path("cases/<uuid:case_id>/export/jpg/", views.export_jpg, name="export_jpg"),
    path("settings/", views.settings_view, name="settings"),
    path("help/", views.help_view, name="help"),
]
