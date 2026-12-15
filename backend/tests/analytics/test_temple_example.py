"""The e-Mandira temple example (config/examples/temple) must stay consistent with itself: both files parse, every tab the
dashboard reads is a transferred tab, and every column it names is produced by that tab's SQL (as a column or an alias)."""
import re
from pathlib import Path

from app.analytics import dashboard_config as dc
from app.analytics.config import load_datasets

EXAMPLE = Path(__file__).resolve().parents[2] / "app" / "analytics" / "config" / "examples" / "temple"


def _load():
    datasets = load_datasets(EXAMPLE / "datasets.json")
    cfg = dc.load(EXAMPLE / "dashboard.json", {d.tab: d.secret for d in datasets})
    return datasets, cfg


def test_example_parses_and_tabs_exist():
    datasets, cfg = _load()
    tabs = {d.tab for d in datasets}
    assert set(dc.used_tabs(cfg)) <= tabs
    assert {v.key for v in cfg.views} == {"overview", "calendar", "money", "people", "insights"}


def test_every_column_the_dashboard_names_is_in_the_tab_sql():
    datasets, cfg = _load()
    sql = {d.tab: d.sql for d in datasets}
    key_cols = {d.tab: set(d.key) for d in datasets}
    missing = []
    for tab, cols in dc.used_columns(cfg).items():
        text = sql[tab]
        for col in cols:
            # an alias ("AS COL"), a column of the whole-table {columns:...} expansion, or a key/explicit select item
            if re.search(rf"\bAS {re.escape(col)}\b|\b[a-z]{{1,3}}\.{re.escape(col)}\b", text, re.I) or "{columns:" in text or col in key_cols[tab]:
                continue
            missing.append(f"{tab}.{col}")
    assert not missing, missing


def test_plain_copy_has_no_secret_columns():
    datasets, _ = _load()
    assert all(not d.secret for d in datasets)


def test_example_sql_is_select_only():
    datasets, _ = _load()
    for d in datasets:
        for s in [d.sql, d.expect_rows] + [r.sql for r in d.rules + d.notes]:
            assert s.lstrip().upper().startswith("SELECT"), (d.tab, s[:40])
            assert not re.search(r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|EXEC|MERGE)\b", s, re.I), (d.tab, s[:60])
