from flask import Flask, render_template, request, redirect, url_for, send_from_directory, session, flash, send_file
import os
from datetime import datetime
from werkzeug.utils import secure_filename
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.middleware.proxy_fix import ProxyFix
import secrets
import json
import qrcode
from io import BytesIO
import base64

app = Flask(__name__)
app.jinja_env.filters['b64encode'] = lambda data: base64.b64encode(data).decode()
app.wsgi_app = ProxyFix(app.wsgi_app, x_proto=1, x_host=1)


# --- Configuration ---
app.secret_key = os.environ.get('SECRET_KEY', secrets.token_hex(16))
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'heic'}
app.config['UPLOAD_FOLDER'] = 'uploads'
app.config['MAX_CONTENT_LENGTH'] = 14 * 1024 * 1024  # 14MB limit

TOKENS_FILE = 'tokens.json'
groom_name = os.environ.get('GROOM_NAME', 'Default Groom')
bride_name = os.environ.get('BRIDE_NAME', 'Default Bride')

# --- Admin Credentials ---
ADMIN_USERNAME = 'admin'
ADMIN_PASSWORD = 'password' # Default password!! should be changed on first login

# --- Helpers ---
def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

def is_logged_in():
    return session.get('logged_in', False)

def load_tokens():
    if os.path.exists(TOKENS_FILE):
        try:
            with open(TOKENS_FILE, 'r') as f:
                data = json.load(f)
        except json.JSONDecodeError:
            data = {}

        # Ensure keys exist
        if "token_required" not in data:
            data["token_required"] = True
        if "token" not in data or not isinstance(data["token"], dict) or "value" not in data["token"]:
            data["token"] = None

        return data
    return {"token_required": True, "token": None}

def save_tokens(data):
    with open(TOKENS_FILE, 'w') as f:
        json.dump(data, f, indent=4)
        
def load_admin():
    admin_data = {
        "username": "admin",
        "password_hash": generate_password_hash("password"),
        "require_password_reset": True
    }
    if os.path.exists("admin.json"):
        with open("admin.json", "r") as f:
            try:
                data = json.load(f)
                admin_data["username"] = data.get("username", "admin")
                admin_data["password_hash"] = data.get("password_hash", admin_data["password_hash"])
                admin_data["require_password_reset"] = data.get("require_password_reset", True)
            except json.JSONDecodeError:
                save_admin(admin_data)
    else:
        save_admin(admin_data)
    return admin_data



def save_admin(data):
    with open("admin.json", "w") as f:
        json.dump(data, f, indent=4)

# --- Routes ---
@app.route('/', methods=['GET', 'POST'])
def index():
    data = load_tokens()
    token_required = data.get("token_required", True)
    token_info = data.get("token")
    current_token = token_info['value'] if token_info else None

    # Determine the token depending on request type
    if request.method == 'POST':
        user_token = request.form.get('token')  # POST form sends token here
    else:
        user_token = request.args.get('token')  # GET query string

    # Verify token if required
    if token_required:
        if not user_token or user_token != current_token:
            return "Unauthorized: Invalid or missing token", 401

    # Handle file upload
    if request.method == 'POST':
        uploaded_files = request.files.getlist('photos')  # getlist for multiple files
        for file in uploaded_files:
            if file and allowed_file(file.filename):
                filename = datetime.now().strftime("%Y%m%d_%H%M%S_") + secure_filename(file.filename)
                file.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))
        return redirect(url_for('gallery', token=current_token))

    return render_template(
        'index.html',
        groom_name=groom_name,
        bride_name=bride_name,
        token=current_token  # pass token to template
    )


@app.route('/gallery')
def gallery():
    data = load_tokens()
    token_required = data.get("token_required", True)
    token_info = data.get("token")
    current_token = token_info['value'] if token_info else None

    # Verify token if required
    if token_required:
        token = request.args.get('token')
        if not token or token != current_token:
            return "Unauthorized: Invalid or missing token", 401

    photos = sorted(os.listdir(app.config['UPLOAD_FOLDER']), reverse=True)
    return render_template('gallery.html', groom_name=groom_name, bride_name=bride_name, photos=photos)

@app.route('/uploads/<filename>')
def uploaded_file(filename):
    return send_from_directory(app.config['UPLOAD_FOLDER'], filename)

# --- Admin System ---
@app.route('/admin/login', methods=['GET', 'POST'])
def admin_login():
    admin_data = load_admin()
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        if username == admin_data["username"] and check_password_hash(admin_data["password_hash"], password):
            session['logged_in'] = True
            # Redirect to password reset if required
            if admin_data.get("require_password_reset", True):
                return redirect(url_for('admin_reset_password'))
            flash('Login successful!', 'success')
            return redirect(url_for('admin_dashboard'))
        else:
            flash('Invalid credentials. Please try again.', 'error')
    return render_template('admin_login.html')

@app.route('/admin/reset-password', methods=['GET', 'POST'])
def admin_reset_password():
    if not is_logged_in():
        return redirect(url_for('admin_login'))

    admin_data = load_admin()

    if request.method == 'POST':
        new_password = request.form.get('new_password')
        confirm_password = request.form.get('confirm_password')

        if new_password != confirm_password:
            flash('Passwords do not match.', 'error')
        elif not new_password:
            flash('Password cannot be empty.', 'error')
        else:
            # Hash the new password
            admin_data['password_hash'] = generate_password_hash(new_password)
            
            # Mark password as changed
            admin_data['require_password_reset'] = False
            
            # Save changes to admin.json
            save_admin(admin_data)

            flash('Password updated successfully!', 'success')
            return redirect(url_for('admin_dashboard'))

    return render_template('admin_reset_password.html')


@app.route('/admin/dashboard', methods=['GET', 'POST'])
def admin_dashboard():
    if not is_logged_in():
        return redirect(url_for('admin_login'))

    data = load_tokens() or {}
    token_info = data.get("token")
    token_value = token_info['value'] if token_info else None
    qr_img_data = None
    token_required = data.get("token_required", True)

    # Handle custom domain update
    if request.method == 'POST' and request.form.get('generate_qr'):
        custom_domain = request.form.get('custom_url', '').strip()
        if custom_domain:
            data['domain'] = custom_domain
            save_tokens(data)

    # Determine base URL
    base_url = data.get('domain', url_for('index', _external=True))

    # Append token to url only if required and a token exists
    if token_required and token_value:
        url_with_token = base_url.rstrip('/') + f"?token={token_value}"
    else:
        url_with_token = base_url

    # Generate QR code as PNG bytes
    qr = qrcode.QRCode(version=1, box_size=10, border=4)
    qr.add_data(url_with_token)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    buffer = BytesIO()
    img.save(buffer, format="PNG")
    buffer.seek(0)
    qr_img_data = buffer.getvalue()

    return render_template(
        'admin_dashboard.html',
        token=token_value,
        qr_img_data=qr_img_data,
        config=data
    )



# --- Endpoint for updating settings ---
@app.route('/admin/update-settings', methods=['POST'])
def update_settings():
    if not is_logged_in():
        return redirect(url_for('admin_login'))

    data = load_tokens() or {}
    data['token_required'] = request.form.get('token_required') == 'on'
    save_tokens(data)
    flash('Settings updated successfully!', 'success')
    return redirect(url_for('admin_dashboard'))

@app.route('/generate_qr', methods=['POST'])
def generate_qr():
    if not is_logged_in():
        return redirect(url_for('admin_login'))

    data = load_tokens() or {}
    token_value = data.get("token", {}).get("value")
    custom_domain = request.form.get('custom_domain', '').strip()

    # Determine URL
    if data.get('token_required', True) and token_value:
        url_with_token = (custom_domain or url_for('index', _external=True)).rstrip('/') + f"?token={token_value}"
    else:
        url_with_token = (custom_domain or url_for('index', _external=True)).rstrip('/')

    # Generate QR code
    qr = qrcode.QRCode(version=1, box_size=10, border=4)
    qr.add_data(url_with_token)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    buffer = BytesIO()
    img.save(buffer, format="PNG")
    buffer.seek(0)
    qr_img_b64 = base64.b64encode(buffer.getvalue()).decode()

    # Save custom domain
    if custom_domain:
        data['domain'] = custom_domain
        save_tokens(data)

    return {"url": url_with_token, "qr": qr_img_b64}


@app.route('/generate_token', methods=['POST'])
def generate_token():
    if not is_logged_in():
        return redirect(url_for('admin_login'))

    data = load_tokens() or {}
    new_token_value = secrets.token_hex(16)
    token_info = {"timestamp": datetime.now().isoformat(), "value": new_token_value}
    data['token'] = token_info
    save_tokens(data)

    qr = qrcode.QRCode(version=1, box_size=10, border=4)
    qr.add_data(url_for('index', _external=True) + f"?token={new_token_value}")
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    buffer = BytesIO()
    img.save(buffer, format="PNG")
    buffer.seek(0)
    qr_img_b64 = base64.b64encode(buffer.getvalue()).decode()

    return {"token": new_token_value, "qr": qr_img_b64}


@app.route('/admin/logout')
def admin_logout():
    session.clear()
    flash('You have been logged out.', 'info')
    return redirect(url_for('admin_login'))

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=False)
