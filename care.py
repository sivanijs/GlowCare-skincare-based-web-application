import re

from flask import Flask

from config import DEBUG, MAX_CONTENT_LENGTH, SECRET_KEY
from database import init_db
from routes import register_routes
from utils import register_context_processors


def format_doctor_name(name):
    if not name:
        return name

    formatted = str(name).strip()
    formatted = re.sub(r'^(dr\.?|doctor)\s*', '', formatted, flags=re.I)
    formatted = formatted.title()
    return f"Dr. {formatted}"


app = Flask(__name__)
app.secret_key = SECRET_KEY
app.config["MAX_CONTENT_LENGTH"] = MAX_CONTENT_LENGTH
app.add_template_filter(format_doctor_name, "doctor_title")

register_context_processors(app)
register_routes(app)


if __name__ == "__main__":
    init_db()
    app.run(debug=DEBUG)
