import datetime

from flask import redirect, render_template, request, session, url_for

from database import get_db_connection


def register_doctor_routes(app):
    def get_current_doctor():
        doctor_id = session.get("doctor_id")

        if not doctor_id:
            return None

        connection = get_db_connection()
        doctor = connection.execute(
            """
            SELECT id, name, email, specialty
            FROM doctors
            WHERE id = ?
            """,
            (doctor_id,),
        ).fetchone()
        connection.close()
        return doctor

    def get_consultation_for_doctor(consultation_id, doctor_id):
        connection = get_db_connection()
        consultation = connection.execute(
            """
            SELECT consultations.id, consultations.problem, consultations.appointment_date,
                   consultations.appointment_time, consultations.status, consultations.created_at,
                   consultations.doctor_message, consultations.age,
                   users.name AS patient_name, users.email AS patient_email,
                   users.skin_type AS patient_skin_type
            FROM consultations
            LEFT JOIN users ON consultations.user_id = users.id
            WHERE consultations.id = ? AND consultations.doctor_id = ?
            """,
            (consultation_id, doctor_id),
        ).fetchone()
        connection.close()
        return consultation

    @app.route("/doctor", methods=["GET", "POST"])
    def doctor_dashboard():
        doctor_id = session.get("doctor_id")

        if not doctor_id:
            return redirect(url_for("doctor_login"))

        connection = get_db_connection()
        doctor = connection.execute(
            """
            SELECT id, name, email, specialty
            FROM doctors
            WHERE id = ?
            """,
            (doctor_id,),
        ).fetchone()

        if doctor is None:
            session.pop("doctor_id", None)
            connection.close()
            return redirect(url_for("doctor_login"))

        message = ""
        message_type = ""

        if request.method == "POST":
            consultation_id = request.form.get("consultation_id", "").strip()
            action = request.form.get("action", "").strip()
            next_status = {
                "approve": "approved",
                "reject": "rejected",
                "reschedule": "rescheduled",
            }.get(action)

            if consultation_id and next_status:
                if next_status == "rejected":
                    doctor_message = (
                        f"Dr. {doctor['name']} is currently unavailable for this appointment."
                    )
                    connection.execute(
                        """
                        UPDATE consultations
                        SET status = ?, admin_alerted = 1, doctor_message = ?
                        WHERE id = ? AND doctor_id = ?
                        """,
                        (next_status, doctor_message, consultation_id, doctor_id),
                    )
                    message = "Consultation rejected; admin has been notified."
                    message_type = "success"
                elif next_status == "rescheduled":
                    reschedule_date = request.form.get("reschedule_date", "").strip()
                    reschedule_time = request.form.get("reschedule_time", "").strip()

                    try:
                        selected_date = datetime.datetime.strptime(
                            reschedule_date,
                            "%Y-%m-%d",
                        ).date()
                    except ValueError:
                        selected_date = None

                    if not selected_date or not reschedule_time:
                        message = "Please choose a new date and time to reschedule."
                        message_type = "error"
                    elif selected_date < datetime.date.today():
                        message = "Please choose a reschedule date from today onwards."
                        message_type = "error"
                    else:
                        doctor_message = (
                            f"Dr. {doctor['name']} is not available at the original time. "
                            f"Your appointment has been rescheduled to {reschedule_date} at {reschedule_time}."
                        )
                        connection.execute(
                            """
                            UPDATE consultations
                            SET status = ?, appointment_date = ?, appointment_time = ?,
                                admin_alerted = 0, doctor_message = ?
                            WHERE id = ? AND doctor_id = ?
                            """,
                            (
                                next_status,
                                reschedule_date,
                                reschedule_time,
                                doctor_message,
                                consultation_id,
                                doctor_id,
                            ),
                        )
                        message = "Consultation rescheduled with the new date and time."
                        message_type = "success"
                else:
                    connection.execute(
                        """
                        UPDATE consultations
                        SET status = ?, doctor_message = NULL
                        WHERE id = ? AND doctor_id = ?
                        """,
                        (next_status, consultation_id, doctor_id),
                    )
                    connection.commit()
                    connection.close()
                    return redirect(
                        url_for(
                            "doctor_consultation_details",
                            consultation_id=consultation_id,
                        )
                    )

                connection.commit()

        consultations = connection.execute(
            """
            SELECT consultations.id, consultations.problem, consultations.appointment_date,
                   consultations.appointment_time, consultations.status, consultations.created_at,
                   users.name AS patient_name, users.email AS patient_email
            FROM consultations
            LEFT JOIN users ON consultations.user_id = users.id
            WHERE consultations.doctor_id = ?
            ORDER BY
                CASE consultations.status
                    WHEN 'pending' THEN 0
                    WHEN 'rescheduled' THEN 1
                    WHEN 'approved' THEN 2
                    ELSE 2
                END,
                consultations.appointment_date,
                consultations.appointment_time
            """,
            (doctor_id,),
        ).fetchall()
        connection.close()

        pending_count = sum(1 for c in consultations if c["status"] == "pending")
        approved_count = sum(1 for c in consultations if c["status"] == "approved")
        rescheduled_count = sum(1 for c in consultations if c["status"] == "rescheduled")
        total_count = len(consultations)

        return render_template(
            "doctor_dashboard.html",
            doctor=doctor,
            consultations=consultations,
            pending_count=pending_count,
            approved_count=approved_count,
            rescheduled_count=rescheduled_count,
            total_count=total_count,
            message=message,
            message_type=message_type,
            min_date=datetime.date.today().isoformat(),
        )

    @app.route("/doctor/consultations/<int:consultation_id>")
    def doctor_consultation_details(consultation_id):
        doctor = get_current_doctor()

        if doctor is None:
            session.pop("doctor_id", None)
            return redirect(url_for("doctor_login"))

        consultation = get_consultation_for_doctor(consultation_id, doctor["id"])
        if consultation is None:
            return redirect(url_for("doctor_dashboard"))

        return render_template(
            "doctor_consultation_details.html",
            doctor=doctor,
            consultation=consultation,
        )

    @app.route("/doctor/approved")
    def doctor_approved_consultations():
        doctor_id = session.get("doctor_id")

        if not doctor_id:
            return redirect(url_for("doctor_login"))

        connection = get_db_connection()
        doctor = connection.execute(
            """
            SELECT id, name, email, specialty
            FROM doctors
            WHERE id = ?
            """,
            (doctor_id,),
        ).fetchone()

        if doctor is None:
            session.pop("doctor_id", None)
            connection.close()
            return redirect(url_for("doctor_login"))

        consultations = connection.execute(
            """
            SELECT consultations.id, consultations.problem, consultations.appointment_date,
                   consultations.appointment_time, consultations.status, consultations.created_at,
                   users.name AS patient_name, users.email AS patient_email
            FROM consultations
            LEFT JOIN users ON consultations.user_id = users.id
            WHERE consultations.doctor_id = ? AND consultations.status IN ('approved', 'rescheduled')
            ORDER BY consultations.appointment_date, consultations.appointment_time
            """,
            (doctor_id,),
        ).fetchall()
        connection.close()

        return render_template(
            "doctor_approved.html",
            doctor=doctor,
            consultations=consultations,
        )

    @app.route("/doctor/login")
    def doctor_login():
        # Redirect old doctor login to unified login
        return redirect(url_for("login"))

    @app.route("/doctor/logout")
    def doctor_logout():
        session.pop("doctor_id", None)
        return redirect(url_for("home"))
