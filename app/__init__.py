"""Eventify application package."""

from pathlib import Path
from datetime import timedelta
import os
import secrets

from flask import Flask


def create_app():
    """Create and configure the Flask application."""
    app = Flask(__name__, instance_relative_config=True)
    app.config["DATABASE"] = str(
        Path(app.instance_path) / "eventify.sqlite3"
    )
    app.config["SECRET_KEY"] = os.environ.get("EVENTIFY_SECRET_KEY") or secrets.token_hex(32)
    app.config["ADMIN_USERNAME"] = os.environ.get("EVENTIFY_ADMIN_USERNAME", "admin")
    app.config["ADMIN_PASSWORD_HASH"] = os.environ.get("EVENTIFY_ADMIN_PASSWORD_HASH")
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    app.config["SESSION_COOKIE_SECURE"] = (
        os.environ.get("EVENTIFY_COOKIE_SECURE", "").lower() == "true"
    )
    app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(hours=8)

    Path(app.instance_path).mkdir(parents=True, exist_ok=True)

    from .database import close_db, init_db

    app.teardown_appcontext(close_db)
    init_db(app)

    with app.app_context():
        from . import routes

        app.register_blueprint(routes.main)
        app.register_blueprint(routes.admin)

    return app
