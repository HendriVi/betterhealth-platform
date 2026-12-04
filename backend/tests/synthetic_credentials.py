"""Password for the synthetic accounts in ephemeral test databases, generated per test run."""

import secrets

TEST_PASSWORD = "test-" + secrets.token_urlsafe(18)
