"""Lean-host process supervisor; standard deployment can split API and worker services."""

import json
import os
import signal
import subprocess
import time
from pathlib import Path

commands = [
    [
        "uvicorn",
        "app.main:app",
        "--host",
        "0.0.0.0",
        "--port",
        "3000",
        "--no-access-log",
        "--no-proxy-headers",
    ],
    [
        "celery",
        "--quiet",
        "-A",
        "app.workers.tasks.celery",
        "worker",
        "--loglevel=WARNING",
        "--concurrency=1",
        "--hostname=worker@betterhealth",
        "-B",
    ],
]
children = [subprocess.Popen(cmd, start_new_session=True) for cmd in commands]
stopping = False


def stop(signum, frame):
    global stopping
    stopping = True
    for child in children:
        if child.poll() is None:
            os.killpg(child.pid, signal.SIGTERM)


signal.signal(signal.SIGTERM, stop)
signal.signal(signal.SIGINT, stop)
try:
    while not stopping:
        Path("/tmp/betterhealth-processes.json").write_text(
            json.dumps({"pids": [p.pid for p in children], "updated_at": time.time()})
        )
        if any(p.poll() is not None for p in children):
            break
        time.sleep(1)
finally:
    stop(None, None)
    for child in children:
        try:
            child.wait(timeout=20)
        except subprocess.TimeoutExpired:
            os.killpg(child.pid, signal.SIGKILL)
            child.wait()
raise SystemExit(0 if all(p.returncode in {0, -signal.SIGTERM} for p in children) else 1)
