import re
import secrets
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from uuid import uuid4

from flask import Blueprint, current_app, g, redirect, request, session, url_for
from psycopg.rows import dict_row
from werkzeug.security import check_password_hash, generate_password_hash

from flask_impl.identity import account_email
from flask_impl.postgres import database
from flask_impl.views import render_view

auth = Blueprint("auth", __name__)
PUBLIC_ENDPOINTS = {"auth.login", "auth.signup", "auth.api_login", "auth.api_signup", "auth.session_status"}
EMAIL_PATTERN = re.compile(r"[a-z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-z0-9-]+(?:\.[a-z0-9-]+)+")
DUMMY_PASSWORD_HASH = generate_password_hash(secrets.token_urlsafe(32))
MAX_FAILED_LOGINS = 8
LOCK_TIME = timedelta(minutes=15)


def token_hash(token):
    return sha256(token.encode("ascii")).digest()


def load_user():
    g.user = None
    token = session.get("auth_token")
    if not token:
        return
    with database().cursor(row_factory=dict_row) as cursor:
        g.user = cursor.execute("""
            SELECT u.id, u.email, u.workspace_id
            FROM auth_sessions AS s JOIN users AS u ON u.id = s.user_id
            WHERE s.token_hash = %s AND s.expires_at > CURRENT_TIMESTAMP
        """, (token_hash(token),)).fetchone()
    if g.user is None:
        reset_session()


def reset_session():
    session.clear()
    session.permanent = True
    session["browser_id"] = secrets.token_urlsafe(32)
    session["csrf_token"] = secrets.token_urlsafe(32)


def begin_session(user_id):
    connection = database()
    connection.execute("DELETE FROM auth_sessions WHERE expires_at <= CURRENT_TIMESTAMP")
    token = secrets.token_urlsafe(32)
    connection.execute("""
        INSERT INTO auth_sessions (token_hash, user_id, expires_at)
        VALUES (%s, %s, %s)
    """, (token_hash(token), user_id, datetime.now(timezone.utc) + current_app.config["AUTH_SESSION_LIFETIME"]))
    reset_session()
    session["auth_token"] = token


def account_response(form, email="", error=None, status=200):
    if request.is_json:
        return {"error": error}, status
    return render_view("account", form=form, email=email, error=error), status


def credentials():
    fields = request.get_json(silent=True) if request.is_json else request.form
    if fields is None or not hasattr(fields, "get"):
        return "", ""
    email, password = fields.get("email"), fields.get("password")
    email = email.strip().lower() if isinstance(email, str) else ""
    if not email.isascii() or any(ord(char) < 32 or ord(char) == 127 for char in email):
        email = ""
    if not isinstance(password, str) or any(0xD800 <= ord(char) <= 0xDFFF for char in password[:128]):
        password = ""
    return email, password


def success(email, status=200):
    if request.is_json:
        return {"user": {"email": email}, "csrf_token": session["csrf_token"]}, status
    return redirect(url_for("directory"), code=303)


@auth.get("/api/auth/session")
def session_status():
    email = account_email()
    return {"user": {"email": email} if email else None, "csrf_token": session["csrf_token"]}


@auth.post("/api/auth/signup", endpoint="api_signup")
@auth.route("/signup", methods=["GET", "POST"])
def signup():
    if g.user:
        if request.is_json:
            return account_response("signup", error="Sign out before creating another account.", status=409)
        return redirect(url_for("directory"))
    if request.method == "GET":
        return account_response("signup")
    email, password = credentials()
    if len(email) > 254 or not EMAIL_PATTERN.fullmatch(email):
        return account_response("signup", email[:254], "Enter a valid email address.", 400)
    if not 12 <= len(password) <= 128:
        return account_response("signup", email, "Use a password with 12 to 128 characters.", 400)
    user_id = uuid4()
    account = database().execute("""
        INSERT INTO users (id, email, workspace_id, password_hash)
        VALUES (%s, %s, %s, %s)
        ON CONFLICT DO NOTHING
        RETURNING id
    """, (user_id, email, session["browser_id"], generate_password_hash(password))).fetchone()
    if account is None:
        return account_response("signup", email, "Could not create an account. Try signing in.", 409)
    begin_session(user_id)
    return success(email, 201)


@auth.post("/api/auth/login", endpoint="api_login")
@auth.route("/login", methods=["GET", "POST"])
def login():
    if g.user:
        return success(account_email())
    if request.method == "GET":
        return account_response("login")
    email, password = credentials()
    invalid = "Email or password is incorrect."
    if not password or len(password) > 128 or len(email) > 254:
        return account_response("login", email[:254], invalid, 401)

    connection = database()
    with connection.cursor(row_factory=dict_row) as cursor:
        user = cursor.execute("""
            SELECT id, password_hash, failed_logins, locked_until
            FROM users WHERE email = %s FOR UPDATE
        """, (email,)).fetchone()
    now = datetime.now(timezone.utc)
    if user and user["locked_until"] and user["locked_until"] > now:
        return account_response("login", email, invalid, 401)
    password_matches = check_password_hash(user["password_hash"] if user else DUMMY_PASSWORD_HASH, password)
    if not user:
        return account_response("login", email, invalid, 401)
    if not password_matches:
        failed = (0 if user["locked_until"] else user["failed_logins"]) + 1
        locked_until = now + LOCK_TIME if failed >= MAX_FAILED_LOGINS else None
        connection.execute("UPDATE users SET failed_logins = %s, locked_until = %s WHERE id = %s",
                           (failed, locked_until, user["id"]))
        g.persist_login_failure = True
        return account_response("login", email, invalid, 401)
    connection.execute("UPDATE users SET failed_logins = 0, locked_until = NULL WHERE id = %s", (user["id"],))
    begin_session(user["id"])
    return success(email)


@auth.post("/api/auth/logout", endpoint="api_logout")
@auth.post("/logout")
def logout():
    database().execute("DELETE FROM auth_sessions WHERE token_hash = %s", (token_hash(session["auth_token"]),))
    reset_session()
    if request.is_json:
        return {"user": None, "csrf_token": session["csrf_token"]}
    return redirect(url_for("auth.login"), code=303)
