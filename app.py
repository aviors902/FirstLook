from flask import Flask, render_template, request, redirect, url_for, send_from_directory, session, flash, jsonify, make_response
import os
from datetime import datetime, timedelta
from werkzeug.utils import secure_filename
import os
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.middleware.proxy_fix import ProxyFix
import secrets
import re
import json
import qrcode
from io import BytesIO
import base64
import shutil
from flask import Response

app = Flask(__name__)
app.jinja_env.filters['b64encode'] = lambda data: base64.b64encode(data).decode()
app.wsgi_app = ProxyFix(app.wsgi_app, x_proto=1, x_host=1)

# --- Environment Variables ---
groom_name = os.environ.get('GROOM_NAME', 'Default Groom')
bride_name = os.environ.get('BRIDE_NAME', 'Default Bride')

ADMIN_USERNAME = os.environ.get('ADMIN_USERNAME', 'admin')
ADMIN_PASSWORD = os.environ.get('ADMIN_PASSWORD', 'password')  # default, can be changed via env


# --- Configuration ---
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'heic'}
app.config['UPLOAD_FOLDER'] = 'uploads'
app.config['MAX_CONTENT_LENGTH'] = 14 * 1024 * 1024  # 14MB

# Wallpaper directory inside static
WALLPAPER_DIR = os.path.join('static', 'wallpapers')
os.makedirs(WALLPAPER_DIR, exist_ok=True)

TOKENS_FILE = 'tokens.json'
ADMIN_FILE = 'admin.json'


# Ensure upload folder exists
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

# --- Helpers ---
def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

def is_logged_in():
    return session.get('logged_in', False)


def _safe_token_value(data):
    if not isinstance(data, dict):
        return None
    token = data.get('token') or {}
    if isinstance(token, dict):
        return token.get('value')
    return None


def _safe_token_timestamp(data):
    if not isinstance(data, dict):
        return None
    token = data.get('token') or {}
    if isinstance(token, dict):
        return token.get('timestamp')
    return None


def validate_session_token(presented_token, data):
    # Validate that presented_token matches saved token and is not expired
    # Session lifetime (seconds) - fixed 6 hours
    max_age_seconds = 21600
    if not presented_token:
        return False
    token_obj = data.get('token')
    if not token_obj:
        return False
    saved_value = token_obj.get('value')
    timestamp = token_obj.get('timestamp')
    if not saved_value or not timestamp:
        return False
    if presented_token != saved_value:
        return False
    try:
        token_time = datetime.fromisoformat(timestamp)
    except Exception:
        return False
    if datetime.now() - token_time > timedelta(seconds=max_age_seconds):
        return False
    return True


def rename_uploads(filenames):
    """Rename files in the upload folder to a datetime-based filename.

    filenames: list of basenames (not full paths) located in app.config['UPLOAD_FOLDER']
    New filename format: YYYYmmdd_HHMMSS_microsec + original extension
    """
    # pattern for filenames already in the datetime format: YYYY-MM-DD-HHMM and optional counter
    existing_pattern = re.compile(r"^\d{4}-\d{2}-\d{2}-\d{4}(?:-\d+)?$")

    for fname in filenames:
        src = os.path.join(app.config['UPLOAD_FOLDER'], fname)
        if not os.path.exists(src):
            continue
        base, ext = os.path.splitext(fname)
        # If file already uses datetime-based name, skip renaming
        if existing_pattern.match(base):
            continue
        # New filename format: YYYY-MM-DD-HHMM
        new_base = datetime.now().strftime("%Y-%m-%d-%H%M")
        new_name = new_base + ext
        dest = os.path.join(app.config['UPLOAD_FOLDER'], new_name)
        counter = 1
        while os.path.exists(dest):
            new_name = f"{new_base}-{counter}{ext}"
            dest = os.path.join(app.config['UPLOAD_FOLDER'], new_name)
            counter += 1
        os.rename(src, dest)


def _sanitize_wallpaper_filename(original_filename):
    """Create a safe, timestamped filename for wallpapers.

    Format: YYYYmmdd-HHMMSS-slug.ext (slug is lowercased, alnum and dashes, max 30 chars)
    """
    orig = secure_filename(original_filename or '')
    base, ext = os.path.splitext(orig)
    # create a slug: keep letters, numbers and dashes
    slug = re.sub(r'[^A-Za-z0-9\-]+', '-', base).strip('-').lower()
    if not slug:
        slug = 'wallpaper'
    slug = slug[:30]
    timestamp = datetime.now().strftime('%Y%m%d-%H%M%S')
    return f"{timestamp}-{slug}{ext.lower()}"

def load_tokens():
    if not os.path.exists(TOKENS_FILE):
        # Create default tokens file with a freshly generated token
        new_token = secrets.token_hex(16)
        data = {
            "token_required": True,
            "token": {"value": new_token, "timestamp": datetime.now().isoformat()},
            "domain": "",
            "access_password_hash": generate_password_hash("guest")
        }
        save_tokens(data)
        return data
    try:
        with open(TOKENS_FILE, 'r') as f:
            data = json.load(f)
    except json.JSONDecodeError:
        # Corrupted file — recreate with a fresh token
        new_token = secrets.token_hex(16)
        data = {
            "token_required": True,
            "token": {"value": new_token, "timestamp": datetime.now().isoformat()},
            "domain": "",
            "access_password_hash": generate_password_hash("guest")
        }
        save_tokens(data)

    # If the file contains a non-dict JSON value (e.g., `null`) treat as missing and recreate
    if not isinstance(data, dict):
        # Non-dict content (e.g., null) — recreate with a fresh token
        new_token = secrets.token_hex(16)
        data = {
            "token_required": True,
            "token": {"value": new_token, "timestamp": datetime.now().isoformat()},
            "domain": "",
            "access_password_hash": generate_password_hash("guest")
        }
        save_tokens(data)

    # Ensure required fields exist
    data.setdefault("token_required", True)
    data.setdefault("token", None)
    data.setdefault("domain", "")
    data.setdefault("access_password_hash", generate_password_hash("guest"))
    # Wallpaper selection
    data.setdefault('selected_wallpaper', None)
    # Color palette defaults
    data.setdefault('palette', {
        'primary': '#ec4899',
        'text': '#ffffff',
        'hover': '#db2777'
    })
    # If token is explicitly null, generate one now and persist
    if data.get('token') is None:
        new_token = secrets.token_hex(16)
        data['token'] = {"value": new_token, "timestamp": datetime.now().isoformat()}
        save_tokens(data)
    return data


@app.route('/theme.css')
def theme_css():
    data = load_tokens()
    pal = data.get('palette', {})
    primary = pal.get('primary', '#ec4899')
    text = pal.get('text', '#ffffff')
    hover = pal.get('hover', '#db2777')
    css = f":root {{ --btn-bg: {primary}; --btn-text: {text}; --btn-hover: {hover}; }}\n"
    css += ".btn { background-color: var(--btn-bg) !important; color: var(--btn-text) !important; }\n"
    css += ".btn:hover { background-color: var(--btn-hover) !important; }\n"
    css += ".btn-disabled { opacity: 0.6; cursor: not-allowed; }\n"
    resp = Response(css, mimetype='text/css')
    # Enable caching for improved performance; admin UI uses a cache-busting ?t= timestamp
    resp.headers['Cache-Control'] = 'public, max-age=86400'
    # Remove legacy anti-cache headers if present
    resp.headers.pop('Pragma', None)
    resp.headers.pop('Expires', None)
    return resp

def save_tokens(data):
    with open(TOKENS_FILE, 'w') as f:
        json.dump(data, f, indent=4)

# --- Admin with persistent SECRET_KEY and access password ---
def load_admin():
    if os.path.exists(ADMIN_FILE):
        with open(ADMIN_FILE, 'r') as f:
            data = json.load(f)
            # ensure secret_key exists
            if 'secret_key' not in data:
                data['secret_key'] = secrets.token_hex(16)
            # ensure access_password_hash exists
            if 'access_password_hash' not in data:
                data['access_password_hash'] = generate_password_hash("guest")
            save_admin(data)
            return data
    else:
        data = {
            "username": ADMIN_USERNAME,
            "password_hash": generate_password_hash(ADMIN_PASSWORD),
            "require_password_reset": True,
            "secret_key": secrets.token_hex(16),
            "access_password_hash": generate_password_hash("guest")
        }
        save_admin(data)
        return data

def save_admin(data):
    with open(ADMIN_FILE, 'w') as f:
        json.dump(data, f, indent=4)

admin_data = load_admin()
app.secret_key = admin_data['secret_key']

# --- Routes ---
@app.route('/', methods=['GET', 'POST'])
def index():
    data = load_tokens()
    token_required = data.get("token_required", True)

    # Ensure a token exists
    if not data.get("token"):
        new_token = secrets.token_hex(16)
        data['token'] = {"value": new_token, "timestamp": datetime.now().isoformat()}
        save_tokens(data)

    current_token = _safe_token_value(data)

    # Check session token, header, or cookie
    session_token = session.get('guest_token')
    header_token = request.headers.get('X-ACCESS-TOKEN')
    cookie_token = request.cookies.get('guest_token')
    token_to_check = session_token or header_token or cookie_token

    # Allow admin users to bypass guest token requirement; otherwise validate token and expiry
    if token_required and (not is_logged_in()) and not validate_session_token(token_to_check, data):
        return redirect('/login')

    if request.method == 'POST':
        uploaded_files = request.files.getlist('photos')
        saved_files = []
        for file in uploaded_files:
            if file and allowed_file(file.filename):
                original_name = secure_filename(file.filename)
                name, ext = os.path.splitext(original_name)
                tmp_name = original_name
                tmp_path = os.path.join(app.config['UPLOAD_FOLDER'], tmp_name)
                counter = 1
                # Ensure the temporary filename doesn't collide
                while os.path.exists(tmp_path):
                    tmp_name = f"{name}_{counter}{ext}"
                    tmp_path = os.path.join(app.config['UPLOAD_FOLDER'], tmp_name)
                    counter += 1
                file.save(tmp_path)
                saved_files.append(os.path.basename(tmp_path))

        # Rename all newly saved files to datetime-based names
        if saved_files:
            rename_uploads(saved_files)
        return redirect('/gallery')

    return render_template('index.html', groom_name=groom_name, bride_name=bride_name)


@app.route('/gallery')
def gallery():
    data = load_tokens()
    token_required = data.get("token_required", True)
    token_value = _safe_token_value(data)
    session_token = session.get('guest_token')
    header_token = request.headers.get('X-ACCESS-TOKEN')
    cookie_token = request.cookies.get('guest_token')
    token_to_check = session_token or header_token or cookie_token

    # Allow admin users to bypass guest token requirement; otherwise validate token and expiry
    if token_required and (not is_logged_in()) and not validate_session_token(token_to_check, data):
        return redirect(url_for('login'))

    photos = sorted(os.listdir(app.config['UPLOAD_FOLDER']), reverse=True)
    return render_template('gallery.html', groom_name=groom_name, bride_name=bride_name, photos=photos)

@app.route('/uploads/<filename>')
def uploaded_file(filename):
    # Protect direct file access with the same token check
    data = load_tokens()
    token_required = data.get("token_required", True)
    token_value = _safe_token_value(data)
    session_token = session.get('guest_token')
    header_token = request.headers.get('X-ACCESS-TOKEN')
    cookie_token = request.cookies.get('guest_token')
    token_to_check = session_token or header_token or cookie_token

    # Allow admin users to bypass guest token requirement; otherwise validate token and expiry
    if token_required and (not is_logged_in()) and not validate_session_token(token_to_check, data):
        return redirect(url_for('login'))

    return send_from_directory(app.config['UPLOAD_FOLDER'], filename)

# --- Guest Login ---
@app.route('/login', methods=['GET', 'POST'])
def login():
    data = load_tokens()
    access_password_hash = admin_data.get("access_password_hash")

    if request.method == 'POST':
        entered_password = request.form.get('access_password', '')  # matches HTML
        if check_password_hash(access_password_hash, entered_password):
            # Generate token if it doesn't exist
            if not data.get("token"):
                new_token = secrets.token_hex(16)
                data['token'] = {"value": new_token, "timestamp": datetime.now().isoformat()}
                save_tokens(data)

            # Store token in session
            session['guest_token'] = _safe_token_value(data)

            # Set a cookie valid for 6 hours (21600 seconds)
            resp = make_response(redirect('/'))
            resp.set_cookie('guest_token', _safe_token_value(data), max_age=21600, httponly=True, samesite='Lax')
            return resp

        else:
            flash('Incorrect password.', 'error')

    return render_template('login.html')


# --- Admin System ---
@app.route('/admin/login', methods=['GET', 'POST'])
def admin_login():
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        if username == admin_data["username"] and check_password_hash(admin_data["password_hash"], password):
            session['logged_in'] = True
            if admin_data.get("require_password_reset", True):
                return redirect(url_for('admin_reset_password'))
            flash('Login successful!', 'success')
            return redirect(url_for('admin'))
        else:
            flash('Invalid credentials. Please try again.', 'error')
    return render_template('admin_login.html')

@app.route('/admin')
def admin():
    if not is_logged_in():
        return redirect(url_for('admin_login'))
    # Render the admin landing page. Provide guest token and config so UI can manage token/QR.
    data = load_tokens()
    # Defensive: if load_tokens returned None or non-dict, recreate defaults and continue
    if not isinstance(data, dict):
        app.logger.warning('tokens.json invalid or corrupted — recreating defaults')
        data = {
            "token_required": True,
            "token": None,
            "domain": "",
            "access_password_hash": generate_password_hash("guest")
        }
        save_tokens(data)

    token_value = (data.get('token') or {}).get('value')
    domain = data.get('domain', "")

    qr_img_data = None
    if domain:
        qr = qrcode.QRCode(version=1, box_size=10, border=4)
        qr.add_data(domain)
        qr.make(fit=True)
        try:
            img = qr.make_image(fill_color="black", back_color="white")
            buffer = BytesIO()
            img.save(buffer, format="PNG")
            buffer.seek(0)
            qr_img_data = f"data:image/png;base64,{base64.b64encode(buffer.getvalue()).decode()}"
        except Exception:
            try:
                from qrcode.image.svg import SvgImage
                img = qr.make_image(image_factory=SvgImage)
                buffer = BytesIO()
                img.save(buffer)
                svg_bytes = buffer.getvalue()
            except Exception:
                svg_str = qr.make_image(image_factory=qrcode.image.svg.SvgImage).to_string()
                svg_bytes = svg_str.encode('utf-8')
            qr_img_data = f"data:image/svg+xml;base64,{base64.b64encode(svg_bytes).decode()}"

    # Wallpaper info: list available wallpapers inside WALLPAPER_DIR
    wallpapers = []
    try:
        for fn in sorted(os.listdir(WALLPAPER_DIR), reverse=True):
            if allowed_file(fn):
                wallpapers.append(fn)
    except Exception:
        wallpapers = []

    selected = data.get('selected_wallpaper')
    selected_url = url_for('static', filename=f'wallpapers/{selected}') if selected else None

    return render_template('admin.html', token=token_value, qr_img_data=qr_img_data, config=data,
                           wallpapers=wallpapers, selected=selected, selected_url=selected_url)

@app.route('/admin/update-access-password', methods=['POST'])
def update_access_password():
    if not is_logged_in():
        return redirect(url_for('admin_login'))

    new_password = request.form.get('new_access_password', '').strip()
    if not new_password:
        flash('Password cannot be empty.', 'error')
        return redirect(url_for('admin'))

    data = load_tokens()
    admin_data['access_password_hash'] = generate_password_hash(new_password)
    save_tokens(data)
    save_admin(admin_data)
    flash('Access password updated successfully!', 'success')
    return redirect(url_for('admin'))

@app.route('/admin/update-settings', methods=['POST'])
def update_settings():
    if not is_logged_in():
        return redirect(url_for('admin_login'))

    data = load_tokens()
    data['token_required'] = request.form.get('token_required') == 'on'
    save_tokens(data)
    flash('Settings updated successfully!', 'success')
    return redirect(url_for('admin'))


@app.route('/admin/update-theme', methods=['POST'])
def admin_update_theme():
    if not is_logged_in():
        return redirect(url_for('admin_login'))
    primary = request.form.get('primary_color', '').strip() or '#ec4899'
    text = request.form.get('text_color', '').strip() or '#ffffff'
    hover = request.form.get('hover_color', '').strip() or '#db2777'
    data = load_tokens()
    data['palette'] = {'primary': primary, 'text': text, 'hover': hover}
    save_tokens(data)
    flash('Theme updated successfully!', 'success')
    # Redirect back to admin (no query timestamp). Theme CSS remains cached;
    # admin UI will continue to work without appending a timestamp to the URL.
    return redirect(url_for('admin'))


@app.route('/admin/reset-theme', methods=['POST'])
def admin_reset_theme():
    if not is_logged_in():
        return redirect(url_for('admin_login'))
    data = load_tokens()
    default = {'primary': '#ec4899', 'text': '#ffffff', 'hover': '#db2777'}
    data['palette'] = default
    save_tokens(data)
    flash('Palette reset to default values.', 'success')
    return redirect(url_for('admin'))

@app.route('/admin/reset-password', methods=['GET', 'POST'])
def admin_reset_password():
    if not is_logged_in():
        return redirect(url_for('admin_login'))

    if request.method == 'POST':
        new_password = request.form.get('new_password')
        confirm_password = request.form.get('confirm_password')
        if new_password != confirm_password:
            flash('Passwords do not match.', 'error')
        elif not new_password:
            flash('Password cannot be empty.', 'error')
        else:
            admin_data['password_hash'] = generate_password_hash(new_password)
            admin_data['require_password_reset'] = False
            save_admin(admin_data)
            flash('Password updated successfully!', 'success')
            return redirect(url_for('admin'))
    return render_template('admin_reset_password.html')

@app.route('/admin/generate-qr', methods=['POST'])
def admin_generate_qr():
    if not is_logged_in():
        return {"error": "Unauthorized"}, 401

    data = load_tokens()
    custom_domain = request.form.get('custom_domain', '').strip()
    if not custom_domain:
        return {"error": "No domain provided"}, 400

    # Save the custom domain
    data['domain'] = custom_domain
    save_tokens(data)

    # QR code uses the domain directly, no token appended
    qr = qrcode.QRCode(version=1, box_size=10, border=4)
    qr.add_data(custom_domain.rstrip('/'))
    qr.make(fit=True)
    # Prefer PNG (Pillow). If Pillow is not available, fall back to SVG.
    try:
        img = qr.make_image(fill_color="black", back_color="white")
        buffer = BytesIO()
        img.save(buffer, format="PNG")
        buffer.seek(0)
        qr_img_b64 = base64.b64encode(buffer.getvalue()).decode()
        qr_data_url = f"data:image/png;base64,{qr_img_b64}"
    except Exception:
        try:
            from qrcode.image.svg import SvgImage
            img = qr.make_image(image_factory=SvgImage)
            buffer = BytesIO()
            # SvgImage provides a save method
            img.save(buffer)
            svg_bytes = buffer.getvalue()
        except Exception:
            # Last resort: get string representation
            svg_str = qr.make_image(image_factory=qrcode.image.svg.SvgImage).to_string()
            svg_bytes = svg_str.encode('utf-8')
        qr_data_url = f"data:image/svg+xml;base64,{base64.b64encode(svg_bytes).decode()}"

    return {"url": custom_domain.rstrip('/'), "qr": qr_data_url}


@app.route('/admin/generate-new-token', methods=['POST'])
def admin_generate_new_token():
    if not is_logged_in():
        return {"error": "Unauthorized"}, 401

    data = load_tokens()
    # Generate a new token
    new_token = secrets.token_hex(16)
    data['token'] = {"value": new_token, "timestamp": datetime.now().isoformat()}
    save_tokens(data)
    # Return token and set guest cookie so browser immediately uses it
    resp = make_response(jsonify({"token": new_token}))
    resp.set_cookie('guest_token', new_token, max_age=21600, httponly=True, samesite='Lax')
    return resp


@app.route('/admin/upload-wallpaper', methods=['POST'])
def admin_upload_wallpaper():
    if not is_logged_in():
        return redirect(url_for('admin_login'))

    file = request.files.get('wallpaper')
    if not file:
        flash('No file selected.', 'error')
        return redirect(url_for('admin'))

    if not allowed_file(file.filename):
        flash('Invalid file type. Allowed: png, jpg, jpeg, gif, heic', 'error')
        return redirect(url_for('admin'))

    # Save file into WALLPAPER_DIR using a sanitized, timestamped name and ensure uniqueness.
    candidate = _sanitize_wallpaper_filename(file.filename)
    name, ext = os.path.splitext(candidate)
    counter = 1
    dest_path = os.path.join(WALLPAPER_DIR, candidate)
    while os.path.exists(dest_path):
        candidate = f"{name}-{counter}{ext}"
        dest_path = os.path.join(WALLPAPER_DIR, candidate)
        counter += 1

    try:
        # Save the uploaded file stream directly
        file.stream.seek(0)
        with open(dest_path, 'wb') as out_f:
            out_f.write(file.stream.read())

        # Mark the newly uploaded wallpaper as selected
        data = load_tokens()
        data['selected_wallpaper'] = candidate
        save_tokens(data)

        # Also copy the selected wallpaper into the legacy static/wallpaper.png path
        try:
            shutil.copyfile(dest_path, os.path.join('static', 'wallpaper.png'))
        except Exception:
            app.logger.exception('Failed to copy selected wallpaper to static/wallpaper.png')

        flash('Wallpaper uploaded and selected successfully.', 'success')
    except Exception:
        app.logger.exception('Failed to save wallpaper')
        flash('Failed to save uploaded image.', 'error')

    return redirect(url_for('admin'))


@app.route('/admin/logout')
def admin_logout():
    session.clear()
    flash('You have been logged out.', 'info')
    return redirect(url_for('admin_login'))


@app.route('/logout')
def logout():
    # Clear guest session token and cookie
    session.pop('guest_token', None)
    resp = make_response(redirect(url_for('login')))
    resp.set_cookie('guest_token', '', expires=0)
    flash('You have been logged out.', 'info')
    return resp


@app.route('/admin/select-wallpaper', methods=['POST'])
def admin_select_wallpaper():
    if not is_logged_in():
        return redirect(url_for('admin_login'))

    selected = request.form.get('selected')
    if not selected:
        flash('No wallpaper selected.', 'error')
        return redirect(url_for('admin'))

    # Validate the selected file exists in the wallpapers dir
    if not os.path.exists(os.path.join(WALLPAPER_DIR, selected)):
        flash('Selected wallpaper not found.', 'error')
        return redirect(url_for('admin'))

    data = load_tokens()
    data['selected_wallpaper'] = selected
    save_tokens(data)
    # Copy to legacy static/wallpaper.png so templates referencing it continue to work
    try:
        src = os.path.join(WALLPAPER_DIR, selected)
        dst = os.path.join('static', 'wallpaper.png')
        shutil.copyfile(src, dst)
    except Exception:
        app.logger.exception('Failed to copy selected wallpaper to static/wallpaper.png')
    flash('Selected wallpaper updated.', 'success')
    return redirect(url_for('admin'))

# --- Run the app ---
# Note: For production, use Hypercorn or another WSGI/ASGI server.
# The following block is kept only for local testing convenience, 

if __name__ == '__main__':
    import sys
    # Uncomment for debugging
    app.run(host='0.0.0.0', port=5000, debug=True)
