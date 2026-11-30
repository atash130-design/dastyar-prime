from django.urls import path

from . import views

urlpatterns = [
    path("cases/<uuid:case_id>/finance/entry/", views.entry_add, name="finance_entry_add"),
    path("cases/<uuid:case_id>/finance/entry/<int:entry_id>/amend/", views.entry_amend, name="finance_entry_amend"),
    path("cases/<uuid:case_id>/finance/entry/<int:entry_id>/void/", views.entry_void, name="finance_entry_void"),
    path("cases/<uuid:case_id>/finance/payment/", views.payment_add, name="finance_payment_add"),
    path("cases/<uuid:case_id>/finance/payment/<int:payment_id>/void/", views.payment_void, name="finance_payment_void"),
    path("cases/<uuid:case_id>/finance/share/", views.share_set, name="finance_share_set"),
    path("cases/<uuid:case_id>/finance/settle/", views.settle, name="finance_settle"),
    path("finance/daily/", views.daily, name="finance_daily"),
]
