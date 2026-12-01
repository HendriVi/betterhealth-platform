from functools import lru_cache

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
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
                or not self.smtp_host
                or "development" in self.s3_secret_key
            ):
                raise ValueError("Secure deployment configuration is incomplete")
        if self.product_activation and not self.product_review_reference:
            raise ValueError("Product activation requires independent release review reference")
        if self.clinical_activation and not self.clinical_review_reference:
            raise ValueError("Clinical activation requires review reference")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
