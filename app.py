"""
CampusFind — Python Flask Backend
Includes:
- SQLite database with safe migrations (students, items, claims)
- Student registration, login, logout (Werkzeug password hashing + Flask sessions)
- Public homepage, Lost Items, Found Items, and search/filter API
- Protected reporting forms with secure optional image uploads
- Item Claiming & Return Confirmation System with strict ownership enforcement
"""

from contextlib import contextmanager
from datetime import date, datetime
from functools import wraps
import os
import re
import secrets
import sqlite3
from urllib.parse import urlparse
import uuid

import click
from flask import (
    Flask,
    abort,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.exceptions import RequestEntityTooLarge
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

# ==================================================
# 1. FLASK APP CONFIGURATION
# ==================================================
app = Flask(__name__)

# Load SECRET_KEY from environment variable (recommended).
# Falls back to a random key for quick local testing if not set yet.
env_secret_key = os.environ.get("SECRET_KEY")
if not env_secret_key:
    env_secret_key = secrets.token_hex(32)
    print(
        "[CampusFind] Note: SECRET_KEY environment variable is not set. "
        "Using a temporary key for this session."
    )

app.config["SECRET_KEY"] = env_secret_key
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
# Note: When deploying over HTTPS in production, also set:
# app.config["SESSION_COOKIE_SECURE"] = True

# Paths for the SQLite database and uploaded images
BASE_DIR = os.path.abspath(os.path.dirname(__file__))
DB_PATH = os.path.join(BASE_DIR, "campusfind.db")
UPLOAD_FOLDER = os.path.join(BASE_DIR, "static", "uploads")

# File upload security settings
app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024  # 5 MB maximum upload size

ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}
ALLOWED_CATEGORIES = {"ID Card", "Electronics", "Books", "Keys", "Others"}
ALLOWED_STATUSES = {"lost", "found"}
ALLOWED_APPROVAL_STATUSES = {"Pending", "Approved", "Rejected"}
ALLOWED_REPORT_STATUSES = {"Open", "Resolved", "Returned"}
EMAIL_REGEX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

# Ensure the uploads folder exists
os.makedirs(UPLOAD_FOLDER, exist_ok=True)


# ==================================================
# 2. DATABASE HELPERS (SQLite)
# ==================================================
@contextmanager
def get_db():
    """Open a SQLite connection with dictionary-like rows and always close it."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
    finally:
        conn.close()


def init_db():
    """
    Create tables if missing and safely add new columns to existing tables
    without deleting any existing records.
    """
    with get_db() as conn:
        # 1. Students table (stores ONLY hashed passwords)
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS students (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                full_name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE COLLATE NOCASE,
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )

        # 2. Administrators table (separate from students; hashed passwords only)
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS admins (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                full_name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE COLLATE NOCASE,
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )

        # 3. Items table (kept backward compatible with existing records)
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                status TEXT NOT NULL CHECK (status IN ('lost', 'found')),
                name TEXT NOT NULL,
                category TEXT NOT NULL,
                description TEXT NOT NULL,
                location TEXT NOT NULL,
                date_reported TEXT NOT NULL,
                image_filename TEXT,
                student_id INTEGER REFERENCES students(id),
                report_status TEXT NOT NULL DEFAULT 'Open',
                returned_at TEXT,
                approval_status TEXT NOT NULL DEFAULT 'Pending' CHECK (approval_status IN ('Pending', 'Approved', 'Rejected')),
                reviewed_at TEXT,
                reviewed_by INTEGER REFERENCES admins(id) ON DELETE SET NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )

        # 4. Safe migration for older campusfind.db files (preserves all rows!)
        existing_columns = {
            row["name"] for row in conn.execute("PRAGMA table_info(items)").fetchall()
        }
        if "student_id" not in existing_columns:
            conn.execute(
                "ALTER TABLE items ADD COLUMN student_id INTEGER REFERENCES students(id)"
            )
        if "report_status" not in existing_columns:
            conn.execute(
                "ALTER TABLE items ADD COLUMN report_status TEXT NOT NULL DEFAULT 'Open'"
            )
        if "returned_at" not in existing_columns:
            conn.execute("ALTER TABLE items ADD COLUMN returned_at TEXT")
        if "approval_status" not in existing_columns:
            conn.execute(
                "ALTER TABLE items ADD COLUMN approval_status TEXT NOT NULL DEFAULT 'Pending' "
                "CHECK (approval_status IN ('Pending', 'Approved', 'Rejected'))"
            )
            # Keep pre-existing reports visible on the live student site after migration.
            conn.execute("UPDATE items SET approval_status = 'Approved'")
        if "reviewed_at" not in existing_columns:
            conn.execute("ALTER TABLE items ADD COLUMN reviewed_at TEXT")
        if "reviewed_by" not in existing_columns:
            conn.execute(
                "ALTER TABLE items ADD COLUMN reviewed_by INTEGER REFERENCES admins(id) ON DELETE SET NULL"
            )

        # 5. Claims table for found-item ownership verification and approval
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS claims (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                item_id INTEGER NOT NULL REFERENCES items(id),
                claimant_id INTEGER NOT NULL REFERENCES students(id),
                verification_details TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'Pending' CHECK (status IN ('Pending', 'Approved', 'Rejected')),
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE (item_id, claimant_id)
            )
            """
        )

        conn.commit()


def format_display_date(iso_date):
    """Convert 'YYYY-MM-DD' into a friendlier format like 'Dec 20, 2026'."""
    if not iso_date:
        return ""
    date_part = iso_date[:10]
    try:
        dt = datetime.strptime(date_part, "%Y-%m-%d")
        return dt.strftime("%b %d, %Y")
    except (TypeError, ValueError):
        return iso_date


def serialize_item(row, current_student_id=None, approved_item_ids=None):
    """
    Convert a SQLite item row into a public-safe dictionary.
    Private student fields (email, student_id, password_hash) are NOT exposed.
    """
    image_filename = row["image_filename"] or ""
    image_url = (
        url_for("static", filename=f"uploads/{image_filename}")
        if image_filename
        else ""
    )
    report_status = row["report_status"] or "Open"
    approval_status = (
        row["approval_status"]
        if "approval_status" in row.keys() and row["approval_status"]
        else "Approved"
    )
    is_owner = (
        current_student_id is not None
        and "student_id" in row.keys()
        and row["student_id"] == current_student_id
    )
    has_approved_claim = (
        approved_item_ids is not None and row["id"] in approved_item_ids
    )
    return {
        "id": row["id"],
        "status": row["status"],
        "name": row["name"],
        "category": row["category"],
        "description": row["description"],
        "location": row["location"],
        "date_raw": row["date_reported"],
        "date": format_display_date(row["date_reported"]),
        "image_filename": image_filename,
        "image_url": image_url,
        "report_status": report_status,
        "approval_status": approval_status,
        "is_owner": is_owner,
        "has_approved_claim": has_approved_claim,
        "can_claim": (
            row["status"] == "found"
            and approval_status == "Approved"
            and report_status != "Returned"
            and not is_owner
        ),
        "claim_url": (
            url_for("claim_item", item_id=row["id"])
            if row["status"] == "found"
            else ""
        ),
    }


def query_items(status=None, search="", category="all", location="all", limit=None):
    """
    Fetch approved public items from SQLite using parameterized queries (?).
    Parameterized queries safely prevent SQL injection attacks.
    """
    sql = (
        "SELECT id, status, name, category, description, location, "
        "date_reported, image_filename, student_id, report_status, approval_status FROM items"
    )
    conditions = ["approval_status = 'Approved'"]
    params = []

    if status in ALLOWED_STATUSES:
        conditions.append("status = ?")
        params.append(status)

    if search:
        conditions.append("LOWER(name) LIKE ?")
        params.append(f"%{search.lower()}%")

    if category and category != "all":
        conditions.append("category = ?")
        params.append(category)

    if location and location != "all":
        conditions.append("location = ?")
        params.append(location)

    if conditions:
        sql += " WHERE " + " AND ".join(conditions)

    sql += " ORDER BY date_reported DESC, id DESC"

    if isinstance(limit, int) and limit > 0:
        sql += " LIMIT ?"
        params.append(limit)

    current_student = get_current_student()
    current_student_id = current_student["id"] if current_student else None

    with get_db() as conn:
        rows = conn.execute(sql, params).fetchall()

    return [serialize_item(row, current_student_id=current_student_id) for row in rows]


def get_student_items(student_id, status=None):
    """Fetch only items owned by the given logged-in student_id."""
    sql = (
        "SELECT id, status, name, category, description, location, "
        "date_reported, image_filename, student_id, report_status, approval_status FROM items "
        "WHERE student_id = ?"
    )
    params = [student_id]

    if status in ALLOWED_STATUSES:
        sql += " AND status = ?"
        params.append(status)

    sql += " ORDER BY date_reported DESC, id DESC"

    with get_db() as conn:
        rows = conn.execute(sql, params).fetchall()
        approved_rows = conn.execute(
            """
            SELECT DISTINCT c.item_id
            FROM claims c
            JOIN items i ON i.id = c.item_id
            WHERE i.student_id = ? AND c.status = 'Approved'
            """,
            (student_id,),
        ).fetchall()

    approved_item_ids = {r["item_id"] for r in approved_rows}
    return [
        serialize_item(
            row,
            current_student_id=student_id,
            approved_item_ids=approved_item_ids,
        )
        for row in rows
    ]


def get_incoming_claims(reporter_id):
    """Fetch claims submitted by other students on the logged-in student's found items."""
    with get_db() as conn:
        rows = conn.execute(
            """
            SELECT
                c.id,
                c.item_id,
                c.verification_details,
                c.status,
                c.created_at,
                i.name AS item_name,
                i.category AS item_category,
                i.location AS item_location,
                i.report_status AS item_report_status,
                s.full_name AS claimant_name,
                s.email AS claimant_email
            FROM claims c
            JOIN items i ON i.id = c.item_id
            JOIN students s ON s.id = c.claimant_id
            WHERE i.student_id = ? AND i.status = 'found'
            ORDER BY
                CASE c.status
                    WHEN 'Pending' THEN 0
                    WHEN 'Approved' THEN 1
                    ELSE 2
                END,
                c.id DESC
            """,
            (reporter_id,),
        ).fetchall()

    return [
        {
            "id": row["id"],
            "item_id": row["item_id"],
            "item_name": row["item_name"],
            "item_category": row["item_category"],
            "item_location": row["item_location"],
            "item_report_status": row["item_report_status"] or "Open",
            "claimant_name": row["claimant_name"],
            "claimant_email": row["claimant_email"],
            "verification_details": row["verification_details"],
            "status": row["status"],
            "created_at": format_display_date(row["created_at"]),
        }
        for row in rows
    ]


def get_my_submitted_claims(claimant_id):
    """Fetch claims submitted by the logged-in student on other students' found items."""
    with get_db() as conn:
        rows = conn.execute(
            """
            SELECT
                c.id,
                c.item_id,
                c.verification_details,
                c.status,
                c.created_at,
                i.name AS item_name,
                i.category AS item_category,
                i.location AS item_location,
                i.date_reported AS item_date,
                i.report_status AS item_report_status,
                r.full_name AS reporter_name,
                r.email AS reporter_email
            FROM claims c
            JOIN items i ON i.id = c.item_id
            LEFT JOIN students r ON r.id = i.student_id
            WHERE c.claimant_id = ?
            ORDER BY c.id DESC
            """,
            (claimant_id,),
        ).fetchall()

    return [
        {
            "id": row["id"],
            "item_id": row["item_id"],
            "item_name": row["item_name"],
            "item_category": row["item_category"],
            "item_location": row["item_location"],
            "item_date": format_display_date(row["item_date"]),
            "item_report_status": row["item_report_status"] or "Open",
            "verification_details": row["verification_details"],
            "status": row["status"],
            "created_at": format_display_date(row["created_at"]),
            # Only reveal the reporter's contact email once the claim is Approved
            "reporter_name": row["reporter_name"] or "Campus Reporter",
            "reporter_email": (
                row["reporter_email"]
                if row["status"] == "Approved" and row["reporter_email"]
                else ""
            ),
        }
        for row in rows
    ]


def get_counts():
    """Return total, lost, and found counts for publicly approved items."""
    with get_db() as conn:
        row = conn.execute(
            """
            SELECT
                COUNT(*) AS total,
                SUM(CASE WHEN status = 'lost' THEN 1 ELSE 0 END) AS lost,
                SUM(CASE WHEN status = 'found' THEN 1 ELSE 0 END) AS found
            FROM items
            WHERE approval_status = 'Approved'
            """
        ).fetchone()

    return {
        "total": row["total"] or 0,
        "lost": row["lost"] or 0,
        "found": row["found"] or 0,
    }


def get_admin_counts():
    """Return overall report metrics across all items for the admin dashboard."""
    with get_db() as conn:
        row = conn.execute(
            """
            SELECT
                COUNT(*) AS total,
                SUM(CASE WHEN status = 'lost' THEN 1 ELSE 0 END) AS lost,
                SUM(CASE WHEN status = 'found' THEN 1 ELSE 0 END) AS found,
                SUM(CASE WHEN report_status = 'Returned' THEN 1 ELSE 0 END) AS returned,
                SUM(CASE WHEN approval_status = 'Pending' THEN 1 ELSE 0 END) AS pending
            FROM items
            """
        ).fetchone()

    return {
        "total": row["total"] or 0,
        "lost": row["lost"] or 0,
        "found": row["found"] or 0,
        "returned": row["returned"] or 0,
        "pending": row["pending"] or 0,
    }


def query_admin_items(
    search="",
    item_type="all",
    category="all",
    approval_status="all",
    report_status="all",
):
    """
    Fetch items for the admin dashboard with search, filters, reporter info,
    reviewer info, and claim counts using parameterized queries.
    """
    sql = """
        SELECT
            i.id,
            i.status,
            i.name,
            i.category,
            i.description,
            i.location,
            i.date_reported,
            i.image_filename,
            i.report_status,
            i.approval_status,
            i.returned_at,
            i.reviewed_at,
            i.created_at,
            s.full_name AS reporter_name,
            s.email AS reporter_email,
            a.full_name AS reviewer_name,
            (SELECT COUNT(*) FROM claims c WHERE c.item_id = i.id) AS claim_count,
            (
                SELECT COUNT(*) FROM claims c
                WHERE c.item_id = i.id AND c.status = 'Pending'
            ) AS pending_claim_count
        FROM items i
        LEFT JOIN students s ON s.id = i.student_id
        LEFT JOIN admins a ON a.id = i.reviewed_by
    """
    conditions = []
    params = []

    if search:
        like_term = f"%{search.lower()}%"
        conditions.append(
            "("
            "LOWER(i.name) LIKE ? OR "
            "LOWER(i.description) LIKE ? OR "
            "LOWER(i.location) LIKE ? OR "
            "LOWER(COALESCE(s.full_name, '')) LIKE ? OR "
            "LOWER(COALESCE(s.email, '')) LIKE ?"
            ")"
        )
        params.extend([like_term] * 5)

    if item_type in ALLOWED_STATUSES:
        conditions.append("i.status = ?")
        params.append(item_type)

    if category in ALLOWED_CATEGORIES:
        conditions.append("i.category = ?")
        params.append(category)

    if approval_status in ALLOWED_APPROVAL_STATUSES:
        conditions.append("i.approval_status = ?")
        params.append(approval_status)

    if report_status in ALLOWED_REPORT_STATUSES:
        conditions.append("i.report_status = ?")
        params.append(report_status)

    if conditions:
        sql += " WHERE " + " AND ".join(conditions)

    sql += """
        ORDER BY
            CASE i.approval_status
                WHEN 'Pending' THEN 0
                WHEN 'Approved' THEN 1
                ELSE 2
            END,
            i.date_reported DESC,
            i.id DESC
    """

    with get_db() as conn:
        rows = conn.execute(sql, params).fetchall()

    results = []
    for row in rows:
        image_filename = row["image_filename"] or ""
        image_url = (
            url_for("static", filename=f"uploads/{image_filename}")
            if image_filename
            else ""
        )
        results.append(
            {
                "id": row["id"],
                "status": row["status"],
                "name": row["name"],
                "category": row["category"],
                "description": row["description"],
                "location": row["location"],
                "date": format_display_date(row["date_reported"]),
                "date_raw": row["date_reported"],
                "image_url": image_url,
                "report_status": row["report_status"] or "Open",
                "approval_status": row["approval_status"] or "Pending",
                "returned_at": format_display_date(row["returned_at"]),
                "reviewed_at": format_display_date(row["reviewed_at"]),
                "created_at": format_display_date(row["created_at"]),
                "reporter_name": row["reporter_name"] or "Pre-login Report",
                "reporter_email": row["reporter_email"] or "Not linked",
                "reviewer_name": row["reviewer_name"] or "",
                "claim_count": row["claim_count"] or 0,
                "pending_claim_count": row["pending_claim_count"] or 0,
            }
        )
    return results


def get_locations(status):
    """Return sorted unique campus locations for approved items of a given status."""
    with get_db() as conn:
        rows = conn.execute(
            """
            SELECT DISTINCT location FROM items
            WHERE status = ? AND approval_status = 'Approved'
            ORDER BY location COLLATE NOCASE ASC
            """,
            (status,),
        ).fetchall()
    return [row["location"] for row in rows]


# ==================================================
# 3. AUTHENTICATION & SESSION HELPERS
# ==================================================
def get_current_student():
    """Return the logged-in student's safe profile dict (never password_hash)."""
    student_id = session.get("student_id")
    if not student_id:
        return None

    with get_db() as conn:
        row = conn.execute(
            "SELECT id, full_name, email FROM students WHERE id = ?",
            (student_id,),
        ).fetchone()

    if not row:
        session.clear()
        return None

    return {
        "id": row["id"],
        "full_name": row["full_name"],
        "email": row["email"],
    }


def get_current_admin():
    """Return the logged-in administrator's safe profile dict (never password_hash)."""
    admin_id = session.get("admin_id")
    if not admin_id:
        return None

    with get_db() as conn:
        row = conn.execute(
            "SELECT id, full_name, email FROM admins WHERE id = ?",
            (admin_id,),
        ).fetchone()

    if not row:
        session.pop("admin_id", None)
        return None

    return {
        "id": row["id"],
        "full_name": row["full_name"],
        "email": row["email"],
    }


def get_csrf_token():
    """Return a per-session CSRF token, creating one lazily when needed."""
    token = session.get("csrf_token")
    if not token:
        token = secrets.token_hex(32)
        session["csrf_token"] = token
    return token


def is_valid_csrf_token():
    """Validate the submitted CSRF token using a constant-time comparison."""
    expected = session.get("csrf_token", "")
    submitted = (
        request.form.get("csrf_token", "")
        or request.headers.get("X-CSRF-Token", "")
    )
    if not expected or not submitted:
        return False
    return secrets.compare_digest(expected, submitted)


def require_valid_csrf():
    """Reject state-changing requests that lack a valid session CSRF token."""
    if not is_valid_csrf_token():
        abort(403, description="Invalid or missing security token. Please refresh and try again.")


@app.context_processor
def inject_current_student():
    """Make current_student available to every HTML template (e.g., navbar)."""
    return {"current_student": get_current_student()}


@app.context_processor
def inject_admin_and_csrf():
    """Expose current_admin and lazy csrf_token helper to templates."""
    return {
        "current_admin": get_current_admin(),
        "csrf_token": get_csrf_token,
    }


def login_required(view_func):
    """Decorator that redirects logged-out visitors to the Login page."""

    @wraps(view_func)
    def wrapper(*args, **kwargs):
        if not get_current_student():
            flash("Please log in to continue.", "info")
            return redirect(url_for("login", next=request.path))
        return view_func(*args, **kwargs)

    return wrapper


def admin_required(view_func):
    """
    Decorator protecting all administrator routes.
    - Authenticated students are strictly denied with HTTP 403.
    - Logged-out POST requests receive HTTP 401.
    - Logged-out GET requests are redirected to the separate admin login page.
    """

    @wraps(view_func)
    def wrapper(*args, **kwargs):
        if get_current_admin():
            return view_func(*args, **kwargs)

        if get_current_student():
            return (
                render_template(
                    "admin-error.html",
                    status_code=403,
                    error_title="Administrator Access Required",
                    error_message=(
                        "Student accounts cannot access the CampusFind admin area. "
                        "Please sign in with an authorized administrator account."
                    ),
                ),
                403,
            )

        if request.method == "POST":
            return (
                render_template(
                    "admin-error.html",
                    status_code=401,
                    error_title="Administrator Sign-In Required",
                    error_message="Please sign in as an administrator before performing this action.",
                ),
                401,
            )

        flash("Please sign in with an administrator account to continue.", "info")
        return redirect(url_for("admin_login", next=request.path))

    return wrapper


def get_safe_next_url(next_url):
    """Allow only internal relative redirects to prevent open-redirect attacks."""
    if not next_url:
        return url_for("dashboard")
    parsed = urlparse(next_url)
    if (
        parsed.scheme
        or parsed.netloc
        or not next_url.startswith("/")
        or next_url.startswith("//")
    ):
        return url_for("dashboard")
    return next_url


def get_safe_admin_next_url(next_url):
    """Allow only internal relative redirects within the /admin area."""
    if not next_url:
        return url_for("admin_dashboard")
    parsed = urlparse(next_url)
    if (
        parsed.scheme
        or parsed.netloc
        or not next_url.startswith("/admin")
        or next_url.startswith("//")
        or parsed.path in {"/admin/login", "/admin/logout"}
    ):
        return url_for("admin_dashboard")
    return next_url


def parse_admin_filters(source):
    """Extract and validate admin dashboard filter parameters."""
    search = source.get("q", "").strip()[:100]
    item_type = source.get("type", "all").strip().lower()
    category = source.get("category", "all").strip()
    approval_status = source.get("approval_status", "all").strip()
    report_status = source.get("report_status", "all").strip()

    return {
        "q": search,
        "type": item_type if item_type in ALLOWED_STATUSES else "all",
        "category": category if category in ALLOWED_CATEGORIES else "all",
        "approval_status": (
            approval_status if approval_status in ALLOWED_APPROVAL_STATUSES else "all"
        ),
        "report_status": (
            report_status if report_status in ALLOWED_REPORT_STATUSES else "all"
        ),
    }


def redirect_to_admin_dashboard(source):
    """Redirect back to /admin/dashboard while keeping only validated filter params."""
    filters = parse_admin_filters(source)
    params = {}
    if filters["q"]:
        params["q"] = filters["q"]
    for key in ("type", "category", "approval_status", "report_status"):
        if filters[key] != "all":
            params[key] = filters[key]
    return redirect(url_for("admin_dashboard", **params))


# ==================================================
# 4. IMAGE UPLOAD SECURITY HELPERS
# ==================================================
def get_allowed_extension(filename):
    """Return the lowercased file extension if allowed, otherwise None."""
    if "." not in filename:
        return None
    ext = filename.rsplit(".", 1)[1].lower()
    return ext if ext in ALLOWED_EXTENSIONS else None


def is_valid_image_bytes(file_storage, ext):
    """
    Check the first bytes (magic signature) of an uploaded file so that
    renamed non-image files (e.g., .html or .exe renamed to .png) are rejected.
    """
    header = file_storage.stream.read(16)
    file_storage.stream.seek(0)

    if ext == "png":
        return header.startswith(b"\x89PNG\r\n\x1a\n")
    if ext in {"jpg", "jpeg"}:
        return header.startswith(b"\xff\xd8\xff")
    if ext == "webp":
        return header.startswith(b"RIFF") and header[8:12] == b"WEBP"
    return False


def save_uploaded_image(file_storage):
    """
    Validate and save an optional image upload with a random safe filename.
    Returns (saved_filename, original_name, error_message).
    """
    if not file_storage or file_storage.filename == "":
        return None, "", None

    original_name = secure_filename(file_storage.filename)
    ext = get_allowed_extension(original_name)
    if not ext:
        return None, "", "Please upload a valid PNG, JPG, or WEBP image."

    if not is_valid_image_bytes(file_storage, ext):
        return None, "", "The uploaded file is not a valid PNG, JPG, or WEBP image."

    unique_filename = f"{uuid.uuid4().hex}.{ext}"
    save_path = os.path.join(app.config["UPLOAD_FOLDER"], unique_filename)
    file_storage.save(save_path)
    return unique_filename, original_name, None


def remove_uploaded_file(filename):
    """Delete an uploaded file safely inside UPLOAD_FOLDER only."""
    if not filename:
        return
    upload_root = os.path.realpath(app.config["UPLOAD_FOLDER"])
    safe_name = os.path.basename(filename)
    file_path = os.path.realpath(os.path.join(upload_root, safe_name))
    try:
        inside_upload_dir = os.path.commonpath([upload_root, file_path]) == upload_root
    except ValueError:
        return
    if inside_upload_dir and os.path.isfile(file_path):
        os.remove(file_path)


# ==================================================
# 5. FORM VALIDATION HELPERS
# ==================================================
def validate_registration_form(form_data):
    """Validate full name, college email, password, and confirm password."""
    values = {
        "fullName": form_data.get("fullName", "").strip(),
        "email": form_data.get("email", "").strip().lower(),
    }
    password = form_data.get("password", "")
    confirm_password = form_data.get("confirmPassword", "")
    errors = {}

    if len(values["fullName"]) < 2:
        errors["fullName"] = "Please enter your full name."
    elif len(values["fullName"]) > 80:
        errors["fullName"] = "Full name must be 80 characters or fewer."

    if not values["email"]:
        errors["email"] = "Please enter your college email."
    elif not EMAIL_REGEX.match(values["email"]) or len(values["email"]) > 120:
        errors["email"] = "Please enter a valid email address."

    if len(password) < 8:
        errors["password"] = "Password must be at least 8 characters long."

    if not confirm_password:
        errors["confirmPassword"] = "Please confirm your password."
    elif password != confirm_password:
        errors["confirmPassword"] = "Passwords do not match."

    return values, password, errors


def validate_login_form(form_data, email_error="Please enter a valid college email."):
    """Validate email and password presence on login."""
    values = {"email": form_data.get("email", "").strip().lower()}
    password = form_data.get("password", "")
    errors = {}

    if not values["email"] or not EMAIL_REGEX.match(values["email"]):
        errors["email"] = email_error
    if not password:
        errors["password"] = "Please enter your password."

    return values, password, errors


def validate_report_form(form_data):
    """Validate required fields submitted by the Lost/Found forms."""
    values = {
        "itemName": form_data.get("itemName", "").strip(),
        "category": form_data.get("category", "").strip(),
        "itemDate": form_data.get("itemDate", "").strip(),
        "location": form_data.get("location", "").strip(),
        "description": form_data.get("description", "").strip(),
    }
    errors = {}

    if not values["itemName"]:
        errors["itemName"] = "Please enter the item name."
    elif len(values["itemName"]) > 80:
        errors["itemName"] = "Item name must be 80 characters or fewer."

    if values["category"] not in ALLOWED_CATEGORIES:
        errors["category"] = "Please select a valid category."

    if not values["itemDate"]:
        errors["itemDate"] = "Please choose a date."
    else:
        try:
            parsed_date = datetime.strptime(values["itemDate"], "%Y-%m-%d").date()
            if parsed_date > date.today():
                errors["itemDate"] = "Date cannot be in the future."
        except ValueError:
            errors["itemDate"] = "Please enter a valid date."

    if not values["location"]:
        errors["location"] = "Please enter the campus location."
    elif len(values["location"]) > 100:
        errors["location"] = "Location must be 100 characters or fewer."

    if len(values["description"]) < 10:
        errors["description"] = "Please add a short description (at least 10 characters)."
    elif len(values["description"]) > 500:
        errors["description"] = "Description must be 500 characters or fewer."

    return values, errors


def handle_report_submission(status, template_name, redirect_endpoint):
    """Shared handler for both Report Lost Item and Report Found Item pages."""
    student = get_current_student()

    if request.method == "POST":
        values, errors = validate_report_form(request.form)
        image_file = request.files.get("itemImage")

        saved_filename = None
        original_image_name = ""

        if not errors and image_file and image_file.filename:
            saved_filename, original_image_name, image_error = save_uploaded_image(image_file)
            if image_error:
                errors["itemImage"] = image_error

        if errors:
            return (
                render_template(
                    template_name,
                    errors=errors,
                    form_data=values,
                    submitted_item=None,
                ),
                400,
            )

        try:
            with get_db() as conn:
                conn.execute(
                    """
                    INSERT INTO items (
                        status, name, category, description, location,
                        date_reported, image_filename, student_id, report_status,
                        approval_status
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        status,
                        values["itemName"],
                        values["category"],
                        values["description"],
                        values["location"],
                        values["itemDate"],
                        saved_filename,
                        student["id"],
                        "Open",
                        "Pending",
                    ),
                )
                conn.commit()
        except sqlite3.Error:
            remove_uploaded_file(saved_filename)
            errors["form"] = "Something went wrong while saving your report. Please try again."
            return (
                render_template(
                    template_name,
                    errors=errors,
                    form_data=values,
                    submitted_item=None,
                ),
                500,
            )

        session["last_report"] = {
            "status": status,
            "name": values["itemName"],
            "category": values["category"],
            "location": values["location"],
            "date": format_display_date(values["itemDate"]),
            "image_name": original_image_name,
        }
        return redirect(url_for(redirect_endpoint))

    submitted_item = session.pop("last_report", None)
    if submitted_item and submitted_item.get("status") != status:
        submitted_item = None

    return render_template(
        template_name,
        errors={},
        form_data={},
        submitted_item=submitted_item,
    )


# ==================================================
# 6. AUTHENTICATION & DASHBOARD ROUTES
# ==================================================
@app.route("/register", methods=["GET", "POST"])
def register():
    """Register a new student account with a securely hashed password."""
    if get_current_student():
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        values, password, errors = validate_registration_form(request.form)

        if not errors:
            password_hash = generate_password_hash(password)
            try:
                with get_db() as conn:
                    cursor = conn.execute(
                        """
                        INSERT INTO students (full_name, email, password_hash)
                        VALUES (?, ?, ?)
                        """,
                        (values["fullName"], values["email"], password_hash),
                    )
                    new_student_id = cursor.lastrowid
                    conn.commit()

                session.clear()
                session["student_id"] = new_student_id
                flash("Account created successfully! Welcome to CampusFind.", "success")
                return redirect(url_for("dashboard"))
            except sqlite3.IntegrityError:
                errors["email"] = "An account with this college email already exists."

        return (
            render_template("register.html", errors=errors, form_data=values),
            400,
        )

    return render_template("register.html", errors={}, form_data={})


@app.route("/login", methods=["GET", "POST"])
def login():
    """Log in an existing student using email and hashed password verification."""
    if get_current_student():
        return redirect(url_for("dashboard"))

    next_url = request.args.get("next", "") or request.form.get("next", "")

    if request.method == "POST":
        values, password, errors = validate_login_form(request.form)

        if not errors:
            with get_db() as conn:
                student = conn.execute(
                    "SELECT id, full_name, email, password_hash FROM students WHERE email = ?",
                    (values["email"],),
                ).fetchone()

            if student and check_password_hash(student["password_hash"], password):
                session.clear()
                session["student_id"] = student["id"]
                flash(f"Welcome back, {student['full_name']}!", "success")
                return redirect(get_safe_next_url(next_url))

            errors["form"] = "Invalid college email or password."

        return (
            render_template("login.html", errors=errors, form_data=values, next_url=next_url),
            401 if "form" in errors else 400,
        )

    return render_template("login.html", errors={}, form_data={}, next_url=next_url)


@app.route("/logout", methods=["POST"])
def logout():
    """Clear the student's session and redirect to the homepage."""
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("index"))


@app.route("/dashboard")
@login_required
def dashboard():
    """Private student dashboard showing own reports, incoming claims, and submitted claims."""
    student = get_current_student()
    lost_reports = get_student_items(student["id"], status="lost")
    found_reports = get_student_items(student["id"], status="found")
    incoming_claims = get_incoming_claims(student["id"])
    my_claims = get_my_submitted_claims(student["id"])

    all_reports = lost_reports + found_reports
    pending_incoming_count = sum(1 for c in incoming_claims if c["status"] == "Pending")

    dashboard_stats = {
        "total": len(all_reports),
        "lost": len(lost_reports),
        "found": len(found_reports),
        "pending_claims": pending_incoming_count,
        "resolved": sum(
            1 for item in all_reports if item["report_status"] in {"Resolved", "Returned"}
        ),
    }

    return render_template(
        "dashboard.html",
        student=student,
        lost_reports=lost_reports,
        found_reports=found_reports,
        incoming_claims=incoming_claims,
        my_claims=my_claims,
        pending_incoming_count=pending_incoming_count,
        stats=dashboard_stats,
    )


# ==================================================
# 7. ITEM CLAIMING & RETURN CONFIRMATION ROUTES
# ==================================================
@app.route("/found-items/<int:item_id>/claim", methods=["GET", "POST"])
@login_required
def claim_item(item_id):
    """Allow a logged-in student to submit an ownership claim for someone else's found item."""
    student = get_current_student()

    with get_db() as conn:
        item_row = conn.execute(
            """
            SELECT id, status, name, category, description, location,
                   date_reported, image_filename, student_id, report_status, approval_status
            FROM items
            WHERE id = ? AND status = 'found' AND approval_status = 'Approved'
            """,
            (item_id,),
        ).fetchone()

        if not item_row:
            abort(404)

        existing_claim = conn.execute(
            "SELECT id, status, verification_details, created_at FROM claims WHERE item_id = ? AND claimant_id = ?",
            (item_id, student["id"]),
        ).fetchone()

    item = serialize_item(item_row, current_student_id=student["id"])
    is_own_item = item_row["student_id"] == student["id"]
    is_returned = item["report_status"] == "Returned"

    if request.method == "POST":
        if is_own_item:
            flash("You cannot claim an item that you reported yourself.", "error")
            return render_template(
                "claim-item.html",
                item=item,
                is_own_item=True,
                is_returned=is_returned,
                existing_claim=existing_claim,
                errors={},
                form_data={},
            ), 403

        if is_returned:
            flash("This item has already been returned to its owner.", "info")
            return render_template(
                "claim-item.html",
                item=item,
                is_own_item=False,
                is_returned=True,
                existing_claim=existing_claim,
                errors={},
                form_data={},
            ), 400

        if existing_claim:
            flash("You have already submitted a claim for this item.", "info")
            return redirect(url_for("dashboard"))

        verification_details = request.form.get("verificationDetails", "").strip()
        errors = {}

        if len(verification_details) < 15:
            errors["verificationDetails"] = (
                "Please provide clear ownership details (at least 15 characters)."
            )
        elif len(verification_details) > 600:
            errors["verificationDetails"] = (
                "Verification details must be 600 characters or fewer."
            )

        if errors:
            return (
                render_template(
                    "claim-item.html",
                    item=item,
                    is_own_item=False,
                    is_returned=False,
                    existing_claim=None,
                    errors=errors,
                    form_data={"verificationDetails": verification_details},
                ),
                400,
            )

        try:
            with get_db() as conn:
                conn.execute(
                    """
                    INSERT INTO claims (item_id, claimant_id, verification_details, status)
                    VALUES (?, ?, ?, 'Pending')
                    """,
                    (item_id, student["id"], verification_details),
                )
                conn.commit()
        except sqlite3.IntegrityError:
            flash("You have already submitted a claim for this item.", "info")
            return redirect(url_for("dashboard"))

        flash(
            "Your claim request has been submitted! The reporter will review it on their dashboard.",
            "success",
        )
        return redirect(url_for("dashboard"))

    return render_template(
        "claim-item.html",
        item=item,
        is_own_item=is_own_item,
        is_returned=is_returned,
        existing_claim=existing_claim,
        errors={},
        form_data={},
    )


@app.route("/claims/<int:claim_id>/approve", methods=["POST"])
@login_required
def approve_claim(claim_id):
    """
    Approve a pending claim for a found item.
    Only the student who originally reported the found item can approve claims.
    """
    student = get_current_student()

    with get_db() as conn:
        claim = conn.execute(
            """
            SELECT c.id, c.item_id, c.status, i.student_id, i.status AS item_type, i.report_status
            FROM claims c
            JOIN items i ON i.id = c.item_id
            WHERE c.id = ?
            """,
            (claim_id,),
        ).fetchone()

        if not claim:
            abort(404)

        if claim["student_id"] != student["id"] or claim["item_type"] != "found":
            abort(403)

        if claim["report_status"] == "Returned":
            flash("This item has already been returned.", "info")
            return redirect(url_for("dashboard"))

        if claim["status"] != "Pending":
            flash("Only pending claims can be approved.", "info")
            return redirect(url_for("dashboard"))

        # Approve this claim and automatically reject any other pending claims for the same item
        conn.execute(
            "UPDATE claims SET status = 'Approved', updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (claim_id,),
        )
        conn.execute(
            """
            UPDATE claims
            SET status = 'Rejected', updated_at = CURRENT_TIMESTAMP
            WHERE item_id = ? AND id != ? AND status = 'Pending'
            """,
            (claim["item_id"], claim_id),
        )
        conn.commit()

    flash(
        "Claim approved! After handing over the item, confirm handover on your dashboard to mark it Returned.",
        "success",
    )
    return redirect(url_for("dashboard"))


@app.route("/claims/<int:claim_id>/reject", methods=["POST"])
@login_required
def reject_claim(claim_id):
    """
    Reject a pending claim for a found item.
    Only the student who originally reported the found item can reject claims.
    """
    student = get_current_student()

    with get_db() as conn:
        claim = conn.execute(
            """
            SELECT c.id, c.status, i.student_id, i.status AS item_type, i.report_status
            FROM claims c
            JOIN items i ON i.id = c.item_id
            WHERE c.id = ?
            """,
            (claim_id,),
        ).fetchone()

        if not claim:
            abort(404)

        if claim["student_id"] != student["id"] or claim["item_type"] != "found":
            abort(403)

        if claim["report_status"] == "Returned":
            flash("This item has already been returned.", "info")
            return redirect(url_for("dashboard"))

        if claim["status"] != "Pending":
            flash("Only pending claims can be rejected.", "info")
            return redirect(url_for("dashboard"))

        conn.execute(
            "UPDATE claims SET status = 'Rejected', updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (claim_id,),
        )
        conn.commit()

    flash("Claim rejected.", "info")
    return redirect(url_for("dashboard"))


@app.route("/items/<int:item_id>/confirm-return", methods=["POST"])
@login_required
def confirm_item_return(item_id):
    """
    Mark a found item as 'Returned' ONLY if:
    1. The logged-in student is the original reporter of the item.
    2. An approved claim exists for that item.
    3. Physical handover has been explicitly confirmed via checkbox.
    """
    student = get_current_student()

    with get_db() as conn:
        item = conn.execute(
            "SELECT id, status, student_id, report_status FROM items WHERE id = ?",
            (item_id,),
        ).fetchone()

        if not item:
            abort(404)

        if item["student_id"] != student["id"] or item["status"] != "found":
            abort(403)

        if item["report_status"] == "Returned":
            flash("This item is already marked as Returned.", "info")
            return redirect(url_for("dashboard"))

        approved_claim = conn.execute(
            "SELECT id FROM claims WHERE item_id = ? AND status = 'Approved'",
            (item_id,),
        ).fetchone()

        if not approved_claim:
            flash(
                "You can only mark a found item as Returned after approving a claim.",
                "error",
            )
            return redirect(url_for("dashboard"))

        if request.form.get("confirmHandover") != "yes":
            flash(
                "Please check the confirmation box to verify physical handover before marking the item Returned.",
                "error",
            )
            return redirect(url_for("dashboard"))

        conn.execute(
            """
            UPDATE items
            SET report_status = 'Returned', returned_at = CURRENT_TIMESTAMP
            WHERE id = ? AND student_id = ?
            """,
            (item_id, student["id"]),
        )
        conn.commit()

    flash("Handover confirmed! The item has been marked as Returned.", "success")
    return redirect(url_for("dashboard"))


@app.route("/items/<int:item_id>/toggle-status", methods=["POST"])
@login_required
def toggle_item_status(item_id):
    """
    Allow a student to toggle ONLY their own LOST item between 'Open' and 'Resolved'.
    Found items must go through Claim Approval + Handover Confirmation to be marked Returned.
    """
    student = get_current_student()

    with get_db() as conn:
        item = conn.execute(
            "SELECT id, status, student_id, report_status FROM items WHERE id = ?",
            (item_id,),
        ).fetchone()

        if not item:
            abort(404)

        if item["student_id"] != student["id"]:
            abort(403)

        if item["status"] == "found":
            flash(
                "Found items can only be marked Returned after approving a claim and confirming handover.",
                "error",
            )
            return redirect(url_for("dashboard"))

        new_status = "Resolved" if item["report_status"] != "Resolved" else "Open"
        conn.execute(
            "UPDATE items SET report_status = ? WHERE id = ? AND student_id = ?",
            (new_status, item_id, student["id"]),
        )
        conn.commit()

    flash(f"Report status updated to {new_status}.", "success")
    return redirect(url_for("dashboard"))


# ==================================================
# 8. PUBLIC & PROTECTED ITEM ROUTES
# ==================================================
@app.route("/")
def index():
    """Public homepage displaying the latest saved items and live counts."""
    counts = get_counts()
    recent_items = query_items(limit=6)
    return render_template("index.html", counts=counts, recent_items=recent_items)


@app.route("/lost-items")
def lost_items():
    """Public page displaying saved lost items with optional search/filter params."""
    search = request.args.get("q", "").strip()
    category = request.args.get("category", "all").strip()
    location = request.args.get("location", "all").strip()

    items = query_items(status="lost", search=search, category=category, location=location)
    total_count = get_counts()["lost"]
    locations = get_locations("lost")

    return render_template(
        "lost-items.html",
        items=items,
        total_count=total_count,
        locations=locations,
        filters={"q": search, "category": category, "location": location},
    )


@app.route("/found-items")
def found_items():
    """Public page displaying saved found items with optional search/filter params."""
    search = request.args.get("q", "").strip()
    category = request.args.get("category", "all").strip()
    location = request.args.get("location", "all").strip()

    items = query_items(status="found", search=search, category=category, location=location)
    total_count = get_counts()["found"]
    locations = get_locations("found")

    return render_template(
        "found-items.html",
        items=items,
        total_count=total_count,
        locations=locations,
        filters={"q": search, "category": category, "location": location},
    )


@app.route("/report-lost", methods=["GET", "POST"])
@login_required
def report_lost():
    """Protected route: show and handle the Report Lost Item form."""
    return handle_report_submission("lost", "report-lost.html", "report_lost")


@app.route("/report-found", methods=["GET", "POST"])
@login_required
def report_found():
    """Protected route: show and handle the Report Found Item form."""
    return handle_report_submission("found", "report-found.html", "report_found")


# ==================================================
# 9. PUBLIC JSON API ROUTE (For Live Search & Filtering)
# ==================================================
@app.route("/api/items")
def api_items():
    """Return filtered public items from SQLite as JSON (no private student data)."""
    status = request.args.get("status", "all").strip().lower()
    search = request.args.get("q", "").strip()
    category = request.args.get("category", "all").strip()
    location = request.args.get("location", "all").strip()

    limit_param = request.args.get("limit", "").strip()
    limit = int(limit_param) if limit_param.isdigit() else None

    status_filter = status if status in ALLOWED_STATUSES else None
    items = query_items(
        status=status_filter,
        search=search,
        category=category,
        location=location,
        limit=limit,
    )
    counts = get_counts()
    total_for_status = counts[status_filter] if status_filter else counts["total"]
    locations = get_locations(status_filter) if status_filter else []

    return jsonify(
        {
            "items": items,
            "total": total_for_status,
            "counts": counts,
            "locations": locations,
        }
    )


# ==================================================
# 10. ADMINISTRATOR AUTHENTICATION & MANAGEMENT ROUTES
# ==================================================
@app.after_request
def add_admin_security_headers(response):
    """Prevent caching and framing of administrator pages."""
    if request.path.startswith("/admin"):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, private"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
    return response


@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    """Separate login page for authorized CampusFind administrators."""
    if get_current_admin():
        return redirect(url_for("admin_dashboard"))

    next_url = request.args.get("next", "") or request.form.get("next", "")

    if request.method == "POST":
        require_valid_csrf()
        values, password, errors = validate_login_form(
            request.form,
            email_error="Please enter a valid administrator email.",
        )

        if not errors:
            with get_db() as conn:
                admin = conn.execute(
                    "SELECT id, full_name, email, password_hash FROM admins WHERE email = ?",
                    (values["email"],),
                ).fetchone()

            if admin and check_password_hash(admin["password_hash"], password):
                session.clear()
                session["admin_id"] = admin["id"]
                session["csrf_token"] = secrets.token_hex(32)
                flash(f"Signed in as administrator {admin['full_name']}.", "success")
                return redirect(get_safe_admin_next_url(next_url))

            errors["form"] = "Invalid administrator email or password."

        return (
            render_template(
                "admin-login.html",
                errors=errors,
                form_data=values,
                next_url=next_url,
            ),
            401 if "form" in errors else 400,
        )

    return render_template(
        "admin-login.html",
        errors={},
        form_data={},
        next_url=next_url,
    )


@app.route("/admin/logout", methods=["POST"])
@admin_required
def admin_logout():
    """Log out the active administrator session (CSRF protected)."""
    require_valid_csrf()
    session.clear()
    flash("You have been logged out of the Admin Portal.", "info")
    return redirect(url_for("admin_login"))


@app.route("/admin")
@admin_required
def admin_index():
    """Redirect /admin to the admin dashboard."""
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/dashboard")
@admin_required
def admin_dashboard():
    """Protected administrator dashboard for moderating lost and found reports."""
    admin = get_current_admin()
    filters = parse_admin_filters(request.args)
    stats = get_admin_counts()
    reports = query_admin_items(
        search=filters["q"],
        item_type=filters["type"],
        category=filters["category"],
        approval_status=filters["approval_status"],
        report_status=filters["report_status"],
    )
    has_active_filters = bool(
        filters["q"]
        or filters["type"] != "all"
        or filters["category"] != "all"
        or filters["approval_status"] != "all"
        or filters["report_status"] != "all"
    )

    return render_template(
        "admin-dashboard.html",
        admin=admin,
        stats=stats,
        reports=reports,
        filters=filters,
        has_active_filters=has_active_filters,
        categories=sorted(ALLOWED_CATEGORIES),
    )


@app.route("/admin/reports/<int:item_id>/approve", methods=["POST"])
@admin_required
def admin_approve_report(item_id):
    """Approve a report so it becomes visible on the public Lost/Found pages."""
    require_valid_csrf()
    admin = get_current_admin()

    with get_db() as conn:
        item = conn.execute(
            "SELECT id, name, approval_status FROM items WHERE id = ?",
            (item_id,),
        ).fetchone()
        if not item:
            abort(404)

        if item["approval_status"] == "Approved":
            flash(f"Report \"{item['name']}\" is already approved.", "info")
            return redirect_to_admin_dashboard(request.form)

        conn.execute(
            """
            UPDATE items
            SET approval_status = 'Approved',
                reviewed_at = CURRENT_TIMESTAMP,
                reviewed_by = ?
            WHERE id = ?
            """,
            (admin["id"], item_id),
        )
        conn.commit()

    flash(f"Approved report \"{item['name']}\". It is now visible publicly.", "success")
    return redirect_to_admin_dashboard(request.form)


@app.route("/admin/reports/<int:item_id>/reject", methods=["POST"])
@admin_required
def admin_reject_report(item_id):
    """Reject a report so it stays hidden from public listings."""
    require_valid_csrf()
    admin = get_current_admin()

    with get_db() as conn:
        item = conn.execute(
            "SELECT id, name, approval_status, report_status FROM items WHERE id = ?",
            (item_id,),
        ).fetchone()
        if not item:
            abort(404)

        if item["report_status"] == "Returned":
            flash(
                f"Cannot reject \"{item['name']}\" because it has already been returned.",
                "error",
            )
            return redirect_to_admin_dashboard(request.form)

        if item["approval_status"] == "Rejected":
            flash(f"Report \"{item['name']}\" is already rejected.", "info")
            return redirect_to_admin_dashboard(request.form)

        conn.execute(
            """
            UPDATE items
            SET approval_status = 'Rejected',
                reviewed_at = CURRENT_TIMESTAMP,
                reviewed_by = ?
            WHERE id = ?
            """,
            (admin["id"], item_id),
        )
        conn.commit()

    flash(f"Rejected report \"{item['name']}\". It is hidden from public pages.", "info")
    return redirect_to_admin_dashboard(request.form)


@app.route("/admin/reports/<int:item_id>/return", methods=["POST"])
@admin_required
def admin_mark_returned(item_id):
    """Mark an approved lost or found report as Returned."""
    require_valid_csrf()
    admin = get_current_admin()

    with get_db() as conn:
        item = conn.execute(
            "SELECT id, name, approval_status, report_status FROM items WHERE id = ?",
            (item_id,),
        ).fetchone()
        if not item:
            abort(404)

        if item["report_status"] == "Returned":
            flash(f"Report \"{item['name']}\" is already marked as Returned.", "info")
            return redirect_to_admin_dashboard(request.form)

        if item["approval_status"] == "Rejected":
            flash(
                f"Cannot mark rejected report \"{item['name']}\" as Returned.",
                "error",
            )
            return redirect_to_admin_dashboard(request.form)

        if item["approval_status"] != "Approved":
            flash(
                f"Please approve \"{item['name']}\" before marking it as Returned.",
                "error",
            )
            return redirect_to_admin_dashboard(request.form)

        conn.execute(
            """
            UPDATE items
            SET report_status = 'Returned',
                returned_at = CURRENT_TIMESTAMP,
                reviewed_at = CURRENT_TIMESTAMP,
                reviewed_by = ?
            WHERE id = ?
            """,
            (admin["id"], item_id),
        )
        conn.commit()

    flash(f"Marked \"{item['name']}\" as Returned.", "success")
    return redirect_to_admin_dashboard(request.form)


@app.route("/admin/reports/<int:item_id>/delete", methods=["POST"])
@admin_required
def admin_delete_report(item_id):
    """Delete an inappropriate or duplicate report and any associated claims."""
    require_valid_csrf()

    if request.form.get("confirm_delete") != "yes":
        flash("Please confirm deletion before removing a report.", "error")
        return redirect_to_admin_dashboard(request.form)

    image_filename = None
    still_referenced = False
    item_name = ""

    with get_db() as conn:
        item = conn.execute(
            "SELECT id, name, image_filename FROM items WHERE id = ?",
            (item_id,),
        ).fetchone()
        if not item:
            abort(404)

        item_name = item["name"]
        image_filename = item["image_filename"]

        # Remove linked claims first so foreign key constraints stay satisfied.
        conn.execute("DELETE FROM claims WHERE item_id = ?", (item_id,))
        conn.execute("DELETE FROM items WHERE id = ?", (item_id,))
        conn.commit()

        if image_filename:
            ref_row = conn.execute(
                "SELECT 1 FROM items WHERE image_filename = ? LIMIT 1",
                (image_filename,),
            ).fetchone()
            still_referenced = ref_row is not None

    if image_filename and not still_referenced:
        remove_uploaded_file(image_filename)

    flash(f"Deleted report \"{item_name}\".", "success")
    return redirect_to_admin_dashboard(request.form)


# ==================================================
# 11. FLASK CLI COMMANDS (Secure Admin Provisioning)
# ==================================================
@app.cli.command("create-admin")
def create_admin_command():
    """Interactively create a CampusFind administrator account with a hashed password."""
    full_name = click.prompt("Administrator full name").strip()
    if len(full_name) < 2 or len(full_name) > 80:
        raise click.ClickException("Full name must be between 2 and 80 characters.")

    email = click.prompt("Administrator email").strip().lower()
    if not email or not EMAIL_REGEX.match(email) or len(email) > 120:
        raise click.ClickException("Please enter a valid email address.")

    password = click.prompt(
        "Administrator password (min 8 characters; 12+ recommended)",
        hide_input=True,
        confirmation_prompt=True,
    )
    if len(password) < 8:
        raise click.ClickException("Password must be at least 8 characters long.")

    password_hash = generate_password_hash(password)

    try:
        with get_db() as conn:
            conn.execute(
                """
                INSERT INTO admins (full_name, email, password_hash)
                VALUES (?, ?, ?)
                """,
                (full_name, email, password_hash),
            )
            conn.commit()
    except sqlite3.IntegrityError:
        raise click.ClickException(f"An administrator with email '{email}' already exists.")

    click.echo(f"Administrator account created successfully for {email}.")


# ==================================================
# 12. ERROR HANDLERS
# ==================================================
@app.errorhandler(403)
def handle_forbidden(error):
    """Render a styled 403 page for admin route authorization or CSRF errors."""
    if request.path.startswith("/admin"):
        message = (
            getattr(error, "description", "")
            or "You do not have permission to access this resource."
        )
        return (
            render_template(
                "admin-error.html",
                status_code=403,
                error_title="Access Denied",
                error_message=message,
            ),
            403,
        )
    return error


@app.errorhandler(404)
def handle_not_found(error):
    """Render a styled 404 page for missing admin routes or reports."""
    if request.path.startswith("/admin"):
        return (
            render_template(
                "admin-error.html",
                status_code=404,
                error_title="Report or Page Not Found",
                error_message="The requested admin page or report could not be found.",
            ),
            404,
        )
    return error


@app.errorhandler(RequestEntityTooLarge)
def handle_file_too_large(_error):
    """Show a friendly validation message if an uploaded image exceeds 5 MB."""
    target_template = (
        "report-found.html" if request.path == "/report-found" else "report-lost.html"
    )
    return (
        render_template(
            target_template,
            errors={"itemImage": "Image must be 5 MB or smaller."},
            form_data={},
            submitted_item=None,
        ),
        400,
    )


# Initialize/migrate the database safely as soon as the app loads
init_db()


if __name__ == "__main__":
    app.run(debug=True)
