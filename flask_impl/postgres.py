from datetime import datetime, timezone
from pathlib import Path

import psycopg
from flask import current_app, g, request
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from flask_impl.catalog import init_catalog
from flask_impl.identity import workspace_id
from flask_impl.resume_templates import init_resume_templates
from domain.models import ResumeSnapshotMetadata


def connect(dsn):
    return psycopg.connect(dsn, connect_timeout=5, options="-c statement_timeout=10000 -c lock_timeout=5000 -c timezone=UTC")


def init_postgres(app):
    with connect(app.config["DATABASE_URL"]) as connection:
        connection.execute("SELECT pg_advisory_xact_lock(1944578)")
        connection.execute(Path(__file__).with_name("schema.sql").read_text(encoding="utf-8"))
        init_catalog(connection, "%s")
        init_resume_templates(connection, "%s")

    @app.after_request
    def finish_transaction(response):
        connection = g.get("postgres")
        if connection is not None:
            persist_failure = response.status_code == 401 and g.get("persist_login_failure")
            if request.method == "POST" and (response.status_code < 400 or persist_failure):
                connection.commit()
            else:
                connection.rollback()
        return response

    @app.teardown_appcontext
    def close_connection(_error):
        connection = g.pop("postgres", None)
        if connection is not None:
            connection.close()


def database():
    if "postgres" not in g:
        g.postgres = connect(current_app.config["DATABASE_URL"])
    return g.postgres


def database_ready():
    try:
        database().execute("SELECT 1").fetchone()
    except psycopg.Error:
        return False
    return True


def lock_browser():
    database().execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (workspace_id(),))


class PostgresResumeRepository:
    def list_all(self):
        with database().cursor(row_factory=dict_row) as cursor:
            cursor.execute("""
                SELECT s.id AS snapshot_id, p.id AS profile_id, p.profile_name, p.full_name, p.target_title,
                       s.version_tag, s.is_default, s.saved_at, s.config_json->>'template' AS template
                FROM resume_snapshots s
                JOIN profiles p ON (p.browser_id, p.id) = (s.browser_id, s.profile_id)
                WHERE s.browser_id = %s
                ORDER BY s.is_default DESC, s.saved_at DESC, s.id DESC
            """, (workspace_id(),))
            return [
                ResumeSnapshotMetadata(**{**row, "saved_at": str(row["saved_at"])})
                for row in cursor.fetchall()
            ]

    def get_by_id(self, snapshot_id):
        with database().cursor(row_factory=dict_row) as cursor:
            cursor.execute("""
                SELECT s.id AS snapshot_id, p.profile_name, s.version_tag, s.payload_json AS payload,
                       s.config_json AS config, s.is_default, s.saved_at
                FROM resume_snapshots s
                JOIN profiles p ON (p.browser_id, p.id) = (s.browser_id, s.profile_id)
                WHERE s.browser_id = %s AND s.id = %s
            """, (workspace_id(), snapshot_id))
            return cursor.fetchone()

    def save(self, profile_name, payload, config, version_tag, make_default):
        browser_id = workspace_id()
        connection = database()
        profile_id, = connection.execute("""
            INSERT INTO profiles (browser_id, profile_name, full_name, target_title)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (browser_id, profile_name) DO UPDATE SET
                full_name = excluded.full_name, target_title = excluded.target_title
            RETURNING id
        """, (browser_id, profile_name, payload.header.name, payload.header.title)).fetchone()
        if make_default:
            self.clear_default()
        else:
            make_default = connection.execute(
                "SELECT 1 FROM resume_snapshots WHERE browser_id = %s LIMIT 1", (browser_id,),
            ).fetchone() is None
        snapshot_id, = connection.execute("""
            INSERT INTO resume_snapshots (browser_id, profile_id, version_tag, payload_json, config_json, is_default)
            VALUES (%s, %s, %s, %s, %s, %s)
            RETURNING id
        """, (
            browser_id, profile_id, self.version_label(version_tag), Jsonb(payload.model_dump(mode="json")),
            Jsonb(config.model_dump(mode="json")), make_default,
        )).fetchone()
        return snapshot_id

    def update(self, snapshot_id, profile_name, payload, config, version_tag, make_default):
        browser_id = workspace_id()
        connection = database()
        connection.execute("""
            UPDATE profiles SET full_name = %s, target_title = %s WHERE browser_id = %s AND profile_name = %s
        """, (payload.header.name, payload.header.title, browser_id, profile_name))
        if make_default:
            self.clear_default()
        connection.execute("""
            UPDATE resume_snapshots
            SET version_tag = %s, payload_json = %s, config_json = %s,
                is_default = is_default OR %s, saved_at = CURRENT_TIMESTAMP
            WHERE browser_id = %s AND id = %s
        """, (
            self.version_label(version_tag), Jsonb(payload.model_dump(mode="json")),
            Jsonb(config.model_dump(mode="json")), make_default, browser_id, snapshot_id,
        ))

    def clear_default(self):
        database().execute(
            "UPDATE resume_snapshots SET is_default = FALSE WHERE browser_id = %s AND is_default",
            (workspace_id(),),
        )

    def set_default(self, snapshot_id):
        self.clear_default()
        database().execute(
            "UPDATE resume_snapshots SET is_default = TRUE WHERE browser_id = %s AND id = %s",
            (workspace_id(), snapshot_id),
        )

    def delete(self, snapshot_id):
        database().execute(
            "DELETE FROM resume_snapshots WHERE browser_id = %s AND id = %s",
            (workspace_id(), snapshot_id),
        )

    @staticmethod
    def version_label(value):
        return value.strip() or datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
