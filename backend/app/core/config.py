from functools import lru_cache

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", hide_input_in_errors=True)
    environment: str = "development"
    database_url: str = "sqlite:///./betterhealth.db"
    redis_url: str = "redis://localhost:6379/0"
    secret_key: str = "development-only-change-this-secret-key-123456"
    public_url: str = "http://localhost:3000"
    access_minutes: int = 15
    refresh_days: int = 7
    s3_endpoint: str = "http://localhost:9000"
    s3_bucket: str = "betterhealth"
    s3_access_key: str = "development"
    s3_secret_key: str = "development-only"
    s3_region: str = "us-east-1"
    s3_kms_key: str = ""
    object_encryption_key: str = ""
    model_artifact_root: str = "./artifacts"
    research_root: str = "./research"
    max_upload_bytes: int = 10 * 1024 * 1024
    product_activation: bool = False
    product_review_reference: str = ""
    clinical_activation: bool = False
    clinical_review_reference: str = ""
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    mail_from: str = "noreply@example.invalid"
    totp_encryption_key: str = ""
    retention_days: int = 365
    trusted_hosts: list[str] = ["localhost", "127.0.0.1", "testserver"]
    synthetic_preview: bool = False
    ops_token: str = ""
    audit_signing_key: str = ""
    s3_ca_bundle: str = ""
    enforce_staff_mfa: bool = False
    pilot_activation: bool = False
    pilot_review_reference: str = ""
    payment_provider: str = "local_sandbox"
    stripe_secret_key: str = ""
    stripe_webhook_secret: str = ""
    mail_mode: str = "smtp"
    public_enrollment_enabled: bool = False
    clamav_host: str = ""
    clamav_port: int = 3310

    @model_validator(mode="after")
    def secure_production(self):
        if self.environment not in {"development", "test", "staging", "production"}:
            raise ValueError("Unknown environment")
        if self.environment in {"staging", "production"}:
            if (
                len(self.secret_key) < 48
                or "development" in self.secret_key
                or not self.database_url.startswith("postgresql")
                or not self.public_url.startswith("https://")
                or not self.s3_endpoint.startswith("https://")
                or not self.object_encryption_key
                or not self.totp_encryption_key
                or (not self.smtp_host and not self.synthetic_preview and self.product_activation)
                or "development" in self.s3_secret_key
                or not self.redis_url.startswith("rediss://")
                or "sslmode=verify-full" not in self.database_url
                or len(self.ops_token) < 32
                or len(self.audit_signing_key) < 48
            ):
                raise ValueError("Secure deployment configuration is incomplete")
            from cryptography.fernet import Fernet

            Fernet(self.object_encryption_key.encode())
            Fernet(self.totp_encryption_key.encode())
            if self.object_encryption_key == self.totp_encryption_key:
                raise ValueError("Independent object and MFA encryption keys are required")
            if self.product_activation and not self.enforce_staff_mfa:
                raise ValueError("Product activation requires staff MFA enforcement")
        if self.product_activation and not self.product_review_reference:
            raise ValueError("Product activation requires independent release review reference")
        if self.clinical_activation and not self.clinical_review_reference:
            raise ValueError("Clinical activation requires review reference")
        if self.synthetic_preview and (
            self.environment not in {"development", "test", "staging"}
            or "synthetic" not in self.database_url
            or self.clinical_activation
        ):
            raise ValueError(
                "Synthetic preview requires an isolated synthetic database and clinical models disabled"
            )
        if self.mail_mode not in {"smtp", "local_outbox"} or (
            self.mail_mode == "local_outbox"
            and self.environment not in {"development", "test"}
            and not self.synthetic_preview
        ):
            raise ValueError("Local email adapter is limited to synthetic demonstrations")
        if self.payment_provider not in {"local_sandbox", "stripe_test"}:
            raise ValueError("Live payments are not activated")
        if self.stripe_secret_key and not self.stripe_secret_key.startswith("sk_test_"):
            raise ValueError("Only Stripe test credentials are accepted")
        if self.pilot_activation and not self.pilot_review_reference:
            raise ValueError("Pilot activation requires independent review")
        if (
            self.public_enrollment_enabled
            and self.environment in {"staging", "production"}
            and (not self.product_activation or not self.smtp_host or self.mail_mode != "smtp")
        ):
            raise ValueError(
                "Public enrollment requires reviewed product activation and configured SMTP delivery"
            )
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
