# Changelog

## 1.0.0 — Public Edition (Created by Krishnanunni H Pillai)

- Removed runtime licensing requirement so QDocClient runs publicly with zero
  machine-bound license keys.
- Added creator attribution for Krishnanunni H Pillai across application
  metadata, dashboard UI, installer, and documentation.
- Phase 1: moved resources, configuration, and application data to the
  per-user QDoc application-data directory.
- Phase 2: replaced the legacy licensing scheme with Ed25519-signed,
  machine-bound licenses and added license tooling.
- Phase 3: added validated asynchronous SumatraPDF printing with printer
  validation, size checks, job IDs, and serialized print execution.
- Phase 4: extracted and hardened the loopback WebSocket server with Origin
  checks, connection tracking, rate limits, queue limits, and protocol errors.
- Phase 5: added pairing-token authentication, failed-attempt lockout, and
  token management in the dashboard.
- Phase 6: separated the Tkinter UI and application entry point, added queued
  UI commands, tray actions, license import, startup registration, and print
  history.
- Phase 7: added rotating file logging, exception hooks, metadata-only print
  logs, and clipboard diagnostics.
- Phase 8: hardened the PyInstaller and Inno Setup build pipeline, version
  resources, release checks, signing hooks, and third-party notices.
