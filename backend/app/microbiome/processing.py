import math

import numpy as np


def parse_profile(content, kind, unit):
    result = []
    for line in content.splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) < 2:
            raise ValueError("Tab-separated profile required")
        name = parts[0]
        try:
            # MetaPhlAn 4: clade, taxonomy IDs, relative_abundance, additional species.
            idx = (
                2 if len(parts) >= 3 and "|" in name and parts[1].replace("|", "").isdigit() else 1
            )
            value = float(parts[idx])
        except ValueError:
            if name.lower() in {"name", "clade_name", "pathway", "gene_family"}:
                continue
            raise ValueError("Malformed abundance") from None
        if not math.isfinite(value) or value < 0:
            raise ValueError("Nonnegative finite abundance required")
        if kind == "species" and "|" in name and "s__" not in name.split("|")[-1]:
            continue
        if unit == "relative" and value > 1 or unit == "percent" and value > 100:
            raise ValueError("Relative abundance out of range")
        result.append((name, value))
    if len({n for n, _ in result}) != len(result):
        raise ValueError("Duplicate profile feature")
    if (
        kind == "species"
        and unit in {"percent", "relative"}
        and sum(v for _, v in result) > (100.1 if unit == "percent" else 1.001)
    ):
        raise ValueError("Compositional abundance sum exceeds total")
    if not result:
        raise ValueError("No supported profile features")
    return result


def clr(values, pseudocount=1e-6):
    x = np.asarray(values, dtype=float)
    if (x < 0).any() or not np.isfinite(x).all() or x.sum() <= 0:
        raise ValueError("Nonempty nonnegative composition required")
    x = x / x.sum()
    logs = np.log(np.maximum(x, pseudocount))
    return logs - logs.mean()
