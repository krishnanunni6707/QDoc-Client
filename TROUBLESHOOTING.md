# Troubleshooting

## Port 8765 is already in use

Close the other application using local port 8765, then start QDoc again.
QDoc shows **Port 8765 is already in use** when it cannot bind its loopback
service.

## QDoc is already running

Use the existing tray instance. If it is not visible, check hidden tray icons.
Only one QDoc instance can run because it uses the named mutex
`QDocLocalPrinterEngineMutex`.

## License invalid or expired

Import the license again from **Link Web Account > Import License**. The error
dialog includes the machine ID. Provide that exact 64-character ID to the
license issuer and verify that the license has not expired.

## Printer not found

Install the printer in Windows and use its exact name as the print request's
target printer. A print request that names a missing printer returns
`PRINTER_NOT_FOUND`; QDoc does not silently select another printer.

## Browser cannot connect

QDoc listens only on `ws://127.0.0.1:8765`. Confirm that the configured Origin
matches the browser application's scheme, host, and port. Chrome may show a
local network permission prompt; allow local network access for the browser
when prompted. Do not add a path, query, or fragment to the Origin.

## Authentication failed

Use the current pairing token from **Link Web Account**. Send `auth` first.
After three failed attempts on one connection, QDoc closes it. Ten failures
within five minutes trigger a 60-second lockout.

## File too large

The decoded PDF must be within QDoc's configured payload limit (35 MB by
default). Reduce the PDF size before sending it.

## Logs and diagnostics

Logs are at `%APPDATA%\QDoc\logs\qdoc.log`, with rotated backups. Use the tray
menu item **Open Log Folder**. In the dashboard, choose **Copy diagnostics** to
copy version, Windows, machine, license, origin, printer, and recent log data
without copying the pairing token.
