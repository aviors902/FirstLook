from django.core.cache import cache
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Lift every sign-in and access-code lockout immediately."

    def handle(self, *args, **options):
        # The cache only holds rate-limit counters, so clearing it is safe.
        cache.clear()
        self.stdout.write(self.style.SUCCESS("All lockouts cleared."))
