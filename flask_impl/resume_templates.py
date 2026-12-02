import json
import re
from pathlib import Path

from flask import abort, current_app
from jinja2 import DictLoader, TemplateError
from jinja2.sandbox import ImmutableSandboxedEnvironment

ROOT = Path(__file__).resolve().parent.parent
BASE_TEMPLATE = "base.html"
TEMPLATE_ID = re.compile(r"(?:base|template_[a-z0-9_]+)\.html")


def init_resume_templates(connection, placeholder):
    connection.execute("""
        CREATE TABLE IF NOT EXISTS resume_templates (
            template_id TEXT PRIMARY KEY,
            template TEXT NOT NULL,
            base_template_id TEXT REFERENCES resume_templates(template_id),
            CHECK (template_id <> base_template_id)
        )
    """)
    directory = ROOT / "templates"
    seed = json.loads(Path(__file__).with_name("editor_catalog_seed.json").read_text(encoding="utf-8"))
    entries = [(BASE_TEMPLATE, (directory / BASE_TEMPLATE).read_text(encoding="utf-8"), None)]
    for template_id in seed["templates"]:
        source = (directory / template_id).read_text(encoding="utf-8")
        parent, _, body = source.partition("\n")
        if parent.strip() != '{% extends "base.html" %}':
            raise ValueError(f"Unexpected seed inheritance for {template_id}")
        entries.append((template_id, body, BASE_TEMPLATE))
    parameters = ", ".join([placeholder] * 3)
    for entry in entries:
        connection.execute(
            f"INSERT INTO resume_templates (template_id, template, base_template_id) VALUES ({parameters}) "
            "ON CONFLICT (template_id) DO NOTHING",
            entry,
        )


def render_resume_document(template_id, **context):
    from flask_impl.drafts import draft_connection

    with draft_connection() as connection:
        rows = connection.execute("""
            WITH RECURSIVE hierarchy AS (
                SELECT template_id, template, base_template_id FROM resume_templates WHERE template_id = ?
                UNION
                SELECT parent.template_id, parent.template, parent.base_template_id
                FROM resume_templates parent JOIN hierarchy child ON parent.template_id = child.base_template_id
            )
            SELECT template_id, template, base_template_id FROM hierarchy
        """, (template_id,)).fetchall()

    try:
        templates = {}
        parents = {row[0]: row[2] for row in rows}
        current = template_id
        while current is not None:
            if current not in parents or not TEMPLATE_ID.fullmatch(current):
                raise ValueError("Invalid template hierarchy.")
            current = parents.pop(current)
        for name, source, base in rows:
            templates[name] = "{% extends " + json.dumps(base) + " %}\n" + source if base else source
        document = Path(__file__).with_name("templates") / "resume_document.html"
        templates[document.name] = document.read_text(encoding="utf-8")
        environment = ImmutableSandboxedEnvironment(loader=DictLoader(templates), autoescape=True)
        return environment.get_template(document.name).render(resume_template=template_id, **context)
    except (OSError, TemplateError, ValueError, RecursionError):
        current_app.logger.exception("Could not render resume template %s", template_id)
        abort(503, "The selected resume template is unavailable.")
