"""The module's pages in e-Mandira's look: the pages load the themed stylesheets, no blue / teal / purple is left in them,
a link back to e-Mandira's own dashboard is on every page, and ?embed=1 (the page shown inside e-Mandira's header and
menu) is carried through."""
import colorsys
import re
from pathlib import Path

from tests.test_app import env, sign_in  # noqa: F401 - env is a fixture

WEB = Path(__file__).resolve().parents[1] / "web"


def test_every_page_loads_the_themed_files_and_follows_the_host_theme():
    for name in ("dashboard", "transfer", "settings", "signed-out"):
        html = (WEB / f"{name}.html").read_text(encoding="utf-8")
        assert ".themed.css" in html and "emandira.css" in html and "theme-sync.js" in html, name
        assert 'data-embed="{{EMBED}}"' in html, name
        assert "Plus+Jakarta" not in html and "Marcellus" in html, name          # e-Mandira's fonts, not softpay's


def test_no_blue_teal_or_purple_is_left_in_the_themed_stylesheets():
    bad = []
    for name in ("dashboard", "transfer", "settings"):
        css = (WEB / f"{name}.themed.css").read_text(encoding="utf-8")
        for m in re.finditer(r"#([0-9a-fA-F]{6})\b", css):
            r, g, b = (int(m.group(1)[i:i + 2], 16) / 255 for i in (0, 2, 4))
            h, _, s = colorsys.rgb_to_hls(r, g, b)
            if s >= 0.22 and 150 <= h * 360 <= 300:
                bad.append((name, m.group(0)))
    assert not bad, bad[:5]


def test_embed_flag_and_the_way_back_to_e_mandira_s_dashboard(env):  # noqa: F811
    s, client, _ = env
    sign_in(client)
    plain = client.get("/analytics/transfer").text
    assert 'data-embed="0"' in plain and "Back to e-Mandira" not in plain             # the popup has no link back to the dashboard
    framed = client.get("/analytics/transfer?embed=1").text
    assert 'data-embed="1"' in framed and 'data-back="/analytics/?embed=1"' in framed   # closing stays inside e-Mandira's page
    dash = client.get("/analytics/?embed=1").text
    assert 'data-embed="1"' in dash and 'href="/" target="_top"' in dash                 # the link leaves the frame
    assert "Back to" in client.get("/analytics/settings").text


def test_the_themed_files_are_up_to_date_with_softpay_s_originals():
    """tools/retheme.py regenerates them; if softpay's file changes and this fails, run:  uv run python tools/retheme.py"""
    import importlib.util
    spec = importlib.util.spec_from_file_location("retheme", WEB.parent / "tools" / "retheme.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    for name in mod.FILES:
        made = (WEB / f"{name}.themed.css").read_text(encoding="utf-8")
        assert made.endswith(mod.theme((WEB / f"{name}.css").read_text(encoding="utf-8"))), name
