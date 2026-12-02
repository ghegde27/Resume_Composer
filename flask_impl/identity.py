from flask import current_app, g, session


def workspace_id():
    if current_app.config["DATABASE_URL"]:
        return g.user["workspace_id"]
    return session["browser_id"]


def account_email():
    user = g.get("user")
    return user["email"] if user else None
