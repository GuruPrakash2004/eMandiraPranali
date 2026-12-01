# Web Print Agent

Lets **any web app** print on the printers of the Windows PC the browser is running on, silently, with no browser
print dialog. A web page can't list a PC's printers or print to them without a dialog. This tiny Windows program
closes that gap. One instance runs per Windows user and starts at sign-in.

```
 User PC (Windows)                                               Your server
┌──────────────────────────────────────────┐                   ┌─────────────────────────┐
│ Browser: your web app                    │                   │  Your backend           │
│    1. GET  http://127.0.0.1:8787/health  │                   │  renders the document   │
│    3. POST http://127.0.0.1:8787/print   │ <-- 2. page PNGs -┤  and returns PNG pages  │
│    ▼                                     │                   └─────────────────────────┘
│ WebPrintAgent.exe                        │
│    prints on a printer of THIS PC        │
└──────────────────────────────────────────┘
```

* **Your server draws the document** (PDF, report engine, HTML-to-image, anything) and hands the browser PNG pages.
* **The agent prints pictures** on any printer Windows has on that PC. It never touches your data.
* **The browser is the bridge**, because only the browser on that PC can reach `127.0.0.1` of that PC.

## Files

| File | Purpose |
|---|---|
| `Program.cs` | The agent (C#, .NET Framework 4, no dependencies) |
| `build.cmd` | Builds `bin\WebPrintAgent.exe` with the `csc.exe` that ships with Windows (no SDK, no admin) |
| `install.cmd` | Installs for the current Windows user: `install.cmd <origin> [port]` |
| `uninstall.cmd` | Stops the agent, removes the autostart entry and its data folder |

## Quick start

```bat
build.cmd
install.cmd https://app.example.com
```

Then check it in a browser on that PC: `http://127.0.0.1:8787/health`. It lists the printers.

## Making it your own (no code changes)

| What | How |
|---|---|
| **Name / branding** | Rename the exe, e.g. `AcmePrintAgent.exe`. The data folder (`%LOCALAPPDATA%\<ExeName>`), the single-instance mutex and the `agent` id reported by `/health` all come from the exe file name. If you rename it, change `NAME=` in `install.cmd` and `uninstall.cmd` and the `/out:` name in `build.cmd`. |
| **Port** | Start with `--port 9100` (default `8787`). `install.cmd <origin> 9100` registers autostart with that port. Use a different port per product if two agents share a PC. |
| **Which sites may print** | One origin per line in `%LOCALAPPDATA%\<ExeName>\printagent.txt`, e.g. `https://app.example.com`. `*` allows any page. **No file means nothing is allowed.** Lines starting with `#` are comments. |

## Protocol

| Call | Body | Answer |
|---|---|---|
| `GET /health` | none | `{"agent":"webprintagent","version":"1.0","host":"PC-NAME","default":"POS-80","printers":["POS-80", ...]}` |
| `POST /print` | `{"printer":"POS-80","copies":1,"name":"INV-001","pages":[{"png":"<base64>","w":226.8,"h":600.0}, ...]}` | `{"printed":true,"printer":"POS-80","copies":1}` |
| `OPTIONS *` | none | `204` with CORS headers |

* `printer` blank uses the PC's Windows default. `w` and `h` are the page size in **points** (1/72 inch). The agent
  sets the printer's paper to exactly that size with zero margins, so roll printers work.
* `name` is only used for the log line.
* Errors are JSON `{"error": "..."}`: `403` page not allowed, `409` no default printer, `413` too large (64 MB),
  `422` no pages or bad body, `500` Windows refused or printer not found.
* Listens on **`127.0.0.1` only**. One print job at a time, so receipts never interleave.

## Calling it from your web app

```js
const AGENT = 'http://127.0.0.1:8787';

// 1. is the agent there, and which printers does it have?
const info = await fetch(`${AGENT}/health`).then(r => r.json());

// 2. get PNG pages from YOUR backend (any size, any renderer)
//    pages = [{ png: '<base64>', w: <points>, h: <points> }, ...]
const pages = await fetch('/api/my-document/pages').then(r => r.json());

// 3. print
await fetch(`${AGENT}/print`, {
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({ printer: info.default, copies: 1, name: 'INV-001', pages }),
});
```

## Security

* **Loopback only.** Nothing outside the PC can connect.
* **Origin allow-list on `/print` and `/health`.** A page not on the list gets `403` and learns neither the PC name
  nor its printers. A request with no `Origin` header, such as `curl` on the PC itself, still works.
* **CORS and Chrome's local-network rule.** Replies carry `Access-Control-Allow-Private-Network: true`. Chrome may
  ask once to allow access to devices on the local network. Allow it.
* Limits: 64 MB per job, 20 copies, 20 s socket timeouts.

## One-click install for end users (optional)

Instead of asking users to run `install.cmd`, your backend can serve a self-installing `.cmd`. Base64-encode
`WebPrintAgent.exe` into `::B64 ` comment lines at the bottom of a script. The script decodes them with
`certutil -decode`, writes the exe to `%LOCALAPPDATA%\WebPrintAgent`, writes the page's origin (pass it as a query
parameter from `window.location.origin`) into `printagent.txt`, adds the `HKCU\...\Run` entry and starts the agent.
No admin rights and no separate installer. The eMandira project does exactly this in
`app/print/print_agent.py::agent_install_script`.

## Limits

* Windows PCs only (`System.Drawing.Printing`).
* Prints **pictures**, not text or ESC/POS. Cash-drawer kicks and paper-cut settings come from the printer driver.
* Chrome and Edge are tested. Firefox and Safari may block a page from calling `127.0.0.1`.
* An unsigned exe may trigger SmartScreen or antivirus on a customer rollout. Sign it for production.
* Logs: `%LOCALAPPDATA%\<ExeName>\printagent.log` (trimmed at 512 KB).

## Troubleshooting

| Symptom | Fix |
|---|---|
| `/health` doesn't open | The agent isn't running. Run `%LOCALAPPDATA%\WebPrintAgent\WebPrintAgent.exe`. |
| Page sees no printers or gets `403` | The page's exact origin (scheme, host, port) isn't in `printagent.txt`. Add it and restart the agent. |
| "could not bind 127.0.0.1:PORT" in the log | Another program uses the port. Start with `--port <other>`. |
| "This PC has no printer called ..." | The printer was removed or renamed. Pick another from `/health`. |
| Receipt cut off or wrong size | Set the printer's paper to the roll width in Windows printer properties. |
