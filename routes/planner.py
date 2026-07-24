from flask import redirect, render_template, request, session, url_for
import datetime

from database import get_db_connection
from utils import save_uploaded_image


def register_planner_routes(app):
    @app.route("/planner", methods=["GET", "POST"])
    def planner():
        message = ""
        message_type = ""
        user_id = session.get("user_id")
        min_date = datetime.date.today().isoformat()

        if not user_id:
            return redirect(url_for("login"))

        if request.method == "POST":
            task_name = request.form.get("task_name", "").strip()
            routine_type = request.form.get("routine_type", "").strip()
            task_date = request.form.get("task_date", "").strip()
            task_image = save_uploaded_image(request.files.get("task_image"), "planner")

            try:
                selected_date = datetime.datetime.strptime(task_date, "%Y-%m-%d").date()
                if selected_date < datetime.date.today():
                    message = "Please select a date from today onwards."
                    message_type = "error"
                elif not user_id or not task_name or not routine_type or not task_date:
                    message = "Please login and fill in all planner fields."
                    message_type = "error"
                else:
                    connection = get_db_connection()
                    user = connection.execute(
                        "SELECT id FROM users WHERE id = ?",
                        (user_id,),
                    ).fetchone()

                    if user is None:
                        message = "User ID not found. Please register or check the ID."
                        message_type = "error"
                    else:
                        connection.execute(
                            """
                            INSERT INTO planner_tasks (user_id, task_name, routine_type, task_date, image)
                            VALUES (?, ?, ?, ?, ?)
                            """,
                            (user_id, task_name, routine_type, task_date, task_image if task_image else None),
                        )
                        connection.commit()
                        message = "Planner task added successfully."
                        message_type = "success"

                    connection.close()
            except ValueError:
                message = "Invalid date format."
                message_type = "error"

        user = None
        planner_tasks = []

        if user_id:
            connection = get_db_connection()
            user = connection.execute(
                "SELECT id, name, email, skin_type FROM users WHERE id = ?",
                (user_id,),
            ).fetchone()

            if user:
                planner_tasks = connection.execute(
                    """
                    SELECT id, task_name, routine_type, task_date, status, image
                    FROM planner_tasks
                    WHERE user_id = ?
                    ORDER BY task_date, id
                    """,
                    (user_id,),
                ).fetchall()
            elif request.method == "GET":
                message = "Please login to view your planner."
                message_type = "error"

            connection.close()

        return render_template(
            "planner.html",
            message=message,
            message_type=message_type,
            user=user,
            user_id=user_id,
            planner_tasks=planner_tasks,
            min_date=min_date,
        )

    @app.route("/planner/<int:task_id>/toggle", methods=["POST"])
    def toggle_planner_task(task_id):
        user_id = session.get("user_id")

        if not user_id:
            return redirect(url_for("login"))

        connection = get_db_connection()
        task = connection.execute(
            """
            SELECT id, status
            FROM planner_tasks
            WHERE id = ? AND user_id = ?
            """,
            (task_id, user_id),
        ).fetchone()

        if task:
            next_status = "completed" if task["status"] != "completed" else "pending"
            connection.execute(
                "UPDATE planner_tasks SET status = ? WHERE id = ?",
                (next_status, task_id),
            )
            connection.commit()

        connection.close()
        return redirect(url_for("planner"))

    @app.route("/planner/<int:task_id>/remove", methods=["POST"])
    def remove_planner_task(task_id):
        user_id = session.get("user_id")

        connection = get_db_connection()
        connection.execute(
            "DELETE FROM planner_tasks WHERE id = ? AND user_id = ?",
            (task_id, user_id),
        )
        connection.commit()
        connection.close()
        return redirect(url_for("planner"))
