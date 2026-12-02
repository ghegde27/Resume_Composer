from flask import current_app, get_flashed_messages, render_template, request, session
from pydantic import BaseModel

from flask_impl.catalog import get_catalog
from flask_impl.identity import account_email


def view_value(value):
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    if isinstance(value, dict):
        return {key: view_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [view_value(item) for item in value]
    return value


def render_view(template, **context):
    context.update(auth_enabled=bool(current_app.config["DATABASE_URL"]), account_email=account_email())
    if template in {"directory", "editor"}:
        catalog = get_catalog()
        context["catalog"] = catalog.model_dump(exclude={"defaults", "template_aliases"})
        if template == "directory":
            context["default_config"] = catalog.new_config()
    if not current_app.config["VIEW_API"]:
        return render_template(f"{template}.html", **context)
    response = current_app.json.response({
        "view": template,
        "context": view_value(context),
        "notices": get_flashed_messages(with_categories=True),
        "csrf_token": session["csrf_token"],
        "endpoint": request.endpoint,
    })
    response.headers["X-Resume-View"] = "1"
    return response
