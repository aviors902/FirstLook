"""Guest access: who may see and upload photos."""
import hashlib
import ipaddress
import secrets
from functools import wraps
from urllib.parse import urlencode

from django.conf import settings
from django.contrib.auth.decorators import user_passes_test
from django.core import signing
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


# --- Client address -------------------------------------------------------------

def _network(value):
    try:
        return ipaddress.ip_network(value.strip(), strict=False)
    except ValueError:
        return None


def _trusted_networks():
    nets = [_network(v) for v in settings.TRUSTED_PROXIES]
    return [n for n in nets if n is not None]


def _is_ip(value):
    try:
        ipaddress.ip_address(value)
        return True
    except ValueError:
        return False


def is_trusted_proxy(addr):
    """True if `addr` may send X-Forwarded-* headers. No TRUSTED_PROXIES set: any peer."""
    nets = _trusted_networks()
    if not nets:
        return True
    try:
        ip = ipaddress.ip_address(addr)
    except ValueError:
        return False
    return any(ip in net for net in nets)


def client_ip(request):
    """
    The visitor's real IP address, for rate limiting and logs.

    Behind a reverse proxy the proxy *appends* the address it saw to X-Forwarded-For,
    so the trustworthy entry is the right-most one that isn't one of our own proxies.
    Entries further left were supplied by the client and can be anything, so they are
    never used. Without BEHIND_PROXY the header is ignored completely.
    """
    remote = request.META.get("REMOTE_ADDR", "") or "unknown"
    if not settings.BEHIND_PROXY or not is_trusted_proxy(remote):
        return remote
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    hops = [hop.strip() for hop in forwarded.split(",") if hop.strip()]
    nets = _trusted_networks()
    for hop in reversed(hops):
        if not _is_ip(hop):
            break  # garbage: stop rather than trust anything further left
        if nets and is_trusted_proxy(hop):
            continue  # one of our own proxies in a chain
        return hop
    return remote


def describe_client(request):
    """For logs: the address we use, plus the connecting peer if different."""
    ip = client_ip(request)
    remote = request.META.get("REMOTE_ADDR", "")
    return ip if ip == remote else f"{ip} (via proxy {remote})"


# --- Rate limiting -------------------------------------------------------------

def _bucket(scope, ident):
    return "rl:" + hashlib.sha256(f"{scope}:{ident}".encode()).hexdigest()


def failure_count(scope, ident):
    return cache.get(_bucket(scope, ident), 0)


def is_locked_out(scope, ident, limit):
    return failure_count(scope, ident) >= limit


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


# --- Known admin devices -----------------------------------------------------------
# After a successful sign-in the browser gets a signed, HttpOnly cookie. A browser
# holding one for the username being tried has its own failure counter, so attackers
# failing from the same (or a shared) address can never lock the real admin out.

DEVICE_COOKIE = "wg_admin_device"
_DEVICE_SALT = "gallery.admin-device"


def _device_max_age():
    return settings.ADMIN_DEVICE_DAYS * 24 * 60 * 60


def remember_device(response, user):
    value = signing.dumps({"u": user.pk, "d": secrets.token_hex(8)}, salt=_DEVICE_SALT)
    response.set_cookie(
        DEVICE_COOKIE,
        value,
        max_age=_device_max_age(),
        secure=settings.SESSION_COOKIE_SECURE,
        httponly=True,
        samesite="Strict",
        path=f"/{settings.DASHBOARD_PATH}/",
    )


def known_device(request, username=None):
    """
    The device id if this browser holds a valid known-device cookie
    (for `username`, when given), else None.
    """
    from django.contrib.auth import get_user_model

    raw = request.COOKIES.get(DEVICE_COOKIE)
    if not raw:
        return None
    try:
        data = signing.loads(raw, salt=_DEVICE_SALT, max_age=_device_max_age())
    except signing.BadSignature:
        return None
    user = get_user_model().objects.filter(pk=data.get("u"), is_active=True, is_staff=True).first()
    if user is None:
        return None
    if username is not None and user.get_username().lower() != username.strip().lower():
        return None
    return str(data.get("d"))


def is_strong_generated_key(key):
    """True for a random code in the generated XXXX-XXXX-XXXX format (~59 bits)."""
    from .models import KEY_ALPHABET

    raw = normalize_key(key)
    return len(raw) >= 12 and all(c in KEY_ALPHABET for c in raw)
