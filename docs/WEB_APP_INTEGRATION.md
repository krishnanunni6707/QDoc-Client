# Web application integration

Pairing is enabled by default. Read the token from the QDoc dashboard and send
authentication before printer actions:

```js
const socket = new WebSocket("ws://127.0.0.1:8765");

socket.addEventListener("open", () => {
  socket.send(JSON.stringify({ action: "auth", token: pairingToken }));
});

function getPrinters() {
  socket.send(JSON.stringify({ action: "get_printers" }));
}

function printFile(base64Data, targetPrinter) {
  socket.send(JSON.stringify({
    action: "print_file",
    base64_data: base64Data,
    target_printer: targetPrinter,
    options: { copies: 1, duplex: "single" }
  }));
}
```

`ping` and `version` may be sent before authentication. Successful authentication
returns `{ status: "ok", authenticated: true }`.

Handle errors by `code`:

- `UNAUTHENTICATED`: authenticate before the requested action.
- `AUTH_FAILED`: token was invalid; retry only with the correct token.
- `AUTH_LOCKED_OUT`: authentication is temporarily blocked for 60 seconds.
- `BAD_REQUEST`: send a JSON object with a supported request shape.
- `UNKNOWN_ACTION`: the action is not supported.
- `PRINTER_NOT_FOUND`: select an installed printer.
- `INVALID_OPTIONS`: correct copies or duplex settings.
- `RATE_LIMITED`: wait before submitting more print jobs.
- `QUEUE_FULL`: wait for queued print jobs to finish.
- `PRINT_FAILED`, `PRINT_TIMEOUT`, `INVALID_DATA`, `INVALID_PDF`, `PAYLOAD_TOO_LARGE`: correct the request or report the print failure.

The server closes unauthorized-origin connections with WebSocket close code
1008. Three failed token attempts on one connection also close it with code 1008.
