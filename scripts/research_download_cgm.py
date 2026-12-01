import hashlib
import json
import re
import urllib.request
import zipfile
from pathlib import Path

from ml.research.acquisition import retrieve, verify_physionet, write_manifest


def page(url):
    with urllib.request.urlopen(url, timeout=40) as response:
        return response.read().decode()


if __name__ == "__main__":
    root = Path("research/raw")
    manifest = []
    for key, slug, version in [
        ("but", "but-cgm", "1.0.0"),
        ("duke", "big-ideas-glycemic-wearable", "1.1.3"),
    ]:
        base = f"https://physionet.org/files/{slug}/{version}/"
        folder = root / key
        for name in ["LICENSE.txt", "SHA256SUMS.txt"]:
            manifest.append(retrieve(base + name, folder / name))
        license = (folder / "LICENSE.txt").read_text()
        if key == "but" and ("Attribution 4.0" not in license or "NonCommercial" in license):
            raise ValueError("License change requires review")
        if key == "duke" and "ODC" not in license:
            raise ValueError("License change requires review")
        top = (
            [
                "README.txt",
                "subject-info.csv",
                "subject-info_code.csv",
                "daily_questionnaire.csv",
                "daily_questionnaire_code.csv",
            ]
            if key == "but"
            else ["Demographics.csv"]
        )
        for name in top:
            manifest.append(retrieve(base + name, folder / name))
        text = page(f"https://physionet.org/content/{slug}/{version}/")
        subjects = sorted(set(re.findall(r'href="(\d{3,6})/#files-panel', text)))
        for subject in subjects:
            listing = page(f"https://physionet.org/content/{slug}/{version}/{subject}/")
            for name in re.findall(r'href="([^"]+)"', listing):
                if "/" in name or not name.lower().endswith(".csv"):
                    continue
                if any(term in name.lower() for term in ["cgm", "dexcom", "food_log", "_meals"]):
                    manifest.append(retrieve(base + subject + "/" + name, folder / subject / name))
        print(key, verify_physionet(folder), flush=True)
    metadata = json.loads(page("https://api.figshare.com/v2/articles/21600933"))
    if metadata["version"] != 5 or metadata["license"]["name"] != "CC BY 4.0":
        raise ValueError("Shanghai release or rights changed; review before download")
    file = metadata["files"][0]
    path = root / "shanghai/diabetes_datasets.zip"
    manifest.append(retrieve(file["download_url"], path))
    if hashlib.md5(path.read_bytes()).hexdigest() != file["computed_md5"]:
        raise ValueError("Shanghai checksum mismatch")
    (root / "shanghai/metadata.json").write_text(json.dumps(metadata, indent=2))
    with zipfile.ZipFile(path) as archive:
        if sum(i.file_size for i in archive.infolist()) > 128_000_000:
            raise ValueError("Unreasonable archive size")
        for entry in archive.infolist():
            if (
                not (root / "shanghai" / entry.filename)
                .resolve()
                .is_relative_to((root / "shanghai").resolve())
            ):
                raise ValueError("Unsafe archive")
        archive.extractall(root / "shanghai")
    write_manifest("research/registry/cgm-downloads.json", manifest)
    print(
        "Public research CGM subsets downloaded; no waveforms/noncommercial/controlled datasets retrieved"
    )
