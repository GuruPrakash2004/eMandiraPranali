"""Starts the module's web service:  uv run python -m app"""
import uvicorn

from . import scheduler
from .config import load_settings
from .main import create_app

if __name__ == "__main__":
    s = load_settings()
    scheduler.start(load_settings)      # the daily transfer, when an administrator has set a time
    # proxy_headers: the host's web server forwards requests; only trust it when it is on this machine
    uvicorn.run(create_app(s), host=s.host, port=s.port, proxy_headers=True, forwarded_allow_ips="127.0.0.1")
