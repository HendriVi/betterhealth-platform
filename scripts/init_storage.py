import time

from app.integrations.providers import object_store

store = object_store()
for attempt in range(30):
    try:
        buckets = store.client.list_buckets()
        if not any(b["Name"] == store.settings.s3_bucket for b in buckets["Buckets"]):
            store.client.create_bucket(Bucket=store.settings.s3_bucket)
        print("Local encrypted-object bucket initialized")
        break
    except Exception:
        if attempt == 29:
            raise
        time.sleep(2)
