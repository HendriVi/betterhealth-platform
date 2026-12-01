"""Fixed approved public sources. No credentials, account probing or access circumvention."""

import hashlib
import json
import urllib.request
from pathlib import Path


def retrieve(url, path, max_bytes=40_000_000):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        request = urllib.request.Request(
            url, headers={"User-Agent": "BetterHealthResearch/0.2 (public-data provenance)"}
        )
        with urllib.request.urlopen(request, timeout=45) as response:
            data = response.read(max_bytes + 1)
        if len(data) > max_bytes:
            raise ValueError("Public file exceeds bounded download limit")
        path.write_bytes(data)
    data = path.read_bytes()
    return {
        "url": url,
        "path": str(path),
        "bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "status": "downloaded",
    }


def verify_physionet(root):
    root = Path(root)
    expected = {}
    for line in (root / "SHA256SUMS.txt").read_text().splitlines():
        parts = line.split(maxsplit=1)
        if len(parts) == 2:
            expected[parts[1].lstrip("*").removeprefix("./")] = parts[0]
    result: dict = {"verified": 0, "unlisted": []}
    for path in root.rglob("*"):
        if not path.is_file() or path.name == "SHA256SUMS.txt":
            continue
        key = path.relative_to(root).as_posix()
        if key not in expected:
            result["unlisted"].append(key)
            continue
        if hashlib.sha256(path.read_bytes()).hexdigest() != expected[key]:
            raise ValueError("Official checksum mismatch: " + key)
        result["verified"] += 1
    return result


def write_manifest(path, items):
    Path(path).write_text(json.dumps(items, indent=2))
