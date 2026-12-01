"""Set-up commands:
    uv run python -m app.cli new-link-secret        creates secrets/link-secret (give the same value to the host app)
    uv run python -m app.cli new-encryption-key     creates secrets/encryption.key
    uv run python -m app.cli make-link USER NAME ROLE[,ROLE] [PAGE]   prints a one-time sign-in link, for testing
    uv run python -m app.cli check                  lists what is still missing in the settings
    uv run python -m app.cli reset-pin USER_ID      removes a user's PIN (forgotten PIN); they create a new one
    uv run python -m app.cli audit [N]              the last N entries of the audit log (default 50)
An existing key or secret file is never overwritten.
"""
from __future__ import annotations

import secrets
import sys
import time

from .auth import sign_token
from .cipher import SensitiveCipher
from .config import load_settings


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 1
    s = load_settings()
    cmd = argv[0]
    if cmd == "new-link-secret":
        s.link_secret_file.parent.mkdir(exist_ok=True)
        try:
            with open(s.link_secret_file, "x", encoding="ascii") as f:
                f.write(secrets.token_urlsafe(48))
        except FileExistsError:
            print(f"{s.link_secret_file} already exists; it was not changed.")
            return 1
        print(f"Created {s.link_secret_file}. Put the same value in the host app's settings (never in a web page).")
        return 0
    if cmd == "new-encryption-key":
        s.encryption_key.parent.mkdir(exist_ok=True)
        try:
            SensitiveCipher.create_key_file(s.encryption_key)
        except FileExistsError:
            print(f"{s.encryption_key} already exists; it was not changed.")
            return 1
        print(f"Created {s.encryption_key}. Keep a backup: encrypted cells cannot be read without it.")
        return 0
    if cmd == "make-link" and len(argv) >= 4:
        page = argv[4] if len(argv) > 4 else "/transfer"
        token = sign_token({"sub": argv[1], "name": argv[2], "roles": argv[3].split(","),
                            "exp": int(time.time()) + 120, "jti": secrets.token_hex(16)}, s.link_secret())
        print(f"http://{s.host}:{s.port}{s.base_path}/auth?t={token}&next={s.base_path}{page}")
        return 0
    if cmd == "reset-pin" and len(argv) == 2:
        from . import pins, store
        done = pins.reset(argv[1])
        store.audit("cli", "administrator (command line)", "PIN reset", argv[1])
        print(f"The PIN of {argv[1]} is removed; they create a new one next time." if done else f"{argv[1]} has no PIN.")
        return 0
    if cmd == "audit":
        from . import store
        for e in reversed(store.audit_recent(int(argv[1]) if len(argv) > 1 else 50)):
            print(f"{e['At']}  {e['User']} ({e['UserId']})  {e['Action']}  {e['Detail']}")
        return 0
    if cmd == "check":
        print("\n".join(s.problems) if s.problems else "Settings are complete.")
        return 0 if not s.problems else 1
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
