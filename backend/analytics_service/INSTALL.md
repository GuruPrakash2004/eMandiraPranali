# Installing the module in an application

You need: **Python 3.11+** and **uv** (`winget install astral-sh.uv`, or see docs.astral.sh/uv) on the server, a Google Cloud service account, and a read-only login to the application's database.

## 1. Copy the folder

Put the `migration and dashboard` folder inside the application's folder or next to it. If it sits inside a website folder, the bundled `web.config` (IIS) and `.htaccess` (Apache) block web access to its files. For **nginx**, add this inside the site's `server {}`:

```
location ^~ /migration%20and%20dashboard/ { deny all; }
```

## 2. Keys

```
cd "migration and dashboard"
uv run python -m app.cli new-link-secret       # secrets/link-secret: give the same value to the host app (step 5)
uv run python -m app.cli new-encryption-key    # secrets/encryption.key: keep a backup
```

Put the Google service account key at `secrets/google-sa.json`. Create the Google Sheet, then share it with the service account's email as **Editor**. The email is in the key file as `client_email`.

## 3. Settings

Copy these two files, then fill them in. Each file explains its own fields.

- `config/settings.example.toml` → `config/settings.toml`: name, instance, database URL, sheet link, theme and roles.
- `config/datasets.example.json` → `config/datasets.json`: what to copy. `config/examples/softpay/` is a full real example.
- `config/dashboard.example.json` → `config/dashboard.json`: the dashboard's views, filters, cards and charts. See `config/DASHBOARD.md`.

Then run:

```
uv run python -m app.cli check
```

It lists anything still missing.

## 4. Start it

- **Windows:** `powershell -ExecutionPolicy Bypass -File start.ps1`
- **Linux:** `sh start.sh`

It listens on `127.0.0.1:8765` (`host`/`port` in settings), so it can only be reached through the host's web server. To keep it running after sign-out or a reboot, install it as a service:

- **Windows** (PowerShell, *Run as administrator*):
  - `powershell -ExecutionPolicy Bypass -File install-service.ps1` registers a startup task that runs as SYSTEM, restarts the module if it stops, and logs to `data\service.log`.
  - Add `-CurrentUser` to run it as you instead, starting when you sign in.
  - Remove it with `uninstall-service.ps1`.
- **Linux:** `sudo sh install-service.sh` writes and starts a systemd unit. See the logs with `journalctl -u migration-dashboard-<instance> -f`.
- **Several applications or companies on one server:** give each its own settings file with its own `instance` and `port`, and pass it in: `install-service.ps1 -Settings C:\path\settings.toml`, or `sh install-service.sh /path/settings.toml`.

## 5. Connect the host application

**a. Forward the path** `base_path` (default `/analytics`) to the module.

**IIS:** install [URL Rewrite](https://www.iis.net/downloads/microsoft/url-rewrite) and [Application Request Routing](https://www.iis.net/downloads/microsoft/application-request-routing) (neither is installed by default, and IIS Express has neither), and enable the proxy (IIS Manager > server > ARR > Server Proxy Settings > Enable proxy). Then add this to the site's `web.config`:

```xml
<system.webServer>
  <rewrite>
    <rules>
      <rule name="migration-dashboard" stopProcessing="true">
        <match url="^analytics(/.*)?$" />
        <action type="Rewrite" url="http://127.0.0.1:8765/analytics{R:1}" />
        <serverVariables>
          <set name="HTTP_X_FORWARDED_PROTO" value="https" />
        </serverVariables>
      </rule>
    </rules>
  </rewrite>
</system.webServer>
```

The `serverVariables` part is for HTTPS sites. If it is used, allow `HTTP_X_FORWARDED_PROTO` in URL Rewrite > View Server Variables.

**Apache:**

```
ProxyPass        /analytics http://127.0.0.1:8765/analytics
ProxyPassReverse /analytics http://127.0.0.1:8765/analytics
RequestHeader set X-Forwarded-Proto "https"
```

**nginx:**

```
location /analytics/ { proxy_pass http://127.0.0.1:8765; proxy_set_header Host $host; proxy_set_header X-Forwarded-Proto $scheme; }
```

How the module behaves behind a proxy is tested: sign-in redirects stay under `/analytics`, the session cookie is limited to `/analytics`, and it is marked Secure when the proxy sends `X-Forwarded-Proto: https`. The module trusts forwarded headers only from 127.0.0.1, so keep the proxy on the same machine.

**b. Add menu items.** On the server, a click builds a signed link with the snippet for the host's language (`host-snippets/`) and redirects the browser to it:

- "Transfer Data to Google Sheets" opens page `/transfer`.
- "Analytical Dashboard" opens page `/`.
- For admins, optionally "Analytics settings", which opens page `/settings`. The same page is linked from the transfer popup and the dashboard bar.

Keep the link secret in the host's server-side settings, never in a page. Pass the user's roles. Roles listed under `[roles] admin` in `settings.toml` may run transfers.

## 6. Settings page

As an admin, open **Settings** (`/settings`) to change things without editing files:
- the Google Sheet link (**Test connection** checks it first);
- encryption on or off;
- the cache minutes;
- the sheet's header colour;
- creating the encryption key.

Values saved there win over `settings.toml`. The database login and the key file locations can only be set in the file. The **Access log** tab shows the audit log, which you can also read with `uv run python -m app.cli audit`.

## 7. Check

Open the menu item as an admin and click **Check data**. This reads the database only and sends nothing to Google. Then click **Transfer to Google Sheets**, and open the sheet with **See Google Sheet**.

## Updating

Replace everything except `config/settings.toml`, `config/datasets.json`, `config/dashboard.json`, `secrets/` and `data/`, then restart the service. On Windows: `Stop-ScheduledTask` / `Start-ScheduledTask MigrationDashboard-<instance>`. On Linux: `sudo systemctl restart migration-dashboard-<instance>`.
