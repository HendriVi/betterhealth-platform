"""Retrieve CGMacros 1.0.0 (PhysioNet, CC BY-NC-SA 4.0) for NON-COMMERCIAL research only.

Streams the official archive, verifies the PhysioNet SHA256SUMS entry, extracts only tabular
files (CSV) and data dictionaries, never photographs, and records provenance. Derived artifacts
must stay under research/ and carry the non-commercial restriction.
"""

import argparse
import hashlib
import json
import urllib.request
import zipfile
from datetime import UTC, datetime
from pathlib import Path

BASE = "https://physionet.org/files/cgmacros/1.0.0/"
ARCHIVE = "CGMacros_dateshifted365.zip"
SIDE_FILES = [
    "LICENSE.txt",
    "SHA256SUMS.txt",
    "DataDictionary_Bio.csv",
    "DataDictionary_CGMacros-00X.csv",
    "DataDictionary_Gut_Health_Test.csv",
    "DataDictionary_Microbes.csv",
]
HEADERS = {"User-Agent": "BetterHealthResearch/0.3 (public-data provenance)"}


def fetch(url, path, chunk=1 << 20):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        return
    tmp = path.with_suffix(path.suffix + ".part")
    with urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=120) as r:
        with tmp.open("wb") as out:
            while block := r.read(chunk):
                out.write(block)
    tmp.rename(path)


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while block := handle.read(1 << 20):
            digest.update(block)
    return digest.hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default="research/raw/cgmacros")
    parser.add_argument("--keep-archive", action="store_true")
    args = parser.parse_args()
    root = Path(args.root)
    for name in SIDE_FILES:
        fetch(BASE + name, root / name)
    license_text = (root / "LICENSE.txt").read_text()
    license_source = "LICENSE.txt"
    if not license_text.strip():
        # Observed 2026-12-03: the S3 mirror serves an empty LICENSE.txt although SHA256SUMS lists
        # a non-empty file. Fall back to PhysioNet's rendered licence page; record the discrepancy.
        (root / "LICENSE.txt").unlink()
        page = "https://physionet.org/content/cgmacros/view-license/1.0.0/"
        with urllib.request.urlopen(urllib.request.Request(page, headers=HEADERS), timeout=60) as r:
            license_text = r.read().decode()
        license_source = page + " (LICENSE.txt mirror returned 0 bytes)"
    if "NonCommercial" not in license_text or "ShareAlike" not in license_text:
        raise ValueError("CGMacros licence changed; review before use")
    expected = {}
    for line in (root / "SHA256SUMS.txt").read_text().splitlines():
        parts = line.split(maxsplit=1)
        if len(parts) == 2:
            expected[parts[1].strip()] = parts[0]
    archive = root / ARCHIVE
    if not (root / "extracted.json").exists():
        fetch(BASE + ARCHIVE, archive)
        digest = sha256(archive)
        if digest != expected[ARCHIVE]:
            raise ValueError("CGMacros archive checksum mismatch")
        extracted = []
        with zipfile.ZipFile(archive) as z:
            for info in z.infolist():
                name = info.filename
                target = (root / "data" / name).resolve()
                if not target.is_relative_to((root / "data").resolve()):
                    raise ValueError("Unsafe archive member")
                if info.is_dir() or not name.lower().endswith(".csv"):
                    continue
                if "__MACOSX" in name:
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(z.read(info))
                extracted.append({"member": name, "bytes": info.file_size})
        (root / "extracted.json").write_text(
            json.dumps(
                {
                    "archive": ARCHIVE,
                    "archive_sha256": digest,
                    "official_sha256_verified": True,
                    "retrieved_at": datetime.now(UTC).isoformat(),
                    "license": "CC-BY-NC-SA-4.0",
                    "license_verified_from": license_source,
                    "use": "non-commercial research only; no commercial model or artifact",
                    "photographs_extracted": False,
                    "files": extracted,
                },
                indent=2,
            )
        )
        if not args.keep_archive:
            archive.unlink()
    for name in SIDE_FILES[2:]:
        # DataDictionary files are verified against the official SHA256SUMS listing.
        if sha256(root / name) != expected[name]:
            raise ValueError("Checksum mismatch: " + name)
    print(json.loads((root / "extracted.json").read_text())["archive_sha256"], "verified")


if __name__ == "__main__":
    main()
