from app.integrations.providers import object_store

store = object_store()
key = "synthetic-smoke/document"
try:
    store.client.create_bucket(Bucket=store.settings.s3_bucket)
except store.client.exceptions.BucketAlreadyOwnedByYou:
    pass
payload = b"%PDF-SYNTHETIC-only"
store.put(key, payload, "application/pdf")
raw = store.client.get_object(Bucket=store.settings.s3_bucket, Key=key)["Body"].read()
assert raw != payload and payload not in raw
assert store.get(key) == payload
store.purge(key)
try:
    store.client.get_object(Bucket=store.settings.s3_bucket, Key=key)
except store.client.exceptions.NoSuchKey:
    pass
else:
    raise AssertionError("Object not erased")
print("S3-compatible encrypted write, authenticated decrypt and erasure: passed")
