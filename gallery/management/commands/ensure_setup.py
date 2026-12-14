import os
import secrets

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import ValidationError, validate_password
from django.core.management.base import BaseCommand, CommandError
from django.urls import reverse

from gallery.models import SiteSettings, normalize_key

# A generated admin password is kept here until the administrator changes it,
# so it can be shown again on every start instead of only once.
GENERATED_PASSWORD_FILE = "initial_admin_password"


def banner(lines, char="!"):
    width = max(len(line) for line in lines) + 4
    rule = char * width
    body = "\n".join(f"{char} {line.ljust(width - 4)} {char}" for line in lines)
    return f"\n{rule}\n{body}\n{rule}\n"


class Command(BaseCommand):
    help = "First-run setup: create the administrator and site settings, then print the guest link."

    def handle(self, *args, **options):
        User = get_user_model()
        if not User.objects.filter(is_superuser=True).exists():
            self._create_admin(User)
        self._remind_generated_password(User)

        created = not SiteSettings.objects.filter(pk=1).exists()
        site = SiteSettings.load()
        if created:
            if settings.INITIAL_HEADING:
                site.heading = settings.INITIAL_HEADING
            key = settings.INITIAL_GUEST_ACCESS_KEY
            if key and len(normalize_key(key)) < 8:
                raise CommandError(
                    banner(
                        [
                            "GUEST_ACCESS_KEY in .env is too short.",
                            "",
                            "Use at least 8 letters or numbers, or leave it blank",
                            "for a random code (recommended). Then run:",
                            "    docker compose up -d",
                        ]
                    )
                )
            if key:
                site.access_key = key.upper()
            site.save()

        base = (site.public_url or settings.PUBLIC_URL or f"http://localhost:{os.environ.get('PORT', '8000')}").rstrip("/")
        link = base + reverse("gallery:join_with_key", args=[normalize_key(site.access_key)])
        self.stdout.write(
            banner(
                [
                    f"Guest link (put this in the QR code): {link}",
                    f"Guest access code: {site.access_key}",
                    f"Admin dashboard: {base}/{settings.DASHBOARD_PATH}/",
                ],
                char="=",
            )
        )

    def _create_admin(self, User):
        username = settings.INITIAL_ADMIN_USERNAME or "admin"
        password = settings.INITIAL_ADMIN_PASSWORD

        if password:
            try:
                validate_password(password, User(username=username))
            except ValidationError as exc:
                # Stop the container with a clear message rather than quietly
                # creating an account with a password nobody knows.
                raise CommandError(
                    banner(
                        ["ADMIN_PASSWORD in .env was rejected:", ""]
                        + [f"  - {msg}" for msg in exc.messages]
                        + [
                            "",
                            "Choose a stronger password (10+ characters, not a common",
                            "password, not all numbers), or leave ADMIN_PASSWORD blank",
                            "to have a random one generated. Then run:",
                            "    docker compose up -d",
                        ]
                    )
                ) from None
            User.objects.create_superuser(username=username, email="", password=password)
            self.stdout.write(f"Created administrator '{username}' with the password from ADMIN_PASSWORD.")
            return

        password = secrets.token_urlsafe(12)
        User.objects.create_superuser(username=username, email="", password=password)
        path = settings.DATA_DIR / GENERATED_PASSWORD_FILE
        path.write_text(f"{username}\n{password}\n")
        path.chmod(0o600)
        self.stdout.write(f"Created administrator '{username}' with a generated password.")

    def _remind_generated_password(self, User):
        """Show a generated password on every start until it has been changed."""
        path = settings.DATA_DIR / GENERATED_PASSWORD_FILE
        if not path.exists():
            return
        try:
            username, password = path.read_text().split("\n")[:2]
        except ValueError:
            path.unlink(missing_ok=True)
            return
        user = User.objects.filter(username=username).first()
        if user is None or not user.check_password(password):
            path.unlink(missing_ok=True)  # already changed - forget it
            return
        self.stdout.write(
            banner(
                [
                    "Generated admin login (shown until you change the password):",
                    f"    Username: {username}",
                    f"    Password: {password}",
                    "",
                    "Change it in the dashboard under Password.",
                ]
            )
        )
