import json
import os
from http.client import HTTPException, HTTPConnection
from urllib.parse import quote, urlsplit

from flask import Flask, make_response, render_template, request
from jinja2.filters import do_attr
from jinja2 import pass_environment

from shared.experience import experience_dates

# Browser URLs mirror the backend's public route contract.
URLS = {
    "directory": "/",
    "active_editor": "/editor",
    "edit": "/edit/<step>",
    "open_editor": "/open-editor",
    "new_resume": "/new",
    "import_resume": "/import",
    "continue_draft": "/drafts/<draft_id>/continue",
    "store": "/store",
    "version": "/versions/<int:snapshot_id>/<action>",
    "preview": "/preview",
    "auth.signup": "/signup",
    "auth.login": "/login",
    "auth.logout": "/logout",
    "billing.plan": "/premium",
    "billing.checkout": "/premium/checkout",
    "billing.refresh": "/premium/refresh",
    "billing.cancel": "/premium/cancel",
    "ai.suggestions": "/ai/suggestions",
}
VIEWS = {"directory", "editor", "premium", "error", "account"}


@pass_environment
def view_attribute(environment, value, name):
    if isinstance(value, dict):
        return environment.getitem(value, name)
    return do_attr(environment, value, name)


def create_app(test_config=None):
    app = Flask(__name__)
    app.config.from_mapping(
        BACKEND_URL=os.environ.get("RESUME_BACKEND_URL", "http://127.0.0.1:8001"),
        MAX_CONTENT_LENGTH=6 * 1024 * 1024,
    )
    if test_config:
        app.config.update(test_config)
    upstream = urlsplit(app.config["BACKEND_URL"])
    if upstream.scheme != "http" or not upstream.hostname or upstream.path not in ("", "/"):
        raise ValueError("RESUME_BACKEND_URL must be an internal HTTP origin.")

    for endpoint, rule in URLS.items():
        app.add_url_rule(rule, endpoint, build_only=True)
    app.jinja_env.filters["attr"] = view_attribute
    app.jinja_env.globals["experience_dates"] = experience_dates

    def error_page(message, status):
        response = make_response(render_template("error.html", message=message), status)
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.errorhandler(413)
    def too_large(_error):
        return error_page("This upload is too large. Choose a file under 5 MB.", 413)

    @app.get("/healthz")
    def health():
        return {"status": "ok"}

    @app.route("/", defaults={"path": ""}, methods=["GET", "POST"])
    @app.route("/<path:path>", methods=["GET", "POST"])
    def forward(path):
        body = request.get_data() if request.method == "POST" else None
        target = "/" + quote(path, safe="/")
        if request.query_string:
            target += "?" + request.query_string.decode("ascii")
        headers = {
            name: request.headers[name]
            for name in ("Cookie", "Content-Type", "X-CSRF-Token", "X-Razorpay-Signature")
            if name in request.headers
        }
        connection = HTTPConnection(upstream.hostname, upstream.port, timeout=65)
        try:
            connection.request(request.method, target, body=body, headers=headers)
            result = connection.getresponse()
            content = result.read()
            if result.headers.get("X-Resume-View") == "1":
                view = json.loads(content)
                if view["view"] not in VIEWS:
                    raise ValueError("Unknown workspace view")
                response = make_response(render_template(
                    f"{view['view']}.html", **view["context"],
                    notices=view["notices"], csrf_token=lambda: view["csrf_token"],
                    active_endpoint=view["endpoint"],
                ), result.status)
            else:
                response = make_response(content, result.status)
                response.headers["Content-Type"] = result.headers["Content-Type"]
                if "Location" in result.headers:
                    response.headers["Location"] = result.headers["Location"]
                if "Content-Disposition" in result.headers:
                    response.headers["Content-Disposition"] = result.headers["Content-Disposition"]
            for cookie in result.headers.get_all("Set-Cookie", []):
                response.headers.add("Set-Cookie", cookie)
            response.headers["Cache-Control"] = "no-store"
            return response
        except (OSError, HTTPException, ValueError, KeyError):
            app.logger.exception("Backend request failed")
            return error_page("The resume service is temporarily unavailable.", 502)
        finally:
            connection.close()

    return app
