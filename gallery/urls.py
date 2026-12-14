from django.urls import path

from . import views

app_name = "gallery"

urlpatterns = [
    path("", views.home, name="home"),
    path("join/", views.join, name="join"),
    path("join/<str:key>/", views.join, name="join_with_key"),
    path("leave/", views.leave, name="leave"),
    path("upload/", views.upload, name="upload"),
    path("photo/<uuid:pk>/thumb/", views.photo_file, {"kind": "thumb"}, name="photo_thumb"),
    path("photo/<uuid:pk>/full/", views.photo_file, {"kind": "full"}, name="photo_full"),
    path("photo/<uuid:pk>/report/", views.report, name="report"),
    path("theme.css", views.theme_css, name="theme"),
    path("assets/<str:folder>/<str:filename>", views.asset, name="asset"),
    path("healthz", views.healthz, name="healthz"),
]
