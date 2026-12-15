"""
Django settings for the Wedding Gallery.

Everything that differs between deployments is read from environment variables
(see .env.example). All persistent state - database, uploaded photos, custom
fonts and backgrounds - lives under DATA_DIR so a single Docker volume holds it.
"""
import os
import secrets
from pathlib import Path
from urllib.parse import urlparse

BASE_DIR = Path(__file__).resolve().parent.parent


def env(name, default=None):
    value = os.environ.get(name)
    return default if value is None or value.strip() == "" else value.strip()


def env_bool(name, default=False):
    value = env(name)
    if value is None:
        return default
    return value.lower() in {"1", "true", "yes", "on"}


def env_int(name, default):
    try:
        return int(env(name, default))
    except (TypeError, ValueError):
        return default


def env_list(name):
    return [item.strip() for item in (env(name, "") or "").split(",") if item.strip()]


# --- Paths -------------------------------------------------------------------
DATA_DIR = Path(env("DATA_DIR", BASE_DIR / "data"))
MEDIA_ROOT = DATA_DIR / "media"
# Media is never served directly; every file goes through a permission-checked view.
MEDIA_URL = "/_protected/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATIC_URL = "/static/"


# --- Secret key ----------------------------------------------------------------
def _load_secret_key():
    key = env("DJANGO_SECRET_KEY")
    if key:
        return key
    key_file = DATA_DIR / "secret_key"
    try:
        return key_file.read_text().strip()
    except FileNotFoundError:
        pass
    key = secrets.token_urlsafe(50)
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        key_file.write_text(key)
        key_file.chmod(0o600)
    except OSError:
        # Read-only filesystem (e.g. during `collectstatic` at build time).
        pass
    return key


SECRET_KEY = _load_secret_key()
DEBUG = env_bool("DEBUG", False)

# --- Hosts, origins, HTTPS -------------------------------------------------------
PUBLIC_URL = (env("PUBLIC_URL", "") or "").rstrip("/")
_public = urlparse(PUBLIC_URL) if PUBLIC_URL else None

ALLOWED_HOSTS = env_list("ALLOWED_HOSTS")
if not ALLOWED_HOSTS:
    ALLOWED_HOSTS = [_public.hostname] if _public and _public.hostname else ["*"]
if "*" not in ALLOWED_HOSTS:
    # The container health check calls the app on localhost.
    ALLOWED_HOSTS += ["localhost", "127.0.0.1"]

CSRF_TRUSTED_ORIGINS = env_list("CSRF_TRUSTED_ORIGINS")
if _public and _public.netloc:
    # Trust the public host over both schemes: a proxy often serves an http:// PUBLIC_URL over https.
    CSRF_TRUSTED_ORIGINS += [f"https://{_public.netloc}", f"http://{_public.netloc}"]

BEHIND_PROXY = env_bool("BEHIND_PROXY", False)
# Addresses (or CIDR ranges) of the reverse proxy in front of the app. X-Forwarded-*
# headers from any other address are discarded (gallery.middleware.ProxyHeadersMiddleware),
# so nobody who reaches the container directly can fake their IP or HTTPS status.
TRUSTED_PROXIES = env_list("TRUSTED_PROXIES")
if BEHIND_PROXY:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    USE_X_FORWARDED_HOST = True

_https = bool(_public and _public.scheme == "https")
SESSION_COOKIE_SECURE = env_bool("COOKIE_SECURE", _https)
CSRF_COOKIE_SECURE = SESSION_COOKIE_SECURE
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_NAME = "wg_session"
CSRF_COOKIE_NAME = "wg_csrf"
SECURE_CONTENT_TYPE_NOSNIFF = True
# "same-origin" keeps the access key in /join/<key>/ from leaking via the Referer header.
SECURE_REFERRER_POLICY = "same-origin"
SECURE_CROSS_ORIGIN_OPENER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
# HSTS: browsers remember to use HTTPS only. Sent only on HTTPS responses (with
# BEHIND_PROXY, that means the proxy must send X-Forwarded-Proto: https).
SECURE_HSTS_SECONDS = env_int("HSTS_SECONDS", 31536000 if _https else 0)
SECURE_HSTS_INCLUDE_SUBDOMAINS = env_bool("HSTS_INCLUDE_SUBDOMAINS", False)
SECURE_HSTS_PRELOAD = env_bool("HSTS_PRELOAD", False)
CSRF_FAILURE_VIEW = "gallery.views.csrf_failure"

# --- Application ---------------------------------------------------------------
INSTALLED_APPS = [
    "django.contrib.contenttypes",
    "django.contrib.auth",
    "django.contrib.sessions",
    "django.contrib.messages",
    "whitenoise.runserver_nostatic",
    "django.contrib.staticfiles",
    "gallery",
]

MIDDLEWARE = [
    "gallery.middleware.ProxyHeadersMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "gallery.middleware.SecurityHeadersMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "gallery.context_processors.site",
            ],
        },
    },
]

# SQLite journal mode, applied once at start-up by `manage.py prepare_database`.
# AUTO (default) uses WAL - pages keep loading while something is saved - after checking
# the storage supports it, otherwise DELETE (works everywhere, incl. network shares).
SQLITE_JOURNAL_MODE = (env("SQLITE_JOURNAL_MODE", "AUTO") or "AUTO").upper()
if SQLITE_JOURNAL_MODE not in {"AUTO", "DELETE", "WAL", "TRUNCATE", "PERSIST"}:
    SQLITE_JOURNAL_MODE = "AUTO"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": DATA_DIR / "db.sqlite3",
        "OPTIONS": {
            "timeout": 20,
            "transaction_mode": "IMMEDIATE",
            # No journal_mode here: changing it needs a lock, so doing it on every
            # connection made requests queue behind each other. FULL is crash-safe in
            # every journal mode.
            "init_command": "PRAGMA synchronous=FULL;",
        },
    }
}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

CACHES = {
    "default": {
        # File-based so rate limits are shared between Gunicorn workers.
        "BACKEND": "django.core.cache.backends.filebased.FileBasedCache",
        "LOCATION": DATA_DIR / "cache",
    }
}

STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}
WHITENOISE_MAX_AGE = 60 * 60 * 24 * 30
# No "Access-Control-Allow-Origin: *" on static files: nothing else needs to load them.
WHITENOISE_ALLOW_ALL_ORIGINS = False

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 10}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

SESSION_ENGINE = "django.contrib.sessions.backends.db"
MESSAGE_STORAGE = "django.contrib.messages.storage.session.SessionStorage"

LANGUAGE_CODE = "en"
TIME_ZONE = env("TIME_ZONE", "UTC")
USE_I18N = False
USE_TZ = True

# --- Gallery behaviour -----------------------------------------------------------
DASHBOARD_PATH = (env("DASHBOARD_PATH", "dashboard") or "dashboard").strip("/")
LOGIN_URL = "dashboard:login"
LOGIN_REDIRECT_URL = "dashboard:photos"

MAX_UPLOAD_MB = env_int("MAX_UPLOAD_MB", 30)
MAX_FILES_PER_UPLOAD = env_int("MAX_FILES_PER_UPLOAD", 50)
DISPLAY_IMAGE_SIZE = env_int("DISPLAY_IMAGE_SIZE", 2560)
THUMBNAIL_SIZE = env_int("THUMBNAIL_SIZE", 640)
PHOTOS_PER_PAGE = env_int("PHOTOS_PER_PAGE", 60)

# Requests are streamed to disk above this size instead of being held in memory.
FILE_UPLOAD_MAX_MEMORY_SIZE = 5 * 1024 * 1024
DATA_UPLOAD_MAX_NUMBER_FILES = MAX_FILES_PER_UPLOAD
FILE_UPLOAD_PERMISSIONS = 0o640

# Brute-force protection
# Generous, because many guests may share the venue Wi-Fi (one IP address).
GUEST_MAX_ATTEMPTS = env_int("GUEST_MAX_ATTEMPTS", 30)
ADMIN_MAX_ATTEMPTS = env_int("ADMIN_MAX_ATTEMPTS", 5)
LOCKOUT_MINUTES = env_int("LOCKOUT_MINUTES", 15)
# Failed admin logins for one username from all addresses combined before that username
# is locked (stops distributed guessing). A browser that has signed in successfully before
# carries a signed "known device" cookie and is never blocked by other people's failures.
ADMIN_USER_MAX_ATTEMPTS = env_int("ADMIN_USER_MAX_ATTEMPTS", 20)
ADMIN_DEVICE_DAYS = env_int("ADMIN_DEVICE_DAYS", 180)

# Values used once, the first time the app starts with an empty database.
INITIAL_ADMIN_USERNAME = env("ADMIN_USERNAME", "admin")
INITIAL_ADMIN_PASSWORD = env("ADMIN_PASSWORD")
INITIAL_GUEST_ACCESS_KEY = env("GUEST_ACCESS_KEY")
INITIAL_HEADING = env("SITE_HEADING", "Alexander & Madeleine")

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"plain": {"format": "%(asctime)s %(levelname)s %(name)s: %(message)s"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "plain"}},
    "root": {"handlers": ["console"], "level": env("LOG_LEVEL", "INFO")},
}
