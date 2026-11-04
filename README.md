# QDocClient

QDocClient is the Windows desktop companion for the C4C web application. It
connects the web app to printers installed on an administrator's computer
without exposing the printer service to the public internet.

The client runs in the Windows system tray and provides a local, authenticated
WebSocket service. The web application sends a PDF and print options to
QDocClient; QDocClient validates the request and submits it to the selected
Windows printer through SumatraPDF.

## What QDocClient does

- Runs as a Windows tray application.
- Displays the machine's device ID for first-time licensing.
- Imports and validates a machine-bound Ed25519 license.
- Discovers installed Windows printers.
- Receives authenticated print requests from the C4C web app.
- Validates PDFs, printer names, copies, duplex mode, payload size, and queues.
- Sends jobs to the exact Windows printer selected by the administrator.
- Records print history and rotates diagnostic logs.
- Provides a dashboard for license, printer, origin, pairing, and diagnostics
  settings.

QDocClient is not the web application, a printer driver, or a cloud print
server. It must be installed and running on the Windows computer that has
access to the physical printer.

## How it works

```text
C4C web application
        |
        | WebSocket + Origin check + pairing token
        v
QDocClient (127.0.0.1:8765)
        |
        | validated local print job
        v
Windows printer / SumatraPDF
```

The service binds only to `127.0.0.1:8765`. It does not listen on the local
network. The browser origin must also match the origin configured in QDocClient.

## Requirements

- Windows 10 or Windows 11, 64-bit
- Python 3.11 or newer when running from source
- An installed and working Windows printer
- A valid QDoc license for the current machine
- The C4C web application running at a configured origin

## Installation

For normal users, install the generated QDoc setup package. After installation,
QDocClient starts in the Windows system tray.

The tray menu provides:

- **Open Control Dashboard** - open the QDocClient settings window.
- **Link Web Account** - configure the browser origin, license, and pairing
  token.
- **Open Log Folder** - open the QDocClient log directory.
- **Exit Application** - stop QDocClient and its local WebSocket service.

The dashboard's Windows close button exits the application. Use the tray menu
to open it again after restarting QDocClient.

## First-time setup

### 1. Get the device ID

The device ID identifies the Windows computer that is allowed to use a
license. From the QDocClient directory, run:

```powershell
qdoc_client.exe --show-machine-id
```

Send the resulting 64-character ID to the license issuer. A license issued for
another device will not work.

### 2. Import the license

Open the dashboard and choose **Import License**. Select the issued `.key`
file. QDocClient validates the signature, device ID, customer, feature, and
expiry before copying it to:

```text
%APPDATA%\QDoc\license.key
```

The license key and the pairing token are different:

- **License key**: authorizes QDocClient on one device.
- **Pairing token**: authorizes the C4C web app to use the local service.
- **Device ID**: identifies the computer for license issuance.

### 3. Configure the web origin

In **Link Web Account**, enter the exact web application origin and choose
**Save Origin**. Examples:

```text
http://localhost:3000
https://app.example.com
```

Paths, query strings, and fragments are not accepted. The scheme, hostname,
and port must match the browser page that makes the connection.

### 4. Pair the web application

In QDocClient, open **Link Web Account** and use **Show** or **Copy** beside
the pairing token. In the C4C web app, open **Settings -> Printers**, paste
the token, and select **Connect**.

The token is stored in the browser session only. Selecting **Regenerate** in
QDocClient invalidates the old token and disconnects existing web sessions; the
new token must be entered in the web app.

### 5. Check printers

QDocClient lists the printers installed in Windows. The printer name sent by
the web application must match the Windows printer name exactly. For example,
`HP Laser Jet` and `HP LaserJet Professional M1136 MFP` are different names.

The web app's **Settings -> Printers** page provides the editable printer name
used for print requests.

## WebSocket protocol

The C4C web app connects to:

```text
ws://127.0.0.1:8765
```

It must authenticate before requesting printers or printing:

```javascript
const socket = new WebSocket("ws://127.0.0.1:8765");

socket.addEventListener("open", () => {
  socket.send(JSON.stringify({
    action: "auth",
    token: pairingToken
  }));
});
```

Successful authentication returns:

```json
{"status":"ok","authenticated":true}
```

Printer discovery:

```json
{"action":"get_printers"}
```

Print requests contain `base64_data`, an exact `target_printer`, and options:

```json
{
  "action": "print_file",
  "base64_data": "<base64 PDF>",
  "target_printer": "Microsoft Print to PDF",
  "options": {
    "copies": 1,
    "duplex": "single"
  }
}
```

See [docs/WEB_APP_INTEGRATION.md](docs/WEB_APP_INTEGRATION.md) for the full
request and error details.

## Security

- The service listens only on loopback.
- WebSocket origins are checked against the configured allowed origin.
- Pairing authentication is enabled by default.
- Authentication comparisons use constant-time checks and temporary lockouts.
- Licenses are Ed25519-signed and bound to the device ID.
- Print payloads and options are validated before execution.
- The pairing token is never included in copied diagnostics.

## Configuration and logs

Runtime data is stored under:

```text
%APPDATA%\QDoc\
```

This includes settings, the license, print history, temporary data, and logs.
Logs are written to:

```text
%APPDATA%\QDoc\logs\qdoc.log
```

Use **Copy diagnostics** in the dashboard when reporting a connection or
printing problem. Do not share the license key or pairing token publicly.

## Common problems

### The web app says Offline

Confirm that QDocClient is running, the web origin is saved correctly, and the
pairing token entered under **Settings -> Printers** is current.

### The token no longer works

Regenerating a token invalidates the previous token. Copy the new token from
QDocClient and reconnect from **Settings -> Printers**.

### No printers are shown

Confirm that the printer is installed in Windows and that QDocClient is
running on the same computer. Restart QDocClient after installing a new
printer.

### Printing fails with printer not found

Use the exact printer name shown by Windows and QDocClient. Do not use a
friendly label unless it is also the installed Windows printer name.

### The license is rejected

Check that the license was issued for this device ID, has not expired, and is
selected from the original `.key` file.

## Running from source

Install the runtime dependencies:

```powershell
python -m pip install -r requirements.txt
```

Start the client:

```powershell
python qdoc_client.py
```

Run the test suite:

```powershell
python -m pytest
```

Build and packaging instructions are documented in [BUILD.md](BUILD.md).

## Uninstall

Uninstall QDocClient from Windows Apps and Features. The uninstaller stops the
running client and asks whether `%APPDATA%\QDoc` should also be removed.
