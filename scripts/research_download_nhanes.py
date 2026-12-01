import concurrent.futures
from pathlib import Path

from ml.research.acquisition import retrieve, write_manifest

COMPONENTS = [
    "DEMO",
    "DPQ",
    "GLU",
    "INS",
    "GHB",
    "TCHOL",
    "HDL",
    "TRIGLY",
    "BMX",
    "BPX",
    "SMQ",
    "PAQ",
    "SLQ",
    "DR1TOT",
]


def download(spec):
    year, suffix, component = spec
    name = f"{component}_{suffix}"
    url = f"https://wwwn.cdc.gov/Nchs/Data/Nhanes/Public/{year}/DataFiles/{name}.xpt"
    path = Path("research/raw/nhanes") / (name + ".xpt")
    result = retrieve(url, path)
    if not path.read_bytes().startswith(b"HEADER RECORD"):
        raise ValueError("Expected XPORT; refused HTML/error page")
    return {**result, "dataset": "nhanes", "cycle": f"{year}-{year + 1}"}


if __name__ == "__main__":
    specs = [(y, s, c) for y, s in [(2013, "H"), (2015, "I")] for c in COMPONENTS] + [
        (2015, "I", "FASTQX")
    ]
    with concurrent.futures.ThreadPoolExecutor(4) as executor:
        items = list(executor.map(download, specs))
    write_manifest("research/registry/nhanes-downloads.json", items)
    print("Verified/downloaded", len(items), "public XPORT files")
