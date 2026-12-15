#!/usr/bin/env sh
# Keeps the module running on Linux with systemd: writes /etc/systemd/system/migration-dashboard-<instance>.service,
# enables it at boot and starts it. Run with sudo from the module folder's owner account:
#     sudo sh install-service.sh [path/to/settings.toml]
# Remove: sudo systemctl disable --now migration-dashboard-<instance> && sudo rm /etc/systemd/system/migration-dashboard-<instance>.service
set -e
ROOT="$(cd "$(dirname "$0")" && pwd)"
SETTINGS="${1:-$ROOT/config/settings.toml}"
[ -f "$SETTINGS" ] || { echo "Settings file not found: $SETTINGS (copy config/settings.example.toml first)"; exit 1; }
RUN_USER="${SUDO_USER:-$(id -un)}"
UV="$(sudo -u "$RUN_USER" sh -c 'command -v uv' || true)"
[ -n "$UV" ] || { echo "uv was not found for $RUN_USER. Install it: curl -LsSf https://astral.sh/uv/install.sh | sh"; exit 1; }
INSTANCE="$(sed -n 's/^[[:space:]]*instance[[:space:]]*=[[:space:]]*"\([^"]*\)".*/\1/p' "$SETTINGS" | head -n 1)"
NAME="migration-dashboard-$(printf '%s' "${INSTANCE:-default}" | tr -c 'A-Za-z0-9_-' '-')"
URL="${MD_DATABASE_URL:-$(sed -n 's/^[[:space:]]*url[[:space:]]*=[[:space:]]*"\([^"]*\)".*/\1/p' "$SETTINGS" | head -n 1)}"
EXTRA=""
case "$URL" in mssql*) EXTRA="--extra mssql" ;; mysql*) EXTRA="--extra mysql" ;; postgres*) EXTRA="--extra postgres" ;; esac

sudo -u "$RUN_USER" sh -c "cd '$ROOT' && '$UV' sync --no-dev $EXTRA"
cat > "/etc/systemd/system/$NAME.service" <<EOF
[Unit]
Description=Migration and dashboard module ($INSTANCE)
After=network-online.target
Wants=network-online.target

[Service]
User=$RUN_USER
WorkingDirectory=$ROOT
Environment=MD_SETTINGS=$SETTINGS
ExecStart=$UV run --no-dev $EXTRA python -m app
Restart=always
RestartSec=5
# the module needs to write only its data folder (and secrets/ when a key is created on the settings page)
NoNewPrivileges=true
ProtectSystem=full
PrivateTmp=true

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable --now "$NAME"
echo "Installed and started $NAME. Logs: journalctl -u $NAME -f"
