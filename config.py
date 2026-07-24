import os


BASE_DIR = os.path.abspath(os.path.dirname(__file__))
DATABASE = os.path.join(BASE_DIR, "glowcare.db")
ADMIN_USERNAME = os.environ.get("GLOWCARE_ADMIN_USERNAME", "admin")
ADMIN_PASSWORD = os.environ.get("GLOWCARE_ADMIN_PASSWORD", "admin123")
SECRET_KEY = os.environ.get("GLOWCARE_SECRET_KEY", "glowcare-dev-secret")
MAX_CONTENT_LENGTH = 2 * 1024 * 1024
DEBUG = os.environ.get("GLOWCARE_DEBUG", "1") == "1"
