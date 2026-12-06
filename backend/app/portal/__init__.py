from flask import Blueprint

portal_bp = Blueprint("portal", __name__, url_prefix="/api")

from app.portal import routes  # noqa: E402,F401
from app.portal import dashboard, releases  # noqa: E402,F401
