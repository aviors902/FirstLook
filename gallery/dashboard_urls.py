from django.urls import path

from . import dashboard_views as views

app_name = "dashboard"

urlpatterns = [
    path("", views.photos, name="photos"),
    path("login/", views.login_view, name="login"),
    path("logout/", views.logout_view, name="logout"),
    path("photos/action/", views.photos_action, name="photos_action"),
    path("photos/<uuid:pk>/original/", views.photo_original, name="photo_original"),
    path("photos/download-all/", views.download_all, name="download_all"),
    path("appearance/", views.appearance, name="appearance"),
    path("access/", views.access_settings, name="access"),
    path("access/qr.png", views.qr_code, {"fmt": "png"}, name="qr_png"),
    path("access/qr.svg", views.qr_code, {"fmt": "svg"}, name="qr_svg"),
    path("access/print/", views.print_card, name="print"),
    path("password/", views.PasswordView.as_view(), name="password"),
]
