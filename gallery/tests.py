import io
import shutil
import tempfile

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from .models import Photo, SiteSettings, normalize_key

TMP_MEDIA = tempfile.mkdtemp()


def jpeg_bytes(size=(800, 600), color=(200, 100, 150)):
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, "JPEG")
    return buf.getvalue()


@override_settings(
    MEDIA_ROOT=TMP_MEDIA,
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}},
    STORAGES={
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    },
)
class GalleryTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TMP_MEDIA, ignore_errors=True)

    def setUp(self):
        from django.core.cache import cache

        cache.clear()
        self.site = SiteSettings.load()

    def join(self):
        return self.client.get(reverse("gallery:join_with_key", args=[normalize_key(self.site.access_key)]))

    def upload(self, data=None, name="party.jpg"):
        f = SimpleUploadedFile(name, data or jpeg_bytes(), content_type="image/jpeg")
        return self.client.post(reverse("gallery:upload"), {"photos": [f]}, HTTP_X_REQUESTED_WITH="fetch")

    # --- access ---
    def test_gallery_requires_access(self):
        response = self.client.get(reverse("gallery:home"))
        self.assertRedirects(response, reverse("gallery:join") + "?next=%2F", fetch_redirect_response=False)

    def test_qr_link_grants_access_and_strips_key(self):
        response = self.join()
        self.assertRedirects(response, reverse("gallery:home"))
        self.assertEqual(self.client.get(reverse("gallery:home")).status_code, 200)

    def test_manual_code_is_forgiving(self):
        code = self.site.access_key.lower().replace("-", " ")
        response = self.client.post(reverse("gallery:join"), {"code": code})
        self.assertRedirects(response, reverse("gallery:home"))

    def test_wrong_code_and_lockout(self):
        from django.conf import settings

        for _ in range(settings.GUEST_MAX_ATTEMPTS):
            self.client.post(reverse("gallery:join"), {"code": "WRONG-CODE-1234"})
        response = self.client.post(reverse("gallery:join"), {"code": self.site.access_key})
        self.assertEqual(response.status_code, 429)

    def test_rotating_key_signs_guests_out(self):
        self.join()
        self.site.rotate_key()
        response = self.client.get(reverse("gallery:home"))
        self.assertEqual(response.status_code, 302)

    # --- uploads ---
    def test_upload_creates_resized_photo_without_exif(self):
        self.join()
        response = self.upload(jpeg_bytes((5000, 3000)))
        self.assertEqual(response.status_code, 200, response.content)
        photo = Photo.objects.get()
        self.assertEqual(max(photo.width, photo.height), 2560)
        with photo.image.open("rb") as fh:
            self.assertFalse(Image.open(fh).getexif())
        self.assertEqual(self.client.get(reverse("gallery:photo_thumb", args=[photo.pk])).status_code, 200)

    def test_rejects_non_images(self):
        self.join()
        response = self.upload(b"not an image at all", name="evil.jpg")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(Photo.objects.count(), 0)

    def test_uploads_can_be_closed(self):
        self.join()
        self.site.allow_uploads = False
        self.site.save()
        self.assertEqual(self.upload().status_code, 403)

    # --- moderation ---
    def test_hidden_photos_are_not_served_to_guests(self):
        self.join()
        self.upload()
        photo = Photo.objects.get()
        photo.is_hidden = True
        photo.save()
        self.assertEqual(self.client.get(reverse("gallery:photo_full", args=[photo.pk])).status_code, 404)

    def test_admin_can_delete_photos(self):
        self.join()
        self.upload()
        photo = Photo.objects.get()
        path = photo.image.path
        admin = get_user_model().objects.create_superuser("boss", "", "a-very-long-password-1")
        self.client.force_login(admin)
        response = self.client.post(reverse("dashboard:photos_action"), {"action": "delete", "ids": [str(photo.pk)]})
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Photo.objects.exists())
        import os

        self.assertFalse(os.path.exists(path))

    def test_dashboard_requires_staff(self):
        response = self.client.get(reverse("dashboard:photos"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("dashboard:login"), response["Location"])

    def test_dashboard_pages_render(self):
        admin = get_user_model().objects.create_superuser("boss", "", "a-very-long-password-1")
        self.client.force_login(admin)
        for name in ("photos", "appearance", "access", "print", "password", "qr_png", "qr_svg"):
            self.assertEqual(self.client.get(reverse(f"dashboard:{name}")).status_code, 200, name)

    def test_theme_css_rejects_injection(self):
        self.site.primary_color = "red;}body{display:none"
        SiteSettings.objects.filter(pk=1).update(primary_color=self.site.primary_color)
        css = self.client.get(reverse("gallery:theme")).content.decode()
        self.assertNotIn("display:none", css)
        self.assertIn("--primary: #db2777", css)

    def test_security_headers(self):
        response = self.client.get(reverse("gallery:join"))
        self.assertIn("default-src 'self'", response["Content-Security-Policy"])
        self.assertEqual(response["Referrer-Policy"], "same-origin")


@override_settings(
    MEDIA_ROOT=TMP_MEDIA,
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}},
    STORAGES={
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    },
)
class PentestFixTests(TestCase):
    """Regression tests for the December 2026 penetration test findings."""

    def setUp(self):
        from django.core.cache import cache

        cache.clear()
        self.site = SiteSettings.load()
        self.admin = get_user_model().objects.create_superuser("boss", "", "a-very-long-password-1")
        self.login_url = reverse("dashboard:login")

    def bad_login(self, **extra):
        return self.client.post(self.login_url, {"username": "boss", "password": "wrong"}, **extra)

    # F1
    def test_login_page_reveals_no_deployment_details(self):
        html = self.client.get(self.login_url).content.decode()
        self.assertNotIn("changepassword", html)
        self.assertNotIn("docker", html.lower())

    # F4 - spoofed X-Forwarded-For can't create fresh rate-limit buckets
    @override_settings(BEHIND_PROXY=True, TRUSTED_PROXIES=[])
    def test_spoofed_forwarded_for_does_not_reset_the_limit(self):
        from django.conf import settings

        for i in range(settings.ADMIN_MAX_ATTEMPTS):
            self.bad_login(HTTP_X_FORWARDED_FOR=f"6.6.6.{i}, 198.51.100.7", REMOTE_ADDR="10.0.0.2")
        response = self.bad_login(HTTP_X_FORWARDED_FOR="9.9.9.9, 198.51.100.7", REMOTE_ADDR="10.0.0.2")
        self.assertEqual(response.status_code, 429)

    # F4 - other people's failures never lock out a known admin browser
    def test_known_device_is_not_locked_out_by_others(self):
        from django.conf import settings

        self.client.post(self.login_url, {"username": "boss", "password": "a-very-long-password-1"})
        self.client.post(reverse("dashboard:logout"))
        attacker = self.client_class()
        for _ in range(settings.ADMIN_MAX_ATTEMPTS + 1):
            attacker.post(self.login_url, {"username": "boss", "password": "wrong"})
        self.assertEqual(attacker.post(self.login_url, {"username": "boss", "password": "x"}).status_code, 429)
        response = self.client.post(self.login_url, {"username": "boss", "password": "a-very-long-password-1"})
        self.assertEqual(response.status_code, 302)

    def test_username_limit_stops_distributed_guessing(self):
        from django.conf import settings

        for i in range(settings.ADMIN_USER_MAX_ATTEMPTS):
            self.bad_login(REMOTE_ADDR=f"198.51.100.{i}")
        self.assertEqual(self.bad_login(REMOTE_ADDR="203.0.113.99").status_code, 429)

    # F4 - guests: wrong-code spam on a shared IP can't block the real (random) code
    def test_guests_with_the_real_code_get_in_during_a_lockout(self):
        from django.conf import settings

        for _ in range(settings.GUEST_MAX_ATTEMPTS):
            self.client.post(reverse("gallery:join"), {"code": "WRONG-WRONG-1"})
        self.assertEqual(self.client.post(reverse("gallery:join"), {"code": "WRONG-WRONG-2"}).status_code, 429)
        response = self.client.post(reverse("gallery:join"), {"code": self.site.access_key})
        self.assertRedirects(response, reverse("gallery:home"))

    def test_weak_custom_code_stays_locked(self):
        from django.conf import settings

        self.site.rotate_key("JACOBSEJIN")
        for _ in range(settings.GUEST_MAX_ATTEMPTS):
            self.client.post(reverse("gallery:join"), {"code": "WRONGCODE"})
        self.assertEqual(self.client.post(reverse("gallery:join"), {"code": "JACOBSEJIN"}).status_code, 429)

    # F3
    def test_no_wildcard_cors(self):
        from django.conf import settings

        self.assertFalse(settings.WHITENOISE_ALLOW_ALL_ORIGINS)
        for response in (self.client.get(reverse("gallery:theme")), self.client.get(self.login_url)):
            self.assertNotIn("Access-Control-Allow-Origin", response)

    # F2
    @override_settings(SECURE_HSTS_SECONDS=31536000)
    def test_hsts_sent_over_https(self):
        response = self.client.get(self.login_url, secure=True)
        self.assertIn("max-age=31536000", response["Strict-Transport-Security"])

    # Untrusted peers can't fake HTTPS or their address
    @override_settings(BEHIND_PROXY=True, TRUSTED_PROXIES=["10.0.0.2"], SECURE_PROXY_SSL_HEADER=("HTTP_X_FORWARDED_PROTO", "https"))
    def test_forwarded_headers_from_untrusted_peer_are_dropped(self):
        from .access import client_ip
        from .middleware import ProxyHeadersMiddleware

        seen = {}

        def view(request):
            seen["ip"], seen["secure"] = client_ip(request), request.is_secure()
            from django.http import HttpResponse

            return HttpResponse()

        from django.test import RequestFactory

        req = RequestFactory().get("/", HTTP_X_FORWARDED_FOR="6.6.6.6", HTTP_X_FORWARDED_PROTO="https", REMOTE_ADDR="10.0.0.50")
        ProxyHeadersMiddleware(view)(req)
        self.assertEqual(seen, {"ip": "10.0.0.50", "secure": False})
