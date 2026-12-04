import json
import os
import time
import urllib.request
from pathlib import Path

urllib.request.urlopen("http://localhost:3000/health/ready", timeout=8)
state = json.loads(Path("/tmp/betterhealth-processes.json").read_text())
if time.time() - state["updated_at"] > 15:
    raise SystemExit(1)
for pid in state["pids"]:
    os.kill(pid, 0)
