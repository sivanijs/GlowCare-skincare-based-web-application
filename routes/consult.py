from flask import redirect, render_template, request, session, url_for
import datetime

from database import get_db_connection
from utils import login_required


def get_consult_page_data():
    connection = get_db_connection()
    doctors = connection.execute(
        """
        SELECT doctors.id, doctors.name, doctors.specialty, doctors.experience,
               doctors.bio, doctors.image,
               COUNT(doctor_reviews.id) AS review_count,
               ROUND(AVG(doctor_reviews.rating), 1) AS average_rating
        FROM doctors
        LEFT JOIN doctor_reviews ON doctor_reviews.doctor_id = doctors.id
        GROUP BY doctors.id
        ORDER BY doctors.name
        """
    ).fetchall()
    reviews = connection.execute(
        """
        SELECT doctor_reviews.rating, doctor_reviews.comment, doctor_reviews.created_at,
               doctors.name AS doctor_name,
               COALESCE(users.name, 'GlowCare patient') AS reviewer_name
        FROM doctor_reviews
        JOIN doctors ON doctor_reviews.doctor_id = doctors.id
        LEFT JOIN users ON doctor_reviews.user_id = users.id
        ORDER BY doctor_reviews.id DESC
        LIMIT 8
        """
    ).fetchall()
    connection.close()
    return doctors, reviews


def register_consult_routes(app):
    @app.route("/consult", methods=["GET", "POST"])
    @login_required
    def consult():
        user_id = session.get("user_id")
        doctors, reviews = get_consult_page_data()
        min_date = datetime.date.today().isoformat()

        if request.method == "POST":
            if not user_id:
                return redirect(url_for("login"))

            form_type = request.form.get("form_type", "appointment")
            doctor_id = request.form.get("doctor_id", "").strip()

            if form_type == "review":
                rating = request.form.get("rating", "").strip()
                comment = request.form.get("comment", "").strip()

                try:
                    rating_value = int(rating)
                except ValueError:
                    rating_value = 0

                connection = get_db_connection()
                doctor = connection.execute(
                    "SELECT id FROM doctors WHERE id = ?",
                    (doctor_id,),
                ).fetchone()

                if doctor is None or rating_value not in range(1, 6) or not comment:
                    connection.close()
                    return render_template(
                        "consult.html",
                        doctors=doctors,
                        reviews=reviews,
                        min_date=min_date,
                        message="Please choose a doctor, rating, and review comment.",
                        message_type="error",
                    )

                connection.execute(
                    """
                    INSERT INTO doctor_reviews (user_id, doctor_id, rating, comment, is_flagged, admin_status)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        user_id,
                        doctor["id"],
                        rating_value,
                        comment,
                        1 if rating_value <= 2 else 0,
                        "pending" if rating_value <= 2 else "none",
                    ),
                )
                connection.commit()
                connection.close()
                doctors, reviews = get_consult_page_data()
                if rating_value <= 2:
                    message = "Review added. Admin has been notified about this doctor feedback."
                else:
                    message = "Review added successfully."
                return render_template(
                    "consult.html",
                    doctors=doctors,
                    reviews=reviews,
                    min_date=min_date,
                    message=message,
                    message_type="success",
                )

            problem = request.form.get("problem", "").strip()
            date = request.form.get("date", "").strip()
            time = request.form.get("time", "").strip()

            try:
                selected_date = datetime.datetime.strptime(date, "%Y-%m-%d").date()
                if selected_date < datetime.date.today():
                    return render_template(
                        "consult.html",
                        doctors=doctors,
                        reviews=reviews,
                        min_date=min_date,
                        message="Please select a date from today onwards.",
                        message_type="error",
                    )
            except ValueError:
                return render_template(
                    "consult.html",
                    doctors=doctors,
                    reviews=reviews,
                    min_date=min_date,
                    message="Invalid date format.",
                    message_type="error",
                )

            connection = get_db_connection()
            doctor = connection.execute(
                """
                SELECT id, name
                FROM doctors
                WHERE id = ?
                """,
                (doctor_id,),
            ).fetchone()

            if doctor is None or not problem or not date or not time:
                connection.close()
                return render_template(
                    "consult.html",
                    doctors=doctors,
                    reviews=reviews,
                    min_date=min_date,
                    message="Please choose a doctor and fill in all appointment details.",
                    message_type="error",
                )

            connection.execute(
                """
                INSERT INTO consultations
                (user_id, doctor_id, doctor_name, problem, appointment_date, appointment_time)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (user_id, doctor["id"], doctor["name"], problem, date, time),
            )
            connection.commit()
            connection.close()

            return render_template(
                "consult.html",
                doctors=doctors,
                reviews=reviews,
                min_date=min_date,
                message="Consultation booked successfully!",
                message_type="success",
            )

        return render_template("consult.html", doctors=doctors, reviews=reviews, min_date=min_date)
