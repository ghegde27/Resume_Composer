import json
import secrets
import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime, timezone

from flask import current_app, g
from pydantic import BaseModel, Field

from flask_impl.catalog import get_catalog, init_catalog

from flask_impl.identity import workspace_id
from flask_impl.resume_templates import init_resume_templates
from domain.models import FormattingTemplate, ResumePayload, UIConfig


class Draft(BaseModel):
    payload: ResumePayload = Field(default_factory=ResumePayload)
    config: UIConfig = Field(default_factory=UIConfig)
    snapshot_id: int | None = None
    profile_name: str = ""
    version_tag: str = ""
    guided: bool = False
    editor_step: str = "contact"
    saved_draft_id: str | None = None

    @staticmethod
    def restore_config(config):
        catalog = get_catalog()
        if isinstance(config, UIConfig):
            return config.model_copy(update={
                "template": catalog.resolve_template(config.template),
                "styles": catalog.normalize_styles(config.styles),
            })
        values = dict(config or {})
        defaults = catalog.new_config().model_dump()
        if "show_education" not in values and "show_education_certs" in values:
            values["show_education"] = values["show_education_certs"]
        styles = values.get("styles")
        if isinstance(styles, dict):
            defaults["styles"].update(styles)
        values["styles"] = defaults["styles"]
        values["template"] = catalog.resolve_template(values.get("template"))
        restored = UIConfig.model_validate(defaults | values)
        restored.styles = catalog.normalize_styles(restored.styles)
        return restored

    @classmethod
    def restore(cls, data):
        return cls.model_validate({**data, "config": cls.restore_config(data.get("config"))})

    @classmethod
    def from_snapshot(cls, snapshot):
        return cls(
            payload=snapshot["payload"],
            config=cls.restore_config(snapshot["config"]),
            snapshot_id=snapshot["snapshot_id"],
            profile_name=snapshot["profile_name"],
            version_tag=snapshot["version_tag"],
        )


def init_drafts(path):
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("BEGIN IMMEDIATE")
        init_catalog(connection, "?")
        init_resume_templates(connection, "?")
        connection.execute("""
            CREATE TABLE IF NOT EXISTS drafts (
                browser_id TEXT PRIMARY KEY,
                content TEXT NOT NULL
            )
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS saved_drafts (
                browser_id TEXT NOT NULL,
                draft_id TEXT NOT NULL,
                label TEXT NOT NULL,
                template TEXT NOT NULL,
                saved_at TEXT NOT NULL,
                content TEXT NOT NULL,
                PRIMARY KEY (browser_id, draft_id)
            )
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS formatting_templates (
                browser_id TEXT NOT NULL,
                name TEXT NOT NULL COLLATE NOCASE,
                styles_json TEXT NOT NULL,
                PRIMARY KEY (browser_id, name)
            )
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS flask_settings (
                name TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
        """)
        connection.execute(
            "INSERT OR IGNORE INTO flask_settings (name, value) VALUES ('session_secret', ?)",
            (secrets.token_hex(32),),
        )
        return connection.execute(
            "SELECT value FROM flask_settings WHERE name = 'session_secret'"
        ).fetchone()[0]


class PostgresDraftQueries:
    def execute(self, statement, parameters=()):
        from flask_impl.postgres import database

        return database().execute(statement.replace("?", "%s"), parameters)


@contextmanager
def draft_connection(write=False):
    if current_app.config["DATABASE_URL"]:
        yield PostgresDraftQueries()
    else:
        with closing(sqlite3.connect(current_app.config["DRAFT_DATABASE"])) as connection:
            if write:
                with connection:
                    yield connection
            else:
                yield connection


def get_draft():
    if "draft" not in g:
        with draft_connection() as connection:
            row = connection.execute(
                "SELECT content FROM drafts WHERE browser_id = ?", (workspace_id(),)
            ).fetchone()
        g.draft = Draft.restore(json.loads(row[0])) if row else Draft(config=get_catalog().new_config())
    return g.draft


def write_active_draft(connection, draft):
    connection.execute("""
        INSERT INTO drafts (browser_id, content) VALUES (?, ?)
        ON CONFLICT(browser_id) DO UPDATE SET content = excluded.content
    """, (workspace_id(), draft.model_dump_json()))


def save_draft(draft):
    with draft_connection(write=True) as connection:
        write_active_draft(connection, draft)
    g.draft = draft


def list_formatting_templates():
    with draft_connection() as connection:
        return [name for (name,) in connection.execute("""
            SELECT name FROM formatting_templates WHERE browser_id = ? ORDER BY name
        """, (workspace_id(),))]


def get_formatting_template(name):
    with draft_connection() as connection:
        row = connection.execute("""
            SELECT name, styles_json FROM formatting_templates
            WHERE browser_id = ? AND lower(name) = lower(?)
        """, (workspace_id(), name)).fetchone()
    if row is None:
        return None
    return FormattingTemplate(name=row[0], styles=Draft.restore_config({"styles": json.loads(row[1])}).styles)


def save_formatting_template(draft, template):
    with draft_connection(write=True) as connection:
        result = connection.execute("""
            INSERT INTO formatting_templates (browser_id, name, styles_json) VALUES (?, ?, ?)
            ON CONFLICT DO NOTHING
        """, (workspace_id(), template.name, template.styles.model_dump_json()))
        if result.rowcount == 0:
            raise ValueError("A formatting template with that name already exists.")
        write_active_draft(connection, draft)
    g.draft = draft


def save_for_later(draft):
    draft.saved_draft_id = draft.saved_draft_id or secrets.token_urlsafe(18)
    label = draft.payload.header.name.strip() or draft.profile_name or "Untitled resume"
    with draft_connection(write=True) as connection:
        connection.execute("""
            INSERT INTO saved_drafts (browser_id, draft_id, label, template, saved_at, content)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(browser_id, draft_id) DO UPDATE SET
                label = excluded.label,
                template = excluded.template,
                saved_at = excluded.saved_at,
                content = excluded.content
        """, (
            workspace_id(), draft.saved_draft_id, label,
            draft.config.template, datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
            draft.model_dump_json(),
        ))
        write_active_draft(connection, draft)
    g.draft = draft


def finish_draft(draft):
    draft_id = draft.saved_draft_id
    draft.saved_draft_id = None
    draft.guided = False
    with draft_connection(write=True) as connection:
        if draft_id:
            connection.execute(
                "DELETE FROM saved_drafts WHERE browser_id = ? AND draft_id = ?",
                (workspace_id(), draft_id),
            )
        write_active_draft(connection, draft)
    g.draft = draft


def list_saved_drafts():
    with draft_connection() as connection:
        rows = connection.execute("""
            SELECT draft_id, label, template, saved_at FROM saved_drafts
            WHERE browser_id = ?
            ORDER BY saved_at DESC, draft_id DESC
        """, (workspace_id(),)).fetchall()
    return [dict(zip(("draft_id", "label", "template", "saved_at"), row, strict=True)) for row in rows]


def get_saved_draft(draft_id):
    with draft_connection() as connection:
        row = connection.execute(
            "SELECT content FROM saved_drafts WHERE browser_id = ? AND draft_id = ?",
            (workspace_id(), draft_id),
        ).fetchone()
    return Draft.restore(json.loads(row[0])) if row else None
