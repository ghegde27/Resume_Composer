import secrets
import sqlite3
from contextlib import closing

from flask import current_app, g, session
from pydantic import BaseModel, Field, field_validator

from domain.models import FormattingTemplate, ResumePayload, StyleConfig, UIConfig
from flask_impl.editor import resolve_template


class Draft(BaseModel):
    payload: ResumePayload = Field(default_factory=ResumePayload)
    config: UIConfig = Field(default_factory=UIConfig)
    snapshot_id: int | None = None
    profile_name: str = ""
    version_tag: str = ""
    guided: bool = False
    editor_step: str = "contact"
    saved_draft_id: str | None = None

    @field_validator("config", mode="before")
    @classmethod
    def restore_config(cls, config):
        if isinstance(config, UIConfig):
            return config.model_copy(update={"template": resolve_template(config.template)})
        config = dict(config or {})
        config["template"] = resolve_template(config.get("template"))
        if not isinstance(config.get("styles"), dict):
            config.pop("styles", None)
        return config

    @classmethod
    def from_snapshot(cls, snapshot):
        return cls(
            payload=snapshot["payload"],
            config=snapshot["config"],
            snapshot_id=snapshot["snapshot_id"],
            profile_name=snapshot["profile_name"],
            version_tag=snapshot["version_tag"],
        )


def init_drafts(path):
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.execute("BEGIN IMMEDIATE")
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
            CREATE TABLE IF NOT EXISTS ai_provider_settings (
                browser_id TEXT NOT NULL,
                provider TEXT NOT NULL,
                model TEXT NOT NULL,
                encrypted_key BLOB NOT NULL,
                is_active INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (browser_id, provider)
            )
        """)
        connection.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS ai_active_provider
            ON ai_provider_settings (browser_id) WHERE is_active = 1
        """)
        if connection.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'ai_settings'").fetchone():
            connection.execute("""
                INSERT INTO ai_provider_settings (browser_id, provider, model, encrypted_key, is_active)
                SELECT browser_id, provider, model, encrypted_key, 1 FROM ai_settings
            """)
            connection.execute("DROP TABLE IF EXISTS ai_settings")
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


def draft_connection():
    return closing(sqlite3.connect(current_app.config["DRAFT_DATABASE"]))


def get_draft():
    if "draft" not in g:
        with draft_connection() as connection:
            row = connection.execute(
                "SELECT content FROM drafts WHERE browser_id = ?", (session["browser_id"],)
            ).fetchone()
        g.draft = Draft.model_validate_json(row[0]) if row else Draft()
    return g.draft


def write_active_draft(connection, draft):
    connection.execute("""
        INSERT INTO drafts (browser_id, content) VALUES (?, ?)
        ON CONFLICT(browser_id) DO UPDATE SET content = excluded.content
    """, (session["browser_id"], draft.model_dump_json()))


def save_draft(draft):
    with draft_connection() as connection, connection:
        write_active_draft(connection, draft)
    g.draft = draft


def list_formatting_templates():
    with draft_connection() as connection:
        return [name for (name,) in connection.execute("""
            SELECT name FROM formatting_templates WHERE browser_id = ? ORDER BY name
        """, (session["browser_id"],))]


def get_formatting_template(name):
    with draft_connection() as connection:
        row = connection.execute("""
            SELECT name, styles_json FROM formatting_templates
            WHERE browser_id = ? AND name = ?
        """, (session["browser_id"], name)).fetchone()
    if row is None:
        return None
    return FormattingTemplate(name=row[0], styles=StyleConfig.model_validate_json(row[1]))


def save_formatting_template(draft, template):
    with draft_connection() as connection, connection:
        result = connection.execute("""
            INSERT INTO formatting_templates (browser_id, name, styles_json) VALUES (?, ?, ?)
            ON CONFLICT(browser_id, name) DO NOTHING
        """, (session["browser_id"], template.name, template.styles.model_dump_json()))
        if result.rowcount == 0:
            raise ValueError("A formatting template with that name already exists.")
        write_active_draft(connection, draft)
    g.draft = draft


def save_for_later(draft):
    draft.saved_draft_id = draft.saved_draft_id or secrets.token_urlsafe(18)
    label = draft.payload.header.name.strip() or draft.profile_name or "Untitled resume"
    with draft_connection() as connection, connection:
        connection.execute("""
            INSERT INTO saved_drafts (browser_id, draft_id, label, template, saved_at, content)
            VALUES (?, ?, ?, ?, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'), ?)
            ON CONFLICT(browser_id, draft_id) DO UPDATE SET
                label = excluded.label,
                template = excluded.template,
                saved_at = excluded.saved_at,
                content = excluded.content
        """, (
            session["browser_id"], draft.saved_draft_id, label,
            draft.config.template, draft.model_dump_json(),
        ))
        write_active_draft(connection, draft)
    g.draft = draft


def finish_draft(draft):
    draft_id = draft.saved_draft_id
    draft.saved_draft_id = None
    draft.guided = False
    with draft_connection() as connection, connection:
        if draft_id:
            connection.execute(
                "DELETE FROM saved_drafts WHERE browser_id = ? AND draft_id = ?",
                (session["browser_id"], draft_id),
            )
        write_active_draft(connection, draft)
    g.draft = draft


def list_saved_drafts():
    with draft_connection() as connection:
        connection.row_factory = sqlite3.Row
        return connection.execute("""
            SELECT draft_id, label, template, saved_at FROM saved_drafts
            WHERE browser_id = ?
            ORDER BY saved_at DESC, rowid DESC
        """, (session["browser_id"],)).fetchall()


def get_saved_draft(draft_id):
    with draft_connection() as connection:
        row = connection.execute(
            "SELECT content FROM saved_drafts WHERE browser_id = ? AND draft_id = ?",
            (session["browser_id"], draft_id),
        ).fetchone()
    return Draft.model_validate_json(row[0]) if row else None
