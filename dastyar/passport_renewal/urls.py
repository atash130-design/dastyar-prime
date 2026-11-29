from django.urls import path

from . import views

urlpatterns = [
    path("cases/<uuid:case_id>/form001/save/", views.save, name="form001_save"),
    path("cases/<uuid:case_id>/form001/accept/", views.accept, name="form001_accept"),
    path("cases/<uuid:case_id>/form001/review/", views.review, name="form001_review"),
    path("cases/<uuid:case_id>/form001/blank/", views.blank, name="form001_blank"),
    path("cases/<uuid:case_id>/form001/image/", views.image, name="form001_image"),
    path("cases/<uuid:case_id>/form001/approve/", views.approve, name="form001_approve"),
]
