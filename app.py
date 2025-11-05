from flask import Flask, request, redirect, render_template, make_response, send_from_directory, jsonify
from functools import wraps
from werkzeug.utils import secure_filename
from datetime import datetime, timedelta
from typing import Tuple
import os
import json
import hashlib
import secrets
import string
import uuid
import base64
import qrcode
import io

app = Flask(__name__)

VALID_EXTENSIONS = (".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", "heic", "svg")
UPLOAD_FOLDER = "/data/uploads"
BANNED_FILE = "/data/banned.json"
LOG_PATH = "/data/login_attempts.log"


BRIDE = os.environ.get("BRIDE", "Madeleine")
GROOM = os.environ.get("GROOM", "Alexander")

# Track failed login attempts per IP
FAILED_LOGINS = {}


# Configurable limits
MAX_FAILED_ATTEMPTS = 15
BAN_DURATION_MINUTES = 15


# Load banned IPs
def load_banned_ips():
    if os.path.exists(BANNED_FILE):
        with open(BANNED_FILE, "r") as f:
            banned_list = json.load(f)
            banned = {}
            for entry in banned_list:
                ip = entry["address"]
                ts = entry["time"]
                banned[ip] = datetime.fromisoformat(ts)
            return banned
    return {}

# Save banned IPs
def save_banned_ips():
    banned_list = [{"address": ip, "time": ts.isoformat()} for ip, ts in banned_ips.items()]
    with open(BANNED_FILE, "w") as f:
        json.dump(banned_list, f, indent=4)

        
        
def hash_password(password: str) -> str:
    """Hash a password using SHA-256 and return the hex digest."""
    return hashlib.sha256(password.encode()).hexdigest()

def ensure_admin_file():
    filename = "admin.json"

    if not os.path.exists(filename):
        # Default admin password
        admin_password_hashed = hash_password("password")

        # Generate a random 64-character user password
        user_password_raw = ''.join(secrets.choice(string.ascii_letters + string.digits) for _ in range(64))
        user_password_hashed = hash_password(user_password_raw)

        # Default custom host
        custom_host = "localhost"

        # Create JSON content
        data = {
            "admin_password": admin_password_hashed,
            "default_admin_password": True,
            "user_password": user_password_hashed,
            "custom_host": custom_host
            
        }

        # Write to admin.json
        with open(filename, "w") as f:
            json.dump(data, f, indent=4)

        print(f"{filename} created with default credentials.")
        print(f"Random user password (plain): {user_password_raw}")  # Keep this for reference
    else:
        print(f"{filename} already exists.")
        
def ensure_token_file():
    filename = "token.json"
    
    if not os.path.exists(filename):
        # Generate a session token
        session_token = str(uuid.uuid4())
        
        # Create the JSON content
        data = {"session_token": session_token}
        
        # Write to token.json
        with open(filename, "w") as f:
            json.dump(data, f, indent=4)
        
        print(f"{filename} created with session token: {session_token}")
    else:
        print(f"{filename} already exists.")
        
def ensure_banned_file():
    if not os.path.exists(BANNED_FILE):
        with open(BANNED_FILE, "w") as f:
            json.dump({}, f, indent=4)
        print(f"{BANNED_FILE} created.")


ensure_token_file()
ensure_admin_file()
os.makedirs(os.path.join(app.root_path, "data"), exist_ok=True)
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
ensure_banned_file()

banned_ips = load_banned_ips()


def validate_token():
    """
    Validates the user's session token.
    If invalid or missing, redirects to login.html
    """
    # Load the stored token from token.json
    token_file = "token.json"
    if not os.path.exists(token_file):
        return redirect("/login")  # token file doesn't exist
    
    with open(token_file, "r") as f:
        data = json.load(f)
    
    stored_token = data.get("session_token")
    
    # Get token from user's cookie
    user_token = request.cookies.get("session_token")
    
    if not user_token or user_token != stored_token:
        return False  # invalid or missing token
    
    # Token is valid
    return True



def allowed_file(filename):
    """Check if the uploaded file has an allowed extension."""
    return '.' in filename and os.path.splitext(filename)[1].lower() in VALID_EXTENSIONS



# Check if IP is currently banned
def is_ip_banned(ip_address: str) -> Tuple[bool, str]:
    if ip_address in banned_ips:
        if datetime.utcnow() < banned_ips[ip_address]:
            return True, "Maximum login attempts exceeded! Your IP has been banned"
        else:
            # Ban expired
            del banned_ips[ip_address]
            if ip_address in FAILED_LOGINS:
                del FAILED_LOGINS[ip_address]
            save_banned_ips()
    return False, ""

def log_login_attempt(ip_address: str, username_type: str, success: bool):
    timestamp = datetime.utcnow().isoformat()
    status = "SUCCESS" if success else "FAILURE"
    log_line = f"[{timestamp}] {status} login attempt ({username_type}) from IP: {ip_address}\n"

    # Ensure the ./data directory exists
    os.makedirs("data", exist_ok=True)

    # Store the log file inside ./data/
    log_path = LOG_PATH

    with open(log_path, "a") as f:
        f.write(log_line)

    if success:
        # Reset failed attempts and remove any ban
        FAILED_LOGINS.pop(ip_address, None)
        if ip_address in banned_ips:
            del banned_ips[ip_address]
            save_banned_ips()
    else:
        # Increment failed attempts
        FAILED_LOGINS[ip_address] = FAILED_LOGINS.get(ip_address, 0) + 1

        # Ban if exceeded
        if FAILED_LOGINS[ip_address] >= MAX_FAILED_ATTEMPTS:
            ban_until = datetime.utcnow() + timedelta(minutes=BAN_DURATION_MINUTES)
            banned_ips[ip_address] = ban_until
            save_banned_ips()




# ----- Routes -----

def admin_required(func):
    @wraps(func)
    def wrapper(*args, **kwargs):
        cookie_logged_in = request.cookies.get("admin_logged_in")
        cookie_token = request.cookies.get("admin_session_token")

        if not cookie_logged_in or cookie_logged_in != "true" or not cookie_token:
            return redirect("/admin")

        # Verify server-side token and expiry
        with open("admin.json", "r") as f:
            admin_data = json.load(f)

        session_token = admin_data.get("session_token")
        session_expiry = admin_data.get("session_expiry")

        if not session_token or session_token != cookie_token:
            return redirect("/admin")

        if not session_expiry or datetime.utcnow() > datetime.fromisoformat(session_expiry):
            # Session expired
            return redirect("/admin")

        return func(*args, **kwargs)
    return wrapper

def token_required(func):
    """Decorator to protect routes that require a valid session token."""
    @wraps(func)
    def decorated_function(*args, **kwargs):
        token_file_path = "token.json"
        if not os.path.exists(token_file_path):
            return redirect("/login")
        
        # Use a different variable name for the file
        with open(token_file_path, "r") as file_obj:
            data = json.load(file_obj)
        stored_token = data.get("session_token")

        # Get user's cookie token
        user_token = request.cookies.get("session_token")

        if not user_token or user_token != stored_token:
            return redirect("/login")

        # Call the original route function
        return func(*args, **kwargs)
    return decorated_function


@app.route("/")
@token_required
def homepage():
    # Validate token before showing home page
    if not validate_token():  # if it returned a redirect
        return redirect("/login")
    # Get optional banner message from query parameter
    message = request.args.get("message", "")
    
    return render_template("index.html", bride=BRIDE, groom=GROOM, message=message)



@app.route("/login")
def login():
    return render_template("login.html")

@app.route("/validate_login", methods=["POST"])
def validate_login():
    client_ip = request.remote_addr

    # Check if IP is banned
    banned, message = is_ip_banned(client_ip)
    if banned:
        return render_template("login.html", message=message)

    password_input = request.form.get("password")

    # Load admin.json
    with open("admin.json", "r") as f:
        admin_data = json.load(f)

    stored_user_password_hashed = admin_data.get("user_password")
    input_hashed = hash_password(password_input)

    if input_hashed == stored_user_password_hashed:
        # Log successful attempt
        log_login_attempt(client_ip, "user", True)

        # Correct password -> return cookie with session token
        with open("token.json", "r") as f:
            token_data = json.load(f)
        
        session_token = token_data.get("session_token")
        response = make_response(redirect("/"))
        response.set_cookie("session_token", session_token)
        return response
    else:
        # Log failed attempt
        log_login_attempt(client_ip, "user", False)

        message = "Invalid password"
        return render_template("login.html", message=message)


    
@app.route("/gallery")
@token_required
def gallery():
    upload_folder = UPLOAD_FOLDER

    # Ensure the uploads directory exists
    if not os.path.exists(upload_folder):
        os.makedirs(upload_folder)

    # Get all image files (basic filter by extension)
    images = [f for f in os.listdir(upload_folder) if f.lower().endswith(VALID_EXTENSIONS)]

    return render_template("gallery.html", images=images, bride=BRIDE, groom=GROOM)



@app.route("/upload", methods=["POST"])
@token_required
def upload_image():
    files = request.files.getlist("file")

    if not files or all(f.filename == "" for f in files):
        return redirect("/?message=No images attached")  # <-- redirect with banner

    os.makedirs(UPLOAD_FOLDER, exist_ok=True)

    for file in files:
        if file and allowed_file(file.filename):
            filename = secure_filename(file.filename)
            file.save(os.path.join(UPLOAD_FOLDER, filename))
    return redirect("/gallery")




# Serve images from the uploads folder
@app.route("/uploads/<filename>")
def uploaded_file(filename):
    return send_from_directory(UPLOAD_FOLDER, filename)

    
# Admin Panel
@app.route("/admin")
def admin_page():
    # Get optional banner message from query parameter
    message = request.args.get("message", "")
    return render_template("admin.html", message=message)



@app.route("/validate_admin", methods=["POST"])
def validate_admin():
    client_ip = request.remote_addr

    # Check if IP is banned
    banned, message = is_ip_banned(client_ip)
    if banned:
        return redirect(f"/admin?message={message}")
    
    admin_password_input = request.form.get("password")

    with open("admin.json", "r") as f:
        admin_data = json.load(f)

    stored_admin_password_hashed = admin_data.get("admin_password")
    input_hashed = hash_password(admin_password_input)

    if input_hashed == stored_admin_password_hashed:
        # Log successful attempt
        log_login_attempt(client_ip, "admin", True)

        # Successful login logic (set cookie etc.)
        session_token = str(uuid.uuid4())
        admin_data["session_token"] = session_token
        admin_data["session_expiry"] = (datetime.utcnow() + timedelta(minutes=20)).isoformat()
        with open("admin.json", "w") as f:
            json.dump(admin_data, f, indent=4)

        if admin_data.get("default_admin_password", True):
            redirect_url = "/update_admin_password?force_reset=true"
        else:
            redirect_url = "/gallery_config"

        response = make_response(redirect(redirect_url))
        response.set_cookie("admin_logged_in", "true", max_age=20*60, httponly=True)
        response.set_cookie("admin_session_token", session_token, max_age=20*60, httponly=True)
        return response

    # Log failed attempt
    log_login_attempt(client_ip, "admin", False)

    return redirect("/admin?message=Invalid admin password")





@app.route("/update_admin_password", methods=["GET", "POST"])
def update_admin_password():
    with open("admin.json", "r") as f:
        admin_data = json.load(f)

    # Only allow access if coming from login redirect with default password
    if request.method == "GET":
        if not request.args.get("force_reset") or not admin_data.get("default_admin_password", False):
            return redirect("/admin")
        # Render password change form
        return render_template("change_password.html")

    # POST logic: update password
    new_password = request.form.get("new_password")
    if not new_password:
        return "Password cannot be empty", 400

    admin_data["admin_password"] = hash_password(new_password)
    admin_data["default_admin_password"] = False

    with open("admin.json", "w") as f:
        json.dump(admin_data, f, indent=4)

    # Redirect to gallery configuration page after password change
    return redirect("/gallery_config")



@app.route("/gallery_config")
@admin_required
def gallery_config():
    # Load current session token
    token_file = "token.json"
    current_token = ""
    if os.path.exists(token_file):
        with open(token_file, "r") as f:
            token_data = json.load(f)
            current_token = token_data.get("session_token", "")

    # Load host from admin.json
    host = ""
    if os.path.exists("admin.json"):
        with open("admin.json", "r") as f:
            admin_data = json.load(f)
            host = admin_data.get("host", "")

    # Generate QR code if host exists
    qr_image = ""
    if host:
        qr = qrcode.make(host)
        buffer = io.BytesIO()
        qr.save(buffer, format="PNG")
        qr_image = "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("utf-8")

    return render_template(
        "gallery_config.html",
        current_token=current_token,
        host=host,
        qr_image=qr_image
    )



@app.route("/update_user_password", methods=["POST"])
@admin_required
def update_user_password():
    # For both AJAX (JSON) and form submission
    if request.is_json:
        new_user_password = request.json.get("new_user_password")
    else:
        new_user_password = request.form.get("new_user_password")

    if not new_user_password:
        return jsonify({"error": "Password cannot be empty"}), 400

    with open("admin.json", "r") as f:
        admin_data = json.load(f)

    admin_data["user_password"] = hash_password(new_user_password)

    with open("admin.json", "w") as f:
        json.dump(admin_data, f, indent=4)

    return jsonify({"message": "User access password updated successfully!"})



@app.route("/generate_token", methods=["POST"])
@admin_required  # Ensure only admin can generate
def generate_token():
    # Generate new token
    new_token = str(uuid.uuid4())

    # Save to token.json
    with open("token.json", "w") as f:
        json.dump({"session_token": new_token}, f, indent=4)

    # Return JSON (no redirects)
    return jsonify({"new_token": new_token})


@app.route("/update_host", methods=["POST"])
@admin_required
def update_host():
    domain = request.json.get("domain", "").strip()
    if not domain:
        return {"error": "No domain provided"}, 400

    # Load admin.json
    with open("admin.json", "r") as f:
        admin_data = json.load(f)

    admin_data["host"] = domain

    # Save updated JSON
    with open("admin.json", "w") as f:
        json.dump(admin_data, f, indent=4)

    return {"host": domain}, 200


@app.route("/generate_qr", methods=["POST"])
@admin_required
def generate_qr():
    data = request.get_json()
    domain = data.get("domain", "").strip()

    if not domain:
        return jsonify({"error": "No domain provided"}), 400


    qr = qrcode.make(domain)
    buffer = io.BytesIO()
    qr.save(buffer, format="PNG")
    qr_image = "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("utf-8")

    # Save to admin.json for persistence
    with open("admin.json", "r") as f:
        admin_data = json.load(f)
    admin_data["host"] = domain
    with open("admin.json", "w") as f:
        json.dump(admin_data, f, indent=4)

    return jsonify({"qr_image": qr_image}), 200

@app.route("/admin_logout")
def admin_logout():
    with open("admin.json", "r") as f:
        admin_data = json.load(f)
    admin_data.pop("session_token", None)
    admin_data.pop("session_expiry", None)
    with open("admin.json", "w") as f:
        json.dump(admin_data, f, indent=4)

    response = make_response(redirect("/admin"))
    response.set_cookie("admin_logged_in", "", expires=0)
    response.set_cookie("admin_session_token", "", expires=0)
    return response


if __name__ == '__main__': 
    ensure_token_file()
    ensure_admin_file()
    # Uncomment ONLY FOR DEV TESTING
    # app.run(host="0.0.0.0", port="8000", debug=True)
