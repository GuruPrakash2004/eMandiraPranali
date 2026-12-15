"""Runs transfers in the background, one at a time (port of softpay2030 Sheets/TransferJobs.vb).

Progress is kept in memory (the transfer page polls it); one row per run is kept in data/module.db. A restart ends
a run: its row is then shown as interrupted, and running again is always safe.
"""
from __future__ import annotations

import copy
import threading
import time
import uuid
from dataclasses import dataclass, field

from app.core.db import get_engine
from . import source, store
from .cipher import SensitiveCipher
from .config import Settings, load_datasets
from .engine import TabResult, TransferEngine, key_of, text

META_TAB = "_meta"


@dataclass
class StepState:
    tab: str
    state: str = "wait"          # wait | run | ok | bad | skip
    rows: int = 0
    seconds: float = 0.0
    note: str = ""


@dataclass
class JobState:
    run_id: str
    check_only: bool
    status: str = "running"      # running | done | failed
    ok: bool = False
    message: str = ""
    phase: str = "Connecting to the database..."
    started: float = field(default_factory=time.monotonic)
    elapsed: int = 0
    steps: list[StepState] = field(default_factory=list)
    results: list[TabResult] = field(default_factory=list)

    def to_json(self) -> dict:
        elapsed = int(time.monotonic() - self.started) if self.status == "running" else self.elapsed
        return {"RunId": self.run_id, "CheckOnly": self.check_only, "Status": self.status, "Ok": self.ok,
                "Message": self.message, "Phase": self.phase, "ElapsedSeconds": elapsed,
                "Steps": [{"Tab": s.tab, "State": s.state, "Rows": s.rows, "Seconds": round(s.seconds, 1), "Note": s.note}
                          for s in self.steps],
                "Results": [r.to_json() for r in self.results]}


_gate = threading.Lock()
_job: JobState | None = None


def current() -> dict | None:
    with _gate:
        return None if _job is None else copy.deepcopy(_job.to_json())


def start(settings: Settings, force: bool, check_only: bool, started_by: str) -> str:
    """"" when started, otherwise why not."""
    global _job
    job = JobState(run_id=uuid.uuid4().hex, check_only=check_only)
    with _gate:
        if _job is not None and _job.status == "running":
            return "A transfer is already running."
        _job = job
    threading.Thread(target=_run, args=(settings, job, force, check_only, started_by), daemon=True).start()
    return ""


def _change(action) -> None:
    with _gate:
        action()


def _run(settings: Settings, job: JobState, force: bool, check_only: bool, started_by: str) -> None:
    run_id = 0
    try:
        if not check_only:
            run_id = store.add_run(settings.instance, started_by)
        specs = load_datasets(settings.datasets_file)
        db = get_engine()                      # the main app's own database login (SELECTs only run here)
        sheet = engine = None
        if not check_only:
            _change(lambda: setattr(job, "phase", "Connecting to Google Sheets..."))
            from .sheets import GoogleSheetStore          # imported here so "Check data" works without Google libraries set up
            sheet = GoogleSheetStore(settings.spreadsheet_id, settings.google_key, settings.header_color)
            _check_sheet_belongs_to(sheet, settings.instance)
            cipher = SensitiveCipher.load(settings.encryption_key) if settings.encrypt else None
            engine = TransferEngine(sheet, cipher, {d.tab: d.secret for d in specs})

        with db.connect() as conn:
            # plan: which tables this database supports, and how big they are
            _change(lambda: setattr(job, "phase", "Counting rows..."))
            sql_by_tab: dict[str, str] = {}
            for spec in specs:
                step = StepState(spec.tab)
                try:
                    sql = source.expand_sql(conn, spec.sql)
                    source.read_table(conn, f"SELECT * FROM ({sql}) q WHERE 1 = 0")
                    step.rows = source.count(conn, spec.expect_rows)
                    sql_by_tab[spec.tab] = sql
                except Exception as e:                     # noqa: BLE001 - a missing table only skips that tab
                    conn.rollback()
                    step.state, step.note = "skip", f"Not available in this database: {e}"
                _change(lambda s=step: job.steps.append(s))

            _change(lambda: setattr(job, "phase", "Checking the database..." if check_only else "Comparing every table with the sheet..."))
            for spec in specs:
                step = next(s for s in job.steps if s.tab == spec.tab)
                if step.state == "skip":
                    r = TabResult(tab=spec.tab, skipped=True, reason=step.note)
                    _change(lambda r=r: job.results.append(r))
                    continue
                _change(lambda s=step: (setattr(s, "state", "run"), setattr(job, "phase", f"Copying {s.tab}...")))
                result = _sync_one(conn, engine, spec, sql_by_tab[spec.tab], force, check_only)

                def done(s=step, r=result):
                    s.state, s.seconds = ("ok" if r.ok else "bad"), r.seconds
                    job.results.append(r)
                _change(done)

        all_ok = all(r.ok for r in job.results) and any(not r.skipped for r in job.results)
        warning = ""
        if not check_only:
            _change(lambda: setattr(job, "phase", "Writing the report..."))
            _write_meta(sheet, job, settings, all_ok)
            tabs = [r.tab for r in job.results if not r.skipped]
            for label, action in (("locking the tabs", lambda: sheet.protect(tabs + [META_TAB])),
                                  ("colouring the header rows", lambda: sheet.style_headers(tabs)),
                                  ("removing the empty Sheet1 tab", lambda: sheet.remove_empty_default_tabs([r.tab for r in job.results] + [META_TAB]))):
                try:
                    action()
                except Exception as e:                     # noqa: BLE001 - the data is already copied
                    warning += f" The data was copied, but {label} failed: {e}"

        def finish():
            job.ok = all_ok
            job.message = (("Database check finished. Nothing was sent to Google." if check_only
                            else "Done. Every check passed and the sheet matches the database.") if all_ok
                           else "Some tables failed their checks. Open the red rows for details. Running again is safe.") + warning
            job.elapsed = int(time.monotonic() - job.started)
            job.phase, job.status = "Finished", "done"
        _change(finish)
    except Exception as e:                                 # noqa: BLE001 - shown in the page
        def fail():
            for s in job.steps:
                if s.state == "run":
                    s.state = "bad"
            job.ok = False
            job.message = f"Transfer stopped: {e} Tables already processed are up to date or were left as they were."
            job.elapsed = int(time.monotonic() - job.started)
            job.phase, job.status = "Stopped", "failed"
        _change(fail)
    finally:
        if not check_only:
            from . import sheetdata
            sheetdata.mark_old(settings.instance)      # the dashboard reads the new data on its next request
        if run_id:
            status = ("passed" if job.ok else "checks failed") if job.status == "done" else job.status
            summary = job.message + " | " + ", ".join(f"{r.tab} {'skipped' if r.skipped else (r.mode if r.ok else 'FAILED')}" for r in job.results)
            try:
                store.end_run(run_id, status, summary)
            except Exception:                              # noqa: BLE001 - history only
                pass


def _sync_one(conn, engine: TransferEngine | None, spec, sql: str, force: bool, check_only: bool) -> TabResult:
    clock = time.monotonic()
    try:
        table = source.read_table(conn, f"SELECT * FROM ({sql}) q", spec.as_text)
        expected = source.count(conn, spec.expect_rows)
        if check_only:
            result = TabResult(tab=spec.tab, rows=len(table.rows))
            result.check("rows read = database COUNT(*)", len(table.rows) == expected, f"{len(table.rows)} vs {expected}")
            lowered = [h.lower() for h in table.header]
            idx = [lowered.index(k.lower()) for k in spec.key if k.lower() in lowered]
            if len(idx) != len(spec.key):
                result.check("key columns present", False, "+".join(spec.key))
            else:
                unique = len({key_of(r, idx) for r in table.rows})
                result.check(f"key ({'+'.join(spec.key)}) unique in the database", unique == len(table.rows), f"{len(table.rows) - unique} duplicates")
        else:
            result = engine.sync(spec.tab, spec.key, table, expected, force)
        for rule in spec.rules:
            bad = source.count(conn, rule.sql)
            if bad > 0:
                result.warnings.append(f"{rule.name}: {bad} rows break this rule")
        for note in spec.notes:
            value = source.count(conn, note.sql)
            if value > 0:
                result.warnings.append(f"{note.name}: {value}")
    except Exception as e:                                 # noqa: BLE001 - reported on that table's row
        conn.rollback()
        result = TabResult(tab=spec.tab)
        result.check("transfer error", False, str(e))
    result.seconds = round(time.monotonic() - clock, 1)
    return result


def _check_sheet_belongs_to(sheet, instance: str) -> None:
    """Stops one application's data from being written over another's when the same sheet is entered twice."""
    rows = sheet.read_tab(META_TAB)
    if rows is None:
        return
    row = next((r for r in rows if len(r) > 1 and text(r[0]) in ("instance", "database")), None)
    if row is not None and text(row[1]).lower() != instance.lower():
        raise RuntimeError(f"This Google Sheet already holds the data of {text(row[1])}. Use a separate sheet for each application or company.")


def _write_meta(sheet, job: JobState, settings: Settings, ok: bool) -> None:
    rows = [["instance", settings.instance, "", "", "", ""],
            ["last_run_finished", store.now_text(), "", "", "", ""],
            ["status", "ALL CHECKS PASSED" if ok else "SOME CHECKS FAILED", "", "", "", ""],
            ["sensitive_columns", "encrypted" if settings.encrypt else "PLAIN TEXT", "", "", "", ""],
            ["tab", "rows", "result", "mode", "changes", "details"]]
    for r in job.results:
        details = [f"{c.name} [{c.detail}]" for c in r.checks if not c.ok] + r.warnings + ([r.reason] if r.skipped else [])
        rows.append([r.tab, float(r.rows), "SKIPPED" if r.skipped else ("OK" if r.ok else "FAIL"), r.mode,
                     f"+{r.added} ~{r.changed} -{r.removed}", " | ".join(details)])
    sheet.write_new_tab("__stg" + META_TAB, rows, 6)
    sheet.swap_in("__stg" + META_TAB, META_TAB)
