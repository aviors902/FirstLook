"""Administrator dashboard: moderation, appearance and guest access."""
import io
import logging
import tempfile
import zipfile

import qrcode
import qrcode.image.svg
from django import forms
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.views import PasswordChangeView
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from . import access
from .access import staff_required
from .forms import AccessForm, AppearanceForm, CustomKeyForm, FontUploadForm
from .models import CustomFont, Photo, SiteSettings, normalize_key

log = logging.getLogger(__name__)


# --- Sign in / out ------------------------------------------------------------

class StaffAuthenticationForm(AuthenticationForm):
    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        if not user.is_staff:
            raise forms.ValidationError("This account can't manage the gallery.", code="not_staff")


def _login_buckets(request, username):
    """
    The failure counters that apply to a sign-in attempt, as (scope, id, limit).

    - A browser that has signed in as this user before (known-device cookie) only
      counts its own failures, so nobody else can lock the real admin out.
    - Anyone else is limited per IP address, and per username across all addresses
      so guessing from many addresses at once is also stopped.
    """
    device = access.known_device(request, username or None)
    if device:
        return [("admin-device", device, settings.ADMIN_MAX_ATTEMPTS)]
    buckets = [("admin-ip", access.client_ip(request), settings.ADMIN_MAX_ATTEMPTS)]
    if username:
        buckets.append(("admin-user", username.lower(), settings.ADMIN_USER_MAX_ATTEMPTS))
    return buckets


@never_cache
def login_view(request):
    if request.user.is_authenticated and request.user.is_staff:
        return redirect("dashboard:photos")

    username = (request.POST.get("username") or "").strip()[:150] if request.method == "POST" else ""
    form = StaffAuthenticationForm(request, data=request.POST or None)
    buckets = _login_buckets(request, username)
    locked = any(access.is_locked_out(*bucket) for bucket in buckets)

    if request.method == "POST" and not locked:
        if form.is_valid():
            for scope, ident, _ in buckets:
                access.clear_failures(scope, ident)
            user = form.get_user()
            login(request, user)
            target = request.POST.get("next", "")
            if not url_has_allowed_host_and_scheme(
                target, allowed_hosts={request.get_host()}, require_https=request.is_secure()
            ):
                target = reverse("dashboard:photos")
            response = redirect(target)
            access.remember_device(response, user)
            return response
        for scope, ident, _ in buckets:
            access.record_failure(scope, ident)
        log.warning("Failed dashboard login from %s", access.describe_client(request))
        locked = any(access.is_locked_out(*bucket) for bucket in buckets)

    status = 429 if locked else 200
    return render(
        request,
        "gallery/dashboard/login.html",
        {"form": form, "locked": locked, "lockout_minutes": settings.LOCKOUT_MINUTES, "next": request.GET.get("next", "")},
        status=status,
    )


@require_POST
def logout_view(request):
    logout(request)
    messages.info(request, "You've been signed out.")
    return redirect("dashboard:login")


# --- Photos / moderation ---------------------------------------------------------

FILTERS = {
    "all": Q(),
    "visible": Q(is_hidden=False),
    "hidden": Q(is_hidden=True),
    "reported": Q(report_count__gt=0),
}


@staff_required
def photos(request):
    current = request.GET.get("show", "all")
    if current not in FILTERS:
        current = "all"
    qs = Photo.objects.filter(FILTERS[current])
    if current == "reported":
        qs = qs.order_by("-report_count", "-created_at")
    page = Paginator(qs, 120).get_page(request.GET.get("page"))
    counts = {name: Photo.objects.filter(q).count() for name, q in FILTERS.items()}
    return render(
        request,
        "gallery/dashboard/photos.html",
        {"page": page, "current": current, "counts": counts, "section": "photos"},
    )


@staff_required
@require_POST
def photos_action(request):
    action = request.POST.get("action")
    ids = request.POST.getlist("ids")
    back = reverse("dashboard:photos") + "?show=" + request.POST.get("show", "all")
    if request.POST.get("page"):
        back += "&page=" + request.POST["page"]

    valid_ids = []
    for value in ids:
        try:
            valid_ids.append(Photo._meta.pk.to_python(value))
        except Exception:
            continue
    if not valid_ids:
        messages.error(request, "Select at least one photo first.")
        return redirect(back)

    qs = Photo.objects.filter(pk__in=valid_ids)
    n = qs.count()
    label = f"{n} photo{'s' if n != 1 else ''}"
    if action == "hide":
        qs.update(is_hidden=True)
        messages.success(request, f"Hid {label} from guests.")
    elif action == "show":
        qs.update(is_hidden=False)
        messages.success(request, f"{label.capitalize()} visible to guests again.")
    elif action == "clear_reports":
        qs.update(report_count=0)
        messages.success(request, f"Cleared reports on {label}.")
    elif action == "delete":
        for photo in qs:  # per-object delete so files are removed too
            photo.delete()
        messages.success(request, f"Permanently deleted {label}.")
    else:
        messages.error(request, "Unknown action.")
    return redirect(back)


@staff_required
def photo_original(request, pk):
    photo = get_object_or_404(Photo, pk=pk)
    try:
        fh = photo.original.open("rb")
    except (FileNotFoundError, ValueError):
        raise Http404 from None
    name = photo.original_name or photo.original.name.rsplit("/", 1)[-1]
    return FileResponse(fh, as_attachment=True, filename=name)


@staff_required
def download_all(request):
    """Every visible photo as originally uploaded, in one zip file."""
    include_hidden = request.GET.get("hidden") == "1"
    qs = Photo.objects.all() if include_hidden else Photo.objects.filter(is_hidden=False)
    qs = qs.order_by("created_at")

    tmp = tempfile.TemporaryFile(dir=settings.DATA_DIR)
    used = set()
    with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_STORED, allowZip64=True) as zf:
        # Load the list first: keeping a database cursor open while writing a large zip
        # would hold a read lock for the whole download.
        for photo in list(qs):
            try:
                path = photo.original.path
            except ValueError:
                continue
            ext = path[path.rfind("."):] if "." in path else ".jpg"
            stamp = timezone.localtime(photo.created_at).strftime("%Y-%m-%d_%H%M%S")
            who = "".join(c for c in photo.uploader_name if c.isalnum())[:20]
            arcname = f"{stamp}{'_' + who if who else ''}{ext}"
            i = 1
            while arcname in used:
                arcname = f"{stamp}{'_' + who if who else ''}_{i}{ext}"
                i += 1
            used.add(arcname)
            try:
                zf.write(path, arcname)
            except FileNotFoundError:
                continue
    tmp.seek(0)
    filename = f"wedding-photos-{timezone.localdate():%Y-%m-%d}.zip"
    return FileResponse(tmp, as_attachment=True, filename=filename, content_type="application/zip")


# --- Appearance ------------------------------------------------------------------

DEFAULT_APPEARANCE = {
    "heading_font": "bundled:Brooklyn",
    "body_font": "system:sans",
    "primary_color": "#db2777",
    "primary_hover_color": "#be185d",
    "button_text_color": "#ffffff",
    "text_color": "#4a2c3a",
    "panel_color": "#ffffff",
    "panel_opacity": 75,
    "background_mode": SiteSettings.BACKGROUND_DEFAULT,
    "background_color": "#f6efe9",
    "overlay_opacity": 0,
}


@staff_required
def appearance(request):
    site = SiteSettings.load()
    form = AppearanceForm(instance=site)
    font_form = FontUploadForm()
    action = request.POST.get("action")

    if request.method == "POST":
        if action == "save":
            form = AppearanceForm(request.POST, request.FILES, instance=site)
            if form.is_valid():
                form.save()
                messages.success(request, "Appearance saved.")
                return redirect("dashboard:appearance")
            messages.error(request, "Please fix the highlighted fields.")
        elif action == "upload_font":
            font_form = FontUploadForm(request.POST, request.FILES)
            if font_form.is_valid():
                font = font_form.save()
                messages.success(request, f"Font “{font.name}” added. Pick it from the font lists below.")
                return redirect("dashboard:appearance")
            messages.error(request, "That font couldn't be added.")
        elif action == "delete_font":
            font = CustomFont.objects.filter(pk=request.POST.get("font_id")).first()
            if font:
                in_use = f"custom:{font.pk}"
                if site.heading_font == in_use:
                    site.heading_font = DEFAULT_APPEARANCE["heading_font"]
                if site.body_font == in_use:
                    site.body_font = DEFAULT_APPEARANCE["body_font"]
                site.save()
                font.delete()
                messages.success(request, "Font removed.")
            return redirect("dashboard:appearance")
        elif action == "reset":
            for field, value in DEFAULT_APPEARANCE.items():
                setattr(site, field, value)
            site.save()
            messages.success(request, "Colours, fonts and background reset to the defaults.")
            return redirect("dashboard:appearance")

    return render(
        request,
        "gallery/dashboard/appearance.html",
        {"form": form, "font_form": font_form, "fonts": CustomFont.objects.all(), "section": "appearance"},
    )


# --- Guest access ------------------------------------------------------------------

def _base_url(request, site):
    return (site.public_url or settings.PUBLIC_URL or request.build_absolute_uri("/")).rstrip("/")


def join_url(request, site):
    return _base_url(request, site) + reverse("gallery:join_with_key", args=[normalize_key(site.access_key)])


@staff_required
def access_settings(request):
    site = SiteSettings.load()
    form = AccessForm(instance=site)
    key_form = CustomKeyForm()
    action = request.POST.get("action")

    if request.method == "POST":
        if action == "save":
            form = AccessForm(request.POST, instance=site)
            if form.is_valid():
                form.save()
                messages.success(request, "Settings saved.")
                return redirect("dashboard:access")
        elif action == "rotate":
            site.rotate_key()
            messages.success(request, "New access code created. All guests have been signed out - share the new QR code.")
            return redirect("dashboard:access")
        elif action == "custom_key":
            key_form = CustomKeyForm(request.POST)
            if key_form.is_valid():
                site.rotate_key(key_form.cleaned_data["new_key"])
                messages.success(request, "Access code changed. All guests have been signed out - share the new QR code.")
                return redirect("dashboard:access")

    return render(
        request,
        "gallery/dashboard/access.html",
        {
            "form": form,
            "key_form": key_form,
            "join_url": join_url(request, site),
            "manual_url": _base_url(request, site) + reverse("gallery:join"),
            "section": "access",
        },
    )


def _qr(data):
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=14, border=3)
    qr.add_data(data)
    qr.make(fit=True)
    return qr


@staff_required
def qr_code(request, fmt):
    site = SiteSettings.load()
    qr = _qr(join_url(request, site))
    buf = io.BytesIO()
    if fmt == "svg":
        qr.make_image(image_factory=qrcode.image.svg.SvgPathImage).save(buf)
        content_type = "image/svg+xml"
    else:
        qr.make_image(fill_color="black", back_color="white").save(buf, format="PNG")
        content_type = "image/png"
    response = HttpResponse(buf.getvalue(), content_type=content_type)
    response["Cache-Control"] = "no-store"
    if request.GET.get("download") == "1":
        response["Content-Disposition"] = f'attachment; filename="gallery-qr.{fmt}"'
    return response


@staff_required
def print_card(request):
    site = SiteSettings.load()
    return render(
        request,
        "gallery/dashboard/print.html",
        {"manual_url": _base_url(request, site) + reverse("gallery:join"), "join_url": join_url(request, site)},
    )


@method_decorator(staff_required, name="dispatch")
class PasswordView(PasswordChangeView):
    template_name = "gallery/dashboard/password.html"
    success_url = reverse_lazy("dashboard:photos")
    extra_context = {"section": "password"}

    def form_valid(self, form):
        messages.success(self.request, "Password changed.")
        return super().form_valid(form)
