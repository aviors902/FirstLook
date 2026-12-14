from django.conf import settings

from .models import SiteSettings


def site(request):
    return {
        "site": SiteSettings.load(),
        "max_upload_mb": settings.MAX_UPLOAD_MB,
        "max_files_per_upload": settings.MAX_FILES_PER_UPLOAD,
    }
