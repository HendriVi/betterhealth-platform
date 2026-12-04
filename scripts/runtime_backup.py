"""Authenticated streaming PostgreSQL COPY + encrypted-object backup, schema-version checked.

No plaintext temporary file or pickled/SQL program is accepted. Restore is isolated,
checks the entire encrypted archive first, and revokes restored sessions/tokens.
"""

import argparse
import base64
import hashlib
import json
import os
import struct
from pathlib import Path

import psycopg
from app.core.config import get_settings
from app.database.session import Base
from app.integrations.providers import object_store

# Import registered models only; settings select the source or isolated restore target.
from app.main import app  # noqa: F401
from cryptography.fernet import Fernet
from psycopg import sql

MAGIC = b"BH5-AUTHENTICATED-ARCHIVE\n"
LOCK = 6142026


class Writer:
    def __init__(self, stream, key):
        self.stream = stream
        self.cipher = Fernet(key)
        self.index = 0
        self.hash = hashlib.sha256()
        stream.write(MAGIC)

    def write(self, record, footer=False):
        payload = json.dumps(record, separators=(",", ":")).encode()
        token = self.cipher.encrypt(struct.pack("!Q", self.index) + payload)
        self.stream.write(struct.pack("!I", len(token)) + token)
        if not footer:
            self.hash.update(payload)
        self.index += 1

    def finish(self):
        self.write(
            {"kind": "end", "records": self.index, "sha256": self.hash.hexdigest()}, footer=True
        )


def records(path, key):
    with path.open("rb") as stream:
        if stream.read(len(MAGIC)) != MAGIC:
            raise ValueError("Not an authenticated BetterHealth archive")
        cipher = Fernet(key)
        index = 0
        digest = hashlib.sha256()
        while True:
            length = stream.read(4)
            if len(length) != 4:
                raise ValueError("Truncated encrypted archive")
            size = struct.unpack("!I", length)[0]
            if not 0 < size < 8_000_000:
                raise ValueError("Invalid encrypted frame size")
            token = stream.read(size)
            if len(token) != size:
                raise ValueError("Truncated encrypted frame")
            plain = cipher.decrypt(token)
            if struct.unpack("!Q", plain[:8])[0] != index:
                raise ValueError("Reordered encrypted records")
            payload = plain[8:]
            record = json.loads(payload)
            if record["kind"] == "end":
                if (
                    record["records"] != index
                    or record["sha256"] != digest.hexdigest()
                    or stream.read(1)
                ):
                    raise ValueError("Archive footer integrity mismatch")
                return
            digest.update(payload)
            index += 1
            yield record


def url(value):
    return value.replace("postgresql+psycopg://", "postgresql://", 1)


def backup(path, key, database_url):
    tables = list(Base.metadata.sorted_tables)
    store = object_store()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".partial")
    temporary.touch(mode=0o600, exist_ok=False)
    counts = {}
    objects = 0
    try:
        with psycopg.connect(url(database_url), autocommit=True) as db, temporary.open("wb") as out:
            db.execute("SET statement_timeout='300s'")
            db.execute("SELECT pg_advisory_lock(%s)", (LOCK,))
            try:
                with db.transaction():
                    db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
                    revision = db.execute("SELECT version_num FROM alembic_version").fetchall()[0][
                        0
                    ]
                    writer = Writer(out, key)
                    writer.write(
                        {
                            "kind": "header",
                            "format": "postgres-copy-binary-v1",
                            "revision": revision,
                            "tables": [t.name for t in tables],
                            "postgres_major": db.info.server_version // 10000,
                        }
                    )
                    for table in tables:
                        name = table.name
                        counts[name] = db.execute(
                            sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier(name))
                        ).fetchall()[0][0]
                        writer.write(
                            {
                                "kind": "table",
                                "name": name,
                                "columns": [c.name for c in table.c],
                                "count": counts[name],
                            }
                        )
                        with db.cursor().copy(
                            sql.SQL("COPY {} ({}) TO STDOUT (FORMAT BINARY)").format(
                                sql.Identifier(name),
                                sql.SQL(",").join(sql.Identifier(c.name) for c in table.c),
                            )
                        ) as copy:
                            buffer = bytearray()
                            for block in copy:
                                buffer.extend(block)
                                if len(buffer) >= 65536:
                                    writer.write(
                                        {
                                            "kind": "table_data",
                                            "data": base64.b64encode(buffer).decode(),
                                        }
                                    )
                                    buffer.clear()
                            if buffer:
                                writer.write(
                                    {
                                        "kind": "table_data",
                                        "data": base64.b64encode(buffer).decode(),
                                    }
                                )
                        writer.write({"kind": "table_end"})
                    # Every upload has an immutable object key. Capture referenced objects,
                    # rather than trusting a current-bucket listing to define the snapshot.
                    for (key_name,) in db.execute(
                        "SELECT object_key FROM uploads ORDER BY object_key"
                    ):
                        obj = store.client.get_object(Bucket=store.settings.s3_bucket, Key=key_name)
                        writer.write(
                            {
                                "kind": "object",
                                "key": key_name,
                                "metadata": obj.get("Metadata", {}),
                                "content_type": obj.get("ContentType", "application/octet-stream"),
                            }
                        )
                        checksum = hashlib.sha256()
                        for chunk in obj["Body"].iter_chunks(65536):
                            checksum.update(chunk)
                            writer.write(
                                {"kind": "object_data", "data": base64.b64encode(chunk).decode()}
                            )
                        writer.write({"kind": "object_end", "sha256": checksum.hexdigest()})
                        objects += 1
                    writer.finish()
            finally:
                db.execute("SELECT pg_advisory_unlock(%s)", (LOCK,))
        # Verify before publishing a backup as complete.
        for _ in records(temporary, key):
            pass
        temporary.replace(path)
        path.chmod(0o600)
        return {
            "status": "completed",
            "encrypted": True,
            "objects": objects,
            "tables": len(counts),
            "row_counts": counts,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "bytes": path.stat().st_size,
        }
    finally:
        if temporary.exists():
            temporary.unlink()


def restore(path, key, database_url, tombstones, review_reference):
    cfg = get_settings()
    if (
        "restore_test" not in database_url
        or not cfg.s3_bucket.endswith("restore-test")
        or len(review_reference) < 20
    ):
        raise ValueError(
            "Isolated restore_test database, restore-test bucket and review reference required"
        )
    # Authentication and framing pass completes before any side effects.
    for _ in records(path, key):
        pass
    known = {t.name: t for t in Base.metadata.sorted_tables}
    store = object_store()
    counts = {}
    objects = 0
    with psycopg.connect(url(database_url)) as db:
        with db.transaction():
            revision = db.execute("SELECT version_num FROM alembic_version").fetchall()[0][0]
            iterator = iter(records(path, key))
            header = next(iterator)
            if (
                header.get("kind") != "header"
                or header.get("revision") != revision
                or header.get("postgres_major") != db.info.server_version // 10000
                or set(header.get("tables", [])) != set(known)
            ):
                raise ValueError("Schema revision or PostgreSQL major mismatch")
            for name in known:
                if db.execute(
                    sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier(name))
                ).fetchall()[0][0]:
                    raise ValueError("Restore requires empty application tables")
            for record in iterator:
                if record["kind"] == "table":
                    name = record["name"]
                    table = known.get(name)
                    if table is None or record["columns"] != [c.name for c in table.c]:
                        raise ValueError("Unknown table/column mapping")
                    with db.cursor().copy(
                        sql.SQL("COPY {} ({}) FROM STDIN (FORMAT BINARY)").format(
                            sql.Identifier(name),
                            sql.SQL(",").join(sql.Identifier(c.name) for c in table.c),
                        )
                    ) as copy:
                        for chunk in iterator:
                            if chunk["kind"] == "table_end":
                                break
                            if chunk["kind"] != "table_data":
                                raise ValueError("Invalid table framing")
                            copy.write(base64.b64decode(chunk["data"], validate=True))
                    actual = db.execute(
                        sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier(name))
                    ).fetchall()[0][0]
                    if actual != record["count"]:
                        raise ValueError("Restored row count mismatch")
                    counts[name] = actual
                elif record["kind"] == "object":
                    data = bytearray()
                    for chunk in iterator:
                        if chunk["kind"] == "object_end":
                            if hashlib.sha256(data).hexdigest() != chunk["sha256"]:
                                raise ValueError("Object ciphertext mismatch")
                            break
                        if chunk["kind"] != "object_data":
                            raise ValueError("Invalid object framing")
                        data.extend(base64.b64decode(chunk["data"], validate=True))
                        if len(data) > cfg.max_upload_bytes * 2:
                            raise ValueError("Object exceeds restore limit")
                    store.client.put_object(
                        Bucket=cfg.s3_bucket,
                        Key=record["key"],
                        Body=bytes(data),
                        Metadata=record["metadata"],
                        ContentType=record["content_type"],
                    )
                    objects += 1
                else:
                    raise ValueError("Unknown archive record")
            if set(counts) != set(known):
                raise ValueError("Missing restored tables")
            db.execute("UPDATE sessions SET revoked=true")
            db.execute("UPDATE action_tokens SET used=true")
    from uuid import UUID

    from app.database.session import SessionLocal
    from app.models.entities import Patient
    from app.services.privacy import erase_patient

    with SessionLocal() as session:
        for identifier in tombstones:
            patient = session.get(Patient, UUID(identifier))
            if patient and not patient.deleted_at:
                erase_patient(session, patient)
        session.commit()
    return {
        "status": "restored_to_isolated_target",
        "tables": len(counts),
        "row_counts_before_tombstones": counts,
        "objects": objects,
        "sessions_revoked": True,
        "tombstones_applied": len(tombstones),
        "review_reference": review_reference,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=["backup", "restore", "verify"])
    p.add_argument("path", type=Path)
    p.add_argument("--key-file", type=Path, required=True)
    p.add_argument("--tombstones", type=Path)
    p.add_argument("--review-reference", default="")
    a = p.parse_args()
    key = a.key_file.read_bytes().strip()
    if a.action == "backup":
        result = backup(
            a.path, key, os.environ.get("BACKUP_DATABASE_URL") or get_settings().database_url
        )
    elif a.action == "verify":
        for _ in records(a.path, key):
            pass
        result = {"authenticated": True}
    else:
        if not a.tombstones:
            raise SystemExit(
                "Current independently maintained restore-exclusion tombstones required, including explicit [] when none"
            )
        result = restore(
            a.path,
            key,
            get_settings().database_url,
            json.loads(a.tombstones.read_text()),
            a.review_reference,
        )
    print(json.dumps(result, indent=2))
