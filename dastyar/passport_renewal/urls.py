from django.urls import path

from . import views

urlpatterns = [
    path("cases/<uuid:case_id>/form001/save/", views.save, name="form001_save"),
    path("cases/<uuid:case_id>/form001/accept/", views.accept, name="form001_accept"),
    path("cases/<uuid:case_id>/form001/review/", views.review, name="form001_review"),
    path("cases/<uuid:case_id>/form001/accept-reading/", views.accept_reading, name="form001_accept_reading"),
    path("cases/<uuid:case_id>/form001/reading/<int:attachment_id>/", views.reading_post, name="form001_reading"),
    path("cases/<uuid:case_id>/form001/licence/<int:attachment_id>/", views.licence_reading_post, name="form001_licence_reading"),
    path("cases/<uuid:case_id>/form001/ai-reading/<int:attachment_id>/", views.ai_reading_post, name="form001_ai_reading"),
    path("cases/<uuid:case_id>/form001/info-region/<int:attachment_id>/", views.info_region_image, name="form001_info_region"),
    path("cases/<uuid:case_id>/form001/info-region/<int:attachment_id>/set/", views.info_region_set, name="form001_info_region_set"),
    path("cases/<uuid:case_id>/form001/dismiss/", views.dismiss, name="form001_dismiss"),
    path("cases/<uuid:case_id>/form001/blank/", views.blank, name="form001_blank"),
    path("cases/<uuid:case_id>/form001/image/", views.image, name="form001_image"),
    path("cases/<uuid:case_id>/form001/approve/", views.approve, name="form001_approve"),
    path("cases/<uuid:case_id>/form001/print/", views.print_form, name="form001_print"),
    path("cases/<uuid:case_id>/form001/preview.png", views.preview, name="form001_preview"),
    path("cases/<uuid:case_id>/form001/versions/<int:number>/pdf/", views.version_pdf, name="form001_version_pdf"),
    path("cases/<uuid:case_id>/form001/versions/<int:number>/preview.png", views.version_preview, name="form001_version_preview"),
]
