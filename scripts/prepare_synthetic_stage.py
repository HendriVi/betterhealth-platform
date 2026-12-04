"""Prepare isolated synthetic staging secrets. Never generates production configuration."""

import argparse
import json
import secrets
import subprocess
from pathlib import Path
from urllib.parse import urlparse

from cryptography.fernet import Fernet

from scripts.dev_credentials import dev_password


def prepare(directory, public_url, app_image, db_image, storage_image):
    if "synthetic" not in directory.name or not public_url.startswith("https://"):
        raise ValueError("Explicit synthetic directory and HTTPS owner preview URL required")
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    directory.chmod(0o700)
    if (directory / "app.env").exists():
        raise ValueError("Configuration exists; do not rotate data-encryption keys implicitly")

    def write(name, content, mode=0o600):
        p = directory / name
        p.write_text(content)
        p.chmod(mode)

    def openssl(*args):
        subprocess.run(
            ["openssl", *args],
            cwd=directory,
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

    openssl(
        "req",
        "-x509",
        "-newkey",
        "ec",
        "-pkeyopt",
        "ec_paramgen_curve:P-256",
        "-nodes",
        "-keyout",
        "ca.key",
        "-out",
        "ca.crt",
        "-days",
        "90",
        "-subj",
        "/CN=BetterHealth synthetic staging CA",
    )
    for name, sans in [
        ("db", "DNS:db,DNS:localhost"),
        ("redis", "DNS:redis,DNS:localhost"),
        ("proxy", "DNS:proxy,DNS:localhost,IP:127.0.0.1"),
    ]:
        openssl(
            "req",
            "-newkey",
            "ec",
            "-pkeyopt",
            "ec_paramgen_curve:P-256",
            "-nodes",
            "-keyout",
            name + ".key",
            "-out",
            name + ".csr",
            "-subj",
            "/CN=" + name,
        )
        write(name + ".ext", "subjectAltName=" + sans + "\nextendedKeyUsage=serverAuth\n")
        openssl(
            "x509",
            "-req",
            "-in",
            name + ".csr",
            "-CA",
            "ca.crt",
            "-CAkey",
            "ca.key",
            "-CAcreateserial",
            "-out",
            name + ".crt",
            "-days",
            "60",
            "-extfile",
            name + ".ext",
        )
    dbadmin, owner, apppass, redispass, s3admin, s3app = [secrets.token_hex(32) for _ in range(6)]
    backuppass = secrets.token_hex(32)
    write("backup.key", Fernet.generate_key().decode(), 0o444)
    write("db_admin_password", dbadmin + "\n", 0o444)
    write("redis_password", redispass, 0o444)
    write(
        "init.sql",
        f"""CREATE ROLE betterhealth_owner LOGIN PASSWORD '{owner}' NOSUPERUSER NOCREATEDB NOCREATEROLE;
CREATE ROLE betterhealth_app LOGIN PASSWORD '{apppass}' NOSUPERUSER NOCREATEDB NOCREATEROLE;
CREATE ROLE betterhealth_backup LOGIN PASSWORD '{backuppass}' NOSUPERUSER NOCREATEDB NOCREATEROLE;
ALTER DATABASE betterhealth_synthetic_stage OWNER TO betterhealth_owner;
GRANT CREATE, USAGE ON SCHEMA public TO betterhealth_owner;
REVOKE CONNECT ON DATABASE betterhealth_synthetic_stage FROM PUBLIC;
GRANT CONNECT ON DATABASE betterhealth_synthetic_stage TO betterhealth_app, betterhealth_backup;
""",
        0o444,
    )
    write(
        "redis.conf",
        f"""port 0
tls-port 6379
tls-cert-file /run/secrets/redis.crt
tls-key-file /run/secrets/redis.key
tls-ca-cert-file /run/secrets/ca.crt
tls-auth-clients no
user default off
user app on >{redispass} ~* &* +@all -@admin -@dangerous
save ""
appendonly no
maxmemory 64mb
maxmemory-policy noeviction
""",
        0o444,
    )
    write(
        "s3.json",
        json.dumps(
            {
                "identities": [
                    {
                        "name": "storage-admin",
                        "credentials": [{"accessKey": "stage-admin", "secretKey": s3admin}],
                        "actions": ["Admin", "Read", "Write", "List"],
                    },
                    {
                        "name": "application",
                        "credentials": [{"accessKey": "stage-app", "secretKey": s3app}],
                        "actions": ["Read", "Write", "List"],
                    },
                ]
            }
        ),
        0o444,
    )
    host = urlparse(public_url).hostname
    dburl = (
        "postgresql+psycopg://betterhealth_app:"
        + apppass
        + "@db:5432/betterhealth_synthetic_stage?sslmode=verify-full&sslrootcert=/run/secrets/ca.crt"
    )
    cfg = {
        "ENVIRONMENT": "staging",
        "BETTERHEALTH_DEV_PASSWORD": dev_password(),
        "SYNTHETIC_PREVIEW": "true",
        "DATABASE_URL": dburl,
        "BACKUP_DATABASE_URL": dburl.replace(
            "betterhealth_app:" + apppass, "betterhealth_backup:" + backuppass
        ),
        "BACKUP_SCHEDULE_ENABLED": "true",
        "BACKUP_KEEP": "7",
        "REDIS_URL": "rediss://app:"
        + redispass
        + "@redis:6379/0?ssl_cert_reqs=required&ssl_ca_certs=/run/secrets/ca.crt&ssl_check_hostname=true",
        "PUBLIC_URL": public_url.rstrip("/"),
        "SECRET_KEY": secrets.token_urlsafe(64),
        "TOTP_ENCRYPTION_KEY": Fernet.generate_key().decode(),
        "OBJECT_ENCRYPTION_KEY": Fernet.generate_key().decode(),
        "AUDIT_SIGNING_KEY": secrets.token_urlsafe(64),
        "OPS_TOKEN": secrets.token_urlsafe(48),
        "S3_ENDPOINT": "https://proxy:9443",
        "S3_CA_BUNDLE": "/run/secrets/ca.crt",
        "S3_ACCESS_KEY": "stage-app",
        "S3_SECRET_KEY": s3app,
        "S3_BUCKET": "betterhealth-synthetic",
        "MAIL_MODE": "local_outbox",
        "PRODUCT_ACTIVATION": "false",
        "CLINICAL_ACTIVATION": "false",
        "PILOT_ACTIVATION": "false",
        "ENFORCE_STAFF_MFA": "false",
        "TRUSTED_HOSTS": json.dumps([host, "localhost", "127.0.0.1", "api"]),
    }
    write("app.env", "".join(f"{k}={v}\n" for k, v in cfg.items()))
    cfg["DATABASE_URL"] = cfg["DATABASE_URL"].replace(
        "betterhealth_app:" + apppass, "betterhealth_owner:" + owner
    )
    cfg["S3_ACCESS_KEY"] = "stage-admin"
    cfg["S3_SECRET_KEY"] = s3admin
    write("migration.env", "".join(f"{k}={v}\n" for k, v in cfg.items()))
    for name in ["ca.crt", "db.crt", "db.key", "redis.crt", "redis.key", "proxy.crt", "proxy.key"]:
        (directory / name).chmod(0o444)
    (directory / "ca.key").chmod(0o600)
    runtime = {
        "STACK_NAME": "betterhealth-phase5-synthetic",
        "APP_IMAGE": app_image,
        "DB_IMAGE": db_image,
        "STORAGE_IMAGE": storage_image,
        "DB_NAME": "betterhealth_synthetic_stage",
        "APP_ENV_FILE": str(directory / "app.env"),
        "MIGRATION_ENV_FILE": str(directory / "migration.env"),
        "SECRETS_DIR": str(directory),
        "PREVIEW_BIND": "0.0.0.0",
    }
    write("compose.env", "".join(f"{k}={v}\n" for k, v in runtime.items()))
    return {
        "environment": "isolated synthetic staging",
        "compose_env_file": str(directory / "compose.env"),
        "private_preview": public_url,
        "secrets_printed": False,
        "certificate_lifetime_days": 60,
        "clinical_release": False,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--directory", type=Path, required=True)
    p.add_argument("--public-url", required=True)
    p.add_argument("--app-image", default="betterhealth:phase5")
    p.add_argument("--db-image", default="postgres:17.6-alpine")
    p.add_argument("--storage-image", default="chrislusf/seaweedfs:3.97")
    a = p.parse_args()
    print(
        json.dumps(
            prepare(a.directory.resolve(), a.public_url, a.app_image, a.db_image, a.storage_image),
            indent=2,
        )
    )
