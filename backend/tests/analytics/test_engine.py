import base64
import os

from app.analytics.cipher import SensitiveCipher
from app.analytics.engine import SheetTable, TransferEngine

from tests.analytics.fakes import FakeStore


def table(n=10, start=1):
    t = SheetTable(["ID", "NAME", "AMOUNT", "JOINED", "BANK"], ["n", "s", "n", "d", "s"])
    for i in range(start, start + n):
        t.rows.append([float(i), f"Person {i}", 1000.5 * i, "2026-01-0" + str(i % 9 + 1), f"ACC{i:06d}"])
    return t


def make(cipher=None):
    store = FakeStore()
    return store, TransferEngine(store, cipher, {"people": ["BANK"]})


def test_first_run_is_full_then_unchanged():
    store, eng = make()
    r = eng.sync("people", ["ID"], table(), 10, False)
    assert r.ok and r.mode == "full" and "first run" in r.reason
    assert store.tabs["people"][0] == ["ID", "NAME", "AMOUNT", "JOINED", "BANK"]
    assert "__stg_people" not in store.tabs
    r2 = eng.sync("people", ["ID"], table(), 10, False)
    assert r2.ok and r2.mode == "unchanged"


def test_small_change_is_a_delta():
    store, eng = make()
    eng.sync("people", ["ID"], table(40), 40, False)
    t = table(40)
    t.rows[2][1] = "Changed name"
    del t.rows[5]
    t.rows.append([41.0, "New", 1.0, "2026-02-01", "ACC000041"])
    r = eng.sync("people", ["ID"], t, 40, False)
    assert r.ok and r.mode == "delta"
    assert (r.added, r.changed, r.removed) == (1, 1, 1)
    assert any(row[1] == "Changed name" for row in store.tabs["people"])


def test_many_changes_rebuild_in_full():
    store, eng = make()
    eng.sync("people", ["ID"], table(10), 10, False)
    r = eng.sync("people", ["ID"], table(10, start=100), 10, False)
    assert r.ok and r.mode == "full" and "many changes" in r.reason


def test_edit_in_the_sheet_is_repaired():
    store, eng = make()
    eng.sync("people", ["ID"], table(40), 40, False)
    store.tabs["people"][3][2] = 999999.0          # someone typed over a cell
    r = eng.sync("people", ["ID"], table(40), 40, False)
    assert r.ok and r.mode == "delta" and r.changed == 1


def test_count_mismatch_leaves_the_sheet_alone():
    store, eng = make()
    eng.sync("people", ["ID"], table(), 10, False)
    before = [list(r) for r in store.tabs["people"]]
    r = eng.sync("people", ["ID"], table(9), 10, False)
    assert not r.ok and store.tabs["people"] == before


def test_duplicate_keys_are_refused():
    store, eng = make()
    t = table(3)
    t.rows.append(list(t.rows[0]))
    r = eng.sync("people", ["ID"], t, 4, False)
    assert not r.ok and "people" not in store.tabs


def test_failed_delta_falls_back_to_full():
    store, eng = make()
    eng.sync("people", ["ID"], table(40), 40, False)
    store.fail_delta = True
    t = table(40)
    t.rows[0][1] = "x"
    r = eng.sync("people", ["ID"], t, 40, False)
    assert r.ok and r.mode == "full" and "delta failed" in r.reason


def test_columns_changed_rebuilds():
    store, eng = make()
    eng.sync("people", ["ID"], table(), 10, False)
    t = table()
    t.header[1] = "FULLNAME"
    r = eng.sync("people", ["ID"], t, 10, False)
    assert r.ok and r.mode == "full" and r.reason == "columns changed"


def test_secret_column_is_encrypted_and_round_trips():
    cipher = SensitiveCipher(os.urandom(64))
    store, eng = make(cipher)
    r = eng.sync("people", ["ID"], table(), 10, False)
    assert r.ok
    cells = [row[4] for row in store.tabs["people"][1:]]
    assert all(c.startswith("enc1:") for c in cells) and not any("ACC" in c for c in cells)
    assert eng.sync("people", ["ID"], table(), 10, False).mode == "unchanged"


def test_encrypted_cell_moved_to_another_row_is_caught():
    cipher = SensitiveCipher(os.urandom(64))
    store, eng = make(cipher)
    eng.sync("people", ["ID"], table(40), 40, False)
    rows = store.tabs["people"]
    rows[1][4], rows[2][4] = rows[2][4], rows[1][4]   # swap two people's bank numbers
    r = eng.sync("people", ["ID"], table(40), 40, False)
    assert r.ok and r.changed == 2


def test_cipher_matches_softpay_format():
    key = bytes(range(64))
    c = SensitiveCipher(key)
    token = c.encrypt("1234", "people\x1fBANK\x1f7")
    assert token.startswith("enc1:")
    assert c.try_decrypt(token, "people\x1fBANK\x1f7") == "1234"
    assert c.try_decrypt(token, "people\x1fBANK\x1f8") is None
    raw = bytearray(base64.b64decode(token[5:]))
    raw[20] ^= 1
    assert c.try_decrypt("enc1:" + base64.b64encode(bytes(raw)).decode(), "people\x1fBANK\x1f7") is None
    assert c.try_decrypt("plain text", "x") is None
