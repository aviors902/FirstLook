from django.conf import settings
from django.urls import include, path

urlpatterns = [
    path(f"{settings.DASHBOARD_PATH}/", include("gallery.dashboard_urls")),
    path("", include("gallery.urls")),
]

handler403 = "gallery.views.error_403"
handler404 = "gallery.views.error_404"
handler500 = "gallery.views.error_500"
