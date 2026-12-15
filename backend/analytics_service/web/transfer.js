/* ============================================================
   "Transfer Data to Google Sheets" popup: a port of softpay2030 js/SheetTransfer.js (same design and behaviour).
   Talks to the module's API (<base>/api/transfer/...). Opens when the page loads; closing it goes back to the
   application. Closing does not stop a running transfer; opening the page again shows the progress.
   ============================================================ */
(function () {
    "use strict";
    const BASE = document.body.dataset.base || "";
    const BACK = document.body.dataset.back || "/";
    const EMBED = document.documentElement.dataset.embed === "1";

    let back = null, ui = {}, state = null, poll = 0, lastFocus = null, confirmTimer = 0;

    // ------------------------------------------------------------ server
    async function call(method, args) {
        // softpay's method names, so the rest of the script stays as it was
        const route = { GetState: "state", GetProgress: "progress", Start: "start" }[method];
        const response = await fetch(BASE + "/api/transfer/" + route, {
            method: "POST", credentials: "same-origin",
            headers: { "Content-Type": "application/json; charset=utf-8", "X-MD-Request": "1" }, body: JSON.stringify(args || {})
        });
        if (response.status === 401) { window.location.reload(); throw new Error("Your session has ended."); }
        if (!response.ok) throw new Error("The server answered " + response.status + ".");
        return await response.json();
    }

    // ------------------------------------------------------------ DOM helpers (server text only ever goes in as text)
    function el(tag, cls, text) {
        const node = document.createElement(tag);
        if (cls) node.className = cls;
        if (text !== undefined) node.textContent = text;
        return node;
    }
    function add(parent) {
        for (let i = 1; i < arguments.length; i++) parent.appendChild(arguments[i]);
        return parent;
    }
    function button(cls, text, onClick) {
        const b = el("button", cls, text);
        b.type = "button";
        b.addEventListener("click", onClick);
        return b;
    }
    function num(label) {
        const wrap = el("span", "", label + " "), value = el("b", "", "-");
        add(wrap, value);
        return { wrap: wrap, value: value };
    }
    function mmss(sec) { sec = Math.max(0, Math.round(sec)); return Math.floor(sec / 60) + ":" + ("0" + (sec % 60)).slice(-2); }
    function message(node, kind, text) { node.className = "stx-msg " + kind; node.textContent = text; node.hidden = !text; }

    /** The table icon (softpay uses Font Awesome "fa-table"; drawn here so no icon library is needed). */
    function tableIcon() {
        const ns = "http://www.w3.org/2000/svg", svg = document.createElementNS(ns, "svg");
        svg.setAttribute("viewBox", "0 0 16 16"); svg.setAttribute("width", "15"); svg.setAttribute("height", "15");
        svg.setAttribute("aria-hidden", "true"); svg.style.color = "var(--stx-accent)";
        const p = document.createElementNS(ns, "path");
        p.setAttribute("fill", "currentColor");
        p.setAttribute("d", "M1 2.5A1.5 1.5 0 0 1 2.5 1h11A1.5 1.5 0 0 1 15 2.5v11a1.5 1.5 0 0 1-1.5 1.5h-11A1.5 1.5 0 0 1 1 13.5v-11ZM2.5 2.5V5h11V2.5h-11Zm0 4V9h4.75V6.5H2.5Zm6.25 0V9h4.75V6.5H8.75ZM2.5 10.5v3h4.75v-3H2.5Zm6.25 0v3h4.75v-3H8.75Z");
        svg.appendChild(p);
        return svg;
    }

    function build() {
        // A modal <dialog>: some menu designs show their own popup as one, and nothing with only a z-index can be
        // drawn (or clicked) above that. The latest modal dialog is always on top.
        back = el("dialog", "stx-back"); back.hidden = true;
        back.setAttribute("aria-label", "Transfer Data to Google Sheets");
        back.addEventListener("cancel", e => { e.preventDefault(); close(); });
        back.addEventListener("close", () => { if (!back.hidden) close(); });
        const box = el("div", "stx-box"); box.tabIndex = -1;
        ui.box = box;

        const icon = el("div", "stx-head-icon");
        icon.appendChild(tableIcon());
        ui.sub = el("div", "stx-sub", "Loading...");
        const x = button("stx-x", "×", close); x.setAttribute("aria-label", "Close");
        const head = add(el("div", "stx-head"), icon, add(el("div"), el("div", "stx-title", "Transfer Data to Google Sheets"), ui.sub), x);

        ui.go = button("stx-btn primary", "Transfer to Google Sheets", () => start(false, false));
        ui.check = button("stx-btn", "Check data", () => start(false, true));
        ui.check.title = "Reads and checks the database only. Nothing is sent to Google.";
        ui.full = button("stx-link", "Force full refresh", forceClicked);
        const actions = add(el("div", "stx-actions"), ui.go, ui.check, ui.full);
        ui.last = el("span", "stx-last");

        ui.msg = el("div", "stx-msg"); ui.msg.hidden = true; ui.msg.setAttribute("role", "status");

        // what still stops a transfer (the connection itself is managed in Global Settings > Restriction Setting)
        ui.problems = el("ul", "stx-problems");
        ui.settings = el("a", "stx-link", "Open Settings");
        ui.settings.href = BASE + "/settings" + (EMBED ? "?embed=1" : "");
        ui.setup = add(el("div", "stx-setup"), ui.problems);
        ui.setup.hidden = true;
        const meta = add(el("div", "stx-meta"), ui.last, ui.settings);

        // progress
        const boxes = el("div", "stx-boxes");
        for (let i = 0; i < 4; i++) add(boxes, add(el("div", "stx-cube"), el("b"), el("b"), el("b"), el("b")));
        ui.loader = add(el("div", "stx-loader"), boxes); ui.loader.setAttribute("aria-hidden", "true");
        ui.now = el("div", "stx-now");
        ui.elapsed = num("Elapsed"); ui.eta = num("Time left"); ui.count = num("Tables"); ui.rows = num("Rows");
        ui.fill = el("i");
        ui.bar = add(el("div", "stx-bar"), ui.fill); ui.bar.setAttribute("role", "progressbar"); ui.bar.setAttribute("aria-valuemin", "0"); ui.bar.setAttribute("aria-valuemax", "100");
        ui.steps = el("ol", "stx-steps");
        ui.progress = add(el("section", "stx-progress"),
            add(el("div", "stx-stage"), ui.loader,
                add(el("div", "stx-stats"), ui.now, add(el("div", "stx-nums"), ui.elapsed.wrap, ui.eta.wrap, ui.count.wrap, ui.rows.wrap), ui.bar)),
            ui.steps);
        ui.progress.hidden = true; ui.progress.setAttribute("aria-live", "polite");

        ui.banner = el("div", "stx-msg"); ui.banner.hidden = true;
        // shown after a transfer finishes: go to the dashboard, or look at the sheet in a new tab
        ui.dashboard = el("a", "stx-btn primary", "Open Analytical Dashboard");
        ui.dashboard.href = BASE + "/" + (EMBED ? "?embed=1" : "");
        ui.sheet = el("a", "stx-btn", "See Google Sheet");
        ui.sheet.target = "_blank"; ui.sheet.rel = "noopener noreferrer";
        ui.next = add(el("div", "stx-next"), ui.dashboard, ui.sheet); ui.next.hidden = true;
        // the table-by-table report stays folded unless something failed
        ui.reportTitle = el("summary");
        ui.reportList = el("ul", "stx-rows");
        ui.results = add(el("details", "stx-report"), ui.reportTitle, ui.reportList); ui.results.hidden = true;

        add(box, head, add(el("div", "stx-body"), actions, meta, ui.msg, ui.setup, ui.progress, ui.banner, ui.next, ui.results));
        add(back, box);
        back.addEventListener("mousedown", e => { if (e.target === back) close(); });
        document.body.appendChild(back);
    }

    // ------------------------------------------------------------ open / close
    function open() {
        if (!back) build();
        if (!back.hidden) return;
        lastFocus = document.activeElement;
        back.hidden = false;
        if (!back.open) back.showModal();
        ui.box.focus();
        refresh();
    }

    function close() {
        clearTimeout(poll); poll = 0;
        back.hidden = true;
        if (back.open) back.close();
        // inside e-Mandira's page the frame goes back to the dashboard and the page's own tab follows it
        if (EMBED && window.parent !== window) window.parent.postMessage({ type: "md-closed", to: "dashboard" }, window.location.origin);
        window.location.href = BACK;        // standalone page: closing goes back to the application
    }

    async function refresh() {
        try {
            state = await call("GetState");
        } catch (e) { message(ui.msg, "bad", e.message); return; }
        if (state.Error_) {
            ui.sub.textContent = "Not available";
            message(ui.msg, "bad", state.Error_);
            ui.go.disabled = ui.check.disabled = ui.full.disabled = true;
            ui.setup.hidden = true;
            return;
        }
        message(ui.msg, "", "");
        const s = state.Setup;
        ui.sub.textContent = state.Database + " (" + state.Instance + ") \u2192 Google Sheet";
        ui.last.textContent = "Last transfer: " + (state.LastRun || "never");
        ui.problems.textContent = "";
        s.Problems.forEach(p => add(ui.problems, el("li", "", p)));
        if (s.Problems.length && !s.CanManage) add(ui.problems, el("li", "", "Ask the Admin to finish the settings."));
        ui.problems.hidden = s.Problems.length === 0;
        ui.settings.hidden = !s.CanManage;      // the module's Settings page, for the administrator
        ui.setup.hidden = s.Problems.length === 0;
        showJob(state.Job);
    }

    function setBusy(running) {
        const ready = state && state.Setup && state.Setup.Problems.length === 0;
        ui.go.disabled = ui.full.disabled = running || !ready;
        ui.check.disabled = running;
        ui.go.title = ready ? "" : "The connection settings are not finished.";
    }

    // ------------------------------------------------------------ the run
    function forceClicked() {
        if (ui.full.dataset.armed) { resetForce(); start(true, false); return; }
        ui.full.dataset.armed = "1";
        ui.full.textContent = "Click again to rebuild every tab";
        confirmTimer = setTimeout(resetForce, 5000);
    }
    function resetForce() { clearTimeout(confirmTimer); delete ui.full.dataset.armed; ui.full.textContent = "Force full refresh"; }

    async function start(force, checkOnly) {
        setBusy(true);
        message(ui.msg, "", ""); ui.banner.hidden = true; ui.next.hidden = true; ui.results.hidden = true; ui.results.open = false;
        try {
            const r = await call("Start", { force: force, checkOnly: checkOnly });
            if (!r.Ok) message(ui.msg, "bad", r.Message);
            showJob(await call("GetProgress"));
        } catch (e) { message(ui.msg, "bad", e.message); setBusy(false); }
    }

    function schedule() {
        clearTimeout(poll);
        poll = setTimeout(async () => {
            try {
                const job = await call("GetProgress");
                if (back.hidden) return;
                if (!job) { message(ui.msg, "bad", "The application restarted during the run. Run it again; that is safe."); refresh(); return; }
                showJob(job);
                if (job.Status !== "running") refresh();
            } catch (e) {
                message(ui.msg, "bad", "Could not read the progress: " + e.message + " Trying again...");
                if (!back.hidden) schedule();
            }
        }, 1000);
    }

    function showJob(job) {
        if (!job) { ui.progress.hidden = true; ui.banner.hidden = true; ui.results.hidden = true; ui.next.hidden = true; setBusy(false); return; }
        const running = job.Status === "running";
        setBusy(running);
        ui.progress.hidden = false;
        ui.loader.classList.toggle("stx-still", !running);
        ui.steps.hidden = !running;
        ui.eta.wrap.hidden = !running;
        ui.now.textContent = (job.CheckOnly ? "Database check: " : "") + job.Phase;

        // weight = rows + a fixed cost per table, so small tables still move the bar
        let total = 0, done = 0, finished = 0, rows = 0, active = 0;
        ui.steps.textContent = "";
        job.Steps.forEach(s => {
            const weight = s.Rows + 300;
            if (s.State !== "skip") { total += weight; active++; }
            if (s.State === "ok" || s.State === "bad") { done += weight; finished++; rows += s.Rows; }
            const li = el("li", s.State);
            add(li, el("span", "", s.Tab + " (" + Number(s.Rows).toLocaleString() + " rows)"),
                el("span", "", s.State === "skip" ? "skipped" : s.State === "ok" || s.State === "bad" ? s.Seconds + "s" : ""));
            if (s.Note) li.title = s.Note;
            add(ui.steps, li);
        });
        const fraction = !running && job.Status === "done" ? 1 : total ? done / (total * 1.05) : 0;
        const percent = Math.round(Math.min(1, fraction) * 100);
        ui.fill.style.width = percent + "%";
        ui.bar.setAttribute("aria-valuenow", percent);
        ui.bar.className = "stx-bar" + (running ? "" : job.Ok ? " done" : " fail");
        ui.elapsed.value.textContent = mmss(job.ElapsedSeconds);
        ui.eta.value.textContent = !running ? "-" : done ? "~" + mmss((total * 1.05 - done) * job.ElapsedSeconds / done) : "estimating";
        ui.count.value.textContent = finished + " / " + active;
        ui.rows.value.textContent = rows.toLocaleString();

        showResults(job);
        if (running) { ui.banner.hidden = true; schedule(); }
        else message(ui.banner, job.Ok ? "ok" : "bad", job.Message);
        showNext(job);
    }

    /** After a finished transfer (not a database-only check): links to the dashboard and the sheet. */
    function showNext(job) {
        const url = state && state.SheetUrl;
        ui.next.hidden = !job || job.Status === "running" || job.CheckOnly || !job.Ok;
        ui.sheet.hidden = !url;
        if (url) ui.sheet.href = url;
    }

    function describe(r, checkOnly) {
        if (r.Skipped) return "not copied";
        if (checkOnly) return "database only";
        if (r.Mode === "unchanged") return "nothing changed";
        if (r.Mode === "delta") return "+" + r.Added + " new, " + r.Changed + " updated, " + r.Removed + " removed";
        if (r.Mode === "full") return "full refresh" + (r.Reason ? " (" + r.Reason + ")" : "");
        return "-";
    }

    function showResults(job) {
        ui.results.hidden = job.Results.length === 0;
        const openRows = new Set(Array.from(ui.reportList.querySelectorAll("details[open]"), d => d.dataset.tab));
        ui.reportList.textContent = "";
        let good = 0, failed = 0, skipped = 0, warnings = 0;
        job.Results.forEach(r => {
            const kind = r.Skipped ? "skip" : r.Ok ? "ok" : "bad";
            if (r.Skipped) skipped++; else if (r.Ok) good++; else failed++;
            warnings += r.Warnings.length;
            const passed = r.Checks.filter(c => c.Ok).length;

            // one line per table; open it for what changed and the checks
            const row = el("details"); row.dataset.tab = r.Tab; row.open = openRows.has(r.Tab) || kind === "bad";
            const note = r.Skipped ? "skipped" : kind === "bad" ? "failed" : r.Warnings.length ? r.Warnings.length + (r.Warnings.length === 1 ? " warning" : " warnings") : "";
            const warned = kind === "ok" && r.Warnings.length > 0;
            const mark = el("i", "stx-mark " + (warned ? "warn" : kind), kind === "bad" ? "\u2717" : kind === "skip" ? "\u2013" : warned ? "!" : "\u2713");
            mark.setAttribute("role", "img");
            mark.setAttribute("aria-label", kind === "ok" ? "OK" : kind === "bad" ? "Failed" : "Skipped");
            add(row, add(el("summary"), mark, el("span", "name", r.Tab), el("span", "note " + kind, note),
                el("span", "count", r.Skipped ? "-" : Number(r.Rows).toLocaleString() + " rows")));

            const list = el("ul");
            if (!r.Skipped) add(list, el("li", "", (job.CheckOnly ? "Checked: " : "Change: ") + describe(r, job.CheckOnly) + " \u00b7 " + passed + " of " + r.Checks.length + " checks passed"));
            r.Checks.forEach(c => add(list, el("li", c.Ok ? "" : "bad", (c.Ok ? "\u2713 " : "\u2717 ") + c.Name + (c.Detail ? " (" + c.Detail + ")" : ""))));
            r.Warnings.forEach(w => add(list, el("li", "warn", "! " + w)));
            if (r.Skipped) add(list, el("li", "warn", r.Reason));
            add(row, list);
            add(ui.reportList, add(el("li"), row));
        });
        const parts = [good + " OK"];
        if (failed) parts.push(failed + " failed");
        if (skipped) parts.push(skipped + " skipped");
        if (warnings) parts.push(warnings + (warnings === 1 ? " warning" : " warnings"));
        ui.reportTitle.textContent = "";
        add(ui.reportTitle, el("span", "", "Table details"), el("span", "tally" + (failed ? " bad" : ""), parts.join(" \u00b7 ")));
        if (failed) ui.results.open = true;
    }

    window.addEventListener("keydown", function (e) {
        if (e.key !== "Escape" || !back || back.hidden) return;
        e.preventDefault();
        e.stopImmediatePropagation();
        close();
    }, true);

    window.SpSheetTransfer = { open: open };
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", open); else open();
})();
