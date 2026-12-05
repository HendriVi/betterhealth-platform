# BetterHealth as an app — local synthetic trial

The existing client and clinician application now has complete installation metadata, 192/512 px app icons, a maskable icon and an Apple 180 px icon. The root start URL opens the normal sign-in/session flow for either role. **Use as app / Als App verwenden** explains installation in English and German before and after sign-in. Native browser installation is requested only after a click. A network-status notice preserves the current form while indicating that saving needs a connection.

This is a browser-installed web app, not an App Store package or an offline clinical product. The existing server, database and authentication remain required. No service worker, offline health-record cache, local patient database or queued background writes were added. Existing CSRF, same-origin cookies, authorization and release gates are unchanged. Service workers are [not required for modern web-app installation](https://developer.mozilla.org/en-US/docs/Web/Progressive_web_apps/Guides/Making_PWAs_installable).

## Windows update and installation

1. Extract the supplied **BetterHealth-App-Update.zip into the original BetterHealth folder**, replacing files. Keep `.local/` and Docker volumes. Do not copy it into a fresh folder lacking your saved keys.
2. With Docker Desktop running, double-click **Update-BetterHealth.cmd**. It builds only the interface image using the existing backend and per-machine demo password through a BuildKit secret. It then recreates only the API. It does not migrate or reseed the database, reset accounts, rotate keys or delete volumes. Software downloads may be needed for the build; no paid service is activated.
3. Open `http://127.0.0.1:3000/` in normal Edge or Chrome. Choose **Use as app** and the offered **Install BetterHealth** button, or use the browser's Apps / Install menu. Installation is not available in a private/incognito window. The exact menu name depends on browser version.
4. Open the installed BetterHealth icon from the Windows Start menu/taskbar. Keep Docker Desktop and the backend running. Use the existing client and clinician demo buttons; the update generates no new password.
5. Keep using **Stop-BetterHealth.cmd** when finished. The installed icon does not itself start Docker or the server; start the local demo before opening it again.

## Phone access

`127.0.0.1` always refers to the device opening it. The laptop URL therefore does **not** connect a phone to the laptop. For installation on a phone, the backend needs a reachable HTTPS address.

Three routes were considered: private device networking to the existing laptop; home Wi-Fi plus a locally trusted HTTPS certificate/firewall setup; and a hosted backend. Private device networking avoids additional hosting but requires a user-controlled account/app and an awake laptop. Wi-Fi certificate setup adds manual device trust and firewall steps. Hosting needs a separate deployment and operating-cost decision. No public tunnel, router forwarding or new hosted deployment was enabled.

An optional route is [Tailscale Serve](https://tailscale.com/docs/features/tailscale-serve), which provides HTTPS within a user's private device network. The user must install it and sign in themselves, confirm eligible plan terms, enable HTTPS and review access. The [Personal plan](https://tailscale.com/pricing?plan=business) is restricted to eligible non-commercial personal use; business use must not be assumed free. This option is **not configured or tested on the user's devices**. Do not use Funnel, which publishes to the internet. Before routing to this backend, its exact private hostname and secure-cookie configuration must be applied and tested; running Serve alone is not a complete BetterHealth integration.

After a private HTTPS connection is actually established:

- iPhone/iPad: open the address in Safari → Share / Teilen → Add to Home Screen / Zum Home-Bildschirm → Add / Hinzufügen. Enable Open as Web App / Als Web-App öffnen if offered. See [Apple's instructions](https://support.apple.com/guide/iphone/bookmark-a-website-iph42ab2f3a7/ios).
- Android: open the HTTPS address in Chrome and use Install app / App installieren or Add to Home screen / Zum Startbildschirm hinzufügen.

Phone networking remains pending the user's device/connection choice. Browser viewport checks are not native iOS/Android installation tests. No working phone URL is claimed.

## German and clinical scope

Installation guidance, the connection notice and existing navigation labels are bilingual. Most existing clinical, nutrition, billing and account screens remain English. This release does not claim complete German localization. The typography, colours and existing care workflows are retained.

Synthetic data only. Clinical, product and pilot activation remain disabled. No models, scientific findings, commercial entitlements or diagnostic-provider connections were changed.

## Verification

Results and failures are recorded in `research/phase5-integration/reports/installable-trial-verification.json`. The original combined 10-test browser run had 8 passes and 2 failures, including an exhausted Cloud test disk and an HTTP 429 sign-in rate limit caused by repeated test logins. The affected 3-test product suite passed on rerun after temporary-cache cleanup. Installation checks were consolidated into existing authenticated journeys to remove redundant logins; final results are reported separately without changing production rate limits. Native user Windows/phone installation and the full Docker image update remain to be confirmed on the user's laptop; no full Docker startup is claimed from host-side builds and bounded command fixtures.

Final verification: 10 frontend unit tests passed; 9 combined real-API browser journeys passed; 20 Phase 5 backend regressions passed on an isolated SQLite database. Persistent Chromium 156 reported zero manifest/installation errors. The product test batch is paced by 15 seconds to respect the existing auth limit; production security controls are unchanged. Final browser traces were disabled for disk space. The native device and phone-network limitations above remain open.
