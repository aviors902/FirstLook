#!/usr/bin/env python
"""Django's command-line utility for administrative tasks."""
import os
import sys


def drop_root():
    """
    Inside the container, `docker compose exec web python manage.py ...` runs as root.
    Files root creates in /data (database lock files, cache entries, uploads) can't be
    opened by the web server afterwards, which shows up as "disk I/O error". So switch
    to the app user first, the same user the web server runs as.
    """
    if os.name != "posix" or os.geteuid() != 0 or os.environ.get("ALLOW_ROOT") == "1":
        return
    try:
        import pwd

        app = pwd.getpwnam("app")
    except (ImportError, KeyError):
        return  # not in the container (no "app" user): leave as is
    os.setgroups([])
    os.setgid(app.pw_gid)
    os.setuid(app.pw_uid)
    os.environ["HOME"] = "/tmp"


def main():
    drop_root()
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    from django.core.management import execute_from_command_line

    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
