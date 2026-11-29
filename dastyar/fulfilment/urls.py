from django.urls import path

from . import views

urlpatterns = [
    path("cases/<uuid:case_id>/fulfilment/receipt/", views.receipt_save, name="fulfilment_receipt_save"),
    path("cases/<uuid:case_id>/fulfilment/receipt/file/", views.receipt_file, name="fulfilment_receipt_file"),
    path("cases/<uuid:case_id>/fulfilment/shipment/", views.shipment_add, name="fulfilment_shipment_add"),
    path("cases/<uuid:case_id>/fulfilment/shipment/<int:shipment_id>/void/", views.shipment_void, name="fulfilment_shipment_void"),
    path("cases/<uuid:case_id>/fulfilment/letter/", views.letter_add, name="fulfilment_letter_add"),
    path("cases/<uuid:case_id>/fulfilment/letter/<int:letter_id>/file/", views.letter_file, name="fulfilment_letter_file"),
    path("cases/<uuid:case_id>/fulfilment/followup/", views.followup_add, name="fulfilment_followup_add"),
    path("cases/<uuid:case_id>/fulfilment/followup/<int:followup_id>/done/", views.followup_done, name="fulfilment_followup_done"),
    path("cases/<uuid:case_id>/print/<str:kind>/", views.print_page, name="print_page"),
    path("followups/", views.followups, name="followups"),
]
