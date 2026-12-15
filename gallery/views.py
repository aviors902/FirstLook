"""Guest-facing pages: joining, browsing, uploading."""
import logging
import re
from pathlib import Path

from django.conf import settings
from django.contrib import messages
from django.core.paginator import Paginator
from django.db import connection
from django.db.models import F
from django.http import (
    FileResponse,
    Http404,
    HttpResponse,
    JsonResponse,
)
from django.shortcuts import get_object_or_404, redirect, render
from django.template import loader
from django.templatetags.static import static
from django.urls import reverse
from django.utils.http import http_date, url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from . import access
from .fonts import resolve_font
from .images import ACCEPT_ATTR, InvalidImage, process_photo
from .forms import JoinForm
from .models import Photo, SiteSettings

log = logging.getLogger(__name__)


def _safe_next(request, fallback="gallery:home"):
    target = request.GET.get("next") or request.POST.get("next")
    if target and url_has_allowed_host_and_scheme(
        target, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return target
    return reverse(fallback)


# --- Joining -------------------------------------------------------------------

@never_cache
def join(request, key=None):
    """
    Guests arrive here from the QR code (/join/<key>/) or type the code by hand.
    On success the key is swapped for a session cookie and they are redirected,
    so the code doesn't stay in the address bar or browser history.
    """
    site = SiteSettings.load()
    ip = access.client_ip(request)

    if access.has_guest_access(request, site) and key is None and request.method == "GET":
        return redirect(_safe_next(request))

    form = JoinForm(request.POST or None)
    candidate = key
    if request.method == "POST" and form.is_valid():
        candidate = form.cleaned_data["code"]

    if candidate is not None:
        locked = access.is_locked_out("guest", ip, settings.GUEST_MAX_ATTEMPTS)
        # A random generated code (~59 bits) can't be guessed even without a limit, so
        # the right code is always accepted: someone spamming wrong codes from the
        # venue's shared Wi-Fi can't lock genuine guests out. A weaker custom code
        # stays fully locked until the lockout expires.
        if locked and not access.is_strong_generated_key(site.access_key):
            return render(request, "gallery/join.html", {"form": form, "locked": True}, status=429)
        if access.key_matches(candidate, site):
            access.clear_failures("guest", ip)
            access.grant_guest_access(request, site)
            return redirect(_safe_next(request))
        if locked:
            return render(request, "gallery/join.html", {"form": form, "locked": True}, status=429)
        access.record_failure("guest", ip)
        log.info("Failed guest access attempt from %s", access.describe_client(request))
        if key is not None:
            # A stale QR code: send them to the clean form URL.
            messages.error(request, "That link is no longer valid. Ask the couple for the new code.")
            return redirect("gallery:join")
        form.add_error("code", "That code isn't right. Check it and try again.")

    return render(request, "gallery/join.html", {"form": form, "next": request.GET.get("next", "")})


@require_POST
def leave(request):
    access.revoke_guest_access(request)
    return redirect("gallery:join")


# --- Gallery -------------------------------------------------------------------

@access.guest_required
@require_GET
def home(request):
    photos = Photo.objects.filter(is_hidden=False).only("id", "width", "height", "created_at", "uploader_name")
    page = Paginator(photos, settings.PHOTOS_PER_PAGE).get_page(request.GET.get("page"))
    context = {"page": page, "accept": ACCEPT_ATTR, "reported": set(request.session.get("reported", []))}
    if request.GET.get("partial"):
        return render(request, "gallery/_photo_items.html", context)
    context["uploader_name"] = request.session.get("uploader_name", "")
    return render(request, "gallery/home.html", context)


@access.guest_required
@require_POST
def upload(request):
    site = SiteSettings.load()
    wants_json = request.headers.get("x-requested-with") == "fetch"

    def respond(status, uploaded=0, errors=()):
        if wants_json:
            return JsonResponse({"uploaded": uploaded, "errors": list(errors)}, status=status)
        if uploaded:
            messages.success(request, f"Thank you! {uploaded} photo{'s' if uploaded != 1 else ''} added.")
        for err in errors:
            messages.error(request, err)
        return redirect("gallery:home")

    if not site.allow_uploads and not request.user.is_staff:
        return respond(403, errors=["Uploads are closed."])

    files = request.FILES.getlist("photos")
    if not files:
        return respond(400, errors=["Choose at least one photo."])
    if len(files) > settings.MAX_FILES_PER_UPLOAD:
        return respond(400, errors=[f"Please upload at most {settings.MAX_FILES_PER_UPLOAD} photos at a time."])

    name = (request.POST.get("uploader_name") or "").strip()[:60]
    request.session["uploader_name"] = name

    uploaded, errors = 0, []
    max_bytes = settings.MAX_UPLOAD_MB * 1024 * 1024
    for f in files:
        label = (f.name or "photo")[:80]
        if f.size > max_bytes:
            errors.append(f"{label}: larger than {settings.MAX_UPLOAD_MB} MB.")
            continue
        try:
            processed = process_photo(f)
        except InvalidImage as exc:
            errors.append(f"{label}: {exc}")
            continue
        except Exception:  # never let one odd file break the whole batch
            log.exception("Failed to process upload %s", label)
            errors.append(f"{label}: couldn't be processed.")
            continue
        photo = Photo(original_name=processed["original_name"], uploader_name=name)
        photo.image.save(processed["image"].name, processed["image"], save=False)
        photo.thumbnail.save(processed["thumbnail"].name, processed["thumbnail"], save=False)
        photo.original.save(processed["original"].name, processed["original"], save=False)
        photo.save()
        uploaded += 1

    return respond(200 if uploaded else 400, uploaded, errors)


@access.guest_required
@require_GET
def photo_file(request, pk, kind):
    photo = get_object_or_404(Photo, pk=pk)
    is_staff = request.user.is_authenticated and request.user.is_staff
    if photo.is_hidden and not is_staff:
        raise Http404
    download = request.GET.get("download") == "1"
    if download and not (SiteSettings.load().allow_downloads or is_staff):
        raise Http404
    field = photo.thumbnail if kind == "thumb" else photo.image
    try:
        fh = field.open("rb")
    except (FileNotFoundError, ValueError):
        raise Http404 from None
    response = FileResponse(fh, content_type="image/jpeg", as_attachment=download, filename=photo.download_name)
    # Files never change once written; the browser may keep them, shared caches may not.
    response["Cache-Control"] = "private, max-age=604800, immutable"
    return response


@access.guest_required
@require_POST
def report(request, pk):
    reported = request.session.get("reported", [])
    key = str(pk)
    if key not in reported:
        updated = Photo.objects.filter(pk=pk).update(report_count=F("report_count") + 1)
        if not updated:
            raise Http404
        reported.append(key)
        request.session["reported"] = reported[-500:]
    if request.headers.get("x-requested-with") == "fetch":
        return JsonResponse({"ok": True})
    messages.info(request, "Thanks - the couple will review that photo.")
    return redirect("gallery:home")


# --- Theme & public assets ------------------------------------------------------

def _rgba(hex_color, percent):
    hex_color = hex_color if re.fullmatch(r"#[0-9a-fA-F]{6}", hex_color or "") else "#000000"
    r, g, b = (int(hex_color[i:i + 2], 16) for i in (1, 3, 5))
    return f"rgba({r}, {g}, {b}, {max(0, min(100, percent)) / 100:.2f})"


def _safe_color(value, default):
    return value if re.fullmatch(r"#[0-9a-fA-F]{6}", value or "") else default


@require_GET
def theme_css(request):
    site = SiteSettings.load()
    heading_face, heading_family = resolve_font(site.heading_font, "WG Heading")
    body_face, body_family = resolve_font(site.body_font, "WG Body")

    if site.background_mode == SiteSettings.BACKGROUND_IMAGE and site.background_image:
        filename = site.background_image.name.rsplit("/", 1)[-1]
        bg_image = f'url("{reverse("gallery:asset", args=["backgrounds", filename])}")'
    elif site.background_mode == SiteSettings.BACKGROUND_COLOR:
        bg_image = "none"
    else:
        bg_image = f'url("{static("gallery/backgrounds/default.jpg")}")'

    css = (
        heading_face
        + body_face
        + ":root {\n"
        f"  --primary: {_safe_color(site.primary_color, '#db2777')};\n"
        f"  --primary-hover: {_safe_color(site.primary_hover_color, '#be185d')};\n"
        f"  --on-primary: {_safe_color(site.button_text_color, '#ffffff')};\n"
        f"  --text: {_safe_color(site.text_color, '#4a2c3a')};\n"
        f"  --panel: {_rgba(site.panel_color, site.panel_opacity)};\n"
        f"  --bg-color: {_safe_color(site.background_color, '#f6efe9')};\n"
        f"  --bg-image: {bg_image};\n"
        f"  --overlay: rgba(0, 0, 0, {site.overlay_opacity / 100:.2f});\n"
        f"  --font-heading: {heading_family};\n"
        f"  --font-body: {body_family};\n"
        "}\n"
    )
    response = HttpResponse(css, content_type="text/css; charset=utf-8")
    # Pages link to theme.css?v=<last change>, so it can be cached aggressively.
    if request.GET.get("v"):
        response["Cache-Control"] = "public, max-age=31536000, immutable"
    else:
        response["Cache-Control"] = "no-cache"
    response["Last-Modified"] = http_date(site.theme_version)
    return response


@require_GET
def asset(request, folder, filename):
    """Backgrounds and fonts must load on the join page, before guests sign in."""
    if folder not in {"backgrounds", "fonts"} or not re.fullmatch(r"[A-Za-z0-9_.-]+", filename):
        raise Http404
    path = Path(settings.MEDIA_ROOT) / folder / filename
    if not path.is_file():
        raise Http404
    response = FileResponse(path.open("rb"))
    response["Cache-Control"] = "public, max-age=31536000, immutable"
    return response


def healthz(request):
    """Used by Docker's health check: also proves the database can be opened."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
    except Exception:
        log.exception("Health check: database unavailable")
        return HttpResponse("database unavailable", content_type="text/plain", status=503)
    return HttpResponse("ok", content_type="text/plain")


# --- Errors --------------------------------------------------------------------

def error_403(request, exception=None):
    return render(request, "gallery/error.html", {"title": "Not allowed", "message": "You don't have access to that page."}, status=403)


def error_404(request, exception=None):
    return render(request, "gallery/error.html", {"title": "Not found", "message": "We couldn't find that page."}, status=404)


def error_500(request):
    # Rendered without context processors in case the database is the problem.
    html = loader.get_template("gallery/error_plain.html").render({})
    return HttpResponse(html, status=500)


def csrf_failure(request, reason=""):
    return render(
        request,
        "gallery/error.html",
        {"title": "Please try again", "message": "Your page was open too long. Go back, refresh and try again."},
        status=403,
    )
