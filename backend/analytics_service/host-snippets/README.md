# Opening the module from the host application

The host app, where the user is already signed in, builds a short-lived signed link and sends the browser to it.
Use the snippet for your language. Each one needs:

- the **link secret**: the contents of `secrets/link-secret`, kept in the host's server-side settings (never in a page);
- the **base path**: the `base_path` in `config/settings.toml` (default `/analytics`);
- the user's **id**, **display name** and **roles**. Role names are matched against `[roles]` in `settings.toml`.

Pages: `/transfer` (Transfer to Google Sheets) and `/` (Analytical Dashboard).

Optional `theme`, so the module follows the user's own theme:
`{"mode": "light|dark", "palette": "cyan|sapphire|emerald|indigo|amber", "font": "jakarta|inter|outfit|roboto"}`

Build the link only on the server, and only when the user clicks the menu item. It works once and expires in 2 minutes.

| File | Language |
|---|---|
| `php.php` | PHP 7.3+ |
| `node.js` | Node.js 16+ (no packages) |
| `python.py` | Python 3.8+ (standard library) |
| `dotnet-vb.vb` | VB.NET, .NET Framework 4.6+ (WebForms, like softpay2030) |
| `dotnet-cs.cs` | C#, .NET 6+ |
