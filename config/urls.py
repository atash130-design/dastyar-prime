from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path

from dastyar.core.auth import LockoutAuthenticationForm

urlpatterns = [
    path("login/", auth_views.LoginView.as_view(
        redirect_authenticated_user=True, authentication_form=LockoutAuthenticationForm
    ), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("admin/", admin.site.urls),
    path("", include("dastyar.web.urls")),
    path("", include("dastyar.passport_renewal.urls")),
    path("", include("dastyar.finance.urls")),
    path("", include("dastyar.fulfilment.urls")),
    path("", include("dastyar.backup.urls")),
]
