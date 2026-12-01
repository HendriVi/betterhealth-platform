"""A new untouched NHANES cycle for prespecified Phase 3 temporal validation."""

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ml.research.acquisition import retrieve

if __name__ == "__main__":
    components = [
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
        "FASTQX",
        "RXQ_RX",
        "HSCRP",
    ]

    def download(name):
        url = f"https://wwwn.cdc.gov/Nchs/Data/Nhanes/Public/2017/DataFiles/{name}_J.xpt"
        path = Path(f"research/raw/nhanes/{name}_J.xpt")
        r = retrieve(url, path)
        if not path.read_bytes().startswith(b"HEADER RECORD"):
            raise ValueError("Refused non-XPORT release")
        return r

    with ThreadPoolExecutor(4) as executor:
        items = list(executor.map(download, components))
    Path("research/phase3/audit/validation-downloads.json").write_text(json.dumps(items, indent=2))
    supplemental = []
    for year, component in [(2013, "RXQ_RX_H"), (2015, "RXQ_RX_I"), (2015, "HSCRP_I")]:
        path = Path(f"research/raw/nhanes/{component}.xpt")
        item = retrieve(
            f"https://wwwn.cdc.gov/Nchs/Data/Nhanes/Public/{year}/DataFiles/{component}.xpt", path
        )
        if not path.read_bytes().startswith(b"HEADER RECORD"):
            raise ValueError("Refused non-XPORT release")
        supplemental.append(item)
    supplemental.append(
        {
            "component": "HSCRP_H",
            "status": "unavailable",
            "reason": "No 2013-2014 release obtained; missing remains missing",
        }
    )
    Path("research/phase3/audit/additional-data.json").write_text(
        json.dumps(supplemental, indent=2)
    )
    print("Retrieved", len(items), "public files for 2017–18 untouched validation cycle")
