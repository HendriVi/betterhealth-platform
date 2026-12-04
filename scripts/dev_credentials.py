"""Generated development credentials for synthetic local accounts (never committed).

The development password comes from ``BETTERHEALTH_DEV_PASSWORD`` when set. Otherwise one is
generated once with ``secrets`` and stored, mode 0600, in the git-ignored
``.local/dev-credentials.json``; later runs reuse it so seeding, the frontend demo buttons and the
acceptance script agree. Delete the file to rotate; re-seed or run ``weizmann_e2e.py`` afterwards.

Usage: ``uv run python scripts/dev_credentials.py`` prints the path of the credentials file (not
the password).
"""

from __future__ import annotations

import json
import os
import secrets
from pathlib import Path

LOCAL = Path(__file__).resolve().parents[1] / ".local"
CREDENTIALS = LOCAL / "dev-credentials.json"
ENV = "BETTERHEALTH_DEV_PASSWORD"
MIN_LENGTH = 12  # password policy in backend/app/schemas/inputs.py


def _check(password: str) -> str:
    if not MIN_LENGTH <= len(password) <= 128:
        raise SystemExit(f"{ENV} must be 12-128 characters")
    return password


def dev_password() -> str:
    """Return the local development password, generating and storing it if needed."""
    from_env = os.environ.get(ENV)
    if from_env:
        return _check(from_env)
    if CREDENTIALS.exists():
        return _check(json.loads(CREDENTIALS.read_text())["development_password"])
    password = "dev-" + secrets.token_urlsafe(24)
    LOCAL.mkdir(mode=0o700, parents=True, exist_ok=True)
    LOCAL.chmod(0o700)
    fd = os.open(CREDENTIALS, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(
            {
                "development_password": password,
                "scope": "synthetic local development accounts only; never real clinical deployment",
            },
            f,
            indent=2,
        )
    return password


if __name__ == "__main__":
    dev_password()
    print(CREDENTIALS if not os.environ.get(ENV) else f"from ${ENV}")
