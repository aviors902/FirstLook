#!/bin/sh
set -e

DATA_DIR="${DATA_DIR:-/data}"

# When started as root, make sure the data volume belongs to the app user, then drop privileges.
if [ "$(id -u)" = "0" ]; then
    mkdir -p "$DATA_DIR/media" "$DATA_DIR/cache"
    find "$DATA_DIR" \! -user app -exec chown app:app {} + 2>/dev/null || true
    # Switch to the unprivileged "app" user (uid/gid 1000) using Python, which is always present.
    # HOME points at /tmp (writable) because root's home isn't accessible to the app user.
    exec python -c 'import os, sys; os.setgroups([]); os.setgid(1000); os.setuid(1000); os.environ["HOME"] = "/tmp"; os.execvp(sys.argv[1], sys.argv[1:])' "$0" "$@"
fi

echo "Starting Wedding Gallery as $(id -un)..." 

mkdir -p "$DATA_DIR/media" "$DATA_DIR/cache"
python manage.py prepare_database
python manage.py migrate --noinput
python manage.py ensure_setup
python manage.py clearsessions

exec "$@"
