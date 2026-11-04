# QDoc Local Printer Engine

QDoc is a Windows tray application that receives PDF print requests from an
authorized web application over a local WebSocket service and submits them to
the selected Windows printer.

## Requirements

- Windows 10 or Windows 11, 64-bit
- Python 3.11 or newer when running from source
- An installed Windows printer
- A valid QDoc license for the machine

## Installation

Install the generated QDoc setup package. The application runs in the Windows
system tray. The tray menu contains:

- **Open Control Dashboard**
- **Link Web Account**
- **Open Log Folder**
- **Exit Application**

Closing the dashboard hides it; **Exit Application** stops the client.

## License

On first setup, obtain the machine ID by running:

```powershell
qdoc_client.exe --show-machine-id
```

Send the 64-character ID to the license issuer. In the dashboard's **Link Web
Account** pane, use **Import License** to select the issued `.key` file. The
file is copied to `%APPDATA%\QDoc\license.key` only after signature, machine,
customer, feature, and expiry validation succeeds.

## Link the web application

Open **Link Web Account** from the tray or dashboard. Enter the web
application origin, such as `https://app.example.com` or
`http://localhost:3000`, then choose **Save Origin**. Paths, queries, and
fragments are not accepted. Plain HTTP for a non-localhost host requires
confirmation.

The pane displays the pairing token. Use **Show** or **Copy** when configuring
the web application. **Regenerate** creates a new token and closes active
connections.

The web application must connect to `ws://127.0.0.1:8765`, send the pairing
token first, and then send `get_printers` or `print_file` requests. See
[docs/WEB_APP_INTEGRATION.md](docs/WEB_APP_INTEGRATION.md).

## Printer profiles

Open **Printer Profiles** to view the printer profile area. Print requests may
name a target printer; if no target is supplied, QDoc uses the configured
preferred printer when one is available.

## Logs and diagnostics

Logs are stored in `%APPDATA%\QDoc\logs\qdoc.log` with rotated backups.
**Open Log Folder** opens the containing directory. The dashboard's
**Copy diagnostics** button copies version, Windows, machine, license, origin,
printer, and recent log information without the pairing token.

## Security model

- The service binds to loopback address `127.0.0.1` on port `8765`.
- The WebSocket `Origin` must match the configured scheme, host, and port.
- Pairing authentication is enabled by default; `ping` and `version` are
  available before authentication.
- Licenses are Ed25519-signed and bound to the machine ID.

## Uninstall

Uninstall QDoc from Windows Apps and Features. The uninstaller stops the
running client. It asks whether to delete `%APPDATA%\QDoc`, which contains
settings, the license, temporary files, and logs.
