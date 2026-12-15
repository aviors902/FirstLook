"""
Choose SQLite's journal mode once, at start-up.

WAL lets pages keep loading while something is being saved, so it's the best choice,
but it needs shared-memory locking that some storage (network shares, Windows folders
shared into Docker) doesn't support. In AUTO mode we test WAL on a scratch database in
the same folder first and fall back to DELETE if it fails. The mode is stored in the
database file itself, so it's set here once instead of on every connection.
"""
import sqlite3
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand


def wal_works(folder):
    probe = Path(folder) / ".wal-probe.sqlite3"
    files = [probe, probe.with_name(probe.name + "-wal"), probe.with_name(probe.name + "-shm")]
    try:
        writer = sqlite3.connect(probe, timeout=5)
        if writer.execute("PRAGMA journal_mode=WAL").fetchone()[0].lower() != "wal":
            return False
        writer.execute("CREATE TABLE IF NOT EXISTS t (x)")
        writer.execute("INSERT INTO t VALUES (1)")
        writer.commit()
        reader = sqlite3.connect(probe, timeout=5)  # a second connection exercises shared memory
        ok = reader.execute("SELECT count(*) FROM t").fetchone()[0] >= 1
        reader.close()
        writer.close()
        return ok
    except sqlite3.Error:
        return False
    finally:
        for f in files:
            try:
                f.unlink()
            except OSError:
                pass


class Command(BaseCommand):
    help = "Set the SQLite journal mode (WAL when the storage supports it)."

    def handle(self, *args, **options):
        db_path = Path(settings.DATABASES["default"]["NAME"])
        db_path.parent.mkdir(parents=True, exist_ok=True)
        wanted = settings.SQLITE_JOURNAL_MODE
        if wanted == "AUTO":
            wanted = "WAL" if wal_works(db_path.parent) else "DELETE"
            if wanted == "DELETE":
                self.stdout.write("WAL isn't supported on this storage; using DELETE journal mode.")

        con = sqlite3.connect(db_path, timeout=60)
        try:
            mode = con.execute(f"PRAGMA journal_mode={wanted}").fetchone()[0].upper()
        finally:
            con.close()
        if mode != wanted:
            self.stderr.write(f"Could not switch the database to {wanted} (still {mode}).")
        self.stdout.write(f"Database journal mode: {mode}")
