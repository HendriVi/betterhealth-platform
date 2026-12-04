"""No identifiable data leave this backend through an AI adapter by default."""

from typing import Protocol

import boto3
from botocore.config import Config

from app.core.config import get_settings
from app.core.units import glucose


class ProviderUnavailable(RuntimeError):
    pass


class RecognitionProvider(Protocol):
    def recognize(self, data: bytes, content_type: str) -> dict: ...


class DisabledRecognition:
    def recognize(self, data, content_type):
        raise ProviderUnavailable("Food/PDF/voice extraction provider is not configured")


class SyntheticRecognition:
    def recognize(self, data, content_type):
        return {
            "synthetic": True,
            "confirmed": False,
            "items": [{"name": "synthetic oats", "grams": 50}],
            "requires_human_verification": True,
        }


class WearableProvider(Protocol):
    def fetch(self, authorization: str) -> list[dict]: ...


class DisabledWearable:
    def fetch(self, authorization):
        raise ProviderUnavailable("Official provider credentials and user authorization required")


class SyntheticWearable:
    def fetch(self, authorization):
        return [{"code": "sleep_hours", "value": 7.5, "unit": "h", "synthetic": True}]


class NightscoutAdapter:
    """Parses already authorized /api/v1/entries JSON. Does not discover or bypass servers."""

    def parse(self, entries):
        from datetime import datetime, timezone

        return [
            (
                datetime.fromtimestamp(row["date"] / 1000, timezone.utc),
                glucose(float(row["sgv"]), "mg/dL"),
            )
            for row in entries
            if row.get("type") == "sgv"
        ]


class ObjectStore:
    def __init__(self):
        import base64
        import hashlib

        from cryptography.fernet import Fernet

        self.settings = get_settings()
        key = self.settings.object_encryption_key
        if not key:
            key = base64.urlsafe_b64encode(
                hashlib.sha256((self.settings.secret_key + ":objects-v1").encode()).digest()
            ).decode()
        self.cipher = Fernet(key.encode())
        self.client = boto3.client(
            "s3",
            endpoint_url=self.settings.s3_endpoint,
            aws_access_key_id=self.settings.s3_access_key,
            aws_secret_access_key=self.settings.s3_secret_key,
            region_name=self.settings.s3_region,
            verify=self.settings.s3_ca_bundle or True,
            config=Config(connect_timeout=3, read_timeout=10, retries={"max_attempts": 2}),
        )

    def put(self, key, data, content_type):
        params = {
            "Bucket": self.settings.s3_bucket,
            "Key": key,
            "Body": self.cipher.encrypt(data),
            "ContentType": "application/octet-stream",
            "Metadata": {"encryption": "fernet-v1"},
        }
        if self.settings.s3_kms_key:
            params.update(ServerSideEncryption="aws:kms", SSEKMSKeyId=self.settings.s3_kms_key)
        self.client.put_object(**params)

    def get(self, key):
        response = self.client.get_object(Bucket=self.settings.s3_bucket, Key=key)
        return self.cipher.decrypt(response["Body"].read())

    def delete(self, key):
        self.client.delete_object(Bucket=self.settings.s3_bucket, Key=key)

    def purge(self, key):
        pages = self.client.get_paginator("list_object_versions").paginate(
            Bucket=self.settings.s3_bucket, Prefix=key
        )
        for page in pages:
            objects = [
                {"Key": o["Key"], "VersionId": o["VersionId"]}
                for o in page.get("Versions", []) + page.get("DeleteMarkers", [])
                if o["Key"] == key
            ]
            if objects:
                response = self.client.delete_objects(
                    Bucket=self.settings.s3_bucket, Delete={"Objects": objects}
                )
                if response.get("Errors"):
                    raise ProviderUnavailable("Object version erasure incomplete")
        self.delete(key)


def object_store():
    return ObjectStore()
