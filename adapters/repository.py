import sqlite3
import json
from datetime import datetime
from typing import List, Dict, Any, Optional
from domain.models import ResumePayload, UIConfig, ResumeSnapshotMetadata

class SQLiteResumeRepository:
    def __init__(self, db_path: str = "resumes.db"):
        self.db_path = db_path
        self._init_db()

    def _get_connection(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self):
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS profiles (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    profile_name TEXT UNIQUE NOT NULL,
                    full_name TEXT,
                    target_title TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS resume_snapshots (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    profile_id INTEGER NOT NULL,
                    version_tag TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    config_json TEXT NOT NULL,
                    is_default INTEGER DEFAULT 0,
                    saved_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (profile_id) REFERENCES profiles(id) ON DELETE CASCADE
                )
            """)
            cursor.execute("PRAGMA table_info(resume_snapshots)")
            cols = [r["name"] for r in cursor.fetchall()]
            if "is_default" not in cols:
                cursor.execute("ALTER TABLE resume_snapshots ADD COLUMN is_default INTEGER DEFAULT 0")
            conn.commit()

    def list_all(self) -> List[ResumeSnapshotMetadata]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT 
                    s.id as snapshot_id,
                    p.id as profile_id,
                    p.profile_name,
                    COALESCE(p.full_name, '') as full_name,
                    COALESCE(p.target_title, '') as target_title,
                    s.version_tag,
                    s.is_default,
                    s.saved_at,
                    s.config_json
                FROM resume_snapshots s
                JOIN profiles p ON s.profile_id = p.id
                ORDER BY s.is_default DESC, s.saved_at DESC
            """)
            rows = cursor.fetchall()
            return [
                ResumeSnapshotMetadata(
                    snapshot_id=r["snapshot_id"],
                    profile_id=r["profile_id"],
                    profile_name=r["profile_name"],
                    full_name=r["full_name"],
                    target_title=r["target_title"],
                    version_tag=r["version_tag"],
                    is_default=bool(r["is_default"]),
                    saved_at=str(r["saved_at"]),
                    template=json.loads(r["config_json"]).get("template")
                ) for r in rows
            ]

    def get_by_id(self, snapshot_id: int) -> Optional[Dict[str, Any]]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT s.id, p.profile_name, s.version_tag, s.payload_json, s.config_json, s.is_default, s.saved_at
                FROM resume_snapshots s
                JOIN profiles p ON s.profile_id = p.id
                WHERE s.id = ?
            """, (snapshot_id,))
            row = cursor.fetchone()
            if not row:
                return None
            return {
                "snapshot_id": row["id"],
                "profile_name": row["profile_name"],
                "version_tag": row["version_tag"],
                "is_default": bool(row["is_default"]),
                "saved_at": row["saved_at"],
                "payload": json.loads(row["payload_json"]),
                "config": json.loads(row["config_json"])
            }

    def get_default(self) -> Optional[Dict[str, Any]]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT s.id, p.profile_name, s.version_tag, s.payload_json, s.config_json, s.saved_at
                FROM resume_snapshots s
                JOIN profiles p ON s.profile_id = p.id
                WHERE s.is_default = 1
                LIMIT 1
            """)
            row = cursor.fetchone()
            if not row:
                return None
            return {
                "snapshot_id": row["id"],
                "profile_name": row["profile_name"],
                "version_tag": row["version_tag"],
                "saved_at": row["saved_at"],
                "payload": json.loads(row["payload_json"]),
                "config": json.loads(row["config_json"])
            }

    def save(self, profile_name: str, payload: ResumePayload, config: UIConfig, version_tag: str, make_default: bool) -> int:
        tag = version_tag.strip() or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO profiles (profile_name, full_name, target_title, updated_at)
                VALUES (?, ?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(profile_name) DO UPDATE SET
                    full_name=excluded.full_name,
                    target_title=excluded.target_title,
                    updated_at=CURRENT_TIMESTAMP
            """, (profile_name.strip(), payload.header.name, payload.header.title))

            cursor.execute("SELECT id FROM profiles WHERE profile_name = ?", (profile_name.strip(),))
            profile_id = cursor.fetchone()["id"]

            cursor.execute("SELECT COUNT(*) as count FROM resume_snapshots")
            is_first = cursor.fetchone()["count"] == 0
            is_def_val = 1 if (make_default or is_first) else 0

            if is_def_val == 1:
                cursor.execute("UPDATE resume_snapshots SET is_default = 0")

            cursor.execute("""
                INSERT INTO resume_snapshots (profile_id, version_tag, payload_json, config_json, is_default)
                VALUES (?, ?, ?, ?, ?)
            """, (
                profile_id,
                tag,
                payload.model_dump_json(),
                config.model_dump_json(),
                is_def_val
            ))
            conn.commit()
            return cursor.lastrowid

    def update(self, snapshot_id: int, profile_name: str, payload: ResumePayload, config: UIConfig, version_tag: str, make_default: bool):
        tag = version_tag.strip() or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                UPDATE profiles 
                SET full_name = ?, target_title = ?, updated_at = CURRENT_TIMESTAMP
                WHERE profile_name = ?
            """, (payload.header.name, payload.header.title, profile_name.strip()))

            if make_default:
                cursor.execute("UPDATE resume_snapshots SET is_default = 0")
                is_def_val = 1
            else:
                cursor.execute("SELECT is_default FROM resume_snapshots WHERE id = ?", (snapshot_id,))
                row = cursor.fetchone()
                is_def_val = row["is_default"] if row else 0

            cursor.execute("""
                UPDATE resume_snapshots
                SET version_tag = ?,
                    payload_json = ?,
                    config_json = ?,
                    is_default = ?,
                    saved_at = CURRENT_TIMESTAMP
                WHERE id = ?
            """, (
                tag,
                payload.model_dump_json(),
                config.model_dump_json(),
                is_def_val,
                snapshot_id
            ))
            conn.commit()

    def set_default(self, snapshot_id: int):
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("UPDATE resume_snapshots SET is_default = 0")
            cursor.execute("UPDATE resume_snapshots SET is_default = 1 WHERE id = ?", (snapshot_id,))
            conn.commit()

    def delete(self, snapshot_id: int):
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM resume_snapshots WHERE id = ?", (snapshot_id,))
            conn.commit()
