from flask import redirect, render_template, request, session, url_for

from config import ADMIN_PASSWORD, ADMIN_USERNAME
from database import get_db_connection
from utils import admin_required, find_account_conflict, hash_password, save_uploaded_image


def register_admin_routes(app):
    @app.route("/admin/sellers")
    @admin_required
    def admin_sellers():
        connection = get_db_connection()
        sellers = connection.execute(
            """
            SELECT id, name, email, is_verified, created_at
            FROM sellers
            ORDER BY is_verified, id DESC
            """
        ).fetchall()
        connection.close()

        return render_template("admin_sellers.html", sellers=sellers)

    @app.route("/admin")
    @admin_required
    def admin_dashboard():
        connection = get_db_connection()
        stats = {
            "products": connection.execute("SELECT COUNT(*) FROM products").fetchone()[0],
            "users": connection.execute("SELECT COUNT(*) FROM users").fetchone()[0],
            "sellers": connection.execute("SELECT COUNT(*) FROM sellers").fetchone()[0],
            "orders": connection.execute("SELECT COUNT(*) FROM orders").fetchone()[0],
            "doctors": connection.execute("SELECT COUNT(*) FROM doctors").fetchone()[0],
            "pending_sellers": connection.execute(
                "SELECT COUNT(*) FROM sellers WHERE is_verified = 0"
            ).fetchone()[0],
            "bad_reviews": connection.execute(
                """
                SELECT COUNT(*)
                FROM doctor_reviews
                WHERE is_flagged = 1 AND admin_status = 'pending'
                """
            ).fetchone()[0],
        }
        admin_products = connection.execute(
            """
            SELECT products.id, products.name, products.price, products.category,
                   products.skin_type, sellers.name AS seller_name
            FROM products
            LEFT JOIN sellers ON products.seller_id = sellers.id
            ORDER BY products.id DESC
            """
        ).fetchall()
        users = connection.execute(
            "SELECT id, name, email, skin_type FROM users ORDER BY id DESC"
        ).fetchall()
        sellers = connection.execute(
            """
            SELECT id, name, email, is_verified
            FROM sellers
            ORDER BY is_verified, id DESC
            """
        ).fetchall()
        orders = connection.execute(
            """
            SELECT orders.id, orders.total, orders.status, orders.created_at,
                   COALESCE(orders.customer_name, users.name) AS customer_name,
                   users.email AS customer_email
            FROM orders
            JOIN users ON orders.user_id = users.id
            ORDER BY orders.id DESC
            """
        ).fetchall()
        doctors = connection.execute(
            """
            SELECT id, name, specialty, experience, created_at
            FROM doctors
            ORDER BY id DESC
            """
        ).fetchall()
        bad_reviews = connection.execute(
            """
            SELECT doctor_reviews.id, doctor_reviews.rating, doctor_reviews.comment,
                   doctor_reviews.created_at, doctor_reviews.admin_status,
                   doctors.name AS doctor_name,
                   COALESCE(users.name, 'GlowCare patient') AS reviewer_name,
                   users.email AS reviewer_email
            FROM doctor_reviews
            JOIN doctors ON doctor_reviews.doctor_id = doctors.id
            LEFT JOIN users ON doctor_reviews.user_id = users.id
            WHERE doctor_reviews.is_flagged = 1
            ORDER BY
                CASE doctor_reviews.admin_status
                    WHEN 'pending' THEN 0
                    ELSE 1
                END,
                doctors.name COLLATE NOCASE ASC,
                doctor_reviews.id DESC
            """
        ).fetchall()
        connection.close()

        return render_template(
            "admin.html",
            stats=stats,
            products=admin_products,
            users=users,
            sellers=sellers,
            orders=orders,
            doctors=doctors,
            bad_reviews=bad_reviews,
        )

    @app.route("/admin/reviews/<int:review_id>/reviewed", methods=["POST"])
    @admin_required
    def mark_bad_review_reviewed(review_id):
        connection = get_db_connection()
        connection.execute(
            """
            UPDATE doctor_reviews
            SET admin_status = 'reviewed'
            WHERE id = ? AND is_flagged = 1
            """,
            (review_id,),
        )
        connection.commit()
        connection.close()
        return redirect(url_for("admin_dashboard"))

    @app.route("/admin/consultations/<int:consultation_id>/reviewed", methods=["POST"])
    @admin_required
    def mark_rejected_consultation_reviewed(consultation_id):
        connection = get_db_connection()
        connection.execute(
            """
            UPDATE consultations
            SET admin_alerted = 0
            WHERE id = ? AND status = 'rejected'
            """,
            (consultation_id,),
        )
        connection.commit()
        connection.close()
        return redirect(url_for("admin_dashboard"))

    @app.route("/admin/doctors", methods=["GET", "POST"])
    @admin_required
    def admin_doctors():
        message = ""
        message_type = ""

        if request.method == "POST":
            name = request.form.get("name", "").strip()
            email = request.form.get("email", "").strip().lower()
            password = request.form.get("password", "").strip()
            specialty = request.form.get("specialty", "").strip()
            experience = request.form.get("experience", "").strip()
            bio = request.form.get("bio", "").strip()
            image = save_uploaded_image(request.files.get("image"), "doctors")

            if not name or not email or not password or not specialty or not bio:
                message = "Please fill in doctor name, email, password, specialty, and profile bio."
                message_type = "error"
            else:
                if not image:
                    image = "/static/images/serum.jpg"

                connection = get_db_connection()
                conflict_message = find_account_conflict(connection, name, email, password)

                if conflict_message:
                    message = conflict_message
                    message_type = "error"
                else:
                    connection.execute(
                        """
                        INSERT INTO doctors (name, email, password, specialty, experience, bio, image, is_approved)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (name, email, hash_password(password), specialty, experience, bio, image, 1),
                    )
                    connection.commit()
                    message = "Doctor profile added successfully."
                    message_type = "success"

                connection.close()

        connection = get_db_connection()
        doctors = connection.execute(
            """
            SELECT id, name, email, specialty, experience, bio, image, is_approved, created_at
            FROM doctors
            ORDER BY id DESC
            """
        ).fetchall()
        connection.close()

        return render_template(
            "admin_doctors.html",
            doctors=doctors,
            message=message,
            message_type=message_type,
        )

    @app.route("/admin/doctors/<int:doctor_id>/delete", methods=["POST"])
    @admin_required
    def delete_doctor(doctor_id):
        connection = get_db_connection()
        connection.execute("DELETE FROM doctors WHERE id = ?", (doctor_id,))
        connection.commit()
        connection.close()
        return redirect(url_for("admin_doctors"))

    @app.route("/admin/products/<int:product_id>/delete", methods=["POST"])
    @admin_required
    def admin_delete_product(product_id):
        connection = get_db_connection()
        connection.execute("DELETE FROM cart WHERE product_id = ?", (product_id,))
        connection.execute("DELETE FROM products WHERE id = ?", (product_id,))
        connection.commit()
        connection.close()
        return redirect(url_for("admin_dashboard"))

    @app.route("/admin/sellers/<int:seller_id>/verify", methods=["POST"])
    @admin_required
    def verify_seller(seller_id):
        connection = get_db_connection()
        connection.execute(
            "UPDATE sellers SET is_verified = 1 WHERE id = ?",
            (seller_id,),
        )
        connection.commit()
        connection.close()
        return redirect(url_for("admin_sellers"))

    @app.route("/admin/sellers/<int:seller_id>/unverify", methods=["POST"])
    @admin_required
    def unverify_seller(seller_id):
        connection = get_db_connection()
        connection.execute(
            "UPDATE sellers SET is_verified = 0 WHERE id = ?",
            (seller_id,),
        )
        connection.commit()
        connection.close()
        return redirect(url_for("admin_sellers"))

    @app.route("/admin/login")
    def admin_login():
        # Redirect old admin login to unified login
        return redirect(url_for("login"))

    @app.route("/admin/logout")
    def admin_logout():
        session.pop("admin_logged_in", None)
        return redirect(url_for("home"))
