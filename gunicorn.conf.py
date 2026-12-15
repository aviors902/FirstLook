import os

bind = f"0.0.0.0:{os.environ.get('PORT', '8000')}"
workers = int(os.environ.get("GUNICORN_WORKERS", "2"))
threads = int(os.environ.get("GUNICORN_THREADS", "4"))
worker_class = "gthread"
# Generous timeout: large HEIC photos and "download all" zips take a while.
timeout = int(os.environ.get("GUNICORN_TIMEOUT", "300"))
graceful_timeout = 30
keepalive = 5
max_requests = 1000
max_requests_jitter = 100
accesslog = "-"
errorlog = "-"
# Gunicorn only honours X-Forwarded-Proto from these addresses. Django does its own,
# stricter filtering (gallery.middleware.ProxyHeadersMiddleware + TRUSTED_PROXIES).
_behind_proxy = os.environ.get("BEHIND_PROXY", "").lower() in {"1", "true", "yes", "on"}
_trusted = ",".join(p.strip() for p in os.environ.get("TRUSTED_PROXIES", "").split(",") if p.strip())
forwarded_allow_ips = (_trusted or "*") if _behind_proxy else "127.0.0.1"
worker_tmp_dir = "/dev/shm"
