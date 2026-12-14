"""Guest access: who may see and upload photos."""
import hashlib
import secrets
from functools import wraps
from urllib.parse import urlencode

from django.conf import settings
from django.contrib.auth.decorators import user_passes_test
from django.core.cache import cache
from django.shortcuts import redirect
from django.urls import reverse

from .models import SiteSettings, normalize_key

SESSION_KEY = "guest_key_version"


def has_guest_access(request, site=None):
    if request.user.is_authenticated and request.user.is_staff:
        return True
    version = request.session.get(SESSION_KEY)
    if version is None:
        return False
    site = site or SiteSettings.load()
    return version == site.key_version


def key_matches(candidate, site):
    expected = normalize_key(site.access_key)
    given = normalize_key(candidate)
    return bool(given) and secrets.compare_digest(given.encode(), expected.encode())


def grant_guest_access(request, site):
    request.session.cycle_key()  # prevent session fixation
    request.session[SESSION_KEY] = site.key_version
    request.session.set_expiry(site.guest_session_days * 24 * 60 * 60)


def revoke_guest_access(request):
    request.session.pop(SESSION_KEY, None)


def guest_required(view):
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not has_guest_access(request):
            if request.headers.get("x-requested-with") == "fetch":
                from django.http import JsonResponse

                return JsonResponse({"error": "Your session has ended. Please scan the QR code again."}, status=403)
            return redirect(f"{reverse('gallery:join')}?{urlencode({'next': request.get_full_path()})}")
        return view(request, *args, **kwargs)

    return wrapper


staff_required = user_passes_test(
    lambda u: u.is_authenticated and u.is_active and u.is_staff, login_url="dashboard:login"
)


# --- Rate limiting -------------------------------------------------------------

def client_ip(request):
    if getattr(settings, "SECURE_PROXY_SSL_HEADER", None):
        forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
        if forwarded:
            return forwarded.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR", "unknown")


def _bucket(scope, ident):
    return "rl:" + hashlib.sha256(f"{scope}:{ident}".encode()).hexdigest()


def is_locked_out(scope, ident, limit):
    return cache.get(_bucket(scope, ident), 0) >= limit


def record_failure(scope, ident):
    key = _bucket(scope, ident)
    timeout = settings.LOCKOUT_MINUTES * 60
    if cache.add(key, 1, timeout):
        return
    try:
        cache.incr(key)
    except ValueError:
        cache.set(key, 1, timeout)


def clear_failures(scope, ident):
    cache.delete(_bucket(scope, ident))
