from flask import Blueprint

registries_bp = Blueprint("registries", __name__, url_prefix="/api")

from app.registries import routes  # noqa: E402,F401
