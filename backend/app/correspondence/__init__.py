from flask import Blueprint

correspondence_bp = Blueprint("correspondence", __name__, url_prefix="/api/correspondence")

from app.correspondence import routes  # noqa: E402,F401
