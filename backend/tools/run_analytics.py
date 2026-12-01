"""Start the Seva Analytics sidecar (backend/analytics_service/) with the backend's own database login.

    cd backend
    .venv\\Scripts\\python.exe tools\\run_analytics.py [serve|check|transfer-check] [--db vTmplSLV]

The module only needs a SQLAlchemy URL in MD_DATABASE_URL. This script builds it IN MEMORY from the backend's settings
(.env, plus the Database Settings override) - server, login and driver - swaps in the database name, and hands it to the
module's own interpreter. Nothing is written to disk and nothing secret is printed. The module only ever runs the SELECTs
written in its datasets.json, but a read-only login is still the safer choice (set DB_USER/DB_PASSWORD accordingly).
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MODULE = ROOT / "backend" / "analytics_service"
sys.path.insert(0, str(ROOT / "backend"))


def database_url(db_name: str) -> str:
    from app.core.config import get_settings

    _, url = get_settings().sqlalchemy_url_candidates[0]
    text = url.render_as_string(hide_password=False) if hasattr(url, "render_as_string") else str(url)
    if "odbc_connect" in text:  # pyodbc: the whole connection string is one encoded parameter
        return re.sub(r"DATABASE%3D[^%;&]*", f"DATABASE%3D{db_name}", text)
    return re.sub(r"(@[^/]+/)[^?]*", rf"\g<1>{db_name}", text)  # pymssql-style URL


def main(argv: list[str]) -> int:
    mode = next((a for a in argv if a in ("serve", "check")), "serve")
    db = argv[argv.index("--db") + 1] if "--db" in argv else "vTmplSLV"
    py = MODULE / ".venv" / ("Scripts" if os.name == "nt" else "bin") / ("python.exe" if os.name == "nt" else "python")
    if not py.exists():
        print(f"The module's Python is missing: {py}. Run `uv sync --extra mssql` in backend/analytics_service first.")
        return 2
    env = dict(os.environ, MD_DATABASE_URL=database_url(db))
    cmd = [str(py), "-m", "app.cli", "check"] if mode == "check" else [str(py), "-m", "app"]
    print(f"Seva Analytics: {mode} on database {db}")
    return subprocess.call(cmd, cwd=str(MODULE), env=env)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
