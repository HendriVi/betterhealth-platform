"""Minimal PHI-free operational watchdog. Configure its schedule on the approved host."""

import argparse
import json
from datetime import datetime, timezone

import httpx

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--url", required=True)
    p.add_argument("--ca")
    a = p.parse_args()
    try:
        with httpx.Client(verify=a.ca or True, timeout=10) as c:
            r = c.get(a.url.rstrip("/") + "/health/ready")
            healthy = r.status_code == 200
    except httpx.HTTPError:
        healthy = False
    print(
        json.dumps(
            {
                "time": datetime.now(timezone.utc).isoformat(),
                "ready": healthy,
                "event": "healthy" if healthy else "alert_dependency_or_service_unavailable",
            }
        )
    )
    raise SystemExit(0 if healthy else 1)
