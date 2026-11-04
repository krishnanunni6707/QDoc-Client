# QDoc Production Plan

You are a senior Windows desktop and security engineer. Refactor and harden `qdoc_client.py`, a Python system-tray app. It runs a local WebSocket server on 127.0.0.1:8765. A hosted web app connects to it and sends base64 PDFs to print on local Windows printers. Make it production ready. Work in the phases below. After each phase, summarize the changes and stop for my review before starting the next one.

## Constraints
- Python 3.11+, Windows 10/11 only. Keep the existing UI (tkinter dashboard and pystray tray) and the WebSocket protocol. Existing actions are `get_printers` and `print_file`. Keep the current JSON response shapes. You may add fields but must not break old clients.
- Split the single file into modules: `config.py`, `paths.py`, `license.py`, `printing.py`, `server.py`, `ui.py`, `main.py`, `logging_setup.py`.
- Add type hints and docstrings on public functions. Add `requirements.txt` with pinned versions. Use `websockets>=12`, `pywin32`, `pystray`, `Pillow` and `cryptography`.
- Never put secrets in the source.

## Phase 1: Paths and config
- All asset and config paths currently resolve relative to the current working directory. Fix this.
- Add `paths.py`. `resource_path(name)` resolves bundled assets (logo.png, SumatraPDF.exe) via `sys._MEIPASS` when frozen, otherwise via the script directory. `app_data_dir()` returns `%APPDATA%\QDoc` and creates it if missing.
- Store `qdoc_config.json` and the license file in `app_data_dir()`. Writes must be atomic (write temp file, then `os.replace`).
- Persist `ALLOWED_ORIGIN`, `USER_PREFERRED_PRINTER`, the pairing token (Phase 5) and any other settings in the config. Validate on load and fall back to defaults on corrupt JSON.
- Replace the global variables with a small thread-safe `AppState` class.

## Phase 2: Licensing (replace the Fernet scheme)
- The current scheme uses a hardcoded symmetric MASTER_KEY and a static token. It is insecure. Remove both.
- Implement Ed25519 signed licenses with `cryptography`. Only the public key is embedded in the app, loaded from a constant that I will fill in.
- License file format: base64(JSON payload) + "." + base64(signature). Payload fields: `customer`, `machine_id`, `issued_at`, `expires_at`, `features`.
- Verify the signature, expiry and machine_id. Use the machine fingerprint function that is already in the code, hashed with SHA-256 and never shown raw. Make it more robust: combine motherboard serial, a fallback to MachineGuid from the registry, and ignore placeholder values like "To be filled by O.E.M.".
- Remove the `.unni` fallback.
- Write a separate dev tool, `tools/issue_license.py`. It holds the private key outside the repo (path from an environment variable), takes the customer, machine_id and expiry as arguments, and writes the license file. Add a `tools/gen_keypair.py` script. Add the private key path, `tools/` outputs and `*.key` to `.gitignore`.
- On failure, show a clear message that includes the machine ID so the customer can request a license. Do not leak internals.
- Delete `test.py` and `.unni` from the repo. Note in the docs that the old key must be considered compromised.

## Phase 3: Printing engine
- Remove `ShellExecute("printto")`. Bundle SumatraPDF (portable) and print with a subprocess:
  `SumatraPDF.exe -print-to "<printer>" -print-settings "<N>x,<duplex>,paper=<size>" -silent <file>`
  Settings: `duplex` for long edge, `duplexshort` for short edge, `simplex` for single. Include `fit`/`noscale` if the options request it.
- Run the subprocess with a timeout (60 seconds default), capture its exit code, and report an accurate result. Only return success when the process exits with 0. Return a real error message otherwise.
- Remove every `win32print.SetPrinter` call. It changes the printer's global defaults permanently and must never run.
- Open printers with `PRINTER_ACCESS_USE` only. Use `OpenPrinter` just to validate that the printer exists.
- No silent fallback to another printer. If the requested printer is missing, return `{"status":"error","code":"PRINTER_NOT_FOUND"}`. Use `USER_PREFERRED_PRINTER` only when the client explicitly sends no `target_printer`.
- Validate options: `copies` is an integer from 1 to 99, and `duplex` is one of `single`, `duplex`, `duplexshort`. Reject anything else.
- Validate the decoded base64 and the `%PDF-` header. Enforce the size limit on the decoded bytes. Use `base64.b64decode(..., validate=True)`.
- Write the temp file into a private subfolder of `app_data_dir()`. Delete it as soon as the subprocess finishes (in `finally`). On startup, remove stale temp files older than one hour.
- Run printing in `loop.run_in_executor` or a worker queue so the event loop is never blocked. Print jobs run serialized, one at a time, through an `asyncio.Queue` or a lock. Add a job ID to responses.

## Phase 4: Server hardening
- The `websockets` default `max_size` is 1 MB. Set `max_size` in `websockets.serve` to the configured limit (default 35 MB) so big PDFs do not close the connection with code 1009.
- Bind to 127.0.0.1 only. Keep the Origin check, but compare parsed `scheme://host:port` values. Reject a missing Origin.
- Replace the single `client_connected` boolean with a set of active connections so the status stays correct with several tabs.
- Add rate limiting per connection (e.g. 10 print jobs per minute, configurable) and a maximum job queue depth.
- Do not swallow errors with bare `except:`. Catch specific exceptions, log them, and return structured errors. Surface a port-bind failure to the user with a message box and exit.
- Add a named-mutex single-instance guard (`win32event.CreateMutex`). If a second instance starts, show "QDoc is already running" and exit.
- Add a `ping`/`version` action that returns the app version, so the web app can detect the engine.

## Phase 5: Pairing token
- The Origin header is the only authentication today. Any local process can spoof it, and an XSS bug on the web app could print without limit.
- On first link, generate a random token with `secrets.token_urlsafe(32)` and store it in the config. Show it in the dashboard with a Copy button and a Regenerate button.
- Require the web app to send `{"action":"auth","token":"..."}` as the first message. Reject all other actions until auth succeeds. Close the connection after 3 failed attempts. Use `hmac.compare_digest`.
- Keep a backward-compatible mode behind a config flag `require_pairing` (default True).

## Phase 6: UI and threading
- Tkinter is not thread-safe. The tray thread currently calls `root.after` and `root.destroy` directly. Introduce a `queue.Queue` of UI commands that the Tk main thread polls with `after(100, ...)`. The tray callbacks and the server thread only push to the queue.
- Add tray menu items: "Open Control Dashboard", "Link Web Account", "Open Log Folder", "Exit Application". "Link Web Account" opens the dashboard on the Link tab.
- Dashboard: show the license status (customer and expiry), the pairing token, the allowed origin, the connected client count, and the last 20 print jobs (time, printer, status).
- Add a "Start with Windows" checkbox that writes or removes `HKCU\Software\Microsoft\Windows\CurrentVersion\Run`.
- Validate the origin input: require http/https, a valid host, no path. Strip trailing slashes. Warn on plain `http` for non-localhost origins.

## Phase 7: Logging and diagnostics
- `logging_setup.py`: use `RotatingFileHandler` in `app_data_dir()/logs/qdoc.log` (1 MB, 5 backups). Replace every `print()` with logging.
- Never log PDF content, the pairing token or the license contents. Log job metadata only.
- Install `sys.excepthook` and `threading.excepthook` so crashes are logged. Show a friendly message for fatal errors.

## Phase 8: Build and packaging
- Provide `build.ps1` or `build.bat` that runs PyInstaller with `--onefile --noconsole`, the `.ico` icon, bundled `logo.png`, bundled `SumatraPDF.exe`, and the needed hidden imports. Add version info metadata.
- Provide an Inno Setup script `installer.iss` that installs to Program Files, adds a firewall note, optional autostart, a Start Menu shortcut, and a clean uninstall that removes `%APPDATA%\QDoc` only if the user agrees.
- Add a code-signing step to the build script, controlled by environment variables for the certificate.
- Add `.gitignore` entries: `build/`, `dist/`, `*.spec` (or keep the spec), `__pycache__/`, `*.key`, `*.pem`, `logs/`.

## Phase 9: Docs
- Update `README.md`, `Before_installation.txt` and `after_installation.txt` to match the real app: the tray menu names, the pairing flow, no "Vercel" hardcoding, and no marketing claims like "ironclad".
- Remove the "Insecure content: Allow" instruction. Instead document how the browser connects to `ws://127.0.0.1:8765`. Add a troubleshooting section: how browsers treat loopback, the Chrome local-network permission prompt, a firewall prompt, a port-in-use error, a printer not found error, and where the logs are.
- Fix the `LISCENSE.txt` filename to `LICENSE`. Flag that MIT contradicts license gating and ask me which license to use.

## Phase 10: Tests
- Add `pytest` tests that run on any OS by mocking `win32print`, `win32api` and subprocess: license verification (valid, expired, wrong machine, tampered), option validation, Origin and token auth, rate limiting, size limit, and the PDF header check.
- Add an integration test that starts the server on a random port and runs a websockets client through the auth, `get_printers` and `print_file` flow with a mocked printing backend.

## Rules for you
- Do not change the wire protocol in a breaking way.
- Do not invent API behavior. If something about Windows or SumatraPDF is uncertain, say so and add a TODO.
- Keep each phase in its own commit-sized change. List the files you changed after each phase.
- At the end, give me a production checklist of the things that remain manual: signing certificate, license key pair, release testing on real thermal and laser printers, and a test with non-admin Windows accounts.

Start with Phase 1 only.
