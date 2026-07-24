import os
from uuid import uuid4
from functools import wraps

from flask import redirect, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

from config import ADMIN_PASSWORD, ADMIN_USERNAME
from database import get_db_connection

ALLOWED_IMAGE_EXTENSIONS = {"jpg", "jpeg", "png", "webp", "gif"}
IMAGE_SIGNATURES = {
    "jpg": (b"\xff\xd8\xff",),
    "jpeg": (b"\xff\xd8\xff",),
    "png": (b"\x89PNG\r\n\x1a\n",),
    "gif": (b"GIF87a", b"GIF89a"),
    "webp": (b"RIFF",),
}


def admin_required(view):
    @wraps(view)
    def wrapped_view(*args, **kwargs):
        if not session.get("admin_logged_in"):
            return redirect(url_for("admin_login"))
        return view(*args, **kwargs)

    return wrapped_view


def login_required(view):
    @wraps(view)
    def wrapped_view(*args, **kwargs):
        if not session.get("user_id"):
            return redirect(url_for("login"))
        return view(*args, **kwargs)

    return wrapped_view


def save_uploaded_image(file_storage, folder_name):
    if not file_storage or not file_storage.filename:
        return ""

    filename = secure_filename(file_storage.filename)
    if "." not in filename:
        return ""

    extension = filename.rsplit(".", 1)[1].lower()
    if extension not in ALLOWED_IMAGE_EXTENSIONS:
        return ""

    header = file_storage.stream.read(16)
    file_storage.stream.seek(0)
    signatures = IMAGE_SIGNATURES.get(extension, ())
    if not any(header.startswith(signature) for signature in signatures):
        return ""
    if extension == "webp" and header[8:12] != b"WEBP":
        return ""

    upload_folder = os.path.join("static", "uploads", folder_name)
    os.makedirs(upload_folder, exist_ok=True)

    saved_name = f"{uuid4().hex}.{extension}"
    file_storage.save(os.path.join(upload_folder, saved_name))
    return f"/static/uploads/{folder_name}/{saved_name}"


def is_hashed_password(password):
    return bool(password) and password.startswith(("scrypt:", "pbkdf2:"))


def hash_password(password):
    return generate_password_hash(password)


def password_matches(stored_password, password):
    if not stored_password:
        return False
    if is_hashed_password(stored_password):
        return check_password_hash(stored_password, password)
    return stored_password == password


def find_account_conflict(connection, name="", email="", password=""):
    account_tables = ("users", "sellers", "doctors")

    checks = [
        ("name", name, "This username is already in use. Please choose a different name."),
        ("email", email, "This email is already registered."),
    ]

    if name and name.casefold() == ADMIN_USERNAME.casefold():
        return "This username is already in use. Please choose a different name."
    if password and password_matches(ADMIN_PASSWORD, password):
        return "This password is already in use. Please choose a different password."

    for column, value, message in checks:
        if not value:
            continue

        for table in account_tables:
            if column in {"name", "email"}:
                query = f"SELECT id FROM {table} WHERE LOWER({column}) = LOWER(?) LIMIT 1"
            else:
                query = f"SELECT id FROM {table} WHERE {column} = ? LIMIT 1"

            if connection.execute(query, (value,)).fetchone():
                return message

    if password:
        for table in account_tables:
            rows = connection.execute(f"SELECT password FROM {table}").fetchall()
            if any(password_matches(row["password"], password) for row in rows):
                return "This password is already in use. Please choose a different password."

    return ""


def authenticate_account(connection, table, email, password, columns):
    selected_columns = ", ".join(columns)
    rows = connection.execute(
        f"""
        SELECT {selected_columns}, password
        FROM {table}
        WHERE LOWER(email) = LOWER(?)
        """,
        (email,),
    ).fetchall()

    for row in rows:
        if password_matches(row["password"], password):
            if not is_hashed_password(row["password"]):
                connection.execute(
                    f"UPDATE {table} SET password = ? WHERE id = ?",
                    (hash_password(password), row["id"]),
                )
                connection.commit()
            return row

    return None


def get_store_context():
    skin_type = request.args.get("skin_type", "").strip()
    category = request.args.get("category", "").strip()
    search = request.args.get("q", "").strip()
    sort = request.args.get("sort", "featured").strip()

    query = """
        SELECT id, name, price, category, skin_type, description, image, stock
        FROM products
    """
    conditions = []
    params = []

    if skin_type:
        conditions.append("skin_type = ?")
        params.append(skin_type)

    if category:
        conditions.append("category = ?")
        params.append(category)

    if search:
        conditions.append("(name LIKE ? OR description LIKE ? OR category LIKE ?)")
        search_term = f"%{search}%"
        params.extend([search_term, search_term, search_term])

    if conditions:
        query += " WHERE " + " AND ".join(conditions)

    sort_options = {
        "price_low": "price ASC",
        "price_high": "price DESC",
        "newest": "id DESC",
        "featured": "id",
    }
    query += " ORDER BY " + sort_options.get(sort, sort_options["featured"])

    connection = get_db_connection()
    product_list = connection.execute(query, params).fetchall()
    skin_types = connection.execute(
        "SELECT DISTINCT skin_type FROM products ORDER BY skin_type"
    ).fetchall()
    categories = connection.execute(
        "SELECT DISTINCT category FROM products ORDER BY category"
    ).fetchall()
    connection.close()

    return {
        "products": product_list,
        "skin_types": skin_types,
        "categories": categories,
        "selected_skin_type": skin_type,
        "selected_category": category,
        "search": search,
        "sort": sort,
    }


def register_context_processors(app):
    @app.context_processor
    def inject_customer_context():
        user_id = session.get("user_id")
        current_user = None
        current_doctor = None
        cart_count = 0
        doctor_id = session.get("doctor_id")
        if user_id:
            connection = get_db_connection()
            current_user = connection.execute(
                "SELECT id, name, email, skin_type FROM users WHERE id = ?",
                (user_id,),
            ).fetchone()
            cart_count = connection.execute(
                "SELECT COALESCE(SUM(quantity), 0) FROM cart WHERE user_id = ?",
                (user_id,),
            ).fetchone()[0]
            connection.close()

        if doctor_id:
            connection = get_db_connection()
            current_doctor = connection.execute(
                "SELECT id, name, email, specialty FROM doctors WHERE id = ?",
                (doctor_id,),
            ).fetchone()
            connection.close()

        # Determine current page for navbar highlighting
        endpoint = request.endpoint or ""
        current_page = {
            "home": endpoint in ["home", "products"],
            "shop": endpoint == "products",
            "planner": endpoint == "planner",
            "consult": endpoint == "consult",
            "cart": endpoint in ["view_cart", "checkout"],
            "account": endpoint == "account",
            "doctor": endpoint == "doctor_dashboard",
            "seller": endpoint == "seller_dashboard",
            "admin": endpoint == "admin_dashboard",
        }

        return {
            "current_user": current_user,
            "current_doctor": current_doctor,
            "cart_count": cart_count,
            "current_page": current_page,
        }
