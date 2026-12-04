"""Query public advisory metadata using dependency names/versions only; no health data."""

import argparse
import json
import tomllib
from datetime import datetime, timezone
from pathlib import Path

import httpx

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--output", type=Path, default=Path("research/phase5/reports/python-advisories.json")
    )
    args = parser.parse_args()
    lock = tomllib.loads(Path("uv.lock").read_text())
    packages = [p for p in lock["package"] if "version" in p and "registry" in p.get("source", {})]
    queries = [
        {"package": {"ecosystem": "PyPI", "name": p["name"]}, "version": p["version"]}
        for p in packages
    ]
    results = []
    with httpx.Client(timeout=45) as client:
        for offset in range(0, len(queries), 100):
            response = client.post(
                "https://api.osv.dev/v1/querybatch",
                json={"queries": queries[offset : offset + 100]},
            )
            response.raise_for_status()
            results.extend(response.json()["results"])
    findings = [
        {
            "name": p["name"],
            "version": p["version"],
            "advisory_ids": [v["id"] for v in r.get("vulns", [])],
        }
        for p, r in zip(packages, results, strict=True)
        if r.get("vulns")
    ]
    output = {
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "packages_checked": len(packages),
        "findings": findings,
        "scope": "Python uv.lock public advisory query; excludes OS/container packages and is not a penetration test",
        "patient_data_transmitted": False,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(output, indent=2) + "\n")
    print(
        json.dumps({"packages_checked": len(packages), "packages_with_advisories": len(findings)})
    )
