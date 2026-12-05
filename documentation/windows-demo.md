# Try BetterHealth on Windows

This launches the existing BetterHealth client, clinician, API, PostgreSQL, Redis, worker and encrypted-object storage on your own laptop using Docker Desktop **Linux containers**. No hosting account, payment card, Python, Node or Git installation is required. Internet is needed to download/build dependencies on the first run. Docker Desktop must already be installed, licensed for your use and running. This does not install or purchase Docker Desktop.

1. Download the prepared Windows demo ZIP from this conversation, or download the private GitHub repository using **Code → Download ZIP** while signed into your GitHub account.
2. In Windows File Explorer choose **Extract all**. Keep the whole extracted folder, preferably under your own Downloads/Documents folder. Running a file from inside the ZIP will not work.
3. Open Docker Desktop and wait for its engine to be running with Linux containers.
4. Double-click **Start-BetterHealth.cmd**. A console window shows progress. First startup downloads and builds software and may take several minutes; sufficient free disk space is required for Docker images and volumes.
5. Your browser opens **http://127.0.0.1:3000/**. Choose **Open client demo**, **Open follow-up demo** or **Open clinician demo**. These buttons sign into fictional accounts; no OpenAI/Apple login is involved.
6. When finished, double-click **Stop-BetterHealth.cmd**. Your saved fictional records stay in Docker volumes. Run Start again to return to them.

The local demo does not need the OpenAI preview portal. The browser address works only after starting the application **on your Windows laptop**. It is not a link to the Cloud computer.

## Accounts and privacy

The first run generates local passwords and independent cryptographic keys in `.local/windows-demo/`, which is excluded from Git and Docker build context. Manual sign-in instructions are in `.local/windows-demo/sign-in.txt`. The demo-button password is supplied as a BuildKit secret during the frontend build and deliberately embedded only in the local synthetic-demo assets. It is not a real clinical credential. Do not copy these assets or this development configuration into a real-patient deployment.

The browser/API port binds only to `127.0.0.1`. Database, Redis, worker and storage have no published host ports and use a private internal Docker network. Only the API also joins a normal bridge so Docker can publish its localhost port. This gives the API an outbound network route; it does not configure any external AI, real payment provider, mail service or diagnostic supplier. Payments and invoices shown in this fictional demo do not charge a card or order a test. Clinical, product and pilot activation remain false. Use fictional information only.

A separate local database is named `betterhealth_synthetic_windows`; it contains 30 fictional patients and the existing 14-day example data. The normal research/clinical distinctions and exact-version clinician approvals remain enforced. The launcher does not add an algorithm or alter an application screen.

Keep the original `.local/windows-demo/` configuration with the saved Docker volumes. It contains keys required to read encrypted uploads. If old demo volumes exist without this configuration, setup stops instead of silently generating replacement keys. Stop never deletes volumes or records. This is a local development demo, not a production or clinically approved installation.

## If startup stops

Read the message in the console. Common causes are Docker Desktop not yet running, Windows-container mode, insufficient Docker disk space, a download failure or port 3000 already being occupied. Do not delete Docker volumes to solve a startup problem. Keep the console error text and send it in this conversation with any password or key redacted. The launcher does not change Windows settings, enable remote access, install software, or give the assistant control of your computer.

## Implementation and verification scope

The existing backend `Dockerfile` builds `betterhealth:windows-local-core`. `Dockerfile.local-demo` builds the existing React frontend with the local fictional password and copies the assets into that same backend image. `compose.local-demo.yml` starts the existing services; `windows_demo.ps1` generates local configuration and runs existing migrations, storage initialization and synthetic seed scripts before checking readiness. The CMD files invoke PowerShell for the current process only; they do not change the machine-wide PowerShell execution policy. Start never performs an automatic database downgrade, key rotation, volume deletion or payment action.

Verification results are recorded in `research/phase5-integration/reports/windows-demo-verification.json`. Linux-container and PowerShell syntax/configuration verification do not constitute a test on the user's actual Windows laptop; that final local startup remains to be confirmed there. Previously recorded full exact-Compose disk-space limitations remain documented in `backend-integration-rc2-readiness.md`.

## Windows cannot connect after setup

Use **Check-BetterHealth.cmd** in the existing extracted folder. It only inspects the designated Docker project, its port mappings, readiness inside the API container and a direct Windows loopback request. It does not rebuild images, restart services, delete records, print credentials or change Windows proxy settings. Send `.local/windows-demo/connection-check.txt` from that folder; it excludes patient records and secret values.

The launcher now bypasses the Windows system proxy **only** for its fixed `http://127.0.0.1:3000/health/ready` request and identifies the stage when setup stops. This change alone is not proof that the user's Docker port mapping works. A direct browser failure still needs the diagnostic result. When applying the small connection-check patch, copy its files over the existing extracted folder; preserve `.local/` and Docker volumes.

## Repair a healthy API with no published Windows port

The reported `api: state=running; health=healthy; ports=:0->3000`, successful inside-Docker readiness and failed Windows connection identify an absent host mapping. The original configuration attached the API only to an internal network. A disposable reproduction on Docker Engine 29.9.2 accepted the requested localhost binding but returned no effective binding. Adding a normal bridge immediately enabled localhost HTTP 200. This matches [the upstream Docker report](https://github.com/moby/moby/discussions/53256) and the [documented separation of frontend and internal networks](https://docs.docker.com/engine/network/).

Copy the repair patch over the **original extracted folder**, replacing `scripts/windows_demo.ps1` and `infrastructure/compose.local-demo.yml`. `Repair-BetterHealth.cmd` must sit next to `Start-BetterHealth.cmd`. Keep `.local/` and all Docker volumes. With Docker Desktop running, double-click **Repair-BetterHealth.cmd**. It validates existing synthetic configuration and recreates **only the API** from its existing local image using `--no-deps --no-build --pull never`. It does not run migrations, reseed records, rebuild images, rotate keys or delete volumes. The corrected configuration keeps data services on the original internal network and adds a localhost-facing bridge only to the API. Future Start runs use the same corrected networks.

Successful repair checks readiness before printing the existing synthetic sign-in details and opening `http://127.0.0.1:3000/`. If repair stops, run Check again and send its report; do not reset Docker or delete data. Test scope and results are in `research/phase5-integration/reports/windows-port-repair-verification.json`. Actual user Windows browser confirmation is still pending. Full application startup in this Cloud environment remains limited by VFS disk space; the network reproduction used an explicitly labelled HTTP fixture, not a second application.
