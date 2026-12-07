"""ROSAP - jednotna evidence aplikaci a projektu."""

from pathlib import Path
from contextlib import contextmanager
from datetime import datetime, timezone
import sqlite3
import uuid
import re
import os
from operational_db import database_path, NAME

TYPES = (
    "project",
    "ha_app",
    "system",
    "integration",
    "automation",
    "other",
)

STATES = (
    "idea",
    "planned",
    "development",
    "testing",
    "production",
    "paused",
    "archived",
)

MODES = (
    "local",
    "shared_selected",
    "shared_all",
)

ENVIRONMENTS = (
    "ha_os",
    "linux",
    "external",
    "other",
)


class EvidenceError(ValueError):
    pass


def now():
    return datetime.now(timezone.utc).isoformat()


def valid_name(value):

    if not isinstance(value, str):
        raise EvidenceError("Neplatny nazev.")

    value = value.strip()

    if not 1 <= len(value) <= 120:
        raise EvidenceError("Neplatna delka nazvu.")

    if any(ord(c) < 32 for c in value):
        raise EvidenceError("Nepovolene znaky.")

    return value


def valid_key(value):

    if not isinstance(value, str):
        raise EvidenceError("Neplatny technicky klic.")

    if not re.fullmatch(
        r"[a-z][a-z0-9_]{0,39}", value
    ):
        raise EvidenceError("Neplatny technicky klic.")

    return value


def valid_id(value):

    if not isinstance(value, str):
        raise EvidenceError("Neplatne UUID.")

    try:
        ident = uuid.UUID(value)

        if ident.version != 4 or str(ident) != value:
            raise ValueError()

    except ValueError as exc:
        raise EvidenceError("Neplatne UUID.") from exc

    return value


def choice(value, allowed):

    if value not in allowed:
        raise EvidenceError("Nepovolena hodnota.")

    return value


class UnifiedRegistry:

    def __init__(self, storage="/data/evidence"):

        self.storage = Path(storage)

        self.database = (
            self.storage / NAME
        )

    @contextmanager
    def connect(self):

        if self.storage.is_symlink():
            raise EvidenceError("Symbolicky odkaz.")

        self.storage.mkdir(
            parents=True,
            exist_ok=True,
            mode=0o700,
        )

        if self.database.is_symlink():
            raise EvidenceError("Symbolicky odkaz.")

        if (
            self.database.exists()
            and not self.database.is_file()
        ):
            raise EvidenceError("Neplatna databaze.")

        self.database = database_path(self.storage)
        db = sqlite3.connect(
            self.database,
            timeout=10,
        )

        try:

            os.chmod(self.database, 0o600)

            db.row_factory = sqlite3.Row

            db.execute("PRAGMA foreign_keys = ON")

            with db:
                yield db

        finally:
            db.close()

    def prepare(self):

        with self.connect() as db:

            db.execute("BEGIN IMMEDIATE")

            version = db.execute(
                "PRAGMA user_version"
            ).fetchone()[0]

            if version not in (0, 1):
                raise EvidenceError(
                    "Nepodporovane schema."
                )

            if version == 0:

                tables = db.execute("""
                    SELECT name FROM sqlite_master
                    WHERE type = 'table'
                    AND name NOT LIKE 'sqlite_%'
                """).fetchall()

                if tables:
                    raise EvidenceError(
                        "Neznama existujici databaze."
                    )

            db.execute("""
                CREATE TABLE IF NOT EXISTS items (
                    id TEXT PRIMARY KEY,
                    technical_key TEXT NOT NULL UNIQUE,
                    name TEXT NOT NULL,
                    item_type TEXT NOT NULL,
                    state TEXT NOT NULL,
                    mode TEXT NOT NULL,
                    environment TEXT NOT NULL,
                    parent_id TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,

                    FOREIGN KEY(parent_id)
                        REFERENCES items(id)
                        ON DELETE RESTRICT,

                    CHECK(parent_id IS NULL OR parent_id != id)
                )
            """)

            db.execute("""
                CREATE TABLE IF NOT EXISTS servers (
                    id TEXT PRIMARY KEY,
                    technical_key TEXT NOT NULL UNIQUE,
                    name TEXT NOT NULL,
                    environment TEXT NOT NULL,
                    authorization TEXT NOT NULL DEFAULT 'pending',
                    created_at TEXT NOT NULL
                )
            """)

            db.execute("""
                CREATE TABLE IF NOT EXISTS assignments (
                    item_id TEXT NOT NULL,
                    server_id TEXT NOT NULL,
                    created_at TEXT NOT NULL,

                    PRIMARY KEY(item_id, server_id),

                    FOREIGN KEY(item_id)
                        REFERENCES items(id)
                        ON DELETE RESTRICT,

                    FOREIGN KEY(server_id)
                        REFERENCES servers(id)
                        ON DELETE RESTRICT
                )
            """)

            expected = {
                "items": {
                    "id", "technical_key", "name",
                    "item_type", "state", "mode",
                    "environment", "parent_id",
                    "created_at", "updated_at"
                },
                "servers": {
                    "id", "technical_key", "name",
                    "environment", "authorization",
                    "created_at"
                },
                "assignments": {
                    "item_id", "server_id", "created_at"
                },
            }

            for table, columns in expected.items():

                actual = {
                    row["name"]
                    for row in db.execute(
                        f"PRAGMA table_info({table})"
                    )
                }

                if actual != columns:
                    raise EvidenceError(
                        "Nekompatibilni schema."
                    )

            if version == 0:
                db.execute("PRAGMA user_version = 1")

    def get_item(self, item_id):

        ident = valid_id(item_id)

        self.prepare()

        with self.connect() as db:

            row = db.execute(
                "SELECT * FROM items WHERE id = ?",
                (ident,),
            ).fetchone()

            if row is None:
                raise EvidenceError(
                    "Polozka neexistuje."
                )

            return dict(row)

    def create_item(
        self,
        name,
        technical_key,
        item_type="project",
        state="idea",
        mode="local",
        environment="ha_os",
        parent_id=None,
    ):

        name = valid_name(name)
        key = valid_key(technical_key)

        choice(item_type, TYPES)
        choice(state, STATES)
        choice(mode, MODES)
        choice(environment, ENVIRONMENTS)

        self.prepare()

        ident = str(uuid.uuid4())
        stamp = now()

        with self.connect() as db:

            db.execute("BEGIN IMMEDIATE")

            if parent_id is not None:

                valid_id(parent_id)

                parent = db.execute(
                    "SELECT state FROM items WHERE id = ?",
                    (parent_id,),
                ).fetchone()

                if parent is None:
                    raise EvidenceError(
                        "Nadrazena polozka neexistuje."
                    )

                if parent["state"] == "archived":
                    raise EvidenceError(
                        "Nadrazena polozka je archivovana."
                    )

            try:

                db.execute("""
                    INSERT INTO items (
                        id, technical_key, name,
                        item_type, state, mode,
                        environment, parent_id,
                        created_at, updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    ident, key, name,
                    item_type, state, mode,
                    environment, parent_id,
                    stamp, stamp,
                ))

            except sqlite3.IntegrityError as exc:
                raise EvidenceError(
                    "Technicky klic jiz existuje."
                ) from exc

        return self.get_item(ident)

    def update_item(
        self,
        item_id,
        name,
        item_type,
        state,
        mode,
    ):

        ident = valid_id(item_id)
        name = valid_name(name)

        choice(item_type, TYPES)
        choice(state, STATES)
        choice(mode, MODES)

        self.prepare()

        with self.connect() as db:

            db.execute("BEGIN IMMEDIATE")

            count = db.execute("""
                SELECT COUNT(*) FROM assignments
                WHERE item_id = ?
            """, (ident,)).fetchone()[0]

            if mode == "local" and count > 1:
                raise EvidenceError(
                    "Nejdrive odeberte nadbytecne servery."
                )

            result = db.execute("""
                UPDATE items
                SET name = ?, item_type = ?,
                    state = ?, mode = ?, updated_at = ?
                WHERE id = ?
            """, (
                name, item_type, state,
                mode, now(), ident,
            ))

            if result.rowcount != 1:
                raise EvidenceError(
                    "Polozka neexistuje."
                )

        return self.get_item(ident)

    def list_items(self):

        self.prepare()

        with self.connect() as db:

            return [
                dict(row)
                for row in db.execute("""
                    SELECT i.*, p.name AS parent_name
                    FROM items i
                    LEFT JOIN items p ON p.id = i.parent_id
                    ORDER BY i.name
                """)
            ]

    def register_server(
        self,
        installation_id,
        name,
        technical_key,
        environment="ha_os",
    ):

        ident = valid_id(installation_id)
        name = valid_name(name)
        key = valid_key(technical_key)

        choice(environment, ENVIRONMENTS)

        self.prepare()

        with self.connect() as db:

            try:

                db.execute("""
                    INSERT INTO servers (
                        id, technical_key, name,
                        environment, authorization,
                        created_at
                    )
                    VALUES (?, ?, ?, ?, 'pending', ?)
                """, (
                    ident, key, name,
                    environment, now(),
                ))

            except sqlite3.IntegrityError as exc:
                raise EvidenceError(
                    "Server nebo prefix jiz existuje."
                ) from exc

        return ident

    def ensure_local_server(self, installation_id, name, technical_key):
        """Idempotent local entry; never grants remote authorization."""
        ident = valid_id(installation_id)
        name = valid_name(name)
        key = valid_key(technical_key)
        self.prepare()
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            rows = db.execute("SELECT * FROM servers WHERE id = ? OR technical_key = ?", (ident, key)).fetchall()
            if rows:
                if len(rows) != 1 or rows[0]["id"] != ident or rows[0]["technical_key"] != key or rows[0]["environment"] != "ha_os":
                    raise EvidenceError("Konflikt identity serveru.")
                if rows[0]["authorization"] not in ("pending", "local"):
                    raise EvidenceError("Konflikt autorizace serveru.")
                db.execute("UPDATE servers SET name = ?, authorization = 'local' WHERE id = ?", (name, ident))
            else:
                db.execute("INSERT INTO servers (id, technical_key, name, environment, authorization, created_at) VALUES (?, ?, ?, 'ha_os', 'local', ?)", (ident, key, name, now()))
        return ident

    def assign_server(self, item_id, server_id):

        item_id = valid_id(item_id)
        server_id = valid_id(server_id)

        self.prepare()

        with self.connect() as db:

            db.execute("BEGIN IMMEDIATE")

            item = db.execute(
                "SELECT * FROM items WHERE id = ?",
                (item_id,),
            ).fetchone()

            server = db.execute(
                "SELECT * FROM servers WHERE id = ?",
                (server_id,),
            ).fetchone()

            if item is None or server is None:
                raise EvidenceError(
                    "Polozka nebo server neexistuje."
                )

            if item["state"] == "archived":
                raise EvidenceError(
                    "Polozka je archivovana."
                )

            if item["environment"] != server["environment"]:
                raise EvidenceError(
                    "Nekompatibilni prostredi."
                )

            if item["mode"] == "local":

                other = db.execute("""
                    SELECT 1 FROM assignments
                    WHERE item_id = ?
                    AND server_id != ?
                """, (
                    item_id, server_id,
                )).fetchone()

                if other is not None:
                    raise EvidenceError(
                        "Mistni provoz umoznuje jeden server."
                    )

            db.execute("""
                INSERT INTO assignments
                VALUES (?, ?, ?)
                ON CONFLICT(item_id, server_id)
                DO NOTHING
            """, (
                item_id, server_id, now(),
            ))

    def remove_assignment(self, item_id, server_id):

        item_id = valid_id(item_id)
        server_id = valid_id(server_id)

        self.prepare()

        with self.connect() as db:

            db.execute("""
                DELETE FROM assignments
                WHERE item_id = ? AND server_id = ?
            """, (
                item_id, server_id,
            ))

    def list_servers(self):

        self.prepare()

        with self.connect() as db:

            return [
                dict(row)
                for row in db.execute("""
                    SELECT * FROM servers
                    ORDER BY name
                """)
            ]

    def list_assignments(self):

        self.prepare()

        with self.connect() as db:

            return [
                dict(row)
                for row in db.execute("""
                    SELECT * FROM assignments
                    ORDER BY item_id, server_id
                """)
            ]

    def by_servers(self):

        items = self.list_items()
        servers = self.list_servers()
        assignments = self.list_assignments()

        pairs = {
            (row["item_id"], row["server_id"])
            for row in assignments
        }

        return [
            {
                **server,
                "items": [
                    item for item in items
                    if (item["id"], server["id"]) in pairs
                ],
            }
            for server in servers
        ]

    def by_items(self):

        items = self.list_items()
        servers = self.list_servers()
        assignments = self.list_assignments()

        pairs = {
            (row["item_id"], row["server_id"])
            for row in assignments
        }

        return [
            {
                **item,
                "servers": [
                    server for server in servers
                    if (item["id"], server["id"]) in pairs
                ],
            }
            for item in items
        ]
