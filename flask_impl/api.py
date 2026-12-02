import os

from flask_impl import create_app


def create_backend():
    if not os.environ.get("DATABASE_URL"):
        raise RuntimeError("Set DATABASE_URL to start the production backend.")
    return create_app({"VIEW_API": True})
