"""Bounded credential-pattern check for tracked/unignored source, not a security audit."""

import json
import re
import subprocess
from pathlib import Path

root = Path(__file__).resolve().parents[1]
patterns = [
    re.compile(r"AKIA[A-Z0-9]{16}"),
    re.compile(r"ghp_[A-Za-z0-9]{36}"),
    re.compile(r"sk-proj-[A-Za-z0-9_-]{20,}"),
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
]
names = (
    subprocess.check_output(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"], cwd=root
    )
    .decode()
    .split("\0")
)
findings = []
scanned = 0
skipped = []
for name in sorted(set(names) - {""}):
    path = root / name
    if not path.is_file() or path.is_symlink() or path.stat().st_size > 2_000_000:
        skipped.append(name)
        continue
    try:
        content = path.read_text()
    except UnicodeDecodeError:
        skipped.append(name)
        continue
    scanned += 1
    for line, text in enumerate(content.splitlines(), 1):
        if any(pattern.search(text) for pattern in patterns):
            findings.append({"path": name, "line": line})
print(json.dumps({"scanned_text_files": scanned, "findings": findings, "skipped": skipped}))
raise SystemExit(bool(findings))
