from flask import redirect, render_template, request, session, url_for

from config import ADMIN_PASSWORD, ADMIN_USERNAME
from database import get_db_connection
from utils import authenticate_account, find_account_conflict, hash_password


def register_auth_routes(app):
    @app.route("/account")
    def account():
        user_id = session.get("user_id")

        if not user_id:
            return redirect(url_for("login"))

        connection = get_db_connection()
        user = connection.execute(
            "SELECT id, name, email, skin_type FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
        orders = connection.execute(
            """
            SELECT id, total, status, created_at
            FROM orders
            WHERE user_id = ?
            ORDER BY id DESC
            """,
            (user_id,),
        ).fetchall()
        consultations = connection.execute(
            """
            SELECT consultations.id, consultations.doctor_name, consultations.problem,
                   consultations.appointment_date, consultations.appointment_time,
                   consultations.status, consultations.created_at, consultations.doctor_message
            FROM consultations
            WHERE consultations.user_id = ?
            ORDER BY consultations.id DESC
            """,
            (user_id,),
        ).fetchall()
        connection.close()

        rescheduled_consultations = [
            consultation
            for consultation in consultations
            if consultation["status"] == "rescheduled"
        ]

        return render_template(
            "account.html",
            user=user,
            orders=orders,
            consultations=consultations,
            rescheduled_consultations=rescheduled_consultations,
        )

    @app.route("/register", methods=["GET", "POST"])
    def register():
        message = ""
        message_type = ""

        if request.method == "POST":
            name = request.form.get("name", "").strip()
            email = request.form.get("email", "").strip().lower()
            password = request.form.get("password", "").strip()
            skin_type = request.form.get("skin_type", "").strip()

            if not name or not email or not password or not skin_type:
                message = "Please fill in all fields."
                message_type = "error"
            else:
                connection = get_db_connection()
                conflict_message = find_account_conflict(connection, name, email, password)

                if conflict_message:
                    message = conflict_message
                    message_type = "error"
                else:
                    connection.execute(
                        """
                        INSERT INTO users (name, email, password, skin_type)
                        VALUES (?, ?, ?, ?)
                        """,
                        (name, email, hash_password(password), skin_type),
                    )
                    connection.commit()
                    connection.close()
                    return redirect(url_for("login"))

                connection.close()

        return render_template(
            "register.html",
            message=message,
            message_type=message_type,
        )

    @app.route("/login", methods=["GET", "POST"])
    def login():
        message = ""
        message_type = ""
        user = None

        if request.method == "POST":
            email_or_username = request.form.get("email", "").strip().lower()
            password = request.form.get("password", "").strip()

            if not email_or_username or not password:
                message = "Please enter email and password."
                message_type = "error"
            else:
                connection = get_db_connection()
                
                user = authenticate_account(
                    connection,
                    "users",
                    email_or_username,
                    password,
                    ("id", "name", "email", "skin_type"),
                )

                if user:
                    connection.close()
                    session["user_id"] = user["id"]
                    return redirect(url_for("products"))
                
                doctor = authenticate_account(
                    connection,
                    "doctors",
                    email_or_username,
                    password,
                    ("id", "name"),
                )
                
                if doctor:
                    connection.close()
                    session["doctor_id"] = doctor["id"]
                    return redirect(url_for("doctor_dashboard"))
                
                seller = authenticate_account(
                    connection,
                    "sellers",
                    email_or_username,
                    password,
                    ("id", "name", "email", "is_verified"),
                )
                
                if seller:
                    connection.close()
                    session["seller_id"] = seller["id"]
                    return redirect(url_for("seller_dashboard"))
                
                connection.close()
                
                # Check admin (uses username from config)
                if email_or_username.casefold() == ADMIN_USERNAME.casefold() and password == ADMIN_PASSWORD:
                    session["admin_logged_in"] = True
                    return redirect(url_for("admin_dashboard"))
                
                message = "Invalid email/username or password."
                message_type = "error"

        return render_template(
            "login.html",
            message=message,
            message_type=message_type,
            user=user,
        )

    @app.route("/logout")
    def logout():
        session.clear()
        return redirect(url_for("home"))
