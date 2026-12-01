#!/usr/bin/env sh
# Starts the module (Linux/macOS): sh start.sh
set -e
cd "$(dirname "$0")"
url="${MD_DATABASE_URL:-$(sed -n 's/^[[:space:]]*url[[:space:]]*=[[:space:]]*"\([^"]*\)".*/\1/p' config/settings.toml 2>/dev/null | head -n 1)}"
extra=""
case "$url" in
  mssql*) extra="--extra mssql" ;;
  mysql*) extra="--extra mysql" ;;
  postgres*) extra="--extra postgres" ;;
esac
uv sync --no-dev $extra
exec uv run --no-dev $extra python -m app
