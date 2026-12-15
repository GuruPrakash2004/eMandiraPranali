"""Phase 4: the Settings page (admin only), settings saved there winning over settings.toml, Test connection."""
from app import store
from app.config import load_settings

from tests.test_app import HDR, env, sign_in  # noqa: F401 - env is a fixture
from tests.test_access import as_role, post

SHEET = "https://docs.google.com/spreadsheets/d/" + "A" * 44 + "/edit#gid=0"


def test_settings_page_is_admin_only(env):  # noqa: F811
    _, client, _ = env
    sign_in(client)
    assert b"rsPanel" in client.get("/analytics/settings").content
    as_role(client, "STAFF", sub="s9")
    assert b"Only the administrator" in client.get("/analytics/settings").content
    assert client.post("/analytics/api/settings/get", headers=HDR, json={}).status_code == 403
    assert client.post("/analytics/api/settings/save", headers=HDR, json={"sheet": SHEET}).status_code == 403


def test_get_and_save(env):  # noqa: F811
    _, client, _ = env
    sign_in(client)
    got = post(client, "/settings/get")
    assert got["Sheet"]["ServiceAccountEmail"] == "robot@test.iam.gserviceaccount.com" and got["Instance"] == "test-1"
    assert not post(client, "/settings/save", sheet="not a sheet", cacheMinutes=10)["Ok"]
    assert not post(client, "/settings/save", sheet=SHEET, cacheMinutes=0)["Ok"]
    assert not post(client, "/settings/save", sheet=SHEET, cacheMinutes=5, headerColor="red")["Ok"]
    ok = post(client, "/settings/save", sheet=SHEET, encrypt=False, cacheMinutes=5, headerColor="#123ABC")
    assert ok["Ok"] and "Run Transfer" in ok["Message"]
    saved = store.setting_overrides()
    assert saved == {"spreadsheet": "A" * 44, "encrypt": "0", "cache_minutes": "5", "header_color": "#123abc"}
    log = store.audit_recent()[0]
    assert log["Action"] == "Settings saved" and "encryption OFF" in log["Detail"]


def test_saved_settings_win_over_the_file(env, tmp_path):  # noqa: F811
    f = tmp_path / "settings.toml"
    f.write_text('[app]\ninstance = "x"\n[sheet]\nspreadsheet = "' + "B" * 44 + '"\nencrypt = true\nheader_color = "#b45309"\n', encoding="utf-8")
    assert load_settings(f).spreadsheet_id == "B" * 44
    store.save_settings({"spreadsheet": "C" * 44, "encrypt": "0", "header_color": "#000000", "cache_minutes": "7",
                         "database_url": "sqlite:///evil.db"}, "admin")
    s = load_settings(f)
    assert (s.spreadsheet_id, s.encrypt, s.header_color, s.cache_minutes) == ("C" * 44, False, "#000000", 7)
    assert s.database_url == ""                     # only the four page settings can be saved, never the database


def test_test_connection_and_key(env):  # noqa: F811
    s, client, sheet = env
    sign_in(client)
    assert not post(client, "/settings/test", sheet="")["Ok"]
    r = post(client, "/settings/test", sheet=SHEET)
    assert r["Ok"] and "Fake sheet" in r["Message"] and "access-test" in sheet.calls
    assert not post(client, "/settings/create-key")["Ok"]          # one already exists: never replaced
