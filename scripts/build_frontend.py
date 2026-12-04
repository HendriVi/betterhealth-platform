"""Build normal assets without demo credentials, or explicitly synthetic preview assets."""

import argparse
import os
import subprocess

from app.core.config import get_settings

from scripts.dev_credentials import dev_password

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--synthetic-preview", action="store_true")
    args = p.parse_args()
    env = dict(os.environ)
    env.pop("VITE_DEV_DEMO_PASSWORD", None)
    if args.synthetic_preview:
        cfg = get_settings()
        if cfg.environment == "production" or (
            cfg.environment == "staging" and not cfg.synthetic_preview
        ):
            raise SystemExit("Demo credentials are restricted to isolated synthetic previews")
        env["VITE_DEV_DEMO_PASSWORD"] = dev_password()
    subprocess.run(["npm", "run", "build"], cwd="frontend", env=env, check=True)
    print(
        "Built synthetic preview assets"
        if args.synthetic_preview
        else "Built assets without demonstration credentials"
    )
