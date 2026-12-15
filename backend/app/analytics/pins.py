"""Each user's own 4-digit PIN for confidential details (port of softpay2030 Analytics/PinStore.vb).

Only a salted PBKDF2 hash is kept (data/module.db, table pins). Every attempt is counted BEFORE it is checked, inside
the store's lock, so parallel requests cannot get extra guesses; 5 wrong attempts lock the user for 15 minutes.

Differences from softpay, because the module has no login password of its own:
- there is no shared starting PIN: a user without a PIN creates one the first time;
- changing a PIN needs the current PIN; a forgotten PIN is reset by an administrator
  (uv run python -m app.cli reset-pin USER_ID), after which the user creates a new one.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import re
import time
from dataclasses import dataclass

from . import store

LENGTH = 4
MAX_TRIES = 5
LOCK_MINUTES = 15
ITERATIONS = 200_000


@dataclass
class Outcome:
    ok: bool
    message: str = ""


def problem(pin: str) -> str:
    """"" when the PIN may be used, else why not."""
    if not isinstance(pin, str) or not re.fullmatch(rf"[0-9]{{{LENGTH}}}", pin):
        return f"The PIN must be exactly {LENGTH} digits."
    steps = {(int(pin[i]) - int(pin[i - 1])) % 10 for i in range(1, LENGTH)}
    # same digit, counting up or down (also through 9-0), a repeated pair (1212) or two doubles (1122)
    if (len(steps) == 1 and next(iter(steps)) in (0, 1, 9)) or re.fullmatch(r"(\d\d)\1", pin) or re.fullmatch(r"(\d)\1(\d)\2", pin):
        return "That PIN is too easy to guess. Choose another."
    return ""


def _hash(user_id: str, pin: str, salt: bytes, iterations: int) -> bytes:
    # the user id is part of what is hashed, so a hash copied to another user does not work there
    return hashlib.pbkdf2_hmac("sha256", f"{user_id}:{pin}".encode(), salt, iterations, 32)


def _locked_minutes(row) -> int:
    if row is None or not row[1] or row[1] <= time.time():
        return 0
    return max(1, -(-(int(row[1]) - int(time.time())) // 60))


def status(user_id: str) -> dict:
    with store.connect() as c:
        row = c.execute("SELECT hash, locked_until FROM pins WHERE user_id = ?", (user_id,)).fetchone()
    return {"HasPin": bool(row and row[0]), "LockedMinutes": _locked_minutes(row)}


def _take_attempt(c, user_id: str) -> int:
    """Counts one attempt and returns its number (1 to MAX_TRIES), or 0 when locked. Must run inside store.connect()."""
    now = int(time.time())
    c.execute("INSERT OR IGNORE INTO pins (user_id) VALUES (?)", (user_id,))
    fails, locked = c.execute("SELECT fail_count, locked_until FROM pins WHERE user_id = ?", (user_id,)).fetchone()
    if locked and locked > now:
        return 0
    attempt = 1 if locked else fails + 1          # after a lock has run out the count starts again
    c.execute("UPDATE pins SET fail_count = ?, locked_until = ? WHERE user_id = ?",
              (attempt, now + LOCK_MINUTES * 60 if attempt >= MAX_TRIES else None, user_id))
    return attempt


def _passed(c, user_id: str) -> None:
    c.execute("UPDATE pins SET fail_count = 0, locked_until = NULL WHERE user_id = ?", (user_id,))


def _wrong(what: str, attempt: int) -> Outcome:
    if attempt >= MAX_TRIES:
        return Outcome(False, f"Wrong {what}. Locked for {LOCK_MINUTES} minutes after {MAX_TRIES} wrong attempts.")
    left = MAX_TRIES - attempt
    return Outcome(False, f"Wrong {what}. {left} {'try' if left == 1 else 'tries'} left.")


def _locked(c, user_id: str) -> Outcome:
    row = c.execute("SELECT hash, locked_until FROM pins WHERE user_id = ?", (user_id,)).fetchone()
    return Outcome(False, f"Too many wrong attempts. Try again in {max(1, _locked_minutes(row))} minutes.")


def _matches(c, user_id: str, pin: str) -> bool:
    salt, stored, rounds = c.execute("SELECT salt, hash, iterations FROM pins WHERE user_id = ?", (user_id,)).fetchone()
    return hmac.compare_digest(_hash(user_id, pin or "", salt, rounds), stored)


def check(user_id: str, pin: str) -> Outcome:
    with store.connect() as c:
        row = c.execute("SELECT hash FROM pins WHERE user_id = ?", (user_id,)).fetchone()
        if not row or not row[0]:
            return Outcome(False, "Create your PIN first.")
        attempt = _take_attempt(c, user_id)
        if attempt == 0:
            return _locked(c, user_id)
        if not _matches(c, user_id, pin):
            return _wrong("PIN", attempt)
        _passed(c, user_id)
    return Outcome(True)


def set_pin(user_id: str, current: str, pin: str, confirm: str) -> Outcome:
    """Creates the user's first PIN, or changes it when the current PIN is right."""
    reason = problem(pin)
    if reason:
        return Outcome(False, reason)
    if pin != confirm:
        return Outcome(False, "The two PINs are not the same.")
    with store.connect() as c:
        row = c.execute("SELECT hash FROM pins WHERE user_id = ?", (user_id,)).fetchone()
        has = bool(row and row[0])
        if has:
            attempt = _take_attempt(c, user_id)
            if attempt == 0:
                return _locked(c, user_id)
            if not _matches(c, user_id, current):
                return _wrong("current PIN", attempt)
        salt = os.urandom(32)
        c.execute("INSERT OR IGNORE INTO pins (user_id) VALUES (?)", (user_id,))
        c.execute("UPDATE pins SET salt = ?, hash = ?, iterations = ?, fail_count = 0, locked_until = NULL, set_on = ? WHERE user_id = ?",
                  (salt, _hash(user_id, pin, salt, ITERATIONS), ITERATIONS, store.now_text(), user_id))
    return Outcome(True, "Your PIN is changed." if has else "Your PIN is saved.")


def reset(user_id: str) -> bool:
    """Removes a user's PIN and lock, so they can create a new one. Nobody can ever read a PIN."""
    with store.connect() as c:
        return c.execute("DELETE FROM pins WHERE user_id = ?", (user_id,)).rowcount > 0
