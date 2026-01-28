# Wedding Gallery

A lightweight Flask gallery for wedding guests to upload and browse photos. Includes an admin dashboard for configuration, QR-code sharing, wallpaper/theme management, and token-based access.

---

## Quickstart (Docker)

1. Clone the repository

2. Build and run with Docker Compose:

```bash
docker compose up -d --build
```

The app will be available at `http://localhost:8000` (or the port configured in `docker-compose.yml`).

---

## Configuration & Files

- `admin.json` and `tokens.json` store runtime configuration and tokens. By default they live in the `data` directory.

- `uploads/` stores all photos uploaded by guests. This directory is mounted in `docker-compose.yml` for easy access, backup, and inspection.

- Useful environment variables (set in `docker-compose.yml` or your environment):
  - `ADMIN_USERNAME`, `ADMIN_PASSWORD` — initial admin credentials.
  - `GROOM_NAME`, `BRIDE_NAME` — names shown on the guest homepage.

---

## Admin usage

1. Visit `<URL>/admin/login` and sign in with the initial admin credentials (or the values you set via environment variables). Default credentials (change immediately):

  - Username: **admin**
  - Password: **password**

  You will be prompted to change the password on first login.

2. Guest access code (default): **guest** — this is the default access code guests can use to view/upload photos. Change it within the admin panel before going live.

3. Admin dashboard capabilities:
  - Generate QR code for fast access.
  - Generate new session tokens.
  - Upload wallpapers (saved to `static/wallpapers/`) and set the active wallpaper.
  - Edit the site color palette (primary, hover, text) — palette is stored in `admin.json`.

Security warning: Do not leave the default admin credentials or default guest code in place on a public deployment. Change both immediately and keep backups of any new admin secrets you set.

---

## Notes

- Background wallpaper is served from `static/wallpapers/<selected>` and `theme.css` is served dynamically so updates propagate immediately.
- Uploaded photos are kept in `uploads/`. The maximum upload size is configured in `app.py`.

---

