"""
Docker health check with self-healing.

Calls /healthz (which also opens the database). After FAILURE_LIMIT failures in a
row it stops the web server, so Docker's restart policy starts the container again.
On start-up the entrypoint repairs file ownership in /data, which clears problems
like database lock files left behind by a command run as root.
"""
import os
import signal
import sys
import urllib.request

FAILURE_LIMIT = int(os.environ.get("HEALTH_FAILURE_LIMIT", "3"))
COUNTER = "/tmp/health_failures"
URL = f"http://127.0.0.1:{os.environ.get('PORT', '8000')}/healthz"


def read_count():
    try:
        with open(COUNTER) as fh:
            return int(fh.read().strip() or 0)
    except (OSError, ValueError):
        return 0


def write_count(value):
    try:
        with open(COUNTER, "w") as fh:
            fh.write(str(value))
    except OSError:
        pass


try:
    with urllib.request.urlopen(URL, timeout=4) as response:
        healthy = response.status == 200
except Exception:
    healthy = False

if healthy:
    write_count(0)
    sys.exit(0)

failures = read_count() + 1
write_count(failures)
print(f"Health check failed ({failures}/{FAILURE_LIMIT})")
if FAILURE_LIMIT > 0 and failures >= FAILURE_LIMIT:
    print("Restarting the web server so the container can recover.")
    write_count(0)
    try:
        os.kill(1, signal.SIGTERM)  # PID 1 is Gunicorn; Docker restarts the container
    except OSError:
        pass
sys.exit(1)
