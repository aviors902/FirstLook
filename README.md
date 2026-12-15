# FirstLook

A private photo gallery for wedding guests. Guests scan a QR code and then add photos from their phones and browse everyone elses. The couple can restyle the site and remove any photo from a simple dashboard.

Built with Django, SQLite and Gunicorn and packaged as a single Docker container. All data lives in one Docker volume.

---

## Quick start

```bash
cp .env.example .env        # then edit .env (see below)
docker compose up -d --build
docker compose logs web     # shows the guest link, access code and dashboard address
```

At a minimum, set these in `.env`:

| Setting | What it's for |
|---|---|
| `PUBLIC_URL` | The address guests use, e.g. `https://photos.example.com`. It goes into the QR code. |
| `ADMIN_PASSWORD` | Your dashboard password, at least 10 characters. If you leave it blank, a random password is printed in the logs on first start. |
| `SITE_HEADING` | The heading guests see at first, e.g. `Alexander & Madeleine`. |

Then open `PUBLIC_URL/dashboard/` and sign in.

> The admin account, the heading and the guest code are taken from `.env` **only on the very first start**. After that, change them in the dashboard.

---

## How guests get in

1. On first start the app creates a random access code such as `K7MQ-P3XW-9TRA`.
2. The QR code (**Dashboard → Guest access**) links to `PUBLIC_URL/join/K7MQP3XW9TRA/`.
3. When a guest opens that link the code is checked and swapped for a sign-in cookie. They are then redirected, so the code doesn't stay in the address bar.
4. Guests stay signed in for 14 days by default (you can change this).
5. Guests without a camera can go to `PUBLIC_URL/join/` and type the code. Case, spaces and dashes don't matter.

**Dashboard → Guest access → Printable table card** gives you a ready-to-print card with the QR code.

If the link reaches the wrong people, choose **Change the access code**. Every guest is signed out at once and old QR codes stop working.

---

## The dashboard

`PUBLIC_URL/dashboard/` (you can change the path with `DASHBOARD_PATH`)

- **Photos:** select one or many photos, then:
  - **Hide** them from guests straight away. This can be undone.
  - **Delete** them permanently.

  The **Reported by guests** tab lists photos that guests flagged with the report button. You can download any original, or all photos as a zip.
- **Appearance:** set the heading and sub-heading, heading and body fonts (three bundled script fonts, several system fonts, or upload your own `.ttf`/`.otf`/`.woff`/`.woff2`), button, text and card colours, and the background (the built-in floral wallpaper, your own image or a solid colour, with an optional darkening overlay).
- **Guest access:** the QR code, guest link and printable card; the public address; whether guests may upload and download; how long guests stay signed in; and changing the access code.
- **Password:** change the admin password.

Forgotten the admin password? (Use your own username if it isn't `admin`.)

```bash
docker compose exec web python manage.py changepassword admin
```

Locked out by failed sign-in attempts? Browsers you've signed in with before are never blocked by other people's failures. From a new browser, wait 15 minutes or lift every lockout now:

```bash
docker compose exec web python manage.py clear_lockouts
```

---

## Running it on the internet

Put the container behind a reverse proxy that provides HTTPS, such as Caddy, Nginx Proxy Manager, Traefik or a Cloudflare Tunnel. Then set:

```env
PUBLIC_URL=https://photos.example.com
BEHIND_PROXY=true
TRUSTED_PROXIES=10.0.0.5        # your proxy's address, as seen by the app
```

An `https://` `PUBLIC_URL` turns on secure-only cookies and HSTS automatically.

`TRUSTED_PROXIES` matters for security. Sign-in limits are counted per visitor IP address, and the app only believes the forwarded address from the proxies listed here. To find the right value, open the site through the proxy and look at `docker compose logs web`: the address at the start of the request line is the proxy.

A minimal Caddy example:

```
photos.example.com {
    reverse_proxy wedding-gallery:8000
    request_body {
        max_size 40MB
    }
}
```

For Nginx (or Nginx Proxy Manager's **Advanced** tab):

```nginx
proxy_set_header Host $host;
proxy_set_header X-Forwarded-Proto $scheme;
# Overwrite (don't append to) any X-Forwarded-For the visitor sent:
proxy_set_header X-Forwarded-For $remote_addr;
client_max_body_size 40M;
proxy_read_timeout 300s;
proxy_send_timeout 300s;
```

---

## Data and backups

Everything lives in the Docker volume `gallery-data` (mounted at `/data` in the container):

```
data/
  db.sqlite3        settings, photo records, admin account
  media/photos/     resized photos shown to guests (EXIF/GPS removed)
  media/thumbs/     thumbnails
  media/originals/  untouched originals (admin download only)
  media/backgrounds/, media/fonts/
  secret_key        generated once - keep it
```

To back up, copy the whole volume to a folder on your computer:

```bash
docker compose stop
docker compose cp web:/data ./backup
docker compose start
```

To get just the photos, use **Download all (zip)** on the dashboard's Photos page.

> On Linux you can use a folder instead (`- ./data:/data` in `docker-compose.yml`). On Windows and macOS, keep the named volume: SQLite doesn't work reliably on folders shared from the host.

## Moving photos from the old version

Uncomment the `import` volume line in `docker-compose.yml`, then run:

```bash
docker compose up -d
docker compose exec web python manage.py import_photos /import --name "Imported"
```

Files already imported are skipped, so running the command twice is safe.

---

## All settings

| Variable | Default | Notes |
|---|---|---|
| `PORT` | `8000` | Port the web server listens on. Include it in `PUBLIC_URL` if it isn't 80/443. |
| `PUBLIC_URL` | *(none)* | Address used in the QR code. It also sets allowed hosts and trusted origins. |
| `ADMIN_USERNAME` / `ADMIN_PASSWORD` | `admin` / random | Used on first start only. |
| `SITE_HEADING` | `Alexander & Madeleine` | Used on first start only. |
| `GUEST_ACCESS_KEY` | random | Used on first start only. At least 8 characters. |
| `BEHIND_PROXY` | `false` | Trust `X-Forwarded-Proto`/`-For` from a reverse proxy. |
| `TRUSTED_PROXIES` | *(any peer)* | Proxy addresses/CIDR ranges allowed to send forwarded headers. Set it when `BEHIND_PROXY=true`. |
| `HSTS_SECONDS` | `31536000` with https, else `0` | Strict-Transport-Security max-age. `HSTS_INCLUDE_SUBDOMAINS`, `HSTS_PRELOAD` also available. |
| `ALLOWED_HOSTS` | host of `PUBLIC_URL` | Comma-separated. If neither this nor `PUBLIC_URL` is set, every host is allowed. |
| `CSRF_TRUSTED_ORIGINS` | origin of `PUBLIC_URL` | Comma-separated, extra origins. |
| `SQLITE_JOURNAL_MODE` | `AUTO` | Uses `WAL` (pages keep loading while something saves) after checking the storage supports it, otherwise `DELETE`. Force either one if needed. |
| `TIME_ZONE` | `UTC` | e.g. `Australia/Sydney`. |
| `MAX_UPLOAD_MB` | `30` | Per photo. |
| `MAX_FILES_PER_UPLOAD` | `50` | Per selection. |
| `DASHBOARD_PATH` | `dashboard` | URL path of the admin dashboard. |
| `GUEST_MAX_ATTEMPTS` / `ADMIN_MAX_ATTEMPTS` | `30` / `5` | Wrong codes or passwords allowed per IP before a lockout. |
| `ADMIN_USER_MAX_ATTEMPTS` | `20` | Failed logins for one username from all addresses combined before it's locked. |
| `ADMIN_DEVICE_DAYS` | `180` | How long a browser that signed in stays exempt from other people's lockouts. |
| `LOCKOUT_MINUTES` | `15` | How long the lockout lasts. |
| `GUNICORN_WORKERS` / `GUNICORN_THREADS` | `2` / `4` | Server concurrency. |

---

## Security notes

- Guests need the 12-character random access code (about 59 bits of randomness), delivered in the QR code. Wrong guesses are rate-limited per IP address. Because a random code can't realistically be guessed, the correct code is always accepted even during a lockout, so someone spamming wrong codes on shared venue Wi-Fi can't lock genuine guests out. A custom code you type in yourself stays fully locked.
- The admin sign-in is a separate Django account with a hashed password. Failures are limited per IP address (5) and per username across all addresses (20). A browser that has signed in successfully gets a signed "known device" cookie and only counts its own failures, so nobody else can lock the real administrator out.
- Visitor IP addresses come from the right-most `X-Forwarded-For` entry added by a trusted proxy, never from anything the visitor typed. Forwarded headers from untrusted addresses are discarded before anything else sees them. HSTS is sent over HTTPS.
- The sign-in page reveals no account names or server details.
- Every photo is served through a permission check. Photo addresses use random IDs, and hidden photos can't be loaded by guests.
- Uploads are decoded and re-encoded with Pillow. Anything that isn't a real image is rejected. Location and camera metadata are stripped from the copies guests see.
- A strict Content-Security-Policy allows only this site's own scripts, styles and fonts, and nothing is loaded from CDNs. Forms are protected against cross-site request forgery. Clickjacking and MIME-sniffing protections are on, and the referrer policy keeps the access code from leaking.
- The container runs as an unprivileged user with a read-only root filesystem, with `no-new-privileges` set and all but six capabilities dropped. Five are only used at start-up to fix the data folder's ownership; the sixth (`KILL`) lets the health check restart a stuck web server.
- `docker compose exec web python manage.py …` automatically runs as the app user, so admin commands can't leave files the web server can't open.

## Staying up

- The health check (`/healthz`) also opens the database. After 3 failures in a row (about 90 seconds) the container restarts itself, and start-up repairs file ownership in `/data`. Change the limit with `HEALTH_FAILURE_LIMIT`, or set it to `0` to turn this off.
- `docker compose ps` shows `(unhealthy)` while checks are failing, and the reason is in `docker compose logs web`.

## Development

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
DEBUG=true python manage.py migrate
DEBUG=true python manage.py ensure_setup
DEBUG=true python manage.py runserver
python manage.py test gallery
```
